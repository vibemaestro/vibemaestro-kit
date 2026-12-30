#!/bin/bash
# =============================================================================
# Every skill or rule that tells the session to spawn a subagent names its model
# =============================================================================
# Run: bash tests/test-agent-models.sh
#
# A block of a skill or rule (one list item or one paragraph; frontmatter and code fences are skipped) that mentions spawning an agent must name an `agents.*` key of the config contract
# or a model alias next to the word `model`, so a new skill cannot silently drop the choice. Every `agents.*` key a skill or rule
# names must exist in the loader defaults, and the defaults must be one alias per job (review opus, search haiku, worker opus). A block
# that speaks of a review step and names the worker or search key is red: every round and the fix check run on agents.review_model.
# A spawn on agents.search_model names the plugin's own agent `vibemaestro-sdlc:researcher`, whose file grants read tools only (a missing
# or empty `tools` line would inherit every tool) and defaults to the default of agents.search_model. The agent design-reviewer has the
# read tools and Bash, no Edit, Write or Agent, and defaults to the default of agents.review_model. The agent blind-grader has Read
# alone, no shell and no search that could find the key of its round, and the same default.
# The checker runs on the real plugin, then on copies with one planted skill each: a spawn with no model must go red.
# Last, the hook on the Agent tool (hooks.json, run as Claude Code runs it): a general-purpose, `claude` or Explore call with no model
# is refused with the models by kind of work; any other call, and any broken input, passes in silence.
# =============================================================================
set -uo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SRC_ROOT=$(CDPATH= cd -- "$HERE/.." && pwd)
# shellcheck source=fixtures/lib.sh
. "$HERE/fixtures/lib.sh"

PLUGIN="$SRC_ROOT/plugins/vibemaestro-sdlc"
TMP=$(mktemp -d); TMP=$(cd "$TMP" && pwd -P)
trap 'rm -rf "$TMP"' EXIT
clean_env "$TMP"

# check <plugin dir> — one line per violation on stdout ("<file>:<line>: <reason>"); then "spawn-blocks N" (blocks that spawn)
CHECKER='
import glob, os, re, sys
sys.dont_write_bytecode = True
plugin = sys.argv[1]
sys.path.insert(0, os.path.join(plugin, "scripts"))
import sdlc_config as C
# what "tells the session to spawn an agent" looks like: any standalone word agent (not an agents.* key), a subagent, the
# Task tool, a worker (not worker_model, not worker-branch, not the value of VIBEMAESTRO_ROLE=worker), spawn, delegate, dispatch, a fresh context. Wide on purpose: a
# sentence that mentions an agent without spawning one is listed in NOT_SPAWN whole (whitespace collapsed), so a new mention, or
# a spawn added to a listed sentence, fails closed until someone decides which it is; a listed sentence no text has any more is
# reported too
SPAWN = re.compile(r"\bagents?\b(?!\.[a-z_*<])|\bsub-?agents?\b|\bTask tool\b|(?<!=)(?<!= )\bworkers?\b(?![-_])|\bspawn|\bdelegat"
                   r"|\bdispatch|fresh[- ]context|context mới", re.I)
NOT_SPAWN = (
    "What a subagent returns is a claim, not evidence: run the acceptance command again yourself before you believe it.",
    "This rule is for a session that owns the work and may edit files; a session or subagent working from a brief stops and asks about anything outside it.",
    # a GitHub workflow_dispatch run, the kit baton that makes one: no agent
    "`kit:workflow-dispatch` dispatches one `workflow_dispatch` run of a workflow of a private repository, on a branch:",
    "<launcher> go kit:workflow-dispatch --repo <owner/name> --workflow <file.yml> --ref <branch> [--input <key>=<value>]...",
)
# a review step (a round, a re-review, the fix check) runs on agents.review_model: a block that speaks of review and names the worker or
# search key is red, unless the key sits in a listed sentence that gives each job its own key
REVIEW = re.compile(r"\breview|\bfix check", re.I)
CHEAP = re.compile(r"\bagents\.(?:worker|search)_model\b")
REVIEW_OK = (
    "`vibemaestro-sdlc:researcher` (`agents.search_model`); code, products, unsure: `agents.worker_model`; review, grading: `agents.review_model`",
    "get agents.worker_model` (and `agents.review_model` for the review)",
)
used = set()
KEY = re.compile(r"\bagents\.([a-z_]+)\b")
ALIAS = re.compile(r"`(?:%s)`" % "|".join(C.MODEL_ALIASES))
ITEM = re.compile(r"^\s{0,6}(?:[-*]|\d+\.)\s")
ALONE = re.compile(r"^\s*(?:#{1,6}\s|\|)")                    # a heading or a table row is a block of its own

