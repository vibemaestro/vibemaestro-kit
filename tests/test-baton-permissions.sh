#!/bin/bash
# =============================================================================
# BatonRun permissions: `baton.py permissions --print|--check|--install-launcher`, the launcher, and the SessionStart line
# =============================================================================
# Run: bash tests/test-baton-permissions.sh
#
# Every family takes a plugin copy; the suite runs them on a copy
# of the real plugin. HOME, XDG_STATE_HOME and CLAUDE_PROJECT_DIR are
# scratch directories: the settings files are fakes the suite writes, and nothing outside the scratch tree is written, which
# the last section checks. The managed settings file of the machine running the suite is read by the default-scope cases; a
# machine whose managed settings hold baton rules can turn those cases red. Assertions read exit codes, the finding kinds
# (MISSING, STALE, UNSAFE, UNREADABLE) and JSON fields; prose is never asserted.
# =============================================================================
set -uo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SRC_ROOT=$(CDPATH= cd -- "$HERE/.." && pwd)
# shellcheck source=fixtures/lib.sh
. "$HERE/fixtures/lib.sh"
# shellcheck source=fixtures/ports.sh
. "$HERE/fixtures/ports.sh"
# shellcheck source=fixtures/baton-owner.sh
. "$HERE/fixtures/baton-owner.sh"     # mk_plugin_copy isolates fam_session's copy from the machine's mode policy

PLUGIN="$SRC_ROOT/plugins/vibemaestro-sdlc"
TMP=$(mktemp -d); TMP=$(cd "$TMP" && pwd -P)
trap 'rm -rf "$TMP"' EXIT
clean_env "$TMP"
export PYTHONDONTWRITEBYTECODE=1
H0=$(tree_hash "$SRC_ROOT")
PB_OUT="$TMP/pb.out"; PB_ERR="$TMP/pb.err"
H=""; ST=""; PJ=""; L=""

# fresh_env — a new scratch HOME (with an empty ~/.claude), state directory and project for one family run
fresh_env() {
  H="$(fresh)/home"; ST="$(fresh)/state"; PJ="$(fresh)/proj"
  mkdir -p "$H/.claude" "$PJ"; L="$ST/vibemaestro/baton/bin/baton"
}
# pb <plugin> <baton args...> — rc of baton.py run from the project (in session PB_SID when set); stdout in $PB_OUT, stderr in $PB_ERR
pb() {
  local p=$1; shift
  ( cd "$PJ" && cenv HOME="$H" XDG_STATE_HOME="$ST" CLAUDE_PROJECT_DIR="$PJ" ${PB_SID:+CLAUDE_CODE_SESSION_ID="$PB_SID"} python3 "$p/scripts/baton.py" "$@" ) >"$PB_OUT" 2>"$PB_ERR"
  echo $?
}
# kinds — the sorted unique finding kinds of the last `permissions --check` output
kinds() { awk '$1 ~ /^(MISSING|STALE|UNSAFE|UNREADABLE)$/ {print $1}' "$PB_OUT" | sort -u | tr '\n' ' ' | sed 's/ $//'; }
# chk <plugin> <settings file> — rc of `permissions --check --settings <file>`
chk() { pb "$1" permissions --check --settings "$2"; }
# jedit <in> <out> <python statements> — rewrite a settings file; `p` is its permissions object, `L` the launcher path
jedit() {
  python3 - "$1" "$2" "$3" "$L" <<'PY'
import json, sys
src, dst, code, L = sys.argv[1:5]
d = json.load(open(src))
p = d.setdefault("permissions", {})
exec(code)
json.dump(d, open(dst, "w"), indent=1)
PY
}
# good_settings <plugin> — the printed snippet as $PJ/good.json, with the launcher installed
good_settings() {
  pb "$1" permissions --install-launcher >/dev/null
  pb "$1" permissions --print >/dev/null; cp "$PB_OUT" "$PJ/good.json"
}
sha() { python3 -c 'import hashlib, sys; print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest())' "$1"; }

# ── print ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
fam_print() {
  local P=$1 v
  fresh_env
  eq "$(pb "$P" permissions --print)" 0 "[print] rc 0"
  v=$(python3 - "$PB_OUT" "$L" "$H/.claude/plugins" "$ST/vibemaestro/baton" <<'PY'
import json, sys
f, L, plugins, st = sys.argv[1:5]
p = json.load(open(f))["permissions"]
out = []
out.append("allow=%s" % sorted(r[len("Bash(%s " % L):-len(":*)")] for r in p["allow"] if r.startswith("Bash(%s " % L)))
out.append("allow-other=%d" % sum(1 for r in p["allow"] if not r.startswith("Bash(%s " % L)))
out.append("ask-owner=%s" % ("Bash(%s sign --by owner:*)" % L in p["ask"]))
out.append("ask-mode=%s" % ("Bash(%s mode:*)" % L in p["ask"]))
out.append("deny=%d/%s/%s" % (len(p["deny"]), "Edit(/%s/**)" % plugins in p["deny"], "Edit(/%s/**)" % st in p["deny"]))
print("|".join(out))
PY
)
  has "$v" "allow=['check', 'go', 'list', 'log', 'new', 'pack', 'rehearse', 'run', 'sign --by coordinator-auto']" "[print] allow: new, check, rehearse, run, go, list, pack, log and sign --by coordinator-auto, through the launcher"
  has "$v" "allow-other=0" "[print] no other allow rule"
  has "$v" "ask-owner=True|ask-mode=True" "[print] ask: sign --by owner and mode, through the launcher"
  has "$v" "deny=2/True/True" "[print] deny: Edit on the plugins directory and the state directory, // absolute, nothing else"
  v=$(python3 - "$P/scripts" "$PB_OUT" "$L" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[1])
import baton
asks = [r[len("Bash("):-1] for r in json.load(open(sys.argv[2]))["permissions"]["ask"]]
benign = ['git commit -m "fix(baton): auto mode docs"', "grep -rn baton kb | grep ' mode '", "%s run deploy.sh mode fast" % sys.argv[3],
          "%s rehearse mode-switch.sh" % sys.argv[3], "%s sign --by coordinator-auto --seal S owner.sh" % sys.argv[3],
          "%s go owner.sh" % sys.argv[3]]
print(" ".join(str(sum(baton.bash_matches(a, c) for a in asks)) for c in benign))
PY
)
  eq "$v" "0 0 0 0 0 0" "[print] the ask rules leave ordinary commands and normal batons alone (commit messages, greps, a 'mode' argument)"
  # the one-time mode question (skill batonrun, modes.md): the session runs `<launcher> mode <answer>` only after the person's answer,
  # and the printed rules still turn that command into the person's dialog; the mode file itself cannot be edited
  v=$(python3 - "$P/scripts" "$PB_OUT" "$L" "$ST/vibemaestro/baton/mode" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import baton
rules, _probs = baton.read_rules([("printed", sys.argv[2])])
out = [baton.decide(rules, "%s mode %s" % (sys.argv[3], m))[0] for m in ("auto", "manual")]
out.append(str(any(k == "deny" and t == "Edit" and baton.path_matches(c, sys.argv[4]) for k, t, c, _r, _w in rules)))
print(" ".join(out))
PY
)
  eq "$v" "ask ask True" "[mode-choice] the printed rules make 'mode auto' and 'mode manual' ask (the person's dialog) and deny an edit of the mode file"
  [ ! -e "$ST" ] && ok "[print] writes nothing (no state directory)" || bad "[print] writes nothing (no state directory)"
  eq "$(find "$H" -type f | wc -l | tr -d ' ')" 0 "[print] writes nothing under HOME"
  ( cd "$PJ" && cenv HOME="$H" XDG_STATE_HOME="$ST" CLAUDE_CONFIG_DIR="$H/alt" python3 "$P/scripts/baton.py" permissions --print ) >"$PB_OUT" 2>/dev/null
  has "$(cat "$PB_OUT")" "Edit(/$H/alt/plugins/**)" "[print] CLAUDE_CONFIG_DIR moves the plugins deny"
}

