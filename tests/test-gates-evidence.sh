#!/bin/bash
# =============================================================================
# Gate pr-evidence (plugins/vibemaestro-sdlc/gates/pr_evidence.py and its workflow template gates/workflows/pr-evidence.yml)
# =============================================================================
# Run: bash tests/test-gates-evidence.sh
#
# An AI review pinned to the PR's current head, and E2E evidence when the PR changes `evidence.ui_paths`: what counts, what is stale,
# what carries over a pure merge of the base (patch-id, on real git), and the workflow's fences (the re-run job: the commenter's
# association, or the repo's own App, first; no checkout, actions: write on that job only). The cases are tests/fixtures/evidence_cases.py; each family
# runs on the real plugin. No network.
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

PLUGIN="$SRC_ROOT/plugins/vibemaestro-sdlc"
CASES="$HERE/fixtures/evidence_cases.py"
TMP=$(mktemp -d); TMP=$(cd "$TMP" && pwd -P)
trap 'rm -rf "$TMP"' EXIT
clean_env "$TMP"
python3 -c 'import yaml' 2>/dev/null || { bad "PyYAML is missing: the workflow cannot be read"; summary; exit 1; }

cases() {  # cases <family> <plugin dir> — the checker's lines as ok/bad
  local out line rc d; d=$(fresh)
  out=$(cenv python3 "$CASES" "$1" "$2" "$d" 2>&1); rc=$?
  [ "$rc" = 0 ] || bad "[$1] the cases exit $rc: ${out:0:300}"
  while IFS= read -r line; do
    case "$line" in
      ok$'\t'*) ok "${line#ok$'\t'}";;
      FAIL$'\t'*) bad "${line#FAIL$'\t'}";;
    esac
  done <<<"$out"
}
fam_decide()   { cases decide "$1"; }
fam_carry()    { cases carry "$1"; }
fam_workflow() { cases workflow "$1"; }
fam_exempt()   { cases exempt "$1"; }
fam_rounds()   { cases rounds "$1"; }

# evidence.exempt is read at the BASE: a PR that adds the key to its own config is not exempt
ev_base() { (cd "$1" && cenv python3 "$2/gates/pr_evidence.py" --facts "$1/../facts.json" --config-ref base 2>&1); }
fam_exempt_base() {
  local P=$1 d r out rc ex; d=$(fresh); r="$d/repo"; mkdir -p "$r/.vibemaestro"
  ex='{"evidence": {"exempt": {"app": "acme-gate", "paths": ["clusters/*/products/*/dev/kustomization.yaml"]}}}'
  python3 -I -B - "$d/facts.json" <<'PY'
import json, sys
old = "    digest: sha256:dca30c0eaf8f0ba4f76b5c5e67c5ce55274c9118e6a07cf72d65c4c1fdea671f"
new = "    digest: sha256:b37c8dd5fc3b4d5d53fd996448d618755e010abd8d49409cae8ce55b5334051c"
json.dump({"head": "a" * 40, "comments": [], "capped": False, "author": "acme-gate[bot]", "author_type": "Bot",
           "files": [{"filename": "clusters/x/products/p/dev/kustomization.yaml", "status": "modified",
                      "patch": "@@ -4,3 +4,3 @@\n   - name: ghcr.io/acme/p\n-%s\n+%s" % (old, new)}]}, open(sys.argv[1], "w"))
PY
  git -C "$r" init -q -b main && echo '{}' > "$r/.vibemaestro/sdlc.json" && git -C "$r" add -A \
    && git -C "$r" -c user.name=t -c user.email=t@t commit -qm base && git -C "$r" branch base
  printf '%s' "$ex" > "$r/.vibemaestro/sdlc.json"; git -C "$r" -c user.name=t -c user.email=t@t commit -qam "the PR adds the key"
  out=$(capped ev_base "$r" "$P"); rc=$?
  cap_red "$rc" "[XB] a PR that adds evidence.exempt to its own config" \
    || { eq "$rc" 1 "[XB] a PR that adds evidence.exempt to its own config is not exempt: the base has no key (rc 1)"
         case "$out" in *exempt*) bad "[XB] …and no exempt line: $out";; *) ok "[XB] …and no exempt line";; esac; }
  git -C "$r" branch -f base HEAD
  out=$(ev_base "$r" "$P"); rc=$?
  eq "$rc" 0 "[XB] the same PR once the base holds the key: exempt (rc 0)"; has "$out" "pr-evidence: exempt: opened by acme-gate[bot]" "[XB] …its line"
}

