#!/bin/bash
# =============================================================================
# Gate: the cap on the PR body (plugins/vibemaestro-sdlc/gates/pr_body.py): 3000 characters, summary 10 lines, evidence 30 lines
# =============================================================================
# Run: bash tests/test-gates-body.sh
#
#   [L] the total: exactly the limit passes, one over is red; characters not bytes; CRLF and surrounding whitespace; no headings
#   [S] the sections: summary 10/11 and evidence 30/31 lines, blank lines, fence delimiters, sub-headings, flow and criteria lines
#   [H] the headings: levels, case, emphasis, colon, closing hashes, setext, a suffix, fences, a heading twice, the `en` tokens
#   [K] the config: each limit at 0 is off, a custom limit, an invalid value is rc 65 naming the key
#   [G] --pr through a fake gh (red, green, a null body, gh failing, --repo), --body-file, usage
#   [B] the base-ref rule: a PR that raises its own limit is judged by the base; a bad ref; the standard library only
#   [A] a story's PR: no criteria section, an AC with no line, a tick the evidence does not name, the key branch, the head decides,
#       a type changed at the head, --branch and --pr (a head that cannot be read is rc 2); task and other PRs as before; an
#       installed copy without the parser warns, one with kb-check checks; the intent deleted or renamed at the head, a story
#       with no AC, --branch read at that branch, a fetch on a full clone, branch.intent_prefix and the en heading
#   [C] a closing keyword (every form GitHub links, also in an HTML comment) aimed at an issue whose intent says `type: story` at the
#       base or the head is red, naming `Part of #N`; a task, a bug, no intent, another repository, a fence or a code span: as before
#   [D] the ship skill, the before-ready rule and the reviewer brief say when to tick an AC and that the round checks the ticks
#   [T] the reviewer brief maps each changed hunk to what it serves; an untraced one is resolved in the PR and opens no round
#   [X] what GitHub does not show or reads alike: headings in HTML comments and list fences, look-alike headings (spaces, invisible
#       characters, emoji, numbers, links, NFD), `<h2>`, the not-run note, a hostile long line, characters outside the BMP
#   [R] the tail section (`<!-- pr-body:tail -->` to the next heading of the body shape): out of max_chars and every line count,
#       capped by pr.body.tail_max_chars (4000); a real-size block of 22 rule answers; the marker in a fence or a comment, twice
# The workflow template is tested by tests/test-gates-workflows.sh; open_pr.py's refusal by tests/test-core-pr.sh ([P12]).
# Real git, a fake gh, no network, no sleep.
# =============================================================================
set -uo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SRC_ROOT=$(CDPATH= cd -- "$HERE/.." && pwd)
# shellcheck source=fixtures/lib.sh
. "$HERE/fixtures/lib.sh"
# shellcheck source=fixtures/flow.sh
. "$HERE/fixtures/flow.sh"
# shellcheck source=fixtures/ports.sh
. "$HERE/fixtures/ports.sh"
# shellcheck source=fixtures/gates.sh
. "$HERE/fixtures/gates.sh"

PLUGIN="$SRC_ROOT/plugins/vibemaestro-sdlc"
TMP=$(mktemp -d); TMP=$(cd "$TMP" && pwd -P)
trap 'rm -rf "$TMP"' EXIT
clean_env "$TMP"
[ -f "$PLUGIN/gates/pr_body.py" ] && ok "the gate exists" || { bad "the gate is missing"; summary; exit 1; }

PB() { printf '%s' "$1/gates/pr_body.py"; }
cfgrepo() { local r; r=$(mk_repo t); put_cfg "$r" "$1"; echo "$r"; }

# mkbody <summary lines> <evidence lines> [total characters] — the shape open_pr.py builds, in the vi tokens; the flow section is padded
# with one line of `y` so that the whole body is exactly <total> characters once stripped
mkbody() {
  python3 - "$1" "$2" "${3:-0}" <<'PY'
import sys
s, e, total = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
b = ("## Tóm tắt\n\n" + "\n".join("s%d" % i for i in range(s)) + "\n\n## Bằng chứng chạy\n\n```\n"
     + "\n".join("e%d" % i for i in range(e)) + "\n```\n\n## Luồng\n\n- [x] a\n")
if total:
    b = b.rstrip("\n") + "\n" + "y" * (total - len(b.rstrip("\n")) - 1)
sys.stdout.write(b)
PY
}
# gb <repo> <body text> [gate args...] — run the gate on a body, from a file; sets RC and OUT
gb() {
  local r=$1 t=$2; shift 2
  printf '%s' "$t" > "$TMP/body.md"
  RC=0; OUT=$(cenv python3 "$PB_P" --cwd "$r" --body-file "$TMP/body.md" "$@" 2>&1) || RC=$?
}
# gbr — gb for a red-expected run: through capped
gbr() {
  local r=$1 t=$2; shift 2
  printf '%s' "$t" > "$TMP/body.md"
  RC=0; OUT=$(capped cenv python3 "$PB_P" --cwd "$r" --body-file "$TMP/body.md" "$@" 2>&1) || RC=$?
}
# the gate of the copy under test: families set PB_P
fam_total() {
  local p=$1 r b; PB_P=$(PB "$p"); r=$(cfgrepo '{}')
  gb "$r" "$(mkbody 10 30 3000)"; want 0 "[L] a body of exactly 3000 characters (10 summary lines, 30 evidence lines): green"
  [ "$(printf '%s' "$(mkbody 10 30 3000)" | python3 -c 'import sys; print(len(sys.stdin.read().strip()))')" = 3000 ] && ok "[L] …control: the body is 3000 characters" || bad "[L] the fixture is not 3000 characters"
  gb "$r" "$(mkbody 10 30 3001)"; want 1 "[L] one character over: red" "over pr.body.max_chars (3000)"
  has_q "3001 characters" && ok "[L] …the numbers are in the message" || bad "[L] no count in: $OUT"
  gb "$r" "$(python3 -c 'print("x" * 3000, end="")')"; want 0 "[L] no headings, 3000 characters: green (judged on the total only)"
  gb "$r" "$(python3 -c 'print("x" * 3001, end="")')"; want 1 "[L] no headings, 3001 characters: red"
  gb "$r" "$(python3 -c 'print("line\n" * 40, end="")')"; want 0 "[L] no headings and 40 short lines: green (nothing to count lines on)"
  gb "$r" ""; want 0 "[L] an empty body: green"
  gb "$r" "$(python3 -c 'print("é" * 3000, end="")')"; want 0 "[L] 3000 accented characters (6000 bytes): green, the unit is the character"
  gb "$r" "$(python3 -c 'print("\n\n  " + "x" * 3000 + "  \n\n", end="")')"; want 0 "[L] leading and trailing whitespace is not counted"
  python3 -c 'import sys; sys.stdout.buffer.write(("ab\n" * 1000)[:2999].replace("\n", "\r\n").encode())' > "$TMP/crlf.md"
  RC=0; OUT=$(cenv python3 "$PB_P" --cwd "$r" --body-file "$TMP/crlf.md" 2>&1) || RC=$?
  want 0 "[L] 1000 lines of CRLF (about 3999 bytes, 2999 characters read as LF): green, a CRLF is one character"
  RC=0; OUT=$(cenv python3 "$PB_P" --cwd "$r" --body-file - < "$TMP/crlf.md" 2>&1) || RC=$?
  want 0 "[L] --body-file - reads stdin"
}

