"""The writes of `brain op`: the budget and the caps, each field's check, and one function per op."""
import json
import os
import re
import time

from brain_store_parts.domain.limits import (
    CLOSES_LETTERS, FOCUSED, KINDS, LEFT_LETTERS, SECTIONS, SESSION_SOURCE, STATUS_LETTERS, WARN_RATIO)
from brain_store_parts.domain.records import dumps, empty_state
from brain_store_parts.domain.layout import parse_day, queue
from brain_store_parts.domain.itemrules import chain_root, changed, link_reason, live, moved, next_id, notes_text, with_closes
from brain_store_parts.app.textguard import check_list, check_text
from brain_store_parts.app.places import by, check_caller, check_writer, claim_op, session_id
from brain_store_parts.app.config import cap, check_config, ensure_dir, now_iso, parse_iso, quote_max
from brain_store_parts.app.render import text_max
from brain_store_parts.app.logfold import apply, fold, load
from brain_store_parts.app.installed import extensions

# Set by brain_store.py when it loads: its handle and the names kept there that these read.
KIND_OF = None
O_BINARY = None
Refused = None
S = None
caches_after_append = None
ext_options = None
locked = None
quote_like = None
verify = None
why = None

OWNER_LETTERS = ("G", "D", "W")
OP_LETTERS = ("P", "R", "N", "X", "T", "S", "Q", "F")   # the kinds `brain op` closes, supersedes and touches
CLOSES_MAX = 2                                      # `closes` anchors of one item
LOCK_WAIT = 1.0                                     # seconds a SessionStart waits for the lock: to read, then to close by a link
BUDGET_N, BUDGET_WINDOW = 5, 30 * 60                # retirements per session in any 30 minutes
SHRINK_MIN = 0.6                                    # supersede keeps ≥ 60% of the first item of its chain


def budget_used(st, session, now):
    return sum(1 for r in st["retirements"]
               if r["session"] == session and now - (parse_iso(r["t"]) or 0) < BUDGET_WINDOW)


def cap_warning(letter, n):
    """The 85 % line once a section holds `n` live items, None under it (or over the cap: a lowered cap demotes nothing)."""
    c = cap(letter)
    return "warning: %s at %d of %d" % (dict(SECTIONS)[letter], n, c) if WARN_RATIO * c <= n <= c else None


def check_cap(st, letter):
    """One more item of a left-brain section: refused at its cap, naming the least recently touched items, since the left brain
    has no overflow and the owner chooses what to retire or promote. Returns the 85 % warning, or None. A right-brain section
    never refuses: its add goes into the overflow queue (`placement`)."""
    cur = live(st, letter)
    if letter in LEFT_LETTERS and len(cur) >= cap(letter):
        raise Refused(1, "%s holds %d of %d live items, and the left brain has no overflow: ask the owner which to retire "
                         "(`brain owner unpin`) or move out to a pointer (`brain owner promote`); least recently touched: %s"
                      % (dict(SECTIONS)[letter], len(cur), cap(letter), ", ".join(it["id"] for it in cur[:5])))
    return cap_warning(letter, len(cur) + 1)


def moves_up(st, letter, live_after, place=None):
    """The ids that move from a section's overflow queue to live, head first, while the section would hold fewer than its cap
    with `live_after` live items. `place` (old id, new id or None): the old item's place in the queue goes to the new one, or
    is left (a close)."""
    q = [it["id"] for it in queue(st, letter)]
    if place:
        q = [place[1] if x == place[0] else x for x in q if x != place[0] or place[1]]
    return q[:max(0, cap(letter) - live_after)]


