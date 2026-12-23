"""vibemaestro-brain store: Hot Memory as one hash-chained op log, its fold, guards, caches and render.

Truth is `hot.jsonl`, one op per line; each line's `prev` is the SHA-256 of the line before (64 zeros for the first), and
`head.json` holds the last `seq` and hash. Every write takes the lock, verifies the whole chain and the head (rc 5 on any
mismatch), folds the log, checks the op, appends one line, rewrites `head.json` atomically, and rewrites the caches
(`hot.json`, `archive.jsonl`, `owner.json`). A cache is used only when its `folded_from` equals the head and its digest matches
its content; otherwise the log is folded again.

Owner items (`G` goals, `D` decisions, `W` windows) are written only by `brain owner …` with a fresh, matching, unused "asked"
record (`record_asked`, called by B1.2's guard-owner hook). Like BatonRun, this guards against slips, not same-user forgery.
`brain op` writes the rest; a request (`R`) and a focus (`P`) in the owner's words carry them, stored whole and never rewritten;
a focus the session opens carries none, and names its goal and when it is done.

The render has two halves: the left brain (the owner's: G with its quote, done and not-doing lines, D with its quote lines,
W) and the right brain (P and R with their quote lines, N, S, Q, X, T, Done, F). Each half is packed into strings of
≤ STRING_MAX UTF-16 units, one SessionStart command each, the left first and never sharing a string with the right, at most
SLOTS strings in all. Done is never written: it is the R, N, X, S and Q items the log closed in the last 24 hours. The caps
come from the project's `.vibemaestro/brain.json` (`config`), each key with a default.
An add to a full right-brain section is queued in the log (`overflow-add`), never refused; the op that makes room moves the
queue's head up in the same line (`promote`). The left brain has no overflow: at its cap an owner add is refused.
The evidence of each rule (`held`, `broke`, a trap's hit) and a goal's progress are ops of the log too (`evidence`,
`progress`); brain_ledger reads them from the log and never stores them twice. A plugin may extend the brain (brain_ext.py):
its data rides under `ext.<name>` of an item or an op, which the fold keeps and never reads.
Standard library only.
"""
import contextlib
import datetime
import glob
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import stat
import struct
import subprocess
import sys
import time
import unicodedata
sys.path.append(os.path.dirname(os.path.abspath(__file__)))   # loaded by path, its parts still import; last: it shadows no standard module
from brain_store_parts import Handle  # noqa: E402
S = Handle(globals())                               # this copy's own names: one another file sets is read as `S.<name>`, here or in a part

WINDOWS = os.name == "nt"
LINEAGE = True                                      # off only in the suites' copies (tests/fixtures/brain.sh): no env var turns it off
if WINDOWS:                                         # no fcntl, no pwd: msvcrt locks, the account comes from the process token
    import ctypes
    import msvcrt
else:
    import fcntl
    import pwd

from brain_store_parts.domain.limits import KINDS, LEFT_LETTERS, FOCUSED, SECTIONS, HALVES, DEFAULT_CAPS  # noqa: E402,F401
from brain_store_parts.app.opsteps import OWNER_LETTERS, OP_LETTERS  # noqa: E402,F401
from brain_store_parts.app.render import QUOTED  # noqa: E402,F401
CAPS = {k: v for k, v in DEFAULT_CAPS.items() if k in KINDS.values()}     # the letters this store writes, at their defaults
from brain_store_parts.domain.limits import (  # noqa: E402,F401
    PRECEDENCE, CONFIG_LEFT, STRING_MAX, SLOTS, LAST_RESERVE, WARN_RATIO, TEXT_MAX, QUOTE_MAX, DONE_LETTERS, DONE_TITLE,
    DONE_SHOWN, STATUS_LETTERS, FIELD_MAX, MEMORY_TARGET)
from brain_store_parts.domain.layout import FIRST_RESERVE, TITLE_ROOM, ANNOTATE_ROOM  # noqa: E402,F401
from brain_store_parts.app.checkup import TEXT_CAPS  # noqa: E402,F401
from brain_store_parts.app.render import (  # noqa: E402,F401
    TEXT_CEIL, LINE_EXTRA, GOAL_EXTRA, QUOTE_SHOWN, QUOTE_LONG, DONE_WINDOW)
FIELD_MAX.update({"differed": 150, "measure": 80})  # a broke's what-differed, a goal's progress measure
FIELD_MAX["blocks"] = 200                           # what a queue item blocks until the owner acts
FIELD_MAX.update({"arg": 80})                      # an extension owner verb's positional value (shown in the dialog)
FIELD_MAX["place"] = 1000                           # the directory the owner names for backups
WHERE_SHOWN = FIELD_MAX["where"]                    # the quote line shows the source whole (an older brain cut it at 30)
from brain_store_parts.domain.limits import LIST_MAX, CLOSES_LETTERS  # noqa: E402,F401
from brain_store_parts.app.opsteps import CLOSES_MAX, LOCK_WAIT, BUDGET_N, BUDGET_WINDOW, SHRINK_MIN  # noqa: E402,F401
from brain_store_parts.app.checkup import FORMAT  # noqa: E402,F401
from brain_store_parts.app.logfold import EXT_NAME  # noqa: E402,F401
from brain_store_parts.app.answering import RECORD_MAX_AGE, DIALOG_MODES  # noqa: E402,F401
from brain_store_parts.app.textguard import BAD_CATEGORIES  # noqa: E402,F401
# letters and symbols that render as nothing: Hangul fillers, the blank braille pattern, Khmer inherent vowels, the grapheme joiner
INVISIBLE = frozenset((0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x2800, 0x3164, 0xFFA0))
from brain_store_parts.domain.limits import DEFAULT_IGNORABLE, QUOTE_NAMES  # noqa: E402,F401
from brain_store_parts.app.textguard import SELECTORS  # noqa: E402,F401
APOSTROPHE_LIKE = frozenset("'`")                   # one is a plain apostrophe; two in a row pass for a `"`
DOTLESS = frozenset("\u0131\u0237")                 # ı ȷ: a mark on one shows the mark alone (ı + U+030E passes for a `"`)
SOFT_DOTTED = frozenset("ij\u012f\u0249\u0268\u03f3\u0456\u0458\u1e2d\u1ecb")   # their dot goes under a mark above,
DOUBLE_MARKS = frozenset("\u030b\u030e\u030f\u0348")    # so a double mark on one shows as ı + U+030E would
from brain_store_parts.app.textguard import MARKS_RUN_MAX  # noqa: E402,F401
EMOJI_BASES = frozenset((0x203C, 0x2049, 0x2139, 0x3030, 0x303D))   # emoji with a FE0F sequence outside So and Sm: ‼ ⁉ ℹ 〰 〽
from brain_store_parts.domain.limits import GENESIS, SESSION_SOURCE, POSIX_MANAGED, WINDOWS_MANAGED  # noqa: E402,F401
from brain_store_parts.app.ownersteps import NO_DIALOG  # noqa: E402,F401
from brain_store_parts.app.logfold import SOUL_CODE, RULE_LETTERS  # noqa: E402,F401
from brain_store_parts.app.answering import VERSION_FLOOR, CLAUDE_PROGRAMS, OFFICIAL_HOSTS, AUTO_WHERE  # noqa: E402,F401
ID_RE = re.compile(r"^[GDWPRNXTSQF][1-9][0-9]{0,5}$")
MANAGED_SETTINGS = WINDOWS_MANAGED if WINDOWS else POSIX_MANAGED
O_BINARY = getattr(os, "O_BINARY", 0)               # Windows opens a file in text mode without it: CRLF written, Ctrl-Z ends a read


class Refused(Exception):
    """A refusal with its exit code: 1 refused, 3 not the writer, 4 worker, 5 log/head mismatch, 6 owner, 64 usage."""

    def __init__(self, rc, msg):
        Exception.__init__(self, msg)
        self.rc = rc
        self.msg = msg


# --- Windows: the account, its access rules, the lock and process trees (ctypes, msvcrt) --------------------------------------

from brain_store_parts.app.process import _WIN, _MINE, access_problem, open_to_others  # noqa: E402,F401
from brain_store_parts.domain.wintext import SID_TRUSTED, SYNCHRONIZE, sid_text, sd_problem  # noqa: E402,F401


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


def _sized(call):
    """The buffer a Windows call fills once it has said its size: call(buffer, size, byref(size needed)), nonzero on success."""
    n = _win()["w"].DWORD(0)
    call(None, 0, ctypes.byref(n))
    if not n.value:
        raise _winerr()
    buf = ctypes.create_string_buffer(n.value)
    if not call(buf, n, ctypes.byref(n)):
        raise _winerr()
    return buf


def my_sids():
    """(the user, the default owner) of this process's token as SID text: who this account is, and whom it makes the owner of
    what it creates (the Administrators group for an elevated administrator)."""
    if not _MINE:
        mine = []
        with _token() as h:
            for cls in (1, 4):                      # TokenUser, TokenOwner: a pointer to a SID that lies in the same buffer
                buf = _sized(lambda b, n, r: _win()["a"].GetTokenInformation(h, cls, b, n, r))
                at = (ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0] or 0) - ctypes.addressof(buf)
                sid = sid_text(buf.raw, at)
                if sid is None:
                    raise OSError("the process token's SID cannot be read")
                mine.append(sid)
        _MINE[:] = mine
    return tuple(_MINE)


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


def private(p):
    """Refused(1) unless the directory `p` is this account's and nobody else's: on Windows, which has no mode to put back."""
    try:
        why = access_problem(p)
    except OSError as e:
        why = "its owner and access list cannot be read (%s)" % e
    if why:
        raise Refused(1, "the brain's directory %s is refused: %s; the brain README's Windows section says how to make it "
                         "private again" % (printable(p), why))


HELD = PermissionError if WINDOWS else OSError      # what taking a lock another open file holds, without waiting, raises


def lock_nb(fd):
    """The lock on the open file `fd`, taken at once, or HELD. POSIX: flock. Windows: msvcrt's lock on byte 0 (past the end of
    the empty lock file), which Windows drops when the file closes or its process ends."""
    if WINDOWS:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def unlock(fd):
    """Give the lock on `fd` back before it closes: Windows may drop a closed file's lock late (POSIX: the close does it)."""
    if WINDOWS:
        with contextlib.suppress(OSError):
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)


from brain_store_parts.app.process import spawn, _job, kill_tree  # noqa: E402,F401


# The processes that started this one (Windows), read so that a parent able to answer the owner's dialog is seen: their
# parent ids from a Toolhelp snapshot, each one's command line from NtQueryInformationProcess, class 60
# (ProcessCommandLineInformation, Windows 8.1 and later), with PROCESS_QUERY_LIMITED_INFORMATION: no read of another process's
# memory. Their working directory and environment live in that memory, so they are not read (README, On Windows).

class Unread(Exception):
    """A running parent process whose command line cannot be read: an owner write is refused, never allowed for want of a look."""