fam_sections() {
  local p=$1 r; PB_P=$(PB "$p"); r=$(cfgrepo '{}')
  gb "$r" "$(mkbody 10 5)"; want 0 "[S] summary of 10 lines: green"
  gb "$r" "$(mkbody 11 5)"; want 1 "[S] summary of 11 lines: red" "pr.body.summary_max_lines (10)"
  has_q "11 non-empty lines" && ok "[S] …with the count" || bad "[S] no count in: $OUT"
  gb "$r" "$(mkbody 3 30)"; want 0 "[S] evidence of 30 lines: green"
  gb "$r" "$(mkbody 3 31)"; want 1 "[S] evidence of 31 lines: red" "pr.body.evidence_max_lines (30)"
  gb "$r" "$(mkbody 11 31)"; want 1 "[S] both over: red"
  [ "$(printf '%s\n' "$OUT" | grep -c '^  - ')" = 2 ] && ok "[S] …each violation on its own line" || bad "[S] not two violation lines: $OUT"
  gb "$r" "$(python3 -c 'print("## Tóm tắt\n\n" + "a\n\n\n" * 10 + "\n## Bằng chứng chạy\nx\n", end="")')"; want 0 "[S] ten lines with blank lines between: blank lines are not counted"
  gb "$r" "$(python3 -c 'print("## Tóm tắt\n\n" + "a\n" * 8 + "### Rủi ro\nb\nc\nd\n\n## Bằng chứng chạy\nx\n", end="")')"; want 1 "[S] a sub-heading of the author's own does not end the summary: 12 lines" "pr.body.summary_max_lines (10)"
  gb "$r" "$(python3 -c 'print("## Tóm tắt\nx\n## Tiêu chí chấp nhận\n" + "- [ ] c\n" * 40 + "## Bằng chứng chạy\ny\n## Luồng\n" + "- [x] f\n" * 40, end="")')"; want 0 "[S] 40 criteria lines and 40 flow lines are not the summary or the evidence: green"
  gb "$r" "$(python3 -c 'print("Closes #1\nPatch for #2\n\n## Tóm tắt\n" + "a\n" * 10 + "## Bằng chứng chạy\nb\n", end="")')"; want 0 "[S] lines above the summary are not the summary"
  gb "$r" "$(python3 -c 'print("## Tóm tắt\nx\n## Bằng chứng chạy\n~~~~\n" + "e\n" * 30 + "~~~~\n", end="")')"; want 0 "[S] a tilde fence around 30 evidence lines: its delimiters are free"
  gb "$r" "$(python3 -c 'print("## Tóm tắt\nx\n## Bằng chứng chạy\n```\n" + "e\n" * 31 + "```\n", end="")')"; want 1 "[S] the same with 31: red"
  gb "$r" "$(python3 -c 'print("## Tóm tắt\nx\n## Bằng chứng chạy\n" + "<!-- hidden -->\n" * 31, end="")')"; want 1 "[S] HTML comment lines are body: 31 of them are red"
}