def placement(st, letter, iid):
    """(op name, the ids that move up, the line to print) of a new item `iid` of a right-brain section. It is queued when the
    section is at its cap once the queue's head has moved up, or when items still wait in the queue: first in, first out."""
    n = len(live(st, letter))
    up = moves_up(st, letter, n)
    waiting = len(queue(st, letter)) - len(up)
    if waiting or n + len(up) >= cap(letter):
        return "overflow-add", up, "queued %s (%s holds %d of %d; %d queued before it; not injected until it moves up)" % (
            iid, dict(SECTIONS)[letter], n + len(up), cap(letter), waiting)
    warn = cap_warning(letter, n + len(up) + 1)
    return "add", up, "added %s%s" % (iid, "\n" + warn if warn else "")


def get_item(st, iid, letters):
    """A live or queued item of `letters` (a queued item can be closed, superseded, touched and hit)."""
    it = st["items"].get(iid)
    if it is not None and it["status"] == "queued" and it["id"][0] in letters:
        return it
    return get_live(st, iid, letters)


def get_live(st, iid, letters):
    it = st["items"].get(iid)
    if it is None or it["status"] != "live":
        raise Refused(1, "%s is not a live item" % iid)
    if it["id"][0] not in letters:
        if it["id"][0] in OWNER_LETTERS:
            raise Refused(1, "%s is an owner item: only `brain owner …`, through the permission dialog, changes it" % iid)
        raise Refused(1, "%s is not an owner item; use `brain op`" % iid)
    return it


def episode_line(d, session, kind, **fields):
    """Append one line to the Episode Log, `episodes.jsonl` (append-only, 0600, one write per line)."""
    ensure_dir(d)
    line = dict(fields, t=now_iso(), kind=kind, session=session or None)
    # shortcut: Windows appends by a seek then a write, so two hooks writing at the same instant can overwrite one line (every
    # reader skips a line that is not JSON); take the store lock here if lost episodes ever matter
    fd = os.open(os.path.join(d, "episodes.jsonl"), os.O_WRONLY | os.O_APPEND | os.O_CREAT | O_BINARY, 0o600)
    try:
        os.write(fd, (dumps(line) + "\n").encode("utf-8"))
    finally:
        os.close(fd)


def anchor_warning(letter, anchors):
    """"\nwarning: …" when the anchors of the item just written (its id letter) hold a bare #N that no default repository can
    resolve, else "". Only the kinds the stale check reads are warned about. A hint, never a refusal: whatever goes wrong here,
    the write stands."""
    try:
        import brain_stale
        w = brain_stale.bare_warning(anchors) if letter in brain_stale.LETTERS else ""
    except Exception:  # noqa: BLE001
        return ""
    return "\n" + w if w else ""


def closes_list(letter, values):
    """The `--closes` anchors of an item whose id letter is `letter`, each as `owner/name#N`, duplicates dropped. Refused (64)
    for a kind that never closes by a link, a bare `#N` or any other form, and more than CLOSES_MAX."""
    if not values:
        return []
    if letter not in CLOSES_LETTERS:
        raise Refused(64, "--closes is for a Now, Next, session, queue or request item: a goal, decision or window is the "
                          "owner's to retire, and a focus, a trap or a fact is closed by hand")
    import brain_stale
    out = []
    for v in values:
        a = brain_stale.closes_form(v)
        if a.lower() not in [o.lower() for o in out]:
            out.append(a)
    if len(out) > CLOSES_MAX:
        raise Refused(64, "at most %d --closes: name the issue or PR whose close means this item is done" % CLOSES_MAX)
    check_list("anchor", out)
    return out


def closes_seen(named, kept=()):
    """The write-time lookup of `closes` anchors: the lines to print. `named` are new to the item: Refused(1) for a 404 or one
    already done. `kept` the item already names (carried over or named again): one already done is a warning, since the new
    item may close at the next writer SessionStart."""
    if not named and not kept:
        return ""
    import brain_stale
    return "".join("\n" + l for l in brain_stale.closes_check(named, kept))


