"""Vet what an import would land: each item and event, where it lands, what blocks it."""
import brain_store as s

from brain_transfer_parts.domain.bundle import TIME_SKEW, wrote_by
from brain_transfer_parts.domain.sources import chain_words, continued, landing_items, origin

# Set by brain_transfer.py when it loads: the names kept there that these read.
SOURCE_KEYS = None


def vet_item(it):
    """Refused (1) for an item no store of this brain would have written: a kind that is not its letter's, a source that is
    not its kind's or holds another key, a field of the wrong type or over its fixed cap, a `"` or a look-alike quote in an
    owner item's field the dialog shows before a quote. A text or a quote over this brain's own (configurable) cap is no
    refusal: the plan skips that item."""
    letter, owner = it["id"][0], it["id"][0] in s.OWNER_LETTERS
    if not isinstance(it.get("kind"), str) or s.KINDS.get(it["kind"]) != letter:
        raise s.Refused(1, "its kind is not its letter's")
    if not isinstance(it.get("text"), str):
        raise s.Refused(1, "its text is not a text")
    s.check_text("text", it["text"], cap=s.RANGES["text_max"][1])
    src = it.get("source")
    if not isinstance(src, dict) or src.get("type") != ("owner" if owner else s.SESSION_SOURCE["type"]):
        raise s.Refused(1, "its source is not %s" % ("the owner's" if owner else "the session's"))
    if set(src) - SOURCE_KEYS:
        raise s.Refused(1, "its source holds a key a store never writes")
    if letter == "P" and (src.get("quote") is None) != (src.get("where") is None):
        raise s.Refused(1, "its owner's words and where they were said do not go together")
    if letter == "P" and src.get("quote") is None and it.get("done") is None:    # one the session opened, as `brain op` refuses it
        raise s.Refused(1, "a focus the session opened without its done when")
    for field, req in (("quote", letter in ("G", "R")), ("where", owner or letter == "R")):
        v = src.get(field)
        if v is None and not req:
            continue
        if not isinstance(v, str):
            raise s.Refused(1, "its %s is not a text" % field)
        s.check_text(field, v, cap=s.RANGES["quote_max"][1] if field == "quote" else None)
    for field, v in (("text", it["text"]), ("where", src.get("where")), ("done", it.get("done")),
                     ("not-doing", it.get("not_doing"))):
        if owner and isinstance(v, str) and '"' in v:
            raise s.Refused(1, "its %s holds a double quote, which the owner's dialog cannot show as one field" % field)
        c = s.quote_like(v) if owner and field != "text" and isinstance(v, str) else None
        if c:
            raise s.Refused(1, "its %s holds U+%04X, which can pass for the dialog's quote" % (field, ord(c)))
    for field in ("links", "anchors"):
        v = it.get(field) or []
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise s.Refused(1, "its %s are not texts" % field)
        s.check_list(field[:-1], v)
    if it.get("blocks") is not None:              # a queue item's blocked work, as `brain op add --blocks` checks it
        if letter != "Q" or not isinstance(it["blocks"], str):
            raise s.Refused(1, "its blocks is not a queue item's text")
        s.check_text("blocks", it["blocks"])
    closes = it.get("closes")
    if closes is not None:
        if not (isinstance(closes, list) and all(isinstance(x, str) for x in closes) and s.closes_list(letter, closes) == closes):
            raise s.Refused(1, "its closes anchors are not this store's")
    exp = it.get("expires")
    if (exp is not None and (not isinstance(exp, str) or s.parse_iso(exp) is None)) or (letter == "W" and exp is None):
        raise s.Refused(1, "its expiry is not a time")
    if letter == "G":
        for field, key in (("done", "done"), ("not-doing", "not_doing")):
            if not isinstance(it.get(key), str):
                raise s.Refused(1, "its %s is not a text" % field)
            s.check_text(field, it[key])
        if s.parse_day(it.get("review")) is None or it.get("scope") not in s.SCOPES:
            raise s.Refused(1, "its review day or scope is not a goal's")
    if letter == "P":                               # a focus's words: a text of the largest quote a store allows, or none
        for field, key in (("done", "done"), ("not-doing", "not_doing")):
            if it.get(key) is not None and not isinstance(it[key], str):
                raise s.Refused(1, "its %s is not a text" % field)
            if it.get(key) is not None:             # a store never writes an empty word
                s.check_text(field, it[key], cap=s.RANGES["quote_max"][1])
    if letter == "D" and it.get("scope") is not None and it.get("scope") not in s.SCOPES:
        raise s.Refused(1, "its scope is not global or project")
    for key, want in (("goal", "G"), ("focus", "P")):
        v = it.get(key)
        if v is not None and not (isinstance(v, str) and v[:1] == want and s.ID_RE.fullmatch(v)):
            raise s.Refused(1, "its %s is not a %s id" % (key, want))
    if letter == "P" and it.get("goal") is None:
        raise s.Refused(1, "a focus without its goal")
    if it.get("due") is not None and s.parse_day(it.get("due")) is None:
        raise s.Refused(1, "its due day is not a day")
    jira = it.get("jira")
    if jira is not None and not (isinstance(jira, str) and letter in ("G", "P") and len(jira) <= s.JIRA_MAX
                                 and s.JIRA_RX.fullmatch(jira)):
        raise s.Refused(1, "its jira is not a Jira issue key of a goal or a focus")
    if it.get("no_goal") is not None:
        if not isinstance(it["no_goal"], str):
            raise s.Refused(1, "its reason for no goal is not a text")
        s.check_text("reason", it["no_goal"])