def blocks(path):
    lines = open(path, encoding="utf-8").read().split("\n")
    i = 0
    if lines and lines[0].strip() == "---":                     # frontmatter: a summary, not an instruction
        i = 1
        while i < len(lines) and lines[i].strip() != "---":
            i += 1
        i += 1
    cur, start, fence = [], 0, False
    for n in range(i, len(lines)):
        ln = lines[n]
        if ln.lstrip().startswith("```"):
            fence = not fence
            if cur:
                yield start, "\n".join(cur)
            cur = []
            continue
        if fence:
            continue
        if ALONE.match(ln):
            if cur:
                yield start, "\n".join(cur)
            yield n + 1, ln
            cur = []
            continue
        if not ln.strip() or ITEM.match(ln):
            if cur:
                yield start, "\n".join(cur)
            cur, start = ([ln], n + 1) if ln.strip() else ([], n + 1)
            continue
        if not cur:
            start = n + 1
        cur.append(ln)
    if cur:
        yield start, "\n".join(cur)

defaults = C.defaults()["agents"]
READS = {"Read", "Grep", "Glob", "WebFetch", "WebSearch"}      # no shell, no edit, no agent: what keeps the researcher read-only
KEYS = {"name", "description", "tools", "model"}                  # any other key may add tools (`memory` adds Write and Edit)
PLAIN = re.compile(r"(?!.*---)[a-z]+: (?:\"[^\"\\]*\"|[A-Za-z][^:#\"]*)$")
NAMED = re.compile(r"\bvibemaestro-sdlc:([a-z0-9-]+)")
# each agent file: its name, the most tools it may have, how the message names them, its extra keys, the config key of its model
AGENTS = (
    ("researcher", READS, "read tools only", set(), "search_model"),
    ("design-reviewer", {"Read", "Bash"}, "Read and Bash only", {"skills"}, "review_model"),
    ("blind-grader", {"Read"}, "Read only", set(), "review_model"),
)
for name, allowed, said_tools, extra, key in AGENTS:
    path = os.path.join("agents", name + ".md")
    head = {}
    if os.path.isfile(os.path.join(plugin, path)):
        parts = open(os.path.join(plugin, path), encoding="utf-8").read().split("---\n")
        lines = parts[1].splitlines() if len(parts) > 2 and not parts[0] else []
        # one shape only: each known key once, one plain or double-quoted value a line, no `---` in it (it ends the frontmatter early).
        # Claude Code loads a file it cannot read with the fields dropped, the tools line too
        keys = [ln.split(": ", 1)[0] for ln in lines]
        if all(PLAIN.match(ln) for ln in lines) and set(keys) <= KEYS | extra and len(keys) == len(set(keys)):
            head = dict(ln.split(": ", 1) for ln in lines)
    tools = {t.strip() for t in head.get("tools", "").split(",")}
    if head.get("name") != name or not tools <= allowed:
        print("%s: missing, not in the one allowed shape, or its tools are not a list of %s: %s" % (path, said_tools, sorted(tools)))
    if head.get("model") != defaults[key]:
        print("%s: its model is %s, the default of agents.%s is %s" % (path, head.get("model"), key, defaults[key]))
files = sorted(set(glob.glob(os.path.join(plugin, "skills", "**", "*.md"), recursive=True)
                   + glob.glob(os.path.join(plugin, "rules", "*.md"))
                   + glob.glob(os.path.join(plugin, "agents", "**", "*.md"), recursive=True)
                   + glob.glob(os.path.join(plugin, "commands", "**", "*.md"), recursive=True)))
