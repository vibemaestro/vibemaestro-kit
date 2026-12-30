#!/usr/bin/env python3
"""The guarded merge: merge one pull request only when every condition holds.

    merge_guard.py --repo <owner/name> --pr <n> --head <full sha> (--brief <file> | --allow <glob,glob>)...
                   [--base <branch>] [--accept '<check>:<step prefix>']... [--behind-ok <glob,glob>]...
                   [--behind-ok-clean <docs glob,docs glob>]... [--behind auto]
                   [--require-image <tag|reference>] [--image-bump] [--admin] [--merge [--expect-plan <file>] | --status]

Dry run by default: it prints one line per condition (`ok`, `FAIL`, `n/a`, `??` for could not tell), once deny has read the
files a line `trust-files: denied <paths>; floor <paths>` (each uncut, `none` for none; floor: what `touches` says no plan
signature covers, the floor; kit:owner-merge puts it on the owner's card), where a red touch check's block is `trust-touches v3` a
line `touch-words: ` with the gate's words counted (kit:owner-merge's plan line carries it), and, when all hold, the `merge-plan:` line. `--merge` then merges once, through `gh pr merge --squash --match-head-commit <head>` (`--merge`, a merge
commit, in the back-merge lane below), so a push between the check and the merge makes GitHub refuse it; with `--expect-plan <file>` it first refuses a plan line other than the one in the
file (the signed plan, which the kit baton passes), and it reads the PR's base again just before the merge call (gh pins the
head, not the base). A merge call that fails with anything but GitHub's refusal (a 5xx, a timeout, a dropped connection) may have landed: the PR,
read back, decides (merged at the head into the base: merged; open there: one more call; else the state is unknown), and a stop
from there is logged merge-pending. `--status` only reads the PR's state (`merged <sha>`, `queued` for an auto-merge request, `pending` when a
merge run of this head was left pending and none merged since, else `open` or `closed`; then the head; rc 2 when the base config
or the merge log cannot be read).
`--help`, alone, prints the usage (rc 0); with other arguments it is misuse. The coordinator runs it as the kit baton
`kit:merge-pr` (batons/merge-pr.sh): the baton's rehearse is this dry run, its run this `--merge`.

`merge.*` and `ci.backend` are read through the GitHub API, wherever this runs, by the same loader as every gate, at the tip of
the branch the guard merges into: `--base`, else the repository's default branch (never the branch the PR names), so a PR cannot
widen its own rules or pick its own adapter code. `merge.deny_globs` unset is rc 65: the guard refuses to run until the repo says
which paths it refuses (an empty list is a valid answer). Bootstrap, the one exception: when the base has no config file at all
and the PR adds `.vibemaestro/sdlc.json` (status added), that file is read at the PR's head for this one merge (printed, logged
and in the plan line as `bootstrap`); it must set `merge.deny_globs` and name no `external:` adapter (else rc 65), `--admin`,
`--image-bump` and `--require-image` are rc 64, deny adds the init default (sdlc_config.merge_deny_floor: MERGE_DENY_DEFAULT plus each `rules.dirs` folder of the added config under
`.vibemaestro/`) to the PR's globs and
lets through only the config and Markdown files under its `.vibemaestro/` rules directory, and the brief applies as always.
The same lane, over a base that HAS a config which sets no `merge.deny_globs` (no `merge` section, or one without it): the PR that
changes `.vibemaestro/sdlc.json` in place (status modified) is read at its head under every check above (it must set
`merge.deny_globs` and name no `external:` adapter, else rc 65), and it may only ADD the merge section: every key outside `merge`
is the base's and every `merge` key the base file has keeps its value (else rc 65, the keys named), so this one PR cannot change
what judges it. Deny lets through only that config file (the base owns its rules directory), the merge log is the base config's,
and the run, the log and the plan line say `bootstrap` as above. Any other PR against that base, and a PR that changes the config
without setting `merge.deny_globs`, is rc 65 as before; a base that sets `merge.deny_globs` is never bootstrap.

Conditions:
  open, not-draft    the PR is open and not a draft
  head               its head is the --head the worker reported (the full SHA: a short prefix can be ground)
  base               it targets the branch the guard merges into (--base, else the repository's default branch)
  checks             the latest run per check (kind, app, workflow id, name; by parsed start time, a run not started yet is
                     the newest, a completed run without a readable start time is red; a skipped run never outranks a run
                     that is not skipped) is green; skipped and neutral are ignored; a commit status can only be red (anyone with
                     push access can post one); a red check run passes only through --accept: its conclusion is failure and EVERY
                     failed step of its job starts with an accepted prefix of that exact check name, as whole words; with
                     merge.required_checks empty, at least one green check run (an empty list is red)
  required           each name in merge.required_checks (a check name, or <workflow>/<name>) has a latest check run, and every
                     latest check run of that name is a success
  run-base           each check run relied on judged this PR's base. A run names no base, so what another PR can have made is
                     refused: a run counts when it is of this PR's head branch and repository (the pull_request* events) and no PR of that
                     branch, this one included, had another base less than 60 s before the run was created or later (a PR closed
                     60 s before the run at another commit is left out). Where the newest run of a check is not this PR's, its own newest one is
                     judged instead and must pass as `checks`
                     and `required` ask, and with no required check one green run must be left. A required or touch check with no run of its own is refused, but a run of
                     `push`, of another app or of an `external:` adapter, which judged no base, stands for a required check with a
                     note (never for a touch check). Another check with no run of its own is not relied on. One GraphQL
                     read more per run of the guard; a read that fails is could not conclude
  mergeable          GitHub reports no conflict (UNKNOWN is read again, then could not conclude); read before the CI runs, and
                     CONFLICTING stops the run there (rc 1), so nobody waits on CI for a PR that cannot merge
  backmerge          only for a PR into the repository's default branch (n/a otherwise, and when there is no branch `release`
                     and the head ref is not backmerge/*): a head ref `backmerge/*` merges with a merge commit, not a squash,
                     so `release` stays an ancestor of the default branch, and needs its head on `release` (the compare API:
                     `release` ahead of or identical to the head; no `release` is a FAIL), or one merge commit of exactly two
                     parents, the `release` tip and a commit on the base (a conflict resolved above the release tip; any other
                     commit above the tip is a FAIL naming why); any other PR whose head is already on `release`, or holds a
                     `release` tip the base does not hold yet, is refused, since a squash of it would cut `release` off the
                     default branch's history. In this lane `behind` is not
                     the rule below: a back-merge behind the base passes on GitHub's fresh test merge (parents base tip and head)
                     with `mergeable` true, is FAIL on a conflict and ?? while it is stale, and is never asked to merge the base
                     into its branch (a conflict is resolved as the release skill says)
  files              every changed file was read (a rename counts its source too)
  deny               no changed path matches merge.deny_globs, whatever the case, nor has a `.claude-plugin` segment at any
                     depth and in any case, nor is the file `sensitive.allowlist` names, in any case, whatever the globs (normal
                     lane; in bootstrap neither is ever a scaffold path)
  brief              every changed path matches an allowed glob, case-sensitively
  links              no changed path is a symlink or a submodule at the head
  own-inputs         no changed path is the config file or an `external:` adapter the config names (whatever the deny globs)
  behind             (the back-merge lane judges it as `backmerge` says) not behind the base; or behind only by base files that
                     --behind-ok lists and the PR does not touch (the
                     base files are always printed); --behind-ok-clean <docs globs> also accepts a base file the PR changed too
                     when it matches, both sides modified it in place (no add, remove or rename), it is a regular file at the
                     base, `git merge-file` of (base tip, merge base, head) is clean, GitHub's test merge (parents base tip and
                     head) holds the same bytes, and, for current_state.path, the merged text passes the current-state check
                     (caps included); each accepted file is printed and logged. A docs glob ends in `.md` and starts with a
                     literal segment other than tests, test, plugins, .github, .vibemaestro (else rc 64); it also counts as a
                     --behind-ok glob. --behind auto (alone: with --behind-ok or --behind-ok-clean it is rc 64) lists nothing
                     and accepts a behind PR from the compare API alone (the merge base, behind_by and the files the base
                     changed since): GitHub's test merge, which GitHub does not always rebuild after the base moves, is no gate and
                     a stale one never refuses; it is read where it still adds information: (a) `mergeable` false is FAIL at once,
                     and a file both sides changed needs a fresh test merge (parents base tip and head, mergeable true) as the
                     second opinion on git's merge (stale: asked again 3 times, 2 s apart, then ??; a PR sharing no file reads it
                     once and does not wait); a base path that is a file where the PR has a directory of that name (or the
                     reverse), that differs from a PR path only in case or Unicode form, or that sits in a directory (at any level) the PR
                     moved a file out of (or the reverse: a directory rename), is FAIL; (b)
                     every file both sides changed is a docs path (the docs-glob rule applied to the path, in no dot-directory
                     or agent-instruction directory, not CLAUDE.md, AGENTS.md or the like) and passes the --behind-ok-clean
                     checks above; (c) with merge.planner, the suites the base's files wake (every base file, shared ones too: `--suites --woken`, and
                     `--old <dir>` with the merge base's inputs when the base changed one) and the suites CI plans for the PR's
                     files (`--suites`) do not meet (a side that needs every suite, `@full`, meets any non-empty side, and the
                     PR's side meets any base file at all); without
                     one, or in bootstrap, every base file is a docs path. The planner's script and inputs are read at the base
                     tip only (the --old inputs at the merge base), each a regular file there, written into an empty temp dir
                     and run there as `<python> -I -B <script> --suites [--woken] [--old <dir>]` (NUL-separated paths on stdin;
                     it prints one suite per line or one line `@full <reason>`), with Python's sockets refused, an environment
                     of an empty PATH, HOME that dir and LC_ALL=C, and a 60 s timeout: no code or data of the head reaches it.
                     The plan line says `behind <n> auto`; the log line gains behind_auto and both sides' suites
  touches            only when merge.touch_checks (at the base) names a check, in the normal lane: plan-approved merges. The PR's
                     trust-layer changes are each changed path deny matches (a rename's source too; its kind by kb_plan's path
                     table: baton, workflow, config, script, test, else other; a baton's Stops read at the head, `removed` when it
                     goes) and each finding of a touch check whose latest runs are all red: the `trust-touches` artifact of its
                     workflow run (one zip of one file, at most 1 MiB: `trust-touches v1`, `v2` or `v3`, a JSON line [kind, path,
                     object, stops] per finding, in v3 with one of the gate's words fifth, `end <n>`). A touch check's conclusion is its workflow run's (red when it or the
                     check run is; a check run that says success over a workflow run that is not, cancelled or still running,
                     fails checks and required). With no change it holds. Else it holds only when the body has exactly one line
                     `plan: [<owner/repo>:]kb/plans/<name>.md#<row>` (a line starting `plan:` that is not that shape is no plan
                     line), an approval in force (baton's `sign --by owner --approve`,
                     signed from this project directory, record v 2) holds that row, and: the row is one row of the plan, not
                     dropped, at the plan repository's default branch and, when the PR is in that repository, at its head (a
                     plan of that repository absent at the default branch, a 404, at its head alone: a new plan the PR carries), where
                     the intent and the spec the plan names have the sha256 the approval holds and the row every cell it held but
                     Link ("the plan changed since the owner signed it"); earlier merges used the row fewer times than its PRs
                     (`touches used` lines in baton's log.tsv or their markers, for the plan's repo, path and the row at any
                     commit); and every change is a touch of the row as the approval holds it, on repository, path (a `test`
                     directory ending in `/` holds every file under it), kind, object and Stops, not marked `(signs again)`.
                     Never covered: the floor (a path that judges a later PR: the config, an adapter, the planner's script and
                     inputs, every touch_inputs path, .vibemaestro/risk-tier.yaml and .vibemaestro/gates/; a path with a
                     `.claude-plugin` segment; a signing-rules finding of kind other; a baton whose head drops a SIGN_AGAIN_STOPS
                     word its Stops hold at the base tip, a rename read at its source), an `owner-merge` finding, the `other` of a
                     v1 block, a kind no row declares, the path `-`, a run of a touch check's name another workflow file made,
                     and a red touch check with no artifact, no end line, a count that differs or `end 0`. deny, checks and
                     required then leave those paths and red runs to it (a pending, skipped or cancelled touch check stays
                     `required`); `--merge` takes one of the row's uses right before the merge call (O_EXCL; a refused call still
                     spends it), and the plan line says ` touches:<approval>/<row>`. Else an owner
                     merge, naming each part outside; a plan read that fails is could not conclude
  image              --require-image and the lane's new tag exist in the registry
  lane-*             --image-bump (only when merge.image_bump.enabled) replaces deny: lane-files, lane-deny (a file under the
                     tree meets a deny glob that its tree-neutral path does not, or any changed path has a `.claude-plugin`
                     segment), lane-tag-only (a changed line of a tag file changes only the tag of the configured image reference,
                     or is `key: <tag>`; a tag file is changed in place, never renamed or removed), lane-one-tag, lane-revision
--admin (only when merge.admin_bypass) adds `--admin` to gh pr merge; it changes no condition.

Every run that gets past its arguments appends one JSON line to the merge log (merge.log under $XDG_STATE_HOME/vibemaestro,
else ~/.local/state/vibemaestro; default merge-log.jsonl, always the default in bootstrap), mode 0600, never the PR's title or
body (`touches` reads the body for its plan line only; the line logs the approval, the row's key and the covered changes). A log
that cannot be written is rc 2, before any merge.

Exit codes (the gates'): 0 every condition holds (dry run) or merged; 1 a condition fails, each named; 2 could not conclude (a
`gh` error, mergeable still unknown, a truncated tree, the merge refused by GitHub or left pending, the PR not readable after
the merge, an adapter that exits, the log, a guard input not found in the base's trees, a test merge still stale, a planner
that cannot answer, the row's use that cannot be recorded); 64 misuse (also an argument or a --brief/--expect-plan file that is
not UTF-8, a --behind-ok-clean glob that is not docs-only, --behind with another value than auto or beside --behind-ok or
--behind-ok-clean, --admin without merge.admin_bypass or in bootstrap, --image-bump with the lane off or in bootstrap,
--require-image without a registry, naming another image or in bootstrap); 65 invalid config (a merge.touch_checks name
merge.touch_inputs lacks too), or merge.deny_globs unset (in bootstrap: the added or changed config invalid, without
merge.deny_globs, naming an external adapter or, over a base config, changing more than the merge section).

Standard library only, Python 3.8+.
"""
import argparse
import datetime
import hashlib
import importlib.util
import io
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.parse

