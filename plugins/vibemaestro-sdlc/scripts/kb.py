#!/usr/bin/env python3
"""`kb/` của REPO ĐANG ĐỨNG: dựng khung tối thiểu (init), tạo file theo khuôn tên (new), kiểm hình dạng (check).

Mọi việc đều ghi/đọc `kb/` của repo ở cwd. Không đọc hay ghi repo nào khác.

  kb.py init [--answers F.json] [--lang vi|en] [--adopt [--detect]] [--dry-run] [--everyday]
      dựng kb/{intent,specs,plans,decisions}/, kb/README.md, kb/current-state.md VÀ cấu hình `.vibemaestro/sdlc.json` của repo (chỉ khoá đã
      chọn: scaffold, giá trị dò được, câu trả lời), cộng `<rules.dirs[0]>/README.md` và `example.instructions.md` cho repo app. IDEMPOTENT:
      thứ đã có giữ nguyên byte (`kept`), config đã có không bao giờ bị viết lại (in `would add` / `differs`). `--adopt` cho repo đã có file
      quy trình: không ghi file luật, không sửa file nào, in việc phải làm tay.
      `--detect` (chỉ với `--adopt`) ĐỀ XUẤT; câu trả lời thắng. Câu trả lời hỏng thì rc 65 và không ghi gì. Chi tiết ở `init_setup.py`.
      `--everyday` (chế độ đời thường của kit): chỉ `kb/current-state.md` và `kb/preferences.md`, rỗng, để Claude viết bằng tiếng của người dùng.
      `kb/README.md` sinh ra TỰ ĐỦ (bảng thư mục, quy ước tên, khuôn spec và khuôn current-state) — không trỏ sang repo nào khác.
      `--lang vi|en`: the scaffold's language (also the answer `language`); without it, the `language` of the config (absent: vi).
  kb.py new <intent|plan|real-run|spec> <slug> [--date YYYY-MM-DD]
      writes kb/<kind>/<date>-<slug>.md from a template with placeholder marks (`tokens.spec.placeholder`); never overwrites a file.
      The `spec` template is the five sections of a spec derived from a story (`tokens.spec`: goal, constraints, criteria, risks,
      clarify); the `plan` template has the columns Row, Title, How, Delivers, Depends on, Trust touches, Link; in the prose of `language`.
  kb.py new intent <slug> --type story|task|bug [--focus P<n>] [--jira <KEY>]
      the intent with `type:` and `focus:` in its frontmatter and the card of its type: a story's is the story the owner approves,
      in the prose of `language` (the As / I want / so that line, AC, out of scope, questions), replacing the
      request paragraph; a task's `## What`, `## Why`, `## Check`; a bug's `## Reproduce`, `## Expected`, `## Test`, the same
      headings in every language. `--jira` writes `jira: <KEY>` (a Jira issue key, like
      ABC-12): stored and shown (check intent, plan status), never synced.
  kb.py check intent <<date>-<slug> | path> [--strict]
      judges the card of the intent's type: its sections, a story's As a / I want / so that, an `AC<n>` id and a quote (`"…"`, `“…”`
      or `(page decision <id> (<option>))`) on each AC. `type:` and `focus:` follow `intake.focus` (required: red, warn: a WARNING,
      off: not read). A Not doing line with neither a quote nor a page decision id is a WARNING, red under `--strict`. An intent
      already on the merge base only warns. A `key:` (`<CODE>-<n>`, create-intent writes it under `issue.code`) or a `jira:` not
      shaped as one is red; both are printed when they pass. rc 0 pass, 65 not.
      A story is the one the owner approves (STORY_PARTS) unless it has the first card's shape (a `## Story` or `## Measure` section
      and no context or estimation part): its parts named by a bold lead or a heading, vi or en labels; red only for a missing or
      empty part (the As / I want / so that line, AC, out of scope), an AC number written twice or no number, more than 3 open
      questions; a question with no recommendation or reason, code, a path, a file name or a command is a WARNING. A story absent
      from the merge base is also told, as a WARNING, each part that does not belong (context, estimation, decisions, a table) and
      where it goes, a missing `issue:`, and an older copy of this check in `.vibemaestro/gates`; its length warns over
      2500 characters and is red over 4000, not counted: its questions (an answered one under the decisions too, while it has its
      four labels) and the request quoted in `> ` lines of its context part. A story already on the merge base whose AC changed, was dropped
      or added is red until its spec gains an item `- AC<n>: "<the owner's words>"` or its decisions an item quoting the owner;
      `check links` runs the same on the stories changed in the change. A first story card on a new intent is a WARNING.
  kb.py base --default <ref>
      prints the ref `intake` must cut its worktree from: `<ref>` (the default branch, e.g. origin/main) when it already
      has `kb/intent/`; otherwise `origin/chore/kb-init` (or its old name `origin/chore/kb-khoi-tao`) when the init-kb branch is pushed and
      has kb/ (the intent PR then carries the scaffold commit). Neither: rc 2, pointing at init-kb.
  kb.py check spec <<ngày>-<slug> | đường-dẫn> [--strict]
      A spec of the earlier shape — máy kiểm HÌNH DẠNG của một spec: đủ năm mục đúng thứ tự (`## Thiết kế` tuỳ chọn, sau chúng), không rỗng, không
      còn dấu placeholder, mỗi tiêu chí có lệnh trong `…`, tiêu chí cuối nhắc `## Bằng chứng chạy`. Tên mục, tiêu đề bằng chứng
      và dấu placeholder lấy từ `tokens.spec` (preset `language: en`: Context, Goal, Out of scope, Acceptance criteria, Design,
      Run evidence, `<FILL`). `## Inputs and failure cases` (một bảng ba cột, hoặc một dòng `none, because <lý do>`) bắt buộc ở
      spec mới (không có trên merge base của `check links`); spec đã có chỉ bị một dòng WARNING. KHÔNG kiểm lệnh có đúng/chạy
      được, và KHÔNG kiểm người đã duyệt — duyệt là lời của người, máy không có dấu "đã duyệt".
      A story spec (its intent, named by its `Intent:` line or naming it in `spec:`, says `type: story`) also traces its AC:
      every AC of the intent's `## Acceptance criteria` is in `## Mục tiêu`, every criterion but the last ends `→ AC<n>[, AC<m>]`,
      every id after an arrow is an AC of the intent, every AC is named (a spec that already existed only warns, unless
      `--strict`). An out-of-scope line with neither a quote (`"…"`, `“…”`) nor `(page decision <id> (<key>))` is a WARNING,
      red under `--strict` (what `open-pr.sh` runs on a story's branch).
      A spec holding `tokens.spec.constraints`, `.risks` or `.clarify` is a spec derived from a story: five sections in any
      order (goal, constraints, criteria, risks, clarify), none missing, empty or foreign, no command needed; against a story,
      every AC is named by a criterion's `→ AC<n>` and none the story lacks is named (red, as above). A criterion naming no AC
      or not written as when … then (khi … thì), a code block, a spec over 8000 characters: a WARNING, never red. A story's spec
      of the earlier shape is red when new or when its body changed (not its frontmatter), a WARNING otherwise; `check plan`
      judges a story's plan of the earlier columns (Must be true, Current state, Shared files, Acceptance, Model) red when new or
      when a row cell other than Link changed (what the owner's plan signature binds).
  kb.py check current-state [đường-dẫn]
      máy kiểm khuôn `kb/current-state.md` theo profile `current_state` của repo (không có config: preset `ledger`, chỉ trạng
      thái hiện hành, không dấu lịch sử, trong trần kích thước). Logic ở `current_state.py`.
  kb.py check current-state --diff <base>...<head> --body-file F [--config-ref REF]
      the diff gate: a changed path under `current_state.watch` needs the ledger in the diff, or a line of F (the PR body) that
      starts with a `tokens.no_state_change` token; the ledger must pass the template. rc 0 pass, 65 block or cannot conclude.
      `--config-ref REF` reads the profile (and an `external` script) from REF instead of the working tree: CI passes the PR's
      BASE so a PR cannot relax its own gate. Absent at REF means the defaults (the gate then does not apply).
  kb.py find <words...> [--type intent|spec|plan|decision] [--all] [--limit N]
  kb.py list [--type T] [--status S]
  kb.py outline <file>
      find what is in kb/ without reading it (logic in `kb_index.py`): one line per document (path | type | status | date |
      description [| superseded_by]); `find` ranks by matches in path, description and headings and hides superseded/done
      documents unless --all; `outline` prints the heading tree with line ranges and bytes so one section can be read with
      offset/limit. Read-only, never prints a body.
  kb.py check [--strict]
      the lifecycle of every kb/ document: rc 65 on an unknown `status`, a `supersedes`/`superseded_by` path that does not
      exist or does not point back, `superseded` without `superseded_by` (and the reverse); `--strict` also fails on a missing
      `description` or `status`. Read-only like find. It also runs `check intent` on every intent new in the change (absent from
      the merge base; none when there is no base), and holds a story, a spec and a plan the change touches to its byte limit
      (`kb.intent_max_bytes`, `kb.spec_max_bytes`, `kb.plan_max_bytes`: a WARNING from 80 percent, rc 65 over it).
  kb.py plan status <plan file> [--json]
      the state of each row of a multi-PR plan, read from GitHub (planned, intent open, PR open with head and CI, merged with its
      commit, dropped with its reason), and the drift (version, dependency, two PRs for one row). Read-only; without `gh` or network
      the GitHub part says `not checked`. A row is linked by its Link cell or by an intent whose frontmatter has
      `plan: kb/plans/<file>.md#<row id>`, never by a mention. Logic in `kb_plan.py`.
  kb.py check links [--base REF | --all]
      the links between intents, specs and plans (`plan:`, `spec:`, a spec's `Intent:`, plan rows and Decisions): rc 65 on a broken
      one in a file changed against the merge base of REF (default origin/HEAD, else origin/main), an `OLD` line for older files.
  kb.py config check [--root DIR] · kb.py config migrate [--write]
      checks `.vibemaestro/sdlc.json` of DIR (default: the repo of the cwd): problems go to stderr with rc 65; warnings
      (duplicate rule paragraphs, rule-name collisions, unknown `rules.disable` names, missing `rules.dirs`), the
      `current_state.gate: external:<path>` review line and one `WARNING <key>: …` line per key this plugin ignores (an unknown
      key, a deprecated one) go to stdout, rc 0. Every other command here exits 65 on an invalid config.
      `config migrate` prints the config carried up to the plugin's schema (sdlc_config.MIGRATIONS); `--write` writes it.

Khung tối thiểu: bốn thư mục (mỗi cái một `.gitkeep`), README, current-state; tên file theo ngày.
rc: 0 xong · 2 không phải repo git / chưa init · 6 file đã có ·
64 sai tham số · 65 spec/current-state chưa đạt khuôn, hoặc config hỏng · 66 không thấy file để kiểm (current-state: kể cả file rỗng).
Chỉ dùng thư viện chuẩn, Python 3.8+.
"""
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import unicodedata

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import current_state  # noqa: E402
import init_setup  # noqa: E402
import kb_index  # noqa: E402
import kb_plan as plans  # noqa: E402  (the module; `kb_plan()` below is the init plan)
import messages  # noqa: E402
import rule_packs  # noqa: E402
import rules as R  # noqa: E402
import sdlc_config as C  # noqa: E402
import vsdlc  # noqa: E402  (git_out, plugin_root và CORE_NAME dùng chung một nơi định nghĩa)

