#!/usr/bin/env python3
"""The kit's trash: a baton moves a path here instead of removing it (`baton-trash` in a baton, which the runner points at this file).

  trash.py --state D put <path>       move it to the trash of its own file system (`baton-trash <path>`, the run phase)
  trash.py --state D undo <path>      put back what this run moved from there (`baton-trash --undo <path>`)
  trash.py --state D list             what a baton moved, with its size (`<launcher> trash list`)
  trash.py --state D restore <id>     put one item back (`<launcher> trash restore <id>`)
  trash.py --state D empty            remove the items past KEEP (started in the background by a session start, once a day)
  trash.py size <path>...             the size of each, a line each, within MEASURE seconds (the owner's dialog)

A path is only ever renamed, never copied; where no rename is possible, or no place is safe, nothing moves (rc 3). The place has the
freedesktop.org layout (files/, info/<name>.trashinfo): the system's own trash on Linux, so a file manager shows the item. Each item has
two records: the side file there, and <state>/trash-records/<id>.json. `empty` removes an item only when the two agree byte for byte
and it is the very file that was moved.
"""
import json
import os
import re
import shutil
import stat
import sys
import time
import urllib.parse
import uuid

DAY = 24 * 3600
KEEP = 14 * DAY
MEASURE = 2.0                                           # seconds for the sizes of one call
BIG = 10 ** 9
DECLARE = ("Nothing was moved or removed. To remove it for good instead, declare `# Stops: irreversible-delete` and remove it with rm: "
           "then only the owner signs")


class Refuse(Exception):
    pass


def plain(text):
    """A path as one printable line: a control or format character is written as \\u{…}."""
    return "".join(c if c.isprintable() else "\\u{%x}" % ord(c) for c in str(text))


def why(e):
    return e.strerror or str(e) if isinstance(e, OSError) else str(e)


def mount(d):
    """What a rename cannot cross, for a directory: its device and, on Linux, its mount (two mounts of one file system share the device)."""
    if not hasattr(os, "O_PATH"):
        return os.stat(d).st_dev, None
    fd = os.open(d, os.O_PATH | os.O_DIRECTORY)
    try:
        with open("/proc/self/fdinfo/%d" % fd) as f:
            m = re.search(r"^mnt_id:\s*(\d+)", f.read(), re.M)
            return os.fstat(fd).st_dev, m and m.group(1)
    finally:
        os.close(fd)


def in_memory(d):
    """True when `d` lies on a mount held in memory (Linux), which a reboot empties."""
    try:
        at = mount(d)[1]
        with open("/proc/self/mountinfo", errors="replace") as f:
            for line in f:
                if line.split(" ", 1)[0] == at:
                    return line.partition(" - ")[2].split(" ", 1)[0] in ("tmpfs", "ramfs")
    except OSError:
        pass
    return False


def own(d, guard):
    """The bits `d` gives to others. Refuse unless it is a real directory of this user and, with `guard`, one where nobody else may
    write. Windows: the user's profile guards it."""
    st = os.lstat(d)
    if not stat.S_ISDIR(st.st_mode) or (os.name != "nt" and st.st_uid != os.getuid()):
        raise Refuse("the trash %s is a link or another user's" % d)
    others = 0 if os.name == "nt" else st.st_mode & 0o077
    if guard and others & 0o022:
        raise Refuse("other users may write to the trash %s (mode %03o)" % (d, st.st_mode & 0o777))
    return others


def opened(t):
    """What others may do in the trash `t`: nothing (0), or read it. Refuse when they may write there, or in its two folders behind an open door."""
    others = own(t, True)
    for d in ("files", "info"):
        own(os.path.join(t, d), others)
    return others


