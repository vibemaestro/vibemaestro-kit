#!/bin/bash
# =============================================================================
# vibemaestro-sdlc's baton on Windows: signed runs and the owner's dialog read the processes above them from Windows' own process
# table (baton_parts/app/winproc.py, a copy of vibemaestro-brain's), and run there as on Linux and macOS.
# Run: bash tests/test-baton-windows.sh   (Git for Windows' bash; .github/workflows/windows-everyday.yml runs it on a GitHub-hosted
#      Windows runner by hand). [DRIFT], [WL], [B], [N] and [S] run on every system; the rest prints SKIP off Windows.
#
#   [DRIFT] each function copied from vibemaestro-brain's Windows process code is the same as the brain's (named when not)
#   [WL] the owner hook on a fake Windows process table: the official host's dialog (one process, split two ways) asks; a second
#        prompt tool, a relative --settings, a hook in USERPROFILE's ~/.claude, no Claude Code, or a parent it cannot read denies;
#        the sign takes the record only from a process the asking Claude Code started after the ask; creation times in seconds
#   [KD] the kind settings-merge takes a drive path as absolute only where baton runs on Windows (BATON_WINDOWS)
#   [B] on Windows every program baton starts comes from an absolute PATH directory, never the working directory
#   [S] kit:bootstrap on a fake machine, signed by the owner through the hook's dialog under a stand-in Claude Code (LINEAGE on):
#       check, rehearse, go stops for the owner with the literal sign command, the hook asks for it, the sign and the run pass,
#       permissions --check passes and the installed launcher runs baton
#   [I] `import baton` and the commands that only read: log, log --grants, mode, list (a CRLF baton by its bytes' sha256)
#   [R] grant revoke <id> of a charter an older kit left ends it, its line in log.tsv has no CR; grant revoke --focus (an older
#       brain's close of a focus) does nothing, rc 0
#   [K] the log lock (msvcrt): a writer waits while another process holds it, goes on once it is released or its holder is
#       killed, and two writers at once lose no line; a lock held past the wait still revokes, through the revoke file
#   [N] every baton command gives the rc and first line it gives on Linux (no "does not run on Windows yet"); on Windows, the
#       owner hook with no Claude Code above it denies for that reason, read from Windows' process table
#   [HOST] the shared table of who may answer the owner's dialog (owner-hosts.sh), on Windows' process table
#
# The brain's own close and supersede of a focus on Windows run in its suites (test-brain-store.sh [focus-words-not-focus],
# [jira]), which windows-everyday runs too.
# =============================================================================
set -uo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SRC_ROOT=$(CDPATH= cd -- "$HERE/.." && pwd)
# shellcheck source=fixtures/lib.sh
. "$HERE/fixtures/lib.sh"
# shellcheck source=fixtures/ports.sh
. "$HERE/fixtures/ports.sh"
# shellcheck source=fixtures/baton-owner.sh
. "$HERE/fixtures/baton-owner.sh"
# shellcheck source=fixtures/owner-hosts.sh
. "$HERE/fixtures/owner-hosts.sh"
SKIPS=0
skip() { SKIPS=$((SKIPS+1)); printf '  SKIP %s: %s\n' "$1" "$2"; }
WIN=0; [ "${OS:-}" != Windows_NT ] || WIN=1
win() { if [ $WIN = 1 ]; then cygpath -w "$1"; else printf '%s' "$1"; fi; }   # a path as Windows' Python reads it
wm() { if [ $WIN = 1 ]; then cygpath -m "$1"; else printf '%s' "$1"; fi; }    # …and as a session types it (C:/…)

PLUGIN="$SRC_ROOT/plugins/vibemaestro-sdlc"
BRAIN="$SRC_ROOT/plugins/vibemaestro-brain/scripts"
TMP=$(mktemp -d); TMP=$(cd "$TMP" && pwd -P)
trap 'rm -rf "$TMP"' EXIT
clean_env "$TMP"
export LC_ALL=C.UTF-8 VIBEMAESTRO_NO_UPDATE_CHECK=1 PYTHONDONTWRITEBYTECODE=1
# Git Bash's ps gives no sizes: capped would say so on stderr inside a refusal's output (its time cap holds), as in the brain parts
[ $WIN = 0 ] || export PLANT_CAP_MEM_MB=0

echo "== [DRIFT] the copies of the brain's Windows process code =="
# drift <brain file> <sdlc file> <names…> — "same", else "differ:" and each name whose top-level definition is missing on either
# side or not the same text (the brain's S._win_image is the copy's _win_image: one name in its module); rc 1 when one differs
drift() {
  python3 -c 'import ast, sys
def defs(path):
    src = open(path, encoding="utf-8").read()
    lines, out = src.splitlines(keepends=True), {}
    for n in ast.parse(src).body:
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            name, start = n.name, (n.decorator_list[0].lineno if n.decorator_list else n.lineno)
        elif isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            name, start = n.targets[0].id, n.lineno
        else:
            continue
        out[name] = "".join(lines[start - 1:n.end_lineno])
    return out
brain, sdlc = defs(sys.argv[1]), defs(sys.argv[2])
bad = [n for n in sys.argv[3:] if n not in brain or n not in sdlc or brain[n].replace("S._win_image(", "_win_image(") != sdlc[n]]
print("differ: " + " ".join(bad) if bad else "same")
sys.exit(1 if bad else 0)' "$@"
}
SW="$PLUGIN/scripts/baton_parts"
eq "$(drift "$BRAIN/brain_store_parts/domain/wintext.py" "$SW/domain/wintext.py" MSYS_ROW msys_table us_text split_cmdline split_cmdline_w)" \
  same "[DRIFT] domain/wintext.py: the MSYS table and the two command-line splits are the brain's"
eq "$(drift "$BRAIN/brain_store_parts/app/process.py" "$SW/app/winproc.py" win_chain _job)" same \
  "[DRIFT] app/winproc.py: the walk up the process table and the job object are the brain's"
eq "$(drift "$BRAIN/brain_store.py" "$SW/app/winproc.py" _win _winerr _token win_profile _msys_bridge _win_table _win_info _win_image \
        win_ancestors)" same "[DRIFT] app/winproc.py: the Windows calls, the Git Bash bridge and win_ancestors are the brain's"
