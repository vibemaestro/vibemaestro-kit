"""The phases of a run and the state they leave."""
import fnmatch
import json
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

from baton_parts.domain.constants import ENV, MODES, PARAMS_LINE_MAX, PLAN_COUNT, SHELL_HOOKS, STEERING
from baton_parts.app.interrupt import RUN, sigmask
from baton_parts.app import winproc
from baton_parts.app.printing import esc, say, sha256
from baton_parts.app.script import proven
from baton_parts.app.bound_values import scripts_tree_sha, target_patterns, targets_table

# Set by baton.py when it loads (by the copy loaded last): its handle, and the name of a module that loads after this one.
B = None
entry_command = None


def interface_problems(s):
    """[(line, problem)] of a baton's declared interface: Params (its grammar; required, with a key, in a kept baton), Usage
    (a kit's or kind's documented flags: never in a kept baton, never beside Params), and a kept baton's testable Targets."""
    probs, pl, ul = [], s.fields.get("Params"), s.fields.get("Usage")
    if pl:
        raw = s.text.split("\n")[pl[0] - 1]
        if raw != "# Params: " + pl[1]:
            probs.append((pl[0], "header: the Params line is `# Params: <none, or key=type words>`, with no other spacing"))
        if len(raw) > PARAMS_LINE_MAX:
            probs.append((pl[0], "header: the Params line is %d characters, over %d" % (len(raw), PARAMS_LINE_MAX)))
        probs += [(pl[0], "header: " + p) for p in s.params_problems]
    if ul and not ul[1]:
        probs.append((ul[0], "header: empty Usage"))
    if pl and ul:
        probs.append((ul[0], "header: Params and Usage together; a baton declares one of the two"))
    if s.kept is not None:
        if not s.params:
            probs.append((pl[0] if pl else 0, "header: a %s: baton declares Params with at least one key (a fixed-value script "
                                              "stays a one-off in scratch)" % s.place))
        if ul:
            probs.append((ul[0], "header: Usage documents a kit's or kind's flags; a %s: baton declares Params" % s.place))
        if s.params and not s.params_problems:
            probs += [(s.fields.get("Targets", (0,))[0], "header: the Targets of a kept baton are patterns the runner tests: " + p)
                      for p in target_patterns(s)[1]]
    elif (s.kit or s.kind is not None) and not pl and not ul:
        probs.append((0, "header: a kit or callable kind declares Usage (its flags) or Params"))
    return probs


def print_problems(s, probs):
    for n, p in probs:
        say("FAIL %s%s", "line %d: " % n if n else "", p)
    say("check: %d problem%s in %s", len(probs), "" if len(probs) == 1 else "s", s.path)


# `baton-trash [--undo] <path>`, the one way a baton moves a path to the trash; only where write() runs its command
TRASH_COMMAND = """#!/bin/sh
act=put
[ "${1-}" != --undo ] || { act=undo; shift; }
[ "${1-}" != -- ] || shift
exec %s "$act" -- "$@"
"""


def still_moved(events):
    """[(bytes, True when it is at least that)] of trash.py's note, a line each: [path, bytes, short], or [path] once it is put back."""
    there = []
    for path, *got in events:
        if got:
            there.append((path, *got))
        else:
            for x in [x for x in there if x[0] == path][:1]:
                there.remove(x)
    return [x[1:] for x in there]


def trash_program():
    return os.path.join(os.path.dirname(os.path.abspath(B.THIS_FILE)), "trash.py")


