"""The commands check, rehearse, sign and run."""
import glob
import json
import os
import re
import shlex
import signal
import stat
import subprocess
import sys
import tempfile
import time

from baton_parts.domain.constants import (
    BAD_SCRIPT, KEPT_MAX, KEPT_NAME_MAX, KIT_RE, OK, QUEUE_ID, REFUSED, SIGNERS, UNDONE, UNKNOWN, USAGE)
from baton_parts.app.interrupt import Interrupted, RUN
from baton_parts.app.printing import esc, now_iso, quoted, say, sha256, shown, shown_join
from baton_parts.app.script import NEVER_RAN, kept_records, pin_state, place_of, project_root
from baton_parts.app.bound_values import bind_call
from baton_parts.app.phases import (
    allowed, binding_of, ensure_state, keep_plan, load_json, owner_merge, plan_sha, print_problems, read_mode, rehearse, run_phase, seal_of,
    state_dir, steering, trash_program, verdict_ok, why_unsigned)
from baton_parts.app.claude import BINDING_WORD, IN_TERMINAL, MERGE_DESCRIPTION, SAFE_WORD, in_sandbox, session_id, typed
from baton_parts.app.dialog import owner_signs
from baton_parts.app.queue import load_item, queue_dir, queue_why, queued_call, signed_queued, voided
from baton_parts.app.grants import signed_grant
from baton_parts.app.window import row_cover, take_run

# Set by baton.py when it loads (by the copy loaded last): its handle, the names kept there that this module reads bare and the
# names of modules that load after this one.
B = None
Script = None
check_script = None
header_summary = None
kit_names = None
COPY_NAME = None
Held = None
entry_command = None


def checked(path, pin=True):
    """The script at path once it passes check; otherwise its problems are printed and Stop(BAD_SCRIPT) is raised. pin=False
    (check alone) reads a project: or user: baton whether or not it is pinned: check never runs it."""
    s = Script(path, pin)
    B.need_bash()
    probs = check_script(s)
    if probs:
        print_problems(s, probs)
        raise B.Stop(BAD_SCRIPT, "check failed: fix the script, then check again")
    return s


def copy_note(s, who):
    """Print a warning line when a session script has the bytes, or the whole Purpose line, of a kept baton (project: or user:)
    that runs here (pinned): a copy of a kept baton is evolved in place, never run as a fork. A bytes match names its baton before
    a Purpose match; a Purpose the plugin ships (a kit, any kind or the skeleton: `new` copies it) matches nothing. Never a refusal."""
    if s.kit or s.kind is not None or s.kept is not None:
        return

    def read(path):
        try:
            data = B.read_capped(path, KEPT_MAX)[0]
        except (OSError, ValueError):
            return None, None
        return data, B.parse_header(data.decode("utf-8", "replace").split("\n"))[0].get("Purpose", (0, ""))[1].strip()
    purpose, kept = s.field("Purpose").strip(), []
    shipped = {read(f)[1] for f in [B.TEMPLATE] + sorted(glob.glob(os.path.join(B.KINDS_DIR, "*.sh")))}
    for prefix, name, path in B.catalogue_files()[0]:
        data, p = read(path)
        if data is None:
            continue
        if prefix not in ("project", "user"):
            shipped.add(p)
        elif pin_state(prefix, kept_records("user" if prefix == "user" else project_root()[1], name), sha256(data))[0]:
            kept.append((sha256(data) != s.sha, prefix, name, p))
    for other_bytes, prefix, name, p in sorted(kept):
        if not other_bytes or purpose and purpose == p and p not in shipped:
            say("%s: warning: %s has the %s of the kept baton %s:%s: run that one with arguments, or, to evolve it, pack these "
                "bytes as %s:%s once they ran ok, never under another name", who, s.path, "Purpose" if other_bytes else "bytes",
                prefix, name, prefix, name)
            return


def cmd_check(rest):
    if len(rest) != 1:
        raise B.Stop(USAGE, "usage: baton.py check <script>")
    s = checked(rest[0], pin=False)
    copy_note(s, "check")
    if s.kept is not None and not s.kept.pinned and not s.kept.retired:
        s.kept.reviewed(s.data)
    say("check ok: %s (sha256 %s)%s", s.path, s.sha[:12], "; %s, %s" % (
        "pinned" if s.kept.pinned else "not pinned on this machine, callable as reviewed" if s.kept.review else
        "these bytes were retired: it cannot be called" if s.kept.retired else
        "not pinned on this machine: it cannot be called", s.label()) if s.kept is not None else "")
    return OK


