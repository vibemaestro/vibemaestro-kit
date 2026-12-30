#!/usr/bin/env python3
"""Every small set of runs against one invariant of the guarded merge: what `checks`, `required` and `run-base` let pass, they let
pass too when every run that is not this PR's is taken away (a push run stays where this PR has no run of the check).

    run_base_all.py <gates directory>

Prints `<sets> sets, <accepted> accepted, <n> only through another's run, <n> refused though its own runs pass`, then the first few.
"""
import sys
import types

sys.path.insert(0, sys.argv[1])
import merge_guard as M  # noqa: E402
import merge_guard_parts.app.run_base as RB  # noqa: E402

RB.branch_prs = lambda a, pr: ("o/r", [{"number": 7, "base": "main", "head": "h", "closed": None, "moved": None}])   # the GraphQL read
SOURCE = {"own": ("pull_request", "b"), "other": ("pull_request", "x"), "push": ("push", "b"), "dispatch": ("workflow_dispatch", "b")}
ENDS = ("success", "accepted", "failure", "neutral", "skipped", "cancelled", None)      # accepted: red on the step --accept names


def run(i, name, src, end, hour):
    at, concl = "2026-01-01T%02d:00:00Z" % hour, "failure" if end == "accepted" else end
    return {"kind": "check", "id": i, "name": name, "workflow": name, "workflow_id": name, "app": "github-actions", "started_at": at,
            "status": "completed" if end else "in_progress", "conclusion": concl, "src": src, "step": "Upload" if end == "accepted" else "Test",
            "run": {"id": i, "path": name, "conclusion": concl, "event": SOURCE[src][0], "branch": SOURCE[src][1], "repo": "o/r", "created_at": at}}


def passes(runs, required, accept):
    said = []
    ci = types.SimpleNamespace(spec="github-actions", runs=lambda *_: [dict(r) for r in runs], failed_steps=lambda _repo, r: [r["step"]])
    v = types.SimpleNamespace(cond=lambda _n, good, *_: said.append(bool(good)), na=lambda *_: None, unknown=lambda *_: said.append(False))
    a = types.SimpleNamespace(repo="o/r", pr="7", head="h", accept=accept)
    M.checks(a, {"headRefName": "b", "baseRefName": "main"}, {"required_checks": required, "touch_checks": []}, ci, v)
    return all(said), said


sets, accepted, others, refused = 0, 0, [], []
for own in ENDS + ("none",):
    for newer in [None] + [(s, e) for s in SOURCE for e in ENDS]:
        for lint in [None] + [(s, e) for s in SOURCE for e in ENDS[:2] + ("neutral",)]:
            runs = ([] if own == "none" else [run(1, "unit", "own", own, 1)]) + ([run(2, "unit", *newer, 2)] if newer else []) + (
                [run(3, "lint", *lint, 1)] if lint else [])
            has = set(r["name"] for r in runs if r["src"] == "own" and r["conclusion"] != "skipped")
            mine = [r for r in runs if r["src"] == "own" or r["src"] == "push" and r["name"] not in has]
            for required in ([], ["unit"], ["lint"], ["unit", "lint"]):
                for accept in ([], ["unit:Upload", "lint:Upload"]):
                    sets += 1
                    good, said = passes(runs, required, accept)
                    alone = passes(mine, required, accept)[0]
                    accepted += good
                    if good and not alone:
                        others.append((own, newer, lint, required, accept))
                    if alone and not good and said.count(False) == 1 and not said[1]:       # `run-base` alone refused it
                        refused.append((own, newer, lint, required, accept))
print("%d sets, %d accepted, %d only through another's run, %d refused though its own runs pass" % (sets, accepted, len(others), len(refused)))
for x in others[:3] + refused[:3]:
    print("  own %s, newer %s, lint %s, required %s, accept %s" % x)
