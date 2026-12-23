"""A change file: its frontmatter, its marks (supersedes, cancels) and its line, read strictly."""
import re

from release_parts.domain.constants import Bad, CHANGES, CHANGE_NAME, DATE_PREFIX, LEVELS, MARKS


def names_removed(line, removed):
    """The removed plugins a change file's line still names: the name, or the part after its first `-`, as a word in any case
    (`gamma` is named in `the gamma kit`, not in `gammaray`)."""
    low = line.lower()
    out = []
    for n in sorted(removed):
        terms = [n.lower()] + ([n.split("-", 1)[1].lower()] if "-" in n else [])
        if any(re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(t), low) for t in terms):
            out.append(n)
    return out


def undated(name):
    """A change file's name without its leading date (the name a mark gives)."""
    return name[len("YYYY-MM-DD-"):] if DATE_PREFIX.match(name) else name


def read_change(text):
    """(plugins, level, line) of a change file's text; raises Bad with the reason."""
    return read_change_full(text)[:3]


def upgrade_of(text):
    """The change file's optional `upgrade:` line (what an existing user must do or will notice on update), or None."""
    return read_change_full(text)[3]


def change_head(text):
    """({frontmatter key: value}, the lines after it) of a change file's text; raises Bad with the reason."""
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        raise Bad("no frontmatter (it starts with ---)")
    try:
        end = lines.index("---", 1)
    except ValueError:
        raise Bad("the frontmatter is not closed with ---")
    head = {}
    for line in lines[1:end]:
        k, sep, v = line.partition(":")
        if not sep or k.strip() in head:
            raise Bad("frontmatter line %r is not one `key: value`" % line)
        head[k.strip()] = v.strip().strip('"')
    return head, lines[end + 1:]


def marks_of(text):
    """{`supersedes`|`cancels`: [change file names]} of a change file's text (the keys it has); raises Bad with the reason."""
    head, out = change_head(text)[0], {}
    for k in MARKS:
        if k not in head:
            continue
        names = [x.strip() for x in head[k].split(",")]
        if not all(names):
            raise Bad("%s: is empty or has an empty name" % k)
        for x in names:
            if x.endswith(".md") or not CHANGE_NAME.fullmatch(x + ".md"):
                raise Bad("%s: %s is not a change file's name (its file name in %s/ without .md)" % (k, x, CHANGES))
        out[k] = names
    return out


def read_change_full(text):
    """(plugins, level, line, upgrade or None) of a change file's text; raises Bad with the reason."""
    head, rest = change_head(text)
    if not {"plugins", "level"} <= set(head) or set(head) - {"plugins", "level", "upgrade"} - set(MARKS):
        raise Bad("the frontmatter has %s, not plugins and level (and an optional upgrade, supersedes, cancels)"
                  % (", ".join(sorted(head)) or "nothing"))
    if "upgrade" in head and not head["upgrade"]:
        raise Bad("upgrade: is empty (leave the line out when an existing user has nothing to do or notice)")
    marks_of(text)
    plugins = [p.strip() for p in head["plugins"].split(",")]
    if not plugins or not all(plugins):
        raise Bad("plugins: is empty or has an empty name")
    if head["level"] not in LEVELS:
        raise Bad("level: %r is not one of %s" % (head["level"], "|".join(LEVELS)))
    body = [l for l in rest if l.strip()]
    if len(body) != 1:
        raise Bad("the body has %d non-empty lines, not one" % len(body))
    return plugins, head["level"], body[0].strip(), head.get("upgrade")


def mark_ring(start, marks_by_name):
    """Whether following `supersedes:`/`cancels:` from change file `start` comes back to it (`marks_by_name(name)` gives a file's
    marks, {} when it has none or does not exist)."""
    seen, todo = set(), [start]
    while todo and len(seen) < 1000:
        for y in sum(marks_by_name(todo.pop()).values(), []):
            if y == start:
                return True
            if y not in seen:
                seen.add(y)
                todo.append(y)
    return False


def marks_or_none(text):
    try:
        return marks_of(text)
    except Bad:
        return {}


def pending_changes(found):
    """[(name, plugins, level, line, upgrade, marks)] of {path: text} change files, broken ones left out (the callers name them)."""
    out = []
    for p, text in sorted(found.items()):
        try:
            out.append((p[len(CHANGES) + 1:-len(".md")],) + tuple(read_change_full(text)) + (marks_of(text),))
        except Bad:
            continue
    return out
