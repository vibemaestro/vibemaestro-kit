"""The owner's queue."""
import glob
import json
import os
import re
import time

from baton_parts.domain.constants import ENV, LOG_FIELDS, OK, QUEUE_ID, REFUSED, USAGE, WAIT_MAX, WAIT_UNMET
from baton_parts.app.interrupt import Interrupted, RUN
from baton_parts.app.printing import iso_at, now_iso, quoted, say, sha256
from baton_parts.app.script import read_small
from baton_parts.app.phases import binding_of, ensure_state, load_json, owner_merge, plan_sha, seal_of, state_dir, steering
from baton_parts.app.claude import MERGE_DESCRIPTION, REASON_WORD, claude_index, proc_start, session_id

# Set by baton.py when it loads (by the copy loaded last): its handle, the names kept there that this module reads bare and the
# names of modules that load after this one.
B = None
Script = None
entry_command = None
iso_seconds = None

QUEUE_LIFE = 24 * 3600
QUEUE_KEEP = 7 * 24 * 3600                             # an item this long past its expiry is removed, a used one too
QUEUE_WAIT_MAX = 24 * 3600
QUEUE_MAX = 1 << 20


def queue_dir():
    return os.path.join(state_dir(), "queue")


def item_digest(item):
    """sha256 of every field of a queued item but its body_sha256, signature and withdrawn mark."""
    body = {k: v for k, v in item.items() if k not in ("body_sha256", "signature", "withdrawn")}
    return sha256(json.dumps(body, sort_keys=True, separators=(",", ":")))


def load_item(qid, now=None):
    """(path, item, state) of a queued item; state is withdrawn, pending, signed, expired, used, damaged (bytes changed since
    baton wrote them, or not an item: item None, nothing of it is trusted) or absent (path None). queue/withdrawn/ is read first:
    an item there is never signed or run, whatever a copy elsewhere says (a sign that wrote the item back meanwhile)."""
    now = time.time() if now is None else now
    for path, used in ((os.path.join(queue_dir(), "withdrawn", qid + ".json"), "withdrawn"),
                       (os.path.join(queue_dir(), qid + ".json"), False), (os.path.join(queue_dir(), "used", qid + ".json"), "used")):
        if not os.path.lexists(path):
            continue
        try:
            it = json.loads(read_small(path, QUEUE_MAX))
        except (OSError, ValueError):
            return path, None, "damaged"
        sig = it.get("signature") if isinstance(it, dict) else None
        exp = iso_seconds(str(it.get("expires"))) if isinstance(it, dict) else None
        if (not isinstance(it, dict) or it.get("v") != 1 or it.get("id") != qid or exp is None or it.get("body_sha256") != item_digest(it)
                or (sig is not None and not (isinstance(sig, dict) and sig.get("by") == "owner" and sig.get("dialog")
                                             and sig.get("body_sha256") == it["body_sha256"]))):
            return path, None, "damaged"
        if used:
            return path, it, used
        if now > exp:
            return path, it, "expired"
        return path, it, "signed" if sig is not None else "pending"
    return None, None, "absent"


def queue_why(qid, state, it):
    """Why item `qid` in `state` cannot be signed (pending excepted) or run (signed excepted)."""
    w = (it or {}).get("withdrawn") or {}
    return {"absent": "no queued item %s" % qid,
            "withdrawn": "item %s was withdrawn by %s at %s (%s): it is never signed or run" % (qid, w.get("by", "?"), w.get("time", "?"),
                                                                                              w.get("reason", "?")),
            "damaged": "item %s is damaged: its bytes changed since baton wrote them, so it is never signed or run" % qid,
            "used": "item %s was used already: one run per signature" % qid,
            "expired": "item %s expired at %s: the session queues it again" % (qid, (it or {}).get("expires")),
            "pending": ("item %s is not signed yet: the owner signs it through the owner's dialog "
                        "(/vibemaestro-sdlc:owner-sign)" % qid),
            "signed": "item %s is signed already" % qid}[state]


def item_lines(it):
    """What the owner signs, from the item's own fields: the script, the directory and the words as given, then the card
    without its heading and its mode question (the dialog and `log --queue` show these)."""
    card = [ln for ln in it.get("card") or [] if not str(ln).startswith(("==", "  Mode:"))]
    return ["  Script:   %s (%s, sha256 %s)" % (it.get("word"), it.get("script_path"), it.get("script_sha256")),
            "  Dir:      %s" % it.get("cwd"),
            "  Args:     %s" % (" ".join(quoted(str(a)) for a in it.get("call") or []) or "(none)")] + card


