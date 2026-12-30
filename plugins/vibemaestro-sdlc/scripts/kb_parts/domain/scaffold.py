"""The scaffold of kb/: its directories, the README, the templates and the cards of an intent."""
import re

DIRS = ("intent", "specs", "plans", "decisions")
KINDS = {"intent": "intent", "plan": "plans", "real-run": "records", "spec": "specs"}
SLUG_RX = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
DATE_RX = re.compile(r"^\d{4}-\d{2}-\d{2}$")
README = {"vi": """# `kb/` của repo này

Nơi repo ghi nhớ: yêu cầu, thiết kế, quyết định và hiện trạng — để người và phiên Claude Code sau không phải đoán.
Dựng bởi skill `init-kb` của plugin `vibemaestro-sdlc`; file này tự đủ, sửa tay thoải mái.

| Thư mục / file | Nội dung | Có nghĩa vụ cập nhật? |
|---|---|---|
| `intent/` | yêu cầu gốc bằng lời người đặt, 1-2 đoạn; với story: chính story chủ repo duyệt | không — bản ghi một lần |
| `specs/` | điều phải đúng, suy ra từ story: mục tiêu, ràng buộc, tiêu chí, rủi ro; spec của một intent theo khuôn bên dưới | có, khi code dạy điều mới (spec sống) |
| `plans/` | cách làm: mỗi PR một hàng, giao AC nào, phụ thuộc, chỗ cần ký; plan sống | có, khi code dạy điều mới |
| `decisions/` | chốt một lựa chọn, **kèm phương án bị loại** | không, nhưng nêu rõ khi bị thay |
| `current-state.md` | trạng thái hiện hành của repo | **có — file DUY NHẤT phải luôn đúng** |

**Tên file** `intent/`, `specs/`, `plans/`, `decisions/`: `<YYYY-MM-DD>-<slug>.md`, slug chữ thường không dấu, số, gạch nối.

**`decisions/` tới tay người sửa:** frontmatter `applyTo: "<glob>,<glob>"` làm plugin nhắc quyết định đó khi ai sửa file
khớp glob, khi `status` là `live` (hay `active` cũ, cùng nghĩa). Không khai `applyTo` thì không được nhắc.

**Lifecycle (frontmatter of any document):** `status: live | superseded | done | draft` (absent means `live`), and
`supersedes:` / `superseded_by:` (repo-relative paths; the two documents name each other). `draft`: not yet agreed or
approved. `live`: an open intent, a spec or decision in force, a plan being executed. `done`: an intent whose PR merged, a
plan whose tasks all merged, a one-off spec (port, rename, migration) that no longer describes the system, a one-time
decision fully carried out. `superseded`: replaced as a whole by `superseded_by`; a partial amendment is not supersession.
Check: `kb.py check [--strict]`.

**Finding things without reading them:** `kb.py find <words>` (superseded/done hidden unless `--all`), `kb.py list
[--type T] [--status S]`, `kb.py outline <file>` (line range and size of each section, to read one with offset/limit).

**Story** (intent loại story, viết bằng ngôn ngữ repo đặt): chỉ ghi điều hệ thống làm. Bốn phần: dòng "Là / tôi muốn / để", AC
đánh số (mỗi AC một hoặc hai câu, "khi … thì …"), một dòng không làm, tối đa 3 câu hỏi khi còn câu nào. Bối cảnh cần để hiểu một AC
nằm trong AC đó; estimation vào plan; quyết định, giá trị chính xác và kỹ thuật vào spec; lời người hỏi, nguyên văn, ở issue mà
`issue:` trỏ tới. Mỗi câu hỏi có bốn phần có nhãn, mỗi nhãn mở một dòng: **Vì sao có câu hỏi này** (kèm một ví dụ),
**Mỗi phương án nghĩa là gì**, **Tác động**, **Đề xuất** (kèm lý do). Kiểm: `kb.py check intent <ngày>-<slug>`: thiếu phần hay phần
rỗng thì đỏ; với story mới, phần thừa bị cảnh báo kèm chỗ của nó, trên 2500 ký tự thì cảnh báo, trên 4000 thì
đỏ (không tính câu hỏi, kể cả câu đã trả lời ở phần quyết định còn đủ bốn nhãn, và yêu cầu được trích bằng dòng `> ` trong phần
bối cảnh). Đổi AC của story đã merge: thêm vào spec một mục `- AC<n>: "<lời chủ repo>"`.

**Khuôn spec của một intent:** năm mục `## `, thứ tự tuỳ ý — `## {goal}` (mỗi mục trỏ về AC, `→ AC<n>`), `## {constraints}`
(bảo mật, chi phí, tương thích; không phải cách làm), `## {criteria}` (theo hành vi, "khi … thì …", mỗi tiêu chí trỏ về AC),
`## {risks}` (rủi ro test phải phủ), `## {clarify}`. Không cách làm, không lệnh trừ khi chính lệnh là hành vi; khoảng 2 trang.
Spec dạng cũ (`## {context}`, `## {out_of_scope}`, `## Inputs and failure cases`, tiêu chí là lệnh) đã có chỉ bị cảnh báo; spec
của story mới viết hay bị sửa thì theo dạng mới. Kiểm hình dạng: `kb.py check spec <ngày>-<slug>`.

**Khuôn `current-state.md`:** chỉ trạng thái hiện hành, viết đè không nối thêm; không lịch sử (ngày đo, số PR, "trước
đây…"), không cách làm hay số liệu thí nghiệm — chi tiết nằm ở `specs/` và `decisions/`, file này chỉ trỏ tới. Có trần
kích thước. Kiểm: `kb.py check current-state`.
""", "en": """# `kb/` of this repo

Where the repo keeps its memory: requests, designs, decisions and the current state, so that people and later Claude Code
sessions do not have to guess. Set up by the `init-kb` skill of the `vibemaestro-sdlc` plugin; this file stands on its own, edit
it freely.

| Directory / file | Content | Kept up to date? |
|---|---|---|
| `intent/` | the original request in the words of the person who made it, 1-2 paragraphs; for a story: the story the owner approves | no: a one-time record |
| `specs/` | what must be true, derived from the story: goal, constraints, criteria, risks; the spec of an intent follows the shape below | yes, when the code teaches something (a living spec) |
| `plans/` | the how: one row per PR, the AC it delivers, what it depends on, what needs a signature; a living plan | yes, when the code teaches something |
| `decisions/` | one choice made, **with the options turned down** | no, but say so when one is replaced |
| `current-state.md` | the current state of the repo | **yes: the ONLY file that must always be true** |

**File names** in `intent/`, `specs/`, `plans/`, `decisions/`: `<YYYY-MM-DD>-<slug>.md`, the slug in lower case without accents,
digits and hyphens.

**`decisions/` reach the person editing:** a frontmatter `applyTo: "<glob>,<glob>"` makes the plugin remind of that decision
when someone edits a matching file, while its `status` is `live` (or the older `active`, same meaning). Without `applyTo` there
is no reminder.

**Lifecycle (frontmatter of any document):** `status: live | superseded | done | draft` (absent means `live`), and
`supersedes:` / `superseded_by:` (repo-relative paths; the two documents name each other). `draft`: not yet agreed or
approved. `live`: an open intent, a spec or decision in force, a plan being executed. `done`: an intent whose PR merged, a
plan whose tasks all merged, a one-off spec (port, rename, migration) that no longer describes the system, a one-time
decision fully carried out. `superseded`: replaced as a whole by `superseded_by`; a partial amendment is not supersession.
Check: `kb.py check [--strict]`.

**Finding things without reading them:** `kb.py find <words>` (superseded/done hidden unless `--all`), `kb.py list
[--type T] [--status S]`, `kb.py outline <file>` (line range and size of each section, to read one with offset/limit).

**Story** (an intent of type story, in the repository's language): only what the system does. Four parts: the As / I want / so that
line, numbered AC (each one or two sentences, "when … then …"), one line of what is out of scope, at most 3 questions while any is
open. A fact needed to judge an AC is part of that AC; the estimate goes to the plan; decisions, exact values and technical detail go
to the spec; the words of the person who asked stand, as given, in the issue `issue:` names. Each question has four labelled parts,
each label opening a line: **Why this question** (with one example), **What each option means**, **Impact**, **Recommendation**
(with its reason). Check: `kb.py check intent <date>-<slug>`: a missing or empty part is red; in a new story a part that does not
belong is a warning that says where it goes, over 2500 characters warns and over 4000 is red (not counted: the questions, an
answered one under the decisions too while it has its four labels, and the request quoted in `> ` lines of the context part). To
change an AC of a merged story, add an item `- AC<n>: "<the owner's words>"` to its spec.

**Shape of the spec of an intent:** five `## ` sections in any order: `## {goal}` (each pointing to an AC, `→ AC<n>`),
`## {constraints}` (security, cost, compatibility; not how it is built), `## {criteria}` (behaviour-level, "when … then …",
each pointing to an AC), `## {risks}` (the risks the tests cover), `## {clarify}`. No implementation, no command unless the
command is the behaviour; about two pages. An older spec of the earlier shape (`## {context}`, `## {out_of_scope}`,
`## Inputs and failure cases`, criteria as commands) only warns; a story's spec new or changed takes the new shape. Shape check:
`kb.py check spec <date>-<slug>`.

**Shape of `current-state.md`:** only the current state, overwritten, never appended to; no history (dates of measurements, PR
numbers, "used to…"), no how-to or experiment figures: details live in `specs/` and `decisions/`, this file only points to them.
It has a size limit. Check: `kb.py check current-state`.
"""}
MAP_HEAD = ("Area", "Component", "Status", "Description", "Check")         # the header of the skeleton's table when it has five columns


