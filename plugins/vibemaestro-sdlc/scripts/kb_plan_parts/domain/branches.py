"""What a pull request says: the intent its branch names (key branches), the state of its checks."""
import re

from kb_plan_parts.domain.plan_constants import CI_FAIL


def ci_state(rollup):
    if not rollup:
        return "none"
    pending = False
    for c in rollup:
        concl = (c.get("conclusion") or "").upper()
        state = (c.get("state") or "").upper()
        status = (c.get("status") or "").upper()
        if concl in CI_FAIL or state in CI_FAIL:
            return "fail"
        if c.get("__typename") == "StatusContext" or ("state" in c and "status" not in c):   # a commit status
            pending = pending or state != "SUCCESS"
        elif status != "COMPLETED":                                                       # a check run
            pending = True
    return "pending" if pending else "pass"


KEY_RX = re.compile(r"^[A-Z]{3}-[1-9][0-9]*$")
KEY_BRANCH_RX = re.compile(r"^([A-Z]{3}-[1-9][0-9]*)-(.+)$")
DATE_STEM_RX = re.compile(r"^\d{4}-\d{2}-\d{2}-")


def branch_names(path, fm):
    """The branch names (after `intent/`) of the intent at `path`: its stem, and `<key>-<slug>` when its `key:` is a key."""
    stem = path[len("kb/intent/"):-len(".md")]
    key = str(fm.get("key") or "").strip()
    return [stem] + (["%s-%s" % (key, DATE_STEM_RX.sub("", stem, count=1))] if KEY_RX.match(key) else [])


def key_candidates(names, rest):
    """The kb/intent paths among `names` whose stem, less its date, is the slug of the key branch `rest` (`<key>-<slug>`); [] when
    `rest` is not one. A candidate is that intent only when its `key:` says the same key (branch_names)."""
    m = KEY_BRANCH_RX.match(rest)
    return [n for n in names if n.startswith("kb/intent/") and n.endswith(".md")
            and DATE_STEM_RX.sub("", n[len("kb/intent/"):-3], count=1) == m.group(2)] if m else []
