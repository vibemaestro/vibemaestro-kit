#!/usr/bin/env python3
"""Whose fault is an error: the kit's, or not? And the clue a hook leaves when it swallows an error of its own (skill kit-feedback).

`judge(text, root)` reads an error text the session saw or the person pasted. A fault of the kit has a mark,
`<sdlc|brain>/<file>[:<function>]:<kind>`: no version, line number, path or message, so the same fault has the same mark on every
machine and in every release.
`note(root, exc)` is called by a hook's last `except`, for either plugin (`root`: that plugin). It keeps the mark, the version, the line
in the kit's own file and the time, never the error's message (it may quote the person's file or command), and answers one line that
names the mark. The next session start reads it once per version (`untold`).
Both say nothing for an error that is the machine's (no permission, a full disk, no network, a missing program), and `note` also in a
private install (no public repository in the manifest: nowhere to report to) and in a worker session. Never raises. Standard library only."""
import json
import os
import re
import sys
import time

sys.dont_write_bytecode = True

NOTED = "kit fault noted: "
KEEP = 20                                   # clues kept, newest first
READ_MAX = 256 * 1024                       # characters of an error text read, from its end: a traceback ends with the error
LINE_MAX = 2000                             # characters of a line read: the patterns below may look at a line more than once
MACHINE = ("PermissionError", "ConnectionError", "ConnectionRefusedError", "ConnectionResetError", "ConnectionAbortedError", "TimeoutError",
           "URLError", "HTTPError", "gaierror", "SSLError", "SSLCertVerificationError", "MemoryError", "KeyboardInterrupt", "BrokenPipeError",
           "RemoteDisconnected", "timeout", "SSLEOFError", "SSLZeroReturnError")
NO_CLUE = ("JSONDecodeError", "UnicodeDecodeError", "SystemExit")     # what a hook was given to read was broken, not the hook
MACHINE_WORDS = re.compile(r"No space left on device|Read-only file system|Disk quota exceeded|Input/output error|Too many open files|disk is full|\[WinError 112\]|\[Errno (?:5|24|28|30|101|110|111|113|122)\]"
                           r"|\[WinError 2\][^'\"\n]*$"          # Windows names no file when it is a program that is missing
                           r"|(?:No such file or directory|cannot find the file specified)[^\n]*['\"](?:git|gh|bash|sh|python3?|claude)(?:\.exe)?['\"]")
MACHINE_ERRNO = (5, 24, 28, 30, 101, 110, 111, 113, 122)        # EIO, EMFILE, ENOSPC, EROFS, no network, EDQUOT
PLUGIN_AT = re.compile(r"vibemaestro-(sdlc|brain)/(?:(?:\d[\w.+-]*|unknown|[0-9a-f]{7,40})/)?((?:scripts|gates|hooks|batons|skills|templates)/[\w./-]*\w)", re.A)
INSTALLED = re.compile(r"/plugins/(?:cache|synced|marketplaces)/(?:[^/\n]+/)*$")
FRAME = re.compile(r'^[ \t]*File "([^"\n]+)", line \d+(?:, in ([\w<>.]+))?', re.M)
LAST = re.compile(r"^[A-Za-z_][\w.]*(?=:|$)")
KIND = re.compile(r"\w{0,50}(?:Error|Exception|Interrupt|Exit|Expired|Warning|StopIteration)", re.A)
STDLIB = re.compile(r"^<|/lib(?:64)?/python3[^/]*/(?!site-packages|dist-packages)|^[A-Z]:/(?:.*/)?Lib/(?!site-packages)", re.I)
SHELL = re.compile(r"^(?P<path>[^\n]*?\.(?:sh|py)): (?:line )?\d+: [^\n]*(?:syntax error|unexpected end of file|unterminated)", re.M | re.I)
SAID = ((re.compile(r"^brain: internal error: (\w+)", re.M), "brain/scripts/brain.py"),
        (re.compile(r"^brain hook [\w-]+: (\w+): ", re.M), "brain/scripts/brain_hook.py"),
        (re.compile(r"internal error in the hook \((\w+)\)"), "sdlc/scripts/vsdlc.py"),
        (re.compile(r"could not load the plugin's hook code \((\w+)"), "sdlc/scripts/vsdlc.py"),
        (re.compile(r"current-state index could not be injected \((\w+)\)"), "sdlc/scripts/vsdlc.py"),
        (re.compile(r"rule packs were not all read \(internal error (\w+)\)"), "sdlc/scripts/rule_packs.py"),
        (re.compile(r"(?:the card could not be computed|extensions could not be read) \((\w+)\): brain doctor"), "brain/scripts/brain_hook.py"),
        (re.compile(r"brain: the due backup was not started: (\w+)"), "brain/scripts/brain_hook.py"),
        (re.compile(r"last quiet save of this folder did not happen: an internal error \((\w+)\)"), "sdlc/scripts/quiet_save.py"),
        (re.compile(r"^(?:baton-guard|settings-guard): (\w+(?:Error|Exception)): ", re.M), "sdlc/hooks/hooks.json"))
