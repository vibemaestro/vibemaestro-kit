"""The owner's delegation window and plan-covered runs."""
import json
import os
import re
import urllib.parse

from baton_parts.domain.constants import LOG_FIELDS
from baton_parts.app.printing import sha256, shown
from baton_parts.app.script import remote_canon, reviewed_on
from baton_parts.app.phases import ensure_state, state_dir
from baton_parts.app.grants import (
    TOUCH_PRS_MAX, approvals_for, gh_raw, touch_key, touch_mark, touch_uses)

# Set by baton.py when it loads (by the copy loaded last): its handle, the names kept there that this module reads bare and the
# names of modules that load after this one.
B = None
run_floor = None
iso_seconds = None

WINDOW_ID = re.compile(r"W[1-9][0-9]*\Z")


def window_time(v):
    """Seconds since the epoch of a brain time (YYYY-MM-DDTHH:MM:SSZ, or +00:00 for Z), or None."""
    return iso_seconds(v[:-len("+00:00")] + "Z" if isinstance(v, str) and v.endswith("+00:00") else str(v))


def log_last_time():
    """The newest time in the last 64 KiB of log.tsv, or None: a clock behind it was set back, and reads no window. The newest, not
    the last line's: a clock set back writes later lines with earlier times."""
    try:
        with open(os.path.join(state_dir(), "log.tsv"), "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 65536))
            tail = f.read().decode("utf-8", "replace").split("\n")
    except OSError:
        return None
    return max((t for t in (iso_seconds(ln.split("\t")[-len(LOG_FIELDS):][0]) for ln in tail if ln) if t is not None), default=None)


def window_record(w):
    """What a signature record keeps of the window it was signed under."""
    return {"id": w["id"], "created": w.get("created"), "expires": w.get("expires"), "lowers": w.get("lowers"),
            "excludes": w.get("excludes") or []}


def lowerable(signer, mode, stops, s):
    """A coordinator-auto signature or run that `allowed` refuses only for its declared Stops, which a window may lower."""
    return signer == "coordinator-auto" and mode == "auto" and bool(stops) and not s.value_why()


ROW_LINE = re.compile(r"(?:([A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9_.-]+):)?(kb/plans/[A-Za-z0-9._/-]+\.md)#([A-Za-z0-9][A-Za-z0-9._-]*)\Z")


def run_key(plan, row, word):
    """The use key of a row's run touch of a baton: the row's own key (touch_key) and the baton."""
    return "%s run %s" % (touch_key(plan, row), word)


def boundary_key(plan, row, t):
    """The use key of a boundary run touch t of a row: the row's run key of its baton and its target as JSON, used once."""
    return "%s %s" % (run_key(plan, row, t.get("path")), json.dumps(t.get("target"), sort_keys=True))


def tip_why(g, r):
    """Why row r of approval g is not as the owner signed it at the default branch's tip of its plan's repository (read through
    gh api, so a read that fails is a why): the row dropped there, a cell of it other than Link, its plan's intent or spec. None
    when it is."""
    p, row, kp, at = r["plan"], r["row"], B.kb_plan_module(), "the default branch's tip"
    bound = [x for x in g.get("plans") or [] if isinstance(x, dict) and x.get("plan") == p]
    if g.get("v") != 2 or len(bound) != 1:
        return shown("approval %s binds no intent, spec or row cells (signed before a plan signature bound them): sign the plan "
                     "again", g["id"])
    text, why = gh_raw("repos/%s/contents/%s" % (p["repo"], urllib.parse.quote(p["path"], safe="/")))
    if text is None:
        return shown("the plan %s %s cannot be read at %s: %s", p["repo"], p["path"], at, why)
    doc = kp.read_plan_text(text, p["path"])
    same = [x for x in doc["rows"] if x["id"].lower() == row.lower()]
    if [x["id"] for x in same] != [row]:
        return shown("row %s is not one row of the plan at %s", row, at)
    if same[0]["link"]["dropped"] is not None:
        return shown("row %s is dropped at %s (%s)", row, at, same[0]["link"]["dropped"])
    moved = [] if kp.row_cells(same[0]) == r.get("cells") else ["row %s's cells" % row]
    for key, rel in zip(("intent", "spec"), kp.plan_refs(doc)[0]):
        b = bound[0].get(key) or {}
        got, why = (gh_raw("repos/%s/contents/%s" % (p["repo"], urllib.parse.quote(rel, safe="/"))) if rel is not None and
                    rel == b.get("path") else (None, None))
        if why and why != "not found":
            return shown("its %s %s cannot be read at %s: %s", key, rel, at, why)
        if got is None or sha256(got) != b.get("sha256"):
            moved.append("its %s %s" % (key, b.get("path")))
    if moved:
        return shown("the plan changed since the owner signed it (%s, at %s): sign it again", ", ".join(moved), at)
    return None


def run_covered(g, r, s):
    """((approval, row, touch, use key, use n), None) when a run touch of row r of approval g covers this call of s, else (None,
    why) for the first part that did not match: a run touch naming the baton; not marked (signs again) nor the floor, then or now
    (the call's Stops, the header's at run time, hold no SIGN_AGAIN_STOPS word, and `secrets` only for PLAN_SECRETS_KITS); those
    Stops within the touch's; for a baton of RUN_TARGETS or a boundary run the target its rehearse presents, the touch's
    (target_why); a project: baton reviewed on origin's default branch, origin the plan's repository; a use left (a boundary run's one, by its target); the
    plan as signed at the tip."""
    row, word, first = r["row"], s.word, None
    for t in [t for t in r.get("touches") or [] if isinstance(t, dict) and t.get("kind") == "run" and t.get("path") == word]:
        why, got = touch_why(g, r, t, s)
        if why is None:
            return got, None
        first = first or why
    return None, first or shown("row %s declares no run of %s", row, word)


def touch_why(g, r, t, s):
    """(why the run touch t of row r of approval g does not cover this call of s, None) in run_covered's order, each read only
    when the cheaper ones before it hold; else (None, (approval, row, touch, use key, use n))."""
    row, word = r["row"], s.word
    stops, declared = s.call_stops(), [] if t.get("stops") == "none" else str(t.get("stops")).split(", ")
    floor = run_floor({"stops": ", ".join(stops), "path": word, "target": t.get("target"), "runs": t.get("runs")})
    if t.get("again"):
        return shown("row %s marks the run of %s (signs again)", row, word), None
    if t.get("floor"):
        return shown("the run of %s is the floor: %s", word, t["floor"]), None
    if floor:
        return shown("%s: %s", word, floor), None
    if any(w not in declared for w in stops):
        return shown("the Stops of %s (%s) go beyond the row's (%s)", word, ", ".join(stops), t.get("stops")), None
    why = target_why(row, word, t, s)
    if why:
        return why, None
    review = reviewed_on(s.kept, s.data) if s.kept is not None else (True, None)
    if review[0] is None:
        return shown("%s is not reviewed on origin's default branch: %s", word, review[1] or "it is not a project: baton in git"), None
    canon = (remote_canon(review[0][0], strict=True) or "") if s.kept is not None else None
    if canon is not None and canon.partition("/")[2].lower() != str(r["plan"].get("repo")).lower():   # of its plan's repository
        return shown("%s is a baton of %s, not of the row's repository %s", word, canon or review[0][0], r["plan"].get("repo")), None
    key, runs = run_key(r["plan"], row, word), t.get("runs") or 1
    if B.boundary_fields(word, stops):                  # a boundary run: one use of this touch, its target in the key
        key, runs = boundary_key(r["plan"], row, t), 1
    used = touch_uses(key)
    free = [n for n in range(1, min(runs, TOUCH_PRS_MAX) + 1) if n not in used]
    if not free:
        return shown("row %s's runs of %s are used up (%d of %d)", row, word, len(used), runs), None
    why = tip_why(g, r)
    return (why, None) if why else (None, (g, r, t, key, free[0]))


def target_why(row, word, t, s):
    """Why the target this call of s presents (its rehearse's one TARGET line) is not the one the run touch t declares, for a baton
    of RUN_TARGETS, or a boundary run (its PLAN_BOUNDARY_KITS fields, each equal); else None. The commit and the arguments are
    never compared."""
    kp, fields = B.kb_plan_module(), B.boundary_fields(word, s.call_stops())
    if word not in kp.RUN_TARGETS and not fields:
        return None
    if not t.get("target"):
        return shown("row %s's run of %s names no target (signed before a run touch named one): name it and sign the plan again",
                     row, word)
    lines = getattr(s, "targets", None) or []
    got, probs = kp.parse_target(word, lines[0].split()[1:], fields) if len(lines) == 1 else (None, [
        "its rehearse printed %d TARGET lines, not one" % len(lines)])
    if got is None:
        return shown("%s presents no target: %s", word, "; ".join(probs))
    field = (next((k for k in sorted(t["target"]) if got.get(k) != t["target"][k]), None) if fields   # a boundary run: equal
             else kp.target_differs(t["target"], got))
    if field:
        return shown("the %s of %s (%s) is %s the row's (%s)", field, word, got.get(field),
                     "not under" if field == "path" and not fields else "not", t["target"][field])
    return None


def row_cover(line, s):
    """((approval, row, touch, use key, use n), None) when the owner's plan approval covers this call of s under the plan line
    (repo or None, path, row): an approval in force, signed from this project directory, holding the row (of the one repository
    that holds it, when the line names none), with a run touch that covers it (run_covered); else (None, why)."""
    repo, path, row = line
    found, near = approvals_for(repo, path, row)
    repos = sorted(set(str(r["plan"].get("repo")).lower() for _g, r in found))
    if len(repos) > 1:
        return None, shown("row %s of %s is in the plans of %s: name its repository (<owner/repo>:%s#%s)", row, path,
                           ", ".join(repos), path, row)
    first = None if found else shown("no approval in force signed from this directory holds row %s of %s%s", row,
                                     (repo + " " if repo else "") + path, "".join("; " + w for _g, w in near))
    for g, r in found:
        got, why = run_covered(g, r, s)
        if got is not None:
            return got, None
        first = first or why
    return None, first


def take_run(key, n, signer, word):
    """Use n of a run touch, taken right before its run phase: its marker created with O_EXCL (two runs at once never both get
    it), then the `touches used` line. False when a record already names it."""
    os.makedirs(os.path.join(ensure_state(), "touches"), mode=0o700, exist_ok=True)
    if n in touch_uses(key):
        return False
    try:
        os.close(os.open(touch_mark(key, n), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600))
    except FileExistsError:
        return False
    B.log_event(ensure_state(), event="touches", result="used", name=word, signed_by=signer, output=key if n == 1 else "%s/%d" % (key, n))
    return True
