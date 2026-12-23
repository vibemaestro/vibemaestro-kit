"""The `gh` lookups, all at once under one deadline, and the lookup cache on disk."""

import json
import os
import subprocess
import time

import brain_store as s

from brain_stale_parts.domain.constants import CACHE_MAX, CACHE_KEEP, CACHE_FILE, CACHE_V, CACHE_BYTES, JQ, PULLS_JQ
from brain_stale_parts.domain.anchors import api_argv
from brain_stale_parts.domain.answers import parse, parse_pulls, entry_ok


# --- the lookups --------------------------------------------------------------------------------------------------------------

def _drain(f):
    """What an exited gh wrote, without waiting for EOF: a child that inherited the pipe keeps it open (on Windows its job is
    ended first, so nothing holds the pipe and the read ends)."""
    if f is None:
        return ""
    if not s.WINDOWS:
        os.set_blocking(f.fileno(), False)
    try:
        return (f.read(4096) or b"").decode("utf-8", "replace")
    except OSError:
        return ""


def _harvest(p):
    """(rc, stdout, stderr) of a gh that has exited; its group is killed at once (a child holding the pipe), not later."""
    if s.WINDOWS:
        _kill(p)
    text, err = _drain(p.stdout), _drain(p.stderr)
    for f in (p.stdout, p.stderr):
        if f is not None:
            f.close()
    _kill(p)
    return p.returncode, text, err


def _kill(p):
    """End what still runs in a gh's group (a child holding the pipe); one that has already ended is fine."""
    try:
        s.kill_tree(p)
    except OSError:
        pass


def run(jobs, deadline, errors=False):
    """{key: (rc, stdout, stderr) or None}: one `gh <jobs[key]…>` per key, all at once, each in its own process group with no
    tty and stdin closed (stderr read only with `errors`); every one still running at `deadline` seconds is killed with its
    children and answers None."""
    env = dict(os.environ, GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1")
    procs = {}
    for k, argv in jobs.items():
        try:
            procs[k] = s.spawn(["gh"] + argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE if errors else subprocess.DEVNULL, env=env)
        except (OSError, ValueError):
            procs[k] = None
    end = time.monotonic() + deadline
    out = {k: None for k in jobs}
    waiting = {k: p for k, p in procs.items() if p is not None}
    while waiting:
        for k, p in list(waiting.items()):
            if p.poll() is not None:                    # exited: read what it wrote now, and clear what it left in its group
                out[k] = _harvest(p)
                del waiting[k]
        if waiting:
            if time.monotonic() >= end:
                break
            time.sleep(0.01)
    for k, p in list(waiting.items()):                  # one last look: an answer that came in as the deadline passed
        if p.poll() is not None:
            out[k] = _harvest(p)
            del waiting[k]
    for p in waiting.values():                          # still running at the deadline: the whole group, then reap
        _kill(p)
        p.wait()
        p.stdout.close()
        if p.stderr is not None:
            p.stderr.close()
    return out


def fetch(keys, deadline):
    """{key: issues answer or None} (see parse), one lookup per key, all at once under `deadline` seconds."""
    got = run({k: api_argv(k, "issues", JQ) for k in keys}, deadline)
    return {k: parse(r[1]) if r and r[0] == 0 else None for k, r in got.items()}


def fetch_pulls(keys, deadline):
    """{key: {base_ok, sha[, ref]} or None} from the pulls endpoint, one lookup per PR, all at once under `deadline` seconds."""
    got = run({k: api_argv(k, "pulls", PULLS_JQ) for k in keys}, deadline)
    return {k: parse_pulls(r[1]) if r and r[0] == 0 else None for k, r in got.items()}


def with_bases(answers, keys, left):
    """`answers` (fresh issues answers) with the pulls answer merged into each merged PR among `keys`, looked up at once in the
    `left` seconds; a PR it does not answer keeps no base, so it does not close."""
    merged = sorted({k for k in keys if (answers.get(k) or {}).get("state") == "merged"})
    if merged and left >= 0.05:
        for k, b in fetch_pulls(merged, left).items():
            if b is not None:
                answers[k] = dict(answers[k], **b)
    return answers


def read_cache(d):
    """{key: entry} from `stale-cache.json`; {} when it is missing, unreadable or its digest does not match. A file of version 1
    (an older brain wrote it: a date, no stamp) is read too, each entry kept with `legacy`: it marks, and never closes."""
    try:
        with open(os.path.join(d, CACHE_FILE), encoding="utf-8") as f:
            raw = f.read(CACHE_BYTES + 1)
        if len(raw) > CACHE_BYTES:
            return {}
        c = json.loads(raw)
        e = c["entries"]
        if c.get("v") not in (1, CACHE_V) or c.get("digest") != s.digest(s.dumps(e)):
            return {}
        if c["v"] == 1:
            e = {k: dict(v, legacy=True) for k, v in e.items() if isinstance(v, dict) and set(v) == {"t", "state", "date"}}
        now = time.time()
        return {k: v for k, v in e.items() if isinstance(v, dict) and entry_ok(v, now)}
    except Exception:  # noqa: BLE001 — whatever a damaged or hostile file raises (RecursionError too): no cache
        return {}


def write_cache(d, entries, now=None):
    now = time.time() if now is None else now
    keep = sorted(((k, v) for k, v in entries.items() if now - v["t"] < CACHE_KEEP), key=lambda kv: -kv[1]["t"])[:CACHE_MAX]
    e = dict(keep)
    s._write_file(os.path.join(d, CACHE_FILE), s.dumps({"v": CACHE_V, "digest": s.digest(s.dumps(e)), "entries": e}) + "\n")
