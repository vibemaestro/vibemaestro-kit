#!/bin/bash
# =============================================================================
# Gate workflow templates (plugins/vibemaestro-sdlc/gates/workflows/*.yml), rendered by scripts/install_gates.py and then run
# =============================================================================
# Run: bash tests/test-gates-workflows.sh
#
# The gate scripts have their own suites; this file checks the WIRING that they cannot see. A wiring fault leaves every script right and the
# gate useless. The families of the hub's commit-discipline and sensitive-info workflow tests, for every template (pr-gates.yml holds three
# gates, pr-title, pr-body and commit-discipline, one step each, and each is checked as its own kind):
#   1. trigger: the types that make the gate run again (a body edit for the exemption line, a new comment for a leak, ready_for_review
#      for a draft that becomes ready) are present
#   2. source: the PR is read through gh at run time, never from the event payload; the head is only fetched as data
#   3. trust: the job checks out the BASE (or the default branch), never the PR head, so config, allowlist and script are the old ones
#   4. log: no xtrace, no `${{ }}` inside `run:`, only masked values printed
#   5. exit code: the step's own shell block is RUN against scratch repos and a fake gh: a planted fault is red, a clean case is green,
#      gh failing is not green, a PR that relaxes its own limit and neutralises its own gate is still judged by the base
#   6. pins: every `uses:` is pinned by a full commit SHA (or local), and only actions/checkout is used (signing-rules also uploads its
#      findings with actions/upload-artifact, at one pin)
#   7. runner: `runs-on: ${{ vars.CI_GATE_RUNNER || vars.<ci.runner_var> || '<ci.runner_default>' }}`, from flags, from config, or the defaults;
#      with ci.runner_default `self-hosted only` the last operand is a failing fromJSON instead of a label, in every job, and a kept old file is warned about
#   9. runners: the jobs one event of a ready PR starts in a default install (3 on a push), and in pr-gates.yml every gate is a step of
#      its own name that runs whatever the steps before it concluded
#   8. the kit's OWN workflows (not the templates): each job's `runs-on` is evaluated, and in a private repository with the runner variables
#      unset it fails instead of answering a hosted label (tests/fixtures/runs_on_check.py)
# The checker is tests/fixtures/workflow_check.py; it reads YAML with a parser, not grep. No network, no sleep.
# =============================================================================
set -uo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SRC_ROOT=$(CDPATH= cd -- "$HERE/.." && pwd)
# shellcheck source=fixtures/lib.sh
. "$HERE/fixtures/lib.sh"
# shellcheck source=fixtures/flow.sh
. "$HERE/fixtures/flow.sh"
# shellcheck source=fixtures/ports.sh
. "$HERE/fixtures/ports.sh"
# shellcheck source=fixtures/gates.sh
. "$HERE/fixtures/gates.sh"

PLUGIN="$SRC_ROOT/plugins/vibemaestro-sdlc"
CHECK="$HERE/fixtures/workflow_check.py"
TMP=$(mktemp -d); TMP=$(cd "$TMP" && pwd -P)
trap 'rm -rf "$TMP"' EXIT
clean_env "$TMP"
export PYTHONDONTWRITEBYTECODE=1
python3 -c 'import yaml' 2>/dev/null || { bad "PyYAML is missing: the workflows cannot be read"; summary; exit 1; }
TPL="$PLUGIN/gates/workflows"
KINDS="commit-discipline pr-title pr-body pr-sensitive dead-branches"
TPLS="pr-gates pr-sensitive dead-branches"     # the templates of the default kinds
wf_of() { case $1 in commit-discipline|pr-title|pr-body) echo pr-gates;; *) echo "$1";; esac; }

echo "== templates and pins =="
for k in $TPLS signing-rules; do [ -f "$TPL/$k.yml" ] && ok "template $k.yml exists" || bad "template $k.yml is missing"; done
for k in $TPLS signing-rules; do
  n=$(grep -c -F '@@RUNNER_VAR@@' "$TPL/$k.yml"); m=$(grep -c -F '@@RUNNER_DEFAULT@@' "$TPL/$k.yml")
  [ "$n" = 1 ] && [ "$m" = 1 ] && ok "$k.yml carries the two runner markers once" || bad "$k.yml markers: var $n, default $m"
