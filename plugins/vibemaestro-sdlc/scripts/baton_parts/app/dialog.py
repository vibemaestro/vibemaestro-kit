"""The owner's dialog: the proof that the owner answered."""
import json
import os
import re
import shlex
import time

from baton_parts.domain.constants import MODES, QUEUE_ID, REFUSED
from baton_parts.app.interrupt import RUN
from baton_parts.app.printing import esc, sha256, shown, shown_join
from baton_parts.app.script import plain_remote, remote_canon
from baton_parts.app.phases import ensure_state, load_json, owner_merge, plan_sha, policy_note, read_mode, sealed_plan, state_dir
from baton_parts.app.claude import (
    ASKED_MAX_AGE, BINDING_WORD, LITERAL, MERGE_DESCRIPTION, MODE_WRITES, NO_MODE_DIALOG, NO_OWNER_DIALOG, OWNER_PREFIXES,
    PY_FLAGS, SAFE_WORD, SEAL_WORD, SHAPE, SHAPE_MODE, VERSION_FLOOR, app_launcher, asked_dir, auto_refusal, claude_index, find_asked, flag_values,
    has_permission_request, headless, in_sandbox, official_host, owner_where, plugin_answers, print_run, prompt_tool,
    record_asked, session_id, void_asked, worktrees)

# Set by baton.py when it loads (by the copy loaded last): its handle, the names kept there that this module reads bare and the
# names of modules that load after this one.
B = None
Script = None
approval_body = None
approval_lines = None
bash_matches = None
claude_config_dir = None
decide = None
item_digest = None
item_in_run = None
item_lines = None
launcher_path = None
load_item = None
load_rules = None
mode_probes = None
owner_probes = None
queue_why = None
signature_lines = None
tilde_launcher = None
unused_signature = None


def answerers(anc):
    """What can answer Claude Code's permission prompt in place of a human, as far as settings and processes show: the union
    of every place the running session may take settings from (each config directory, each worktree, each ancestor's
    directory), so a call from another directory or environment can only see more (vibemaestro-brain's answerers)."""
    found = []
    homes = (os.environ.get("HOME", ""), B.account_home()) + ((os.environ.get("USERPROFILE", ""),) if B.WINDOWS else ())
    cfgs = [os.path.join(h, ".claude") for h in homes if os.path.isabs(h)]   # Windows: Node and Bun take ~ from USERPROFILE
    cfgs.append(claude_config_dir())
    rel = lambda v, cwd: v if os.path.isabs(v) or not cwd else os.path.join(cwd, v)                 # noqa: E731
    cfgs += [rel(c, cwd) for _, cwd, c, _ in anc if c]
    cfgs += [os.path.join(rel(h, cwd), ".claude") for _, cwd, _, h in anc if h]
    cfgs = [c for c in cfgs if os.path.isabs(c)]
    roots = [os.getcwd()] + worktrees() + [a[1] for a in anc if a[1]]
    proj = os.environ.get("CLAUDE_PROJECT_DIR", "")
    roots += [proj] if os.path.isabs(proj) else []
    files = [("user settings", os.path.join(c, "settings.json")) for c in cfgs]
    for r in roots:
        files += [("project settings", os.path.join(r, ".claude", "settings.json")),
                  ("local settings", os.path.join(r, ".claude", "settings.local.json"))]
    files += [("managed settings", p) for p in B.MANAGED_SETTINGS]
    enabled, seen = {}, set()
    for label, p in files:
        key = os.path.realpath(p)
        if key in seen:
            continue
        seen.add(key)
        s = load_json(p)
        if has_permission_request(s):
            found.append("a PermissionRequest hook in the %s" % label)
        if isinstance(s, dict) and isinstance(s.get("enabledPlugins"), dict):
            enabled.update({k: v for k, v in s["enabledPlugins"].items() if v is True or k not in enabled})
    for c in sorted(set(cfgs)):
        reg = load_json(os.path.join(c, "plugins", "installed_plugins.json"))
        plugins = reg.get("plugins") if isinstance(reg, dict) else None
        for key, entries in sorted(plugins.items() if isinstance(plugins, dict) else []):
            if enabled.get(key) is not True:
                continue
            for e in entries if isinstance(entries, list) else []:
                if isinstance(e, dict) and plugin_answers(str(e.get("installPath", ""))):
                    found.append("a PermissionRequest hook in the enabled plugin %s" % key.split("@")[0])
    # the official host's Claude Code is excused only when every process with a prompt tool has its command line: an SDK app
    # run inside the host inherits its entry point but not its command line, while a Git Bash fork of one process keeps it;
    # the macOS app's launcher is folded into the Claude Code it starts (app_launcher); win_ancestors gives each process twice,
    # split both ways: a process is its pair
    step, skip = 2 if B.WINDOWS else 1, app_launcher(anc)
    procs = [tuple(tuple(a) for a, _c, _g, _h in anc[i - i % step:i - i % step + step]) for i in range(len(anc))]
    tools = {procs[i] for i, (argv, _c, _g, _h) in enumerate(anc) if prompt_tool(argv) and i != skip}
    for i, (argv, cwd, _, _) in enumerate(anc):
        if prompt_tool(argv) and i != skip and not (official_host(argv) and tools == {procs[i]}):
            found.append("a process started with --permission-prompt-tool")
        for v in flag_values(argv, "--settings"):
            if B.WINDOWS and not cwd and not v.lstrip().startswith("{") and not drive_abs(v):
                found.append("a --settings of a parent process names a relative path, which cannot be found on Windows")
                s = None
            elif v.lstrip().startswith("{"):
                try:
                    s = json.loads(v)
                except ValueError:
                    s = None
            else:
                s = load_json(rel(v, cwd))
            if has_permission_request(s):
                found.append("a PermissionRequest hook in --settings of a parent process")
        for v in flag_values(argv, "--plugin-dir"):
            if B.WINDOWS and not cwd and not drive_abs(v):
                found.append("a --plugin-dir of a parent process names a relative path, which cannot be found on Windows")
            elif plugin_answers(rel(v, cwd)):
                found.append("a PermissionRequest hook in a --plugin-dir of a parent process")
    return sorted(set(found))


