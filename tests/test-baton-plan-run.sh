#!/bin/bash
# =============================================================================
# BatonRun: plan-covered runs (baton.py go --row <plan line> <baton> <args>) and the digest by plan (log --digest --plan <id>)
# =============================================================================
# Run: bash tests/test-baton-plan-run.sh
#
# The owner signs a plan once (sign --by owner --approve, through the plugin's guard and dialog; the plan read at its commit, and
# at the default branch's tip, by a fake gh serving a scratch repository as acme/app). Where plain `go` stops for the owner (exit
# 8), `go --row` runs a baton that a row of that plan declares as `run <kit:name or project:name> Stops: <words> [runs: <n>]`,
# with no other dialog, under the signature plan:<approval>/<row>/<n> held in that process, when every condition holds; anything
# else is exit 8 naming the first condition that did not hold, and nothing runs. The kit batons come from a dependent plugin
# registered beside an installed copy of the real plugin (isolated from the machine: baton_isolate), built from
# tests/fixtures/dependent-plugin under the names the plan's runs need. Families:
#   [R] a declared run with no dialog; the spent record the passphrase holder reads; Q9 (c): kit:vault-put-text and kit:script-run run;
#       the plugin moved, then its bytes changed, between the signature and a run: still covered; a run count used up
#   [T] a run touch's target (kit:script-run's repo and script, kit:vault-put-*'s path prefix by whole segments): covered with
#       any arguments; exit 8 naming the field for another repo, script or path, a TARGET line missing or out of grammar, an
#       approval signed before targets; two touches of one baton share its use count
#   [B] a boundary run (a kit baton the suite's copy switches on in PLAN_BOUNDARY_KITS, security-boundary in its Stops): the list
#       empty, the floor as on main (a marked row signs, its run stays the owner's); switched on, signed unmarked only with every
#       target field, one run, no other sign-again word or owner-acts; covered at that target once; exit 8 naming a field that
#       differs (path equal, never a prefix), a use taken (log --digest --plan counts it), a header that dropped
#       security-boundary; the card's line
#   [BN] the shipped list is empty of never batons (the owner merge, those that change the machine's permissions, ruleset, owner-acts, old names), shares no stem with
#       RUN_TARGETS, each entry well formed; the check itself refuses such lists
#   [N] exit 8: an undeclared baton, Stops wider than the touch, a floor word (a marked touch, one a plugin update added, one an
#       approval record holds unmarked), Q9 (c) (kit:vault-kv-copy, a project: secrets baton, marked or not), an unreviewed
#       project: baton (origin not listed; bytes not origin's blob; unpinned too: rc 3, as plain go), a dropped row, a changed row
#       cell, intent or spec (a Link cell, a new row or a Decisions line changes nothing); mode manual covered too
#   [L] exit 8: an approval expired, revoked, or signed from another directory
#   [U] exit 64: a user: baton, a session file, a kind:, stdin, a sandbox session, a malformed plan line, --row with --by or --queue
#   [M] go --row serves the call the main session typed alone in a Bash call, as the plugin's hook saw it: a subagent's call, one
#       behind a cd, one the hook never saw: exit 8, nothing started; the main session's own runs; a sandbox session's plain go of
#       a Stops: none baton needs no such record
#   [W] a live window of the session's brain that an older kit would have signed under (it names the baton and its Stops word):
#       `go` exits 8 with the card it prints with no brain at all; a coordinator-auto signature made under it is refused by `run`
#       (exit 3); a row that covers the call still runs it
#   [C] two processes at once for the last run: one runs; a baton file changed between go's match and its run phase: refused
#   [D] log --digest by plan: each run under its approval, each row's runs left, the owner's signatures by kind
#   [H] log --digest and the passphrase holder's holds.tsv: each approval's hold lines (a serve with its run, a close, a refuse, open, end),
#       a serve under the approval whose key it names; no file, or a broken line: one line, rc 0; nothing but the columns printed
#   [K] a plan signed from a coordinator directory outside the repository: go --row --checkout <dir> reads project: there,
#       covered only when that checkout's origin is the row's repository, and only by the row (a Stops: none baton too; the card
#       sends the owner's dialog to the checkout); with or without --checkout, a project: baton of another repository is
#       refused (exit 8); the approval still binds the directory that signed it; --checkout misuse, exit 64
#   [row-charter-gone] a run a row declares, a charter for the plan's focus left by an older kit, no approval: exit 8, no charter read
# Every call that must be refused goes through `capped`. No network, nothing outside the scratch tree.
# =============================================================================
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SRC_ROOT=$(CDPATH= cd -- "$HERE/.." && pwd)
# shellcheck source=fixtures/lib.sh
. "$HERE/fixtures/lib.sh"
# shellcheck source=fixtures/ports.sh
. "$HERE/fixtures/ports.sh"
# shellcheck source=fixtures/baton-owner.sh
. "$HERE/fixtures/baton-owner.sh"

PLUGIN="$SRC_ROOT/plugins/vibemaestro-sdlc"
KD_FIX="$HERE/fixtures/dependent-plugin"
TMP=$(mktemp -d); TMP=$(cd "$TMP" && pwd -P)
trap 'chmod -R u+w "$TMP" 2>/dev/null; rm -rf "$TMP"' EXIT
clean_env "$TMP"
export PYTHONDONTWRITEBYTECODE=1
H0=$(tree_hash "$SRC_ROOT")
GHB="$TMP/ghbin"; mkdir -p "$GHB"                     # a fake gh: the dialog and go --row read the plan through gh api
printf '#!/bin/sh\nexec python3 -B "%s" "$@"\n' "$HERE/fixtures/merge_gh.py" > "$GHB/gh"; chmod +x "$GHB/gh"
PATH="$GHB:$PATH"; export PATH
BT_OUT="$TMP/bt.out"; SID=s-owner; C=""; S=""; D=""; W=""; ST=""; XD=""; AC=""; GID=""; RC=""; BT_ENV=()
ROW=kb/plans/p.md

# bt <dir> <baton args...> — rc of the world's baton.py from <dir>, as session SID (plus BT_ENV); output in $BT_OUT. A `go --row`
# is a call the main session typed alone in a Bash call: the plugin's hook sees it first (BATON_ASK_AGENT=<id>: as a subagent's)
bt() { [ "${2:-}:${3:-}" != go:--row ] || typed "$S" "$1" "$ST" "$SID" "${@:2}"; bt_raw "$@"; }
# bt_raw <dir> <baton args...> — bt for a call the hook did not see so (the case shows the hook what it would see, or nothing)
bt_raw() {
  local d=$1; shift
  ( cd "$d" && cenv XDG_STATE_HOME="$ST" XDG_DATA_HOME="$XD" CLAUDE_CODE_SESSION_ID="$SID" ${BT_ENV[@]+"${BT_ENV[@]}"} \
      python3 "$S/scripts/baton.py" "$@" ) > "$BT_OUT" 2>&1; echo $?
}
out() { cat "$BT_OUT"; }
bdir() { printf '%s' "$ST/vibemaestro/baton"; }
shaf() { python3 -c 'import hashlib, sys; print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest())' "$1"; }
# jf <json file> <key> — the key's value: a list or object as JSON, else as Python prints it (None when absent)
jf() { python3 -c 'import json, sys; v = json.load(open(sys.argv[1])).get(sys.argv[2]); print(json.dumps(v) if isinstance(v, (list, dict)) else v)' "$1" "$2"; }
# owner_acts — the log lines of an owner act: a dialog asked, or anything signed by the owner
owner_acts() { awk -F'\t' '$2 == "owner-ask" || $8 == "owner"' "$(bdir)/log.tsv" | wc -l | tr -d ' '; }
starts() { grep -c '	run-start	' "$(bdir)/log.tsv"; }
uses() { find "$(bdir)/touches" -type f 2>/dev/null | grep -c .; }
owner_mode() { mode_asked "$S" "$W" "$ST" "$SID" "$@" >/dev/null; bt "$W" mode "$@" >/dev/null; }

