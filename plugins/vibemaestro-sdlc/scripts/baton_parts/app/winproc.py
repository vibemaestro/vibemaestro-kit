"""The processes above this one on Windows: a Toolhelp snapshot for the parent ids, each command line and creation time from the
process itself (PROCESS_QUERY_LIMITED_INFORMATION: no read of its memory, so no working directory or environment), the parent
Git Bash keeps past an exec, and the account's profile folder. Copied from vibemaestro-brain (brain_store.py and
brain_store_parts/app/process.py), which sdlc does not import (it installs without the brain, and a signed run loads no other
plugin's code); tests/test-baton-windows.sh [DRIFT] is red when a copy here and the brain's differ."""
import contextlib
import ctypes
import os
import subprocess

from baton_parts.domain.wintext import msys_table, split_cmdline, split_cmdline_w, us_text

# Set by baton.py when it loads: its handle, and Unread (a Stop: a running parent process that cannot be read refuses).
B = None
Unread = None

_WIN = {}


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


def _win():
    """kernel32, advapi32 and userenv with the signatures used here, loaded once."""
    if not _WIN:
        from ctypes import wintypes as w
        k, a, u = (ctypes.WinDLL(n, use_last_error=True) for n in ("kernel32", "advapi32", "userenv"))
        nt = ctypes.WinDLL("ntdll")
        ref = ctypes.POINTER

        class PE(ctypes.Structure):                 # PROCESSENTRY32W
            _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD),
                        ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD),
                        ("th32ParentProcessID", w.DWORD), ("pcPriClassBase", w.LONG), ("dwFlags", w.DWORD),
                        ("szExeFile", w.WCHAR * 260)]
        for f, res, args in ((k.GetCurrentProcess, w.HANDLE, []), (k.CloseHandle, w.BOOL, [w.HANDLE]),
                             (k.CreateToolhelp32Snapshot, w.HANDLE, [w.DWORD, w.DWORD]),
                             (k.Process32FirstW, w.BOOL, [w.HANDLE, ref(PE)]), (k.Process32NextW, w.BOOL, [w.HANDLE, ref(PE)]),
                             (k.GetProcessTimes, w.BOOL, [w.HANDLE] + [ref(w.FILETIME)] * 4),
                             (k.GetExitCodeProcess, w.BOOL, [w.HANDLE, ref(w.DWORD)]),
                             (k.QueryFullProcessImageNameW, w.BOOL, [w.HANDLE, w.DWORD, w.LPWSTR, ref(w.DWORD)]),
                             (nt.NtQueryInformationProcess, w.LONG, [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.ULONG,
                                                                     ref(w.ULONG)]),
                             (k.CreateJobObjectW, w.HANDLE, [ctypes.c_void_p, w.LPCWSTR]),
                             (k.OpenProcess, w.HANDLE, [w.DWORD, w.BOOL, w.DWORD]),
                             (k.AssignProcessToJobObject, w.BOOL, [w.HANDLE, w.HANDLE]),
                             (k.TerminateJobObject, w.BOOL, [w.HANDLE, w.UINT]),
                             (a.OpenProcessToken, w.BOOL, [w.HANDLE, w.DWORD, ref(w.HANDLE)]),
                             (a.GetTokenInformation, w.BOOL, [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ref(w.DWORD)]),
                             (a.GetFileSecurityW, w.BOOL, [w.LPCWSTR, w.DWORD, ctypes.c_void_p, w.DWORD, ref(w.DWORD)]),
                             (u.GetUserProfileDirectoryW, w.BOOL, [w.HANDLE, w.LPWSTR, ref(w.DWORD)])):
            f.restype, f.argtypes = res, args
        _WIN.update(k=k, a=a, u=u, nt=nt, w=w, PE=PE)
    return _WIN


def _winerr():
    """The OSError of the Windows call that just failed."""
    return ctypes.WinError(ctypes.get_last_error())


@contextlib.contextmanager
def _token():
    """This process's access token, opened for reading (TOKEN_QUERY)."""
    W = _win()
    h = W["w"].HANDLE()
    if not W["a"].OpenProcessToken(W["k"].GetCurrentProcess(), 0x0008, ctypes.byref(h)):
        raise _winerr()
    try:
        yield h
    finally:
        W["k"].CloseHandle(h)


