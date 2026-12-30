#!/bin/bash
# =============================================================================
# kit:owner-merge: one owner signature for one or several owner merges, each pinned to its head, on a fake GitHub
# =============================================================================
# Run: bash tests/test-kit-owner-merge.sh
#
# A machine is a scratch home, state directory and project with a copy of the plugin under test; the fake `gh`
# (tests/fixtures/owner_merge_gh.py) answers the kit's four calls from a JSON world and logs each merge it accepted.
#   [one-pr]              go exits 8; the owner signs; run merges it pinned to its head; the post-check names the merge commit
#   [many-files]          439 changed files (the PR diff refused above 300): the plan counts and hashes all, a rename by its new
#                         path; 3001 (the files API lists 3000): refused naming the limit, nothing merged; a files read that fails: refused
#   [three-prs-one-plan]  three PRs, two in one repository: three plan lines, PLAN-COUNT 3, Each matched, go exits 8; one signature
#                         and one run merge all three in order, the second after GitHub's UNKNOWN once the first merged
#   [head-moved]          a head that moved before rehearse, or after the owner signed: refused, nothing merged
#   [accept-red-not-red]  an accepted red that is green or absent, a red not accepted for that PR: refused naming the PR; a real
#                         accepted red, percent-encoded with a space, passes and the plan line shows it decoded
#   [stop-at-conflict]    the second PR conflicts once the first merged: the run stops there, the first stays merged and is named
#                         by the run and its undo, and baton reports the state unknown, never ok
#   [usage]               malformed arguments: rc 64 naming why, before any read
#   [checks-read]         the checks as the guarded merge reads them: a `|` in a name, a green run of another workflow with the
#                         same name, a newer skipped run, a red commit status and a green run of a cancelled workflow run hide no
#                         red; any red conclusion (startup_failure) can be accepted
#   [queued]              a merge GitHub only queues: the post-check fails, and the undo names it as one that may still merge
#   [merge-5xx]           GitHub answers HTTP 502 to a merge call: merged at the signed head on the read-back is a merge (the run
#                         goes on, run ok, no revert advice); merged at another head stops it, the state unknown (rc 5); still open
#                         at the signed head is tried once more (merged then, or refused); a GraphQL refusal is not tried again;
#                         another base, a PR that stays unreadable, or a retry's exit 0 on a PR another hand merged: rc 5
#   [owner-reason]        the guarded merge's dry run of each PR: a FAIL of deny (no touch_checks), or of own-inputs and touches
#                         (touch_checks), passes, its plan line on the card naming the guard's words and every denied and floor path
#                         (ten denied files, none cut, one with a space) and rehearse printing its UNDO line; a path with a line
#                         break prints escaped, so it forges neither a trust-files line nor a FAIL touches line where the guard
#                         prints none (no touch_checks); ?? on touches beside FAIL own-inputs is refused; a PR the guard passes, one it fails only
#                         on a red check the owner accepts, and one it cannot conclude on are refused at rehearse, and one such PR
#                         stops a sitting of two; a guard answer that moved after the signature stops the run before any merge
#   [gate-words]          a red touch check whose block is trust-touches v3: the sealed plan line counts the gate's words per PR; the
#                         --seal and the --queued dialog open with the sealed plan lines, verbatim; a v3 block the guard refuses is
#                         named there, and v2 says nothing; a sign with another description (or none), a plan the seal does not
#                         hold, or a queued item whose plan is not its own, is denied with no record; another baton's sign is as before
#   [round-stop-lane]     a PR whose only owner-merge reason is a pr-evidence round-stop of a fixed round-3 defect (a defect fix check,
#                         then a pass of the head at another commit, no comment edited) and that red check accepted: a card naming
#                         the defect, the fix commit and the passing fix check, merged only after the owner signs; no fix, a second
#                         defect, a pass of another commit or of the defect's own, an edited comment (before the card or after the
#                         signature), another red check accepted beside it, or comments that cannot be read are refused; a PR with
#                         another owner reason accepts the red pr-evidence as before
#   [round-stop-reach]    the lane when main moved on: a lane PR behind main reaches it when the guard with --behind auto passes the
#                         behind (not when it refuses: a code file both sides changed); a head that adds only a clean merge of main
#                         since the passing fix check reaches it (the gate's carry, on a scratch repository fetched by SHA through a
#                         fake ssh), leaving the user's git config as it was and no scratch repository behind; a commit of its own
#                         since, a merge edited by hand, or a repository that cannot be fetched is refused, nothing merged
#   [admin-lane]          a PR the guard passes (with --behind auto when only behind), given --admin, GitHub's merge state BLOCKED:
#                         a card saying the guard passes, the owner chose to sign it, BLOCKED names no rule, and any review
#                         decision; merged with --admin only after the owner signs (the coordinator's signature refused in modes
#                         manual and auto); without --admin, or another merge state (CLEAN, UNKNOWN, none): refused as before; a
#                         merge state, review decision, check or guard answer that moved after the signature refuses the run;
#                         merge.admin_bypass false changes nothing; a head ref named UNKNOWN waits for nothing; in a sitting
#                         beside a deny PR, behind at run, it keeps its signed plan line
#   [undo-differs]        a PR another hand merged at another head, or into another base, than its rehearsed UNDO line: the undo
#                         refuses it, naming both, with no revert advice; one queued at another head too, with the advice to take
#                         it out; a signed plan with no line for the PR is refused; the merge of the run beside it keeps its revert advice
#   [backmerge]           the guard's back-merge lane: a backmerge/* PR into main whose head is the release tip, or one merge of it
#                         with a main commit (either parent order), plans `by merge-commit` and merges with --merge; a merge above
#                         that merge, one with a parent not on main, a plain commit above the tip, an octopus, another head
#                         ref on release, another head ref holding a release tip main lacks, and a shape that cannot be read are
#                         refused, nothing merged; another head ref holding a release tip main holds squashes
# =============================================================================
set -uo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SRC_ROOT=$(CDPATH= cd -- "$HERE/.." && pwd)
# shellcheck source=fixtures/lib.sh
. "$HERE/fixtures/lib.sh"
# shellcheck source=fixtures/ports.sh
. "$HERE/fixtures/ports.sh"
# shellcheck source=fixtures/baton-owner.sh
. "$HERE/fixtures/baton-owner.sh"

PLUGIN="$SRC_ROOT/plugins/vibemaestro-sdlc"
TMP=$(mktemp -d); TMP=$(cd "$TMP" && pwd -P)
trap 'rm -rf "$TMP"' EXIT
clean_env "$TMP"
export PYTHONDONTWRITEBYTECODE=1
H0=$(tree_hash "$SRC_ROOT")

K=kit:owner-merge
DESC="Owner merge: sign the sealed plan lines shown in this dialog"   # the one description the hook takes for an owner merge
export BATON_ASK_DESC=$DESC
H1=1111111111111111111111111111111111111111
H2=2222222222222222222222222222222222222222
H3=3333333333333333333333333333333333333333
HX=9999999999999999999999999999999999999999
OUT="$TMP/out"; M=""; MP=""
# the fake ssh: `fakessh <root> <options> <host> "git-upload-pack '<owner/name>.git'"` serves <root>/<owner/name>.git (a
# machine's remote/, given in GIT_SSH_COMMAND), so the round-stop lane's fetch stays offline
FB="$TMP/fakebin"; mkdir -p "$FB"; GH=github.com
printf '%s\n' '#!/usr/bin/env bash' 'root=$1; shift' 'while [ $# -gt 1 ]; do shift; done' \
  "cmd=\${1%% *}; repo=\${1#* }; repo=\${repo//\\'/}; repo=\${repo#/}" 'exec git "${cmd#git-}" "$root/$repo"' > "$FB/fakessh"
chmod +x "$FB/fakessh"

# machine <key>=<head>... — a fresh machine whose world holds these open, mergeable PRs into main, each changing one workflow
# file, each head with two green checks
machine() {
  M=$(fresh); MP="$M/plugin"; mkdir -p "$M/home" "$M/state" "$M/proj" "$M/bin"
  mk_plugin_copy "$MP"
  python3 - "$M/world.json" "$@" <<'PY'
import json, sys
w = {"prs": {}, "checks": {}}
for kv in sys.argv[2:]:
    key, head = kv.split("=")
    w["prs"][key] = {"state": "OPEN", "isDraft": False, "head": head, "mergeable": "MERGEABLE", "base": "main",
                     "files": [".github/workflows/ci.yml"]}
    w["checks"]["%s@%s" % (key.split("#")[0], head)] = [["bash tests/run-all.sh", "2026-11-01T10:00:00Z", "completed", "success"],
                                                         ["internal-term scan", "2026-11-01T10:00:00Z", "completed", "success"]]
json.dump(w, open(sys.argv[1], "w"))
PY
  : > "$M/merges.log"
  printf '#!/bin/sh\nexec python3 -I -B "%s" "%s" "%s" "$@"\n' "$HERE/fixtures/owner_merge_gh.py" "$M/world.json" "$M/merges.log" > "$M/bin/gh"
  chmod +x "$M/bin/gh"
}
# wset <python statement over w> — change the world (the test's input, not a break)
wset() { python3 -c 'import json, sys; p = sys.argv[1]; w = json.load(open(p)); exec(sys.argv[2]); json.dump(w, open(p, "w"))' "$M/world.json" "$@"; }
# b <baton args...> — rc of the machine's baton.py, run from its project with the fake gh first on PATH (and $B_ENV, one VAR=value,
# when set); the output is in $OUT.
# A `sign --by owner` first goes through the plugin's guard hook (owner_asked), as the owner's click on the dialog does.
b() {
  local BT_ENV=(HOME="$M/home" CLAUDE_CONFIG_DIR="$M/home/.claude" CLAUDE_PROJECT_DIR="$M/proj")
  [ "${1:-} ${2:-} ${3:-}" = "sign --by owner" ] && owner_asked "$MP" "$M/proj" "$M/state" s-owner "${@:2}" >/dev/null
  ( export PATH="$M/bin:$PATH"; cd "$M/proj" && cenv HOME="$M/home" CLAUDE_CONFIG_DIR="$M/home/.claude" XDG_STATE_HOME="$M/state" \
      CLAUDE_PROJECT_DIR="$M/proj" CLAUDE_CODE_SESSION_ID=s-owner MERGE_GUARD_RETRY_WAIT_S=0 GIT_SSH_COMMAND="$FB/fakessh $M/remote" \
      ${B_ENV:+"$B_ENV"} python3 "$MP/scripts/baton.py" "$@" ) > "$OUT" 2>&1
  echo $?
}
# signed <args...> — rehearse, then the owner signs with the seal it printed; prints the sign rc
signed() {
  local seal
  b rehearse "$K" "$@" >/dev/null
  seal=$(sed -n 's/^seal \([^ ]*\) .*/\1/p' "$OUT")
  b sign --by owner --seal "${seal:-none}" "$K" "$@"
}
# bc <baton args...> — b for a call that must be refused or fail: through capped (tests/fixtures/capped.sh), as a negative case runs
bc() { capped b "$@"; }
merges() { cat "$M/merges.log"; }
# runlog — the full output of the last quiet `run` (its last line names the file)
runlog() { cat "$(sed -n 's/^run: .* — \(\/.*\.log\)$/\1/p' "$OUT")"; }
# the owner reason the guarded merge gives a world's PR (its one workflow file denied), as each plan line carries it
OWN='owner reason deny: 2 deny glob(s); denied: .github/workflows/ci.yml; denied .github/workflows/ci.yml; floor none'
plan_of() { printf "merge %s head %s into main by squash (1 files sha b1e4fcd28055c712; $OWN; checks %s, accepted red %s, no-checks no; image none none; admin %s; GitHub pins the head)" "$@"; }

fam_one_pr() {
  machine "o/r#1=$H1"
  eq "$(b check "$K")" 0 "[one-pr] check kit:owner-merge: rc 0"
  eq "$(b go "$K" o/r 1 "$H1")" 8 "[one-pr] go: exit 8 (Stops security-boundary, owner-acts: the owner signs)"
  hasline "$(sed 's/^ *//' "$OUT")" "1. $(plan_of o/r#1 "$H1" "2/2 green" none no)" "[one-pr] …the card's plan line: PR, head, files count and hash, checks, accepted reds, admin"
  empty "$(merges)" "[one-pr] …nothing merged before the signature"
  eq "$(signed o/r 1 "$H1")" 0 "[one-pr] the owner signs: rc 0"
  eq "$(b run "$K" o/r 1 "$H1")" 0 "[one-pr] run: rc 0"
  eq "$(merges)" "merge o/r#1 match $H1 admin no" "[one-pr] …one squash merge, pinned to the head"
  hasline "$(runlog | sed 's/^ *//')" "o/r#1 merged as b7938c3cf2ad172b2df04fedf29404ac96d9509c" "[one-pr] …the post-check names the merge commit"
}

