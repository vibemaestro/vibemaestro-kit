#!/usr/bin/env python3
"""baton: the BatonRun runner of vibemaestro-sdlc.

A privileged action (a write outside the session: GitHub, a cluster, a registry, the user's Claude Code config, a deletion) is one
baton script, checked, rehearsed, signed, run by the coordinating session itself, post-checked and logged. The script contract
(header, the write() gate, the phases, the verdict lines) is the template templates/baton-script.sh; the design and its limits are in
the reference files of the skill batonrun (`help <topic>`).

  baton.py new <name> [--dir D]                                    write D/<name>.sh from the template (never overwrites)
  baton.py new <name> --from <kind> [--dir D]                      the same from a ready kind: install-file, settings-merge,
                                                                   remote-exec, kubectl-exec (templates/baton-kinds/)
  baton.py check <script>                                          static checks of a baton script
  baton.py rehearse <script> [args...]                             check, then the rehearse phase; the plan against Expect
  baton.py sign --by W --seal S <script> [args...]               check, mode policy, rehearse, seal, then the signature record
  baton.py sign --by owner --approve <spec>                        the owner's signature of a plan, the same dialog: kit:merge-pr
                                                                   merges what a row declared, up to the row's PRs
  baton.py sign --by owner --void <binding or id>                  the owner retires a signature that never ran, or withdraws a
                                                                   queued item, the same dialog; its bytes are kept
  baton.py queue withdraw <id> --reason <word>                     the session that queued an unsigned item withdraws it
  baton.py run <script> [args...]                                  signed run: rehearse again, run, post-check, undo on failure;
                                                                   one line `run: ok — <n> writes — <run log>` when it holds
  baton.py go [--by coordinator-auto] [--reuse] <script> [args...] check, rehearse, seal, sign, run, post-check and log in one
                                                                   command, one line when it all holds; a baton the session
                                                                   may not sign stops after rehearse with the owner's decision
                                                                   card (exit 8)
  baton.py go --row <plan line> [--checkout <dir>] [--reuse] <baton> [args...]   the same for a kit: or project: baton (--checkout
                                                                   <dir>: read from there); a run touch of that row covers it
  baton.py go [--by coordinator-auto] - [args...]                 the same, the script read from stdin and stored under
                                                                   <state>/stdin first; not for a baton: Claude Code blocks a
                                                                   heredoc that holds the skeleton, so Write a file and go it
  baton.py list [<keyword>...]                                     one line per baton (kit:, kind:, project:, user:), at most 25;
                                                                   the one baton every keyword matches: its whole entry
  baton.py pack <script|project:N|user:N> <project|user>:<name>    keep a script that ran ok (file, keep record; user: prints an
                                                                   `owner:` line to relay), or move a kept one to the other place;
                                                                   in a sandbox a bare <name> is project:<name>, user: is refused
  baton.py pack --retire <project|user>:<name> <sha256>            unpin one sha; the file stays
  baton.py log [--tail N]                                          the last N lines of the log (default 20)
  baton.py log --last                                              the path of the newest run log (set before the script runs: a killed run is found here)
  baton.py log --grants                                            each approval: in force, expired, revoked or damaged, its
                                                                   rows and whether each merged (a plan grant or a charter left
                                                                   from before they were removed: not in force)
  baton.py log --grants --json                                     the same as one JSON document (schema 1), read from the same records
  baton.py log --digest [--since <N>h|<N>d|<UTC time>] [--plan <id>]  what was done since then (default 24h) not signed by the
                                                                   owner, grouped by approval with each row's PRs and runs used,
                                                                   then the owner's own signatures by kind; --plan: one approval
  baton.py grant revoke <id>                                       end an approval at once (no dialog: a narrowing)
  baton.py grant revoke --focus <P>                                does nothing: charters were removed (an older brain runs it
                                                                   when a focus closes); it leaves in the next release
  baton.py log --wait-names N1,N2,... [--timeout S] [--since T]   wait (S 1-580 s) until the latest run line since T (default:
                                                                   300 s before the wait) of each named script is ok
  baton.py help [<topic>]                                          this text, or one reference file of the batonrun skill:
                                                                   act, kinds, kits, modes, permissions, setup, limits
  baton.py mode [manual|auto]                                      print or set the approval mode
  baton.py mode remotes | mode trust|untrust <remote>             print or change the owner's remote list (a reviewed project:
                                                                   baton of a listed origin runs without a keep record)
  baton.py permissions --print                                     the user-settings block: permission rules, attribution off
  baton.py permissions --check [--settings F]...                   the rules in force against --print; writes nothing
  baton.py permissions --install-launcher [--force]                copy the launcher to <state>/bin/baton, the command the rules name
                                                                   (refused from a copy that is not the registry's sdlc, unless --force)

A script is a path (a session baton), kit:<name>, kind:<name>, or a kept baton: project:<name> (<project root>/.vibemaestro/
batons/<name>.sh) or user:<name> (the library $XDG_DATA_HOME/vibemaestro/batons/<name>.sh); any other prefix or a bare name is
refused. A kept baton runs only with bytes a keep record in <state>/kept pins (checked at every step), with no 120 s gate,
or, for project:, bytes that are the blob on origin's default branch when origin is on the owner's remote list.
A baton that declares `# Params:` takes key=value words, every one checked against its type before anything runs; the script
gets the values as $1… in the declared order (a file value as a read-only copy under <state>/inputs, bound by its sha256).
baton's own options come before the script path; everything after the path is the script's own arguments (`--` ends baton's
options). Every phase runs `bash` on a fresh copy of the hashed bytes, from the caller's directory, with the caller's environment
(without BASH_ENV, the other SHELL_HOOKS and P_*) plus BATON_PHASE, in a process group of its own, stdin closed. The run phase
and its undo also get BATON_PLAN, a file holding the signed plan, so a script can refuse an act when the world moved since, and
BATON_UNDO_ONLY, a file the script appends the path of a file to when it keeps it only for its undo (a backup): once the run
ends ok or its undo put the state back, baton removes each such path that is a regular file the run wrote in <state>/records;
when the state is unknown they stay, for the owner.

`go` is `rehearse`, `sign --by coordinator-auto` and `run` in turn; it stops at the first step that fails, with its exit code
and whole output, else prints one line, `go: ok — <n> writes — <run log>`.
`go` runs a session baton only from a file written in the last FRESH_SECONDS (120 s, by fstat on the bytes read): an older
file is rc 1, nothing run, unless `--reuse` says these very bytes are meant again. The same holds for the --spec file of
kit:gh-write and for an `input` value.
`go -` reads the script from stdin (at most STDIN_MAX bytes, not a terminal, not empty), writes it once to
<state>/stdin/<stamp>-<sha12>.sh (mode 0400) and runs that file exactly as `go <file>`. Claude Code denies a heredoc that holds the
baton skeleton (limits.md): a session writes the baton to a fresh path and runs `go <path>`. `--reuse -` is bad usage; a file
named `-` runs as `go ./-`. The newest STDIN_KEPT stored scripts are kept, and any younger than STDIN_KEEP_DAYS within the
newest STDIN_HARD.
`kind:<name>` runs a ready kind (templates/baton-kinds/<name>.sh, CALLABLE_KINDS). A failed post-check is read again after 1,
2, 4 and 8 s (BATON_POSTCHECK_WAITS may only shorten that).

A signature binds the script's sha256 (and a kept baton's place), its arguments (and file values' sha256), the directory, a
fingerprint of the variables that steer the tools (STEERING) and the plan; `sign` names the seal rehearse printed. `run` consumes
it, and its writes (DO lines) must be the signed plan. Mode `manual` (the default) accepts only `--by owner`; mode `auto` also
`--by coordinator-auto`, for `Stops: none` and no argument or Param value that names a Claude Code settings file or its
directory (settings_value), or for Stops a window of the owner covers: a W item of the brain the owner pinned for this session
with a scope, read at each signature and run (`brain windows --json`; window_cover; the record keeps `window`, the log names the
signer coordinator-auto@W<n>). This guards an honest but fallible session, not one that sets out to forge a record.
`go --queue` leaves a run that needs the owner in the queue instead of a dialog (never a `Stops: secrets` one: a secret is given
only to a `run` or `go --row` phase): the owner signs it later through the same dialog,
in the session that queued it or another Claude Code session (`sign --by owner --queued <id>`), and `run --queued
<id>` runs it once within 24 h while its plan is the sealed one; `log --queue` lists the items, `log --wait-queued <id>` waits.
An item that will never run is withdrawn, kept and marked (who, when, why) and never signed or run after: `queue withdraw <id>
--reason <word>` from the session that queued it (same session id or Claude Code process; an unsigned item only), or the owner's
`sign --by owner --void <id>` (unsigned or signed). The owner retires an unused signature with `sign --by owner --void <binding>`:
the record moves to `voided/`, so no run matches it. A used item or signature, or one whose run has started, is refused.
A plan approval is the owner's one signature of a plan: the session writes a spec (1 to 20 plans pinned by commit, an expiry at
most 30 days ahead; a spec that still lists `rows` signs those rows only) and runs `sign --by owner --approve <spec>`; the dialog
reads each plan at its commit through `gh api` with the intent and the spec its `Intent:` and `Spec:` line names, and shows their
sha256, the spec's acceptance criteria, every row with its touches, what signs again and what the owner types; the record (`kind:
approval`, v 2, under `grants/`) binds all of it, no code, to the project directory. It runs no step: kit:merge-pr's guard
(`touches`) reads it, and merges a PR whose body names a signed row when every trust-layer change is one of that row's touches, up
to the row's `PRs: <n>` (a `touches used` log line and a marker under `touches/` per use, whatever commit or approval names the
row), while the intent, the spec and the row's cells are as signed. A floor touch (what judges a later PR, a `.claude-plugin` path,
a baton narrowed off SIGN_AGAIN_STOPS, a run with one of them or a `secrets` run outside PLAN_SECRETS_KITS) and a touch marked
`(signs again)` are never covered: the dialog refuses a floor touch the plan does not mark, and the guard merges none of them.
`go --row [<owner/repo>:]kb/plans/<file>.md#<row> <baton> <args>` checks and rehearses as `go`; where `go` would exit 8 it runs
the baton when an approval in force signed from this project directory holds the row (of the one repository whose plan holds
it, when the line names none) with a run touch naming the baton, not marked and not the floor, the baton's Stops (its header's,
read at run time) within the touch's and holding no floor word, a project: baton reviewed on origin's default branch, origin the plan's repository (--checkout <dir>: the baton read from that checkout, the approval from here), a run left
of the touch's `runs: <n>`, and the plan as signed at its repository's default branch's tip. The match is signed in that process
only, plan:<approval>/<row>/<n> (n counts that baton's runs under the row), matched again right before the run phase, where use n
is taken (a marker under touches/ created with O_EXCL and a `touches used` line, keyed by the row and the baton, never the
commit) and the spent record is left in used/ as an owner-signed run's is, with `approval` (its id) in place of a dialog. A
user: baton, a session file, a kind: and a sandbox session are refused (exit 64); anything else that does not match exits 8,
naming the first part that did not.
State, outside every repository: $XDG_STATE_HOME/vibemaestro/baton (a relative XDG_STATE_HOME is ignored), else
~/.local/state/vibemaestro/baton: `mode`, `signatures/`, `used/`, `log.tsv`, `runs/` (the newest 200 run outputs are kept; `runs/LAST` names the newest, written before the script runs),
`stdin/` (the scripts `go -` read), `inputs/` (file values' copies: a call that never reaches its run phase removes its own,
the copies runs used are kept, the newest 200, until a call of the same bytes that never runs ends), `records/` (a script's run records and backups), `kept/` (keep records `pack` writes),
`queue/` (the owner's queue; `queue/used/` the items that ran; both removed 7 days after their expiry; `queue/withdrawn/` the
withdrawn items, kept), `voided/` (the signatures the owner voided, kept), `grants/` (the owner's
approvals and `<id>.revoked` files; a plan grant or a charter left from before they were removed stays there, never in force),
`touches/` (one marker per use a merge or a `go --row` run took of a plan row).

Exit codes:
  0   done
  1   the script fails check, or its rehearse fails (exit not 0, no verdict line, plan differs from Expect or the Targets);
      pack: the source fails check as a kept one
  2   environment: no bash, or the state directory cannot be written; pack: a lock held 30 s
  3   refused, nothing ran: no signature matches the script, its arguments, its directory, its environment and its plan (for
      sign: the seal shown), the mode does not allow the signer, the owner's window a run was signed under no longer covers it, `sign --by owner` has no record of the owner's dialog for
      that very call (the plugin's hook baton-guard.py writes it when it opens the dialog), or it stopped before the run phase
      (an interrupt or an error); the signature stays unused; a kept baton not pinned on this machine, a loose project root;
      pack: no ok run of these bytes here, the bytes kept under another name, another Stops; a queued item absent, unsigned,
      expired, used, damaged, withdrawn, or run elsewhere; log --wait-queued: never
      signable; queue withdraw: the item not pending, or queued by another session; sign --by owner --void: the signature or item
      used, in a run, absent, or changed since the dialog showed it;
      sign --by owner --approve: the approval (the spec, a plan's rows, the directory) changed since the dialog showed it
  4   the run or its post-check failed, and undo put the state back
  5   the state is unknown: undo failed too, or the run phase or a later one was interrupted or hit an error; pack interrupted
  6   new: the file already exists
  7   permissions --check: a rule is missing, stale or unsafe (each one is printed)
  8   go: the baton needs the owner's signature (a Stops item, or mode manual); nothing was signed, nothing ran; go --row: the
      same, and no approval covers it (the first part that did not match is named)
  9   log --wait-names: at the deadline a named script's latest run line since --since is not ok, or it has none (each is named);
      log --wait-queued: the item is not signed by the deadline
  10  permissions --check, or --install-launcher without --force: the registry no longer lists this installed copy and the
      launcher runs another (the session started before a plugin update); restart Claude Code; nothing written
  64  bad usage, a call that does not fit the Params, an unknown prefix or a bare name; pack: no place, a kit, kind or copy name;
      go --queue in a sandbox, with no session id, with --by, on a baton the session may sign itself, or on a Stops: secrets
      baton; --queued with a
      malformed id, another signer, or a word after the id; --void the same with an id or a binding; queue withdraw with a
      malformed id or reason; --approve with another signer, a relative path or a word after
      it, or a spec that breaks its rules (each named); --charter in any spelling (charters were removed);
      grant revoke with a malformed id or focus; go --grant and sign --by owner
      --grant (the grants were removed); go --row with a malformed plan line, with --by or --queue, in a sandbox, --checkout not right after the line, twice, not a directory or not for a project: baton, or for a user:
      baton, a session file, a kind: or stdin; log --digest --plan with a malformed id
  66  the script cannot be read: no such kept baton, no project root; retire: no record of the sha; grant revoke and log
      --digest --plan: no such approval

Python 3.8+, standard library only.
"""
import calendar
import errno
import fnmatch
import glob
import hashlib
import importlib.util
import json
import os
import posixpath
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.parse

WINDOWS = os.name == "nt"
if WINDOWS:                                             # no fcntl: msvcrt locks, as vibemaestro-brain's store
    import msvcrt
else:
    import fcntl
O_BINARY = getattr(os, "O_BINARY", 0)                   # Windows opens a file in text mode without it: CRLF written, Ctrl-Z ends a read

sys.dont_write_bytecode = True
THIS_FILE = __file__                                    # this copy's path as it was loaded: `B.THIS_FILE` to the code in baton_parts
sys.path.append(os.path.dirname(os.path.realpath(__file__)))      # under -I or loaded by path, its parts still import
from baton_parts import Handle  # noqa: E402                      (appended last: nothing in scripts/ shadows the standard library)
B = Handle(globals())                                   # this copy's own names: one that stays here is read as `B.<name>` by the code that moves

from baton_parts.domain.constants import (  # noqa: E402,F401
    OK, BAD_SCRIPT, ENV, REFUSED, UNDONE, UNKNOWN, EXISTS, PERMS, OWNER, USAGE, NOINPUT, WAIT_UNMET, OTHER_SDLC)

