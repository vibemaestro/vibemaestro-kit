"""--recover: the undo of a run left open, as a plan of its own."""

from gh_write_parts.domain.constants import FAIL, OK
from gh_write_parts.domain.shapes import sha256
from gh_write_parts.domain.facts import pending_undo, recover_lines
from gh_write_parts.app.common import say
from gh_write_parts.app.failures import Stop
from gh_write_parts.app.run_journal import close_journal, journals, save_journal, spec_paths, the_open_run
from gh_write_parts.app.runner import signed_plan
from gh_write_parts.app.undo import mode_undo_step


def mode_recover_plan(spec_path):
    j = the_open_run(spec_path)
    say("  %-4s  journal: %s" % ("ok" if j else "FAIL", "an open run of this spec file (run %s, started %s)" % (j["run"], j.get("started"))
                                 if j else "no open run of this spec file: nothing to recover"))
    if not j:
        return FAIL
    lines = recover_lines(j)
    for _i, ln in lines:
        say("op-plan: %s" % ln)
    say("PLAN-COUNT %d" % len(lines))
    return OK


def mode_recover_do(spec_path, k, plan_file):
    """Recovery step k of the signed plan. Its steps are frozen in the journal by the first step of this signed plan, so the
    later steps still match it after the earlier ones have changed the journal."""
    j = the_open_run(spec_path)
    if not j:
        raise Stop("no open run of this spec file to recover")
    try:
        with open(plan_file, "rb") as f:
            psha = sha256(f.read())
    except OSError as e:
        raise Stop("refuse-plan: cannot read the signed plan: %s" % e)
    frozen = j.get("recover") if isinstance(j.get("recover"), dict) and j["recover"].get("plan") == psha else None
    if frozen is None and k != 1:
        raise Stop("refuse-plan: recover step %d of a plan whose first step never ran" % k)
    steps = frozen["steps"] if frozen else (pending_undo(j) or [0])
    lines = recover_lines(j, steps)
    signed = signed_plan(plan_file, len(lines), lambda x: "gh-write recover %d/%d run %s " % (x, len(lines), j["run"]))
    if not 1 <= k <= len(lines) or signed[k - 1] != lines[k - 1][1]:
        raise Stop("refuse-plan: recover step %d differs from the signed one (the run moved): nothing written" % k)
    if frozen is None:                                  # the signed plan holds: its steps are frozen for its later steps
        j["recover"] = {"plan": psha, "steps": steps}
        save_journal(j)
    i = lines[k - 1][0]
    if i == 0:
        close_journal(j, "undone")
        say("recover: the journal is closed")
        return OK
    return mode_undo_step(spec_path, i, recovering=True)


def mode_recover_postcheck(spec_path):
    if the_open_run(spec_path):
        raise Stop("the run is still open after the recovery")
    names = set(spec_paths(spec_path))
    mine = sorted((j for j in journals() if names & set(j["paths"])), key=lambda j: j.get("closed") or "")
    last = mine[-1] if mine else None
    if last and last.get("state") == "left":
        left = ["op %s: %s" % (k, e.get("left")) for k, e in sorted(last["entries"].items()) if e.get("status") == "left"]
        say("  FAIL  postcheck: the run is closed, but its undo left %d state%s alone: %s" % (
            len(left), "" if len(left) == 1 else "s", "; ".join(left)))
        return FAIL
    say("  ok    postcheck: no open run of this spec file")
    return OK
