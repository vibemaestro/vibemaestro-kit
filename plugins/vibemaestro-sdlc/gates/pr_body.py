#!/usr/bin/env python3
"""Gate: the body of a PR stays short: a cap on its characters, on its summary and on its evidence.

The limits (config `pr.body.*`, ON by default, `0` turns one off):

  pr.body.max_chars            the body, in characters: CRLF read as LF, leading and trailing whitespace removed (3000)
  pr.body.summary_max_lines    the summary section, in non-empty lines (10)
  pr.body.evidence_max_lines   the evidence section, in non-empty lines (30)
  pr.body.tail_max_chars       the tail section, in characters (4000)

The tail section is a block written verbatim at the end of the body (`open_pr.py --tail-file` puts it there): it starts at a line that
is only `<!-- pr-body:tail -->`, outside a code fence and an HTML comment block, and runs to the next heading of the body shape or the
end of the body. Its characters (each non-empty line stripped, plus one per line, the marker's line included) count toward
`tail_max_chars` only: neither toward `max_chars` nor toward the lines of any section. A marker twice counts as the sum of its parts.

Sections are found by the headings `tokens.summary_heading` and `tokens.evidence_heading`. A heading is an ATX heading of any level
(its closing `#` sequence is not part of its words), a setext one or an `<h1>`..`<h6>` line, outside a code fence. Its words are
normalised: tags, every Unicode format character (category Cf) and the blank-rendering fillers removed, every kind of space read as
one space, NFC, case folded. The summary and evidence headings match leniently: the normalised words equal the token or start with
it followed by a non-letter, after any symbols, numbers or brackets before the first letter (`## 2. Summary (round 2)`). The criteria
and flow headings must match exactly, so `### Flow diagram` is a line of the section it is in. A line inside an HTML comment block
(a line that starts with `<!--`, up to the line with `-->`) is never a heading. A section runs to the next heading that matches one
of the four tokens of the body shape (summary, criteria, evidence, flow) or the end of the body; a sub-heading of the author's own
does not end it. A section found twice counts as the sum of its parts. Lines are the non-empty ones, without the heading itself,
without a line that is only a code-fence delimiter and without the note `open_pr.py` puts as the first line of an evidence that
starts with `tokens.not_run`. The flow and criteria sections, and the lines above the summary, count toward the total only. A body
without a heading has nothing to count lines on, and is judged on what it has.

Threat model: the gate guards honest writers who are fallible, not an author who hides text on purpose; the 3000-character total and
the tail section's own cap are the hard bound on every body (a marker an author moves up takes the lines after it out of the
summary and evidence counts, into that cap). The fillers and format characters are removed because they appear by accident (a pasted zero-width
space), which is as far as this goes: a heading obfuscated on purpose (variation selectors or HTML entities as the space, a heading
inside a blockquote, an emphasis mark split inside the word) is not detected, and its lines may leave a section count.

A story's PR (its head branch starts with `branch.intent_prefix`; its intent is the one `kb_plan.intent_of_branch` finds at the base,
else at the PR head, and says `type: story` at either) also carries its story's ACs, those of that intent at the head when it is still
a story with ACs there, else those at the base: red when the `tokens.criteria_heading` section is missing, when an AC has no
`- [ ] AC<n>` line, or when a ticked line's AC id (or a code span of that line) is nowhere in the evidence section. Whether the command proves the AC is the review's to judge. In CI the job checks out the base: the gate fetches
`refs/pull/<N>/head` when the head commit is not there, and only reads its git objects. Task and bug PRs are judged as before. The
check needs the kit's story parser beside the gate (the plugin, or a repo that vendored kb-check); a vendored copy without it prints a
WARNING that the ACs were not checked and judges the rest as before.

A closing keyword GitHub links (close, fix, resolve and their -s/-d forms, any case, an optional colon; then `#N`, `GH-N`,
`owner/repo#N` or the issue's URL; also inside an HTML comment, never inside a code fence or a code span) aimed at an issue whose
intent (`kb/intent/*.md` with `issue: N`) says `type: story` at the base or at the head is red: a story's PR writes `Part of #N`,
and the story closes by hand once its intent says `status: done` and `kb.py check` is green. `owner/repo#N` and the URL count only
for the repository `--repo` names (so not under `--body-file`).

`check_body(body, cfg)` returns the violations (a list of strings); `open_pr.py` calls it on the body it built.

Use:
    pr_body.py --pr N [--repo OWNER/NAME]      read the CURRENT body through `gh` (CI; a body rewritten with `gh pr edit` is read too)
    pr_body.py --body-file F                   check a file (`-`: stdin): the command to run before `gh pr edit --body-file F`
        [--branch B]                           the PR's head branch: a story's ACs are checked against its intent at B
        [--config-ref REF]                     read .vibemaestro/sdlc.json at this git ref (CI: the base) instead of the working tree
        [--cwd DIR]

rc 0 pass, 1 red (each violation printed), 2 could not conclude (`gh` failed, the file cannot be read: never green), 64 usage,
65 invalid config. A red here is a signal on the PR (a repo may not make it a required check); it is not a merge blocker by itself.
Standard library only.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata

try:
    import gate_common as gc
except ImportError as e:     # a partial vendored copy must not read as "red" (a traceback exits 1)
    sys.stderr.write("%s: could not conclude: %s\n" % ("pr_body.py", e))
    sys.exit(2)

# a fence opens at up to 3 spaces of indent, or after a list marker (`- ```), and then the fence and its content are indented
_FENCE_OPEN = re.compile(r"^(?: {0,3}|[ \t]*(?:(?:[-*+]|\d{1,9}[.)])[ \t]+)+)(`{3,}|~{3,})(.*)$")
_COMMENT_START = re.compile(r"^ {0,3}<!--")      # an HTML comment BLOCK: a `<!--` in the middle of a line is plain text
_ATX = re.compile(r"^ {0,3}#{1,6}(?:[ \t]+(.*))?$")
_HTML_H = re.compile(r"^ {0,3}<h[1-6][^>]*>(.*?)(?:</h[1-6]>.*)?$", re.I)
_SETEXT_UNDERLINE = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")
_TAG = re.compile(r"<[^>]*>")
# characters a reader does not see in a word: every Unicode format character (category Cf: zero-width, bidi marks, soft hyphen, BOM,
# tag characters) and the fillers that render blank
_FORMAT = "Cf"
_FILLERS = "\u034f\u115f\u1160\u3164\uffa0"
# the token key of each section the body shape has, in the order of the shape; only the first and the third are measured
SECTIONS = ("summary_heading", "criteria_heading", "evidence_heading", "flow_heading")
MEASURED = ("summary_heading", "evidence_heading")
TAIL_MARK = "<!-- pr-body:tail -->"     # opens the tail section (`tail` in what `sections` returns)


def _unclose(text):
    """`text` without the optional closing sequence of an ATX heading (spaces then `#`s at the end), in linear time."""
    t = text.rstrip(" \t")
    k = len(t)
    while k and t[k - 1] == "#":
        k -= 1
    return t[:k].rstrip(" \t") if k < len(t) and (k == 0 or t[k - 1] in " \t") else t


def _clean(text, lenient):
    """The words of a heading: tags and invisible characters removed, every kind of space read as one space, NFC, case folded;
    `lenient` also drops the symbols, numbers, brackets and emphasis marks before the first letter (`## 1. Summary`)."""
    seen = "".join(ch for ch in _TAG.sub("", text) if unicodedata.category(ch) != _FORMAT and ch not in _FILLERS)
    t = " ".join(unicodedata.normalize("NFC", seen).split())
    k = 0
    while lenient and k < len(t) and not t[k].isalpha():
        k += 1
    return t[k:].casefold()


def _heading_text(line, nxt):
    """(text, setext) of the heading `line` starts, or None. `nxt` is the next line, for the setext form."""
    line = line.rstrip()
    m = _ATX.match(line) or _HTML_H.match(line)
    if m:
        return _unclose(m.group(1) or ""), False
    if line.strip() and nxt is not None and _SETEXT_UNDERLINE.match(nxt) and not line.startswith(("    ", "\t")):
        return line, True
    return None


def _kind(text, tokens):
    """The section key whose heading token `text` equals or starts with (the longest token wins), else None. The summary and
    evidence tokens match leniently (a prefix, symbols or numbers before the first letter: `## 2. Run evidence (round 2)`), because an
    honest writer decorates them; the criteria and flow tokens must match exactly, so that a sub-heading such as `### Flow diagram`
    does not end a section."""
    best = None
    for key in SECTIONS:
        lenient = key in MEASURED
        t, tok = _clean(text, lenient), _clean(tokens[key], lenient)
        if tok and (t == tok or (lenient and t.startswith(tok) and not t[len(tok)].isalnum())):
            if best is None or len(tok) > best[0]:
                best = (len(tok), key)
    return best[1] if best else None


def sections(body, tokens):
    """{key: [(line, hidden)]} of the four sections of `body` and of its tail section, key `tail` (only the keys found), each
    non-empty line stripped, `hidden` when it sits in a code fence or an HTML comment block (a line of the section it is in, never a
    heading: GitHub does not render it); fence delimiters and the note `open_pr.py` adds as the first line of an evidence that starts
    with `tokens.not_run` (the kit's own line, and only that one) are left out."""
    lines = body.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    found = {}
    note = tokens.get("not_run_note", "").strip()
    fence = cur = None
    comment = note_open = False
    i = 0

    def count(text, hidden=True):
        nonlocal note_open
        t = text.strip()
        if not t or cur is None:
            return
        if note_open:
            note_open = False
            if t == note:
                return
        found[cur].append((t, hidden))

    while i < len(lines):
        ln = lines[i]
        i += 1
        if fence:
            if re.match(r"^[ \t]*%s{%d,}[ \t]*$" % (re.escape(fence[0]), len(fence)), ln):
                fence = None
            else:
                count(ln)
            continue
        if comment:
            count(ln)
            comment = "-->" not in ln
            continue
        if ln.strip() == TAIL_MARK:
            cur, note_open = "tail", False
            found.setdefault(cur, [])
            count(ln)
            continue
        m = _COMMENT_START.match(ln)
        if m:
            count(ln)
            comment = "-->" not in ln[m.end() - 2:]      # `<!-->` is a comment that ends where it starts
            continue
        m = _FENCE_OPEN.match(ln)
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = m.group(1)
            continue
        h = _heading_text(ln, lines[i] if i < len(lines) else None)
        if h is not None:
            kind = _kind(h[0], tokens)
            if kind:
                cur, note_open = kind, kind == "evidence_heading"
                found.setdefault(kind, [])
                i += 1 if h[1] else 0      # the underline of a setext heading is part of it
                continue
        count(ln, False)
    return found


def check_body(body, cfg):
    """The violations of the limits `cfg["pr"]["body"]` for `body`: a list of strings, empty when the body is within them. Pure."""
    lim, tokens = cfg["pr"]["body"], cfg["tokens"]
    body = body or ""
    out = []
    found = sections(body, tokens)
    tail = sum(len(t) + 1 for t, _h in found.get("tail", []))
    n = len(body.replace("\r\n", "\n").strip()) - tail
    if lim["max_chars"] and n > lim["max_chars"]:
        out.append("the body is %d characters%s, over pr.body.max_chars (%d)" % (n, " less its tail section" if tail else "", lim["max_chars"]))
    for key, limit_key in (("summary_heading", "summary_max_lines"), ("evidence_heading", "evidence_max_lines")):
        k = len(found.get(key, []))
        if lim[limit_key] and k > lim[limit_key]:
            out.append("the `%s` section has %d non-empty lines, over pr.body.%s (%d)" % (tokens[key], k, limit_key, lim[limit_key]))
    if lim["tail_max_chars"] and tail > lim["tail_max_chars"]:
        out.append("the tail section has %d characters, over pr.body.tail_max_chars (%d)" % (tail, lim["tail_max_chars"]))
    return out


_AC_LINE = re.compile(r"^[-*+][ \t]+\[([ xX])\][ \t]+(?:\*\*)?AC(\d+)(?!\d)")
_CODE_SPAN = re.compile(r"`([^`]+)`")


def ac_problems(body, tokens, ids):
    """The violations of a story's PR body for the AC ids of its story: no criteria section; an AC with no `- [ ] AC<n>` line; a
    ticked AC whose id (as a word: `test_ac2` names AC2, `AC12` does not name AC1) or a code span of its own line is nowhere in the
    evidence section. Lines of the criteria section inside a fence or a comment do not count. Pure."""
    found = sections(body or "", tokens)
    head = tokens["criteria_heading"]
    if "criteria_heading" not in found:
        return ["no `%s` section: a story's PR carries one line per AC of its story; add it with:\n%s"
                % (head, "\n".join("      - [ ] AC%s <its text>" % n for n in ids))]
    ev = "\n".join(t for t, _h in found.get("evidence_heading", []))
    out, seen = [], set()
    for t, hidden in found["criteria_heading"]:
        m = None if hidden else _AC_LINE.match(t)
        if not m:
            continue
        seen.add(m.group(2))
        named = re.search(r"(?<![A-Za-z0-9])AC%s(?!\d)" % m.group(2), ev, re.I)
        if m.group(1) != " " and not named and not any(sp.strip() and sp in ev for sp in _CODE_SPAN.findall(t)):
            out.append("AC%s is ticked and the `%s` section names neither AC%s nor a command of its line: untick it, or put the "
                       "command that proves it, with its output, in the evidence" % (m.group(2), tokens["evidence_heading"], m.group(2)))
    out[:0] = ["AC%s of the story has no line in `%s`: add `- [ ] AC%s <its text>`" % (n, head, n) for n in ids if n not in seen]
    return out


# a closing keyword and the issue it names: `#N`, `GH-N`, `owner/repo#N` (group 2) or the issue's URL (group 3); the number is group 4
_CLOSING = re.compile(r"(?<![\w-])(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?[ \t]+(?:#|gh-|([\w.-]+/[\w.-]+)#"
                      r"|https?://[^/\s]+/([\w.-]+/[\w.-]+)/issues/)(\d+)(?![\w-])", re.I)


def closing_refs(body, repo=""):
    """[(text, number)] of each closing keyword in `body` that names an issue of this repository: `#N`, `GH-N`, or `owner/repo#N`
    and the URL when `repo` names that repository. Lines in a code fence and code spans are left out; an HTML comment is not. Pure."""
    out, fence = [], None
    for ln in (body or "").replace("\r\n", "\n").split("\n"):
        if fence:
            if re.match(r"^[ \t]*%s{%d,}[ \t]*$" % (re.escape(fence[0]), len(fence)), ln):
                fence = None
            continue
        m = _FENCE_OPEN.match(ln)
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = m.group(1)
            continue
        for k in _CLOSING.finditer(re.sub(r"`[^`]+`", "\0", ln)):
            other = k.group(1) or k.group(2)
            if other is None or (repo and other.lower() == repo.lower()):
                out.append((k.group(0), k.group(3)))
    return out


def story_closes(body, root, refs, repo=""):
    """The violations of `body` closing an issue whose intent says `type: story` at one of `refs` (None: the working tree)."""
    found = closing_refs(body, repo)
    nums = sorted(set(n for _k, n in found))
    stories = {}
    for ref in refs if nums else ():
        rc, out, err = gc.git(["grep", "-l", "-E", "-e", "^issue:[[:space:]]*[\"']?(%s)[\"']?[[:space:]]*$" % "|".join(nums)]
                              + ([ref] if ref else ["--untracked"]) + ["--", "kb/intent/"], root)
        if rc not in (0, 1):
            raise gc.Infra("cannot search kb/intent%s: %s" % (" at " + ref if ref else "", err[:120]))
        for rel in filter(None, out.split("\n")):
            rel = rel[len(ref) + 1:] if ref else rel          # `git grep <ref>` prints `<ref>:<path>`
            m = re.match(r"---\n(.*?)\n---", (gc.read_at(root, ref, rel) or "").replace("\r\n", "\n"), re.S)
            fm = {k: v.strip("'\"") for k, v in re.findall(r"^([\w-]+):[ \t]*(.*?)[ \t]*$", m.group(1), re.M)} if m else {}
            if fm.get("type") == "story" and fm.get("issue") in nums:
                stories.setdefault(fm["issue"], rel)
    return ["`%s` would close #%s, a story (%s says `type: story`): write `Part of #%s`; a story closes by hand once its intent "
            "says `status: done` and `kb.py check` is green" % (k, n, stories[n], n) for k, n in found if n in stories]


def story_parser():
    """(kb_index, kb_plan, shapes): the kit's story parser, beside the gate in the plugin and in a repo that vendored kb-check; None
    in a vendored copy without it (a default install does not carry the kb modules)."""
    try:
        import kb_index
        import kb_plan
        from kb_parts.domain import shapes
    except ImportError:
        return None
    if not hasattr(kb_plan, "key_candidates"):      # an older vendored kb-check set: no parser this gate can use
        return None
    return kb_index, kb_plan, shapes


def story_ids(root, ref, rest, parser, base_ref=None):
    """The AC ids of the story whose PR has head branch `<intent prefix><rest>` at commit `ref`, or None when it is not a story's
    PR or its story has no AC. The intent is the one `kb_plan.intent_of_branch` finds at `base_ref`, else at `ref` (a story new in
    the PR); the ids are those of that path at `ref` when it is a story with ACs there, else those at `base_ref`: a PR does not
    leave the check by changing the type, emptying the ACs, deleting or renaming the intent, or adding a file that wins the lookup.
    Reads git objects only."""
    kb_index, kb_plan, shapes = parser

    def find(at):
        rc, out, err = gc.git(["ls-tree", "--name-only", at, "--", "kb/intent/"], root)
        if rc != 0:
            raise gc.Infra("cannot list kb/intent at %s: %s" % (at, err[:120]))
        names = out.split("\n")
        with tempfile.TemporaryDirectory() as tmp:      # only the files intent_of_branch may open, as they are at `at`
            os.makedirs(os.path.join(tmp, "kb", "intent"))
            for p in set(n for n in names if n == "kb/intent/%s.md" % rest) | set(kb_plan.key_candidates(names, rest)):
                with open(os.path.join(tmp, *p.split("/")), "w", encoding="utf-8") as f:
                    f.write(gc.read_at(root, at, p) or "")
            return kb_plan.intent_of_branch(tmp, rest)

    rel = (find(base_ref) if base_ref else None) or find(ref)     # the base's intent keeps its path: a file the head adds is not it
    if not rel:
        return None

    def ids_at(at):
        t = gc.read_at(root, at, rel)
        return shapes.story_ac_ids(t) if t and kb_index.front_block(t.split("\n"))[0].get("type") == "story" else []

    return ids_at(ref) or (ids_at(base_ref) if base_ref else []) or None


def head_commit(root, pr, sha):
    """Make the PR's head commit `sha` readable here: CI checks out the base, so fetch `refs/pull/<pr>/head` when it is not."""
    if not gc.ref_ok(sha, root):
        # --depth only where the clone is shallow already (CI): on a full clone it would make the repository shallow
        shallow = gc.git(["rev-parse", "--is-shallow-repository"], root)[1].strip() == "true"
        gc.git(["fetch", "--quiet", "--no-tags"] + (["--depth=1"] if shallow else []) + ["origin", "refs/pull/%s/head" % pr], root)
        if not gc.ref_ok(sha, root):
            raise gc.Infra("the head %s of #%s cannot be read (fetch failed, or the head moved: run again)" % (sha[:12], pr))
    return sha


def report(violations, cfg):
    """The text printed for a red: each violation on its own line, then where the detail goes."""
    tk = cfg["tokens"]
    return ("\n".join("  - " + v for v in violations)
            + "\nKeep the body to the current state: what outlives the PR goes to a spec or a decision in kb/, what happened in a round goes "
              "in a comment that starts with `%s` and the head SHA. The limits are pr.body.max_chars, pr.body.summary_max_lines, "
              "pr.body.evidence_max_lines and pr.body.tail_max_chars in .vibemaestro/sdlc.json (0 turns one off)." % tk["round_comment_prefix"])


def _gh_body(pr, repo):
    args = ["gh", "pr", "view", pr] + (["-R", repo] if repo else []) + ["--json", "body,headRefName,headRefOid"]
    try:
        p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise gc.Infra("gh could not run: %s" % e)
    if p.returncode != 0:
        raise gc.Infra("gh pr view failed: %s" % p.stderr.decode("utf-8", "replace").strip()[:160])
    try:
        data = json.loads(p.stdout.decode("utf-8", "replace"))
    except ValueError:
        raise gc.Infra("gh pr view did not print JSON")
    if not isinstance(data, dict) or not isinstance(data.get("body"), (str, type(None))) or "body" not in data:
        raise gc.Infra("gh pr view printed no `body`")
    branch, sha = data.get("headRefName"), data.get("headRefOid")
    return data.get("body") or "", branch if isinstance(branch, str) else "", sha if isinstance(sha, str) else ""


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    pr = repo = ref = path = branch = None
    cwd = "."
    i = 0
    while i < len(argv):
        k = argv[i]
        if k in ("--pr", "--repo", "--config-ref", "--cwd", "--body-file", "--branch") and i + 1 < len(argv):
            v = argv[i + 1]
            if k == "--pr":
                pr = v
            elif k == "--repo":
                repo = v
            elif k == "--config-ref":
                ref = v
            elif k == "--body-file":
                path = v
            elif k == "--branch":
                branch = v
            else:
                cwd = v
            i += 2
        else:
            pr = False
            break
    if pr is False or (pr is None) == (path is None) or (repo and pr is None) or (branch is not None and pr is not None):
        sys.stderr.write("usage: pr_body.py (--pr N [--repo OWNER/NAME] | --body-file F|- [--branch B]) [--config-ref REF] [--cwd DIR]\n")
        return gc.USAGE
    cfg = gc.load_config(cwd, ref)
    if pr is not None:
        (body, branch, sha), what = _gh_body(pr, repo), "#%s" % pr
    elif path == "-":
        body, what = sys.stdin.buffer.read().decode("utf-8", "replace"), "stdin"
    else:
        try:
            with open(path, "rb") as f:
                body, what = f.read().decode("utf-8", "replace"), path
        except OSError as e:
            raise gc.Infra("cannot read %s: %s" % (path, e.__class__.__name__))
    violations = check_body(body, cfg)
    ids, prefix = None, cfg["branch"]["intent_prefix"]
    if (branch or "").startswith(prefix):
        parser = story_parser()
        if parser is None:
            print("WARNING %s: the story's ACs of %s were not checked: this copy of the gate has no story parser beside it. To get "
                  "the check, install the kb-check gate (install_gates.py --only kb-check), which copies it." % (what, branch))
        else:
            if pr is not None:
                head = head_commit(cwd, pr, sha)
            elif gc.ref_ok(branch, cwd):
                head = branch
            else:
                raise gc.Infra("--branch %s is not a branch here: its story cannot be read" % branch)
            ids = story_ids(cwd, head, branch[len(prefix):], parser, ref)
    acs = ac_problems(body, cfg["tokens"], ids) if ids is not None else []
    closes = []
    if closing_refs(body, repo):        # the head is fetched only when the body names an issue of this repository
        head = head_commit(cwd, pr, sha) if pr is not None else branch if branch and gc.ref_ok(branch, cwd) else None
        closes = story_closes(body, cwd, [ref] + ([head] if head else []), repo)
    if violations:
        print("FAIL %s: the body is over its cap\n%s" % (what, report(violations, cfg)))
    if acs:
        print("FAIL %s: the story's ACs (%s)\n%s" % (what, branch, "\n".join("  - " + v for v in acs)))
    if closes:
        print("FAIL %s: a closing keyword names a story\n%s" % (what, "\n".join("  - " + v for v in closes)))
    if violations or acs or closes:
        return gc.RED
    tail = sum(len(t) + 1 for t, _h in sections(body, cfg["tokens"]).get("tail", []))
    print("ok   %s: the body is within pr.body.* (%d characters%s)%s" % (what, len(body.replace("\r\n", "\n").strip()) - tail,
          ", and a tail section of %d" % tail if tail else "",
          "" if ids is None else "; the story's %d ACs each have a line, every tick named in the evidence" % len(ids)))
    return gc.OK


if __name__ == "__main__":
    sys.exit(gc.run_gate("pr-body", main))