def skeleton_table(cols):
    """A table of `cols` columns with one placeholder row: the skeleton of a current-state whose profile requires a table."""
    head = list(MAP_HEAD) if cols == len(MAP_HEAD) else ["Column %d" % (i + 1) for i in range(cols)]
    return "\n## Components\n\n| %s |\n|%s\n| (none yet) |%s\n" % (" | ".join(head), "---|" * cols, " |" * (cols - 1))


CURRENT_STATE = {"vi": """# Hiện trạng — repo này

Chỉ ghi trạng thái hiện hành, viết đè khi repo đổi. Không lịch sử, không cách làm: chi tiết ở `kb/specs/` và `kb/decisions/`.

## Đang chạy

(chưa ghi — mỗi dòng một khẳng định đúng ngay bây giờ: "X chạy ở Y", "Z do W đảm nhận")

## Chưa có / đang tắt

(chưa ghi)
""", "en": """# Current state of this repo

Only the current state, overwritten when the repo changes. No history, no how-to: details are in `kb/specs/` and `kb/decisions/`.

## Running

(none yet: one line per claim that is true right now: "X runs on Y", "Z is handled by W")

## Missing / switched off

(none yet)
"""}
# `{fill}` is `tokens.spec.placeholder`; the section names of the spec template are the other `tokens.spec` keys
TEMPLATES = {"vi": {
    "intent": """---
description: "{fill}: một dòng — hiện trong issue theo dõi>"
---

# {fill}: tiêu đề>

*Ghi lại bằng lời người đặt — {date}.*

{fill}: yêu cầu gốc bằng lời của người đặt, 1-2 đoạn. Không phải thiết kế, không phải kế hoạch.>
""",
    "plan": """---
description: "{fill}: một dòng — plan này giao gì>"
issue: {fill}: số issue của chủ đề, hoặc bỏ dòng>
focus: {fill}: P<n>, trọng tâm của chủ đề>
---

# Plan — {fill}: chủ đề>

Intent: {fill}: kb/intent/… của chủ đề, hoặc bỏ> · Spec: {fill}: kb/specs/…, hoặc bỏ> · Issue: #{fill}: số>

Plan giữ cách làm: hướng đi và các PR, mỗi PR một hàng. Plan sống: khi code dạy điều mới, sửa plan và spec trong cùng PR; đổi
một AC của story thì hỏi chủ repo. Phiên nhận một hàng ghi `plan: <file này>#<hàng>` vào frontmatter intent của nó;
`kb.py plan status <file này>` đọc trạng thái từ GitHub. PR bị bỏ → `dropped: <lý do>` ở ô Link. Hàng release thêm cột Version.

## Hướng đi

{fill}: hướng đi, thứ tự các hàng và vì sao>

## Rows

| Row | Title | How | Delivers | Depends on | Trust touches | Link |
|---|---|---|---|---|---|---|
| A | {fill}: kết quả ngắn của PR, khoảng 60 ký tự, không đường dẫn, không code> | {fill}: cách làm của PR này, chạm vào đâu> | AC{fill}: số> (tiêu chí {fill}: số>) | — | {fill}: none, hoặc `<kind> [<owner/repo>:]<path> [<object>] [Stops: <words>]`, nối bằng ;> | — |

## Decisions

- {fill}: YYYY-MM-DD HH:MM> — "{fill}: lời của chủ repo, nguyên văn>" — [{fill}: nơi nói>]({fill}: link>)
""",
    "spec": """---
description: "{fill}: một dòng — spec này làm gì>"
---

# {fill}: tên spec>

Intent: {intent}

## {goal}

1. {fill}: điều phải đúng khi xong, nói bằng kết quả người thấy được> → AC{fill}: số>

## {constraints}

- {fill}: ràng buộc cứng: bảo mật, chi phí, tương thích; không phải cách làm>

## {criteria}

1. Khi {fill}: tình huống>, thì {fill}: hành vi thấy được>. → AC{fill}: số>

## {risks}

Tác nhân: {fill}: ai viết được mỗi đầu vào của thay đổi, bằng công cụ gì (người dùng, agent và rào chắn của nó, repo, pod khác…)>
Lớp: {fill}: thường | bảo mật | tin cậy, và vì sao; tệp khớp `merge.deny_globs` thì là bảo mật>

1. {fill}: rủi ro test phải phủ: đầu vào xấu, lạ, rỗng, quá cỡ, đồng thời, hỏng giữa chừng>

## {clarify}

{fill}: điểm cần làm rõ, mỗi điểm kèm đề xuất và lý do; không có thì ghi "không có">
""",
}, "en": {
    "intent": """---
description: "{fill}: one line, shown in the tracking issue>"
---

# {fill}: title>

*Recorded in the words of the person who gave the work — {date}.*

{fill}: the original request in the words of the person who made it, 1-2 paragraphs. Not a design, not a plan.>
""",
    "plan": """---
description: "{fill}: one line, what this plan delivers>"
issue: {fill}: the topic's issue number, or drop the line>
focus: {fill}: P<n>, the topic's focus>
---

# Plan — {fill}: topic>

Intent: {fill}: kb/intent/… of the topic, or drop it> · Spec: {fill}: kb/specs/…, or drop it> · Issue: #{fill}: number>

The plan holds the how: the approach and the PRs, one row per PR. It is living: when the code teaches something, update the plan
and the spec in the same PR; changing an AC of the story needs the owner's word. The session that takes a row writes
`plan: <this file>#<row>` into its intent's frontmatter; `kb.py plan status <this file>` reads the state from GitHub. A dropped
PR → `dropped: <reason>` in its Link cell. A release row adds a Version column.

## Approach

{fill}: the approach, the order of the rows and why>

## Rows

| Row | Title | How | Delivers | Depends on | Trust touches | Link |
|---|---|---|---|---|---|---|
| A | {fill}: the outcome in about 60 characters, no path, no code> | {fill}: how this PR does it, what it touches> | AC{fill}: n> (criteria {fill}: n>) | — | {fill}: none, or `<kind> [<owner/repo>:]<path> [<object>] [Stops: <words>]`, `;` between them> | — |

## Decisions

- {fill}: YYYY-MM-DD HH:MM> — "{fill}: the owner's words, verbatim>" — [{fill}: where>]({fill}: link>)
""",
    "spec": """---
description: "{fill}: one line, what this spec does>"
---

# {fill}: spec name>

Intent: {intent}

## {goal}

1. {fill}: what must be true when done, said as a result a person can see> → AC{fill}: n>

## {constraints}

- {fill}: a hard constraint: security, cost, compatibility; not how it is built>

## {criteria}

1. When {fill}: the situation>, then {fill}: the behaviour a person sees>. → AC{fill}: n>

## {risks}

Actors: {fill}: who can write each input of the change, with what tool (the user, an agent and its guard, the repo, another pod…)>
Layer: {fill}: normal | security | trust, and why; a file matching `merge.deny_globs` makes it security>

1. {fill}: a risk the tests must cover: a hostile, odd, empty, oversized, concurrent or half-failing input>

## {clarify}

{fill}: an open point, each with a recommendation and why; with none, write "none">
""",
}}
INTENT_BLANK = {"vi": "{fill}: đường dẫn kb/intent/…>", "en": "{fill}: path kb/intent/…>"}
# The real-run record (`kb.py new real-run`, kb/records/<date>-<slug>-real-run.md): the same labels in every language, as CARDS are.
# One `## Run <n>` section per command run; `real_run_problems` judges the fields.
REAL_RUN_BODY = """---
description: "{fill}: one line, what was run for this story>"
story: {intent}
ac: {fill}: the AC ids this run shows, AC<n>, AC<m>>
---

# Real run — {fill}: story>

## Run 1

Command: `{fill}: the command as typed>`
UTC: {fill}: YYYY-MM-DDTHH:MM:SSZ>
Run log id: {fill}: the id the run printed>

```text
{fill}: the output excerpt>
```
"""
# The card an intent of each type carries (`kb.py new intent --type`): a task's and a bug's headings are the same in every language,
# as INPUTS is; a story's labels are the repository's language (story_problems_v2 reads both). CARDS names the first story card.
CARDS = {"story": ("Story", "Acceptance criteria", "Not doing", "Measure"), "task": ("What", "Why", "Check"),
         "bug": ("Reproduce", "Expected", "Test")}
