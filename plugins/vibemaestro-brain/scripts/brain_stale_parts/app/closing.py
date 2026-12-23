"""When a linked item closes: `--closes` at write time, the verdict per anchor, and `brain op close-linked`."""

import os
import shutil
import time

import brain_store as s

from brain_stale_parts.domain.constants import (DOCTOR_DEADLINE, WRITE_DEADLINE, MAX_DOCTOR, REOPEN_WINDOW, ANCHOR, URL,
                                                SESSION_LINKS)
from brain_stale_parts.domain.anchors import repo_ok, parse_anchor, distinct, api_argv, anchor_key, prose_anchors
from brain_stale_parts.domain.answers import parse, is_done, is_final, word, details
from brain_stale_parts.app.lookups import run, fetch, with_bases

# Set by the entry file each time it loads (the copy loaded last): the names of it this module reads.
JQ_TITLE = None


def closes_form(a):
    """The stored form of one `--closes` value: `owner/name#N`, as written or from an issue or PR URL. Refused (64) for a bare
    `#N` (a closes anchor names the item's repository: a bare one would close on another repository's number) and for any
    other string."""
    m = ANCHOR.fullmatch(a) if isinstance(a, str) else None
    if m and not m.group(1):
        raise s.Refused(64, "--closes %s: a bare #N is refused; write owner/name%s or the issue or PR URL"
                        % (s.printable(a), s.printable(a)))
    m = m or (URL.fullmatch(a) if isinstance(a, str) else None)
    if not m or not repo_ok(m.group(1)):
        raise s.Refused(64, "--closes %s: write owner/name#N or a GitHub issue or PR URL" % s.printable(str(a))[:100])
    return "%s#%s" % (m.group(1), m.group(2))


def links_of(it):
    """The keys `owner/name#n` (lower case) `it` names as work it closes on: its `closes`, and for a session item also the full
    anchors and the full links in its text (a bare `#N` never); the keys its supersede chain is walked on (done_after)."""
    keys = [c.lower() for c in it.get("closes") or [] if isinstance(c, str)]
    if it["id"][0] == "S":
        for a in list(it.get("anchors") or []) + prose_anchors(it.get("text")):
            k = anchor_key(a)
            if k and k not in keys:
                keys.append(k)
    return keys


def linked_items(st):
    """[(item, [key])] of the live items of CLOSES_LETTERS with `closes`, each key `owner/name#n` in lower case; an item with a
    `closes` value that is not a qualified anchor never closes, so it is left out. A session item also closes on its full
    anchors and the full links of its text (links_of), with or without `closes`; one naming more than SESSION_LINKS never does.
    Session items come last, so their links never push another item past a lookup cap (close-linked's 40 keys)."""
    out = []
    for it in sorted(st["items"].values(), key=lambda i: (i["id"][0] == "S", i["id"][0], int(i["id"][1:]))):
        if it["id"][0] not in s.CLOSES_LETTERS or it["status"] != "live":
            continue
        keys = []
        for c in it.get("closes") or []:
            m = parse_anchor(c)
            keys.append(("%s#%s" % m).lower() if m and m[0] and repo_ok(m[0]) else None)
        if None in keys:
            continue
        if it["id"][0] == "S":
            keys = links_of(it)
            if len(keys) > SESSION_LINKS:
                continue
        if keys:
            out.append((it, keys))
    return out


def reopen_keys(st, now):
    """{key: [(item id, anchor)]} of the issue anchors of the link-closes of the last REOPEN_WINDOW seconds."""
    out = {}
    for it in st["items"].values():
        ln = it.get("linked")
        t = s.parse_iso(ln.get("t") or "") if isinstance(ln, dict) else None
        if it["status"] != "closed" or t is None or not 0 <= now - t < REOPEN_WINDOW:
            continue
        for a in ln.get("anchors") or []:
            m = parse_anchor(a.get("anchor")) if isinstance(a, dict) and a.get("state") == "completed" else None
            if m and m[0] and repo_ok(m[0]):
                out.setdefault(("%s#%s" % m).lower(), []).append((it["id"], a["anchor"]))
    return out


