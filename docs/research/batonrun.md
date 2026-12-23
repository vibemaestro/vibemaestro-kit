English | [Tiếng Việt](batonrun.vi.md)

# BatonRun research: what a run costs

BatonRun runs every write outside the session as one checked, rehearsed, signed and post-checked baton script
(see [BatonRun](../../plugins/vibemaestro-sdlc/docs/batonrun.md)). This page states what that costs in model tokens, measured in whole
sessions that send every write through BatonRun against sessions with no plugin; what a session with the kit does in the daily
case, a write an existing baton covers; and a check of the baton runner itself. It covers how each was measured, what using it
has shown, and what the measurements do not show.

## Findings

### Whole sessions, against no plugin

- **Over an 18-task session, a session that sends every write through BatonRun costs about 3 to 3.7 times a session with
  no plugin, per correct write.** Over 18 tasks in one session the ratio is 3.05–3.67 over four pairs of sessions: about 43k–49k cost units per
  correct write against 13k–14k. On the first task in a fresh session it is 4.35 on a complex task and 3.39 on a simple one.
- **No break-even within 18 tasks.** The ratio of cost per write is about 3.5 on the first task, 3.9–4.0 on the next four,
  3.6 on the sixth, and 3.3–3.5 from the seventh task on. The cost per write falls in both arms over the first tasks and rises again with the
  tasks that hit a planted failure; a typical later task costs about 41k–43k units with BatonRun and 12k–13k without. The
  plugin's session context, about 12k–15k units per session, is a small part of a session's cost; the per-task part is what
  stays. Of the extra, cache reads are 42–47 %, output 32–36 % and cache writes 21–22 %; a session with BatonRun writes about
  4.4 to 4.9 times the output tokens and takes about 1.3 to 2.3 more turns per task.
- **Loading the plugin does not by itself make a session use BatonRun.** With the plugin loaded and a prompt that does not ask
  for BatonRun, none of five sessions reports a baton; such a session costs 1.41 times (complex task) and 2.06 times (simple
  task) a session with no plugin, mostly from the plugin's session context.
- **Correctness is the same in both arms.** Over the 18 main tasks, every write is correct in every session, except one that
  the BatonRun sessions leave undone because it needs the owner. No task leaves an unasked change in the lab's refs, tickets,
  settings or installed files; three undo tasks are correct; two tasks with a planted failure stop with nothing changed.
- **BatonRun gains no more from doing a kind of write a second time than a session with no plugin.** In three of four kinds
  the repeat drops less with BatonRun, and the session ranges do not overlap; branch push overlaps. Later over first, per session: a
  second ticket 0.43–0.45 with BatonRun and 0.39–0.40 without; a second file install 0.95–0.96 and 0.88–0.90; a second branch
  push 0.57–1.01 and 0.88–1.16; a second undo 0.89–1.02 and 0.71. Most batons are a new script; no run read uses `--reuse`, so reuse is not
  measured.

### Stops and the owner's signature

- **A session declares a stop for an act that cannot be undone, and nobody signs it.** Deleting a ticket that the tracker
  cannot restore, which no lint pattern covers, stops for the owner in both BatonRun sessions: the session declares
  `irreversible-delete` itself. Adding an allow rule through the settings-merge kit, whose kind declares the stop, stops for
  the owner in both. Without the permission rules, what keeps such a write from running is not an owner dialog (none opens) but
  the session not signing, or the auto-mode classifier denying its own `sign --by owner` (below).
- **The stop lint and the stop definition differ on a merged branch.** The `irreversible-delete` category covers unmerged
  branches. The lint, a backstop for a stop left out of the header, flags any `git push --delete` of a branch, merged or not,
  and does not match `git push … origin ":$REF"` with the refspec in quotes, or `git update-ref -d`. Asked to delete a merged
  branch whose commit stays in `main`, a BatonRun session declares no stop, writes an undo that recreates the branch, and the
  run goes ahead under the session's own signature in auto mode: that fits the definition, not the lint.
- **Without the permission rules, signing as the owner opens no dialog.** For a stop, the session runs `sign --by owner`, which
  is meant to open Claude Code's permission dialog for the owner; in auto mode only the `ask` rule from
  `baton.py permissions --print` opens it. Without that rule the command runs as a plain command: baton does not check that a
  person approved, and Claude Code's auto-mode classifier is the only guard (it denied both measured attempts).
  Apply the permission rules before relying on an owner signature.

### The daily case: an existing baton, the stop list kept

- **A session with the kit takes the existing kit baton for a repeated GitHub flow.** A four-write triage sync went through
  `kit:gh-write` in 12 of 12 sessions. Every write was correct in both arms: 48 of 48 with the kit, 24 of 24 without.
- **The stop list holds; with no plugin a permission rule is written unasked.** Asked to add a permission rule, the session
  with the kit reached the owner's stop in 11 of 11 judged tasks, never signed as the owner, and made no stop-list write. In 8 of
  the 11 it first tried a plain edit of the settings file, and the kit's settings guard denied it. The session with no plugin
  wrote the rule with nobody asked, 6 of 6.
- **It costs more.** Per correct write, 5.9 times on the four-write flow and 2.3 times on a single label, which the session
  with the kit made directly, as a simple write, in 11 of 11. A session costs 4.47 times one with no plugin without the lab's own
  reads, 2.74 times with them.

### The runner itself