fam_headings() {
  local p=$1 r; PB_P=$(PB "$p"); r=$(cfgrepo '{}')
  local eleven; eleven=$(python3 -c 'print("a\n" * 11, end="")')
  local h
  for h in '### Tóm tắt' '# Tóm tắt' '###### Tóm tắt' '## tóm tắt' '## TÓM TẮT' '## Tóm tắt:' '## **Tóm tắt**' '## _Tóm tắt_' '## Tóm tắt ##' '## Tóm tắt (vòng 2)' '   ## Tóm tắt' '##  Tóm tắt  '; do
    gb "$r" "$h
$eleven"; want 1 "[H] the heading «$h» finds the summary: 11 lines are red" "pr.body.summary_max_lines (10)"
  done
  gb "$r" "Tóm tắt
---
$eleven"; want 1 "[H] a setext heading (underlined with ---) finds the summary" "pr.body.summary_max_lines (10)"
  gb "$r" "Tóm tắt
===
$eleven"; want 1 "[H] a setext heading (underlined with ===) finds the summary" "pr.body.summary_max_lines (10)"
  gb "$r" "Tóm tắt
---
$eleven"; want 1 "[H] the setext heading and its underline are not counted as lines (11, not 13)" "11 non-empty lines"
  gb "$r" "## Tóm tắtdài
$eleven"; want 0 "[H] «Tóm tắtdài» is another word, not the token: not a heading, so no line count (green)"
  gb "$r" "    ## Tóm tắt
$eleven"; want 0 "[H] an indented code block is not a heading: green"
  gb "$r" "#Tóm tắt
$eleven"; want 0 "[H] «#Tóm tắt» without a space is not a heading: green"
  gb "$r" "## Summary
$eleven"; want 0 "[H] «Summary» is not the token of the vi preset: green (judged on the total only)"
  gb "$r" "## Tóm tắt
$(python3 -c 'print("a\n" * 6, end="")')
## Tóm tắt
$(python3 -c 'print("b\n" * 6, end="")')"; want 1 "[H] a summary heading twice counts as the sum (6 + 6)" "pr.body.summary_max_lines (10)"
  gb "$r" "## Tóm tắt
x
## Bằng chứng chạy
\`\`\`
## Luồng
$(python3 -c 'print("e\n" * 30, end="")')
\`\`\`
## Luồng
- [x] a"; want 1 "[H] a flow heading inside the evidence fence does not end the evidence: 31 lines" "pr.body.evidence_max_lines (30)"
  gb "$r" "## Tóm tắt
\`\`\`
$eleven
## Bằng chứng chạy
b"; want 1 "[H] an unclosed fence runs to the end: the evidence heading in it is text, 13 summary lines" "13 non-empty lines"
  gb "$r" "## Tóm tắt
$eleven
## Bằng chứng chạy
b"; want 1 "[H] control: the evidence heading right after the summary ends it (11 lines, red)"
  local rr; rr=$(cfgrepo '{"language": "en"}')
  gb "$rr" "## Summary
$eleven"; want 1 "[H] language en: «Summary» finds the summary" "pr.body.summary_max_lines (10)"
  gb "$rr" "## Run evidence
$(python3 -c 'print("e\n" * 31, end="")')"; want 1 "[H] language en: «Run evidence» finds the evidence" "pr.body.evidence_max_lines (30)"
  gb "$rr" "## Tóm tắt
$eleven"; want 0 "[H] language en: the vi heading is no longer a heading: green"
  rr=$(cfgrepo '{"tokens": {"summary_heading": "What changed"}}')
  gb "$rr" "## What changed
$eleven"; want 1 "[H] a custom tokens.summary_heading is the one searched" "pr.body.summary_max_lines (10)"
}

fam_hidden() {
  local p=$1 r h; PB_P=$(PB "$p"); r=$(cfgrepo '{}')
  local forty; forty=$(python3 -c 'print("\n".join("s%d" % i for i in range(40)), end="")')
  gb "$r" "## Tóm tắt
s1
<!--
## Tiêu chí chấp nhận
-->
$forty"; want 1 "[X] a criteria heading hidden in an HTML comment does not cut the summary: 41 lines" "pr.body.summary_max_lines (10)"
  gb "$r" "## Bằng chứng chạy

<!--
## Luồng
-->
$forty"; want 1 "[X] a flow heading hidden in an HTML comment does not cut the evidence" "pr.body.evidence_max_lines (30)"
  gb "$r" "## Bằng chứng chạy
<!-- ## Luồng -->
$forty"; want 1 "[X] the same on one line" "pr.body.evidence_max_lines (30)"
  gb "$r" "## Tóm tắt
<!-- a note --> text
$forty
<!--
## Bằng chứng chạy
-->"; want 1 "[X] an evidence heading hidden inside the summary does not start the evidence: the lines stay in the summary" "pr.body.summary_max_lines (10)"
  gb "$r" "## Tóm tắt
a
<!-- closed -->
## Bằng chứng chạy
$forty"; want 1 "[X] control: a heading after a closed comment is a heading (the evidence has 40 lines)" "pr.body.evidence_max_lines (30)"
  gb "$r" "## Tóm tắt
- \`\`\`
  ## Tiêu chí chấp nhận
  \`\`\`
$forty"; want 1 "[X] a fence opened inside a list item hides its heading: 41 summary lines" "pr.body.summary_max_lines (10)"
  gb "$r" "## Tóm tắt

Rename the \`<!--\` handling.

## Bằng chứng chạy

\`\`\`
$(python3 -c 'print("\n".join("e%d" % i for i in range(20)), end="")')
\`\`\`

## Luồng

- [x] a"; want 0 "[X] a <!-- in the middle of a line is plain text: it opens no comment (20 evidence lines, green)"
  gb "$r" "## Tiêu chí chấp nhận
- [ ] a
x <!--
## Bằng chứng chạy
$forty"; want 1 "[X] a <!-- in the middle of a line does not hide the evidence heading after it" "pr.body.evidence_max_lines (30)"
  gb "$r" "## Tiêu chí chấp nhận
- [ ] a
<!-->
## Bằng chứng chạy
$forty"; want 1 "[X] <!--> is a comment that ends where it starts: the evidence heading after it counts" "pr.body.evidence_max_lines (30)"
  gb "$r" "## Tiêu chí chấp nhận
- [ ] a
<!--
a note
-->
## Bằng chứng chạy
$forty"; want 1 "[X] control: a heading after a multi-line comment block is a heading" "pr.body.evidence_max_lines (30)"
  gb "$r" "## Tiêu chí chấp nhận
- [ ] a
    <!--
## Bằng chứng chạy
$forty"; want 1 "[X] a 4-space indented <!-- is no comment block: the heading after it counts" "pr.body.evidence_max_lines (30)"
  gb "$r" "## Tiêu chí chấp nhận
- [ ] a
para
    \`\`\`
## Bằng chứng chạy
$forty"; want 1 "[X] an indented fence line after a paragraph opens no fence: the heading after it counts" "pr.body.evidence_max_lines (30)"
  gb "$r" "## Tiêu chí chấp nhận
- [ ] a
## Bằng chứng chạy ($(python3 -c 'print("x" * 500, end="")'))
$forty"; want 1 "[X] a heading of more than 500 characters is still a heading" "pr.body.evidence_max_lines (30)"
  gb "$r" "x <!--
## Tóm tắt
$forty"; want 1 "[X] a <!-- before the summary heading does not hide it" "pr.body.summary_max_lines (10)"
  gb "$r" "## Bằng chứng chạy
x
## 9 Luồng
$forty"; want 1 "[X] a heading that only looks like the flow heading (## 9 Luồng) does not end the evidence" "pr.body.evidence_max_lines (30)"
  gb "$r" "## Tiêu chí chấp nhận
- [ ] a
## 9 Bằng chứng chạy
$forty"; want 1 "[X] …but one that looks like the evidence heading starts it from outside a measured section (lenient to start)" "pr.body.evidence_max_lines (30)"
  gb "$r" "## Tóm tắt
mở
### Luồng xử lý
$(python3 -c 'print("\n".join("d%d" % i for i in range(20)), end="")')
## Bằng chứng chạy
x"; want 1 "[X] a summary sub-heading that starts with the flow word (### Luồng xử lý) does not end the summary" "pr.body.summary_max_lines (10)"
  gb "$r" "## Bằng chứng chạy
x
### Tiêu chí chấp nhận (nháp)
$forty"; want 1 "[X] an evidence sub-heading that starts with the criteria words does not end the evidence" "pr.body.evidence_max_lines (30)"
  local rr; rr=$(cfgrepo '{"language": "en"}')
  gb "$rr" "## Summary
mo
### Flow of data
$(python3 -c 'print("\n".join("d%d" % i for i in range(20)), end="")')"; want 1 "[X] language en: ### Flow of data does not end the summary" "pr.body.summary_max_lines (10)"
  gb "$r" "## Bằng chứng chạy
$(python3 -c 'print("\n".join("e%d" % i for i in range(20)), end="")')
## Luồng ##
$(python3 -c 'print("\n".join("f%d" % i for i in range(12)), end="")')"; want 0 "[X] a flow heading with an ATX closing sequence (## Luồng ##) still ends the evidence: 20 lines, green"
  local honest n3=0 H3; mapfile -t H3 < <(python3 - <<'PY'
for h in ["## B\u1eb1ng ch\u1ee9ng ch\u1ea1y:", "## 2. B\u1eb1ng ch\u1ee9ng ch\u1ea1y", "## **B\u1eb1ng ch\u1ee9ng ch\u1ea1y**", "## B\u1eb1ng ch\u1ee9ng ch\u1ea1y (v\u00f2ng 2)", "### B\u1eb1ng ch\u1ee9ng ch\u1ea1y th\u1eed"]:
    print(h)
PY
)
  for honest in "${H3[@]}"; do
    n3=$((n3+1))
    gb "$r" "## Tóm tắt
a
b
c
$honest
$(python3 -c 'print("\n".join("e%d" % i for i in range(20)), end="")')
## Luồng
- [x] a"; want 0 "[X] honest evidence heading #$n3 «$honest» after a 3-line summary and before 20 lines: summary 3, evidence 20, green (a lenient heading switches by design: the total cap bounds the rest)"
  done
  gb "$r" "## Tóm tắt
a
## Bằng chứng chạy
$(python3 -c 'print("\n".join("e%d" % i for i in range(31)), end="")')"; want 1 "[X] control: the exact evidence heading still switches from the summary" "pr.body.evidence_max_lines (30)"
  local eleven; eleven=$(python3 -c 'print("a\n" * 11, end="")')
  local FILL n2=0; mapfile -t FILL < <(python3 - <<'PY'
for ch in ["\u200e", "\u202e", "\u2066", "\u061c", "\u034f", "\u115f", "\u1160", "\u3164", "\uffa0", "\U000e0020"]:
    print("## T\u00f3" + ch + "m t\u1eaft")
PY
)
  for h in "${FILL[@]}"; do
    n2=$((n2+1))
    gb "$r" "$h
$eleven"; want 1 "[X] invisible or filler character #$n2 inside the heading word does not hide the summary" "pr.body.summary_max_lines (10)"
  done
  local nl; nl=$(cenv python3 "$p/scripts/sdlc_config.py" get tokens.not_run_note --root "$r")
  gb "$r" "## Bằng chứng chạy
$(python3 -c 'import sys; print((sys.argv[1] + "\n") * 35, end="")' "$nl")"; want 1 "[X] the not-run note repeated 35 times is 35 lines: only the first one is the kit's" "pr.body.evidence_max_lines (30)"
  local eleven; eleven=$(python3 -c 'print("a\n" * 11, end="")')
  local HEADS n=0; mapfile -t HEADS < <(python3 - <<'PY'
for h in ["## T\u00f3m\u00a0t\u1eaft", "## T\u00f3m  t\u1eaft", "## \u200bT\u00f3m t\u1eaft", "## ~~T\u00f3m t\u1eaft~~", "## \U0001f4dd T\u00f3m t\u1eaft",
          "## 1. T\u00f3m t\u1eaft", "## [T\u00f3m t\u1eaft](x)", "## `T\u00f3m t\u1eaft`", "<h2>T\u00f3m t\u1eaft</h2>", "<h3 id=x>T\u00f3m t\u1eaft",
          "## T\u00f3m\u200b t\u1eaft", "## <b>T\u00f3m t\u1eaft</b>"]:
    print(h)
PY
)
  for h in "${HEADS[@]}"; do
    n=$((n+1))
    gb "$r" "$h
$eleven"; want 1 "[X] look-alike heading #$n «$h» finds the summary" "pr.body.summary_max_lines (10)"
  done
  gb "$r" "$(python3 -c 'import unicodedata; print(unicodedata.normalize("NFD", "## Tóm tắt") + "\n" + "a\n" * 11, end="")')"; want 1 "[X] a heading in NFD (decomposed accents) finds the summary" "pr.body.summary_max_lines (10)"
  gb "$r" "$(python3 -c 'print("\u00a0\u00a0## Tóm tắt\n" + "a\n" * 11, end="")')"; want 0 "[X] control: a non-breaking-space INDENT is not a markdown indent: not a heading (green)"
  local note; note=$(cenv python3 "$p/scripts/sdlc_config.py" get tokens.not_run_note --root "$r")
  gb "$r" "## Bằng chứng chạy

$note

\`\`\`
$(python3 -c 'print("\n".join("e%d" % i for i in range(30)), end="")')
\`\`\`"; want 0 "[X] the not-run note above 30 evidence lines is the kit's own line: green"
  gb "$r" "## Bằng chứng chạy

$note

\`\`\`
$(python3 -c 'print("\n".join("e%d" % i for i in range(31)), end="")')
\`\`\`"; want 1 "[X] …and 31 lines with it are red" "pr.body.evidence_max_lines (30)"
  gb "$r" "$(python3 -c 'print("😀" * 3000, end="")')"; want 0 "[X] 3000 characters outside the BMP: green (a character, not a UTF-16 unit)"
  gb "$r" "$(python3 -c 'print("😀" * 3001, end="")')"; want 1 "[X] 3001: red"
  local rr; rr=$(cfgrepo '{"pr": {"body": {"max_chars": 0}}}')
  printf '## a%*sb\n' 60000 '' > "$TMP/long.md"
  RC=0; OUT=$(cenv timeout 5 python3 "$PB_P" --cwd "$rr" --body-file "$TMP/long.md" 2>&1) || RC=$?
  want 0 "[X] a 60000-character line that starts like a heading is judged at once (no 5-second timeout)"
}

fam_config() {
  local p=$1 r; PB_P=$(PB "$p"); r=$(cfgrepo '{"pr": {"body": {"max_chars": 0}}}')
  gb "$r" "$(python3 -c 'print("x" * 20000, end="")')"; want 0 "[K] max_chars 0: the total is not limited"
  r=$(cfgrepo '{"pr": {"body": {"summary_max_lines": 0}}}')
  gb "$r" "$(mkbody 80 5)"; want 0 "[K] summary_max_lines 0: the summary is not limited"
  gb "$r" "$(mkbody 3 31)"; want 1 "[K] …the evidence limit still applies" "pr.body.evidence_max_lines (30)"
  r=$(cfgrepo '{"pr": {"body": {"evidence_max_lines": 0}}}')
  gb "$r" "$(mkbody 3 90)"; want 0 "[K] evidence_max_lines 0: the evidence is not limited"
  gb "$r" "$(mkbody 11 3)"; want 1 "[K] …the summary limit still applies"
  r=$(cfgrepo '{"pr": {"body": {"max_chars": 0, "summary_max_lines": 0, "evidence_max_lines": 0}}}')
  gb "$r" "$(mkbody 80 90 9000)"; want 0 "[K] all three at 0: nothing is limited"
  r=$(cfgrepo '{"pr": {"body": {"max_chars": 100, "summary_max_lines": 2, "evidence_max_lines": 3}}}')
  gb "$r" "$(python3 -c 'print("x" * 100, end="")')"; want 0 "[K] a custom max_chars 100: 100 characters green"
  gb "$r" "$(python3 -c 'print("x" * 101, end="")')"; want 1 "[K] …101 red" "pr.body.max_chars (100)"
  gb "$r" "## Tóm tắt
a
b
## Bằng chứng chạy
c
d
e"; want 0 "[K] custom summary 2 and evidence 3: at the limits green"
  gb "$r" "## Tóm tắt
a
b
c
## Bằng chứng chạy
c
d
e
f"; want 1 "[K] …one over each: red"
  r=$(cfgrepo '{"pr": {"body": {"max_chars": -1}}}'); gb "$r" "x"; want 65 "[K] a negative limit is rc 65 and names the key" pr.body.max_chars
  r=$(cfgrepo '{"pr": {"body": {"summary_max_lines": "ten"}}}'); gb "$r" "x"; want 65 "[K] a string limit is rc 65" pr.body.summary_max_lines
  r=$(cfgrepo '{"pr": {"body": {"evidence_max_lines": 1.5}}}'); gb "$r" "x"; want 65 "[K] a fractional limit is rc 65" pr.body.evidence_max_lines
  r=$(cfgrepo '{"pr": {"body": {"max_chars": "3000"}}}'); gb "$r" "x"; want 65 "[K] a wrong-typed limit (a string) is rc 65" pr.body.max_chars
  r=$(cfgrepo '{}')
  [ "$(cenv python3 "$p/scripts/sdlc_config.py" get pr.body.max_chars --root "$r" 2>&1)" = 3000 ] && ok "[K] the default max_chars is 3000" || bad "[K] default max_chars: $(cenv python3 "$p/scripts/sdlc_config.py" get pr.body.max_chars --root "$r" 2>&1)"
  [ "$(cenv python3 "$p/scripts/sdlc_config.py" get pr.body.summary_max_lines --root "$r" 2>&1)" = 10 ] && ok "[K] the default summary_max_lines is 10" || bad "[K] default summary_max_lines"
  [ "$(cenv python3 "$p/scripts/sdlc_config.py" get pr.body.evidence_max_lines --root "$r" 2>&1)" = 30 ] && ok "[K] the default evidence_max_lines is 30" || bad "[K] default evidence_max_lines"
  # an older body that still carries the flow checklist (open-pr.sh no longer writes it): it is read as before, never refused
  r=$(cfgrepo '{}'); gb "$r" "$(cat "$HERE/fixtures/pr-body-old-flow.md")"; want 0 "[K] an older body with its flow checklist (## Luồng and ticks) passes"
  gb "$r" "$(cat "$HERE/fixtures/pr-body-old-flow.md")
- [ ] one more flow line"; want 0 "[K] …its flow lines count toward the total only, not the evidence"
}

fam_gh() {
  local p=$1 d r; PB_P=$(PB "$p")
  d=$(mktemp -d "$TMP/gh.XXXXXX"); install_gate_gh "$d/bin" >/dev/null; r=$(cfgrepo '{}')
  prun() {  # prun <view json> [extra fixture json] [gate args...]
    python3 - "$d/fx.json" "$1" "${2:-{\}}" <<'PY'
import json, sys
out, view, extra = sys.argv[1:4]
fx = {"pr view": json.loads(view)}
fx.update(json.loads(extra)); json.dump(fx, open(out, "w"))
PY
    : > "$d/gh.log"
    RC=0; OUT=$(cenv PATH="$d/bin:$PATH" FAKE_GH_LOG="$d/gh.log" FAKE_GH_FX="$d/fx.json" python3 "$PB_P" --cwd "$r" --pr 246 "${@:3}" 2>&1) || RC=$?
  }
  prun "$(python3 -c 'import json; print(json.dumps({"body": "x" * 3001}))')"; want 1 "[G] --pr: the live body is over: red" "pr.body.max_chars (3000)"
  prun "$(python3 -c 'import json; print(json.dumps({"body": "x" * 3000}))')"; want 0 "[G] --pr: 3000 characters: green"
  grep -qF 'pr view 246' "$d/gh.log" && grep -qF -- '--json body' "$d/gh.log" && ok "[G] …the body is read through gh pr view --json body" || bad "[G] unexpected gh call: $(cat "$d/gh.log")"
  prun '{"body": null}'; want 0 "[G] a null body (gh prints null for an empty body): green"
  prun '{"body": "x"}' '{"__fail__": true}'; want 2 "[G] gh failing: rc 2, never green"
  prun '{"title": "no body key"}'; want 2 "[G] a view without a body key: rc 2, never green (gh always prints it)"
  prun '{"body": "x"}' '{}' --repo acme/service
  grep -qF -- '-R acme/service' "$d/gh.log" && ok "[G] --repo is passed to gh" || bad "[G] --repo not passed: $(cat "$d/gh.log")"
  RC=0; OUT=$(cenv python3 "$PB_P" --cwd "$r" 2>&1) || RC=$?; want 64 "[G] no --pr and no --body-file: usage, rc 64"
  RC=0; OUT=$(cenv python3 "$PB_P" --cwd "$r" --pr 1 --body-file x 2>&1) || RC=$?; want 64 "[G] both --pr and --body-file: rc 64"
  RC=0; OUT=$(cenv python3 "$PB_P" --cwd "$r" --pr 2>&1) || RC=$?; want 64 "[G] --pr with no number: rc 64"
  RC=0; OUT=$(cenv python3 "$PB_P" --cwd "$r" --body-file "$TMP/x" --bogus 2>&1) || RC=$?; want 64 "[G] an unknown flag: rc 64"
  RC=0; OUT=$(cenv python3 "$PB_P" --cwd "$r" --body-file "$TMP/does-not-exist.md" 2>&1) || RC=$?; want 2 "[G] a body file that cannot be read: rc 2, not green"
}

fam_base() {
  local p=$1 r; PB_P=$(PB "$p")
  r=$(mk_repo base); commit_cfg "$r" '{"pr": {"body": {"max_chars": 100}}}' "base: config"; G -C "$r" branch base
  G -C "$r" checkout -qb pr; commit_cfg "$r" '{"pr": {"body": {"max_chars": 0}}}' "head: removes the cap"
  local long; long=$(python3 -c 'print("x" * 150, end="")')
  gb "$r" "$long" --config-ref base; want 1 "[B] a PR that removes its own cap is judged by the base: red" "max_chars (100)"
  gb "$r" "$long"; want 0 "[B] control: without the ref the head's config applies: green"
  gb "$r" "$long" --config-ref no-such-ref; want 2 "[B] a ref that does not read: rc 2, not green"
  r=$(mk_repo nocfg); G -C "$r" branch base; put_cfg "$r" '{"pr": {"body": {"max_chars": 5}}}'
  gb "$r" "$long" --config-ref base; want 0 "[B] a base with no config file means the defaults (3000): 150 characters green"
  gb "$r" "$(python3 -c 'print("x" * 3001, end="")')" --config-ref base; want 1 "[B] …and 3001 is red under the defaults of the base" "max_chars (3000)"
  local rb; rb=$(mk_repo badbase); commit_cfg "$rb" '{"pr": {"body": {"max_chars": "x"}}}' "base: invalid"; G -C "$rb" branch base
  gb "$rb" "$long" --config-ref base; want 65 "[B] an invalid config AT THE BASE REF is rc 65 and names the key" pr.body.max_chars
  python3 - "$p/gates/pr_body.py" <<'PY' && ok "[B] the gate parses as Python 3.8 and imports only the standard library and the kit's story modules" || bad "[B] the gate is not Python 3.8 or imports something else"
import ast, sys
tree = ast.parse(open(sys.argv[1], encoding="utf-8").read(), feature_version=(3, 8))
allowed = {"json", "os", "re", "subprocess", "sys", "tempfile", "unicodedata", "gate_common", "kb_index", "kb_plan", "kb_parts"}
imports = set()
for n in ast.walk(tree):
    if isinstance(n, ast.Import):
        imports |= {a.name.split(".")[0] for a in n.names}
    elif isinstance(n, ast.ImportFrom):
        imports.add((n.module or "").split(".")[0])
sys.exit(1 if imports - allowed else 0)
PY
}

# story <file> <type> [extra frontmatter line] [AC lines…] — an intent in the story card's shape, its AC part as given (default AC1, AC2)
story() {
  local f=$1 t=$2 x=${3:-}; shift; shift; [ $# -gt 0 ] && shift
  mkdir -p "$(dirname "$f")"
  {
    printf -- '---\ntype: %s\nfocus: P1\n' "$t"; [ -z "$x" ] || printf '%s\n' "$x"
    printf -- '---\n\n# s\n\n**Tiêu chí chấp nhận (AC)**\n\n'
    if [ $# -gt 0 ]; then printf '%s\n' "$@"; else printf '1. Khi a, thì b.\n2. Khi c, thì d.\n'; fi
    printf '\n**Không làm**\n\n- x\n'
  } > "$f"
}
# acbody <criteria lines> <evidence lines> [summary] — a body of the shape open_pr.py builds; criteria "-" leaves the section out
acbody() {
  printf '## Tóm tắt\n\n%s\n\n' "${3:-s}"
  [ "$1" = - ] || printf '## Tiêu chí chấp nhận\n\n%s\n\n' "$1"
  printf '## Bằng chứng chạy\n\n```\n%s\n```\n' "$2"
}

fam_story() {
  local p=$1 r d sha; PB_P=$(PB "$p")
  r=$(mk_repo story)
  story "$r/kb/intent/2026-01-01-s.md" story
  story "$r/kb/intent/2026-01-02-k.md" story "key: ABC-7"
  story "$r/kb/intent/2026-01-03-t.md" task
  story "$r/kb/intent/2026-01-04-n.md" story "" '- no numbered AC here'
  G -C "$r" add -A; G -C "$r" commit -qm intents; G -C "$r" branch base
  for b in intent/2026-01-03-t intent/ABC-7-k intent/2026-01-04-n intent/2026-01-09-none; do G -C "$r" branch "$b"; done
  G -C "$r" checkout -qb intent/2026-01-01-s
  gbr "$r" "$(acbody - 'ok')" --branch intent/2026-01-01-s
  want 1 "[A] a story's PR with no criteria section: red" "no \`Tiêu chí chấp nhận\` section"
  has "$OUT" "      - [ ] AC2 <its text>" "[A] …naming the lines to add"
  gbr "$r" "$(acbody '- [ ] AC1 Khi a, thì b.' 'ok')" --branch intent/2026-01-01-s
  want 1 "[A] an AC of the story with no line: red" "AC2 of the story has no line"
  hasnt "$OUT" "AC1 of the story" "[A] …and only that AC"
  gbr "$r" "$(acbody $'- [ ] AC1 Khi a, thì b.\n- [x] AC2 Khi c, thì d.' 'bash tests/x.sh; echo rc=0')" --branch intent/2026-01-01-s
  want 1 "[A] a ticked AC the evidence does not name: red" "AC2 is ticked and the \`Bằng chứng chạy\` section names neither AC2"
  gbr "$r" "$(acbody $'- [x] AC1 Khi a, thì b.\n- [ ] AC2 Khi c, thì d.' 'AC12 ok')" --branch intent/2026-01-01-s
  want 1 "[A] AC12 in the evidence does not name AC1: red" "AC1 is ticked"
  gbr "$r" "$(acbody $'- [x] AC1 Khi a, thì b.\n- [ ] AC2 Khi c, thì d.' 'ok' 'AC1 is proved')" --branch intent/2026-01-01-s
  want 1 "[A] AC1 named in the summary, not the evidence: red" "AC1 is ticked"
  gbr "$r" "$(printf '## Tóm tắt\n\ns\n\n```\n## Tiêu chí chấp nhận\n- [ ] AC1\n- [ ] AC2\n```\n\n## Bằng chứng chạy\n\n```\nok\n```\n')" --branch intent/2026-01-01-s
  want 1 "[A] a criteria heading inside a code fence is no section: red" "no \`Tiêu chí chấp nhận\` section"
  gb "$r" "$(acbody $'- [x] AC1 Khi a, thì b.\n- [x] AC2 Khi c, thì d. `tests/t-two.sh`' $'$ bash tests/x.sh # test_ac1\nok\n$ bash tests/t-two.sh\nok')" --branch intent/2026-01-01-s
  want 0 "[A] every AC has a line, each tick named in the evidence (test_ac1, a code span of the line): green" "the story's 2 ACs each have a line"
  gb "$r" "$(acbody - 'ok')"
  want 0 "[A] --body-file without --branch: the ACs are not checked, as before"
  gb "$r" "$(acbody - 'ok')" --branch intent/2026-01-03-t
  want 0 "[A] a task's PR with no criteria section: green, as before"
  gb "$r" "$(acbody - 'ok')" --branch feat/x
  want 0 "[A] a branch that is not an intent's: green, as before"
  gbr "$r" "$(acbody - 'ok')" --branch intent/ABC-7-k
  want 1 "[A] the key branch intent/ABC-7-k finds its story by key: red" "AC1 <its text>"
  gb "$r" "$(acbody - 'ok')" --branch intent/2026-01-04-n
  want 0 "[A] a story with no numbered AC: nothing to check, green (no false red on a body open-pr built without a section)"
  gb "$r" "$(acbody - 'ok')" --branch intent/2026-01-09-none
  want 0 "[A] an intent branch with no intent file: green, as before"
  gbr "$r" "$(acbody - 'ok')" --branch intent/no-such-branch
  want 2 "[A] --branch naming no branch here: rc 2, never green" "is not a branch here"
  gbr "$r" "$(printf '## Tóm tắt\n\ns\n\n<!--\n## Tiêu chí chấp nhận\n- [ ] AC1\n- [ ] AC2\n-->\n\n## Bằng chứng chạy\n\n```\nok\n```\n')" --branch intent/2026-01-01-s
  want 1 "[A] a criteria heading inside an HTML comment is no section: red" "no \`Tiêu chí chấp nhận\` section"
  # the story at the PR head decides: an AC the PR adds needs its line
  story "$r/kb/intent/2026-01-01-s.md" story "" '1. Khi a, thì b.' '2. Khi c, thì d.' '3. Khi e, thì f.'
  G -C "$r" commit -qam "head: AC3"
  gbr "$r" "$(acbody $'- [ ] AC1 a\n- [ ] AC2 c' 'ok')" --branch intent/2026-01-01-s
  want 1 "[A] an AC added at the PR head with no line: red" "AC3 of the story has no line"
  gbr "$r" "$(acbody $'- [ ] AC1 a\n- [ ] AC2 c' 'ok')" --branch intent/2026-01-01-s --config-ref base
  want 1 "[A] with the base ref as CI passes it, the head's AC3 is asked for, not only the base's two" "AC3 of the story has no line"
  # --branch reads the story at that branch, wherever HEAD is (the base checked out has no AC3)
  G -C "$r" checkout -q base
  gbr "$r" "$(acbody $'- [ ] AC1 a\n- [ ] AC2 c' 'ok')" --branch intent/2026-01-01-s
  want 1 "[A] --branch is read at that branch, not at HEAD (the base): the head's AC3 is asked for" "AC3 of the story has no line"
  G -C "$r" checkout -q intent/2026-01-01-s
  # a story on the base whose type the head changes is still a story's PR, judged against the base
  story "$r/kb/intent/2026-01-01-s.md" task
  G -C "$r" commit -qam "head: type task"
  gbr "$r" "$(acbody - 'ok')" --branch intent/2026-01-01-s --config-ref base
  want 1 "[A] the head turns the base's story into a task: still a story's PR, red" "no \`Tiêu chí chấp nhận\` section"
  gb "$r" "$(acbody - 'ok')" --branch intent/2026-01-01-s
  want 0 "[A] control: without the base ref only the head is read, a task: green"
  # nor by deleting or renaming the intent at the head (a repository of its own: each branch is named after its story)
  local q; q=$(mk_repo evade)
  story "$q/kb/intent/2026-01-05-d.md" story; story "$q/kb/intent/2026-01-06-m.md" story "key: ABC-9"
  story "$q/kb/intent/2026-01-10-e.md" story "key: ABC-8"; story "$q/kb/intent/2026-01-11-q.md" story
  G -C "$q" add -A; G -C "$q" commit -qm intents; G -C "$q" branch base
  G -C "$q" checkout -qb intent/2026-01-05-d; G -C "$q" rm -q kb/intent/2026-01-05-d.md; G -C "$q" commit -qm "head: rm"
  gbr "$q" "$(acbody - 'ok')" --branch intent/2026-01-05-d --config-ref base
  want 1 "[A] the head deletes the base's story: still a story's PR, judged against the base, red" "      - [ ] AC2 <its text>"
  gb "$q" "$(acbody - 'ok')" --branch intent/2026-01-05-d
  want 0 "[A] control: without the base ref a deleted intent is no story: green"
  G -C "$q" checkout -q base; G -C "$q" checkout -qb intent/ABC-9-m
  G -C "$q" mv kb/intent/2026-01-06-m.md kb/intent/2026-01-06-other.md; G -C "$q" commit -qm "head: mv"
  gbr "$q" "$(acbody - 'ok')" --branch intent/ABC-9-m --config-ref base
  want 1 "[A] the head renames the base's story away from its key branch: still a story's PR, red" "no \`Tiêu chí chấp nhận\` section"
  # nor by adding a file that wins the lookup of the key branch, nor by emptying the story's ACs
  G -C "$q" checkout -q base; G -C "$q" checkout -qb intent/ABC-8-e
  story "$q/kb/intent/ABC-8-e.md" task; G -C "$q" add -A; G -C "$q" commit -qm "head: a direct file"
  gbr "$q" "$(acbody - 'ok')" --branch intent/ABC-8-e --config-ref base
  want 1 "[A] the head adds kb/intent/ABC-8-e.md (a task) beside the base's key story: still its story, red" "      - [ ] AC2 <its text>"
  G -C "$q" checkout -q base; G -C "$q" checkout -qB intent/ABC-8-e
  story "$q/kb/intent/2026-01-01-e.md" task "key: ABC-8"; G -C "$q" add -A; G -C "$q" commit -qm "head: an earlier keyed file"
  gbr "$q" "$(acbody - 'ok')" --branch intent/ABC-8-e --config-ref base
  want 1 "[A] the head adds an earlier file with the same key (a task): still the base's story, red" "      - [ ] AC2 <its text>"
  G -C "$q" checkout -q base; G -C "$q" checkout -qb intent/2026-01-11-q
  printf -- '---\ntype: story\nfocus: P1\n---\n\n# s\n\nno AC part any more\n' > "$q/kb/intent/2026-01-11-q.md"; G -C "$q" commit -qam "head: ACs gone"
  gbr "$q" "$(acbody - 'ok')" --branch intent/2026-01-11-q --config-ref base
  want 1 "[A] the head empties the story's ACs: the base's ACs are asked for, red" "      - [ ] AC2 <its text>"
  # --pr: the head branch and commit come from gh, the base checked out; a head that cannot be read is never green
  sha=$(G -C "$r" rev-parse intent/2026-01-01-s~2); G -C "$r" checkout -q base
  d=$(mktemp -d "$TMP/ghs.XXXXXX"); install_gate_gh "$d/bin" >/dev/null
  sprun() {  # sprun <body> <head branch> <head sha> [red]
    python3 -c 'import json, sys; json.dump({"pr view": {"body": sys.argv[2], "headRefName": sys.argv[3], "headRefOid": sys.argv[4]}}, open(sys.argv[1], "w"))' "$d/fx.json" "$1" "$2" "$3"
    : > "$d/gh.log"
    local cap=(); [ "${4:-}" = red ] && cap=(capped)     # a red-expected run goes through capped
    RC=0; OUT=$("${cap[@]}" cenv PATH="$d/bin:$PATH" FAKE_GH_LOG="$d/gh.log" FAKE_GH_FX="$d/fx.json" python3 "$PB_P" --cwd "$r" --pr 7 --config-ref base 2>&1) || RC=$?
  }
  sprun "$(acbody - 'ok')" intent/2026-01-01-s "$sha" red
  want 1 "[A] --pr: the story read at the head gh names (the base checked out): red" "no \`Tiêu chí chấp nhận\` section"
  grep -qF -- '--json body,headRefName,headRefOid' "$d/gh.log" && ok "[A] …gh is asked for the head branch and commit" || bad "[A] unexpected gh call: $(cat "$d/gh.log")"
  sprun "$(acbody $'- [ ] AC1 a\n- [ ] AC2 c' 'ok')" intent/2026-01-01-s "$sha"
  want 0 "[A] --pr: the same PR with a line per AC: green"
  sprun "$(acbody - 'ok')" intent/2026-01-01-s 0123456789abcdef0123456789abcdef01234567 red
  want 2 "[A] --pr: a head commit that is not here and cannot be fetched: rc 2, never green" "cannot be read"
  sprun "$(acbody - 'ok')" feat/x 0123456789abcdef0123456789abcdef01234567
  want 0 "[A] --pr: a branch that is not an intent's needs no head: green, as before"
  # --pr on a full clone whose head is only on origin's refs/pull/<N>/head (N is the --pr number sprun passes): fetched, judged, and
  # the clone stays full
  local o w; o=$(mktemp -d "$TMP/origin.XXXXXX"); G init -q --bare "$o"; G -C "$r" push -q "$o" base:refs/heads/main
  w=$(mktemp -d "$TMP/pusher.XXXXXX"); G clone -q "$o" "$w"
  story "$w/kb/intent/2026-01-07-f.md" story; G -C "$w" add -A; G -C "$w" commit -qm "head: story f"
  local n=7; G -C "$w" push -q origin "HEAD:refs/pull/$n/head"; sha=$(G -C "$w" rev-parse HEAD)
  G -C "$r" remote add origin "$o"
  G -C "$r" cat-file -e "$sha" 2>/dev/null && bad "[A] instrument: the head is already in the clone" || ok "[A] instrument: the head is not in the clone before the run"
  sprun "$(acbody - 'ok')" intent/2026-01-07-f "$sha" red
  want 1 "[A] --pr: a head only on the PR's pull ref is fetched and its story judged: red" "no \`Tiêu chí chấp nhận\` section"
  eq "$(G -C "$r" rev-parse --is-shallow-repository)" false "[A] …and the full clone is not made shallow by the fetch"
  # the intent prefix is the config's (branch.intent_prefix), and the en heading is the en token
  local c; c=$(mk_repo prefix); commit_cfg "$c" '{"language": "en", "branch": {"intent_prefix": "work/"}}' "base: config"
  story "$c/kb/intent/2026-01-08-p.md" story; G -C "$c" add -A; G -C "$c" commit -qm intent; G -C "$c" branch work/2026-01-08-p
  gbr "$c" "$(printf '## Summary\n\ns\n\n## Run evidence\n\n```\nok\n```\n')" --branch work/2026-01-08-p
  want 1 "[A] branch.intent_prefix work/: the story of work/2026-01-08-p is checked, red" "no \`Acceptance criteria\` section"
  gb "$c" "$(printf '## Summary\n\ns\n\n## Acceptance criteria\n\n- [ ] AC1 a\n- [ ] AC2 b\n\n## Run evidence\n\n```\nok\n```\n')" --branch work/2026-01-08-p
  want 0 "[A] …the en heading Acceptance criteria with a line per AC: green"
  # an installed copy: the default install carries no story parser, so it says the ACs were not checked; kb-check's copy checks them
  local v k
  for v in default kb; do
    k=$(mk_repo "inst-$v"); story "$k/kb/intent/2026-01-01-s.md" story; G -C "$k" add -A; G -C "$k" commit -qm intent
    G -C "$k" checkout -qb intent/2026-01-01-s
    if [ "$v" = default ]; then cenv python3 "$p/scripts/install_gates.py" --root "$k" --only pr-body >/dev/null 2>&1
    else cenv python3 "$p/scripts/install_gates.py" --root "$k" --only pr-body,kb-check >/dev/null 2>&1; fi
    acbody - 'ok' > "$TMP/inst.md"
    ig() { (cd "$k" && env -i PATH="$PATH" HOME="$HOME" python3 .vibemaestro/gates/pr_body.py --body-file "$TMP/inst.md" --branch intent/2026-01-01-s); }
    RC=0; if [ "$v" = default ]; then OUT=$(ig 2>&1) || RC=$?; else OUT=$(capped ig 2>&1) || RC=$?; fi
    if [ "$v" = default ]; then
      want 0 "[A] a default install (no story parser) on a story's branch: rc as before (0)" "WARNING $TMP/inst.md: the story's ACs of intent/2026-01-01-s were not checked"
      has "$OUT" "install the kb-check gate (install_gates.py --only kb-check)" "[A] …the WARNING says how to get the check"
    else
      want 1 "[A] an install with kb-check (the parser vendored): the story's ACs are checked, red" "no \`Tiêu chí chấp nhận\` section"
    fi
  done
}

