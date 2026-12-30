#!/usr/bin/env python3
"""Fixtures of the guarded merge for the fake `gh` (tests/fixtures/merge_gh.py): an all-green pull request, then named mutations.

    merge_fx.py <out.json> --skill <init-kb SKILL.md> [mutation[=arg] ...]

The base: repo acme/app, the PR numbered 7, head H, base `main` at B. The base config's deny globs are the list the `init-kb` skill proposes
(read from its text, so the test and the skill cannot drift apart), plus `deploy/**`, `image/**` and `**/*.pin`. Two changed
files (`src/app.py`, `docs/x.md`), two green checks of workflow `test`, not behind, no symlink. The head carries a config that
would widen everything (no deny glob, admin bypass on), which must have no effect. Each mutation changes one thing; `fx_*`
below, one per name.
"""
import base64
import io
import json
import os
import re
import sys
import zipfile

REPO, PR = "acme/app", 7
H = "a1b2c3d4e5f60718293a4b5c6d7e8f9001122334"
H2 = "a1b2c3d4e5f60718293a4b5c6d7e8f9001122335"
B = "b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0"
R = "repos/%s/" % REPO
IMG = "ghcr.io/acme/app-image"
CFG = R + "contents/.vibemaestro/sdlc.json?ref="
CHECKS = R + "commits/%s/check-runs?filter=all&per_page=100" % H
JOBS = R + "actions/jobs/"
REV_FILE = ".github/workflows/image.yml"


def proposed_deny(skill):
    """The JSON list on the row of the init-kb merge questions that names `merge.deny_globs`."""
    for line in open(skill, encoding="utf-8"):
        if "`merge.deny_globs`" in line:
            lists = re.findall(r"`(\[.*?\])`", line)       # the last one: the Default column
            if lists:
                return json.loads(lists[-1])
    sys.exit("merge_fx: no proposed merge.deny_globs list in %s" % skill)


S2 = "c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0"
ADAPTER = 'def runs(repo, sha):\n    return [{"name": "ext", "status": "completed", "conclusion": "success", "started_at": "2026-10-16T10:00:00Z"}]\n'


def run(i, name, concl, t, suite=101, status="completed"):
    return {"id": i, "name": name, "status": status, "conclusion": concl, "started_at": t, "check_suite": {"id": suite},
            "app": {"slug": "github-actions"}}


def base(deny):
    cfg = {"schema": 1, "merge": {"deny_globs": deny + ["deploy/**", "image/**", "**/*.pin"], "image_bump": {
        "enabled": False, "tag_files": ["deploy/app.yaml"], "tree": "image/",
        "revision": {"file": REV_FILE, "pattern": "IMAGE_REVISION: \"(r[0-9]+)\""},
        "registry": {"backend": "ghcr", "host": "ghcr.io", "image": "acme/app-image"}}}}
    files = [{"filename": "src/app.py", "status": "modified", "patch": "@@ -1 +1 @@\n-a = 1\n+a = 2"},
             {"filename": "docs/x.md", "status": "added", "patch": "@@ -0,0 +1 @@\n+x"}]
    return {
        "repo": REPO,
        "pr": {"number": PR, "state": "OPEN", "isDraft": False, "baseRefName": "main", "headRefName": "feat/x", "headRefOid": H, "mergeable": "MERGEABLE",
               "changedFiles": 2, "url": "https://github.invalid/acme/app/pull/7",
               "title": "feat: TITLE-MUST-NOT-BE-LOGGED", "body": "BODY-MUST-NOT-BE-LOGGED"},
        "api": {
            R[:-1]: {"full_name": REPO, "default_branch": "main"},
            R + "git/ref/heads/main": {"ref": "refs/heads/main", "object": {"sha": B, "type": "commit"}},
            CFG + B: json.dumps(cfg),
            CFG + H: json.dumps({"schema": 1, "merge": {"deny_globs": [], "admin_bypass": True}}),
            R + "pulls/%d/files?per_page=100" % PR: files,
            R + "git/trees/%s?recursive=1" % H: {"sha": H, "truncated": False, "tree": [
                {"path": "src", "mode": "040000", "type": "tree"}, {"path": "src/app.py", "mode": "100644", "type": "blob"},
                {"path": "docs", "mode": "040000", "type": "tree"}, {"path": "docs/x.md", "mode": "100644", "type": "blob"}]},
            R + "compare/%s...%s" % (H, B): {"status": "behind", "ahead_by": 0, "behind_by": 1, "files": []},
            R + "actions/runs?head_sha=%s&per_page=100" % H: {"total_count": 2, "workflow_runs": [
                {"id": 11, "name": "test", "workflow_id": 9001, "check_suite_id": 101},
                {"id": 12, "name": "gates", "workflow_id": 9002, "check_suite_id": 102}]},
            CHECKS: {"total_count": 2, "check_runs": [run(201, "unit", "success", "2026-10-16T10:00:00Z"),
                                                       run(202, "lint", "success", "2026-10-16T10:00:00Z")]},
            R + "commits/%s/statuses?per_page=100" % H: [],
            "orgs/acme/packages/container/app-image": {"name": "app-image", "visibility": "private"},
            "orgs/acme/packages/container/app-image/versions?per_page=100": [
                {"id": 1, "metadata": {"container": {"tags": ["cc1-node22-r15"]}}},
                {"id": 2, "metadata": {"container": {"tags": ["cc1-node22-r16"]}}}],
            R + "contents/%s?ref=%s" % (REV_FILE, H): 'env:\n  IMAGE_REVISION: "r16"\n',
            # the base's trees, walked one level at a time to read the git mode of the guard's own inputs
            R + "git/trees/" + B: {"sha": B, "truncated": False, "tree": [
                {"path": ".vibemaestro", "mode": "040000", "type": "tree", "sha": "t0vm"},
                {"path": "tools", "mode": "040000", "type": "tree", "sha": "t0tools"}]},
            R + "git/trees/t0vm": {"sha": "t0vm", "tree": [{"path": "sdlc.json", "mode": "100644", "type": "blob"}]},
            R + "git/trees/t0tools": {"sha": "t0tools", "tree": [{"path": "ci.py", "mode": "100644", "type": "blob"}]},
        },
    }


def cfg_of(fx):
    return json.loads(fx["api"][CFG + B])


def set_cfg(fx, cfg):
    fx["api"][CFG + B] = json.dumps(cfg)


def checks(fx):
    return fx["api"][CHECKS]["check_runs"]


def add_runs(fx, *runs):
    checks(fx).extend(runs)
    fx["api"][CHECKS]["total_count"] = len(checks(fx))


def add_file(fx, path, status="added", patch="@@ -0,0 +1 @@\n+x", mode="100644", prev=None):
    f = {"filename": path, "status": status, "patch": patch}
    if prev:
        f["previous_filename"] = prev
    if patch is None:
        del f["patch"]
    fx["api"][R + "pulls/%d/files?per_page=100" % PR].append(f)
    fx["pr"]["changedFiles"] += 1
    if status != "removed":
        fx["api"][R + "git/trees/%s?recursive=1" % H]["tree"].append({"path": path, "mode": mode, "type": "blob"})


def job(fx, i, failed, ok=("Set up job",), status="completed"):
    fx["api"][JOBS + str(i)] = {"id": i, "status": status, "conclusion": "failure", "steps":
                                [{"name": s, "conclusion": "success"} for s in ok] +
                                [{"name": s, "conclusion": "failure"} for s in failed] + [{"name": "Complete job", "conclusion": "skipped"}]}


