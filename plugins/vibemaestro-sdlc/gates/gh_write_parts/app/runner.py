"""Rehearse and run: the plan mode, the signed plan, and each op's write."""
import base64
import gate_common as G
import sys

from gh_write_parts.domain.constants import FAIL, HEAD_RE, OK, READY_MUTATION
from gh_write_parts.domain.facts import body_of, git_blob_sha
from gh_write_parts.app.common import say
from gh_write_parts.app.failures import NotFound, Rejected, Stop
from gh_write_parts.app.github import api
from gh_write_parts.app.world import World
from gh_write_parts.app.run_journal import open_journal, open_runs, save_journal, spec_paths
from gh_write_parts.app.conditions import Plan


def mode_plan(spec):
    p = Plan(spec, World())
    p.go()
    p.show()
    if p.failed():
        say("gh_write: %d condition%s failed: %s" % (len(p.failed()), "" if len(p.failed()) == 1 else "s",
                                                     ", ".join(sorted(set(c[0] for c in p.failed())))), sys.stderr)
        return FAIL
    for op in spec.ops:
        say("op-plan: %s" % p.lines[op.i])
    say("PLAN-COUNT %d" % spec.n)
    return OK


def signed_plan(path, n, prefix):
    """The signed plan's lines, checked: n lines, line k starting with prefix(k)."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().split("\n")
    except (OSError, ValueError) as e:
        raise Stop("refuse-plan: cannot read the signed plan: %s" % e)
    if lines and lines[-1] == "":
        lines.pop()
    if len(lines) != n:
        raise Stop("refuse-plan: the signed plan has %d lines, this run %d steps" % (len(lines), n))
    for k, ln in enumerate(lines, 1):
        if not ln.startswith(prefix(k)):
            raise Stop("refuse-plan: signed plan line %d is not step %d/%d of this run (%s…)" % (k, k, n, prefix(k)[:60]))
    return lines


def mode_do(spec, i, plan_file):
    lines = signed_plan(plan_file, spec.n, lambda k: "gh-write %d/%d spec %s " % (k, spec.n, spec.sha))
    if not 1 <= i <= spec.n:
        raise Stop("refuse-plan: --do %d: the spec has %d ops" % (i, spec.n))
    op = spec.ops[i - 1]
    if i == 1:
        j = None                                        # op 1 cites nothing; its journal opens once its checks hold
        if open_runs(sha=spec.sha, path=spec.given):
            raise Stop("journal: an unfinished run of this spec is open: recover it (--recover) or tell the owner")
    else:
        runs = [r for r in open_runs(sha=spec.sha) if set(spec_paths(spec.given)) & set(r["paths"])]
        if len(runs) != 1:
            raise Stop("journal: op %d without its open run of this spec" % i)
        j = runs[0]
        unfinished = [k for k in range(1, i) if (j["entries"].get(str(k)) or {}).get("status") != "done"]
        if unfinished:
            raise Stop("journal: op %d before op %d finished" % (i, unfinished[0]))
    p = Plan(spec, World(), journal=j, only=i)
    p.go()
    p.show()
    if p.failed():
        raise Stop("op %d: a condition fails now (the world moved since signing): nothing written" % i)
    if p.lines[i] != lines[i - 1]:
        raise Stop("op %d: its plan line now differs from the signed one (the world moved): nothing written\n  signed %s\n  now    %s"
                   % (i, lines[i - 1], p.lines[i]))
    if j is None:
        j = p.journal = open_journal(spec, spec.given)
    text, _d = p.render(op)
    e = {"op": i, "kind": op.kind, "repo": op.repo, "id": op.id, "marker": op.marker, "reason": op.reason, "status": "sent"}
    w = p.w
    if op.kind == "issue-create":
        title, labels = op.marked                       # set by the plan above: the infra mark, when there is one
        e.update(posted=text, title=title, labels=labels)
        payload, path, method = {"title": title, "body": text}, "repos/%s/issues" % op.repo, "POST"
        if labels:
            payload["labels"] = list(labels)
    elif op.kind == "issue-comment":
        num = op.number or p.created(op.ref)
        e.update(number=num, posted=text)
        payload, path, method = {"body": text}, "repos/%s/issues/%d/comments" % (op.repo, num), "POST"
    elif op.kind == "comment-edit":
        c = w.read("repos/%s/issues/comments/%d" % (op.repo, op.number))
        e.update(comment=op.number, before={"body": body_of(c)}, posted=text)
        payload, path, method = {"body": text}, "repos/%s/issues/comments/%d" % (op.repo, op.number), "PATCH"
    elif op.kind == "pr-body-edit":
        pr = w.read("repos/%s/pulls/%d" % (op.repo, op.number))
        e.update(number=op.number, before={"body": body_of(pr)}, posted=text)
        payload, path, method = {"body": text}, "repos/%s/pulls/%d" % (op.repo, op.number), "PATCH"
    elif op.kind == "pr-close":
        e.update(number=op.number, head=op.head, before={"state": "open"})
        payload, path, method = {"state": "closed"}, "repos/%s/pulls/%d" % (op.repo, op.number), "PATCH"
    elif op.kind == "pr-ready":
        pr = w.read("repos/%s/pulls/%d" % (op.repo, op.number))
        node = pr.get("node_id")
        if not isinstance(node, str) or not node:
            raise G.Infra("pull request %s#%d has no node id" % (op.repo, op.number))
        e.update(number=op.number, head=op.head, node=node, before={"draft": True})
        payload, path, method = {"query": READY_MUTATION, "variables": {"id": node}}, "graphql", "POST"
    elif op.kind == "pr-create":
        e.update(base=op.base, branch=op.branch, head=op.head, title=op.title, draft=op.draft, posted=text)
        payload = {"title": op.title, "body": text, "head": op.branch, "base": op.base, "draft": op.draft}
        path, method = "repos/%s/pulls" % op.repo, "POST"
    elif op.kind == "file-pr":
        return file_pr_do(p, op, e, j, text)
    elif op.kind == "issue-labels":
        before, after = p.sets[i]
        e.update(number=op.number, before={"labels": before}, after=after)
        payload, path, method = {"labels": after}, "repos/%s/issues/%d" % (op.repo, op.number), "PATCH"
    else:
        obj = w.read("repos/%s/issues/%d" % (op.repo, op.number))
        e.update(number=op.number, before={"body": body_of(obj), "title": obj.get("title"), "state": obj.get("state"),
                                           "state_reason": obj.get("state_reason")})
        path, method, payload = "repos/%s/issues/%d" % (op.repo, op.number), "PATCH", {}
        if op.kind == "issue-edit":
            if op.title is not None:
                payload["title"] = e["title"] = op.title
            if text is not None:
                payload["body"] = e["posted"] = text
        elif op.kind == "issue-reopen":
            payload["state"] = "open"
        else:
            payload.update(state="closed", state_reason=op.reason)
            if text is not None:
                e["comment_posted"] = text
    j["entries"][str(i)] = e
    save_journal(j)                                     # the before-state is on disk before the write
    commented = False
    if op.kind == "issue-close" and text is not None:   # the closing comment lands first, its id in the journal before the close
        try:
            res = api("POST", "repos/%s/issues/%d/comments" % (op.repo, op.number), {"body": text})
        except (Rejected, NotFound):
            e["status"] = "rejected"
            save_journal(j)
            raise
        cid = res.get("id") if isinstance(res, dict) else None
        if not isinstance(cid, int):
            raise G.Infra("the closing comment of op %d returned no comment id" % i)
        e["comment"] = cid
        save_journal(j)
        commented = True
    if commented:
        e["close_sent"] = True                          # the undo reopens only a close this run sent (a person's close is not its to undo)
        save_journal(j)
    try:
        res = api(method, path, payload)
    except (Rejected, NotFound):
        if commented:
            e["close_sent"] = False                     # refused: nothing closed; the entry stays open so the undo retracts the comment
        else:
            e["status"] = "rejected"                    # GitHub said no: nothing landed, nothing to undo
        save_journal(j)
        raise
    if op.kind == "issue-create":
        num = res.get("number") if isinstance(res, dict) else None
        if not isinstance(num, int):
            raise G.Infra("the create of op %d returned no issue number" % i)
        e["number"] = num
    elif op.kind == "issue-comment":
        cid = res.get("id") if isinstance(res, dict) else None
        if not isinstance(cid, int):
            raise G.Infra("the comment of op %d returned no comment id" % i)
        e["comment"] = cid
    elif op.kind == "pr-create":
        pnum = res.get("number") if isinstance(res, dict) else None
        if not isinstance(pnum, int):
            raise G.Infra("the pull request of op %d returned no number" % i)
        e["number"] = pnum
    elif op.kind == "pr-ready":
        got = (((res.get("data") or {}).get("markPullRequestReadyForReview") or {}).get("pullRequest") or {}) \
            if isinstance(res, dict) and not res.get("errors") else {}
        if got.get("isDraft") is not False:
            raise G.Infra("the ready mutation of op %d did not answer isDraft false" % i)
    e["status"] = "done"
    save_journal(j)
    say("done op %d: %s %s%s" % (i, op.kind, op.repo, "#%d" % e["number"] if e.get("number") else
                                 " comment %d" % e["comment"] if e.get("comment") else ""))
    return OK


def file_pr_do(p, op, e, j, text):
    """file-pr's writes, each saved in the journal before the next: blob, tree and commit (objects no ref reaches, invisible until
    the branch exists), then the branch ref, then the pull request. Every input is what p.go() just read and matched against the
    signed plan line: the commit's parent is the base tip it names, the file keeps the mode of the file it replaces. Each SHA
    GitHub answers is checked: the blob's must be git's id of the pinned bytes."""
    w, repo, i = p.w, op.repo, op.i
    base_tip, root, mode, replaces, email, login = p.files[i]
    who = {"name": login, "email": email}
    blob_want = git_blob_sha(op.content)
    e.update(base=op.base, base_tip=base_tip, branch=op.branch, path=op.path, content_sha256=op.content_pin[2], blob=blob_want,
             mode=mode, replaces=replaces, title=op.title, draft=op.draft, posted=text)
    j["entries"][str(i)] = e
    save_journal(j)

    def sha_of(answer, what):
        s = answer.get("sha") if isinstance(answer, dict) else None
        if not isinstance(s, str) or not HEAD_RE.fullmatch(s):
            raise G.Infra("the %s of op %d returned no SHA" % (what, i))
        return s
    blob = sha_of(api("POST", "repos/%s/git/blobs" % repo, {"content": base64.b64encode(op.content).decode("ascii"),
                                                            "encoding": "base64"}), "blob")
    if blob != blob_want:
        raise G.Infra("the blob of op %d is %s, not git's id of the pinned bytes %s" % (i, blob, blob_want))
    tree = sha_of(api("POST", "repos/%s/git/trees" % repo, {"base_tree": root, "tree": [
        {"path": op.path, "mode": mode, "type": "blob", "sha": blob}]}), "tree")
    csha = sha_of(api("POST", "repos/%s/git/commits" % repo, {"message": op.title, "tree": tree, "parents": [base_tip],
                                                              "author": who, "committer": who}), "commit")
    e["commit"] = csha
    save_journal(j)
    try:
        api("POST", "repos/%s/git/refs" % repo, {"ref": "refs/heads/%s" % op.branch, "sha": csha})
    except (Rejected, NotFound):
        e["status"] = "rejected"                        # no branch: the objects above are unreachable, nothing to undo
        save_journal(j)
        raise
    e["ref"] = "created"
    save_journal(j)
    try:
        res = api("POST", "repos/%s/pulls" % repo, {"title": op.title, "body": text, "head": op.branch, "base": op.base,
                                                    "draft": op.draft})
    except (Rejected, NotFound):
        e["pr"] = "rejected"                            # GitHub said no: the branch exists, no pull request does
        save_journal(j)
        raise
    pnum = res.get("number") if isinstance(res, dict) else None
    if not isinstance(pnum, int):
        raise G.Infra("the pull request of op %d returned no number" % i)
    e.update(number=pnum, status="done")
    save_journal(j)
    say("done op %d: file-pr %s#%d branch %s commit %s" % (i, repo, pnum, op.branch, csha))
    return OK
