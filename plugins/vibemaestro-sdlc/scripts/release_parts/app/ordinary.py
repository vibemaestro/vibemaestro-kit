"""The kinds of a change before a release: bootstrap and ordinary."""
import os

from release_parts.domain.constants import Bad, CHANGELOG, CHANGES, CHANGE_NAME, MANIFEST, MARKETPLACE
from release_parts.domain.versions import vtuple
from release_parts.domain.changes import read_change
from release_parts.domain.marketplace import json_or_none, marketplace_drift
from release_parts.app.vcs import show, special_under_plugins
from release_parts.app.manifests import (
    base_carries_versions, change_names, manifest_here, plugin_names, read_manifest, released_at, released_here,
    removed_plugins, rev_version)
from release_parts.app.changes import judge_marks, judge_pending, judge_unique, pending_left


def judge_bootstrap(repo, base, base_ref, name, bad):
    exists, head = read_manifest(repo, name)
    old = rev_version(repo, base, name)
    if old is None:
        if exists:
            print("plugin %s: new on %s, version %s: ok" % (name, base_ref, head))
        return
    if not exists:
        d = os.path.join(repo, "plugins", name)
        if os.path.isdir(d) and os.listdir(d):
            bad.append("plugin %s lost its manifest and still has files" % name)
        else:
            print("plugin %s: removed: ok" % name)
        return
    if vtuple(head) <= vtuple(old):
        bad.append("plugin %s changed but its version %s is not above %s on %s: raise it (bootstrap: %s has no %s/ yet)"
                   % (name, head, old, base_ref, base_ref, CHANGES))
    else:
        print("plugin %s: %s -> %s: ok (bootstrap)" % (name, old, head))


def judge_ordinary(repo, mb, paths, added, touched, bad):
    known = change_names(repo)
    removed = removed_plugins(repo, mb) if MARKETPLACE in paths else set()
    for name in sorted(removed):
        print("plugin %s: removed whole (its marketplace entry and every file of plugins/%s/)" % (name, name))
    named = set()
    for p in sorted(added):
        if not p.startswith(CHANGES + "/"):
            continue
        rest = p[len(CHANGES) + 1:]
        if rest == "README.md":
            continue
        if "/" in rest or not CHANGE_NAME.fullmatch(rest):
            bad.append("%s: a change file is %s/<a-z0-9 . _ ->.md, directly in %s/" % (p, CHANGES, CHANGES))
            continue
        if os.path.islink(os.path.join(repo, p)) or not os.path.isfile(os.path.join(repo, p)):
            bad.append("%s: a change file is a regular file, not a symlink: its record must change only by a change to it" % p)
            continue
        try:
            with open(os.path.join(repo, p), encoding="utf-8") as f:
                text = f.read()
            plugins, level, line = read_change(text)
        except (OSError, UnicodeDecodeError) as e:
            bad.append("%s: cannot be read: %s" % (p, e))
            continue
        except Bad as e:
            bad.append("%s: %s" % (p, e))
            continue
        unknown = [x for x in plugins if x not in known]
        if unknown:
            bad.append("%s: plugins: %s is not a plugin of this repo" % (p, ", ".join(unknown)))
        judge_marks(repo, p, text, bad)
        judge_unique(repo, p, (mb,), bad)              # the merge-base's history: a name the PR itself dropped is no other file
        named |= set(plugins)
        print("change file %s: %s, %s: %s" % (p, ", ".join(plugins), level, line))
    for p in paths:
        if p == CHANGES + "/README.md" and (os.path.islink(os.path.join(repo, p)) or not os.path.isfile(os.path.join(repo, p))):
            bad.append("%s is gone or a symlink: it stays a regular file in %s/" % (p, CHANGES))
        elif p.startswith(CHANGES + "/") and p not in added and p != CHANGES + "/README.md" and show(repo, mb, p) is not None:
            judge_pending(repo, mb, p, removed, bad)
    if removed:
        pending_left(repo, mb, paths, removed, bad)
    for p in special_under_plugins(repo):
        bad.append("%s is a symlink or a submodule: what it points at would change with no path under plugins/ in a diff" % p)
    reset = base_carries_versions(repo, mb)
    for name in plugin_names(repo, mb):
        old, now = released_at(repo, mb, name), released_here(repo, name)
        if old != now and not reset and name not in removed:
            bad.append("plugin %s: released version %s here, %s on the merge-base: only a release PR moves the first `## ` heading "
                       "of plugins/%s/%s" % (name, now or "none", old or "none", name, CHANGELOG))
    if reset:
        print("the merge-base's manifests carry a version (%s): this PR retires them, the CHANGELOGs may reset" % ", ".join(reset))
    for name in touched:
        if name in removed:
            continue
        exists, _data = manifest_here(repo, name)
        had = show(repo, mb, "plugins/%s/%s" % (name, MANIFEST)) is not None
        if not exists and had:
            d = os.path.join(repo, "plugins", name)
            if os.path.isdir(d) and os.listdir(d):
                bad.append("plugin %s lost its manifest and still has files" % name)
        if name not in named:
            bad.append("plugin %s changed and no change file added by this change names it: add %s/<slug>.md "
                       "(plugins: %s, level: patch|minor|major, one line)" % (name, CHANGES, name))
        elif exists:
            print("plugin %s: %s, recorded in a change file: ok" % (name, "new" if not had else "changed"))
    if MARKETPLACE in paths:
        now = json_or_none(open(os.path.join(repo, MARKETPLACE), "rb").read()) if os.path.isfile(os.path.join(repo, MARKETPLACE)) else None
        raw = show(repo, mb, MARKETPLACE)
        old = json_or_none(raw) if raw is not None else None
        bad.extend(marketplace_drift(old, now, removed))
