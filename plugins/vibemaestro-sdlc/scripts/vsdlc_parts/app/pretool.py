"""PreToolUse: the rules a path or a command reaches, and the lines of the reminder."""
import os

import rules as R
import sdlc_config as C
from hookout import marked, once
from vsdlc_parts.app.upstream import upstream_line
from vsdlc_parts.domain.constants import PACK_CHARS_MAX, PACK_LINES_MAX


# ── PreToolUse ─────────────────────────────────────────────────────────────────
def _rule_path(root, name, paths=None):
    return (paths or {}).get(name) or os.path.join(root, R.RULES_DIR, name)


def _stale(notes):
    """{rule name: (its path in the repo, kind)} of the repo rules of the overlay (`upstream` notes of `load_all`)."""
    return {n: d for k, n, d in notes if k == "upstream"}


def _rule_line(root, name, paths, up, stale, troot):
    """The path a reminder prints for a rule; a rule of the overlay prints its line with the mark instead."""
    if up and name in stale:
        return upstream_line(up, stale[name][0], troot, stale[name][1], _rule_path(root, name, paths))
    return _rule_path(root, name, paths)


def _marked(kind, sid, reminder=False):
    """`once(kind, sid, reminder)` already said in this session (nothing is marked here)."""
    return marked(kind, sid, reminder)


def _slow_key(mine, name):
    return "pack-slow:%s:%s" % (mine[name], name)


def _match(rules, mine, match, sid, what):
    """(names of the rules that `match`, warning line or ""). This plugin's and the repo's rules first, unbounded; the rule
    packs (`mine`, see R.pack_of) after, under one timer (`R.match_bounded`). A pack rule that runs over the timer is marked for
    the session and skipped from then on, so it costs one call one second once; in that call the pack rules after it are not
    matched. The warning names the rule, once."""
    hits = match([r for r in rules if r[0] not in mine])
    more, over = R.match_bounded(match, [r for r in rules if r[0] in mine and not _marked(_slow_key(mine, r[0]), sid)])
    if not over or not once(_slow_key(mine, over), sid):
        return hits + more, ""
    return hits + more, ("WARNING: rule packs: matching the rule %s of %s ran over %.0f s and was stopped; it is skipped for "
                         "the rest of this session, and the rule-pack rules after it were not matched for this %s."
                         % (over, _short(mine.get(over)), R.PACK_MATCH_SECONDS, what))


def _oneline(s):
    """A value from a file this plugin does not control, for a message: one line, a control character shown as `?`."""
    return "".join(c if c.isprintable() else "?" for c in "%s" % (s,))


def _short(s, n=80):
    """`_oneline`, cut."""
    s = _oneline(s)
    return s if len(s) <= n else s[:n] + "..."


def _cap_packs(items, mine, size):
    """(the items to remind, how many pack items were left out): every item of this plugin and the repo, and of the rule packs
    at most PACK_LINES_MAX whose lines (`size(item)` characters each) take at most PACK_CHARS_MAX together, so pack lines cannot
    push the rest of a reminder past the hook's size cap. An item is a rule name or a tuple that starts with one."""
    out, n, used, extra = [], 0, 0, 0
    for x in items:
        if (x[0] if isinstance(x, tuple) else x) in mine:
            k = size(x)
            if n >= PACK_LINES_MAX or used + k > PACK_CHARS_MAX:
                extra += 1
                continue
            n, used = n + 1, used + k
        out.append(x)
    return out, extra


def _more_line(extra):
    return ("- ... and %d more rule-pack rule(s) match; they are left out of this reminder (size cap)" % extra) if extra else ""


def _seen(name, up, stale, mine=None):
    """Dedup key of a rule reminder: a rule of the overlay is keyed by the ref's commit too, so a fetch or a pull in the middle
    of a session that changes where the text comes from is reminded again; a rule-pack rule by its plugin, so it never
    answers for a repo rule of the same name."""
    if mine and name in mine:
        return "rule-pack:%s:%s" % (mine[name], name)
    return "rule:" + name + ((":%s:%s" % (stale[name][1], up["tip"])) if up and name in stale else "")


def _project(troot):
    """The session's project directory, where Claude Code reads the project settings (CLAUDE_PROJECT_DIR), else the repo."""
    return os.environ.get("CLAUDE_PROJECT_DIR") or troot


def _size_note(troot, cfg, rel, sid, path):
    """The size warning of the ledger when `rel` is the ledger and it is near its cap, said once per session per size; else None.
    It measures the file being edited (`path`, which may sit in a worktree other than the session root) as it is before the edit.
    Fail-open like the rest of the hook: any trouble reading or judging it is silence."""
    try:
        import current_state
        profile = current_state.profile_from_config(cfg)
        if current_state.is_page(rel, profile):
            profile, name = current_state.page_profile(profile), rel        # a page is near its own cap, not the index's
        elif rel == profile["path"]:
            name = None
        else:
            return None
        with open(path, "rb") as f:
            raw = f.read()
        line = current_state.size_warning(raw, profile, name)
        return line if line and once("size:%s:%d" % (os.path.realpath(path), len(raw)), sid, reminder=True) else None
    except Exception:
        return None


def _is_page(cfg, rel):
    g = cfg["current_state"].get("pages")
    return bool(g) and C.glob_match(g, rel)


def _path_rules(rules, rel, led, dirs):
    """`R.rules_for_path` of `rel`, then of `led` (the index, when `rel` is a page; else None) for the names not matched yet."""
    got = R.rules_for_path(rules, rel, dirs)
    return got + [n for n in (R.rules_for_path(rules, led, dirs) if led else []) if n not in got]


def pages_for_path(troot, cfg, rel, dirs=()):
    """The absolute paths of the ledger pages (`current_state.pages`) whose `applyTo` matches `rel`, read from the tree, as
    `kb/decisions` are matched. No `pages`: none. Fail-open: trouble reading them is silence."""
    try:
        g = cfg["current_state"].get("pages")
        if not g:
            return []
        d = C.page_dir(g)
        directory = os.path.join(troot, *d.split("/"))
        return [os.path.join(directory, n) for n, t in R.load_dir(directory, ".md")
                if C.glob_match(g, d + "/" + n) and R.apply_to_matches(t, rel, dirs)]
    except Exception:
        return []
