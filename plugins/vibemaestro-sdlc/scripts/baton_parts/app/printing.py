"""The print layer: every line baton prints is a constant format and escaped values."""
import hashlib
import shlex
import sys
import time
import unicodedata


def sha256(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode("utf-8", "surrogateescape")).hexdigest()


def iso_at(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def now_iso():
    return iso_at(time.time())


class Safe(str):
    """Text the print layer built (shown, shown_join): its values are escaped already, so the layer passes it on as it is."""


def shown(fmt, *args):
    """The one way a value gets into a line baton prints: `fmt` is a constant baton writes itself, each arg is escaped with esc
    (a newline in a path cannot start a line of its own), except a Safe (built here) and a number. Without args, fmt as it is."""
    return Safe(fmt % tuple(a if isinstance(a, (Safe, int, float)) else esc(str(a)) for a in args) if args else fmt)


def shown_join(sep, parts):
    """The parts joined by the constant `sep` (a block of lines baton composes), each escaped unless the layer built it."""
    return Safe(sep.join(p if isinstance(p, Safe) else esc(str(p)) for p in parts))


def say(fmt, *args, out=None):
    (out or sys.stdout).write(shown(fmt, *args) + "\n")
    (out or sys.stdout).flush()


def esc(v):
    """v with its C0 and C1 controls, DEL, format characters (Cf) and line or paragraph separators (Zl, Zp) written as \\u{…}:
    text that came from a file or a value cannot redraw or hide a line baton prints."""
    return "".join("\\u{%x}" % ord(c) if ord(c) < 0x20 or 0x7f <= ord(c) <= 0x9f or unicodedata.category(c) in ("Cf", "Zl", "Zp")
                   else c for c in v)


def quoted(v):
    """A value as every call form baton prints shows it: escaped, then single-quoted for the shell (shlex.quote)."""
    return shlex.quote(esc(v))