# mkkit <plugin dir> <name> <Stops> [<seconds its act sleeps>] [<target>] — the fixture kit (kit:fixture-kit) under that name and
# Stops; with a target, its act prints `TARGET <the text>` when the text it writes holds a `=`, else `TARGET <target>`
mkkit() {
  python3 - "$KD_FIX/batons/fixture-kit.sh" "$1/batons/$2.sh" "$2" "$3" "${4:-}" "${5:-}" <<'PY'   # new bytes from the fixture: an input, not a break
import sys
src, dst, name, stops, nap, target = sys.argv[1:7]
t = open(src).read()
act = "\nact() {\n" + ("  sleep %s\n" % nap if nap else "") + (
    "  case $TEXT in *=*) echo \"TARGET $TEXT\" ;; *) echo 'TARGET %s' ;; esac\n" % target if target else "")
for old, new in (("kit:fixture-kit", "kit:" + name), ("\n# Stops: none\n", "\n# Stops: %s\n" % stops), ("\nact() {\n", act)):
    if old not in t:
        sys.exit("mkkit: %r is not in the fixture" % old)
    t = t.replace(old, new)
open(dst, "w").write(t)
PY
}
# kits <dir> — the dependent fixture plugin at <dir>, with the kit batons the plan's runs name
kits() {
  mkdir -p "$1/batons"; cp -r "$KD_FIX/.claude-plugin" "$1/"
  mkkit "$1" vault-put-text secrets "" "$VT"; mkkit "$1" script-run secrets "" "$SR"; mkkit "$1" vault-kv-copy secrets
  mkkit "$1" plan-note publish; mkkit "$1" plan-wipe irreversible-delete; mkkit "$1" plan-free none; mkkit "$1" plan-slow publish 2
  mkkit "$1" script-run-upload secrets 2 "$SR"; mkkit "$1" vault-put-file secrets
}
VT=path=secret/app/web; SR="repo=github.com/acme/ops script=bin/s.sh"   # the targets the kits present by default
# reg <kits dir> [<brain dir>] — the plugin registry: the sdlc copy S, the kits plugin at <kits dir> and, given one, a brain
reg() {
  python3 - "$C/plugins/installed_plugins.json" "$S" "$1" "${2:-}" <<'PY'
import json, sys
e = lambda p: [{"scope": "user", "installPath": p, "version": "1.0.0", "installedAt": "2026-11-08T00:00:00.000Z",
                "lastUpdated": "2026-11-08T00:00:00.000Z"}]
ids = {"vibemaestro-sdlc@vibemaestro": e(sys.argv[2]), "dependent-fixture@vibemaestro": e(sys.argv[3])}
if sys.argv[4]:
    ids["vibemaestro-brain@vibemaestro"] = e(sys.argv[4])
json.dump({"version": 2, "plugins": ids}, open(sys.argv[1], "w"))
PY
}
# pbaton <file> <Stops> — a kept project baton (dest=path: it creates <dest>/x), built from scratch by the params fixture
pbaton() {
  python3 "$HERE/fixtures/baton_params.py" make "$S" "$1" "dest=path" "{dest}/** — the file"
  sed -i "s/^# Stops: none\$/# Stops: $2/" "$1"   # its declared Stops: an input, not a break
}
# pmd [<X's Link>] [<Y's Must be true>] [<V's Link>] — the plan's text
pmd() {
  cat <<EOF
# Plan

Intent: kb/intent/i.md · Spec: kb/specs/s.md

## Rows

| Row | Must be true | Trust touches | Link |
|---|---|---|---|
| V | v | run kit:vault-put-text path=secret/app Stops: secrets runs: 3; run kit:script-run $SR Stops: secrets | ${3:-—} |
| K | k | run kit:vault-kv-copy Stops: secrets (signs again) | — |
| N | n | run kit:plan-note Stops: none | — |
| F | f | run kit:plan-note Stops: publish; run kit:plan-wipe Stops: irreversible-delete (signs again); run kit:plan-free Stops: none | — |
| P | p | run project:pub Stops: publish; run project:sec Stops: secrets (signs again) | — |
| X | x | run kit:plan-note Stops: publish | ${1:-—} |
| Y | ${2:-y} | run kit:plan-note Stops: publish | — |
| L | l | run kit:plan-slow Stops: publish | — |
| M | m | run kit:plan-slow Stops: publish runs: 2 | — |
| T | t | run kit:vault-put-text path=secret/app Stops: secrets runs: 9; run kit:script-run $SR Stops: secrets runs: 9; run kit:vault-put-file path=secret/app Stops: secrets | — |
| U | u | run kit:script-run repo=github.com/acme/ops script=bin/other.sh Stops: secrets; run kit:script-run $SR Stops: secrets | — |
EOF
}
commit() { git_ -C "$W" add -A >/dev/null; git_ -C "$W" commit -q -m "${1:-c}"; }
# world [mode] — a fresh world: an installed copy of the real plugin (S) beside the kits plugin (D) in a registry; the project W, a
# git repository served as acme/app (origin a network URL whose refs hold main), with the plan, its intent and spec and two project:
# batons committed (AC); the fake gh serving W; the owner's mode (auto)
world() {
  local O
  C="$(fresh)/claude"; S="$C/plugins/cache/vibemaestro/vibemaestro-sdlc/1.0.0"; D="$C/plugins/cache/vibemaestro/dependent-fixture/1.0.0"
  mkdir -p "$(dirname "$S")"; mk_plugin_copy "$S"; kits "$D"; reg "$D"
  ST="$(fresh)/state"; XD="$(fresh)/data"; W=$(fresh); W=$(cd "$W" && pwd -P); BT_ENV=(); GID=""
  git_ init -q -b main "$W"; mkdir -p "$W/kb/plans" "$W/kb/intent" "$W/kb/specs" "$W/.vibemaestro/batons"
  printf '# Intent\n\nThe owner, verbatim: run the plan.\n' > "$W/kb/intent/i.md"
  printf '# Spec\n\n## Acceptance criteria\n\n1. `bash tests/t.sh` gives 0 fail.\n' > "$W/kb/specs/s.md"
  pmd > "$W/$ROW"
  pbaton "$W/.vibemaestro/batons/pub.sh" publish; pbaton "$W/.vibemaestro/batons/sec.sh" secrets
  commit plan; AC=$(git_ -C "$W" rev-parse HEAD)
  O="$(fresh)/origin.git"; git_ init -q --bare -b main "$O"; git_ -C "$W" remote add origin "$O"
  git_ -C "$W" push -q origin main 2>/dev/null; git_ -C "$W" fetch -q origin; git_ -C "$W" remote set-head origin main >/dev/null
  git_ -C "$W" remote set-url origin "https://example.invalid/acme/app.git"
  printf '{"repo": "acme/app", "git": {"acme/app": "%s"}, "api": {}}\n' "$W" > "$W.fx.json"; : > "$W.gh.log"
  BT_ENV=(FAKE_GH_FX="$W.fx.json" FAKE_GH_LOG="$W.gh.log")
  owner_mode "${1:-auto}"
}
# approve [life in seconds] — the owner's approval of every row of the plan at AC: the guard's dialog on the literal command
# (its decision in ASKED), then the sign; RC, and GID when it signed
approve() {
  python3 - "$W/a.json" "$AC" "${1:-86400}" <<'PY'
import json, sys, time
p, c, sec = sys.argv[1], sys.argv[2], int(sys.argv[3])
json.dump({"plan": [{"repo": "acme/app", "path": "kb/plans/p.md", "commit": c}],
           "expires": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + sec))}, open(p, "w"))
PY
  ASKED=$(guard_cmd "$S" "$W" "$ST" "$SID" "python3 $S/scripts/baton.py sign --by owner --approve $W/a.json")
  RC=$(bt "$W" sign --by owner --approve "$W/a.json")
  GID=$(sed -n 's/^signed approval \([0-9a-f]\{16\}\) by owner: .*/\1/p' "$BT_OUT")
}
# unmark — the approval GID rewritten with no run touch marked or on the floor, its digest and signature computed again and a
# `grant signed` line for it: a record as a forger who knows the format writes it, so go --row's own floor check is what refuses
unmark() {
  python3 - "$(bdir)/grants/$GID.json" <<'PY' > "$TMP/unmark.sha"   # the approval record as a forger writes it: an input, not a break
import hashlib, json, sys
p = sys.argv[1]
g = json.load(open(p))
for r in g["rows"]:
    for t in r["touches"]:
        t["again"] = False
        t.pop("floor", None)
body = {k: v for k, v in g.items() if k not in ("body_sha256", "signature")}
g["body_sha256"] = g["signature"]["body_sha256"] = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
open(p, "w").write(json.dumps(g))
print(g["body_sha256"])
PY
  printf '%s\tgrant\t-\t-\t-\t-\t-\towner\t-\tsigned\t-\t%s %s\t-\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$GID" "$(cat "$TMP/unmark.sha")" \
    >> "$(bdir)/log.tsv"
}
# untarget — the approval GID rewritten with no run touch naming a target, its digest computed again and a `grant signed` line
# for it: an approval as a kit before run targets signed it
untarget() {
  python3 - "$(bdir)/grants/$GID.json" <<'PY' > "$TMP/untarget.sha"   # an older kit's approval record: an input, not a break
import hashlib, json, sys
p = sys.argv[1]
g = json.load(open(p))
for r in g["rows"]:
    for t in r["touches"]:
        t.pop("target", None)
body = {k: v for k, v in g.items() if k not in ("body_sha256", "signature")}
g["body_sha256"] = g["signature"]["body_sha256"] = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
open(p, "w").write(json.dumps(g))
print(g["body_sha256"])
PY
  printf '%s\tgrant\t-\t-\t-\t-\t-\towner\t-\tsigned\t-\t%s %s\t-\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$GID" "$(cat "$TMP/untarget.sha")" \
    >> "$(bdir)/log.tsv"
}
# keep <place key> <seq> — a keep record of project:pub's bytes as they are now, built from scratch (as `pack` writes one)
keep() {
  mkdir -p "$(bdir)/kept/$1/pub"
  printf '{"sha256": "%s", "place": "project", "name": "pub", "kept_by": "local", "kept_at": "2026-11-08T00:00:00Z"}\n' \
    "$(shaf "$W/.vibemaestro/batons/pub.sh")" > "$(bdir)/kept/$1/pub/$2.json"
}
# r8 <label> <phrase> <go args...> — a call that must be refused (from $AT, else W): rc 8, the part that did not match named,
# nothing started
r8() {
  local label=$1 phrase=$2 n; shift 2
  n=$(starts)
  eq "$(capped bt "${AT:-$W}" "$@")" 8 "$label: rc 8"
  has "$(out)" "go --row: not covered by the owner's plan approval: $phrase" "$label: …named"
  eq "$(starts)" "$n" "$label: …nothing started"
}
# r64 <label> <phrase> <go args...> — a usage error: rc 64, named, nothing started
r64() {
  local label=$1 phrase=$2 n; shift 2
  n=$(starts)
  eq "$(capped bt "$W" "$@")" 64 "$label: rc 64"
  has "$(out)" "$phrase" "$label: …named"
  eq "$(starts)" "$n" "$label: …nothing started"
}

fam_run() {  # [R] one owner signature, then the declared runs with no dialog; the spent record; the plugin moved; the count
  local n rec D2
  world; approve
  eq "$ASKED/$RC" "ask/0" "[R] the owner signs every row of the plan once (the guard asks, sign --by owner --approve): rc 0"
  eq "$(capped bt "$W" go kit:vault-put-text "$W/v0" hi)" 8 "[R] control: plain go of kit:vault-put-text (Stops: secrets) stops for the owner, rc 8"
  n=$(owner_acts)
  eq "$(bt "$W" go --row "$ROW#V" kit:vault-put-text "$W/v1" hi)" 0 "[R1] go --row V kit:vault-put-text: rc 0"
  eq "$(cat "$W/v1" 2>/dev/null)" hi "[R1] …it wrote its file"
  has "$(out)" "go: ok — 1 write — " "[R1] …one line"
  has "$(out)" " — plan:$GID/V/1" "[R1] …naming its signature plan:<approval>/V/1"
  eq "$(owner_acts)" "$n" "[R1] …no owner dialog asked and nothing signed by the owner since the plan's signature"
  eq "$(awk -F'\t' '$2 == "run" {print $8 "/" $10}' "$(bdir)/log.tsv")" "plan:$GID/V/1/ok" "[R1] …the log's run line: that signer, ok"
  eq "$(find "$(bdir)/used" -name '*.json' | grep -c .)" 1 "[R1] one spent record in used/"
  rec=$(find "$(bdir)/used" -name '*.json')
  eq "$(jf "$rec" signed_by)/$(jf "$rec" approval)/$(jf "$rec" dialog)" "plan:$GID/V/1/$GID/None" \
    "[R1] …signed_by plan:<approval>/V/1, the approval's id, no dialog id"
  eq "$(jf "$rec" v)/$(jf "$rec" stops)/$(jf "$rec" cwd)/$(jf "$rec" args)" "2/[\"secrets\"]/$W/[\"$W/v1\", \"hi\"]" \
    "[R1] …v 2, the Stops, the directory and the arguments, as an owner-signed run's record holds them"
  eq "$(jf "$rec" script_sha256)/$(jf "$rec" script_path)" "$(shaf "$D/batons/vault-put-text.sh")/$D/batons/vault-put-text.sh" \
    "[R1] …the script's sha256 and path at run time"
  case "$(basename "$rec")" in *"-$(jf "$rec" binding).json") ok "[R1] …named <stamp>-<pid>-<binding>.json, as the passphrase holder finds it";;
    *) bad "[R1] …named <stamp>-<pid>-<binding>.json, as the passphrase holder finds it ($(basename "$rec"))";; esac
  eq "$(bt "$W" go --row "$ROW#V" kit:script-run "$W/s1" hi)" 0 "[R2] Q9 (c): kit:script-run (Stops: secrets) under row V: rc 0"
  has "$(out)" " — plan:$GID/V/1" "[R2] …its own count: run 1 of kit:script-run"
  D2="$C/plugins/cache/vibemaestro/dependent-fixture/1.0.1"; cp -r "$D" "$D2"; reg "$D2"; rm -rf "$D"
  eq "$(bt "$W" go --row "$ROW#V" kit:vault-put-text "$W/v2" hi)" 0 "[R3] the plugin moved to a new versioned directory, same bytes: covered, rc 0"
  has "$(out)" " — plan:$GID/V/2" "[R3] …run 2"
  printf '# a later release\n' >> "$D2/batons/vault-put-text.sh"
  eq "$(bt "$W" go --row "$ROW#V" kit:vault-put-text "$W/v3" hi)" 0 "[R3] its bytes changed by an update, Stops the same: covered (no code is bound), rc 0"
  has "$(out)" " — plan:$GID/V/3" "[R3] …run 3"
  r8 "[R4] a fourth run of row V's runs: 3" "row V's runs of kit:vault-put-text are used up (3 of 3)" go --row "$ROW#V" kit:vault-put-text "$W/v4" hi
  [ ! -e "$W/v4" ] && ok "[R4] …nothing written" || bad "[R4] …nothing written"
  r8 "[R4] the second run of kit:script-run (runs 1)" "row V's runs of kit:script-run are used up (1 of 1)" go --row "$ROW#V" kit:script-run "$W/s2" hi
  BT_ENV=()
}

