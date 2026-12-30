#!/usr/bin/env python3
"""vibemaestro-brain hooks: one entry for every event, `brain_hook.py <event>` with the hook JSON on stdin.

    session-start  string 1: the head line, the precedence line, the line naming the command that runs this brain (CMD), the
                   configuration line, the review card (at
                   SessionStart:compact only), the left brain's first string (goals, pins with their quotes, windows) and the
                   Shelf index through additionalContext (≤ 9,500 UTF-16 units); log the episode; start a due backup in the
                   background (`brain backup --if-due`, never waited on); mark an
                   item whose anchor names a closed issue or merged PR, and in the writer's session close an item whose
                   `closes` anchors are all done (brain_stale.py). It renders every other string in the same pass and hands
                   each over in a file of `starts/` (Claude Code runs a plugin's commands of one event in parallel); the
                   command that prints one deletes its file, so a hand-over is used once
    session-start-2 … session-start-14
                   strings 2 to 14 (the rest of the left brain, then the right brain: Focus, Requests, Now, Sessions, the
                   owner queue, Next, Traps, Done, Facts), ≤ 9,500 units each: what session-start handed over for this
                   SessionStart, else, after
                   START_WAIT, that string rendered here from the log without lookups; nothing when there is no such string,
                   or it is the right brain's, which is empty and has no note
    pre-compact    log the trigger and the context size (S1) from the transcript's tail; add the calls since the saved
                   byte offset to the session's running cost sums (B1.3); start a due backup in the background; never blocks
    post-compact   save compact_summary (0600, never injected) and log the loss score
    session-end    delete this session's "asked" records; in the writer's session, free its seat (`signal writer-end` in the log:
                   the next session's first write or claim takes it with no take-over); append the `cost` line from the saved
                   sums (B1.3); log the end (no transcript read: a 1.5-second budget)
    guard-bash     deny `brain op` and `brain import` from a subagent (agent_id present)
    guard-edit     deny Edit/Write/NotebookEdit under the brain state root
    guard-owner    on an owner-shaped Bash command: ask with the one-line dialog (an import: one dialog, a line per owner item
                   of the bundle, its text's hash kept in the record) and write the "asked" record in a dialog mode, bound to
                   the Claude Code process above and the hook's own start; deny otherwise (owner-confirmation spec), and in a
                   worker session, where it runs before BRAIN_OFF and `hooks: off`
    prompt         UserPromptSubmit, in the writer's session, when gh is on PATH: at most every 10 minutes each, start
                   `close-linked-bg` (a live item names a `closes` anchor) and `merge-evidence-bg` (the merge guard's log
                   exists, or it never ran) in the background; never waits
    close-linked-bg  that run: `brain op close-linked` as the writer, its outcome or refusal one episode line
    merge-evidence-bg  `brain op merge-evidence` the same way
    guard-path     on a bare `brain` command (hooks.json's `if`): denied, naming CMD with the same arguments; no plugin puts
                   `brain` on PATH any more, so one that runs is an older copy's (compatibility: leaves in the next brain release)
    note-format    on a `brain` command (hooks.json's `if`): a session whose last start ran an older brain was reloaded
                   (/reload-plugins), since this hook runs this one: log `session-format` once, so doctor stops warning
    update-check   the update reminder: vibemaestro-sdlc's scripts/update_check.py run with brain's own root and data
                   (one `systemMessage` line when a newer public brain exists); silent when sdlc is not found

Every event is silent under BRAIN_OFF, in a worker session (VIBEMAESTRO_ROLE=worker, or INTENT_SLUG and SEAT) and in a folder where
the sdlc config sets `hooks: off` (hooks_off, sdlc_config's own reader); every
event but guard-owner and
session-end is silent in a project with no hot memory. A plugin that extends the brain adds lines to string 1 (brain_ext,
imported only when one is found). Fail-open: an error is one line on stderr and rc 0. A guard denies or
asks only on a positive match; a guard-owner that fails writes no record (or voids the one it wrote), so the CLI refuses.
Standard library only, Python 3.8.
"""
import os
import sys


