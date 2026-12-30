"""The fixed values of the runner."""
import re

OK, BAD_SCRIPT, ENV, REFUSED, UNDONE, UNKNOWN, EXISTS, PERMS, OWNER, USAGE, NOINPUT = 0, 1, 2, 3, 4, 5, 6, 7, 8, 64, 66
WAIT_UNMET = 9
OTHER_SDLC = 10
SIGNERS = ("owner", "coordinator-auto")
MODES = ("manual", "auto")
PHASES = ("rehearse", "run", "postcheck", "undo")
RUNS_KEPT = 200
# A failed post-check is read again after these waits (seconds): GitHub answers a read with the old state for a moment after a
# write (a post-check read the old PR head right after a successful update-branch). Only the post-check repeats;
# BATON_POSTCHECK_WAITS may shorten the schedule, never lengthen it (see postcheck_waits).
POSTCHECK_WAITS = (1, 2, 4, 8)
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*\Z")
HELP_TOPICS = ("act", "kinds", "kits", "modes", "permissions", "setup", "limits")
# `log --wait-names`: the main session's one wait for the scripts it delegated to a worker; within one Bash call
WAIT_MAX, WAIT_LOOKBACK, WAIT_POLL = 580, 300, 0.5
KIND_RE = re.compile(r"^[a-z0-9][a-z0-9-]*\Z")
# `kind:<name>`: the kinds a session runs with arguments only, no script to write. __NAME__ reads as the kind's name.
CALLABLE_KINDS = ("install-file", "settings-merge", "ci-rerun-failed")
DEPRECATED_KINDS = ("kubectl-exec", "remote-exec")       # `new --from` still writes them and says they leave in the next release
# go and a stale file: a Write and a `go` in one response leave the file seconds old (1.9-3.0 s measured); a Write that
# did not land leaves the older bytes. An older file, or one dated in the future, is refused unless `go --reuse`.
FRESH_SECONDS = 120
FUTURE_SLACK = 5
# go -: the script from stdin, stored once under <state>/stdin and run as a file. A baton is a few KiB; the
# size cap and STDIN_HARD keep a stray pipe or a burst from filling the state directory.
STDIN_MAX = 256 * 1024
STDIN_KEPT = 200
STDIN_KEEP_DAYS = 7                                    # a stored script this young stays: an exit-8 baton's owner commands name it
STDIN_HARD = 1000                                      # beyond the newest this many, every stored script goes, young or not
KIT_INPUTS = {"gh-write": "--spec"}                     # a kit baton whose input is a file the session writes: the same rule
KIND_INPUTS = {"settings-merge": 1}                     # a kind's argument (by position) that names a file the session writes
# Kit batons: `kit:<name>` names the plugin's own batons/<name>.sh. A kit baton is plugin code, the same bytes for every
# install of a version and denied to Edit by the permission snippet, so it alone may run one of the plugin's gates, in exactly the
# form TRUSTED_RUN, and BATON_PLUGIN_ROOT tells it where they are. Its binding also covers the batons directory (a versioned path),
# so a signature does not carry across an upgrade or to another copy of the same bytes.
KIT_RE = re.compile(r"^[a-z0-9][a-z0-9-]*\Z")
PLACES = ("kit", "kind", "project", "user")
PREFIX_WORD = re.compile(r"([A-Za-z][A-Za-z0-9_-]*):")
KEPT_NAME_MAX, KEPT_MAX, HEADER_READ = 64, 256 * 1024, 8 * 1024
PARAM_KEY = re.compile(r"[a-z][a-z0-9_]{0,31}\Z")
PARAM_TYPES = ("int", "sha40", "sha256", "name", "repo", "ref", "path", "url", "file", "input")
SECRET_KEY = re.compile(r"token|secret|passw|credential|apikey|api_key", re.I)
# A file or input value is copied under <state>/inputs and kept, so one whose bytes look like key material is refused before the
# copy: a secret is a path value, read where it is. The kinds name key material with little doubt: the leak scan's
# (gates/pr_sensitive.py) and a few more token shapes; its prose kinds (password=, bearer, a URL credential, long base64) are left
# out, since an input value is mostly prose. A token starts at TOKEN_START: after a byte that cannot be part of it, or right
# after an escape (`\nghp_…` in JSON, `%3Dghp_…`), so a word or a base64 blob holding the prefix is not one and each match has
# few starts (no quadratic scan of 1 MiB). Group 1 is the value: fewer than 4 distinct bytes in it is a placeholder
# (ghp_XXXX…), judged on the whole value so padding a real token does not hide it; a docs placeholder with a varied part
# (sk-ant-api03-xxxx…) is refused. A backstop, not the rule: a binary or re-encoded key passes, and so does a token glued to
# a byte that can be part of it (123ghp_…).
TOKEN_START = rb"(?:(?<![A-Za-z0-9_\-])|(?<=\\[nrt])|(?<=\\u[0-9A-Fa-f]{4})|(?<=%[0-9A-Fa-f]{2}))"
PARAMS_LINE_MAX, PARAMS_KEYS_MAX, VALUES_MAX, FILE_MAX, INPUTS_KEPT = 400, 12, 4096, 1 << 20, 200
BASENAME_MAX = 190                                      # <sha256>.<basename> stays within a 255-byte file name
LEAD_REFUSED = "-+:@=~%"                                # a value starting with one changes a word's meaning for git, gh, curl
WORD_RE = {"int": re.compile(r"(?:0|[1-9][0-9]{0,17})\Z"), "sha40": re.compile(r"[0-9a-f]{40}\Z"),
           "sha256": re.compile(r"[0-9a-f]{64}\Z"), "name": re.compile(r"[a-z0-9][a-z0-9_-]{0,99}\Z"),
           "repo": re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9][A-Za-z0-9._-]{0,99}\Z")}