def vet_words(w):
    """Refused (1) for the owner's words an owner supersede left on an earlier item of a chain, as an import would carry them:
    a quote of the wrong type or over the largest cap a store allows, a `where` with a quote (the dialog shows it before
    them)."""
    if not isinstance(w["quote"], str) or (w["where"] is not None and not isinstance(w["where"], str)):
        raise s.Refused(1, "the owner's words of its chain are not texts")
    s.check_text("quote", w["quote"], cap=s.RANGES["quote_max"][1])
    if w["where"] is not None:
        s.check_text("where", w["where"])
        if '"' in w["where"] or s.quote_like(w["where"]):
            raise s.Refused(1, "the where of its chain's words holds a quote")


def vet_event(e):
    """Refused (1) for a ledger event no store would have written: a result, a pointer, a what-differed or a measure of the
    wrong type, missing or over its cap, a quote in a measure (the card shows it in quotes)."""
    need = {"held": () if e.get("via") == "hit" else ("pointer",), "broke": ("pointer", "differed"),
            "progress": ("measure", "pointer")}.get(e.get("result"))
    if need is None:
        raise s.Refused(1, "its result is not held, broke or progress")
    for field in ("pointer", "differed", "measure"):
        v = e.get(field)
        if v is None and field not in need:
            continue
        if not isinstance(v, str):
            raise s.Refused(1, "its %s is not a text" % field)
        s.check_text(field, v)
    m = e.get("measure")
    if isinstance(m, str) and ('"' in m or s.quote_like(m)):
        raise s.Refused(1, "its measure holds a quote")
    if not isinstance(e.get("session"), str) or e.get("via") not in (None, "hit"):
        raise s.Refused(1, "its session or its via is not a store's")


def vet_problems(ctx):
    """What `vet_item`, `vet_words` and `vet_event` refuse in what an import of the bundle could write."""
    out = []
    for it in sorted(landing_items(ctx), key=lambda i: (i["id"][0], int(i["id"][1:]))):
        try:
            vet_item(it)
            w = chain_words(ctx["st"], it) if it["id"][0] in ("D", "W") and not it["source"].get("quote") else None
            if w:
                vet_words(w)
        except s.Refused as e:
            out.append("its %s: %s" % (it["id"], e.msg))
    for v in ctx["led"].values():
        for e in v["events"]:
            try:
                vet_event(e)
            except s.Refused as e2:
                out.append("its line seq %s: %s" % (e.get("seq"), e2.msg))
    return out


