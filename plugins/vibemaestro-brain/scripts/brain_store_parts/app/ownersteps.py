"""The owner's steps: a window's scope, the lines the dialog shows, a SOUL line's text, an extension's verb, the backup's file."""
import hashlib
import os
import re
import time

from brain_store_parts.domain.limits import CONFIG_FILE, SESSION_SOURCE
from brain_store_parts.domain.records import dumps
from brain_store_parts.domain.layout import units
from brain_store_parts.domain.itemrules import (
    _isint, batch_digest, ext_digest, provenance_lines, session_focus, soul_digest, stored_lines)
from brain_store_parts.app.textguard import clean_line, printable
from brain_store_parts.app.config import conf, config_root, now_iso, parse_iso
from brain_store_parts.app.logfold import SOUL_CODE, fold, load
from brain_store_parts.app.answering import _json_file, take_record
from brain_store_parts.app.installed import extensions

# Set by brain_store.py when it loads: its handle and the names kept there that these read.
Refused = None
S = None
SOUL_LINE_RE = None
WINDOW_NEVER_SHOWN = None
WINDOW_NEVER_WHY = None
batch_plan = None
batch_read = None
ext_owner = None
locked = None
owner_batch = None
owner_check = None
owner_op = None
quote_like = None
run_soul_line = None
verify = None

NO_DIALOG = ("owner items need a session that can show Claude Code's permission dialog; ask the owner in an interactive "
             "session")
# A window's scope: what vibemaestro-sdlc's baton runner may sign as coordinator-auto while the window is live, for the
# session that pinned it. The runner holds the same lists (baton.py SIGN_AGAIN_STOPS and WINDOW_*, compared word for word by a
# test: this plugin loads no code of that one) and is what enforces them; here they refuse a scope the runner would never honour,
# before the dialog. A window with no --lower lowers nothing. Never lowered: what a plan signature never covers either (the owner
# signs it each time), three more categories, the owner merge, and the batons that change the machine's own permissions.
SIGN_AGAIN_STOPS = ("security-boundary", "irreversible-delete", "no-way-back", "history-rewrite")
WINDOW_LOWERS = ("publish", "owner-acts", "recoverable-delete")
WINDOW_NEVER = SIGN_AGAIN_STOPS + ("secrets", "cluster-lane", "money-org")
WINDOW_NEVER_BATONS = ("kit:owner-merge", "kit:bootstrap", "kit:coordinator-bootstrap", "kit:permissions-upgrade",
                       "kit:plugin-install", "kind:settings-merge")
# What the owner's dialog says a lowered word is, the word after it in brackets; any other kit baton is named as one.
WINDOW_SAYS = {"publish": "posting outside, to public places or other people's repositories",
               "owner-acts": "acts an owner decision keeps for the owner",
               "recoverable-delete": "deletes a verified copy can undo",
               "kit:merge-pr": "merging, through the guarded merge, pull requests whose trust-layer changes a plan row could "
                               "cover, never a new baton or a change to who signs"}
WINDOW_LIFE_MAX = 24 * 3600
WINDOW_KIT = re.compile(r"kit:[a-z0-9][a-z0-9-]{0,63}\Z")     # baton.py KIT_RE and KEPT_NAME_MAX
WINDOW_WORDS_MAX = 8                                # each of --lower and --exclude: the dialog stays a phone's few lines


