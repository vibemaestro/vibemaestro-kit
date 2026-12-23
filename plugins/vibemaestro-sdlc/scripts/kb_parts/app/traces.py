"""The checks of a real-run record and of a plan, and the stories they trace."""
import kb_index
import kb_plan as plans
import os
import re
import sys

from kb_parts.domain.shapes import (
    AC_ITEM_RX, CARD_AC, FENCE_RX, PLAN_DELIVERS_RX, PLAN_OLD_COLS, PLAN_OLD_MSG, PLAN_ROW_RX, RUN_FIELD_RX, TITLE_MAX,
    TRACE_RX, UTC_RX, _prose, _quoted, criteria, spec_is_v2, spec_sections, story_ac_ids, story_trace_v2)
from kb_parts.app.repository import _repo_rel, die, placeholder_marks
from kb_parts.app.intents import plan_rows_changed, size_finding


def real_run_problems(text, sp):
    """[problem] of a real-run record: the frontmatter names the story (`story:`) and the AC ids (`ac:`), and each `## Run <n>`
    section has a `Command:`, a `UTC:` time, a `Run log id:` and a fenced output excerpt. A blank still holding the placeholder is
    missing. Whether the command ran, or the id exists in a log, the machine cannot tell: the owner reads the record."""
    marks = placeholder_marks(sp)

    def blank(v):
        v = (v or "").replace("`", "").strip()
        return not v or any(m in v for m in marks)

    fm = kb_index.front_block(text.splitlines())[0]
    probs = ["the frontmatter has no `story:` (the story's intent path, its `key:` or `#<issue>`)"] if blank(fm.get("story")) else []
    if blank(fm.get("ac")) or not re.search(r"\bAC\d+\b", fm["ac"]):
        probs.append("the frontmatter has no `ac:` naming the AC ids the run shows (AC<n>, AC<m>)")
    runs = [(n, b) for n, b in spec_sections(text) if re.match(r"run(?![a-z])", n.lower())]
    if not runs:
        probs.append("no `## Run <n>` section: each command run is one")
    for name, body in runs:
        got, shot, fenced = {}, False, False
        for ln in body:
            if FENCE_RX.match(ln):
                fenced = not fenced
            elif fenced:
                shot = shot or not blank(ln)
            else:
                m = RUN_FIELD_RX.match(ln)
                if m:
                    got.setdefault(m.group(1), m.group(2))
        probs += ["`## %s` has no `%s:` line" % (name, f) for f in ("Command", "UTC", "Run log id") if blank(got.get(f))]
        if not blank(got.get("UTC")) and not UTC_RX.fullmatch(got["UTC"].replace("`", "").strip()):
            probs.append("`## %s`: `UTC:` is not a UTC time (YYYY-MM-DDTHH:MM:SSZ)" % name)
        if not shot:
            probs.append("`## %s` has no output excerpt (a fenced block)" % name)
    return probs


def real_run_need(root, rel, fm):
    """Why the story intent `rel` (frontmatter `fm`) asks a real run, or None: a `baton` or `run` touch in a row, not dropped, of a
    plan that names it (its `plan:`, or a plan whose `Intent:` or `Spec:` line names it), or `real_run: required` in the
    frontmatter of its spec."""
    specs = kb_index.paths_of(fm.get("spec"))
    linked = [p for p, _a in plans.kb_paths(fm.get("plan") or "")]
    for pr in dict.fromkeys(linked + plans._docs(root, "plans")):
        doc = plans.read_plan(root, pr)
        if doc is None:
            continue
        (ip, sp_path), _p = plans.plan_refs(doc)
        if pr not in linked and ip != rel and sp_path not in specs:
            continue
        for r in doc["rows"]:
            kinds = [(t.split() or [""])[0].lower() for t in (r["touches"] or "").replace("`", "").split(";")]
            if not r["link"]["dropped"] and ("baton" in kinds or "run" in kinds):
                return "its plan %s row %s holds a %s touch" % (pr, r["id"], "baton" if "baton" in kinds else "run")
    for sp_path in specs:
        text = plans._read(root, sp_path)
        if text and kb_index.front_block(text.split("\n"))[0].get("real_run", "").strip().lower() == "required":
            return "its spec %s says `real_run: required`" % sp_path
    return None


