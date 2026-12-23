# batonrun reference: the approval modes and the decision card

Read this when `go` exits 8 (the owner signs), before any `sign --by owner`, or when the owner talks about the mode. Also
printed by `<launcher> help modes`.

The owner's rule: the session confirms a normal baton itself, and asks the owner only for a big risk. The mode is
the owner's standing decision, not the session's per-script choice: `mode` prints it, `mode manual|auto` sets it, only on the
owner's word: a mode change takes the owner's dialog as `sign --by owner` does (below), and is refused without it. It lives in the
user's state directory, never in a repository; where the owner has not chosen, a machine policy (below) may set it.

- **manual** (the default until the owner chooses, where no machine policy sets it): the owner signs each script after seeing it.
  Right after the decision card the session runs `sign --by owner --seal <seal> <script> <args>`; that command opens a dialog
  showing the seal, and the owner's click is the signature. A seal that no longer matches (anything changed since it was shown) is
  refused.
- **auto**: for a script whose header says `Stops: none`, the session signs `sign --by coordinator-auto --seal <seal>` and runs
  it with no dialog and no question; it reports the one line `go: ok — <n> writes — <run log>`. A script with any stop word
  needs `sign --by owner`, with the owner's dialog, as in manual. A failed precondition or an Expect mismatch is not a stop:
  fix the script and rehearse again, as long as the fix does not widen what it touches. A fix that widens it needs the owner.

**The owner's window.** In mode auto a stop-list baton is signed `coordinator-auto` with no dialog while a window the owner
pinned in the brain for this very session covers it (`brain owner add --kind window … --lower <word>…`, at most 24 hours):
every Stops word is one it lowers, or the baton is a `kit:` it names, and none is excluded. `go`'s line then ends
`— window W<n>`. A window that names `kit:merge-pr` also lets `go kit:merge-pr` merge a pull request whose trust-layer changes
a plan row could cover, with no plan row; a baton file the pull request adds, a baton whose Stops it changes, or a change on a path a row the pull request names
marks `(signs again)` (a help to a pull request that names its row, not a guarantee), stays the owner's merge. Only the main session's own call is served: write the baton call alone in its Bash call, its words literal
(no variable, pipe, `cd` or script around it); a subagent gets neither a window nor `go --row`. Never under a window: `security-boundary`, `irreversible-delete`, `no-way-back`,
`history-rewrite`, `secrets`, `cluster-lane`, `money-org`, the owner merge (`kit:owner-merge`), the batons that change the
machine's permissions, a call naming a Claude Code settings file, `go --row`, `go --queue`, a sandbox
session. The owner says "stop": run `brain op close W<n> --reason <why>` at once (no dialog; `brain` is the brain command its session start names, `/bin/sh <brain plugin root>/scripts/brain`), and every signature and run after
it waits for the owner again. An exit-8 card that says `window: not lowered: <why>` names why the live window did not cover the
call: tell the owner, never widen the window yourself (a window is the owner's dialog).

**The machine policy.** Where nobody chose, a machine's builder may set the mode as root in `/etc/vibemaestro/baton-mode`
(`auto` or `manual`; a sandbox image sets `auto`): the owner's choice wins, then this file, then manual. It counts only as a
regular file, root's and closed to group and other, under directories that are all root's and closed (none a link), read in the
machine's own user namespace; a file there that fails any of this is ignored with a `NOTE` in `permissions --check`. `mode`
names where the mode came from, on stderr; a mode change in a sandbox stays refused, and names the policy when it set the mode.

**Not chosen yet.** A fresh install has no mode file: with no machine policy it reads as manual, `permissions --check` says
`mode manual (from the default)`, and the card of an exit 8 on a `Stops: none` baton says `Stop:     mode manual (not chosen
yet)`. Ask the owner once, at the end of the setup (skill `bootstrap`) or at that card, whichever comes first (never in a
sandbox: whoever answers there is not the owner). This is the question, put in the owner's language with every part kept and
no kit word added (AskUserQuestion where the harness has it):

> When Claude has to change something outside this session (merge a pull request, publish, delete, change your settings), it
> does it as one run that is checked and rehearsed first. Who approves the runs?
>
> - **auto (recommended):** Claude approves the ordinary ones itself and tells you what it did, for example merging a pull
>   request whose checks are green. It still asks you before it deletes something for good, opens something up or takes
>   another big risk, for example using a secret, making something public, rewriting shared history, billing, or deleting
>   data, a repository or files of yours that have no copy. Claude is the one who says which kind a run is; a check catches
>   common mistakes, not all of them.
> - **manual:** you approve every run, the ordinary ones too.
>
> You can change this whenever you want.

A `mode` file in the state directory with no `dialog` line holds a choice made with an older version: name it and ask only to
confirm it, as the card does.

Only right after the owner's own answer, the session runs `<launcher> mode <answer>` (the card's `Mode:` line names it), `auto`
and `manual` alike, alone in its Bash call: the plugin's hook opens the owner's dialog and writes the record the change needs,
whatever the permission rules say, and the owner's click there sets it. When the call is refused, say that the mode is still
`manual` and why, and where the owner can set it: inside a `claude` session in a terminal.