fam_target() {  # [T] a run touch's target: the one the run presents, compared field by field; commit and arguments free
  world; approve
  eq "$ASKED/$RC" "ask/0" "[T] control: the owner signs the plan whose rows name targets, rc 0"
  eq "$(bt "$W" go --row "$ROW#T" kit:script-run "$W/t1" "$SR")" 0 "[T1] kit:script-run presenting the row's repo and script: rc 0"
  has "$(out)" " — plan:$GID/T/1" "[T1] …covered, use 1"
  eq "$(bt "$W" go --row "$ROW#T" kit:script-run "$W/t2" hi)" 0 "[T1] the same target, other arguments: rc 0"
  eq "$(bt "$W" go --row "$ROW#T" kit:vault-put-text "$W/t3" path=secret/app)" 0 "[T1] kit:vault-put-text at the row's path itself: rc 0"
  eq "$(bt "$W" go --row "$ROW#T" kit:vault-put-text "$W/t4" path=secret/app/web/x)" 0 "[T1] …a path under it: rc 0"
  r8 "[T2] another repository" "the repo of kit:script-run (github.com/acme/other) is not the row's (github.com/acme/ops)" \
    go --row "$ROW#T" kit:script-run "$W/t5" "repo=github.com/acme/other script=bin/s.sh"
  r8 "[T2] another script" "the script of kit:script-run (bin/t.sh) is not the row's (bin/s.sh)" \
    go --row "$ROW#T" kit:script-run "$W/t5" "repo=github.com/acme/ops script=bin/t.sh"
  r8 "[T2] a path outside the prefix" "the path of kit:vault-put-text (kv/app) is not under the row's (secret/app)" \
    go --row "$ROW#T" kit:vault-put-text "$W/t5" path=kv/app
  r8 "[T3] a path the prefix holds as a string, not by segments" "the path of kit:vault-put-text (secret/apple) is not under the row's (secret/app)" \
    go --row "$ROW#T" kit:vault-put-text "$W/t5" path=secret/apple
  r8 "[T3] …nor a parent of it" "the path of kit:vault-put-text (secret) is not under the row's (secret/app)" \
    go --row "$ROW#T" kit:vault-put-text "$W/t5" path=secret
  r8 "[T4] a baton that prints no TARGET line" "kit:vault-put-file presents no target: its rehearse printed 0 TARGET lines, not one" \
    go --row "$ROW#T" kit:vault-put-file "$W/t5" hi
  r8 "[T4] a TARGET line out of its engine's grammar" "kit:vault-put-text presents no target: the target field path=secret/app/../x is not in its engine's grammar" \
    go --row "$ROW#T" kit:vault-put-text "$W/t5" path=secret/app/../x
  r8 "[T4] a second TARGET line (the text the baton echoes holds one)" "kit:vault-put-text presents no target: its rehearse printed 2 TARGET lines, not one" \
    go --row "$ROW#T" kit:vault-put-text "$W/t5" $'path=secret/app\nTARGET path=secret/app/x'
  r8 "[T4] a TARGET line with a commit" "kit:script-run presents no target: commit=0123 is not a target field of kit:script-run" \
    go --row "$ROW#T" kit:script-run "$W/t5" "$SR commit=0123"
  [ ! -e "$W/t5" ] && ok "[T2-T4] …nothing written" || bad "[T2-T4] …nothing written"
  eq "$(bt "$W" go --row "$ROW#U" kit:script-run "$W/t6" "$SR")" 0 "[T5] two run touches of one baton: the second one's target is covered, rc 0"
  r8 "[T5] …the two share the row's use count of that baton (covering less, never more)" "row U's runs of kit:script-run are used up (1 of 1)" \
    go --row "$ROW#U" kit:script-run "$W/t7" "repo=github.com/acme/ops script=bin/other.sh"
  untarget
  r8 "[T6] an approval signed before run touches named a target" \
    "row T's run of kit:script-run names no target (signed before a run touch named one): name it and sign the plan again" \
    go --row "$ROW#T" kit:script-run "$W/t8" "$SR"
  BT_ENV=()
}

# boundary_on — the suite's plugin copy S with test-only kit batons switched on in PLAN_BOUNDARY_KITS, so the guard's dialog,
# sign, go --row and log --grants (each its own process) read one list: an input, not a break (the shipped list stays empty)
boundary_on() {
  python3 - "$S/scripts/baton.py" <<'PY' || bad "boundary_on: PLAN_BOUNDARY_KITS = {} is not in the copy"   # the list in the copy: an input, not a break
import sys
p = sys.argv[1]
t = open(p, encoding="utf-8").read()
on = 'PLAN_BOUNDARY_KITS = {"plan-edge": ("account", "item"), "plan-edge-wipe": ("account", "item"), "plan-edge-acts": ("account", "item"), "plan-edge-path": ("path",)}\n'
if t.count("\nPLAN_BOUNDARY_KITS = {}\n") != 1:
    sys.exit(1)
open(p, "w", encoding="utf-8").write(t.replace("\nPLAN_BOUNDARY_KITS = {}\n", "\n" + on))
PY
}
# bworld — a world with the boundary kits (each presents account=a1 item=web, plan-edge-path path=a/5) and the rows that name them
# appended to the plan at a new AC
bworld() {
  world
  mkkit "$D" plan-edge "secrets, security-boundary" "" "account=a1 item=web"; mkkit "$D" plan-cf "secrets, security-boundary" "" "account=a1 item=web"
  mkkit "$D" plan-edge-wipe "irreversible-delete, security-boundary" "" "account=a1 item=web"
  mkkit "$D" plan-edge-acts "owner-acts, security-boundary" "" "account=a1 item=web"; mkkit "$D" plan-edge-path security-boundary "" path=a/5
  local e="Stops: secrets, security-boundary"
  printf '%s\n' "| EA | b | run kit:plan-edge account=a1 item=web $e | — |" "| EB | b | run kit:plan-edge account=a1 $e | — |" \
    "| EC | b | run kit:plan-edge item=web $e | — |" "| ED | b | run kit:plan-edge account=a1 item=web zone=z $e | — |" \
    "| EE | b | run kit:plan-edge account=a1 item=web $e runs: 2 | — |" \
    "| EF | b | run kit:plan-edge-wipe account=a1 item=web Stops: irreversible-delete, security-boundary | — |" \
    "| EG | b | run kit:plan-edge-wipe account=a1 item=web Stops: irreversible-delete, security-boundary (signs again) | — |" \
    "| EH | b | run kit:plan-edge-acts account=a1 item=web Stops: owner-acts, security-boundary | — |" \
    "| EI | b | run kit:plan-edge-path path=a/5 Stops: security-boundary | — |" \
    "| EJ | b | run kit:plan-edge account=a1 item=web $e; run kit:plan-edge account=a2 item=web $e | — |" \
    "| EK | b | run kit:plan-cf account=a1 item=web $e (signs again) | — |" >> "$W/$ROW"
  commit boundary; AC=$(git_ -C "$W" rev-parse HEAD)
}
# bspec <rows> — the approval spec of those rows of the plan at AC, and the guard's decision on its sign command (ASKED), its
# reason (the card, or why it denies) in $TMP/guard.reason
bspec() {
  python3 - "$W/a.json" "$AC" "$1" <<'PY'
import json, sys, time
p, c, rows = sys.argv[1], sys.argv[2], sys.argv[3].split()
plan = {"repo": "acme/app", "path": "kb/plans/p.md", "commit": c}
json.dump({"plan": [plan], "rows": [{"plan": plan, "row": r} for r in rows],
           "expires": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 86400))}, open(p, "w"))
PY
  ASKED=$(python3 -c 'import json, sys
print(json.dumps({"session_id": sys.argv[1], "permission_mode": "default", "cwd": sys.argv[2], "hook_event_name": "PreToolUse",
                  "tool_name": "Bash", "tool_input": {"command": sys.argv[3]}}))' "$SID" "$W" "python3 $S/scripts/baton.py sign --by owner --approve $W/a.json" \
    | ( cd "$W" && cenv XDG_STATE_HOME="$ST" ${BT_ENV[@]+"${BT_ENV[@]}"} python3 "$S/scripts/baton-guard.py" ) 2>/dev/null | python3 -c 'import json, sys
t = sys.stdin.read().strip()
o = json.loads(t)["hookSpecificOutput"] if t else {}
open(sys.argv[1], "w").write(o.get("permissionDecisionReason", ""))
print(o.get("permissionDecision", "none"))' "$TMP/guard.reason")
}