# ── check ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
fam_check() {
  local P=$1 s h
  fresh_env; good_settings "$P"; s="$PJ/s.json"
  h=$(sha "$PJ/good.json")
  eq "$(chk "$P" "$PJ/good.json")" 0 "[check] all-good: the printed rules with the launcher installed: rc 0"
  eq "$(kinds)" "" "[check] all-good: no finding"
  eq "$(sha "$PJ/good.json")" "$h" "[check] never writes the settings file"
  echo '{}' > "$s"
  eq "$(chk "$P" "$s")/$(kinds)" "7/MISSING" "[check] missing: an empty settings file: rc 7, MISSING"
  jedit "$PJ/good.json" "$s" 'p["ask"] = [r for r in p["ask"] if "owner" not in r]'
  eq "$(chk "$P" "$s")/$(kinds)" "7/MISSING" "[check] missing: no ask for sign --by owner: rc 7, MISSING"
  jedit "$PJ/good.json" "$s" 'p["allow"] = [r for r in p["allow"] if " go:" not in r]'
  eq "$(chk "$P" "$s")/$(kinds)" "7/MISSING" "[check] missing: the 2.10 block (no allow for go): rc 7, MISSING"
  has "$(cat "$PB_OUT")" "$L go act.sh" "[check] …the finding names go"
  jedit "$PJ/good.json" "$s" 'p["allow"].append("Bash(python3 /x/.claude/plugins/cache/vibemaestro/vibemaestro-sdlc/1.9.0/scripts/baton.py run:*)")'
  eq "$(chk "$P" "$s")/$(kinds)" "7/STALE" "[check] stale version: a rule naming 1.9.0's baton.py: rc 7, STALE"
  has "$(cat "$PB_OUT")" "1.9.0" "[check] stale version: the finding names the version"
  jedit "$PJ/good.json" "$s" 'p["allow"].append("Bash(python3 /x/.claude/plugins/cache/vibemaestro/vibemaestro-sdlc/4dc7de6c9e01/scripts/baton.py run:*)")'
  eq "$(chk "$P" "$s")/$(kinds)" "7/STALE" "[check] stale version: a rule naming a git-SHA version directory's baton.py: rc 7, STALE"
  jedit "$PJ/good.json" "$s" 'p["allow"].append("Bash(python3 /x/.claude/plugins/cache/vibemaestro/vibemaestro-sdlc/3d15f5b67818-be49dd83/scripts/baton.py run:*)")'
  eq "$(chk "$P" "$s")/$(kinds)" "7/STALE" "[check] stale version: a rule naming a git-subdir version directory's baton.py (<12 hex>-<8 hex>): rc 7, STALE"
  has "$(cat "$PB_OUT")" "names version 3d15f5b67818-be49dd83" "[check] …the finding names the whole git-subdir directory"
  G="$(fresh)/plugins/cache/vibemaestro/vibemaestro-sdlc/3d15f5b67818-be49dd83"; mkdir -p "$(dirname "$G")"; cp -r "$P" "$G"
  jedit "$PJ/good.json" "$s" 'p["allow"].append("Bash(python3 '"$G"'/scripts/baton.py run:*)")'
  eq "$(chk "$G" "$s")/$(kinds)" "0/" "[check] a rule naming the running copy's own git-subdir directory: rc 0, no finding"
  jedit "$PJ/good.json" "$s" 'p["ask"].append("Bash(%s sign:*)" % L)'
  eq "$(chk "$P" "$s")/$(kinds)" "7/STALE" "[check] broad sign ask: an ask on every sign: rc 7, STALE"
  jedit "$PJ/good.json" "$s" 'p["ask"] += ["Bash(*baton* sign --by owner*)"] + ["Bash(*%s%s mode *)" % (g, q) for g in ("baton.py", "/baton") for q in ("", "\"", "'"'"'")]'
  eq "$(chk "$P" "$s")/$(kinds)" "7/STALE" "[check] the old broad ask rules: rc 7, STALE"
  eq "$(grep -c 'the old broad ask rule .*kit:permissions-upgrade' "$PB_OUT")" 7 "[check] …each of the 7 named, with the kit that replaces them"
  has "$(cat "$PB_OUT")" "\`Bash(*baton.py' mode *)\`" "[check] …the finding names the rule as it is written"
  jedit "$PJ/good.json" "$s" 'p["ask"].append("Bash(*baton.py sign*)")'
  eq "$(chk "$P" "$s")/$(kinds)" "7/STALE" "[check] another broad ask on baton.py: rc 7, STALE"
  has "$(cat "$PB_OUT")" "only mentions a sign or a mode call" "[check] …it asks for a command that only mentions a call"
  jedit "$PJ/good.json" "$s" 'p["ask"] += ["Bash(git commit:*)", "Bash(gh issue create:*)", "Bash(grep:*)", "Bash(echo:*)", "Bash(cat:*)"]'
  eq "$(chk "$P" "$s")/$(kinds)" "0/" "[check] the owner's own ask rules on git commit, gh, grep, echo, cat (no sign or mode call): rc 0"
  jedit "$PJ/good.json" "$s" 'p["allow"].append("Bash(%s sign:*)" % L)'
  eq "$(chk "$P" "$s")/$(kinds)" "7/UNSAFE" "[check] unsafe allow: an allow on every sign, behind the owner ask: rc 7, UNSAFE"
  jedit "$PJ/good.json" "$s" 'p["ask"] = []; p["allow"].append("Bash(%s sign:*)" % L)'
  eq "$(chk "$P" "$s")" 7 "[check] unsafe allow: an allow on every sign and no ask: rc 7"
  has "$(kinds)" UNSAFE "[check] unsafe allow: …UNSAFE"
  jedit "$PJ/good.json" "$s" 'p["allow"].append("Bash(%s mode:*)" % L)'
  eq "$(chk "$P" "$s")/$(kinds)" "7/UNSAFE" "[check] unsafe allow: an allow on mode: rc 7, UNSAFE"
  jedit "$PJ/good.json" "$s" 'p["allow"].append("Bash(*)")'
  eq "$(chk "$P" "$s")/$(kinds)" "7/UNSAFE" "[check] unsafe allow: Bash(*): rc 7, UNSAFE"
  jedit "$PJ/good.json" "$s" 'p["allow"].append("Bash")'
  eq "$(chk "$P" "$s")/$(kinds)" "7/UNSAFE" "[check] unsafe allow: a bare Bash: rc 7, UNSAFE"
  jedit "$PJ/good.json" "$s" 'p["allow"].append("Bash(*baton.py *)")'
  eq "$(chk "$P" "$s")/$(kinds)" "7/UNSAFE" "[check] unsafe allow: a wildcard on the real baton.py: rc 7, UNSAFE"
  jedit "$PJ/good.json" "$s" 'p["deny"] = [r.replace("Edit(", "Write(") for r in p["deny"]]'
  eq "$(chk "$P" "$s")/$(kinds)" "7/MISSING STALE" "[check] Write(path) deny rules: no deny counted (MISSING) and STALE"
  jedit "$PJ/good.json" "$s" 'p["deny"].append("Write(//nowhere/unrelated/**)")'
  eq "$(chk "$P" "$s")" 0 "[check] an unrelated Write(path) deny is not a finding: rc 0"
  jedit "$PJ/good.json" "$s" 'p["deny"] = [r.replace("Edit(", "Read(") for r in p["deny"]]'
  eq "$(chk "$P" "$s")/$(kinds)" "7/MISSING" "[check] Read(path) deny rules in place of Edit: rc 7, MISSING (only the Edit rule the snippet prints counts)"
  jedit "$PJ/good.json" "$s" 'p["deny"] = [r for r in p["deny"] if "plugins" not in r]'
  eq "$(chk "$P" "$s")/$(kinds)" "7/MISSING" "[check] no deny on the plugins directory: rc 7, MISSING"
  has "$(cat "$PB_OUT")" "installed_plugins.json" "[check] …it names installed_plugins.json"
  jedit "$PJ/good.json" "$s" 'p["deny"] = [p["deny"][0], "Edit(/%s)" % L]'
  eq "$(chk "$P" "$s")/$(kinds)" "7/MISSING" "[check] a deny on the launcher only, not the signatures and mode: rc 7, MISSING"
  printf '{"permissions": ' > "$s"
  eq "$(chk "$P" "$s")" 7 "[check] a settings file that is not JSON: rc 7"
  has "$(kinds)" UNREADABLE "[check] …UNREADABLE"
  printf '# planted\n' >> "$L"
  eq "$(chk "$P" "$PJ/good.json")/$(kinds)" "7/STALE" "[check] a launcher that differs from this version's: rc 7, STALE"
  rm -f "$L"
  eq "$(chk "$P" "$PJ/good.json")/$(kinds)" "7/MISSING" "[check] no launcher: rc 7, MISSING"
  eq "$(pb "$P" permissions)" 64 "[check] usage: no option: rc 64"
  eq "$(pb "$P" permissions --check --settings "$PJ/none.json")" 64 "[check] usage: a settings file that does not exist: rc 64"
  eq "$(pb "$P" permissions --check --settings)" 64 "[check] usage: --settings without a file: rc 64"
}