def this_claude(lin=None):
    """[pid, start] of the Claude Code process above this one (claude_index), else of the CLAUDE_PID that Claude Code set when
    that process is not an ancestor (a call under setsid); None when neither is known."""
    lin = B.lineage() if lin is None else lin
    hint = os.environ.get("CLAUDE_PID", "")
    ci = claude_index(lin, hint)
    if ci is not None and lin[ci][2] is not None:
        return [lin[ci][0], lin[ci][2]]
    start = proc_start(int(hint)) if re.fullmatch(r"[1-9][0-9]{0,9}", hint) else None
    return [int(hint), start] if start is not None else None


def same_claude(a, b):
    """The same Claude Code process: its pid, and a start time within a minute (a start derived from the clock moves with it; a
    false match only refuses a sign)."""
    return (isinstance(a, list) and isinstance(b, list) and len(a) == len(b) == 2 and None not in a and None not in b
            and a[0] == b[0] and abs(a[1] - b[1]) < 60)


def queuer(it, session, claudes):
    """True when the caller is the one that queued `it`: its session id, or its Claude Code process (a /clear gives a new id)."""
    return bool(it.get("session") and session == it["session"]) or any(same_claude(it.get("claude"), c) for c in claudes)


def prune_queue(q, now):
    for sub in (q, os.path.join(q, "used")):
        try:
            names = os.listdir(sub)
        except OSError:
            continue
        for n in names:
            p = os.path.join(sub, n)
            r = load_json(p) if n.endswith(".json") else None
            exp = iso_seconds(str(r.get("expires"))) if isinstance(r, dict) else None
            try:
                if os.path.isfile(p) and now - (exp if exp is not None else os.lstat(p).st_mtime) > QUEUE_KEEP:
                    os.unlink(p)
            except OSError:
                pass


def queue_item(s, word, call, args, plan, stops, mode, card, detail):
    """Write the item of a sealed run that needs the owner; returns it."""
    d = ensure_state()
    q = os.path.join(d, "queue")
    try:
        os.makedirs(os.path.join(q, "used"), mode=0o700, exist_ok=True)
        os.chmod(q, 0o700)
    except OSError as e:
        raise B.Stop(ENV, "the queue directory %s cannot be written: %s", q, e.strerror or e)
    now = int(time.time())
    prune_queue(q, now)
    cwd, env = os.path.realpath(os.getcwd()), steering()
    binding = binding_of(s.bind_sha, args, cwd, env, s.inputs)
    it = {"v": 1, "id": os.urandom(8).hex(), "created": iso_at(now), "expires": iso_at(now + QUEUE_LIFE), "session": session_id(),
          "claude": this_claude(), "name": s.name, "word": word, "call": list(call), "script_path": s.real, "script_sha256": s.sha,
          "baton": s.baton_id(), "args": args, "cwd": cwd, "env": env, "binding": binding, "seal": seal_of(binding, plan),
          "plan": plan, "plan_sha256": plan_sha(plan), "stops": stops, "mode": mode, "card": card, "detail": detail}
    if s.inputs is not None:
        it["inputs"] = s.inputs
    it["body_sha256"] = item_digest(it)
    B.write_private(os.path.join(q, it["id"] + ".json"), json.dumps(it, indent=1, sort_keys=True) + "\n")
    B.log_event(d, event="queue", result="queued", name=s.name, script=s.sha[:12], binding=binding[:12], args=args, dir=cwd, mode=mode,
              output=it["id"], baton=s.baton_id())
    return it


