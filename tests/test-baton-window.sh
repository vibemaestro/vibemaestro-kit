#!/bin/bash
# =============================================================================
# BatonRun: the owner's delegation window, a W item of the brain with a scope, lowers signing while it is in force
# =============================================================================
# Run: bash tests/test-baton-window.sh
#
# A window is a W item the owner pinned in the brain with --lower (and --exclude) through the brain's owner dialog; the runner
# reads it (`brain windows --json` of the brain installed beside the sdlc copy) at each coordinator-auto signature and run. A world
# is an installed sdlc copy, a copy of the real brain and a dependent plugin of kit batons beside it in a registry, a git project W
# and mode auto; the brain's dialog record is written as its guard writes it, then the owner's command runs.
#   [replay]    a day's work under W1 (lowers owner-acts and publish): kit:plugin-export is signed coordinator-auto under W1,
#               `go: ok … — window W1`; the owner merge (kit:owner-merge, a fake GitHub) and a secret entry (kit:vault-put-text,
#               Stops secrets) stop for the owner, exit 8
#   [trace]     the spent record names W1, the sign and run lines of log.tsv name the signer coordinator-auto@W1, log --digest
#               lists the runs under window W1 and counts them as coordinator-auto
#   [session]   the session that pinned W1 again (a resume, --continue or a compaction keeps the id; from another directory):
#               lowered; after /clear, after --fork-session (a new id), with no id: exit 8
#   [floor]     Stops mixing owner-acts and secrets; kit:plugin-install (it changes the machine's permissions); a session baton
#               declaring security-boundary, its argument a Claude Code settings file or harmless; a kit the window excludes; a
#               category it does not lower: exit 8, the card's window line names why
#   [never]     a window whose scope holds the words a signature is always asked again for (security-boundary, irreversible-delete,
#               no-way-back, history-rewrite) and kit:owner-merge, as a brain of before the rule pinned it: each such baton exit 8
#               naming the word, the owner merge exit 8 and nothing merged; what the window may lower still runs under it
#   [named]     a window naming kit:plugin-export alone lowers that baton and no other
#   [main]      a window serves the call the main session typed alone in a Bash call, as the plugin's hook saw it: a subagent's
#               call, one after the session's next Bash call, one wrapped or with a variable in its words: exit 8, nothing ran
#   [ended]     closed by the session, unpinned by the owner, expired, mode manual, a worker session, a broken brain chain: exit 8;
#               closed between sign and run: the run refused, nothing ran, the signature kept
#   [clock]     a clock behind the newest log line reads no window; a window from the future, over 24 hours, imported, of another
#               session or with no scope covers nothing
#   [same]      a window with no scope, or none: go's exit-8 output is the one with no brain installed at all
#   [forge]     hot.json rewritten with its digest to give a window a scope: brain windows and the runner read the log, exit 8
#   [lists]     the brain's copy of the never-lowered lists and the 24-hour cap is the runner's; every stop word is lowerable or never
# No network: the fake gh answers kit:owner-merge; nothing outside the scratch tree.
# =============================================================================
set -uo pipefail
# the brain's owner dialog reads ancestors' CLAUDE_CONFIG_DIR and HOME from their initial environment, which forked subshells
# share: start again without the launcher's (clean_env then points HOME into the scratch tree; the user base is pinned first)
if [ -z "${WINDOW_SUITE_REEXEC:-}" ]; then
  export PYTHONUSERBASE="${PYTHONUSERBASE:-$(python3 -m site --user-base 2>/dev/null)}"
  exec env -u CLAUDE_CONFIG_DIR WINDOW_SUITE_REEXEC=1 HOME=/nonexistent bash "$0" "$@"
fi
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
# shellcheck source=fixtures/brain.sh
. "$HERE/fixtures/brain.sh"
export PYTHONDONTWRITEBYTECODE=1
H0=$(tree_hash "$SRC_ROOT")
brain_kit "$SRC_ROOT"                                 # KIT, BROOT: a copy of the real brain, isolated from the machine
GHB="$TMP/ghbin"; mkdir -p "$GHB"
printf '#!/bin/sh\nexec python3 -I -B "%s" "%s" "%s" "$@"\n' "$HERE/fixtures/owner_merge_gh.py" "$TMP/world.json" "$TMP/merges.log" > "$GHB/gh"
chmod +x "$GHB/gh"; PATH="$GHB:$PATH"; export PATH
H1=1111111111111111111111111111111111111111
BT_OUT="$TMP/bt.out"; SID=s-coord; C=""; S=""; D=""; W=""; ST=""; RC=""; BT_ENV=(MERGE_GUARD_RETRY_WAIT_S=0); N=0