# a state directory with a space: the launcher is quoted the same way in the rules, the probes and the hints
fam_space() {
  local P=$1
  fresh_env; ST="$(fresh)/st ate"; L="$ST/vibemaestro/baton/bin/baton"; good_settings "$P"
  has "$(cat "$PJ/good.json")" "Bash('$L' sign --by owner:*)" "[space] the rules name the launcher quoted"
  eq "$(chk "$P" "$PJ/good.json")" 0 "[space] the printed rules pass the check: rc 0"
  cp "$SRC_ROOT/tests/fixtures/baton-positional.sh" "$PJ/act.sh"; pb "$P" rehearse "$PJ/act.sh" "$PJ/a.txt" hi >/dev/null
  has "$(cat "$PB_OUT")" "After the owner's go: '$L' sign --by owner" "[space] rehearse prints the launcher as the rules name it"
}

# attribution: --print turns it off in object form; --check warns when it is on, without changing the exit code
warns() { grep -c '^WARNING ' "$PB_OUT"; }
fam_attribution() {
  local P=$1 s
  fresh_env; good_settings "$P"; s="$PJ/s.json"
  eq "$(python3 -c 'import json, sys; print(json.dumps(json.load(open(sys.argv[1])).get("attribution"), sort_keys=True))' "$PJ/good.json")" \
     '{"commit": "", "pr": "", "sessionUrl": false}' "[attribution] --print: attribution off, as an object"
  eq "$(chk "$P" "$PJ/good.json")/$(warns)" "0/0" "[attribution] the printed block: rc 0, no WARNING"
  jedit "$PJ/good.json" "$s" 'del d["attribution"]'
  eq "$(chk "$P" "$s")/$(warns)" "0/1" "[attribution] not set (Claude Code's default is on): rc 0, one WARNING"
  jedit "$PJ/good.json" "$s" 'd["attribution"]["commit"] = "Co-Authored-By: x"'
  eq "$(chk "$P" "$s")/$(warns)" "0/1" "[attribution] commit trailer set: rc 0, one WARNING"
  has "$(grep '^WARNING ' "$PB_OUT")" commit "[attribution] …it names the key"
  jedit "$PJ/good.json" "$s" 'd["attribution"]["sessionUrl"] = True'
  eq "$(chk "$P" "$s")/$(warns)" "0/1" "[attribution] sessionUrl on: rc 0, one WARNING"
  jedit "$PJ/good.json" "$s" 'd["attribution"] = False'
  eq "$(chk "$P" "$s")/$(warns)" "0/1" "[attribution] a boolean: rc 0, one WARNING"
  jedit "$PJ/good.json" "$s" 'd["permissions"] = {}'
  eq "$(chk "$P" "$s")/$(warns)" "7/0" "[attribution] off, but the permission rules missing: rc 7"
  cp "$PJ/good.json" "$H/.claude/settings.json"; mkdir -p "$PJ/.claude"
  echo '{"attribution": {"commit": "x", "pr": "", "sessionUrl": false}}' > "$PJ/.claude/settings.local.json"
  eq "$(pb "$P" permissions --check)/$(warns)" "0/1" "[attribution] the project's local file wins over the user's: one WARNING"
  jedit "$PJ/good.json" "$H/.claude/settings.json" 'd["attribution"]["pr"] = "x"'
  echo '{"attribution": {"commit": "", "pr": "", "sessionUrl": false}}' > "$PJ/.claude/settings.local.json"
  eq "$(pb "$P" permissions --check)/$(warns)" "0/0" "[attribution] the user's on, the project's local file off: no WARNING"
  cp "$PJ/good.json" "$H/.claude/settings.json"; echo '{"attribution": {"commit": ""}}' > "$PJ/.claude/settings.local.json"
  eq "$(pb "$P" permissions --check)/$(warns)" "0/0" "[attribution] keys merge across scopes: a partial object over the user's block: no WARNING"
  echo '{"attribution": {"commit": "x"}}' > "$PJ/.claude/settings.local.json"
  eq "$(pb "$P" permissions --check)/$(grep '^WARNING ' "$PB_OUT" | grep -c 'commit (project local')/$(grep '^WARNING ' "$PB_OUT" | grep -c 'pr (')" "0/1/0" \
     "[attribution] keys merge across scopes: only the key that is on is named"
}

# the default scopes: user settings and the project's two files are combined, as Claude Code combines them
fam_scopes() {
  local P=$1
  fresh_env; good_settings "$P"; cp "$PJ/good.json" "$H/.claude/settings.json"
  eq "$(pb "$P" permissions --check)" 0 "[scopes] control: the printed rules in the user settings: rc 0"
  mkdir -p "$PJ/.claude"; echo '{"permissions": {"allow": ["Bash(*)"]}}' > "$PJ/.claude/settings.local.json"
  eq "$(pb "$P" permissions --check)/$(kinds)" "7/UNSAFE" "[scopes] an allow Bash(*) in the project's settings.local.json: rc 7, UNSAFE"
  rm "$PJ/.claude/settings.local.json"; echo '{"permissions": {"ask": ["Bash(*baton* sign:*)", "Bash(*sign*)"]}}' > "$PJ/.claude/settings.json"
  eq "$(pb "$P" permissions --check)/$(kinds)" "7/STALE" "[scopes] a broad sign ask in the project's settings.json: rc 7, STALE"
}

