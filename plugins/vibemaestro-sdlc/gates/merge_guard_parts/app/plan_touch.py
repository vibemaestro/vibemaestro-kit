"""touches: a change to the guard's inputs that an approved plan row covers."""
import backends as B
import gate_common as G
import urllib.parse

from merge_guard_parts.domain.shapes import plugin_path, sha256
from merge_guard_parts.domain.ci_runs import label
from merge_guard_parts.domain.approval import PLAN_LINE, change_text, covers
from merge_guard_parts.app.pr_reads import pr_view

# Set by merge_guard.py when it loads: its handle.
M = None


def trust_changes(a, T, files):
    """The PR's trust-layer changes, each {kind, repo, path, object, stops, why, never}: every denied path (its kind by the path
    table, a baton's Stops read at the head) and every finding of a judged red touch check. `never` names why no plan signature
    covers it, None when a row may declare it: the floor (a path that judges a later PR, a `.claude-plugin` path, a signing-rules
    finding of kind other, a baton whose head drops a SIGN_AGAIN_STOPS word its base holds), and what no check vouches for (a run
    another workflow made, a red check with no block, an `owner-merge` finding, the `other` of a v1 block, a kind no row declares,
    the path `-`, a `boundary` or `unjudged` finding of a secret or of no object)."""
    BT, KP = T.modules()
    judged, out = KP.judges(T.cfg), []
    prev = dict((f.get("filename"), f.get("previous_filename")) for f in files if f.get("previous_filename"))
    touched = set(p.casefold() for f in files for p in (f.get("filename"), f.get("previous_filename")) if p)
    gone = set(prev.values()) | set(f.get("filename") for f in files if f.get("status") == "removed")

    def stops_at(p, ref):
        return BT.stops_of(B.api_raw("repos/%s/contents/%s?ref=%s" % (a.repo, urllib.parse.quote(p, safe="/"), ref)) or "")

    def add(kind, path, obj, stops, why, never=None):
        if KP.is_judge(path, judged):
            never = "it judges a later PR: the floor"
        elif plugin_path(path):
            never = "a .claude-plugin path: the floor"
        elif never is None and (kind == "baton" or KP.touch_kind(path) == "baton"):   # its base's Stops, read at the base tip
            base = stops_at(prev.get(path) or path, T.base_sha) or ""
            lost = BT.stops_dropped(base, stops if kind == "baton" else None)
            never = "its head drops %s, which its base's Stops (%s) hold: the floor" % (", ".join(lost), base) if lost else None
        out.append({"kind": kind, "repo": a.repo, "path": path, "object": obj, "stops": stops, "why": why, "never": never})
    for p in T.denied:
        kind, stops = KP.touch_kind(p), None
        if kind == "baton" and p in gone:
            stops = "removed"
        elif kind == "baton":
            stops = stops_at(p, a.head)
            kind = kind if stops is not None else "other"
        add(kind, p, None, stops, "a denied path")
    for name, r in T.foreign:
        add("other", label(r), None, None, "a run of %s that %s did not make" % (name, T.inputs[name]["workflow"]),
            "the check cannot be believed")
    seen = set()
    # a red run beside a green job of the same name (the PR's own workflow can add one) is not judged, but its v3 block still speaks
    beside = [(n, r) for n, r, e in T.unsettled if e == "failure"]
    for name, r in T.judged + beside:
        rid = (r.get("run") or {}).get("id")
        if not T.own(r, name) or rid in seen:
            continue
        seen.add(rid)
        found, why, ver = M.touch_block(a, rid)
        if (name, r) in beside and ver != 3:
            continue
        if found is None:
            T.refused += [why] if ver == 3 else []
            add("other", label(r), None, None, "red, and %s" % why, "the check cannot be believed")
        flow = T.inputs[name]["workflow"]               # one run, and one block, for every check of that workflow
        own = [p for p in [flow] + [p for v in T.inputs.values() if v["workflow"] == flow for p in v["paths"]]
               if ver == 3 and p.casefold() in touched]
        if found and own:                               # the PR can write the block itself: its words are not the gate's
            T.refused.append("this PR changes %s, which %s runs from" % (", ".join(own), name))
        for k, p, o, s, *word in found or []:
            T.words += [] if own else word
            once = k in KP.TOUCH_ONCE_KINDS
            never = ("the check could not judge it, or judged it a secret (owner-merge)" if k == "owner-merge" else
                     "of no kind a row declares" if k == "test" or k not in KP.TOUCH_KINDS else "a finding of no path" if p == "-" else
                     "kind %s, a finding of no object" % k if once and o == "-" else
                     "kind %s, a finding of a secret: the floor" % k if once and KP.secret_touch(p, o) else
                     "kind %s of a trust-touches v1 block or of signing-rules, which never write it" % k
                     if once and (ver == 1 or name == "signing-rules") else
                     "a signing-rules finding of kind other changes who signs: the floor" if k == "other" and name == "signing-rules"
                     else "kind other of a trust-touches v1 block, where what a check could not judge reads the same"
                     if k == "other" and ver == 1 else None)
            add(k, p, None if o == "-" else o, None if s == "-" else s, "a finding of %s" % name, never)
    return out