def win_profile():
    """The profile folder Windows keeps for this process's account (GetUserProfileDirectoryW), whatever USERPROFILE says."""
    W = _win()
    with _token() as h:
        n = W["w"].DWORD(0)
        W["u"].GetUserProfileDirectoryW(h, None, ctypes.byref(n))
        buf = ctypes.create_unicode_buffer(n.value or 1)
        if not n.value or not W["u"].GetUserProfileDirectoryW(h, buf, ctypes.byref(n)):
            raise _winerr()
    return buf.value


def _msys_bridge():
    """bridge(pid, below) for win_chain: the Windows pid of the parent Git Bash (or Cygwin) keeps for `pid` when `pid`'s program
    sits beside that runtime's DLL, read once from the runtime's own `ps -a` beside it. A Git Bash pid shows its newest
    program, so `pid` waiting on the native program it exec-ed is found by that program, `below`. None for any other
    program. OSError when the table cannot be read, when the process is not in it, when its Git Bash parent is 1 (an ended
    parent, or a native program that started it, whose first program may still wait above the break), or when its parent
    is not in the table."""
    tables = {}

    def bridge(pid, below):
        d = os.path.dirname(_win_image(pid))
        if not any(os.path.isfile(os.path.join(d, n)) for n in ("msys-2.0.dll", "cygwin1.dll")):
            return None
        if d not in tables:
            try:
                env = {k: v for k, v in os.environ.items() if k.upper() != "COLUMNS"}   # ps cuts each line to COLUMNS
                r = subprocess.run([os.path.join(d, "ps.exe"), "-a"], capture_output=True, timeout=10,
                                   stdin=subprocess.DEVNULL, env=env)
            except subprocess.SubprocessError as e:
                raise OSError(str(e))
            if r.returncode != 0:
                raise OSError("ps.exe exited %d" % r.returncode)
            tables[d] = msys_table(r.stdout.decode("utf-8", "replace"))
        byw, byc = tables[d]
        mine = byw.get(pid) or byw.get(below)
        if not mine:
            raise OSError("Git Bash's process table does not hold it")
        if mine[1] <= 1:
            raise OSError("Git Bash keeps no running parent of it, and the program above the break is not known")
        if mine[1] not in byc:
            raise OSError("its Git Bash parent %d is not in Git Bash's process table" % mine[1])
        return byc[mine[1]]
    return bridge


def _win_table():
    """{pid: parent pid} of the processes running now (a Toolhelp snapshot); OSError when Windows will not give one."""
    W = _win()
    k = W["k"]
    snap = k.CreateToolhelp32Snapshot(0x2, 0)       # TH32CS_SNAPPROCESS
    if snap in (None, ctypes.c_void_p(-1).value):
        raise _winerr()
    try:
        pe, table = W["PE"](), {}
        pe.dwSize = ctypes.sizeof(pe)
        more = k.Process32FirstW(snap, ctypes.byref(pe))
        while more:
            table[pe.th32ProcessID] = pe.th32ParentProcessID
            more = k.Process32NextW(snap, ctypes.byref(pe))
        if ctypes.get_last_error() != 18:           # ERROR_NO_MORE_FILES ends the list; anything else cut it short
            raise _winerr()
    finally:
        k.CloseHandle(snap)
    return table


