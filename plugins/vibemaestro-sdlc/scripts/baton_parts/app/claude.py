"""Who asks: the Claude Code session around the owner's dialog."""
import json
import os
import re
import shutil
import subprocess
import sys
import time

from baton_parts.domain.constants import MODES
from baton_parts.app.printing import sha256
from baton_parts.app.phases import ensure_state, load_json, state_dir
from baton_parts.app import winproc
from baton_parts.domain.wintext import split_cmdline

# Set by baton.py when it loads (by the copy loaded last): its handle, the names kept there that this module reads bare and the
# names of modules that load after this one.
B = None
ROLE_ENV = None
SANDBOX_ENV = None
answerers = None
entry_command = None

ASKED_MAX_AGE = 1800                                  # 30 min: the slowest measured click from a phone was 18m28s
VERSION_FLOOR = (2, 1, 211)                            # before it, auto mode could approve a hook's `ask` without the dialog
DIALOG_MODES = ("default", "acceptEdits", "auto")
OFFICIAL_HOSTS = ("claude-vscode", "claude-desktop", "claude-desktop-3p")   # CLAUDE_CODE_ENTRYPOINT: VS Code, the desktop app
AUTO_WHERE = ("In a terminal, the VS Code extension or the Claude desktop app, switch the permission mode to default and ask "
              "again, or update Claude Code. Anywhere else (an SDK app, a custom prompt tool) %s refused in every mode: open "
              "Claude Code in one of those three")
CLAUDE_PROGRAMS = ("claude", "claude.exe", "cli.js")    # an argv word naming Claude Code; also any path under claude/versions/
POSIX_MANAGED = ("/etc/claude-code/managed-settings.json", "/Library/Application Support/ClaudeCode/managed-settings.json")
WINDOWS_MANAGED = (r"C:\Program Files\ClaudeCode\managed-settings.json", r"C:\ProgramData\ClaudeCode\managed-settings.json")
PY_FLAGS = ("-I", "-B", "-E", "-s", "-S", "-u", "-O", "-OO", "-q", "-b", "-bb")  # python3 options a literal owner call may carry
OWNER_PREFIXES = ("env", "xargs", "command", "exec", "nohup", "time", "sudo", "builtin", "nice", "timeout", "stdbuf", "setsid")
NO_OWNER_DIALOG = ("sign --by owner is the owner's click in Claude Code's dialog: the session runs the printed command right "
                   "after the decision card, and the plugin's hook opens the dialog")
SHAPE = ("the guard asks only for the printed command, exactly: <program> sign --by owner --seal <seal> <absolute script path, "
         "or kit:/kind:/project:/user:<name>> [plain arguments], or <program> sign --by owner --queued <id>, or <program> sign --by "
         "owner --void <id or binding>, or <program> sign --by owner --approve <absolute spec path>; printable ASCII, no "
         "quote or shell character; the program is this plugin's baton.py (`python3 [-I -B …] <it>`) or the installed launcher, by "
         "absolute path")
SAFE_WORD = re.compile(r"[A-Za-z0-9_./:@%+,=-]+\Z")   # no quote, glob, brace, tilde, `$`, `#`, `\`, `;&|()<>` or space
SEAL_WORD = re.compile(r"[0-9a-f]{16}\.[0-9a-f]{16}\Z")
BINDING_WORD = re.compile(r"[0-9a-f]{64}\Z")             # a signature's binding: signatures/<binding>.json
REASON_WORD = re.compile(r"[a-z0-9][a-z0-9-]{0,31}\Z")   # why a queued item is withdrawn: one word, never free text
LITERAL = ("write the `sign --by owner …` command alone in the Bash call, with literal arguments: no variable, substitution, "
           "backslash, glob, redirect or wrapper, and nothing before or after it, so the dialog shows exactly what runs")
# The one Bash description the guard takes for a sign of kit:owner-merge: the dialog shows it, so it is no place for the session's words
MERGE_DESCRIPTION = "Owner merge: sign the sealed plan lines shown in this dialog"
# A mode change (`mode manual|auto`, `mode trust|untrust <remote>`) takes the same dialog and record as `sign --by owner`: the ask
# rules only show the dialog, the record is the guard, so a wrapped or hidden call fails closed (mode unchanged).
MODE_WRITES = MODES + ("trust", "untrust")
NO_MODE_DIALOG = ("a mode change is the owner's click in Claude Code's dialog: on the owner's answer the session runs `<launcher> "
                  "mode <answer>` alone in its Bash call, and the plugin's hook opens the dialog")
SHAPE_MODE = ("the guard asks only for the printed command, exactly: <program> mode manual|auto, or <program> mode trust|untrust "
              "<remote>; printable ASCII, no quote or shell character; the program is this plugin's baton.py (`python3 [-I -B …] "
              "<it>`) or the installed launcher, by absolute path or as ~/… where the kit's text spells it so")