sys.dont_write_bytecode = True
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import gate_common as G  # noqa: E402  (puts the loader's directory on the path)
import sdlc_config as C  # noqa: E402
import backends as B  # noqa: E402
import current_state as CS  # noqa: E402  (next to the loader, in ../scripts)
from merge_guard_parts import Handle  # noqa: E402
M = Handle(globals())   # this copy's own names: what a definition that will move reads of them

OK, RED, INFRA, USAGE, CONFIG = G.OK, G.RED, G.INFRA, G.USAGE, G.CONFIG
from merge_guard_parts.domain.constants import (  # noqa: E402,F401
    SHA_RE, REPO_RE, TAG_RE, PR_FIELDS, RELEASE_BRANCH, BACKMERGE_PREFIX, BRANCH_BAD, KEY_LINE, TIME_RE, MERGEABLE_REREADS,
    MERGEABLE_WAIT_S, TEST_MERGE_READS, TEST_MERGE_WAIT_S, PLANNER_TIMEOUT_S, SUITE_RE, NO_NET, PR_FILES_CAP,
    COMPARE_FILES_CAP, LINK_MODES, IGNORED, LOG_NAME, DOC_ROOTS_REFUSED, AGENT_MD, AGENT_DIRS, Usage)
from merge_guard_parts.app.cli import Parser, say, globs_of, doc_path, make_parser, parse  # noqa: E402,F401
from merge_guard_parts.domain.shapes import branch_ok, sha256, docs_only  # noqa: E402,F401