def check_real_runs(root, cfg):
    """rc 65 (the lines on stderr) when a record kb/records/*-real-run.md misses a field, or a story intent `status: done` that
    asks a real run has no record naming it; 0 otherwise. A record names a story by its `story:` value: the intent's path, its
    `key:` or `#<its issue>`. A task or bug intent, an open story and a story that asks no real run are not judged."""
    rdir, idir = os.path.join(root, "kb", "records"), os.path.join(root, "kb", "intent")
    probs, recs = [], {}
    for n in sorted(os.listdir(rdir)) if os.path.isdir(rdir) else []:
        text = plans._read(root, "kb/records/" + n) if n.endswith("-real-run.md") else None
        if text is None:
            continue
        probs += [("kb/records/" + n, why) for why in real_run_problems(text, cfg["tokens"]["spec"])]
        for v in kb_index.front_block(text.split("\n"))[0].get("story", "").replace(",", " ").split():
            recs.setdefault(v, "kb/records/" + n)
    for n in sorted(os.listdir(idir)) if os.path.isdir(idir) else []:
        rel = "kb/intent/" + n
        text = plans._read(root, rel) if n.endswith(".md") else None
        fm = kb_index.front_block(text.split("\n"))[0] if text else {}
        why = real_run_need(root, rel, fm) if fm.get("type") == "story" and fm.get("status") == "done" else None
        if not why:
            continue
        rec = next((recs[v] for v in (rel, fm.get("key"), "#" + fm["issue"] if fm.get("issue") else None) if v in recs), None)
        if rec:
            sys.stdout.write("real-run: %s has its record %s\n" % (rel, rec))
        else:
            probs.append((rel, "status is done, but no kb/records/<date>-<slug>-real-run.md names this story (%s); write one "
                          "(kb.py new real-run <slug>) with `story: %s`" % (why, rel)))
    if probs:
        sys.stderr.write("kb: real-run check failed (%d problem(s)):\n%s\n" % (len(probs), "\n".join("- %s: %s" % pw for pw in probs)))
        return 65
    return 0


def _story_intent(root, rel, by_line):
    """(intent path, its text) of the first story among the intents tied to the spec `rel`: those in `by_line` (named by an
    `Intent:` line) and every intent whose `spec:` names it; a task intent tied to the same spec never hides it. None when no
    intent says `type: story`."""
    idir = os.path.join(root, "kb", "intent")
    cands = by_line + (["kb/intent/" + n for n in sorted(os.listdir(idir)) if n.endswith(".md")] if os.path.isdir(idir) else [])
    for ip in cands:
        try:
            with open(os.path.join(root, ip), encoding="utf-8") as f:
                itext = f.read()
        except (OSError, UnicodeDecodeError):
            continue
        fm = kb_index.front_block(itext.split("\n"))[0]
        if fm.get("type") == "story" and (ip in by_line or rel in kb_index.paths_of(fm.get("spec"))):
            return ip, itext
    return None


