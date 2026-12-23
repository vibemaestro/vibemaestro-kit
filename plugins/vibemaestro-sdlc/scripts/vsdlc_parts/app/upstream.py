"""The tree behind origin/<default>: the check, its cache per session and the lines it prints."""
import json
import os
import time

import rules as R
from hookout import PLUGIN_NAME


def _cache_write(path, up):
    tmp = "%s.%d.tmp" % (path, os.getpid())
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(up, f)
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def upstream_line(up, rel, troot, kind="ref", local=None):
    """A reminder line for a file of the overlay: `<ref>:<path>` (quoted for a shell when it needs it) and its mark for the
    ref's text, or the tree's path and its mark for the other kinds (`R.load_repo_dir`)."""
    if kind != "ref":
        return "%s %s" % (local, R.upstream_mark(up, rel, troot, kind))
    return "%s %s" % (R.shq("%s:%s" % (up["ref"], rel)), R.upstream_mark(up, rel, troot))


def fetch_age(troot):
    """How long ago this checkout last fetched, in words, from the time of `FETCH_HEAD`: git writes it in the git dir of the
    checkout that fetched (a linked worktree has its own), so the newer of that one and the common dir's."""
    times = []
    for d in dict.fromkeys(x for x in R.git_dirs(troot) if x):
        try:
            times.append(os.path.getmtime(os.path.join(d, "FETCH_HEAD")))
        except OSError:
            pass
    if not times:
        return "unknown (no FETCH_HEAD)"
    age = time.time() - max(times)
    for unit, sec in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if age >= sec:
            k = int(age // sec)
            return "%d %s%s ago" % (k, unit, "" if k == 1 else "s")
    return "under a minute ago"


def _plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def behind_warning(up, troot, notes, dirs=()):
    """(context, system message) of the SessionStart warning that the tree is behind its default ref. The counts are of what
    is delivered: live rules and decisions from the ref, the tree's own edits kept, and files the ref deleted that were live in
    the tree (a deleted file the tree changed too is kept, so it is counted as kept)."""
    over = {d[0]: d[1] for k, _n, d in notes if k == "upstream"}
    over.update({r: kind for _n, _t, r, kind in R.load_repo_dir(troot, R.DECISIONS_REL, ".md", up) if r})
    count = {k: list(over.values()).count(k) for k in ("ref", "both", "gone")}
    lacking = R.unread_names(up, dirs)        # delivered from the tree when it has them, but counted and named either way
    default = up["ref"].split("/", 1)[1]
    update = ("`git pull --ff-only`" if R.head_branch(troot) == "refs/heads/" + default else
              "bring the branch up to date with %s (`git merge %s`; a pull only follows the branch's own upstream)"
              % (up["ref"], R.shq(up["ref"])))
    ctx = ("WARNING: this tree (%s) is behind %s by %s. The plugin never fetches: it compares with %s as last fetched "
           "(last fetch: %s), so the remote may be further ahead. Repo rules (rules.dirs) and kb/decisions that %s changed are "
           "served from it, each line marked [from %s: ...] with the command that shows its text: %s now%s. To bring the tree "
           "up to date: `git -C %s fetch origin`, then %s."
           % (troot, up["ref"], _plural(up["behind"], "commit"), up["ref"], fetch_age(troot), up["ref"], up["ref"],
              _plural(count["ref"], "file"),
              "".join("; %s %s, delivered as the tree has them and marked" % (_plural(count[k], "file"), what)
                      for k, what in (("both", "the tree changed too"), ("gone", "%s does not have" % up["ref"])) if count[k])
              + (("; %s whose text this clone lacks (%s%s), so a rule only the ref has cannot be matched until a fetch"
                  % (_plural(len(lacking), "file"), ", ".join(lacking[:5]), ", ..." if len(lacking) > 5 else ""))
                 if lacking else ""),
              R.shq(troot), update))
    sysmsg = "%s: this tree is behind %s by %d commit(s) (as last fetched); repo rules and decisions it changed are served from it" % (
        PLUGIN_NAME, up["ref"], up["behind"])
    return ctx, sysmsg