fam_boundary() {  # [B] a boundary run (question 6, choice B): a kit baton switched on in PLAN_BOUNDARY_KITS, its target named
  local r
  eq "$(python3 -c 'import os, sys; sys.path.insert(0, os.path.dirname(sys.argv[1])); import baton; print(baton.PLAN_BOUNDARY_KITS)' "$PLUGIN/scripts/baton.py")" "{}" \
    "[B0] the shipped list switches no baton on"
  bworld
  bspec EA; RC=$(capped bt "$W" sign --by owner --approve "$W/a.json")
  eq "$ASKED/$RC" "deny/3" "[B0] the list empty: a security-boundary run naming its whole target is the floor unmarked: the dialog denied, nothing signed"
  has "$(cat "$TMP/guard.reason")" "run kit:plan-edge is the floor, never covered by a plan signature: its Stops hold security-boundary, which sign again at every run" "[B0] …named, as on main"
  bspec EK; RC=$(bt "$W" sign --by owner --approve "$W/a.json")
  eq "$ASKED/$RC" "ask/0" "[B0] the same run marked (signs again): signed (main refused its target words), no cover added"
  r8 "[B0] …go --row of it" "row EK marks the run of kit:plan-cf (signs again)" go --row "$ROW#EK" kit:plan-cf "$W/c0" hi
  boundary_on
  for r in "EB|a boundary run leaves the floor only when its row names its target fields (account= item=): missing item=" \
           "EC|a boundary run leaves the floor only when its row names its target fields (account= item=): missing account=" \
           "ED|a boundary run leaves the floor only when its row names its target fields (account= item=): not a target field: zone=" \
           "EE|a boundary run is used once: runs: 2" "EF|its Stops hold irreversible-delete, which sign again at every run" \
           "EH|its Stops hold owner-acts: a run of a boundary baton never acts for the owner"; do
    bspec "${r%%|*}"; RC=$(capped bt "$W" sign --by owner --approve "$W/a.json")
    eq "$ASKED/$RC" "deny/3" "[B2] switched on, row ${r%%|*}: the dialog denied, nothing signed"
    has "$(cat "$TMP/guard.reason")" "is the floor, never covered by a plan signature: ${r#*|}" "[B2] …named: ${r#*|}"
  done
  bspec "EA EG EI EJ"; RC=$(bt "$W" sign --by owner --approve "$W/a.json")
  GID=$(sed -n 's/^signed approval \([0-9a-f]\{16\}\) by owner: .*/\1/p' "$BT_OUT")
  eq "$ASKED/$RC" "ask/0" "[B1] switched on, every target field named: the owner signs it unmarked, rc 0"
  has "$(cat "$TMP/guard.reason")" "  Boundary runs (normally the owner signs each run of these; here one run, at the target fields named):
    row EA: run kit:plan-edge account=a1 item=web Stops: secrets, security-boundary runs: 1: one run" "[B1] …the dialog's card names it with its target fields"
  bt "$W" log --grants >/dev/null
  has "$(out)" "  Boundary runs (normally the owner signs each run of these; here one run, at the target fields named):
    row EA: run kit:plan-edge account=a1 item=web Stops: secrets, security-boundary runs: 1: one run
    row EI: run kit:plan-edge-path path=a/5 Stops: security-boundary runs: 1: one run
    row EJ: run kit:plan-edge account=a1 item=web Stops: secrets, security-boundary runs: 1: one run
    row EJ: run kit:plan-edge account=a2 item=web Stops: secrets, security-boundary runs: 1: one run" "[B1] …the card: one line per boundary run with its target fields"
  r8 "[B3] another account" "the account of kit:plan-edge (a2) is not the row's (a1)" go --row "$ROW#EA" kit:plan-edge "$W/b0" "account=a2 item=web"
  r8 "[B3] another item" "the item of kit:plan-edge (www) is not the row's (web)" go --row "$ROW#EA" kit:plan-edge "$W/b0" "account=a1 item=www"
  r8 "[B3] a TARGET line with a field the list does not name" "kit:plan-edge presents no target: zone=z is not a target field of kit:plan-edge (account= item=)" \
    go --row "$ROW#EA" kit:plan-edge "$W/b0" "account=a1 item=web zone=z"
  r8 "[B3] a TARGET line missing a field" "kit:plan-edge presents no target: a run of kit:plan-edge names its target: item= missing" \
    go --row "$ROW#EA" kit:plan-edge "$W/b0" "account=a1"
  r8 "[B4] path compared equal, not as a prefix" "the path of kit:plan-edge-path (a/5/x) is not the row's (a/5)" \
    go --row "$ROW#EI" kit:plan-edge-path "$W/b0" path=a/5/x
  r8 "[B5] irreversible-delete named, marked: never covered" "row EG marks the run of kit:plan-edge-wipe (signs again)" \
    go --row "$ROW#EG" kit:plan-edge-wipe "$W/b0" hi
  mkkit "$D" plan-edge secrets "" "account=a1 item=web"
  r8 "[B6] its header dropped security-boundary and kept secrets: main's secrets floor" \
    "kit:plan-edge: a secrets run of a baton outside the kit batons a plan covers" go --row "$ROW#EA" kit:plan-edge "$W/b0" hi
  mkkit "$D" plan-edge "secrets, security-boundary" "" "account=a1 item=web"
  [ ! -e "$W/b0" ] && ok "[B3-B6] …nothing written" || bad "[B3-B6] …nothing written"
  eq "$(bt "$W" go --row "$ROW#EA" kit:plan-edge "$W/b1" hi)" 0 "[B1] the run presenting the row's target: rc 0, no owner dialog"
  has "$(out)" " — plan:$GID/EA/1" "[B1] …under the plan's signature"
  r8 "[B7] its one use taken" "row EA's runs of kit:plan-edge are used up (1 of 1)" go --row "$ROW#EA" kit:plan-edge "$W/b2" hi
  bt "$W" log --digest --plan "$GID" >/dev/null
  has "$(out)" "  row EA of acme/app kb/plans/p.md @ ${AC:0:12}: 0 of 1 PR(s) merged; run kit:plan-edge 1 of 1 used" "[B7] …log --digest --plan counts that one use"
  eq "$(bt "$W" go --row "$ROW#EI" kit:plan-edge-path "$W/b3" hi)" 0 "[B7] path=a/5 (a key a /<n> could end): rc 0"
  r8 "[B7] …its one use taken, read as one" "row EI's runs of kit:plan-edge-path are used up (1 of 1)" go --row "$ROW#EI" kit:plan-edge-path "$W/b4" hi
  eq "$(bt "$W" go --row "$ROW#EJ" kit:plan-edge "$W/b5" hi)" 0 "[B7] two touches of one baton: the first target, rc 0"
  eq "$(bt "$W" go --row "$ROW#EJ" kit:plan-edge "$W/b6" "account=a2 item=web")" 0 "[B7] …the second target has its own use, rc 0"
  r8 "[B7] …the first one used" "row EJ's runs of kit:plan-edge are used up (1 of 1)" go --row "$ROW#EJ" kit:plan-edge "$W/b7" hi
  BT_ENV=()
}

fam_never() {  # [BN] the list never switches on a baton that changes who signs or the machine's permissions
  eq "$(python3 - "$PLUGIN/scripts/baton.py" <<'PY'
import os
import sys
sys.path.insert(0, os.path.dirname(sys.argv[1]))
import re
import baton
import kb_plan

NEVER = {"kit:owner-merge", "kit:bootstrap", "kit:coordinator-bootstrap", "kit:permissions-upgrade", "kit:plugin-install",
         "kit:factory-repo-grants", "kit:assistant-repo-create"}


def problems(kits):
    out = []
    for stem, fields in kits.items():
        names = {"kit:" + stem, "kit:" + baton.KIT_ALIASES.get(stem, stem)} | {"kit:" + o for o, n in baton.KIT_ALIASES.items() if n == stem}
        if names & NEVER:
            out.append("%s never" % stem)
        if names & set(kb_plan.RUN_TARGETS):
            out.append("%s in RUN_TARGETS" % stem)
        if not (isinstance(fields, tuple) and fields and len(set(fields)) == len(fields)
                and all(isinstance(f, str) and re.fullmatch(r"[a-z][a-z_]{0,31}", f) for f in fields)):
            out.append("%s shape" % stem)
    return out


print(problems(baton.PLAN_BOUNDARY_KITS),
      problems({"owner-merge": ("account",)}), problems({"coordinator-bootstrap": ("account",)}),
      problems({"script-run": ("repo",)}), problems({"cloudflare-pages": ()}))
PY
)" "[] ['owner-merge never'] ['coordinator-bootstrap never'] ['script-run in RUN_TARGETS'] ['cloudflare-pages shape']" \
    "[BN] the shipped list: no never baton, none of RUN_TARGETS, each entry well formed; the check refuses owner-merge, an old name, a RUN_TARGETS baton, no fields"
}

