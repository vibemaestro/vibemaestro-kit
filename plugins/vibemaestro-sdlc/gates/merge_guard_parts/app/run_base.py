"""`run-base`: a check run counts only when no pull request into another base can have made it.

GitHub never says which base a run judged: a run's `pull_requests` list is read live (empty once the PR closed), and the pulls of
a commit leave out one closed without a merge. So the run is tied by exclusion: it ran for this PR's head branch and repository,
and no PR of that branch, open or closed, had another base around the run's creation (a re-run keeps `created_at`).
"""
import backends as B
import gate_common as G

from merge_guard_parts.app.pr_reads import judge_run
from merge_guard_parts.domain.ci_runs import label, latest_runs, parse_time, run_key

PR_EVENTS = ("pull_request", "pull_request_target", "pull_request_review", "pull_request_review_comment")
# GitHub creates a run some seconds after its event (3 to 6 measured): a base change this close before it may have come after the event
LAG_S = 60
QUERY = """query($owner: String!, $name: String!, $branch: String!, $endCursor: String) {
  repository(owner: $owner, name: $name) { pullRequests(headRefName: $branch, first: 100, after: $endCursor) {
    pageInfo { hasNextPage endCursor }
    nodes { number baseRefName headRefOid closedAt headRepository { nameWithOwner }
      timelineItems(itemTypes: [BASE_REF_CHANGED_EVENT, AUTOMATIC_BASE_CHANGE_SUCCEEDED_EVENT], last: 1) {
        nodes { ... on BaseRefChangedEvent { createdAt } ... on AutomaticBaseChangeSucceededEvent { createdAt } } } } } } }"""


def seconds(stamp):
    t = parse_time(stamp)
    if t is None:
        raise ValueError("no time")
    return t


def branch_prs(a, pr):
    """(this PR's head repository, every PR of its head branch there, open or closed: number, base, head, closed, moved)."""
    owner, name = a.repo.split("/")
    rc, out, err = B.gh(["api", "graphql", "--paginate", "-f", "owner=" + owner, "-f", "name=" + name,
                         "-f", "branch=" + (pr.get("headRefName") or ""), "-f", "query=" + QUERY])
    if rc != 0:
        raise G.Infra("the pull requests of the head branch cannot be read: %s" % err[:200])
    try:
        pages = [p["data"]["repository"]["pullRequests"] for p in B.json_values(out)]
        nodes = [n for p in pages for n in p["nodes"]]
        home = [n["headRepository"]["nameWithOwner"] for n in nodes if n["number"] == int(a.pr)][0]
        if pages[-1]["pageInfo"]["hasNextPage"] is not False:
            raise ValueError("cut")
        return home, [{"number": n["number"], "base": n["baseRefName"], "head": n["headRefOid"],
                       "closed": None if n["closedAt"] is None else seconds(n["closedAt"]),
                       "moved": max([seconds(e["createdAt"]) for e in n["timelineItems"]["nodes"]], default=None)}
                      for n in nodes if (n["headRepository"] or {}).get("nameWithOwner") == home]
    except (KeyError, IndexError, TypeError, ValueError):
        raise G.Infra("the pull requests of the head branch cannot be read: an answer without this PR or one of its fields")


def other_base(a, base, prs, run):
    """Why a run of this PR's branch may have judged another base than `base`, else None."""
    t = parse_time(run.get("created_at"))
    if t is None:
        return "its run has no readable creation time"
    for p in prs:
        if p["base"] == base and (p["moved"] is None or p["moved"] + LAG_S < t):
            continue
        own = p["number"] == int(a.pr)
        if not own and p["closed"] is not None and p["closed"] + LAG_S < t and p["head"] != a.head:
            continue                                    # closed before the run, at another commit: it cannot have made it
        return "its run may have judged another base: %s push a new commit to this branch" % (
            "this PR's base changed after it: a minute after the change" if own else
            "#%s, of the same branch, %s: close it if it is open, and a minute later" % (
                p["number"], "targets " + p["base"] if p["base"] != base else "had another base then"))
    return None


def run_base(a, pr, ci, runs, latest, worth, mcfg, V):
    """The condition `run-base`: a newer run that is not this PR's never speaks for it. Where this branch has a run of a check,
    that run is judged; where it has none, a required or touch check needs one, but for a run that judges no base (`push`, another
    app, an `external:` adapter: a required check may rest on it), and any other check is not relied on. This branch's own
    run must meet what `checks` and `required` ask of the newest one (`worth`: what `checks` made of each run, by id)."""
    try:
        home, prs = branch_prs(a, pr)
    except G.Infra as e:
        V.unknown("run-base", str(e))
        return
    external = ci.spec.startswith("external:")

    def ours(r):
        run = {} if external else r.get("run") or {}
        return run.get("event") in PR_EVENTS and (run.get("branch"), run.get("repo")) == (pr.get("headRefName"), home)
    own = dict((run_key(r), r) for r in latest_runs([r for r in runs if ours(r) and r.get("conclusion") != "skipped"]))
    required, judged, greens, bad, notes = mcfg["required_checks"], 0, 0, [], []
    for r in latest:
        names, why = (r.get("name"), label(r)), None
        value = worth.get(id(r), "red")
        lets = value != "red" and r.get("conclusion") != "skipped"                      # `checks` lets it pass
        touch = any(n in names for n in mcfg["touch_checks"])
        needed = touch or any(n in names for n in required)
        if r.get("kind") == "status" or not (needed or lets):       # red, pending or skipped: `checks` says so
            continue
        event = None if external else (r.get("run") or {}).get("event")
        mine = r if ours(r) else own.get(run_key(r))
        if mine:
            if mine is not r and (lets or touch):
                value = judge_run(a, ci, mine)[0]
                if value == "red" or needed and value != "green" or touch and mine["run"].get("conclusion") != "success":
                    why = "a newer run that is not this PR's stands before its own, which is not green (%s): %s" % (
                        mine.get("conclusion") or "pending", "wait for its own or re-run it")
            why = why or other_base(a, pr.get("baseRefName"), prs, mine["run"])
        elif external or event == "push" or r.get("app") != "github-actions":
            if touch:
                why = "a touch check reads its base, and this run judged none: run it on pull_request"
            elif needed or not required:
                notes.append("note: %s judged no base (%s)" % (
                    names[1], "a push run" if event == "push" else "not a workflow run of GitHub Actions"))
        elif not needed:
            continue
        elif event in PR_EVENTS:
            why = "its run is another branch's, and this branch has none: push a new commit to this branch"
        else:
            why = "its run's event is %s, which can judge anything: run it on pull_request" % (event or "unknown")
        judged += 1
        greens += value == "green"
        if why:
            bad.append("%s (%s)" % (names[1], why))
    if not required and not greens and not bad and "green" in worth.values():
        bad.append("no green check run is this PR's, and merge.required_checks names none: run one on pull_request")
    V.cond("run-base", not bad, "%d run(s) judged%s" % (judged, "; not known to have judged %s: %s" % (
        pr.get("baseRefName"), "; ".join(bad)) if bad else ""), notes)
