"""The render of the two halves: an item's lines, the quote, Done, the groups of a half, the strings and the review card's lines."""
import contextlib
import datetime
import json
import os
import time

from brain_store_parts.domain.limits import (
    DONE_LETTERS, DONE_SHOWN, DONE_TITLE, FIELD_MAX, FOCUSED, HALVES, LAST_RESERVE, SECTIONS, SLOTS, STRING_MAX, WARN_RATIO)
from brain_store_parts.domain.layout import (
    CARD_LINE, CONT, _left, cut_symbols, cut_units, fit_items, focus_of, goal_of, half_of, last_of, overflow_line, pack,
    parse_day, queue_counts, review_text, titled, units, when)
from brain_store_parts.domain.itemrules import live, session_focus
from brain_store_parts.app.textguard import clean_line
from brain_store_parts.app.config import cap, conf, now_iso, parse_iso

# Set by brain_store.py when it loads: its handle and the names kept there that these read.
S = None
TITLE_SET = None
backup_card = None
focus_counts = None

QUOTED = ("G", "D", "P", "R")                       # the kinds that store the owner's words (a quote line under the item)
TEXT_CEIL = 1000                                    # the render never cuts a stored text shorter than this
LINE_EXTRA = 60                                     # an item line: its text, then the id, the date and the links' tail
GOAL_EXTRA = 50                                     # a goal's line also carries its review day and scope
QUOTE_SHOWN = 120                                   # a pin's quote line: `  "<quote>" · <where>`, ≤ 187 characters
QUOTE_LONG = 300                                    # a goal's, a focus's or a request's quote line: ≤ 367 characters
DONE_WINDOW = 86400                                 # seconds a closed item stays in Done
DUE_AHEAD = 7                                       # days before its due day that a request is named on the Due line
CARD_FOCUS = 3                                      # focus ids named per goal on the card, then a count: every goal shows


def today(now=None):
    """Today's date in UTC, the zone every time of the brain is in."""
    return datetime.datetime.fromtimestamp(time.time() if now is None else now, datetime.timezone.utc).date()


def days_to(day, now):
    """Days from today (UTC) to `day`: 0 on the day, negative after it; None for a malformed day or none."""
    d = parse_day(day)
    return None if d is None else (d - today(now)).days


def review_part(it, now):
    """A goal's review part at `now`; "" when it holds no review day."""
    n = days_to(it.get("review"), now)
    return "" if n is None else review_text(it, n)


def text_max(letter):
    """An item's text cap: the configuration's `text_caps` for its letter, else its `text_max`."""
    c = conf()
    return c["text_caps"].get(letter, c["text_max"])


def line_max(letter):
    return text_max(letter) + LINE_EXTRA + (GOAL_EXTRA if letter == "G" else 0)


_TAGGED = []                                        # doctor renders as an older brain did (older_tags)
_UNFOCUSED = []                                     # doctor renders as a brain before the focus rule did (older_focus)


@contextlib.contextmanager
def older_tags():
    """Render a session line as a brain of log format 6 did before the tags left the kit: `goal G1 · ` (`goal G1 (retired) · `)
    or `no goal · ` before `since`, from the fields it wrote, which the fold keeps. Only doctor renders so, to tell an older
    hot.md from an edit."""
    _TAGGED.append(True)
    try:
        yield
    finally:
        _TAGGED.pop()


@contextlib.contextmanager
def older_focus():
    """Render as a brain before the focus rule did: no `[opened by the session]` on a focus, no `[P1]` on a running session,
    sessions by id. Only doctor renders so, to tell such a brain's hot.md from an edit."""
    _UNFOCUSED.append(True)
    try:
        yield
    finally:
        _UNFOCUSED.pop()


