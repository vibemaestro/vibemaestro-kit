"""PreCompact, PostCompact and SessionEnd: what a compaction cost and lost, and the session's last lines."""
import contextlib
import glob
import json
import os
import re
import time

from brain_hook_parts.domain.constants import SUMMARIES_KEPT, TAIL_BYTES
from brain_hook_parts.domain.loss import loss_score
from brain_hook_parts.app.common import clear_pending, episode, has_state
from brain_hook_parts.app.start import start_file

# Set by brain_hook.py when it loads: the names kept there that these read.
SLOT_EVENTS = None
kick_backup = None
resolve = None
store = None


def last_context(path):
    """S1: input + cache-read + cache-write tokens of the last main-thread `usage` in the transcript's tail (a sidechain or
    `<synthetic>` line is skipped, as in brain_cost); None when not found."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - TAIL_BYTES))
            data = f.read()
    except (OSError, TypeError):
        return None
    for line in reversed(data.split(b"\n")):
        if b'"usage"' not in line:
            continue
        try:
            o = json.loads(line)
        except ValueError:
            continue
        m = o.get("message") if isinstance(o, dict) else None
        if not isinstance(m, dict) or o.get("isSidechain") is True or m.get("model") == "<synthetic>":
            continue
        u = m.get("usage")
        if isinstance(u, dict):
            return sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    return None


def hot_version(s, d):
    h = s.read_head(d)
    return h["seq"] if h else 0


def pre_compact(inp):
    s = store()
    project, d, _ = resolve(inp)
    if not has_state(d):
        return
    episode(d, inp, "pre-compact", trigger=inp.get("trigger"), context_before=last_context(inp.get("transcript_path")),
            hot_version=hot_version(s, d))
    sid, tr = inp.get("session_id"), inp.get("transcript_path")
    if isinstance(sid, str) and sid and isinstance(tr, str) and os.path.isabs(tr):
        import brain_cost
        brain_cost.update(d, sid, tr, s._write_file)
    kick_backup(s, d, project)


def tail_lines(path, nbytes=65536):
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - nbytes))
            return f.read().split(b"\n")
    except OSError:
        return []


def post_compact(inp):
    s = store()
    d = resolve(inp)[1]
    if not has_state(d):
        return
    trigger = re.sub(r"[^a-z]", "", str(inp.get("trigger") or "unknown"))[:10] or "unknown"
    summary = inp.get("compact_summary")
    rel = None
    if isinstance(summary, str):
        sd = os.path.join(d, "summaries")
        if not os.path.isdir(sd):
            os.mkdir(sd, 0o700)
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        name, n = "%s-%s.md" % (stamp, trigger), 1
        while os.path.exists(os.path.join(sd, name)):
            n += 1
            name = "%s-%s-%d.md" % (stamp, trigger, n)
        s._write_file(os.path.join(sd, name), summary)
        rel = "summaries/" + name
        for old in sorted(glob.glob(os.path.join(sd, "*.md")))[:-SUMMARIES_KEPT]:
            with contextlib.suppress(OSError):
                os.unlink(old)
    else:
        summary = None
    try:
        _, st = s.load(d)
        loss = loss_score(st, summary)
    except s.Refused:
        loss = None
    before = None
    for b in reversed(tail_lines(os.path.join(d, "episodes.jsonl"))):
        try:
            o = json.loads(b)
        except ValueError:
            continue
        if isinstance(o, dict) and o.get("kind") == "pre-compact" and o.get("session") == (inp.get("session_id") or None):
            before = o.get("context_before")
            break
    episode(d, inp, "compact", trigger=trigger, context_before=before, summary=rel, loss=loss, hot_version=hot_version(s, d))


def session_end(inp):
    s = store()
    sid = inp.get("session_id")
    if sid:
        clear_pending(s, sid)                       # the record of the marker's own project, whatever this cwd (round 2)
    try:
        d = resolve(inp)[1]
    finally:
        if sid and inp.get("reason") not in ("clear", "resume"):  # the record lives as long as the session; after
            s.drop_session(sid)                     # /clear or a switch the Bash environment may still carry this id
            with contextlib.suppress(OSError):
                os.unlink(s.session_file(sid) + ".env")
    if not os.path.isdir(d):
        return
    if sid:
        s.void_records(d, sid)
        for n in SLOT_EVENTS.values():
            with contextlib.suppress(OSError):
                os.unlink(start_file(d, sid, n))
        if os.path.exists(os.path.join(d, "hot.jsonl")):
            with contextlib.suppress(s.Refused, OSError):
                s.release(d, sid, 0.3, T_START + 1.0)   # the writer's clean end frees its seat (a crash leaves it), well inside 1.5 s
    episode(d, inp, "session-end", reason=inp.get("reason"))
    cost_line(s, d, inp)                            # the episode's last line (the parent spec's hook map)


def cost_line(s, d, inp):
    """The `cost` episode line from the sums pre-compact saved; none when this session never compacted."""
    sid = inp.get("session_id")
    if not (isinstance(sid, str) and sid):
        return
    import brain_cost
    r, fresh = brain_cost.cached_report(d, sid)
    if r is None or not fresh:
        return                                      # never compacted, or nothing new since this session's last cost line
    episode(d, inp, "cost", **{k: r[k] for k in ("calls", "tokens", "units", "split", "context_mean", "context_max",
                                                  "through")})
    brain_cost.mark_reported(d, sid, s._write_file)