def signed_queued(qid, dialog):
    """The owner's signature of a queued item, once cmd_sign used up the dialog's record: written into the item, naming its body."""
    d = ensure_state()
    path, it, state = load_item(qid)

    def refuse(why):
        B.log_event(d, event="queue", result="refused", name=(it or {}).get("name"), args=(it or {}).get("args"),
                  dir=(it or {}).get("cwd"), signed_by="owner", output=qid)
        raise B.Stop(REFUSED, "sign refused: %s", why)

    if state != "pending":
        refuse(queue_why(qid, state, it))
    if RUN.get("asked_queued") != [qid, it["body_sha256"]]:
        refuse("item %s changed since the dialog opened (or the dialog showed another one): show it and ask again" % qid)
    here = os.getcwd()
    try:
        os.chdir(it["cwd"])
        s = Script(it["word"])
    except (B.Stop, OSError) as e:
        refuse("its script cannot be read from %s: %s" % (it["cwd"], e))
    finally:
        os.chdir(here)
    if (s.real, s.sha) != (it["script_path"], it["script_sha256"]):
        refuse("its script changed since it was queued (now %s at sha256 %s): the session queues it again" % (s.real, s.sha))
    it["signature"] = {"by": "owner", "dialog": dialog, "session": session_id(), "time": now_iso(), "body_sha256": it["body_sha256"]}
    B.write_private(path, json.dumps(it, indent=1, sort_keys=True) + "\n")
    if load_item(qid)[2] == "withdrawn":                 # withdrawn between the read and the write: the signature never counts
        refuse("item %s was withdrawn meanwhile: the signature does not count" % qid)
    B.log_event(d, event="queue", result="signed", name=it["name"], script=it["script_sha256"][:12], binding=it["binding"][:12],
              args=it["args"], dir=it["cwd"], signed_by="owner", mode=it["mode"], output=qid, baton=it["baton"])
    say("signed queued %s by owner: %s, %d planned write%s, from %s; the session runs it before %s", qid, it["name"], len(it["plan"]),
        "" if len(it["plan"]) == 1 else "s", it["cwd"], it["expires"])
    return OK


def queued_call(qid):
    """(word, call, (path, item)) of a signed item this directory may run, else Stop(REFUSED)."""
    path, it, state = load_item(qid)
    cwd = os.path.realpath(os.getcwd())
    if state != "signed":
        why = queue_why(qid, state, it)
    elif cwd != it["cwd"]:
        why = "item %s was queued in %s: run it from there" % (qid, it["cwd"])
    else:
        return it["word"], list(it["call"]), (path, it)
    B.log_event(ensure_state(), event="run", result="refused", name=(it or {}).get("name"), dir=cwd, output=qid)
    raise B.Stop(REFUSED, "run refused, nothing ran: %s", why)


def queue_list(rest):
    if rest:
        raise B.Stop(USAGE, "usage: baton.py log --queue")
    ids = set()
    for sub in ("", "used", "withdrawn"):
        try:
            ids.update(n[:-5] for n in os.listdir(os.path.join(queue_dir(), sub)) if n.endswith(".json") and QUEUE_ID.match(n[:-5]))
        except OSError:
            pass
    rows = [(qid,) + load_item(qid)[1:] for qid in ids]
    if not rows:
        say("queue: no item")
        return OK
    for qid, it, state in sorted(rows, key=lambda r: ((r[1] or {}).get("created", ""), r[0])):
        if it is None:
            say("%s  %s  (its bytes changed since baton wrote them: never signed, never run)", qid, state)
            continue
        say("%s  %s  %s  created %s  expires %s", qid, state, it.get("name"), it.get("created"), it.get("expires"))
        if state == "withdrawn":
            say("  %s", queue_why(qid, state, it))
        if state in ("used", "withdrawn"):
            continue
        for ln in item_lines(it):
            say("  %s", ln)
        if it.get("detail"):
            say("  detail: %s (check and rehearse output)", it["detail"])
        if state == "pending":
            say("  the owner signs, through the owner's dialog: %s sign --by owner --queued %s", entry_command(), qid)
            if owner_merge(str(it.get("script_path"))):
                say("  with the description: %s", MERGE_DESCRIPTION)
            say("  the session that queued it withdraws it: %s queue withdraw %s --reason <word>", entry_command(), qid)
        elif state == "signed":
            sig = it["signature"]
            say("  signed by owner at %s; the session runs it: %s run --queued %s", sig.get("time"), entry_command(), qid)
    return OK


def queue_wait(rest):
    """log --wait-queued: wait until the item is signed (0), can no longer be (3), or the deadline (9)."""
    usage = "usage: baton.py log --wait-queued <id> [--timeout S]  (S 1-%d, default %d)" % (QUEUE_WAIT_MAX, WAIT_MAX)
    timeout = WAIT_MAX
    if len(rest) == 3 and rest[1] == "--timeout" and re.match(r"^[1-9]\d{0,5}$", rest[2]) and int(rest[2]) <= QUEUE_WAIT_MAX:
        timeout = int(rest[2])
    elif len(rest) != 1:
        raise B.Stop(USAGE, "%s", usage)
    if not QUEUE_ID.match(rest[0]):
        raise B.Stop(USAGE, "%s", usage)
    qid, deadline, state, it = rest[0], time.time() + timeout, "pending", None
    try:
        while True:
            _p, it, state = load_item(qid)
            if state != "pending" or time.time() >= deadline:
                break
            time.sleep(min(1.0, max(0.0, deadline - time.time())))
    except (KeyboardInterrupt, Interrupted):
        say("wait: interrupted")
        return WAIT_UNMET
    if state == "signed":
        say("wait: ok — item %s (%s) signed by owner at %s; run it: %s run --queued %s", qid, it["name"], it["signature"].get("time"),
            entry_command(), qid)
        return OK
    if state == "pending":
        say("wait: not met after %d s — item %s is not signed yet", timeout, qid)
        return WAIT_UNMET
    say("wait: %s", queue_why(qid, state, it))
    return REFUSED


