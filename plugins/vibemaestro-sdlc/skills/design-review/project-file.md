# Design review

<!-- Copy to .vibemaestro/design-review.md and fill in. `vibemaestro-sdlc:design-reviewer` reads it at the base of a change, so a change cannot
loosen the rules it is judged by. Point to files instead of copying them. Leave out a section you have nothing for. -->

## Rules

The files that declare how screens look and behave, with the section when only part of a file counts. A rule is checkable: a size, a
count, an order, a named component, a page pattern. When the owner has to point out a fault once, add its rule here: the next review then
finds it.

- `docs/ui.md`, section "Page patterns"

## Run the app

Commands from a clean checkout, in order: install, build, start; the runtime they need; how to seed (the test helpers to reuse), and
how to log in as each kind of user. What must not run at the same time.

## Screens

Where the list of screens and their addresses is, and which ones hide in a menu. How to reach an empty, an error and a loading state.

## Widths and themes

For example: 1440 x 900, 1280 x 800, 390 x 844 with touch; light and dark.

## Phone

Rules for a phone width, each with its number, as under "Rules". WCAG's own hold without a line here (targets of 24 px, no
sideways scroll at 320 px, focus not hidden, a press beside each gesture): write what your product asks beyond them. The form:

- Target size: at least `<n>` x `<n>` px, for `<which controls>`
- The main action of a screen: `<where it stands>`, in sight without a scroll at `<width x height>`
- A list row: `<which fields, in which order>`; what is left out opens with `<which press>`

## Pictures

A folder outside the checkout or in a path git ignores, and where the calling session posts them, if anywhere. Also where the trees go,
when not outside the checkout, and where tools may be installed outside the trees, if anywhere. This file wins on places, never on what
makes a finding or on the reviewer's limits.