PATH_CHARS = re.compile(r"[A-Za-z0-9._/@+-]+\Z")
REF_CHARS = re.compile(r"[A-Za-z0-9._/-]{1,200}\Z")
REF_SHADOWS = re.compile(r"(?:HEAD|[A-Z_]+_HEAD|AUTO_MERGE|BISECT_EXPECTED_REV|[0-9a-fA-F]{40}|[0-9a-fA-F]{64})\Z")
URL_RE = re.compile(r"https://([a-z0-9.-]+)(?::([1-9][0-9]{0,4}))?(/.*)?\Z")
DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
# Targets of a kept baton: patterns, `{key}` placeholders of these types; `X/**` covers X and what is under it
TARGET_TYPES = ("path", "under", "repo", "ref", "url", "name", "int", "sha40", "enum")
PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]{0,31})\}")
TARGET_SEP = " — "                                 # ` — `: prose follows, in a Targets value and in a plan line
LIST_LINES, LIST_WIDTH, ENTRY_MAX, CUT = 25, 260, 1536, 120
# A dependent plugin's kit: when sdlc ships no batons/<name>.sh, `kit:<name>` is batons/<name>.sh of another plugin of sdlc's
# own marketplace that declares the dependency. The registry is the one beside this copy
# (<plugins>/cache/<marketplace>/vibemaestro-sdlc/<version>), never CLAUDE_CONFIG_DIR or HOME, which a session sets; such a kit
# has the same checks, its binding covers its own batons/ and BATON_PLUGIN_ROOT is its root. A name both ship, or two dependent plugins ship, runs nowhere.
SDLC = "vibemaestro-sdlc"
REGISTRY_VERSION = 2
MAX_REGISTRY = 1 << 20
MAX_MANIFEST = 64 << 10
# the version directory of an install, as the launcher accepts sdlc's (baton-launcher.py INSTALL_DIR)
INSTALL_DIR = re.compile(r"^(?:(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)(?:-[0-9a-f]{12})?|[0-9a-f]{12}(?:-[0-9a-f]{8})?|unknown)\Z")
TRUSTED_GATE = r"gates/[A-Za-z0-9_]+\.py"
TRUSTED_RUN = re.compile(r'python3 -I -B "\$BATON_PLUGIN_ROOT/' + TRUSTED_GATE + r'"(?=[\s;|&)]|$)')
# Plugin scripts in a session baton: `"$BATON_PLUGIN_ROOT/scripts/<file>"` is the one way a session baton names its
# variable, only as the command a write() runs, as `bash` (.sh) or `python3 -I -B` (.py): never in rehearse, never as an
# argument. Every mention of the name in the text (comments and heredocs too) must be such a run. Rehearse wants the sha256 of
# each named file, as a whole word, in a plan line; the binding covers the real plugin root and every file under its scripts/
# (which holds no link), so a script or a sibling it calls that changed since signing, or another copy or version of the
# plugin, has no signature; scripts/ is hashed again when each phase ends. baton itself is not a tool of a baton.
PLUGIN_SCRIPT_RUN = re.compile(r'(?:bash "\$BATON_PLUGIN_ROOT/scripts/([A-Za-z0-9_-]+\.sh)"'
                               r'|python3 -I -B "\$BATON_PLUGIN_ROOT/scripts/([A-Za-z0-9_-]+\.py)")(?=[\s;|&]|$)')