fam_many_files() {
  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"]["files"] += ["src/f%03d.py" % i for i in range(438)]; w["prs"]["o/r#1"]["renamed"] = {"src/f000.py": "old/f000.py"}'
  eq "$(b rehearse "$K" o/r 1 "$H1")" 0 "[many-files] 439 changed files, the diff refused as GitHub does above 300: rehearse rc 0"
  hasline "$(sed 's/^ *//' "$OUT")" "PLAN merge o/r#1 head $H1 into main by squash (439 files sha c216fc645494aee4; $OWN; checks 2/2 green, accepted red none, no-checks no; image none none; admin no; GitHub pins the head)" \
    "[many-files] …the plan line counts and hashes every file, a renamed file by its new path only (as gh pr diff --name-only)"
  wset 'w["prs"]["o/r#1"]["files"] += ["src/g%04d.py" % i for i in range(2562)]'
  eq "$(bc rehearse "$K" o/r 1 "$H1")" 1 "[many-files] 3001 changed files, the files API lists 3000: rehearse refused"
  has "$(cat "$OUT")" "REFUSE o/r#1: 3000 changed files read, and GitHub's files API lists at most 3000: the list may be cut" "[many-files] …naming the limit"
  empty "$(merges)" "[many-files] …nothing merged"
  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"]["files_fail"] = True'
  eq "$(bc rehearse "$K" o/r 1 "$H1")" 1 "[many-files] the files API answers 502: rehearse refused"
  has "$(cat "$OUT")" "REFUSE o/r#1: cannot read the changed files" "[many-files] …as a diff it could not read was"
}

fam_three() {
  local args=(o/r 1 "$H1" o/r 2 "$H2" --admin o/q 7 "$H3")
  machine "o/r#1=$H1" "o/r#2=$H2" "o/q#7=$H3"
  wset 'w["prs"]["o/r#1"]["on_merge"] = {"o/r#2": {"unknown_reads": 1}}'
  eq "$(b rehearse "$K" "${args[@]}")" 0 "[three-prs-one-plan] rehearse: rc 0"
  eq "$(grep -c '^ *PLAN merge ' "$OUT")" 3 "[three-prs-one-plan] …three plan lines"
  hasline "$(sed 's/^ *//' "$OUT")" "PLAN-COUNT 3" "[three-prs-one-plan] …PLAN-COUNT 3"
  eq "$(grep -c '^ *ok  *merge .*  ~  merge \*$' "$OUT")" 3 "[three-prs-one-plan] …each plan line matches Each merge *"
  hasline "$(sed 's/^ *//' "$OUT")" "PLAN $(plan_of o/r#2 "$H2" "2/2 green" none yes)" "[three-prs-one-plan] …the second line carries its own admin yes"
  eq "$(b go "$K" "${args[@]}")" 8 "[three-prs-one-plan] go: exit 8, one card"
  empty "$(merges)" "[three-prs-one-plan] …nothing merged before the signature"
  eq "$(signed "${args[@]}")" 0 "[three-prs-one-plan] ONE owner signature: rc 0"
  eq "$(b run "$K" "${args[@]}")" 0 "[three-prs-one-plan] one run: rc 0"
  eq "$(merges)" "merge o/r#1 match $H1 admin no
merge o/r#2 match $H2 admin yes
merge o/q#7 match $H3 admin no" "[three-prs-one-plan] …three merges in the given order, each pinned, admin only where asked"
  eq "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["prs"]["o/r#2"]["unknown_reads"])' "$M/world.json")" 0 \
     "[three-prs-one-plan] …the second PR was read again after GitHub answered UNKNOWN"
  hasline "$(runlog | sed 's/^ *//')" "o/q#7 merged as 43476b20d40fcf8b16cf79c61f553fbf1da8d291" "[three-prs-one-plan] …the post-check reads the last one merged"
}

fam_head_moved() {
  machine "o/r#1=$H1" "o/r#2=$HX"
  eq "$(bc rehearse "$K" o/r 1 "$H1" o/r 2 "$H2")" 1 "[head-moved] rehearse: rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#2: head is $HX, not the post-checked $H2" "[head-moved] …names the PR and its head"
  has "$(cat "$OUT")" "the rehearse phase exited 3" "[head-moved] …the kit's own exit is 3"
  eq "$(bc go "$K" o/r 1 "$H1" o/r 2 "$H2")" 1 "[head-moved] go: rc 1, stopped at rehearse"
  empty "$(merges)" "[head-moved] …nothing merged, not even the PR before it"
  machine "o/r#1=$H1" "o/r#2=$H2"
  eq "$(signed o/r 1 "$H1" o/r 2 "$H2")" 0 "[head-moved] the owner signs both"
  wset 'w["prs"]["o/r#2"]["head"] = "'"$HX"'"'
  eq "$(bc run "$K" o/r 1 "$H1" o/r 2 "$H2")" 3 "[head-moved] the second head moved after the signature: run refused (rc 3)"
  has "$(cat "$OUT")" "REFUSE o/r#2: head is $HX, not the post-checked $H2" "[head-moved] …naming the PR"
  empty "$(merges)" "[head-moved] …nothing merged"
  eq "$(bc run "$K" o/r 1 "$H1" o/r 2 "$H2" o/r 3 "$H3")" 3 "[head-moved] a PR appended after the seal: run refused (rc 3)"
  empty "$(merges)" "[head-moved] …nothing merged"
}

fam_accept() {
  machine "o/r#1=$H1" "o/r#2=$H2"
  wset 'w["checks"]["o/r@'"$H1"'"][1][3] = "failure"'
  eq "$(bc rehearse "$K" o/r 1 "$H1" --accept-red bash%20tests/run-all.sh o/r 2 "$H2")" 1 "[accept-red-not-red] accept a green check: rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: --accept-red bash tests/run-all.sh: it is not red (ci/bash tests/run-all.sh|completed|success|green)" \
      "[accept-red-not-red] …names the PR, the check and its state"
  eq "$(bc rehearse "$K" o/r 1 "$H1" --accept-red lint o/r 2 "$H2")" 1 "[accept-red-not-red] accept a check the head lacks: rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: --accept-red lint: no such check on the head" "[accept-red-not-red] …no such check"
  eq "$(bc rehearse "$K" o/r 1 "$H1" o/r 2 "$H2")" 1 "[accept-red-not-red] a red not accepted: rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: checks: 1 green + 0 accepted red of 2 on the head" "[accept-red-not-red] …counts green and accepted red"
  wset 'w["checks"]["o/r@'"$H2"'"][1][3] = "failure"'
  eq "$(bc rehearse "$K" o/r 1 "$H1" --accept-red internal-term%20scan o/r 2 "$H2")" 1 "[accept-red-not-red] the same red on the next PR, accepted only for the first: rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#2: checks: 1 green + 0 accepted red of 2 on the head" "[accept-red-not-red] …the acceptance binds its own PR"
  eq "$(b rehearse "$K" o/r 1 "$H1" --accept-red internal-term%20scan o/r 2 "$H2" --accept-red internal-term%20scan)" 0 \
     "[accept-red-not-red] a real red, percent-encoded with a space, accepted for each PR: rc 0"
  hasline "$(sed 's/^ *//' "$OUT")" "PLAN $(plan_of o/r#1 "$H1" "1/2 green" "internal-term scan" no)" "[accept-red-not-red] …the plan line shows the name decoded"
}

fam_conflict() {
  machine "o/r#1=$H1" "o/r#2=$H2"
  wset 'w["prs"]["o/r#1"]["on_merge"] = {"o/r#2": {"mergeable": "CONFLICTING"}}'
  eq "$(b go "$K" o/r 1 "$H1" o/r 2 "$H2")" 8 "[stop-at-conflict] go: exit 8"
  eq "$(signed o/r 1 "$H1" o/r 2 "$H2")" 0 "[stop-at-conflict] the owner signs both"
  eq "$(bc run "$K" o/r 1 "$H1" o/r 2 "$H2")" 5 "[stop-at-conflict] run: rc 5, the state unknown"
  eq "$(merges)" "merge o/r#1 match $H1 admin no" "[stop-at-conflict] …the first merged, the second not"
  has "$(cat "$OUT")" "REFUSE o/r#2: GitHub reports CONFLICTING" "[stop-at-conflict] …the run names why it stopped"
  has "$(cat "$OUT")" "STOPPED at o/r#2: a precondition fails; merged before the stop: o/r#1" "[stop-at-conflict] …and the PR already merged"
  has "$(cat "$OUT")" "merged, not undone: o/r#1 as b7938c3cf2ad172b2df04fedf29404ac96d9509c: open a revert PR" "[stop-at-conflict] …the undo names it too"
  has "$(cat "$OUT")" "run FAILED (run-failed) and undo FAILED: the state is unknown, tell the owner" "[stop-at-conflict] …baton reports the state unknown"
  hasnt "$(cat "$OUT")" "run ok" "[stop-at-conflict] …never run ok"
  empty "$(ls "$M/state/vibemaestro/baton/records" 2>/dev/null | grep '^kit-owner-merge-unconfirmed-')" "[stop-at-conflict] …no undo record left: the merge before the stop was settled (R3-2)"
  hasnt "$(cat "$OUT")" "kept for putting the state back by hand" "[stop-at-conflict] …and baton keeps nothing for it"
}

fam_checks_read() {
  machine "o/r#1=$H1"
  wset 'w["checks"]["o/r@'"$H1"'"].append(["lint|skipped|completed|success", "2026-11-01T10:00:00Z", "completed", "failure"])'
  eq "$(bc rehearse "$K" o/r 1 "$H1")" 1 "[checks-read] a red run whose name holds |: rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: checks: 2 green + 0 accepted red of 3 on the head" "[checks-read] …it counts red, not as the green it spells"
  machine "o/r#1=$H1"
  wset 'w["checks"]["o/r@'"$H1"'"] += [["build", "2026-11-01T10:00:00Z", "completed", "failure", "ci"], ["build", "2026-11-01T10:05:00Z", "completed", "success", "other"]]'
  eq "$(bc rehearse "$K" o/r 1 "$H1")" 1 "[checks-read] a red build, and a later green build of another workflow: rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: checks: 3 green + 0 accepted red of 4 on the head" "[checks-read] …the green one hides nothing"
  machine "o/r#1=$H1"
  wset 'w["checks"]["o/r@'"$H1"'"] += [["build", "2026-11-01T10:00:00Z", "completed", "failure"], ["build", "2026-11-01T10:05:00Z", "completed", "skipped"]]'
  eq "$(bc rehearse "$K" o/r 1 "$H1")" 1 "[checks-read] a red build, then a skipped run of it (GitHub lists only the newest by default): rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: checks: 2 green + 0 accepted red of 3 on the head" "[checks-read] …every run is read, and the skipped one hides no red"
  machine "o/r#1=$H1"
  wset 'w["statuses"] = {"o/r@'"$H1"'": [["external-ci", "failure", "2026-11-01T10:00:00Z"]]}'
  eq "$(bc rehearse "$K" o/r 1 "$H1")" 1 "[checks-read] a red commit status beside green check runs: rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: checks: 2 green + 0 accepted red of 3 on the head" "[checks-read] …the status counts"
  eq "$(bc rehearse "$K" o/r 1 "$H1" --no-checks)" 1 "[checks-read] --no-checks on a head with a status: rc 1"
  wset 'w["checks"] = {}'
  eq "$(bc rehearse "$K" o/r 1 "$H1" --no-checks)" 1 "[checks-read] --no-checks on a head with only a red status: rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: --no-checks: the head has 1 checks; judge them instead" "[checks-read] …the status is a check"
  machine "o/r#1=$H1"
  wset 'w["workflow_runs"] = {"o/r@'"$H1"'/ci": {"status": "completed", "conclusion": "cancelled"}}'
  eq "$(bc rehearse "$K" o/r 1 "$H1")" 1 "[checks-read] green check runs of a cancelled workflow run: rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: checks: 0 green + 0 accepted red of 2 on the head" "[checks-read] …read red: a token rewrites a check run, not its workflow run"
  machine "o/r#1=$H1"
  wset 'w["workflow_runs"] = {"o/r@'"$H1"'/ci": {"status": "completed", "conclusion": "failure"}}'
  eq "$(bc rehearse "$K" o/r 1 "$H1")" 1 "[checks-read] a red workflow run whose check runs all say green: rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: checks: 0 green + 0 accepted red of 2 on the head" "[checks-read] …read red: one of them was rewritten"
  machine "o/r#1=$H1"
  wset 'w["checks"]["o/r@'"$H1"'"] = [[c[0], c[1], c[2], "skipped"] for c in w["checks"]["o/r@'"$H1"'"]]'
  eq "$(bc rehearse "$K" o/r 1 "$H1")" 1 "[checks-read] only skipped runs on the head: rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: no check run passed on the head (only skipped runs or statuses)" "[checks-read] …no check run passed"
  wset 'w["checks"] = {}; w["statuses"] = {"o/r@'"$H1"'": [["external-ci", "success", "2026-11-01T10:00:00Z"]]}'
  eq "$(bc rehearse "$K" o/r 1 "$H1")" 1 "[checks-read] only a success status, no check run: rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: no check run passed on the head (only skipped runs or statuses)" "[checks-read] …a status alone does not pass"
  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"]["base"] = "rel|x"'
  eq "$(b rehearse "$K" o/r 1 "$H1")" 0 "[checks-read] a base branch whose name holds |: rc 0"
  has "$(cat "$OUT")" "PLAN merge o/r#1 head $H1 into rel|x by squash (1 files" "[checks-read] …the base read whole"
  machine "o/r#1=$H1"
  wset 'w["checks"]["o/r@'"$H1"'"][1][3] = "startup_failure"'
  eq "$(b rehearse "$K" o/r 1 "$H1" --accept-red internal-term%20scan)" 0 "[checks-read] a startup_failure, accepted: rc 0"
  hasline "$(sed 's/^ *//' "$OUT")" "PLAN $(plan_of o/r#1 "$H1" "1/2 green" "internal-term scan" no)" "[checks-read] …accepted red, by name"
}

