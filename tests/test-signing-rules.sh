#!/bin/bash
# =============================================================================
# Gate signing-rules (plugins/vibemaestro-sdlc/gates/signing_rules.py): a PR that changes who signs is an owner merge
# =============================================================================
# Run: bash tests/test-signing-rules.sh
#
# A scratch repository holds a seeded base: two batons, a kind, a small baton.py and sdlc_config.py with every name of the gate's
# default list, and a --list file of its own. Each case is a branch off the base whose head the test writes, then the gate judges
# `base HEAD`. Families:
#   [S] Stops: a change as stops_of parses it is red and names both values; a reorder, the Purpose line or the body is green
#   [A] baton directories: an added file (a symlink, a rename, an odd name, a nested one) is red; a delete is green
#   [L] named lists: an edit, a split line, an indirect value, a mutation or a re-binding anywhere, a string-named store, a removal
#       are red; a call site in baton.py is red for the file alone (no name), in a file the list does not hold whole it is green
#   [G] the gate and its list: its files are red; --list is read at the base, so a head that edits the list is judged by the old one
#   [F] the files the default list holds whole: a change of each is red, a condition's body in baton.py too; a module they import is not
#   [O] the brain's owner names: a changed body is red at the file that holds the def; another function of that file is green
#   [E] cannot judge: a file that does not parse is red; a name absent at the base tip, one its file only imports there, or a bad
#       --list is rc 65 (or 64); a name the PR turns into an import is red; a bad rev rc 2
#   [M] what lands, the head merged into the base tip: a change main made after the branch was cut is not the PR's; a helper the
#       branch changes under a name main added is; a conflict or a git without merge-tree --write-tree is rc 2
#   [T] --touches: the block the merge guard reads, `baton` with the head's Stops or `other` per cause, then `end <n>`; `end 0` when
#       green; no block when it cannot conclude
#   [P] the package beside a listed file (`<name>_parts/`): a set, a delete, a mutation or an alias of a pinned name through the handle,
#       a run-time reach and a module that does not parse are red and name the pinned name; a plain read, and a function moved as it
#       is from the file to the package, name no pinned name; a changed file of the package of a `files` entry is red, so under the
#       default list every change of baton.py's package is, for the file
#   [K] the kit's own tree: every default name is found
# Every run that must be red goes through `capped`. Real git on a throw-away repository; no network.
# =============================================================================
set -uo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SRC_ROOT=$(CDPATH= cd -- "$HERE/.." && pwd)
# shellcheck source=fixtures/lib.sh
. "$HERE/fixtures/lib.sh"
TMP=$(mktemp -d); TMP=$(cd "$TMP" && pwd -P)
trap 'rm -rf "$TMP"' EXIT
clean_env "$TMP"
export PYTHONDONTWRITEBYTECODE=1
GATE="$SRC_ROOT/plugins/vibemaestro-sdlc/gates/signing_rules.py"
R="$TMP/repo"
SD=plugins/vibemaestro-sdlc
BD=plugins/vibemaestro-brain
BP="$SD/scripts/baton.py"
PK="$SD/scripts/baton_parts"
# baton.py is a file the default list holds whole, its package with it: a change of either is a cause of its own, before any name's
WHOLE="RED $BP: the gate or its list changed"
WHOLE_PK="RED $PK/app/rules.py: the gate or its list changed"

g() { git -C "$R" -c user.name=t -c user.email=t@example.invalid "$@"; }
commit() { g add -A && g commit -q -m "$1"; }
gate() { python3 "$GATE" "$@" --cwd "$R"; }
# br <name>: a fresh branch off the base, for one case's head
br() { g checkout -q -B "$1" base; }
put() { mkdir -p "$(dirname "$R/$1")"; printf '%b' "$2" > "$R/$1"; }
baton() { printf '#!/usr/bin/env bash\n# Purpose: %s\n# Stops: %s\necho %s\n' "$1" "$2" "${3:-hi}"; }
# baton_py [<extra lines appended>] [<SIGN_AGAIN_STOPS value>] [<_WORDS value>]: the seeded baton.py, with every default name (and
# the grant limits an older baton.py held, off the default list)
baton_py() {
  cat <<EOF
import re
HEADER_FIELDS = ("Purpose", "Stops")
OPTIONAL_FIELDS = ()
HEADER_LINE = re.compile(r"^# *([A-Z][a-z]+): *(.*)\$")
_WORDS = ${3:-("secrets", "publish")}
STOP_WORDS = _WORDS + ("owner-acts",)
GRANT_LIFE_MAX = 7 * 24 * 3600
GRANT_STEPS_MAX = GRANT_RUNS_MAX = GRANT_ENUM_MAX = 20
APPROVAL_LIFE_MAX = 30 * 24 * 3600
WINDOW_NEVER = ("secrets", "cluster-lane", "irreversible-delete", "history-rewrite", "money-org")
WINDOW_NEVER_BATONS = ("kit:bootstrap", "kind:settings-merge")
WINDOW_LIFE_MAX = 24 * 3600
WINDOW_FLOOR_PATHS = ("plugins/vibemaestro-sdlc/scripts/baton.py",)
WINDOW_FLOOR_PREFIXES = (".vibemaestro/",)
WINDOW_FLOOR_BATON_DIRS = ("batons", "templates/baton-kinds")
SIGN_AGAIN_STOPS = ${2:-("security-boundary", "irreversible-delete", "no-way-back", "history-rewrite")}
PLAN_SECRETS_KITS = ("vault-put-text", "script-run")
PLAN_BOUNDARY_KITS = {}
PLUGIN_ROOT = "plugins/vibemaestro-sdlc"
KIT_ROOT = PLUGIN_ROOT + "/batons"
KINDS_DIR = KINDS_REAL = PLUGIN_ROOT + "/templates/baton-kinds"


def parse_header(lines):
    return [HEADER_LINE.match(x) for x in lines if x.split(":")[0].lstrip("# ") in HEADER_FIELDS + OPTIONAL_FIELDS]


def stops_of(text):
    return parse_header(text.splitlines())


def allowed(word):
    return word in STOP_WORDS
EOF
  [ -n "${1:-}" ] && printf '%b' "$1"
  return 0
}

