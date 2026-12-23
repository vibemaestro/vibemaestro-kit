"""What a lookup's answer says, its cache entry, when it counts as done, and the PR body's label lines: no input or output."""

import re

from brain_stale_parts.domain.constants import (
    MAX_START, MAX_REOPEN, TTL_ANSWER, TTL_FAILURE, CACHE_KEEP, DATE, STAMP, REASON, REF, SHA, SHA12, ENTRY_FIELDS, LABELS,
    CODES_MAX, LABEL_LINE, ANSWERS
)


def parse(out, title=False):
    """The issues answer {state, reason, at, date, pr} from the one --jq line, else None: only what matches is read. `state` is
    open, closed or merged; `at` is the full UTC stamp of the close or merge and `date` its day; with `title`, also `title`."""
    parts = out.rstrip("\n").split("\t")
    if len(parts) != (6 if title else 5):
        return None
    state, closed, merged, reason, kind = parts[:5]
    if kind not in ("pr", "issue") or REASON.fullmatch(reason) is None:
        return None
    r = {"state": state, "reason": reason, "at": "", "date": "", "pr": kind == "pr"}
    if title:
        r["title"] = parts[5]
    if state == "open":
        return r
    if state != "closed":
        return None
    if merged:
        return dict(r, state="merged", at=merged, date=merged[:10]) if r["pr"] and STAMP.fullmatch(merged) else None
    return dict(r, at=closed, date=closed[:10]) if STAMP.fullmatch(closed) else None


def parse_pulls(out):
    """{base_ok, sha} from the pulls endpoint's --jq line (`ref` too when the base is another branch), else None."""
    parts = out.rstrip("\n").split("\t")
    if len(parts) != 4:
        return None
    ref, default, merged, sha = parts
    if not ref or not default or not STAMP.fullmatch(merged) or not SHA.fullmatch(sha):
        return None
    if ref == default:
        return {"base_ok": True, "sha": sha[:12]}
    return {"base_ok": False, "sha": sha[:12], "ref": ref if REF.fullmatch(ref) else ""}


def entry_ok(v, now):
    """A cached answer in the shape this module writes: a time between 1970 and now, and a date, which reaches the block, that is a plain date or empty."""
    st, date, t = v.get("state"), v.get("date"), v.get("t")
    if isinstance(t, bool) or not isinstance(t, (int, float)) or not 0 < t <= now + 60:   # not NaN, inf, a huge int or a far future
        return False
    if not (set(v) == {"t", "state", "date", "legacy"} and v["legacy"] is True) and not detail_ok(v):
        return False
    if st in ("closed", "merged"):
        return isinstance(date, str) and DATE.fullmatch(date) is not None
    return st in ("open", "unknown") and date == ""


def detail_ok(v):
    """The fields of a version-2 entry: the stamp of its date (none when open or unknown), the close reason, the kind, and for a
    merged PR whose pulls lookup is due (`base_ok` null) or done, its base and merge commit."""
    at, reason, pr, state = v.get("at"), v.get("reason"), v.get("pr"), v.get("state")
    if not (set(v) <= ENTRY_FIELDS and isinstance(at, str) and isinstance(reason, str) and REASON.fullmatch(reason)
            and isinstance(pr, bool)):
        return False
    if state in ("closed", "merged"):
        if not (STAMP.fullmatch(at) and at[:10] == v.get("date")) or (state == "merged" and not pr):
            return False
    elif at:
        return False
    if "base_ok" not in v:
        return not ({"sha", "ref"} & set(v))
    b = v["base_ok"]
    if state != "merged" or not (b is None or b is True or b is False):
        return False
    if b is None:
        return not ({"sha", "ref"} & set(v))
    sha, ref = v.get("sha"), v.get("ref", "")
    return (isinstance(sha, str) and SHA12.fullmatch(sha) is not None and isinstance(ref, str)
            and (b is True and "ref" not in v or b is False and (ref == "" or REF.fullmatch(ref) is not None)))


def fresh(entry, now):
    age = now - entry["t"]
    if entry.get("base_ok") is not None:
        return 0 <= age < CACHE_KEEP                    # a merge whose base was looked up is final: kept for the cache's day
    return 0 <= age < (TTL_FAILURE if entry["state"] == "unknown" else TTL_ANSWER)


def settled(entry, now):
    """No issues lookup is due: the cached answer is fresh, or it is a merge whose pulls lookup is due (a merge is final)."""
    return entry is not None and (fresh(entry, now) or "base_ok" in entry)


def entry(r, now, linked):
    """The cache entry of an issues answer `r` (None: a failed lookup); a merged PR that a `closes` names waits for its pulls
    lookup (`base_ok` null)."""
    if r is None:
        return {"t": now, "state": "unknown", "date": "", "at": "", "reason": "", "pr": False}
    e = {"t": now, "state": r["state"], "date": r["date"], "at": r["at"], "reason": r["reason"], "pr": r["pr"]}
    if linked and r["state"] == "merged":
        e["base_ok"] = None
    return e


def answer_of(e):
    """A cached entry as an answer (None for a failed lookup): the entry itself, without its time."""
    return None if e is None or e["state"] == "unknown" else {k: v for k, v in e.items() if k != "t"}


