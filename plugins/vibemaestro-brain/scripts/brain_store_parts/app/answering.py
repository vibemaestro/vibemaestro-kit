"""Who answers the permission dialog: the "asked" records, the settings and plugins that could answer, Claude Code's version."""
import glob
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time

from brain_store_parts.domain.wintext import split_cmdline
from brain_store_parts.domain.records import dumps
from brain_store_parts.domain.claude import _flag_values, _has_permission_request
from brain_store_parts.app.places import session_id

# Set by brain_store.py when it loads: its handle and the names kept there that these read.
S = None
locked = None

RECORD_MAX_AGE = 600                                # seconds an "asked" record stays usable
DIALOG_MODES = ("default", "acceptEdits", "auto")
VERSION_FLOOR = (2, 1, 211)                 # before it, auto mode could approve a hook's `ask` without the dialog
CLAUDE_PROGRAMS = ("claude", "claude.exe", "cli.js")  # an argv word naming Claude Code; also any path under claude/versions/
OFFICIAL_HOSTS = ("claude-vscode", "claude-desktop", "claude-desktop-3p")   # CLAUDE_CODE_ENTRYPOINT: VS Code, the desktop app
AUTO_WHERE = ("In a terminal, the VS Code extension or the Claude desktop app, switch the permission mode to default and ask "
              "again, or update Claude Code. Anywhere else (an SDK app, a custom prompt tool) %s refused in every mode: open "
              "Claude Code in one of those three")


def void_records(d, session):
    for p in glob.glob(os.path.join(d, "asked", "*.json")):
        try:
            if json.load(open(p, encoding="utf-8")).get("session") == session:
                os.unlink(p)
        except (OSError, ValueError, AttributeError):
            pass


def record_asked(d, session, mode, args, t=None, plan=None, claude=None, after=None):
    """Void the session's earlier unused records, then write one for this dialog. Returns the record id. `plan`: the SHA-256 of
    a batch's dialog text (an owner import), which the CLI computes again before it writes. `claude`: [pid, start] of the Claude
    Code process that asked, `after`: the asking hook's own start (proc_start), which asked_from reads."""
    with locked(d):
        void_records(d, session)
        rid = secrets.token_hex(16)
        rec = {"id": rid, "session": session, "mode": mode, "args": list(args), "t": time.time() if t is None else t}
        if plan is not None:
            rec["plan"] = plan
        if claude is not None:
            rec["claude"], rec["after"] = list(claude), after
        S._write_file(os.path.join(d, "asked", rid + ".json"), dumps(rec) + "\n")
    return rid


