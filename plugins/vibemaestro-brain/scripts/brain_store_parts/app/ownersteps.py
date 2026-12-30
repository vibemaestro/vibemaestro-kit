"""The owner's steps: the lines the dialog shows, a SOUL line's text, an extension's verb, the backup's file."""
import hashlib
import os
import re

from brain_store_parts.domain.limits import CONFIG_FILE, SESSION_SOURCE
from brain_store_parts.domain.records import dumps
from brain_store_parts.domain.layout import units
from brain_store_parts.domain.itemrules import (
    _isint, batch_digest, ext_digest, provenance_lines, session_focus, soul_digest, stored_lines)
from brain_store_parts.app.textguard import printable
from brain_store_parts.app.config import conf, config_root, now_iso, parse_iso
from brain_store_parts.app.logfold import SOUL_CODE, load
from brain_store_parts.app.answering import _json_file, take_record
from brain_store_parts.app.installed import extensions

# Set by brain_store.py when it loads: its handle and the names kept there that these read.
Refused = None
S = None
SOUL_LINE_RE = None
batch_plan = None
batch_read = None
ext_owner = None
locked = None
owner_batch = None
owner_check = None
owner_op = None
quote_like = None
run_soul_line = None

NO_DIALOG = ("owner items need a session that can show Claude Code's permission dialog; ask the owner in an interactive "
             "session")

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
    return 'Grant window %s until %s, from "%s": "%s"' % (iid, until, w, item["text"])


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
