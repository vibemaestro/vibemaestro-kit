"""A plan-approved merge: the artifact's name and size, the plan line of a PR body, what a row covers."""
import re

TOUCH_ARTIFACT, TOUCH_CAP = "trust-touches", 1 << 20
PLAN_LINE = re.compile(r"plan:\s*(?:([A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9_.-]+):)?(kb/plans/[A-Za-z0-9._/-]+\.md)#([A-Za-z0-9][A-Za-z0-9._-]*)")


def change_text(c):
    return "%s %s:%s%s%s" % (c["kind"], c["repo"], c["path"], " " + c["object"] if c.get("object") else "",
                             " Stops: " + c["stops"] if c.get("stops") else "")


def covers(t, c):
    """True when the touch t of a signed row names the change c: its kind, repository, path (every file under a `test` directory
    ending in `/`), object and Stops."""
    path = t.get("path") or ""
    return (t.get("kind") == c["kind"] and str(t.get("repo")).lower() == c["repo"].lower() and t.get("object") == c["object"]
            and t.get("stops") == c["stops"] and (path == c["path"] or c["kind"] == "test" and path.endswith("/")
                                                  and c["path"].startswith(path)))