def peek(iid=None, letter=None):
    """The checks a write makes, run once before a slow lookup so that it is not paid for a write that would be refused: a
    Claude Code session, the writer, a live item `iid` of `brain op`, room for one more `letter`. Returns the state read, under
    the lock (a read between another write's line and its head would see a log that does not match)."""
    check_caller()
    check_config()
    d = S.state_dir()
    st = empty_state()
    if os.path.isdir(d):                             # no state yet: nothing to read, and no directory to create
        with locked(d):
            _, st = load(d)
    check_writer(st)
    if iid:
        get_item(st, iid, OP_LETTERS)
    if letter:
        check_cap(st, letter)
    return st


def layer_args(letter, quote, where, goal, focus, due, done=None):
    """Refuse (64) an option of a focus, a request or a Next item on another kind, or one a focus or a request needs left out;
    check the owner's words (1: no rule of the dialog applies to them, only the text guards and `quote_max`, and a longer
    quote is refused, never cut). A focus without the owner's words is one the session opens: it names its goal and when it
    is done. Returns the source of the item's words."""
    if letter == "R" or (letter == "P" and (quote is not None or where is not None)):
        if quote is None or where is None:
            raise Refused(64, "a %s carries the owner's words: --owner-quote Q (verbatim) and --where W"
                          % ("focus" if letter == "P" else "request"))
        check_text("quote", quote, cap=quote_max())
        check_text("where", where)
    elif quote is not None or where is not None:
        raise Refused(64, "--owner-quote and --where are for a focus or a request (the owner's own items go through `brain owner`)")
    elif letter == "P" and (goal is None or done is None):
        gone = [o for o, v in (("--goal G1", goal), ("--done-when D", done)) if v is None]
        try:
            check_text("done when", done, required=done is not None, cap=quote_max())
        except Refused as e:                        # a done when given but unusable is named with the missing goal
            gone.append(e.msg)
        raise Refused(64, "a focus the session opens names its live goal and when it is done; missing: %s (a focus in the "
                      "owner's words takes --owner-quote Q --where W)" % ", ".join(gone))
    if (goal is not None) != (letter == "P"):
        raise Refused(64, "a focus points to one goal: --goal G1 (for a focus)")
    if goal is not None and not (goal[:1] == "G" and S.ID_RE.fullmatch(goal)):
        raise Refused(64, "--goal must name a goal, like G1")
    check_focus_due(letter, focus, due)
    return dict(SESSION_SOURCE, quote=quote, where=where) if quote is not None else dict(SESSION_SOURCE)


JIRA_RX = re.compile(r"[A-Z][A-Z0-9_]+-[1-9][0-9]*")   # a Jira issue key like ABC-12: the shape of an intent's `jira:` (kb.py)
JIRA_MAX = 40                                       # a stored key is short; this keeps a long one out of the log


def check_jira(jira, ok, noun):
    """A `jira` key is for the kinds named in `noun` (`ok`: the letter that takes it); a malformed one is refused (64): the
    stored value is never synced, never sent, only shown."""
    if jira is None:
        return
    if not ok:
        raise Refused(64, "--jira is for %s" % noun)
    if len(jira) > JIRA_MAX or not JIRA_RX.fullmatch(jira):
        raise Refused(64, "--jira must be a Jira issue key like ABC-12 (capital letters, digits or _, a hyphen, a number from 1; "
                          "at most %d characters)" % JIRA_MAX)


def check_focus_words(letter, done, not_doing):
    """A focus's `done when` and `not doing`, stored whole like the quote (its text guards and `quote_max`): the owner's words
    on a focus in the owner's words, the session's on one it opened; 64 on another kind."""
    if letter != "P" and (done is not None or not_doing is not None):
        raise Refused(64, "--done-when and --not-doing are for a focus")
    check_text("done when", done, required=done is not None, cap=quote_max())
    check_text("not doing", not_doing, required=not_doing is not None, cap=quote_max())


def check_focus_due(letter, focus, due):
    """`--focus` names a focus on a Next item or a running session, `--due` a day of the calendar on a request (64 otherwise)."""
    if focus is not None and not (letter in FOCUSED and focus[:1] == "P" and S.ID_RE.fullmatch(focus)):
        raise Refused(64, "--focus P1 ties a Next item or a running session to a focus (for next and session only)")
    if due is not None and not (letter == "R" and parse_day(due)):
        raise Refused(64, "--due YYYY-MM-DD (a day of the calendar) is for a request")