KB_BRANCH = vsdlc.SCAFFOLD_BRANCH          # the branch the skill init-kb creates and pushes; kb.py base looks for this name (defined in vsdlc.py, which the kb/ reminder reads too)
KB_BRANCH_OLD = vsdlc.SCAFFOLD_BRANCH_OLD  # its old name: an init-kb branch pushed before the rename is still found
KB_PROBE = vsdlc.SCAFFOLD_PROBE

from kb_parts.domain.scaffold import (  # noqa: E402,F401
    DIRS, KINDS, SLUG_RX, DATE_RX, README, MAP_HEAD, skeleton_table, CURRENT_STATE, TEMPLATES, INTENT_BLANK, REAL_RUN_BODY)


for _lang in TEMPLATES:
    TEMPLATES[_lang]["real-run"] = REAL_RUN_BODY

from kb_parts.domain.scaffold import CARDS, CARD_BODY  # noqa: E402,F401
from kb_parts.domain.shapes import (  # noqa: E402,F401
    FOCUS_RX, KEY_RX, JIRA_RX, CARD_QUOTE_RX, NOT_DOING_NONE, AC_ID_RX, has_quote, card_items, SPEC_REQUIRED, H2_RX, FENCE_RX,
    ITEM_RX, CODE_RX, INPUTS, INPUTS_NONE_RX, INPUTS_FROM, SEP_CELL_RX, LINE_WRAP_RX, SPEC_DATE_RX, lang_of, fill)
