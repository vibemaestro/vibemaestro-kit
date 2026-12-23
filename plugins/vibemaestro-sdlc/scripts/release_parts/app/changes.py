"""The change files of a change: pending, added, marked, and the final state of a plugin's next section."""
import os

from release_parts.domain.constants import Bad, CHANGELOG, CHANGES, DATE_PREFIX, MARKS
from release_parts.domain.versions import released_versions
from release_parts.domain.changes import (
    mark_ring, marks_of, marks_or_none, names_removed, read_change, read_change_full, undated, upgrade_of)
from release_parts.domain.changelog import entries_of, entry, note, notes_of, section_of, unpublished
from release_parts.app.vcs import change_files_here, git, show, text_at, text_here


def pending_left(repo, mb, paths, removed, bad):
    """A pending change file of the merge-base that this change leaves as it was while it names a removed plugin: red, since no
    later ordinary PR may delete or edit it and a release cannot ship a plugin with no manifest."""
    rc, out = git(repo, "ls-tree", "-r", "-z", "--name-only", mb, "--", CHANGES)
    for p in out.decode("utf-8", "surrogateescape").split("\0") if rc == 0 else []:
        if not p or p in paths or p == CHANGES + "/README.md":
            continue
        try:
            plugins = read_change(show(repo, mb, p).decode("utf-8", "replace"))[0]
        except Bad:
            continue
        gone = [x for x in plugins if x in removed]
        if gone:
            bad.append("%s still names the removed plugin %s: delete it when it names only removed plugins, else drop the name "
                       "from its plugins: line" % (p, ", ".join(gone)))


def upgrade_edit(repo, mb, p):
    """The edit of a pending change file only adds, changes or removes its upgrade line: plugins, level and line as on the base."""
    full = os.path.join(repo, p)
    if os.path.islink(full) or not os.path.isfile(full):
        return False
    try:
        old_text = show(repo, mb, p).decode("utf-8", "replace")
        old = read_change(old_text)
        with open(full, encoding="utf-8") as f:
            f_text = f.read()
        now = read_change_full(f_text)
    except (Bad, OSError, UnicodeDecodeError):
        return False
    if now[:3] != old or marks_of(f_text) != marks_or_none(old_text):
        return False
    print("change file %s: pending on the base, its upgrade line now: %s" % (p, now[3] or "none"))
    return True


def judge_pending(repo, mb, p, removed, bad):
    """A pending change file of the merge-base that this change deletes or edits: red unless a plugin removed whole allows it."""
    old_text = show(repo, mb, p).decode("utf-8", "replace")
    try:
        old_plugins, old_level, _old_line = read_change(old_text)
    except Bad:
        old_plugins, old_level = [], None
    gone = [x for x in old_plugins if x in removed]
    full = os.path.join(repo, p)
    if not gone and upgrade_edit(repo, mb, p):
        return
    if not gone:
        bad.append("%s is a pending change file of the base: only a release consumes it (add a new one instead)" % p)
        return
    if not os.path.lexists(full):
        if len(gone) != len(old_plugins):
            bad.append("%s is deleted, but it also names %s, which stay: drop only the removed plugins from its plugins: line"
                       % (p, ", ".join(x for x in old_plugins if x not in removed)))
        else:
            print("change file %s: names only %s, removed whole: deleted" % (p, ", ".join(gone)))
        return
    if os.path.islink(full) or not os.path.isfile(full):
        bad.append("%s: a change file is a regular file, not a symlink: its record must change only by a change to it" % p)
        return
    try:
        with open(full, encoding="utf-8") as f:
            text = f.read()
        plugins, level, line = read_change(text)
    except (OSError, UnicodeDecodeError) as e:
        bad.append("%s: cannot be read: %s" % (p, e))
        return
    except Bad as e:
        bad.append("%s: %s" % (p, e))
        return
    if marks_of(text) != marks_or_none(old_text):
        bad.append("%s: its supersedes:/cancels: changed; a pending change file that loses a plugin removed whole keeps them" % p)
    want = [x for x in old_plugins if x not in removed]
    if plugins != want:
        bad.append("%s: plugins: %s; a pending change file that loses a plugin removed whole keeps the others as they were: %s"
                   % (p, ", ".join(plugins), ", ".join(want)))
    if level != old_level:
        bad.append("%s: level %s, the base's is %s: dropping a removed plugin does not change the level" % (p, level, old_level))
    for n in names_removed(line, removed):
        bad.append("%s: the body still names the removed plugin %s" % (p, n))
    print("change file %s: %s removed whole, now %s, %s: %s" % (p, ", ".join(gone), ", ".join(plugins), level, line))


