"""Parameter checks: a value reaches the script through its values block and quoted expansions only."""
import re

from baton_parts.domain.shell import word_end

IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
REF_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+|[@*#?$!-]")
SHELLS = ("bash", "sh", "zsh", "dash", "ksh")
DATA_OPTS = {"gh": ("-F", "--field"), "curl": ("-d", "--data", "--data-binary", "--data-urlencode", "--data-ascii", "--json",
                                               "-F", "--form")}


def shell_refs(code):
    """[(name, form, ctx, start, end)] of the parameter expansions and bare identifiers of one logical line of shell (comments
    and heredoc bodies dropped). form: plain ($NAME, $1, $@), brace (${NAME}), op (any other ${…}: an operator, ${#…}),
    indirect (${!…}) or bare (an identifier outside quotes, not after $: an assignment, a read, arithmetic). ctx: d inside
    double quotes, c outside. Single-quoted text is skipped; $( … ), $(( … )), backticks and the word of ${…} nest."""
    out, i, n, stack = [], 0, len(code), [("c", "")]
    while i < n:
        kind, closer = stack[-1]
        ch = code[i]
        if ch == "\\":
            i += 2
            continue
        if closer and code.startswith(closer, i):
            stack.pop()
            i += len(closer)
            continue
        if kind in ("d", "w"):                          # inside "…", or the word of a ${…} inside "…"
            if ch == '"':
                stack.pop() if kind == "d" else stack.append(("d", ""))
            elif ch == "`":
                stack.append(("c", "`"))
            elif ch == "$":
                i = shell_dollar(code, i, "d", out, stack)
                continue
            i += 1
            continue
        if ch == "'":
            j = code.find("'", i + 1)
            i = n if j < 0 else j + 1
        elif ch in '"`(':
            stack.append({'"': ("d", ""), "`": ("c", "`"), "(": ("c", ")")}[ch])
            i += 1
        elif ch == "$":
            i = shell_dollar(code, i, "c", out, stack)
        else:
            m = IDENT.match(code, i)
            if m and (i == 0 or not (code[i - 1].isalnum() or code[i - 1] == "_")):
                out.append((m.group(0), "bare", "c", i, m.end()))
                i = m.end()
            else:
                i += 1
    return out


def shell_dollar(code, i, ctx, out, stack):
    """Read the expansion at code[i] == '$' into `out`; the index after it."""
    j = i + 1
    if code.startswith("((", j) or code.startswith("(", j):
        k = 2 if code.startswith("((", j) else 1
        stack.append(("c", ")" * k))
        return j + k
    if code.startswith("{", j):
        k = j + 1
        pre = code[k] if k < len(code) and code[k] in "!#" else ""
        if pre == "#" and code.startswith("}", k + 1):          # ${#}: the number of positional parameters
            out.append(("#", "brace", ctx, i, k + 2))
            return k + 2
        m = REF_NAME.match(code, k + len(pre))
        e = m.end() if m else k + len(pre)
        name = m.group(0) if m else ""
        if not pre and code.startswith("}", e):
            out.append((name, "brace", ctx, i, e + 1))
            return e + 1
        out.append((name, "indirect" if pre == "!" else "op", ctx, i, e))
        stack.append(("c" if ctx == "c" else "w", "}"))
        return e
    if ctx == "c" and code.startswith("'", j):                  # $'…'
        k = j + 1
        while k < len(code) and code[k] != "'":
            k += 2 if code[k] == "\\" else 1
        return k + 1
    m = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9]|[@*#?$!-]").match(code, j)
    if m:
        out.append((m.group(0), "plain", ctx, i, m.end()))
        return m.end()
    return j


def cmd_words(code, i, end):
    """[(word, start, end)] of the shell words of code[i:end]."""
    out, j = [], i
    while j < end:
        while j < end and code[j].isspace():
            j += 1
        if j >= end:
            break
        e = max(j + 1, min(word_end(code, j), end))
        out.append((code[j:e], j, e))
        j = e
    return out


SEGMENT_SAFE_OPS = re.compile(r":?[-=?+]|%")


def assigned_values(code, masked):
    """[(name, value text)] of the assignments of one logical line: NAME=…, NAME+=… (also after local, declare, export,
    readonly), `for NAME in …` and `printf -v NAME …` (those two end at the first ; & | outside quotes: masked tells)."""
    out = []
    for name, form, _ctx, a, b in shell_refs(code):
        if form != "bare" or (a and code[a - 1] not in " \t;&|(`"):
            continue
        k = b + 2 if code.startswith("+=", b) else b + 1 if code.startswith("=", b) else None
        if k is None or k >= len(code) or code[k].isspace():
            continue
        if code[k] == "`":
            e = code.find("`", k + 1)
            e = len(code) if e < 0 else e + 1
        elif code[k] == "(":
            depth, e = 0, k
            while e < len(code):
                depth += {"(": 1, ")": -1}.get(code[e], 0)
                e += 1
                if depth == 0:
                    break
        else:
            e = word_end(code, k)
        out.append((name, code[k:e]))
    for rx in (r"(?:^|[;&|(\s])for\s+([A-Za-z_][A-Za-z0-9_]*)\s+in\s",
               r"(?:^|[;&|(\s])printf\s+-v\s*[\"']?([A-Za-z_][A-Za-z0-9_]*)(?:\[[^]]*\])?[\"']?\s"):
        for m in re.finditer(rx, code):
            stop = re.compile(r"[;&|\n]").search(masked, m.end())
            out.append((m.group(1), code[m.end():stop.start() if stop else len(code)]))
    return out


def split_substs(text):
    """(text with every $( … ) and backtick substitution cut out, [each substitution's inner text])."""
    outer, inner, i = [], [], 0
    while i < len(text):
        if text.startswith("$(", i) and not text.startswith("$((", i):
            depth, e = 0, i + 1
            while e < len(text):
                depth += {"(": 1, ")": -1}.get(text[e], 0)
                e += 1
                if depth == 0:
                    break
            inner.append(text[i + 2:e - 1])
            i = e
        elif text[i] == "`":
            e = text.find("`", i + 1)
            e = len(text) if e < 0 else e + 1
            inner.append(text[i + 1:e - 1])
            i = e
        else:
            outer.append(text[i])
            i += 1
    return "".join(outer), inner


SEGMENT_CMD = re.compile(r"(?:^|[\s;&|(/=])(?:dirname|basename)(?![\w.-])")     # behind any wrapper: env, command -p, X=y


def carriers_of(entries, names):
    """The names that hold a parameter's value or a part of it: the P_ names, and every variable assigned text that holds one
    of them (a copy, a value inside a longer string, printf -v) or a dirname or basename of one, followed to a fixed point.
    The output of any other command that reads a value (gh api, git) is not a part of it: a text tool is a residual."""
    pairs = [(n, split_substs(v)) for _n, code, masked in entries for n, v in assigned_values(code, masked)]
    held = set(names)
    while True:
        more = set(n for n, (outer, inner) in pairs if n not in held and (
            reads_any(outer, held) or any(SEGMENT_CMD.search(x) and reads_any(x, held) for x in inner)))
        if not more:
            return held
        held |= more


def reads_any(text, names):
    return any(m.group(1) in names for m in re.finditer(r"\$\{?[#!]?([A-Za-z_][A-Za-z0-9_]*)", text))


def subst_end(masked, s):
    """The index after the `$( … )` or backtick substitution that opens at masked[s] (quoted text is masked)."""
    if masked[s] == "`":
        e = masked.find("`", s + 1)
        return len(masked) if e < 0 else e + 1
    depth, e = 0, s + 1
    while e < len(masked):
        depth += {"(": 1, ")": -1}.get(masked[e], 0)
        e += 1
        if depth == 0:
            break
    return e


def basename_exempt(code, masked, s):
    """True when the substitution opening at s is in a word that starts with a literal ./ (`./"$(basename …)"`,
    `n="./$(…)"`) or comes after a `--` word of the command that reads it."""
    j = s
    while j > 0 and not masked[j - 1].isspace() and masked[j - 1] not in ";&|()`":
        j -= 1
    assign = re.match(r"[A-Za-z_][A-Za-z0-9_]*\+?=", code[j:s])
    word = code[j + (assign.end() if assign else 0):s].replace('"', "").replace("'", "")
    if word.startswith("./"):
        return True
    if assign:                                          # `local -- x=$(…)`: that -- ends local's options, not the reader's
        return False
    c, depth = j, 0                                     # back to the start of the command, over a closed $( … )
    while c > 0:
        ch = masked[c - 1]
        if ch == ")":
            depth += 1
        elif ch == "(" and depth:
            depth -= 1
        elif depth == 0 and ch in ";&|(`":
            break
        c -= 1
    return "--" in masked[c:j].split()
