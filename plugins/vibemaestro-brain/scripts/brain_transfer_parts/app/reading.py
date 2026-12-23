"""Read a bundle strictly: its shape, and the filter an import takes."""
import os

import brain_store as s

from brain_transfer_parts.domain.bundle import (
    BUNDLE_MAGIC, BUNDLE_SCOPES, BUNDLE_VERSION, HASH_RE, KEY_RE, NAME_RE, PLACEHOLDERS)

# Set by brain_transfer.py when it loads: the names kept there that these read.
BUNDLE_KEYS = None


def bundle_shape(b):
    """The problems of a bundle's shape: its keys, version, format, project, scope, head and the shape of its log."""
    if not isinstance(b, dict):
        return ["it is not a JSON object"]
    if set(b) != BUNDLE_KEYS:
        missing, extra = sorted(BUNDLE_KEYS - set(b)), sorted(set(b) - BUNDLE_KEYS)
        return ["its keys are not a bundle's%s%s" % ("; missing: " + ", ".join(missing) if missing else "",
                                                       "; unknown: " + ", ".join(s.printable(k)[:30] for k in extra[:5])
                                                       if extra else "")]
    out = []
    if b["bundle"] != BUNDLE_MAGIC:
        out.append("it is not a vibemaestro-brain bundle")
    if not s._isint(b["version"]) or b["version"] < 1:
        out.append("its version is not a number")
    elif b["version"] > BUNDLE_VERSION:
        out.append("its version %d is newer than this brain reads (%d): update vibemaestro-brain" % (b["version"], BUNDLE_VERSION))
    if not s._isint(b["format"]) or b["format"] < 1:
        out.append("its log format is not a number")
    elif b["format"] > s.FORMAT:
        out.append("its log format %d is newer than this brain folds (%d): update vibemaestro-brain" % (b["format"], s.FORMAT))
    p = b["project"]
    if not (isinstance(p, dict) and set(p) == {"name", "key"} and isinstance(p["name"], str) and NAME_RE.fullmatch(p["name"])
            and isinstance(p["key"], str) and KEY_RE.fullmatch(p["key"])):
        out.append("its project is not a name and a key")
    if not isinstance(b["scope"], str) or b["scope"] not in BUNDLE_SCOPES:
        out.append("its scope is not all, global or project")
    if not isinstance(b["exported"], str) or s.parse_iso(b["exported"]) is None:
        out.append("its export time is not a time")
    h = b["head"]
    if not (isinstance(h, dict) and set(h) == {"seq", "sha256"} and s._isint(h["seq"]) and h["seq"] >= 0
            and isinstance(h["sha256"], str) and HASH_RE.fullmatch(h["sha256"])):
        out.append("its head is not a seq and a hash")
    lines = b["log"]
    if not isinstance(lines, list) or not all(
            isinstance(e, dict) and set(e) in ({"seq", "line"}, {"seq", "line", "sha256"}) and s._isint(e["seq"])
            and isinstance(e["line"], str) and (isinstance(e.get("sha256", "0" * 64), str) and HASH_RE.fullmatch(e.get("sha256", "0" * 64)))
            for e in lines):
        out.append("its log is not a list of lines")
    if not (isinstance(b["items"], list) and all(isinstance(i, dict) and isinstance(i.get("id"), str) for i in b["items"])
            and isinstance(b["queue"], dict) and all(isinstance(v, list) for v in b["queue"].values())
            and isinstance(b["ledger"], dict) and all(isinstance(v, dict) for v in b["ledger"].values())):
        out.append("its items, queue or ledger is not a copy's shape")
    if not isinstance(b["placeholders"], list) or not all(isinstance(x, str) and x in PLACEHOLDERS for x in b["placeholders"]):
        out.append("its placeholders are not the brain's")
    return out


def filter_dir(d):
    """The directory the sensitive-value filter runs in: the brain's state directory, else its root, else /."""
    return next((x for x in (d, s.state_root()) if x and os.path.isdir(x)), os.sep)
