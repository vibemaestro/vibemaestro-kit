"""The fixed values of the guarded merge: patterns, limits, names, and the usage error."""
import re

SHA_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9_.-]+$")
TAG_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$")
PR_FIELDS = "number,state,isDraft,baseRefName,headRefName,headRefOid,mergeable,changedFiles,url"
# the back-merge lane: the release channel branch, and the head ref prefix of its back-merges
RELEASE_BRANCH, BACKMERGE_PREFIX = "release", "backmerge/"
# what git refuses in a branch name (git check-ref-format --branch): control characters and space, ~ ^ : ? * [ \, "..", "@{",
# "//", a component that starts with "." or ends with ".lock", a leading "/" or "-", a trailing "/" or ".", "@" alone; any other
# name, `+`, `#` and non-ASCII included, is a branch (tests/test-merge-guard.sh compares this with git itself)
BRANCH_BAD = re.compile(r"[\x00-\x20\x7f~^:?*\[\\]|\.\.|@\{|//|^[/-]|(^|/)\.|[/.]$|\.lock(/|$)|^@$")
# a `key: value` or `KEY=value` line whose whole value is a tag (a label, an env variable): the other form of a tag line
KEY_LINE = re.compile(r"""(\s*-?\s*[A-Za-z0-9_.\-/]+\s*[:=]\s*)(["']?)([A-Za-z0-9_][A-Za-z0-9_.-]{0,127})\2(\s*)""")
TIME_RE = re.compile(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(?:\.(\d{1,9}))?(Z|[+-]\d\d:\d\d)")
MERGEABLE_REREADS, MERGEABLE_WAIT_S = 3, 2
TEST_MERGE_READS, TEST_MERGE_WAIT_S = 4, 2           # --behind auto (a): a stale test merge is asked again, 3 times, 2 s apart
PLANNER_TIMEOUT_S = 60
SUITE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
# --behind auto runs the base's planner through this: Python's sockets refuse, then the script runs as __main__ with its argv
NO_NET = ("import os, runpy, socket, sys\n"
          "def _refuse(*a, **k):\n"
          "    raise OSError('the merge guard runs the planner with no network')\n"
          "socket.socket = socket.create_connection = socket.getaddrinfo = socket.socketpair = _refuse\n"
          "sys.argv = sys.argv[1:]\n"
          "sys.path.insert(0, os.path.dirname(sys.argv[0]))\n"
          "runpy.run_path(sys.argv[0], run_name='__main__')\n")
PR_FILES_CAP, COMPARE_FILES_CAP = 3000, 300
LINK_MODES = {"120000": "symlink", "160000": "submodule"}
IGNORED = ("skipped", "neutral")
LOG_NAME = "merge-log.jsonl"
# the first segment a --behind-ok-clean glob may not start with: test code, plugin code, CI, the guard's own config and rules
DOC_ROOTS_REFUSED = ("tests", "test", "plugins", ".github", ".vibemaestro")
# Markdown an agent loads as instructions wherever it stands (by the name before its first dot: CLAUDE.local.md,
# AGENTS.override.md), and the directories that hold such files: never in the docs class of --behind auto (a name list, so the
# config's rules directories are refused too: doc_path's `cfg`)
AGENT_MD = ("claude", "agents", "agent", "gemini", "qwen", "crush", "skill")
AGENT_DIRS = ("skills", "agents", "commands", "rules", "prompts", "hooks")


class Usage(Exception):
    pass


MERGE_BASE = "; merge the base into the branch"
# a back-merge is never updated from the base: a conflict is resolved once, above the release tip (skill release)
BACKMERGE_RESOLVE = ("a back-merge: resolve it as one merge commit of the release tip and the base, made from the release tip "
                     "and pushed to the back-merge branch (skill release)")
