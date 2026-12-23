"""Land a bundle: the owner's import through one dialog, the right brain's import and its ledger."""
import contextlib
import json
import os
import re
import time

import brain_store as s

from brain_transfer_parts.domain.bundle import DIALOG_MAX
from brain_transfer_parts.domain.sources import IMPORTED_LABEL, SUPERSEDES, chain_words, import_dialog, import_texts
from brain_transfer_parts.app.reading import filter_dir
from brain_transfer_parts.app.vetting import blocked, here_index, here_of, over_caps, provenance, source_time

# Set by brain_transfer.py when it loads: the names kept there that these read.
Batch = None
RIGHT_LETTERS = None
import_context = None
replay = None


def commit(d, raw, st, batch):
    """Append the batch's lines, fold them into `st` as `write` does, rewrite the caches; returns the cache warning or "". A
    failed append, cut back whole, is a refusal: nothing was written."""
    try:
        raw = s.append_many(d, raw, batch.ops)
    except OSError as e:
        left = "may be left past head.json" in str(e)  # append_many could not cut the log back: say so, as the store does
        raise s.Refused(1, "the import could not be written (%s)%s" % (s.printable(e), "" if left else ": nothing was written"))
    for b in raw[len(raw) - len(batch.ops):]:
        s.apply(st, json.loads(b.decode("utf-8")))
    return s.caches_after_append(d, st, raw)


def check_source(ctx, d, raw, st):
    """Refuse (1) a bundle that holds this very brain's chain from its first line (this brain, an older state of it, or a fork
    of it), a bundle older than one already imported from its source, and one that forks from it."""
    b, key = ctx["bundle"], ctx["key"]
    n, h = b["head"]["seq"], b["head"]["sha256"]
    restore = "to restore, the owner moves the state directory aside (brain doctor --path) and the bundle is imported into " \
              "an empty brain"
    p = 0                                           # the lines this log and the bundle share from the first, whatever key
    while p < min(len(raw), n) and ctx["hashes"].get(p + 1) == s.line_hash(raw[p]):   # the bundle claims: the log says whose
        p += 1
    if any(ctx["by_seq"][i].get("op") != "claim" for i in range(1, p + 1)):   # more than a claim alike: one chain
        if p == n:
            raise s.Refused(1, "this bundle is this brain at seq %d (it is at seq %d now): nothing to import; %s"
                          % (n, len(raw), restore))
        if ctx["full"] and p == len(raw):
            raise s.Refused(1, "this brain is the bundle's own chain at seq %d, an older state of it: an import would write its "
                             "items twice; %s" % (len(raw), restore))
        raise s.Refused(1, "this bundle shares this brain's first %d lines but not the next: a fork of this brain; ask the "
                         "owner" % p)
    seen = [(p["seq"], p.get("head")) for p in (it.get("import") for it in st["items"].values())
            if isinstance(p, dict) and p.get("key") == key and s._isint(p.get("seq"))]
    if not seen:
        return
    m = max(x[0] for x in seen)
    heads = {x[1] for x in seen if x[0] == m}
    if n < m:
        raise s.Refused(1, "an older bundle of %s (seq %d) than one already imported here (seq %d): a replay is refused"
                      % (b["project"]["name"], n, m))
    if (n == m and h not in heads) or (n > m and ctx["full"] and ctx["hashes"].get(m) not in heads):
        raise s.Refused(1, "this bundle of %s does not continue the chain imported here before (seq %d): the two brains "
                         "diverged; ask the owner" % (b["project"]["name"], m))


def shown(x):
    """A link or an anchor inside the dialog's quotes: a backslash doubled, then `"` and every character that could pass for a
    quote spelled as \\uXXXX, so one cannot read as two and no two read alike."""
    return "".join("\\\\" if c == "\\" else "\\u%04x" % ord(c) if c == '"' or s.quote_like(c) else c for c in s.clean_line(x))