def state_root():
    """brain_store.state_root() without its imports (tests/test-brain-hooks.sh [R] holds the two equal)."""
    x = os.environ.get("XDG_STATE_HOME", "")
    if not os.path.isabs(x):
        h = os.environ.get("HOME", "")
        if not os.path.isabs(h):                    # rare: the store's own answer (the password database)
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import brain_store
            return brain_store.state_root()
        x = os.path.join(h, ".local", "state")
    r = os.path.join(x, "vibemaestro", "brain")
    return r.replace("/", "\\") if os.name == "nt" else r    # the store's one spelling on Windows


def pending_dir():
    """`<state root>/pending/`: one marker per session whose "asked" record waits for the very call it was asked for."""
    return os.path.join(state_root(), "pending")


SWEEP_AGE = 1200        # seconds: a marker older than twice a record's life (brain_store.RECORD_MAX_AGE) is a crashed session's


# guard-owner runs on every Bash call: the common "not mine" case is decided from the raw input before the imports below,
# which cost about 15 ms of a guard's 22 (measured with `python3 -X importtime`). A missed match fails safe: guard-owner writes
# no record, so the CLI refuses; guard-bash is a slip guard. While any session has a pending record, guard-owner takes the
# full path on every call, so the next Bash call of that session voids it (round 1).
_FAST = {"guard-owner": (b"brain", b"owner"), "guard-bash": (b"brain", b"agent_id")}
_RAW = None
if __name__ == "__main__" and sys.argv[1:2] and sys.argv[1] in _FAST:
    _RAW = sys.stdin.buffer.read()
    if not all(w in _RAW for w in _FAST[sys.argv[1]]):
        waiting = False
        if sys.argv[1] == "guard-owner":
            import stat as _stat
            import time as _time
            try:
                _names = os.listdir(pending_dir())
            except FileNotFoundError:
                _names = []
            except OSError:
                _names, waiting = [], True
            for _m in _names:                                  # any doubt takes the full path, never the fast one
                _p = os.path.join(pending_dir(), _m)
                try:
                    _st = os.lstat(_p)
                    _age = _time.time() - _st.st_mtime
                    if not _stat.S_ISREG(_st.st_mode):
                        continue                               # never a marker (mark_pending writes regular files)
                    if -SWEEP_AGE < _age < SWEEP_AGE:
                        waiting = True
                    else:
                        os.unlink(_p)
                except OSError:
                    waiting = True
        if not waiting:
            sys.exit(0)

import contextlib  # noqa: E402
import glob  # noqa: E402
import hashlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import shlex  # noqa: E402
import subprocess  # noqa: E402
import time  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
# the command that runs this, the installed, brain: by its path, through sh (no bin/ on PATH, no execute bit needed)
CMD = "/bin/sh " + shlex.quote(os.path.join(HERE, "brain").replace(os.sep, "/"))
sys.path.insert(0, HERE)

STRINGS = 14                            # SessionStart string commands in hooks.json: brain_store.SLOTS (test-brain-layers.sh [e] holds them equal)
START_WAIT = 6.0                        # seconds strings 2 and 3 wait for string 1's hand-over (worst case: 4 s of waits, then its work)
# seconds between the starts of the commands of one SessionStart, at most (measured: 2 ms; Windows starts the 14 Pythons over
# about 4 s on a CI runner, so a later string missed its hand-over and waited START_WAIT)
SIBLINGS = 5.0 if os.name == "nt" else 1.0
T_START = time.time()                   # this process's start: the commands of one SessionStart start together
SLOT_EVENTS = {"session-start-%d" % n: n for n in range(2, STRINGS + 1)}
from brain_hook_parts.domain.constants import (  # noqa: E402,F401
    SHELF_MAX, SHELF_LINE, PLUGIN_LINE, TAIL_BYTES, SUMMARIES_KEPT, TEST_ASK_MODES, LITERAL)
