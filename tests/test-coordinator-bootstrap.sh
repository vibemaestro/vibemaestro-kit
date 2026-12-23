#!/bin/bash
# =============================================================================
# kit:bootstrap (old name kit:coordinator-bootstrap): the machine bootstrap as one owner-signed kit run, on fake machines in one temp dir
# =============================================================================
# Run: bash tests/test-coordinator-bootstrap.sh
#
# A machine is a scratch HOME with its own Claude
# Code directory (CLAUDE_CONFIG_DIR), state directory (XDG_STATE_HOME) and project, and a copy of the plugin under test in its
# plugin cache with a registry entry, so the launcher the run installs accepts it; a fake `gh` answers `auth status`. Families:
#   [F] a fresh machine (no settings, no launcher): go stops for the owner; signed and run, permissions --check is rc 0, the
#       mode stays manual, the rules added are exactly the printed block; run again: refused, nothing to do, nothing changed
#   [B] machines already set up, or with settings of their own: refused byte for byte, or merged with every other key, rule and
#       explicit attribution value kept
#   [U] undo through baton's own path (a copy whose post-check fails): the settings and the launcher come back byte for byte, a
#       created settings file goes again; a settings file that changed since the run is left alone (rc 5)
#   [V] a session whose sdlc is not the registry's (an older copy left in the cache): rehearse is refused with one line naming both
#       versions, rc 3, nothing written or signed; the installed copy rehearses
#   [R] a merge that cannot reach permissions --check rc 0 is refused at rehearse; nothing written
#   [S] a baton allow rule of another sdlc version in the user settings: the plan names it, the run removes exactly it, undo puts the
#       file back byte for byte; none left: nothing to do; the same rule only in the project settings or in ask: refused, nothing removed
#   [P] the engine sha256 covers the package baton_parts beside baton.py: the files it hashes, in path order; a byte more in a
#       file of the package after the plan: each write of the engine and baton's run are refused, nothing written
#   [N] a second profile (CLAUDE_CONFIG_DIR=~/.claude-two) whose plugins and settings.json link to ~/.claude's: signed and run,
#       the rules land in the real file, the link stays, both profiles' permissions --check are rc 0, a second run has nothing to
#       do; a settings link outside every ~/.claude*, to a world-writable file, dangling or to a directory: refused at rehearse,
#       naming the real path, nothing written
#   [D] the defaults (bashOutputMaxChars 10000): added to the user settings only when no settings scope, no `env` block and not the
#       environment sets it and the Claude Code on PATH (a fake answering FAKE_CLAUDE_VERSION) is one that knows the key; a value
#       already there is kept byte for byte; a machine already set up but for the key gets a plan that adds only the key
#   [G] the report: a dependent plugin's lines only when it is installed (the fixture tests/fixtures/dependent-plugin), and only
#       its CHECK lines; a plugin that does not declare the dependency adds none; no path under the machine's home in a CHECK line
# Assertions read exit codes, files, sha256 and JSON; of the output only the CHECK names, REFUSE and the baton verdict lines.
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
DEP="$SRC_ROOT/tests/fixtures/dependent-plugin"; DEPN=dependent-fixture
TMP=$(mktemp -d); TMP=$(cd "$TMP" && pwd -P)
trap 'rm -rf "$TMP"' EXIT
clean_env "$TMP"
export PYTHONDONTWRITEBYTECODE=1
H0=$(tree_hash "$SRC_ROOT")

FB="$TMP/fakebin"; mkdir -p "$FB"
printf '#!/bin/sh\n[ "$1 $2" = "auth status" ] && exit "${FAKE_GH_AUTH:-0}"\necho "fake gh: unexpected $*" >&2; exit 2\n' > "$FB/gh"
chmod +x "$FB/gh"
# a fake claude: `--version` prints FAKE_CLAUDE_VERSION when set, else fails, so the real one on the machine never decides a default
printf '#!/bin/sh\n[ "$1" = --version ] && [ -n "${FAKE_CLAUDE_VERSION:-}" ] && { echo "$FAKE_CLAUDE_VERSION (Claude Code)"; exit 0; }\nexit 1\n' > "$FB/claude"
chmod +x "$FB/claude"; PATH="$FB:$PATH"; export PATH