def done_after(st, it, key, at):
    """`at` (a full UTC stamp) is later than the `created` of the earliest item of `it`'s supersede chain whose `closes` holds
    `key` without a gap (an item of the chain that dropped it, or the item it was linked to by `brain op link`, ends the walk)
    and, for a linked `key`, than the time it was linked: an item first written, or linked, about work already done is never closed."""
    first, seen = it, set()
    while it is not None and it["id"] not in seen and key in links_of(it):
        seen.add(it["id"])
        first = it
        if isinstance(it.get("closes_at"), dict) and key in it["closes_at"]:
            break                                   # the key joined the chain here, by a link
        it = st["items"].get(it.get("supersedes") or "")
    t, c = s.parse_iso(at or ""), s.parse_iso(first.get("created") or "")
    linked = s.parse_iso((first.get("closes_at") or {}).get(key)) if isinstance(first.get("closes_at"), dict) else None
    c = max(c, linked) if c is not None and linked is not None else c
    return t is not None and c is not None and t > c


def why_not(st, it, key, r, fresh_now):
    """None when the anchor `key` of `it` lets the item close; else why not, in a few words."""
    if r is None:
        return "%s not answered" % key
    if not is_final(r, fresh_now):
        if r["state"] == "merged" and r.get("base_ok") is None:
            return "%s merged, its base branch not looked up yet" % key
        if r.get("pr") is False and is_done(r, True) and not fresh_now:
            return "%s completed, from the cache (an issue closes only from a fresh lookup)" % key
        return "%s %s" % (key, word(r) + (" " + r["date"] if r.get("date") else ""))
    if not done_after(st, it, key, r["at"]):
        return "%s done %s, before %s was written" % (key, r["at"], it["id"])
    return None


def context(st, it, key, answers):
    """A session item's link already done (merged anywhere, or completed, a cached answer too) when it first appeared in the
    item's chain: "owner/name#N merged, next owner/name#M"."""
    r = answers.get(key)
    return it["id"][0] == "S" and is_done(r, True) and not done_after(st, it, key, r["at"])


def counted(st, it, keys, answers, looked):
    """The keys that decide whether `it` closes: a context link neither closes nor blocks, unless every key is one (then all
    count, and the item stays live). Every key of any other item counts."""
    return [k for k in keys if not context(st, it, k, answers)] or keys


def may_close(st, it, keys, answers, looked):
    """Round 1 says `it` would close: a key that is not context, and every key that counts done (SessionStart's burst)."""
    return (not all(context(st, it, k, answers) for k in keys)
            and all(is_done(answers.get(k), k in looked) for k in counted(st, it, keys, answers, looked)))


def verdict(st, it, keys, answers, looked):
    """None when every anchor of `it` that counts (counted) is done (see why_not); else the first reason it does not close."""
    why = [why_not(st, it, k, answers.get(k), k in looked) for k in counted(st, it, keys, answers, looked)]
    return next((w for w in why if w), None)


# --- brain op close-linked ----------------------------------------------------------------------------------------------------