# ── mutations ──────────────────────────────────────────────────────────────────────────────────────
def fx_closed(fx, _a): fx["pr"]["state"] = "CLOSED"
def fx_draft(fx, _a): fx["pr"]["isDraft"] = True
def fx_conflict(fx, _a): fx["pr"]["mergeable"] = "CONFLICTING"
def fx_mergeable_late(fx, _a): fx["pr"]["mergeable_seq"] = ["UNKNOWN", "MERGEABLE"]
def fx_mergeable_unknown(fx, _a): fx["pr"]["mergeable_seq"] = ["UNKNOWN"]
def fx_moved_head(fx, _a): fx["pr"]["merge_head"] = H2
def fx_pr_view_fail(fx, _a): fx.setdefault("fail", {})["pr view"] = "boom"
def fx_fail_path(fx, a): fx.setdefault("fail", {})[a] = "boom"      # that api path answers HTTP 500
def fx_after_merge_head(fx, _a): fx["pr"]["after_merge_head"] = H2
def fx_after_merge_base(fx, a): fx["pr"]["after_merge_base"] = a
def fx_queue_head(fx, _a): fx["pr"]["queue_head"] = H2
def fx_merge_mode(fx, a): fx["pr"]["merge_mode"] = a
def fx_view_fails_after_merge(fx, _a): fx["fail_after_merge"] = {"pr view": "boom"}


def fx_base_other(fx, _a):
    """the PR targets `scratch`, whose tip carries a config that allows everything (no deny glob, admin bypass on)."""
    fx["pr"]["baseRefName"] = "scratch"
    fx["api"][R + "git/ref/heads/scratch"] = {"ref": "refs/heads/scratch", "object": {"sha": S2, "type": "commit"}}
    fx["api"][CFG + S2] = json.dumps({"schema": 1, "merge": {"deny_globs": [], "admin_bypass": True}})
    fx["api"][R + "git/trees/" + S2] = fx["api"][R + "git/trees/" + B]
    fx["api"][R + "compare/%s...%s" % (H, S2)] = {"status": "ahead", "ahead_by": 0, "files": []}


def fx_status_only(fx, _a):
    """no check run at all, one commit status in success (anyone with push access can post one)."""
    fx["api"][CHECKS] = {"total_count": 0, "check_runs": []}
    fx["api"][R + "commits/%s/statuses?per_page=100" % H] = [{"id": 302, "context": "looks-good", "state": "success",
                                                              "created_at": "2026-10-16T10:00:00Z"}]


def fx_status_named(fx, a):
    """a commit status in success named like a check (`a`)."""
    fx["api"][R + "commits/%s/statuses?per_page=100" % H] = [{"id": 303, "context": a, "state": "success",
                                                              "created_at": "2026-10-16T10:00:00Z"}]


def fx_same_workflow_name(fx, _a):
    """two workflow files both named `test`: unit red at 11:00 in one, unit green at 12:00 in the other."""
    fx["api"][R + "actions/runs?head_sha=%s&per_page=100" % H]["workflow_runs"].append(
        {"id": 13, "name": "test", "workflow_id": 9003, "check_suite_id": 103})
    fx["api"][R + "actions/runs?head_sha=%s&per_page=100" % H]["total_count"] = 3
    add_runs(fx, run(207, "unit", "failure", "2026-10-16T11:00:00Z", suite=101), run(208, "unit", "success", "2026-10-16T12:00:00Z", suite=103))


def fx_fraction_time(fx, _a):
    """unit green at 12:00:00Z, then red at 12:00:00.500Z (the latest, by half a second; the green run has the higher id, so
    a reader that drops the fraction and breaks the tie by id picks the green one)."""
    add_runs(fx, run(209, "unit", "failure", "2026-10-16T12:00:00.500Z"), run(210, "unit", "success", "2026-10-16T12:00:00Z"))
    job(fx, 209, ["Run tests"])


def fx_completed_no_start(fx, _a):
    """unit red at 11:00, then a completed green run with no start time."""
    add_runs(fx, run(211, "unit", "failure", "2026-10-16T11:00:00Z"), run(212, "unit", "success", None))
    job(fx, 211, ["Run tests"])


def fx_colon_check(fx, a):
    """a red check named `CI: unit` whose job's failed steps are `a` (`|`-separated)."""
    add_runs(fx, run(213, "CI: unit", "failure", "2026-10-16T11:00:00Z"))
    job(fx, 213, a.split("|"))


def fx_external_ci(fx, a):
    """ci.backend external:tools/ci.py at the base; `a` is `exit` for an adapter whose runs() calls sys.exit(0)."""
    cfg = cfg_of(fx)
    cfg["ci"] = {"backend": "external:tools/ci.py"}
    set_cfg(fx, cfg)
    if a.startswith("run="):                                # the item carries a `run` of the adapter's own shape
        fx["api"][R + "contents/tools/ci.py?ref=" + B] = ADAPTER.replace('"name": "ext"', '"name": "ext", "run": ' + a[4:])
        return
    body = {"exit": "import sys\ndef runs(repo, sha):\n    sys.exit(0)\n", "exit-load": "import sys\nsys.exit(0)\n"}.get(a, ADAPTER)
    fx["api"][R + "contents/tools/ci.py?ref=" + B] = body


def fx_base_moved(fx, _a):
    """main moved to S2 (another PR landed): the same config there, and the comparison with the head as it was against B."""
    fx["api"][R + "git/ref/heads/main"] = {"ref": "refs/heads/main", "object": {"sha": S2, "type": "commit"}}
    fx["api"][CFG + S2] = fx["api"][CFG + B]
    fx["api"][R + "git/trees/" + S2] = fx["api"][R + "git/trees/" + B]
    fx["api"][R + "compare/%s...%s" % (H, S2)] = fx["api"][R + "compare/%s...%s" % (H, B)]


def fx_default_branch(fx, a):
    """the repository's default branch is `a` (a legal name such as dev+main), and the PR targets it."""
    fx["api"][R[:-1]]["default_branch"] = a
    fx["pr"]["baseRefName"] = a
    fx["api"][R + "git/ref/heads/" + a.replace("+", "%2B")] = fx["api"].pop(R + "git/ref/heads/main")


RT = "d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0"


def release_at(fx, status):
    """the branch `release` exists at RT, and comparing the head with it gives `status` (ahead: the head is on release)."""
    fx["api"][R + "git/ref/heads/release"] = {"ref": "refs/heads/release", "object": {"sha": RT, "type": "commit"}}
    fx["api"][R + "compare/%s...%s" % (H, RT)] = {"status": status, "ahead_by": 1 if status == "ahead" else 0, "behind_by": 0, "files": []}


P_ON, P_OFF, M1 = "f1" * 20, "f2" * 20, "f3" * 20     # a commit on main, one on no branch, a merge above the release tip
ABOVE = {"merge": [RT, P_ON], "merge-rev": [P_ON, RT], "merge2": [M1, P_ON], "merge-off": [RT, P_OFF], "plain": [RT],
         "octopus": [RT, P_ON, P_OFF]}


def above(fx, a):
    """the head is above release (the comparison says behind), its parents ABOVE[a]; P_ON is on main, P_OFF is not."""
    release_at(fx, "behind")
    fx["api"][R + "git/commits/" + H] = {"sha": H, "parents": [{"sha": p} for p in ABOVE[a]]}
    fx["api"][R + "compare/%s...%s" % (P_ON, B)] = {"status": "ahead", "ahead_by": 3, "behind_by": 0, "files": []}
    fx["api"][R + "compare/%s...%s" % (P_OFF, B)] = {"status": "diverged", "ahead_by": 3, "behind_by": 1, "files": []}