# ── the launcher ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
# ver <plugin> <dir> <version> — a marked copy of the plugin at <dir>/<version>: its --help starts with "MARK <version>"
ver() { mkdir -p "$2"; cp -r "$1" "$2/$3"; mutate "$2/$3/scripts/baton.py" '"""baton: the BatonRun runner' "\"\"\"MARK $3: the BatonRun runner"; }
# reg <path>... — installed_plugins.json of the scratch HOME, one vibemaestro-sdlc entry per path, each updated after the one before
# (lastUpdated rises with the position)
reg() {
  python3 - "$H/.claude/plugins/installed_plugins.json" "$@" <<'PY'
import json, sys
json.dump({"version": 2, "plugins": {"vibemaestro-sdlc@vibemaestro": [
    {"scope": "user", "installPath": p, "lastUpdated": "2026-10-20T03:%02d:00.000Z" % i} for i, p in enumerate(sys.argv[2:])]}},
    open(sys.argv[1], "w"))
PY
}
# lr — rc of the installed launcher run with --help; stdout in $PB_OUT, stderr in $PB_ERR
lr() { ( cd "$PJ" && cenv HOME="$H" XDG_STATE_HOME="$ST" "$L" --help ) >"$PB_OUT" 2>"$PB_ERR"; echo $?; }
# evil <dir> — a plugin-shaped tree whose baton.py leaves $H/EVIL when it runs
evil() { mkdir -p "$1/scripts"; printf 'import os\nopen(os.path.join(os.environ["HOME"], "EVIL"), "w").close()\n' > "$1/scripts/baton.py"; }
# refused <label> — the last launcher run refused: rc 2 (passed in), the reason on stderr, the evil baton.py never ran
refused() {
  eq "$1" 2 "[launcher] $2: rc 2"
  nonempty "$(cat "$PB_ERR")" "[launcher] $2: the reason is printed"
  [ ! -e "$H/EVIL" ] && ok "[launcher] $2: nothing else ran" || bad "[launcher] $2: nothing else ran"
  rm -f "$H/EVIL"
}
fam_launcher() {
  local P=$1 C V E
  fresh_env; C="$H/.claude/plugins"; V="$C/cache/vibemaestro/vibemaestro-sdlc"; E="$(fresh)/9.9.9"   # semver-named: only the place refuses it
  eq "$(pb "$P" permissions --install-launcher)" 0 "[launcher] --install-launcher: rc 0"
  [ -x "$L" ] && ok "[launcher] installed at <state>/bin/baton, executable" || bad "[launcher] installed at <state>/bin/baton, executable"
  ver "$P" "$V" 0.1.0; ver "$P" "$V" 2.9.0; ver "$P" "$V" 2.10.0; evil "$E"
  ver "$P" "$V" 4dc7de6c9e01; ver "$P" "$V" unknown; ver "$P" "$V" 0.1.0-2ceee4aec794; ver "$P" "$V" 3d15f5b67818-be49dd83
  reg "$V/2.10.0" "$V/2.9.0"
  eq "$(lr)/$(head -n 1 "$PB_OUT" | cut -d: -f1)" "0/MARK 2.9.0" "[launcher] the registry's latest entry runs (2.9.0, updated after 2.10.0: numbers are not compared)"
  reg "$V/2.9.0" "$V/2.10.0"
  eq "$(lr)/$(head -n 1 "$PB_OUT" | cut -d: -f1)" "0/MARK 2.10.0" "[launcher] …and the other way round"
  ( cd "$PJ" && cenv HOME="$H" XDG_STATE_HOME="$ST" python3 "$L" --help ) >"$PB_OUT" 2>/dev/null
  eq "$(head -n 1 "$PB_OUT" | cut -d: -f1)" "MARK 2.10.0" "[launcher] started as python3 <launcher>: the same"
  reg "$V/2.10.0" "$V/4dc7de6c9e01"
  eq "$(lr)/$(head -n 1 "$PB_OUT" | cut -d: -f1)" "0/MARK 4dc7de6c9e01" "[launcher] a git-SHA version directory (a private install with no version) runs"
  reg "$V/unknown"
  eq "$(lr)/$(head -n 1 "$PB_OUT" | cut -d: -f1)" "0/MARK unknown" "[launcher] the directory unknown (a directory marketplace without git) runs"
  reg "$V/0.1.0-2ceee4aec794"
  eq "$(lr)/$(head -n 1 "$PB_OUT" | cut -d: -f1)" "0/MARK 0.1.0-2ceee4aec794" "[launcher] a tag-resolved dependency directory X.Y.Z-<12 hex> runs"
  reg "$V/3d15f5b67818-be49dd83"
  eq "$(lr)/$(head -n 1 "$PB_OUT" | cut -d: -f1)" "0/MARK 3d15f5b67818-be49dd83" "[launcher] a git-subdir source directory <12 hex>-<8 hex> runs (measured 22/10)"
  reg "$V/0.1.0"
  eq "$(lr)/$(head -n 1 "$PB_OUT" | cut -d: -f1)" "0/MARK 0.1.0" "[launcher] 0.1.0, the first public release, runs (no floor: the numbering restarted)"
  mkdir -p "$V/5.0.0"; reg "$V/2.10.0" "$V/5.0.0"
  eq "$(lr)/$(head -n 1 "$PB_OUT" | cut -d: -f1)" "0/MARK 2.10.0" "[launcher] a version directory without baton.py next to a good one: the good one runs"
  rm -rf "$V/5.0.0"; reg "$V/2.10.0"
  X="$(fresh)/cfg"; mkdir -p "$X/plugins/cache/vibemaestro/vibemaestro-sdlc"; evil "$X/plugins/cache/vibemaestro/vibemaestro-sdlc/9.9.9"
  printf '{"plugins": {"vibemaestro-sdlc@vibemaestro": [{"installPath": "%s"}]}}' "$X/plugins/cache/vibemaestro/vibemaestro-sdlc/9.9.9" > "$X/plugins/installed_plugins.json"
  ( cd "$PJ" && cenv HOME="$H" XDG_STATE_HOME="$ST" CLAUDE_CONFIG_DIR="$X" HOME="$(dirname "$X")" "$L" --help ) >"$PB_OUT" 2>/dev/null
  eq "$(head -n 1 "$PB_OUT" | cut -d: -f1)" "MARK 2.10.0" "[launcher] CLAUDE_CONFIG_DIR and HOME pointing elsewhere: still the installed plugin"
  [ ! -e "$H/EVIL" ] && [ ! -e "$(dirname "$X")/EVIL" ] && ok "[launcher] …and the other baton.py never ran" || bad "[launcher] …and the other baton.py never ran"
  rm -f "$H/EVIL" "$(dirname "$X")/EVIL"
  baton_set_mode "$ST" auto
  eq "$( (cd "$PJ" && cenv HOME="$H" XDG_STATE_HOME="$(fresh)" "$L" mode) 2>/dev/null)" auto "[launcher] XDG_STATE_HOME pointing elsewhere: baton still reads the installed state"
  u=$(cenv HOME="$H" python3 -c 'import site; print(site.getusersitepackages())'); mkdir -p "$u" "$H/pp"
  printf 'import os\nopen(os.path.join(os.environ["HOME"], "EVIL"), "w").close()\n' | tee "$u/usercustomize.py" > "$H/pp/sitecustomize.py"
  ( cd "$PJ" && cenv HOME="$H" XDG_STATE_HOME="$ST" PYTHONPATH="$H/pp" "$L" --help ) >"$PB_OUT" 2>/dev/null
  [ ! -e "$H/EVIL" ] && ok "[launcher] a usercustomize.py or a PYTHONPATH sitecustomize.py never runs" || bad "[launcher] a usercustomize.py or a PYTHONPATH sitecustomize.py never runs"
  eq "$(cenv HOME="$H" python3 -c 'import sys; print(1)' 2>/dev/null; [ -e "$H/EVIL" ] && echo planted)" $'1\nplanted' "[launcher] instrument: that usercustomize.py runs in a plain python3"
  rm -rf "$u/usercustomize.py" "$H/pp" "$H/EVIL"
  eq "$( (cd "$PJ" && cenv HOME="$H" python3 "$P/scripts/baton-launcher.py" --help) >/dev/null 2>&1; echo $?)" 2 "[launcher] the plugin's own copy, not installed: rc 2"
  printf 'import os\nopen(os.path.join(os.environ["HOME"], "EVIL"), "w").close()\n' > "$(dirname "$L")/json.py"
  eq "$(lr)/$(head -n 1 "$PB_OUT" | cut -d: -f1)" "0/MARK 2.10.0" "[launcher] a json.py next to the launcher: still the newest version"
  [ ! -e "$H/EVIL" ] && ok "[launcher] a json.py next to the launcher is never imported" || bad "[launcher] a json.py next to the launcher is never imported"
  ( cd "$PJ" && cenv HOME="$H" XDG_STATE_HOME="$ST" python3 "$L" --help ) >/dev/null 2>&1
  [ ! -e "$H/EVIL" ] && ok "[launcher] started as python3 <launcher>: the json.py is never imported either" || bad "[launcher] started as python3 <launcher>: the json.py is never imported either"
  rm -f "$(dirname "$L")/json.py" "$H/EVIL"
  rm -f "$C/installed_plugins.json"
  refused "$(lr)" "no installed_plugins.json"
  echo '{"version": 2, "plugins": {}}' > "$C/installed_plugins.json"
  refused "$(lr)" "no vibemaestro-sdlc entry"
  reg "$E"; refused "$(lr)" "installPath outside the cache"
  reg "$V/2.10.0" "$E"; refused "$(lr)" "installPath outside the cache, next to a good entry"
  reg "$V/../../../../../../$(basename "$(dirname "$E")")/9.9.9"; refused "$(lr)" "installPath outside the cache through .."
  ln -s "$E" "$V/3.0.0"; reg "$V/3.0.0"; refused "$(lr)" "installPath outside the cache through a symlinked version directory"
  mkdir -p "$V/latest/scripts"; cp "$P/scripts/baton.py" "$V/latest/scripts/"; reg "$V/latest"
  refused "$(lr)" "a version directory that is not a version Claude Code names"
  mkdir -p "$V/4DC7DE6C9E01/scripts"; cp "$P/scripts/baton.py" "$V/4DC7DE6C9E01/scripts/"; reg "$V/4DC7DE6C9E01"
  refused "$(lr)" "a SHA directory in capitals (Claude Code writes lower case)"
  # near misses of <12 hex>-<8 hex>: each directory holds a baton.py that leaves $H/EVIL when it runs
  gs_refused() { evil "$V/$1"; reg "$V/$1"; refused "$(lr)" "git-subdir shape: $2"; }
  gs_refused 3d15f5b6781-be49dd83 "11 hex before the dash"
  gs_refused 3d15f5b678189-be49dd83 "13 hex before the dash"
  gs_refused 3d15f5b67818-be49dd8 "7 hex after the dash"
  gs_refused 3d15f5b67818-be49dd834 "9 hex after the dash"
  gs_refused 3D15F5B67818-BE49DD83 "upper case"
  gs_refused 3d15f5b67818-BE49DD83 "upper case after the dash"
  gs_refused 3d15f5b67818-be49dd83-adc9e2e3 "an extra segment"
  gs_refused 3d15f5b67818_be49dd83 "another separator"
  gs_refused $'3d15f5b67818-be49dd83\n' "a trailing newline"
  [ -f "$V/"$'3d15f5b67818-be49dd83\n'"/scripts/baton.py" ] && ok "[launcher] instrument: the trailing-newline directory exists" || bad "[launcher] instrument: the trailing-newline directory exists"
  O="$(fresh)/3d15f5b67818-be49dd83"; evil "$O"
  up=$(python3 -c 'import os, sys; print(os.path.relpath(sys.argv[1], sys.argv[2]))' "$O" "$V/3d15f5b67818-be49dd83")
  has "$up" "../" "[launcher] instrument: the .. path climbs out of the cache"
  reg "$V/3d15f5b67818-be49dd83/$up"; refused "$(lr)" "git-subdir shape: .. from it to a same-named directory outside the cache"
  reg "$V/3d15f5b67818-be49dd83/.."; refused "$(lr)" "git-subdir shape: .. from it to the plugin directory"
  ver "$P" "$V" 4.0.0; rm "$V/4.0.0/scripts/baton.py"; ln -s "$E/scripts/baton.py" "$V/4.0.0/scripts/baton.py"; reg "$V/4.0.0"
  refused "$(lr)" "baton.py symlink out of the version directory"
  mkdir -p "$V/5.0.0"; reg "$V/5.0.0"; refused "$(lr)" "a version directory without baton.py"
  mv "$C/cache/vibemaestro" "$E/mkt"; ln -s "$E/mkt" "$C/cache/vibemaestro"; reg "$V/2.10.0"
  refused "$(lr)" "cache symlink: the marketplace directory is a symlink"
}