cp "$BRAIN/brain_store_parts/domain/wintext.py" "$TMP/drifted.py"
printf '\n\ndef split_cmdline(c):\n    return c.split()\n' >> "$TMP/drifted.py"   # a brain whose split changed: the checker's input
O=$(capped drift "$TMP/drifted.py" "$SW/domain/wintext.py" msys_table split_cmdline split_cmdline_w); rc=$?
eq "$rc/$O" "1/differ: split_cmdline" "[DRIFT] a brain whose split_cmdline changed: red, naming only it"
O=$(capped drift "$TMP/drifted.py" "$SW/domain/wintext.py" msys_table no_such_name); rc=$?
eq "$rc/$O" "1/differ: no_such_name" "[DRIFT] a name on neither side: red"

echo "== [WL] the owner hook on a fake Windows process table =="
C="$TMP/copy"; mk_plugin_copy "$C"; WLS="$TMP/wl-state"; WLH="$TMP/wl-home"; mkdir -p "$WLS" "$WLH/.claude" "$TMP/wl-dir"
# wl <case> — one case of the fake table in a process of its own; prints its outcome. The copy runs as on Windows (WINDOWS, LINEAGE
# on), its process table and process reads are the case's (winproc's, as the brain's suite fakes them), the log lock a no-op.
wl() {
  ( cd "$TMP/wl-dir" && env XDG_STATE_HOME="$(win "$WLS")" HOME="$(win "$WLH")" python3 - "$(win "$C/scripts")" "$1" | tr -d '\r' ) <<'PY'
import json, os, sys, types
sys.path.insert(0, sys.argv[1])
import baton
from baton_parts.app import winproc
case = sys.argv[2]
baton.WINDOWS, baton.LINEAGE = True, True
baton.msvcrt = types.SimpleNamespace(locking=lambda fd, how, n: None, LK_NBLCK=2, LK_UNLCK=0)   # the log lock is not the case
os.environ.pop("CLAUDE_CODE_ENTRYPOINT", None)
os.environ.pop("CLAUDE_PID", None)
me, F, Q = os.getpid(), 10 ** 9, chr(34)
T = lambda s: int((1767225600 + s + 11644473600) * 10 ** 7)     # FILETIME of 2026-01-01T00:00:00Z + s seconds
SDK = "--output-format stream-json --verbose --input-format stream-json --permission-prompt-tool=stdio"
HOST = Q + "C:/cl/claude.exe" + Q + " " + SDK                    # the VS Code extension's Claude Code


def table(cmds, starts=None, bad=(), mine=10):
    """The processes above this one: F, F+1, … nearest first, each started before its child unless `starts` says."""
    t = {me: F}
    t.update({F + i: F + i + 1 for i in range(len(cmds))})
    starts = starts or [9 - i for i in range(len(cmds))]

    def info(pid):
        if pid in bad:
            raise PermissionError(13, "Access is denied")
        return (T(mine), "python baton.py") if pid == me else (T(starts[pid - F]), cmds[pid - F])
    winproc._win_table, winproc._win_info = (lambda: t), info
    winproc._msys_bridge = lambda: (lambda pid, below: None)       # no Git Bash process in this table


CMD = "python3 %s sign --by owner --seal 0123456789abcdef.0123456789abcdef kit:soul-line" % os.path.realpath(
    baton.THIS_FILE).replace("\\", "/")


def hook(cmds, pid=1, entry="claude-vscode", **kw):
    table(cmds, **kw)
    if entry:
        os.environ["CLAUDE_CODE_ENTRYPOINT"] = entry
    if pid is not None:
        os.environ["CLAUDE_PID"] = str(F + pid)
    out = baton.guard_owner({"session_id": "s-owner", "permission_mode": "default", "cwd": os.getcwd(),
                             "tool_input": {"command": CMD}})
    return "%s: %s" % (out[0], out[1].replace(str(F), "F")) if out else "none"


hook_ = {"host": lambda: hook(["bash -c hook", HOST, "Code.exe"]),
         "pair": lambda: hook(["bash -c hook", "claude.exe --permission-prompt-tool=stdio " + Q * 3 + " x" + Q, "Code.exe"]),
         "two-tools": lambda: hook(["bash -c hook", HOST, "node sdk.js --permission-prompt-tool mcp__x__y"]),
         "unread": lambda: hook(["bash -c hook", HOST, "Code.exe"], bad={F + 2}),
         "rel-settings": lambda: hook(["bash -c hook", HOST + " --settings s.json", "Code.exe"]),
         "no-claude": lambda: hook(["bash -c hook", "Code.exe"], pid=None, entry=None)}
if case in hook_:
    print(hook_[case]().split(";")[0])
elif case == "profile":
    os.environ["USERPROFILE"] = os.path.join(sys.argv[1], "..", "..", "wl-profile")
    print(hook(["bash -c hook", HOST, "Code.exe"]).split(";")[0])
elif case == "times":
    table(["bash -c sign", HOST])
    print([(0 if pid == me else pid - F, argv[:1], round(st - 1767225600, 3)) for pid, argv, st in baton.lineage()])
elif case in ("sign", "poller"):
    print(hook(["bash -c hook", HOST, "Code.exe"]).split(":")[0])  # the dialog's record: Claude Code F+1 asked, the hook at 10
    # the sign: a Bash call the same Claude Code started after the ask (its bash at 11), or a poller it started before (at 5);
    # a parent younger than its child is a pid taken again, so the sign process itself starts after its bash
    table(["bash -c sign", HOST, "Code.exe"], starts=[11 if case == "sign" else 5, 8, 7], mine=12)
    os.environ["CLAUDE_CODE_SESSION_ID"] = "s-owner"
    why = baton.owner_proof(CMD.split(" ")[3:])[0]
    print(why.split(":")[0] if why else "signs")
elif case == "hidden":
    # the flag only in the command line as CommandLineToArgvW splits it (an older Bun's reading): still a prompt tool
    print(hook(["bash -c hook", HOST, Q + "C:/n/node.exe" + Q + "--permission-prompt-tool mcp__x__y"]).split(";")[0])
elif case == "managed":
    baton.WINDOWS_MANAGED = (os.path.join(os.getcwd(), "managed.json"),)
    with open(baton.WINDOWS_MANAGED[0], "w") as f:
        json.dump({"permissions": {"allow": ["Bash(*)"]}}, f)
    print(hook(["bash -c hook", HOST, "Code.exe"]).split(";")[0])
    os.unlink(baton.WINDOWS_MANAGED[0])
elif case == "phase":
    import signal
    for n in ("pthread_sigmask", "SIG_BLOCK", "SIG_SETMASK", "SIGHUP"):   # what Windows' signal module lacks
        if hasattr(signal, n):
            delattr(signal, n)
    winproc._job = lambda pid: None                                        # the job object: Windows' own call
    rc = baton.main(["rehearse", "act.sh", os.path.join(os.getcwd(), "out.txt"), "hello"])
    print("rc %d" % rc)
elif case == "place":
    print([baton.place_of(w) for w in ("C:/b/act.sh", "C:\\b\\act.sh", "kit:soul-line", "./c:x")])
elif case in ("pack", "file-value"):
    try:
        baton.cmd_pack(["act.sh", "project:act"]) if case == "pack" else baton.input_copy("v.txt", b"x", "0" * 64)
        print("ran")
    except baton.Stop as e:
        print("rc %d: %s" % (e.rc, e.text))
elif case == "kind-state":
    os.chdir(os.path.join(sys.argv[1], "..", "..", "kd"))
    os.environ["XDG_STATE_HOME"] = "C:/st"
    winproc._job = lambda pid: None                                        # the job object: Windows' own call
    baton.main(["rehearse", "kind:settings-merge", "settings.json", "rules.json"])
elif case == "rules":
    from baton_parts.app import permissions
    cfg = "C:\\Data\\cc\\.claude"                                          # this machine's paths as Windows gives them
    permissions.plugins_home = lambda: cfg
    permissions.launcher_path = lambda: "C:\\Data\\st\\vibemaestro\\baton\\bin\\baton"
    permissions.state_dir = lambda: "C:\\Data\\st\\vibemaestro\\baton"
    blk = permissions.snippet()
    path = os.path.join(os.getcwd(), "printed.json")
    with open(path, "w") as f:
        json.dump(blk, f)
    print(" ".join(blk["permissions"]["deny"]))
    print([t for k, t in permissions.perm_findings([("user", path)])                   # no launcher in this case: not one
           if k in ("MISSING", "UNSAFE") and not t.startswith("the launcher ")])
    os.unlink(path)
elif case == "gate-lf":
    # the bootstrap engine on Windows: a stream that writes CR LF (Windows' text mode) writes LF once lf_streams ran
    import io
    sys.path.insert(0, os.path.join(sys.argv[1], "..", "gates"))
    import bootstrap
    out = io.BytesIO()
    sys.stdout = io.TextIOWrapper(out, encoding="utf-8", newline="\r\n", write_through=True)
    bootstrap.lf_streams(True)
    print("PLAN bootstrap launcher x, the launcher of vibemaestro-sdlc 0.3.1")
    sys.stdout.flush()
    sys.__stdout__.write(repr(out.getvalue()) + "\n")
elif case in ("crlf-posix", "crlf-windows"):
    # a phase whose program prints and appends its plan line as Windows' Python does (CR LF): what run_phase reads back
    from baton_parts.app import phases
    baton.WINDOWS = case == "crlf-windows"
    winproc._job = lambda pid: None                                        # the job object: Windows' own call
    body = b"printf 'PLAN a b\\r\\n'\nprintf 'a b\\r\\n' >> \"$BATON_WRITES\"\nprintf 'VERDICT rehearse ok\\r\\n'\n"
    s = types.SimpleNamespace(name="crlf.sh", data=body, text="", real=os.path.join(os.getcwd(), "crlf.sh"), kit=False,
                              plugin_scripts=False, argv=None)
    rc, lines, writes = phases.run_phase(s, [], "rehearse", [])
    print(rc, lines, writes)
elif case == "entry":
    from baton_parts.app import permissions
    permissions.launcher_current = lambda: True                           # a launcher installed and current
    print(permissions.entry_command().split(" ")[0])
elif case == "kits":
    out = []
    for k in ("kit:merge-pr", "kit:soul-line", "kit:bootstrap", "kit:label-create"):
        try:
            out.append(os.path.basename(baton.Script(k).real))
        except baton.Stop as e:
            out.append("rc %d: %s" % (e.rc, e.text.split(":")[0]))
    print(out)
elif case == "programs":
    table(["bash", HOST, "Code.exe"])
    winproc._win_image = lambda pid: "/cl/claude.exe" if pid == F + 1 else "/w/Code.exe"
    print(baton.claude_programs(F + 1), baton.claude_programs(F + 2))
PY
}
H1='ask: baton: the owner signs --seal 0123456789abcdef.0123456789abcdef kit:soul-line. Your click is the owner'"'"'s signature'
eq "$(wl host)" "$H1" "[WL] the VS Code host's Claude Code (CLAUDE_CODE_ENTRYPOINT and --permission-prompt-tool=stdio): the hook asks"
eq "$(wl pair)" "$H1" "[WL] a host whose command line the two rules split differently is one process, not two prompt tools: asks"
eq "$(wl two-tools)" "deny: baton: sign --by owner refused: something can answer the dialog in place of a human: a process started with --permission-prompt-tool" \
  "[WL] a second process with --permission-prompt-tool above the host: deny"