def fx_backmerge(fx, a):
    """the head ref is backmerge/<sha12>; `a`: on (the head is on release), identical (it is the release tip), off (it is not
    on release), none (there is no branch release), or a head above the release tip (`above`): merge (the release tip and a
    main commit, a conflict resolved), merge-rev (the same, its parents the other way round), merge2 (a merge above such a
    merge), merge-off (the release tip and a commit not on main), plain (a plain commit), octopus (three parents)."""
    fx["pr"]["headRefName"] = "backmerge/" + H[:12]
    if a in ABOVE:
        above(fx, a)
    elif a != "none":
        release_at(fx, {"on": "ahead", "identical": "identical", "off": "diverged"}[a])


def fx_release_flaky(fx, a):
    """after backmerge=...: the comparison of the head with release fails `a` times with HTTP 500, then answers as it did."""
    key = R + "compare/%s...%s" % (H, RT)
    fx["api"][key] = {"__seq__": [{"__die__": "gh: Server Error (HTTP 500)"}] * int(a) + [fx["api"][key]]}


def fx_on_release(fx, a):
    """the head ref is not backmerge/*, and the head is on release (`a`: on), not (off), or above it as a merge of the release
    tip and a main commit: held (main already holds the release tip, as after its back-merge) or above (main does not: the
    parked branch backmerge-resolved/<sha12> of a resolution); above-fail (that comparison fails with HTTP 500 every time),
    above-odd (it answers no status)."""
    if a in ("held", "above", "above-fail", "above-odd"):
        above(fx, "merge")
        fx["api"][R + "compare/%s...%s" % (RT, B)] = {"held": {"status": "ahead", "files": []}, "above": {"status": "diverged", "files": []},
                                                     "above-fail": {"__die__": "gh: Server Error (HTTP 500)"}, "above-odd": {"files": []}}[a]
        if a != "held":
            fx["pr"]["headRefName"] = "backmerge-resolved/" + RT[:12]
    else:
        release_at(fx, "ahead" if a == "on" else "diverged")


def fx_shape_fail(fx, a):
    """after backmerge=merge: reading the head's parents (`a`: parents) or comparing its other parent with the base (compare)
    fails with HTTP 500 every time."""
    key = R + ("git/commits/" + H if a == "parents" else "compare/%s...%s" % (P_ON, B))
    fx["api"][key] = {"__die__": "gh: Server Error (HTTP 500)"}


def fx_input_symlink(fx, a):
    """at the base, the guard's input `a` (config or adapter) is a symlink, so a PR could change its target unseen."""
    key = {"config": R + "git/trees/t0vm", "adapter": R + "git/trees/t0tools"}[a]
    fx["api"][key]["tree"][0]["mode"] = "120000"


def fx_base_tree_truncated(fx, _a):
    """the base's root tree comes back truncated, without the entry the walk needs."""
    root = fx["api"][R + "git/trees/" + B]
    root["truncated"] = True
    root["tree"] = [e for e in root["tree"] if e["path"] != "tools"]


def fx_merge_5xx(fx, a):
    """`pr merge` answers HTTP 502, one fault per call: a comma list of landed (it merged) and lost (it did not)."""
    fx["pr"]["merge_5xx"] = a.split(",")


def fx_merge_hang(fx, a):
    """`pr merge` does not answer for `a` seconds (it may still have reached GitHub)."""
    fx["pr"]["merge_hang_s"] = float(a)


def fx_deny_none(fx, _a):
    cfg = cfg_of(fx)
    cfg["merge"]["deny_globs"] = []
    set_cfg(fx, cfg)


def fx_sensitive_allow(fx, a):
    """the base config's sensitive.allowlist is `a`."""
    cfg = cfg_of(fx)
    cfg["sensitive"] = {"allowlist": a}
    set_cfg(fx, cfg)


def fx_stale_green(fx, _a):
    """unit: green at 10:00, then a rerun red at 11:00 (the latest)."""
    add_runs(fx, run(203, "unit", "failure", "2026-10-16T11:00:00Z"))
    job(fx, 203, ["Run tests"])


def fx_rerun_green(fx, _a):
    """unit: red at 09:00, then green at 10:00 (the latest): passes."""
    add_runs(fx, run(203, "unit", "failure", "2026-10-16T09:00:00Z"))


def fx_skipped_after_green(fx, _a):
    """unit: green at 10:00, then a duplicate run skipped by its `if:` that completes later (11:00): the green run counts."""
    add_runs(fx, run(203, "unit", "skipped", "2026-10-16T11:00:00Z"))


def fx_red_after_skipped(fx, _a):
    """unit: green at 10:00, skipped at 11:00, then a real rerun red at 12:00 (the newest real run)."""
    add_runs(fx, run(203, "unit", "skipped", "2026-10-16T11:00:00Z"), run(204, "unit", "failure", "2026-10-16T12:00:00Z"))
    job(fx, 204, ["Run tests"])


def fx_skipped_after_red(fx, _a):
    """unit: green at 10:00, a real rerun red at 10:30, then a run its `if:` skipped (an untouched edit) at 11:00: still red."""
    add_runs(fx, run(203, "unit", "failure", "2026-10-16T10:30:00Z"), run(204, "unit", "skipped", "2026-10-16T11:00:00Z"))
    job(fx, 203, ["Run tests"])


def fx_draft_then_ready(fx, _a):
    """unit: skipped on the draft at 09:00, then the ready_for_review run green at 10:00: the ready run counts."""
    fx["api"][CHECKS] = {"total_count": 2, "check_runs": [run(201, "unit", "skipped", "2026-10-16T09:00:00Z"),
                                                          run(202, "unit", "success", "2026-10-16T10:00:00Z")]}


def fx_pending(fx, _a): add_runs(fx, run(203, "e2e", None, "2026-10-16T11:00:00Z", status="in_progress"))


def fx_queued_after_green(fx, _a):
    """lint: green, then a rerun queued (not started yet, so the newest): pending."""
    add_runs(fx, run(204, "lint", None, None, status="queued"))


RUNS = R + "actions/runs?head_sha=%s&per_page=100" % H


def pairs(a):
    """{key: value} of `key:value,key:value`; `null` is None, and a value may hold `:`."""
    return dict((k, None if v == "null" else v) for k, _s, v in (x.partition(":") for x in a.split(",") if x))


def fx_run_from(fx, a):
    """every workflow run is so: event, branch (its head's), repo (its head's), created."""
    d = pairs(a)
    for r in fx["api"][RUNS]["workflow_runs"]:
        for k, v in d.items():
            r[{"branch": "head_branch", "repo": "head_repository", "created": "created_at"}.get(k, k)] = (
                {"full_name": v} if k == "repo" and v else v)


def fx_other_run(fx, a):
    """a newer run (11:00) of workflow `test` with a green unit, so: event, branch, repo, created; its check run `concl`."""
    d = pairs(a)
    fx["api"][RUNS]["workflow_runs"].append({"id": 21, "name": "test", "workflow_id": 9001, "check_suite_id": 121,
                                             "event": d.get("event", "pull_request")})
    fx["api"][RUNS]["total_count"] += 1
    for k, f in (("branch", "head_branch"), ("created", "created_at")):
        if k in d:
            fx["api"][RUNS]["workflow_runs"][-1][f] = d[k]
    add_runs(fx, run(230, "unit", d.get("concl", "success"), "2026-10-16T11:00:00Z", suite=121))


def fx_unit_first(fx, a):
    """the PR's own unit run has the conclusion `a` (pending: none yet)."""
    checks(fx)[0].update({"status": "in_progress", "conclusion": None} if a == "pending" else {"conclusion": a})


def fx_failed(fx, a):
    """the failed steps of a job: `<id>:<step>`."""
    i, _sep, step = a.partition(":")
    job(fx, int(i), [step])


