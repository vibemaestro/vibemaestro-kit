"""vibemaestro-brain transfer: export, import, backup and restore of a project's brain, as one bundle.

A bundle is one JSON file: a brain's log line by line as it was written, its chain head, and copies of what the log holds (the
live and queued items, the overflow queue, the ledger) for readers. Every check and every import works from the log. `brain
import` lands the right brain as `brain op add` writes it and replays the ledger; `brain owner import` lands the left brain
through one dialog bound to its record. The owner names a private place for backups; `brain backup` writes one there.

Loaded only by the commands that need it (`brain export`, `import`, `backup`, `doctor --bundle`, `owner import`, `owner
backup`, and guard-owner for those two): no SessionStart command imports it, so the hooks never compile it
(tests/test-brain-transfer.sh [l] holds that). What the hooks read of the backups (is one due, the card and doctor lines) stays
in brain_store. Standard library only.
"""
import contextlib
import hashlib
import json
import os
import re
import stat
import time

import brain_store as s


# --- bundles: export, check, import -------------------------------------------------------------------------------------------
# A bundle is one JSON file: a brain's log line by line as it was written, its chain head, and copies of what the log holds
# (the live and queued items, the overflow queue, the ledger) for readers. Every check and every import works from the log:
# its chain is checked as `verify` checks the brain's, and its copies must equal its fold. This machine's paths become
# placeholders; a line that changed is carried with its original hash. A bundle is data: nothing in it is run or used as a
# path, and its text passes the guards of a write before anything lands. An import only appends: `brain import` the right
# brain as `brain op add` writes it, and the ledger's events; `brain owner import` the left brain, through one dialog.

from brain_transfer_parts.domain.bundle import BUNDLE_MAGIC, BUNDLE_VERSION, BUNDLE_MAX  # noqa: E402,F401
BUNDLE_KEYS = frozenset(("bundle", "version", "format", "exported", "project", "scope", "head", "log", "items", "queue",
                         "ledger", "placeholders"))
from brain_transfer_parts.domain.bundle import BUNDLE_SCOPES, PLACEHOLDERS, NAME_RE, KEY_RE, HASH_RE  # noqa: E402,F401
# the ids and hashes the brain writes itself, by where it writes them (an op's prev, its writer, its record, an evidence op's
# session label, an import's key and hashes): never text, and a random id can read as a phone number to the filter. Every other
# string of an op or an item, at any depth and under any key, is text, filtered as a write's
IMPORT_IDS = frozenset(("key", "head", "line"))
RIGHT_LETTERS = dict(s.HALVES)["right"]
from brain_transfer_parts.domain.bundle import (  # noqa: E402,F401
    DIALOG_MAX, TIME_SKEW, _pairs, _no_constant, strict_json, texts_of, structural, item_scope, ITEM_WRITERS, wrote_by,
    selection_seqs)
from brain_transfer_parts.app.building import (  # noqa: E402,F401
    bad_string, within, machine_paths, other_spellings, redacted, project_id, bundle_copies, build_bundle)


