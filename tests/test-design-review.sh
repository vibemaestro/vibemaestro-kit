#!/bin/bash
# =============================================================================
# The skill design-review: its scripts, as far as they run without a browser, and the words the agent is given
# =============================================================================
# Run: bash tests/test-design-review.sh
#
# The measures that need a page have their own check, scripts/check.mjs, which the reviewer runs once per machine: CI has no browser.
# Here: the arithmetic of contrast and the reading of the accessibility tree, on literal values, and what a script says when the
# repository under review has no Playwright or its browser does not start. The Playwright of this suite is a stub written in the
# scratch tree.
#
#   [C] contrast: known WCAG pairs, a see-through ink, group opacity, the limit for large text, no single colour under the text
#   [N] names: an unnamed control is told from a named one; quotes, a colon, no control at all; a control that is gone
#   [B] the browser: none, one that does not start, wrong arguments, a loaded one that starts: one line and rc 69 or 64, never a pass
#   [P] what a measure leaves out is printed, a page narrower than its window is refused, a focus nobody can see is named (a page stub)
#   [W] the words the agent works by (they are the product): each case names what a first real run got wrong when they were missing
# =============================================================================
set -uo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SRC_ROOT=$(CDPATH= cd -- "$HERE/.." && pwd)
# shellcheck source=fixtures/lib.sh
. "$HERE/fixtures/lib.sh"

S="$SRC_ROOT/plugins/vibemaestro-sdlc/skills/design-review/scripts"
TMP=$(mktemp -d); TMP=$(cd "$TMP" && pwd -P)
trap 'rm -rf "$TMP"' EXIT
clean_env "$TMP"

command -v node >/dev/null || { bad "node is needed: the scripts of the skill are JavaScript"; summary; exit 1; }
js() { node --input-type=module -e "import * as A from '$S/a11y.mjs'; $1" 2>&1; }

echo "== [C] contrast =="
eq "$(js 'console.log(A.ratio([0,0,0],[255,255,255]).toFixed(2), A.ratio([255,255,255],[118,118,118]).toFixed(2), A.ratio([119,119,119],[255,255,255]).toFixed(2), A.ratio([9,9,9],[9,9,9]).toFixed(2))')" \
  "21.00 4.54 4.48 1.00" "[C1] black on white 21, grey 118 4.54 (enough), grey 119 4.48 (not enough), a colour on itself 1"
eq "$(js 'console.log(A.needed(16,400), A.needed(23.9,400), A.needed(24,400), A.needed(18.66,700), A.needed(18.66,600), A.needed(18,700))')" \
  "4.5 4.5 3 3 4.5 4.5" "[C2] 3:1 from 24 px, or 18.66 px bold; 4.5:1 below"
T='const t = (ink, layers, behind) => A.textRatio({ ink, layers, behind });
   const say = (r) => console.log(r === null ? "unknown" : r.toFixed(2));
   const white = {bg:[255,255,255,1],opacity:1};'
eq "$(js "$T say(t([0,0,0,1], [white], [255,255,255]))")" "21.00" "[C3] the colour behind comes from the picture"
eq "$(js "$T say(t([0,0,0,.5], [white], [255,255,255]))")" "3.98" "[C4] half-transparent black on white is a mid grey (3.98), not black"
eq "$(js "$T say(t([255,255,255,1], [white], [128,128,128]))")" "3.95" "[C5] the picture wins over the layers: white on a grey neighbour"
eq "$(js "$T say(t([0,0,0,1], [white,{bg:[0,0,0,0],opacity:.5}], [255,255,255]))")" "3.98" "[C6] opacity .5 of a parent fades the text"
eq "$(js "$T say(t([255,255,255,1], [white,{bg:[0,0,0,1],opacity:.5}], [128,128,128]))")" "3.98" "[C7] opacity .5 of a parent fades its background too"
eq "$(js "$T say(t([255,255,255,1], [white,{bg:[0,0,0,1],opacity:.5}], [40,90,200]))")" "unknown" "[C8] a faded group over a ground its layers do not explain is not measured"
eq "$(js "$T say(t([0,0,0,1], [white], null))")" "unknown" "[C9] an image or a gradient under the text is not measured, never a pass"
eq "$(js "$T say(t([0,0,0,0], [white], [255,255,255]))")" "unknown" "[C10] a text with no ink is not measured"