MARK = re.compile(r"(?:sdlc|brain)/[\w./-]{1,100}(?::[\w<>-]{1,60}){1,2}", re.A)


def kit_file(path, root):
    """`<sdlc|brain>/<file in the plugin>` when `path` lies in an installed copy of the kit (Claude Code's plugin folders, the copy at
    `root` or the one beside it), else None: a folder of the person's that only has the kit's name is theirs."""
    p = path.replace("\\", "/")
    beside = os.path.dirname(os.path.abspath(root)).replace("\\", "/") + "/"
    own = os.path.abspath(root).replace("\\", "/") + "/"
    if p.startswith(own):
        plugin = "brain" if "vibemaestro-brain" in own else "sdlc"
        return "%s/%s" % (plugin, p[len(own):])
    m = PLUGIN_AT.search(p)
    if m and (INSTALLED.search(p[:m.start()]) or p[:m.start()] == beside):
        return "%s/%s" % m.groups()
    return None


def _word(s):
    return re.sub(r"[^\w<>]", "", s, flags=re.A)[:60]


def _kind(s):
    """The error's type, or `error` for a word that is not shaped like one: it may be the person's."""
    s = s.rsplit(".", 1)[-1]
    return s if s in MACHINE or KIND.fullmatch(s) else "error"


def judge(text, root, noted=()):
    """(verdict, why, mark) of an error text: `kit` with its mark, `not-kit`, or `unsure`. `noted`: the marks this machine's hooks left."""
    text = "\n".join(ln[:LINE_MAX] for ln in text[-READ_MAX:].replace("\r\n", "\n").replace("\r", "\n").split("\n"))
    for m in re.finditer(re.escape(NOTED) + r"(\S+)", text):
        if m.group(1) in noted:
            return "kit", "a hook of the kit failed and left this clue", m.group(1)
    at = text.rfind("Traceback (most recent call last)")
    tail = text[at:] if at >= 0 else text
    before = text[text.rfind("\n", 0, at) + 1:at] if at > 0 else ""
    if before:                                      # pasted with an indent, a list sign, as a quotation: each line loses that much
        lines = tail.split("\n")
        cut = [ln[len(before):] if ln.startswith(before) or not ln[:len(before)].strip() else ln for ln in lines]
        tail = "\n".join(cut) if cut[1:] and cut[1].startswith("  File ") else tail
    found = list(FRAME.finditer(tail))
    frames = [m.groups("") for m in found]
    if frames:                                      # the error is the first line after the last frame that is not indented; what follows is not of it
        said = next((ln for ln in tail[found[-1].end():].split("\n")[1:] if ln.strip() and not ln[0].isspace()), "")
        if not LAST.match(said):
            return "unsure", "the end of this error is missing: ask for the lines after it", None
        m = LAST.match(said)
        kind = _kind(m.group()) if m else "error"
        while len(frames) > 1 and STDLIB.search(frames[-1][0].replace("\\", "/")):
            frames.pop()                            # the standard library was called by the frame above it
        f = kit_file(frames[-1][0], root)
        if not f:
            return "not-kit", "the program that failed is not a file of the kit", None
        if kind in MACHINE or MACHINE_WORDS.search(said):
            return "not-kit", "the kit met a limit of this machine (%s): permission, disk, network or a missing program" % kind, None
        return "kit", "a file of the kit failed", ":".join(filter(None, (f, _word(frames[-1][1]), _word(kind))))
    for m in SHELL.finditer(text):
        path = m.group("path")
        f = kit_file(path[path.rfind(" /") + 1:] if " /" in path and not kit_file(path, root) else path, root)
        if f:
            return "kit", "a script of the kit cannot be read by the shell", f + ":shell-syntax"
    for rx, f in SAID:
        m = rx.search(text)
        if m:
            if m.group(1) in MACHINE or MACHINE_WORDS.search(text):
                return "not-kit", "the kit met a limit of this machine (%s)" % m.group(1), None
            return "kit", "the kit reports an internal error of its own", "%s:%s" % (f, _kind(m.group(1)))
    if SHELL.search(text) or re.search(r"\b\w+(?:Error|Exception)\b", text):
        return "not-kit", "the error names no file of the kit", None
    return "unsure", "no failure of a program in this text; a refusal of the kit says itself what to change", None