def script_and_args(rest, usage):
    if rest and rest[0] == "--":
        rest = rest[1:]
    if not rest:
        raise B.Stop(USAGE, "%s", usage)
    return rest[0], list(rest[1:])


def rehearsed(s, args, out):
    """The body of `rehearse` once check passed: the header, the rehearse phase, the plan against Expect, the seal; all to `out`.
    (plan, reasons, seal): seal is None when the rehearse failed."""
    header_summary(s, out)
    good, plan, reasons = rehearse(s, args, [out])
    if not good:
        for r in reasons:
            say("FAIL %s", r, out=out)
        say("rehearse FAILED: fix the script or its Expect, then rehearse again", out=out)
        return plan, reasons, None
    cwd, env = os.path.realpath(os.getcwd()), steering()
    seal = seal_of(binding_of(s.bind_sha, args, cwd, env, s.inputs), plan)
    if owner_merge(s.real) or "irreversible-delete" in s.stops()[0]:    # the owner's dialog shows it: the hook reads it back by the seal
        keep_plan(seal, plan)
    say("seal %s (binding of script sha256 %s, %d argument%s, directory %s and environment; then the plan)", seal, s.sha[:12],
        len(args), "" if len(args) == 1 else "s", cwd, out=out)
    return plan, reasons, seal


def owner_commands(path, args, seal):
    # a file by its absolute path: the owner's guard asks only for that shape (owner_shape)
    path = path if re.match(r"(?:kit|kind|project|user):", path) else typed(os.path.abspath(path))
    words = " ".join(shlex.quote(a) for a in [path] + args)
    return "%s sign --by owner --seal %s %s" % (entry_command(), seal, words), "%s run %s" % (entry_command(), words)


def elsewhere_lines(path, call, stops, why):
    """The lines after the decision card where this session cannot open the owner's dialog (why): where the owner signs and
    how the run gets there (call: the arguments as given), never the sign command the guard refuses here. Both go lines carry
    --reuse, since the bytes the card shows are run later than the 120 s a fresh file has, and the other session gets the
    directory, which the binding holds."""
    word = path if re.match(r"(?:kit|kind|project|user):", path) else typed(os.path.abspath(path))
    words = " ".join(shlex.quote(a) for a in [word] + call)
    lines = ["not here:          %s; the owner signs %s" % (why, IN_TERMINAL)]
    if session_id() and "secrets" not in stops:          # go --queue needs a session and never takes a secrets run
        lines += ["queue here:        %s go --queue --reuse %s" % (entry_command(), words),
                  "the owner there:   /vibemaestro-sdlc:owner-sign",
                  "then here:         %s run --queued <id>" % entry_command()]
    return lines + ["or there, from %s: %s go --reuse %s" % (shlex.quote(os.getcwd()), entry_command(), words)]


def sandbox_handoff(path, args, seal, stops, params):
    """The lines a pod session reads after the decision card in place of the owner's sign and run commands: nobody in a pod
    signs as the owner (its guard refuses it), so the call goes to the coordinator, under a name its machine can run. A session
    script is kept as `project:<name>` and carried by the PR, whether its stop is a stop-list item or only mode manual (with
    `Stops: none`: then it never ran, and the coordinator's `go` is its first run); `pack` keeps only a baton that declares
    Params, and a script given them changes its bytes, args and seal, so one without them is sent back to `go` first. A kit, a
    kind or a kept baton has nothing to pack: only the call is handed over. The seal is of the file as it stands here: the
    coordinator's own `go` on the kept baton shows the one it signs."""
    call = lambda name, note="": "tell the coordinator the call: name %s, args %s, seal %s%s" % (
        name, " ".join(shlex.quote(a) for a in args) or "(none)", seal, note)
    lines = ["in a sandbox pod nobody signs as the owner: hand the call to the coordinator"]
    if place_of(path) is None:
        if not params:
            return ["in a sandbox pod nobody signs as the owner, and this script cannot be handed over yet: add a `# Params:` "
                    "header (the script reads its values from it), then `go` on it again with key=value args; that `go` prints "
                    "the hand-off"]
        name = os.path.splitext(os.path.basename(path))[0]
        name = (name if KIT_RE.match(name) and len(name) <= KEPT_NAME_MAX and name not in kit_names() and
                not COPY_NAME.search(name) else "<name>")       # a name pack refuses is no call: the session picks one
        return lines + ["  1. keep it: %s pack %s project:%s" % (entry_command(), shlex.quote(os.path.abspath(path)), name),
                        "  2. commit .vibemaestro/batons/%s.sh on your branch and open the PR" % name,
                        "  3. " + call("project:" + name, " (of this copy)" if stops else " (of this copy; %s)" % NEVER_RAN)]
    return lines + ["  " + call(path)]