HEADER_FIELDS = ("Purpose", "Targets", "Blast", "Undo", "Pre", "Stops", "Each", "Expect")
STOP_WORDS = ("irreversible-delete", "secrets", "security-boundary", "cluster-lane", "history-rewrite", "money-org", "publish",
              "no-way-back", "owner-acts", "recoverable-delete")
from baton_parts.domain.constants import SIGNERS, MODES, PHASES, RUNS_KEPT, POSTCHECK_WAITS, NAME_RE  # noqa: E402,F401
PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(PLUGIN_ROOT, "templates", "baton-script.sh")
LAUNCHER = os.path.join(PLUGIN_ROOT, "scripts", "baton-launcher.py")
# `help <topic>`: the reference files of the batonrun skill, read when a baton needs that topic
HELP_DIR = os.path.join(PLUGIN_ROOT, "skills", "batonrun")
from baton_parts.domain.constants import HELP_TOPICS, WAIT_MAX, WAIT_LOOKBACK, WAIT_POLL  # noqa: E402,F401
# `new <name> --from <kind>`: a ready template of a kind the baton log repeats, templates/baton-kinds/<kind>.sh
KINDS_DIR = os.path.join(PLUGIN_ROOT, "templates", "baton-kinds")
from baton_parts.domain.constants import KIND_RE, CALLABLE_KINDS, DEPRECATED_KINDS  # noqa: E402,F401
KINDS_REAL = os.path.realpath(KINDS_DIR)
from baton_parts.domain.constants import (  # noqa: E402,F401
    FRESH_SECONDS, FUTURE_SLACK, STDIN_MAX, STDIN_KEPT, STDIN_KEEP_DAYS, STDIN_HARD, KIT_INPUTS, KIND_INPUTS, KIT_RE)
KIT_ROOT = os.path.realpath(os.path.join(PLUGIN_ROOT, "batons"))
# Kept batons and parameters. `project:<name>` is <project root>/.vibemaestro/batons/<name>.sh, `user:<name>` the user library's
# <name>.sh; a call always names its place (no lookup across places), and a kept baton runs only with bytes a keep record in the
# state directory pins (kept/<place key>/<name>/<seq>.json; `baton pack` writes them). `# Params:` declares a baton's values: a
# call passes them as key=value, checked against a closed vocabulary of types before anything runs; the script gets them as
# positional arguments in the declared order and reads them once, into P_<KEY>; a file value is a read-only copy under
# <state>/inputs, bound by its sha256. `# Usage:` documents the flags of a kit or kind, which keep their own interface.
OPTIONAL_FIELDS = ("Params", "Usage")
from baton_parts.domain.constants import (  # noqa: E402,F401
    PLACES, PREFIX_WORD, KEPT_NAME_MAX, KEPT_MAX, HEADER_READ, PARAM_KEY, PARAM_TYPES, SECRET_KEY, TOKEN_START)