from brain_hook_parts.app.common import off, worker, hooks_off, emit, decide  # noqa: E402,F401


def store():
    import brain_store
    return brain_store


from brain_hook_parts.domain.constants import NO_STORE, NO_STORE_DENY  # noqa: E402,F401
from brain_hook_parts.app.common import (  # noqa: E402,F401
    store_loads, state_root_unloaded, has_state, episode, NoDirectory, cwd_of, unwritten)


def resolve(inp, record=True):
    """(project, state directory, the other project a new record replaced or None) of this session, never of the shell's
    directory while the session is known: CLAUDE_PROJECT_DIR (the directory the session started in; the input's `cwd` follows
    every `cd`), recorded under the session id for the CLI (unless `record` is false); else the session's record; else the
    input's cwd. A record that cannot be trusted raises, so the hook does nothing rather than act on another project."""
    s = store()
    sid = inp.get("session_id")
    sid = sid if isinstance(sid, str) and sid else ""
    env = os.environ.get("CLAUDE_PROJECT_DIR", "")
    if os.path.isabs(env) and os.path.isdir(env):
        d, old = s.state_dir(env), None
        try:
            old = s.record_session(sid, env, d) if sid and record else None
        except (OSError, s.Refused) as e:           # the record serves the CLI; this hook still has its project
            sys.stderr.write("brain: the session's project record was not written: %s%s\n"
                             % (s.printable(e.msg) if isinstance(e, s.Refused) else e.__class__.__name__, unwritten(s, sid, d)))
        if old:
            sys.stderr.write("brain: this session's project was %s; it is now %s (CLAUDE_PROJECT_DIR)\n"
                             % (s.printable(old), s.printable(env)))
        return env, d, old
    b = s.read_session(sid) if sid else None
    if b:
        return b["project"], b["state"], None
    c = cwd_of(inp)
    return c, s.state_dir(c), None


# --- shell words --------------------------------------------------------------------------------------------------------------

from brain_hook_parts.domain.shell import segments, here_delim, skip_bodies  # noqa: E402,F401
from brain_hook_parts.app.common import words, lead_words, is_brain, owner_tokens, owner_call  # noqa: E402,F401


# --- SessionStart -------------------------------------------------------------------------------------------------------------

from brain_hook_parts.app.start import (  # noqa: E402,F401
    frontmatter, skills, enabled_plugins, shelf_index, units, cut, sources_ok, read_state, start_file)


def hand_over(s, d, sid, hand):
    """Write one hand-over file per string 2 … STRINGS (0600, atomic; an empty text when there is no such string to print);
    old ones of other sessions are swept. Never raises: the other commands then render their own strings."""
    try:
        sd = os.path.join(d, "starts")
        if not os.path.isdir(sd):
            with contextlib.suppress(FileExistsError):
                os.mkdir(sd, 0o700)
        for n in SLOT_EVENTS.values():
            one = {k: v for k, v in hand.items() if k != "strings"}
            s._write_file(start_file(d, sid, n), s.dumps(dict(one, part=n, text=hand["strings"].get(n, ""))) + "\n")
        for name in os.listdir(sd):
            with contextlib.suppress(OSError):
                q = os.path.join(sd, name)
                if time.time() - os.lstat(q).st_mtime > 86400:
                    os.unlink(q)
    except OSError as e:
        sys.stderr.write("brain: strings 2 to %d were not handed over: %s\n" % (STRINGS, e.__class__.__name__))


