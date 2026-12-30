"""The log and its fold: appending lines, applying an op to the state, the caches and the render written after it, loading a brain."""
import contextlib
import json
import os
import re
import time

from brain_store_parts.domain.limits import CLOSES_LETTERS, DONE_LETTERS, DONE_TITLE, GENESIS, LEFT_LETTERS, STATUS_LETTERS
from brain_store_parts.domain.records import (
    CAPS_KEYS, _SIZE, _retire, archive_lines, cache_head, digest, dumps, empty_state, head_of, line_hash)
from brain_store_parts.domain.layout import CONT, _left, parse_day, review_text, units
from brain_store_parts.domain.itemrules import live, with_closes
from brain_store_parts.app.config import _CONF, conf, config_root, parse_iso
from brain_store_parts.app.render import days_to, done_line, due_line, item_line, links_tail, render_all, today

# Set by brain_store.py when it loads: its handle and the names kept there that these read.
O_BINARY = None
Refused = None
S = None
TITLE_SET = None
verify = None

EXT_NAME = re.compile(r"[a-z][a-z0-9-]{1,23}")      # an extension's name, and the `what` of its op
SOUL_CODE = re.compile(r"S(?:[0-9]{2}|[1-9][0-9]{2})")  # a SOUL rule's code (`[S07]` in CLAUDE.md), whole (fullmatch): two
                                                    # digits, or three with no leading zero, so each code has one spelling
RULE_LETTERS = ("D", "T", "F")                      # the items the ledger counts held and broke for, with the SOUL codes
_MD_VERSION = re.compile(r"^## Brain · (?:hot memory|left brain(?:, \d+ of \d+)?) v(\d{1,9}) ")   # the older title too


def cache_seq(d):
    """(seq, file): the highest `seq` a cache says it was folded from, and which cache says it ((0, None) when none does).
    `hot.md` counts too, through the version in its title, so deleting the log, the head and the three JSON caches is seen."""
    best = (0, None)
    for name in ("hot.json", "archive.jsonl", "owner.json", "hot.md"):
        try:
            with open(os.path.join(d, name), encoding="utf-8") as f:
                first = f.readline()
            if name == "hot.md":
                m = _MD_VERSION.match(first)
                seq = int(m.group(1)) if m else 0
            else:
                seq = int(json.loads(first)["folded_from"]["seq"])
        except (OSError, ValueError, KeyError, TypeError, OverflowError, AttributeError, UnicodeDecodeError):
            continue
        if seq > best[0]:
            best = (seq, name)
    return best


def append_many(d, raw, ops):
    """Append the ops after `raw` in one write of all their lines, then the head (an import's batch): every line or none."""
    lines, prev = [], line_hash(raw[-1]) if raw else GENESIS
    for i, op in enumerate(ops, len(raw) + 1):
        op = dict(op)
        op["seq"], op["prev"] = i, prev
        lines.append(dumps(op).encode("utf-8"))
        prev = line_hash(lines[-1])
    data = b"".join(b + b"\n" for b in lines)
    fd = os.open(os.path.join(d, "hot.jsonl"), os.O_WRONLY | os.O_APPEND | os.O_CREAT | O_BINARY, 0o600)
    try:
        size = os.lseek(fd, 0, os.SEEK_END)
        try:
            if os.write(fd, data) != len(data):
                raise OSError("hot.jsonl: a short write")
            os.fsync(fd)
            S._write_file(os.path.join(d, "head.json"), dumps(head_of(raw + lines)) + "\n")
        except OSError as e:
            try:
                os.ftruncate(fd, size)
                os.fsync(fd)
            except OSError as e2:
                raise OSError(e.errno, "hot.jsonl may be left past head.json: %s, and cutting it back failed (%s); run brain "
                                       "doctor" % (e.strerror or e, e2.strerror or e2)) from e
            raise
    finally:
        os.close(fd)
    return raw + lines


def _new_item(st, op, item):
    it = dict(item)
    if it.get("id") in st["items"] or not S.ID_RE.match(str(it.get("id"))):
        raise Refused(5, "hot.jsonl line %d: item id %r is reused or malformed" % (op["seq"], it.get("id")))
    it.update({"status": "live", "created": op["t"], "touched": op["seq"], "seen": 0})
    if it["id"][0] == "T":
        it["hits"] = 0
    st["items"][it["id"]] = it
    return it