def story_problems(text, path, root, sp):
    """(problems, out-of-scope warnings, number of AC) of a spec whose intent says `type: story`; None for any other spec, which
    keeps the shape rules alone. The intent is the one its `Intent:` line names or one whose `spec:` names it, the first of
    them that is a story (a dropped `Intent:` line, or a task intent tied to the same spec, does not hide a story). The AC ids
    are the story's (story_ac_ids). A v2 spec is traced by story_trace_v2; the fourth item is warnings `--strict` keeps."""
    m = re.search(r"(?m)^[*_ ]*Intent:[*_ ]*(.*)$", text)
    by_line = [p for p, _a in plans.kb_paths(m.group(1)) if p.startswith("kb/intent/")][:1] if m else []
    found = _story_intent(root, _repo_rel(path, root), by_line)
    if not found:
        return None
    ip, itext = found
    secs = dict(spec_sections(text))
    ids = story_ac_ids(itext)
    if spec_is_v2(text, sp):
        return story_trace_v2(secs, ip, ids, sp)
    out = [] if ids else ["the intent %s lists no AC (`1. **AC<n>: …**` items under `## %s`)" % (ip, CARD_AC)]
    goal = set(AC_ITEM_RX.findall(_prose(secs.get(sp["goal"], []))))
    out += ["AC%s of the intent is missing from `## %s` (a dropped AC: an AC leaves only by the owner's decision)" % (n, sp["goal"])
            for n in ids if n not in goal]
    items, named = criteria(secs.get(sp["criteria"], [])), set()
    for i, it in enumerate(items, 1):
        if i < len(items) and not re.search(TRACE_RX.pattern + r"\s*$", it.strip()):
            out.append("criterion %d does not end `→ AC<n>[, AC<m>]`: name the AC it proves" % i)
        for a in re.findall(r"AC(\d+)", " ".join(TRACE_RX.findall(it))):
            named.add(a)
            if a not in ids:
                out.append("criterion %d names AC%s, which is not an AC of the intent" % (i, a))
    out += ["AC%s is named by no criterion" % n for n in ids if n in goal and n not in named]
    body = secs.get(sp["out_of_scope"], [])
    lines = criteria(body) or [ln for ln in body if ln.strip()]
    warns = ["out-of-scope line `%s` holds neither the owner's quote (`\"…\"`) nor a page decision id "
             "(`(page decision <id> (<key>))`)" % " ".join(ln.split())[:80]
             for ln in lines if re.sub(r"^[-*+]\s+|\.$", "", ln.strip()).casefold() != "none" and not _quoted(ln)]
    return out, warns, len(ids), []


def plan_is_old(doc):
    """A plan whose row table has a column of the earlier shape (Must be true, Acceptance, Current state, Shared files, Model):
    a header kb_plan reads as `must` that is not `Delivers` is the earlier Must be true, in any language its COLUMNS know."""
    return any(r["cols"] & PLAN_OLD_COLS or any(k == "must" and _header_word(h) != "delivers"
                                                 for h, k in zip(r["header"], plans.header_keys(r["header"]))) for r in doc["rows"])


def _header_word(cell):
    """A header cell as kb_plan._header_key reads it: plain, its parentheses and `@…` dropped, lower case."""
    return re.sub(r"\(.*?\)|@\S*", "", plans._plain(cell)).strip().lower()


def plan_trace(root, rel, sp, base=None, focus="warn"):
    """([(line, message)], story, AC ids, warnings) of the plan `rel`'s AC trace (`story`: the spec's intent says `type: story`, which
    makes the findings red; any other plan only warns): every row's Must be true starts `Delivers AC<n>[, AC<m>]:` or
    `enabling: <reason>`, each id is an AC of the spec the plan's `Spec:` line names (its `## Mục tiêu` list), each AC is delivered
    by a row not dropped, and the frontmatter has `focus:` (a problem when `intake.focus` is `required`, a warning in `warn`, nothing in `off`; the
    warnings are `[(line, message)]`, never red). The `check links` problems are not here: `check plan` adds them."""
    doc, text = plans.read_plan(root, rel), plans._read(root, rel)
    if doc is None or text is None:
        return [(1, "cannot read %s" % rel)], False, [], []
    (ip, spec), rp = plans.plan_refs(doc)
    found = _story_intent(root, spec, [ip] if ip else [])
    story = found is not None
    probs = [(1, m) for m in rp if "kb/specs/" in m]
    warns = []
    if focus != "off" and not kb_index.front_block(text.split("\n"))[0].get("focus"):
        (probs if focus == "required" else warns).append((1, "the frontmatter has no `focus: P<n>`"))
    stext = plans._read(root, spec) if spec else None
    if spec and stext is None:
        probs.append((1, "the spec %s cannot be read" % spec))
    v2 = stext is not None and spec_is_v2(stext, sp)          # a v2 spec points to the story's AC: they are read there
    ids = story_ac_ids(found[1]) if v2 and found else list(dict.fromkeys(
        AC_ITEM_RX.findall(_prose(dict(spec_sections(stext or "")).get(sp["goal"], [])))))
    if stext is not None and not ids:
        probs.append((1, "the story %s lists no numbered AC" % found[0] if v2 and found else
                      "the spec %s lists no AC (`1. **AC<n>: …**` items under `## %s`)" % (spec, sp["goal"])))
    if not doc["rows"]:
        probs.append((1, "the plan has no row table (a header with Row and Link columns)"))
    delivered, dropped = set(), {}
    for r in doc["rows"]:
        m = (PLAN_DELIVERS_RX if v2 else PLAN_ROW_RX).match(r["must"])
        if not m:
            probs.append((r["line"], "row %s: Must be true starts neither `Delivers AC<n>[, AC<m>]:` nor `enabling: <reason>`%s"
                                     % (r["id"], " (a Delivers cell: `AC<n>[, AC<m>]`)" if v2 else "")))
            continue
        for n in re.findall(r"(?i)AC(\d+)", m.group(1) or ""):
            if stext is not None and ids and n not in ids:
                probs.append((r["line"], "row %s: Delivers AC%s, which is not an AC of %s" % (r["id"], n, found[0] if v2 and found else spec)))
            if r["link"]["dropped"]:
                dropped.setdefault(n, []).append(r["id"])
            else:
                delivered.add(n)
    if story and plan_rows_changed(root, rel, base):
        if plan_is_old(doc):
            probs.append((1, PLAN_OLD_MSG))
        for r in doc["rows"]:
            t = r["title"]
            bad = ("has no Title column" if t is None else "has an empty Title" if not t.strip() else
                   "has a Title over %d characters" % TITLE_MAX if len(t.strip()) > TITLE_MAX else
                   "has a Title on more than one line" if re.search(r"<br\s*/?>", t, re.I) else
                   "has a backtick in its Title" if "`" in t else None)
            if bad:
                probs.append((r["line"], "row %s %s (a short outcome, one line, at most %d characters, no code)" % (r["id"], bad, TITLE_MAX)))
    for n in ids:
        if n not in delivered:
            probs.append((1, "AC%s is delivered by no row that is not dropped%s" % (
                n, " (only by dropped row %s)" % ", ".join(dropped[n]) if n in dropped else "")))
    return probs, story, ids, warns