spawns = 0
for f in files:
    rel = os.path.relpath(f, plugin)
    for start, text in blocks(f):
        for k in KEY.findall(text):
            if k not in defaults:
                print("%s:%d: names agents.%s, which is not a key of the config contract" % (rel, start, k))
        said = " ".join(text.split())
        rest = said
        for phrase in REVIEW_OK:
            if phrase in rest:
                used.add(phrase)
                rest = rest.replace(phrase, "")
        if REVIEW.search(KEY.sub("", rest)) and CHEAP.search(rest):                 # the key agents.review_model is no review step
            print("%s:%d: a review step names %s: every round and the fix check run on agents.review_model" % (rel, start, CHEAP.search(rest).group(0)))
        for phrase in NOT_SPAWN:
            if phrase in said:
                used.add(phrase)
                said = said.replace(phrase, "")
        if "agents.search_model" in rest and "`vibemaestro-sdlc:researcher`" not in rest:
            print("%s:%d: a search on agents.search_model does not name `vibemaestro-sdlc:researcher`" % (rel, start))
        for n in NAMED.findall(text):
            if not (os.path.isfile(os.path.join(plugin, "skills", n, "SKILL.md")) or os.path.isfile(os.path.join(plugin, "agents", n + ".md"))):
                print("%s:%d: names vibemaestro-sdlc:%s, which is no skill or agent of the plugin" % (rel, start, n))
        if not SPAWN.search(said):
            continue
        spawns += 1
        if not (any(k in defaults for k in KEY.findall(text)) or (re.search(r"\bmodel\b", text) and ALIAS.search(text))):
            print("%s:%d: spawns an agent without naming its model (an agents.* key or a model alias)" % (rel, start))
for phrase in NOT_SPAWN + REVIEW_OK:
    if phrase not in used:
        print("%s: no block has the listed sentence any more (drop it from that allowlist): %s" % ("NOT_SPAWN" if phrase in NOT_SPAWN else "REVIEW_OK", phrase))
print("spawn-blocks %d files %d" % (spawns, len(files)))
'
check() { python3 -I -B -c "$CHECKER" "$1"; }
viol() { printf '%s\n' "$1" | grep -v '^spawn-blocks ' || true; }
# the checker on a planted copy runs capped (fixtures/capped.sh: memory and time caps). red_has: it names <needle> (a cap hit is red too);
# green_on: a control that must stay clean (a cap hit is a failure there: an empty output would pass for clean).
red_has() {  # red_has <copy> <needle> <label>
  local o rc; o=$(capped check "$1"); rc=$?
  cap_red "$rc" "$3" && return
  has "$(viol "$o")" "$2" "$3"
}
green_on() {  # green_on <copy> <label>
  local o rc; o=$(capped check "$1"); rc=$?
  case "$rc" in 247|248) bad "$2 (a cap stopped the checker, rc $rc)"; return;; esac
  empty "$(viol "$o")" "$2"
}
plugin_copy() { local d="$TMP/$1"; mkdir -p "$d"; cp -R "$PLUGIN/skills" "$PLUGIN/rules" "$PLUGIN/scripts" "$PLUGIN/agents" "$d/"; printf '%s' "$d"; }
add_extra_skill() {  # add_extra_skill <copy> <body> — one more skill in the copy: the checker's input, not a break
  mkdir -p "$1/skills/planted"
  printf -- '---\nname: planted\ndescription: "Use when: a test plants it"\n---\n\n# planted\n\n%s\n' "$2" > "$1/skills/planted/SKILL.md"
}

