#!/bin/bash
# =============================================================================
# BatonRun: focus charters were removed (baton.py sign --by owner --charter, log --grants, grant revoke)
# =============================================================================
# Run: bash tests/test-baton-charter.sh
#
# The owner's focus charter is gone: a plan approval does its work. What stays is what an older kit left on a machine.
#   [charter-sign-refused]  sign --by owner --charter, in any spelling: rc 64, one line saying charters were removed, no record, no
#                           `grant signed` line; the guard opens no owner dialog for it
#   [charter-leftover]      a charter record an older kit signed (its file and its `grant signed` line, a day ahead): log --grants
#                           and log --digest --plan say it is never in force because charters were removed; an approval reader
#                           finds nothing
#   [charter-revoke]        grant revoke <id> of that record still writes the revoke line and file (a passphrase holder left from
#                           before reads them); grant revoke --focus <P>, which an older brain runs when a focus closes: rc 0,
#                           nothing to revoke, nothing written
#   [charter-used-counts]   a row an older kit merged under a charter (a `touches used` line signed charter:<id>) counts as used
# No network, nothing outside the scratch tree.
# =============================================================================
set -uo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SRC_ROOT=$(CDPATH= cd -- "$HERE/.." && pwd)
# shellcheck source=fixtures/lib.sh
. "$HERE/fixtures/lib.sh"
# shellcheck source=fixtures/baton-owner.sh
. "$HERE/fixtures/baton-owner.sh"

PLUGIN="$SRC_ROOT/plugins/vibemaestro-sdlc"
TMP=$(mktemp -d); TMP=$(cd "$TMP" && pwd -P)
trap 'chmod -R u+w "$TMP" 2>/dev/null; rm -rf "$TMP"' EXIT
clean_env "$TMP"
# shellcheck source=fixtures/ports.sh
. "$HERE/fixtures/ports.sh"
export PYTHONDONTWRITEBYTECODE=1
H0=$(tree_hash "$SRC_ROOT")

# the copy in a plugin cache whose registry names a brain beside it, a fake that shows P8 live with its done when: on a kit that
# still signed charters, the guard asked the owner for this focus
C="$TMP/claude"; S="$C/plugins/cache/vibemaestro/vibemaestro-sdlc/1.0.0"; FB="$TMP/fakebrain"
mkdir -p "$(dirname "$S")" "$FB/scripts"; mk_plugin_copy "$S"
printf 'import json\nprint(json.dumps({"id": "P8", "kind": "focus", "status": "live", "text": "t", "goal": "G1", "done": "d"}))\n' > "$FB/scripts/brain.py"
python3 -c 'import json, sys
e = lambda p: [{"scope": "user", "installPath": p, "version": "1.0.0", "lastUpdated": "2026-11-09T00:00:00.000Z"}]
json.dump({"version": 2, "plugins": {"vibemaestro-sdlc@vibemaestro": e(sys.argv[2]), "vibemaestro-brain@vibemaestro": e(sys.argv[3])}},
          open(sys.argv[1], "w"))' "$C/plugins/installed_plugins.json" "$S" "$FB"
BT_OUT="$TMP/bt.out"; ST=""; W=""; GID=""; SID=s-owner
# bt <dir> <baton args...> — rc of the copy's baton from <dir> as session SID; output in $BT_OUT. No guard.
bt() {
  local d=$1; shift
  ( cd "$d" && cenv XDG_STATE_HOME="$ST" CLAUDE_CODE_SESSION_ID="$SID" python3 "$S/scripts/baton.py" "$@" ) > "$BT_OUT" 2>&1; echo $?
}
out() { cat "$BT_OUT"; }
bdir() { printf '%s' "$ST/vibemaestro/baton"; }
logn() { cat "$(bdir)/log.tsv" 2>/dev/null | grep -c .; }
grants_n() { find "$(bdir)/grants" -maxdepth 1 -name '*.json' 2>/dev/null | grep -c .; }
glist() { bt "$W" log --grants >/dev/null; out; }
setup() { ST="$(fresh)/state"; W=$(fresh); git_ init -q -b main "$W"; W=$(cd "$W" && pwd -P); GID=""; }
# leftover — the charter an older kit left (charter_left), signed from W into the state; its id in GID
leftover() {
  GID=$(charter_left "$S" "$ST" "$W")
  [ "$GID" = c0ffee00c0ffee00 ] || bad "[charter] fixture: the leftover charter was not written"
}
# ask <command> — the guard on <command> from W as session SID, as Claude Code runs it: the decision
ask() {
  python3 -c 'import json, sys
print(json.dumps({"session_id": sys.argv[1], "permission_mode": "default", "cwd": sys.argv[2], "hook_event_name": "PreToolUse",
                  "tool_name": "Bash", "tool_input": {"command": sys.argv[3]}}))' "$SID" "$W" "$1" \
    | ( cd "$W" && cenv XDG_STATE_HOME="$ST" python3 "$S/scripts/baton-guard.py" ) 2>/dev/null | python3 -c 'import json, sys
t = sys.stdin.read().strip()
print(json.loads(t)["hookSpecificOutput"].get("permissionDecision", "none") if t else "none")'
}
asked_n() { find "$(bdir)/asked" -name '*.json' 2>/dev/null | grep -c .; }
GONE="charters were removed"

