"""The shapes kb.py judges, read from text: an intent card, a spec and its inputs table, the story the owner approves and its AC, a spec derived from a story, a real-run record, a plan."""
import re
import unicodedata

FOCUS_RX = re.compile(r"^P[1-9][0-9]*$")
KEY_RX = re.compile(r"^[A-Z]{3}-[1-9][0-9]*$")                 # an intent's `key:`: `<issue.code>-<issue number>`
JIRA_RX = re.compile(r"^[A-Z][A-Z0-9_]+-[1-9][0-9]*$")         # an intent's `jira:`: a Jira issue key
# A quote: a "…" or “…” span of three characters or more, or a gate-page answer `(page decision <id> (<option>))`. The machine
# cannot tell who said it: the gate-2 page shows each one beside its line, and the owner reads it.
CARD_QUOTE_RX = re.compile(r'"[^"]{3,}"|“[^”]{3,}”|\(page decision [A-Za-z0-9_.-]+ \([A-Za-z0-9]+\)\)')
NOT_DOING_NONE = (["none"], ["không có"])          # a Not doing section that says there is nothing, in either language
AC_ID_RX = re.compile(r"^ {0,3}(?:\d+[.)]|[-*+])\s+(?:\*\*)?AC([0-9]+)\b")      # the id that opens the item, not one it mentions


def has_quote(item):
    """A quote outside code (a code span or a fenced block is not the owner's words) with three letters or digits in it."""
    plain, fenced = [], False
    for ln in item.split("\n"):
        if FENCE_RX.match(ln):
            fenced = not fenced
        elif not fenced:
            plain.append(CODE_RX.sub("", ln))
    return any(len(re.findall(r"\w", m.group(0))) >= 3 for m in CARD_QUOTE_RX.finditer("\n".join(plain)))


def card_items(body):
    """The list items of a card section, as criteria() reads them, except that a line after a blank line that is not indented ends
    the item (a closing paragraph is not part of the last item), and an item indented at least to the text of the one above it
    is part of it, as Markdown nests it. A section with text and no item is one item: its prose."""
    items, blank = [], False
    for it in criteria(body):
        keep = []
        for ln in it.split("\n"):
            if blank and ln.strip() and not ln[:1].isspace():
                break
            keep.append(ln)
            blank = not ln.strip()
        above = ITEM_RX.match(items[-1]) if items else None   # columns with tabs to the next stop of 4, as Markdown counts them
        if above and len(it.expandtabs(4)) - len(it.expandtabs(4).lstrip(" ")) >= len(above.group(0).expandtabs(4)):
            items[-1] += "\n" + "\n".join(keep)
        else:
            items.append("\n".join(keep))
        blank = False
    if not items and "".join(body).strip():
        items = ["\n".join(body)]
    return items


SPEC_REQUIRED = ("context", "goal", "out_of_scope", "criteria")   # keys of `tokens.spec`, in the order the sections must come
H2_RX = re.compile(r"^## +(.*?)(?:\s+#+)?\s*$")     # the optional closing hashes are not part of the name (as GitHub reads it)
FENCE_RX = re.compile(r"^\s*(```|~~~)")
ITEM_RX = re.compile(r"^ {0,3}(?:\d+[.)]|[-*+])\s+")
CODE_RX = re.compile(r"`[^`\n]+`")
# The section every new spec carries between the out-of-scope section and the criteria: one exact heading in every language (an
# outside playbook writes it), not a `tokens.spec` key. Its body is a table of three columns, or one `none, because` line with a reason.
INPUTS = "Inputs and failure cases"
INPUTS_NONE_RX = re.compile(r"^(?:none\s*,?\s*because|không có\s*,?\s*vì)\b\s*(.*)$", re.IGNORECASE)
INPUTS_FROM = "2026-11-02"      # with no git base to read, a spec whose file name is dated on or after this needs the section
SEP_CELL_RX = re.compile(r"^:?-+:?$")
LINE_WRAP_RX = re.compile(r"^(?: {0,3}(?:\d+[.)]|[-*+])\s+)?(?P<mark>`+|\*{1,2}|_{1,2})?(?P<body>.*?)(?P=mark)?$")
SPEC_DATE_RX = re.compile(r"^(\d{4}-\d{2}-\d{2})-")