def import_lines(item, sid, words):
    """The dialog's lines for one owner item: the single dialog's form, with the window's whole expiry and a `where` that names
    a source id said so, then a line with the owner's words (its own, or its chain's), its anchors and its links."""
    letter, iid, src = item["id"][0], item["id"], item["source"]
    w = src.get("where")
    frm = 'from "%s"%s' % (w, " (an id at the source)" if SUPERSEDES.fullmatch(w or "") else "")
    if letter == "G":
        head = 'Pin owner goal %s (review %s, scope %s%s), %s, done when "%s", not doing "%s": "%s"' % (
            iid, item["review"], item["scope"], ", jira %s" % item["jira"] if item.get("jira") else "", frm, item["done"], item["not_doing"], item["text"])
    elif letter == "D":
        head = 'Pin owner decision %s (%s)%s, %s: "%s"' % (iid, s.DECISION_KIND, " (scope %s)" % item["scope"]
                                                           if item.get("scope") else "", frm, item["text"])
    else:
        head = 'Grant window %s until %s, %s: "%s"' % (iid, s.now_iso(s.parse_iso(item["expires"]))[:16].replace("T", " ") + "Z",
                                                       frm, item["text"])
    out = ["%s [was %s]" % (head, sid)]
    refs = ["%s %s" % (k, ", ".join('"%s"' % shown(x) for x in item[k])) for k in ("anchors", "links") if item[k]]
    if refs:                                        # a line of its own, each quoted: the words below cannot pass for them
        out.append("   " + "; ".join(refs))
    if src.get("quote"):                            # the words last on their line: nothing after them is theirs to fake
        out.append('   the owner\'s words "%s"' % s.escaped(src["quote"]))
    elif words:
        out.append('   the owner\'s words, on %s at the source%s: "%s"' % (
            words["id"], ' from "%s"' % words["where"] if words["where"] else "", s.escaped(words["quote"])))
    return out


def plan_owner(ctx, st, raw, ops, now, confirm=None):
    """(batch, the dialog's lines per item, the not-imported notes) of `brain owner import`: the bundle's live goals, decisions
    and windows; those already here, blocked, expired, over this brain's caps or past a full left section are named and left
    out."""
    src = ctx["st"]
    _, _, items = here_index(raw, ops, st)
    batch, lines, notes = Batch(raw, st), [], []
    for letter in s.LEFT_LETTERS:
        for it in sorted(s.live(src, letter), key=lambda i: int(i["id"][1:])):
            sid = it["id"]
            o, n = ctx["origins"][sid], batch.lives.get(letter, 0)
            words = chain_words(src, it) if letter in ("D", "W") and not it["source"].get("quote") else None
            if o in items:
                why = "already here as %s" % (here_of(batch.st, items, o, ("live", "queued")) or items[o][0])
            elif letter == "W" and (s.parse_iso(it["expires"]) or 0) <= now:
                why = "expired %s" % it["expires"][:10]
            else:
                why = blocked(ctx, st, items, it, words) or over_caps(it, words) or (
                    "%s holds %d of %d" % (dict(s.SECTIONS)[letter], n, s.cap(letter)) if n >= s.cap(letter) else None)
            if why:
                notes.append("%s (%s)" % (sid, why))
                continue
            item = {"id": batch.new_id(letter, sid), "kind": it["kind"], "pinned": letter == "D", "text": it["text"],
                    "source": {"type": "owner", "quote": it["source"].get("quote"), "where": it["source"]["where"]},
                    "expires": it.get("expires"), "links": list(it.get("links") or []),
                    "anchors": list(it.get("anchors") or []), "supersedes": None}
            if letter == "G":
                item.update({k: it[k] for k in s.GOAL_FIELDS})
                if it.get("jira") is not None:
                    item["jira"] = it["jira"]
            elif letter == "D" and it.get("scope") is not None:
                item["scope"] = it["scope"]
            prov = provenance(ctx, sid, now)
            if words:
                prov["words"] = words
            item["import"] = prov
            op = {"op": "owner-add", "item": item, "t": source_time(it, now), "by": s.by()}
            if confirm:
                op["confirm"] = confirm
            batch.add(op)
            lines.append(import_lines(item, sid, words))
    return batch, lines, notes


