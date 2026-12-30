---
name: design-review
description: "Use when: a change to a web app's screens needs a design review (UI review, visual review, a second look after a repair). Call the agent design-reviewer, which follows this method: run the head, look once as a first-time user, measure every screen against the project's rules, the base and accessibility, return pass or repair. Not for code review."
---

# Design review

The method of the agent `vibemaestro-sdlc:design-reviewer`, on `agents.review_model`. The session that changed the screens calls the agent
and does not follow this itself. Sizes, colours and patterns are the project's, in `.vibemaestro/design-review.md`. Template:
`${CLAUDE_PLUGIN_ROOT}/skills/design-review/project-file.md`.

**Budget:** about 40 minutes and 20 pictures per change, 5 and 3 of them for the first look. Keep to it: breadth comes from
numbers, pictures only from what the numbers single out. Out of time: stop, and list what you did not check. A picture over 20 is the
exception, for a finding that cannot stand without it, and the verdict says what it was for.

**It needs** Node 20.11 or newer, a Playwright for Node in the repository under review with its browser, and fonts that draw the app's
language. The scripts are in the folder of `${CLAUDE_PLUGIN_ROOT}/skills/design-review/scripts/check.mjs`, `<scripts>` below; run them from
the package that has Playwright. Without it they stop with one line: report that line, and install only where the reviewer's limits allow.

## 1. Build once, seed the edges (5 to 10 min)

- Read the project file at the base, never at the head, without its "Rules", which wait for step 3:
  `git show <base>:.vibemaestro/design-review.md | awk '/^## /{r=/^## Rules/} !r'`. Then list the screens the change touches.
- Use a tree at the exact head and one at the base (the merge base). Never build and drive a browser at the same time; give long
  commands a time limit.
- Where the project file gives no place: trees outside the checkout you were given, pictures and scripts outside the trees or in a path
  git ignores. Wherever they go, `git status --short` is empty when you finish.
- **A screen is** a page; each list's detail panel; each tab in that panel, also one hidden in a "more" menu; each dialog; and each
  state: empty, error, loading, read-only, without a right.
- Seed your own data through the app's own test helpers, the same in both trees, with **edge values** on every touched screen: long
  names (60 or more characters, and one without spaces), big amounts (9 to 13 digits), negative and zero, lists of 0, 1 and many rows
  (past one page), a record in each status, and what the change adds, or its tab is empty and proves nothing.

## 2. The first look (5 min), before any rule or number

Open each touched kind of screen at the widest width, whole, as someone who has never seen it, and write down before you go on:

- What draws the eye first, and is it what this screen is for?
- Can the task be done from here, and is the next step plain?
- In what order does it read? Does the space say what belongs together: less inside a group than between groups?
- Do things that work alike look alike, and things that differ look different?
- Are the empty, error and loading states made for a person: what happened, what to do now, and still in the right place?

Keep the five remarks that cost the user most, each a place and a reason, not a mood. They stay taste, unless a rule or a number of the
later steps carries one: then it moves up as a finding.

## 3. Read the rules (2 min)

The "Rules" of the project file at the base, and each document it names read the same way (`git show <base>:<path>`), then the spec your
brief calls approved and the owner's words in it. Write down the declared rules that apply to these screens, each with its file and section.
When the change edits a rule of the project, say so and judge it by the base's; the approved spec is judged as approved.

## 4. Check the instrument (1 min)

`node <scripts>/check.mjs` once per machine: every measure must go red on a planted bad page and green on a clean one. No number goes into
the verdict without a **sure positive** first: the same measure, on this app, red where you know the thing is wrong. All zero or all
equal: suspect the instrument before you believe the screen. A raw code or an empty tab may be your own seed.

## 5. Measure the whole matrix (5 min)

Every touched screen, at every width and theme the project file names (else 1440 x 900, 1280 x 800 and 390 x 844 with touch), on the head
and on the base. After each load call `fullWidth`: a scroll bar can leave 375 px of the 390, and the measures refuse. Save a PNG and a
JSON of the numbers per shot, then read the JSON as one table:

- **Rules:** one number per declared rule of step 3 (a count, a position, a size, a colour), and what the change itself promises.
- **Texts and tables:** `spill.mjs`: `spill` (outside its cell, card or button), `cut` (clipped with no "…"), `wrap`, `overlapPairs`,
  `scrollers` (what scrolls sideways, and the px it hides), row heights, header widths. Row counts are per cell: divide first.
- **Regression:** the same numbers of the base beside them. Where nothing should move, `node <scripts>/diff.mjs <base dir> <head dir>`.
- **Accessibility:** `a11y.mjs`, with the open dialog or panel as root: `contrast`, `unnamed`, `zoom200` from a desktop width; at a phone
  width, in a context with `hasTouch`, without `isMobile`, also `targets` and `reflow320`. Each prints what it skipped: `disabled`,
  `hidden`, `unknown` (text over an image or gradient), `covered`, `exempt` (from 24 px), `iframes` (open that page). Judge them on
  the picture, or copy the line to what you did not check.
- **The site's own security policy stays on:** the measures work under it. Never use `bypassCSP`; a violation in the console is the page's.
- **`zoom200` only points.** A finding on it needs your own picture of that place at 200 %, and its empty lists are no proof that all is there.

```js
// a script of yours in the pictures folder, started from the package that has Playwright; or a spec of the project's own test runner
import { fullWidth, launch } from '<scripts>/browser.mjs';
import { contrast, focusWalk, reflow320, targets, unnamed, zoom200 } from '<scripts>/a11y.mjs';
import spill from '<scripts>/spill.mjs';
const page = await (await launch()).newPage({ viewport: { width: 1280, height: 800 } }); // then log in and open the screen
await fullWidth(page);
const table = await spill(page, 'main');
const pale = await contrast(page, 'main');
```

An accessibility failure is this change's when the base does not have it, or when the change touches the element it is on. Any other is fix
later. Before you write one: a pale text is confirmed on a crop; what is in `gone` or `goneTexts` at 200 % is in no menu and nowhere else; a
text in `ellipsed` or `newAndCut` can be read whole nowhere else; no other control of 24 px does what one in `small` does. A target of 44 px
(WCAG 2.5.5) is level AAA: a finding only where the project declares it.

## 6. Use it once by keyboard (3 min)

`focusWalk(page, 40)` tabs through the screen; give it a list of keys (arrows, Enter, Escape) and presses for what opens, closes or goes
back. It prints each step whose control is out of sight (`unseen`): every one is a finding or explained. Judge the focus mark from your own
picture of a changed control with and without it; what you did not picture is listed as not checked. Focus that falls to the page body is
not 2.4.7: cite 2.4.3, and only with the order or the next step shown broken; else it is taste. What appears only under focus is invisible
to a mouse. At a phone width, do by a press what each drag or swipe does. For an action that must not happen by accident, stub its endpoint
and count the calls: press Enter and Space on arrival, then once on purpose as the control.

## 7. Look where the numbers point (2 to 4 crops)

Crop each finding at 200 % with a 10 px grid (`node <scripts>/crop.mjs <in> <out> x y w h`) and read the pixels off the grid.

## 8. Write the verdict

In the reviewer's own form, with its line of the eight steps. Read every number again in its JSON before you write it. For each
measure say what it covered and how many it left `unknown`.

A fault the owner had to point out once becomes a line in the project file, under "Rules".