def review_card(s, st, d, did, ops, extra=(), sid=None):
    """The review card for string 1 after a compaction, the extensions' lines (`extra`) after brain's own; an error costs the
    card's lines, never the string. Its ledger lines read the ops the state was read with (an auto-close since only closed
    items, which the ledger lines do not name); its loss score is this session's compaction's (`last_loss`)."""
    try:
        own = s.card_lines(st, time.time(), did.get("stale") or (), s.last_loss(d, sid), ops=ops, d=d)
        return s.card_text(own + ([s.EXT_NOTE] + list(extra) if extra else []))
    except Exception as e:  # noqa: BLE001 — string 1 carries the left brain: a card must not take it down
        _jobs.fault_note(e)
        return s.card_text(["the card could not be computed (%s): brain doctor" % e.__class__.__name__])


def ext_lines(s, d, st, ops, source, sid, project, closed=False):
    """String 1's lines from the plugins that extend the brain: [] and no import when no plugin ships the marker; an error
    costs the lines, never the string. After an auto-close (`closed`) the state and its ops are read again, together."""
    if not s.extension_roots(project):
        return []
    try:
        if closed and source == "compact":
            st, ops = read_state(s, d)
        import brain_ext
        return brain_ext.start_lines(d, st, ops if source == "compact" else None, source, source == "compact", session=sid,
                                     project=project)
    except Exception as e:  # noqa: BLE001 — string 1 carries the left brain: an extension must not take it down
        _jobs.fault_note(e)
        return ["extensions could not be read (%s): brain doctor" % e.__class__.__name__]


from brain_hook_parts.app.start import run_line  # noqa: E402,F401


def session_start(inp):
    if not store_loads():
        emit("SessionStart", additionalContext=NO_STORE)
        return
    s = store()
    project, d, rebound = resolve(inp)
    if not has_state(d):
        return
    source = str(inp.get("source") or "startup")
    if not sources_ok(source):
        return
    sid = inp.get("session_id")
    sid = sid if isinstance(sid, str) else ""
    head_line = ("# vibemaestro-brain — re-injected at SessionStart:%s; change it only with `brain op` / `brain owner` "
                 "(skill brain)\n" % s.clean_line(source[:20]))
    hand = {"session": sid, "source": source, "t": T_START, "strings": {}}
    handed = []
    for n in SLOT_EVENTS.values() if sid else ():  # an earlier SessionStart's leftovers: never this one's strings
        with contextlib.suppress(OSError):
            os.unlink(start_file(d, sid, n))
    s.use_project(project)                          # its .vibemaestro/brain.json
    try:
        try:
            st, ops = read_state(s, d)
            strings = s.render_strings(st, limit=s.SLOTS)
        except s.Refused as e:
            hand["error"] = "refused"               # the other strings read the log themselves, and stay silent if it refuses them too
            warn = "brain: hot memory was not injected: %s; run `brain doctor`" % s.printable(e.msg)
            emit("SessionStart", additionalContext=warn)
            sys.stderr.write(warn + "\n")
            return
        import brain_stale
        strings, stale, did, st = brain_stale.annotate(strings, st, d, sid or None, ops)
        cfg = s.config_line()
        two = s.before_git(s.project_dir(project))
        if two and not s.same_path(two, d):
            two = ("brain: this folder holds a second brain store from before it became a Git repository, at %s; it is kept "
                   "as it was, not read and not merged: tell the person" % s.printable(two))
            cfg = two + ("\n" + cfg if cfg else "")
            sys.stderr.write(two + "\n")
        right = not s.half_empty(st, "right")      # the right brain's strings print when it holds anything, or with a note
        more = {i + 1: cut(text, s.STRING_MAX) if half == "left" or right or i in did["noted"] else ("", 0)
                for i, (half, text) in enumerate(strings) if i}
        hand["strings"] = {n: more[n][0] for n in more}
        if sid:                                     # handed over before any extension is called: the others never wait on it
            hand_over(s, d, sid, hand)
            handed.append(True)
        ext = ext_lines(s, d, st, ops, source, sid, project, closed=bool(did["closed"]))
        card = (review_card(s, st, d, did, ops, ext, sid) if source == "compact" else
                s.card_text(ext, s.EXT_TITLE) if ext else "")       # no card: the extensions' lines take its room
        block, gone = cut(head_line + s.PRECEDENCE + "\n" + (cfg + "\n" if cfg else "") + card
                          + (did["sweep"] + "\n" if did.get("sweep") else "") + run_line(s) + "\n" + strings[0][1] + "\n"
                          + shelf_index(s, project), s.STRING_MAX)
    except BaseException:
        hand["error"] = "failed"                    # the other commands render their own parts
        raise
    finally:
        if sid and not handed:                      # a hand-over is matched by session: none without an id
            hand_over(s, d, sid, hand)
    emit("SessionStart", additionalContext=block)
    if did["closed"]:
        episode(d, inp, "auto-close", hook="SessionStart", ids=[i for i, _ in did["closed"]],
                anchors=[a["anchor"] for _, an in did["closed"] for a in an])
    fields = {"source": source, "transcript": inp.get("transcript_path"), "injected": len(block), "cut": gone, "stale": stale,
              "format": s.FORMAT, "injected_strings": [len(more[n][0]) for n in sorted(more)],
              "cut_strings": [more[n][1] for n in sorted(more)]}
    fields.update({k: v for k, v in (("closed", len(did["closed"])), ("held", did["held"])) if v})
    if rebound:
        fields["rebound_from"] = rebound
    if source in ("resume", "fork"):
        fields.update({k: inp[k] for k in ("context_tokens", "prompt_cache_likely_expired", "estimated_cache_write_usd")
                       if k in inp})
    episode(d, inp, "session-start", **fields)
    kick_backup(s, d, project)


