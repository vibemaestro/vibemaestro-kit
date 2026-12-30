#!/usr/bin/env python3
"""A fake `gh` for kit:owner-merge (tests/test-kit-owner-merge.sh): the calls the kit and the guard's check reader make, on a JSON
world file.

Usage: owner_merge_gh.py <world.json> <log> <gh args...>

The world:
  "prs": {"<owner/repo>#<n>": {"state", "isDraft", "head", "mergeable", "base", "files": [...], "renamed": {new: old},
          "added": [...], "removed": [...], "files_fail": <bool>, "pages": <n>, "page_junk": <text> (`api …/pulls/<n>/files`;
          a file in no list is "modified"; at most 3000 as GitHub lists; `pr diff` fails above 300 files as GitHub's does),
          "unknown_reads": <n>, "mergeState": <GitHub's mergeStateStatus, default BLOCKED>, "review": <reviewDecision, default "">,
          "queue": <bool>, "on_merge": {"<owner/repo>#<n>": {field: value}}, "merge_5xx": ["landed"|"lost", ...],
          "merged_head": <sha>, "merged_base": <branch>, "late_reads": <n>, "after_call": {field: value}}}
  "view_fail": <n>   the next n `pr view` calls fail with GitHub's 502; a PR's "view_fail_after_merge": <n> sets it when it merges
  "checks": {"<owner/repo>@<sha>": [[name, started_at, status, conclusion, workflow?]]}   (workflow defaults to "ci")
  "workflow_runs": {"<owner/repo>@<sha>/<workflow>": {"status", "conclusion"}}               (else completed, red when a run is)
  "statuses": {"<owner/repo>@<sha>": [[context, state, created_at]]}
  "git": {"<owner/repo>": {"commits": {<sha>: [parent sha, ...]}, "refs": {<branch>: <sha>}}}   (the back-merge lane's reads: a
          PR's "headRef" (default topic), `api repos/<o>/<r>` (default branch main), `git/ref/heads/release` (404 when absent),
          `compare/<a>...<b>` from the commit graph, `git/commits/<sha>` its parents; with "fail": true that read is HTTP 500)
  "config": {"<owner/repo>": <text>}   the base's .vibemaestro/sdlc.json, read by the guarded merge's dry run (default: CONFIG)
  "ahead_by": {"<a>...<b>": <n>}       a comparison's ahead_by (default 0: the guard's `behind` holds)
  "compare_files": {"<a>...<b>": [path, ...]}   the files a comparison lists, each modified (default none)
  "statuses_fail_after": <n>            every statuses read after the first n fails with GitHub's 502 (a read that breaks half way)
The guarded merge's other reads: `pr view --repo … --json <fields>` prints those fields as one JSON object (a PR's "body", "url");
`git/ref/heads/main` is the graph's main, else BASE; `git/trees/<head>?recursive=1` lists the PR's files (a PR's "modes":
{path: mode}, default 100644); the base's trees hold one regular file, .vibemaestro/sdlc.json.
GitHub's own answers: check-runs without `filter=all` lists only the newest run per name (GitHub's default `filter=latest`);
`pr view` prints the kit's seven fields joined by the unit separator, and the head ref eighth when --json names headRefName, then
the merge state and review decision when it names mergeStateStatus (UNKNOWN while the PR reads UNKNOWN); `pr merge` is refused unless the PR is OPEN, MERGEABLE and its head is --match-head-commit; then it reads MERGED with a merge
commit, mergeability UNKNOWN, and the PR's on_merge changes apply to the others; a PR with "queue" is only queued (an auto-merge
request, exit 0), as on a base that requires a merge queue. An open PR with unknown_reads > 0 reads UNKNOWN that many more
times. "merge_5xx" serves one fault per `pr merge` call, the first first, a 5xx in the words of gh's GraphQL client
(`non-200 OK status code: 502 Bad Gateway body: …`): "landed" merges and then answers 502 (GitHub merged, the answer was lost),
"lost" answers 502 and merges nothing, "refused" is GitHub's GraphQL refusal (no status), "blocked" gh's own refusal before any request, "timeout" GitHub's own query timeout (status 200, merges nothing), "raced" has another hand merge the PR
just before the call, "dropped" merges and then loses the connection (gh: `http2: client connection lost`), "late" merges but reads OPEN for "late_reads" (default 1) more `pr view` calls, then MERGED, and
answers 502. "after_call" changes the PR itself once a call exits 0 (a queued PR whose head another hand moves). On a PR merged already `pr merge` does as gh does: `! Pull request … was already merged`, exit 0, no pin. "merged_head" and "merged_base" are the head and base the PR
reads once merged (another head merged, or into another base). Each merge GitHub accepted is one log line `merge|queued <owner/repo>#<n> match <sha> admin yes|no`
(`merge-commit` for a call with --merge), each lost,
refused, blocked or timed-out one `502|refused|blocked|timeout <owner/repo>#<n> match <sha>`; any other call exits 2.
"""
import hashlib
import io
import json
import sys
import zipfile

