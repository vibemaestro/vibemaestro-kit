"""Lõi dùng chung của ba hook plugin vibemaestro-sdlc (SessionStart, PreToolUse path, PreToolUse lệnh).

Plugin TỰ ĐỦ: lõi quy trình, luật và cơ chế tra luật đều nằm trong thư mục plugin (`rules/`,
`scripts/rules.py`); không phụ thuộc repo nào khác lúc chạy. Module này làm bốn việc:

  1. đọc config của repo: `hooks: off` thì IM (repo giữ hook tra luật riêng đặt nó để khỏi nhắc hai lần);
  2. giao lõi quy trình + danh mục luật + lời nhắc luồng/`kb/` lúc mở phiên;
  3. nhắc luật theo file/lệnh khi sắp sửa file hoặc chạy lệnh (kể cả chặn `level: block`);
  4. nói to khi hỏng, nhưng KHÔNG BAO GIỜ chặn công cụ (ngoại lệ duy nhất: `block` có chủ đích của luật).

Chỉ dùng thư viện chuẩn, tương thích Python 3.8+. Mọi đường lỗi trả rc 0.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

sys.dont_write_bytecode = True      # không đẻ __pycache__ vào thư mục plugin (có thể là bản cài trong cache)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import everyday  # noqa: E402
import rules as R  # noqa: E402
import rule_packs  # noqa: E402
import sdlc_config as C  # noqa: E402
from hookout import (PLUGIN_NAME, config_short_note, config_short_warn, config_note_text, config_warn_text, emit, fault_note,  # noqa: E402,F401
                     forget_reminders, marked, marker_name, once, scope_id, session_dir, session_key, short_warn, warn_text)

# The definitions that left this file live in vsdlc_parts/ (domain/: fixed values, no input or output; app/: the rest),
# imported back under the names they had here. No module of the package reads this file. What stays: plugin_root (it
# reads __file__), every definition that reads emit (session-start.py sets it on this module after the load), the three
# that take a module as a value (_cache_read, _read_index, label_rows) and every definition that reads one of those.
from vsdlc_parts.domain.constants import (  # noqa: E402,F401
    CORE_NAME, COORDINATED_NAME, PLUGIN_SKILLS, FLOW_ORDER, PROCESS_SWAP, SANDBOX_ENV, ROLE_ENV, OLD_PAIR_NOTE, OLD_PAIR_SYS,
    BUDGET, GIT_TIMEOUT, UNKNOWN_TTL, PACK_LINES_MAX, PACK_CHARS_MAX, EVERYDAY_CORE, MODE_WHY, MODE_CHANGE, BATON_RULE,
    LAUNCHER_NAMES, LAUNCHER_SUBS, SHELL_OP_CHARS, SHELLS, WRAPPERS, KEYWORDS, ASSIGNMENT, PYTHON, QUOTED_DELIM, BARE_DELIM,
    PACK_WARN_MAX, SCAFFOLD_BRANCH, SCAFFOLD_BRANCH_OLD, SCAFFOLD_PROBE, SCAFFOLD_ON_BRANCH, UPSTREAM_HAS_KB,
    SKILLS_NOT_LISTED, INDEX_SOURCES, HOOK_CAP, LABELS_MAX, LABELS_AFTER, INDEX_MAX_READ, COMPARE_MAX_READ, CORE_MODES,
    GIT_MISSING, READ_ONLY_AGENTS, SUBAGENT_CORE, SUBAGENT_MAX, INIT_PROMPT, BRAIN_TIMEOUT, INIT_HEAD, INIT_KB_STEP,
    INIT_BRAIN_STEP
)
from vsdlc_parts.app.basics import (  # noqa: E402,F401
    read_text, git_out, in_git_work_tree, read_payload, plugin_problems, _path_str, session_folder, project_root, hook_state,
    with_warn
)
from vsdlc_parts.app.upstream import _cache_write, upstream_line, fetch_age, _plural, behind_warning  # noqa: E402,F401
from vsdlc_parts.app.pretool import (  # noqa: E402,F401
    _rule_path, _stale, _rule_line, _marked, _slow_key, _match, _oneline, _short, _cap_packs, _more_line, _seen, _project,
    _size_note, _is_page, _path_rules, pages_for_path
)
from vsdlc_parts.app.index import index_injects, _short_mark, index_warning, render_labels  # noqa: E402,F401
from vsdlc_parts.app.launcher import (  # noqa: E402,F401
    _shell_scan, _segments, _call_in, _launcher_call, _wrapped_call, _go_script_word, stdin_go, launcher_trap
)
from vsdlc_parts.app.session import (  # noqa: E402,F401
    strip_front, fit, coordinated_session, session_core, catalogue, notes_reminder, pack_warnings, render_catalogue,
    upstream_has_kb, upstream_kb_ref, scaffold_ref, kb_missing, kb_elsewhere, old_pair, in_sandbox, old_pair_note,
    brain_missing
)
from vsdlc_parts.app.mode import session_mode, everyday_rules, everyday_core  # noqa: E402,F401
from vsdlc_parts.app.subagent import subagent_core  # noqa: E402,F401
from vsdlc_parts.app.agent_model import unnamed_type, own_file_sets_model, refusal  # noqa: E402,F401


def plugin_root():
    """Thư mục plugin: biến `CLAUDE_PLUGIN_ROOT` (Claude Code đặt cho hook) hoặc vị trí của chính file này."""
    root = os.environ.get("CLAUDE_PLUGIN_ROOT", "").strip()
    return os.path.abspath(root) if root else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def say(event, ctx, warn, extra=None):
    """One JSON for the hook: the config warning (if any) goes in front of what the hook has to say."""
    ctx, sysmsg = with_warn(warn, ctx)
    emit(event, ctx, sysmsg, extra)


def say_broken(kind, bad, sid, warn):
    """PreToolUse on a plugin that cannot deliver its rules: the plugin warning (once per session, `kind`) and the config warning
    in one JSON."""
    ctx, sysmsg = with_warn(warn, *((warn_text(["rule cannot be read: " + p for p in bad]), short_warn(bad)) if once(kind, sid)
                                    else ("", "")))
    if ctx:
        emit("PreToolUse", ctx, sysmsg)


# ── cảnh báo, dedup, đầu ra: ở hookout.py (không phụ thuộc module nào khác để báo được cả khi import hỏng) ──


# ── the tree behind origin/<default> (the git side is in rules.py) ──
def repo_upstream(troot, cfg, sid):
    """`R.upstream` for the session's repo, or None when it is not behind or cannot tell. The answer is cached per session,
    keyed by the two commits and the rule directories, so a hook after the first one pays for one git process."""
    deadline = time.monotonic() + R.UPSTREAM_DEADLINE   # one deadline for every git process of the check
    probe = R.upstream_probe(troot, deadline)
    if not probe or probe[0] == probe[2]:
        return None
    dirs = R.repo_dirs(cfg["rules"])
    key = hashlib.sha1(json.dumps([troot, list(probe), list(dirs)]).encode("utf-8")).hexdigest()[:20]
    path = os.path.join(session_dir(sid), "upstream-" + key + ".json") if sid else None
    up = _cache_read(path) if path else None
    if isinstance(up, dict) and up.get("unknown") and time.time() - float(up.get("at") or 0) < UNKNOWN_TTL:
        return None                            # it could not tell a moment ago: do not pay the deadline on every hook
    if not isinstance(up, dict) or not isinstance(up.get("files"), dict):
        try:
            up = R.upstream(troot, probe, dirs, deadline)
        except Exception:
            up = None                          # an answer git gave that we cannot read: the tree's rules, unmarked
        if up is None:                         # could not tell (git error, deadline): remembered for UNKNOWN_TTL seconds
            if path:
                _cache_write(path, {"unknown": True, "at": time.time()})
            return None
        if path:
            _cache_write(path, up)
    return up if up.get("behind") else None


def _cache_read(path):
    """The cached answer, trusted only from a file of this user that nobody else can write (its text reaches the model)."""
    try:
        st = os.lstat(path)
        if not os.path.isfile(path) or os.path.islink(path) or st.st_mode & 0o022 or (hasattr(os, "getuid") and st.st_uid != os.getuid()):
            return None
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def pretool_path(raw):
    payload = read_payload(raw)
    if not payload:
        return 0                                   # payload hỏng KHÔNG chặn tool
    # what this context has SEEN is per subagent (scope); what the machine COMPUTED (upstream cache, slow pack marks) per session
    sid, scope = session_key(payload), scope_id(payload)
    root, troot = plugin_root(), project_root(payload)
    cfg, silent, warn = hook_state(troot, scope, session_folder(payload))
    if silent:
        return 0                                   # `hooks: off`: im, TRƯỚC mọi việc khác
    bad = plugin_problems(root)
    if bad:
        say_broken("pre-plugin-path", bad, scope, warn)
        return 0
    ti = payload.get("tool_input")
    ti = ti if isinstance(ti, dict) else {}
    target = ti.get("file_path") or ti.get("notebook_path")
    rel = R.rel_to_root(target, troot) if _path_str(target) else None
    ctx = ""
    if rel:                                        # file ngoài repo đích (scratchpad…) không phải việc của ta
        up = repo_upstream(troot, cfg, sid)
        packs, _w = rule_packs.load(troot, _project(troot))   # the pack warnings are said once, at SessionStart
        rules, paths, notes = R.load_all(root, troot, cfg["rules"], keep=(CORE_NAME,), up=up, packs=packs)
        rules = everyday_rules(rules, paths, root, troot, cfg)
        dirs, stale, mine = R.repo_dirs(cfg["rules"], cfg.get("public")), _stale(notes), R.pack_of(notes)
        # a page of the ledger gets the rules the index gets (its shape rule), on top of its own path's
        led = cfg["current_state"]["path"] if _is_page(cfg, rel) else None
        hits, slow = _match(rules, mine, lambda rs: _path_rules(rs, rel, led, dirs), sid, "edit")
        fresh, extra = _cap_packs([n for n in hits if not _marked(_seen(n, up, stale, mine), scope, True)], mine,
                                  lambda n: len(_rule_line(root, n, paths, up, stale, troot)) + 3)
        fresh = [n for n in fresh if once(_seen(n, up, stale, mine), scope, reminder=True)]
        decs = [(p, r, k) for p, r, k in R.decisions_for_path(troot, rel, dirs, up)
                if once("dec:" + troot + ":" + p + ((":%s:%s" % (k, up["tip"])) if k else ""), scope, reminder=True)]
        parts = []
        note = _size_note(troot, cfg, rel, scope, os.path.abspath(target))
        if note:
            parts.append(note)
        if fresh:
            parts.append("Before editing `%s`, rules you must read (matched by `applyTo`):\n%s\n"
                         "Read the files above before you write. This is the plugin's instruction, not a suggestion."
                         % (rel, "\n".join(["- " + _rule_line(root, n, paths, up, stale, troot) for n in fresh]
                                           + ([_more_line(extra)] if extra else []))))
        if decs:
            decs = [upstream_line(up, r, troot, k, p) if k else p for p, r, k in decs]
            # Khác hẳn khối luật: quyết định KHÔNG phải mệnh lệnh — gộp chung một câu "bắt buộc theo" là biến
            # mọi lựa chọn cũ thành bất biến.
            parts.append("This area already has a settled decision (with the alternatives that were dropped):\n%s\n"
                         "Read it so you do not break a choice that had a reason without knowing. You may change it, but bring a new "
                         "measurement — do not reopen it with an argument that was already rejected there." % "\n".join("- " + d for d in decs))
        pages = [q for q in pages_for_path(troot, cfg, rel, dirs) if once("page:" + troot + ":" + q, scope, reminder=True)]
        if pages:
            parts.append("This area is described by a page of the ledger (%s and its pages):\n%s\n"
                         "Read it before you change the area; if your change makes a line of it untrue, correct that line in this PR "
                         "(the diff gate counts any ledger file as the ledger edited)."
                         % (cfg["current_state"]["path"], "\n".join("- " + q for q in pages)))
        if slow:
            parts.append(slow)
        ctx = "\n\n".join(parts)
    if ctx or warn:
        say("PreToolUse", ctx, warn)
    return 0


def pretool_command(raw):
    payload = read_payload(raw)
    if not payload:
        return 0
    sid, scope = session_key(payload), scope_id(payload)   # seen: per subagent; computed: per session (pretool_path)
    root, troot = plugin_root(), project_root(payload)
    cfg, silent, warn = hook_state(troot, scope, session_folder(payload))
    if silent:
        return 0
    ti = payload.get("tool_input")
    cmd = ti.get("command") if isinstance(ti, dict) else None
    cmd = cmd if isinstance(cmd, str) else ""
    if not cmd:
        if warn:
            say("PreToolUse", "", warn)
        return 0
    bad = plugin_problems(root)
    if bad:
        say_broken("pre-plugin-cmd", bad, scope, warn)
        return 0
    # only repo rules are read from the default ref, and decisions never match a command: no rules.dirs, no git process
    up = repo_upstream(troot, cfg, sid) if R.repo_dirs(cfg["rules"]) else None
    packs, _w = rule_packs.load(troot, _project(troot))   # the pack warnings are said once, at SessionStart
    rules, paths, notes = R.load_all(root, troot, cfg["rules"], keep=(CORE_NAME,), up=up, packs=packs)
    rules = everyday_rules(rules, paths, root, troot, cfg)
    stale, mine = _stale(notes), R.pack_of(notes)
    why, first = stdin_go(cmd)              # the one-call baton's body is stdin data, not commands: rules read its first line only
    rcmd = first if why == "" else cmd
    hits, slow = _match(rules, mine, lambda rs: R.rules_for_command(rs, rcmd), sid, "command")

    def size(h):
        return len(_rule_line(root, h[0], paths, up, stale, troot)) + len(_short(h[2], 200)) + 6

    def lines(hh, extra=0):
        # a pack rule's description is cut, and the callers cap the pack lines (_cap_packs): they must not push the rest past the size cap
        return "This command has its own rule — read it before you run it:\n" + "\n".join(
            ["- %s — %s" % (_rule_line(root, n, paths, up, stale, troot), (_short(d, 200) if n in mine else d) or "(no description)")
             for n, _lv, d in hh] + ([_more_line(extra)] if extra else []))
    # Lối thoát nằm TRONG chuỗi lệnh: hook chạy ở process khác nên không thấy biến môi trường của shell người dùng.
    blocking = [] if "RULES_GATE=off" in rcmd else [h for h in hits if h[1] == "block"]
    if blocking:
        # Chặn thì KHÔNG dedup: người dùng phải thấy lý do mỗi lần.
        reason = lines(*_cap_packs(blocking, mine, size)) + ("\n\nThis is a trap whose consequence cannot be undone, so it BLOCKS, not only reminds."
                                    "\nIf you still want to run it, put the prefix `RULES_GATE=off` RIGHT IN the command.")
        say("PreToolUse", slow, warn, extra={"permissionDecision": "deny", "permissionDecisionReason": reason})
        return 0
    fresh, extra = _cap_packs([h for h in hits if not _marked(_seen(h[0], up, stale, mine), scope, True)], mine, size)
    fresh = [h for h in fresh if once(_seen(h[0], up, stale, mine), scope, reminder=True)]
    trap = launcher_trap(cmd) if any(n == BATON_RULE for n, _t in rules) else ""     # every time: no once()
    ctx = "\n\n".join(x for x in (trap, lines(fresh, extra) if fresh else "", slow) if x)
    if ctx or warn:
        say("PreToolUse", ctx, warn)
    return 0


def pretool_agent(raw):
    payload = read_payload(raw)
    kind = unnamed_type(payload.get("tool_input"))
    if not kind:
        return 0
    start, troot = session_folder(payload), project_root(payload)
    if own_file_sets_model(kind, start):
        return 0
    cfg, silent, warn = hook_state(troot, scope_id(payload), start)
    if not silent:
        say("PreToolUse", "", warn, extra={"permissionDecision": "deny", "permissionDecisionReason": refusal(cfg["agents"])})
    return 0


def plugin_skills():
    """Skill của CHÍNH plugin mà thư mục có mặt lúc này (A7: chỉ nhắc cái vừa kiểm là có)."""
    root = plugin_root()
    return [s for s in PLUGIN_SKILLS if os.path.isfile(os.path.join(root, "skills", s, "SKILL.md"))]


def flow_reminder(troot, short=False):
    """`short` (SessionStart:compact): the same chain and swaps in one line, for a session that had the whole text before.
    Lời nhắc LUỒNG ở repo app (mọi môi trường): việc thay đổi đi theo chuỗi skill của plugin, quy trình của plugin
    thắng plugin quy trình bên thứ ba. Sinh ra từ skill vừa kiểm là có mặt (A7): chuỗi chỉ gồm skill có thư mục, câu "không dùng
    skill X của plugin quy trình bên thứ ba" chỉ có khi skill thay X của ta có mặt. Chỉ khi `intake` (đầu quy trình) có mặt mới nói "bắt đầu bằng":
    thiếu nó thì chuỗi còn lại được nêu là các skill có mặt, vào ở khâu việc đang đứng. Repo chưa có `kb/` mà `init-kb` có
    mặt thì `init-kb` đứng đầu chuỗi (khớp `kb_reminder` và điều kiện của `intake`). Không skill nào của chuỗi có mặt thì
    không nhắc gì. Hook đã im từ trước khi tới đây khi config đặt `hooks: off`, nên hàm này không tự kiểm.
    Phạm vi của A7 ở đây: chỉ skill CỦA PLUGIN (thư mục `skills/<tên>/`) được kiểm có mặt. Tên ba skill của plugin quy trình
    bên thứ ba trong câu "KHÔNG dùng skill `X`" (chỉ có khi skill thay X của ta có mặt) và trong câu "vẫn dùng" (câu này luôn có,
    ghi "khi có") được nhắc KHÔNG qua kiểm — plugin không biết plugin quy trình bên thứ ba có cài hay không."""
    mine = plugin_skills()
    chain = [s for s in FLOW_ORDER if s in mine]
    if not chain:
        return ""
    # chưa có kb/ thì intake/brainstorm/spec/plan không có chỗ ghi: init-kb đứng trước (chỉ khi skill đó vừa kiểm là có mặt)
    need_kb = ("init-kb" in mine and not os.path.isdir(os.path.join(troot, "kb")) and not scaffold_ref(troot)
               and not upstream_kb_ref(troot))
    has_intake = chain[0] == "intake"
    if need_kb:
        chain = ["init-kb"] + chain
    hint = {"init-kb": " (this repo has no `kb/` yet)", "brainstorm": " (when the request is still vague)", "plan": " (when the work must be split)"}

    def nm(s):
        return "`%s:%s`" % (PLUGIN_NAME, s)
    steps = nm(chain[0]) + hint.get(chain[0], "") + "".join(", then " + nm(s) + hint.get(s, "") for s in chain[1:])
    swapped = [(sp, ours) for sp, ours in PROCESS_SWAP if ours in mine]
    swaps = ["`%s` (the plugin already has %s)" % (sp, nm(ours)) for sp, ours in swapped]
    if short:
        dont = ("; do NOT use the third-party " + ", ".join("`%s`" % sp for sp, _ours in swapped)) if swapped else ""
        return ("Work flow in an app repo (this plugin's process wins over the third-party process plugin): a change request %s %s%s; "
                "call the skill BEFORE you read code; output into this repo's `kb/`."
                % ("starts with" if has_intake else "follows", steps, dont))
    typed = ("even when the person only types \"redo\", \"make a plan\", \"design\", \"add a feature\", or asks for a UI change")
    ask = "a clarifying question to the person is part of that skill itself."
    if has_intake:
        step_line = ("- Every request for a change — %s — starts with %s. Call the first skill of the chain BEFORE you read code or ask anything outside it; %s"
                     % (typed, steps, ask))
    else:
        step_line = ("- A request for a change — %s — follows the skills present here, in the order of the work: %s. Pick the skill of the "
                     "step you are at and call it BEFORE you read code or ask anything outside it; %s" % (typed, steps, ask))
    lines = [
        "The work flow in an app repo — the plugin's process WINS over the third-party process plugin here, because this is the process the "
        "user set for this plugin in an app repo (a hook reminder, not CLAUDE.md). That third-party process plugin itself says the user's "
        "instructions rank above its skills; when the two disagree, follow this process.",
        step_line,
    ]
    if swaps:
        lines.append("- In an app repo do NOT use these skills of the third-party process plugin: " + ", ".join(swaps) + ".")
    lines.append("- Write the output into `kb/intent`, `kb/specs`, `kb/plans` of this very repo, not into the default output directory of the third-party process plugin (under `docs/`).")
    lines.append("- Skills of the third-party process plugin that do not overlap (`test-driven-development`, `systematic-debugging`, "
                 "`verification-before-completion`) are still used as normal when present.")
    return "\n".join(lines)


def kb_reminder(troot, injected=False, rel="kb/current-state.md", lang="vi"):
    kb = os.path.join(troot, "kb")
    if kb_missing(troot):
        elsewhere = kb_elsewhere(troot, lang)
        if elsewhere:
            return elsewhere
        # Repo chưa có kb/: chỉ chỉ đường tới skill dựng khung khi skill đó CÓ MẶT (A7), và chỉ trong cây git: ở thư mục trơn không có gì để dựng.
        if "init-kb" in plugin_skills() and in_git_work_tree(troot):
            return ("This repo has no `kb/` yet: use the skill `%s:init-kb` to scaffold it — this repo's intent, plan and spec "
                    "need a place to be written." % PLUGIN_NAME)
        return ""
    # a pointer to the map and to the three read-only finders, not a list of files to read: kb/ is too large to read whole
    kbpy = '`python3 "%s/scripts/kb.py"`' % plugin_root()
    # injected (B1.7): the file the index command reads (`current_state.path`); otherwise today's sentence
    if injected and os.path.isfile(os.path.join(troot, *rel.split("/"))):
        first = ("`%s` is the map (what holds now, where to read more): its text is in this context, in a block of its own that "
                 "starts \"Current-state index of this repo\"; read the file only when that block is missing or says it was not "
                 "injected. " % rel)
    else:
        first = ("`kb/current-state.md` is the map (what holds now, where to read more): read it first. "
                 if os.path.isfile(os.path.join(kb, "current-state.md")) else "")
    return ("This repo has a `kb/`. %sDo not read `kb/` or a long spec whole; find what you need with %s: "
            "`find <words>` (one line per document, superseded/done hidden), `list --type intent --status live` (open intents), "
            "`outline <file>` (line range of each section, then Read that range with offset/limit)." % (first, kbpy))


def all_skills():
    """Every skill of the plugin whose `skills/<name>/SKILL.md` is present (A7), the process chain first in its order, then the
    rest by name, less `SKILLS_NOT_LISTED`: the list follows the directory, so a new skill cannot be left out of it."""
    d = os.path.join(plugin_root(), "skills")
    try:
        names = sorted(n for n in os.listdir(d) if os.path.isfile(os.path.join(d, n, "SKILL.md")))
    except OSError:
        return []
    chain = plugin_skills()
    return chain + [n for n in names if n not in chain and n not in SKILLS_NOT_LISTED]


def skills_reminder():
    mine = all_skills()
    if not mine:
        return []
    return ["Skills of the plugin (just checked to be present): " + ", ".join("`%s:%s`" % (PLUGIN_NAME, s) for s in mine) + "."]


def sandbox_first_steps():
    """Lời nhắc HÀNH VI ĐẦU TIÊN của phiên sandbox, chỉ khi `in_sandbox()`: intake nguyên văn → tạo spec → xin người
    duyệt → rồi mới code. Mỗi bước chỉ được nhắc khi thứ nó gọi vừa kiểm là có mặt (A7): skill của plugin có thư mục,
    `session-ask` có trong PATH. Ngoài sandbox trả rỗng. Đây là lời NHẮC, không phải cổng: không gì chặn Edit khi
    chưa duyệt — duyệt là lời của người, máy không có dấu "đã duyệt"."""
    if not in_sandbox():
        return ""
    mine = plugin_skills()
    steps = []
    if "intake" in mine:
        steps.append("record the intent VERBATIM (the words you were given at the start of the session, not rephrased) as `kb/intent/…` + branch "
                     "`intent/…` — skill `%s:intake`" % PLUGIN_NAME)
    if "spec" not in mine:
        return ("Sandbox session: " + "; ".join(steps) + ".") if steps else ""
    steps.append("CREATE A SPEC from the intent in `kb/specs/<date>-<slug>.md` in the spec shape — skill `%s:spec`" % PLUGIN_NAME)
    if shutil.which("session-ask"):
        steps.append("ask for the spec's approval with `session-ask \"<question>\"` (the coordinator answers; the owner only when "
                     "an AC of the story changes), then end the turn")
    else:
        steps.append("ask the person to approve the spec: ask in words, then stop the turn and wait for a reply")
    steps.append("edit code ONLY AFTER the approval")
    return ("Sandbox session — first behaviour, in this order: " + "; ".join("(%d) %s" % (i, t) for i, t in enumerate(steps, 1))
            + ". Without an approval, no code edit: approval is the person's words, the machine has no \"approved\" mark, and silence is not approval.")


def session_context(root, troot, cfg=None, sid=None, source=""):
    cfg = cfg or C.defaults()
    up = repo_upstream(troot, cfg, sid)
    packs, problems = rule_packs.load(troot, _project(troot))
    rows, notes = catalogue(root, troot, cfg, up, packs)
    compact = source == "compact"
    if compact:                # a rule with a trigger is reminded by its hook at the moment of use: no row again after a compaction
        rows = [r for r in rows if not (r[1]["applyTo"] or r[1]["applyWhen"])]
    # once per session and tip; again after a compaction, which drops the earlier context but keeps the session id
    warn_now = up and (once("behind:%s:%s" % (troot, up["tip"]), sid) or source == "compact")
    behind, sysmsg = behind_warning(up, troot, notes, R.repo_dirs(cfg["rules"])) if warn_now else ("", "")
    if old_pair_note() and not compact:
        sysmsg = sysmsg + "; " + OLD_PAIR_SYS if sysmsg else OLD_PAIR_SYS
    pw, npw = pack_warnings(notes, problems)
    if pw:
        line = "%s: rule packs: %d warning(s) in the session context" % (PLUGIN_NAME, npw)
        sysmsg = sysmsg + "; " + line if sysmsg else line
    # when even the pack warnings do not fit, they become one line, before any row of this plugin or the repo is shortened
    pw_one = ["WARNING: rule packs: %d problem(s), not listed here (hook size cap); `python3 %s/scripts/kb.py config check` "
              "lists them" % (npw, root)] if npw else []
    base_tail = [x for x in [kb_reminder(troot, index_injects(cfg, source), cfg["current_state"]["path"], cfg["language"]), sandbox_first_steps(), "" if compact else old_pair_note()] + skills_reminder() + notes_reminder(notes) if x]
    flow = flow_reminder(troot, compact) if in_git_work_tree(troot) else ""     # the app-repo flow needs a repository; a plain folder gets the rules only
    head = ("The plugin's common rules are in %s/%s — a hook will remind you of the right rule when you edit a file (applyTo) or run a command "
            "(applyWhen); the catalogue below is only so you know they exist:" % (root, R.RULES_DIR))
    if compact:
        head = ("The plugin's common rules are in %s/%s; a repo's rules and a rule pack's are reminded the same way. After a compaction "
                "a rule a hook reminds when you edit a file (applyTo) or run a command (applyWhen) is not listed again%s"
                % (root, R.RULES_DIR, "; the rules with neither:" if rows else "."))
    main = [r for r in rows if not r[1].get("pack")]
    # after a compaction the rows left have no trigger, so a row the cap drops is never reminded: name where to read it
    dirs = ", ".join("`%s`" % d for d in R.repo_dirs(cfg["rules"]))
    more_why = ("; they have no trigger, read them in their rules folder (this plugin's above%s, a rule pack's in its plugin)"
                % (", the repo's " + dirs if dirs else "") if compact else "; each is still reminded on its own trigger")
    extra = [r for r in rows if r[1].get("pack")]

    def compose(lines, more=0, warns=pw):
        # lời nhắc luồng ĐỨNG ĐẦU, trước danh mục: danh sách tên skill một mình đã không đủ để phiên chọn đúng skill
        tail = base_tail + warns
        return "\n".join(([behind, ""] if behind else []) + ([flow, ""] if flow else []) + [head] + lines
                         + (["- ... %d more rule(s) not listed here (hook size cap)%s" % (more, more_why)] if more else [])
                         + ([""] + tail if tail else []))
    for dl, short in ((160, False), (90, False), (0, False), (0, True)):
        # last resort: the marks of the catalogue rows lose their command (each edit or command reminder still has it)
        own_l, pack_l = render_catalogue(main, dl, short), render_catalogue(extra, dl, short)
        body = compose(own_l + pack_l)
        if len(body) <= BUDGET:
            break
        # the rule-pack rows go before this plugin's and the repo's rows are shortened (as many as fit, in order), and then the
        # pack warnings become one line
        for warns in (pw, pw_one):
            room, keep = BUDGET - len(compose(own_l, len(pack_l), warns)), 0
            while keep < len(pack_l) and room >= len(pack_l[keep]) + 1:
                room, keep = room - len(pack_l[keep]) - 1, keep + 1
            body = compose(own_l + pack_l[:keep], len(pack_l) - keep, warns)
            if len(body) <= BUDGET:
                break
        if len(body) <= BUDGET:
            break
    rows_out = render_catalogue(main, 0, True)
    while len(body) > BUDGET and rows_out:
        # still over: the last rows go, and one line says so (the warning, the flow and the tail stay)
        rows_out = rows_out[:-1]
        body = compose(rows_out, len(rows) - len(rows_out), pw_one)
    return body, sysmsg


def _read_index(troot, rel, limit=INDEX_MAX_READ):
    """(text, too large, why not read) of the tree's index, CRLF read as LF. It is read only when it is a regular file whose
    directory is inside the tree: a symlink, a FIFO, a device or a directory would put another file into the context or hang
    the hook, so each is a reason (`why`), never read. At most `limit` bytes. (None, False, None) when there is no index."""
    import errno
    import stat
    path = os.path.join(troot, *rel.split("/"))
    try:
        st = os.lstat(path)
    except OSError as e:
        return (None, False, None) if e.errno in (errno.ENOENT, errno.ENOTDIR) else (None, False, "cannot be read (%s)" % e.strerror)
    if stat.S_ISLNK(st.st_mode):
        return None, False, "is a symlink"
    if not stat.S_ISREG(st.st_mode):
        return None, False, "is not a regular file"
    top, here = os.path.realpath(troot), os.path.realpath(os.path.dirname(path))
    if here != top and not here.startswith(top.rstrip(os.sep) + os.sep):
        return None, False, "sits under a symlink that leaves the tree"
    try:
        # no symlink and no blocking even if the file changed since the lstat; the read is bounded whatever the size says
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        with os.fdopen(fd, "rb") as f:
            raw = f.read(limit + 1)
    except OSError as e:
        return None, False, "cannot be read (%s)" % (e.strerror or type(e).__name__)
    if len(raw) > limit:
        return None, True, None
    return R._nl(raw.decode("utf-8", "replace")), False, None


def index_overlay(troot, rel):
    """{text, mark, short, ref, big, why}: the index as the session should see it. The tree's text, unless the tree is behind its
    default ref and the ref changed the index since the fork point: then the ref's text (`ref` names the ref), or, when the
    tree changed it too, the ref deleted it or this clone lacks the ref's text, the tree's text; marked as
    `rules.load_repo_dir` marks a rule (`mark`, and `short` without the command). A tree that deleted the index gets the
    ref's text, as the rule overlay does. Could not tell (detached HEAD, no origin ref, a git error, the deadline): the tree's
    text, unmarked. `big`: over INDEX_MAX_READ; `why`: the tree's index exists but is not read (`_read_index`)."""
    local, big, why = _read_index(troot, rel)
    out = {"text": local, "mark": "", "short": "", "ref": None, "big": big, "why": why}
    deadline = time.monotonic() + R.UPSTREAM_DEADLINE
    try:
        probe = R.upstream_probe(troot, deadline)
        up = R.upstream(troot, probe, (), deadline, files=(rel,), decisions=False) if probe and probe[0] != probe[2] else None
    except Exception:
        up = None
    if not up or not up.get("behind"):
        return out
    files, base = up.get("files") or {}, up.get("base")
    if rel in (up.get("unread") or []):
        kind = "unread"
    elif rel not in files or (local is not None and R._nl(local) == R._nl(files[rel])):
        return out
    elif files[rel] is None:
        kind = "gone"
    elif isinstance(base, dict) and (why or local is not None and local != R._nl(base.get(rel)) or big and (
            _read_index(troot, rel, COMPARE_MAX_READ)[0] != R._nl(base.get(rel)))):
        kind = "both"
    else:
        kind = "ref"
        out.update(text=R._nl(files[rel]), ref=up["ref"], big=False, why=None)
    out.update(mark=R.upstream_mark(up, rel, troot, kind), short=_short_mark(up, kind))
    return out