done
UNPINNED=$(cd "$SRC_ROOT" && grep -r -n 'uses:' plugins/vibemaestro-sdlc/gates | grep -v -E -e 'uses: \./' -e '@[0-9a-f]{40}' || true)
empty "$UNPINNED" "every 'uses:' under gates/ is local or pinned by a full 40-character SHA (the kit's rule)"
mkdir -p "$TMP/ctl"; sed 's/@[0-9a-f]\{40\} # v4.2.2/@v4/' "$TPL/pr-gates.yml" > "$TMP/ctl/c.yml"
CTL=$(grep -n 'uses:' "$TMP/ctl/c.yml" | grep -v -E -e 'uses: \./' -e '@[0-9a-f]{40}' || true)
nonempty "$CTL" "control: the same grep flags a template whose pin was replaced by a tag"
[ "$(grep -c -E 'uses: actions/checkout@[0-9a-f]{40} # v' "$TPL"/*.yml | awk -F: '{s+=$2} END{print s}')" = 6 ] && ok "each of the six templates has one pinned checkout with its tag in a comment" || bad "checkout pins are not one per template"

echo "== rendering (install_gates.py) =="
R="$TMP/repo"; mkdir -p "$R"; git_ -C "$R" init -q -b main
O=$(cenv python3 "$PLUGIN/scripts/install_gates.py" --root "$R" 2>&1); eq "$?" 0 "the installer renders the templates into a repo"
for k in $TPLS; do
  f="$R/.github/workflows/$k.yml"
  grep -q '@@' "$f" && bad "$k.yml still has a marker" || ok "$k.yml has no marker left"
  grep -qxF "    runs-on: \${{ vars.CI_GATE_RUNNER || vars.CI_RUNNER || 'ubuntu-latest' }}" "$f" && ok "$k.yml: runs-on is the runner variable with its fallback (defaults)" || bad "$k.yml: runs-on is not the default expression"
done
R2="$TMP/repo2"; mkdir -p "$R2"; git_ -C "$R2" init -q -b main
cenv python3 "$PLUGIN/scripts/install_gates.py" --root "$R2" --runner-var MY_RUNNER --runner-default team-runners >/dev/null 2>&1
grep -qxF "    runs-on: \${{ vars.CI_GATE_RUNNER || vars.MY_RUNNER || 'team-runners' }}" "$R2/.github/workflows/pr-gates.yml" && ok "flags: runs-on takes the given variable and label" || bad "flags did not reach runs-on"
R3="$TMP/repo3"; mkdir -p "$R3"; git_ -C "$R3" init -q -b main; put_cfg "$R3" '{"ci": {"runner_var": "CFG_RUNNER", "runner_default": "cfg-label"}}'
cenv python3 "$PLUGIN/scripts/install_gates.py" --root "$R3" >/dev/null 2>&1
grep -qxF "    runs-on: \${{ vars.CI_GATE_RUNNER || vars.CFG_RUNNER || 'cfg-label' }}" "$R3/.github/workflows/dead-branches.yml" && ok "config: ci.runner_var and ci.runner_default reach runs-on" || bad "the config did not reach runs-on"