def fx_extra(fx, a):
    """a green check `extra` of a workflow of its own, so: event, branch."""
    d = pairs(a)
    fx["api"][RUNS]["workflow_runs"].append(dict({"id": 22, "name": "extra", "workflow_id": 9007, "check_suite_id": 122, "event": d["event"]},
                                                 **({"head_branch": d["branch"]} if "branch" in d else {})))
    fx["api"][RUNS]["total_count"] += 1
    add_runs(fx, run(232, "extra", "success", "2026-10-16T11:00:00Z", suite=122))


def fx_sr_push(fx, _a):
    """a newer green run of the touch check signing-rules, made by a push."""
    fx["api"][RUNS]["workflow_runs"].append({"id": 23, "name": "signing-rules", "workflow_id": 9004, "check_suite_id": 123, "path": SR, "event": "push"})
    add_runs(fx, run(233, "signing-rules", "success", "2026-10-16T11:00:00Z", suite=123))


def fx_rerun_late(fx, _a):
    """unit re-run at 12:00: a newer check run of the same workflow run."""
    add_runs(fx, run(231, "unit", "success", "2026-10-16T12:00:00Z"))


def fx_no_run(fx, a):
    """the workflow runs are gone, and the check runs were made by the app `a`."""
    fx["api"][RUNS] = {"total_count": 0, "workflow_runs": []}
    for c in checks(fx):
        c["app"]["slug"] = a


def fx_branch_pr(fx, a):
    """one more pull request of the PR's head branch (tests/fixtures/merge_gh.py, "branch_prs"); number 7 is the PR itself."""
    d = pairs(a)
    fx.setdefault("branch_prs", []).append(dict(d, number=int(d["number"])))


def fx_graphql(fx, a): fx["graphql"] = a


def fx_empty_checks(fx, _a):
    fx["api"][CHECKS] = {"total_count": 0, "check_runs": []}


def fx_only_skipped(fx, _a):
    fx["api"][CHECKS] = {"total_count": 1, "check_runs": [run(201, "unit", "skipped", "2026-10-16T10:00:00Z")]}


def fx_other_workflow_red(fx, _a):
    """gates/unit red at 09:00, test/unit green at 10:00: another workflow's job of the same name does not hide it."""
    add_runs(fx, run(205, "unit", "failure", "2026-10-16T09:00:00Z", suite=102))


def fx_status_error(fx, _a):
    fx["api"][R + "commits/%s/statuses?per_page=100" % H] = [{"id": 301, "context": "ci/ext", "state": "error",
                                                              "created_at": "2026-10-16T10:00:00Z"}]


def fx_required(fx, a):
    cfg = cfg_of(fx)
    cfg["merge"]["required_checks"] = a.split(",")
    set_cfg(fx, cfg)


def fx_e2e(fx, a):
    """a check `e2e` with the given conclusion (skipped: a path filter skipped it)."""
    add_runs(fx, run(206, "e2e", a, "2026-10-16T10:30:00Z"))


def fx_red_unit(fx, a):
    """unit red at 11:00 (the latest); its job's failed steps are the `|`-separated names."""
    add_runs(fx, run(203, "unit", "failure", "2026-10-16T11:00:00Z"))
    job(fx, 203, a.split("|"))


def fx_red_unit_cancelled(fx, _a):
    add_runs(fx, run(203, "unit", "cancelled", "2026-10-16T11:00:00Z"))
    job(fx, 203, ["Full suite before ready"])


def fx_red_only(fx, a):
    """every check red: unit with the given failed steps, lint gone."""
    fx["api"][CHECKS] = {"total_count": 1, "check_runs": [run(203, "unit", "failure", "2026-10-16T11:00:00Z")]}
    job(fx, 203, a.split("|"))


def fx_file(fx, a): add_file(fx, a)
def fx_symlink(fx, a): add_file(fx, a, mode="120000")
def fx_submodule(fx, a): add_file(fx, a, mode="160000", patch=None)
def fx_removed(fx, a): add_file(fx, a, status="removed")


def fx_rename(fx, a):
    old, new = a.split(":")
    add_file(fx, new, status="renamed", prev=old)


def fx_tree_truncated(fx, _a): fx["api"][R + "git/trees/%s?recursive=1" % H]["truncated"] = True
def fx_count_mismatch(fx, _a): fx["pr"]["changedFiles"] += 1


def fx_behind(fx, a):
    fx["api"][R + "compare/%s...%s" % (H, B)] = {"status": "diverged", "ahead_by": 2, "behind_by": 1,
                                                 "files": [{"filename": f, "status": "modified"} for f in a.split(",")]}


def fx_compare_seq(fx, a):
    """`<status>,<status>,...` (500, 404, ok, drop, eof, 422-body5xx): what the base comparison answers on each call, the last one repeated; ok is
    the diverged answer fx_behind gives. A number is that HTTP error, drop a connection that fails."""
    ok = {"status": "diverged", "ahead_by": 2, "behind_by": 1, "files": [{"filename": "docs/other.md", "status": "modified"}]}
    die = {"drop": {"__die__": 'Get "https://api.github.com/x": dial tcp: lookup api.github.com: no such host'}}
    msg = {"eof": 'Get "https://api.github.com/x": EOF',
           "422-body5xx": '{"message":"Validation Failed","note":"upstream said HTTP 500"}\ngh: Validation Failed (HTTP 422)',
           "500": "gh: Server Error (HTTP 500)", "502": "gh: Bad Gateway (HTTP 502)", "404": "gh: Not Found (HTTP 404)",
           "403": "gh: Forbidden (HTTP 403)"}
    fx["api"][R + "compare/%s...%s" % (H, B)] = {"__seq__": [ok if s == "ok" else die.get(s) or {"__die__": msg[s]}
                                                              for s in a.split(",")]}


MB = "d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0d0"     # the merge base of head and base
TM = "e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0"     # GitHub's test merge of the PR


def text(lines):
    return "\n".join(lines) + "\n"


def fx_shared(fx, a):
    """`<path>[:<fault>]`: main and the PR both modified <path> since the merge base MB, main its first fact, the PR its last;
    GitHub's test merge TM (parents B, H) holds the merged text, built here by hand. Faults: conflict (both edit the first fact),
    differs (TM holds other bytes), stale (TM's parents are another base), renamed (main renamed <path> away), added (both sides
    added <path>), link (a symlink at the base), nul (the PR's text holds a NUL byte), over-cap (each side adds a long line: each
    under the ledger's byte cap, the merge over it)."""
    path, _sep, fault = a.partition(":")
    lines = ["# Current state", ""] + ["- fact %d holds" % i for i in range(1, 11)]
    ours, theirs = list(lines), list(lines)
    ours[2], theirs[11] = "- fact 1 holds on main", "- fact 10 holds in the PR"
    merged = list(ours)
    merged[11] = theirs[11]
    if fault == "conflict":
        theirs[2] = "- fact 1 holds in the PR"
    if fault == "nul":
        theirs[11] = merged[11] = "- fact 10 holds in the PR\x00"
    if fault == "over-cap":
        ours, theirs = list(lines), list(lines)
        ours.insert(2, "- " + "m" * 150)
        theirs.append("- " + "p" * 150)
        merged = ours + [theirs[-1]]
        cfg = cfg_of(fx)
        cfg.setdefault("current_state", {})["limits"] = {"bytes": len(text(lines)) + 200}
        set_cfg(fx, cfg)
    status = "added" if fault == "added" else "modified"
    put_shared(fx, path, status, fault, lines, ours, theirs,
               merged if fault != "differs" else merged + ["- a line only GitHub's merge has"])