def drive_abs(v):
    """`v` names a place whatever the working directory: absolute with a drive or a share (Windows' `\\x` is on the current
    drive)."""
    return os.path.isabs(v) and bool(os.path.splitdrive(v)[0])


def owner_unsafe(anc, what="sign --by owner"):
    """The allow rules that would let `sign --by owner` (or, what="mode", a mode change) run with no dialog: the UNSAFE findings
    of `permissions --check` for it, over the settings files and every --settings file of an ancestor."""
    sources = list(B.settings_sources())
    for argv, cwd, _, _ in anc:
        sources += [("given", v if os.path.isabs(v) or not cwd else os.path.join(cwd, v))
                    for v in flag_values(argv, "--settings") if not v.lstrip().startswith("{")]
    rules, _p = load_rules(sources)
    out = []
    for cmd in (mode_probes() if what == "mode" else owner_probes()):
        d, r = decide(rules, cmd)
        if d == "allow":
            out.append("the allow rule `%s` (%s) lets `%s` run with no dialog" % (r[0], r[1], what))
        out += ["the allow rule `%s` (%s) matches `%s`" % (text, where, what) for k, tool, content, text, where in rules
                if k == "allow" and tool == "Bash" and bash_matches(content, cmd) and d != "allow"]
    return sorted(set(out))


def asked_from(rec, lin):
    """True when the Claude Code process the record `rec` names is above this process (lin: B.lineage()) and started its child
    here at or after the hook that wrote the record."""
    claude = rec.get("claude") or [None, None]
    at = [i for i, (pid, _a, st) in enumerate(lin) if i > 0 and pid == claude[0] and st is not None
          and claude[1] is not None and abs(st - claude[1]) < 1]
    child = lin[at[0] - 1][2] if at else None
    return not (child is None or rec.get("after") is None or child < rec["after"])


MAIN_ONLY = ("the main session did not type this very call itself, as the plugin's hook saw it: `go --row` serves "
             "only the baton call written alone in a Bash call of the main session, its words literal (no variable, pipe, "
             "redirect, `cd` or script around it), never a subagent's call; write it so again (another Bash call of the "
             "session that started before this one read the record voids it too)")