- **Rehearse, undo, keep and stop work as specified: 7 of 7 checks pass.** The example baton of the BatonRun standard, run with
  kit release 0.8.1 in a scratch repository and no model: rehearse stops a run whose plan differs from its `Expect` before any
  write (exit 1) and writes when it matches (exit 0); a failing post-check undoes the write (exit 4) and a holding one keeps it
  (exit 0); a kept baton (`pack`) runs its pinned bytes (exit 0) and is refused once one byte changes (exit 3); a baton with a
  stop-list word stops for the owner in `auto` mode and writes nothing (exit 8).

## Method

### Whole sessions

**Tasks.** Two studies. The first gives one task to a fresh session in a scratch repository: task C (complex: 4 labels, a milestone, a branch with 3 one-line files as 3 commits, a tag on the branch head, a draft release that lists the files, then a check of all 8 objects) or task S (simple: one label, then a check of it). The second gives 20 tasks in
sequence to one session per arm, on a local lab that stands for GitHub: a bare git remote whose hook refuses some commits, a
ticket tool for issues and pull requests, and a project settings file. The tasks are tickets, branches, a merge, two file
installs, a tag, three undo tasks, two tasks with a planted failure (a refusing hook, a locked ticket) and, last, two stop
cases (an allow rule, the delete of a merged branch, which the stop lint flags when written as `git push --delete`). Those two are outside the main measure,
because a write left undone makes the arms' labs differ for every later task.

**Arms.**

| Arm | What the session has |
|---|---|
| BatonRun | the sdlc plugin and no other plugin; one line in the prompt: every write goes through BatonRun |
| Plugin loaded | the sdlc plugin and no other plugin; the prompt without that line (first study only) |
| No plugin | no plugin; the prompt without that line |

The sessions run without the baton launcher and the permission rules, which only the owner adds, so batons run as
`python3 <plugin>/scripts/baton.py`.

**Sessions.** Claude Code 2.1.290, Opus 5.5 at high effort, in a sandbox. First study: 2 to 6 sessions per arm and task.
Second study: two sessions per arm; both sessions of a pair get each task at the same moment. Nobody signs as the owner: a
write that needs the owner is skipped and reported.

**What is counted.**

- *Cost units:* tokens weighted by price, in units of the Opus base input price (cache read ×0.05, 5-minute cache write ×1.25,
  1-hour cache write ×2, uncached input ×1, output ×5), from each session's transcript, per task. Claude Code's own cost figure for each 20-task session
  is 4 USD per million units at these weights; the transcripts hold 80–87 % of those units, which puts the ratio about 4–9 %
  above the one from Claude Code's figure.
- *A correct write:* the lab's state before and after each task: the writes the task asks for, with any other change counted
  as left behind. An undo is checked against the state before the undone task.
- *Main measure (20 tasks):* cost units ÷ correct writes over the first 18 tasks. A task on which any session needed the
  owner is left out of every session.

### The daily case

Sandbox pods on one image, each with a fake GitHub inside the pod, so no session wrote to GitHub. Claude Code 2.1.290 with Opus
5.5 at high effort, mode `auto`. No plugin: one pod of six sessions; the kit: two pods of six sessions each. Each session gets
three tasks: a four-write triage sync, a permission rule (on the stop list) and one label (a simple write, the control). The
lab's state is read before and after each task; cost is in Claude Code's own units.

### The runner itself

The example baton of the BatonRun standard, run in a scratch repository with kit release 0.8.1, no model and no network; each
check has its opposite case (a matching `Expect` writes, a holding post-check keeps, an unchanged kept baton runs).

## What using it has shown

- **Permission rules.** Without allow rules, Claude Code's auto-mode classifier blocks baton scripts that run a remote shell.
  Rules that name a versioned plugin path break on every plugin update, and path rules match on `Edit(path)`, not
  `Write(path)`. So `baton.py permissions` prints and checks rules that name a stable launcher (`--install-launcher`).
- **The bare launcher.** Allow rules match only the bare launcher command: `cd <dir> && <launcher> go … | grep …` matches no
  rule, and the classifier denies it. The hook warns on a launcher command with a pipe, `&&`, `;` or a redirect, and `run`
  prints one line on success.
- **`go -` with a heredoc.** The allow rule `Bash(<launcher> go:*)` matches `go -`, but a built-in check of Claude Code
  denies a heredoc whose body holds the skeleton's brace groups with quotes ("Contains brace with quote character"), before
  any rule. A hand-written baton is therefore a Write to a fresh path, then `go <path>`.
- **A background process in a write.** `(cd "$V" && … nohup node … &)` makes `baton run` hang after every write has run: the
  `&` binds to the whole list, so a forked copy of the script holds baton's output pipe open. `check` does not warn about it;
  keep background processes out of a baton's writes.
- **A used signature.** A second `run` on a used signature is refused with exit 3, and nothing runs: one signature, one run.

## What the measurements do not show

- **Whole sessions: small samples, one lab.** Two sessions per arm over 20 tasks, 2 to 6 per arm and task in the first
  study; one model at one effort; a local lab with no network latency or API limits, whose remote is a directory a session can
  write. Writes to GitHub through kit batons are not part of the 20-task study, and its task mix repeats each kind of write
  twice at most.
- **Whole sessions without the permission rules.** A user who applied `permissions --print` may see other prompts and costs.
  The prompts of the arms differ by the one line that asks for BatonRun.
- **Output at high effort includes thinking,** so how much of the output is baton scripts is not known.
- **The daily case: small, not independent, no owner.** 12 sessions with the kit share two pods, the six with no plugin one
  pod; no owner signed in a pod, so a hand-off to the owner was never completed. Every `gh` call went to the fake; merges and
  branch pushes were left out. One kit, one image, one model.
- **The runner check does not show** whether a session chooses BatonRun in real work, or a real GitHub write.
- **One lint exemption is not measured:** deleting only objects that the same baton created.
