#!/usr/bin/env python3
"""The cases of tests/test-gates-evidence.sh: the pr-evidence gate's decision, its patch-id carry-over on real git, and its workflow.

    evidence_cases.py <family> <plugin dir> <scratch dir>

One line per check: `ok\t<label>` or `FAIL\t<label>`. Families:
  decide    synthetic facts: what counts as review and E2E evidence, pinned to the head, stale, carried over, ignored
  exempt    synthetic facts: evidence.exempt, the App's one-line image bump under named paths, and each condition that refuses it
  carry     real git repositories: a pure merge of the base keeps the patch-id, a PR-side change after the evidence does not
  rounds    synthetic facts and real git: the round count and its cap of 3, the round-3 reason, the one fix check after round 3
  workflow  the template: the jobs' `if` evaluated per event (tests/fixtures/gh_expr.py), the re-run job's fences
"""
import os
import re
import subprocess
import sys

import yaml

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gh_expr  # noqa: E402

H, OLD = "a" * 40, "b" * 40


def say(cond, label):
    sys.stdout.write("%s\t%s\n" % ("ok" if cond else "FAIL", label))


def gate(plugin):
    sys.path.insert(0, os.path.join(plugin, "gates"))
    import pr_evidence
    return pr_evidence


def cfg_of(E, data):
    C = E.gc.sdlc_config
    return C.effective(data)


N = [0]


def c(body, assoc="MEMBER", t=None, author="alice", author_type="User", app=None, u=None):
    """A comment; `u` is its updated_at (the API's own field), absent when not given."""
    N[0] += 1                   # the time is minutes and seconds of the count, so it sorts as text past 99 comments
    d = {"url": "https://example.invalid/c/%d" % N[0], "author": author, "association": assoc, "body": body,
         "created_at": t or "2026-10-20T10:%02d:%02dZ" % divmod(N[0], 60), "id": N[0], "author_type": author_type, "app": app}
    if u:
        d["updated_at"] = d["created_at"] if u == "same" else u
    return d


def bot(body, slug="acme-ai", author=None, app=None):
    """A comment as GitHub records one an App's installation token posted: Bot `<slug>[bot]`, association NONE, via the App."""
    return c(body, assoc="NONE", author=author or slug + "[bot]", author_type="Bot", app=app or slug)


def run(E, cfg, comments, files=(), capped=False, carry=None, base_moved=None):
    carry = carry or {}
    facts = {"head": H, "files": list(files), "capped": capped, "comments": comments, "base": "main", "base_moved": base_moved,
             "carry": lambda s: carry.get(s, (None, "the PR's own changes differ since then (patch-id p → q)"))}
    rc, lines = E.decide(facts, cfg)
    return rc, "\n".join(lines)


def fam_decide(plugin, scratch):
    E = gate(plugin)
    plain = cfg_of(E, {})
    ui = cfg_of(E, {"evidence": {"ui_paths": ["web/**"]}})
    rev = "SHA: %s — review round 1 (fresh-context Opus)"
    web = [{"filename": "web/app.ts"}]

    def case(label, want_rc, needle, cfg, comments, **kw):
        rc, out = run(E, cfg, comments, **kw)
        say(rc == want_rc and needle in out, "[D] %s: rc %d, says %r (%s)" % (label, want_rc, needle, out.replace("\n", " | ")[:220]))

    case("no comment at all", 1, "no AI-review comment pins the head " + H, plain, [])
    case("a review pinned to the head", 0, "review ok", plain, [c(rev % H)])
    case("a review pinned to an older head", 1, "pins %s; the head is %s" % (OLD, H), plain, [c(rev % OLD)])
    case("a short SHA", 1, "only the full 40-hex head counts", plain, [c(rev % H[:7])])
    case("a review by an outside commenter", 1, "ignored: ", plain, [c(rev % H, assoc="NONE", author="mallory")])
    case("…an outside commenter is not evidence even with a member's stale one", 1, "pins %s" % OLD, plain,
         [c(rev % OLD), c(rev % H, assoc="CONTRIBUTOR")])
    case("a review only inside a code fence", 1, "no AI-review comment", plain, [c("```\n" + rev % H + "\n```")])
    case("a review only inside an HTML comment", 1, "no AI-review comment", plain, [c("<!-- " + rev % H + " -->")])
    case("a first line without a round number", 1, "no AI-review comment", plain, [c("SHA: %s — review done" % H)])
    case("a first line without the word review", 1, "no AI-review comment", plain, [c("SHA: %s — round 1 merged main" % H)])
    case("the SHA not right after the prefix", 1, "no AI-review comment", plain, [c("SHA: see %s review round 1" % H)])
    case("the newest review decides: an older one on the head, a newer one stale", 1, "pins %s" % OLD, plain,
         [c(rev % H), c(rev % OLD)])
    case("a stale review carried over a pure merge (same patch-id)", 0, "carried from %s" % OLD, plain, [c(rev % OLD)],
         carry={OLD: ("p" * 40, "")})
    case("…its message names the base", 0, "only merges of main", plain, [c(rev % OLD)], carry={OLD: ("p" * 40, "")})
    case("a stale review whose PR-side changes differ", 1, "patch-id p → q", plain, [c(rev % OLD)])
    case("a stale review that cannot be compared", 1, "pins %s" % OLD, plain, [c(rev % OLD)], carry={OLD: (None, "x is not an ancestor")})
    case("the base moved since the run's event", 1, "the PR's base is now", plain, [c(rev % H)], base_moved="… the PR's base is now dev …")
    case("no UI paths set: no E2E asked", 0, "evidence.ui_paths is not set", plain, [c(rev % H)], files=web)
    case("a non-UI change: no E2E asked", 0, "no changed path matches", ui, [c(rev % H)], files=[{"filename": "lib/a.py"}])
    case("a UI change without E2E evidence", 1, "changes UI paths (web/app.ts)", ui, [c(rev % H)], files=web)
    case("a rename out of a UI path", 1, "changes UI paths (web/old.ts)", ui, [c(rev % H)],
         files=[{"filename": "lib/new.ts", "previous_filename": "web/old.ts"}])
    case("a file list at the API cap counts as UI", 1, "the list is cut", ui, [c(rev % H)], capped=True)
    case("a UI change with E2E pass on the head", 0, "e2e ok", ui, [c(rev % H + "\n\nE2E pass: 12 specs")], files=web)
    case("E2E pass in a comment of its own", 0, "e2e ok", ui, [c(rev % H), c("SHA: %s\nE2E pass" % H)], files=web)
    case("E2E không chạy with a reason", 0, "not run: the UI change is a label", ui,
         [c(rev % H + "\nE2E không chạy: the UI change is a label")], files=web)
    case("E2E không chạy with no reason", 1, "needs a reason of at least 15", ui, [c(rev % H + "\nE2E không chạy:")], files=web)
    case("E2E not run with a short reason", 1, "needs a reason of at least 15", ui, [c(rev % H + "\nE2E not run: no time")], files=web)
    case("an E2E line pinned to an older head", 1, "the latest E2E line", ui, [c(rev % H), c("SHA: %s\nE2E pass" % OLD)], files=web)
    case("an E2E line carried over a pure merge", 0, "e2e ok", ui, [c(rev % H), c("SHA: %s\nE2E pass" % OLD)], files=web,
         carry={OLD: ("p" * 40, "")})
    case("E2E pass inside a fence does not count", 1, "changes UI paths", ui, [c(rev % H + "\n```\nE2E pass\n```")], files=web)
    case("E2E pass by an outside commenter does not count", 1, "changes UI paths", ui,
         [c(rev % H), c("SHA: %s\nE2E pass" % H, assoc="NONE")], files=web)
    case("a review typed with CRLF line ends, a fenced block, then E2E pass", 0, "e2e ok", ui,
         [c((rev % H) + "\r\n\r\n```\r\nlog\r\n```\r\nE2E pass\r\n")], files=web)
    case("E2E pass-through is not a pass", 1, "changes UI paths", ui, [c(rev % H + "\nE2E pass-through broken")], files=web)
    case("a reason of zero-width spaces is no reason", 1, "needs a reason of at least 15", ui,
         [c(rev % H + "\nE2E không chạy: " + "\u200b" * 20)], files=web)
    case("E2E pass inside a script element (GitHub renders none of it)", 1, "changes UI paths", ui,
         [c(rev % H + "\n<script>\nE2E pass\n</script>")], files=web)
    case("E2E không chạy typed in NFD still reads", 0, "not run:", ui,
         [c(rev % H + "\n" + __import__("unicodedata").normalize("NFD", "E2E không chạy: the UI change is a label"))], files=web)
    case("an edited OLD comment does not become the newest (posting time decides)", 0, "review ok", plain,
         [c(rev % OLD, t="2026-10-20T09:00:00Z"), c(rev % H, t="2026-10-20T10:00:00Z")])
    appcfg = cfg_of(E, {"evidence": {"trusted_app": "acme-ai"}})
    case("a review by the trusted App's bot", 0, "review ok", appcfg, [bot(rev % H)])
    case("…the same comment with evidence.trusted_app unset: ignored (as before)", 1, "ignored: ", plain, [bot(rev % H)])
    case("…unset, the ignored line names the key", 1, "evidence.trusted_app is not set, so no App counts", plain, [bot(rev % H)])
    case("a review by another App's bot", 1, "ignored: ", appcfg, [bot(rev % H, slug="other-ai")])
    case("the App's slug in another case (the fence ignores case too)", 0, "review ok", appcfg, [bot(rev % H, app="ACME-ai")])
    rc, out = run(E, appcfg, [c(rev % H, assoc="NONE", author="mallory")])
    say(rc == 1 and "ignored: " in out and "trusted_app" not in out,
        "[D] a plain outside user's ignored line carries no App reason (%s)" % out.replace("\n", " | ")[:160])
    case("a user account named like the slug", 1, "ignored: ", appcfg, [c(rev % H, assoc="NONE", author="acme-ai", app="acme-ai")])
    case("a user account whose login reads <slug>[bot]", 1, "ignored: ", appcfg,
         [c(rev % H, assoc="NONE", author="acme-ai[bot]", app="acme-ai")])
    case("a person posting through the App with their own token", 1, "ignored: ", appcfg,
         [c(rev % H, assoc="NONE", author="mallory", app="acme-ai")])
    case("the App's bot login, posted through another App", 1, "ignored: ", appcfg, [bot(rev % H, app="other-ai")])
    case("another App's bot login, posted through the App", 1, "ignored: ", appcfg, [bot(rev % H, slug="other-ai", app="acme-ai")])
    case("…a person via the App: the ignored line says only the App's bot counts", 1, "only the bot of evidence.trusted_app counts: "
         "acme-ai[bot], posted through acme-ai", appcfg, [c(rev % H, assoc="NONE", author="mallory", app="acme-ai")])
    case("the App's bot login with no App recorded", 1, "ignored: ", appcfg,
         [c(rev % H, assoc="NONE", author="acme-ai[bot]", author_type="Bot")])
    case("E2E pass by the trusted App's bot", 0, "e2e ok", cfg_of(E, {"evidence": {"ui_paths": ["web/**"], "trusted_app": "acme-ai"}}),
         [bot(rev % H + "\nE2E pass")], files=web)
    prefixed = cfg_of(E, {"tokens": {"round_comment_prefix": "Vòng:"}})
    case("the prefix comes from the config", 0, "review ok", prefixed, [c("Vòng: %s — review round 1" % H)])
    case("…and the default prefix no longer counts", 1, "no AI-review comment", prefixed, [c(rev % H)])