PLUGIN_SCRIPTS_REFUSED = ("baton.py", "baton-launcher.py")
# Variables that make bash run code before the script, dropped from every phase.
SHELL_HOOKS = ("BASH_ENV", "ENV", "SHELLOPTS", "BASHOPTS", "CDPATH", "GLOBIGNORE", "PROMPT_COMMAND")
# Variables that point the tools elsewhere (another repository, host, config): their fingerprint is part of the binding, so a
# signature for one target does not run against another. Values are hashed, never stored.
STEERING = ("PATH", "HOME", "XDG_CONFIG_HOME", "GH_REPO", "GH_HOST", "GH_CONFIG_DIR", "GH_TOKEN", "GITHUB_TOKEN",
            "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG", "GIT_DIR", "GIT_WORK_TREE", "GIT_SSH", "GIT_SSH_COMMAND",
            "CLAUDE_CONFIG_DIR")         # plus every GIT_CONFIG_* and PYTHON* variable
LOG_FIELDS = ("time", "event", "name", "script", "binding", "args", "dir", "signed_by", "mode", "result", "undone", "output",
              "baton")                         # <prefix>:<name>@<sha256>, scratch@<sha256>; a line written before it has 12 fields

# Commands whose non-zero exit is normal: inside a pipeline under pipefail they stop a `set -e` script silently.
TOLERATED = ("diff", "grep", "egrep", "fgrep", "zgrep", "cmp")
PHASE_LINE = re.compile(r"^\s*PHASE=\$\{BATON_PHASE:-rehearse\}\s*$")
# `Each: <glob>` instead of Expect lines (the coordinator's conditions): for a kit baton whose number of
# writes is its input's (kit:gh-write, one write per op of a spec). Every plan line matches the glob whole and is not empty, and
# the rehearse prints exactly one PLAN-COUNT line, whose number the plan must have.
PLAN_COUNT = re.compile(r"^PLAN-COUNT ([0-9]+)$")

# A heuristic backstop for `Stops:`: a body line that looks like a stop category the header does not declare fails check.
# It catches an honest omission, not a determined disguise; known false positives are asserted in tests/test-baton.sh.
# git with its global options (`git -C dir push`); each option parses one way only, so a long line stays linear
GIT_OPT = (r"(?:-[Cc]\s+\S+|-[pP](?!\S)|--(?:git-dir|work-tree|namespace)\s+\S+"
           r"|--(?!(?:git-dir|work-tree|namespace)(?:\s|$))[\w-]+(?:=\S+)?)")
GIT = r"\bgit(?:\s+" + GIT_OPT + r")*\s+"
# git pointed at another repository: `-C`, `--git-dir` or `--work-tree` among its options, or a GIT_DIR=/GIT_WORK_TREE= prefix
GIT_ELSEWHERE = (r"(?:\bGIT_(?:DIR|WORK_TREE)=\S*\s+(?:[A-Za-z_]\w*=\S*\s+)*(?=git\s)"
                 r"|(?=\bgit(?:\s+" + GIT_OPT + r")*?\s+(?:-C\s|--git-dir|--work-tree)))" + GIT)
