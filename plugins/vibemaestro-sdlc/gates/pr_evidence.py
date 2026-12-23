#!/usr/bin/env python3
"""Gate: the PR carries an AI review pinned to its CURRENT head and, when it changes UI paths, E2E evidence pinned to it too.

Evidence lives in PR comments (the round comments the rule pr-body-shape asks for). A comment counts when:
  - its author's association is OWNER, MEMBER or COLLABORATOR (anyone can comment on a public PR), or its author is the bot
    account of the App `evidence.trusted_app` names (read at the BASE): login `<slug>[bot]`, type Bot, and posted through
    that App (`performed_via_github_app.slug`). No user login can hold `[` or `]`, and GitHub writes all three from the token
    that posted; the last one alone is not enough, as a person posting through the App with their own token carries it too;
  - after fenced code blocks and HTML comments are removed (gate_common.strip_fences), its first line is `tokens.round_comment_prefix`
    followed by a full 40-hex SHA: `SHA: <sha> — review round 2 (fresh-context Opus)`. A short SHA never counts.
What a counted comment can hold:
  - an AI review: its first line also holds the word `review` and a round number (`commits.round_pattern`);
  - a fix check: its first line holds `fix check` and not the word `review`, and a verdict line `Fix check: pass` or
    `Fix check: defect: <what>; reach: <reach>` (in Vietnamese "Kiem sua: dat" / "Kiem sua: con loi: <what>; tam voi: <reach>" with
    their accents);
  - an E2E line: `E2E pass`, or `E2E not run: <reason>`, or the same line in Vietnamese ("khong chay" with its accents: the regex below spells it with escapes) with a reason of at least 15 characters.
Rounds (rule before-ready item 9): every counted AI review pinned to a full SHA is one round, in posting order, whatever number
it writes (a short SHA is no round and no fix check). The cap is
3: a fourth is `✗ round-cap`, and the third needs a line `Round 2 defect: <what>; reach: <reach>` (or "Loi vong 2: <what>; tam voi:
<reach>" with their accents) whose reason and reach each have at least 15 visible characters, else `✗ round-cap` too (rule
before-ready item 9, the reach bar: 15 characters prove a reach is written, not that it is right). A fix check posted after the
last round stands in for a review of the fix: it is not a round, and one posted before a round (or before any round) is ignored.
After round 1 or 2 only the first fix check after the round counts, and only when it and every later one pass; any other is
ignored and stops nothing, as a next round is still allowed. After the third, a second one, or one with a verdict line that is neither a pass (`pass`,
then nothing or words) nor a defect line with no reach, is `✗ round-stop`; one whose only other verdicts are defect lines with no
reach is `✗ reach-missing`, which stops nothing. A second fix check that passes the head
(or a commit that carries over to it, as below) after a first that found a reached defect at another commit stays `✗ round-stop`,
named a fixed round-3 defect (fixed_round3):
kit:owner-merge accepts that one with the owner's signature. A counted round or fix check (full SHA) whose `updated_at` differs from
its `created_at` (GitHub's own fields) is `✗ edited`: such a comment is never edited, only deleted and posted again. Within the cap the gate prints `rounds ok: rounds=<n> cap=3` (` fix-check=1` after the fix check). The two red lines read
`✗ round-cap: ` / `✗ round-stop: `, then `rounds=<n> cap=3 head=<sha>`, then the reason in brackets; under GitHub Actions
(GITHUB_ACTIONS=true) each is also printed as an error annotation with the same fields, for a watcher reading the check run. What
the gate cannot see: a round comment deleted since (the API lists the comments that are left), and a repository that does not run it.
For each kind the newest such comment (by when it was posted) decides; a counted fix check is the review kind's. It passes when its SHA is the head, or when it carries over: the
SHA is an ancestor of the head, every commit after it that is not on the base is a clean merge (no conflict resolved by hand), and `git diff $(git merge-base <base>
<sha>) <sha> | git patch-id --verbatim` is the same non-empty id at the SHA and at the head (a pure merge of the base,
whitespace counted). Any change of the PR's own after the evidence is a new head that needs evidence of its own.

E2E is asked only when a changed path (a renamed file's old path included) matches a glob of `evidence.ui_paths`, read at the BASE
(`--config-ref`); null means the repo has no UI. A file list at the API's cap (3000 files) counts as touching UI.

`evidence.exempt` (read at the BASE; null, or {app, paths}) passes a PR with no evidence at all only when: its author is the bot of
that App (login `<slug>[bot]`, type Bot; when GitHub records an App on the PR, it is that App: it records none for a PR an
installation token opens); every changed file is changed in place (no add, remove or rename) under a glob of `paths`; and each
file's whole patch is one `-` line and one `+` line that set an image (IMAGE_LINE: `newTag: <tag>`, `digest: sha256:<64 hex>`, or
`image: <ref>` naming the same image with another tag or digest), the same key and indent on both lines, nothing after the
value. It judges who opened the PR, not who pushes to its branch. A missing app or empty paths exempts nothing and prints nothing;
otherwise a PR that is not exempt gets one `not exempt:` line naming the condition that failed, then today's checks.

This checks a declaration pinned to the head, not who wrote the review: a member can still post a comment without having reviewed.

    pr_evidence.py --pr N --repo OWNER/NAME --head SHA --base REF --base-ref NAME --config-ref REF [--cwd DIR]
        the head and the base name come from the run's event (a re-run replays it); the base ref is what the PR's own changes
        are measured against (origin/<base>)
    pr_evidence.py --facts FILE [--config-ref REF] [--cwd DIR]      the same decision on recorded facts (tests): JSON {head, files,
                                                                     capped, comments, base, carry: {sha: [patch-id, why]},
                                                                     author, author_type, author_app}
Exit codes: 0 pass, 1 red, 2 could not conclude, 64 bad usage, 65 invalid config. Standard library only, Python 3.8+.
"""
import json
import os
import re
import subprocess
import sys
import unicodedata

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gate_common as gc  # noqa: E402
import messages  # noqa: E402  (found beside sdlc_config.py, where gate_common put it on the path)

