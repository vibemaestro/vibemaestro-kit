"""The base's config and the bootstrap of the guard's own inputs; where the merge log is."""
import backends as B
import gate_common as G
import json
import os
import sdlc_config as C
import urllib.parse

from merge_guard_parts.domain.constants import LOG_NAME, SHA_RE
from merge_guard_parts.domain.shapes import branch_ok
from merge_guard_parts.app.pr_reads import guard_inputs, pr_files, state_home

# Set by merge_guard.py when it loads: its handle.
M = None


def base_and_text(a):
    """(branch, its tip SHA, the config file's text there or None when there is none): the branch the guard merges into is
    --base, else the repository's default branch, never the branch the PR names."""
    base = a.base or (B.api("repos/%s" % a.repo) or {}).get("default_branch") or ""
    if not branch_ok(base):
        raise G.Infra("the repository's default branch cannot be read")
    ref = B.api("repos/%s/git/ref/heads/%s" % (a.repo, urllib.parse.quote(base, safe="/")))
    base_sha = ((ref or {}).get("object") or {}).get("sha") or ""
    if not SHA_RE.fullmatch(base_sha):
        raise G.Infra("the branch %s has no commit SHA" % base)
    return base, base_sha, B.api_raw("repos/%s/contents/%s?ref=%s" % (a.repo, C.CONFIG_REL, base_sha))


def base_and_config(a):
    """(branch, its tip SHA, the effective config there), read at that tip by the gates' loader."""
    base, base_sha, text = base_and_text(a)
    return base, base_sha, G.load_config_text(text, " (read at %s %s)" % (base, base_sha[:12]))


def bootstrap_scaffold(cfg, files):
    """The files a bootstrap PR adds that deny lets through: the config itself, and Markdown files under a rules directory of
    that config inside `.vibemaestro/` (the init-kb scaffold). Never code: `.vibemaestro/gates/` is what CI runs."""
    dirs = [d.rstrip("/") + "/" for d in (cfg["rules"]["dirs"] or []) if d.startswith(".vibemaestro/")]
    out = set()
    for f in files:
        p = f.get("filename") or ""
        if f.get("status") != "added":
            continue
        if p == C.CONFIG_REL or (p.endswith(".md") and any(p.startswith(d) and "/" not in p[len(d):] for d in dirs)):
            out.add(p)
    return out


def bootstrap_config(a, base):
    """(config, text) read at the PR's head when the base has no config file and this PR adds it (status added, no rename), else
    None. The config must set merge.deny_globs and name no `external:` adapter: a first PR may bring its rules, never the code
    that judges it."""
    files = pr_files(a)
    if not any(f.get("filename") == C.CONFIG_REL and f.get("status") == "added" for f in files) or \
            any(f.get("previous_filename") == C.CONFIG_REL for f in files):
        return None
    text = B.api_raw("repos/%s/contents/%s?ref=%s" % (a.repo, C.CONFIG_REL, a.head))
    if text is None:
        return None
    where = " (bootstrap: read at the head %s, %s has none)" % (a.head[:12], base)
    cfg = G.load_config_text(text, where)
    if cfg["merge"]["deny_globs"] is None:
        raise G.ConfigError("merge.deny_globs is not set in the config this PR adds%s: a first PR must say which paths the guard "
                            "refuses (an empty list is a valid answer)" % where)
    ext = sorted(guard_inputs(cfg) - {C.CONFIG_REL})
    if ext:
        raise G.ConfigError("the config this PR adds names an external adapter (%s)%s: a first PR cannot bring the code that "
                            "judges it; merge it by hand" % (", ".join(ext), where))
    return cfg, text


def _same(x, y):
    if x is M._ABSENT or y is M._ABSENT:
        return x is y
    return json.dumps(x, sort_keys=True) == json.dumps(y, sort_keys=True)     # not ==: True == 1


def bootstrap_amend(a, base, base_text, base_cfg):
    """(config, text) read at the PR's head when the base HAS a config that sets no merge.deny_globs and this PR changes that file in
    place (status modified, no rename), else None. The no-config lane's own checks hold (the head sets merge.deny_globs, names no
    `external:` adapter), and the PR may only ADD the merge section: every key outside `merge` is the base's, and every `merge` key the
    base file has keeps its value. The base's other keys decide who judges the PR (the CI adapter, the rules directories): this one
    PR may not change them."""
    files = pr_files(a)
    if not any(f.get("filename") == C.CONFIG_REL and f.get("status") == "modified" for f in files) or \
            any(f.get("previous_filename") == C.CONFIG_REL for f in files):
        return None
    text = B.api_raw("repos/%s/contents/%s?ref=%s" % (a.repo, C.CONFIG_REL, a.head))
    if text is None:
        return None
    where = " (bootstrap: read at the head %s, %s sets no merge.deny_globs)" % (a.head[:12], base)
    cfg = G.load_config_text(text, where)
    if cfg["merge"]["deny_globs"] is None:
        raise G.ConfigError("merge.deny_globs is not set in the config this PR changes%s: it must say which paths the guard "
                            "refuses (an empty list is a valid answer)" % where)
    ext = sorted(guard_inputs(cfg) - {C.CONFIG_REL})
    if ext:
        raise G.ConfigError("the config this PR changes names an external adapter (%s)%s: a PR cannot bring the code that "
                            "judges it; merge it by hand" % (", ".join(ext), where))
    try:
        old, new = json.loads(base_text), json.loads(text)
    except ValueError as e:
        raise G.ConfigError("a config is not JSON%s: %s" % (where, e))
    om, nm = old.get("merge") or {}, new.get("merge") or {}
    if not isinstance(om, dict) or not isinstance(nm, dict):
        raise G.ConfigError("merge is not an object%s" % where)
    changed = sorted(k for k in set(old) | set(new) if k != "merge" and not _same(old.get(k, M._ABSENT), new.get(k, M._ABSENT)))
    changed += sorted("merge." + k for k in om if k != "deny_globs" and not _same(om[k], nm.get(k, M._ABSENT)))   # null there is unset
    if changed:
        raise G.ConfigError("the config this PR changes alters %s%s: this lane may only add the merge section to the base's config "
                            "and keep what it has; merge it by hand" % (", ".join(changed), where))
    return cfg, text


def log_path(cfg):
    rel = ((cfg or {}).get("merge") or {}).get("log") or LOG_NAME
    return os.path.join(state_home(), "vibemaestro", rel)