def item_line(it, now, st=None, review=None):
    """`- X5 <text> · since 10-31` and the links that fit the line cap. The stored text is never cut under TEXT_CEIL: a cap
    lowered in the configuration applies to new writes, not to what is already written. A goal shows its review day and
    scope, a focus its goal, a request its due day; with the state `st`, a Next item or a running session tied to a live
    focus starts `[P1]`, and a focus the session opened `[opened by the session]`.
    `review` replaces a goal's review part (render_key tries the forms an earlier render could have shown)."""
    letter = it["id"][0]
    text = clean_line(it["text"])[:TEXT_CEIL]
    if letter == "W" and it.get("expires"):
        ts = parse_iso(it["expires"]) or 0
        date = "until %s (%s)" % (now_iso(ts)[5:16].replace("T", " ") + "Z", _left(ts - now))
    else:
        date = "since %s" % str(it.get("created", ""))[5:10]
    if letter == "T":
        date += " (hits %d)" % it.get("hits", 0)
    tag = ""
    if letter == "G":
        scope = "scope %s" % it["scope"] if isinstance(it.get("scope"), str) else ""
        date = " · ".join(x for x in (review_part(it, now) if review is None else review, scope, date) if x)
    elif letter == "D" and it.get("scope") == "global":   # a decision with none, or `project`, is the project's: not shown
        date = "scope global · %s" % date
    elif letter == "W":                             # before the time left, which render_key finds by its last " ("
        date = "%s · %s" % ("lowers %s%s" % (", ".join(it["lowers"]), "; excludes " + ", ".join(it["excludes"])
                                              if it.get("excludes") else "") if it.get("lowers") else "lowers no signing", date)
    elif letter == "P" and isinstance(it.get("goal"), str):
        g = last_of(st, it["goal"]) if st is not None else it["goal"]    # the goal it continues as, live or retired
        retired = st is not None and (st["items"].get(g) or {}).get("status") != "live"
        date = "goal %s%s · %s" % (g, " (retired)" if retired else "", date)
    elif letter == "S" and _TAGGED and isinstance(it.get("goal"), str):
        g = last_of(st, it["goal"]) if st is not None else it["goal"]
        date = "goal %s%s · %s" % (g, " (retired)" * (st is not None and (st["items"].get(g) or {}).get("status") != "live"), date)
    elif letter == "S" and _TAGGED and isinstance(it.get("no_goal"), str):
        date = "no goal · %s" % date
    elif letter == "R" and parse_day(it.get("due")):
        date = "due %s · %s" % (it["due"][5:10], date)
    elif letter in FOCUSED and not (letter == "S" and _UNFOCUSED):
        f = focus_of(st, it)
        tag = "[%s] " % f if f else ""
    if session_focus(it) and not _UNFOCUSED:        # first after the id: no text of its own can read as the owner's words
        tag = "[opened by the session] "
    line = "- %s %s%s · %s" % (clean_line(it["id"]), tag, text, clean_line(date))
    return line + links_tail(units(line), it)


def links_tail(used, it):
    """The ` · links …` tail of an item line whose first `used` UTF-16 units are written: as many links as fit, then `+N`."""
    links = [clean_line(l) for l in it.get("links") or []]
    if not links:
        return ""
    cap = line_max(str(it.get("id", ""))[:1])
    shown = []
    for i, l in enumerate(links):
        rest = len(links) - i - 1
        cand = " · links " + ", ".join(shown + [l]) + (" +%d" % rest if rest else "")
        if used + units(cand) > cap:
            break
        shown.append(l)
    more = len(links) - len(shown)
    tail = " · links " + ", ".join(shown) + (" +%d" % more if more else "") if shown else " · links +%d" % more
    return tail if used + units(tail) <= cap else ""


def quote_line(it):
    """The line under an item with the owner's words: `  "<quote>" · <where, ≤ 30>`, the quote cut for room only, at 120 under
    a pin and at 300 under a goal, a focus or a request (`brain show` prints it whole); None when its source holds no quote (an
    owner supersede of a pin stores none)."""
    src = it.get("source") if isinstance(it.get("source"), dict) else {}
    q = clean_line(src.get("quote") or "") if it["id"][0] in QUOTED else ""
    if not q.strip():
        return None
    shown = QUOTE_SHOWN if it["id"][0] == "D" else QUOTE_LONG
    if units(q) > shown:                            # in UTF-16 units, as Claude Code counts the string
        q = cut_symbols(q, shown - 1) + "…"
    where = cut_symbols(clean_line(src.get("where") or ""), S.WHERE_SHOWN)
    return '  "%s"%s' % (q, " · " + where if where.strip() else "")


