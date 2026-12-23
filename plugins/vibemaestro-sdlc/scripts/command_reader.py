"""The kit's command reader: which simple commands of a Bash command reach the session, read as a shell reads them, and the
readers a rule names with `applyWhen: "reader:<name>"` (rules.py). One pass, linear in the command's length, under a time limit;
no regular expression ever runs on the whole command line. Standard library only (Python 3.8+), no file or network access."""
import posixpath
import re
import time


READER_SECONDS = 0.5         # each reader call; past it the reader gives up and the rule does not match


class _Late(Exception):
    """The reader ran past its deadline."""


class _Clock:
    """Raises _Late once `seconds` have passed; reads the clock on the first step and once every 1024 steps after."""

    def __init__(self, seconds):
        self.deadline, self.k = time.monotonic() + seconds, 0

    def step(self):
        self.k += 1
        if self.k & 1023 == 1 and time.monotonic() > self.deadline:      # the first step, then every 1024th
            raise _Late()


# words before the program that leave its output to the session: shell keywords, `{`, `!` and wrappers that run the next word
_LEADS = frozenset(("!", "{", "do", "then", "else", "elif", "if", "while", "until", "time", "command", "env", "nohup", "sudo"))


_ASSIGN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")


def _skip_bodies(s, i, heredocs, clock):
    """The index after the heredoc bodies [(delimiter, tabs stripped)] that start at i, each ending at its delimiter line."""
    n = len(s)
    for delim, tabs in heredocs:
        while i < n:
            clock.step()
            j = s.find("\n", i)
            j = n if j < 0 else j
            line, i = s[i:j], j + 1
            if (line.lstrip("\t") if tabs else line) == delim:
                break
    return min(i, n)


def _arith_end(s, i, clock):
    """The index after the `))` that closes the arithmetic `((` whose second `(` is at i-1; len(s) when it never closes."""
    depth, n = 2, len(s)
    while i < n and depth:
        clock.step()
        depth += (s[i] == "(") - (s[i] == ")")
        i += 1
    return i


# a word that opens or closes a group when it is a command's first word (after _LEADS): a pipe or a redirect after the closer
# filters every command inside, as after `( )`
_OPENS = frozenset(("if", "while", "until", "for", "select", "case", "{"))
_CLOSES = frozenset(("fi", "done", "esac", "}"))