def taken_over(d, sid, source, n):
    """The hand-over of string `n` string 1's command wrote for this SessionStart (same session and source, started within
    SIBLINGS seconds of this command), waiting up to START_WAIT seconds for it, and deleted once read: an earlier SessionStart's
    was taken by its own command. None when none came."""
    p, end = start_file(d, sid, n), T_START + START_WAIT
    while True:
        try:
            with open(p, encoding="utf-8") as f:
                h = json.loads(f.read())
            t = h.get("t") if isinstance(h, dict) else None
            if (h.get("session") == sid and h.get("source") == source and isinstance(t, (int, float))
                    and not isinstance(t, bool) and abs(t - T_START) <= SIBLINGS and isinstance(h.get("text"), str)):
                with contextlib.suppress(OSError):
                    os.unlink(p)
                return h
        except (OSError, ValueError, AttributeError):
            pass
        if time.time() >= end:
            return None
        time.sleep(0.005 if time.time() < T_START + 0.5 else 0.05)   # string 1 usually hands over within half a second


from brain_hook_parts.app.start import session_part  # noqa: E402,F401


# --- PreCompact, PostCompact, SessionEnd ----------------------------------------------------------------------------------------

from brain_hook_parts.app.compact import last_context, hot_version, pre_compact  # noqa: E402,F401


def kick_backup(s, d, project):
    """A due backup started in the background (`brain backup --if-due`, a session of its own): the hook never waits on it, and
    a failure here costs only that start."""
    try:
        s.backup_kick(d, project)
    except Exception as e:  # noqa: BLE001 — a backup must not take the hook down
        _jobs.fault_note(e)
        sys.stderr.write("brain: the due backup was not started: %s\n" % e.__class__.__name__)


from brain_hook_parts.domain.loss import anchor_found, loss_score  # noqa: E402,F401
from brain_hook_parts.app.compact import tail_lines, post_compact, session_end, cost_line  # noqa: E402,F401


# --- guards ---------------------------------------------------------------------------------------------------------------------

from brain_hook_parts.domain.shell import command_of, LEAD  # noqa: E402,F401
from brain_hook_parts.app.guards import (  # noqa: E402,F401
    guard_bash, guard_path, guard_edit, ask_modes, parse_owner, dialog_line)