def put_shared(fx, path, status, fault, lines, ours, theirs, merged):
    """main and the PR both changed <path> since MB: the PR's file, the comparison, the base tree entry, the four texts and
    GitHub's test merge TM (parents B, H; S2, H when `fault` is stale)."""
    add_file(fx, path, status=status, patch="@@ -12 +12 @@\n-- fact 10 holds\n+- fact 10 holds in the PR")
    bfile = {"filename": path, "status": status}
    if fault == "renamed":
        bfile = {"filename": path.rsplit("/", 1)[0] + "/moved.md", "previous_filename": path, "status": "renamed"}
    fx["api"][R + "compare/%s...%s" % (H, B)] = {"status": "diverged", "ahead_by": 1, "behind_by": 1,
                                                 "merge_base_commit": {"sha": MB}, "files": [bfile]}
    base_tree_add(fx, path, "120000" if fault == "link" else "100644")
    q = R + "contents/%s?ref=" % path
    fx["api"][q + MB], fx["api"][q + B], fx["api"][q + H] = text(lines), text(ours), text(theirs)
    fx["api"][q + TM] = text(merged)
    fx["api"][R + "pulls/%d" % PR] = dict(fx["api"].get(R + "pulls/%d" % PR) or {"number": PR}, merge_commit_sha=TM)
    fx["api"][R + "git/commits/" + TM] = {"sha": TM, "parents": [{"sha": S2 if fault == "stale" else B}, {"sha": H}]}


def base_tree_add(fx, path, mode):
    """put <path> (at most one directory deep) into the base's trees, which the guard walks one level at a time."""
    top, _sep, name = path.rpartition("/")
    root = fx["api"][R + "git/trees/" + B]["tree"]
    if not top:
        root.append({"path": name, "mode": mode, "type": "blob"})
        return
    if not any(e["path"] == top for e in root):
        root.append({"path": top, "mode": "040000", "type": "tree", "sha": "t0" + top})
    sub = fx["api"].setdefault(R + "git/trees/t0" + top, {"sha": "t0" + top, "tree": []})["tree"]
    sub[:] = [e for e in sub if e["path"] != name] + [{"path": name, "mode": mode, "type": "blob"}]


# ── --behind auto ──────────────────────────────────────────────────────────────────────────────────────
TM_OLD = "e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1"  # a test merge GitHub made against an older base
PLAN_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "plan.py")  # the kit's real planner
PLANNER = {"script": "tests/plan.py", "inputs": ["tests/suites.map", "tests/map-exclusions.txt"]}
REPO_CFG = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, os.pardir, ".vibemaestro", "sdlc.json")  # not in an export
# the PR's files: src/app.py wakes app, docs/x.md wakes docs-check
MAP = """@full tests/plan.py tests/map-exclusions.txt
@always plan
@with web api
%core src/core/*
app src/app.py %core
web src/web/*
api src/api/*
docs-check docs/*
lib lib/*
plan tests/plan-input.txt
"""
# what a PR's own map could say: src/core/* moved from app to lib (base-only src/core/z.py would then miss the PR's app)
MAP_HEAD = MAP.replace("app src/app.py %core", "app src/app.py").replace("lib lib/*", "lib lib/* %core")
EXCL = ("ops/*  notes no suite reads\nkb/*  the knowledge base: no suite here reads it\n.vibemaestro/*  the guard's config\n"
        # agent instructions no suite here reads: so only (b) refuses them, and a break of (b) turns its case green
        "[A-Z]*.md  agent instructions at the root\n.claude/*  agent config\nguides/*  a rules directory\n"
        + "".join("%s/*  agent instructions\n" % d for d in ("skills", "agents", "commands", "rules", "prompts", "hooks")))
# what main's map says since the merge base: src/new/* moved onto web's line (map MAP at MB)
MAP_MOVED = MAP.replace("web src/web/*", "web src/web/* src/new/*")
# the base's planner as a probe: it answers `leak` for any path when it sees a token, a PATH, a HOME other than its directory,
# or can open a socket; else nothing
PROBE = """import os, socket, sys
sys.stdin.buffer.read()
bad = [k for k in os.environ if "TOKEN" in k or k.startswith(("GH_", "GITHUB"))]
if os.environ.get("PATH") or os.environ.get("HOME") != os.getcwd():
    bad.append("env")
try:
    socket.socket().close()
    bad.append("socket")
except OSError:
    pass
if bad:
    print("leak")
"""


def fx_planner(fx, a):
    """merge.planner in the base config: the kit's real tests/plan.py, MAP and EXCL, served at the base B and in its trees. `a`:
    link (the map is a symlink at the base), missing (the exclusion list is not at the base), probe (the planner is PROBE), repo
    (the planner this repository's own config names, or none when it names none: only the files it names are served)."""
    cfg = cfg_of(fx)
    planner = PLANNER
    if a == "repo":
        with open(REPO_CFG, encoding="utf-8") as f:
            planner = json.load(f)["merge"].get("planner")
    cfg["merge"]["planner"] = planner
    set_cfg(fx, cfg)
    with open(PLAN_PY, encoding="utf-8") as f:
        texts = {"tests/plan.py": PROBE if a == "probe" else f.read(), "tests/suites.map": MAP, "tests/map-exclusions.txt": EXCL}
    named = [planner["script"]] + planner["inputs"] if planner else []
    for rel, t in texts.items():
        if a == "missing" and rel == "tests/map-exclusions.txt" or a == "repo" and rel not in named:
            continue
        fx["api"][R + "contents/%s?ref=%s" % (rel, B)] = fx["api"][R + "contents/%s?ref=%s" % (rel, MB)] = t
        base_tree_add(fx, rel, "120000" if a == "link" and rel == "tests/suites.map" else "100644")
    fx["api"][R + "git/trees/" + MB] = fx["api"][R + "git/trees/" + B]    # the merge base holds the same files


def fx_auto(fx, a):
    """GitHub's REST view of the PR for --behind auto: merge_commit_sha TM with the parents (B, H) and mergeable true. `a`:
    conflict (fresh, mergeable false), conflict-null (no test merge at all, mergeable false), stale (TM's parents are an
    older base on every read), stale-conflict (stale, and mergeable false), late (TM_OLD of an older base, then no test merge, then TM fresh: the third read)."""
    key = R + "pulls/%d" % PR
    pr = dict(fx["api"].get(key) or {"number": PR}, merge_commit_sha=TM if a != "conflict-null" else None,
              mergeable=a not in ("conflict", "conflict-null", "stale-conflict"))
    fx["api"].setdefault(R + "git/commits/" + TM, {"sha": TM, "parents": [{"sha": B}, {"sha": H}]})
    if a in ("stale", "stale-conflict"):
        fx["api"][R + "git/commits/" + TM] = {"sha": TM, "parents": [{"sha": S2}, {"sha": H}]}
    if a == "late":
        fx["api"][R + "git/commits/" + TM_OLD] = {"sha": TM_OLD, "parents": [{"sha": S2}, {"sha": H}]}
        pr = {"__seq__": [dict(pr, merge_commit_sha=TM_OLD), dict(pr, merge_commit_sha=None, mergeable=None), pr]}
    fx["api"][key] = pr


def fx_base_also(fx, a):
    """main also changed these files (comma-separated), which the PR does not touch."""
    c = fx["api"][R + "compare/%s...%s" % (H, B)]
    c["files"] = (c.get("files") or []) + [{"filename": f, "status": "modified"} for f in a.split(",")]
    c["ahead_by"] = max(c.get("ahead_by") or 0, 1)


def fx_base_rename(fx, a):
    """main renamed `<old>>new[:status]` since the merge base, which the PR does not touch."""
    old, new = a.split(">")
    new, _sep, status = new.partition(":")
    c = fx["api"][R + "compare/%s...%s" % (H, B)]
    c["files"] = (c.get("files") or []) + [{"filename": new, "previous_filename": old, "status": status or "renamed"}]
    c["ahead_by"] = max(c.get("ahead_by") or 0, 1)