# ── GitHub reads ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
from merge_guard_parts.app.pr_reads import pr_view, state_home, match_fold  # noqa: E402,F401
from merge_guard_parts.domain.shapes import plugin_path  # noqa: E402,F401


# ── checks ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
from merge_guard_parts.domain.ci_runs import (  # noqa: E402,F401
    _num, parse_time, latest_runs, label, word_prefix, every_step_accepted, accepted_prefixes)
from merge_guard_parts.app.pr_reads import acceptance, judge_run  # noqa: E402,F401
from merge_guard_parts.app.run_base import run_base  # noqa: E402,F401


def checks(a, pr, mcfg, ci, V, T=None):
    try:
        runs = ci.runs(a.repo, a.head) or []
    except G.Infra as e:
        V.unknown("checks", "the CI backend could not read the runs: %s" % e)
        V.unknown("required", "the runs are not known")
        V.unknown("run-base", "the runs are not known")
        if T:
            T.known = False
        return
    latest = latest_runs(runs)
    judged = T.split(latest) if T else set()             # red touch-check runs: `touches` judges them
    green, ignored, accepted, red, notes, worth = 0, 0, [], [], [], {}
    for r in latest:
        concl = r.get("conclusion")
        if id(r) in judged:
            notes.append("%s=%s: a touch check, judged by touches" % (label(r), concl))
            if concl == "success":
                green += 1
        elif T and T.rewritten(run=r):
            red.append("%s=success, but its workflow run is %s" % (label(r), ",".join(T.rewritten(run=r))))
        else:
            worth[id(r)], why = judge_run(a, ci, r)
            green += worth[id(r)] == "green"
            ignored += worth[id(r)] == "ignored"
            if worth[id(r)] == "accepted":
                accepted.append(label(r))
                notes.append("accepted %s: every failed step starts with an accepted prefix" % label(r))
            elif why:
                red.append(why)
    required = mcfg["required_checks"]
    if not required and green == 0:
        red.append("no green check (an empty or all-skipped list is red)")
    for rule in a.accept:
        if not any(r.get("name") and rule.startswith(r["name"] + ":") for r in latest):
            notes.append("note: --accept %s names no check that has a run" % rule)
    V.cond("checks", not red, "%d latest of %d runs: %d green check run(s), %d skipped, neutral or status, %d accepted red%s"
           % (len(latest), len(runs), green, ignored, len(accepted), ("; red: " + ", ".join(red[:8])) if red else ""), notes)
    run_base(a, pr, ci, runs, latest, worth, mcfg, V)
    if not required:
        V.na("required", "merge.required_checks is empty: at least one green check is asked instead")
        return
    missing, touched = [], set(n for n, _r in T.judged) if T else set()
    for name in required:
        mine = [r for r in latest if r.get("kind") != "status" and name in (r.get("name"), label(r))]
        if name in touched:
            continue
        if not mine:
            missing.append("%s (no check run)" % name)
        elif any(r.get("status") != "completed" or r.get("conclusion") != "success" for r in mine):
            missing.append("%s (%s)" % (name, ",".join(sorted(set(str(r.get("conclusion") or "pending") for r in mine)))))
        elif T and T.rewritten(name):
            missing.append("%s (its check run says success, its workflow run %s)" % (name, ",".join(sorted(set(T.rewritten(name))))))
    left = sorted(n for n in touched if n in required)                  # red touch checks: `touches` says whether they pass
    V.cond("required", not missing, "%d required check(s)%s%s" % (len(required), ("; not green: " + ", ".join(missing)) if missing else
                                                                  "" if left else ", all green",
                                                                  "; red and judged by touches: " + ", ".join(left) if left else ""))


