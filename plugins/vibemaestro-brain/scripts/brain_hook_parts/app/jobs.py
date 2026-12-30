"""The background jobs a prompt starts, the note of a reloaded brain and the update reminder."""
import os
import sys

from brain_hook_parts.domain.shell import command_of, segments
from brain_hook_parts.app.common import episode, has_state, is_brain, words

# Set by brain_hook.py when it loads: the names kept there that these read.
HERE = None
resolve = None
store = None


def close_linked_bg(inp):
    """The background run `prompt` starts: `brain op close-linked` as the writer, its outcome or its refusal one `close-linked`
    episode line. link-close is a machine op: like close-linked by hand, it spends none of the session's retirement budget."""
    import brain_stale
    bg_run(inp, "close-linked", brain_stale.close_linked)


def merge_evidence_bg(inp):
    """The background run `prompt` starts: `brain op merge-evidence` as the writer, its outcome or its refusal one
    `merge-evidence` episode line."""
    import brain_stale
    bg_run(inp, "merge-evidence", brain_stale.merge_evidence)


def bg_run(inp, kind, fn):
    s = store()
    d = resolve(inp, record=False)[1]
    try:
        fields = {"result": s.printable(fn())[:500]}
    except s.Refused as e:
        fields = {"refused": e.rc, "why": s.printable(e.msg)[:300]}
    except Exception as e:  # noqa: BLE001 — a background run has no one to tell but the Episode Log
        fields = {"error": s.printable("%s: %s" % (type(e).__name__, e))[:300]}
        fault_note(e)
    episode(d, inp, kind, hook="UserPromptSubmit", **fields)


def note_format(inp):
    """A `brain` command in a session whose last start ran an older brain: this hook runs this brain, so the session was
    reloaded (/reload-plugins starts no session); log its format once, so doctor stops warning about it. Silent."""
    cmd = command_of(inp)
    sid = inp.get("session_id")
    if not isinstance(sid, str) or not sid or inp.get("agent_id"):
        return
    if not any(is_brain(w) for text, _ in segments(cmd, heredoc=True) for w in (words(text) or text.split())):
        return
    s = store()
    d = resolve(inp, record=False)[1]
    if not has_state(d):
        return
    n = s.session_format(d, sid)
    if n is not None and n < s.FORMAT:
        episode(d, inp, "session-format", format=s.FORMAT)


def fault_note(exc):
    """Leave the clue of an error a brain hook swallowed, with sdlc's kit_fault (never its message), so the next session start can name
    it. No sdlc found, or any error: nothing."""
    import importlib.util
    try:
        import brain_store as s
        f = s.sdlc_file(os.path.join("scripts", "kit_fault.py"))
        if not f:
            return
        if os.path.dirname(f) not in sys.path:
            sys.path.append(os.path.dirname(f))     # kit_fault reads the manifest through its neighbour update_check
        spec = importlib.util.spec_from_file_location("vibemaestro_kit_fault", f)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.note(os.path.dirname(HERE), exc)
    except Exception:  # noqa: BLE001 — the clue is worth less than the hook
        pass


def update_check(inp):
    """sdlc's update reminder for brain (brain depends on sdlc): its root is brain's, so the line, the read and the cache are
    brain's own. No sdlc found: nothing."""
    import importlib.util
    import brain_store as s
    f = s.sdlc_file(os.path.join("scripts", "update_check.py"))
    if not f:
        return
    try:
        spec = importlib.util.spec_from_file_location("vibemaestro_update_check", f)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.session_start(os.path.dirname(HERE))
    except Exception as e:  # noqa: BLE001 — the reminder is silent on any error, as in sdlc's own entry
        fault_note(e)
