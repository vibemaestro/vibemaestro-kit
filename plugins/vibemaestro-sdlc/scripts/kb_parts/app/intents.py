"""The checks of an intent, a story and a spec: the card, the AC guard, the size of a document."""
import kb_index
import kb_plan as plans
import os
import re
import sdlc_config as C
import sys
import unicodedata
import vsdlc

from kb_parts.domain.scaffold import CARDS
from kb_parts.domain.shapes import (
    AC_ID_RX, CHARS_HINT_RX, EXAMPLE_WORDS, FENCE_RX, FOCUS_RX, INPUTS, ITEM_RX, JIRA_RX, KEY_RX, NOT_DOING_NONE,
    QUESTION_PARTS, SIZE_KINDS, SPEC_REQUIRED, SPEC_V2, SPEC_V2_MAX_CHARS, STORY_FILE_RX, STORY_LINE_RX, STORY_MAX_QUESTIONS,
    STORY_NEEDS, STORY_REASON, STORY_RED_CHARS, STORY_WARN_CHARS, WHEN_THEN_RX, _body, _front_len, _prose, card_items,
    code_word_warnings, criteria, has_command, has_quote, has_word, inputs_problems, owner_words,
    question_parts, quoted_words, spec_sections, story_ac_ids, story_ac_list, story_acs, story_chars, story_decisions, story_is_v2, story_items, story_leftovers,
    story_part, story_parts)
from kb_parts.app.repository import base_text, die, placeholder_marks


def spec_problems(text, sp=None, warn=None):
    """Danh sách lý do spec chưa đạt khuôn; rỗng = đạt HÌNH DẠNG (không kiểm nội dung đúng). `sp` = `tokens.spec` (tên mục,
    tiêu đề bằng chứng, dấu placeholder); mặc định của plugin khi không truyền. With a list `warn`, the problems of
    `## Inputs and failure cases` (missing, empty, malformed, misplaced) go there instead: a spec that already existed only warns."""
    sp = sp or C.defaults()["tokens"]["spec"]
    req, opt, crit, evidence = [sp[k] for k in SPEC_REQUIRED], sp["design"], sp["criteria"], sp["evidence"]
    secs = spec_sections(text)
    names = [n for n, _ in secs]
    out, inp = [], (warn if warn is not None else [])
    for n in req:
        if n not in names:
            out.append("section `## %s` is missing" % n)
        elif names.count(n) > 1:
            out.append("section `## %s` appears %d times" % (n, names.count(n)))
    near = [n for n in names if n != INPUTS and " ".join(n.rstrip(":. ").split()).casefold() == INPUTS.casefold()]
    for n in near:
        inp.append("section `## %s` must be written exactly `## %s` (one heading in every language)" % (n, INPUTS))
    if INPUTS not in names and not near:
        inp.append("section `## %s` is missing: a table of input or failure / expected behaviour / test between `## %s` and "
                   "`## %s`, or one line `none, because <reason>`" % (INPUTS, sp["out_of_scope"], crit))
    elif names.count(INPUTS) > 1:
        inp.append("section `## %s` appears %d times" % (INPUTS, names.count(INPUTS)))
    for n in names:
        if n not in req and n != opt and n != INPUTS and n not in near:
            out.append("unknown section `## %s`: only the five sections and `## %s` are accepted; a minor point goes in as `###` inside `## %s`"
                       % (n, opt, opt))
    known = [n for n in names if n in req or n == opt]
    want = [n for n in req if n in names] + ([opt] if opt in names else [])
    if not out and known != want:
        out.append("sections out of order: found `%s`, need `%s` (`## %s`, when present, comes AFTER the others)"
                   % (" > ".join(known), " > ".join(want), opt))
    if not out and names.count(INPUTS) == 1:
        i = names.index(INPUTS)
        if not (sp["out_of_scope"] in names[:i] and crit in names[i + 1:]):
            inp.append("section `## %s` is out of place: it comes after `## %s` and before `## %s`" % (INPUTS, sp["out_of_scope"], crit))
    for n, body in secs:
        if (n in req or n == opt) and not "".join(body).strip():
            out.append("section `## %s` is empty" % n)
    if names.count(INPUTS) == 1:
        inp.extend(inputs_problems(next(b for n, b in secs if n == INPUTS)))
    if warn is None:
        out.extend(inp)
    for mark in placeholder_marks(sp):
        left = text.count(mark)
        if left:
            out.append("%d `%s: …>` blank(s) still to fill" % (left, mark))
    body = next((b for n, b in secs if n == crit), None)
    if body is not None and "".join(body).strip():
        items = criteria(body)
        if not items:
            out.append("section `## %s` has no criterion: each criterion is a list item (`1. …`)" % crit)
        for i, it in enumerate(items, 1):
            if not has_command(it):
                out.append("criterion %d has no command: a criterion is a COMMAND + the expected result, the command in `…`" % i)
        if items and evidence not in items[-1]:
            out.append("the last criterion must be: the PR has a `## %s` section" % evidence)
    return out