echo "== the real plugin =="
OUT=$(check "$PLUGIN"); rc=$?
eq "$rc" 0 "the checker runs on the plugin (rc 0)"
empty "$(viol "$OUT")" "every skill and rule block that spawns an agent names its model, and every agents.* key named exists"
N=$(printf '%s\n' "$OUT" | sed -n 's/^spawn-blocks \([0-9]*\) files \([0-9]*\)$/\1/p')
F=$(printf '%s\n' "$OUT" | sed -n 's/^spawn-blocks \([0-9]*\) files \([0-9]*\)$/\2/p')
[ "${N:-0}" -ge 5 ] && ok "instrument: the checker sees the spawn sites (ship, plan, brainstorm, two rules: $N blocks)" || bad "instrument: only ${N:-0} spawn blocks seen; the trigger misses the known sites"
[ "${F:-0}" -ge 10 ] && ok "instrument: the checker reads the skills and the rules ($F files)" || bad "instrument: only ${F:-0} files read"
for p in skills/ship/SKILL.md:agents.review_model rules/before-ready.instructions.md:agents.review_model \
         skills/plan/SKILL.md:agents.worker_model skills/brainstorm/SKILL.md:agents.search_model \
         rules/workflow-core.instructions.md:agents.worker_model rules/workflow-core.instructions.md:agents.search_model \
         rules/workflow-core.instructions.md:agents.review_model; do
  has "$(cat "$PLUGIN/${p%%:*}")" "${p#*:}" "${p%%:*} names ${p#*:}"
done
for f in skills/ship/SKILL.md skills/plan/SKILL.md skills/brainstorm/SKILL.md rules/before-ready.instructions.md \
         rules/workflow-core.instructions.md; do
  T=$(cat "$PLUGIN/$f")
  has "$T" 'python3 "${CLAUDE_PLUGIN_ROOT}/scripts/sdlc_config.py" get agents.' "$f gives the full read command"
  has "$T" 'the same command with `--default`' "$f says what to do when the read fails (the plugin default)"
done
empty "$(grep -oE '`(opus|sonnet|haiku)`' "$PLUGIN/rules/before-ready.instructions.md" "$PLUGIN/skills/ship/SKILL.md" || true)" "the review model is the configured one: no fixed alias in the review texts other than fable for a high-risk change"
has "$(cat "$PLUGIN/rules/before-ready.instructions.md")" 'may run its review on `fable`' "the ready rule says a high-risk change may review on fable"

echo "== defaults: one alias per job =="
eq "$(cd "$TMP" && python3 "$PLUGIN/scripts/sdlc_config.py" get agents --root "$TMP")" '{"review_model": "opus", "search_model": "haiku", "worker_model": "opus"}' "no config: review opus, search haiku, worker opus (no Sonnet writes code)"
eq "$(python3 -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import sdlc_config as C; print(" ".join(C.MODEL_ALIASES))' "$PLUGIN/scripts")" "fable opus sonnet haiku" "the aliases are the four the Agent tool accepts, strongest first; no dated id"

echo "== the researcher file: read tools only, the search default =="
researcher() {  # researcher <name> <frontmatter lines> — a plugin whose only agent file is this one: the checker's input
  mkdir -p "$TMP/$1/agents"; cp -R "$PLUGIN/scripts" "$TMP/$1/"
  printf -- '---\nname: researcher\n%b---\n\nbody\n' "$2" > "$TMP/$1/agents/researcher.md"; printf '%s' "$TMP/$1"
}
RB="agents/researcher.md: missing, not in the one allowed shape, or its tools"
red_has "$(researcher ag-none 'model: haiku\n')" "$RB" "no tools line (every tool inherited) goes red"
red_has "$(researcher ag-empty 'tools: \nmodel: haiku\n')" "$RB" "an empty tools line goes red"
red_has "$(researcher ag-yaml 'description: Use it: now\ntools: Read\nmodel: haiku\n')" "$RB" "an unquoted value that is not valid YAML goes red"
red_has "$(researcher ag-memory 'tools: Read\nmodel: haiku\nmemory: project\n')" "$RB" "a key that adds tools (memory: Write and Edit) goes red"
red_has "$(researcher ag-twice 'tools: Read\ntools: Read, Grep\nmodel: haiku\n')" "$RB" "a key given twice goes red"
red_has "$(researcher ag-dashes 'description: a --- b\ntools: Read\nmodel: haiku\n')" "$RB" "--- in a plain value (the fields after it are lost) goes red"
red_has "$(researcher ag-qdashes 'description: "a --- b"\ntools: Read\nmodel: haiku\n')" "$RB" "--- in a quoted value goes red"
for t in Bash Edit Write Agent 'mcp__x__*'; do
  red_has "$(researcher "ag-${t%%_*}" "tools: Read, $t\nmodel: haiku\n")" "$RB" "the tool $t goes red"
