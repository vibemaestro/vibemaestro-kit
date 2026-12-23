"""The commands log and list."""
import calendar
import glob
import json
import os
import re
import time

from baton_parts.domain.constants import (
    ENTRY_MAX, LIST_LINES, LIST_WIDTH, LOG_FIELDS, NOINPUT, OK, SDLC, USAGE, WAIT_LOOKBACK, WAIT_MAX, WAIT_POLL, WAIT_UNMET)
from baton_parts.app.interrupt import Interrupted
from baton_parts.app.printing import esc, iso_at, say, shown, shown_join
from baton_parts.app.script import installed_sdlc, latest_entry, usable_path
from baton_parts.app.phases import state_dir
from baton_parts.app.queue import queue_list, queue_wait
from baton_parts.app.grants import GRANT_ID, grant_ids, grant_list, grant_log, plan_text, touch_key, touch_uses
from baton_parts.app.window import boundary_key, run_key

# Set by baton.py when it loads (by the copy loaded last): its handle and the names kept there that this module reads bare.
B = None
load_grant = None


def cmd_log(rest):
    if rest[:1] == ["--wait-names"]:
        return log_wait(rest[1:])
    if rest[:1] == ["--queue"]:
        return queue_list(rest[1:])
    if rest[:1] == ["--wait-queued"]:
        return queue_wait(rest[1:])
    if rest[:1] == ["--grants"]:
        return grant_list(rest[1:])
    if rest[:1] == ["--digest"]:
        return digest_list(rest[1:])
    if rest == ["--stats"]:
        return log_stats()
    n = 20
    if rest == ["--last"]:
        try:
            with open(os.path.join(state_dir(), "runs", "LAST"), encoding="utf-8", errors="backslashreplace") as f:
                last = f.read().strip()
        except OSError:
            last = ""
        if not last:
            raise B.Stop(NOINPUT, "no run has started yet: runs/LAST does not exist")
        say("%s", last)
        return OK
    if rest:
        if len(rest) == 2 and rest[0] == "--tail" and re.match(r"^[1-9]\d*$", rest[1]):
            n = int(rest[1])
        else:
            raise B.Stop(USAGE, "usage: baton.py log [--tail N]  (N >= 1), or log --last, or log --wait-names N1,N2,... [--timeout S] "
                              "[--since T], or log --queue, or log --wait-queued <id> [--timeout S], or log --digest [--since T] [--plan <id>] [--full], "
                              "or log --stats")
    try:
        with open(os.path.join(state_dir(), "log.tsv"), encoding="utf-8", errors="backslashreplace", newline="") as f:
            lines = f.read().split("\n")[:-1]
    except OSError:
        lines = []
    for ln in lines[-n:]:
        say("%s", shown_join("\t", ln.split("\t")))     # the columns of log.tsv: each value escaped there already
    return OK


def log_stats():
    """log --stats: over this machine's log.tsv, the runs (a `run` line neither refused nor stopped before its run) by class, the
    runs of written bytes (kept or session) whose sha256 no earlier run had against those that ran before, and each sha256 that
    ran under two or more kept names (a name without its place: a move is no copy; a session file's name is not one, a fresh path
    is the rule there and keeping its bytes is how a baton is kept). A run with no baton field is counted apart. Reads only."""
    try:
        with open(os.path.join(state_dir(), "log.tsv"), encoding="utf-8", errors="backslashreplace", newline="") as f:
            lines = f.read().split("\n")
    except OSError:
        lines = []
    runs = [f for f in (ln.split("\t")[-len(LOG_FIELDS):] for ln in lines)
            if len(f) >= 12 and f[1] == "run" and f[9] != "refused" and not f[9].endswith("-before-run")]
    classes, seen, new, again, names = dict.fromkeys(("kit", "kind", "kept", "session", "none"), 0), set(), 0, 0, {}
    for f in runs:
        word, _at, sha = f[12].rpartition("@") if len(f) == len(LOG_FIELDS) else ("", "", "")
        place = word.split(":", 1)[0]
        cls = "session" if word == "scratch" else "kept" if place in ("project", "user") else place if place in classes else "none"
        classes[cls] += 1
        if cls in ("kept", "session"):
            new, again = (new, again + 1) if sha in seen else (new + 1, again)
            seen.add(sha)
        if cls == "kept":
            names.setdefault(sha, set()).add(word.split(":", 1)[1])
    groups = sorted((sorted(n), sha) for sha, n in names.items() if len(n) > 1)
    say("runs %d: kit %d, kind %d, kept %d, session %d; and %d runs with no baton field, not counted",
        sum(classes.values()) - classes["none"], classes["kit"], classes["kind"], classes["kept"], classes["session"], classes["none"])
    say("written bytes (kept and session) %d: new %d, seen before %d", new + again, new, again)
    say("same bytes under other kept names: %d groups, %d extra names", len(groups), sum(len(n) - 1 for n, _s in groups))
    for n, sha in groups:
        say("  %s: %s", sha[:12], ", ".join(n))
    return OK


