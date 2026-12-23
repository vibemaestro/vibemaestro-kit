"""Decisions on items and on the owner's steps that read no brain: ids, chains, a link's reason, digests, a batch's lines."""
import hashlib
import re
import unicodedata

from brain_store_parts.domain.limits import FIELD_MAX
from brain_store_parts.domain.records import digest, dumps


def next_id(st, letter):
    n = [int(k[1:]) for k in st["items"] if k[0] == letter]
    return "%s%d" % (letter, max(n) + 1 if n else 1)


def live(st, letter):
    return sorted((it for it in st["items"].values() if it["id"][0] == letter and it["status"] == "live"),
                  key=lambda i: i["touched"])


def chain_root(st, it):
    seen = set()
    while it.get("supersedes") and it["supersedes"] in st["items"] and it["id"] not in seen:
        seen.add(it["id"])
        it = st["items"][it["supersedes"]]
    return it


def moved(up):
    return "\nmoved up from the overflow queue: %s" % ", ".join(up) if up else ""


def with_closes(anchors, closes):
    """`anchors` with each `closes` anchor added (a closes anchor is an anchor too: the loss score and the marks see it)."""
    return anchors + [c for c in closes if c not in anchors]


def changed(new, was):
    """A value given that differs from the stored one by more than its spaces and its Unicode form (None: not given, so no
    change)."""
    same = lambda v: unicodedata.normalize("NFC", " ".join((v or "").split()))
    return new is not None and same(new) != same(was)


def session_focus(it):
    """A focus the session opened: one that holds none of the owner's words (every focus an older brain wrote holds them)."""
    src = it.get("source") if isinstance(it.get("source"), dict) else {}
    return str(it.get("id", ""))[:1] == "P" and not (isinstance(src.get("quote"), str) and src["quote"])


def notes_text(notes):
    return "".join("\n" + n for n in notes)


NO_FCNTL = "No module named 'fcntl'"                 # vibemaestro-sdlc's baton on Windows: it locks with fcntl, which is POSIX
BATON_WINDOWS = "vibemaestro-sdlc's baton, which %s, does not run on Windows yet"


def link_reason(anchors):
    """`<state> <anchor> <day>` per anchor, as many as fit the reason's cap, then `(+N more)`."""
    parts = ["%s %s %s" % (a["state"], a["anchor"], a["at"][:10]) for a in anchors]
    out = parts[0][:FIELD_MAX["reason"]]
    for i, p in enumerate(parts[1:], 1):
        rest = len(parts) - i - 1
        if len(out) + 2 + len(p) + (len(" (+%d more)" % rest) if rest else 0) > FIELD_MAX["reason"]:
            return out + " (+%d more)" % (len(parts) - i)
        out += "; " + p
    return out


GOAL_FIELDS = ("done", "not_doing", "review", "scope")     # a goal's own fields, after the text, the quote and the where
SCOPES = ("global", "project")
FIELDS_FOR = "--done, --not-doing and --review are for a goal, --scope for a goal or a decision"
SOUL_RUN_SECONDS = 120


def soul_digest(sl):
    """What the owner's record binds of a SOUL line: its code, action, text and the resolved file, as the dialog showed them.
    A soul_file changed (or a link swapped) between the dialog and the write gives another digest, and the write is refused."""
    return hashlib.sha256(dumps({k: sl[k] for k in ("code", "action", "text", "file")}).encode("utf-8")).hexdigest()


def stored_lines(item):
    """The item an owner write stored, a `field: value` line each (id, kind, text, the owner's words, a window's expiry): the
    result lands in the model's context the moment the dialog returns, the only place a mid-session pin reaches it."""
    quote = (item.get("source") or {}).get("quote")
    rows = [("id", item["id"]), ("kind", item["kind"]), ("text", item["text"]), ("quote", quote)]
    rows += [("expires", item.get("expires"))] if item["kind"] == "window" else []
    return "\n".join("%s: %s" % r for r in rows if r[1] is not None)


def ext_digest(name, what, data):
    """What the owner's record binds of an extension's owner op: the op the dialog showed, which the write must equal."""
    return digest(dumps({"ext": name, "what": what, "data": data}))


BATCH_MIN, BATCH_MAX = 2, 5
BATCH_BYTES = 65536
BATCH_VERBS = ("add", "supersede", "unpin")


def batch_digest(data, text):
    return hashlib.sha256(data + b"\0" + text.encode("utf-8")).hexdigest()


def provenance_lines(it):
    """An imported item's `provenance:` line (the source project, its chain head, the old id) and, for a decision whose own
    quote is empty, the `words:` its chain held at the source; [] for an item written here."""
    p = it.get("import")
    if not isinstance(p, dict):
        return []
    head = str(p.get("head") or "")
    out = ["provenance: imported from %s (key %s) at head %s… (seq %s), was %s%s%s" % (
        p.get("from"), p.get("key"), head[:12], p.get("seq"), p.get("id"),
        "; a selection: its chain was not carried" if p.get("chain") == "selection" else "",
        "; this item superseded it here" if it.get("supersedes") else "")]
    w = p.get("words")
    if isinstance(w, dict):
        out.append('words: "%s" · %s (the owner\'s, on %s at the source)' % (w.get("quote"), w.get("where"), w.get("id")))
    return out


def _isint(v):
    return isinstance(v, int) and not isinstance(v, bool)


def backup_due(conf, last, head, now):
    """A backup is due: a place is named, the brain holds a line, and the last backup went to another place, or its head is
    not this one and it is at least the interval old (or there is none)."""
    ok = last["ok"]
    if not conf or not head or head.get("seq", 0) <= 0:
        return False
    if ok and ok.get("dir") != conf["dir"]:         # a place named since: it holds nothing of this brain yet
        return True
    if ok and ok.get("sha256") == head.get("sha256"):
        return False
    return not (ok and isinstance(ok.get("t"), (int, float)) and now - ok["t"] < conf["every"] * 3600)


def _version_tuple(s):
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", s or "")
    return tuple(int(x) for x in m.groups()) if m else None