TRUSTED = ("OWNER", "MEMBER", "COLLABORATOR")
FILES_CAP = 3000
MIN_REASON = 15
E2E_PASS = re.compile(r"^ {0,3}E2E pass(?![\w/?-])", re.M | re.I)
E2E_SKIP = re.compile(r"^ {0,3}E2E (?:kh\u00f4ng ch\u1ea1y|not run):[ \t]*(.*)$", re.M | re.I)
ROUND_CAP = 3
ROUND2_DEFECT = re.compile(r"^ {0,3}(?:Round 2 defect|L\u1ed7i v\u00f2ng 2):[ \t]*(.*)$", re.M | re.I)
FIX_VERDICT = re.compile(r"^ {0,3}(?:Fix check|Ki\u1ec3m s\u1eeda):[ \t]*(.*?)[ \t]*$", re.M | re.I)
FIX_PASS = re.compile(r"(?:pass|\u0111\u1ea1t)(?![\w/?-])", re.I)     # a pass, then nothing or words after it, as `E2E pass`
FIX_DEFECT = re.compile(r"(?:defect|c\u00f2n l\u1ed7i):", re.I)
REACH = re.compile(r"(?<!\w)(?:reach|t\u1ea7m v\u1edbi):", re.I)
REACH_HINT = "reach: <who writes the input, with what, through which entry>"
NAME = "pr-evidence"
TAG = r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}"
DIGEST = r"sha256:[0-9a-f]{64}"
COMPONENT = r"[a-z0-9]+(?:(?:[._]|__|-+)[a-z0-9]+)*"
HOST = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*(?::[0-9]+)?"
IMAGE_LINE = re.compile(r"""(?P<pre>[ \t]*(?:-[ \t]+)?)(?P<key>newTag|digest|image):[ \t]+(?P<q>["']?)(?P<val>[^"'\s#]+)(?P=q)[ \t]*""")
IMAGE_VALUE = {"newTag": re.compile(TAG), "digest": re.compile(DIGEST),
               "image": re.compile(r"(?P<name>(?:%s/)?%s(?:/%s)*)(?P<tag>:%s)?(?P<digest>@%s)?" % (HOST, COMPONENT, COMPONENT, TAG, DIGEST))}


def say(text):
    sys.stdout.write("%s: %s\n" % (NAME, text))


SCRIPT = re.compile(r"<script\b.*?(?:</script\s*>|\Z)", re.I | re.S)   # GitHub renders nothing of a script element


def visible(body):
    """The text a reader sees: line ends as LF, NFC, script elements, fenced blocks and HTML comments removed."""
    text = unicodedata.normalize("NFC", (body or "").replace("\r\n", "\n").replace("\r", "\n"))
    return gc.strip_fences(SCRIPT.sub(lambda m: "\n" * m.group(0).count("\n"), text))


def first_line(body):
    for ln in visible(body).split("\n"):
        if ln.strip():
            return ln.strip()
    return ""


def pinned(c, prefix):
    """(full sha or None, short sha or None) of a comment's first line."""
    ln = first_line(c.get("body"))
    if not ln.startswith(prefix):
        return None, None
    rest = ln[len(prefix):].lstrip()
    m = re.match(r"([0-9a-fA-F]{40})\b", rest)
    if m:
        return m.group(1).lower(), None
    m = re.match(r"([0-9a-fA-F]{7,39})\b", rest)
    return None, (m.group(1).lower() if m else None)


