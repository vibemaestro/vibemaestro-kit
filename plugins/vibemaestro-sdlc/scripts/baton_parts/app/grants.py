"""The owner's approval store and plan approvals."""
import json
import os
import re
import shutil
import subprocess
import urllib.parse

from baton_parts.domain.constants import (
    ENV, LOG_FIELDS, MAX_REGISTRY, NOINPUT, OK, QUEUE_ID, REFUSED, SDLC, USAGE, WORD_RE)
from baton_parts.app.interrupt import RUN
from baton_parts.app.printing import now_iso, say, sha256, shown
from baton_parts.app.script import project_root, read_small
from baton_parts.app.bound_values import path_problem
from baton_parts.app.phases import ensure_state, state_dir, steering
from baton_parts.app.claude import session_id
from baton_parts.app.queue import item_digest

# Set by baton.py when it loads (by the copy loaded last): its handle, the names kept there that this module reads bare and the
# names of modules that load after this one.
B = None
approval_body = None
base_stops = None
load_grant = None
stops_dropped = None
stops_problem = None

GRANT_ID = QUEUE_ID
GRANT_PLANS_MAX = 20
GRANT_SHOW_MAX, GRANT_SHOW_LINES = 2048, 40            # the pinned content a card shows, else its path, size and sha256
GRANT_SPEC_MAX, GRANT_MAX = 64 << 10, 256 << 10
TOUCH_PRS_MAX = 20                                     # the most PRs a plan row declares (kb_plan's TOUCH_COUNT_MAX)
GRANT_PLAN_SHAPE = "{repo: <owner/name>, path: <a relative path>, commit: <a full commit sha>}"
FOCUS_ID = re.compile(r"P[1-9][0-9]*\Z")              # a focus of the brain, as intake reads it
BRAIN_TIMEOUT = 10                                     # `brain show`, read in the guard hook, whose own timeout is 20 s (hooks.json)


def grants_dir():
    return os.path.join(state_dir(), "grants")


def plan_problem(p):
    """Why p is not one plan {repo, path, commit}, or None."""
    ok = (isinstance(p, dict) and set(p) == {"repo", "path", "commit"} and all(isinstance(v, str) for v in p.values())
          and WORD_RE["repo"].match(p["repo"]) and WORD_RE["sha40"].match(p["commit"])
          and path_problem("/" + p["path"]) is None and not p["path"].startswith("/"))
    return None if ok else "is " + GRANT_PLAN_SHAPE


def plan_text(p):
    return shown("%s %s @ %s", p.get("repo"), p.get("path"), str(p.get("commit"))[:12]) if isinstance(p, dict) else shown("%s", p)


def grant_log():
    """What log.tsv says of the approval store: {"signed": {(id, body sha256)}, "revoked": {id: time}}."""
    seen = {"signed": set(), "revoked": {}}
    try:
        with open(os.path.join(state_dir(), "log.tsv"), encoding="utf-8", errors="backslashreplace", newline="") as f:
            lines = f.read().split("\n")   # shortcut: the whole log on every call, as `log` reads it; a rotation when it is slow
    except OSError:
        lines = []
    for ln in lines:
        f = ln.split("\t")
        f = f[-len(LOG_FIELDS):]                        # a fragment glued before a line does not shift its fields
        if len(f) < 12 or f[1] != "grant":
            continue
        out = f[11].split(" ")
        if f[9] == "signed" and f[7] == "owner" and len(out) == 2:
            seen["signed"].add((out[0], out[1]))
        elif f[9] == "revoked":
            seen["revoked"].setdefault(out[0], f[0])
    return seen


