#!/bin/bash
# =============================================================================
# Old worktrees clean themselves: scripts/worktrees.py and the hooks that start it, say its line and mark a worktree as used
# =============================================================================
# Run: bash tests/test-worktrees.sh
#
# Real git repositories in a scratch folder. One clone holds a worktree per case of the table in
# the spec of the cleaning; one real run judges them all. Nothing can be given an old ctime, so the clock of the
# program under test is moved two days ahead instead (a sitecustomize.py on PYTHONPATH). `gh` is a stub that answers from files.
#   [K] kept, with the reason `list` gives   [R] removed, the branch and the commits stay   [T] what turns up after the first check
#   [S] session start: returns at once, one run for two sessions, once in 24 h, the line once   [O] off   [U] the "just used" mark
# =============================================================================
set -uo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SRC_ROOT=$(CDPATH= cd -- "$HERE/.." && pwd)
# shellcheck source=fixtures/lib.sh
. "$HERE/fixtures/lib.sh"
if [ "${OS:-}" = Windows_NT ]; then echo "  skip the cleaning is off on Windows"; exit 0; fi

PLUGIN="$SRC_ROOT/plugins/vibemaestro-sdlc"
WT="$PLUGIN/scripts/worktrees.py"
TMP=$(mktemp -d); TMP=$(cd "$TMP" && pwd -P)
SLEEPERS=""
# shellcheck disable=SC2086
trap '[ -n "$SLEEPERS" ] && kill $SLEEPERS 2>/dev/null; cat "$GHD"/pid 2>/dev/null | xargs kill 2>/dev/null; chmod -R u+rwx "$TMP"; rm -rf "$TMP"' EXIT
clean_env "$TMP"
unset CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC VIBEMAESTRO_PROFILE
git config --global user.name t; git config --global user.email t@example.test; git config --global init.defaultBranch main
git config --global protocol.file.allow always; git config --global advice.detachedHead false