echo "== self-hosted only (ci.runner_default: \"self-hosted only\"): no hosted fallback, an unset variable fails the run =="
# The form is opt-in: the generated runs-on has no label at all, so a repo whose organisation has no hosted runners never queues a job for ever.
SH="self-hosted only"; ALL6="$TPLS pr-evidence"
RS1="$TMP/repo-sho1"; mkdir -p "$RS1"; git_ -C "$RS1" init -q -b main; put_cfg "$RS1" '{"ci": {"runner_var": "TEAM_RUNNER", "runner_default": "self-hosted only"}}'
O=$(cenv python3 "$PLUGIN/scripts/install_gates.py" --root "$RS1" 2>&1); eq "$?" 0 "the form in the config: the installer accepts it"
RS2="$TMP/repo-sho2"; mkdir -p "$RS2"; git_ -C "$RS2" init -q -b main
O5=$(cenv python3 "$PLUGIN/scripts/install_gates.py" --root "$RS2" --runner-default "$SH" 2>&1); eq "$?" 0 "the form on the command line: the installer accepts it"
MSG="TEAM_RUNNER is not set and this repo runs on self-hosted runners only; set the repository variable TEAM_RUNNER to the label of one"
for k in $ALL6; do
  f="$RS1/.github/workflows/$k.yml"
  [ "$(grep -c -F 'runs-on:' "$f")" = "$([ "$k" = pr-evidence ] && echo 2 || echo 1)" ] && ok "$k.yml: its runs-on lines are all there" || bad "$k.yml: unexpected number of runs-on lines"
  [ -z "$(grep -F 'runs-on:' "$f" | grep -v -F "runs-on: \${{ vars.CI_GATE_RUNNER || vars.TEAM_RUNNER || fromJSON('$MSG') }}")" ] && ok "$k.yml: every runs-on is the two variables, then the failing guard (config)" || bad "$k.yml: a runs-on is not the self-hosted-only expression"
  grep -i -E "ubuntu|windows|macos|hosted-label" "$f" >/dev/null && bad "$k.yml names a hosted runner" || ok "$k.yml: no hosted runner is named anywhere"
  grep -q '@@' "$f" && bad "$k.yml still has a marker (self-hosted only)" || ok "$k.yml: no marker left (self-hosted only)"
done
grep -qxF "    runs-on: \${{ vars.CI_GATE_RUNNER || vars.CI_RUNNER || fromJSON('CI_RUNNER is not set and this repo runs on self-hosted runners only; set the repository variable CI_RUNNER to the label of one') }}" "$RS2/.github/workflows/pr-gates.yml" && ok "flag: --runner-default \"self-hosted only\" writes the guard with the default variable" || bad "the flag did not write the guard"
# an earlier install keeps its hosted fallback (install-gates never overwrites): switching to the form must say so, once per kept file
RS3="$TMP/repo-sho3"; mkdir -p "$RS3"; git_ -C "$RS3" init -q -b main
cenv python3 "$PLUGIN/scripts/install_gates.py" --root "$RS3" >/dev/null 2>&1
O3=$(cenv python3 "$PLUGIN/scripts/install_gates.py" --root "$RS3" --runner-default "$SH" 2>&1); eq "$?" 0 "…the warnings do not change the exit code"
eq "$(printf '%s\n' "$O3" | grep -c '^WARNING .github/workflows/.*is kept, and its runs-on still has a fallback')" 4 "a repo installed with the hosted default, then asked for self-hosted only: one WARNING per kept workflow (4)"
printf '%s\n' "$O3" | grep -F "WARNING .github/workflows/pr-gates.yml" | grep -q "ubuntu-latest" && ok "…the warning names the fallback it found" || bad "…the warning does not name the fallback"
eq "$(printf '%s\n' "$O" | grep -c 'is kept, and its runs-on still has a fallback')" 0 "control: a fresh self-hosted-only install warns about no kept file"
O3=$(cenv python3 "$PLUGIN/scripts/install_gates.py" --root "$RS3" 2>&1)
eq "$(printf '%s\n' "$O3" | grep -c 'still has a fallback')" 0 "control: the hosted default asked again (files kept as they are) prints no such warning"
# what counts as a kept fallback: any runs-on key that is not the guard, whatever its spelling; a kept file that cannot be read is said, not a crash
RS4="$TMP/repo-sho4"; mkdir -p "$RS4"; git_ -C "$RS4" init -q -b main; cenv python3 "$PLUGIN/scripts/install_gates.py" --root "$RS4" --only pr-title >/dev/null 2>&1
GOOD="runs-on: \${{ vars.CI_GATE_RUNNER || vars.CI_RUNNER || fromJSON('CI_RUNNER is not set and this repo runs on self-hosted runners only; set the repository variable CI_RUNNER to the label of one') }}"
kept_case() {  # kept_case <label> <want warnings> <the runs-on text, one or more lines>
  printf 'name: x\njobs:\n  a:\n%s\n' "$3" > "$RS4/.github/workflows/pr-gates.yml"
  local o rc; o=$(cenv python3 "$PLUGIN/scripts/install_gates.py" --root "$RS4" --only pr-title --runner-default "$SH" 2>&1); rc=$?
  eq "$(printf '%s\n' "$o" | grep -c '^WARNING .github/workflows/pr-gates.yml')" "$2" "kept file, $1: $2 warning(s)"; eq "$rc" 0 "…rc 0"
}
kept_case "the guard on every runs-on line" 0 "    $GOOD"
kept_case "a hosted label" 1 "    runs-on: \${{ vars.CI_GATE_RUNNER || vars.CI_RUNNER || 'ubuntu-latest' }}"
kept_case "a guard in one job and a label in another" 1 "    $GOOD
  b:
    runs-on: ubuntu-latest"