fam_sign() {  # [charter-sign-refused] every spelling refused, nothing written, no dialog
  local T=charter-sign-refused a
  setup
  python3 -c 'import json, sys, time
json.dump({"focus": "P8", "repos": ["acme/app"], "kinds": ["workflow"], "max_stops": [],
           "expires": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 86400))}, open(sys.argv[1], "w"))' "$W/c.json"   # valid on a kit that signed charters
  for a in "--by owner --charter $W/c.json" "--by owner --charter=$W/c.json" "--by owner --charter c.json" "--by owner --charter $W/c.json extra" "--by owner --charter"; do
    # shellcheck disable=SC2086
    eq "$(capped bt "$W" sign $a)" 64 "[$T] sign $a: rc 64"
    has "$(out)" "$GONE" "[$T] …says charters were removed"
  done
  has "$(out)" "sign --by owner --approve" "[$T] …and names the plan approval that does their work"
  eq "$(grants_n)/$(cat "$(bdir)/log.tsv" 2>/dev/null | grep -c '	grant	')" "0/0" "[$T] no record, no grant line"
  hasnt "$(ask "python3 $S/scripts/baton.py sign --by owner --charter $W/c.json")" "ask" "[$T] the guard opens no owner dialog"
  eq "$(asked_n)" 0 "[$T] …and writes no dialog record"
}

fam_leftover() {  # [charter-leftover] never in force, said so wherever it is read
  local T=charter-leftover
  setup; leftover
  has "$(glist)" "$GID  not in force" "[$T] log --grants: not in force"
  has "$(out)" "grant $GID is a charter: $GONE, so it is never in force" "[$T] …the line says charters were removed"
  hasnt "$(out)" "in force  charter" "[$T] …never listed as a charter in force"
  eq "$(bt "$W" log --grants --json)/$(python3 -c 'import json, sys
e = json.load(open(sys.argv[1]))["grants"][0]; print(e["id"], e["state"], e["reason"])' "$BT_OUT")" \
     "0/$GID not in force grant $GID is a charter: $GONE, so it is never in force" "[$T] log --grants --json: not in force, the line as reason"
  eq "$(bt "$W" log --digest --full --plan "$GID")" 0 "[$T] log --digest --full --plan <its id>: rc 0"
  has "$(out)" "$GONE" "[$T] …says charters were removed"
  # the record edited by hand into an approval's shape (rows and a plan), its digest computed again: an input, not a break
  (cd "$W" && cenv XDG_STATE_HOME="$ST" python3 -c 'import json, sys; sys.path.insert(0, sys.argv[1]); import baton
p = sys.argv[2]; g = json.load(open(p)); plan = {"repo": "acme/app", "path": "kb/plans/p.md", "commit": "a" * 40}
g.update(plan=[plan], rows=[{"plan": plan, "row": "A"}]); g["body_sha256"] = g["signature"]["body_sha256"] = baton.item_digest(g)
json.dump(g, open(p, "w"))' "$S/scripts" "$(bdir)/grants/$GID.json")  # not a break
  printf '%s\n' "{\"kind\": \"charter\"" > "$(bdir)/grants/0123456789abcdef.json"
  has "$(glist)" "$GID  not in force  (grant $GID is a charter: $GONE, so it is never in force)" "[$T] a charter shaped as an approval: not in force"
  has "$(out)" "0123456789abcdef  damaged" "[$T] a charter file that is not JSON: damaged, never in force"
  rm "$(bdir)/grants/0123456789abcdef.json"
  eq "$( (cd "$W" && cenv XDG_STATE_HOME="$ST" python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import baton
print(baton.load_grant(sys.argv[2])[:2][1], baton.approvals_for("acme/app", "kb/plans/p.md", "A"))' "$S/scripts" "$GID") 2>&1)" \
     "not in force ([], [])" "[$T] the record reader: not in force; an approval reader finds nothing"
}

fam_revoke() {  # [charter-revoke] revoke by id kept; --focus a no-op an older brain can run
  local T=charter-revoke n
  setup; leftover; n=$(logn)
  eq "$(bt "$W" grant revoke --focus P8)/$(out)" "0/$GONE: nothing to revoke" "[$T] grant revoke --focus P8: rc 0, nothing to revoke"
  eq "$(logn)/$(ls "$(bdir)/grants")" "$n/$GID.json" "[$T] …no log line, no revoke file"
  eq "$(capped bt "$W" grant revoke --focus 8)" 64 "[$T] grant revoke --focus with no focus id: rc 64"
  eq "$(bt "$W" grant revoke "$GID")" 0 "[$T] grant revoke <its id>: rc 0"
  eq "$(test -f "$(bdir)/grants/$GID.revoked" && echo file)/$(tail -n 1 "$(bdir)/log.tsv" | cut -f2,10,12)" \
     "file/$(printf 'grant\trevoked\t%s' "$GID")" "[$T] …the revoke file and the revoke line written"
}

fam_used() {  # [charter-used-counts] a use an older kit took under a charter is the row's
  local T=charter-used-counts
  setup; charter_left "$S" "$ST" "$W" acme/app:kb/plans/c.md#b >/dev/null
  eq "$( (cd "$W" && cenv XDG_STATE_HOME="$ST" python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import baton
print(sorted(baton.touch_uses(baton.touch_key({"repo": "acme/app", "path": "kb/plans/c.md", "commit": "a" * 40}, "B"))))' "$S/scripts") 2>&1)" \
     "[1]" "[$T] row B of an approval pinned at a commit: use 1 taken"
}

for f in fam_sign fam_leftover fam_revoke fam_used; do
  echo "-- $f"; f0=$FAIL; "$f"
  t=$(declare -f "$f" | sed -n 's/.*local T=\([a-z-]*\).*/\1/p' | head -n 1)
  [ "$FAIL" = "$f0" ] && echo "[$t] ok" || echo "[$t] FAIL"
done

echo "== nothing written outside the scratch tree =="
eq "$(tree_hash "$SRC_ROOT")" "$H0" "the repository tree is unchanged by the suite"
echo; summary