SECRET_CONTENT = [(k, re.compile(rx)) for k, rx in (
    ("private-key", rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY|PuTTY-User-Key-File-[0-9]+:"),
    # YAML plain, quoted, block or on the next line, or JSON with the key quoted
    ("cluster-client-key", rb"client-key-data[\"']?\s*:\s*(?:[|>][-+]?\s*)?[\"']?([A-Za-z0-9+/]{16,})"),
    ("github-token", TOKEN_START + rb"(?:gh[pousr]_([A-Za-z0-9]{30,})|github" rb"_pat_([A-Za-z0-9_]{40,}))"),
    ("gitlab-token", TOKEN_START + rb"glpat-([A-Za-z0-9_\-]{20,})"),
    # a bare sk- needs a run of 20 without a hyphen, so a branch name (sk-1234-fix-login-…) is not one
    ("api-key-sk", TOKEN_START + rb"(?:sk-(?:ant|proj)-([A-Za-z0-9_\-]{20,})|sk-([A-Za-z0-9_\-]*[A-Za-z0-9_]{20})|[rs]k_live_([A-Za-z0-9]{20,}))"),
    ("slack-token", TOKEN_START + rb"xox[abpr]-([A-Za-z0-9-]{10,})"),
    ("aws-access-key", TOKEN_START + rb"(?:(?:AKIA|ASIA)([0-9A-Z]{16})(?![0-9A-Z])|"
     rb"(?i:aws_secret_access_key|aws_session_token|secretaccesskey|sessiontoken)(?:\\?[\"'])?(?:[ \t]*[:=][ \t]*|[ \t]+)"
     rb"(?:\\?[\"'])?(?=[A-Za-z+/=]{0,64}[0-9])([A-Za-z0-9+/=]{20,}))"),
    ("google-api-key", TOKEN_START + rb"AIza([0-9A-Za-z_\-]{35})"),
    ("npm-token", TOKEN_START + rb"npm_([A-Za-z0-9]{36})(?![A-Za-z0-9])"),
    ("vault-token", TOKEN_START + rb"hv[sbr]\.([A-Za-z0-9_\-]{20,})"),
    ("age-secret-key", rb"AGE-SECRET-KEY-1([A-Z0-9]{20,})"),
    ("jwt", TOKEN_START + rb"eyJ([A-Za-z0-9_\-]{10,})\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}"),
)]
from baton_parts.domain.constants import (  # noqa: E402,F401
    PARAMS_LINE_MAX, PARAMS_KEYS_MAX, VALUES_MAX, FILE_MAX, INPUTS_KEPT, BASENAME_MAX, LEAD_REFUSED, WORD_RE, PATH_CHARS,
    REF_CHARS, REF_SHADOWS, URL_RE, DNS_LABEL, TARGET_TYPES, PLACEHOLDER, TARGET_SEP, LIST_LINES, LIST_WIDTH, ENTRY_MAX, CUT,
    SDLC, REGISTRY_VERSION, MAX_REGISTRY, MAX_MANIFEST, INSTALL_DIR, TRUSTED_GATE, TRUSTED_RUN, PLUGIN_SCRIPT_RUN,
    PLUGIN_SCRIPTS_REFUSED, SHELL_HOOKS, STEERING, LOG_FIELDS, TOLERATED, PHASE_LINE, PLAN_COUNT, GIT_OPT, GIT, GIT_ELSEWHERE,
    ZERO_OID, BR_FLAGS, REFS_NS, REFS_PATH, RM_WORD, BRANCH_DELETE_LABELS, BRANCH_KIT_HINT, SETTINGS_DIR, SETTINGS_FILE,
    SETTINGS_PATH, SHELL_PIECE, SETTINGS_WORD, WORD_END, FILE_CMD, CODE_WRITE, SETTINGS_HELD_LABEL, SETTINGS_HELD_HINT,
    STOP_HINTS, DRY_RUN, METHOD, PRIVILEGED)
from baton_parts.domain.shell import is_dry  # noqa: E402,F401
from baton_parts.app.interrupt import Interrupted, _on_term, RUN, sigmask  # noqa: E402,F401


class Stop(Exception):
    """A refusal: its message is built by the print layer (shown), so a value in it cannot forge a line."""
    def __init__(self, rc, fmt, *args):
        self.text = shown(fmt, *args)
        Exception.__init__(self, self.text)
        self.rc = rc


class Unread(Stop):
    """A running parent process that cannot be read (Windows: baton_parts/app/winproc.py): refused, never a weaker binding."""
    def __init__(self, why):
        Stop.__init__(self, REFUSED, "a parent process cannot be read (%s), so no process can be bound to the owner's dialog", why)


from baton_parts.app.printing import sha256, iso_at, now_iso  # noqa: E402,F401


# ── the print layer: every line baton prints is a constant format and escaped values ──────────────────────────────
from baton_parts.app.printing import Safe, shown, shown_join, say  # noqa: E402,F401


# ── the script ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
from baton_parts.app.script import Kit, KIT_ALIASES, OLD_NAMES_SAID, kit_path  # noqa: E402,F401


def kit_file(arg, name):
    """The Kit of the kit name `name` (kit_path's rules, `arg` as typed for the messages)."""
    root = KIT_ROOT
    path = os.path.join(root, name + ".sh")
    found, refused, why = dependent_kits("kit:" + name, name)
    if os.path.lexists(path):
        if found:
            new = [old for old, n in KIT_ALIASES.items() if n == name]
            raise Stop(USAGE, "%s: both %s and %s ship batons/%s.sh; a kit name must be unique, so neither runs%s", arg, SDLC,
                       " and ".join(k.pid for k in found), name,
                       " (%s's kit:%s is the new name of kit:%s)" % (SDLC, name, new[0]) if new else "")
        if os.path.dirname(os.path.realpath(path)) != root:
            raise Stop(USAGE, "%s: %s leads outside %s", arg, path, root)
        return Kit(path, root, plugin_real(), None)
    if len(found) > 1:
        raise Stop(USAGE, "%s: %s both ship batons/%s.sh; a kit name must be unique, so none runs", arg,
                   " and ".join(k.pid for k in found), name)
    if found:
        return found[0]
    if refused:
        raise Stop(USAGE, "%s", shown_join("\n", refused))
    raise Stop(NOINPUT, "%s: no such kit baton in %s%s", arg, root, why or " nor in batons/ of a plugin that depends on " + SDLC)


def read_capped(path, cap, nofollow=True):
    """(bytes, stat) of a regular file of at most `cap` bytes, opened without blocking and, with `nofollow`, never through a
    symlink; ValueError or OSError."""
    fd = os.open(path, os.O_RDONLY | (getattr(os, "O_NOFOLLOW", 0) if nofollow else 0) | getattr(os, "O_NONBLOCK", 0)
                 | getattr(os, "O_NOCTTY", 0) | O_BINARY)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError("is not a regular file")
        chunks, size = [], 0
        while size <= cap:
            b = os.read(fd, cap + 1 - size)
            if not b:
                break
            chunks.append(b)
            size += len(b)
        if size > cap:
            raise ValueError("is larger than %d bytes" % cap)
        return b"".join(chunks), st
    finally:
        os.close(fd)


from baton_parts.app.script import (  # noqa: E402,F401
    read_small, installed_sdlc, usable_path, latest_entry, depends_on_sdlc, dependent_kits)


def kind_path(arg):
    """The file of the callable kind `kind:<name>`: <plugin>/templates/baton-kinds/<name>.sh, for a name in CALLABLE_KINDS only."""
    name = arg[len("kind:"):]
    if name not in CALLABLE_KINDS:
        raise Stop(USAGE, "%s: no such callable kind; the callable kinds are %s (`new --from` writes any kind)", arg,
                   ", ".join(CALLABLE_KINDS))
    path = os.path.join(KINDS_REAL, name + ".sh")
    if not os.path.lexists(path):
        raise Stop(NOINPUT, "%s: no such kind in %s", arg, KINDS_REAL)
    if os.path.dirname(os.path.realpath(path)) != KINDS_REAL:
        raise Stop(USAGE, "%s: %s leads outside %s", arg, path, KINDS_REAL)
    return path


# ── kept batons: places, the pin, parameters ───────────────────────────────────────────────────────────────────────────────────
from baton_parts.app.printing import esc, quoted  # noqa: E402,F401
from baton_parts.app.script import (  # noqa: E402,F401
    place_of, places_holding, GIT_TOP, git_top, project_root, library_dir, loose_dir, Kept, kept_records, is_keep, is_retire,
    pin_state, kept_who, NEVER_RAN, kept_label, drop_userinfo, git_env, top_of, origin_blobs, blob_id, origin_note,
    _REMOTE_HOST, _REMOTE_SEG, remote_canon, plain_remote, remotes_path, PROOF_LINE, proven, read_remotes, reviewed_on)
from baton_parts.app.bound_values import (  # noqa: E402,F401
    parse_params, under_base_problem, path_problem, ref_problem, url_problem, value_problem, in_state, read_value_file,
    secret_problem, SECRET_SEEN, SETTINGS_FILE_NAME, SETTINGS_NAMES, GLOB_CHARS, VAR_DEFAULT, CONFIG_DIRS, SETTINGS_IDS,
    config_dirs, settings_dir, settings_kind, settings_ids, value_paths, settings_value, bind_call, input_copy, HELD_COPIES)


def hold_copy(final):
    """True once this process holds a shared lock on the copy directory at `final` (opened without following a link), the one
    still at that path; False when it was removed or replaced while the lock was taken."""
    if HELD_COPIES.get(final) is not None:
        return True
    try:
        fd = os.open(final, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return False                                    # not a directory of its own: copy_problem names it
    try:
        fcntl.flock(fd, fcntl.LOCK_SH)
        if os.path.samestat(os.fstat(fd), os.lstat(final)):
            HELD_COPIES[final] = fd
            return True
    except OSError:
        pass
    os.close(fd)
    return False


from baton_parts.app.bound_values import release_copy  # noqa: E402,F401


def remove_if_free(path):
    """Remove a copy directory (or a link where one should be) when no baton process holds it: the exclusive lock, taken at
    once, is held while it goes. A directory that cannot be opened cannot be held either, so it goes too. True when it went."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0))
    except OSError as e:
        if e.errno == errno.ENOENT:
            return True
        if e.errno not in (errno.ELOOP, errno.ENOTDIR, errno.EACCES, errno.EPERM):
            return False                                # out of descriptors or memory: nothing known, nothing removed
        remove_tree(path)                               # a link, a file, a directory of mode 0: never held
        return not os.path.lexists(path)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not os.path.samestat(os.fstat(fd), os.lstat(path)):
            return False
        remove_tree(path)
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


from baton_parts.app.bound_values import drop_copies  # noqa: E402,F401


def make_copy(top, final, base, data):
    tmp = tempfile.mkdtemp(prefix=".tmp-", dir=top)
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(os.path.join(tmp, base), flags, 0o400)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(os.path.join(tmp, base), 0o400)
        os.chmod(tmp, 0o500)
        try:
            os.rename(tmp, final)                       # an existing copy stays: the caller checks it
        except OSError:
            pass
    finally:
        if os.path.lexists(tmp):
            remove_tree(tmp)


def copy_problem(final, base, sha):
    """Why the copy at final/base is not the bytes of sha256 `sha` in a 0500 directory and a 0400 regular file of this user,
    or None. The directory is opened without following a link, and the file through it."""
    try:
        dfd = os.open(final, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0))
    except OSError as e:
        return "is not a directory of its own (%s)" % (e.strerror or e)
    try:
        st = os.fstat(dfd)
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o500:
            return "is in a directory that is not yours with mode 500"
        try:
            fd = os.open(base, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0), dir_fd=dfd)
        except OSError as e:
            return "cannot be opened (%s)" % (e.strerror or e)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o400:
                return "is not a regular file of yours with mode 400"
            chunks = []
            while True:
                b = os.read(fd, 1 << 16)
                if not b:
                    break
                chunks.append(b)
        finally:
            os.close(fd)
        got = sha256(b"".join(chunks))
        return None if got == sha else "holds sha256 %s" % got
    finally:
        os.close(dfd)


from baton_parts.app.bound_values import (  # noqa: E402,F401
    remove_tree, prune_inputs, input_staleness, target_looking, target_patterns, targets_table)


class Script:
    def __init__(self, path, pin=True, data=None):
        """pin: a project: or user: baton must be pinned on this machine (every step that runs it); check reads it unpinned.
        data: the bytes of a project: or user: baton not read from its file (pack checks a source as its target place would)."""
        self.word, self.place = path, place_of(path)
        self.kit = self.place == "kit"
        self.kind = path[len("kind:"):] if path.startswith("kind:") else None
        self.from_kit = kit_path(path) if self.kit else None
        self.kept = Kept(path) if self.place in ("project", "user") else None
        if self.kit:
            path = self.from_kit.path
        elif self.kind is not None:
            path = B.kind_path(path)
        elif self.kept is not None:
            path = self.kept.path
        self.path = path
        if self.kept is not None and data is not None:
            self.data, self.mtime, pin = data, None, False
        elif self.kept is not None:
            self.data, self.mtime = self.kept.read()
        else:
            try:
                with open(path, "rb") as f:
                    self.data = f.read()
                    self.mtime = os.fstat(f.fileno()).st_mtime    # of the bytes read, whatever the path is a link to
            except OSError as e:
                raise B.Stop(NOINPUT, "cannot read %s: %s", path, e.strerror or e)
        if self.kind is not None:
            self.data = self.data.replace(b"__NAME__", self.kind.encode("ascii"))
        self.real = os.path.realpath(path)
        self.name = os.path.basename(self.real)
        self.sha = sha256(self.data)
        self.text = self.data.decode("utf-8", "replace")
        self.plugin_scripts = {} if self.kit else B.plugin_scripts(self.text)
        self.tree_sha = scripts_tree_sha() if self.plugin_scripts else None
        if self.kit:
            self.bind_sha = sha256(self.sha + "\0kit:" + self.from_kit.batons)
        elif self.kind is not None:
            self.bind_sha = sha256(self.sha + "\0kind:" + B.KINDS_REAL)
        elif self.kept is not None:                     # its bytes, its prefix and its place: the same bytes elsewhere sign apart
            tree = "\0plugin:%s\0%s" % (B.plugin_real(), self.tree_sha) if self.plugin_scripts else ""
            self.bind_sha = sha256(self.sha + "\0%s:" % self.place + self.real + tree)
        elif self.plugin_scripts:
            self.bind_sha = sha256(self.sha + "\0plugin:" + B.plugin_real() + "\0" + self.tree_sha)
        else:
            self.bind_sha = self.sha
        self.fields, self.header_end, self.header_problems = B.parse_header(self.text.split("\n"))
        self.params, self.params_problems = parse_params(self.field("Params")) if "Params" in self.fields else (None, [])
        self.argv = self.inputs = self.values = self.value_stop = None
        self.param_lines = []
        if self.kept is not None and not self.kept.pin(self.sha) and pin and (self.kept.retired or not self.kept.reviewed(self.data)):
            raise B.Stop(REFUSED, "%s", self.kept.refusal())

    def baton_id(self):
        """The `baton` field of log.tsv: <prefix>:<name>@<sha256>, or scratch@<sha256> for a script given by its path."""
        if self.kit or self.kind is not None or self.kept is not None:
            name = (self.kept.name if self.kept is not None else self.kind if self.kind is not None
                    else os.path.basename(self.from_kit.path)[:-len(".sh")])
            return "%s:%s@%s" % (self.place, name, self.sha)
        return "scratch@%s" % self.sha

    def label(self):
        """The kept baton's label (`not reviewed, kept by …`), or "" for any other."""
        return self.kept.label() if self.kept is not None else ""

    def field(self, key):
        return self.fields.get(key, (0, ""))[1]

    def expect(self):
        return [v for _n, v in self.fields["Expect"]]

    def stops(self):
        """(declared categories, unknown words). `none` alone declares nothing."""
        words = [w.strip() for w in self.field("Stops").split(",") if w.strip()]
        if words == ["none"]:
            return [], []
        return [w for w in words if w in B.STOP_WORDS], [w for w in words if w not in B.STOP_WORDS]

    def value_why(self):
        """The one line of a bound value that names a Claude Code settings file (bind_call), or None: also None when Stops
        already declares security-boundary, so such a baton reads as before."""
        if self.value_stop is None or "security-boundary" in self.stops()[0]:
            return None
        label, v, kind, p = self.value_stop
        what = ("names a file with other hard links, which may be a Claude Code settings file" if kind == "linked"
                else "names a Claude Code settings %s" % kind)
        return ("%s %s %s%s: the call is security-boundary whatever Stops: says; only the owner signs it"
                % (label, quoted(v), what, "" if p == v else " (%s)" % esc(p)))

    def call_stops(self):
        """The call's stop categories: the declared ones, plus security-boundary for a value_why."""
        return self.stops()[0] + (["security-boundary"] if self.value_why() else [])


def plugin_real():
    return os.path.realpath(PLUGIN_ROOT)


from baton_parts.app.bound_values import plugin_runs, plugin_name_count  # noqa: E402,F401


def plugin_scripts(text):
    """{file: sha256 of its bytes, or None when baton may not run it} for the plugin scripts the write() calls run."""
    return dict((name, plugin_script_sha(name)) for name in sorted(set(plugin_runs(text))))


from baton_parts.app.bound_values import (  # noqa: E402,F401
    plugin_script_sha, same_file, scripts_links, scripts_tree_sha, plugin_script_problems)


HEADER_LINE = re.compile(r"^#\s*([A-Z][A-Za-z]*):\s*(.*?)\s*$")


def parse_header(lines):
    """The leading comment block: ({field: (line, value)}, with Expect a list; index of the first body line; problems)."""
    fields, problems = {"Expect": []}, []
    end = len(lines)
    for i, line in enumerate(lines):
        s = line.strip()
        if i == 0 and s.startswith("#!"):
            continue
        if not s:
            continue
        if not s.startswith("#"):
            end = i
            break
        m = HEADER_LINE.match(s)
        if not m or m.group(1) not in HEADER_FIELDS + OPTIONAL_FIELDS:
            continue
        key, val = m.group(1), m.group(2)
        if key == "Expect":
            fields["Expect"].append((i + 1, val))
        elif key in fields:
            problems.append((i + 1, "header field %s is given twice" % key))
        else:
            fields[key] = (i + 1, val)
    return fields, end, problems


# ── a rough shell reader: logical lines with comments and heredoc bodies dropped ───────────────────────────────────────────────
from baton_parts.domain.shell import (  # noqa: E402,F401
    ANSI_C, ansi_c, assignment_subscript, balanced_end, heredoc_word, logical_lines, STATEMENT_SPLIT, LEADING, statements,
    WRAPPERS)
from baton_parts.app.shell_commands import command_word  # noqa: E402,F401


def unguarded_pipes(masked):
    """The tolerated commands of this line that sit in a pipeline whose failure stops a `set -e` script."""
    s, prev = masked, None
    while prev != s:                                    # `{ cmd || true; }` and `( cmd || … )` are guarded groups
        prev = s
        s = re.sub(r"\{\s*[^{};]*\|\|\s*(?:true|:)\s*;?\s*\}", " GUARDED ", s)    # one statement, `cmd || true`
        s = re.sub(r"(?<!\$)\((?!\()\s*[^();]*\|\|\s*(?:true|:)\s*\)", " GUARDED ", s)
    hits = []
    for stmt in statements(s):
        if re.match(r"\s*(?:if|elif|while|until)\b|\s*!", stmt):
            continue                                    # a condition: set -e does not apply
        last = re.split(r"&&|\|\|", stmt)[-1]          # only the last pipeline of an and-or list stops the script
        segs = re.split(r"(?<!\|)\|(?!\|)", last)
        if len(segs) < 2:
            continue
        hits += [w for w in (command_word(g) for g in segs) if w in TOLERATED]
    return hits


from baton_parts.domain.shell import (  # noqa: E402,F401
    LOCAL_RUN, SEPARATORS, BLOCK_LEAD, BLOCK_OPENERS, BLOCK_END, FUNC_HEAD, HEAD, WRAPPER_ARGS, word_end, command_text,
    set_changes, span_after, gate_body, branch_bodies, function_spans, write_target)
from baton_parts.app.shell_commands import (  # noqa: E402,F401
    command_start, simple_commands, gh_state_in_subshell, sources_file, unwrapped_writes)


# ── parameter checks: a value reaches the script through its values block and quoted expansions only ───────────────────────────
from baton_parts.domain.param_checks import (  # noqa: E402,F401
    IDENT, REF_NAME, SHELLS, DATA_OPTS, shell_refs, shell_dollar, cmd_words)


# ── a segment derived from a value ────────────────────────────────────────────────────────────────────────────────────────────
# A value never starts with - + : @ = ~ % (LEAD_REFUSED, every type), and a path's last segment never starts with - + @; a middle
# segment may (Claude Code's scratchpad holds `-home-…`). dirname and a suffix trim (${d%/*}, ${q%%=*}) keep the first
# character (or give . or / or nothing), so they are safe only because of LEAD_REFUSED; basename, a prefix trim, a substring
# or a replacement can hand a middle segment to a command:
# dest=/tmp/w/--force/x gives --force through `basename "$(dirname "$P_DEST")"`. A lint, not a proof: a value passed to a
# function and trimmed as $1, and text tools (cut, sed, awk, IFS=/ read), are not followed.
# ${v:-x} ${v:=x} ${v:?x} ${v:+x} (and without the colon): the value whole or another word; ${v%…} ${v%%…}: its first character
from baton_parts.domain.param_checks import (  # noqa: E402,F401
    SEGMENT_SAFE_OPS, assigned_values, split_substs, SEGMENT_CMD, carriers_of, reads_any, subst_end, basename_exempt)
from baton_parts.app.value_checks import basename_many, segment_problems, param_problems  # noqa: E402,F401
from baton_parts.app.phases import interface_problems  # noqa: E402,F401


# ── check ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def check_script(s):
    """[(line, problem)] of a baton script; empty when it passes."""
    probs = list(s.header_problems)
    for key in B.HEADER_FIELDS:
        if key == "Expect":
            each = s.fields.get("Each")
            if each and s.fields["Expect"]:
                probs.append((each[0], "header: Each and Expect lines together; a baton uses one of the two"))
            elif not each and not s.fields["Expect"]:
                probs.append((0, "header: no Expect line (one per planned write)"))
            probs += [(n, "header: empty Expect") for n, v in s.fields["Expect"] if not v]
        elif key == "Each":
            if key in s.fields:
                n, v = s.fields[key]
                if not s.kit:
                    probs.append((n, "header: Each is for kit batons shipped in the plugin (kit:<name>) only; use one Expect "
                                     "line per planned write"))
                if not v or v[0] in "*?[":
                    probs.append((n, "header: Each must start with a literal character (not *, ? or [)"))
        elif key not in s.fields:
            probs.append((0, "header: no %s field" % key))
        elif not s.fields[key][1]:
            probs.append((s.fields[key][0], "header: empty %s" % key))
    stops, unknown = s.stops()
    if unknown:
        probs.append((s.fields.get("Stops", (0,))[0], "header: Stops holds %s; use `none` or a comma list of: %s"
                      % (", ".join(unknown), ", ".join(B.STOP_WORDS))))
    if "recoverable-delete" in stops and not s.kit:
        probs.append((s.fields["Stops"][0], "header: Stops recoverable-delete is for kit batons shipped in a plugin (kit:<name>) "
                                            "only: their reviewed code keeps what they delete; a delete this baton cannot "
                                            "put back is irreversible-delete"))
    if not s.kit:                       # the only copy of what a recoverable delete removed: a baton that names it may end that
        for n, line in enumerate(s.text.split("\n"), 1):              # recovery, so only a kit names it (as text: a heuristic)
            if not line.lstrip().startswith("#") and re.search(r"\bbaton/bundles\b", line):
                probs.append((n, "names the baton state directory's bundles/, which holds the only copy of what a recoverable "
                                 "delete removed: only a kit: baton (Stops recoverable-delete) touches it"))
                break
    probs += interface_problems(s)

    heredoc_bodies = []
    entries = logical_lines(s.text, heredoc_bodies)
    if b"\0" in s.data:                                 # bash drops a NUL byte: check would not read what bash runs
        probs.append((0, "a NUL byte in the script: bash drops it, so check cannot read what bash runs"))
    flags = set()
    for _n, code, _m in entries:                        # in order: a later `set +e` turns errexit off again
        on, off = set_changes(code)
        flags = (flags | on) - off
    if not {"e", "u", "pipefail"} <= flags:
        probs.append((0, "no `set -euo pipefail` in force (a later `set +e`, `+u` or `+o pipefail` turns it off)"))

    defs = {}
    for k, (n, code, _m) in enumerate(entries):
        m = re.match(r"^\s*(?:function\s+)?(write|postcheck|undo)\s*\(\s*\)", code)
        if m:
            defs.setdefault(m.group(1), []).append(k)
    if len(defs.get("write", [])) != 1:
        probs.append((0, "the write() gate must be defined exactly once (found %d)" % len(defs.get("write", []))))

    phase_reads = [n for n, code, _m in entries if "BATON_PHASE" in code]
    if not any(PHASE_LINE.match(code) for _n, code, _m in entries):
        probs.append((0, "the phase is not read as `PHASE=${BATON_PHASE:-rehearse}` (a plain bash run must rehearse)"))
    probs += [(n, "BATON_PHASE read again: the phase is read once, into PHASE") for n in phase_reads[1:]]

    disp = [k for k, (_n, code, _m) in enumerate(entries) if re.search(r"\bcase\s+\"?\$\{?PHASE\}?\"?\s+in\b", code)]
    gate = set()                                        # the body of write()
    for k in defs.get("write", [])[:1]:
        one_line = entries[k][1].rstrip().endswith("}")
        gate = set(range(k, (k if one_line else span_after(entries, k, lambda c: c.strip() == "}")) + 1))
    inside = set(gate)
    labels, dtext = {}, ""
    if not disp:
        probs.append((0, "no final dispatch `case \"$PHASE\" in` (so no rehearse path)"))
    else:
        k0 = disp[-1]
        k1 = span_after(entries, k0, lambda c: re.match(r"^\s*esac\b", c) is not None)
        inside.update(range(k0, k1 + 1))
        for _n, code, _m in entries[k0 + 1:k1]:
            dtext += code + "\n"
            m = re.match(r"^\s*\(?\s*([\w*|\s-]+?)\s*\)", code)
            if m:
                for lab in m.group(1).split("|"):
                    labels.setdefault(lab.strip(), True)
    for k, (n, code, _m) in enumerate(entries):
        if k not in inside and not PHASE_LINE.match(code) and re.search(r"\$\{?PHASE\b", code):
            probs.append((n, "the phase is looked at outside write() and the final dispatch (fidelity: rehearse and run take one path)"))
    for k, (n, code, _m) in enumerate(entries):
        if k not in gate and re.search(r"\b(?:echo|printf)\b[^\n]*?[\"']PLAN\s", code):
            probs.append((n, "a PLAN line printed outside write(): the plan comes from write() only"))
    if disp:
        bodies = branch_bodies(dtext)
        if "rehearse" in bodies and "run" in bodies and bodies["rehearse"] != bodies["run"]:
            probs.append((0, "the rehearse) and run) branches differ: both run the same act, only the verdict line differs"))
        for lab, stmts in sorted(bodies.items()):
            if any(re.search(r"\|\||&&", st) or re.match(r"^(?:if|!)\s", st) for st in stmts):
                probs.append((0, "the %s) branch masks a failure (`||`, `&&`, `if` or `!`): a failed write must stop it" % lab))
    try:
        with open(B.TEMPLATE, encoding="utf-8") as f:
            want = gate_body(f.read())
    except OSError:
        want = None
    if defs.get("write") and want is not None and gate_body(s.text) != want:
        probs.append((0, "write() differs from the template's gate: copy it unchanged from `baton.py new`"))
    probs += unwrapped_writes(entries, TRUSTED_RUN, True) if s.kit else unwrapped_writes(entries, PLUGIN_SCRIPT_RUN, False)
    probs += plugin_script_problems(s)
    for ph in PHASES:
        what = {"rehearse": "rehearse path", "run": "run path", "postcheck": "post-check", "undo": "undo"}[ph]
        if disp and ph not in labels:
            probs.append((0, "no %s: the final dispatch has no `%s)` branch" % (what, ph)))
        if disp and ("VERDICT %s ok" % ph) not in dtext:
            probs.append((0, "no %s verdict: the dispatch never prints `VERDICT %s ok`" % (what, ph)))
        if ph in ("postcheck", "undo") and not defs.get(ph):
            probs.append((0, "no %s() function" % ph))

    for n in sorted(set(gh_state_in_subshell(entries))):
        probs.append((n, "`gh_state` in `$(…)`, backticks, a pipe, a subshell or the background: its answer and its exit "
                      "stay there; call it as a statement, then test $GH_STATE"))
    probs += param_problems(s, entries, heredoc_bodies)
    probs += [(ln - 1, "a here-document that no line closes: everything after it would be its body, never read as code")
              for ln, _lines, closed in heredoc_bodies if closed is False]
    probs += [(ln, "a here-document whose delimiter the reader cannot decide (a line continuation, or a quote or group left "
                   "open in it): write the word on one line, plainly quoted") for ln, _lines, closed in heredoc_bodies if closed is None]
    for n, _code, masked in entries:
        for w in B.unguarded_pipes(masked):
            probs.append((n, "`%s` in a pipeline under pipefail: its normal non-zero exit stops the script; wrap it "
                             "`{ %s … || true; }`" % (w, w)))
        if sources_file(masked):
            probs.append((n, "`source`/`.` of another file: the signature covers this file only"))

    declared, _u = s.stops()
    body = s.text.split("\n")
    joined, n0 = "", 0
    for i in range(s.header_end, len(body) + 1):
        line = body[i] if i < len(body) else ""
        if not joined:
            n0 = i + 1
        if line.lstrip().startswith("#") and not joined:
            continue
        if line.endswith("\\") and i < len(body):
            joined += line[:-1] + " "
            continue
        joined += line
        for cat, label, rx in STOP_HINTS:
            m = None if cat in declared else re.search(rx, joined)
            if m:
                probs.append((n0, "looks like stop category `%s`: matched `%s` (`%s`) in: %s; if the act does that, "
                              "declare it (`# Stops: %s`, then only the owner signs)"
                              % (cat, label, m.group(0).strip()[:60], joined.strip()[:80], cat)
                              + (BRANCH_KIT_HINT if label in BRANCH_DELETE_LABELS else "")
                              + (SETTINGS_HELD_HINT if label == SETTINGS_HELD_LABEL else "")))
        joined = ""

    # the bytes that were read and hashed, on stdin: never the file again, which may have changed since
    r = subprocess.run([need_bash(), "-n"], input=s.data, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if r.returncode != 0:
        probs += [(0, "bash -n: " + ln) for ln in r.stdout.decode("utf-8", "replace").splitlines() if ln.strip()] or \
                 [(0, "bash -n failed")]
    sc = shutil.which("shellcheck")
    if sc and (os.path.isabs(sc) or not WINDOWS):      # never one Windows finds in the working directory
        r = subprocess.run([sc, "-S", "error", "-s", "bash", "-f", "gcc", "-"], input=s.data, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT)
        if r.returncode != 0:
            probs += [(0, "shellcheck: " + ln) for ln in r.stdout.decode("utf-8", "replace").splitlines() if ln.strip()]
    return probs


from baton_parts.app.phases import print_problems  # noqa: E402,F401


# ── phases ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def need_bash():
    """bash on PATH; on Windows from an absolute PATH directory only (path_program), never the working directory."""
    try:
        bash = path_program("bash") if WINDOWS else shutil.which("bash")
    except OSError:
        bash = None
    if not bash:
        raise Stop(ENV, "no bash on PATH")
    return bash


from baton_parts.app.phases import (  # noqa: E402,F401
    run_phase, _stop_phase, stop_group, verdict_ok, plan_sha, rehearse, steering, binding_of, seal_of)


# ── state ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
from baton_parts.app.phases import state_dir, ensure_state  # noqa: E402,F401


def write_private(path, text):
    tmp = "%s.tmp%d" % (path, os.getpid())
    try:
        os.unlink(tmp)                                  # a leftover of a crashed run with the same pid
    except OSError:
        pass
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | O_BINARY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(tmp, path)


# The machine mode policy: a mode the machine's builder set as root (a sandbox image at build time), below the owner's own choice
# and above the default. Only root writes it: the file and every directory above it must be root's and closed to group and
# other, so nothing a session can write moves it; no variable, setting or argument names another path. The suites call
# machine_policy in process with a scratch tree as `top` and their own uid as `root_uid`; every call site takes the defaults.
MODE_POLICY = "/etc/vibemaestro/baton-mode"
POLICY_ROOT_UID = 0
POLICY_TOP = "/"
from baton_parts.app.phases import PROC_SUPER_MAGIC  # noqa: E402,F401
SOURCES = {"owner": "the owner's choice", "policy": "the machine policy " + MODE_POLICY, "default": "the default"}


from baton_parts.app.phases import root_closed  # noqa: E402,F401


def initial_userns():
    """None when this process is in the initial user namespace, else why. Linux only: in any other user namespace uid 0 is not
    root (an unprivileged user maps their own uid to 0 and bind-mounts their own files), and only there /proc/self/uid_map is
    the whole identity map. It is read from procfs (fstatfs on the open file), so a plain file mounted over it does not count;
    a user who also mounts another procfs file there, inside a mount namespace of their own, is not stopped here, but can
    already write the owner's own mode file, which baton never defends against."""
    if not sys.platform.startswith("linux"):
        return None
    try:
        fd = os.open("/proc/self/uid_map", os.O_RDONLY | os.O_NOFOLLOW)
    except OSError as e:
        return "/proc/self/uid_map cannot be read (%s)" % (e.strerror or e)
    try:
        import ctypes                                   # only here: a machine without a policy file never loads it
        buf = ctypes.create_string_buffer(512)          # struct statfs, f_type first: a native long, an int on s390x
        if ctypes.CDLL(None, use_errno=True).fstatfs(fd, buf) != 0:
            return "/proc/self/uid_map: fstatfs failed"
        ftype = ctypes.c_uint if os.uname().machine.startswith("s390") else ctypes.c_long
        if ftype.from_buffer(buf).value & 0xFFFFFFFF != PROC_SUPER_MAGIC:
            return "/proc/self/uid_map is not on procfs"
        if os.read(fd, 256).split() != [b"0", b"0", b"4294967295"]:
            return "this process runs in a user namespace (/proc/self/uid_map is not the identity map), where uid 0 is not root"
    except (OSError, AttributeError, ImportError, ValueError) as e:
        return "/proc/self/uid_map cannot be checked (%s)" % e
    finally:
        os.close(fd)
    return None


def machine_policy(path=MODE_POLICY, root_uid=POLICY_ROOT_UID, top=POLICY_TOP):
    """(mode, why): the mode the policy file at `path` sets, or None. why is None when there is no file (nothing changes),
    else the one reason it is ignored. The directories from `top` down to the file's parent are checked first (lstat: a real
    directory, root's, closed to group and other), then the file is read by read_capped (never through a link, judged on the
    open descriptor) and must be a regular file, root's and closed: once the parents hold only root can change the chain, so no
    process of another user can swap a link between the check and the read."""
    try:
        os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None, None
    except OSError as e:
        return None, "%s cannot be read (%s)" % (path, e.strerror or e)
    top = os.path.normpath(top)
    rel = os.path.relpath(os.path.dirname(path), top)
    parts = [] if rel == "." else rel.split(os.sep)
    if not os.path.isabs(path) or os.path.normpath(path) != path or parts[:1] == [".."]:
        return None, "%s is not a plain absolute path under %s" % (path, top)
    dirs = [top] + [os.path.join(top, *parts[:i + 1]) for i in range(len(parts))]
    for d in dirs:
        try:
            st = os.lstat(d)
        except OSError as e:
            return None, "%s cannot be read (%s)" % (d, e.strerror or e)
        why = ("a symlink" if stat.S_ISLNK(st.st_mode) else "not a directory" if not stat.S_ISDIR(st.st_mode)
               else root_closed(st, root_uid))
        if why:
            return None, "its directory %s is %s" % (d, why)
    why = initial_userns()
    if why:
        return None, why
    try:
        data, st = read_capped(path, 64)
    except ValueError as e:
        return None, "%s %s" % (path, e)
    except OSError as e:                                # O_NOFOLLOW on a link: ELOOP, EMLINK on FreeBSD
        return None, "%s %s" % (path, "is a symlink" if e.errno in (errno.ELOOP, errno.EMLINK)
                                else "cannot be read (%s)" % (e.strerror or e))
    why = root_closed(st, root_uid)
    if why:
        return None, "%s is %s" % (path, why)
    for m in MODES:
        if data in (m.encode(), m.encode() + b"\n"):
            return m, None
    return None, "%s holds %s, not exactly auto or manual" % (path, repr(data[:20]))


def owner_mode():
    """The owner's choice, or None when nobody chose: no mode file (a fresh install), or a file without the owner's dialog line
    (PROOF_LINE: written by an older baton.py, or before the record). An unreadable file, or one with a bad value, reads as
    the owner's manual."""
    try:
        with open(os.path.join(state_dir(), "mode"), encoding="utf-8") as f:
            lines = f.read().split("\n")
    except FileNotFoundError:
        return None
    except (OSError, ValueError):                                     # unreadable, or not UTF-8: chosen, read as manual
        return "manual"
    if not proven(lines[1:]):
        return None
    v = lines[0].strip()
    if v not in MODES:
        say("baton: the mode file holds %s: treated as manual", repr(v), out=sys.stderr)
        return "manual"
    return v


from baton_parts.app.phases import (  # noqa: E402,F401
    unconfirmed_mode, mode_source, mode_state, read_mode, policy_note, log_value)


def log_event(d, **kw):
    """Append one line to log.tsv; returns it as written."""
    kw.setdefault("time", now_iso())
    vals = []
    for k in LOG_FIELDS:
        v = kw.get(k)
        if k == "args" and isinstance(v, list):         # a value is cut at CUT characters here and on list, never on the card
            v = [cut(a, CUT) if isinstance(a, str) else a for a in v]
        v = "-" if v is None or v == "" else (json.dumps(v) if isinstance(v, list) else str(v))
        vals.append(log_value(v))
    data = "\t".join(vals).encode("utf-8", "backslashreplace")
    # Windows' O_APPEND is a seek, then a write: two writers could put their lines at one offset, so there the log lock is held
    held = [lock_file(os.path.join(d, "log.lock"), LOG_LOCK_WAIT)] if WINDOWS else []
    try:
        fd = os.open(os.path.join(d, "log.tsv"), os.O_RDWR | os.O_APPEND | os.O_CREAT | O_BINARY, 0o600)
        try:
            size = os.fstat(fd).st_size                 # a line left unended (a crash, a hand edit) never glues onto this one
            os.lseek(fd, max(size - 1, 0), os.SEEK_SET)
            os.write(fd, (b"\n" if size and os.read(fd, 1) != b"\n" else b"") + data + b"\n")
        finally:
            os.close(fd)
    finally:
        unlock(held)
    return data.decode("utf-8")                         # the line as it stands in the file


def mark_started(d, out_path, **common):
    """Before the run's script starts: a `run-start` line in log.tsv and the file runs/LAST naming the run log, so a run that is killed
    (SIGKILL, a tool timeout), which prints nothing, is still found (`log --last`). Best effort: the run log itself is the record."""
    tmp = os.path.join(d, "runs", "LAST.%d" % os.getpid())
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", errors="backslashreplace") as f:
            f.write(out_path + "\n")
        os.replace(tmp, os.path.join(d, "runs", "LAST"))              # the pointer first: a kill between the two still leaves it
        log_event(d, event="run-start", output=out_path, **common)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass


def prune_runs(d):
    runs = os.path.join(d, "runs")
    names = sorted(n for n in os.listdir(runs) if n.endswith(".log"))
    for n in names[:-RUNS_KEPT]:
        try:
            os.remove(os.path.join(runs, n))
        except OSError:
            pass


from baton_parts.app.phases import load_json, pending, why_unsigned, allowed  # noqa: E402,F401


# ── the owner's dialog ─────────────────────────────────────────────────────────────────────────────────────────────────────────
# `sign --by owner` signs only with a record that the plugin's PreToolUse Bash hook (baton-guard.py → guard_owner) wrote when it
# answered `ask` for that very call: Claude Code then shows its dialog whatever the settings say, and the owner's click runs the
# command. The record binds the session, the argv after `sign`, the directory and the Claude Code process that asked; only a
# process that Claude Code process started after the ask may use it (LINEAGE), so a process started before (a background poller)
# or under another Claude Code (another session) cannot. It lives ASKED_MAX_AGE seconds, the first sign attempt from inside
# that lineage uses it up, and the session's next Bash call voids it (a rejected dialog leaves one). The guard denies, and writes none, where
# no human sees the dialog or the human is not the owner. The design is vibemaestro-brain's `brain owner` (guard-owner), ported:
# sdlc does not depend on brain. Like the rest of baton, it guards against slips, not same-user forgery of the state files.
from baton_parts.app.claude import ASKED_MAX_AGE, VERSION_FLOOR, DIALOG_MODES, OFFICIAL_HOSTS, AUTO_WHERE  # noqa: E402,F401
from baton_parts.app.claude import CLAUDE_PROGRAMS, POSIX_MANAGED, WINDOWS_MANAGED  # noqa: E402,F401
MANAGED_SETTINGS = WINDOWS_MANAGED if WINDOWS else POSIX_MANAGED
SANDBOX_ENV = ("INTENT_SLUG", "SEAT")                  # vsdlc.SANDBOX_ENV: both set means a worker session (deprecated)
ROLE_ENV = ("VIBEMAESTRO_ROLE", "worker")             # vsdlc.ROLE_ENV: the worker switch, exactly this value
LAUNCHER_FOLD = sys.platform == "darwin"   # the desktop app starts its Claude Code through a launcher of its bundle (app_launcher)
from baton_parts.app.claude import PY_FLAGS  # noqa: E402,F401
LINEAGE = True                                           # off only in the suites' isolated copies (tests/fixtures/baton-owner.sh)
from baton_parts.app.claude import (  # noqa: E402,F401
    OWNER_PREFIXES, NO_OWNER_DIALOG, SHAPE, SAFE_WORD, SEAL_WORD, BINDING_WORD, REASON_WORD, LITERAL, MODE_WRITES,
    NO_MODE_DIALOG, SHAPE_MODE, IN_TERMINAL, owner_where, no_dialog_here, asked_dir, session_id, in_sandbox, void_asked,
    record_asked, find_asked, claude_programs, claude_version, auto_refusal)


def account_home():
    """The account's home from the password database: HOME can be emptied or pointed elsewhere, this cannot."""
    try:
        if WINDOWS:                                     # the profile folder Windows keeps for the account, whatever USERPROFILE says
            return win_profile()
        import pwd
        return pwd.getpwuid(os.getuid()).pw_dir
    except (ImportError, KeyError, OSError):
        return ""


def ancestors():
    """[(argv, cwd or None, CLAUDE_CONFIG_DIR or None, HOME or None)] of the ancestor processes (Linux /proc, else `ps`; Windows:
    win_ancestors, each command line twice and nothing else, Unread when one cannot be read)."""
    if WINDOWS:
        return win_ancestors()
    out, pid = [], os.getppid()
    for _ in range(64):
        if pid <= 1:
            break
        argv, ppid, cwd, cfg, hm = None, 0, None, None, None
        try:
            with open("/proc/%d/cmdline" % pid, "rb") as f:
                argv = [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
            with open("/proc/%d/stat" % pid) as f:
                ppid = int(f.read().rsplit(")", 1)[1].split()[1])
            try:
                cwd = os.readlink("/proc/%d/cwd" % pid)
                with open("/proc/%d/environ" % pid, "rb") as f:
                    for kv in f.read().split(b"\0"):
                        if kv.startswith(b"CLAUDE_CONFIG_DIR="):
                            cfg = kv.split(b"=", 1)[1].decode("utf-8", "replace")
                        elif kv.startswith(b"HOME="):
                            hm = kv.split(b"=", 1)[1].decode("utf-8", "replace")
            except OSError:
                pass
        except (OSError, ValueError, IndexError):
            try:
                r = subprocess.run(["ps", "-o", "ppid=,args=", "-p", str(pid)], capture_output=True, text=True, timeout=5)
                ppid_s, _, args = r.stdout.strip().partition(" ")
                ppid, argv = int(ppid_s), args.split()
            except (OSError, ValueError, subprocess.SubprocessError):
                break
        out.append((argv or [], cwd, cfg, hm))
        pid = ppid
    return out


from baton_parts.app.claude import proc_start, win_lineage  # noqa: E402,F401
from baton_parts.app.winproc import win_ancestors, win_profile, path_program, path_programs  # noqa: E402,F401


def lineage():
    """[(pid, argv, start)] of this process and its ancestors, nearest first (Windows: win_lineage, Unread when one cannot be read)."""
    if WINDOWS:
        return win_lineage()
    out, pid = [], os.getpid()
    for _ in range(64):
        if pid < 2:
            break
        argv, ppid = [], 0
        try:
            with open("/proc/%d/cmdline" % pid, "rb") as f:
                argv = [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
            with open("/proc/%d/stat" % pid) as f:
                ppid = int(f.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            try:
                r = subprocess.run(["ps", "-o", "ppid=,args=", "-p", str(pid)], capture_output=True, text=True, timeout=5)
                ppid_s, _, args = r.stdout.strip().partition(" ")
                ppid, argv = int(ppid_s), args.split()
            except (OSError, ValueError, subprocess.SubprocessError):
                break
        out.append((pid, argv, proc_start(pid)))
        pid = ppid
    return out


from baton_parts.app.claude import (  # noqa: E402,F401
    is_claude, claude_index, headless, flag_values, prompt_tool, official_host)
from baton_parts.app.claude import (  # noqa: E402,F401
    pids_above, app_bundle, app_launcher, print_run, has_permission_request, plugin_answers, worktrees)
from baton_parts.app.dialog import (  # noqa: E402,F401
    answerers, owner_unsafe, owner_proof, main_proof, owner_signs, owner_sets_mode, program_at, mode_shape, owner_shape,
    segments, sign_index, owner_calls, guard_owner)


# ── the owner's queue ──────────────────────────────────────────────────────────────────────────────────────────────────────────
# A run that needs the owner waits for them in a file instead of a dialog that freezes the session: `go --queue` seals it as `go`
# does and writes an item; the owner signs the item later, in that session or another, with `sign --by owner --queued <id>`,
# through the same guard, dialog and record as `--seal`; `run --queued <id>` runs it once, within QUEUE_LIFE, while its
# rehearse still gives the sealed plan. body_sha256 binds every field and the signature names it, so bytes changed after the
# dialog opened, or after signing, are refused. Like the rest of baton, it guards against slips, not same-user forgery of the state files.
from baton_parts.app.queue import (  # noqa: E402,F401
    QUEUE_LIFE, QUEUE_KEEP, QUEUE_WAIT_MAX, QUEUE_MAX, queue_dir, item_digest, load_item, queue_why, item_lines, this_claude,
    same_claude, queuer, prune_queue, queue_item, signed_queued, queued_call, queue_list, queue_wait, run_marks, in_run,
    item_in_run, unused_signature, signature_lines, withdraw_item, cmd_queue, voided)
from baton_parts.domain.constants import QUEUE_ID  # noqa: E402,F401


# ── the owner's approval store ─────────────────────────────────────────────────────────────────────────────────────────────────
# A plan approval (below) is kept as one owner-signed record under grants/: `sign --by owner --approve <spec>` takes the same guard,
# dialog, record and lineage as `--seal`: the guard resolves every row from the dialog's directory, shows them all, and binds the
# resolved body's digest; sign resolves again and writes grants/<id>.json only for that digest. A record is in force only while
# its file is intact (body_sha256, the signature naming it) AND log.tsv holds its `grant signed` line; either record saying
# expired or revoked is a no. So no single file a session writes, deletes or appends gives it an approval. Like the rest of baton,
# it guards against slips, not a same-user process that edits both records: the file with its digest computed again, and log.tsv.
# The plan grants that once shared this store were removed: a grant record left on disk is never in force.
from baton_parts.app.grants import GRANT_ID, GRANT_PLANS_MAX  # noqa: E402,F401
APPROVAL_LIFE_MAX = 30 * 24 * 3600                   # a plan approval (sign --approve): at most 30 days, signed again on the same commit
from baton_parts.app.grants import (  # noqa: E402,F401
    GRANT_SHOW_MAX, GRANT_SHOW_LINES, GRANT_SPEC_MAX, GRANT_MAX, TOUCH_PRS_MAX)
# what a plan signature never covers, whatever a row declares: a run or a baton change with these Stops (a widened boundary passes
# every test; an act with no way back fails its criteria only after it), and a `secrets` run of any baton but these kit batons
# (each asks the owner on the passphrase holder's page in its run, or, script-run's, runs only reviewed code and hands the session nothing)
SIGN_AGAIN_STOPS = ("security-boundary", "irreversible-delete", "no-way-back", "history-rewrite")
PLAN_SECRETS_KITS = ("vault-put-text", "vault-put-file", "credential-import", "credential-upload", "kubeconfig-install", "script-run",
                     "script-run-upload")
# the kit batons with `security-boundary` the owner switched on for a plan row (question 6 of the signing review, choice B), each
# with the names of its target fields: a run of one leaves the floor only when run_floor says so; switching one on is an owner merge
PLAN_BOUNDARY_KITS = {}
from baton_parts.app.grants import GRANT_PLAN_SHAPE  # noqa: E402,F401
from baton_parts.app.grants import (  # noqa: E402,F401
    FOCUS_ID, BRAIN_TIMEOUT, grants_dir, plan_problem, plan_text, grant_log)


def load_grant(gid, seen=None, now=None):
    """(record, state, why) of the approval `gid`: state is `in force` (why None), absent or damaged (record None: nothing of it is
    trusted), `not in force` (no `grant signed` line names its body; or another kind, record None: a plan grant or a charter left
    from before they were removed is never in force), revoked or expired."""
    now = time.time() if now is None else now
    path = os.path.join(grants_dir(), gid + ".json")
    if not os.path.lexists(path):
        return None, "absent", "no grant %s" % gid
    try:
        g = json.loads(read_small(path, GRANT_MAX))
    except (OSError, ValueError, RecursionError):
        g = None
    if isinstance(g, dict) and g.get("kind") == "charter":
        return None, "not in force", "grant %s is a charter: charters were removed, so it is never in force" % gid
    if isinstance(g, dict) and g.get("kind") != "approval":   # another kind: nothing of it is read as an approval
        return None, "not in force", "grant %s is a plan grant: grants were removed, so it is never in force" % gid
    sig = g.get("signature") if isinstance(g, dict) else None
    try:                                                # nested past what json.dumps encodes: no digest, so damaged, never a crash
        digest = item_digest(g) if isinstance(g, dict) else None
    except RecursionError:
        digest = None
    if (not isinstance(g, dict) or digest is None or g.get("id") != gid or iso_seconds(str(g.get("expires"))) is None
            or (g.get("v") not in (1, 2) or g.get("v") == 2 and not isinstance(g.get("plans"), list)
                                       or not isinstance(g.get("plan"), (dict, list)) or not isinstance(g.get("rows"), list))
            or g.get("body_sha256") != digest
            or not (isinstance(sig, dict) and sig.get("by") == "owner" and re.fullmatch(r"[0-9a-f]{32}", str(sig.get("dialog")))
                    and sig.get("body_sha256") == g["body_sha256"])):
        return None, "damaged", "grant %s is damaged: its bytes changed since the owner signed it, so it is never in force" % gid
    seen = grant_log() if seen is None else seen
    if (gid, g["body_sha256"]) not in seen["signed"]:
        return g, "not in force", "grant %s is not in force: no `grant signed` line in the log names its body" % gid
    mark = os.path.join(grants_dir(), gid + ".revoked")
    if os.path.lexists(mark) or gid in seen["revoked"]:
        return g, "revoked", "grant %s was revoked%s" % (gid, " at " + seen["revoked"][gid] if gid in seen["revoked"] else "")
    if now > iso_seconds(g["expires"]):
        return g, "expired", "grant %s expired at %s" % (gid, g["expires"])
    return g, "in force", None


from baton_parts.app.grants import (  # noqa: E402,F401
    signed_grant, grant_ids, GRANTS_JSON_SCHEMA, grant_entry, grant_list, cmd_grant, revoke_grant)


# ── plan approvals ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
# A plan approval is the owner's one signature of a plan read at a pinned commit: its intent and spec (sha256), the spec's criteria
# and every row's cells with their `Trust touches`: kit:merge-pr's guard (gates/merge_guard.py, `touches`) merges a PR of a row
# without the owner when every trust-layer change it makes is one of them, up to the row's PRs, while the plan is as signed. Its
# record (`kind: approval`) is kept in the approval store above: the same dialog, lineage, directory binding, `grant signed` line,
# revoke and `log --grants`; it runs no step.
from baton_parts.app.grants import GH_READ_TIMEOUT, gh_raw  # noqa: E402,F401


KB_PLAN = []                                           # kb_plan, once loaded (no sys.modules: signing-rules reads that as a reach)


def kb_plan_module():
    """kb_plan.py beside this file, loaded by its path when an approval first reads a plan: no other command needs it."""
    if not KB_PLAN:
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)                    # for kb_plan's own `import kb_index`
        spec = importlib.util.spec_from_file_location("kb_plan", os.path.join(here, "kb_plan.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        KB_PLAN.append(mod)
    return KB_PLAN[0]


from baton_parts.app.grants import plan_at, repo_judges  # noqa: E402,F401


def stops_problem(stops):
    """Why a baton touch's Stops (as stops_of joins them) is not stop words, `none` or `removed`, or None."""
    ws = stops.split(", ")
    return None if stops in ("none", "removed") or all(w in B.STOP_WORDS for w in ws) else (
        "Stops %s: stop words (%s), none or removed" % (stops, ", ".join(B.STOP_WORDS)))


from baton_parts.app.grants import boundary_fields, run_floor  # noqa: E402,F401


def base_stops(repo, path):
    """(the Stops of baton `path` at `repo`'s default branch: its words, `none`, `new` or `no Stops line`; None) or (None, why)."""
    text, why = gh_raw("repos/%s/contents/%s" % (repo, urllib.parse.quote(path, safe="/")))
    if text is None:
        return ("new", None) if why == "not found" else (None, why)
    return B.stops_of(text) or "no Stops line", None


def stops_dropped(base, head):
    """The SIGN_AGAIN_STOPS words a baton's base Stops hold and its head's do not (head None: no Stops line), in their order; none
    for a deleted baton (`removed`): it has no next run to leave the floor with."""
    b, h = (base or "").split(", "), (head or "").split(", ")
    return [] if head == "removed" else [w for w in B.SIGN_AGAIN_STOPS if w in b and w not in h]


from baton_parts.app.grants import approval_row, plan_bound  # noqa: E402,F401


def approval_body(path):
    """(body, problems) of the approval spec at `path`, an absolute path: {v, kind, plan, plans, expires, dir, dir_key, rows}: each
    plan read at its pinned commit, with its intent, spec and criteria (plan_bound), and every row of it not dropped, or, while
    the spec still lists `rows`, those rows only; each row with its cells and parsed touches (approval_row)."""
    try:
        spec = json.loads(read_small(path, GRANT_SPEC_MAX))
    except (OSError, ValueError, RecursionError) as e:
        return None, ["the approval spec %s cannot be read as JSON of at most %d bytes: %s" % (path, GRANT_SPEC_MAX, getattr(e, "strerror", None) or e)]
    if not isinstance(spec, dict) or set(spec) not in ({"plan", "expires"}, {"plan", "expires", "rows"}) or (
            "rows" in spec and not isinstance(spec["rows"], list)):
        return None, ["the approval spec is an object of exactly plan and expires (every row of each plan), or plan, expires and "
                      "rows (those rows only)"]
    plan, rows, probs = spec["plan"], spec.get("rows"), []        # rows None: no `rows` key, every row
    if not isinstance(plan, list) or not 0 < len(plan) <= GRANT_PLANS_MAX:
        probs.append("plan is a list of 1 to %d plans, each %s" % (GRANT_PLANS_MAX, GRANT_PLAN_SHAPE))
        plan = plan if isinstance(plan, list) else []
    probs += ["plan %d %s" % (j, plan_problem(p)) for j, p in enumerate(plan, 1) if plan_problem(p)]
    probs += ["plan %d is listed twice" % j for j, p in enumerate(plan, 1) if p in plan[:j - 1]]
    exp, now = iso_seconds(str(spec["expires"])), time.time()
    if exp is None or iso_at(exp) != spec["expires"] or not now < exp <= now + B.APPROVAL_LIFE_MAX:
        probs.append("expires is a UTC time YYYY-MM-DDTHH:MM:SSZ after now and at most %d days ahead" % (B.APPROVAL_LIFE_MAX // 86400))
    if rows is not None:
        if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) and set(r) == {"plan", "row"} and isinstance(r["row"], str)
                                                             and r["plan"] in plan for r in rows):
            return None, probs + ["rows is a non-empty list of {plan: one of the plans, row: its id}"]
        keys = [(json.dumps(r["plan"], sort_keys=True), r["row"].lower()) for r in rows]
        probs += [shown("row %s of %s is listed twice (ids are compared ignoring case)", r["row"], plan_text(r["plan"]))
                  for j, r in enumerate(rows) if keys[j] in keys[:j]]
        probs += [shown("plan %d (%s) has no row listed", j, plan_text(p)) for j, p in enumerate(plan, 1)
                  if plan_problem(p) is None and p not in [r["plan"] for r in rows]]
    if probs:
        return None, probs
    judged, out, bound = {}, [], []
    for p in plan:
        doc, why = plan_at(p)
        if doc is None:
            probs.append(shown("%s cannot be read at its commit: %s", plan_text(p), why))
            continue
        b, pb = plan_bound(p, doc)
        probs += pb
        bound.append(b)
        mine = ([r for r in rows if r["plan"] == p] if rows is not None else
                [{"plan": p, "row": x["id"]} for x in doc["rows"] if x["link"]["dropped"] is None])
        if not mine:
            probs.append(shown("%s has no row that is not dropped", plan_text(p)))
        for r in mine:
            got, pr = approval_row(r, doc, judged)
            probs += pr
            out.append(got)
    if probs:
        return None, probs
    root, key, _git = project_root()
    body = {"v": 2, "kind": "approval", "plan": plan, "plans": bound, "expires": spec["expires"],
            "dir": root or os.path.realpath(os.getcwd()), "dir_key": key, "rows": out}
    if len(json.dumps(body, indent=1, sort_keys=True)) > GRANT_MAX - GRANT_SPEC_MAX:
        return None, ["the approval is over %d bytes as JSON: approve fewer plans" % (GRANT_MAX - GRANT_SPEC_MAX)]
    return body, []


from baton_parts.app.grants import (  # noqa: E402,F401
    touch_text, approval_lines, touch_key, once_key, touch_row, touch_mark, touch_uses, take_touch, approvals_for)


from baton_parts.app.grants import brain_script  # noqa: E402,F401


# ── the owner's delegation window ──────────────────────────────────────────────────────────────────────────────────────────────
# A window is a W item the owner pinned in the brain through the brain's own owner dialog, with a scope (`brain owner add --kind
# window --lower <word>… [--exclude <word>…]`): the Stops categories, or the kit batons by name, whose runs mode auto may sign as
# coordinator-auto, for the session that pinned it, until its expiry (at most WINDOW_LIFE_MAX after it was pinned). The brain is
# the one record: baton keeps no copy and reads it at each signature and each run (`brain windows --json` of the brain installed
# beside this copy, which verifies the whole chain first), so an unpin, a close or an expiry ends it at once. Never lowered,
# whatever a window says: a WINDOW_NEVER category (what a plan never covers, SIGN_AGAIN_STOPS, and three more), a
# WINDOW_NEVER_BATONS baton (the owner merge, and those that change the machine's own permissions, which would outlive the
# window), a call naming a Claude Code settings file, a category or baton the window excludes, a worker session, mode manual,
# `go --row` and `go --queue`, and any call the main session did not type itself (main_proof: a subagent's, a wrapped one).
# A window that names kit:merge-pr is also read by the merge guard's `touches` as an approval with no row (merge_window).
# The brain refuses such a scope before its dialog; this is what enforces it.
# Like the rest of baton, it guards against slips, not a same-user process that rewrites the brain's chain or its session id.
WINDOW_NEVER = SIGN_AGAIN_STOPS + ("secrets", "cluster-lane", "money-org")
WINDOW_NEVER_BATONS = ("kit:owner-merge", "kit:bootstrap", "kit:coordinator-bootstrap", "kit:permissions-upgrade",
                       "kit:plugin-install", "kind:settings-merge")   # with KIT_ALIASES' old names, which the brain cannot resolve
WINDOW_LIFE_MAX = 24 * 3600
from baton_parts.app.window import WINDOW_ID  # noqa: E402,F401
# The files that decide who signs (the signing-rules gate holds these lists; no window reads them: none lowers the owner merge).
WINDOW_FLOOR_PATHS = (
    ".github/workflows/signing-rules.yml",                  # the job that makes a change of the signing lists an owner merge
    ".vibemaestro/sdlc.json",                               # merge config: deny globs, required and touch checks
    "plugins/vibemaestro-brain/.claude-plugin/plugin.json",  # what the brain plugin loads
    "plugins/vibemaestro-brain/hooks/hooks.json",           # registers the brain's owner guard
    "plugins/vibemaestro-brain/scripts/brain.py",           # the owner commands' grammar the dialog is built from
    "plugins/vibemaestro-brain/scripts/brain_hook.py",      # the brain's owner guard (guard-owner)
    "plugins/vibemaestro-brain/scripts/brain_host.py",      # which prompt-tool process the owner guard lets through (macOS)
    "plugins/vibemaestro-brain/scripts/brain_store.py",     # owner items, a window's scope and `brain windows`
    "plugins/vibemaestro-brain/scripts/pyrun.sh",           # runs the brain's hooks, its owner guard among them
    "plugins/vibemaestro-sdlc/.claude-plugin/plugin.json",  # what this plugin loads
    "plugins/vibemaestro-sdlc/batons/owner-merge.sh",       # the owner merge itself
    "plugins/vibemaestro-sdlc/gates/baton.py",              # a copy there shadows scripts/baton.py for the signing-rules gate
    "plugins/vibemaestro-sdlc/gates/gate_common.py",        # the signing-rules gate's helper
    "plugins/vibemaestro-sdlc/gates/merge_guard.py",        # what kit:merge-pr merges without the owner
    "plugins/vibemaestro-sdlc/gates/signing_rules.py",      # the signing-rules gate and its list
    "plugins/vibemaestro-sdlc/hooks/hooks.json",            # registers the owner's dialog guard and the settings guard
    "plugins/vibemaestro-sdlc/scripts/baton-guard.py",      # the owner's dialog guard
    "plugins/vibemaestro-sdlc/scripts/baton-launcher.py",   # the launcher the permission rules name
    "plugins/vibemaestro-sdlc/scripts/baton.py",            # the runner: who signs, and this check
    "plugins/vibemaestro-sdlc/scripts/kb_plan.py",          # the touch kinds the merge guard and the gate read
    "plugins/vibemaestro-sdlc/scripts/pyrun.sh",            # runs every hook, the guards among them
    "plugins/vibemaestro-sdlc/scripts/sdlc_config.py",      # MERGE_DENY_DEFAULT and the config's reader
    "plugins/vibemaestro-sdlc/scripts/settings-guard.py",   # the guard on widening Claude Code's settings
) + ("plugins/vibemaestro-brain/scripts/brain_cost.py", "plugins/vibemaestro-brain/scripts/brain_ext.py", "plugins/vibemaestro-brain/scripts/brain_ledger.py", "plugins/vibemaestro-brain/scripts/brain_matrix.py", "plugins/vibemaestro-brain/scripts/brain_stale.py", "plugins/vibemaestro-brain/scripts/brain_transfer.py", "plugins/vibemaestro-sdlc/gates/gh_write.py", "plugins/vibemaestro-sdlc/gates/plugin_update.py", "plugins/vibemaestro-sdlc/scripts/current_state.py", "plugins/vibemaestro-sdlc/scripts/kb_index.py", "plugins/vibemaestro-sdlc/scripts/messages.py", "plugins/vibemaestro-sdlc/scripts/pre-bash.py", "plugins/vibemaestro-sdlc/scripts/pre-edit.py")  # modules the runner, the merge guard and the brain's files above load at run time, the pre-tool hooks' entry files, the merge engines the signing-rules list holds whole
WINDOW_FLOOR_PREFIXES = (".vibemaestro/", "plugins/vibemaestro-brain/scripts/brain_hook_parts/", "plugins/vibemaestro-brain/scripts/brain_stale_parts/", "plugins/vibemaestro-brain/scripts/brain_store_parts/", "plugins/vibemaestro-brain/scripts/brain_transfer_parts/", "plugins/vibemaestro-sdlc/gates/backends/", "plugins/vibemaestro-sdlc/gates/gh_write_parts/", "plugins/vibemaestro-sdlc/gates/merge_guard_parts/", "plugins/vibemaestro-sdlc/scripts/kb_plan_parts/", "plugins/vibemaestro-sdlc/scripts/baton_parts/")  # the repository's gate config, vendored gates and project batons; the packages floor files' code moves into
WINDOW_FLOOR_BATON_DIRS = ("batons", "templates/baton-kinds")   # a file added, edited, removed or renamed there changes who signs a baton, or what runs
from baton_parts.app.window import window_time, log_last_time  # noqa: E402,F401


def window_miss(w, sid, word, stops, now):
    """Why window `w` (a brain item) does not cover a call of baton `word` with these Stops from session `sid`; None when it does."""
    if not isinstance(w, dict) or not WINDOW_ID.match(str(w.get("id"))):
        return "a window item that cannot be read"
    wid, lowers, excludes = w["id"], w.get("lowers"), w.get("excludes") or []
    if not (isinstance(lowers, list) and lowers and all(isinstance(x, str) for x in lowers)
            and isinstance(excludes, list) and all(isinstance(x, str) for x in excludes)):
        return "%s lowers no signing (it has no scope)" % wid
    if w.get("status") != "live" or w.get("import") is not None:
        return "%s is not a live window pinned here" % wid
    if w.get("session") != sid:
        return "%s was pinned by another session" % wid
    born, ends = window_time(w.get("created")), window_time(w.get("expires"))
    if born is None or ends is None or ends - born > B.WINDOW_LIFE_MAX:
        return "%s has no readable time, or lasts more than %d hours" % (wid, B.WINDOW_LIFE_MAX // 3600)
    if not born <= now < ends:
        return "%s is not in force now (pinned %s, until %s)" % (wid, w.get("created"), w.get("expires"))
    out = [x for x in stops + [word] if x in excludes]
    if out:
        return "%s excludes %s" % (wid, ", ".join(out))
    if not (word.startswith("kit:") and word in lowers or all(x in lowers for x in stops)):
        return "%s does not lower %s" % (wid, ", ".join(x for x in stops if x not in lowers))
    return None


def windows_now():
    """(the scoped windows of this session's brain, None), or ([], why): why None when there is nothing to say (a sandbox, no
    session id, no brain here, no window with a scope in it, the brain unreadable)."""
    if in_sandbox() or not session_id():
        return [], None
    brain = brain_script()
    if brain is None:
        return [], None
    try:                                                 # with the session id: the brain reads the session's project, the one it pinned in
        r = subprocess.run([sys.executable, brain, "windows", "--json"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=BRAIN_TIMEOUT, universal_newlines=True, errors="replace")
        data = json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
        data = None
    ws = data.get("windows") if isinstance(data, dict) else None
    ws = [w for w in ws if isinstance(w, dict) and w.get("lowers")] if isinstance(ws, list) else []
    floor = [t for t in (window_time(data.get("last_t")), log_last_time()) if t is not None] if ws else []
    if floor and time.time() < max(floor):
        return [], "this clock is behind the newest line the brain or baton wrote: no window is read"
    return ws, None                                      # a window with no scope lowers nothing: the card says nothing of it


def window_cover(s, stops, args):
    """(window, None) when a live window of this session's brain covers a coordinator-auto call of `s` with these declared Stops,
    typed by the main session itself (main_proof); else (None, why), why None when there is nothing to say (windows_now: the
    owner signs, exactly as with no window)."""
    word = s.baton_id().split("@")[0]                    # kit:<name> by its file (an old alias: the new name), kind:, project:, scratch
    ws, why = windows_now()
    if not ws:
        return None, why
    if word in B.WINDOW_NEVER_BATONS or s.value_stop is not None or any(w in B.WINDOW_NEVER for w in stops):
        return None, ("a window never lowers %s" % (word if word in B.WINDOW_NEVER_BATONS else "a call naming a Claude Code settings "
                      "file" if s.value_stop is not None else ", ".join(w for w in stops if w in B.WINDOW_NEVER)))
    misses = []
    for w in ws:
        miss = window_miss(w, session_id(), word, list(stops), time.time())
        if miss is None:
            why = main_proof()
            return (None, why) if why else (w, None)
        misses.append(miss)
    return None, "; ".join(misses)


def merge_window():
    """(window, None) when a live window of this session's brain names kit:merge-pr and the main session typed the merge call
    itself (main_proof): what the merge guard's `touches` reads as an approval with no row. Else (None, why), as window_cover."""
    ws, why = windows_now()
    misses = []
    for w in ws:
        miss = window_miss(w, session_id(), "kit:merge-pr", [], time.time()) or (
            None if "kit:merge-pr" in w["lowers"] else "%s does not lower kit:merge-pr" % w["id"])
        if miss is None:
            why = main_proof() if read_mode() == "auto" else "the mode is not auto: a window lowers nothing"
            return (None, why) if why else (w, None)
        misses.append(miss)
    return None, "; ".join(misses) or why


from baton_parts.app.window import (  # noqa: E402,F401
    window_record, lowerable)


# ── plan-covered runs ─────────────────────────────────────────────────────────────────────────────────────────────────────────
# `go --row <plan line> <baton> <args>`: where plain go stops for the owner (exit 8), a run touch of a row the owner's approval
# holds covers the call. It is signed in that process, plan:<approval>/<row>/<n>, never as a file; matched again right before the
# run phase, where use n of the touch is taken with O_EXCL (a marker under touches/ and a `touches used` line, keyed by the row
# and the baton without the commit, as a merge's use is), and its spent record is left in used/ as an owner-signed run's is, with
# signed_by plan:… and `approval` (the approval's id) in place of a dialog: what the passphrase holder reads. No code is bound: the baton's Stops are read from the bytes that run.
from baton_parts.app.window import (  # noqa: E402,F401
    ROW_LINE, run_key, tip_why, run_covered, touch_why, row_cover, take_run)


# ── commands ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def kinds():
    try:
        return sorted(f[:-3] for f in os.listdir(KINDS_DIR) if f.endswith(".sh"))
    except OSError:
        return []


def cmd_new(rest):
    name, d, kind, i = None, ".", None, 0
    usage = "usage: baton.py new <name> [--dir D] [--from <kind>]  (kinds: %s)" % ", ".join(B.kinds())
    while i < len(rest):
        if rest[i] in ("--dir", "--from") and i + 1 < len(rest) and not rest[i + 1].startswith("-"):
            if rest[i] == "--dir":
                d = rest[i + 1]
            else:
                kind = rest[i + 1]
            i += 2
        elif rest[i].startswith("--dir="):
            d, i = rest[i][len("--dir="):], i + 1
        elif rest[i].startswith("--from="):
            kind, i = rest[i][len("--from="):], i + 1
        elif name is None and not rest[i].startswith("-"):
            name, i = rest[i], i + 1
        else:
            raise B.Stop(USAGE, "%s", usage)
    if not name or not NAME_RE.match(name):
        raise B.Stop(USAGE, "the name is lower-case letters, digits and hyphens: [a-z0-9][a-z0-9-]*")
    if not os.path.isdir(d):
        raise B.Stop(USAGE, "--dir %s is not a directory", d)
    template = B.TEMPLATE
    if kind is not None:
        path = os.path.join(B.KINDS_DIR, kind + ".sh")
        if not KIND_RE.match(kind) or not os.path.isfile(path):
            raise B.Stop(USAGE, "--from %s: no such kind; the kinds are %s", kind, ", ".join(B.kinds()) or "(none)")
        template = path
    try:
        with open(template, encoding="utf-8") as f:
            text = f.read().replace("__NAME__", name)
    except OSError as e:
        raise B.Stop(ENV, "the template %s cannot be read: %s", template, e.strerror or e)
    path = os.path.join(d, name + ".sh")
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        raise B.Stop(EXISTS, "%s already exists; nothing written", path)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    say("written %s: edit the header and the act, then `baton.py check %s`", path, path)
    if kind in DEPRECATED_KINDS:
        say("new: kind %s is deprecated and leaves vibemaestro-sdlc in the next release; keep the script it writes as your own "
            "baton", kind)
    return OK


from baton_parts.app.commands import checked, cmd_check  # noqa: E402,F401


def header_summary(s, out):
    say("baton script %s (sha256 %s)%s", s.path, s.sha[:12],
        " from %s" % log_value(s.from_kit.pid) if s.kit and s.from_kit.pid else "", out=out)
    for key in B.HEADER_FIELDS[:-1]:
        if key != "Each" or key in s.fields:
            say("  %-8s %s", key + ":", s.field(key), out=out)
    for key in B.OPTIONAL_FIELDS:
        if key in s.fields:
            say("  %-8s %s", key + ":", s.field(key), out=out)
    if s.kept is not None:
        say("  %-8s %s is %s, sha256 %s; %s%s", "Kept:", s.word, s.real, s.sha, s.label(), origin_note(s.kept, s.data), out=out)
    for line in s.param_lines:                          # one per value, never cut, before the plan lines
        say("%s", line, out=out)


from baton_parts.app.commands import (  # noqa: E402,F401
    script_and_args, rehearsed, owner_commands, elsewhere_lines, sandbox_handoff, needs_quoting, quoting_note, cmd_rehearse,
    cmd_sign, signed)


def postcheck_waits(sinks=None):
    """The waits between post-check attempts: POSTCHECK_WAITS, or BATON_POSTCHECK_WAITS when it only shortens them (no more
    waits, none longer than the default at its place; empty means one attempt). Anything else is ignored, with a line to the
    sinks (stderr without them): go keeps it in its run log, not as a second line."""
    raw = os.environ.get("BATON_POSTCHECK_WAITS")
    if raw is None:
        return POSTCHECK_WAITS
    try:
        waits = tuple(float(w) for w in raw.split())
    except ValueError:
        waits = None
    if waits is None or len(waits) > len(POSTCHECK_WAITS) or any(not 0 <= w <= d for w, d in zip(waits, POSTCHECK_WAITS)):
        for out in sinks or [sys.stderr]:
            say("baton: BATON_POSTCHECK_WAITS=%s may only shorten %s: ignored", repr(raw), " ".join(map(str, POSTCHECK_WAITS)), out=out)
        return POSTCHECK_WAITS
    return waits


from baton_parts.app.commands import (  # noqa: E402,F401
    postchecked, cmd_run, UNANSWERED_RC, UNANSWERED_LINE, REARM_MAX, given_back, signed_run, drop_undo_only)
from baton_parts.app.go import Held, mode_question, decision_card, origin_url, staleness, stale_input  # noqa: E402,F401


def stdin_script():
    """The path `go -` runs: stdin's bytes written once to <state>/stdin/<stamp>-<sha12>.sh, mode 0400, O_EXCL, never followed
    through a link. The state directory is Edit-denied by the permission rules, so the stored bytes stay what was sent; the sha256
    binding of every later phase refuses them if they change anyway."""
    stream = getattr(sys.stdin, "buffer", None)
    if stream is None or sys.stdin.isatty():
        raise Stop(USAGE, "go -: stdin is not a script (a terminal, or closed): stdin feeds a script only through a heredoc, "
                          "which Claude Code blocks for a baton skeleton: write the baton to a fresh path and run `go <path>`")
    data = stream.read(STDIN_MAX + 1)
    if len(data) > STDIN_MAX:
        raise Stop(USAGE, "go -: stdin holds more than %d bytes; a baton is a few KiB", STDIN_MAX)
    if not data.strip():
        raise Stop(USAGE, "go -: stdin is empty")
    d = os.path.join(ensure_state(), "stdin")
    try:
        os.makedirs(d, mode=0o700, exist_ok=True)
        os.chmod(d, 0o700)
        stamp = "%s-%d" % (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), os.getpid())
        path = os.path.join(d, "%s-%s.sh" % (stamp, sha256(data)[:12]))
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o400)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
    except OSError as e:
        raise Stop(ENV, "go -: the script cannot be stored under %s: %s", d, e.strerror or e)
    names = sorted(n for n in os.listdir(d) if n.endswith(".sh"))
    hard = len(names) - STDIN_HARD
    for i, n in enumerate(names[:-STDIN_KEPT]):
        try:
            if i < hard or time.time() - os.lstat(os.path.join(d, n)).st_mtime > STDIN_KEEP_DAYS * 86400:
                os.remove(os.path.join(d, n))
        except OSError:
            pass
    return path


from baton_parts.app.go import go_command, cmd_go, withdraw  # noqa: E402,F401
from baton_parts.app.log import (  # noqa: E402,F401
    cmd_log, DIGEST_BACK, DIGEST_TIME, digest_list, first_arg, HOLD_EVENTS, hold_events, approval_digest, iso_seconds,
    log_wait, cut, read_fd, ok_runs)


def catalogue_files():
    """[(prefix, name, path)] of every baton list shows, in its order (kit, kind, project, user; then by name), and the notes
    of a place that cannot be read."""
    out, notes = [], []
    kits = set()
    for d in [B.KIT_ROOT] + [os.path.join(real, "batons") for real in dependent_roots()]:
        try:
            names = sorted(f[:-3] for f in os.listdir(d) if f.endswith(".sh") and KIT_RE.match(f[:-3]))
        except OSError:
            continue
        for name in names:
            if name in kits or name in KIT_ALIASES:
                continue
            try:
                kit = kit_path("kit:" + name, quiet=True)   # a lookup: on Windows a kit that refuses to run is still listed
            except B.Stop:
                continue
            kits.add(name)
            out.append(("kit", name, kit.path))
    out.sort(key=lambda x: x[1])
    out += [("kind", k, os.path.join(B.KINDS_REAL, k + ".sh")) for k in sorted(CALLABLE_KINDS)]
    for prefix in ("project", "user"):
        try:
            place = Kept(prefix + ":x")
        except B.Stop as e:
            if prefix == "user" or e.rc != NOINPUT:
                notes.append("%s: %s" % (prefix, esc(str(e))))
            continue
        try:
            names = sorted(f[:-3] for f in os.listdir(place.dir) if f.endswith(".sh") and KIT_RE.match(f[:-3])
                           and len(f[:-3]) <= KEPT_NAME_MAX)
        except OSError:
            continue
        out += [(prefix, name, os.path.join(place.dir, name + ".sh")) for name in names]
    return out, notes


from baton_parts.app.log import dependent_roots  # noqa: E402,F401


def catalogue():
    """[entry] of every baton: a dict of its prefix, name, path, header fields, sha256, label, marks and run count."""
    files, notes = catalogue_files()
    runs, by_sha, origin = ok_runs(), {}, {}
    kit_names = set(n for p, n, _f in files if p == "kit")
    entries = []
    for prefix, name, path in files:
        e = {"prefix": prefix, "name": name, "path": path, "marks": [], "sha": None}
        try:
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOCTTY", 0)
                         | O_BINARY)
            try:
                st = os.fstat(fd)
                if not stat.S_ISREG(st.st_mode):
                    continue
                data = read_fd(fd, KEPT_MAX + 1 if st.st_size <= KEPT_MAX else HEADER_READ)
            finally:
                os.close(fd)
        except OSError:
            continue
        if prefix == "kind":
            data = data.replace(b"__NAME__", name.encode("ascii"))
        head = data[:HEADER_READ].decode("utf-8", "replace")
        e["fields"] = parse_header(head.split("\n"))[0]
        if len(data) > KEPT_MAX or st.st_size > KEPT_MAX:
            e["marks"].append("too large")
        else:
            e["sha"] = sha256(data)
        e["runs"] = runs.get("%s:%s@%s" % (prefix, name, e["sha"]), 0) if e["sha"] else 0
        if prefix in ("kit", "kind"):
            e["label"] = "reviewed"
        else:
            pinned, by, newest, retired = pin_state(prefix, kept_records("user" if prefix == "user" else project_root()[1], name),
                                                    e["sha"] or "")
            e["label"] = kept_label(by) if pinned else "not kept on this machine"
            review = None
            if not pinned and not retired and prefix == "project" and e["sha"]:
                root, _key, git = project_root()
                if git and "blobs" not in origin:
                    origin["blobs"] = origin_blobs(root)
                review = reviewed_on((prefix, name, root, git), data, origin.get("blobs") or ())[0]
            if review:
                e["label"] = "reviewed on %s %s" % (esc(review[0]), esc(review[1]))
            elif not pinned:
                e["marks"].append("unpinned")
            if retired:
                e["marks"].append("retired")
            if not pinned and newest and newest["sha256"] != e["sha"]:
                e["marks"].append("changed since kept")
            if pinned and prefix == "project" and newest and newest["sha256"] != e["sha"]:
                e["marks"].append("older version")
            if name in kit_names or name in CALLABLE_KINDS:
                e["marks"].append("%s:%s exists: retire" % ("kit" if name in kit_names else "kind", name))
            if e["sha"]:
                e["pinned"] = pinned
                by_sha.setdefault(e["sha"], []).append(e)
            if prefix == "project" and e["sha"]:
                root, _key, git = project_root()
                if git and "blobs" not in origin:
                    origin["blobs"] = origin_blobs(root)
                if not review:
                    e["label"] += origin_note((prefix, name, root, git), data, origin.get("blobs"))
        f = e["fields"]
        stops = [w.strip() for w in f.get("Stops", (0, ""))[1].split(",") if w.strip()]
        e["signer"] = "auto" if stops == ["none"] else "owner"
        iface = f.get("Params", f.get("Usage", (0, "")))[1]
        e["iface"] = iface
        keys = [d.split("=", 1)[0] for d in iface.split()] if "Params" in f else re.findall(r"--([a-z][a-z0-9-]*)", iface)
        e["hay"] = " ".join([prefix + ":" + name, f.get("Purpose", (0, ""))[1]] + keys).lower()
        entries.append(e)
    for same in by_sha.values():                        # the same bytes under a second name: the pinned one is the original
        first = next((e for e in same if e["pinned"]), same[0])
        for e in same:
            if e is not first:
                e["marks"].append("copy of %s:%s" % (first["prefix"], first["name"]))
    return entries, notes


from baton_parts.app.log import list_line, list_entry, cmd_list  # noqa: E402,F401


# ── pack: keep a baton that ran right, retire one sha, move between places ─────────────────────────────────────────────────────
# A place's files and records are written under its lock, <state>/kept/<place key>/.lock, and a move holds the locks of both
# places: a flock, which the kernel drops with the process holding it, so a killed pack leaves only the lock file and never wedges
# the next one. A record's <seq> is taken by link(), which fails on a name that exists, as O_EXCL does: two writers never share
# one, and a reader never sees half a record. The file, the record, the log line and the owner: line are written with SIGTERM,
# SIGHUP and SIGINT held, so an interrupt cannot leave a keep its owner never hears of.
PACK_LOCK_WAIT = 30
from baton_parts.app.pack import SEQ_MAX, COPY_NAME, LOG_LOCK_WAIT  # noqa: E402,F401


def critical():
    return tuple(getattr(signal, n) for n in ("SIGTERM", "SIGHUP", "SIGINT") if hasattr(signal, n))   # Windows has no SIGHUP


def kit_names():
    """The names a kit (of sdlc or of a dependent plugin, an old kit name included) or a callable kind ships: a kept baton never
    takes one."""
    names = set(CALLABLE_KINDS) | set(KIT_ALIASES)
    for d in [B.KIT_ROOT] + [os.path.join(real, "batons") for real in dependent_roots()]:
        try:
            names.update(f[:-3] for f in os.listdir(d) if f.endswith(".sh"))
        except OSError:
            pass
    return names


from baton_parts.app.pack import owner_stops  # noqa: E402,F401


def owner_stop_of(t, sha):
    """In a sandbox, a project: keep stands on a `go` that stopped for the owner on these exact bytes instead of an ok run: a pod
    never gets the owner's signature, so the coordinator runs it after the PR merges. Bytes that declare no stop stand only on a
    stop logged in mode manual (the pod could not run them): they never ran, and the coordinator's `go` is their first run."""
    if not (in_sandbox() and t.kept.prefix == "project" and B.stops_of(t.text) is not None):
        return False
    return any(v.endswith("@" + sha) for v in owner_stops(manual=no_stop(t.text)))


def no_stop(text):
    """True when the Stops line declares no stop word (`none`, or nothing but commas), as Script.stops() reads it."""
    s = B.stops_of(text)
    return s is not None and not set(s.split(", ")) - {"none", ""}


from baton_parts.app.pack import ok_run_of, kept_by  # noqa: E402,F401


def stops_of(text):
    """The set of Stops words of a baton text as one value: sorted, `, `-joined (`none` alone stays `none`); None with no Stops."""
    f = parse_header(text.split("\n"))[0]
    if "Stops" not in f:
        return None
    return ", ".join(sorted(set(w.strip() for w in f["Stops"][1].split(",") if w.strip())))


HELD = PermissionError if WINDOWS else BlockingIOError   # what a lock another process holds raises when taken without waiting


def lock_file(path, wait):
    """The descriptor holding the lock of the lock file `path` (made 0600 when absent); unlock() gives it back. TimeoutError (an
    OSError) when another process still holds it after `wait` seconds. POSIX: flock. Windows: msvcrt's lock on byte 0, past the
    end of the empty file, tried again until the wait ends (msvcrt's own wait gives up after 10 s), as vibemaestro-brain's store
    lock; either ends with the process that holds it."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | O_BINARY, 0o600)
    deadline = time.monotonic() + wait
    while True:
        try:
            if WINDOWS:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except HELD:
            if time.monotonic() > deadline:
                os.close(fd)
                raise TimeoutError("another process holds the lock %s after %d s" % (path, wait))
            time.sleep(0.05)


from baton_parts.app.pack import place_lock, place_locks  # noqa: E402,F401


def unlock(fds):
    for fd in reversed(fds):
        if WINDOWS:                                     # given back before the close: Windows may drop a closed file's lock late
            try:
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        os.close(fd)


def write_record(key, name, rec):
    """Write a keep or retire record as <seq>.json, <seq> one above the highest present; the seq."""
    d = os.path.join(state_dir(), "kept", key, name)
    os.makedirs(d, mode=0o700, exist_ok=True)
    tmp = os.path.join(d, ".record.%d" % os.getpid())
    try:
        os.unlink(tmp)                                  # a leftover of a killed pack with the same pid
    except OSError:
        pass
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(rec, f, sort_keys=True)
        f.write("\n")
    try:
        while True:
            seqs = [int(n[:6]) for n in os.listdir(d) if re.match(r"[0-9]{6}\.json\Z", n)]
            seq = max(seqs or [0]) + 1
            if seq > SEQ_MAX:
                raise Stop(ENV, "pack: %s holds a record numbered %06d: no number is left", d, SEQ_MAX)
            path = os.path.join(d, "%06d.json" % seq)
            try:
                os.link(tmp, path)
                return seq
            except FileExistsError:
                continue                                # another writer took that number: the next one
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def place_fd(kept, create=True):
    """A descriptor of the place directory, reached one level at a time from its anchor (the project root, or the user's data
    directory) without following a link at any level; with `create`, a missing level is made there, mode 0755. A level that is a
    link or not a directory is Stop(USAGE); a project level another user owns, or others can write, is Stop(REFUSED)."""
    if kept.prefix == "project":
        anchor, parts = kept.root, (".vibemaestro", "batons")
    else:
        base = os.path.dirname(os.path.dirname(kept.dir))
        if create:
            os.makedirs(base, exist_ok=True)            # the user's data directory: outside the place, followed as given
        anchor, parts = os.path.realpath(base), ("vibemaestro", "batons")
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(anchor, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        for part in parts:
            made = False
            if create:
                try:
                    os.mkdir(part, 0o755, dir_fd=fd)
                    made = True
                except FileExistsError:
                    pass
            try:
                nfd = os.open(part, flags, dir_fd=fd)
            except OSError as e:
                if e.errno not in (errno.ELOOP, errno.ENOTDIR):
                    raise
                raise Stop(USAGE, "%s: %s in %s is a link or not a directory: a kept baton's place is never reached through a "
                                  "link", kept.word, part, anchor)
            os.close(fd)
            fd = nfd
            if made:
                os.fchmod(fd, 0o755)                    # the umask may leave it writable by its group: a loose place
            st = os.fstat(fd)
            if kept.prefix == "project" and (st.st_uid != os.getuid() or st.st_mode & 0o022):
                raise Stop(REFUSED, "%s: %s is owned by uid %d, mode %o: a project's place is yours and writable by you only",
                           kept.word, os.path.join(anchor, part), st.st_uid, stat.S_IMODE(st.st_mode))
            anchor = os.path.join(anchor, part)
        return fd
    except BaseException:
        os.close(fd)
        raise


def pack_put_file(kept, data):
    """Write the bytes to <place>/<name>.sh: a temporary file in the place directory, then a rename onto the name, both through
    the directory's descriptor, so a target that is a link is replaced, never followed."""
    fd = place_fd(kept)
    try:
        tmp = ".%s.sh.pack-%d" % (kept.name, os.getpid())
        try:
            os.unlink(tmp, dir_fd=fd)
        except OSError:
            pass
        f = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644, dir_fd=fd)
        try:
            try:
                os.fchmod(f, 0o644)
                view = memoryview(data)
                while view:
                    view = view[os.write(f, view):]
            finally:
                os.close(f)
            os.rename(tmp, kept.name + ".sh", src_dir_fd=fd, dst_dir_fd=fd)
        except BaseException:                           # a failed write or rename leaves no copy of the bytes behind
            try:
                os.unlink(tmp, dir_fd=fd)
            except OSError:
                pass
            raise
    finally:
        os.close(fd)


from baton_parts.app.pack import place_bytes, copy_holder  # noqa: E402,F401


def keep_refusal(t, sha, recs, ran):
    """The state refusals of a keep (rc 3), against the records and the files at this moment, under the place's lock; ran: an
    ok run of these bytes is in the log."""
    kept = t.kept
    if not ran and not owner_stop_of(t, sha):
        raise Stop(REFUSED, "pack: no ok run of these bytes (sha256 %s) in this machine's baton log: run them once with values "
                            "(go <path> key=…), then pack%s", sha, "; in a sandbox a baton packs as project: once go has "
                            "stopped for the owner on these bytes (exit 8; for Stops none, in mode manual)" if in_sandbox() and
                            t.kept.prefix == "project" and stops_of(t.text) is not None else "")
    other = copy_holder(kept, sha)
    if other is not None:
        raise Stop(REFUSED, "pack: these bytes (sha256 %s) are already kept as %s:%s: evolve that baton and keep its name, never "
                            "a copy (retire that sha first to keep them under another name)", sha[:12], kept.prefix, other)
    stops = stops_of(t.text)
    keeps = [r for _q, r in recs if is_keep(r)]
    if keeps and isinstance(keeps[-1].get("stops"), str):
        was, where = keeps[-1]["stops"], "its newest keep record"
    else:
        old = place_bytes(kept)
        was, where = (stops_of(old.decode("utf-8", "replace")) if old is not None else None), "the file in the place"
    if was is not None and was != stops:
        raise Stop(REFUSED, "pack: %s has Stops %s (%s), these bytes Stops %s: another Stops word makes another baton, under a "
                            "name of its own", kept.word, was, where, stops or "(none)")


def pack_facts(t, data, sha, old, prev, newest, ran=True):
    """The one line that tells what was kept, against the file it replaced. The Purpose (the file's text) comes last, so it cannot pose as the fields before it."""
    import difflib   # here, not at module level: the one definition that reads it
    def value(f, k):
        return [v for _n, v in f.get(k, [])] if k == "Expect" else f.get(k, (0, None))[1]
    b = t.text.split("\n")[t.header_end:]
    if old is None:
        changed, body = "(new)", "+%d" % (len(b) - (1 if t.text.endswith("\n") else 0))
    else:
        text = old.decode("utf-8", "replace")
        fields, end = parse_header(text.split("\n"))[:2]
        changed = ", ".join(k for k in HEADER_FIELDS + OPTIONAL_FIELDS if value(fields, k) != value(t.fields, k)) or "none"
        a = text.split("\n")[end:]
        add = rem = 0
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if op != "equal":
                rem, add = rem + i2 - i1, add + j2 - j1
        body = "+%d -%d" % (add, rem)
    was = ("was %s" % prev[:12] if prev is not None else "after retired %s" % newest["sha256"][:12] if newest is not None
           else "new")
    if old is not None and sha256(old) != prev:
        was += ", file %s" % sha256(old)[:12]
    return "kept %s (%s) — Stops %s — sha256 %s — changed: %s — body %s lines — not reviewed%s — Purpose: %s" % (
        esc(t.kept.word), was, esc(stops_of(t.text) or "(none)"), sha[:12], changed, body,
        "" if ran else " — not run: stop-list, the owner signs after merge" if not no_stop(t.text) else " — " + NEVER_RAN,
        cut(esc(t.field("Purpose")), 120))


def pack_target(t, data, sha):
    """Keep `data` as the target t (a Script of the target word over these bytes); the caller holds the place's lock. The state
    refusals, then the file, the keep record, the log line and what to tell. The file goes first: a pack cut before its record
    leaves bytes no record pins, which no call runs."""
    kept = t.kept
    recs = kept_records(kept.key, kept.name)
    ran = ok_run_of(sha)
    keep_refusal(t, sha, recs, ran)
    keeps = [r for _q, r in recs if is_keep(r)]
    newest = keeps[-1] if keeps else None
    prev = newest["sha256"] if newest is not None and pin_state(kept.prefix, recs, newest["sha256"])[0] else None
    old = place_bytes(kept)
    root = kept.root if kept.prefix == "project" else os.path.realpath(kept.dir)
    d, cwd, baton = state_dir(), os.path.realpath(os.getcwd()), "%s@%s" % (kept.word, sha)
    old_mask = sigmask("block", critical())
    try:
        if newest is not None and newest["sha256"] == sha and kept.pin(sha):
            restored = "" if old == data else "; the file held %s, restored to these bytes" % (
                "sha256 %s" % sha256(old)[:12] if old is not None else
                "a link or no regular file of at most 256 KiB" if os.path.lexists(kept.path) else "nothing")
            if old != data:
                pack_put_file(kept, data)
            log_event(d, event="pack", name=kept.word, script=sha[:12], result="already kept" + (" (restored)" if restored else ""),
                      dir=cwd, output=kept.path, baton=baton)
            line = "already kept %s sha256 %s, %s; no record written%s — Purpose: %s" % (
                esc(kept.word), sha[:12], kept_label(newest), restored, cut(esc(t.field("Purpose")), 120))
            say("%s%s", "owner: " if kept.prefix == "user" else "", line)   # relayed again: a keep cut before its line
                                                                            # still reaches the owner
            return
        if old != data:
            pack_put_file(kept, data)
        rec = {"place": kept.prefix, "root": root, "name": kept.name, "sha256": sha, "params": t.field("Params"),
               "stops": stops_of(t.text), "prev_sha256": prev, "kept_by": kept_by(), "kept_at": now_iso()}
        if not ran and no_stop(t.text):                 # kept on a mode-manual stop (keep_refusal): it never ran
            rec["never_ran"] = NEVER_RAN
        write_record(kept.key, kept.name, rec)
        log_event(d, event="pack", name=kept.word, script=sha[:12], result="kept", dir=cwd, output=kept.path, baton=baton)
        facts = pack_facts(t, data, sha, old, prev, newest, ran=ran)
        if kept.prefix == "user":
            say("owner: %s", facts)
        else:
            say("%s — the file is %s: commit it on your branch, the PR carries it", facts, kept.path)
    finally:
        sigmask("set", old_mask)


from baton_parts.app.pack import retire_locked  # noqa: E402,F401


def retire_source(src, sha):
    """Step 2 of a move: retire the source's sha, so a file restored later (git checkout, a backup) is not pinned again."""
    retire_locked(src.kept, sha)


from baton_parts.app.pack import remove_source, pack_place_word, cmd_pack  # noqa: E402,F401


def cmd_mode(rest):
    if not rest:
        m, src = mode_source()
        say("%s", m)                                    # stdout: the word alone, for a script that reads it
        old = unconfirmed_mode() if src == "default" else None
        if old:
            say("baton: mode %s: the mode file says %s, unconfirmed (written by an older version): the owner confirms it once "
                "with `%s mode %s`", m, old, entry_command(), old, out=sys.stderr)
        else:
            say("baton: mode %s from %s", m, B.SOURCES[src], out=sys.stderr)
        return OK
    if rest[0] in ("remotes", "trust", "untrust"):
        return cmd_remotes(rest)
    if len(rest) != 1 or rest[0] not in MODES:
        raise B.Stop(USAGE, "usage: baton.py mode [manual|auto]  |  mode remotes  |  mode trust|untrust <remote>")
    d = ensure_state()
    rid = owner_sets_mode(["mode"] + rest)              # the owner's dialog for this very command, or refused: mode unchanged
    old = read_mode()
    try:
        B.write_private(os.path.join(d, "mode"), "%s\ndialog %s\n" % (rest[0], rid))
    except OSError as e:
        raise B.Stop(ENV, "the mode cannot be written: %s", e.strerror or e)
    B.log_event(d, event="mode", mode=rest[0], result="%s->%s" % (old, rest[0]))
    say("mode %s (was %s)", rest[0], old)
    return OK

def cmd_remotes(rest):
    """mode remotes: print the owner's remote list. mode trust|untrust <remote>: add or remove one, in its canonical form. A
    mode change, so it takes the owner's dialog record, as the mode itself does."""
    usage = "usage: baton.py mode remotes  |  baton.py mode trust|untrust <remote>"
    if rest == ["remotes"]:
        for r in read_remotes() or ["(none): no remote's default branch stands in for a pin"]:
            say("%s", r)
        return OK
    if len(rest) != 2 or rest[0] == "remotes":
        raise B.Stop(USAGE, "%s", usage)
    canon = remote_canon(rest[1])
    if canon is None:
        raise B.Stop(USAGE, "mode %s: %s is not a network remote (https://host/path, ssh://host/path, git@host:path or host/path, "
                          "the host with a dot): a local path or a file: URL is never on the list%s", rest[0], rest[1],
                   "; a URL ending in /.git is never on the list: set origin to the plain URL" if
                   rest[0] == "trust" and rest[1].rstrip("/").endswith("/.git") else "")
    if not plain_remote(rest[1]):
        raise B.Stop(USAGE, "mode %s: name the remote without a user or token before @ (as %s): the owner's dialog shows what is "
                          "written", rest[0], canon)
    rid = owner_sets_mode(["mode"] + rest)
    have = read_remotes()
    if (canon in have) == (rest[0] == "trust"):
        say("%s %s; nothing changed", canon, "is already on the list" if rest[0] == "trust" else "is not on the list")
        return OK
    new = have + [canon] if rest[0] == "trust" else [r for r in have if r != canon]
    d = ensure_state()
    try:
        B.write_private(remotes_path(), "".join(r + "\n" for r in new) + "dialog %s\n" % rid)
    except OSError as e:
        raise B.Stop(ENV, "the remote list cannot be written: %s", e.strerror or e)
    B.log_event(d, event="mode", result="%s %s" % (rest[0], canon))
    say("%s %s; the remote list: %s", "trusted" if rest[0] == "trust" else "untrusted", canon, ", ".join(new) or "(none)")
    return OK

# ── permissions: the owner's Claude Code rules for baton (printed and checked, never written) ──────────────────────────────────
# Claude Code (2.1.x) decides a Bash call by its rules: deny, then ask, then allow, the first match wins, in every settings scope
# combined. A rule ending in `:*` is a literal prefix (the command, or the command and a space); another rule with an unescaped
# `*` is a wildcard where `*` is any text, `/` and spaces included; any other rule is the exact command. The rules name the
# launcher, a fixed path no upgrade moves.
from baton_parts.app.permissions import (  # noqa: E402,F401
    ALLOWED_SUBS, SEAL_PROBE, RULE_RE, VERSIONED, ATTRIBUTION_OFF, claude_config_dir, linked_home, plugins_home, TEXT_LAUNCHER, launcher_path)


def launcher_text():
    """The launcher for this machine: the plugin's copy with its Claude Code directory and state base written in, so no
    variable can point the installed launcher at other files."""
    with open(LAUNCHER, encoding="utf-8") as f:
        text = f.read()
    for name, value in (("CLAUDE_DIR", plugins_home()), ("STATE_HOME", os.path.dirname(os.path.dirname(state_dir())))):
        line = "%s = None    # set by --install-launcher" % name
        if text.count(line) != 1:
            raise Stop(ENV, "the plugin's launcher has no line %s", repr(line))
        text = text.replace(line, "%s = %r" % (name, value))
    return text


from baton_parts.app.permissions import (  # noqa: E402,F401
    launcher_current, registry_other, other_line, LAUNCHER_PROBE, launcher_refuses, tilde_launcher, entry_command)


# The ask rules of the block before the anchored ones: a leading `*` matched any command that only mentioned the words (a printf, a heredoc, a
# commit message). `permissions --check` names each one, and kit:permissions-upgrade swaps exactly these for owner_asks().
OLD_ASKS = ("Bash(*baton* sign --by owner*)",) + tuple(
    "Bash(*%s%s mode *)" % (prog, q) for prog in ("baton.py", "/baton") for q in ("", '"', "'"))
from baton_parts.app.permissions import (  # noqa: E402,F401
    OLD_ASK_FINDING, OLD_ASK_KIT, OWNER_SUBS, spellings, home_spellings, owner_programs, owner_asks, snippet, SCOPE_RANK,
    attribution_warnings, wildcard_re, has_wildcard, bash_matches, glob_re, path_matches)


def settings_sources():
    """(label, path) of every settings file Claude Code combines, for the project of the working directory."""
    out = []
    if WINDOWS:
        out += [("managed", p) for p in WINDOWS_MANAGED]
    elif sys.platform == "darwin":
        out.append(("managed", "/Library/Application Support/ClaudeCode/managed-settings.json"))
    else:
        out.append(("managed", "/etc/claude-code/managed-settings.json"))
    out.append(("user", os.path.join(claude_config_dir(), "settings.json")))
    proj = os.environ.get("CLAUDE_PROJECT_DIR", "")
    if not os.path.isabs(proj):
        try:
            proj = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                                  timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            proj = ""
    proj = proj or os.getcwd()
    out.append(("project", os.path.join(proj, ".claude", "settings.json")))
    out.append(("project local", os.path.join(proj, ".claude", "settings.local.json")))
    return out


from baton_parts.app.permissions import (  # noqa: E402,F401
    RULES_READ, load_rules, read_rules, decide, owner_probe_programs, owner_probes, mode_probes, mention_probes,
    STALE_ALLOW_KIT, stale_allows, perm_findings, baton_rules_present, fix_hint, launcher_line, session_warning,
    cmd_permissions)
COMMANDS = {"new": cmd_new, "check": cmd_check, "rehearse": cmd_rehearse, "sign": cmd_sign, "run": cmd_run, "go": cmd_go,
            "list": cmd_list, "pack": cmd_pack, "log": cmd_log, "mode": cmd_mode, "permissions": cmd_permissions, "grant": cmd_grant,
            "queue": cmd_queue}


from baton_parts.app.cli import SafeOut, help_topic  # noqa: E402,F401

def main(argv):
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name) or open(os.devnull, "w")   # None when the descriptor was closed (`>&-`)
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
        setattr(sys, name, SafeOut(stream))
    for sig in critical()[:-1]:                         # SIGTERM, and SIGHUP where there is one
        if signal.getsignal(sig) is not signal.SIG_IGN:  # `nohup` keeps SIGHUP ignored
            signal.signal(sig, _on_term)
    if argv[:1] == ["help"] and len(argv) > 1:
        return help_topic(argv[1:])
    if not argv or argv[0] in ("-h", "--help", "help"):
        say(__doc__.strip(), out=sys.stdout if argv else sys.stderr)
        if argv:
            say("\nTopics (baton.py help <topic>, the reference files next to the batonrun skill): %s", ", ".join(HELP_TOPICS))
        return OK if argv else USAGE
    fn = COMMANDS.get(argv[0])
    if fn is None:
        say("baton: unknown command %s (one of: %s)", repr(argv[0]), ", ".join(COMMANDS), out=sys.stderr)
        return USAGE
    try:
        try:
            return fn(list(argv[1:]))
        finally:
            drop_copies()
    except Stop as e:
        say("baton: %s", e.text, out=sys.stderr)
        return e.rc
    except (KeyboardInterrupt, Interrupted):
        if RUN["consumed"]:
            say("baton: interrupted after the signature was used: the state is unknown, tell the owner", out=sys.stderr)
            return UNKNOWN
        say("baton: interrupted before any run phase; nothing ran", out=sys.stderr)
        return REFUSED
    except Exception as e:                              # never a traceback with rc 1, which means "fails check"
        say("baton: unexpected %s: %s", type(e).__name__, e, out=sys.stderr)
        return ENV


# The definitions that left this file live in baton_parts/ (domain/: values and decisions, no handle, no input or output;
# app/: the rest), imported above under the names they had here. The load hands each module of the package what it reads
# of this file and cannot import: this copy's handle, the names kept here that it reads bare, the names of modules that
# load after it. The modules of the package are one per process: they read the copy of this file loaded last.
from baton_parts.app import (  # noqa: E402
    script as _script, bound_values as _bound_values, phases as _phases, claude as _claude, dialog as _dialog, queue as _queue,
    grants as _grants, window as _window, commands as _commands, go as _go, log as _log, pack as _pack,
    permissions as _permissions, cli as _cli, winproc as _winproc)
_winproc.B = B
_winproc.Unread = Unread
if WINDOWS:                                             # every program from PATH, never the working directory (winproc)
    path_programs()
_script.B = B
_script.state_dir = state_dir
_bound_values.B = B
_bound_values.ensure_state = ensure_state
_bound_values.simple_commands = simple_commands
_bound_values.staleness = staleness
_bound_values.state_dir = state_dir
_phases.B = B
_claude.B = B
_claude.ROLE_ENV = ROLE_ENV
_claude.SANDBOX_ENV = SANDBOX_ENV
_claude.answerers = answerers
_claude.entry_command = entry_command
_dialog.B = B
_dialog.Script = Script
_dialog.approval_body = approval_body
_dialog.approval_lines = approval_lines
_dialog.bash_matches = bash_matches
_dialog.claude_config_dir = claude_config_dir
_dialog.decide = decide
_dialog.item_digest = item_digest
_dialog.item_in_run = item_in_run
_dialog.item_lines = item_lines
_dialog.launcher_path = launcher_path
_dialog.load_item = load_item
_dialog.load_rules = load_rules
_dialog.mode_probes = mode_probes
_dialog.owner_probes = owner_probes
_dialog.queue_why = queue_why
_dialog.signature_lines = signature_lines
_dialog.tilde_launcher = tilde_launcher
_dialog.unused_signature = unused_signature
_queue.B = B
_queue.Script = Script
_queue.entry_command = entry_command
_queue.iso_seconds = iso_seconds
_grants.B = B
_grants.approval_body = approval_body
_grants.base_stops = base_stops
_grants.load_grant = load_grant
_grants.stops_dropped = stops_dropped
_grants.stops_problem = stops_problem
_window.B = B
_window.run_floor = run_floor
_window.iso_seconds = iso_seconds
_commands.B = B
_commands.Script = Script
_commands.check_script = check_script
_commands.header_summary = header_summary
_commands.kit_names = kit_names
_commands.window_cover = window_cover
_commands.COPY_NAME = COPY_NAME
_commands.Held = Held
_commands.entry_command = entry_command
_go.B = B
_go.Script = Script
_go.check_script = check_script
_go.window_cover = window_cover
_go.entry_command = entry_command
_log.B = B
_log.load_grant = load_grant
_pack.B = B
_pack.Script = Script
_pack.check_script = check_script
_pack.kit_names = kit_names
_permissions.B = B
_cli.B = B


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