def needs_quoting(s, args):
    """The first value of a baton with Params that the owner's literal sign command cannot carry as typed (it needs shell
    quoting, or is not printable ASCII), else None. The guard asks only for a literal command, and is not widened for values:
    such a value goes through an input file."""
    if s.params is None:
        return None
    return next((a for a in args if not (re.match(r"[\x20-\x7e]+\Z", a) and SAFE_WORD.match(a))), None)


def quoting_note(word):
    return ("no owner command: the value %s needs quoting, which the owner's dialog cannot show as typed; pass that text "
            "through an input file (an input parameter), then go again" % quoted(word))


def cmd_rehearse(rest):
    path, args = script_and_args(rest, "usage: baton.py rehearse <script> [args...]")
    s = checked(path)
    args = bind_call(s, args)
    _plan, _r, seal = rehearsed(s, args, sys.stdout)
    if seal is None:
        return BAD_SCRIPT
    if s.value_why():
        say("rehearse: %s", s.value_why())
    if needs_quoting(s, args):
        say("rehearse ok. %s", quoting_note(needs_quoting(s, args)))
        return OK
    if in_sandbox():                                    # a pod has no owner: its guard refuses the sign, so no sign line
        say("rehearse ok. In a sandbox pod nobody signs as the owner: when this call needs the owner, go on it hands it to "
            "the coordinator")
        return OK
    say("rehearse ok. After the owner's go: %s", owner_commands(path, args, seal)[0])
    if owner_merge(s.real):
        say("with the description: %s", MERGE_DESCRIPTION)
    return OK


def cmd_sign(rest):
    seal, usage = None, "usage: baton.py sign --by owner|coordinator-auto --seal <seal> <script> [args...]"
    # One spelling only: `--by <signer>` first, once, two words. The owner's permission rules match the command text, so an
    # allow on `sign --by coordinator-auto` must not admit `sign --by coordinator-auto --by owner` (or `--by=owner`) as owner.
    if len(rest) < 2 or rest[0] != "--by" or rest[1] not in SIGNERS:
        raise B.Stop(USAGE, "%s (--by <signer> comes first, once: who approves is never a default)", usage)
    asked = list(rest)                                  # the words after `sign`, as the owner's dialog showed them
    if rest[2:3] == ["--queued"]:                       # a queued item: the owner only, and nothing after its id
        if rest[1] != "owner" or len(rest) != 4 or not QUEUE_ID.match(rest[3]):
            raise B.Stop(USAGE, "usage: baton.py sign --by owner --queued <id>  (only the owner signs a queued item; nothing follows the id)")
        return signed_queued(rest[3], owner_signs(asked))
    if rest[2:3] == ["--void"]:                         # a signature voided or a queued item withdrawn: the owner only, nothing after
        if rest[1] != "owner" or len(rest) != 4 or not (QUEUE_ID.match(rest[3]) or BINDING_WORD.match(rest[3])):
            raise B.Stop(USAGE, "usage: baton.py sign --by owner --void <id or binding>  (only the owner voids; a queued item's 16-hex "
                              "id or a signature's 64-hex binding; nothing follows it)")
        return voided(rest[3], owner_signs(asked))
    if rest[2:3] and rest[2].split("=")[0] == "--grant":
        raise B.Stop(USAGE, "sign --grant: the plan grants were removed; the owner signs a plan's trust-layer touches with --approve")
    if rest[2:3] == ["--approve"]:                      # a plan approval: the owner only, one absolute spec path after it
        if rest[1] != "owner" or len(rest) != 4 or not os.path.isabs(rest[3]):
            raise B.Stop(USAGE, "usage: baton.py sign --by owner --approve <absolute path of the approval spec>  (only the owner signs "
                              "an approval; nothing follows the path)")
        return signed_grant(rest[3], owner_signs(asked))
    if rest[2:3] and rest[2].split("=")[0] == "--charter":
        raise B.Stop(USAGE, "sign --charter: charters were removed; the owner signs a plan's touches with sign --by owner --approve")
    by, rest = rest[1], rest[2:]
    while rest and rest[0].startswith("--") and rest[0] != "--":
        if rest[0] == "--seal" and len(rest) > 1 and seal is None:
            seal, rest = rest[1], rest[2:]
        elif rest[0].startswith("--seal=") and seal is None:
            seal, rest = rest[0][len("--seal="):], rest[1:]
        else:
            raise B.Stop(USAGE, "%s (--by once, first; --seal once)", usage)
    if not seal:
        raise B.Stop(USAGE, "%s (--seal is the one rehearse printed: the signature names what was shown)", usage)
    path, args = script_and_args(rest, usage)
    # before the script is read or rehearsed: any refusal after it still finds the record used up. Only a usage error comes
    # before it, and the guard writes no record for a command that has one (owner_shape)
    dialog = owner_signs(asked) if by == "owner" else None
    return signed(by, seal, path, args, sys.stdout, dialog)