def apply(st, op):
    """Fold one op into the state (the same function serves the full fold and the write path)."""
    kind = op.get("op")
    items = st["items"]

    def item(key="id"):
        it = items.get(op.get(key))
        if it is None:
            raise Refused(5, "hot.jsonl line %d: %s names unknown item %r" % (op["seq"], kind, op.get(key)))
        return it

    if kind == "claim":
        if op.get("takeover"):
            st["takeovers"] += 1
        st["writer"] = op["by"]["session"]
        st["claimed"] = op["t"]
        st.pop("ended", None)
    elif kind in ("add", "owner-add"):
        _new_item(st, op, op["item"])
    elif kind == "overflow-add":
        it = _new_item(st, op, op["item"])
        if it["id"][0] in LEFT_LETTERS:
            raise Refused(5, "hot.jsonl line %d: %s is queued, but the left brain has no overflow" % (op["seq"], it["id"]))
        it.update({"status": "queued", "queued": op["seq"]})
    elif kind == "close":
        it = item()
        it["reason"], it["pointer"] = op.get("reason"), op.get("pointer")
        _retire(st, op, it, "closed", budget=it["id"][0] != "W")    # a window ended by the session narrows: no budget spent
    elif kind == "link-close":
        it = item()
        it["reason"], it["pointer"] = op.get("reason"), op.get("pointer")
        it["linked"] = {"t": op["t"], "anchors": op.get("anchors") or []}
        _retire(st, op, it, "closed", budget=False)
    elif kind in ("supersede", "owner-supersede"):
        it = item()
        it["reason"] = op.get("reason")
        was_queued = it["status"] == "queued"
        new = _new_item(st, op, op["item"])
        if op.get("queued"):                        # a queued item's successor keeps its place in the queue
            if not was_queued:
                raise Refused(5, "hot.jsonl line %d: %s is not queued" % (op["seq"], it["id"]))
            new.update({"status": "queued", "queued": it["queued"]})
        it["superseded_by"] = new["id"]
        _retire(st, op, it, "superseded", budget=it["id"][0] not in STATUS_LETTERS)
    elif kind == "owner-unpin":
        it = item()
        it["reason"] = "unpinned by the owner"
        _retire(st, op, it, "closed")
    elif kind == "owner-promote":
        it = item()
        it["pointer"] = op.get("pointer")
        it["reason"] = "promoted"
        _retire(st, op, it, "archived")
        if op.get("soul") is not None:              # a code an older brain stored (log format 6): kept as it was
            if not SOUL_CODE.fullmatch(str(op["soul"])):
                raise Refused(5, "hot.jsonl line %d: a malformed SOUL code" % op["seq"])
            it["soul"] = op["soul"]
    elif kind == "owner-demote":                    # a decision an older brain pinned from a SOUL code: folded as it was
        it = _new_item(st, op, op["item"])
        if it["id"][0] != "D" or not SOUL_CODE.fullmatch(str(op.get("soul"))) or it.get("demoted_from") != op.get("soul"):
            raise Refused(5, "hot.jsonl line %d: a malformed demotion" % op["seq"])
    elif kind == "evidence":                        # a held or a broke: the ledger reads it from the log, the fold only checks it
        if op.get("result") not in ("held", "broke") or bool(op.get("id")) == bool(op.get("soul")):
            raise Refused(5, "hot.jsonl line %d: a malformed evidence op" % op["seq"])
        if op.get("id"):
            it = item()
            if it["id"][0] not in RULE_LETTERS or op.get("via") == "hit" and it["id"][0] != "T":
                raise Refused(5, "hot.jsonl line %d: evidence for %s, which is not a rule" % (op["seq"], it["id"]))
            if it["id"][0] in ("T", "F"):           # the session's items are touched; a decision stays the owner's
                it["touched"] = op["seq"]
                if op.get("via") == "hit":
                    it["hits"] = it.get("hits", 0) + 1
        elif not SOUL_CODE.fullmatch(str(op["soul"])):
            raise Refused(5, "hot.jsonl line %d: a malformed SOUL code" % op["seq"])
    elif kind == "progress":                        # a goal's progress: ledger data, the goal itself unchanged
        if item()["id"][0] != "G":
            raise Refused(5, "hot.jsonl line %d: progress for an item that is not a goal" % op["seq"])
    elif kind == "words":                           # a focus's done when and not doing, set in place: same id (log format 7)
        it = item()
        got = {k: op[k] for k in ("done", "not_doing") if isinstance(op.get(k), str)}
        if it["id"][0] != "P" or not got:
            raise Refused(5, "hot.jsonl line %d: words for an item that is not a focus, or with no words" % op["seq"])
        it.update(got)
        it["touched"] = op["seq"]
    elif kind == "link":                            # `closes` added to a live item in place: same id (log format 8)
        it = item()
        new = op.get("closes")
        if (it["id"][0] not in CLOSES_LETTERS or it["status"] != "live" or not isinstance(new, list) or not new
                or not all(isinstance(c, str) for c in new)):
            raise Refused(5, "hot.jsonl line %d: a malformed link" % op["seq"])
        old = it.get("closes") or []
        it["closes"] = old + [c for c in new if c not in old]
        # when each anchor joined: work done before it was linked never closes the item (brain_stale.done_after)
        it["closes_at"] = dict(it.get("closes_at") or {}, **{c.lower(): op["t"] for c in new if c not in old})
        it["anchors"] = with_closes(it.get("anchors", []), new)
        it["touched"] = op["seq"]
    elif kind == "touch":
        item()["touched"] = op["seq"]
    elif kind == "hit":
        it = item()
        it["hits"] = it.get("hits", 0) + 1
        it["touched"] = op["seq"]
    elif kind == "signal":                          # a measurement: folded unread, no item changes (read ahead of a writer)
        if not isinstance(op.get("what"), str) or not 0 < len(op["what"]) <= 32:
            raise Refused(5, "hot.jsonl line %d: a malformed signal" % op["seq"])
        by = op.get("by")                           # the writer's clean end frees the seat (an older brain folds it unread)
        if op["what"] == "writer-end" and st["writer"] and isinstance(by, dict) and by.get("session") == st["writer"]:
            st["writer"], st["ended"] = None, st["writer"]
    elif kind == "owner-soul-code":                 # a SOUL line's code and source (log format 10): the ledger counts it, no item
        if (not SOUL_CODE.fullmatch(str(op.get("soul"))) or not all(isinstance(op.get(k), str) for k in ("text", "file", "sha256"))
                or not isinstance(op.get("source"), list) or not op["source"]):
            raise Refused(5, "hot.jsonl line %d: a malformed SOUL code step" % op["seq"])
        st["format"] = max(st.get("format", 0), 10)     # the caches say so: an older brain then folds the log, and refuses it
    elif kind == "ext":                             # an extension's own op: folded unread, no item changes (its reader is the extension)
        if (not isinstance(op.get("ext"), str) or not EXT_NAME.fullmatch(op["ext"]) or not isinstance(op.get("what"), str)
                or not EXT_NAME.fullmatch(op["what"]) or not isinstance(op.get("data"), dict)):
            raise Refused(5, "hot.jsonl line %d: a malformed extension op" % op["seq"])
        st["format"] = 11
    else:
        raise Refused(5, "hot.jsonl line %d: unknown op %r" % (op["seq"], kind))
    if "promote" in op:
        _promote(st, op)
    rid = (op.get("confirm") or {}).get("record")
    if rid:
        st["spent"].append(rid)
    st["version"] = op["seq"]
    return st