def signed_grant(path, dialog):
    """The owner's plan approval, once cmd_sign used up the dialog's record: the spec resolved again, its digest the one the dialog
    bound."""
    d = ensure_state()
    body, probs = approval_body(path)

    def refuse(rc, why):
        B.log_event(d, event="sign", result="refused", args=["--approve", path],
                  dir=os.path.realpath(os.getcwd()), signed_by="owner", output=why)
        raise B.Stop(rc, "sign refused: %s", why)

    if probs:
        refuse(USAGE, "the approval spec %s: %s" % (path, "; ".join(probs)))
    if RUN.get("asked_grant") != item_digest(body):
        refuse(REFUSED, "the approval changed since the dialog showed it (the spec, a plan's rows or the directory), or the dialog "
               "showed another: show it and ask again")
    g = dict(body, id=os.urandom(8).hex(), env=steering(), created=now_iso(), session=session_id())
    g["body_sha256"] = item_digest(g)
    g["signature"] = {"by": "owner", "dialog": dialog, "time": now_iso(), "body_sha256": g["body_sha256"]}
    try:
        os.makedirs(grants_dir(), mode=0o700, exist_ok=True)
        B.write_private(os.path.join(grants_dir(), g["id"] + ".json"), json.dumps(g, indent=1, sort_keys=True) + "\n")
    except OSError as e:
        raise B.Stop(ENV, "the approval cannot be written under %s: %s", grants_dir(), e.strerror or e)
    B.log_event(d, event="grant", result="signed", signed_by="owner", dir=g["dir"], output="%s %s" % (g["id"], g["body_sha256"]))
    of = (shown("%s %s", g["plan"][0]["repo"], g["plan"][0]["path"]) if len(g["plan"]) == 1
          else shown("%d plans", len(g["plan"])))
    say("signed approval %s by owner: %d row%s of %s, until %s, from %s; kit:merge-pr run from there merges a PR naming one of "
        "them when its every trust-layer change is a touch of that row, up to the row's PRs, while the plan is as signed",
        g["id"], len(g["rows"]), "" if len(g["rows"]) == 1 else "s", of, g["expires"], g["dir"])
    return OK


def grant_ids(seen):
    """Every grant id there is a file or a `grant signed` line for."""
    try:
        ids = [n[:-len(".json")] for n in os.listdir(grants_dir()) if n.endswith(".json") and GRANT_ID.match(n[:-len(".json")])]
    except OSError:
        ids = []
    return sorted(set(ids) | set(i for i, _b in seen["signed"] if GRANT_ID.match(i)))   # a signed line whose file is gone: absent


GRANTS_JSON_SCHEMA = 1


def grant_entry(gid, g, state, why):
    """One grant of `log --grants --json`, from the load_grant result the text line reads: the same record, state and reason."""
    e = {"id": gid, "kind": g.get("kind") if g else None, "state": state, "reason": why, "error": g is None and state in ("absent", "damaged"),
         "signed_at": g.get("created") if g else None, "expires": g.get("expires") if g else None, "dir": g.get("dir") if g else None}
    try:                                                # a record rewritten with its digest is never in force; still listed, as the text does
        if g:
            plans = [dict(p) for p in g["plan"]]
            e["rows"] = [{"plan": dict(r["plan"]), "row": r["row"], "prs": r.get("prs") or 1,
                          "merged": len(touch_uses(touch_key(r["plan"], r["row"])))} for r in g["rows"]]
            e["plans"] = plans
    except (AttributeError, TypeError, ValueError, KeyError):
        e["error"] = True
        for k in ("plans", "rows"):
            e.pop(k, None)
    try:
        json.dumps(e, allow_nan=False)
    except ValueError:                                  # a forged record's NaN or Infinity is no JSON: null, and the entry says so
        e = json.loads(json.dumps(e), parse_constant=lambda _c: None)
        e["error"] = True
    return e


def grant_list(rest):
    as_json = rest == ["--json"]
    if rest and not as_json:
        raise B.Stop(USAGE, "usage: baton.py log --grants [--json]")
    seen = grant_log()
    ids = grant_ids(seen)
    if not ids and not as_json:
        say("grants: none")
        return OK
    rows = [(gid,) + load_grant(gid, seen) for gid in ids]
    rows.sort(key=lambda r: (str((r[1] or {}).get("created", "")), r[0]))
    if as_json:                                         # json.dumps writes ASCII only, so esc changes no byte of a line
        for ln in json.dumps({"schema": GRANTS_JSON_SCHEMA, "grants": [grant_entry(*r) for r in rows]}, indent=1, sort_keys=True).split("\n"):
            say("%s", ln)
        return OK
    for gid, g, state, why in rows:
        if g is None:
            say("%s  %s  (%s)", gid, state, why)
            continue
        say("%s  %s  %s, signed %s", gid, state, g["kind"], g.get("created"))
        try:                                            # a file rewritten with its digest is never in force; still listed
            used = [len(touch_uses(touch_key(r["plan"], r["row"]))) for r in g["rows"]]
            lines = approval_lines(g) + [shown("  row %s of %s: %s", r["row"], plan_text(r["plan"]),
                                               "%d of %d PR(s) merged" % (n, r.get("prs") or 1) if n else "not merged yet")
                                         for r, n in zip(g["rows"], used)]
        except (AttributeError, TypeError, ValueError, KeyError):
            lines = [shown("  (its rows cannot be read)")]
        for ln in lines:
            say("%s", ln)
        if why:
            say("  %s", why)
    return OK