def lang_of(cfg):
    """(language, `tokens.spec`) of an effective config: the language picks the prose of the scaffold, the tokens its names."""
    return cfg["language"], cfg["tokens"]["spec"]


def fill(text, sp, **kw):
    """`text` with `{fill}` (the placeholder mark) and the section names of `tokens.spec` filled in, plus `kw`."""
    return text.format(fill=sp["placeholder"], **dict(sp, **kw))


def _front_len(lines):
    """Số dòng của frontmatter ở đầu file (0 nếu không có)."""
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                return i + 1
    return 0


def spec_sections(text):
    """[(tên mục `## `, [dòng thân])] theo thứ tự; dòng trong khối rào ``` không tính là tiêu đề."""
    lines = text.splitlines()
    out, fenced = [], False
    for ln in lines[_front_len(lines):]:
        if FENCE_RX.match(ln):
            fenced = not fenced
        m = None if fenced else H2_RX.match(ln)
        if m:
            out.append((m.group(1), []))
        elif out:
            out[-1][1].append(ln)
    return out


def criteria(body):
    """Mỗi tiêu chí = một mục danh sách ở đầu dòng, kèm các dòng nối tiếp tới mục sau (trả list chuỗi)."""
    items, fenced = [], False
    for ln in body:
        if FENCE_RX.match(ln):
            fenced = not fenced
        if not fenced and ITEM_RX.match(ln):
            items.append(ln)
        elif items:
            items[-1] += "\n" + ln
    return items


def has_command(item):
    return bool(CODE_RX.search(item)) or "```" in item


def table_cells(line):
    """The cells of a table row as GitHub renders it: split on every `|` that is not escaped (`\\|`), inside a code span too,
    the outer pipes dropped."""
    cells = [c.replace("\\|", "|").strip() for c in re.split(r"(?<!\\)\|", line.strip())]
    return cells[1 if line.strip().startswith("|") else 0:len(cells) - 1 if re.search(r"(?<!\\)\|$", line.strip()) else None]


def _plain_line(ln):
    """A line of the section as a reader means it: NFC, without a list marker in front and without one wrapping code span or
    emphasis (`` `none, because …` `` and `- none, because …` are the line `none, because …`)."""
    m = LINE_WRAP_RX.match(unicodedata.normalize("NFC", ln.strip()))
    return m.group("body").strip() if m else ln.strip()


def _is_row(ln):
    """A table row as GitHub reads one: a line with a `|` that is not escaped (the outer pipes are optional)."""
    return bool(re.search(r"(?<!\\)\|", ln))


def _is_sep(ln):
    cells = table_cells(ln)
    return _is_row(ln) and bool(cells) and all(SEP_CELL_RX.match(c) for c in cells)


def _header_at(lines, i):
    """`lines[i]` is a delimiter row with a header line right above it (a `|` line, not itself a delimiter, not indented 4+)."""
    h = lines[i - 1] if i > 0 else ""
    return _is_sep(lines[i]) and _is_row(h) and not _is_sep(h) and not h.startswith(("    ", "\t"))


