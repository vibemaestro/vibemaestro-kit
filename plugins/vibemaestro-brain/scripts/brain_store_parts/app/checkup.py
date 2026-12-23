"""What `brain doctor` measures: the log's format per session, the worst case of the render under older layouts, the config's lines."""
import contextlib
import json
import os
import time

from brain_store_parts.domain.limits import (
    CONFIG_FILE, DEFAULT_CAPS, DONE_SHOWN, FIELD_MAX, KINDS, LEDGER_DEFAULTS, LIST_MAX, QUOTE_MAX, SLOTS, TEXT_MAX, _int_in,
    left_cap_notes, MEMORY_TARGET)
from brain_store_parts.domain.records import CAPS_KEYS, empty_state
from brain_store_parts.domain.layout import units
from brain_store_parts.domain.itemrules import session_focus
from brain_store_parts.app.textguard import older_rules
from brain_store_parts.app.config import _ROOT, cap, conf, config_root, now_iso, parse_iso, quote_max
from brain_store_parts.app.render import older_focus, older_tags, render_all, render_strings, text_max, today
from brain_store_parts.app.logfold import _MD_VERSION, caps_as, caps_values, render_key
from brain_store_parts.app.installed import extension_roots

# Set by brain_store.py when it loads: the names kept there that these read.
CAPS = None
NEW_TITLES = None

TEXT_CAPS = {"S": 600}                              # a running session's next step and pointers (spec R4 point 1)
# the log's format: 2 adds the machine op `link-close`, which a brain of format 1 refuses to fold (a line without it is 1); 3 adds
# the kinds S, Q and F, whose ids a brain of format 2 refuses to fold; 4 adds the op `overflow-add` (a queued item) and `promote`
# on the ops that make room, and a brain of format 3 refuses the op rather than show a queued item as live; 5 adds the kinds
# G, P and R, whose ids a brain of format 4 refuses to fold; 6 adds the ops `evidence`, `progress` and `owner-demote`, and
# `promote` on an `owner-promote` of a lesson or a fact, which a brain of format 5 refuses to fold (the fields `goal` and
# `no_goal` of a session and `soul` of a promotion it folds unread). An older brain wrote those last three; this one folds
# them as it did and writes none (a plugin that extends the brain may), and an extension's `ext` entries are fields too; 7 adds the
# op `words` (a focus's done when and not doing, in place), which a brain of format 6 refuses to fold; 8 adds the op `link`
# (`closes` added to a live item in place), which a brain of format 7 refuses to fold; 9 writes the op `signal` (a measurement,
# its kind in `what`, folded unread), which a brain of format 8 from before it learned to fold one refuses; 10 adds the op
# `owner-soul-code` (the owner's step that gave a line already in the SOUL file a code; a brain of format 10 wrote it, this one
# folds it and writes none), which a brain of format 9 refuses to fold: a log needs 10 only once it holds one; 11 adds the op
# `ext` (an extension's own op, brain_ext.write_op or an owner verb's effect `op`, folded unread), which a brain of format 10
# refuses to fold: a log needs 11 only once it holds one. An export says FORMAT: an older brain refuses the bundle, saying to
# update (it could not land every item a newer brain writes, a focus with no owner's words among them)
FORMAT = 11
# days a right-brain item goes untouched before every load marks it (brain_stale.untouched); the left brain is never marked
DEFAULT_UNTOUCHED = {"N": 7, "X": 14, "S": 3, "Q": 21, "R": 30, "T": 60, "F": 60}