def _win_info(pid):
    """(creation time, command line) of the running process `pid`; ProcessLookupError when it has ended, OSError when Windows
    will not say."""
    W = _win()
    k, w = W["k"], W["w"]
    h = k.OpenProcess(0x1000, False, pid)           # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        e = ctypes.get_last_error()
        if e == 87:                                 # ERROR_INVALID_PARAMETER: no process has this id now
            raise ProcessLookupError(pid)
        raise ctypes.WinError(e)
    try:
        code, ft = w.DWORD(), [w.FILETIME() for _ in range(4)]
        if not k.GetExitCodeProcess(h, ctypes.byref(code)) or not k.GetProcessTimes(h, *map(ctypes.byref, ft)):
            raise _winerr()
        if code.value != 259:                       # STILL_ACTIVE: a process that has ended can still be open
            raise ProcessLookupError(pid)
        size = w.ULONG(0)
        W["nt"].NtQueryInformationProcess(h, 60, None, 0, ctypes.byref(size))
        buf = ctypes.create_string_buffer(size.value or 1)
        st = W["nt"].NtQueryInformationProcess(h, 60, buf, size.value, ctypes.byref(size))
        text = us_text(buf.raw[:size.value], ctypes.addressof(buf)) if st >= 0 and size.value <= len(buf) else None
        if text is None:
            raise OSError("its command line cannot be read (NTSTATUS 0x%08x)" % (st & 0xFFFFFFFF))
        return ft[0].dwHighDateTime << 32 | ft[0].dwLowDateTime, text
    finally:
        k.CloseHandle(h)


def _win_image(pid):
    """The full path of the program the running process `pid` runs; OSError when Windows will not say."""
    W = _win()
    k, w = W["k"], W["w"]
    h = k.OpenProcess(0x1000, False, pid)           # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        raise _winerr()
    try:
        buf, n = ctypes.create_unicode_buffer(32768), w.DWORD(32768)
        if not k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            raise _winerr()
        return buf.value
    finally:
        k.CloseHandle(h)


def win_ancestors(pids=False):
    """[(argv, None, None, None)] of the processes above this one, in _ancestors' form (working directory and environment
    unread), each command line split by both rules a Windows program may use; Unread when one cannot be read. pids: win_chain's
    [(pid, command line)] instead."""
    try:
        table = _win_table()
    except OSError as e:
        raise Unread("the process table cannot be read (%s)" % e)
    chain = win_chain(os.getpid(), table, _win_info, bridge=_msys_bridge())
    if pids:
        return chain
    return [(argv, None, None, None) for _, c in chain for argv in (split_cmdline(c), split_cmdline_w(c))]


# --- programs on Windows: from PATH only --------------------------------------------------------------------------------------
# Windows looks for a program in the working directory before PATH (CreateProcess for a bare name, and shutil.which), so a
# git.exe or bash.bat a repository holds would run inside the owner hook or a signed run. path_programs() makes every process
# this one starts take its program from an absolute PATH directory: not vibemaestro-brain's code, so no drift test covers it.

def path_program(name, path=None, pathext=None):
    """The absolute path of the program `name` from an absolute directory of PATH (with PATHEXT's endings), never the working
    directory; `name` itself when absolute. FileNotFoundError when none is found or `name` is a relative path."""
    if os.path.isabs(name):
        return name
    if os.path.dirname(name):
        raise FileNotFoundError(2, "a program by a relative path is not run on Windows", name)
    exts = [e for e in (os.environ.get("PATHEXT", "") if pathext is None else pathext).split(os.pathsep) if e]
    ends = [""] if os.path.splitext(name)[1].upper() in [e.upper() for e in exts] else exts or [""]   # a bare name: by PATHEXT
    for d in (os.environ.get("PATH", "") if path is None else path).split(os.pathsep):
        if os.path.isabs(d) and (os.sep == "/" or os.path.splitdrive(d)[0]):   # Windows: a drive or share, never \x on the cwd's drive
            for end in ends:
                p = os.path.join(d, name + end)
                if os.path.isfile(p):
                    return p
    raise FileNotFoundError(2, "not on PATH (the working directory is never searched)", name)


def path_programs():
    """From now on, every subprocess this process starts by an argument list takes its program from path_program, and cmd.exe
    (a .cmd or .bat program, an npm install's claude.cmd) and Python's shutil.which, in this process and its children, look in
    the working directory no more (NoDefaultCurrentDirectoryInExePath)."""
    os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"
    if getattr(subprocess.Popen, "path_only", False):
        return
    base = subprocess.Popen

    class PathPopen(base):
        path_only = True

        def __init__(self, args, *a, **kw):
            if isinstance(args, (list, tuple)) and args:
                args = [path_program(os.fspath(args[0]))] + list(args[1:])
            base.__init__(self, args, *a, **kw)
    subprocess.Popen = PathPopen