def run_phase(s, args, phase, sinks, plan=None, undo_only=None):
    """Run one phase on a fresh copy of the hashed bytes; (rc, output lines). Each output line goes to every sink as it comes.
    With `plan` (the signed plan, given to the run phase and its undo) the script gets BATON_PLAN, a file holding it one line per write,
    so it can refuse to do anything else before an act that cannot be undone. With `undo_only` (the same file for the run phase and
    its undo) it gets BATON_UNDO_ONLY: the paths it keeps only for its undo (drop_undo_only)."""
    # the command lies in the state directory (a /tmp may refuse to run a file), and only the phases where write() runs one get it
    trash = phase in ("run", "undo") and "baton-trash" in s.text and not s.kit
    tmpd = tempfile.mkdtemp(prefix="baton-", dir=ensure_state() if trash else None)
    try:
        p = os.path.join(tmpd, s.name)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(s.data)
        env = {k: v for k, v in os.environ.items() if k not in SHELL_HOOKS and not k.startswith("BASH_FUNC_")}
        env = {k: v for k, v in env.items() if not k.startswith("P_")}    # a parameter is never inherited: the values block sets it
        writes = os.path.join(tmpd, "writes")         # write() appends one plan line per write here
        open(writes, "w").close()
        env["BATON_PHASE"] = phase
        RUN["phase"] = phase
        env["BATON_SCRIPT"] = s.real
        env["BATON_WRITES"] = writes
        env.pop("BATON_WINDOWS", None)                  # only the runner says it, from WINDOWS: a drive path is absolute there
        if B.WINDOWS:
            env["BATON_WINDOWS"] = "1"
        env.pop("BATON_PLAN", None)                     # only the runner sets it, and only for the run phase and its undo
        env.pop("BATON_UNDO_ONLY", None)                # the same
        if undo_only is not None:
            env["BATON_UNDO_ONLY"] = undo_only
        if plan is not None:                            # a name of its own: a script may be called `plan`
            pfd, planf = tempfile.mkstemp(prefix="signed-plan-", dir=tmpd)
            with os.fdopen(pfd, "w", encoding="utf-8", errors="surrogateescape") as f:
                f.write("".join(p + "\n" for p in plan))
            env["BATON_PLAN"] = planf
        if s.kit:                                       # the root of the plugin that ships the kit
            env["BATON_PLUGIN_ROOT"] = s.from_kit.root
        elif s.plugin_scripts and phase in ("run", "undo"):    # a session baton: only where write() runs
            env["BATON_PLUGIN_ROOT"] = B.plugin_real()
        elif s.plugin_scripts:                          # rehearse and post-check expand write()'s words: a root with no scripts
            env["BATON_PLUGIN_ROOT"] = os.path.join(tmpd, "no-plugin-root-in-" + phase)
        else:                                           # never otherwise, not even from the caller
            env.pop("BATON_PLUGIN_ROOT", None)
        if s.plugin_scripts:                            # bytecode of the plugin's Python from a directory of this phase only
            env["PYTHONPYCACHEPREFIX"] = os.path.join(tmpd, "pycache")
        moved = os.path.join(tmpd, "moved")
        if trash:
            bind = os.path.join(tmpd, "bin")
            os.mkdir(bind)
            with os.fdopen(os.open(os.path.join(bind, "baton-trash"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o700), "w") as f:
                f.write(TRASH_COMMAND % " ".join(shlex.quote(w) for w in (
                    sys.executable, "-I", "-B", trash_program(), "--state", state_dir(), "--run", RUN.get("log", "-"),
                    "--entry", entry_command(), "--note", moved)))
            env["PATH"] = bind + os.pathsep + env.get("PATH", os.defpath)
        for out in sinks:
            say("== %s", phase, out=out)
        argv = list(s.argv if s.argv is not None else args)    # a baton with Params: the values, a file value as its copy
        # A stop signal that comes while the phase starts waits (blocked) until Popen has returned, then lands inside the try that
        # stops the phase's group; the child starts with the caller's mask. Without this, one raised inside Popen left the group running.
        stops = set(B.critical())
        mask = sigmask("block", ())           # the caller's mask, unchanged
        # a group of its own that stop_group ends whole: a new session on POSIX, a job object on Windows (vibemaestro-brain's spawn)
        group = {} if B.WINDOWS else {"start_new_session": True,
                                       "preexec_fn": lambda: signal.pthread_sigmask(signal.SIG_SETMASK, mask)}
        bash = B.need_bash()
        proc = None
        lines = []
        try:
            sigmask("block", stops)
            proc = subprocess.Popen([bash, p] + argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, env=env, **group)
            if B.WINDOWS:
                # shortcut: the script runs a few microseconds before it joins the job, so a process it starts in that time is
                # not in it and outlives an interrupt; and the job does not end with baton, so a baton killed outright (Windows
                # sends no TERM) leaves the script running, as a SIGKILL does on POSIX. Upgrade both copies (winproc, the
                # brain's) with a suspended start and JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE if either is ever seen
                proc.job = winproc._job(proc.pid)
            sigmask("set", mask)
            for raw in proc.stdout:
                line = raw.decode("utf-8", "replace").rstrip("\n")
                if B.WINDOWS and line.endswith("\r"):      # Windows' Python ends a printed line with CR LF: one line, no CR
                    line = line[:-1]
                lines.append(line)
                for out in sinks:                       # a script's line is relayed, never a line of baton's own
                    say("  %s", line, out=out)
            rc = proc.wait()
        except BaseException:
            # Several stop signals can be pending at once, and each raises at the next point where Python runs handlers. Each level
            # blocks them before stopping the group, and a raise moves to the next level (from an except to the next try there is
            # no such point). Four levels: enough for three signals delivered before a block takes effect; a flood of four or more
            # within microseconds can still use them all up before the group is stopped.
            try:
                _stop_phase(proc, stops)
            except BaseException:
                try:
                    _stop_phase(proc, stops)
                except BaseException:
                    try:
                        _stop_phase(proc, stops)
                    except BaseException:
                        try:
                            _stop_phase(proc, stops)
                        except BaseException:
                            pass
            sigmask("set", mask)              # what arrived meanwhile lands now, after the group was stopped
            raise
        if s.plugin_scripts and scripts_tree_sha() != s.tree_sha:
            msg = "baton: the plugin's scripts/ changed during the phase (detected after it, not prevented)"
            lines.append(msg)
            for out in sinks:
                say("%s", msg, out=out)
            rc = rc or 70
        if phase == "run" and os.path.exists(moved):    # what the run moved to the trash and left there
            with open(moved, encoding="utf-8") as f:
                RUN["moved"] = still_moved(map(json.loads, f))
        with open(writes, "rb") as f:
            writes = [w.decode("utf-8", "backslashreplace") for w in f.read().split(b"\n")[:-1]]
            # the same for a plan line a Windows program printed and write() appended: the signed plan never holds a CR there
            return rc, lines, [w[:-1] if B.WINDOWS and w.endswith("\r") else w for w in writes]
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)