def signed(by, seal, path, args, out, dialog=None):
    """The body of `sign` once its options are read: check, mode policy, rehearse, the seal shown, then the signature record.
    dialog: the id of the owner's dialog record cmd_sign used up (an owner signature is record version 2 and names it)."""
    s = checked(path)
    d = ensure_state()
    args = bind_call(s, args)
    mode, cwd, env = read_mode(), os.path.realpath(os.getcwd()), steering()
    binding = binding_of(s.bind_sha, args, cwd, env, s.inputs)
    stops, _u = s.stops()
    why = allowed(by, mode, stops, s.value_why())
    common = dict(name=s.name, script=s.sha[:12], binding=binding[:12], args=args, dir=cwd,
                  signed_by=by, mode=mode, baton=s.baton_id())
    if why is None and by == "owner" and not dialog:
        why = "an owner signature needs the owner's dialog (cmd_sign)"
    if why is None and by == "owner" and s.kept is not None and RUN.get("asked_kept") != (s.real, s.sha):
        why = ("the owner's dialog named %s at sha256 %s; %s now resolves to %s at sha256 %s: rehearse, show it and have it "
               "signed again" % (tuple(esc(str(x)) for x in RUN.get("asked_kept") or ("(none)", "(none)"))
                                 + (s.word, esc(s.real), s.sha)))
    if why:
        B.log_event(d, event="sign", result="refused", **common)
        raise B.Stop(REFUSED, "sign refused: %s", why)
    header_summary(s, out)
    good, plan, reasons = rehearse(s, args, [out])
    if not good:
        for r in reasons:
            say("FAIL %s", r, out=out)
        B.log_event(d, event="sign", result="rehearse-failed", **common)
        say("sign: rehearse FAILED, nothing signed", out=out)
        return BAD_SCRIPT
    if seal_of(binding, plan) != seal:
        B.log_event(d, event="sign", result="refused", **common)
        raise B.Stop(REFUSED, "sign refused: the seal now is %s, not the %s that was shown; the script, its arguments, its "
                            "directory, its environment or its plan changed: rehearse and show it again", seal_of(binding, plan), seal)
    rec = {"v": 2 if dialog else 1, "binding": binding, "script_path": s.real, "script_sha256": s.sha, "args": args, "cwd": cwd,
           "env": env, "plan_sha256": plan_sha(plan), "plan": plan, "stops": s.call_stops(), "signed_by": by, "mode": mode, "time": now_iso()}
    if dialog:
        rec["dialog"] = dialog
    if s.inputs is not None:
        rec["inputs"] = s.inputs
    text = json.dumps(rec, indent=1, sort_keys=True) + "\n"
    RUN["signed"] = (d, os.path.join(d, "signatures", binding + ".json"), common, text)    # before the write: go may withdraw it
    B.write_private(RUN["signed"][1], text)
    B.log_event(d, event="sign", result="signed", **common)
    say("signed %s by %s (mode %s): binding %s, %d planned write%s; one run, from %s%s", s.name, by, mode, binding[:12], len(plan),
        "" if len(plan) == 1 else "s", cwd, shown("; %s %s sha256 %s, %s", s.word, s.real, s.sha, s.label()) if s.kept is not None
        else "", out=out)
    return OK