done
red_has "$(researcher ag-model 'tools: Read\nmodel: opus\n')" "its model is opus" "a model other than the search default goes red"
red_has "$(researcher ag-nomodel 'tools: Read\n')" "its model is None" "no model (the session's own strong one) goes red"
O=$(capped check "$(researcher ag-good 'description: "Use it: now"\ntools: Read, Grep\nmodel: haiku\n')"); rc=$?
eq "$rc" 0 "control: the checker ran to its end"
hasnt "$O" "agents/researcher.md:" "control: read tools and the search default pass, a quoted value may hold a colon"

echo "== the design-reviewer file: read tools and Bash, the review default =="
reviewer() { mkdir -p "$TMP/$1/agents"; cp -R "$PLUGIN/scripts" "$TMP/$1/"  # as `researcher` above, for the other agent
  printf -- '---\nname: design-reviewer\n%b---\n\nbody\n' "$2" > "$TMP/$1/agents/design-reviewer.md"; printf '%s' "$TMP/$1"; }
DB="agents/design-reviewer.md: missing, not in the one allowed shape, or its tools"
red_has "$(reviewer dr-none 'model: opus\n')" "$DB" "design-reviewer: no tools line goes red"
for t in Edit Write NotebookEdit Agent 'mcp__x__*'; do
  red_has "$(reviewer "dr-${t%%_*}" "tools: Read, Bash, $t\nmodel: opus\n")" "$DB" "design-reviewer: the tool $t goes red"
done
red_has "$(reviewer dr-memory 'tools: Read, Bash\nmodel: opus\nmemory: project\n')" "$DB" "design-reviewer: a key that adds tools goes red"
red_has "$(reviewer dr-model 'tools: Read, Bash\nmodel: haiku\n')" "agents/design-reviewer.md: its model is haiku" "design-reviewer: a model other than the review default goes red"
O=$(capped check "$(reviewer dr-good 'tools: Read, Bash\nmodel: opus\nskills: "p:s"\n')"); rc=$?
eq "$rc" 0 "control: the checker ran to its end"
hasnt "$O" "agents/design-reviewer.md:" "control: read tools, Bash, the review default and a preloaded skill pass"

echo "== the blind-grader file: Read alone, the review default =="
grader() { mkdir -p "$TMP/$1/agents"; cp -R "$PLUGIN/scripts" "$TMP/$1/"  # as `researcher` above, for the third agent
  printf -- '---\nname: blind-grader\n%b---\n\nbody\n' "$2" > "$TMP/$1/agents/blind-grader.md"; printf '%s' "$TMP/$1"; }
GB="agents/blind-grader.md: missing, not in the one allowed shape, or its tools"
red_has "$(grader bg-none 'model: opus\n')" "$GB" "blind-grader: no tools line goes red"
for t in Bash Grep Glob Write WebFetch; do red_has "$(grader "bg-$t" "tools: Read, $t\nmodel: opus\n")" "$GB" "blind-grader: the tool $t goes red"; done
red_has "$(grader bg-model 'tools: Read\nmodel: haiku\n')" "agents/blind-grader.md: its model is haiku" "blind-grader: a model other than the review default goes red"
O=$(capped check "$(grader bg-good 'tools: Read\nmodel: opus\n')"); rc=$?
eq "$rc" 0 "control: the checker ran to its end"
hasnt "$O" "agents/blind-grader.md:" "control: Read alone and the review default pass"