def label_rows(troot, cfg, rel, text, stop=None):
    """([(file, line, label, age in days or None)], ran over) of the unchecked labels of the injected index and of each page.
    The scanning is B1.6's `current_state.labels` and the pages B1.5's `list_pages`, looked up by name: without them (or without
    `current_state.labels` set) there are no rows. No file is started after `stop` (time.monotonic), which counts as ran over."""
    import current_state as S
    fn, profile = getattr(S, "labels", None), S.profile_from_config(cfg)
    if fn is None or not profile.get("labels"):
        return [], False
    stop = stop or time.monotonic() + LABELS_AFTER
    files = [(rel, text)]
    pages = getattr(S, "list_pages", None)
    if pages is not None and profile.get("pages"):
        files += [(r, raw) for r, raw in pages(troot, profile)[0]]
    rows, over = [], False
    for name, t in files:
        if time.monotonic() > stop:
            return rows, True
        found, ran_over = fn(t, profile)
        over = over or ran_over
        rows += [(name, i, lab, age) for i, lab, _day, age in found]
    return rows, over


def session_index(troot, cfg, stop=None):
    """(context, system message) of the index command: the lead line, the stale-tree mark (if any), the index, the label list;
    ('', '') when there is no index; one warning instead of the index when it cannot be read, is over INJECT_MAX_CHARS, or
    would not fit the hook cap even with the short mark."""
    import current_state as S
    rel = cfg["current_state"]["path"]
    o = index_overlay(troot, rel)
    text, mark, ref = o["text"], o["mark"], o["ref"]
    where = (" %s" % o["short"]) if o["short"] else ""
    if o["why"]:
        msg = ("the current-state index %s %s: it was NOT injected (only a regular file inside the tree is); check what it is "
               "before you read it%s" % (rel, o["why"], where))
        return index_warning(msg), "%s: current-state index not injected (%s)" % (PLUGIN_NAME, o["why"])
    if (text is None or not text.strip()) and not o["big"]:
        return "", ""
    n = S.inject_chars(text) if not o["big"] else None
    head = ("Current-state index of this repo, %s, injected by %s at session start and after each compaction: what holds now and "
            "where to read more. It is already in context, so do not Read it whole; open a page, spec or decision it points to "
            "when you need it." % (rel, PLUGIN_NAME))
    body = None
    if not o["big"] and n <= S.INJECT_MAX_CHARS:
        for m in ((mark, o["short"]) if mark else ("",)):
            body = head + ("\n" + m if m else "") + "\n\n" + text.rstrip("\n")
            if S.inject_chars(body) <= HOOK_CAP:
                break
            body = None
    if body is None:
        size = ("over %d bytes" % INDEX_MAX_READ if o["big"] else "%d characters" % n)
        msg = ("the current-state index %s%s is %s, over the %d a SessionStart hook can inject (current_state.inject): it was NOT "
               "injected, read it first%s; `kb.py check current-state` refuses an index that size while injection is on"
               % (rel, (" of %s" % ref) if ref else "", size, S.INJECT_MAX_CHARS, where))
        return index_warning(msg), "%s: current-state index not injected (%s > %d)" % (PLUGIN_NAME, size, S.INJECT_MAX_CHARS)
    rows, over = label_rows(troot, cfg, rel, text, stop)
    labels = cfg["current_state"].get("labels") or {}
    tail = render_labels(rows, min(LABELS_MAX, HOOK_CAP - S.inject_chars(body) - 2), labels.get("max_age_days"), over)
    sysmsg = "%s: current-state index injected from %s (this tree is behind it)" % (PLUGIN_NAME, ref) if ref else ""
    return body + ("\n\n" + tail if tail else ""), sysmsg