# a ref deleted by its value: the zero object id (SHA-1 or SHA-256) as the new value
ZERO_OID = r"[\"']?0{40}(?:0{24})?(?![0-9a-fA-F])"
# a file command that removes or moves (not `--rm`, not `git|docker|podman|npm rm`)
# the short options of `git branch`, so a combined `-Dq` or `-df` reads as flags and `--sort -refname` does not
BR_FLAGS = r"[acCdDfilmMqrtuv]"
REFS_NS = r"refs/(?:heads|tags|remotes|notes|replace|original|stash|namespaces|pull|bisect)\b"
REFS_PATH = r"(?:" + REFS_NS + r"|refs/?\*?[\"']?(?=[\s;|&)]|$))"
RM_WORD = r"(?<!-)(?<!git\s)(?<!docker\s)(?<!podman\s)(?<!npm\s)\b(?:rm|unlink|mv|truncate|shred|baton-trash)\b"
# a flagged branch delete names the kit that deletes a proven-merged GitHub branch without the owner
BRANCH_DELETE_LABELS = ("git push --delete|-d|:<ref>", "git update-ref -d|--delete", "git update-ref <ref> 0{40}",
                        "update-ref --stdin: delete <ref>|update <ref> 0{40}|<heredoc or file>", "git branch -D|-d -f|--delete --force",
                        "git -C|--git-dir|--work-tree|GIT_DIR=<dir> branch -d|-f|-M|-C|--delete|--force")
BRANCH_KIT_HINT = ("; a branch of a private GitHub repository (not a tag, not a rename) merged into its default branch at a "
                   "pinned head (the head in the default branch, or the head of its merged PR into it): "
                   "`kit:branch-delete repo= branch= head=` deletes it with no owner signature; one a local clone holds whole, "
                   "merged or not: `kit:branch-delete-recoverable repo= branch= head= clone=` (Stops recoverable-delete)")
# A Claude Code settings file: settings*.json (managed-settings.json) right under .claude, $CLAUDE_CONFIG_DIR or the managed
# directory, joined by `/` or written as path parts (`".claude", "settings.json"`, `".claude" / "settings.json"`). The guard
# (scripts/settings-guard.py) denies a plain-tool write that widens one; a baton's writes run where no hook sees them.
# a directory: `.claude`, CLAUDE_CONFIG_DIR, the managed one, or a variable named for it (`"$CLAUDE_DIR/settings.json"`); not
# `foo.claude` or `x-claude-code`
SETTINGS_DIR = (r"(?<![\w.-])(?:(?i:\.claude)|CLAUDE_CONFIG_DIR|(?i:claude-?code)"
                r"|\$\{?(?!CLAUDE_PLUGIN|CLAUDE_PROJECT_DIR\b)[A-Za-z_]*(?i:claude)\w*)\}?")    # a plugin's own root is not it
SETTINGS_FILE = r"(?i:(?:managed-)?settings[\w.*?\[\]{},-]*\.json)(?![\w.-])"           # a glob or `settings{,.local}.json` too
SETTINGS_PATH = (SETTINGS_DIR + r"[\"']?[\])]*[\"']?\s*(?:[/,]|\+\s*[\"']/)[/\s]*(?:\./)*[\"']?"  # `environ["…"], "…"`, `+ "/…"`
                 + SETTINGS_FILE)
# the path as one shell word: a quoted word may hold spaces and `$(…)`; unquoted, `$(…)` and quoted pieces with no space
# (`"$HOME/".claude`, `~/'.claude'`, `` `pwd` ``): a quoted piece with a space would reach into a `$(jq … "<path>")` read
SHELL_PIECE = r"(?:[^\s|;&<>()\"'`]|\$\([^()\n]*\)|\"[^\"\s]*\"|'[^'\s]*'|`[^`\s]*`)"
SETTINGS_WORD = r"(?:\"[^\"\n]*?|'[^'\n]*?|" + SHELL_PIECE + r"*?[\"']?)" + SETTINGS_PATH
WORD_END = r"[\"']?(?:\s+\d*[<>]&?\s*\S*)*\s*(?:#[^\n]*)?(?:$|[;|&)])"  # the last word: a redirection or a comment may follow
FILE_CMD = r"(?<![-\w.])(?:%s)(?![\w-])"                            # a command word (`/bin/rm` too, never `--rm`)
CODE_WRITE = (r"\bopen\([^\n]*?,\s*(?:mode\s*=\s*)?[\"'][rbt]*[wax+][rbtwax+]*[\"']"
              r"|\.open\(\s*(?:mode\s*=\s*)?[\"'][rbt]*[wax+][rbtwax+]*[\"']"
              r"|write_text|write_bytes|json\.dump\((?![^\n;]*?,\s*sys\.std)|(?<!stdout)(?<!stderr)\.write\(|\bos\.(?:replace|rename|remove|unlink|truncate)\(|\bshutil\.\w+\("
              r"|writeFile|appendFile|copyFile|createWriteStream|\bfs\.(?:rename|copy|unlink|rm)|file_put_contents")
