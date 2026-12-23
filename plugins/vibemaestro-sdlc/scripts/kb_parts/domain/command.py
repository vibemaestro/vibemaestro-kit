"""The words of the command line: `new`'s options and the patterns of `kb.py focus`."""
import re

FOCUS_USAGE = "kb.py focus <P> [--repo owner/name]… [--json]"
FOCUS_STATES = ("gate 1", "gate 2", "in progress", "waiting for the owner", "done")
GH_REPO_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9_.-]+$")
SLUG_OF_URL_RX = re.compile(r"[:/]([A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9_.-]+?)(?:\.git)?/?$")


def parse(argv):
    """(date, rest, {"--type": v, "--focus": v, "--jira": v}): the options of `new`, each with its value."""
    date, rest, card, i = None, [], {}, 0
    while i < len(argv):
        if argv[i] == "--date":
            date = argv[i + 1] if i + 1 < len(argv) else ""
            i += 2
        elif argv[i] in ("--type", "--focus", "--jira") and argv[:1] == ["new"]:
            card[argv[i]] = argv[i + 1] if i + 1 < len(argv) else ""
            i += 2
        else:
            rest.append(argv[i])
            i += 1
    return date, rest, card
