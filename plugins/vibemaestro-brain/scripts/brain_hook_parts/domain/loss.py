"""The loss score of a compaction: the live anchors its summary no longer names."""
import re


def anchor_found(anchor, text):
    a = re.escape(anchor)
    pat = ("(?<!\\w)" if re.match(r"\w", anchor) else "") + a + ("(?!\\w)" if re.search(r"\w$", anchor) else "")
    return re.search(pat, text, re.I) is not None


def loss_score(st, summary):
    anchors = sorted({a for it in st["items"].values() if it.get("status") == "live" for a in it.get("anchors") or []})
    if not anchors or summary is None:
        return None
    found = sum(1 for a in anchors if anchor_found(a, summary))
    return round(1 - found / len(anchors), 4)