def postchecked(s, args, sinks):
    """The post-check phase, read again after each wait while it fails (it cannot write: write() refuses in that phase)."""
    waits = B.postcheck_waits(sinks)
    for k in range(len(waits) + 1):
        rc, lines, _w = run_phase(s, args, "postcheck", sinks)
        if rc == 0 and verdict_ok(lines, "postcheck"):
            return True
        if k < len(waits):
            try:                                          # the line too: a signal right after it is still in the wait
                for out in sinks:
                    say("== post-check attempt %d of %d failed; reading again in %g s", k + 1, len(waits) + 1, waits[k], out=out)
                time.sleep(waits[k])
            except (KeyboardInterrupt, Interrupted):           # the failure is known: undo, rather than "state unknown"
                for out in sinks:
                    say("== interrupted while waiting to read again: the post-check stands as failed", out=out)
                return False
    return False


def cmd_run(rest):
    """One line when the run holds, like go: the run log keeps the whole output; any other outcome prints it all."""
    queued = None
    if rest[:1] == ["--queued"]:
        if len(rest) != 2 or not QUEUE_ID.match(rest[1]):
            raise B.Stop(USAGE, "usage: baton.py run --queued <id>")
        path, args, queued = queued_call(rest[1])
    else:
        path, args = script_and_args(rest, "usage: baton.py run <script> [args...] | run --queued <id>")
    held = Held()
    try:
        rc, result, _line, out_path = signed_run(path, args, quiet=held, queued=queued)
    except BaseException:
        sys.stdout.write(held.text())
        raise
    if rc == OK and result == "ok":
        n = RUN.get("writes", 0)
        say("run: ok — %d write%s — %s%s", n, "" if n == 1 else "s", out_path, moved_note())
        return OK
    sys.stdout.write(held.text())
    say("full output: %s", out_path)
    return rc


# A run phase that exits UNANSWERED_RC with the last line UNANSWERED_LINE: its ask of the owner got no answer in time, nothing written.
UNANSWERED_RC, UNANSWERED_LINE, REARM_MAX = 75, "VERDICT run unanswered", 3


def given_back(d, s, rec, spent):
    """After an unanswered run phase whose undo passed: the owner's record this run spent from signatures/ (spent: its path in
    used/, None for any other signature) linked back to signatures/<binding>.json, never over a record there, for a kit: baton
    whose header declares Stops: secrets, at most REARM_MAX times per owner dialog. (k, None) when it is back, k counting the
    records of that dialog in used/ (one per run of the signature, this one included); (None, why) when it stays spent."""
    if spent is None or rec.get("signed_by") != "owner" or not s.kit or "secrets" not in s.stops()[0]:
        return None, "only the owner's signature from signatures/ of a kit: baton whose Stops declares secrets comes back"
    used, back = os.path.dirname(spent), os.path.join(d, "signatures", rec["binding"] + ".json")

    def record(p):                                      # a regular file's JSON, else None: a FIFO would block the run here
        try:
            return load_json(p) if stat.S_ISREG(os.lstat(p).st_mode) else None
        except (OSError, RecursionError):
            return None

    def of_dialog(n):
        r = record(os.path.join(used, n)) if n.endswith("-%s.json" % rec["binding"]) else None
        return isinstance(r, dict) and r.get("dialog") == rec["dialog"]
    try:
        if record(spent) != rec:
            return None, "the spent record is not the one this run checked"
        k = len([n for n in os.listdir(used) if of_dialog(n)])
        if k > REARM_MAX:
            return None, "it came back %d times already: have the call signed again" % REARM_MAX
        os.link(spent, back)                            # fails on a record there: the call was signed again meanwhile
    except OSError as e:
        return None, "it cannot go back to %s (%s)" % (back, e.strerror or e)
    return k, None