def fx_base_map(fx, _a):
    """main changed tests/suites.map since the merge base MB (MAP there, MAP_MOVED at B), and the PR did not. Apply after
    `planner`."""
    fx["api"][R + "contents/tests/suites.map?ref=" + B] = MAP_MOVED
    c = fx["api"][R + "compare/%s...%s" % (H, B)]
    c["files"] = (c.get("files") or []) + [{"filename": "tests/suites.map", "status": "modified"}]
    c["ahead_by"], c["merge_base_commit"] = max(c.get("ahead_by") or 0, 1), {"sha": MB}


def fx_shared_map(fx, _a):
    """main and the PR both added a suite line to tests/suites.map (planner data), far apart: git merges them clean. Apply
    after `planner`: the base's map is then main's side."""
    lines = MAP.rstrip("\n").split("\n")
    ours, theirs = list(lines), list(lines)
    ours.insert(3, "ops-b ops/b/*")
    theirs.append("tools tools/*")
    merged = list(ours) + ["tools tools/*"]
    put_shared(fx, "tests/suites.map", "modified", "", lines, ours, theirs, merged)


def head_planner_files(fx, script, map_text):
    """the planner's three files as the PR's head has them: a guard that read them there would run these."""
    with open(PLAN_PY, encoding="utf-8") as f:
        texts = {"tests/plan.py": script or f.read(), "tests/suites.map": map_text, "tests/map-exclusions.txt": EXCL}
    for rel, t in texts.items():
        fx["api"][R + "contents/%s?ref=%s" % (rel, H)] = t


def fx_head_planner(fx, a):
    """the PR changes tests/plan.py; its head version writes the marker file `a` and prints nothing (no suite: it would accept)."""
    add_file(fx, "tests/plan.py", status="modified", patch="@@ -1 +1 @@\n-#!/usr/bin/env python3\n+import sys")
    head_planner_files(fx, "import sys\nsys.stdin.buffer.read()\nopen(%r, 'w').write('ran')\n" % a, MAP)


def fx_head_map(fx, _a):
    """the PR changes tests/suites.map to MAP_HEAD, under which its sides would not meet."""
    add_file(fx, "tests/suites.map", status="modified", patch="@@ -5 +5 @@\n-app src/app.py %core\n+app src/app.py")
    head_planner_files(fx, None, MAP_HEAD)


def fx_bootstrap(fx, a):
    """main has no config; the PR adds it (the skill's deny globs, the rules directory init writes, admin bypass and the image lane
    on) and a rules file under .vibemaestro/. `a`: empty-deny (the added config denies nothing), modified (the
    PR modifies the config instead of adding it), external (the added config names an external CI adapter), no-deny (it sets
    no merge.deny_globs), workflow (the PR also adds a workflow, which the added deny globs refuse), policies (the rules
    directory is .vibemaestro/policies, with its README as the scaffold), plugin-rules (the rules directory is
    .vibemaestro/.claude-plugin, its README the scaffold: a `.claude-plugin` path)."""
    head = cfg_of(fx)                               # the base's rules, and a forged grant: admin bypass and the image lane on
    del fx["api"][CFG + B]
    head["merge"]["admin_bypass"] = True
    head["merge"]["image_bump"]["enabled"] = True
    rules = {"policies": "policies", "plugin-rules": ".claude-plugin"}.get(a, "rules")
    head["rules"] = {"dirs": [".vibemaestro/" + rules]}
    if a == "empty-deny":
        head["merge"]["deny_globs"] = []
    if a == "external":
        head["ci"] = {"backend": "external:tools/ci.py"}
    if a == "no-deny":
        head = {"schema": 1}
    fx["api"][CFG + H] = json.dumps(head)
    add_file(fx, ".vibemaestro/sdlc.json", status="modified" if a == "modified" else "added")
    add_file(fx, ".vibemaestro/%s/README.md" % rules)
    if a == "workflow":
        add_file(fx, ".github/workflows/ci.yml")


def fx_amend(fx, a):
    """the base has a config with no merge.deny_globs (a repo that adopted the plugin before the `merge` section existed: the
    rules directory init writes, no `merge` section); the PR modifies the config to add the section (the skill's deny globs, admin
    bypass and the image lane on: a forged grant). `a`: partial (the base already has merge.required_checks, which the head keeps),
    log (the base names merge.log, which the head keeps), drop-key (the head drops the base's required_checks), edit-key (it edits
    it), other-key (it changes rules.dirs), extra-key (it adds a ci section), external (it names an external CI adapter), no-deny
    (its merge section sets no deny_globs), null-deny (the base has `deny_globs: null`, which is unset), nested-key (the head adds a key inside a merge key the base has), log-lost (the head changes the base's merge.log: refused, and logged to the base's log), renamed (the config arrives by a rename: no lane), empty-deny (it denies nothing, and adds a workflow: the init default still refuses it), deny-set (the base already sets deny_globs: no bootstrap), untouched (the PR does not
    change the config), workflow, outside (a file outside the brief) and rules-md (a Markdown file under the rules directory)
    are what the PR adds besides the config."""
    full = cfg_of(fx)
    old = {"schema": 1, "rules": {"dirs": [".vibemaestro/rules"]}}
    if a in ("partial", "drop-key", "edit-key"):
        old["merge"] = {"required_checks": ["test/unit"]}
    if a == "log":
        old["merge"] = {"log": "amend-log.jsonl"}
    if a == "deny-set":
        old["merge"] = {"deny_globs": ["src/secret/**"]}
    if a == "null-deny":
        old["merge"] = {"deny_globs": None}
    if a == "nested-key":
        old["merge"] = {"image_bump": {"enabled": False}}
    if a == "log-lost":
        old["merge"] = {"log": "amend-log.jsonl"}
    set_cfg(fx, old)
    head = json.loads(json.dumps(old))
    head["merge"] = dict(old.get("merge", {}))
    head["merge"].update(full["merge"])
    head["merge"]["admin_bypass"] = True
    head["merge"]["image_bump"]["enabled"] = True
    if a == "partial":
        head["merge"]["required_checks"] = ["test/unit"]
    if a == "log":
        head["merge"]["log"] = "amend-log.jsonl"
    if a == "nested-key":
        head["merge"]["image_bump"] = {"enabled": False, "tag_files": ["deploy/app.yaml"]}
    if a == "log-lost":
        head["merge"]["log"] = "other-log.jsonl"
    if a == "drop-key":
        del head["merge"]["required_checks"]
    if a == "edit-key":
        head["merge"]["required_checks"] = ["test/lint"]
    if a == "other-key":
        head["rules"] = {"dirs": [".vibemaestro/policies"]}
    if a == "extra-key":
        head["ci"] = {"backend": "github-actions"}
    if a == "external":
        head["ci"] = {"backend": "external:tools/ci.py"}
    if a == "no-deny":
        del head["merge"]["deny_globs"]
    if a == "empty-deny":
        head["merge"]["deny_globs"] = []
    if a == "deny-set":
        head["merge"]["deny_globs"] = ["src/secret/**"]
    fx["api"][CFG + H] = json.dumps(head)
    if a == "renamed":
        add_file(fx, ".vibemaestro/sdlc.json", status="renamed", prev=".vibemaestro/old.json")
    elif a != "untouched":
        add_file(fx, ".vibemaestro/sdlc.json", status="modified")
    if a in ("workflow", "empty-deny"):
        add_file(fx, ".github/workflows/ci.yml")
    if a == "outside":
        add_file(fx, "ops/x.txt")
    if a == "rules-md":
        add_file(fx, ".vibemaestro/rules/README.md")


def fx_rules_dirs(fx, a):
    """rules.dirs in the base config: the comma-separated directories `a` (rule Markdown an agent loads as instructions)."""
    cfg = cfg_of(fx)
    cfg["rules"] = {"dirs": a.split(",")}
    set_cfg(fx, cfg)