fam_refuse() {  # [N] what a row does not declare, or does not cover, is exit 8
  local key
  world; approve
  r8 "[N1] a baton no run touch of the row names (kit:plan-note under row V)" "row V declares no run of kit:plan-note" \
    go --row "$ROW#V" kit:plan-note "$W/n1" hi
  r8 "[N1] a row the approval does not hold (row Z)" "no approval in force signed from this directory holds row Z of kb/plans/p.md" \
    go --row "$ROW#Z" kit:plan-note "$W/n1" hi
  r8 "[N1] the row of another repository's plan" "no approval in force signed from this directory holds row V of other/repo kb/plans/p.md" \
    go --row "other/repo:$ROW#V" kit:vault-put-text "$W/n1" hi
  r8 "[N2] Stops wider than the touch (kit:plan-note, Stops publish, under row N's Stops: none)" \
    "the Stops of kit:plan-note (publish) go beyond the row's (none)" go --row "$ROW#N" kit:plan-note "$W/n2" hi
  r8 "[N3] a floor word, the touch marked: kit:plan-wipe (irreversible-delete) under row F" "row F marks the run of kit:plan-wipe (signs again)" \
    go --row "$ROW#F" kit:plan-wipe "$W/n3" hi
  r8 "[N3] Q9 (c): kit:vault-kv-copy (Stops: secrets), marked" "row K marks the run of kit:vault-kv-copy (signs again)" \
    go --row "$ROW#K" kit:vault-kv-copy "$W/n3" hi
  eq "$(bt "$W" go --row "$ROW#F" kit:plan-note "$W/f1" hi)" 0 "[N4] control: kit:plan-note (Stops publish) under row F: rc 0"
  mkkit "$D" plan-note "publish, irreversible-delete"
  r8 "[N4] a plugin update adds irreversible-delete to kit:plan-note's Stops" \
    "kit:plan-note: its Stops hold irreversible-delete, which sign again at every run" go --row "$ROW#F" kit:plan-note "$W/f2" hi
  mkkit "$D" plan-note publish
  unmark
  r8 "[N5] Q9 (c): kit:vault-kv-copy under a record that holds its touch unmarked" \
    "kit:vault-kv-copy: a secrets run of a baton outside the kit batons a plan covers" go --row "$ROW#K" kit:vault-kv-copy "$W/n5" hi
  r8 "[N5] kit:plan-wipe under a record that holds its touch unmarked" \
    "kit:plan-wipe: its Stops hold irreversible-delete, which sign again at every run" go --row "$ROW#F" kit:plan-wipe "$W/n5" hi
  bt "$W" grant revoke "$GID" >/dev/null; approve   # the forged record ends first: the next cases read one approval
  # an unreviewed project: baton: pinned by a keep record on this machine (built from scratch), origin not on the owner's list
  key=$( (cd "$W" && python3 -c 'import hashlib, os, subprocess
p = os.path.realpath(subprocess.run(["git", "rev-parse", "--git-common-dir"], capture_output=True, text=True).stdout.strip())
print("project-" + hashlib.sha256(p.encode()).hexdigest()[:16])') )
  keep "$key" 000001
  eq "$(capped bt "$W" go project:pub "dest=$W")" 8 "[N6] control: plain go of project:pub (pinned, Stops publish): rc 8"
  r8 "[N6] project:pub pinned, origin not on the owner's list" "project:pub is not reviewed on origin's default branch: " \
    go --row "$ROW#P" project:pub "dest=$W"
  owner_mode trust example.invalid/acme/app
  eq "$(bt "$W" go --row "$ROW#P" project:pub "dest=$W")" 0 "[N6] …origin on the owner's list, its bytes the blob of origin's main: rc 0"
  printf '# edited here\n' >> "$W/.vibemaestro/batons/pub.sh"; keep "$key" 000002
  r8 "[N6] project:pub edited here, its new bytes pinned, origin listed" \
    "project:pub is not reviewed on origin's default branch: these bytes are not the blob at .vibemaestro/batons/pub.sh on origin main" \
    go --row "$ROW#P" project:pub "dest=$W"
  printf '# edited again\n' >> "$W/.vibemaestro/batons/pub.sh"
  eq "$(capped bt "$W" go --row "$ROW#P" project:pub "dest=$W")" 3 "[N6] …edited again, these bytes neither pinned nor reviewed: rc 3, as plain go"
  has "$(out)" "project:pub: no keep record pins these bytes on this machine" "[N6] …named"
  git_ -C "$W" checkout -q -- .vibemaestro/batons/pub.sh
  r8 "[N6] Q9 (c): project:sec (Stops: secrets), reviewed, marked" "row P marks the run of project:sec (signs again)" \
    go --row "$ROW#P" project:sec "dest=$W"
  unmark
  r8 "[N6] Q9 (c): project:sec under a record that holds its touch unmarked" \
    "project:sec: a secrets run of a baton outside the kit batons a plan covers" go --row "$ROW#P" project:sec "dest=$W"
  bt "$W" grant revoke "$GID" >/dev/null; approve   # the forged record ends first: the next cases read one approval
  pmd "dropped: not needed" > "$W/$ROW"; commit drop
  r8 "[N7] row X dropped at the default branch's tip" "row X is dropped at the default branch's tip (not needed)" \
    go --row "$ROW#X" kit:plan-note "$W/x1" hi
  pmd "dropped: not needed" "y, now wider" "merged" > "$W/$ROW"
  printf '| Z9 | a new row | none | — |\n\n## Decisions\n\n- the owner: go on.\n' >> "$W/$ROW"; commit cells
  r8 "[N8] a cell of row Y changed at the tip" "the plan changed since the owner signed it (row Y's cells, at the default branch's tip): sign it again" \
    go --row "$ROW#Y" kit:plan-note "$W/y1" hi
  eq "$(bt "$W" go --row "$ROW#V" kit:vault-put-text "$W/v1" hi)" 0 \
    "[N8] control: row V's Link cell, another row's cell, a new row and a Decisions line changed: V still covered, rc 0"
  printf '# Intent\n\nThe owner, verbatim: run the plan, now twice.\n' > "$W/kb/intent/i.md"; commit intent
  r8 "[N9] the intent changed at the tip" "the plan changed since the owner signed it (its intent kb/intent/i.md, at the default branch's tip): sign it again" \
    go --row "$ROW#V" kit:vault-put-text "$W/v2" hi
  printf '# Intent\n\nThe owner, verbatim: run the plan.\n' > "$W/kb/intent/i.md"; commit intent-back
  eq "$(bt "$W" go --row "$ROW#V" kit:vault-put-text "$W/v2" hi)" 0 "[N9] control: the intent's bytes as signed again: rc 0"
  printf '# Spec\n\n## Acceptance criteria\n\n1. `bash tests/t.sh` gives 0 fail.\n2. a new criterion.\n' > "$W/kb/specs/s.md"; commit spec
  r8 "[N9] the spec changed at the tip" "the plan changed since the owner signed it (its spec kb/specs/s.md, at the default branch's tip): sign it again" \
    go --row "$ROW#V" kit:vault-put-text "$W/v3" hi
  BT_ENV=()
  world manual; approve
  eq "$(capped bt "$W" go kit:plan-free "$W/m0" hi)" 8 "[N10] control: mode manual, plain go of kit:plan-free (Stops: none): rc 8"
  eq "$(bt "$W" go --row "$ROW#F" kit:plan-free "$W/m1" hi)" 0 "[N10] …go --row F kit:plan-free, declared Stops: none: rc 0"
  BT_ENV=()
}

fam_life() {  # [L] an approval expired, revoked or signed from another directory covers nothing
  local W2 g1
  world; approve 30; g1=$GID
  eq "$(bt "$W" go --row "$ROW#V" kit:vault-put-text "$W/l0" hi)" 0 "[L] control: within its life, rc 0"
  until [ "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \> "$(jf "$(bdir)/grants/$g1.json" expires)" ]; do sleep 1; done
  r8 "[L1] the approval expired" "no approval in force signed from this directory holds row V of kb/plans/p.md; grant $g1 expired at" go --row "$ROW#V" kit:vault-put-text "$W/l1" hi
  approve; eq "$(bt "$W" grant revoke "$GID")" 0 "[L2] a new approval, revoked: rc 0"
  r8 "[L2] the approval revoked" "no approval in force signed from this directory holds row V of kb/plans/p.md; grant " \
    go --row "$ROW#V" kit:vault-put-text "$W/l2" hi
  has "$(out)" "; grant $GID was revoked" "[L2] …the revoked one named, beside the expired one"
  approve; W2=$(fresh); W2=$(cd "$W2" && pwd -P); git_ init -q -b main "$W2"
  eq "$(capped bt "$W2" go --row "acme/app:$ROW#V" kit:vault-put-text "$W2/l3" hi)" 8 "[L3] in force, run from another directory: rc 8"
  has "$(out)" "approval $GID was signed from $W, not from $W2" "[L3] …named"
  [ ! -e "$W2/l3" ] && ok "[L3] …nothing written" || bad "[L3] …nothing written"
  BT_ENV=()
}

fam_usage() {  # [U] what go --row never runs, and its spellings: exit 64 before anything is read or run
  local B="go --row runs a kit: or project: baton that a row declares, never a user: baton, a session file or a kind:"
  world; approve
  printf '#!/usr/bin/env bash\n' > "$W/s.sh"
  r64 "[U1] a user: baton" "$B" go --row "$ROW#V" user:x
  r64 "[U1] a session file" "$B" go --row "$ROW#V" "$W/s.sh"
  r64 "[U1] a kind:" "$B" go --row "$ROW#V" kind:install-file a b
  r64 "[U1] a script from stdin" "$B" go --row "$ROW#V" -
  BT_ENV+=(VIBEMAESTRO_ROLE=worker)
  r64 "[U2] a sandbox session" "baton: go --row in a sandbox session: a plan's runs are the coordinator's, on the owner's machine" go --row "$ROW#V" kit:vault-put-text "$W/u2" hi
  BT_ENV=("${BT_ENV[@]:0:2}")
  r64 "[U3] a plan line with no row" "go --row takes a plan line [<owner/repo>:]kb/plans/<file>.md#<row>" go --row "$ROW" kit:vault-put-text "$W/u3" hi
  r64 "[U3] a plan line outside kb/plans" "go --row takes a plan line" go --row "docs/p.md#V" kit:vault-put-text "$W/u3" hi
  r64 "[U3] --row=<line>" "go --row takes a plan line" go "--row=$ROW#V" kit:vault-put-text "$W/u3" hi
  r64 "[U3] --row and nothing after it" "go --row takes a plan line" go --row
  r64 "[U4] --row then --by" "--row goes first and alone (then --reuse); never with --by or --queue" go --row "$ROW#V" --by coordinator-auto kit:vault-put-text "$W/u4" hi
  r64 "[U4] --by then --row" "--row goes first and alone (then --reuse); never with --by or --queue" go --by coordinator-auto --row "$ROW#V" kit:vault-put-text "$W/u4" hi
  r64 "[U4] --queue then --row" "--row goes first and alone (then --reuse); never with --by or --queue" go --queue --row "$ROW#V" kit:vault-put-text "$W/u4" hi
  [ ! -e "$W/u2" ] && [ ! -e "$W/u3" ] && [ ! -e "$W/u4" ] && ok "[U] …nothing written" || bad "[U] …nothing written"
  BT_ENV=()
}

fam_main() {  # [M] only the call the main session typed alone in a Bash call, as the hook saw it, runs under a row
  local n why="go --row: not covered by the owner's plan approval: the main session did not type this very call itself" G
  world; approve; n=$(starts); G=(go --row "$ROW#V" kit:vault-put-text "$W/a1" hi)
  eq "$(BATON_ASK_AGENT=agent-1 capped bt "$W" "${G[@]}")" 8 "[M1] a subagent's go --row (the hook input names it): rc 8"
  has "$(out)" "$why" "[M1] …named"
  typed "$S" "$W" "$ST" "$SID" "${G[@]}"
  eq "$(BATON_ASK_AGENT=agent-1 capped bt "$W" "${G[@]}")" 8 "[M2] the main session typed those words, a subagent then calls them: rc 8"
  has "$(out)" "$why" "[M2] …named"
  guard_cmd "$S" "$W" "$ST" "$SID" "cd $W && python3 $S/scripts/baton.py go --row $ROW#V kit:vault-put-text $W/a1 hi" >/dev/null
  eq "$(capped bt_raw "$W" "${G[@]}")" 8 "[M3] the call behind a cd in its Bash call: rc 8"
  has "$(out)" "$why" "[M3] …named"
  guard_cmd "$S" "$W" "$ST" "$SID" "bash run-it.sh" >/dev/null
  eq "$(capped bt_raw "$W" "${G[@]}")" 8 "[M4] the call run by a script, which the hook never saw: rc 8"
  has "$(out)" "$why" "[M4] …named"
  typed "$S" "$W" "$ST" "$SID" "${G[@]}"; guard_cmd "$S" "$W" "$ST" "$SID" "bash later.sh" >/dev/null
  eq "$(capped bt_raw "$W" "${G[@]}")" 8 "[M7] the words the main session typed, run after its next Bash call: rc 8"
  has "$(out)" "$why" "[M7] …named"
  guard_cmd "$S" "$W" "$ST" "$SID" "python3 $S/scripts/baton.py go --row $ROW#V kit:vault-put-text \$F hi" >/dev/null
  eq "$(capped bt_raw "$W" "${G[@]}")" 8 "[M8] a variable in the words the hook saw: rc 8"
  has "$(out)" "$why" "[M8] …named"
  eq "$(starts)/$(uses)" "$n/0" "[M] …nothing started and no use taken by any of the six"
  [ ! -e "$W/a1" ] && ok "[M] …nothing written" || bad "[M] …nothing written"
  eq "$(bt "$W" "${G[@]}")" 0 "[M5] the main session's own call, alone in its Bash call: rc 0"
  has "$(out)" " — plan:$GID/V/1" "[M5] …under plan:<approval>/V/1"
  # kit:plan-note whose script makes a go --row call of its own, one row V covers: new bytes of the fixture kit, an input, not a break
  printf '#!/bin/sh\nexec python3 "%s/scripts/baton.py" "$@"\n' "$S" > "$W/launcher"; chmod +x "$W/launcher"
  python3 - "$D/batons/plan-note.sh" "$W/launcher" "$ROW#V" <<'PY'
import sys
p, launcher, row = sys.argv[1:]
t = open(p).read()
assert t.count("put_text() { ") == 1
open(p, "w").write(t.replace("put_text() { ", "put_text() { '%s' go --row '%s' kit:vault-put-text \"$DEST.in\" hi > \"$DEST.log\" 2>&1 || true; " % (launcher, row)))
PY
  eq "$(bt "$W" go --row "$ROW#X" kit:plan-note "$W/n1" hi)" 0 "[M9] a baton whose script calls go --row itself, baton.py by its absolute path, typed by the main session: rc 0"
  eq "$([ -e "$W/n1" ] && echo yes)/$([ -e "$W/n1.in" ] && echo yes)" "yes/" "[M9] …it ran, and the call inside its script did not: only the call typed is served"
  has "$(cat "$W/n1.log")" "$why" "[M9] …the inner call's card says why"
  BT_ENV+=(VIBEMAESTRO_ROLE=worker)
  eq "$(bt_raw "$W" go kit:plan-free "$W/s1" hi)" 0 "[M6] a sandbox session's plain go of a Stops: none baton, with no record of the hook: rc 0"
  eq "$(cat "$W/s1" 2>/dev/null)" hi "[M6] …it wrote its file"
  BT_ENV=("${BT_ENV[@]:0:2}")
}

fam_window() {  # [W] a window of the brain signs nothing: what it says is the case's input (window_says)
  local WB a seal G rec
  world; WB="$C/brain"; window_brain "$WB"; window_says "$WB" "$SID" "publish kit:plan-note"; G=(kit:plan-note "$W/w1" hi)
  typed "$S" "$W" "$ST" "$SID" go "${G[@]}"
  eq "$(capped bt_raw "$W" go "${G[@]}")" 8 "[W1] go with no brain, the control: rc 8"; a=$(sed '/^detail: /d' "$BT_OUT")
  reg "$D" "$WB"
  typed "$S" "$W" "$ST" "$SID" go "${G[@]}"
  eq "$(capped bt_raw "$W" go "${G[@]}")" 8 "[W1] go of a Stops: publish baton, a live window lowering publish and naming it: rc 8"
  eq "$(sed '/^detail: /d' "$BT_OUT")" "$a" "[W1] …the same card, word for word (the detail path aside)"
  G=(kit:plan-note "$W/w2" hi)
  # a signature an older kit made under that window: the owner's record of this very call, rewritten as that kit wrote its own
  bt "$W" rehearse "${G[@]}" >/dev/null; seal=$(sed -n 's/^seal \([0-9a-f.]*\) .*/\1/p' "$BT_OUT")
  owner_asked "$S" "$W" "$ST" "$SID" --by owner --seal "$seal" "${G[@]}" >/dev/null
  eq "$(bt "$W" sign --by owner --seal "$seal" "${G[@]}")" 0 "[W2] instrument: a signature of this call"
  rec=$(ls "$(bdir)/signatures/"*.json)
  python3 - "$rec" "$WB/windows.json" <<'PY'   # the older kit's record: an input, not a break
import json, sys
r, w = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))["windows"][0]
r.pop("dialog")
r.update(v=1, signed_by="coordinator-auto", window={k: w[k] for k in ("id", "created", "expires", "lowers", "excludes")})
json.dump(r, open(sys.argv[1], "w"))
PY
  typed "$S" "$W" "$ST" "$SID" run "${G[@]}"
  eq "$(capped bt_raw "$W" run "${G[@]}")" 3 "[W2] run of a coordinator-auto signature made under the window: rc 3"
  has "$(out)" "signed by coordinator-auto, but " "[W2] …the signer named"
  eq "$([ -e "$W/w1" ] || [ -e "$W/w2" ] && echo written || echo nothing)/$(starts)" "nothing/0" "[W] …nothing ran in any of them"
  approve
  eq "$(bt "$W" go --row "$ROW#X" "${G[@]}")" 0 "[W3] the same call under a row of an approved plan, the window live: rc 0"
  has "$(out)" " — plan:$GID/X/1" "[W3] …signed by the plan"
  BT_ENV=()
}

# race — two go --row at once for the last run of row L (kit:plan-slow: each phase sleeps 2 s, so both match before either
# takes the use); their exit codes, sorted
race() {
  local i=0
  ( BT_OUT="$TMP/race1.out"; bt "$W" go --row "$ROW#L" kit:plan-slow "$W/r1" hi > "$TMP/race1.rc" ) &
  # the hook of the session's next Bash call voids the first call's record: the second starts once the first has matched (its
  # rehearse phase runs, 2 s)
  while [ $i -lt 150 ] && ! ps -eo args= | grep -q 'baton-[^ ]*/plan-slow\.sh'; do sleep 0.1; i=$((i+1)); done
  ( BT_OUT="$TMP/race2.out"; bt "$W" go --row "$ROW#L" kit:plan-slow "$W/r2" hi > "$TMP/race2.rc" ) &
  wait
  sort "$TMP/race1.rc" "$TMP/race2.rc" | tr '\n' ' '
}
# swap_in_rehearse — once a phase of kit:plan-slow runs (go's rehearse, after go read the bytes), a line appended to its file
swap_in_rehearse() {
  local i=0
  while [ $i -lt 150 ] && ! ps -eo args= | grep -q 'baton-[^ ]*/plan-slow\.sh'; do sleep 0.1; i=$((i+1)); done
  printf '# swapped\n' >> "$D/batons/plan-slow.sh"
}
fam_race() {  # [C] what goes on between go's match and its run phase
  local rcs n
  world; approve
  rcs=$(capped race)
  case "$rcs" in "0 3 "|"0 8 ") ok "[C1] two go --row at once for row L's one run: one runs, the other is refused ($rcs)";;
    *) bad "[C1] two go --row at once for row L's one run: one runs, the other is refused (rcs $rcs)";; esac
  eq "$(ls "$W"/r1 "$W"/r2 2>/dev/null | grep -c .)" 1 "[C1] …exactly one wrote its file"
  eq "$(awk -F'\t' '$2 == "touches" && $10 == "used" && $3 == "kit:plan-slow"' "$(bdir)/log.tsv" | grep -c .)" 1 "[C1] …one use taken in the log"
  n=$(uses)
  swap_in_rehearse &
  eq "$(capped bt "$W" go --row "$ROW#M" kit:plan-slow "$W/m1" hi)" 3 "[C2] the baton's file changed after go matched it, before its run phase: refused, rc 3"
  wait
  has "$(out)" "run refused, nothing ran: the signature record does not match the script" "[C2] …named"
  [ ! -e "$W/m1" ] && ok "[C2] …nothing written" || bad "[C2] …nothing written"
  eq "$(uses)" "$n" "[C2] …no use taken"
  eq "$(bt "$W" go --row "$ROW#M" kit:plan-slow "$W/m2" hi)" 0 "[C2] …the same call again, the file now as read: rc 0"
  has "$(out)" " — plan:$GID/M/1" "[C2] …use 1 of row M: the refused call spent none"
  BT_ENV=()
}

