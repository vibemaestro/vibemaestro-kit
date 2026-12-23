"""The fixed values of the engine: exit codes, limits, the op kinds, the shapes it accepts, the calls it may make."""
import re

OK, FAIL, INFRA, USAGE = 0, 1, 2, 64
GH_TIMEOUT_S = 60
MAX_OPS = 20
MAX_BODY = 65536
MAX_FILE = 1 << 20
ARCHIVED_KEPT = 100
KINDS = {
    "issue-create": ({"title", "marker"}, {"labels", "id", "infra"}, True),
    "issue-comment": ({"issue", "marker"}, {"closed_ok"}, True),
    "comment-edit": ({"comment"}, set(), True),
    "issue-edit": ({"issue"}, {"title"}, None),
    "issue-labels": ({"issue"}, {"add", "remove"}, False),
    "pr-body-edit": ({"pr"}, set(), True),
    "issue-reopen": ({"issue"}, set(), False),
    "issue-close": ({"issue", "reason"}, {"marker"}, None),     # its body keys are `comment`, `comment_file` (BODY_KEYS_CLOSE)
    "pr-close": ({"pr", "head"}, set(), False),
    "pr-ready": ({"pr", "head"}, set(), False),
    "pr-create": ({"base", "branch", "head", "title", "draft"}, set(), True),
    "file-pr": ({"base", "branch", "path", "content_file", "content_sha256", "title", "draft"}, set(), True),
}                                                       # kind: (required keys, optional keys, body: required / optional / none)
BODY_KEYS = {"body", "body_file", "sha256"}
BODY_KEYS_CLOSE = {"comment", "comment_file", "sha256"}      # issue-close's closing comment is a body under these names
REPO_RE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
ID_RE = re.compile(r"[a-z][a-z0-9-]{0,31}")
TOKEN_RE = re.compile(r"\{\{issue:([^{}]*)\}\}")
SHA_RE = re.compile(r"[0-9a-f]{64}")
HEAD_RE = re.compile(r"[0-9a-f]{40}")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
BRANCH_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._/-]{0,199}")
SEGMENT_RE = re.compile(r"[A-Za-z0-9._-]{1,100}")
FENCED_DIRS = (".github/workflows/", ".github/actions/", ".claude/")   # workflows, Claude Code's project settings: file-pr never writes one
GIT_NAMES = re.compile(r"HEAD|[A-Z_]+_HEAD|AUTO_MERGE|BISECT_EXPECTED_REV")      # git's own root refs (FETCH_HEAD, …)
FILE_MODES = ("100644", "100755")                       # a regular file, plain or executable: what file-pr may replace
NOREPLY_HOST = "users.noreply.github.com"
RETRACTED = "Retracted: the baton run that posted this comment was undone."
REASONS = ("completed", "not_planned")
CLOSE_REASONS = ("completed", "not_planned", "duplicate")    # a reason undo may close with again
_R = r"repos/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"
WRITES = (
    ("POST", re.compile(r"%s/issues" % _R), {"title", "body", "labels"}),
    ("POST", re.compile(r"%s/issues/[0-9]+/comments" % _R), {"body"}),
    ("PATCH", re.compile(r"%s/issues/[0-9]+" % _R), {"title", "body", "state", "state_reason", "labels"}),
    ("PATCH", re.compile(r"%s/issues/comments/[0-9]+" % _R), {"body"}),
    ("PATCH", re.compile(r"%s/pulls/[0-9]+" % _R), {"body", "state"}),
    ("POST", re.compile(r"%s/pulls" % _R), {"title", "body", "head", "base", "draft"}),
    ("POST", re.compile(r"%s/git/blobs" % _R), {"content", "encoding"}),
    ("POST", re.compile(r"%s/git/trees" % _R), {"base_tree", "tree"}),
    ("POST", re.compile(r"%s/git/commits" % _R), {"message", "tree", "parents", "author", "committer"}),
    ("POST", re.compile(r"%s/git/refs" % _R), {"ref", "sha"}),
)
READS = re.compile(r"%s(?:/[A-Za-z0-9_.%%/-]*)?(?:\?[A-Za-z0-9_=&%%.-]*)?" % _R)
# The login the author check and the creator filter compare with. `GET user` answers HTTP 403 to a GitHub App installation token
# (the sandbox pod); this query answers it with the app's login, the same string REST shows as `user.login`.
VIEWER_QUERY = "query{viewer{login}}"
VIEWER_ID_QUERY = "query{viewer{login databaseId}}"
# pr-ready and its undo: the only GraphQL writes, each on one pull request named by its node id (REST has no ready/draft call).
READY_MUTATION = "mutation($id:ID!){markPullRequestReadyForReview(input:{pullRequestId:$id}){pullRequest{isDraft}}}"
DRAFT_MUTATION = "mutation($id:ID!){convertPullRequestToDraft(input:{pullRequestId:$id}){pullRequest{isDraft}}}"
LOST = "the write may have landed and the list does not show it yet: left for the owner"