def run_marks(d):
    """({binding[:12]: latest run-start}, {binding[:12]: latest run}) from log.tsv, in epoch seconds: a binding whose run-start is at
    or after its signature and has no later `run` line is being spent (in_run)."""
    started, ended = {}, {}
    try:
        with open(os.path.join(d, "log.tsv"), encoding="utf-8", errors="backslashreplace", newline="") as f:
            lines = f.read().split("\n")
    except OSError:
        lines = []
    for f in (ln.split("\t")[-len(LOG_FIELDS):] for ln in lines):
        t = iso_seconds(f[0]) if len(f) >= 12 and f[1] in ("run-start", "run") else None
        if t is not None:
            got = started if f[1] == "run-start" else ended
            got[f[4]] = max(got.get(f[4], t), t)
    return started, ended


def in_run(marks, binding, signed_at):
    when, b = iso_seconds(str(signed_at)), str(binding)[:12]
    started, ended = marks
    return when is not None and started.get(b, -1) >= when and ended.get(b, -1) < started[b]


def item_in_run(d, it):
    """A signed queued item whose run has started and not ended (in_run)."""
    return isinstance(it.get("signature"), dict) and in_run(run_marks(d), it.get("binding"), it["signature"].get("time"))


def unused_signature(d, binding):
    """(path, bytes, record) of the signature signatures/<binding>.json that no run used and none is spending, else Stop(REFUSED)."""
    path = os.path.join(d, "signatures", binding + ".json")
    try:
        data = B.read_capped(path, QUEUE_MAX)[0]
        rec = json.loads(data.decode("utf-8"))
    except OSError:
        if glob.glob(os.path.join(glob.escape(d), "used", "*-%s.json" % binding)):
            raise B.Stop(REFUSED, "signature %s was used already: one run per signature", binding)
        raise B.Stop(REFUSED, "no signature %s", binding)
    except (ValueError, RecursionError):
        raise B.Stop(REFUSED, "signature %s cannot be read", binding)
    if not isinstance(rec, dict) or rec.get("binding") != binding:
        raise B.Stop(REFUSED, "signature %s is not a signature record for that binding", binding)
    if in_run(run_marks(d), binding, rec.get("time")):
        raise B.Stop(REFUSED, "a run of signature %s has started and not ended: it is in use", binding)
    return path, data, rec


def signature_lines(rec):
    """What the owner voids, from the record's own fields."""
    return ["  Script:   %s (%s, sha256 %s)" % (os.path.basename(str(rec.get("script_path"))), rec.get("script_path"),
                                              rec.get("script_sha256")),
            "  Dir:      %s" % rec.get("cwd"),
            "  Args:     %s" % (" ".join(quoted(str(a)) for a in rec.get("args") or []) or "(none)"),
            "  Plan:     %d write%s" % (len(rec.get("plan") or []), "" if len(rec.get("plan") or []) == 1 else "s"),
            "  Binding:  %s" % rec.get("binding")]