# --- when an item is done -----------------------------------------------------------------------------------------------------

def is_done(r, fresh_now):
    """Round 1's answer says done: a merged PR (a merge cannot be undone, so a cached one counts), or an issue closed as
    completed by a lookup of this run (an issue can be reopened, so a cached answer does not)."""
    if r is None:
        return False
    if r.get("pr") is True:
        return r["state"] == "merged"
    return r.get("pr") is False and r["state"] == "closed" and r.get("reason") == "completed" and fresh_now


def is_final(r, fresh_now):
    """Done, and for a merge, into the default branch of its repository (the pulls lookup), with its merge commit."""
    if not is_done(r, fresh_now):
        return False
    if r["state"] == "merged":
        return r.get("base_ok") is True and bool(r.get("sha"))
    return True


def word(r):
    """What a mark says an answer is: merged, merged into <ref>, closed, closed unmerged, closed not planned, …"""
    if r["state"] == "merged":
        return "merged into %s" % (r.get("ref") or "another branch") if r.get("base_ok") is False else "merged"
    if r["state"] != "closed":
        return r["state"]
    if r.get("pr") is True:
        return "closed unmerged"
    return {"not_planned": "closed not planned", "duplicate": "closed duplicate"}.get(r.get("reason"), "closed")


def details(it, keys, answers):
    """The anchors of a `link-close` op: a `closes` anchor as the item wrote it, any other link as its key `owner/name#n`,
    with state, time and, for a PR, the merge commit."""
    out, names = [], {c.lower(): c for c in it.get("closes") or [] if isinstance(c, str)}
    for k in keys:
        r = answers[k]
        d = {"anchor": names.get(k, k), "state": "merged" if r["pr"] else "completed", "at": r["at"]}
        if r["pr"]:
            d["sha"] = r.get("sha")
        out.append(d)
    return out


# --- SessionStart -------------------------------------------------------------------------------------------------------------

def _short(items, n=3):
    return ", ".join(items[:n]) + (" +%d" % (len(items) - n) if len(items) > n else "")


def merged_marks(marks, idle):
    """The stale marks and the untouched marks, one text per item, in the block's order of the stale ones first."""
    by = dict(marks)
    for iid, n in idle:
        by[iid] = (by[iid] + " · " if iid in by else "") + "untouched %d d" % n
    order = [i for i, _ in marks] + [i for i, _ in idle if i not in dict(marks)]
    return [(i, by[i]) for i in order]


def round_one(keys, reopen, linked, cache, now):
    """The keys round 1 looks up, at most MAX_START: up to MAX_REOPEN reopen checks first, then the other anchors, least
    recently checked first (never-checked `closes` anchors, then never-checked plain ones, lead); a settled key is answered
    from the cache."""
    age = lambda k: (0 if k not in cache and k in linked else 1 if k not in cache else 2, cache[k]["t"] if k in cache else 0)
    again = sorted((k for k in reopen if not settled(cache.get(k), now)), key=age)[:MAX_REOPEN]
    queue = sorted((k for k in keys if k not in again and not settled(cache.get(k), now)), key=age)
    return (again + queue)[:MAX_START]


def answers_header(ln):
    """Whether a body line opens the `Rule answers:` block (a plugin that runs the post-check reads it the same way)."""
    return ln.rstrip() == ANSWERS


def label_codes(text):
    """({"held": [codes], "hit": [codes]}, [notes]) of the plain label lines of a PR body (the --jq lines: fences and label
    lines): a line inside a fence, a label given twice, a line over LABEL_LINE characters or CODES_MAX codes is not read."""
    fence, seen, notes = None, {}, []
    for ln in text.split("\n"):
        m = re.match(r" {0,3}(`{3,}|~{3,})(.*)$", ln)
        if m:
            if fence is None:
                fence = m.group(1)
            elif m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) and not m.group(2).strip():
                fence = None                        # a closing fence: the opening's character, as long or longer, no info
            continue
        label = next((k for k in LABELS if ln.startswith(k)), None)
        if label is None or fence:
            continue
        seen.setdefault(label, []).append(ln[len(label):])
    out = {"held": [], "hit": []}
    for label, rows in seen.items():
        if len(rows) > 1:
            notes.append("%s given %d times: not read" % (label, len(rows)))
            continue
        codes = [c.strip() for c in rows[0].split(",") if c.strip()]
        if len(rows[0]) + len(label) > LABEL_LINE or len(codes) > CODES_MAX:
            notes.append("%s over %d characters or %d codes: not read" % (label, LABEL_LINE, CODES_MAX))
            continue
        out[LABELS[label]] = codes
    return out, notes


def accepted(ops, k):
    """The rules whose last `signal applicability` for the PR `k` is `applied`: the answers the post-check accepted (a plugin
    that runs it writes the signal)."""
    last = {}
    for op in ops:
        if op.get("op") == "signal" and op.get("what") == "applicability" and op.get("pr") == k:
            last[op.get("rule")] = op.get("state")
    return [r for r, v in last.items() if v == "applied" and isinstance(r, str)]