def place(parent, state):
    """The trash of the paths in `parent`, made when absent: the user's when a rename reaches it, else one at the root of the mount."""
    if sys.platform.startswith("linux"):
        data = os.environ.get("XDG_DATA_HOME", "")
        home = os.path.join(data if os.path.isabs(data) else os.path.expanduser("~/.local/share"), "Trash")
    else:                                               # macOS may keep a terminal from reading ~/.Trash
        home = os.path.join(state, "trash")
    os.makedirs(os.path.dirname(home), mode=0o700, exist_ok=True)
    t, at = home, mount(parent)
    if mount(os.path.dirname(home)) != at:
        if os.name == "nt":
            raise Refuse("it is on another drive than the trash %s" % home)
        top = parent
        while top != os.path.dirname(top) and mount(os.path.dirname(top)) == at:
            top = os.path.dirname(top)
        mode = os.stat(top).st_mode
        if mode & 0o022 and not mode & stat.S_ISVTX:
            raise Refuse("no safe place for a trash: others may write to %s, and it has no sticky bit" % top)
        t = os.path.join(top, ".Trash-%d" % os.getuid())
    for d in (t, os.path.join(t, "files"), os.path.join(t, "info")):
        try:
            os.mkdir(d, 0o700)
        except FileExistsError:
            pass
        own(d, d == t)
    if opened(t):                                       # a desktop may have made it so; the standard asks for 700
        os.chmod(t, 0o700)
        if own(t, True):
            raise Refuse("the trash %s cannot be closed to other users" % t)
        print("closed the trash %s to other users: its mode is 700 now" % plain(t))
    if t != home:                                       # the root of a mount may be a git repository
        try:
            with open(os.path.join(t, ".gitignore"), "x") as f:
                f.write("*\n")
        except FileExistsError:
            pass
    return t


def paths(rec):
    return os.path.join(rec["place"], "files", rec["name"]), os.path.join(rec["place"], "info", rec["name"] + ".trashinfo")


def side(rec):
    """The bytes of the side file of an item: the standard's two keys, then the kit's own mark."""
    return ("[Trash Info]\nPath=%s\nDeletionDate=%s\nX-Vibemaestro=%s %d %s\n" % (
        urllib.parse.quote(os.fsencode(rec["path"])), rec["date"], rec["id"], rec["time"], rec["run"])).encode(errors="surrogateescape")


def record(state, rid):
    return os.path.join(state, "trash-records", rid + ".json")


def records(state):
    """[(id, record, or None when it cannot be read)], the oldest first (an id starts with its microsecond)."""
    out = []
    try:
        names = os.listdir(os.path.join(state, "trash-records"))
    except FileNotFoundError:
        names = []
    for rid in sorted(n[:-5] for n in names if n.endswith(".json")):
        try:
            with open(record(state, rid), encoding="utf-8") as f:
                r = json.load(f)
            good = r["id"] == rid and all(type(r[k]) is int for k in ("time", "inode"))
            good = good and all(type(r[k]) is str for k in ("place", "name", "path", "date", "run"))
            good = good and 0 <= r["time"] < 1 << 33 and os.path.isabs(r["place"]) and os.path.isabs(r["path"])
            good = good and os.path.basename(r["name"]) == r["name"] and r["name"] not in ("", ".", "..")
        except (OSError, ValueError, KeyError, TypeError):
            good = False
        out.append((rid, r if good else None))
    return sorted(out, key=lambda x: x[1]["time"] if x[1] else 0)


def intact(rec):
    """True when the side file is, byte for byte, the one this record gives: neither is missing, damaged or another item's."""
    try:
        with open(paths(rec)[1], "rb") as f:
            return f.read() == side(rec)
    except OSError:
        return False


def certain(rec):
    """True when the item is beyond doubt the one this record is about: `intact`, and the very file that was moved (a rename keeps
    the inode), not another one under its name."""
    item = paths(rec)[0]
    return intact(rec) and (not os.path.lexists(item) or os.lstat(item).st_ino == rec["inode"])


def drop(*files):
    for f in files:
        try:
            os.unlink(f)
        except FileNotFoundError:
            pass


def measure(path, deadline):
    """(bytes, True when the time ran out or a folder could not be read, so it is at least that)."""
    total, short, todo = 0, False, []
    try:
        st = os.lstat(path)
        total, todo = st.st_size, [path] if stat.S_ISDIR(st.st_mode) else []
    except OSError:
        short = True
    while todo:
        try:
            with os.scandir(todo.pop()) as es:
                for e in es:
                    if time.monotonic() > deadline:
                        return total, True
                    total += e.stat(follow_symlinks=False).st_size
                    if e.is_dir(follow_symlinks=False):
                        todo.append(e.path)
        except OSError:
            short = True
    return total, short