mkdir -p "$TMP/clock" "$TMP/bin" "$TMP/gh"; GHD="$TMP/gh"; export GHD
cat > "$TMP/clock/sitecustomize.py" <<'PY'
import os, time
_real = time.time
time.time = lambda: _real() + float(os.environ.get("CLOCK_SHIFT", "0"))
PY
export PYTHONPATH="$TMP/clock" CLOCK_SHIFT=172800 PYTHONDONTWRITEBYTECODE=1   # nothing written into the tree under test
# the stub: answers `gh api repos/{owner}/{repo}/commits/<sha>/pulls` from $GHD/<sha>.json (none: an error), after running $GHD/<sha>.do
cat > "$TMP/bin/gh" <<'SH'
#!/bin/sh
sha=${2#*/commits/}; sha=${sha%/pulls}
echo "$sha" >> "$GHD/log"
[ -f "$GHD/$sha.do" ] && . "$GHD/$sha.do"
[ -f "$GHD/$sha.json" ] && cat "$GHD/$sha.json"
SH
chmod +x "$TMP/bin/gh"; export PATH="$TMP/bin:$PATH"
merged() { printf '[{"merged_at":"2026-01-01T00:00:00Z","head":{"sha":"%s"}}]' "${2:-$1}" > "$GHD/$1.json"; }

clone() { # clone <dir>: a clone of a new remote with one commit on main
  git init -q --bare "$1.git"; git clone -q "$1.git" "$1" 2>/dev/null
  (cd "$1" && mkdir src build2 && echo a > a.txt && echo s > src/s && printf '%s\n' node_modules/ '/build/' 'dist/*' target/ .env '*.log' sdkconfig private/ .claude/worktrees/ > .gitignore \
    && git add . && git commit -qm one && git push -q origin main && git remote set-head origin main) >/dev/null
}
C="$TMP/c"; clone "$C"; W="$C/.claude/worktrees"
new() { git -C "$C" worktree add -q --detach "$W/$1" "${2:-origin/main}"; }
commit() { echo "$1 ${2:-}" >> "$W/$1/work-$1${2:-}"; git -C "$W/$1" add "work-$1${2:-}"; git -C "$W/$1" commit -q -m "$1 ${2:-}"; git -C "$W/$1" rev-parse HEAD; }

# a clone copied from another system, and a person's settings: each hides a change from a plain `git status`
git -C "$C" config core.ignorecase true; git -C "$C" config core.checkStat minimal; git -C "$C" config core.trustctime false
git config --global filter.scrub.clean "sed s/password=.*/password=/"; git config --global filter.lfs.clean cat

# ── [R] ──
new r-default
new "r-tên có cách"
new r-branch; git -C "$W/r-branch" switch -q -c topic
new r-squash; SQ=$(commit r-squash); merged "$SQ"
new r-remade; mkdir -p "$W/r-remade/node_modules/p" "$W/r-remade/build/deep"; echo k > "$W/r-remade/node_modules/p/x.pem"; echo k > "$W/r-remade/node_modules/.env"; echo o > "$W/r-remade/build/o"; echo k > "$W/r-remade/build/deep/.env"
mkdir "$TMP/shared"; echo keep > "$TMP/shared/f"; new r-link; ln -s "$TMP/shared" "$W/r-link/build"; ln -s "$TMP/shared" "$W/r-link/target"; printf 'build\ntarget\n' >> "$C/.git/info/exclude"
echo SECRET > "$C/.env"; mkdir "$C/private"; echo p > "$C/private/p"
new r-twin; cp "$C/.env" "$W/r-twin/.env"; mkdir "$W/r-twin/private"; cp "$C/private/p" "$W/r-twin/private/p"
mkdir "$C/.vibemaestro"; echo '{"schema":1,"language":"en","worktrees":{"remade":["sdkconfig","*","src/run.log",".env*",".env"]}}' > "$C/.vibemaestro/sdlc.json"   # a pattern or a path matches nothing, a private name is refused: k-env and k-log below stay
new r-named; echo c > "$W/r-named/sdkconfig"
new r-amend; commit r-amend >/dev/null; git -C "$W/r-amend" commit -q --amend --allow-empty -m again; merged "$(git -C "$W/r-amend" rev-parse HEAD)"
new r-back; B=$(commit r-back); git -C "$W/r-back" checkout -q origin/main; git -C "$W/r-back" checkout -q "$B"; merged "$B"
new r-rebase; commit r-rebase >/dev/null; printf 'b\0\1' > "$W/r-rebase/bin"; git -C "$W/r-rebase" add bin; commit r-rebase two >/dev/null
git -C "$W/r-rebase" rebase -q --onto "$(git -C "$C" commit-tree -p main -m side 'main^{tree}')" HEAD~2; merged "$(git -C "$W/r-rebase" rev-parse HEAD)"
new r-future; mkdir "$W/r-future/build"; touch -t 204001010000 "$W/r-future/src/s"
new r-lfs; echo '*.bin filter=lfs' > "$W/r-lfs/.gitattributes"; echo b > "$W/r-lfs/x.bin"; git -C "$W/r-lfs" add .; merged "$(commit r-lfs)"
new r-no-log; commit r-no-log >/dev/null; git -C "$W/r-no-log" branch -q nolog; git -C "$W/r-no-log" checkout -q origin/main; git -C "$W/r-no-log" reflog expire --expire=now HEAD
new r-split; git -C "$W/r-split" update-index --split-index
clone "$TMP/other"; (cd "$TMP/other" && echo o > o && git add o && git commit -qm o)
new r-fetched; git -C "$W/r-fetched" fetch -q origin 2>/dev/null; S=$(git -C "$C" commit-tree -p main -m pr 'main^{tree}'); git -C "$C" push -q origin "$S:refs/for/one" 2>/dev/null; git -C "$W/r-fetched" fetch -q --append origin refs/for/one 2>/dev/null; merged "$S"
printf '%s\n' .nx/cache .nx/workspace-data .turbo .parcel-cache >> "$C/.git/info/exclude"
new r-caches; for d in .nx/workspace-data .turbo .parcel-cache; do mkdir -p "$W/r-caches/$d"; echo l > "$W/r-caches/$d/d.lock"; done
new r-left-merged; B=$(commit r-left-merged); git -C "$W/r-left-merged" checkout -q origin/main; merged "$B"

# ── [K] ──
declare -A WHY
k() { WHY[$1]=$2; [ -n "${3:-}" ] || new "$1"; }
k k-unlanded "its commits have not landed"; commit k-unlanded >/dev/null
k k-closed "its commits have not landed"; S=$(commit k-closed); printf '[{"merged_at":null,"head":{"sha":"%s"}}]' "$S" > "$GHD/$S.json"
k k-otherhead "its commits have not landed"; S=$(commit k-otherhead); merged "$S" "$SQ"
k k-badjson "its commits have not landed"; S=$(commit k-badjson); echo '[{"merged_at":' > "$GHD/$S.json"
k k-pushed "its commits have not landed"; commit k-pushed >/dev/null; git -C "$W/k-pushed" push -q origin HEAD:refs/heads/other 2>/dev/null
k k-left "its log holds a commit no branch has"; commit k-left >/dev/null; git -C "$W/k-left" checkout -q origin/main
k k-reset "its log holds a commit no branch has"; commit k-reset >/dev/null; git -C "$W/k-reset" reset -q --hard origin/main
k k-drop "its log holds a commit no branch has"; commit k-drop >/dev/null; GIT_SEQUENCE_EDITOR='sed -i.bak s/^pick/drop/' git -C "$W/k-drop" rebase -q -i HEAD~1 >/dev/null 2>&1
L="its log holds a commit no branch has"
k k-fold "$L"; commit k-fold >/dev/null; commit k-fold two >/dev/null; git -C "$W/k-fold" reset -q --soft HEAD~2; git -C "$W/k-fold" commit -q -m fold; merged "$(git -C "$W/k-fold" rev-parse HEAD)"
k k-revert "$L"; commit k-revert >/dev/null; git -C "$W/k-revert" revert --no-edit HEAD >/dev/null; git -C "$W/k-revert" reset -q --hard origin/main
k k-orphan "$L"; commit k-orphan >/dev/null; git -C "$W/k-orphan" checkout -q --orphan k-tmp; git -C "$W/k-orphan" checkout -q -f --detach origin/main
k k-abort "$L"; commit k-abort >/dev/null; S=$(git -C "$W/k-abort" rev-parse HEAD); GIT_SEQUENCE_EDITOR='sed -i.bak s/^pick/edit/' git -C "$W/k-abort" rebase -q -i HEAD~1 >/dev/null 2>&1; commit k-abort during >/dev/null; git -C "$W/k-abort" rebase --abort; merged "$S"
k k-indent "$L"; printf 'if x:\n  y\n' > "$W/k-indent/p.py"; git -C "$W/k-indent" add p.py; git -C "$W/k-indent" commit -qm mine; S=$(git -C "$C" rev-parse main)
S=$(cd "$W/k-indent" && printf 'if x:\n    y\n' > "$TMP/p" && export GIT_INDEX_FILE="$TMP/ix" && git read-tree "$S" && git update-index --add --cacheinfo "100644,$(git hash-object -w "$TMP/p"),p.py" && git commit-tree -p "$S" -m theirs "$(git write-tree)"); (cd "$W/k-indent" && git rebase -q "$S" >/dev/null 2>&1; git rebase --skip >/dev/null 2>&1); merged "$S"
k k-filter-gone "changed or new files: conf"; echo 'conf filter=gone' > "$W/k-filter-gone/.gitattributes"; echo password=REAL > "$W/k-filter-gone/conf"; G="filter.gone.clean=sed s/password=.*/password=/"; git -C "$W/k-filter-gone" -c "$G" add .; S=$(commit k-filter-gone); merged "$S"; sleep 1; git -C "$W/k-filter-gone" -c "$G" status >/dev/null
k k-autostash "its git folder holds something the kit does not know: MERGE_AUTOSTASH"; merged "$(commit k-autostash)"; echo mine >> "$W/k-autostash/a.txt"; git -C "$W/k-autostash" merge -q --squash --autostash "$(git -C "$C" commit-tree -p main -m same 'main^{tree}')" >/dev/null 2>&1; rm -f "$(git -C "$W/k-autostash" rev-parse --absolute-git-dir)/SQUASH_MSG"
k k-saved-ref "its git folder holds something the kit does not know: SAVED_HEAD"; git -C "$W/k-saved-ref" update-ref SAVED_HEAD "$(git -C "$C" commit-tree -p main -m saved 'main^{tree}')"
k k-orig "$L"; S=$(commit k-orig); git -C "$W/k-orig" reset -q --hard origin/main; git -C "$W/k-orig" reflog expire --expire=now HEAD; [ "$(git -C "$W/k-orig" rev-parse ORIG_HEAD)" = "$S" ] || bad "k-orig: the fixture"
git -C "$C" config log.diffMerges off; ( cd "$C" && git checkout -q -b mside && git commit -q --allow-empty -m m1 && git checkout -q -b mmain main && git merge -q --no-ff -m m2 mside && git checkout -q main ) 2>/dev/null   # a history that holds a merge, too
k k-evil-merge "$L"; commit k-evil-merge >/dev/null; (cd "$W/k-evil-merge" && git merge -q --no-ff --no-commit mside && echo only-here > evil && git add evil && git commit -qm evil && git rebase -q mmain) >/dev/null 2>&1; merged "$(git -C "$W/k-evil-merge" rev-parse HEAD)"
k k-fetched "$L"; git -C "$W/k-fetched" fetch -q "$TMP/other" main 2>/dev/null
k k-fetched-origin "$L"; git -C "$C" push -q origin "$(git -C "$C" commit-tree -p main -m gone 'main^{tree}'):refs/heads/gone" 2>/dev/null; git -C "$C" fetch -q; git -C "$W/k-fetched-origin" fetch -q origin gone 2>/dev/null; git -C "$C" push -q origin :gone 2>/dev/null
k k-fetched-amend "$L"; git -C "$W/k-fetched-amend" fetch -q "$TMP/other" main 2>/dev/null; git -C "$W/k-fetched-amend" checkout -q FETCH_HEAD; git -C "$W/k-fetched-amend" commit -q --amend -m mine; merged "$(git -C "$W/k-fetched-amend" rev-parse HEAD)"
k k-twin "$L"; (cd "$W/k-twin" && seq 1 20 | sed 's/.*/same/' > t && git add t && git commit -qm t && git branch -q twin && for i in 5 15; do awk -v n=$i '{ print } NR == n { print "add" }' t > t2; mv t2 t; git commit -qam "add $i"; done
  GIT_SEQUENCE_EDITOR='sed -i.bak 1s/^pick/drop/' git rebase -q -i HEAD~2) >/dev/null 2>&1; merged "$(git -C "$W/k-twin" rev-parse HEAD)"
k k-epoch "a file dated 1970"; touch -d @0 "$W/k-epoch/src/s" 2>/dev/null || TZ=UTC touch -t 197001010000 "$W/k-epoch/src/s"
k k-bare "a git repository inside it: build/r.git"; mkdir "$W/k-bare/build"; git init -q --bare "$W/k-bare/build/r.git"
k k-build-repo "a git repository inside it: build"; git init -q "$W/k-build-repo/build"; (cd "$W/k-build-repo/build" && echo p > p && git add p && git commit -qm pages)
k k-skipped "its log holds a commit no branch has"; echo mine > "$W/k-skipped/a.txt"; git -C "$W/k-skipped" commit -qam mine; echo theirs > "$C/a.txt"; git -C "$C" checkout -q -b up; git -C "$C" commit -qam theirs; git -C "$C" checkout -q main
git -C "$W/k-skipped" rebase -q up >/dev/null 2>&1; git -C "$W/k-skipped" rebase --skip >/dev/null 2>&1; merged "$(git -C "$W/k-skipped" rev-parse HEAD)"
k k-filter "a git filter may hide a change in: conf"; echo 'conf filter=scrub' > "$W/k-filter/.gitattributes"; echo password=REAL > "$W/k-filter/conf"; git -C "$W/k-filter" add .; merged "$(commit k-filter)"
k k-inner-repo "a git repository inside it: src"; git init -q "$W/k-inner-repo/src"; git -C "$W/k-inner-repo/src" commit -q --allow-empty -m own
k k-venv-repo "a git repository inside it: node_modules/p"; mkdir "$W/k-venv-repo/node_modules"; git init -q "$W/k-venv-repo/node_modules/p"
k k-case "changed or new files: A.TXT"; if [ -e "$W/k-case/A.TXT" ]; then unset 'WHY[k-case]'; else echo new > "$W/k-case/A.TXT"; fi   # not on a disk that knows no case
k k-same-stat "changed or new files: src/s"; touch -r "$W/k-same-stat/src/s" "$TMP/ref"; echo S > "$W/k-same-stat/src/s"; touch -r "$TMP/ref" "$W/k-same-stat/src/s"
NL=$'k-new\nline'; new "$NL"
k k-own-ref "its git folder holds something the kit does not know: refs/worktree/note"; git -C "$W/k-own-ref" update-ref refs/worktree/note HEAD
k k-edit "changed or new files: a.txt"; echo b >> "$W/k-edit/a.txt"
k k-staged "changed or new files: a.txt"; echo b >> "$W/k-staged/a.txt"; git -C "$W/k-staged" add a.txt
k k-new "changed or new files: n"; echo b > "$W/k-new/n"
k k-skip "git was told not to watch a file: a.txt"; git -C "$W/k-skip" update-index --skip-worktree a.txt; echo mine >> "$W/k-skip/a.txt"
k k-assume "git was told not to watch a file: a.txt"; git -C "$W/k-assume" update-index --assume-unchanged a.txt; echo mine >> "$W/k-assume/a.txt"
k k-merge "a merge, rebase, bisect or the like is not finished"; git -C "$W/k-merge" merge -q --no-commit --no-ff -s ours "$(commit k-unlanded two)" >/dev/null 2>&1
k k-bisect "a merge, rebase, bisect or the like is not finished"; git -C "$W/k-bisect" bisect start >/dev/null
k k-rebase "a merge, rebase, bisect or the like is not finished"; commit k-rebase >/dev/null; GIT_SEQUENCE_EDITOR='sed -i.bak s/^pick/edit/' git -C "$W/k-rebase" rebase -q -i --keep-empty HEAD~1 >/dev/null 2>&1
k k-locked "it is locked"; git -C "$C" worktree lock "$W/k-locked"
git init -q "$TMP/sub"; (cd "$TMP/sub" && echo s > s && git add s && git commit -qm s)
k k-sub "it has a submodule"; git -C "$W/k-sub" submodule --quiet add "$TMP/sub" sub 2>/dev/null; merged "$(commit k-sub)"
k k-env "an ignored file that is nowhere else: .env"; echo OTHER > "$W/k-env/.env"
k k-log "an ignored file that is nowhere else: src/run.log"; echo l > "$W/k-log/src/run.log"
k k-folder "an ignored file that is nowhere else: private/q"; mkdir "$W/k-folder/private"; cp "$C/private/p" "$W/k-folder/private/p"; echo q > "$W/k-folder/private/q"
k k-target "an ignored file that is nowhere else: k.log"; echo same > "$W/k-target/k.log"; ln -s "$W/k-target/k.log" "$C/k.log"
k k-build-env "a file that may be private: build/.env.local"; mkdir "$W/k-build-env/build"; echo k > "$W/k-build-env/build/.env.local"
k k-dist-pem "a file that may be private: dist/Server.PEM"; mkdir "$W/k-dist-pem/dist"; echo k > "$W/k-dist-pem/dist/Server.PEM"
k k-target-rsa "a file that may be private: src/target/id_rsa"; mkdir "$W/k-target-rsa/src/target"; echo k > "$W/k-target-rsa/src/target/id_rsa"
k k-own-dist "an ignored file that is nowhere else: dist/notes"; mkdir "$W/k-own-dist/dist"; echo t > "$W/k-own-dist/dist/tracked"; git -C "$W/k-own-dist" add -f dist/tracked; merged "$(commit k-own-dist)"; echo n > "$W/k-own-dist/dist/notes"
k k-proc "in use"; mkdir "$W/k-proc/node_modules"; (cd "$W/k-proc/node_modules" && exec sleep 300) & SLEEPERS="$SLEEPERS $!"
k k-recent-env "an ignored file that is nowhere else: .env"; echo S > "$W/k-recent-env/.env"; python3 -c 'import os,sys,time; t=time.time()-3600; os.utime(sys.argv[1],(t,t))' "$W/k-recent-env/.git"   # both: the reason a person can act on
k k-recent "in use, or changed in the last 24 hours"; python3 -c 'import os,sys,time; t=time.time()-3600; os.utime(sys.argv[1],(t,t))' "$W/k-recent/.git"
k k-nogit "its .git file is missing or broken"; rm "$W/k-nogit/.git"
k k-outer "another worktree is inside it"; git -C "$C" worktree add -q --detach "$W/k-outer/node_modules/in" origin/main
ROOT_USER=0; [ "$(id -u)" = 0 ] && ROOT_USER=1
[ $ROOT_USER = 1 ] || { k k-readonly "a folder this account cannot delete: node_modules/ro"; mkdir -p "$W/k-readonly/node_modules/ro"; echo x > "$W/k-readonly/node_modules/ro/x"; chmod 555 "$W/k-readonly/node_modules/ro"; }
# outside the reach: never judged, never listed
git -C "$C" worktree add -q --detach "$TMP/outside" origin/main
git -C "$C" worktree add -q --detach "$W/group/deep" origin/main
git -C "$C" worktree add -q --detach "$TMP/far" origin/main; ln -s "$TMP/far" "$W/linked"; echo "$W/linked/.git" > "$C/.git/worktrees/far/gitdir"
# ── [T] what turns up between the first check and the removal: gh is asked last, so the stub does it then ──
new t-file; S=$(commit t-file); merged "$S"; echo "echo SECRET2 > '$W/t-file/.env'" > "$GHD/$S.do"
new t-edit; S=$(commit t-edit); merged "$S"; echo "echo b >> '$W/t-edit/a.txt'" > "$GHD/$S.do"
new t-proc; S=$(commit t-proc); merged "$S"; echo "(cd '$W/t-proc' && exec sleep 300 >/dev/null 2>&1) & echo \$! > '$GHD/pid'; sleep 0.3" > "$GHD/$S.do"
new t-commit; S=$(commit t-commit); merged "$S"; echo "git -C '$W/t-commit' commit -q --allow-empty -m more" > "$GHD/$S.do"

git config --global status.showUntrackedFiles no          # a user's setting must not hide a new file from the check
COMMITS=$(git -C "$C" rev-list --all --reflog | sort)
LIST=$(cd "$C/src" && python3 "$WT" list); RC=$?
eq "$RC" 0 "[K] list answers"
[ -z "${SHOW_LIST:-}" ] || echo "$LIST"
has "$LIST" "r-default: nothing keeps it; the next daily run removes it" "[R] list names a worktree that will go"
hasnt "$LIST" "outside" "[K] a worktree outside .claude/worktrees is not the kit's business"
hasnt "$LIST" "deep:" "[K] nor one deeper than one level"
hasnt "$LIST" "linked" "[K] nor one reached through a link"
[ -d "$W/r-default" ] && ok "[K] list removes nothing" || bad "[K] list removes nothing"
for n in "${!WHY[@]}"; do has "$LIST" "$n: ${WHY[$n]}" "[K] $n: the reason"; done

# list already ran the [T] stubs: undo what they did, so the run meets it for the first time
rm "$W/t-file/.env"; git -C "$W/t-edit" checkout -q a.txt; kill "$(cat "$GHD/pid")"; git -C "$W/t-commit" reset -q --hard HEAD~1; S=$(git -C "$W/t-commit" rev-parse HEAD)
rm "$C/.git/worktrees/t-commit/logs/HEAD"; printf '%s %s t <t@example.test> 1 +0000\tcommit: x\n' "$S" "$S" > "$C/.git/worktrees/t-commit/logs/HEAD"
(cd "$C" && python3 "$WT" sweep --root "$C" --own "$C"); eq "$?" 0 "the run ends well"
for n in "${!WHY[@]}"; do [ -d "$W/$n" ] && ok "[K] $n stays" || bad "[K] $n stays"; done
has "$LIST" "k-new?line: it could not be checked" "[K] a name with a newline: the reason"; [ -f "$W/$NL/a.txt" ] && ok "[K] …and it stays" || bad "[K] …and it stays"
for d in "$TMP/outside" "$W/group/deep" "$TMP/far" "$W/k-outer/node_modules/in"; do [ -f "$d/a.txt" ] && ok "[K] ${d##*/} stays" || bad "[K] ${d##*/} stays"; done
eq "$(cat "$W/k-env/.env" "$W/k-skip/a.txt" "$W/k-new/n" "$W/k-build-env/build/.env.local" | tr '\n' ' ')" "OTHER a mine b k " "[K] every private or changed byte is there"
for n in r-default "r-tên có cách" r-branch r-squash r-remade r-link r-twin r-named r-amend r-back r-rebase r-future r-lfs r-no-log r-split r-fetched r-caches r-left-merged; do
  [ ! -e "$W/$n" ] && ok "[R] $n is gone" || bad "[R] $n is gone ($(cd "$C" && python3 "$WT" list | grep -F "$n:"))"
done
eq "$(git -C "$C" worktree list | grep -c '/r-')" 0 "[R] git forgot them too"
git -C "$C" rev-parse -q --verify topic >/dev/null && ok "[R] the branch stays" || bad "[R] the branch stays"
eq "$(for s in $COMMITS; do git -C "$C" cat-file -e "$s" || echo "$s"; done)" "" "[R] every commit is still there"
eq "$(cat "$TMP/shared/f" "$C/.env")" "keep
SECRET" "[R] what a link pointed to, and the main clone's own file, stay"
for n in t-file t-edit t-proc t-commit; do [ -d "$W/$n" ] && ok "[T] $n: found by the second check, stays" || bad "[T] $n: found by the second check, stays"; done
eq "$(cat "$W/t-file/.env")" SECRET2 "[T] the file written in between is whole"
SAY=$(cat "$C/.git/vibemaestro/worktrees.say"); has "$SAY" '"removed": 18,' "the run notes what it removed"
git config --global --unset status.showUntrackedFiles

# ── no gh, no network wanted ──
D="$TMP/d"; clone "$D"; DW="$D/.claude/worktrees"
git -C "$D" worktree add -q --detach "$DW/sq" origin/main; git -C "$DW/sq" commit -q --allow-empty -m sq; S=$(git -C "$DW/sq" rev-parse HEAD); merged "$S"
O=$(cd "$D" && CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 python3 "$WT" list); has "$O" "sq: its commits have not landed" "[K] GitHub is not asked under CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"
mv "$TMP/bin/gh" "$TMP/gh.off"; O=$(cd "$D" && python3 "$WT" list); has "$O" "sq: its commits have not landed" "[K] no gh: not landed"; mv "$TMP/gh.off" "$TMP/bin/gh"
O=$(cd "$D" && python3 "$WT" list); has "$O" "sq: nothing keeps it" "    the same one with gh is ready"
O=$(cd "$D" && GIT_DIR="$C/.git" python3 "$WT" list); has "$O" "sq: nothing keeps it" "    and a GIT_DIR of another repository changes nothing"
O=$(cd "$D" && CLOCK_SHIFT=0 python3 "$WT" list); has "$O" "sq: in use, or changed in the last 24 hours" "[K] on the day it was made it stays"
# a system with neither /proc nor lsof, and one with lsof only (macOS): the function that lists the programs
cw() { (cd "$DW/sq" && python3 - "$PLUGIN/scripts" "$1" <<'PY'
import os, sys
sys.path.insert(0, sys.argv[1])
import worktrees as w
real = os.path.isdir
w.os.path.isdir = lambda p: p != "/proc/self" and real(p)
os.environ["PATH"] = sys.argv[2]
r = w.cwds()
print(r if r is None else sorted(r))
PY
); }
mkdir "$TMP/lsofbin" "$TMP/nobin"; printf '#!/bin/sh\nprintf "p1\\nfcwd\\nn/x/t\\\\xc3\\\\xaan\\np2\\nfcwd\\nn%s\\n"\n' "$DW/sq" > "$TMP/lsofbin/lsof"; chmod +x "$TMP/lsofbin/lsof"
eq "$(cw "$TMP/nobin")" None "[K] no way to list the programs: it says so, and judge keeps"
eq "$(cw "$TMP/lsofbin")" "['$DW/sq', '/x/tên']" "    lsof's answer is read, its escapes too"

# ── [S] ──
start() { # start <clone> [env…]: every SessionStart command of the hook file
  local c=$1; shift; (cd "$c" && p_start "$(sid)" | env CLAUDE_PROJECT_DIR="$c" CLAUDE_PLUGIN_ROOT="$PLUGIN" "$@" /bin/sh "$PLUGIN/scripts/pyrun.sh" scripts/session-start.py context); }
gone() { local i; for i in $(seq 100); do [ -e "$1" ] || return 0; sleep 0.1; done; return 1; }
: > "$GHD/log"; echo "while [ ! -f '$GHD/go' ]; do sleep 0.1; done" > "$GHD/$S.do"
O=$(start "$D"); [ -d "$DW/sq" ] && ok "[S] session start is back while the run still works" || bad "[S] session start is back while the run still works"
hasnt "$O" "Old worktrees" "[S] nothing to say yet"
for _ in $(seq 100); do [ -s "$GHD/log" ] && break; sleep 0.1; done
python3 "$WT" sweep --root "$D"    # a second session's run, the first still going
start "$D" >/dev/null; sleep 0.5
eq "$(grep -c "$S" "$GHD/log")" 1 "[S] two sessions, one run"
: > "$GHD/go"; gone "$DW/sq" && ok "[S] the run of a session start removes it" || bad "[S] the run of a session start removes it"
for _ in $(seq 100); do [ -f "$D/.git/vibemaestro/worktrees.say" ] && break; sleep 0.1; done
O=$(start "$D")
has "$(sysm "$O")" "Old worktrees in .claude/worktrees: the kit removed 1 (" "[S] the next start says it to the person"
has "$(ctx "$O")" "worktrees.py\" list" "    and Claude gets the command of the list"
eq "$(printf '%s' "$(sysm "$O")" | grep -c 'Old worktrees')" 1 "    in one line"
hasnt "$(start "$D")" "Old worktrees" "[S] once"
git -C "$D" worktree add -q --detach "$DW/two" origin/main; start "$D" >/dev/null; sleep 1
[ -d "$DW/two" ] && ok "[S] not again within 24 hours" || bad "[S] not again within 24 hours"
# off, a broken config and a worker session, a day later
later() { start "$D" CLOCK_SHIFT=400000 "$@" >/dev/null; sleep 1.5; [ -d "$DW/two" ]; }
mkdir "$D/.vibemaestro"
echo '{"schema":1,"worktrees":{"clean":false}}' > "$D/.vibemaestro/sdlc.json"; later && ok "[O] worktrees.clean false" || bad "[O] worktrees.clean false"
echo '{"schema":1,"worktrees":{"clean":false},"language":7}' > "$D/.vibemaestro/sdlc.json"; later && ok "[O] a config with a fault cleans nothing" || bad "[O] a config with a fault cleans nothing"
echo '{"schema":1,"hooks":"off"}' > "$D/.vibemaestro/sdlc.json"; later && ok "[O] hooks off" || bad "[O] hooks off"
rm "$D/.vibemaestro/sdlc.json"; later VIBEMAESTRO_ROLE=worker && ok "[O] a worker session" || bad "[O] a worker session"
start "$D" CLOCK_SHIFT=400000 >/dev/null; gone "$DW/two" && ok "    and without them it goes" || bad "    and without them it goes"
# kept ones alone: a line only from 1 GB (the file is sparse for the disk, so the amount is given to the run as blocks on disk)
line() { rm -f "$D/.git/vibemaestro/worktrees.say"; printf '{"checked": 0, "said": %s}' "$1" > "$D/.git/vibemaestro/worktrees.run"
  (cd "$D" && python3 - "$PLUGIN/scripts" "$D" "$2" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import worktrees as w
w.measure = lambda p, deadline=0: (int(sys.argv[3]), None, True)
w.sweep(sys.argv[2], [])
PY
  ); start "$D"; }
git -C "$D" worktree add -q --detach "$DW/env" origin/main; echo S > "$DW/env/.env"
has "$(sysm "$(line 0 8600000000)")" "the kit kept 1 (8.6 GB) that may hold unfinished or private work." "[S] kept ones that hold much space: named"
hasnt "$(line 0 900000000)" "Old worktrees" "[S] under 1 GB: silence"
hasnt "$(line "$(($(date +%s) + 86400))" 8600000000)" "Old worktrees" "[S] said in the last 7 days: silence"

# a run cut short, and a worktree that goes while the list looks at it
drive() { (cd "$D" && python3 - "$PLUGIN/scripts" "$D" 2>&1 <<PY
import os, subprocess, sys
sys.path.insert(0, sys.argv[1])
import worktrees as w
real, D = w.measure, sys.argv[2]
P = D + "/.claude/worktrees/"
$1
PY
  ); }
rm -f "$D/.git/vibemaestro/worktrees."*; for n in cut1 cut2; do git -C "$D" worktree add -q --detach "$DW/$n" origin/main; done
drive '
def once(p, *a):
    if p.endswith("cut2"): os._exit(9)
    return real(p, *a)
w.measure = once
w.sweep(D, [])'
has "$(sysm "$(start "$D")")" "removed 1 (" "[S] a run cut short after a removal: the removal is still told"
[ -d "$DW/cut2" ] && ok "    and the one it was at is whole" || bad "    and the one it was at is whole"
O=$(drive '
def odd(root, path, *a): raise TypeError("odd")
w.judge = odd
w.show(D)'); has "$O" "it could not be checked (TypeError)" "[K] whatever one worktree does to the check, the list goes on"
O=$(drive '
w.COMPARE = -1
t = w.Tree(D, D, set())
other = subprocess.check_output(["git", "-C", D, "commit-tree", "-m", "x", "HEAD^{tree}"], text=True).strip()
try: t.patches("HEAD", other)
except w.Keep as k: print(k)'); eq "$O" "its history takes too long to compare" "[K] comparing with a long history: a time limit, then kept"
O=$(git -C "$DW/env" update-index --split-index; drive '
import glob, time
t = w.Tree(D, P + "env", set()); t.gitdir = D + "/.git/worktrees/env"
for f in glob.glob(t.gitdir + "/sharedindex.*"): os.utime(f, (time.time(),) * 2); print("split")
try: t.quiet(); print("quiet")
except w.Keep as k: print(k)'); eq "$O" "split
quiet" "[R] a split index, whose time git sets at each reading: no sign of use"
O=$(drive '
def gone(p, *a):
    if p.endswith("cut2"): subprocess.run(["git", "-C", D, "worktree", "remove", p], check=True)
    return real(p, *a)
w.measure = gone
w.show(D)')
has "$O" "env: an ignored file" "[K] list goes on when a worktree disappears under it"; has "$O" "1 worktree(s)" "    and does not count that one"; hasnt "$O" "cut2" "    nor name it"
rm -f "$D/.git/vibemaestro/worktrees."*; for n in late1 late2; do git -C "$D" worktree add -q --detach "$DW/$n" origin/main; done
drive 'w.BUDGET = -1; w.BIG = 0; w.sweep(D, [])'
[ -d "$DW/late1" ] && [ -d "$DW/late2" ] && ok "[S] no time left: nothing more is removed" || bad "[S] no time left: nothing more is removed"
hasnt "$(start "$D")" "kept 3" "    and what was not looked at is not called unfinished"
drive 'w.GH_WAIT = 1; w.shutil.which = lambda n: "gh"
import time; t = time.time(); known = {}
real_run = subprocess.run
def slow(a, **k):
    if a[0] == "gh": a = ["sleep", "30"]
    return real_run(a, **k)
w.subprocess.run = slow
print([w.merged_head(D, s, known) for s in ("a", "b", "c")], time.time() - t < 2.5)' > "$TMP/hang"; eq "$(cat "$TMP/hang")" "[False, False, False] True" "[K] GitHub hangs: not landed, and one wait is all a run spends on it"
# between the last check and git's own
git config --global status.showUntrackedFiles no; rm -f "$D/.git/vibemaestro/worktrees."*
drive '
real_remove = w.remove
def late(m, p):
    if p.endswith("late1"): open(p + "/new", "w").write("n")
    if p.endswith("late2"): os.makedirs(p + "/node_modules/ro"); open(p + "/node_modules/ro/f", "w").write("x"); os.chmod(p + "/node_modules/ro", 0o555)
    real_remove(m, p)
w.remove = late
w.sweep(D, [])'
git config --global --unset status.showUntrackedFiles
eq "$(cat "$DW/late1/new" 2>&1)" n "[T] a new file after the last check: git itself refuses, whatever the person's settings"
if [ $ROOT_USER = 0 ]; then
  has "$(sysm "$(start "$D")")" "could remove 1 only in part" "[S] a removal that stops half way is told"
  has "$(cd "$D" && python3 "$WT" list)" "late2: git does not know it: a removal that stopped half way" "    and what is left is in the list"
  chmod 755 "$DW/late2/node_modules/ro"; rm -r "${DW:?}/late2"
else git -C "$D" worktree remove --force "$DW/late2" 2>/dev/null; fi
rm "$DW/late1/new"; git -C "$D" worktree remove "$DW/late1"

# what is a sign of use: only times later than the last step count here, whatever the machine's speed
git -C "$D" worktree add -q --detach "$DW/use" origin/main
O=$(CLOCK_SHIFT=0 drive '
import time
sys.path.insert(0, sys.argv[1] + "/..")
from vsdlc_parts.app import basics
p = P + "use"
def g(*a): subprocess.run(["git", "-C", p] + list(a), check=True, capture_output=True)
def step(name, do):
    time.sleep(1.1)
    start = time.time() - 0.5
    class Since:                               # `now - DAY` is the start of the step
        def __rsub__(self, now): return start
    w.DAY = Since()
    do()
    t = w.Tree(D, p, set()); t.gitdir = D + "/.git/worktrees/use"
    try: t.quiet(); print(name, "old")
    except w.Keep as k: print(name, "in use" if k.active else k)
step("nothing", lambda: None)
step("status", lambda: g("status"))
step("index", lambda: g("update-index", "--force-write-index"))
def cookie():                                  # what git leaves there when its file watcher answers a status
    c = D + "/.git/worktrees/use/fsmonitor--daemon/cookies"; os.makedirs(c); open(c + "/1", "w").close(); os.unlink(c + "/1")
step("watcher", cookie)
step("commit", lambda: g("commit", "-q", "--allow-empty", "-m", "c"))
step("checkout", lambda: g("checkout", "-q", "HEAD~1"))
step("mark", lambda: basics.mark_used({"cwd": p}))
step("file", lambda: open(p + "/new", "w").close())'); eq "$O" "nothing old
status old
index old
watcher old
commit in use
checkout in use
mark in use
file in use" "[U] a git status in an old worktree is no use of it; a commit, a checkout, the kit's mark and a new file are"
rm "$DW/use/new"; git -C "$D" worktree remove "$DW/use"

# the news: a session that takes it while the run adds to it, and a disk that is full
rm -f "$D/.git/vibemaestro/worktrees."*; for n in say1 say2; do git -C "$D" worktree add -q --detach "$DW/$n" origin/main; done
O=$(drive '
import json
say, told, real_dump = D + "/.git/vibemaestro/worktrees.say", [], json.dump
def dump(d, f, **k):                           # a session starts just before the run writes
    if f.name.startswith(say) and os.path.exists(say):
        told.append(json.load(open(say))["removed"]); os.remove(say)
    real_dump(d, f, **k)
w.json.dump = dump
w.sweep(D, [])
print(sum(told) + json.load(open(say))["removed"])'); eq "$O" 2 "[S] a session that reads in between: each removal is told once"
rm -f "$D/.git/vibemaestro/worktrees."*; git -C "$D" worktree add -q --detach "$DW/full1" origin/main
O=$(drive '
real_replace = os.replace
def full(a, b):
    if b.endswith("worktrees.say"): raise OSError(28, "No space left on device")
    real_replace(a, b)
w.os.replace = full
w.sweep(D, []); print("went on")'); eq "$O" "went on" "[S] a full disk costs the news, not the run"
hasnt "$(sysm "$(start "$D")")" "only in part" "    and is not told as a removal that stopped half way"

# ── [U] ──
old() { touch -d '3 days ago' "$DW/env/.git" 2>/dev/null || touch -t "$(date -v-3d +%Y%m%d%H%M)" "$DW/env/.git"; }
marked() { [ -n "$(find "$DW/env/.git" -mmin -5)" ]; }
hook() { printf '%s' "$2" | (cd "$TMP" && CLAUDE_PROJECT_DIR="$D" CLAUDE_PLUGIN_ROOT="$PLUGIN" python3 "$PLUGIN/scripts/$1" ${3:-} >/dev/null 2>&1); }
u() { old; hook "$2" "$3" "${4:-}"; marked && ok "[U] $1" || bad "[U] $1"; }
u "a session that starts in it" session-start.py '{"session_id":"u1","cwd":"'"$DW/env/src"'"}' core
u "a Bash command that names it from the main clone" pre-bash.py '{"session_id":"u2","cwd":"'"$D/src"'","tool_input":{"command":"cd ../.claude/worktrees/env && ls"}}'
u "a Bash command that names it from elsewhere" pre-bash.py '{"session_id":"u3","cwd":"/","tool_input":{"command":"git -C \"'"$DW"'/env\" log"}}'
u "a Bash command that goes to the folder first" pre-bash.py '{"session_id":"u11","cwd":"'"$D"'","tool_input":{"command":"cd .claude/worktrees && cat env/a.txt"}}'
u "one from a worktree beside it" pre-bash.py '{"session_id":"u12","cwd":"'"$DW"'","tool_input":{"command":"git -C env log"}}'
n=20; while IFS= read -r c; do n=$((n+1))
  u "from elsewhere: ${c//"$TMP"/}" pre-agent.py "$(python3 -c 'import json,sys; print(json.dumps({"session_id":sys.argv[1],"cwd":sys.argv[2],"tool_input":{"model":"opus","prompt":sys.argv[3]}}))' "u$n" "$TMP" "$c")"
done <<EOF
Work in $DW/env.
Look at \`$DW/env\`, then (**$DW/env**)
cd $D && cat .claude/worktrees/env/a.txt
cd $DW && cat env/a.txt
W=$DW; git -C \$W/env log
cat d/.claude/worktrees/env/a.txt
ls >$DW/env/build/o
git -C$DW/env log
EOF
u "an edit in it" pre-edit.py '{"session_id":"u4","cwd":"'"$D"'","tool_input":{"file_path":"'"$DW/env/a.txt"'"}}'
u "a subagent's brief that names it" pre-agent.py '{"session_id":"u5","cwd":"'"$D"'","tool_input":{"model":"opus","prompt":"Review .claude/worktrees/env now"}}'
E="$TMP/my proj/e"; mkdir -p "$TMP/my proj"; clone "$E"; git -C "$E" worktree add -q --detach "$E/.claude/worktrees/env" origin/main; ln -s "$TMP/my proj" "$HOME/p"; DW="$E/.claude/worktrees"
u "a quoted path with a space, from outside the clone" pre-bash.py '{"session_id":"u7","cwd":"/","tool_input":{"command":"git -C \"'"$DW"'/env\" log"}}'
u "an escaped space" pre-bash.py '{"session_id":"u8","cwd":"/","tool_input":{"command":"ls '"${DW/my proj/my\\\\ proj}"'/env"}}'
u "a path from ~" pre-bash.py '{"session_id":"u9","cwd":"/","tool_input":{"command":"cd ~/p/e/.claude/worktrees/env && ls"}}'
u "a path from \$HOME" pre-bash.py '{"session_id":"u10","cwd":"/","tool_input":{"command":"cd $HOME/p/e/.claude/worktrees/env && ls"}}'
DW="$D/.claude/worktrees"
T=$(cd "$DW/env" && python3 - "$PLUGIN/scripts" <<'PY'
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
from vsdlc_parts.app import basics
body = "\n".join("/.claude/worktrees/src/a/b/c/file%d.py" % i for i in range(20000))
raw = [json.dumps({"cwd": os.getcwd(), "tool_input": t}) for t in ({"file_path": "a", "content": body}, {"command": body}, {"command": "/a/b" * 100000})]
t = time.perf_counter()
for r in raw:
    basics.read_payload(r)
print("fast" if time.perf_counter() - t < 2 else "slow: %.1f s" % (time.perf_counter() - t))
PY
); eq "$T" fast "[U] a long file or command costs the mark no time that shows"
old; hook pre-bash.py '{"session_id":"u6","cwd":"'"$D"'","tool_input":{"command":"ls .claude/worktrees/other src"}}'; marked && bad "[U] a call that names another one" || ok "[U] a call that names another one"
eq "$(git -C "$DW/env" status --porcelain)" "" "[U] the mark is no change for git"
summary
