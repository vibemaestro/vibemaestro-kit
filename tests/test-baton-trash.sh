#!/bin/bash
# =============================================================================
# BatonRun: a baton moves files to the trash instead of removing them (check's rule, baton-trash, its undo, trash list|restore, the
# owner's dialog of a removal for good, and the daily emptying: scripts/trash.py)
# =============================================================================
# Run: bash tests/test-baton-trash.sh
#
# Emptying is the one step that removes for good with nobody asked, so [empty] holds the most cases: what is not beyond doubt an
# item of the kit older than 14 days stays. HOME, the state and every trash lie in the scratch tree (one case uses /dev/shm where it
# is another mount). The inputs are made by tests/fixtures/baton_trash.py.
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
TMP=$(mktemp -d); TMP=$(cd "$TMP" && pwd -P); SHM=""
trap 'chmod -R u+w "$TMP" 2>/dev/null; rm -rf "$TMP"; [ -z "$SHM" ] || rm -rf "$SHM"' EXIT
clean_env "$TMP"
export PYTHONDONTWRITEBYTECODE=1
H0=$(tree_hash "$SRC_ROOT")
FX="$HERE/fixtures/baton_trash.py"
REAL="$TMP/real"; mk_plugin_copy "$REAL"
BT_OUT="$TMP/bt.out"; BT_ENV=(); OWNER_SID=s-owner; DAY=86400