def story_problems_v2(text):
    """(problems, warnings, shape) of a story in the v2 shape. Red, and few: a missing part (the As / I want / so that line,
    AC, out of scope), an AC list with no number or a number twice, more than 3 open questions. `shape`, red for
    a story new or changed in the change and a warning on an older one: an open question missing one of its four labelled parts or
    with one empty. Everything that could stop a reasonable story only warns: a why with no example, a recommendation with no
    reason, an AC not written as when … then, a short code word never explained, code, a file name or a command."""
    lines, first = story_part(text)
    parts = story_parts(lines)
    focus = kb_index.front_block((text or "").splitlines())[0].get("focus", "")
    out, warns, shape = [], [], []
    paras = re.split(r"\n\s*\n", unicodedata.normalize("NFC", _prose(lines).replace("**", "")).casefold())
    if not any(rx.search(p) for p in paras for rx in STORY_LINE_RX):
        out.append("the story has no As … I want … so that … line (in vi or en)")
    for key, name in STORY_NEEDS:
        if key not in parts:
            out.append("the story has no %s part: its label in vi or en as a heading, or in bold at the left margin, alone on its "
                       "line, as `**%s.**` or opening a paragraph" % (name, name))
        elif not "".join(ln for _i, ln in parts[key]).strip():
            out.append("the story's %s part is empty" % name)
    if "ac" in parts and "".join(ln for _i, ln in parts["ac"]).strip():
        nums = [n for n, _i in story_ac_list(parts)]
        if not any(nums):
            out.append("the story's AC are not numbered: each is a list item `1. …`, its number is its id (AC1)")
        for n in sorted(set(x for x in nums if x and nums.count(x) > 1), key=int):
            out.append("AC%s appears twice: number the AC once across the groups" % n)
    qs = [it for it in story_items(parts.get("questions", [])) if it[2].strip()]
    if len(qs) > STORY_MAX_QUESTIONS:
        out.append("the story asks %d questions: at most %d (an answer goes into the AC it changes, or into the spec)" % (len(qs), STORY_MAX_QUESTIONS))
    for k, (_n, i, it) in enumerate(qs, 1):
        got = question_parts(it)
        for key, name, _w in QUESTION_PARTS:
            if key not in got:
                shape.append("line %d: question %d has no `%s` part (a label opening its own line)" % (first + i + 1, k, name))
            elif not re.search(r"\w", got[key]):
                shape.append("line %d: question %d: its `%s` part is empty" % (first + i + 1, k, name))
        if re.search(r"\w", got.get("why", "")) and not has_word(got["why"], EXAMPLE_WORDS):
            warns.append("line %d: question %d: its why part gives no example" % (first + i + 1, k))
        if re.search(r"\w", got.get("recommend", "")) and not has_word(got["recommend"], STORY_REASON):
            warns.append("line %d: question %d: its recommendation gives no reason" % (first + i + 1, k))
    for (n, i), (_m, _j, it) in zip(story_ac_list(parts), story_items(parts.get("ac", []))):
        if not any(rx.search(unicodedata.normalize("NFC", _prose(it.split("\n"))).casefold()) for rx in WHEN_THEN_RX):
            warns.append("line %d: AC%s is not written as when … then" % (first + i + 1, n or "?"))
    warns += code_word_warnings(lines, first, set(story_ac_ids(text)), focus)
    fenced = False
    for i, ln in enumerate(lines):
        if FENCE_RX.match(ln):
            if not fenced:
                warns.append("line %d: a code block in the story: the owner reads no code" % (first + i + 1))
            fenced = not fenced
            continue
        if fenced:
            continue
        hits = STORY_FILE_RX.findall(ln) + ["`%s`" % c for c in re.findall(r"`([^`\n]+)`", ln) if len(c.split()) > 1]
        for h in hits:
            warns.append("line %d: %s looks like a file name or a command: the owner reads neither (a warning: the owner's own "
                         "words may name one)" % (first + i + 1, h))
    return out, warns, shape