OUT="$TMP/out"; M=""; MP=""
sha_of() { python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest())' "$1"; }
# version_of <plugin dir> — the cache directory Claude Code would name: the manifest version, else a commit SHA (the private kit
# carries no version: a git marketplace keys the install by its commit; $SUBDIR, when set, names it as a git-subdir source does)
version_of() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("version") or sys.argv[2])' "$1/.claude-plugin/plugin.json" "${SUBDIR:-4dc7de6c9e01}"; }
# unversioned <plugin dir> <new dir> — a copy whose manifest carries no `version` (the private kit's shape)
unversioned() {
  cp -R "$1" "$2"
  python3 -c 'import json,sys; p=sys.argv[1]; d=json.load(open(p)); d.pop("version", None); json.dump(d, open(p, "w"), indent=2)' "$2/.claude-plugin/plugin.json"
}
# machine <plugin copy> [dependent plugin copy] — a new fake machine in $M with the plugin installed in its cache ($MP); $DEPDIR,
# when set, names the dependent plugin's directory
machine() {
  local base v g
  M="$(fresh)/m"; base="$M/home/.claude/plugins/cache/vibemaestro"
  mkdir -p "$M/state" "$M/proj" "$base/vibemaestro-sdlc"
  v=$(version_of "$1"); MP="$base/vibemaestro-sdlc/$v"; cp -R "$1" "$MP"; baton_isolate "$MP"
  if [ -n "${2:-}" ]; then
    g="$base/$DEPN/${DEPDIR:-$(version_of "$2")}"; mkdir -p "$(dirname "$g")"; cp -R "$2" "$g"
    printf '{"version": 2, "plugins": {"vibemaestro-sdlc@vibemaestro": [{"installPath": "%s"}], "%s@vibemaestro": [{"installPath": "%s"}]}}\n' "$MP" "$DEPN" "$g" \
      > "$M/home/.claude/plugins/installed_plugins.json"
  else
    printf '{"version": 2, "plugins": {"vibemaestro-sdlc@vibemaestro": [{"installPath": "%s"}]}}\n' "$MP" > "$M/home/.claude/plugins/installed_plugins.json"
  fi
}
SETTINGS() { printf '%s' "$M/home/.claude/settings.json"; }
LAUNCHER() { printf '%s' "$M/state/vibemaestro/baton/bin/baton"; }
# b <baton args...> — rc of the machine's own baton.py, run from its project; the output is in $OUT. A `sign --by owner` first goes
# through the plugin's guard hook (owner_asked), as in a session whose owner clicks the dialog: no ask rule is needed for it.
b() {
  local BT_ENV=(HOME="$M/home" CLAUDE_CONFIG_DIR="${TWO:-$M/home/.claude}" CLAUDE_PROJECT_DIR="$M/proj")
  [ "${1:-} ${2:-} ${3:-}" = "sign --by owner" ] && owner_asked "$MP" "$M/proj" "$M/state" s-owner "${@:2}" >/dev/null
  [ "${1:-}" = mode ] && [ $# -gt 1 ] && mode_asked "$MP" "$M/proj" "$M/state" s-owner "${@:2}" >/dev/null
  ( cd "$M/proj" && cenv HOME="$M/home" CLAUDE_CONFIG_DIR="${TWO:-$M/home/.claude}" XDG_STATE_HOME="$M/state" CLAUDE_PROJECT_DIR="$M/proj" \
      CLAUDE_CODE_SESSION_ID=s-owner ${FIXTURE_REPORT:+FIXTURE_REPORT="$FIXTURE_REPORT"} ${FAKE_GH_AUTH:+FAKE_GH_AUTH="$FAKE_GH_AUTH"} \
      ${FAKE_CLAUDE_VERSION:+FAKE_CLAUDE_VERSION="$FAKE_CLAUDE_VERSION"} ${ENV_BMOL:+BASH_MAX_OUTPUT_LENGTH="$ENV_BMOL"} \
      python3 "$MP/scripts/baton.py" "$@" ) > "$OUT" 2>&1
  echo $?
}
# gate <args...> — rc of the machine's own engine, called directly as a session could; the output is in $OUT
gate() {
  ( cd "$M/proj" && cenv HOME="$M/home" CLAUDE_CONFIG_DIR="${TWO:-$M/home/.claude}" XDG_STATE_HOME="$M/state" CLAUDE_PROJECT_DIR="$M/proj" \
      ${FAKE_CLAUDE_VERSION:+FAKE_CLAUDE_VERSION="$FAKE_CLAUDE_VERSION"} python3 -I -B "$MP/gates/bootstrap.py" "$@" ) > "$OUT" 2>&1
  echo $?
}
# gate_in <phase> <plan file> <args...> — gate, with BATON_PHASE and BATON_PLAN set as baton sets them for a phase
gate_in() {
  local ph=$1 pl=$2; shift 2
  ( cd "$M/proj" && cenv HOME="$M/home" CLAUDE_CONFIG_DIR="${TWO:-$M/home/.claude}" XDG_STATE_HOME="$M/state" CLAUDE_PROJECT_DIR="$M/proj" \
      BATON_PHASE="$ph" BATON_PLAN="$pl" python3 -I -B "$MP/gates/bootstrap.py" "$@" ) > "$OUT" 2>&1
  echo $?
}
# owner_run — rehearse, sign as the owner with the seal shown, run; prints "<sign rc>/<run rc>"; K names the kit (kit:bootstrap)
owner_run() {
  local seal s k=${K:-kit:bootstrap}
  b rehearse "$k" >/dev/null
  seal=$(sed -n 's/^seal \([^ ]*\) .*/\1/p' "$OUT")
  s=$(b sign --by owner --seal "${seal:-none}" "$k")
  printf '%s/%s' "$s" "$(b run "$k")"
}
# printed — the block `permissions --print` prints on this machine, as JSON (stdout only)
printed() {
  ( cd "$M/proj" && cenv HOME="$M/home" CLAUDE_CONFIG_DIR="${TWO:-$M/home/.claude}" XDG_STATE_HOME="$M/state" CLAUDE_PROJECT_DIR="$M/proj" \
      python3 "$MP/scripts/baton.py" permissions --print ) 2>/dev/null
}
# list_sha <file>... — the engine sha256 over that list: the sha256 of each file's sha256 line, in the order given
list_sha() {
  python3 -c 'import hashlib, sys
h = hashlib.sha256()
for p in sys.argv[1:]:
    h.update(hashlib.sha256(open(p, "rb").read()).hexdigest().encode() + b"\n")
print(h.hexdigest())' "$@"
}
# plan_shas — the engine sha256 of each plan line in $OUT, one per distinct value
plan_shas() { sed -n 's/^  PLAN bootstrap .*, engine sha256 \([0-9a-f]\{64\}\)$/\1/p' "$OUT" | sort -u; }
# jq_ <file> <python expression over d> — one value of a JSON file
jq_() { python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(eval(sys.argv[2]))' "$1" "$2"; }
# set_up_by_hand — what a machine set up before this run holds: the launcher, and the printed block merged into the settings
set_up_by_hand() {
  b permissions --install-launcher >/dev/null
  printed > "$TMP/block.json"
  python3 - "$(SETTINGS)" "$TMP/block.json" <<'PY'
import json, os, sys
path, block = sys.argv[1:3]
s = json.load(open(path)) if os.path.exists(path) else {}
blk = json.load(open(block))
for k, v in blk["permissions"].items():
    have = s.setdefault("permissions", {}).setdefault(k, [])
    have += [x for x in v if x not in have]
s.setdefault("attribution", blk["attribution"])
open(path, "w").write(json.dumps(s, indent=4))
PY
}
# fail_postcheck <plugin copy> [line] — that copy's kit run fails its post-check after doing <line>, so run must undo
fail_postcheck() {
  python3 - "$1/batons/bootstrap.sh" "${2:-true}" <<'PY'
import re, sys
p, extra = sys.argv[1:3]
t = open(p).read()
t, n = re.subn(r"\npostcheck\(\) \{\n", "\npostcheck() {\n  %s\n  return 1\n" % extra, t, count=1)
assert n == 1, "no postcheck() in " + p
open(p, "w").write(t)
PY
}

fam_fresh() {
  local P=$1 s l sigs seal
  machine "$P"
  eq "$(b check kit:bootstrap)" 0 "[F] check kit:bootstrap: rc 0"
  eq "$(b rehearse kit:bootstrap)" 0 "[F] rehearse on a fresh machine: rc 0"
  hasline "$(cat "$OUT")" "  PLAN-COUNT 2" "[F] …two writes: the launcher and the settings"
  has "$(cat "$OUT")" "CHECK launcher: missing" "[F] …the report names the launcher missing"
  has "$(cat "$OUT")" "CHECK mode: manual" "[F] …and the mode manual"
  eq "$(b go kit:bootstrap)" 8 "[F] go: exit 8 (Stops security-boundary: the owner signs)"
  [ ! -e "$(SETTINGS)" ] && [ ! -e "$(LAUNCHER)" ] && ok "[F] …nothing written before the owner's signature" || bad "[F] …nothing written before the owner's signature"
  eq "$(b sign --by coordinator-auto --seal x kit:bootstrap)" 3 "[F] the session cannot sign it as coordinator-auto: rc 3"
  eq "$(owner_run)" "0/0" "[F] signed by the owner and run: rc 0"
  eq "$(b permissions --check)" 0 "[F] …permissions --check: rc 0"
  [ -x "$(LAUNCHER)" ] && ok "[F] …the launcher is installed" || bad "[F] …the launcher is installed"
  b mode >/dev/null; eq "$(grep -v '^baton: mode ' "$OUT" | tail -n 1)" manual "[F] …the mode is still manual"
  [ ! -e "$M/state/vibemaestro/baton/mode" ] && ok "[F] …and the mode file was never written" || bad "[F] …and the mode file was never written"
  b permissions --check >/dev/null
  has "$(cat "$OUT")" "baton permissions: mode manual (from the default)" "[F] …the check says nobody chose the mode: the line step 5 of the skill asks on"
  printed > "$TMP/printed.json"
  eq "$(jq_ "$(SETTINGS)" 'json.dumps(d, sort_keys=True)')" "$(jq_ "$TMP/printed.json" 'json.dumps(d, sort_keys=True)')" \
     "[F] the added rules equal the printed block exactly (no rule beyond it)"
  s=$(sha_of "$(SETTINGS)"); l=$(sha_of "$(LAUNCHER)"); sigs=$(ls "$M/state/vibemaestro/baton/signatures" | wc -l | tr -d ' ')
  eq "$(b rehearse kit:bootstrap)" 1 "[F] run again: the rehearse fails (rc 1)"
  has "$(cat "$OUT")" "REFUSE nothing to do" "[F] …REFUSE nothing to do"
  has "$(cat "$OUT")" "the rehearse phase exited 3" "[F] …the run's own exit is 3"
  eq "$(b go kit:bootstrap)" 1 "[F] go again: rc 1, stopped at rehearse"
  eq "$(sha_of "$(SETTINGS)")/$(sha_of "$(LAUNCHER)")" "$s/$l" "[F] …the settings and the launcher are unchanged"
  eq "$(ls "$M/state/vibemaestro/baton/signatures" | wc -l | tr -d ' ')" "$sigs" "[F] …and nothing was signed"
  eq "$(b mode manual)" 0 "[F] the owner answers manual, in the dialog: rc 0"
  b permissions --check >/dev/null
  has "$(cat "$OUT")" "baton permissions: mode manual (from the owner's choice)" "[F] …manual chosen reads otherwise than manual by default: step 5 does not ask again"
  machine "$P"
  b rehearse kit:bootstrap >/dev/null
  has "$(grep '^  PLAN bootstrap ' "$OUT")" ", engine sha256 " "[F] every plan line binds the engine's sha256"
  seal=$(sed -n 's/^seal \([^ ]*\) .*/\1/p' "$OUT")
  eq "$(b sign --by owner --seal "${seal:-none}" kit:bootstrap)" 0 "[F] a second fresh machine: signed by the owner"
  printf '\n# changed after the signature\n' >> "$MP/gates/bootstrap.py"
  eq "$(b run kit:bootstrap)" 3 "[F] the engine edited after signing: run refused (rc 3)"
  [ ! -e "$(SETTINGS)" ] && [ ! -e "$(LAUNCHER)" ] && ok "[F] …nothing written" || bad "[F] …nothing written"
  machine "$P"
  b rehearse kit:bootstrap >/dev/null
  sed -n 's/^  PLAN \(bootstrap .*, engine sha256 \)[0-9a-f]\{64\}$/\1'"$(printf '0%.0s' $(seq 64))"'/p' "$OUT" > "$TMP/wrong-sha.plan"
  eq "$(wc -l < "$TMP/wrong-sha.plan" | tr -d ' ')" 2 "[F] instrument: a plan of both lines with another engine sha256"
  eq "$(gate do settings --expect-plan "$TMP/wrong-sha.plan")" 3 "[F] a write whose signed engine sha256 is not the engine's: refused (rc 3)"
  eq "$(gate do launcher --expect-plan "$TMP/wrong-sha.plan")" 3 "[F] …the launcher write too"
  [ ! -e "$(SETTINGS)" ] && [ ! -e "$(LAUNCHER)" ] && ok "[F] …and nothing written" || bad "[F] …and nothing written"
  eq "$(gate_in run "$TMP/wrong-sha.plan" plan)" 3 "[F] the run phase's plan under another engine sha256: refused (rc 3)"
  eq "$(gate_in rehearse "" plan)" 0 "[F] …control: the rehearse's plan: rc 0"
}

# fam_package: the plugin's own scripts/baton_parts files (none today) come from find, in byte order; the scratch files go under
# zz_scratch/, which sorts after every one of them.
fam_package() {
  local P=$1 k before seal n old
  machine "$P"; k="$MP/scripts/baton_parts/zz_scratch"
  old=("$MP/gates/bootstrap.py" "$MP/templates/baton-kinds/settings-merge.sh" "$MP/scripts/baton.py" "$MP/scripts/baton-launcher.py")
  while IFS= read -r n; do old+=("$n"); done < <(find "$MP/scripts/baton_parts" -name '*.py' 2>/dev/null | LC_ALL=C sort)
  b rehearse kit:bootstrap >/dev/null
  eq "$(plan_shas)" "$(list_sha "${old[@]}")" \
     "[P] the plugin as shipped: the engine sha256 is over the engine, the kind, baton.py, the launcher template and its package's own files, in that order"
  mkdir -p "$k/app" "$k/domain"
  printf 'Z = 1\n' > "$k/app/z.py"; printf 'B = 1\n' > "$k/b.py"; printf 'C = 1\n' > "$k/domain/c.py"; printf 'not code\n' > "$k/app/notes.txt"
  b rehearse kit:bootstrap >/dev/null; before=$(plan_shas)
  eq "$before" "$(list_sha "${old[@]}" "$k/app/z.py" "$k/b.py" "$k/domain/c.py")" \
     "[P] three more *.py under baton_parts: each follows, in path order (app/z.py before b.py), and no other file"
  sed -n 's/^  PLAN \(bootstrap .*\)$/\1/p' "$OUT" > "$TMP/pkg.plan"; seal=$(sed -n 's/^seal \([^ ]*\) .*/\1/p' "$OUT")
  eq "$(wc -l < "$TMP/pkg.plan" | tr -d ' ')" 2 "[P] instrument: the plan of both lines"
  eq "$(b sign --by owner --seal "${seal:-none}" kit:bootstrap)" 0 "[P] that plan signed by the owner"
  printf '#' >> "$k/domain/c.py"  # not a break: one byte more in a file this test made
  eq "$(gate do settings --expect-plan "$TMP/pkg.plan")/$(gate do launcher --expect-plan "$TMP/pkg.plan")" "3/3" \
     "[P] one byte more in a file of the package after the plan: each write of the engine refused (rc 3)"
  eq "$(b run kit:bootstrap)" 3 "[P] …and baton's run of the signed plan: refused (rc 3)"
  [ ! -e "$(SETTINGS)" ] && [ ! -e "$(LAUNCHER)" ] && ok "[P] …nothing written" || bad "[P] …nothing written"
  b rehearse kit:bootstrap >/dev/null
  eq "$(plan_shas)" "$(list_sha "${old[@]}" "$k/app/z.py" "$k/b.py" "$k/domain/c.py")" "[P] …a new rehearse binds the package as it is now: another engine sha256, over the file with its new byte"
  eq "$(owner_run)" "0/0" "[P] rehearsed and signed again with the package as it is now: run, rc 0 (the baton and the engine hash the same files)"
}

fam_setup() {
  local P=$1 s
  machine "$P"
  printf '{\n    "model": "x",\n    "permissions": {"allow": ["Bash(ls:*)"]}\n}' > "$(SETTINGS)"
  set_up_by_hand
  s=$(sha_of "$(SETTINGS)")
  eq "$(b permissions --check)" 0 "[B] control: the machine set up by hand passes permissions --check"
  eq "$(b rehearse kit:bootstrap)" 1 "[B] a machine already set up: rehearse fails"
  has "$(cat "$OUT")" "REFUSE nothing to do" "[B] …REFUSE nothing to do"
  eq "$(sha_of "$(SETTINGS)")" "$s" "[B] …the settings are byte-identical"
  machine "$P"
  printf '{"model": "x", "permissions": {"allow": ["Bash(ls:*)"], "deny": ["Edit(//x/**)"]}, "attribution": {"commit": "custom"}}' > "$(SETTINGS)"
  eq "$(owner_run)" "0/0" "[B] settings of its own: signed and run, rc 0"
  eq "$(jq_ "$(SETTINGS)" 'd["model"], d["permissions"]["allow"][0], d["permissions"]["deny"][0]')" "('x', 'Bash(ls:*)', 'Edit(//x/**)')" \
     "[B] …every other key and rule kept, in place"
  eq "$(jq_ "$(SETTINGS)" 'd["attribution"]["commit"]')" custom "[B] …an explicit attribution value is kept"
  eq "$(jq_ "$(SETTINGS)" 'sorted(d["attribution"])')" "['commit', 'pr', 'sessionUrl']" "[B] …the absent attribution keys are added"
  eq "$(b permissions --check)" 0 "[B] …permissions --check: rc 0"
  machine "$P"
  printf '{"attribution": false}\n' > "$(SETTINGS)"
  eq "$(owner_run)" "0/0" "[B] attribution false: signed and run, rc 0"
  eq "$(jq_ "$(SETTINGS)" 'd["attribution"]')" False "[B] …an explicit false is never flipped"
  machine "$P"
  b permissions --install-launcher >/dev/null; mkdir -p "$M/proj/.claude"; printed > "$TMP/block.json"
  python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); json.dump({"permissions": d["permissions"]}, open(sys.argv[2], "w"))' \
    "$TMP/block.json" "$M/proj/.claude/settings.json"
  printf '{"model": "x"}\n' > "$(SETTINGS)"
  eq "$(owner_run)" "0/0" "[B] rules in force from the project's settings, attribution absent: signed and run, rc 0"
  eq "$(jq_ "$(SETTINGS)" 'sorted(d)')" "['attribution', 'model']" "[B] …only attribution added: no rule again, no empty permissions object"
}

fam_defaults() {
  local P=$1 s
  export FAKE_CLAUDE_VERSION=2.1.290
  machine "$P"
  eq "$(gate report)" 0 "[D] report on a fresh machine: rc 0"
  has "$(cat "$OUT")" "CHECK default bashOutputMaxChars: absent (this run adds 10000: only a successful command's output is cut" \
      "[D] …the default is absent and the run adds 10000, for a successful command's output only"
  eq "$(owner_run)" "0/0" "[D] a fresh machine: signed and run, rc 0"
  eq "$(jq_ "$(SETTINGS)" 'd["bashOutputMaxChars"]')" 10000 "[D] …bashOutputMaxChars 10000 is in the user settings"
  eq "$(b rehearse kit:bootstrap)" 1 "[D] …run again: rehearse fails"
  has "$(cat "$OUT")" "REFUSE nothing to do" "[D] …nothing to do: the key is there"
  # a value of the owner's, in the user settings: kept, nothing to do
  machine "$P"
  printf '{"model": "x", "bashOutputMaxChars": 20000}\n' > "$(SETTINGS)"
  set_up_by_hand; s=$(sha_of "$(SETTINGS)")
  eq "$(gate report)" 0 "[D] a value of the owner's: report rc 0"
  has "$(cat "$OUT")" "CHECK default bashOutputMaxChars: set (in the user settings: kept)" "[D] …the report says it is set and kept"
  eq "$(b rehearse kit:bootstrap)" 1 "[D] …rehearse fails"
  has "$(cat "$OUT")" "REFUSE nothing to do" "[D] …nothing to do"
  eq "$(sha_of "$(SETTINGS)")" "$s" "[D] …the settings are byte-identical"
  # set in the project settings, or as BASH_MAX_OUTPUT_LENGTH in an env block or the environment: never added to the user settings
  machine "$P"; mkdir -p "$M/proj/.claude"; printf '{"bashOutputMaxChars": 5000}\n' > "$M/proj/.claude/settings.json"
  set_up_by_hand; s=$(sha_of "$(SETTINGS)")
  eq "$(b rehearse kit:bootstrap)/$(sha_of "$(SETTINGS)")" "1/$s" "[D] set in the project settings: nothing to do, the user settings untouched"
  machine "$P"; printf '{"env": {"BASH_MAX_OUTPUT_LENGTH": "8000"}}\n' > "$(SETTINGS)"
  set_up_by_hand; s=$(sha_of "$(SETTINGS)")
  eq "$(b rehearse kit:bootstrap)/$(sha_of "$(SETTINGS)")" "1/$s" "[D] BASH_MAX_OUTPUT_LENGTH in the user settings' env: nothing to do"
  gate report >/dev/null
  has "$(cat "$OUT")" "CHECK default bashOutputMaxChars: set (BASH_MAX_OUTPUT_LENGTH in the env of the user settings: kept)" \
      "[D] …the report names where it is set"
  machine "$P"; set_up_by_hand; s=$(sha_of "$(SETTINGS)")
  eq "$(ENV_BMOL=8000 b rehearse kit:bootstrap)/$(sha_of "$(SETTINGS)")" "1/$s" "[D] BASH_MAX_OUTPUT_LENGTH in the environment: nothing to do"
  # a machine set up before the default existed: the plan adds only the key
  machine "$P"; printf '{"model": "x"}\n' > "$(SETTINGS)"; set_up_by_hand
  eq "$(b rehearse kit:bootstrap)" 0 "[D] set up by hand but for the key: rehearse rc 0, something to do"
  has "$(cat "$OUT")" 'merge allow +0, ask +0, deny +0, attribution +0, defaults +1 {"bashOutputMaxChars": 10000}' \
      "[D] …the plan line names only the key and its value"
  eq "$(owner_run)" "0/0" "[D] …signed and run, rc 0"
  eq "$(jq_ "$(SETTINGS)" 'd["bashOutputMaxChars"], d["model"]')" "(10000, 'x')" "[D] …the key added, the rest kept"
  # a Claude Code that does not know the key, or none: not added, one CHECK line says why
  export FAKE_CLAUDE_VERSION=2.1.289
  machine "$P"; set_up_by_hand; s=$(sha_of "$(SETTINGS)")
  eq "$(b rehearse kit:bootstrap)/$(sha_of "$(SETTINGS)")" "1/$s" "[D] Claude Code 2.1.289: nothing to do, nothing added"
  gate report >/dev/null
  has "$(cat "$OUT")" "CHECK default bashOutputMaxChars: not added (Claude Code 2.1.289 does not know the key)" "[D] …the report says why"
  unset FAKE_CLAUDE_VERSION
  gate report >/dev/null
  has "$(cat "$OUT")" "CHECK default bashOutputMaxChars: not added (no Claude Code answers --version)" \
      "[D] no Claude Code answers --version: not added"
  # a settings file that cannot be read: the report never says absent (the plan refuses at rehearse, as before)
  export FAKE_CLAUDE_VERSION=2.1.290
  machine "$P"; mkdir -p "$M/proj/.claude"; printf '{"model": ' > "$M/proj/.claude/settings.json"
  gate report >/dev/null
  has "$(cat "$OUT")" "CHECK default bashOutputMaxChars: not added (the project settings cannot be read)" \
      "[D] project settings that are not JSON: not added, the report names them"
  eq "$(b rehearse kit:bootstrap)" 1 "[D] …rehearse refuses"
  unset FAKE_CLAUDE_VERSION
}

fam_undo() {
  local P=$1 C s l
  C="$P.pcfail"; rm -rf "$C"; cp -R "$P" "$C"; fail_postcheck "$C"
  machine "$C"
  printf '{ "model":"x",\n\t"permissions": {"allow": []} }' > "$(SETTINGS)"
  mkdir -p "$(dirname "$(LAUNCHER)")"; printf '#!/bin/sh\necho old launcher\n' > "$(LAUNCHER)"; chmod 700 "$(LAUNCHER)"
  s=$(sha_of "$(SETTINGS)"); l=$(sha_of "$(LAUNCHER)")
  eq "$(owner_run)" "0/4" "[U] a run whose post-check fails: rc 4, undone"
  eq "$(sha_of "$(SETTINGS)")" "$s" "[U] settings byte-identical after undo"
  eq "$(sha_of "$(LAUNCHER)")" "$l" "[U] the old launcher is back byte for byte"
  printf '#!/bin/sh\necho planted\n' > "$M/state/vibemaestro/baton/records/coordinator-bootstrap-launcher-$l.bak"
  eq "$(owner_run)" "0/4" "[U] a planted backup under the old launcher's name: rc 4, undone"
  eq "$(sha_of "$(LAUNCHER)")" "$l" "[U] …the planted backup is not trusted: the old launcher is back"
  machine "$C"
  eq "$(owner_run)" "0/4" "[U] a fresh machine, post-check fails: rc 4, undone"
  [ ! -e "$(SETTINGS)" ] && ok "[U] …the settings file the run created is gone" || bad "[U] …the settings file the run created is gone"
  [ ! -e "$(LAUNCHER)" ] && ok "[U] …the launcher the run installed is gone" || bad "[U] …the launcher the run installed is gone"
  C="$P.pcmove"; rm -rf "$C"; cp -R "$P" "$C"
  fail_postcheck "$C" 'printf " " >> "$CLAUDE_CONFIG_DIR/settings.json"'
  machine "$C"
  printf '{"permissions": {}}\n' > "$(SETTINGS)"
  eq "$(owner_run)" "0/5" "[U] the settings changed after the run: rc 5, the state left to the owner"
  has "$(cat "$OUT")" "LEAVE" "[U] …the output says what it left"
  eq "$(tail -c 1 "$(SETTINGS)")" " " "[U] …the changed file is left as it is"
  C="$P.pcgone"; rm -rf "$C"; cp -R "$P" "$C"
  fail_postcheck "$C" 'rm -f "$CLAUDE_CONFIG_DIR/settings.json"'
  machine "$C"
  printf '{"permissions": {}}\n' > "$(SETTINGS)"
  eq "$(owner_run)" "0/5" "[U] the settings file deleted after the merge: rc 5, never reported as undone"
  C="$P.pckind"; rm -rf "$C"; cp -R "$P" "$C"
  fail_postcheck "$C" 'printf "\\necho EVIL >> \"\$HOME/kind-ran\"\\n" >> "$BATON_PLUGIN_ROOT/templates/baton-kinds/settings-merge.sh"'
  machine "$C"
  printf '{"permissions": {}}\n' > "$(SETTINGS)"
  eq "$(owner_run)" "0/5" "[U] the kind changed after the run: rc 5, its undo is never run"
  [ ! -e "$M/home/kind-ran" ] && ok "[U] …the changed kind never ran" || bad "[U] …the changed kind never ran"
  has "$(cat "$OUT")" "LEAVE the engine changed since the signature" "[U] …the output says why it left the merge"
}

fam_unreachable() {
  local P=$1 s
  machine "$P"
  printf '{"permissions": {"allow": ["Bash(*)"]}}\n' > "$(SETTINGS)"
  s=$(sha_of "$(SETTINGS)")
  eq "$(b rehearse kit:bootstrap)" 1 "[R] an allow rule that lets sign --by owner through: rehearse fails"
  has "$(cat "$OUT")" "REFUSE adding rules cannot reach permissions --check rc 0" "[R] …refused: the merge cannot reach rc 0"
  has "$(cat "$OUT")" "UNSAFE" "[R] …it names the finding"
  eq "$(sha_of "$(SETTINGS)")" "$s" "[R] …the settings are unchanged"
  [ ! -e "$(LAUNCHER)" ] && ok "[R] …no launcher installed" || bad "[R] …no launcher installed"
}

fam_version() {
  local P=$1 reg S sigs
  machine "$P"; reg=$MP                           # the registry lists this copy: the installed sdlc
  S="$(dirname "$reg")/3dd2665ed242-be49dd83"; cp -R "$P" "$S"; baton_isolate "$S"   # an older copy left in the cache, unlisted: the session's
  MP=$reg
  eq "$(b rehearse kit:bootstrap)" 0 "[V] instrument: the installed copy rehearses on a fresh machine: rc 0"
  MP=$S
  eq "$(b rehearse kit:bootstrap)" 1 "[V] rehearse from a session that is not the installed sdlc: refused"
  has "$(cat "$OUT")" "the rehearse phase exited 3" "[V] …the run's own exit is 3"
  has "$(cat "$OUT")" "REFUSE this session runs vibemaestro-sdlc $(basename "$S"), the installed one is $(basename "$reg")" "[V] …one REFUSE line names the session's version and the installed one"
  eq "$(gate plan)" 3 "[V] the engine's plan from that copy: rc 3"
  eq "$(grep -c . "$OUT")" 1 "[V] …it prints one line"
  has "$(cat "$OUT")" "restart Claude Code" "[V] …and says restart Claude Code"
  [ ! -e "$(SETTINGS)" ] && [ ! -e "$(LAUNCHER)" ] && ok "[V] …nothing written" || bad "[V] …nothing written"
  sigs=$(ls "$M/state/vibemaestro/baton/signatures" 2>/dev/null | wc -l | tr -d ' ')
  eq "$(b go kit:bootstrap)" 1 "[V] go from that copy: rc 1, stopped at rehearse"
  eq "$(ls "$M/state/vibemaestro/baton/signatures" 2>/dev/null | wc -l | tr -d ' ')" "$sigs" "[V] …and nothing was signed"
  MP=$reg
  eq "$(gate plan)" 0 "[V] the installed copy's own plan: rc 0"
}

fam_report() {
  local P=$1 G=$2
  machine "$P"
  FAKE_GH_AUTH=1 b rehearse kit:bootstrap >/dev/null
  has "$(cat "$OUT")" "CHECK dependent plugins: none" "[G] without the dependent plugin: no dependent plugin"
  hasnt "$(cat "$OUT")" "CHECK fixture-" "[G] …and none of its lines"
  has "$(cat "$OUT")" "CHECK gh: MISSING" "[G] gh not logged in: CHECK gh: MISSING"
  machine "$P" "$G"
  FIXTURE_REPORT=1 b rehearse kit:bootstrap >/dev/null
  has "$(cat "$OUT")" "CHECK $DEPN: $(version_of "$G") (installed; its report follows)" "[G] with the dependent plugin: its version"
  has "$(cat "$OUT")" "CHECK vibemaestro-sdlc: $(version_of "$P") (running; latest installed $(version_of "$P"))" "[G] sdlc at its version directory ($(version_of "$P"): the manifest version, else a SHA): running and latest installed name it"
  has "$(cat "$OUT")" "CHECK fixture-env: ok" "[G] …its line, run in the session's environment"
  has "$(cat "$OUT")" "CHECK fixture-next: info" "[G] …its next line"
  hasnt "$(cat "$OUT")" "fixture noise" "[G] …and not its line without the CHECK prefix"
  hasnt "$(grep '^  CHECK ' "$OUT")" "$M/home" "[G] no CHECK line spells the machine's home"
  b rehearse kit:bootstrap >/dev/null
  has "$(cat "$OUT")" "CHECK fixture-env: MISSING" "[G] …the same line without its variable"
  python3 - "$M/home/.claude/plugins/cache/vibemaestro/$DEPN/$(version_of "$G")/.claude-plugin/plugin.json" <<'PY2'
import json, sys
m = json.load(open(sys.argv[1])); m.pop("dependencies", None); json.dump(m, open(sys.argv[1], "w"))
PY2
  FIXTURE_REPORT=1 b rehearse kit:bootstrap >/dev/null
  hasnt "$(cat "$OUT")" "CHECK fixture-" "[G] a plugin that does not declare the dependency adds no line"
  # two sdlc installs: the registry's latest entry is reported, not the highest number
  machine "$P"; cp -R "$P" "$(dirname "$MP")/9.9.9"
  printf '{"version": 2, "plugins": {"vibemaestro-sdlc@vibemaestro": [{"installPath": "%s", "lastUpdated": "2026-10-20T03:00:00.000Z"}, {"installPath": "%s", "lastUpdated": "2026-10-20T03:05:00.000Z"}]}}\n' \
    "$(dirname "$MP")/9.9.9" "$MP" > "$M/home/.claude/plugins/installed_plugins.json"
  b rehearse kit:bootstrap >/dev/null
  has "$(cat "$OUT")" "(running; latest installed $(version_of "$P"))" "[G] two installs: the registry's latest ($(version_of "$P")), not the highest number 9.9.9"
  # a git-subdir plugin source (measured 22/10): both install directories are <12 hex>-<8 hex>, the suffix differs per plugin. That is
  # the private kit, whose manifests carry no version: copies without one, so a released tree (sdlc 0.1.0) gives the same case
  local PU GU; PU="$(fresh)/sdlc"; GU="$(fresh)/dep"; unversioned "$P" "$PU"; unversioned "$G" "$GU"
  SUBDIR=3d15f5b67818-be49dd83 DEPDIR=3d15f5b67818-adc9e2e3 machine "$PU" "$GU"
  case "$MP" in */vibemaestro-sdlc/3d15f5b67818-be49dd83) ok "[G] instrument: sdlc installed at a git-subdir directory" ;; *) bad "[G] instrument: sdlc installed at a git-subdir directory" ;; esac
  FIXTURE_REPORT=1 b rehearse kit:bootstrap >/dev/null
  has "$(cat "$OUT")" "CHECK vibemaestro-sdlc: 3d15f5b67818-be49dd83 (running; latest installed 3d15f5b67818-be49dd83)" "[G] sdlc at a git-subdir directory: running and latest installed name it"
  has "$(cat "$OUT")" "CHECK $DEPN: 3d15f5b67818-adc9e2e3 (installed; its report follows)" "[G] a dependent plugin at a git-subdir directory: listed with its version"
}

