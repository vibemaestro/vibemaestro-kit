"""SessionStart: the current-state index and its labels."""

from hookout import PLUGIN_NAME
from vsdlc_parts.app.pretool import _oneline
from vsdlc_parts.domain.constants import INDEX_SOURCES


def index_injects(cfg, source):
    """The repo turned injection on (`current_state.inject`) and this SessionStart source injects."""
    return bool(cfg["current_state"].get("inject")) and source in INDEX_SOURCES


def _short_mark(up, kind):
    """`upstream_mark` without the path and the command, for a string that would pass the hook cap with them."""
    n = "%d commit%s" % (up["behind"], "" if up["behind"] == 1 else "s")
    return {"ref": "[from %s: this tree is behind it by %s]",
            "both": "[%s changed it too and this tree is behind it by %s: this is the tree's own edit]",
            "gone": "[%s does not have it and this tree is behind it by %s]",
            "unread": "[%s changed it and this tree is behind it by %s, but its text is not in this clone]"}[kind] % (up["ref"], n)


def index_warning(msg):
    """The one line the index command prints instead of the index (the rules are delivered either way)."""
    return "WARNING plugin %s: %s." % (PLUGIN_NAME, msg)


def render_labels(rows, room, max_age=None, over=False):
    """The list of unchecked labels appended to the injected index, at most `room` characters (as the hook cap counts them): a
    heading (which says when the scan ran over its timer), one line per label (no date first, then oldest first), whole lines
    only, then one line with the count of the rest; '' when there is nothing to list or no room for the heading and one line."""
    import current_state as S
    if not rows:
        return ""
    order = sorted(rows, key=lambda r: (r[3] is not None, -(r[3] or 0), r[0], r[1]))
    lines = []
    for f, i, lab, age in order:
        lab = _oneline(lab)
        lab = lab if len(lab) <= 80 else lab[:77] + "..."
        when = "no date" if age is None else "%d day%s%s" % (age, "" if age == 1 else "s",
                                                             " OLD" if max_age is not None and age > max_age else "")
        lines.append("- %s:%d %s %s" % (_oneline(f), i, when, lab))
    head = "Unchecked labels of the ledger (file:line, age%s)%s:" % (
        "; OLD is over %d days" % max_age if max_age is not None else "",
        "; the scan ran over its timer, so some are not listed" if over else "")
    more = "- ... and %d more, not listed (size cap)"
    reserve = S.inject_chars(more % len(lines)) + 1
    out, used = [head], S.inject_chars(head)
    for k, ln in enumerate(lines):
        n = S.inject_chars(ln) + 1
        if used + n + (reserve if k < len(lines) - 1 else 0) > room:
            if k == 0 or used + reserve > room:
                return ""
            out.append(more % (len(lines) - k))
            break
        out.append(ln)
        used += n
    return "\n".join(out)