def blocks_line(it):
    """A queue item's `  blocks: …` line, None for one that names nothing (an item an older brain wrote)."""
    b = clean_line(it.get("blocks") or "") if it["id"][0] == "Q" and isinstance(it.get("blocks"), str) else ""
    return "  blocks: %s" % cut_symbols(b, FIELD_MAX["blocks"]) if b.strip() else None


def goal_lines(it):
    """A goal's `  done when: …` and `  not doing: …` lines (each stored ≤ 200 units)."""
    return ["  %s: %s" % (label, cut_symbols(clean_line(it[key]), FIELD_MAX["done"]))
            for key, label in (("done", "done when"), ("not_doing", "not doing")) if isinstance(it.get(key), str)]


def done_items(st, now):
    """The R, N, X, S and Q items the log closed (`close` or `link-close`) in the last DONE_WINDOW seconds, newest first."""
    out = []
    for it in st["items"].values():
        t = parse_iso(it.get("retired") or "")
        if it["id"][0] in DONE_LETTERS and it["status"] == "closed" and t is not None and now - t < DONE_WINDOW:
            out.append((-t, -it["touched"], it["id"], it))
    return [x[3] for x in sorted(out)]


def done_line(it):
    """`- X5 owner/name#N a1b2c3d4e5f6 · <text>`: what closed it first (each anchor and merge commit of a link-close, else
    the close's pointer), the text last, so a long text is what the line cap cuts."""
    ln = it.get("linked")
    if isinstance(ln, dict):
        head = ", ".join(clean_line(a.get("anchor") or "") + (" " + clean_line(a["sha"]) if a.get("sha") else "")
                         for a in ln.get("anchors") or [] if isinstance(a, dict))
    else:
        head = clean_line(it.get("pointer") or "")
    return cut_units("- %s%s · %s" % (clean_line(it["id"]), " " + head if head else "", clean_line(it["text"])), line_max(it["id"][0]))


def done_lines(st, now):
    done = done_items(st, now)
    out = [done_line(it) for it in done[:DONE_SHOWN]]
    if len(done) > DONE_SHOWN:
        out.append("(+%d more: brain doctor)" % (len(done) - DONE_SHOWN))
    return out


HALF_TITLES = {"left": "## Brain · left brain%s v%d · %s/%s chars   (the owner's: change only with `brain owner`, through "
                       "the dialog)",
               "right": "## Brain · right brain%s v%d · %s/%s chars   (change only with `brain op`; Done is derived)"}
MATRIX_LINE = "Matrix: `brain matrix`"


def due_line(st, now):
    """`Due: R5 OVERDUE 2 d (10-29) · R3 TOMORROW (11-01) · R4 in 6 d (11-06)`: the live requests due within DUE_AHEAD days or
    past due, soonest first; None when there is none."""
    rows = []
    for it in live(st, "R"):
        n = days_to(it.get("due"), now)
        if n is not None and n <= DUE_AHEAD:
            rows.append((n, int(it["id"][1:]), "%s %s (%s)" % (it["id"], when(n), it["due"][5:10])))
    return "Due: " + " · ".join(r[2] for r in sorted(rows)) if rows else None


def item_groups(st, letter, now):
    """Each live item of a section, as one group: its line, the quote line of an item that holds the owner's words, and a goal's
    done and not-doing lines. By id, except Next and Sessions: the items tied to a live focus first, by the focus's id, then the
    rest."""
    def order(it):
        f = focus_of(st, it) if letter == "X" or (letter == "S" and not _UNFOCUSED) else None
        return (0, int(f[1:]), int(it["id"][1:])) if f else (1, 0, int(it["id"][1:]))

    out = []
    for it in sorted((i for i in st["items"].values() if i["id"][0] == letter and i["status"] == "live"), key=order):
        q, b = quote_line(it), blocks_line(it)
        out.append([item_line(it, now, st)] + ([q] if q else []) + ([b] if b else []) + (goal_lines(it) if letter == "G" else []))
    return out


