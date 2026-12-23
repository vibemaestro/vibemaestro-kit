"""The image lane: a PR that only moves an image tag."""
import backends as B
import gate_common as G
import re
import urllib.parse

from merge_guard_parts.domain.constants import KEY_LINE, TAG_RE
from merge_guard_parts.domain.shapes import diff_blocks, plugin_path
from merge_guard_parts.app.pr_reads import match_fold


def lane(a, mcfg, files, paths, V):
    """The image-bump lane's conditions; the new tag when it is one, else None."""
    ib, deny = mcfg["image_bump"], mcfg["deny_globs"]
    tag_files, rev = set(ib["tag_files"]), ib["revision"]
    rev_file = rev["file"] if rev else None
    tree = ib["tree"].rstrip("/") + "/" if ib["tree"] else None

    def in_tree(p):
        return tree is not None and p.startswith(tree)
    outside = [p for p in paths if p not in tag_files and p != rev_file and not in_tree(p)]
    V.cond("lane-files", not outside, "every changed path is a tag file, the revision file or under %s%s"
           % (tree or "(no tree)", ("; not: " + ", ".join(outside[:8])) if outside else ""))
    hits = []
    for p in paths:
        if p in tag_files or p == rev_file or not in_tree(p):
            continue
        neutral = tree + "/".join("-" for _seg in p[len(tree):].split("/"))
        hits += ["%s (%s)" % (p, g) for g in deny if match_fold(g, p) and not match_fold(g, neutral)]
    hits += ["%s (a .claude-plugin path)" % p for p in paths if plugin_path(p)]
    V.cond("lane-deny", not hits, "a file under the tree still meets every deny glob but the tree's own%s"
           % ("; denied: " + ", ".join(hits[:8]) if hits else ""))
    reg = ib["registry"]
    ref = "%s/%s:" % (reg["host"], reg["image"])
    ref_re = re.compile(re.escape(ref) + r"([A-Za-z0-9_][A-Za-z0-9_.-]{0,127})")
    by_path = dict((f.get("filename"), f) for f in files)
    sources = set(f.get("previous_filename") for f in files if f.get("previous_filename"))
    changed_tags = [p for p in sorted(tag_files) if p in by_path]
    olds, pairs, problems = set(), [], []
    for p in sorted(tag_files):
        if p in sources or (p in by_path and by_path[p].get("status") in ("removed", "renamed")):
            problems.append("%s: a tag file is renamed or removed, so its content cannot be proved" % p)
    for p in changed_tags:
        if by_path[p].get("status") in ("removed", "renamed"):
            continue
        patch = by_path[p].get("patch")
        if patch is None:
            problems.append("%s: no patch (too large or binary), so a tag-only change cannot be proved" % p)
            continue
        blocks, uneven = diff_blocks(patch)
        if uneven:
            problems.append("%s: %s" % (p, uneven))
            continue
        for minus, plus in blocks:
            for m in minus:
                olds.update(ref_re.findall(m))
            pairs += [(p, x, y) for x, y in zip(minus, plus)]
    news = set()
    for p, x, y in pairs:
        o = next((t for t in sorted(olds, key=len, reverse=True) if t in x), None)
        if not o:
            problems.append("%s: a changed line holds no old image tag: %s" % (p, x.strip()[:80]))
            continue
        i = x.index(o)
        pre, post = x[:i], x[i + len(o):]
        new = y[len(pre):len(y) - len(post)] if y.startswith(pre) and y.endswith(post) and len(y) >= len(pre) + len(post) else None
        if new is None or new == o or not TAG_RE.fullmatch(new) or y != x.replace(o, new):
            problems.append("%s: a changed line changes more than the image tag: %s" % (p, y.strip()[:80]))
            continue
        kv = KEY_LINE.fullmatch(x)
        anchored = x.count(o) == x.count(ref + o) or bool(kv and kv.group(3) == o)
        if not anchored:
            problems.append("%s: the old tag also stands outside a %s reference or a `key: <tag>` value: %s" % (p, ref, x.strip()[:80]))
            continue
        news.add(new)
    V.cond("lane-tag-only", not problems, "%d changed tag file(s), %d changed line(s)%s"
           % (len(changed_tags), len(pairs), ("; " + "; ".join(problems[:4])) if problems else ", each only the image tag"))
    V.cond("lane-one-tag", len(news) == 1, "new tag(s) %s across %d changed tag file(s) (exactly one is required)"
           % (sorted(news), len(changed_tags)))
    tag = next(iter(news)) if len(news) == 1 else None
    if not rev:
        V.na("lane-revision", "merge.image_bump.revision is not set")
        return tag
    rx, problems = re.compile(rev["pattern"]), []
    if rev_file in sources or (rev_file in by_path and by_path[rev_file].get("status") in ("removed", "renamed")):
        problems.append("%s is renamed or removed" % rev_file)
    elif rev_file in by_path:
        patch = by_path[rev_file].get("patch")
        blocks, uneven = diff_blocks(patch) if patch is not None else ([], "no patch")
        if uneven:
            problems.append("%s: %s" % (rev_file, uneven))
        for minus, plus in blocks:
            for x, y in zip(minus, plus):
                mx, my = rx.search(x), rx.search(y)
                if not (mx and my and x[:mx.start(1)] == y[:my.start(1)] and x[mx.end(1):] == y[my.end(1):]):
                    problems.append("a line of %s changes more than the revision: %s" % (rev_file, y.strip()[:80]))
    try:
        text = B.api_raw("repos/%s/contents/%s?ref=%s" % (a.repo, urllib.parse.quote(rev_file, safe="/"), a.head))
    except G.Infra as e:
        V.unknown("lane-revision", "%s cannot be read at the head: %s" % (rev_file, e))
        return tag
    m = rx.search(text or "")
    value = m.group(1) if m else None
    if value is None:
        problems.append("the revision pattern finds nothing in %s at the head" % rev_file)
    elif tag and not (tag == value or tag.endswith("-" + value)):
        problems.append("the tag %s does not end with the revision %s" % (tag, value))
    V.cond("lane-revision", not problems, "revision %s at the head%s" % (value, ("; " + "; ".join(problems[:4])) if problems else ""))
    return tag


def image(a, reg, registry, tags, V):
    if not tags:
        V.na("image", "no --require-image, and no single new tag in the lane")
        return
    missing, img = [], reg["image"]
    try:
        for tag in sorted(set(tags)):
            exists = registry.tag_exists(img, tag)
            if not exists:
                missing.append(tag)
    except G.Infra as e:
        V.unknown("image", "the registry cannot be read: %s" % e)
        return
    refs = ["%s/%s:%s" % (reg["host"], img, t) for t in sorted(set(tags))]
    V.cond("image", not missing, "%s %s" % (", ".join(refs), "not in the registry" if missing else "in the registry"))
