#!/usr/bin/env bash
# Purpose: install one file, byte for byte, into a directory that may be read-only
# Targets: <directory>/<the source's file name>
# Blast: that one file; the directory's mode changes for the copy and is put back
# Undo: removes the file only while it holds the planned bytes; the directory's mode is put back
# Pre: the source is a readable file, not named .mcp.json; the target is absent (other bytes there are refused, never overwritten); the directory is inside the project (the nearest directory from the working directory up that holds a .git, never a home or above) and not under a .git or .claude directory, the Claude Code config directory or the vibemaestro config or state directory
# Stops: none
# Usage: <source file> <directory>
# Expect: install *
#
# A baton script of kind install-file (BatonRun): run as is with `<launcher> go kind:install-file <source> <directory>` (no script
# to write), or written by `baton new __NAME__ --from install-file` to change it. The contract (the header above, the phases, the
# write() gate, check, rehearse, sign, run) is the one `baton new` writes without --from: its comments explain each part. Run the
# launcher bare, one command per call: <launcher> go __NAME__.sh <args>
# The plan carries what was read before the act: the source's sha256 and the directory's mode. The copy is mode 0444; it goes
# through a new file mktemp makes in the directory, so no predictable name there can be a link that leads elsewhere.
# Why `Stops: none`: an ordinary directory of the project only. Anywhere outside the project, settings, hooks, the project's MCP
# servers (.mcp.json), the launcher, the baton state and the vibemaestro config (a .git or .claude directory, the Claude Code
# config directory, the vibemaestro config and state directories) are a security boundary: this kind refuses them, and such a
# copy is a baton of its own with Stops: security-boundary, which the owner signs.
# `kind:install-file` keeps its positional arguments (`# Usage:`). A copy meant to be kept with `baton pack` declares
# `# Params:` instead, reads its values in a block of `P_<KEY>="$<n>"` lines and declares Targets as `{key}` patterns.
# bash 3.2 (macOS) runs this file: no associative arrays, no ${var,,}, no mapfile.
set -euo pipefail
PHASE=${BATON_PHASE:-rehearse}

# write <plan line> <command> [args...] — the one gate for every change. A change whose after-state shows late (a log line,
# a status) waits for it inside the command it runs, with a time limit, so the post-check is not a race.
write() {
  local plan=$1
  shift
  case "$PHASE" in
    rehearse)
      printf 'PLAN %s\n' "$plan"
      printf '%s\n' "$plan" >> "${BATON_WRITES:-/dev/null}"
      ;;
    run | undo)
      printf 'DO %s\n' "$plan"
      printf '%s\n' "$plan" >> "${BATON_WRITES:-/dev/null}"
      "$@"
      ;;
    *)
      printf 'write called in phase %s: %s\n' "$PHASE" "$plan" >&2
      return 70
      ;;
  esac
}