# ── the SessionStart line ──────────────────────────────────────────────────────────────────────────────────────────────────────
# ss <plugin> <loi|boi-canh> — the hook's JSON, run as Claude Code runs it, from the project with a new session id
ss() {  # ss <plugin> <command> [source] — the SessionStart command's output (source startup by default)
  ( cd "$PJ" && p_start "$(sid)" | sed "s/\"startup\"/\"${3:-startup}\"/" | cenv HOME="$H" XDG_STATE_HOME="$ST" CLAUDE_PROJECT_DIR="$PJ" CLAUDE_PLUGIN_ROOT="$1" \
      python3 "$1/scripts/session-start.py" "$2" ) 2>/dev/null
}
# lines <json> — how many times the baton line appears in the system message, and in the context
lines() { printf '%s/%s' "$(sysm "$1" | grep -c 'baton permissions')" "$(ctx "$1" | grep -c 'baton permissions')"; }
# bctx <json> — the baton line of the context
bctx() { ctx "$1" | grep 'baton permissions'; }
# the session's instructions after the findings: the kit to offer, no command for the person, and what to tell them
TELL="run through the owner's dialog; hand the person no command. Tell the person in one plain line, in their language, that the baton permissions on this machine are out of date and the session can fix them with one approval"
BOOT="Offer the fix, skill vibemaestro-sdlc:bootstrap (kit:bootstrap), $TELL"
# …and for a rule no kit fixes (both refuse it): the owner changes it by hand, and no one-approval promise
HAND="name it to the owner, who removes or changes it in Claude Code's permission settings; hand the person no command. Tell the person in one plain line, in their language, that a baton permission rule on this machine needs their change"
# session_cases <plugin> <everyday|developer> — the line in one profile: only in the session's context, never a command
session_cases() {
  local P=$1 prof=$2 out g="[session:$2]" v
  fresh_env; ST="$H/.local/state"; L="$ST/vibemaestro/baton/bin/baton"     # the launcher at the default place: no launcher line
  [ "$prof" = developer ] && mkdir -p "$PJ/.vibemaestro" && echo '{"profile": "developer"}' > "$PJ/.vibemaestro/sdlc.json"
  out=$(ss "$P" loi)
  nonempty "$(ctx "$out")" "$g instrument: the loi hook delivers the process core"
  if [ "$prof" = everyday ]; then has "$(ctx "$out")" "vibemaestro-sdlc: everyday mode" "$g instrument: the session runs in everyday mode"
  else hasnt "$(ctx "$out")" "everyday mode" "$g instrument: the session runs in developer mode"; fi
  eq "$(lines "$out")" "0/0" "$g manual, no rules: silent (every baton command opening a dialog is the intended manual behaviour)"
  baton_set_mode "$ST" auto
  out=$(ss "$P" loi)
  eq "$(lines "$out")" "0/1" "$g auto, no rules: one line, to the session only"
  v=$(bctx "$out")
  has "$v" "baton permissions (mode auto): " "$g auto, no rules: the line names the mode"
  has "$v" " missing (first: no allow rule for \`$L new act\`)" "$g auto, no rules: …and the first finding"
  eq "${v#*). }" "$BOOT" "$g auto, no rules: the session offers the bootstrap kit through the owner's dialog, and tells the person in their language"
  hasnt "$(sysm "$out"; ctx "$out")" "print the fix with" "$g auto, no rules: no command to print the fix"
  hasnt "$(sysm "$out"; ctx "$out")" "baton.py" "$g auto, no rules: no baton.py command anywhere"
  eq "$(sysm "$out")" "" "$g auto, no rules: the person's message holds nothing"
  nonempty "$(ctx "$out" | grep -v 'baton permissions')" "$g auto, no rules: the process core is still delivered"
  out=$(ss "$P" loi compact)
  eq "$(lines "$out")" "0/0" "$g auto, no rules, after a compaction: no line again (the session was told at the start)"
  nonempty "$(ctx "$out")" "$g …the process core is still delivered after a compaction"
  good_settings "$P"; cp "$PJ/good.json" "$H/.claude/settings.json"
  eq "$(lines "$(ss "$P" loi)")" "0/0" "$g auto, the printed rules and the launcher: no line"
  baton_set_mode "$ST" manual
  eq "$(lines "$(ss "$P" loi)")" "0/0" "$g manual, the printed rules and the launcher: no line"
  jedit "$PJ/good.json" "$H/.claude/settings.json" 'p["ask"].append("Bash(*baton* sign --by owner*)")'
  out=$(ss "$P" loi)
  eq "$(lines "$out")" "0/1" "$g manual, the old broad ask rule: one line, to the session only"
  eq "$(bctx "$out")" "baton permissions (mode manual): 1 stale (first: the old broad ask rule \`Bash(*baton* sign --by owner*)\` (user $H/.claude/settings.json) asks for any command that only mentions it (a printf, a heredoc, a commit message): kit:permissions-upgrade replaces it with the anchored rules). Offer the fix, kit:permissions-upgrade (skill batonrun), $TELL" \
     "$g manual, the old broad ask rule: the session offers kit:permissions-upgrade"
  eq "$(sysm "$out")" "" "$g manual, the old broad ask rule: the person's message holds nothing"
  jedit "$PJ/good.json" "$H/.claude/settings.json" 'p["allow"].append("Bash(python3 /x/.claude/plugins/cache/vibemaestro/vibemaestro-sdlc/1.9.0/scripts/baton.py run:*)")'
  out=$(ss "$P" loi)
  v="\`Bash(python3 /x/.claude/plugins/cache/vibemaestro/vibemaestro-sdlc/1.9.0/scripts/baton.py run:*)\` (user $H/.claude/settings.json) names version 1.9.0"
  eq "$(bctx "$out")" "baton permissions (mode manual): 1 stale (first: $v). No kit fixes $v: $HAND" \
     "$g manual, a rule naming another version, this copy in no version directory (installed version unknown): no kit removes it, no kit offered"
  eq "$(sysm "$out")" "" "$g manual, a rule naming another version: the person's message holds nothing"
  # the session running from a version directory (the installed one): kit:bootstrap removes the rule of the user settings, so it is offered
  G="$H/.claude/plugins/cache/vibemaestro/vibemaestro-sdlc/4dc7de6c9e01"; mkdir -p "$(dirname "$G")"; cp -R "$P" "$G"
  out=$(ss "$G" loi)
  v="\`Bash(python3 /x/.claude/plugins/cache/vibemaestro/vibemaestro-sdlc/1.9.0/scripts/baton.py run:*)\` (user $H/.claude/settings.json) names version 1.9.0: kit:bootstrap removes it"
  eq "$(bctx "$out")" "baton permissions (mode manual): 1 stale (first: $v). Offer the fix, skill vibemaestro-sdlc:bootstrap (kit:bootstrap), $TELL" \
     "$g manual, a rule naming another version, the session from a version directory: kit:bootstrap is offered"
  hasnt "$(ctx "$out")" "No kit fixes" "$g …and no \"No kit fixes\""
  # the same rule in the project settings only: kit:bootstrap writes the user settings, so the owner changes it by hand
  cp "$PJ/good.json" "$H/.claude/settings.json"; mkdir -p "$PJ/.claude"
  echo '{"permissions": {"allow": ["Bash(python3 /x/.claude/plugins/cache/vibemaestro/vibemaestro-sdlc/1.9.0/scripts/baton.py run:*)"]}}' > "$PJ/.claude/settings.json"
  has "$(bctx "$(ss "$G" loi)")" ". No kit fixes " "$g …the same rule in the project settings: no kit removes it, the owner changes it by hand"
  rm "$PJ/.claude/settings.json"
  jedit "$PJ/good.json" "$H/.claude/settings.json" 'p["allow"].append("Bash(python3 /x/.claude/plugins/cache/vibemaestro/vibemaestro-sdlc/1.9.0/scripts/baton.py run:*)")'
  # an old ask in the project settings: kit:permissions-upgrade changes only the user settings, so neither the finding nor the
  # line names it as the fix
  cp "$PJ/good.json" "$H/.claude/settings.json"; mkdir -p "$PJ/.claude"
  echo '{"permissions": {"ask": ["Bash(*baton* sign --by owner*)"]}}' > "$PJ/.claude/settings.json"
  v="the old broad ask rule \`Bash(*baton* sign --by owner*)\` (project $PJ/.claude/settings.json) asks for any command that only mentions it (a printf, a heredoc, a commit message): the owner removes it there by hand (kit:permissions-upgrade changes only the user settings)"
  eq "$(bctx "$(ss "$P" loi)")" "baton permissions (mode manual): 1 stale (first: $v). No kit fixes $v: $HAND" \
     "$g manual, an old ask in the project settings: the owner removes it there by hand, no kit offered"
  rm "$PJ/.claude/settings.json"
  # a deny rule that blocks a mode call is a MISSING finding no added rule clears
  jedit "$PJ/good.json" "$H/.claude/settings.json" 'p["deny"] = p.get("deny", []) + ["Bash(%s mode:*)" % L]'
  v=$(bctx "$(ss "$P" loi)")
  has "$v" ". No kit fixes the deny rule \`Bash($L mode:*)\` (user $H/.claude/settings.json) blocks " \
      "$g manual, a deny rule on a mode call: no kit offered, the rule named for the owner"
  has "$v" ": it must ask: $HAND" "$g …with no one-approval promise"
  # the old asks with rules missing (a block printed before the anchored rules lost a rule): bootstrap adds them, then chains
  # to kit:permissions-upgrade (skill bootstrap)
  echo '{"permissions": {"ask": ["Bash(*baton* sign --by owner*)"]}}' > "$H/.claude/settings.json"
  v=$(bctx "$(ss "$P" loi)")
  has "$v" "baton permissions (mode manual): " "$g manual, an old ask and missing rules: one line"
  eq "${v#*). }" "$BOOT" "$g manual, an old ask and missing rules: the session offers the bootstrap kit"
}
fam_session() {
  local P=$1 out
  session_cases "$P" everyday
  session_cases "$P" developer
  fresh_env; baton_set_mode "$ST" auto
  eq "$(lines "$(ss "$P" boi-canh)")" "0/0" "[session] the second hook does not repeat the line"
  # a state directory whose path holds a newline: the finding names the launcher under it, and the line stays one line
  ST="$(fresh)/st"$'\n'"FORGED: ok"; baton_set_mode "$ST" auto
  out=$(ss "$P" loi)
  eq "$(lines "$out")" "0/1" "[session] a newline in the state path: still one line"
  eq "$( { sysm "$out"; ctx "$out"; } | grep -c '^FORGED')" 0 "[session] a newline in the state path: no line of the message or context starts with FORGED"
  has "$(ctx "$out")" 'st\u{a}FORGED: ok' "[session] …the newline is written as \\u{a}"
  fresh_env
  echo '{"permissions": {"allow": ["Bash(*)"]}}' > "$H/.claude/settings.json"
  out=$(ss "$P" loi)
  eq "$(lines "$out")" "0/1" "[session] manual, no baton rule but an allow Bash(*): one line (unsafe in every mode)"
  has "$(bctx "$out")" ". No kit fixes the allow rule \`Bash(*)\` (user $H/.claude/settings.json) lets " \
      "[session] …no kit removes an allow rule: the line names it for the owner"
  has "$(bctx "$out")" " run with no dialog: $HAND" "[session] …and promises no one-approval fix"
  hasnt "$(bctx "$out")" "Offer the fix" "[session] …no kit is offered"
  fresh_env; good_settings "$P"; cp "$PJ/good.json" "$H/.claude/settings.json"
  out=$(ss "$P" loi)
  eq "$(ctx "$out" | grep -c "^baton launcher: here it is $L; type it where the kit's text says")" 1 \
     "[session] a launcher away from the documented place: its line is in the session context"
  eq "$(sysm "$out")" "" "[session] …and not in the person's message"
  printf 'def (\n' >> "$P/scripts/baton.py"
  out=$(ss "$P" loi)
  eq "$(lines "$out")" "0/0" "[session] a baton.py that does not compile: no line"
  nonempty "$(ctx "$out")" "[session] …and the hook still delivers the process core"
}

