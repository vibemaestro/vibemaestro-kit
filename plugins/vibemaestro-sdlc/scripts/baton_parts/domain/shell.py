"""A rough shell reader: logical lines, statements, simple commands and what they write."""
import re

from baton_parts.domain.constants import DRY_RUN


def is_dry(word, masked):
    """A dry run (`--dry-run`, `--dry-run=server|client|true`; `git push -n`) outside quotes: a read, not a write."""
    return bool(DRY_RUN.search(masked) or (word == "git" and re.search(r"\s-n(?![\w-])", masked)))


ANSI_C = {"a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v", "\\": "\\",
          "'": "'", '"': '"', "?": "?"}


def ansi_c(body):
    """The text of a `$'…'` word as bash decodes it: \\a…\\v, \\e, \\?, octal \\nnn, \\xHH, \\uHHHH, \\UHHHHHHHH, \\cX."""
    out, i = [], 0
    while i < len(body):
        c, d = body[i], body[i + 1:i + 2]
        if c != "\\" or not d:
            out.append(c)
            i += 1
        elif d in ANSI_C:
            out.append(ANSI_C[d])
            i += 2
        elif d in "01234567":
            m = re.match(r"[0-7]{1,3}", body[i + 1:])
            out.append(chr(int(m.group(0), 8) & 0xFF))
            i += 1 + len(m.group(0))
        elif d in "xuU" and re.match(r"[0-9A-Fa-f]", body[i + 2:i + 3]):
            m = re.match(r"[0-9A-Fa-f]{1,%d}" % {"x": 2, "u": 4, "U": 8}[d], body[i + 2:])
            v = int(m.group(0), 16)
            out.append(chr(v) if v <= 0x10FFFF else "")
            i += 2 + len(m.group(0))
        elif d == "c" and i + 2 < len(body):
            out.append(chr(ord(body[i + 2]) & 0x1F))
            i += 3
        else:
            out.append(c + d)
            i += 2
    return "".join(out)


def assignment_subscript(line, j):
    """True when the `[` at line[j] opens the subscript of an assignment word (`a[…]=` or `a[…]+=`): bash reads it as
    arithmetic, so a `<<` in it is a shift."""
    if not re.search(r"(?:^|[\s;&|(])[A-Za-z_][A-Za-z0-9_]*\Z", line[:j]):
        return False
    depth = 0
    for i in range(j, len(line)):
        depth += {"[": 1, "]": -1}.get(line[i], 0)
        if depth == 0:
            return line.startswith("=", i + 1) or line.startswith("+=", i + 1)
    return False


def balanced_end(line, k):
    """The index after the `$( … )`, `${ … }` or backtick group that starts at line[k], quotes followed; None when the line
    does not close it."""
    close = {"(": ")", "{": "}"}.get(line[k + 1:k + 2]) if line[k] == "$" else "`"
    opener = line[k + 1] if line[k] == "$" else None
    depth, i = 0, k + (2 if line[k] == "$" else 1)
    while i < len(line):
        c = line[i]
        if c == "\\":
            i += 2
            continue
        if c == "'" and close != "`":
            e = line.find("'", i + 1)
            if e < 0:
                return None
            i = e + 1
            continue
        if c == close and depth == 0:
            return i + 1
        if opener and c == opener:
            depth += 1
        elif opener and c == close:
            depth -= 1
        i += 1
    return None


def heredoc_word(line, j):
    """(end, delimiter, tabs) of the here-document operator at line[j] (`<<` or `<<-`, blanks, then a word); None when no word
    follows. The word is read as bash reads it: it ends at an unquoted blank or `;&|()<>`, a `$( … )`, `${ … }` or backtick
    group in it is part of it, and its delimiter is the word with its quotes removed (`\\x`, `'…'`, `"…"`, `$'…'` decoded,
    `$"…"`). A word the reader cannot decide (a quote or a group left open, a line continuation) has delimiter None."""
    k = j + 2
    tabs = line.startswith("-", k)
    k += 1 if tabs else 0
    while k < len(line) and line[k] in " \t":
        k += 1
    out, begin = [], k
    while k < len(line) and line[k] not in " \t;&|()<>":
        c = line[k]
        if c == "\\":
            if k + 1 >= len(line):
                return k + 1, None, tabs              # a line continuation: the word goes on, on the next line
            out.append(line[k + 1])
            k += 2
        elif c in "'\"" or (c == "$" and line[k + 1:k + 2] in ("'", '"')):
            k += 1 if c == "$" else 0
            q, e = line[k], k + 1
            while e < len(line) and line[e] != q:
                e += 2 if line[e] == "\\" and (q != "'" or c == "$") else 1
            if e >= len(line):
                return len(line), None, tabs          # a quote left open
            body = line[k + 1:e]
            if c == "$" and q == "'":
                body = ansi_c(body)
            elif q == '"':
                body = re.sub(r'\\([$`"\\])', r"\1", body)
            out.append(body)
            k = e + 1
        elif c == "`" or (c == "$" and line[k + 1:k + 2] in ("(", "{")):
            e = balanced_end(line, k)
            if e is None:
                return len(line), None, tabs          # a group left open
            out.append(line[k:e])
            k = e
        else:
            out.append(c)
            k += 1
    return (k, "".join(out), tabs) if k > begin else None