from brain_hook_parts.app.common import pending_marker, clear_pending, mark_pending  # noqa: E402,F401
from brain_hook_parts.domain.constants import STAMPS, CLOSE_EVERY  # noqa: E402,F401


def prompt(inp):
    """UserPromptSubmit, in the writer's session only: start each background job of this brain whose last start was at least
    CLOSE_EVERY seconds ago, as a process of its own session, and never wait for it: `close-linked-bg` when a live item names a
    `closes` anchor (a long session closes what merged without a SessionStart), `merge-evidence-bg` when the merge guard's log
    exists or it never ran (the held and hit of what merged). Both need gh. A job's stamp is written before its start, so a run that fails or
    is refused is not started again before CLOSE_EVERY. Silent."""
    sid = inp.get("session_id")
    if not isinstance(sid, str) or not sid or inp.get("agent_id"):
        return
    s = store()
    project, d, _ = resolve(inp, record=False)
    if not has_state(d):
        return
    now = time.time()
    jobs = [j for j in STAMPS if not recent(os.path.join(d, STAMPS[j]), now)]
    if not jobs:
        return
    try:
        _, st = s.load(d)
    except s.Refused:
        return
    if st["writer"] != sid:                         # only the session that holds the claim; another one's prompt leaves no stamp
        return
    import brain_stale
    import shutil
    for j in jobs:
        s._write_file(os.path.join(d, STAMPS[j]), json.dumps({"t": now, "session": sid}) + "\n")
        if shutil.which("gh") is None:
            continue
        if not (brain_stale.linked_items(st) if j == "close-linked" else os.path.isfile(brain_stale.merge_log())
                or not os.path.exists(os.path.join(d, brain_stale.MERGE_FILE))):   # a first run before any merge: from offset 0
            continue
        p = subprocess.Popen([sys.executable, os.path.abspath(__file__), j + "-bg"], cwd=project,
                             env=dict(os.environ, CLAUDE_CODE_SESSION_ID=sid), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
        p.stdin.write(json.dumps(inp).encode("utf-8"))
        p.stdin.close()


def recent(stamp, now):
    """True when the job's stamp file holds a start less than CLOSE_EVERY seconds before `now`."""
    try:
        with open(stamp, encoding="utf-8") as f:
            last = json.loads(f.read()).get("t")
    except (OSError, ValueError, AttributeError):
        return False
    return isinstance(last, (int, float)) and not isinstance(last, bool) and 0 <= now - last < CLOSE_EVERY


from brain_hook_parts.app.jobs import close_linked_bg, merge_evidence_bg, bg_run, note_format  # noqa: E402,F401


def owner_shaped(cmd):
    """True when a segment of `cmd` is an owner call, alone or prefixed (owner_call), its words read up to a quote left open."""
    return "owner" in cmd and "brain" in cmd and any(
        owner_call(words(t) if words(t) is not None else lead_words(t, 8))[0] is not None for t, _ in segments(cmd, heredoc=True))


def guard_worker(inp):
    """guard-owner in a worker session, where every other brain hook is silent (BRAIN_OFF and `hooks: off` too): an owner call
    is denied when it is asked, not only refused by the CLI after it."""
    if owner_shaped(command_of(inp)):
        decide("deny", "brain: a worker session never writes owner items: whoever answers its dialog is not the owner; report "
                       "the owner's words to the session that briefed you")


def guard_owner(inp):
    cmd = command_of(inp)
    if not store_loads():                           # no store to keep a record in: an owner call is refused, never let through
        if owner_shaped(cmd):
            decide("deny", NO_STORE_DENY)
        return
    sid = inp.get("session_id") or ""
    if sid:
        clear_pending(store(), sid)
    if "owner" not in cmd or "brain" not in cmd:
        return
    found, segs = [], segments(cmd, heredoc=True)
    for text, flags in segs:
        ws = words(text)
        if ws is None:
            if owner_call(lead_words(text, 8))[0] is not None:  # a brain call at the start, not the words anywhere
                found.append((None, flags | {"open"}))
            continue
        toks, prefixed = owner_call(ws)
        if toks is not None:
            found.append((toks, flags | ({"prefix"} if prefixed else set())))
    if not found:
        return
    s = store()
    project, d, _ = resolve(inp)                    # the project `brain owner` will write to, whatever the shell's directory
    s.use_project(project)                          # its caps
    mode = str(inp.get("permission_mode") or "unknown")
    log = {"mode": mode}

    def deny(reason, why):
        decide("deny", "brain: " + reason)
        with contextlib.suppress(Exception):
            episode(d, inp, "owner-call", decision="deny", why=why, **log)

    if sid:
        s.void_records(d, sid)                 # every recognised call voids the session's earlier unused records
    if inp.get("agent_id"):
        return deny("owner items come from the main session only; a subagent reports the owner's words back", "subagent")
    if len(found) > 1 or len(segs) > 1 or found[0][0] is None or found[0][1]:
        return deny(LITERAL, "not-literal")         # alone: a `cd x &&` before it would run the CLI in another project
    args = found[0][0]
    try:
        verb, ns = parse_owner(args)
    except s.Refused as e:
        return deny(s.printable(e.msg), "usage")
    log["verb"] = verb
    if not sid:
        return deny("no session id in the hook input; owner items need a Claude Code session", "no-session")
    if mode == "auto":
        why = s.auto_refusal()
        if why:
            return deny(why, "no-dialog")
    elif mode not in ("default", "acceptEdits") and mode not in ask_modes():
        return deny(s.NO_DIALOG, "no-dialog")
    try:
        s.check_config()                            # a config error refuses the write: never ask the owner for it
    except s.Refused as e:
        return deny(s.printable(e.msg), "config")
    try:
        lin = s.lineage()
    except s.Unread as e:
        return deny("a parent process cannot be read (%s), so no process can be bound to the owner's dialog" % s.printable(str(e)),
                    "lineage")
    ci = s.claude_index(lin, os.environ.get("CLAUDE_PID", ""))
    if s.LINEAGE and (ci is None or lin[ci][2] is None or lin[0][2] is None):
        return deny("no Claude Code process above the hook whose start can be read, so no process can be bound to the owner's "
                    "dialog; ask the owner in an interactive Claude Code session", "lineage")
    if s.print_run(lin, ci):
        return deny("a -p run: no one answers its dialog; ask the owner in an interactive Claude Code session", "print")
    ans = s.answerers(s.project_root(project))
    if ans:
        return deny("owner items are refused while something can answer the permission prompt in place of a human: "
                    + s.printable("; ".join(ans)), "answerer")
    plan = None
    try:
        if verb == "import":                        # one dialog for the whole batch, its text bound to the record by its hash
            import brain_transfer                   # only for these two verbs: never on SessionStart's path
            line, plan = brain_transfer.owner_import_ask(d, os.path.join(cwd_of(inp), ns.bundle))
        elif verb == "backup":
            import brain_transfer
            line = brain_transfer.owner_backup_line(d, ns, project)
        elif verb == "batch":                       # one dialog for 2 to 5 items, bound to the file's bytes and its text
            _, st, ops = s.load_ops(d) if has_state(d) else (None, s.empty_state(), [])
            line, plan = s.owner_batch_ask(d, os.path.join(cwd_of(inp), ns.file), st, ops)
        else:
            _, st, ops = s.load_ops(d) if has_state(d) else (None, s.empty_state(), [])
            line = dialog_line(s, ns, st, ops, d, sid)
            sl = s.soul_line_for(ns)                # the line and the file shown: bound to the record, checked at the write
            plan = s.soul_digest(sl) if sl else getattr(ns, "_plan", None)    # or an extension's op, as the dialog showed it
    except s.Refused as e:
        return deny(s.printable(e.msg), "state")
    try:
        mark_pending(s, sid, d)                     # first: a marker with no record is harmless, a record with none is not
        rid = s.record_asked(d, sid, mode, args, plan=plan, claude=[lin[ci][0], lin[ci][2]] if s.LINEAGE else None,
                             after=lin[0][2])
    except s.Refused as e:                          # a folder of the brain refused (Windows): said here, not a silent hook error
        return deny(s.printable(e.msg), "state")
    try:
        decide("ask", line)
    except Exception:
        s.void_records(d, sid)
        raise
    with contextlib.suppress(Exception):
        episode(d, inp, "owner-call", decision="ask", record=rid, **log)


from brain_hook_parts.app.jobs import update_check  # noqa: E402,F401


HANDLERS = {"session-start": session_start, "pre-compact": pre_compact, "post-compact": post_compact,
            "session-end": session_end, "guard-bash": guard_bash, "guard-edit": guard_edit, "guard-owner": guard_owner,
            "update-check": update_check, "note-format": note_format, "guard-path": guard_path,
            "prompt": prompt, "close-linked-bg": close_linked_bg, "merge-evidence-bg": merge_evidence_bg}
HANDLERS.update({e: (lambda n: lambda inp: session_part(inp, n))(n) for e, n in SLOT_EVENTS.items()})


def main(argv):
    event = argv[1] if len(argv) > 1 else ""
    if event == "guard-owner" and worker():         # before BRAIN_OFF and `hooks: off`, which leave the rest of a worker silent
        try:
            inp = json.loads(_RAW if _RAW is not None else sys.stdin.buffer.read())
        except ValueError:
            return 0
        if isinstance(inp, dict):
            guard_worker(inp)
        return 0
    if event not in HANDLERS or off():
        return 0
    if sys.stderr:                                  # UTF-8 whatever the system code page (Windows' is not): a message holds paths
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    try:
        inp = json.loads(_RAW if _RAW is not None else sys.stdin.buffer.read())   # bytes: JSON is UTF-8, not the code page
    except ValueError:
        return 0
    if not isinstance(inp, dict):
        return 0
    if hooks_off(inp):
        sid = inp.get("session_id")
        if event in ("guard-owner", "session-end") and isinstance(sid, str) and sid:    # silent, but a declined dialog's record still dies at the next call or at /clear
            with contextlib.suppress(Exception):
                clear_pending(store(), sid)
        return 0
    try:
        HANDLERS[event](inp)
    except NoDirectory:
        pass
    except Exception as e:  # noqa: BLE001 — fail-open: a hook error must never block the session
        if e.__class__.__name__ == "Gone" and e.__class__.__module__ == "brain_store":
            return 0                                # the shell's directory was deleted: nothing to say, as NoDirectory
        sys.stderr.write("brain hook %s: %s: %s\n" % (event, e.__class__.__name__, str(e)[:200]))
        _jobs.fault_note(e)
    return 0


# The definitions that left this file live in brain_hook_parts/ (domain/: values and decisions on a text, no input or output;
# app/: the rest), imported above under the names they had here. The load hands each module the names kept here that its
# definitions read.
from brain_hook_parts.app import (  # noqa: E402
    common as _common, start as _start, compact as _compact, guards as _guards, jobs as _jobs)
_common.pending_dir = pending_dir
_common.store = store
_start.CMD = CMD
_start.STRINGS = STRINGS
_start.resolve = resolve
_start.store = store
_start.taken_over = taken_over
_compact.SLOT_EVENTS = SLOT_EVENTS
_compact.T_START = T_START
_compact.kick_backup = kick_backup
_compact.resolve = resolve
_compact.store = store
_guards.CMD = CMD
_guards.store = store
_jobs.HERE = HERE
_jobs.resolve = resolve
_jobs.store = store


if __name__ == "__main__":
    sys.exit(main(sys.argv))