echo "== planted skills: the checker must go red =="
d=$(plugin_copy spawn-no-model); add_extra_skill "$d" "1. Spawn a review agent on the PR head and read what it finds."
red_has "$d" "skills/planted/SKILL.md:" "a skill that spawns a review agent with no model goes red"
d=$(plugin_copy subagent-vi); add_extra_skill "$d" "- Đọc nhiều file thì giao agent đọc giúp rồi tóm tắt."
red_has "$d" "skills/planted/SKILL.md:" "a Vietnamese 'giao agent' with no model goes red"
d=$(plugin_copy unknown-key); add_extra_skill "$d" "1. Spawn a planning subagent on \`agents.plan_model\`."
red_has "$d" "agents.plan_model" "a skill that names a key the config contract lacks goes red"
d=$(plugin_copy cheap-review); add_extra_skill "$d" "1. Re-review a small fix on \`agents.worker_model\`."
red_has "$d" "a review step names agents.worker_model" "a skill that re-reviews a fix on the worker model goes red"
d=$(plugin_copy search-review); add_extra_skill "$d" "1. Run the fix check on \`agents.search_model\`."
red_has "$d" "a review step names agents.search_model" "a fix check on the search model goes red"
d=$(plugin_copy search-unnamed); add_extra_skill "$d" "1. Hand the big read to a subagent on \`agents.search_model\`."
red_has "$d" "does not name \`vibemaestro-sdlc:researcher\`" "a search that names no agent (it would run as general-purpose) goes red"
d=$(plugin_copy search-helper); add_extra_skill "$d" "1. Hand the sweep to a read-only helper on \`agents.search_model\`."
red_has "$d" "does not name \`vibemaestro-sdlc:researcher\`" "a search handed to a 'helper' (no spawn word) that names no agent goes red"
d=$(plugin_copy no-such-agent); add_extra_skill "$d" "1. Spawn the agent \`vibemaestro-sdlc:nobody\` on \`agents.review_model\`."
red_has "$d" "names vibemaestro-sdlc:nobody, which is no skill or agent" "an agent the plugin does not have goes red"
d=$(plugin_copy search-named); add_extra_skill "$d" "1. Hand the big read to \`vibemaestro-sdlc:researcher\` on \`agents.search_model\`."
green_on "$d" "control: a search that names the researcher and its key stays green"
d=$(plugin_copy other-item); add_extra_skill "$d" "1. Spawn a review agent on \`agents.review_model\`.
2. Then spawn a search agent over the repo."
red_has "$d" "skills/planted/SKILL.md:" "a second list item that spawns without a model goes red although the first names one"
n=0
for line in "Launch an agent to review the diff at the head SHA." "Use the Task tool to have another agent check the PR." \
            "Hand the sweep of the codebase to an Explore agent." "Ask a reviewer agent to read the final diff." \
            "Run a general-purpose agent over the repo." "Run two agents in parallel, one per task." \
            "Nhờ một agent khác review diff cuối." "Giao cho agent đọc toàn bộ thư mục." "Gọi agent để rà code." \
            "Delegate the inventory to a helper and keep the summary."; do
  n=$((n+1)); d=$(plugin_copy phrasing-$n); add_extra_skill "$d" "1. $line"
  red_has "$d" "skills/planted/SKILL.md:" "a planted spawn phrased '$line' with no model goes red"
done
for line in "Giao task cho worker đọc toàn bộ thư mục." "Hand each task to a worker and wait." \
            "Pass the diff to the agent who needs it, and let it review."; do
  n=$((n+1)); d=$(plugin_copy phrasing-$n); add_extra_skill "$d" "1. $line"
  red_has "$d" "skills/planted/SKILL.md:" "a planted spawn phrased '$line' with no model goes red"
