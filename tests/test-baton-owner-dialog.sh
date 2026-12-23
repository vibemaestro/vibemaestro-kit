#!/bin/bash
# =============================================================================
# BatonRun: `sign --by owner` signs only after the owner's dialog (scripts/baton-guard.py, baton.py guard_owner / owner_proof)
# =============================================================================
# Run: bash tests/test-baton-owner-dialog.sh
#
# The plugin's PreToolUse Bash hook answers `ask` on a literal `sign --by owner` call and writes the record the sign needs; it
# denies where no owner answers the dialog. Each family runs on a copy of the real plugin (its baton isolated from the machine:
# baton_isolate). The hook is run as
# Claude Code runs it (the payload on stdin); the session is CLAUDE_CODE_SESSION_ID. No network, nothing outside the scratch tree.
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
# shellcheck source=fixtures/owner-hosts.sh
. "$HERE/fixtures/owner-hosts.sh"

PLUGIN="$SRC_ROOT/plugins/vibemaestro-sdlc"
TMP=$(mktemp -d); TMP=$(cd "$TMP" && pwd -P)
trap 'rm -rf "$TMP"' EXIT
clean_env "$TMP"
export PYTHONDONTWRITEBYTECODE=1
H0=$(tree_hash "$SRC_ROOT")
BT_OUT="$TMP/bt.out"; ST=""; BT_ENV=()

