"""What main prints through, and `help <topic>`."""
import os
import sys

from baton_parts.domain.constants import HELP_TOPICS, NOINPUT, OK, USAGE
from baton_parts.app.printing import say

# Set by baton.py when it loads (by the copy loaded last): its handle.
B = None


class SafeOut:
    """stdout that a closed pipe (`baton.py run … | head`) cannot break: once a write fails it is dropped (the run log goes on)."""

    def __init__(self, stream):
        self.stream, self.dead = stream, False

    def write(self, text):
        if not self.dead:
            try:
                self.stream.write(text)
            except OSError:
                self._drop()

    def flush(self):
        if not self.dead:
            try:
                self.stream.flush()
            except OSError:
                self._drop()

    def _drop(self):
        self.dead = True
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), self.stream.fileno())   # Python's exit flush must not fail either
        except (OSError, ValueError):
            pass


def help_topic(rest):
    """help <topic>: print one reference file of the batonrun skill as it is."""
    if len(rest) != 1 or rest[0] not in HELP_TOPICS:
        say("baton: usage: baton.py help <topic>; the topics are %s", ", ".join(HELP_TOPICS), out=sys.stderr)
        return USAGE
    try:
        with open(os.path.join(B.HELP_DIR, rest[0] + ".md"), encoding="utf-8") as f:
            sys.stdout.write(f.read())
    except OSError as e:
        say("baton: cannot read the topic %s: %s", rest[0], e.strerror or e, out=sys.stderr)
        return NOINPUT
    return OK
