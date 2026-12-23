"""The fixed values: bounds, deadlines, the cache's shape, the patterns an answer is read with, the merge evidence's labels."""

import re


DEADLINE = 2.0              # seconds for all the lookups of one SessionStart, both rounds
DOCTOR_DEADLINE = 20.0
WRITE_DEADLINE = 2.0        # the write-time lookup of `--closes`
MAX_START = 12              # distinct anchors looked up per SessionStart (round 1)
MAX_PULLS = 5               # PRs looked up at the pulls endpoint per SessionStart (round 2), not counted in MAX_START
MAX_REOPEN = 3              # reopen checks per SessionStart, inside MAX_START
MAX_DOCTOR = 40
BURST_MAX = 5               # items one SessionStart may close; past it none closes (a burst is more likely a wrong repo or gh)
REOPEN_WINDOW = 86400       # seconds a link-close's issue anchors are checked for a reopen
DOCTOR_UNCHECKED = 20       # unchecked item/anchor lines in one `brain doctor`; the rest is one count line
TTL_ANSWER = 600            # seconds a cached answer is used
TTL_FAILURE = 120           # seconds a failed lookup is not tried again
CACHE_MAX = 200
CACHE_KEEP = 86400
CACHE_FILE = "stale-cache.json"
CACHE_V = 2
CACHE_BYTES = 262144        # 200 entries are about 40 KB: a larger file is not ours
MARKS_MAX = 450             # characters the marks, the summary and the note add to one string (test [S] holds the worst case)
NOTE_MAX = 250              # characters of one string's auto-close line (closed now, reopened, held)
PER_ITEM = 2                # anchors named in one item's mark
LETTERS = ("N", "X", "S", "Q", "R", "T", "F", "D")   # the order of the lookups
HOST = ["--hostname", "github.com"]
JQ = '[.state, .closed_at, (.pull_request.merged_at // ""), (.state_reason // ""), (if .pull_request then "pr" else "issue" end)] | @tsv'


PULLS_JQ = '[.base.ref, .base.repo.default_branch, (.merged_at // ""), (.merge_commit_sha // "")] | @tsv'
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
ANCHOR = re.compile(r"(?:([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+))?#([1-9][0-9]{0,8})")
URL = re.compile(r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/(?:issues|pull)/([1-9][0-9]{0,8})")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
REASON = re.compile(r"[a-z_]{0,20}")
REF = re.compile(r"[A-Za-z0-9._/-]{1,40}")
SHA = re.compile(r"[0-9a-f]{40}")
SHA12 = re.compile(r"[0-9a-f]{12}")
SET_IT = "write owner/name#N (a bare #N resolves only against the one repository its item's other anchors name)"
NOTHING = {"closed": [], "held": 0, "error": None, "noted": (), "stale": [], "sweep": ""}


BLOCKS_ANCHORS = 2           # anchors of a queue item's `blocks` looked up, as many as `closes` may name
SESSION_LINKS = 4            # a session item naming more distinct full links (closes, anchors, text) never closes by itself


# --- the cache ----------------------------------------------------------------------------------------------------------------

ENTRY_FIELDS = {"t", "state", "date", "at", "reason", "pr", "base_ok", "sha", "ref"}


REASONS = ("blocked work done", "closed anchors", "queue without blocks", "untouched")


MERGE_FILE = "merge-evidence.json"      # the merge log's offset read so far and the PRs whose body is still to read
MERGE_LOOK = 10                         # PRs looked up per run; the rest wait for the next one
MERGE_TRIES = 5                         # reads of one PR's body that may fail before it is dropped, named
MERGE_WAIT = 200                        # PRs kept waiting at most; past it the oldest are dropped, each named
LABELS = {"Rules applied:": "held", "Traps met:": "hit"}
CODES_MAX, LABEL_LINE = 12, 300         # codes on one line, characters of one line: past either, the line is not read
END = "--end--"                         # the answer's last line: an answer cut short (a pipe read stops at 4096 bytes) lacks it
PR_KEY = re.compile(r"[a-z0-9_.-]+/[a-z0-9_.-]+#[1-9][0-9]{0,8}")
ANSWERS = "Rule answers:"                # a body with this line answers each rule: held only as the post-check said
BODY_JQ = ('(.body // "" | split("\\n") | .[] | sub("\\r$"; "") | select(test("^ {0,3}(```|~~~)") or startswith("Rules applied:") '
           'or startswith("Traps met:") or startswith("%s")) | .[0:400]), "%s"' % (ANSWERS, END))