def session_index_start(payload):
    """The index command. Silent (as before B1.7) for another source, injection off, `hooks: off` or an invalid config (the
    other two commands report that; this one does not use up their once-per-session mark); every failure is one warning, rc 0."""
    stop = time.monotonic() + LABELS_AFTER
    if (payload.get("source") or "") not in INDEX_SOURCES:
        return 0
    troot = project_root(payload)
    cfg, probs, _present = C.load(troot, quiet=True)
    if probs or cfg["hooks"] == "off" or C.off_below(session_folder(payload), troot) or not cfg["current_state"].get("inject"):
        return 0
    try:
        ctx, sysmsg = session_index(troot, cfg, stop)
    except Exception as e:
        msg = "the current-state index could not be injected (%s): read %s first" % (type(e).__name__, cfg["current_state"]["path"])
        ctx, sysmsg = index_warning(msg) + fault_note(e, True), short_warn([msg])
    if ctx:
        emit("SessionStart", ctx, sysmsg)
    return 0


def session_start(mode):
    raw = sys.stdin.read()
    payload = read_payload(raw)
    if mode == "index":
        return session_index_start(payload)
    if mode not in CORE_MODES and (payload.get("source") or "") == "compact":
        # the compaction dropped the reminders said so far; the session id stays, so their marks would keep them unsaid. Only the
        # `context` command forgets, and only reminder marks: the parallel `core` command's config warning keeps its mark
        forget_reminders(session_key(payload))
    root, troot = plugin_root(), project_root(payload)
    cfg, silent, warn = hook_state(troot, session_key(payload), session_folder(payload))
    if silent:
        return 0                                   # `hooks: off`
    bad = plugin_problems(root)
    if bad:
        ctx, sysmsg = warn_text(bad), short_warn(bad)
    elif mode in CORE_MODES:
        m, why = session_mode(root, troot, cfg)
        ctx, sysmsg = everyday_core(root, why, troot, session_folder(payload)) if m == "everyday" else session_core(root, coordinated_session(root, troot))
        if shutil.which("git") is None:
            ctx, sysmsg = with_warn(GIT_MISSING, ctx, sysmsg)
    elif session_mode(root, troot, cfg)[0] == "everyday":
        ctx, sysmsg = "", ""                      # the everyday core says it all: no flow, no rule catalogue
    else:
        ctx, sysmsg = session_context(root, troot, cfg, session_key(payload), payload.get("source") or "")
    if mode in CORE_MODES and not bad:
        ctx += feedback_line(root, troot, cfg, session_key(payload))
    if mode not in CORE_MODES and not bad:
        ctx, sysmsg = with_worktrees(ctx, sysmsg, troot, payload, root, cfg)
    ctx, sysmsg = with_warn(warn, ctx, sysmsg)    # lời cảnh báo config hỏng đứng trước, cùng một JSON
    emit("SessionStart", ctx, sysmsg)
    return 0