# ── files ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
from merge_guard_parts.app.pr_reads import pr_files, changed, guard_inputs, base_modes, own_inputs, links  # noqa: E402,F401


# ── touches: plan-approved merges ─────────────────────────────────────────────────────────────────────────────────────────────
from merge_guard_parts.domain.approval import GATE_WORDS, TOUCH_ARTIFACT, TOUCH_CAP, PLAN_LINE, gate_text  # noqa: E402,F401


class Touch(object):
    """What `touches` judges in one run: on only when the base's merge.touch_checks names a check (normal lane, not bootstrap)."""

    def __init__(self, cfg, base_sha):
        self.cfg, self.checks, self.inputs = cfg, list(cfg["merge"]["touch_checks"]), cfg["merge"]["touch_inputs"]
        self.base_sha = base_sha    # the base tip: a baton's Stops are read there too
        self.judged = []            # the red runs of touch checks it judges (the latest runs of a name, all red)
        self.unsettled = []         # (name, run, conclusion) of a touch check run not judged whose effective conclusion is not success
        self.foreign = []           # runs of a touch check's name that its workflow (touch_inputs) did not make
        self.known = True           # the runs were read
        self.denied = None          # the changed paths deny matches
        self.used = None            # what it merges under: {approval, key, row, prs, once, covered}
        self.changes = []           # the trust-layer changes `touches` judged (trust_changes)
        self.words, self.refused = [], []   # of v3 blocks: each finding's word; why a block was refused

    def modules(self):
        """baton.py (the approval records, the use) and kb_plan.py (the Trust touches cells, the path table), from ../scripts,
        loaded by their paths only when `touches` is on: no other run of the guard reads them."""
        out = []
        for name in ("baton", "kb_plan"):
            if name not in sys.modules:
                spec = importlib.util.spec_from_file_location(name, os.path.join(os.path.dirname(_HERE), "scripts", name + ".py"))
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                sys.modules[name] = mod
            out.append(sys.modules[name])
        return tuple(out)

    def own(self, r, name):
        """True when run r of the touch check `name` was made by the workflow merge.touch_inputs names for it."""
        run = r.get("run")
        return isinstance(run, dict) and run.get("path") == self.inputs[name]["workflow"] and run.get("id") is not None

    def effective(self, r, name):
        """A touch check run's conclusion: its workflow run's when this check's workflow made it (a token with `checks: write`
        can rewrite the check run, not the workflow run), red when either is; None while either is not complete."""
        run = r.get("run") if self.own(r, name) else {"status": "completed", "conclusion": r.get("conclusion")}
        if r.get("status") != "completed" or run.get("status") != "completed" or r.get("_bad_time"):
            return None
        both = (r.get("conclusion"), run.get("conclusion"))
        return "failure" if "failure" in both else next((c for c in both if c != "success"), "success")

    def split(self, latest):
        """The runs `checks` and `required` leave to touches: for each touch check, all its latest runs when every one is red."""
        for name in self.checks:
            mine = [r for r in latest if r.get("kind") != "status" and name in (r.get("name"), label(r))]
            self.foreign += [(name, r) for r in mine if not self.own(r, name)]
            eff = [self.effective(r, name) for r in mine]
            if mine and all(e == "failure" for e in eff):
                self.judged += [(name, r) for r in mine]
            else:
                self.unsettled += [(name, r, e) for r, e in zip(mine, eff) if e != "success"]
        return set(id(r) for _n, r in self.judged)

    def rewritten(self, name=None, run=None):
        """The conclusions of the workflow runs behind touch check runs that say success when their workflow run does not
        (cancelled, still running, red): a check run a token can rewrite is never read as green."""
        return [e or "pending" for n, r, e in self.unsettled if (name is None or n == name) and (run is None or r is run)
                and r.get("status") == "completed" and r.get("conclusion") == "success"]