def check_points(st, letter, goal=None, focus=None):
    """A focus points to a live goal, a Next item or a running session to a live focus (1 otherwise)."""
    for iid, want, noun in ((goal, "G", "goal"), (focus, "P", "focus")):
        if iid is not None and (st["items"].get(iid) or {}).get("status") != "live":
            raise Refused(1, "%s is not a live %s: a %s points to one that is" % (
                iid, noun, "focus" if want == "G" else "running session" if letter == "S" else "Next item"))


def ext_check(verb, kind, given, op, d, st, ops, texts):
    """(texts for the sensitive filter, note lines) of the extensions' checks of this write, under the lock, after brain's
    own (`texts`, the write's own, pass the sensitive filter first); ([], []) and no import when no extension checks anything."""
    if not extensions():
        return [], []
    import brain_ext
    return brain_ext.check(verb, kind, given, op, d, st, ops, texts)


def check_blocks(letter, blocks, required=True):
    """A queue item names the work it blocks until the owner acts: refused (64) without it on an add, and on any other
    kind; checked as a text of at most 200."""
    if letter != "Q":
        if blocks is not None:
            raise Refused(64, "--blocks is for a queue item: the work it blocks until the owner acts")
        return
    if blocks is None:
        if required:
            raise Refused(64, "a queue item names the work it blocks until the owner acts: --blocks B (an owner/name#N in it "
                              "is checked); what blocks nothing is a Next item or an issue, not the owner queue")
        return
    check_text("blocks", blocks)


def op_add(kind, text, links, anchors, expires, closes=(), quote=None, where=None, goal=None, focus=None, due=None,
           extopts=None, done=None, not_doing=None, jira=None, blocks=None):
    letter = KINDS.get(kind)
    if letter is None:
        raise Refused(64, "--kind must be one of %s" % ", ".join(KINDS))
    closes = closes_list(letter, list(closes))
    if letter in OWNER_LETTERS:
        raise Refused(1, "a %s is an owner item: only `brain owner add`, through the permission dialog, writes one" % kind)
    given, left = ext_options("add", kind, extopts, {"--goal": goal, "--focus": focus, "--due": due})
    goal, focus, due = left["--goal"], left["--focus"], left["--due"]
    source = layer_args(letter, quote, where, goal, focus, due, done)
    check_blocks(letter, blocks)
    check_focus_words(letter, done, not_doing)
    check_jira(jira, letter == "P", "a focus (a goal's goes through `brain owner add`)")
    check_text("text", text, cap=text_max(letter))
    check_list("link", links)
    anchors = with_closes(anchors, closes)
    check_list("anchor", anchors)
    if expires is not None and parse_iso(expires) is None:
        raise Refused(64, "--expires must be like 2026-10-17T22:00:00Z")
    seen = ""
    if closes:
        check_points(peek(letter=letter), letter, goal, focus)   # before a lookup that may take its 2 seconds
        seen = closes_seen(closes)

    def build(d, st, ops):
        check_points(st, letter, goal, focus)
        iid = next_id(st, letter)
        name, up, line = placement(st, letter, iid)
        item = {"id": iid, "kind": kind, "pinned": False, "text": text, "source": source,
                "expires": expires, "links": links, "anchors": anchors, "supersedes": None}
        if closes:
            item["closes"] = closes
        item.update({k: v for k, v in (("goal", goal), ("focus", focus), ("due", due), ("done", done),
                                       ("not_doing", not_doing), ("jira", jira), ("blocks", blocks)) if v is not None})
        op = {"op": name, "item": item}
        if up:
            op["promote"] = up
        own = [text, quote, where, done, not_doing, blocks] + links + anchors     # every text the filter must see
        texts, notes = ext_check("add", kind, given, op, d, st, ops, own)
        return (op, own + texts,
                line + moved(up) + seen + anchor_warning(letter, anchors) + notes_text(notes), None)
    return S.write(build, ops_too=True)


