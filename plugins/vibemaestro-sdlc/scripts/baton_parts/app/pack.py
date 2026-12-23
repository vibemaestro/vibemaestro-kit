"""pack: keep a baton that ran right, retire one sha, move between places."""
import os
import re

from baton_parts.domain.constants import (
    BAD_SCRIPT, ENV, KEPT_MAX, KEPT_NAME_MAX, KIT_RE, LOG_FIELDS, NOINPUT, NOT_ON_WINDOWS, OK, REFUSED, UNKNOWN, USAGE, WORD_RE)
from baton_parts.app.interrupt import Interrupted
from baton_parts.app.printing import esc, now_iso, say, sha256
from baton_parts.app.script import Kept, is_keep, is_retire, kept_records, place_of
from baton_parts.app.phases import ensure_state, print_problems, state_dir
from baton_parts.app.claude import in_sandbox
from baton_parts.app.log import ok_runs

# Set by baton.py when it loads (by the copy loaded last): its handle and the names kept there that this module reads bare.
B = None
Script = None
check_script = None
kit_names = None

SEQ_MAX = 999999
COPY_NAME = re.compile(r"-(?:v[0-9]+|[0-9a-f]{7,})-*\Z")       # the names a copy takes: evolve a baton, never copy it
LOG_LOCK_WAIT = 10


def owner_stops(manual=False):
    """The `baton` field of each `go` line that stopped for the owner in a sandbox (result `owner`: the baton's Stops list, or a
    session script held only by mode manual), from this machine's log.tsv; with manual, only the lines logged in mode manual."""
    out = set()
    try:
        with open(os.path.join(state_dir(), "log.tsv"), encoding="utf-8", errors="backslashreplace", newline="") as f:
            for ln in f:
                v = ln.rstrip("\n").split("\t")
                if len(v) == len(LOG_FIELDS) and v[1] == "go" and v[9] == "owner" and (not manual or v[8] == "manual"):
                    out.add(v[-1])
    except OSError:
        pass
    return out


def ok_run_of(sha):
    """True when this machine's baton log holds an ok run of these exact bytes, under any id (scratch@, project:, user:).
    Nothing else is read: not the keep records, not the file, not a log anywhere else."""
    return any(v.endswith("@" + sha) for v in ok_runs())


def kept_by():
    """Who keeps it: the session, the seat and the intent, each only when it is a valid `name` value; `local` when none is."""
    parts = {}
    for key, var in (("session", "CLAUDE_CODE_SESSION_ID"), ("seat", "SEAT"), ("intent", "INTENT_SLUG")):
        v = os.environ.get(var, "")
        if WORD_RE["name"].match(v):
            parts[key] = v
    return parts or "local"


def place_lock(key):
    """The descriptor holding the lock of one place; unlock() releases it. Stop(ENV) after PACK_LOCK_WAIT seconds."""
    d = os.path.join(ensure_state(), "kept", key)
    os.makedirs(d, mode=0o700, exist_ok=True)
    path = os.path.join(d, ".lock")
    try:
        return B.lock_file(path, B.PACK_LOCK_WAIT)
    except TimeoutError:
        raise B.Stop(ENV, "pack: another pack or retire in %s holds its lock %s after %d s; a lock ends with the process "
                        "that holds it, so that one is still running: wait for it, then run this again", key, path, B.PACK_LOCK_WAIT)


def place_locks(*keys):
    """The locks of these places, taken in one order (sorted), so two moves the opposite way cannot hold one each."""
    fds = []
    try:
        for key in sorted(set(keys)):
            fds.append(place_lock(key))
    except BaseException:
        B.unlock(fds)
        raise
    return fds


def place_bytes(kept):
    """The bytes of <place>/<name>.sh as they are (None when absent, a link, not a regular file or too large)."""
    try:
        return B.read_capped(kept.path, KEPT_MAX)[0]
    except (OSError, ValueError):
        return None