# shortcut: the session's next Bash call, a subagent's too, voids the record, so a baton call still running beside another Bash
# call may be refused (it fails closed), upgrade when the runner can learn its own tool call id and the void can spare a record
# still being read


def main_typed(inp, cmd, sid, cwd):
    """The record that the main session typed this baton call itself: written by the hook for a call alone in its Bash call, its
    words literal, when the hook input names no subagent (agent_id). What main_proof reads; its mode is "main", which no
    owner's dialog accepts. Nothing in a sandbox (no `go --row` there) or where the processes cannot be read."""
    segs = segments(cmd)
    if inp.get("agent_id") or not sid or in_sandbox() or len(segs) != 1 or segs[0][1]:
        return
    try:
        ws = shlex.split(cmd)
    except ValueError:
        return
    i = program_at(ws, tilde=True)
    if i is None or i >= len(ws):
        return
    try:
        lin = B.lineage()
    except B.Unread:                                    # no record: the call it was for is refused (MAIN_ONLY)
        return
    ci = claude_index(lin, os.environ.get("CLAUDE_PID", ""))
    if B.LINEAGE and ci is None:
        return
    record_asked(sid, "main", ws[i:], os.path.realpath(cwd), [lin[ci][0], lin[ci][2]] if ci is not None else None,
                 lin[0][2] if lin else None)


def main_proof():
    """None when the main session typed this baton call itself, alone in its Bash call: a fresh record main_typed left for this
    session whose words are those of the nearest process, this one first, that runs this baton.py by an absolute path (so a call
    another baton's script makes by its absolute path is not the one typed; one by a relative path is passed over), with its
    Claude Code process above and the call started after the hook (asked_from). Else why not. A subagent shares the session's id,
    environment and Claude Code process, so only the hook tells them apart: no record, nothing lowered. Not used up: every
    phase of one call reads it, and the session's next Bash call voids it."""
    sid, lin, now, calls = session_id(), B.lineage(), time.time(), set()
    this = os.path.realpath(os.path.abspath(B.THIS_FILE))
    for _pid, argv, _st in lin:                         # `<python> [flags] <this baton.py> <words>`
        i = 1
        while i < len(argv) and argv[i] in PY_FLAGS:
            i += 1
        if i < len(argv) and os.path.isabs(argv[i]) and os.path.realpath(argv[i]) == this:
            calls.add(" ".join(argv[i + 1:]))           # joined: where ps reads the processes, a word with a space comes split
            break
    try:
        names = sorted(os.listdir(asked_dir())) if sid else []
    except OSError:
        names = []
    for n in names:
        r = load_json(os.path.join(asked_dir(), n))
        try:
            fresh = r.get("session") == sid and r.get("mode") == "main" and 0 <= now - float(r["t"]) <= ASKED_MAX_AGE
        except (AttributeError, TypeError, ValueError, KeyError):
            continue
        if fresh and isinstance(r.get("argv"), list) and " ".join(map(str, r["argv"])) in calls and (
                not B.LINEAGE or asked_from(r, lin)):
            return None
    return MAIN_ONLY