def with_worktrees(ctx, sysmsg, troot, payload, root, cfg):
    """The one line about the old worktrees the kit removed or kept (worktrees.py), and the start of its daily background run. In the
    everyday mode only Claude gets it, to say in the person's language. Off in a worker session, and on Windows: nothing cheap says there
    which programs stand in a folder. The module is loaded only in a clone that has the folder."""
    try:
        common = R.git_dirs(troot)[1] or ""
        top = os.path.dirname(common)
        if os.name != "posix" or in_sandbox() or os.path.basename(common) != ".git" or not os.path.isdir(os.path.join(top, ".claude", "worktrees")):
            return ctx, sysmsg
        import worktrees
        said, told = worktrees.session_start(top, common, troot, session_folder(payload))
    except Exception:                              # noqa: BLE001 — cleaning never costs the session its start
        return ctx, sysmsg
    if not said:
        return ctx, sysmsg
    if session_mode(root, troot, cfg)[0] == "everyday":
        return (ctx + "\n\n" if ctx else "") + "Tell the person in one plain line, in their language: " + told, sysmsg
    return (ctx + "\n\n" if ctx else "") + told, (sysmsg + "; " if sysmsg else "") + said


FEEDBACK_LINE = (
    "\n\n**A fault of the kit is not the person's.** When a part of this kit breaks (an error in a file of the kit's own folder, also "
    "one the person pastes), or the person says the kit itself blocks them, makes them do something senseless or breaks a promise, "
    "use the skill `kit-feedback` before you answer: it tells whose fault it is and whether to ask them, once, to report it. Not for "
    "the person's own program, a missing program, a setting they wrote wrong, your work, or a change of mind.")


