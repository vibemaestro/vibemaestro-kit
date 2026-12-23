"""The project's `.vibemaestro/brain.json`: reading it, the caps and sizes it sets, its notes; the clock and a file put in place."""
import contextlib
import datetime
import json
import os
import re
import stat
import time

from brain_store_parts.domain.limits import CONFIG_FILE, DEFAULT_CAPS, LEDGER_DEFAULTS, left_cap_notes
from brain_store_parts.app.textguard import printable
from brain_store_parts.app.places import _git, bound, shell_dir

# Set by brain_store.py when it loads: its handle and the names kept there that these read.
Refused = None
S = None
read_config = None

LEDGER_RANGES = {"promote_held": (1, 100), "promote_sessions": (1, 100), "promote_days": (0, 365), "promote_clean_days": (0, 365),
                 "drift_broke": (1, 100), "drift_sessions": (1, 100), "drift_checks": (1, 100), "drift_one_in": (1, 100),
                 "drift_days": (1, 365), "dormant_days": (1, 365)}
_PROJECT = []
_ROOT = []                                          # [the config root, doctor's notes on it]
_CONF = {}


def use_project(path):
    """The hooks name the session's project (CLAUDE_PROJECT_DIR); the CLI finds it from the session's record, else its cwd."""
    _PROJECT[:] = [path]
    _ROOT[:] = []


def config_root():
    """Where the session's config lives, resolved once per process (`main_tree`)."""
    if not _ROOT:
        base = _PROJECT[0] if _PROJECT else (bound() or {}).get("project")
        notes = []
        _ROOT[:] = [main_tree(base or shell_dir(), notes), notes]
    return _ROOT[0]


def main_tree(cwd, notes=None):
    """The work tree whose config every worktree of `cwd`'s repository reads: `cwd`'s own top level, unless it is a linked
    worktree (its git directory is not the common one) or a git directory; then the work tree the common directory names
    (`core.worktree`, as a submodule's does), else the parent of a common directory named `.git`, else the directory that holds
    a bare repository, else its own top level: git records no main work tree for a git directory kept apart. Not in git: `cwd`
    itself. A tree that reads its own file while its brain log is shared with another's adds a line for doctor to `notes`."""
    top = _git(cwd, "rev-parse", "--show-toplevel")
    gd = _git(cwd, "rev-parse", "--git-dir")
    cd = _git(cwd, "rev-parse", "--git-common-dir")
    if not (gd and cd):
        return os.path.realpath(cwd) if os.path.isdir(cwd) else cwd
    gd, cd = os.path.realpath(os.path.join(cwd, gd)), os.path.realpath(os.path.join(cwd, cd))
    note = notes.append if notes is not None else (lambda _: None)
    if top and gd == cd:                            # the main work tree, or one with its own git directory
        if os.path.basename(cd) == ".git" and os.path.dirname(cd) != os.path.realpath(top):
            note("%s is read from this work tree only, yet its brain log is shared with %s, whose .git this one links to: "
                 "keep the same file in both" % (CONFIG_FILE, os.path.dirname(cd)))
        return top
    wt = _git(cwd, "--git-dir=" + cd, "config", "--get", "core.worktree")
    if wt:
        return os.path.realpath(os.path.join(cd, wt))
    if os.path.basename(cd) == ".git":
        return os.path.dirname(cd)
    if _git(cwd, "--git-dir=" + cd, "rev-parse", "--is-bare-repository") == "true":
        return os.path.dirname(cd)
    note("%s is read from this work tree only, yet its brain log is shared with every work tree of %s: git records no main "
         "work tree for a git directory kept apart; keep the same file in each" % (CONFIG_FILE, cd))
    return top or os.path.realpath(cwd)


def read_ledger(c, out):
    """The `ledger` object's thresholds into `out["ledger"]` (brain_ledger.DEFAULTS for each key left out): an unknown key warns,
    a wrong value is an error, as for the caps."""
    if "ledger" not in c:
        return
    if not isinstance(c["ledger"], dict):
        out["errors"].append("ledger must be an object of thresholds")
        return
    for k in sorted(c["ledger"]):
        v = c["ledger"][k]
        if k not in LEDGER_DEFAULTS:
            out["warnings"].append("unknown key ledger.%s (ignored)" % printable(json.dumps(k))[:40])
        elif isinstance(v, int) and not isinstance(v, bool) and LEDGER_RANGES[k][0] <= v <= LEDGER_RANGES[k][1]:
            out["ledger"][k] = v
        else:
            out["errors"].append("ledger.%s must be an integer from %d to %d" % ((k,) + LEDGER_RANGES[k]))