DIGEST_BACK = re.compile(r"([1-9][0-9]{0,3})([hd])")
DIGEST_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")   # strptime alone takes t, z, one digit, wide digits


def digest_list(rest):
    """log --digest: what was done since a time that the owner did not sign, grouped by plan signature. First the runs and merges
    under no approval, a count per signer and the approvals in force; then each approval in force or with an act in the window:
    its state, each row's PRs merged and each run touch's runs used, its merges and its runs (plan:<id>/<row>/<n>); last the
    owner's own signatures in the window, by kind. --plan <id>: that approval alone, since it was signed unless --since says
    otherwise. Without --full an act that ended ok (a run `ok`, a touch used) is not listed: one line counts them, so what needs
    the owner (a failure, an undo, an unfinished run) reads first; --full lists every act. Reads only."""
    usage = ("usage: baton.py log --digest [--since <N>h|<N>d|YYYY-MM-DDTHH:MM:SSZ] [--plan <id>] [--full]  (N 1-9999; default "
             "24h, or with --plan since the approval was signed; --full lists the acts that ended ok too)")
    full = "--full" in rest
    now, since, only, opts = time.time(), None, None, [x for x in rest if x != "--full"]
    while opts:
        if len(opts) < 2 or opts[0] not in ("--since", "--plan") or (since if opts[0] == "--since" else only) is not None:
            raise B.Stop(USAGE, "%s", usage)
        if opts[0] == "--plan":
            if not GRANT_ID.match(opts[1]):
                raise B.Stop(USAGE, "%s (--plan %s)", usage, opts[1])
            only = opts[1]
        else:
            m = DIGEST_BACK.fullmatch(opts[1])
            since = (now - int(m.group(1)) * (3600 if m.group(2) == "h" else 86400) if m
                     else iso_seconds(opts[1]) if DIGEST_TIME.fullmatch(opts[1]) else None)
            if since is None:
                raise B.Stop(USAGE, "%s (--since %s)", usage, opts[1])
        opts = opts[2:]
    seen = grant_log()
    if only is not None:
        g, state, _why = load_grant(only, seen, now)
        if state == "absent" and only not in [i for i, _b in seen["signed"]]:
            raise B.Stop(NOINPUT, "no approval %s", only)
        since = since if since is not None else iso_seconds(str((g or {}).get("created"))) or 0
    since = now - 86400 if since is None else since
    try:
        with open(os.path.join(state_dir(), "log.tsv"), encoding="utf-8", errors="backslashreplace", newline="") as f:
            lines = f.read().split("\n")
    except OSError:
        lines = []
    recs = [f for f in (ln.split("\t")[-len(LOG_FIELDS):] for ln in lines) if len(f) >= 12]   # a glued fragment does not shift its fields
    ended = {f[11] for f in recs if f[1] == "run"}      # the run logs that have a `run` line: a start with none was killed or is still going
    top, counts, acts, owner, wins = [], {}, {}, dict.fromkeys(("grant", "sign", "merge", "queue"), 0), {}
    for f in recs:
        t = iso_seconds(f[0])
        if t is not None and t < since:                 # a time that cannot be read is listed: the window never hides a line
            continue
        if f[7] == "owner":                             # the owner's own signatures: counted by kind, never listed
            if f[9] == "signed" and f[1] in ("grant", "sign", "queue"):
                owner[f[1]] += 1
                owner["merge"] += int(f[1] == "sign" and len(f) > 12 and f[12].startswith("kit:merge-pr@"))
            continue
        under = (f[7].split(":", 1)[1] if f[7].startswith("approval:") else
                 f[7][len("plan:"):].split("/")[0] if f[7].startswith("plan:") else None)
        if f[1] == "run" and f[9] != "refused" and not f[9].endswith("-before-run"):
            line = [f[0], f[2], f[7], f[9], f[10]]
        elif f[1] == "run-start" and f[11] not in ended:
            line = [f[0], f[2], f[7], "unfinished", "-"]
        elif f[1] == "touches" and f[9] == "used" and not f[7].startswith("plan:"):   # a run's use: its run line lists it
            line = [f[0], f[2], f[7], "touches " + f[11], "-"] + ([first_arg(f[5])] if under else [])   # under it: the PR too
        else:
            continue                                    # a refused attempt, a marker, or a start that has its end line
        win = f[7].split("@", 1)[1] if f[7].startswith("coordinator-auto@") else None     # signed under the owner's window
        who = (f[7].split(":", 1)[0] if f[7].startswith(("approval:", "plan:")) else
               "coordinator-auto" if win else f[7])
        counts[who] = counts.get(who, 0) + 1
        ok_act = line[3] == "ok" or line[3].startswith("touches ")
        (wins.setdefault(win, []) if win else acts.setdefault(under, []) if under else top).append((ok_act, shown_join("\t", line)))
    hidden = [0]                                        # the acts that ended ok among those printed, not listed without --full

    def listed(xs):
        hidden[0] += 0 if full else sum(1 for ok_act, _t in xs if ok_act)
        return [t for ok_act, t in xs if full or not ok_act]
    holds, note = hold_events(since)
    if only is None:
        say("digest since %s", iso_at(since))
        for r in listed(top):
            say("%s", r)
        say("signers: %s", ", ".join("%s %d" % (k, n) for k, n in sorted(counts.items())) or "none")
        live = [(gid,) + load_grant(gid, seen, now)[:2] for gid in grant_ids(seen)]
        live = [(gid, g) for gid, g, state in live if state == "in force"]
        say("approvals in force: %s", ", ".join("%s until %s" % (gid, g["expires"]) for gid, g in live) or "none")
        held = {k.split("-", 1)[1] for k in holds if k.startswith("approval-") and GRANT_ID.fullmatch(k.split("-", 1)[1])}
        ids = sorted(set(acts) | set(gid for gid, _g in live) | held)     # an ended approval's hold lines are listed too
    else:
        say("digest since %s, approval %s", iso_at(since), only)
        ids = [only]
    if note:
        say("%s", note)
    for gid in ids:
        approval_digest(gid, seen, now, listed(acts.get(gid, [])), holds.get("approval-" + gid, []))
    for wid in sorted(wins) if only is None else []:
        say("%s", shown("window %s of the brain: %d act(s) signed coordinator-auto under it", wid, len(wins[wid])))
        for a in listed(wins[wid]):
            say("%s", a)
    if hidden[0]:
        say("%d act(s) that ended ok not listed (all: log --digest --full)", hidden[0])
    say("owner signatures in the window, any act: plan dialogs %d, per-run %d (merges through kit:merge-pr %d), queued %d",
        owner["grant"], owner["sign"],
        owner["merge"], owner["queue"])
    return OK