def copy_holder(kept, sha):
    """Another name of the same place that holds these bytes: a keep record of it names them, or its file holds them, and no
    later record of it retires them (a retire frees them). None when no other name does."""
    names = set()
    for d in (kept.dir, os.path.join(state_dir(), "kept", kept.key)):
        try:
            names.update(n[:-3] if n.endswith(".sh") else n for n in os.listdir(d))
        except OSError:
            pass
    for name in sorted(n for n in names - {kept.name} if KIT_RE.match(n) and len(n) <= KEPT_NAME_MAX):
        recs = kept_records(kept.key, name)
        naming = [r for _q, r in recs if (is_keep(r) and r["sha256"] == sha) or (is_retire(r) and r["retired"] == sha)]
        retired = bool(naming) and is_retire(naming[-1])
        if retired:
            continue
        if any(is_keep(r) and r["sha256"] == sha for _q, r in recs):
            return name
        try:
            data = B.read_capped(os.path.join(kept.dir, name + ".sh"), KEPT_MAX)[0]
        except (OSError, ValueError):
            continue
        if sha256(data) == sha:
            return name
    return None


def retire_locked(kept, sha):
    """Write a retire record of sha for the kept baton (the caller holds the place's lock); False when the newest record naming
    sha is already a retire. Stop(NOINPUT) when no keep record of the name names sha."""
    naming = [r for _q, r in kept_records(kept.key, kept.name)
              if (is_keep(r) and r["sha256"] == sha) or (is_retire(r) and r["retired"] == sha)]
    if not naming:
        raise B.Stop(NOINPUT, "pack --retire: no keep record of %s names sha256 %s", kept.word, sha)
    if is_retire(naming[-1]):
        return False
    B.write_record(kept.key, kept.name, {"retired": sha, "kept_by": kept_by(), "kept_at": now_iso()})
    B.log_event(state_dir(), event="retire", name=kept.word, script=sha[:12], result="retired",
              dir=os.path.realpath(os.getcwd()), output=kept.path, baton="%s@%s" % (kept.word, sha))
    return True


def remove_source(src, sha):
    """Step 3 of a move: remove the source file, through its place's descriptor, only while it still holds the bytes moved."""
    now = place_bytes(src.kept)
    if now is None:
        return
    if sha256(now) != sha:
        raise B.Stop(REFUSED, "pack: %s changed while pack ran (sha256 %s now): it is left in place; the target holds the bytes "
                            "read, and their sha %s is retired at the source", src.word, sha256(now)[:12], sha[:12])
    fd = B.place_fd(src.kept, create=False)
    try:
        os.unlink(src.kept.name + ".sh", dir_fd=fd)
    finally:
        os.close(fd)


def pack_place_word(word, what, new=True):
    """(place, name, word) of a target or --retire word: project:<name> or user:<name>; a new keep (new) also takes no name a kit
    or kind ships and no copy name (a retire may: a later kit release can ship a name a kept baton has). In a sandbox a new keep
    of a bare name is project:<name>, and user: is refused: a pod's library is lost with the pod. Stop(USAGE) otherwise."""
    if ":" not in word and new and in_sandbox():
        say("pack: %s names no place: keeping it as project: (a sandbox keeps to project:)", word)
        word = "project:" + word
    if ":" not in word:
        raise B.Stop(USAGE, "pack: name the place of %s: project:%s or user:%s (a pack always names its place)", word, word, word)
    place = place_of(word)
    if place not in ("project", "user"):
        raise B.Stop(USAGE, "pack: %s is %s: a %s is project:<name> or user:<name>; kits and kinds ship in the plugin", word,
                   "a path" if place is None else "a %s: name" % place, what)
    name = word.split(":", 1)[1]
    if place == "user" and new and in_sandbox():
        raise B.Stop(USAGE, "pack: %s: a sandbox keeps to project: (a pod's library is lost with the pod): use project:%s, and the "
                          "PR carries it", word, name)
    if not KIT_RE.match(name) or len(name) > KEPT_NAME_MAX:
        raise B.Stop(USAGE, "pack: %s: a kept baton is named by lower-case letters, digits and '-', at most %d characters", word,
                   KEPT_NAME_MAX)
    if not new:
        return place, name, word
    if name in kit_names():
        raise B.Stop(USAGE, "pack: %s: kit:%s or kind:%s already ships that name; choose another", word, name, name)
    if COPY_NAME.search(name):
        raise B.Stop(USAGE, "pack: %s ends like a copy's name (-v<digits> or -<7 or more hex>): evolve the baton in place and "
                          "keep its name", word)
    return place, name, word