def logical_lines(text, bodies=None):
    """[(first line number, code, masked)] — one entry per logical line of shell. Comments and heredoc bodies are dropped and
    continued lines joined (a trailing `\\`, `|`, `&&` or `||`, or an open quote). `code` keeps the text inside quotes; `masked`
    replaces it with `_`, except a `$( … )` inside double quotes, which stays shell, so `|`, `;` and words inside a string are
    never read as syntax. With `bodies` (a list), each heredoc body is appended to it as (first line number, its lines, closed:
    False when no line ends it). `<<` inside `${ … }`, `$[ … ]` or arithmetic is no here-document. A heuristic for lints, not
    a parser."""
    lines = text.split("\n")
    out, code, masked = [], [], []
    stack = [["c", 0, False, ""]]  # frames: [kind, paren depth, nested in "…", closer]; kinds c (code), d ("…"), s ('…')
    start, n = None, 0
    heredocs = []
    # [frame, kind, depth before it, nesting] of each open `${` (brace), `$[` (bracket), `((`/`$((` (arith) and `$(` (subst) in
    # a code frame: inside the innermost of a brace, a bracket or arith, `<<` is no here-document and `#` no comment
    ctx = []

    def innermost(frame):
        return next((c for c in reversed(ctx) if c[0] is frame), None)

    def pop_frame():
        gone = stack.pop()
        ctx[:] = [c for c in ctx if c[0] is not gone]

    def emit(c, m=None):
        code.append(c)
        masked.append(c if m is None else m)

    while n < len(lines):
        line = lines[n]
        if start is None:
            start = n + 1
        j, cont = 0, False
        while j < len(line):
            ch, top = line[j], stack[-1]
            if top[0] == "s":
                if ch == "'":
                    pop_frame()
                    emit(ch)
                else:
                    emit(ch, "_")
                j += 1
                continue
            if top[0] == "d":
                if ch == "\\" and j + 1 < len(line):
                    emit(line[j:j + 2], "__")
                    j += 2
                elif ch == '"':
                    pop_frame()
                    emit(ch)
                    j += 1
                elif line.startswith("$(", j) and not line.startswith("$((", j):
                    stack.append(["c", 0, True, ")"])
                    emit("$(")
                    j += 2
                elif ch == "`":
                    stack.append(["c", 0, True, "`"])
                    emit(ch)
                    j += 1
                else:
                    emit(ch, "_")
                    j += 1
                continue
            if ch == "\\":
                if j + 1 == len(line):
                    cont = True
                    j += 1
                    continue
                emit(line[j:j + 2], "__")
                j += 2
                continue
            if ch == "`" and top[3] == "`":
                pop_frame()
                emit(ch)
                j += 1
                continue
            cur = innermost(top) if ctx else None
            if ch == "'":
                stack.append(["s", 0, False, ""])
            elif ch == '"':
                stack.append(["d", 0, False, ""])
            elif ch == "#" and (j == 0 or line[j - 1] in " \t;&|(") and not (cur and cur[1] in ("brace", "bracket", "arith")):
                break
            elif line.startswith("$$", j):                 # the shell's pid: `$${` is `$$` and a literal `{`
                emit("$$")
                j += 2
                continue
            elif line.startswith("${", j) or line.startswith("$[", j):
                ctx.append([top, "brace" if line[j + 1] == "{" else "bracket", top[1], 0])
                emit(line[j:j + 2])
                j += 2
                continue
            elif line.startswith("$(", j):
                width = 3 if line.startswith("$((", j) else 2
                ctx.append([top, "arith" if width == 3 else "subst", top[1], 0])
                top[1] += width - 1
                emit(line[j:j + width])
                j += width
                continue
            elif cur and ((cur[1] == "brace" and ch in "{}") or (cur[1] == "bracket" and ch in "[]")):
                if ch in "{[":
                    cur[3] += 1
                elif cur[3]:
                    cur[3] -= 1
                else:
                    ctx[:] = [c for c in ctx if c is not cur]
            elif ch == "[" and assignment_subscript(line, j):
                ctx.append([top, "bracket", top[1], 0])
            elif ch == "(":
                if line.startswith("((", j):
                    ctx.append([top, "arith", top[1], 0])
                top[1] += 1
            elif ch == ")":
                if top[1] == 0 and top[3] == ")":
                    pop_frame()
                elif top[1] > 0:
                    top[1] -= 1
                while ctx and ctx[-1][0] is top and ctx[-1][1] in ("arith", "subst") and top[1] <= ctx[-1][2]:
                    ctx.pop()
            elif line.startswith("<<<", j):                # a here-string: one token, never a here-document's operator
                emit("<<<")
                j += 3
                continue
            elif line.startswith("<<", j) and not (cur and cur[1] != "subst"):
                hw = heredoc_word(line, j)
                if hw and hw[1] is None:                    # a delimiter the reader cannot decide: check refuses it
                    if bodies is not None:
                        bodies.append((n + 1, [], None))
                    emit(line[j:hw[0]])
                    j = hw[0]
                    continue
                if hw:
                    heredocs.append((hw[1], hw[2]))
                    emit(line[j:hw[0]])
                    j = hw[0]
                    continue
            emit(ch)
            j += 1
        n += 1
        while heredocs:                       # the bodies start on the next line
            word, tabs = heredocs.pop(0)
            first = n
            while n < len(lines) and (lines[n].lstrip("\t") if tabs else lines[n]) != word:
                n += 1
            if bodies is not None:
                bodies.append((first + 1, lines[first:n], n < len(lines)))
            n += 1
        tail = "".join(masked).rstrip()
        if cont or len(stack) > 1 or tail.endswith("|") or tail.endswith("&&"):
            if stack[-1][0] != "c":                 # text in quotes
                emit("\n", "_")
            else:                                   # shell, inside a quoted `$( … )` too: a continued line is one command
                emit(" " if cont or tail.endswith(("|", "&&")) else "\n")
            if n < len(lines):
                continue
        out.append((start, "".join(code), "".join(masked)))
        code, masked, start = [], [], None
    return out