# ── the clue a hook leaves ──────────────────────────────────────────────────────────────────────────────────────────────
def notes_path():
    x = os.environ.get("XDG_STATE_HOME", "")
    base = x if x and os.path.isabs(x) else os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "vibemaestro", "kit-feedback", "faults.json")


def read_notes():
    """{mark: {version, line, at, told}}: what is not of that shape is dropped."""
    try:
        with open(notes_path(), encoding="utf-8") as f:
            d = json.loads(f.read(64 * 1024))
        return {k: v for k, v in d.items() if MARK.fullmatch(k) and isinstance(v, dict) and isinstance(v.get("at"), int)}
    except (OSError, ValueError, AttributeError):
        return {}


def _write_notes(d):
    p = notes_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if os.path.isdir(p):
        return
    tmp = "%s.%d" % (p, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(d.items(), key=lambda kv: -kv[1]["at"])[:KEEP]), f)
    try:
        os.replace(tmp, p)
    except OSError:
        os.unlink(tmp)
        raise


def mark_of(root, exc):
    """(mark, line) of an exception from the deepest frame that is a file of the plugin at `root`; its message is not read."""
    plugin = "brain" if "vibemaestro-brain" in os.path.abspath(root) else "sdlc"
    at, tb = None, exc.__traceback__
    while tb:
        f = kit_file(tb.tb_frame.f_code.co_filename, root)
        if f:
            at = (f, _word(tb.tb_frame.f_code.co_name), tb.tb_lineno)
        tb = tb.tb_next
    if isinstance(exc, SyntaxError) and exc.filename and kit_file(exc.filename, root):
        at = (kit_file(exc.filename, root), "", exc.lineno)
    f, func, line = at or (plugin + "/hooks/hooks.json", "", 0)
    return ":".join(filter(None, (f, func, _kind(type(exc).__name__)))), line


def note(root, exc, told=False):
    """Keep the clue of an error a hook swallowed; the line that names it, or ''. `told`: the hook says that line itself."""
    try:
        import update_check as U
        kind = type(exc).__name__
        if kind in MACHINE or kind in NO_CLUE or getattr(exc, "errno", None) in MACHINE_ERRNO or MACHINE_WORDS.search(str(exc).split("\n")[0]) or U.worker():
            return ""
        m = U.manifest(root)
        if m is None:
            return ""
        mark, line = mark_of(root, exc)
        d = read_notes()
        if d.get(mark, {}).get("version") != m[1]:
            d[mark] = {"version": m[1], "line": line, "at": int(time.time()), "told": told}
            _write_notes(d)
        return NOTED + mark
    except BaseException:                           # noqa: BLE001 — the clue is worth less than the hook that leaves it
        return ""


def untold():
    """The clues no session start has said yet; they count as said from here on."""
    try:
        d = read_notes()
        new = [k for k, v in d.items() if v.get("told") is not True]
        if new:
            for k in new:
                d[k]["told"] = True
            _write_notes(d)
        return new
    except Exception:                               # noqa: BLE001
        return []
