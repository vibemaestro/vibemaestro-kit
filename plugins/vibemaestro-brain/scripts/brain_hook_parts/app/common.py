"""What the handlers share: the hook's answer, the store, the session's folder, a command's words, an ask's marker."""
import contextlib
import hashlib
import json
import os
import re
import shlex
import sys

from brain_hook_parts.domain.shell import LEAD

# Set by brain_hook.py when it loads: the names kept there that these read.
pending_dir = None
store = None


def worker():
    """A worker session: VIBEMAESTRO_ROLE exactly `worker`, or INTENT_SLUG and SEAT both set (brain_store.worker)."""
    return os.environ.get("VIBEMAESTRO_ROLE") == "worker" or bool(os.environ.get("INTENT_SLUG") and os.environ.get("SEAT"))


def off():
    """BRAIN_OFF, or a worker session."""
    return os.environ.get("BRAIN_OFF", "") not in ("", "0") or worker()


def hooks_off(inp):
    """The sdlc config turns hooks off for this session: `hooks: "off"` in a folder from the session's folder up to the top of its
    git history, decided as sdlc's own update reminder decides it, with sdlc's reader (sdlc_config, found as brain finds sdlc's
    files: brain depends on sdlc). sdlc not found, or any error reading: not off, so brain runs as before."""
    try:
        import importlib.util
        f = store().sdlc_file(os.path.join("scripts", "sdlc_config.py"))
        if not f:
            return False
        spec = importlib.util.spec_from_file_location("vibemaestro_sdlc_config", f)
        c = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(c)
        start = os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or cwd_of(inp))
        top = c.repo_root(start)
        return bool(c.hooks_off_at(top) or c.off_below(start, top) is not None)
    except Exception:  # noqa: BLE001 — an unreadable config never silences the brain
        return False


def emit(event, **fields):
    """One JSON line, UTF-8 whatever the locale (a non-UTF-8 stdout would lose the dialog line's `·`, round 1)."""
    out = json.dumps({"hookSpecificOutput": dict(fields, hookEventName=event)}, ensure_ascii=False) + "\n"
    sys.stdout.flush()
    sys.stdout.buffer.write(out.encode("utf-8"))
    sys.stdout.buffer.flush()


def decide(decision, reason):
    emit("PreToolUse", permissionDecision=decision, permissionDecisionReason=reason)


def store_loads():
    """The store can be imported here (False when this Python lacks a module it needs)."""
    try:
        store()
    except ImportError:
        return False
    return True


def state_root_unloaded():
    """brain_store.state_root() without the store: XDG_STATE_HOME, else an absolute HOME, else the account's home (pwd where it
    exists, the user's home folder on Windows)."""
    x, h = os.environ.get("XDG_STATE_HOME", ""), os.environ.get("HOME", "")
    if not os.path.isabs(h):
        try:
            import pwd
            h = pwd.getpwuid(os.getuid()).pw_dir
        except (ImportError, KeyError, AttributeError):
            h = os.path.expanduser("~")
    base = x if os.path.isabs(x) else os.path.join(h, ".local", "state")
    r = os.path.join(base, "vibemaestro", "brain")
    return r.replace("/", "\\") if os.name == "nt" else r    # the store's one spelling on Windows


def has_state(d):
    return os.path.isfile(os.path.join(d, "hot.jsonl"))


def episode(d, inp, kind, **fields):
    """Append one line to episodes.jsonl (append-only, 0600, one write per line)."""
    store().episode_line(d, inp.get("session_id"), kind, **fields)


class NoDirectory(Exception):
    """The hook has no directory to resolve a project from (the shell's was deleted, and the input names no other): silent."""


def cwd_of(inp):
    c = inp.get("cwd")
    if isinstance(c, str) and os.path.isabs(c) and os.path.isdir(c):
        return c
    try:
        return os.getcwd()
    except OSError:
        raise NoDirectory()