from kb_parts.app.repository import placeholder_marks, die  # noqa: E402,F401


LANG = "vi"     # the language of the messages: `main` sets it from the repo it runs in


def M(key, *args):
    """A message of messages.py in the repo's language."""
    return messages.text(key, LANG, *args)


from kb_parts.domain.shapes import (  # noqa: E402,F401
    _front_len, spec_sections, criteria, has_command, table_cells, _plain_line, _is_row, _is_sep, _header_at, inputs_problems,
    STORY_PARTS, STORY_NEEDS, STORY_REASON, QUESTION_PARTS, QUESTION_LABEL_RX, EXAMPLE_WORDS,
    CODE_WORD_RX, STORY_LABEL_RX, STORY_LINE_RX, STORY_ITEM_RX, HEADING_RX, TITLE_RX, STORY_FILE_RX,
    STORY_WARN_CHARS, STORY_RED_CHARS, STORY_MAX_QUESTIONS, story_part, story_is_v2, story_label, story_parts, story_items, story_ac_list,
    story_ac_ids, has_word, question_parts, code_word_warnings, SPEC_V2, SPEC_V2_ONLY,
    SPEC_V2_MAX_CHARS, WHEN_THEN_RX, V2_TRACE_RX, spec_is_v2, _body, SIZE_KINDS, CHARS_HINT_RX, _fold, story_acs,
    story_decisions, RUN_FIELD_RX, UTC_RX, CARD_AC, AC_ITEM_RX, TRACE_RX, QUOTE_RX, PAGE_DECISION_RX, _prose, _quoted,
    story_trace_v2, PLAN_ROW_RX, PLAN_DELIVERS_RX, TITLE_MAX, PLAN_OLD_COLS, PLAN_OLD_MSG)
from kb_parts.domain.command import FOCUS_USAGE, FOCUS_STATES, GH_REPO_RX, SLUG_OF_URL_RX  # noqa: E402,F401
from kb_parts.app.repository import (  # noqa: E402,F401
    repo_root, write_new, kb_plan, new_in_change, spec_is_new, base_text, _repo_rel, _git, config_at_ref)
from kb_parts.app.configs import cmd_init  # noqa: E402,F401
from kb_parts.app.intents import (  # noqa: E402,F401
    spec_problems, story_problems_v2, spec_v2_problems, actors_hint, spec_body_changed, touched, size_finding, plan_rows_changed,
    ac_change_problem, ac_guard, card_problems, check_intent_file, check_new_intents, check_sizes)
from kb_parts.app.traces import (  # noqa: E402,F401
    real_run_problems, real_run_need, check_real_runs, _story_intent, story_problems, plan_is_old, _header_word, plan_trace,
    cmd_check_plan)