eq "$(wl unread)" "deny: baton: sign --by owner refused: a parent process cannot be read (process 1000000002: Access is denied), so no process can be bound to the owner's dialog" \
  "[WL] a running parent whose command line cannot be read: deny, naming it"
has "$(wl rel-settings)" "a --settings of a parent process names a relative path, which cannot be found on Windows" \
  "[WL] the host started with a relative --settings (its working directory is not read on Windows): deny"
mkdir -p "$TMP/wl-profile/.claude"
printf '%s' '{"hooks":{"PermissionRequest":[{"hooks":[{"type":"command","command":"true"}]}]}}' > "$TMP/wl-profile/.claude/settings.json"
has "$(wl profile)" "a PermissionRequest hook in the user settings" "[WL] a PermissionRequest hook in USERPROFILE's ~/.claude: deny"
has "$(wl no-claude)" "deny: baton: sign --by owner refused: no Claude Code process above the hook" "[WL] no Claude Code above the hook: deny"
eq "$(wl times)" "[(0, ['python'], 10.0), (0, ['bash'], 9.0), (1, ['C:/cl/claude.exe'], 8.0)]" \
  "[WL] this process and those above it, each command line split, each creation time (FILETIME) in seconds since 1970"
eq "$(wl sign)" "$(printf 'ask\nsigns')" "[WL] the sign, a Bash call the asking Claude Code started after the ask, takes the record"
eq "$(wl poller)" "$(printf 'ask\nthis process was not started by the Claude Code process that asked, after it asked')" \
  "[WL] a poller that Claude Code started before the ask: refused, the record kept for the dialog's own call"