# a closing keyword for a story's issue: red at the base or the head, in every form GitHub links; anything else as before
fam_closing() {
  local p=$1 r k d sha; PB_P=$(PB "$p")
  r=$(mk_repo closing)
  story "$r/kb/intent/2026-01-01-s.md" story "issue: 7"
  story "$r/kb/intent/2026-01-02-t.md" task "issue: 8"
  story "$r/kb/intent/2026-01-03-b.md" bug "issue: 9"
  story "$r/kb/intent/2026-01-04-c.md" story "issue: 12"
  story "$r/kb/intent/2026-01-06-q.md" '"story"' 'issue: "13"'
  G -C "$r" add -A; G -C "$r" commit -qm intents; G -C "$r" branch base
  for k in 'Closes #7' 'closes #7' 'CLOSED #7' 'fix #7' 'Fixes: #7' 'fixed #7' 'resolve #7' 'RESOLVES #7' 'Resolved #7' 'Closes GH-7' 'see it. Fixes #7, thanks' '<!-- Closes #7 -->'; do
    gbr "$r" "$k"$'\n\nx' --config-ref base
    want 1 "[C] '$k' for the story #7: red" "would close #7, a story (kb/intent/2026-01-01-s.md says \`type: story\`): write \`Part of #7\`"
  done
  for k in 'Closes #8' 'Fixes #9' 'Closes #5' 'Closes #70' 'Closes #12345' 'prefixes #7' 'Part of #7' $'```\nCloses #7\n```' 'run `Closes #7` here' 'Closes acme/svc#7' 'Fixes https://github.com/acme/svc/issues/7'; do
    gb "$r" "$k"$'\n\nx' --config-ref base
    want 0 "[C] '${k//$'\n'/ }': green (a task, a bug, no intent, another number, not a keyword, a fence or code span, no --repo to place owner/repo)"
  done
  gbr "$r" $'Closes #13\n\nx' --config-ref base
  want 1 "[C] a quoted frontmatter (type: \"story\", issue: \"13\"): still a story, red" "would close #13"
  gb "$r" $'## Tóm tắt\n\ns\n\n## Bằng chứng chạy\n\n```\nCloses #7\n```\n' --config-ref base
  want 0 "[C] 'Closes #7' printed in the evidence fence: green"
  # the head cannot turn the story into a task to pass, and a story new at the head counts
  G -C "$r" checkout -qb intent/2026-01-01-s; story "$r/kb/intent/2026-01-01-s.md" task "issue: 7"
  story "$r/kb/intent/2026-01-05-n.md" story "issue: 11"; G -C "$r" add -A; G -C "$r" commit -qm "head: s is a task, n is new"
  gbr "$r" $'Closes #7\n\nx' --config-ref base --branch intent/2026-01-01-s
  want 1 "[C] the head says task, the base story: red" "would close #7"
  gbr "$r" $'Fixes #11\n\nx' --config-ref base --branch intent/2026-01-01-s
  want 1 "[C] a story new at the head (--branch): red" "would close #11, a story (kb/intent/2026-01-05-n.md"
  gb "$r" $'Fixes #11\n\nx' --config-ref base
  want 0 "[C] control: the same body against the base alone, where #11 has no intent: green"
  # --pr, a PR already open: the repository gh names places owner/repo#N and the URL; a clear refusal, no traceback
  G -C "$r" checkout -q base; sha=$(G -C "$r" rev-parse intent/2026-01-01-s)
  d=$(mktemp -d "$TMP/ghc.XXXXXX"); install_gate_gh "$d/bin" >/dev/null
  cprun() {  # cprun <body> [gate args...]
    python3 -c 'import json, sys; json.dump({"pr view": {"body": sys.argv[2], "headRefName": "feat/x", "headRefOid": sys.argv[3]}}, open(sys.argv[1], "w"))' "$d/fx.json" "$1" "$sha"
    RC=0; OUT=$(capped cenv PATH="$d/bin:$PATH" FAKE_GH_LOG="$d/gh.log" FAKE_GH_FX="$d/fx.json" python3 "$PB_P" --cwd "$r" --pr 7 --config-ref base "${@:2}" 2>&1) || RC=$?
  }
  cprun $'Closes #7\n\nx'
  want 1 "[C] --pr: an open PR whose body closes the story: red" "FAIL #7: a closing keyword names a story"
  hasnt "$OUT" Traceback "[C] …a refusal, not a crash"
  for k in 'Closes acme/svc#7' 'Fixes https://github.com/acme/svc/issues/7' 'closes Acme/Svc#7'; do
    cprun "$k"$'\n\nx' --repo acme/svc; want 1 "[C] --pr --repo acme/svc: '$k': red" "write \`Part of #7\`"
  done
  cprun $'Closes other/repo#7\n\nFixes https://github.com/other/repo/issues/7' --repo acme/svc
  want 0 "[C] --pr --repo acme/svc: the same number in another repository: green"
  cprun $'Fixes #11\n\nx'
  want 1 "[C] --pr: a story new at the head gh names: red" "would close #11"
}

