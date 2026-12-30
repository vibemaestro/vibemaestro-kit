#!/usr/bin/env python3
"""Old worktrees clean themselves: a worktree under the clone's own `.claude/worktrees/` whose work has landed and that holds nothing
unfinished is removed in the background; every other one is left alone and only named.

    worktrees.py list [--root DIR]                 each worktree there: size, name, and why it is kept (reads only)
    worktrees.py sweep --root MAIN [--own DIR]     the background run session_start() starts, at most once in 24 h per clone

One doubt keeps a worktree: a command that fails, times out or prints a warning is a doubt. `git worktree remove` without --force is no
guard by itself: it deletes ignored files, edits under skip-worktree and, under status.showUntrackedFiles=no, new files without a word.
So `judge` asks everything itself, twice (the second time right before the removal), and git's refusal comes last. Nothing here forces, and
nothing but git deletes. The cases are tests/test-worktrees.sh, one per row.

State, in the common git directory: `vibemaestro/worktrees.run` (JSON, held with flock by the run that is going on) and
`vibemaestro/worktrees.say` (what the next session start says; the session that renames it says it).
Standard library only, Python 3.8+.
"""
import filecmp
import collections
import fnmatch
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules as R  # noqa: E402
import sdlc_config as C  # noqa: E402

DAY = 86400
BUDGET = 600                                  # seconds: no removal starts after it; one that started is left to end (half a removal is worse)
GH_WAIT = 20                                  # seconds for one answer of GitHub
BIG = 10 ** 9                                 # kept worktrees under this many bytes are not worth a line
WEEK = 7 * DAY                                # a line that only names kept ones comes at most this often
PLACE = os.path.join(".claude", "worktrees")
RUN, SAY = os.path.join("vibemaestro", "worktrees.run"), os.path.join("vibemaestro", "worktrees.say")
BUSY = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG", "rebase-merge", "rebase-apply", "sequencer", "index.lock", "HEAD.lock")
# what ordinary use leaves in a worktree's own git folder (.git/worktrees/<name>), none of it work: a file with any other name keeps the
# worktree, for git puts there what `status` does not show (the edits of `merge --autostash`, a ref of this worktree alone)
KNOWN = ("HEAD", "ORIG_HEAD", "REBASE_HEAD", "FETCH_HEAD", "COMMIT_EDITMSG", "AUTO_MERGE", "MERGE_RR", "index", "sharedindex.*", "gitdir",
         "commondir", "config.worktree", "info/sparse-checkout", "logs/HEAD", "fsmonitor--daemon*")
COMPARE = 60                                   # seconds for comparing what a rebase left behind with the history of the HEAD
# ignored folders (a trailing /) and files a tool makes again; a repo's `worktrees.remade` adds to them. Compared with one name of a
# path, so a pattern or a path in the config matches nothing
REMADE = ("node_modules/", "build/", "dist/", "target/", ".venv/", "venv/", "__pycache__/", "managed_components/", ".next/", ".gradle/",
          ".tox/", ".pytest_cache/", ".mypy_cache/", ".ruff_cache/", ".nx/", ".turbo/", ".parcel-cache/", ".DS_Store")
OWN_NAMES = ("build/", "dist/", "target/")     # names people also use for folders of their own: a private file at the top keeps them
PRIVATE = (".env*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*")
# entries of HEAD's log after which the old commit is a part of the new one, or was replaced by the person's own new version of it
GOES_ON = re.compile(r"commit(?: \((?:merge|initial|amend)\))?:|(?:rebase|pull)\b[^:]*\((?:squash|fixup|reword)\):")


class Keep(Exception):
    """Why a worktree stays. `active`: it is in use or changed lately, so it is not an old one."""
    def __init__(self, why, active=False):
        super().__init__(why)
        self.active = active


