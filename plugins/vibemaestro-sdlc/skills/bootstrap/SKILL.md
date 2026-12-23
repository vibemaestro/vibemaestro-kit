---
name: bootstrap
description: "Use when: a session starts on a new or moved machine, there is no baton launcher yet, or SessionStart says the baton permission check failed. One owner-signed kit run (kit:bootstrap) installs the launcher and adds the permission block (with attribution off and the kit's defaults where a key is absent) to the user settings, after a machine report; then the session post-checks, asks the person once who approves the runs (auto recommended) where nobody chose, and does the follow-up steps the report's plugins name."
---

# bootstrap: set up BatonRun on a machine in one run

The setup is one kit run, `kit:bootstrap`. Its rules (check, rehearse, sign, run, post-check, undo, the decision
card, the modes) are BatonRun's: the standard is `docs/batonrun.md` in the plugin root, the operating instructions are the
skill `batonrun`. This file adds only what is particular to the bootstrap.

## What the run does

- **Report.** `CHECK` lines: the sdlc version running and installed, the launcher, the rules in force, the mode,
  attribution, each default (`CHECK default bashOutputMaxChars: …`), `gh auth status`. Each installed plugin that depends on this one and ships `scripts/bootstrap_report.py` adds
  its own lines: what that plugin needs on this machine, and where its follow-up steps are written.
- **At most two writes.** It installs the launcher, then merges the printed block into the user settings through the kind
  `settings-merge`. The kind adds rules, absent attribution keys and absent defaults, removes only the stale allow rules the engine names (below), and flips nothing; a missing settings file
  is created as `{}` first.
- **Header.** `Stops: security-boundary`: it adds allow rules, so the owner signs, in every mode.
- **Undo.** It puts each file back byte for byte while it is what the run left.
- **Refusals.** It refuses at rehearse (the run's own exit 3) when there is nothing to do, or when adding rules cannot reach
  `permissions --check` rc 0 (an unsafe rule the owner must remove by hand; the refusal names it). The old broad ask rules
  (from before the anchored block) are set aside: `kit:permissions-upgrade` swaps them after it.
- **Stale allow rules.** It removes one kind of rule: an `allow` rule of the user settings, tool `Bash`, naming `baton` and an
  `sdlc` version directory other than the installed one (the finding `names version …`). The plan line lists each, `remove allow -N
  [the rules]`; nothing else is removed (not an ask or deny rule, not a project rule, not one of the installed version). When this
  copy of `baton.py` does not run from a version directory the installed version is unknown and it removes none.

## Steps

1. Rehearse with the plugin's baton.py (there is no launcher to call yet):

       python3 "${CLAUDE_PLUGIN_ROOT}/scripts/baton.py" rehearse kit:bootstrap

   `REFUSE nothing to do here: … kit:permissions-upgrade swaps`: only the old broad ask rules are left; run
   `kit:permissions-upgrade` the same way (skill `batonrun`: card, the owner's sign, run), then step 4. Any other
   `REFUSE nothing to do` with `the rehearse phase exited 3`: the machine is set up. Skip to step 4. Any other REFUSE: tell
   the owner what it names and stop.
2. Write the decision card (skill `batonrun`). A default the report marks `absent` gets one card line: the key and its value,
   that only a successful command's output is cut (the rest goes to a file), and the saving the report calls expected, as an
   estimate, never as measured. A default marked `set` or `not added` is left as it is: the run never changes a value the owner set. Then run the `sign --by owner …` command that rehearse printed, once, alone in
   its Bash call: the plugin's hook opens the dialog even before this run installs the ask rule, and the owner's click is the
   signature. A refusal or a rejected dialog: tell the owner and stop. A `!` line has no dialog record and is refused.
3. After the owner signed, the session runs `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/baton.py" run kit:bootstrap`.
   If Claude Code's Self-Modification guard denies it (it writes the user settings), hand that same command as one `!` line.
   `run: ok` means the run's own post-check held.
4. The session's post-check, no writes: `<launcher> permissions --check` must be rc 0. The launcher is
   `$XDG_STATE_HOME/vibemaestro/baton/bin/baton`, else `~/.local/state/vibemaestro/baton/bin/baton`. When rc 7 names only old
   broad ask rules (`kit:permissions-upgrade replaces it`), run that kit as in step 1, then check again.
5. Ask who approves the runs, once, only when the first line of that check says `mode manual (from the default)`: no choice
   is in force. From the owner's choice or the machine policy, or in a sandbox: ask nothing.
   The question is in the section "Not chosen yet" of `${CLAUDE_PLUGIN_ROOT}/skills/batonrun/modes.md`: read it and ask it as
   it says. On the person's answer run `<launcher> mode <answer>`, alone in its Bash call: their click in the dialog sets it,
   `manual` too. No answer or a rejected dialog: go on without asking again; the first run that stops for the mode asks.
6. Do the follow-up steps a dependent plugin's report lines point to, as that plugin's own text says.
7. Hand over what the report shows missing, each as its own short `!` line, never two commands joined. A wrapped paste of
   two joined commands breaks.
   - `! gh auth login`
   - a login or a file a dependent plugin's line names, as that plugin's text says
   - Claude Code's own install of a plugin the machine lacks (`! claude plugin install <plugin>@vibemaestro`, or `/plugin`):
     the Self-Modification guard denies a session that. An update of the plugins the `vibemaestro` marketplace already has
     installed is no `!` line: the session runs `<launcher> go kit:plugin-update <full kit sha>`, a `Stops: none` run.

The run never sets the mode, and until the person chooses it stays `manual`. `auto` is the owner's word only: this skill
runs `mode` only on their answer in step 5.