def size(n, short=False):
    for unit, step in (("GB", 10 ** 9), ("MB", 10 ** 6), ("kB", 10 ** 3)):
        if n >= step:
            return "%s%.1f %s" % ("at least " if short else "", n / step, unit)
    return "%s%d bytes" % ("at least " if short else "", n)


def tell(note, *event):
    """One line for the runner and for a later undo of this phase: (path, bytes, short) moved, or (path) put back."""
    try:
        with open(note, "a", encoding="utf-8") as f:
            f.write(json.dumps(event) + "\n")
    except OSError:
        pass                                            # the move itself is done


def put(path, state, run, entry, note):
    base = os.path.basename(path.rstrip("/"))           # `link/` names the link, not what it points to
    if base in ("", ".", ".."):
        raise Refuse("it names no file or folder")
    parent = os.path.realpath(os.path.dirname(path.rstrip("/")) or ".")
    path = os.path.join(parent, base)
    if not os.path.lexists(path):
        raise Refuse("it does not exist")
    if (os.path.realpath(state) + os.sep).startswith(path + os.sep):
        raise Refuse("it holds the baton state directory")
    t = place(parent, state)
    if (t + os.sep).startswith(path + os.sep):
        raise Refuse("it holds the trash itself")
    now = int(time.time())
    rec = {"inode": os.lstat(path).st_ino, "id": "%x%s" % (time.time_ns() // 1000, uuid.uuid4().hex[:4]), "place": t,
           "path": path, "time": now, "run": run, "date": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now))}
    stem, n = base if len(os.fsencode(base)) <= 200 else base[:50], 1
    while True:
        rec["name"] = stem if n == 1 else "%s.%d" % (stem, n)
        n += 1
        item, info = paths(rec)
        try:
            os.close(os.open(info, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))      # this takes the name, as the standard asks
        except FileExistsError:
            continue
        if not os.path.lexists(item):
            break
        drop(info)                                      # an item that lost its side file holds the name
    kept = record(state, rec["id"])
    try:
        with open(info, "wb") as f:
            f.write(side(rec))
        os.makedirs(os.path.dirname(kept), mode=0o700, exist_ok=True)
        with open(os.open(kept, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
            json.dump(rec, f)
        os.rename(path, item)
    except OSError:
        drop(info, kept)
        raise
    got = measure(item, time.monotonic() + MEASURE)
    tell(note, path, *got)                              # the runner's result line adds these up
    print("moved %s to the trash (%s in %s); to put it back: %s trash restore %s; the kit removes it after %s%s" % (
        plain(path), size(*got), plain(t), entry, rec["id"], time.strftime("%Y-%m-%d", time.localtime(now + KEEP)),
        "; this place is held in memory, so a reboot empties it before that" if in_memory(t) else ""))


def back(rec, state):
    """Put an item back where it was; never over something that is there now."""
    item, info = paths(rec)
    if os.path.lexists(rec["path"]):
        raise Refuse("something is at %s now: it stays, and the item stays in the trash (%s)" % (rec["path"], rec["id"]))
    if os.path.lexists(info) and not intact(rec):       # a file manager took the item, and its name went to another one
        raise Refuse("the side file of %s names another item, or was changed: look at it there" % item)
    os.makedirs(os.path.dirname(rec["path"]), exist_ok=True)
    # shortcut: a file made at the old place between the look above and this rename is replaced, upgrade to renameat2(RENAME_NOREPLACE)
    os.rename(item, rec["path"])
    try:
        drop(info, record(state, rec["id"]))
        left = ""
    except OSError as e:
        left = "; its record stays (%s)" % why(e)
    print("put back %s from the trash%s" % (plain(rec["path"]), left))


def undo(path, state, run, note):
    """Put back what stood at `path` before the run. By `note`, a second call after this phase put it back has nothing to do."""
    path = os.path.join(os.path.realpath(os.path.dirname(path.rstrip("/")) or "."), os.path.basename(path.rstrip("/")))
    mine = [r for _i, r in records(state) if r and r["run"] == run and r["path"] == path]
    try:
        with open(note, encoding="utf-8") as f:
            last = [e for e in map(json.loads, f) if e[0] == path][-1:]
    except FileNotFoundError:
        last = []
    if last == [[path]] and os.path.lexists(path):
        print("%s is put back already" % plain(path))
        return
    if mine:
        back(mine[0], state)                            # the first one is what was there before the run
        tell(note, path)
    elif os.path.lexists(path):
        print("%s was not moved by this run" % plain(path))
    else:
        raise Refuse("it is gone, and this run has no item for it in the trash")


def show(state):
    total, short, seen, end = 0, False, set(), time.monotonic() + 5 * MEASURE
    for rid, rec in records(state):
        if rec is None:
            print("%s  its record cannot be read: kept, never emptied" % plain(rid))
            continue
        item = paths(rec)[0]
        if not os.path.lexists(item):
            continue                                    # put back or emptied by a file manager, or its drive is not here
        got = measure(item, min(end, time.monotonic() + MEASURE))
        if item not in seen:                            # a name used again: two records, one item
            total, short = total + got[0], short or got[1]
            seen.add(item)
        ends = time.strftime("removed after %Y-%m-%d", time.localtime(rec["time"] + KEEP))
        print("%s  %s  %s  %s  %s" % (rid, plain(rec["date"].replace("T", " ")), size(*got), plain(rec["path"]), ends if certain(rec) else
                                      "it or its side file is missing or changed: kept, never emptied (%s)" % plain(item)))
    print("%d item(s), %s" % (len(seen), size(total, short)))


def wipe(item, at):
    """Remove an item for good. Nothing is removed when a folder in it is another mount or another user's."""
    if os.path.islink(item) or not os.path.isdir(item):
        os.unlink(item)
        return
    todo = [item]
    while todo:
        d = todo.pop()
        if mount(d) != at:
            raise Refuse("%s is another mount" % d)
        os.chmod(d, 0o700)                              # a read-only folder keeps its files from being removed
        with os.scandir(d) as es:
            todo += [e.path for e in es if e.is_dir(follow_symlinks=False)]
    shutil.rmtree(item)                                 # never follows a link


def empty(state):
    if hasattr(os, "nice"):
        os.nice(10)
    for _rid, rec in records(state):
        if rec is None or not time.time() - rec["time"] > KEEP:      # a date in the future is not past KEEP
            continue
        item, info = paths(rec)
        try:
            opened(rec["place"])
            files = os.path.dirname(item)
            if not certain(rec):
                if not os.path.lexists(item) and not os.path.lexists(info):
                    drop(record(state, rec["id"]))      # put back or emptied by a file manager
                continue
            if os.path.lexists(item):
                wipe(item, mount(files))
            drop(info, record(state, rec["id"]))
        except (Refuse, OSError, ValueError, RecursionError):
            continue                                    # kept; `list` names it


def main(argv):
    import argparse
    p = argparse.ArgumentParser(prog="trash.py")
    p.add_argument("--state")
    p.add_argument("--run", default="")
    p.add_argument("--entry", default="baton")
    p.add_argument("--note", default=os.devnull)
    p.add_argument("mode", choices=("put", "undo", "list", "restore", "empty", "size"))
    p.add_argument("words", nargs="*")
    a = p.parse_args(argv)
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(errors="backslashreplace")
    if len(a.words) != {"list": 0, "empty": 0, "size": len(a.words)}.get(a.mode, 1):
        p.error("%s takes %s" % (a.mode, "no word" if a.mode in ("list", "empty") else "one word"))
    try:
        if a.mode == "put":
            put(a.words[0], a.state, a.run, a.entry, a.note)
        elif a.mode == "undo":
            undo(a.words[0], a.state, a.run, a.note)
        elif a.mode == "list":
            show(a.state)
        elif a.mode == "empty":
            empty(a.state)
        elif a.mode == "size":
            deadline = time.monotonic() + MEASURE
            for w in a.words:
                print(size(*measure(w, deadline)))
        else:
            rec = dict(records(a.state)).get(a.words[0])
            if rec is None:
                raise Refuse("no item with this id that can be read: `trash list` names them")
            back(rec, a.state)
    except (Refuse, OSError) as e:
        print("trash: %s: %s. %s" % (plain(" ".join(a.words)), plain(why(e)), DECLARE if a.mode == "put" else "Nothing was changed"),
              file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