def cmd_new(root, kind, slug, date, cfg=None, itype=None, focus=None, jira=None):
    if kind not in KINDS:
        return die(M("kb.kind", kind, ", ".join(sorted(KINDS))), 64)
    if (itype or focus or jira is not None) and kind != "intent":
        return die("--type, --focus and --jira are for `kb.py new intent`", 64)
    if jira is not None and not JIRA_RX.match(jira):
        return die("--jira must be a Jira issue key like ABC-12", 64)
    if itype is not None and itype not in CARDS:
        return die("--type must be story, task or bug", 64)
    if focus is not None and not FOCUS_RX.match(focus):
        return die("--focus must be a focus id like P1", 64)
    if focus and not itype:
        return die("--focus goes with --type story|task|bug", 64)
    if not SLUG_RX.match(slug or ""):
        return die(M("kb.slug", slug), 64)
    sub = os.path.join(root, "kb", KINDS[kind])
    if kind == "real-run":
        os.makedirs(sub, exist_ok=True)                  # `init` does not scaffold kb/records/
    if not os.path.isdir(sub):
        return die(M("kb.no_dir", KINDS[kind]), 2)
    name = "%s-%s%s.md" % (date, slug, "-real-run" if kind == "real-run" else "")
    path = os.path.join(sub, name)
    intent_rel = "kb/intent/%s-%s.md" % (date, slug)
    # spec trỏ về intent cùng <ngày>-<slug> nếu file đó đã có; chưa có thì để dấu placeholder (không bịa đường dẫn)
    lang, sp = lang_of(cfg or C.defaults())
    intent = intent_rel if os.path.isfile(os.path.join(root, intent_rel)) else fill(INTENT_BLANK[lang], sp)
    text = fill(TEMPLATES[lang][kind], sp, date=date, intent=intent)
    if itype:
        f = focus or fill("{fill}: P<n>>", sp)
        text = text.replace("\n---\n", "\ntype: %s\nfocus: %s\n---\n" % (itype, f), 1)     # the frontmatter's closing line
        card = CARD_BODY[itype]
        if itype == "story":                # the story is the request: its card replaces the request's paragraph
            text, card = text.rstrip("\n").rsplit("\n\n", 1)[0] + "\n", card[lang]
        text += "\nType: %s · Focus: %s\n" % (itype, f) + fill(card, sp)
    if jira:
        text = text.replace("\n---\n", "\njira: %s\n---\n" % jira, 1)
    if not write_new(path, text):
        return die("%s already exists: not overwritten" % os.path.relpath(path, root), 6)
    if kind == "real-run":
        sys.stdout.write("created %s\nfill every `%s: …>` of each run, then check it: kb.py check\n" % (os.path.relpath(path, root), sp["placeholder"]))
    elif kind == "spec":
        sys.stdout.write("created %s\nfill every `%s: …>`, then check the shape: kb.py check spec %s-%s\n"
                         % (os.path.relpath(path, root), sp["placeholder"], date, slug))
        if intent == intent_rel:
            sys.stdout.write("link it back: add `spec: kb/%s/%s` to the frontmatter of %s (kb.py check links)\n"
                             % (KINDS[kind], name, intent_rel))
    else:
        sys.stdout.write("created %s\nslug for intent-branch.sh: %s-%s\n" % (os.path.relpath(path, root), date, slug))
    return 0


# ── the real-run record of a story (AC8) ─────────────────────────────────────────────────────────────
def cmd_check(root, what, target, cfg=None, strict=False):
    if what == "current-state":
        return cmd_check_current_state(root, target, cfg or C.defaults())
    if what == "intent":
        path = target if "/" in target or target.endswith(".md") else os.path.join(root, "kb", "intent", target + ".md")
        path = path if os.path.isabs(path) else os.path.join(os.getcwd(), path)
        return check_intent_file(path, root, cfg or C.defaults(), strict, new_in_change(path)[0] is False)
    if what != "spec":
        return die(M("kb.check_what"), 64)
    if "/" in target or target.endswith(".md"):
        path = target if os.path.isabs(target) else os.path.join(os.getcwd(), target)
    else:
        path = os.path.join(root, "kb", "specs", target + ".md")
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return die("cannot read %s" % path, 66)
    new, why = spec_is_new(path)
    warns = None if new else []
    sp = (cfg or C.defaults())["tokens"]["spec"]
    v2 = spec_is_v2(text, sp)
    probs, hints = spec_v2_problems(text, sp) if v2 else (spec_problems(text, sp, warns), [])
    if v2 and new and actors_hint(text, sp):        # a new spec only: an older one on the base is not asked again
        hints.append(actors_hint(text, sp))
    story = story_problems(text, path, root, sp)
    if story:
        (probs if new or strict else warns).extend(story[0])     # --strict (open-pr.sh) judges an older spec too
        if strict:
            probs.extend(story[1])
        hints += story[3]
    if story is not None and not v2:
        five = ", ".join("`## %s`" % sp[k] for k in SPEC_V2)
        if spec_body_changed(path, text):           # one problem, the shape to take: the earlier shape's own would mislead
            probs, warns, story = ["a story's spec new or changed in this change takes the five sections: %s" % five], [], None
        else:
            hints.append("the earlier spec shape: a WARNING while its body is unchanged; once it changes, it takes the five "
                         "sections: %s" % five)
    size = size_finding("spec", path, cfg or C.defaults())
    if size:                                    # one length message: the byte one replaces the characters hint
        hints[:] = [h for h in hints if not CHARS_HINT_RX.match(h)]
        (probs if size[0] else hints).append(size[1])
    rel = os.path.relpath(path, root)
    for w in warns or ():
        sys.stdout.write("WARNING %s: %s (required on a new spec only: %s)\n" % (rel, w, why))
    for w in story[1] if story and not strict else ():
        sys.stdout.write("WARNING %s: %s (red under --strict)\n" % (rel, w))
    for w in hints:
        sys.stdout.write("WARNING %s: %s\n" % (rel, w))
    sys.stdout.flush()                  # before the refusal on stderr: one order, buffered or not
    if probs:
        sys.stderr.write("kb: %s does not pass the spec shape (%d problem(s)):\n%s\n"
                         % (rel, len(probs), "\n".join("- " + p for p in probs)))
        return 65
    if v2:
        sys.stdout.write("%s passes the spec shape (the five sections of a spec derived from a story). The machine checks "
                         "presence, not whether a criterion is right, and no mark shows a person approved it.\n" % rel)
    else:
        sys.stdout.write("%s passes the spec shape. The machine checks only presence, order and a command per criterion: "
                         "not whether a command is right or runs, and no mark shows a person approved it.\n" % rel)
    if story and not story[0]:
        sys.stdout.write("story: %d AC, each %snamed by a criterion.\n" % (story[2], "" if v2 else "in `## %s` and each " % sp["goal"]))
    return 0