def cmd_grant(rest):
    """grant revoke <id>: the record ends at once, for any session (a narrowing: no dialog). The revoke file and the log line each
    end it, so deleting one does not bring it back (a passphrase holder left running reads them, a charter's too)."""
    if rest[:2] == ["revoke", "--focus"]:       # an older brain runs it when a focus closes; it leaves in the next release
        if len(rest) != 3 or not FOCUS_ID.match(rest[2]):
            raise B.Stop(USAGE, "usage: baton.py grant revoke --focus <P>  (a focus of the brain, like P8; nothing follows it)")
        say("charters were removed: nothing to revoke")
        return OK
    if len(rest) != 2 or rest[0] != "revoke" or not GRANT_ID.match(rest[1]):
        raise B.Stop(USAGE, "usage: baton.py grant revoke <id>  (the id log --grants shows)")
    gid, d, seen = rest[1], ensure_state(), grant_log()
    if not os.path.lexists(os.path.join(grants_dir(), gid + ".json")) and gid not in [i for i, _b in seen["signed"]]:
        raise B.Stop(NOINPUT, "no grant %s", gid)
    return revoke_grant(gid, d, seen)


def revoke_grant(gid, d, seen, ended="kit:merge-pr's guard no longer merges under it"):
    """The revoke line, then the revoke file, of grant `gid`: either ends it; Stop(ENV) when neither could be written."""
    mark, logged = os.path.join(grants_dir(), gid + ".revoked"), gid in seen["revoked"]
    if not logged:                                      # first, and whether the file is there or not: the line alone ends it
        try:
            B.log_event(d, event="grant", result="revoked", output=gid)
            logged = True
        except OSError as e:
            say("grant %s: the revoke line cannot be written to the log (%s)", gid, e.strerror or e)
    marked = os.path.lexists(mark)
    if not marked:                                      # the file alone ends it too: each record is written whatever the other did
        try:
            os.makedirs(grants_dir(), mode=0o700, exist_ok=True)
            B.write_private(mark, now_iso() + "\n")
            marked = True
        except OSError as e:
            say("grant %s: the revoke file cannot be written under %s (%s)", gid, grants_dir(), e.strerror or e)
    if not (logged or marked):
        raise B.Stop(ENV, "grant %s is NOT revoked: neither the log line nor the revoke file could be written", gid)
    say("grant %s revoked: %s", gid, ended)
    return OK


GH_READ_TIMEOUT = 30


