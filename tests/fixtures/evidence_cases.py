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
import time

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


def run(E, cfg, comments, files=(), capped=False, carry=None, base_moved=None, unchanged=()):
    carry = carry or {}
    facts = {"head": H, "files": list(files), "capped": capped, "comments": comments, "base": "main", "base_moved": base_moved,
             "carry": lambda s: carry.get(s, (None, "the PR's own changes differ since then (patch-id p → q)")),
             "unchanged": lambda s: s in unchanged}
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
    hint = "reach: <who writes the input, with what, through which entry>"
    no4 = "no round 4: the cap is 3"
    note = "note: round 3 names no reached defect of round 2 (a line \"Round 2 defect: <what>; %s\")" % hint
    none, same = "no passing fix check follows it", "the PR changed nothing of its own since"
    url = lambda n: "https://example.invalid/c/%d" % n          # noqa: E731

    def opened(why_open, at=H, back=0, n=3):
        """The round-stop line of the defect fix check posted `back` comments before the newest one."""
        return ("✗ round-stop: rounds=%d cap=3 head=%s (the fix check %s found a defect at %s and %s: fix it in a commit, then post a "
                "passing fix check of the head; a comment that only quotes an old defect: delete it and post it again with that line behind \"> \")" % (n, H, url(N[0] - back), at, why_open))

    def missing(back=0, n=3):
        return ("✗ reach-missing: rounds=%d cap=3 head=%s (the fix check %s names a defect with no reach: the reviewer deletes it and "
                "posts a new one whose line adds \"reach: …\", or whose verdict is \"Fix check: pass\" with the finding as a hardening "
                "note)" % (n, H, url(N[0] - back)))

    LAST, BARE = object(), object()         # the open defect, reached or bare, of the newest comment

    def case(label, want_rc, needles, comments, absent=(), **kw):
        needles = [opened(none) if n is LAST else missing() if n is BARE else n for n in needles]
        rc, out = run(E, plain, comments, **kw)
        lines = out.split("\n")
        good = rc == want_rc and all(n in lines for n in needles) and not any(a in out for a in absent)
        say(good, "[R] %s: rc %d, lines %r (%s)" % (label, want_rc, needles, out.replace("\n", " | ")[:300]))

    case("one round on the head", 0, ["rounds ok: rounds=1 cap=3"], [c(rv % (H, 1))])
    case("no round at all: rounds=0, the review is red as before", 1, ["rounds ok: rounds=0 cap=3"], [])
    case("two rounds, the second on the head", 0, ["rounds ok: rounds=2 cap=3"], [c(rv % (o1, 1)), c(rv % (H, 2))])
    case("three rounds, the third names the defect of round 2", 0, ["rounds ok: rounds=3 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + why)])
    case("three rounds, the third names no defect", 0, [note], [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3))],
         absent=("✗",))
    case("…the round-3 reason in Vietnamese (NFD typed) counts", 0, ["rounds ok: rounds=3 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)),
          c(rv % (H, 3) + "\n" + __import__("unicodedata").normalize("NFD", "Lỗi vòng 2: the guard accepts an empty list; tầm với: người của repo, git push, nhánh PR"))])
    case("…a reason under 15 visible characters does not", 0, [note],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: typo" + reach)])
    case("…zero-width spaces are no reason", 0, [note],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: " + "\u200b" * 20)])
    case("…a reason only inside a fence does not count", 0, [note],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\n```" + why + "\n```")])
    case("…nor inside an HTML comment", 0, [note],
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
    case("a second fix check, the last a pass on the head", 0, ["rounds ok: rounds=3 cap=3 fix-check=2"],
         three + [c(fx % o1 + "\nFix check: pass"), c(fx % H + "\nFix check: pass")], absent=("✗",))
    case("a fix check that found a defect", 1, [LAST],
         three + [c(fx % H + "\nFix check: defect: the empty list still passes" + reach)])
    case("…in Vietnamese", 1, [LAST],
         three + [c(fx % H + "\nKiểm sửa: còn lỗi: danh sách rỗng vẫn qua; tầm với: người của repo, git push, nhánh PR")])
    novd = lambda back=0, n=3, words=False: (          # noqa: E731
        "✗ verdict-missing: rounds=%d cap=3 head=%s (the fix check %s is unread, %s: delete it and post it again with, "
        "directly under the first line, the exact line \"Fix check: pass\" or \"Fix check: defect: <what>; reach: <reach>\", or fix what it found in a commit and post a "
        "passing fix check of the head, or, before round 3 and when its first line names its round as \"round N\", post a higher-numbered "
        "review round of the same head)" % (n, H, url(N[0] - back), "its pass line has words after the pass" if words else "it has no verdict line"))
    prose = fx % H + "\nThe empty list still passes the gate."
    x = three + [c(fx % H + "\nFix check: pass"), c(prose)]
    case("a passing fix check, then a newer one on the same head with its defect in prose: red", 1, [novd()], x, absent=("rounds ok",))
    x = three + [c(prose), c(fx % H + "\nFix check: pass")]
    case("…a pass after it on the same head does not settle it", 1, [novd(1)], x, absent=("rounds ok",))
    x = three + [c(fx % H + "\nFix check: pass")]
    case("…(a) deleted and posted again with the exact line: green", 0, ["rounds ok: rounds=3 cap=3 fix-check=1"], x, absent=("✗",))
    x = three + [c(fx % o1), c(fx % H + "\nFix check: pass")]
    case("…(b) a commit, then a pass: green", 0, ["rounds ok: rounds=3 cap=3 fix-check=1"], x, absent=("✗",))
    x = [c(rv % (H, 1)), c("SHA: %s — fix check of round 1" % H), c(rv % (H, 2))]
    case("…(c) a higher-numbered round on the same head: green with its note", 0, [
        "note: the defect the fix check %s found at %s is overruled by the round %s on the same head: one with no verdict the gate can read"
        % (x[1]["url"], H, x[2]["url"]), "rounds ok: rounds=2 cap=3"], x, absent=("✗",))
    x = three + [c(fx % H)]
    case("a fix check with no verdict line, the newest word: red, no evidence and no round-stop", 1, [novd()], x,
         absent=("round-stop", "review ok", "rounds ok"))
    case("a fix check with a pass and a defect", 1, [LAST],
         three + [c(fx % H + "\nFix check: pass\nFix check: defect: one more" + reach)])
    case("a fix check whose verdict sits in a fence has none", 1, [novd(-1)],
         three + [c(fx % H + "\n```\nFix check: pass\n```")], absent=("round-stop", "review ok"))
    for line in ("pass — the new test is red on the base", "pass (2 hardening notes below)", "pass except D3: the empty list still passes" + reach,
                 "pass, with one defect (medium): the empty list still passes" + reach, "pass for D1 and D2", "pass or defect"):
        case("a pass line with words after it is unread, no defect, and the line says so: %s" % line[:40], 1, [novd(-1, words=True)], three + [c(fx % H + "\nFix check: " + line)], absent=("rounds ok",))
    case("…so is a Vietnamese one", 1, [novd(-1, words=True)], three + [c(fx % H + "\nKiểm sửa: đạt, còn một lỗi: danh sách rỗng vẫn qua")], absent=("rounds ok",))
    for line in ("Fix check: pass", "Fix check: pass.", "**x**\n\nFix check: PASS  ", "Kiểm sửa: đạt", "Kiểm sửa: đạt.\nHardening: one note, 1 defect: none"):
        case("the exact pass line: %r" % line[:30], 0, ["rounds ok: rounds=3 cap=3 fix-check=1"], three + [c(fx % H + "\n" + line)], absent=("✗",))
    case("…a word that only starts with pass is not", 1, [LAST],
         three + [c(fx % H + "\nFix check: passable")])
    case("a short-SHA round, then the same round re-posted in full, is one round", 0, ["rounds ok: rounds=3 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H[:7], 3) + why), c(rv % (H, 3) + why)])
    case("a short-SHA fix check, then the same in full, is one fix check", 0, ["rounds ok: rounds=3 cap=3 fix-check=1"],
         three + [c(fx % H[:7] + "\nFix check: pass"), c(fx % H + "\nFix check: pass")])
    case("…a short-SHA comment alone is still red, as before", 1, ["rounds ok: rounds=2 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H[:7], 3) + why)])
    case("a reason of spaces only is no reason", 0, [note],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: " + " " * 20)])
    case("the round-3 reason in Vietnamese, precomposed", 0, ["rounds ok: rounds=3 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nLỗi vòng 2: danh sách rỗng vẫn qua cổng; tầm với: người của repo, git push")])
    t = "2026-12-03T10:00:00Z"
    early, mid, late = c(rv % (H, 3) + why, t=t), c(rv % (o1, 1), t=t), c(rv % (o2, 2), t=t)     # ids in this order
    case("same posting time: the lower id is the earlier round, not the list order", 1, [note], [mid, late, early])
    # the reach bar (rule before-ready item 9): a defect line counts as reached only with its reach
    case("round 3 names a defect of round 2 with no reach", 0, [note],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list as green")],
         absent=("✗",))
    case("…a reach of 14 visible characters is none", 0, [note],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list; reach: " + "x" * 14)])
    case("…a reach of 15 is one", 0, ["rounds ok: rounds=3 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list; reach: " + "x" * 15)])
    case("…zero-width characters are no reach", 0, [note],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list; reach: " + "\u200b" * 20)])
    case("…a reach on its own line is not the defect line's", 0, [note],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list as green\n" + reach[2:])])
    case("…a reach only inside a fence does not count", 0, [note],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\n```" + why + "\n```")])
    case("…an upper-case REACH counts", 0, ["rounds ok: rounds=3 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + why.replace("reach:", "REACH:"))])
    case("…a reach that quotes the label counts", 0, ["rounds ok: rounds=3 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list as green; reach: real "
                                                "data: comment 'reach: x' on an older pull request")])
    case("…a reach only inside an HTML comment on the defect line is none", 0, [note],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list as green <!--" + reach + " -->")])
    case("…the word outreach: is no reach marker", 0, [note],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list; outreach: the docs team, a wiki")])
    case("…reach: right after the label leaves no defect, whatever follows", 0, [note],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: reach: a person of the repo, git push")])
    case("…in Vietnamese with a bare defect", 0, [note],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nLỗi vòng 2: danh sách rỗng vẫn qua cổng")])
    nr = three + [c(fx % H + "\nFix check: defect: the empty list still passes")]
    case("a fix check naming a defect with no reach: reach-missing, no round-stop", 1, [BARE], nr, absent=("round-stop", "rounds ok"))
    case("…in Vietnamese", 1, [BARE], three + [c(fx % H + "\nKiểm sửa: còn lỗi: danh sách rỗng vẫn qua")])
    case("…beside a pass", 1, [BARE], three + [c(fx % H + "\nFix check: pass\nFix check: defect: one more case to cover")])
    case("…the review part still holds the fix check as its comment", 1,
         ["review ok: https://example.invalid/c/%d pins the head %s" % (N[0] + 1, H)], three + [c(fx % H + "\nFix check: defect: x")])
    case("…a fix check whose reach quotes the label stops the PR", 1, [LAST],
         three + [c(fx % H + "\nFix check: defect: the empty list still passes; reach: real data: comment 'reach: x' on an older pull request")])
    case("…but a reached defect beside a bare one stops the PR", 1, [LAST],
         three + [c(fx % H + "\nFix check: defect: one more case to cover\nFix check: defect: the empty list passes" + reach)])
    case("…and a line that is neither pass nor defect stops it", 1, [LAST],
         three + [c(fx % H + "\nFix check: defect: one more case\nFix check: passable")])
    case("round 3 and its fix check both with no reach: the note and reach-missing", 1, [note, BARE],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list as green"),
          c(fx % H + "\nFix check: defect: the empty list still passes")], absent=("round-cap",))
    case("a pass with hardening notes after it is a pass", 0, ["rounds ok: rounds=3 cap=3 fix-check=1"],
         three + [c(fx % H + "\nFix check: pass\nHardening: a FIFO named dify.json hangs the check; would be real if: an actor "
                  "of the spec could make a FIFO under agents_root")])
    case("the coordinator's hardening decision: a new fix check posted as a pass, never edited", 0, ["rounds ok: rounds=3 cap=3 fix-check=1"],
         three + [c(fx % H + "\nFix check: pass\nReach decision: hardening: the agent's guard gives no tool that makes a symlink"
                  "\nHardening: a cases file symlinked into thu/ is read")])
    case("…the decision line beside a reached defect is not read: round-stop", 1,
         [LAST],
         three + [c(fx % H + "\nFix check: defect: a symlinked cases file is read" + reach +
                  "\nReach decision: hardening: the agent's guard gives no tool that makes a symlink")])
    case("an outside commenter's reach is not counted", 0, [note],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(rv % (H, 3) + "\nRound 2 defect: the guard accepts an empty list as green"),
          c(rv % (H, 3) + why, assoc="NONE", author="mallory")])
    # after round 1 or 2 the same rule: the last fix check decides
    fx1, fx2 = "SHA: %s — fix check of round 1", "SHA: %s — fix check of round 2"
    dfx, ok = "\nFix check: defect: the empty list still passes the gate" + reach, "\nFix check: pass"
    one = [c(rv % (o1, 1))]
    fc = c(fx1 % H + "\nFix check: pass")
    case("a passing fix check after round 1 on the head: green, its comment the review", 0,
         ["review ok: %s pins the head %s" % (fc["url"], H), "rounds ok: rounds=1 cap=3 fix-check=1"], one + [fc])
    case("…after round 2", 0, ["rounds ok: rounds=2 cap=3 fix-check=1"], [c(rv % (o1, 1)), c(rv % (o2, 2)), c(fx2 % H + "\nFix check: pass")])
    case("…carried over a pure merge of the base", 0, ["rounds ok: rounds=1 cap=3 fix-check=1"],
         [c(rv % (o1, 1)), c(fx1 % OLD + "\nFix check: pass")], carry={OLD: ("p" * 40, "")})
    case("a fix check after round 1 that finds a defect: open", 1, [opened(none, back=-2, n=1)], [c(rv % (o1, 1)), c(fx1 % H + dfx)],
         absent=("rounds ok",))
    case("…with no reach: reach-missing", 1, [missing(back=-2, n=1)],
         [c(rv % (o1, 1)), c(fx1 % H + "\nFix check: defect: the empty list still passes")])
    case("…a pass, then a defect on the same head: open", 1, [opened(none, back=-3, n=1)],
         [c(rv % (o1, 1)), c(fx1 % H + ok), c(fx1 % H + dfx)])
    case("…a defect, then a pass on the same head: nothing was fixed", 1, [opened(same, back=-2, n=1)],
         [c(rv % (o1, 1)), c(fx1 % H + dfx), c(fx1 % H + ok)])
    for n, line, rounds in [(1, fx1, [rv % (o1, 1)]), (2, fx2, [rv % (o1, 1), rv % (o2, 2)])]:
        r = [c(b) for b in rounds]
        bad, good = c(line % o3 + dfx), c(line % H + ok)
        case("round %d, a defect, its fix, a passing fix check on the head: green, no new round" % n, 0,
             ["fixed defect: the empty list still passes the gate (fix check %s at %s), settled by %s" % (bad["url"], o3, good["url"]),
              "rounds ok: rounds=%d cap=3 fix-check=2" % n], r + [bad, good], absent=("✗",))
        case("round %d, a pass, a commit, a pass on the head: green" % n, 0, ["rounds ok: rounds=%d cap=3 fix-check=2" % n],
             [c(b) for b in rounds] + [c(line % o3 + ok), c(line % H + ok)], absent=("✗",))
        case("…the last pass on an older commit: the review is red", 1, [], [c(b) for b in rounds] + [c(line % o3 + ok)], absent=("review ok",))

    # what stands outside the first line's brackets decides: a fix check is no round, a round that mentions one in brackets stays a round
    for words in ("fix check of round 3 (review of this head)", "fix check of round 3, review of the fix", "second fix check of round 3 (re-review)",
                  "review round 2, fix check (fresh context, Sonnet) of the CI fix commit 8cca30e", "review round 3: fix check of 8ee0393 (Sonnet)",
                  "review round 3 fix check of bff894f (fresh-context Sonnet)", "(fix check of round 3)", "Kiểm sửa vòng 3", "kiểm sửa of round 3 (review of this head)",
                  __import__("unicodedata").normalize("NFD", "lượt Kiểm Sửa của round 3")):
        case("'%s' is a fix check: no round 4" % words, 0, ["rounds ok: rounds=3 cap=3 fix-check=1"],
             three + [c("SHA: %s — %s" % (H, words) + ok)], absent=("✗",))
    case("two rounds and 'fix check of round 2 (review of this head)': no round 3", 0, ["rounds ok: rounds=2 cap=3 fix-check=1"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(fx2 % H + " (review of this head)" + ok)], absent=("✗", "note:"))
    case("…its defect is a defect, open", 1, [LAST], three + [c(fx % H + " (review of this head)" + dfx)])
    for words in ("review round 4 (after the fix check of round 3)", "review round 4 (fresh context (Opus), after the fix check)",
                  "review round 4 [after the fix check of round 3]", "(review round 4, after the fix check of round 3)",
                  "review round 4 (sau lượt kiểm sửa của round 3)"):
        case("'%s' is a round: the cap" % words, 1, [cap(4, no4)], three + [c("SHA: %s — %s" % (H, words) + ok)], absent=("fix-check",))
    case("a defect in brackets only is read: '(fix check of round 3)'", 1, [LAST], three + [c("SHA: %s (fix check of round 3)" % H + dfx)])
    case("'review round 3, fix check of round 2' names round 2: round 3 on a later commit settles its defect", 0, ["rounds ok: rounds=3 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c("SHA: %s — review round 3, fix check of round 2" % o3 + dfx), c(rv % (H, 3) + why)], absent=("✗",))
    case("'review round 3 (after the fix check of round 2)' settles what that fix check found", 0, ["rounds ok: rounds=3 cap=3"],
         [c(rv % (o1, 1)), c(rv % (o2, 2)), c(fx2 % o3 + dfx), c("SHA: %s — review round 3 (after the fix check of round 2)" % H + why)],
         absent=("✗",))
    one = [c(rv % (o1, 1))]
    x = c(fx1 % H + "\nFix check: pass", u="2026-12-11T01:03:00Z")
    case("a counted fix check after round 1, edited: red, naming it", 1,
         ["✗ edited: %s (created %s, updated 2026-12-11T01:03:00Z): a round or fix-check comment is never edited; delete it and post a "
          "new one, then do the same, in their order and with their text unchanged, for every round, fix-check and E2E comment posted after it "
          "(deleting one to hide a defect breaks rule before-ready item 9)" % (x["url"], x["created_at"]),
          "rounds ok: rounds=1 cap=3 fix-check=1"], one + [x])
    one = [c(rv % (o1, 1))]
    fc = c(fx1 % o1 + "\nFix check: pass")
    case("a round posted after a fix check: the fix check comes before it", 0,
         ["rounds ok: rounds=2 cap=3"], one + [fc, c(rv % (H, 2))],
         absent=("fix-check=1",))
    fc = c(fx1 % H + "\nFix check: pass")
    case("a fix check with no round: no evidence, it never replaces round 1", 1,
         ["fix check ignored: %s comes before round 1" % fc["url"], "rounds ok: rounds=0 cap=3"], [fc], absent=("review ok",))
    case("a round 4 that calls itself a fix check passes the cap (a known limit: the cap holds no defect)", 0, ["rounds ok: rounds=3 cap=3 fix-check=1"],
         three + [c("SHA: %s — review round 4, fix check" % H + why + ok)])
    case("…and its defect is open", 1, [LAST], three + [c("SHA: %s — review round 4, fix check" % H + dfx)])
    rc, out = run(E, plain, three + [c(fx % o1 + ok)])
    post = "one fix check on the head, not a round: first line \"SHA: %s — fix check of round %d\", then \"Fix check: pass\" or " \
           "\"Fix check: defect: <what>; " + hint + "\""
    say(rc == 1 and "rounds ok: rounds=3 cap=3 fix-check=1" in out and "Post " + post % (H, 3) + "; there is no round 4." in out,
        "[R] a commit after a passing fix check of round 3: the review is red and asks for one more fix check (%s)" % out.replace("\n", " | ")[:300])
    for n, tail in [(1, "."), (2, " with a line \"Round 2 defect: <what>; %s\"." % hint)]:
        rc, out = run(E, plain, [c(rv % (s, i)) for i, s in ((1, o1), (2, o2))[:n]])
        say(rc == 1 and "When the head only fixes what was found, post " + post % (H, n) +
            ". Else review the head again and post its round comment" + tail in out,
            "[R] a head with no review after round %d says what to post next (%s)" % (n, out.replace("\n", " | ")[:300]))

    # a round or fix-check comment edited after it was posted (GitHub's updated_at differs from its created_at) is red
    later = "2026-12-11T01:03:00Z"
    ed = lambda x: ("✗ edited: %s (created %s, updated %s): a round or fix-check comment is never edited; delete it and post a new one, "   # noqa: E731
                    "then do the same, in their order and with their text unchanged, for every round, fix-check and E2E comment posted after it "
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

    # an edit that only added text, as GitHub's own history shows (`posted`), is harmless; any other one stays red
    def was(old, new):
        return dict(c(new, u=later), posted=old)
    found1 = fx1 % H + dfx
    for label, old, new, fine in [
            ("a note added at the end", rv % (H, 1) + "\nNo defect.", rv % (H, 1) + "\nNo defect.\nMeasured again: same.", True),
            ("a note added at the end, CRLF ends", rv % (H, 1) + "\r\na\r\nb\r\n", rv % (H, 1) + "\na\nb\n\nmore", True),
            ("a line added in the middle", rv % (H, 1) + "\na\nb", rv % (H, 1) + "\na\nmore\nb", False),
            ("words added to the last line", rv % (H, 1) + "\nDefect: x", rv % (H, 1) + "\nDefect: x is no defect", False),
            ("a finding hidden in a link definition", rv % (H, 1) + "\nDefect: x", rv % (H, 1) + "\n[x]: y \"\nDefect: x\n\"", False),
            ("a finding struck out", rv % (H, 1) + "\nDefect: x", rv % (H, 1) + "\n<del>\n\nDefect: x\n\n</del>", False),
            ("a finding taken out", rv % (H, 1) + "\nDefect: the empty list passes.\nEnd.", rv % (H, 1) + "\nEnd.", False),
            ("a finding reworded", rv % (H, 1) + "\nDefect: the empty list passes.", rv % (H, 1) + "\nNo defect: the empty list passes.", False),
            ("two lines in another order", rv % (H, 1) + "\na\nb", rv % (H, 1) + "\nb\na", False),
            ("a finding hidden in a fence", rv % (H, 1) + "\nDefect: x", rv % (H, 1) + "\n```\nDefect: x\n```", False),
            ("a finding hidden in an HTML comment", rv % (H, 1) + "\nDefect: x", rv % (H, 1) + "\n<!--\nDefect: x\n-->", False),
            ("another head pinned", rv % (o1, 1), rv % (H, 1), False),
            ("the pin added above", "Round one: no defect", rv % (H, 1) + "\nRound one: no defect", False),
            ("an E2E line added", rv % (H, 1), rv % (H, 1) + "\nE2E pass", False),
            ("no first text (its history entry is gone)", None, rv % (H, 1), False)]:
        x = was(old, new)
        case("edited, %s: %s" % (label, "harmless" if fine else "red"), 0 if fine else 1,
             ["edit ok: %s only added text at its end since it was posted" % x["url"]] if fine else [ed(x)], [x], absent=("✗",) if fine else ("edit ok",))
    x = was(found1, fx1 % H + ok + dfx)
    case("a pass line added above a found defect: red", 1, [ed(x)], [c(rv % (o1, 1)), x], absent=("edit ok",))
    x = was(fx1 % H, fx1 % H + ok)
    case("a verdict added to a fix check that had none: red", 1, [ed(x)], [c(rv % (o1, 1)), x], absent=("edit ok",))

    # where the first text comes from: the oldest entry of the comment's edit history, and nothing when it is not whole
    raw = {"node_id": "IC_1", "html_url": "u", "body": rv % (H, 1) + "\nmore", "created_at": "2026-12-11T01:00:00Z", "updated_at": later}
    entry = lambda at, text, gone=None: {"editedAt": at, "deletedAt": gone, "diff": text}          # noqa: E731
    new, old = entry(later, raw["body"]), entry(raw["created_at"], rv % (H, 1))
    real, asked = E.gh_json, []
    try:
        for label, answer, want in [
                ("the oldest entry", {"totalCount": 2, "nodes": [new, old]}, rv % (H, 1)),
                ("the oldest entry deleted from the history", {"totalCount": 2, "nodes": [new, entry(raw["created_at"], None, later)]}, None),
                ("a middle entry deleted from the history", {"totalCount": 3, "nodes": [new, entry(later, None, later), old]}, None),
                ("more entries than the page holds", {"totalCount": 101, "nodes": [new, old]}, None),
                ("an oldest entry later than the comment", {"totalCount": 1, "nodes": [new]}, None),
                ("no history", None, None)]:
            E.gh_json = lambda args, answer=answer: asked.append(args) or {"data": {"node": {"userContentEdits": answer}}}
            got = E.with_posted(E.comment_facts([raw]))[0].get("posted")
            say(got == want and "id=IC_1" in asked[-1], "[R] the text first posted: %s (%r)" % (label, got))

        def refuse(args):
            raise E.gc.Infra("HTTP 403")
        E.gh_json = refuse
        say(E.with_posted(E.comment_facts([raw]))[0].get("posted") is None, "[R] the text first posted: the history cannot be read: none, the edit stays red")
        n = len(asked)
        E.with_posted(E.comment_facts([dict(raw, updated_at=raw["created_at"])]))
        say(len(asked) == n, "[R] a comment never edited asks for no history")
    finally:
        E.gh_json = real

    # a fix check that found a defect is never hidden by a round comment posted again, or deleted, around it
    found = "\nFix check: defect: the empty list still passes the gate" + reach
    r1, r2, r3 = rv % (o1, 1), rv % (o2, 2), rv % (o3, 3) + why
    onhead, d3, p3 = rv % (H, 3) + why, fx % H + found, fx % H + "\nFix check: pass"
    for label, at, why_open, bodies in [
            ("round 3 posted again after a fix check that found a defect, then a pass on the same head", 2, same, [r1, r2, d3, r3, p3]),
            ("…the same, in the order first posted", 1, same, [r1, r2, r3, d3, p3]),
            ("round 3 on the head posted again after that fix check", 1, "round 3, posted after it, is no later round than the round 3 it names",
             [r1, r2, d3, onhead]),
            ("round 3 on the head posted again after a defect on an older commit", 1,
             "round 3, posted after it, is no later round than the round 3 it names", [r1, r2, fx % o3 + found, onhead]),
            ("every round posted again after it", 3, "round 3, posted after it, is no later round than the round 3 it names", [d3, r1, r2, onhead]),
            ("a fix check that names no round", 1, same, [r1, r2, d3.replace(" of round 3", ""), onhead]),
            ("a fix check that names a round other than the one it follows", 1, same, [r1, r2, d3.replace("round 3", "round 1"), onhead]),
            ("round 1 deleted, round 3 and its fix check left", 0, none, [r2, onhead, d3]),
            ("rounds 1 and 2 deleted", 0, none, [onhead, d3]),
            ("round 2 posted again, on the head, after its fix check", 1, "round 2, posted after it, is no later round than the round 2 it names",
             [r1, fx2 % H + found, rv % (H, 2)]),
            ("a later-numbered round on the defect's own commit", 1, same, [r1, fx % H + found, rv % (H, 9)])]:
        chain = [c(b) for b in bodies]
        case("%s: open" % label, 1, [opened(why_open, H if "older" not in label else o3, at, sum(" review round " in b for b in bodies))],
             chain, absent=("rounds ok", "fix check ignored"))
    chain = [c(b) for b in (r1, r2, fx % H + "\nFix check: defect: the empty list still passes", onhead)]
    case("a fix check with no reach, round 3 posted again after it: still reach-missing", 1, [missing(1)], chain, absent=("rounds ok",))
    normal = [c(r1), c(r2), c(fx2 % o3 + found), c(onhead)]
    case("the normal chain: a fix check of round 2 finds a defect, round 3 on a later commit settles it", 0,
         ["fixed defect: the empty list still passes the gate (fix check %s at %s), settled by %s" % (normal[2]["url"], o3, normal[3]["url"]),
          "rounds ok: rounds=3 cap=3"], normal, absent=("✗",))
    case("…a round that names no number of its fix check: a later commit settles it too", 0, ["rounds ok: rounds=2 cap=3"],
         [c(r1), c("SHA: %s — fix check (Opus)" % o2 + found), c(rv % (H, 2))], absent=("✗",))
    # a defect that was itself wrong: a later round, numbered higher, that reviews the same head overrules it, with a note
    over = "note: the defect the fix check %s found at %s is overruled by the round %s on the same head: the empty list still passes the gate"
    for label, at, bodies, kw in [("on the head", H, [r1, r2, fx2 % H + found, onhead], {}),
                                  ("on a commit the head only merges the base onto", o3, [r1, r2, fx2 % o3 + found, onhead], {"unchanged": (o3,)}),
                                  ("…then a passing fix check", H, [r1, r2, fx2 % H + found, onhead, p3], {})]:
        chain = [c(b) for b in bodies]
        case("a defect %s, then round 3 on the same head: overruled, green, with a note" % label, 0,
             [over % (chain[2]["url"], at, chain[3]["url"])], chain, absent=("✗", "fixed defect"), **kw)
    chain = [c(r1), c(r2), c(fx2 % H + found), c(r3)]
    case("…a round 3 on another commit overrules nothing", 1, [opened(same, H, 1)], chain)
    chain = [c(r2), c(onhead), c(fx2 % H + found), c(onhead)]
    case("…nor one after a fix check that does not follow the round it names (round 1 deleted, round 3 posted again)", 1, [opened(same, H, 1)], chain)
    chain = [c(r2), c(fx2 % H + found), c(onhead)]
    case("…round 1 deleted, but the fix check follows the round it names: overruled", 0, [over % (chain[1]["url"], H, chain[2]["url"])], chain, absent=("✗",))
    # a fix check pinned to a short SHA is never passed over: its defect is open, and no newer word stands for the head
    short = lambda b, sha=H: b.replace(sha, sha[:12])          # noqa: E731
    full = "starts \"SHA: %s\"; only the full 40-hex head counts" % H[:12]
    for label, body in [("a mixed first line", "SHA: %s — review round 2: fix check of round 1" % H + found), ("a plain one", fx1 % H + found)]:
        chain = [c(rv % (H, 1)), c(short(body))]
        rc, out = run(E, plain, chain)
        say(rc == 1 and "✗ round-stop: rounds=1" in out and full in out, "[R] a defect with a short SHA, %s: red (%s)" % (label, out.replace("\n", " | ")[:300]))
        rc, out = run(E, plain, chain + [c(fx1 % H + ok)])
        say(rc == 1 and "✗ round-stop: rounds=1" in out, "[R] …then a full pass on the same head: still open (%s)" % out.replace("\n", " | ")[:300])
    case("…fixed in a later commit and passed: green", 0, ["rounds ok: rounds=1 cap=3 fix-check=1"],
         [c(rv % (o1, 1)), c(short(fx1 % o2 + found, o2)), c(fx1 % H + ok)], absent=("✗",))
    for label, body in [("a pass", fx1 % H + ok), ("one with no verdict line", fx1 % H + "\nThe empty list still passes.")]:
        rc, out = run(E, plain, [c(rv % (H, 1)), c(short(body))])
        say(rc == 1 and full in out, "[R] a newest fix check with a short SHA, %s: red (%s)" % (label, out.replace("\n", " | ")[:300]))
    chain = [c(onhead), c(rv % (H, 1)), c(fx1 % H + found), c(onhead)]
    case("…nor a round 3 posted before the defect and again after it", 1, [opened(same, H, 1)], chain)
    chain = [c(r1), c(fx1 % H + found), c(rv % (H, 1))]
    case("…nor round 1 posted again", 1, [opened("round 1, posted after it, is no later round than the round 1 it names", H, 1, 2)], chain)
    case("a pass of round 3, then round 3 posted again: green", 0, ["rounds ok: rounds=3 cap=3"], [c(r1), c(r2), c(p3), c(onhead)], absent=("✗",))
    case("a pass where only two rounds are left: green", 0, ["rounds ok: rounds=2 cap=3 fix-check=1"], [c(r2), c(r3), c(p3)], absent=("✗",))
    case("a wrong round number after round 3, fixed and passed: green", 0, ["rounds ok: rounds=3 cap=3 fix-check=2"],
         [c(r1), c(r2), c(r3), c(fx2 % o3 + found), c(p3)], absent=("✗",))
    # one exact line is the verdict: a defect written any other way is unread and stays red, and is green once fixed, as an exact one
    dl = "defect: the empty list still passes the gate" + reach
    for body in ("**Fix check: %s**", "**Fix check:** %s", "Fix check: **defect:** the empty list still passes the gate" + reach + "%.0s", "- Fix check: %s",
                 "1. Fix check: %s", "### Fix check: %s", "> Fix check: %s", "Fix check of round 3: %s", "Fix-check: %s", "Fix\u00a0check: %s",
                 "`Fix check: %s`", "Read the escaping of `<script>` in the page.\nFix check: %s", "- ```\n  log\n  ```\n\nFix check: %s",
                 "Fix check: pass for one; `<script>` read\nFix check: %s", "Fix check: pass, %s", "Fix check: pass except one %s",
                 "**Kiểm sửa: còn lỗi: danh sách rỗng vẫn qua cổng; tầm với: người của repo, git push**%.0s",
                 "**Fix check: defect** — the empty list still passes the gate" + reach + "%.0s", "**Fix check: defect (high):** the empty list still passes%.0s" + reach,
                 "**Fix check:** defect D1: the empty list still passes%.0s" + reach, "**Fix check: FAIL** the empty list still passes%.0s" + reach,
                 "**Fix check:**\n\n- %s", "Fix check — %s", "Fix check (round 3: the list): %s", "```\nFix check: %s\n```",
                 "**Fix check of round 3: defect** — the empty list still passes%.0s" + reach, "**Fix check result: defect** — the empty list still passes%.0s" + reach,
                 "Fix check — FAIL: the empty list still passes%.0s" + reach, "## Fix check\n%s", "**Verdict:** Fix check: %s", "Fix check: pass, with one %s",
                 "Fix check: pass, except 1 %s", "Fix check: pass for one\n\nRead `<script>` in the page.\n\nFix check: %s"):
        x = [c(r1), c(r2), c(r3), c(fx % H + "\n" + body % dl), c(p3)]
        case("a written defect, then a pass on the same head: open: %r" % body[:40], 1, [opened(same, H, 1) if E.fix_verdict(x[3]) else novd(1, words=body.startswith("Fix check: pass"))], x, absent=("rounds ok",))
        x = [c(r1), c(r2), c(r3), c(fx % o3 + "\n" + body % dl), c(p3)]
        case("…fixed in a commit and passed: green", 0, ["rounds ok: rounds=3 cap=3 fix-check=%d" % (2 if E.fix_verdict(x[3]) else 1)], x, absent=("✗",))
    x = [c(r1), c(r2), c(r3), c(fx % H + ": " + dl), c(p3)]
    case("…the verdict on the first line", 1, [novd(1)], x, absent=("rounds ok",))
    for title in ("fix check of the round 3 defect: the empty list", "fix check (defect: the empty list)", "fix check — defect: the empty list"):
        case("…a title that names the defect it checks is no verdict: %s" % title, 0, ["rounds ok: rounds=3 cap=3 fix-check=1"],
             three + [c("SHA: %s — %s" % (H, title) + ok + "\nHardening: one more defect: none\nFix check defect: none")], absent=("✗",))
    # a passing fix check that quotes the defect it checked is a pass, and a quoted reply to a fix check is not one
    for quoting in ("> Fix check: " + dl, "`Fix check: %s`" % dl, "```\nFix check: %s\n```" % dl, "The previous fix check said: " + dl,
                 "> Fix check: defect: <what>; reach: <reach>", "The earlier `Fix check: %s` is closed." % dl):
        x = [c(r1), c(r2), c(r3), c(fx % o3 + found), c(fx % H + ok + "\n\n" + quoting)]
        case("a pass that quotes the defect it checked: green: %r" % quoting[:40], 0, ["rounds ok: rounds=3 cap=3 fix-check=2"], x, absent=("✗",))
    x = [c(r1), c(r2), c(r3), c(fx % o3 + found), c(fx % H + "\nFix check: pass. The round 3 %s; is fixed." % dl)]
    case("…in the pass line itself: unread too", 1, [novd(words=True)], x, absent=("rounds ok",))
    reply = lambda body: "\n".join("> " + ln for ln in body.split("\n")) + "\n\nThanks."          # noqa: E731
    x = [c(r1), c(r2), c(r3), c(fx % o3 + found), c(reply(fx % o3 + found)), c(p3), c(reply(p3))]
    case("quoted replies to a defect and to a pass: green", 0, ["rounds ok: rounds=3 cap=3 fix-check=2"], x, absent=("✗",))
    # a hostile comment never holds the gate up (each took 11 to 55 s)
    deep = "fix check " + "(" * 32000 + ")" * 32000
    for label, x in [("an outsider's nested brackets", c("SHA: " + deep, assoc="NONE")), ("a member's", c("SHA: %s %s" % (H, deep))),
                     ("an outsider's comment openings", c("a<!-- " * 5000, assoc="NONE")), ("labels and colons", c(fx % H + "\n" + "fix check " * 3000 + ":" * 30000)), ("many labels", c(fx % H + "\n" + "fix check:\n \n" * 4500))]:
        t0 = time.monotonic()
        run(E, plain, [c(r1), c(r2), c(r3), x, c(p3)])
        say(time.monotonic() - t0 < 5, "[R] a hostile comment is read in under 5 s: %s (%.1f s)" % (label, time.monotonic() - t0))
    # a fix check whose SHA cannot be read is never passed over
    unread = "its first line pins no SHA the gate can read (delete it and post it again with the full one)"
    for line in ("SHA: `%s` — fix check of round 3" % H, "**SHA: %s — fix check of round 3**" % H, "SHA: %sb — fix check of round 3" % H):
        x = [c(r1), c(r2), c(r3), c(p3), c(line + found)]
        case("a newest defect, its SHA not readable: red: %s" % line[:12], 1, [opened(none, "a SHA that cannot be read")], x, absent=("rounds ok",))
        x = [c(r1), c(r2), c(r3), c(line + found), c(p3)]
        case("…then a pass: still open, saying what to do", 1, [opened(unread, "a SHA that cannot be read", 1)], x, absent=("rounds ok",))
    case("a comment that only mentions a fix check, with no prefix, is not read", 0, ["rounds ok: rounds=1 cap=3"],
         [c(rv % (H, 1)), c("Post a fix check of round 1 with a line\nFix check: defect: <what>; reach: <reach>")], absent=("✗",))
    # an edit of a fix check with a short SHA, or into one, is an edit
    for label, sha in (("a short SHA", H[:12]), ("the full SHA", H)):
        x = c(fx % sha + ok, u=later)
        rc, out = run(E, plain, [c(r1), c(r2), c(r3), x, c(p3)])
        say(rc == 1 and ed(x) in out.split("\n"), "[R] an edited fix check with %s, then a pass: red (%s)" % (label, out.replace("\n", " | ")[:300]))
    # following `✗ edited` to the letter from any comment on (it and every later one posted again, in order) gives the first order's result
    kinds = lambda out: [ln.split(":")[0] for ln in out.split("\n")]          # noqa: E731
    for label, bodies in [("a defect, then its fix passed", [r1, r2, r3, fx % o3 + found, p3]), ("a defect at the end", [r1, r2, r3, d3]),
                          ("a defect after round 2, then round 3", [r1, fx1 % o2 + "\nFix check: pass", r2, fx2 % o3 + found, onhead])]:
        want = run(E, plain, [c(b) for b in bodies])
        for i in range(len(bodies)):
            kept = [c(b) for b in bodies]
            after = run(E, plain, kept[:i] + [c(b) for b in bodies[i:]])
            say((after[0], kinds(after[1])) == (want[0], kinds(want[1])) and "✗ edited" not in after[1],
                "[R] %s: comment %d and every later one posted again: as in the first order (rc %d)" % (label, i + 1, after[0]))

    # …an E2E comment of its own is posted again with them: the newest E2E line decides
    web = [{"filename": "web/app.ts"}]
    e2e = cfg_of(E, {"evidence": {"ui_paths": ["web/**"]}})
    bodies = [r1 + "\nE2E pass", rv % (H, 2), "SHA: %s\nE2E pass" % H]
    rc, out = run(E, e2e, [c(b) for b in bodies], files=web)
    x = c(bodies[0], u=later)
    rc2, out2 = run(E, e2e, [x] + [c(b) for b in bodies[1:]], files=web)
    say(rc == 0 and rc2 == 1 and "every round, fix-check and E2E comment posted after it" in out2,
        "[R] a separate E2E comment after an edited round: the ✗ edited line names it too (%s)" % out2.replace("\n", " | ")[:300])

    # after round 3 as after any other: a defect fixed in a later commit that a passing fix check covers is green
    bad, good = c(fx % o1 + dfx), c(fx % H + ok)
    fixed = "fixed defect: the empty list still passes the gate (fix check %s at %s), settled by %s"
    case("a defect fix check, a fix commit, a passing fix check of it: green, naming the defect and both checks", 0,
         [fixed % (bad["url"], o1, good["url"]), "review ok: %s pins the head %s" % (good["url"], H),
          "rounds ok: rounds=3 cap=3 fix-check=2"], three + [bad, good], absent=("✗",))
    case("…then a fourth round: round-cap", 1, [cap(4, no4)], three + [bad, good, c(rv % (H, 4) + why)], absent=("rounds ok",))
    case("…then another defect: open", 1, [LAST], three + [bad, good, c(fx % H + dfx)], absent=("rounds ok",))
    x = c(fx % H + ok, u=later)
    case("…the passing fix check edited: red", 1, [ed(x)], three + [bad, x])
    last = c(fx % o1 + dfx)
    case("…the fix not checked: the defect is open", 1, [opened(none, o1)], three + [last], absent=("rounds ok",))
    for label, chain in [("defect, defect, pass", [fx % o1 + dfx, fx % o2 + dfx, fx % H + ok]),
                         ("defect, pass, defect, pass", [fx % o1 + dfx, fx % o2 + ok, fx % o3 + dfx, fx % H + ok])]:
        chain = [c(b) for b in chain]
        case("%s, a fix commit after each defect: green, each defect named" % label, 0,
             [fixed % (x["url"], E.pinned(x, "SHA:")[0], chain[-1]["url"]) for x in chain if "defect:" in x["body"]], three + chain, absent=("✗",))
        x = [x for x in chain if "defect:" in x["body"]][-1]
        at = E.pinned(x, "SHA:")[0]
        case("%s, nothing changed since the last defect: open" % label, 1, [opened(same, at, N[0] - x["id"])], three + chain, unchanged=(at,))
    # no change of the PR's own since the defect's commit: nothing is fixed, whichever of the two commits holds the defect
    for label, chain, at in [("the pass on a head that only merges the base", [fx % o1 + dfx, fx % H + ok], o1),
                             ("the defect on that head, the pass on the older commit", [fx % H + dfx, fx % o1 + ok], H)]:
        chain = [c(b) for b in chain]
        case("a defect with no change of the PR's own since, %s: open" % label, 1, [opened(same, at, 1)], three + chain,
             absent=("rounds ok",), carry={o1: ("p" * 40, "")}, unchanged=(at,))
    lane, why_not = E.fixed_round3({"head": H, "comments": three + [bad, good]}, plain)
    say(why_not is None and lane == {"defect": bad["url"], "what": "the empty list still passes the gate", "at": o1, "fix": H,
                                     "passed": good["url"]},
        "[R] …fixed_round3 names the defect, its words, the fix commit and the passing fix check (%r %r)" % (lane, why_not))
    # …the lane of kit:owner-merge for a repository with an older copy of the gate is this one chain, as before
    for label, chain, rc_want, why_want in [
            ("the passing fix check pins another commit than the head, not carried", [c(fx % o1 + dfx), c(fx % o3 + ok)], 1,
             "the passing fix check https://example.invalid/c/%d pins %s, not the head %s, and no carry-over was read" % (N[0], o3, H)),
            ("the defect and the pass on the same commit", [c(fx % H + dfx), c(fx % H + ok)], 1,
             "the passing fix check pins the same commit %s as the defect: no fix commit" % H),
            ("the second fix check finds a defect too", [c(fx % o1 + dfx), c(fx % H + dfx)], 1,
             "the second fix check https://example.invalid/c/%d is not a pass" % N[0]),
            ("a pass, then a defect", [c(fx % o1 + ok), c(fx % H + dfx)], 1,
             "the first fix check https://example.invalid/c/%d names no reached defect" % (N[0] - 1)),
            ("a defect with no reach first", [c(fx % o1 + "\nFix check: defect: the empty list still passes"), c(fx % H + ok)], 0,
             "the first fix check https://example.invalid/c/%d names no reached defect" % (N[0] - 1)),
            ("three fix checks", [c(fx % o1 + dfx), c(fx % o2 + ok), c(fx % H + ok)], 0,
             "3 fix check(s) after round 3, not a defect then a pass"),
            ("the fixed chain with the defect fix check edited", [c(fx % o1 + dfx, u=later), c(fx % H + ok)], 1,
             "an edited round or fix-check comment: https://example.invalid/c/%d" % (N[0] - 1))]:
        ch = three + chain
        rc, out = run(E, plain, ch, carry={o2: ("p" * 40, "")})
        lane, why_not = E.fixed_round3({"head": H, "comments": ch}, plain)
        say(rc == rc_want and lane is None and why_not == why_want,
            "[R] %s: rc %d, no lane (%s) (%s)" % (label, rc_want, why_not, out.replace("\n", " | ")[:200]))
    # a head that adds only clean merges of the base since the passing fix check (carried) stays green; one that does not is red
    ch = three + [bad, c(fx % o2 + ok)]
    rc, out = run(E, plain, ch, carry={o2: ("p" * 40, "")})
    say(rc == 0 and fixed % (bad["url"], o1, ch[-1]["url"]) in out.split("\n") and "✗" not in out,
        "[R] the passing fix check carried to the head (only merges of the base since): green, naming the defect (%s)"
        % out.replace("\n", " | ")[:300])
    lane, why_not = E.fixed_round3({"head": H, "comments": ch, "carry": lambda s: ("p" * 40, "") if s == o2 else (None, "no")}, plain)
    say(why_not is None and lane and lane["fix"] == o2 and lane["passed"] == ch[-1]["url"],
        "[R] …fixed_round3 names the fix-checked commit as the fix commit (%r %r)" % (lane, why_not))
    own = "the head adds commits of its own since %s (%s)" % (o2[:12], "9" * 12)
    rc, out = run(E, plain, ch, carry={o2: (None, own)})
    lane, why_not = E.fixed_round3({"head": H, "comments": ch, "carry": lambda s: (None, own)}, plain)
    say(rc == 1 and own in out and "review ok" not in out and lane is None and
        why_not == "the passing fix check %s pins %s, not the head %s, and %s" % (ch[-1]["url"], o2, H, own),
        "[R] …a head with a commit of its own since the passing fix check: the review is red, no lane (%s)" % why_not)
    # what kit:owner-merge may sign where an older copy of the gate is red on the fixed chain: nothing else may be red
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
    # the card names one defect, so another that is still open refuses the lane
    ch = [c(r1), c(r2), c(fx2 % o2 + dfx), c(r3), c(fx % o1 + dfx), c(fx % H + ok)]
    lane, why_not = E.owner_lane(dict(f, files=[], comments=ch), plain)
    say(lane is not None, "[R] owner_lane: an earlier defect settled by a later commit: the lane (%s)" % why_not)
    for label, chain in [("an earlier defect of round 3, round 3 posted again after it", [r1, r2, fx % o2 + dfx, r3, fx % o1 + dfx, fx % H + ok]),
                         ("a defect that names no round, before round 1", ["SHA: %s — fix check" % o2 + dfx, r1, r2, r3, fx % o1 + dfx, fx % H + ok]),
                         ("an earlier defect on the head", [r1, r2, fx2 % H + dfx, r3, fx % o1 + dfx, fx % H + ok]),
                         ("a fix check with no verdict between the two", [r1, r2, r3, fx % o1 + dfx, fx % o2, fx % H + ok]),
                         ("a pass an older copy reads as round 4", [r1, r2, r3, fx % o1 + dfx, "SHA: %s — review round 4, fix check" % H + ok]),
                         ("a defect with a short SHA", [r1, r2, short(fx2 % o2 + dfx, o2), r3, fx % o1 + dfx, fx % H + ok])]:
        lane, why_not = E.owner_lane(dict(f, files=[], comments=[c(b) for b in chain]), plain)
        say(lane is None and "the fix check https://example.invalid/c/" in (why_not or ""), "[R] owner_lane: %s: no lane, naming it (%s)" % (label, why_not))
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
    say(rc == 1 and note in lines and any(x.startswith("✗ reach-missing: rounds=3") for x in lines) and not any("round-stop" in x for x in lines),
        "[R] history 136: its fix check names a defect with no reach: reach-missing, not the round-stop that opened a follow-up PR (%s)"
        % " | ".join(lines)[:300])
    r138 = [c(pin("dca34496852d3a7609d6cc7f56f2100ce8a60229", "review round 1 (vòng 1, ngữ cảnh mới, Opus, ghim head)")),
            c(pin("303bcf5830a3436c90aaa44aab5f6059af49b98f", "review round 2 (vòng 2, ngữ cảnh mới, Opus, ghim head)")),
            c(pin(h138, "review round 3 (vòng 3, vòng cuối, ngữ cảnh mới, Opus, ghim head)") +
              "\n\nRound 2 defect: a file linked into the thu/ of another app whose project folder is linked out of agents_root was "
              "opened and its values printed\nHardening: would be real if: a person links a file into another app's thu/")]
    rc, lines = E.decide({"head": h138, "files": [], "capped": False, "base": "main", "comments": r138,
                          "carry": lambda s: (None, "differ")}, plain)
    say(rc == 0 and note in lines,
        "[R] history 138: round 3 had no reached defect of round 2: a note, green (%s)" % " | ".join(lines)[:300])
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
    say(rc == 0 and note in lines,
        "[R] …the same round 3 with no reach: a note, green (%s)" % " | ".join(lines)[:300])

    # real git: a fix commit after round 2 that fixes only what round 2 found is covered by a passing fix check, and by round 3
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
    say(rc == 0 and "rounds ok: rounds=3 cap=3" in lines,
        "[R] real git: …round 3 with its reason posted after it is green (%s)" % " | ".join(lines)[:300])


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
    un = lambda head, sha: E.carry_fn(r, "main", head).unchanged(sha)          # noqa: E731
    say(un(merged, ev) and un(merged, merged), "[C] unchanged: only a clean merge of the base since, or the head itself")
    say(un(reverted, ev), "[C] unchanged: commits of the PR's own that cancel out")
    say(not un(ws, ev) and not un(evil, ev), "[C] unchanged: not after a change of the PR's own, in a commit or slipped into a merge")
    say(un(merged, "f" * 40), "[C] unchanged: a commit that cannot be read proves no change")
    git(r, "reset", "-q", "--hard", merged)
    git(r, "commit", "-q", "--allow-empty", "-m", "start CI again")
    say(un(git(r, "rev-parse", "HEAD"), ev), "[C] unchanged: an empty commit")
    # a clean merge of a base that changed a line beside the PR's own moves its patch-id: still no change of the PR's own
    git(r, "checkout", "-q", "main")
    commit(r, "near.txt", "a\nb\nc\nd\ne\nf\n", "a file")
    commit(r, "lib/twin.txt", "0\n" + block + "0\n" + block + "0\n", "two identical blocks")
    git(r, "checkout", "-q", "-B", "near", "main")
    near = commit(r, "near.txt", "a\nb\nc\nd\ne\nF\n", "the PR's line")
    git(r, "checkout", "-q", "main")
    commit(r, "near.txt", "a\nb\nC\nd\ne\nf\n", "the base's line, in the PR's context")
    git(r, "checkout", "-q", "near")
    git(r, "merge", "-q", "--no-edit", "main")
    shifted = git(r, "rev-parse", "HEAD")
    say(E.carry_fn(r, "main", shifted)(near)[0] is None and un(shifted, near),
        "[C] unchanged: a clean merge that only moves the context, where evidence does not carry")
    git(r, "commit", "-q", "--allow-empty", "-m", "start CI again")
    say(un(git(r, "rev-parse", "HEAD"), near), "[C] unchanged: that merge, then an empty commit")
    commit(r, "near.txt", "a\nb\nC\nd\ne\nfixed\n", "the fix")
    say(not un(git(r, "rev-parse", "HEAD"), near), "[C] unchanged: not after that merge, then a fix")
    git(r, "checkout", "-q", "-B", "near", near)
    git(r, "rebase", "-q", "main")
    say(un(git(r, "rev-parse", "HEAD"), near), "[C] unchanged: a rebase on that base, the defect's commit no ancestor of the head")
    git(r, "checkout", "-q", "-B", "near", near)
    bad = commit(r, "near.txt", "a\nb\nc\nd\ne\nF\nbug\n", "a commit with the defect")
    say(not un(near, bad), "[C] unchanged: not when the branch dropped the defect's commit")
    lone = commit(r, "lib/twin.txt", first, "a check in the wrong block")
    right = commit(r, "lib/twin.txt", "0\n" + block + "0\n1\n2\n3\nCHECK\n4\n5\n6\n0\n", "the check moved to the right one")
    say(not un(right, lone), "[C] unchanged: not when the fix moved a line to another block")
    # the head and the defect's commit on different bases, either one the newer
    say(un(near, shifted), "[C] unchanged: the branch put back on the commit before a merge of the base")
    git(r, "checkout", "-q", "-B", "late", "main")
    late = commit(r, "own.txt", "bug\n", "the PR's file")
    git(r, "rebase", "-q", "--onto", "main~1", "main")
    say(un(git(r, "rev-parse", "HEAD"), late), "[C] unchanged: a rebase onto an older commit of the base")
    # the base made the PR's own change, then changed that line again: merged one by one it is clean, in one go it conflicts
    git(r, "checkout", "-q", "-B", "step", "main")
    step = commit(r, "near.txt", "a\nb\nC\nd\ne\nF\n", "the PR's line again")
    git(r, "checkout", "-q", "main")
    commit(r, "near.txt", "a\nb\nC\nd\ne\nF\n", "the base makes the same change")
    git(r, "checkout", "-q", "step")
    git(r, "merge", "-q", "--no-edit", "main")
    git(r, "checkout", "-q", "main")
    commit(r, "near.txt", "a\nb\nC\nd\ne\nG\n", "the base changes it once more")
    git(r, "checkout", "-q", "step")
    git(r, "merge", "-q", "--no-edit", "main")
    say(un(git(r, "rev-parse", "HEAD"), step), "[C] unchanged: two clean merges of the base that conflict as one")
    git(r, "commit", "-q", "--allow-empty", "-m", "start CI again")
    say(un(git(r, "rev-parse", "HEAD"), step), "[C] unchanged: those merges, then an empty commit")
    # both parents of a merge commit of the base, merged one by one: two merge bases
    git(r, "checkout", "-q", "-b", "side", "main~1")
    git(r, "checkout", "-q", "-B", "two", "main~1")
    git(r, "checkout", "-q", "side")
    commit(r, "side.txt", "side\n", "a side of the base")
    git(r, "checkout", "-q", "two")
    two = commit(r, "two.txt", "bug\n", "the PR's file")
    git(r, "checkout", "-q", "main")
    git(r, "merge", "-q", "--no-edit", "side")
    git(r, "checkout", "-q", "two")
    git(r, "merge", "-q", "--no-edit", "main^1")
    git(r, "merge", "-q", "--no-edit", "main^2")
    say(un(git(r, "rev-parse", "HEAD"), two), "[C] unchanged: both sides of a merge of the base, merged one by one")
    # the base renamed the directory of the PR's new file, and the PR moved the file there: git's merge of the defect's commit
    # conflicts, but the tree it leaves already holds the move
    git(r, "checkout", "-q", "main")
    commit(r, "old/a.txt", "a\n", "a directory")
    git(r, "checkout", "-q", "-B", "moves", "main")
    dead = commit(r, "old/c.txt", "c\n", "the PR's file in it")
    git(r, "checkout", "-q", "main")
    git(r, "mv", "old", "new")
    git(r, "commit", "-q", "-m", "the base renames the directory")
    git(r, "checkout", "-q", "moves")
    os.makedirs(os.path.join(r, "new"), exist_ok=True)
    git(r, "mv", "old/c.txt", "new/c.txt")
    git(r, "commit", "-q", "-m", "the fix: the file in the new directory")
    git(r, "merge", "-q", "--no-edit", "main")
    say(not un(git(r, "rev-parse", "HEAD"), dead), "[C] unchanged: not after a fix that git's conflicted merge would guess")
    git(r, "checkout", "-q", "pr")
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