def cmd_check_current_state(root, target, cfg):
    """Kiểm khuôn current-state theo profile của repo. Mặc định file `current_state.path` (`kb/current-state.md`) của repo đang đứng;
    with `current_state.pages` set and no file named, the whole ledger: the index, every page under the page cap, orphans and
    dead pointers. A page named as the file is judged by the page cap alone."""
    profile = current_state.profile_from_config(cfg)
    path = (target if os.path.isabs(target) else os.path.join(os.getcwd(), target)) if target else os.path.join(root, *profile["path"].split("/"))
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return die(M("kb.cs_unreadable", path), 66)
    rel = os.path.relpath(path, root)
    if not raw.strip():
        # File rỗng = chưa có khuôn, cùng loại với "không có file": rc 66 (skill ship không coi là cổng chặn cứng), không phải "đạt".
        return die(M("kb.cs_empty", rel), 66)
    page = target and current_state.is_page(_repo_rel(path, root), profile)
    whole = not target and profile.get("pages")
    if page:
        profile = current_state.page_profile(profile)
    if whole:
        probs = current_state.ledger_problems(root, profile, raw)
        if probs:
            sys.stderr.write(current_state.render_ledger(probs, root, profile["language"]) + "\n")
            return 65
    else:
        probs = current_state.problems_classified(raw, profile)
        if probs:
            sys.stderr.write(current_state.render(rel, probs, root, profile["language"]) + "\n")
            return 65
    lim = profile["limits"]
    sys.stdout.write("%s passes the current-state shape: %d lines, %d bytes (cap %s lines, %d bytes)%s. The machine reads only "
                     "the form of each line, not its meaning, so it does not replace reading it again.\n"
                     % (rel, len(raw.decode("utf-8", "replace").splitlines()), len(raw),
                        "no" if lim["lines"] is None else lim["lines"], lim["bytes"],
                        ", no sign of history" if profile["forbid"] or profile["forbid_patterns"] else ""))
    if whole:
        pl = profile["page_limits"]
        sys.stdout.write("%d page(s) %s pass the page cap (%s lines, %d bytes, %d characters a line); no orphan page, no dead pointer.\n"
                         % (len(current_state.list_pages(root, profile)[0]), profile["pages"],
                            "no cap on" if pl["lines"] is None else pl["lines"], pl["bytes"], pl["line_chars"]))
        for w in current_state.ledger_warnings(root, profile, raw, rel):
            sys.stdout.write(w + "\n")
        return 0
    warn = current_state.size_warning(raw, profile, rel)
    if warn:
        sys.stdout.write(warn + "\n")
    for w in current_state.label_warnings(raw, profile, rel):
        sys.stdout.write(w + "\n")
    return 0


def cmd_check_current_state_diff(root, cfg, rng, body_file, ref):
    import tempfile
    scratch = None
    try:
        script_root = root
        if ref:
            if _git(root, "rev-parse", "--verify", "--quiet", ref + "^{commit}")[0] != 0:
                return die("--config-ref %s does not resolve to a commit: the diff gate cannot tell which profile judges (fetch it and retry)" % ref, 65)
            scratch = tempfile.mkdtemp(prefix="kb-config-ref-")
            cfg, probs = config_at_ref(root, ref, scratch)
            if probs:
                sys.stderr.write("kb: %s at %s is invalid:\n%s\n" % (C.CONFIG_REL, ref, C.render_problems(probs)))
                return 65
            script_root = scratch
        try:
            with open(body_file, encoding="utf-8", errors="replace") as f:
                body = f.read()
        except OSError:
            return die("cannot read --body-file %s" % body_file, 66)
        rc, out = _git(root, "-c", "core.quotePath=false", "diff", "--name-only", "--no-renames", rng)
        if rc != 0:
            return die("`git diff --name-only %s` failed: the diff gate cannot conclude (fetch the base and retry)" % rng, 65)
        paths = [ln.strip() for ln in out.decode("utf-8", "replace").split("\n") if ln.strip()]
        grc, msg = current_state.run_gate(current_state.profile_from_config(cfg), paths, body, root, script_root)
        if grc:
            sys.stderr.write("kb: current-state diff gate blocks %s:\n%s\n" % (rng, msg))
            return 65
        sys.stdout.write("current-state diff gate: %s\n" % msg)
        return 0
    finally:
        if scratch:
            import shutil
            shutil.rmtree(scratch, ignore_errors=True)


# ── kb.py focus: one place to follow a focus (the story process, AC7, AC11) ──────────────────────────
GOAL_HEADINGS = tuple(C.effective({"language": lang})["tokens"]["spec"]["goal"] for lang in C.LANGUAGES)


from kb_parts.domain.command import parse  # noqa: E402,F401
from kb_parts.app.configs import _paragraphs, config_notices, cmd_config_migrate, cmd_config_check  # noqa: E402,F401
from kb_parts.app.focus import focus_words, place_key, own_slug  # noqa: E402,F401


def spec_ac_ids(text):
    """The AC ids of a spec's Goal (`1. **AC<n>: …**` items), in order."""
    secs = dict(spec_sections(text or ""))
    return list(dict.fromkeys(n for h in GOAL_HEADINGS for n in AC_ITEM_RX.findall(_prose(secs.get(h, [])))))


