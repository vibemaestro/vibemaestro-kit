# Reviewer brief

The brief a fresh-context reviewer gets (skill `ship` step 5, rule `before-ready` items 5 and 9); the reviewer runs on
`agents.review_model`, every round and the fix check alike. Fill the angle brackets; give facts and paths,
not your conclusion. The reviewer has none of your context: what is not in the brief, it does not know.

```markdown
You review <PR link> at head <full SHA>, with fresh context. Read the code at that SHA, not a summary of it.

## What it must do
Spec: <kb/specs/<date>-<slug>.md>. Its goals, in one line each:
- <goal 1>
- <goal 2>
The request and the brief, verbatim: <kb/intent/<date>-<slug>.md>; the plan row, when the intent names one: <plan file#row>.

## Risks to cover
The risks the author worked from (copied from the spec's `## Risks to cover`; an older spec: the rows of its `## Inputs and failure
cases`). For each: does the code handle it, and does a test prove it (red without the change, green with it)?
- <risk>

## Who writes the inputs
From the spec's risks: its actors line and its layer line (`Layer: normal`, `security` or `trust`; a changed file that matches the
repo's `merge.deny_globs` makes it security whatever the spec says).
- Actors: <each actor, and what it can write, with what tool>
- Layer: <normal | security | trust>, because <why>

## Files
- Expected to change (from the spec): <list>
- Changed (`git diff --name-only <base>...<SHA>`): <list>
Say why any changed file is not expected, and which expected file did not change.

## The story's ACs (a story's PR only)
The PR body's `<criteria heading>` section, one line per AC of the story at the head. For each line: is it ticked, and does the
evidence section hold the command that proves that AC, with its output? A ticked AC with no such command is a **defect** (reach:
the worker, `gh pr edit`, the PR body); an AC of the story with no line is one too.
- <the AC lines, copied from the body>

## The author's report: claims to check
Each line is a claim, not a fact. Check it against the code or by running the command; do not repeat it as your finding.
- <claim, with the command the author ran and the exit code it reported>

## What to return
1. **Spec verdict first**: for each goal, criterion and risk, met / not met / partly, with the file and line that shows it.
   Something the spec did not ask for is a finding too. On a story's PR, then each AC line: ticked or not, and the evidence
   command that proves it, or `no command` (a defect when the line is ticked).
   Then map each changed hunk to what it serves: an AC, criterion, goal, constraint, risk, plan row, brief item or the request's
   own words; a test, kb record, doc or evidence of a mapped change, and a stricter form of it, are traced too. Only a hunk that
   serves none is a finding, one line each: `untraced: <file>:<lines> — <what it changes>`; a hunk you can map is no scope
   finding. The worker resolves it in this PR: removes it, or names the requirement it serves; a new PR for it needs the owner's
   yes. Being untraced is never a correctness defect (a hunk that also breaks something is one, on its own reach): it opens no
   round, does not count toward the round cap, and does not turn pr-evidence red.
2. **Then the quality verdict**: defects, each with id, severity (high / medium / low), file:line, the input that breaks it,
   what happens, and a reach line: `reach: real data: <where you reproduced it>` or `reach: <actor>, <tool>, <entry point>`
   (who writes that input, with what, through which real entry of the change; the actor from the list above). A fixture shows
   the code path, not reach. A finding with no reach is a **hardening note**, listed apart with a line `would be real if: <what>`;
   it opens no round. A finding that needs an actor the list lacks is a hardening note, unless you argue the list misses one.
   The severity you give does not decide: a reached wrong result, a false refusal of a normal input included, is a defect even
   when low. In the security or trust layer, judge reach against the strongest actor that can touch the input (a compromised
   agent with its full tool set, a malicious PR author, another pod): a finding where one guard alone stands between that actor
   and the input is a defect, and so is one whose reach you can neither show nor rule out, or that needs deliberately hostile
   input; outside that layer those two are hardening notes. Read each changed function whole, with its callers and its tests, not only the diff lines. For each defect, name
   its class and the other places in the change where the same class may hide.
3. **Declined to judge**: what you did not check or could not decide, and why (no access, needs a live system, outside your
   knowledge). An empty list is a claim too.
```

A re-review after a fix round (rule `before-ready` item 9) uses the same brief with the round's head SHA, the defects the round
fixed, and the functions they touched; the reviewer reads those functions whole, not only the fix diff. Round 3 is the last: its
round comment carries the line `Round 2 defect: <what>; reach: <reach>`. A defect found in round 3 is fixed with its test and gets one fix check,
not a round: the same brief, scoped to the fix of that defect, returning `Fix check: pass` (hardening notes and unfixed low-severity reached defects listed after it, each with its line) or
`Fix check: defect: <what>; reach: <reach>` for the
comment whose first line is `<round comment prefix> <head SHA> — fix check of round 3`. A defect it finds stops the PR (the author
tells whoever briefed them, who decides): no more rounds. Once that defect is fixed in a later commit, one second fix check on the head may let the owner merge it (rule before-ready
item 9); a clean merge of the base into the branch after it needs no third.