def new_story_problems(text, root):
    """(red, warnings) that only a story absent from the merge base is judged by: what does not belong in it, its length (red over
    STORY_RED_CHARS), no issue named, and the repository's own older copy of this check, whose CI gate still asks the earlier parts."""
    lines, first = story_part(text)
    left, size = story_leftovers(lines, first), story_chars(lines)
    red, warns = [], [w for _n, w in left]
    if size > STORY_WARN_CHARS:
        names = ", ".join(dict.fromkeys(n for n, _w in left))
        (red if size > STORY_RED_CHARS else warns).append("the story is %d characters, over %d without its questions and "
                                                          "the request quoted in `> ` lines of its Context part: %s" % (
            size, STORY_RED_CHARS if size > STORY_RED_CHARS else STORY_WARN_CHARS,
            "say only what the system does, one or two sentences an AC"
            + ("; keep what is not counted, take out what does not belong: " + names if names else "")))
    if not kb_index.front_block(text.splitlines())[0].get("issue"):
        warns.append("the story names no issue (`issue: N`): the words of the person who asked stand there, and the AC are read against them")
    gates = os.path.join(root, ".vibemaestro", "gates")
    if os.path.isfile(os.path.join(gates, "kb.py")) and not {"context", "appetite", "trace"} <= set(story_parts(lines)):
        try:
            with open(os.path.join(gates, "kb_parts", "domain", "shapes.py"), encoding="utf-8", errors="replace") as f:
                older = "STORY_RED_CHARS" not in f.read()
        except OSError:                          # a copy from before kb_parts
            older = True
        if older:
            warns.append("this repository's copy of the check (.vibemaestro/gates) is older and still asks for context, estimation and "
                         "the table of quotes: its gate is red on this story until a PR with `install_gates.py --update` is merged")
    return red, warns


ACTORS_RX = re.compile(r"^(?:\d+[.)])?\W*(?:actors|t\u00e1c nh\u00e2n)\W*:", re.I)


def actors_hint(text, sp):
    """A warning when the risks section of a v2 spec has no actors line, else None: who writes each input is the reach bar's list
    (rule before-ready item 9), named before review."""
    body = next((b for n, b in spec_sections(text) if n == sp["risks"]), [])
    if any(ACTORS_RX.match(unicodedata.normalize("NFC", ln).strip()) for ln in body):
        return None
    return ("section `## %s` has no actors line (`Actors:` / `T\u00e1c nh\u00e2n:`): who writes each input of the change, with what tool, "
            "and a layer line (`Layer: normal|security|trust`); a review finding counts as a defect only through an actor listed "
            "there (rule before-ready item 9)" % sp["risks"])