STATEMENT_SPLIT = re.compile(r";|(?<![<>&])&(?![&>])|\n")
LEADING = re.compile(r"^\s*(?:then|do|else|\{|\()\s+|^\s*case\s+\S+\s+in\s+|^\s*(?:function\s+)?[A-Za-z_][\w-]*\s*\(\s*\)\s*\{\s*|^\s*\(?[^\s()|;&]+(?:\s*\|\s*[^\s()|;&]+)*\)\s*")


def statements(masked):
    """And-or lists of one masked logical line, with leading keywords and case labels stripped."""
    for stmt in STATEMENT_SPLIT.split(masked):
        prev = None
        while prev != stmt:
            prev, stmt = stmt, LEADING.sub("", stmt, count=1)
        if stmt.strip():
            yield stmt


WRAPPERS = ("env", "timeout", "sudo", "xargs", "nice", "nohup", "stdbuf", "command", "exec", "time")

# A local script run as a command (`./x`, `"$HERE/x"`, `bash x.sh`): the signature binds this file only.
LOCAL_RUN = re.compile(r"(?:(?:bash|sh|zsh|dash|python3?|node|ruby|perl)\s+(?:-[A-Za-z]+\s+)*[\"']?[^\s;|&\"']*\.(?:sh|bash|py|js|rb|pl)\b"
                       r"|[\"']?(?:\.{1,2}/|\$\{?\w+\}?/))")
SEPARATORS = re.compile(r"\|\||&&|;;|(?<![<>&])&(?![&>])|[;|\n`()]|\$\(\(?|[<>]\(")
BLOCK_LEAD = re.compile(r"\s*(\{|if|while|until|for|select|case|then|do|else|elif|time(?:\s+-p)?|!)(?=\s|$)")
BLOCK_OPENERS = ("{", "if", "while", "until", "for", "select", "case")
BLOCK_END = re.compile(r"\s*(\}|fi|done|esac)(?=\s|$)")
FUNC_HEAD = re.compile(r"(?:^|(?<=[\s;&|{]))(?:function\s+)?[A-Za-z_][\w-]*\s*\(\s*\)")
HEAD = re.compile(r"\s*(?:\{|\(|\"?\$\(|!|(?:if|elif|while|until|then|do|else)\s|case\s+\S+\s+in\s|[A-Za-z_]\w*=\"?\$\(|"
                  r"[A-Za-z_]\w*=\S*\s)")
# options of a wrapper that take a value (`xargs -I %`, `sudo -u x`, `timeout -s KILL 5`)
WRAPPER_ARGS = {"xargs": "ILnPdEsa", "sudo": "ugCDhpRrTt", "timeout": "sk", "env": "uCS", "nice": "n", "stdbuf": "ioe"}