def _stop_phase(proc, stops):
    """stop_group with the stop signals blocked: once the block has taken effect, none that arrives can interrupt it (one that
    arrived just before, still to be handled, can raise at this function's entry or in the pthread_sigmask wrapper)."""
    sigmask("block", stops)
    if proc is not None:
        stop_group(proc)


def stop_group(proc):
    """TERM to the phase's whole process group, then KILL to what is left: a push or a merge the script started must not
    finish unobserved after baton has logged the run as interrupted. Windows has no TERM: the job ends the script and all it
    started at once (the script alone when it never joined one)."""
    if B.WINDOWS:
        job = getattr(proc, "job", None)
        if not (job and winproc._win()["k"].TerminateJobObject(job, 1)):
            proc.kill()
        proc.wait()
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except OSError:
        pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        pass
    proc.wait()


def verdict_ok(lines, phase):
    """The last non-empty line ends with the verdict (a command's output without a final newline may precede it)."""
    tail = [ln.strip() for ln in lines if ln.strip()]
    return bool(tail) and tail[-1].endswith("VERDICT %s ok" % phase)


def plan_sha(plan):
    return sha256("\n".join(plan))


def rehearse(s, args, sinks):
    """(ok, plan, reasons) of one rehearse phase; the plan-against-Expect table goes to the sinks."""
    rc, lines, plan = run_phase(s, args, "rehearse", sinks)
    s.targets = [ln.strip() for ln in lines if ln.split()[:1] == ["TARGET"]]     # what row_cover compares with a row's target
    expect, reasons = s.expect(), []
    each = s.field("Each") if "Each" in s.fields else None
    if rc != 0:
        reasons.append("the rehearse phase exited %d" % rc)
    if not verdict_ok(lines, "rehearse"):
        reasons.append("no verdict: the last line is not `VERDICT rehearse ok`")
    if each is not None:
        counts = [int(m.group(1)) for m in (PLAN_COUNT.match(ln.strip()) for ln in lines) if m]
        if len(counts) != 1:
            reasons.append("an Each baton prints exactly one PLAN-COUNT line; this rehearse printed %d" % len(counts))
        elif counts[0] < 1 or counts[0] != len(plan):
            reasons.append("the plan has %d line%s, PLAN-COUNT says %d" % (len(plan), "" if len(plan) == 1 else "s", counts[0]))
        expect = [each] * max(len(plan), 1)
    table = ["== plan against Expect"]
    for i in range(max(len(plan), len(expect))):
        p = plan[i] if i < len(plan) else None
        e = expect[i] if i < len(expect) else None
        good = p is not None and e is not None and fnmatch.fnmatchcase(p, e) and (each is None or p != "")
        table.append("  %s %s  ~  %s" % ("ok  " if good else "FAIL", "(none)" if p is None else p, "(none)" if e is None else e))
        if not good and len(reasons) < 10:
            reasons.append("plan line %d %r does not match Expect %r" % (i + 1, p, e))
    if not plan and not expect:
        table.append("  (no plan, no Expect)")
    for name, sha in sorted(s.plugin_scripts.items()):
        if not sha or not any(re.search(r"(?<![0-9a-fA-F])%s(?![0-9a-fA-F])" % sha, p) for p in plan):
            reasons.append("plugin script scripts/%s: its sha256 %s is in no plan line" % (name, sha or "(unreadable)"))
    ttable, treasons = targets_table(s, plan)            # a baton with Params and testable Targets: no line outside them
    table += ttable
    reasons += treasons
    for out in sinks:
        for ln in table:
            say("%s", ln, out=out)
    return not reasons, plan, reasons


