"""git and the working tree: run git, read a file at a rev or here, the change since the merge-base."""
import os
import subprocess

from release_parts.domain.constants import BASE_DEFAULT, Bad, CHANGES, MANIFEST
from release_parts.domain.versions import full_ref


def git(repo, *args):
    p = subprocess.run(["git", "-C", repo] + list(args), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return p.returncode, p.stdout


def changed(repo, mb):
    """(paths that differ between the merge-base and the working tree plus untracked files, the subset ADDED since the merge-base)."""
    rc, out = git(repo, "diff", "--name-status", "-z", "--no-renames", "--ignore-submodules=none", mb)
    if rc != 0:
        raise Bad("git diff against %s failed" % mb[:12])
    rc2, out2 = git(repo, "ls-files", "-z", "--others", "--exclude-standard")
    fields = out.decode("utf-8", "surrogateescape").split("\0")
    paths, added = set(), set()
    for status, path in zip(fields[0::2], fields[1::2]):
        if path:
            paths.add(path)
            if status == "A":
                added.add(path)
    untracked = set(p for p in out2.decode("utf-8", "surrogateescape").split("\0") if p)
    return sorted(paths | untracked), added | untracked


def show(repo, rev, path):
    rc, out = git(repo, "show", "%s:%s" % (rev, path))
    return out if rc == 0 else None


def ever_had(repo, rev, path):
    """Whether the history of `rev` ever held `path` (deleting it later does not bring the bootstrap back)."""
    rc, out = git(repo, "log", "-1", "--full-history", "--format=%H", rev, "--", path)
    return rc == 0 and out.strip() != b""


def holds_file(repo, rel):
    """`rel` holds a file the check sees: the path itself or a file under it, tracked and on disk, or untracked and not ignored
    (what CI's checkout would hold; an ignored __pycache__ does not count). True when git cannot say."""
    rc, out = git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", rel)
    if rc != 0:
        return True
    return any(p and os.path.lexists(os.path.join(repo, p)) for p in out.decode("utf-8", "surrogateescape").split("\0"))


def special_under_plugins(repo):
    """Paths under plugins/ that are a symlink or a submodule, in the index or untracked in the tree."""
    rc, out = git(repo, "ls-files", "-s", "-z", "--", "plugins")
    found = []
    for entry in out.decode("utf-8", "surrogateescape").split("\0"):
        meta, _, path = entry.partition("\t")
        if meta.split(" ")[0] in ("120000", "160000"):
            found.append(path)
    rc, out = git(repo, "ls-files", "-z", "--others", "--exclude-standard", "--", "plugins")
    found += [p for p in out.decode("utf-8", "surrogateescape").split("\0") if p and os.path.islink(os.path.join(repo, p))]
    return sorted(set(found))


def default_ref(repo):
    """The remote's default branch as `origin/<name>` (origin/HEAD when the clone records it, else origin/main)."""
    rc, out = git(repo, "symbolic-ref", "-q", "refs/remotes/origin/HEAD")       # the full name: --short can print a tag's spelling
    name = out.decode().strip()[len("refs/remotes/"):] if rc == 0 and out.startswith(b"refs/remotes/origin/") else ""
    return name or BASE_DEFAULT


def resolve(repo, ref):
    rc, out = git(repo, "rev-parse", "--verify", "--quiet", full_ref(ref) + "^{commit}")
    return out.decode().strip() if rc == 0 and out.strip() else None


def is_ancestor(repo, a, b):
    return git(repo, "merge-base", "--is-ancestor", a, b)[0] == 0


def plugin_names_at(repo, rev):
    """The plugin directories with a manifest at `rev`."""
    rc, out = git(repo, "ls-tree", "-r", "--name-only", "-z", rev, "--", "plugins")
    return sorted(set(p.split("/")[1] for p in out.decode("utf-8", "surrogateescape").split("\0")
                      if p.count("/") == 3 and p.endswith("/" + MANIFEST)))


def back_merge_tip(repo, base):
    """The commit a back-merge brings: HEAD, or the second parent of CI's test merge (a merge whose first parent is the base)."""
    rc, out = git(repo, "rev-list", "--parents", "-n", "1", "HEAD")
    parts = out.decode().split()
    if len(parts) == 3 and parts[1] == base:
        return parts[2]
    return parts[0] if parts else None


def worktree_clean(repo):
    rc, out = git(repo, "status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=none")
    return rc == 0 and not out.strip()


def above_release(repo, tip, rel, base):
    """Why `tip`, a commit above the release tip `rel`, is no back-merge; None when it is one merge commit of exactly two parents,
    `rel` and a commit on the base (a back-merge that conflicted, resolved above the release tip)."""
    parents = git(repo, "rev-list", "--parents", "-n", "1", tip)[1].decode().split()[1:]
    if len(parents) != 2:
        return "it is not a merge (one parent)" if len(parents) == 1 else "it merges %d parents, not 2" % len(parents)
    if rel not in parents:
        return "neither of its parents is the release tip (a merge above another merge?)"
    other = parents[1 - parents.index(rel)]
    return None if is_ancestor(repo, other, base) else "its other parent %s is not on the base" % other[:12]


def pending_on(repo, rev):
    """{path: text} of the change files `rev` holds (not README.md)."""
    rc, out = git(repo, "ls-tree", "-z", "--name-only", rev, CHANGES + "/")
    found = {}
    for p in out.decode("utf-8", "surrogateescape").split("\0"):
        if p and p != CHANGES + "/README.md":
            raw = show(repo, rev, p)
            found[p] = raw.decode("utf-8", "replace") if raw is not None else ""
    return found


def change_files_here(repo):
    """The paths under .changes/ in the working tree, README.md aside (whatever their form)."""
    d = os.path.join(repo, CHANGES)
    return sorted(CHANGES + "/" + n for n in os.listdir(d) if n != "README.md") if os.path.isdir(d) else []


def text_at(repo, rev, path):
    raw = show(repo, rev, path)
    return raw.decode("utf-8", "replace") if raw is not None else None


def text_here(repo, path):
    full = os.path.join(repo, path)
    if os.path.islink(full) or not os.path.isfile(full):
        return None
    with open(full, encoding="utf-8", errors="replace") as f:
        return f.read()


def main_commits(repo, base):
    """How many commits HEAD holds that are on the default branch and not on `base` (a hotfix branched from main carries them)."""
    main = resolve(repo, default_ref(repo))
    if not main:
        print("hotfix base check not run: %s does not resolve (no origin/HEAD and no origin/main here)" % default_ref(repo))
        return 0
    counts = [git(repo, "rev-list", "--count", "HEAD", "^" + base, *extra)[1].decode().strip() for extra in ((), ("^" + main,))]
    return int(counts[0] or 0) - int(counts[1] or 0)