def focus_repo(root, p, repo, down=None):
    """{repo, github, checked, stories} of the focus `p` in one repository: the one at `root` (`repo` None) or owner/name, read
    through gh at its default branch. A story is an issue labelled `focus:<p>`; its intents are those whose `issue:` names it.
    `down`: why gh did not answer for an earlier repository; this one is then not asked, so a hung gh is waited for once.
    shortcut: another repository's intents are read at its default branch and its PR heads, not on its `intent/*` branches with
    no PR (no local refs of it): such a story reads as gate 1; list those branches through the API when that matters."""
    gh = plans.GitHub(root, repo)
    out = {"repo": repo, "stories": [], "checked": False, "down": down}
    if down:
        out["github"] = "not checked (%s)" % down
        return out
    issues = gh.json(["issue", "list", "--label", "focus:" + p, "--state", "all", "--limit", str(plans.PR_LIMIT),
                      "--json", "number,title,state,labels"])
    prs = gh.json(plans.PR_ARGS) if issues is not None else None
    src = gh.tree("kb/intent", "kb/plans") if repo and prs is not None else None
    if prs is None or (repo and src is None):
        out["github"] = "not checked (%s)" % (gh.reason or gh.errors[-1])
        out["down"] = gh.errors[-1] if gh.down else None
        return out
    for what, got in (("issue", issues), ("PR", prs)):
        if len(got) >= plans.PR_LIMIT:                # a capped list would count old stories wrong: say so, write no counts
            gh.errors.append("the %s list is capped at %d: older ones were not read" % (what, plans.PR_LIMIT))
    intents = plans.gather_intents(root, gh, prs, src)
    if src is None:
        d = os.path.join(root, "kb", "plans")
        rels = ["kb/plans/" + n for n in sorted(os.listdir(d)) if n.endswith(".md")] if os.path.isdir(d) else []
        docs = {rel: plans.read_plan(root, rel) for rel in rels}
    else:
        docs = {rel: plans.read_plan_text(t, rel) for rel, t in sorted(src.items()) if rel.startswith("kb/plans/") and t is not None}
    plan_of = {}                                   # intent path → (plan path, spec path) of the plan whose `Intent:` names it
    for rel, doc in docs.items():
        if doc is not None and doc["rows"]:
            (ip, sp), _probs = plans.plan_refs(doc)
            plan_of.setdefault(ip, (rel, sp))
    for iss in sorted(issues, key=lambda x: x["number"]):
        n, notes = iss["number"], []
        mine = sorted(path for path, fm in intents.items() if str(fm.get("issue", "")).strip() == str(n))
        heads = {"intent/" + b for path in mine for b in plans.branch_names(path, intents[path])}   # the stem, and a key branch
        its = sorted((x for x in prs if x.get("headRefName") in heads), key=lambda x: x["number"])
        opened = [x for x in its if x["state"] == "OPEN"]
        merged = [x for x in its if x["state"] == "MERGED"]
        labels = {lb["name"] for x in [iss] + opened for lb in x.get("labels") or []}
        itype = next((lb[5:] for lb in sorted(labels) if lb.startswith("type:")), None) or next(
            (intents[x].get("type") for x in mine if intents[x].get("type")), "-")
        plan, spec = next((plan_of[x] for x in mine if x in plan_of), (None, None))
        spec = spec or next((intents[x]["spec"] for x in mine if intents[x].get("spec")), None)
        rows = None
        if plan:
            st = plans.status(root, plan, gh, src)
            rows = st["rows"] if st else None
        ids = []
        if spec:
            text = (plans._read(root, spec) if src is None else gh.file_at("HEAD", spec)[0])
            ids = spec_ac_ids(text)
            for x in [] if ids else [x for x in mine if intents[x].get("type") == "story"]:    # a v2 spec: the story's AC
                ids = story_ac_ids(plans._read(root, x) if src is None else src.get(x))
                if ids:
                    break
        if rows is not None:
            done_ids = {a for r in rows if r["state"] == "merged"
                        for a in re.findall(r"(?i)AC(\d+)", (PLAN_DELIVERS_RX.match(r["must"]) or [None, ""])[1] or "")}
        else:
            done_ids = set(ids) if merged else set()       # a one-PR story: its PR merged delivers every AC
        ac = {"delivered": len([a for a in ids if a in done_ids]), "total": len(ids)} if ids else None
        open_rows = [r["id"] for r in rows or [] if r["state"] not in ("merged", "dropped")]
        if iss["state"] == "CLOSED":
            state = "done"
            notes += ["PR #%d is still open" % x["number"] for x in opened]
        elif "waiting:owner" in labels:
            state = "waiting for the owner"
        elif not mine:
            state = "gate 1"
        elif opened or open_rows:
            state = "in progress"
        elif merged or rows:
            state = "in progress"
            notes.append("%s merged, the issue is open" % ("every row" if rows else "PR #%d" % merged[-1]["number"]))
        else:
            state = "gate 2"
        out["stories"].append({"number": n, "key": ("%s#%d" % (repo, n)) if repo else "#%d" % n, "type": itype, "state": state,
                               "ac": ac, "title": iss.get("title") or "", "intents": mine, "plan": plan,
                               "prs": [x["number"] for x in its], "notes": notes})
    out["checked"], out["down"] = not gh.errors, gh.errors[-1] if gh.down else None
    out["github"] = "checked (%d issue(s))" % len(issues) if not gh.errors else "partly checked (%d call(s) failed: %s)" % (
        len(gh.errors), gh.errors[0])
    return out