def plan_doc(a, KP, repo, path, ref):
    """The plan `path` of `repo` parsed at `ref` (None: its default branch), or None when it is not there."""
    text = B.api_raw("repos/%s/contents/%s%s" % (repo, urllib.parse.quote(path, safe="/"), "?ref=" + ref if ref else ""))
    return KP.read_plan_text(text, path) if text is not None else None


def file_sha(repo, path, ref):
    """sha256 of a file's bytes at `ref` (None: the default branch), None when it is not there."""
    q = "repos/%s/contents/%s%s" % (repo, urllib.parse.quote(path, safe="/"), "?ref=" + ref if ref else "")
    rc, out, err = B.gh(["api", "-H", "Accept: application/vnd.github.raw", q], raw=True)
    if rc != 0 and "HTTP 404" not in err:
        raise G.Infra("gh api %s failed: %s" % (q, err[:200]))
    return sha256(out) if rc == 0 else None


def once_keys(BT, KP, r, changes):
    """The use key of each touch of row r, of a kind used once, that covers a change (baton's once_key), each key once: two runs
    of a check can name one finding, which is one use."""
    return list(dict.fromkeys(BT.once_key(r["plan"], r["row"], t) for c in changes if c["kind"] in KP.TOUCH_ONCE_KINDS
                              and not c["never"] for t in [t for t in r.get("touches") or [] if isinstance(t, dict) and covers(t, c)][:1]))


