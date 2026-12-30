<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/name.dark.png"><img src="docs/images/name.light.png" width="270" alt="vibemaestro-kit"></picture></p>

<h1 align="center"><a id="vibe-code-day-after-day-the-quality-holds"></a>Vibe code day after day. The quality holds.</h1>

<p align="center">A second brain and an SDLC for Claude Code.</p>

<p align="center"><a href="https://github.com/vibemaestro/vibemaestro-kit/releases"><img src="https://img.shields.io/badge/dynamic/json?style=flat-square&amp;labelColor=0b1526&amp;url=https%3A%2F%2Fraw.githubusercontent.com%2Fvibemaestro%2Fvibemaestro-kit%2Fmain%2Fplugins%2Fvibemaestro-sdlc%2F.claude-plugin%2Fplugin.json&amp;query=%24.version&amp;prefix=v&amp;label=release&amp;color=24507f" alt="release"></a> <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-24507f?style=flat-square&amp;labelColor=0b1526" alt="license: Apache-2.0"></a> <a href="#install"><img src="https://img.shields.io/badge/Claude%20Code-plugin-24507f?style=flat-square&amp;labelColor=0b1526" alt="Claude Code plugin"></a></p>

<p align="center"><sub>English · <a href="README.vi.md">Tiếng Việt</a></sub></p>

<p align="center"><img src="docs/images/hero.en.png" width="880" alt="Above is the second brain, a network of nodes in the shape of a brain, with the goal, a lit yellow mark, at its centre. Its light goes down into Session 1, 2, 3 and the next session, and every sheet carries the same goal mark. One road runs at the feet of all four sessions: Request, Spec, Code, Review, a gate, then Merge. Everything stands on BatonRun, a block of script: two steps are done, the third fails, the fourth has not run, and one path takes the whole set back to its start. Illustration."></p>

<p align="center"><b>vibemaestro-kit</b> is two plugins, made for one developer.</p>

## Vibe coding is fun for hours, and starts to hurt after weeks

At first everything moves fast. Then the project grows, one session follows another, and you may have caught yourself saying one of these:

**“Didn't we settle that yesterday?”**<br>
You open a new session, and Claude asks all over again, or does the opposite of what you decided. The [second brain](#second-brain) brings your goals and decisions back when a session starts.

**“Where did this number come from?”**<br>
The code still runs, but nobody remembers why it is the way it is. The [SDLC](#kb) keeps decisions and their reasons in `kb/`, next to the code, so Claude can look them up.

**“But it said it was done.”**<br>
You open it and it fails, so you are back to checking everything by hand. The [SDLC](#sdlc) has an agent with a fresh context review the final version, and then gates stop a pull request that is not up to standard.

**“It broke halfway through.”**<br>
You leave it running overnight, and in the morning the job is half done and nobody can say what has changed. [BatonRun](#batonrun) runs the whole job like a transaction: it rehearses first, and when the run or the check fails it undoes the job if it can be undone.

## <a id="second-brain"></a><a id="brain-every-day-still-the-same-goal"></a>Second brain: decide once, and the next session still sees it

Work that takes days runs through many sessions, and a long session gets compacted sooner or later: Claude Code replaces the conversation with a summary, and something you said in one sentence can drop out of it. The second brain keeps such things in a place that does not depend on the summary. You decide the goals and the decisions; Claude notes the work in hand, the next steps and the traps to avoid. Both halves come back when a session starts and after it is compacted; on our own machine, in about eight weeks, the brain put them back after **774** compactions. The picture below is an example.

<p align="center"><img src="docs/images/second-brain.en.png" width="880" alt="A brain drawn as a network of nodes, with the goal, a lit yellow mark, at its centre, linked down to two panels. You decide: the goal is that clients book online; done when booked in 3 steps; not doing a separate app; review in 12 days; the decision is that prices include tax. Claude notes: in progress, the time picker page; next, the confirmation email; avoid the client-side clock. The content is an example."></p>

- **Your own words are kept as you said them.** Each goal also says what “done” means, what will not be done, and a day to review it.
- **Only you change what you decided.** Goals and pinned decisions change only when you agree in Claude Code's own dialog.

Read more: [how the brain works](plugins/vibemaestro-brain/README.md#how-it-works) and [how the 774 were counted](docs/research/kit-value.md#our-own-use-counts-not-a-comparison).

## <a id="sdlc"></a><a id="process-and-gates-every-pull-request-meets-the-same-bar"></a>SDLC: a spec before the code, a gate before the merge

When Claude says “done”, you want to know what the work went through to get there. With the kit, Claude records your request word for word, writes a short spec for you to approve, and only then edits code. It opens a pull request with the real output of its checks, and an agent with a fresh context reviews the final version. Before the merge there are still the gates: in the picture below, a new commit has not been reviewed, so the pull request stops there. `pr-sensitive` reads the pull request's description, comments and commit messages, not the code.

<p align="center"><img src="docs/images/sdlc-gate.en.png" width="880" alt="A road runs through Request, Spec, Code, Review and a gate, then on to Merge. The request is recorded in kb/intent, the spec in kb/specs, and what was decided in kb/decisions. At the gate, pr-sensitive passes because the description, comments and commit messages give away no secret, and pr-evidence is red because the new commit has not been reviewed, so the pull request stops there and does not reach Merge."></p>

- **The gates are installed once per repository.** They are CI checks on GitHub, and you just ask Claude to install them (skill `install-gates`).
- **A pull request cannot loosen its gates by editing their settings.** The gates read them from the base branch. While a check is red, the kit's guarded merge refuses the pull request.
- **Three agents, each for one job.** `researcher` answers a question from code, documents and the web, with a source for each claim. `design-reviewer` opens your web app with the Playwright your repository already has and measures the screens a change touches. `blind-grader` scores versions of something an AI made without knowing which is which.
- **Old worktrees clean themselves.** Claude gives each change a folder of its own. Once the work has landed, nothing in the folder is unfinished and nobody has used it for 24 hours, the kit removes it in the background; in doubt it stays, and the branch always stays. On Windows nothing is removed.

Read more: [the flow, step by step](docs/using-the-kit.md#the-flow) and [what each gate checks](plugins/vibemaestro-sdlc/README.md#gates).

### <a id="kb"></a>`kb/`: no need to guess, the answer has a source

A few weeks later you meet a number in the code and cannot remember why it is there. The process above has left the requests, the decisions and their reasons as files in `kb/`, next to the code, so a new session has somewhere to look. We asked the same question about the same code, with Sonnet 5.5. With the kit and its `kb/`, Claude found where the number comes from in **2 of 2** runs; with neither, in **0 of 2**. In the picture below, the replies are real; the line of code is an example.

<p align="center"><img src="docs/images/kb-decision.en.png" width="880" alt="An example line of code says seat_price = 125. From the 125 a yellow line leads to the file kb/decisions/seat-price.md. With the kit, 2/2: 125 is the Team Premium seat, paid monthly; the owner settled it on 20 October 2026. Plain Claude Code, 0/2: 125 is an example value, the repo does not record where it comes from. Real replies, translated and shortened; the file name is changed."></p>

What was decided can also last through handovers. In another test, a sales report folder, not a code repository, changed hands twice, and a decision changed on the way. With the kit, the next session still knew **7 of 7** points; plain Claude Code knew **1 of 7**. That is the middle one of 3 runs a side, in everyday mode, also with Sonnet 5.5.

Read more: [the study with the 125](docs/research/sdlc.md#when-the-answer-is-recorded-only-in-kb) and [the handover test, with every result](docs/research/kit-value.md#round-3-three-topics-kit-against-plain-claude-code).

## <a id="batonrun"></a><a id="batonrun-like-a-transaction-for-scripts"></a>BatonRun: it breaks at step 3, and goes back to the start

Some jobs are a chain of steps: edit a few files, change the database, then write the change down. When a step breaks in the middle, the job can be left half done, and carrying on from there invites more trouble. BatonRun puts the whole job in one script and runs it like a transaction: it rehearses with nothing written, runs for real and checks the result, and when the run or the check fails it undoes what was written. The picture below is a run on a sample repository: the third step fails, and the two files already edited go back to what they were.

<p align="center"><img src="docs/images/batonrun-undo.en.png" width="880" alt="What a BatonRun run printed on a sample repository: config/pricing.json and web/pricing.md are updated, the step migrate db/014_price.sql fails with no such table: plans, then the undo restores the two edited files and prints VERDICT undo ok. A yellow line goes from the failed step, past the two restores, back to the start."></p>

- **Not everything can be taken back.** An act such as a merge is declared in the script beforehand, and BatonRun tells you if it cannot undo something.
- **A removed file goes to the trash.** Claude's BatonRun scripts move a file or folder of yours to the trash instead of running `rm`. The kit keeps it there for 14 days, unless your system empties the trash sooner, and Claude can put it back.
- **You choose when Claude has to ask.** In the mode `auto` (recommended), Claude approves the ordinary runs itself and tells you; for a run it sorts as deleting something for good, opening something up or another big risk, it asks you first. Until you choose, you approve every run.
- **In 4 of every 5 runs Claude did the whole job without needing your signature.** That is 6,572 of 8,247 runs in `auto` on our own machine, over about ten weeks.

Read more: [BatonRun and its two modes](plugins/vibemaestro-sdlc/README.md#batonrun) and [how the runs were counted](docs/research/kit-value.md#our-own-use-counts-not-a-comparison).

Every test on this page is public, with its method, its limits and the places where the kit did no better: [the kit against plain Claude Code](docs/research/kit-value.md) · [answers recorded only in `kb/`](docs/research/sdlc.md#when-the-answer-is-recorded-only-in-kb).

## Install

In Claude Code, as two prompts:

```
/plugin marketplace add vibemaestro/vibemaestro-kit
```
```
/plugin install vibemaestro-brain@vibemaestro
```

This installs both plugins. Then open Claude Code in your repository and ask it to set up `kb/`. The git flow is already there: nothing to write or paste. From a shell or a clone, on Windows, or to update: [Install and update](docs/install.md).

## First use in your repository

Once, in a new Claude Code session in your repository:

1. **Ask Claude to set up `kb/`** (skill `vibemaestro-sdlc:init-kb`). It asks setup questions, one of them the language of your documents, writes the `kb/` folder and a small config file, and overwrites nothing. It pushes the result on the branch `chore/kb-init`: open its pull request and merge it.
2. **Ask Claude to set up BatonRun on this machine** (skill `vibemaestro-sdlc:bootstrap`; recommended). One run you sign adds the permission rules, so BatonRun's routine commands stop asking you; your signature and a change of mode still do ([details](plugins/vibemaestro-sdlc/docs/batonrun.md#9-permission-setup)). It ends with the question about `auto` and `manual`.
3. **Ask Claude to install the gates** (skill `vibemaestro-sdlc:install-gates`; once per repository). The kit's guarded merge needs at least one green check on a pull request.

Then describe the change you want in plain words.

## Requirements

- Claude Code. The brain's decision items need 2.1.211 or later in Claude Code's own `auto` permission mode.
- Python 3.8 or later, `git` and `bash`. On Windows, Git for Windows brings `bash`.
- `gh`, signed in, and a GitHub repository, for issues and pull requests.

Tested on Linux and macOS. Windows 11: [which parts work](docs/install.md#windows--vs-code).

## Documentation

- <a id="what-it-is"></a><a id="the-two-plugins"></a><a id="before--after"></a><a id="why-it-is-different"></a><a id="what-you-get"></a><a id="the-flow"></a><a id="what-a-change-looks-like"></a><a id="commands"></a><a id="faq"></a><a id="use-these-even-without-the-kit"></a>[Using the kit](docs/using-the-kit.md): the flow, questions and answers, where each part is described, three rules to paste into any `CLAUDE.md`.
- <a id="more-ways-to-install"></a><a id="try-it"></a><a id="from-github"></a><a id="from-a-shell"></a><a id="from-a-clone"></a><a id="check-the-install"></a><a id="update"></a><a id="windows--vs-code"></a><a id="releases"></a>[Install and update](docs/install.md): requirements, shell and clone, updates, Windows and VS Code, releases.
- <a id="safety-model"></a>[vibemaestro-sdlc](plugins/vibemaestro-sdlc/README.md): `kb/`, the skills, the rules, BatonRun, everyday mode for work that is not software.
- <a id="brain"></a>[vibemaestro-brain](plugins/vibemaestro-brain/README.md): what survives a compaction, and how.
- <a id="what-the-numbers-say"></a><a id="evidence"></a>[Research](docs/README.md#evidence): the tests, with their methods and limits.
- [All documents](docs/README.md).

If the kit helps you, star the repo; to hear of each release, watch it with **Custom → Releases**.

## Contributing

Open an [issue](https://github.com/vibemaestro/vibemaestro-kit/issues) to ask, report a bug or propose something. Pull requests are not accepted. When a part of the kit itself breaks, Claude tells you it is the kit's fault and not yours, and offers once to write the report; you read it, and only you can send it. To run the plugins from a checkout or a fork, or to run the tests, read [DEVELOPMENT.md](DEVELOPMENT.md).

## Security reporting

Report a vulnerability or a leaked secret privately, never in a public issue: the repository's Security tab, [Report a vulnerability](https://github.com/vibemaestro/vibemaestro-kit/security/advisories/new).

## Licence

Apache License 2.0: see [LICENSE](LICENSE) and [NOTICE](NOTICE).