def env():
    e = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k.startswith("GIT_CONFIG")}
    return dict(e, GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1", LC_ALL="C")


# a person's git settings that make `status`, and the check git itself makes before it removes, miss a changed or a new file
PLAIN = [x for s in ("core.fsmonitor=false", "core.untrackedCache=false", "core.ignoreCase=false", "core.checkStat=default",
                     "core.trustctime=true", "status.showUntrackedFiles=all") for x in ("-c", s)]


def git(cwd, *args, timeout=120, data=b"", index=None):
    e = dict(env(), GIT_INDEX_FILE=index) if index else env()
    r = subprocess.run(["git"] + PLAIN + ["-C", cwd] + list(args), input=data, capture_output=True, timeout=timeout, env=e)
    return r.returncode, os.fsdecode(r.stdout), os.fsdecode(r.stderr)


def ask(cwd, *args, **kw):
    rc, out, err = git(cwd, *args, **kw)
    if rc or err:
        raise Keep("git could not read it: %s" % ((err.splitlines() or ["rc %d" % rc])[0]))
    return out


def listed(root):
    """(main, [(path, HEAD, locked)]) of the clone that holds `root`; main is None for a bare one."""
    main, rows = None, []
    rc, out, _ = git(root, "worktree", "list", "--porcelain", "-z")
    if rc:                                     # git before 2.36: a name with a newline then reads as a path that is not there
        out = ask(root, "worktree", "list", "--porcelain").replace("\n", "\0")
    for i, block in enumerate(out.split("\0\0")):
        f = dict(l.partition(" ")[::2] for l in block.split("\0"))
        if i == 0:
            main = None if "bare" in f else os.path.realpath(f["worktree"])
        elif "worktree" in f:
            rows.append((f["worktree"], f.get("HEAD", ""), "locked" in f))
    return main, rows


def ours(main, path):
    """A real directory right under the clone's own .claude/worktrees/, reached through no link."""
    return os.path.realpath(path) == os.path.join(main, PLACE, os.path.basename(path)) and os.path.isdir(path) and not os.path.islink(path)


def cwds():
    """The working directory of every process this account may ask about; None when they cannot be listed (then this one is missing too)."""
    found = set()
    if os.path.isdir("/proc/self"):
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                found.add(os.readlink("/proc/%s/cwd" % pid))
            except OSError:                    # it ended, or it is another account's
                pass
    elif shutil.which("lsof"):                 # macOS
        out = subprocess.run(["lsof", "-w", "-n", "-P", "-d", "cwd", "-Fn"], stdin=subprocess.DEVNULL, capture_output=True, timeout=60).stdout
        for l in out.splitlines():
            if l.startswith(b"n"):             # lsof writes a byte it cannot print as \xNN
                found.add(os.fsdecode(re.sub(rb"\\x([0-9a-f]{2})", lambda m: bytes([int(m.group(1), 16)]), l[1:])))
    return found if os.path.realpath(os.getcwd()) in found else None


def private(name):
    return any(fnmatch.fnmatchcase(name.lower(), p) for p in PRIVATE)


def under(path, top):
    return path == top or path.startswith(top + os.sep)


class Tree:
    """One worktree under judgement: what git tracks in it, and which of its ignored files are safe to lose."""

    def __init__(self, main, path, remade):
        self.main, self.path, self.remade = main, path, remade
        self.gitdir = ""
        self.tracked = set()                   # every folder that holds a tracked file

    def remade_folder(self, rel):
        """`rel` is a folder a tool makes again: a known name, with nothing tracked in it."""
        return os.path.basename(rel) + "/" in self.remade and rel not in self.tracked

    def read_index(self):
        if os.path.isdir(os.path.join(self.gitdir, "modules")):
            raise Keep("it has a submodule")
        names = []
        for rec in ask(self.path, "ls-files", "-s", "-v", "-z").split("\0")[:-1]:
            name = rec.partition("\t")[2]
            names.append(name)
            if rec[2:8] == "160000":
                raise Keep("it has a submodule")
            if (rec[0] == "S" or rec[0].islower()) and os.path.lexists(os.path.join(self.path, name)):
                raise Keep("git was told not to watch a file: %s" % name)
            while "/" in name:
                name = name.rpartition("/")[0]
                if name in self.tracked:
                    break
                self.tracked.add(name)
        # a clean filter can hide what only the file on disk holds (a scrubbed password, a notebook's output); LFS hides nothing
        rc, out, _ = git(self.path, "config", "--name-only", "--get-regexp", r"^filter\..*\.(clean|process)$")
        on = {l.split(".", 1)[1].rpartition(".")[0] for l in out.splitlines()} - {"lfs"}
        if on:
            said = ask(self.path, "check-attr", "-z", "--stdin", "filter", data=os.fsencode("\0".join(names))).split("\0")
            for name, value in zip(said[::3], said[2::3]):
                if value in on:
                    raise Keep("a git filter may hide a change in: %s" % name)

    def ignored(self, rel):
        """Raise Keep unless losing the ignored `rel` (a trailing / for a folder) loses nothing."""
        parts = rel.rstrip("/").split("/")
        for i in range(1, len(parts) + 1):
            top = "/".join(parts[:i])
            full = os.path.join(self.path, top)
            if (os.path.isdir(full) or os.path.islink(full)) and self.remade_folder(top):
                if parts[i - 1] + "/" in OWN_NAMES and not os.path.islink(full):
                    for n in os.listdir(full):
                        if private(n):
                            raise Keep("a file that may be private: %s/%s" % (top, n))
                return
        full, name = os.path.join(self.path, *parts), "/".join(parts)
        if os.path.isdir(full) and not os.path.islink(full):
            for n in sorted(os.listdir(full)):
                self.ignored(name + "/" + n)
            return
        if parts[-1] in self.remade and not private(parts[-1]):
            return
        twin = os.path.join(self.main, *parts)
        filecmp.clear_cache()
        if not (os.path.isfile(full) and os.path.isfile(twin) and not under(os.path.realpath(twin), self.path)
                and filecmp.cmp(full, twin, shallow=False)):
            raise Keep("an ignored file that is nowhere else: %s" % name)

    def content(self):
        """Raise Keep for anything on disk that only this worktree holds. git trusts the sizes and times in its index, and says clean to a
        file whose filter has gone since: a copy of the index dated before every file makes it read them all."""
        with tempfile.TemporaryDirectory() as d:
            index = os.path.join(d, "index")
            shutil.copyfile(os.path.join(self.gitdir, "index"), index)
            os.utime(index, (1, 1))
            found = ask(self.path, "status", "--porcelain", "-z", "--ignored=matching", "--untracked-files=all", "--ignore-submodules=none",
                        index=index).split("\0")[:-1]
        for rec in found:                      # git lists every change and new file before the ignored ones
            if not rec.startswith("!! "):
                raise Keep("changed or new files: %s" % rec[3:])
            self.ignored(rec[3:])

    def quiet(self):
        """Raise Keep when anything changed in the last 24 h. Cheap: one lstat an entry, no look into folders a tool makes again, and it
        stops at the first new one. The hooks touch the worktree's `.git` file when a session names it (vsdlc: mark_used)."""
        def new(p):
            st, now = os.lstat(p), time.time()
            if stat.S_ISREG(st.st_mode) and int(st.st_mtime) % 2 ** 32 < 2:      # git keeps 32 bits of it
                raise Keep("a file dated 1970, which git may not compare: %s" % os.path.basename(p))
            if st.st_ctime > now - DAY or now - DAY < st.st_mtime <= now:   # an archive may hold a file dated years ahead
                raise Keep("in use, or changed in the last 24 hours", active=True)

        def fail(e):
            raise e
        new(self.path)
        for top in (self.gitdir, self.path):
            for d, dirs, files in os.walk(top, onerror=fail):
                if top == self.gitdir:
                    # a plain `git status`, as an editor or a prompt runs it, makes a lock in the git folder, may write the index anew and
                    # wakes git's file watcher: the times of these say nothing, what the index holds is compared, and HEAD, the log and the
                    # mark show real use
                    files = [n for n in files if n != "index" and not n.startswith(("sharedindex.", "fsmonitor--daemon"))]
                    dirs[:] = [n for n in dirs if not n.startswith("fsmonitor--daemon")]
                for n in files + dirs:
                    new(os.path.join(d, n))
                if top == self.path:
                    dirs[:] = [n for n in dirs if not self.remade_folder(os.path.relpath(os.path.join(d, n), top).replace(os.sep, "/"))]

    def own_state(self):
        """Raise Keep for anything in the worktree's own git folder that is not KNOWN; the removal deletes that folder too."""
        if any(os.path.lexists(os.path.join(self.gitdir, n)) for n in BUSY):
            raise Keep("a merge, rebase, bisect or the like is not finished")
        for d, dirs, files in os.walk(self.gitdir):
            for n in files + [x for x in dirs if os.path.islink(os.path.join(d, x))]:
                rel = os.path.relpath(os.path.join(d, n), self.gitdir).replace(os.sep, "/")
                if not any(fnmatch.fnmatchcase(rel, k) for k in KNOWN):
                    raise Keep("its git folder holds something the kit does not know: %s" % rel)

    def left(self, head):
        """The commits HEAD stood on, was moved off and no ref holds: this worktree's log is the only way back to them. Every move is one that
        leaves its commit behind, unless it is known to go on from it (GOES_ON, or git says the new commit contains it). What a rebase
        moved off is not left behind when HEAD's history has exactly the same patches."""
        off, at, seen = {}, None, set()        # off: a commit, and where and with what message HEAD moved off it
        with open(os.path.join(self.gitdir, "logs", "HEAD"), encoding="utf-8", errors="replace") as f:
            for l in f:
                ids, _, msg = l.rstrip("\n").partition("\t")
                old, new = ids.split(" ")[:2]
                if at and at != old:           # HEAD moved with no line of its own (checkout --orphan)
                    off[at] = ("", "")
                if old != new and old.strip("0") and not GOES_ON.match(msg):
                    off[old] = (new, msg)
                off.pop(new, None)
                at = new
                seen |= {old, new}
        if at and at != head:                  # no entry at all: git let them expire, and with them the way back
            off[at] = ("", "")
        for name in ["ORIG_HEAD", "REBASE_HEAD"] + self.fetched():
            rc, sha, _ = git(self.path, "rev-parse", "-q", "--verify", name + "^{commit}")
            if rc == 0 and (sha.strip() not in seen or not name.endswith("_HEAD")):      # a fetched one counts even when it was amended here
                off[sha.strip()] = ("", "")
        lost = set(ask(self.main, "rev-list", *off, "--not", "--all", head).split()) if off else ()
        return [c for c, (new, msg) in off.items() if c in lost
                and not (new and git(self.main, "merge-base", "--is-ancestor", c, new)[0] == 0)
                and not (msg.startswith(("rebase", "pull")) and not self.patches(c, head) - self.patches(head, c, "-n1000", "--no-merges"))]

    def fetched(self):
        """What the last fetch in this worktree brought, wherever from: the address git notes does not tell two places apart for certain."""
        try:
            with open(os.path.join(self.gitdir, "FETCH_HEAD"), encoding="utf-8", errors="replace") as f:
                return [l.split("\t")[0].strip() for l in f]
        except FileNotFoundError:
            return []

    def patches(self, has, lacks, *some):
        """How often each change stands in the commits that `has` holds and `lacks` does not: a hash of it, to the letter but for line numbers; a binary file by its
        ids. `diff-tree` reads none of the person's settings for `log`; its output is never held whole, it can be gigabytes."""
        found, one, ids, end = collections.Counter(), None, b"", time.monotonic() + COMPARE
        with tempfile.TemporaryFile() as f:
            f.write(ask(self.main, "rev-list", *some, has, "--not", lacks).encode())
            f.seek(0)
            with subprocess.Popen(["git"] + PLAIN + ["-C", self.main, "diff-tree", "--stdin", "--root", "--always", "-m", "-p", "--full-index",
                                   "--no-color", "--no-textconv", "--no-ext-diff", "--ignore-submodules=none"], stdin=f,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env()) as p:
                for l in p.stdout:
                    if time.monotonic() > end:
                        p.kill()
                        raise Keep("its history takes too long to compare")
                    if re.match(rb"[0-9a-f]{40}", l):              # the next commit; a line of a patch never starts so
                        found[one and one.digest()] += 1
                        one = hashlib.sha256()
                    elif l.startswith(b"index "):
                        ids = l
                    else:
                        one.update(ids if l.startswith(b"Binary files ") else b"")
                        one.update(b"@@" if l.startswith(b"@@") else l)
                found[one and one.digest()] += 1
        if p.returncode:
            raise Keep("its history could not be compared")
        del found[None]                        # what stood before the first commit
        return found


def in_default(main, sha, protected):
    """`sha` is in the default branch of origin, as last fetched."""
    ref = git(main, "symbolic-ref", "-q", "refs/remotes/origin/HEAD")[1].strip()
    refs = [ref] if ref else ["refs/remotes/origin/" + b for b in protected]
    ref = next((r for r in refs if git(main, "rev-parse", "--verify", "--quiet", r)[0] == 0), None)
    return bool(ref) and git(main, "merge-base", "--is-ancestor", sha, ref)[0] == 0


def merged_head(main, sha, known):
    """`sha` is exactly the head of a merged pull request, as GitHub says now; any doubt is no."""
    if sha not in known:
        known[sha] = False
        if os.environ.get("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "") in ("", "0") and shutil.which("gh") and "hangs" not in known:
            try:
                r = subprocess.run(["gh", "api", "repos/{owner}/{repo}/commits/%s/pulls" % sha], cwd=main, stdin=subprocess.DEVNULL,
                                   capture_output=True, timeout=GH_WAIT, env=env())
                known[sha] = r.returncode == 0 and any(p["merged_at"] and p["head"]["sha"] == sha for p in json.loads(r.stdout))
            except subprocess.TimeoutExpired:  # the network hangs: one wait is enough for this run
                known["hangs"] = True
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
                pass
    return known[sha]


def judge(root, path, cfg, own, known, last=False, tell_all=False):
    """Return when `path` may go; raise Keep with the reason when it stays. Reads everything anew at each call; the `last` call, right
    before the removal, looks at the files once more at its end. With `tell_all`, for the list, a recent change is the reason only when
    there is no other: the other is the one a person can act on."""
    main, rows = listed(root)
    row = next((r for r in rows if r[0] == path), None)
    if main is None or row is None or not ours(main, path):
        raise Keep("not a worktree of this clone's own .claude/worktrees/")
    _, head, locked = row
    if locked:
        raise Keep("it is locked")
    if any(under(r[0], path) for r in rows if r[0] != path):
        raise Keep("another worktree is inside it")
    t = Tree(main, path, set(REMADE) | set(cfg["worktrees"]["remade"]))
    top, t.gitdir, common = [os.path.realpath(os.path.join(path, p)) for p in
                             ask(path, "rev-parse", "--show-toplevel", "--absolute-git-dir", "--git-common-dir").split("\n")[:-1]]
    if top != os.path.realpath(path) or os.path.dirname(t.gitdir) != os.path.join(common, "worktrees"):
        raise Keep("its .git file is missing or broken")
    t.read_index()
    recent = None
    try:
        t.quiet()
    except Keep as k:
        if not (tell_all and k.active):
            raise
        recent = k
    t.own_state()
    t.content()
    left = t.left(head)
    for sha, why in [(head, "its commits have not landed")] + [(c, "its log holds a commit no branch has: %s" % c[:12]) for c in left]:
        if not (in_default(main, sha, cfg["branch"]["protected"]) or merged_head(main, sha, known)):
            raise Keep(why)
    here = cwds()                              # late: this answer ages fast
    if here is None:
        raise Keep("this system cannot say which programs use it")
    if any(under(d, os.path.realpath(path)) for d in here | {os.path.realpath(o) for o in own}):
        raise Keep("in use: a program or a session is in it", active=True)
    if ask(path, "rev-parse", "HEAD").strip() != head:
        raise Keep("in use: a commit was just made in it", active=True)
    if recent:
        raise recent
    if last:
        t.own_state()
        t.content()


def verdict(*args):
    """None when the worktree may go, else the Keep."""
    try:
        return judge(*args)
    except Keep as k:
        return k
    except Exception as e:                     # whatever one odd worktree does, the run and the list go on to the next
        return Keep("it could not be checked (%s)" % type(e).__name__)


def measure(path, deadline=float("inf")):
    """(bytes on disk, why it cannot be deleted whole or None, all of it was read). A file with several links counts its share."""
    total, why, todo, dev = 0, None, [path], None
    while todo and time.monotonic() < deadline:
        d = todo.pop()
        if not os.access(d, os.R_OK | os.W_OK | os.X_OK):   # git would delete half of it and forget the rest
            why = "a folder this account cannot delete: %s" % os.path.relpath(d, path)
        try:
            dev = os.lstat(d).st_dev if dev is None else dev
            with os.scandir(d) as it:
                entries = list(it)
                if {"HEAD", "objects", "refs"} <= {e.name for e in entries}:
                    why = why or "a git repository inside it: %s" % os.path.relpath(d, path)
                for e in entries:
                    st = e.stat(follow_symlinks=False)
                    if e.name == ".git" and d != path:      # git never reports one in a tracked folder, and its commits may be nowhere else
                        why = why or "a git repository inside it: %s" % os.path.relpath(d, path)
                    if stat.S_ISDIR(st.st_mode):
                        if os.lstat(e.path).st_dev != dev:  # a DirEntry has no device on Windows
                            why = "another disk is mounted in it"
                        else:
                            todo.append(e.path)
                    else:
                        total += getattr(st, "st_blocks", st.st_size / 512) * 512 / max(st.st_nlink, 1)
        except OSError:
            why = why or "a folder this account cannot read: %s" % os.path.relpath(d, path)
    return int(total), why, not todo


def size(n):
    return "%.1f GB" % (n / 1e9) if n >= 1e8 else "%.0f MB" % (n / 1e6)


def plain(s):
    return "".join(c if c.isprintable() else "?" for c in s)


def config(main):
    """The clone's config, or None when it turns the cleaning off or cannot be read."""
    cfg, bad, _ = C.load(main, quiet=True)
    return None if bad or cfg["hooks"] == "off" or not cfg["worktrees"]["clean"] else cfg


def remove(main, path):
    """git's own removal, never forced and never timed out."""
    rc, _, err = git(main, "worktree", "remove", path, timeout=None)
    if rc:
        raise Keep("git would not remove it: %s" % (err.splitlines() or ["rc %d" % rc])[0])


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.loads(f.read(65536))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def number(d, key):
    return d[key] if isinstance(d.get(key), (int, float)) and not isinstance(d.get(key), bool) else 0


def due(run, now):
    return not 0 <= now - number(run, "checked") < DAY


def sweep(root, own):
    import fcntl                               # POSIX only, as session_start is
    main, rows = listed(root)
    cfg = config(main) if main else None
    if cfg is None:
        return
    os.chdir(main)                             # cwds() looks for this process to know that it sees any
    if hasattr(os, "nice"):
        os.nice(19)
    common = R.git_dirs(main)[1]
    os.makedirs(os.path.join(common, "vibemaestro"), exist_ok=True)
    with open(os.path.join(common, RUN), "a+", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return                             # another session's run
        run, now = read_json(lock.name), int(time.time())
        if not due(run, now):
            return
        run = {"checked": now, "said": number(run, "said")}

        def note():
            lock.truncate(0)
            lock.write(json.dumps(run))        # opened to append: always at the end, which is the start now
            lock.flush()
        note()
        say = os.path.join(common, SAY)

        def tell(removed, freed, half=0, **kept):
            """Add to what no session has said yet: after each removal, so that a run cut short loses no news. Taken away before it is
            read: a session that comes in between says the old news or the new, never both."""
            mine = say + ".run"                # one run at a time: it holds the lock
            try:
                os.rename(say, mine)
            except OSError:
                pass
            d = read_json(mine)
            try:
                with open(mine, "w", encoding="utf-8") as f:
                    json.dump(dict(d, removed=number(d, "removed") + removed, freed=number(d, "freed") + freed,
                                   half=number(d, "half") + half, **kept), f)
                os.replace(mine, say)
            except OSError:                    # a full disk costs the news, not the run
                pass
        deadline, known, gone, old = time.monotonic() + BUDGET, {}, 0, []
        for path, _, _ in rows:
            if not ours(main, path):
                continue
            if time.monotonic() > deadline:
                break                          # what was not looked at is not counted: the next run starts anew
            k = verdict(main, path, cfg, own, known)
            if k is None:
                n, why, whole = measure(path, deadline)
                if not whole:
                    break
                k = Keep(why) if why else verdict(main, path, cfg, own, known, True)
            if k is None:
                try:
                    remove(main, path)
                except (Keep, OSError):        # git refused, or something wrote into the folder while git deleted it
                    if path in [r[0] for r in listed(root)[1]]:
                        old.append(path)
                    else:
                        tell(0, 0, half=1)
                    continue
                gone += 1
                tell(1, n)
                continue
            if not getattr(k, "active", False):
                old.append(path)
        deadline = time.monotonic() + BUDGET   # a second and last time box, for the sizes of the kept ones
        sizes = [measure(p, deadline) for p in old]
        held = sum(s[0] for s in sizes)
        if gone or (held >= BIG and now - run["said"] >= WEEK):
            tell(0, 0, kept=len(old), held=held, part=not all(s[2] for s in sizes))
            run["said"] = now
            note()


def session_start(main, common, troot, cwd):
    """For vsdlc.with_worktrees, in a clone that has .claude/worktrees/: (line for the person, line for Claude) about the last run, or two empty strings; starts the next run, detached, when one is due.
    No process of its own but that one."""
    if config(troot) is None:
        return "", ""
    if due(read_json(os.path.join(common, RUN)), int(time.time())):
        subprocess.Popen([sys.executable, "-B", os.path.abspath(__file__), "sweep", "--root", main, "--own", cwd, "--own", troot], cwd=main,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    say, mine = os.path.join(common, SAY), os.path.join(common, SAY + ".said.%d" % os.getpid())
    try:
        os.rename(say, mine)                   # of two sessions one gets it
    except OSError:
        return "", ""
    d = read_json(mine)
    os.unlink(mine)
    parts = []
    if number(d, "removed"):
        parts.append("removed %d (%s) whose work has landed" % (number(d, "removed"), size(number(d, "freed"))))
    if number(d, "kept"):
        parts.append("kept %d (%s) that may hold unfinished or private work" % (number(d, "kept"), ("at least " if d.get("part") else "") + size(number(d, "held"))))
    if number(d, "half"):
        parts.append("could remove %d only in part (a program wrote into it; what is left is in the list)" % number(d, "half"))
    if not parts:
        return "", ""
    line = "Old worktrees in .claude/worktrees: the kit " + " and ".join(parts) + "."
    return line + " Ask Claude for the list.", ("%s For the kept ones with size and reason, when the person asks: python3 \"%s\" list "
                                                "(never remove one without their word)." % (line, os.path.abspath(__file__)))


def show(root):
    main, rows = listed(root)
    if main is None:
        print("worktrees: a bare repository has no .claude/worktrees/")
        return 0
    cfg, off = C.load(main, quiet=True)[0], config(main) is None
    os.chdir(main)
    known, total, n, place = {}, 0, 0, os.path.join(main, PLACE)
    listed_ones = [r[0] for r in rows]
    others = [os.path.join(place, x) for x in sorted(os.listdir(place))] if os.path.isdir(place) else []
    others = [p for p in others if os.path.isdir(p) and not os.path.islink(p) and not any(under(r, p) for r in listed_ones)]
    for path in listed_ones + others:
        if not ours(main, path):
            continue
        k = verdict(main, path, cfg, [], known, False, True) if path in listed_ones else Keep(
            "git does not know it: a removal that stopped half way, or a folder of your own; the kit leaves it")
        got, why, _ = measure(path)
        if not os.path.lexists(path):          # a run going on has just removed it
            continue
        total, n = total + got, n + 1
        print("%9s  %s: %s" % (size(got), plain(os.path.basename(path)), plain(str((getattr(k, "active", False) and why) or k or why or "")) or "nothing keeps it" + (
            " (the cleaning is off)" if off else "; the next daily run removes it")), flush=True)
    print("%d worktree(s) in .claude/worktrees, %s" % (n, size(total)))
    return 0


def main(argv):
    import argparse
    p = argparse.ArgumentParser(prog="worktrees.py")
    p.add_argument("mode", choices=("list", "sweep"))
    p.add_argument("--root", default=".")
    p.add_argument("--own", action="append", default=[])
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return 64 if e.code else 0
    sys.stdout.reconfigure(errors="replace")
    try:
        return (show(a.root) if a.mode == "list" else sweep(os.path.abspath(a.root), a.own)) or 0
    except Keep as k:
        print("worktrees: %s" % k, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
