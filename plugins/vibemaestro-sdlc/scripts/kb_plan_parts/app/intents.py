"""The intents of a plan's rows: in the working tree, at a commit, by branch name; a plugin's version at a commit."""
import json
import os
import re

from kb_plan_parts.domain.branches import KEY_BRANCH_RX, branch_names, key_candidates
from kb_plan_parts.app.plan_text import _front
from kb_plan_parts.app.vcs import _git, git_has, git_read_many


def local_intents(root):
    """{path: frontmatter} of kb/intent/*.md in the working tree."""
    out = {}
    d = os.path.join(root, "kb", "intent")
    for n in sorted(os.listdir(d)) if os.path.isdir(d) else ():
        if n.endswith(".md"):
            try:
                with open(os.path.join(d, n), encoding="utf-8") as f:
                    out["kb/intent/" + n] = _front(f.read())
            except (OSError, UnicodeDecodeError):
                continue
    return out


def intent_of_branch(root, rest):
    """The kb/intent path in the working tree of the branch `intent/<rest>` (any prefix): `kb/intent/<rest>.md`, else the intent
    whose `key:` names the branch; None when neither."""
    if os.path.isfile(os.path.join(root, "kb", "intent", rest + ".md")):
        return "kb/intent/%s.md" % rest
    d = os.path.join(root, "kb", "intent")
    for p in key_candidates(["kb/intent/" + n for n in sorted(os.listdir(d))] if os.path.isdir(d) else [], rest):
        try:
            with open(os.path.join(root, p), encoding="utf-8") as f:
                if rest in branch_names(p, _front(f.read())):
                    return p
        except (OSError, UnicodeDecodeError):
            continue
    return None


def intent_names_at(root, gh, rev):
    """The kb/intent/ paths at commit `rev`: `git ls-tree` when it is local, else the contents API."""
    if git_has(root, rev):
        rc, out = _git(root, "ls-tree", "--name-only", rev, "--", "kb/intent/")
        return out.decode("utf-8", "replace").split("\n") if rc == 0 else []
    got = gh.json(["api", "repos/{owner}/{repo}/contents/kb/intent?ref=%s" % rev])
    return ["kb/intent/" + x["name"] for x in got if isinstance(x, dict) and isinstance(x.get("name"), str)] if isinstance(got, list) else []


def manifest_version(root, gh, sha, name):
    """The version `name` has at commit `sha`: its manifest's `version`, else (a manifest with none: the private kit) the released
    version its CHANGELOG.md records (the first `## ` heading when it is X.Y.Z); None when neither can be read."""
    cands = ["plugins/%s/.claude-plugin/plugin.json" % name, "plugins/vibemaestro-%s/.claude-plugin/plugin.json" % name,
             ".claude-plugin/plugin.json", "package.json"]
    logs = ["plugins/%s/CHANGELOG.md" % name, "plugins/vibemaestro-%s/CHANGELOG.md" % name]
    texts = git_read_many(root, ["%s:%s" % (sha, p) for p in cands + logs]) if git_has(root, sha) else {}
    read = lambda p: texts.get("%s:%s" % (sha, p)) if texts else gh.file_at(sha, p)[0]
    found = None
    for p in cands:
        t = read(p)
        if not t:
            continue
        try:
            m = json.loads(t)
        except ValueError:
            continue
        if isinstance(m, dict) and m.get("name") in (name, "vibemaestro-" + name):
            if m.get("version"):
                return str(m["version"])
            found = p
            break
    released = None
    if found and found.startswith("plugins/"):
        for line in (read(found.rsplit("/.claude-plugin/", 1)[0] + "/CHANGELOG.md") or "").split("\n"):
            if line.startswith("## "):
                v = line[3:].strip()
                released = v if re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", v) else None
                break
    return released if found else None


def gather_intents(root, gh, prs, src=None):
    """{path: frontmatter + path, source (+ pr)} of every intent: in the working tree (`src`, {path: text} read from another
    repository's default branch, in its place), at each PR head (open) or merge commit (merged) of an `intent/` branch, then on
    origin/intent/* refs (this repository only)."""
    base = local_intents(root) if src is None else {p: _front(t or "") for p, t in src.items()
                                                    if p.startswith("kb/intent/") and p.endswith(".md")}
    intents = {p: dict(fm, path=p, source="working tree" if src is None else "default branch") for p, fm in base.items()}
    named = lambda: {b: p for p, fm in sorted(intents.items()) for b in branch_names(p, fm)}  # noqa: E731
    # a key branch's intent is found by listing kb/intent/ at that commit (key_candidates) and reading the one whose `key:` names it
    if prs is not None:
        want, local_named = [], named()
        for p in prs:
            b = p.get("headRefName") or ""
            if not b.startswith("intent/") or p["state"] == "CLOSED":
                continue
            rest = b[len("intent/"):]
            if rest in local_named:
                intents[local_named[rest]].setdefault("pr", p["number"])
                continue
            sha = p["headRefOid"] if p["state"] == "OPEN" else (p.get("mergeCommit") or {}).get("oid")
            if sha:
                keyed = key_candidates(intent_names_at(root, gh, sha), rest) if KEY_BRANCH_RX.match(rest) else []
                want.extend((p, rest, path, sha) for path in ["kb/intent/%s.md" % rest] + keyed)
        local = git_read_many(root, ["%s:%s" % (sha, path) for _p, _r, path, sha in want if git_has(root, sha)])
        for p, rest, path, sha in want:
            key = "%s:%s" % (sha, path)
            text = local.get(key) if key in local else gh.file_at(sha, path)[0]
            fm = _front(text) if text is not None else None
            if fm is not None and path not in intents and rest in branch_names(path, fm):
                intents[path] = dict(fm, path=path, pr=p["number"],
                                     source="PR #%d %s" % (p["number"], "head" if p["state"] == "OPEN" else "merge commit"))
    if src is not None:
        return intents
    rc, out = _git(root, "for-each-ref", "--format=%(refname:short)", "refs/remotes/origin/intent/")
    refs = [r for r in out.decode().split() if r.startswith("origin/intent/")] if rc == 0 else []
    known = named()
    missing = [(r, rest, p) for r in refs for rest in [r[len("origin/intent/"):]] if rest not in known
               for p in ["kb/intent/%s.md" % rest] + (key_candidates(intent_names_at(root, gh, r), rest) if KEY_BRANCH_RX.match(rest) else [])]
    for (r, rest, p), text in zip(missing, git_read_many(root, ["%s:%s" % (r, p) for r, _rest, p in missing]).values()):
        fm = _front(text) if text is not None else None
        if fm is not None and p not in intents and rest in branch_names(p, fm):
            intents[p] = dict(fm, path=p, source="%s (last fetch)" % r)
    return intents