# ── arguments and reads: every phase runs them ──
if [ $# -ne 2 ]; then
  echo "usage: bash __NAME__.sh <source file> <directory>" >&2
  exit 64
fi
SRC=$1
DIR=${2%/}
case "$SRC" in /*) ;; *) SRC="$PWD/$SRC" ;; esac
case "$DIR" in /*) ;; *) DIR="$PWD/$DIR" ;; esac
case "${XDG_STATE_HOME:-}" in
  /*) STATE_BASE=$XDG_STATE_HOME ;;
  *) STATE_BASE="$HOME/.local/state" ;;
esac
case "${CLAUDE_CONFIG_DIR:-}" in
  /*) CLAUDE_DIR=$CLAUDE_CONFIG_DIR ;;
  *) CLAUDE_DIR="$HOME/.claude" ;;
esac
DEST="$DIR/$(basename "$SRC")"

sha_of() { python3 -I -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest())' "$1"; }
mode_of() { python3 -I -c 'import os,stat,sys; print(oct(stat.S_IMODE(os.stat(sys.argv[1]).st_mode))[2:])' "$1"; }
# real_path — links resolved, in lower case: a case-insensitive file system (macOS) reads .CLAUDE as .claude
real_path() { python3 -I -c 'import os,sys; print(os.path.realpath(sys.argv[1]).lower())' "$1"; }
# account_home — the home of the password database: the caller sets HOME, not this
account_home() {
  python3 -I -c 'import os
try:
    import pwd
    print(pwd.getpwuid(os.getuid()).pw_dir)
except Exception:
    print(os.path.expanduser("~"))'
}
# project_top — the project, links resolved: the nearest directory from the working directory up that holds a .git (git's
# location variables and a core.worktree would name another one); empty when there is none, or when it is HOME, the account's
# home or above one (a dotfiles repository)
project_top() {
  python3 -I -c 'import os, sys
d = os.path.realpath(os.getcwd())
while not os.path.lexists(os.path.join(d, ".git")):
    if os.path.dirname(d) == d:
        sys.exit()
    d = os.path.dirname(d)
for h in sys.argv[1:]:
    h = os.path.realpath(h).lower() if os.path.isabs(h) else ""
    if h and (h + os.sep).startswith(d.lower().rstrip(os.sep) + os.sep):
        sys.exit()
print(d)' "${HOME:-}" "$ACCOUNT_HOME"
}
ACCOUNT_HOME=$(account_home)
TOP=$(project_top)
# guarded — the directory (links resolved, case folded) is a security boundary this kind does not cross. In a checkout at
# <repo>/.claude/worktrees/<name> only the part below it is read for a .git or .claude, so it is a project like another; a .git
# planted anywhere else under .git or .claude makes no project there
guarded() {
  local d top base
  d=$(real_path "$DIR")
  top=$(printf '%s' "$TOP" | tr '[:upper:]' '[:lower:]')
  base=${top%/.claude/worktrees/*}
  if [ -n "$top" ] && [ "$base/.claude/worktrees/${top##*/}" = "$top" ]; then
    case "$base/" in
      */.git/* | */.claude/*) ;;
      *) case "$d/" in "$top"/*) d=${d#"$top"} ;; esac ;;
    esac
  fi
  case "$d/" in
    */.git/* | */.claude/*) return 0 ;;
  esac
  d=$(real_path "$DIR")
  for top in "$CLAUDE_DIR" "$STATE_BASE/vibemaestro" "${XDG_CONFIG_HOME:-${HOME:-}/.config}/vibemaestro" \
    "${HOME:-}/.config/vibemaestro" "$ACCOUNT_HOME/.config/vibemaestro"; do
    top=$(real_path "$top")
    case "$d/" in
      "$top"/*) return 0 ;;
    esac
  done
  return 1
}
# outside — the directory (links resolved, case kept: a case-sensitive disk holds proj and PROJ apart) is not inside the project
outside() {
  [ -n "$TOP" ] || return 0
  case "$(python3 -I -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$DIR")/" in "${TOP%/}"/*) return 1 ;; esac
  return 0
}
holds_src() { [ -f "$DEST" ] && [ ! -L "$DEST" ] && [ "$(sha_of "$DEST")" = "$(sha_of "$SRC")" ]; }
# with_dir_writable <command…> — the directory writable for one command, its mode put back whatever the command did
with_dir_writable() {
  local m rc=0
  m=$(mode_of "$DIR")
  chmod u+w "$DIR"
  "$@" || rc=$?
  chmod "$m" "$DIR"
  return "$rc"
}
copy_in() {
  local tmp
  tmp=$(mktemp "$DIR/.baton-new.XXXXXX") || return 1
  if cp "$SRC" "$tmp" && chmod 0444 "$tmp"; then
    if [ -e "$DEST" ] || [ -L "$DEST" ]; then          # appeared since the act looked: a link there would lead the mv elsewhere
      echo "REFUSE $DEST appeared during the copy" >&2
    elif mv -f "$tmp" "$DEST"; then
      return 0
    fi
  fi
  rm -f -- "$tmp"
  return 1
}
put_file() { with_dir_writable copy_in; }
drop_file() { with_dir_writable rm -f -- "$DEST"; }

# ── the act: every change through write() ──
act() {
  if [ ! -f "$SRC" ] || [ ! -r "$SRC" ]; then
    echo "REFUSE $SRC is not a readable file" >&2
    return 3
  fi
  if [ ! -d "$DIR" ]; then
    echo "REFUSE $DIR is not a directory" >&2
    return 3
  fi
  if guarded; then
    echo "REFUSE $DIR is under a .git or .claude directory, the Claude Code config, the vibemaestro config or the baton state:" \
      "a security boundary, a baton of its own with Stops: security-boundary" >&2
    return 3
  fi
  if outside; then
    echo "REFUSE $DIR is outside the project directory (the nearest one up from the working directory that holds a .git, never a home or above):" \
      "a write there is a baton of its own with Stops: security-boundary" >&2
    return 3
  fi
  if [ "$(basename "$SRC" | tr '[:upper:]' '[:lower:]')" = .mcp.json ]; then
    echo "REFUSE $DEST is .mcp.json, the project's MCP servers: a security boundary, a baton of its own with Stops: security-boundary" >&2
    return 3
  fi
  if holds_src; then
    echo "same $DEST (nothing to do)"
    return 0
  fi
  if [ -e "$DEST" ] || [ -L "$DEST" ]; then
    echo "REFUSE $DEST exists with other bytes" >&2
    return 3
  fi
  write "install $DEST sha256 $(sha_of "$SRC") (directory mode $(mode_of "$DIR"), kept)" put_file
}

# ── post-check: the source's bytes, read-only ──
postcheck() {
  holds_src && [ "$(mode_of "$DEST")" = 444 ]
}

# ── undo: removes only the planned bytes; the directory's mode is put back by the same helper ──
undo() {
  if holds_src; then
    write "remove $DEST" drop_file
  fi
  ! holds_src
}

case "$PHASE" in
  rehearse)
    act
    echo "VERDICT rehearse ok"
    ;;
  run)
    act
    echo "VERDICT run ok"
    ;;
  postcheck)
    postcheck
    echo "VERDICT postcheck ok"
    ;;
  undo)
    undo
    echo "VERDICT undo ok"
    ;;
  *)
    echo "unknown phase: $PHASE" >&2
    exit 64
    ;;
esac