def word_end(s, i):
    """End of the shell word that starts at s[i]: quotes, `$( … )` and `${ … }` followed to their close."""
    stack = []
    while i < len(s):
        c, top = s[i], (stack[-1] if stack else None)
        if top == "'":
            if c == "'":
                stack.pop()
        elif c == "\\":
            i += 2
            continue
        elif s.startswith("$(", i) or s.startswith("${", i):
            stack.append(s[i + 1])
            i += 2
            continue
        elif top == '"':
            if c == '"':
                stack.pop()
        elif c in "'\"":
            stack.append(c)
        elif c == "(" and top == "(":
            stack.append("(")
        elif (c == ")" and top == "(") or (c == "}" and top == "{"):
            stack.pop()
        elif not stack and (c.isspace() or c in ";&|"):
            return i
        i += 1
    return i


def command_text(code, masked, i):
    """(raw, masked) of the command that starts at i, up to its end at its own level, with every nested `$( … )`, `( … )`
    and backtick group blanked to underscores of the same length: the options after a substitution still count."""
    inside_tick = masked[:i].count("`") % 2 == 1
    depth, tick, j, raw, msk = 0, False, i, [], []
    while j < len(masked):
        c = masked[j]
        if depth == 0 and not tick and (c in ";&|\n)" or (c == "`" and inside_tick)):
            break
        if c in "()`" or masked.startswith("$(", j):
            width = 2 if masked.startswith("$(", j) else 1
            depth += 1 if c in "($" else -1 if c == ")" else 0
            tick = not tick if c == "`" else tick
            raw.append("_" * width)
            msk.append("_" * width)
            j += width
            continue
        nested = depth > 0 or tick
        raw.append("_" if nested else code[j])
        msk.append("_" if nested else c)
        j += 1
    return "".join(raw), "".join(msk)


def set_changes(code):
    """(turned on, turned off) by one `set` line: short flags and -o names, errexit and nounset read as e and u."""
    m = re.match(r"^\s*set\s+(.*)$", code)
    on, off = set(), set()
    if not m:
        return on, off
    toks, i = m.group(1).split(), 0
    while i < len(toks):
        t = toks[i]
        if re.match(r"^[-+][a-zA-Z]+$", t):
            dest = on if t[0] == "-" else off
            dest.update(t[1:].replace("o", ""))
            if "o" in t[1:] and i + 1 < len(toks):
                name = toks[i + 1]
                dest.add({"errexit": "e", "nounset": "u"}.get(name, name))
                i += 1
        i += 1
    return on, off


def span_after(entries, k, closer):
    """Index of the first entry after k whose code matches closer, else len(entries) - 1."""
    for i in range(k + 1, len(entries)):
        if closer(entries[i][1]):
            return i
    return len(entries) - 1


def gate_body(text):
    """The normalised statements of write() in a script text, or None when it has none."""
    entries = logical_lines(text)
    for k, (_n, code, _m) in enumerate(entries):
        if re.match(r"^\s*(?:function\s+)?write\s*\(\s*\)", code):
            end = k if code.rstrip().endswith("}") else span_after(entries, k, lambda c: c.strip() == "}")
            return [" ".join(c.split()) for _n2, c, _m2 in entries[k:end + 1] if c.strip()]
    return None


def branch_bodies(dtext):
    """{label: [statement, ...]} of the final dispatch, the verdict echo left out."""
    out = {}
    for chunk in dtext.split(";;"):
        m = re.match(r"\s*\(?\s*([\w*|\s-]+?)\s*\)(.*)$", chunk, re.S)
        if not m:
            continue
        stmts = [st.strip() for st in re.split(r"[\n;]", m.group(2)) if st.strip()]
        stmts = [st for st in stmts if not re.search(r"VERDICT\s+\w+\s+ok", st)]
        for lab in m.group(1).split("|"):
            out[lab.strip()] = stmts
    return out


def function_spans(entries):
    """{name: set of entry indexes of its body}, for `name() {` definitions."""
    spans = {}
    for k, (_n, code, _m) in enumerate(entries):
        m = re.match(r"^\s*(?:function\s+)?([A-Za-z_][\w-]*)\s*\(\s*\)", code)
        if m:
            end = k if code.rstrip().endswith("}") else span_after(entries, k, lambda c: c.strip() == "}")
            spans[m.group(1)] = set(range(k, end + 1))
    return spans


def write_target(code, i):
    """The offset of the command a `write` call at code[i] runs: past the word and the plan line, whatever quotes it holds."""
    j = i + len("write")
    j += len(code[j:]) - len(code[j:].lstrip())
    c = word_end(code, j)
    return c + len(code[c:]) - len(code[c:].lstrip())