def conf():
    """The configuration of the session's project, read once per process."""
    root = config_root()
    if root not in _CONF:
        _CONF[root] = read_config(root)
    return _CONF[root]


def cap(letter):
    return conf()["caps"].get(letter, DEFAULT_CAPS.get(letter, 1))


def quote_max():
    return conf()["quote_max"]


def untouched_days(letter):
    """Days an item of `letter` goes untouched before it is marked; None for a letter never marked (the left brain, a focus)."""
    return conf()["untouched"].get(letter)


def check_config():
    """A write refuses (rc 1) while the configuration holds a wrong value; a read never does."""
    c = conf()
    if c["errors"]:
        raise Refused(1, "%s: %s; writes are refused until it is fixed (`brain doctor` shows it)"
                      % (CONFIG_FILE, "; ".join(c["errors"])))


def config_notes():
    """The warnings a write prints on stderr: unknown keys, and each left cap off its default."""
    c = conf()
    return ["%s: %s" % (CONFIG_FILE, w) for w in c["warnings"]] + left_cap_notes(c)


def config_line():
    """String 1's line while the configuration has a warning, an error or a left cap off its default; None otherwise."""
    c = conf()
    parts = []
    if c["errors"]:
        parts.append("%d error%s, defaults used and writes refused" % (len(c["errors"]), "" if len(c["errors"]) == 1 else "s"))
    if c["warnings"]:
        parts.append("%d warning%s" % (len(c["warnings"]), "" if len(c["warnings"]) == 1 else "s"))
    if c["left"]:
        parts.append(", ".join("left cap %s %d (default %d)" % x for x in c["left"]) + " is the owner's decision")
    return ("brain config: %s: brain doctor" % "; ".join(parts))[:300] if parts else None


def ensure_dir(d):
    """Create the state directory and `asked/`; every directory created from `vibemaestro/` down is 0700, and the brain's own
    (the root, the state directory, `asked/`) are put back to 0700 when an earlier build left them open. Windows has no mode to
    put back: there the brain's own are refused (Refused 1) unless they are this account's alone (private)."""
    root = S.state_root()
    for p in (os.path.dirname(root), root, d, os.path.join(d, "asked")):
        if os.path.isdir(p):
            st_ = os.lstat(p)
            if (not S.WINDOWS and p != os.path.dirname(root) and stat.S_ISDIR(st_.st_mode) and st_.st_uid == os.getuid()
                    and st_.st_mode & 0o077):
                os.chmod(p, 0o700)
        else:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            try:
                os.mkdir(p, 0o700)
                os.chmod(p, 0o700)
            except FileExistsError:
                pass
        if S.WINDOWS and p != os.path.dirname(root):  # checked before anything is made inside it
            S.private(p)


def test_pause():
    """BRAIN_TEST_PAUSE_MS, honoured only with BRAIN_TEST=1 and capped at 2,000 ms: makes the lock test deterministic."""
    if os.environ.get("BRAIN_TEST") != "1":
        return
    try:
        ms = min(int(os.environ.get("BRAIN_TEST_PAUSE_MS", "0")), 2000)
    except ValueError:
        return
    if ms > 0:
        time.sleep(ms / 1000.0)


def replace(src, dst):
    """os.replace; on Windows tried again for up to a second while another process has `dst` open (PermissionError: a reader,
    or an antivirus scan, that opened it without letting it be renamed over)."""
    for _ in range(50 if S.WINDOWS else 0):
        try:
            return os.replace(src, dst)
        except PermissionError:
            time.sleep(0.02)
    return os.replace(src, dst)


def now_iso(t=None):
    return datetime.datetime.fromtimestamp(time.time() if t is None else t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_ISO = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:Z|\+00:00)")


def parse_iso(s):
    m = _ISO.fullmatch(s) if isinstance(s, str) else None
    if m:                                           # the form the brain writes, read without strptime (a bundle holds many)
        with contextlib.suppress(ValueError):
            return datetime.datetime(*(int(x) for x in m.groups()), tzinfo=datetime.timezone.utc).timestamp()
    try:
        d = datetime.datetime.strptime(s.replace("+00:00", "Z"), "%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, AttributeError):
        return None
    return d.replace(tzinfo=datetime.timezone.utc).timestamp()