def op_close(iid, reason, pointer, bulk, extopts=None):
    check_text("reason", reason)
    check_text("pointer", pointer, required=False)
    given, _ = ext_options("close", KIND_OF.get(iid[:1]), extopts, {})

    def build(d, st, ops):
        it = get_item(st, iid, OP_LETTERS + ("W",))    # a window too: ending it only narrows what the session may do
        if iid[0] == "R" and not pointer:
            raise Refused(1, "a request closes only with --pointer to what answered it (a PR, a SHA, a file, a message): the "
                             "owner asked for it")
        if iid[0] == "P" and not pointer:
            raise Refused(1, "a focus closes only with --pointer to what met its done when (a PR, a SHA, a file, a message), "
                             "or to the owner's words that retired it")
        if not bulk and iid[0] != "W" and budget_used(st, session_id(), time.time()) >= BUDGET_N:    # ending a window: never budgeted
            raise Refused(1, "retirement budget: %d retirements in 30 minutes already; add --bulk (logged) if this is a "
                             "deliberate sweep" % BUDGET_N)
        n = len(live(st, iid[0]))
        up = ([] if iid[0] in LEFT_LETTERS else moves_up(st, iid[0], n - 1) if it["status"] == "live"
              else moves_up(st, iid[0], n, (iid, None)))
        op = {"op": "close", "id": iid, "reason": reason, "pointer": pointer, "bulk": bulk}
        if up:
            op["promote"] = up
        texts, notes = ext_check("close", it["kind"], given, op, d, st, ops, [reason, pointer])
        return op, [reason, pointer] + texts, "closed %s%s%s" % (iid, moved(up), notes_text(notes)), None
    return S.write(build, ops_too=True)