def fam_rounds(plugin, scratch):
    E = gate(plugin)
    plain = cfg_of(E, {})
    o1, o2, o3 = "1" * 40, "2" * 40, "3" * 40
    rv = "SHA: %s — review round %d (fresh-context Opus)"
    reach = "; reach: a person of the repo, git push, the PR branch the gate reads"
    why = "\nRound 2 defect: the guard accepts an empty list as green" + reach
    fx = "SHA: %s — fix check of round 3"
    cap = lambda n, reason: "✗ round-cap: rounds=%d cap=3 head=%s (%s)" % (n, H, reason)          # noqa: E731
    stop = lambda reason: "✗ round-stop: rounds=3 cap=3 head=%s (%s)" % (H, reason)               # noqa: E731
    hint = "reach: <who writes the input, with what, through which entry>"
    no4, noreason = "no round 4: the cap is 3", "round 3 names no defect of round 2: add a line \"Round 2 defect: <what>; %s\"" % hint
    noreach = "round 3 names no reached defect of round 2: add \"%s\" to the line \"Round 2 defect: <what>\"" % hint
    bare = ("the fix check names a defect with no reach: the reviewer deletes it and posts a new one whose line adds \"reach: …\", or "
            "whose verdict is \"Fix check: pass\" with the finding as a hardening note")
    missing = lambda reason: "✗ reach-missing: rounds=3 cap=3 head=%s (%s)" % (H, reason)          # noqa: E731

    def case(label, want_rc, needles, comments, absent=(), **kw):
        rc, out = run(E, plain, comments, **kw)
        lines = out.split("\n")
        good = rc == want_rc and all(n in lines for n in needles) and not any(a in out for a in absent)
        say(good, "[R] %s: rc %d, lines %r (%s)" % (label, want_rc, needles, out.replace("\n", " | ")[:300]))

    case("one round on the head", 0, ["rounds ok: rounds=1 cap=3"], [c(rv % (H, 1))])
    case("no round at all: rounds=0, the review is red as before", 1, ["rounds ok: rounds=0 cap=3"], [])
    case("two rounds, the second on the head", 0, ["rounds ok: rounds=2 cap=3"], [c(rv % (o1, 1)), c(rv % (H, 2))])
    case("three rounds, the third names the defect of round 2", 0, ["rounds ok: rounds=3 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + why)])
    case("three rounds, the third names no defect", 1, [cap(3, noreason)], [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3))],
         absent=("rounds ok",))
    case("…the round-3 reason in Vietnamese (NFD typed) counts", 0, ["rounds ok: rounds=3 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)),
          c(rv % (H, 3) + "\n" + __import__("unicodedata").normalize("NFD", "Lỗi vòng 2: the guard accepts an empty list; tầm với: người của repo, git push, nhánh PR"))])
    case("…a reason under 15 visible characters does not", 1, [cap(3, noreason)],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: typo" + reach)])
    case("…zero-width spaces are no reason", 1, [cap(3, noreason)],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: " + "\u200b" * 20)])
    case("…a reason only inside a fence does not count", 1, [cap(3, noreason)],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\n```" + why + "\n```")])
    case("…nor inside an HTML comment", 1, [cap(3, noreason)],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\n<!--" + why + " -->")])
    case("four rounds, each naming a reason", 1, [cap(4, no4)],
         [c(rv % (o1, 1) + why), c(rv % (o2, 2) + why), c(rv % (o3, 3) + why), c(rv % (H, 4) + why)])
    case("the number written is not the count: four comments all saying round 1", 1, [cap(4, no4)],
         [c(rv % (o1, 1)), c(rv % (o2, 1)), c(rv % (o3, 1) + why), c(rv % (H, 1))])
    case("…a first comment saying round 3 is round 1", 0, ["rounds ok: rounds=1 cap=3"], [c(rv % (H, 3))])
    case("an outside commenter's rounds are not counted", 0, ["rounds ok: rounds=2 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2), assoc="NONE", author="mallory"), c(rv % (o3, 3), assoc="CONTRIBUTOR"),
          c(rv % (H, 2))])
    three = [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (o3, 3) + why)]
    case("one fix check after round 3, a pass, on the head", 0, ["rounds ok: rounds=3 cap=3 fix-check=1"],
         three + [c(fx % H + "\nFix check: pass")])
    case("…its review line names the fix check", 0, ["review ok: https://example.invalid/c/%d pins the head %s" % (N[0] + 4, H)],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (o3, 3) + why), c(fx % H + "\nFix check: pass")])
    case("…in Vietnamese", 0, ["rounds ok: rounds=3 cap=3 fix-check=1"], three + [c(fx % H + "\nKiểm sửa: đạt")])
    case("…carried over a pure merge of the base", 0, ["rounds ok: rounds=3 cap=3 fix-check=1"],
         three + [c(fx % OLD + "\nFix check: pass")], carry={OLD: ("p" * 40, "")})
    case("a second fix check", 1, [stop("a second fix check: the PR stops for the coordinator")],
         three + [c(fx % o1 + "\nFix check: pass"), c(fx % H + "\nFix check: pass")], absent=("rounds ok",))
    case("a fix check that found a defect", 1, [stop("the fix check found a defect: the PR stops for the coordinator")],
         three + [c(fx % H + "\nFix check: defect: the empty list still passes" + reach)])
    case("…in Vietnamese", 1, [stop("the fix check found a defect: the PR stops for the coordinator")],
         three + [c(fx % H + "\nKiểm sửa: còn lỗi: danh sách rỗng vẫn qua; tầm với: người của repo, git push, nhánh PR")])
    case("a fix check with no verdict line", 1, [stop("the fix check found a defect: the PR stops for the coordinator")],
         three + [c(fx % H)])
    case("a fix check with a pass and a defect", 1, [stop("the fix check found a defect: the PR stops for the coordinator")],
         three + [c(fx % H + "\nFix check: pass\nFix check: defect: one more" + reach)])
    case("a fix check whose verdict sits in a fence", 1, [stop("the fix check found a defect: the PR stops for the coordinator")],
         three + [c(fx % H + "\n```\nFix check: pass\n```")])
    case("a pass with words after it is a pass", 0, ["rounds ok: rounds=3 cap=3 fix-check=1"],
         three + [c(fx % H + "\nFix check: pass — the new test is red on the base")])
    case("…a word that only starts with pass is not", 1, [stop("the fix check found a defect: the PR stops for the coordinator")],
         three + [c(fx % H + "\nFix check: passable")])
    case("a short-SHA round, then the same round re-posted in full, is one round", 0, ["rounds ok: rounds=3 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H[:7], 3) + why), c(rv % (H, 3) + why)])
    case("a short-SHA fix check, then the same in full, is one fix check", 0, ["rounds ok: rounds=3 cap=3 fix-check=1"],
         three + [c(fx % H[:7] + "\nFix check: pass"), c(fx % H + "\nFix check: pass")])
    case("…a short-SHA comment alone is still red, as before", 1, ["rounds ok: rounds=2 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H[:7], 3) + why)])
    case("a reason of spaces only is no reason", 1, [cap(3, noreason)],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: " + " " * 20)])
    case("the round-3 reason in Vietnamese, precomposed", 0, ["rounds ok: rounds=3 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nLỗi vòng 2: danh sách rỗng vẫn qua cổng; tầm với: người của repo, git push")])
    t = "2026-12-03T10:00:00Z"
    early, mid, late = c(rv % (H, 3) + why, t=t), c(rv % (o1, 1), t=t), c(rv % (o2, 2), t=t)     # ids in this order
    case("same posting time: the lower id is the earlier round, not the list order", 1, [cap(3, noreason)], [mid, late, early])
    rc, out = run(E, plain, [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (o3, 3))])
    say(rc == 1 and "First delete the comment of round 3 and post a new one with the line \"Round 2 defect: <what>; %s\" (an edited "
        "round comment is red)" % hint in out,
        "[R] round 3 with no reason and no review on the head: the hint says to post it again with the reason, not to edit it (%s)" % out.replace("\n", " | ")[:300])
    # the reach bar (rule before-ready item 9): a defect line opens round 3 or stops the PR only with its reach
    case("round 3 names a defect of round 2 with no reach", 1, [cap(3, noreach)],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list as green")],
         absent=("rounds ok",))
    case("…a reach of 14 visible characters is none", 1, [cap(3, noreach)],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list; reach: " + "x" * 14)])
    case("…a reach of 15 is one", 0, ["rounds ok: rounds=3 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list; reach: " + "x" * 15)])
    case("…zero-width characters are no reach", 1, [cap(3, noreach)],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list; reach: " + "\u200b" * 20)])
    case("…a reach on its own line is not the defect line's", 1, [cap(3, noreach)],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list as green\n" + reach[2:])])
    case("…a reach only inside a fence does not count", 1, [cap(3, noreason)],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\n```" + why + "\n```")])
    case("…an upper-case REACH counts", 0, ["rounds ok: rounds=3 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + why.replace("reach:", "REACH:"))])
    case("…a reach that quotes the label counts", 0, ["rounds ok: rounds=3 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list as green; reach: real "
                                                "data: comment 'reach: x' on an older pull request")])
    case("…a reach only inside an HTML comment on the defect line is none", 1, [cap(3, noreach)],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list as green <!--" + reach + " -->")])
    case("…the word outreach: is no reach marker", 1, [cap(3, noreach)],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list; outreach: the docs team, a wiki")])
    case("…reach: right after the label leaves no defect, whatever follows", 1, [cap(3, noreason)],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: reach: a person of the repo, git push")])
    case("…in Vietnamese with a bare defect", 1, [cap(3, noreach)],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nLỗi vòng 2: danh sách rỗng vẫn qua cổng")])
    nr = three + [c(fx % H + "\nFix check: defect: the empty list still passes")]
    case("a fix check naming a defect with no reach stops nothing", 1, [missing(bare)], nr, absent=("round-stop", "rounds ok"))
    case("…in Vietnamese", 1, [missing(bare)], three + [c(fx % H + "\nKiểm sửa: còn lỗi: danh sách rỗng vẫn qua")])
    case("…beside a pass", 1, [missing(bare)], three + [c(fx % H + "\nFix check: pass\nFix check: defect: one more case to cover")])
    case("…the review part still holds the fix check as its comment", 1,
         ["review ok: https://example.invalid/c/%d pins the head %s" % (N[0] + 1, H)], three + [c(fx % H + "\nFix check: defect: x")])
    case("…a fix check whose reach quotes the label stops the PR", 1, [stop("the fix check found a defect: the PR stops for the coordinator")],
         three + [c(fx % H + "\nFix check: defect: the empty list still passes; reach: real data: comment 'reach: x' on an older pull request")])
    case("…but a reached defect beside a bare one stops the PR", 1, [stop("the fix check found a defect: the PR stops for the coordinator")],
         three + [c(fx % H + "\nFix check: defect: one more case to cover\nFix check: defect: the empty list passes" + reach)])
    case("…and a line that is neither pass nor defect stops it", 1, [stop("the fix check found a defect: the PR stops for the coordinator")],
         three + [c(fx % H + "\nFix check: defect: one more case\nFix check: passable")])
    case("round 3 and its fix check both with no reach: round-cap first", 1, [cap(3, noreach)],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list as green"),
          c(fx % H + "\nFix check: defect: the empty list still passes")], absent=("reach-missing",))
    case("a pass with hardening notes after it is a pass", 0, ["rounds ok: rounds=3 cap=3 fix-check=1"],
         three + [c(fx % H + "\nFix check: pass\nHardening: a FIFO named dify.json hangs the check; would be real if: an actor "
                  "of the spec could make a FIFO under agents_root")])
    case("the coordinator's hardening decision: a new fix check posted as a pass, never edited", 0, ["rounds ok: rounds=3 cap=3 fix-check=1"],
         three + [c(fx % H + "\nFix check: pass\nReach decision: hardening: the agent's guard gives no tool that makes a symlink"
                  "\nHardening: a cases file symlinked into thu/ is read")])
    case("…the decision line beside a reached defect is not read: round-stop", 1,
         [stop("the fix check found a defect: the PR stops for the coordinator")],
         three + [c(fx % H + "\nFix check: defect: a symlinked cases file is read" + reach +
                  "\nReach decision: hardening: the agent's guard gives no tool that makes a symlink")])
    case("an outside commenter's reach is not counted", 1, [cap(3, noreach)],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list as green"),
          c(rv % (H, 3) + why, assoc="NONE", author="mallory")])
    # after round 1 or 2: the first fix check after the last round, when it passes, stands in for a review of the head; nothing stops
    fx1, fx2 = "SHA: %s — fix check of round 1", "SHA: %s — fix check of round 2"
    nxt = lambda n: "is not a first fix check after round %d with no fix check failing: round %d reviews the fix" % (n, n + 1)  # noqa: E731
    one = [c(rv % (o1, 1))]
    fc = c(fx1 % H + "\nFix check: pass")
    case("a passing fix check after round 1 on the head: green, its comment the review", 0,
         ["review ok: %s pins the head %s" % (fc["url"], H), "rounds ok: rounds=1 cap=3 fix-check=1"], one + [fc])
    case("…after round 2", 0, ["rounds ok: rounds=2 cap=3 fix-check=1"], [c(rv % (o1, 1)), c(rv % (o2, 2)), c(fx2 % H + "\nFix check: pass")])
    case("…carried over a pure merge of the base", 0, ["rounds ok: rounds=1 cap=3 fix-check=1"],
         [c(rv % (o1, 1)), c(fx1 % OLD + "\nFix check: pass")], carry={OLD: ("p" * 40, "")})
    one = [c(rv % (o1, 1))]
    fc = c(fx1 % H + "\nFix check: defect: the empty list still passes" + reach)
    case("a fix check after round 1 that finds a defect: no evidence, no stop, round 2 next", 1,
         ["fix check ignored: %s %s" % (fc["url"], nxt(1)), "rounds ok: rounds=1 cap=3"], one + [fc], absent=("round-stop", "fix-check=1"))
    two = [c(rv % (o1, 1)), c(rv % (o2, 2))]
    fc = c(fx2 % H + "\nFix check: defect: the empty list still passes" + reach)
    rc, out = run(E, plain, two + [fc])
    say(rc == 1 and "fix check ignored: %s %s" % (fc["url"], nxt(2)) in out.split("\n") and "round-stop" not in out
        and "naming the defect of round 2 it re-checks (or the one its fix check found)." in out and "Or, when" not in out,
        "[R] a fix check after round 2 that finds a defect: round 3 next, its Round 2 defect line names that defect (%s)"
        % out.replace("\n", " | ")[:300])
    one = [c(rv % (o1, 1))]
    bad, good = c(fx1 % o2 + "\nFix check: defect: the empty list still passes" + reach), c(fx1 % H + "\nFix check: pass")
    case("a defect fix check, a fix, a passing second one: only the first counts, round 2 next", 1,
         ["fix check ignored: %s %s" % (bad["url"], nxt(1)), "fix check ignored: %s %s" % (good["url"], nxt(1))], one + [bad, good],
         absent=("fix-check=1", "round-stop"))
    one = [c(rv % (o1, 1))]
    good, bad = c(fx1 % H + "\nFix check: pass"), c(fx1 % H + "\nFix check: defect: the empty list still passes" + reach)
    case("a passing fix check, then one on the same head that finds a defect: no evidence, round 2 next", 1,
         ["fix check ignored: %s %s" % (good["url"], nxt(1)), "fix check ignored: %s %s" % (bad["url"], nxt(1)), "rounds ok: rounds=1 cap=3"],
         one + [good, bad], absent=("fix-check=1", "review ok", "round-stop"))
    one = [c(rv % (o1, 1))]
    x = c(fx1 % H + "\nFix check: pass", u="2026-12-11T01:03:00Z")
    case("a counted fix check after round 1, edited: red, naming it", 1,
         ["✗ edited: %s (created %s, updated 2026-12-11T01:03:00Z): a round or fix-check comment is never edited; delete it and post a "
          "new one (deleting one to hide a defect breaks rule before-ready item 9)" % (x["url"], x["created_at"]),
          "rounds ok: rounds=1 cap=3 fix-check=1"], one + [x])
    one = [c(rv % (o1, 1))]
    first, second = c(fx1 % o2 + "\nFix check: pass"), c(fx1 % H + "\nFix check: pass")
    rc, out = run(E, plain, one + [first, second])
    say(rc == 1 and "fix check ignored: %s %s" % (second["url"], nxt(1)) in out.split("\n") and "pins %s" % o2 in out
        and "Review the head again and post its round comment." in out and "Or, when" not in out and "round-stop" not in out,
        "[R] a commit after a passing fix check: one fix check per round, the review is red, round 2 next (%s)"
        % out.replace("\n", " | ")[:300])
    one = [c(rv % (o1, 1))]
    fc = c(fx1 % o1 + "\nFix check: pass")
    case("a round posted after a fix check: the fix check comes before it", 0,
         ["fix check ignored: %s comes before round 2" % fc["url"], "rounds ok: rounds=2 cap=3"], one + [fc, c(rv % (H, 2))],
         absent=("fix-check=1",))
    fc = c(fx1 % H + "\nFix check: pass")
    case("a fix check with no round: no evidence, it never replaces round 1", 1,
         ["fix check ignored: %s comes before round 1" % fc["url"], "rounds ok: rounds=0 cap=3"], [fc], absent=("review ok",))
    case("a first line with both review and fix check is a round", 1, [cap(4, no4)],
         three + [c("SHA: %s — review round 4, fix check" % H + why + "\nFix check: pass")])
    case("a fix check pinned to an older head, then a commit: the review is red, the cap is spent", 1,
         ["rounds ok: rounds=3 cap=3 fix-check=1"], three + [c(fx % o1 + "\nFix check: pass")])
    rc, out = run(E, plain, three + [c(fx % o1 + "\nFix check: pass")])
    say(rc == 1 and "the PR stops for the coordinator" in out and "The cap is spent" in out,
        "[R] …and its review line says the cap is spent (%s)" % out.replace("\n", " | ")[:300])
    rc, out = run(E, plain, [c(rv % (o1, 1)), c(rv % (o2, 2))])
    want = ("Post round 3 on the head: first line \"SHA: %s — review round 3 (<model>)\" and a line \"Round 2 defect: <what>; %s\" "
            "naming the defect of round 2 it re-checks (or the one its fix check found). Or, when the head only fixes what round 2 "
            "found, one fix check: first line \"SHA: %s — fix check of round 2\"." % (H, hint, H))
    say(rc == 1 and want in out, "[R] a head with no review after round 2 says what to post next: round 3 with its reason (%s)"
        % out.replace("\n", " | ")[:300])
    rc, out = run(E, plain, three)
    want = ("Post one fix check on the head, not a round: first line \"SHA: %s — fix check of round 3\", then \"Fix check: pass\" or "
            "\"Fix check: defect: <what>; %s\"" % (H, hint))
    say(rc == 1 and want in out, "[R] a head with no review after round 3 says to post one fix check (%s)" % out.replace("\n", " | ")[:300])
    rc, out = run(E, plain, [c(rv % (o1, 1))])
    say(rc == 1 and "Review the head again and post its round comment. Or, when the head only fixes what round 1 found, one fix check: "
        "first line \"SHA: %s — fix check of round 1\"." % H in out,
        "[R] a head with no review after round 1 asks for round 2 or one fix check (%s)" % out.replace("\n", " | ")[:300])

    # a round or fix-check comment edited after it was posted (GitHub's updated_at differs from its created_at) is red
    later = "2026-12-11T01:03:00Z"
    ed = lambda x: ("✗ edited: %s (created %s, updated %s): a round or fix-check comment is never edited; delete it and post a new one "   # noqa: E731
                    "(deleting one to hide a defect breaks rule before-ready item 9)" % (x["url"], x["created_at"], later))
    x = c(fx % H + "\nFix check: pass", u=later)
    case("a defect fix check edited into a pass: red, naming it", 1, [ed(x), "rounds ok: rounds=3 cap=3 fix-check=1"], three + [x])
    x = c(rv % (o3, 3) + why, u=later)
    case("an edited round 3, the fix check on the head a pass: red", 1, [ed(x)],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), x, c(fx % H + "\nFix check: pass")])
    x = c(rv % (o1, 1), u=later)
    case("an edited round 1, a review counted for the cap: red", 1, [ed(x), "rounds ok: rounds=2 cap=3"], [x, c(rv % (H, 2))])
    x = c(fx % o1 + "\nFix check: pass", u=later)
    case("an edited fix check before round 3, ignored as evidence, is still red", 1, [ed(x)],
         [c(rv % (o1, 1)), x, c(rv % (H, 2))])
    case("updated_at equal to created_at is no edit: as today", 0, ["rounds ok: rounds=3 cap=3 fix-check=1"],
         [c(rv % (o1, 1), u="same"), c(rv % (o2, 2), u="same"), c(rv % (o3, 3) + why, u="same"),
          c(fx % H + "\nFix check: pass", u="same")], absent=("edited",))
    case("an edited comment that is no round (no SHA pin) is not judged", 0, ["rounds ok: rounds=1 cap=3"],
         [c("Thanks, looks good", u=later), c(rv % (H, 1))], absent=("edited",))
    case("…nor an outsider's edited round, which is not counted", 0, ["rounds ok: rounds=1 cap=3"],
         [c(rv % (o1, 1), assoc="NONE", author="mallory", u=later), c(rv % (H, 1))], absent=("✗ edited",))
    case("…nor a short-SHA round, which counts for nothing", 0, ["rounds ok: rounds=1 cap=3"],
         [c(rv % (H[:7], 1), u=later), c(rv % (H, 1))], absent=("✗ edited",))

    # the fixed round-3 defect stays a round-stop, named so the owner may merge it through kit:owner-merge
    dfx = "\nFix check: defect: the empty list still passes the gate" + reach
    bad, good = c(fx % o1 + dfx), c(fx % H + "\nFix check: pass")
    fixed = ("a fixed round-3 defect: the fix check %s found one at %s, the fix check %s passes the fix commit: the PR stops; the owner "
             "may merge it through kit:owner-merge" % (bad["url"], o1, good["url"]))
    case("a defect fix check, a fix commit, a passing fix check of it: round-stop naming the lane", 1, [stop(fixed)], three + [bad, good],
         absent=("rounds ok", "a second fix check"))
    lane, why_not = E.fixed_round3({"head": H, "comments": three + [bad, good]}, plain)
    say(why_not is None and lane == {"defect": bad["url"], "what": "the empty list still passes the gate", "at": o1, "fix": H,
                                     "passed": good["url"]},
        "[R] …fixed_round3 names the defect, its words, the fix commit and the passing fix check (%r %r)" % (lane, why_not))
    second = stop("a second fix check: the PR stops for the coordinator")
    for label, chain, why_want in [
            ("the passing fix check pins another commit than the head, not carried", [c(fx % o1 + dfx), c(fx % o3 + "\nFix check: pass")],
             "the passing fix check https://example.invalid/c/%d pins %s, not the head %s, and no carry-over was read" % (N[0], o3, H)),
            ("the defect and the pass on the same commit", [c(fx % H + dfx), c(fx % H + "\nFix check: pass")],
             "the passing fix check pins the same commit %s as the defect: no fix commit" % H),
            ("the second fix check finds a defect too", [c(fx % o1 + dfx), c(fx % H + dfx)],
             "the second fix check https://example.invalid/c/%d is not a pass" % N[0]),
            ("a pass, then a defect", [c(fx % o1 + "\nFix check: pass"), c(fx % H + dfx)],
             "the first fix check https://example.invalid/c/%d names no reached defect" % (N[0] - 1)),
            ("a defect with no reach first", [c(fx % o1 + "\nFix check: defect: the empty list still passes"), c(fx % H + "\nFix check: pass")],
             "the first fix check https://example.invalid/c/%d names no reached defect" % (N[0] - 1)),
            ("three fix checks", [c(fx % o1 + dfx), c(fx % o2 + "\nFix check: pass"), c(fx % H + "\nFix check: pass")],
             "3 fix check(s) after round 3, not a defect then a pass"),
            ("the fixed chain with the defect fix check edited", [c(fx % o1 + dfx, u=later), c(fx % H + "\nFix check: pass")],
             "an edited round or fix-check comment: https://example.invalid/c/%d" % (N[0] - 1))]:
        ch = three + chain
        rc, out = run(E, plain, ch, carry={o2: ("p" * 40, "")})
        lane, why_not = E.fixed_round3({"head": H, "comments": ch}, plain)
        say(rc == 1 and second in out.split("\n") and "fixed round-3" not in out and lane is None and why_not == why_want,
            "[R] %s: the plain round-stop, no lane (%s) (%s)" % (label, why_not, out.replace("\n", " | ")[:200]))
    # a head that adds only clean merges of the base since the passing fix check (carried) keeps the lane; one that does not, loses it
    ch = three + [bad, c(fx % o2 + "\nFix check: pass")]
    rc, out = run(E, plain, ch, carry={o2: ("p" * 40, "")})
    say(rc == 1 and "(a fixed round-3 defect: the fix check %s found one at %s, the fix check %s passes the fix commit: the PR stops; "
        "the owner may merge it through kit:owner-merge)" % (bad["url"], o1, ch[-1]["url"]) in out and "a second fix check" not in out,
        "[R] the passing fix check carried to the head (only merges of the base since): round-stop naming the lane (%s)"
        % out.replace("\n", " | ")[:300])
    lane, why_not = E.fixed_round3({"head": H, "comments": ch, "carry": lambda s: ("p" * 40, "") if s == o2 else (None, "no")}, plain)
    say(why_not is None and lane and lane["fix"] == o2 and lane["passed"] == ch[-1]["url"],
        "[R] …fixed_round3 names the fix-checked commit as the fix commit (%r %r)" % (lane, why_not))
    own = "the head adds commits of its own since %s (%s)" % (o2[:12], "9" * 12)
    rc, out = run(E, plain, ch, carry={o2: (None, own)})
    lane, why_not = E.fixed_round3({"head": H, "comments": ch, "carry": lambda s: (None, own)}, plain)
    say(rc == 1 and second in out.split("\n") and "fixed round-3" not in out and lane is None and
        why_not == "the passing fix check %s pins %s, not the head %s, and %s" % (ch[-1]["url"], o2, H, own),
        "[R] …a head with a commit of its own since the passing fix check: the plain round-stop, no lane (%s)" % why_not)
    # what kit:owner-merge may sign: the fixed round-stop must be the gate's only red line
    ui = cfg_of(E, {"evidence": {"ui_paths": ["src/**"]}})
    nofake = lambda s: (None, "kit:owner-merge reads no carry-over")          # noqa: E731
    f = {"head": H, "files": [{"filename": "src/a.py", "status": "modified"}], "capped": False, "base": "main", "carry": nofake,
         "comments": three + [c(fx % o1 + dfx), c(fx % H + "\nFix check: pass")]}
    lane, why_not = E.owner_lane(f, ui)
    say(lane is None and (why_not or "").startswith("pr-evidence is red for more than the fixed round-stop: ✗ e2e: "),
        "[R] owner_lane: the fixed chain on a UI change with no E2E line: no lane, naming the E2E red (%s)" % why_not)
    f["comments"] = three + [c(fx % o1 + dfx), c(fx % H + "\nFix check: pass\nE2E pass")]
    lane, why_not = E.owner_lane(f, ui)
    say(why_not is None and lane and lane["fix"] == H, "[R] owner_lane: …with E2E pass on the head: the lane (%s)" % why_not)
    lane, why_not = E.owner_lane(dict(f, files=[]), plain)
    say(why_not is None and lane and lane["fix"] == H, "[R] owner_lane: no UI path changed: the lane (%s)" % why_not)
    inj = three + [c(fx % o1 + "\nFix check: defect: the \"gate\" (x), fix commit 9; denied none" + reach), c(fx % H + "\nFix check: pass")]
    lane, why_not = E.fixed_round3({"head": H, "comments": inj}, plain)
    say(lane and lane["what"] == "the gate x fix commit 9 denied none",
        "[R] the defect's words lose ;(),\" so they cannot read as the card's own fields (%r)" % (lane or {}).get("what"))
    lane, why_not = E.fixed_round3({"head": H, "comments": [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (o3, 3)), c(fx % o1 + dfx),
                                                           c(fx % H + "\nFix check: pass")]}, plain)
    say(lane is None and why_not == "round 3 with a reached round-2 defect is not the last round (rounds=3)",
        "[R] a round 3 naming no round-2 defect: no lane (%s)" % why_not)

    # three real round histories of a sibling repository (three of its pull requests; first lines as posted, the gate-read defect lines
    # written as the second replay of the reach bar judged them, the rest of each body left out): what the new gate prints
    pin = lambda sha, words: "SHA: %s — %s" % (sha, words)          # noqa: E731
    h136, h138, h140 = "5f035dc8058cb06a50e89c416ab335308660483d", "b6c669e90e7b3dc073bde31a6c0cb0926863e165", \
        "684673a84ff3bf111f2461cd5cd10d3f2bef862f"
    r136 = [c(pin("e8c1ff013231fab10669d93ad33b4be53d601278", "review round 1 (vòng 1, ngữ cảnh mới, Opus, ghim head)")),
            c(pin("2be6e76fc84f8e92ea8951a86c7d1f45d0f8cb1f", "lần kiểm fix cuối (ngữ cảnh mới, ghim head), KHÔNG phải vòng review mới")),
            c(pin("2be6e76fc84f8e92ea8951a86c7d1f45d0f8cb1f", "review round 2 (vòng 2, ngữ cảnh mới, Opus, ghim head)")),
            c(pin("fc715c724a9459e643f121ea4a02486e14789be5", "review round 3 (vòng 3, ngữ cảnh mới, Opus, ghim head)") +
              "\n\nRound 2 defect: an Action spec pointing at thu/secrets.json shaped as OpenAPI printed its paths and operationIds"
              "\nHardening: would be real if: the agent aims an Action spec at thu/secrets.json and gives that file a `paths` key"),
            c(pin(h136, "fix check of round 3 (ngữ cảnh mới, Opus, ghim head)") +
              "\n\nFix check: defect: a cases file symlinked into `<app>/thu/` is still parsed and its keys and values printed"
              "\nHardening: would be real if: an actor symlinks a cases file into thu/; the agent has no symlink tool")]
    rc, lines = E.decide({"head": h136, "files": [], "capped": False, "base": "main", "comments": r136,
                          "carry": lambda s: (None, "differ")}, plain)
    say(rc == 1 and ("✗ round-cap: rounds=3 cap=3 head=%s (%s)" % (h136, noreach)) in lines and not any("round-stop" in x for x in lines),
        "[R] history 136: round 3 had no reached defect of round 2, so the cap line, not the round-stop that opened a follow-up PR (%s)"
        % " | ".join(lines)[:300])
    r138 = [c(pin("dca34496852d3a7609d6cc7f56f2100ce8a60229", "review round 1 (vòng 1, ngữ cảnh mới, Opus, ghim head)")),
            c(pin("303bcf5830a3436c90aaa44aab5f6059af49b98f", "review round 2 (vòng 2, ngữ cảnh mới, Opus, ghim head)")),
            c(pin(h138, "review round 3 (vòng 3, vòng cuối, ngữ cảnh mới, Opus, ghim head)") +
              "\n\nRound 2 defect: a file linked into the thu/ of another app whose project folder is linked out of agents_root was "
              "opened and its values printed\nHardening: would be real if: a person links a file into another app's thu/")]
    rc, lines = E.decide({"head": h138, "files": [], "capped": False, "base": "main", "comments": r138,
                          "carry": lambda s: (None, "differ")}, plain)
    say(rc == 1 and ("✗ round-cap: rounds=3 cap=3 head=%s (%s)" % (h138, noreach)) in lines,
        "[R] history 138: round 3 had no reached defect of round 2: the cap line (%s)" % " | ".join(lines)[:300])
    vong = cfg_of(E, {"commits": {"round_pattern": r"\b(?:round|vong)\s*(\d+)\b"}})       # that repository writes the round in Vietnamese
    r140 = [c(pin("9ac5e71b203ccdd926e5d624892df1451159cb49", "review vòng 1 (ngữ cảnh mới, vai kẻ tấn công)")),
            c(pin("50f06bf4dc792ae7d9661d7fa21a717807ffb84d", "review vòng 2 (ngữ cảnh mới, vai kẻ tấn công)")),
            c(pin(h140, "review vòng 3 (vòng cuối, ngữ cảnh mới, vai kẻ tấn công)") +
              "\n\nRound 2 defect: tên trần `kit` khớp dòng `- kit:deploy:` nên cỡ [ĐO] sai; reach: user, an own skill named like "
              "an installed plugin (`kit` beside `kit:deploy`), Claude Code listing in the transcript"
              "\nDefect (low, reached, a known limit): the legend counts files, not sessions; reach: user, command line, a session "
              "file plus its subagent file, legend")]
    rc, lines = E.decide({"head": h140, "files": [], "capped": False, "base": "main", "comments": r140,
                          "carry": lambda s: (None, "differ")}, vong)
    say(rc == 0 and "rounds ok: rounds=3 cap=3" in lines,
        "[R] history 140: round 3 names a reached defect of round 2: within the cap, green (%s)" % " | ".join(lines)[:300])
    r140[-1] = c(r140[-1]["body"].split("; reach:")[0])          # the same round 3 as posted, with no reach: not a break
    rc, lines = E.decide({"head": h140, "files": [], "capped": False, "base": "main", "comments": r140,
                          "carry": lambda s: (None, "differ")}, vong)
    say(rc == 1 and ("✗ round-cap: rounds=3 cap=3 head=%s (%s)" % (h140, noreach)) in lines,
        "[R] …the same round 3 with no reach: the cap line (%s)" % " | ".join(lines)[:300])

    # real git: a fix commit after round 2 that fixes only what round 2 found still needs round 3 (a fix check there is ignored)
    r = os.path.join(scratch, "rounds")
    os.makedirs(r)
    git(r, "init", "-q", "-b", "main")
    commit(r, "README", "base\n", "base")
    git(r, "checkout", "-q", "-b", "pr")
    r1 = commit(r, "src/a.py", "def ok(xs):\n    return all(xs)\n", "feat: the check")
    r2 = commit(r, "src/a.py", "def ok(xs):\n    return bool(xs) and all(xs)\n", "fix: round 1 defect")
    fixed = commit(r, "tests/test_a.py", "assert not ok([])\n", "fix: round 2 defect, its test")
    facts = {"head": fixed, "files": [], "capped": False, "base": "main", "carry": E.carry_fn(r, "main", fixed),
             "comments": [c(rv % (r1, 1)), c(rv % (r2, 2))]}
    fcheck = c(fx % fixed + "\nFix check: pass")
    facts["comments"].append(fcheck)
    rc, lines = E.decide(facts, plain)
    say(rc == 0 and "rounds ok: rounds=2 cap=3 fix-check=1" in lines and "review ok: %s pins the head %s" % (fcheck["url"], fixed) in lines,
        "[R] real git: the fix of round 2 with a passing fix check on its head is green (%s)" % " | ".join(lines)[:300])
    facts["comments"].append(c(rv % (fixed, 3) + why))
    rc, lines = E.decide(facts, plain)
    say(rc == 0 and "rounds ok: rounds=3 cap=3" in lines and "fix check ignored: %s comes before round 3" % fcheck["url"] in lines,
        "[R] real git: …round 3 with its reason posted after it is green, the fix check before it ignored (%s)" % " | ".join(lines)[:300])


# the pair a gatekeeper App's promotion PR changes: kustomize images[].digest, 4-space indent (public image digests)
D_OLD = "sha256:dca30c0eaf8f0ba4f76b5c5e67c5ce55274c9118e6a07cf72d65c4c1fdea671f"
D_NEW = "sha256:b37c8dd5fc3b4d5d53fd996448d618755e010abd8d49409cae8ce55b5334051c"
DEV = "clusters/x/products/p/dev/kustomization.yaml"


def patch(old, new, context=True):
    """A GitHub file patch that changes the line `old` into `new` (either None: that side has no line)."""
    body = ["@@ -10,3 +10,3 @@ images:"] + (["   - name: ghcr.io/acme/p"] if context else [])
    body += (["-" + old] if old is not None else []) + (["+" + new] if new is not None else [])
    return "\n".join(body + (["     newName: ghcr.io/acme/p"] if context else []))


def bump(path=DEV, old="    digest: " + D_OLD, new="    digest: " + D_NEW, status="modified", **kw):
    return dict({"filename": path, "status": status, "patch": patch(old, new)}, **kw)


def exempt_facts(files, author="acme-gate[bot]", author_type="Bot", author_app=None, comments=(), capped=False):
    return {"head": H, "files": list(files), "capped": capped, "comments": list(comments), "base": "main", "base_moved": None,
            "carry": lambda s: (None, "not carried"), "author": author, "author_type": author_type, "author_app": author_app}


def fam_exempt(plugin, scratch):
    """evidence.exempt: who, which paths, what one image line is; today's behaviour when it is unset, empty or a condition fails."""
    E = gate(plugin)
    ex = {"app": "acme-gate", "paths": ["clusters/*/products/*/dev/kustomization.yaml",
                                        "clusters/*/products/*/uat/kustomization.yaml"]}
    on = cfg_of(E, {"evidence": {"exempt": ex}})
    uat = DEV.replace("/dev/", "/uat/")

    def case(label, want_rc, needle, cfg, facts, absent=None):
        rc, lines = E.decide(facts, cfg)
        out = "\n".join(lines)
        say(rc == want_rc and needle in out and (absent is None or absent not in out),
            "[X] %s: rc %d, says %r (%s)" % (label, want_rc, needle, out.replace("\n", " | ")[:240]))

    case("the App's one-line digest bump under a named path", 0,
         "exempt: opened by acme-gate[bot]; 1 file(s) under evidence.exempt.paths, each one changed image line (digest)", on,
         exempt_facts([bump()]))
    case("…dev and uat in one PR", 0, "2 file(s)", on, exempt_facts([bump(), bump(uat)]))
    case("…a newTag bump", 0, "(newTag)", on, exempt_facts([bump(old="    newTag: 1.4.2", new="    newTag: 1.4.3")]))
    case("…a quoted newTag in a list item", 0, "(newTag)", on,
         exempt_facts([bump(old="  - newTag: \"1.4.2\"", new="  - newTag: \"1.4.3\"")]))
    case("…an image reference, same image, a new tag and digest", 0, "(image)", on,
         exempt_facts([bump(old="        image: ghcr.io/acme/p:1.4.2", new="        image: ghcr.io/acme/p:1.4.3@" + D_NEW)]))
    case("…a registry with a port", 0, "(image)", on,
         exempt_facts([bump(old="  image: localhost:5000/p:v1", new="  image: localhost:5000/p:v2")]))
    case("…the bot login in another case", 0, "exempt: ", on, exempt_facts([bump()], author="Acme-Gate[bot]"))
    case("…GitHub records the same App on the PR", 0, "exempt: ", on, exempt_facts([bump()], author_app="acme-gate"))
    # unset or empty: today's output exactly
    for label, data in (("unset", {}), ("null", {"exempt": None}), ("{}", {"exempt": {}}),
                        ("no app", {"exempt": {"paths": ex["paths"]}}), ("empty paths", {"exempt": {"app": "acme-gate", "paths": []}})):
        cfg = cfg_of(E, {"evidence": data})
        rc, lines = E.decide(exempt_facts([bump()]), cfg)
        rc0, lines0 = E.decide(exempt_facts([bump()]), cfg_of(E, {}))
        say(rc == 1 and lines == lines0 and not any("exempt" in ln for ln in lines),
            "[X] evidence.exempt %s: today's verdict and lines, no exempt line (%s)" % (label, " | ".join(lines)[:160]))
    nx = "not exempt: "
    case("another author", 1, nx + "the PR's author is alice (User), not the Bot acme-gate[bot]", on,
         exempt_facts([bump()], author="alice", author_type="User"))
    case("a user account whose login reads <slug>[bot]", 1, nx + "the PR's author is acme-gate[bot] (User)", on,
         exempt_facts([bump()], author_type="User"))
    case("another App's bot", 1, nx + "the PR's author is other-gate[bot] (Bot)", on, exempt_facts([bump()], author="other-gate[bot]"))
    case("the bot, but GitHub records another App on the PR", 1, nx + "the PR was opened through the App other-gate, not acme-gate", on,
         exempt_facts([bump()], author_app="other-gate"))
    case("a path outside the patterns", 1, nx + "clusters/x/products/p/prod/kustomization.yaml is outside evidence.exempt.paths", on,
         exempt_facts([bump(), bump(DEV.replace("/dev/", "/prod/"))]))
    case("two changed lines", 1, nx + DEV + ": removes 2 line(s) and adds 2", on,
         exempt_facts([dict(bump(), patch=patch("    digest: " + D_OLD, "    digest: " + D_NEW) + "\n-    newTag: a\n+    newTag: b")]))
    case("the added line elsewhere in the hunk (another image's newTag)", 1, nx + DEV + ": the added line does not replace the removed one",
         on, exempt_facts([dict(bump(), patch="@@ -1,6 +1,6 @@\n images:\n - name: ghcr.io/acme/api\n-  newTag: 1.4.2\n"
                                            " - name: ghcr.io/acme/worker\n+  newTag: 9.9.9\n   newName: ghcr.io/acme/worker")]))
    case("the two lines in two hunks", 1, "does not replace the removed one in place", on,
         exempt_facts([dict(bump(), patch="@@ -3,1 +3,0 @@\n-  newTag: v1\n@@ -40,0 +40,1 @@\n+  newTag: v2")]))
    case("…a 'no newline at end of file' mark between them still counts as in place", 0, "exempt: ", on,
         exempt_facts([dict(bump(), patch="@@ -3,1 +3,1 @@\n-  newTag: v1\n\\ No newline at end of file\n+  newTag: v2\n"
                                            "\\ No newline at end of file")]))
    case("a bare null tag (YAML reads no tag)", 1, "the newTag value is not a new newTag", on,
         exempt_facts([bump(old="    newTag: 1.4.2", new="    newTag: null")]))
    case("…a bare ~", 1, "the newTag value is not a new newTag", on, exempt_facts([bump(old="    newTag: 1.4.2", new="    newTag: ~")]))
    case("…a quoted \"null\" is a string tag", 0, "(newTag)", on,
         exempt_facts([bump(old="    newTag: \"1.4.2\"", new="    newTag: \"null\"")]))
    case("an added line alone", 1, "removes 0 line(s) and adds 1", on, exempt_facts([bump(old=None, new="    newTag: 1.4.3")]))
    case("a non-image line", 1, nx + DEV + ": the changed line is not the same newTag, digest or image key", on,
         exempt_facts([bump(old="    replicas: 1", new="    replicas: 9")]))
    case("newName (another image, not a version)", 1, "not the same newTag, digest or image key", on,
         exempt_facts([bump(old="    newName: ghcr.io/acme/p", new="    newName: evil.example/p")]))
    case("the key changes between the lines", 1, "not the same newTag, digest or image key", on,
         exempt_facts([bump(old="    newTag: 1.4.2", new="    digest: " + D_NEW)]))
    case("the indent changes", 1, "not the same newTag, digest or image key", on,
         exempt_facts([bump(new="  digest: " + D_NEW)]))
    case("a comment after the value", 1, "not the same newTag, digest or image key", on,
         exempt_facts([bump(new="    digest: " + D_NEW + "  # pinned")]))
    case("quotes that do not pair", 1, "not the same newTag, digest or image key", on,
         exempt_facts([bump(new="    newTag: \"1.4.3'", old="    newTag: \"1.4.2'")]))
    case("a digest in upper case", 1, "the digest value is not a new digest", on, exempt_facts([bump(new="    digest: " + D_NEW.upper().replace("SHA256", "sha256"))]))
    case("a short digest", 1, "the digest value is not a new digest", on, exempt_facts([bump(new="    digest: " + D_NEW[:-1])]))
    case("the same digest", 1, "the digest value is not a new digest", on, exempt_facts([bump(new="    digest: " + D_OLD)]))
    case("a tag with a slash", 1, "the newTag value is not a new newTag", on,
         exempt_facts([bump(old="    newTag: 1.4.2", new="    newTag: a/b")]))
    case("a tag over 128 characters", 1, "the newTag value is not a new newTag", on,
         exempt_facts([bump(old="    newTag: 1.4.2", new="    newTag: " + "a" * 129)]))
    case("an image line that names another registry", 1, "names another image", on,
         exempt_facts([bump(old="  image: ghcr.io/acme/p:1", new="  image: evil.example/acme/p:1")]))
    case("an image line that drops its tag", 1, "names another image or no tag or digest", on,
         exempt_facts([bump(old="  image: ghcr.io/acme/p:1", new="  image: ghcr.io/acme/p")]))
    case("an added file", 1, nx + DEV + " is added", on, exempt_facts([bump(status="added")]))
    case("a removed file", 1, " is removed", on, exempt_facts([bump(status="removed")]))
    case("a rename into a named path", 1, " is renamed", on,
         exempt_facts([bump(status="renamed", previous_filename="apps/p/kustomization.yaml")]))
    case("a file with no patch", 1, "no patch (binary or too large)", on, exempt_facts([dict(bump(), patch=None)]))
    case("a file list at the API cap", 1, nx + "the PR's file list is cut", on, exempt_facts([bump()], capped=True))
    case("no file", 1, nx + "the PR's file list is empty", on, exempt_facts([]))
    case("…a failed condition keeps today's checks", 1, "no AI-review comment pins the head", on,
         exempt_facts([bump()], author="alice", author_type="User"))
    case("…and evidence still passes it", 0, "review ok", on,
         exempt_facts([bump(old="    replicas: 1", new="    replicas: 9")],
                      comments=[c("SHA: %s — review round 1 (fresh-context Opus)" % H)]))
    case("the base moved: red before any exemption", 1, "✗ base:", on, dict(exempt_facts([bump()]), base_moved="the base is now dev"),
         absent="exempt: opened")


def git(cwd, *a):
    return subprocess.run(["git", "-C", cwd] + list(a), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
                          env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                                   GIT_COMMITTER_EMAIL="t@t")).stdout.decode().strip()


def commit(cwd, path, text, msg):
    os.makedirs(os.path.dirname(os.path.join(cwd, path)) or cwd, exist_ok=True)
    with open(os.path.join(cwd, path), "w") as f:
        f.write(text)
    git(cwd, "add", path)
    git(cwd, "commit", "-q", "-m", msg)
    return git(cwd, "rev-parse", "HEAD")


def fam_carry(plugin, scratch):
    E = gate(plugin)
    r = os.path.join(scratch, "carry")
    os.makedirs(r)
    git(r, "init", "-q", "-b", "main")
    commit(r, "README", "base\n", "base")
    git(r, "checkout", "-q", "-b", "pr")
    ev = commit(r, "src/a.py", "if not ok:\n    deny()\nrun()\n", "the PR's change")
    git(r, "checkout", "-q", "main")
    commit(r, "docs/b.md", "main moved\n", "main moves")
    git(r, "checkout", "-q", "pr")
    git(r, "merge", "-q", "--no-edit", "main")
    merged = git(r, "rev-parse", "HEAD")
    pid, why = E.carry_fn(r, "main", merged)(ev)
    say(pid is not None, "[C] a pure merge of the base after the evidence carries it over (%s)" % (why or pid[:12]))
    ws = commit(r, "src/a.py", "if not ok:\n    deny()\n    run()\n", "a whitespace-only change that changes what runs")
    pid, why = E.carry_fn(r, "main", ws)(ev)
    say(pid is None, "[C] a whitespace-only PR-side change after the evidence does not carry (%s)" % why)
    git(r, "reset", "-q", "--hard", merged)
    git(r, "checkout", "-q", "main")
    commit(r, "docs/c.md", "main moves again\n", "main moves again")
    git(r, "checkout", "-q", "pr")
    git(r, "merge", "-q", "--no-ff", "--no-commit", "main")
    with open(os.path.join(r, "src/a.py"), "w") as f:
        f.write("if not ok:\n    deny()\n    run()\n")
    git(r, "add", "src/a.py")
    git(r, "commit", "-q", "--no-edit")
    evil = git(r, "rev-parse", "HEAD")
    pid, why = E.carry_fn(r, "main", evil)(ev)
    say(pid is None and ("differ" in why or "not a clean merge" in why),
        "[C] a merge that slips a whitespace change into the PR's file does not carry (%s)" % why)
    git(r, "reset", "-q", "--hard", merged)
    block = "".join("%d\n" % i for i in range(1, 7))
    commit(r, "lib/two.txt", "0\n" + block + "0\n" + block + "0\n", "two identical blocks")
    git(r, "checkout", "-q", "-b", "pr2", "main")
    git(r, "merge", "-q", "--no-edit", "pr")
    git(r, "checkout", "-q", "pr")
    moved_base = git(r, "rev-parse", "HEAD")
    first = "0\n1\n2\n3\nCHECK\n4\n5\n6\n0\n" + block + "0\n"
    ev2 = commit(r, "lib/two.txt", first, "the reviewed change in the first block")
    git(r, "checkout", "-q", "main")
    commit(r, "docs/d.md", "main moves a third time\n", "main moves a third time")
    git(r, "checkout", "-q", "pr")
    git(r, "merge", "-q", "--no-ff", "--no-commit", "main")
    with open(os.path.join(r, "lib/two.txt"), "w") as f:
        f.write("0\n" + block + "0\n1\n2\n3\nCHECK\n4\n5\n6\n0\n")
    git(r, "add", "lib/two.txt")
    git(r, "commit", "-q", "--no-edit")
    moved = git(r, "rev-parse", "HEAD")
    pid, why = E.carry_fn(r, "main", moved)(ev2)
    say(pid is None and "not a clean merge" in why,
        "[C] a merge that moves the reviewed change to an identical block elsewhere does not carry (%s)" % why)
    git(r, "reset", "-q", "--hard", merged)
    same = commit(r, "src/c.py", "x\n", "a commit of its own")
    git(r, "revert", "--no-edit", "HEAD")
    reverted = git(r, "rev-parse", "HEAD")
    pid, why = E.carry_fn(r, "main", reverted)(ev)
    say(pid is None and "commits of its own" in why, "[C] commits of the PR's own after the evidence, even ones that cancel out, do not carry (%s)" % why)
    git(r, "reset", "-q", "--hard", merged)
    git(r, "checkout", "-q", "-b", "other", "main")
    stranger = commit(r, "src/a.py", "if not ok:\n    deny()\nrun()\n", "the same change on another line of history")
    git(r, "checkout", "-q", "pr")
    pid, why = E.carry_fn(r, "main", merged)(stranger)
    say(pid is None and "not an ancestor" in why, "[C] evidence on a SHA that is not an ancestor of the head does not carry (%s)" % why)
    pid, why = E.carry_fn(r, "main", merged)("f" * 40)
    say(pid is None and "not an ancestor" in why, "[C] an evidenced SHA that is not in the repository does not carry, and says why")
    facts = {"head": merged, "files": [], "capped": False, "base": "main", "carry": E.carry_fn(r, "main", merged),
             "comments": [c("SHA: %s — review round 1 (fresh-context Opus)" % ev)]}
    rc, lines = E.decide(facts, cfg_of(E, {}))
    say(rc == 0 and any("carried from %s" % ev in ln for ln in lines), "[C] decide on real git: the review carries over the merge")
    facts["head"], facts["carry"] = ws, E.carry_fn(r, "main", ws)
    git(r, "checkout", "-q", "-B", "pr", ws)
    rc, lines = E.decide(facts, cfg_of(E, {}))
    say(rc == 1 and any("pins %s; the head is %s" % (ev, ws) in ln for ln in lines),
        "[C] decide on real git: a PR-side change after the review is red, naming both SHAs")


def evaluate(cond, gh, variables=None):
    text = str(cond).strip()
    ctx = {"github": gh, "vars": variables or {}}
    v = gh_expr.evaluate(text, ctx) if "${{" in text else gh_expr.expression(text, ctx)
    return gh_expr.truthy(v)


def fam_workflow(plugin, scratch):
    path = os.path.join(plugin, "gates", "workflows", "pr-evidence.yml")
    doc = yaml.safe_load(re.sub(r"@@([A-Z_]+)@@", r"marker-\1", open(path, encoding="utf-8").read()))
    jobs = doc.get("jobs") or {}
    ev, rr = jobs.get("evidence") or {}, jobs.get("rerun") or {}

    def pr(action, draft=False, changes=None):
        e = {"action": action, "pull_request": {"number": 7, "draft": draft}, "repository": {"private": True}}
        if changes:
            e["changes"] = changes
        return {"event_name": "pull_request", "event": e}

    def comment(assoc, body="SHA: %s — review round 1" % H, draft=False, is_pr=True):
        issue = {"number": 7, "draft": draft}
        if is_pr:
            issue["pull_request"] = {}
        return {"event_name": "issue_comment",
                "event": {"action": "created", "issue": issue, "comment": {"author_association": assoc, "body": body}}}

    say(evaluate(ev.get("if"), pr("synchronize")), "[W] evidence runs on a new commit of a ready PR")
    say(evaluate(ev.get("if"), pr("ready_for_review")), "[W] …and when the PR goes ready")
    say(not evaluate(ev.get("if"), pr("synchronize", draft=True)), "[W] …not on a draft")
    say(not evaluate(ev.get("if"), pr("edited", changes={"body": {"from": "x"}})), "[W] …not on a body edit (it reads comments)")
    say(evaluate(ev.get("if"), pr("edited", changes={"base": {"ref": {"from": "x"}}})), "[W] …but on a new base (the patch-id base)")
    say(not evaluate(ev.get("if"), comment("MEMBER")), "[W] …and never on a comment (the rerun job handles it)")
    say(evaluate(rr.get("if"), comment("MEMBER")), "[W] rerun: a member's comment on a ready PR")
    for assoc in ("NONE", "CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR", "FIRST_TIMER", "MANNEQUIN", None):
        say(not evaluate(rr.get("if"), comment(assoc)), "[W] rerun: a comment by %s re-runs nothing (the job does not start)" % assoc)
    say(not evaluate(rr.get("if"), comment("MEMBER", draft=True)), "[W] rerun: not on a draft")
    say(not evaluate(rr.get("if"), comment("MEMBER", draft=None)), "[W] rerun: a payload without the draft field counts as a draft")
    say(not evaluate(rr.get("if"), comment("MEMBER", is_pr=False)), "[W] rerun: not on a plain issue")
    say(not evaluate(rr.get("if"), pr("synchronize")), "[W] rerun: not on a pull_request event")

    def by(login, kind="Bot", app=None, assoc="NONE"):
        e = comment(assoc)
        e["event"]["comment"]["user"] = {"login": login, "type": kind}
        e["event"]["comment"]["performed_via_github_app"] = {"slug": app} if app else None
        return e
    appvar = {"PR_EVIDENCE_APP": "acme-ai"}
    say(evaluate(rr.get("if"), by("acme-ai[bot]", app="acme-ai"), appvar), "[W] rerun: the App PR_EVIDENCE_APP names re-runs")
    say(not evaluate(rr.get("if"), by("acme-ai[bot]", app="acme-ai")), "[W] rerun: …not with PR_EVIDENCE_APP unset")
    say(not evaluate(rr.get("if"), by("acme-ai[bot]", app="acme-ai"), {"PR_EVIDENCE_APP": ""}), "[W] rerun: …not with it empty")
    say(not evaluate(rr.get("if"), by("[bot]", app=""), {"PR_EVIDENCE_APP": ""}), "[W] rerun: …an empty variable trusts no '[bot]'")
    say(not evaluate(rr.get("if"), by("other-ai[bot]", app="other-ai"), appvar), "[W] rerun: another App re-runs nothing")
    say(not evaluate(rr.get("if"), by("other-ai[bot]", app="acme-ai"), appvar), "[W] rerun: another App's bot via the App re-runs nothing")
    say(not evaluate(rr.get("if"), by("acme-ai", kind="User", app="acme-ai"), appvar), "[W] rerun: a user named like the slug re-runs nothing")
    say(not evaluate(rr.get("if"), by("acme-ai[bot]", kind="User", app="acme-ai"), appvar), "[W] rerun: a User typed '<slug>[bot]' re-runs nothing")
    say(not evaluate(rr.get("if"), by("mallory", kind="User", app="acme-ai"), appvar), "[W] rerun: a person via the App re-runs nothing")
    say(not evaluate(rr.get("if"), by("acme-ai[bot]", app="other-ai"), appvar), "[W] rerun: the bot login through another App re-runs nothing")
    say(not evaluate(rr.get("if"), by("acme-ai[bot]"), appvar), "[W] rerun: the bot login with no App recorded re-runs nothing")
    say(not evaluate(rr.get("if"), dict(by("acme-ai[bot]", app="acme-ai"), event=dict(by("acme-ai[bot]", app="acme-ai")["event"],
                                                                                       issue={"number": 7, "draft": True, "pull_request": {}})),
                     appvar), "[W] rerun: the App's comment on a draft re-runs nothing")
    cond, depth, cut = str(rr.get("if", "")).strip(), 0, None
    for i, ch in enumerate(cond):   # the first top-level operand of the `&&` chain: a `(…)` group, whole
        depth += {"(": 1, ")": -1}.get(ch, 0)
        if depth == 0 and cond.startswith("&&", i):
            cut = i
            break
    first = cond[:cut].strip()
    closes = [i for i in range(len(first)) if first[:i + 1].count("(") == first[:i + 1].count(")")]
    say(first.startswith("(") and closes[:1] == [len(first) - 1] and "author_association" in first and "vars.PR_EVIDENCE_APP" in first
        and "event_name" not in first and "issue" not in first,
        "[W] rerun: the commenter (an association, or the App) is the first operand its if checks, one group")
    steps = rr.get("steps") or []
    say(not any("uses" in s for s in steps), "[W] rerun: no action at all (no checkout)")
    runs = "\n".join(s.get("run", "") for s in steps)
    say(not re.search(r"\.vibemaestro|\./|python3|bash |source |\$\{\{", runs),
        "[W] rerun: its script runs no repository file and interpolates no expression (values come through env)")
    say(rr.get("permissions") == {"actions": "write", "pull-requests": "read"}, "[W] rerun: actions: write and a read, nothing else")
    say(ev.get("permissions") == {"contents": "read", "pull-requests": "read", "issues": "read"}, "[W] evidence: read only")
    say(doc.get("permissions") == {"contents": "read"}, "[W] the workflow's own permissions are contents: read")
    say(all("write" not in str(j.get("permissions")) for n, j in jobs.items() if n != "rerun"), "[W] only rerun can write")
    co = [s for s in (ev.get("steps") or []) if "uses" in s]
    say(len(co) == 1 and co[0].get("with", {}).get("ref") == "${{ github.event.pull_request.base.ref }}"
        and co[0].get("with", {}).get("fetch-depth") == 0, "[W] evidence checks out the BASE, with history (for the patch-id)")
    evrun = "\n".join(s.get("run", "") for s in ev.get("steps") or [])
    say("--config-ref \"origin/$BASE_REF\"" in evrun, "[W] evidence reads the config at the base")
    env = {k: v for st in ev.get("steps") or [] for k, v in (st.get("env") or {}).items()}
    say(env.get("HEAD_SHA") == "${{ github.event.pull_request.head.sha }}" and '--head "$HEAD_SHA"' in evrun and '--base-ref "$BASE_REF"' in evrun,
        "[W] evidence judges the head and base of its own event (a re-run replays its event)")
    say('select(.name == "evidence")' in runs and "skipped" in runs, "[W] rerun: it picks the newest run whose evidence job did not skip")
    types = ((doc.get("on") or doc.get(True) or {}).get("pull_request") or {}).get("types") or []
    say("ready_for_review" in types, "[W] ready_for_review starts the round")


def main(argv):
    fam, plugin, scratch = argv
    globals()["fam_" + fam](plugin, scratch)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