def steering():
    """{name: sha256 prefix of its value, or None when unset} for the STEERING variables."""
    names = set(STEERING) | set(k for k in os.environ if k.startswith(("GIT_CONFIG", "PYTHON")))
    return {k: (sha256(os.environ[k].encode("utf-8", "surrogateescape"))[:16] if k in os.environ else None) for k in sorted(names)}


def binding_of(script_sha, args, cwd, env, inputs=None):
    if inputs is not None:                              # a baton with Params: v2, the sha256 of each file value beside its words
        return sha256(json.dumps({"v": 2, "script_sha256": script_sha, "args": list(args), "cwd": cwd, "env": env,
                                  "inputs": inputs}, sort_keys=True, separators=(",", ":")))
    blob = json.dumps({"v": 1, "script_sha256": script_sha, "args": list(args), "cwd": cwd, "env": env}, sort_keys=True,
                      separators=(",", ":"))
    return sha256(blob)


def seal_of(binding, plan):
    """What rehearse shows and sign must name: the binding and the plan, so the click signs what was shown."""
    return "%s.%s" % (binding[:16], plan_sha(plan)[:16])


def owner_merge(path):
    """True for the kit's baton owner-merge: `kit:owner-merge`, or a path that leads to an owner-merge.sh (this kit's or an older one)."""
    return path == "kit:owner-merge" or os.path.basename(os.path.realpath(path)).lower() == "owner-merge.sh"


def sealed_path(seal):
    return os.path.join(state_dir(), "runs", seal + ".plan")


def keep_plan(seal, plan):
    """Keep the plan a rehearse of kit:owner-merge sealed, for the hook to read back; those over a week old go."""
    runs = os.path.join(ensure_state(), "runs")
    for n in os.listdir(runs):
        p = os.path.join(runs, n)
        try:
            if n.endswith(".plan") and time.time() - os.lstat(p).st_mtime > 7 * 24 * 3600:
                os.unlink(p)
        except OSError:
            pass
    B.write_private(sealed_path(seal), json.dumps(plan) + "\n")


def sealed_plan(seal):
    """The plan a rehearse of kit:owner-merge here kept under `seal` (keep_plan), or None: none kept, or not the one the seal holds."""
    plan = load_json(sealed_path(seal))
    good = isinstance(plan, list) and plan and all(isinstance(p, str) for p in plan) and plan_sha(plan)[:16] == seal[-16:]
    return plan if good else None


def state_dir():
    x = os.environ.get("XDG_STATE_HOME", "")
    base = x if os.path.isabs(x) else os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "vibemaestro", "baton")