eq "$(wl hidden)" "deny: baton: sign --by owner refused: something can answer the dialog in place of a human: a process started with --permission-prompt-tool" \
  "[WL] a prompt tool that only one of the two rules splits out of a command line: deny"
has "$(wl managed)" "deny: baton: sign --by owner refused: the allow rule \`Bash(*)\` (managed " \
  "[WL] an allow rule for sign --by owner in Windows' managed settings: deny"
cp "$SRC_ROOT/tests/fixtures/baton-positional.sh" "$TMP/wl-dir/act.sh"
O=$(wl phase); eq "$(printf '%s\n' "$O" | tail -n 1)" "rc 0" "[WL] a rehearse as Windows runs it (no signal mask, no SIG_BLOCK, a job object): rc 0"
has "$O" "seal " "[WL] …and it prints the seal"
NOTW="is not available on Windows in this version (it holds a directory by descriptor and checks its owner, which Windows has not); nothing ran. A kit baton, and a baton run by its path with plain values, run there"
eq "$(wl pack)" "rc 2: pack $NOTW" "[WL] pack on Windows: one plain line, rc 2, nothing kept (a known limit)"
eq "$(wl file-value)" "rc 2: a file value (a Params key of type file) $NOTW" "[WL] a file value on Windows: one plain line, rc 2, no copy made"
eq "$(wl place)" "[None, None, 'kit', None]" "[WL] a Windows path with its drive letter is a path, not a place named C"
eq "$(wl rules)" "$(printf '%s\n%s' 'Edit(//c/Data/cc/.claude/plugins/**) Edit(//c/Data/st/vibemaestro/baton/**)' '[]')" \
  "[WL] the printed rules on Windows: deny rules in Claude Code's POSIX form of a drive path, and every sign and mode spelling asked"
eq "$(wl crlf-windows)" "0 ['PLAN a b', 'VERDICT rehearse ok'] ['a b']" \
  "[WL] a plan line printed or appended with CR LF (Windows' Python) is read without its CR on Windows: the signed plan matches the run's"
if [ $WIN = 0 ]; then eq "$(wl crlf-posix)" "0 ['PLAN a b\\r', 'VERDICT rehearse ok\\r'] ['a b\\r']" "[WL] …on POSIX the bytes stay as they are (the CR kept)"
else skip "[WL] the POSIX bytes of a CR LF line" "a POSIX phase (its own process group) does not start on Windows"; fi
eq "$(wl gate-lf)" "b'PLAN bootstrap launcher x, the launcher of vibemaestro-sdlc 0.3.1\\n'" \
  "[WL] the bootstrap engine on Windows prints LF line ends: no CR reaches the plan line the kit's bash builds from it"
eq "$(wl entry)" python3 "[WL] on Windows the printed commands run python3 <baton.py>, even with a launcher installed (a known limit)"
eq "$(wl kits)" "['rc 2: kit', 'rc 2: kit', 'bootstrap.sh', 'label-create.sh']" \
  "[WL] on Windows a kit whose engine does not load baton (merge-pr, soul-line) refuses in one line; bootstrap and label-create run"
KNW="does not run on Windows in this version: its engine may start a program found in the working directory"
hasv "$(cd "$TMP/wl-dir" && env XDG_STATE_HOME="$(win "$WLS")" python3 -c 'import sys, types; sys.path.insert(0, sys.argv[1]); import baton
baton.WINDOWS = True; baton.msvcrt = types.SimpleNamespace(locking=lambda fd, how, n: None, LK_NBLCK=2, LK_UNLCK=0)
print(baton.main(["rehearse", "kit:merge-pr"]))' "$(win "$C/scripts")" 2>&1 | tr -d '\r')" "baton: kit:merge-pr $KNW" "[WL] …the line names the kit and why, nothing ran"
eq "$(wl programs)" "[['/cl/claude.exe']] []" "[WL] the running Claude Code's program, by its image path, for its version; never another program"

echo "== [B] on Windows a program comes from PATH, never the working directory =="
# pp <case> — winproc's path_program and the Popen it installs (path_programs), as on Windows: a scratch directory holding git,
# git.bat and bash.bat (what a repository could hold) is the working directory; PATH names another directory holding git.exe
BW="$TMP/b-work"; BP="$TMP/b-path"; mkdir -p "$BW" "$BP"
for f in git git.bat bash.bat; do printf 'echo pwned > pwned.txt\n' > "$BW/$f"; done
GN=git.exe; [ $WIN = 0 ] || GN=git.bat               # PATH's git: a program this system starts (Windows starts a .bat, not a script .exe)
if [ $WIN = 1 ]; then printf '@echo path-git\r\n' > "$BP/$GN"; else printf '#!/bin/sh\necho path-git\n' > "$BP/$GN"; chmod +x "$BP/$GN"; fi
pp() {
  ( cd "$BW" && python3 - "$(win "$C/scripts")" "$(win "$BP")" "$1" "$GN" | tr -d '\r' ) <<'PY'
import os, subprocess, sys
sys.path.insert(0, sys.argv[1])
from baton_parts.app import winproc
bp, case = sys.argv[2], sys.argv[3]
path, ext = os.pathsep.join([".", "", "rel", bp]), os.pathsep.join([".com", ".exe", ".bat"])   # lower case: Linux names keep case
def one(name):
    try:
        return os.path.relpath(winproc.path_program(name, path, ext), bp)
    except FileNotFoundError as e:
        return "refused: %s" % e.strerror
if case == "names":
    print([one(n) for n in ("git", "bash", "./git", sys.argv[4])], one("git") == one("git"),
          winproc.path_program("git", os.pathsep.join(["rel", bp]), ext) == winproc.path_program("git", bp, ext))
else:                                               # the installed Popen: a bare git runs PATH's, never the working directory's
    os.environ["PATH"], os.environ["PATHEXT"] = path, ext
    winproc.path_programs()
    print(subprocess.run(["git"], capture_output=True, text=True).stdout.strip(), os.path.exists("pwned.txt"))
    try:
        subprocess.run(["bash", "-c", "true"])
    except FileNotFoundError as e:
        print("bash: refused:", e.strerror, os.path.exists("pwned.txt"))
PY
}
eq "$(pp names)" "['$GN', 'refused: not on PATH (the working directory is never searched)', 'refused: a program by a relative path is not run on Windows', '$GN'] True True" \
  "[B] a program name resolves from an absolute PATH directory only: the working directory's git, git.bat and bash.bat are never taken"