from brain_store_parts.app.process import win_chain  # noqa: E402,F401
from brain_store_parts.domain.wintext import MSYS_ROW, msys_table, us_text, split_cmdline, split_cmdline_w  # noqa: E402,F401


def _msys_bridge():
    """bridge(pid, below) for win_chain: the Windows pid of the parent Git Bash (or Cygwin) keeps for `pid` when `pid`'s program
    sits beside that runtime's DLL, read once from the runtime's own `ps -a` beside it. A Git Bash pid shows its newest
    program, so `pid` waiting on the native program it exec-ed is found by that program, `below`. None for any other
    program. OSError when the table cannot be read, when the process is not in it, when its Git Bash parent is 1 (an ended
    parent, or a native program that started it, whose first program may still wait above the break), or when its parent
    is not in the table."""
    tables = {}

    def bridge(pid, below):
        d = os.path.dirname(S._win_image(pid))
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


# --- where state lives --------------------------------------------------------------------------------------------------------

def account_home():
    """The account's home from the password database (on Windows the profile folder Windows keeps for it): HOME, and on Windows
    USERPROFILE, can be emptied or pointed elsewhere, this cannot."""
    try:
        return win_profile() if WINDOWS else pwd.getpwuid(os.getuid()).pw_dir
    except (KeyError, OSError):
        return ""


from brain_store_parts.app.places import home, config_dir, same_path  # noqa: E402,F401


def state_root():
    x = os.environ.get("XDG_STATE_HOME", "")
    base = x if os.path.isabs(x) else os.path.join(home(), ".local", "state")
    r = os.path.join(base, "vibemaestro", "brain")
    return r.replace("/", "\\") if S.WINDOWS else r    # one spelling on Windows (Git Bash hands C:/…), every path below it the same


class Gone(Refused):
    """The working directory was deleted under the shell (a hook stays silent on it)."""


from brain_store_parts.app.places import (  # noqa: E402,F401
    working_dir, project_dir, project_root, LOG_FILES, holds_brain, _keyed, before_git)


def state_dir(cwd=None):
    """`<state root>/<base name>-<12 hex of the SHA-1 of the project path>`; not created here. With no `cwd`: this session's
    project (its record), else the working directory's. A repository whose own holds no brain: the one its folder had before
    git (before_git), if any."""
    if cwd is None:
        b = bound()
        if b:
            return b["state"]
    p = project_dir(cwd)
    d = _keyed(p)
    return d if holds_brain(d) else before_git(p) or d


# --- the session's own project ------------------------------------------------------------------------------------------------
# A session works in one project, whatever directory its shell has moved to. The hooks know it (CLAUDE_PROJECT_DIR, the
# directory the session started in) and record it under the session id; the CLI has only the session id in the Bash tool's
# environment (CLAUDE_CODE_SESSION_ID, the same in a subagent), so it reads the record. No record, or no session: the cwd.

from brain_store_parts.app.places import (  # noqa: E402,F401
    SESSION_MAX_AGE, _BOUND, shell_dir, session_file, bound, session_note, record_session, sessions_dir, drop_session,
    mark_env, env_marked)


def read_session(sid):
    """{"project", "state"} the session recorded, None when it recorded none; a record that cannot be trusted is refused, so
    the CLI never falls back to another project in silence."""
    p = session_file(sid)
    try:
        with open(p, encoding="utf-8") as f:
            r = json.loads(f.read())
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        raise Refused(1, "this session's project record %s cannot be read (%s); the shell is in %s; nothing was read or "
                         "written" % (p, e.__class__.__name__, shell_dir()))
    if S.WINDOWS:                                   # a record in a sessions/ another account may change is not trusted
        S.private(os.path.dirname(p))
    project, state = (r.get("project"), r.get("state")) if isinstance(r, dict) else (None, None)
    if not (isinstance(project, str) and os.path.isabs(project) and isinstance(state, str)
            and os.path.dirname(os.path.normpath(state)) == os.path.normpath(S.state_root())
            and os.path.basename(state) not in ("", ".", "..", "pending", "sessions")):
        raise Refused(1, "this session's project record %s does not name a project and its brain state directory; the shell "
                         "is in %s; nothing was read or written" % (p, shell_dir()))
    return {"project": project, "state": os.path.normpath(state)}


# --- the project's configuration ----------------------------------------------------------------------------------------------
# `.vibemaestro/brain.json` at the top of the session's work tree, or of its main work tree when it is a linked worktree: every
# worktree of a repository writes one brain log, so all of them, the hooks and the CLI alike, read one file. Every key has a
# default; an unknown key warns and is ignored; a known key with a wrong value, a newer schema or a file that is not a regular
# JSON file makes every item write refuse (rc 1; `brain claim` still works, so a session can take the brain back) while every
# read uses that key's default. A left cap (G, D, W) off its default is flagged: the owner's decision.

from brain_store_parts.domain.limits import (  # noqa: E402,F401
    CONFIG_FILE, CONFIG_SCHEMA, CONFIG_BYTES, RANGES, LEDGER_DEFAULTS, _int_in, left_cap_notes)
from brain_store_parts.app.checkup import DEFAULT_UNTOUCHED  # noqa: E402,F401
from brain_store_parts.app.config import (  # noqa: E402,F401
    LEDGER_RANGES, _PROJECT, _ROOT, _CONF, use_project, config_root, main_tree, read_ledger, conf, cap, quote_max,
    untouched_days, check_config, config_notes, config_line, ensure_dir, test_pause, replace, now_iso, _ISO, parse_iso)
from brain_store_parts.app.places import _git  # noqa: E402,F401