def window_scope_check(ns):
    """Refuse (1 or 64) a window's --lower and --exclude words the runner would never read, and a scoped window longer than a day."""
    lower, exclude = getattr(ns, "lower", None) or [], getattr(ns, "exclude", None) or []
    if not lower and not exclude:
        return
    if ns.kind != "window":
        raise Refused(64, "--lower and --exclude are for a window")
    if not lower:
        raise Refused(64, "--exclude narrows a window's --lower: a window with no --lower lowers nothing")
    for flag, words in (("--lower", lower), ("--exclude", exclude)):
        if len(set(words)) != len(words) or len(words) > WINDOW_WORDS_MAX:
            raise Refused(1, "%s names a word twice, or more than %d words" % (flag, WINDOW_WORDS_MAX))
        for w in words:
            if flag == "--lower" and (w in WINDOW_NEVER or w in WINDOW_NEVER_BATONS):
                raise Refused(1, "--lower %s: a window never lowers %s" % (w, WINDOW_NEVER_WHY))
            ok = w in WINDOW_LOWERS or WINDOW_KIT.match(w) or flag == "--exclude" and w in WINDOW_NEVER
            if not ok:
                raise Refused(1, "%s %s: a window names a stop category it may lower (%s) or a kit baton (kit:<name>)" % (
                    flag, printable(w), ", ".join(WINDOW_LOWERS)))
    ts = parse_iso(ns.expires or "")
    if ts is not None and ts > time.time() + WINDOW_LIFE_MAX:
        raise Refused(1, "a window with --lower lasts at most %d hours: --expires %s is later" % (WINDOW_LIFE_MAX // 3600, ns.expires))


def window_scope_line(item):
    """What a window's line says of its signing: its scope, or that it lowers none."""
    if not item.get("lowers"):
        return "lowers no signing"
    return "lowers signing for this session only: %s; never: %s%s" % (
        "; ".join("%s (%s)" % (WINDOW_SAYS.get(w) or ("runs of that kit baton" if WINDOW_KIT.match(w) and w not in WINDOW_NEVER_BATONS
                                                      else "nothing, a word pinned before it was never lowered"), w)
                  for w in item["lowers"]), WINDOW_NEVER_SHOWN,
        "; excluded: " + ", ".join(item["excludes"]) if item.get("excludes") else "")


DECISION_KIND = "a lasting direction, never done"   # what a decision is, in the dialog after its id: from the kind, never the text


def owner_add_line(item):
    """An owner add's line of the dialog, from the item it writes: every field before the text, the text last."""
    letter, iid, w = item["id"][0], item["id"], (item.get("source") or {}).get("where")
    if letter == "G":
        return 'Pin owner goal %s (review %s, scope %s%s), from "%s", done when "%s", not doing "%s": "%s"' % (
            iid, item["review"], item["scope"], ", jira %s" % item["jira"] if item.get("jira") else "", w, item["done"],
            item["not_doing"], item["text"])
    if letter == "D":
        return 'Pin owner decision %s (%s)%s, from "%s": "%s"' % (iid, DECISION_KIND, " (scope %s)" % item["scope"]
                                                                 if item.get("scope") else "", w, item["text"])
    until = now_iso(parse_iso(item["expires"]))[5:16].replace("T", " ") + "Z"
    return 'Grant window %s until %s, from "%s", %s: "%s"' % (iid, until, w, window_scope_line(item), item["text"])


SOUL_TEXT_MAX = 600


def soul_line_of(value, action):
    """{"code", "action", "text", "file", "sha"} of a `--soul-line` value, None without one; refused (1) for a value that is not
    `[S14] text` on one line (no quote, no other code, at most SOUL_TEXT_MAX characters) or with no `soul_file` set."""
    if value is None:
        return None
    m = SOUL_LINE_RE.fullmatch(value)
    text = m.group(2) if m else ""
    if (not m or text != text.strip() or len(text) > SOUL_TEXT_MAX or '"' in text or quote_like(text)
            or any(ord(c) < 32 or ord(c) == 127 for c in text) or re.search(r"\[%s\]" % SOUL_CODE.pattern, text)):
        raise Refused(1, '--soul-line is "[S14] its text": one line of at most %d characters, no quote, no control character and '
                         "no other SOUL code" % SOUL_TEXT_MAX)
    path = conf().get("soul_file")
    if not path:
        raise Refused(1, "--soul-line needs soul_file in %s: the file that holds the SOUL lines" % CONFIG_FILE)
    import brain_ledger as L
    if L.parent_soul():
        raise Refused(1, "soul_file %s is a parent SOUL, read-only here: only the brain of its directory changes its lines"
                      % printable(path))
    full = os.path.realpath(path if os.path.isabs(path) else os.path.join(config_root(), path))
    if printable(full) != full or quote_like(full):
        raise Refused(1, "soul_file resolves to a path with a character the dialog cannot show plainly: name it in plain "
                         "characters")
    return {"code": m.group(1), "action": action, "text": text, "file": full,
            "sha": hashlib.sha256(text.encode("utf-8")).hexdigest()}


def soul_suffix(sl):
    """The dialog's part for the SOUL line a step writes."""
    if not sl:
        return ""
    return '; then kit:soul-line %s the line "- [%s] %s" %s %s' % ("adds" if sl["action"] == "add" else "removes", sl["code"],
                                                               sl["text"], "to" if sl["action"] == "add" else "from",
                                                               printable(sl["file"]))


def pointer_code(pointer):
    codes = re.findall(r"\[(%s)\]" % SOUL_CODE.pattern, pointer or "")
    return codes[0] if len(codes) == 1 else None


def ext_verb(verb):
    """The extension that adds the owner verb `verb`, and its spec; (None, None) for brain's own verbs."""
    if verb in ("add", "unpin", "supersede", "promote", "import", "backup", "batch") or not extensions():
        return None, None
    import brain_ext
    return brain_ext.owner_verb(verb)


def owner(args, verb, ns):
    """`brain owner <verb> …`: `args` is the argv after `owner`, matched item by item against an "asked" record."""

    def build(d, st, ops):
        rec, path = take_record(d, args, st)
        confirm = {"asked": True, "mode": rec["mode"], "record": rec["id"]}
        after = lambda: os.path.exists(path) and os.unlink(path)
        if ext is not None:                         # an extension's verb: one of brain's own two owner writes
            out = ext_owner(ns, d, st, ops, confirm, after)
        else:
            op, texts, msg = owner_op(st, ops, verb, ns, confirm)
            out = op, texts, msg, after
        if out[0]["op"] == "ext" and rec.get("plan") != ext_digest(out[0]["ext"], out[0]["what"], out[0]["data"]):
            raise Refused(6, "%s's op is not the one the dialog showed: nothing written; ask the owner again" % out[0]["ext"])
        sl = out[0].get("soul_line")
        if sl and rec.get("plan") != soul_digest(sl):
            raise Refused(6, "the SOUL line's text or file (soul_file %s) is not the one the dialog showed: nothing written; "
                             "ask the owner again" % printable(sl["file"]))
        written["soul_line"] = sl
        written["item"] = out[0].get("item")
        return out

    if verb == "batch":
        return owner_batch(args, ns)
    if verb in ("import", "backup"):                # brain_transfer: never imported on a hook's path but guard-owner's for these
        import brain_transfer
        return (brain_transfer.owner_import if verb == "import" else brain_transfer.owner_backup)(args, ns)
    ext, _ = ext_verb(verb)
    owner_check(verb, ns)
    written = {}
    msg = S.write(build, ops_too=True)
    if written.get("soul_line"):                    # the step is in the log: the baton carries it out, outside the lock
        msg += "\n" + run_soul_line(written["soul_line"])
    if written.get("item"):                         # last, so no line it had moves; unpin and promote store no text
        msg += "\n" + stored_lines(written["item"])
    return msg


BATCH_DIALOG_MAX = 20000                            # UTF-16 units, as an owner import's dialog


def owner_batch_ask(d, path, st, ops):
    """(dialog text, its digest) that guard-owner asks with for `brain owner batch FILE`; Refused when the CLI would refuse the
    file, an item or a text (the sensitive-value filter runs first), so the owner never approves a refused batch."""
    data, items = batch_read(path)
    text, built = batch_plan(st, ops, items, {})
    if units(text) > BATCH_DIALOG_MAX:
        raise Refused(1, "the dialog would be %d units, past the %d of one dialog: fewer items" % (units(text), BATCH_DIALOG_MAX))
    S.sanitize(next((x for x in (d, S.state_root()) if x and os.path.isdir(x)), os.sep), [x for _, texts, _ in built for x in texts])
    return text, batch_digest(data, text)


def show(iid, as_json=False):
    """`brain show ID`: every stored field of one item, live, queued or retired, one `field: value` line each; the owner's words
    whole, as stored (the render cuts a quote line for room, this never does). `--json`: the stored item as one JSON object."""
    d = S.state_dir()
    if not os.path.isdir(d):
        raise Refused(1, "no brain state for this project yet")
    with locked(d):
        _, st = load(d)
    it = st["items"].get(iid)
    if it is None:
        raise Refused(1, "%s is not an item of this brain" % iid)
    if as_json:
        return dumps(dict(it, id=iid))
    val = lambda v: v if isinstance(v, str) else dumps(v)
    src = it.get("source") if isinstance(it.get("source"), dict) else {}
    first = ("id", "kind", "status", "text")
    lines = ["%s: %s" % (k, val(it.get(k))) for k in first]
    lines += ["%s: %s" % (k, val(src[k])) for k in ("quote", "where") if src.get(k) is not None]
    lines += ["source: %s" % ("session" if src.get("type") == SESSION_SOURCE["type"] else val(src.get("type")))]
    if iid[0] == "P":
        lines.append("opened: %s" % ("by the session" if session_focus(it) else "in the owner's words"))
    lines += provenance_lines(it)
    if iid[0] == "D" and it.get("scope") is None:
        lines.append("scope: project (none stored)")
    lines += ["%s: %s" % (k, val(it[k])) for k in sorted(it) if k not in first + ("source", "import")]
    return "\n".join(lines)


def windows(as_json=False):
    """`brain windows`: the live windows, folded under the lock from the log once its whole chain is verified (rc 5 when it is
    broken), never from a cache (a cache's digest is no signature), with the newest time of any op (`last_t`): vibemaestro-sdlc's
    baton refuses to lower signing on a clock behind it. One line each without --json."""
    d = S.state_dir()
    if not os.path.isdir(d):
        raise Refused(1, "no brain state for this project yet")
    with locked(d):
        ops = verify(d)[1]
    st = fold(ops)
    ws = [dict(it, id=iid) for iid, it in sorted(st["items"].items()) if iid[0] == "W" and it["status"] == "live"]
    newest = max((t for t in (parse_iso(o.get("t")) for o in ops) if t is not None), default=None)
    if as_json:
        return dumps({"windows": ws, "last_t": now_iso(newest) if newest is not None else None})
    return "\n".join("%s until %s · %s: %s" % (w["id"], w.get("expires"), window_scope_line(w), clean_line(w["text"])) for w in ws
                     ) or "no live window"


BACKUP_FILE = "backup.json"
BACKUP_LAST = "backup-last.json"


def backup_conf(d):
    """{"dir", "every", "named"} of the place the owner named, None when none is."""
    c = _json_file(os.path.join(d, BACKUP_FILE))
    if (isinstance(c, dict) and isinstance(c.get("dir"), str) and os.path.isabs(c["dir"]) and _isint(c.get("every"))
            and 1 <= c["every"] <= 720):
        return c
    return None


def backup_last(d):
    """{"ok": the last backup written or None, "failed": the last failure since or None}."""
    c = _json_file(os.path.join(d, BACKUP_LAST))
    c = c if isinstance(c, dict) else {}
    return {k: c.get(k) if isinstance(c.get(k), dict) else None for k in ("ok", "failed")}


def backup_overdue(conf, last, head, now):
    """Hours since the last backup (or since the place was named) when that is past twice the interval while the brain
    changed; None otherwise."""
    ok = last["ok"]
    if not conf or not head or head.get("seq", 0) <= 0:
        return None
    if ok and ok.get("dir") != conf["dir"]:         # a place named since: counted from when it was named
        ok = None
    if ok and ok.get("sha256") == head.get("sha256"):
        return None
    since = ok.get("t") if ok and isinstance(ok.get("t"), (int, float)) else parse_iso(conf.get("named") or "")
    if since is None or now - since <= 2 * conf["every"] * 3600:
        return None
    return int((now - since) // 3600)