PROMOTING = ("add", "overflow-add", "close", "link-close", "supersede", "owner-promote")   # a promoted lesson or fact makes room


def _promote(st, op):
    """Move the op's `promote` ids from the queue to live: each must be queued, in the section the op writes."""
    letter = (op.get("item") or {}).get("id", "")[:1] if op["op"] in ("add", "overflow-add") else str(op.get("id", ""))[:1]
    ids = op["promote"]
    if op["op"] not in PROMOTING or not isinstance(ids, list):
        raise Refused(5, "hot.jsonl line %d: a malformed promote" % op["seq"])
    for pid in ids:
        it = st["items"].get(pid) if isinstance(pid, str) else None
        if it is None or it["status"] != "queued" or pid[0] != letter:
            raise Refused(5, "hot.jsonl line %d: promote names %r, which is not queued in section %s"
                          % (op["seq"], pid, letter or "?"))
        it.update({"status": "live", "promoted": op["seq"], "touched": op["seq"]})


def fold(ops):
    st = empty_state()
    for op in ops:
        apply(st, op)
    return st


def write_caches(d, st, head):
    body = dumps(st)
    head = cache_head(head, st)
    S._write_file(os.path.join(d, "hot.json"), dumps({"folded_from": head, "digest": digest(body), "state": st}) + "\n")
    lines = archive_lines(st)
    S._write_file(os.path.join(d, "archive.jsonl"),
                "\n".join([dumps({"folded_from": head, "digest": digest("\n".join(lines))})] + lines) + "\n")
    S._write_file(os.path.join(d, "owner.json"), dumps({"folded_from": head, "session": st["writer"], "since": st["claimed"],
                                                       "takeovers": st["takeovers"]}) + "\n")
    write_render(d, render_all(st))