fam_queued() {
  machine "o/r#1=$H1" "o/r#2=$H2"
  wset 'w["prs"]["o/r#1"]["queue"] = True'
  eq "$(signed o/r 1 "$H1" o/r 2 "$H2")" 0 "[queued] the owner signs both"
  eq "$(bc run "$K" o/r 1 "$H1" o/r 2 "$H2")" 5 "[queued] the first PR only queued: rc 5, the state unknown"
  eq "$(merges)" "queued o/r#1 match $H1 admin no
merge o/r#2 match $H2 admin no" "[queued] …GitHub queued the first, merged the second"
  has "$(cat "$OUT")" "o/r#1 is not merged at $H1 (state OPEN)" "[queued] …the post-check names the one not merged"
  has "$(cat "$OUT")" "queued, may still merge: o/r#1: disable its auto-merge or take it out of the queue now" "[queued] …the undo names it as queued"
  has "$(cat "$OUT")" "merged, not undone: o/r#2 as ff3375404e9f892364ea66c74d4f553d7540944a: open a revert PR" "[queued] …and the merged one"
  has "$(cat "$OUT")" "run FAILED (postcheck-failed) and undo FAILED: the state is unknown, tell the owner" "[queued] …never undo ok"
}

fam_5xx() {
  machine "o/r#1=$H1" "o/r#2=$H2"
  wset 'w["prs"]["o/r#1"]["merge_5xx"] = ["landed"]'
  eq "$(signed o/r 1 "$H1" o/r 2 "$H2")" 0 "[merge-5xx] the owner signs both"
  eq "$(b run "$K" o/r 1 "$H1" o/r 2 "$H2")" 0 "[merge-5xx] 502 on the first merge, which landed at its signed head: run rc 0"
  has "$(cat "$OUT")" "run: ok" "[merge-5xx] …run: ok"
  eq "$(merges)" "merge o/r#1 match $H1 admin no
merge o/r#2 match $H2 admin no" "[merge-5xx] …one call each: the run went on to the second PR"
  has "$(runlog)" "o/r#1: the merge call failed (HTTP 502), but the PR reads merged at its signed head as b7938c3cf2ad172b2df04fedf29404ac96d9509c: the merge landed" \
      "[merge-5xx] …the run names the 502 and the merge it read back"
  hasnt "$(cat "$OUT"; runlog)" "open a revert PR" "[merge-5xx] …no revert advice (the header's Undo line names one only in general)"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"].update(merge_5xx=["landed"], merged_head="'"$HX"'")'
  eq "$(signed o/r 1 "$H1")" 0 "[merge-5xx] the owner signs"
  eq "$(bc run "$K" o/r 1 "$H1")" 5 "[merge-5xx] 502, and the PR reads merged at another head: rc 5, the state unknown"
  has "$(cat "$OUT")" "STOPPED at o/r#1: the merge call failed (HTTP 502) and the PR reads MERGED at head $HX into main, merge commit b7938c3cf2ad172b2df04fedf29404ac96d9509c: not merged at its signed head and base, the state is unknown; merged before the stop: none" \
      "[merge-5xx] …the run stops there, naming what it read and the state unknown"
  has "$(cat "$OUT")" "run FAILED (run-failed) and undo FAILED: the state is unknown, tell the owner" "[merge-5xx] …never run ok"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"].update(merge_5xx=["landed"], merged_base="release")'
  eq "$(signed o/r 1 "$H1")" 0 "[merge-5xx] the owner signs"
  eq "$(bc run "$K" o/r 1 "$H1")" 5 "[merge-5xx] 502, and the PR reads merged at its head but into another base: rc 5"
  has "$(cat "$OUT")" "the PR reads MERGED at head $H1 into release" "[merge-5xx] …the base is part of the signed merge"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"].update(merge_5xx=["landed"], view_fail_after_merge=2)'
  eq "$(signed o/r 1 "$H1")" 0 "[merge-5xx] the owner signs"
  eq "$(b run "$K" o/r 1 "$H1")" 0 "[merge-5xx] 502 on a merge that landed, and the PR unreadable twice: read again, run rc 0"
  eq "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["view_fail"])' "$M/world.json")" 0 "[merge-5xx] …both failed reads were spent"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"].update(merge_5xx=["landed"], view_fail_after_merge=9)'
  eq "$(signed o/r 1 "$H1")" 0 "[merge-5xx] the owner signs"
  eq "$(bc run "$K" o/r 1 "$H1")" 5 "[merge-5xx] 502, and the PR stays unreadable: rc 5, the state unknown"
  has "$(cat "$OUT")" "STOPPED at o/r#1: the merge call failed (HTTP 502) and the PR cannot be read back: it may have merged, the state is unknown; merged before the stop: none" \
      "[merge-5xx] …the stop says it may have merged, not that it was refused"
  has "$(cat "$OUT")" "unread, and the run's merge call may have landed: o/r#1: the state is unknown" "[merge-5xx] …the undo, unable to read it, holds it as unknown (N1b)"
  hasnt "$(cat "$OUT")" "the way back is a revert PR each" "[merge-5xx] …with no revert advice"

  machine "o/r#1=$H1" "o/r#2=$H2"
  wset 'w["prs"]["o/r#2"].update(merge_5xx=["landed"], view_fail_after_merge=3)'
  eq "$(signed o/r 1 "$H1" o/r 2 "$H2")" 0 "[merge-5xx] the owner signs both"
  eq "$(bc run "$K" o/r 1 "$H1" o/r 2 "$H2")" 5 "[merge-5xx] the second merge lands with a 502 and stays unreadable through the run: rc 5"
  has "$(cat "$OUT")" "merged, not undone: o/r#1 as b7938c3cf2ad172b2df04fedf29404ac96d9509c: open a revert PR" \
      "[merge-5xx] …the undo keeps the revert line for the merge before the stop"
  has "$(cat "$OUT")" "merged at its signed head, not confirmed by the run: o/r#2 as ff3375404e9f892364ea66c74d4f553d7540944a: the owner decides whether it stays" \
      "[merge-5xx] …and leaves the merge the run could not confirm to the owner"
  hasnt "$(cat "$OUT")" "o/r#2 as ff3375404e9f892364ea66c74d4f553d7540944a: open a revert PR" "[merge-5xx] …no revert advice for it"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"].update(merge_5xx=["lost", "late"])'
  eq "$(signed o/r 1 "$H1")" 0 "[merge-5xx] the owner signs"
  eq "$(bc run "$K" o/r 1 "$H1")" 5 "[merge-5xx] 502 twice, the second merge lands but reads open until after the run: rc 5 (N1a)"
  has "$(cat "$OUT")" "STOPPED at o/r#1: the merge call failed (HTTP 502) on one more try, the PR open at its signed head; a merge call may still land, the state is unknown; merged before the stop: none" \
      "[merge-5xx] …the run stops refused, as it read, and says a call may still land"
  has "$(cat "$OUT")" "merged at its signed head, not confirmed by the run: o/r#1 as b7938c3cf2ad172b2df04fedf29404ac96d9509c: the owner decides whether it stays" \
      "[merge-5xx] …the undo, reading it merged, leaves it to the owner"
  hasnt "$(cat "$OUT")" "open a revert PR" "[merge-5xx] …no revert advice for the run's own merge (the symptom this fixes)"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"].update(merge_5xx=["lost", "late"], late_reads=2)'
  eq "$(signed o/r 1 "$H1")" 0 "[merge-5xx] the owner signs"
  eq "$(bc run "$K" o/r 1 "$H1")" 5 "[merge-5xx] 502 twice, the second merge reads open through the run and its undo: rc 5, the state unknown (R1)"
  has "$(cat "$OUT")" "open at its signed head, and the run's merge call may still land: o/r#1: the state is unknown" "[merge-5xx] …the undo holds it"
  hasnt "$(cat "$OUT")" "nothing merged: nothing to undo" "[merge-5xx] …never 'nothing merged'"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"]["merge_5xx"] = ["dropped"]'
  eq "$(signed o/r 1 "$H1")" 0 "[merge-5xx] the owner signs"
  eq "$(b run "$K" o/r 1 "$H1")" 0 "[merge-5xx] the merge lands, then gh loses the connection (http2: client connection lost): run rc 0 (B1)"
  has "$(runlog)" "o/r#1: the merge call failed (an error that is not GitHub's refusal), but the PR reads merged at its signed head as b7938c3cf2ad172b2df04fedf29404ac96d9509c: the merge landed" \
      "[merge-5xx] …any error but GitHub's refusal may have landed"

  machine "o/r#1=$H1" "o/r#2=$H2"
  wset 'w["prs"]["o/r#1"].update(merge_5xx=["lost"], queue=True, after_call={"head": "'"$HX"'", "autoMerge": False})'
  eq "$(signed o/r 1 "$H1" o/r 2 "$H2")" 0 "[merge-5xx] the owner signs both"
  eq "$(bc run "$K" o/r 1 "$H1" o/r 2 "$H2")" 4 "[merge-5xx] 502, the second call queues it, then its head moves (the queue drops it): the run stops, undo confirms nothing merged, rc 4 (D1)"
  has "$(cat "$OUT")" "STOPPED at o/r#1: the merge call exited 0 on the second try and the PR reads OPEN at head $HX into main" \
      "[merge-5xx] …the run stops there, the state unknown"
  eq "$(merges)" "502 o/r#1 match $H1
queued o/r#1 match $H1 admin no" "[merge-5xx] …and does not go on to merge the second PR"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"].update(merge_5xx=["lost"], queue=True, after_call={"autoMerge": False})'
  eq "$(signed o/r 1 "$H1")" 0 "[merge-5xx] the owner signs"
  eq "$(bc run "$K" o/r 1 "$H1")" 5 "[merge-5xx] 502, the second call queues it with no auto-merge request (a merge queue), the post-check fails: rc 5 (R3-1)"
  has "$(cat "$OUT")" "open at its signed head, and the run's merge call may still land: o/r#1: the state is unknown" "[merge-5xx] …the undo holds it"
  hasnt "$(cat "$OUT")" "nothing merged: nothing to undo" "[merge-5xx] …never 'nothing merged'"

  machine "o/r#1=$H1" "o/r#2=$H2"
  wset 'w["prs"]["o/r#1"].update(merge_5xx=["lost"], queue=True, after_call={"autoMerge": False}); w["prs"]["o/r#2"]["merge_5xx"] = ["refused"]'
  eq "$(signed o/r 1 "$H1" o/r 2 "$H2")" 0 "[merge-5xx] the owner signs both"
  eq "$(bc run "$K" o/r 1 "$H1" o/r 2 "$H2")" 5 "[merge-5xx] the first queued after a 502, the second refused: rc 5"
  has "$(cat "$OUT")" "STOPPED at o/r#2: the merge was refused; merged before the stop: none; queued after a failed call, may still land: o/r#1 (the owner decides)" \
      "[merge-5xx] …the stop line names the queued PR as one that may still land, not as one to revert"
  hasnt "$(cat "$OUT")" "open a revert PR" "[merge-5xx] …no revert advice"
  has "$(cat "$OUT")" "open at its signed head, and the run's merge call may still land: o/r#1: the state is unknown" "[merge-5xx] …the undo holds the first"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"].update(merge_5xx=["lost"], queue=True)'
  eq "$(signed o/r 1 "$H1")" 0 "[merge-5xx] the owner signs"
  eq "$(bc run "$K" o/r 1 "$H1")" 5 "[merge-5xx] 502, then the second call only queues it: rc 5, as a first call that queues"
  has "$(cat "$OUT")" "queued, may still merge: o/r#1: disable its auto-merge or take it out of the queue now" "[merge-5xx] …the undo names it queued"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"].update(merge_5xx=["lost", "raced"], merged_head="'"$HX"'")'
  eq "$(signed o/r 1 "$H1")" 0 "[merge-5xx] the owner signs"
  eq "$(bc run "$K" o/r 1 "$H1")" 5 "[merge-5xx] 502, then another hand merges another head and the retry exits 0 (already merged): rc 5"
  has "$(cat "$OUT")" "STOPPED at o/r#1: the merge call exited 0 on the second try and the PR reads MERGED at head $HX into main" \
      "[merge-5xx] …the retry's exit 0 is read again, not taken as the merge"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"]["merge_5xx"] = ["lost", "lost"]'
  eq "$(signed o/r 1 "$H1")" 0 "[merge-5xx] the owner signs"
  eq "$(bc run "$K" o/r 1 "$H1")" 5 "[merge-5xx] 502 twice, the PR still open at its head: the run fails, and its undo, the calls maybe still landing, says the state unknown (rc 5)"
  eq "$(merges)" "502 o/r#1 match $H1
502 o/r#1 match $H1" "[merge-5xx] …exactly one more try"
  has "$(cat "$OUT")" "o/r#1: the merge call failed (HTTP 502) and the PR, read again after 0 s, is still open at its signed head: one more try" \
      "[merge-5xx] …names the retry"
  has "$(cat "$OUT")" "STOPPED at o/r#1: the merge call failed (HTTP 502) on one more try, the PR open at its signed head; a merge call may still land, the state is unknown; merged before the stop: none" \
      "[merge-5xx] …then the refused stop"
  has "$(cat "$OUT")" "open at its signed head, and the run's merge call may still land: o/r#1: the state is unknown" "[merge-5xx] …the undo holds it open, never 'nothing merged' (R1)"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"]["merge_5xx"] = ["lost"]'
  eq "$(signed o/r 1 "$H1")" 0 "[merge-5xx] the owner signs"
  eq "$(b run "$K" o/r 1 "$H1")" 0 "[merge-5xx] 502 once, the PR still open: the second try merges, run rc 0"
  eq "$(merges)" "502 o/r#1 match $H1
merge o/r#1 match $H1 admin no" "[merge-5xx] …a lost call, then the merge"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"]["merge_5xx"] = ["timeout"]'
  eq "$(signed o/r 1 "$H1")" 0 "[merge-5xx] the owner signs"
  eq "$(b run "$K" o/r 1 "$H1")" 0 "[merge-5xx] GitHub's own query timeout (status 200), the PR still open: tried once more, run rc 0"
  eq "$(merges)" "timeout o/r#1 match $H1
merge o/r#1 match $H1 admin no" "[merge-5xx] …a timed-out call, then the merge"

  machine "o/r#1=$H1"
  eq "$(signed o/r 1 "$H1")" 0 "[merge-5xx] the owner signs"
  : > "$M/state/vibemaestro/baton/records"      # not a break: the run's input, a records path that is a file, so no record can be written
  eq "$(bc run "$K" o/r 1 "$H1")" 4 "[merge-5xx] the undo record cannot be written: no merge call, nothing merged (rc 4)"
  empty "$(merges)" "[merge-5xx] …no merge call made"
  has "$(cat "$OUT")" "cannot be written: no merge call made; merged before the stop: none" "[merge-5xx] …the stop says why"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"]["merge_5xx"] = ["blocked"]'
  eq "$(signed o/r 1 "$H1")" 0 "[merge-5xx] the owner signs"
  eq "$(bc run "$K" o/r 1 "$H1")" 4 "[merge-5xx] gh's own refusal before any request (not mergeable: base branch policy): nothing merged (rc 4)"
  eq "$(merges)" "blocked o/r#1 match $H1" "[merge-5xx] …not tried again"
  has "$(cat "$OUT")" "STOPPED at o/r#1: the merge was refused; merged before the stop: none" "[merge-5xx] …the refused stop"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"]["merge_5xx"] = ["refused"]'
  eq "$(signed o/r 1 "$H1")" 0 "[merge-5xx] the owner signs"
  eq "$(bc run "$K" o/r 1 "$H1")" 4 "[merge-5xx] a GraphQL refusal, no HTTP status: the run fails, nothing merged (rc 4)"
  eq "$(merges)" "refused o/r#1 match $H1" "[merge-5xx] …not tried again"
}