def gh_raw(path):
    """(text, None) of a file read through `gh api` (raw contents), else (None, why); a 404 is (None, "not found")."""
    exe = shutil.which("gh")
    if not exe or (B.WINDOWS and not os.path.isabs(exe)):   # never one Windows finds in the working directory
        return None, "no gh on PATH"
    try:
        p = subprocess.run([exe, "api", "-H", "Accept: application/vnd.github.raw", path], stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=GH_READ_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, "gh api timed out after %d s" % GH_READ_TIMEOUT
    if p.returncode != 0:
        err = p.stderr.decode("utf-8", "replace").strip()
        return None, "not found" if "HTTP 404" in err else "gh api failed: %s" % err[:200]
    try:
        return p.stdout.decode("utf-8"), None
    except UnicodeDecodeError:
        return None, "not UTF-8"


def plan_at(p):
    """(the plan {repo, path, commit} parsed at its commit, None) or (None, why)."""
    text, why = gh_raw("repos/%s/contents/%s?ref=%s" % (p["repo"], p["path"], p["commit"]))
    return (B.kb_plan_module().read_plan_text(text, p["path"]), None) if text is not None else (None, why)


def repo_judges(repo):
    """(the paths that judge a later PR in `repo`, by its config at its default branch, None) or (None, why)."""
    text, why = gh_raw("repos/%s/contents/.vibemaestro/sdlc.json" % repo)
    if text is None and why != "not found":
        return None, "its config cannot be read (%s)" % why
    try:
        cfg = json.loads(text) if text is not None else {}
    except ValueError:
        return None, "its config is not JSON"
    return B.kb_plan_module().judges(cfg), None


def boundary_fields(word, ws):
    """The target fields PLAN_BOUNDARY_KITS names for a run of baton `word` whose Stops words ws hold security-boundary, else
    None (a header that drops the word runs main's checks)."""
    return B.PLAN_BOUNDARY_KITS.get(word[4:]) if word.startswith("kit:") and "security-boundary" in ws else None


def run_floor(t):
    """Why a run touch {stops, path, target, runs} is the floor (it signs again whatever the plan declares), or None. A run of a
    PLAN_BOUNDARY_KITS baton whose Stops hold security-boundary leaves it only with no other SIGN_AGAIN_STOPS word, no owner-acts,
    exactly the target fields the list names and one run."""
    ws = (t.get("stops") or "").split(", ")
    stem = t["path"].split(":", 1)[1] if t["path"].startswith("kit:") else None
    fields = boundary_fields(t["path"], ws)
    hit = [w for w in B.SIGN_AGAIN_STOPS if w in ws and not (fields and w == "security-boundary")]
    if hit:
        return "its Stops hold %s, which sign again at every run" % ", ".join(hit)
    if fields:
        named = set(t.get("target") or {})
        missing, extra = [f for f in fields if f not in named], sorted(named - set(fields))
        if "owner-acts" in ws:
            return "its Stops hold owner-acts: a run of a boundary baton never acts for the owner"
        if missing or extra:
            return "a boundary run leaves the floor only when its row names its target fields (%s): %s" % (
                " ".join("%s=" % f for f in fields), "; ".join(
                    (["missing " + " ".join("%s=" % f for f in missing)] if missing else []) +
                    (["not a target field: " + " ".join("%s=" % f for f in extra)] if extra else [])))
        if (t.get("runs") or 1) > 1:
            return "a boundary run is used once: runs: %d" % t["runs"]
        return None
    if "secrets" in ws and stem not in B.PLAN_SECRETS_KITS:
        return "a secrets run of a baton outside the kit batons a plan covers (%s)" % ", ".join(B.PLAN_SECRETS_KITS)
    return None


def approval_row(r, doc, judged):
    """(the approved row {plan, row, cells, touches, prs, cell}, problems) of spec row r in its plan as read at the commit (doc): its
    cells but Link, its parsed touches, each floor one with its reason (`floor`), a boundary run off the floor (`boundary`) and a
    baton's Stops at the default branch (`base`), its PRs. A floor touch the cell does not mark `(signs again)` is refused."""
    p, kp = r["plan"], B.kb_plan_module()
    at = shown("row %s of %s", r["row"], plan_text(p))
    same = [x for x in doc["rows"] if x["id"].lower() == r["row"].lower()]
    if not any(x["id"] == r["row"] for x in same):
        return None, [shown("%s: no such row at that commit", at)]
    if len(same) > 1:
        return None, [shown("%s: rows %s have ids equal ignoring case, so a PR's plan line could name either", at,
                            ", ".join(x["id"] for x in same))]
    row = same[0]
    if row["link"]["dropped"] is not None:
        return None, [shown("%s: dropped at that commit (%s)", at, row["link"]["dropped"])]
    cell, probs = kp.parse_cell(row["touches"], p["repo"])
    if cell is None:
        return None, [shown("%s: no Trust touches cell (`none` when it changes no trust layer)", at)]
    probs = [shown("%s: %s", at, x) for x in probs]
    for t in cell["touches"]:
        if t["stops"] and (stops_problem(t["stops"]) or t["kind"] == "run" and t["stops"] == "removed"):
            probs.append(shown("%s: %s %s", at, t["path"], stops_problem(t["stops"]) or "Stops removed is a baton change's, not a run's"))
        floor = None
        if t["kind"] == "run":
            floor = run_floor(t)
            if not floor and boundary_fields(t["path"], (t["stops"] or "").split(", ")):
                t["boundary"] = True                    # the card says what the owner signed, never the live list
        else:
            if t["repo"].lower() not in judged:          # one read of each repository's config
                judged[t["repo"].lower()] = repo_judges(t["repo"])
            js = judged[t["repo"].lower()]
            if js[0] is None:
                probs.append(shown("%s: %s: %s", at, t["repo"], js[1]))
            elif kp.is_judge(t["path"], js[0]):
                floor = "it judges every later PR in %s (the config, an adapter, the planner, a touch check's input, " \
                        ".vibemaestro/gates/)" % t["repo"]
            if kp.plugin_path(t["path"]):
                floor = floor or "a .claude-plugin path: it chooses the code every machine installs"
            if t["kind"] == "baton":
                k = ("base", t["repo"].lower(), t["path"])  # one read of each baton, as of each repository's config
                judged[k] = judged[k] if k in judged else base_stops(t["repo"], t["path"])
                t["base"], why = judged[k]
                if why:
                    probs.append(shown("%s: %s: its Stops at the default branch cannot be read (%s)", at, t["path"], why))
                lost = stops_dropped(t["base"], t["stops"])
                floor = floor or ("its Stops drop %s, which the default branch holds" % ", ".join(lost) if lost else None)
        if floor:
            t["floor"] = floor
            if not t["again"]:
                probs.append(shown("%s: %s %s is the floor, never covered by a plan signature: %s; mark it (signs again)", at,
                                   t["kind"], t["path"], floor))
    return {"plan": p, "row": r["row"], "cells": kp.row_cells(row), "touches": cell["touches"], "prs": cell["prs"],
            "cell": row["touches"]}, probs


def plan_bound(p, doc):
    """({plan, intent, spec, criteria}, problems) of a plan read at its commit: the intent and the spec its preamble names, each
    {path, sha256} read at that commit, and the spec's acceptance criteria (numbered items)."""
    kp = B.kb_plan_module()
    paths, probs = kp.plan_refs(doc)
    probs = [shown("%s: %s", plan_text(p), x) for x in probs]
    out, text = {"plan": p, "criteria": []}, None
    for key, rel in zip(("intent", "spec"), paths):
        if rel is None:
            continue
        text, why = gh_raw("repos/%s/contents/%s?ref=%s" % (p["repo"], urllib.parse.quote(rel, safe="/"), p["commit"]))
        if text is None:
            probs.append(shown("%s: its %s %s cannot be read at its commit: %s", plan_text(p), key, rel, why))
        out[key] = {"path": rel, "sha256": sha256(text) if text is not None else None}
    if paths[1] is not None and text is not None:
        out["criteria"] = kp.criteria(text)
        if not out["criteria"]:
            probs.append(shown("%s: its spec %s has no acceptance criteria (numbered items under `## %s`)", plan_text(p), paths[1],
                               " or `## ".join(kp.CRITERIA_HEADINGS)))
    return out, probs


def touch_text(t):
    """One touch as the card says it, every character outside ASCII escaped (a lookalike name shows as what it is)."""
    if t.get("kind") == "run":
        s = "run %s%s Stops: %s runs: %s" % (t.get("path"), "".join(" %s=%s" % kv for kv in sorted((t.get("target") or {}).items())),
                                             t.get("stops"), t.get("runs"))
    else:
        s = "%s %s:%s%s%s" % (t.get("kind"), t.get("repo"), t.get("path"), " " + t["object"] if t.get("object") else "",
                              " Stops: " + t["stops"] if t.get("stops") else "")
        s += " (default branch: %s)" % t["base"] if t.get("base") else ""
    s += " (signs again)" if t.get("again") else ""
    return "".join(c if c < "\x80" else "\\u{%x}" % ord(c) for c in s)


def approval_lines(g):
    """What the owner signs, from the approval's own fields: the card the dialog and `log --grants` show."""
    lines = [shown("  Dir:      %s (a merge run from any other project directory is not covered)", g.get("dir")),
             shown("  Until:    %s", g.get("expires"))]
    rows = [r for r in g.get("rows") or [] if isinstance(r, dict)]
    for p in g["plan"]:
        lines.append(shown("  Plan:     %s", plan_text(p)))
        b = next((x for x in g.get("plans") or [] if isinstance(x, dict) and x.get("plan") == p), None)
        if b is not None:
            for k in ("intent", "spec"):
                lines.append(shown("  %-9s %s sha256 %s", k.capitalize() + ":", b[k]["path"], str(b[k]["sha256"])[:12]))
            crit = b.get("criteria") or []
            if len("\n".join(crit).encode("utf-8")) > GRANT_SHOW_MAX or len(crit) > GRANT_SHOW_LINES:
                lines.append(shown("  Criteria: %d, too many to show here: read them in the spec above", len(crit)))
            else:
                lines += [shown("  %s %d. %s", "Criteria:" if i == 1 else "         ", i, c) for i, c in enumerate(crit, 1)]
        for r in [r for r in rows if r.get("plan") == p]:
            ts, prs = r.get("touches") or [], r.get("prs") or 1
            lines.append(shown("  Row %s:%s%s", r.get("row"), " PRs: %d" % prs if prs > 1 else "",
                               "" if ts else " none (it changes no trust layer)"))
            lines += [shown("            %s", touch_text(t)) for t in ts]
    again = [(r, t) for r in rows for t in r.get("touches") or [] if t.get("again") or t.get("floor")]
    if again:
        lines.append(shown("  Signs again (an owner merge, or the owner's dialog at each run; never under this signature):"))
        lines += [shown("    row %s: %s: %s", r.get("row"), touch_text(t), t.get("floor") or "the plan marks it") for r, t in again]
    once = [(r, t) for r in rows for t in r.get("touches") or [] if t.get("kind") in B.kb_plan_module().TOUCH_ONCE_KINDS
            and not (t.get("again") or t.get("floor"))]
    if once:
        lines.append(shown("  Once each (else the owner signs it again at every PR; here the owner reads its path and object, never the diff):"))
        lines += [shown("    row %s: %s: one merge%s", r.get("row"), touch_text(t), "; its content is not checked (the gate could not "
                        "judge it)" if t.get("kind") == "unjudged" else "") for r, t in once]
    bound = [(r, t) for r in rows for t in r.get("touches") or [] if t.get("boundary") and not (t.get("again") or t.get("floor"))]
    if bound:
        lines.append(shown("  Boundary runs (normally the owner signs each run of these; here one run, at the target fields named):"))
        lines += [shown("    row %s: %s: one run", r.get("row"), touch_text(t)) for r, t in bound]
    typed = [(r, t) for r in rows for t in r.get("touches") or [] if t.get("kind") == "run" and not (t.get("again") or t.get("floor"))
             and "secrets" in (t.get("stops") or "").split(", ")]
    if typed:
        lines.append(shown("  The owner types, on the passphrase holder's page, what a baton asks (a value or a file); the GPG passphrase once per "
                           "approval, held at most 24 h (a kit:script-run run is closed to the hold when its script starts, and the "
                           "handover's token hold, after the script, asks the owner again); kit:script-run reads a Vault field with no ask:"))
        lines += [shown("    row %s: %s, %d run(s)", r.get("row"), t.get("path"), t.get("runs") or 1) for r, t in typed]
    return lines


def touch_key(plan, row):
    """The key of one use of a plan row, as the log records it: the plan {repo, path, commit} and the row, never the approval (a
    commit None, as an older kit's charter wrote, gives the key touch_row gives an approval's, so both count the same uses)."""
    at = "@%s" % plan["commit"] if plan.get("commit") is not None else ""
    return "%s:%s%s#%s" % (str(plan.get("repo")).lower(), plan.get("path"), at, str(row).lower())


def once_key(plan, row, t):
    """The use key of one touch of a row that is used once, whatever the row's PRs: the row's key (touch_key) and the touch as JSON
    (its kind, repository, path and object), which never ends in the `/<n>` touch_row reads as a use number."""
    return "%s %s" % (touch_key(plan, row), json.dumps([t.get("kind"), str(t.get("repo")).lower(), t.get("path"), t.get("object")]))


def touch_row(key):
    """A use key without its commit (and its use number): the row's PRs count, so neither an approval signed again (on that commit
    or a later one) nor one pinning the plan at two commits merges a used row again."""
    return re.sub(r"/[0-9]+$", "", re.sub(r"@[0-9a-f]{40}#", "#", key))


def touch_mark(key, n=1):
    """The marker of use n of a row (the first keeps the name it had when a row merged once)."""
    return os.path.join(state_dir(), "touches", sha256(touch_row(key) + ("" if n == 1 else "/%d" % n)))


def touch_uses(key):
    """The use numbers merges took of this row, at any commit of its plan: their markers, or their `touches used` log lines
    (either record says so; a line's key ends `/<n>` past the first use)."""
    used = set(n for n in range(1, TOUCH_PRS_MAX + 1) if os.path.lexists(touch_mark(key, n)))
    try:
        with open(os.path.join(state_dir(), "log.tsv"), encoding="utf-8", errors="backslashreplace", newline="") as f:
            for ln in f.read().split("\n"):
                x = ln.split("\t")[-len(LOG_FIELDS):]
                if len(x) >= 12 and x[1] == "touches" and x[9] == "used" and touch_row(x[11]) == touch_row(key):
                    m = re.search(r"/([0-9]+)$", x[11])
                    used.add(int(m.group(1)) if m else 1)
    except OSError:
        pass
    return used


def take_touch(key, gid, what, prs=1, kind="approval"):
    """A use of a row, taken right before its merge under the approval (`kind`) gid: the first of its `prs` use numbers
    no record names, its marker created with O_EXCL (two merges at once never both get one), then the `touches used` line. The
    number taken, or None when none was left."""
    d = os.path.join(ensure_state(), "touches")
    os.makedirs(d, mode=0o700, exist_ok=True)
    used = touch_uses(key)
    for n in range(1, min(prs, TOUCH_PRS_MAX) + 1):
        if n in used:
            continue
        try:
            os.close(os.open(touch_mark(key, n), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600))
        except FileExistsError:
            continue
        B.log_event(ensure_state(), event="touches", result="used", name="kit:merge-pr", args=[what], signed_by=kind + ":" + gid,
                  output=key if n == 1 else "%s/%d" % (key, n))
        return n
    return None


def approvals_for(repo, path, row):
    """([(approval, its row)] in force, signed from this project directory, that list `row` of the plan {repo, path} at any commit
    (repo None: of any repository), newest first; [(id, why)] of each approval that lists it but is not usable here)."""
    seen = grant_log()
    root, key, _git = project_root()
    here = root or os.path.realpath(os.getcwd())
    try:
        ids = [n[:-len(".json")] for n in os.listdir(grants_dir()) if n.endswith(".json") and GRANT_ID.match(n[:-len(".json")])]
    except OSError:
        ids = []
    found, near = [], []
    for gid in sorted(ids):
        g, state, why = load_grant(gid, seen)
        if g is None and state == "not in force":       # a plan grant left from before the grants were removed: no approval
            continue
        if g is None:
            near.append((gid, why))
            continue
        mine = [r for r in g["rows"] if isinstance(r, dict) and r.get("row") == row and isinstance(r.get("plan"), dict)
                and (repo is None or str(r["plan"].get("repo")).lower() == repo.lower()) and r["plan"].get("path") == path]
        if not mine:
            continue
        if state != "in force":
            near.append((gid, why))
        elif (g.get("dir"), g.get("dir_key")) != (here, key):
            near.append((gid, "approval %s was signed from %s, not from %s" % (gid, g.get("dir"), here)))
        else:
            found += [(g, r) for r in mine]
    return sorted(found, key=lambda x: (str(x[0].get("created")), x[0]["id"]), reverse=True), near


def brain_script():
    """The brain.py of the vibemaestro-brain installed beside this sdlc copy, or None: intake's lookup (intent_branch.brain_script),
    kept here so the owner's guard imports no more of sdlc. This copy is <plugins>/cache/<marketplace>/vibemaestro-sdlc/<version>,
    <plugins>/installed_plugins.json (version 2) lists it as vibemaestro-sdlc@<marketplace>, and the brain's latest entry wins."""
    me = B.plugin_real()
    market_dir = os.path.dirname(os.path.dirname(me))
    if os.path.basename(os.path.dirname(me)) != SDLC or os.path.basename(os.path.dirname(market_dir)) != "cache":
        return None
    try:
        reg = json.loads(read_small(os.path.join(os.path.dirname(os.path.dirname(market_dir)), "installed_plugins.json"),
                                    MAX_REGISTRY, nofollow=False))
        ids, market = (reg["plugins"] if reg.get("version") == 2 else {}), os.path.basename(market_dir)
        if not any(isinstance(x.get("installPath"), str) and os.path.isabs(x["installPath"]) and os.path.realpath(x["installPath"]) == me
                   for x in ids.get("%s@%s" % (SDLC, market), [])):
            return None                                 # a cache-shaped directory the registry does not list as this copy
        e = max((x for x in ids["vibemaestro-brain@%s" % market] if isinstance(x.get("installPath"), str)
                 and os.path.isabs(x["installPath"])), key=lambda x: str(x.get("lastUpdated") or ""))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None
    p = os.path.join(os.path.realpath(e["installPath"]), "scripts", "brain.py")
    return p if os.path.isfile(p) else None

