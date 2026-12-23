English | [Tiếng Việt](install.vi.md)

# Install and update

The short way, two prompts inside Claude Code, is in the [README](../README.md#install). This page has what each part needs, the
other ways to install, how to check and update, and what to know on Windows and in VS Code. `vibemaestro-brain` brings
`vibemaestro-sdlc` with it, so one install gives you the whole kit.

## Requirements

| Needed | For |
|---|---|
| Claude Code (`claude` CLI); tested with 2.1.290; the one-command shell install below needs 2.1.292 or later | everything; the brain's decision items need 2.1.211 or later in Claude Code's own `auto` permission mode |
| Python 3.8 or later (`python3`; on Windows the hooks also find `python` or `py -3`), `git`, `bash` | the hooks and scripts; the hooks, everyday mode and the brain are tested on Linux, macOS and Windows 11 with Git for Windows, the developer flow on Linux and macOS. Without Python no hook blocks anything and the session says what is missing |
| `gh`, signed in (`gh auth login`) | the tracking issue at intake, the pull request at ship, GitHub writes in BatonRun |
| A GitHub repository for your project | issues and pull requests; without a remote, intake records the intent and branch and skips the issue |

## From a shell

With Claude Code 2.1.292 or later, one command adds the marketplace and installs both plugins:

```bash
claude plugin install vibemaestro-brain --marketplace vibemaestro/vibemaestro-kit
```

With an older Claude Code:

```bash
claude plugin marketplace add vibemaestro/vibemaestro-kit
claude plugin install vibemaestro-sdlc@vibemaestro
claude plugin install vibemaestro-brain@vibemaestro
```

## From a clone

Use this to read the source first, to try a fork, or when GitHub is not reachable at install time. Give the clone's directory (`./` or an absolute path) to `claude plugin marketplace add`:

```bash
git clone https://github.com/vibemaestro/vibemaestro-kit.git
claude plugin marketplace add ./vibemaestro-kit
claude plugin install vibemaestro-sdlc@vibemaestro
claude plugin install vibemaestro-brain@vibemaestro
```

## Check the install

Both plugins should show `Status: ✔ enabled`; `claude plugin install` exits 0 even when a dependency is missing, so read this list:

```bash
claude plugin list
```

## Update

In a Claude Code session, run `/plugin`, open **Marketplaces**, choose `vibemaestro` and update it. Then run `/reload-plugins`, so the running session loads the new version (a new session loads it too).

From a shell: for a clone install, pull the clone first (`git -C <clone> pull`). Then, for either way:

```bash
claude plugin marketplace update vibemaestro
claude plugin update vibemaestro-sdlc@vibemaestro
claude plugin update vibemaestro-brain@vibemaestro
```

Then run `/reload-plugins` in a running session, or open a new one.

**Auto-update.** Claude Code does not update a third-party marketplace by itself until you turn it on: `/plugin`, **Marketplaces**, `vibemaestro`, **Enable auto-update**. It then updates the plugins when a session starts and says so; run `/reload-plugins` to load the new version.

## The update reminder

When a newer public version of vibemaestro-sdlc or vibemaestro-brain exists, a session start shows one line: the plugin, the installed and the new version, how to update, and the link to the release notes. Each plugin reads the public repository's tags at most once a day, in the background, with no token, and sends nothing about you or your machine. In everyday mode the line goes to Claude instead, which mentions it in your own language when it matters. An install whose manifest carries no version, such as a clone of a development tree, shows nothing. To turn it off:

- everywhere: set `VIBEMAESTRO_NO_UPDATE_CHECK` to `1`, for example in the `env` block of `~/.claude/settings.json`; Claude Code's own `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` turns it off too;
- in one repository: `"update_check": false` in its `.vibemaestro/sdlc.json`.

## Windows / VS Code

The kit runs in Claude Code's VS Code extension and in the Claude desktop app. The hooks, everyday mode and the brain are tested on Linux, macOS and Windows 11 with Git for Windows; the developer flow is tested on Linux and macOS.

- **What it needs, and why.** Git for Windows: Claude Code runs the kit's hooks through its `bash`, and in everyday mode the kit keeps the quiet saves of your folder in a local git history. Python 3.8 or later: the hooks and scripts are Python (on Windows the hooks also find `python` or `py -3`). `gh` and a GitHub repository are needed only for the developer flow. The hooks run when the installed files have Windows (CRLF) line endings.
- **How to check.** Open a Claude Code session in your folder. When something is missing, no hook blocks your work: the session start says in one line what the kit needs, what this machine lacks, and how to check again. You can also ask Claude to check the machine: it proposes the way to install what is missing that fits your machine, and asks before it installs anything. The kit has no install script and no fixed steps for Git or Python.
- **Install the kit without a terminal.** In the Claude Code panel in VS Code, type `/plugin` to open the plugin screen, add the marketplace `vibemaestro/vibemaestro-kit`, and install `vibemaestro-brain`.
- **What works where.** `vibemaestro-brain` runs on Windows too. The decisions and goals you pin in the brain work in the VS Code extension and the desktop app, Windows included: you approve each one in a dialog. Signing the kit's runs, waiting ones too (`/vibemaestro-sdlc:owner-sign`), works in the extension and the app. On Windows, signed runs and the owner's dialog work as on Linux and macOS for your own batons and for the kits `kit:bootstrap`, `kit:permissions-upgrade`, `kit:branch-push`, `kit:label-create`, `kit:pr-update-branch` and `kit:workflow-dispatch`; the other kits (a merge, a branch delete, for example), keeping a baton of your own (`pack`) and a baton that takes a file value refuse there, and the kit says so in one line.
- **Which mode the kit picks.** A folder that is not a git repository yet, or one whose history the kit's quiet save created, opens in everyday mode. A folder that already had git, or one connected to GitHub, is in developer mode. How it is chosen, how to fix it for a folder, and how to move to developer later: [Everyday mode](../plugins/vibemaestro-sdlc/README.md#everyday-mode).
- **A known limit on Windows.** A folder inside your work folder that has a Git history of its own with nothing in it yet (made with `git init`, no commit) is saved as ordinary files on Windows; on Linux and macOS the quiet save stops at it and says why. Nothing is lost either way, and that inner history is left as it is.

## Releases

Each plugin has its own version. A release is tagged `<plugin>--v<version>` in the public repository `vibemaestro/vibemaestro-kit`, and has a GitHub Release of the same name. Its notes are that version's section of the plugin's `CHANGELOG.md`, with its **Upgrade notes** (what an existing user must do or will notice), and how to update. The kit is not listed in the Anthropic plugin directory.