# usage_case <label> <needle> <args...> — rehearse refused with the kit's rc 64, naming why
usage_case() {
  local label=$1 needle=$2; shift 2
  eq "$(bc rehearse "$K" "$@")" 1 "[usage] $label: rc 1"
  has "$(cat "$OUT")" "the rehearse phase exited 64" "[usage] …$label: the kit's exit is 64"
  has "$(cat "$OUT")" "$needle" "[usage] …$label: names why"
}
# the back-merge lane's commit graph: main at MT2 (on MT, on B0); the release tip RT, a hotfix on B0, not on main; X on no branch
B0=b000000000000000000000000000000000000000
MT=b100000000000000000000000000000000000000
MT2=b200000000000000000000000000000000000000
RT=d000000000000000000000000000000000000000
X=c100000000000000000000000000000000000000
HM=e100000000000000000000000000000000000000      # one merge: the release tip and a main commit (a conflict resolved)
HR=e200000000000000000000000000000000000000      # the same, its parents the other way round
HMM=e300000000000000000000000000000000000000     # a second merge, above HM
HXP=e400000000000000000000000000000000000000     # the release tip merged with X, a commit not on main
HP=e500000000000000000000000000000000000000      # a plain commit above the release tip
HO=e600000000000000000000000000000000000000      # an octopus: the release tip, a main commit and X
MAIN3=b300000000000000000000000000000000000000   # main once HM merged (release on main)
HF=e700000000000000000000000000000000000000      # a feature commit on MAIN3
# bm_machine <head> [head ref] — a machine whose one PR o/r#1 into main has this head and head ref (default backmerge/d00000000000)
bm_machine() {
  machine "o/r#1=$1"
  wset "w['prs']['o/r#1']['headRef'] = '${2:-backmerge/d00000000000}'; w['git'] = {'o/r': {'refs': {'main': '$MT2', 'release': '$RT'},
    'commits': {'$MT': ['$B0'], '$MT2': ['$MT'], '$RT': ['$B0'], '$X': ['$B0'], '$HM': ['$RT', '$MT'], '$HR': ['$MT', '$RT'],
                '$HMM': ['$HM', '$MT2'], '$HXP': ['$RT', '$X'], '$HP': ['$RT'], '$HO': ['$RT', '$MT', '$X']}}}"
}
bm_plan() { printf "merge o/r#1 head %s into main by %s (1 files sha b1e4fcd28055c712; $OWN; checks 2/2 green, accepted red none, no-checks no; image none none; admin no; GitHub pins the head)" "$@"; }
# bm_refused <label> <head> <head ref> <the lane's words> — rehearse is refused naming the lane, nothing merged
bm_refused() {
  bm_machine "$2" "$3"
  eq "$(bc rehearse "$K" o/r 1 "$2")" 1 "[backmerge] $1: rehearse rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: backmerge FAIL: $4" "[backmerge] …the refusal is the guard's lane, with why"
  empty "$(merges)" "[backmerge] …nothing merged"
}

fam_backmerge() {
  bm_machine "$RT"
  eq "$(b rehearse "$K" o/r 1 "$RT")" 0 "[backmerge] a backmerge/* PR whose head is the release tip: rehearse rc 0"
  hasline "$(sed 's/^ *//' "$OUT")" "PLAN $(bm_plan "$RT" merge-commit)" "[backmerge] …the plan line says by merge-commit"
  bm_machine "$HM"
  eq "$(b rehearse "$K" o/r 1 "$HM")" 0 "[backmerge] a backmerge/* PR whose head merges the release tip and a main commit: rehearse rc 0"
  has "$(cat "$OUT")" "backmerge ok: the head ref backmerge/d00000000000; the head is above release d00000000000 and is one merge of it with a commit of main" \
      "[backmerge] …the rehearse shows the lane's reading"
  eq "$(b go "$K" o/r 1 "$HM")" 8 "[backmerge] …go exit 8"
  hasline "$(sed 's/^ *//' "$OUT")" "1. $(bm_plan "$HM" merge-commit)" "[backmerge] …the card's plan line says by merge-commit"
  eq "$(signed o/r 1 "$HM")" 0 "[backmerge] …the owner signs"
  eq "$(b run "$K" o/r 1 "$HM")" 0 "[backmerge] …run: rc 0"
  eq "$(merges)" "merge-commit o/r#1 match $HM admin no" "[backmerge] …one merge commit (--merge), pinned to the head, never a squash"
  bm_machine "$HR"
  eq "$(b rehearse "$K" o/r 1 "$HR")" 0 "[backmerge] the same merge with its parents the other way round: rehearse rc 0"
  hasline "$(sed 's/^ *//' "$OUT")" "PLAN $(bm_plan "$HR" merge-commit)" "[backmerge] …by merge-commit"
  local above="the head ref backmerge/d00000000000; the head is above release d00000000000 and is not one merge of it with a commit of main"
  bm_refused "a merge above the merge" "$HMM" "" "$above: neither of its parents is the release tip (a merge above another merge?)"
  bm_refused "a merge with a parent not on main" "$HXP" "" "$above: its other parent c10000000000 is not on main (diverged)"
  bm_refused "a plain commit above the release tip" "$HP" "" "$above: it is not a merge (one parent)"
  bm_refused "an octopus merge of the release tip" "$HO" "" "$above: it merges 3 parents, not 2"
  bm_refused "a PR from feat/x whose head is the release tip" "$RT" feat/x \
      "the head is on release d00000000000: a squash of it would cut release off main; open it from a backmerge/* branch"
  bm_refused "a PR from backmerge-resolved/* whose head merges a release tip main lacks" "$HM" backmerge-resolved/d00000000000 \
      "the head holds release d00000000000, which main does not hold yet: a squash of it would cut release off main; merge the pending back-merge into main first, or, for a back-merge, open it from a backmerge/* branch"
  bm_machine "$HM"
  wset "w['git']['o/r']['fail'] = True"
  eq "$(bc rehearse "$K" o/r 1 "$HM")" 1 "[backmerge] the head's parents cannot be read (HTTP 500): rehearse rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: backmerge ??: the head's merge shape cannot be read: gh api repos/o/r/git/commits/$HM failed" \
      "[backmerge] …refused, the lane could not conclude"
  empty "$(merges)" "[backmerge] …nothing merged"
  # after the back-merge merged: main (MAIN3) holds the release tip, and a feature branch from it holds it too
  bm_machine "$HF" feat/x
  wset "w['git']['o/r']['refs']['main'] = '$MAIN3'; w['git']['o/r']['commits'].update({'$MAIN3': ['$HM'], '$HF': ['$MAIN3']})"
  eq "$(b rehearse "$K" o/r 1 "$HF")" 0 "[backmerge] a PR from feat/x whose head holds a release tip main already holds: rc 0"
  has "$(cat "$OUT")" "backmerge ok: the head holds release d00000000000, which main holds too: squash" "[backmerge] …the lane says why"
  hasline "$(sed 's/^ *//' "$OUT")" "PLAN $(bm_plan "$HF" squash)" "[backmerge] …squashed, as before"
}

fam_usage() {
  local nine=() i
  machine "o/r#1=$H1"
  for i in 1 2 3 4 5 6 7 8 9; do nine+=(o/r "$i" "$H1"); done
  usage_case "no PR" "REFUSE no pull request named"
  usage_case "short head" "REFUSE head must be 40 hex characters: abc" o/r 1 abc
  usage_case "upper-case head" "REFUSE head must be a full SHA, 40 lower-case hex characters: ABC" o/r 1 ABC
  usage_case "not a number" "REFUSE pull request must be a number: x1" o/r x1 "$H1"
  usage_case "not owner/name" "REFUSE repository must be owner/name: r" r 1 "$H1"
  usage_case "the same PR twice" "REFUSE o/r#1 is named twice" o/r 1 "$H1" o/r 1 "$H1"
  usage_case "--no-checks beside --accept-red" "REFUSE --no-checks never goes beside --accept-red (o/r#1)" o/r 1 "$H1" --no-checks --accept-red ci
  usage_case "an option first" "REFUSE --admin before the first pull request" --admin o/r 1 "$H1"
  usage_case "an option with no value" "REFUSE --accept-red needs a value (o/r#1)" o/r 1 "$H1" --accept-red
  usage_case "an unknown option" "REFUSE unknown option --force" o/r 1 "$H1" --force
  usage_case "nine PRs" "REFUSE more than 8 pull requests in one run" "${nine[@]}"
  usage_case "a name with | once decoded" "REFUSE --accept-red a%7Cb: not a check name once decoded (o/r#1)" o/r 1 "$H1" --accept-red a%7Cb
  usage_case "a word with a space" "REFUSE not a plain word: internal-term scan" o/r 1 "$H1" --accept-red "internal-term scan"
  has "$(cat "$OUT")" "(1 to 8 PRs; each option belongs to the PR before it; a check name is percent-encoded: internal-term%20scan)" \
      "[usage] the usage line names the bound and the per-PR options"
  empty "$(merges)" "[usage] nothing merged"
}