# bt <plugin> <dir> <session> <baton args...> — rc of baton from <dir> as <session> (plus BT_ENV); output in $BT_OUT. No guard.
bt() {
  local p=$1 d=$2 ses=$3; shift 3
  [ "${1:-}" = mode ] && [ $# -gt 1 ] && mode_asked "$p" "$d" "$ST" "$ses" "${@:2}" >/dev/null
  ( cd "$d" && cenv XDG_STATE_HOME="$ST" CLAUDE_CODE_SESSION_ID="$ses" ${BT_ENV[@]+"${BT_ENV[@]}"} python3 "$p/scripts/baton.py" "$@" ) \
    > "$BT_OUT" 2>&1; echo $?
}
# setup <plugin> — a fresh state and directory W holding act.sh (the template), its seal in SEAL, CMD the literal sign command
setup() {
  ST="$(fresh)/state"; W=$(fresh); BT_ENV=()
  cp "$SRC_ROOT/tests/fixtures/baton-positional.sh" "$W/act.sh"   # a positional baton (no Params): <file> <text>
  reseal "$1"
}
# reseal <plugin> — SEAL and CMD again under BT_ENV (a steering variable such as CLAUDE_CONFIG_DIR is part of the binding)
reseal() {
  SEAL=$( (cd "$W" && cenv XDG_STATE_HOME="$ST" ${BT_ENV[@]+"${BT_ENV[@]}"} python3 "$1/scripts/baton.py" rehearse act.sh "$W/out.txt" hello) 2>/dev/null \
          | sed -n 's/^seal \([^ ]*\) .*/\1/p')
  CMD="python3 $1/scripts/baton.py sign --by owner --seal $SEAL $W/act.sh $W/out.txt hello"
}
asked_n() { find "$ST/vibemaestro/baton/asked" -name '*.json' 2>/dev/null | grep -c .; }
sign() { bt "$1" "$W" "${2:-s-owner}" sign --by owner --seal "$SEAL" "$W/act.sh" "$W/out.txt" hello; }
signed_n() { find "$ST/vibemaestro/baton/signatures" -name '*.json' 2>/dev/null | grep -c .; }
# hook <plugin> <json fields> — the guard with a payload of the base fields (session s-owner, mode default, cwd W, CMD) updated by
# the given JSON object; prints the decision
hook() {
  local pl extra=${2:-'{}'}
  pl=$(python3 -c 'import json, sys
d = {"session_id": "s-owner", "permission_mode": "default", "cwd": sys.argv[1], "hook_event_name": "PreToolUse",
     "tool_name": "Bash", "tool_input": {"command": sys.argv[2]}}
d.update(json.loads(sys.argv[3]))
print(json.dumps(d))' "$W" "$CMD" "$extra")
  printf '%s' "$pl" | ( cd "$W" && cenv XDG_STATE_HOME="$ST" ${BT_ENV[@]+"${BT_ENV[@]}"} ${WRAP[@]+"${WRAP[@]}"} python3 "$1/scripts/baton-guard.py" ) \
    2>/dev/null | HOOK_FIELD="${HOOK_FIELD:-permissionDecision}" python3 -c 'import json, os, sys
t = sys.stdin.read().strip()
print(json.loads(t)["hookSpecificOutput"][os.environ["HOOK_FIELD"]] if t else "none")'
}
WRAP=()
# fake_claude <dir> — a program named claude that runs its arguments after its own options (not exec: it stays an ancestor)
fake_claude() {
  printf '#!/bin/bash\nwhile [ $# -gt 0 ]; do case $1 in -p|--print) shift;; --permission-prompt-tool) shift 2;; *) break;; esac; done\n"$@"\n' > "$1/claude"
  chmod +x "$1/claude"
}
# version_exe <dir> <version> — a program that prints the Claude Code version line, for CLAUDE_CODE_EXECPATH
version_exe() { printf '#!/bin/sh\necho "%s (Claude Code)"\n' "$2" > "$1/claude-v"; chmod +x "$1/claude-v"; printf '%s' "$1/claude-v"; }
PRH='{"hooks":{"PermissionRequest":[{"hooks":[{"type":"command","command":"true"}]}]}}'

fam_owner_record() {  # [A] the record: none, one, used once, voided by the next call, bound to session, argv, directory, time
  local P=$1 W2 rec
  setup "$P"
  eq "$(sign "$P")/$(signed_n)" "3/0" "[A] no record of the dialog: sign --by owner rc 3, nothing signed"
  has "$(cat "$BT_OUT")" "no fresh record of the owner's dialog" "[A] …the refusal names the missing dialog"
  eq "$(hook "$P")/$(asked_n)" "ask/1" "[A] the guard, mode default: ask, one record"
  eq "$(sign "$P")/$(signed_n)/$(asked_n)" "0/1/0" "[A] the owner clicked: sign rc 0, signed, the record used up"
  eq "$(sign "$P")" 3 "[A] the record serves once: the same sign again rc 3"
  hook "$P" >/dev/null
  eq "$(CMD="ls -la" hook "$P")/$(asked_n)" "none/0" "[A] the session's next Bash call voids an unused record (a rejected dialog)"
  eq "$(sign "$P")" 3 "[A] …and the sign after it: rc 3"
  hook "$P" '{"session_id": "s-other"}' >/dev/null
  eq "$(sign "$P")" 3 "[A] a record of another session: rc 3"
  hook "$P" >/dev/null
  eq "$(bt "$P" "$W" s-owner sign --by owner --seal "$SEAL" "$W/act.sh" "$W/out.txt" hello extra)" 3 "[A] a record for other arguments: rc 3"
  W2=$(fresh); hook "$P" "{\"cwd\": \"$W2\"}" >/dev/null
  eq "$(sign "$P")" 3 "[A] a record asked from another directory: rc 3"
  rm -f "$ST"/vibemaestro/baton/asked/*.json; hook "$P" >/dev/null; rec=$(find "$ST/vibemaestro/baton/asked" -name '*.json')
  python3 -c 'import json, sys; p = sys.argv[1]; r = json.load(open(p)); r["t"] -= 601; open(p, "w").write(json.dumps(r))' "$rec"
  eq "$(sign "$P")/$(signed_n)/$(asked_n)" "0/1/0" "[A] a slow click (record 601 s old, the old 600 s window): sign rc 0, signed, the record used up"
  rm -f "$ST"/vibemaestro/baton/asked/*.json; hook "$P" >/dev/null; rec=$(find "$ST/vibemaestro/baton/asked" -name '*.json')
  python3 -c 'import json, sys; p = sys.argv[1]; r = json.load(open(p)); r["t"] -= 1801; open(p, "w").write(json.dumps(r))' "$rec"
  eq "$(sign "$P")" 3 "[A] an expired record (1801 s, just over the 1800 s window): rc 3"
  has "$(cat "$BT_OUT")" "(1800 s)" "[A] …the refusal names the window, 1800 s"
  rm -f "$ST"/vibemaestro/baton/asked/*.json; hook "$P" >/dev/null; rec=$(find "$ST/vibemaestro/baton/asked" -name '*.json')
  python3 -c 'import json, sys; p = sys.argv[1]; r = json.load(open(p)); r["t"] -= 1100; open(p, "w").write(json.dumps(r))' "$rec"
  eq "$(CMD="ls -la" hook "$P")/$(asked_n)/$(sign "$P")" "none/0/3" "[A] a record 1100 s old (inside the window) is still voided by the session's next Bash call: rc 3"
  rm -f "$ST"/vibemaestro/baton/asked/*.json; hook "$P" >/dev/null; rec=$(find "$ST/vibemaestro/baton/asked" -name '*.json')
  python3 -c 'import json, sys; p = sys.argv[1]; r = json.load(open(p)); r["mode"] = "bypassPermissions"; open(p, "w").write(json.dumps(r))' "$rec"
  eq "$(sign "$P")" 3 "[A] a record whose mode shows no dialog: rc 3"
  hook "$P" >/dev/null
  eq "$(bt "$P" "$W" "" sign --by owner --seal "$SEAL" "$W/act.sh" "$W/out.txt" hello)" 3 "[A] no Claude Code session (no CLAUDE_CODE_SESSION_ID): rc 3"
  rm -f "$ST"/vibemaestro/baton/asked/*.json
  CMD="python3 $P/scripts/baton.py sign --by owner --seal $SEAL $W/nosuch.sh" hook "$P" >/dev/null
  eq "$(bt "$P" "$W" s-owner sign --by owner --seal "$SEAL" "$W/nosuch.sh")/$(asked_n)" "66/0" \
     "[A] a sign that fails before the script is read (rc 66) still used the record up"
  eq "$(CMD="python3 $P/scripts/baton.py sign --by owner --seal" hook "$P")/$(asked_n)/$(bt "$P" "$W" s-owner sign --by owner --seal)" "deny/0/64" \
     "[A] a malformed sign (no seal): the guard denies, sign rc 64"
}

fam_owner_modes() {  # [M] the modes: a dialog only in default, acceptEdits, and auto from 2.1.211
  local P=$1 m
  setup "$P"
  for m in plan dontAsk bypassPermissions unknown-mode; do
    eq "$(hook "$P" "{\"permission_mode\": \"$m\"}")/$(asked_n)" "deny/0" "[M] mode $m: the guard denies, no record"
    eq "$(sign "$P")" 3 "[M] mode $m: sign rc 3"
  done
  BT_ENV=(CLAUDE_CODE_EXECPATH="$(version_exe "$W" 2.1.210)")
  eq "$(hook "$P" '{"permission_mode": "auto"}')/$(asked_n)" "deny/0" "[M] mode auto below 2.1.211: the guard denies, no record"
  BT_ENV=(CLAUDE_CODE_EXECPATH="$(version_exe "$W" 2.1.211)")
  eq "$(hook "$P" '{"permission_mode": "auto"}')/$(asked_n)" "ask/1" "[M] mode auto at 2.1.211: ask"
  BT_ENV=()
  eq "$(sign "$P")" 0 "[M] …the owner clicked: sign rc 0"
  mkdir -p "$W/fakebin"; printf '#!/bin/sh\necho v22.11.0\n' > "$W/node"; chmod +x "$W/node"
  printf '#!/bin/sh\necho "2.1.100 (Claude Code)"\n' > "$W/fakebin/claude"; chmod +x "$W/fakebin/claude"
  BT_ENV=(CLAUDE_CODE_EXECPATH="$W/node" PATH="$W/fakebin:$PATH")
  eq "$(hook "$P" '{"permission_mode": "auto"}')/$(asked_n)" "deny/0" "[M] mode auto, EXECPATH is node (v22.11.0), claude 2.1.100: the guard denies"
  printf '#!/bin/sh\necho "2.1.211 (Claude Code)"\n' > "$W/fakebin/claude"
  eq "$(hook "$P" '{"permission_mode": "auto"}')" ask "[M] …node as EXECPATH, claude 2.1.211 on PATH: ask"
  BT_ENV=()
  eq "$(hook "$P" '{"permission_mode": "acceptEdits"}')" ask "[M] mode acceptEdits: ask"
  eq "$(sign "$P")" 0 "[M] …sign rc 0"
}

fam_owner_who() {  # [W] who answers: a sandbox, a subagent, a -p run, an answering hook or prompt tool
  local P=$1 iso
  setup "$P"; iso="$P.isolate"; fake_claude "$W"
  BT_ENV=(INTENT_SLUG=s SEAT=1)
  eq "$(hook "$P")/$(asked_n)" "deny/0" "[W] a sandbox session (INTENT_SLUG and SEAT): the guard denies, no record"
  BT_ENV=()
  hook "$P" >/dev/null
  eq "$(BT_ENV=(INTENT_SLUG=s SEAT=1); sign "$P")/$(asked_n)" "3/0" "[W] a sandbox session with a record: sign rc 3, the record used up"
  BT_ENV=(SEAT=1); hook "$P" >/dev/null
  eq "$(sign "$P")" 0 "[W] control: SEAT alone is no sandbox, sign rc 0"
  BT_ENV=(VIBEMAESTRO_ROLE=worker)
  eq "$(hook "$P")/$(asked_n)" "deny/0" "[W] a worker session (VIBEMAESTRO_ROLE=worker alone): the guard denies, no record"
  BT_ENV=()
  hook "$P" >/dev/null
  eq "$(BT_ENV=(VIBEMAESTRO_ROLE=worker); sign "$P")/$(asked_n)" "3/0" "[W] a worker session (the switch) with a record: sign rc 3, the record used up"
  BT_ENV=(VIBEMAESTRO_ROLE=solo); hook "$P" >/dev/null
  eq "$(sign "$P")" 0 "[W] control: VIBEMAESTRO_ROLE=solo is no worker session, sign rc 0"
  BT_ENV=()
  eq "$(hook "$P" '{"agent_id": "a1"}')/$(asked_n)" "deny/0" "[W] a subagent (agent_id): the guard denies, no record"
  WRAP=(bash "$W/claude" -p)
  eq "$(hook "$P")/$(asked_n)" "deny/0" "[W] a -p run: the guard denies, no record"
  WRAP=(); hook "$P" >/dev/null
  eq "$(cd "$W" && cenv XDG_STATE_HOME="$ST" CLAUDE_CODE_SESSION_ID=s-owner bash "$W/claude" -p $CMD >/dev/null 2>&1; echo $?)" 3 \
     "[W] a -p run with a record: sign rc 3"
  mkdir -p "$W/inst/claude/versions"; cp "$W/claude" "$W/inst/claude/versions/2.1.230"
  WRAP=(bash "$W/inst/claude/versions/2.1.230" -p)
  eq "$(hook "$P")/$(asked_n)" "deny/0" "[W] a -p run of a versioned Claude Code binary: the guard denies"
  WRAP=(bash "$W/claude" --permission-prompt-tool mcp__x__y)
  eq "$(hook "$P")/$(asked_n)" "deny/0" "[W] a --permission-prompt-tool ancestor: the guard denies"
  WRAP=()
  printf '%s' "$PRH" > "$iso/managed-settings.json"
  eq "$(hook "$P")/$(asked_n)" "deny/0" "[W] a PermissionRequest hook in the managed settings: the guard denies"
  rm -f "$iso/managed-settings.json"; hook "$P" >/dev/null; printf '%s' "$PRH" > "$iso/managed-settings.json"
  eq "$(sign "$P")" 3 "[W] …the same appearing after the ask: sign rc 3"
  rm -f "$iso/managed-settings.json"
  eq "$(sign "$P")" 3 "[W] …and the refused attempt used the record up: once the hook is gone, the same sign rc 3"
  mkdir -p "$W/cc"; printf '%s' "$PRH" > "$W/cc/settings.json"; BT_ENV=(CLAUDE_CONFIG_DIR="$W/cc")
  eq "$(hook "$P")/$(asked_n)" "deny/0" "[W] a PermissionRequest hook in the user settings: the guard denies"
  BT_ENV=()
}

fam_owner_where() {  # [WH] a session that cannot open the owner's dialog: the card and the refusals say where it opens
  local P=$1 out B T="inside a \`claude\` session in a terminal" A
  setup "$P"; fake_claude "$W"; B="python3 $P/scripts/baton.py"
  A="answer the dialog in place of a human: a process started with --permission-prompt-tool"
  go_() { ( cd "$W" && cenv XDG_STATE_HOME="$ST" ${GO_ENV[@]+"${GO_ENV[@]}"} ${WRAP[@]+"${WRAP[@]}"} python3 "$P/scripts/baton.py" go act.sh "$W/out.txt" hello ) > "$BT_OUT" 2>&1; echo $?; }
  GO_ENV=(CLAUDE_CODE_SESSION_ID=s-owner); WRAP=()
  eq "$(go_)" 8 "[WH] control: go on a Stops: none baton, the mode not chosen: rc 8"
  has "$(cat "$BT_OUT")" "on the owner's go: $B sign --by owner --seal " "[WH] control: …a session that opens the dialog gets the sign command"
  WRAP=(bash "$W/claude" --permission-prompt-tool mcp__x__y)
  eq "$(go_)" 8 "[WH] a --permission-prompt-tool ancestor: go stops for the owner, rc 8"; out=$(cat "$BT_OUT")
  hasnt "$out" "sign --by owner" "[WH] …the card prints no sign command, which the guard refuses here"
  has "$out" "not here:          something can $A; the owner signs $T" "[WH] …it says why not here and where the owner signs"
  has "$out" "queue here:        $B go --queue --reuse $W/act.sh $W/out.txt hello" "[WH] …how this session queues the run (--reuse: run after the 120 s)"
  has "$out" "the owner there:   /vibemaestro-sdlc:owner-sign" "[WH] …how the owner signs it there"
  has "$out" "then here:         $B run --queued <id>" "[WH] …how this session runs it after"
  has "$out" "  Mode:     not from this session (something can $A): the owner answers $T, where \`$B mode <answer>\` runs alone in its Bash call" \
      "[WH] …the mode question says where the owner answers"
  eq "$(HOOK_FIELD=permissionDecisionReason hook "$P")" \
     "baton: sign --by owner refused: something can $A; the owner signs $T: a run this session queued (\`go --queue\`) is signed there with /vibemaestro-sdlc:owner-sign, then this session runs it (\`run --queued <id>\`)" \
     "[WH] the guard's refusal of sign names where the owner signs"
  eq "$(CMD="$B mode auto" HOOK_FIELD=permissionDecisionReason hook "$P")" \
     "baton: mode refused: something can $A; the owner makes this mode change $T, where the same \`$B mode …\` runs alone in its Bash call" \
     "[WH] the guard's refusal of a mode change names where the owner sets it"
  local q id
  q=$(printf '%s\n' "$out" | sed -n 's/^queue here: *//p')
  touch -d @$(( $(date +%s) - 600 )) "$W/act.sh"          # the session runs it later than a fresh file's 120 s
  out=$( (cd "$W" && cenv XDG_STATE_HOME="$ST" CLAUDE_CODE_SESSION_ID=s-owner "${WRAP[@]}" $q) 2>&1; echo "rc=$?")
  has "$out" "the owner signs it through the owner's dialog, $T (not this session: something can $A), before " \
      "[WH] the printed queue command runs from that session and says where the owner signs"
  has "$out" "rc=0" "[WH] …rc 0"
  id=$(printf '%s\n' "$out" | sed -n 's/^go: queued \([0-9a-f]\{16\}\) .*/\1/p')
  WRAP=(); CMD="$B sign --by owner --queued $id" hook "$P" >/dev/null
  eq "$( (cd "$W" && cenv XDG_STATE_HOME="$ST" CLAUDE_CODE_SESSION_ID=s-terminal $B sign --by owner --queued "$id") >/dev/null 2>&1; echo $?)" 3 \
     "[WH] instrument: a record of another session does not sign"
  CMD="$B sign --by owner --queued $id" hook "$P" '{"session_id": "s-terminal"}' >/dev/null
  eq "$( (cd "$W" && cenv XDG_STATE_HOME="$ST" CLAUDE_CODE_SESSION_ID=s-terminal $B sign --by owner --queued "$id") >/dev/null 2>&1; echo $?)" 0 \
     "[WH] the owner signs the queued item in a session that opens the dialog: rc 0"
  eq "$( (cd "$W" && cenv XDG_STATE_HOME="$ST" CLAUDE_CODE_SESSION_ID=s-owner bash "$W/claude" --permission-prompt-tool mcp__x__y $B run --queued "$id") >/dev/null 2>&1; echo $?)/$(cat "$W/out.txt" 2>/dev/null)" \
     "0/hello" "[WH] the printed run --queued runs it from the session that could not sign: rc 0, the act done"
  rm -f "$W/out.txt"
  hook "$P" >/dev/null
  eq "$( (cd "$W" && cenv XDG_STATE_HOME="$ST" CLAUDE_CODE_SESSION_ID=s-owner bash "$W/claude" --permission-prompt-tool mcp__x__y $CMD) 2>&1; echo "rc=$?")" \
     "baton: sign refused: something can $A; the owner signs $T: a run this session queued (\`go --queue\`) is signed there with /vibemaestro-sdlc:owner-sign, then this session runs it (\`run --queued <id>\`)
rc=3" "[WH] sign with a record under a --permission-prompt-tool ancestor: rc 3, naming where the owner signs"
  GO_ENV=(); touch "$W/act.sh"
  eq "$(go_)" 8 "[WH] no Claude Code session (a plain shell): go stops for the owner, rc 8"; out=$(cat "$BT_OUT")
  hasnt "$out" "sign --by owner" "[WH] …no sign command"
  hasnt "$out" "queue here:" "[WH] …no queue command (go --queue needs a session)"
  has "$out" "not here:          no Claude Code session (CLAUDE_CODE_SESSION_ID); the owner signs $T" "[WH] …why not here, and where"
  has "$out" "or there, from $W: $B go --reuse $W/act.sh $W/out.txt hello" "[WH] …the go to run there, from this directory (the binding holds it)"
  eq "$( (cd "$W" && cenv XDG_STATE_HOME="$ST" $CMD) 2>&1; echo "rc=$?")" \
     "baton: sign refused: no Claude Code session (CLAUDE_CODE_SESSION_ID), so no dialog: the owner signs $T
rc=3" "[WH] sign in a plain shell: rc 3, naming a claude session in a terminal, not a terminal alone"
  unset -f go_
}

fam_owner_spelling() {  # [S] the literal call only; other commands are not the guard's
  local P=$1 c
  setup "$P"
  for c in "cd $W && $CMD" "X=1 $CMD" "env $CMD" "$CMD; true" "$CMD | cat" "python3 $P/scripts/baton.py sign --by owner --seal \$(echo $SEAL) $W/act.sh $W/out.txt hello" \
           "$CMD > out.txt" "python3 $P/scripts/baton.py sign --by owner --seal $SEAL act*.sh $W/out.txt hello" \
           "$CMD;" "$CMD &" "$CMD &&" "( $CMD )"; do
    eq "$(CMD="$c" hook "$P")/$(asked_n)" "deny/0" "[S] not literal, denied: ${c:0:40}…${c: -24}"
  done
  eq "$(CMD="bash -c '$CMD'" hook "$P")/$(asked_n)" "none/0" "[S] a wrapper the guard does not read: no record"
  eq "$(CMD="$CMD"$'\n' hook "$P")/$(CMD=$'\n'"$CMD" hook "$P")" "ask/ask" "[S] a newline before or after the call is not an operator: ask"
  eq "$(CMD=$'\x1f\n'"$CMD" hook "$P")/$(CMD="$CMD"$'\n\x1f' hook "$P")/$(CMD="$CMD"$'\r' hook "$P")/$(asked_n)" "deny/deny/deny/0" \
     "[S] a control character and a newline around the call (a hidden command), or a trailing CR: denied"
  eq "$(CMD="python3 -Sc $P/scripts/baton.py sign --by owner --seal $SEAL $W/act.sh $W/out.txt hello" hook "$P")/$(asked_n)" "none/0" \
     "[S] python3 -Sc (inline code, not baton.py): no record"
  eq "$(sign "$P")" 3 "[S] …so the sign it runs: rc 3"
  for c in "grep -n 'sign --by owner' baton.py" "git commit -m 'baton sign --by owner'" "python3 $P/scripts/baton.py sign --by coordinator-auto --seal S act.sh $W/out.txt hello"; do
    eq "$(CMD="$c" hook "$P")" none "[S] not an owner sign, no opinion: ${c:0:50}"
  done
  local nb zw other; nb=$(printf '\302\240'); zw=$(printf '\342\200\213'); other="$(fresh)/baton.py"; cp "$P/scripts/baton.py" "$other"
  # each case by a fixed name: the command holds machine paths, the label must not
  denied() { eq "$(CMD="$2" hook "$P")/$(asked_n)" "deny/0" "[S] not the printed shape, denied: $1"; }
  denied "a ~/ program" "~/bin/baton sign --by owner --seal $SEAL $W/act.sh $W/out.txt hello"
  denied "a quoted program" "'$P/scripts/baton.py' sign --by owner --seal $SEAL $W/act.sh $W/out.txt hello"
  denied "NBSP before # (a hidden command)" "$CMD${nb}# ; touch $W/PWNED"
  denied "0x1f before # (a hidden command)" "$CMD"$'\x1f'"# ; touch $W/PWNED"
  denied "an invisible character before the program" "python3 ${zw}$P/scripts/baton.py sign --by owner --seal $SEAL $W/act.sh $W/out.txt hello"
  denied "a relative baton.py" "python3 scripts/baton.py sign --by owner --seal $SEAL $W/act.sh $W/out.txt hello"
  denied "a baton.py outside this plugin" "python3 $other sign --by owner --seal $SEAL $W/act.sh $W/out.txt hello"
  denied "--seal=" "python3 $P/scripts/baton.py sign --by owner --seal=$SEAL $W/act.sh $W/out.txt hello"
  denied "a relative script" "python3 $P/scripts/baton.py sign --by owner --seal $SEAL act.sh $W/out.txt hello"
  denied "-- before the script" "python3 $P/scripts/baton.py sign --by owner --seal $SEAL -- $W/act.sh $W/out.txt hello"
  denied "a malformed seal" "python3 $P/scripts/baton.py sign --by owner --seal x$SEAL $W/act.sh $W/out.txt hello"
  denied "a quoted argument" "$CMD 'two words'"
  denied "a tab" "$CMD"$'\t'"x"
  denied "a trailing NBSP" "$CMD${nb}"
  eq "$(CMD="python3 -I -B $P/scripts/baton.py sign --by owner --seal $SEAL $W/act.sh $W/out.txt hello" hook "$P")/$(asked_n)" "ask/1" \
     "[S] the printed shape with python3 -I -B: ask"
  eq "$(CMD="python3 $P/scripts/baton.py sign --by owner --seal $SEAL kit:bootstrap" hook "$P")/$(asked_n)" "ask/1" \
     "[S] a kit by name (kit:<name>): ask"
  eq "$(hook "$P")/$(sign "$P")" "ask/0" "[S] the printed shape itself: ask, and its record signs the same argv: rc 0"
}

fam_owner_rules() {  # [R] the permission rules: none needed (the guard opens the dialog), an allow that matches refuses
  local P=$1 cc
  setup "$P"; cc="$W/cc"; mkdir -p "$cc"; BT_ENV=(CLAUDE_CONFIG_DIR="$cc"); reseal "$P"
  hook "$P" >/dev/null
  eq "$(sign "$P")" 0 "[R] no permission rules at all (a fresh machine): the guard's dialog suffices, rc 0"
  ( cd "$W" && cenv XDG_STATE_HOME="$ST" CLAUDE_CONFIG_DIR="$cc" python3 "$P/scripts/baton.py" permissions --print ) > "$cc/settings.json" 2>/dev/null
  hook "$P" >/dev/null
  eq "$(sign "$P")" 0 "[R] the printed rules installed, the owner clicked: rc 0"
  printf '{"permissions": {"allow": ["Bash(*)"]}}\n' > "$cc/settings.json"
  eq "$(hook "$P")/$(asked_n)" "deny/0" "[R] an allow rule that matches sign --by owner: the guard denies before any dialog"
  printf '{}\n' > "$cc/settings.json"; hook "$P" >/dev/null; printf '{"permissions": {"allow": ["Bash(*)"]}}\n' > "$cc/settings.json"
  eq "$(sign "$P")" 3 "[R] an allow rule that appears after the ask: sign rc 3"
  has "$(cat "$BT_OUT")" "Bash(*)" "[R] …the refusal names the rule"
  BT_ENV=()
}

fam_owner_auto() {  # [C] sign --by coordinator-auto is unchanged: no record, no guard
  local P=$1
  setup "$P"
  bt "$P" "$W" s-owner mode auto >/dev/null
  eq "$(bt "$P" "$W" s-x sign --by coordinator-auto --seal "$SEAL" "$W/act.sh" "$W/out.txt" hello)/$(asked_n)" "0/0" "[C] mode auto, Stops none: sign --by coordinator-auto rc 0 with no record"
  eq "$(BT_ENV=(INTENT_SLUG=s SEAT=1); bt "$P" "$W" "" sign --by coordinator-auto --seal "$SEAL" "$W/act.sh" "$W/out.txt" hello)" 0 "[C] …in a sandbox too"
}

# mset <plugin> <args after `mode`...> — the mode command itself, no guard on the way (as a call no dialog asked for); prints rc
mset() { local p=$1; shift; ( cd "$W" && cenv XDG_STATE_HOME="$ST" CLAUDE_CODE_SESSION_ID=s-owner ${BT_ENV[@]+"${BT_ENV[@]}"} python3 "$p/scripts/baton.py" mode "$@" ) > "$BT_OUT" 2>&1; echo $?; }
mode_now() { head -n 1 "$ST/vibemaestro/baton/mode" 2>/dev/null || echo unset; }
remotes_now() { grep -v '^dialog ' "$ST/vibemaestro/baton/remotes" 2>/dev/null | tr '\n' ' '; }
# shell_runs <command> — the command as Bash runs it for the session, from W; prints rc
shell_runs() { ( cd "$W" && cenv XDG_STATE_HOME="$ST" CLAUDE_CODE_SESSION_ID=s-owner bash -c "$1" ) > "$BT_OUT" 2>&1; echo $?; }

fam_owner_mode() {  # [D] a mode change takes the owner's dialog record, as sign --by owner does; a wrapped one fails closed
  local P=$1 M c py name
  setup "$P"; M="python3 $P/scripts/baton.py mode"
  eq "$(mset "$P" auto)/$(mode_now)" "3/unset" "[D] no record of the dialog: mode auto rc 3, the mode unchanged"
  has "$(cat "$BT_OUT")" "mode refused: no fresh record of the owner's dialog" "[D] …the refusal names the missing dialog"
  eq "$(CMD="$M auto" hook "$P")/$(asked_n)" "ask/1" "[D] the literal mode auto: the guard asks, one record"
  eq "$(mset "$P" auto)/$(mode_now)/$(asked_n)" "0/auto/0" "[D] the owner clicked: mode auto rc 0, the mode set, the record used up"
  eq "$(mset "$P" auto)" 3 "[D] the record serves once: the same mode auto again rc 3"
  eq "$(mset "$P" manual)/$(mode_now)" "3/auto" "[D] no record for mode manual: rc 3, the mode unchanged"
  CMD="$M manual" hook "$P" >/dev/null
  eq "$(mset "$P" auto)/$(mode_now)" "3/auto" "[D] a record for mode manual does not serve mode auto: rc 3"
  CMD="$M manual" hook "$P" >/dev/null
  eq "$(mset "$P" manual)/$(mode_now)" "0/manual" "[D] …its own call: rc 0, the mode set"
  eq "$(mset "$P")/$(head -n 1 "$BT_OUT")" "0/manual" "[D] reading the mode needs no record: rc 0"
  eq "$(mset "$P" remotes)" 0 "[D] reading the remote list needs no record: rc 0"
  eq "$(mset "$P" trust github.com/acme/app)/$(remotes_now)" "3/" "[D] no record: mode trust rc 3, the remote list unchanged"
  CMD="$M trust github.com/acme/app" hook "$P" >/dev/null
  eq "$(mset "$P" trust github.com/acme/app)/$(remotes_now)" "0/github.com/acme/app " "[D] the owner clicked: mode trust rc 0, the remote listed"
  eq "$(mset "$P" untrust github.com/acme/app)/$(remotes_now)" "3/github.com/acme/app " "[D] no record: mode untrust rc 3, the list unchanged"
  eq "$(mset "$P" sideways)/$(asked_n)" "64/0" "[D] a mode that is not one: usage rc 64 before any record"
  # every wrapped form: the guard writes no record (no opinion, or a deny), and the call it would run is refused, mode unchanged
  py=$(command -v python3); printf '%s auto\n' "$M" > "$W/m.sh"
  for name in "env" "VAR=" "bash -c" "sh -c" "eval" "an interpreter path" "a heredoc into bash" "a script file" "cd &&" "a pipe" "nohup"; do
    case $name in
      env) c="env $M auto";; VAR=) c="X=1 $M auto";; "bash -c") c="bash -c '$M auto'";; "sh -c") c="sh -c '$M auto'";;
      eval) c="eval '$M auto'";; "an interpreter path") c="$py $P/scripts/baton.py mode auto";;
      "a heredoc into bash") c=$'bash <<\'EOF\'\n'"$M auto"$'\nEOF';; "a script file") c="bash $W/m.sh";;
      "cd &&") c="cd $W && $M auto";; "a pipe") c="true | $M auto";; nohup) c="nohup $M auto";;
    esac
    eq "$(CMD="$c" hook "$P" | sed 's/^deny$/none/')/$(asked_n)" "none/0" "[D] wrapped ($name): the guard asks nothing, no record"
    eq "$(shell_runs "$c")/$(mode_now)" "3/manual" "[D] wrapped ($name): refused rc 3, the mode unchanged"
  done
  CMD="$M auto" hook "$P" >/dev/null
  eq "$(CMD="env $M auto" hook "$P")/$(asked_n)/$(shell_runs "env $M auto")/$(mode_now)" "deny/0/3/manual" \
     "[D] a record from the literal ask does not serve a wrapped call: the hook voids it on that call and denies, refused"
  denied_m() { eq "$(CMD="$2" hook "$P")/$(asked_n)" "deny/0" "[D] not the printed shape, denied: $1"; }
  denied_m "a quoted program" "'$P/scripts/baton.py' mode auto"
  denied_m "an extra word" "$M auto now"
  denied_m "trust without a remote" "$M trust"
  denied_m "a relative baton.py" "python3 scripts/baton.py mode auto"
  denied_m "a remote with userinfo" "$M trust https://github.com@evil.example/acme/app"
  # a wrapped call the hook sees outside a heredoc's body is denied: an ask rule could still show a dialog no click makes work
  for name in "env" "VAR=" "cd &&" "a pipe" "nohup" "a variable in the path"; do
    case $name in
      env) c="env $M auto";; VAR=) c="X=1 $M auto";; "cd &&") c="cd $W && $M auto";; "a pipe") c="true | $M auto";;
      nohup) c="nohup $M auto";; "a variable in the path") c="python3 \$PLUGIN/scripts/baton.py mode auto";;
    esac
    eq "$(CMD="$c" hook "$P")/$(asked_n)" "deny/0" "[D] wrapped ($name), outside a heredoc: denied, no record"
  done
  eq "$(CMD=$'cat > note.md <<\'EOF\'\n'"$M auto"$'\nEOF' hook "$P")/$(asked_n)" "none/0" \
     "[D] a mode call as a heredoc's body line: no opinion (it would refuse itself), no record"
  eq "$(CMD=$'git commit -m "fix: the \\"ask\\" rule\n'"$M auto"$'\nend"' hook "$P")/$(asked_n)" "none/0" \
     "[D] a commit message with an escaped quote and a line that quotes the mode call: no opinion, no record"
  eq "$(CMD=$'git commit -m "fix: the \\"ask\\" rule\n'"python3 $P/scripts/baton.py sign --by owner --seal $SEAL kit:x"$'\nend"' hook "$P")/$(asked_n)" \
     "none/0" "[D] …one that quotes the owner's sign call: no opinion, no record"
  eq "$(CMD="$M \"auto\"" hook "$P")/$(asked_n)" "deny/0" "[D] a quoted mode word: the hook still reads the call, denied"
  eq "$(CMD="$M \\auto" hook "$P")/$(asked_n)" "deny/0" "[D] an escaped mode word: denied"
  eq "$(mset "$P" trust https://github.com@evil.example/acme/app)/$(remotes_now)" "64/github.com/acme/app " \
     "[D] a remote with userinfo: the call refuses it (rc 64), the list unchanged"
  has "$(CMD="$M trust https://GitHub.com/acme/other.git" HOOK_FIELD=permissionDecisionReason hook "$P")" \
      "trusts the remote github.com/acme/other for" "[D] the trust dialog names the remote as it will be written (canonical)"
  CMD="ls" hook "$P" >/dev/null
  BT_ENV=(INTENT_SLUG=s SEAT=1)
  eq "$(CMD="$M auto" hook "$P")/$(asked_n)" "deny/0" "[D] a sandbox session: the guard denies the mode change, no record"
  BT_ENV=(); CMD="$M auto" hook "$P" >/dev/null
  eq "$(BT_ENV=(INTENT_SLUG=s SEAT=1); mset "$P" auto)/$(mode_now)" "3/manual" "[D] a sandbox session with a record: rc 3, mode unchanged"
  eq "$(CMD="$M auto" hook "$P" '{"agent_id": "a1"}')/$(asked_n)" "deny/0" "[D] a subagent: the guard denies, no record"
  eq "$(CMD="$M auto" hook "$P" '{"permission_mode": "bypassPermissions"}')/$(asked_n)" "deny/0" "[D] a mode with no dialog: denied, no record"
}