def change_text(repo, stem, revs=("HEAD",)):
    """The last text of the change file `.changes/<stem>.md`: the working tree's, else the newest commit of a rev's history that
    holds it (a consumed file: the one before the cut that removed it); None when it never existed there."""
    rel = "%s/%s.md" % (CHANGES, stem)
    text = text_here(repo, rel)
    for rev in revs:
        if text is not None:
            break
        rc, out = git(repo, "log", "--full-history", "--format=%H", rev, "--", rel)
        text = next((t for t in (text_at(repo, c, rel) for c in out.decode().split()) if t is not None), None)
    return text


_EVER = {}


def changes_ever(repo, revs):
    """The names (without .md) of the change files the working tree holds and the history of each rev ever held."""
    key = (repo, tuple(revs))
    if key not in _EVER:
        names = set(p[len(CHANGES) + 1:-len(".md")] for p in change_files_here(repo) if p.endswith(".md"))
        for rev in revs:
            rc, out = git(repo, "log", "--full-history", "--format=", "--name-only", rev, "--", CHANGES + "/")
            names |= set(l[len(CHANGES) + 1:-len(".md")] for l in out.decode("utf-8", "replace").split("\n")
                         if l.startswith(CHANGES + "/") and l.endswith(".md") and l.count("/") == 1)
        names.discard("README")
        _EVER[key] = names
    return _EVER[key]


def mark_target(repo, x, revs=("HEAD",)):
    """The change file a mark `x` names: the one that is x itself or `<YYYY-MM-DD>-x` (a mark is written without the leading
    date, which repeats an intent's file name); None when none; Bad naming the candidates when several."""
    names = changes_ever(repo, revs)
    hits = sorted(n for n in names if n == x or DATE_PREFIX.match(n) and undated(n) == x)
    if len(hits) > 1:
        raise Bad("%s matches %d change files (%s): name one with its date" % (x, len(hits), ", ".join(hits)))
    return hits[0] if hits else None


def judge_unique(repo, p, revs, bad):
    """An added change file's name without its date is no other change file's, pending or consumed: a mark that names it would
    else match two files, and a pending mark that matched one would stop every later cut."""
    stem = p[len(CHANGES) + 1:-len(".md")]
    others = sorted(n for n in changes_ever(repo, revs) if n != stem and undated(n) == undated(stem))
    if others:
        bad.append("%s: its name without the date, %s, is also that of %s: give it a name of its own (a mark names a change file "
                   "by it)" % (p, undated(stem), ", ".join(others)))


def resolved_marks(repo, marks, revs=("HEAD",), strict=True):
    """A file's marks with each name as the change file it names (`mark_target`); a name nothing matches is kept as written.
    With `strict`, an ambiguous name raises Bad; else it is kept as written."""
    out = {}
    for k, names in marks.items():
        out[k] = []
        for y in names:
            try:
                out[k].append(mark_target(repo, y, revs) or y)
            except Bad:
                if strict:
                    raise
                out[k].append(y)
    return out


