"""The bare-launcher trap: what a shell command line runs, read from its text alone."""
import os

from vsdlc_parts.domain.constants import (
    ASSIGNMENT, BARE_DELIM, KEYWORDS, LAUNCHER_NAMES, LAUNCHER_SUBS, PYTHON, QUOTED_DELIM, SHELLS, SHELL_OP_CHARS, WRAPPERS
)


def _shell_scan(cmd):
    """(words, operators) of a command line read like the shell does at its top level. A word is (its text after quote
    removal, the number of operators before it); an operator is a run of `|&;<>()` outside quotes, `newline` for an unquoted
    line end, `$(` or a backtick for a command substitution outside single quotes, `#` for a comment (a `#` that starts a
    word; the rest of the line is skipped). A backslash escapes one character and a backslash-newline joins the lines; `$'…'`
    honours its backslash escapes. A heredoc body is read as command lines, on purpose: whether a shell runs it (`bash
    <<EOF`, `cat <<EOF | bash`, `. /dev/stdin`) is not decidable here, so a launcher line in it warns too."""
    words, ops, cur, inword, i, n = [], [], [], False, 0, len(cmd)

    def end():
        if inword:
            words.append(("".join(cur), len(ops)))
        return [], False

    while i < n:
        c = cmd[i]
        if c == "\\":
            if cmd[i + 1:i + 2] != "\n":                  # a backslash-newline is removed: the word goes on
                cur.append(cmd[i + 1:i + 2])
                inword = True
            i += 2
        elif c == "$" and cmd.startswith("$'", i):       # ANSI-C quoting: `\'` does not end it
            j = i + 2
            while j < n and cmd[j] != "'":
                j += 2 if cmd[j] == "\\" else 1
            cur.append(cmd[i + 2:j])
            inword, i = True, j + 1
        elif c == "'":
            j = cmd.find("'", i + 1)
            j = n if j < 0 else j
            cur.append(cmd[i + 1:j])
            inword, i = True, j + 1
        elif c == '"':
            inword, i = True, i + 1
            while i < n and cmd[i] != '"':
                if cmd[i] == "\\" and i + 1 < n:
                    cur.append(cmd[i + 1])
                    i += 2
                    continue
                if cmd[i] == "`" or cmd.startswith("$(", i):
                    ops.append(cmd[i] if cmd[i] == "`" else "$(")
                cur.append(cmd[i])
                i += 1
            i += 1
        elif c in " \t\r":
            cur, inword = end()
            i += 1
        elif c == "#" and not inword:
            j = cmd.find("\n", i)
            ops.append("#")
            i = n if j < 0 else j
        elif c == "\n":
            cur, inword = end()
            ops.append("newline")
            i += 1
        elif c == "`" or cmd.startswith("$(", i):
            cur, inword = end()
            ops.append("`" if c == "`" else "$(")
            i += 1 if c == "`" else 2
        elif c in SHELL_OP_CHARS:
            cur, inword = end()
            j = i
            while j < n and cmd[j] in SHELL_OP_CHARS:
                j += 1
            ops.append(cmd[i:j])
            i = j
        else:
            cur.append(c)
            inword, i = True, i + 1
    end()
    return words, ops


def _segments(words):
    """{operator count: the words of that simple command}."""
    segs = {}
    for w, k in words:
        segs.setdefault(k, []).append(w)
    return segs


def _call_in(words):
    """The subcommand of a `<launcher> sign|run|go` pair anywhere in `words`, else None."""
    for a, b in zip(words, words[1:]):
        if os.path.basename(a) in LAUNCHER_NAMES and b in LAUNCHER_SUBS:
            return b
    return None


def _launcher_call(words):
    """(subcommand, prefix) of the first launcher call among `words`: in a simple command whose command word (after
    assignments and keywords such as `do` or `{`) is the launcher (`…/baton`, or a python running `baton.py`) followed by
    sign, run or go, or a wrapper (`time`, `env`, `sudo`, `xargs` …) with such a pair among its arguments. `prefix` names an
    assignment or a wrapper before it, "" when none stands there. (None, "") when there is no such call."""
    for seg in _segments(words).values():
        i, prefix = 0, ""
        while i < len(seg) and (ASSIGNMENT.match(seg[i]) or seg[i] in KEYWORDS):
            prefix = prefix or ("a variable assignment" if ASSIGNMENT.match(seg[i]) else "")
            i += 1
        if i >= len(seg):
            continue
        cmd = os.path.basename(seg[i])
        if cmd in WRAPPERS:                               # it runs a command among its arguments, after options of its own
            sub = _call_in(seg[i + 1:])
            if sub:
                return sub, prefix or "a `%s` prefix" % cmd
        elif PYTHON.match(cmd):
            rest = seg[i + 1:]
            for j, w in enumerate(rest[:-1]):
                if os.path.basename(w) == "baton.py":
                    if rest[j + 1] in LAUNCHER_SUBS:
                        return rest[j + 1], prefix
                    break
        elif cmd in LAUNCHER_NAMES and i + 1 < len(seg) and seg[i + 1] in LAUNCHER_SUBS:
            return seg[i + 1], prefix
    return None, ""


