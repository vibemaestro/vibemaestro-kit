"""Undo: the steps of an open run, each undone only while the live state is still the run's."""
import gate_common as G
import json
import time

from gh_write_parts.domain.constants import CLOSE_REASONS, DRAFT_MUTATION, LOST, OK, RETRACTED
from gh_write_parts.domain.facts import body_of, describe_undo, pending_undo
from gh_write_parts.app.common import say
from gh_write_parts.app.failures import Stop
from gh_write_parts.app.github import api, get, label_names
from gh_write_parts.app.world import World, q, ref_tip
from gh_write_parts.app.run_journal import close_journal, save_journal, the_open_run


def mode_undo_plan(spec_path):
    j = the_open_run(spec_path)
    if not j:
        say("nothing to undo: no open run of this spec file")
        return OK
    if not pending_undo(j):                             # every write GitHub refused, or none started: the run is over
        close_journal(j, "undone")
        say("nothing to undo: no write of this run landed")
        return OK
    for i in pending_undo(j):
        say("undo-step: %d %s" % (i, describe_undo(j["entries"][str(i)])))
    return OK


def find_by_marker(path, marker, tries=2):
    """A list lookup (fine for an undo check), with a short retry for a list that lags behind a create."""
    for t in range(tries):
        hits = [x for x in get(path, pages=True) if marker in body_of(x)]
        if hits or t == tries - 1:
            return hits
        time.sleep(1)
    return []


def undo_entry(j, i):
    """Undo one entry; "undone", "untouched" (the write never landed), or a refusal text (the state is left alone)."""
    e = j["entries"][str(i)]
    k, repo, w = e["kind"], e["repo"], World()
    if k == "issue-create":
        num = e.get("number")
        if not num:
            hits = find_by_marker("repos/%s/issues?state=all&creator=%s&per_page=100" % (repo, q(w.viewer())), e["marker"])
            if len(hits) > 1:
                return "%d issues hold the marker: left alone" % len(hits)
            if not hits:
                return LOST
            num = e["number"] = hits[0].get("number")
        obj = w.read("repos/%s/issues/%d" % (repo, num))
        if obj is None or obj.get("state") == "closed":
            return "undone"
        payload = {"state": "closed", "state_reason": "not_planned"}
        if body_of(obj) == e["posted"] and e.get("marker"):
            payload["body"] = e["posted"].replace(e["marker"], "")     # our own body: a later run of the spec is not blocked
        api("PATCH", "repos/%s/issues/%d" % (repo, num), payload)
        return "undone"
    if k == "issue-comment":
        cid = e.get("comment")
        if not cid:
            hits = find_by_marker("repos/%s/issues/%d/comments?per_page=100" % (repo, e["number"]), e["marker"])
            if len(hits) > 1:
                return "%d comments hold the marker: left alone" % len(hits)
            if not hits:
                return LOST
            cid = e["comment"] = hits[0].get("id")
        c = w.read("repos/%s/issues/comments/%d" % (repo, cid))
        live = body_of(c) if c is not None else None
        if c is None or live == RETRACTED:
            return "undone"
        if live != e["posted"]:
            return "comment %d changed since the run: left alone" % cid
        api("PATCH", "repos/%s/issues/comments/%d" % (repo, cid), {"body": RETRACTED})
        return "undone"
    if k in ("comment-edit", "pr-body-edit"):
        path = ("repos/%s/issues/comments/%d" % (repo, e["comment"]) if k == "comment-edit"
                else "repos/%s/pulls/%d" % (repo, e["number"]))
        obj = w.read(path)
        live = body_of(obj) if obj is not None else None
        if live == e["before"]["body"]:
            return "untouched"
        if live != e["posted"]:
            return "the body changed since the run: left alone"
        api("PATCH", path, {"body": e["before"]["body"]})
        return "undone"
    if k == "pr-ready":
        path = "repos/%s/pulls/%d" % (repo, e["number"])
        obj = w.read(path)
        if obj is None:
            return "%s#%d is gone: left alone" % (repo, e["number"])
        if obj.get("draft") is True:
            return "untouched"
        if obj.get("state") != "open" or obj.get("merged"):
            return "%s#%d is %s since the run: left alone" % (repo, e["number"], "merged" if obj.get("merged") else obj.get("state"))
        if (obj.get("head") or {}).get("sha") != e["head"]:
            return "%s#%d has a new head since the run: left alone" % (repo, e["number"])
        res = api("POST", "graphql", {"query": DRAFT_MUTATION, "variables": {"id": e["node"]}})
        got = (((res.get("data") or {}).get("convertPullRequestToDraft") or {}).get("pullRequest") or {}) \
            if isinstance(res, dict) and not res.get("errors") else {}
        if got.get("isDraft") is not True:
            raise G.Infra("the draft mutation did not answer isDraft true")
        return "undone"
    if k in ("pr-create", "file-pr"):
        return undo_opened_pr(w, e)
    if k == "pr-close":
        path = "repos/%s/pulls/%d" % (repo, e["number"])
        obj = w.read(path)
        if obj is None:
            return "%s#%d is gone: left alone" % (repo, e["number"])
        if obj.get("merged"):
            return "%s#%d was merged since the run: left alone" % (repo, e["number"])
        if obj.get("state") == "open":
            return "untouched"
        iss = w.read("repos/%s/issues/%d" % (repo, e["number"]))           # a PR's `closed_by` is on its issue view
        who = ((iss or {}).get("closed_by") or {}).get("login")
        if who != w.viewer():
            return "%s#%d was closed by %s, not by this run: left alone" % (repo, e["number"], who or "someone unknown")
        api("PATCH", path, {"state": "open"})
        return "undone"
    path = "repos/%s/issues/%d" % (repo, e["number"])
    obj = w.read(path)
    b = e["before"]
    if obj is None:
        return "%s#%d is gone: left alone" % (repo, e["number"])
    if k == "issue-close" and e.get("comment_posted") is not None:
        return undo_close_comment(w, e, obj, path)
    if k == "issue-labels":
        return undo_labels(w, e, obj, path)
    if k == "issue-edit":
        mine = (e.get("title") is None or obj.get("title") == e["title"]) and ("posted" not in e or body_of(obj) == e["posted"])
        if obj.get("title") == b["title"] and body_of(obj) == b["body"]:
            return "untouched"
        if not mine:
            return "the title or body changed since the run: left alone"
        payload = {}
        if e.get("title") is not None:
            payload["title"] = b["title"]
        if "posted" in e:
            payload["body"] = b["body"]
        api("PATCH", path, payload)
        return "undone"
    if k == "issue-reopen":
        if obj.get("state") == "closed":
            return "untouched"
        reason = b.get("state_reason") if b.get("state_reason") in CLOSE_REASONS else "completed"
        api("PATCH", path, {"state": "closed", "state_reason": reason})
        return "undone"
    if obj.get("state") == "open":
        return "untouched"
    if obj.get("state_reason") != e["reason"]:
        return "closed as %s since the run: left alone" % obj.get("state_reason")
    api("PATCH", path, {"state": "open"})
    return "undone"


