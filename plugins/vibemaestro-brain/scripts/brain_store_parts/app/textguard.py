"""The guards on a stored text: characters that show as nothing or pass for another, a line made printable, a child's environment."""
import contextlib
import os
import unicodedata

from brain_store_parts.domain.limits import FIELD_MAX, LIST_MAX
from brain_store_parts.domain.layout import units

# Set by brain_store.py when it loads: its handle and the names kept there that these read.
EMOJI_BASES = None
FLAG_TAGS = None
INVISIBLE = None
Refused = None
S = None
ignorable = None
sdlc_file = None

# not "Cn": an older Python's tables call a newer emoji unassigned; noncharacters (never assigned) are refused by is_bad
BAD_CATEGORIES = ("Cc", "Cf", "Cs", "Co", "Zl", "Zp")
SELECTORS = (0xFE0E, 0xFE0F)
MARKS_RUN_MAX = 8                                   # combining marks in a row: Vietnamese 2, Tibetan stacks 6; 149 smear a line


def check_text(field, value, required=True, cap=None):
    """Refuse (1) an empty, blank, control-holding or over-long field; `cap` overrides the field's own (a session's text)."""
    if value is None or value == "":
        if required:
            raise Refused(1, "%s is empty" % field)
        return
    if value.isascii() and value.isprintable():     # no mark, control, format or selector: only blank and long to check
        if not value.strip():
            raise Refused(1, "%s is blank: only spaces or marks that show nothing on their own" % field)
    elif not any(not c.isspace() and unicodedata.category(c) not in ("Mn", "Me") for c in value):
        raise Refused(1, "%s is blank: only spaces or marks that show nothing on their own" % field)
    elif _marks_run(value) > MARKS_RUN_MAX:
        raise Refused(1, "%s stacks more than %d combining marks on one character" % (field, MARKS_RUN_MAX))
    bad = [] if value.isascii() and value.isprintable() else [c for c in value if is_bad(c)]
    bad += [c for i, c in enumerate(value) if ord(c) in SELECTORS and not selector_fits(value, i)] if not value.isascii() else []
    if bad:
        raise Refused(1, "%s holds a control or format character (U+%04X); refused so the render stays one clean line"
                      % (field, ord(bad[0])))
    cap = FIELD_MAX[field] if cap is None else cap
    if units(value) > cap:                          # as Claude Code counts a hook string: an emoji is 2
        raise Refused(1, "%s is %d characters (UTF-16 units: an emoji counts 2), over its cap of %d" % (field, units(value), cap))


def _marks_run(value):
    """The longest run of visible combining marks; selectors and other default-ignorables are the selector rule's."""
    run = best = 0
    for c in value:
        run = run + 1 if unicodedata.category(c) in ("Mn", "Me") and not ignorable(c) else 0
        best = max(best, run)
    return best


def check_list(field, values):
    if len(values) > LIST_MAX:
        raise Refused(1, "more than %d %ss" % (LIST_MAX, field))
    for v in values:
        check_text(field, v)


def selector_fits(value, i):
    """value[i] is a selector right after a non-ASCII symbol (an emoji's presentation), or inside a keycap."""
    prev = value[i - 1] if i else ""
    if prev in "0123456789#*" and prev:
        return value[i + 1:i + 2] == "\u20e3"
    return bool(prev) and ord(prev) > 0x7F and (unicodedata.category(prev) in ("So", "Sm") or ord(prev) in EMOJI_BASES)


def skeleton(t):
    if t.isascii():                                 # no mark, no ignorable, and NFKC keeps ASCII as it is
        return t
    return unicodedata.normalize("NFKC", "".join(c for c in t if unicodedata.category(c) not in ("Mn", "Me") and not ignorable(c)))


def is_bad(c):
    o = ord(c)
    return (unicodedata.category(c) in BAD_CATEGORIES or o in INVISIBLE or 0xFDD0 <= o <= 0xFDEF
            or o & 0xFFFE == 0xFFFE or (ignorable(c) and o not in SELECTORS))


def escaped(text):
    """A stored text shown inside `"…"` (the owner's dialog, the 7-line card): a backslash as `\\\\`, then a `"` as `\\"`, so a
    lesson's or a fact's text, which the session wrote, cannot end the quotes it is shown in."""
    return clean_line(text).replace("\\", "\\\\").replace('"', '\\"')


_OLDER_RULES = []                                   # non-empty inside older_rules()


@contextlib.contextmanager
def older_rules():
    """Render as an older brain did for a moment: every joiner and tag dropped, a `where` cut at 30 units (doctor
    tells that brain's hot.md from an edited one)."""
    saved, S.WHERE_SHOWN = S.WHERE_SHOWN, 30
    _OLDER_RULES.append(True)
    try:
        yield
    finally:
        S.WHERE_SHOWN = saved
        _OLDER_RULES.pop()


def _joinable(c):
    """A character a ZWJ or ZWNJ may stand beside in the render: shown, not a space, not ASCII (no ASCII letter joins)."""
    return ord(c) > 0x7F and not c.isspace() and not is_bad(c)


def clean_line(s):
    """The render backstop: drop every control, format, noncharacter or invisible character, except a ZWJ or ZWNJ between two
    shown non-ASCII characters (an emoji sequence, a Persian or Indic word) and the tags of an RGI subdivision flag (U+1F3F4,
    then `gbeng`, `gbsct` or `gbwls` as tags, then U+E007F): there they join what is shown, elsewhere they would hide it (a tag
    run is invisible ASCII a reader of the render would never see)."""
    if isinstance(s, str) and s.isascii() and s.isprintable():     # nothing to drop, and the render's hot path
        return s
    s = str(s)
    if _OLDER_RULES:                                # doctor re-rendering as an older brain did
        return "".join(c for c in s if not is_bad(c))
    out, i, n = [], 0, len(s)
    while i < n:
        c = s[i]
        if c == "\U0001F3F4":
            flag = next((t for t in FLAG_TAGS if s.startswith(t, i + 1)), None)
            if flag:
                out.append(c + flag)
                i += 1 + len(flag)
                continue
        if c in "‌‍":
            if out and _joinable(out[-1][-1]) and i + 1 < n and _joinable(s[i + 1]):
                out.append(c)
        elif not is_bad(c):
            out.append(c)
        i += 1
    return "".join(out)


def printable(s):
    """One line safe for a terminal: every bad character, the newline included (it could forge a line), shown as \\uXXXX."""
    return "".join(c if not is_bad(c) else "\\u%04x" % ord(c) for c in str(s))


def sdlc_filter():
    """Path of vibemaestro-sdlc's gates/pr_sensitive.py: the plugin registry first, then the marketplace layout; else None."""
    return sdlc_file(os.path.join("gates", "pr_sensitive.py"))


def utf8_env():
    """The environment for a Python child that reads or prints text: UTF-8 on its pipes, as this side writes and reads them
    (Windows' default is the system code page, which lacks Vietnamese)."""
    return dict(os.environ, PYTHONIOENCODING="utf-8")