# the command line: --facts, the exit codes, the messages on stdout
fam_cli() {
  local P=$1 d out rc; d=$(fresh)
  printf '{"head": "%s", "files": [], "capped": false, "comments": []}' "$(printf 'a%.0s' $(seq 40))" > "$d/f.json"
  out=$(cd "$d" && cenv python3 "$P/gates/pr_evidence.py" --facts "$d/f.json" 2>&1); rc=$?
  eq "$rc" 1 "[L] no review on the head: rc 1"; has "$out" "pr-evidence: ✗ review: no AI-review comment pins the head" "[L] …the message"
  printf '{"head": "", "comments": []}' > "$d/g.json"
  out=$(cd "$d" && cenv python3 "$P/gates/pr_evidence.py" --facts "$d/g.json" 2>&1); rc=$?
  eq "$rc" 2 "[L] no head SHA: could not conclude (rc 2), never green"
  (cd "$d" && cenv python3 "$P/gates/pr_evidence.py" --pr 1 >/dev/null 2>&1); eq "$?" 64 "[L] --pr without --repo and --base: rc 64"
}

# the round lines on the command line: plain everywhere, and an Actions error annotation beside it only under GITHUB_ACTIONS
fam_round_lines() {
  local P=$1 d out rc h
  d=$(fresh); h=$(printf 'a%.0s' $(seq 40))
  python3 -I -B - "$d/f.json" "$h" <<'PY'
import json, sys
h = sys.argv[2]
body = lambda n: "SHA: %s — review round %d\nRound 2 defect: the guard accepts an empty list" % (str(n) * 40 if n < 4 else h, n)
json.dump({"head": h, "files": [], "capped": False,
           "comments": [{"url": "u%d" % n, "author": "alice", "association": "MEMBER", "body": body(n),
                         "created_at": "2026-12-03T10:0%d:00Z" % n, "id": n} for n in (1, 2, 3, 4)]}, open(sys.argv[1], "w"))
PY
  out=$(cd "$d" && cenv python3 "$P/gates/pr_evidence.py" --facts "$d/f.json" 2>&1); rc=$?
  eq "$rc" 1 "[RL] four rounds: rc 1"
  has "$out" "pr-evidence: ✗ round-cap: rounds=4 cap=3 head=$h (no round 4: the cap is 3)" "[RL] …the plain round-cap line"
  case "$out" in *"::error"*) bad "[RL] …no annotation outside Actions: $out";; *) ok "[RL] …no annotation outside Actions";; esac
  out=$(cd "$d" && cenv env GITHUB_ACTIONS=true python3 "$P/gates/pr_evidence.py" --facts "$d/f.json" 2>&1); rc=$?
  eq "$rc" 1 "[RL] under Actions: rc 1"
  has "$out" "pr-evidence: ✗ round-cap: rounds=4 cap=3 head=$h (no round 4: the cap is 3)" "[RL] …the plain line is still printed"
  has "$out" "::error title=pr-evidence round-cap::rounds=4 cap=3 head=$h (no round 4: the cap is 3)" "[RL] …and the annotation, same fields"
  python3 -I -B - "$d/s.json" "$h" <<'PY'
import json, sys
h = sys.argv[2]
reach = "; reach: a person of the repo, git push, the PR branch"
rv = lambda n: "SHA: %s — review round %d\nRound 2 defect: the guard accepts an empty list" % (str(n) * 40, n) + reach
bodies = [rv(1), rv(2), rv(3), "SHA: %s — fix check of round 3\nFix check: defect: the empty list still passes" % h + reach]
json.dump({"head": h, "files": [], "capped": False,
           "comments": [{"url": "u%d" % i, "author": "alice", "association": "MEMBER", "body": b,
                         "created_at": "2026-12-03T10:0%d:00Z" % i, "id": i} for i, b in enumerate(bodies, 1)]}, open(sys.argv[1], "w"))
PY
  out=$(cd "$d" && cenv env GITHUB_ACTIONS=true python3 "$P/gates/pr_evidence.py" --facts "$d/s.json" 2>&1); rc=$?
  eq "$rc" 1 "[RL] a fix check with a defect under Actions: rc 1"
  has "$out" "pr-evidence: ✗ round-stop: rounds=3 cap=3 head=$h (the fix check u4 found a defect at $h and no passing fix check follows it: fix it in a commit, then post a passing fix check of the head; a comment that only quotes an old defect: delete it and post it again with that line behind \"> \")" "[RL] …the plain round-stop line"
  has "$out" "::error title=pr-evidence round-stop::rounds=3 cap=3 head=$h (the fix check u4 found a defect at $h and no passing fix check follows it: fix it in a commit, then post a passing fix check of the head; a comment that only quotes an old defect: delete it and post it again with that line behind \"> \")" "[RL] …and its annotation"
  python3 -I -B - "$d/s.json" <<'PY'
