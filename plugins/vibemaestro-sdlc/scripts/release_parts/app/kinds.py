"""Which kind a change is: release, fold, hotfix, back-merge, bootstrap or ordinary."""
import os

from release_parts.domain.constants import Bad, CHANGELOG, CHANGES, RELEASE, RELEASE_REF
from release_parts.domain.versions import branch_of
from release_parts.domain.changes import read_change
from release_parts.app.vcs import (
    above_release, back_merge_tip, ever_had, is_ancestor, pending_on, resolve, text_at, text_here, worktree_clean)
from release_parts.app.manifests import any_version_moved, removed_plugins


def kind_of(repo, base_ref, base, mb, why=None):
    """bootstrap, hotfix, back-merge, release, fold or ordinary (the docstring of this file says how each is told); `why`, a list,
    gets the reason a commit above the release tip is no back-merge."""
    if not ever_had(repo, base, CHANGES + "/README.md"):
        return "bootstrap"
    if branch_of(base_ref) == RELEASE:
        return "hotfix"
    rel = resolve(repo, RELEASE_REF)
    if rel:
        tip = back_merge_tip(repo, base)
        if tip and tip != mb and not is_ancestor(repo, tip, base) and worktree_clean(repo):
            if is_ancestor(repo, tip, rel):
                return "back-merge"
            if is_ancestor(repo, rel, tip) and not is_ancestor(repo, rel, base):
                no = above_release(repo, tip, rel, base)
                if no is None:
                    return "back-merge"
                if why is not None:
                    why.append("%s is above the release tip %s and is not one merge of it with a commit of the base: %s"
                               % (tip[:12], rel[:12], no))
    if any_version_moved(repo, mb):
        return "release"
    return "fold" if folded(repo, mb) else "ordinary"


def folded(repo, mb):
    """Whether the change consumes a pending change file of the merge-base into a CHANGELOG: a file is gone that names a plugin
    still here whose CHANGELOG.md changed. A file naming only plugins removed whole, or one deleted with no CHANGELOG change, is
    the ordinary kind's to judge."""
    removed = removed_plugins(repo, mb)
    for p, text in pending_on(repo, mb).items():
        if os.path.lexists(os.path.join(repo, p)):
            continue
        try:
            plugins = read_change(text)[0]
        except Bad:
            continue
        for n in plugins:
            rel = "plugins/%s/%s" % (n, CHANGELOG)
            if n not in removed and text_here(repo, rel) != text_at(repo, mb, rel):
                return True
    return False