kept_case "a label with a trailing comment that mentions fromJSON(" 1 "    runs-on: ubuntu-latest # fromJSON(x)"
kept_case "a quoted key" 1 "    \"runs-on\": ubuntu-latest"
kept_case "a list item" 1 "  - runs-on: ubuntu-latest"
kept_case "a space before the colon" 1 "    runs-on : ubuntu-latest"
kept_case "a fromJSON that is not the guard" 1 "    runs-on: \${{ vars.A || fromJSON('\"ubuntu-latest\"') }}"
rm -f "$RS4/.github/workflows/pr-gates.yml"; ln -s /nonexistent-target "$RS4/.github/workflows/pr-gates.yml"
O4=$(cenv python3 "$PLUGIN/scripts/install_gates.py" --root "$RS4" --only pr-title --runner-default "$SH" 2>&1); eq "$?" 0 "kept file that is a dangling link: rc 0, no crash"
has "$O4" "pr-gates.yml is kept and could not be read" "…the warning says it could not be read"
rm -f "$RS4/.github/workflows/pr-gates.yml"; mkdir "$RS4/.github/workflows/pr-gates.yml"
O4=$(cenv python3 "$PLUGIN/scripts/install_gates.py" --root "$RS4" --only pr-title --runner-default "$SH" 2>&1); eq "$?" 0 "kept file that is a directory: rc 0, no crash"
has "$O4" "pr-gates.yml is kept and could not be read" "…the warning says it could not be read"
rmdir "$RS4/.github/workflows/pr-gates.yml"
# the hosted default and a label are not changed by the existence of the form
for k in $ALL6; do grep -F 'runs-on:' "$R/.github/workflows/$k.yml" | grep -q -F "fromJSON" && bad "$k.yml (hosted default) carries the guard" || ok "$k.yml (hosted default) has no guard: the default form is as before"; done
# evaluate every generated runs-on, as Actions does: neither variable set (or empty) fails; the first one set answers
cat > "$TMP/ron_eval.py" <<'PYEOF'
import sys, yaml
sys.path.insert(0, sys.argv[1])
import gh_expr
bad = []
for path in sys.argv[3:]:
    for job, spec in yaml.safe_load(open(path))["jobs"].items():
        ro = spec["runs-on"]
        for vars_, want in (({}, None), ({"TEAM_RUNNER": ""}, None), ({"TEAM_RUNNER": "", "CI_GATE_RUNNER": ""}, None),
                            ({"TEAM_RUNNER": "ours"}, "ours"), ({"CI_GATE_RUNNER": "gate"}, "gate"), ({"TEAM_RUNNER": "ours", "CI_GATE_RUNNER": "gate"}, "gate")):
            for vis in ("public", "private", "internal"):
                try:
                    got = gh_expr.evaluate(ro, {"vars": vars_, "github": {"repository_visibility": vis}})
                except gh_expr.EvalError as e:
                    got = None
                if got != want:
                    bad.append("%s %s %s %s: wanted %r, got %r" % (path.split("/")[-1], job, vars_, vis, want, got))