def spec_v2_problems(text, sp):
    """(problems, warnings) of a v2 spec's shape. Red: one of the five sections missing, twice or empty, another `## ` section,
    a blank left, no criterion. A warning: a criterion not written as when … then, a code block, a spec over two pages."""
    secs = spec_sections(text)
    names = [n for n, _ in secs]
    want = [sp[k] for k in SPEC_V2]
    out, warns = [], []
    for n in want:
        if n not in names:
            out.append("section `## %s` is missing" % n)
        elif names.count(n) > 1:
            out.append("section `## %s` appears %d times" % (n, names.count(n)))
    for n, body in secs:
        if n not in want:
            out.append("section `## %s` is not one of the five: %s" % (n, ", ".join("`## %s`" % w for w in want)))
        elif not "".join(body).strip():
            out.append("section `## %s` is empty (write `none` when there is nothing)" % n)
    for mark in placeholder_marks(sp):
        if text.count(mark):
            out.append("%d `%s: …>` blank(s) still to fill" % (text.count(mark), mark))
    body = next((b for n, b in secs if n == sp["criteria"]), [])
    items = [it for it in card_items(body) if ITEM_RX.match(it)]
    if "".join(body).strip() and not items:
        out.append("section `## %s` has no criterion: each is a list item (`1. …`)" % sp["criteria"])
    for i, it in enumerate(items, 1):
        low = unicodedata.normalize("NFC", _prose(it.split("\n"))).casefold()
        if not any(rx.search(low) for rx in WHEN_THEN_RX):
            warns.append("criterion %d is not written as when … then: a criterion says a behaviour" % i)
    lines = text.splitlines()
    if any(FENCE_RX.match(ln) for ln in lines):
        warns.append("the spec holds a code block: the spec says what, the plan says how")
    size = len("\n".join(lines[_front_len(lines):]).strip())
    if size > SPEC_V2_MAX_CHARS:
        warns.append("the spec is %d characters, over %d (about two pages): cut it down" % (size, SPEC_V2_MAX_CHARS))
    return out, warns


def spec_body_changed(path, text, base=None):
    """True when the spec is new in the change or its body changed (its frontmatter alone, such as `status:`, does not count);
    None when there is no base to read."""
    old, read = base_text(path, base)
    return None if not read else old is None or _body(old) != _body(text)


def touched(path, base=None):
    """"new" when the file is absent from the merge base, "edited" when its body changed there (a frontmatter change alone, such as
    `status:`, does not count), else None; "new" when there is no base to read (a file named to the check is judged as touched)."""
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as f:     # as vsdlc.git_out reads the base: a stray byte is no touch
            text = f.read()
    except OSError:
        return "new"
    old, read = base_text(path, base)
    return "new" if not read or old is None else "edited" if _body(old) != _body(text) else None