fam_digest() {  # [D] log --digest --full by plan: each act under its approval, each row's runs left, the owner's signatures by kind
  local seal g1
  world; approve; g1=$GID
  bt "$W" go --row "$ROW#V" kit:vault-put-text "$W/d1" hi >/dev/null
  bt "$W" go --row "$ROW#V" kit:vault-put-text "$W/d2" hi >/dev/null
  bt "$W" go --row "$ROW#V" kit:script-run "$W/d3" hi >/dev/null
  bt "$W" go --by coordinator-auto kit:plan-free "$W/d4" hi >/dev/null
  # the owner's own per-run signature, through the dialog
  bt "$W" rehearse kit:plan-note "$W/d5" hi >/dev/null; seal=$(sed -n 's/^seal \([0-9a-f.]*\) .*/\1/p' "$BT_OUT")
  owner_asked "$S" "$W" "$ST" "$SID" --by owner --seal "$seal" kit:plan-note "$W/d5" hi >/dev/null
  eq "$(bt "$W" sign --by owner --seal "$seal" kit:plan-note "$W/d5" hi)" 0 "[D] the owner signs one run of kit:plan-note: rc 0"
  # a queued item signed by the owner and a merge under the approval: log lines as they write them, inputs of the reader
  printf '%s\tqueue\tx.sh\t-\t-\t-\t-\towner\t-\tsigned\t-\tq1\t-\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$(bdir)/log.tsv"
  printf '%s\ttouches\tkit:merge-pr\t-\t-\t["acme/app change 7 head 1234567"]\t-\tapproval:%s\t-\tused\t-\tacme/app:kb/plans/p.md@%s#v\t-\n' \
    "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$g1" "$AC" >> "$(bdir)/log.tsv"
  eq "$(bt "$W" log --digest --full --plan "$g1")" 0 "[D1] log --digest --full --plan <id>: rc 0"
  has "$(out)" "approval $g1: in force until " "[D1] …the approval, in force"
  has "$(out)" "  row V of acme/app kb/plans/p.md @ ${AC:0:12}: 1 of 1 PR(s) merged; run kit:vault-put-text 2 of 3 used; run kit:script-run 1 of 1 used" \
    "[D1] …row V: its PRs and each run touch's uses"
  has "$(out)" "  row K of acme/app kb/plans/p.md @ ${AC:0:12}: 0 of 1 PR(s) merged; run kit:vault-kv-copy (signs again)" "[D1] …row K: its run signs again"
  eq "$(grep -c "	plan:$g1/V/[12]	ok	-\$" "$BT_OUT")/$(grep -c "	plan:$g1/V/1	ok	-\$" "$BT_OUT")" "3/2" \
    "[D1] …its three runs, each with its signer plan:<id>/V/<n>, ok, not undone"
  has "$(out)" "	kit:merge-pr	approval:$g1	touches acme/app:kb/plans/p.md@$AC#v	-	acme/app change 7 head 1234567" \
    "[D1] …the merge under it, with the row it used and its pull request"
  hasnt "$(out)" "plan-free.sh	coordinator-auto" "[D1] …a run not under the approval is not in its digest"
  has "$(out)" "owner signatures in the window, any act: plan dialogs 1, per-run 1 (merges through kit:merge-pr 0), queued 1" "[D1] …the owner's signatures by kind"
  eq "$(bt "$W" log --digest --full)" 0 "[D2] log --digest --full: rc 0"
  has "$(out)" "plan-free.sh	coordinator-auto	ok	-" "[D2] …a run outside any plan, at the top"
  eq "$(grep -c "	plan:$g1/" "$BT_OUT")" 3 "[D2] …the plan's runs once each, under their approval"
  has "$(out)" "signers: approval 1, coordinator-auto 1, plan 3" "[D2] …a count per signer kind"
  has "$(out)" "approval $g1: in force until " "[D2] …the approval's section"
  has "$(out)" "owner signatures in the window, any act: plan dialogs 1, per-run 1 (merges through kit:merge-pr 0), queued 1" "[D2] …the owner's signatures by kind"
  eq "$(capped bt "$W" log --digest --full --plan 0123456789abcdef)" 66 "[D3] --plan of no approval: rc 66"
  eq "$(capped bt "$W" log --digest --full --plan xyz)" 64 "[D3] --plan with a malformed id: rc 64"
  has "$(out)" "usage: baton.py log --digest [--since <N>h|<N>d|YYYY-MM-DDTHH:MM:SSZ] [--plan <id>]" "[D3] …the usage line"
  BT_ENV=()
}

