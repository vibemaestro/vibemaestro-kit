"""The fixed values of the plan table: column words, the patterns of its cells, limits, the usage line."""
import re

COLUMNS = {                                   # header words (lower case, parentheses dropped) → the column
    "row": "row", "pr": "row", "hàng": "row",
    "must be true": "must", "title": "must", "delivers": "must", "phải đúng": "must",
    "acceptance": "acceptance", "nghiệm thu": "acceptance",
    "depends on": "depends", "phụ thuộc": "depends",
    "version": "version", "phiên bản": "version",
    "model": "model",
    "current state": "current", "hiện trạng": "current",
    "shared files": "shared", "file chung": "shared",
    "trust touches": "touches",
    "link": "link", "liên kết": "link",
}
DECISIONS_RX = re.compile(r"\b(decisions?|quyết định)\b", re.I)   # a `## …` heading of owner decisions ("Decisions", "Owner decisions")
ROW_ID_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
PLAN_REF_RX = re.compile(r"^(kb/plans/[^#\s]+\.md)#([A-Za-z0-9][A-Za-z0-9._-]*)$")
KB_PATH_RX = re.compile(r"(?:(?<=(?<!\.)\./)|(?<![\w/.-]))(kb/[A-Za-z0-9._/-]+?\.md)(?![A-Za-z0-9_/-]|\.[A-Za-z0-9])(#[A-Za-z0-9][A-Za-z0-9._-]*)?")
RAW_REL_RX = re.compile(r"(?<![\w/.-])((?:\.\./)+[A-Za-z0-9._/-]+?\.md)(?![A-Za-z0-9_/-]|\.[A-Za-z0-9])(#[A-Za-z0-9][A-Za-z0-9._-]*)?")
MD_LINK_RX = re.compile(r"\]\(\s*([^)\s#]+\.md)(#[A-Za-z0-9][A-Za-z0-9._-]*)?\s*\)")      # a relative markdown link `[x](../a.md)`
PR_RX = re.compile(r"(?<![\w#&/])#(\d+)\b")                               # `#N`, not `o/r#N`, not `…/#N` in a URL
PULL_RX = re.compile(r"https?://[^\s/]+/([^\s/]+/[^\s/]+)/pull/(\d+)\b")  # a PR URL: counted only when it is this repository's
BRANCH_RX = re.compile(r"(?<![\w/.-])(intent/[A-Za-z0-9._/-]+)")          # the whole token: no backtracking to a shorter prefix
VERSION_RX = re.compile(r"([A-Za-z][A-Za-z0-9_.-]*)\s+v?(\d+\.\d+\.\d+)\b")
SHA_RX = re.compile(r"@([0-9a-f]{7,40})\b", re.I)                                # the recon SHA of a Current state cell
MERGE_MAIN_RX = re.compile(r"\(?\s*merge main\s*\)?", re.I)
DROPPED_RX = re.compile(r"^(?:dropped|bỏ)\b\s*:?\s*(.*)$", re.I)
NONE_CELL = ("", "—", "–", "-", "none", "không")
GH_TIMEOUT = 60
PR_LIMIT = 1000
CI_FAIL = {"FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE", "ERROR"}
USAGE = "kb.py plan status <plan file> [--json] | kb.py check plan <plan file> | kb.py check links [--base REF | --all]"