def withdraw_item(qid, by, reason):
    """Move queued item `qid` that has not run to queue/withdrawn/, marked (by, session, time, reason): load_item reads it there
    first, so it is never signed or run after. by "session": the session or Claude Code process that queued it (queuer), an
    unsigned item only; by "owner" (sign --by owner --void): unsigned or signed, the item the dialog showed."""
    d = ensure_state()
    path, it, state = load_item(qid)

    def refuse(why):
        B.log_event(d, event="queue", result="withdraw-refused", name=(it or {}).get("name"), args=(it or {}).get("args"),
                  dir=(it or {}).get("cwd"), signed_by=by if by == "owner" else None, output=qid)
        raise B.Stop(REFUSED, "withdraw refused: %s", why)

    if state == "signed" and by != "owner":
        refuse("item %s is signed: only the owner withdraws it now (%s sign --by owner --void %s)" % (qid, entry_command(), qid))
    if state not in ("pending", "signed"):
        refuse(queue_why(qid, state, it))
    if by == "owner" and RUN.get("asked_queued") != [qid, it["body_sha256"]]:
        refuse("item %s changed since the dialog opened (or the dialog showed another one): show it and ask again" % qid)
    if by != "owner" and not queuer(it, session_id(), [this_claude()]):
        refuse("item %s was queued by another session: only that session (same session id or Claude Code process), or the owner "
               "(%s sign --by owner --void %s), withdraws it" % (qid, entry_command(), qid))
    if item_in_run(d, it):
        refuse("a run of item %s has started and not ended: it is in use" % qid)
    dest = os.path.join(queue_dir(), "withdrawn", qid + ".json")
    try:
        os.makedirs(os.path.dirname(dest), mode=0o700, exist_ok=True)
        os.rename(path, dest)                           # atomic: a run --queued that renames it to used/ first wins, and this fails
    except OSError as e:
        refuse("item %s cannot be moved (%s): it was used or withdrawn meanwhile" % (qid, e.strerror or e))
    try:
        moved = json.loads(read_small(dest, QUEUE_MAX))
    except (OSError, ValueError, RecursionError):
        moved = None
    if (not isinstance(moved, dict) or moved.get("body_sha256") != it["body_sha256"]
            or (by != "owner" and moved.get("signature") is not None)):
        os.rename(dest, path)                           # signed or changed between the read and the move: put back as it is
        refuse("item %s changed meanwhile (signed by the owner, or its bytes): read it again" % qid)
    moved["withdrawn"] = {"by": by, "session": session_id(), "time": now_iso(), "reason": reason}
    B.write_private(dest, json.dumps(moved, indent=1, sort_keys=True) + "\n")
    B.log_event(d, event="queue", result="withdrawn", name=it.get("name"), script=str(it.get("script_sha256"))[:12],
              binding=str(it.get("binding"))[:12], args=it.get("args"), dir=it.get("cwd"), signed_by=by if by == "owner" else None,
              output="%s %s" % (qid, reason), baton=it.get("baton"))
    say("withdrew queued %s (%s) by %s: %s; it is never signed or run, and stays in %s", qid, it.get("name"), by, reason, dest)
    return OK


def cmd_queue(rest):
    """queue withdraw <id> --reason <word>: the session that queued an unsigned item withdraws it (withdraw_item)."""
    if len(rest) != 4 or rest[0] != "withdraw" or not QUEUE_ID.match(rest[1]) or rest[2] != "--reason" or not REASON_WORD.match(rest[3]):
        raise B.Stop(USAGE, "usage: baton.py queue withdraw <id> --reason <word>  (the 16-hex id log --queue shows; one word of "
                          "a-z, 0-9 and -, at most 32)")
    return withdraw_item(rest[1], "session", rest[3])


def voided(word, dialog):
    """sign --by owner --void: a queued item withdrawn by the owner, or the signature signatures/<binding>.json moved to voided/
    with its bytes, so no run matches it; dialog: the id of the owner's dialog record cmd_sign used up."""
    if QUEUE_ID.match(word):
        return withdraw_item(word, "owner", "owner-void")
    d = ensure_state()
    try:
        path, data, rec = unused_signature(d, word)
        if sha256(data) != RUN.get("asked_void"):
            raise B.Stop(REFUSED, "signature %s changed since the dialog opened (or the dialog showed another one): show it and ask "
                                "again", word)
        dest = os.path.join(d, "voided", "%s-%d-%s.json" % (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), os.getpid(), word))
        os.makedirs(os.path.dirname(dest), mode=0o700, exist_ok=True)
        try:
            os.rename(path, dest)                       # atomic: a run that renames it to used/ first wins, and this fails
        except OSError as e:
            raise B.Stop(REFUSED, "signature %s cannot be moved (%s): it was used or voided meanwhile", word, e.strerror or e)
    except B.Stop as e:
        B.log_event(d, event="signature", result="void-refused", binding=word[:12], signed_by="owner", output=e.text)
        raise B.Stop(REFUSED, "void refused: %s", e.text)
    B.log_event(d, event="signature", result="voided", name=os.path.basename(str(rec.get("script_path"))),
              script=str(rec.get("script_sha256"))[:12], binding=word[:12], args=rec.get("args"), dir=rec.get("cwd"),
              signed_by="owner", output=dest)
    say("voided signature %s (%s, signed %s): no run matches it; its bytes are kept in %s", word[:12],
        os.path.basename(str(rec.get("script_path"))), rec.get("time"), dest)
    return OK