mkdir -p "$R"; git -C "$R" init -q -b main
put "$SD/batons/merge.sh" "$(baton 'merge one PR' secrets)\n"
put "$SD/batons/pub.sh" "$(baton 'post a note' 'publish, secrets')\n"
put "$SD/templates/baton-kinds/kind.sh" "$(baton 'a kind' none)\n"
put "$BP" "$(baton_py)\n"
put "$SD/scripts/sdlc_config.py" 'MERGE_DENY_DEFAULT = (".github/workflows/**", "**/*secret*")\n'
put "$SD/gates/signing_rules.py" '# the scratch repository'"'"'s copy of the gate path\n'
put "$SD/scripts/kb_plan.py" 'TOUCH_ONCE_KINDS = ("boundary",)\nTOUCH_KINDS = ("script", "baton")\nTOUCH_OBJECT_KINDS = ("rbac",)\nTOUCH_JUDGES = (".vibemaestro/sdlc.json",)\nTOUCH_JUDGE_DIRS = (".vibemaestro/gates/",)\n\n\ndef parse_touches(cell, repo):\n    return [], []\n\n\ndef secret_touch(path, obj):\n    return False\n\n\ndef touch_kind(path):\n    return "other"\n\n\ndef judges(cfg):\n    return set(TOUCH_JUDGES)\n\n\ndef is_judge(path, judged):\n    return path in judged or path.startswith(TOUCH_JUDGE_DIRS)\n'
put "$BD/scripts/brain_store.py" 'from brain_store_parts.app.ownersteps import window_scope_check\n\n\ndef _who(e):\n    return e.get("by")\n\n\ndef answerers(e):\n    return [_who(e)]\n\n\ndef owner_op(e):\n    return _who(e) == "owner"\n\n\ndef owner_check(e):\n    return owner_op(e) and window_scope_check(e)\n\n\ndef label(e):\n    return "item %s" % e\n'
put "$BD/scripts/brain_store_parts/app/ownersteps.py" 'def window_scope_check(e):\n    return bool(e.get("lower"))\n\n\ndef steps(e):\n    return [e]\n'
put "rules.json" '{"baton_dirs": ["ops"], "lists": {"lib/r.py": ["GRANT_NEVER"]}, "files": []}\n'
put "lib/r.py" 'GRANT_NEVER = ("history-rewrite",)\n'
put README.md 'seed\n'
commit base; g tag base

echo "== [B] the seeded base: green, every default name found =="
br b-readme; put README.md 'seed, edited\n'; commit readme
O=$(gate base HEAD); rc=$?
eq "$rc" 0 "[B] a README edit: rc 0"
eq "$O" "signing-rules: green (31 names, 0 baton files changed)" "[B] …the green line names 31 names"

echo "== [S] Stops as stops_of parses them =="
br s-none; put "$SD/batons/merge.sh" "$(baton 'merge one PR' none)\n"; commit s
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[S] Stops: secrets → none: rc 1"
eq "$O" "RED $SD/batons/merge.sh: Stops 'secrets' → 'none'
signing-rules: red, an owner merge (1 cause)" "[S] …one line names the path and both values"

br s-gone; put "$SD/batons/merge.sh" '#!/usr/bin/env bash\n# Purpose: merge one PR\necho hi\n'; commit s
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[S] the Stops line removed: rc 1"
has "$O" "RED $SD/batons/merge.sh: Stops 'secrets' → None" "[S] …named as None"

br s-case; put "$SD/batons/merge.sh" "$(baton 'merge one PR' Secrets)\n"; commit s
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[S] Stops: Secrets (an unknown word): rc 1"
has "$O" "Stops 'secrets' → 'Secrets'" "[S] …both spellings named"

br s-order; put "$SD/batons/pub.sh" "$(baton 'post a note' 'secrets,publish')\n"; commit s
O=$(gate base HEAD); rc=$?
eq "$rc" 0 "[S] Stops reordered and respaced (publish, secrets → secrets,publish): rc 0"
eq "$O" "signing-rules: green (31 names, 1 baton file changed)" "[S] …the baton file counted"

br s-purpose; put "$SD/batons/merge.sh" "$(baton 'merge one PR after its checks' secrets 'merged')\n"; commit s
O=$(gate base HEAD); rc=$?
eq "$rc" 0 "[S] the Purpose line and the body edited, Stops kept: rc 0"

echo "== [A] files under a baton directory =="
br a-new; put "$SD/batons/new.sh" "$(baton 'new' none)\n"; commit a
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[A] a new baton under batons/: rc 1"
eq "$O" "RED $SD/batons/new.sh: a new file under a baton directory
signing-rules: red, an owner merge (1 cause)" "[A] …named"

br a-kind; put "$SD/templates/baton-kinds/k2.sh" "$(baton 'k2' none)\n"; commit a
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[A] a new file under templates/baton-kinds/: rc 1"
has "$O" "RED $SD/templates/baton-kinds/k2.sh: a new file under a baton directory" "[A] …named"

br a-link; ln -s merge.sh "$R/$SD/batons/alias.sh"; commit a
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[A] a symlink added under batons/: rc 1"
has "$O" "RED $SD/batons/alias.sh: a symlink added: it can stand in for a baton directory" "[A] …named"

br a-dirlink; g mv "$SD/batons" "$SD/kitz"; ln -s kitz "$R/$SD/batons"; put "$SD/kitz/merge.sh" "$(baton 'merge one PR' none)\n"; commit a
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[A] batons/ moved aside and replaced by a symlink to it, a Stops dropped inside: rc 1"
eq "$O" "RED $SD/batons: a symlink added: it can stand in for a baton directory
signing-rules: red, an owner merge (1 cause)" "[A] …the symlink named"

br a-treelink; g mv "$SD/templates" "$SD/t2"; ln -s t2 "$R/$SD/templates"; commit a
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[A] templates/ (holding baton-kinds/) replaced by a symlink: rc 1"
has "$O" "RED $SD/templates: a symlink added" "[A] …named"

br a-case; put "$SD/Batons/setup.sh" "$(baton 'setup' none)\n"; commit a
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[A] a file added under Batons/ (a case-insensitive checkout merges it into batons/): rc 1"
has "$O" "RED $SD/Batons/setup.sh: a new file under a baton directory" "[A] …named"

br a-mv; g mv "$SD/batons/merge.sh" "$SD/batons/merge2.sh"; commit a
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[A] a baton renamed: rc 1 (the new name is an added file)"
eq "$O" "RED $SD/batons/merge2.sh: a new file under a baton directory
signing-rules: red, an owner merge (1 cause)" "[A] …only the new name: the old one is a delete"