def inputs_problems(body):
    """Why the body of `## Inputs and failure cases` is not ONE table of three filled columns or one `none, because <reason>`
    line. The table is read without rendering: the header line, the delimiter row under it, then the consecutive lines that
    hold a `|`, up to a blank line or a line without one. Lines around the table are not judged (spec skill: what passes)."""
    lines, fenced = [], False
    for ln in body:                     # a fence line and a fenced line stay as a blank line: they end a table, never glue one
        if FENCE_RX.match(ln):
            fenced = not fenced
            lines.append("")
        else:
            lines.append("" if fenced else ln.rstrip())
    if not "".join(body).strip():
        return ["section `## %s` is empty: a table of input or failure / expected behaviour / test, or one line "
                "`none, because <reason>`" % INPUTS]
    seps = [i for i in range(len(lines)) if _header_at(lines, i)]
    if not seps:
        nones = [m for m in (INPUTS_NONE_RX.match(_plain_line(ln)) for ln in lines if ln.strip()) if m]
        if nones:
            if not re.search(r"\w", nones[0].group(1)):
                return ["section `## %s` says none with no reason: write `none, because <reason>`" % INPUTS]
            return []
        return ["section `## %s` has no table (a header row, a `|---|` row, then one row per input) and no `none, because` line"
                % INPUTS]
    def run_end(d):                     # the index after the last row of the table whose delimiter is at `d`
        e = d + 1
        while e < len(lines) and lines[e].strip() and _is_row(lines[e]):
            e += 1
        return e
    starts, end = [], -1
    for i in seps:                      # a table is a run; a header+delimiter pair inside an earlier run is rows of it
        if i > end:
            starts.append(i)
            end = run_end(i)
    if len(starts) > 1:
        return ["section `## %s` holds %d tables: keep one, with one row per input or failure" % (INPUTS, len(starts))]
    d = starts[0]
    rows = lines[d + 1:run_end(d)]
    out = []
    for what, ln in (("header", lines[d - 1]), ("delimiter row", lines[d])):
        n = len(table_cells(ln))
        if n != 3:
            out.append("section `## %s`: the table's %s has %d column(s), it needs 3 (input or failure | expected behaviour | test)"
                       % (INPUTS, what, n))
    if not rows:
        out.append("section `## %s` has a header but no row: one row per input or failure, or one line `none, because <reason>`"
                   % INPUTS)
    for i, r in enumerate(rows, 1):
        cells = table_cells(r)
        if len(cells) != 3 or not all(cells):
            out.append("section `## %s`, row %d: needs three filled cells (input or failure | expected behaviour | test), has %d "
                       "filled of %d (a `|` inside a cell, code included, is written `\\|`)"
                       % (INPUTS, i, sum(1 for x in cells if x), len(cells)))
    return out


# ── the story the owner approves (story process v2): a short story in the intent, its parts named by a bold lead or a heading ──
# story_is_v2 tells it from the first card. Its labels are words in vi or en, matched at the start of the label (`**Bối cảnh.**`,
# `**Tiêu chí chấp nhận (AC)**`, `## Questions`); a bold lead that is no label, or that opens a sentence, is text.
STORY_PARTS = (("context", ("bối cảnh", "context")), ("ac", ("tiêu chí chấp nhận", "acceptance criteria")),
               ("not_doing", ("không làm", "ngoài phạm vi", "out of scope", "not doing")), ("appetite", ("estimation", "khẩu phần", "appetite")),
               ("questions", ("câu hỏi", "questions")), ("decisions", ("quyết định", "decisions")),
               ("trace", ("lời người hỏi", "words of the person who asked")))
STORY_NEEDS = (("context", "Context"), ("ac", "Acceptance criteria"), ("not_doing", "Out of scope"), ("appetite", "Estimation"))
STORY_REASON = ("lý do", "vì", "because", "why", "reason")     # the words of a recommendation's reason, vi and en
# The four labelled parts of an open question, matched at the start of a label opening a line of the question (`**Tác động:** …`,
# `- *Impact:* …`), and the words of the example its why part gives (a missing one only warns: the machine cannot read meaning).
QUESTION_PARTS = (("why", "why this question", ("vì sao", "why")),
                  ("options", "what each option means", ("mỗi phương án", "phương án", "what each option", "each option", "options")),
                  ("impact", "impact", ("tác động", "impact")), ("recommend", "recommendation", ("đề xuất", "recommend")))
QUESTION_LABEL_RX = re.compile(r"^\s*(?:(?:\d+[.)]|[-*+])\s+)?(?:\*\*(?P<b>[^*\n]+?)\*\*|\*(?P<i>[^*\n]+?)\*|_(?P<u>[^_\n]+?)_)(?P<rest>.*)$")
AC_RANGE_RX = re.compile(r"\bAC(\d+)\s*[–-]\s*AC(\d+)\b")       # AC1–AC3 or AC1-AC3: every AC from the first to the last
AC_ID = r"AC\d+(?:\s*[–-]\s*AC\d+)?"
AC_CELL_RX = re.compile(r"^%s(?:\s*,\s*%s)*$" % (AC_ID, AC_ID))        # the AC cell of a words → AC row: ids, a comma list
EXAMPLE_WORDS = ("ví dụ", "vd", "chẳng hạn", "example", "e.g", "for instance")
TRACE_NAME = {"vi": "Lời người hỏi → AC", "en": "Words of the person who asked → AC"}   # its label as messages name it
CODE_WORD_RX = re.compile(r"\b[A-Z]{1,4}[0-9]+\b")         # a short code word: letters then digits (D24, AC6, T36, X218)
STORY_LABEL_RX = re.compile(r"^ {0,3}(?:#{2,6}\s+(?P<h>.+?)\s*#*\s*$|\*\*(?P<b>[^*\n]+?)\*\*(?P<rest>.*)$)")
STORY_LINE_RX = (re.compile(r"\blà\b.*\btôi muốn\b.*\bđể\b", re.S), re.compile(r"\bas\b.*\bi want\b.*\bso that\b", re.S))
STORY_ITEM_RX = re.compile(r"^( {0,3})(?:(\d+)[.)]|[-*+])(\s+)\S")
HEADING_RX = re.compile(r"^ {0,3}#{1,6}(?:\s|$)")                 # a Markdown heading line
TITLE_RX = re.compile(r"^\s*(?:\*{1,2}|_{1,2})[^*_].*?(?:\*{1,2}|_{1,2})\s*$")   # a line that is all emphasis: a group's title
STORY_FILE_RX = re.compile(r"(?<![\w/.-])(?:[\w.-]+/)*[\w-]+\.(?:py|sh|md|json|ya?ml|js|mjs|ts|tsx|toml|txt|ini|cfg|go|rs|rb|sql)\b")
STORY_MAX_CHARS = 3500          # about one phone screen: over it the story only warns, its length is a hint, not a defect
STORY_MAX_QUESTIONS = 3


