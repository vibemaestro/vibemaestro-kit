"""The command go."""
import os
import re
import shlex
import subprocess
import sys
import time

from baton_parts.domain.constants import (
    BAD_SCRIPT, FRESH_SECONDS, FUTURE_SLACK, KIND_INPUTS, KIT_INPUTS, OK, OWNER, UNKNOWN, USAGE)
from baton_parts.app.interrupt import RUN
from baton_parts.app.printing import now_iso, quoted, say, sha256, shown
from baton_parts.app import script as script_mod
from baton_parts.app.script import drop_userinfo, origin_note, place_of
from baton_parts.app.bound_values import bind_call, input_staleness
from baton_parts.app.phases import (
    allowed, binding_of, ensure_state, log_value, mode_state, plan_sha, print_problems, steering, unconfirmed_mode)
from baton_parts.app.claude import IN_TERMINAL, in_sandbox, no_dialog_here, session_id
from baton_parts.app.queue import queue_item
from baton_parts.app.grants import plan_text
from baton_parts.app.window import ROW_LINE, lowerable, row_cover
from baton_parts.app.commands import (
    copy_note, elsewhere_lines, needs_quoting, owner_commands, quoting_note, rehearsed, sandbox_handoff, script_and_args, signed,
    signed_run)

# Set by baton.py when it loads (by the copy loaded last): its handle, the names kept there that this module reads bare and the
# names of modules that load after this one.
B = None
Script = None
check_script = None
window_cover = None
entry_command = None


class Held:
    """A sink that keeps what it is given, for output printed later (the decision card comes before the rehearse output)."""

    def __init__(self):
        self.parts = []

    def write(self, text):
        self.parts.append(text)

    def flush(self):
        pass

    def text(self):
        return "".join(self.parts)


def mode_question(why_not=None):
    """The card lines of a mode nobody chose yet: ask the owner once. On the answer the session runs `mode` alone in its Bash
    call: the plugin's hook opens the owner's dialog and writes the record a mode change needs (owner_sets_mode), whatever the
    ask rules say; a mode call with no record (a `!` command, a wrapper, a script) is refused. why_not: why this session
    cannot open that dialog (no_dialog_here); the card then says where the owner answers."""
    cmd = "%s mode <answer>" % entry_command()
    old = unconfirmed_mode()
    ask = ("not chosen yet; the mode file says %s, unconfirmed: written by an older version): ask the owner once to confirm it"
           % old if old else "not chosen yet): ask the owner once which mode")
    how = ("not from this session (%s): the owner answers %s, where `%s` runs alone in its Bash call" % (why_not, IN_TERMINAL, cmd)
           if why_not else
           "on the owner's answer the session runs `%s` alone in its Bash call; the plugin's hook opens the owner's dialog" % cmd)
    return ["  Stop:     mode manual (%s; auto is recommended on a solo machine (help modes)" % ask, "  Mode:     " + how]


def decision_card(s, plan, stops, mode, chosen=True, question=None):
    """The lines a human decides from when a baton needs the owner: what, where, why, blast, undo, the stop, what was checked.
    Every plan line is on it, and control characters are escaped as in the log: a script cannot redraw the card."""
    n, f = len(plan), lambda key: log_value(s.field(key))
    lines = ["== OWNER DECISION: %s%s needs the owner's signature; nothing was signed, nothing ran"
             % (log_value(s.name), " (a kit of %s)" % log_value(s.from_kit.pid) if s.kit and s.from_kit.pid else ""),
             "  What:     %d write%s to %s" % (n, "" if n == 1 else "s", f("Targets") or "(no Targets)")]
    if s.kept is not None:                              # an owner signature binds the file the name resolves to, and its bytes
        lines.insert(1, "  Kept:     %s is %s, sha256 %s; %s%s"
                     % (s.word, log_value(s.real), s.sha, s.label(), origin_note(s.kept, s.data)))
        if s.kept.root:
            lines.insert(2, "  Root:     %s; origin %s" % (log_value(s.kept.root), log_value(origin_url(s.kept.root))))
    lines[-1:-1] = ["  %s" % log_value(ln) for ln in s.param_lines]      # every value uncut, one line each, before the plan
    lines += ["              %d. %s" % (i + 1, log_value(p)) for i, p in enumerate(plan)]
    lines += ["  Why:      %s" % f("Purpose"), "  Blast:    %s" % f("Blast"), "  Undo:     %s" % f("Undo")]
    if stops:
        lines.append("  Stop:     %s (a stop-list item: only the owner signs)" % ", ".join(stops))
    if s.value_why():
        lines.append("  Stop:     %s" % log_value(s.value_why()))
    if question:
        lines += question
    elif mode == "manual" and chosen:
        lines.append("  Stop:     mode manual: the owner signs every baton")
    lines.append("  Checked:  check ok; rehearse ok; plan matches Expect (%d of %d line%s); %d write%s"
                 % (n, n, "" if n == 1 else "s", n, "" if n == 1 else "s"))
    return lines