CARD_BODY = {
    "story": {"vi": """
**Là** {fill}: ai>, **tôi muốn** {fill}: điều muốn có>, **để** {fill}: vì sao>.

**Tiêu chí chấp nhận (AC)**
1. Khi {fill}: tình huống>, thì {fill}: điều hệ thống làm, một hoặc hai câu>

**Không làm**
- {fill}: một dòng ngắn, hoặc "không có">

**Câu hỏi**
1. {fill}: câu hỏi, tối đa 3; bỏ phần này khi không còn câu nào>
   - **Vì sao có câu hỏi này:** {fill}: tình huống buộc phải chọn, kèm một ví dụ>
   - **Mỗi phương án nghĩa là gì:** {fill}: (a) …, (b) …, theo việc hằng ngày của người hỏi>
   - **Tác động:** {fill}: mỗi phương án tốt hơn, tệ hơn ở đâu; điều gì khó quay lại>
   - **Đề xuất:** {fill}: phương án>. Lý do: {fill}: vì sao>.
""", "en": """
**As** {fill}: who>, **I want** {fill}: what>, **so that** {fill}: why>.

**Acceptance criteria**
1. When {fill}: the situation>, then {fill}: what the system does, in one or two sentences>

**Out of scope**
- {fill}: one short line, or "none">

**Questions**
1. {fill}: a question, 3 at most; drop this part when none is left>
   - **Why this question:** {fill}: the situation that forces the choice, with one example>
   - **What each option means:** {fill}: (a) …, (b) …, in the day-to-day of the person who asked>
   - **Impact:** {fill}: what each option makes better or worse; what is hard to undo>
   - **Recommendation:** {fill}: an option>. Because: {fill}: why>.
"""},
    "task": "\n## What\n\n{fill}: what is done>\n\n## Why\n\n{fill}: why now>\n\n## Check\n\n{fill}: the command that proves it>\n",
    "bug": "\n## Reproduce\n\n{fill}: the steps and what happens>\n\n## Expected\n\n{fill}: what should happen>\n\n"
           "## Test\n\n{fill}: the test that is red before the fix>\n",
}
