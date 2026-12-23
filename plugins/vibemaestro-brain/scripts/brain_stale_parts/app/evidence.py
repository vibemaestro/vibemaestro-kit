"""`brain op merge-evidence`: the held and hit of the PRs the merge guard merged."""

import json
import os
import re
import shutil

import brain_store as s

from brain_stale_parts.domain.constants import (
    DOCTOR_DEADLINE, MERGE_FILE, MERGE_LOOK, MERGE_TRIES, MERGE_WAIT, END, PR_KEY, BODY_JQ
)
from brain_stale_parts.domain.anchors import repo_ok, parse_anchor, api_argv
from brain_stale_parts.domain.answers import answers_header, label_codes, accepted
from brain_stale_parts.app.lookups import run


# --- evidence from merged PRs -------------------------------------------------------------------------------------------------
# A PR that vibemaestro-sdlc's merge guard merged (a `merged` line of its merge log) names the rules it applied in its body, as
# plain lines the worker copies from its brief: `Rules applied: D3, T5, [S07]` and `Traps met: T2`. Each code that is a live
# rule gets one held (a trap met, one hit), pointing to the PR. The body is worker text: only those two lines, outside a fenced
# code block, are read, and nothing but a held or a hit for a code of this brain is ever written.

def merge_log():
    """The merge guard's log beside the brain's state root (its default name, as `brain matrix` reads it)."""
    # shortcut: a merge log renamed by the base config's merge.log is not read; read that key when someone sets it
    return os.path.join(os.path.dirname(s.state_root()), "merge-log.jsonl")


def merged_since(offset):
    """(new offset, [owner/name#n]) of the `merged` lines of the merge log after byte `offset`, in log order; a log shorter
    than `offset` (rotated) is read from its start, a line cut at the end is left for the next read."""
    try:
        with open(merge_log(), "rb") as f:
            f.seek(0, os.SEEK_END)
            if f.tell() < offset:
                offset = 0
            f.seek(offset)
            data = f.read()
    except OSError:
        return offset, []
    keys = []
    whole = data[:data.rfind(b"\n") + 1]
    for b in whole.split(b"\n"):
        try:
            o = json.loads(b)
        except ValueError:
            continue
        if not isinstance(o, dict) or o.get("mode") != "merge" or o.get("result") != "merged":
            continue
        pr, repo = o.get("pr"), o.get("repo")
        if isinstance(pr, int) and not isinstance(pr, bool) and pr > 0 and isinstance(repo, str) and repo_ok(repo):
            keys.append("%s#%d" % (repo.lower(), pr))
    return offset + len(whole), keys


def pr_session(st, key):
    """The session item (its chain's root) whose `closes` names the PR `key`, else the PR itself as `pr:owner/name#n`: the
    session a held from that PR counts under, so three PRs are three sessions."""
    for it in sorted(st["items"].values(), key=lambda i: int(i["id"][1:])):
        if it["id"][0] == "S" and key in [str(c).lower() for c in it.get("closes") or []]:
            return s.chain_root(st, it)["id"], None
    return None, "pr:" + key


def known_repos(st):
    """The repositories (lower case) this brain knows: its project's `origin` on GitHub and every one an item's anchors or
    `closes` name. A PR of another repository is not read: the merge log is the machine's, item ids are the brain's."""
    out = set()
    for it in st["items"].values():
        for a in list(it.get("anchors") or []) + list(it.get("closes") or []):
            m = parse_anchor(a)
            if m and m[0]:
                out.add(m[0].lower())
    url = s._git(s.project_root(), "remote", "get-url", "origin") or ""
    m = re.search(r"github\.com[:/]+([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?\s*$", url)
    if m:
        out.add(m.group(1).lower())
    return out


def read_mem(path):
    """(offset or None, {PR: failed reads}) of `merge-evidence.json`: a bad waiting entry is left out alone, an offset that is
    not a whole number ≥ 0 (or no file) is None, a first run."""
    try:
        with open(path, encoding="utf-8") as f:
            mem = json.loads(f.read())
    except (OSError, ValueError):
        return None, {}
    mem = mem if isinstance(mem, dict) else {}
    offset = mem.get("offset")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        offset = None
    wait = {}
    for e in mem.get("wait") if isinstance(mem.get("wait"), list) else []:
        if (isinstance(e, list) and len(e) == 2 and isinstance(e[0], str) and PR_KEY.fullmatch(e[0])
                and repo_ok(e[0].split("#")[0]) and isinstance(e[1], int) and not isinstance(e[1], bool) and 0 <= e[1] < MERGE_TRIES):
            wait[e[0]] = e[1]
    return offset, wait


def rule_skip(st, ops, led, code, pr, via, done):
    """(why `code` of the PR `pr` is not written whatever the moment, its ledger key): not a live rule, a SOUL code not live
    (no owner step promoted it, and no parent SOUL file holds it), a held from that PR already (in the log, or `done` in this
    run); why None when it may be written: a refusal after this check is the moment's (a take-over, the filter)."""
    import brain_ledger as L
    try:
        kind, value = L.rule_arg(code, hit=via == "hit")
        if kind == "id":
            L.check_rule_item(st, value, hit=via == "hit")
        elif value not in L.soul_codes(ops):
            return L.not_live("[%s]" % value), None
    except s.Refused as e:
        return e.msg.split("\n")[0], None
    key = "[%s]" % value if kind == "soul" else value
    if key in done or any(e["result"] == "held" and e["pointer"] == pr for e in (led.get(key) or {}).get("events", [])):
        return "%s has a held from %s already" % (key, pr), key
    return None, key