def session_format(d, sid):
    """The log format of `sid`'s last `session-start` or `session-format` episode line (none is 1), None when it has neither."""
    try:
        with open(os.path.join(d, "episodes.jsonl"), "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 262144))
            data = f.read()
    except OSError:
        return None
    for b in reversed(data.split(b"\n")):
        if sid.encode("utf-8", "replace") not in b:
            continue
        try:
            o = json.loads(b)
        except ValueError:
            continue
        if isinstance(o, dict) and o.get("session") == sid and o.get("kind") in ("session-start", "session-format"):
            n = o.get("format")
            return n if isinstance(n, int) and not isinstance(n, bool) else 1
    return None


def format_lines(d, now=None):
    """A `warn` per session whose last `session-start` or `session-format` episode line of the last 24 h has a log format below
    FORMAT (none is 1): that session runs an older brain, which refuses the log once it holds an op of a newer format. A
    session reloaded with /reload-plugins starts nothing, but its next `brain` command logs `session-format` (guard-owner)."""
    now = time.time() if now is None else now
    try:
        with open(os.path.join(d, "episodes.jsonl"), "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 262144))
            data = f.read()
    except OSError:
        return []
    last = {}                                       # session: its last start's format, or None once it ended
    for b in data.split(b"\n"):
        try:
            o = json.loads(b)
        except ValueError:
            continue
        kind = o.get("kind") if isinstance(o, dict) else None
        t = parse_iso(o.get("t") or "") if kind in ("session-start", "session-format", "session-end") else None
        if t is not None and 0 <= now - t < 86400 and isinstance(o.get("session"), str):
            if kind != "session-format" or o["session"] in last:     # a format line counts for a session started in the window
                last[o["session"]] = None if kind == "session-end" else ("start", o.get("format"))
    out = []
    for sid, v in sorted((k, v) for k, v in last.items() if v):
        n = v[1] if isinstance(v[1], int) and not isinstance(v[1], bool) else 1
        if n < FORMAT:
            out.append(("warn", "session %s… last started on an older brain (log format %d, this one writes %d): restart it on "
                                "this version (after /reload-plugins, any `brain` command in it clears this), since an older brain refuses to write to a log that holds a goal, focus, request, "
                                "session, queue or fact item, an item closed by a link, closes added later (link), a queued item, or a held, broke, "
                                "progress or demotion entry, an owner's SOUL code step or an extension's own op, and stops "
                                "injecting hot memory whenever it must read the log "
                                "again" % (sid[:8], n, FORMAT)))
    return out


def _caps_of(d):
    """The caps and lengths hot.md was rendered under, None when they are not known or not well formed."""
    try:
        with open(os.path.join(d, "hot.md.caps"), encoding="utf-8") as f:
            v = json.loads(f.read())
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return None
    ints = lambda m, key: isinstance(m, dict) and all(isinstance(k, str) and _int_in(x, key) for k, x in m.items())
    if (not isinstance(v, dict) or set(v) != set(CAPS_KEYS) or not ints(v["caps"], "caps") or not ints(v["text_caps"], "text_caps")
            or not _int_in(v["text_max"], "text_max") or not _int_in(v["quote_max"], "quote_max")):
        return None
    return v


def _rendered_then(md, st, then):
    """hot.md is exactly a render under the other caps and lengths it says it was rendered under: a config change, not an edit."""
    if not then or then == caps_values():
        return False
    with caps_as(then):
        return render_key(md, st) == render_key(render_all(st), st)


def _older_tags(md, st, seq):
    """hot.md is the render of this very state by an older brain that tagged each session line with the goal it served (log
    format 6, before the tags left the kit): the same as a render made with those tags (`older_tags`), at the head's version.
    The tags take room on the line, so the render is made with them rather than the tags taken out of hot.md."""
    v = _MD_VERSION.match(md)
    if not v or int(v.group(1)) != seq:
        return False
    with older_tags():
        return render_key(md, st) == render_key(render_all(st), st)


def _older_layout(md, st, seq, then=None):
    """hot.md is the render of this very state by a brain of log format 4: the fresh render without the sections it did not
    have (the state holds no goal, focus or request, so they are empty titles), at the head's version, under the caps in force
    or under `then`, those it says it was rendered under (the config changed since)."""
    v = _MD_VERSION.match(md)
    if not v or int(v.group(1)) != seq or any(it["id"][0] in ("G", "P", "R") for it in st["items"].values()):
        return False
    for caps in [None] + ([then] if then and then != caps_values() else []):
        with caps_as(caps) if caps else contextlib.nullcontext():
            if render_key(md, st) == [l for l in render_key(render_all(st), st) if l not in NEW_TITLES]:
                return True
    return False


def _older_blocks(md, st, seq):
    """hot.md is the render of this very state, at the head's version, by an older brain that wrote no `  blocks:` line under
    a queue item (log format 8 before the owner queue named what it blocks)."""
    v = _MD_VERSION.match(md)
    if not v or int(v.group(1)) != seq or not any(isinstance(it.get("blocks"), str) for it in st["items"].values()):
        return False
    return render_key(md, st) == [l for l in render_key(render_all(st), st) if not l.startswith("  blocks: ")]


def _older_focus(md, st, seq):
    """hot.md is the render of this very state, at the head's version, by a brain before the focus rule (`older_focus`), when
    the state holds a focus the session opened or a running session tied to a focus."""
    v = _MD_VERSION.match(md)
    if not v or int(v.group(1)) != seq or not any(session_focus(it) or (it["id"][0] == "S" and it.get("focus"))
                                                  for it in st["items"].values()):
        return False
    with older_focus():
        return render_key(md, st) == render_key(render_all(st), st)


def _older_rules_render(md, st, seq):
    """hot.md is the render of this very state, at the head's version, by an older brain (`older_rules`)."""
    v = _MD_VERSION.match(md)
    if not v or int(v.group(1)) != seq:
        return False
    with older_rules():
        return render_key(md, st) == render_key(render_all(st), st)


def worst_case(now=None):
    """The strings SessionStart would need with every section of this store at its configured cap, every text at its cap with
    eight links, every quote of the owner's words at the quote cap, a goal's done and not-doing lines full, every request due
    soon, every Next item and running session tied to a focus, Done full: (strings, the most units in one)."""
    now = time.time() if now is None else now
    st, t = empty_state(), now_iso(now)
    soon = today(now + 86400 * 3).isoformat()
    for letter in CAPS:
        kind = [k for k, v in KINDS.items() if v == letter][0]
        for i in range(1, cap(letter) + 1):
            it = {"id": "%s%d" % (letter, i), "kind": kind, "text": "x" * text_max(letter), "links": ["l" * 80] * LIST_MAX,
                  "anchors": [], "status": "live", "created": t, "touched": i, "hits": 99,
                  "source": {"type": "owner", "quote": "q" * quote_max(), "where": "w" * 60},
                  "expires": now_iso(now + 86400 * 9) if letter == "W" else None}
            extra = {"G": {"done": "d" * 200, "not_doing": "n" * 200, "review": soon, "scope": "project"},
                     "D": {"scope": "global"}, "P": {"goal": "G1"}, "R": {"due": soon}, "X": {"focus": "P1"}, "S": {"focus": "P1"},
                     "Q": {"blocks": "b" * FIELD_MAX["blocks"]}}
            it.update(extra.get(letter, {}))
            st["items"][it["id"]] = it
    for i in range(1, DONE_SHOWN + 2):
        st["items"]["N%d" % (1000 + i)] = {"id": "N%d" % (1000 + i), "kind": "now", "text": "x" * text_max("N"),
                                            "status": "closed", "retired": t, "touched": 1000 + i, "created": t,
                                            "pointer": "p" * 80}
    st["version"] = 999999
    strings = render_strings(st, now)
    return len(strings), max(units(text) for _, text in strings)


def config_lines():
    """`brain doctor`'s view of the configuration: [(level, text)]."""
    c = conf()
    changed = ["%s %d" % (k, v) for k, v in sorted(c["caps"].items()) if v != DEFAULT_CAPS[k]]
    changed += ["text_max %d" % c["text_max"]] if c["text_max"] != TEXT_MAX else []
    changed += ["text_caps.%s %d" % (k, v) for k, v in sorted(c["text_caps"].items()) if TEXT_CAPS.get(k) != v]
    changed += ["quote_max %d" % c["quote_max"]] if c["quote_max"] != QUOTE_MAX else []
    changed += ["memory_target %d" % c["memory_target"]] if c["memory_target"] != MEMORY_TARGET else []
    changed += ["ledger.%s %d" % (k, v) for k, v in sorted(c["ledger"].items()) if v != LEDGER_DEFAULTS[k]]
    changed += ["untouched.%s %d" % (k, v) for k, v in sorted(c["untouched"].items()) if v != DEFAULT_UNTOUCHED[k]]
    out = [("ok", "config: %s" % ("%s: %s" % (CONFIG_FILE, ", ".join(changed) or "the defaults") if c["found"]
                                  else "no %s, the defaults" % CONFIG_FILE))]
    config_root()
    out += [("warn", n) for n in _ROOT[1]]
    out += [("problem", "%s %s: writes are refused, reads use the default" % (CONFIG_FILE, e)) for e in c["errors"]]
    out += [("warn", "%s: %s" % (CONFIG_FILE, w)) for w in c["warnings"]]
    out += [("warn", w) for w in left_cap_notes(c)]
    n, top = worst_case()
    if n > SLOTS:
        out.append(("warn", "the caps' worst case needs %d SessionStart strings, past the %d the plugin declares: the last "
                            "lines of a full brain would not be injected; lower a cap" % (n, SLOTS)))
    return out


def ext_doctor(d, st, ops):
    """Doctor's lines on the plugins that extend the brain (none, and no import, when no plugin ships the marker)."""
    if not extension_roots():
        return []
    import brain_ext
    return brain_ext.doctor_lines(d, st, ops)