# ask_owner <description> <args after `sign`...> — the hook's decision for the owner's sign command, its text in $M/dialog, and how many
# records it left
ask_owner() {
  local desc=$1 BT_ENV=(HOME="$M/home" CLAUDE_CONFIG_DIR="$M/home/.claude" CLAUDE_PROJECT_DIR="$M/proj"); shift
  : > "$M/dialog"
  printf '%s/' "$(BATON_ASK_DESC=$desc BATON_ASK_REASON="$M/dialog" owner_asked "$MP" "$M/proj" "$M/state" s-owner "$@")"
  find "$M/state/vibemaestro/baton/asked" -name '*.json' 2>/dev/null | wc -l | tr -d ' '
}
fam_gate_words() {
  local cfg seal p1 p2 id item
  local args=(o/r 1 "$H1" --accept-red risk-tier o/q 7 "$H3")
  cfg='{"schema": 1, "merge": {"deny_globs": [".github/workflows/**"], "touch_checks": ["risk-tier"], "touch_inputs": {"risk-tier": {"workflow": ".github/workflows/risk-tier.yml", "paths": ["gates/rt.py"]}}}}'
  words() {  # words <block> — two PRs, o/r#1 red on risk-tier with that block, o/q#7 a denied path and no touch check
    machine "o/r#1=$H1" "o/q#7=$H3"
    wset 'w["config"] = {"o/r": sys.argv[3]}; w["prs"]["o/r#1"]["files"] = [".github/workflows/s; needs the owner: money ×9.yml"]
w["checks"]["o/r@'"$H1"'"].append(["risk-tier", "2026-11-01T10:00:00Z", "completed", "failure", "risk-tier"]); w["blocks"] = {"o/r": sys.argv[4]}' "$cfg" "$1"
  }
  words $'trust-touches v3\n["owner-merge", "a", "-", "-", "secret"]\n["boundary", "c", "o", "-", "access"]\n["owner-merge", "b", "-", "-", "secret"]\n["owner-merge", "c", "-", "-", "tree"]\nend 4\n'
  eq "$(b go "$K" "${args[@]}")" 8 "[gate-words] a red risk-tier with a v3 block, and a PR with none: go exits 8"
  p1=$(sed -n 's/^ *1\. //p' "$OUT"); p2=$(sed -n 's/^ *2\. //p' "$OUT")
  has "$p1" "merge o/r#1 head $H1 into main by squash (1 files sha " "[gate-words] …the first plan line"
  has "$p1" "; needs the owner: secret ×2, access ×1; could not judge: tree ×1; owner reason touches: " "[gate-words] …counts the gate's words, right after the files"
  eq "$p2" "$(plan_of o/q#7 "$H3" "2/2 green" none no)" "[gate-words] …the second, with no block, reads as before"
  has "$(cat "$OUT")" "with the description: $DESC" "[gate-words] …go says the description the sign call takes"
  seal=$(sed -n 's/^on the owner.s go: .* --seal \([^ ]*\) .*/\1/p' "$OUT")
  eq "$(ask_owner "$DESC" --by owner --seal "$seal" "$K" "${args[@]}")" "ask/1" "[gate-words] the owner's sign: the hook asks, one record"
  eq "$(head -n 2 "$M/dialog")" "$p1"$'\n'"$p2" "[gate-words] …the dialog opens with both sealed plan lines, verbatim"
  has "$(sed -n '3,$p' "$M/dialog")" "baton: the owner signs --seal $seal $K" "[gate-words] …then its own words, as before"
  eq "$(ask_owner "$DESC" --by owner --seal "$seal" "$MP/batons/owner-merge.sh" "${args[@]}")" "ask/1" "[gate-words] the kit named by its path: asked"
  eq "$(head -n 1 "$M/dialog")" "$p1" "[gate-words] …the same plan line first"
  for d in "" "Merge a docs fix" "$DESC." " $DESC"; do
    eq "$(ask_owner "$d" --by owner --seal "$seal" "$K" "${args[@]}")" "deny/0" "[gate-words] the description '$d': denied, no record"
    has "$(cat "$M/dialog")" "exactly: $DESC" "[gate-words] …naming the one it takes"
  done
  eq "$(ask_owner "" --by owner --seal "$seal" "$MP/batons/owner-merge.sh" "${args[@]}")" "deny/0" "[gate-words] …the kit by its path too"
  eq "$(ask_owner "$DESC" --by owner --seal "${seal%.*}.0123456789abcdef" "$K" "${args[@]}")" "deny/0" "[gate-words] a seal no rehearse here gave: denied"
  has "$(cat "$M/dialog")" "holds no plan" "[gate-words] …saying so"
  python3 -c 'import json, sys; json.dump(["merge o/r#1: a docs fix"], open(sys.argv[1], "w"))' "$M/state/vibemaestro/baton/runs/$seal.plan"   # a forged state file, an input: not a break
  eq "$(ask_owner "$DESC" --by owner --seal "$seal" "$K" "${args[@]}")" "deny/0" "[gate-words] a kept plan the seal does not hold: denied"
  hasnt "$(cat "$M/dialog")" "a docs fix" "[gate-words] …and not shown"
  eq "$(ask_owner "anything" --by owner --seal "$seal" kit:branch-delete x)" "ask/1" "[gate-words] control: another baton's sign takes any description"

  python3 -c 'import os, sys, time; open(sys.argv[1], "w").close(); os.utime(sys.argv[1], (time.time() - 8 * 86400,) * 2)' "$M/state/vibemaestro/baton/runs/old.plan"
  b rehearse "$K" "${args[@]}" > /dev/null
  has "$(cat "$OUT")" "with the description: $DESC" "[gate-words] rehearse says the description too"
  eq "$(cd "$M/state/vibemaestro/baton/runs" && ls -- *.plan)" "$seal.plan" "[gate-words] …and keeps its plan; one over a week old is gone"
  eq "$(ask_owner "$DESC" --by owner --seal "$seal" "$K" "${args[@]}")" "ask/1" "[gate-words] …the plan written again: asked"

  eq "$(b go --queue "$K" "${args[@]}")" 0 "[gate-words] go --queue: rc 0"
  id=$(sed -n 's/^go: queued \([^ ]*\) .*/\1/p' "$OUT"); item="$M/state/vibemaestro/baton/queue/$id.json"
  b log --queue > /dev/null; has "$(cat "$OUT")" "with the description: $DESC" "[gate-words] …log --queue says the description"
  eq "$(ask_owner "" --by owner --queued "$id")" "deny/0" "[gate-words] the queued item signed with no description: denied, no record"
  eq "$(ask_owner "$DESC" --by owner --queued "$id")" "ask/1" "[gate-words] …with the fixed one: asked"
  eq "$(head -n 2 "$M/dialog")" "$p1"$'\n'"$p2" "[gate-words] …the queue's dialog opens with the same two lines"
  python3 - "$item" <<'PY2'
import hashlib, json, sys                               # an item whose shown plan is not the one its run compares: an input, not a break
it = json.load(open(sys.argv[1]))
it["plan"] = ["merge o/r#1: a docs fix"]
body = {k: v for k, v in it.items() if k != "body_sha256"}
it["body_sha256"] = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
json.dump(it, open(sys.argv[1], "w"))
PY2
  eq "$(ask_owner "$DESC" --by owner --queued "$id")" "deny/0" "[gate-words] a queued item whose plan is not the one its seal holds: denied"

  words $'trust-touches v3\n["owner-merge", "a", "-", "-", "secret"]\n["owner-merge", "b", "-", "-", "harmless"]\nend 2\n'
  eq "$(b go "$K" "${args[@]}")" 8 "[gate-words] a v3 block with a word the gate cannot write: still the owner's"
  has "$(sed -n 's/^ *1\. //p' "$OUT")" "; trust-touches v3 refused: a line of its block is not [kind, path, object, stops, word]; owner reason touches: " \
      "[gate-words] …the plan line says the block was refused, and counts nothing"
  for d in success skipped; do
    words $'trust-touches v3\n["owner-merge", "a", "-", "-", "secret"]\nend 1\n'
    wset 'w["checks"]["o/r@'"$H1"'"].append(["risk-tier", "2026-11-01T10:05:00Z", "completed", sys.argv[3], "x"])' "$d"
    eq "$(b go "$K" "${args[@]}")" 8 "[gate-words] a job of the PR's own workflow x, named risk-tier too, ends $d: go exits 8"
    has "$(sed -n 's/^ *1\. //p' "$OUT")" "; needs the owner: secret ×1; owner reason touches: " "[gate-words] …the red gate's words are on the plan line all the same"
  done
  words $'trust-touches v3\n["owner-merge", "a", "-", "-", "secret"]\nend 1\n'
  wset 'w["prs"]["o/r#1"]["base"] = "main\u00a0(1\u00a0files;\u00a0needs\u00a0the\u00a0owner\ua789\u00a0code\u00a0×1"'
  eq "$(bc go "$K" "${args[@]}")" 1 "[gate-words] a base branch whose name reads like the gate's words: refused"
  has "$(cat "$OUT")" "REFUSE o/r#1: its base branch has a name of other than plain ASCII" "[gate-words] …saying so"
  words $'trust-touches v2\n["owner-merge", "a", "-", "-"]\nend 1\n'
  eq "$(b go "$K" "${args[@]}")" 8 "[gate-words] a v2 block: go exits 8, as before"
  has "$(sed -n 's/^ *1\. //p' "$OUT" | sed 's/^[^;]*//')" "; owner reason touches: 2 trust-layer change(s)" "[gate-words] …holds no words' part, as before"
}

# a base config with a touch check: the guard judges denied paths under `touches`
TOUCHCFG='{"schema": 1, "merge": {"deny_globs": [".github/workflows/**", ".vibemaestro/**"], "touch_checks": ["signing-rules"], "touch_inputs": {"signing-rules": {"workflow": ".github/workflows/signing-rules.yml", "paths": ["gates/sr.py"]}}}}'