def caps_values():
    """The caps and lengths in force: a render made under others differs only by them."""
    c = conf()
    return {k: c[k] for k in CAPS_KEYS}


@contextlib.contextmanager
def caps_as(values):
    """Render under other caps and lengths for a moment (doctor re-renders hot.md under those it was rendered under)."""
    root = config_root()
    saved = _CONF.get(root)
    _CONF[root] = dict(conf(), **values)
    try:
        yield
    finally:
        if saved is None:
            _CONF.pop(root, None)
        else:
            _CONF[root] = saved


def write_render(d, text):
    """hot.md, and beside it the caps it was rendered under, so that doctor tells a config change from an edit."""
    S._write_file(os.path.join(d, "hot.md"), text)
    S._write_file(os.path.join(d, "hot.md.caps"), dumps(caps_values()) + "\n")


_MORE = re.compile(r"\(\+[0-9]+ more: brain doctor\)")
_ITEM = re.compile(r"^- ([GDWPRNXTSQF][1-9][0-9]{0,5}) ")
_HALF = re.compile(r"^## Brain · (left|right) brain(?:, \d+ of \d+)? v(\d{1,9}) · ")
_LEFT = re.compile(r"expired|(\d+)d (\d+)h|(\d+)h (\d\d)m")


def _left_fits(left, it, now):
    """A window's shown time left could have been rendered by this state at some time between its creation and `now`."""
    exp = parse_iso(it.get("expires") or "")
    created = parse_iso(it.get("created") or "")
    m = _LEFT.fullmatch(left)
    if exp is None or created is None or not m:
        return False
    if left == "expired":
        return now >= exp
    if m.group(1) is not None:
        lo, step = (int(m.group(1)) * 24 + int(m.group(2))) * 3600, 3600
    else:
        lo, step = int(m.group(3)) * 3600 + int(m.group(4)) * 60, 60
    if _left(lo + step // 2) != left:
        return False   # only the form _left writes: "2d 23h", never "0d 71h", "71h 00m" or "02d 23h"
    return lo <= exp - created and lo + step > exp - now


def review_forms(it, now):
    """The review parts a goal's line could have shown from its creation to `now`: its day, then `OVERDUE n d` for each day
    past it so far."""
    n = days_to(it.get("review"), now)
    return [review_text(it, k) for k in range(min(n, 0), 1)] if n is not None else [""]


def due_forms(st, now):
    """Every Due line this state could have shown on some day from the oldest live request with a due day to `now`."""
    rs = [it for it in live(st, "R") if parse_day(it.get("due"))]
    if not rs:
        return set()
    first = min(parse_iso(it.get("created") or "") or now for it in rs)
    days = max(0, (today(now) - today(first)).days)
    return {due_line(st, now - k * 86400) for k in range(days + 1)} - {None}


def render_key(text, st, now=None):
    """A render reduced to what does not move with the clock, for comparing hot.md with a fresh render: a window's time left,
    and so which of its links fit, changes as it nears expiry, a goal's review day becomes `OVERDUE n d`, the Due line counts
    days, and Done holds what closed in the last 24 hours. An item line is reduced to its id when it is the state's line without
    links, its time left (a window's, at its place) or review part (a goal's) one the state could have shown by `now`, then the
    very tail item_line writes after that much text; the Due line is dropped when the state showed it on some day; a line under
    Done is dropped when it is the Done line of an item the log closed, or the count of the rest; any other line is kept whole (a
    title without its size), so an edited id, text, date, time left or tail cannot compare equal. As Done ages, the strings a
    half takes and where they part can change: a half's title counts once (without which string it is), and a section's
    ` (cont.)` title and the blank line between strings are dropped."""
    now = time.time() if now is None else now
    out, section, halves = [], None, set()
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.endswith(CONT) and line[:-len(CONT)] in TITLE_SET:
            section = line[:-len(CONT)]
            continue
        if line in TITLE_SET:
            section = line
        elif line.startswith("## "):
            section = None
            m = _HALF.match(line)
            if m:
                if m.group(1) not in halves:
                    halves.add(m.group(1))
                    out.append("## Brain · %s brain v%s" % (m.group(1), m.group(2)))
                continue
        if section is None and line.startswith("Due: ") and line in due_forms(st, now):
            continue                                # the Due line of some day since its requests were written
        m = _ITEM.match(line)
        it = st["items"].get(m.group(1)) if m else None
        if section == DONE_TITLE and line != DONE_TITLE:
            if (it and it["status"] == "closed" and it["id"][0] in DONE_LETTERS and line == done_line(it)) or _MORE.fullmatch(line):
                continue
        elif it:
            base = item_line(dict(it, links=[]), now, st)
            rest = None
            if it["id"][0] == "W" and it.get("expires"):
                # an older brain wrote what a window lowered before its time: either form is this line
                scope = "lowers no signing" if not it.get("lowers") else "lowers %s%s" % (
                    ", ".join(it["lowers"]), "; excludes " + ", ".join(it["excludes"]) if it.get("excludes") else "")
                at = base.rindex(" · until ")
                for b in (base, "%s · %s%s" % (base[:at], scope, base[at:])):
                    stem = b[:b.rindex(" (")] + " ("
                    if line.startswith(stem) and ")" in line[len(stem):]:
                        left, _, after = line[len(stem):].partition(")")
                        rest = after if _left_fits(left, it, now) else None
                        break
            elif it["id"][0] == "G" and parse_day(it.get("review")):
                for form in review_forms(it, now):
                    b = item_line(dict(it, links=[]), now, st, review=form)
                    if line.startswith(b):
                        rest = line[len(b):]
                        break
            elif line.startswith(base):
                rest = line[len(base):]
            if rest is not None and rest == links_tail(units(line[:len(line) - len(rest)]), it):
                out.append("item %s" % it["id"])
                continue
        out.append(_SIZE.sub(r" · ?/\1 chars", line))
    return out


def cache_state(d, head):
    """The cached state when hot.json was folded from `head` and its digest matches; else None."""
    try:
        c = json.load(open(os.path.join(d, "hot.json"), encoding="utf-8"))
        if c.get("folded_from") == cache_head(head, c["state"]) and c.get("digest") == digest(dumps(c["state"])):
            return c["state"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def cache_problems(d, head, st):
    """Doctor's view of the three caches against a fresh fold `st`: [(level, text)]."""
    out = []
    try:
        c = json.load(open(os.path.join(d, "hot.json"), encoding="utf-8"))
        if c.get("folded_from") != cache_head(head, st):
            out.append(("warn", "hot.json is stale (folded from another head); the next read folds again"))
        elif c.get("digest") != digest(dumps(c.get("state"))):
            out.append(("problem", "hot.json does not match its digest: it was edited; reads fold the log until the next write "
                                   "rewrites it"))
        elif dumps(c.get("state")) != dumps(st):      # its own digest holds: another brain version's fold, as after an update
            out.append(("warn", "hot.json holds a fold of this log that differs from this brain's (another brain version's, as "
                                "after an update, or one rewritten with its digest); reads use it until the next write rewrites it"))
    except (OSError, ValueError, AttributeError):
        out.append(("warn", "hot.json is missing or unreadable; the next read folds again"))
    try:
        lines = open(os.path.join(d, "archive.jsonl"), encoding="utf-8").read().splitlines()
        h = json.loads(lines[0])
        if h.get("folded_from") != cache_head(head, st):
            out.append(("warn", "archive.jsonl is stale; the next write folds again"))
        elif h.get("digest") != digest("\n".join(lines[1:])):
            out.append(("problem", "archive.jsonl does not match its digest: it was edited"))
        elif lines[1:] != archive_lines(st):
            out.append(("warn", "archive.jsonl holds a fold of this log that differs from this brain's (another brain version's, "
                                "as after an update); the next write rewrites it"))
    except (OSError, ValueError, IndexError, AttributeError):
        out.append(("warn", "archive.jsonl is missing or unreadable"))
    try:
        o = json.load(open(os.path.join(d, "owner.json"), encoding="utf-8"))
        if o.get("session") != st["writer"]:
            out.append(("problem", "owner.json does not name the writer of the log's last claim"))
    except (OSError, ValueError, AttributeError):
        out.append(("warn", "owner.json is missing or unreadable"))
    return out


def load(d):
    """(head, state) for reading: the cache when it matches the head, else a fresh fold. Raises Refused(5) on a broken log."""
    raw, ops = verify(d)
    head = head_of(raw)
    st = cache_state(d, head)
    return head, (st if st is not None else fold(ops))