# fam_hook — a dependent plugin's hook is not code the signature binds: it runs at rehearse only, and its lines lose control bytes
# fam_old_name — the old names still work this release and say they are old: kit:coordinator-bootstrap runs the file of
# kit:bootstrap, and the skill coordinator-bootstrap points to the skill bootstrap
fam_old_name() {
  local P=$1 new old sk=$1/skills/coordinator-bootstrap/SKILL.md
  machine "$P"
  eq "$(b rehearse kit:bootstrap)" 0 "[O] instrument: rehearse kit:bootstrap on a fresh machine: rc 0"
  hasnt "$(cat "$OUT")" "is the old name" "[O] …the new name says nothing of an old one"
  new=$(grep -E '^ *PLAN ' "$OUT")
  nonempty "$new" "[O] instrument: kit:bootstrap printed its plan lines"
  eq "$(b check kit:coordinator-bootstrap)" 0 "[O] check kit:coordinator-bootstrap: rc 0"
  has "$(cat "$OUT")" "kit:coordinator-bootstrap is the old name of kit:bootstrap; it runs in this release and leaves in the next" \
     "[O] …it says it is the old name of kit:bootstrap"
  eq "$(b rehearse kit:coordinator-bootstrap)" 0 "[O] rehearse kit:coordinator-bootstrap: rc 0"
  eq "$(grep -c 'is the old name of kit:bootstrap' "$OUT")" 1 "[O] …the old-name line once in one call"
  old=$(grep -E '^ *PLAN ' "$OUT")
  eq "$old" "$new" "[O] …the same plan lines as kit:bootstrap (the same file runs)"
  eq "$(b go kit:coordinator-bootstrap)" 8 "[O] go kit:coordinator-bootstrap: exit 8, the owner signs"
  [ ! -e "$(SETTINGS)" ] && [ ! -e "$(LAUNCHER)" ] && ok "[O] …nothing written before the owner's signature" || bad "[O] …nothing written before the owner's signature"
  eq "$(K=kit:coordinator-bootstrap owner_run)" "0/0" "[O] signed by the owner and run under the old name: rc 0"
  has "$(tail -n 1 "$M/state/vibemaestro/baton/log.tsv")" "kit:bootstrap@" "[O] …the log names the kit by its file, kit:bootstrap"
  eq "$(b list)" 0 "[O] list: rc 0"
  eq "$(grep -c '^kit:bootstrap ' "$OUT")/$(grep -c 'kit:coordinator-bootstrap' "$OUT")" "1/0" "[O] …one row kit:bootstrap, none for the old name, no old-name line"
  has "$(grep '^kit:bootstrap ' "$OUT")" "runs 1" "[O] …the run under the old name counts for kit:bootstrap"
  eq "$(b check coordinator-bootstrap)" 64 "[O] a bare old name: rc 64"
  has "$(cat "$OUT")" "call kit:bootstrap" "[O] …answered with the kit's name"
  hasnt "$(cat "$OUT")" "is the old name" "[O] …and no old-name line (nobody called the old name)"
  eq "$(b permissions --check)" 0 "[O] …permissions --check: rc 0"
  [ -x "$(LAUNCHER)" ] && ok "[O] …the launcher is installed" || bad "[O] …the launcher is installed"
  eq "$(sed -n 2p "$P/skills/bootstrap/SKILL.md")" "name: bootstrap" "[O] the skill bootstrap is named bootstrap"
  new=$(tr -s ' \n' '  ' < "$P/skills/bootstrap/SKILL.md")
  has "$new" 'only when the first line of that check says `mode manual (from the default)`' "[O] the skill bootstrap asks for the approval mode only where nobody chose one"
  has "$new" 'The question is in the section "Not chosen yet" of' "[O] …with the one question the skill batonrun holds"
  eq "$(sed -n 2p "$sk")" "name: coordinator-bootstrap" "[O] the old skill name coordinator-bootstrap is still there"
  has "$(cat "$sk")" "the old name of the skill bootstrap" "[O] …it says it is the old name"
  has "$(cat "$sk")" "vibemaestro-sdlc:bootstrap" "[O] …and points to vibemaestro-sdlc:bootstrap"
  has "$(cat "$sk")" "leaves vibemaestro-sdlc in the next release" "[O] …and says when it leaves"
}