eq "$(pp popen)" "$(printf 'path-git False\nbash: refused: not on PATH (the working directory is never searched) False')" \
  "[B] every subprocess baton starts on Windows takes its program from PATH: git is PATH's, a bash only in the working directory is refused, nothing ran there"
if [ $WIN = 1 ]; then
  for m in baton bootstrap; do   # what loads baton installs the guard: baton itself (the owner hook too) and the bootstrap engine
    eq "$(python3 -c 'import os, subprocess, sys; sys.path[:0] = sys.argv[1:3]; __import__(sys.argv[3])
print(getattr(subprocess.Popen, "path_only", False), os.environ.get("NoDefaultCurrentDirectoryInExePath"))' \
          "$(win "$C/scripts")" "$(win "$C/gates")" "$m" 2>&1 | tr -d '\r' | tail -n 1)" "True 1" "[B] import $m on Windows installs the PATH-only guard"
  done
  mkdir -p "$TMP/b-here"; printf '@echo pwned> pwned.txt\r\n' > "$TMP/b-here/bash.bat"
  O=$(cd "$TMP/b-here" && python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import baton; print(baton.need_bash())' "$(win "$C/scripts")" 2>&1 | tr -d '\r')
  eq "$(case "$O" in *'\bash.bat'|*/bash.bat) echo cwd;; [A-Za-z]:*) echo path;; *) echo "$O";; esac)/$(ls "$TMP/b-here")" "path/bash.bat" \
    "[B] on this Windows runner need_bash takes Git's bash from PATH, not the bash.bat in the working directory"
fi

echo "== [N] every baton command runs on Windows as elsewhere: the same rc and first line =="
NW="$TMP/n-work"; NS="$TMP/n-state"; mkdir -p "$NW/.vibemaestro" "$NS"
printf '#!/usr/bin/env bash\n' > "$NW/act.sh"
# nb <args…> — "<rc>|<first line>" of the isolated copy's baton from $NW with no Claude Code session (CR removed)
nb() {
  local out rc=0
  out=$(cd "$NW" && env XDG_STATE_HOME="$(win "$NS")" python3 "$(win "$C/scripts/baton.py")" "$@" 2>&1) || rc=$?
  printf '%s|%s' "$rc" "$(printf '%s\n' "$out" | tr -d '\r' | grep -av '^$' | head -n 1)"
}
NSEAL=0123456789abcdef.0123456789abcdef; A=$(wm "$NW/act.sh")
hasv() { has "$@"; case "$1" in *"$2"*) ;; *) printf '      got: %s\n' "$(printf '%s' "$1" | head -c 700)";; esac; }   # has, the output shown when it fails
NOSES="no Claude Code session (CLAUDE_CODE_SESSION_ID), so no dialog"
eq "$(nb run "$A")" "3|baton: run refused, nothing ran: no signature for this script: rehearse it, show it, and have it signed" "[N] run of an unsigned baton: rc 3"
eq "$(nb rehearse "$A")" "1|FAIL header: no Purpose field" "[N] rehearse of a baton with no header: rc 1, its check names it"
eq "$(nb check "$A")" "1|FAIL header: no Purpose field" "[N] check: rc 1, the same"
eq "$(nb sign --by coordinator-auto --seal $NSEAL "$A")" "1|FAIL header: no Purpose field" "[N] sign --by coordinator-auto: rc 1, its check first"
O=$(nb new act --dir "$(wm "$NW")"); hasv "${O//\\//}" "6|baton: $(wm "$NW")/act.sh already exists; nothing written" "[N] new over a file: rc 6, nothing written"
hasv "$(nb go --queue kit:label-create)" "64|baton: go --queue needs a Claude Code session" "[N] go --queue with no session: rc 64"
hasv "$(nb sign --by owner --seal $NSEAL kit:label-create)" "3|baton: sign refused: $NOSES" "[N] sign --by owner with no session: rc 3"
hasv "$(nb mode auto)" "3|baton: mode refused: $NOSES" "[N] mode auto with no session: rc 3"
hasv "$(nb mode trust github.com/a/b)" "3|baton: mode refused: $NOSES" "[N] mode trust with no session: rc 3"
eq "$(nb permissions --print)" "0|{" "[N] permissions --print: rc 0, the JSON block"
hasv "$(nb permissions --check)" "|baton permissions: mode manual (from the default)" "[N] permissions --check: it reads the rules"

echo "== [KD] the kind settings-merge reads a drive path as baton does =="
KW="$TMP/kd"; mkdir -p "$KW/home"
printf '{}\n' > "$KW/settings.json"; printf '{"allow": ["Bash(ls:*)"]}\n' > "$KW/rules.json"
# kd <XDG_STATE_HOME> [VAR=value…] — the kind's `PLAN record` line when the isolated copy's baton rehearses it from $KW
kd() {
  local x=$1; shift
  (cd "$KW" && env HOME="$(win "$KW/home")" XDG_STATE_HOME="$x" "$@" python3 "$(win "$C/scripts/baton.py")" rehearse \
     kind:settings-merge settings.json rules.json 2>&1 | tr -d '\r' | grep -a -o 'PLAN record .*/records/' | head -n 1)
}
if [ $WIN = 1 ]; then KX=$(wm "$KW/st"); KWANT="PLAN record $KX/vibemaestro/baton/records/"
else KX=C:/st; KWANT="PLAN record $KW/home/.local/state/vibemaestro/baton/records/"; fi   # POSIX: C:/st is relative, as for baton
hasv "$(kd "$KX")" "$KWANT" "[KD] XDG_STATE_HOME=$KX: the kind's run record is where baton's state is (a drive path absolute on Windows only)"
hasv "$(kd "$KX" BATON_WINDOWS=1)" "$KWANT" "[KD] …a BATON_WINDOWS=1 the caller sets is not passed on: only baton's own WINDOWS says it"
KDW='PLAN record C:/st/vibemaestro/baton/records/'
eq "$(wl kind-state | grep -a -o "$KDW" | head -n 1)" "$KDW" "[KD] baton as on Windows (the fake table's WINDOWS) tells the kind (BATON_WINDOWS): C:/st is its state base there"