# setup — a fresh home (its trash TR), state (mode auto) and folder W holding old/ (a file, a folder, a link out of it)
setup() {
  W=$(fresh); export HOME="$W/home"; ST="$W/state"; TR="$HOME/.local/share/Trash"; SD="$ST/vibemaestro/baton"; mkdir -p "$HOME" "$W/old/sub"
  [ "$(uname -s)" = Linux ] || TR="$SD/trash"
  echo "a private line" > "$W/old/f"; echo b > "$W/old/sub/g"; echo out > "$W/outside"; ln -s "$W/outside" "$W/old/link"
  baton_set_mode "$ST" auto
}
bt() { ( cd "$W" && cenv XDG_STATE_HOME="$ST" CLAUDE_CODE_SESSION_ID="$OWNER_SID" python3 "$REAL/scripts/baton.py" "$@" ) > "$BT_OUT" 2>&1; echo $?; }
out() { cat "$BT_OUT"; }
make() { python3 "$FX" make "$REAL" "$@"; }             # make <out> <Stops> <act> [<undo> [<top>]]
runlog() { cat "$SD"/runs/*"$1"*.log; }
# tr_ <mode> <words...> — the trash program itself as the runner calls it, in run $RUNID: its rc
RUNID=run-1
tr_() { cenv python3 -I -B "$REAL/scripts/trash.py" --state "$SD" --run "$RUNID" "$@" > "$BT_OUT" 2>&1; echo $?; }
ids() { ls "$SD/trash-records" 2>/dev/null | sed 's/\.json$//'; }
rec() { printf '%s' "$SD/trash-records/$1.json"; }
mode_of() { python3 -c 'import os,stat,sys; print(oct(stat.S_IMODE(os.stat(sys.argv[1]).st_mode))[2:])' "$1"; }
tree() { ( cd "$1" && find . | LC_ALL=C sort | tr '\n' ' '; cat f sub/g; readlink link ) 2>&1; }
OLD_TREE=$'. ./f ./link ./sub ./sub/g a private line\nb\n'
# lines <command...> — each `ok|bad <label>` line of the fixture as one check
lines() {
  local l n=0
  while IFS= read -r l; do
    case "$l" in "ok "*) ok "${l#ok }"; n=$((n+1));; "bad "*) bad "${l#bad }"; n=$((n+1));; esac
  done < <("$@" 2>&1)
  [ "$n" -gt 0 ] && ok "instrument: $n cases ran" || bad "instrument: no case ran"
}

echo "== what check refuses, and lets through =="
setup
lines python3 "$FX" table "$REAL"

echo "== a baton moves a path to the trash =="
setup
make "$W/rm.sh" none 'write "delete $P_DIR" rm -rf -- "$P_DIR"'
eq "$(bt go rm.sh "dir=$W/old")" 1 "[go] mode auto, Stops: none, rm -rf of a folder outside a repository: stopped at check, rc 1"
eq "$(tree "$W/old")" "$OLD_TREE$W/outside" "[go] …the folder is untouched"
make "$W/t.sh" none 'write "trash $P_DIR" baton-trash "$P_DIR"' 'write "put back $P_DIR" baton-trash --undo "$P_DIR"'
mkdir -p "$TR/files" "$TR/info"; chmod 755 "$TR"         # as some desktops make it
eq "$(bt go t.sh "dir=$W/old")" 0 "[go] the same folder with baton-trash: rc 0, no question"
eq "$(mode_of "$TR")/$(runlog -t- | grep -c "closed the trash $TR to other users: its mode is 700 now")" "700/1" "[go] …a trash others could read is closed first, and the run log says so once"
hasnt "$(out)" " GB " "[go] …a small one: the result line names no size"
[ ! -e "$W/old" ] && ok "[go] …it is no longer there" || bad "[go] …it is no longer there"
eq "$(tree "$TR/files/old")" "$OLD_TREE$W/outside" "[go] …it lies whole in the system's trash, its link still a link"
eq "$(cat "$W/outside")" out "[go] …and what the link points to is untouched"
eq "$(sed -n 1,2p "$TR/info/old.trashinfo")" "[Trash Info]
Path=$W/old" "[go] …with the side file a file manager reads"
ID=$(ids)
has "$(runlog -t-)" "moved $W/old to the trash" "[go] the run log says what was moved"
has "$(runlog -t-)" "trash restore $ID" "[go] …and the command that puts it back"
hasnt "$(cat "$SD"/runs/*.log "$SD/log.tsv")" "a private line" "[go] …and prints nothing of the content"
eq "$(find "$SD" -maxdepth 1 -name 'baton-*' | wc -l | tr -d ' ')" 0 "[go] …the run leaves no folder of its own behind"
eq "$(bt trash list)" 0 "[list] rc 0"
has "$(out)" "$ID  " "[list] …names the item by its id"; has "$(out)" "  $W/old  removed after " "[list] …its old path and when it goes"
has "$(out)" "1 item(s), " "[list] …and the total"; hasnt "$(out)" "a private line" "[list] …no content"
mkdir "$W/old"; echo new > "$W/old/n"
eq "$(bt trash restore "$ID")" 3 "[restore] something new at the old place: rc 3"
eq "$(cat "$W/old/n")/$(ids)" "new/$ID" "[restore] …the new folder and the item both stay"
mv "$W/old" "$W/newer"
eq "$(bt trash restore "$ID")" 0 "[restore] the place is free again: rc 0"
eq "$(tree "$W/old")" "$OLD_TREE$W/outside" "[restore] …the folder is back whole"
eq "$(ids)$(ls -A "$TR/files" "$TR/info" | grep -v ':$')" "" "[restore] …and nothing of it is left in the trash"
eq "$(bt trash restore "$ID")" 3 "[restore] an id that is gone: rc 3"
eq "$(bt trash empty)/$(bt trash)/$(bt trash restore)" "64/64/64" "[trash] only list and restore <id> are commands: rc 64"
python3 -c 'import sys; open(sys.argv[1], "wb").truncate(1200000000)' "$W/old/big"
eq "$(bt go --reuse t.sh "dir=$W/old")" 0 "[size] a folder of 1.2 GB: rc 0"
has "$(out)" "moved 1.2 GB to the trash" "[size] …the result line says how many GB it moved"
bt trash list >/dev/null; has "$(out)" "  1.2 GB  $W/old  " "[size] …and list shows it per item"; has "$(out)" "1 item(s), 1.2 GB" "[size] …and in the total"

echo "== undo =="
setup
make "$W/f.sh" none 'write "trash $P_DIR" baton-trash "$P_DIR"
write "fail $P_DIR" false' 'write "put back $P_DIR" baton-trash --undo "$P_DIR"'
eq "$(bt go f.sh "dir=$W/old")" 4 "[undo] a later write fails: rc 4, undone"
eq "$(tree "$W/old")/$(ids)" "$OLD_TREE$W/outside/" "[undo] …the folder is back whole, the trash holds nothing"
make "$W/n.sh" none 'write "trash $P_DIR" baton-trash "$P_DIR"
write "new $P_DIR" again' 'write "put back $P_DIR" baton-trash --undo "$P_DIR"' 'again() { echo new > "$P_DIR"; false; }'
eq "$(bt go n.sh "dir=$W/old")" 5 "[undo] something new at the old place: undo fails, rc 5"
eq "$(cat "$W/old")/$(ls "$TR/files")" "new/old" "[undo] …the new file stays, and the folder waits in the trash"
mv "$W/old" "$W/newer"
make "$W/o.sh" none 'write "fail $P_DIR" false' 'write "put back $P_DIR" baton-trash --undo "$P_DIR"'
eq "$(bt go o.sh "dir=$W/old")/$(ls "$TR/files")" "5/old" "[undo] a path another run moved: not this run's to put back, rc 5, the item stays"

setup
make "$W/w.sh" none 'write "trash $P_DIR" baton-trash "$P_DIR"
write "new $P_DIR" again' 'write "clear $P_DIR" baton-trash "$P_DIR"
write "put back $P_DIR" baton-trash --undo "$P_DIR"' 'again() { echo new > "$P_DIR"; false; }'
eq "$(bt go w.sh "dir=$W/old")" 4 "[undo] an undo that first clears what the run made there: rc 4, undone"
eq "$(tree "$W/old")/$(cat "$TR/files/old.2")" "$OLD_TREE$W/outside/new" "[undo] …what was there before the run is back, not what the run made"
setup
make "$W/x.sh" none 'write "trash $P_DIR" baton-trash "$P_DIR"
write "new $P_DIR" again
write "trash $P_DIR" baton-trash "$P_DIR"
write "fail $P_DIR" false' 'write "put back $P_DIR" baton-trash --undo "$P_DIR"
write "put back $P_DIR" baton-trash --undo "$P_DIR"' 'again() { echo new > "$P_DIR"; }'
eq "$(bt go x.sh "dir=$W/old")/$(tree "$W/old")" "4/$OLD_TREE$W/outside" "[undo] one put-back for each of two moves of a path: rc 4, what was there before"
make "$W/y.sh" none 'write "trash $P_DIR" baton-trash "$P_DIR"
write "put back $P_DIR" baton-trash --undo "$P_DIR"
write "trash $P_DIR" baton-trash "$P_DIR"
write "put back $P_DIR" baton-trash --undo "$P_DIR"'
eq "$(bt go y.sh "dir=$W/old")/$(tree "$W/old")" "0/$OLD_TREE$W/outside" "[undo] moved and put back twice in one run: rc 0, it is there"
make "$W/z.sh" none 'write "trash $P_DIR" baton-trash "$P_DIR"
write "put back $P_DIR" baton-trash --undo "$P_DIR"
write "trash $P_DIR" baton-trash "$P_DIR"
write "new $P_DIR" again
write "put back $P_DIR" baton-trash --undo "$P_DIR"' 'write "none $P_DIR" true' 'again() { echo new > "$P_DIR"; }'
eq "$(bt go z.sh "dir=$W/old")/$(cat "$W/old")/$(tree "$TR/files/old")" "4/new/$OLD_TREE$W/outside" \
   "[undo] something new after an earlier put-back: the run fails and says so, both are kept"
setup; python3 -c 'import sys; open(sys.argv[1], "wb").truncate(1200000000)' "$W/old/big"
make "$W/g.sh" none 'write "trash $P_DIR" baton-trash "$P_DIR"
write "put back $P_DIR" baton-trash --undo "$P_DIR"'
eq "$(bt go g.sh "dir=$W/old")/$(grep -c GB "$BT_OUT")" "0/0" "[undo] 1.2 GB moved and put back in one run: the result line counts none of it"
setup
make "$W/t.sh" none 'write "trash $P_DIR" baton-trash "$P_DIR"'
chmod 500 "$SD"; eq "$(bt rehearse t.sh "dir=$W/old")" 0 "[undo] rehearse needs no room in the state directory: rc 0"; chmod 700 "$SD"

echo "== the place, and odd paths =="
setup
for n in 'a b' $'a\nb' 'tệp ảnh' '-rf' "$(printf 'x%.0s' $(seq 1 255))" '%41.trashinfo'; do
  echo "$n" > "$W/$n"
  eq "$(tr_ put -- "$W/$n")" 0 "[place] a name like $(printf '%q' "${n:0:24}"): moved"
  [ ! -e "$W/$n" ] && eq "$(tr_ restore "$(ids)")/$(cat "$W/$n")" "0/$n" "[place] …and put back under that very name" || bad "[place] …it is still there"
done
ln -s "$W/old" "$W/l"
eq "$(tr_ put "$W/l/")" 0 "[place] a link named with a slash at its end: rc 0"
eq "$(readlink "$TR/files/l")/$(tree "$W/old")" "$W/old/$OLD_TREE$W/outside" "[place] …the link is moved, the folder it names stays"
mkdir "$W/two"; echo 1 > "$W/f"; echo 2 > "$W/two/f"
tr_ put "$W/f" >/dev/null; tr_ put "$W/two/f" >/dev/null
eq "$(cat "$TR/files/f")/$(cat "$TR/files/f.2")" "1/2" "[place] two items of one name: both are kept"
A=$(grep -l '"path": "'"$W"'/two/f"' "$SD"/trash-records/*); tr_ restore "$(basename "$A" .json)" >/dev/null
eq "$(cat "$W/two/f")/$(cat "$TR/files/f")" "2/1" "[place] …and each comes back as itself"
echo one > "$W/r"; tr_ put "$W/r" >/dev/null; B=$(basename "$(grep -l '"path": "'"$W"'/r"' "$SD"/trash-records/*)" .json)
mv "$TR/files/r" "$TR/info/r.trashinfo" "$W/two/"        # as a file manager that emptied it
mkdir "$W/three"; echo two > "$W/three/r"; tr_ put "$W/three/r" >/dev/null; tr_ list >/dev/null
has "$(out)" "$(ls "$TR/files" | wc -l | tr -d ' ') item(s), " "[restore] a name used again: list counts that item once"
eq "$(tr_ restore "$B")/$([ -e "$W/r" ] && echo there)/$(cat "$TR/files/r")" "3//two" "[restore] …and the old id does not bring back the other item"
echo v > "$W/v"; tr_ put "$W/v" >/dev/null; B=$(basename "$(grep -l '/v"' "$SD"/trash-records/*)" .json); chmod 500 "$SD/trash-records"
eq "$(tr_ restore "$B")/$(cat "$W/v")" "0/v" "[restore] its record cannot be deleted: the file is back, and that is what it says"; chmod 700 "$SD/trash-records"
touch "$TR/files/q"; echo mine > "$W/q"; tr_ put "$W/q" >/dev/null
eq "$(cat "$TR/files/q")/$(cat "$TR/files/q.2")" "/mine" "[place] a file in the trash with no side file is not overwritten"
eq "$(tr_ put "$W/none")/$(tr_ put "$HOME")/$(tr_ put "$ST")/$(tr_ put /)/$(tr_ put "$W/old/..")" "3/3/3/3/3" \
   "[place] a missing path, the home that holds the trash, the state directory, / and ..: rc 3"
[ -d "$HOME" ] && [ -d "$SD" ] && ok "[place] …and all are still there" || bad "[place] …and all are still there"
for m in 775 777 757; do
  chmod $m "$TR"; IS=$(mode_of "$TR")                    # 775, or 2775 where new folders inherit setgid (a CI runner)
  eq "$(tr_ put "$W/old")/$(mode_of "$TR")" "3/$IS" "[place] a trash of mode $m, where other users may write: rc 3, its mode stays"
  has "$(out)" "Stops: irreversible-delete" "[place] …it says how to declare the removal instead"
  eq "$(tree "$W/old")" "$OLD_TREE$W/outside" "[place] …nothing moved, nothing removed"
done
chmod 755 "$TR"; chmod 777 "$TR/files"
eq "$(tr_ put "$W/old")/$(tree "$W/old")" "3/$OLD_TREE$W/outside" "[place] mode 755 with a files/ that others may write to: rc 3, nothing moved"
chmod 755 "$TR/files"; mkdir "$TR/files/mine"; echo keep > "$TR/files/mine/k"; chmod 644 "$TR/files/mine/k"; printf '[Trash Info]\nPath=/srv/mine\nDeletionDate=2001-01-01T00:00:00\n' > "$TR/info/mine.trashinfo"
held() { python3 "$FX" held "$TR"; }
BEFORE=$(held); has "$BEFORE" "files/mine/k" "[place] instrument: the listing sees what is there"
for m in 755 750 711; do
  chmod $m "$TR"; echo l > "$W/late$m"
  eq "$(tr_ put "$W/late$m")/$(mode_of "$TR")/$(cat "$TR/files/late$m")" "0/700/l" "[place] a trash of mode $m, where nobody else may write: closed to 700 and used"
  eq "$(grep -c "closed the trash $TR to other users" "$BT_OUT")" 1 "[place] …and it says so"
done
eq "$(held)" "$BEFORE" "[place] …what was in it is untouched"
echo l > "$W/later"; tr_ put "$W/later" >/dev/null
eq "$(grep -c "closed the trash" "$BT_OUT")" 0 "[place] …the next move has nothing to say about it"
mv "$TR" "$W/real-trash"; ln -s "$W/real-trash" "$TR"
eq "$(tr_ put "$W/old")/$(tree "$W/old")" "3/$OLD_TREE$W/outside" "[place] a trash that is a link: rc 3, nothing moved"
lines python3 "$FX" mounts "$REAL" "$(fresh)"
if [ -w /dev/shm ] && [ -k /dev/shm ] && [ "$(stat -c %d /dev/shm)" != "$(stat -c %d "$HOME")" ]; then
  setup; SHM=$(mktemp -d /dev/shm/baton-trash.XXXXXX); echo m > "$SHM/m"; HAD=$([ -e "/dev/shm/.Trash-$(id -u)" ] && echo y)
  eq "$(tr_ put "$SHM/m")" 0 "[place] a real second mount (/dev/shm): rc 0"
  has "$(out)" "/dev/shm/.Trash-$(id -u)" "[place] …into the trash at that mount's root"
  has "$(out)" "a reboot empties it before that" "[place] …and it says that place is held in memory"
  eq "$(tr_ restore "$(ids)")/$(cat "$SHM/m")" "0/m" "[place] …and it comes back"
  [ -n "$HAD" ] || { rm -f "/dev/shm/.Trash-$(id -u)/.gitignore"; rmdir "/dev/shm/.Trash-$(id -u)"/{files,info} "/dev/shm/.Trash-$(id -u)"; }
else
  echo "  skip [place] a real second mount: /dev/shm is not one here"
fi

echo "== emptying =="
# item <name> <seconds ago> — a folder of that name moved that long ago; its id in ID
item() {
  local before; before=$(ids)
  mkdir -p "$W/$1/ro"; echo x > "$W/$1/ro/x"; ln -s "$W/outside" "$W/$1/link"; ln -s "$W/old" "$W/$1/dir"
  tr_ put "$W/$1" >/dev/null; ID=$(comm -13 <(echo "$before") <(ids)); python3 "$FX" age "$(rec "$ID")" "$2"
}
info() { printf '%s' "$TR/info/$1.trashinfo"; }
setup
item due $((14 * DAY + 60)); chmod 500 "$TR/files/due/ro"; DUE=$ID
item young $((14 * DAY - 3600)); item future $((-400 * DAY))
OLDER=$((40 * DAY))
item noside $OLDER; rm "$(info noside)"
item cut $OLDER; printf '[Trash Info]\n' > "$(info cut)"
item emptied $OLDER; : > "$(info emptied)"
item otherrun $OLDER; sed 's/ run-1$/ run-2/' "$(info otherrun)" > "$W/x"; cat "$W/x" > "$(info otherrun)"
item otherdate $OLDER; sed 's/^\(X-Vibemaestro=[0-9a-f]*\) [0-9]*/\1 5/' "$(info otherdate)" > "$W/x"; cat "$W/x" > "$(info otherdate)"
item otherpath $OLDER; sed 's/^Path=.*/Path=\/srv\/x/' "$(info otherpath)" > "$W/x"; cat "$W/x" > "$(info otherpath)"
item swapped $OLDER; cat "$(info young)" > "$(info swapped)"
item another $OLDER; mv "$TR/files/another" "$W/taken-out"; mkdir -p "$TR/files/another/ro"; echo x > "$TR/files/another/ro/x"
item badrec $OLDER; BADREC=$ID; printf '{"id": ' > "$(rec "$ID")"
item norec $OLDER; rm "$(rec "$ID")"
item gone $OLDER; GONE=$ID; rm -rf "$TR/files/gone" "$(info gone)"
echo hand > "$TR/files/hand"; printf '[Trash Info]\nPath=/srv/hand\nDeletionDate=2001-01-01T00:00:00\n' > "$(info hand)"
KEPT="another badrec cut emptied future hand norec noside otherdate otherpath otherrun swapped young"
eq "$(LC_ALL=C ls "$TR/files" | tr '\n' ' ')" "another badrec cut due emptied future hand norec noside otherdate otherpath otherrun swapped young " "[empty] instrument: the items before"
eq "$(tr_ empty)" 0 "[empty] rc 0"
for n in $KEPT; do
  case $n in hand) [ "$(cat "$TR/files/hand")" = hand ];; *) [ "$(cat "$TR/files/$n/ro/x")" = x ];; esac && r=kept || r=lost
  case $n in
    another) l="another folder under the name of an item that was taken out";; young) l="an item one hour short of 14 days";; future) l="an item dated in the future";; noside) l="an item with no side file";;
    cut) l="an item whose side file is cut short";; emptied) l="an item whose side file is empty";; otherrun) l="an item whose side file names another run";;
    otherdate) l="an item whose side file gives another time";; otherpath) l="an item whose side file gives another path";;
    swapped) l="an item with another item's side file";; badrec) l="an item whose record is damaged";; norec) l="an item with no record";;
    hand) l="an old item of a file manager, not the kit's";;
  esac
  eq "$r" kept "[empty] $l is kept"