def cmd_focus(root, args):
    p, repos, as_json, i = None, [], False, 0
    while i < len(args):
        if args[i] == "--json":
            as_json, i = True, i + 1
        elif args[i] == "--repo" and i + 1 < len(args) and GH_REPO_RX.match(args[i + 1]):
            repos, i = repos + [args[i + 1]], i + 2
        elif p is None and re.match(r"^P[1-9][0-9]*$", args[i]):
            p, i = args[i], i + 1
        else:
            return die("usage: " + FOCUS_USAGE, 64)
    if p is None:
        return die("usage: " + FOCUS_USAGE, 64)
    here, seen = own_slug(root), set()
    res = {"focus": p, "time": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "repos": []}
    res.update(focus_words(root, p))
    down = None
    for repo in [None] + [r[:-4] if r.lower().endswith(".git") else r for r in repos]:
        key = (repo or here or "").lower() or None
        if repo and key in seen | {here}:
            continue                                  # one repository named twice is read once: a story is never counted twice
        seen.add(key)
        res["repos"].append(dict(focus_repo(root, p, repo, down), repo=repo or here))
        down = res["repos"][-1].pop("down")
    this = res["repos"][0]
    if this["github"].startswith("not checked"):      # the kb side still answers: this repository's intents of the focus
        res["kb"] = sorted(path for path, fm in plans.gather_intents(root, plans.GitHub(root), None).items() if fm.get("focus") == p)
    counted = all(r["checked"] for r in res["repos"])
    stories = [s for r in res["repos"] for s in r["stories"]]
    res["counts"] = {s: sum(1 for x in stories if x["state"] == s) for s in FOCUS_STATES} if counted else None
    res["line"] = ("%s: %s" % (p, " · ".join("%s %d" % kv for kv in res["counts"].items())) if counted else
                   "%s: not counted (GitHub not checked for %s)" % (
                       p, ", ".join(r["repo"] or here or "this repository" for r in res["repos"] if not r["checked"])))
    res["written"] = None
    if counted:
        dkey, x = place_key(root), os.environ.get("XDG_STATE_HOME", "")
        why = "no place key for this directory"
        if dkey:
            d = os.path.join(x if os.path.isabs(x) else os.path.join(os.path.expanduser("~"), ".local", "state"), "vibemaestro", "focus", dkey)
            try:
                os.makedirs(d, exist_ok=True)
                tmp = os.path.join(d, ".%s.json.%d" % (p, os.getpid()))
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump({k: res[k] for k in ("focus", "time", "counts", "line")}, f, ensure_ascii=False)
                os.replace(tmp, os.path.join(d, p + ".json"))
                res["written"] = "focus/%s/%s.json" % (dkey, p)
            except OSError as e:
                why = "the state directory cannot be written: %s" % (e.strerror or e)
        res["not_written"] = None if res["written"] else why
    else:
        res["not_written"] = "not every repository was read"
    if as_json:
        sys.stdout.write(json.dumps(res, ensure_ascii=False, indent=1) + "\n")
        return 0
    out = ["%s: %s: %s" % (p, key.replace("_", " "), res[key]) for key in ("done_when", "not_doing") if key in res]
    for r in res["repos"]:
        out.append("%s: GitHub %s" % (r["repo"] or here or "this repository", r["github"]))
        w = max([len(s["key"]) for s in r["stories"]] + [4])
        for s in r["stories"]:
            ac = "AC %d/%d" % (s["ac"]["delivered"], s["ac"]["total"]) if s["ac"] else "AC -"
            out.append("  %-*s  %-5s  %-21s  %-8s  %s" % (w, s["key"], s["type"], s["state"], ac, kb_index.cut(s["title"], 70)))
            out.extend("  %-*s  note: %s" % (w, "", nt) for nt in s["notes"])
    for path in res.get("kb", []):
        out.append("  %s  (kb side: focus %s, state not checked)" % (path, p))
    out.append(res["line"])
    out.append("counts written: %s" % res["written"] if res["written"] else "counts not written: " + res["not_written"])
    sys.stdout.write("\n".join(out) + "\n")
    return 0


def cmd_base(root, default):
    """Ref to cut the intake worktree from. stdout is the ref only (usable in `$(...)`); explanations go to stderr."""
    if not default:
        return die("usage: kb.py base --default <ref> (e.g. origin/main)", 64)

    if vsdlc.git_out(root, "rev-parse", "--verify", "--quiet", default + "^{commit}") is None:
        return die("--default %s is not a commit in this repo (typo? run `git fetch origin`)" % default, 64)

    def has_kb(ref):
        return vsdlc.git_out(root, "cat-file", "-e", "%s:%s" % (ref, KB_PROBE)) is not None

    if has_kb(default):
        sys.stdout.write(default + "\n")
        return 0
    scaffold = "origin/" + KB_BRANCH
    if not has_kb(scaffold) and has_kb("origin/" + KB_BRANCH_OLD):
        scaffold = "origin/" + KB_BRANCH_OLD
    if has_kb(scaffold):
        sys.stderr.write("kb: %s has no kb/ yet (the init-kb PR is not merged) - cutting from %s. The intent PR will carry "
                         "the scaffold commit: say so in the PR body (or merge the init-kb PR first and rerun this).\n"
                         % (default, scaffold))
        sys.stdout.write(scaffold + "\n")
        return 0
    return die("%s has no kb/ and %s is not available - run the skill vibemaestro-sdlc:init-kb (and push its branch) first; "
               "if it is pushed but this clone is single-branch, `git fetch origin %s` and retry" % (default, scaffold, KB_BRANCH), 2)


