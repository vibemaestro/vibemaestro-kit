"""Where the brain's state lives and whose session this is: the home, the project, the session's file, the worker and writer checks."""
import contextlib
import hashlib
import json
import os
import re
import subprocess
import time

from brain_store_parts.app.textguard import printable

# Set by brain_store.py when it loads: its handle and the names kept there that these read.
Gone = None
Refused = None
S = None
account_home = None
read_session = None


def home():
    """HOME when it is an absolute path, else the account's home (an empty HOME would make every path relative)."""
    h = os.environ.get("HOME", "")
    return h if os.path.isabs(h) else account_home()


def config_dir(cwd=None):
    """Claude Code's config directory as this process sees it: CLAUDE_CONFIG_DIR (a relative one from `cwd`), else ~/.claude."""
    c = os.environ.get("CLAUDE_CONFIG_DIR", "")
    return os.path.join(cwd or working_dir(), c) if c else os.path.join(home(), ".claude")


def same_path(a, b):
    """`a` and `b` name the same path as written (separators, case on Windows, `.` and `..` read lexically), not as strings."""
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def working_dir():
    """os.getcwd(); refused (1, Gone) when the directory was deleted under the shell, rather than a guess at another project."""
    try:
        return os.getcwd()
    except OSError:
        try:                                        # Linux names a deleted cwd `<path> (deleted)`; else the shell's PWD
            pwd_ = os.readlink("/proc/self/cwd")
            pwd_ = pwd_[:-len(" (deleted)")] if pwd_.endswith(" (deleted)") else pwd_
        except OSError:
            pwd_ = os.environ.get("PWD", "")
        raise Gone(1, "the working directory %sno longer exists (it was deleted under the shell): cd into the project and run "
                      "it again; nothing was read or written" % ("%s " % printable(pwd_) if os.path.isabs(pwd_) else ""))


def project_dir(cwd=None):
    """The git common directory (so every worktree shares one brain), else the working directory."""
    cwd = cwd or working_dir()
    out = _git(cwd, "rev-parse", "--git-common-dir")
    if out and out.strip():
        return os.path.realpath(os.path.join(cwd, out.strip()))
    return os.path.realpath(cwd)


LOG_FILES = ("hot.jsonl", "head.json", "hot.json", "archive.jsonl", "owner.json", "hot.md")   # brain_ext.WATCHED, cache_seq's


def holds_brain(d):
    """`d` holds a brain's log or what is left of one (a damaged store stays the one used, so its writes refuse rc 5)."""
    return any(os.path.lexists(os.path.join(d, f)) for f in LOG_FILES)


def _keyed(p):
    name = os.path.basename(os.path.dirname(p)) if os.path.basename(p) == ".git" else os.path.basename(p)
    name = re.sub(r"[^A-Za-z0-9._-]", "_", name)[:40] or "project"
    try:
        raw = p.encode("utf-8")
    except UnicodeEncodeError:                      # a path that is not UTF-8: its bytes (no brain could be written there before)
        raw = os.fsencode(p)
    return os.path.join(S.state_root(), "%s-%s" % (name, hashlib.sha1(raw).hexdigest()[:12]))


def before_git(p):
    """The state directory the work tree `<top>` of git directory `p` = `<top>/.git` had before it became a repository (the
    kit's quiet save or the person's `git init`), when it holds a brain; else None. Nothing is moved: state_dir reads it while
    the repository's own has none, and SessionStart names it when both hold one."""
    if os.path.basename(p) != ".git":
        return None
    old = _keyed(os.path.dirname(p))
    return old if os.path.isfile(os.path.join(old, "hot.jsonl")) else None     # remains only: a fresh brain, as before


def project_root(cwd=None):
    """The work tree's top level of `cwd`; with no `cwd`, of this session's project (its record), else of the working directory."""
    b = bound() if cwd is None else None
    cwd = cwd or (b["project"] if b else working_dir())
    out = _git(cwd, "rev-parse", "--show-toplevel")
    if out and out.strip():
        return out.strip()
    return os.path.realpath(cwd)


SESSION_MAX_AGE = 30 * 86400           # seconds: a record this old is a crashed session's (SessionEnd removes the others)
_BOUND = []


def shell_dir():
    """The working directory, or a phrase when it was deleted under the shell (os.getcwd() raises then)."""
    try:
        return os.getcwd()
    except OSError:
        return "a directory that no longer exists"


def session_file(sid):
    return os.path.join(S.state_root(), "sessions", hashlib.sha256(sid.encode("utf-8")).hexdigest()[:32])