def simple_commands(cmd, clock):
    """[(words, stdin_file)] of each simple command of `cmd` whose stdout reaches the session, read as a shell reads it in one pass:
    quotes, `\\` escapes and line joins, `#` comments, heredoc bodies, `( )` groups and the groups of `if … fi`, `for`/`while`/
    `until … done`, `case … esac` and `{ … }`; a command is left out when its stdout, or that of a group around it, goes into a
    pipe or a file, or when it runs inside `$( )`, `<( )`, `>( )` or backticks (captured; read with the same rules, so a heredoc
    or a quote inside cannot hide what follows). `(( ))` and `$(( ))` are arithmetic. `stdin_file`: a `<` names a file. Raises
    _Late when `clock` (_Clock) runs out. Known limit: a substitution counts as captured even where its output prints."""
    s = cmd.replace("\r\n", "\n")
    n = len(s)
    out, parent, kind, filtered, stack, heredocs, saved = [], [], [], set(), [], [], []
    st = {"word": [], "has": False, "target": None, "dq": False}   # target: the redirect the next word belongs to

    def new_cmd():
        return {"words": [], "file": False, "stdin": False, "group": stack[-1] if stack else None, "tail": None, "lead": True}
    cur = [new_cmd()]

    def open_group(k):
        parent.append(stack[-1] if stack else None)
        kind.append(k)
        stack.append(len(kind) - 1)
        if k in ("sub", "tick"):
            filtered.add(stack[-1])
        return stack[-1]

    def end_word():
        c = cur[0]
        if st["has"]:
            w, t = "".join(st["word"]), st["target"]
            if t is None:
                if c["lead"] and w in _OPENS:
                    c["group"] = open_group("kw")
                elif c["lead"] and w in _CLOSES and stack and kind[stack[-1]] == "kw":
                    c["tail"] = stack.pop()
                    c["group"] = stack[-1] if stack else None
                c["lead"] = c["lead"] and (w in _LEADS or w in _OPENS or w in _CLOSES or bool(_ASSIGN.match(w)))
                c["words"].append(w)
            elif t == "out":
                c["file"] = c["file"] or not (w.isdigit() or w == "-")   # `>&2`, `>&-` move or close stdout: not a file
            elif t == "in":
                c["stdin"] = True
            elif t.startswith("heredoc"):
                heredocs.append((w, t == "heredoc-"))
            st["target"] = None
        st["word"], st["has"] = [], False

    def end_cmd(piped):
        end_word()
        st["target"] = None
        c = cur[0]
        if c["tail"] is not None and (piped or c["file"]):
            filtered.add(c["tail"])
        if c["words"]:
            out.append((c, piped))
        cur[0] = new_cmd()

    def add(text):
        st["word"].append(text)
        st["has"] = True

    def enter(k):                                             # a substitution: its commands are read, then the word resumes
        saved.append((cur[0], st["word"], st["has"], st["target"], st["dq"]))
        st["word"], st["has"], st["target"], st["dq"] = [], False, None, False
        open_group(k)
        cur[0] = new_cmd()

    def leave():
        end_cmd(False)
        stack.pop()
        cur[0], st["word"], st["has"], st["target"], st["dq"] = saved.pop()
        add("$")

    i = 0
    while i < n:
        clock.step()
        c, nxt = s[i], s[i + 1:i + 2]
        if not st["dq"] and (c == ")" or c == "`" and st["has"] and cur[0]["lead"] and "".join(st["word"]) in _CLOSES):
            end_word()                                        # a closer word (`fi`, `done`) ends its group before `)` or ` is read
        top = kind[stack[-1]] if stack else None
        if st["dq"]:                                          # inside "…": only \, $( and ` are special
            if c == '"':
                st["dq"], i = False, i + 1
            elif c == "\\":
                if nxt != "\n":
                    add(nxt)
                i += 2
            elif c == "$" and s.startswith("((", i + 1):
                add("$")
                i = _arith_end(s, i + 3, clock)
            elif c == "$" and nxt == "(":
                enter("sub")
                i += 2
            elif c == "`":
                enter("tick")
                i += 1
            else:
                add(c)
                i += 1
        elif c == "\\":
            if nxt != "\n":                                   # `\` and a newline join two lines: nothing
                add(nxt)
            i += 2
        elif c == "'":
            j = s.find("'", i + 1)
            j = n if j < 0 else j
            add(s[i + 1:j])
            i = j + 1
        elif c == '"':
            add("")
            st["dq"], i = True, i + 1
        elif c == "`":
            if top == "tick":
                leave()
            else:
                enter("tick")
            i += 1
        elif c == "$" and s.startswith("((", i + 1):
            add("$")
            i = _arith_end(s, i + 3, clock)
        elif c == "(" and nxt == "(" and not st["has"] and cur[0]["lead"]:      # `(( ))` at a command's start
            i = _arith_end(s, i + 2, clock)
        elif c in "$<>" and nxt == "(":                       # `$( )`, `<( )`, `>( )`: captured
            enter("sub")
            i += 2
        elif c == "#" and not st["has"]:
            j = s.find("\n", i)
            i = n if j < 0 else j
        elif c in " \t":
            end_word()
            i += 1
        elif c == "&" and nxt == ">":                         # `&>`, `&>>`: stdout and stderr into a file
            end_word()
            i += 3 if s[i + 2:i + 3] == ">" else 2
            st["target"] = "out"
        elif c in "<>":
            w = "".join(st["word"]) if st["has"] else ""
            fd = w if w.isdigit() else None
            if fd is not None:
                st["word"], st["has"] = [], False
            end_word()
            if c == ">":
                i += 2 if nxt in (">", "|") else 1
                i += s[i:i + 1] == "&"                        # `>&N` copies fd N; `>&file` is `&>file`
                st["target"] = "out" if fd in (None, "1") else "other"
            elif s.startswith("<<<", i):
                i, st["target"] = i + 3, "other"
            elif s.startswith("<<-", i):
                i, st["target"] = i + 3, "heredoc-"
            elif nxt == "<":
                i, st["target"] = i + 2, "heredoc"
            else:
                i += 2 if nxt in ("&", ">") else 1
                st["target"] = "in" if fd in (None, "0") else "other"
        elif c in ";&|\n()":
            two = s[i:i + 2]
            if two in ("||", "&&", ";;"):
                end_cmd(False)
                i += 2
                continue
            if c == "|":
                end_cmd(True)
                i += 2 if two == "|&" else 1
                continue
            if c == ")" and top == "sub":
                leave()
                i += 1
                continue
            end_cmd(False)
            if c == "(":
                open_group("paren")
                cur[0] = new_cmd()
            elif c == ")" and top == "paren":                 # a `)` in a `case` pattern (top: kw) closes nothing
                cur[0]["tail"] = stack.pop()
                cur[0]["group"] = stack[-1] if stack else None
            i += 1
            if c == "\n":                                     # the heredoc bodies start on the next line
                i = _skip_bodies(s, i, heredocs, clock)
                del heredocs[:]
        else:
            add(c)
            i += 1
    while saved:                                              # an unclosed substitution: what it held stays captured
        leave()
    end_cmd(False)
    gone = []                                                 # gone[g]: g or a group around it is filtered; a parent comes first
    for g, p in enumerate(parent):
        gone.append(g in filtered or (p is not None and gone[p]))
    return [(c["words"], c["stdin"]) for c, piped in out
            if not piped and not c["file"] and not (c["group"] is not None and gone[c["group"]])]