def story_part(text):
    """(lines, index of the first) of an intent's story: its whole body after the frontmatter (the story lives in the intent)."""
    lines = text.splitlines()
    first = _front_len(lines)
    return lines[first:], first


def story_is_v2(text):
    """A story intent is the story the owner approves unless it has the first card's shape. A `## Measure` section (the first
    card's own) makes it the first card unless both the story's own parts, context and appetite, are labelled outside it; a
    `## Story`, `## Acceptance criteria` or `## Not doing` section does too, unless a context or appetite part is labelled."""
    names = set(n for n, _ in spec_sections(text or ""))
    keep, measure, fenced = [], False, False
    for ln in story_part(text or "")[0]:
        if FENCE_RX.match(ln):
            fenced = not fenced
        m = None if fenced else H2_RX.match(ln)
        measure = (m.group(1) == "Measure") if m else measure
        if not measure:
            keep.append(ln)
    keys = set(story_parts(keep))
    if "Measure" in names:
        return {"context", "appetite"} <= keys
    return not names & {"Story", CARD_AC, "Not doing"} or bool(keys & {"context", "appetite"})


def story_label(line, para_start=True):
    """(part key, the text after a bold lead) when `line` is the label of a story part, else (None, None). A heading is one; a bold
    lead is one at the left margin when it is alone on its line, a run-in heading (`**Bối cảnh.** …`) or opens a paragraph
    (`para_start`: after a blank line); a bold word inside an item or a sentence (`**Không làm** gì thêm …`) is text."""
    m = STORY_LABEL_RX.match(line)
    if not m:
        return None, None
    raw = (m.group("h") or m.group("b")).strip()
    rest = m.group("rest") or ""
    if m.group("b") and (line[:1].isspace() or not (not rest.strip() or para_start or raw.endswith((".", ":"))
                                                     or rest.lstrip().startswith((".", ":")))):
        return None, None
    name = unicodedata.normalize("NFC", raw.rstrip(".:").strip()).casefold()
    key = next((k for k, words in STORY_PARTS if name.startswith(words)), None)
    return (key, rest.lstrip(" .:") if m.group("b") else "") if key else (None, None)


def story_parts(lines):
    """{part key: [(line index, line)]}: a part runs from its label to the next label; the text after a bold lead is its first line."""
    parts, cur, fenced = {}, None, False
    for i, ln in enumerate(lines):
        if FENCE_RX.match(ln):
            fenced = not fenced
        key, rest = (None, None) if fenced else story_label(ln, i == 0 or not lines[i - 1].strip() or lines[i - 1].lstrip().startswith("#"))
        if key:
            cur = key
            parts.setdefault(key, []).append((i, rest))
        elif cur:
            parts[cur].append((i, ln))
    return parts


