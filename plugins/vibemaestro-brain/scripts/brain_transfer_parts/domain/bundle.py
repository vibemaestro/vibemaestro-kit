"""A bundle's fixed values, its strict JSON, the texts it holds and which items a selection takes."""
import json
import re

# Set by brain_transfer.py when it loads: the names kept there that these read.
IMPORT_IDS = None

BUNDLE_MAGIC = "vibemaestro-brain"
BUNDLE_VERSION = 1                  # kept whole, so that a later envelope (a passphrase) can wrap a version-1 bundle unchanged
BUNDLE_MAX = 64 * 1024 * 1024       # bytes: export refuses past it, a read refuses a larger file
BUNDLE_SCOPES = ("all", "global", "project")
PLACEHOLDERS = ("<project>", "<brain-state>", "<state-home>", "<claude-dir>", "~")
NAME_RE = re.compile(r"[A-Za-z0-9._-]{1,40}")
KEY_RE = re.compile(r"[0-9a-f]{12}")
HASH_RE = re.compile(r"[0-9a-f]{64}")
DIALOG_MAX = 20000                  # UTF-16 units of one owner import's dialog: a design value, not measured
TIME_SKEW = 300                     # seconds a time in a bundle may run ahead of this clock


def _pairs(kv):
    out = {}
    for k, v in kv:
        if k in out:
            raise ValueError("a repeated key")      # two readers could take two different values
        out[k] = v
    return out


def _no_constant(name):
    raise ValueError("%s is not JSON" % name)


def strict_json(text):
    """JSON with no repeated key and no NaN or Infinity."""
    return json.loads(text, object_pairs_hook=_pairs, parse_constant=_no_constant)


def texts_of(objs):
    """Every text string of the ops or items `objs`, keys included, at any depth, but the ids and hashes the brain writes
    itself where it writes them (`structural`)."""
    out = []

    def walk(x, path):
        if isinstance(x, str):
            if not structural(path):
                out.append(x)
        elif isinstance(x, dict):
            for k, v in x.items():
                out.append(k) if isinstance(k, str) else None
                walk(v, path + (k,))
        elif isinstance(x, list):
            for v in x:
                walk(v, path + (None,))
    for o in objs:
        walk(o, ())
    return out


def structural(path):
    """The string at `path` (its keys from an op or an item down) is an id or a hash the brain writes itself."""
    return (path in (("prev",), ("session",), ("by", "session"), ("confirm", "record"))
            or (len(path) >= 2 and path[-2] == "import" and path[-1] in IMPORT_IDS))


def item_scope(it):
    """A goal's or a decision's scope: `global`, else `project` (a decision that stores none is the project's)."""
    return "global" if it.get("scope") == "global" else "project"


ITEM_WRITERS = ("add", "overflow-add", "owner-add", "supersede", "owner-supersede", "owner-demote")


def wrote_by(ops):
    """{item id: the seq of the line that wrote it}: only an op that writes an item counts (an `item` key on any other op is
    nothing the fold reads, and must not pass for the writer of a line carried with a placeholder)."""
    return {op["item"]["id"]: op.get("seq") for op in ops if op.get("op") in ITEM_WRITERS
            and isinstance(op.get("item"), dict) and isinstance(op["item"].get("id"), str)}


def selection_seqs(st, ops, scope):
    """The seqs of the lines a selection carries: those that wrote each live goal and decision of `scope` and every item of its
    supersede chain (the owner's words may sit on the first)."""
    wrote, seqs = wrote_by(ops), set()
    for it in st["items"].values():
        if it["status"] == "live" and it["id"][0] in ("G", "D") and item_scope(it) == scope:
            x, seen = it, set()
            while x is not None and x["id"] not in seen:
                seen.add(x["id"])
                seqs.add(wrote[x["id"]])
                x = st["items"].get(x.get("supersedes")) if isinstance(x.get("supersedes"), str) else None
    return sorted(seqs)