def cmd_pack(rest):
    """pack <source> <place>:<name>: keep a scratch baton that ran right, or move a kept one to the other place.
    pack --retire <place>:<name> <sha256>: unpin one sha."""
    usage = "usage: baton.py pack <source> <project|user>:<name>  |  baton.py pack --retire <project|user>:<name> <sha256>"
    if B.WINDOWS:
        raise B.Stop(ENV, NOT_ON_WINDOWS, "pack")
    try:
        if rest[:1] == ["--retire"]:
            if len(rest) != 3 or not WORD_RE["sha256"].match(rest[2]):
                raise B.Stop(USAGE, "%s (the sha256 is 64 lower-case hex)", usage)
            pack_place_word(rest[1], "baton to retire", new=False)
            kept = Kept(rest[1])
            fds = place_locks(kept.key)
            try:
                done = retire_locked(kept, rest[2])
            finally:
                B.unlock(fds)
            say("%s: %s sha256 %s; %s", "retired" if done else "already retired", kept.word, rest[2], "the file stays, and a "
                "later pack of these bytes pins them again" if done else "nothing written")
            return OK
        if len(rest) != 2 or rest[0].startswith("-"):
            raise B.Stop(USAGE, "%s", usage)
        source, word = rest
        word = pack_place_word(word, "target")[2]
        src = None
        if place_of(source) in ("kit", "kind"):
            raise B.Stop(USAGE, "pack: %s is plugin code: the source is a scratch path, or project:<name> or user:<name> to move", source)
        if place_of(source) is not None:
            if source.split(":", 1)[0] == word.split(":", 1)[0]:
                raise B.Stop(USAGE, "pack: %s and %s are in one place: a move goes between project: and user:; a baton keeps its "
                                  "name (evolve it in place)", source, word)
            src = Script(source, pin=False)
            data = src.data
        else:
            try:
                data = B.read_capped(source, KEPT_MAX, nofollow=False)[0]
            except (OSError, ValueError) as e:
                raise B.Stop(NOINPUT, "pack: cannot read %s: %s", source, getattr(e, "strerror", None) or e)
        t = Script(word, data=data)
        sha = t.sha
        B.need_bash()
        probs = check_script(t)
        if probs:
            print_problems(t, probs)
            raise B.Stop(BAD_SCRIPT, "pack: these bytes fail check as a %s: baton; fix them, run them once, then pack", t.place)
        if src is None:
            fds = place_locks(t.kept.key)
            try:
                B.pack_target(t, data, sha)
            finally:
                B.unlock(fds)
            return OK
        fds = place_locks(src.kept.key, t.kept.key)
        try:
            src.kept.pin(sha)                           # again, under both locks: a move the other way may have retired it
            if not src.kept.pinned and not (src.kept.retired and t.kept.pin(sha)):
                raise B.Stop(REFUSED, "%s", src.kept.refusal())
            was_retired = not src.kept.pinned
            B.pack_target(t, data, sha)
            B.retire_source(src, sha)
            remove_source(src, sha)
            B.log_event(state_dir(), event="pack", name=word, script=sha[:12], result="moved", dir=os.path.realpath(os.getcwd()),
                      output="%s -> %s" % (src.kept.path, t.kept.path), baton="%s@%s" % (word, sha))
        finally:
            B.unlock(fds)
        say("moved: %s -> %s; the source sha256 %s %s, and its file removed%s", source, word, sha[:12],
            "was already retired" if was_retired else "is retired",
            " (commit the removal on your branch)" if src.kept.prefix == "project" else "")
        return OK
    except (KeyboardInterrupt, Interrupted):
        raise B.Stop(UNKNOWN, "pack interrupted: run the same command again; it finishes a cut move, or says what is already kept "
                            "(bytes no record pins never run)")
    except OSError as e:
        raise B.Stop(ENV, "pack: %s%s", "%s: " % esc(str(e.filename)) if e.filename else "", e.strerror or e)