def first_arg(text):
    """The first argument of a log line's args field (a JSON list), else the field as written."""
    try:
        v = json.loads(text)
    except ValueError:
        return text
    return v[0] if isinstance(v, list) and v and isinstance(v[0], str) else text


HOLD_EVENTS = ("open", "serve", "refuse", "close", "end", "unclosed")


def hold_events(since):
    """The passphrase holder's hold log, read as a file (nothing imported): the one `holds.tsv` in a directory beside the baton state
    directory (two or more such directories: none is read, one line says so). ({hold key: [(time, event, detail)]} since `since`, one line to say
    when the file is absent or has lines that are not its five columns with a known event, else None). A line is listed under the
    key it names, `approval-<id>`; the
    fingerprint column and an event outside HOLD_EVENTS are never printed, a time that cannot be read is shown as `-`, a detail is cut. Never fails: the digest reads, it does not judge."""
    sd, seen, files = os.path.realpath(state_dir()), set(), []
    for p in sorted(glob.glob(os.path.join(glob.escape(os.path.dirname(state_dir())), "*", "holds.tsv"))):
        try:                                            # beside the state by its directory's real path; one file by its identity
            st = os.stat(p) if os.path.isfile(p) and os.path.realpath(os.path.dirname(p)) != sd else None
        except OSError:
            st = None
        if st and (st.st_dev, st.st_ino) not in seen:
            seen.add((st.st_dev, st.st_ino))
            files.append(p)
    if len(files) > 1:
        return {}, "passphrase holds: %d holds.tsv files beside the baton state, none read" % len(files)
    try:
        with open(files[0], encoding="utf-8", errors="backslashreplace", newline="") as f:
            lines = f.read().split("\n")
    except (IndexError, OSError):                       # no such file (IndexError), or not readable
        return {}, "passphrase holds: no holds.tsv to read (absent or unreadable)"
    by, broken = {}, 0
    for ln in lines:
        v = ln.rstrip("\r").split("\t")
        if len(v) == 1 and not v[0]:
            continue
        if len(v) != 5 or v[3] not in HOLD_EVENTS:
            broken += 1
            continue
        t = iso_seconds(v[0])
        if t is None or t >= since:                     # a time that cannot be read is listed, as in the log
            by.setdefault(v[1], []).append((v[0] if t is not None else "-", v[3], v[4][:200]))   # no raw text in the time column
    return by, "passphrase holds: %d line(s) of holds.tsv unreadable, not listed" % broken if broken else None