done
d=$(plugin_copy allowlisted-plus-spawn)
python3 - "$d/rules/workflow-core.instructions.md" <<'PY'
import sys
p = sys.argv[1]; s = open(p, encoding="utf-8").read()
s = s.replace("before you believe it.", "before you believe it, then hand it to an agent to review.", 1)
open(p, "w", encoding="utf-8").write(s)
PY
OUTA=$(capped check "$d"); arc=$?; OUTA=$(viol "$OUTA")
if cap_red "$arc" "a spawn appended to an allowlisted sentence"; then :; else
has "$OUTA" "rules/workflow-core.instructions.md:" "a spawn appended to an allowlisted sentence goes red"
has "$OUTA" "NOT_SPAWN: no block has the listed sentence any more" "…and the allowlist entry it broke is reported as stale"
fi
d=$(plugin_copy table-row); add_extra_skill "$d" "| Step | Who |
|---|---|
| review | an agent on \`agents.review_model\` |
| search | an agent over the repo |"
red_has "$d" "skills/planted/SKILL.md:" "a table row that spawns cannot borrow the key of another row"
d=$(plugin_copy heading); add_extra_skill "$d" "## Review with an agent
Read \`agents.review_model\` first."
red_has "$d" "skills/planted/SKILL.md:" "a heading that spawns cannot borrow the key of the paragraph under it"
d=$(plugin_copy reference-file); mkdir -p "$d/skills/ship"; printf 'Spawn a review agent over the diff.\n' > "$d/skills/ship/reference.md"
red_has "$d" "skills/ship/reference.md:" "a spawn in a reference file of a skill is checked too"
d=$(plugin_copy alias-after); add_extra_skill "$d" "1. Spawn a review agent on the \`haiku\` model."
green_on "$d" "control: an alias before the word model counts"
d=$(plugin_copy with-key); add_extra_skill "$d" "1. Spawn a review agent on the configured review model (\`agents.review_model\`)."
green_on "$d" "control: a planted skill that names agents.review_model stays green"
d=$(plugin_copy with-alias); add_extra_skill "$d" "1. Spawn a search subagent with model \`haiku\`."
green_on "$d" "control: a planted skill that names a model alias stays green"
d=$(plugin_copy in-fence); add_extra_skill "$d" '```bash
echo "spawn a review agent"
```'
green_on "$d" "control: a spawn word inside a code fence is not an instruction"

echo "== the Agent hook: a call that names no model is refused =="
unset CLAUDE_CODE_SUBAGENT_MODEL CLAUDE_CODE_SUBAGENT_MODEL_FORCE
A="$TMP/hook app"; mkdir -p "$A/sub"; git_ -C "$A" init -q
HOOK=$(hook_cmds "$PLUGIN/hooks/hooks.json" PreToolUse Agent)
raw() { printf '%s' "$1" | (cd "$A" && CLAUDE_PLUGIN_ROOT="$PLUGIN" CLAUDE_PROJECT_DIR="${DIR:-$A}" bash -c "${HOOK:-true}" 2>&1); }   # raw <stdin>
call() { raw "{\"session_id\":\"s1\",\"hook_event_name\":\"PreToolUse\",\"tool_name\":\"Agent\",\"tool_input\":$1}"; }              # call <tool_input JSON>
why() { python3 -c 'import json, sys
t = sys.stdin.read().strip()
h = json.loads(t)["hookSpecificOutput"] if t else {}
print(h.get("permissionDecision", "pass"), h.get("permissionDecisionReason", ""))'; }
refused() { has "$(call "$1" | why)" "deny " "$2"; }
passes() { local o rc; o=$(call "$1"); rc=$?; eq "$rc:$o" "0:" "$2"; }
eq "$(printf '%s' "$HOOK" | grep -c .)" 1 "hooks.json runs one command before an Agent call"
O=$(call '{"description":"d","prompt":"count the files","subagent_type":"general-purpose"}' | why)
has "$O" "deny " "general-purpose with no model is refused"
has "$O" 'search, reading, summarising, measuring, listing: `sonnet`, or the agent `vibemaestro-sdlc:researcher` on `haiku`' "…and the reason names the model of a search"
has "$O" 'code, making a product: `opus`' "…and the model of code and products"
has "$O" 'review, grading: `opus`' "…and the model of a review"
refused '{"prompt":"p"}' "no agent type (it runs as general-purpose) is refused"
refused '{"prompt":"p","subagent_type":"claude"}' "claude, the other catch-all, is refused"
refused '{"prompt":"p","subagent_type":"Explore"}' "Explore, which takes the parent's model, is refused"
refused '{"prompt":"p","subagent_type":"Explore"}' "…every time, not once a session"
for t in explore 'General Purpose' general_purpose; do refused "{\"prompt\":\"p\",\"subagent_type\":\"$t\"}" "the spelling $t, which Claude Code takes too, is refused"; done
for m in haiku opus; do passes "{\"prompt\":\"p\",\"subagent_type\":\"general-purpose\",\"model\":\"$m\"}" "a call that names $m passes"; done
for t in fork Plan vibemaestro-sdlc:researcher my-agent; do passes "{\"prompt\":\"p\",\"subagent_type\":\"$t\"}" "the type $t with no model passes"; done
GP='{"prompt":"p","subagent_type":"general-purpose"}'
O=$(CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1 call "$GP"); eq "$O" "" "a forced subagent model (Claude Code drops the call's model, a refusal would loop) passes"
O=$(CLAUDE_CODE_SUBAGENT_MODEL=haiku call "$GP"); eq "$O" "" "a subagent model the user set passes"
O=$(CLAUDE_CODE_SUBAGENT_MODEL_FORCE=0 call "$GP" | why); has "$O" "deny " "…a FORCE that is off chooses nothing: refused"
O=$(CLAUDE_CODE_SUBAGENT_MODEL=inherit call "$GP" | why); has "$O" "deny " "…nor does the model inherit: refused"
O=$(cd "$A" && CLAUDE_PLUGIN_ROOT="$PLUGIN" bash -c "${HOOK:-true}" 2>&1 <&-); rc=$?
eq "$rc" 0 "an error inside the hook (no stdin to read): rc 0"; hasnt "$O" permissionDecision "…and no refusal"
for b in '' 'not json' '[]' '{}' '{"tool_input":"x"}' '{"tool_input":{"subagent_type":["general-purpose"]}}' '{"cwd":7,"tool_input":{"subagent_type":{}}}'; do
  O=$(raw "$b"); eq "$?:$O" "0:" "broken input <$b>: rc 0, nothing said"
done
agent_file() { mkdir -p "${1%/*}"; printf -- '---\nname: %s\n%b---\nBody.\nmodel: opus\n' "$2" "$3" > "$1"; }   # agent_file <path> <name> <more frontmatter>
agent_file "$A/.claude/agents/team/any.md" general-purpose 'description: d\n'
refused "$GP" "the repo's own general-purpose file with no model (the word is only in its body) is refused"
agent_file "$A/.claude/agents/team/any.md" general-purpose 'model: # none yet\n'
refused "$GP" "…also with a model line that holds only a comment"
agent_file "$A/.claude/agents/team/any.md" general-purpose 'model: haiku\n'
passes "$GP" "the repo's own general-purpose file that sets a model passes"
O=$(DIR="$A/sub" call "$GP"); eq "$O" "" "…also from a subfolder of the repo"
refused '{"prompt":"p","subagent_type":"Explore"}' "…and it speaks for its own name only"
agent_file "$A/.claude/agents/team/a.md" general-purpose 'description: d\n'
passes "$GP" "…also beside a second file of that name with no model"
rm -rf "$A/.claude"
git_ -C "$A" -c user.name=t -c user.email=t@t commit -q --allow-empty -m x; git_ -C "$A" worktree add -q "$TMP/wt" 2>/dev/null
mkdir -p "$TMP/shared"; agent_file "$TMP/shared/any.md" "'general-purpose' # ours" 'model : haiku\n'
mkdir -p "$A/.claude/agents"; ln -s "$TMP/shared" "$A/.claude/agents/shared"
passes "$GP" "…also in a linked folder, its name quoted and followed by a comment"
O=$(DIR="$TMP/wt" call "$GP"); eq "$O" "" "…also for a session in a worktree outside the checkout that holds the file"
agent_file "$HOME/.claude/agents/x.md" Explore 'model: haiku\n'
passes '{"prompt":"p","subagent_type":"Explore"}' "the user's own Explore file that sets a model passes"
rm -rf "$A/.claude" "$HOME/.claude"; mkdir -p "$A/.vibemaestro"
printf '{"schema": 1, "agents": {"worker_model": "fable", "search_model": "sonnet"}}' > "$A/.vibemaestro/sdlc.json"
O=$(call "$GP" | why); has "$O" 'code, making a product: `fable`' "the reason names the repo's own agents.worker_model"
has "$O" '`vibemaestro-sdlc:researcher` on `sonnet`' "…its agents.search_model for the researcher"
has "$O" 'review, grading: `opus`' "…and the default where the repo sets none"
printf '{"schema": 1, "hooks": "off"}' > "$A/.vibemaestro/sdlc.json"
passes "$GP" "hooks: off keeps the hook silent"

summary
