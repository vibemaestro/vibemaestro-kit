"""The verdicts of one run, as they are said."""
import json
import re

from merge_guard_parts.app.cli import say

CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def plain(text):
    """The text with each control character escaped as in JSON: a path or check name with a line break cannot print a line of
    its own (kit:owner-merge reads the verdict lines)."""
    return CONTROL.sub(lambda m: json.dumps(m.group())[1:-1], text)


class Verdicts(object):
    def __init__(self):
        self.items = []

    def _add(self, name, verdict, detail, notes=()):
        self.items.append((name, verdict))
        say("  %-4s  %s: %s" % (verdict, name, plain(detail)))
        for n in notes:
            say("        %s" % plain(n))

    def cond(self, name, good, detail, notes=()):
        self._add(name, "ok" if good else "FAIL", detail, notes)

    def na(self, name, detail):
        self._add(name, "n/a", detail)

    def unknown(self, name, detail, notes=()):
        self._add(name, "??", detail, notes)

    def failed(self):
        return [n for n, v in self.items if v == "FAIL"]

    def unknowns(self):
        return [n for n, v in self.items if v == "??"]