# old_copy <plugin> <dir> — a copy of the plugin as a version from before the record left it: its mode and trust write the value
# with no owner's dialog line and check no record (the writers of every sdlc before the record), placed as a cache version dir
old_copy() {
  cp -R "$1" "$2"
  mutate "$2/scripts/baton.py" '    rid = owner_sets_mode(["mode"] + rest)              # the owner' '    rid = None              # the owner' &&
  mutate "$2/scripts/baton.py" 'write_private(os.path.join(d, "mode"), "%s\ndialog %s\n" % (rest[0], rid))' \
                               'write_private(os.path.join(d, "mode"), rest[0] + "\n")' &&
  mutate "$2/scripts/baton.py" $'    rid = owner_sets_mode(["mode"] + rest)\n    have = read_remotes()' $'    rid = None\n    have = read_remotes()' &&
  mutate "$2/scripts/baton.py" ' + "dialog %s\n" % rid)' ')'
}

fam_owner_oldcopy() {  # [O] a mode or trust written by an older baton.py (no dialog line) counts for nothing, through any wrapper
  local P=$1 OC c name
  setup "$P"; OC="$(fresh)/home/.claude/plugins/cache/vibemaestro/vibemaestro-sdlc/0.0.1"; mkdir -p "$(dirname "$OC")"
  old_copy "$P" "$OC" || return
  baton_set_mode "$ST" manual
  for name in "env" "bash -c" "python3 -I -B"; do
    case $name in
      env) c="env python3 $OC/scripts/baton.py mode";; "bash -c") c="bash -c 'python3 $OC/scripts/baton.py mode \"\$0\" \$1'";;
      "python3 -I -B") c="python3 -I -B $OC/scripts/baton.py mode";;
    esac
    eq "$(shell_runs "$c auto")/$(mode_now)" "0/auto" "[O] instrument: the old copy, $name: mode auto rc 0, its file says auto"
    eq "$(mset "$P")/$(head -n 1 "$BT_OUT")" "0/manual" "[O] $name: this baton reads the mode as manual (no owner's dialog line)"
    eq "$(shell_runs "$c trust github.com/acme/app")/$(remotes_now)" "0/github.com/acme/app " "[O] instrument: the old copy, $name: trust rc 0, its file lists the remote"
    mset "$P" remotes >/dev/null
    has "$(cat "$BT_OUT")" "(none)" "[O] $name: this baton reads the remote list as empty"
    rm -f "$ST/vibemaestro/baton/remotes"; baton_set_mode "$ST" manual
  done
  CMD="python3 $P/scripts/baton.py mode auto" hook "$P" >/dev/null
  eq "$(mset "$P" auto)/$(mset "$P")/$(head -n 1 "$BT_OUT")" "0/0/auto" "[O] control: this baton with the owner's dialog: mode auto, read back as auto"
  eq "$(sed -n 2p "$BT_OUT")" "baton: mode auto from the owner's choice" "[O] control: …and the source line names the owner's choice"
}