IN_TERMINAL = "inside a `claude` session in a terminal"   # never "in a terminal": a plain shell has no session, so no dialog


def typed(path):
    """A path as a session types it: on Windows with `/`, which bash keeps and the owner's guard reads (a `\\` is never a
    SAFE_WORD)."""
    return path.replace("\\", "/") if B.WINDOWS else path


def rule_path(path):
    """A path as Claude Code reads it in a Read or Edit rule: on Windows in POSIX form, C:\\x\\y as /c/x/y."""
    if not B.WINDOWS:
        return path
    m = re.match(r"([A-Za-z]):[\\/]", path)
    return ("/" + m.group(1).lower() + "/" + path[3:] if m else path).replace("\\", "/")


def owner_where(mode=False, queue=True):
    """Where the owner's dialog opens when this session cannot: the end of a refusal for that reason. queue: this session can
    queue the run (it has a session id)."""
    if mode:
        return "the owner makes this mode change %s, where the same `%s mode …` runs alone in its Bash call" % (
            IN_TERMINAL, entry_command())
    if not queue:
        return "the owner signs %s" % IN_TERMINAL
    return ("the owner signs %s: a run this session queued (`go --queue`) is signed there with /vibemaestro-sdlc:owner-sign, "
            "then this session runs it (`run --queued <id>`)" % IN_TERMINAL)


def no_dialog_here():
    """Why the guard would refuse a `sign --by owner` or mode call from this session before any dialog, or None: no Claude
    Code session, a -p run, or something that can answer the dialog in place of a human (the guard's own checks)."""
    if not session_id():
        return "no Claude Code session (CLAUDE_CODE_SESSION_ID)"
    anc = B.ancestors()
    if print_run(anc):
        return "a -p run: no one answers its dialog"
    ans = answerers(anc)
    return "something can answer the dialog in place of a human: " + "; ".join(ans) if ans else None


def asked_dir():
    return os.path.join(state_dir(), "asked")


def session_id():
    return os.environ.get("CLAUDE_CODE_SESSION_ID", "")


def in_sandbox():
    """A worker session (vsdlc.in_sandbox): the switch, or the deprecated pair; the switch only adds."""
    return os.environ.get(ROLE_ENV[0]) == ROLE_ENV[1] or all(os.environ.get(v, "").strip() for v in SANDBOX_ENV)


def void_asked(session, now=None):
    """Delete the session's records and every expired one."""
    now = time.time() if now is None else now
    try:
        names = os.listdir(asked_dir())
    except OSError:
        return
    for n in names:
        p = os.path.join(asked_dir(), n)
        r = load_json(p)
        try:
            gone = not isinstance(r, dict) or r.get("session") == session or not 0 <= now - float(r.get("t")) <= ASKED_MAX_AGE
        except (TypeError, ValueError):
            gone = True
        if gone:
            try:
                os.unlink(p)
            except OSError:
                pass


def record_asked(session, mode, argv, cwd, claude, after, kept=None, queued=None, grant=None, void=None):
    """claude: [pid, start] of the Claude Code process that asked (None when unknown); after: the hook process's start.
    kept: (real path, sha256) of the pinned file a project: or user: name resolved to when the dialog opened.
    queued: [id, body_sha256] of the queued item the dialog showed. grant: the digest of the approval body the dialog showed.
    void: the sha256 of the signature record's bytes the dialog showed."""
    d = ensure_state()
    os.makedirs(os.path.join(d, "asked"), mode=0o700, exist_ok=True)
    rid = sha256(os.urandom(32))[:32]
    rec = {"id": rid, "session": session, "mode": mode, "argv": list(argv), "cwd": cwd, "claude": claude, "after": after,
           "t": time.time()}
    if kept:
        rec["script_path"], rec["script_sha256"] = kept
    if queued:
        rec["queued"] = list(queued)
    if grant:
        rec["grant"] = grant
    if void:
        rec["void"] = void
    B.write_private(os.path.join(d, "asked", rid + ".json"), json.dumps(rec, sort_keys=True) + "\n")
    return rid


def find_asked(session, argv, cwd, now=None):
    """(path, record) of a fresh record of this session for exactly this argv and directory, written in a dialog mode, or
    (None, None)."""
    now = time.time() if now is None else now
    try:
        names = sorted(os.listdir(asked_dir()))
    except OSError:
        return None, None
    for n in names:
        p = os.path.join(asked_dir(), n)
        r = load_json(p)
        try:
            age = now - float(r["t"])
        except (TypeError, ValueError, KeyError):
            continue
        if (session and r.get("session") == session and r.get("argv") == list(argv) and r.get("cwd") == cwd
                and r.get("mode") in DIALOG_MODES and 0 <= age <= ASKED_MAX_AGE and n == "%s.json" % r.get("id")):
            return p, r
    return None, None


