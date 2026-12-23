"""SessionStart's marks, its auto-close and the sweep: the lines laid into the render, and `brain sweep`."""

import os
import shutil
import sys
import time

import brain_store as s

from brain_stale_parts.domain.constants import (
    DEADLINE, DOCTOR_DEADLINE, MAX_PULLS, MAX_DOCTOR, BURST_MAX, MARKS_MAX, NOTE_MAX, PER_ITEM, NOTHING, REASONS
)
from brain_stale_parts.domain.anchors import label, blocks_anchors, anchor_key, candidates, distinct, bare_skipped
from brain_stale_parts.domain.answers import settled, entry, answer_of, is_done, word, details, _short, merged_marks, round_one
from brain_stale_parts.app.lookups import fetch, fetch_pulls, read_cache, write_cache
from brain_stale_parts.app.closing import linked_items, reopen_keys, verdict, counted, may_close


def stale_items(cands, answers):
    """[(item id, 'stale: #7 closed 2026-10-20; …')] in the block's order, at most PER_ITEM anchors named per item; a pinned
    item's mark says the owner retires it."""
    per, order = {}, []
    for iid, a, k in cands:
        r = answers.get(k) if k else None
        if r and r["state"] in ("closed", "merged"):
            note = "%s %s %s" % (s.clean_line(label(a, k)), word(r), r["date"])
            if iid not in per:
                per[iid] = []
                order.append(iid)
            if note not in per[iid]:
                per[iid].append(note)
    return [(i, "stale: " + "; ".join(per[i][:PER_ITEM]) + (", owner retires it" if i[0] == "D" else "")) for i in order]


def card_stale(cands, answers, gone):
    """[(item id, "owner/name#N merged")] for the review card: the first closed anchor of each live item that has one."""
    out, seen = [], set()
    for iid, a, k in cands:
        r = answers.get(k) if k else None
        if r and r["state"] in ("closed", "merged") and iid not in seen and iid not in gone:
            seen.add(iid)
            out.append((iid, "%s %s" % (s.clean_line(label(a, k)), word(r))))
    return out


def lay_out(part, marks, note, auto="", reserve=0):
    """One part of the render with each mark after its item's line; the marks, a summary, the note and `reserve` (string 1's sweep
    line, which the hook puts higher up) together stay ≤ MARKS_MAX characters, and the auto-close line (≤ NOTE_MAX) comes last."""
    room = MARKS_MAX - (len(note) + 1 if note else 0) - reserve
    summary = "(+%d more marks: brain sweep, brain doctor)"
    if sum(len(text) + 3 for _, text in marks) > room:
        room -= len(summary % 999) + 1
    shown, used = {}, 0
    for iid, text in marks:
        if used + len(text) + 3 > room:
            break
        shown[iid] = text
        used += len(text) + 3
    lines = []
    for line in part.splitlines():
        m = s._ITEM.match(line)
        lines.append(line + " · " + shown[m.group(1)] if m and m.group(1) in shown else line)
    if len(shown) < len(marks):
        lines.append(summary % (len(marks) - len(shown)))
    if note:
        lines.append(note)
    if auto:
        lines.append(auto)
    return "\n".join(lines) + "\n"


def fit(parts):
    """One line of `[(head, [entry], tail)]` parts joined by `; `, ≤ NOTE_MAX characters: entries are dropped from the end of
    the longest part, and each part that lost some says `(+N more: brain doctor)`."""
    parts = [(h, list(e), t, 0) for h, e, t in parts if e or not t]
    while True:
        line = "; ".join(h + ", ".join(e) + t + (" (+%d more: brain doctor)" % n if n else "") for h, e, t, n in parts)
        if len(line) <= NOTE_MAX or not any(len(e) > 1 for _, e, _, _ in parts):
            return s.clean_line(line[:NOTE_MAX])
        i = max(range(len(parts)), key=lambda j: len(parts[j][1]))
        h, e, t, n = parts[i]
        parts[i] = (h, e[:-1], t, n + 1)