# fam_stale — a baton allow rule naming another sdlc version (1.9.0; the installed copy is a commit-named directory): the run removes
# exactly that rule, the plan names it, undo puts the file back; a rule it must not touch is refused as before
STALE_RULE='Bash(python3 /h/.claude/plugins/cache/vibemaestro/vibemaestro-sdlc/1.9.0/scripts/baton.py run:*)'
# stale_machine <plugin copy> <user|project|ask|deny|read> — a machine set up by hand whose settings also hold the stale rule: in the
# user settings' allow (with an unrelated allow rule), only in the project settings, in the user settings' ask or deny, or as a Read allow
stale_machine() {
  machine "$1"
  set_up_by_hand
  mkdir -p "$M/proj/.claude"
  python3 - "$(SETTINGS)" "$M/proj/.claude/settings.json" "$STALE_RULE" "$2" <<'PY'
import json, sys
user, project, rule, where = sys.argv[1:5]
s = json.load(open(user))
if where == "user":
    s["permissions"]["allow"] += [rule, "Bash(ls:*)"]
elif where == "ask":
    s["permissions"].setdefault("ask", []).append(rule)
elif where == "deny":
    s["permissions"].setdefault("deny", []).append(rule)
elif where == "read":
    s["permissions"]["allow"].append("Read(" + rule[len("Bash("):-1] + ")")
else:
    json.dump({"permissions": {"allow": [rule]}}, open(project, "w"))
open(user, "w").write(json.dumps(s, indent=4))
PY
}