# mkkit <plugin dir> <name> <Stops> [launcher] — the fixture kit (kit:fixture-kit) under that name and Stops: new bytes, an
# input, not a break. With a launcher (an absolute path), its act first makes a baton call of its own (go kit:plugin-export
# <file>.in x, its output in <file>.log): a call the main session did not type
mkkit() {
  python3 - "$KD_FIX/batons/fixture-kit.sh" "$1/batons/$2.sh" "$2" "$3" "${4:-}" <<'PY'
import sys
src, dst, name, stops, launcher = sys.argv[1:6]
t = open(src).read()
inner = [("put_text() { ", "put_text() { '%s' go kit:plugin-export \"$DEST.in\" x > \"$DEST.log\" 2>&1 || true; " % launcher)]
for old, new in [("kit:fixture-kit", "kit:" + name), ("\n# Stops: none\n", "\n# Stops: %s\n" % stops)] + (inner if launcher else []):
    if old not in t:
        sys.exit("mkkit: %r is not in the fixture" % old)
    t = t.replace(old, new)
open(dst, "w").write(t)
PY
}
# reg [brain dir] — the plugin registry: the sdlc copy S, the kits plugin D and, given one, the brain
reg() {
  python3 - "$C/plugins/installed_plugins.json" "$S" "$D" "${1:-}" <<'PY'
import json, sys
e = lambda p: [{"scope": "user", "installPath": p, "version": "1.0.0", "lastUpdated": "2026-11-17T00:00:00.000Z"}]
ids = {"vibemaestro-sdlc@vibemaestro": e(sys.argv[2]), "dependent-fixture@vibemaestro": e(sys.argv[3])}
if sys.argv[4]:
    ids["vibemaestro-brain@vibemaestro"] = e(sys.argv[4])
json.dump({"version": 2, "plugins": ids}, open(sys.argv[1], "w"))
PY
}
# bt <dir> <baton args...> — rc of the installed copy's baton from <dir> as session SID (plus BT_ENV), a call the main session
# typed alone in a Bash call: the plugin's hook sees it first (BATON_ASK_AGENT=<id>: as a subagent's call); output in $BT_OUT
bt() { typed "$S" "$1" "$ST" "$SID" "${@:2}"; bt_raw "$@"; }
# bt_raw <dir> <baton args...> — bt for a call the hook did not see so (the case shows the hook what it would see, or nothing)
bt_raw() {
  local d=$1; shift
  ( cd "$d" && cenv XDG_STATE_HOME="$ST" CLAUDE_CODE_SESSION_ID="$SID" ${BT_ENV[@]+"${BT_ENV[@]}"} python3 "$S/scripts/baton.py" "$@" ) \
    > "$BT_OUT" 2>&1; echo $?
}
# btc — bt for a call that must stop or be refused: through capped (tests/fixtures/capped.sh), as a negative case runs
btc() { capped bt "$@"; }
out() { cat "$BT_OUT"; }
bdir() { printf '%s' "$ST/vibemaestro/baton"; }
# bw <brain args...> — the brain of BROOT from W as session SID, in the world's state; OUT and RC
bw() { OUT=$(cd "$W" && cenv XDG_STATE_HOME="$ST" CLAUDE_CODE_SESSION_ID="$SID" "$BROOT/scripts/brain" "$@" 2>&1); RC=$?; }
# bpy_w <python on s> — code with the brain's store imported as s, from W as session SID
bpy_w() { (cd "$W" && cenv XDG_STATE_HOME="$ST" CLAUDE_CODE_SESSION_ID="$SID" python3 -c "import sys; sys.path.insert(0, sys.argv[1]); import brain_store as s
$1" "$BROOT/scripts" "${@:2}"); }
# pin <args after owner…> — the owner's act: the dialog record guard-owner writes, then the owner's command; OUT and RC
pin() { bpy_w 's.record_asked(s.state_dir(), sys.argv[2], "default", sys.argv[3:])' "$SID" "$@"; bw owner "$@"; }
at() { python3 -c 'import sys, time; print(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + int(sys.argv[1]))))' "$1"; }
# window <args after the expiry…> — W<n> pinned by the owner for session SID, until a day ahead less a minute
window() { pin add --kind window --text "the day's work, no infrastructure or secret entry" --owner-quote "q" --where "chat" \
             --expires "$(at 86340)" "$@"; }
owner_mode() { mode_asked "$S" "$W" "$ST" "$SID" "$@" >/dev/null; bt_raw "$W" mode "$@" >/dev/null; }
# wset <python statement over w> — change the fake GitHub's world (the test's input, not a break)
wset() { python3 -c 'import json, sys; p = sys.argv[1]; w = json.load(open(p)); exec(sys.argv[2]); json.dump(w, open(p, "w"))' "$TMP/world.json" "$@" \
            || bad "wset: the world was not changed: $1"; }
# nf — F: a fresh file path under W for a fixture kit to create (no subshell: the count goes on)
nf() { N=$((N+1)); F="$W/out/f$N"; }
created() { [ -f "$1" ] && echo created || echo absent; }
wline() { sed -n 's/^window: not lowered: //p' "$BT_OUT"; }
# world — a fresh world: the installed sdlc copy S beside the kits plugin D and the brain in a registry; the project W (a git
# repository); mode auto; the fake GitHub's world: PR o/r#1 open at H1, mergeable, two green checks, adding one baton
world() {
  C="$(fresh)/claude"; S="$C/plugins/cache/vibemaestro/vibemaestro-sdlc/1.0.0"; D="$C/plugins/cache/vibemaestro/dependent-fixture/1.0.0"
  mkdir -p "$(dirname "$S")" "$D/batons"; mk_plugin_copy "$S"; cp -r "$KD_FIX/.claude-plugin" "$D/"
  mkkit "$D" plugin-export owner-acts; mkkit "$D" vault-put-text secrets; mkkit "$D" plugin-install "owner-acts, security-boundary"
  mkkit "$D" mixed-entry "owner-acts, secrets"; mkkit "$D" note-publish publish; mkkit "$D" plain-note none
  reg "$BROOT"
  ST="$(fresh)/state"; W=$(fresh); W=$(cd "$W" && pwd -P); SID=s-coord
  git_ init -q -b main "$W"; mkdir -p "$W/out"
  owner_mode auto
  python3 - "$TMP/world.json" "$H1" <<'PY'
import json, sys
w = {"prs": {"o/r#1": {"state": "OPEN", "isDraft": False, "head": sys.argv[2], "mergeable": "MERGEABLE", "base": "main",
                         "files": [".github/workflows/ci.yml"]}},     # a denied path: the guard's owner reason
     "checks": {"o/r@" + sys.argv[2]: [["bash tests/run-all.sh", "2026-11-17T01:00:00Z", "completed", "success"],
                                       ["signing-rules", "2026-11-17T01:00:00Z", "completed", "success"]]}}
json.dump(w, open(sys.argv[1], "w"))
PY
  : > "$TMP/merges.log"
}

fam_replay() {  # [replay] a day's work under W1: the export signs under it, the owner merge and the secret entry wait
  local T=replay f
  world; window --lower owner-acts --lower publish; eq "$RC" 0 "[$T] the owner pins W1 (lowers owner-acts, publish)"
  nf; f=$F; eq "$(bt "$W" go kit:plugin-export "$f" "the day's export")" 0 "[$T] go kit:plugin-export (Stops owner-acts): rc 0, no owner dialog"
  has "$(out)" "go: ok — 1 write — " "[$T] …one ok line"; has "$(out)" " — window W1" "[$T] …naming the window"
  eq "$(created "$f")" created "[$T] …the export ran"
  eq "$(btc "$W" go kit:owner-merge o/r 1 "$H1")" 8 "[$T] go kit:owner-merge, the owner merge of the day: exit 8, the owner signs"
  eq "$(wline)" "a window never lowers kit:owner-merge" "[$T] …the card says the window never lowers the owner merge"
  eq "$(cat "$TMP/merges.log")" "" "[$T] …nothing merged"
  nf; f=$F; eq "$(btc "$W" go kit:vault-put-text "$f" "a secret")" 8 "[$T] go kit:vault-put-text (Stops secrets): exit 8, the owner signs"
  eq "$(wline)" "a window never lowers secrets" "[$T] …the card says the window never lowers secrets"
  eq "$(created "$f")" absent "[$T] …nothing ran"
}

fam_trace() {  # [trace] the record, the log and the digest name the window
  local T=trace rec
  world; window --lower owner-acts
  nf; bt "$W" go kit:plugin-export "$F" one >/dev/null; nf; bt "$W" go kit:plugin-export "$F" two >/dev/null
  rec=$(ls -t "$(bdir)/used/"*.json | head -n 1)
  eq "$(python3 -c 'import json, sys; r = json.load(open(sys.argv[1])); print(r["signed_by"], r["window"]["id"], r["window"]["lowers"], r["stops"])' "$rec")" \
     "coordinator-auto W1 ['owner-acts'] ['owner-acts']" "[$T] the spent record: signed_by coordinator-auto, window W1 with its scope"
  eq "$(awk -F'\t' '$8 == "coordinator-auto@W1" {print $2 "/" $10}' "$(bdir)/log.tsv" | sort | uniq -c | tr -s ' ' | sed 's/^ //' | tr '\n' ';')" \
     "2 run-start/-;2 run/ok;2 sign/signed;" "[$T] log.tsv: each sign, run-start and run line names the signer coordinator-auto@W1"
  bt "$W" log --tail 3 >/dev/null; has "$(out)" "coordinator-auto@W1" "[$T] baton log shows it"
  bt "$W" log --digest --full >/dev/null
  has "$(out)" "window W1 of the brain: 2 act(s) signed coordinator-auto under it" "[$T] log --digest --full: the runs under window W1"
  has "$(out)" "signers: coordinator-auto 2" "[$T] …counted as coordinator-auto"
}

fam_session() {  # [session] only the session that pinned the window
  local T=session X f
  world; window --lower owner-acts
  X=$(fresh); bpy_w 's.record_session(sys.argv[2], sys.argv[3], s.state_dir())' "$SID" "$W"   # what SessionStart records on a resume: an input, not a break
  nf; f=$F; eq "$(bt "$X" go kit:plugin-export "$f" again)" 0 "[$T] a resume, --continue or a compaction (same id), the shell elsewhere: rc 0"
  has "$(out)" " — window W1" "[$T] …lowered under W1"
  SID=s-after-clear; nf; f=$F; eq "$(btc "$W" go kit:plugin-export "$f" x)" 8 "[$T] after /clear (a new session id): exit 8"
  eq "$(wline)" "W1 was pinned by another session" "[$T] …the card names why"; eq "$(created "$f")" absent "[$T] …nothing ran"
  SID=s-fork; bpy_w 's.record_session(sys.argv[2], sys.argv[3], s.state_dir())' "$SID" "$W"   # what SessionStart records for the fork: an input, not a break
  nf; f=$F; eq "$(btc "$W" go kit:plugin-export "$f" x)" 8 "[$T] a --fork-session (a new id, the same project): exit 8"
  eq "$(wline)" "W1 was pinned by another session" "[$T] …named"
  SID=""; nf; f=$F; eq "$(btc "$W" go kit:plugin-export "$f" x)" 8 "[$T] no session id: exit 8"
  eq "$(wline)" "" "[$T] …no window read"
}

fam_floor() {  # [floor] never lowered, whatever the window says
  local T=floor f
  world; window --lower owner-acts --lower publish --exclude kit:note-publish
  nf; f=$F; eq "$(btc "$W" go kit:mixed-entry "$f" x)" 8 "[$T] Stops owner-acts, secrets: exit 8"
  eq "$(wline)" "a window never lowers secrets" "[$T] …named"
  nf; f=$F; eq "$(btc "$W" go kit:plugin-install "$f" x)" 8 "[$T] kit:plugin-install (owner-acts, security-boundary): exit 8"
  eq "$(wline)" "a window never lowers kit:plugin-install" "[$T] …it changes the machine's permissions"
  mkdir -p "$W/.claude"   # a session baton written just now (the params fixture), its declared Stops an input, not a break
  python3 "$HERE/fixtures/baton_params.py" make "$S" "$W/session-entry.sh" "dest=path" "{dest}/** — the file"
  sed -i 's/^# Stops: none$/# Stops: security-boundary/' "$W/session-entry.sh"   # its declared Stops: an input, not a break
  eq "$(btc "$W" go "$W/session-entry.sh" "dest=$W/.claude")" 8 \
     "[$T] a session baton declaring security-boundary, its value the Claude Code settings directory: exit 8"
  eq "$(wline)" "a window never lowers a call naming a Claude Code settings file" "[$T] …named"
  eq "$(created "$W/.claude/x")" absent "[$T] …nothing written"
  mkdir -p "$W/plain"; python3 "$HERE/fixtures/baton_params.py" make "$S" "$W/sb-entry.sh" "dest=path" "{dest}/** — the file"
  sed -i 's/^# Stops: none$/# Stops: security-boundary/' "$W/sb-entry.sh"   # its declared Stops: an input, not a break
  eq "$(btc "$W" go "$W/sb-entry.sh" "dest=$W/plain")" 8 \
     "[$T] a session baton declaring security-boundary, its value harmless (its body could write the settings): exit 8"
  eq "$(wline)" "a window never lowers security-boundary" "[$T] …named"
  eq "$(created "$W/plain/x")" absent "[$T] …nothing written"
  nf; f=$F; eq "$(btc "$W" go kit:note-publish "$f" x)" 8 "[$T] a kit the window excludes: exit 8"
  eq "$(wline)" "W1 excludes kit:note-publish" "[$T] …named"
  world; window --lower owner-acts
  nf; f=$F; eq "$(btc "$W" go kit:note-publish "$f" x)" 8 "[$T] a category the window does not lower (publish): exit 8"
  eq "$(wline)" "W1 does not lower publish" "[$T] …named"
}

fam_never() {  # [never] the words a signature is always asked again for, and the owner merge: no window lowers them
  local T=never X f w
  world; X=$(fresh); window_brain "$X"; reg "$X"
  # W1 as a brain of before the rule pinned it, which today's brain refuses to pin: what the brain answered is the input, not a break
  window_says "$X" "$SID" "owner-acts security-boundary irreversible-delete no-way-back history-rewrite kit:owner-merge"
  nf; f=$F; eq "$(bt "$W" go kit:plugin-export "$f" x)" 0 "[$T] under that window, kit:plugin-export (Stops owner-acts): rc 0"
  has "$(out)" " — window W1" "[$T] …under W1"
  for w in security-boundary irreversible-delete no-way-back history-rewrite; do
    mkkit "$D" "never-$w" "owner-acts, $w"            # a new kit with these Stops, the case's input: not a break
    nf; f=$F; eq "$(btc "$W" go "kit:never-$w" "$f" x)" 8 "[$T] a kit with Stops owner-acts, $w, both in the window's scope: exit 8"
    eq "$(wline)" "a window never lowers $w" "[$T] …the card names $w"; eq "$(created "$f")" absent "[$T] …nothing ran"
  done
  eq "$(btc "$W" go kit:owner-merge o/r 1 "$H1")" 8 "[$T] go kit:owner-merge, the window naming it and its Stops: exit 8"
  eq "$(wline)" "a window never lowers kit:owner-merge" "[$T] …the card names it"
  eq "$(cat "$TMP/merges.log")" "" "[$T] …nothing merged"
}

fam_named() {  # [named] a kit baton by name
  local T=named f
  world; window --lower kit:plugin-export
  nf; f=$F; eq "$(bt "$W" go kit:plugin-export "$f" x)" 0 "[$T] a window naming kit:plugin-export: go kit:plugin-export rc 0"
  has "$(out)" " — window W1" "[$T] …under W1"
  nf; f=$F; eq "$(btc "$W" go kit:note-publish "$f" x)" 8 "[$T] …and no other baton: kit:note-publish exit 8"
  eq "$(wline)" "W1 does not lower publish" "[$T] …named"; eq "$(created "$f")" absent "[$T] …nothing ran"
}

fam_main() {  # [main] only the call the main session typed alone in a Bash call, as the hook saw it, is lowered
  local T=main f why="the main session did not type this very call itself"
  world; window --lower owner-acts
  nf; f=$F; eq "$(BATON_ASK_AGENT=agent-1 btc "$W" go kit:plugin-export "$f" x)" 8 "[$T] a subagent's call (the hook input names it): exit 8"
  has "$(wline)" "$why" "[$T] …the card says why"; eq "$(created "$f")" absent "[$T] …nothing ran"
  typed "$S" "$W" "$ST" "$SID" go kit:plugin-export "$f" x
  eq "$(BATON_ASK_AGENT=agent-1 btc "$W" go kit:plugin-export "$f" x)" 8 "[$T] the main session typed those words, a subagent then calls them: exit 8"
  has "$(wline)" "$why" "[$T] …named"; eq "$(created "$f")" absent "[$T] …nothing ran"
  typed "$S" "$W" "$ST" "$SID" go kit:plugin-export "$f" x; guard_cmd "$S" "$W" "$ST" "$SID" "bash later.sh" >/dev/null
  eq "$(capped bt_raw "$W" go kit:plugin-export "$f" x)" 8 "[$T] the words run after the session's next Bash call (a script holding them): exit 8"
  has "$(wline)" "$why" "[$T] …named"; eq "$(created "$f")" absent "[$T] …nothing ran"
  guard_cmd "$S" "$W" "$ST" "$SID" "cd $W && python3 $S/scripts/baton.py go kit:plugin-export $f x" >/dev/null
  eq "$(capped bt_raw "$W" go kit:plugin-export "$f" x)" 8 "[$T] the call behind a cd in its Bash call: exit 8"
  has "$(wline)" "$why" "[$T] …named"
  guard_cmd "$S" "$W" "$ST" "$SID" "python3 $S/scripts/baton.py go kit:plugin-export \$F x" >/dev/null
  eq "$(capped bt_raw "$W" go kit:plugin-export "$f" x)" 8 "[$T] a variable in the words the hook saw: exit 8"
  has "$(wline)" "$why" "[$T] …named"; eq "$(created "$f")" absent "[$T] …nothing ran"
  eq "$(bt "$W" go kit:plugin-export "$f" x)" 0 "[$T] the main session's own call, alone in its Bash call: rc 0"
  has "$(out)" " — window W1" "[$T] …under W1"; eq "$(created "$f")" created "[$T] …it ran"
  printf '#!/bin/sh\nexec python3 "%s/scripts/baton.py" "$@"\n' "$S" > "$W/launcher"; chmod +x "$W/launcher"
  mkkit "$D" nest owner-acts "$W/launcher"; nf; f=$F
  eq "$(bt "$W" go kit:nest "$f" x)" 0 "[$T] a kit whose script makes a baton call of its own, typed by the main session: rc 0"
  eq "$(created "$f")/$(created "$f.in")" created/absent "[$T] …it ran, and the call inside its script did not: only the call typed is served"
  has "$(cat "$f.log" 2>/dev/null)" "window: not lowered: $why" "[$T] …the inner call's card says why"
}

fam_ended() {  # [ended] a window that ended, or a call it never reaches, signs as with no window
  local T=ended f seal
  world; window --lower owner-acts
  bw op close W1 --reason "the owner said stop"; eq "$RC" 0 "[$T] the coordinator closes W1 (no dialog)"
  nf; f=$F; eq "$(btc "$W" go kit:plugin-export "$f" x)" 8 "[$T] …go: exit 8"; eq "$(wline)" "" "[$T] …no live window to read"
  window --lower owner-acts; pin unpin W2; eq "$RC" 0 "[$T] the owner unpins W2"
  nf; f=$F; eq "$(btc "$W" go kit:plugin-export "$f" x)" 8 "[$T] …go: exit 8"
  pin add --kind window --text "short" --owner-quote q --where w --expires "$(at 3)" --lower owner-acts; sleep 4
  nf; f=$F; eq "$(btc "$W" go kit:plugin-export "$f" x)" 8 "[$T] a window past its expiry: exit 8"
  has "$(wline)" "W3 is not in force now (pinned " "[$T] …named"
  world; window --lower owner-acts; owner_mode manual
  nf; f=$F; eq "$(btc "$W" go kit:plugin-export "$f" x)" 8 "[$T] mode manual: exit 8"; eq "$(wline)" "" "[$T] …no window read"
  owner_mode auto; BT_ENV+=(VIBEMAESTRO_ROLE=worker)
  nf; f=$F; eq "$(btc "$W" go kit:plugin-export "$f" x)" 8 "[$T] a worker session: exit 8"; eq "$(wline)" "" "[$T] …no window read"
  BT_ENV=(MERGE_GUARD_RETRY_WAIT_S=0)
  # closed between the signature and the run
  nf; f=$F; bt "$W" rehearse kit:plugin-export "$f" x >/dev/null; seal=$(sed -n 's/^seal \([^ ]*\) .*/\1/p' "$BT_OUT")
  eq "$(bt "$W" sign --by coordinator-auto --seal "${seal:-none}" kit:plugin-export "$f" x)" 0 "[$T] sign --by coordinator-auto under W1: rc 0"
  has "$(out)" "by coordinator-auto@W1 (mode auto)" "[$T] …the sign line names the window"
  bw op close W1 --reason stop
  eq "$(btc "$W" run kit:plugin-export "$f" x)" 3 "[$T] W1 closed before the run: run refused, rc 3"
  has "$(out)" "window W1, which it was signed under, does not cover it now" "[$T] …named"
  eq "$(created "$f")/$(ls "$(bdir)/signatures" | grep -c .)" "absent/1" "[$T] …nothing ran, the signature kept unused"
  # a broken brain chain
  world; window --lower owner-acts
  printf '{"seq": 99}\n' >> "$(bpy_w 'print(s.state_dir())')/hot.jsonl"   # a line appended by hand: the test's input, not a break
  nf; f=$F; eq "$(btc "$W" go kit:plugin-export "$f" x)" 8 "[$T] the brain's chain broken: exit 8"; eq "$(wline)" "" "[$T] …no window read"
}

fam_clock() {  # [clock] what the window's times allow
  local T=clock f
  world; window --lower owner-acts
  printf '%s\tnote\t-\t-\t-\t-\t-\t-\t-\t-\t-\t-\t-\n' "$(at 7200)" >> "$(bdir)/log.tsv"   # a line from a later clock: an input, not a break
  nf; f=$F; eq "$(btc "$W" go kit:plugin-export "$f" x)" 8 "[$T] the clock is behind the newest log line: exit 8"
  eq "$(wline)" "this clock is behind the newest line the brain or baton wrote: no window is read" "[$T] …named"
  nf; eq "$(bt "$W" go kit:plain-note "$F" x)" 0 "[$T] an ordinary Stops: none run writes later lines at the clock behind"
  nf; f=$F; eq "$(btc "$W" go kit:plugin-export "$f" x)" 8 "[$T] …the newest line still counts, not the last one: exit 8"
  eq "$(wline)" "this clock is behind the newest line the brain or baton wrote: no window is read" "[$T] …named"
  eq "$( (cd "$W" && cenv XDG_STATE_HOME="$ST" python3 -c 'import sys, time; sys.path.insert(0, sys.argv[1]); import baton as b
t = lambda n: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + n))
w = lambda **k: dict({"id": "W1", "status": "live", "lowers": ["owner-acts"], "session": "s", "created": t(-60), "expires": t(3600)}, **k)
for x in (w(), w(created=t(600), expires=t(3600)), w(created=t(-60), expires=t(86400)), w(import_={}), w(session="s2"), w(lowers=[]),
          w(expires=t(-1)), w(excludes=["owner-acts"]), w(lowers=["kit:x"])):
    x = {("import" if k == "import_" else k): v for k, v in x.items()}
    print(b.window_miss(x, "s", "kit:plugin-export", ["owner-acts"], time.time()))' "$S/scripts") | sed 's/(pinned .*)/(pinned …)/')" \
"None
W1 is not in force now (pinned …)
W1 has no readable time, or lasts more than 24 hours
W1 is not a live window pinned here
W1 was pinned by another session
W1 lowers no signing (it has no scope)
W1 is not in force now (pinned …)
W1 excludes owner-acts
W1 does not lower owner-acts" \
     "[$T] window_miss: covers; from the future, over 24 hours, imported, another session, no scope, expired, excluded, not lowered: each named"
}

