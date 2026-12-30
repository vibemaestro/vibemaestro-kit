"""The fixed values of the hooks' shared core: names, limits, texts and patterns."""
import re


# ── hằng số ────────────────────────────────────────────────────────────────────
CORE_NAME = "workflow-core.instructions.md"   # lõi quy trình: giao nguyên văn lúc mở phiên
COORDINATED_NAME = "coordinated-work.instructions.md"   # delivered after the core only in a coordinated session
PLUGIN_SKILLS = ("init-kb", "intake", "brainstorm", "spec", "plan", "ship")  # chỉ được nhắc khi thư mục skill CÓ MẶT (A7)
FLOW_ORDER = ("intake", "brainstorm", "spec", "plan", "ship")  # chuỗi lời nhắc luồng ở repo app, theo thứ tự làm
# (skill trùng việc của một plugin quy trình bên thứ ba → skill thay thế của ta): câu "không dùng X" chỉ có khi skill thay thế vừa kiểm là có mặt (A7)
PROCESS_SWAP = (("brainstorming", "brainstorm"), ("writing-plans", "plan"),
                ("finishing-a-development-branch", "ship"))
SANDBOX_ENV = ("INTENT_SLUG", "SEAT")                  # cả hai cùng có = phiên worker (in_sandbox); deprecated, leaves in the next release
ROLE_ENV = ("VIBEMAESTRO_ROLE", "worker")             # the worker switch: this variable holding exactly this value (in_sandbox)
OLD_PAIR_NOTE = ("Deprecated: this session is a worker session because INTENT_SLUG and SEAT are both set; that signal leaves "
                 "vibemaestro-sdlc in the next release. Whatever starts the session should set VIBEMAESTRO_ROLE=worker.")
OLD_PAIR_SYS = "vibemaestro-sdlc: deprecated worker signal INTENT_SLUG + SEAT (leaves in the next release); set VIBEMAESTRO_ROLE=worker"

# Trần nội dung MỖI chuỗi hook in ra là 10.000 ký tự (tài liệu hooks: "capped at 10,000 characters …
# each string measured on its own"). Giữ dưới 9.000 để chừa biên; ký tự tiếng Việt có dấu đếm theo ký tự.
BUDGET = 9000
GIT_TIMEOUT = 3
UNKNOWN_TTL = 300      # seconds a "could not tell" of the behind-origin check is reused in a session (repo_upstream)


PACK_LINES_MAX = 10      # rule-pack lines in one reminder, and their characters together; the rest are counted in one line
PACK_CHARS_MAX = 3000


# ── everyday mode (scripts/everyday.py chooses it) ─────────────────────────────────────────────────────────
EVERYDAY_CORE = "templates/everyday-core.md"
EVERYDAY_RULES = ("token-thrift.instructions.md",)   # the plugin rules everyday mode still delivers: not developer process
MODE_WHY = {"folder": 'this folder\'s .vibemaestro/sdlc.json sets "profile": "everyday"',
            "person": "the person's setting VIBEMAESTRO_PROFILE=everyday",
            "default": "this folder is not connected to a Git remote and is not a developer's repository"}
MODE_CHANGE = {"folder": 'for the developer flow, set "profile": "developer" in .vibemaestro/sdlc.json',
               "person": 'for the developer flow, connect the folder to GitHub, set "profile": "developer" in .vibemaestro/sdlc.json, '
                         'or set VIBEMAESTRO_PROFILE=developer',
               "default": 'for the developer flow, connect the folder to GitHub or set "profile": "developer" in .vibemaestro/sdlc.json'}


# ── the bare-launcher trap ─────────────────────────────────────────────────────────────────────────────
BATON_RULE = "batonrun.instructions.md"     # the warning belongs to this rule: off when the rule is disabled
LAUNCHER_NAMES = ("baton", "baton.py")      # <state-dir>/bin/baton, or python3 …/scripts/baton.py
LAUNCHER_SUBS = ("sign", "run", "go")       # the subcommands the allow rules name one by one
SHELL_OP_CHARS = "|&;<>()"
SHELLS = ("bash", "sh", "zsh", "dash", "ksh", "fish", "eval")   # a word of theirs that is not an option may be a command line
WRAPPERS = ("time", "env", "nohup", "nice", "timeout", "exec", "command", "sudo", "stdbuf", "xargs", "watch", "!")
KEYWORDS = ("do", "then", "else", "elif", "if", "while", "until", "{")   # they stand before a command word
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
PYTHON = re.compile(r"^python[0-9.]*$")
# the one-call baton: `<launcher> go - <args> <<'BATON_EOF'`, the script, then `BATON_EOF`
QUOTED_DELIM = re.compile(r"<<[ \t]*(?:'([A-Za-z_][A-Za-z0-9_]*)'|\"([A-Za-z_][A-Za-z0-9_]*)\")[ \t]*$")
BARE_DELIM = re.compile(r"<<[ \t]*[A-Za-z_][A-Za-z0-9_]*[ \t]*$")


PACK_WARN_MAX = 5


SCAFFOLD_BRANCH = "chore/kb-init"           # the branch the skill init-kb creates and pushes; kb.py base and the kb/ reminder look for these names only
SCAFFOLD_BRANCH_OLD = "chore/kb-khoi-tao"   # its old name: a branch pushed before the rename is still found
SCAFFOLD_PROBE = "kb/intent"                # the directory `kb.py new intent` needs; a tree entry exists once it holds a tracked file


