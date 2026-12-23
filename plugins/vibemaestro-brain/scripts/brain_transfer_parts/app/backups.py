"""The owner's backups: the place, its checks, and the owner's line for it."""
import contextlib
import os
import re
import stat

import brain_store as s

from brain_transfer_parts.app.building import within

BACKUP_LOCK = "backup.lock"
BACKUP_KEEP = 30                    # bundles of this project kept in the place, the newest
BACKUP_EVERY = 24                   # hours between two backups, unless the owner named another interval
BACKUP_NAME = re.compile(r"(?P<name>[A-Za-z0-9._-]{1,40})-(?P<key>[0-9a-f]{12})-(?P<t>[0-9]{8}T[0-9]{6}Z)-s(?P<seq>[0-9]{1,9})"
                         r"\.brain\.json")


def place_problem(place, project=None):
    """Why `place` cannot hold this project's backups, None when it can: an absolute path, an existing directory and not a
    symlink, owned by this account, with no access for group or others, outside every git work tree and git directory (so
    never a repository, the kit's public export included), the project's work tree and the brain's state root."""
    if not isinstance(place, str) or not os.path.isabs(place):
        return "it is not an absolute path"
    plain = place.replace("/", os.sep)              # Windows: Git Bash hands a path over as C:/…, the same path
    if os.path.normpath(plain) != (plain.rstrip(os.sep) or os.sep) or place.startswith("//"):
        return "name it plainly, with no `.`, `..` or `//` (the system and a lexical reading could part at a link)"
    place = os.path.normpath(place)                 # `link/` would make lstat follow the link
    try:
        st_ = os.lstat(place)
    except OSError:
        return "it does not exist"
    if stat.S_ISLNK(st_.st_mode):
        return "it is a symlink: name the directory itself"
    if not stat.S_ISDIR(st_.st_mode):
        return "it is not a directory"
    if s.WINDOWS:                                   # no mode: its owner and access list, as the brain's own directories
        try:
            why = s.access_problem(place)
        except OSError as e:
            why = "its owner and access list cannot be read (%s)" % e
        if why:
            return why
    elif st_.st_uid != os.getuid():
        return "it is not this account's"
    elif st_.st_mode & 0o077:
        return "group or others can use it (mode %04o): chmod 700 makes it private" % (st_.st_mode & 0o7777)
    if "true" in (s._git(place, "rev-parse", "--is-inside-work-tree"), s._git(place, "rev-parse", "--is-inside-git-dir")):
        return "it lies in a git repository: a backup never goes where a commit could publish it"
    roots = [r for r in (s.project_root(project) if project else s.project_root(), s.config_root()) if r]
    if any(within(place, r) for r in roots):
        return "it lies in the project's work tree"
    if within(place, s.state_root()):
        return "it lies in the brain's state root, the thing it backs up"
    return None


def backup_args(ns):
    """(place or "off", hours) of `brain owner backup`: an absolute directory with plain characters, or `off`; `--every` is
    whole hours from 1 to 720, 24 when left out; anything else is a usage error (rc 64)."""
    place, every = ns.place, getattr(ns, "every", None)
    if place == "off":
        if every is not None:
            raise s.Refused(64, "brain owner backup off takes no --every")
        return place, None
    if not os.path.isabs(place):
        raise s.Refused(64, "brain owner backup DIR (an absolute path) [--every HOURS], or brain owner backup off")
    s.check_text("place", place)
    c = '"' if '"' in place else s.quote_like(place)
    if c:
        raise s.Refused(1, "the place holds U+%04X, a quote or a character that passes for one: the dialog quotes it" % ord(c))
    hours = BACKUP_EVERY if every is None else int(every) if every.isascii() and every.isdigit() else 0
    if not 1 <= hours <= 720:
        raise s.Refused(64, "--every takes hours, from 1 to 720")
    return place, hours


def owner_backup_line(d, ns, project=None):
    """guard-owner's line for `brain owner backup`: the place checked first, so the owner never approves a refused one."""
    place, hours = backup_args(ns)
    if place == "off":
        conf = s.backup_conf(d)
        if conf is None:
            raise s.Refused(1, "no backup place is named: nothing to stop")
        return 'Stop backing up this project\'s brain (it went to "%s")' % conf["dir"]
    why = place_problem(place, project)
    if why:
        raise s.Refused(1, "the backup place is refused: %s" % why)
    return ('Back up this project\'s brain to "%s" every %d h (a private directory: %s, outside every git work tree)'
            % (place, hours, "yours alone" if s.WINDOWS else "yours, mode 0700"))


def owner_backup(args, ns):
    """`brain owner backup DIR [--every HOURS]` or `off`: the owner names (or stops) the private place of this project's
    backups, with a fresh record of the dialog; kept in the state directory, never in the log."""
    s.check_caller()
    place, hours = backup_args(ns)
    d = s.state_dir()
    with s.locked(d):
        _, ops = s.verify(d)
        rec, path = s.take_record(d, args, s.fold(ops))
        if place == "off":
            conf = s.backup_conf(d)
            if conf is None:
                raise s.Refused(1, "no backup place is named: nothing to stop")
            os.unlink(os.path.join(d, s.BACKUP_FILE))
            msg = "backups stopped (they went to %s)" % conf["dir"]
        else:
            why = place_problem(place)
            if why:
                raise s.Refused(1, "the backup place is refused: %s" % why)
            s._write_file(os.path.join(d, s.BACKUP_FILE), s.dumps({"dir": os.path.normpath(place), "every": hours,
                                                              "named": s.now_iso(), "record": rec["id"]}) + "\n")
            last = s.backup_last(d)
            if last["failed"]:                      # a failure was the old place's: the new one has not failed
                s._write_file(os.path.join(d, s.BACKUP_LAST), s.dumps(dict(last, failed=None)) + "\n")
            msg = ("this project's brain is backed up to %s every %d h; one is due now (`brain backup`, or the next "
                   "SessionStart starts it)" % (os.path.normpath(place), hours))
        with contextlib.suppress(OSError):
            os.unlink(path)
    s.episode_line(d, s.session_id(), "backup-place", every=hours)
    return msg
