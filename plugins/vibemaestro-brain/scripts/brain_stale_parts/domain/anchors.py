"""Which anchors an item names and which repository each resolves against: no input or output."""

import re

from brain_stale_parts.domain.constants import LETTERS, HOST, REPO, ANCHOR, URL, BLOCKS_ANCHORS


# --- which anchors ------------------------------------------------------------------------------------------------------------

def own_repo(anchors):
    """The one repository the qualified anchors (`owner/name#N`, a URL) of `anchors` name, None when they name none or several:
    a bare `#N` of the same item resolves against it, since it cannot then be another repository's."""
    repos = set()
    for a in anchors:
        m = parse_anchor(a)
        if m and m[0] and repo_ok(m[0]):
            repos.add(m[0].lower())
    return repos.pop() if len(repos) == 1 else None


def repo_ok(r):
    """`owner/name` with no `.` or `..` segment (`..` as the owner would climb out of `repos/`)."""
    return REPO.fullmatch(r) is not None and not any(p in (".", "..") for p in r.split("/"))


def parse_anchor(a):
    """(repository or None, number) for `#n`, `owner/name#n` or a GitHub issue or PR URL, whole string; None for any other."""
    if not isinstance(a, str):
        return None
    m = ANCHOR.fullmatch(a)
    if m is None:
        m = URL.fullmatch(a)
    return (m.group(1), m.group(2)) if m else None


def label(a, key):
    """What a mark calls an anchor: as written, except a URL, which is long and shows as its `owner/name#n` key."""
    return a if ANCHOR.fullmatch(a) else key


def blocks_anchors(it):
    """The first BLOCKS_ANCHORS `owner/name#N` anchors and GitHub URLs a queue item's `blocks` names, in prose (quoted, in
    brackets, a link, a possessive); a bare `#N` there is a number, not an anchor."""
    return prose_anchors(it.get("blocks"))[:BLOCKS_ANCHORS] if it["id"][0] == "Q" else []


def prose_anchors(text):
    """The `owner/name#N` anchors and GitHub URLs `text` names in prose (quoted, in brackets, a link, a possessive), each issue
    or PR once however it is spelled, in order; a bare `#N` is a number, not an anchor."""
    out, keys = [], []
    for w in (x.strip(",;:.!?") for x in re.split(r"[\s()\[\]<>\"'`]+", str(text or ""))):
        k = anchor_key(w)
        if k and k not in keys:
            out.append(w)
            keys.append(k)
    return out


def anchor_key(a):
    """`owner/name#n` in lower case for an anchor that names a repository `candidates` would look up (as written, or a URL);
    None otherwise."""
    m = parse_anchor(a)
    return ("%s#%s" % m).lower() if m and m[0] and repo_ok(m[0]) else None


def candidates(st):
    """[(item id, anchor as written, key or None)] of the live items of LETTERS in lookup order; key is `owner/name#n` in lower
    case, None for a bare `#n` whose item names no single repository (`own_repo`). An anchor of any other shape is not listed."""
    out = []
    for letter in LETTERS:
        for it in sorted((i for i in st["items"].values() if i["id"][0] == letter and i["status"] == "live"),
                         key=lambda i: int(i["id"][1:])):
            anchors = list(it.get("anchors") or [])
            every = [c for c in it.get("closes") or [] if c not in anchors] + anchors
            default = own_repo(every)                   # a bare #N resolves against the item's own anchors, never its blocks
            every += [b for b in blocks_anchors(it) if b not in every]
            for a in every:
                m = parse_anchor(a)
                if not m:
                    continue
                repo = m[0] or default
                if repo and not repo_ok(repo):
                    continue
                out.append((it["id"], a, ("%s#%s" % (repo, m[1])).lower() if repo else None))
    return out


def distinct(cands, limit):
    keys = []
    for _, _, k in cands:
        if k and k not in keys:
            keys.append(k)
    return keys[:limit], len(keys)


def bare_skipped(cands):
    out = []
    for _, a, k in cands:
        if k is None and a not in out:
            out.append(a)
    return out


def unchecked(cands):
    """[(item id, anchor)] of the live items' anchors that have no repository to resolve against, each pair once, in lookup order."""
    out = []
    for iid, a, k in cands:
        if k is None and (iid, a) not in out:
            out.append((iid, a))
    return out


def bare_warning(anchors):
    """The warning a write prints when `anchors` (the item's, its `closes` among them) hold a bare `#N` and name no single
    repository to resolve it against, else ""."""
    if own_repo([a for a in anchors if isinstance(a, str)]):
        return ""
    bare = []
    for a in anchors:
        m = ANCHOR.fullmatch(a) if isinstance(a, str) else None
        if m and not m.group(1) and a not in bare:
            bare.append(a)
    if not bare:
        return ""
    return ("warning: %s %s not checked for staleness (the item names no single repository to resolve %s against); write %s (a "
            "GitHub issue or PR URL also works)" % (", ".join(bare), "is" if len(bare) == 1 else "are",
                                                    "it" if len(bare) == 1 else "them", ", ".join("owner/name" + a for a in bare)))


def api_argv(key, endpoint, jq):
    """`gh` argv (after `gh`) of one lookup of `owner/name#n` at `issues` or `pulls`, always on github.com."""
    repo, _, n = key.rpartition("#")
    return ["api", "repos/%s/%s/%s" % (repo, endpoint, n)] + HOST + ["--jq", jq]