done
[ ! -e "$TR/files/due" ] && [ ! -e "$(info due)" ] && [ ! -e "$(rec "$DUE")" ] && ok "[empty] an item past 14 days is removed, its read-only folder and both records too" || bad "[empty] an item past 14 days is removed, its read-only folder and both records too"
eq "$(cat "$W/outside")/$(tree "$W/old")" "out/$OLD_TREE$W/outside" "[empty] …and what its links point to is untouched"
[ ! -e "$(rec "$GONE")" ] && ok "[empty] the record of an item a file manager took is dropped" || bad "[empty] the record of an item a file manager took is dropped"
eq "$(tr_ list)" 0 "[empty] list after it: rc 0"
eq "$(grep -c 'it or its side file is missing or changed: kept, never emptied' "$BT_OUT")" 8 "[empty] …names each of the eight it is not certain of"
has "$(out)" "$BADREC  its record cannot be read: kept, never emptied" "[empty] …and the one whose record is damaged"
eq "$(tr_ restore "$(basename "$(grep -l '/noside"' "$SD"/trash-records/*)" .json)")/$(cat "$W/noside/ro/x")" "0/x" "[empty] an item kept for its missing side file can be put back"
setup; item due $OLDER; chmod 755 "$TR"
eq "$(tr_ empty)/$([ -e "$TR/files/due" ] && echo there)" "0/" "[empty] a trash opened again for reading: an item past 14 days is removed"
for m in 775 777; do
  setup; item due $OLDER; chmod $m "$TR"
  eq "$(tr_ empty)/$(cat "$TR/files/due/ro/x")" "0/x" "[empty] a trash of mode $m, where others may write: nothing in it is removed"
done
setup; item due $OLDER; mv "$TR" "$W/real-trash"; ln -s "$W/real-trash" "$TR"
eq "$(tr_ empty)/$(cat "$W/real-trash/files/due/ro/x")" "0/x" "[empty] a trash that became a link: nothing in it is removed"
setup; item due $OLDER; mv "$TR/files" "$W/real-files"; ln -s "$W/real-files" "$TR/files"
eq "$(tr_ empty)/$(cat "$W/real-files/due/ro/x")" "0/x" "[empty] …nor through a files/ that became one"

echo "== a session start =="
setup
git_ init -q -b main "$W"
start() { printf '{"session_id":"%s","cwd":"%s","source":"startup"}' "$(sid)" "$W" | ( cd "$W" && cenv XDG_STATE_HOME="$ST" timeout 30 python3 "$REAL/scripts/session-start.py" core ) > "$BT_OUT" 2>&1; echo $?; }
gone_soon() { local i; for i in $(seq 1 100); do [ -e "$1" ] || { echo gone; return; }; sleep 0.1; done; echo there; }
eq "$(start)/$([ -e "$SD/trash-emptied" ] && echo ran || echo none)" "0/none" "[start] nothing was ever moved: nothing starts"
nonempty "$(out)" "[start] instrument: the hook speaks here"
item due $OLDER; mkfifo "$SD/trash-records/000.json"     # the emptier stops at it until the line below writes there
eq "$(start)" 0 "[start] an emptier that is stuck: the session start returns all the same"
eq "$([ -e "$TR/files/due" ] && echo there)" there "[start] …while the emptier has not removed anything yet"
echo x > "$SD/trash-records/000.json"; rm "$SD/trash-records/000.json"
eq "$(gone_soon "$TR/files/due")" gone "[start] …which then removes the item past 14 days"
item due2 $OLDER; start >/dev/null; sleep 1
eq "$([ -e "$TR/files/due2" ] && echo there)" there "[start] a second start the same day empties nothing"
touch -t 200101010000 "$SD/trash-emptied"; start >/dev/null
eq "$(gone_soon "$TR/files/due2")" gone "[start] a day later it does"

# the other daily run of a session start, the cleaning of old worktrees (worktrees.py): neither waits for the other
if [ "${OS:-}" != Windows_NT ]; then
  both() { # the two hooks of one session start, together as Claude Code runs them: core starts the emptier, context the cleaning
    local m p=() rc=0
    for m in core context; do
      ( cd "$W" && printf '{"session_id":"%s","cwd":"%s","source":"startup"}' "$(sid)" "$W" | cenv XDG_STATE_HOME="$ST" timeout 30 python3 "$REAL/scripts/session-start.py" "$m" > "$BT_OUT.$m" 2>&1 ) & p+=($!)
    done
    for m in "${p[@]}"; do wait "$m" || rc=1; done; echo $rc
  }
  comes() { local i; for i in $(seq 1 100); do [ -s "$1" ] && { echo ran; return; }; sleep 0.1; done; echo none; }
  two() { setup; git_ init -q -b main "$W"; git_ -C "$W" commit -q --allow-empty -m one; git_ -C "$W" worktree add -q --detach "$W/.claude/worktrees/a"; RUN="$W/.git/vibemaestro/worktrees.run"; item due $OLDER; }
  two; eq "$(both)/$(gone_soon "$TR/files/due")/$(comes "$RUN")" "0/gone/ran" "[start] both daily runs due: one start starts both, and both do their work"
  two; mkfifo "$SD/trash-records/000.json"
  eq "$(both)/$(comes "$RUN")/$([ -e "$TR/files/due" ] && echo there)" "0/ran/there" "[start] an emptier that is stuck does not stop the cleaning of worktrees"
  timeout 10 sh -c 'echo x > "$1"' - "$SD/trash-records/000.json"; rm "$SD/trash-records/000.json"
  eq "$(gone_soon "$TR/files/due")" gone "[start] …and it goes on once it can"
  two; mkdir -p "${RUN%/*}"; mkfifo "$RUN.go"
  python3 -c 'import fcntl,sys; f=open(sys.argv[1],"a"); fcntl.flock(f,fcntl.LOCK_EX); open(sys.argv[1]+".go","w").close(); sys.stdin.read()' "$RUN" < <(sleep 20) & HOLD=$!
  timeout 10 cat "$RUN.go"                                          # the lock is held from here on
  eq "$(both)/$(gone_soon "$TR/files/due")/$([ -s "$RUN" ] && echo ran || echo held)" "0/gone/held" "[start] …nor does a cleaning whose lock is held stop the emptier"
  kill "$HOLD" 2>/dev/null; wait "$HOLD" 2>/dev/null
fi

echo "== batons kept before the rule =="
setup
L="$W/data/vibemaestro/batons"; mkdir -p "$L" "$SD/kept/user/old"
make "$L/old.sh" none 'write "delete $P_DIR" rm -rf -- "$P_DIR"'
kbt() { ( cd "$1" && cenv XDG_STATE_HOME="$ST" XDG_DATA_HOME="$W/data" python3 "$REAL/scripts/baton.py" "${@:2}" ) > "$BT_OUT" 2>&1; echo $?; }
printf '{"sha256": "%s", "place": "x", "name": "old", "kept_by": {"session": "abcdef0123456789"}, "kept_at": "2026-10-24T08:00:00Z"}\n' \
  "$(sha256sum < "$L/old.sh" | cut -d' ' -f1)" > "$SD/kept/user/old/000001.json"
mkdir "$W/k1"; eq "$(kbt "$W" go user:old "dir=$W/k1")/$([ -e "$W/k1" ] && echo there)" "0/" "[kept] a pinned baton that removes, unchanged: runs as before"
echo '# a change' >> "$L/old.sh"
eq "$(kbt "$W" check user:old)" 1 "[kept] one byte changed: check rc 1"; has "$(out)" "removes files for good" "[kept] …for the removal"
R="$W/repo"; O="$W/origin.git"; git_ init -q --bare -b main "$O"; git_ init -q -b main "$R"; mkdir -p "$R/.vibemaestro/batons"
make "$R/.vibemaestro/batons/r.sh" none 'write "delete $P_DIR" rm -rf -- "$P_DIR"'
git_ -C "$R" add -A; git_ -C "$R" commit -qm one; git_ -C "$R" remote add origin "$O"; git_ -C "$R" push -q origin main 2>/dev/null
git_ -C "$R" fetch -q origin; git_ -C "$R" remote set-head origin main >/dev/null; git_ -C "$R" remote set-url origin https://example.invalid/o/r.git
printf 'example.invalid/o/r\ndialog 0123456789abcdef0123456789abcdef\n' > "$SD/remotes"
mkdir "$W/k2"; eq "$(kbt "$R" go project:r "dir=$W/k2")/$([ -e "$W/k2" ] && echo there)" "0/" "[kept] a reviewed project baton that removes: runs as before"
echo '# a change' >> "$R/.vibemaestro/batons/r.sh"
eq "$(kbt "$R" check project:r)" 1 "[kept] …changed on a branch: check rc 1"

echo "== a removal for good: the owner's dialog =="
setup
python3 -c 'import sys; open(sys.argv[1], "wb").truncate(2500000)' "$W/old/big"
make "$W/d.sh" irreversible-delete 'write "delete $P_DIR" rm -rf -- "$P_DIR"'
eq "$(bt go d.sh "dir=$W/old")/$([ -e "$W/old" ] && echo there)" "8/there" "[dialog] declared: go waits for the owner (rc 8), the folder stays"
SEAL=$(sed -n 's/.*--seal \([^ ]*\) .*/\1/p' "$BT_OUT" | head -n 1)
BATON_ASK_REASON="$W/reason"
eq "$(owner_asked "$REAL" "$W" "$ST" "$OWNER_SID" --by owner --seal "$SEAL" "$W/d.sh" "dir=$W/old")" ask "[dialog] the owner is asked"
has "$(cat "$W/reason")" "plan line: delete $W/old ($W/old: 2.5 MB)" "[dialog] …and the dialog names the path and its size"
eq "$(bt sign --by owner --seal "$SEAL" "$W/d.sh" "dir=$W/old")/$(bt run "$W/d.sh" "dir=$W/old")/$([ -e "$W/old" ] && echo there)" "0/0/" "[dialog] signed and run: the folder is removed"
mkdir "$W/old"; echo 12345 > "$W/old/f"
eq "$(bt go --queue --reuse d.sh "dir=$W/old")" 0 "[dialog] the same removal queued: rc 0"
Q=$(sed -n 's/^go: queued \([0-9a-f]\{16\}\) .*/\1/p' "$BT_OUT")
eq "$(owner_asked "$REAL" "$W" "$ST" "$OWNER_SID" --by owner --queued "$Q")" ask "[dialog] the owner is asked for the queued one"
has "$(cat "$W/reason")" "plan line: delete $W/old ($W/old: " "[dialog] …with the path and its size too"
mkdir -p "$W/my dir/b"; echo x > "$W/my dir/f"
make "$W/s.sh" irreversible-delete 'write "delete $P_DIR/my dir and b" true
write "delete my dir, in $P_DIR" true
write "delete \"my dir\" of $P_DIR" true
write "delete (my dir) : $P_DIR" true'
eq "$(bt go s.sh "dir=$W")" 8 "[dialog] a path with a space, and one named from the run's directory: rc 8"
SEAL=$(sed -n 's/.*--seal \([^ ]*\) .*/\1/p' "$BT_OUT" | head -n 1)
owner_asked "$REAL" "$W" "$ST" "$OWNER_SID" --by owner --seal "$SEAL" "$W/s.sh" "dir=$W" >/dev/null
has "$(cat "$W/reason")" "plan line: delete $W/my dir and b ($W/my dir: " "[dialog] …the first is named whole"
has "$(cat "$W/reason")" "plan line: delete \"my dir\" of $W ($W/my dir: " "[dialog] …one in quotes too"
has "$(cat "$W/reason")" "plan line: delete (my dir) : $W ($W/my dir: " "[dialog] …one in brackets"; hasnt "$(cat "$W/reason")" "($W/: " "[dialog] …and a lone colon is no path"
has "$(cat "$W/reason")" "plan line: delete my dir, in $W ($W/my dir: " "[dialog] …the second by its full path"

echo "== nothing written outside the scratch tree =="
eq "$(tree_hash "$SRC_ROOT")" "$H0" "the repository tree is unchanged by the suite"
echo; summary