echo "== [N] names =="
snap() { node --input-type=module -e "import * as A from '$S/a11y.mjs'; import { readFileSync } from 'node:fs';
  console.log(A.controls(readFileSync(0, 'utf8')).map((x) => x.role + '#' + x.nth + '[' + x.name + ']').join(' '))" 2>&1; }
eq "$(snap <<'Y'
- main:
  - button "Save"
  - button
  - button [disabled]
  - link:
    - /url: /x
    - img
  - textbox "Mail": a@b
  - textbox: typed
Y
)" "button#0[Save] button#1[] button#2[] link#0[] textbox#0[Mail] textbox#1[]" "[N1] a control with no name, also with a state, children or a value after it"
eq "$(snap <<'Y'
- 'button "Close: now"'
- 'link "a: b" [active]':
- button "Say \"hi\"" [pressed]
Y
)" 'button#0[Close: now] link#0[a: b] button#1[Say \"hi\"]' "[N2] a line quoted for its colon, quotes inside the name"
eq "$(printf -- '- button " "\n' | snap)" "button#0[]" "[N3] a name of spaces is no name"
eq "$(printf -- '- text: button\n- heading "button" [level=1]\n- tablist\n- paragraph: link\n' | snap)" "" "[N4] the word in a text, or another role: no control"
eq "$(printf '' | snap)" "" "[N5] an empty page: no control"

eq "$(js 'const c = (...n) => n.map((name) => ({ role: "button", name })); console.log(JSON.stringify([A.missing(c("Edit", "Edit", "Go"), c("Go", "Edit")), A.missing(c("Go"), c("Go", "New"))]))')" \
  '[["button Edit"],[]]' "[N6] one of two controls of the same name is gone; a new one is not"

echo "== [B] the browser of the repository under review =="
stub() { mkdir -p "$TMP/$1/node_modules/$2"; printf '%s\n' "$3" > "$TMP/$1/node_modules/$2/index.js"; }
mkdir -p "$TMP/none" "$TMP/pics"
one_line() {  # one_line <dir> <rc> <needle> <label> -- <command…> : exactly one line on stderr, nothing on stdout
  local d=$1 want=$2 needle=$3 label=$4 out rc; shift 5
  out=$(cd "$TMP/$d" && "$@" 2>"$TMP/err"); rc=$?
  eq "$rc" "$want" "$label: rc $want"
  empty "$out" "$label: nothing on stdout"
  eq "$(wc -l < "$TMP/err" | tr -d ' ')" 1 "$label: one line"
  has "$(cat "$TMP/err")" "$needle" "$label: it says why"
}
printf 'x' > "$TMP/pics/a.png"
one_line none 69 "no Playwright for Node can be loaded from $TMP/none" "[B1] no Playwright" -- node "$S/check.mjs"
one_line none 69 "no Playwright for Node" "[B2] a crop without Playwright" -- node "$S/crop.mjs" "$TMP/pics/a.png" "$TMP/out.png" 0 0 10 10
one_line none 69 "no Playwright for Node" "[B3] a diff without Playwright" -- node "$S/diff.mjs" "$TMP/pics" "$TMP/pics"
stub nobin @playwright/test 'exports.chromium = { launch: async () => { throw new Error("browserType.launch: Executable doesn'"'"'t exist at /x/chrome\n╔═══╗\n║ npx playwright install ║\n╚═══╝"); } };'
one_line nobin 69 "does not start: browserType.launch: Executable doesn't exist at /x/chrome" "[B4] Playwright without its browser" -- node "$S/check.mjs"
stub nolib playwright 'exports.chromium = { launch: async () => { throw new Error("browserType.launch: Target closed\nBrowser logs:\n[err] chrome: error while loading shared libraries: libnss3.so: cannot open"); } };'
one_line nolib 69 "libnss3.so" "[B5] a browser whose libraries are missing names the library" -- node "$S/check.mjs"
one_line none 64 "usage: node crop.mjs" "[B6] a crop with no box" -- node "$S/crop.mjs" "$TMP/pics/a.png" "$TMP/out.png"
one_line none 64 "usage: node crop.mjs" "[B7] a crop with a box that is no number" -- node "$S/crop.mjs" "$TMP/pics/a.png" "$TMP/out.png" 0 0 ten 10
mkdir -p "$TMP/empty"
O=$(cd "$TMP/none" && node "$S/diff.mjs" "$TMP/pics" "$TMP/empty" 2>&1); eq "$?" 1 "[B8] a diff of folders with no picture in common: rc 1"
has "$O" "only in $TMP/pics" "[B8] …it names the picture on one side"; has "$O" "nothing was compared" "[B8] …and says that nothing was compared"
one_line none 1 "cannot read the folder $TMP/nowhere (ENOENT)" "[B10] a diff of a folder that is not there" -- node "$S/diff.mjs" "$TMP/nowhere" "$TMP/pics"
one_line none 1 "cannot read $TMP/pics/no.png (ENOENT)" "[B11] a crop of a picture that is not there" -- node "$S/crop.mjs" "$TMP/pics/no.png" "$TMP/out.png" 0 0 9 9
stub good playwright-core 'exports.chromium = { launch: async () => ({ started: true }) };'
eq "$(cd "$TMP/good" && node --input-type=module -e "import { launch } from '$S/browser.mjs'; console.log((await launch()).started)" 2>&1)" "true" "[B9] control: a Playwright that starts is used, found from the current directory"