_GIT_OPT_ARG = ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env")


def prints_long(words, stdin_file):
    """True when the simple command prints a long output unfiltered: `cat` of a file, `gh api` without a filter, `gh run view`
    with a log, `git log` with no limit. Leading assignments and _LEADS words are skipped."""
    k = 0
    while k < len(words) and (words[k] in _LEADS or _ASSIGN.match(words[k])):
        k += 1
    if k == len(words):
        return False
    prog, args = posixpath.basename(words[k]), words[k + 1:]
    if prog == "cat":
        return stdin_file or any(not a.startswith("-") for a in args)
    if prog == "gh" and args[:1] == ["api"]:
        return not any(a in ("--jq", "--template", "--silent") or a.startswith(("--jq=", "--template="))
                       or (a.startswith(("-q", "-t")) and not a.startswith("--")) for a in args)
    if prog == "gh" and args[:2] == ["run", "view"]:
        return any(a in ("--log", "--log-failed") for a in args)
    if prog == "git":
        i = 0
        while i < len(args) and args[i].startswith("-"):
            i += 2 if args[i] in _GIT_OPT_ARG else 1
        if args[i:i + 1] != ["log"]:
            return False
        return not any(a == "-n" or re.fullmatch(r"-n?[0-9]+", a)
                       or a.startswith(("--max-count", "--since", "--after", "--until")) for a in args[i + 1:])
    return False


READERS = {"prints-long": prints_long}


def reader_matches(name, command, seconds=READER_SECONDS):
    """True when a simple command of `command` that reaches the session passes the reader `name`, all within `seconds`. An unknown
    name, a reader past its time limit or one that fails never matches."""
    fn = READERS.get(name)
    if fn is None:
        return False
    clock = _Clock(seconds)
    try:
        for words, stdin_file in simple_commands(command, clock):
            clock.step()
            if fn(words, stdin_file):
                return True
    except Exception:                          # _Late, and anything a strange command trips
        pass
    return False