print("jobs evaluated; wrong answers: %d" % len(bad))
for b in bad:
    print("FAIL " + b)
sys.exit(1 if bad else 0)
PYEOF
O=$(python3 "$TMP/ron_eval.py" "$HERE/fixtures" x $(for k in $ALL6; do echo "$RS1/.github/workflows/$k.yml"; done) 2>&1); rc=$?
eq "$rc" 0 "self-hosted only: with both variables unset or empty the evaluation fails (no label, public or private), a set variable answers its own label ${O:+($(printf '%s' "$O" | head -3))}"
O=$(python3 "$TMP/ron_eval.py" "$HERE/fixtures" x $(for k in $ALL6; do echo "$R/.github/workflows/$k.yml"; done) 2>&1); rc=$?
[ "$rc" = 1 ] && ok "control: the same evaluation is red on the hosted-default workflows (they answer ubuntu-latest when nothing is set)" || bad "control: the hosted default passed the self-hosted-only evaluation"

echo "== build the scratch repos, then check the real rendered workflows =="
W="$TMP/work"; mkdir -p "$W"
O=$(python3 "$CHECK" build "$W" "$PLUGIN" 2>&1); eq "$?" 0 "the scratch repos and fixtures are built ($O)"
for k in $KINDS; do
  O=$(python3 "$CHECK" check "$W" "$PLUGIN" "$k" "$R/.github/workflows/$(wf_of "$k").yml" 2>&1); eq "$?" 0 "$k: structure and run pass on the real rendered template ${O:+($O)}"
done
# signing-rules is opt-in: rendered by --only, run from the vendored gate at the base, its findings uploaded at one pinned action
RSR="$TMP/repo-sr"; mkdir -p "$RSR"; git_ -C "$RSR" init -q -b main
O=$(cenv python3 "$PLUGIN/scripts/install_gates.py" --root "$RSR" --only signing-rules 2>&1); eq "$?" 0 "the installer renders signing-rules.yml (--only)"
SRW="$RSR/.github/workflows/signing-rules.yml"
grep -qxF "    runs-on: \${{ vars.CI_GATE_RUNNER || vars.CI_RUNNER || 'ubuntu-latest' }}" "$SRW" && ok "signing-rules.yml: runs-on is the runner variable with its fallback" || bad "signing-rules.yml: runs-on is not the default expression"
O=$(python3 "$CHECK" check "$W" "$PLUGIN" signing-rules "$SRW" 2>&1); eq "$?" 0 "signing-rules: structure and run pass on the real rendered template ${O:+($O)}"
sed 's/upload-artifact@[0-9a-f]\{40\}/upload-artifact@v4/' "$SRW" > "$TMP/sr-v4.yml"     # an input for the checker, not a break
RC=0; O=$(capped python3 "$CHECK" check "$W" "$PLUGIN" signing-rules "$TMP/sr-v4.yml" 2>&1) || RC=$?
eq "$RC" 1 "an unpinned actions/upload-artifact@v4 is refused"; has "$O" "FAIL \`uses: actions/upload-artifact@v4\` is neither local nor pinned by a full commit SHA" "…naming the pin"
sed 's/upload-artifact@[0-9a-f]\{40\}/upload-artifact@0123456789abcdef0123456789abcdef01234567/' "$SRW" > "$TMP/sr-sha.yml"     # an input for the checker, not a break
RC=0; O=$(capped python3 "$CHECK" check "$W" "$PLUGIN" signing-rules "$TMP/sr-sha.yml" 2>&1) || RC=$?
eq "$RC" 1 "actions/upload-artifact at another SHA is refused"; has "$O" "FAIL \`uses: actions/upload-artifact@0123456789abcdef0123456789abcdef01234567\`: only actions/checkout and actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 are allowed" "…naming the one allowed pin"