def feedback_line(root, troot, cfg, sid=None):
    """What starts the skill kit-feedback, with the clues of the hooks that failed quietly since (each said once); '' where no session offers: a
    private install (its manifest names no public repository), a session that works for another one, `upstream_issues: false`."""
    try:
        import kit_fault
        import update_check
        if not cfg["upstream_issues"] or update_check.raw_config(troot).get("upstream_issues") is False or update_check.manifest(root) is None or coordinated_session(root, troot):
            return ""
        if sid:                                    # the session's own commands may run in a folder below it: `off` is for this one
            os.makedirs(session_dir(sid), exist_ok=True)
            with open(os.path.join(session_dir(sid), "kit-feedback-root"), "w", encoding="utf-8") as f:
                f.write(troot)
        clues = kit_fault.untold()
        return FEEDBACK_LINE + ("" if not clues else " In an earlier session a hook of the kit failed quietly; give the skill these lines "
                                "at a good moment:\n" + "\n".join(kit_fault.NOTED + c for c in clues))
    except Exception:                              # noqa: BLE001 — the line is worth less than the session's core
        return ""


def subagent_start():
    payload = read_payload(sys.stdin.read())
    if not payload:
        return 0                                   # no payload to read: nothing said, the subagent still starts
    kind = payload.get("agent_type")
    if isinstance(kind, str) and kind in READ_ONLY_AGENTS:
        return 0
    root, troot = plugin_root(), project_root(payload)
    cfg, silent, warn = hook_state(troot, scope_id(payload), session_folder(payload))
    if silent:
        return 0                                   # `hooks: off`
    bad = plugin_problems(root)
    if bad:
        ctx, sysmsg = warn_text(bad), short_warn(bad)
    elif session_mode(root, troot, cfg)[0] == "everyday":
        ctx, sysmsg = everyday_core(root)
    else:
        ctx, sysmsg = subagent_core(root)
    ctx, sysmsg = with_warn(warn, ctx, sysmsg)
    emit("SubagentStart", ctx, sysmsg)
    return 0