def write_codes(d, k, codes, session, pr, lines, answers=False):
    """Write the hits, then the helds, of the PR `k`; a code a rule check refuses is skipped and named. With `answers` (the body
    holds a `Rule answers:` line) the helds are the rules the post-check accepted, each marked proof, not the `Rules applied:`
    line: none when no post-check said so. False when a write is refused for another reason (the others are still tried): the
    PR is read again at the next run, and what it wrote already is not written twice."""
    import brain_ledger as L
    st, ops, led = L.snapshot(d)
    done, ok = set(), True
    if answers:
        codes = dict(codes, held=accepted(ops, k))
        lines.append("%s: answers, held only for what the post-check accepted (%s)" % (k, ", ".join(codes["held"]) or "none"))
    for via, cs in (("hit", codes["hit"]), (None, codes["held"])):    # a trap met and applied: its hit is the PR's held
        for c in cs:
            why, key = rule_skip(st, ops, led, c, k, via, done)
            if why:
                lines.append("skipped %s %s: %s" % (s.printable(c)[:20], k, why))
                continue
            try:
                msg = s.op_evidence(c, "held", k, session=session, via=via, as_pr=pr, machine=True,
                                    proof=answers and (not via or c in codes["held"]))   # a trap met and accepted: its hit
            except s.Refused as e:
                lines.append("waiting %s: %s %s was refused (%s)" % (k, s.printable(c)[:20], "hit" if via else "held",
                                                                    e.msg.split("\n")[0]))
                ok = False
                continue
            lines.append("%s (%s)" % (msg.split("\n")[0], k))
            done.add(key)
    return ok


def merge_evidence():
    """`brain op merge-evidence`: the held and hit of every PR of a known repository merged since the last run, by fresh body
    lookups (MERGE_LOOK per run, DOCTOR_DEADLINE seconds). Refused (3) when this session does not write the project's hot
    memory. A first run starts at the log's end: PRs merged before it are not read. Returns what it wrote and what it skipped,
    with why."""
    s.check_caller()
    s.check_config()
    d = s.state_dir()
    if not os.path.isdir(d):
        raise s.Refused(1, "no brain state for this project yet")
    _, st = s.load(d)
    if st["writer"] != s.session_id():
        raise s.Refused(3, "merge-evidence: this session does not write this project's hot memory (%s); nothing was read"
                        % ("no session has written it yet" if st["writer"] is None else "another session does"))
    path = os.path.join(d, MERGE_FILE)
    offset, wait = read_mem(path)
    if offset is None:                              # the first run (or a damaged file, said so): from now on
        damaged = os.path.exists(path)
        offset, _ = merged_since(0)
        s._write_file(path, json.dumps({"offset": offset, "wait": [[k, n] for k, n in wait.items()]}) + "\n")
        return "merge-evidence: %sstarted at the end of the merge log; PRs merged from now on are read%s" % (
            "%s held no offset: " % MERGE_FILE if damaged else "", "; %d waiting kept" % len(wait) if wait else "")
    offset, new = merged_since(offset)
    known, lines = known_repos(st), []
    for k in new:
        if k.split("#")[0] not in known:
            lines.append("skipped %s: not a repository this brain names" % k)
        else:
            wait.setdefault(k, 0)
    queue = list(wait)
    look = queue[:MERGE_LOOK] if shutil.which("gh") else []
    got = run({k: api_argv(k, "pulls", BODY_JQ) for k in look}, DOCTOR_DEADLINE) if look else {}
    for k in look:
        r = got.get(k)
        body = r[1] if r and r[0] == 0 else None
        if body is None or not (body.endswith("\n" + END + "\n") or body == END + "\n"):
            wait[k] += 1
            why = "no answer" if not r else "gh rc %d" % r[0] if r[0] else "an answer cut short"
            if wait[k] >= MERGE_TRIES:
                del wait[k]
                lines.append("dropped %s: its body was not read in %d tries (%s)" % (k, MERGE_TRIES, why))
            else:
                lines.append("waiting %s: its body was not read (%s)" % (k, why))
            continue
        codes, notes = label_codes(body[:-len(END) - 1])
        lines += ["%s: %s" % (k, n) for n in notes]
        session, pr = pr_session(st, k)
        if not write_codes(d, k, codes, session, pr, lines, any(answers_header(x) for x in body[:-len(END) - 1].split("\n"))):
            wait[k] += 1                            # the moment refused (a take-over, the filter): read again next run
            if wait[k] >= MERGE_TRIES:
                del wait[k]
                lines.append("dropped %s: a write was refused in %d tries" % (k, MERGE_TRIES))
            continue
        del wait[k]
    for k in list(wait)[:-MERGE_WAIT] if len(wait) > MERGE_WAIT else []:
        del wait[k]
        lines.append("dropped %s: past %d PRs waiting" % (k, MERGE_WAIT))
    s._write_file(path, json.dumps({"offset": offset, "wait": [[k, n] for k, n in wait.items()]}) + "\n")
    if not lines:
        return "merge-evidence: no PR merged since the last run" if not queue else "merge-evidence: no gh, %d PR(s) wait" % len(queue)
    return "\n".join(lines)