def read_config(root):
    """{"caps", "text_max", "text_caps", "quote_max"} with every default filled, plus "found" (the file exists), "warnings"
    (unknown keys), "errors" (a wrong value, a newer schema, not JSON: the key's default is used) and "left" ([(letter, value,
    default)] of each left cap off its default)."""
    out = {"caps": dict(DEFAULT_CAPS), "text_max": TEXT_MAX, "text_caps": dict(TEXT_CAPS), "quote_max": QUOTE_MAX,
           "found": False, "warnings": [], "errors": [], "left": [], "path": os.path.join(root, CONFIG_FILE)}
    out["ledger"] = dict(LEDGER_DEFAULTS)
    out["untouched"] = dict(DEFAULT_UNTOUCHED)
    out["soul_file"], out["memory_target"] = None, MEMORY_TARGET
    try:
        fd = os.open(out["path"], os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | O_BINARY)    # a FIFO opens at once instead of waiting for a writer
    except FileNotFoundError:
        return out
    except OSError as e:
        out["found"] = True
        out["errors"].append("cannot be read (%s)" % e.__class__.__name__)
        return out
    out["found"] = True
    try:
        with os.fdopen(fd, "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                out["errors"].append("is not a regular file")
                return out
            data = f.read(CONFIG_BYTES + 1)
        if len(data) > CONFIG_BYTES:
            raise ValueError
        c = json.loads(data.decode("utf-8"))
        if not isinstance(c, dict):
            raise ValueError
    except OSError as e:
        out["errors"].append("cannot be read (%s)" % e.__class__.__name__)
        return out
    except (ValueError, UnicodeDecodeError, RecursionError):
        out["errors"].append("is not a JSON object of at most %d bytes" % CONFIG_BYTES)
        return out
    schema = c.get("schema", CONFIG_SCHEMA)
    if not isinstance(schema, int) or isinstance(schema, bool) or schema < 1:
        out["errors"].append("schema must be %d" % CONFIG_SCHEMA)
    elif schema > CONFIG_SCHEMA:
        out["errors"].append("schema %d is newer than this brain reads (%d): update vibemaestro-brain" % (schema, CONFIG_SCHEMA))
        return out
    for k in sorted(c):
        if k not in ("schema", "caps", "text_max", "text_caps", "quote_max", "ledger", "untouched", "soul_file", "memory_target"):
            out["warnings"].append("unknown key %s (ignored)" % printable(json.dumps(k))[:40])
    read_ledger(c, out)
    if "soul_file" in c:                            # the file that holds the SOUL lines, relative to this file's work tree
        v = c["soul_file"]
        if isinstance(v, str) and 0 < len(v) <= 1024 and "\x00" not in v:
            out["soul_file"] = v
        else:
            out["errors"].append("soul_file must be a path of 1 to 1024 characters")
    for key, letters in (("caps", DEFAULT_CAPS), ("text_caps", DEFAULT_CAPS), ("untouched", DEFAULT_UNTOUCHED)):
        if key not in c:
            continue
        if not isinstance(c[key], dict):
            out["errors"].append("%s must be an object of letters" % key)
            continue
        for k in sorted(c[key]):
            if k not in letters:
                out["warnings"].append("unknown key %s.%s (ignored)" % (key, printable(json.dumps(k))[:40]))
            elif _int_in(c[key][k], key):
                out[key][k] = c[key][k]
            else:
                out["errors"].append("%s.%s must be an integer from %d to %d" % ((key, k) + RANGES[key]))
    for key in ("text_max", "quote_max", "memory_target"):
        if key in c:
            if _int_in(c[key], key):
                out[key] = c[key]
            else:
                out["errors"].append("%s must be an integer from %d to %d" % ((key,) + RANGES[key]))
    out["left"] = [(k, out["caps"][k], DEFAULT_CAPS[k]) for k in CONFIG_LEFT if out["caps"][k] != DEFAULT_CAPS[k]]
    return out


@contextlib.contextmanager
def locked(d, wait=None):
    """The store lock; with `wait` seconds, Refused(1) when it is still held then (a hook must not hang on a writer)."""
    ensure_dir(d)
    fd = os.open(os.path.join(d, "lock"), os.O_RDWR | os.O_CREAT | O_BINARY, 0o600)
    try:
        if wait is None and not WINDOWS:
            fcntl.flock(fd, fcntl.LOCK_EX)
        else:                                       # Windows waits by trying again: msvcrt's own wait gives up after 10 s
            end = time.monotonic() + (float("inf") if wait is None else wait)
            while True:
                try:
                    lock_nb(fd)
                    break
                except HELD:
                    if time.monotonic() >= end:
                        raise Refused(1, "the store lock is held by another process")
                    time.sleep(0.02)
        yield
    finally:
        unlock(fd)
        os.close(fd)


def _write_file(path, data):
    """Atomic write, 0600, with the same bytes on every system (no CRLF on Windows)."""
    tmp = "%s.%d.tmp" % (path, os.getpid())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | O_BINARY, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        replace(tmp, path)
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


# --- the log ------------------------------------------------------------------------------------------------------------------

from brain_store_parts.domain.records import line_hash, dumps, OLDER_TITLE, head_of  # noqa: E402,F401
from brain_store_parts.app.logfold import _MD_VERSION, cache_seq, append_many  # noqa: E402,F401


def read_head(d):
    p = os.path.join(d, "head.json")
    if not os.path.exists(p):
        return None
    try:
        h = json.load(open(p, encoding="utf-8"))
        return {"seq": int(h["seq"]), "sha256": str(h["sha256"])}
    except (ValueError, KeyError, TypeError, OSError, OverflowError):
        return {"seq": -1, "sha256": "unreadable"}


def verify(d):
    """(raw lines, ops) of a log whose chain and head agree; raises Refused(5) naming the first break."""
    p = os.path.join(d, "hot.jsonl")
    raw = []
    if os.path.lexists(p):
        try:
            with open(p, "rb") as f:
                data = f.read()
        except OSError as e:
            raise Refused(5, "hot.jsonl cannot be read (%s); the log does not match head.json" % e.__class__.__name__)
        if data and not data.endswith(b"\n"):
            raise Refused(5, "hot.jsonl: the last line is cut (no newline); the log does not match head.json")
        raw = data.split(b"\n")[:-1] if data else []
    ops, prev = [], GENESIS
    for i, b in enumerate(raw, 1):
        try:
            o = json.loads(b.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise Refused(5, "hot.jsonl line %d: not JSON; the chain is broken" % i)
        if not isinstance(o, dict) or o.get("seq") != i:
            raise Refused(5, "hot.jsonl line %d: seq is not %d; the chain is broken" % (i, i))
        if o.get("prev") != prev:
            raise Refused(5, "hot.jsonl line %d: prev does not match line %d; the chain is broken (a hand edit?)" % (i, i - 1))
        prev = line_hash(b)
        ops.append(o)
    head = read_head(d)
    cs, name = cache_seq(d)
    if cs > len(raw):
        raise Refused(5, "%s was made from seq %d, past the log's %d lines: the log lost lines; writes stop, the evidence "
                         "stays" % (name, cs, len(raw)))
    if head is None:
        if raw:
            raise Refused(5, "head.json is missing while hot.jsonl has %d lines" % len(raw))
    elif head != {"seq": len(raw), "sha256": prev if raw else GENESIS}:
        raise Refused(5, "head.json (seq %s) does not match the log's tail (seq %d): a truncated or edited log stops all "
                         "writes; the evidence stays" % (head.get("seq"), len(raw)))
    return raw, ops


def append(d, raw, op):
    """Append one op after `raw` (already verified under the lock); returns the new raw list. When the line or the head cannot
    be written whole, the log is cut back to its old length before the error is raised: a line with no head stops every
    read and write (rc 5), and a write from SessionStart must leave the log as it found it."""
    return append_many(d, raw, [op])


# --- the fold -----------------------------------------------------------------------------------------------------------------

from brain_store_parts.domain.records import empty_state, _retire  # noqa: E402,F401
from brain_store_parts.app.logfold import _new_item, apply, PROMOTING, _promote, fold  # noqa: E402,F401


# --- caches -------------------------------------------------------------------------------------------------------------------

from brain_store_parts.domain.records import digest, archive_lines, cache_head, CAPS_KEYS, _SIZE  # noqa: E402,F401
from brain_store_parts.app.logfold import (  # noqa: E402,F401
    write_caches, caps_values, caps_as, write_render, _MORE, _ITEM, _HALF, _LEFT, _left_fits, review_forms, due_forms,
    render_key, cache_state, cache_problems, load)


def load_ops(d):
    """(head, state, ops): `load` with the log's ops, which it parses anyway (the ledger is read from them)."""
    raw, ops = verify(d)
    head = head_of(raw)
    st = cache_state(d, head)
    return head, (st if st is not None else fold(ops)), ops


# --- text guards --------------------------------------------------------------------------------------------------------------

from brain_store_parts.app.textguard import check_text, _marks_run, check_list  # noqa: E402,F401


_IGNORABLE_STARTS = [a for a, _ in DEFAULT_IGNORABLE]     # the ranges are sorted and apart: one bisect finds the only candidate


def ignorable(c):
    import bisect                                   # here: only this function needs it
    o = ord(c)
    i = bisect.bisect_right(_IGNORABLE_STARTS, o) - 1
    return i >= 0 and o <= DEFAULT_IGNORABLE[i][1]


from brain_store_parts.app.textguard import (  # noqa: E402,F401
    selector_fits, skeleton, is_bad, escaped, _OLDER_RULES, older_rules)


def quote_like(value):
    """The first character of `value` that is not plain, None when every one is: a field shown before others inside quotes
    takes only an allowlist, since a blocklist of what can pass for a `"` or reverse the line cannot be complete (U+1CD3,
    U+02F5, U+0660 passed one). Plain: a letter (Lu, Ll, Lt, Lo) of bidi class L; a combining mark right after one or after
    another such mark; a decimal digit of bidi class L or EN; a space; ASCII punctuation other than `"`. A character whose name
    is a quote's (QUOTE_NAMES) is never plain, nor a second apostrophe-like character (APOSTROPHE_LIKE) right after one, nor a
    mark on a dotless i or j (DOTLESS), nor a double mark on a soft-dotted one (i + U+030E). A script's own letters and marks
    (Tifinagh, polytonic Greek in NFD, Vietnamese in NFD) stay plain."""
    prev, tick, dotless, soft = False, False, False, False   # before: a plain letter or a mark on one; a tick; ı or ȷ; i, j…
    import string                                   # here: only this function needs it
    for c in value:
        if c in APOSTROPHE_LIKE and tick:
            return c
        tick = c in APOSTROPHE_LIKE
        if (dotless and unicodedata.category(c) in ("Mn", "Mc")) or (soft and c in DOUBLE_MARKS):
            return c
        dotless, soft = c in DOTLESS, c in SOFT_DOTTED or (soft and unicodedata.category(c) in ("Mn", "Mc"))
        if c.isascii():
            ok = c == " " or c.isalnum() or (c in string.punctuation and c != '"')
            prev = c.isalpha()
        else:
            cat, bidi = unicodedata.category(c), unicodedata.bidirectional(c)
            ok = ((cat in ("Lu", "Ll", "Lt", "Lo") and bidi == "L") or (cat in ("Mn", "Mc") and prev)
                  or (cat == "Nd" and bidi in ("L", "EN"))) and not any(n in unicodedata.name(c, "") for n in QUOTE_NAMES)
            prev = ok and cat in ("Lu", "Ll", "Lt", "Lo", "Mn", "Mc")
        if not ok:
            return c
    return None


FLAG_TAGS = tuple("".join(chr(0xE0000 + ord(ch)) for ch in w) + "\U000E007F" for w in ("gbeng", "gbsct", "gbwls"))   # the RGI
                                                    # subdivision flags after U+1F3F4: any other tag run would be hidden text


from brain_store_parts.app.textguard import _joinable, clean_line, printable, sdlc_filter, utf8_env  # noqa: E402,F401


def sdlc_file(rel):
    """Path of the file `rel` of vibemaestro-sdlc: the plugin registry first, then the marketplace layout; else None."""
    try:
        reg = json.load(open(os.path.join(config_dir(), "plugins", "installed_plugins.json"), encoding="utf-8"))
        for key, entries in sorted((reg.get("plugins") or {}).items()):
            if key.split("@")[0] == "vibemaestro-sdlc":
                for e in entries or []:
                    f = os.path.join(str(e.get("installPath", "")), rel)
                    if os.path.isfile(f):
                        return f
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    f = os.path.join(os.path.dirname(here), "vibemaestro-sdlc", rel)
    return f if os.path.isfile(f) else None


def sanitize(d, texts):
    """Run every text through sdlc's filter once; refuse (rc 1) on a hit, printing only the masked form, or when it cannot run."""
    texts = [t for t in texts if t]
    if not texts:
        return
    # the filter's patterns also run on a skeleton of each text: marks and selectors removed (one between every character of a
    # token would split it for the filter), then NFKC (fullwidth or styled letters back to plain ones)
    seen = set(texts)
    texts += [k for k in dict.fromkeys(skeleton(t) for t in texts) if k not in seen]
    f = sdlc_filter()
    if not f:
        raise Refused(1, "vibemaestro-sdlc's sensitive-value filter (gates/pr_sensitive.py) was not found; writes are refused "
                         "until it is installed")
    try:
        r = subprocess.run([sys.executable, f, "--text", "--cwd", d], input="\n".join(texts), capture_output=True,
                           encoding="utf-8", env=utf8_env(), timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        raise Refused(1, "the sensitive-value filter could not run (%s); the write is refused" % e.__class__.__name__)
    if r.returncode == 0:
        return
    if r.returncode == 1:
        masked = [re.sub(r"\s+sha256=\S+", "", l.replace("stdin text: ", "")).strip()
                  for l in r.stdout.splitlines() if l.startswith("RED")]
        raise Refused(1, "a sensitive value; nothing was written: %s" % "; ".join(masked or ["(masked)"]))
    raise Refused(1, "the sensitive-value filter did not conclude (rc %d); the write is refused" % r.returncode)


# --- who may write ------------------------------------------------------------------------------------------------------------

from brain_store_parts.app.places import session_id, worker, check_worker, check_caller, check_writer, by, claim_op  # noqa: E402,F401


# --- "asked" records (written by B1.2's guard-owner hook) ---------------------------------------------------------------------

from brain_store_parts.app.answering import (  # noqa: E402,F401
    void_records, record_asked, find_record, take_record, claude_index, headless, print_run, asked_from, proc_start, lineage)


# --- programmatic answerers ------------------------------------------------------------------

from brain_store_parts.domain.claude import _has_permission_request, _flag_values, prompt_tool  # noqa: E402,F401
from brain_store_parts.app.answering import (  # noqa: E402,F401
    _json_file, _drive_abs, _plugin_answers, _worktrees, _is_claude, official_host, claude_programs, claude_version,
    auto_refusal)


def _ancestors(pids=False):
    """[(argv, cwd or None, CLAUDE_CONFIG_DIR or None, HOME or None)] of the ancestor processes (Linux /proc, else `ps` without
    cwd; Windows: win_ancestors, the command line only, Unread when one cannot be read). pids (POSIX): each led by its pid."""
    if WINDOWS:
        return win_ancestors()
    out, pid = [], os.getppid()
    for _ in range(64):
        if pid <= 1:
            break
        argv, ppid, cwd, cfg, hm = None, 0, None, None, None
        try:
            with open("/proc/%d/cmdline" % pid, "rb") as f:
                argv = [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
            with open("/proc/%d/stat" % pid) as f:
                ppid = int(f.read().rsplit(")", 1)[1].split()[1])
            try:
                cwd = os.readlink("/proc/%d/cwd" % pid)
                with open("/proc/%d/environ" % pid, "rb") as f:
                    for kv in f.read().split(b"\0"):
                        if kv.startswith(b"CLAUDE_CONFIG_DIR="):
                            cfg = kv.split(b"=", 1)[1].decode("utf-8", "replace")
                        elif kv.startswith(b"HOME="):
                            hm = kv.split(b"=", 1)[1].decode("utf-8", "replace")
            except OSError:
                pass
        except (OSError, ValueError, IndexError):
            try:
                r = subprocess.run(["ps", "-o", "ppid=,args=", "-p", str(pid)], capture_output=True, text=True, timeout=5)
                ppid_s, _, args = r.stdout.strip().partition(" ")
                ppid, argv = int(ppid_s), args.split()
            except (OSError, ValueError, subprocess.SubprocessError):
                break
        out.append((pid, argv or [], cwd, cfg, hm))
        pid = ppid
    return out if pids else [t[1:] for t in out]


def answerers(project=None):
    """What can answer Claude Code's permission prompt in place of a human, as far as settings and processes show. It reads
    the union of every place the running session may take settings from (each config directory, each worktree of the
    repository, each ancestor's working directory), so a call from another directory or environment can only see more."""
    found = []
    try:
        anc = _ancestors()
    except Unread as e:
        anc = []
        found.append("a parent process whose command line the brain cannot read (%s)" % e)
    # ~/.claude by HOME and by the password database (HOME can be emptied or moved), this process's config directory (a
    # relative one from its cwd), and each ancestor's config directory and ~/.claude (relative ones from that ancestor's cwd)
    homes = (os.environ.get("HOME", ""), account_home()) + ((os.environ.get("USERPROFILE", ""),) if WINDOWS else ())
    cfgs = [os.path.join(h, ".claude") for h in homes if os.path.isabs(h)]   # Windows: Node and Bun take ~ from USERPROFILE
    cfgs.append(config_dir())
    rel = lambda v, cwd: v if os.path.isabs(v) or not cwd else os.path.join(cwd, v)
    cfgs += [rel(c, cwd) for _, cwd, c, _ in anc if c]
    cfgs += [os.path.join(rel(h, cwd), ".claude") for _, cwd, _, h in anc if h]
    cfgs = [c for c in cfgs if os.path.isabs(c)]
    roots = [project or project_root()] + _worktrees() + [a[1] for a in anc if a[1]]
    files = [("user settings", os.path.join(c, "settings.json")) for c in cfgs]
    for r in roots:
        files += [("project settings", os.path.join(r, ".claude", "settings.json")),
                  ("local settings", os.path.join(r, ".claude", "settings.local.json"))]
    files += [("managed settings", p) for p in MANAGED_SETTINGS]
    enabled, seen = {}, set()
    for label, p in files:
        key = os.path.realpath(p)
        if key in seen:
            continue
        seen.add(key)
        s = _json_file(p)
        if _has_permission_request(s):
            found.append("a PermissionRequest hook in the %s" % label)
        if isinstance(s, dict) and isinstance(s.get("enabledPlugins"), dict):
            enabled.update({k: v for k, v in s["enabledPlugins"].items() if v is True or k not in enabled})
    for c in sorted(set(cfgs)):
        reg = _json_file(os.path.join(c, "plugins", "installed_plugins.json"))
        plugins = reg.get("plugins") if isinstance(reg, dict) else None
        for key, entries in sorted(plugins.items() if isinstance(plugins, dict) else []):
            if enabled.get(key) is not True:
                continue
            for e in entries if isinstance(entries, list) else []:
                if isinstance(e, dict) and _plugin_answers(str(e.get("installPath", ""))):
                    found.append("a PermissionRequest hook in the enabled plugin %s" % key.split("@")[0])
    # the official host's Claude Code is excused only when every process with a prompt tool has its command line: an SDK app
    # run inside the host inherits its entry point but not its command line, while a Git Bash fork of one process keeps it
    # (win_ancestors gives each process twice, split both ways: a process is its pair)
    step, skip = 2 if WINDOWS else 1, __import__("brain_host")._app_launcher(anc)   # the macOS app's launcher, folded: brain_host.py
    procs = [tuple(tuple(a) for a, _c, _g, _h in anc[i - i % step:i - i % step + step]) for i in range(len(anc))]
    tools = {procs[i] for i, (argv, _c, _g, _h) in enumerate(anc) if prompt_tool(argv) and i != skip}
    for i, (argv, cwd, _, _) in enumerate(anc):
        if prompt_tool(argv) and i != skip and not (official_host(argv) and tools == {procs[i]}):
            found.append("a process started with --permission-prompt-tool")
        for v in _flag_values(argv, "--settings"):
            if WINDOWS and not cwd and not v.lstrip().startswith("{") and not _drive_abs(v):
                found.append("a --settings of a parent process names a relative path, which the brain cannot find on Windows")
                s = None
            elif v.lstrip().startswith("{"):
                try:
                    s = json.loads(v)
                except ValueError:
                    s = None
            else:
                s = _json_file(v if os.path.isabs(v) or not cwd else os.path.join(cwd, v))
            if _has_permission_request(s):
                found.append("a PermissionRequest hook in --settings of a parent process")
        for v in _flag_values(argv, "--plugin-dir"):
            if WINDOWS and not cwd and not _drive_abs(v):
                found.append("a --plugin-dir of a parent process names a relative path, which the brain cannot find on Windows")
            elif _plugin_answers(v if os.path.isabs(v) or not cwd else os.path.join(cwd, v)):
                found.append("a PermissionRequest hook in a --plugin-dir of a parent process")
    return sorted(set(found))


# --- the installed brain ------------------------------------------------------------------------------------------------------
# The log is written by one code: the vibemaestro-brain the settings enable, whose hooks run. A `brain` from an older copy on
# PATH would write with older code, so a brain that is not the installed one refuses writes and says so on reads; when the
# installed one cannot be told, nothing is refused.

BRAIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
from brain_store_parts.domain.claude import WRITES  # noqa: E402,F401
from brain_store_parts.app.installed import (  # noqa: E402,F401
    installed_brain, in_tree, foreign_brain, brain_bins, path_chain, path_origin, path_lines)


# --- extensions ---------------------------------------------------------------------------------------------------------------
# Another plugin may add to the brain through one declared script, which brain_ext.py runs in its own process. Finding one is
# here, so a brain with none never loads brain_ext. It reads the registry as vibemaestro-sdlc reads a rule pack.

from brain_store_parts.app.installed import (  # noqa: E402,F401
    EXT_MARKER, EXT_DEPENDENCY, EXT_FILE_MAX, SCOPE_RANK, _EXT_FOUND, session_project, plain, inside, applicable, enabled_ids,
    extension_roots, extensions)
from brain_store_parts.domain.claude import EXT_TITLE, EXT_NOTE, depends_on  # noqa: E402,F401


def json_capped(path, cap, follow=True):
    """The JSON value of the file at `path`, None when it is missing, larger than `cap` bytes, not UTF-8 JSON, or (with
    follow=False) a symlink."""
    try:
        fd = os.open(path, os.O_RDONLY | O_BINARY | (0 if follow else getattr(os, "O_NOFOLLOW", 0)))
        with os.fdopen(fd, "rb") as f:
            data = f.read(cap + 1)
        return json.loads(data.decode("utf-8")) if len(data) <= cap else None
    except (OSError, ValueError, UnicodeDecodeError, RecursionError):
        return None


# --- render -------------------------------------------------------------------------------------------------------------------

from brain_store_parts.domain.layout import (  # noqa: E402,F401
    _left, DAY_RE, CARD_MAX, CARD_LINE, CARD_TITLE, parse_day, when, review_text, last_of, successor, focus_of, goal_of, units,
    cut_units, _joins, cut_symbols)
from brain_store_parts.app.render import (  # noqa: E402,F401
    DUE_AHEAD, CARD_FOCUS, today, days_to, review_part, text_max, line_max, _TAGGED, _UNFOCUSED, older_tags, older_focus,
    item_line, links_tail, quote_line, blocks_line, goal_lines, done_items, done_line, done_lines, HALF_TITLES)
TITLE_SET = frozenset([t for _, t in SECTIONS] + [DONE_TITLE])
from brain_store_parts.domain.layout import (  # noqa: E402,F401
    CONT, titled, retitled, queue, queue_counts, overflow_line, budget, pack, half_of)
from brain_store_parts.app.render import (  # noqa: E402,F401
    MATRIX_LINE, due_line, item_groups, half_groups, render_strings, render_all, half_empty)


# --- the review card ----------------------------------------------------------------------------------------------------------

from brain_store_parts.domain.layout import fit_items, FOCUS_FILE_MAX, FOCUS_TIME_RE, card_text  # noqa: E402,F401
from brain_store_parts.app.render import card_lines, LOSS_PENDING, last_loss  # noqa: E402,F401


def focus_counts(ids):
    """The card's counts line of each live focus in `ids`: the `line` of `kb.py focus`'s file for the session's project with its
    time, else `P1: not counted yet` (no file, one that cannot be read or does not parse, or one that names another focus).
    The file is `<state base>/vibemaestro/focus/<place key>/<P>.json`; the key is sdlc's (`project-` and 16 hex of the SHA-256
    of git's common directory), computed here: the brain reads sdlc's file and imports nothing from it.
    shortcut: outside git the key is of the directory, which sdlc never writes under: not counted yet, until a dotfiles repo
    or a non-git project needs counts."""
    if not ids:
        return []                                   # no focus: no git call
    try:
        key = "project-" + hashlib.sha256(project_dir(session_project()).encode("utf-8", "surrogateescape")).hexdigest()[:16]
        base = os.path.join(os.path.dirname(S.state_root()), "focus", key)
    except (OSError, ValueError, Refused):          # ValueError: a project path with a NUL or a lone surrogate
        return ["%s: not counted yet" % p for p in ids]
    out = []
    for p in ids:
        try:
            fd = os.open(os.path.join(base, p + ".json"), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | O_BINARY)
            try:
                data = os.read(fd, FOCUS_FILE_MAX + 1) if stat.S_ISREG(os.fstat(fd).st_mode) else b""
            finally:
                os.close(fd)
            rec = json.loads(data.decode("utf-8")) if len(data) <= FOCUS_FILE_MAX else None
            line, t = rec.get("line"), rec.get("time")
            if rec.get("focus") != p or not isinstance(line, str) or not line.startswith(p + ": ") or not FOCUS_TIME_RE.match(str(t)):
                raise ValueError(p)
            out.append("%s (%s)" % (cut_units(clean_line(line), CARD_LINE - 14), t[5:16].replace("T", " ")))   # the time always shows
        except (OSError, ValueError, RecursionError, AttributeError):   # AttributeError: a JSON that is not an object
            out.append("%s: not counted yet" % p)
    return out


# --- writes -------------------------------------------------------------------------------------------------------------------

from brain_store_parts.domain.itemrules import (  # noqa: E402,F401
    next_id, live, chain_root, moved, with_closes, changed, session_focus)
from brain_store_parts.app.opsteps import (  # noqa: E402,F401
    budget_used, cap_warning, check_cap, moves_up, placement, get_item, get_live, episode_line, anchor_warning, closes_list,
    closes_seen, peek, layer_args, JIRA_RX, JIRA_MAX, check_jira, check_focus_words, check_focus_due, check_points)


def write(build, ops_too=False):
    """Run `build(d, st) -> (op, texts, message, extra)` under the lock and append its op; returns the printed message. Refused
    while the project's configuration holds a wrong value. With `ops_too`, `build(d, st, ops)` also gets the log's ops (the
    ledger is read from them)."""
    check_caller()
    check_config()
    d = S.state_dir()
    with locked(d):
        raw, ops = verify(d)
        st = fold(ops)
        check_writer(st)
        test_pause()
        op, texts, msg, after = build(d, st, ops) if ops_too else build(d, st)
        S.sanitize(d, texts)
        t = now_iso()
        claim = claim_op(st, t) if st["writer"] is None else None
        op = dict(op, t=t, by=by())
        trial = json.loads(dumps(st))               # fold first, append after: an op the fold refuses never reaches the log
        for i, o in enumerate([claim, op] if claim else [op], len(raw) + 1):
            apply(trial, json.loads(dumps(dict(o, seq=i))))
        if claim:
            raw = S.append(d, raw, claim)
            apply(st, dict(claim, seq=len(raw)))
        raw = S.append(d, raw, op)
        apply(st, json.loads(raw[-1].decode("utf-8")))
        if after:
            after()
        msg += caches_after_append(d, st, raw)
    return msg


def caches_after_append(d, st, raw):
    """Rewrite the caches once the op is in the log. A failure here is not a refusal: the op is written (a retry would write it
    twice), and the next read folds the log again. Returns the warning to print, or ""."""
    try:
        write_caches(d, st, head_of(raw))
    except OSError as e:
        return ("\nwarning: written as seq %d, but the caches could not be rewritten (%s); the next read folds the log again"
                % (len(raw), e.__class__.__name__))
    return ""


KIND_OF = {v: k for k, v in KINDS.items()}         # an id's letter: its kind's name


def ext_options(verb, kind, extopts, claims):
    """({(extension, option): value}, brain's claimable options left to brain) for `brain op VERB` of `kind`. `extopts`:
    {option: value} of the options extensions added to the parser; `claims`: {option: value} of brain's own options an
    extension may take for a kind brain does not use them on (a session's --goal). With no extension, nothing is imported and
    every claimable value stays brain's, whose own checks refuse it on the wrong kind."""
    given = any(v is not None for v in list((extopts or {}).values()) + list(claims.values()))
    if not given or not extensions():
        return {}, claims
    import brain_ext
    taken = {o: v for o, v in claims.items()
             if v is not None and kind not in brain_ext.CLAIMABLE[(verb, o)] and brain_ext.claimed(verb, kind, o)}
    return brain_ext.route(verb, kind, dict(extopts or {}, **taken)), {o: None if o in taken else v for o, v in claims.items()}


from brain_store_parts.app.opsteps import (  # noqa: E402,F401
    ext_check, check_blocks, op_add, op_close, op_supersede, link_close, op_counter, op_words, op_link,
    op_progress, claim, release)
from brain_store_parts.domain.itemrules import notes_text, NO_FCNTL, BATON_WINDOWS, link_reason  # noqa: E402,F401


def why(e):
    """An error in a few words for a note line: its class, and `run brain doctor` when the log may be left past its head."""
    return e.__class__.__name__ + ("; run brain doctor" if "may be left past head.json" in str(e) else "")


def op_evidence(rule, result, pointer, differed=None, session=None, via=None, extopts=None, as_pr=None, machine=False,
                proof=False):
    """`brain op held|broke RULE` and a trap's `brain op hit`: one `evidence` op. RULE is a live D, T or F item or a SOUL code;
    `session` a session item, recorded as the root of its chain, or else `as_pr` (`pr:owner/name#n`, brain op merge-evidence)
    stored as it is. A `machine` write (merge-evidence, from worker text) is refused (1) when the rule already has this result
    from this pointer (a hit is a held), and for a SOUL code not live (soul_codes), as is any write for one in a child of a
    parent SOUL, whose live codes are its file's. `proof` (merge-evidence's held from an answer the post-check accepted) is
    stored when given."""
    import brain_ledger as L
    kind, value = L.rule_arg(rule, hit=via == "hit")
    check_text("pointer", pointer, required=via != "hit")
    if result == "broke":
        check_text("differed", differed)
    verb = "hit" if via == "hit" else result
    given, _ = ext_options(verb, None, extopts, {})

    def build(d, st, ops):
        op = {"op": "evidence", "result": result, "soul" if kind == "soul" else "id": value}
        if kind == "id":
            L.check_rule_item(st, value, hit=via == "hit")
        op.update({k: v for k, v in (("pointer", pointer), ("differed", differed), ("via", via), ("proof", proof)) if v})
        if session is not None:
            op["session"] = L.check_session(st, session)
        elif as_pr:
            op["session"] = as_pr
        key = "[%s]" % value if kind == "soul" else value
        if kind == "soul" and (machine or L.parent_soul()) and value not in L.soul_codes(ops):   # a parent SOUL: its file's
            raise Refused(1, L.not_live(key))
        if machine and any(e["result"] == result and e["pointer"] == pointer
                           for e in (L.read(ops).get(key) or {}).get("events", [])):
            raise Refused(1, "%s has a %s from %s already" % (key, result, pointer))
        texts, notes = ext_check(verb, None, given, op, d, st, ops, [pointer, differed])
        led = L.read(ops + [dict(op, t=now_iso(), seq=len(ops) + 1, by=by())])   # the ledger with this entry, read once
        msg = "%s %s: %s" % ("hit" if via == "hit" else result, key, L.summary(led[key]["events"]))
        return op, [pointer, differed] + texts, msg + notes_text(notes), None
    return S.write(build, ops_too=True)


# --- owner writes -------------------------------------------------------------------------------------------------------------

from brain_store_parts.domain.itemrules import GOAL_FIELDS, SCOPES, FIELDS_FOR  # noqa: E402,F401
from brain_store_parts.app.ownersteps import (  # noqa: E402,F401
    SIGN_AGAIN_STOPS, WINDOW_LOWERS, WINDOW_NEVER, WINDOW_NEVER_BATONS, WINDOW_LIFE_MAX, WINDOW_KIT, WINDOW_WORDS_MAX)
WINDOW_NEVER_SHOWN = "%s, the owner merge, a change to the machine's permissions or to who signs" % ", ".join(WINDOW_NEVER)
WINDOW_NEVER_WHY = "%s, %s, or a call naming a Claude Code settings file" % (", ".join(WINDOW_NEVER), ", ".join(WINDOW_NEVER_BATONS))


from brain_store_parts.app.ownersteps import (  # noqa: E402,F401
    window_scope_check, window_scope_line, DECISION_KIND, owner_add_line)


# --- the SOUL line of an owner step -----------------------------------------------------------------------------------------
# `--soul-line "[S14] text"` on the owner's SOUL step (promote, an extension's archive or pin): the step carries the line and
# the file (`soul_file`, by its real path), the dialog shows both, and once the step is written vibemaestro-sdlc's kit baton
# kit:soul-line adds the line to the file (or removes it, for a pin: the code back as a decision). The baton finds the step in
# this log itself and uses it once.

SOUL_LINE_RE = re.compile(r"\[(%s)\] (.+)" % SOUL_CODE.pattern)
from brain_store_parts.app.ownersteps import (  # noqa: E402,F401
    SOUL_TEXT_MAX, soul_line_of, soul_suffix, pointer_code, ext_verb, owner)
from brain_store_parts.domain.itemrules import SOUL_RUN_SECONDS, soul_digest, stored_lines, ext_digest  # noqa: E402,F401


def soul_line_for(ns):
    """The SOUL line an owner call carries ({code, action, text, file, sha}), resolved once per call and kept on `ns`, so the
    dialog and the digest bound to its record name the same file; None without --soul-line. A pin removes the line, a
    promote or an archive adds it."""
    if "_soul" not in vars(ns):
        value = getattr(ns, "soul_line", None)
        _, spec = ext_verb(ns.verb) if value is not None else (None, None)
        ns._soul = None if value is None else soul_line_of(value, "remove" if spec and spec["effect"] == "pin" else "add")
    return ns._soul


def run_soul_line(sl):
    """Run kit:soul-line for the step just written; one line on what happened (the review card names a file and brain that
    still differ)."""
    tag = "[%s]" % sl["code"]
    baton = sdlc_file(os.path.join("scripts", "baton.py"))
    if not baton:
        return "the SOUL line %s was not written: vibemaestro-sdlc's baton.py was not found" % tag
    args = ["kit:soul-line", "--file", sl["file"], "--code", sl["code"], "--action", sl["action"], "--text", sl["text"]]
    try:
        r = subprocess.run([sys.executable, baton, "go"] + args, cwd=project_root(), capture_output=True, encoding="utf-8",
                           errors="replace", env=utf8_env(), timeout=SOUL_RUN_SECONDS)
        rc, last = r.returncode, ([l for l in (r.stdout + r.stderr).splitlines() if l.strip()] or [""])[-1]
    except (OSError, subprocess.SubprocessError) as e:
        rc, last = None, e.__class__.__name__
    with contextlib.suppress(Refused, OSError):
        episode_line(S.state_dir(), session_id(), "soul-line", code=sl["code"], action=sl["action"], rc=rc)
    if rc == 0:
        return "the SOUL line %s %s %s (kit:soul-line)" % (tag, "added to" if sl["action"] == "add" else "removed from",
                                                           printable(sl["file"]))
    if rc not in (0, None) and S.WINDOWS and NO_FCNTL in r.stdout + r.stderr:
        return "the SOUL line %s was not written: %s; the rest of the brain works" % (tag, BATON_WINDOWS % "writes it")
    if rc == 8:
        return ("the SOUL line %s waits for a signature (this machine's baton mode): the session runs `baton go %s` alone in "
                "a Bash call" % (tag, " ".join(shlex.quote(a) for a in args)))
    return "the SOUL line %s was not written (kit:soul-line %s: %s); the review card names the difference" % (
        tag, "rc %s" % rc if rc is not None else "did not run", printable(last)[:200])


def owner_line(ns, st, ops=(), d=None, session=None):
    """The one line of the dialog. Every field the session wrote is quoted, the source (or pointer) before the text, and the
    store refuses `"` in them, so no field can end its quotes and imitate another (round 4: a label blocklist could not keep
    up with look-alike letters and colons). An item's stored text is shown escaped (`escaped`): a lesson's or a fact's text,
    which the session wrote, may hold a `"` or a backslash. An extension's verb gets brain's own line for the write it is,
    with the extension's detail inside (brain_ext.dialog). A batch shows this line for each of its items."""
    if ns.verb == "add":
        letter = KINDS[ns.kind]
        check_cap(st, letter)                       # at a left cap: refused here, so the owner never approves a refused write
        item = {"id": next_id(st, letter), "text": ns.text, "source": {"where": ns.where}, "expires": ns.expires,
                "review": ns.review, "scope": ns.scope, "done": ns.done, "not_doing": ns.not_doing,
                "jira": getattr(ns, "jira", None), "lowers": getattr(ns, "lower", None), "excludes": getattr(ns, "exclude", None)}
        return owner_add_line(item)
    if ns.verb not in ("unpin", "supersede", "promote"):
        import brain_ext
        return brain_ext.dialog(ns, d, st, list(ops), session)
    it = get_live(st, ns.id, OWNER_LETTERS)
    noun = {"G": "goal", "D": "decision", "W": "window"}[ns.id[0]]
    text = escaped(it["text"])
    if ns.verb == "unpin":
        return 'Unpin owner %s %s: "%s"' % (noun, ns.id, text)
    if ns.verb == "supersede" and ns.id[0] == "G":     # each field it changes, before the text; the others carry over
        days = ", ".join("%s %s" % (k, getattr(ns, k)) for k in ("review", "scope") if getattr(ns, k, None) is not None)
        fields = "".join(', %s "%s"' % (label, getattr(ns, k)) for k, label in (("done", "done when"),
                                                                                ("not_doing", "not doing"))
                         if getattr(ns, k, None) is not None)
        if ns.text is None:                         # the text and the owner's words are carried
            return 'Change owner goal %s%s%s, its words unchanged: "%s"' % (ns.id, " (%s)" % days if days else "", fields, text)
        return 'Replace owner goal %s%s%s%s with: "%s"' % (ns.id, " (%s)" % days if days else "", fields,
                                                          "," if fields else "", ns.text)
    if ns.verb == "supersede" and ns.text is None:  # a decision's scope, its text and the owner's words carried
        return 'Set the scope of owner decision %s (%s) to %s, its words unchanged: "%s"' % (ns.id, DECISION_KIND, ns.scope, text)
    if ns.verb == "supersede":
        return 'Replace %s%s%s with: "%s"' % (ns.id, " (%s)" % DECISION_KIND if ns.id[0] == "D" else "",
                                              " (scope %s)" % ns.scope if getattr(ns, "scope", None) else "", ns.text)
    return 'Promote owner %s %s to "%s": "%s"%s' % (noun, ns.id, ns.pointer, text, soul_suffix(soul_line_for(ns)))

def owner_op(st, ops, verb, ns, confirm):
    """(op, texts for the filter, message) of one of brain's own owner items (add, unpin, promote, supersede) against `st`; an
    extension's verb is ext_owner's."""
    if verb == "add":
        letter = KINDS[ns.kind]
        warn = check_cap(st, letter)
        iid = next_id(st, letter)
        item = {"id": iid, "kind": ns.kind, "pinned": letter == "D", "text": ns.text,
                "source": {"type": "owner", "quote": ns.owner_quote, "where": ns.where},
                "expires": ns.expires, "links": ns.link, "anchors": ns.anchor, "supersedes": None}
        if letter == "G":
            item.update({k: getattr(ns, k) for k in GOAL_FIELDS})
            if getattr(ns, "jira", None) is not None:
                item["jira"] = ns.jira
        elif letter == "D" and getattr(ns, "scope", None):
            item["scope"] = ns.scope
        elif letter == "W" and getattr(ns, "lower", None):    # the session the runner lowers signing for, and only that one
            item.update({"lowers": list(ns.lower), "excludes": list(ns.exclude or []), "session": session_id()})
        texts = [ns.text, ns.owner_quote, ns.where, getattr(ns, "done", None), getattr(ns, "not_doing", None)]
        return {"op": "owner-add", "item": item, "confirm": confirm}, texts + ns.link + ns.anchor, "pinned %s%s%s" % (
            iid, "\n" + warn if warn else "", anchor_warning(letter, ns.anchor))
    old = get_live(st, ns.id, OWNER_LETTERS)
    if verb == "unpin":
        return {"op": "owner-unpin", "id": ns.id, "confirm": confirm}, [], "unpinned %s" % ns.id
    if verb == "promote":
        op = {"op": "owner-promote", "id": ns.id, "pointer": ns.pointer, "confirm": confirm}
        sl = soul_line_of(getattr(ns, "soul_line", None), "add")
        if sl:
            op["soul_line"] = sl
        return op, [ns.pointer] + ([sl["text"]] if sl else []), "promoted %s to %s" % (ns.id, ns.pointer)
    nid = next_id(st, ns.id[0])
    item = {"id": nid, "kind": old["kind"], "pinned": old.get("pinned", False), "text": old["text"] if ns.text is None
            else ns.text, "source": {"type": "owner", "quote": None, "where": "supersedes %s" % ns.id},
            "expires": old.get("expires"), "links": old.get("links", []), "anchors": old.get("anchors", []),
            "supersedes": ns.id}
    if ns.id[0] == "G" or ns.text is None:          # a goal's words go over byte for byte, and so does an unchanged text's
        item["source"] = dict(old["source"])
    if ns.id[0] == "G":                             # each field of a goal not given is carried
        item.update({k: getattr(ns, k, None) or old.get(k) for k in GOAL_FIELDS})
        if old.get("jira"):                         # a goal's Jira key goes over
            item["jira"] = old["jira"]
    elif ns.id[0] == "D" and (getattr(ns, "scope", None) or old.get("scope")):
        item["scope"] = getattr(ns, "scope", None) or old["scope"]
    if isinstance(old.get("import"), dict):         # where an imported item came from goes with it
        item["import"] = old["import"]
    if old.get("ext"):                              # every extension's entry goes over
        item["ext"] = dict(old["ext"])
    texts = [ns.text, getattr(ns, "done", None), getattr(ns, "not_doing", None)]
    return ({"op": "owner-supersede", "id": ns.id, "item": item, "reason": "superseded by the owner", "confirm": confirm},
            texts, "superseded %s with %s%s" % (ns.id, nid, anchor_warning(ns.id[0], item["anchors"])))


def ext_owner(ns, d, st, ops, confirm, after):
    """An extension's owner verb, once the record matched: brain's checks, then the extension's (its refusal, or its data),
    then brain's own write. `pin` pins a decision as `brain owner add --kind decision` does; `archive` moves a live item of the
    verb's letters out to the pointer, as `brain owner promote` does, a lesson or a fact making room for its queue; `op` writes
    the extension's own op (`ext`, its `what` the verb) with the data it answered, the one the dialog showed."""
    import brain_ext
    import brain_ledger as L
    _, spec = brain_ext.owner_verb(ns.verb)
    if spec["effect"] == "op":
        e, spec, data = brain_ext.owner_write(ns, d, st, ops)
        op = {"op": "ext", "ext": e["name"], "what": ns.verb, "data": data, "confirm": confirm}
        return (op, [getattr(ns, "ext_arg_" + a) for a in spec["args"]] + brain_ext.strings(data),
                "wrote %s's op %s" % (e["name"], ns.verb), after)
    if spec["effect"] == "pin":
        warn = check_cap(st, "D")
        iid = next_id(st, "D")
    else:
        get_live(st, ns.id, spec["letters"])
    e, spec, data = brain_ext.owner_write(ns, d, st, ops)
    gone = data.get("demoted_from") if spec["effect"] == "pin" and isinstance(data, dict) else None
    if isinstance(gone, str) and gone in L.parent_codes():
        raise Refused(1, "[%s] is a code of the parent SOUL file %s, read-only here: only the brain of its directory demotes it"
                      % (gone, clean_line(conf().get("soul_file"))))
    ext = {e["name"]: data} if isinstance(data, dict) else {}
    texts = brain_ext.strings(data) if ext else []
    sl = soul_line_of(getattr(ns, "soul_line", None), "remove" if spec["effect"] == "pin" else "add")
    if sl:                                          # the code the step moves: the extension's, or the pointer's
        named = (data or {}).get("demoted_from" if sl["action"] == "remove" else "soul") or (
            pointer_code(ns.pointer) if sl["action"] == "add" else None)
        if named != sl["code"]:
            raise Refused(1, "--soul-line names [%s], but this step %s %s" % (
                sl["code"], "demotes" if sl["action"] == "remove" else "promotes to",
                "[%s]" % named if isinstance(named, str) else "no SOUL code"))
        texts.append(sl["text"])
    if spec["effect"] == "pin":
        item = {"id": iid, "kind": "decision", "pinned": True, "text": ns.text,
                "source": {"type": "owner", "quote": ns.owner_quote, "where": ns.where},
                "expires": None, "links": ns.link, "anchors": ns.anchor, "supersedes": None}
        if ext:
            item["ext"] = ext
        args = [getattr(ns, "ext_arg_" + a) for a in spec["args"]]
        return (dict({"op": "owner-add", "item": item, "confirm": confirm}, **({"soul_line": sl} if sl else {})),
                [ns.text, ns.owner_quote, ns.where] + args + ns.link + ns.anchor + texts,
                "pinned %s (%s %s)%s%s" % (iid, e["name"], ns.verb, "\n" + warn if warn else "", anchor_warning("D", ns.anchor)),
                after)
    op = {"op": "owner-promote", "id": ns.id, "pointer": ns.pointer, "confirm": confirm}
    if ext:
        op["ext"] = ext
    if sl:
        op["soul_line"] = sl
    letter = ns.id[0]
    up = moves_up(st, letter, len(live(st, letter)) - 1) if letter not in LEFT_LETTERS else []
    if up:                                          # a lesson or a fact leaves a right-brain section: room for its queue
        op["promote"] = up
    return op, [ns.pointer] + texts, "promoted %s to %s (%s %s)%s" % (ns.id, ns.pointer, e["name"], ns.verb, moved(up)), after


def owner_check(verb, ns):
    """The field checks of `brain owner <verb>`, before any state is read; guard-owner runs the same ones before it asks."""
    get = lambda k: getattr(ns, k, None)
    _, spec = ext_verb(verb)
    args = [("arg", get("ext_arg_" + a)) for a in spec["args"]] if spec else []
    for field, value in [("text", get("text")), ("where", get("where")), ("pointer", get("pointer")), ("done", get("done")),
                         ("not-doing", get("not_doing"))] + args:
        if value and '"' in value:
            raise Refused(1, "%s holds a double quote: the dialog quotes each field, so a quote inside one could end it and "
                             "imitate another (write it without one)" % field)
        c = quote_like(value) if value and field != "text" else None
        if c:
            raise Refused(1, "%s holds U+%04X, which can pass for the dialog's quote or reverse the line; the source, "
                             "pointer, done and not-doing fields come before the text, so they take plain characters"
                          % (field, ord(c)))
    given = [k for k in GOAL_FIELDS if get(k) is not None]
    if verb == "add":
        if ns.kind not in ("goal", "decision", "window"):
            raise Refused(64, "brain owner add --kind goal|decision|window")
        if ns.kind == "goal" and len(given) < len(GOAL_FIELDS):
            raise Refused(64, "a goal needs --done D, --not-doing N, --review YYYY-MM-DD and --scope global|project")
        if ns.kind != "goal" and [k for k in given if k != "scope" or ns.kind != "decision"]:
            raise Refused(64, FIELDS_FOR)
        check_jira(getattr(ns, "jira", None), ns.kind == "goal", "a goal")
        check_text("text", ns.text, cap=text_max(KINDS[ns.kind]))
        check_text("quote", ns.owner_quote, cap=quote_max())
        check_text("where", ns.where)
        check_list("link", ns.link)
        check_list("anchor", ns.anchor)
        if ns.kind == "window":
            ts = parse_iso(ns.expires or "")
            if ts is None:
                raise Refused(1, "a window needs --expires like 2026-10-17T22:00:00Z")
            if ts <= time.time():
                raise Refused(1, "--expires %s has already passed" % ns.expires)
        elif ns.expires is not None:
            raise Refused(64, "--expires is for a window")
        window_scope_check(ns)
    elif verb == "supersede":
        if [k for k in given if ns.id[:1] != "G" and (k != "scope" or ns.id[:1] != "D")]:
            raise Refused(64, FIELDS_FOR)
        if ns.text is None and not given:
            raise Refused(64, "brain owner supersede ID needs --text T, or a field to change (a goal's, or a decision's "
                              "--scope): without --text the text and the owner's words are carried unchanged")
        if ns.text is not None:
            check_text("text", ns.text, cap=text_max(ns.id[:1]))
    elif verb == "promote" or spec and spec["effect"] == "archive":
        check_text("pointer", ns.pointer)
        sl = soul_line_of(get("soul_line"), "add")
        if sl and verb == "promote" and pointer_code(ns.pointer) != sl["code"]:
            raise Refused(1, "--soul-line names [%s]: the pointer names that one code, like \"CLAUDE.md [%s]\"" % (sl["code"],
                                                                                                             sl["code"]))
    elif spec and spec["effect"] == "op":          # an extension's op: only its own values
        for field, value in args:
            check_text(field, value)
    elif spec:                                      # an extension's pin: a decision's fields, and its own values
        soul_line_of(get("soul_line"), "remove")
        for field, value in args:
            check_text(field, value)
        check_text("text", ns.text, cap=text_max("D"))
        check_text("quote", ns.owner_quote, cap=quote_max())
        check_text("where", ns.where)
        check_list("link", ns.link)
        check_list("anchor", ns.anchor)
    goal_check(ns)


# --- brain owner batch FILE ----------------------------------------------------------------------------------------------------
# Several owner items through one dialog (one goal, one dialog, one turn on a phone). The file is read once, as
# bytes; the dialog shows a line per item, each its single form's line against the state the earlier items leave; the record
# binds the SHA-256 of those bytes and that text, so an edit the dialog does not show (a quote, an anchor), a swapped file, items
# reordered or the brain changed since are refused (6). Every item passes its single form's checks; all are written, or none.

from brain_store_parts.domain.itemrules import (  # noqa: E402,F401
    BATCH_MIN, BATCH_MAX, BATCH_BYTES, BATCH_VERBS, batch_digest, provenance_lines)
from brain_store_parts.app.ownersteps import BATCH_DIALOG_MAX, owner_batch_ask, show, windows  # noqa: E402,F401


def batch_read(path):
    """(the file's bytes, [(verb, ns, argv)]) of a batch file: a regular file (not a symlink, a FIFO or a device), at most
    BATCH_BYTES, holding a JSON array of BATCH_MIN to BATCH_MAX owner argv lists of BATCH_VERBS, each passing the single form's
    grammar and field checks. Refused (1) otherwise, naming the item."""
    import errno
    if not os.path.isabs(path):
        working_dir()                               # a relative name in a deleted directory: say that, not "cannot be read"
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | O_BINARY)
    except OSError as e:
        if e.errno == errno.ELOOP:
            raise Refused(1, "the batch file %s is a symlink: write the file itself" % printable(path))
        raise Refused(1, "the batch file %s cannot be read (%s)" % (printable(path), why(e)))
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Refused(1, "the batch file %s is not a regular file" % printable(path))
        chunks, size = [], 0
        while size <= BATCH_BYTES:
            b = os.read(fd, BATCH_BYTES + 1 - size)
            if not b:
                break
            chunks.append(b)
            size += len(b)
    finally:
        os.close(fd)
    data = b"".join(chunks)
    if len(data) > BATCH_BYTES:
        raise Refused(1, "the batch file is over %d bytes" % BATCH_BYTES)
    try:
        items = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise Refused(1, "the batch file is not JSON in UTF-8: write an array of owner argv lists")
    if not isinstance(items, list) or not all(isinstance(a, list) and a and all(isinstance(x, str) for x in a) for a in items):
        raise Refused(1, "the batch file must hold an array of owner argv lists, like [[\"unpin\", \"D3\"], …]")
    if not BATCH_MIN <= len(items) <= BATCH_MAX:
        raise Refused(1, "a batch holds %d to %d owner items, not %d (one item has its own dialog)"
                      % (BATCH_MIN, BATCH_MAX, len(items)))
    import brain
    import io
    out = []
    for k, argv in enumerate(items, 1):
        if argv[0] not in BATCH_VERBS:
            raise Refused(1, "item %d: a batch takes add, supersede and unpin, not %s" % (k, printable(argv[0])[:20]))
        err = io.StringIO()
        try:
            brain.owner_grammar(argv)
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(err):
                ns = brain.parser().parse_args(["owner"] + brain.owner_argv(argv))
            owner_check(ns.verb, ns)
        except SystemExit:
            msg = [l for l in err.getvalue().splitlines() if l.startswith("brain: ")]
            raise Refused(1, "item %d: %s" % (k, msg[-1][len("brain: "):] if msg else "brain owner: usage"))
        except Refused as e:
            raise Refused(e.rc if e.rc != 64 else 1, "item %d: %s" % (k, e.msg))
        out.append((ns.verb, ns, argv))
    return data, out


def batch_plan(st, ops, items, confirm):
    """(dialog text, [(op, texts, message)]): each item's single-form line and op against the state the earlier ones leave
    (a copy: `st` is not changed). Refused, naming the item, when one would be."""
    import copy
    st = copy.deepcopy(st)
    lines, built, seq, t = [], [], st["version"], now_iso()
    for k, (verb, ns, _) in enumerate(items, 1):
        try:
            line = owner_line(ns, st, ops)
            op, texts, msg = owner_op(st, ops, verb, ns, confirm)
        except Refused as e:
            raise Refused(e.rc, "item %d: %s" % (k, e.msg))
        lines.append("%d. %s" % (k, line))
        built.append((op, texts, msg))
        seq += 1
        apply(st, dict(op, t=t, by=by(), seq=seq))
    return "Owner batch of %d, one approval for all:\n%s" % (len(items), "\n".join(lines)), built


def owner_batch(args, ns):
    """`brain owner batch FILE`: every item of the file, with a fresh record of the one dialog that listed them, whose digest
    the file's bytes (read once, here) and this state must give again; all written under one lock, or none."""
    check_caller()
    check_config()
    data, items = batch_read(ns.file)
    d = S.state_dir()
    with locked(d):
        raw, ops = verify(d)
        st = fold(ops)
        check_writer(st)
        rec, path = take_record(d, args, st)
        test_pause()
        text, built = batch_plan(st, ops, items, {"asked": True, "mode": rec["mode"], "record": rec["id"]})
        if rec.get("plan") != batch_digest(data, text):
            raise Refused(6, "the batch file or this brain changed since the owner's dialog, or the dialog was not for this "
                             "batch: nothing was written; ask the owner again")
        S.sanitize(d, [x for _, texts, _ in built for x in texts])
        t = now_iso()
        claim = [claim_op(st, t)] if st["writer"] is None else []
        n = len(raw)
        try:                                        # every line, the claim's too, in one write, or none
            raw = append_many(d, raw, claim + [dict(op, t=t, by=by()) for op, _, _ in built])
        except OSError as e:
            if "may be left past head.json" in str(e):      # append_many could not cut the log back: say so, as an import does
                raise Refused(1, "the batch could not be written, and the log may be left past head.json (%s): run brain doctor"
                              % e.__class__.__name__)
            raise Refused(1, "the batch could not be written (%s): nothing was written; the dialog's record is still usable"
                          % why(e))
        for line in raw[n:]:
            apply(st, json.loads(line.decode("utf-8")))
        done = [msg for _, _, msg in built]
        warn = caches_after_append(d, st, raw)
        with contextlib.suppress(OSError):
            os.unlink(path)
    return "; ".join(done) + warn + "".join("\n" + stored_lines(op["item"]) for op, _, _ in built if "item" in op)


def goal_check(ns):
    """A goal's fields as given: done and not-doing ≤ 200 units, a review day of the calendar that is not in the past, a scope
    of `global` (valid in every project) or `project`."""
    for field, key in (("done", "done"), ("not-doing", "not_doing")):
        if getattr(ns, key, None) is not None:
            check_text(field, getattr(ns, key))
    review, scope = getattr(ns, "review", None), getattr(ns, "scope", None)
    if review is not None:
        if parse_day(review) is None:
            raise Refused(64, "--review must be a day like 2026-12-31")
        if days_to(review, None) < 0:
            raise Refused(1, "--review %s is in the past: a goal's review day is today or later" % review)
    if scope is not None and scope not in SCOPES:
        raise Refused(64, "--scope must be global or project")


# --- backup, as the hooks read it ------------------------------------------------------------------------------------------
# The owner names a private place for backups (`brain owner backup DIR`, brain_transfer); it is kept in the state directory, never
# in the log. SessionStart and PreCompact read here whether one is due and start `brain backup --if-due` in the background; doctor
# and the review card read how backups keep up. Writing a bundle is brain_transfer's, which no hook imports.

from brain_store_parts.domain.itemrules import _isint, backup_due  # noqa: E402,F401
from brain_store_parts.app.ownersteps import (  # noqa: E402,F401
    BACKUP_FILE, BACKUP_LAST, backup_conf, backup_last, backup_overdue)


def backup_kick(d, project):
    """From a hook: when a backup is due, start `brain backup --if-due` as a process of its own session in the project's
    directory, and never wait for it. Two small files are read when no backup is due; nothing at all when no place is named."""
    conf = backup_conf(d)
    if conf is None or not backup_due(conf, backup_last(d), read_head(d), time.time()):
        return False
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
    subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "brain.py"), "backup", "--if-due"],
                     cwd=project, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, close_fds=True)
    return True