# the texts the worker and the reviewer follow are the product here: they say when to tick an AC and that the round checks the ticks
fam_texts() {
  local p=$1
  has "$(cat "$p/skills/ship/reviewer-brief.md")" "A ticked AC with no such command is a **defect**" "[D] the reviewer brief makes a tick with no evidence command a defect"
  has "$(cat "$p/skills/ship/reviewer-brief.md")" "On a story's PR, then each AC line: ticked or not, and the evidence" "[D] …and asks the round to return a verdict per AC line"
  # each changed hunk traces to a requirement; an untraced one is resolved in the PR and opens no round
  has "$(cat "$p/skills/ship/reviewer-brief.md")" "Then map each changed hunk to what it serves: an AC, criterion, goal, constraint, risk, plan row, brief item" "[T] the reviewer brief asks the round to map each changed hunk to what it serves"
  has "$(cat "$p/skills/ship/reviewer-brief.md")" "serves none is a finding, one line each: \`untraced: <file>:<lines> — <what it changes>\`" "[T] …a hunk that serves none is one untraced line"
  has "$(cat "$p/skills/ship/reviewer-brief.md")" "The worker resolves it in this PR: removes it, or names the requirement it serves; a new PR for it needs the owner's" "[T] …the worker resolves it in the same PR, a new PR needs the owner"
  has "$(cat "$p/skills/ship/reviewer-brief.md")" "Being untraced is never a correctness defect (a hunk that also breaks something is one, on its own reach)" "[T] …being untraced is no defect, a hunk that breaks something still is one"
  has "$(cat "$p/skills/ship/reviewer-brief.md")" "round, does not count toward the round cap, and does not turn pr-evidence red." "[T] …no round, outside the cap, never red in pr-evidence"
  has "$(cat "$p/skills/ship/reviewer-brief.md")" "The request and the brief, verbatim: <kb/intent/<date>-<slug>.md>; the plan row, when the intent names one" "[T] …the brief gives the reviewer the request, the brief and the plan row to map hunks to"
  has "$(cat "$p/rules/before-ready.instructions.md")" "An \`untraced:\` line (a changed hunk the reviewer maps to no requirement) is not a hardening note: resolve it in the round's commit" "[T] the before-ready rule tells the worker to resolve an untraced line in the round's commit"
  has "$(cat "$p/rules/before-ready.instructions.md")" "a new PR for it needs the owner's yes; it opens no round and does not count toward the cap" "[T] …a new PR needs the owner, no round, outside the cap"
  has "$(cat "$p/skills/ship/SKILL.md")" "Tick an AC only once its command is in the evidence" "[D] the ship skill says when to tick an AC"
  has "$(cat "$p/rules/before-ready.instructions.md")" "ticked only when the command that proves it is in the evidence" "[D] the before-ready rule asks it before ready"
  has "$(cat "$p/skills/ship/SKILL.md")" "A story's PR never closes its story:** it names it with \`Part of #<n>\`" "[D] the ship skill: a story's PR writes Part of #<n>"
  has "$(cat "$p/skills/ship/SKILL.md")" "you close the story's issue by hand once its last PR has" "[D] …and the story closes by hand, after its last PR, with no coordinator"
}