def undo_labels(w, e, obj, path):
    """Put the before set back while the issue holds the after set. A label the run took off and the repository no longer has
    would be created by the write: that stops the undo, which names it."""
    live, was, ran = label_names(obj), e["before"]["labels"], e["after"]
    if live == was:
        return "untouched"
    if live != ran:
        return "the labels changed since the run (now %s, the run left %s): left alone" % (json.dumps(live), json.dumps(ran))
    lost = [x for x in was if x not in ran and w.read("repos/%s/labels/%s" % (e["repo"], q(x))) is None]
    if lost:
        return "label %s is not in %s any more, the undo would create it: left alone" % (json.dumps(lost), e["repo"])
    api("PATCH", path, {"labels": was})
    return "undone"


def undo_close_comment(w, e, obj, path):
    """Undo an issue-close that posted a closing comment. Both parts are checked before either is written: the comment must hold
    the posted body (or its retraction, or be gone), and an issue the run closed must still be closed as the run closed it (or be
    open: an earlier undo or a person reopened it); one that changed leaves both alone. The issue is reopened only if the run sent
    the close (`close_sent`): a close the run never sent, or one GitHub refused, is somebody else's. The comment is retracted first,
    then the issue reopened, so a run cut short after either write is finished by the next undo from the live state alone."""
    repo, num = e["repo"], e["number"]
    cid = e.get("comment")
    if not cid:
        hits = find_by_marker("repos/%s/issues/%d/comments?per_page=100" % (repo, num), e["marker"])
        if len(hits) > 1:
            return "%d comments hold the marker: left alone" % len(hits)
        if not hits:
            return LOST
        cid = e["comment"] = hits[0].get("id")
    c = w.read("repos/%s/issues/comments/%d" % (repo, cid))
    live = body_of(c) if c is not None else None
    if live not in (None, RETRACTED, e["comment_posted"]):
        return "comment %d changed since the run: left alone (the issue stays as it is)" % cid
    sent = e.get("close_sent") is True
    if sent and obj.get("state") == "closed" and obj.get("state_reason") != e["reason"]:
        return "closed as %s since the run: left alone (the comment stays as it is)" % obj.get("state_reason")
    if live == e["comment_posted"]:
        api("PATCH", "repos/%s/issues/comments/%d" % (repo, cid), {"body": RETRACTED})
    if sent and obj.get("state") == "closed":
        api("PATCH", path, {"state": "open"})
    return "undone"