echo "== [P] what the measures say by themselves =="
eq "$(js 'const { tell } = await import("'"$S"'/browser.mjs"); tell("contrast", { disabled: [{ text: "Save", box: [1, 2, 30, 40] }], hidden: [], unknown: Array.from({ length: 22 }, (_, i) => ({ text: "t" + i })) });' | cut -c1-70)" \
  'contrast skipped, disabled: 1: "Save" at 1,2,30,40
contrast skipped, unknown: 22: "t0" not drawn; "t1" not drawn; "t2" no' "[P1] one line a kind with the count and the places, none for an empty kind"
has "$(js 'const { tell } = await import("'"$S"'/browser.mjs"); tell("x", { unknown: Array.from({ length: 22 }, () => ({ text: "t" })) });')" '; and 2 more' "[P1] …a long list says how many it leaves out"
wide() { js 'const { atWidth } = await import("'"$S"'/browser.mjs"); const page = { viewportSize: () => ('"$1"'), evaluate: async () => '"$2"' }; console.log(await atWidth(page).then(() => "fine", (e) => e.message));'; }
eq "$(wide '{ width: 390 }' 15)" "design-review: a scroll bar leaves a layout of 375 px in a window of 390 px: call fullWidth(page) first" "[P2] a bar that takes 15 of 390 px is refused"
eq "$(wide '{ width: 390 }' 0) $(wide null 15)" "fine fine" "[P2] …a page with no bar is not, nor a window with no size of its own"
eq "$(js 'const at = [{ what: "Save", box: [0, 5, 9, 9], where: "seen" }, { what: "Go\n up", box: [0, -80, 60, 20], where: "outside the visible part" }, { what: "", box: [0, 0, 1, 1], where: "on the page body" }];
  const pressed = []; const page = { keyboard: { press: async (k) => pressed.push(k) }, evaluateHandle: async () => ({ evaluate: async () => ({ at: at.shift() }), dispose: async () => {} }) };
  const r = await A.focusWalk(page, ["Tab", async () => pressed.push("back"), "Escape"]); console.log(pressed.join(), r.steps.length, r.unseen.map((x) => x.step).join());')" \
  'focusWalk: step 2 (a press): "Go up" at 0,-80,60,20 is outside the visible part
Tab,back,Escape 3 2' "[P3] the step whose control is out of sight is named; one in sight and the page body are not"