echo "== [S] kit:bootstrap signed by the owner through the hook's dialog =="
# machine — a fake machine in $M: HOME with its Claude Code directory, the plugin copy (LINEAGE on) in its plugin cache with a
# registry entry, a state directory and a project
machine() {
  local base; M="$TMP/m"; base="$M/home/.claude/plugins/cache/vibemaestro"
  mkdir -p "$M/state" "$M/proj" "$base/vibemaestro-sdlc"
  MP="$base/vibemaestro-sdlc/0.3.1"; mk_plugin_copy "$MP"
  mutate "$MP/scripts/baton.py" 'LINEAGE = False ' 'LINEAGE = True ' || return 1   # the copy's isolation, LINEAGE back on: not a break
  printf '{"version": 2, "plugins": {"vibemaestro-sdlc@vibemaestro": [{"installPath": "%s"}]}}\n' "$(wm "$MP")" \
    > "$M/home/.claude/plugins/installed_plugins.json"
}
MENV=()
b() {  # b <baton args…> — rc of the machine's baton.py from its project, in its environment; the output in $OUT
  ( cd "$M/proj" && env "${MENV[@]}" python3 "$(win "$MP/scripts/baton.py")" "$@" ) > "$OUT" 2>&1; echo $?
}
OUT="$TMP/s.out"
if machine; then
  MENV=(HOME="$(win "$M/home")" CLAUDE_CONFIG_DIR="$(win "$M/home/.claude")" XDG_STATE_HOME="$(win "$M/state")"
        CLAUDE_PROJECT_DIR="$(win "$M/proj")" CLAUDE_CODE_SESSION_ID=s-owner)
  eq "$(b check kit:bootstrap)" 0 "[S] check kit:bootstrap: rc 0"
  R=$(b rehearse kit:bootstrap); eq "$R" 0 "[S] rehearse: rc 0"; has "$(cat "$OUT")" "  PLAN-COUNT 2" "[S] …two writes: the launcher and the settings"
  [ "$R" = 0 ] || grep -E 'FAIL|REFUSE|baton: |Error' "$OUT" | tr -d '\r' | head -n 8 | sed 's/^/      rehearse: /'   # what refused it
  eq "$(b go kit:bootstrap)" 8 "[S] go: rc 8, it stops for the owner (Stops security-boundary)"
  SIGN=$(tr -d '\r' < "$OUT" | grep -o 'python3 [^ ]*baton\.py sign --by owner --seal [^ ]* kit:bootstrap' | head -n 1)
  has "$SIGN" "sign --by owner --seal " "[S] …and prints the literal sign command"
  # the stand-in Claude Code: its own process is CLAUDE_PID (on Windows its Windows pid); it starts the hook, then the Bash call,
  # each as a child of its own, as Claude Code does
  printf '#!/bin/bash\nexport CLAUDE_PID=$(cat /proc/$$/winpid 2>/dev/null || echo $$)\nbash "$1"\nbash "$2" "$3"\n' > "$M/claude"
  python3 -c 'import json, sys
print(json.dumps({"session_id": "s-owner", "permission_mode": "default", "cwd": sys.argv[1], "hook_event_name": "PreToolUse",
                  "tool_name": "Bash", "tool_input": {"command": sys.argv[2]}}))' "$(win "$M/proj")" "$SIGN" > "$M/payload.json"
  printf 'cd %q || exit 9\npython3 %q < %q > %q 2>&1\n' "$M/proj" "$(win "$MP/scripts/baton-guard.py")" "$M/payload.json" \
    "$M/hook.out" > "$M/hook.sh"
  printf 'cd %q || exit 9\neval "$1" > %q 2>&1\necho "sign rc $?"\n' "$M/proj" "$M/sign.out" > "$M/call.sh"
  O=$(env "${MENV[@]}" bash "$M/claude" "$M/hook.sh" "$M/call.sh" "$SIGN" | tr -d '\r')
  eq "$(dec "$(cat "$M/hook.out")")" ask "[S] the hook asks for that very command under the session's Claude Code"
  eq "$O" "sign rc 0" "[S] the owner's click runs it: the sign takes the dialog's record, rc 0"
  [ "$O" = "sign rc 0" ] || tr -d '\r' < "$M/sign.out" | sed 's/^/      /'
  R=$(b run kit:bootstrap); eq "$R" 0 "[S] run kit:bootstrap: rc 0"
  [ "$R" = 0 ] || { grep -aE 'FAIL|REFUSE|LEAVE|Error|error|baton: |DO |postcheck|post-check' "$OUT" | tr -d '\r' | head -n 25; tail -n 8 "$OUT" | tr -d '\r'; } \
    | sed 's/^/      run: /'                                     # which write, post-check or undo step went wrong
  eq "$(b permissions --check)" 0 "[S] …permissions --check: rc 0"
  L="$M/state/vibemaestro/baton/bin/baton"
  LO=$( (cd "$M/proj" && env "${MENV[@]}" "$L" mode) 2>&1); LR=$?
  if [ $WIN = 0 ]; then eq "$(printf '%s\n' "$LO" | head -n 1)" manual "[S] …the installed launcher runs baton: mode manual"
  else   # a known Windows limit, measured for its follow-up: the printed commands there use python3, never the launcher
    skip "[S] the installed launcher on Windows (rc $LR, its output below)" "a known Windows limit: not used there yet"
    printf '%s\n' "$LO" | tr -d '\r' | head -n 20 | sed 's/^/      launcher: /'
  fi
fi

if [ $WIN = 0 ]; then
  for f in I R K N-hook HOST; do skip "[$f]" "not Windows (OS is not Windows_NT)"; done
  echo "$SKIPS skipped"; summary; exit
fi

PL=$PLUGIN
export XDG_STATE_HOME; XDG_STATE_HOME=$(win "$HOME/.local/state")   # one spelling for Python and for this script
ST="$HOME/.local/state/vibemaestro/baton"
BT=$(win "$PL/scripts/baton.py")
W="$TMP/work"; mkdir -p "$W/.vibemaestro"
echo "machine: $(python3 --version 2>&1 | tr -d '\r')"