def owner_import_ask(d, path):
    """(dialog text, its digest) that guard-owner asks with for `brain owner import FILE`; Refused when nothing would land, or
    when the CLI would refuse the bundle (its text through the sensitive-value filter first), so the owner never approves a
    refused import."""
    ctx = import_context(path)
    s.sanitize(filter_dir(d), import_texts(ctx))
    raw, ops = s.verify(d) if os.path.isfile(os.path.join(d, "hot.jsonl")) else ([], [])
    st = s.fold(ops)
    check_source(ctx, d, raw, st)
    _, lines, notes = plan_owner(ctx, st, raw, ops, time.time())
    if not lines:
        raise s.Refused(1, "nothing to import from %s: %s" % (s.printable(os.path.basename(path)), "; ".join(notes) or
                                                           "it holds no live goal, decision or window"))
    text, digest = import_dialog(ctx, lines, notes)
    if s.units(text) > DIALOG_MAX:
        raise s.Refused(1, "the dialog would be %d units, past the %d of one dialog: export by --scope for smaller bundles"
                      % (s.units(text), DIALOG_MAX))
    return text, digest


def owner_import(args, ns):
    """`brain owner import FILE`: the bundle's goals, decisions and windows, only with a fresh record of the one dialog that
    listed them, whose text this plan must give again (the bundle and this brain unchanged since)."""
    s.check_caller()
    s.check_config()
    if not ns.bundle:
        raise s.Refused(64, "brain owner import FILE")
    ctx = import_context(ns.bundle)
    d = s.state_dir()
    s.sanitize(filter_dir(d), import_texts(ctx))
    now = time.time()
    with s.locked(d):
        raw, ops = s.verify(d)
        st = s.fold(ops)
        s.check_writer(st)
        rec, path = s.take_record(d, args, st)
        check_source(ctx, d, raw, st)
        s.test_pause()
        batch, lines, notes = plan_owner(ctx, st, raw, ops, now, {"asked": True, "mode": rec["mode"], "record": rec["id"]})
        if rec.get("plan") != import_dialog(ctx, lines, notes)[1]:
            raise s.Refused(6, "the bundle or this brain changed since the owner's dialog, or the dialog was not for this import: "
                             "nothing was written; ask the owner again")
        if not batch.news():
            raise s.Refused(1, "nothing to import")
        warn = commit(d, raw, st, batch)
        with contextlib.suppress(OSError):
            os.unlink(path)
    s.episode_line(d, s.session_id(), "owner-import", key=ctx["key"], seq=ctx["bundle"]["head"]["seq"], landed=len(batch.news()))
    landed_ids = ["%s as %s" % (op["item"]["import"]["id"], op["item"]["id"]) for op in batch.news()]
    return "imported from %s (key %s): %s%s\nnext: `brain import FILE` lands the right brain and replays the ledger%s" % (
        ctx["bundle"]["project"]["name"], ctx["key"], "; ".join(landed_ids),
        "\nnot imported: %s" % "; ".join(notes) if notes else "", warn)


def only_letters(only):
    """The letters `--only` names (`TF`, `T,F`), every one of the right brain; None without it."""
    if not only:
        return None
    letters = set(only.replace(",", "").upper())
    if not letters or letters - set(RIGHT_LETTERS):
        raise s.Refused(64, "--only takes letters of the right brain (%s), like TF" % "".join(RIGHT_LETTERS))
    return letters