world_path, log_path, args = sys.argv[1], sys.argv[2], sys.argv[3:]
world = json.load(open(world_path))
GREEN = ("success", "skipped", "neutral")
BASE = "b0" * 20
CONFIG = json.dumps({"schema": 1, "merge": {"deny_globs": [".github/workflows/**", ".vibemaestro/**"]}})


def opt(name):
    return args[args.index(name) + 1] if name in args else None


def pr_key():
    return "%s#%s" % (opt("-R") or opt("--repo"), args[2])


def fail(msg, rc=1):
    sys.stderr.write(msg + "\n")
    sys.exit(rc)


def save():
    json.dump(world, open(world_path, "w"))


def ancestors(g, sha):
    """`sha` and every commit it reaches in the commit graph `g`."""
    seen, todo = set(), [sha]
    while todo:
        c = todo.pop()
        if c not in seen:
            seen.add(c)
            todo += g["commits"].get(c, [])
    return seen


def compare(g, a, b):
    """GitHub's compare status of `a...b` (b against a), each a SHA or a branch of the graph."""
    a, b = g["refs"].get(a, a), g["refs"].get(b, b)
    if a == b:
        return "identical"
    return "ahead" if a in ancestors(g, b) else "behind" if b in ancestors(g, a) else "diverged"


def commit_runs(repo, sha):
    """[(workflow, check run)] of one commit, ids and suites stable by workflow name."""
    rows = world.get("checks", {}).get("%s@%s" % (repo, sha), [])
    wfs = sorted(set(r[4] if len(r) > 4 else "ci" for r in rows))
    out = []
    for i, r in enumerate(rows):
        wf = r[4] if len(r) > 4 else "ci"
        out.append((wf, {"id": 1000 + i, "name": r[0], "started_at": r[1], "status": r[2], "conclusion": r[3] or None,
                         "app": {"slug": "github-actions"}, "check_suite": {"id": 500 + wfs.index(wf)}}))
    return wfs, out


if args[:2] == ["pr", "view"]:
    if world.get("view_fail", 0) > 0:
        world["view_fail"] -= 1
        save()
        fail("non-200 OK status code: 502 Bad Gateway body: \"<html><body><h1>502 Server Error</h1></body></html>\"")
    p = world["prs"].get(pr_key()) or fail("GraphQL: Could not resolve to a PullRequest")
    if "pending_merge" in p:
        if p["late_views"] > 0:
            p["late_views"] -= 1
        else:
            p.update(p.pop("pending_merge"))
        save()
    mergeable = p["mergeable"]
    if p["state"] == "OPEN" and p.get("unknown_reads", 0) > 0:
        p["unknown_reads"] -= 1
        mergeable = "UNKNOWN"
        save()
    if "-q" not in args:                                 # the guarded merge: the fields it names, one JSON object
        view = {"number": int(args[2]), "state": p["state"], "isDraft": p["isDraft"], "baseRefName": p["base"],
                "headRefName": p.get("headRef", "topic"), "headRefOid": p["head"], "mergeable": mergeable,
                "changedFiles": len(p["files"]), "url": "https://github.com/%s" % pr_key(), "body": p.get("body", "")}
        print(json.dumps(dict((k, view[k]) for k in opt("--json").split(","))))
        sys.exit(0)
    print("\x1f".join([p["state"], str(p["isDraft"]).lower(), p["head"], mergeable, p["base"], p.get("mergeCommit", ""),
                        str(bool(p.get("autoMerge"))).lower()] + ([p.get("headRef", "topic")] if "headRefName" in opt("--json") else [])
                     + ([mergeable if mergeable == "UNKNOWN" else p.get("mergeState", "BLOCKED"), p.get("review", "")]
                        if "mergeStateStatus" in opt("--json") else [])))
