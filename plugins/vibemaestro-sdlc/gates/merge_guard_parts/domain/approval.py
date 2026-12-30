"""A plan-approved merge: the artifact's name and size, the plan line of a PR body, what a row covers."""
import re

TOUCH_ARTIFACT, TOUCH_CAP = "trust-touches", 1 << 20
# the words the risk-tier gate puts fifth on a line of a v3 block, in its order: what needs the owner, what it could not judge
GATE_WORDS = (("needs the owner", ("secret", "access", "network", "exposure", "policy", "data", "flux", "money", "sandbox", "check-config",
                                   "code", "platform")),
              ("could not judge", ("render", "kind", "tree")))
PLAN_LINE = re.compile(r"plan:\s*(?:([A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9_.-]+):)?(kb/plans/[A-Za-z0-9._/-]+\.md)#([A-Za-z0-9][A-Za-z0-9._-]*)")


def gate_text(words, refused):
    """What v3 blocks say, in the gate's own form, else '': `needs the owner: <word> \u00d7<n>, ...; could not judge: <word> \u00d7<n>`,
    after why a v3 block, or its words, were refused (none of them count)."""
    parts = [(head, ", ".join("%s \u00d7%d" % (w, words.count(w)) for w in table if w in words)) for head, table in GATE_WORDS]
    return "; ".join(["trust-touches v3 refused: %s" % why for why in refused] + ["%s: %s" % p for p in parts if p[1]])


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