echo "== [W] the words the agent is given =="
flat() { tr -s ' \n' ' ' < "$1"; }  # a phrase may wrap
AGENT=$(flat "$SRC_ROOT/plugins/vibemaestro-sdlc/agents/design-reviewer.md")
SKILL=$(flat "$SRC_ROOT/plugins/vibemaestro-sdlc/skills/design-review/SKILL.md")
FORM=$(flat "$SRC_ROOT/plugins/vibemaestro-sdlc/skills/design-review/project-file.md")
has "$AGENT" 'Its first line is exactly `Design review: <full head SHA> — pass` or `Design review: <full head SHA> — repair`, with nothing before it.' "[W0] control: the first line, which a merge gate reads, is unchanged"
has "$AGENT" "Never open the reviews or comments of the pull request, nor an earlier verdict on it." "[W1] the reviewer leaned on what others had said of the change"
has "$AGENT" "the spec by its path with the word that it is approved and at which commit, any words of the owner and, for a second look, the earlier findings." "[W1] …the caller is told what to give"
has "$AGENT" "Without that word a spec is not a rule: the verdict says so, and you do not look for the approval." "[W1] …it went to the comments to learn whether the spec was approved"
has "$AGENT" "For a second look the earlier findings are in your brief; when they are not, it is a first look." "[W1] …a second look without the earlier findings had no rule"
has "$AGENT" "read at the commit it gives, else at the head" "[W1] …an approved spec was read at no named commit"
has "$SKILL" "When the change edits a rule of the project, say so and judge it by the base's; the approved spec is judged as approved." "[W1] …an approved change of a spec was judged by the base's older text"
has "$AGENT" "With no project file, say so in the verdict: then the approved spec and the owner's words are the only declared rules." "[W1] …with no project file a broken approved spec was only taste"
hasnt "$FORM" "Where approved specs live" "[W1] …the project file does not invite it to guess"
has "$AGENT" 'names all eight steps of the method by number, each done, or not done and why: `Steps: 1, 3, 5 to 8 done; 2 done after 3; 4 not done: <reason>`' "[W2] a skipped step and a step out of order went unsaid"
has "$AGENT" "A step done in part names what it left out (a script, the sure positive); a step out of order is said." "[W2] …a skipped script went unsaid"
CUT=$(grep -oE "awk '[^']+'" "$SRC_ROOT/plugins/vibemaestro-sdlc/skills/design-review/SKILL.md")
eq "$(printf '# D\n## Rules\nno red\n## Screens\nlist\n## Pictures\nout\n' | bash -c "$CUT" 2>/dev/null | tr '\n' '|')" "# D|## Screens|list|## Pictures|out|" "[W2] …step 1 printed the rules before the first look"
eq "$(grep -oE '^## [0-9]+\.' "$SRC_ROOT/plugins/vibemaestro-sdlc/skills/design-review/SKILL.md" | tr -d '#. \n')" 12345678 "[W2] …the method has the eight steps that line names"
has "$AGENT" "The project file, read at the base, wins over the skill on where trees, pictures and tools go; never on what makes a finding, nor on these limits." "[W3] which place wins was not said"
has "$SKILL" "Where the project file gives no place: trees outside the checkout you were given" "[W3] …the skill's own places are the default"
has "$FORM" "This file wins on places, never on what makes a finding or on the reviewer's limits." "[W3] …the project's writer is told the same"
has "$FORM" "and where tools may be installed outside the trees, if anywhere." "[W3] …the project's writer was not asked for a place for tools"
has "$AGENT" "**The note**, last and only when you have one" "[W4] the note stands after all that is posted"
eq "$(grep -cxE ' *`--- Not for posting: note to the calling session ---`' "$SRC_ROOT/plugins/vibemaestro-sdlc/agents/design-reviewer.md")" 1 "[W4] a note to the caller had no place outside the posted text"
has "$AGENT" "You have no Write tool: write your own scripts with your shell (\`cat > <pictures folder>/shots.mjs <<'EOF'\`), into the pictures folder only." "[W5] how to write a script without the Write tool was not said"
has "$SKILL" "Never use \`bypassCSP\`; a violation in the console is the page's." "[W6] the way round a site's policy was to switch it off"
has "$SKILL" "After each load call \`fullWidth\`" "[W6] pictures at 390 were laid out at 375"
has "$AGENT" "Then each line the scripts printed of what they skipped." "[W7] a skipped text was in no verdict"
has "$SKILL" "It prints each step whose control is out of sight (\`unseen\`): every one is a finding or explained." "[W8] a focus above the sheet stood in the data and not in the report"
has "$AGENT" 'says so in its own line: `Not measured: read in the code` or `Not measured: seen by eye`.' "[W9] half a finding rested on the code and did not say so"
has "$AGENT" '`pictures: <n> of 20` and, above 20, in the same line what the ones over it were for.' "[W10] both runs went over the budget without a word"
has "$SKILL" "20 pictures per change, 5 and 3 of them for the first look. Keep to it" "[W10] …the budget stays the aim"
has "$AGENT" "At a phone width, whatever the project file says: targets of 24 px (2.5.8), no sideways scroll at 320 px (1.4.10), focus not hidden (2.4.11), a press beside each gesture (2.5.1, 2.5.7)." "[W11] with no rule of the project nothing held on a phone"
has "$FORM" "## Phone" "[W11] …the project file had no place for such rules"
summary