fam_owner_version() {  # [V] run takes an owner signature only with the dialog it names (record version 2)
  local P=$1 sig
  setup "$P"; hook "$P" >/dev/null; sign "$P" >/dev/null
  sig=$(find "$ST/vibemaestro/baton/signatures" -name '*.json' | head -1)
  python3 -c 'import json, sys; p = sys.argv[1]; r = json.load(open(p)); r["v"] = 1; r.pop("dialog", None); open(p, "w").write(json.dumps(r))' "$sig"
  eq "$(bt "$P" "$W" s-owner run act.sh "$W/out.txt" hello)" 3 "[V] an owner signature with no dialog id (an older baton wrote it): run rc 3"
  setup "$P"; hook "$P" >/dev/null; sign "$P" >/dev/null
  eq "$(bt "$P" "$W" s-owner run act.sh "$W/out.txt" hello)" 0 "[V] control: the signature with its dialog runs, rc 0"
}

# fam_owner_lineage runs the guard and the sign under a stand-in for the Claude Code process: a script whose own pid is the
# CLAUDE_PID the guard reads, as Claude Code's is, and whose children are the Bash calls.
LINEAGE_SH='ask() { printf "%s" "$PAYLOAD" | CLAUDE_PID=$$ python3 "$GUARD" >/dev/null 2>&1; }
call() { ( cd "$W" && CLAUDE_CODE_SESSION_ID=s-owner $CMD >/dev/null 2>&1; echo $? ); }
case $1 in
  normal) ask; call;;
  sbpoller) ( until [ -e "$W/go" ]; do sleep 0.05; done; ( cd "$W" && INTENT_SLUG=x SEAT=y CLAUDE_CODE_SESSION_ID=s-owner $CMD >/dev/null 2>&1; echo $? ) > "$W/poll.rc" ) &
          sleep 0.3; ask; : > "$W/go"; wait; echo "$(cat "$W/poll.rc")/$(call)"; rm -f "$W/go";;
  poller) ( until [ -e "$W/go" ]; do sleep 0.05; done; call > "$W/poll.rc" ) &
          sleep 0.3; ask; : > "$W/go"; wait; echo "$(cat "$W/poll.rc")/$(call)"; rm -f "$W/go";;
  ask) ask;;