# ── config check ───────────────────────────────────────────────────────────────
def read_only(argv):
    """rc of a read-only kb_index command (find, list, outline, `check` with no target), or None when `argv` is another command.
    Runs before `parse`, so a word such as `--date` reaches find as it was typed."""
    if not argv or not (argv[0] in ("find", "list", "outline") or (argv[0] == "check" and all(a == "--strict" for a in argv[1:]))):
        return None
    root = repo_root()
    if not root:
        return die(M("kb.not_repo", os.getcwd()), 2)
    cfg, probs, _present = C.load(root)
    if probs:
        sys.stderr.write("kb: %s is invalid; fix it (kb.py config check lists every problem):\n%s\n" % (C.CONFIG_REL, C.render_problems(probs)))
        return 65
    rc = kb_index.main(root, argv[0], argv[1:], cfg)
    if argv[0] == "check" and rc in (0, 65):
        rc = check_new_intents(root, cfg, "--strict" in argv) or rc
        rc = check_sizes(root, cfg) or rc
        rc = check_real_runs(root, cfg) or rc
    return rc


def main(argv):
    global LANG
    LANG = messages.language_at(os.getcwd())
    rc = read_only(argv)
    if rc is not None:
        return rc
    date, rest, card = parse(argv)
    if date is None:
        date = datetime.date.today().isoformat()
    if not DATE_RX.match(date):
        return die(M("kb.date"), 64)
    if rest and rest[0] == "config":
        # `config check` is the one command that must work with an invalid config
        root, args = None, rest[1:]
        if args[:1] == ["migrate"] and args[1:] in ([], ["--write"]):
            root = repo_root()
            if not root:
                return die("kb.py config migrate [--write]: run inside a git repo", 2)
            return cmd_config_migrate(root, args[1:] == ["--write"])
        if args[:1] == ["check"]:
            args = args[1:]
            if args[:1] == ["--root"] and len(args) == 2:
                root = os.path.realpath(args[1])
            elif not args:
                root = repo_root()
            if root and os.path.isdir(root):
                return cmd_config_check(root)
            return die("kb.py config check [--root DIR]: DIR must be a directory (or run inside a git repo)", 64 if args else 2)
        return die("usage: kb.py config check [--root DIR] | kb.py config migrate [--write]", 64)
    if not rest or rest[0] not in ("init", "new", "check", "base", "plan", "focus"):
        return die(M("kb.usage", kb_index.USAGE, plans.USAGE + " | " + FOCUS_USAGE), 64)
    root = repo_root()
    if not root:
        return die(M("kb.not_repo", os.getcwd()), 2)
    cfg, probs, _present = C.load(root)
    if probs:
        sys.stderr.write("kb: %s is invalid; fix it (kb.py config check lists every problem):\n%s\n" % (C.CONFIG_REL, C.render_problems(probs)))
        return 65
    if rest[0] == "base":
        if len(rest) != 3 or rest[1] != "--default":
            return die("usage: kb.py base --default <ref>", 64)
        return cmd_base(root, rest[2])
    if rest[0] == "init":
        return cmd_init(root, rest[1:])
    if rest[0] == "plan":
        return plans.main(root, "plan", rest[1:])
    if rest[0] == "focus":
        return cmd_focus(root, rest[1:])
    if rest[0] == "check" and rest[1:2] == ["links"]:
        return plans.main(root, "links", rest[2:], lambda rel, base=None: plan_trace(root, rel, cfg["tokens"]["spec"], base, cfg["intake"]["focus"])[:2],
                          guard=lambda rel, base: ac_guard(root, rel, cfg["tokens"]["spec"]["constraints"], base))
    if rest[0] == "check" and rest[1:2] == ["plan"] and len(rest) == 3:
        return cmd_check_plan(root, rest[2], cfg)
    if rest[0] == "check":
        if len(rest) == 2 and rest[1] == "current-state":
            return cmd_check(root, "current-state", "", cfg)
        if len(rest) > 2 and rest[1] == "current-state" and rest[2].startswith("--"):
            opts, i = {}, 2
            while i + 1 < len(rest) and rest[i] in ("--diff", "--body-file", "--config-ref"):
                opts[rest[i]], i = rest[i + 1], i + 2
            if i != len(rest) or "--diff" not in opts or "--body-file" not in opts:
                return die("usage: kb.py check current-state --diff <base>...<head> --body-file F [--config-ref REF]", 64)
            return cmd_check_current_state_diff(root, cfg, opts["--diff"], opts["--body-file"], opts.get("--config-ref"))
        args = [x for x in rest[2:] if x != "--strict"]
        if rest[1:2] == ["intent"] and len(args) == 1 and rest[2:].count("--strict") <= 1 and not args[0].startswith("--"):
            return cmd_check(root, "intent", args[0], cfg, "--strict" in rest)
        strict = rest[1] == "spec" and "--strict" in rest[2:]
        if strict:
            rest = [a for a in rest if a != "--strict"]
        if len(rest) != 3:
            return die(M("kb.check_usage"), 64)
        return cmd_check(root, rest[1], rest[2], cfg, strict)
    if len(rest) != 3:
        return die(M("kb.new_usage"), 64)
    return cmd_new(root, rest[1], rest[2], date, cfg, card.get("--type"), card.get("--focus"), card.get("--jira"))


if __name__ == "__main__":
    for _s in filter(None, (sys.stdout, sys.stderr)):   # Windows writes a pipe in the system code page, which lacks Vietnamese and the arrows
        _s.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main(sys.argv[1:]))