def close_linked():
    """`brain op close-linked`: every live item whose `closes` anchors (a session item: its links that count) are all done, by fresh lookups under doctor's
    bounds (20 s, ≤ 40 keys) and with no cap of BURST_MAX, closes as the op `link-close`. Refused (3) when this session does
    not write the project's hot memory. Returns what it closed and what it skipped, with why."""
    s.check_caller()
    s.check_config()                                # before 20 seconds of lookups that link_close would then refuse
    d = s.state_dir()
    if not os.path.isdir(d):
        raise s.Refused(1, "no brain state for this project yet")
    _, st = s.load(d)
    if st["writer"] != s.session_id():
        raise s.Refused(3, "close-linked: this session does not write this project's hot memory (%s); nothing was looked up"
                        % ("no session has written it yet" if st["writer"] is None else "another session does"))
    nx = linked_items(st)
    if not nx:
        return "close-linked: no live Now, Next, session or queue item names a closes anchor"
    if shutil.which("gh") is None:
        raise s.Refused(1, "close-linked: gh not found; nothing was looked up or closed")
    keys, _ = distinct([(None, None, k) for _, ks in nx for k in ks], None)
    look = keys[:MAX_DOCTOR]
    t0 = time.monotonic()
    answers = {k: r for k, r in fetch(look, DOCTOR_DEADLINE).items() if r is not None}
    with_bases(answers, look, DOCTOR_DEADLINE - (time.monotonic() - t0))
    closing, lines = [], []
    for it, ks in nx:
        if any(k not in look for k in ks):
            lines.append("skipped %s: past %d keys; run close-linked again once others are closed" % (it["id"], MAX_DOCTOR))
            continue
        why = verdict(st, it, ks, answers, set(answers))
        if why:
            lines.append("skipped %s: %s" % (it["id"], why))
        else:
            closing.append((it["id"], details(it, counted(st, it, ks, answers, set(answers)), answers)))
    done = []
    if closing:
        _, done, warn = s.link_close(d, s.session_id(), closing, {"cmd": "close-linked"}, wait=None)
        lines = ["closed %s (%s)" % (iid, s.link_reason(anchors)) for iid, anchors in closing if iid in done] + lines
        if warn:
            lines.append(warn.strip())
        if done:
            s.episode_line(d, s.session_id(), "auto-close", cmd="close-linked", ids=done,
                           anchors=[a["anchor"] for iid, an in closing if iid in done for a in an])
    return "\n".join(lines) if lines else "close-linked: nothing to close"


# --- --closes at write time ---------------------------------------------------------------------------------------------------

def closes_check(anchors, kept=()):
    """The write-time lookup of `closes` anchors (`owner/name#N`): one `gh` each, all at once, WRITE_DEADLINE seconds. For
    `anchors`, new to the item: the lines to print (state and title; the title is not stored), or `closes not checked: …` when
    there was no answer; Refused (1) for an anchor GitHub does not know (404), and for one already merged or completed, which
    could only ever be marked. For `kept`, anchors the item already names (a supersede carries them, or names them again): a
    warning for one already done, since the new item may close at the next writer SessionStart (the chain's first item was
    written before it was done)."""
    if shutil.which("gh") is None:
        return ["closes not checked: %s" % a for a in anchors]
    every = list(anchors) + [a for a in kept if a not in anchors]
    got = run({a.lower(): api_argv(a.lower(), "issues", JQ_TITLE) for a in every}, WRITE_DEADLINE, errors=True)
    lines = []
    for a in kept:
        r = got.get(a.lower())
        ans = parse(r[1], title=True) if r and r[0] == 0 else None
        if ans is not None and is_done(ans, True):
            lines.append("closes %s is already %s (%s): the new item may close at the next writer SessionStart; "
                         "--drop-anchor %s keeps it live" % (a, "merged" if ans["pr"] else "completed", ans["date"], a))
    for a in anchors:
        r = got.get(a.lower())
        if r and r[0] != 0 and "HTTP 404" in r[2]:
            raise s.Refused(1, "--closes %s: GitHub has no such issue or PR (404); check the owner, name and number" % a)
        ans = parse(r[1], title=True) if r and r[0] == 0 else None
        if ans is None:
            lines.append("closes not checked: %s" % a)
        elif is_done(ans, True):
            raise s.Refused(1, "--closes %s is already %s (%s): an item that names it could never close, only be marked; close "
                               "the item, or name the issue or PR whose close is still to come"
                            % (a, "merged" if ans["pr"] else "completed", ans["date"]))
        else:
            lines.append("closes %s: %s %s · %s" % (a, "PR" if ans["pr"] else "issue",
                                                     word(ans) + (" " + ans["date"] if ans["date"] else ""),
                                                     s.clean_line(ans["title"][:80])))   # cut, then cleaned: a cut never leaves a partial run
    return lines