def backup_lines(d, now):
    """`brain doctor`'s view of the backups: [(level, text)]."""
    conf = backup_conf(d)
    if conf is None:
        return [("info", "backup: no place named; the owner names one through the dialog (brain owner backup DIR)")]
    last, head = backup_last(d), read_head(d)
    ok, failed = last["ok"], last["failed"]
    out = [("ok", "backup: to %s every %d h; last %s" % (conf["dir"], conf["every"], "%s (seq %s, %s)" % (
        now_iso(ok["t"]), ok.get("seq"), ok.get("file")) if ok and isinstance(ok.get("t"), (int, float)) else "none yet"))]
    if failed and isinstance(failed.get("t"), (int, float)):
        out.append(("warn", "the last backup failed at %s: %s" % (now_iso(failed["t"]), failed.get("error"))))
    late = backup_overdue(conf, last, head, now)
    if late is not None:
        out.append(("warn", "backups are overdue: %d h since the last (every %d h) while the brain changed" % (late, conf["every"])))
    return out


def backup_card(d, now):
    """The review card's backup line: a failing or overdue backup; None while backups keep up or none is named."""
    conf = backup_conf(d)
    if conf is None:
        return None
    last = backup_last(d)
    failed = last["failed"]
    if failed and isinstance(failed.get("t"), (int, float)):
        return cut_units("backup failing since %s: %s (brain doctor)" % (now_iso(failed["t"])[5:16].replace("T", " "),
                                                                          clean_line(failed.get("error") or "")), CARD_LINE)
    late = backup_overdue(conf, last, read_head(d), now)
    return "backup overdue: %d h since the last (every %d h; brain doctor)" % (late, conf["every"]) if late is not None else None


