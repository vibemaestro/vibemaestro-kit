"""A shell command as text: its segments, and the words that may stand before the command one runs."""


def segments(cmd, heredoc=False):
    """[(text, flags)]: the command split at unquoted `;`, `&`, `|`, `(`, `)` and newlines. flags holds `expansion` ($, a
    backtick or a leading ~ outside single quotes), `glob` (unquoted * ? [ {), `redirect` (unquoted < >) and `open` (a quote
    left open). With `heredoc`, the body of a here-document (`<<` or `<<-`, not `<<<`) is skipped: it is a command's input,
    not a command, and its line `brain owner …` or its apostrophe is no word of the command. The segment holding the
    `<<` keeps its `redirect` flag, so a command with a here-document is never literal. A body is skipped only up to its
    closing line: a `<<` with no such line after it (a shift, as in `$((1<<2))`, `$[1<<2]` or `${a[1<<0]}`) skips nothing,
    so the lines after it stay commands (review rounds 1 and 2)."""
    out, cur, flags, docs = [], [], set(), []
    q, i, n, start = None, 0, len(cmd), True
    while i < n:
        c = cmd[i]
        if q == "'":
            cur.append(c)
            q = None if c == "'" else q
            i += 1
            continue
        if c in "\r\x0b\x0c":
            flags.add("control")                    # shlex reads \r as a space, bash as a character (round 1)
        if q == '"':
            if c == "\\":
                flags.add("escape")                 # bash and shlex unescape different sets inside double quotes
            if c in "$`":
                flags.add("expansion")
            cur.append(c)
            q = None if c == '"' else q
            i += 1
            continue
        if c == "\\":
            flags.add("escape")
            cur.append(cmd[i:i + 2])
            i += 2
            start = False
            continue
        if c in "'\"":
            q = c
        elif c == "#" and start:
            while i < n and cmd[i] != "\n":
                i += 1
            continue
        elif c in ";&|()\n":
            out.append(("".join(cur), flags))
            cur, flags, start = [], set(), True
            i += 1
            if c == "\n" and docs:
                i, docs = skip_bodies(cmd, i, docs), []
            continue
        elif c in "<>":
            flags.add("redirect")
            if heredoc and cmd.startswith("<<", i):     # `<<<` has no word: its third `<` stops here_delim
                docs += [d for d in [here_delim(cmd, i + 2)] if d]
                cur.append("<<")
                i += 2
                start = False
                continue
        elif c in "$`~":
            flags.add("expansion")                  # ~ after `=` or `:` is expanded too, so any unquoted ~
        elif c in "*?[{":
            flags.add("glob")
        cur.append(c)
        start = c.isspace()
        i += 1
    if q:
        flags.add("open")
    out.append(("".join(cur), flags))
    return [(t, f) for t, f in out if t.strip()]


def here_delim(cmd, i):
    """(word, strip tabs) of the here-document whose operator ends just before `i`, or None: the word after an optional `-`
    and blanks, with its quotes and backslashes removed, as bash compares it to each body line."""
    strip = cmd[i:i + 1] == "-"
    if strip:
        i += 1
    while i < len(cmd) and cmd[i] in " \t":
        i += 1
    word, q = [], None
    while i < len(cmd):
        c = cmd[i]
        if q:
            if c == q:
                q = None
            else:
                word.append(c)
        elif c in "'\"":
            q = c
        elif c == "\\":
            word.append(cmd[i + 1:i + 2])
            i += 1
        elif c.isspace() or c in ";&|()<>":
            break
        else:
            word.append(c)
        i += 1
    return ("".join(word), strip) if word else None


def skip_bodies(cmd, i, docs):
    """The index after the bodies of `docs` [(word, strip tabs)] that start at `i`, one after the other. A body with no
    closing line is not skipped: bash would run it to the end of the command, but a `<<` that is a shift has none either,
    and its lines are commands; reading them as commands only keeps the deny of main."""
    for word, strip in docs:
        j = i
        while j < len(cmd):
            e = cmd.find("\n", j)
            line, j = (cmd[j:], len(cmd)) if e < 0 else (cmd[j:e], e + 1)
            if (line.lstrip("\t") if strip else line) == word:
                i = j
                break
    return i


def command_of(inp):
    ti = inp.get("tool_input")
    c = ti.get("command") if isinstance(ti, dict) else None
    return c if isinstance(c, str) else ""


# words that can stand before the command a segment runs: shell keywords and wrappers (their `-` options are skipped too)
LEAD = {"!", "{", "(", "if", "then", "elif", "else", "do", "while", "until", "time", "exec", "command", "builtin", "env",
        "nohup", "nice", "stdbuf", "timeout"}