def is_review(c, cfg):
    ln = first_line(c.get("body"))
    plain = gc.sdlc_config.round_plain(ln)
    return bool(re.search(r"\breview\b", plain, re.I)) and bool(re.search(cfg["commits"]["round_pattern"], plain))


def is_fix_check(c):
    plain = gc.sdlc_config.round_plain(first_line(c.get("body")))
    return bool(re.search(r"\bfix check\b", plain)) and not re.search(r"\breview\b", plain)


def reached(text):
    """(what, reach) of a defect line, split at the first `reach:` (or its Vietnamese label) with 15 visible characters on each side,
    so a reach may quote the label; with none such, at the last label; the reach is empty when there is no label."""
    ms = list(REACH.finditer(text))
    for m in ms:
        if reason_len(text[:m.start()]) >= MIN_REASON and reason_len(text[m.end():]) >= MIN_REASON:
            return text[:m.start()], text[m.end():]
    return (text, "") if not ms else (text[:ms[-1].start()], text[ms[-1].end():])


def round2_defect(c):
    """'reached' when round 3 names a defect of round 2 with its reach (each part 15 visible characters or more), 'bare' when it
    names one with no reach, None when it names none."""
    found = None
    for m in ROUND2_DEFECT.finditer(visible(c.get("body"))):
        what, reach = reached(m.group(1))
        if reason_len(what) >= MIN_REASON:
            if reason_len(reach) >= MIN_REASON:
                return "reached"
            found = "bare"
    return found


def fix_verdict(c):
    """'pass' when every verdict line of a fix check is a pass, and it has one; 'bare' when the rest are defect lines with no
    reach (15 visible characters after `reach:`), which stop nothing; else 'defect' (a reached defect, a line that is neither,
    or no verdict line)."""
    found = [m.group(1) for m in FIX_VERDICT.finditer(visible(c.get("body")))]
    rest = [v for v in found if not FIX_PASS.match(v)]
    if not found:
        return "defect"
    if not rest:
        return "pass"
    if all(FIX_DEFECT.match(v) and reason_len(reached(v)[1]) < MIN_REASON for v in rest):
        return "bare"
    return "defect"