def owner_proof(argv):
    """(why, record path, record) for this `sign --by owner` (argv: the words after `sign`) or mode change (argv: `mode` and its
    words): why is None when it has the owner's dialog. The path is that of the record found, also when a later check refuses, so the attempt uses it up; except a process
    outside the lineage (not started by the asking Claude Code after the ask), which gets no path and leaves the record."""
    path, rec = find_asked(session_id(), argv, os.path.realpath(os.getcwd())) if session_id() else (None, None)
    if path and B.LINEAGE:                                # first: a process outside the lineage never touches the record
        if not asked_from(rec, B.lineage()):
            return ("this process was not started by the Claude Code process that asked, after it asked: only the command the "
                    "owner's dialog runs may use the record"), None, rec   # kept: no such process can ever pass, the dialog's can
    mode = argv[:1] == ["mode"]
    nod = NO_MODE_DIALOG if mode else NO_OWNER_DIALOG
    if in_sandbox():
        return ("a sandbox session: whoever answers its dialog is not the owner, so the owner %s only outside a sandbox (%s)%s"
                % (("sets the mode", "mode unchanged", policy_note() if argv[1:2] and argv[1] in MODES else "") if mode
                   else ("signs", "nothing signed", ""))), path, rec
    if not session_id():
        return "no Claude Code session (CLAUDE_CODE_SESSION_ID), so no dialog: " + owner_where(mode, queue=False), None, None
    if path is None:
        return ("no fresh record of the owner's dialog for this very command in this session: %s. Stop and tell the owner: if "
                "they clicked yes, the record had expired (%d s), another Bash call of this session voided it, or an earlier "
                "attempt used it up, and only the owner's word starts a new dialog; never run it again on your own or another way"
                % (nod, ASKED_MAX_AGE)), None, None
    anc = B.ancestors()
    if print_run(anc):
        return "a -p run: no one answers its dialog; " + owner_where(mode), path, rec
    ans = answerers(anc)
    if ans:
        return "something can answer the dialog in place of a human: %s; %s" % ("; ".join(ans), owner_where(mode)), path, rec
    bad = owner_unsafe(anc, "mode" if mode else "sign --by owner")
    if bad:
        return "; ".join(bad) + " (remove it: `permissions --check` names it)", path, rec
    return None, path, rec


def owner_signs(asked):
    """The owner's dialog for this `sign --by owner` (asked: the words after `sign`), checked before anything else and used up
    by any attempt from inside the lineage (owner_proof): the record's id, or Stop(REFUSED)."""
    why, path, rec = owner_proof(asked)
    try:
        if path:
            os.unlink(path)                             # one dialog, one sign attempt
    except OSError as e:
        why = why or "the record of the owner's dialog cannot be used up (%s)" % (e.strerror or e)
    if why:
        try:
            B.log_event(ensure_state(), event="sign", result="refused", args=asked, dir=os.path.realpath(os.getcwd()),
                      signed_by="owner", output=why)
        except (OSError, B.Stop):
            pass
        raise B.Stop(REFUSED, "sign refused: %s", why)
    RUN["asked_kept"] = (rec.get("script_path"), rec.get("script_sha256"))
    RUN["asked_queued"], RUN["asked_grant"] = rec.get("queued"), rec.get("grant")
    RUN["asked_void"] = rec.get("void")
    return rec["id"]


def owner_sets_mode(argv):
    """The owner's dialog for this mode change (argv: `mode` and its words), checked and used up as owner_signs does: the
    record's id, or Stop(REFUSED) with the mode unchanged."""
    why, path, rec = owner_proof(argv)
    try:
        if path:
            os.unlink(path)                             # one dialog, one attempt
    except OSError as e:
        why = why or "the record of the owner's dialog cannot be used up (%s)" % (e.strerror or e)
    if why:
        try:
            B.log_event(ensure_state(), event="mode", result="refused", args=argv, dir=os.path.realpath(os.getcwd()), output=why)
        except (OSError, B.Stop):
            pass
        raise B.Stop(REFUSED, "mode refused: %s", why)
    return rec["id"]


def program_at(ws, tilde=False):
    """The index after the program words when ws starts with this plugin's baton.py or the installed launcher by absolute path
    (or `python3[.N] [flags] <baton.py>`), else None. tilde: the launcher spelled ~/… as the kit's text prints it also counts."""
    own = {os.path.realpath(os.path.abspath(B.THIS_FILE)), os.path.realpath(launcher_path())}
    if tilde and ws and tilde_launcher() and ws[0] == tilde_launcher():
        return 1
    if not ws or not SAFE_WORD.match(ws[0]):
        return None
    if os.path.isabs(ws[0]) and os.path.realpath(ws[0]) in own:
        return 1
    if re.fullmatch(r"python3(?:\.[0-9]+)?", ws[0]):
        i = 1
        while i < len(ws) and ws[i] in PY_FLAGS:
            i += 1
        if i < len(ws) and os.path.isabs(ws[i]) and os.path.realpath(ws[i]) == os.path.realpath(os.path.abspath(B.THIS_FILE)):
            return i + 1
    return None