echo "== concurrency: only a new commit on a PR cancels (tests/fixtures/concurrency_check.py) =="
CONC="$HERE/fixtures/concurrency_check.py"
# the kit's own PR workflows hold the block and the draft rule: no known gap is left; a gap listed here that already passes is red,
# so the list cannot outlive the fix
KNOWN_GAP=""
for g in $KNOWN_GAP; do [ -f "$SRC_ROOT/$g" ] || bad "concurrency: KNOWN_GAP names $g, which does not exist: take it off"; done
for f in "$TPL"/*.yml "$R"/.github/workflows/*.yml "$SRW" "$SRC_ROOT"/.github/workflows/*.yml; do
  rel=${f#"$SRC_ROOT/"}; rel=${rel#"$TMP/"}
  O=$(python3 "$CONC" "$f" 2>&1); rc=$?
  case " $KNOWN_GAP " in
    *" $rel "*) [ "$rc" = 1 ] && has "$O" "no workflow-level concurrency block" "concurrency: $rel is a known gap (the kit's own workflows, signed by the owner)" \
                 || bad "concurrency: $rel passes now: take it off KNOWN_GAP";;
    *) eq "$rc" 0 "concurrency: $rel cancels only on a new commit$( [ "$rc" = 0 ] || printf ' (%s)' "$(printf '%s' "$O" | head -2)")";;
  esac
done

echo "== drafts and edits: what each rendered gate runs on (job if, evaluated) =="
ifv() { python3 "$CONC" --eval-if "$1" "$2" 2>&1 | awk '{print $2}' | sort -u | tr '\n' ' ' | sed 's/ $//'; }
# ifmat <workflow file> <label> <scenario=want>...
ifmat() {
  local f=$1 lab=$2 kv; shift 2
  for kv in "$@"; do eq "$(ifv "$f" "${kv%%=*}")" "${kv#*=}" "$lab on ${kv%%=*}: runs=${kv#*=}"; done
}
RW="$R/.github/workflows"
ifmat "$RW/pr-gates.yml" pr-gates edit-title=true edit-body=true edit-base=true edit-label=false draft-private=false draft-public=false \
  ready=true push=true
ifmat "$SRW" signing-rules edit-title=false edit-body=false edit-base=true draft-private=false ready=true
ifmat "$RW/pr-sensitive.yml" pr-sensitive edit-title=false edit-body=true edit-base=true draft-private=false draft-public=true \
  comment-draft-private=false comment-draft-public=true comment-ready=true comment-edited-ready=true comment-nodraft-private=false ready=true
# pr-gates runs on any body edit, so the exemption token sits in no expression: a token holding ${{ installs
R5="$TMP/repo5"; mkdir -p "$R5"; git_ -C "$R5" init -q -b main; put_cfg "$R5" '{"tokens": {"commit_exception": "SKIP ${{ x }}:"}}'
O=$(cenv python3 "$PLUGIN/scripts/install_gates.py" --root "$R5" 2>&1); eq "$?" 0 "a token holding \${{ installs (no template puts it in an expression)"

echo "== runners: the jobs one event of a ready PR starts (concurrency_check.py --count) =="
jobs_of() { python3 "$CONC" --count "$@" | sed -n 's/^jobs=//p'; }
eq "$(jobs_of push "$RW"/*.yml)" 3 "a push to a ready PR of a default install starts 3 jobs (it was 5: one per gate)"
eq "$(python3 "$CONC" --count push "$RW"/*.yml | grep -c -x -e pr-gates.yml/pr-gates -e pr-sensitive.yml/pr-sensitive -e pr-evidence.yml/evidence)" 3 \
  "…pr-gates, pr-sensitive and evidence"
eq "$(jobs_of edit-title "$RW"/*.yml)" 1 "a title edit: 1 job (pr-gates)"
eq "$(jobs_of edit-body "$RW"/*.yml)" 2 "a body edit: 2 jobs (pr-gates, pr-sensitive)"
eq "$(jobs_of edit-label "$RW"/*.yml)" 0 "control: an edit of nothing the gates read starts none"
RO="$TMP/repo-optin"; mkdir -p "$RO"; git_ -C "$RO" init -q -b main
cenv python3 "$PLUGIN/scripts/install_gates.py" --root "$RO" >/dev/null 2>&1; cenv python3 "$PLUGIN/scripts/install_gates.py" --root "$RO" --only signing-rules,kb-check >/dev/null 2>&1
eq "$(jobs_of push "$RO"/.github/workflows/*.yml)" 5 "with signing-rules and kb-check too: 5 jobs per push (it was 7)"
O=$(python3 - "$RW/pr-gates.yml" <<'PY'
import sys, yaml
steps = yaml.safe_load(open(sys.argv[1]))["jobs"]["pr-gates"]["steps"]
for g, script in (("pr-title", "pr_title.py"), ("pr-body", "pr_body.py"), ("commit-discipline", "commit_discipline.py")):
    mine = [s for s in steps if s.get("name") == g]
    runs = [s for s in steps if ".vibemaestro/gates/" + script in str(s.get("run", ""))]
    print(g, len(mine), len(runs), mine == runs, " ".join(str(mine[0].get("if")).split()) if mine else "-")
PY
)
for g in pr-title pr-body commit-discipline; do
  eq "$(printf '%s\n' "$O" | grep "^$g ")" "$g 1 1 True \${{ !cancelled() }}" "pr-gates: $g is one step named $g, the only one that runs its script, run whatever came before"
done
# small workflows: a pull_request_target gate and an edit-only job are judged on the commit too; a commit job passes
mini() {  # mini <label> <trigger> <job if> <expect: red|green>
  cat > "$TMP/mini.yml" <<EOT
name: mini
on:
  $2:
    types: [opened, edited, synchronize, ready_for_review]
concurrency:
  group: \${{ github.workflow }}-\${{ github.event.pull_request.number || github.ref }}-\${{ github.event.action == 'synchronize' && 'commit' || github.run_id }}
  cancel-in-progress: \${{ github.event.action == 'synchronize' }}
jobs:
  gate:
    if: $3
    runs-on: x
    steps:
      - run: true
  check:
    if: github.event.pull_request.draft == false
    runs-on: x
    steps:
      - run: true
EOT
  O=$(python3 "$CONC" "$TMP/mini.yml" 2>&1); rc=$?
  if [ "$4" = red ]; then
    [ "$rc" = 1 ] && has "$O" "job gate does not run on a new commit of a ready PR" "concurrency mini $1: red" || bad "concurrency mini $1: the checker stays green ($O)"
  else
    [ "$rc" = 0 ] && ok "concurrency mini $1: green" || bad "concurrency mini $1: red on a job that checks the commit ($O)"
  fi
}
mini target-opened-only pull_request_target "github.event.pull_request.draft == false && github.event.action == 'opened'" red
mini edit-only pull_request "github.event.pull_request.draft == false && github.event.action == 'edited' && github.event.changes.body" red
mini base-ref-gate pull_request "github.event.pull_request.draft == false && github.event.pull_request.base.ref == 'main' && github.event.action != 'synchronize'" red
mini name-in-parens pull_request "github.event.pull_request.draft == false && (github.event_name == 'issue_comment' || github.event.action == 'opened')" red
mini or-after-event pull_request "github.event_name == 'issue_comment' && github.event.issue.draft == false || github.event.pull_request.draft == false && github.event.action == 'opened'" red
mini or-before-event pull_request "github.event.pull_request.draft == false && github.event.action == 'opened' || github.event.issue.draft == false && github.event_name == 'issue_comment'" red
# the exemption parser itself: text it cannot read as one expression is no exemption
O=$(python3 -c '
import sys; sys.path.insert(0, sys.argv[1]); import concurrency_check as c
E = "github.event_name == '"'"'issue_comment'"'"'"
for t, want in ((E + " && x", True), ("${{ " + E + " && x }}", True), (E + " && ${{ x }}", False),
                (E + " && x) || (true", False), (E + " && (x || y", False), (E + " && '"'"'a", False)):
    if c._not_pr_job({"if": t}) != want:
        print("wrong:", t)
' "$(dirname "$CONC")" 2>&1)
[ -z "$O" ] && ok "exemption parser: partial \${{ }}, unbalanced parentheses and quotes are no exemption" || bad "exemption parser: $O"
mini target-on-commit pull_request_target "github.event.pull_request.draft == false" green

echo "== the kit's own workflows: no job can land on a hosted runner of a private repository (tests/fixtures/runs_on_check.py) =="
# The owner rule: every job of a private repo runs on our runners; a missing CI_RUNNER fails the run, it never falls back to a paid hosted one.
# The public repo (no runner of ours) falls back to ubuntu-latest. The templates install-gates writes into consumer repos are another matter (above).
RON="$HERE/fixtures/runs_on_check.py"
O=$(python3 "$RON" "$SRC_ROOT/.github/workflows" 2>&1); rc=$?
eq "$rc" 0 "runs-on: every job of .github/workflows answers a runner of ours, or fails, in a private repository ($(printf '%s' "$O" | grep -c '^FAIL') jobs red)"
has "$O" "jobs=9" "runs-on: the checker saw all 9 jobs (an empty glob cannot pass)"
mkdir -p "$TMP/ron"
# the one hosted exception (HOSTED_OK: windows-everyday.yml, run by hand on windows-latest) holds only by hand, for that file and job
ronw() {  # ronw <file name> <on: value> — a workflows directory holding only that file: the Windows test job with that trigger
  rm -rf "$TMP/ron/wf"; mkdir -p "$TMP/ron/wf"
  printf 'on: %s\njobs:\n  windows-everyday:\n    runs-on: windows-latest\n    steps: []\n' "$2" > "$TMP/ron/wf/$1"
}
ronw windows-everyday.yml '[workflow_dispatch, push]'
RC=0; O=$(capped python3 "$RON" "$TMP/ron/wf" 2>&1) || RC=$?
eq "$RC" 1 "runs-on break hosted-on-push: the Windows test with a push trigger as well is red (a hosted runner on every push)"
has "$O" "FAIL windows-everyday.yml windows-everyday: the owner's hosted exception holds only while workflow_dispatch is the sole trigger" "…naming why"
ronw windows-everyday.yml '{pull_request: {}}'
RC=0; O=$(capped python3 "$RON" "$TMP/ron/wf" 2>&1) || RC=$?
eq "$RC" 1 "runs-on break hosted-on-pr: the Windows test run on pull requests instead is red"
ronw other-windows.yml workflow_dispatch
RC=0; O=$(capped python3 "$RON" "$TMP/ron/wf" 2>&1) || RC=$?
eq "$RC" 1 "runs-on break hosted-elsewhere: the same job by hand in another file is red (the exception names one file)"
has "$O" "FAIL other-windows.yml windows-everyday: runs-on is 'windows-latest'" "…as a literal label"
# a workflow file named *.yaml is run by Actions too: the checker must read it, and must see its jobs
rm -rf "$TMP/ron/wf"; cp -R "$SRC_ROOT/.github/workflows" "$TMP/ron/wf"; printf 'on: push\njobs:\n  x:\n    runs-on: ubuntu-latest\n    steps: []\n' > "$TMP/ron/wf/zz.yaml"
O=$(python3 "$RON" "$TMP/ron/wf" 2>&1); rc=$?
[ "$rc" = 1 ] && has "$O" "FAIL zz.yaml x" "runs-on break yaml-extension: red (a job of a *.yaml file is judged)" || bad "runs-on break yaml-extension: the checker does not read *.yaml, the probe is blind"
has "$O" "jobs=10" "runs-on break yaml-extension: …and it counted the extra job"

echo; summary
