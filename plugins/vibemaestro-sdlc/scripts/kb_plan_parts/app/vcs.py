"""git, read-only: one call, many objects in one read, the merge base and what changed since it."""
import subprocess


def _git(root, *args, data=None):
    try:
        r = subprocess.run(["git", "-C", root] + list(args), input=data, capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return 1, b""
    return r.returncode, r.stdout


def git_read_many(root, specs):
    """{"<rev>:<path>": text or None} for every spec, in one `git cat-file --batch` (None: no such object locally)."""
    out = {}
    if not specs:
        return out
    rc, data = _git(root, "cat-file", "--batch", data=("\n".join(specs) + "\n").encode())
    if rc != 0:
        return {s: None for s in specs}
    pos = 0
    for s in specs:
        nl = data.find(b"\n", pos)
        head = data[pos:nl].decode("utf-8", "replace")
        pos = nl + 1
        parts = head.split()
        if len(parts) == 3 and parts[1] == "blob":
            n = int(parts[2])
            out[s] = data[pos:pos + n].decode("utf-8", "replace")
            pos += n + 1
        else:
            out[s] = None
    return out


def git_has(root, sha):
    return bool(sha) and _git(root, "cat-file", "-e", sha + "^{commit}")[0] == 0


def merge_base(root, base=None):
    """(merge-base commit or None, the ref it came from or why there is none): of REF (default `origin/HEAD`, else
    `origin/main`) and HEAD, the ref's own commit when they share none. The one base `check links` and `check spec` judge by."""
    refs = [base] if base else ["origin/HEAD", "origin/main"]
    for ref in refs:
        rc, sha = _git(root, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
        if rc == 0:
            break
    else:
        return None, "no base (%s does not resolve)" % " or ".join(refs)
    sha = sha.decode().strip()
    rc, mb = _git(root, "merge-base", sha, "HEAD")
    return (mb.decode().strip() if rc == 0 and mb.strip() else sha), ref


def changed_files(root, base):
    """(set of changed repo paths or None for 'every file', label of the base)."""
    mb, ref = merge_base(root, base)
    if mb is None:
        return None, ref
    rc1, diff = _git(root, "diff", "--name-only", "--no-renames", mb)
    rc2, new = _git(root, "ls-files", "--others", "--exclude-standard", "--", "kb")
    if rc1 or rc2:
        return None, "git diff against %s failed" % ref
    return set(diff.decode().split("\n")) | set(new.decode().split("\n")) - {""}, "%s (merge base %s)" % (ref, mb[:7])