def plan_right(ctx, st, ops, raw, letters, now):
    """(batch, report) of `brain import`: the right brain's live then queued items as `brain op add` writes them, references
    remapped (an item whose goal or focus has not landed waits; a Next item or a running session whose focus is not live at
    the source lands untied, as the source shows it), then the ledger's events of what is here."""
    src = ctx["st"]
    lines_here, same, items = here_index(raw, ops, st)
    batch, mapped = Batch(raw, st), {}
    rep = {k: [] for k in ("landed", "waiting", "skipped", "already")}

    def now_id(sid, ok=("live",), index=items):
        if sid in mapped:
            return mapped[sid]
        return here_of(batch.st, index, ctx["origins"].get(sid), ok) if sid in ctx["origins"] else None

    for letter in RIGHT_LETTERS:
        if letters and letter not in letters:
            continue
        for it in sorted(s.live(src, letter), key=lambda i: int(i["id"][1:])) + s.queue(src, letter):
            sid, refs, wait, note = it["id"], {}, None, ""
            o = ctx["origins"][sid]
            if o in items:
                rep["already"].append("%s (here %s)" % (sid, here_of(batch.st, items, o, ("live", "queued")) or items[o][0]))
                continue
            why = blocked(ctx, st, items, it)
            goal = s.goal_of(src, it) if letter == "P" else s.last_of(src, it["goal"]) if letter == "S" and it.get("goal") else None
            focus = s.last_of(src, it["focus"]) if letter in s.FOCUSED and isinstance(it.get("focus"), str) else None
            for key_, ref in (("goal", goal), ("focus", focus)):
                if ref is None or why or wait:
                    continue
                if (src["items"].get(ref) or {}).get("status") != "live":
                    if key_ == "focus":
                        note = " (untied: its focus %s is not live at the source)" % ref
                    else:
                        why = "its goal %s is not live at the source" % ref
                elif now_id(ref) is None:
                    wait = "its %s %s has not landed here" % (key_, ref)
                else:
                    refs[key_] = now_id(ref)
            why = why or (None if wait else over_caps(it))
            if why or wait:
                rep["skipped" if why else "waiting"].append("%s (%s)" % (sid, why or wait))
                continue
            nid = batch.new_id(letter, sid)
            name, up = batch.placement(letter)
            item = {"id": nid, "kind": it["kind"], "pinned": False, "text": it["text"],
                    "source": (dict(s.SESSION_SOURCE, quote=it["source"]["quote"], where=it["source"]["where"])
                               if letter in ("P", "R") and it["source"].get("quote") is not None else dict(s.SESSION_SOURCE)),
                    "expires": it.get("expires"), "links": list(it.get("links") or []),
                    "anchors": list(it.get("anchors") or []), "supersedes": None}
            if it.get("closes"):
                item["closes"] = list(it["closes"])
                at = it.get("closes_at") if isinstance(it.get("closes_at"), dict) else {}
                at = {k: v for k, v in at.items() if k in [c.lower() for c in it["closes"]] and isinstance(v, str)
                      and s.parse_iso(v) is not None}
                if at:                              # when a linked anchor joined at the source: it still never closes on older work
                    item["closes_at"] = at
            item.update({k: it[k] for k in ("due", "no_goal", "jira", "blocks") + (("done", "not_doing") if letter == "P" else ())
                         if it.get(k) is not None})
            item.update(refs)
            item["import"] = provenance(ctx, sid, now)
            op = {"op": name, "item": item, "t": source_time(it, now), "by": s.by()}
            if up:
                op["promote"] = up
            batch.add(op)
            mapped[sid] = nid
            rep["landed"].append("%s as %s%s%s" % (sid, nid, " (queued)" if name == "overflow-add" else "", note))
    rep.update(replay(ctx, batch, lines_here, lambda sid, ok=("live",): now_id(sid, ok, same), ops, now,
                      lambda sid: now_id(sid, ("live", "queued"))))
    rep["owner"] = [it["id"] for letter in s.LEFT_LETTERS for it in sorted(s.live(src, letter), key=lambda i: int(i["id"][1:]))
                    if ctx["origins"][it["id"]] not in items and not blocked(ctx, st, items, it, chain_words(src, it)
                                                                                 if letter in ("D", "W") and not it["source"]
                                                                                 .get("quote") else None)
                    and not (letter == "W" and (s.parse_iso(it["expires"]) or 0) <= now)]
    rep["retired"] = ["%s (here %s)" % (sid, here_of(batch.st, items, o, ("live", "queued")))
                      for sid, o in sorted(ctx["origins"].items(), key=lambda kv: (kv[0][0], int(kv[0][1:])))
                      if o in items and here_of(batch.st, items, o, ("live", "queued"))
                      and src["items"][sid]["status"] not in ("live", "queued")]
    return batch, rep