def under(a, T, g, r, changes):
    """Why the approval g's row r does not cover every change (empty when it does)."""
    BT, KP = T.modules()
    p, row = r["plan"], r["row"]
    why, at = [], "%s %s @ %s" % (p["repo"], p["path"], p["commit"][:12])
    bound = [x for x in g.get("plans") or [] if isinstance(x, dict) and x.get("plan") == p]
    if g.get("v") != 2 or len(bound) != 1:
        return ["approval %s binds no intent, spec or row cells (signed before a plan signature bound them): sign the plan again"
                % g["id"]]
    sides = [("the default branch's tip", None)] + ([("the PR's head", a.head)] if p["repo"].lower() == a.repo.lower() else [])
    for side, ref in sides:                             # the plan as signed: its intent, its spec and the row's cells but Link
        doc = plan_doc(a, KP, p["repo"], p["path"], ref)
        if doc is None and ref is None and len(sides) == 2:     # a new plan this PR carries (a 404 at the tip): its head alone
            continue
        same = [x for x in (doc or {}).get("rows") or [] if x["id"].lower() == row.lower()]
        if doc is None or [x["id"] for x in same] != [row]:
            why.append("row %s is not one row of the plan at %s%s" % (
                row, side, "" if ref else " (merge %s %s there first)" % (p["repo"], p["path"])))
            continue
        if same[0]["link"]["dropped"] is not None:
            why.append("row %s is dropped at %s (%s)" % (row, side, same[0]["link"]["dropped"]))
        moved = [] if KP.row_cells(same[0]) == r.get("cells") else ["row %s's cells" % row]
        for key, rel in zip(("intent", "spec"), KP.plan_refs(doc)[0]):
            if rel != bound[0][key]["path"] or file_sha(p["repo"], rel, ref) != bound[0][key]["sha256"]:
                moved.append("its %s %s" % (key, bound[0][key]["path"]))
        if moved:
            why.append("the plan changed since the owner signed it (%s, at %s): sign it again" % (", ".join(moved), side))
    used, prs = BT.touch_uses(BT.touch_key(p, row)), r.get("prs") or 1
    if len(used) >= prs:
        why.append("an earlier merge used row %s of %s (%d of its PRs: %d)" % (row, at, len(used), prs))
    why += ["an earlier merge used touch %s of row %s of %s (each is used once)" % (k.split(" ", 1)[1], row, at)
            for k in once_keys(BT, KP, r, changes) if BT.touch_uses(k)]
    ts = [t for t in r.get("touches") or [] if isinstance(t, dict)]
    for c in changes:
        hit = [t for t in ts if covers(t, c)]
        if c["never"]:
            why.append("%s (%s): %s, never covered by a plan signature" % (change_text(c), c["why"], c["never"]))
        elif not hit:
            why.append("%s (%s): not a touch of row %s at %s" % (change_text(c), c["why"], row, p["commit"][:12]))
        elif any(t.get("again") or t.get("floor") for t in hit):      # a mark holds, whatever other touch also names it
            why.append("%s (%s): row %s marks it (signs again): the owner merges it" % (change_text(c), c["why"], row))
    return why


def touches(a, T, files, V):
    """The condition `touches`: every trust-layer change is a touch of the row the PR names, under an approval in force."""
    if not T.known or T.denied is None:
        V.unknown("touches", "the runs or the changed files are not known")
        return
    changes = T.changes = trust_changes(a, T, files)
    if not changes:
        V.cond("touches", True, "no trust-layer change (no denied path, no red touch check, no foreign run)")
        return
    listed = ["%s (%s)" % (change_text(c), c["why"]) for c in changes]

    # a line that is not a plan row (the CI planner's `plan: 8/45 suites`) is no plan line
    named = [ln.strip() for ln in (pr_view(a, "body").get("body") or "").split("\n") if PLAN_LINE.fullmatch(ln.strip())]
    m = PLAN_LINE.fullmatch(named[0]) if len(named) == 1 else None
    if not m:
        V.cond("touches", False, "%d trust-layer change(s), and the body has %d plan-row line(s), not one `plan: [<owner/repo>:]"
               "kb/plans/<name>.md#<row>`: an owner merge" % (len(changes), len(named)), listed)
        return
    BT, KP = T.modules()
    repo, path, row = m.group(1) or a.repo, m.group(2), m.group(3)
    found, near = BT.approvals_for(repo, path, row)
    first = None
    for g, r in found:
        why = under(a, T, g, r, changes)
        if not why:
            T.used = {"approval": g["id"], "key": BT.touch_key(r["plan"], row), "row": row, "prs": r.get("prs") or 1,
                      "once": once_keys(BT, KP, r, changes),
                      "covered": [[c["kind"], c["repo"], c["path"], c["object"], c["stops"]] for c in changes]}
            V.cond("touches", True, "%d trust-layer change(s), each a touch of row %s, approval %s at %s" % (
                len(changes), row, g["id"], r["plan"]["commit"][:12]), listed)
            return
        first = first or (g, why)
    if not found:
        V.cond("touches", False, "%d trust-layer change(s), and no approval in force signed from this directory lists row %s of "
               "%s %s: an owner merge" % (len(changes), row, repo, path), listed + [w for _g, w in near])
        return
    V.cond("touches", False, "%d trust-layer change(s) not covered by approval %s of row %s: an owner merge" % (
        len(changes), first[0]["id"], row), first[1])