def story_items(part):
    """[(number or None, first line index, text)] of the top-level list items of a part: an item indented to the text of the one
    above, as Markdown nests it, and a line glued under it or indented belong to that one; a line at the margin after a blank
    line (a group's title, a closing paragraph) ends it."""
    items, col, closed, blank = [], 0, False, False
    for i, ln in part:
        m = STORY_ITEM_RX.match(ln.expandtabs(4))
        if m and (not items or closed or len(m.group(1)) < col):
            items.append([m.group(2), i, ln])
            col, closed = m.end(3), False
        elif items and ln.strip() and not closed:
            if (blank and not ln[:1].isspace()) or HEADING_RX.match(ln):
                closed = True
            else:
                items[-1][2] += "\n" + ln
        blank = not ln.strip()
    return [tuple(x) for x in items]


def story_ac_list(parts):
    """[(id or None, line index)] of the AC items of a story's parts: an `**AC<n>` in the item's first line, else its number."""
    out = []
    for n, i, it in story_items(parts.get("ac", [])):
        m = AC_ID_RX.search(it.split("\n")[0])
        out.append((m.group(1) if m else n, i))
    return out


def story_ac_ids(itext):
    """The AC ids (digit strings, in order) of a story intent: the `1. **AC<n>` items of the first card's `## Acceptance
    criteria`, else the numbers the owner wrote under the story's AC label (an `**AC<n>` in an item wins over its number)."""
    if not story_is_v2(itext):
        return list(dict.fromkeys(AC_ITEM_RX.findall(_prose(dict(spec_sections(itext or "")).get(CARD_AC, [])))))
    return list(dict.fromkeys(x for x, _i in story_ac_list(story_parts(story_part(itext or "")[0])) if x))


def has_word(text, words):
    low = unicodedata.normalize("NFC", text).casefold()
    return any(re.search(r"(?<!\w)%s(?!\w)" % re.escape(x), low) for x in words)


def question_parts(item):
    """{part key: its text} of an open question: a part runs from its label, a bold or italic lead opening a line after the
    question's first and ending in `.` or `:` (`**Tác động:** …`), to the next label; any other line is text of the part above."""
    got, cur = {}, None
    for ln in item.split("\n")[1:]:
        m = QUESTION_LABEL_RX.match(ln)
        raw = (m.group("b") or m.group("i") or m.group("u")).strip() if m else ""
        if m and not (raw.endswith((".", ":")) or not m.group("rest").strip() or m.group("rest").lstrip().startswith((".", ":"))):
            m = None                                     # `**Tác động** thì …`: a bold word opening a sentence is text
        name = unicodedata.normalize("NFC", raw.rstrip(".:").strip()).casefold() if m else ""
        key = next((k for k, _n, words in QUESTION_PARTS if name.startswith(words)), None) if m else None
        if key:
            cur = key
            got[key] = got.get(key, "") + " " + m.group("rest").lstrip(" .:")
        elif cur:
            got[cur] += "\n" + ln
    return got


def trace_problems(parts, first, marks, label):
    """[problem] of the story's words → AC part: the table the template writes and nothing else (a header, its `---` line, then one
    row per quote: the quote | the AC ids as a comma list or a range AC1–AC3); each id is an AC of the story and each AC is in a
    row. A part still holding a blank is judged by the blank alone."""
    if "trace" not in parts:
        return ["the story has no `%s` part: a table, each quote of the person who asked | the AC ids it asks for" % label]
    part = [(i, ln.strip()) for i, ln in parts["trace"] if ln.strip()]
    if any(m in ln for _i, ln in part for m in marks):
        return []
    cells = [[c.strip() for c in ln.strip("|").split("|")] for _i, ln in part]
    if (len(part) < 2 or not all(ln.startswith("|") and ln.endswith("|") and len(c) == 2 for (_i, ln), c in zip(part, cells))
            or not all(SEP_CELL_RX.match(c) for c in cells[1])):
        return ["the story's `%s` part must be the table the template writes: | quote | AC |, its `---` line, one row per quote"
                % label]
    if len(part) == 2:
        return ["the story's `%s` part has no row: one per quote, | \"quote\" | AC1, AC2 |" % label]
    ids, out, seen = set(x for x, _i in story_ac_list(parts) if x), [], set()
    for (i, _ln), (quote, acs) in zip(part[2:], cells[2:]):
        if not has_quote(quote):
            out.append("line %d: a words → AC row has no quote of the person who asked (\"…\")" % (first + i + 1))
        if not acs:
            out.append("line %d: the quote %s maps to no AC" % (first + i + 1, quote))
            continue
        if not AC_CELL_RX.match(acs):
            out.append("line %d: the AC cell `%s` is not AC ids: a comma list or a range, AC1, AC2 or AC1–AC3" % (first + i + 1, acs))
            continue
        refs = ac_refs(acs)
        out += ["line %d: AC%s is not an AC of the story" % (first + i + 1, n) for n in refs if n not in ids]
        seen.update(refs)
    for n in sorted(ids - seen, key=int):
        out.append("AC%s is in no row of the words → AC part: which words of the person who asked does it answer?" % n)
    return out