def cmd_check_plan(root, target, cfg):
    path = target if "/" in target or target.endswith(".md") else os.path.join(root, "kb", "plans", target + ".md")
    path = path if os.path.isabs(path) else os.path.join(os.getcwd(), path)
    if not os.path.isfile(path):
        return die("cannot read %s" % path, 66)
    rel = _repo_rel(path, root)
    size = size_finding("plan", path, cfg)
    if size and size[0]:
        sys.stderr.write("kb: %s does not pass the plan size (1 problem):\n- %s\n" % (rel, size[1]))
        return 65
    if size:
        sys.stdout.write("WARNING %s: %s\n" % (rel, size[1]))
    found, story, ids, warns = plan_trace(root, rel, cfg["tokens"]["spec"], None, cfg["intake"]["focus"])
    for ln, m in warns:
        sys.stdout.write("WARNING %s:%d: %s\n" % (rel, ln, m))
    found = found + [(ln, "links: " + m) for src, ln, m, _t in plans.link_problems(root) if src == rel]
    if found and story:
        sys.stderr.write("kb: %s does not pass the plan trace (%d problem(s)):\n%s\n" % (rel, len(found), "\n".join("- line %d: %s" % f for f in found)))
        return 65
    for ln, m in found:
        sys.stdout.write("WARNING %s:%d: %s (red only for a plan whose intent says type: story)\n" % (rel, ln, m))
    doc = plans.read_plan(root, rel)
    if story and doc and plan_is_old(doc) and not plan_rows_changed(root, rel):
        sys.stdout.write("WARNING %s: the earlier plan columns: a WARNING while its row cells are unchanged (a Link cell and the "
                         "Decisions do not count); once one changes, it takes the lean columns\n" % rel)
    sys.stdout.write("%s passes the plan trace.\n" % rel if not found else "%s: %d finding(s) as WARNING, none red: not a story plan.\n" % (rel, len(found)))
    if ids and not found:
        nums = sorted(int(n) for n in ids)
        span = "AC%d to AC%d" % (nums[0], nums[-1]) if nums == list(range(nums[0], nums[-1] + 1)) and len(nums) > 1 else ", ".join("AC" + n for n in ids)
        sys.stdout.write("plan: %d AC (%s), each delivered by a row that is not dropped.\n" % (len(ids), span))
    return 0