def unwritten(s, sid, d):
    """After a failed write of the session's record: what `brain` run from Bash will use now. A record naming another brain
    is removed (best effort), so it cannot send the CLI there; one naming this brain (a sibling worktree) is kept."""
    try:
        left = s.read_session(sid)
    except s.Refused:
        return ""                                   # the CLI refuses a damaged record itself, naming it
    if left and s.same_path(left["state"], d):
        return ""
    if left:
        s.drop_session(sid)
        try:
            left = s.read_session(sid)
        except s.Refused:
            return ""
    if left:
        return "; it still names %s, which `brain` run from Bash would use" % s.printable(left["project"])
    return "; `brain` run from Bash follows the shell's directory until a hook writes it"


def words(text):
    try:
        return shlex.split(text)
    except ValueError:
        return None


def lead_words(text, k=3):
    """The first `k` words of `text`, read as shlex reads them up to a quote left open: enough for `owner_tokens` to tell a
    brain call from a command that only mentions the words further on."""
    lex = shlex.shlex(text, posix=True)
    lex.whitespace_split, lex.commenters = True, ""
    out = []
    with contextlib.suppress(ValueError):
        while len(out) < k:
            w = lex.get_token()
            if w is None:
                break
            out.append(w)
    return out


def is_brain(w):
    return os.path.basename(w) in ("brain", "brain.py")


def owner_tokens(ws):
    """The tokens after `owner` when `ws` is owner-shaped, else None: the command starts with the brain word (or a python
    interpreter running brain.py) and `owner` follows it, as the CLI needs. `brain op … --text owner add` is not owner-shaped
    (round 1); neither is `echo brain owner …` nor `X=1 brain owner …`, which would show a dialog for a command that does not
    write what it shows (round 2): those run the CLI without a record, so it refuses."""
    i = 1 if ws[:1] and re.match(r"python[0-9.]*$", os.path.basename(ws[0])) else 0
    if i and os.path.basename(ws[1] if ws[1:] else "") != "brain.py":
        return None                                 # python runs brain.py, never the sh wrapper scripts/brain (round 3)
    if ws[:1] and os.path.basename(ws[0]) == "sh":
        if os.path.basename(ws[1] if ws[1:] else "") != "brain":
            return None                             # sh runs the wrapper scripts/brain, never brain.py
        i = 1
    if ws[i:i + 1] and is_brain(ws[i]) and ws[i + 1:i + 2] == ["owner"]:
        return ws[i + 2:]
    return None


def owner_call(ws):
    """(the tokens after `owner`, prefixed) when `ws` is owner-shaped, alone (prefixed False) or after words that only start it
    (`X=1`, `env`, `command`, `exec`, a shell keyword, their options: LEAD), else (None, False). A prefixed call is never asked:
    the dialog would show a command other than the one that runs."""
    toks = owner_tokens(ws)
    if toks is not None:
        return toks, False
    i = next((k for k, w in enumerate(ws) if not (w in LEAD or w.startswith("-") or re.match(r"[A-Za-z_][A-Za-z0-9_]*=", w))),
             len(ws))
    toks = owner_tokens(ws[i:]) if i else None
    return toks, toks is not None


def pending_marker(sid):
    return os.path.join(pending_dir(), hashlib.sha256(sid.encode("utf-8")).hexdigest()[:32])


def clear_pending(s, sid):
    """Void the record a session's last ask left, and its marker: a record serves only the call it was asked for, so the
    session's next Bash call of any shape (an `eval`, a `bash -c`, a symlink to brain) finds none (round 1, residual risk 5)."""
    m = pending_marker(sid)
    try:
        with open(m, encoding="utf-8") as f:
            d = f.read().strip()
    except OSError:
        return
    root = os.path.realpath(s.state_root())
    if os.path.realpath(d).startswith(root + os.sep):
        s.void_records(d, sid)
    with contextlib.suppress(OSError):
        os.unlink(m)


def mark_pending(s, sid, d):
    pd = pending_dir()
    s.ensure_dir(d)
    if not os.path.isdir(pd):
        with contextlib.suppress(FileExistsError):
            os.mkdir(pd, 0o700)
    if s.WINDOWS:                                   # pending/ is the brain's own too: another account's is refused (Windows)
        s.private(pd)
    s._write_file(pending_marker(sid), d + "\n")