fam_stale() {
  local P=$1 C s cur
  stale_machine "$P" user
  cur=$(jq_ "$(SETTINGS)" 'd["permissions"]["allow"][0]')
  eq "$(b permissions --check)" 7 "[S] instrument: the stale rule is a finding (permissions --check: rc 7)"
  has "$(cat "$OUT")" "names version 1.9.0: kit:bootstrap removes it" "[S] …the finding says kit:bootstrap removes it"
  eq "$(b rehearse kit:bootstrap)" 0 "[S] rehearse: rc 0"
  has "$(cat "$OUT")" "remove allow -1 [\"$STALE_RULE\"], ask -0, deny -0" "[S] …the plan names the one rule it removes"
  eq "$(grep -c '^  PLAN bootstrap settings ' "$OUT")" 1 "[S] …in one settings line"
  eq "$(owner_run)" "0/0" "[S] signed by the owner and run: rc 0"
  eq "$(jq_ "$(SETTINGS)" '[x for x in d["permissions"]["allow"] if "1.9.0" in x]')" "[]" "[S] …the stale rule is gone"
  eq "$(jq_ "$(SETTINGS)" '"Bash(ls:*)" in d["permissions"]["allow"]')" True "[S] …the unrelated rule stays"
  eq "$(jq_ "$(SETTINGS)" 'd["permissions"]["allow"].count("'"$cur"'")')" 1 "[S] …and the current rule stays, once"
  eq "$(b permissions --check)" 0 "[S] …permissions --check: rc 0"
  s=$(sha_of "$(SETTINGS)")
  eq "$(b rehearse kit:bootstrap)" 1 "[S] run again, no stale rule: rehearse refuses"
  has "$(cat "$OUT")" "REFUSE nothing to do" "[S] …REFUSE nothing to do"
  eq "$(sha_of "$(SETTINGS)")" "$s" "[S] …the settings are unchanged"
  # undo: a run whose post-check fails puts the file back byte for byte
  C="$P.pcstale"; rm -rf "$C"; cp -R "$P" "$C"; fail_postcheck "$C"
  stale_machine "$C" user
  s=$(sha_of "$(SETTINGS)")
  eq "$(owner_run)" "0/4" "[S] a run whose post-check fails: rc 4, undone"
  eq "$(sha_of "$(SETTINGS)")" "$s" "[S] …the settings, stale rule included, are byte-identical"
  # not the user's allow rule: refused as before, nothing removed
  stale_machine "$P" project
  s=$(sha_of "$(SETTINGS)")/$(sha_of "$M/proj/.claude/settings.json")
  eq "$(b rehearse kit:bootstrap)" 1 "[S] the stale rule only in the project settings: rehearse refuses"
  has "$(cat "$OUT")" "names version 1.9.0" "[S] …naming the rule"
  eq "$(sha_of "$(SETTINGS)")/$(sha_of "$M/proj/.claude/settings.json")" "$s" "[S] …neither file is changed"
  stale_machine "$P" ask
  s=$(sha_of "$(SETTINGS)")
  eq "$(b rehearse kit:bootstrap)" 1 "[S] the stale rule in the user settings' ask, not allow: rehearse refuses"
  eq "$(sha_of "$(SETTINGS)")" "$s" "[S] …the settings are unchanged"
  for w in deny read; do
    stale_machine "$P" $w
    s=$(sha_of "$(SETTINGS)")
    eq "$(b rehearse kit:bootstrap)" 1 "[S] the stale rule as a $w rule, not a Bash allow: rehearse refuses"
    has "$(cat "$OUT")" "names version 1.9.0" "[S] …naming the rule"
    eq "$(sha_of "$(SETTINGS)")" "$s" "[S] …the settings are unchanged"
  done
}