def approval_digest(gid, seen, now, acts, holds=()):
    """The digest's lines of one approval: its state, each row's PRs merged and each run touch's runs used, then its acts, then
    its passphrase hold's lines (open, each serve with the run, refuse, close, end)."""
    g, state, why = load_grant(gid, seen, now) if GRANT_ID.match(gid) else (None, "absent", "%s is not an approval id" % gid)
    if g is None:
        say("approval %s: %s (%s)", gid, state, why)
    else:
        say("approval %s: %s until %s, signed %s from %s", gid, state, g.get("expires"), g.get("created"), g.get("dir"))
        try:                                            # a file rewritten with its digest is never in force; still listed
            # shortcut: touch_uses reads log.tsv once per row and run touch; count from the lines digest_list read when it is slow
            for r in g["rows"]:
                parts = ["%d of %d PR(s) merged" % (len(touch_uses(touch_key(r["plan"], r["row"]))), r.get("prs") or 1)]
                for t in [t for t in r.get("touches") or [] if t.get("kind") == "run"]:
                    key = boundary_key(r["plan"], r["row"], t) if t.get("boundary") else run_key(r["plan"], r["row"], t["path"])
                    parts.append("run %s (signs again)" % t["path"] if t.get("again") or t.get("floor") else "run %s %d of %d used" % (
                        t["path"], len(touch_uses(key)), 1 if t.get("boundary") else t.get("runs") or 1))
                say("%s", shown("  row %s of %s: %s", r["row"], plan_text(r["plan"]), "; ".join(parts)))
        except (AttributeError, TypeError, ValueError, KeyError):
            say("  (its rows cannot be read)")
    for a in acts:
        say("%s", a)
    for t, event, detail in holds:
        say("%s", shown_join("\t", ["  hold", t, event, detail or "-"]))


def iso_seconds(v):
    """Seconds since the epoch of a log time (YYYY-MM-DDTHH:MM:SSZ, UTC), or None."""
    try:
        return calendar.timegm(time.strptime(v, "%Y-%m-%dT%H:%M:%SZ"))
    except (ValueError, OverflowError):
        return None


