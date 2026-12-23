"""The shapes the log and the caches are written in: a line's hash, the store's JSON, a head, an empty state, a digest."""
import hashlib
import json
import re

from brain_store_parts.domain.limits import GENESIS


def line_hash(b):
    return hashlib.sha256(b).hexdigest()


def dumps(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


OLDER_TITLE = "## Brain · hot memory v"                 # hot.md as a brain of log format 3 or older wrote it


def head_of(raw):
    return {"seq": len(raw), "sha256": line_hash(raw[-1]) if raw else GENESIS}


def empty_state():
    return {"version": 0, "items": {}, "writer": None, "claimed": None, "takeovers": 0, "spent": [], "retirements": []}


def _retire(st, op, it, status, budget=True):
    it["status"] = status
    it["retired"] = op["t"]
    it["touched"] = op["seq"]
    if budget:                                      # a machine op (link-close) has its own cap, not the session's budget
        st["retirements"].append({"t": op["t"], "session": op["by"]["session"], "bulk": bool(op.get("bulk")), "op": op["op"]})


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def archive_lines(st):
    return [dumps(it) for _, it in sorted(st["items"].items(), key=lambda kv: kv[1]["touched"])
            if it["status"] not in ("live", "queued")]


def cache_head(head, st):
    """A cache's `folded_from`: the head, with the log format the state needs when an older brain cannot fold it (an older
    brain compares it whole, so it folds the log itself and refuses the op it does not know, rather than read this cache)."""
    return dict(head, format=st["format"]) if "format" in st else head


CAPS_KEYS = ("caps", "text_max", "text_caps", "quote_max")
_SIZE = re.compile(r" · [\d,]+/([\d,]+) chars")