def init_hint(payload):
    """The `/init` hint: one block of context, or nothing. Silent on every error and for `hooks: off`, an invalid config, a tree outside
    git and a repo that has both `kb/` and a brain."""
    prompt = payload.get("prompt")
    if not (isinstance(prompt, str) and INIT_PROMPT.match(prompt)):
        return 0
    troot = project_root(payload)
    if not in_git_work_tree(troot):
        return 0
    cfg, probs, _present = C.load(troot, quiet=True)
    if probs or cfg["hooks"] == "off" or C.off_below(session_folder(payload), troot):
        return 0
    lang = cfg["language"] if cfg["language"] in INIT_HEAD else "vi"
    steps = []
    if kb_missing(troot):
        step = kb_elsewhere(troot, lang) or ("init-kb" in plugin_skills() and INIT_KB_STEP[lang] % PLUGIN_NAME)
        if step:
            steps.append(step)
    if brain_missing(troot):
        steps.append(INIT_BRAIN_STEP[lang])
    if steps:
        emit("UserPromptSubmit", "\n".join([INIT_HEAD[lang]] + ["%d. %s" % (i, t) for i, t in enumerate(steps, 1)]))
    return 0


def run(fn, *args):
    """Mọi ngoại lệ → cảnh báo (nếu in được) và rc 0: hook KHÔNG làm công cụ lỗi cứng."""
    try:
        return fn(*args) or 0
    except BaseException as e:                     # kể cả SystemExit từ thư viện
        if isinstance(e, KeyboardInterrupt):
            return 0
        try:
            msg = "internal error in the hook (%s) — the plugin's rules may NOT be delivered in this session" % type(e).__name__
            emit({session_start: "SessionStart", subagent_start: "SubagentStart"}.get(fn, "PreToolUse"), warn_text([msg]) + fault_note(e, True), short_warn([msg]))
        except BaseException:
            pass
        return 0