def judge_marks(repo, p, text, bad):
    """An added change file's `supersedes:` and `cancels:` name change files that are pending or were consumed, never itself, that
    name a plugin it names too and do not name it back; a `cancels:` never names a file with marks of its own (undoing an undo or
    a replacement is a change file of its own); and a consumed file's line is still in a CHANGELOG section as written, so the cut
    has something to take out (one an earlier cut took out, or a fold reworded, cannot be named)."""
    stem, plugins = p[len(CHANGES) + 1:-len(".md")], read_change(text)[0]
    marks_by_name = lambda n: resolved_marks(repo, marks_of(text) if n == stem else marks_or_none(change_text(repo, n) or ""),
                                             strict=False)
    for kind, names in sorted(marks_of(text).items()):
        for x in names:
            try:
                full = mark_target(repo, x)
            except Bad as e:
                bad.append("%s: %s: %s" % (p, kind, e))
                continue
            other = None if full in (None, stem) else change_text(repo, full)
            theirs = marks_or_none(other or "")
            try:
                shared = [n for n in plugins if n in read_change(other)[0]] if other is not None else []
            except Bad as e:
                bad.append("%s: %s: %s cannot be read: %s" % (p, kind, x, e))
                continue
            if full == stem:
                bad.append("%s: %s: names itself" % (p, kind))
            elif other is None:
                bad.append("%s: %s: %s is no change file of this repository (pending or consumed)" % (p, kind, x))
            elif kind == "cancels" and theirs:
                bad.append("%s: cancels %s, which itself supersedes or cancels: write what holds now in a change file of its own"
                           % (p, x))
            elif mark_ring(stem, marks_by_name):
                bad.append("%s: %s %s, which names it back (directly or through others): one of them says what holds now"
                           % (p, kind, x))
            elif not shared:
                bad.append("%s: %s %s, which names none of %s: a mark takes effect only in the plugins both name"
                           % (p, kind, x, ", ".join(plugins)))
            else:
                up = upgrade_of(other)
                written = [(n, (text_here(repo, "plugins/%s/%s" % (n, CHANGELOG)) or "").split("\n")) for n in shared]
                lost = [] if text_here(repo, "%s/%s.md" % (CHANGES, full)) is not None else [
                    (n, what) for n, lines in written for what, l in (("line", entry(*read_change(other)[1:])),
                                                                     ("upgrade note", note(up) if up else None)) if l and l not in lines]
                for n, what in lost:
                    bad.append("%s: %s %s, whose %s is in no section of plugins/%s/%s as written (an earlier cut took it out, "
                               "or a fold reworded it): there is nothing to take out" % (p, kind, x, what, n, CHANGELOG))
                if not lost:
                    print("change file %s: %s %s%s" % (p, kind, x, "" if full == x else " (%s)" % full))