def signed_run(path, args, quiet=None, preamble=None, queued=None, planned=None):
    """The body of `run`: (exit code, result, the log line it wrote, the run log's path). The result is the log line's: ok,
    run-failed, run-diverged, postcheck-failed, interrupted, error, or `unanswered <k>/3` when given_back gave the owner's
    signature back (exit UNDONE); a refusal raises Stop(REFUSED). With `quiet` (go), the
    output goes to that sink and the run log instead of stdout, and the run log starts with `preamble` (a Held of go's earlier steps).
    queued: (path, item) of a signed queued item (queued_call): its signature, not one of signatures/, and it moves to queue/used/.
    planned: (plan line, record) of a call `go --row` matched: a signature plan:<approval>/<row>/<n> held in this process only;
    right before the run phase the call is matched again, use n taken (take_run) and the record written to used/ as spent."""
    s = Script(path)
    B.need_bash()
    d = ensure_state()
    args = bind_call(s, args)
    mode, cwd, env = read_mode(), os.path.realpath(os.getcwd()), steering()
    binding = binding_of(s.bind_sha, args, cwd, env, s.inputs)
    common = dict(name=s.name, script=s.sha[:12], binding=binding[:12], args=args, dir=cwd, mode=mode, baton=s.baton_id())

    def refuse(why, signer=None, output=None, result="refused"):
        B.log_event(d, event="run", result=result, signed_by=signer, output=output, **common)
        raise B.Stop(REFUSED, "run refused, nothing ran: %s", why)

    if planned is not None:                             # go --row's match: go's own binding, so bytes changed since go read them do not match
        sig, rec = None, planned[1]
    elif queued is None:
        sig = os.path.join(d, "signatures", binding + ".json")
        rec = load_json(sig) if os.path.exists(sig) else None
        if rec is None:
            refuse(why_unsigned(d, s, args, cwd, env) if not os.path.exists(sig) else "the signature record cannot be read")
    else:                                               # an owner signature, as sign --by owner --seal writes one
        sig, item = queued
        rec = dict({k: item.get(k) for k in ("binding", "script_sha256", "args", "cwd", "env", "plan", "plan_sha256")}, v=2,
                   signed_by="owner", dialog=item["signature"]["dialog"], time=item["signature"].get("time"))
    if not isinstance(rec, dict) or (rec.get("binding"), rec.get("script_sha256"), rec.get("args"), rec.get("cwd"),
                                     rec.get("env")) != (binding, s.sha, args, cwd, env):
        refuse("the %s does not match the script, its arguments, its directory and its environment"
               % ("signature record" if queued is None else "queued item %s (run it from the directory and environment it was queued "
                                                       "in, or queue it again)" % item["id"]))
    signer = rec.get("signed_by")
    stops, _u = s.stops()
    why = None if planned is not None else allowed(signer, mode, stops, s.value_why())   # a plan run's check is its match, below
    if why is None and signer == "owner" and (rec.get("v") != 2 or not rec.get("dialog")):
        why = "the signature names no owner's dialog (a baton that signs without one wrote it): have it signed again"
    if why:
        refuse("signed by %s, but %s" % (signer, why), signer)
    probs = check_script(s)
    if probs:
        print_problems(s, probs)
        refuse("the script no longer passes check", signer)

    stamp = "%s-%d" % (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), os.getpid())     # unique per run
    out_path = os.path.join(d, "runs", "%s-%s-%s.log" % (stamp, os.path.splitext(s.name)[0], binding[:12]))
    fd = os.open(out_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    RUN["log"] = os.path.basename(out_path)             # the run's name on what it moves to the trash
    with os.fdopen(fd, "w", encoding="utf-8", errors="backslashreplace") as logf:
        B.mark_started(d, out_path, signed_by=signer, **common)
        if preamble is not None:
            logf.write(preamble.text())
            say("== go: run", out=logf)
        sinks = [sys.stdout if quiet is None else quiet, logf]
        for out in sinks:
            header_summary(s, out)
            say("signed by %s at %s; mode %s; binding %s", signer, rec.get("time"), mode, binding[:12], out=out)
        result, undone, consumed, spent, unanswered, taken = None, None, False, None, False, None
        ufd, undo_only = tempfile.mkstemp(prefix=".undo-only-", dir=d)   # the paths the run keeps only for its undo
        os.close(ufd)
        started = time.time() - 2                       # a file system's coarse clock: a file the run wrote is never older
        try:
            good, plan, reasons = rehearse(s, args, sinks)
            if not good:
                for r in reasons:
                    say("FAIL %s", r, out=logf)
                refuse("the rehearse before the run failed: " + "; ".join(reasons), signer, out_path)
            RUN["writes"] = len(plan)
            if plan_sha(plan) != rec.get("plan_sha256"):
                for out in sinks:
                    say("== the signed plan\n%s", shown_join("\n", ["  " + p for p in rec.get("plan") or []]), out=out)
                refuse("the plan changed since signing (the world moved): rehearse and sign again", signer, out_path)
            if queued is not None:                      # the item as it was read, still signed and not expired
                _p, again, state = load_item(item["id"])
                if state != "signed" or again != item:
                    refuse(queue_why(item["id"], state, again) if state != "signed" else "item %s changed meanwhile" % item["id"],
                           signer, out_path)
            spent = os.path.join(d, "used", "%s-%s.json" % (stamp, binding)) if queued is None else None
            if planned is not None:                     # matched again here: an expiry, a revoke, a changed plan or another run since loses
                got, pwhy = row_cover(planned[0], s)
                now = "plan:%s/%s/%d" % (got[0]["id"], got[1]["row"], got[4]) if got else None
                if now != signer:
                    refuse("the owner's plan approval no longer covers this call as %s: %s" % (
                        signer, pwhy or "it would now be " + now), signer, out_path)
                if not take_run(got[3], got[4], signer, s.word):
                    refuse("another run took use %d of %s under row %s; run the call again for a use still left" % (
                        got[4], s.word, got[1]["row"]), signer, out_path)
                taken = got[4]
                if "touch" in rec:                      # the run touch this match used, not go's: the row may have moved since
                    rec["touch"] = dict(got[2], plan=got[1]["plan"]["path"], row=got[1]["row"])
                try:
                    B.write_private(spent, json.dumps(rec, indent=1, sort_keys=True) + "\n")
                except OSError as e:
                    refuse("the spent record cannot be written to %s (%s); use %d stays taken" % (spent, e.strerror or e, got[4]),
                           signer, out_path)
                consumed = RUN["consumed"] = True
            else:
                try:
                    os.rename(sig, spent or os.path.join(queue_dir(), "used", item["id"] + ".json"))
                    consumed = RUN["consumed"] = True
                except OSError:
                    refuse("the signature was used, voided or withdrawn meanwhile", signer, out_path)
            rc, lines, done = run_phase(s, args, "run", sinks, plan=rec.get("plan") or [], undo_only=undo_only)
            unanswered = rc == UNANSWERED_RC and lines[-1:] == [UNANSWERED_LINE]
            if rc != 0 or not verdict_ok(lines, "run"):
                result = "run-failed"
            elif done != plan:
                for out in sinks:
                    say("== the run did other writes than the signed plan:\n%s", shown_join("\n", ["  DO " + x for x in done]), out=out)
                result = "run-diverged"
            else:
                result = "ok" if postchecked(s, args, sinks) else "postcheck-failed"
            if result != "ok":
                rc, lines, _w = run_phase(s, args, "undo", sinks, plan=rec.get("plan") or [], undo_only=undo_only)
                undone = "yes" if rc == 0 and verdict_ok(lines, "undo") else "failed"
        except B.Stop:
            raise
        except (KeyboardInterrupt, Interrupted, Exception) as e:
            what = "interrupted" if isinstance(e, (KeyboardInterrupt, Interrupted)) else "error"
            if not consumed:
                refuse("%s before the run phase (%s); %s" % (what, type(e).__name__, "the signature is still unused" if taken is None
                       else "use %d of the plan row stays taken" % taken), signer,
                       out_path, result=what + "-before-run")
            say("baton: %s during the run (%s: %s)", what, type(e).__name__, e, out=logf)
            result, undone = what, "no"
        finally:
            for sig in B.critical()[:-1]:                # SIGTERM, SIGHUP where there is one: the run is over, let the log
                                                         # line and the report through
                signal.signal(sig, signal.SIG_IGN)
            drop_undo_only(undo_only, result == "ok" or undone == "yes", sinks, started)
        back = why = None
        if unanswered and result == "run-failed" and undone == "yes":
            back, why = given_back(d, s, rec, spent)
            result = "unanswered %d/%d" % (back, REARM_MAX) if back else result
        logged = B.log_event(d, event="run", signed_by=signer, result=result, undone=undone, output=out_path, **common)
        if result == "ok":
            msg = "run ok: %s did what it planned and the post-check holds" % s.name
        elif back:
            msg = ("no answer from the owner in time; undo put the state back and the signature is back (%d of %d): run the same "
                   "call again" % (back, REARM_MAX))
        elif undone == "yes":
            msg = "run FAILED (%s); undo put the state back%s" % (
                result, "; no answer from the owner in time, and the signature stays spent: " + why if why else "")
        elif undone == "failed":
            msg = "run FAILED (%s) and undo FAILED: the state is unknown, tell the owner" % result
        else:
            msg = "run %s: the state is unknown, tell the owner" % result.upper()
        for out in sinks:
            say("== %s", msg, out=out)
        if quiet is None:
            say("full output: %s", out_path)
    B.prune_runs(d)
    return (OK if result == "ok" else UNDONE if undone == "yes" else UNKNOWN), result, logged, out_path


def drop_undo_only(listing, known, sinks, started):
    """The end of the undo window: the run's state is known (`known`: ok, or its undo put it back), so each path the script listed
    in BATON_UNDO_ONLY that is a regular file (not a link) directly in <state>/records, written since the run started (its ctime),
    is removed; a path anywhere else, or a file the run did not write, is never removed. When the state is unknown the files
    stay, for the owner to put the state back by hand. The listing goes either way."""
    try:
        with open(listing, encoding="utf-8", errors="surrogateescape") as f:
            paths = [ln.rstrip("\n") for ln in f if ln.strip()]
        os.unlink(listing)
    except OSError:
        return
    records = os.path.realpath(os.path.join(state_dir(), "records"))
    for p in sorted(set(paths)):
        try:
            st = os.lstat(p)
            mine = (os.path.isabs(p) and os.path.realpath(os.path.dirname(p)) == records
                    and stat.S_ISREG(st.st_mode) and st.st_ctime >= started)
        except OSError:
            continue                                    # gone already
        if not mine:
            for out in sinks:
                say("== kept %s: not a file this run wrote in %s", esc(p), records, out=out)
        elif known:
            try:
                os.unlink(p)
            except OSError:
                pass
        else:
            for out in sinks:
                say("== kept for putting the state back by hand: %s", esc(p), out=out)


def moved_note():
    """The end of the result line when the run moved 1 GB or more to the trash, which still takes that much disk; else nothing."""
    n = sum(m[0] for m in RUN.get("moved", []))
    return shown(" — moved %s%.1f GB to the trash, which still takes that disk space until the kit empties it (14 days)",
                 "at least " if any(m[1] for m in RUN["moved"]) else "", n / 1e9) if n >= 10 ** 9 else ""


def cmd_trash(rest):
    """trash list | restore <id>: trash.py, a program of its own (it signs and runs nothing)."""
    if rest != ["list"] and not (len(rest) == 2 and rest[0] == "restore"):
        raise B.Stop(USAGE, "usage: baton.py trash list | trash restore <id>")
    return subprocess.call([sys.executable, "-I", "-B", trash_program(), "--state", state_dir(), "--"] + rest)


def trash_sizes(plan, cwd):
    """[(plan line, path, size)] of the paths on this machine the plan lines name, for the owner's dialog; [] when there is none."""
    found = []
    for line in plan:
        words, end = list(re.finditer(r"\S+", line)), 0
        for i, w in enumerate(words):
            for last in reversed(words[i:] if w.start() >= end else []):      # the longest first: a path may hold a space
                said = line[w.start():last.end()]
                p = next((os.path.join(cwd, x) for x in (said, said.rstrip(",:;.").strip("'\"`()")) if x.strip("/.") and os.path.lexists(
                    os.path.join(cwd, x))), None)
                if p:
                    found.append((line, p))
                    end = last.end()
                    break
    sizes = []
    if found:
        try:
            sizes = subprocess.run([sys.executable, "-I", "-B", trash_program(), "size", "--"] + [p for _l, p in found],
                                   capture_output=True, text=True, timeout=5).stdout.splitlines()
        except (OSError, subprocess.SubprocessError):
            pass
    return [(line, p, sizes[i] if len(sizes) == len(found) else "size not known") for i, (line, p) in enumerate(found)]


def start_emptying():
    """A session start's part of the trash: at most once a day, start `trash.py empty` on its own and never wait for it. One stat
    where no baton ever moved anything."""
    d = state_dir()
    stamp = os.path.join(d, "trash-emptied")
    if not os.path.isdir(os.path.join(d, "trash-records")) or (
            os.path.exists(stamp) and 0 <= time.time() - os.stat(stamp).st_mtime < 24 * 3600):
        return
    with open(stamp, "w"):
        pass
    own = {"creationflags": 0x00000008 | 0x00000200} if B.WINDOWS else {"start_new_session": True}   # update_check.spawn's
    subprocess.Popen([sys.executable, "-I", "-B", trash_program(), "--state", d, "empty"], cwd=d, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **own)
