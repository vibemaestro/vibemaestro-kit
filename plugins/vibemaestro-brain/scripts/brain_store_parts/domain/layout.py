"""The render's arithmetic: days, the chain an item continues, UTF-16 units and where a text is cut, titles, the strings' budget."""
import datetime
import re
import unicodedata

from brain_store_parts.domain.limits import HALVES, LAST_RESERVE, LEFT_LETTERS, SLOTS, STRING_MAX
from brain_store_parts.domain.records import _SIZE

FIRST_RESERVE = 2800                                # string 1's room for the hook's lines at their caps: the head, the
                                                    # precedence line, the config line, the review card and the Shelf
                                                    # (test-brain-layers.sh [e] holds their sum within it)
TITLE_ROOM = 170                                    # a string's title line
ANNOTATE_ROOM = 710                                 # a string's room for stale marks, a summary and the notes (brain_stale)


def _left(seconds):
    if seconds <= 0:
        return "expired"
    h, m = int(seconds // 3600), int(seconds % 3600 // 60)
    return "%dd %dh" % (h // 24, h % 24) if h >= 48 else "%dh %02dm" % (h, m)


DAY_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")       # whole (fullmatch): `$` would let a final newline through
CARD_MAX, CARD_LINE = 1000, 300                     # the review card, and one of its lines, in UTF-16 units
CARD_TITLE = "Review card (after compaction)"


def parse_day(s):
    """A `YYYY-MM-DD` day as a date; None for any other string and for a day the calendar does not have."""
    if not isinstance(s, str) or not DAY_RE.fullmatch(s):
        return None
    try:
        return datetime.date(int(s[:4]), int(s[5:7]), int(s[8:]))
    except ValueError:
        return None


def when(n):
    """A day `n` days ahead: `in 6 d`, `TOMORROW`, `TODAY`, `OVERDUE 2 d`."""
    return "TODAY" if n == 0 else "TOMORROW" if n == 1 else "in %d d" % n if n > 0 else "OVERDUE %d d" % -n


def review_text(it, n):
    """A goal's review part `n` days before its review day: `review 12-31`, or `review OVERDUE 3 d` once it has passed."""
    return "review OVERDUE %d d" % -n if n < 0 else "review %s" % it["review"][5:10]


def last_of(st, iid):
    """The item `iid` continues as at the end of its supersede chain (itself when it was never superseded)."""
    it, seen = st["items"].get(iid) if isinstance(iid, str) else None, set()
    while it is not None and it["status"] == "superseded" and it.get("superseded_by") in st["items"] and it["id"] not in seen:
        seen.add(it["id"])
        it = st["items"][it["superseded_by"]]
    return it["id"] if it is not None else iid


def successor(st, iid):
    """The live item that `iid` is, or continues as through its supersede chain; None when the chain ends closed, archived,
    queued or nowhere. A focus or a goal superseded keeps its meaning, so what pointed to it points to its successor."""
    end = last_of(st, iid)
    return end if (st["items"].get(end) or {}).get("status") == "live" else None


def focus_of(st, it):
    """The live focus a Next item or a running session is tied to (`--focus`), None when it has none or the focus is no
    longer live."""
    return successor(st, it.get("focus")) if st is not None and it.get("focus") else None


def goal_of(st, it):
    """The goal a focus points to: the live one its stored goal continues as, else the stored id."""
    g = it.get("goal")
    return (successor(st, g) if st is not None else None) or g


def units(text):
    """The length Claude Code counts a hook string in: UTF-16 code units, so an emoji or another character past U+FFFF is 2."""
    return len(text.encode("utf-16-le")) // 2


def cut_units(text, n):
    """`text` cut to at most `n` UTF-16 units, never inside a character."""
    if units(text) <= n:
        return text
    out, used = [], 0
    for c in text:
        used += 2 if ord(c) > 0xFFFF else 1
        if used > n:
            break
        out.append(c)
    return "".join(out)


def _joins(text, k):
    """Whether text[k] is part of the symbol shown before it: a combining mark (an NFD accent, a variation selector, a vowel
    sign), a skin tone, a tag, either side of a zero-width joiner, the second of a flag's pair, a Hangul vowel or final."""
    c, p = ord(text[k]), ord(text[k - 1])
    if unicodedata.category(text[k]) in ("Mn", "Mc", "Me"):
        return True
    if 0x1F3FB <= c <= 0x1F3FF or 0xE0020 <= c <= 0xE007F or 0x200D in (c, p) or 0x1160 <= c <= 0x11FF or 0xD7B0 <= c <= 0xD7FF:
        return True
    if 0x1F1E6 <= c <= 0x1F1FF:                     # regional indicators pair from the start of their run
        r = k
        while r > 0 and 0x1F1E6 <= ord(text[r - 1]) <= 0x1F1FF:
            r -= 1
        return (k - r) % 2 == 1
    return False


def cut_symbols(text, n):
    """`text` cut to at most `n` UTF-16 units, never inside a shown symbol (`_joins`); one symbol longer than that (a letter
    and its many marks): the plain cut."""
    k = cut = len(cut_units(text, n))
    while 0 < k < len(text) and _joins(text, k):
        k -= 1
    return text[:k or cut]


CONT = " (cont.)"


def titled(fmt, version, cap, body, part=""):
    """The title (which part, version, own size in UTF-16 units, cap) above `body`, the size counted with the title in it."""
    size = 0
    for _ in range(3):
        text = "\n".join([fmt % (part, version, "{:,}".format(size), "{:,}".format(cap))] + body) + "\n"
        if units(text) == size:
            break
        size = units(text)
    return text


def retitled(text):
    """A string of `render_strings` with its title's size counted again (the hook added marks to it): as `titled` counts."""
    head, nl, rest = text.partition("\n")
    for _ in range(3):
        new = _SIZE.sub(lambda m: " · {:,}/{} chars".format(units(text), m.group(1)), head, count=1)
        if new == head:
            break
        head, text = new, new + nl + rest
    return text


def queue(st, letter):
    """A section's overflow queue, head first."""
    return sorted((it for it in st["items"].values() if it["id"][0] == letter and it["status"] == "queued"),
                  key=lambda i: (i.get("queued", 0), int(i["id"][1:])))


def queue_counts(st):
    """[(letter, items waiting)] of the right brain's sections whose queue is not empty, in render order; one pass."""
    n = {}
    for it in st["items"].values():
        if it["status"] == "queued":
            n[it["id"][0]] = n.get(it["id"][0], 0) + 1
    return [(l, n[l]) for l in dict(HALVES)["right"] if n.get(l)]


def overflow_line(st):
    """The one injected line that counts the queues, None while every queue is empty."""
    counts = ["%s %d" % c for c in queue_counts(st)]
    return "Overflow queue: %s (in the log, not injected: brain overflow)" % ", ".join(counts) if counts else None


def budget(i):
    """Room for the body of string `i` (0-based): its title, the room the SessionStart pass adds to every string (marks and
    notes), string 1's lines of the hook and the last slot's line naming what was not injected are kept out of it."""
    return (STRING_MAX - TITLE_ROOM - ANNOTATE_ROOM - (FIRST_RESERVE if i == 0 else 0)
            - (LAST_RESERVE if i == SLOTS - 1 else 0))


def pack(groups, start):
    """The groups as chunks of lines, one chunk per string from string index `start`; a group moves whole, and a section that
    goes on in the next string gets its title again, marked ` (cont.)`."""
    chunks, used = [[]], 0
    for title, lines, opens in groups:
        size = sum(units(l) + 1 for l in lines)
        if chunks[-1] and used + size > budget(start + len(chunks) - 1):
            chunks.append([])
            used = 0
            if title and not opens:
                chunks[-1].append(title + CONT)
                used += units(title + CONT) + 1
        chunks[-1].extend(lines)
        used += size
    return chunks


def half_of(letter):
    return "left" if letter in LEFT_LETTERS else "right"


def fit_items(head, items, sep, cap=CARD_LINE):
    """`head` and as many of `items` as fit `cap` UTF-16 units (a card line), then ` +N` for the rest."""
    line, shown = head, 0
    for i, x in enumerate(items):
        rest = len(items) - i - 1
        cand = line + (sep if shown else "") + x
        if units(cand) + (units(" +%d" % rest) if rest else 0) > cap:
            break
        line, shown = cand, shown + 1
    return line + (" +%d" % (len(items) - shown) if shown < len(items) else "")


FOCUS_FILE_MAX = 4096                               # bytes of a focus's counts file read: its JSON is a few hundred
FOCUS_TIME_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}")


def card_text(lines, title=CARD_TITLE):
    """The card in string 1 after a compaction (or, with another `title`, the extension block of another start): its title,
    then each line while the whole stays ≤ CARD_MAX units; the lines past it become one `(+N lines: brain doctor)`."""
    lines = ["- " + l for l in lines] or ["- nothing to review"]
    out, used = [title], units(title) + 1
    for i, l in enumerate(lines):
        rest = len(lines) - i - 1
        if used + units(l) + 1 + (units("(+%d lines: brain doctor)" % rest) + 1 if rest else 0) > CARD_MAX:
            out.append("(+%d lines: brain doctor)" % (len(lines) - i))
            break
        out.append(l)
        used += units(l) + 1
    return "\n".join(out) + "\n"