def find_record(d, args, st, now=None):
    now = time.time() if now is None else now
    for p in sorted(glob.glob(os.path.join(d, "asked", "*.json"))):
        try:
            r = json.load(open(p, encoding="utf-8"))
            age = now - float(r["t"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if (r.get("session") == session_id() and r.get("args") == list(args) and r.get("mode") in DIALOG_MODES
                and 0 <= age <= RECORD_MAX_AGE and r.get("id") not in st["spent"]
                and os.path.basename(p) == "%s.json" % r.get("id")):
            return r, p
    return None, None


def proc_start(pid):
    """When the process `pid` started, in seconds since the epoch, or None when it cannot be read: Windows its creation time
    (GetProcessTimes); Linux boot time (/proc/stat btime, whole seconds) plus its start ticks; else now minus `ps` etime (whole
    seconds). Two starts read here on one system compare to the tick, except `ps`'s (1 second)."""
    if S.WINDOWS:
        try:
            return S._win_info(pid)[0] / 1e7 - 11644473600     # FILETIME: 100 ns since 1601
        except OSError:
            return None
    try:
        with open("/proc/%d/stat" % pid) as f:
            ticks = int(f.read().rsplit(")", 1)[1].split()[19])
        with open("/proc/stat") as f:
            boot = next(int(l.split()[1]) for l in f if l.startswith("btime "))
        return boot + ticks / float(os.sysconf("SC_CLK_TCK"))
    except (OSError, ValueError, IndexError, StopIteration):
        pass
    try:
        et = subprocess.run(["ps", "-o", "etime=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout.strip()
        days, _, hms = et.rpartition("-")
        secs = 0
        for part in hms.split(":"):
            secs = secs * 60 + int(part)
        return time.time() - secs - int(days or 0) * 86400
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def lineage():
    """[(pid, argv, start or None)] of this process and the processes above it, nearest first (start: proc_start). Windows reads
    each command line by one rule (split_cmdline); Unread when a process there cannot be read."""
    if S.WINDOWS:
        chain = [(os.getpid(), None)] + S.win_ancestors(pids=True)
        return [(pid, split_cmdline(c) if c else [], proc_start(pid)) for pid, c in chain]
    return [(os.getpid(), list(sys.argv), proc_start(os.getpid()))] + [(pid, argv, proc_start(pid))
                                                                       for pid, argv, _c, _g, _h in S._ancestors(pids=True)]


def claude_index(lin, hint=""):
    """The index in `lin` (S.lineage()) of the Claude Code process above this one: the process whose pid is `hint` (CLAUDE_PID,
    which Claude Code sets for its hooks), else the nearest one whose argv is Claude Code's; None when there is none."""
    for i, (pid, _a, _s) in enumerate(lin[1:], 1):
        if str(pid) == str(hint):
            return i
    for i, (_p, argv, _s) in enumerate(lin[1:], 1):
        if _is_claude(argv):
            return i
    return None


def headless(argv):
    head = argv[:argv.index("--")] if "--" in argv else argv
    return "-p" in head or "--print" in head


def print_run(lin, ci):
    """True when an ancestor that is Claude Code, or the one at `ci` whatever its argv, runs with -p/--print: no one answers."""
    return any(_is_claude(a) and headless(a) for _p, a, _s in lin[1:]) or (ci is not None and headless(lin[ci][1]))


def asked_from(rec, lin):
    """True when this process (lin: S.lineage()) runs under the Claude Code process the record `rec` names (same pid, a start
    under 1 second apart) through a child of it that started no earlier than the hook that wrote the record, as the baton's
    asked_from. shortcut: macOS reads whole seconds (`ps` etime, either way by up to 1 s), so there a process started up to about
    2 s before the hook can pass, and a dialog answered within about 1 s of the hook can be refused (ask again); upgrade with a
    sub-second reader (proc_pidinfo) tested on a Mac, for the baton too."""
    claude, after = rec.get("claude"), rec.get("after")
    nums = lambda *v: all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)   # noqa: E731
    if not (isinstance(claude, list) and len(claude) == 2 and nums(claude[0], claude[1], after)):
        return False
    at = [i for i, (pid, _a, st) in enumerate(lin) if i > 0 and pid == claude[0] and st is not None and abs(st - claude[1]) < 1]
    child = lin[at[0] - 1][2] if at else None
    return child is not None and child >= after


OUTSIDE = ("this process was not started by the Claude Code process that asked, after it asked: only the command the owner's "
           "dialog runs may use the record")


def take_record(d, args, st):
    """(record, path) of the owner's dialog for this owner write, else Refused (rc 6). A process outside the dialog's lineage
    (asked_from, while S.LINEAGE) is refused and leaves the record for the dialog's own call; past that, a refusal for a -p run
    or an answerer uses the record up: one dialog, one attempt."""
    rec, path = find_record(d, args, st)
    if rec is None:
        raise S.Refused(6, S.NO_DIALOG + " (no fresh, matching, unused record of an approved dialog in this session)")
    try:
        lin = lineage()
    except S.Unread as e:
        raise S.Refused(6, "a parent process cannot be read (%s), so the dialog's process cannot be told" % e)
    if S.LINEAGE and not asked_from(rec, lin):
        raise S.Refused(6, OUTSIDE)
    why = "a -p run: no one answers its dialog" if print_run(lin, claude_index(lin, os.environ.get("CLAUDE_PID", ""))) else None
    ans = None if why else S.answerers()
    if ans:
        why = "owner items are refused while something can answer the permission prompt in place of a human: " + "; ".join(ans)
    if why:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise S.Refused(6, why + "; the dialog's record is used up")
    return rec, path


def _json_file(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _drive_abs(v):
    """`v` names a place whatever the working directory: absolute with a drive or a share (Windows' `\\x` is on the current
    drive)."""
    return os.path.isabs(v) and bool(os.path.splitdrive(v)[0])


def _plugin_answers(root):
    """A plugin directory whose hooks/hooks.json, or a hooks object or hooks file(s) its manifest names, has the hook."""
    if _has_permission_request(_json_file(os.path.join(root, "hooks", "hooks.json"))):
        return True
    man = _json_file(os.path.join(root, ".claude-plugin", "plugin.json"))
    hooks = man.get("hooks") if isinstance(man, dict) else None
    if isinstance(hooks, dict):
        return _has_permission_request(man)
    for h in [hooks] if isinstance(hooks, str) else hooks if isinstance(hooks, list) else []:
        if isinstance(h, str) and _has_permission_request(_json_file(os.path.join(root, h))):
            return True
        if isinstance(h, dict) and _has_permission_request({"hooks": h}):
            return True
    return False


def _worktrees():
    """The paths `git worktree list` names; a path need not be UTF-8 and may hold a newline (-z, where git has it)."""
    for z in (["-z"], []):
        try:
            r = subprocess.run(["git", "worktree", "list", "--porcelain"] + z, capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            return []
        if r.returncode == 0:
            out = os.fsdecode(r.stdout)
            return [l[len("worktree "):] for l in out.split("\0" if z else "\n") if l.startswith("worktree ")]
    return []


def _is_claude(argv):
    """An argv of Claude Code: its program (or node's script) named in CLAUDE_PROGRAMS or a path under claude/versions/."""
    head = argv[:argv.index("--")] if "--" in argv else argv
    return any(os.path.basename(a) in CLAUDE_PROGRAMS or "/claude/versions/" in a for a in head[:2])


def official_host(argv):
    """argv is the Claude Code of the VS Code extension or the Claude desktop app, whose dialog a person clicks: their entry point
    (CLAUDE_CODE_ENTRYPOINT, which Claude Code hands on to hooks and the Bash tool), the SDK's `--permission-prompt-tool=stdio`
    once, no -p. A process of the same user that sets that entry point and answers through the SDK passes too: the records
    guard against slips, not against a process of the same user."""
    head = argv[:argv.index("--")] if "--" in argv else argv
    return (os.environ.get("CLAUDE_CODE_ENTRYPOINT") in OFFICIAL_HOSTS and _is_claude(argv)
            and "-p" not in head and "--print" not in head and _flag_values(argv, "--permission-prompt-tool") == ["stdio"])


def claude_programs(pid):
    """The commands that run the Claude Code process `pid` again, to ask its version: its program (Linux: /proc/<pid>/exe, which
    still runs once an update replaced the file; Windows: the image Windows runs; else `ps -o comm=`, the whole path even
    with spaces), then the program with its script (an npm install: node cli.js). [] when they cannot be read or the process is
    not Claude Code."""
    try:
        if S.WINDOWS:
            argv, exe = split_cmdline(S._win_info(pid)[1]), S._win_image(pid)
        else:
            with open("/proc/%d/cmdline" % pid, "rb") as f:
                argv = [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
            exe = "/proc/%d/exe" % pid
    except OSError:
        if S.WINDOWS:
            return []
        try:
            exe = subprocess.run(["ps", "-o", "comm=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout.strip()
            argv = subprocess.run(["ps", "-o", "args=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout.split()
        except (OSError, subprocess.SubprocessError):
            return []
    if not os.path.isabs(exe) or not _is_claude(argv):       # never another program: CLAUDE_PID may be inherited or stale
        return []
    script = argv[1] if len(argv) > 1 and not argv[1].startswith("-") and os.path.isfile(argv[1]) else None
    return [[exe]] + ([[exe, script]] if script else [])


def claude_version():
    """(the running Claude Code's version, or None; [what was tried]), from the first `X.Y.Z (Claude Code)` line of `--version`
    run as: the program of the process CLAUDE_PID names (Claude Code sets it for hooks; CLAUDE_CODE_EXECPATH it sets only in the
    Bash tool's shell), then $CLAUDE_CODE_EXECPATH, then `claude` on PATH (a desktop app started from the GUI has none)."""
    pid, exe = os.environ.get("CLAUDE_PID", ""), os.environ.get("CLAUDE_CODE_EXECPATH", "")
    known = re.fullmatch(r"[0-9]{1,9}", pid)          # a plain number a pid can be, never one that overflows a call
    tries = [("the running Claude Code (process %s)" % pid, c) for c in (claude_programs(int(pid)) if known else [])]
    tries += [("CLAUDE_CODE_EXECPATH", [exe])] if os.path.isabs(exe) else []
    tried = []
    on_path = shutil.which("claude")                    # Windows: claude.cmd of an npm install too (PATHEXT)
    on_path = on_path if on_path and os.path.isabs(on_path) else None   # never the working directory's (Windows looks there)
    tries += [("`claude` on PATH", [on_path])] if on_path else []
    for what, cmd in tries:
        try:
            out = subprocess.run(cmd + ["--version"], capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        m = re.search(r"(\d+)\.(\d+)\.(\d+)[^\n]*Claude Code", out or "")
        if m:
            return tuple(int(x) for x in m.groups()), tried
        tried += [] if what in tried else [what]
    return None, tried + ([] if on_path else ["`claude` on PATH"])


def auto_refusal():
    """Why owner items are refused in permission mode auto, or None: auto shows the dialog only from VERSION_FLOOR."""
    v, tried = claude_version()
    floor = ".".join(map(str, VERSION_FLOOR))
    if v is None:
        return ("permission mode auto shows the owner's permission dialog only from Claude Code %s, and its version cannot be "
                "read here (tried: %s). %s" % (floor, ", ".join(tried), AUTO_WHERE % "owner items are"))
    if v < VERSION_FLOOR:
        return ("permission mode auto: Claude Code %s is older than %s, whose auto mode can answer the permission dialog "
                "without the owner. %s" % (".".join(map(str, v)), floor, AUTO_WHERE % "owner items are"))
    return None