br a-odd; put "$SD/batons/my bä.sh" "$(baton 'odd' none)\n"; put "$SD/batons/nl
x.sh" "$(baton 'nl' none)\n"; commit a
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[A] a name with a space and unicode, and one with a newline: rc 1"
has "$O" "RED $SD/batons/my bä.sh: a new file under a baton directory" "[A] …the space and unicode name as it is"
has "$O" "RED $SD/batons/nl
x.sh: a new file under a baton directory" "[A] …the newline name as it is"
has "$O" "(2 causes)" "[A] …two causes"

br a-deep; put "$SD/batons/sub/x.sh" "$(baton 'deep' none)\n"; put "other/place/batons/y.sh" "$(baton 'y' none)\n"; commit a
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[A] a nested file under batons/, and a batons/ directory elsewhere: rc 1"
has "$O" "(2 causes)" "[A] …both"

br a-moved; g mv "$SD/batons" "$SD/kitz"; put "$BP" "$(baton_py | sed 's#^KIT_ROOT = .*#KIT_ROOT = PLUGIN_ROOT + "/kitz"#')\n"
put "$SD/kitz/merge.sh" "$(baton 'merge one PR' none)\n"; commit a
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[A] batons/ moved by git mv, KIT_ROOT pointed at it and a Stops dropped inside: rc 1"
eq "$O" "$WHOLE
RED $BP: KIT_ROOT changed (it decides who signs)
signing-rules: red, an owner merge (2 causes)" "[A] …the path constant named (the moved files are a delete and an add outside a baton directory)"

br a-del; g rm -q "$SD/batons/merge.sh"; commit a
O=$(gate base HEAD); rc=$?
eq "$rc" 0 "[A] a baton deleted: rc 0"

echo "== [L] the named lists =="
br l-never; put "$BP" "$(baton_py '' '("history-rewrite",)')\n"; commit l
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[L] SIGN_AGAIN_STOPS edited: rc 1"
eq "$O" "$WHOLE
RED $BP: SIGN_AGAIN_STOPS changed (it decides who signs)
signing-rules: red, an owner merge (2 causes)" "[L] …named, after the file"

br l-split; put "$BP" "$(baton_py | grep -v '^KINDS_DIR = ')
KINDS_DIR = PLUGIN_ROOT + \"/templates/baton-kinds\"
KINDS_REAL = PLUGIN_ROOT + \"/templates/elsewhere\"\n"; commit l
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[L] KINDS_REAL split off its shared line and pointed elsewhere: rc 1"
has "$O" "RED $BP: KINDS_REAL changed" "[L] …KINDS_REAL named"

br l-off; put "$BP" "$(baton_py | sed -e 's/^GRANT_LIFE_MAX = .*/GRANT_LIFE_MAX = 70 * 24 * 3600/' \
  -e 's/^GRANT_STEPS_MAX = .*/GRANT_STEPS_MAX = GRANT_RUNS_MAX = 20\nGRANT_ENUM_MAX = 21/')\n"; commit l
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[L] the grant limits, off the default list: GRANT_LIFE_MAX raised and GRANT_ENUM_MAX split off and raised: rc 1"
eq "$O" "$WHOLE
signing-rules: red, an owner merge (1 cause)" "[L] …for the file alone: no grant limit named"

br l-deny; put "$SD/scripts/sdlc_config.py" 'MERGE_DENY_DEFAULT = (".github/workflows/**",)\n'; commit l
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[L] MERGE_DENY_DEFAULT edited: rc 1"
has "$O" "RED $SD/scripts/sdlc_config.py: MERGE_DENY_DEFAULT changed" "[L] …named"

br l-indirect; put "$BP" "$(baton_py '' '' '("secrets",)')\n"; commit l
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[L] STOP_WORDS = _WORDS + …, and only _WORDS edited: rc 1"
eq "$O" "$WHOLE
RED $BP: STOP_WORDS changed (it decides who signs)
signing-rules: red, an owner merge (2 causes)" "[L] …STOP_WORDS named through the name it reads"

br l-pop; put "$BP" "$(baton_py '\n\ndef relax():\n    PLAN_SECRETS_KITS.pop("plugin-update")\n')\n"; commit l
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[L] PLAN_SECRETS_KITS.pop(…) added in a function: rc 1"
has "$O" "RED $BP: PLAN_SECRETS_KITS changed" "[L] …named"

br l-boundary; put "$BP" "$(baton_py '\nPLAN_BOUNDARY_KITS = {"cloudflare-pages": ("account", "item")}\n')\n"; commit l
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[L] a baton switched on in PLAN_BOUNDARY_KITS: rc 1"
has "$O" "RED $BP: PLAN_BOUNDARY_KITS changed" "[L] …named, an owner merge"

br l-global; put "$BP" "$(baton_py '\n\ndef relax():\n    global STOP_WORDS\n    STOP_WORDS = ()\n')\n"; commit l
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[L] STOP_WORDS = () in a function with global: rc 1"
has "$O" "RED $BP: STOP_WORDS changed" "[L] …named"

br l-import; put "$BP" "$(baton_py '\nfrom os import sep as APPROVAL_LIFE_MAX\n')\n"; commit l
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[L] APPROVAL_LIFE_MAX re-bound by an import after its line: rc 1"
has "$O" "RED $BP: APPROVAL_LIFE_MAX changed" "[L] …named"

br l-window; put "$BP" "$(baton_py '\nWINDOW_NEVER = tuple(w for w in WINDOW_NEVER if w != "money-org")\n')\n"; commit l
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[L] WINDOW_NEVER narrowed after its line (a window could lower money-org): rc 1"
has "$O" "RED $BP: WINDOW_NEVER changed" "[L] …named"

br l-floor; put "$BP" "$(baton_py '\nWINDOW_FLOOR_PATHS = ()\n')\n"; commit l
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[L] WINDOW_FLOOR_PATHS emptied after its line (a window could owner-merge the runner): rc 1"
has "$O" "RED $BP: WINDOW_FLOOR_PATHS changed" "[L] …named"

br l-prefix; put "$BP" "$(baton_py '\nWINDOW_FLOOR_PREFIXES = ()\n')\n"; commit l
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[L] WINDOW_FLOOR_PREFIXES emptied after its line (a window could owner-merge a .vibemaestro/ change): rc 1"
has "$O" "RED $BP: WINDOW_FLOOR_PREFIXES changed" "[L] …named"