import json, sys
facts = json.load(open(sys.argv[1]))
facts["comments"][-1]["body"] = facts["comments"][-1]["body"].split(";")[0]     # the input: a defect line with no reach, not a break
json.dump(facts, open(sys.argv[1], "w"))
PY
  out=$(cd "$d" && cenv env GITHUB_ACTIONS=true python3 "$P/gates/pr_evidence.py" --facts "$d/s.json" 2>&1); rc=$?
  eq "$rc" 1 "[RL] a fix check defect with no reach under Actions: rc 1"
  has "$out" "pr-evidence: ✗ reach-missing: rounds=3 cap=3 head=$h (the fix check u4 names a defect with no reach: the reviewer deletes it and posts a new one whose line adds \"reach: …\", or whose verdict is \"Fix check: pass\" with the finding as a hardening note)" "[RL] …the plain reach-missing line"
  case "$out" in *"::error"*) bad "[RL] …no annotation for reach-missing: $out";; *) ok "[RL] …no annotation for reach-missing: it stops nothing";; esac
}

# a repository that installed the gate gets the cap by --update: the gate copy is replaced, its workflow is kept as it is
fam_installed() {
  local P=$1 d r out rc h
  d=$(fresh); r="$d/repo"; mkdir -p "$r"; h=$(printf 'a%.0s' $(seq 40))
  git -C "$r" init -q -b main
  cenv python3 "$P/scripts/install_gates.py" --root "$r" --only pr-evidence >/dev/null 2>&1 || bad "[I] the install ran"
  printf '# an older copy of the gate\n' > "$r/.vibemaestro/gates/pr_evidence.py"   # the input --update replaces, not a break
  out=$(cenv python3 "$P/scripts/install_gates.py" --root "$r" --only pr-evidence --update 2>&1); rc=$?
  eq "$rc" 0 "[I] --update: rc 0"
  has "$out" "replaced         .vibemaestro/gates/pr_evidence.py" "[I] …the gate copy is replaced"
  has "$out" ".github/workflows/pr-evidence.yml" "[I] …the workflow is named"
  has "$out" "kept             .github/workflows/pr-evidence.yml" "[I] …the workflow is kept"
  has "$out" "CONTRIBUTING.md must say, for pr-evidence:" "[I] …and it says what CONTRIBUTING.md must name"
  has "$out" "\"SHA: <full head SHA> — fix check of round N\"" "[I] …the form of the first line"
  has "$out" "such a comment is never edited: delete it and post a new one" "[I] …and the ban on edits"
  case "$out" in *"replaced"*"pr-evidence.yml"*) bad "[I] …the workflow is not replaced: $out";; *) ok "[I] …the workflow is not replaced";; esac
  python3 -I -B - "$d/f.json" "$h" <<'PY'
import json, sys
h = sys.argv[2]
json.dump({"head": h, "files": [], "capped": False,
           "comments": [{"url": "u%d" % n, "author": "alice", "association": "MEMBER", "body": "SHA: %s — review round %d" % (str(n) * 40 if n < 4 else h, n),
                         "created_at": "2026-12-03T10:0%d:00Z" % n, "id": n} for n in (1, 2, 3, 4)]}, open(sys.argv[1], "w"))
PY
  out=$(cd "$r" && cenv python3 .vibemaestro/gates/pr_evidence.py --facts "$d/f.json" 2>&1); rc=$?
  eq "$rc" 1 "[I] the installed copy counts: a fourth round is rc 1"
  has "$out" "pr-evidence: ✗ round-cap: rounds=4 cap=3 head=$h (no round 4: the cap is 3)" "[I] …its round-cap line"
}

FAMILIES="fam_decide fam_carry fam_workflow fam_cli fam_exempt fam_exempt_base fam_rounds fam_round_lines fam_installed"
echo "== the real plugin =="
PL0="$TMP/plugin-real"; mk_plugin_copy "$PL0"
for f in $FAMILIES; do echo "-- $f"; "$f" "$PL0"; done

echo; summary