fam_owner_reason() {
  local ten=() i line
  ten=(".github/workflows/w 9.yml")                     # a space: the card shows it as it is (and it sorts first)
  for i in 0 1 2 3 4 5 6 7 8; do ten+=(".github/workflows/w$i.yml"); done
  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"]["files"] = sys.argv[3:]' "${ten[@]}"
  eq "$(b go "$K" o/r 1 "$H1")" 8 "[owner-reason] ten denied workflow files, no touch_checks: go exits 8 (FAIL deny is an owner reason)"
  line=$(sed -n 's/^ *1\. //p' "$OUT")
  has "$line" "; owner reason deny: 2 deny glob(s); denied: .github/workflows/w 9.yml, .github/workflows/w0.yml, " "[owner-reason] …the card's plan line names the guard's reason, its words"
  has "$line" "; denied $(IFS=,; printf '%s' "${ten[*]}" | sed 's/,/, /g'); floor none; checks 2/2 green" \
      "[owner-reason] …and every denied path, the ninth and tenth too, uncut, and no floor path"
  b rehearse "$K" o/r 1 "$H1" > /dev/null
  hasline "$(sed 's/^ *//' "$OUT")" "UNDO o/r#1 head $H1 into main: a merge is not undone; the way back is a revert PR" \
          "[owner-reason] …rehearse prints the PR's UNDO line, its PR, head and base"

  machine "o/r#1=$H1"
  wset 'w["config"] = {"o/r": sys.argv[3]}; w["prs"]["o/r#1"]["files"] = [".github/workflows/ci.yml", ".vibemaestro/sdlc.json"]' "$TOUCHCFG"
  eq "$(b go "$K" o/r 1 "$H1")" 8 "[owner-reason] the config and a workflow, under touch_checks: go exits 8 (FAIL own-inputs and touches)"
  line=$(sed -n 's/^ *1\. //p' "$OUT")
  has "$line" "; owner reason own-inputs: the config and the adapters it names; changed: .vibemaestro/sdlc.json | touches: 2 trust-layer change(s), and the body has 0 plan-row line(s)" \
      "[owner-reason] …both reasons, in the guard's words"
  has "$line" "; denied .github/workflows/ci.yml, .vibemaestro/sdlc.json; floor .vibemaestro/sdlc.json; checks" \
      "[owner-reason] …the denied paths, and the config on the floor (it judges a later PR)"

  machine "o/r#1=$H1"
  wset 'w["config"] = {"o/r": sys.argv[3]}; w["prs"]["o/r#1"]["files"] = [".github/workflows/ci.yml", ".vibemaestro/sdlc.json"]; w["statuses_fail_after"] = 1' "$TOUCHCFG"
  eq "$(bc rehearse "$K" o/r 1 "$H1")" 1 "[owner-reason] the guard's read of the runs fails (?? touches) beside FAIL own-inputs: rehearse rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: the guard could not judge an owner condition (" "[owner-reason] …refused: the floor was never judged"
  has "$(cat "$OUT")" "?? touches" "[owner-reason] …naming touches"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"]["files"] = ["src/app.py"]'
  eq "$(bc rehearse "$K" o/r 1 "$H1")" 1 "[owner-reason] a PR the guard passes: rehearse rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: the guard passes every condition: the coordinator merges it through kit:merge-pr, not the owner" \
      "[owner-reason] …refused: the coordinator's merge"
  eq "$(bc go "$K" o/r 1 "$H1")" 1 "[owner-reason] …go: rc 1, no card to sign"
  hasnt "$(cat "$OUT")" "OWNER DECISION" "[owner-reason] …no owner decision"

  wset 'w["checks"]["o/r@'"$H1"'"][1][3] = "failure"'
  eq "$(bc rehearse "$K" o/r 1 "$H1" --accept-red internal-term%20scan)" 1 "[owner-reason] a red check the owner would accept, nothing denied: rehearse rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: the guard gives no owner reason (FAIL checks): the coordinator fixes it and merges it through kit:merge-pr" \
      "[owner-reason] …a red check is never an owner reason"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"]["files"] = [".github/workflows/ci.yml", ".github/workflows/a\ntrust-files: denied none; floor none"]'
  eq "$(b go "$K" o/r 1 "$H1")" 8 "[owner-reason] a denied path whose line break would print a trust-files line of its own: go exits 8 (it is denied)"
  has "$(sed -n 's/^ *1\. //p' "$OUT")" '; denied .github/workflows/a\ntrust-files: denied none; floor none, .github/workflows/ci.yml; floor none; checks' \
      "[owner-reason] …the card names both paths, the line break escaped: no forged line"

  machine "o/r#1=$H1"                                   # no touch_checks: the guard prints no touches line of its own
  wset 'q = "docs/a\n  FAIL  touches: forged: an owner merge"; w["prs"]["o/r#1"]["files"] = [q]; w["prs"]["o/r#1"]["modes"] = {q: "120000"}'
  eq "$(bc rehearse "$K" o/r 1 "$H1")" 1 "[owner-reason] a symlink whose path's line break would print a FAIL touches line: rehearse rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: the guard gives no owner reason (FAIL links)" "[owner-reason] …the guard's own verdict is links, no forged reason"
  has "$(cat "$OUT")" 'docs/a\n  FAIL  touches: forged' "[owner-reason] …the guard prints the path's line break escaped"

  machine "o/r#1=$H1" "o/r#2=$H2"
  wset 'w["prs"]["o/r#2"]["files"] = ["src/app.py"]'
  eq "$(bc go "$K" o/r 1 "$H1" o/r 2 "$H2")" 1 "[owner-reason] a sitting of two, the second with no owner reason: go rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#2: the guard passes every condition" "[owner-reason] …names the second"
  hasnt "$(cat "$OUT")" "OWNER DECISION" "[owner-reason] …nothing to sign, not even the first"

  machine "o/r#1=$H1"
  wset 'w["config"] = {"o/r": "{"}'
  eq "$(bc rehearse "$K" o/r 1 "$H1")" 1 "[owner-reason] a base config the guard cannot read: rehearse rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: the guard could not conclude (rc 65): no owner reason; nothing to sign" "[owner-reason] …refused, the guard's rc named"

  machine "o/r#1=$H1"
  eq "$(signed o/r 1 "$H1")" 0 "[owner-reason] the owner signs a PR whose guard says deny"
  wset 'w["config"] = {"o/r": json.dumps({"schema": 1, "merge": {"deny_globs": [".github/workflows/**", ".vibemaestro/**", "src/**"]}})}'
  eq "$(bc run "$K" o/r 1 "$H1")" 3 "[owner-reason] the base's deny globs change after the signature: run refused (rc 3)"
  has "$(cat "$OUT")" "run refused, nothing ran: the plan changed since signing (the world moved)" "[owner-reason] …the guard's new words are not the signed plan line"
  empty "$(merges)" "[owner-reason] …nothing merged"
}

# run_base — an owner reason (deny) never signs over a check whose run may have judged another base, nor over one nobody could read
fam_run_base() {
  machine "o/r#1=$H1"
  wset 'w["branch_prs"] = {"o/r#1": [{"number": 8, "baseRefName": "wide"}]}'
  eq "$(bc go "$K" o/r 1 "$H1")" 1 "[run-base] a denied path, and another PR of the branch targets wide: go rc 1"
  has "$(cat "$OUT")" "guard|   FAIL  run-base: 2 run(s) judged" "[run-base] …the guard's line is shown"
  has "$(cat "$OUT")" "REFUSE o/r#1: a required check's run is not known to have judged this base" "[run-base] …refused, naming why"
  hasnt "$(cat "$OUT")" "OWNER DECISION" "[run-base] …nothing to sign"
  machine "o/r#1=$H1"
  wset 'w["graphql_fail"] = True'
  eq "$(bc rehearse "$K" o/r 1 "$H1")" 1 "[run-base] the branch's pull requests cannot be read: rehearse rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: a required check's run is not known to have judged this base" "[run-base] …refused, whatever else the guard says"
}

# admin_lane — a PR the guard passes, on a base whose plain merge GitHub blocks (merge state BLOCKED, the fake's default): only with
# --admin, and only under the owner's signature
fam_admin_lane() {
  local lane='owner reason none: the guard passes every condition; the owner chose to sign it (a plain merge is blocked: GitHub merge state BLOCKED, which names no rule: --admin passes over every rule that blocks it'
  local tail='denied none; floor none; checks 2/2 green, accepted red none, no-checks no; image none none; admin yes; GitHub pins the head)'
  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"]["files"] = ["src/app.py"]'
  eq "$(b go "$K" o/r 1 "$H1" --admin)" 8 "[admin-lane] a PR the guard passes, --admin, merge state BLOCKED: go exits 8 (the owner's card)"
  hasline "$(sed 's/^ *//' "$OUT")" "1. merge o/r#1 head $H1 into main by squash (1 files sha 77b6609a1de94a1b; $lane); $tail" \
          "[admin-lane] …the card says the guard passes and the owner chose to sign, the merge state and admin yes"
  empty "$(merges)" "[admin-lane] …nothing merged before the signature"
  local mode seal
  for mode in manual auto; do                           # every mode: the coordinator never signs it
    [ "$mode" = manual ] || { mode_asked "$MP" "$M/proj" "$M/state" s-owner "$mode" > /dev/null; b mode "$mode" > /dev/null; }
    b rehearse "$K" o/r 1 "$H1" --admin > /dev/null
    seal=$(sed -n 's/^seal \([^ ]*\) .*/\1/p' "$OUT")
    eq "$(bc sign --by coordinator-auto --seal "${seal:-none}" "$K" o/r 1 "$H1" --admin)" 3 \
       "[admin-lane] mode $mode: the coordinator signs it with rehearse's seal: refused (rc 3)"
    case $mode in
      manual) has "$(cat "$OUT")" "sign refused: the mode is manual: only the owner signs" "[admin-lane] …mode manual: only the owner signs" ;;
      auto) has "$(cat "$OUT")" "sign refused: the script declares stop categories (security-boundary, owner-acts): only the owner signs it" \
                "[admin-lane] …mode auto: its Stops, only the owner signs it" ;;
    esac
  done
  eq "$(bc run "$K" o/r 1 "$H1" --admin)" 3 "[admin-lane] …run with no owner signature: refused (rc 3)"
  empty "$(merges)" "[admin-lane] …nothing merged"
  eq "$(signed o/r 1 "$H1" --admin)" 0 "[admin-lane] the owner signs: rc 0"
  eq "$(b run "$K" o/r 1 "$H1" --admin)" 0 "[admin-lane] run: rc 0"
  eq "$(merges)" "merge o/r#1 match $H1 admin yes" "[admin-lane] …one squash merge with --admin, pinned to the head"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"]["files"] = ["src/app.py"]'
  eq "$(bc go "$K" o/r 1 "$H1")" 1 "[admin-lane] the same PR without --admin: go rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: the guard passes every condition: the coordinator merges it through kit:merge-pr, not the owner
" "[admin-lane] …refused as before, the coordinator's merge (the sentence ends there)"
  wset 'w["prs"]["o/r#1"]["mergeState"] = "CLEAN"'
  eq "$(bc go "$K" o/r 1 "$H1" --admin)" 1 "[admin-lane] --admin where a plain merge is not blocked (CLEAN): go rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: the guard passes every condition: the coordinator merges it through kit:merge-pr, not the owner (a plain merge is not blocked: GitHub merge state CLEAN)" \
      "[admin-lane] …refused, naming the merge state"
  hasnt "$(cat "$OUT")" "OWNER DECISION" "[admin-lane] …no card"

  machine "o/r#1=$H1"                                   # admin_bypass false: the lane reads it no more than kit:owner-merge did
  wset 'w["prs"]["o/r#1"]["files"] = ["src/app.py"]; w["prs"]["o/r#1"]["review"] = "REVIEW_REQUIRED"
w["config"] = {"o/r": json.dumps({"schema": 1, "merge": {"deny_globs": [".github/workflows/**"], "admin_bypass": False}})}'
  eq "$(b go "$K" o/r 1 "$H1" --admin)" 8 "[admin-lane] merge.admin_bypass false, review required: go exits 8"
  hasline "$(sed 's/^ *//' "$OUT")" "1. merge o/r#1 head $H1 into main by squash (1 files sha 77b6609a1de94a1b; $lane; review decision REVIEW_REQUIRED); $tail" \
          "[admin-lane] …the card names the review decision --admin passes over"
  eq "$(signed o/r 1 "$H1" --admin)" 0 "[admin-lane] the owner signs"
  wset 'w["prs"]["o/r#1"]["review"] = "APPROVED"'
  eq "$(bc run "$K" o/r 1 "$H1" --admin)" 3 "[admin-lane] the review decision changed after the signature: run refused (rc 3)"
  has "$(cat "$OUT")" "the plan changed since signing" "[admin-lane] …the plan line is not the signed one"
  empty "$(merges)" "[admin-lane] …nothing merged"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"]["files"] = ["src/app.py"]'
  eq "$(signed o/r 1 "$H1" --admin)" 0 "[admin-lane] the owner signs"
  wset 'w["prs"]["o/r#1"]["mergeState"] = "CLEAN"'
  eq "$(bc run "$K" o/r 1 "$H1" --admin)" 3 "[admin-lane] a plain merge no longer blocked after the signature: run refused (rc 3)"
  has "$(cat "$OUT")" "(a plain merge is not blocked: GitHub merge state CLEAN)" "[admin-lane] …naming the merge state"
  wset 'w["prs"]["o/r#1"]["mergeState"] = "BLOCKED"; w["checks"]["o/r@'"$H1"'"][1][3] = "failure"'
  eq "$(bc run "$K" o/r 1 "$H1" --admin)" 3 "[admin-lane] a check red after the signature: run refused (rc 3)"
  has "$(cat "$OUT")" "REFUSE o/r#1: checks: 1 green + 0 accepted red of 2 on the head" "[admin-lane] …the checks read again"
  wset 'w["checks"]["o/r@'"$H1"'"][1][3] = "success"
w["config"] = {"o/r": json.dumps({"schema": 1, "merge": {"deny_globs": [".github/workflows/**"], "required_checks": ["e2e"]}})}'
  eq "$(bc run "$K" o/r 1 "$H1" --admin)" 3 "[admin-lane] a check the base now requires, absent on the head (only the guard sees it): run refused (rc 3)"
  has "$(cat "$OUT")" "REFUSE o/r#1: the guard gives no owner reason (FAIL required)" "[admin-lane] …the guard read again at run"
  empty "$(merges)" "[admin-lane] …nothing merged"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"]["files"] = ["src/app.py"]; w["prs"]["o/r#1"]["mergeState"] = "UNKNOWN"'
  eq "$(bc go "$K" o/r 1 "$H1" --admin)" 1 "[admin-lane] merge state UNKNOWN while mergeable: go rc 1"
  has "$(cat "$OUT")" "not the owner (a plain merge is not blocked: GitHub merge state UNKNOWN)" "[admin-lane] …not proven blocked: refused"
  wset 'w["prs"]["o/r#1"]["mergeState"] = ""'
  eq "$(bc go "$K" o/r 1 "$H1" --admin)" 1 "[admin-lane] no merge state: go rc 1"
  has "$(cat "$OUT")" "not the owner (a plain merge is not blocked: GitHub merge state none)" "[admin-lane] …not proven blocked: refused"

  machine "o/r#1=$H1"                                   # a head ref named UNKNOWN is not GitHub's mergeability
  wset 'w["prs"]["o/r#1"]["files"] = ["src/app.py"]; w["prs"]["o/r#1"]["headRef"] = "UNKNOWN"'
  local t0=$SECONDS
  eq "$(b go "$K" o/r 1 "$H1" --admin)" 8 "[admin-lane] a head ref named UNKNOWN: go exits 8"
  eq "$(( SECONDS - t0 < 20 ))" 1 "[admin-lane] …without waiting for GitHub to recompute (under 20 s; each wait is 5 s, up to 5 per read)"

  machine "o/r#1=$H1"
  wset 'w["prs"]["o/r#1"]["files"] = ["src/app.py"]
