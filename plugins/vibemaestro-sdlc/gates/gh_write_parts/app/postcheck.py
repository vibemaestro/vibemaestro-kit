"""The post-check: every op of the open run read back by number, byte for byte."""
import json

from gh_write_parts.domain.constants import FAIL, OK
from gh_write_parts.domain.shapes import same_repo
from gh_write_parts.domain.facts import body_of, differ
from gh_write_parts.app.common import say
from gh_write_parts.app.failures import Stop
from gh_write_parts.app.github import label_names
from gh_write_parts.app.world import World, tree_drift, tree_entry
from gh_write_parts.app.run_journal import close_journal, spec_sha_now, the_open_run


def pr_problems(w, e):
    """What differs between the pull request a pr-ready, pr-create or file-pr op made and the live one."""
    k, repo, out = e["kind"], e["repo"], []
    obj = w.read("repos/%s/pulls/%d" % (repo, e["number"]))
    if obj is None:
        return ["%s#%d is not a pull request there" % (repo, e["number"])]
    want_head = e.get("commit") if k == "file-pr" else e["head"]
    live_head = (obj.get("head") or {}).get("sha")
    if obj.get("state") != "open" or obj.get("merged"):
        out.append("state is %s%s, not open" % (obj.get("state"), " (merged)" if obj.get("merged") else ""))
    if live_head != want_head:
        out.append("head is %s, not %s" % (live_head, want_head))
    if k == "pr-ready":
        if obj.get("draft") is not False:
            out.append("it is still a draft")
        return out
    if (obj.get("head") or {}).get("ref") != e["branch"] or (obj.get("base") or {}).get("ref") != e["base"]:
        out.append("it is %s -> %s, not %s -> %s" % ((obj.get("head") or {}).get("ref"), (obj.get("base") or {}).get("ref"),
                                                    e["branch"], e["base"]))
    if obj.get("draft") is not e["draft"]:
        out.append("draft is %s, not %s" % (obj.get("draft"), e["draft"]))
    if obj.get("title") != e["title"]:
        out.append("title differs")
    out.append(differ("body", body_of(obj), e["posted"]))
    if k == "file-pr":
        entry, _root = tree_entry(w, repo, e["commit"], e["path"])
        if not entry or entry.get("sha") != e["blob"] or entry.get("mode") != e["mode"]:
            out.append("%s at %s is not blob %s mode %s (the pinned bytes)" % (
                e["path"], e["commit"][:12], e["blob"][:12], e["mode"]))
        out.extend(tree_drift(w, repo, e["base_tip"], e["commit"], e["path"]))
        c = w.read("repos/%s/git/commits/%s" % (repo, e["commit"]))
        parents = [x.get("sha") for x in (c or {}).get("parents") or [] if isinstance(x, dict)] if isinstance(c, dict) else []
        if parents != [e["base_tip"]]:
            out.append("commit %s does not have the one parent %s" % (e["commit"][:12], e["base_tip"][:12]))
    return out


def close_comment_problems(w, e):
    """What differs from the closing comment an issue-close posted: it is there, on that issue, byte for byte."""
    c = w.read("repos/%s/issues/comments/%s" % (e["repo"], e.get("comment")))
    if c is None:
        return ["the closing comment %s is not there" % e.get("comment")]
    url = str(c.get("issue_url") or "")
    on = url.rsplit("/repos/", 1)[-1] if "/repos/" in url else ""
    out = [differ("comment body", body_of(c), e["comment_posted"])]
    if not same_repo(on, "%s/issues/%d" % (e["repo"], e["number"])):
        out.append("comment %s is not on %s#%d" % (e.get("comment"), e["repo"], e["number"]))
    return out


def mode_postcheck(spec_path):
    j = the_open_run(spec_path)
    if not j:
        raise Stop("no open run of this spec file to post-check")
    if spec_sha_now(spec_path) != j["spec"]:
        raise Stop("the spec file changed during the run (sha256 %s at op 1): the run cannot be confirmed" % j["spec"][:16])
    w, bad = World(), 0
    for i in range(1, j["n"] + 1):
        e = j["entries"].get(str(i))
        problems = []
        if not e or e.get("status") != "done":
            problems.append("op %d did not finish" % i)
        else:
            k, repo = e["kind"], e["repo"]
            if k in ("pr-ready", "pr-create", "file-pr"):
                problems.extend(pr_problems(w, e))
            elif k == "issue-comment" or k == "comment-edit":
                c = w.read("repos/%s/issues/comments/%d" % (repo, e["comment"]))
                if c is None:
                    problems.append("comment %d is not there" % e["comment"])
                else:
                    problems.append(differ("body", body_of(c), e["posted"]))
                    url = str(c.get("issue_url") or "")
                    on = url.rsplit("/repos/", 1)[-1] if "/repos/" in url else ""
                    if k == "issue-comment" and not same_repo(on, "%s/issues/%d" % (repo, e["number"])):
                        problems.append("comment %d is not on %s#%d" % (e["comment"], repo, e["number"]))
            else:
                obj = w.read(("repos/%s/pulls/%d" if k in ("pr-body-edit", "pr-close") else "repos/%s/issues/%d") % (repo, e["number"]))
                if obj is None:
                    problems.append("%s#%d is not there" % (repo, e["number"]))
                else:
                    if "posted" in e:
                        problems.append(differ("body", body_of(obj), e["posted"]))
                    if e.get("title") is not None and obj.get("title") != e["title"]:
                        problems.append("title differs")
                    want = {"issue-create": "open", "issue-reopen": "open", "issue-close": "closed", "pr-close": "closed"}.get(k)
                    if want and obj.get("state") != want:
                        problems.append("state is %s, not %s" % (obj.get("state"), want))
                    if k == "pr-close" and obj.get("merged"):
                        problems.append("merged, not closed")
                    if k == "issue-close" and obj.get("state_reason") != e["reason"]:
                        problems.append("closed as %s, not %s" % (obj.get("state_reason"), e["reason"]))
                    if k == "issue-close" and e.get("comment_posted") is not None:
                        problems.extend(close_comment_problems(w, e))
                    if k == "issue-labels" and label_names(obj) != e["after"]:
                        problems.append("labels are %s, not %s" % (json.dumps(label_names(obj)), json.dumps(e["after"])))
                    if k == "issue-create":
                        have = set(x.get("name") for x in obj.get("labels") or [] if isinstance(x, dict))
                        if not set(e.get("labels") or []) <= have:
                            problems.append("labels %s missing" % sorted(set(e["labels"]) - have))
        problems = [x for x in problems if x]
        say("  %-4s  postcheck: op %d %s" % ("ok" if not problems else "FAIL", i, "; ".join(problems) or "holds, byte for byte"))
        bad += bool(problems)
    if bad:
        return FAIL
    close_journal(j, "done")
    return OK