bt() {  # bt <args…> — baton.py from $W; prints stdout and stderr (CR removed), then rc=<n>
  local out rc
  out=$(cd "$W" && python3 "$BT" "$@" 2>&1); rc=$?
  printf '%s\nrc=%d' "$(printf '%s' "$out" | tr -d '\r')" "$rc"
}
cbt() {  # cbt <args…> — bt for a run that must refuse (capped)
  local out rc=0
  out=$(cd "$W" && capped python3 "$BT" "$@" 2>&1) || rc=$?
  printf '%s\nrc=%d' "$(printf '%s' "$out" | tr -d '\r')" "$rc"
}
charter() {  # charter <focus> <id> — a charter for <focus> as an older kit signed it from $W, before charters were removed: its
  # record and its `grant signed` line (the owner's dialog does not run on Windows, so the test writes what it would have)
  (cd "$W" && python3 -c 'import hashlib, json, os, sys, time
st, focus, gid = sys.argv[1:4]
d = os.path.join(st, "vibemaestro", "baton")
os.makedirs(os.path.join(d, "grants"), exist_ok=True)
until = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 86400))
g = {"v": 1, "kind": "charter", "id": gid, "focus": focus, "repos": [], "kinds": ["baton"], "max_stops": [], "expires": until,
     "dir": os.path.realpath(os.getcwd()), "dir_key": "project-0000000000000000"}
g["body_sha256"] = hashlib.sha256(json.dumps(g, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
g["signature"] = {"by": "owner", "dialog": "0" * 32, "time": until, "body_sha256": g["body_sha256"]}
with open(os.path.join(d, "grants", gid + ".json"), "w") as f:
    json.dump(g, f)
with open(os.path.join(d, "log.tsv"), "ab") as f:
    f.write(("\t".join(["2026-11-18T00:00:00Z", "grant", "-", "-", "-", "-", "-", "owner", "-", "signed", "-",
                        gid + " " + g["body_sha256"], "-"]) + "\n").encode())' "$XDG_STATE_HOME" "$1" "$2")
}
holder() {  # holder <ready file> <release file> — holds the log lock as baton takes it (msvcrt, byte 0 of log.lock) until the
  # release file exists; writes its Windows pid into the ready file once it holds it. exec: `holder … &` is that Python itself
  exec python3 -c 'import msvcrt, os, sys, time
fd = os.open(os.path.join(sys.argv[1], "log.lock"), os.O_RDWR | os.O_CREAT | os.O_BINARY, 0o600)
msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
with open(sys.argv[2] + ".tmp", "w") as f:
    f.write(str(os.getpid()))
os.replace(sys.argv[2] + ".tmp", sys.argv[2])
while not os.path.exists(sys.argv[3]):
    time.sleep(0.05)
msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)' "$(win "$ST")" "$(win "$1")" "$(win "$2")"
}
await() { local i; for i in $(seq 200); do [ -e "$1" ] && return 0; sleep 0.05; done; return 1; }
lines() { local n; n=$(grep -c -F -- "$1" "$ST/log.tsv" 2>/dev/null); echo "${n:-0}"; }   # grep -c prints 0 itself, with rc 1
ENDED="kit:merge-pr's guard no longer merges under it"

echo "== [I] import, and the commands that only read =="
eq "$(cd "$W" && python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import baton; print("imported")' "$(win "$PL/scripts")" 2>&1 | tr -d '\r')" \
  imported "[I1] import baton: no fcntl at import (the field trial's 'No module named fcntl')"