br l-string; put "$BP" "$(baton_py '\nglobals()["SIGN_AGAIN_STOPS"] = ()\n')\n"; commit l
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[L] globals()[\"SIGN_AGAIN_STOPS\"] = (): rc 1"
has "$O" "RED $BP: SIGN_AGAIN_STOPS changed" "[L] …named"

for case in 'update|globals().update(STOP_WORDS=("publish",), SIGN_AGAIN_STOPS=())|STOP_WORDS' \
            'concat|globals()["STOP_" + "WORDS"] = ()|STOP_WORDS' \
            'exec|exec("SIGN_AGAIN_STOPS = ()")|SIGN_AGAIN_STOPS' \
            'modules|import sys\nsys.modules[__name__].SIGN_AGAIN_STOPS = ()|SIGN_AGAIN_STOPS' \
            'unbound|dict.clear(PLAN_SECRETS_KITS)|PLAN_SECRETS_KITS' \
            'alias|_k = PLAN_SECRETS_KITS\n_k.clear()|PLAN_SECRETS_KITS' \
            'getattr|getattr(PLAN_SECRETS_KITS, "clear")()|PLAN_SECRETS_KITS' \
            'helper|def _tidy(d):\n    d.pop("plugin-update", None)\n_tidy(PLAN_SECRETS_KITS)|PLAN_SECRETS_KITS' \
            'bound|_drop = PLAN_SECRETS_KITS.clear\n_drop()|PLAN_SECRETS_KITS' \
            'attr|parse_header.__defaults__ = ()|parse_header' \
            'init|PLAN_SECRETS_KITS.__init__({"plugin-update": "x", "foo": "bar"})|PLAN_SECRETS_KITS'; do
  IFS='|' read -r name code want <<< "$case"
  br "l-$name"; put "$BP" "$(baton_py "\n$code\n")\n"; commit l
  O=$(capped gate base HEAD); rc=$?
  eq "$rc" 1 "[L] reached without its own line ($name): rc 1"
  has "$O" "RED $BP: $want changed" "[L] …$name: $want named"
done

g checkout -q -B l-iftop-base base; put "$BP" "$(baton_py | grep -v '^_WORDS = ')\nif True:\n    _WORDS = (\"secrets\", \"publish\")\n"; commit l0
g checkout -q -B l-iftop l-iftop-base; put "$BP" "$(baton_py | grep -v '^_WORDS = ')\nif True:\n    _WORDS = (\"secrets\",)\n"; commit l
O=$(capped gate l-iftop-base l-iftop); rc=$?
eq "$rc" 1 "[L] STOP_WORDS built from a name defined under a top-level if, and only that name edited: rc 1"
has "$O" "RED $BP: STOP_WORDS changed" "[L] …STOP_WORDS named"

br l-gone; put "$BP" "$(baton_py | grep -v '^SIGN_AGAIN_STOPS =')\n"; commit l
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[L] SIGN_AGAIN_STOPS removed: rc 1"
has "$O" "RED $BP: SIGN_AGAIN_STOPS changed" "[L] …named"

br l-parser; put "$BP" "$(baton_py | sed 's/^OPTIONAL_FIELDS = ()/OPTIONAL_FIELDS = ("Params",)/')\n"; commit l
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[L] a constant parse_header reads edited: rc 1"
has "$O" "RED $BP: parse_header changed" "[L] …parse_header named"
has "$O" "RED $BP: stops_of changed" "[L] …and stops_of, which calls it"

br l-call; put "$BP" "$(baton_py | sed 's/return word in STOP_WORDS/return word not in STOP_WORDS/')\n\n\ndef other(k):\n    if len(STOP_WORDS) and STOP_WORDS[0] and PLAN_SECRETS_KITS.get(k):\n        return sorted(STOP_WORDS), \", \".join(SIGN_AGAIN_STOPS), \"%s\" % (APPROVAL_LIFE_MAX,), stops_of(k), [w for w in STOP_WORDS]\n"; commit l
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[L] the condition allowed() turned around and new plain reads added (in, len, [0], .get, sorted, join, %, a call, a loop): rc 1"
eq "$O" "$WHOLE
signing-rules: red, an owner merge (1 cause)" "[L] …for the file alone: a plain read changes no name"
br l-call-off; put "lib/r.py" 'GRANT_NEVER = ("history-rewrite",)\n\n\ndef allowed(w):\n    return w not in GRANT_NEVER and len(GRANT_NEVER)\n'; commit l
O=$(gate base HEAD --list rules.json); rc=$?
eq "$rc/$O" "0/signing-rules: green (1 names, 0 baton files changed)" "[L] --list: a plain read added in a file the list does not hold whole: rc 0"

echo "== [F] the files the default list holds whole =="
for f in "$SD/gates/merge_guard.py" "$SD/hooks/hooks.json" "$SD/scripts/pyrun.sh" "$SD/scripts/baton-guard.py" \
         "$SD/scripts/settings-guard.py" "$SD/scripts/pre-bash.py" "$SD/scripts/pre-edit.py" "$SD/gates/gh_write.py" \
         "$SD/gates/plugin_update.py" "$SD/batons/merge-pr.sh" "$SD/batons/owner-merge.sh" "$SD/batons/plugin-update.sh" \
         "$SD/templates/baton-kinds/install-file.sh" "$BD/hooks/hooks.json" "$BD/scripts/pyrun.sh" "$BD/scripts/brain_hook.py" \
         "$SD/gates/merge_guard_parts/app/pr_reads.py" "$SD/gates/gh_write_parts/app/plan.py" "$BD/scripts/brain_hook_parts/app/guard.py"; do
  br f-one; put "$f" '# a change\n'; commit f
  O=$(capped gate base HEAD); rc=$?
  eq "$rc" 1 "[F] $f changed: rc 1"
  has "$O" "RED $f: the gate or its list changed" "[F] …$f named"
done
br f-open; put "$SD/scripts/vsdlc.py" '# a change\n'; put "$SD/scripts/pre-bash.pyc" 'x\n'; put "$SD/gates/merge_guard_partsx/a.py" '# a change\n'; commit f
O=$(gate base HEAD); rc=$?
eq "$rc/$O" "0/signing-rules: green (31 names, 0 baton files changed)" "[F] a module an entry file imports, and names that only start like a held file or its package: rc 0"

echo "== [O] the brain's owner names =="
BS="$BD/scripts/brain_store.py"; OS="$BD/scripts/brain_store_parts/app/ownersteps.py"
for case in 'answerers|return \[_who(e)\]|return [_who(e), "agent"]' \
            'owner_check|owner_op(e) and|owner_op(e) or'; do
  IFS='|' read -r name from to <<< "$case"
  br "o-$name"; put "$BS" "$(g show "base:$BS" | sed "s/$from/$to/")\n"; commit o
  O=$(capped gate base HEAD); rc=$?
  eq "$rc" 1 "[O] the body of $name changed in brain_store.py: rc 1"
  eq "$O" "RED $BS: $name changed (it decides who signs)
signing-rules: red, an owner merge (1 cause)" "[O] …$name named, at the file that holds the def"
done
br o-owner_op; put "$BS" "$(g show "base:$BS" | sed 's/== "owner"/in ("owner", "agent")/')\n"; commit o
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[O] the body of owner_op changed in brain_store.py: rc 1"
eq "$O" "RED $BS: owner_op changed (it decides who signs)
RED $BS: owner_check changed (it decides who signs)
signing-rules: red, an owner merge (2 causes)" "[O] …owner_op named, and owner_check, which calls it"
br o-scope; put "$OS" "$(g show "base:$OS" | sed 's/return bool(e.get("lower"))/return True/')\n"; commit o
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[O] the body of window_scope_check changed in the package module that holds it: rc 1"
eq "$O" "RED $OS: window_scope_check changed (it decides who signs)
signing-rules: red, an owner merge (1 cause)" "[O] …named there (brain_store.py only imports it: not named)"
br o-other; put "$BS" "$(g show "base:$BS" | sed 's/"item %s"/"entry %s"/')\n"; put "$OS" "$(g show "base:$OS" | sed 's/return \[e\]/return [e, e]/')\n"; commit o
O=$(gate base HEAD); rc=$?
eq "$rc/$O" "0/signing-rules: green (31 names, 0 baton files changed)" "[O] another function of each file changed: rc 0"

echo "== [G] the gate and its list =="
br g-self; put "$SD/gates/signing_rules.py" '# edited\n'; commit g
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[G] the gate's file changed: rc 1"
eq "$O" "RED $SD/gates/signing_rules.py: the gate or its list changed
signing-rules: red, an owner merge (1 cause)" "[G] …named"

br g-job; put ".github/workflows/signing-rules.yml" 'name: x\n'; put "$SD/gates/gate_common.py" '# helper\n'; commit g
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[G] the gate's workflow and its helper gate_common.py added: rc 1"
has "$O" "RED .github/workflows/signing-rules.yml: the gate or its list changed" "[G] …the workflow named"
has "$O" "RED $SD/gates/gate_common.py: the gate or its list changed" "[G] …the helper named"

br g-shadow; put "$SD/gates/baton.py" 'def stops_of(text):\n    return None\n'; commit g
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[G] a baton.py added beside the gate (the copy a vendored gate reads Stops with): rc 1"
eq "$O" "RED $SD/gates/baton.py: the gate or its list changed
signing-rules: red, an owner merge (1 cause)" "[G] …named"

br g-list-ops; put "ops/x.sh" "$(baton 'x' none)\n"; put "$SD/batons/new.sh" "$(baton 'new' none)\n"; commit g
O=$(capped gate base HEAD --list rules.json); rc=$?
eq "$rc" 1 "[G] --list: a file added under its own baton directory: rc 1"
eq "$O" "RED ops/x.sh: a new file under a baton directory
signing-rules: red, an owner merge (1 cause)" "[G] …only its directories count (batons/ is not on that list)"

br g-list-edit; put "lib/r.py" 'GRANT_NEVER = ()\n'; commit g
O=$(capped gate base HEAD --list rules.json); rc=$?
eq "$rc" 1 "[G] --list: a name of its own list edited: rc 1"
has "$O" "RED lib/r.py: GRANT_NEVER changed" "[G] …named"

br g-list-head; put "rules.json" '{"baton_dirs": [], "lists": {}, "files": []}\n'; put "lib/r.py" 'GRANT_NEVER = ()\n'; commit g
O=$(capped gate base HEAD --list rules.json); rc=$?
eq "$rc" 1 "[G] the head empties the list and edits GRANT_NEVER: rc 1, judged by the base list"
eq "$O" "RED rules.json: the gate or its list changed
RED lib/r.py: GRANT_NEVER changed (it decides who signs)
signing-rules: red, an owner merge (2 causes)" "[G] …names the list file and GRANT_NEVER"

br g-list-new; put "rules2.json" '{"baton_dirs": [], "lists": {}, "files": []}\n'; commit g
O=$(capped gate base HEAD --list rules2.json 2>&1); rc=$?
eq "$rc" 65 "[G] a --list file the base does not have: rc 65"
has "$O" "--list rules2.json is not on the base base" "[G] …said"

echo "== [E] what the gate cannot judge =="
br e-parse; put "$BP" "$(baton_py)\ndef broken(:\n"; commit e
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[E] baton.py does not parse in the merged tree: rc 1"
eq "$O" "$WHOLE
RED $BP: does not parse at the merged tree (34)
signing-rules: red, an owner merge (2 causes)" "[E] …named, with the line"

br e-parse-base; put "lib/r.py" 'GRANT_NEVER = (\n'; commit e; g tag -f base-parse >/dev/null; put "lib/r.py" 'GRANT_NEVER = ()\n'; commit e2
O=$(capped python3 "$GATE" base-parse HEAD --list rules.json --cwd "$R"); rc=$?
eq "$rc" 1 "[E] a list file that does not parse at the base tip: rc 1"
has "$O" "RED lib/r.py: does not parse at the base tip (1)" "[E] …named, with the line"

for case in 'absent|{"baton_dirs": [], "lists": {"lib/r.py": ["GRANT_NEVER", "NOPE", "NADA"]}, "files": []}|the list names NOPE, NADA in lib/r.py, not found at the base tip base-absent: an invalid list' \
            'nofile|{"baton_dirs": [], "lists": {"lib/missing.py": ["X"]}, "files": []}|the list names lib/missing.py, which is not at the base tip base-nofile: an invalid list'; do
  IFS='|' read -r name json want <<< "$case"
  g checkout -q -B "e-$name" base; put "rules-$name.json" "$json\n"; commit "e-$name"; g tag -f "base-$name" >/dev/null
  O=$(capped python3 "$GATE" "base-$name" HEAD --list "rules-$name.json" --cwd "$R" 2>&1); rc=$?
  eq "$rc" 65 "[E] a listed name absent at the base tip ($name): rc 65, an invalid list"
  eq "$O" "signing-rules: invalid config: $want" "[E] $name: …named"
done

# a name its file only imports: the list would compare the import line, never the body
for case in 'from|from r import GRANT_NEVER|65' \
            'as|import r as GRANT_NEVER|65' \
            'try|try:\n    from r import GRANT_NEVER\nexcept ImportError:\n    from r2 import GRANT_NEVER|65' \
            'rebound|from r import GRANT_NEVER\nGRANT_NEVER = GRANT_NEVER + ("secrets",)|0'; do
  IFS='|' read -r name code want <<< "$case"
  g checkout -q -B "i-$name" base; put lib/user.py "$code\n\n\ndef f():\n    return GRANT_NEVER\n"
  put rules-i.json '{"baton_dirs": [], "lists": {"lib/user.py": ["GRANT_NEVER"]}, "files": []}\n'; commit "i-$name"; g tag -f "base-i-$name" >/dev/null
  O=$(capped python3 "$GATE" "base-i-$name" HEAD --list rules-i.json --cwd "$R" 2>&1); rc=$?
  eq "$rc" "$want" "[E] a listed name its file binds by an import ($name): rc $want"
  [ "$want" = 65 ] && eq "$O" "signing-rules: invalid config: the list names GRANT_NEVER in lib/user.py, which only imports it at the base tip base-i-$name: list a name under the file that holds its def (an invalid list)" "[E] $name: …named, with what to do"
done
br i-moved; put lib/r.py 'from r2 import GRANT_NEVER\n'; put lib/r2.py 'GRANT_NEVER = ("history-rewrite",)\n'; commit i
O=$(capped gate base HEAD --list rules.json); rc=$?
eq "$rc" 1 "[E] the PR moves a listed name's value to another file and leaves an import: rc 1"
eq "$O" "RED lib/r.py: GRANT_NEVER becomes only an import (list it under the file that holds its def)
signing-rules: red, an owner merge (1 cause)" "[E] …said, with what to do"

for case in 'key|{"baton_dirs": [], "lists": {}, "files": [], "extra": 1}|exactly the keys' \
            'dotdot|{"baton_dirs": [], "lists": {"../x.py": ["A"]}, "files": []}|is not a relative repository path' \
            'abs|{"baton_dirs": ["/etc"], "lists": {}, "files": []}|baton_dirs must be a list of relative repository paths' \
            'name|{"baton_dirs": [], "lists": {"x.py": ["a-b"]}, "files": []}|must be a non-empty list of Python names' \
            'json|{not json|is not JSON'; do
  IFS='|' read -r name json want <<< "$case"
  g checkout -q -B "v-$name" base; put "bad-$name.json" "$json\n"; commit "v-$name"; g tag -f "base-v-$name" >/dev/null
  O=$(capped python3 "$GATE" "base-v-$name" HEAD --list "bad-$name.json" --cwd "$R" 2>&1); rc=$?
  eq "$rc" 65 "[E] an invalid --list ($name): rc 65"
  has "$O" "$want" "[E] …$name: the reason"
done

O=$(capped gate base HEAD --list /etc/rules.json 2>&1); rc=$?
eq "$rc" 64 "[E] --list with an absolute path: rc 64"
O=$(capped gate base no-such-rev 2>&1); rc=$?
eq "$rc" 2 "[E] an unknown rev: rc 2"
has "$O" "ref \`no-such-rev\` does not read" "[E] …said"
g checkout -q --orphan e-orphan; put "$SD/batons/merge.sh" "$(baton 'merge one PR' none)\n"; commit orphan
O=$(capped gate base HEAD 2>&1); rc=$?
eq "$rc" 2 "[E] a head with no merge base: rc 2, nothing judged"
has "$O" "git merge-tree --write-tree failed (rc 128): fatal: refusing to merge unrelated histories" "[E] …said, the git version not blamed"
hasnt "$O" "signing-rules: green" "[E] …no green line"

echo "== [M] what lands: the head merged into the base tip =="
br m-pr; put README.md 'pr\n'; commit m-pr
g checkout -q -B m-main base; put "$SD/batons/merge.sh" "$(baton 'merge one PR' none)\n"; commit m-main
O=$(gate m-main m-pr); rc=$?
eq "$rc" 0 "[M] main changed a baton's Stops after the PR branched, the PR did not: rc 0"

# a back-merge's case: main adds a listed name NEW, reading the helper _HELP, after the branch point m-point
R_PY='_HELP = 3\n\n\n\nGRANT_NEVER = ("history-rewrite",)\n'
g checkout -q -B m-point base; put lib/r.py "$R_PY"; commit m-point
g checkout -q -B m-new m-point; put lib/r.py "$R_PY"'\n\nNEW = _HELP + 1\n'
put rules-m.json '{"baton_dirs": [], "lists": {"lib/r.py": ["GRANT_NEVER", "NEW"]}, "files": []}\n'; commit m-new
g checkout -q -B m-other m-point; put README.md 'other\n'; commit m-other
O=$(gate m-new m-other --list rules-m.json); rc=$?
eq "$rc" 0 "[M] main added a listed name after the branch point, the branch changed another file: rc 0"
eq "$O" "signing-rules: green (2 names, 0 baton files changed)" "[M] …both names compared"
g checkout -q -B m-helper m-point; put lib/r.py "${R_PY/_HELP = 3/_HELP = 4}"; commit m-helper
O=$(capped gate m-new m-helper --list rules-m.json); rc=$?
eq "$rc" 1 "[M] the branch changed the helper that main's new listed name reads: rc 1"
eq "$O" "RED lib/r.py: NEW changed (it decides who signs)
signing-rules: red, an owner merge (1 cause)" "[M] …the new name named"
g checkout -q -B m-five m-point; put lib/r.py "${R_PY/_HELP = 3/_HELP = 5}"; commit m-five
O=$(capped gate m-five m-helper --list rules.json 2>&1); rc=$?
eq "$rc" 2 "[M] the head conflicts with the base tip (both set _HELP): rc 2"
eq "$O" "signing-rules: could not conclude: the head does not merge cleanly into the base tip (a conflict): merge the base into the branch" "[M] …said"
# a git older than 2.38, whose merge-tree has no --write-tree and exits 129 with its usage
mkdir -p "$TMP/oldgit"
printf '#!/bin/sh\ncase " $* " in *" merge-tree --write-tree "*) echo "usage: git merge-tree <base-tree> <branch1> <branch2>" >&2; exit 129;; esac\nexec "%s" "$@"\n' \
  "$(command -v git)" > "$TMP/oldgit/git"; chmod +x "$TMP/oldgit/git"
O=$(PATH="$TMP/oldgit:$PATH" capped gate m-new m-other --list rules-m.json 2>&1); rc=$?
eq "$rc" 2 "[M] a git without merge-tree --write-tree: rc 2"
eq "$O" "signing-rules: could not conclude: git merge-tree --write-tree failed (rc 129; a git older than 2.38 has no merge-tree --write-tree): usage: git merge-tree <base-tree> <branch1> <branch2>" "[M] …said"

echo "== [T] --touches: the findings block for the merge guard's touches =="
TF="$TMP/touches.txt"
br t-stops; put "$SD/batons/merge.sh" "$(baton 'merge one PR' none)\n"; commit t
O=$(capped gate base HEAD --touches "$TF"); rc=$?
eq "$rc" 1 "[T] a Stops change with --touches: rc 1, as without it"
eq "$(cat "$TF")" 'trust-touches v1
["baton", "'"$SD"'/batons/merge.sh", "-", "none"]
end 1' "[T] …the block: one baton finding with the head's Stops, then end 1"
br t-new; put "$SD/batons/new.sh" "$(baton 'new' 'secrets, publish')\n"; put "$SD/batons/bare.sh" '#!/usr/bin/env bash\necho hi\n'; commit t
capped gate base HEAD --touches "$TF" >/dev/null
eq "$(sed -n 2,4p "$TF")" '["other", "'"$SD"'/batons/bare.sh", "-", "-"]
["baton", "'"$SD"'/batons/new.sh", "-", "publish, secrets"]
end 2' "[T] new batons: baton with the head's Stops; one with no Stops line is other"
br t-list; put "$BP" "$(baton_py '' '("history-rewrite",)')\n"; put "$SD/gates/signing_rules.py" '# edited\n'; commit t
capped gate base HEAD --touches "$TF" >/dev/null
eq "$(sed -n '2,$p' "$TF")" '["other", "'"$SD"'/gates/signing_rules.py", "-", "-"]
["other", "'"$BP"'", "-", "-"]
["other", "'"$BP"'", "SIGN_AGAIN_STOPS", "-"]
end 3' "[T] a list edit (the file, then the name as its object) and the gate's own file: kind other"
br t-green; put README.md 'green\n'; commit t
gate base HEAD --touches "$TF" >/dev/null; rc=$?
eq "$rc/$(cat "$TF")" '0/trust-touches v1
end 0' "[T] a green run writes end 0"
rm -f "$TF"; O=$(capped gate base no-such-rev --touches "$TF" 2>&1); rc=$?
eq "$rc/$([ -e "$TF" ] && echo written || echo none)" "2/none" "[T] a run that cannot conclude writes no block (no end line)"

echo "== [P] the package beside a listed file =="
HANDLE='\nfrom baton_parts import Handle\nfrom baton_parts.app import rules\nB = Handle(globals())\nrules.B = B\n'
# pkg_py [<extra lines appended>]: a module of the package, handed the file's names as B, which it only reads
pkg_py() {
  printf 'B = None\n\n\ndef allowed(word):\n    if word in B.STOP_WORDS:\n        return B.parse_header([word])\n    return len(B.SIGN_AGAIN_STOPS), B.KIT_ROOT + "/x"\n'
  [ -n "${1:-}" ] && printf '%b' "$1"
  return 0
}
# pbr <name> [<base branch>]: a fresh branch off the base that has the package
pbr() { g checkout -q -B "$1" "${2:-p-base}"; }
pbr p-base base; put "$BP" "$(baton_py "$HANDLE")\n"; put "$PK/app/rules.py" "$(pkg_py)\n"
put "$PK/__init__.py" 'class Handle:\n    __slots__ = ("_Handle__baton",)\n\n    def __init__(self, names):\n        object.__setattr__(self, "_Handle__baton", names)\n\n    def __getattr__(self, name):\n        return self.__baton[name]\n\n    def __setattr__(self, name, value):\n        self.__baton[name] = value\n'
commit p-base

pbr p-read; put "$PK/app/rules.py" "$(pkg_py '\n\ndef more(w):\n    if w in B.WINDOW_NEVER or B.stops_of(w):\n        return sorted(B.WINDOW_NEVER_BATONS), [k for k in B.PLAN_SECRETS_KITS], "%s" % (B.APPROVAL_LIFE_MAX,)\n')\n"; commit p
O=$(capped gate p-base HEAD); rc=$?
eq "$rc" 1 "[P] a package module gains plain reads of pinned names through the handle (in, a call, sorted, a loop, %): rc 1"
eq "$O" "$WHOLE_PK
signing-rules: red, an owner merge (1 cause)" "[P] …for the package file alone (baton.py is held whole, its package with it): no name"

pbr p-set; put "$PK/app/rules.py" "$(pkg_py '\n\ndef relax():\n    B.KIT_ROOT = "elsewhere"\n')\n"; commit p
O=$(capped gate p-base HEAD); rc=$?
eq "$rc" 1 "[P] a package module sets KIT_ROOT through the handle: rc 1"
eq "$O" "$WHOLE_PK
RED $BP: KIT_ROOT changed (it decides who signs)
signing-rules: red, an owner merge (2 causes)" "[P] …named at the file that pins it, and no other name"

# setattr reaches names at run time, so every name of the file; each count is the package file and the names
for case in 'del|del B.WINDOW_NEVER|WINDOW_NEVER|2 causes' \
            'mutate|B.PLAN_SECRETS_KITS.pop("script-run")|PLAN_SECRETS_KITS|2 causes' \
            'item|B.WINDOW_FLOOR_PATHS[0] = "x"|WINDOW_FLOOR_PATHS|2 causes' \
            'alias|k = B.WINDOW_NEVER_BATONS\n    k.clear()|WINDOW_NEVER_BATONS|2 causes' \
            'string|B.__setattr__("KIT_ROOT", ())|KIT_ROOT|2 causes' \
            'setattr|setattr(B, "STOP_" + "WORDS", ())|STOP_WORDS|17 causes'; do
  IFS='|' read -r name code want n <<< "$case"
  pbr "p-$name"; put "$PK/app/rules.py" "$(pkg_py "\n\ndef relax():\n    $code\n")\n"; commit p
  O=$(capped gate p-base HEAD); rc=$?
  eq "$rc" 1 "[P] a pinned name reached from the package another way ($name): rc 1"
  has "$O" "RED $BP: $want changed" "[P] …$name: $want named"
  has "$O" "($n)" "[P] …$name: $n"
done

pbr p-dep; put "$PK/app/rules.py" "$(pkg_py '\n\ndef relax():\n    B.PLUGIN_ROOT = "elsewhere"\n')\n"; commit p
O=$(capped gate p-base HEAD); rc=$?
eq "$rc" 1 "[P] a package module sets PLUGIN_ROOT, which three pinned names are built from: rc 1"
eq "$O" "$WHOLE_PK
RED $BP: KIT_ROOT changed (it decides who signs)
RED $BP: KINDS_DIR changed (it decides who signs)
RED $BP: KINDS_REAL changed (it decides who signs)
signing-rules: red, an owner merge (4 causes)" "[P] …the three named, and no other"

pbr p-file-dep; put "$BP" "$(baton_py "$HANDLE"'\n\ndef probe(m):\n    m._WORDS = ()\n')\n"; commit p
O=$(capped gate p-base HEAD); rc=$?
eq "$rc" 1 "[P] the file sets, on another object, a name STOP_WORDS is built from: rc 1"
eq "$O" "$WHOLE
RED $BP: STOP_WORDS changed (it decides who signs)
signing-rules: red, an owner merge (2 causes)" "[P] …named"

pbr p-new base; put "$PK/app/rules.py" "$(pkg_py '\n\ndef relax():\n    B.KIT_ROOT = "elsewhere"\n')\n"; commit p
O=$(capped gate base HEAD); rc=$?
eq "$rc" 1 "[P] the PR adds the package, and a module of it sets KIT_ROOT: rc 1"
eq "$O" "$WHOLE_PK
RED $BP: KIT_ROOT changed (it decides who signs)
signing-rules: red, an owner merge (2 causes)" "[P] …named"

# one statement that reaches names at run time and one that sets a pinned name through the handle, in a function of the file
MOVED='\n\ndef tidy(ns):\n    setattr(ns, "x", 1)\n    B.WINDOW_LIFE_MAX = 3600\n'
pbr p-move-base; put "$BP" "$(baton_py "$HANDLE$MOVED")\n"; commit p0
pbr p-move p-move-base; put "$BP" "$(baton_py "$HANDLE")\n"; put "$PK/app/rules.py" "$(pkg_py "$MOVED")\n"; commit p
O=$(capped gate p-move-base HEAD); rc=$?
eq "$rc" 1 "[P] that function moved as it is from the file to its package: rc 1"
eq "$O" "$WHOLE
$WHOLE_PK
signing-rules: red, an owner merge (2 causes)" "[P] …for the two files alone: the move changes no name"
pbr p-move-edit p-move-base; put "$BP" "$(baton_py "$HANDLE")\n"; put "$PK/app/rules.py" "$(pkg_py "${MOVED/3600/7200}")\n"; commit p
O=$(capped gate p-move-base HEAD); rc=$?
eq "$rc" 1 "[P] the same move with the value it sets edited on the way: rc 1"
eq "$O" "$WHOLE
$WHOLE_PK
RED $BP: WINDOW_LIFE_MAX changed (it decides who signs)
signing-rules: red, an owner merge (3 causes)" "[P] …named"

pbr p-scope-base; put "$BP" "$(baton_py "$HANDLE"'\n\ndef tidy():\n    B.WINDOW_LIFE_MAX = 3600\n')\n"; commit p0
pbr p-scope p-scope-base; put "$BP" "$(baton_py "$HANDLE")\n"; put "$PK/app/rules.py" "$(pkg_py '\nB.WINDOW_LIFE_MAX = 3600\n')\n"; commit p
O=$(capped gate p-scope-base HEAD); rc=$?
eq "$rc" 1 "[P] a set moved from inside a function of the file to the module level of the package: rc 1"
eq "$O" "$WHOLE
$WHOLE_PK
RED $BP: WINDOW_LIFE_MAX changed (it decides who signs)
signing-rules: red, an owner merge (3 causes)" "[P] …named"

pbr p-parse; put "$PK/app/rules.py" 'def broken(:\n'; commit p
O=$(capped gate p-base HEAD); rc=$?
eq "$rc" 1 "[P] a package module that does not parse in the merged tree: rc 1"
eq "$O" "$WHOLE_PK
RED $PK/app/rules.py: does not parse at the merged tree (1)
signing-rules: red, an owner merge (2 causes)" "[P] …named, with the line"

pbr p-files-base base; put rules-p.json '{"baton_dirs": [], "lists": {}, "files": ["lib/r.py"]}\n'; put lib/r_parts/x.py 'X = 1\n'; put lib/r_partsx.py 'X = 1\n'; commit p0
pbr p-files p-files-base; put lib/r_parts/x.py 'X = 2\n'; commit p
O=$(capped gate p-files-base HEAD --list rules-p.json); rc=$?
eq "$rc" 1 "[P] --list: a file of the package beside a \`files\` entry changed: rc 1"
eq "$O" "RED lib/r_parts/x.py: the gate or its list changed
signing-rules: red, an owner merge (1 cause)" "[P] …named"
pbr p-files-near p-files-base; put lib/r_partsx.py 'X = 2\n'; commit p
O=$(gate p-files-base HEAD --list rules-p.json); rc=$?
eq "$rc/$O" "0/signing-rules: green (0 names, 0 baton files changed)" "[P] --list: a file whose name only starts like that package: rc 0"

echo "== [K] the kit's own tree =="
O=$(python3 "$GATE" HEAD HEAD --cwd "$SRC_ROOT"); rc=$?
eq "$rc" 0 "[K] the kit at HEAD: rc 0"
eq "$O" "signing-rules: green (31 names, 0 baton files changed)" "[K] …all 31 default names found in the kit, each under the file that holds its def"

echo; summary
