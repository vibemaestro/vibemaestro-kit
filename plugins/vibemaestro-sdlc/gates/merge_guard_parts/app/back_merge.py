"""The back-merge lane, and the last reads of a PR before and after the merge."""
import backends as B
import gate_common as G
import time
import urllib.parse

from merge_guard_parts.domain.constants import BACKMERGE_PREFIX, MERGEABLE_REREADS, MERGEABLE_WAIT_S, RELEASE_BRANCH, SHA_RE
from merge_guard_parts.app.pr_reads import pr_view
from merge_guard_parts.app.behind_lane import merge_parents


def above_release(a, rel, base, base_ref):
    """Why the head, above the release tip `rel`, is no back-merge; None when it is one merge commit of exactly two parents, `rel`
    and a commit on the base (`base_ref`: its tip SHA, or the branch). A read that fails raises Infra."""
    parents = merge_parents(a, a.head)
    if len(parents) != 2:
        return "it is not a merge (one parent)" if len(parents) == 1 else "it merges %d parents, not 2" % len(parents)
    if rel.lower() not in parents:
        return "neither of its parents is the release tip (a merge above another merge?)"
    other = parents[1 - parents.index(rel.lower())]
    status = (B.api_retry("repos/%s/compare/%s...%s" % (a.repo, other, urllib.parse.quote(base_ref, safe="/"))) or {}).get("status")
    return None if status in ("ahead", "identical") else "its other parent %s is not on %s (%s)" % (other[:12], base, status)


def backmerge(a, pr, base, V, base_ref=None):
    """The back-merge lane: True when this PR merges with a merge commit (the condition `backmerge` in the docstring); `base_ref`
    pins the base for a head above the release tip (the tip SHA the guard read; the branch name when None)."""
    base_ref = base_ref or base
    named = (pr.get("headRefName") or "").startswith(BACKMERGE_PREFIX)
    try:
        default = (B.api("repos/%s" % a.repo) or {}).get("default_branch")
    except G.Infra as e:
        V.unknown("backmerge", "the repository's default branch cannot be read: %s" % e)
        return False
    if base != default:
        V.na("backmerge", "the base %s is not the default branch %s: squash" % (base, default))
        return False
    try:
        ref = B.api("repos/%s/git/ref/heads/%s" % (a.repo, RELEASE_BRANCH))
        rel = ((ref or {}).get("object") or {}).get("sha") or ""
    except B.NotFound:
        rel = None
    except G.Infra as e:
        V.unknown("backmerge", "the branch %s cannot be read: %s" % (RELEASE_BRANCH, e))
        return False
    if rel is None:
        if named:
            V.cond("backmerge", False, "the head ref %s is a back-merge, and there is no branch %s to back-merge from (the "
                   "owner-signed follow-up creates it)" % (pr.get("headRefName"), RELEASE_BRANCH))
        else:
            V.na("backmerge", "no branch %s: squash" % RELEASE_BRANCH)
        return False
    if not SHA_RE.fullmatch(rel):
        V.unknown("backmerge", "the branch %s has no commit SHA" % RELEASE_BRANCH)
        return False
    try:
        status = (B.api_retry("repos/%s/compare/%s...%s" % (a.repo, a.head, rel)) or {}).get("status")
    except G.Infra as e:
        V.unknown("backmerge", "the head cannot be compared with %s: %s" % (RELEASE_BRANCH, e))
        return False
    if status not in ("ahead", "identical", "behind", "diverged"):
        V.unknown("backmerge", "the comparison of the head with %s has status %r" % (RELEASE_BRANCH, status))
        return False
    on = status in ("ahead", "identical")
    if named and status == "behind":                    # above the release tip: a conflict resolved by one merge commit
        try:
            no = above_release(a, rel, base, base_ref)
        except G.Infra as e:
            V.unknown("backmerge", "the head's merge shape cannot be read: %s" % e)
            return False
        V.cond("backmerge", no is None, "the head ref %s; the head is above %s %s and %s" % (
            pr.get("headRefName"), RELEASE_BRANCH, rel[:12],
            "is one merge of it with a commit of %s: a merge commit keeps %s an ancestor of %s" % (base, RELEASE_BRANCH, base)
            if no is None else "is not one merge of it with a commit of %s: %s; only the release tip, or that one merge, is "
            "back-merged" % (base, no)))
        return no is None
    if named:
        V.cond("backmerge", on, "the head ref %s; the head is %son %s %s: %s" % (
            pr.get("headRefName"), "" if on else "not ", RELEASE_BRANCH, rel[:12],
            "a merge commit keeps %s an ancestor of %s" % (RELEASE_BRANCH, base) if on else
            "only the release tip, or one merge of it with a commit of %s, is back-merged" % base))
        return on
    if status == "behind":                              # the head holds the release tip: a squash is safe once the base holds it
        try:
            held = (B.api_retry("repos/%s/compare/%s...%s" % (a.repo, rel, urllib.parse.quote(base_ref, safe="/"))) or {}).get("status")
        except G.Infra as e:
            V.unknown("backmerge", "%s %s cannot be compared with %s: %s" % (RELEASE_BRANCH, rel[:12], base, e))
            return False
        if held not in ("ahead", "identical", "behind", "diverged"):
            V.unknown("backmerge", "the comparison of %s %s with %s has status %r" % (RELEASE_BRANCH, rel[:12], base, held))
            return False
        held = held in ("ahead", "identical")
        V.cond("backmerge", held, "the head holds %s %s, which %s %s" % (RELEASE_BRANCH, rel[:12], base, "holds too: squash" if held
               else "does not hold yet: a squash of it would cut %s off %s; merge the pending back-merge into %s first, or, for a "
               "back-merge, open it from a %s* branch" % (RELEASE_BRANCH, base, base, BACKMERGE_PREFIX)))
        return False
    V.cond("backmerge", not on, "the head is %son %s %s%s" % ("" if on else "not ", RELEASE_BRANCH, rel[:12],
           ": a squash of it would cut %s off %s; open it from a %s* branch" % (RELEASE_BRANCH, base, BACKMERGE_PREFIX) if on else ": squash"))
    return False


def read_back(a):
    """The PR as a failed merge call is judged by, asked again while it cannot be read (the first waits of api_retry); None when
    it never can."""
    for wait in B.retry_waits()[:2] + (None,):
        try:
            return pr_view(a, "state,mergeCommit,headRefOid,baseRefName")
        except G.Infra:
            if wait is None:
                return None
            time.sleep(wait)


def mergeable(a, pr, V):
    """False only when GitHub reports CONFLICTING: the caller stops there, before reading CI."""
    m, reads = pr.get("mergeable"), 0
    while m == "UNKNOWN" and reads < MERGEABLE_REREADS:
        time.sleep(MERGEABLE_WAIT_S)
        m, reads = pr_view(a, "mergeable").get("mergeable"), reads + 1
    if m in ("MERGEABLE", "CONFLICTING"):
        V.cond("mergeable", m == "MERGEABLE", "GitHub reports %s" % m)
    else:
        V.unknown("mergeable", "GitHub reports %s after %d re-read(s)" % (m, reads))
    return m != "CONFLICTING"