def final_state(repo, name, text, pending, tags, revs=("HEAD",)):
    """What the next public section of plugin `name` holds: the lines of its unpublished sections and of the pending change files
    naming it, each written once, less what a pending file's `supersedes:` or `cancels:` takes out in the plugins it names (a
    cancelling file's own line goes too unless something it cancels was published for `name`), less a line already published.
    Returns (unpublished versions top down, [old entries], [old notes], [new entries], [new notes], [(line, why) taken out]), old
    being the unpublished sections' lines oldest first. Raises Bad when a named change's line is in no section as written."""
    text = (text or "").replace("\r\n", "\n")
    unpub = unpublished(text, name, tags)
    old_e, old_n, pub_e, pub_n = [], [], [], []
    for v in reversed(released_versions(text)):
        sec = section_of(text, v)
        if sec is None:
            raise Bad("plugins/%s/%s: a heading reads %s but no line is exactly `## %s` (trailing spaces?)" % (name, CHANGELOG, v, v))
        e, n = (old_e, old_n) if v in unpub else (pub_e, pub_n)
        e += entries_of(sec)
        n += notes_of(sec)
    try:
        pending = [(x, plugins, level, line, up, resolved_marks(repo, marks, revs)) for x, plugins, level, line, up, marks in pending]
    except Bad:
        for x, _, _, _, _, marks in pending:            # say which file holds the mark that matches several
            try:
                resolved_marks(repo, marks, revs)
            except Bad as e:
                raise Bad("%s: %s" % (x, e))
        raise
    new = [(x, entry(level, line), note(up) if up else None) for x, plugins, level, line, up, _ in pending if name in plugins]
    rings = sorted(x for x, _, _, _, _, m in pending if mark_ring(x, lambda n: dict((s, k) for s, _, _, _, _, k in pending).get(n, {})))
    if rings:
        raise Bad("the pending change files %s supersede or cancel one another in a ring: one of them says what holds now"
                  % ", ".join(rings))
    stems, gone, seen, drop = [x for x, _, _ in new], [], {}, set()
    for x, plugins, level, line, up, marks in pending:
        if name not in plugins:
            continue
        published = False
        for kind in MARKS:
            for y in marks.get(kind, []):
                if y not in seen:
                    seen[y] = locate(repo, name, y, stems, old_e, old_n, pub_e + pub_n, revs, x, gone, kind)
                drop |= {y} if seen[y] == "pending" else set()
                published = published or (kind == "cancels" and seen[y] == "published")
        if "cancels" in marks and not published:
            drop.add(x)
            gone += [(e, "cancels only what was never published") for s, e, _ in new if s == x]
            gone += [(n, "cancels only what was never published") for s, _, n in new if s == x and n]
    new_e = [e for s, e, _ in new if s not in drop]            # by file, not by text: another file's same note stays
    new_n = [n for s, _, n in new if n and s not in drop]
    for lines, pub in ((old_e, pub_e), (old_n, pub_n), (new_e, pub_e), (new_n, pub_n)):
        gone += [(l, "already published") for l in lines if l in pub]
        lines[:] = [l for i, l in enumerate(lines) if l not in pub and l not in lines[:i]]
    new_e = [l for l in new_e if l not in old_e]
    new_n = [l for l in new_n if l not in old_n]
    return unpub, old_e, old_n, new_e, new_n, gone


def locate(repo, name, y, stems, old_e, old_n, pub, revs, by, gone, kind):
    """Where the change file `y` that `by` names sits for plugin `name`: "pending", "unpublished" (its line and note taken out of
    old_e and old_n) or "published" (a copy of them in old_e and old_n taken out), or None when it does not name `name`; records
    what goes in `gone`. Raises Bad when its text is gone, when a `cancels:` names a file with marks of its own, or when its line
    is in no section of `name` as written."""
    text = change_text(repo, y, revs)
    if text is None:
        raise Bad("%s: %s: %s is no change file of this repository (pending or consumed)" % (by, kind, y))
    plugins, level, line, up = read_change_full(text)
    if kind == "cancels" and marks_of(text):
        raise Bad("%s cancels %s, which itself supersedes or cancels: write what holds now in a change file of its own" % (by, y))
    if name not in plugins:
        return None
    why = "%s by %s" % ("superseded" if kind == "supersedes" else "cancelled", by)
    e, n = entry(level, line), note(up) if up else None
    if y in stems:
        gone.append((e, why))
        if n:
            gone.append((n, why))
        return "pending"
    where = "published" if e in pub else "unpublished" if e in old_e else None
    if where is None:
        raise Bad("plugins/%s/%s: the line of %s, which %s names, is in no section as written (was it reworded?): %s"
                  % (name, CHANGELOG, y, by, e[:100]))
    if where == "unpublished" and n and n not in old_n and n not in pub and n not in [g for g, _ in gone]:
        raise Bad("plugins/%s/%s: the upgrade note of %s, which %s names, is in no section as written (was it reworded?): %s"
                  % (name, CHANGELOG, y, by, n[:100]))
    why = "already published" if where == "published" else why
    for lines, l in ((old_e, e), (old_n, n)):           # a copy of a published change in an unpublished section goes too
        # shortcut: a note two consumed changes share is written once, so taking one out takes it from both; attribute notes to their change files if two upgrade lines ever match
        if l and l in lines:
            lines.remove(l)
            gone.append((l, why))
    return where
