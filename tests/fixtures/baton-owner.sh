# shellcheck shell=bash
# =============================================================================
# The owner's dialog in the baton suites: a `sign --by owner` signs only with the record the plugin's guard hook writes
# (sourced AFTER lib.sh and ports.sh by the suites that sign as the owner; defines functions only)
# =============================================================================

# baton_isolate <plugin copy> — the owner's-dialog checks of baton.py read the machine around them: the managed settings (a
# sandbox pod holds a PermissionRequest hook there), the account's home from the password database, and every ancestor
# process. A suite must not depend on the machine it runs on, so the copy reads <copy>.isolate/managed-settings.json and the
# account home <copy>.isolate/account, and stops its ancestor walks at the suite's shell (on Windows that shell's Windows process
# id, in the copy's baton_parts/app/winproc.py too): only what a case starts is an ancestor.
# It also turns LINEAGE off (a case has no Claude Code process to bind a record to); fam_owner_lineage turns it back on. The
# machine mode policy is read at <copy>.isolate/no-policy/baton-mode, which never exists: a pod whose image sets one runs the
# suites as any machine does (tests/test-baton-mode-policy.sh points it at its own tree).
baton_isolate() {  # the copy's isolation from the machine, not a break
  local iso="${1%/}.isolate" me=$$; mkdir -p "$iso/account"
  [ "${OS:-}" != Windows_NT ] || me=$(cat "/proc/$$/winpid")
  python3 - "$1/scripts/baton.py" "$iso" "$me" "$1/scripts/baton_parts/app/winproc.py" <<'PY' || { bad "baton_isolate: a line to isolate was not found in $1"; return 1; }
import re, sys
p, iso, pid, wp = sys.argv[1:5]
w = open(wp, encoding="utf-8").read()
w, n = re.subn(r"(?m)^    chain = win_chain\(os\.getpid\(\), table, _win_info, bridge=_msys_bridge\(\)\)$",
               lambda _: "    chain = win_chain(os.getpid(), table, _win_info, B.SUITE_PID, bridge=_msys_bridge())", w)
if n != 1:
    sys.exit(1)
open(wp, "w", encoding="utf-8").write(w)
s = open(p, encoding="utf-8").read()
subs = ((r"(?m)^MANAGED_SETTINGS = .*$", 'MANAGED_SETTINGS = ("%s/managed-settings.json",)\nSUITE_PID = %s' % (iso, pid)),
        (r"(?m)^        return pwd\.getpwuid\(os\.getuid\(\)\)\.pw_dir$", '        return "%s/account"' % iso),
        (r"(?m)^            return win_profile\(\)$", '            return "%s/account"' % iso),
        (r"(?m)^        if pid <= 1:$", "        if pid <= 1 or pid == SUITE_PID:"),
        (r"(?m)^        if pid < 2:$", "        if pid < 2 or pid == SUITE_PID:"),
        (r"(?m)^LINEAGE = True ", "LINEAGE = False "),
        (r'(?m)^MODE_POLICY = ".*"$', 'MODE_POLICY = "%s/no-policy/baton-mode"' % iso))
for pat, new in subs:
    s, n = re.subn(pat, lambda _: new, s)
    if n != 1:
        sys.exit(1)
open(p, "w", encoding="utf-8").write(s)
PY
}