def size_finding(kind, path, cfg, base=None):
    """(red, message) for a story, a spec or a plan of 80 percent or more of its byte limit (bytes of the whole file as stored), else
    None. Red only over the limit and touched; an untouched file over its limit only warns, and says what its next edit owes."""
    key, what, todo = SIZE_KINDS[kind]
    cap, n = cfg["kb"][key], os.path.getsize(path)
    if n * 5 < cap * 4:
        return None
    head = "the %s is %d bytes, " % (what, n)
    if n <= cap:
        return False, "%s%d percent of its limit of %d (the whole file, UTF-8): %s" % (head, n * 100 // cap, cap, todo)
    if touched(path, base):
        return True, "%sover its limit of %d (the whole file, UTF-8; kb.%s): %s" % (head, cap, key, todo)
    return False, "%sover its limit of %d (kb.%s) and this change does not touch it; its next edit must bring it under: %s" % (head, cap, key, todo)


def plan_rows_changed(root, rel, base=None):
    """True when the plan is new in the change or a row cell other than Link changed (what the owner's plan signature binds:
    kb_plan.row_cells; a Link cell, the Decisions or the prose do not count); None when there is no base to read."""
    old, read = base_text(os.path.join(root, rel), base)
    if not read:
        return None
    now = plans.read_plan(root, rel)
    cells = lambda doc: [plans.row_cells(r) for r in doc["rows"]] if doc else []  # noqa: E731
    return old is None or cells(plans.read_plan_text(old, rel)) != cells(now)


def ac_change_problem(path, text, root, section, base=None):
    """The red line when a v2 story already on the merge base changed, added or dropped an AC (or other text of its AC part) in
    this change and neither `## <section>` of its spec gained an item `- AC<n>: "…"` naming each, nor its decisions an item with
    the owner's quote (one more item, quoted; an old one edited or moved is not new): an AC changes only by the owner's word. The
    machine cannot tell whose words a quote holds: the owner reads the story.
    None otherwise, and with no base to read."""
    old, _read = base_text(path, base)
    if old is None or not story_is_v2(old):
        return None
    (was, wpart), (now, npart) = story_acs(old), story_acs(text)
    moved = ["AC%s" % n for n in sorted(set(was) ^ set(now) | set(n for n in was if n in now and was[n] != now[n]), key=int)]
    if not moved and wpart != npart:
        moved = ["the AC part's text"]
    if not moved:
        return None
    was_at, now_at = (list(dict.fromkeys(kb_index.paths_of(kb_index.front_block(x.splitlines())[0].get("spec")))) for x in (old, text))
    mb = plans.merge_base(root, base)[0]
    old_specs = [vsdlc.git_out(root, "show", "%s:%s" % (mb, p)) for p in dict.fromkeys(was_at + now_at)]
    before, after = story_decisions(old), story_decisions(text)
    seen, in_spec = set(t for t, _q in before), owner_words("", old_specs, section)[1]
    if len(after) > len(before) and any(q and t not in seen and not (quoted_words(t) and quoted_words(t) <= in_spec) for t, q in after):
        return None
    had, old_quotes = owner_words(old, old_specs, section)
    new = owner_words(text, [plans._read(root, p) for p in now_at], section)[0]
    told = set("AC" + n for ids, quote in new if quote not in old_quotes for n in ids
               if sum(n in x for x, _q in new) > sum(n in x for x, _q in had))      # one more item for this AC: an edited one is not new
    if told and told >= set(m for m in moved if m.startswith("AC")):
        return None
    return ("%s changed since the merge base and no new decision of the story holds the owner's quote, nor does a new item "
            "`- AC<n>: \"…\"` under `## %s` of its spec: an AC changes only by the owner's word (add it to the spec, quoted; words "
            "already on the merge base are not new)" % (", ".join(moved), section))


def ac_guard(root, rel, section, base=None):
    """[the AC guard's line] for an intent `check links` finds changed: a story the owner approves, already on the merge base."""
    path = os.path.join(root, rel)
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        return []
    if kb_index.front_block(text.split("\n"))[0].get("type") != "story" or not story_is_v2(text):
        return []
    moved = ac_change_problem(path, text, root, section, base)
    return [moved] if moved else []


def card_problems(text, sp, mode="warn", hints=None, fresh=None):
    """(problems, warnings) of an intent's card: `type:` and `focus:` (judged by `intake.focus` `mode`: required is a problem, warn
    a warning, off nothing), the sections of its type, a story's As a / I want / so that, an `AC<n>` id and a quote on each AC, a
    Measure. A Not doing line with neither a quote nor a page decision id is a warning: the gate-2 page makes it a mandatory
    decision, whose answer becomes its quote (`--strict` makes it a problem). A v2 story's shape problems (story_problems_v2) go
    to `fresh` when given, else they are problems."""
    lines = text.splitlines()
    fm = kb_index.front_block(lines)[0]
    out, warns = [], []
    t, f = fm.get("type", ""), fm.get("focus", "")
    fields = []
    if t not in CARDS:
        fields.append("frontmatter `type:` must be story, task or bug%s" % (" (it is `%s`)" % t if t else ", and there is none"))
    if f and not FOCUS_RX.match(f):
        fields.append("frontmatter `focus: %s` is not a focus id like P1" % f)
    elif not f:
        fields.append("frontmatter `focus:` is missing: an open focus of the brain, like P1")
    if mode != "off":
        (out if mode == "required" else warns).extend(fields)
    for k, rx, shape in (("key", KEY_RX, "`<issue.code>-<issue number>`, like KIT-12"), ("jira", JIRA_RX, "a Jira issue key, like ABC-12")):
        if k in fm and not rx.match(fm[k]):
            out.append("frontmatter `%s: %s` is not %s" % (k, fm[k], shape))
    secs = spec_sections(text)
    body = {n: b for n, b in secs}
    names = [n for n, _ in secs]
    v2 = t == "story" and story_is_v2(text)              # the story the owner approves (v2), else the first card
    if v2:
        p, w, s = story_problems_v2(text)
        out = out + p + (s if fresh is None else [])
        if fresh is not None:
            fresh.extend(s)
        (hints if hints is not None else warns).extend(w)  # warnings `--strict` keeps as warnings: they never block a story
    for n in () if v2 else CARDS.get(t, ()):
        if names.count(n) > 1:
            out.append("section `## %s` appears %d times" % (n, names.count(n)))
        elif n not in body:
            out.append("section `## %s` is missing (a %s card: %s)" % (n, t, ", ".join("## " + x for x in CARDS[t])))
        elif not "".join(body[n]).strip():
            out.append("section `## %s` is empty" % n)
    if t == "story" and not v2 and "".join(body.get("Story", ())).strip():
        story = " ".join(body["Story"]).casefold()
        gone = [w for w in ("As a", "I want", "so that") if w.casefold() not in story]
        if gone:
            out.append("`## Story` needs As a / I want / so that: no %s" % ", ".join("`%s`" % w for w in gone))
    if t == "story" and not v2 and "".join(body.get("Acceptance criteria", ())).strip():
        items, seen = [it for it in card_items(body["Acceptance criteria"]) if ITEM_RX.match(it)], set()
        if not items:
            out.append("`## Acceptance criteria` has no AC: each is a list item `1. **AC1: <title>.** … (\"<quote>\")`")
        for i, it in enumerate(items, 1):
            m = AC_ID_RX.search(it.split("\n")[0])
            name = "AC%s" % m.group(1) if m else "AC item %d" % i
            if not m:
                out.append("AC item %d has no `AC<n>` id" % i)
            elif name in seen:
                out.append("%s appears twice" % name)
            seen.add(name)
            if not has_quote(it):
                out.append("%s has no quote: the owner's words in \"…\", or (page decision <id> (<option>))" % name)
    if t == "story" and not v2:
        nd = card_items(body.get("Not doing", ()))
        if [x.strip().rstrip(".").casefold() for x in nd] in NOT_DOING_NONE:
            nd = []                              # the section says there is nothing: no proposal to quote
        for i, it in enumerate(nd, 1):
            if not has_quote(it):
                warns.append("Not doing line %d has neither the owner's quote nor a page decision id: gate 2 makes it a "
                             "mandatory decision (red under --strict)" % i)
    for mark in placeholder_marks(sp):
        if text.count(mark):
            out.append("%d `%s: …>` blank(s) still to fill" % (text.count(mark), mark))
    return out, warns


def check_intent_file(path, root, cfg, strict, older):
    """rc 0 or 65 of one intent's card, its lines printed; `older` (on the merge base already): every problem only warns."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return die("cannot read %s" % path, 66)
    hints, shape = [], []
    probs, warns = card_problems(text, cfg["tokens"]["spec"], cfg["intake"]["focus"], hints, shape)
    fm, code = kb_index.front_block(text.splitlines())[0], cfg["issue"]["code"]
    if code and fm.get("key") and KEY_RX.match(fm["key"]) and fm["key"] != "%s-%s" % (code, str(fm.get("issue") or "").strip()):
        probs.append("frontmatter `key: %s` is not `%s-<issue>` with this intent's `issue: %s` (issue.code is %s)"
                     % (fm["key"], code, fm.get("issue") or "", code))
    if strict:
        probs, warns = probs + warns, []
    if older:
        probs, warns = [], warns + probs
    is_story = fm.get("type") == "story"
    if is_story and story_is_v2(text):
        moved = ac_change_problem(path, text, root, cfg["tokens"]["spec"]["constraints"]) if older else None   # an AC of a story already on the base
        probs += [moved] if moved else []
        if older and not spec_body_changed(path, text):            # a card on the base, unchanged, keeps passing
            hints += [w + " (a story on the merge base whose body is unchanged only warns)" for w in shape]
        else:
            probs += shape
        if not older:
            red, more = new_story_problems(text, root)
            probs, hints = probs + red, hints + more
    elif is_story and not older:
        hints.append("the first story card: a new story takes the story the owner approves (kb.py new intent --type story writes it)")
    size = size_finding("intent", path, cfg)
    if size:                                    # one length message: the byte one replaces the characters hint
        hints[:] = [h for h in hints if not CHARS_HINT_RX.match(h)]
        (probs if size[0] else hints).append(size[1])
    rel = os.path.relpath(path, root)
    for w in warns:
        sys.stdout.write("WARNING %s: %s%s\n" % (rel, w, " (an intent already on the merge base only warns)" if older else ""))
    for w in hints:
        sys.stdout.write("WARNING %s: %s\n" % (rel, w))
    sys.stdout.flush()
    if probs:
        sys.stderr.write("kb: %s does not pass its card (%d problem(s)):\n%s\n" % (rel, len(probs), "\n".join("- " + p for p in probs)))
        return 65
    if kb_index.front_block(text.splitlines())[0].get("type") not in CARDS:
        sys.stdout.write("%s has no card type (story, task or bug): no card to judge.\n" % rel)
        return 0
    fm = kb_index.front_block(text.splitlines())[0]
    ids = " ".join("%s: %s" % (k, fm[k]) for k in ("key", "jira") if fm.get(k))
    if fm.get("type") == "story" and story_is_v2(text):
        acs = story_ac_ids(text)
        sys.stdout.write("%s passes its story%s: %d AC (%s).\n" % (rel, " (%s; jira is never synced)" % ids if ids else "",
                                                                   len(acs), ", ".join("AC" + n for n in acs)))
        return 0
    sys.stdout.write("%s passes its card%s. A quote is checked for shape only: the owner reads who said it on the gate-2 page.\n"
                     % (rel, " (%s; jira is never synced)" % ids if ids else ""))
    return 0


def check_new_intents(root, cfg, strict):
    """rc of the card check on every intent new in this change (absent from the merge base); 0 when there is no base."""
    d = os.path.join(root, "kb", "intent")
    mb = plans.merge_base(root)[0] if os.path.isdir(d) else None
    listed = vsdlc.git_out(root, "ls-tree", "--name-only", mb, "--", "kb/intent/") if mb else None
    if listed is None:
        return 0
    rc, on_base = 0, set(listed.split("\n"))
    for n in sorted(os.listdir(d)):
        if n.endswith(".md") and not n.startswith(".") and "kb/intent/" + n not in on_base:
            rc = check_intent_file(os.path.join(d, n), root, cfg, strict, False) or rc
    return rc


def check_sizes(root, cfg):
    """rc 65 when a story, a spec or a plan this change touches is over its byte limit; a WARNING for one from 80 percent. A file
    the change does not touch is not listed (`check <kind> <file>` says its size); no merge base, nothing is judged. A new
    intent is judged by check_new_intents."""
    if not plans.merge_base(root)[0]:
        return 0
    bad = []
    for kind, sub in (("intent", "intent"), ("spec", "specs"), ("plan", "plans")):
        d = os.path.join(root, "kb", sub)
        for n in sorted(os.listdir(d)) if os.path.isdir(d) else ():
            path = os.path.join(d, n)
            if not n.endswith(".md") or n.startswith(".") or not os.path.isfile(path) or os.path.getsize(path) * 5 < cfg["kb"][SIZE_KINDS[kind][0]] * 4:
                continue
            how = touched(path)
            size = size_finding(kind, path, cfg) if how and not (kind == "intent" and how == "new") else None
            if size and size[0]:
                bad.append("%s: %s" % (os.path.relpath(path, root), size[1]))
            elif size:
                sys.stdout.write("WARNING %s: %s\n" % (os.path.relpath(path, root), size[1]))
    if bad:
        sys.stderr.write("kb: size check failed (%d problem(s)):\n%s\n" % (len(bad), "\n".join("- " + b for b in bad)))
    return 65 if bad else 0