def auto_line(closed, reopened, held, error):
    """The note line of what auto-close did in this SessionStart, "" when it did nothing to tell."""
    parts = []
    if closed:
        parts.append(("auto-closed now: ", ["%s (%s)" % (iid, ", ".join(
            "%s %s %s" % (a["anchor"], a["state"], a["at"][5:10]) for a in anchors)) for iid, anchors in closed], ""))
    if held:
        parts.append(("auto-close held: %d items at once; check brain doctor, then brain op close-linked" % held, [], ""))
    if error:
        parts.append(("auto-close: %s" % error, [], ""))
    if reopened:
        parts.append(("reopened: ", ["%s %s" % (iid, a) for iid, a in reopened], ", re-add it with brain op add"))
    return fit(parts) if parts else ""


def last_touched(it, ops, now):
    """When `it` was last written, touched, hit or linked: the time of the op its `touched` names, else its `created`; `now`
    for an op past `ops` (written in this SessionStart after the log was read, as a promotion by a link-close)."""
    seq = it.get("touched")
    if isinstance(seq, int) and not isinstance(seq, bool) and seq > len(ops):
        return now
    op = ops[seq - 1] if isinstance(seq, int) and not isinstance(seq, bool) and 0 < seq else {}
    return s.parse_iso(op.get("t") or "") or s.parse_iso(it.get("created") or "")