def touch_block(a, run_id):
    """(findings [kind, path, object, stops], in v3 with the gate's word fifth; None; its version 1, 2 or 3) of the `trust-touches`
    block a workflow run uploaded, else (None, why, the version its first line names or None)."""
    import zipfile   # here, not at module level: the one definition that reads it
    try:
        arts = [x for x in (B.api("repos/%s/actions/runs/%s/artifacts?name=%s&per_page=100" % (a.repo, run_id, TOUCH_ARTIFACT))
                            or {}).get("artifacts") or [] if x.get("name") == TOUCH_ARTIFACT]
    except G.Infra as e:
        return None, "its artifacts cannot be read (%s)" % e, None
    if len(arts) != 1 or arts[0].get("expired") or not isinstance(arts[0].get("size_in_bytes"), int) or arts[0]["size_in_bytes"] > TOUCH_CAP:
        return None, "it has no single unexpired artifact %s of at most 1 MiB (%d found)" % (TOUCH_ARTIFACT, len(arts)), None
    try:
        with zipfile.ZipFile(io.BytesIO(B.api_bytes("repos/%s/actions/artifacts/%s/zip" % (a.repo, arts[0].get("id"))))) as z:
            files = z.infolist()
            if len(files) != 1 or files[0].file_size > TOUCH_CAP:
                return None, "its artifact is not one file of at most 1 MiB", None
            text = z.read(files[0]).decode("utf-8")
    except G.Infra as e:
        return None, "its artifact cannot be downloaded (%s)" % e, None
    except (zipfile.BadZipFile, zipfile.LargeZipFile, UnicodeDecodeError, ValueError, OSError):
        return None, "its artifact is not a zip of one UTF-8 file", None
    lines = text.split("\n")
    lines = lines[:-1] if lines and lines[-1] == "" else lines
    ver = {"trust-touches v1": 1, "trust-touches v2": 2, "trust-touches v3": 3}.get(lines[0]) if lines else None
    m = re.fullmatch(r"end (0|[1-9][0-9]{0,6})", lines[-1]) if ver and len(lines) > 1 else None
    if not m:
        return None, "its block has no `trust-touches v1`, `v2` or `v3` line or no `end` line (the gate stopped before judging every change)", ver
    if int(m.group(1)) != len(lines) - 2 or not lines[1:-1]:
        return None, "its block ends `%s` over %d finding line(s): a red run is red through its findings only" % (lines[-1], len(lines) - 2), ver
    out, size = [], 5 if ver == 3 else 4
    for ln in lines[1:-1]:
        try:
            f = json.loads(ln)
        except ValueError:
            f = None
        if not (isinstance(f, list) and len(f) == size and all(isinstance(x, str) and x for x in f)
                and (ver != 3 or any(f[4] in table for _head, table in GATE_WORDS))):
            return None, "a line of its block is not [kind, path, object, stops%s]" % (", word" if ver == 3 else ""), ver
        out.append(f)
    return out, None, ver


from merge_guard_parts.domain.approval import change_text, covers  # noqa: E402,F401
from merge_guard_parts.app.plan_touch import trust_changes, plan_doc, file_sha, under, touches  # noqa: E402,F401
from merge_guard_parts.app.behind_lane import (  # noqa: E402,F401
    behind, behind_backmerge, behind_auto, dir_moves, left_dirs, path_clashes, fresh_test_merge, merge_parents, suites_apart,
    planner_files, run_planner, planner_answer, raw_at, merge_file, test_merge, clean_shared)
from merge_guard_parts.domain.constants import MERGE_BASE, BACKMERGE_RESOLVE  # noqa: E402,F401
from merge_guard_parts.domain.shapes import fold  # noqa: E402,F401


# ── the image ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
from merge_guard_parts.domain.shapes import diff_blocks, image_ref  # noqa: E402,F401
from merge_guard_parts.app.image_lane import lane, image  # noqa: E402,F401


# ── one run ────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
from merge_guard_parts.app.tally import Verdicts  # noqa: E402,F401
from merge_guard_parts.app.bootstrap import (  # noqa: E402,F401
    base_and_text, base_and_config, bootstrap_scaffold, bootstrap_config)


_ABSENT = object()


from merge_guard_parts.app.bootstrap import _same, bootstrap_amend, log_path  # noqa: E402,F401