# --- doctor -------------------------------------------------------------------------------------------------------------------

from brain_store_parts.domain.itemrules import _version_tuple  # noqa: E402,F401
from brain_store_parts.app.checkup import session_format, format_lines, _caps_of, _rendered_then  # noqa: E402,F401


NEW_TITLES = (dict(SECTIONS)["G"], dict(SECTIONS)["P"], dict(SECTIONS)["R"])   # sections a brain of log format 4 did not render


from brain_store_parts.app.checkup import (  # noqa: E402,F401
    _older_tags, _older_layout, _older_blocks, _older_focus, _older_rules_render, worst_case, config_lines, ext_doctor)


def doctor():
    """[(level, text)] with level ok | warn | problem | info."""
    out = config_lines()
    out += path_lines()
    d = S.state_dir()
    if not os.path.isdir(d):
        out.append(("info", "no brain state for this project yet"))
        out += ext_doctor(None, None, None)
    else:
        try:
            raw, ops = verify(d)
            head = head_of(raw)
            st = fold(ops)
            out.append(("ok", "hot.jsonl: %d lines, the chain and head.json agree" % len(raw)))
            out += cache_problems(d, head, st) or [("ok", "hot.json, archive.jsonl and owner.json match the head")]
            out.append(("ok" if st["writer"] in (None, session_id()) else "info",
                        "writer: %s" % ("none yet" if st["writer"] is None else
                                        "this session" if st["writer"] == session_id() else "another session")))
            try:
                md = open(os.path.join(d, "hot.md"), encoding="utf-8").read()
                key = render_key(md, st)
                v = _MD_VERSION.match(md)
                out.append(("ok", "hot.md matches a fresh render") if key == render_key(render_all(st), st) else
                           ("warn", "hot.md holds an older brain's render; `brain render` rewrites it, and so does the next "
                                    "write") if (md.startswith(OLDER_TITLE) and v and int(v.group(1)) == head["seq"]
                                                 or _older_layout(md, st, head["seq"], _caps_of(d))
                                                 or _older_tags(md, st, head["seq"])
                                                 or _older_rules_render(md, st, head["seq"])
                                                 or _older_blocks(md, st, head["seq"])
                                                 or _older_focus(md, st, head["seq"])) else
                           ("warn", "hot.md was rendered under other caps or lengths (%s changed); `brain render` rewrites "
                                    "it, and so does the next write" % CONFIG_FILE) if _rendered_then(md, st, _caps_of(d)) else
                           ("problem", "hot.md does not match a fresh render of the log: it was edited or is stale"))
            except (OSError, ValueError):
                out.append(("warn", "hot.md is missing or unreadable; `brain render` writes it"))
            waiting = ["%s %d" % c for c in queue_counts(st)]
            if waiting:
                out.append(("info", "overflow queue (not injected; `brain overflow` lists it): %s" % ", ".join(waiting)))
            out += [("info", "review card: %s" % l) for l in card_lines(st, time.time(), loss=last_loss(d), ops=ops, d=d)]
            out += ext_doctor(d, st, ops)
            done = done_items(st, time.time())
            out += [("info", "done (24 h), %d of %d: %s" % (i, len(done), done_line(it))) for i, it in enumerate(done, 1)]
            import brain_stale
            out += brain_stale.doctor_lines(st)
            out += format_lines(d)
            out += backup_lines(d, time.time())
            stale = 0
            for p in glob.glob(os.path.join(d, "asked", "*.json")):
                r = _json_file(p)
                if not isinstance(r, dict) or not isinstance(r.get("t"), (int, float)) or time.time() - r["t"] > RECORD_MAX_AGE:
                    stale += 1
            if stale:
                out.append(("info", "%d expired \"asked\" record(s); SessionEnd deletes them (B1.2)" % stale))
        except Refused as e:
            out.append(("problem", "the chain or head.json: %s" % e.msg))
        try:
            fd = os.open(os.path.join(d, "lock"), os.O_RDWR | os.O_CREAT | O_BINARY, 0o600)
            try:
                lock_nb(fd)
                out.append(("ok", "the lock is free"))
            except HELD:
                out.append(("warn", "the lock is held by another process right now"))
            finally:
                unlock(fd)
                os.close(fd)
        except OSError as e:
            out.append(("problem", "the lock file cannot be opened (%s)" % e.__class__.__name__))
        loose = []
        for root, dirs, files in os.walk(d):
            for n in dirs + files:
                try:
                    st_ = os.lstat(os.path.join(root, n))
                except OSError:
                    continue
                if stat.S_ISLNK(st_.st_mode):
                    loose.append(n + " (a symlink)")
                elif open_to_others(os.path.join(root, n), st_):
                    loose.append(n + ("/" if n in dirs else ""))
        for p, label in ((d, "the state directory"), (S.state_root(), "the brain root")):
            if open_to_others(p, os.stat(p)):
                loose.append(label)
        if S.WINDOWS:
            out.append(("problem", "another account can use it, or a symlink: %s" % printable(", ".join(sorted(loose)))) if loose
                       else ("ok", "files and folders: this account's alone"))
        else:
            out.append(("problem", "group or other can read, or a symlink: %s" % printable(", ".join(sorted(loose)))) if loose
                       else ("ok", "file modes 0600 / 0700"))
    f = sdlc_filter()
    if not f:
        out.append(("problem", "vibemaestro-sdlc's sensitive-value filter was not found: every write is refused"))
    else:
        tok = "gh" + "p_" + "a1B2c3D4e5" * 3 + "a1B2c3"
        rc = [subprocess.run([sys.executable, f, "--text", "--cwd", d if os.path.isdir(d) else os.getcwd()], input=t,
                             capture_output=True, encoding="utf-8", env=utf8_env(), timeout=30).returncode for t in ("plain words", tok)]
        out.append(("ok", "the sensitive-value filter runs (clean 0, token 1)") if rc == [0, 1] else
                   ("problem", "the sensitive-value filter answers %s on clean text and a token, not 0 and 1" % rc))
    for a in answerers():
        out.append(("problem", "%s: owner items are refused while it is configured" % a))
    vt, tried = claude_version()
    if vt is None:
        out.append(("info", "Claude Code version unknown (tried: %s)" % ", ".join(tried)))
    elif vt < (2, 1, 211):
        out.append(("problem", "Claude Code %d.%d.%d is older than 2.1.211: auto mode may approve without the dialog, "
                               "so owner items need 2.1.211 or later" % vt))
    else:
        out.append(("ok", "Claude Code %d.%d.%d" % vt))
    for v in ("BRAIN_TEST", "BRAIN_TEST_PAUSE_MS"):
        if os.environ.get(v):
            out.append(("warn", "%s is set: it is for tests only" % v))
    return out