def log_wait(rest):
    """log --wait-names: wait until the latest `run` line of each named script, among those written at or after --since, is ok."""
    usage = ("usage: baton.py log --wait-names N1,N2,... [--timeout S] [--since YYYY-MM-DDTHH:MM:SSZ]  (S 1-%d, default %d; "
             "--since defaults to the wait's start minus %d s)" % (WAIT_MAX, WAIT_MAX, WAIT_LOOKBACK))
    if not rest or rest[0].startswith("-"):
        raise B.Stop(USAGE, "%s", usage)
    names = [x for x in rest[0].split(",") if x]
    if not names or len(names) != len(rest[0].split(",")):
        raise B.Stop(USAGE, "%s (names are comma-separated, none empty)", usage)
    timeout, since, opts = WAIT_MAX, None, rest[1:]
    seen = set()
    while opts:
        if len(opts) < 2 or opts[0] not in ("--timeout", "--since") or opts[0] in seen:
            raise B.Stop(USAGE, "%s", usage)
        seen.add(opts[0])
        if opts[0] == "--timeout":
            if not re.match(r"^[1-9]\d{0,2}$", opts[1]) or int(opts[1]) > WAIT_MAX:
                raise B.Stop(USAGE, "%s (--timeout %s)", usage, opts[1])
            timeout = int(opts[1])
        else:
            since = iso_seconds(opts[1])
            if since is None:
                raise B.Stop(USAGE, "%s (--since %s)", usage, opts[1])
        opts = opts[2:]
    start = time.time()
    since = start - WAIT_LOOKBACK if since is None else since
    since_txt = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(since))
    deadline, path = start + timeout, os.path.join(state_dir(), "log.tsv")
    try:
        while True:
            oks, last, older = {}, {}, 0
            try:
                with open(path, encoding="utf-8", errors="backslashreplace", newline="") as f:
                    lines = f.read().split("\n")[:-1]
            except OSError:
                lines = []
            for ln in lines:
                v = ln.split("\t")
                if len(v) not in (len(LOG_FIELDS) - 1, len(LOG_FIELDS)) or v[1] != "run" or v[2] not in names:
                    continue
                t = iso_seconds(v[0])
                if t is None or t < since:
                    older += 1
                    continue
                last[v[2]] = v[9]                       # the latest run line decides: a failed re-run after an ok is not ok
                if v[9] == "ok":
                    oks[v[2]] = ln
                else:
                    oks.pop(v[2], None)
            if len(oks) == len(set(names)) or time.time() >= deadline:
                break
            time.sleep(min(WAIT_POLL, max(0.0, deadline - time.time())))
    except (KeyboardInterrupt, Interrupted):
        say("wait: interrupted")
    for n in dict.fromkeys(names):
        if n in oks:
            say("%s", shown_join("\t", oks[n].split("\t")))
    note = " (%d run line%s before --since ignored)" % (older, "" if older == 1 else "s") if older else ""
    want = list(dict.fromkeys(names))
    if len(oks) == len(want):
        say("wait: ok — %d of %d named scripts ran ok since %s%s", len(oks), len(want), since_txt, note)
        return OK
    for n in want:
        if n not in oks:
            say("wait: %s: %s", n, "last run %s" % last[n] if n in last else "no run line since %s" % since_txt)
    say("wait: not met after %d s — %d of %d named scripts ran ok%s", timeout, len(oks), len(want), note)
    return WAIT_UNMET


def cut(v, n):
    return v if len(v) <= n else v[:n - 1] + "…"


def read_fd(fd, cap):
    chunks, size = [], 0
    while size < cap:
        b = os.read(fd, cap - size)
        if not b:
            break
        chunks.append(b)
        size += len(b)
    return b"".join(chunks)


def ok_runs():
    """{<prefix>:<name>@<sha256>: number of ok runs} from the `baton` field of log.tsv (lines written before it are not counted)."""
    runs = {}
    try:
        with open(os.path.join(state_dir(), "log.tsv"), encoding="utf-8", errors="backslashreplace", newline="") as f:
            for ln in f:
                v = ln.rstrip("\n").split("\t")
                if len(v) == len(LOG_FIELDS) and v[1] == "run" and v[9] == "ok":
                    runs[v[-1]] = runs.get(v[-1], 0) + 1
    except OSError:
        pass
    return runs