SETTINGS_HELD_LABEL = "settings*.json or its .claude|$CLAUDE_CONFIG_DIR directory held in a name: X=|x = |${X:=}|for x in"
SETTINGS_HELD_HINT = ("; a later write through that name is not seen, so the name counts as one. A baton that only reads it: "
                      "declare it all the same, or name the path written out in the command that reads it, not through a "
                      "name (`OUT=$(jq . \"$HOME/.claude/settings.json\")`)")
STOP_HINTS = (                                     # (category, the label check names and the skill lists, the pattern)
    ("irreversible-delete", "gh repo|release delete", r"\bgh\s+(?:repo|release)\s+delete\b"),
    ("irreversible-delete", "kubectl … delete ns|pvc|pv",
     r"\bkubectl(?=\s)[^|;&\n]*\sdelete\s+(?:ns|namespaces?|pvc|persistentvolumeclaims?|pv|persistentvolumes?)\b"),
    # `:<ref>` quoted or forced too (`":$REF"`, `'+:<ref>'`): a refspec with no source deletes, whatever lease it carries
    ("irreversible-delete", "git push --delete|-d|:<ref>",
     GIT + r"push\b[^|;&\n]*(?:\s--delete\b|\s-d\b|\s[\"']?\+?:[^\s:\"']+)"),
    ("irreversible-delete", "gh api -X DELETE", r"\bgh\s+api\b[^|;&\n]*(?:-X\s*|--method[\s=]+)[\"']?(?i:DELETE)\b"),
    ("irreversible-delete", "git push --mirror", GIT + r"push\b[^|;&\n]*\s--mirror\b"),
    # a ref deleted without a push, in any repository: the remote's own directory is as writable as the clone
    ("irreversible-delete", "git update-ref -d|--delete", GIT + r"update-ref\b[^|;&\n]*\s(?:-d|--delete)\b"),
    ("irreversible-delete", "git update-ref <ref> 0{40}",               # the new value; a zero old value only asks "create"
     GIT + r"update-ref(?:\s+(?:-m\s+(?:\"[^\"]*\"|'[^']*'|\S+)|--[\w-]+(?:=\S+)?))*\s+\S+\s+" + ZERO_OID),
    # its input: a delete line seen anywhere, a `delete` piped in, or a heredoc or file the line lint cannot read
    ("irreversible-delete", "update-ref --stdin: delete <ref>|update <ref> 0{40}|<heredoc or file>",
     r"(?:^|[\s\"'(])(?:delete\s+[\"']?refs/|update\s+[\"']?refs/\S+\s+" + ZERO_OID + r")"
     r"|(?:\bdelete\b[^\n]*?|(?:<|(?<![^\s;&|(`])(?:/[\w./-]*/)?cat(?=[\s|)`]))[^;&\n]*?)\|\s*" + GIT + r"update-ref\b(?=[^|;&\n]*?\s--stdin\b)"
     r"|" + GIT + r"update-ref\b(?=[^|;&\n]*?\s--stdin\b)[^|;&\n<]*<"),
    ("irreversible-delete", "git branch -D|-d -f|--delete --force",
     GIT + r"branch\b(?:[^|;&\n]*\s-" + BR_FLAGS + r"*D" + BR_FLAGS + r"*\b|(?=[^|;&\n]*\s(?:-" + BR_FLAGS + r"*d" + BR_FLAGS
     + r"*\b|--delete\b))(?=[^|;&\n]*\s(?:-" + BR_FLAGS + r"*f" + BR_FLAGS + r"*\b|--force\b)))"),
    ("irreversible-delete", "git -C|--git-dir|--work-tree|GIT_DIR=<dir> branch -d|-f|-M|-C|--delete|--force",
     GIT_ELSEWHERE + r"branch\b[^|;&\n]*\s(?:-" + BR_FLAGS + r"*[dfMC]" + BR_FLAGS + r"*\b|--delete\b|--force\b)"),
    ("irreversible-delete", "git tag -d|--delete", GIT + r"tag\b[^|;&\n]*\s(?:-[A-Za-z]*d|--delete)\b"),
    # a ref file or a whole refs directory: `refs/<a git namespace>/…`, or a path ending in `refs`, `refs/` or `refs/*`
    ("irreversible-delete", "rm|unlink|mv|truncate|shred|baton-trash|find -delete|-exec rm|> … refs/",
     r"(?:" + RM_WORD + r"|\bfind\b(?=[^|;&\n]*\s(?:-delete\b|-exec\s+\S*\brm\b)))[^|;&\n]*(?<=[/\s\"'])" + REFS_PATH
     + r"|>\|?\s*[^\s|;&<>]*\b" + REFS_NS + r"/"),
    ("irreversible-delete", "packed-refs written: >|tee|sed -i|perl -i|dd of=|rm|mv|truncate|cp onto",
     r"(?:>\|?\s*|>>\s*|\btee\b[^|;&\n]*\s|\bdd\b[^|;&\n]*\bof=|\b(?:sed|perl)\b[^|;&\n]*\s(?:-[A-Za-z]*i|--in-place)[^|;&\n]*\s"
     r"|" + RM_WORD + r"[^|;&\n]*\s)[\"']?[^\s|;&<>]*packed-refs(?![\w.-])"
     r"|\b(?:cp|install|ln)\b[^|;&\n]*\s[\"']?[^\s|;&<>]*packed-refs[\"']?\s*(?:$|[;|&)])"),
    ("secrets", "gh secret", r"\bgh\s+secret\b"),
    ("secrets", "kubectl … secret", r"\bkubectl(?=\s)[^|;&\n]*\ssecrets?\b"),
    ("secrets", "vault kv|read|write|delete", r"\bvault\s+(?:kv|read|write|delete)\b"),
    ("security-boundary", "kind: Role|RoleBinding|ClusterRole…|NetworkPolicy|ValidatingAdmissionPolicy",
     r"\bkind:\s*(?:ClusterRole|ClusterRoleBinding|Role|RoleBinding|NetworkPolicy|ValidatingAdmissionPolicy\w*)\b"),
    ("security-boundary", "gh pr merge --admin",
     r"\bgh(?:\s+(?:-R|--repo)[\s=]+\S+)?\s+pr(?:\s+(?:-R|--repo)[\s=]+\S+)?\s+merge\b[^|;&\n]*\s--admin\b"),
    ("security-boundary", "private=false|visibility=public", r"\b(?:private=false|visibility=public)\b"),
    ("security-boundary", "--visibility public", r"--visibility[\s=]+public\b"),
    # the settings guard's Bash shapes, on one line: a redirection, a file command naming it, a copy onto it (or a settings
    # file into a .claude directory), dd of=, a download onto it, an in-place edit, git checkout|restore, code that names it
    # and writes; and the path as an argument of write() or of an interpreter whose program is a heredoc (a change it makes)
    ("security-boundary",
     "settings*.json under .claude|$CLAUDE_CONFIG_DIR written: >|tee|rm|mv|ln|cp|install|rsync|sd|dd|curl|wget -o"
     "|sed|perl|ruby|yq|awk -i|git checkout|code|a write() or interpreter argument",
     r"(?:>\|?|>>|&>>?)\s*" + SETTINGS_WORD
     + r"|(?:^|[;&|{(]|\b(?:then|do|else))\s*write\s+(?:\"[^\"\n]*\"|'[^'\n]*'|\S+)\s[^\n]*?" + SETTINGS_PATH
     + r"|\b(?:python[0-9.]*|node|ruby|perl|php|deno|bun)\b(?=[^|;&\n]{0,600}<<)[^|;&\n]{0,600}?" + SETTINGS_PATH
     + r"|" + FILE_CMD % "tee|sponge|truncate|rm|unlink|shred|baton-trash|mv|ln|patch|sd" + r"[^|;&\n]{0,600}?\s" + SETTINGS_WORD
     + r"|" + FILE_CMD % "cp|install|rsync" + r"[^|;&\n]{0,600}\s" + SETTINGS_WORD + WORD_END
     # into a .claude directory: a settings*.json, or a directory copied whole (cp, rsync)
     + r"|(?:" + FILE_CMD % "cp|install|rsync|mv|ln" + r"(?=[^|;&\n]{0,600}?(?i:settings)[\w.*?\[\]-]*\.json)|" + FILE_CMD % "cp|rsync"
     + r"(?=[^|;&\n]{0,600}?\s(?:-[A-Za-z]*[rRa]|--(?:recursive|archive)\b)))[^|;&\n]{0,600}\s[\"']?" + SHELL_PIECE
     + r"{0,300}?[\"']?" + SETTINGS_DIR + r"[\"']?/?" + WORD_END
     + r"|\bdd\b[^|;&\n]{0,600}\sof=" + SETTINGS_WORD
     + r"|\b(?:curl|wget)\b[^|;&\n]{0,600}?\s(?:-[A-Za-z]*[oO]|--output(?:-document)?)(?:=|\s*)" + SETTINGS_WORD
     + r"|" + FILE_CMD % "g?sed|perl|ruby|yq|g?awk" + r"(?=[^|;&\n]{0,600}\s(?:-(?![Mm])[A-Za-z0-9]*i|--in-?place))[^|;&\n]{0,600}?"
     + SETTINGS_PATH
     + r"|" + GIT + r"(?:checkout|restore)\b[^|;&\n]{0,600}?" + SETTINGS_PATH
     + r"|^(?=[^\n]*" + SETTINGS_PATH + r")[^\n]*?(?:" + CODE_WRITE + r")"),
    ("security-boundary", SETTINGS_HELD_LABEL,
     # shell: the value is the path word (`S="$HOME/.claude/settings.json"`), not a command reading it (`R="$(jq . …)"`) or a `${S:=…}` default
     r"(?<![\w$(,.=-])[A-Za-z_]\w*=\(?[\"']?" + SHELL_PIECE + r"{0,300}?" + SETTINGS_PATH
     + r"|\$\{\w+:?=[^}\n]{0,600}?" + SETTINGS_PATH
     # code: a call or a string that ends in the path (`p = os.path.join(…, ".claude", "settings.json")`, `p = f"{h}/…"`), or,
     # with a space after `=`, an operator, a list, a parenthesis or a template (`p = home / ".claude" / …`); not a read
     # (open, read, load, exists, isfile, stat): `x=y/z cmd <path>` and ``X=`cat <path>` `` are shell, not code
     + r"|(?<![\w$(,.=-])[A-Za-z_][\w.]*\s*(?::[^=\n]{0,80})?=(?!=)(?:\s*(?=[\w.]+\s*\(|[fFrRbB]{0,2}[\"'])"
     + r"|\s+(?=[\w.]+\s*[/+%\[]|[\[(`]))"
     + r"(?:(?!\b(?:open|read(?:_text|_bytes|lines?)?|loads?|exists|is_?file|stat|getsize|getmtime)\s*\(|\$\()[^;\n]){0,600}?"
     + SETTINGS_PATH
     + r"[\"'`)\]\s]*(?:(?:\.(?:expanduser|resolve|absolute)\(\)|%\s*[\w(][^;#\n]*)\s*)*(?:$|[;#])"
     + r"|\bfor\s+\w+\s+in\b[^;\n]*?" + SETTINGS_PATH),
    ("cluster-lane", "flux suspend", r"\bflux\s+suspend\b"),
    ("cluster-lane", "kubectl … drain|cordon", r"\bkubectl(?=\s)[^|;&\n]*\s(?:drain|cordon)\b"),
    ("history-rewrite", "git push --force|-f|+<ref>",
     GIT + r"push\b[^|;&\n]*(?:\s--force(?![-\w])|\s-[A-Za-z]*f[A-Za-z]*\b|\s\+[^\s+])"),
    ("history-rewrite", "git filter-branch|filter-repo", GIT + r"filter-(?:branch|repo)\b"),
    ("history-rewrite", "git push --mirror", GIT + r"push\b[^|;&\n]*\s--mirror\b"),
    ("money-org", "gh repo create|rename|transfer|archive", r"\bgh\s+repo\s+(?:create|rename|transfer|archive)\b"),
    ("money-org", "gh api /orgs/<org>/members|memberships|teams|billing|settings",
     r"\bgh\s+api\b[^|;&\n]*/orgs/[^/\s]+/(?:members|memberships|teams|billing|settings)"),
    ("publish", "--visibility public", r"--visibility[\s=]+public\b"),
    ("publish", "npm publish", r"\bnpm\s+publish\b"),
    ("publish", "gh gist create --public|-p", r"\bgh\s+gist\s+create\b[^|;&\n]*\s(?:--public|-p)\b"),
    ("publish", "private=false|visibility=public", r"\b(?:private=false|visibility=public)\b"),
)

