"""Small decisions on what GitHub answers and what a run's journal holds: digests, bodies, differences, undo lines."""
import hashlib
import json

from gh_write_parts.domain.constants import NOREPLY_HOST
from gh_write_parts.domain.shapes import sha256


def short(text):
    return sha256(text)[:16]


def body_of(obj):
    b = obj.get("body") if isinstance(obj, dict) else None
    return b if isinstance(b, str) else ""


def noreply(login, did):
    return "%d+%s@%s" % (did, login, NOREPLY_HOST)


def kind_of_draft(draft):
    return "draft" if draft else "ready"


def git_blob_sha(data):
    """The id git gives these bytes as a blob: what GitHub answers for the blob and lists in a tree."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def is_private(r):
    """A repository whose audience is its members: private, not internal (the whole enterprise) and not public."""
    return isinstance(r, dict) and r.get("private") is True and r.get("visibility") not in ("public", "internal")


def differ(name, live, want):
    """'' when equal byte for byte, else a short description."""
    a, b = live.encode("utf-8"), want.encode("utf-8")
    if a == b:
        return ""
    k = next((x for x in range(min(len(a), len(b))) if a[x] != b[x]), min(len(a), len(b)))
    return "%s differs: live %dB, posted %dB, first difference at byte %d" % (name, len(a), len(b), k)


def pending_undo(j):
    return [int(k) for k, e in sorted(j["entries"].items(), key=lambda kv: -int(kv[0]))
            if e.get("status") in ("sent", "done")]


def describe_undo(e):
    k, repo = e["kind"], e["repo"]
    num = "%s#%s" % (repo, e.get("number") or "?")
    return {"issue-create": "close %s as not planned (created by op %d)" % (num, e["op"]),
            "issue-comment": "retract comment %s on %s (posted by op %d)" % (e.get("comment") or "?", num, e["op"]),
            "comment-edit": "put back the body of comment %s in %s" % (e.get("comment"), repo),
            "issue-edit": "put back the title and body of %s" % num,
            "pr-body-edit": "put back the body of %s" % num,
            "issue-labels": "put the labels of %s back to %s" % (num, json.dumps((e.get("before") or {}).get("labels"))),
            "issue-reopen": "close %s again" % num,
            "issue-close": ("retract comment %s on %s, then reopen it (closed by op %d)" % (e.get("comment") or "?", num, e["op"])
                            if e.get("comment_posted") is not None else "reopen %s" % num),
            "pr-close": "reopen pull request %s (closed by op %d)" % (num, e["op"]),
            "pr-ready": "turn pull request %s back into a draft (marked ready by op %d)" % (num, e["op"]),
            "pr-create": "close pull request %s (opened by op %d)" % (num, e["op"]),
            "file-pr": "close pull request %s (opened by op %d); branch %s stays, named for the owner" % (
                num, e["op"], e.get("branch"))}[k]


def recover_lines(j, steps=None):
    """[(entry, plan line)]: the steps of a recovery, newest op first; a run with nothing to undo still has one step, which
    closes the journal."""
    steps = steps if steps is not None else (pending_undo(j) or [0])
    m = len(steps)
    return [(i, "gh-write recover %d/%d run %s spec %s %s" % (
        k, m, j["run"], j["spec"], "op %d: %s" % (i, describe_undo(j["entries"][str(i)])) if i else "close the journal (nothing to undo)"))
        for k, i in enumerate(steps, 1)]
