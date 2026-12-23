"""The shapes a call and a spec value must have: a branch, a path, a body, the call allowlist."""
import hashlib
import re

from gh_write_parts.domain.constants import (
    BRANCH_RE, DRAFT_MUTATION, FENCED_DIRS, FILE_MODES, GIT_NAMES, HEAD_RE, NOREPLY_HOST, READS, READY_MUTATION, SEGMENT_RE,
    VIEWER_ID_QUERY, VIEWER_QUERY, WRITES)


def sha256(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode("utf-8")).hexdigest()


def allowed(method, path, payload):
    """True when (method, path, the payload's keys) is one of the calls this engine may make: the scope fence in code."""
    if ".." in path.split("?")[0].split("/"):
        return False
    if method == "GET":
        return payload is None and bool(READS.fullmatch(path))
    if method == "POST" and path == "graphql":                # the two reads and the two mutations, nothing else through GraphQL
        if payload in ({"query": VIEWER_QUERY}, {"query": VIEWER_ID_QUERY}):
            return True
        return (isinstance(payload, dict) and set(payload) == {"query", "variables"}
                and payload["query"] in (READY_MUTATION, DRAFT_MUTATION) and isinstance(payload["variables"], dict)
                and set(payload["variables"]) == {"id"} and isinstance(payload["variables"]["id"], str))
    for m, rx, keys in WRITES:
        if method == m and rx.fullmatch(path):
            if path.endswith("/git/refs") and not (isinstance(payload, dict) and str(payload.get("ref", "")).startswith("refs/heads/")):
                return False                                    # a new branch only: never a tag or another namespace
            return isinstance(payload, dict) and bool(payload) and set(payload) <= keys and values_ok(path, payload)
    return False


def values_ok(path, payload):
    """The values the spec checks, checked again at the door (defence in depth for a kit a session signs itself): a branch ref
    and a PR head are branch names of the same repository, a tree gets one regular file outside the fenced directories, a
    commit's author and committer are a GitHub noreply address, labels are a list of names."""
    if "labels" in payload and not (isinstance(payload["labels"], list) and all(isinstance(x, str) and x for x in payload["labels"])):
        return False
    if path.endswith("/git/refs"):
        return branch_ok(payload["ref"][len("refs/heads/"):])
    if path.endswith("/pulls"):
        return all(branch_ok(payload.get(k)) for k in ("head", "base") if k in payload)
    if path.endswith("/git/trees"):                     # a base tree and one blob entry: never a deletion (sha null), never inline
        tree = payload.get("tree")
        return (HEAD_RE.fullmatch(str(payload.get("base_tree", ""))) is not None and isinstance(tree, list) and len(tree) == 1
                and isinstance(tree[0], dict) and set(tree[0]) == {"path", "mode", "type", "sha"}
                and tree[0]["mode"] in FILE_MODES and tree[0]["type"] == "blob" and HEAD_RE.fullmatch(str(tree[0]["sha"]))
                is not None and path_ok(tree[0]["path"]))
    if path.endswith("/git/commits"):
        return all(isinstance(payload.get(k), dict) and str(payload[k].get("email", "")).endswith("@" + NOREPLY_HOST)
                   for k in ("author", "committer"))
    return True


def posted_body(text):
    """The bytes a body is posted as: its text with ONE final newline removed. The one place the trailing newline is handled."""
    return text[:-1] if text.endswith("\n") else text


def branch_ok(name):
    """A branch name this engine writes or reads: BRANCH_RE, and none of git's forbidden shapes it could still hold (git
    refuses a component that starts with '.' or ends in '.lock' or '.', anywhere in the name), and none of the names git
    reserves or reads first as another ref: its root refs (HEAD, *_HEAD, AUTO_MERGE, BISECT_EXPECTED_REV), a first component
    refs, heads, tags or remotes, a 40-hex SHA. A name like a remote's (origin/x) is not known here and is not refused."""
    return (isinstance(name, str) and bool(BRANCH_RE.fullmatch(name)) and ".." not in name and "@{" not in name
            and all(c and not c.startswith(".") and not c.endswith((".lock", ".")) for c in name.split("/"))
            and not GIT_NAMES.fullmatch(name) and name.split("/")[0] not in ("refs", "heads", "tags", "remotes")
            and not re.fullmatch(r"[0-9a-fA-F]{40}", name))


def path_ok(path):
    """A repository path file-pr may write: segments of SEGMENT_RE, no '.', '..' or .git segment, not under FENCED_DIRS."""
    segs = path.split("/") if isinstance(path, str) else []
    return (bool(segs) and all(SEGMENT_RE.fullmatch(s) and s not in (".", "..") and s.lower() != ".git" for s in segs)
            and not any(path.lower().startswith(f) for f in FENCED_DIRS))


def fence_open_at_end(text):
    """True when a fenced code block is still open at the end of the text (an inner fence closed the outer one)."""
    fence = None
    for ln in text.split("\n"):
        if fence:
            if re.match(r"^ {0,3}%s{%d,}[ \t]*$" % (re.escape(fence[0]), len(fence)), ln):
                fence = None
            continue
        m = re.match(r"^ {0,3}(`{3,}|~{3,})", ln)
        if m and not (m.group(1)[0] == "`" and "`" in ln[m.end():]):
            fence = m.group(1)
    return fence is not None


def same_repo(a, b):
    """GitHub names a repository whatever the case; the API answers with its own case."""
    return a.lower() == b.lower()