def half_groups(st, half, now):
    """[(section title or None, [lines], whether the group opens its section)] of one half in render order: a section's title
    rides with its first item (alone when the section is empty), so a title never ends a string."""
    out = []

    def section(title, groups):
        out.append((title, [title] + (groups[0] if groups else []), True))
        out.extend((title, g, False) for g in groups[1:])

    if half == "right":
        for line in (due_line(st, now), overflow_line(st)):
            if line:
                out.append((None, [line], True))
    for letter in dict(HALVES)[half]:
        if letter == "F":                           # Done sits between Traps and Facts
            section(DONE_TITLE, [[l] for l in done_lines(st, now)])
        section(dict(SECTIONS)[letter], item_groups(st, letter, now))
    if half == "left":
        out.append((None, [MATRIX_LINE], True))
    return out


def render_strings(st, now=None, limit=None):
    """[(half, text)]: the left brain's strings, then the right brain's, at least one each, every section's title shown. Each
    string is ≤ STRING_MAX units once the SessionStart pass has added its lines. With `limit`, the strings past it are dropped,
    and the last one kept ends with a line naming how many lines and which sections were not injected."""
    now = time.time() if now is None else now
    out = []                                        # (half, which string of it, body lines); titled last
    for half, _ in HALVES:
        chunks = pack(half_groups(st, half, now), len(out))
        out += [(half, ", %d of %d" % (k, len(chunks)) if len(chunks) > 1 else "", body) for k, body in enumerate(chunks, 1)]
    if limit and len(out) > limit:
        lines, names = 0, []
        for _, _, body in out[limit:]:
            for line in body:
                lines += 1
                base = line[:-len(CONT)] if line.endswith(CONT) else line
                if base in TITLE_SET and base not in names:
                    names.append(base)
        half, part, body = out[limit - 1]
        tail = "[brain: %d more lines not injected%s; brain render shows them]" % (lines, ": " + ", ".join(names) if names else "")
        out = out[:limit - 1] + [(half, part, body + [tail[:LAST_RESERVE - 1]])]   # inside the title's size
    return [(half, titled(HALF_TITLES[half], st["version"], STRING_MAX, body, part)) for half, part, body in out]


def render_all(st, now=None):
    """hot.md and `brain render`: every string, none dropped, one blank line between them."""
    return "\n".join(text for _, text in render_strings(st, now))


def half_empty(st, half, now=None):
    """Nothing live or queued of the half's kinds, and for the right brain nothing in Done: SessionStart leaves the right
    brain's strings out unless one has a note (the left brain opens string 1, which is always printed)."""
    letters = dict(HALVES)[half]
    if any(it["status"] in ("live", "queued") and it["id"][0] in letters for it in st["items"].values()):
        return False
    return half != "right" or not done_items(st, time.time() if now is None else now)


def memory_line(st, now):
    """The card's line while the hot memory's strings (both halves, as rendered for SessionStart; a load's marks are not
    counted) pass `memory_target` UTF-16 units: the total, the target and the three live right-brain items whose lines take
    the most, a tie in section order then by id number; None at or under the target."""
    import brain_stale
    strings = render_strings(st, now, limit=SLOTS)
    total, target = sum(units(text) for _, text in strings), conf()["memory_target"]
    if total <= target:
        return None
    order = [letter for letter, _ in SECTIONS]
    sizes = [(n, i) for i, n in brain_stale.item_units(strings).items()
             if st["items"].get(i, {}).get("status") == "live" and half_of(i[0]) == "right"]
    top = ["{} {:,}".format(i, n) for n, i in sorted(sizes, key=lambda x: (-x[0], order.index(x[1][0]), int(x[1][1:])))[:3]]
    return "memory: {:,} of {:,} chars".format(total, target) + ("; largest: " + ", ".join(top) if top else "")