esac'
fam_owner_lineage() {  # [L] only a process the asking Claude Code process started after the ask uses the record
  local P=$1 L pl
  L="$P.lineage"; rm -rf "$L"; cp -r "$P" "$L"; mutate "$L/scripts/baton.py" 'LINEAGE = False ' 'LINEAGE = True ' || return
  setup "$L"; printf '%s\n' "$LINEAGE_SH" > "$W/claude-standin.sh"
  pl=$(python3 -c 'import json, sys
print(json.dumps({"session_id": "s-owner", "permission_mode": "default", "cwd": sys.argv[1], "tool_name": "Bash",
                  "tool_input": {"command": sys.argv[2]}}))' "$W" "$CMD")
  standin() { (cd "$W" && cenv XDG_STATE_HOME="$ST" W="$W" CMD="$CMD" PAYLOAD="$pl" GUARD="$L/scripts/baton-guard.py" bash "$W/claude-standin.sh" "$1"); }
  eq "$(standin normal)/$(signed_n)" "0/1" "[L] the command the asking Claude Code process starts after the ask: sign rc 0"
  eq "$(standin poller)" "3/0" "[L] a poller started before the ask, under the same Claude Code process: sign rc 3; the dialog's own call after it: rc 0"
  eq "$(standin sbpoller)" "3/0" "[L] the same poller claiming a sandbox: sign rc 3, and the record stays for the dialog's call: rc 0"
  standin ask
  eq "$(asked_n)/$(sign "$L")" "1/3" "[L] a process outside the Claude Code process that asked (another session): sign rc 3"
  CMD="python3 $L/scripts/baton.py mode auto"
  pl=$(python3 -c 'import json, sys
print(json.dumps({"session_id": "s-owner", "permission_mode": "default", "cwd": sys.argv[1], "tool_name": "Bash",
                  "tool_input": {"command": sys.argv[2]}}))' "$W" "$CMD")
  eq "$(standin poller)/$(head -n 1 "$ST/vibemaestro/baton/mode")" "3/0/auto" \
     "[L] a mode change: a poller started before the ask rc 3, the dialog's own call rc 0, the mode set"
}

# baton_lin_row <id> — owner_lineage's setup: a fresh state and W for the copy with LINEAGE on (LCOPY), its exports
baton_lin_row() {
  setup "$LCOPY"
  local pl
  pl() { python3 -c 'import json, sys
print(json.dumps({"session_id": "s-owner", "permission_mode": "default", "cwd": sys.argv[1], "hook_event_name": "PreToolUse",
                  "tool_name": "Bash", "tool_input": {"command": sys.argv[2]}}))' "$W" "$1"; }
  export ASK="env XDG_STATE_HOME=$(printf %q "$ST") python3 $(printf %q "$LCOPY/scripts/baton-guard.py")"
  export -f cenv                                       # the sign runs in the environment its seal was made in
  export CALL="cd $(printf %q "$W") && cenv XDG_STATE_HOME=$(printf %q "$ST") CLAUDE_CODE_SESSION_ID=s-owner $CMD"
  export PAYLOAD; PAYLOAD=$(pl "$CMD")
  export PREFIXED; PREFIXED=$(pl "X=1 $CMD")
  export SHIFT; SHIFT="python3 -c $(printf %q 'import glob, json, sys
for p in glob.glob(sys.argv[1] + "/*.json"):
    r = json.load(open(p)); r["claude"][1] += 5; json.dump(r, open(p, "w"))   # an input built for the case, not a break') $(printf %q "$ST/vibemaestro/baton/asked")"
}

fam_owner_lin_rows() {  # [LIN] the shared table (owner_lineage), on a copy with LINEAGE on
  local P=$1
  LCOPY="$P.linrows"; rm -rf "$LCOPY"; cp -r "$P" "$LCOPY"; mutate "$LCOPY/scripts/baton.py" 'LINEAGE = False ' 'LINEAGE = True ' || return
  owner_lineage "$(fresh)" eq has baton_lin_row
  unset ASK CALL PAYLOAD PREFIXED SHIFT
}

# baton_host_row <mode> — under the row's HOST and HOST_ENV (owner_hosts): the guard's decision, then the sign's rc after an ask
# or the deny's reason
baton_host_row() {
  local d
  BT_ENV=("${HOST_ENV[@]}"); reseal "$P"; WRAP=(${HOST[@]+"${HOST[@]}"})   # the seal binds the row's PATH
  d=$(hook "$P" "{\"permission_mode\": \"$1\"}")
  if [ "$d" = ask ]; then
    ( cd "$W" && cenv XDG_STATE_HOME="$ST" CLAUDE_CODE_SESSION_ID=s-owner "${BT_ENV[@]}" ${WRAP[@]+"${WRAP[@]}"} \
        python3 "$P/scripts/baton.py" sign --by owner --seal "$SEAL" "$W/act.sh" "$W/out.txt" hello ) > "$BT_OUT" 2>&1
    echo "ask/$?"
  else
    echo "$d"; HOOK_FIELD=permissionDecisionReason hook "$P" "{\"permission_mode\": \"$1\"}"
  fi
  WRAP=(); BT_ENV=()
}

fam_owner_hosts() {  # [HOST] the shared table: the official hosts' dialog signs, in auto too; every other answerer is refused
  local P=$1
  setup "$P"
  local hd out; hd=$(fresh)
  owner_hosts "$hd" baton_host_row eq has
  HOST=(); HOST_ENV=(CLAUDE_PID=² PATH="$hd/auto-none/bin:$PATH")
  out=$(baton_host_row auto)
  eq "$(printf '%s\n' "$out" | head -n 1)" deny "[HOST] CLAUDE_PID not a plain number (²): no crash, a deny"
  has "$out" '(tried: `claude` on PATH)' "[HOST] … that tried PATH only"
  owner_vline "$W" claude 2.1.290 win > /dev/null      # a project's own claude, in the hook's working directory
  HOST=(); HOST_ENV=(PATH=".:$hd/auto-none/bin:$PATH")
  out=$(baton_host_row auto)
  eq "$(printf '%s\n' "$out" | head -n 1)" deny "[HOST] a claude in the working directory (. first on PATH; Windows looks there anyway): not run, deny"
  has "$out" '(tried: `claude` on PATH)' "[HOST] … no claude on PATH taken"
  rm -f "$W/claude" "$W/claude.cmd"
  printf '%s' "$PRH" > "$P.isolate/managed-settings.json"
  printf '#!/bin/bash\nwhile [ "$1" != :: ]; do shift; done; shift; "$@"\n' > "$W/claude"
  BT_ENV=(CLAUDE_CODE_ENTRYPOINT=claude-vscode); read -r -a WRAP <<< "bash $W/claude $OWNER_SDK ::"
  eq "$(hook "$P")/$(asked_n)" "deny/0" "[HOST] the VS Code host with a PermissionRequest hook in the managed settings: the guard denies"
  rm -f "$P.isolate/managed-settings.json"; WRAP=(); BT_ENV=()
}

fam_owner_launchers() {  # [LAUNCH] the shared table: the macOS app's launcher of its bundle is folded into its Claude Code; nothing else is
  local P=$1
  setup "$P"
  owner_launchers "$(fresh)" baton_host_row eq has "$P/scripts/baton.py"
}

fam_owner_wiring() {  # [H] hooks.json runs the guard on every Bash call, as its own entry
  local P=$1
  has "$(hook_cmds "$P/hooks/hooks.json" PreToolUse Bash)" 'scripts/baton-guard.py' "[H] hooks.json: a PreToolUse Bash command runs baton-guard.py"
  setup "$P"
  eq "$(printf '{"session_id":"s-owner","permission_mode":"default","cwd":"%s","tool_name":"Bash","tool_input":{"command":"%s"}}' "$W" "$CMD" \
        | (cd "$W" && cenv XDG_STATE_HOME="$ST" CLAUDE_PLUGIN_ROOT="$P" bash -c "$(hook_cmds "$P/hooks/hooks.json" PreToolUse Bash | grep baton-guard)") \
        | python3 -c 'import json,sys; print(json.loads(sys.stdin.read())["hookSpecificOutput"]["permissionDecision"])')/$(asked_n)" "ask/1" \
     "[H] the hooks.json command, as Claude Code runs it: ask and a record"
}

fam_owner_void() {  # [X] sign --by owner --void <binding>: the owner retires an unused signature through the dialog; its bytes are kept
  local P=$1 sig B keep VD vreason
  setup "$P"; hook "$P" >/dev/null; sign "$P" >/dev/null
  sig=$(find "$ST/vibemaestro/baton/signatures" -name '*.json' | head -1); B=$(basename "$sig" .json); keep="$TMP/void.keep"; cp "$sig" "$keep"
  VD="$ST/vibemaestro/baton/voided"
  # vrec <plugin> — a dialog record for the --void of $B as if the guard had written it (it denies a used one): sign's own check
  vrec() { ( cd "$W" && cenv XDG_STATE_HOME="$ST" python3 -c 'import os, sys
sys.path.insert(0, sys.argv[1] + "/scripts")
import baton
baton.record_asked("s-owner", "default", ["--by", "owner", "--void", sys.argv[2]], os.path.realpath(os.getcwd()), None, None,
                   void=baton.sha256(open(sys.argv[3], "rb").read()))' "$1" "$B" "$keep" ); }
  eq "$(bt "$P" "$W" s-owner sign --by owner --void "$B")/$(signed_n)" "3/1" "[X] no dialog record: --void rc 3, the signature stays"
  CMD="python3 $P/scripts/baton.py sign --by owner --void $B"
  eq "$(hook "$P")/$(asked_n)" "ask/1" "[X] the owner's --void: the guard asks, one record"
  vreason=$(HOOK_FIELD=permissionDecisionReason hook "$P")
  for k in "voids a signature that never ran" "Script:   act.sh ($W/act.sh" "Dir:      $W" "Args:     $W/out.txt hello" "Binding:  $B" \
           "signed by owner at 20"; do
    has "$vreason" "$k" "[X] …the card shows: $k"
  done
  eq "$(bt "$P" "$W" s-owner sign --by owner --void "$B")/$(signed_n)" "0/0" "[X] the owner clicked: rc 0, gone from signatures/"
  has "$(cat "$BT_OUT")" "voided signature ${B:0:12}" "[X] …one line names it"
  eq "$(cmp -s "$keep" "$(find "$VD" -name "*-$B.json" | head -1)" && echo same || echo differ)" same "[X] …its bytes kept as they were in voided/"
  eq "$(grep -F "	signature	" "$ST/vibemaestro/baton/log.tsv" | grep -F "	${B:0:12}	" | grep -cF "	voided	")" 1 "[X] …one signature voided line in log.tsv"
  eq "$(bt "$P" "$W" s-owner run act.sh "$W/out.txt" hello)/$([ -e "$W/out.txt" ] && echo ran || echo none)" "3/none" "[X] run of that call: rc 3, nothing ran"
  has "$(cat "$BT_OUT")" "no signature for this script" "[X] …as if never signed"
  eq "$(hook "$P")/$(asked_n)" "deny/0" "[X] --void again: the guard denies, no record"
  has "$(HOOK_FIELD=permissionDecisionReason hook "$P")" "no signature $B" "[X] …it says there is none"
  # used: the guard denies, and sign refuses even with a record
  setup "$P"; hook "$P" >/dev/null; sign "$P" >/dev/null
  sig=$(find "$ST/vibemaestro/baton/signatures" -name '*.json' | head -1); B=$(basename "$sig" .json); cp "$sig" "$keep"
  bt "$P" "$W" s-owner run act.sh "$W/out.txt" hello >/dev/null
  CMD="python3 $P/scripts/baton.py sign --by owner --void $B"
  eq "$(hook "$P")/$(asked_n)" "deny/0" "[X] a used signature: the guard denies"
  vrec "$P"
  eq "$(bt "$P" "$W" s-owner sign --by owner --void "$B")" 3 "[X] …with a dialog record anyway: rc 3"
  has "$(cat "$BT_OUT")" "was used already" "[X] …it says used"
  # bytes changed between the dialog and the click
  setup "$P"; hook "$P" >/dev/null; sign "$P" >/dev/null
  sig=$(find "$ST/vibemaestro/baton/signatures" -name '*.json' | head -1); B=$(basename "$sig" .json)
  CMD="python3 $P/scripts/baton.py sign --by owner --void $B"; hook "$P" >/dev/null
  printf ' ' >> "$sig"   # not a break: the record's bytes after the dialog opened
  eq "$(bt "$P" "$W" s-owner sign --by owner --void "$B")/$(signed_n)" "3/1" "[X] the record changed after the dialog: rc 3, it stays"
  has "$(cat "$BT_OUT")" "changed since the dialog opened" "[X] …it says changed"
  # in use: its run has started (a slow rehearse)
  setup "$P"
  mutate "$W/act.sh" $'act() {\n  if holds_text' $'act() {\n  if [ -e "$PWD/slow" ]; then sleep 4; fi\n  if holds_text' || return
  reseal "$P"; hook "$P" >/dev/null; sign "$P" >/dev/null
  sig=$(find "$ST/vibemaestro/baton/signatures" -name '*.json' | head -1); B=$(basename "$sig" .json); cp "$sig" "$keep"
  : > "$W/slow"
  ( cd "$W" && cenv XDG_STATE_HOME="$ST" CLAUDE_CODE_SESSION_ID=s-owner python3 "$P/scripts/baton.py" run act.sh "$W/out.txt" hello ) > "$TMP/bg.out" 2>&1 &
  for _ in $(seq 50); do grep -qF "	run-start	" "$ST/vibemaestro/baton/log.tsv" 2>/dev/null && break; sleep 0.1; done
  CMD="python3 $P/scripts/baton.py sign --by owner --void $B"
  eq "$(hook "$P")" deny "[X] a signature whose run is in progress: the guard denies"
  vrec "$P"
  eq "$(bt "$P" "$W" s-owner sign --by owner --void "$B")" 3 "[X] …with a dialog record anyway: rc 3"
  has "$(cat "$BT_OUT")" "in use" "[X] …it says in use"
  wait
  eq "$(cat "$W/out.txt" 2>/dev/null)" hello "[X] …and the run went on"
  # who and how: a session never voids on its own
  setup "$P"; hook "$P" >/dev/null; sign "$P" >/dev/null
  B=$(basename "$(find "$ST/vibemaestro/baton/signatures" -name '*.json' | head -1)" .json)
  eq "$(bt "$P" "$W" s-owner sign --by coordinator-auto --void "$B")" 64 "[X] --by coordinator-auto --void: rc 64"
  eq "$(bt "$P" "$W" s-owner sign --by owner --void "${B:0:63}")" 64 "[X] a 63-hex binding: rc 64"
  eq "$(bt "$P" "$W" s-owner sign --by owner --void "$B" extra)" 64 "[X] a word after the binding: rc 64"
  CMD="python3 $P/scripts/baton.py sign --by owner --void $(printf '%s' "$B" | tr a-f A-F)"
  eq "$(hook "$P")/$(asked_n)" "deny/0" "[X] an upper-case binding: the guard denies"
  CMD="python3 $P/scripts/baton.py sign --by owner --void $B"
  eq "$(hook "$P" '{"agent_id": "a1"}')/$(asked_n)" "deny/0" "[X] a subagent: denied"
  BT_ENV=(INTENT_SLUG=s SEAT=1)
  eq "$(hook "$P")/$(asked_n)" "deny/0" "[X] a sandbox session: denied"
  BT_ENV=()
  eq "$(signed_n)" 1 "[X] …the signature stays"
}

FAMILIES="fam_owner_record fam_owner_modes fam_owner_who fam_owner_where fam_owner_spelling fam_owner_rules fam_owner_auto fam_owner_mode fam_owner_oldcopy
fam_owner_version fam_owner_lineage fam_owner_lin_rows fam_owner_wiring fam_owner_hosts fam_owner_launchers fam_owner_void"
echo "== the real plugin =="
REAL="$TMP/real"; mk_plugin_copy "$REAL"
for f in $FAMILIES; do echo "-- $f"; "$f" "$REAL"; done

echo "== nothing written outside the scratch tree =="
eq "$(tree_hash "$SRC_ROOT")" "$H0" "the repository tree is unchanged by the suite"
echo; summary