# The definitions that left this file live in brain_store_parts/ (domain/: values and decisions, no input or output; app/:
# the rest), imported above under the names they had here. The load hands each module of app/ this copy's handle and the
# names kept here that its definitions read.
from brain_store_parts.app import (  # noqa: E402
    process as _process, textguard as _textguard, places as _places, config as _config, render as _render, logfold as _logfold,
    answering as _answering, installed as _installed, opsteps as _opsteps, ownersteps as _ownersteps, checkup as _checkup)
_process.S = S
_process.Unread = Unread
_process._sized = _sized
_process._win = _win
_process._winerr = _winerr
_process.my_sids = my_sids
_textguard.EMOJI_BASES = EMOJI_BASES
_textguard.FLAG_TAGS = FLAG_TAGS
_textguard.INVISIBLE = INVISIBLE
_textguard.Refused = Refused
_textguard.S = S
_textguard.ignorable = ignorable
_textguard.sdlc_file = sdlc_file
_places.Gone = Gone
_places.Refused = Refused
_places.S = S
_places.account_home = account_home
_places.read_session = read_session
_config.Refused = Refused
_config.S = S
_config.read_config = read_config
_render.S = S
_render.TITLE_SET = TITLE_SET
_render.backup_card = backup_card
_render.focus_counts = focus_counts
_logfold.O_BINARY = O_BINARY
_logfold.Refused = Refused
_logfold.S = S
_logfold.TITLE_SET = TITLE_SET
_logfold.verify = verify
_answering.S = S
_answering.locked = locked
_installed.BRAIN_ROOT = BRAIN_ROOT
_installed.MANAGED_SETTINGS = MANAGED_SETTINGS
_installed.S = S
_installed.json_capped = json_capped
_opsteps.KIND_OF = KIND_OF
_opsteps.O_BINARY = O_BINARY
_opsteps.Refused = Refused
_opsteps.S = S
_opsteps.caches_after_append = caches_after_append
_opsteps.ext_options = ext_options
_opsteps.locked = locked
_opsteps.quote_like = quote_like
_opsteps.verify = verify
_opsteps.why = why
_ownersteps.Refused = Refused
_ownersteps.S = S
_ownersteps.SOUL_LINE_RE = SOUL_LINE_RE
_ownersteps.WINDOW_NEVER_SHOWN = WINDOW_NEVER_SHOWN
_ownersteps.WINDOW_NEVER_WHY = WINDOW_NEVER_WHY
_ownersteps.batch_plan = batch_plan
_ownersteps.batch_read = batch_read
_ownersteps.ext_owner = ext_owner
_ownersteps.locked = locked
_ownersteps.owner_batch = owner_batch
_ownersteps.owner_check = owner_check
_ownersteps.owner_op = owner_op
_ownersteps.quote_like = quote_like
_ownersteps.run_soul_line = run_soul_line
_ownersteps.verify = verify
_checkup.CAPS = CAPS
_checkup.NEW_TITLES = NEW_TITLES