def op_supersede(iid, text, reason, drop, add_anchors, shorter, bulk, closes=(), focus=None, due=None, extopts=None,
                 done=None, not_doing=None, blocks=None, quote=None, where=None):
    """A supersede of an S or Q item (a session's next step, a queue item's state) is status, not a decision: it spends no
    retirement budget and may shrink (spec R4 point 1); it still keeps every anchor. A focus or a request keeps the owner's
    words byte for byte (and a focus its goal), unless a focus's carries the owner's newer words (`quote` and `where`); a
    request may change its due day, a Next item or a running session its focus. A focus's text never carries progress: a
    supersede that changes only its text is refused."""
    if (quote is not None or where is not None) and iid[:1] != "P":
        raise Refused(64, "--owner-quote and --where on a supersede are for a focus the owner restated")
    if (quote is None) != (where is None):
        raise Refused(64, "the owner's newer words of a focus go together: --owner-quote Q (verbatim) and --where W")
    if quote is not None:
        check_text("quote", quote, cap=quote_max())
        check_text("where", where)
    status = iid[:1] in STATUS_LETTERS
    given, left = ext_options("supersede", KIND_OF.get(iid[:1]), extopts, {"--focus": focus, "--due": due})
    focus, due = left["--focus"], left["--due"]
    check_focus_due(iid[:1], focus, due)
    check_focus_words(iid[:1], done, not_doing)
    check_blocks(iid[:1], blocks, required=False)
    check_text("text", text, cap=text_max(iid[:1]))
    check_text("reason", reason)
    new_closes = closes_list(iid[:1], list(closes))
    check_list("anchor", drop + add_anchors)
    declared = peek(iid)["items"][iid].get("closes") or []
    final = new_closes or [c for c in declared if c not in drop]
    seen = closes_seen([c for c in new_closes if c.lower() not in [x.lower() for x in declared]],
                       [c for c in final if c.lower() in [x.lower() for x in declared]])

    def build(d, st, ops):
        old = get_item(st, iid, OP_LETTERS)
        check_points(st, iid[0], focus=focus)
        src = old.get("source") if isinstance(old.get("source"), dict) else {}
        if iid[0] == "P" and text != old["text"] and not any(changed(new, was) for new, was in (
                (done, old.get("done")), (not_doing, old.get("not_doing")), (quote, src.get("quote")))):
            raise Refused(1, "a focus's text names its wave and never carries progress: progress is a Now item (brain op add "
                             "--kind now). A supersede of a focus changes its --done-when or --not-doing, or carries the "
                             "owner's newer words (--owner-quote Q --where W); to rename the wave, close it with --pointer and "
                             "open a new focus")
        missing = [a for a in drop if a not in old.get("anchors", [])]
        if missing:
            raise Refused(1, "%s holds no anchor %r to drop" % (iid, missing[0]))
        anchors = [a for a in old.get("anchors", []) if a not in drop]
        anchors += [a for a in add_anchors if a not in anchors]
        carried = [c for c in old.get("closes") or [] if c not in drop]     # a dropped anchor leaves `closes` too
        closes = new_closes or carried
        anchors = with_closes(anchors, closes)
        lost = [a for a in old.get("anchors", []) if a not in anchors and a not in drop]
        if lost:
            raise Refused(1, "the new item would lose anchor %r; name it with --drop-anchor and a --reason" % lost[0])
        check_list("anchor", anchors)
        root = chain_root(st, old)
        if not shorter and not status and len(text) < SHRINK_MIN * len(root["text"]):
            raise Refused(1, "the new text is %d characters, under 60%% of the first item of its chain (%s, %d); a supersede "
                             "must not shrink meaning: pass --shorter with a --reason if it must"
                          % (len(text), root["id"], len(root["text"])))
        if not bulk and not status and budget_used(st, session_id(), time.time()) >= BUDGET_N:
            raise Refused(1, "retirement budget: %d retirements in 30 minutes already; add --bulk (logged) if this is a "
                             "deliberate sweep" % BUDGET_N)
        nid = next_id(st, iid[0])
        # the owner's words of a focus or a request go over byte for byte: a supersede rewrites the session's line only,
        # unless it carries the owner's newer words of a focus
        source = (dict(SESSION_SOURCE, quote=quote, where=where) if quote is not None
                  else dict(old["source"]) if iid[0] in ("P", "R") else dict(SESSION_SOURCE))
        item = {"id": nid, "kind": old["kind"], "pinned": False, "text": text, "source": source,
                "expires": old.get("expires"), "links": old.get("links", []), "anchors": anchors, "supersedes": iid}
        if closes:
            item["closes"] = closes
        carry = {"goal": old.get("goal"), "focus": focus or old.get("focus"), "due": due or old.get("due"),
                 "no_goal": old.get("no_goal"),           # a session's reason for no goal, as an older brain wrote it
                 "done": done or old.get("done"), "not_doing": not_doing or old.get("not_doing"),   # a focus's words
                 "jira": old.get("jira"), "blocks": blocks or old.get("blocks")}
        item.update({k: v for k, v in carry.items() if v is not None})
        if old.get("ext"):                          # every extension's entry goes over; its own check may replace it
            item["ext"] = dict(old["ext"])
        if isinstance(old.get("import"), dict):     # where an imported item came from goes with it
            item["import"] = old["import"]
        op = {"op": "supersede", "id": iid, "item": item, "reason": reason, "drop": drop, "shorter": shorter, "bulk": bulk}
        n = len(live(st, iid[0]))
        up = moves_up(st, iid[0], n, (iid, nid) if old["status"] == "queued" else None)
        placed = ""
        if old["status"] == "queued" and nid not in up:
            op["queued"] = True                     # the successor keeps the old item's place in the queue
            placed = " (queued in its place)"
        up = [x for x in up if x != nid]
        if up:
            op["promote"] = up
        kept = "\ncloses carried: %s" % ", ".join(carried) if carried and not new_closes else ""
        mine = [text, reason, done, not_doing, blocks, quote, where] + anchors   # every text of this op, for both checks
        texts, notes = ext_check("supersede", old["kind"], given, op, d, st, ops, mine)
        return op, mine + texts, "superseded %s with %s%s%s%s%s%s%s" % (
            iid, nid, placed, moved(up), kept, seen, anchor_warning(iid[0], anchors), notes_text(notes)), None
    return S.write(build, ops_too=True)