# tbody <summary lines> <evidence lines> <tail text> — open_pr.py's shape with a tail: 10 summary lines of 70 characters and 12 of
# evidence are about 1800 characters; the tail follows the evidence fence under the marker
tbody() {
  python3 - "$1" "$2" "$3" <<'PY'
import sys
s, e, tail = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
b = ("## Tóm tắt\n\n" + "\n".join("summary line %02d " % i + "s" * 54 for i in range(s)) + "\n\n## Bằng chứng chạy\n\n```\n"
     + "\n".join("$ check %02d -> ok " % i + "e" * 60 for i in range(e)) + "\n```\n")
sys.stdout.write(b + ("\n<!-- pr-body:tail -->\n" + tail + "\n" if tail else ""))
PY
}
fam_tail() {
  local p=$1 r blk b; PB_P=$(PB "$p"); r=$(cfgrepo '{}'); blk=$(cat "$HERE/fixtures/rules-block-22.txt")
  b=$(tbody 10 12 ""); gb "$r" "$b"; want 0 "[R] control: the body without its block is green"
  [ "$(printf '%s' "$b" | python3 -c 'import sys; n=len(sys.stdin.read().strip()); print(1500 < n < 3000)')" = True ] && ok "[R] …control: 1500 to 3000 characters" || bad "[R] the fixture body is not 1500 to 3000 characters"
  gb "$r" "$(tbody 10 12 "$blk")"; want 0 "[R] the same body with a real-size block of 22 rule answers (24 lines, 2506 characters) under the marker: green"
  has_q "and a tail section of 2529" && ok "[R] …the ok line gives the rest and the tail apart" || bad "[R] the ok line does not give the tail apart: $OUT"
  [ "$(tbody 10 12 "$blk" | python3 -c 'import sys; print(len(sys.stdin.read().strip()) > 4000)')" = True ] && ok "[R] …control: the whole body is over 4000 characters" || bad "[R] the body with its block is not over 4000"
  gb "$r" "$(tbody 10 19 "$blk")"; want 0 "[R] 19 evidence lines and the 24-line block: the block is not in the evidence count"
  gbr "$r" "$(tbody 10 31 "$blk")"; want 1 "[R] 31 evidence lines with a block: red as without it" "pr.body.evidence_max_lines (30)"
  gbr "$r" "$(tbody 11 12 "$blk")"; want 1 "[R] 11 summary lines with a block: red as without it" "pr.body.summary_max_lines (10)"
  gbr "$r" "$(tbody 10 12 "$blk")$(python3 -c 'print("\n## Luồng\n\n" + "y" * 1400, end="")')"; want 1 "[R] a heading of the body shape ends the tail: what follows counts in the total" "over pr.body.max_chars (3000)"
  # the tail counts its non-empty lines, each stripped, plus one per line: the marker (21) and one line of 3977 are 4000
  gb "$r" "$(tbody 1 1 "$(python3 -c 'print("t" * 3977, end="")')")"; want 0 "[R] a tail section of exactly 4000 characters: green"
  gbr "$r" "$(tbody 1 1 "$(python3 -c 'print("t" * 3978, end="")')")"; want 1 "[R] …4001: red, naming its own cap" "the tail section has 4001 characters, over pr.body.tail_max_chars (4000)"
  has_q "over pr.body.max_chars" && bad "[R] …the total is not named for a tail" || ok "[R] …the total is not named: the rest is 64 characters"
  gbr "$r" "$(tbody 1 1 "$(python3 -c 'print("t" * 2000, end="")')")"$'\n## Luồng\n\nx\n<!-- pr-body:tail -->\n'"$(python3 -c 'print("u" * 2000, end="")')"
  want 1 "[R] the marker twice, a heading between: the two parts (2023 + 2023) are summed against one cap" "the tail section has 4046 characters"
  gbr "$r" "$(python3 -c 'print("## Tóm tắt\nx\n<!-- pr-body:tail -->\nRules applied: D10\n## Bằng chứng chạy\n" + "e\n" * 31, end="")')"
  want 1 "[R] the marker before the evidence heading: the heading ends the tail, 31 evidence lines red" "pr.body.evidence_max_lines (30)"
  gbr "$r" "$(python3 -c 'print("## Tóm tắt\nx\n## Bằng chứng chạy\n```\n<!-- pr-body:tail -->\n" + "e\n" * 31 + "```\n", end="")')"
  want 1 "[R] the marker inside the evidence fence is evidence: 31 lines red" "pr.body.evidence_max_lines (30)"
  gbr "$r" "$(python3 -c 'print("## Tóm tắt\nx\n## Bằng chứng chạy\n<!--\n<!-- pr-body:tail -->\n-->\n" + "e\n" * 29, end="")')"
  want 1 "[R] the marker inside an HTML comment block is not a marker: 32 evidence lines red" "pr.body.evidence_max_lines (30)"
  gbr "$r" "$(python3 -c 'print("x" * 3001 + "\n<!-- pr-body:tail -->\nRules applied: D10", end="")')"; want 1 "[R] 3001 characters before a small tail: red" "over pr.body.max_chars (3000)"
  gb "$r" "$(tbody 1 1 "$(python3 -c 'print("t" * 3977, end="")')" | sed 's/$/\r/')"; want 0 "[R] a tail section of exactly 4000 characters with CRLF line ends: green (a CRLF is one character)"
  gbr "$r" "$(tbody 1 1 "$(python3 -c 'print("t" * 3978, end="")')" | sed 's/$/\r/')"; want 1 "[R] …4001 with CRLF: red" "the tail section has 4001 characters"
  r=$(cfgrepo '{"pr": {"body": {"tail_max_chars": 0}}}')
  gb "$r" "$(tbody 1 1 "$(python3 -c 'print("t" * 20000, end="")')")"; want 0 "[R] tail_max_chars 0: the tail is not limited"
  r=$(cfgrepo '{"pr": {"body": {"tail_max_chars": 100}}}')
  gbr "$r" "$(tbody 1 1 "$blk")"; want 1 "[R] a custom tail_max_chars 100" "pr.body.tail_max_chars (100)"
  r=$(cfgrepo '{"pr": {"body": {"tail_max_chars": "4000"}}}'); gbr "$r" "x"; want 65 "[R] a wrong-typed tail_max_chars is rc 65 and names the key" pr.body.tail_max_chars
}

FAMILIES="fam_total fam_sections fam_headings fam_hidden fam_config fam_gh fam_base fam_story fam_closing fam_tail fam_texts"
for f in $FAMILIES; do "$f" "$PLUGIN"; done

echo; summary
