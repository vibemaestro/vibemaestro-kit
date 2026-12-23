"""Processes and files on Windows and elsewhere: who else can open a file, a child process and its tree, the chain of parents."""
import os
import signal
import subprocess

from brain_store_parts.domain.wintext import sd_problem

# Set by brain_store.py when it loads: its handle and the names kept there that these read.
S = None
Unread = None
_sized = None
_win = None
_winerr = None
my_sids = None

_WIN, _MINE = {}, []


def access_problem(path, owner_only=False):
    """sd_problem of what `path` names (Windows; GetFileSecurityW follows a link, as a write would), None when it is this
    account's alone; OSError when Windows cannot say."""
    W = _win()
    buf = _sized(lambda b, n, r: W["a"].GetFileSecurityW(path, 0x1 | 0x4, b, n, r))   # OWNER and DACL_SECURITY_INFORMATION
    return sd_problem(buf.raw, my_sids(), owner_only)


def open_to_others(path, st_):
    """Group or others can use `path` (its stat `st_`); on Windows, where the mode says nothing, its owner and access list."""
    if not S.WINDOWS:
        return st_.st_mode & 0o077
    try:
        return access_problem(path) is not None
    except OSError:
        return True


def spawn(argv, **kw):
    """subprocess.Popen(argv) in a group of its own that kill_tree ends whole: a new session on POSIX, a job object on Windows
    (what the child starts joins the job and cannot leave it). A child the job cannot take is killed and OSError raised."""
    if not S.WINDOWS:
        return subprocess.Popen(argv, start_new_session=True, **kw)
    p = subprocess.Popen(argv, **kw)
    # shortcut: the child runs a few microseconds before it joins the job, so a process it starts in that time is not in the
    # job, and a read of a pipe that process holds then waits for it (a hang where POSIX only loses output); start the child
    # suspended and resume it after the join if a hang ever escapes this way
    try:
        p.job = _job(p.pid)
    except OSError:
        p.kill()
        p.wait()
        raise
    return p


def _job(pid):
    """A new job object holding the process `pid` (a child not reaped yet, so the pid is still that child's)."""
    k = _win()["k"]
    job = k.CreateJobObjectW(None, None)
    if not job:
        raise _winerr()
    h = k.OpenProcess(0x0101, False, pid)          # PROCESS_TERMINATE | PROCESS_SET_QUOTA, what joining a job needs
    err = None if h and k.AssignProcessToJobObject(job, h) else _winerr()
    if h:
        k.CloseHandle(h)
    if err:
        k.CloseHandle(job)
        raise err
    return job


def kill_tree(p):
    """End what still runs in the group spawn() gave `p`, its children included; OSError when that fails."""
    if not S.WINDOWS:
        os.killpg(p.pid, signal.SIGKILL)
        return
    job, p.job = getattr(p, "job", None), None
    if job:
        k = _win()["k"]
        err = None if k.TerminateJobObject(job, 1) else _winerr()
        k.CloseHandle(job)
        if err:
            raise err


def win_chain(pid, table, info, stop=None, bridge=None):
    """[(pid, command line)] of the processes above `pid`, nearest first, from `table` ({pid: parent pid}, a snapshot) and
    `info(pid)` ((creation time, command line); ProcessLookupError when it has ended, OSError when it cannot be read). A
    parent that no longer runs (not in the table, or an id a younger process took: created after its child) ends the chain,
    a dead process answers no prompt, unless `bridge(pid, below)` names the parent Git Bash keeps for `pid` (`below`: the
    process walked just under it): a Git Bash program whose own parent is one ends its Windows process when it execs another,
    which keeps its Git Bash parent. System ends it.
    Unread when a running parent or what `bridge` reads cannot be read, when `pid` or a bridged parent is not in the table,
    or when the chain does not end within 64. `stop`: a process the walk ends below (the suites' own shell)."""
    if pid not in table:
        raise Unread("process %d is not in the process table" % pid)
    try:
        t = info(pid)[0]
    except OSError as e:
        raise Unread("process %d: %s" % (pid, e.strerror or e))
    out, below = [], None
    for _ in range(64):
        ppid = table[pid]
        if ppid in (0, 4) or ppid == stop:
            return out
        got = None
        if ppid in table:
            try:
                got = info(ppid)
            except ProcessLookupError:
                pass
            except OSError as e:
                raise Unread("process %d: %s" % (ppid, e.strerror or e))
            if got and got[0] > t:
                got = None
        if got is None:
            try:
                ppid = bridge(pid, below) if bridge else None
            except OSError as e:
                raise Unread("the Git Bash parent of process %d: %s" % (pid, e.strerror or e))
            if ppid is None or ppid == stop:
                return out
            if ppid not in table:
                raise Unread("process %d, Git Bash's parent of %d, is not in the process table" % (ppid, pid))
            try:
                got = info(ppid)
            except OSError as e:
                raise Unread("process %d: %s" % (ppid, e.strerror or e))
            if got[0] > t:
                raise Unread("process %d, Git Bash's parent of %d, started after it" % (ppid, pid))
        out.append((ppid, got[1]))
        below, pid, t = pid, ppid, got[0]
    raise Unread("the chain of parent processes does not end within 64")