def bound():
    """This session's recorded project (read once per process), None outside a Claude Code session or without a record."""
    if not _BOUND:
        sid = session_id()
        _BOUND.append(read_session(sid) if sid else None)
    return _BOUND[0]


def session_note():
    """One line when the shell's directory belongs to another project than this session's record, else None."""
    b = bound()
    if not b:
        return None
    here = shell_dir()
    if not os.path.isabs(here) or not same_path(S.state_dir(here), b["state"]):
        return "this session's project is %s; the shell is in %s; using %s" % (b["project"], here, b["project"])
    return None


def record_session(sid, project, d):
    """Record `project` (state directory `d`) as session `sid`'s; returns the other project it replaced, else None. Records
    older than SESSION_MAX_AGE are swept."""
    sd = sessions_dir()
    p = session_file(sid)
    try:
        old = read_session(sid)
    except Refused:
        old = None
    if old == {"project": project, "state": d}:
        os.utime(p)
        return None
    S._write_file(p, json.dumps({"project": project, "state": d}) + "\n")
    now = time.time()
    for name in os.listdir(sd):
        with contextlib.suppress(OSError):
            q = os.path.join(sd, name)
            if now - os.lstat(q).st_mtime > SESSION_MAX_AGE:
                os.unlink(q)
    return old["project"] if old and not same_path(old["state"], d) else None


def sessions_dir():
    """`<state root>/sessions/`, created 0700 with the root above it when missing."""
    root = S.state_root()
    sd = os.path.join(root, "sessions")
    for q in (os.path.dirname(root), root, sd):
        if not os.path.isdir(q):
            os.makedirs(os.path.dirname(q), exist_ok=True)
            with contextlib.suppress(FileExistsError):
                os.mkdir(q, 0o700)
        if S.WINDOWS and q != os.path.dirname(root):  # the root and sessions/ are the brain's own: checked before a record goes in
            S.private(q)
    return sd


def drop_session(sid):
    with contextlib.suppress(OSError):
        os.unlink(session_file(sid))


def mark_env(sid, bin_dir):
    """The session's start put `bin_dir` first on PATH for its Bash commands (CLAUDE_ENV_FILE); swept with the records."""
    sessions_dir()
    S._write_file(session_file(sid) + ".env", bin_dir + "\n")


def env_marked(sid):
    """The bin directory the session's start put first on PATH, None when it put none (or the mark does not read)."""
    try:
        with open(session_file(sid) + ".env", encoding="utf-8") as f:
            return f.read().strip() or None
    except (OSError, ValueError):
        return None


def _git(cwd, *args):
    """git's one-line answer, without its final newline (a path may hold others), decoded as the OS decodes paths; None when it
    fails or cannot run."""
    try:
        r = subprocess.run(["git"] + list(args), cwd=cwd, capture_output=True, timeout=10)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    out = os.fsdecode(r.stdout)
    return out[:-1] if out.endswith("\n") else out


def session_id():
    return os.environ.get("CLAUDE_CODE_SESSION_ID", "")


def worker():
    """A worker session keeps no hot memory: VIBEMAESTRO_ROLE is exactly `worker`, or INTENT_SLUG and SEAT are both set (the
    union, so the switch never loosens the older check)."""
    return os.environ.get("VIBEMAESTRO_ROLE") == "worker" or bool(os.environ.get("INTENT_SLUG") and os.environ.get("SEAT"))


def check_worker():
    if worker():
        raise Refused(4, "a worker session keeps no hot memory (VIBEMAESTRO_ROLE=worker, or INTENT_SLUG and SEAT are set)")


def check_caller():
    check_worker()
    if os.environ.get("BRAIN_EXTENSION"):
        raise Refused(4, "a brain extension's call never writes the brain: it answers, and brain writes")
    if not session_id():
        raise Refused(7, "no CLAUDE_CODE_SESSION_ID: only a Claude Code session writes hot memory")


def check_writer(st):
    if st["writer"] not in (None, session_id()):
        raise Refused(3, "another session writes this project's hot memory; after /clear or --fork-session run "
                         "`brain claim --take-over` (it is logged)")


def by():
    return {"session": session_id(), "agent": None}


def claim_op(st, t, takeover=False):
    """A claim by this session; after the writer's clean end (`signal writer-end`) it names that writer in `after`."""
    op = {"op": "claim", "t": t, "by": by(), "takeover": takeover}
    if st.get("ended"):
        op["after"] = st["ended"]
    return op