class Run(object):
    def __init__(self, a):
        self.a, self.cfg, self.base, self.base_sha, self.V = a, None, None, None, Verdicts()
        self.digest, self.merge_sha, self.fd = None, None, None
        self.boot, self.clean = None, []                  # bootstrap: sha256 of the head's config; the shared files merged clean
        self.amend = None                                 # bootstrap over a base config with no merge.deny_globs: that base config
        self.merge_commit = False                         # the back-merge lane: a merge commit instead of a squash
        self.touch = None                                 # `touches` (merge.touch_checks set at the base, normal lane)

    def log_cfg(self):
        # bootstrap without a base config: the default log, the one --status reads while the base has none; over a base config: that
        # config's own (the base is trusted, the head is not)
        return self.amend or (None if self.boot else self.cfg)

    def open_log(self):
        """Open the merge log before anything that cannot be undone, so the run that merges can always write its line."""
        p = log_path(self.log_cfg())
        os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
        self.fd = os.open(p, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)

    def log(self, result):
        a = self.a
        line = json.dumps({
            "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "repo": a.repo, "pr": int(a.pr), "head": a.head,
            "base": self.base, "base_sha": self.base_sha, "lane": "image-bump" if a.image_bump else "normal", "admin": a.admin,
            "accept": sorted(a.accept), "require_image": a.require_image, "behind_ok": a.behind_globs,
            "behind_ok_clean": getattr(a, "clean_globs", []), "clean": self.clean, "bootstrap": self.boot,
            "behind_auto": getattr(a, "auto", False), "suites": getattr(a, "auto_suites", None),
            "mode": "merge" if a.merge else "dry-run", "caller": os.environ.get("BATON_PHASE") or None,
            "conditions": dict((n, v) for n, v in self.V.items), "result": result, "merge_sha": self.merge_sha,
            "guard": self.digest, "touches": self.touch.used if self.touch else None}, sort_keys=True) + "\n"
        try:
            if self.fd is None:
                self.open_log()
            os.write(self.fd, line.encode("utf-8"))
        except OSError as e:
            say("merge_guard: the merge log %s cannot be written: %s" % (log_path(self.log_cfg()), e.strerror or e), sys.stderr)
            return False
        finally:
            if self.fd is not None:
                os.close(self.fd)
                self.fd = None
        return True

    def go(self):
        try:
            return self.evaluate()
        except Usage as e:
            say("merge_guard: %s" % e, sys.stderr)
            self.log("usage")
            return M.USAGE
        except G.ConfigError as e:
            say("merge_guard: invalid config: %s" % e, sys.stderr)
            self.log("config")
            return M.CONFIG
        except G.Infra as e:
            say("merge_guard: could not conclude: %s" % e, sys.stderr)
            self.log("error")
            return M.INFRA
        except (Exception, SystemExit) as e:    # a fault of the guard, or an adapter that exits, is "could not conclude", never green
            say("merge_guard: could not conclude: internal error (%s)" % type(e).__name__, sys.stderr)
            self.log("error")
            return M.INFRA

    def evaluate(self):
        a = self.a
        pr = pr_view(a, PR_FIELDS)
        self.base, base_sha, text = base_and_text(a)
        self.base_sha = base_sha
        boot = bootstrap_config(a, self.base) if text is None else None
        base_cfg = G.load_config_text(text, " (read at %s %s)" % (self.base, base_sha[:12]))
        if text is not None and base_cfg["merge"]["deny_globs"] is None:
            self.amend = base_cfg                       # a refusal inside the lane is logged to the base's log too
            boot = bootstrap_amend(a, self.base, text, base_cfg)
            self.amend = base_cfg if boot else None
        if boot:
            self.cfg, self.boot = boot[0], sha256(boot[1])
            if a.admin:
                raise Usage("--admin is refused in bootstrap: the config that would allow it is the PR's own")
            if a.image_bump:
                raise Usage("--image-bump is refused in bootstrap: the lane's rules would be the PR's own")
            if a.require_image is not None:
                raise Usage("--require-image is refused in bootstrap: the registry it is checked against would be the PR's own")
        else:
            self.cfg = base_cfg
        mcfg = self.cfg["merge"]
        if mcfg["deny_globs"] is None:
            raise G.ConfigError("merge.deny_globs is not set at %s %s: the guard refuses to run until the repo lists the paths "
                                "it refuses (an empty list is a valid answer)" % (self.base, base_sha[:12]))
        if a.admin and not mcfg["admin_bypass"]:
            raise Usage("--admin needs merge.admin_bypass true in the base config (it is false)")
        ib, reg = mcfg["image_bump"], mcfg["image_bump"]["registry"]
        if a.image_bump and not ib["enabled"]:
            raise Usage("--image-bump needs merge.image_bump.enabled true in the base config")
        req = None
        if a.require_image is not None:
            if reg is None:
                raise Usage("--require-image needs merge.image_bump.registry in the base config")
            req = image_ref(a, reg)

        def fetch(rel):
            return B.api_raw("repos/%s/contents/%s?ref=%s" % (a.repo, urllib.parse.quote(rel, safe="/"), base_sha))
        ci = B.load("ci", self.cfg["ci"]["backend"], fetch)
        used = [ci]
        registry = None
        if req or a.image_bump:
            registry = B.load("registry", reg["backend"], fetch)
            used.append(registry)
        if mcfg["touch_checks"] and not self.boot and not a.image_bump:
            self.touch = M.Touch(self.cfg, base_sha)
            self.touch.modules()                         # a fault loading them is could-not-conclude, before any condition
        self.digest = M.code_digest(used, self.touch)
        say("merge_guard: %s#%s into %s (%s, %s), head %s, lane %s"
            % (a.repo, a.pr, self.base, base_sha[:12],
               ("bootstrap: the base's %s sets no merge.deny_globs, so the one this PR changes is read at the head" % C.CONFIG_REL
                if self.amend else "bootstrap: it has no %s, so the one this PR adds is read at the head" % C.CONFIG_REL)
               if self.boot else "its config read there", a.head, "image-bump" if a.image_bump else "normal"))
        V = self.V
        cond = V.cond
        cond("open", pr.get("state") == "OPEN", "state %s" % pr.get("state"))
        cond("not-draft", pr.get("isDraft") is False, "isDraft %s" % pr.get("isDraft"))
        cond("head", pr.get("headRefOid") == a.head, "headRefOid %s, reported %s" % (pr.get("headRefOid") or "?", a.head))
        base = self.base
        cond("base", pr.get("baseRefName") == base,
             "the PR targets %s; the guard merges into %s (%s)" % (pr.get("baseRefName"), base,
                                                                  "--base" if a.base else "the repository's default branch"))
        if not mergeable(a, pr, V):
            say("REFUSED early: mergeable: GitHub reports CONFLICTING; checks, files and behind were not read: %s; nothing merged"
                % (BACKMERGE_RESOLVE if (pr.get("headRefName") or "").startswith(BACKMERGE_PREFIX) else
                   "merge the base into the branch and resolve"))
            self.log("refused")
            return M.RED
        self.merge_commit = backmerge(a, pr, base, V, base_sha)
        M.checks(a, pr, mcfg, ci, V, self.touch)
        files, paths = changed(a, pr, V)
        lane_tag, denied = None, None
        if paths is None:
            for n in ("lane-files" if a.image_bump else "deny", "brief", "links", "own-inputs"):
                V.unknown(n, "the changed files are not known")
        else:
            if a.image_bump:
                lane_tag = lane(a, mcfg, files, paths, V)
            else:
                deny = mcfg["deny_globs"]
                scaffold = set()
                if self.boot:                           # the PR's own list cannot be emptied below the init default
                    deny = list(deny) + [g for g in C.merge_deny_floor(self.cfg["rules"]["dirs"]) if g not in deny]
                    scaffold = {C.CONFIG_REL} if self.amend else bootstrap_scaffold(self.cfg, files)
                allow = posixpath.normpath(self.cfg["sensitive"]["allowlist"]).lower()   # it widens pr-sensitive: denied whatever the globs
                hit = [p for p in paths if plugin_path(p) or p.lower() == allow or p not in scaffold and any(match_fold(g, p) for g in deny)]
                denied = hit
                if self.touch:
                    self.touch.denied = hit
                cond("deny", not hit or self.touch, "%d deny glob(s)%s%s" % (len(deny), ("; denied: " + ", ".join(hit[:8]) + (
                    ": judged by touches" if self.touch else "")) if hit else ", none matches",
                     ("; bootstrap: the init default is added, and the config this PR changes is its scaffold" if self.amend else
                      "; bootstrap: the init default is added, and the %d file(s) this PR adds as its config and its rules' "
                      "Markdown are its scaffold" % len(scaffold)) if self.boot else ""))
            allowed = a.allowed
            outside = [p for p in paths if not any(C.glob_match(g, p) for g in allowed)]
            cond("brief", not outside, "%d allowed glob(s)%s" % (len(allowed), ("; outside: " + ", ".join(outside[:8])) if outside else ", every path inside"))
            links(a, files, V)
            if self.boot:
                cond("own-inputs", True, "bootstrap: the base's config sets no merge.deny_globs; the one this PR changes only adds the "
                     "merge section and names no adapter" if self.amend else
                     "bootstrap: the base has no config; the one this PR adds names no adapter")
            else:
                try:
                    modes = base_modes(a, base_sha, sorted(guard_inputs(self.cfg)))
                except G.Infra as e:
                    V.unknown("own-inputs", "the guard's inputs cannot be read at the base: %s" % e)
                else:
                    own_inputs(self.cfg, paths, modes, V)
        if self.touch:
            touches(a, self.touch, files or [], V)
        elif mcfg["touch_checks"]:
            V.na("touches", "merge.touch_checks applies to the normal lane of a base config, not to %s" % (
                "bootstrap" if self.boot else "the image-bump lane"))
        if denied is not None:                          # every path uncut, for kit:owner-merge's card
            floor = sorted(set(c["path"] for c in (self.touch.changes if self.touch else []) if "the floor" in (c["never"] or "")))
            say("trust-files: denied %s; floor %s" % (paths_text(denied), paths_text(floor)))
            gate = gate_text(self.touch.words, self.touch.refused) if self.touch else ""
            if gate:
                say("touch-words: " + gate)
        a.boot = bool(self.boot)                        # --behind auto: in bootstrap the config, and so merge.planner, is the PR's
        if self.merge_commit:
            ahead = behind_backmerge(a, base_sha, V)
        else:
            ahead, self.clean = behind(a, base_sha, files, paths, self.cfg, V)
        tags = ([req[1]] if req else []) + ([lane_tag] if lane_tag else [])
        if reg is not None:
            image(a, reg, registry, tags, V)
        else:
            V.na("image", "no registry configured")
        return self.conclude(ahead, tags, reg)

    def conclude(self, ahead, tags, reg):
        a, V = self.a, self.V
        failed, unknown = V.failed(), V.unknowns()
        if failed:
            say("REFUSED: %s: nothing merged" % ", ".join(failed))
            self.log("refused")
            return M.RED
        if unknown:
            say("COULD NOT CONCLUDE: %s: nothing merged" % ", ".join(unknown))
            self.log("error")
            return M.INFRA
        refs = ",".join("%s/%s:%s" % (reg["host"], reg["image"], t) for t in sorted(set(tags))) if tags else "none"
        plan = ("merge %s#%s head %s into %s@%s %s lane %s admin %s accept %d image %s behind %d%s brief %s guard %s"
                % (a.repo, a.pr, a.head, self.base, self.base_sha[:12], "merge-commit" if self.merge_commit else "squash",
                   "image-bump" if a.image_bump else "normal",
                   "yes" if a.admin else "no", len(a.accept), refs, ahead, " auto" if a.auto else "", sha256("\n".join(a.allowed))[:12],
                   self.digest[:12])
                + (" clean %d" % len(self.clean) if self.clean else "") + (" bootstrap %s" % self.boot[:12] if self.boot else "")
                + ("" if not (self.touch and self.touch.used) else " touches:%s/%s" % (self.touch.used["approval"], self.touch.used["row"])))
        say("merge-plan: " + plan)
        expected = a.expected
        if a.expect_plan is not None and expected != [plan]:
            V.cond("signed-plan", False, "the plan now is the line above; the signed one: %s" % (" | ".join(expected) or "(empty)"))
            say("REFUSED: signed-plan: the world moved since signing; nothing merged")
            self.log("refused")
            return M.RED
        try:
            self.open_log()
        except OSError as e:
            say("merge_guard: the merge log %s cannot be written (%s): nothing merged" % (log_path(self.log_cfg()), e.strerror or e), sys.stderr)
            return M.INFRA
        if not a.merge:
            say("DRY RUN: every condition holds; nothing merged (--merge, or the run of the kit baton kit:merge-pr, merges)")
            return M.OK if self.log("pass") else M.INFRA
        now = pr_view(a, "baseRefName")                 # gh pins the head, not the base: narrow the retarget window
        if now.get("baseRefName") != self.base:
            V.cond("base", False, "the PR was retargeted to %s after the check; the guard merges into %s" % (now.get("baseRefName"), self.base))
            say("REFUSED: base: nothing merged")
            self.log("refused")
            return M.RED
        # a use of the row, taken before the merge call: a refused call still spends it
        if self.touch and self.touch.used:
            try:
                kind = "approval"
                took = self.touch.modules()[0].take_touch(self.touch.used["key"], self.touch.used[kind],
                                                          "%s#%s head %s" % (a.repo, a.pr, a.head), self.touch.used["prs"], kind)
            except OSError as e:
                say("merge_guard: the use of %s cannot be recorded (%s): nothing merged" % (self.touch.used["key"], e.strerror or e), sys.stderr)
                self.log("error")
                return M.INFRA
            if took is None:
                V.cond("touches", False, "another merge used %s since the check (the last of its PRs: %d)" % (
                    self.touch.used["key"], self.touch.used["prs"]))
                say("REFUSED: touches: nothing merged")
                self.log("refused")
                return M.RED
            for key in self.touch.used.get("once") or []:   # each boundary or unjudged touch: one use, after the row's
                try:
                    took = self.touch.modules()[0].take_touch(key, self.touch.used[kind], "%s#%s head %s" % (a.repo, a.pr, a.head), 1, kind)
                except OSError as e:
                    say("merge_guard: the use of %s cannot be recorded (%s): nothing merged" % (key, e.strerror or e), sys.stderr)
                    self.log("error")
                    return M.INFRA
                if took is None:
                    V.cond("touches", False, "another merge used touch %s since the check (each is used once)" % key)
                    say("REFUSED: touches: nothing merged")
                    self.log("refused")
                    return M.RED
        args = ["pr", "merge", a.pr, "--repo", a.repo, "--merge" if self.merge_commit else "--squash", "--match-head-commit", a.head]
        if a.admin:
            args.append("--admin")
        for attempt in (1, 2):
            try:
                rc, out, err = B.gh(args)
                why = B.unsettled(err or out) if rc else None
            except G.Infra as e:                        # gh did not answer: the request may have reached GitHub
                rc, out, err, why = -1, "", str(e), "no answer: %s" % e
            if rc == 0 and attempt == 1:
                st = None
                break
            if rc and not why and attempt == 1:         # GitHub refused the first call: nothing may have landed
                say("gh pr merge refused (rc %d): %s" % (rc, (err or out).strip()[:300]))
                self.log("merge-failed")
                return M.INFRA
            # the call may have landed (anything but GitHub's refusal: a 5xx, a timeout, a dropped connection; or a second call after one, whose exit 0
            # may be gh finding the PR merged, without the head pin): the PR, read back, decides, and every stop from here is
            # logged merge-pending, so --status and the kit's undo never call it open
            said = ("failed (%s)" % (why or "rc %d" % rc)) if rc else "exited 0 on the second try"
            wait = B.retry_waits()[0]
            if why:
                time.sleep(wait)                        # GitHub may still be merging: let it settle before the read-back
            st = read_back(a)
            if st is None:
                say("gh pr merge %s and the PR cannot be read back: it may have merged; the state is unknown, tell the owner" % said)
                self.log("merge-pending")
                return M.INFRA
            at = st.get("headRefOid") == a.head and st.get("baseRefName") == self.base
            if st.get("state") == "MERGED" and at and (st.get("mergeCommit") or {}).get("oid"):
                say("gh pr merge %s%s the PR reads MERGED at head %s: the merge landed" % (said, ", but" if rc else " and", a.head))
                break
            if st.get("state") == "OPEN" and at:
                if attempt == 1:
                    say("gh pr merge %s and the PR, read again after %gs, is still open at head %s: one more try" % (said, wait, a.head))
                    continue
                if rc == 0:
                    break                               # the second call only queued it, as a first may: pending below
                say("gh pr merge %s on the one more try%s; the PR is open at head %s, and an earlier call may still land: tell the owner"
                    % (said, "" if why else ": " + (err or out).strip()[:300], a.head))
            else:
                say("gh pr merge %s and the PR reads %s at head %s into %s: not merged at the head and base; the state is unknown, tell the owner"
                    % (said, st.get("state"), st.get("headRefOid") or "?", st.get("baseRefName") or "?"))
            self.log("merge-pending")
            return M.INFRA
        try:
            st = st or pr_view(a, "state,mergeCommit,headRefOid,baseRefName")
        except G.Infra as e:
            say("gh pr merge exited 0, but the PR cannot be read back (%s): it is probably merged; check it now" % e)
            self.log("merged-unconfirmed")
            return M.INFRA
        if st.get("state") == "MERGED" and (st.get("headRefOid"), st.get("baseRefName")) != (a.head, self.base):
            say("gh pr merge exited 0, but the PR reads merged at head %s into %s, not %s into %s: tell the owner"
                % (st.get("headRefOid"), st.get("baseRefName"), a.head, self.base))
            self.log("merge-failed")
            return M.INFRA
        self.merge_sha = (st.get("mergeCommit") or {}).get("oid")
        if st.get("state") != "MERGED":
            say("gh pr merge exited 0 but the PR reads %s: the merge is pending (a merge queue or auto-merge) and may still "
                "happen; tell the owner" % st.get("state"))
            self.log("merge-pending")
            return M.INFRA
        say("MERGED %s#%s head %s as %s" % (a.repo, a.pr, a.head, self.merge_sha))
        return M.OK if self.log("merged") else M.INFRA