eq "$(bt log)" "$(printf '\nrc=0')" "[I2] log with no log yet: nothing, rc 0"
eq "$(bt log --grants)" "$(printf 'grants: none\nrc=0')" "[I3] log --grants: none, rc 0"
eq "$(bt mode)" "$(printf 'manual\nbaton: mode manual from the default\nrc=0')" "[I4] mode: manual from the default, rc 0"
O=$(bt list soul-line); has "$O" "kit:soul-line" "[I5] list soul-line names the kit"; eq "${O##*rc=}" 0 "[I5] …rc 0"
O=$(cd "$W" && python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import baton; print(baton.session_warning())' "$(win "$PL/scripts")" 2>&1 | tr -d '\r')
hasnt "$O" "Traceback" "[I6] the SessionStart line is read on Windows as elsewhere: no traceback"
mkdir -p "$HOME/data/vibemaestro/batons"
printf '#!/usr/bin/env bash\r\n# Purpose: a CRLF baton for the Windows list case\r\nset -eu\r\n' > "$HOME/data/vibemaestro/batons/crlf-case.sh"
O=$(XDG_DATA_HOME=$(win "$HOME/data") bt list crlf-case)
has "$O" "sha256 5a4ba065c0a78ec58b208b89f59ced9c232d4278f4a6f41fe42246f44fcc280b" \
  "[I7] list names a user baton with CRLF lines by the sha256 of its bytes (a text-mode read hashes them with LF)"

echo "== [R] grant revoke =="
charter P8 0000000000000a08
has "$(bt log --grants)" "0000000000000a08" "[R1] instrument: the test's charter is listed"
eq "$(bt grant revoke 0000000000000a08)" "$(printf 'grant 0000000000000a08 revoked: %s\nrc=0' "$ENDED")" \
  "[R1] grant revoke <its id>: it ends, rc 0"
eq "$(test -f "$ST/grants/0000000000000a08.revoked" && echo file)" file "[R2] its revoke file is written"
eq "$(lines "$(printf 'revoked\t-\t0000000000000a08')")" 1 "[R2] one revoke line in log.tsv"
eq "$(python3 -c 'import sys; print(open(sys.argv[1], "rb").read().count(b"\r"))' "$(win "$ST/log.tsv")" | tr -d '\r')" 0 "[R3] no CR in log.tsv (binary writes: a CR would end each line's last field)"
eq "$(bt grant revoke --focus P8)" "$(printf 'charters were removed: nothing to revoke\nrc=0')" "[R4] grant revoke --focus P8: nothing to revoke, rc 0"
O=$(cbt grant revoke --focus 8); eq "${O##*rc=}" 64 "[R5] a malformed focus: usage, rc 64"; hasnt "$O" "Traceback" "[R5] …no traceback"

echo "== [K] the log lock =="
charter P9 0000000000000a09
R="$TMP/k1"; mkdir -p "$R"
holder "$R/ready" "$R/release" & HP=$!
if ! await "$R/ready"; then
  bad "[K1] instrument: the test's holder never took the lock"
else
  (cd "$W" && python3 "$BT" grant revoke 0000000000000a09 > "$R/out" 2>&1; echo $? > "$R/rc") & WP=$!
  sleep 2
  eq "$(test -e "$R/rc" && echo ended || echo waiting)/$(lines "$(printf 'revoked\t-\t0000000000000a09')")" "waiting/0" \
    "[K1] while another process holds the lock, the writer waits and has written no line"
  : > "$R/release"; wait "$HP"; wait "$WP"
  eq "$(cat "$R/rc")/$(tr -d '\r' < "$R/out")" "0/grant 0000000000000a09 revoked: $ENDED" "[K1] released: the writer goes on, rc 0"
  eq "$(lines "$(printf 'revoked\t-\t0000000000000a09')")" 1 "[K1] …and its line is in the log once"
fi
charter P10 0000000000000a10
R="$TMP/k2"; mkdir -p "$R"
holder "$R/ready" "$R/never" & HP=$!
if ! await "$R/ready"; then
  bad "[K2] instrument: the test's holder never took the lock"
else
  if MSYS_NO_PATHCONV=1 taskkill /F /PID "$(cat "$R/ready")" >/dev/null 2>&1; then wait "$HP" 2>/dev/null   # ended at once, as a crash
  else bad "[K2] instrument: taskkill did not end the test's holder (pid $(cat "$R/ready"))"; : > "$R/never"; wait "$HP"; fi
  eq "$(bt grant revoke 0000000000000a10)" "$(printf 'grant 0000000000000a10 revoked: %s\nrc=0' "$ENDED")" \
    "[K2] a holder killed while it holds the lock: Windows releases it, the next writer goes on"
  eq "$(lines "$(printf 'revoked\t-\t0000000000000a10')")" 1 "[K2] …and its line is in the log once"
fi
R="$TMP/k3"; mkdir -p "$R"
before=$(grep -c '' "$ST/log.tsv")
for n in a b; do
  (cd "$W" && python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import baton
d = baton.ensure_state()
for i in range(100):
    baton.log_event(d, event="grant", result="revoked", output="writer-%s-%03d" % (sys.argv[2], i))' "$(win "$PL/scripts")" "$n" > "$R/$n" 2>&1) &
done
wait
eq "$(cat "$R/a" "$R/b")" "" "[K3] instrument: both writers ran without an error"
eq "$(( $(grep -c '' "$ST/log.tsv") - before ))/$(grep -c -E $'\trevoked\t-\twriter-[ab]-[0-9]{3}\t-$' "$ST/log.tsv")" "200/200" \
  "[K3] two writers at once, 100 lines each: all 200 lines are in the log, each whole"
charter P11 0000000000000a11
R="$TMP/k4"; mkdir -p "$R"
holder "$R/ready" "$R/release" & HP=$!
if ! await "$R/ready"; then
  bad "[K4] instrument: the test's holder never took the lock"
else
  O=$(bt grant revoke 0000000000000a11); : > "$R/release"; wait "$HP"
  has "$O" "grant 0000000000000a11: the revoke line cannot be written to the log (" "[K4] the lock held past the wait: the log line is not written, and it says so"
  has "$O" "grant 0000000000000a11 revoked: $ENDED" "[K4] …it still ends, through its revoke file"
  eq "${O##*rc=}" 0 "[K4] …rc 0"
  has "$(bt log --grants)" "0000000000000a11" "[K4] instrument: log --grants still lists it"
  has "$(bt log --grants)" "0000000000000a11  not in force" "[K4] …listed, never in force"
fi

echo "== [N] the owner hook on Windows with no Claude Code above it =="
SEAL=0123456789abcdef.0123456789abcdef
guard() {  # guard <command> — the owner hook (hooks.json's baton-guard.py through pyrun.sh) on a Bash call of <command>
  (cd "$W" && python3 -c 'import json, sys
print(json.dumps({"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash", "permission_mode": "default",
                  "cwd": sys.argv[1], "tool_input": {"command": sys.argv[2]}}))' "$(win "$W")" "$1" \
    | CLAUDE_PLUGIN_ROOT="$PL" /bin/sh "$PL/scripts/pyrun.sh" scripts/baton-guard.py 2>&1 | tr -d '\r')
}
O=$(guard "python3 $(cygpath -m "$PL/scripts/baton.py") sign --by owner --seal $SEAL kit:soul-line")
eq "$(dec "$O")" deny "[N] the owner hook on sign --by owner with no Claude Code above it: deny"
has "$(why "$O")" "no Claude Code process above the hook" "[N] …because no Claude Code process is above the hook, read from Windows' process table"
eq "$(ls "$ST/asked" 2>/dev/null | wc -l | tr -d ' ')" 0 "[N] …and no owner record is written"

echo "== [HOST] the shared table of who may answer the owner's dialog =="
# hrow <mode> — owner_hosts' runner: under the row's HOST and HOST_ENV, the hook's decision on the literal sign command of a
# rehearsed file baton, then the sign's rc after an ask (run under the same host, as the Bash tool runs it), or the deny's reason
hrow() {
  local st w seal cmd pl d
  st=$(fresh); w=$(fresh); cp "$SRC_ROOT/tests/fixtures/baton-positional.sh" "$w/act.sh"
  seal=$( (cd "$w" && env "${HOST_ENV[@]}" XDG_STATE_HOME="$(win "$st")" python3 "$(win "$C/scripts/baton.py")" rehearse \
          "$(wm "$w/act.sh")" "$(wm "$w/out.txt")" hello) 2>/dev/null | tr -d '\r' | sed -n 's/^seal \([^ ]*\) .*/\1/p')
  cmd="python3 $(wm "$C/scripts/baton.py") sign --by owner --seal ${seal:-none} $(wm "$w/act.sh") $(wm "$w/out.txt") hello"
  pl=$(python3 -c 'import json, sys
print(json.dumps({"session_id": "s-owner", "permission_mode": sys.argv[1], "cwd": sys.argv[2], "hook_event_name": "PreToolUse",
                  "tool_name": "Bash", "tool_input": {"command": sys.argv[3]}}))' "$1" "$(win "$w")" "$cmd")
  d=$(printf '%s' "$pl" | (cd "$w" && env "${HOST_ENV[@]}" XDG_STATE_HOME="$(win "$st")" ${HOST[@]+"${HOST[@]}"} \
        python3 "$(win "$C/scripts/baton-guard.py")") 2>/dev/null | tr -d '\r')
  if [ "$(dec "$d")" = ask ]; then
    # shellcheck disable=SC2086
    (cd "$w" && env "${HOST_ENV[@]}" XDG_STATE_HOME="$(win "$st")" CLAUDE_CODE_SESSION_ID=s-owner ${HOST[@]+"${HOST[@]}"} $cmd) \
      > /dev/null 2>&1
    echo "ask/$?"
  else
    printf 'deny\n%s\n' "$(why "$d")"
  fi
}
owner_hosts "$(fresh)" hrow eq has
HOST=(); HOST_ENV=()
summary
