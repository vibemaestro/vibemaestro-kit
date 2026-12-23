"""Reading the world: each read once per process, and the pull requests, refs and trees of a repository."""
import gate_common as G
import urllib.parse

from gh_write_parts.domain.constants import HEAD_RE, VIEWER_ID_QUERY, VIEWER_QUERY
from gh_write_parts.app.failures import NotFound
from gh_write_parts.app.github import api, get


class World:
    """Reads, each once per process."""
    def __init__(self):
        self.cache = {}

    def read(self, path, pages=False):
        if path not in self.cache:
            try:
                self.cache[path] = get(path, pages)
            except NotFound:
                self.cache[path] = None
        return self.cache[path]

    def viewer(self):
        if "\0viewer" not in self.cache:
            u = api("POST", "graphql", {"query": VIEWER_QUERY})
            login = ((u.get("data") or {}).get("viewer") or {}).get("login") if isinstance(u, dict) else None
            if not isinstance(login, str) or not login:
                raise G.Infra("the GraphQL viewer read gave no login")
            self.cache["\0viewer"] = login
        return self.cache["\0viewer"]

    def viewer_id(self):
        """(login, database id) of the viewer: the noreply address of a commit file-pr makes is <id>+<login>@users.noreply."""
        if "\0viewer-id" not in self.cache:
            u = api("POST", "graphql", {"query": VIEWER_ID_QUERY})
            v = ((u.get("data") or {}).get("viewer") or {}) if isinstance(u, dict) else {}
            login, did = v.get("login"), v.get("databaseId")
            if not isinstance(login, str) or not login or not isinstance(did, int) or isinstance(did, bool) or did <= 0:
                raise G.Infra("the GraphQL viewer read gave no login and id")
            self.cache["\0viewer-id"] = (login, did)
        return self.cache["\0viewer-id"]


def q(s):
    return urllib.parse.quote(s, safe="")


def open_prs_from(w, repo, branch, base, state="open"):
    """The pull requests of repo from its own branch into base (GitHub filters by owner:branch; base is checked here too)."""
    owner = repo.split("/")[0]
    got = w.read("repos/%s/pulls?state=%s&head=%s&base=%s&per_page=100" % (repo, state, q("%s:%s" % (owner, branch)), q(base)),
                 pages=True) or []
    return [x for x in got if isinstance(x, dict) and ((x.get("head") or {}).get("ref") == branch)
            and ((x.get("base") or {}).get("ref") == base)]


def ref_tip(w, repo, branch):
    """The SHA the branch points at, or None when there is no such branch (git/ref/ is an exact match, not a prefix)."""
    ref = w.read("repos/%s/git/ref/heads/%s" % (repo, branch))
    return ((ref or {}).get("object") or {}).get("sha") if isinstance(ref, dict) else None


def tree_entry(w, repo, commit, path):
    """(entry or None, the commit's root tree) for path at commit, read one tree at a time. The entry is the tree's own
    dict (mode, type, sha); a path whose parent is not a directory answers an entry with type "blocked"."""
    c = w.read("repos/%s/git/commits/%s" % (repo, commit))
    root = ((c or {}).get("tree") or {}).get("sha") if isinstance(c, dict) else None
    if not isinstance(root, str) or not HEAD_RE.fullmatch(root):
        raise G.Infra("commit %s of %s gave no tree" % (commit, repo))
    tree, segs = root, path.split("/")
    for k, seg in enumerate(segs):
        listing = w.read("repos/%s/git/trees/%s" % (repo, tree))
        if not isinstance(listing, dict) or not isinstance(listing.get("tree"), list) or listing.get("truncated"):
            raise G.Infra("tree %s of %s cannot be read whole" % (tree, repo))
        hit = next((x for x in listing["tree"] if isinstance(x, dict) and x.get("path") == seg), None)
        if hit is None:
            return None, root
        if k == len(segs) - 1:
            return hit, root
        if hit.get("type") != "tree":
            return dict(hit, type="blocked"), root
        tree = hit.get("sha")
    return None, root


def tree_drift(w, repo, base_commit, commit, path):
    """What the commit changed besides the one path: the two trees are read level by level along the path, and every
    listing must match the base's apart from the entry on the path (a new directory holds only that entry)."""
    def root_of(c):
        o = w.read("repos/%s/git/commits/%s" % (repo, c))
        return ((o or {}).get("tree") or {}).get("sha") if isinstance(o, dict) else None

    def listing(tree):
        if tree is None:
            return {}
        got = w.read("repos/%s/git/trees/%s" % (repo, tree))
        if not isinstance(got, dict) or not isinstance(got.get("tree"), list) or got.get("truncated"):
            raise G.Infra("tree %s of %s cannot be read whole" % (tree, repo))
        return {x.get("path"): (x.get("mode"), x.get("type"), x.get("sha")) for x in got["tree"] if isinstance(x, dict)}
    out, old, new, segs = [], root_of(base_commit), root_of(commit), path.split("/")
    if not old or not new:
        raise G.Infra("commit %s or %s of %s gave no tree" % (base_commit, commit, repo))
    for n, seg in enumerate(segs):
        a, b = listing(old), listing(new)
        moved = sorted(k for k in set(a) | set(b) if k != seg and a.get(k) != b.get(k))
        if moved:
            out.append("the commit also changes %s" % ", ".join("/".join(segs[:n] + [k]) for k in moved[:5]))
        old = a[seg][2] if seg in a and a[seg][1] == "tree" else None
        new = b[seg][2] if seg in b and b[seg][1] == "tree" else None
    return out
