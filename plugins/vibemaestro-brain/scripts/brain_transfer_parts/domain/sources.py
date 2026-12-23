"""Where an imported item came from: its source, its origin line, the chain it continues, the dialog's text."""
import hashlib
import re

from brain_transfer_parts.domain.bundle import HASH_RE, texts_of

SUPERSEDES = re.compile(r"supersedes [GDW][1-9][0-9]{0,5}")   # the `where` an owner supersede writes: an id of the source


def landing_items(ctx):
    """The bundle's items an import could land: live and queued."""
    return [it for it in ctx["st"]["items"].values() if it["status"] in ("live", "queued")]


def import_texts(ctx):
    """Every text an import of the bundle could write (its live and queued items whole, the words of their chains, its
    ledger's events, its project's name): one run of the sensitive-value filter takes them all, before the lock."""
    items = landing_items(ctx)
    words = [w for w in (chain_words(ctx["st"], it) for it in items if it["id"][0] in ("D", "W")) if w]
    ev = [e for v in ctx["led"].values() for e in v["events"]]
    return list(dict.fromkeys(texts_of(items) + texts_of(words) + [x for e in ev for x in (e.get("pointer"), e.get("differed"),
                                                                                          e.get("measure")) if isinstance(x, str)]
                              + [ctx["bundle"]["project"]["name"]]))


def source_line(ctx, iid):
    """The hash of the bundle's line that wrote item `iid` (None when it holds none)."""
    return ctx["hashes"].get(ctx["wrote"].get(iid))


IMPORTING = ("add", "overflow-add", "owner-add")    # the ops an import writes an item with (a supersede is a new item)


def _hash_of(p, key):
    v = p.get(key) if isinstance(p, dict) else None
    return v if isinstance(v, str) and HASH_RE.fullmatch(v) else None


def origin(x, line, wrote_op=None, carried=False):
    """Where an item or an op first came from: the `import.line` it carries from an earlier import, else `line`, the hash of
    its own line. For an item, `wrote_op` is the op that wrote it: only an add carries an import's origin, since a supersede
    copies the provenance of the item it replaces into an item of its own; and a line carried with a placeholder names no
    origin but its own (the chain does not vouch for what it says)."""
    if carried or (wrote_op is not None and wrote_op.get("op") not in IMPORTING):
        return line
    return _hash_of(x.get("import"), "line") or line


CONTINUES_MAX = 32                  # origins one item records it continues, however many edits and restores it went through


def continued(x, line, wrote_op=None, carried=False):
    """The origins an item continues, as a tuple: those an import recorded (`import.continues`, every generation of edits and
    restores), and, for an item a supersede wrote with the provenance of the item it replaced, that item's origin too; none for
    a carried line."""
    p = x.get("import") if isinstance(x.get("import"), dict) else {}
    if carried:
        return ()
    c = p.get("continues")
    out = [h for h in ([c] if isinstance(c, str) else c if isinstance(c, list) else []) if isinstance(h, str) and HASH_RE.fullmatch(h)]
    if wrote_op is not None and wrote_op.get("op") not in IMPORTING and _hash_of(p, "line"):
        out.insert(0, p["line"])
    return tuple(dict.fromkeys(out))[:CONTINUES_MAX]


def chain_words(src, it):
    """{"id", "quote", "where"} of the nearest item before `it` in its supersede chain that holds the owner's words; None."""
    x, seen = it, set()
    while isinstance(x.get("supersedes"), str) and x["id"] not in seen:
        seen.add(x["id"])
        x = src["items"].get(x["supersedes"])
        if x is None:
            return None
        s_ = x.get("source") if isinstance(x.get("source"), dict) else {}
        if isinstance(s_.get("quote"), str) and s_["quote"]:
            return {"id": x["id"], "quote": s_["quote"], "where": s_.get("where")}
    return None


def import_dialog(ctx, lines, notes):
    """(the owner import's dialog text, its SHA-256 with the bundle's): the lines of each owner item that lands, numbered."""
    b = ctx["bundle"]
    p, h = b["project"], b["head"]
    chain = ("chain verified to head %s at seq %d" % (h["sha256"][:12], h["seq"]) if ctx["full"] else
             "a selection: its chain is not carried; head %s at seq %d" % (h["sha256"][:12], h["seq"]))
    if ctx["carried"]:                              # the chain does not vouch for these lines: nothing they wrote lands
        chain += ", but for %d line%s carrying a placeholder" % (len(ctx["carried"]), "" if len(ctx["carried"]) == 1 else "s")
    out = ["Import %d owner item%s from the brain of %s (key %s, %s; bundle %s):"
           % (len(lines), "" if len(lines) == 1 else "s", p["name"], p["key"], chain, ctx["sha"][:12])]
    for i, item in enumerate(lines, 1):
        out += ["%d. %s" % (i, item[0])] + item[1:]
    if notes:
        out.append("Not imported: %s." % "; ".join(notes))
    out.append("Each keeps the owner's words verbatim and a provenance line naming %s and its chain head." % p["name"])
    text = "\n".join(out)
    return text, hashlib.sha256((text + "\n" + ctx["sha"]).encode("utf-8")).hexdigest()


IMPORTED_LABEL = re.compile(r"~imported@[0-9a-f]{12}:[A-Za-z0-9-]{1,8}")