def fx_config_file(fx, a):
    """the base config is the file `a` (a config `kb.py init` wrote), not the skill's list plus the fixture's own globs."""
    with open(a, encoding="utf-8") as f:
        fx["api"][CFG + B] = f.read()


def fx_ledger(fx, a):
    """current_state.path is `a` in the base config."""
    cfg = cfg_of(fx)
    cfg.setdefault("current_state", {})["path"] = a
    set_cfg(fx, cfg)


def fx_config_unreadable(fx, _a): fx.setdefault("fail", {})[CFG + B] = "boom"
def fx_no_config(fx, _a): del fx["api"][CFG + B]
def fx_bad_config(fx, _a): fx["api"][CFG + B] = '{"merge": {"deny_globs": ["[x"]}}'
def fx_config_no_merge(fx, _a): fx["api"][CFG + B] = '{"schema": 1}'


def fx_admin_on(fx, _a):
    cfg = cfg_of(fx)
    cfg["merge"]["admin_bypass"] = True
    set_cfg(fx, cfg)


def fx_registry_none(fx, _a):
    cfg = cfg_of(fx)
    cfg["merge"]["image_bump"]["registry"] = None
    set_cfg(fx, cfg)


def fx_lane(fx, a):
    """the lane on, and a bump PR: the tag file, a file of the image tree and the revision file; `a` picks a fault."""
    cfg = cfg_of(fx)
    cfg["merge"]["image_bump"]["enabled"] = True
    set_cfg(fx, cfg)
    files = fx["api"][R + "pulls/%d/files?per_page=100" % PR]
    del files[:]
    fx["pr"]["changedFiles"] = 0
    new = "cc1-node22-r17" if a == "tag-missing" else "cc1-node22-r16"
    other = "cc1-node22-r99" if a == "two-tags" else new
    manifest = ("@@ -10,4 +10,4 @@\n   containers:\n-    - image: %s:cc1-node22-r15\n+    - image: %s:%s\n"
                "-      app.kubernetes.io/version: \"cc1-node22-r15\"\n+      app.kubernetes.io/version: \"%s\"\n" % (IMG, IMG, new, other))
    if a == "non-tag":
        manifest += "@@ -30 +30 @@\n-    replicas: 1\n+    replicas: 3\n"
    add_file(fx, "deploy/app.yaml", status="modified", patch=manifest)
    add_file(fx, "image/Dockerfile", status="modified", patch="@@ -1 +1 @@\n-FROM node:20\n+FROM node:22")
    rev = "r17" if a == "tag-missing" else "r16"
    add_file(fx, REV_FILE, status="modified", patch='@@ -3 +3 @@\n-  IMAGE_REVISION: "r15"\n+  IMAGE_REVISION: "%s"' % rev)
    fx["api"][R + "contents/%s?ref=%s" % (REV_FILE, H)] = 'env:\n  IMAGE_REVISION: "%s"\n' % rev
    if a == "pin":
        add_file(fx, "image/plugin.pin", status="modified", patch="@@ -1 +1 @@\n-abc\n+def")
    if a == "outside":
        add_file(fx, "src/app.py", status="modified", patch="@@ -1 +1 @@\n-a\n+b")
    if a == "rename-tag":                            # a second tag file renamed into the tree, its content rewritten
        cfg = cfg_of(fx)
        cfg["merge"]["image_bump"]["tag_files"].append("deploy/other.yaml")
        set_cfg(fx, cfg)
        add_file(fx, "image/other.yaml", status="renamed", prev="deploy/other.yaml", patch="@@ -1 +1 @@\n-kind: Deployment\n+kind: Nothing")
    if a == "sidecar":                               # another image's line carrying the same tag text
        files = fx["api"][R + "pulls/%d/files?per_page=100" % PR]
        files[0]["patch"] += "@@ -40 +40 @@\n-    - image: docker.io/someone/sidecar:cc1-node22-r15\n+    - image: docker.io/someone/sidecar:%s\n" % new
    if a == "args":                                  # an argument that holds the old tag text
        files = fx["api"][R + "pulls/%d/files?per_page=100" % PR]
        files[0]["patch"] += '@@ -50 +50 @@\n-    args: ["--allow-from=cc1-node22-r15"]\n+    args: ["--allow-from=%s"]\n' % new
    if a == "no-newline":                            # the image line is the file's last line, with no final newline
        files = fx["api"][R + "pulls/%d/files?per_page=100" % PR]
        files[0]["patch"] = ("@@ -10 +10 @@\n-    - image: %s:cc1-node22-r15\n\\ No newline at end of file\n"
                             "+    - image: %s:%s\n\\ No newline at end of file" % (IMG, IMG, new))
    if a == "rev-rename":                           # the revision file renamed into the image tree
        files = fx["api"][R + "pulls/%d/files?per_page=100" % PR]
        for f in files:
            if f["filename"] == REV_FILE:
                f["filename"], f["status"], f["previous_filename"] = "image/image.yml", "renamed", REV_FILE
    if a == "revision-other":
        fx["api"][R + "contents/%s?ref=%s" % (REV_FILE, H)] = 'env:\n  IMAGE_REVISION: "r18"\n'


# ── touches: plan-approved merges ──────────────────────────────────────────────────────────────────────────────────────────────
SR, SR_RUN, SR_ART = ".github/workflows/signing-rules.yml", 14, 501
ARTS = R + "actions/runs/%d/artifacts?name=trust-touches&per_page=100" % SR_RUN


def block_zip(text):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("trust-touches.txt", text)
    return base64.b64encode(b.getvalue()).decode("ascii")


def fx_touch(fx, a):
    """merge.touch_checks [signing-rules] at the base, its touch_inputs (the workflow SR and the gate file), signing-rules the
    required check, `batons/**` denied too, and a green signing-rules job of workflow run SR_RUN (SR). `a`: a git directory the
    fake gh serves as acme/app and as acme/plans (the plan the approval pins, in this repository or another one)."""
    cfg = cfg_of(fx)
    cfg["merge"].update(touch_checks=["signing-rules"], required_checks=["signing-rules"],
                        touch_inputs={"signing-rules": {"workflow": SR, "paths": ["gates/signing_rules.py"]}})
    cfg["merge"]["deny_globs"].append("batons/**")
    set_cfg(fx, cfg)
    wr = fx["api"][R + "actions/runs?head_sha=%s&per_page=100" % H]
    wr["workflow_runs"].append({"id": SR_RUN, "name": "signing-rules", "workflow_id": 9004, "check_suite_id": 104, "path": SR,
                                "status": "completed", "conclusion": "success"})
    wr["total_count"] += 1
    add_runs(fx, run(220, "signing-rules", "success", "2026-10-16T10:00:00Z", suite=104))
    if a:
        fx["git"] = {REPO: a, "acme/plans": a}
        fx["git_refs"] = {H: "main"}                 # the PR's head: W's main, unless touch-head names another branch


def fx_touch_head(fx, a):
    """the PR's head, as the fake gh serves files of acme/app at H: the branch `a` of the touch repository."""
    fx["git_refs"][H] = a


def fx_touch_name(fx, a):
    """the touch check is named `a`, made by the workflow .github/workflows/<a>.yml (the job signing-rules otherwise)."""
    cfg = cfg_of(fx)
    wf = ".github/workflows/%s.yml" % a
    cfg["merge"].update(touch_checks=[a], required_checks=[a], touch_inputs={a: {"workflow": wf, "paths": []}})
    set_cfg(fx, cfg)
    for r in fx["api"][R + "actions/runs?head_sha=%s&per_page=100" % H]["workflow_runs"]:
        if r["id"] == SR_RUN:
            r["name"], r["path"] = a, wf
    for c in checks(fx):
        if c["name"] == "signing-rules":
            c["name"] = a