def annotation(line):
    """The GitHub Actions error annotation of a round-cap or round-stop line (its data escaped as the runner reads it)."""
    kind, _sep, rest = line[2:].partition(": ")
    return "::error title=pr-evidence %s::%s" % (kind, rest.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A"))


def e2e_of(c):
    """None, ('pass', ''), or ('skip', reason) for the E2E line of a comment (the last one in it wins)."""
    text = visible(c.get("body"))
    found = []
    for m in E2E_PASS.finditer(text):
        found.append((m.start(), ("pass", "")))
    for m in E2E_SKIP.finditer(text):
        found.append((m.start(), ("skip", m.group(1).strip())))
    return max(found)[1] if found else None


def reason_len(reason):
    """The characters of a reason a reader sees: no spaces and no format characters (a zero-width space is not a reason)."""
    return sum(1 for ch in reason if not ch.isspace() and unicodedata.category(ch) != "Cf")


def app_posted(c, app):
    """True when the comment was posted by the bot account of the App `app` itself (Bot `<app>[bot]`, through `app`)."""
    return (bool(app) and c.get("author_type") == "Bot" and (c.get("app") or "").lower() == app
            and (c.get("author") or "").lower() == app + "[bot]")


def image_change(patch):
    """(key, None) when a file's whole patch is one changed image line, else (None, why)."""
    if patch is None:
        return None, "no patch (binary or too large), so a one-line image change cannot be proved"
    body = [ln for ln in patch.split("\n") if not ln.startswith("\\")]      # `\ No newline at end of file` is no line
    minus = [i for i, ln in enumerate(body) if ln.startswith("-")]
    plus = [i for i, ln in enumerate(body) if ln.startswith("+")]
    if len(minus) != 1 or len(plus) != 1:
        return None, "removes %d line(s) and adds %d, not one changed line" % (len(minus), len(plus))
    # newTag and digest name no image: only the place of the line ties it to one, so the new line replaces the old in place
    if plus[0] != minus[0] + 1 or sum(1 for ln in body if ln.startswith("@@")) != 1:
        return None, "the added line does not replace the removed one in place (one hunk, '+' right after '-')"
    added = body[plus[0]][1:]
    old, new = IMAGE_LINE.fullmatch(body[minus[0]][1:]), IMAGE_LINE.fullmatch(added)
    if not old or not new or old.group("pre", "key") != new.group("pre", "key"):
        return None, "the changed line is not the same newTag, digest or image key on both sides: %s" % added.strip()[:80]
    key = new.group("key")
    vo, vn = IMAGE_VALUE[key].fullmatch(old.group("val")), IMAGE_VALUE[key].fullmatch(new.group("val"))
    bare_null = not new.group("q") and new.group("val") in ("~", "null", "Null", "NULL")    # YAML reads it as no tag at all
    if not vo or not vn or bare_null or old.group("val") == new.group("val"):
        return None, "the %s value is not a new %s: %s" % (key, "image reference" if key == "image" else key, added.strip()[:80])
    if key == "image" and (vo.group("name") != vn.group("name") or not (vn.group("tag") or vn.group("digest"))):
        return None, "the image line names another image or no tag or digest: %s" % added.strip()[:80]
    return key, None


def exempt(facts, cfg):
    """None when evidence.exempt names no App or no path; else (True, what passed it) or (False, the condition that failed)."""
    ex = cfg["evidence"].get("exempt") or {}
    app, globs = ex.get("app"), ex.get("paths") or []
    if not app or not globs:
        return None
    bot, author, via = app + "[bot]", facts.get("author") or "", facts.get("author_app")
    if facts.get("author_type") != "Bot" or author.lower() != bot:
        return False, "the PR's author is %s (%s), not the Bot %s of evidence.exempt.app" % (
            author or "unknown", facts.get("author_type") or "type unknown", bot)
    if via and via.lower() != app:
        return False, "the PR was opened through the App %s, not %s" % (via, app)
    files = facts.get("files") or []
    if facts.get("capped") or not files:
        return False, "the PR's file list is %s" % ("cut at the API's cap" if files else "empty")
    keys = []
    for f in files:
        p = f.get("filename") or ""
        if f.get("status") != "modified" or f.get("previous_filename"):
            return False, "%s is %s: only a file changed in place counts" % (p, f.get("status") or "of unknown status")
        if not any(gc.sdlc_config.glob_match(g, p) for g in globs):
            return False, "%s is outside evidence.exempt.paths" % p
        key, why = image_change(f.get("patch"))
        if why:
            return False, "%s: %s" % (p, why)
        keys.append(key)
    return True, "opened by %s; %d file(s) under evidence.exempt.paths, each one changed image line (%s); no evidence asked" % (
        bot, len(files), ", ".join(sorted(set(keys))))


def ui_hits(files, capped, globs):
    if globs is None:
        return None
    if capped:
        return ["(%d files or more: the list is cut, counted as UI)" % FILES_CAP]
    hits = []
    for f in files:
        for p in (f.get("filename"), f.get("previous_filename")):
            if p and any(gc.sdlc_config.glob_match(g, p) for g in globs):
                hits.append(p)
                break
    return hits


def edited(c):
    """GitHub's own record of an edit: the comment's updated_at differs from its created_at (no field: not edited)."""
    return bool(c.get("updated_at")) and c.get("updated_at") != c.get("created_at")


def chain(facts, cfg):
    """(trusted [(c, full sha, short sha)] in posting order, ignored, rounds, the fix checks posted after the last round (round 3
    when there are more), edited: the
    rounds and fix checks pinned to a full SHA whose text was changed after it was posted)."""
    prefix, app = cfg["tokens"]["round_comment_prefix"], cfg["evidence"].get("trusted_app")
    trusted, ignored = [], []
    for c in sorted(facts.get("comments") or [], key=lambda c: (c.get("created_at") or "", c.get("id") or 0)):
        sha, short = pinned(c, prefix)
        if sha is None and short is None:
            continue
        if c.get("association") not in TRUSTED and not app_posted(c, app):
            ignored.append(c)
            continue
        trusted.append((c, sha, short))
    # only a comment pinned to a full SHA is a round or a fix check (a short one is judged below, and re-posting it costs nothing)
    rounds = [c for c, sha, _short in trusted if sha and is_review(c, cfg)]
    last = rounds[min(len(rounds), ROUND_CAP) - 1] if rounds else None
    pos = next((i for i, t in enumerate(trusted) if t[0] is last), len(trusted))
    after = [(c, sha) for c, sha, _short in trusted[pos + 1:] if sha and is_fix_check(c)]
    eds = [c for c, sha, _short in trusted if sha and (is_review(c, cfg) or is_fix_check(c)) and edited(c)]
    return trusted, ignored, rounds, after, eds


def defect_of(c):
    """The first reached defect line of a fix check (its what, printable, without `;(),"`: it is quoted on the owner's card and
    must not read as the card's own fields), or None."""
    for v in FIX_VERDICT.finditer(visible(c.get("body"))):
        if FIX_DEFECT.match(v.group(1)):
            what, reach = reached(FIX_DEFECT.sub("", v.group(1), count=1))
            if reason_len(reach) >= MIN_REASON and reason_len(what) >= MIN_REASON:
                what = "".join(" " if ch in ';(),"' else ch for ch in what if ch.isprintable())
                return " ".join(what.split())[:160]
    return None


def fixed_round3(facts, cfg):
    """The one round-stop kit:owner-merge accepts with the owner's signature: round 3 names its reached round-2 defect, then
    exactly two fix checks follow, the first a reached defect at one SHA, the second a pass pinned to another SHA that is the head
    or carries over to it (the head adds only clean merges of the base: `carry`), and no round or fix check was edited. (lane, None) with lane {defect, what, at, fix, passed}, or (None, why it is not that chain)."""
    head = (facts.get("head") or "").lower()
    _t, _i, rounds, after, eds = chain(facts, cfg)
    if eds:
        return None, "an edited round or fix-check comment: %s" % eds[0].get("url")
    if len(rounds) != ROUND_CAP or round2_defect(rounds[-1]) != "reached":
        return None, "round 3 with a reached round-2 defect is not the last round (rounds=%d)" % len(rounds)
    if len(after) != 2:
        return None, "%d fix check(s) after round 3, not a defect then a pass" % len(after)
    (bad, at), (good, fix) = after
    what = defect_of(bad)
    if fix_verdict(bad) != "defect" or not what:
        return None, "the first fix check %s names no reached defect" % bad.get("url")
    if fix_verdict(good) != "pass":
        return None, "the second fix check %s is not a pass" % good.get("url")
    carried = (head, "") if fix == head else facts.get("carry", lambda s: (None, "no carry-over was read"))(fix)
    if not carried[0]:
        return None, "the passing fix check %s pins %s, not the head %s, and %s" % (good.get("url"), fix, head, carried[1])
    if fix == at:
        return None, "the passing fix check pins the same commit %s as the defect: no fix commit" % at
    return {"defect": bad.get("url"), "what": what, "at": at, "fix": fix, "passed": good.get("url")}, None


def owner_lane(facts, cfg):
    """fixed_round3, and the round-stop it names is the only red line of the whole gate on these facts (no missing E2E, no stale
    review): what kit:owner-merge may put on the owner's card. (lane, None) or (None, why)."""
    lane, why = fixed_round3(facts, cfg)
    if not lane:
        return None, why
    other = [ln for ln in decide(facts, cfg)[1] if ln.startswith("✗ ") and not
             (ln.startswith("✗ round-stop: ") and "(a fixed round-3 defect: " in ln)]
    return (None, "pr-evidence is red for more than the fixed round-stop: %s" % other[0][:300]) if other else (lane, None)


def decide(facts, cfg):
    """(rc, lines). `facts`: head, files, capped, comments [{url, author, author_type, app, association, body, created_at, id}], base (its name, for
    messages), carry(sha) -> (patch-id or None, why): the shared patch-id when evidence at `sha` carries over to the head."""
    head = (facts.get("head") or "").lower()
    if not re.fullmatch(r"[0-9a-f]{40}", head):
        raise gc.Infra("the PR's head SHA is unknown")
    prefix = cfg["tokens"]["round_comment_prefix"]
    lines, red = [], False
    app = cfg["evidence"].get("trusted_app")
    if facts.get("base_moved"):
        return gc.RED, ["✗ base: %s" % facts["base_moved"]]
    ex = exempt(facts, cfg)
    if ex and ex[0]:
        return gc.OK, ["exempt: " + ex[1]]
    if ex:
        lines.append("not exempt: " + ex[1])
    trusted, ignored, rounds, after, eds = chain(facts, cfg)
    for c in ignored:
        why = ""
        if c.get("author_type") == "Bot" or c.get("app"):
            why = ("; of an App, only the bot of evidence.trusted_app counts: %s[bot], posted through %s" % (app, app) if app else
                   "; evidence.trusted_app is not set, so no App counts")
        lines.append("ignored: %s (author %s is %s%s)" % (c.get("url"), c.get("author"), c.get("association"), why))
    base = facts.get("base") or "the base"
    n = len(rounds)
    posted = [c for c, _sha in after]     # the fix checks posted after the last round
    # before round 3 a next round is still allowed: only the first fix check counts, when it and every later one pass; else that round
    after = posted if n >= ROUND_CAP else posted[:1] if all(fix_verdict(c) == "pass" for c in posted) else []
    counted, seen = set(id(c) for c in after), 0
    for c, sha, _short in trusted:
        seen += bool(sha and is_review(c, cfg))
        if sha and is_fix_check(c) and id(c) not in counted:
            # from round 3 on, every earlier fix check is named as coming before round 3
            lines.append("fix check ignored: %s comes before round %d" % (c.get("url"), ROUND_CAP if n >= ROUND_CAP else seen + 1) if seen < n or not n else
                         "fix check ignored: %s is not a first fix check after round %d with no fix check failing: round %d reviews the fix"
                         % (c.get("url"), n, n + 1))
    tail = "rounds=%d cap=%d head=%s" % (n, ROUND_CAP, head)
    stop, lane = None, fixed_round3(facts, cfg)[0] if len(after) > 1 else None
    if n > ROUND_CAP:
        stop = "✗ round-cap: %s (no round %d: the cap is %d)" % (tail, ROUND_CAP + 1, ROUND_CAP)
    elif n == ROUND_CAP and round2_defect(rounds[-1]) is None:
        stop = "✗ round-cap: %s (round 3 names no defect of round 2: add a line \"Round 2 defect: <what>; %s\")" % (tail, REACH_HINT)
    elif n == ROUND_CAP and round2_defect(rounds[-1]) == "bare":
        stop = ("✗ round-cap: %s (round 3 names no reached defect of round 2: add \"%s\" to the line \"Round 2 defect: <what>\")"
                % (tail, REACH_HINT))
    elif lane:
        stop = ("✗ round-stop: %s (a fixed round-3 defect: the fix check %s found one at %s, the fix check %s passes the fix commit: "
                "the PR stops; the owner may merge it through kit:owner-merge)" % (tail, lane["defect"], lane["at"], lane["passed"]))
    elif len(after) > 1:
        stop = "✗ round-stop: %s (a second fix check: the PR stops for the coordinator)" % tail
    elif after and fix_verdict(after[0]) == "defect":
        stop = "✗ round-stop: %s (the fix check found a defect: the PR stops for the coordinator)" % tail
    elif after and fix_verdict(after[0]) == "bare":
        stop = ("✗ reach-missing: %s (the fix check names a defect with no reach: the reviewer deletes it and posts a new one whose line "
                "adds \"reach: …\", or whose verdict is \"Fix check: pass\" with the finding as a hardening note)" % tail)
    # what to post next when no review pins the head, by the rounds already counted
    fix = ("" if posted or not n else " Or, when the head only fixes what round %d found, one fix check: first line \"%s %s — fix "
           "check of round %d\"." % (n, prefix, head, n))
    if n < ROUND_CAP - 1:
        nxt = "Review the head again and post its round comment." + fix
    elif n == ROUND_CAP - 1:
        nxt = ("Post round 3 on the head: first line \"%s %s — review round 3 (<model>)\" and a line \"Round 2 defect: <what>; %s\" "
               "naming the defect of round 2 it re-checks (or the one its fix check found)." % (prefix, head, REACH_HINT)) + fix
    elif n == ROUND_CAP and not after:
        nxt = ("" if round2_defect(rounds[-1]) == "reached" else
               "First delete the comment of round 3 and post a new one with the line \"Round 2 defect: <what>; %s\" (an edited "
               "round comment is red). " % REACH_HINT)
        nxt += ("Post one fix check on the head, not a round: first line \"%s %s — fix check of round 3\", then \"Fix check: pass\" or "
               "\"Fix check: defect: <what>; %s\"; there is no round 4." % (prefix, head, REACH_HINT))
    else:
        nxt = "The cap is spent (no round 4, one fix check after round 3): the PR stops for the coordinator."

    def judge(kind, pick, missing, fix):
        nonlocal red
        cands = [(c, sha, short) for c, sha, short in trusted if pick(c)]
        if not cands:
            red = True
            lines.append("✗ %s: %s" % (kind, missing))
            return None
        c, sha, short = cands[-1]
        if sha is None:
            red = True
            lines.append("✗ %s: %s starts \"%s %s\"; only the full 40-hex head counts (rule pr-body-shape)" % (kind, c.get("url"), prefix, short))
            return None
        if sha == head:
            return c, "pins the head %s" % head
        pid, why = facts["carry"](sha)
        if pid:
            return c, "carried from %s: the PR's own changes are identical (patch-id %s), the head adds only merges of %s" % (sha, pid[:12], base)
        red = True
        lines.append("✗ %s: the latest %s (%s) pins %s; the head is %s, and %s. %s" % (kind, "AI-review comment" if kind == "review" else
                                                                                      "E2E line", c.get("url"), sha, head, why, fix))
        return None

    got = judge("review", lambda c: is_review(c, cfg) or id(c) in counted,
                "no AI-review comment pins the head %s. After a fresh-context review of this head, post a comment whose first line is "
                "\"%s %s — review round N (<model>)\"." % (head, prefix, head),
                nxt)
    if got:
        lines.append("review ok: %s %s" % (got[0].get("url"), got[1]))
    if stop:
        red = True
        lines.append(stop)
    else:
        lines.append("rounds ok: rounds=%d cap=%d%s" % (n, ROUND_CAP, " fix-check=1" if after else ""))
    for c in eds:
        red = True
        lines.append("✗ edited: %s (created %s, updated %s): a round or fix-check comment is never edited; delete it and post a new "
                     "one (deleting one to hide a defect breaks rule before-ready item 9)" % (c.get("url"), c.get("created_at"),
                                                                                             c.get("updated_at")))
    hits = ui_hits(facts.get("files") or [], facts.get("capped"), cfg["evidence"]["ui_paths"])
    if hits is None:
        lines.append("e2e not required: evidence.ui_paths is not set")
    elif not hits:
        lines.append("e2e not required: no changed path matches evidence.ui_paths")
    else:
        shown = ", ".join(hits[:3]) + (", +%d more" % (len(hits) - 3) if len(hits) > 3 else "")
        got = judge("e2e", lambda c: e2e_of(c) is not None,
                    messages.text("pe.e2e_missing", cfg["language"], shown, head),
                    "Run E2E on the head, or state why not, in a comment pinned to it.")
        if got:
            kind, reason = e2e_of(got[0])
            if kind == "skip" and reason_len(reason) < MIN_REASON:
                red = True
                lines.append(messages.text("pe.e2e_short", cfg["language"], MIN_REASON, got[0].get("url")))
            else:
                lines.append("e2e ok: %s (%s) %s" % (got[0].get("url"), "pass" if kind == "pass" else "not run: " + reason, got[1]))
    return (gc.RED if red else gc.OK), lines


# ── the real facts ───────────────────────────────────────────────────────────────────────────────────────────────────────
def gh_json(args):
    try:
        p = subprocess.run(["gh"] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise gc.Infra("gh could not run: %s" % e)
    if p.returncode != 0:
        raise gc.Infra("gh %s failed: %s" % (args[1] if len(args) > 1 else "", p.stderr.decode("utf-8", "replace").strip()[:160]))
    try:
        return json.loads(p.stdout.decode("utf-8", "replace"))
    except ValueError:
        raise gc.Infra("gh printed no JSON")


def pages(path):
    """Every item of a paginated list (`--paginate --slurp` gives a list of pages)."""
    data = gh_json(["api", "--paginate", "--slurp", path])
    if not isinstance(data, list) or not all(isinstance(p, list) for p in data):
        raise gc.Infra("gh api %s did not print pages of a list" % path.split("?")[0])
    return [x for p in data for x in p]


def carry_fn(cwd, base, head):
    """carry(sha) -> (patch-id or None, why). Evidence pinned to `sha` carries over to `head` only when `sha` is an ancestor of the
    head, every commit between them that is not on the base is a merge, each such merge is the clean merge of its two parents
    (no conflict resolved by hand, no edit), and `git diff $(git merge-base base X) X | git patch-id --verbatim` (whitespace
    counts) is the same non-empty id for both: the head adds merges of the base and nothing of its own."""
    ids, cache = {}, {}

    def pid(sha):
        if sha in ids:
            return ids[sha]
        rc, mb, _err = gc.git(["merge-base", base, sha], cwd)
        rc2, diff, _err = gc.git(["diff", "--binary", mb.strip(), sha], cwd, binary=True) if rc == 0 and mb.strip() else (1, b"", "")
        if rc2 != 0 or not diff:
            ids[sha] = None
            return None
        p = subprocess.run(["git", "patch-id", "--verbatim"], input=diff, cwd=cwd, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE)
        out = p.stdout.decode("ascii", "replace").split()
        ids[sha] = out[0] if p.returncode == 0 and out else None
        return ids[sha]

    def unclean_merge(sha):
        """None when every merge after `sha` is a clean merge of its two parents (its tree is what `git merge-tree` makes of
        them), else why: a conflict resolution or an edit in a merge can move the PR's own change unseen by a patch-id."""
        rc, merges, _err = gc.git(["rev-list", "--merges", "%s..%s" % (sha, head), "--not", base], cwd)
        if rc != 0:
            return "the merges after %s cannot be listed" % sha[:12]
        for m in merges.split():
            rc, parents, _err = gc.git(["rev-list", "--parents", "-n", "1", m], cwd)
            ps = parents.split()[1:]
            if rc != 0:
                return "the merge %s cannot be read" % m[:12]
            if len(ps) != 2:
                return "the merge %s has %d parents: only a two-parent merge of the base carries evidence" % (m[:12], len(ps))
            rc, tree, _err = gc.git(["merge-tree", "--write-tree", "--no-messages", ps[0], ps[1]], cwd)
            mine = gc.git(["rev-parse", m + "^{tree}"], cwd)[1].strip()
            if rc != 0 or tree.split()[:1] != [mine]:
                return ("the merge %s is not a clean merge of its parents (a conflict resolution, an edit, or a git without "
                        "merge-tree --write-tree): the evidence does not carry over it" % m[:12])
        return None

    def carry(sha):
        if sha in cache:
            return cache[sha]
        if gc.git(["cat-file", "-e", sha + "^{commit}"], cwd)[0] != 0:
            gc.git(["fetch", "--no-tags", "-q", "origin", sha], cwd)
        if gc.git(["merge-base", "--is-ancestor", sha, head], cwd)[0] != 0:
            res = (None, "%s is not an ancestor of the head (not fetched, or rewritten since)" % sha[:12])
        else:
            rc, own, _err = gc.git(["rev-list", "--no-merges", "%s..%s" % (sha, head), "--not", base], cwd)
            mine, theirs = pid(sha), pid(head)
            dirty = None if rc != 0 or own.strip() else unclean_merge(sha)
            if rc != 0 or own.strip():
                res = (None, "the head adds commits of its own since %s (%s)" % (sha[:12], ", ".join(x[:12] for x in own.split()[:3])))
            elif dirty:
                res = (None, dirty)
            elif not mine or not theirs:
                res = (None, "the PR's own changes cannot be read at %s" % (sha[:12] if not mine else "the head"))
            elif mine != theirs:
                res = (None, "the PR's own changes differ since then (patch-id %s → %s)" % (mine[:12], theirs[:12]))
            else:
                res = (mine, "")
        cache[sha] = res
        return res
    return carry


def live_facts(pr, repo, base, cwd, head, base_name, exempt_set=False):
    """The facts of the PR, for the head and base the run's event names (a re-run replays its event: it must not judge another
    head, or read the config of a base the PR has left)."""
    data = gh_json(["api", "repos/%s/pulls/%s" % (repo, pr)])
    live_base = ((data.get("base") or {}).get("ref") or "") if isinstance(data, dict) else ""
    moved = None
    if base_name and live_base != base_name:
        moved = ("this run read the config and the gate of %s, but the PR's base is now %s: the run of the new base's event decides"
                 % (base_name, live_base or "unknown"))
    files = pages("repos/%s/pulls/%s/files?per_page=100" % (repo, pr))
    comments = pages("repos/%s/issues/%s/comments?per_page=100" % (repo, pr))
    user = (data.get("user") or {}) if isinstance(data, dict) else {}
    issue = gh_json(["api", "repos/%s/issues/%s" % (repo, pr)]) if exempt_set else {}
    via = (issue.get("performed_via_github_app") or {}).get("slug") if isinstance(issue, dict) else None
    return {"author": user.get("login"), "author_type": user.get("type"), "author_app": via,
            "head": head, "files": files, "capped": len(files) >= FILES_CAP, "carry": carry_fn(cwd, base, head),
            "base": base_name or base, "base_moved": moved,
            "comments": comment_facts(comments)}


def comment_facts(comments):
    """The facts of the issue comments the API lists (kit:owner-merge reads them the same way)."""
    return [{"url": c.get("html_url"), "author": (c.get("user") or {}).get("login"), "id": c.get("id"),
             "author_type": (c.get("user") or {}).get("type"), "app": (c.get("performed_via_github_app") or {}).get("slug"),
             "association": c.get("author_association"), "body": c.get("body") or "",
             "created_at": c.get("created_at"), "updated_at": c.get("updated_at")} for c in comments if isinstance(c, dict)]


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    opts, i = {}, 0
    while i < len(argv):
        k = argv[i]
        if k in ("--pr", "--repo", "--config-ref", "--base", "--cwd", "--facts", "--head", "--base-ref") and i + 1 < len(argv):
            opts[k], i = argv[i + 1], i + 2
        else:
            opts = None
            break
    live = opts is not None and all(k in opts for k in ("--pr", "--repo", "--base", "--head")) and "--facts" not in opts
    if opts is None or not (live or ("--facts" in opts and not any(k in opts for k in ("--pr", "--repo", "--base")))):
        sys.stderr.write("usage: pr_evidence.py --pr N --repo OWNER/NAME --base REF --head SHA [--base-ref NAME] [--config-ref REF] [--cwd DIR] | "
                         "--facts FILE [--config-ref REF] [--cwd DIR]\n")
        return gc.USAGE
    cwd = opts.get("--cwd", ".")
    cfg = gc.load_config(cwd, opts.get("--config-ref"))
    if live:
        ex = cfg["evidence"].get("exempt") or {}
        facts = live_facts(opts["--pr"], opts["--repo"], opts["--base"], cwd, opts["--head"].lower(), opts.get("--base-ref"),
                           bool(ex.get("app") and ex.get("paths")))
    else:
        try:
            with open(opts["--facts"], encoding="utf-8") as f:
                facts = json.load(f)
        except (OSError, ValueError) as e:
            raise gc.Infra("cannot read the facts: %s" % e.__class__.__name__)
        carries = facts.get("carry") or {}
        facts["carry"] = lambda sha: tuple(carries.get(sha) or (None, "not carried in these facts"))
    rc, lines = decide(facts, cfg)
    for ln in lines:
        say(ln)
        if os.environ.get("GITHUB_ACTIONS") == "true" and ln.startswith(("✗ round-cap: ", "✗ round-stop: ")):
            sys.stdout.write(annotation(ln) + "\n")
    return rc


if __name__ == "__main__":
    sys.exit(gc.run_gate(NAME, main))