def write_new(path, data):
    """`data` into a new file, 0600; FileExistsError when anything is at `path`, a symlink included."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | s.O_BINARY, 0o600)
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view):]
        os.fsync(fd)
    except OSError:
        os.close(fd)
        with contextlib.suppress(OSError):
            os.unlink(path)
        raise
    os.close(fd)


from brain_transfer_parts.app.building import section_counts  # noqa: E402,F401


def export(out, scope=None):
    """`brain export --out FILE [--scope global|project]`: one bundle of this project's brain, into a new file. A read: it
    needs no session and writes nothing to the brain but one Episode Log line."""
    scope = scope or "all"
    if scope not in BUNDLE_SCOPES:
        raise s.Refused(64, "--scope is global or project (without it, the whole brain)")
    d = s.state_dir()
    if not os.path.isfile(os.path.join(d, "hot.jsonl")):
        raise s.Refused(1, "no brain state for this project yet: nothing to export")
    target = os.path.abspath(out)
    if within(os.path.dirname(target), s.state_root()):
        raise s.Refused(1, "--out lies in the brain's state root: a bundle goes outside it")
    if os.path.lexists(target):
        raise s.Refused(1, "%s exists: a bundle is written to a new file" % target)
    b, changed = build_bundle(d, scope)
    data = (s.dumps(b) + "\n").encode("utf-8")
    if len(data) > BUNDLE_MAX:
        raise s.Refused(1, "the bundle would be %d bytes, past the %d a bundle may hold: export by --scope" % (len(data), BUNDLE_MAX))
    try:
        write_new(target, data)
    except OSError as e:
        raise s.Refused(1, "%s cannot be written (%s)" % (target, e.__class__.__name__))
    s.episode_line(d, s.session_id(), "export", scope=scope, seq=b["head"]["seq"], lines=len(b["log"]))
    return "exported %s at seq %d (head %s…), %s: %s; %d log line%s%s; to %s" % (
        b["project"]["name"], b["head"]["seq"], b["head"]["sha256"][:12], "the whole brain" if scope == "all" else
        "the %s goals and decisions" % scope, section_counts(b["items"]) or "no item", len(b["log"]),
        "" if len(b["log"]) == 1 else "s", ", %d with a placeholder (%s)" % (changed, " ".join(b["placeholders"])) if changed
        else "", target)


def read_bundle(path):
    """(bundle, the SHA-256 of its bytes): a regular file, not a symlink, at most BUNDLE_MAX bytes, one JSON value with no
    repeated key; Refused(1) otherwise. Nothing in it is opened, run or used as a path."""
    name = s.printable(path)
    try:
        st_ = os.lstat(path)
    except OSError as e:
        raise s.Refused(1, "%s cannot be read (%s)" % (name, e.__class__.__name__))
    if stat.S_ISLNK(st_.st_mode):
        raise s.Refused(1, "%s is a symlink: name the bundle's own file" % name)
    if not stat.S_ISREG(st_.st_mode):
        raise s.Refused(1, "%s is not a regular file" % name)
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0) | s.O_BINARY)
        with os.fdopen(fd, "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise s.Refused(1, "%s is not a regular file" % name)
            data = f.read(BUNDLE_MAX + 1)
    except OSError as e:
        raise s.Refused(1, "%s cannot be read (%s)" % (name, e.__class__.__name__))
    if len(data) > BUNDLE_MAX:
        raise s.Refused(1, "%s is larger than a bundle may be (%d bytes)" % (name, BUNDLE_MAX))
    try:
        b = strict_json(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError) as e:
        raise s.Refused(1, "%s is not a bundle: not one JSON object (%s)" % (name, s.printable(str(e))[:80]))
    return b, hashlib.sha256(data).hexdigest()


from brain_transfer_parts.app.reading import bundle_shape  # noqa: E402,F401


def bundle_check(b, now=None):
    """([problems], context) of a bundle `read_bundle` read. The context, None while the bundle cannot be folded, holds its
    ops, the hash of each of its lines by seq, its fold and whether it carries the full chain."""
    now = time.time() if now is None else now
    out = bundle_shape(b)
    if out:
        return out, None
    full, h = b["scope"] == "all", b["head"]
    ops, hashes, last = [], {}, 0
    for e in b["log"]:
        seq = e["seq"]
        try:
            op = strict_json(e["line"])
        except (ValueError, RecursionError):
            return ["log seq %d: its line is not JSON" % seq], None
        if not isinstance(op, dict) or op.get("seq") != seq:
            return ["log seq %d: its line holds another seq" % seq], None
        if full and seq != last + 1:
            return ["its log goes from seq %d to %d: a line is missing or out of place" % (last, seq)], None
        if not full and not last < seq <= h["seq"]:
            return ["log seq %d: out of order, or past its head" % seq], None
        want = s.GENESIS if seq == 1 else hashes.get(seq - 1)
        if want is not None and op.get("prev") != want:
            return ["log seq %d: its prev is not the hash of line %d: the chain is broken (an edit or a splice)" % (seq, seq - 1)], None
        if "sha256" in e and (e["sha256"] == s.line_hash(e["line"].encode("utf-8"))
                              or not any(ph in e["line"] for ph in b["placeholders"])):
            return ["log seq %d: carried with its source's hash, yet it holds none of the bundle's placeholders: only a line "
                    "that changed for one keeps its source's hash" % seq], None   # else any line could take the chain's word
        hashes[seq] = e.get("sha256") or s.line_hash(e["line"].encode("utf-8"))
        ops.append(op)
        last = seq
    if full and (last != h["seq"] or (hashes[last] if last else s.GENESIS) != h["sha256"]):
        return ["its head (seq %d) is not the end of its log (seq %d, hash %s…): the chain is cut or spliced"
                % (h["seq"], last, (hashes[last] if last else s.GENESIS)[:12])], None
    bad = bad_string(ops) or bad_string({k: v for k, v in b.items() if k != "log"})
    if bad is not None:
        out.append("a string holds a control, format or invisible character: %s" % s.printable(bad)[:80])
    for op in ops:
        t = s.parse_iso(op["t"]) if isinstance(op.get("t"), str) else None
        if t is None or t > now + TIME_SKEW:
            out.append("log seq %d: its time is not a past time" % op["seq"])
            break
    if not full:
        odd = [op["seq"] for op in ops if op.get("op") not in ("owner-add", "owner-supersede", "owner-demote")
               or not isinstance(op.get("item"), dict) or str(op["item"].get("id", ""))[:1] not in ("G", "D")]
        if odd:
            return out + ["a selection holds only the lines of goals and decisions: seq %d is not one" % odd[0]], None
    try:
        import brain_ledger
        st = s.fold(ops)
        led = brain_ledger.read(ops)
        copies = json.loads(s.dumps(bundle_copies(st, ops, led)))
    except s.Refused as e:
        return out + ["its log does not fold: %s" % e.msg], None
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
        return out + ["its log does not fold: a malformed op (%s)" % e.__class__.__name__], None
    for name, got in zip(("items", "queue", "ledger"), copies):
        if b[name] != got:
            out.append("its copy of the %s differs from the fold of its log" % name)
    carried = {e["seq"] for e in b["log"] if "sha256" in e}
    return out, {"ops": ops, "hashes": hashes, "st": st, "full": full, "led": led, "copies": copies, "carried": carried,
                 "by_seq": {op["seq"]: op for op in ops}}


from brain_transfer_parts.app.reading import filter_dir  # noqa: E402,F401


def bundle_doctor(path, now=None):
    """`brain doctor --bundle FILE`: [(level, text)] of one bundle read on its own; no brain is read or written."""
    try:
        b, sha = read_bundle(path)
    except s.Refused as e:
        return [("problem", e.msg)]
    problems, ctx = bundle_check(b, now)
    out = [("problem", p) for p in problems]
    if ctx is None:
        return out
    h, p = b["head"], b["project"]
    if ctx["full"]:
        out.append(("ok", "the chain: %d line%s, each line's prev the hash of the one before, to head %s… at seq %d"
                    % (len(ctx["ops"]), "" if len(ctx["ops"]) == 1 else "s", h["sha256"][:12], h["seq"])))
    else:
        out.append(("info", "a selection (scope %s) of %d lines of the chain to head %s… at seq %d: a line is checked against "
                            "the one before only when both are carried; the rest of the chain is not in the bundle"
                    % (b["scope"], len(ctx["ops"]), h["sha256"][:12], h["seq"])))
    if not any(x.startswith("its copy") for x in problems):
        out.append(("ok", "the copies of the items, the queue and the ledger equal the fold of the log"))
    if ctx["carried"]:
        out.append(("warn", "%d line%s carry a placeholder (%s), at seq %s: the chain does not vouch for their content (their "
                            "hash is the source's), so an import lands nothing they wrote"
                    % (len(ctx["carried"]), "" if len(ctx["carried"]) == 1 else "s", " ".join(b["placeholders"]) or "none named",
                       " ".join(str(x) for x in sorted(ctx["carried"])[:10]))))
    try:
        out += [("problem", x) for x in vet_problems(ctx)]
        s.sanitize(filter_dir(None), list(dict.fromkeys(import_texts(dict(ctx, bundle=b)) + texts_of(ctx["ops"]))))
        out.append(("ok", "the sensitive-value filter finds nothing in its texts and keys (the brain's own ids and hashes, "
                          "never text, are not scanned)"))
    except s.Refused as e:
        out.append(("problem", e.msg))
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
        out.append(("problem", "a malformed item or event (%s)" % e.__class__.__name__))
    items, waiting, led = ctx["copies"]                 # the fold's, never the bundle's own copies, which may be anything
    out += [("info", "project %s (key %s), exported %s, scope %s, bundle %s…" % (p["name"], p["key"], b["exported"], b["scope"],
                                                                                sha[:12])),
            ("info", "items: %s" % (section_counts(items) or "none")),
            ("info", "ledger: %d rules and goals, %d held, %d broke, %d progress" % (
                len(led), sum(v["held"] for v in led.values()), sum(v["broke"] for v in led.values()),
                sum(v["progress"] for v in led.values())))]
    if waiting:
        out.append(("info", "overflow queue: %s" % ", ".join("%s %d" % (k, len(v)) for k, v in sorted(waiting.items()))))
    return out


# --- import ---------------------------------------------------------------------------------------------------------------------
# An item or an event lands once, wherever it came from: its origin is the `import.line` it carries from an earlier import, else
# the hash of its own line, and this brain's lines, ops and items are indexed by theirs. Nothing a line carried with a
# placeholder wrote lands: the chain does not vouch for that line's content. Items keep their source times, so their dates and
# dormancy read as at the source; `import.at` says when they were written here.

SOURCE_KEYS = frozenset(("type", "quote", "where"))     # an item's source, as a store writes it
from brain_transfer_parts.domain.sources import SUPERSEDES  # noqa: E402,F401
from brain_transfer_parts.app.vetting import vet_item, vet_words, vet_event  # noqa: E402,F401


def import_context(path):
    """The context of a bundle an import may read: its check's (any problem refuses it whole, rc 1), the bundle, the hash of
    its bytes, its source key, the line that wrote each of its items and each item's origin; then every item, chain's words
    and event an import could write is vetted (one a store would never have written refuses it whole)."""
    b, sha = read_bundle(path)
    name = s.printable(os.path.basename(path))
    try:
        problems, ctx = bundle_check(b)
        if problems:
            raise s.Refused(1, "%s is refused whole: %s%s" % (name, "; ".join(problems[:3]), " (+%d more: brain doctor --bundle)"
                                                             % (len(problems) - 3) if len(problems) > 3 else ""))
        ctx.update(bundle=b, sha=sha, key=b["project"]["key"], wrote=wrote_by(ctx["ops"]))
        how = {iid: (it, source_line(ctx, iid), ctx["by_seq"].get(ctx["wrote"].get(iid), {}), ctx["wrote"].get(iid) in ctx["carried"])
               for iid, it in ctx["st"]["items"].items()}
        ctx["origins"] = {iid: origin(*h) for iid, h in how.items()}
        ctx["continues"] = {iid: continued(*h) for iid, h in how.items()}
        vetted = vet_problems(ctx)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
        raise s.Refused(1, "%s is refused whole: a malformed item or op (%s)" % (name, e.__class__.__name__))
    if vetted:
        raise s.Refused(1, "%s is refused whole: %s" % (name, vetted[0]))
    return ctx


from brain_transfer_parts.domain.sources import (  # noqa: E402,F401
    landing_items, import_texts, source_line, IMPORTING, _hash_of, origin, CONTINUES_MAX, continued)
from brain_transfer_parts.app.vetting import (  # noqa: E402,F401
    vet_problems, here_index, here_of, provenance, source_time, over_caps, blocked)


class Batch:
    """The ops of one import, each folded into a copy of the state as it is planned (so that the next one's id, cap and queue
    see it), appended together under the lock; a claim first when the brain has no writer yet."""

    def __init__(self, raw, st):
        self.st = json.loads(s.dumps(st))
        self.seq = len(raw)
        self.ops = []
        self.top, self.lives = {}, {}               # per letter: the highest id, the live count (kept, not scanned per item)
        for iid, it in self.st["items"].items():
            self.top[iid[0]] = max(self.top.get(iid[0], 0), int(iid[1:]))
            self.lives[iid[0]] = self.lives.get(iid[0], 0) + (it["status"] == "live")
        self.queues = {letter: [it["id"] for it in s.queue(self.st, letter)] for letter in RIGHT_LETTERS}
        if self.st["writer"] is None:
            self.add(s.claim_op(self.st, s.now_iso()))

    def add(self, op):
        self.seq += 1
        s.apply(self.st, dict(op, seq=self.seq))
        self.ops.append(op)
        iid = (op.get("item") or {}).get("id")
        if op["op"] in IMPORTING and iid:
            self.top[iid[0]] = max(self.top.get(iid[0], 0), int(iid[1:]))
            if op["op"] == "overflow-add":
                self.queues[iid[0]].append(iid)
            else:
                self.lives[iid[0]] = self.lives.get(iid[0], 0) + 1
        for pid in op.get("promote") or ():         # the queue's head moved up by this add
            self.queues[pid[0]].remove(pid)
            self.lives[pid[0]] = self.lives.get(pid[0], 0) + 1

    def new_id(self, letter, sid):
        """The source id when it is free here and greater than every id of its letter (an empty brain keeps every id), else
        the next id."""
        return sid if sid not in self.st["items"] and int(sid[1:]) > self.top.get(letter, 0) else "%s%d" % (
            letter, self.top.get(letter, 0) + 1)

    def placement(self, letter):
        """(op name, the ids that move up) of one more item of a right-brain section, as `brain_store.placement` decides it,
        from the batch's own counts: queued while the section is full once the queue's head has moved up, or while items wait."""
        n, q = self.lives.get(letter, 0), self.queues[letter]
        up = q[:max(0, s.cap(letter) - n)]
        return ("overflow-add" if len(q) > len(up) or n + len(up) >= s.cap(letter) else "add"), up

    def news(self):
        return [op for op in self.ops if op["op"] != "claim"]


from brain_transfer_parts.app.importing import (  # noqa: E402,F401
    commit, check_source, shown, import_lines, plan_owner, owner_import_ask, owner_import, only_letters, plan_right)
from brain_transfer_parts.domain.sources import chain_words, import_dialog  # noqa: E402,F401


def replay(ctx, batch, lines_here, now_id, ops, now, stands=lambda sid: None):
    """The ledger of what is here, replayed into the batch: the source's events (held, broke, a hit, progress) of each item
    that landed here (live or queued) and of each rule code (`[S07]`) no `owner-demote` retired, at the source or here (an
    older brain's op: the owner's act, which a replay would undo), a superseded goal's progress onto the goal it continues
    as, and the items' touch and older hit ops, in source order, each with its source time and `import` (its origin and when
    it was written here). An event whose origin is already here, or whose line carries a placeholder, is not written; an
    event goes only to the item that is the same item by origin, never to one that only continues it. Its session reads
    `~imported@<key>:<source session>` (the ledger shows `imported`), never one of this brain."""
    src, key = ctx["st"], ctx["key"]
    events, wait, counts, left = [], {}, {}, 0
    retired = {op.get("soul") for op in list(ctx["ops"]) + list(ops) if op.get("op") == "owner-demote"}
    for k, v in ctx["led"].items():
        if k.startswith("["):
            if k[1:-1] in retired:                  # a code demoted at the source or here: retired, its events stay there
                continue
            target = ("soul", k[1:-1])
        else:
            end = s.last_of(src, k) if k[:1] == "G" else k   # a goal's progress reads across its chain: onto its successor
            nid = now_id(end, ("live", "queued"))
            if nid is None:                         # an item here only through an edit of it: its evidence stays behind
                if (src["items"].get(end) or {}).get("status") in ("live", "queued") and not stands(end):
                    wait[end] = wait.get(end, 0) + len(v["events"])
                continue
            target = ("id", nid)
        events += [(e["seq"], target, e, None) for e in v["events"]]
    for op in ctx["ops"]:
        nid = now_id(op.get("id"), ("live", "queued")) if op.get("op") in ("touch", "hit") else None
        if nid:
            events.append((op["seq"], ("id", nid), None, op))
    for seq, (kind, value), e, old in sorted(events, key=lambda x: x[0]):
        if seq in ctx["carried"]:                   # counted before its origin is read: a carried line names none
            left += 1
            continue
        o = origin(ctx["by_seq"][seq], ctx["hashes"].get(seq))
        if o in lines_here:
            continue
        imp = {"key": key, "seq": seq, "line": o, "at": s.now_iso(now)}
        if old is not None:
            op = {"op": old["op"], "id": value, "t": old["t"]}
        elif e["result"] == "progress":
            op = {"op": "progress", "id": value, "measure": e["measure"], "pointer": e["pointer"], "t": e["t"]}
        else:
            op = {"op": "evidence", "result": e["result"], kind: value, "t": e["t"], "session": imported_label(e["session"], key)}
            op.update({f: e[f] for f in ("pointer", "differed", "via") if e.get(f)})
        batch.add(dict(op, by=s.by(), **{"import": imp}))
        lines_here.add(o)
        label = "[%s]" % value if kind == "soul" else value
        counts[label] = counts.get(label, 0) + 1
    return {"replayed": counts, "events_wait": wait, "events_left": left}


from brain_transfer_parts.domain.sources import IMPORTED_LABEL  # noqa: E402,F401
from brain_transfer_parts.app.importing import imported_label, import_bundle  # noqa: E402,F401


# --- backup ---------------------------------------------------------------------------------------------------------------------
# The owner names a private directory through the dialog (`brain owner backup DIR`); it is kept in the state directory, never in
# the log, so no bundle carries its path. `brain backup` writes a full bundle there. What the hooks read of it (is one due, the
# card and doctor lines) is brain_store's.

from brain_transfer_parts.app.backups import (  # noqa: E402,F401
    BACKUP_LOCK, BACKUP_KEEP, BACKUP_EVERY, BACKUP_NAME, place_problem)


def backup_prune(place, me, keep=BACKUP_KEEP):
    """Delete this project's bundles in `place` past the newest `keep`: only regular files of this account named as a backup
    of this project (`me`: its project id)."""
    mine = []
    for name in os.listdir(place):
        m = BACKUP_NAME.fullmatch(name)
        if not m or (m.group("name"), m.group("key")) != (me["name"], me["key"]):
            continue
        p = os.path.join(place, name)
        with contextlib.suppress(OSError):
            st_ = os.lstat(p)
            if stat.S_ISREG(st_.st_mode) and (s.access_problem(p, owner_only=True) is None if s.WINDOWS
                                              else st_.st_uid == os.getuid()):
                mine.append((m.group("t"), int(m.group("seq")), p))
    for _, _, p in sorted(mine, reverse=True)[keep:]:
        with contextlib.suppress(OSError):
            os.unlink(p)


def backup(if_due=False, now=None):
    """`brain backup [--if-due]`: one full bundle into the place the owner named, the newest BACKUP_KEEP kept; with `--if-due`
    only when one is due, and silent otherwise. A second run while one runs stops at its lock. The result goes into
    backup-last.json and the Episode Log."""
    d = s.state_dir()
    if not os.path.isfile(os.path.join(d, "hot.jsonl")):
        if if_due:
            return None
        raise s.Refused(1, "no brain state for this project yet: nothing to back up")
    conf = s.backup_conf(d)
    if conf is None:
        if if_due:
            return None
        raise s.Refused(1, "no backup place is named: the owner names one through the dialog (`brain owner backup DIR`)")
    fd = os.open(os.path.join(d, BACKUP_LOCK), os.O_RDWR | os.O_CREAT | s.O_BINARY, 0o600)
    try:
        try:
            s.lock_nb(fd)
        except s.HELD:
            if if_due:
                return None
            raise s.Refused(1, "another backup of this brain is running")
        now = time.time() if now is None else now
        last, head = s.backup_last(d), s.read_head(d)
        if if_due and not s.backup_due(conf, last, head, now):
            return None
        try:
            why = place_problem(conf["dir"])
            if why:
                raise s.Refused(1, "the backup place %s is refused: %s" % (conf["dir"], why))
            b, _ = build_bundle(d, "all", now)
            data = (s.dumps(b) + "\n").encode("utf-8")
            if len(data) > BUNDLE_MAX:
                raise s.Refused(1, "the bundle would be %d bytes, past the %d a bundle may hold" % (len(data), BUNDLE_MAX))
            me = b["project"]
            name = "%s-%s-%s-s%d.brain.json" % (me["name"], me["key"], time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now)),
                                                b["head"]["seq"])
            write_new(os.path.join(conf["dir"], name), data)
            backup_prune(conf["dir"], me)
        except (s.Refused, OSError) as e:
            last["failed"] = {"t": now, "error": s.printable(e.msg if isinstance(e, s.Refused) else e.__class__.__name__)[:200]}
            s._write_file(os.path.join(d, s.BACKUP_LAST), s.dumps(last) + "\n")
            s.episode_line(d, s.session_id(), "backup", ok=False, error=last["failed"]["error"])
            if isinstance(e, s.Refused):
                raise
            raise s.Refused(1, "the backup could not be written (%s)" % e.__class__.__name__)
        last = {"ok": {"t": now, "seq": b["head"]["seq"], "sha256": b["head"]["sha256"], "file": name, "dir": conf["dir"]},
                "failed": None}
        s._write_file(os.path.join(d, s.BACKUP_LAST), s.dumps(last) + "\n")
        s.episode_line(d, s.session_id(), "backup", ok=True, seq=b["head"]["seq"], file=name)
        return "backed up seq %d (head %s…) to %s" % (b["head"]["seq"], b["head"]["sha256"][:12], os.path.join(conf["dir"], name))
    finally:
        s.unlock(fd)
        os.close(fd)


from brain_transfer_parts.app.backups import backup_args, owner_backup_line, owner_backup  # noqa: E402,F401


# The definitions that left this file live in brain_transfer_parts/ (domain/: values and decisions, no brain read, no input
# or output; app/: the rest), imported above under the names they had here. The load hands each module the definitions and
# the constants kept here that its definitions read.
from brain_transfer_parts.domain import bundle as _bundle  # noqa: E402
from brain_transfer_parts.app import reading as _reading, vetting as _vetting, importing as _importing  # noqa: E402
_bundle.IMPORT_IDS = IMPORT_IDS
_reading.BUNDLE_KEYS = BUNDLE_KEYS
_vetting.SOURCE_KEYS = SOURCE_KEYS
_importing.Batch = Batch
_importing.RIGHT_LETTERS = RIGHT_LETTERS
_importing.import_context = import_context
_importing.replay = replay
