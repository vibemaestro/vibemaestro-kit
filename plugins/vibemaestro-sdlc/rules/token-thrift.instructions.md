---
applyWhen: "reader:prints-long"
description: "A command that prints a long output to the session unfiltered (a whole file, a gh api answer, a CI log, an unbounded git log): read in parts, filter before it prints, hand a big read to a subagent"
---

# Token thrift: what a command prints stays in the context

What a command prints is sent again with each later model call until the next compaction. This reminds; it blocks nothing.

- **Read in parts.** `grep -n` for the place, then `sed -n 'A,Bp'` or `head`; not `cat` of a whole file to find one line.
- **Filter before it prints.** `gh api … --jq '<the fields you need>'`, `gh run view --log-failed | tail -50`,
  `git log --oneline -20`; `wc -l` first when you do not know how long a list is.
- **Hand a big read to a subagent.** Many files or a long log (saved to a file) read whole: the agent `vibemaestro-sdlc:researcher`
  on `agents.search_model` reads them and returns the conclusion; it has no shell, so hand it any git or gh output.
- **The output cap is a net, not a filter.** Past it Claude Code saves the output to a file; reading that file back costs the
  tokens again.