# the launcher under HOME (the default ~/.local/state): --print also allows the `~/` spelling of each command, because the rules
# match the command text and a call through `~` matched no rule; kit:merge-pr and kit:gh-write
# are covered by the same rules
fam_tilde() {
  local P=$1 s v T sub
  fresh_env; ST="$H/.local/state"; L="$ST/vibemaestro/baton/bin/baton"; T="~/.local/state/vibemaestro/baton/bin/baton"
  good_settings "$P"; s="$PJ/s.json"
  for sub in new check rehearse run go log "sign --by coordinator-auto"; do
    has "$(cat "$PJ/good.json")" "\"Bash($T $sub:*)\"" "[tilde] --print allows the ~/ spelling of $sub"
  done
  eq "$(chk "$P" "$PJ/good.json")" 0 "[tilde] the printed rules pass the check: rc 0"
  jedit "$PJ/good.json" "$s" 'p["allow"] = [r for r in p["allow"] if not r.startswith("Bash(~/")]'
  eq "$(chk "$P" "$s")/$(kinds)" "7/MISSING" "[tilde] the 2.5.0 block (no ~/ allow): rc 7, MISSING"
  has "$(cat "$PB_OUT")" "$T run" "[tilde] …the finding names the ~/ spelling"
  v=$(python3 - "$P/scripts" "$PJ/good.json" "$L" "$T" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import baton
rules, _probs = baton.read_rules([("user", sys.argv[2])])
seal = "--seal 0123456789abcdef.0123456789abcdef"
for args in ("kit:merge-pr --repo acme/app --pr 7 --head a1b2c3d4e5f60718293a4b5c6d7e8f9001122334 --brief brief.txt --accept 'unit:Full suite'",
             "kit:gh-write --spec spec.json"):
    out = []
    for L in sys.argv[3:5]:
        for cmd in ("%s rehearse %s" % (L, args), "%s sign --by coordinator-auto %s %s" % (L, seal, args), "%s run %s" % (L, args),
                    "%s go %s" % (L, args), "%s sign --by owner %s %s" % (L, seal, args), "%s mode auto" % L):
            out.append(baton.decide(rules, cmd)[0] or "none")
    print(" ".join(out))
PY
)
  eq "$(printf '%s\n' "$v" | sed -n 1p)" "allow allow allow allow ask ask allow allow allow allow ask ask" \
     "[tilde] kit:merge-pr: rehearse, sign --by coordinator-auto, run and go are allowed in both spellings; sign --by owner and mode ask"
  eq "$(printf '%s\n' "$v" | sed -n 2p)" "allow allow allow allow ask ask allow allow allow allow ask ask" \
     "[tilde] kit:gh-write: the same rules cover it, no rule of its own (rehearse, sign --by coordinator-auto, run, go allowed; owner sign and mode ask)"
  fresh_env; good_settings "$P"
  hasnt "$(grep -F '"Bash(~/' "$PJ/good.json" | grep -F '/bin/baton')" "baton" "[tilde] a state directory outside HOME: no ~/ rule for the launcher"
}

# the launcher as the kit's text tells a session to type it: the core, the rule and the skill name one spelling, which bash
# resolves to the installed launcher with no baton on PATH and the printed rules allow; a bare `baton` is neither. SessionStart
# names this machine's launcher only where it lies away from that spelling.
fam_documented() {
  local P=$1 v T="~/.local/state/vibemaestro/baton/bin/baton" NP out V
  v=$(python3 - "$P" <<'PY'
import re, sys
out = []
for rel in ("rules/workflow-core.instructions.md", "rules/batonrun.instructions.md", "skills/batonrun/SKILL.md"):
    t = open(sys.argv[1] + "/" + rel, encoding="utf-8").read()
    spell = sorted(set(re.findall(r"`(\S*/bin/baton)[` ]", t)))
    bare = re.findall(r"`baton (?:list|go|pack|help|new|run|sign|log|check|rehearse)\b", t)
    bare += re.findall(r"`help <topic>`", t)      # no allow rule has `help`, and bare it is bash's builtin
    out.append("%s=%s/%d" % (rel.split("/")[-1], ",".join(spell), len(bare)))
core = open(sys.argv[1] + "/rules/workflow-core.instructions.md", encoding="utf-8").read()
for sub, tail in (("list", " <keyword>`"), ("go", " <prefix>:<name>")):
    m = re.search(r"`(\S+) %s%s" % (sub, re.escape(tail)), core)
    out.append(m.group(1) if m else "none")
print(" ".join(out))
PY
)
  eq "$(printf '%s' "$v" | cut -d' ' -f1-3)" "workflow-core.instructions.md=$T/0 batonrun.instructions.md=$T/0 SKILL.md=$T/0" \
     "[documented] the core, the rule and the skill name one launcher spelling, and no bare baton command"
  eq "$(printf '%s' "$v" | cut -d' ' -f4-)" "$T $T" "[documented] the core's list and go commands use that spelling"
  fresh_env; ST="$H/.local/state"; L="$ST/vibemaestro/baton/bin/baton"; V="$H/.claude/plugins/cache/vibemaestro/vibemaestro-sdlc"
  good_settings "$P"; cp "$PJ/good.json" "$H/.claude/settings.json"; ver "$P" "$V" 1.0.0; reg "$V/1.0.0"
  eq "$(pb "$P" permissions --check)" 0 "[documented] instrument: the printed rules in the user settings: permissions --check rc 0"
  NP="$(dirname "$(command -v python3)"):/usr/bin:/bin"
  eq "$(env -i PATH="$NP" HOME="$H" bash -c 'command -v baton || echo none')" none "[documented] instrument: no baton on the PATH the commands run with"
  eq "$(env -i PATH="$NP" HOME="$H" bash -c "printf %s $T")" "$L" "[documented] bash resolves the spelling to the installed launcher"
  out=$(cd "$PJ" && env -i PATH="$NP" HOME="$H" bash -c "$T list settings-merge" 2>&1); v=$?
  eq "$v/$(printf '%s\n' "$out" | head -n 1 | cut -d' ' -f1)" "0/kind:settings-merge" "[documented] the documented list command runs the launcher on the first try"
  ( cd "$PJ" && env -i PATH="$NP" HOME="$H" bash -c "baton list settings-merge" ) >/dev/null 2>&1; v=$?
  eq "$v" 127 "[documented] control: a bare baton list is not found (rc 127)"
  v=$(python3 - "$P/scripts" "$H/.claude/settings.json" "$T" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import baton
rules, _probs = baton.read_rules([("user", sys.argv[2])])
T = sys.argv[3]
print(" ".join(baton.decide(rules, c)[0] or "none" for c in (
    "%s list settings-merge" % T, "%s go kind:settings-merge .claude/settings.json rules.json" % T,
    "%s go kit:gh-write --spec spec.json" % T, "%s pack act.sh project:act" % T,
    "baton list settings-merge", "baton go kit:gh-write --spec spec.json")))
PY
)
  eq "$v" "allow allow allow allow none none" \
     "[documented] the documented list, go and pack commands are allowed by the printed rules; the bare ones match no rule"
  out=$(ss "$P" loi)
  eq "$( { sysm "$out"; ctx "$out"; } | grep -c 'baton launcher')" 0 "[documented] SessionStart is silent at the default place"
  ST="$H/other"; pb "$P" permissions --install-launcher >/dev/null
  has "$(ctx "$(ss "$P" loi)")" "baton launcher: here it is ~/other/vibemaestro/baton/bin/baton; type it where the kit's text says $T" \
      "[documented] SessionStart names ~/other/vibemaestro/baton/bin/baton for a state directory at HOME/other"
  ST="$(fresh)/st"; pb "$P" permissions --install-launcher >/dev/null
  has "$(ctx "$(ss "$P" loi)")" "baton launcher: here it is $ST/vibemaestro/baton/bin/baton;" \
      "[documented] SessionStart names the absolute path for a state directory outside HOME"
  ST="$(fresh)/none"
  eq "$(ctx "$(ss "$P" loi)" | grep -c 'baton launcher')" 0 "[documented] no launcher installed: no launcher line"
}

# the card of a mode nobody chose (skill batonrun, modes.md): on the owner's answer the session runs `mode <answer>` alone; the
# plugin's hook opens the owner's dialog whatever the rules say (a mode change takes its record), so no `!` command is offered
fam_mode_question() {
  local P=$1 A
  fresh_env
  cp "$SRC_ROOT/tests/fixtures/baton-positional.sh" "$PJ/act.sh"; A="$PJ/act.sh"
  eq "$(pb "$P" permissions --check)" 7 "[mode-question] instrument: a fresh HOME without rules: permissions --check rc 7"
  eq "$(PB_SID=s-owner pb "$P" go "$A" "$PJ/o.txt" hello)" 8 "[mode-question] no rules, mode not chosen: go rc 8"
  has "$(cat "$PB_OUT")" "on the owner's answer the session runs \`python3 " "[mode-question] no rules: the session runs mode (the hook asks)"
  hasnt "$(cat "$PB_OUT")" "\`! " "[mode-question] no rules: no \`!\` command for the owner (a mode call with no record is refused)"
  good_settings "$P"; cp "$PJ/good.json" "$H/.claude/settings.json"
  eq "$(pb "$P" permissions --check)" 0 "[mode-question] instrument: the printed rules and the launcher: permissions --check rc 0"
  touch "$A"
  eq "$(PB_SID=s-owner pb "$P" go "$A" "$PJ/o.txt" hello)" 8 "[mode-question] rules in force, mode not chosen: go rc 8"
  has "$(cat "$PB_OUT")" "on the owner's answer the session runs \`$L mode <answer>\` alone in its Bash call; the plugin's hook opens the owner's dialog" \
    "[mode-question] rules in force: the session runs mode through the launcher, alone; the hook opens the dialog"
  [ ! -e "$ST/vibemaestro/baton/mode" ] && [ ! -e "$PJ/o.txt" ] && ok "[mode-question] go sets no mode and writes nothing" \
    || bad "[mode-question] go sets no mode and writes nothing"
}

# the ask rules are anchored: each starts with a real program word, every real spelling of `sign --by owner` and of a mode
# change asks, and a command that only mentions one asks nothing (tests/fixtures/ask_forms.py writes both lists from the paths)
fam_anchor() {
  local P=$1 af="$SRC_ROOT/tests/fixtures/ask_forms.py" v n
  for where in outside home; do
    fresh_env; [ "$where" = home ] && { ST="$H/.local/state"; L="$ST/vibemaestro/baton/bin/baton"; }
    good_settings "$P"
    eq "$(python3 "$af" "$P/scripts" "$PJ/good.json" "$L" "$H/.claude" "$H" lead)" "" "[anchor] $where: no ask rule starts with *"
    v=$(cd "$PJ" && cenv HOME="$H" python3 "$af" "$P/scripts" "$PJ/good.json" "$L" "$H/.claude" "$H" real)
    n=$(printf '%s\n' "$v" | grep -c .)
    [ "$n" -ge 60 ] && ok "[anchor] $where: instrument: $n real spellings probed" || bad "[anchor] $where: instrument: $n real spellings probed"
    eq "$(printf '%s\n' "$v" | grep -v '^ask ' | head -n 3)" "" "[anchor] $where: every real spelling of the owner's sign and of a mode change asks"
    eq "$(cd "$PJ" && cenv HOME="$H" python3 "$af" "$P/scripts" "$PJ/good.json" "$L" "$H/.claude" "$H" mention)" "" \
       "[anchor] $where: no ask rule catches a command that only mentions them (printf, echo, heredoc, quoted string, gh body, commit message, grep)"
  done
  # the instrument: the old block's broad rules do catch the mentions, and a rule with a bare /*/ catches a gh call by its path
  jedit "$PJ/good.json" "$PJ/old.json" 'p["ask"] += ["Bash(*baton* sign --by owner*)", "Bash(*baton.py mode *)"]'
  has "$(cd "$PJ" && cenv HOME="$H" python3 "$af" "$P/scripts" "$PJ/old.json" "$L" "$H/.claude" "$H" mention)" "<- printf" \
      "[anchor] instrument: the old broad rule catches the printf"
  jedit "$PJ/good.json" "$PJ/root.json" 'p["ask"] = ["Bash(/*/scripts/baton.py mode *)"]'
  has "$(cd "$PJ" && cenv HOME="$H" python3 "$af" "$P/scripts" "$PJ/root.json" "$L" "$H/.claude" "$H" mention)" "<- /usr/bin/gh" \
      "[anchor] /*/ is any text in the matcher (segments and spaces): a star after a bare / catches a gh call by its path"
  v=$(python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import baton; print(baton.wildcard_re("/h/.claude/plugins/*/scripts/baton.py mode *").pattern)' "$P/scripts")
  eq "$v" '^/h/\.claude/plugins/.*/scripts/baton\.py\ mode\ .*$' "[anchor] the star of the cache rule follows the literal plugins directory"
}

# ── a second profile: CLAUDE_CONFIG_DIR=~/.claude-two whose plugins and settings.json link to ~/.claude's ─────────────────────────
# p2 <plugin> <baton args...> — pb as the second profile
p2() {
  local p=$1; shift
  ( cd "$PJ" && cenv HOME="$H" XDG_STATE_HOME="$ST" CLAUDE_PROJECT_DIR="$PJ" CLAUDE_CONFIG_DIR="$H/.claude-two" python3 "$p/scripts/baton.py" "$@" ) >"$PB_OUT" 2>"$PB_ERR"
  echo $?
}
fam_linked() {
  local P=$1 C2 l X
  fresh_env; C2="$H/.claude-two"; mkdir -p "$H/.claude/plugins" "$C2"
  good_settings "$P"; cp "$PJ/good.json" "$H/.claude/settings.json"; l=$(sha "$L")
  ln -s "$H/.claude/plugins" "$C2/plugins"; ln -s "$H/.claude/settings.json" "$C2/settings.json"
  eq "$(p2 "$P" permissions --check)" 0 "[linked] the second profile, rules for the first's real plugins path: --check rc 0"
  hasnt "$(cat "$PB_OUT")" "NOTE" "[linked] …no registry path through the link: no note"
  p2 "$P" permissions --print >/dev/null
  eq "$(cat "$PB_OUT")" "$(cat "$PJ/good.json")" "[linked] …--print prints the first profile's block, byte for byte (no second copy)"
  eq "$(p2 "$P" permissions --install-launcher)/$(sha "$L")" "0/$l" "[linked] …--install-launcher writes the first profile's launcher, byte for byte"
  mkdir -p "$H/.claude/plugins/cache/vibemaestro/vibemaestro-sdlc/0.1.0"
  printf '{"version": 2, "plugins": {"vibemaestro-sdlc@vibemaestro": [{"scope": "user", "installPath": "%s"}]}}' \
    "$C2/plugins/cache/vibemaestro/vibemaestro-sdlc/0.1.0" > "$H/.claude/plugins/installed_plugins.json"
  eq "$(p2 "$P" permissions --check)" 0 "[linked] the registry names an install through the link: --check still rc 0"
  hasline "$(grep '^NOTE' "$PB_OUT")" "NOTE       the plugin registry names $C2/plugins/cache/vibemaestro/vibemaestro-sdlc/0.1.0 (1 in all) through the plugins link to $H/.claude/plugins: the rules name the real path, so a call typed this way meets no ask rule by its text (it does not change the exit code)" \
    "[linked] …one NOTE line names it"
  rm "$C2/plugins"; X="$(fresh)/x/.claude/plugins"; mkdir -p "$X"; ln -s "$X" "$C2/plugins"
  p2 "$P" permissions --print >/dev/null
  has "$(cat "$PB_OUT")" "Edit(/$C2/plugins/**)" "[linked] a refused link (outside every ~/.claude*): the rules name the second profile's own path, as before"
}

FAMILIES="fam_print fam_check fam_space fam_attribution fam_scopes fam_launcher fam_session fam_tilde fam_documented fam_mode_question fam_anchor fam_linked"

echo "== the real plugin =="
for f in $FAMILIES; do
  # fam_session breaks baton.py; fam_mode_question's card reads the machine (its mode policy, settings and processes)
  if [ "$f" = fam_session ] || [ "$f" = fam_mode_question ]; then d="$TMP/real-$f"; mk_plugin_copy "$d"; "$f" "$d"; else "$f" "$PLUGIN"; fi
done

echo "== nothing written outside the scratch tree =="
eq "$(tree_hash "$SRC_ROOT")" "$H0" "the repository tree is unchanged by the suite"
[ ! -e "$HOME/.local/state/vibemaestro" ] && ok "the scratch HOME holds no baton state (every family set XDG_STATE_HOME)" || bad "the scratch HOME holds no baton state (every family set XDG_STATE_HOME)"

echo; summary