# A privileged write outside write() runs in every phase: rehearse, sign and a plain `bash x.sh` would perform it before anyone
# approved it. check flags these commands outside write() and outside the functions that are only called through write().
# A heuristic like STOP_HINTS: a write behind a variable or another tool is not seen.
DRY_RUN = re.compile(r"\s--dry-run(?:=(?:server|client|true))?(?![\w=-])")    # on the masked command: a dry run is a read
METHOD = r"(?:-X\s*|--method[\s=]+)[\"']?"
PRIVILEGED = re.compile(r"(?:" + "|".join((
    r"gh(?:\s+(?:-R|--repo)[\s=]+\S+)?\s+(?:pr|issue|release|repo|secret|variable|label|gist|workflow|run)"
    r"(?:\s+(?:-R|--repo)[\s=]+\S+)?\s+(?:merge|create|edit|close|reopen|delete|comment|review|ready|set|rename|archive"
    r"|transfer|upload|enable|disable|rerun|cancel|run|update-branch)(?![\w-])",
    r"gh\s+api\b(?=[^|;&\n]*\s" + METHOD + r"(?i:POST|PATCH|DELETE|PUT)\b)",
    r"gh\s+api\b(?![^|;&\n]*\sgraphql\b)(?![^|;&\n]*\s" + METHOD + r"(?i:GET|HEAD)\b)"
    r"(?=[^|;&\n]*\s(?:-[fF]\S*|--(?:raw-)?field|--input)(?:\s|=|$))",
    r"gh\s+api\s+graphql\b(?=[^|;&\n]*(?i:mutation))",
    r"docker(?:\s+-{1,2}(?!-)[\w-]+(?:[=\s]+(?!-)\S+)?)*\s+(?:(?:image|manifest|compose)\s+)?push\b",
    r"docker\s+(?:buildx\s+)?(?:build|bake)\b[^|;&\n]*\s(?:--push\b|(?:--output|-o)[=\s]+\S*(?:type=registry|push=true))",
    r"claude\s+plugins?\s+(?:install|i|uninstall|remove|update|enable|disable|prune|autoremove|configure"
    r"|marketplace\s+(?:add|remove|update))\b",
    GIT[2:] + r"push\b",
    r"kubectl\b(?![^|;&\n]*\sauth\s+can-i\b)[^|;&\n]*?\s(?:apply|patch|delete|create|replace"
    r"|edit|scale|drain|cordon|label|annotate|rollout\s+(?:restart|undo|pause|resume))(?![\w-])",
    r"helm\s+(?:install|upgrade|uninstall|rollback)\b",
    r"flux\s+(?:suspend|resume|reconcile|delete|create)\b",
    r"baton-trash(?![\w-])",
)) + ")")
QUEUE_ID = re.compile(r"[0-9a-f]{16}\Z")

# shortcut: pack and a file value's copy hold directories by descriptor and check their owner and mode, which Windows has not;
# there they refuse with this line, upgrade by porting them with the brain's access checks (sd_problem, access_problem)
NOT_ON_WINDOWS = ("%s is not available on Windows in this version (it holds a directory by descriptor and checks its owner, "
                  "which Windows has not); nothing ran. A kit baton, and a baton run by its path with plain values, run there")
# The kit batons that run on Windows: their engine loads baton (whose subprocesses take every program from PATH, winproc's
# path_programs) or they have no Python engine. shortcut: every other kit (its engine a gate that does not load baton, or
# another plugin's) refuses there with KIT_NOT_ON_WINDOWS; upgrade by guarding those gates the same way, then list them here
WINDOWS_KITS = ("bootstrap", "permissions-upgrade", "branch-push", "label-create", "pr-update-branch", "workflow-dispatch")
KIT_NOT_ON_WINDOWS = ("%s does not run on Windows in this version: its engine may start a program found in the working "
                      "directory, where Windows looks first; nothing ran. These kit batons run there: %s")
