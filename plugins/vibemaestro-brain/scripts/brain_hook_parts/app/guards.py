"""The guards of a Bash call and of an edit, and how `brain owner` is parsed for its dialog."""
import contextlib
import io
import os
import re
import shlex

from brain_hook_parts.domain.constants import TEST_ASK_MODES
from brain_hook_parts.domain.shell import LEAD, command_of, segments
from brain_hook_parts.app.common import cwd_of, decide, is_brain, state_root_unloaded, store_loads, words

# Set by brain_hook.py when it loads: the names kept there that these read.
CMD = None
store = None


def guard_bash(inp):
    if not inp.get("agent_id"):
        return
    cmd = command_of(inp)
    if "brain" not in cmd:
        return
    for text, _ in segments(cmd):
        ws = words(text) or text.split()
        if any(is_brain(w) and ws[i + 1:i + 2] in (["op"], ["import"]) for i, w in enumerate(ws)):
            decide("deny", "brain: hot memory is written by the main session only; report back, and the main session runs "
                           "`brain op` or `brain import`")
            return


def guard_path(inp):
    """A bare `brain` in command position (after `VAR=value` words, shell keywords and command wrappers: LEAD) is denied, naming
    CMD with the same arguments: no plugin puts `brain` on PATH any more, so one that runs is an older copy's. Compatibility for
    sessions that still type it: this hook leaves in the next brain release."""
    cmd = command_of(inp)
    found, swaps = False, []
    for text, _ in segments(cmd, heredoc=True):
        ws = words(text) or text.split()
        i = next((k for k, w in enumerate(ws) if not (w in LEAD or w.startswith("-") or re.match(r"[A-Za-z_][A-Za-z0-9_]*=", w))),
                 len(ws))
        if ws[i:i + 1] != ["brain"]:
            continue
        found = True
        # the word swapped in the command as typed (re-quoting split words would turn $X, > f or * into literal arguments),
        # only where that is sure: the segment's text occurs once, holds one `brain` word, and the swap changed exactly it
        seg = text.strip()
        new = re.sub(r"(?:(?<=^)|(?<=[\s!{(]))brain(?=\s|$)", lambda _: CMD, seg, count=1)
        if (swaps is not None and cmd.count(seg) == 1 and ws.count("brain") == 1
                and words(new) == ws[:i] + shlex.split(CMD) + ws[i + 1:]):
            swaps.append((cmd.find(seg), seg, new))
        else:
            swaps = None
    if not found:
        return
    typed = cmd
    for at, seg, new in sorted(swaps or [], reverse=True):
        typed = typed[:at] + new + typed[at + len(seg):]
    decide("deny", "brain: `brain` is not a command on PATH any more; type `%s` in its place, the rest of the command unchanged%s"
                   % (CMD, ": " + typed if swaps else ""))


def guard_edit(inp):
    ti = inp.get("tool_input")
    if not isinstance(ti, dict):
        return
    p = ti.get("file_path") or ti.get("notebook_path")
    if not isinstance(p, str) or not p:
        return
    sr = store().state_root() if store_loads() else state_root_unloaded()
    full = os.path.realpath(os.path.join(cwd_of(inp), os.path.expanduser(p)))
    for root in {sr, os.path.realpath(sr)}:
        if full == root or full.startswith(root.rstrip(os.sep) + os.sep):
            decide("deny", "brain: the state directory is changed only through `brain op` and `brain owner` (skill brain); "
                           "an edit would break the hash chain and stop all writes")
            return


def ask_modes():
    """The test-only modes guard-owner also asks in: TEST_ASK_MODES named in BRAIN_TEST_ASK_MODES, under BRAIN_TEST=1. The
    record keeps the real mode and the store's dialog modes do not change, so the CLI refuses such a record."""
    if os.environ.get("BRAIN_TEST") != "1":
        return []
    dialog = store().DIALOG_MODES
    return [m for m in os.environ.get("BRAIN_TEST_ASK_MODES", "").split(",") if m in TEST_ASK_MODES and m not in dialog]


def parse_owner(args):
    """(verb, ns) as `brain owner` parses `args`, or raises Refused with the CLI's own message."""
    s = store()
    import brain
    brain.owner_grammar(args)
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(err):   # `--help` prints to stdout (round 1)
            ns = brain.parser().parse_args(["owner"] + brain.owner_argv(args))
    except SystemExit:
        msg = [l for l in err.getvalue().splitlines() if l.startswith("brain: ")]
        raise s.Refused(64, (msg[-1][len("brain: "):] if msg else "brain owner: usage"))
    s.owner_check(ns.verb, ns)
    return ns.verb, ns


def dialog_line(s, ns, st, ops=(), d=None, session=None):
    """The one line of the dialog (brain_store.owner_line, which a batch's dialog repeats per item)."""
    return s.owner_line(ns, st, ops, d, session)
