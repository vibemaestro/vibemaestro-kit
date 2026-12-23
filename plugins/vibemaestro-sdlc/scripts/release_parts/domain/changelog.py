"""A CHANGELOG's text: its sections, entries and upgrade notes, the Released together line, the surface."""
import re

from release_parts.domain.constants import (
    Bad, CHANGELOG, ENTRY_LINE, OWNER_NAME, PUBLIC_TAG, SURFACE, TOGETHER, UPGRADE_HEADING, VERSION)
from release_parts.domain.versions import released_versions


def section_of(text, version):
    """The lines under `## <version>` of a CHANGELOG text, or None when that heading is not there."""
    lines = (text or "").split("\n")
    try:
        at = lines.index("## " + version)
    except ValueError:
        return None
    out = []
    for line in lines[at + 1:]:
        if line.startswith("## "):
            break
        out.append(line.rstrip())
    return out


def without_sections(text, versions):
    """The lines of a CHANGELOG text with its `## <version>` sections of `versions` left out (what a release or a fold must not
    change), trailing spaces, a CR and blank lines at the end not counted (the cut writes LF and one final newline)."""
    lines = [l.rstrip() for l in (text or "").split("\n")]
    for version in versions:
        if "## " + version in lines:
            at = lines.index("## " + version)
            end = next((i for i in range(at + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
            lines = lines[:at] + lines[end:]
    while lines and not lines[-1]:
        lines.pop()                                 # the cut ends the file with one newline, whatever the base's end was
    return lines


def entries_of(section):
    """The `- <level>: <line>` lines of a version's section, above its Upgrade notes."""
    top = section[:section.index(UPGRADE_HEADING)] if UPGRADE_HEADING in section else section
    return [l for l in top if ENTRY_LINE.match(l)]


def public_url(public):
    """The git URL of `--public`: `owner/name` is always a GitHub repository (a relative path of that shape is written `./a/b`),
    anything else a git URL or path as given."""
    return "https://github.com/%s.git" % public if OWNER_NAME.fullmatch(public) else public


def unpublished(text, name, tags):
    """The versions of a CHANGELOG text cut but not published (no tag `<name>--v<version>` in `tags`), from the top down to the
    first published one: what the next public release of `name` holds besides its pending change files. Raises Bad when the
    text holds a released version below the top and `tags` hold no tag of `name` at all: a tag list of another repository would
    read every section as unpublished and join published history into the next release."""
    out, versions = [], released_versions(text)
    if len(versions) > 1 and not any(t.startswith(name + "--v") for t in tags):
        raise Bad("plugins/%s/%s has released versions below %s and the public repository holds no tag %s: is --public the "
                  "repository %s is published to?" % (name, CHANGELOG, versions[0], PUBLIC_TAG % (name, "<version>"), name))
    for v in versions:
        if PUBLIC_TAG % (name, v) in tags:
            break
        out.append(v)
    return out


def notes_of(section):
    return [l for l in upgrade_part(section) if l.startswith("- ")]


def changelog_after(text, version, lines, notes, together, drop):
    """A CHANGELOG text with the sections of `drop` taken out and `## <version>` (with the `Released together:` line `together`,
    `lines` and, under the Upgrade notes heading, `notes`) written above its first `## ` heading; LF, one final newline."""
    out, skip = [], False
    for l in (text or "").replace("\r\n", "\n").split("\n"):
        if l.startswith("## "):
            skip = l[3:].strip() in drop
        if not skip:
            out.append(l)
    body = "\n".join(out)
    block = "## %s\n\n%s%s\n\n" % (version, together + "\n\n" if together else "", "\n".join(lines))
    if notes:
        block += "%s\n\n%s\n\n" % (UPGRADE_HEADING, "\n".join(notes))
    m = re.search(r"^## ", body, re.M)
    body = body[:m.start()] + block + body[m.start():] if m else body.rstrip("\n") + "\n\n" + block
    return body.rstrip("\n") + "\n"


def entry(level, line):
    return "- %s: %s" % (level, line)


def note(upgrade):
    return "- %s" % upgrade


def upgrade_part(section):
    """The lines under `### Upgrade notes` of a version's section (empty when it has none)."""
    return section[section.index(UPGRADE_HEADING) + 1:] if UPGRADE_HEADING in section else []


def together_in(section):
    """{plugin: version} of the `Released together:` line of a version's section; {} when it has none, or when it is not one line
    of `<name> X.Y.Z` items joined by `, ` (the export refuses such a line: scripts/export-public.sh together_of, the same rule)."""
    found = [l.rstrip() for l in section or [] if l.startswith(TOGETHER.rstrip())]
    if len(found) != 1 or not found[0].startswith(TOGETHER):
        return {}
    out = {}
    for item in found[0][len(TOGETHER):].split(", "):
        hit = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9_.-]*) (\S+)", item, re.ASCII)
        if not hit or not VERSION.fullmatch(hit.group(2)) or hit.group(1) in out:
            return {}
        out[hit.group(1)] = hit.group(2)
    return out


def together_lines(text, released_only):
    """{version: [its `Released together:` lines]} of the `## X.Y.Z` sections of a CHANGELOG text, the first of a number only,
    split on LF only as git and the export read it; with `released_only`, only those above its first other `## ` heading (a
    private history below it is no release, whatever numbers it holds)."""
    out, cur = {}, None
    for l in (text or "").split("\n"):
        l = l.rstrip()
        if l.startswith("## "):
            v = l[3:].strip()
            if not VERSION.fullmatch(v):
                if released_only:
                    break
                cur = None
                continue
            cur = v if v not in out else None
            if cur:
                out[cur] = []
        elif cur and l.startswith(TOGETHER.rstrip()):
            out[cur].append(l)
    return out


def same_but(old, new, pattern):
    """Whether two texts are equal once every match of `pattern` (a compiled regex) is blanked, line count included."""
    if old is None or new is None:
        return False
    return pattern.sub("", old) == pattern.sub("", new) and old.count("\n") == new.count("\n")


def reworded(was, section, shipped_lines, notes):
    """([(base line, line here)], why) for the lines a fold rewords in its unpublished top section: the base's entries and notes
    against the section's, the consumed ones left out, paired by position. A pair that differs is a reword when both counts stay
    and an entry keeps its `- <level>:` (a note its `- `); `why` names the first pair that is not, and a count that moved pairs
    nothing (the drop and gain checks name those lines)."""
    pairs = []
    for base, here, new in ((entries_of(was), entries_of(section), shipped_lines),
                            ([l for l in upgrade_part(was) if l.startswith("- ")],
                             [l for l in upgrade_part(section) if l.startswith("- ")], notes)):
        rest = [l for l in here if l not in new or l in base]
        if len(rest) != len(base):
            return [], None
        for b, h in zip(base, rest):
            if b == h:
                continue
            lb, lh = ENTRY_LINE.match(b), ENTRY_LINE.match(h)
            if (lb.group(1) if lb else None) != (lh.group(1) if lh else None):
                return [], "a reworded line keeps its `- <level>:`: %s -> %s" % (b[:60], h[:60])
            pairs.append((b, h))
    return pairs, None


def surface_of(text):
    if text is None or text.count(SURFACE[0]) != 1 or text.count(SURFACE[1]) != 1:
        return None
    return text[text.index(SURFACE[0]) + len(SURFACE[0]):text.index(SURFACE[1])].strip()