def mode_shape(cmd):
    """The argv (`mode` and its words) when `cmd` is exactly a printed mode change (an allowlist: SHAPE_MODE), else None."""
    if not re.fullmatch(r"[\x20-\x7e]+", cmd):
        return None
    ws = [w for w in cmd.split(" ") if w != ""]
    i = program_at(ws, tilde=True)
    if i is None or not all(SAFE_WORD.match(w) for w in ws[i:]):
        return None
    rest = ws[i:]
    if rest[:1] != ["mode"] or len(rest) < 2 or rest[1] not in MODE_WRITES:
        return None
    if rest[1] in MODES:
        return rest if len(rest) == 2 else None
    return rest if len(rest) == 3 and plain_remote(rest[2]) else None


def owner_shape(cmd):
    """The argv after `sign` when `cmd` is exactly the printed owner command (an allowlist: SHAPE), else None. Nothing else is
    parsed: a command that deviates in any character is not asked about."""
    if not re.fullmatch(r"[\x20-\x7e]+", cmd):
        return None
    ws = cmd.split(" ")
    ws = [w for w in ws if w != ""]
    if not ws or not all(SAFE_WORD.match(w) for w in ws):
        return None
    own = {os.path.realpath(os.path.abspath(B.THIS_FILE)), os.path.realpath(launcher_path())}
    if os.path.isabs(ws[0]) and os.path.realpath(ws[0]) in own:
        i = 1
    elif re.fullmatch(r"python3(?:\.[0-9]+)?", ws[0]):
        i = 1
        while i < len(ws) and ws[i] in PY_FLAGS:
            i += 1
        if not (i < len(ws) and os.path.isabs(ws[i]) and os.path.realpath(ws[i]) == os.path.realpath(os.path.abspath(B.THIS_FILE))):
            return None
        i += 1
    else:
        return None
    rest = ws[i:]
    if rest[:4] == ["sign", "--by", "owner", "--queued"]:
        return rest[1:] if len(rest) == 5 and QUEUE_ID.match(rest[4]) else None
    if rest[:4] == ["sign", "--by", "owner", "--void"]:
        return rest[1:] if len(rest) == 5 and (QUEUE_ID.match(rest[4]) or BINDING_WORD.match(rest[4])) else None
    if rest[:4] == ["sign", "--by", "owner", "--approve"]:
        return rest[1:] if len(rest) == 5 and os.path.isabs(rest[4]) else None
    if rest[:4] != ["sign", "--by", "owner", "--seal"] or len(rest) < 6 or not SEAL_WORD.match(rest[4]):
        return None
    if not (os.path.isabs(rest[5]) or re.fullmatch(r"(?:kit|kind|project|user):[a-z0-9][a-z0-9-]*", rest[5])):
        return None
    return rest[1:]


# guard_owner: shell words, after vibemaestro-brain's guard-owner
def segments(cmd):
    """[(text, flags)]: the command split at unquoted `;`, `&`, `|`, `(`, `)` and newlines. flags holds `expansion` ($, a
    backtick, or a ~ not at the very start), `glob` (unquoted * ? [ {), `redirect` (unquoted < >), `escape`, `control` and
    `open` (a quote left open)."""
    out, cur, flags = [], [], set()
    q, i, n, start = None, 0, len(cmd), True
    while i < n:
        c = cmd[i]
        if q == "'":
            cur.append(c)
            q = None if c == "'" else q
            i += 1
            continue
        if c in "\r\x0b\x0c":
            flags.add("control")
        if q == '"':
            if c == "\\":                               # `\"` inside double quotes is a quote, as bash reads it: no split there
                flags.add("escape")
                cur.append(cmd[i:i + 2])
                i += 2
                continue
            if c in "$`":
                flags.add("expansion")
            cur.append(c)
            q = None if c == '"' else q
            i += 1
            continue
        if c == "\\":
            flags.add("escape")
            cur.append(cmd[i:i + 2])
            i += 2
            start = False
            continue
        if c in "'\"":
            q = c
        elif c == "#" and start:
            while i < n and cmd[i] != "\n":
                i += 1
            continue
        elif c in ";&|()\n":
            flags.add("operator")                       # an operator next to the call, even with nothing on its other side
            out.append(("".join(cur), flags))
            cur, flags, start = [], {"operator"}, True
            i += 1
            continue
        elif c in "<>":
            flags.add("redirect")
        elif c == "~" and not "".join(cur).strip() and cmd[i + 1:i + 2] == "/":
            pass                                        # the launcher spelled from ~/ (tilde_launcher): the program word
        elif c in "$`~":
            flags.add("expansion")
        elif c in "*?[{":
            flags.add("glob")
        cur.append(c)
        start = c.isspace()
        i += 1
    if q:
        flags.add("open")
    out.append(("".join(cur), flags))
    return [(t, f) for t, f in out if t.strip()]