def dependent_roots():
    """The real roots of the plugins of sdlc's own registry that may ship kits (kit_path checks each name again)."""
    plugins, market, ids = installed_sdlc()
    if plugins is None:
        return []
    roots = []
    for pid in sorted(ids):
        p, _at, m = pid.partition("@")
        e = latest_entry(ids[pid])
        if p != SDLC and m == market and e and usable_path(e.get("installPath")):
            roots.append(os.path.realpath(e["installPath"]))
    return roots


def list_line(e):
    f = e["fields"]
    parts = ["%s:%s" % (e["prefix"], e["name"]), e["signer"], "runs %d" % e["runs"]] + ([", ".join(e["marks"])] if e["marks"] else [])
    parts += [e["label"], cut(esc(f.get("Purpose", (0, "(no Purpose)"))[1]), 80)]
    return cut("  ".join(parts) + "  — " + cut(esc(e["iface"] or "(no Params or Usage)"), 160), LIST_WIDTH)


def list_entry(e):
    """The whole entry of one baton, at most ENTRY_MAX bytes: what a plain call needs, so no reference file is read. It is
    uncut unless a header or a path floods it: a deep path keeps its start and its file name, then the longest fields are cut."""
    f = e["fields"]
    head = "  ".join(["%s:%s" % (e["prefix"], e["name"]), e["signer"], "runs %d" % e["runs"]] + e["marks"] + [e["label"]])
    keys = ["Purpose", "Targets", "Blast", "Undo", "Stops", "Params" if "Params" in f else "Usage"]
    vals = dict((k, esc(f.get(k, (0, "(none)"))[1])) for k in keys)
    path, base = esc(e["path"]), esc(os.path.basename(e["path"]))
    sha = e["sha"] or "(too large: not hashed, cannot be called)"

    def text():
        return shown_join("\n", [head] + ["  %-8s %s" % (k + ":", vals[k]) for k in keys] + ["  file: %s sha256 %s" % (path, sha)])
    over = len(text().encode("utf-8")) - ENTRY_MAX
    if over > 0 and len(path) > len(base) + 40:
        full, keep = path, len(path) - len(base) - over - 4
        path = full[:max(20, keep)] + "\u2026/" + base
        while len(text().encode("utf-8")) > ENTRY_MAX and keep > 20:
            keep -= len(text().encode("utf-8")) - ENTRY_MAX
            path = full[:max(20, keep)] + "\u2026/" + base
    while len(text().encode("utf-8")) > ENTRY_MAX:     # only a header written to flood the entry is cut
        k = max(keys, key=lambda x: len(vals[x]))
        if len(vals[k]) <= 20:
            break
        vals[k] = cut(vals[k], max(20, len(vals[k]) - (len(text().encode("utf-8")) - ENTRY_MAX) - 1))
    out = text()
    if len(out.encode("utf-8")) > ENTRY_MAX:             # a deep path: the entry is cut at its byte bound, never past it
        out = shown_join("\n", (out.encode("utf-8")[:ENTRY_MAX - 3].decode("utf-8", "ignore") + "…").split("\n"))
    return out


def cmd_list(rest):
    """list [<keyword>...]: one bounded line per baton (kit:, kind:, project:, user:), or the whole entry of the one baton the
    keywords match. It reads each header and hashes each file, never runs one, and writes nothing."""
    if any(w.startswith("-") for w in rest):
        raise B.Stop(USAGE, "usage: baton.py list [<keyword>...]  (every keyword must appear in the name, the Purpose or a key)")
    entries, notes = B.catalogue()
    kws = [w.lower() for w in rest]
    hit = [e for e in entries if all(k in e["hay"] for k in kws)]
    exact = [e for e in hit if "%s:%s" % (e["prefix"], e["name"]) in kws]    # kit:branch-delete, not also its -recoverable
    hit = exact if len(exact) == 1 else hit
    for n in notes[:2]:
        say("%s", cut(n, LIST_WIDTH))
    if not hit:
        say("no baton matches %s", cut(esc(" ".join(rest)), 120))
        return OK
    if kws and len(hit) == 1:
        say("%s", list_entry(hit[0]))
        return OK
    for e in hit[:LIST_LINES]:
        say("%s", list_line(e))
    if len(hit) > LIST_LINES:
        say("… %d more: add a keyword", len(hit) - LIST_LINES)
    return OK