CROW=kb/plans/c.md
# cworld [mode] — a fresh world with c.md on W's main (its frontmatter `focus: P8`), the fake gh serving W as acme/app and acme/plans
cworld() {
  world "${1:-auto}"
  cat > "$W/$CROW" <<'EOF'
---
focus: P8
---

# Plan C

Intent: kb/intent/i.md · Spec: kb/specs/s.md

## Rows

| Row | Must be true | Trust touches | Link |
|---|---|---|---|
| V | v | run kit:vault-put-text path=secret/app Stops: secrets runs: 2; run kit:plan-note Stops: publish | — |
| K | k | run kit:vault-kv-copy Stops: secrets | — |
| F | f | run kit:plan-wipe Stops: irreversible-delete (signs again) | — |
| D | d | run kit:plan-note Stops: publish | dropped: not needed |
| G | g | run kit:plan-free Stops: irreversible-delete | — |
| L | l | run kit:script-run-upload repo=github.com/acme/ops script=bin/s.sh Stops: secrets runs: 2 | — |
EOF
  commit "a plan of focus P8"
  printf '{"repo": "acme/app", "git": {"acme/app": "%s", "acme/plans": "%s"}, "api": {}}\n' "$W" "$W" > "$W.fx.json"
}
NOAP="no approval in force signed from this directory holds row"

fam_charter() {  # [row-charter-gone] a charter an older kit left covers no run
  local T=row-charter-gone f0=$FAIL
  cworld; charter_left "$S" "$ST" "$W" >/dev/null
  r8 "[$T] a run row V declares, a charter for P8 left in force by an older kit, no approval" "$NOAP V of acme/app kb/plans/c.md" \
    go --row "acme/app:$CROW#V" kit:vault-put-text "$W/v1" hi
  hasnt "$(out)" "charter" "[$T] …no charter read"
  BT_ENV=()
  [ "$FAIL" = "$f0" ] && echo "[$T] ok" || echo "[$T] FAIL"
}

fam_holds() {  # [H] log --digest --full lists each approval's hold lines from holds.tsv, a file the passphrase holder writes (never a value)
  local g1 g2 h t=$'\t' T1=2026-11-09T10:0
  world; approve; g1=$GID; approve 3600; g2=$GID
  ne "$g1" "$g2" "[digest-holds] control: two approvals in force"
  h="$ST/vibemaestro/holder/holds.tsv"; mkdir -p "$(dirname "$h")"
  mkdir "$ST/vibemaestro/empty"                      # a sibling directory with no holds.tsv is not a second log
  printf '%s\n' "${T1}1:30Z${t}approval-$g1${t}AAAA1111${t}serve${t}run-in-state" > "$(bdir)/holds.tsv"   # inside the baton state: not beside it
  { printf '%s\n' "${T1}0:00Z${t}approval-$g1${t}AAAA1111${t}open${t}until 2026-11-10T10:00:00Z"
    printf '%s\n' "${T1}1:00Z${t}approval-$g1${t}AAAA1111${t}serve${t}20261109T100100Z-4242"
    printf '%s\n' "${T1}2:00Z${t}approval-$g2${t}BBBB2222${t}serve${t}20261109T100200Z-4343"
    printf '%s\n' "${T1}3:00Z${t}approval-$g1${t}AAAA1111${t}close${t}20261109T100300Z-4444"
    printf '%s\n' "${T1}4:00Z${t}approval-$g1${t}AAAA1111${t}refuse${t}pid 4545 runs below the script of a run step (pid 4444)"
    printf '%s\n' "${T1}5:00Z${t}approval-$g1${t}AAAA1111${t}end${t}the deadline"
    printf '%s\n' "${T1}6:00Z${t}approval-$g1${t}AAAA1111${t}take${t}hunter2"
    printf '%s\n' "${T1}7:00Z${t}approval-$g1${t}AAAA1111${t}serve${t}run-9${t}hunter3"
    printf 'half a line\n'; } > "$h"
  eq "$(bt "$W" log --digest --full --plan "$g1" --since 9999d)" 0 "[digest-holds] approval 1: rc 0"
  has "$(out)" "  hold${t}${T1}0:00Z${t}open${t}until 2026-11-10T10:00:00Z" "[digest-holds] …its hold's open line"
  hasnt "$(out)" "run-in-state" "[digest-holds] …a holds.tsv inside the baton state directory is not read"
  has "$(out)" "  hold${t}${T1}1:00Z${t}serve${t}20261109T100100Z-4242" "[digest-holds] …the run it served"
  has "$(out)" "  hold${t}${T1}3:00Z${t}close${t}20261109T100300Z-4444" "[digest-holds] …a closed run"
  has "$(out)" "  hold${t}${T1}4:00Z${t}refuse${t}pid 4545 runs below the script of a run step (pid 4444)" "[digest-holds] …a refusal"
  has "$(out)" "  hold${t}${T1}5:00Z${t}end${t}the deadline" "[digest-holds] …its end line"
  hasnt "$(out)" "4343" "[digest-holds] …a serve of approval 2 is not under approval 1"
  hasnt "$(out)" "AAAA1111" "[digest-holds] …the key's fingerprint is not printed"
  hasnt "$(out)" "hunter" "[digest-holds] …a line with an unknown event or an extra column is not printed"
  has "$(out)" "passphrase holds: 3 line(s) of holds.tsv unreadable, not listed" "[digest-holds] …the broken lines counted in one line"
  eq "$(bt "$W" log --digest --full --plan "$g2" --since 9999d)" 0 "[digest-holds] approval 2: rc 0"
  has "$(out)" "  hold${t}${T1}2:00Z${t}serve${t}20261109T100200Z-4343" "[digest-holds] …its own serve"
  hasnt "$(out)" "4242" "[digest-holds] …nothing of approval 1"
  eq "$(bt "$W" log --digest --full --since 9999d)" 0 "[digest-holds] every approval: rc 0"
  eq "$(grep -c "^  hold${t}" "$BT_OUT")" 6 "[digest-holds] …the six hold lines of the two approvals, once each"
  eq "$(bt "$W" log --digest --full --plan "$g1" --since 2026-11-09T11:00:00Z)" 0 "[digest-holds] a window that starts after all of them: rc 0"
  hasnt "$(out)" "  hold${t}" "[digest-holds] …no hold line outside the window"
  eq "$(bt "$W" log --digest --full --plan "$g1" --since 2026-11-09T10:03:30Z)" 0 "[digest-holds] a window that cuts the file in two: rc 0"
  has "$(out)" "  hold${t}${T1}4:00Z${t}refuse${t}" "[digest-holds] …a line after its start is listed"
  hasnt "$(out)" "  hold${t}${T1}1:00Z${t}serve${t}" "[digest-holds] …a line before its start is not"
  # a second file: an approval that ended (no act in the window, not in force), CRLF, a time that is not one, a long detail, an escape
  { printf '%s\n' "${T1}9:00Z${t}approval-0123456789abcdef${t}CCCC3333${t}end${t}the deadline"
    printf '%s\r\n' "${T1}8:00Z${t}approval-$g2${t}BBBB2222${t}end${t}the deadline"
    printf '%s\n' "not-a-time-hunter4${t}approval-$g2${t}BBBB2222${t}serve${t}run-1"
    printf '%s\n' "${T1}5:30Z${t}approval-$g2${t}-${t}unclosed${t}$(printf '%0300d' 0 | tr 0 a)"
    printf '%s\n' "${T1}5:40Z${t}approval-$g2${t}BBBB2222${t}refuse${t}$(printf 'pid 1\033[31m red')"; } > "$h"
  eq "$(bt "$W" log --digest --full --since 9999d)" 0 "[digest-holds] a second file: rc 0"
  has "$(out)" "  hold${t}${T1}9:00Z${t}end${t}the deadline" "[digest-holds] …the end line of an approval that is not in force, with no act in the window"
  has "$(out)" "approval 0123456789abcdef: absent" "[digest-holds] …under its own approval line"
  has "$(out)" "  hold${t}${T1}8:00Z${t}end${t}the deadline
" "[digest-holds] …a CRLF line without its carriage return"
  has "$(out)" "  hold${t}-${t}serve${t}run-1" "[digest-holds] …a time that is not one shown as -"
  hasnt "$(out)" "hunter4" "[digest-holds] …and not printed"
  eq "$(awk -F"$t" '$3 == "unclosed" { print $1 "/" length($4) }' "$BT_OUT")" "  hold/200" "[digest-holds] …an unclosed line, its 300-character detail cut to 200"
  has "$(out)" "pid 1\\u{1b}[31m red" "[digest-holds] …an escape in a detail written as \\u{1b}"
  rm "$h"
  eq "$(bt "$W" log --digest --full --plan "$g1")" 0 "[digest-holds] no holds.tsv: rc 0"
  eq "$(grep -c "passphrase holds:" "$BT_OUT")/$(grep -c "^passphrase holds: no holds.tsv to read (absent or unreadable)\$" "$BT_OUT")" "1/1" \
    "[digest-holds] …one line says so"
  mkdir "$h"
  eq "$(bt "$W" log --digest --full --plan "$g1")" 0 "[digest-holds] holds.tsv a directory: rc 0"
  has "$(out)" "passphrase holds: no holds.tsv to read (absent or unreadable)" "[digest-holds] …the same one line"
  rm -r "$ST/vibemaestro/holder" "$ST/vibemaestro/empty" "$(bdir)/holds.tsv"   # no directory beside the baton state holds a log at all
  eq "$(bt "$W" log --digest --full --plan "$g1")" 0 "[digest-holds] no directory beside the baton state: rc 0"
  eq "$(grep -c "passphrase holds:" "$BT_OUT")/$(grep -c "^passphrase holds: no holds.tsv to read (absent or unreadable)\$" "$BT_OUT")" "1/1" \
    "[digest-holds] …one line says so"
  mkdir "$ST/vibemaestro/holder" "$ST/vibemaestro/other"   # two directories each hold one: neither is read
  printf '%s\n' "${T1}1:00Z${t}approval-$g1${t}AAAA1111${t}serve${t}run-in-holder" > "$ST/vibemaestro/holder/holds.tsv"
  printf '%s\n' "${T1}2:00Z${t}approval-$g1${t}BBBB2222${t}serve${t}run-in-other" > "$ST/vibemaestro/other/holds.tsv"
  eq "$(bt "$W" log --digest --full --plan "$g1")" 0 "[digest-holds] two directories beside the baton state each hold a holds.tsv: rc 0"
  eq "$(grep -c "passphrase holds:" "$BT_OUT")/$(grep -c "^passphrase holds: 2 holds.tsv files beside the baton state, none read\$" "$BT_OUT")" "1/1" \
    "[digest-holds] …one line says so"
  hasnt "$(out)" "run-in-" "[digest-holds] …neither file's lines are listed"
  hasnt "$(out)" "  hold${t}" "[digest-holds] …no hold line at all"
  rm -r "$ST/vibemaestro/other"; ln -s holder "$ST/vibemaestro/alias"   # a link to the holder's directory: one file, read once
  eq "$(bt "$W" log --digest --full --plan "$g1" --since 9999d)" 0 "[digest-holds] a link beside the baton state to the holder's directory: rc 0"
  has "$(out)" "  hold${t}${T1}1:00Z${t}serve${t}run-in-holder" "[digest-holds] …the one file is read, once"
  rm "$ST/vibemaestro/alias"; ln -s "$(bdir)" "$ST/vibemaestro/alias"   # a link to the baton state: its holds.tsv is not beside it
  printf '%s\n' "${T1}1:30Z${t}approval-$g1${t}AAAA1111${t}serve${t}run-in-state" > "$(bdir)/holds.tsv"
  eq "$(bt "$W" log --digest --full --plan "$g1" --since 9999d)" 0 "[digest-holds] a link beside the baton state to the baton state: rc 0"
  has "$(out)" "  hold${t}${T1}1:00Z${t}serve${t}run-in-holder" "[digest-holds] …the holder's file is read"
  hasnt "$(out)" "run-in-state" "[digest-holds] …the baton state's own holds.tsv is not"
  rm "$ST/vibemaestro/alias"
  # the baton state's holds.tsv a link to a file outside it: still the state's, not beside it; the holder's file is read
  mv "$(bdir)/holds.tsv" "$ST/outside.tsv"; ln -s "$ST/outside.tsv" "$(bdir)/holds.tsv"
  eq "$(bt "$W" log --digest --full --plan "$g1" --since 9999d)" 0 "[digest-holds] the baton state's holds.tsv a link to a file outside: rc 0"
  has "$(out)" "  hold${t}${T1}1:00Z${t}serve${t}run-in-holder" "[digest-holds] …the holder's file is read"
  hasnt "$(out)" "run-in-state" "[digest-holds] …the linked file in the state is not"
  # the holder's holds.tsv a link to a file in the baton state: the holder's directory is beside it, so its log is read
  rm "$(bdir)/holds.tsv" "$ST/vibemaestro/holder/holds.tsv"; mv "$ST/outside.tsv" "$(bdir)/kept.tsv"
  ln -s "$(bdir)/kept.tsv" "$ST/vibemaestro/holder/holds.tsv"
  eq "$(bt "$W" log --digest --full --plan "$g1" --since 9999d)" 0 "[digest-holds] the holder's holds.tsv a link into the baton state: rc 0"
  has "$(out)" "  hold${t}${T1}1:30Z${t}serve${t}run-in-state" "[digest-holds] …the log it links to is read, as the holder's"
  rm "$ST/vibemaestro/holder/holds.tsv" "$(bdir)/kept.tsv"
  BT_ENV=()
}