def _wrapped_call(words, depth=0):
    """The subcommand of a launcher call that a shell or eval runs from its arguments (`bash -lc '<launcher> go …'`, `env
    bash -c …`, `eval <launcher> go …`), nested up to three wrappers deep, else None. One shell word per simple command and
    each argument read once, so the scan stays linear."""
    if depth > 3:
        return None
    for seg in _segments(words).values():
        j = next((j for j, w in enumerate(seg) if os.path.basename(w) in SHELLS), None)
        if j is None:
            continue
        args = [a for a in seg[j + 1:] if not a.startswith("-")]
        for t in ([" ".join(args)] if os.path.basename(seg[j]) == "eval" else args):
            inner = _shell_scan(t.strip())[0]
            sub = _launcher_call(inner)[0] or _wrapped_call(inner, depth + 1)
            if sub:
                return sub
    return None


def _go_script_word(words):
    """The index of the script word of the first launcher `go` among `words` (after `--by coordinator-auto` and `--`), else None."""
    for i in range(1, len(words)):
        if words[i] == "go" and os.path.basename(words[i - 1]) in LAUNCHER_NAMES:
            j = i + 1
            j += 2 if words[j:j + 2] == ["--by", "coordinator-auto"] else 0
            j += 1 if words[j:j + 1] == ["--"] else 0
            return j if j < len(words) else None
    return None


def stdin_go(cmd):
    """The one-call baton: ("", its first line) when `cmd` is exactly `<launcher> go [--by coordinator-auto] - [args…]
    <<'DELIM'` (or "DELIM"), the script, a line `DELIM`, and nothing but blank lines after it; (why not, None) for any other
    heredoc on a `go -`; (None, None) when `cmd` is not a heredoc on a `go -`. With a quoted delimiter the shell expands nothing in
    the body and hands it to baton as stdin; the first line equal to DELIM ends it, and whatever follows is a command of its own."""
    if not isinstance(cmd, str) or "\n" not in cmd:
        return None, None
    first, rest = cmd.split("\n", 1)
    words, ops = _shell_scan(first.strip(" \t"))    # bash's blanks only: a leading \x1c stays in the command word
    texts = [w for w, _n in words]
    j = _go_script_word(texts)
    if j is None or texts[j] != "-" or not any(o.startswith("<<") for o in ops):
        return None, None
    if "\r" in cmd:                                # to bash a CR is a character: `<<'E'\r` makes the delimiter `E\r` (round 1)
        return "a carriage return, which bash keeps in the delimiter and the lines, so the heredoc may end elsewhere", None
    if "<<-" in first:                              # the scan reads `<<-E` as `<<` and a word `-E`
        return "`<<-`, a tab-stripped heredoc", None
    other = [o for o in ops if o != "<<"]
    if other or ops.count("<<") != 1:
        return "more than the heredoc on the first line (%s)" % ", ".join("`%s`" % o for o in other or ops), None
    if [n for _w, n in words[:-1]] != [0] * (len(words) - 1) or words[-1][1] != 1:
        return "text after the heredoc's delimiter on the first line", None
    sub, prefix = _launcher_call([(w, n) for w, n in words if n == 0])
    if sub != "go" or prefix:
        return prefix or "the launcher not first on the line", None
    m = QUOTED_DELIM.search(first)
    if not m:
        if BARE_DELIM.search(first):
            return ("an unquoted delimiter: the shell expands `$(…)`, backticks and variables in the body before baton reads a "
                    "byte"), None
        return "a delimiter other than one quoted word", None
    delim = m.group(1) or m.group(2)
    lines = rest.split("\n")
    if delim not in lines:
        return "no line `%s` closes the heredoc" % delim, None
    if any(x.strip(" \t") for x in lines[lines.index(delim) + 1:]):     # bash's blanks only, not Python's Unicode ones
        return ("text after the first line `%s`, where the shell ends the heredoc and runs the rest as commands (the script itself "
                "must hold no such line)" % delim), None
    return "", first


def launcher_trap(cmd):
    """The warning for a launcher call (`sign`, `run`, `go`) sent inside a compound command, behind a prefix or inside a
    shell wrapper, else "". Said on EVERY such command, never once per session: no permission rule matches it, so the
    classifier decides, and it denied a piped `run` of a guarded merge three times."""
    if not isinstance(cmd, str):
        return ""
    why, _first = stdin_go(cmd)
    if why == "":
        return ""
    if why:
        return ("BatonRun: this launcher `go -` heredoc is not a shape that runs (%s): an unquoted delimiter or a later line runs "
                "outside the baton, and Claude Code blocks a heredoc that holds a baton skeleton in any shape. Write the script to a "
                "fresh path and `go <path>` in the same response." % why)
    words, ops = _shell_scan(cmd.strip())
    sub, prefix = _launcher_call(words)
    found = [prefix] if prefix else []
    for op in ops:
        what = ("a newline" if op == "newline" else "a comment `#`" if op == "#"
                else "a command substitution `%s`" % op if op in ("$(", "`")
                else "a redirect `%s`" % op if ">" in op or "<" in op else "`%s`" % op)
        if what not in found:
            found.append(what)
    if sub is None:
        sub = _wrapped_call(words)
        found += ["a shell wrapper"] if sub else []
    if sub is None and "\n" in cmd:                    # a quote left open in a heredoc body (`don't`) hides no later line
        for line in cmd.split("\n"):
            sub = _launcher_call(_shell_scan(line.strip())[0])[0]
            if sub:
                found += [] if "a newline" in found else ["a newline"]
                break
    if sub is None or not found:
        return ""
    return ("BatonRun: this launcher `%s` command is not bare (%s, outside quotes). The allow rule for `<launcher> %s` will "
            "not match it, so the auto-mode classifier decides (it denied a piped `run` of a guarded merge). Send the launcher bare, one "
            "command per call, the directory set in an earlier call: `run` and `go` print one line when they hold, and the "
            "full output is under `runs/`." % (sub, ", ".join(found), sub))