def card_lines(st, now, stale=(), loss=None, ops=None, d=None):
    """The lines of the review card this brain computes, what needs action first: the hot memory past its target
    (memory_line), the sections at 85 % of their caps or over, the live items whose anchors closed (`stale`:
    [(id, "owner/name#N merged")]), the overflow queue, the record due and a backup that fails or falls behind (both from the
    state directory `d`), the live Next items and sessions tied to no live focus; then one line per live goal (its review day,
    the live focus that points to it and, with the log's `ops`, its last progress), the dormant items, the SOUL codes, the
    loss score of the last compaction logged (`loss`: (score or None, its time) or None) and, last of these, one counts line
    per live focus (from the session's project, see focus_counts). Without `ops`, no ledger line. An extension's lines follow
    these (brain_ext.start_lines)."""
    out = []
    led = None
    if ops is not None:
        import brain_ledger
        led = brain_ledger.card(st, ops, now, d)
    mem = memory_line(st, now)
    if mem:
        out.append(mem)
    count = {letter: len(live(st, letter)) for letter, _ in SECTIONS}
    over = ["%s %d/%d" % (title.split(" (")[0], count[letter], cap(letter)) for letter, title in SECTIONS
            if count[letter] >= WARN_RATIO * cap(letter)]
    if over:
        out.append(fit_items("sections over 85 %: ", over, ", "))
    if stale:
        out.append(fit_items("anchors closed: ", ["%s %s" % (clean_line(i), clean_line(a)) for i, a in stale], " · "))
    q = ["%s %d" % c for c in queue_counts(st)]
    if q:
        out.append(fit_items("overflow queue: ", q, ", "))
    if led and led["record"]:
        out.append(led["record"])
    late = backup_card(d, now) if d else None
    if late:
        out.append(late)
    loose = [it["id"] for letter in FOCUSED for it in sorted(live(st, letter), key=lambda i: int(i["id"][1:]))
             if not focus_of(st, it)]
    if loose:                                       # attach each to its focus, defer it or drop it
        out.append(fit_items("work with no focus: ", loose, ", "))
    focus = sorted(live(st, "P"), key=lambda i: int(i["id"][1:]))
    for g in sorted(live(st, "G"), key=lambda i: int(i["id"][1:])):
        n = days_to(g.get("review"), now)
        mine = [p["id"] for p in focus if goal_of(st, p) == g["id"]]
        named = " ".join(mine[:CARD_FOCUS]) + (" +%d" % (len(mine) - CARD_FOCUS) if len(mine) > CARD_FOCUS else "")
        parts = ["%s review %s" % (g["id"], when(n) if n is not None else "not set"), "focus " + named if mine else "no focus"]
        parts += list(led["goals"].get(g["id"], ())) if led else []
        out.append(cut_units(" · ".join(parts), CARD_LINE))
    if led and led["dormant"]:
        out.append(led["dormant"])
    if led and led["soul"]:
        out.append(led["soul"])
    if loss and loss[0] == LOSS_PENDING:
        out.append("loss score of this compaction: not logged yet (brain doctor shows it)")
    elif loss:
        score, t = loss
        out.append("loss score of the last compaction logged: %s (%s)" % (
            "%.2f" % score if score is not None else "none (no anchor or no summary)", t[5:16].replace("T", " ")))
    out += focus_counts([p["id"] for p in focus])
    return out


LOSS_PENDING = "pending"                            # last_loss: this session's compaction has no score logged yet


def last_loss(d, sid=None):
    """(loss score or None, its time) of the Episode Log's last `compact` line, None when it has none. With `sid` (the card,
    at SessionStart:compact, which Claude Code usually runs before PostCompact logs this compaction's): that session's last
    `compact` line, or (LOSS_PENDING, its time) when a `pre-compact` line of that session follows it, so the card never shows
    the previous compaction's score as this one's; a session with neither line reads the last of any session."""
    try:
        with open(os.path.join(d, "episodes.jsonl"), "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 262144))
            data = f.read()
    except OSError:
        return None
    lines = []
    for b in reversed(data.split(b"\n")):
        try:
            o = json.loads(b)
        except ValueError:
            continue
        if isinstance(o, dict) and o.get("kind") in ("compact", "pre-compact") and isinstance(o.get("t"), str) and parse_iso(o["t"]):
            lines.append(o)
    mine = [o for o in lines if sid and o.get("session") == sid]
    for o in mine or lines:
        if o["kind"] == "pre-compact" and mine:
            return LOSS_PENDING, o["t"]
        if o["kind"] == "compact":
            score = o.get("loss")
            return (score if isinstance(score, (int, float)) and not isinstance(score, bool) else None), o["t"]
    return None