# `kb_reminder` when this tree has no `kb/` but the scaffold branch carries it, by the repo's `language` (`vi` also for a config without the key)
SCAFFOLD_ON_BRANCH = {
    "en": "This tree has no `kb/` yet, but `kb/` is on the branch `%s`, which is not merged yet: merge that branch or switch to it. "
          "The scaffold is made, so do not scaffold it again.",
    "vi": "Cây này chưa có `kb/`, nhưng `kb/` đã nằm trên nhánh `%s`, chưa được gộp: hãy gộp nhánh đó hoặc chuyển sang nhánh đó. "
          "Khung đã dựng rồi, đừng dựng lại.",
}


# `kb_reminder` when this tree has no `kb/` but its upstream (`@{u}`) already has it: only the tree is behind, so pull; same keys as above
UPSTREAM_HAS_KB = {
    "en": "This tree has no `kb/` yet, but its upstream `%s` already has one: bring this tree up to date with `git pull --ff-only` "
          "(a pull follows this branch's upstream; if the branch has local commits and cannot fast-forward, run `git merge %s`) "
          "and do not scaffold `kb/` again, a second one would conflict with it.",
    "vi": "Cây này chưa có `kb/`, nhưng upstream của nó `%s` đã có: hãy cập nhật cây bằng `git pull --ff-only` "
          "(pull đi theo upstream của nhánh này; nhánh có commit riêng, không fast-forward được thì chạy `git merge %s`), "
          "đừng dựng `kb/` lại, bản thứ hai sẽ xung đột với bản đã có.",
}


# Skill directories the "Skills of the plugin" line leaves out on purpose (an old skill name that forwards to its new one for one release).
SKILLS_NOT_LISTED = ("coordinator-bootstrap", "history", "kit-feedback")   # an old name; skills the session start names itself


# ── SessionStart: the current-state index (B1.7 of the brain ladder) ───────────────────────────────
# A third command prints the index as a string of its own, so it never eats the `context` block's BUDGET. Only `startup` and
# `compact` (the owner's decision B): `resume` and `clear` were measured and proposed to the owner, not injected.
INDEX_SOURCES = ("startup", "compact")
HOOK_CAP = 10000            # the cap of one hook string, in characters
LABELS_MAX = 1000           # the list of unchecked labels appended to the index
LABELS_AFTER = 4.0          # seconds from the hook's start after which no label scan starts (each scan has a 2 s timer of its own)
INDEX_MAX_READ = 1 << 20    # an index larger than this is over the cap without being read
COMPARE_MAX_READ = 1 << 24  # a larger index is read this far only to tell whether the tree changed it (index_overlay)


CORE_MODES = ("core", "loi")        # `loi`: the hook argument's old name, still read (a session started before an update)
# Python is there (this hook runs) but Git is not: the machine check of the core hook (pyrun.sh says it when Python is missing too).
# Guidance, not fixed install steps: Claude proposes the way that fits the person's machine.
GIT_MISSING = ("vibemaestro: this machine has no Git. The kit needs Git to keep the history of the work. Tell the person, in their "
               "own language and in plain words without jargon: what is missing and why the kit needs it, how they can check (a new "
               "terminal and `git --version`), and the way to install it that fits this machine best. Ask before you install anything.",
               "vibemaestro: this machine has no Git; ask Claude how to set it up on this machine")


# ── SubagentStart ──────────────────────────────────────────────────────────────
# A subagent gets no SessionStart context (measured): this hook gives it a short core. The hooks.json matcher skips these types,
# which cannot edit the repo; the hook skips them too, so a matcher Claude Code reads differently costs nothing. Any other type,
# or none, gets the core: a subagent that writes code without it is the costly side of a doubt.
READ_ONLY_AGENTS = ("Explore", "Plan", "claude-code-guide", "statusline-setup", "vibemaestro-sdlc:researcher", "vibemaestro-sdlc:blind-grader")
SUBAGENT_CORE = "templates/subagent-core.md"
SUBAGENT_MAX = 3000                 # characters of the core a subagent gets: it is paid on every subagent the session starts


# ── vỏ fail-open ───────────────────────────────────────────────────────────────
# ── `/init` ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
# UserPromptSubmit (`init-hint.py`): a prompt that starts with `/init`, in a git work tree that lacks `kb/` or the project's brain, gets
# the kit's own setup added after CLAUDE.md. Only context: a hook cannot run a skill, the model does, through the skill's own checks.
INIT_PROMPT = re.compile(r"\s*/init(?:\s|$)")
BRAIN_TIMEOUT = 5      # seconds `brain doctor --path` may take; a brain that hangs is no brain step, never a stuck prompt
INIT_HEAD = {
    "en": "The person typed /init. Finish CLAUDE.md first, as /init does. Then set up what this kit needs for the project, in this order:",
    "vi": "Người dùng vừa gõ /init. Hãy viết xong CLAUDE.md trước, như /init vẫn làm. Rồi dựng những gì bộ công cụ này cần cho dự án, theo thứ tự:",
}
INIT_KB_STEP = {
    "en": "This repo has no `kb/` yet: run the skill `%s:init-kb` to scaffold it.",
    "vi": "Repo này chưa có `kb/`: chạy skill `%s:init-kb` để dựng khung.",
}
INIT_BRAIN_STEP = {
    "en": "This project has no brain yet: use the skill `vibemaestro-brain:brain` and open the project's brain with `brain claim`, as the Quick start of the brain's README does.",
    "vi": "Dự án này chưa có brain: dùng skill `vibemaestro-brain:brain` và mở brain của dự án bằng `brain claim`, như Quick start trong README của brain.",
}