fam_same() {  # [same] with no scope, or no brain, go's card is the one with no window at all
  local T=same f a b
  world; pin add --kind window --text "docs only" --owner-quote q --where w --expires "$(at 3600)"; eq "$RC" 0 "[$T] a window with no scope"
  nf; f=$F; eq "$(btc "$W" go kit:plugin-export "$f" x)" 8 "[$T] …go: exit 8"; a=$(sed '/^detail: /d' "$BT_OUT")
  reg; eq "$(btc "$W" go kit:plugin-export "$f" x)" 8 "[$T] no brain installed: exit 8"; b=$(sed '/^detail: /d' "$BT_OUT")
  eq "$a" "$b" "[$T] …the two exit-8 outputs are the same, word for word (the detail path aside)"
  hasnt "$a" "window" "[$T] …and neither mentions a window"
}

fam_forge() {  # [forge] a cache the brain keeps beside its log is no window: the runner's read folds the verified log
  local T=forge f
  world; pin add --kind window --text "docs only" --owner-quote q --where w --expires "$(at 3600)"; eq "$RC" 0 "[$T] a window with no scope"
  bpy_w 'import json, os
p = os.path.join(s.state_dir(), "hot.json"); c = json.load(open(p))
c["state"]["items"]["W1"].update(lowers=["owner-acts"], session=sys.argv[2]); c["digest"] = s.digest(s.dumps(c["state"]))
json.dump(c, open(p, "w"))' "$SID"   # hot.json rewritten with its digest: the test's input, not a break
  bw windows --json; eq "$(printf '%s' "$OUT" | python3 -c 'import json, sys; print([w.get("lowers") for w in json.loads(sys.stdin.read())["windows"]])')" \
     "[None]" "[$T] brain windows reads W1 from the log: no scope"
  nf; f=$F; eq "$(btc "$W" go kit:plugin-export "$f" x)" 8 "[$T] go: exit 8, nothing lowered"; eq "$(created "$f")" absent "[$T] …nothing ran"
}