def here_index(raw, ops, st):
    """(the origins of this brain's lines and ops, {the origin of each of its items: [its ids]}, the same with the origins each
    item continues as well). The first map is what an item is, the second also what it stands for: an edit here, restored,
    stands for what it replaced, so the original is not landed again, but the original's evidence is not the edit's (a
    supersede starts a rule's evidence again)."""
    hashes, wrote = [s.line_hash(b) for b in raw], wrote_by(ops)
    lines, items, known = set(hashes), {}, {}
    for op in ops:
        lines.add(origin(op, None))
    for it in st["items"].values():
        seq = wrote.get(it["id"])
        ok = s._isint(seq) and 0 < seq <= len(hashes)
        how = (it, hashes[seq - 1] if ok else None, ops[seq - 1] if ok else {})
        o = origin(*how)
        if o:
            items.setdefault(o, []).append(it["id"])
        for x in dict.fromkeys((o,) + continued(*how)):
            if x:
                known.setdefault(x, []).append(it["id"])
    lines.discard(None)
    return lines, items, known


def here_of(st, items, o, ok=("live",)):
    """The item here an origin `o` landed as, followed through a supersede here, when its status is one of `ok`; else None."""
    for iid in sorted(items.get(o, ()), key=lambda i: int(i[1:])):
        end = s.last_of(st, iid)
        if (st["items"].get(end) or {}).get("status") in ok:
            return end
    return None


def provenance(ctx, sid, now):
    """An imported item's `import`: the source project, its key, the bundle's head, the source id, the origin of the line that
    wrote it, its source time, whether the chain was carried, and when it was written here."""
    b = ctx["bundle"]
    return {"from": b["project"]["name"], "key": ctx["key"], "head": b["head"]["sha256"], "seq": b["head"]["seq"], "id": sid,
            "line": ctx["origins"][sid], "created": ctx["st"]["items"][sid].get("created"),
            "chain": "full" if ctx["full"] else "selection", "at": s.now_iso(now),
            **({"continues": list(ctx["continues"][sid])} if ctx["continues"].get(sid) else {})}


def source_time(it, now):
    """An item's time at the source when it reads as a past time, else `now`: an imported item keeps its date."""
    t = s.parse_iso(it.get("created") or "") if isinstance(it.get("created"), str) else None
    return it["created"] if t is not None and t <= now + TIME_SKEW else s.now_iso(now)


def over_caps(it, words=None):
    """Why an item exceeds this brain's own caps (a text, the owner's words, those of its chain), which the source may have set
    higher; None when it fits."""
    letter, q = it["id"][0], (it.get("source") or {}).get("quote")
    if s.units(it["text"]) > s.text_max(letter):
        return "its text is %d units, over this brain's cap of %d" % (s.units(it["text"]), s.text_max(letter))
    for what, x in (("the owner's words are", q if letter in s.QUOTED else None),
                    ("the owner's words of its chain are", (words or {}).get("quote")),
                    ("its done when is", it.get("done") if letter == "P" else None),
                    ("its not doing is", it.get("not_doing") if letter == "P" else None)):
        if isinstance(x, str) and s.units(x) > s.quote_max():
            return "%s %d units, over this brain's cap of %d" % (what, s.units(x), s.quote_max())
    return None


def blocked(ctx, st, items, it, words=None):
    """Why a bundle's item may not land whatever this brain's room: a line carried with a placeholder wrote it (or the words of
    its chain), or its chain holds an item that came here before and was retired here; None otherwise."""
    src, carried = ctx["st"], ctx["carried"]
    if ctx["wrote"].get(it["id"]) in carried or (words and ctx["wrote"].get(words["id"]) in carried):
        return "its line carries a placeholder: the chain does not vouch for it; re-add it by hand if it holds"
    if it["id"][0] == "P" and any(op.get("op") == "words" and op.get("id") == it["id"] and op.get("seq") in carried
                                  for op in ctx["ops"]):   # a `words` line is no item writer; an earlier item's words went into the supersede line
        return "its words line carries a placeholder: the chain does not vouch for it; re-add it by hand if it holds"
    x, seen = it, set()
    while isinstance(x.get("supersedes"), str) and x["id"] not in seen:
        seen.add(x["id"])
        x = src["items"].get(x["supersedes"])
        if x is None:
            break
        for iid in items.get(ctx["origins"].get(x["id"]), ()):
            end = s.last_of(st, iid)
            if (st["items"].get(end) or {}).get("status") not in ("live", "queued"):
                return "it supersedes %s at the source, which was retired here (as %s)" % (x["id"], end)
    return None