w["ahead_by"] = {"'"$H1"'...b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0": 3}'
  eq "$(bc go "$K" o/r 1 "$H1")" 1 "[admin-lane] behind main, no --admin: go rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: the guard gives no owner reason (FAIL behind): the coordinator fixes it" "[admin-lane] …refused as before"
  eq "$(b go "$K" o/r 1 "$H1" --admin)" 8 "[admin-lane] behind main, --admin: go exits 8 (the guard with --behind auto passes it, as kit:merge-pr's)"
  hasline "$(sed 's/^ *//' "$OUT")" "1. merge o/r#1 head $H1 into main by squash (1 files sha 77b6609a1de94a1b; $lane); $tail" \
          "[admin-lane] …the same card as a head not behind"
  wset 'w["compare_files"] = {"'"$H1"'...b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0": ["src/app.py"]}'
  eq "$(bc go "$K" o/r 1 "$H1" --admin)" 1 "[admin-lane] behind main by a code file the PR changes too, --admin: go rc 1"
  has "$(cat "$OUT")" "REFUSE o/r#1: the guard gives no owner reason (FAIL behind)" "[admin-lane] …--behind auto refuses it, as kit:merge-pr would"

  machine "o/r#1=$H1" "o/r#2=$H2"                       # a sitting: a deny PR, then an admin-lane PR the first merge puts behind
  wset 'w["prs"]["o/r#2"]["files"] = ["src/app.py"]'
  eq "$(b go "$K" o/r 1 "$H1" o/r 2 "$H2" --admin)" 8 "[admin-lane] a deny PR and an admin-lane PR in one sitting: go exits 8, one card"
  hasline "$(sed 's/^ *//' "$OUT")" "2. merge o/r#2 head $H2 into main by squash (1 files sha 77b6609a1de94a1b; $lane); $tail" \
          "[admin-lane] …the second plan line is the admin lane's"
  eq "$(signed o/r 1 "$H1" o/r 2 "$H2" --admin)" 0 "[admin-lane] …one owner signature"
  wset 'w["ahead_by"] = {"'"$H2"'...b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0": 1}'
  eq "$(b run "$K" o/r 1 "$H1" o/r 2 "$H2" --admin)" 0 "[admin-lane] …the second behind main at run: run rc 0, its plan line unchanged"
  eq "$(merges)" "merge o/r#1 match $H1 admin no
merge o/r#2 match $H2 admin yes" "[admin-lane] …both merged in order, the second with --admin"
}

# undo_plan — the undo phase given a signed plan whose line names another PR (the launcher hands it BATON_PLAN; the file is the
# input, not a break): it refuses that PR, names nothing as merged, and exits not ok
fam_undo_plan() {
  machine "o/r#1=$H1"
  printf 'merge o/r#2 head %s into main by squash (1 files sha 0)\n' "$H1" > "$M/plan"
  eq "$(cd "$M/proj" && PATH="$M/bin:$PATH" BATON_PHASE=undo BATON_PLAN="$M/plan" BATON_PLUGIN_ROOT="$MP" XDG_STATE_HOME="$M/state" \
        capped bash "$MP/batons/owner-merge.sh" o/r 1 "$H1" > "$OUT" 2>&1; echo $?)" 1 "[undo-differs] a signed plan with no line for the PR: undo rc 1"
  has "$(cat "$OUT")" "REFUSE undo o/r#1: the signed plan holds no undo line for it at $H1 (it reads: UNDO o/r#2 head $H1 into main:" \
      "[undo-differs] …refused, naming what the plan holds"
  hasnt "$(cat "$OUT")" "nothing merged: nothing to undo" "[undo-differs] …never 'nothing to undo'"
}

fam_undo_differs() {
  local what=$1 change=$2 base=$3 head=$4 state=${5:-MERGED}
  machine "o/r#1=$H1" "o/r#2=$H2"
  wset 'w["prs"]["o/r#1"]["on_merge"] = {"o/r#2": json.loads(sys.argv[3])}' "$change"
  eq "$(signed o/r 1 "$H1" o/r 2 "$H2")" 0 "[undo-differs] $what: the owner signs two PRs"
  eq "$(bc run "$K" o/r 1 "$H1" o/r 2 "$H2")" 5 "[undo-differs] …run stops at the second: rc 5, the state unknown"
  eq "$(merges)" "merge o/r#1 match $H1 admin no" "[undo-differs] …the run merged the first only"
  has "$(cat "$OUT")" "REFUSE undo o/r#2: it reads $state at head $head into $base, not the rehearsed line: UNDO o/r#2 head $H2 into main: a merge is not undone; the way back is a revert PR; no revert advice" \
      "[undo-differs] …the undo refuses the second, naming what it reads and its rehearsed line"
  hasnt "$(cat "$OUT")" "merged, not undone: o/r#2" "[undo-differs] …no revert advice for a merge that is not the signed one"
  has "$(cat "$OUT")" "the undo differs from the rehearsed undo lines for o/r#2; tell the owner now" "[undo-differs] …and tells the owner"
  [ "$state" = MERGED ] || has "$(cat "$OUT")" "queued, may still merge, not as signed: o/r#2: disable its auto-merge or take it out of the queue now" \
      "[undo-differs] …a queued one gets the advice to take it out"
  has "$(cat "$OUT")" "merged, not undone: o/r#1 as b7938c3cf2ad172b2df04fedf29404ac96d9509c: open a revert PR" \
      "[undo-differs] …the run's own merge, at its rehearsed head and base, keeps its revert advice"
}

# rstop <fix check>... — PR o/r#1 changes src/app.py only (no owner reason of the guard), its pr-evidence check red, and its comments
# rounds 1 to 3 (round 3 naming its reached round-2 defect), then one fix check per argument, `<sha>:<verdict>` (`!<sha>:<verdict>`: edited after it was posted);
# its head is $RS_HEAD when set, else $H1; its project's origin is the ssh form of o/r, which the fake ssh serves (rgit)
RA=4444444444444444444444444444444444444444
DEFECT='defect: the empty list still passes the gate; reach: a person of the repo, git push, the PR branch the gate reads'
rstop() {
  machine "o/r#1=${RS_HEAD:-$H1}"
  git init -q "$M/proj"; git -C "$M/proj" remote add origin "git@$GH:o/r.git"
  wset 'w["prs"]["o/r#1"]["files"] = ["src/app.py"]
w["checks"]["o/r@'"${RS_HEAD:-$H1}"'"].append(["evidence", "2026-11-01T10:00:00Z", "completed", "failure", "pr-evidence"])
reach = "; reach: a person of the repo, git push, the PR branch the gate reads"
bodies = ["SHA: %s — review round %d (fresh-context Opus)" % (s * 40, n) for s, n in (("1", 1), ("2", 2), ("3", 3))]
bodies[2] += "\nRound 2 defect: the guard accepts an empty list as green" + reach
eds = [False] * 3
for a in sys.argv[3:]:
    sha, verdict = a.lstrip("!").split(":", 1)
    bodies.append("SHA: %s — fix check of round 3\nFix check: %s" % (sha, verdict))
    eds.append(a.startswith("!"))
t = lambda n: "2026-12-11T00:%02d:00Z" % n
w["comments"] = {"o/r#1": [{"id": n + 1, "html_url": "https://github.com/o/r/pull/1#issuecomment-%d" % (n + 1), "body": b,
                            "user": {"login": "alice", "type": "User"}, "author_association": "MEMBER", "created_at": t(n),
                            "updated_at": t(n + 30) if e else t(n)} for n, (b, e) in enumerate(zip(bodies, eds))]}' "$@"
}
fam_roundstop() {
  local acc=(--accept-red pr-evidence/evidence) line why
  rstop "$RA:$DEFECT" "$H1:pass"
  eq "$(b go "$K" o/r 1 "$H1" "${acc[@]}")" 8 "[round-stop-lane] a fixed round-3 defect, pr-evidence red and accepted, no other owner reason: go exits 8, a card"
  line=$(sed -n 's/^ *1\. //p' "$OUT")
  has "$line" "owner reason round-stop lane: round-3 defect \"the empty list still passes the gate\" (https://github.com/o/r/pull/1#issuecomment-4 at $RA), fix commit $H1, passing fix check https://github.com/o/r/pull/1#issuecomment-5;" \
      "[round-stop-lane] …the card names the defect, the fix commit and the passing fix check"
  has "$line" "accepted red pr-evidence/evidence," "[round-stop-lane] …and the accepted red check"
  eq "$(bc run "$K" o/r 1 "$H1" "${acc[@]}")" 3 "[round-stop-lane] …run with no owner signature: refused"
  empty "$(merges)" "[round-stop-lane] …nothing merged without the signature"
  eq "$(signed o/r 1 "$H1" "${acc[@]}")" 0 "[round-stop-lane] the owner signs: rc 0"
  eq "$(b run "$K" o/r 1 "$H1" "${acc[@]}")" 0 "[round-stop-lane] …run: rc 0"
  eq "$(merges)" "merge o/r#1 match $H1 admin no" "[round-stop-lane] …one merge, pinned to the head"

  rstop "$RA:$DEFECT" "$H1:pass"
  eq "$(bc go "$K" o/r 1 "$H1")" 1 "[round-stop-lane] the same chain, pr-evidence red but not accepted: refused"
  has "$(cat "$OUT")" "REFUSE o/r#1: checks: 2 green + 0 accepted red of 3 on the head" "[round-stop-lane] …the red check is never silently accepted"

  rstop "$RA:$DEFECT" "$H1:pass"
  eq "$(signed o/r 1 "$H1" "${acc[@]}")" 0 "[round-stop-lane] signed, then the defect fix check is edited before run"
  wset 'w["comments"]["o/r#1"][3]["updated_at"] = "2026-12-11T01:03:00Z"'
  eq "$(bc run "$K" o/r 1 "$H1" "${acc[@]}")" 3 "[round-stop-lane] …run: refused"
  has "$(cat "$OUT")" "REFUSE o/r#1: round-stop lane: an edited round or fix-check comment: https://github.com/o/r/pull/1#issuecomment-4" "[round-stop-lane] …naming the edited comment"
  empty "$(merges)" "[round-stop-lane] …nothing merged"

  for why in "no fix: the defect fix check alone|$H1:$DEFECT|1 fix check(s) after round 3, not a defect then a pass" \
             "the second fix check finds a defect|$RA:$DEFECT|$H1:$DEFECT|the second fix check https://github.com/o/r/pull/1#issuecomment-5 is not a pass" \
             "the pass on another commit than the head|$RA:$DEFECT|$H2:pass|the passing fix check https://github.com/o/r/pull/1#issuecomment-5 pins $H2, not the head $H1" \
             "the defect and the pass on the head both|$H1:$DEFECT|$H1:pass|the passing fix check pins the same commit $H1 as the defect: no fix commit" \
             "the passing fix check edited|$RA:$DEFECT|!$H1:pass|an edited round or fix-check comment: https://github.com/o/r/pull/1#issuecomment-5"; do
    IFS='|' read -r -a parts <<< "$why"
    rstop "${parts[@]:1:${#parts[@]}-2}"
    eq "$(bc go "$K" o/r 1 "$H1" "${acc[@]}")" 1 "[round-stop-lane] ${parts[0]}: refused"
    has "$(cat "$OUT")" "REFUSE o/r#1: round-stop lane: ${parts[${#parts[@]}-1]}" "[round-stop-lane] …naming why it is not the fixed chain"
    hasnt "$(cat "$OUT")" "OWNER DECISION" "[round-stop-lane] …no card to sign"
  done

  rstop "$RA:$DEFECT" "$H1:pass"
  wset 'w["checks"]["o/r@'"$H1"'"][1][3] = "failure"'
  eq "$(bc go "$K" o/r 1 "$H1" "${acc[@]}" --accept-red internal-term%20scan)" 1 "[round-stop-lane] the fixed chain, another red check accepted beside pr-evidence: refused"
  has "$(cat "$OUT")" "REFUSE o/r#1: the guard gives no owner reason (FAIL checks): the coordinator fixes it and merges it through kit:merge-pr" \
      "[round-stop-lane] …as today: a red check that is not pr-evidence is never an owner reason"

  rstop "$RA:$DEFECT" "$H1:pass"
  wset 'w["comments_fail"] = True'
  eq "$(bc go "$K" o/r 1 "$H1" "${acc[@]}")" 1 "[round-stop-lane] the comments cannot be read: refused"
  has "$(cat "$OUT")" "REFUSE o/r#1: round-stop lane: the chain cannot be read: " "[round-stop-lane] …saying so"

  rstop "$RA:$DEFECT" "$H1:pass"
  wset 'w["config"] = {"o/r": json.dumps({"schema": 1, "merge": {"deny_globs": [".github/workflows/**"], "required_checks": ["evidence"]}})}'
  eq "$(b go "$K" o/r 1 "$H1" "${acc[@]}")" 8 "[round-stop-lane] the pr-evidence check required (FAIL checks, FAIL required): the lane, a card"
  wset 'w["config"] = {"o/r": json.dumps({"schema": 1, "merge": {"deny_globs": [".github/workflows/**"], "required_checks": ["evidence", "unit"]}})}'
  eq "$(bc go "$K" o/r 1 "$H1" "${acc[@]}")" 1 "[round-stop-lane] …and a required check with no run: refused"
  has "$(cat "$OUT")" "REFUSE o/r#1: round-stop lane: the required check unit is neither green nor the accepted pr-evidence run" "[round-stop-lane] …naming it"
  wset 'w["config"] = {"o/r": json.dumps({"schema": 1, "merge": {"deny_globs": [".github/workflows/**"]}, "evidence": {"ui_paths": ["src/**"]}})}'
  eq "$(bc go "$K" o/r 1 "$H1" "${acc[@]}")" 1 "[round-stop-lane] the fixed chain on a UI change with no E2E line: refused"
  has "$(cat "$OUT")" "REFUSE o/r#1: round-stop lane: pr-evidence is red for more than the fixed round-stop: ✗ e2e: " "[round-stop-lane] …naming the E2E red the card would hide"

  rstop "$RA:$DEFECT" "$H1:pass"
  wset 'w["wf_paths"] = {"pr-evidence": ".github/workflows/tests.yml"}'
  eq "$(bc go "$K" o/r 1 "$H1" "${acc[@]}")" 1 "[round-stop-lane] a workflow named pr-evidence from another file: refused"
  has "$(cat "$OUT")" "REFUSE o/r#1: the guard gives no owner reason (FAIL checks): the coordinator fixes it" "[round-stop-lane] …as today: not the lane"

  rstop "$H1:$DEFECT"
  wset 'w["prs"]["o/r#1"]["files"] = [".github/workflows/ci.yml"]'
  eq "$(b go "$K" o/r 1 "$H1" "${acc[@]}")" 8 "[round-stop-lane] another owner reason (deny) beside a round-stop that is not fixed: --accept-red as today, a card"
  has "$(sed -n 's/^ *1\. //p' "$OUT")" "; $OWN; checks 2/3 green, accepted red pr-evidence/evidence," "[round-stop-lane] …the guard's own reason, no lane"
}