def link_close(d, session, closes, how, wait=LOCK_WAIT):
    """Append one `link-close` per (item id, [anchor detail]) in `closes`, written as the writer `session` with `how` in its
    `by` ({"hook": "SessionStart"} or {"cmd": "close-linked"}), under the lock (waiting at most `wait` seconds). An item that
    is no longer live (closed or superseded after it was checked) is left alone; an item's `closes` never changes while it is
    live. An append that fails after some closes stops the run there. Returns (the state after, the ids closed, warnings or
    "": where it stopped first, then a cache warning)."""
    check_config()                                  # a config error stops every item write, a machine one too
    with locked(d, wait):
        raw, ops = verify(d)
        st = fold(ops)
        if not session or st["writer"] != session:
            raise Refused(3, "this session does not write this project's hot memory")
        done, err = [], None
        for iid, anchors in closes:
            it = st["items"].get(iid)
            if it is None or it["status"] != "live" or iid[0] not in CLOSES_LETTERS or not anchors:
                continue
            op = {"op": "link-close", "id": iid, "anchors": anchors, "reason": link_reason(anchors),
                  "pointer": anchors[0]["anchor"], "t": now_iso(), "by": dict(how, session=session)}
            up = moves_up(st, iid[0], len(live(st, iid[0])) - 1)
            if up:
                op["promote"] = up              # the room the close makes, in the same line
            try:
                check_text("reason", op["reason"])
                check_text("pointer", op["pointer"])
            except Refused:
                continue
            try:
                raw = S.append(d, raw, op)
            except OSError as e:                    # append cut the log back, or says it could not
                if not done:
                    raise
                err = e
                break
            apply(st, json.loads(raw[-1].decode("utf-8")))
            done.append(iid)
        warn = caches_after_append(d, st, raw) if done else ""
        if err is not None:
            warn = "\nwarning: stopped after %s (%s): the others stay live%s" % (", ".join(done), why(err), warn)
    return st, done, warn


def op_counter(iid, verb):
    def build(d, st):
        get_item(st, iid, OP_LETTERS)
        return {"op": verb, "id": iid}, [], "%s %s" % (verb, iid), None
    return S.write(build)


def op_words(iid, done, not_doing):
    """`brain op words P8 --done-when D --not-doing N`: a live focus's words, added in place (same id). Only adds: a field already
    set goes through `supersede`."""
    if iid[:1] != "P":
        raise Refused(1, "words are for a focus: %s is not one" % iid)
    if done is None and not_doing is None:
        raise Refused(1, "words needs --done-when or --not-doing")
    check_focus_words("P", done, not_doing)

    def build(d, st):
        it = st["items"].get(iid)
        if it is None or it["status"] != "live":
            raise Refused(1, "%s is not a live focus" % iid)
        for key, label, v in (("done", "done when", done), ("not_doing", "not doing", not_doing)):
            if v is not None and it.get(key) is not None:
                raise Refused(1, "%s already has its %s; a change goes through `brain op supersede` (a new id)" % (iid, label))
        op = {"op": "words", "id": iid}
        op.update({k: v for k, v in (("done", done), ("not_doing", not_doing)) if v is not None})
        return op, [done, not_doing], "words %s: set %s" % (iid, ", ".join(
            l for l, v in (("done when", done), ("not doing", not_doing)) if v is not None)), None
    return S.write(build)