# repo2 <dir> <owner/name> — a checkout at <dir> of another repository served as <owner/name>, holding project:pub's bytes as W
# holds them and project:free (Stops: none), committed and pushed to its origin's main (origin then a network URL the owner trusts)
repo2() {
  local O
  git_ init -q -b main "$1"; mkdir -p "$1/.vibemaestro/batons"; cp "$W/.vibemaestro/batons/pub.sh" "$1/.vibemaestro/batons/"
  pbaton "$1/.vibemaestro/batons/free.sh" none
  git_ -C "$1" add -A >/dev/null; git_ -C "$1" commit -q -m pub
  O="$(fresh)/origin.git"; git_ init -q --bare -b main "$O"; git_ -C "$1" remote add origin "$O"
  git_ -C "$1" push -q origin main 2>/dev/null; git_ -C "$1" fetch -q origin; git_ -C "$1" remote set-head origin main >/dev/null
  git_ -C "$1" remote set-url origin "https://example.invalid/$2.git"
  owner_mode trust "example.invalid/$2"
}

fam_checkout() {  # [K] a plan signed from a coordinator directory outside the repository: --checkout names the row's repository
  local CD W2 W0 g2 n
  world; owner_mode trust example.invalid/acme/app
  W2=$(fresh); W2=$(cd "$W2" && pwd -P); repo2 "$W2" acme/other
  W0=$W; W=$W2; approve; W=$W0; g2=$GID   # an approval of acme/app's plan, signed in a checkout of acme/other
  eq "$RC" 0 "[K0] the owner signs acme/app's plan from a checkout of acme/other: rc 0"
  AT=$W2 r8 "[K1] no --checkout: project:pub of acme/other under acme/app's row" \
    "project:pub is a baton of example.invalid/acme/other, not of the row's repository acme/app" \
    go --row "acme/app:$ROW#P" project:pub "dest=$W2"
  [ ! -e "$W2/x" ] && ok "[K1] …nothing written" || bad "[K1] …nothing written"
  bt "$W" grant revoke "$g2" >/dev/null
  CD=$(fresh); CD=$(cd "$CD" && pwd -P); mkdir "$CD/.vibemaestro"
  W=$CD; approve; W=$W0                   # the coordinator's directory: not a repository, its own .vibemaestro/
  eq "$RC" 0 "[K2] the owner signs the plan from a coordinator directory: rc 0"
  AT=$CD r8 "[K3] --checkout of another repository (acme/other, its origin trusted, the same bytes)" \
    "project:pub is a baton of example.invalid/acme/other, not of the row's repository acme/app" \
    go --row "acme/app:$ROW#P" --checkout "$W2" project:pub "dest=$CD"
  AT=$CD r8 "[K3] --checkout of acme/app under a row that declares no run of project:pub" "row N declares no run of project:pub" \
    go --row "acme/app:$ROW#N" --checkout "$W" project:pub "dest=$CD"
  has "$(out)" "the owner's dialog, from $W: " "[K3] …the card sends the owner's dialog to the checkout"
  has "$(out)" " go --reuse project:pub dest=$CD" "[K3] …with the call's own arguments"
  hasnt "$(out)" "on the owner's go:" "[K3] …and prints no sign line that would read project:pub from here"
  AT=$CD r8 "[K3] --checkout of a Stops: none baton plain go would sign (mode auto): the row still decides" \
    "row P declares no run of project:free" go --row "acme/app:$ROW#P" --checkout "$W2" project:free "dest=$CD"
  [ ! -e "$CD/x" ] && ok "[K3] …nothing written" || bad "[K3] …nothing written"
  r8 "[K3] called from the repository, not from the directory that signed" \
    "no approval in force signed from this directory holds row P of acme/app kb/plans/p.md; " \
    go --row "acme/app:$ROW#P" --checkout "$W" project:pub "dest=$W"
  has "$(out)" "approval $GID was signed from $CD, not from $W" "[K3] …the approval and the directory that signed it named"
  n=$(owner_acts)
  eq "$(bt "$CD" go --row "acme/app:$ROW#P" --checkout "$W" project:pub "dest=$CD")" 0 \
    "[K4] from the coordinator directory, --checkout of acme/app: project:pub runs, rc 0"
  has "$(out)" "— plan:$GID/P/1" "[K4] …signed by the row's approval"
  [ -e "$CD/x" ] && ok "[K4] …its write done" || bad "[K4] …its write done"
  eq "$(owner_acts)" "$n" "[K4] …no owner act"
  r64 "[K5] --checkout with no --row" "--checkout goes once, right after --row <plan line>" go --checkout "$W" project:pub "dest=$W"
  r64 "[K5] --checkout twice" "--checkout goes once, right after --row <plan line>" \
    go --row "$ROW#P" --checkout "$W" --checkout "$W" project:pub "dest=$W"
  r64 "[K5] --checkout with no directory" "--checkout takes a directory" go --row "$ROW#P" --checkout
  r64 "[K5] --checkout of a missing directory" "--checkout takes a directory" go --row "$ROW#P" --checkout "$W/nope" project:pub "dest=$W"
  r64 "[K5] --checkout of a file" "--checkout takes a directory" go --row "$ROW#P" --checkout "$W/kb/intent/i.md" project:pub "dest=$W"
  r64 "[K5] --checkout with a kit: baton" "go --row --checkout reads a project: baton from that checkout; kit:vault-put-text is not one" \
    go --row "$ROW#V" --checkout "$W" kit:vault-put-text "$W/k5" hi
  BT_ENV=()
}

FAMILIES="fam_run fam_target fam_boundary fam_never fam_refuse fam_life fam_usage fam_main fam_window fam_race fam_digest fam_holds fam_charter fam_checkout"
for f in ${ONLY:-$FAMILIES}; do echo "-- $f"; "$f"; done

echo "== nothing written outside the scratch tree =="
eq "$(tree_hash "$SRC_ROOT")" "$H0" "the repository tree is unchanged by the suite"
echo; summary