def ac_refs(cell):
    """The AC ids (digit strings) of an AC cell: `AC2`, and every id of a range `AC1–AC3` (its two ends when over 100 wide)."""
    out = []
    for m in AC_RANGE_RX.finditer(cell):
        lo, hi = int(m.group(1)), int(m.group(2))
        out += [str(n) for n in (range(lo, hi + 1) if 0 <= hi - lo <= 100 else (lo, hi))]
    return out + re.findall(r"\bAC(\d+)\b", AC_RANGE_RX.sub(" ", cell))


def code_word_warnings(lines, first, acs, focus):
    """[warning] per short code word (D24, T36) the story uses and never explains: no use of it is followed directly by its
    explanation in parentheses, `D24 (…)`. The story's own AC ids and its focus are known words; a quote of the person who asked
    and a code span are not judged."""
    blank = lambda m: " " * len(m.group(0))  # noqa: E731  (blanked in place: a word keeps its column in the line)
    uses, told, fenced = {}, set(), False
    for i, ln in enumerate(lines):
        if FENCE_RX.match(ln):
            fenced = not fenced
            continue
        prose = CARD_QUOTE_RX.sub(blank, CODE_RX.sub(blank, ln))
        for m in [] if fenced else CODE_WORD_RX.finditer(prose):
            w = m.group(0)
            uses.setdefault(w, first + i + 1)
            if re.match(r" ?\(", ln[m.end():]):
                told.add(w)
    return ["line %d: %s is a short code word the story never explains: say what it is once, `%s (…)`" % (n, w, w)
            for w, n in sorted(uses.items(), key=lambda x: x[1])
            if w not in told and w != focus and not (w.startswith("AC") and w[2:] in acs)]


# ── the spec derived from a story (v2): five sections, behaviour-level criteria pointing to the story's AC ─────────────────
SPEC_V2 = ("goal", "constraints", "criteria", "risks", "clarify")      # keys of `tokens.spec`; any order
SPEC_V2_ONLY = ("constraints", "risks", "clarify")                      # a spec holding one of these is in the v2 shape
SPEC_V2_MAX_CHARS = 8000        # about two pages: over it the spec only warns
WHEN_THEN_RX = (re.compile(r"\bkhi\b.*\bthì\b", re.S), re.compile(r"\bwhen\b.*\bthen\b", re.S))
V2_TRACE_RX = re.compile(r"(?:→|->)\s*(AC\d+(?:\s*,\s*AC\d+)*)")


def spec_is_v2(text, sp):
    """A spec holding a section only the v2 shape has; a v2 name a repo also gave a first-shape section (config) does not count."""
    names = [n for n, _ in spec_sections(text or "")]
    first = set(sp[k] for k in SPEC_REQUIRED + ("design",))
    return any(sp[k] in names and sp[k] not in first for k in SPEC_V2_ONLY)


def _body(text):
    lines = (text or "").splitlines()
    return "\n".join(ln.rstrip() for ln in lines[_front_len(lines):]).strip()


SIZE_KINDS = {"intent": ("intent_max_bytes", "story", "keep the request, the ACs and the questions; move code-reading notes to the spec"),
              "spec": ("spec_max_bytes", "spec", "split it by service or module"),
              "plan": ("plan_max_bytes", "plan", "split it into waves")}
CHARS_HINT_RX = re.compile(r"^the (?:story|spec) is \d+ characters, over \d+ ")     # the hint a byte message replaces


def _fold(t):
    """The words of an AC, its list marker, heading marks, emphasis, code marks and blanks folded away: a reformatting is no change."""
    return " ".join(re.sub(r"[*_`]", "", re.sub(r"(?m)^\s*(?:\d+[.)]|[-*+]|#+)\s+", "", t)).split())