def sign_index(ws):
    """The index of `sign` when the words run baton (`baton`, the launcher, `python3 [opts] …/baton.py`), else None."""
    if not ws:
        return None
    prog = os.path.basename(ws[0])
    if prog in ("baton", "baton.py"):
        return 1
    if re.fullmatch(r"python[0-9.]*", prog):
        j = 1
        while j < len(ws) and ws[j] in PY_FLAGS:          # any other option (-c, -Sc, -m, -X …) is not a literal baton call
            j += 1
        return j + 1 if j < len(ws) and os.path.basename(ws[j]) == "baton.py" else None
    return None


def owner_calls(cmd):
    """[(kind, argv or None, not literal)] for each segment of `cmd` that runs `baton … sign --by owner` (kind "sign", argv
    the words after `sign`) or a mode change `baton … mode manual|auto|trust|untrust …` (kind "mode", argv from `mode`)."""
    found = []
    for text, flags in segments(cmd):
        try:
            ws = shlex.split(text)
        except ValueError:
            ws = None
        if ws is None:
            if re.search(r"baton.*\bsign\b.*\bowner\b", text, re.S):
                found.append(("sign", None, True))
            elif re.search(r"baton.*\bmode\s+(?:%s)\b" % "|".join(MODE_WRITES), text, re.S):
                found.append(("mode", None, True))
            continue
        lead = 0
        while lead < len(ws) and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", ws[lead]) or ws[lead] in OWNER_PREFIXES):
            lead += 1
        k = sign_index(ws[lead:])
        if k is not None and ws[lead + k:lead + k + 3] == ["sign", "--by", "owner"]:
            found.append(("sign", ws[lead + k + 1:], bool(flags) or lead > 0))
        elif k is not None and ws[lead + k:lead + k + 1] == ["mode"] and ws[lead + k + 1:lead + k + 2] and \
                ws[lead + k + 1] in MODE_WRITES:
            found.append(("mode", ws[lead + k:], bool(flags) or lead > 0))
    return found