# guard_cmd <plugin> <dir> <state> <session> <command> — the plugin's guard hook (hooks.json's baton-guard.py) run as Claude Code
# runs it for the Bash call <command> from <dir>, mode BATON_ASK_MODE (default), plus BT_ENV: in a mode with a dialog it writes the
# record `sign --by owner` needs. BATON_ASK_AGENT=<id>: the call is a subagent's (the hook input names it). Prints the hook's
# decision (ask, deny, or nothing). BATON_ASK_DESC=<text>: the Bash call's description; BATON_ASK_REASON=<file>: the dialog's text goes there.
guard_cmd() {
  local p=$1 d=$2 st=$3 ses=$4 pl
  pl=$(python3 -c 'import json, sys
d, ses, mode, cmd, agent, desc = sys.argv[1:7]
print(json.dumps(dict({"session_id": ses, "permission_mode": mode, "cwd": d, "hook_event_name": "PreToolUse", "tool_name": "Bash",
                       "tool_input": dict({"command": cmd}, **({"description": desc} if desc else {}))}, **({"agent_id": agent} if agent else {}))))' \
       "$d" "$ses" "${BATON_ASK_MODE:-default}" "$5" "${BATON_ASK_AGENT:-}" "${BATON_ASK_DESC:-}")
  printf '%s' "$pl" | ( cd "$d" && cenv XDG_STATE_HOME="$st" ${BT_ENV[@]+"${BT_ENV[@]}"} python3 "$p/scripts/baton-guard.py" ) 2>/dev/null \
    | python3 -c 'import json, sys
t = sys.stdin.read().strip()
o = json.loads(t)["hookSpecificOutput"] if t else {}
if sys.argv[1]:
    open(sys.argv[1], "w", encoding="utf-8").write(o.get("permissionDecisionReason", ""))
print(o.get("permissionDecision", ""))' "${BATON_ASK_REASON:-}"
}
# owner_asked <plugin> <dir> <state> <session> <args after `sign`...> — guard_cmd for `python3 <plugin>/scripts/baton.py sign <args>`
owner_asked() {
  local p=$1 d=$2 st=$3 ses=$4; shift 4
  guard_cmd "$p" "$d" "$st" "$ses" "$(python3 -c 'import shlex, sys; print(shlex.join(["python3", sys.argv[1] + "/scripts/baton.py", "sign"] + sys.argv[2:]))' "$p" "$@")"
}
# mode_asked <plugin> <dir> <state> <session> <args after `mode`...> — guard_cmd for `python3 <plugin>/scripts/baton.py mode <args>`:
# the record a mode change needs, as the owner's click on the hook's dialog leaves it
mode_asked() {
  local p=$1 d=$2 st=$3 ses=$4; shift 4
  guard_cmd "$p" "$d" "$st" "$ses" "$(python3 -c 'import shlex, sys; print(shlex.join(["python3", sys.argv[1] + "/scripts/baton.py", "mode"] + sys.argv[2:]))' "$p" "$@")"
}
# typed <plugin> <dir> <state> <session> <baton args...> — guard_cmd for `python3 <plugin>/scripts/baton.py <args>`, its decision
# dropped: the hook's record that the main session typed this very call, alone in its Bash call, which `go --row` needs
typed() {
  local p=$1 d=$2 st=$3 ses=$4; shift 4
  guard_cmd "$p" "$d" "$st" "$ses" "$(python3 -c 'import shlex, sys; print(shlex.join(["python3", sys.argv[1] + "/scripts/baton.py"] + sys.argv[2:]))' "$p" "$@")" >/dev/null
}
# window_brain <dir> — a brain plugin at <dir> whose `windows --json` answers <dir>/windows.json (window_says): what a brain
# before windows stopped lowering signing answered is the case's input: today's has no such command (new bytes, not a break)
window_brain() {
  mkdir -p "$1/scripts"   # its file written from inside the directory: a fake, not a path the planner reads as the brain plugin's
  ( cd "$1/scripts" && printf 'import os, sys\nsys.stdout.write(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "windows.json")).read())\n' > brain.py )
}
# window_says <dir> <session> <the words it lowers, space separated> — the answer of window_brain's brain: W1 live, pinned by
# <session> a minute ago for an hour, with that scope; no word: no window
window_says() {
  python3 -c 'import json, sys, time
d, ses, lowers = sys.argv[1:4]
t = lambda n: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + n))
w = {"id": "W1", "status": "live", "lowers": lowers.split(), "excludes": [], "session": ses, "created": t(-60), "expires": t(3600)}
json.dump({"windows": [w] if lowers.split() else []}, open(d + "/windows.json", "w"))' "$1" "$2" "$3"
}

# charter_left <plugin copy> <state> <dir> [<row key>] — a focus charter for P8 as an older kit signed it from <dir> into <state>,
# before charters were removed: its record (acme/app, the kinds and Stops that kit allowed, a day ahead, the body digest computed as
# the kit computes every record's) and its `grant signed` line; with <row key> (`acme/app:kb/plans/c.md#b`), the `touches used`
# line that kit wrote when it merged that row under it. Prints the charter's id, c0ffee00c0ffee00.
charter_left() {
  (cd "$3" && cenv XDG_STATE_HOME="$2" python3 -B - "$1/scripts" "${4:-}" <<'PY'
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
import baton
at = lambda n: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + n))
root, key, _git = baton.project_root()
g = {"v": 1, "kind": "charter", "focus": "P8", "focus_sha256": "0" * 64, "repos": ["acme/app"],
     "kinds": ["baton", "workflow", "script", "test"], "max_stops": ["secrets"], "expires": at(86400), "dir": root, "dir_key": key,
     "id": "c0ffee00c0ffee00", "env": {}, "created": at(-3600), "session": "s-old"}
g["body_sha256"] = baton.item_digest(g)
g["signature"] = {"by": "owner", "dialog": "ab" * 16, "time": at(-3600), "body_sha256": g["body_sha256"]}
d = os.path.join(os.environ["XDG_STATE_HOME"], "vibemaestro", "baton")
os.makedirs(os.path.join(d, "grants"), mode=0o700, exist_ok=True)
json.dump(g, open(os.path.join(d, "grants", g["id"] + ".json"), "w"), indent=1, sort_keys=True)
baton.log_event(d, event="grant", result="signed", signed_by="owner", dir=root, output="%s %s" % (g["id"], g["body_sha256"]))
if sys.argv[2]:
    baton.log_event(d, event="touches", result="used", name="kit:merge-pr", args=["a merge of acme/app"], signed_by="charter:" + g["id"],
                    output=sys.argv[2])
print(g["id"])
PY
  )
}