def untouched(st, ops, now):
    """[(item id, whole days untouched)] of the live right-brain items untouched for their kind's threshold or longer, in the
    render's section order."""
    out, order = [], [letter for letter, _ in s.SECTIONS]
    for it in sorted(st["items"].values(), key=lambda i: (order.index(i["id"][0]), int(i["id"][1:]))):
        days = s.untouched_days(it["id"][0])
        t = last_touched(it, ops, now) if days and it["status"] == "live" else None
        if t is not None and now - t >= days * 86400:
            out.append((it["id"], int((now - t) // 86400)))
    return out


def item_units(strings):
    """{item id: UTF-16 units of its rendered line and the lines under it} over the render's strings: what closing it frees."""
    out, here = {}, None
    for _, text in strings:
        for line in text.splitlines(True):
            m = s._ITEM.match(line)
            if m:
                here = m.group(1)
            elif not line.startswith("  "):
                here = None
            if here:
                out[here] = out.get(here, 0) + s.units(line)
    return out


def sweep_rows(st, cands, answers, idle, sizes):
    """[(reason, item id, why, units)] in REASONS order: each live right-brain item once, under its first reason (a queue item
    whose `blocks` anchor closed, any other closed anchor, a queue item an older brain wrote with no `blocks`, untouched); the
    left brain never."""
    rows, seen = [], set()
    shut = lambda k: (answers.get(k) or {}).get("state") in ("closed", "merged")
    keys = {iid: {anchor_key(a) for a in blocks_anchors(st["items"][iid])} for iid in {c[0] for c in cands}}
    keys = {iid: ks for iid, ks in keys.items() if ks}   # by key: a queue item's blocked work is done once every one is
    done = {iid for iid, ks in keys.items() if all(shut(k) for k in ks)}
    closed = {}
    for iid, _, k in cands:
        if k and shut(k):
            closed.setdefault(iid, set()).add(k)
    for iid, why in stale_items(cands, answers):
        part = iid in keys and iid not in done and closed.get(iid, set()) <= keys[iid]
        if s.half_of(iid[0]) == "right" and not part:   # part of a queue item's blocked work done: a mark, no candidate
            rows.append(("blocked work done" if iid in done else "closed anchors", iid, why, sizes.get(iid, 0)))
            seen.add(iid)
    rows += [("queue without blocks", it["id"], "names no work it blocks: supersede it with --blocks, or close it",
              sizes.get(it["id"], 0)) for it in sorted(s.live(st, "Q"), key=lambda i: int(i["id"][1:]))
             if it["id"] not in seen and not isinstance(it.get("blocks"), str)]
    seen |= {r[1] for r in rows}
    rows += [("untouched", iid, "untouched %d d (%s: %d d)" % (n, dict(s.SECTIONS)[iid[0]], s.untouched_days(iid[0])),
              sizes.get(iid, 0)) for iid, n in idle if iid not in seen and s.half_of(iid[0]) == "right"]
    return sorted(rows, key=lambda r: REASONS.index(r[0]))


def sweep_line(rows):
    """String 1's one line when anything is worth cleaning, "" otherwise."""
    if not rows:
        return ""
    n = {r: [x for x in rows if x[0] == r] for r in REASONS}
    parts = ["%d blocked work done" % len(n["blocked work done"])] if n["blocked work done"] else []
    if n["closed anchors"]:
        parts.append("%d closed anchor%s" % (len(n["closed anchors"]), "" if len(n["closed anchors"]) == 1 else "s"))
    if n["queue without blocks"]:
        parts.append("%d queue without blocks" % len(n["queue without blocks"]))
    if n["untouched"]:
        parts.append("%d untouched %d+ d" % (len(n["untouched"]), min(s.untouched_days(x[1][0]) for x in n["untouched"])))
    return "sweep: %d item%s to clean (~{:,} chars): %s; brain sweep lists them".format(sum(x[3] for x in rows)) % (
        len(rows), "" if len(rows) == 1 else "s", ", ".join(parts))


def sweep_cmd():
    """`brain sweep`: every candidate by reason with the characters it would free, from fresh lookups (doctor's bounds); it
    writes nothing, not even the lookup cache."""
    d = s.state_dir()
    if not os.path.isdir(d):
        raise s.Refused(1, "no brain state for this project yet")
    with s.locked(d):
        st, ops = s.load_ops(d)[1:]
    now, answers, note = time.time(), {}, ""
    cands = candidates(st)
    keys, total = distinct([c for c in cands if s.half_of(c[0][0]) == "right"], MAX_DOCTOR)
    if keys and shutil.which("gh") is None:
        note = "closed anchors not checked: gh not found\n"
    elif keys:
        answers = {k: r for k, r in fetch(keys, DOCTOR_DEADLINE).items() if r is not None}
        if len(answers) < total:
            note = "closed anchors: %d of %d anchors answered\n" % (len(answers), total)
    rows = sweep_rows(st, cands, answers, untouched(st, ops, now), item_units(s.render_strings(st, now=now)))
    out = [sweep_line(rows) or "sweep: nothing to clean"]
    for reason in REASONS:
        mine = [r for r in rows if r[0] == reason]
        if mine:
            out.append("%s (%d):" % (reason, len(mine)))
            out += ["  %s (~%d chars): %s" % (iid, n, s.clean_line(why)) for _, iid, why, n in mine]
    if rows:
        out.append("close: brain op close ID --reason R [--pointer P] [--bulk]; keep: brain op touch ID")
    sys.stdout.write(note + "".join(s.printable(l) + "\n" for l in out))
    return None


def round_two(cache, linked, burst, looked, left, now):
    """Round 2: the pulls lookups of the merged PRs a `closes` names whose base is not known (`base_ok` null), those pending from
    an earlier SessionStart first (least recently tried first, a tie by key), then this burst's, at most MAX_PULLS, in the
    `left` seconds.
    Updates the cache, an unanswered one with the time it was tried (so five that keep failing do not hold every slot);
    returns the keys it tried."""
    due = sorted((k for k in linked if "base_ok" in (cache.get(k) or {}) and cache[k]["base_ok"] is None),
                 key=lambda k: (cache[k]["t"], k))
    due = ([k for k in due if k not in looked] + [k for k in due if k in looked and k in burst])[:MAX_PULLS]
    if not due or left < 0.05:
        return []
    for k, b in fetch_pulls(due, left).items():
        if b is not None:
            cache[k].update(b)
        else:
            cache[k]["t"] = now                     # tried now: the others' turn comes first next time
    return due


def _annotate(strings, st, d, sid, ops=None):
    t0 = time.monotonic()
    cands = candidates(st)
    nx = linked_items(st)
    linked = {k for _, ks in nx for k in ks}
    keys, total = distinct(cands + [(None, None, k) for _, ks in nx for k in ks], None)   # a session item's text links too
    bare = bare_skipped(cands)
    now = time.time()
    writer = bool(sid) and st["writer"] == sid
    reopen = reopen_keys(st, now) if writer else {}          # the writer's SessionStart: only it can re-add an item
    notes, answers, looked, did, reopened = [], {}, set(), dict(NOTHING), []
    checked, failed = 0, 0
    if keys or reopen:
        if shutil.which("gh") is None:
            notes.append("skipped, gh not found")
        else:
            cache = read_cache(d)
            look = round_one(keys, reopen, linked, cache, now)
            got = fetch(look, DEADLINE) if look else {}
            for k, r in got.items():
                cache[k] = entry(r, now, k in linked)
            looked = {k for k, r in got.items() if r is not None}
            answers = {k: answer_of(cache[k]) for k in set(keys) | set(reopen) if settled(cache.get(k), now)}
            burst = [it for it, ks in nx if may_close(st, it, ks, answers, looked)]
            held = len(burst) > BURST_MAX if writer else False       # counted after round 1: a burst spends no pulls lookup
            pulled = round_two(cache, linked, {k for it, ks in nx if it in burst for k in counted(st, it, ks, answers, looked)}, looked,
                               DEADLINE - (time.monotonic() - t0), now) if writer and not held else []
            answers.update({k: answer_of(cache[k]) for k in pulled})
            closing = [(it, ks) for it, ks in nx if writer and not held and verdict(st, it, ks, answers, looked) is None]
            did["held"] = len(burst) if held else 0
            if got or pulled:
                try:
                    write_cache(d, cache, now)
                except OSError:
                    pass
            checked = sum(1 for k in keys if settled(cache.get(k), now))
            failed = sum(1 for k in keys if settled(cache.get(k), now) and answers.get(k) is None)
            if closing:
                rows = [(it["id"], details(it, counted(st, it, ks, answers, looked), answers)) for it, ks in closing]
                try:
                    st, done, warn = s.link_close(d, sid, rows, {"hook": "SessionStart"})
                    did["closed"] = [(iid, an) for iid, an in rows if iid in done]
                    did["error"] = s.clean_line(warn.strip().split("\n")[0][:120]) or None     # where it stopped, first
                    strings = s.render_strings(st, limit=s.SLOTS)
                except Exception as e:  # noqa: BLE001 — a lock held past LOCK_WAIT, a chain refusal: no close, the marks stay
                    msg = e.msg if isinstance(e, s.Refused) else s.why(e)
                    msg = "%s has an error: brain doctor" % s.CONFIG_FILE if msg.startswith(s.CONFIG_FILE) else msg
                    did["error"] = "nothing closed (%s)" % s.clean_line(msg[:80])
            reopened = [(iid, a) for k, pairs in reopen.items() if (answers.get(k) or {}).get("state") == "open"
                        for iid, a in pairs]
    if failed:
        notes.append("incomplete, %d of %d lookups failed or timed out" % (failed, checked))
    if keys and total > checked and "skipped, gh not found" not in notes:
        notes.append("checked %d of %d" % (checked, total))
    if bare:
        notes.append("skipped for %s: no single repository of its item" % _short([s.clean_line(a) for a in bare]))
    note = "stale-anchor check: " + "; ".join(notes) if notes else ""
    gone = {iid for iid, _ in did["closed"]}
    stale = [m for m in stale_items(cands, answers) if m[0] not in gone]
    did["stale"] = card_stale(cands, answers, gone)
    idle = untouched(st, ops, now) if ops is not None else []
    did["sweep"] = sweep_line(sweep_rows(st, [c for c in cands if c[0] not in gone], answers, idle, item_units(strings)))
    marks = merged_marks(stale, idle)
    first = {}                                      # each half's first string: where its auto-close lines go
    for i, (half, _) in enumerate(strings):
        first.setdefault(half, i)
    out, noted = [], set()
    for i, (half, text) in enumerate(strings):
        held = {m.group(1) for m in map(s._ITEM.match, text.splitlines()) if m}
        mine = lambda pairs: [x for x in pairs if first.get(s.half_of(x[0][0])) == i]
        auto = auto_line(mine(did["closed"]), mine(reopened), did["held"] if i == 0 else 0,
                         did["error"] if i == 0 else None)
        pnote = note if i == 0 else ""
        if pnote or auto:
            noted.add(i)
        laid = lay_out(text, [m for m in marks if m[0] in held], pnote, auto, len(did["sweep"]) + 1 if i == 0 and did["sweep"] else 0)
        out.append((half, s.retitled(laid) if laid != text else text))
    did["noted"] = noted
    return out, len(stale), did, st