from merge_guard_parts.app.back_merge import above_release, backmerge, read_back, mergeable  # noqa: E402,F401


def paths_text(paths):
    """The paths, a control character escaped as in JSON, joined by `, `; `none` for no path."""
    return ", ".join(json.dumps(p, ensure_ascii=False)[1:-1] for p in paths) or "none"


def code_digest(used, touch=None):
    """sha256 of the code that decides: this file, the gate helpers, the loader, the backends package, the current-state check
    and each backend used; with `touches` on, also baton.py (the approvals) and kb_plan.py with kb_index.py (the plan cells, the
    path table). After each file, every *.py of the package `<name>_parts` beside it (none: the file alone), in path order."""
    h = hashlib.sha256()
    for p in (os.path.abspath(__file__), G.__file__, C.__file__, B.__file__, CS.__file__) + (
            tuple(m.__file__ for m in touch.modules()) + (sys.modules["kb_index"].__file__,) if touch else ()):
        pkg = os.path.splitext(p)[0] + "_parts"
        for q in [p] + sorted((os.path.join(d, n) for d, _, ns in os.walk(pkg) for n in ns if n.endswith(".py")),
                              key=lambda q: q.replace(os.sep, "/")):
            with open(q, "rb") as f:
                h.update(f.read())
    for b in used:
        h.update(b.digest.encode("ascii"))
    return h.hexdigest()


from merge_guard_parts.app.pending import merge_pending, status  # noqa: E402,F401


def main(argv):
    if argv in (["-h"], ["--help"]):
        make_parser().print_help()
        return OK
    try:
        a = parse(argv)
    except Usage as e:
        say("merge_guard: %s" % e, sys.stderr)
        return USAGE
    if a.status:
        try:
            return status(a)
        except (G.Infra, G.ConfigError) as e:
            say("merge_guard: could not conclude: %s" % e, sys.stderr)
            return INFRA
    return Run(a).go()


# The definitions that left this file live in merge_guard_parts/ (domain/: values and decisions, no handle, no input or
# output; app/: the rest), imported above under the names they had here. The load hands each app module that reads a name
# kept here this file's handle.
from merge_guard_parts.app import plan_touch as _plan_touch, bootstrap as _bootstrap, pending as _pending  # noqa: E402
_plan_touch.M = M
_bootstrap.M = M
_pending.M = M


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):                 # a pipe on Windows takes the code page: the counts' sign and a path would not survive
        _s.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main(sys.argv[1:]))