def claude_programs(pid):
    """The commands that run the Claude Code process `pid` again, to ask its version: its program (Linux: /proc/<pid>/exe, which
    still runs once an update replaced the file; else `ps -o comm=`, the whole path even with spaces), then the program with its
    script (an npm install: node cli.js). [] when they cannot be read or the process is not Claude Code."""
    try:
        if B.WINDOWS:                                   # the image Windows runs, and the command line split as its C runtime does
            argv, exe = split_cmdline(winproc._win_info(pid)[1]), winproc._win_image(pid)
        else:
            with open("/proc/%d/cmdline" % pid, "rb") as f:
                argv = [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
            exe = "/proc/%d/exe" % pid
    except OSError:
        if B.WINDOWS:
            return []
        try:
            exe = subprocess.run(["ps", "-o", "comm=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout.strip()
            argv = subprocess.run(["ps", "-o", "args=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout.split()
        except (OSError, subprocess.SubprocessError):
            return []
    if not os.path.isabs(exe) or not is_claude(argv):       # never another program: CLAUDE_PID may be inherited or stale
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


def auto_refusal(what):
    """Why `what` is refused in permission mode auto, or None: auto shows the dialog only from VERSION_FLOOR."""
    v, tried = claude_version()
    floor = ".".join(map(str, VERSION_FLOOR))
    if v is None:
        return ("permission mode auto shows the owner's permission dialog only from Claude Code %s, and its version cannot be "
                "read here (tried: %s). %s" % (floor, ", ".join(tried), AUTO_WHERE % (what + " is")))
    if v < VERSION_FLOOR:
        return ("permission mode auto: Claude Code %s is older than %s, whose auto mode can answer the permission dialog "
                "without the owner. %s" % (".".join(map(str, v)), floor, AUTO_WHERE % (what + " is")))
    return None


def proc_start(pid):
    """A process's start time in seconds (Windows: its creation time; Linux: boot time plus its start ticks; else now minus `ps`
    etime), or None."""
    if B.WINDOWS:
        try:
            return winproc._win_info(pid)[0] / 1e7 - 11644473600     # FILETIME: 100 ns since 1601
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


def win_lineage():
    """lineage on Windows: this process and the processes above it (win_ancestors), each command line split by the C runtime's
    rule; Unread when one cannot be read."""
    try:
        me = winproc._win_info(os.getpid())[1]
    except OSError as e:
        raise winproc.Unread("this process: %s" % (e.strerror or e))
    return [(pid, split_cmdline(c), proc_start(pid)) for pid, c in [(os.getpid(), me)] + winproc.win_ancestors(pids=True)]


def is_claude(argv):
    """An argv of Claude Code: its program (or node's script) named in CLAUDE_PROGRAMS or a path under claude/versions/."""
    head = argv[:argv.index("--")] if "--" in argv else argv
    return any(os.path.basename(a) in CLAUDE_PROGRAMS or "/claude/versions/" in a for a in head[:2])


def claude_index(lin, hint=""):
    """The index in `lin` of the Claude Code process above this one: the ancestor whose pid is `hint` (CLAUDE_PID, which Claude
    Code sets), else the nearest one whose argv is Claude Code's; None when there is none."""
    for i, (pid, _a, _s) in enumerate(lin[1:], 1):
        if str(pid) == str(hint):
            return i
    for i, (_p, argv, _s) in enumerate(lin[1:], 1):
        if is_claude(argv):
            return i
    return None


def headless(argv):
    head = argv[:argv.index("--")] if "--" in argv else argv
    return "-p" in head or "--print" in head


def flag_values(argv, flag):
    """Values of `flag` in an argv, in both `--flag value` and `--flag=value` forms."""
    vals = []
    for i, a in enumerate(argv):
        if a == flag and i + 1 < len(argv):
            vals.append(argv[i + 1])
        elif a.startswith(flag + "="):
            vals.append(a[len(flag) + 1:])
    return vals


def prompt_tool(argv):
    return any(a == "--permission-prompt-tool" or a.startswith("--permission-prompt-tool=") for a in argv)


def official_host(argv):
    """argv is the Claude Code of the VS Code extension or the Claude desktop app, whose dialog a person clicks: their entry point
    (CLAUDE_CODE_ENTRYPOINT, which Claude Code hands on to hooks and the Bash tool), the SDK's `--permission-prompt-tool=stdio`
    once, no -p. A process of the same user that sets that entry point and answers through the SDK passes too: the records
    guard against slips, not against a process of the same user."""
    return (os.environ.get("CLAUDE_CODE_ENTRYPOINT") in OFFICIAL_HOSTS and is_claude(argv) and not headless(argv)
            and flag_values(argv, "--permission-prompt-tool") == ["stdio"])


def pids_above():
    """[(pid, argv)] of the processes above this one, nearest first, each argv read as ancestors reads it."""
    out, pid = [], os.getppid()
    while pid > 1 and len(out) < 64:
        try:
            with open("/proc/%d/cmdline" % pid, "rb") as f:
                argv = [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
            with open("/proc/%d/stat" % pid) as f:
                ppid = int(f.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            try:
                r = subprocess.run(["ps", "-o", "ppid=,args=", "-p", str(pid)], capture_output=True, text=True, timeout=5)
                ppid_s, _, args = r.stdout.strip().partition(" ")
                ppid, argv = int(ppid_s), args.split()
            except (OSError, ValueError, subprocess.SubprocessError):
                break
        out.append((pid, argv))
        pid = ppid
    return out


def program_path(pid):
    """The whole path of the program the running process `pid` runs, as the kernel holds it (Linux /proc/<pid>/exe, macOS
    proc_pidpath), or ''. Never argv[0], which whoever starts a process chooses (macOS `ps -o comm=` prints argv[0])."""
    try:
        return os.readlink("/proc/%d/exe" % pid)
    except OSError:
        pass
    if sys.platform != "darwin":
        return ""
    try:
        import ctypes
        buf = ctypes.create_string_buffer(4096)          # PROC_PIDPATHINFO_MAXSIZE
        n = ctypes.CDLL(None).proc_pidpath(ctypes.c_int(pid), buf, ctypes.c_uint32(4096))   # libSystem, as every process has
        return os.fsdecode(buf.raw[:n]) if n > 0 else ""
    except (ImportError, OSError, AttributeError, ValueError):
        return ""


def app_bundle(path):
    """The macOS app bundle (`….app`) an absolute program path lies inside, or None."""
    k = path.find(".app/Contents/")
    return path[:k + 4] if os.path.isabs(path) and k > 0 else None


def app_launcher(anc):
    """The index in `anc` of the macOS desktop app's launcher, or None. The app starts its Claude Code through a program of its
    own bundle that keeps Claude Code's command line after its own words, so two processes carry the prompt tool; it is
    folded into its child (vibemaestro-brain applies the same rule, _app_launcher). Only on macOS, and only the
    outermost process carrying the prompt tool, whose direct child carries it too and is an official host, whose argv is
    at least one word of its own followed by exactly that child's argv, and whose program lies inside the `.app` bundle of
    its own parent's program. A launcher above a launcher is not folded: its child is not Claude Code."""
    if not B.LAUNCHER_FOLD:
        return None
    at = [i for i, a in enumerate(anc) if prompt_tool(a[0])]
    if len(at) < 2 or at[-2] != at[-1] - 1 or at[-1] + 1 >= len(anc):
        return None
    i = at[-1]
    argv, child = anc[i][0], anc[i - 1][0]
    if not (official_host(child) and len(argv) > len(child) and argv[-len(child):] == child):
        return None
    walk = pids_above()                                 # the same walk with each pid: the programs are read by pid
    if len(walk) <= i + 1 or [walk[j][1] for j in (i - 1, i, i + 1)] != [anc[j][0] for j in (i - 1, i, i + 1)]:
        return None
    mine = app_bundle(program_path(walk[i][0]))
    return i if mine and mine == app_bundle(program_path(walk[i + 1][0])) else None


def print_run(anc):
    """True when an ancestor is Claude Code run with -p/--print: no one answers its dialog."""
    for argv, _c, _g, _h in anc:
        if is_claude(argv) and headless(argv):
            return True
    return False


def has_permission_request(obj):
    hooks = obj.get("hooks") if isinstance(obj, dict) else None
    return isinstance(hooks, dict) and bool(hooks.get("PermissionRequest"))


def plugin_answers(root):
    """A plugin directory whose hooks/hooks.json, or a hooks object or hooks file(s) its manifest names, has the hook."""
    if has_permission_request(load_json(os.path.join(root, "hooks", "hooks.json"))):
        return True
    man = load_json(os.path.join(root, ".claude-plugin", "plugin.json"))
    hooks = man.get("hooks") if isinstance(man, dict) else None
    if isinstance(hooks, dict):
        return has_permission_request(man)
    for h in [hooks] if isinstance(hooks, str) else hooks if isinstance(hooks, list) else []:
        if isinstance(h, str) and has_permission_request(load_json(os.path.join(root, h))):
            return True
        if isinstance(h, dict) and has_permission_request({"hooks": h}):
            return True
    return False


def worktrees():
    try:
        r = subprocess.run(["git", "worktree", "list", "--porcelain"], capture_output=True, text=True, timeout=10)
        return [l[len("worktree "):] for l in r.stdout.splitlines() if l.startswith("worktree ")] if r.returncode == 0 else []
    except (OSError, subprocess.SubprocessError):
        return []