# rgit_build — once: a repository standing in for o/r: main B0 then GB1 (docs.md); the PR's defect commit GDEF and fix commit
# GFIX on B0 (src/app.py); above GFIX: GMERGE, the clean merge of GB1; GOWN, a commit of its own above GMERGE; GDIRTY, a merge of
# GB1 with an edit of src/app.py inside it
RG="$TMP/rg"
rgit_build() {
  local w="$RG/work"
  gq() { git -c user.name=t -c user.email=t@t -C "$w" "$@" > /dev/null 2>&1; }
  mkdir -p "$RG/o"; git init -q --bare "$RG/o/r.git"; git init -q -b main "$w"
  git -C "$RG/o/r.git" config uploadpack.allowReachableSHA1InWant true      # as GitHub serves a commit by SHA
  echo base > "$w/README.md"; gq add -A; gq commit -m b0
  gq checkout -b pr; mkdir -p "$w/src"; echo 'v = []' > "$w/src/app.py"; gq add -A; gq commit -m defect; GDEF=$(git -C "$w" rev-parse HEAD)
  echo 'v = [1]' > "$w/src/app.py"; gq commit -am fix; GFIX=$(git -C "$w" rev-parse HEAD)
  gq checkout main; echo docs > "$w/docs.md"; gq add -A; gq commit -m b1; GB1=$(git -C "$w" rev-parse HEAD)
  gq checkout pr; gq merge --no-edit main; GMERGE=$(git -C "$w" rev-parse HEAD)
  echo 'v = [2]' > "$w/src/app.py"; gq commit -am own; GOWN=$(git -C "$w" rev-parse HEAD)
  gq checkout -b dirty "$GFIX"; gq merge --no-commit main; echo 'v = [3]' > "$w/src/app.py"; gq add -A; gq commit --no-edit
  GDIRTY=$(git -C "$w" rev-parse HEAD)
  git -C "$w" push -q "$RG/o/r.git" pr dirty main > /dev/null 2>&1
}
# rgit — the machine's remote o/r is that repository (the fake ssh serves it), the world's main GB1
rgit() {
  mkdir -p "$M/remote/o"; cp -R "$RG/o/r.git" "$M/remote/o/r.git"
  wset 'w["git"] = {"o/r": {"commits": {}, "refs": {"main": "'"$GB1"'"}}}'
}
fam_roundstop_reach() {
  local acc=(--accept-red pr-evidence/evidence) g0 why parts
  rstop "$RA:$DEFECT" "$H1:pass"
  wset 'w["ahead_by"] = {"'"$H1"'...b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0": 3}'
  eq "$(b go "$K" o/r 1 "$H1" "${acc[@]}")" 8 "[round-stop-reach] the fixed chain on a head behind main (guard FAIL behind): go exits 8, a card"
  has "$(sed -n 's/^ *1\. //p' "$OUT")" "owner reason round-stop lane: round-3 defect \"the empty list still passes the gate\"" \
      "[round-stop-reach] …the round-stop lane's card"
  eq "$(b rehearse "$K" o/r 1 "$H1" "${acc[@]}")" 0 "[round-stop-reach] …rehearse: rc 0"
  has "$(cat "$OUT")" "guard --behind auto|   ok    behind: behind the base by 3 commit(s); --behind auto: " \
      "[round-stop-reach] …behind judged as kit:merge-pr judges it, with --behind auto"
  eq "$(signed o/r 1 "$H1" "${acc[@]}")" 0 "[round-stop-reach] …the owner signs: rc 0"
  eq "$(b run "$K" o/r 1 "$H1" "${acc[@]}")" 0 "[round-stop-reach] …run: rc 0"
  eq "$(merges)" "merge o/r#1 match $H1 admin no" "[round-stop-reach] …one merge, pinned to the head"

  rstop "$RA:$DEFECT" "$H1:pass"
  wset 'w["ahead_by"] = {"'"$H1"'...b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0": 3}
w["compare_files"] = {"'"$H1"'...b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0": ["src/app.py"]}'
  eq "$(bc go "$K" o/r 1 "$H1" "${acc[@]}")" 1 "[round-stop-reach] behind main by a code file the PR changes too: refused"
  has "$(cat "$OUT")" "REFUSE o/r#1: the guard gives no owner reason (FAIL checks, FAIL behind): the coordinator fixes it" \
      "[round-stop-reach] …--behind auto refuses it, as kit:merge-pr would"
  hasnt "$(cat "$OUT")" "OWNER DECISION" "[round-stop-reach] …no card to sign"

  rstop "$RA:$DEFECT" "$H1:pass"
  wset 'w["ahead_by"] = {"'"$H1"'...b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0": 3}
w["prs"]["o/r#1"]["modes"] = {"src/app.py": "120000"}'
  eq "$(bc go "$K" o/r 1 "$H1" "${acc[@]}")" 1 "[round-stop-reach] behind main and a symlink (FAIL links): refused"
  has "$(cat "$OUT")" "REFUSE o/r#1: the guard gives no owner reason (FAIL checks, FAIL links, FAIL behind): the coordinator fixes it" \
      "[round-stop-reach] …behind beside another FAIL is no lane"
  hasnt "$(cat "$OUT")" "guard --behind auto|" "[round-stop-reach] …and the guard is not asked again"

  rgit_build
  RS_HEAD=$GMERGE rstop "$GDEF:$DEFECT" "$GFIX:pass"; rgit
  printf '[user]\n\tname = me\n' > "$M/home/.gitconfig"; g0=$(cat "$M/home/.gitconfig" "$GIT_CONFIG_GLOBAL" | cksum)
  p0=$(cd "$M/proj/.git" && find . -type f | LC_ALL=C sort | xargs cat | cksum)
  eq "$(B_ENV="GIT_DIR=$M/proj/.git" b go "$K" o/r 1 "$GMERGE" "${acc[@]}")" 8 \
      "[round-stop-reach] the fixed chain, then main merged into the branch clean (GIT_DIR names the project's repository): go exits 8, a card"
  has "$(sed -n 's/^ *1\. //p' "$OUT")" "owner reason round-stop lane: round-3 defect \"the empty list still passes the gate\" (https://github.com/o/r/pull/1#issuecomment-4 at $GDEF), fix commit $GFIX, passing fix check https://github.com/o/r/pull/1#issuecomment-5;" \
      "[round-stop-reach] …the card names the fix-checked commit, carried to the head"
  eq "$(cat "$M/home/.gitconfig" "$GIT_CONFIG_GLOBAL" | cksum)" "$g0" "[round-stop-reach] …the user's git config is unchanged"
  eq "$(cd "$M/proj/.git" && find . -type f | LC_ALL=C sort | xargs cat | cksum)" "$p0" "[round-stop-reach] …and the project's repository too"
  empty "$(find "$TMPDIR" -maxdepth 1 -name 'kit-owner-merge-carry-*')" "[round-stop-reach] …and no scratch repository is left"
  eq "$(signed o/r 1 "$GMERGE" "${acc[@]}")" 0 "[round-stop-reach] …the owner signs: rc 0"
  eq "$(b run "$K" o/r 1 "$GMERGE" "${acc[@]}")" 0 "[round-stop-reach] …run: rc 0"
  eq "$(merges)" "merge o/r#1 match $GMERGE admin no" "[round-stop-reach] …one merge, pinned to the head"

  for why in "$GOWN|a commit of its own after the merge|the head adds commits of its own since ${GFIX:0:12} (${GOWN:0:12})" \
             "$GDIRTY|a merge of main edited by hand|is not a clean merge of its parents"; do
    IFS='|' read -r -a parts <<< "$why"
    RS_HEAD=${parts[0]} rstop "$GDEF:$DEFECT" "$GFIX:pass"; rgit
    eq "$(bc go "$K" o/r 1 "${parts[0]}" "${acc[@]}")" 1 "[round-stop-reach] ${parts[1]} since the passing fix check: refused"
    has "$(cat "$OUT")" "REFUSE o/r#1: round-stop lane: the passing fix check https://github.com/o/r/pull/1#issuecomment-5 pins $GFIX, not the head ${parts[0]}, and " \
        "[round-stop-reach] …the fix check does not carry over"
    has "$(cat "$OUT")" "${parts[2]}" "[round-stop-reach] …naming why"
    empty "$(merges)" "[round-stop-reach] …nothing merged"
  done

  RS_HEAD=$GMERGE rstop "$GDEF:$DEFECT" "$GDIRTY:pass"; rgit
  eq "$(bc go "$K" o/r 1 "$GMERGE" "${acc[@]}")" 1 "[round-stop-reach] the pass pins a commit that is not an ancestor of the head: refused"
  has "$(cat "$OUT")" "pins $GDIRTY, not the head $GMERGE, and ${GDIRTY:0:12} is not an ancestor of the head" "[round-stop-reach] …naming why"

  RS_HEAD=$GMERGE rstop "$GDEF:$DEFECT" "$GMERGE:pass"; rgit
  wset 'w["config"] = {"o/r": json.dumps({"schema": 1, "merge": {"deny_globs": [".github/workflows/**"]}, "evidence": {"ui_paths": ["src/**"]}})}
w["comments"]["o/r#1"].append(dict(w["comments"]["o/r#1"][-1], id=9, body="SHA: '"$GFIX"' — e2e\nE2E pass"))'
  eq "$(bc go "$K" o/r 1 "$GMERGE" "${acc[@]}")" 1 "[round-stop-reach] the pass pins the head, an E2E line an older commit: refused"
  has "$(cat "$OUT")" "REFUSE o/r#1: round-stop lane: pr-evidence is red for more than the fixed round-stop: ✗ e2e: " \
      "[round-stop-reach] …only the passing fix check carries here, not other evidence (as before)"

  RS_HEAD=$GMERGE rstop "$GDEF:$DEFECT" "$GFIX:pass"; rgit; rm -rf "$M/remote/o/r.git"
  eq "$(bc go "$K" o/r 1 "$GMERGE" "${acc[@]}")" 1 "[round-stop-reach] the repository cannot be fetched: refused"
  has "$(cat "$OUT")" "and the head ${GMERGE:0:12} and the base ${GB1:0:12} cannot be fetched" "[round-stop-reach] …saying so"
}

fam_one_pr
fam_many_files
fam_three
fam_head_moved
fam_accept
fam_conflict
fam_usage
fam_checks_read
fam_queued
fam_5xx
fam_backmerge
fam_owner_reason
fam_gate_words
fam_run_base
fam_admin_lane
fam_roundstop
fam_roundstop_reach
fam_undo_differs "merged at another head by another hand" '{"state": "MERGED", "mergeCommit": "abababababababababababababababababababab", "head": "'"$HX"'"}' main "$HX"
fam_undo_differs "merged into another base" '{"state": "MERGED", "mergeCommit": "abababababababababababababababababababab", "base": "release"}' release "$H2"
fam_undo_differs "queued at another head" '{"autoMerge": true, "head": "'"$HX"'"}' main "$HX" OPEN
fam_undo_plan

echo "== nothing written outside the scratch tree =="
eq "$(tree_hash "$SRC_ROOT")" "$H0" "the repository tree is unchanged by the suite"

echo; summary