elif args[:2] == ["api", "graphql"]:                      # the pull requests of a head branch; "branch_prs": {"<repo>#<pr>": [node fields]}
    given = dict(a.split("=", 1) for a in args if "=" in a)
    repo = "%s/%s" % (given["owner"], given["name"])
    if world.get("graphql_fail"):
        fail("gh: Server Error (HTTP 500)")
    nodes = [dict({"number": int(k.partition("#")[2]), "baseRefName": p["base"], "headRefOid": p["head"], "closedAt": None,
                   "headRepository": {"nameWithOwner": repo}, "timelineItems": {"nodes": []}}, **o)
             for k, p in world["prs"].items() if k.startswith(repo + "#") and p.get("headRef", "topic") == given["branch"]
             for o in [{}] + world.get("branch_prs", {}).get(k, [])]
    print(json.dumps({"data": {"repository": {"pullRequests": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes}}}}))
elif args[:1] == ["api"] and any(a.startswith("repos/") for a in args):
    url = next(a for a in args if a.startswith("repos/"))
    path, _, query = url.partition("?")
    parts = path.split("/")                              # repos/<owner>/<repo>/...
    repo = "%s/%s" % (parts[1], parts[2])
    g = world.get("git", {}).get(repo, {"commits": {}, "refs": {}})
    if len(parts) == 3:
        print(json.dumps({"full_name": repo, "default_branch": "main"}))
    elif parts[3:] == ["git", "ref", "heads", "release"]:
        if "release" not in g["refs"]:
            fail("gh: Not Found (HTTP 404)")
        print(json.dumps({"ref": "refs/heads/release", "object": {"sha": g["refs"]["release"], "type": "commit"}}))
    elif parts[3:] == ["git", "ref", "heads", "main"]:
        print(json.dumps({"ref": "refs/heads/main", "object": {"sha": g["refs"].get("main", BASE), "type": "commit"}}))
    elif parts[3:] == ["contents", ".vibemaestro", "sdlc.json"]:
        print(world.get("config", {}).get(repo, CONFIG))
    elif parts[3:5] == ["git", "trees"] and query == "recursive=1":
        pr = next(p for k, p in world["prs"].items() if k.startswith(repo + "#") and p["head"] == parts[5])
        print(json.dumps({"truncated": False, "tree": [{"path": f, "mode": pr.get("modes", {}).get(f, "100644"), "type": "blob"}
                                                        for f in pr["files"]]}))
    elif parts[3:5] == ["git", "trees"]:
        print(json.dumps({"tree": [{"path": "sdlc.json", "mode": "100644", "type": "blob", "sha": "c0" * 20}] if parts[5] == "vm" else
                          [{"path": ".vibemaestro", "mode": "040000", "type": "tree", "sha": "vm"}]}))
    elif parts[3:4] == ["compare"]:
        a, _sep, b = parts[4].partition("...")
        print(json.dumps({"status": compare(g, a, b), "ahead_by": world.get("ahead_by", {}).get(parts[4], 0),
                          "files": [{"filename": f, "status": "modified"} for f in world.get("compare_files", {}).get(parts[4], [])]}))
    elif parts[3:5] == ["git", "commits"]:
        if g.get("fail"):
            fail("gh: Server Error (HTTP 500)")
        print(json.dumps({"sha": parts[5], "parents": [{"sha": c} for c in g["commits"].get(parts[5], [])]}))
    elif parts[3:] == ["actions", "runs"]:
        sha = dict(q.split("=") for q in query.split("&"))["head_sha"]
        wfs, runs = commit_runs(repo, sha)
        out = []
        for n, wf in enumerate(wfs):
            red = any(r["conclusion"] not in GREEN for w, r in runs if w == wf)
            st = world.get("workflow_runs", {}).get("%s@%s/%s" % (repo, sha, wf), {})
            branch = next((p.get("headRef", "topic") for k, p in world["prs"].items() if k.startswith(repo + "#") and p["head"] == sha), "topic")
            out.append({"id": 900 + n, "event": "pull_request", "head_branch": branch, "head_repository": {"full_name": repo},
                        "created_at": "2026-10-16T08:00:00Z", "check_suite_id": 500 + n, "name": wf, "workflow_id": 70 + n,
                        "path": world.get("wf_paths", {}).get(wf, ".github/workflows/%s.yml" % wf), "status": st.get("status", "completed"),
                        "conclusion": st.get("conclusion", "failure" if red else "success")})
        print(json.dumps({"total_count": len(out), "workflow_runs": out}))
    elif parts[3:5] == ["actions", "runs"] and parts[6:7] == ["artifacts"]:    # "blocks": {"<repo>": the text of its trust-touches artifact}
        text = world.get("blocks", {}).get(repo)
        print(json.dumps({"artifacts": [] if text is None else [
            {"id": 77, "name": "trust-touches", "size_in_bytes": len(text), "expired": False}]}))
    elif parts[3:] == ["actions", "artifacts", "77", "zip"]:
        blob = io.BytesIO()
        with zipfile.ZipFile(blob, "w") as z:
            z.writestr("trust-touches.txt", world["blocks"][repo])
        sys.stdout.buffer.write(blob.getvalue())
    elif parts[3:4] == ["commits"] and parts[5:6] == ["check-runs"]:
        _wfs, runs = commit_runs(repo, parts[4])
        runs = [r for _w, r in runs]
        if "filter=all" not in query.split("&"):
            newest = {}
            for r in runs:
                if r["name"] not in newest or r["started_at"] > newest[r["name"]]["started_at"]:
                    newest[r["name"]] = r
            runs = list(newest.values())
        print(json.dumps({"total_count": len(runs), "check_runs": runs}))
    elif parts[3:4] == ["pulls"] and parts[5:6] == ["files"]:     # one page; a PR's "renamed" {new: old}, "files_fail" a 502
        pr = world["prs"]["%s#%s" % (repo, parts[4])]
        if pr.get("files_fail"):
            fail("gh: HTTP 502: Bad Gateway (https://api.github.com/%s)" % args[1])
        ren, n = pr.get("renamed", {}), max(1, pr.get("pages", 1))     # "pages": the files as n arrays (real gh joins them into one)
        status = lambda f: ("renamed" if f in ren else "added" if f in pr.get("added", ()) else "removed" if f in pr.get("removed", ())
                            else "modified")                    # "added", "removed": lists of the PR's files with that status
        rows = [dict({"filename": f, "status": status(f)}, **({"previous_filename": ren[f]} if f in ren else {})) for f in pr["files"]]
        rows = rows[:3000]                                             # GitHub's files API lists at most 3000
        size = -(-len(rows) // n) or 1
        for k in range(n):
            print(json.dumps(rows[k * size:(k + 1) * size]))
        if "page_junk" in pr:                                          # "page_junk": one more page, printed as given
            print(pr["page_junk"])
    elif parts[3:4] == ["issues"] and parts[5:6] == ["comments"]:   # "comments": {"<repo>#<pr>": [API comments]}; "comments_fail"
        if world.get("comments_fail"):
            fail("gh: HTTP 502: Bad Gateway (https://api.github.com/%s)" % url)
        print(json.dumps(world.get("comments", {}).get("%s#%s" % (repo, parts[4]), [])))
    elif parts[3:4] == ["commits"] and parts[5:6] == ["statuses"]:
        if "statuses_fail_after" in world:
            world["statuses_reads"] = world.get("statuses_reads", 0) + 1
            save()
            if world["statuses_reads"] > world["statuses_fail_after"]:
                fail("gh: HTTP 502: Bad Gateway (https://api.github.com/%s)" % url)
        rows = world.get("statuses", {}).get("%s@%s" % (repo, parts[4]), [])
        print(json.dumps([{"id": 3000 + i, "context": c, "state": s, "created_at": t} for i, (c, s, t) in enumerate(rows)]))
    else:
        fail("fake gh: unexpected %s" % " ".join(args), 2)
elif args[:2] == ["pr", "diff"] and "--name-only" in args:
    if len(world["prs"][pr_key()]["files"]) > 300:                    # GitHub refuses the diff above 300 files
        fail("could not find pull request diff: HTTP 406: Sorry, the diff exceeded the maximum number of files (300). "
             "Consider using 'List pull requests files' API or locally cloning the repository instead. (PullRequest.diff too_large)")
    for f in world["prs"][pr_key()]["files"]:
        print(f)
elif args[:2] == ["pr", "merge"]:
    key, match = pr_key(), opt("--match-head-commit")
    p = world["prs"].get(key) or fail("no such pull request")
    fault = p["merge_5xx"].pop(0) if p.get("merge_5xx") else None
    if fault == "timeout":
        save()
        with open(log_path, "a") as f:
            f.write("timeout %s match %s\n" % (key, match))
        fail("GraphQL: Something went wrong while executing your query. This may be the result of a timeout, or it could be a "
             "GitHub bug. Please include `C0DE:1234:5678` when reporting this issue.")
    if fault == "blocked":
        save()
        with open(log_path, "a") as f:
            f.write("blocked %s match %s\n" % (key, match))
        fail("X Pull request %s is not mergeable: the base branch policy prohibits the merge." % key)
    if fault in ("lost", "refused"):
        save()
        with open(log_path, "a") as f:
            f.write("%s %s match %s\n" % ("502" if fault == "lost" else "refused", key, match))
        fail("non-200 OK status code: 502 Bad Gateway body: \"<html><body><h1>502 Server Error</h1></body></html>\"" if fault == "lost"
             else "GraphQL: Base branch was modified. Review and try the merge again. (mergePullRequest)")
    if fault == "raced":
        p.update(state="MERGED", mergeable="UNKNOWN", mergeCommit=hashlib.sha1(key.encode()).hexdigest(), head=p.get("merged_head", p["head"]))
        save()
    if p["state"] == "MERGED":
        sys.stderr.write("! Pull request %s was already merged\n" % key)
        sys.exit(0)
    if p["state"] != "OPEN":
        fail("GraphQL: Pull request %s is not open (mergePullRequest)" % key)
    if match != p["head"]:
        fail("GraphQL: Head branch was modified. Review and try the merge again. (mergePullRequest)")
    if p["mergeable"] != "MERGEABLE":
        fail("X Pull request %s is not mergeable: the merge commit cannot be cleanly created." % key)
    merged = dict(state="MERGED", mergeable="UNKNOWN", mergeCommit=hashlib.sha1(key.encode()).hexdigest(),
                  head=p.get("merged_head", p["head"]), base=p.get("merged_base", p["base"]))
    if p.get("queue"):
        p["autoMerge"] = True
        word = "queued"
    elif fault == "late":
        p.update(pending_merge=merged, late_views=p.get("late_reads", 1))
        word = "merge"
    else:
        p.update(merged)
        world["view_fail"] = p.get("view_fail_after_merge", 0)
        for other, change in p.get("on_merge", {}).items():
            world["prs"][other].update(change)
        word = "merge"
    save()
    with open(log_path, "a") as f:
        f.write("%s %s match %s admin %s\n" % (word + ("-commit" if word == "merge" and "--merge" in args else ""), key, match, "yes" if "--admin" in args else "no"))
    if fault == "dropped":
        fail("Post \"https://api.github.com/graphql\": http2: client connection lost")
    if fault in ("landed", "late"):
        fail("non-200 OK status code: 502 Bad Gateway body: \"<html><body><h1>502 Server Error</h1></body></html>\"")
    p.update(p.pop("after_call", {}))
    save()
else:
    fail("fake gh: unexpected %s" % " ".join(args), 2)