def ensure_state():
    d = state_dir()
    try:
        for sub in ("signatures", "used", "runs"):
            os.makedirs(os.path.join(d, sub), mode=0o700, exist_ok=True)
        os.chmod(d, 0o700)
        if not os.access(d, os.W_OK):
            raise PermissionError(13, "not writable")
    except OSError as e:
        raise B.Stop(ENV, "the state directory %s cannot be written: %s", d, e.strerror or e)
    return d


PROC_SUPER_MAGIC = 0x9FA0


def root_closed(st, root_uid):
    """None when st is owned by root_uid and not writable by group or other, else why."""
    if st.st_uid != root_uid:
        return "owned by uid %d, not root" % st.st_uid
    if stat.S_IMODE(st.st_mode) & 0o022:
        return "writable by group or other (mode %04o)" % stat.S_IMODE(st.st_mode)
    return None


def unconfirmed_mode():
    """The mode a mode file names without the owner's dialog line (written by an older baton.py), or None."""
    try:
        with open(os.path.join(state_dir(), "mode"), encoding="utf-8") as f:
            lines = f.read().split("\n")
    except (OSError, ValueError):
        return None
    return lines[0].strip() if lines[0].strip() in MODES and not proven(lines[1:]) else None


def mode_source():
    """(mode, source): the owner's choice wins, then the machine policy, then manual by default. source: a SOURCES key."""
    m = B.owner_mode()
    if m is not None:
        return m, "owner"
    m = B.machine_policy()[0]
    return (m, "policy") if m is not None else ("manual", "default")


def mode_state():
    """(mode, chosen): chosen is False when neither the owner nor the machine policy set it; it then reads as manual."""
    m, src = mode_source()
    return m, src != "default"


def read_mode():
    return mode_state()[0]


def policy_note():
    """The words a refused mode change adds when the machine policy sets the mode, else ''."""
    m, src = mode_source()
    return "; the mode here is %s from %s, which only root sets" % (m, B.SOURCES["policy"]) if src == "policy" else ""


def log_value(v):
    return esc(v)


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def pending(d):
    sig = os.path.join(d, "signatures")
    out = []
    for n in sorted(os.listdir(sig)):
        if n.endswith(".json"):
            r = load_json(os.path.join(sig, n))
            if isinstance(r, dict):
                out.append(r)
    return out


def why_unsigned(d, s, args, cwd, env):
    mine = [r for r in pending(d) if r.get("script_path") == s.real]
    if not mine:
        return "no signature for this script: rehearse it, show it, and have it signed"
    same = [r for r in mine if r.get("script_sha256") == s.sha]
    if not same:
        return "the script changed since it was signed (now %s, signed %s)" % (
            s.sha[:12], ", ".join(sorted(set(str(r.get("script_sha256", ""))[:12] for r in mine))))
    if not any(r.get("args") == list(args) for r in same):
        return "the arguments differ from the signed ones (signed: %s)" % "; ".join(json.dumps(r.get("args")) for r in same)
    same = [r for r in same if r.get("args") == list(args)]
    if s.inputs is not None and not any(r.get("inputs") == s.inputs for r in same):
        return "a file value changed since it was signed (signed: %s; now: %s)" % (
            "; ".join(json.dumps(r.get("inputs")) for r in same), json.dumps(s.inputs))
    if not any(r.get("cwd") == cwd for r in same):
        return "the directory differs from the one it was signed in (signed: %s)" % ", ".join(str(r.get("cwd")) for r in same)
    moved = sorted(set(k for r in same if r.get("cwd") == cwd for k in set(r.get("env") or {}) | set(env)
                       if (r.get("env") or {}).get(k) != env.get(k)))
    return "the environment differs from the signed one: %s" % (", ".join(moved) or "unknown")


def allowed(signer, mode, stops, value=None):
    """None when `signer` may sign or run in `mode`, else the reason. stops: the declared ones; value: Script.value_why()."""
    if signer == "owner":
        return None
    if signer != "coordinator-auto":
        return "unknown signer %r" % signer
    if value:
        return "%s%s" % ("the script declares stop categories (%s); " % ", ".join(stops) if stops else "", value)
    if mode != "auto":
        return "the mode is manual: only the owner signs (`baton mode` shows it; the owner sets it)"
    if stops:
        return "the script declares stop categories (%s): only the owner signs it" % ", ".join(stops)
    return None
