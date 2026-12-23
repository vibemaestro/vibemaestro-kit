"""check links: every kb path and plan row a kb document names resolves."""
import kb_index
import os
import re
import sys

from kb_plan_parts.domain.plan_constants import NONE_CELL
from kb_plan_parts.domain.table_cells import _line_of, _plain
from kb_plan_parts.app.plan_text import _front, kb_paths, parse_plan_ref, read_plan
from kb_plan_parts.app.vcs import changed_files


def _read(root, rel):
    try:
        with open(os.path.join(root, *rel.split("/")), encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None


def _docs(root, sub):
    d = os.path.join(root, "kb", sub)
    return ["kb/%s/%s" % (sub, n) for n in sorted(os.listdir(d)) if n.endswith(".md")] if os.path.isdir(d) else []


def link_problems(root):
    """[(file, line, message, [files it points to])] over kb/intent, kb/specs and kb/plans."""
    probs = []
    plans = {}

    def plan_of(p):
        if p not in plans:
            plans[p] = read_plan(root, p) if os.path.isfile(os.path.join(root, *p.split("/"))) else None
        return plans[p]

    def check_ref(src, text, key, value):
        ref = parse_plan_ref(value)
        ln = _line_of(text, key + ":")
        if not ref:
            probs.append((src, ln, "%s: '%s' is not kb/plans/<file>.md#<row id>" % (key, value), []))
            return None
        pl = plan_of(ref[0])
        if pl is None:
            probs.append((src, ln, "%s: %s does not exist" % (key, ref[0]), [ref[0]]))
        elif ref[1] not in {r["id"] for r in pl["rows"]}:
            probs.append((src, ln, "%s: %s has no row '%s'" % (key, ref[0], ref[1]), [ref[0]]))
        return ref

    texts = {}
    for p in _docs(root, "intent") + _docs(root, "specs") + _docs(root, "plans"):
        texts[p] = _read(root, p) or ""
    fronts = {p: _front(t) for p, t in texts.items()}

    def names(src, path):
        """`src` names `path`: in its frontmatter `spec:`, or as a path in its text (whole path, `./` or a relative link)."""
        return path in kb_index.paths_of(fronts[src].get("spec")) or path in {q for q, _a in kb_paths(texts[src], src)}

    for p in _docs(root, "intent") + _docs(root, "specs"):
        t, fm = texts[p], fronts[p]
        for k in fm:
            if k != k.lower() and k.lower() in ("plan", "spec", "issue"):
                probs.append((p, _line_of(t, k + ":"), "frontmatter key '%s' must be written '%s'" % (k, k.lower()), []))
        if fm.get("plan"):
            check_ref(p, t, "plan", fm["plan"])
    for p in _docs(root, "intent"):
        t, fm = texts[p], fronts[p]
        for s in kb_index.paths_of(fm.get("spec")):
            ln = _line_of(t, "spec:")
            if s not in texts:
                probs.append((p, ln, "spec: %s does not exist" % s, [s]))
            elif not names(s, p):
                probs.append((p, ln, "spec: %s does not name this intent back (its Intent: line)" % s, [s]))
    for s in _docs(root, "specs"):
        t = texts[s]
        for m in re.finditer(r"(?m)^[*_ ]*Intent:[*_ ]*(.*)$", t):
            ln = t[:m.start()].count("\n") + 1
            for ip, _a in kb_paths(m.group(1), s):
                if not ip.startswith("kb/intent/"):
                    continue
                if ip not in texts:
                    probs.append((s, ln, "Intent: %s does not exist" % ip, [ip]))
                    continue
                if not names(ip, s):
                    probs.append((s, ln, "Intent: %s does not name this spec (add `spec: %s` to its frontmatter)" % (ip, s), [ip]))
                a, b = parse_plan_ref(fronts[ip].get("plan")), parse_plan_ref(fronts[s].get("plan"))
                if a and b and a != b:
                    probs.append((s, _line_of(t, "plan:"), "plan: %s#%s, but its intent %s says %s#%s" % (b + (ip,) + a), [ip]))
                elif b and not a:
                    probs.append((s, _line_of(t, "plan:"), "plan: is in the spec but not in its intent %s, which is what "
                                  "plan status reads: add `plan: %s#%s` to the intent" % ((ip,) + b), [ip]))
    for p in _docs(root, "plans"):
        pl = plan_of(p)
        if pl is None:
            continue
        ids = {r["id"] for r in pl["rows"]}
        for ln, msg in pl["problems"]:
            probs.append((p, ln, msg, []))
        lines = [(r["line"], " | ".join(r["cells"])) for r in pl["rows"]] + pl["decision_lines"] + pl["head_lines"]
        deps = {r["id"]: r["depends"] for r in pl["rows"]}

        def reach(a, b):
            """row `a` depends on row `b`, directly or through other rows."""
            todo, seen = list(deps.get(a, [])), set()
            while todo:
                x = todo.pop()
                if x == b:
                    return True
                if x not in seen:
                    seen.add(x)
                    todo.extend(deps.get(x, []))
            return False

        live = [r for r in pl["rows"] if "shared" in r["cols"] and not r["link"]["dropped"]]
        for n, a in enumerate(live):
            for b in live[n + 1:]:
                for f in [f for f in a["shared"] if f in b["shared"]]:
                    if a["merge_main"] or b["merge_main"]:
                        continue
                    if not (reach(a["id"], b["id"]) or reach(b["id"], a["id"])):
                        probs.append((p, b["line"], "rows %s and %s share %s but neither depends on the other: order them in "
                                      "Depends on, or mark one `(merge main)` in Shared files" % (a["id"], b["id"], f), []))
        for r in pl["rows"]:
            if r["link"]["empty"]:
                probs.append((p, r["line"], "row %s: its Link cell names no PR (#N), branch (intent/…) or intent (kb/intent/…), "
                              "and is not — or dropped:" % r["id"], []))
            for d in r["depends"]:
                if d not in ids:
                    probs.append((p, r["line"], "row %s depends on '%s', which is not a row of this plan" % (r["id"], d), []))
            if ("current" in r["cols"] and r["current"] is None and _plain(r["current_cell"]).lower() not in NONE_CELL
                    and not r["link"]["dropped"]):
                probs.append((p, r["line"], "row %s: its Current state cell is not pinned to a SHA (@<sha> of origin/main when it "
                              "was read)" % r["id"], []))
            for ip in r["link"]["intents"]:
                if ip in texts:
                    ref = parse_plan_ref(fronts[ip].get("plan"))
                    if ref != (p, r["id"]):
                        probs.append((p, r["line"], "row %s links %s, whose plan: is '%s', not %s#%s"
                                      % (r["id"], ip, fronts[ip].get("plan", ""), p, r["id"]), [ip]))
        for ln, text in lines:
            for q, anchor in kb_paths(_plain(text), p):
                if not os.path.isfile(os.path.join(root, *q.split("/"))):
                    probs.append((p, ln, "%s does not exist" % q, [q]))
                elif anchor and q.startswith("kb/plans/"):
                    tp = plan_of(q)
                    if tp is not None and anchor[1:] not in {x["id"] for x in tp["rows"]}:
                        probs.append((p, ln, "%s has no row '%s'" % (q, anchor[1:]), [q]))
    return probs


def check_links(root, base=None, all_=False, trace=None, guard=None):
    """`trace(plan path, base)` → ([(line, message)], story): the AC trace of a changed plan, red for a story plan; any other plan only
    warns, once, so an older plan on main never turns red. `guard(intent path, base)` → [message]: red lines of an intent changed
    in the change (kb.py: an AC of a story changed without the owner's word)."""
    probs = link_problems(root)
    changed, label = (None, "--all") if all_ else changed_files(root, base)
    fails = olds = 0
    for src, ln, msg, targets in sorted(probs, key=lambda x: (x[0], x[1])):
        hard = changed is None or src in changed or any(t in changed for t in targets)
        fails += hard
        olds += not hard
        sys.stdout.write("%s %s:%d: %s\n" % ("FAIL" if hard else "OLD ", src, ln, msg))
    for p in _docs(root, "plans") if trace else ():
        found, story = trace(p, base) if changed is None or p in changed else ([], False)
        for ln, msg in found if story else ():
            sys.stdout.write("FAIL %s:%d: plan trace: %s\n" % (p, ln, msg))
            fails += 1
        if found and not story:
            sys.stdout.write("WARNING %s:%d: plan trace: %d finding(s), the first: %s (not a story plan: nothing red; "
                             "kb.py check plan lists them)\n" % (p, found[0][0], len(found), found[0][1]))
    for p in _docs(root, "intent") if guard and changed is not None else ():
        for msg in guard(p, base) if p in changed else ():
            sys.stdout.write("FAIL %s:1: %s\n" % (p, msg))
            fails += 1
    sys.stdout.write("links: %d failing, %d in unchanged files · base: %s\n" % (fails, olds, label))
    return 65 if fails else 0
