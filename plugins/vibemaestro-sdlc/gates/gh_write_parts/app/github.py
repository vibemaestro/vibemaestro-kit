"""The one door to GitHub: gh api through the allowlist, and an issue's labels."""
import gate_common as G
import json
import os
import re
import shutil
import subprocess
import tempfile
from backends import json_values

from gh_write_parts.domain.constants import GH_TIMEOUT_S
from gh_write_parts.domain.shapes import allowed
from gh_write_parts.app.failures import NotFound, Rejected


def api(method, path, payload=None, pages=False):
    """One `gh api` call through the allowlist; the parsed JSON (a list of every element with `pages`)."""
    if not allowed(method, path, payload):
        raise G.Infra("refused by the call allowlist: %s %s" % (method, path))
    exe = shutil.which("gh")
    if not exe:
        raise G.Infra("no gh on PATH")
    args = [exe, "api", path] if method == "GET" else [exe, "api", "-X", method, path]
    tmp = None
    try:
        if payload is not None:
            fd, tmp = tempfile.mkstemp(prefix="gh-write-", suffix=".json")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False)
            args += ["--input", tmp]
        if pages:
            args.append("--paginate")
        try:
            p = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               timeout=GH_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            raise G.Infra("gh api %s %s timed out after %ds" % (method, path, GH_TIMEOUT_S))
    finally:
        if tmp:
            os.unlink(tmp)
    err = p.stderr.decode("utf-8", "replace").strip()
    if p.returncode != 0:
        if "HTTP 404" in err:
            raise NotFound("not found: %s" % path)
        if method != "GET" and path != "graphql" and re.search(r"\bHTTP 4(?!08)[0-9][0-9]\b", err):     # 408: the server timed out, outcome unknown
            raise Rejected("gh api %s %s was refused: %s" % (method, path, err[:200]))
        raise G.Infra("gh api %s %s failed: %s" % (method, path, err[:200]))
    vals = json_values(p.stdout.decode("utf-8", "replace"))
    if not pages:
        if len(vals) != 1:
            raise G.Infra("gh api %s printed %d JSON values, not 1" % (path, len(vals)))
        return vals[0]
    out = []
    for v in vals:
        if not isinstance(v, list):
            raise G.Infra("gh api %s: a page is not a list" % path)
        out.extend(v)
    return out


def get(path, pages=False):
    return api("GET", path, None, pages)


def label_names(obj):
    """The names of an issue's labels, sorted. A label this cannot read would be dropped from the PATCH, so it stops the op."""
    got = obj.get("labels") or []
    if not all(isinstance(x, dict) and isinstance(x.get("name"), str) for x in got):
        raise G.Infra("a label of the issue has no name")
    return sorted(x["name"] for x in got)


def label_sets(op, obj, canon):
    """(before, after), both sorted: the issue's live labels, and those less `remove` plus `add` (GitHub names a label whatever the
    case; `canon` maps each `add` name to the repository's own spelling)."""
    before = label_names(obj)
    gone = {x.lower() for x in op.remove}
    after = {x.lower(): x for x in before if x.lower() not in gone}
    for x in op.add:
        after.setdefault(x.lower(), canon.get(x, x))
    return before, sorted(after.values())