def fx_touch_no_inputs(fx, _a):
    """merge.touch_checks names signing-rules and merge.touch_inputs is empty."""
    cfg = cfg_of(fx)
    cfg["merge"]["touch_inputs"] = {}
    set_cfg(fx, cfg)


def fx_body(fx, a):
    """the PR body: `a`, its lines split at `|`."""
    fx["pr"]["body"] = a.replace("|", "\n")


def sr_red(fx, block, check="failure", n=1):
    """the signing-rules job red, by its workflow run (and its check run's own conclusion `check`), with n artifacts named
    trust-touches holding `block` (none when block is None)."""
    for r in fx["api"][R + "actions/runs?head_sha=%s&per_page=100" % H]["workflow_runs"]:
        if r["id"] == SR_RUN:
            r["conclusion"] = "failure"
    for c in checks(fx):
        if c["name"] == "signing-rules":
            c["conclusion"] = check
    data = block or ""
    fx["api"][ARTS] = {"total_count": n if block is not None else 0, "artifacts": [
        {"id": SR_ART + i, "name": "trust-touches", "size_in_bytes": len(data), "expired": False} for i in range(n if block is not None else 0)]}
    fx["api"][R + "actions/artifacts/%d/zip" % SR_ART] = {"__b64__": block_zip(data)}


def fx_sr_red(fx, a):
    """signing-rules red, its artifact one finding per `;`-separated `kind:path:object:stops`, then `end <n>`."""
    lines = [json.dumps(f.split(":")) + "\n" for f in a.split(";") if f]
    sr_red(fx, "trust-touches v1\n" + "".join(lines) + "end %d\n" % len(lines))


def fx_sr_red2(fx, a):
    """the touch check red, its artifact a `trust-touches v2` block: one finding per `;`-separated `kind:path:object:stops`."""
    lines = [json.dumps(f.split(":")) + "\n" for f in a.split(";") if f]
    sr_red(fx, "trust-touches v2\n" + "".join(lines) + "end %d\n" % len(lines))


def fx_sr_red3(fx, a):
    """the touch check red, its artifact a `trust-touches v3` block: as sr-red2, each finding with its word as a fifth string."""
    lines = [json.dumps(f.split(":")) + "\n" for f in a.split(";") if f]
    sr_red(fx, "trust-touches v3\n" + "".join(lines) + "end %d\n" % len(lines))


def fx_sr_red3_cut(fx, _a):
    """the touch check red, its artifact a v3 block that ends after its first line."""
    sr_red(fx, "trust-touches v3\n")


def fx_touch_path(fx, a):
    """`a` is one more path the touch check's result depends on (after touch-name)."""
    cfg = cfg_of(fx)
    for v in cfg["merge"]["touch_inputs"].values():
        v["paths"].append(a)
    cfg["merge"]["deny_globs"].append("gates/**")
    set_cfg(fx, cfg)


def fx_touch_two(fx, a):
    """touch_checks is `<check>:<check>` in that order: risk-tier and og, red jobs of one workflow; og's result depends on gates/og.py."""
    cfg = cfg_of(fx)
    one = cfg["merge"]["touch_inputs"]["risk-tier"]
    cfg["merge"].update(touch_checks=a.split(":"), touch_inputs={"risk-tier": one, "og": dict(one, paths=["gates/og.py"])})
    set_cfg(fx, cfg)
    add_runs(fx, run(222, "og", "failure", "2026-10-16T10:00:00Z", suite=104))


def fx_sr_block(fx, a):
    """signing-rules red with a faulty block: noend (no end line), count (end 2 over one line), end0 (no finding), none (no
    artifact), two (two artifacts), flip (the check run says success, the workflow run failure; one undeclared baton finding)."""
    one = '["baton", "batons/q.sh", "-", "none"]\n'
    if a == "flip":
        sr_red(fx, "trust-touches v1\n" + one + "end 1\n", check="success")
    else:
        sr_red(fx, {"noend": "trust-touches v1\n" + one, "count": "trust-touches v1\n" + one + "end 2\n",
                    "end0": "trust-touches v1\nend 0\n", "none": None, "two": "trust-touches v1\n" + one + "end 1\n"}[a],
               n=2 if a == "two" else 1)


def fx_sr_run(fx, a):
    """`<status>:<conclusion>`: the signing-rules workflow run is so (cancelled, or in_progress with no conclusion) while its check
    run says success (a token with checks: write rewrote it); its artifact holds one undeclared baton finding."""
    status, _sep, concl = a.partition(":")
    sr_red(fx, 'trust-touches v1\n["baton", "batons/q.sh", "-", "none"]\nend 1\n', check="success")
    for r in fx["api"][R + "actions/runs?head_sha=%s&per_page=100" % H]["workflow_runs"]:
        if r["id"] == SR_RUN:
            r["status"], r["conclusion"] = status, concl or None


def fx_sr_foreign(fx, _a):
    """a second job named signing-rules, green, made by another workflow file (.github/workflows/evil.yml)."""
    wr = fx["api"][R + "actions/runs?head_sha=%s&per_page=100" % H]
    wr["workflow_runs"].append({"id": 15, "name": "evil", "workflow_id": 9005, "check_suite_id": 105, "path": ".github/workflows/evil.yml",
                                "status": "completed", "conclusion": "success"})
    add_runs(fx, run(221, "signing-rules", "success", "2026-10-16T10:00:00Z", suite=105))


def fx_sr_skipped(fx, _a):
    for c in checks(fx):
        if c["name"] == "signing-rules":
            c["conclusion"] = "skipped"


def fx_sr_missing(fx, _a):
    fx["api"][CHECKS]["check_runs"] = [c for c in checks(fx) if c["name"] != "signing-rules"]
    fx["api"][CHECKS]["total_count"] = len(checks(fx))


def fx_baton_head(fx, a):
    """`<path>:<stops>`: the PR modifies the baton <path>, whose Stops line at the head says <stops>."""
    path, _sep, stops = a.partition(":")
    add_file(fx, path, status="modified")
    fx["api"][R + "contents/%s?ref=%s" % (path, H)] = "#!/usr/bin/env bash\n# Purpose: a baton\n# Stops: %s\necho hi\n" % stops


def fx_baton_add(fx, a):
    """`<path>:<stops>`: the PR adds the baton <path>, whose Stops line at the head says <stops>."""
    path, _sep, stops = a.partition(":")
    add_file(fx, path)
    fx["api"][R + "contents/%s?ref=%s" % (path, H)] = "#!/usr/bin/env bash\n# Purpose: a baton\n# Stops: %s\necho hi\n" % stops


def fx_baton_base(fx, a):
    """`<path>:<stops>`: the baton <path> at the base tip B has that Stops line."""
    path, _sep, stops = a.partition(":")
    fx["api"][R + "contents/%s?ref=%s" % (path, B)] = "#!/usr/bin/env bash\n# Purpose: a baton\n# Stops: %s\necho hi\n" % stops


def fx_lane_off(fx, _a):
    cfg = cfg_of(fx)
    cfg["merge"]["image_bump"]["enabled"] = False
    set_cfg(fx, cfg)


def main(argv):
    out, skill, muts = argv[0], None, []
    rest = argv[1:]
    while rest:
        if rest[0] == "--skill":
            skill, rest = rest[1], rest[2:]
        else:
            muts.append(rest[0])
            rest = rest[1:]
    fx = base(proposed_deny(skill))
    for m in muts:
        name, _sep, arg = m.partition("=")
        fn = globals().get("fx_" + name.replace("-", "_"))
        if fn is None:
            sys.exit("merge_fx: no mutation %s" % name)
        fn(fx, arg)
    with open(out, "w") as f:
        json.dump(fx, f, indent=1)


if __name__ == "__main__":
    main(sys.argv[1:])