def origin_url(root):
    """The URL of the project's `origin`, without its userinfo; `(none)` without one."""
    try:
        r = subprocess.run(["git", "config", "--get", "remote.origin.url"], cwd=root, capture_output=True, text=True, timeout=10)
        return drop_userinfo(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else "(none)"
    except (OSError, subprocess.SubprocessError):
        return "(none)"


def staleness(mtime):
    """None when a file last modified at `mtime` was written for this call (FRESH_SECONDS), else why not."""
    age = time.time() - mtime
    if age > FRESH_SECONDS:
        return "was last written %d s ago, before this call (go runs a file written in the last %d s)" % (age, FRESH_SECONDS)
    if age < -FUTURE_SLACK:
        return "is dated %d s in the future" % -age
    return None


def stale_input(s, args):
    """(what, path, why, sha256, Purpose) of the file go would run from older bytes, else None: the script of a session baton,
    the input file of a kit baton in KIT_INPUTS or of a kind in KIND_INPUTS. Plugin files (kit:, kind:) are old by nature and
    exempt; install-file's source is often an existing file, so it is not looked at."""
    if not s.kit and s.kind is None and s.kept is None:        # a kept baton runs its pinned bytes: no 120 s gate
        why = staleness(s.mtime)
        return ("the script", s.path, why, s.sha, s.field("Purpose")) if why else None
    p, what = None, None
    flag = KIT_INPUTS.get(os.path.splitext(s.name)[0]) if s.kit and s.from_kit.pid is None else None   # sdlc's kits
    if flag and flag in args[:-1]:
        p, what = args[args.index(flag) + 1], "the %s file" % flag
    elif s.kind in KIND_INPUTS and len(args) > KIND_INPUTS[s.kind]:
        p, what = args[KIND_INPUTS[s.kind]], "the input file"
    if p is not None:
        try:
            with open(p, "rb") as f:
                data, mtime = f.read(), os.fstat(f.fileno()).st_mtime
        except OSError:
            return None                                 # the baton's own rehearse names a file it cannot read
        why = staleness(mtime)
        return (what, p, why, sha256(data), None) if why else None
    return None


def go_command(by, path, args):
    words = " ".join(shlex.quote(a) for a in (["--"] if path.startswith("-") else []) + [path] + args)
    return "%s go %s--reuse %s" % (entry_command(), "--by coordinator-auto " if by else "", words)


def cmd_go(rest):
    """rehearse, sign --by coordinator-auto and run in one process: the same functions in turn, so the same checks. A baton the
    session may not sign stops after rehearse with the owner's decision card and exit 8; `go` never signs as owner. When every
    step holds it prints one line; a failing step prints its whole output."""
    usage = ("usage: baton.py go [--by coordinator-auto | --queue | --row <plan line> [--checkout <dir>]] [--reuse] <script|-> "
             "[args...]  (- reads the script from stdin; %s--queue leaves a run that needs the owner in the queue for them; --row runs a baton a row "
             "of the owner's plan approval declares)" % ("" if in_sandbox() else "the owner signs with `sign --by owner`; "))
    by = reuse = queue = False
    row = planned = rowline = None
    if rest and rest[0].split("=")[0] == "--grant":
        raise B.Stop(USAGE, "%s: go --grant: the plan grants were removed; a run the session may not sign stops for the owner", usage)
    if rest and rest[0].split("=")[0] == "--row":       # a run a row of the owner's plan approval may cover
        m = ROW_LINE.match(rest[1]) if rest[0] == "--row" and len(rest) > 1 else None
        if not m:
            raise B.Stop(USAGE, "%s: go --row takes a plan line [<owner/repo>:]kb/plans/<file>.md#<row>, then the baton", usage)
        if in_sandbox():
            raise B.Stop(USAGE, "go --row in a sandbox session: a plan's runs are the coordinator's, on the owner's machine")
        row, rest = m.groups(), rest[2:]
        if rest and rest[0] == "--checkout":            # a project: baton of a checkout other than the signing directory
            if len(rest) < 2 or rest[1].startswith("-") or not os.path.isdir(rest[1]):
                raise B.Stop(USAGE, "%s: --checkout takes a directory, a checkout of the row's repository", usage)
            script_mod.ROW_CHECKOUT, rest = os.path.realpath(rest[1]), rest[2:]
        if rest and (rest[0] in ("--by", "--queue") or rest[0].startswith("--by=")):
            raise B.Stop(USAGE, "%s: --row goes first and alone (then --reuse); never with --by or --queue", usage)
    if rest and rest[0] == "--queue":                   # a run that needs the owner waits in the queue, not in a dialog
        if in_sandbox():
            raise B.Stop(USAGE, "go --queue in a sandbox session: the owner never signs there, so nothing is queued")
        if not session_id():
            raise B.Stop(USAGE, "go --queue needs a Claude Code session (CLAUDE_CODE_SESSION_ID): the item names the session that "
                              "queued it")
        queue, rest = True, rest[1:]
        if rest and (rest[0] == "--by" or rest[0].startswith("--by=")):
            raise B.Stop(USAGE, "%s: --queue waits for the owner; it never goes with --by", usage)
    if rest and (rest[0] == "--by" or rest[0].startswith("--by=")):
        if rest[0] != "--by" or len(rest) < 2 or rest[1] != "coordinator-auto":
            raise B.Stop(USAGE, "%s: go signs only as coordinator-auto", usage)
        by, rest = True, rest[2:]
    if rest and rest[0].split("=")[0] == "--row":
        raise B.Stop(USAGE, "%s: --row goes first and alone (then --reuse); never with --by or --queue", usage)
    if rest and rest[0].split("=")[0] == "--checkout":
        raise B.Stop(USAGE, "%s: --checkout goes once, right after --row <plan line>", usage)
    if rest and rest[0] == "--reuse":
        reuse, rest = True, rest[1:]
    if rest and rest[0].startswith("-") and rest[0] not in ("--", "-"):
        raise B.Stop(USAGE, "%s (--by, --queue or --row once, first; then --reuse once; no other option: the seal is go's own "
                          "rehearse)", usage)
    path, args = script_and_args(rest, usage)
    if row is not None and (path == "-" or place_of(path) not in ("kit", "project")):
        raise B.Stop(USAGE, "go --row runs a kit: or project: baton that a row declares, never a user: baton, a session file or a "
                          "kind:")
    if script_mod.ROW_CHECKOUT and place_of(path) != "project":
        raise B.Stop(USAGE, "go --row --checkout reads a project: baton from that checkout; %s is not one", path)
    call = list(args)                                   # as given: run --queued binds them again
    if path == "-" and reuse:
        raise B.Stop(USAGE, "%s (--reuse runs a file again; a script from stdin is fresh by construction)", usage)
    step, held = "check", Held()
    try:
        if path == "-":
            path = B.stdin_script()
        s = Script(path)
        stale = None if reuse else stale_input(s, args)
        if stale:
            what, p, why, sha, purpose = stale
            say("go: refused, nothing ran: %s %s %s.", what, p, why)
            say("  sha256 %s%s", sha, "; Purpose: %s" % log_value(purpose) if purpose is not None else "")
            say("  A Write of it in this response that did not land leaves these older bytes: write a fresh path, then go.")
            say("  To run these very bytes again, after reading the sha256 and Purpose above: %s", go_command(by, path, args))
            return BAD_SCRIPT
        B.need_bash()
        probs = check_script(s)
        if probs:
            print_problems(s, probs)
            raise B.Stop(BAD_SCRIPT, "check failed: fix the script, then check again")
        copy_note(s, "go")
        if queue and "secrets" in s.stops()[0]:         # a secret is given only to a run or go --row phase: a queued run never gets one
            raise B.Stop(USAGE, "go --queue: %s declares Stops: secrets, and a secret is given only to a run or go --row phase, so "
                              "a queued run can never hold one; run it with go (the owner's dialog) or go --row", s.name)
        args = bind_call(s, args)                     # Params: every value checked, file values copied, before anything runs
        stale = None if reuse else input_staleness(s)
        if stale:
            key, p, why, sha = stale
            say("go: refused, nothing ran: the input file of %s, %s, %s.", key, quoted(p), why)
            say("  sha256 %s", sha)
            say("  An input file is written for this call: write it again, then go.")
            say("  To run with these very bytes again, after reading the sha256 above: %s", go_command(by, path, args))
            return BAD_SCRIPT
        say("go: check ok", out=held)                      # held: printed only when a step fails; else the run log keeps it
        step = "rehearse"
        try:
            plan, reasons, seal = rehearsed(s, args, held)
        except BaseException:
            sys.stdout.write(held.text())                # an interrupt keeps what the rehearse printed so far
            raise
        if seal is None:
            sys.stdout.write(held.text())
            if all(r.startswith("plan line") or "PLAN-COUNT" in r for r in reasons):
                step = "plan-vs-Expect"
                if all("outside the declared Targets" in r for r in reasons):
                    step = "plan-vs-Targets"
            say("go: stopped at %s (exit %d): %s", step, BAD_SCRIPT, "; ".join(reasons))
            return BAD_SCRIPT
        stops, _u = s.stops()
        mode, chosen = mode_state()
        why = allowed("coordinator-auto", mode, stops, s.value_why())
        win, wwhy = (window_cover(s, stops, args) if why and not queue and row is None and lowerable("coordinator-auto", mode, stops, s)
                     else (None, None))
        why = None if win else why
        if queue and not why:
            raise B.Stop(USAGE, "go --queue: %s needs no owner here (mode %s, Stops none): go without --queue runs it", s.name, mode)
        if row is not None and (why or script_mod.ROW_CHECKOUT):   # where go would stop for the owner, the owner's approval may
            # cover it; a baton read from --checkout runs only under the row, never as a plain go of another place
            rwhy = B.main_proof()                    # a row serves the main session's own call, never a subagent's or a wrapped one
            planned, rwhy = (None, rwhy) if rwhy else row_cover(row, s)
            if planned is None:
                why = why or "a baton read from --checkout runs only under the row"
                rowline = shown("go --row: not covered by the owner's plan approval: %s", rwhy)
                B.log_event(ensure_state(), event="go", result="not-covered", name=s.name, script=s.sha[:12], args=args,
                          dir=os.path.realpath(os.getcwd()), mode=mode, output="%s:%s#%s" % (row[0] or "-", row[1], row[2]),
                          baton=s.baton_id())
            else:
                why = None
        if why:
            d = ensure_state()
            stamp = "%s-%d" % (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), os.getpid())
            detail = os.path.join(d, "runs", "%s-%s-owner.log" % (stamp, os.path.splitext(s.name)[0]))
            fd = os.open(detail, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8", errors="backslashreplace") as f:
                f.write(held.text())
            manual = not stops and not s.value_why() and place_of(path) is None   # a session script held only by mode manual
            if (stops or manual) and in_sandbox():      # only the owner signs it, never in a pod: pack may keep these bytes
                B.log_event(d, event="go", result="owner", name=s.name, script=s.sha[:12], args=args,
                          dir=os.path.realpath(os.getcwd()), mode=mode, baton=s.baton_id())
            asks = mode == "manual" and not chosen and not s.call_stops()     # a Stops: none baton waits on the mode question
            why_not = None if in_sandbox() else no_dialog_here()   # a pod has its own hand-off below
            question = mode_question(None if queue else why_not) if asks and not in_sandbox() else None   # a pod has no owner to ask
            card = decision_card(s, plan, s.call_stops(), mode, chosen or asks, question)
            if in_sandbox():                            # nobody in a pod sets the mode
                why = why.replace(" (`baton mode` shows it; the owner sets it)", "")
            if queue and not needs_quoting(s, args):
                word = path if re.match(r"(?:kit|kind|project|user):", path) else os.path.abspath(path)
                it = queue_item(s, word, call, args, plan, s.call_stops(), mode, card, detail)
                say("go: queued %s — %s: %d write%s; the owner signs it through the owner's dialog, %s, "
                    "before %s (/vibemaestro-sdlc:owner-sign); wait: %s log --wait-queued %s; then: %s run --queued %s", it["id"], s.name,
                    len(plan), "" if len(plan) == 1 else "s", "%s (not this session: %s)" % (IN_TERMINAL, why_not) if why_not
                    else "in this session or another", it["expires"], entry_command(), it["id"], entry_command(), it["id"])
                return OK
            for ln in card:
                say("%s", ln)
            if wwhy:                                    # a live window of this session's brain that does not cover it
                say("%s", shown("window: not lowered: %s", wwhy))
            say("detail: %s (check and rehearse output)", detail)
            sign_cmd, run_cmd = owner_commands(path, args, seal)
            say("script: %s", s.real)
            if needs_quoting(s, args):                  # the guard asks only for a literal command: not widened for a value
                say("on the owner's go: %s", quoting_note(needs_quoting(s, args)))
                if rowline:
                    say("%s", rowline)
                say("go: stopped after rehearse (exit %d, waiting for the owner): %s", OWNER, why)
                return OWNER
            if in_sandbox():                            # a pod has no owner: the guard refuses its sign, so no sign line
                if s.value_why() and not stops and place_of(path) is None:
                    # the coordinator cannot run a pod's file, and pack keeps one only for a declared stop: the header says it
                    say("in a sandbox pod nobody signs as the owner: declare `# Stops: security-boundary`%s in %s (%s), write "
                        "it to a fresh path and go again; that stop hands it to the coordinator",
                        "" if s.params is not None else " and a `# Params:` header (only such a script can be kept)",
                        os.path.abspath(path), "a value names a file with other hard links, which may be a Claude Code "
                        "settings file" if s.value_stop[2] == "linked" else "a value names a Claude Code settings %s" % s.value_stop[2])
                else:
                    for ln in sandbox_handoff(path, args, seal, stops, s.params is not None):
                        say("%s", ln)
            elif script_mod.ROW_CHECKOUT:               # sign and run read project: here: go from the checkout, whose card names
                say("the owner's dialog, from %s: %s go --reuse %s", shlex.quote(script_mod.ROW_CHECKOUT), entry_command(),
                    " ".join(shlex.quote(a) for a in [s.word] + call))      # the owner's steps there, a dialog or not
            elif why_not:                               # the guard refuses its sign here: print where it works instead
                for ln in elsewhere_lines(path, call, s.call_stops(), why_not):
                    say("%s", ln)
            else:
                say("on the owner's go: %s", sign_cmd)
                say("then:              %s", run_cmd)
            if rowline:
                say("%s", rowline)
            say("go: stopped after rehearse (exit %d, waiting for the owner): %s", OWNER, why)
            return OWNER
        say("go: rehearse ok", out=held)
        say("go: plan-vs-Expect ok (%d of %d line%s)", len(plan), len(plan), "" if len(plan) == 1 else "s", out=held)
        say("go: seal %s", seal, out=held)
        if reuse:
            B.log_event(ensure_state(), event="go", result="reuse", name=s.name, script=s.sha[:12], args=args,
                      dir=os.path.realpath(os.getcwd()), mode=mode, baton=s.baton_id())
        step, sheld = "sign", Held()
        if planned is not None:                         # a run touch of the owner's approval: a signature in this process only
            g, r, t, _key, n = planned
            cwd, env = os.path.realpath(os.getcwd()), steering()
            rec = {"v": 2, "binding": binding_of(s.bind_sha, args, cwd, env, s.inputs), "script_path": s.real,
                   "script_sha256": s.sha, "args": args, "cwd": cwd, "env": env, "plan_sha256": plan_sha(plan), "plan": plan,
                   "stops": s.call_stops(), "signed_by": "plan:%s/%s/%d" % (g["id"], r["row"], n), "approval": g["id"],
                   "mode": mode, "time": now_iso()}
            if s.inputs is not None:
                rec["inputs"] = s.inputs
            B.log_event(ensure_state(), event="sign", result="signed", name=s.name, script=s.sha[:12], binding=rec["binding"][:12],
                      args=args, dir=cwd, signed_by=rec["signed_by"], mode=mode, baton=s.baton_id())
            say("go: signed %s: run %d of %d of %s under row %s of %s, approval %s", rec["signed_by"], n, t.get("runs") or 1,
                s.word, r["row"], plan_text(r["plan"]), g["id"], out=held)
            planned = (row, rec)
        else:
            try:
                rc = signed("coordinator-auto", seal, path, args, sheld)
            except BaseException:
                sys.stdout.write(sheld.text())
                raise
            if rc != OK:
                sys.stdout.write(sheld.text())
                say("go: stopped at sign (exit %d): the rehearse at signing failed", rc)
                return rc
            held.write(sheld.text())
            say("go: sign ok", out=held)
        step, rheld = "run", Held()
        try:
            rc, result, _line, out_path = signed_run(path, args, quiet=rheld, preamble=held, planned=planned)
        except B.Stop:
            sys.stdout.write(rheld.text())
            withdraw()
            raise
        except BaseException:
            sys.stdout.write(rheld.text())
            raise
        if rc != OK or result != "ok":
            sys.stdout.write(rheld.text())
            say("full output: %s", out_path)
            at_check = result == "postcheck-failed" or (result in ("interrupted", "error") and RUN.get("phase") == "postcheck")
            say("go: stopped at %s (exit %d): %s", "post-check" if at_check else "run", rc, result)
            return rc if rc != OK else UNKNOWN
        step = "log"
        tail = " — " + planned[1]["signed_by"] if planned else " — window " + win["id"] if win else ""
        if s.kept is None:
            say("go: ok — %d write%s — %s%s", len(plan), "" if len(plan) == 1 else "s", out_path, tail)
        else:                                           # go holds the sign line back: its one line carries the label
            say("go: ok — %d write%s — %s — %s %s%s", len(plan), "" if len(plan) == 1 else "s", out_path, s.word, s.label(), tail)
        return OK
    except B.Stop as e:
        say("go: stopped at %s (exit %d): %s", step, e.rc, e.text)
        raise
    except BaseException as e:
        say("go: stopped at %s: %s", step, type(e).__name__)
        if step in ("sign", "run"):                     # an interrupt between the signature and the run's own guard
            withdraw()
        raise


def withdraw():
    """A signature go made that its run refused before using it: removed (and logged), so a later plain `run`, which the
    permission rules allow, cannot use a signature the session no longer looks at."""
    d, sig, common, text = RUN.get("signed") or (None, None, None, None)
    if RUN["consumed"] or not sig:
        return
    try:
        with open(sig, encoding="utf-8") as f:
            if f.read() != text:                         # not the record go wrote (another signer replaced it): leave it
                return
        os.unlink(sig)
        B.log_event(d, event="sign", result="withdrawn", **common)
        say("go: the signature it made was withdrawn (nothing ran)")
    except OSError:
        pass