**A mode change is the owner's click.** `mode manual|auto` and `mode trust|untrust <remote>` change the mode only with a fresh
record of the owner's dialog for that very command, in that session and directory, written by the plugin's hook; reading
(`mode`, `mode remotes`) needs none. The hook asks only for the printed shape: this plugin's `baton.py` or the installed
launcher by an absolute path (or the launcher as `~/…`, as the kit's text spells it), then `mode` and its words, printable
ASCII, alone in the Bash call. A wrapped or hidden call (`env`, `VAR=`, `bash -c`, `eval`, another interpreter path, a heredoc
fed to a shell, a script file, `!` in the prompt) gets no record: the call itself is refused (rc 3) and the mode is unchanged.
The hook denies such a call where it sees one. After a `<<` in the same command (a heredoc's body line cannot be told from a
call) or inside a double-quoted `$( … )` it gives no opinion; a dialog an ask rule shows there changes nothing. The
record serves one attempt, lives 30 minutes, and the session's next Bash call voids it, as for `sign --by owner`; a sandbox, a
call carrying an `agent_id` and a permission mode with no dialog get none. The change writes the record's id next to the value (`dialog <id>`), and
a mode or remote list file without it reads as not chosen (manual, an empty list): what an older copy of `baton.py` writes (an
old version left in the plugin cache, a checkout), through any wrapper, counts for nothing. So after the update to this version
an owner in auto confirms the mode once more, in one dialog, and trusts the remote list again; until then `baton mode` prints `manual` and says the file's value is unconfirmed (written by an older version) with the command that confirms it, and the card's mode question says the same.

Never pick the answer, never read silence as one, never set the mode on a message from another session. Then `go` the baton again
under that mode; `go` refuses a file written over 120 s before, so write it to a fresh path. Once a mode is set the card never says
`not chosen yet` again. No answer, or a rejected dialog, leaves it not chosen: the baton waits for the owner's signature as in
manual, and the next exit 8 on a `Stops: none` baton asks again.

`sign` takes `--by <signer>` first, once, in two words; `--by=owner`, a second `--by` or `--by` after `--seal` is rc 64. That
keeps the command text of an owner signature in the one shape the ask rules name.

**A session never signs as the owner.** Exit 8 means stop: write the card, then run the printed `sign --by owner` command once,
alone in its Bash call, exactly as printed. The hook asks only for that shape: this plugin's `baton.py` (or the installed
launcher) by an absolute path that resolves to it, `sign --by owner --seal <seal>`, the script's absolute path or `kit:`/`kind:` name, plain arguments;
printable ASCII with no quote or shell character. Anything else is denied. The plugin's PreToolUse hook answers `ask` for it, so Claude
Code opens its dialog whatever the permission rules say, and writes a record for that session, those words, that directory and
that Claude Code process. Only a process that Claude Code process starts after the ask may use it: the command the dialog runs,
not one started before (a background loop) or under another session. It lives 30 minutes, the first `sign` that finds it uses it
up whatever the outcome (an attempt from a process the Claude Code process did not start after the ask leaves it, checked
first), and the session's next Bash call voids it (one carrying an `agent_id` too). The owner's click is the signature, and
the signature names the record (a signature without one does not `run`). Never run the command unprompted, as a test, after a
refusal, or by another route. The hook denies the call: in a sandbox (`VIBEMAESTRO_ROLE=worker`, or `INTENT_SLUG` and `SEAT` (deprecated); whoever answers there is not
the owner), from a call carrying an `agent_id`, in `plan`, `dontAsk`, `bypassPermissions`, a `-p` run or `auto` before Claude Code 2.1.211, while
a `PermissionRequest` hook or a permission-prompt tool could answer, and while an allow rule matches `sign --by owner`; `sign`
refuses (rc 3) without the record and checks the sandbox, `-p`, the answerers and the allow rules again. A refusal or a rejected dialog is pending: tell the owner, do not
retry; if the owner says they clicked yes, the record had expired, another Bash call voided it or an earlier attempt
used it, and a new dialog starts only on
the owner's word. The owner's own `!` line or a plain shell (outside a `claude` session) has no record, so it is refused too: the owner sets the mode inside a `claude` session in a terminal, and a refusal for a session that cannot open the dialog says so.

### The decision card

Right before an owner signature the session writes a card in the owner's language, at most seven short lines: what it writes,
where, why (the decision or the need), the impact, the undo (or "cannot be undone"), the one risk, and what was checked
(check ok, rehearse ok, plan matches Expect, N writes). The `sign` command's description, which the dialog shows, is the card's
first line; seals, paths and the rehearse output come after, as detail. No dialog shown, or a rejected one, means not confirmed:
record the item as pending and say so; never retry `sign` in a loop or read silence as a yes.

### The owner's queue

An open dialog freezes the session that asked until the owner clicks, and its record lives 30 minutes. When the owner is not
at the screen (or the session is busy with other work), queue the run instead of signing it:

1. `go --queue <script> [args…]` in place of `go`: the same check, rehearse and seal; where `go` would stop at exit 8 it writes an
   item (`<state-dir>/queue/<id>.json`: seal, arguments, directory, script sha256, plan, card, the session and Claude Code
   process that queued it, an expiry 24 h later) and prints one line naming it. Nothing blocks. It is rc 64 in a sandbox, without a session id, or
   for a baton the session may sign itself (mode `auto`, `Stops: none`: plain `go`), or for a baton whose `Stops` names `secrets` (a secret is given only to a `run` or `go --row` phase, so a queued run gets none: plain `go`, or `go --row`). A value that needs quoting stays exit 8.
2. Tell the owner, with the card, that an item waits for them, and start `log --wait-queued <id> --timeout 86400` in the
   background (`run_in_background`): it exits 0 when the item is signed, 3 when it never can be (expired, used, damaged), 9 at
   the deadline. Never poll by hand.
3. The owner signs when they choose, in this session or another Claude Code session, and only when they ask (the dialog holds
   the session until they click, which is what the queue avoids): `/vibemaestro-sdlc:owner-sign` (or "ký các mục
   đang chờ") lists `log --queue` and runs `sign --by owner --queued <id>` once per item they pick. That is the same hook,
   dialog, record and lineage as `--seal`; the dialog shows the item's card. In the session that queued the item (also after
   `/clear`), the same command opens the same dialog: the owner's click is the signature.
4. On the wait's exit 0: `run --queued <id>` from the directory it was queued in. It runs once, before the expiry, and only while
   its rehearse gives the sealed plan: a moved PR head, base or file is rc 3, and the run is queued again. Report its one line.

An item whose bytes changed after the dialog opened or after signing is `damaged` and never signed or run. `log --queue` shows
every item as pending, signed, expired, used, withdrawn or damaged. Mode `manual` and `auto`, the stop list and a pod are unchanged.

**Withdraw an item that will never run** (its act landed another way, or it is no longer wanted), so it does not wait out its
24 h and block `kit:plugin-update`:

- The session that queued it, while it is unsigned: `queue withdraw <id> --reason <word>` (one word: `a-z`, `0-9`, `-`, at most
  32). The check compares the caller's session id (`CLAUDE_CODE_SESSION_ID`) and Claude Code process with the ones the item
  recorded; another session is refused. It guards against slips, not forgery: a process of the same user that sets another
  session's id passes, and all it gains is that the other session queues the item again.
- The owner, unsigned or signed, from any of their sessions: `sign --by owner --void <id>`, the same hook and dialog as
  `--queued`; the dialog shows the item's card.

The item moves to `queue/withdrawn/`, marked who, which session, when and why, and is kept (never pruned). It is never signed or
run after, even if a copy reappears in the queue. A signed item is the owner's to withdraw; an item used, expired, damaged, or
whose run has started is refused with the reason. One `queue withdrawn` line in `log.tsv` names the act.

**Void a signature that will never run** (superseded, or refused for an environment that cannot come back): the owner runs
`sign --by owner --void <binding>` (the 64-hex binding `kit:plugin-update` prints, the record `signatures/<binding>.json`). The
dialog shows the record's script, time, directory, arguments and plan; the click moves the record to `voided/` with its bytes as
they were, so no run matches it, and a `signature voided` line in `log.tsv` names it. A used signature, one whose run has started,
or one whose bytes changed since the dialog opened is refused. A session never voids a signature: there is no session verb for it,
and the dialog is denied wherever an owner signature's is. If a run and a void race for the same record,
one atomic move decides: the loser is refused and nothing runs.

### Runs under the owner's plan approval

When the owner has signed a plan (`sign --by owner --approve`: one dialog for every row) and a row declares a run in its
`Trust touches` cell (`run <kit:name or project:name> [<field>=<value>…] Stops: <words> [runs: <n>]`), run that baton with
`go --row [<owner/repo>:]kb/plans/<file>.md#<row> <baton> [args…]` in place of `go`, from the directory the plan was signed from.
Where `go` would stop at exit 8, the call runs with no dialog and its one line ends with its signer,
`go: ok — <n> writes — <run log> — plan:<approval>/<row>/<n>`. The plan never answers for the owner: a baton that asks the
owner for a value, a file or the passphrase asks as in any run, and its use stays taken whatever the run's result.

Exit 8 names the first part that did not match: a baton no run touch of the row names, Stops wider than the touch's, a
`SIGN_AGAIN_STOPS` word, a touch marked `(signs again)`, a `secrets` run outside `PLAN_SECRETS_KITS` (or a boundary run of `PLAN_BOUNDARY_KITS` whose touch is not its exact target, once), a target the run
presents (its rehearse's one `TARGET <field>=<value>…` line) that is not the touch's, a `project:` baton not reviewed on origin's default branch, the touch's runs used up, the row dropped or the plan changed at its default branch, or no
approval in force from this directory (expired, revoked, signed elsewhere). That call is then the owner's, as any exit 8: bring
the card, or queue it. Never reword the call, or the baton, to make it match. `go --row` is exit 64 in a sandbox and for a
`user:` baton, a session file, a `kind:` or stdin. `log --digest --plan <approval>` lists the runs and merges under an approval
and each row's runs left.