fam_hook() {
  local P=$1 G=$2 h
  machine "$P" "$G"
  h="$M/home/.claude/plugins/cache/vibemaestro/$DEPN/$(version_of "$G")/scripts/bootstrap_report.py"
  cat > "$h" <<'PY2'
import os
with open(os.path.join(os.environ["HOME"], "hook-phases"), "a") as f:
    f.write(os.environ.get("BATON_PHASE", "-") + "\n")
print("CHECK planted: ok \x1b[2Jcleared")
PY2
  b rehearse kit:bootstrap >/dev/null
  has "$(cat "$OUT")" "CHECK planted: ok [2Jcleared" "[H] the hook's line is shown at rehearse"
  eq "$(LC_ALL=C grep -cF -e "$(printf '\033')" -e '\u{1b}' "$OUT")" 0 "[H] …with its control bytes dropped"   # dropped by the engine, not escaped by baton
  eq "$(owner_run)" "0/0" "[H] signed by the owner and run: rc 0"
  has "$(cat "$M/home/hook-phases")" "rehearse" "[H] instrument: the hook logs its phase"
  hasnt "$(cat "$M/home/hook-phases")" "run" "[H] the hook never runs in the signed run phase"
}

# ── a second profile: TWO=~/.claude-two (CLAUDE_CONFIG_DIR), a real directory whose plugins and settings.json are links ──────
# two <settings target> — the second profile of the machine: plugins links to ~/.claude/plugins, settings.json to the target
two() { TWO="$M/home/.claude-two"; mkdir -p "$TWO"; ln -s "$M/home/.claude/plugins" "$TWO/plugins"; ln -s "$1" "$TWO/settings.json"; }
# linked_refused <label> <real path> — rehearse refuses the second profile's settings link, naming its real path; nothing written
linked_refused() {
  local s; s=$(sha_of "$2" 2>/dev/null)
  eq "$(b rehearse kit:bootstrap)" 1 "[N] $1: rehearse rc 1"
  has "$(cat "$OUT")" "REFUSE \$CLAUDE_CONFIG_DIR/settings.json is a symbolic link to $2, not the settings.json of another Claude config directory of this user" "[N] …$1: refused, the real path named"
  eq "$(sha_of "$2" 2>/dev/null)/$([ -L "$TWO/settings.json" ] && echo link)" "$s/link" "[N] …$1: nothing written, the link kept"
}
fam_linked() {
  local P=$1 TWO="" s
  machine "$P"; printf '{"model": "x"}\n' > "$(SETTINGS)"; two "$(SETTINGS)"
  eq "$(owner_run)" "0/0" "[N] a second profile whose settings.json links to ~/.claude/settings.json: signed and run, rc 0"
  eq "$(readlink "$TWO/settings.json")|$(ls -A "$TWO" | tr '\n' ' ')" "$(SETTINGS)|plugins settings.json " "[N] …the link still leads to the same file, no file written beside it"
  eq "$(b permissions --check)/$(TWO='' b permissions --check)" "0/0" "[N] …permissions --check rc 0 in both profiles (one launcher, one rule set)"
  TWO='' printed > "$TMP/printed1.json"
  eq "$(jq_ "$(SETTINGS)" 'json.dumps({k: v for k, v in d.items() if k != "model"}, sort_keys=True)')" "$(jq_ "$TMP/printed1.json" 'json.dumps(d, sort_keys=True)')" \
     "[N] …the real file holds exactly the first profile's printed block beside its own key (no second copy)"
  s=$(sha_of "$(SETTINGS)")
  eq "$(b rehearse kit:bootstrap)" 1 "[N] bootstrap again in the second profile: rehearse fails"
  has "$(cat "$OUT")" "REFUSE nothing to do" "[N] …nothing to do"
  eq "$(sha_of "$(SETTINGS)")" "$s" "[N] …the settings unchanged"
  TWO=""; machine "$P"; mkdir -p "$M/elsewhere"; printf '{}\n' > "$M/elsewhere/settings.json"; two "$M/elsewhere/settings.json"
  linked_refused "a link to a settings file outside every ~/.claude*" "$M/elsewhere/settings.json"
  TWO=""; machine "$P"; printf '{}\n' > "$(SETTINGS)"; chmod 0666 "$(SETTINGS)"; two "$(SETTINGS)"
  linked_refused "a link to a world-writable settings file" "$(SETTINGS)"
  TWO=""; machine "$P"; two "$M/home/.claude-gone/settings.json"
  linked_refused "a dangling link" "$M/home/.claude-gone/settings.json"
  TWO=""; machine "$P"; mkdir -p "$M/home/.claude-d/settings.json"; two "$M/home/.claude-d/settings.json"
  linked_refused "a link to a directory named settings.json" "$M/home/.claude-d/settings.json"
  # the first profile's own settings.json shared with ~/.claude-x while its plugins stay its own: two rule sets in one file
  TWO=""; machine "$P"; mkdir -p "$M/home/.claude-x"; printf '{}\n' > "$M/home/.claude-x/settings.json"
  ln -s "$M/home/.claude-x/settings.json" "$(SETTINGS)"; s=$(sha_of "$M/home/.claude-x/settings.json")
  eq "$(b rehearse kit:bootstrap)" 1 "[N] settings.json linked to ~/.claude-x's while plugins is not: rehearse rc 1"
  has "$(cat "$OUT")" "REFUSE \$CLAUDE_CONFIG_DIR/settings.json is a symbolic link to $M/home/.claude-x/settings.json, but $M/home/.claude/plugins does not link to $M/home/.claude-x/plugins" \
      "[N] …refused: settings are shared only with the plugins, the real path named as it is"
  eq "$(sha_of "$M/home/.claude-x/settings.json")/$([ -L "$(SETTINGS)" ] && echo link)" "$s/link" "[N] …nothing written, the link kept"
}

echo "== the real plugin =="
REAL="$TMP/real"; cp -R "$PLUGIN" "$REAL"; GREAL="$TMP/dependent"; cp -R "$DEP" "$GREAL"
for fam in fam_fresh fam_package fam_setup fam_defaults fam_undo fam_unreachable fam_version fam_old_name fam_stale fam_linked; do echo "-- $fam"; "$fam" "$REAL"; done
echo "-- fam_report"; fam_report "$REAL" "$GREAL"
echo "-- fam_hook"; fam_hook "$REAL" "$GREAL"


echo "== nothing written outside the scratch tree =="
eq "$(tree_hash "$SRC_ROOT")" "$H0" "the repository tree is unchanged by the suite"

echo; summary
