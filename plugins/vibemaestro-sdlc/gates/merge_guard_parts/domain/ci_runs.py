"""What the check runs of a head say: the latest run of each name, and which names a config accepts."""
import datetime

from merge_guard_parts.domain.constants import TIME_RE


def _num(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return 0


def parse_time(s):
    """Seconds since the epoch of an ISO 8601 time with a zone (`2026-10-16T12:00:00.5Z`, `…+07:00`), else None."""
    m = TIME_RE.fullmatch(s) if isinstance(s, str) else None
    if not m:
        return None
    try:
        dt = datetime.datetime(*[int(x) for x in m.groups()[:6]], tzinfo=datetime.timezone.utc)
    except ValueError:
        return None
    zone = m.group(8)
    shift = 0 if zone == "Z" else (1 if zone[0] == "+" else -1) * (int(zone[1:3]) * 3600 + int(zone[4:6]) * 60)
    return dt.timestamp() + (float("0." + m.group(7)) if m.group(7) else 0.0) - shift


def run_key(r):
    return (r.get("kind") or "check", r.get("app") or "", r.get("workflow_id") or r.get("workflow") or "", r.get("name") or "")


def latest_runs(runs):
    """The newest run per check (kind, app, workflow id, name), by parsed start time. A run without a readable start time ranks
    newest: one not started yet is pending, a completed one is marked `_bad_time` (red), so neither can hide a red run. A skipped
    run tested nothing, so it never outranks a run that is not skipped (green, red or pending), whatever its time (a
    late skipped duplicate of a draft event hid the green run of a required check)."""
    best = {}
    for r in runs:
        key = run_key(r)
        t = parse_time(r.get("started_at"))
        if t is None and r.get("status") == "completed":
            r = dict(r, _bad_time=True)
        rank = (r.get("conclusion") != "skipped", float("inf") if t is None else t, _num(r.get("id")))
        if key not in best or rank >= best[key][0]:
            best[key] = (rank, r)
    return sorted((r for _rank, r in best.values()), key=lambda r: (r.get("workflow") or "", r.get("name") or ""))


def label(r):
    return "%s/%s" % (r["workflow"], r.get("name")) if r.get("workflow") else (r.get("name") or "?")


def word_prefix(name, prefix):
    """`prefix` starts `name` as whole words: equal, or followed by a space, `(` or `:`."""
    return name == prefix or (name.startswith(prefix) and name[len(prefix)] in " (:")


def every_step_accepted(steps, prefixes):
    return all(any(word_prefix(s, p) for p in prefixes) for s in steps)


def accepted_prefixes(a, name):
    """The step prefixes the --accept rules give the check `name`: a rule is `<name>:<prefix>`, so a check name may hold ':'
    itself; trailing spaces of a prefix are dropped (the whole-word match supplies the boundary)."""
    head = (name or "") + ":"
    return [r[len(head):].rstrip() for r in a.accept if name and r.startswith(head) and r[len(head):].strip()]
