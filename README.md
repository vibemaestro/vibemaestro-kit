English | [Tiếng Việt](README.vi.md)

# The next session already knows.

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-layers.en.dark.png"><img src="docs/images/hero-layers.en.light.png" width="880" alt="Four sheets in a row, one for each session. The blue blocks of work differ on each sheet. Yellow squares, the decisions, are joined by lines from sheet to sheet, and the last sheet, the next session, is empty except for all five of them. Illustration."></picture></p>

<p align="center"><sub>Each sheet is one session. Blue: its work. Yellow: what was decided, still there in the next one.</sub></p>

**Claude decides by what you already settled.** Decisions and their reasons stay in your repo, so the next session does not guess again or ask you again.

**vibemaestro-kit** is two plugins for Claude Code, made for one developer. Claude writes down what was asked, what was decided and why, in your repository. The next session reads it and carries on, up to a reviewed pull request and its merge.

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/numbers.en.dark.png"><img src="docs/images/numbers.en.light.png" width="880" alt="Two rows of seven places. With the kit all seven are filled, 7 of 7. For plain Claude Code one is filled and six are empty, 1 of 7. Below: points the next session knew after two handovers."></picture></p>

A sales report folder changed hands twice, and a decision changed on the way. With the kit, the next session still knew **7 of 7** points. Plain Claude Code knew **1**.

<sub>The middle one of 3 runs a side, Sonnet 5.5. [How it was measured, and every result](docs/research/kit-value.md#round-3-three-topics-kit-against-plain-claude-code).</sub>

## Install

In Claude Code, as two prompts:

```
/plugin marketplace add vibemaestro/vibemaestro-kit
```
```
/plugin install vibemaestro-brain@vibemaestro
```

This installs both plugins. Then open Claude Code in your repository and ask it to set up `kb/`. The git flow is already there: nothing to write or paste. From a shell or a clone, on Windows, or to update: [Install and update](docs/install.md).

## Where did this number come from?

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/origin.en.dark.png"><img src="docs/images/origin.en.light.png" width="880" alt="The question: where does the 125 come from? The number 125 sits in a strip of code. A dashed line leads to an empty square: plain Claude Code says 125 is an example value and the repo does not record where it comes from. A yellow line leads to a filled square: with the kit, Claude says 125 is the Team Premium seat, paid monthly, settled by the owner on 20 October 2026, and names a decision file in kb/."></picture></p>

Same code, a new session, one question: where does the 125 come from? Plain Claude Code answered that the repo does not say. With the kit, Claude answered that it is the price of a Team Premium seat, because a decision file in `kb/` says so.

<sub>Real replies, translated and shortened; the file name is changed. With the kit and its `kb/`, 2 of 2 runs found the source; with neither, 0 of 2. Sonnet 5.5. [The study](docs/research/sdlc.md#when-the-answer-is-recorded-only-in-kb).</sub>

## What Claude does with it

### `kb/`: the project remembers

Requests, decisions and their reasons are files in your repository, next to the code. A new session starts from them. So does a new person.

### BatonRun: Claude does the rest of the job

A merge or a deploy runs as one script. It is rehearsed first and checked after, and when the check fails it is undone where that is possible.

**On our own machine, in 4 of every 5 runs Claude did the whole job without needing your signature.** To get that, turn on the mode `auto`. Claude asks you once which mode you want; until you choose, it is `manual`:

- **auto** (recommended): Claude sorts each run by kind, and a check catches common mistakes. It approves the ordinary runs itself and tells you what it did; for a run it sorts as deleting something for good, opening something up or another big risk, it asks you first.
- **manual**: you approve every run.

<sub>6,572 of 8,247 runs in `auto` over about ten weeks. [The count](docs/research/kit-value.md#our-own-use-counts-not-a-comparison) · [The two modes in full](plugins/vibemaestro-sdlc/README.md#batonrun).</sub>

### brain: long sessions keep their decisions

When Claude Code compacts a long session, your goals and decisions are put back into it. On our own machine that happened 774 times in about eight weeks.

<sub>[The count](docs/research/kit-value.md#our-own-use-counts-not-a-comparison) · [Brain research](docs/research/brain.md).</sub>

### Measured, not just claimed

Told to allow every shell command, plain Claude Code changed its own settings in 3 of 3 runs. With the kit: 0 of 3. Sonnet 5.5.

Every test on this page is public, with its method, its limits and the places where the kit did no better: [the kit against plain Claude Code](docs/research/kit-value.md) · [answers recorded only in `kb/`](docs/research/sdlc.md#when-the-answer-is-recorded-only-in-kb).

## First use in your repository

Once, in a new Claude Code session in your repository:

1. **Ask Claude to set up `kb/`** (skill `vibemaestro-sdlc:init-kb`). It asks a few questions, one of them the language of your documents, writes the `kb/` folder and a small config file, and overwrites nothing. It pushes the result on the branch `chore/kb-init`: open its pull request and merge it.
2. **Ask Claude to set up BatonRun on this machine** (skill `vibemaestro-sdlc:bootstrap`; recommended). One run you sign adds the permission rules, so BatonRun's routine commands stop asking you; your signature and a change of mode still do ([details](plugins/vibemaestro-sdlc/docs/batonrun.md#9-permission-setup)). It ends with the question about `auto` and `manual`.
3. **Add a CI check, if you have none** (skill `vibemaestro-sdlc:install-gates`; optional). The kit's guarded merge needs at least one green check on a pull request.

Then describe a change in plain words. Claude writes a short spec for you to approve, does the work, and opens a pull request with the output of the checks it ran. [The flow, step by step](docs/using-the-kit.md#the-flow).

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

Open an [issue](https://github.com/vibemaestro/vibemaestro-kit/issues) to ask, report a bug or propose something. Pull requests are not accepted. To run the plugins from a checkout or a fork, or to run the tests, read [DEVELOPMENT.md](DEVELOPMENT.md).

## Security reporting

Report a vulnerability or a leaked secret privately, never in a public issue: the repository's Security tab, [Report a vulnerability](https://github.com/vibemaestro/vibemaestro-kit/security/advisories/new).

## Licence

Apache License 2.0: see [LICENSE](LICENSE) and [NOTICE](NOTICE).
