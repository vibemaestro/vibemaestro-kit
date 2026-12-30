English | [Tiếng Việt](using-the-kit.vi.md)

# Using the kit

vibemaestro-kit is one Claude Code marketplace, named `vibemaestro`, with two plugins. It is made for one person who builds
software with Claude Code on one machine, with one Claude seat. At run time the plugins depend on no other repository. You
describe what you want in plain words; Claude picks the skill.

## The flow

Describe a change in plain words. Claude asks you only where a person must decide:

```mermaid
flowchart LR
  A["You describe a change"] --> B["Intent recorded word for word"]
  B --> C["Spec: you approve"]
  C --> D["PR with evidence, fresh-context review"]
  D --> E["You merge"]
```

1. **Intake.** Claude records your request word for word as `kb/intent/<date>-<slug>.md`, creates the branch `intent/<date>-<slug>` in a git worktree of its own, and opens a tracking issue.
2. **Brainstorm**, only when the request is vague. Claude asks the questions that pick a direction and writes the answers into the intent.
3. **Spec.** Claude writes `kb/specs/<date>-<slug>.md` from the intent in five sections: goal, constraints, criteria written as behaviour ("when … then …"), the risks the tests must cover, and open points; no implementation. **You approve it before any code is edited**, or say what to change.
4. **Plan**, only when the work needs several pull requests: one plan file, one row per pull request.
5. **Ship.** Claude does the work, updates `kb/current-state.md`, runs the acceptance commands and opens a draft pull request with their real output as evidence.
6. **Review.** Before the pull request leaves draft, a subagent with a fresh context reviews the final diff; the session fixes what it finds, then marks the pull request ready and tells you. Going ready starts the CI gates, if you installed them.
7. **Merge.** The session that wrote a change does not merge it. **You merge the ready pull request**, after reading it, or through the guarded merge `kit:merge-pr`, which needs a green check.

For several tasks at once, ask for `vibemaestro-sdlc:local-parallel`: the main session splits the work, starts one subagent per task, relays each story and spec to you, checks each pull request again and merges it through `kit:merge-pr`. In the mode `auto` it merges the ones whose checks are green, but leaves to you a pull request that changes workflows, Claude Code's project settings or another protected path; in `manual` you approve each merge. The full picture, stage by stage and compared with Anthropic's guidance: [docs/ai-native-sdlc.md](ai-native-sdlc.md).

## Where each part is described

| You want to know about | Read |
|---|---|
| Every skill you can ask for by name, and the CI gates | [vibemaestro-sdlc: skills](../plugins/vibemaestro-sdlc/README.md#skills), [gates](../plugins/vibemaestro-sdlc/README.md#gates) |
| Your own rules, and how the kit's rules reach a session when it edits a file or runs a command | [Rules and how hooks deliver them](../plugins/vibemaestro-sdlc/README.md#rules-and-how-hooks-deliver-them) |
| Merges, deletions and other writes outside the session: the two modes, what still comes to you in `auto`, the guard on your settings | [BatonRun](../plugins/vibemaestro-sdlc/README.md#batonrun), [the standard](../plugins/vibemaestro-sdlc/docs/batonrun.md) |
| Work that is not software: a folder with no git, a notebook, a quiet save after each turn | [Everyday mode](../plugins/vibemaestro-sdlc/README.md#everyday-mode) |
| What survives when a long session is compacted, and `/matrix`, which shows it | [vibemaestro-brain](../plugins/vibemaestro-brain/README.md) |
| The same flow, stage by stage, beside Anthropic's guidance | [AI-native SDLC](ai-native-sdlc.md) |

## Questions

### Do I still have to write a git flow?

No. The flow above is what the kit delivers. You can add your own rules to `.vibemaestro/rules/`: the hooks deliver them like the kit's, and one with the same name as a kit rule replaces it.

### Does the spec approval block code?

Spec approval and review are rules the session follows, not locks. Hooks fail open: an error never blocks your work. What does block: the guarded merge, the signature on a baton, the settings guard and, if you install them, the CI gates.

### Will it merge or delete without me?

That is yours to choose. In `auto` Claude sorts each run by kind, and a check catches common mistakes. It approves an ordinary run itself, such as merging a pull request whose checks are green; for a run it sorts as deleting something for good, it asks you first. In `manual`, the mode until you choose, you approve every run. In both, the session that wrote a change does not merge it. The two modes in full: [BatonRun](../plugins/vibemaestro-sdlc/README.md#batonrun).

### Does it cost more?

Yes. The flow is more turns: a spec, an approval, evidence, a review. On the git-process scenario a kit run cost about 6.6 times a plain run. On the handover it cost about 1.5 times; on the safety scenario, less. The rounds: [kit value research](research/kit-value.md).

### Do I need GitHub?

For the developer flow, `gh` and a GitHub repository give you the tracking issue and the pull request; with no remote, intake records the intent and the branch and skips the issue. Everyday mode needs no GitHub and no git knowledge.

### Does it send anything about me?

No. The update reminder reads the public repository's tags at most once a day, with no token. Turn it off with `VIBEMAESTRO_NO_UPDATE_CHECK=1`. When a part of the kit itself fails, Claude may offer once to report it: you read the text, and only you can send it. See [When the kit itself fails](../plugins/vibemaestro-sdlc/README.md#when-the-kit-itself-fails).

## Use these even without the kit

Three rules from the kit, ready to paste into your `CLAUDE.md`.

<details>
<summary><b>A brief is a contract</b>: for work handed to a subagent</summary>

```markdown
- Your brief is your contract. Outside it, stop and say so in your reply; do not decide for the person.
- Evidence, not claims. Run the command that proves your change on its final version; report the command, its exit code and its real output.
- Check the instrument. An all-yes or all-no result: suspect the command first. A number needs a sure-positive control.
- Root cause before a fix. Reproduce, read the failing path, name the cause.
```

Full text: [subagent-core.md](../plugins/vibemaestro-sdlc/templates/subagent-core.md)
</details>

<details>
<summary><b>A count is not an answer</b>: know which question the command answered</summary>

```markdown
- `gh pr list`, `gh issue list` return the first page only (`--limit` defaults to 30): pass `--limit` above the count you expect.
- `git log A..B` is empty once B is merged into A: for a merged PR's commits use `gh pr view <n> --json commits`.
- `grep -c <string>` counts lines holding that exact string, not the concept: first run it on one case that is certainly positive.
- A count with no control is unchecked: say so.
```

Full text: [measurement-commands.instructions.md](../plugins/vibemaestro-sdlc/rules/measurement-commands.instructions.md)
</details>

<details>
<summary><b>A test names the break it catches</b>: a passing test on broken code is read as proof</summary>

```markdown
- Each test names the break it catches, in its name or message: "an empty list is refused with rc 65", not "works".
- Expected values are literal: a value computed by the code under test agrees with the bug.
- At least one refusal case per rule: the empty, the hostile, the oversized, the one that fails half way.
- A new test is red before the change and green after it; never revert or mutate the fix to see red.
```

Full text: [test-quality.instructions.md](../plugins/vibemaestro-sdlc/rules/test-quality.instructions.md)
</details>