def story_acs(text):
    """({AC id: its text, folded}, the AC part without its group titles, folded) of a v2 story."""
    parts = story_parts(story_part(text)[0])
    out = {}
    for (n, _i), (_m, _j, it) in zip(story_ac_list(parts), story_items(parts.get("ac", []))):
        if n:
            out.setdefault(n, _fold(it))
    return out, _fold("\n".join(ln for _i, ln in parts.get("ac", []) if not (HEADING_RX.match(ln) or TITLE_RX.match(ln))))


def story_decisions(text):
    """The decision items of a v2 story, folded, with whether each holds the owner's quote."""
    return [(_fold(it), has_quote(it)) for _n, _i, it in story_items(story_parts(story_part(text)[0]).get("decisions", []))]


RUN_FIELD_RX = re.compile(r"^\s*(?:[-*+]\s+)?(Command|UTC|Run log id):[ \t]*(.*?)\s*$")
UTC_RX = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?Z")
CARD_AC = "Acceptance criteria"     # the story card's heading, one name in every language
AC_ITEM_RX = re.compile(r"^ {0,3}\d+[.)]\s+\*\*AC(\d+)\b", re.MULTILINE)
TRACE_RX = re.compile(r"→\s*(AC\d+(?:\s*,\s*AC\d+)*)")
QUOTE_RX = re.compile(r"\"([^\"]*)\"|“([^”]*)”")
PAGE_DECISION_RX = re.compile(r"\(page decision [^\s()]+ \([^()]+\)\)")


def _prose(body):
    """The lines of `body` outside fenced blocks and `<!-- … -->` comments, as one string: what a reader sees."""
    keep, fenced = [], False
    for ln in body:
        if FENCE_RX.match(ln):
            fenced = not fenced
        elif not fenced:
            keep.append(ln)
    return re.sub(r"<!--.*?-->", "", "\n".join(keep), flags=re.DOTALL)


def _quoted(line):
    """A line holds a quote of at least three non-blank characters, or a page decision id."""
    return bool(PAGE_DECISION_RX.search(line)) or any(len("".join(g).strip()) >= 3 for g in QUOTE_RX.findall(line))


def story_trace_v2(secs, ip, ids, sp):
    """(problems, [], number of AC, warnings) of a v2 spec against its story's AC: each AC is named by a criterion (`→ AC<n>`),
    and no AC the story lacks is named in the goal or a criterion. A criterion that names no AC only warns."""
    out = [] if ids else ["the story %s lists no numbered AC" % ip]
    warns, named = [], set()
    for a in dict.fromkeys(re.findall(r"AC(\d+)", " ".join(V2_TRACE_RX.findall(_prose(secs.get(sp["goal"], [])))))):
        if a not in ids:
            out.append("`## %s` names AC%s, which is not an AC of the story" % (sp["goal"], a))
    for i, it in enumerate([x for x in card_items(secs.get(sp["criteria"], [])) if ITEM_RX.match(x)], 1):
        got = list(dict.fromkeys(re.findall(r"AC(\d+)", " ".join(V2_TRACE_RX.findall(it)))))
        if not got:
            warns.append("criterion %d names no AC (`→ AC<n>`)" % i)
        for a in got:
            named.add(a)
            if a not in ids:
                out.append("criterion %d names AC%s, which is not an AC of the story" % (i, a))
    out += ["AC%s of the story is named by no criterion (`→ AC%s`)" % (n, n) for n in ids if n not in named]
    return out, [], len(ids), warns


PLAN_ROW_RX = re.compile(r"^(?:Delivers\s+(AC\d+(?:\s*,\s*AC\d+)*)\s*:|enabling\s*:\s*\w)", re.I)
# a lean plan's Delivers cell, `AC1, AC2 (criteria 1–3)` or `AC3`, as well: read only for a plan whose spec is v2, and by focus
PLAN_DELIVERS_RX = re.compile(r"^(?:(?:Delivers\s+)?(AC\d+(?:\s*,\s*AC\d+)*)(?=\s*(?:[:(]|$))|enabling\s*:\s*\w)", re.I)
TITLE_MAX = 80                                                   # a plan row's Title: its Jira Sub-task summary is read from it
PLAN_OLD_COLS = {"acceptance", "model", "current", "shared"}     # columns only the earlier plan shape has
PLAN_OLD_MSG = ("a story's plan new in this change, or whose row cells changed, takes the lean columns: Row, Title, How, Delivers, Depends "
                "on, Trust touches, Link")