def undo_opened_pr(w, e):
    """Close the pull request a pr-create or file-pr op opened, while it is open, not merged and at the head the run gave it.
    A create whose answer was lost is found by its branch and the viewer. file-pr's branch is never deleted: while it is
    there, the step names it and fails (the skill's rule for an undo that cannot delete)."""
    r = undo_pr_only(w, e)
    if r != "undone" or e["kind"] != "file-pr" or not e.get("ref"):
        return r
    if ref_tip(World(), e["repo"], e["branch"]) is None:      # a fresh read: the owner may have deleted it meanwhile
        return "undone"
    return "branch %s of %s stays: this baton never deletes a branch; the owner deletes it (irreversible-delete)" % (
        e["branch"], e["repo"])


def run_prs(w, e, want, tries=2):
    """The pull requests that may be the one a create whose answer was lost opened: from its branch into its base, by the
    viewer, at the head the run gave it (an older PR from the same branch is at another head). A list that lags behind a create
    is read again once, after a second, as find_by_marker does."""
    for k in range(tries):
        got = get("repos/%s/pulls?state=all&head=%s&base=%s&per_page=100" % (
            e["repo"], q("%s:%s" % (e["repo"].split("/")[0], e["branch"])), q(e["base"])), pages=True)
        hits = [x for x in got if isinstance(x, dict) and (x.get("head") or {}).get("ref") == e["branch"]
                and (x.get("base") or {}).get("ref") == e["base"] and (x.get("head") or {}).get("sha") == want
                and (x.get("user") or {}).get("login") == w.viewer()]
        if hits or k == tries - 1:
            return hits
        time.sleep(1)
    return []


def undo_pr_only(w, e):
    repo, num = e["repo"], e.get("number")
    kept = ("; branch %s of %s stays (this baton never deletes a branch)" % (e["branch"], repo)
            if e["kind"] == "file-pr" and e.get("ref") else "")
    want = e.get("commit") if e["kind"] == "file-pr" else e["head"]
    pr_unsent = e["kind"] == "file-pr" and not e.get("ref")      # the PR POST comes only after the ref answered
    if not num:
        if e["kind"] == "file-pr" and not e.get("ref"):
            at = ref_tip(w, repo, e["branch"])
            if at is None or not e.get("commit"):
                return "untouched"                      # no branch, or none this run could have made: nothing of the run lands
            if at != e.get("commit"):
                return "branch %s of %s is at %s, not this run's commit: left alone" % (e["branch"], repo, at)
            e["ref"] = "created"
            kept = "; branch %s of %s stays (this baton never deletes a branch)" % (e["branch"], repo)
        theirs = run_prs(w, e, want)
        if len(theirs) > 1:
            return "%d pull requests of %s from %s: left alone" % (len(theirs), w.viewer(), e["branch"])
        if len(theirs) == 0:
            if e["kind"] == "file-pr" and (e.get("pr") == "rejected" or pr_unsent):
                say("undo op %d: no pull request was opened%s" % (e["op"], kept))
                return "undone"
            return LOST                                 # it may have landed and the list does not show it yet
        num = e["number"] = theirs[0].get("number")
    path = "repos/%s/pulls/%d" % (repo, num)
    obj = w.read(path)
    if obj is None:
        return "%s#%d is gone: left alone" % (repo, num)
    if obj.get("merged"):
        return "%s#%d was merged since the run: left alone%s" % (repo, num, kept)
    if obj.get("state") != "open":
        say("undo op %d: %s#%d is already closed%s" % (e["op"], repo, num, kept))
        return "undone"
    if (obj.get("head") or {}).get("sha") != want:
        return "%s#%d has a new head since the run: left alone%s" % (repo, num, kept)
    api("PATCH", path, {"state": "closed"})
    if kept:
        say("undo op %d: closed %s#%d%s" % (e["op"], repo, num, kept))
    return "undone"


def mode_undo_step(spec_path, i, recovering=False):
    """Undo op i of the open run. In a recovery, a state the undo must leave alone is marked `left` and the recovery goes on;
    the run then closes as `left`, and the recovery's post-check fails, so the owner is told."""
    j = the_open_run(spec_path)
    if not j or str(i) not in j["entries"]:
        say("nothing to undo for op %d" % i)
        return OK
    e = j["entries"][str(i)]
    if e.get("status") not in ("sent", "done"):
        say("op %d is already %s" % (i, e.get("status")))
        return OK
    result = undo_entry(j, i)
    if result not in ("undone", "untouched"):
        if not recovering:
            save_journal(j)
            raise Stop("undo op %d: %s" % (i, result))
        e["status"], e["left"] = "left", result
        say("LEFT op %d: %s" % (i, result))
    else:
        e["status"] = result
        say("undo op %d: %s" % (i, result))
    if not pending_undo(j):
        close_journal(j, "left" if any(x.get("status") == "left" for x in j["entries"].values()) else "undone")
    else:
        save_journal(j)
    return OK