def guard_owner(inp):
    """The PreToolUse Bash hook: None (no opinion), or (decision, reason) for a `sign --by owner` call or a mode change."""
    cmd = str(((inp.get("tool_input") or {}).get("command")) or "").strip(" \t\n")   # bash's blanks and newlines only; owner_shape refuses any other character
    sid = str(inp.get("session_id") or "")
    void_asked(sid)                                     # every Bash call voids the session's unused record
    cwd = inp.get("cwd") if isinstance(inp.get("cwd"), str) and os.path.isabs(inp.get("cwd")) else os.getcwd()
    found = owner_calls(cmd)
    if not found:
        main_typed(inp, cmd, sid, cwd)
        return None
    is_mode = all(f[0] == "mode" for f in found)
    what = "mode" if is_mode else "sign --by owner"
    mode = str(inp.get("permission_mode") or "unknown")

    def deny(why):
        try:
            if os.path.isdir(state_dir()):                 # a denial logs, but creates no state of its own
                B.log_event(state_dir(), event="owner-ask", result="denied", mode=mode, dir=cwd, output=why)
        except OSError:
            pass
        return "deny", "baton: %s refused: %s" % (what, why)

    literal = not (len(found) > 1 or len(segments(cmd)) > 1 or found[0][2] or found[0][1] is None)
    if is_mode and not literal:
        segs = segments(cmd)
        at = next((i for i, (t, _f) in enumerate(segs) if owner_calls(t)), 0)
        if any("<<" in t for t, _f in segs[:at]):  # maybe a heredoc's body line: no record, so a call there refuses itself; no deny
            return None
    if in_sandbox():
        sets = is_mode and any(f[1] and f[1][1:2] and f[1][1] in MODES for f in found)    # a mode, not a remote list
        return deny("a sandbox session: whoever answers its dialog is not the owner" + (policy_note() if sets else ""))
    if inp.get("agent_id"):
        return deny("a subagent never %s; it reports to the main session" % ("sets the mode" if is_mode else "signs as the owner"))
    if not literal:                 # a wrapped mode call, too: an ask rule may still show its dialog, which no click could make work
        return deny(SHAPE_MODE if is_mode else LITERAL)
    shaped = mode_shape(cmd) if is_mode else owner_shape(cmd)
    if shaped is None:
        return deny(SHAPE_MODE if is_mode else SHAPE)
    if not sid:
        return deny("no session id in the hook input")
    if mode == "auto":
        why = auto_refusal("a mode change" if is_mode else what)
        if why:
            return deny(why)
    elif mode not in ("default", "acceptEdits"):
        return deny("permission mode %s shows no dialog the owner answers (default, acceptEdits, or auto from %s)"
                    % (mode, ".".join(map(str, VERSION_FLOOR))))
    try:
        lin, anc = B.lineage(), B.ancestors()
    except B.Unread as e:
        return deny(e.text)
    ci = claude_index(lin, os.environ.get("CLAUDE_PID", ""))
    if B.LINEAGE and ci is None:
        return deny("no Claude Code process above the hook, so no process can be bound to the owner's dialog; " + owner_where(is_mode))
    if print_run(anc) or (ci is not None and headless(lin[ci][1])):
        return deny("a -p run: no one answers its dialog; " + owner_where(is_mode))
    ans = answerers(anc)
    if ans:
        return deny("something can answer the dialog in place of a human: %s; %s" % ("; ".join(ans), owner_where(is_mode)))
    bad = owner_unsafe(anc, what)
    if bad:
        return deny("; ".join(bad) + " (remove it: `permissions --check` names it)")
    argv = shaped
    if is_mode:
        B.log_event(ensure_state(), event="owner-ask", result="asked", mode=mode, dir=cwd, args=argv)
        record_asked(sid, mode, argv, os.path.realpath(cwd), [lin[ci][0], lin[ci][2]] if ci is not None else None,
                     lin[0][2] if lin else None)
        change = ("sets the baton mode to %s (now %s)" % (argv[1], read_mode()) if argv[1] in MODES else
                  "%s the remote %s for the baton remote list" % ("trusts" if argv[1] == "trust" else "untrusts",
                                                                   remote_canon(argv[2])))
        return "ask", ("baton: the owner %s. Your click is the owner's decision; the session never answers this dialog for you."
                       % change)
    kept = queued = it = grant = body = void = None
    if argv[2] == "--queued":                          # a queued item: the dialog shows its card and binds its bytes
        _p, it, state = load_item(argv[3])
        if state != "pending":
            return deny(queue_why(argv[3], state, it))
        queued = [it["id"], it["body_sha256"]]
    elif argv[2] == "--void" and QUEUE_ID.match(argv[3]):   # a queued item withdrawn: its card shown, its bytes bound
        _p, it, state = load_item(argv[3])
        if state not in ("pending", "signed") or item_in_run(state_dir(), it):
            return deny(queue_why(argv[3], state, it) if state not in ("pending", "signed") else
                        "a run of item %s has started and not ended: it is in use" % argv[3])
        queued = [it["id"], it["body_sha256"]]
    elif argv[2] == "--void":                           # a signature voided: the record shown, its bytes bound
        try:
            _p, data, vrec = unused_signature(state_dir(), argv[3])
        except B.Stop as e:
            return deny(e.text)
        void = sha256(data)
    elif argv[2] == "--approve":                        # every row resolved here, all shown, the body's digest bound
        here = os.getcwd()
        try:
            os.chdir(cwd)
            body, probs = approval_body(argv[3])
        except (B.Stop, OSError) as e:
            body, probs = None, [str(getattr(e, "text", None) or e)]
        finally:
            os.chdir(here)
        if probs:
            return deny("the %s spec %s cannot be signed: %s" % (argv[2][2:], argv[3], "; ".join(esc(p) for p in probs)))
        grant = item_digest(body)
    elif re.match(r"(?:project|user):", argv[4]):        # a kept baton: the dialog binds the pinned file the name resolves to
        here = os.getcwd()
        try:
            os.chdir(cwd)
            s = Script(argv[4])
            kept = (s.real, s.sha)
        except (B.Stop, OSError) as e:
            return deny("%s cannot be signed here: %s" % (argv[4], e))
        finally:
            os.chdir(here)
    lead = ""
    if argv[2] in ("--seal", "--queued") and owner_merge(
            str(it.get("script_path")) if it is not None else kept[0] if kept else argv[4]):
        if (inp.get("tool_input") or {}).get("description") != MERGE_DESCRIPTION:
            return deny("the Bash call that signs an owner merge has one fixed description: run it again with exactly: %s"
                        % MERGE_DESCRIPTION)
        plan = sealed_plan(argv[3]) if it is None else it["plan"] if plan_sha(it["plan"]) == it.get("plan_sha256") else None
        if not plan:
            return deny("this machine holds no plan for %s, so the dialog cannot show what is signed: go on kit:owner-merge again and "
                        "sign what it prints" % argv[3])
        lead = shown("%s\n", shown_join("\n", plan))      # the sealed lines before any other word
    elif argv[2] in ("--seal", "--queued"):              # a removal for good: what the plan names here, and its size now
        plan = sealed_plan(argv[3]) if it is None else it["plan"] if "irreversible-delete" in (it.get("stops") or []) else None
        lead = shown("%s", shown_join("", [shown("removes for good, plan line: %s (%s: %s)\n", *x) for x in B.trash_sizes(plan or [], cwd)]))
    card = None                                        # built before the record: a card that cannot be built leaves none
    if body is not None:
        card = shown(
            "baton: the owner signs a plan approval of %d row%s:\n%s\nkit:merge-pr, run from that directory, merges a pull request "
            "whose body names one of these rows (one `plan: <file>#<row>` line) with no owner merge when every trust-layer change it "
            "makes is a touch its row lists here, as many PRs as the row says, while the intent, the spec and the row's cells are "
            "as signed at the default branch's tip (and at the PR's head in the plan's repository), until the expiry or `grant "
            "revoke`. What signs again, and any other trust-layer change, stays the owner's merge. Your click is the owner's "
            "signature; the session never answers this dialog for you.",
            len(body["rows"]), "" if len(body["rows"]) == 1 else "s", shown_join("\n", approval_lines(body)))
    B.log_event(ensure_state(), event="owner-ask", result="asked", mode=mode, dir=cwd, args=argv)
    record_asked(sid, mode, argv, os.path.realpath(cwd), [lin[ci][0], lin[ci][2]] if ci is not None else None,
                 lin[0][2] if lin else None, kept, queued, grant, void)    # last: the hook voids it when its `ask` cannot be written
    if card is not None:
        return "ask", card
    if void is not None:
        return "ask", shown("baton: the owner voids a signature that never ran, signed by %s at %s:\n%s\nNo run matches it after; "
                            "its bytes are kept under voided/. Your click is the owner's decision; the session never answers this "
                            "dialog for you.", vrec.get("signed_by"), vrec.get("time"), shown_join("\n", signature_lines(vrec)))
    if it is not None and argv[2] == "--void":
        return "ask", shown("baton: the owner withdraws queued item %s (%s, %s): it is never signed or run after; its bytes are "
                            "kept under queue/withdrawn/.\n%s\nYour click is the owner's decision; the session never answers this "
                            "dialog for you.", it["id"], it["name"], "signed" if it.get("signature") else "not signed",
                            shown_join("\n", item_lines(it)))
    if it is not None:
        return "ask", lead + shown(
                            "baton: the owner signs queued item %s (%s), which the session may run until %s:\n%s\nYour click is "
                            "the owner's signature; the session never answers this dialog for you.", it["id"], it["name"],
                            it["expires"], shown_join("\n", item_lines(it)))
    return "ask", lead + ("baton: the owner signs %s%s. Your click is the owner's signature; the session never answers this "
                   "dialog for you." % (" ".join(shlex.quote(a) for a in argv[2:]),
                                        " (%s, sha256 %s)" % (esc(kept[0]), kept[1]) if kept else ""))