def imported_label(session, key):
    """A replayed event's session: a label an import wrote, kept as it is when it has exactly that shape (so imported evidence
    imported again keeps its sessions apart), else `~imported@<key>:<8 plain characters of the source's>`: never a session of
    this brain, and never text from the bundle longer than those 8."""
    if IMPORTED_LABEL.fullmatch(session):
        return session
    if session.startswith("pr:"):                   # a PR as its session (merge-evidence): its prefix is the same for every PR
        return "~imported@%s:%s" % (key, s.digest(session)[:8])
    return "~imported@%s:%s" % (key, re.sub(r"[^A-Za-z0-9-]", "", session.lstrip("~"))[:8] or "unknown")


def import_bundle(path, only=None):
    """`brain import FILE [--only LETTERS]`: the session's half of an import, as `brain op` writes (the writer, under the
    lock, one batch): the right brain's items, then the ledger of what is here. Prints what landed, waits, was skipped or
    was here already, and the owner items left for `brain owner import FILE`."""
    s.check_caller()
    s.check_config()
    letters = only_letters(only)
    ctx = import_context(path)
    d = s.state_dir()
    s.sanitize(filter_dir(d), import_texts(ctx))
    now = time.time()
    with s.locked(d):
        raw, ops = s.verify(d)
        st = s.fold(ops)
        s.check_writer(st)
        check_source(ctx, d, raw, st)
        s.test_pause()
        batch, rep = plan_right(ctx, st, ops, raw, letters, now)
        warn = commit(d, raw, st, batch) if batch.news() else ""
    b = ctx["bundle"]
    s.episode_line(d, s.session_id(), "import", key=ctx["key"], seq=b["head"]["seq"], landed=len(rep["landed"]),
                   events=sum(rep["replayed"].values()))
    out = ["imported from %s (key %s), %s head %s… (seq %d):" % (
        b["project"]["name"], ctx["key"], "its chain verified to" if ctx["full"] else "a selection (its chain not carried),",
        b["head"]["sha256"][:12], b["head"]["seq"])]
    for k, title in (("landed", "landed"), ("waiting", "waiting"), ("skipped", "skipped"), ("already", "already here"),
                     ("retired", "retired at the source since")):
        if rep[k]:
            out.append("%s: %s" % (title, "; ".join(rep[k])))
    if rep["replayed"]:
        out.append("ledger: %d events replayed (%s)" % (sum(rep["replayed"].values()), ", ".join(
            "%s %d" % kv for kv in sorted(rep["replayed"].items()))))
    if rep["events_wait"]:
        out.append("ledger waiting for its item: %s" % ", ".join("%s %d" % kv for kv in sorted(rep["events_wait"].items())))
    if rep["events_left"]:
        out.append("ledger left out: %d events a line carrying a placeholder wrote" % rep["events_left"])
    if rep["owner"]:
        out.append("owner items, for the owner's dialog: %s (`brain owner import FILE`, alone in its turn, then `brain import "
                   "FILE` again)" % ", ".join(rep["owner"]))
    if not batch.news():
        out.append("nothing new to write")
    return "\n".join(out) + warn