def op_link(iid, closes):
    """`brain op link X4 --closes owner/name#N`: `closes` anchors added to a live N, X, S, Q or R item in place (same id, no
    supersede, no retirement budget), checked as `add` checks them; an anchor the item already names is not added again, and the
    item keeps at most CLOSES_MAX."""
    named = closes_list(iid[:1], list(closes))
    if not named:
        raise Refused(64, "link needs --closes")

    def fresh(it):
        have = [c.lower() for c in it.get("closes") or []]
        out = [c for c in named if c.lower() not in have]
        if not out:
            raise Refused(1, "%s already closes with %s" % (iid, ", ".join(named)))
        if len(have) + len(out) > CLOSES_MAX:
            raise Refused(1, "%s already names %d closes; an item keeps at most %d" % (iid, len(have), CLOSES_MAX))
        return out

    it = peek(iid)["items"][iid]
    if it["status"] != "live":
        raise Refused(1, "%s is queued: link it once it is live" % iid)
    seen = closes_seen(fresh(it))                   # before the lock: the lookup may take its 2 seconds

    def build(d, st):
        it = get_live(st, iid, CLOSES_LETTERS)
        new = fresh(it)
        check_list("anchor", with_closes(it.get("anchors", []), new))
        return {"op": "link", "id": iid, "closes": new}, list(new), "linked %s: closes %s%s" % (
            iid, ", ".join(new), seen), None
    return S.write(build)


def op_progress(gid, measure, pointer, extopts=None):
    """`brain op progress G1 --measure M --pointer P`: a goal's progress measure, ledger data about the goal; the goal itself,
    the owner's, is not changed."""
    check_text("measure", measure)
    check_text("pointer", pointer)
    c = '"' if '"' in measure else quote_like(measure)
    if c:
        raise Refused(1, "measure holds U+%04X, a quote or a character that passes for one or reverses the line: the card shows "
                         "the measure in quotes before the goal's other parts, so it takes plain characters" % ord(c))
    given, _ = ext_options("progress", None, extopts, {})

    def build(d, st, ops):
        it = st["items"].get(gid)
        if it is None or gid[0] != "G" or it["status"] != "live":
            raise Refused(1, "progress is for a live goal: %s is not one" % gid)
        op = {"op": "progress", "id": gid, "measure": measure, "pointer": pointer}
        texts, notes = ext_check("progress", None, given, op, d, st, ops, [measure, pointer])
        return op, [measure, pointer] + texts, 'progress %s: "%s"%s' % (gid, measure, notes_text(notes)), None
    return S.write(build, ops_too=True)


def claim(takeover):
    check_caller()
    d = S.state_dir()
    with locked(d):
        raw, ops = verify(d)
        st = fold(ops)
        if st["writer"] == session_id():
            return "this session already writes this project's hot memory"
        if st["writer"] is not None and not takeover:
            raise Refused(3, "another session writes this project's hot memory; `brain claim --take-over` takes it (logged)")
        took = st["writer"] is not None
        raw = S.append(d, raw, claim_op(st, now_iso(), took))
        apply(st, json.loads(raw[-1].decode("utf-8")))
        warn = caches_after_append(d, st, raw)
    return "claimed%s%s" % (" (take-over logged)" if took else "", warn)


def release(d, session, wait, deadline):
    """SessionEnd of `session`: when it writes this project's hot memory, append a `signal writer-end` naming it, so the next
    session's first write or claim takes the seat with no take-over. Another session's end, or a clock past `deadline` (the
    hook's own budget: a hook killed mid-append would leave the log past its head), writes nothing; a log that does not verify,
    or a lock held past `wait` seconds, raises as any write does."""
    with locked(d, wait):
        raw, ops = verify(d)
        st = fold(ops)
        if not session or st["writer"] != session or time.time() > deadline:
            return
        raw = S.append(d, raw, {"op": "signal", "what": "writer-end", "t": now_iso(), "by": {"session": session, "agent": None}})
        apply(st, json.loads(raw[-1].decode("utf-8")))
        caches_after_append(d, st, raw)