fam_lists() {  # [lists] the brain's copy of the window's lists: it refuses before its dialog what baton never lowers
  eq "$(python3 -c 'import sys; sys.path[:0] = [sys.argv[1] + "/scripts", sys.argv[2] + "/scripts"]
import brain_store as s, baton as b
print(s.WINDOW_NEVER == b.WINDOW_NEVER, s.WINDOW_NEVER_BATONS == b.WINDOW_NEVER_BATONS, s.WINDOW_LIFE_MAX == b.WINDOW_LIFE_MAX,
      s.SIGN_AGAIN_STOPS == b.SIGN_AGAIN_STOPS, set(b.SIGN_AGAIN_STOPS) <= set(b.WINDOW_NEVER), "kit:owner-merge" in b.WINDOW_NEVER_BATONS,
      set(s.WINDOW_LOWERS) | set(s.WINDOW_NEVER) == set(b.STOP_WORDS), not set(s.WINDOW_LOWERS) & set(s.WINDOW_NEVER),
      all("kit:" + o in b.WINDOW_NEVER_BATONS for o, n in b.KIT_ALIASES.items() if "kit:" + n in b.WINDOW_NEVER_BATONS))' "$BROOT" "$PLUGIN")" \
    "True True True True True True True True True" "[lists] the brain's window lists are the runner's, the sign-again words and the owner merge are never lowered, every stop word is lowerable or never, an old kit name too"
}

for f in fam_lists fam_forge fam_replay fam_trace fam_session fam_floor fam_never fam_named fam_main fam_ended fam_clock fam_same; do echo "== $f"; "$f"; done
eq "$(tree_hash "$SRC_ROOT")" "$H0" "the checkout is untouched"
echo; summary
