"""The shell reader's definitions that read a file name: the word a command runs, the commands of a script."""
import os
import re

from baton_parts.domain.constants import PRIVILEGED
from baton_parts.domain.param_checks import SHELLS, assigned_values, cmd_words
from baton_parts.domain.shell import (
    BLOCK_END, BLOCK_LEAD, BLOCK_OPENERS, FUNC_HEAD, HEAD, LOCAL_RUN, SEPARATORS, WRAPPERS, WRAPPER_ARGS, command_text,
    function_spans, is_dry, logical_lines, statements, write_target)


def command_word(seg):
    """The command a simple command runs: assignments, `{`, `$(` and wrappers such as `env`, `timeout 5`, `sudo -u x` skipped."""
    m = re.match(r"[^\s;|&()<>\"]+", seg[command_start(seg):])
    return os.path.basename(m.group(0)) if m else ""


def command_start(masked):
    """Index in a simple command (masked) where the command itself starts: after keywords, `{`, `$(`, a case label,
    assignments, and wrappers such as `env`, `timeout 5`, `sudo -u x`, `xargs`."""
    i = 0
    while True:
        m = HEAD.match(masked, i)
        if not m or m.end() == i:
            break
        i = m.end()
    while True:
        m = re.compile(r"\s*([^\s;|&()<>\"]+)").match(masked, i)
        if not m or os.path.basename(m.group(1)) not in WRAPPERS:
            break
        wrapper, i = os.path.basename(m.group(1)), m.end()
        while True:
            m = re.compile(r"\s+([^\s;|&()<>\"]+)").match(masked, i)
            if not m or not (m.group(1).startswith("-") or "=" in m.group(1) or re.match(r"^\d+(?:\.\d+)?[smhd]?$", m.group(1))):
                break
            i = m.end()
            if re.match(r"^-[%s]$" % WRAPPER_ARGS.get(wrapper, "_"), m.group(1)):
                m = re.compile(r"\s+\S+").match(masked, i)          # the option's value
                i = m.end() if m else i
    while i < len(masked) and masked[i].isspace():
        i += 1
    return i


def simple_commands(entries):
    """(entry index, line, segment start, command start, segment end, raw line, masked line, command word) of every simple
    command, also those inside `$( … )`, backticks and `( … )`."""
    for k, (n, code, masked) in enumerate(entries):
        masked = FUNC_HEAD.sub(lambda m: " " * len(m.group()), masked)
        pos, groups, after_group = 0, [], False
        for m in list(SEPARATORS.finditer(masked)) + [None]:
            end = m.start() if m else len(masked)
            sep = m.group(0) if m else ""
            label = sep == ")" and not groups                       # an unmatched `)` ends a case pattern
            inert = bool(groups) and groups[-1] in ("array", "label")
            if masked[pos:end].strip() and not (label or inert or after_group):
                i = pos + command_start(masked[pos:end])
                word = re.match(r"[^\s;|&()<>\"]*", masked[i:end]).group(0)
                yield k, n, pos, i, end, code, masked, os.path.basename(word)
            after_group = False
            if not m:
                break
            before = masked[:m.start()]
            if sep in ("(", "<(", ">(") or sep.startswith("$("):
                if sep == "(" and re.search(r"[A-Za-z_]\w*\+?=$", before):
                    groups.append("array")                          # `files=( … )`: words, not commands
                elif sep == "(" and re.search(r"(?:\bin|;;&?|;&)\s*$", before):
                    groups.append("label")                          # `case x in (a) …`
                else:
                    groups.append("(")
            elif sep == "`":
                if groups and groups[-1] == "`":
                    groups.pop()
                    after_group = True
                else:
                    groups.append("`")
            elif sep == ")" and groups:
                after_group = groups.pop() in ("(", "array")        # what follows continues the enclosing command
            pos = m.end()


def gh_state_in_subshell(entries):
    """Line numbers of the skeleton's `gh_state` called where its GH_STATE and its `exit` stay in a subshell: nested in
    `$( … )`, `( … )`, `<( … )` or backticks, a side of a pipe, sent to the background with `&`, or inside a `{ … }`, `if`,
    loop or `case` block that is piped or sent to the background as a whole. It splits at SEPARATORS as
    simple_commands does and reads every keyword that leads a segment (`do if`, `then {`, `time {`, `} }`). Not seen: a `$(`
    opened on an earlier line, a heredoc body, a function that wraps gh_state, `coproc`, and a case label inside `$( … )`."""
    blocks = []                                         # [piped, holds gh_state] per open block, across lines
    for n, _code, masked in entries:
        masked = FUNC_HEAD.sub(lambda m: " " * len(m.group()), masked)
        pos, groups, prev, pending = 0, [], "", None    # pending: the level of a closed block that held gh_state
        for m in list(SEPARATORS.finditer(masked)) + [None]:
            end = m.start() if m else len(masked)
            sep = m.group(0) if m else ""
            seg = masked[pos:end]
            if sep == ")" and not groups:                # a case label (`done)`, `if)`) is no keyword: drop its word
                seg = re.sub(r"\S*\s*$", "", seg)
            if seg.strip():
                k = 0
                while True:
                    kw = BLOCK_LEAD.match(seg, k)
                    if not kw:
                        break
                    if kw.group(1) in BLOCK_OPENERS:
                        blocks.append([prev == "|", False])
                    k = kw.end()
                while prev != ")":                      # `${V:-$(cmd)}`: a `}` right after `)` closes no block
                    kw = BLOCK_END.match(seg, k)
                    if not kw:
                        break
                    if blocks and blocks.pop()[1]:
                        pending = len(groups)
                    k = kw.end()
                word = re.match(r"[^\s;|&()<>\"]*", seg[k + command_start(seg[k:]):]).group(0)
                if word == "gh_state":
                    if "(" in groups or "`" in groups or prev == "|" or sep in ("|", "&") or any(b[0] for b in blocks):
                        yield n
                    for b in blocks:
                        b[1] = True
            if pending is not None and len(groups) == pending:
                if sep in ("|", "&"):
                    yield n
                    pending = None
                elif sep in (";", "&&", "||", ";;", "\n", ""):
                    pending = None
            if not m:
                break
            if sep in ("(", "<(", ">(") or sep.startswith("$("):
                groups.append("(")
            elif sep == "`":
                if groups and groups[-1] == "`":
                    groups.pop()
                else:
                    groups.append("`")
            elif sep == ")" and groups:
                groups.pop()
            if not (sep == "&" and prev == "|" and not seg.strip()):   # `|&` is a pipe: keep prev at `|`
                prev = sep
            pos = m.end()


def sources_file(masked):
    return any(command_word(part) in ("source", ".") for st in statements(masked) for part in re.split(r"&&|\|\|", st))


def unwrapped_writes(entries, trusted=None, trusted_outside=True):
    """[(line, problem)]: a privileged command outside write(); a function of this script used through write() and called
    without it; a local script run (the signature would not bind it). `trusted` is the form of plugin code that is not a local
    script: TRUSTED_RUN (a plugin gate, anywhere) for a kit baton; PLUGIN_SCRIPT_RUN for a session baton, only as the command a
    write() runs (`trusted_outside` False), so it never runs in rehearse."""
    spans = function_spans(entries)
    cmds = list(simple_commands(entries))
    target = {}                                         # (entry, offset) of the command a write() call runs
    for k, _n, _p, i, _e, code, _m, word in cmds:
        if word == "write":
            c = write_target(code, i)                   # past the plan line, whatever quotes and $( … ) it holds
            target[(k, c)] = re.match(r"[^\s;|&()<>\"']*", code[c:]).group(0)
    wrapped = set(name for name in target.values() if name in spans)    # functions of this script, not tools (gh, rm)
    exempt = set()
    for f in wrapped | {"write"}:
        exempt |= spans.get(f, set())
    probs = []
    for k, n, pos, i, end, code, masked, word in cmds:
        hit = [c for (kk, c) in target if kk == k and pos <= c < max(end, pos + 1)]
        if word == "write" and not hit:
            continue
        if hit:                                         # the command a write() runs: only a local script is wrong here
            if LOCAL_RUN.match(code, hit[0]) and not (trusted and trusted.match(code, hit[0])):
                probs.append((n, "runs a local script through write(): the signature binds this script only; inline it"))
            continue
        raw = code[i:end]
        if LOCAL_RUN.match(raw) and not (trusted and trusted_outside and trusted.match(raw)):
            probs.append((n, "runs a local script: the signature binds this script only; inline the helper"))
        if k in exempt:
            continue
        if word in wrapped:
            probs.append((n, "`%s` is a write (it goes through write() elsewhere) called without write()" % word))
        else:
            whole, whole_masked = command_text(code, masked, i)
            prefix = re.match(r"\S*/", whole)                     # `/usr/bin/gh …`: the command's own path
            if PRIVILEGED.match(whole, prefix.end() if prefix else 0) and not is_dry(word, whole_masked):
                probs.append((n, "a privileged command outside write(): it would run in rehearse too (%s)" % whole.strip()[:60]))
    return probs


# a remover as a bare word, by its path too, anywhere in a line (quotes are masked, comments and here-documents gone)
REMOVER = re.compile(r"(?<![^\s;|&()<>`])(?:(?:[^\s;|&()<>`]*/)?(?:rm|unlink|shred)|__(?:m|nlink|hred))(?![^\s;|&()<>`])")    # `\rm` is masked `__m`
# …is another program's when one of these names, with no slash, stands right before it (`git rm`)
OTHERS = re.compile(r"(?<![^\s;|&()<>`])(?:git|svn|hg|docker|docker-compose|podman|nerdctl|npm|pnpm|yarn|gsutil)\s+\Z")
MKTEMP = re.compile(r"\"?(?:\$\(|`)\s*(?:umask\s+\d+\s*(?:;|&&)\s*)?(?:\w+=\S*\s+)*(?:command\s+)?(?:/\S*/)?mktemp(?![\w-])")
INNER = r"(?:--\s+)?(\"?\$\([^()]*\)\"?|\S+)"
REAL_PATH = re.compile(r"\"?\$\(\s*(?:cd\s+(?:-P\s+)?%s\s*&&\s*pwd(?:\s+-P)?|(?:realpath|readlink\s+-f)\s+%s)\s*\)\"?\Z" % (INNER, INNER))


def undo_only(entries, spans):
    """The entry indexes of undo() and of every function that only those name: as a bare or a wholly quoted word, or anywhere on a line
    that runs a text (trap, eval, `bash -c`)."""
    held, before = set(spans.get("undo", ())), None
    texts = re.compile(r"(?<![\w-])(?:trap|eval|(?:%s)\s[^;|&]*?-\w*c\w*)(?![\w-])" % "|".join(SHELLS))
    while before != len(held):
        before = len(held)
        for name, span in spans.items():
            word = re.compile(r"(?<![\w-])%s(?![\w-])" % re.escape(name))
            quoted = re.compile(r"([\"'])%s\1" % re.escape(name))
            uses = [k for k, (_n, code, masked) in enumerate(entries) if k not in span and (
                word.search(code if texts.search(masked) else masked) or quoted.search(code))]
            if uses and held.issuperset(uses):
                held |= span
    return held


def own_temp(word, temps):
    """True for `"$T"` or a path below it, T one of temps."""
    word = re.sub(r"\$\{(\w+):?\+\"?\$\{?\1\}?\"?\}", r"${\1}", word)      # ${T:+"$T"}
    m = re.match(r"\"?\$(?:(\w+)|\{(\w+)(?:\[[^]]*\])?(?::?-|:?\?[^}]*)?\})\"?(?=/|\Z)", word)
    return bool(m) and (m.group(1) or m.group(2)) in temps and ".." not in word


def temp_names(entries):
    """The variables that only ever hold a path mktemp made, or one below it."""
    given, temps, before = {}, set(), None
    for _n, code, masked in entries:
        for name, value in assigned_values(code, masked):
            value = value[1:-1] if value[:1] == "(" else value                  # an array
            given.setdefault(name, []).extend(w for w, _a, _b in cmd_words(value, 0, len(value)) if w not in ('""', "''"))
    for _k, _n, _p, i, _e, code, masked, word in simple_commands(entries):
        if word in ("read", "mapfile", "readarray", "getopts"):                 # what they put in a name is not known
            for w, _a, _b in cmd_words(code, i, i + len(command_text(code, masked, i)[0])):
                given.setdefault(w, []).append("?")

    def made(w, names):
        m = REAL_PATH.match(w)
        w = (m.group(1) or m.group(2)) if m else w
        return bool(MKTEMP.match(w)) or own_temp(w, names)
    while before != len(temps):
        before = len(temps)
        temps |= set(n for n, words in given.items() if any(made(w, temps) for w in words) and all(made(w, temps | {n}) for w in words))
    return temps


def shell_text(name, args):
    """The text that `bash -c`, trap or eval runs, as a script of its own."""
    args = list(args)
    while args and args[0][0] in "-+":
        w = args.pop(0)
        if args and name in SHELLS and re.match(r"[-+]\w*[oO]\w*\Z|--(?:rcfile|init-file)\Z", w):       # `-euo pipefail`
            args.pop(0)
    text = args[0] if args else ""
    text = text[1:] if text[:2] in ("$'", '$"') else text
    if text[:1] == '"':                                 # its names are expanded before the inner quotes count
        return re.sub(r"\\([$`\"\\])", r"\1", text[1:-1]).replace("'", '"')
    return text.strip("'")


def removals(entries, temps=None):
    """[(line, command)] of the commands that remove a local file for good: a bare word rm, unlink or shred anywhere outside undo() and
    what only it names, unless another program's name stands right before it; `find -delete`; and the same in the text of `bash -c`,
    trap or eval. Left out: a command whose every operand is the run's own temporary path (temp_names). A backstop against a slip:
    a removal in another program, in a text handed to a function or in a here-document is not seen."""
    inner = temps is not None                           # the text of a `bash -c`: no undo of its own
    temps = temps if inner else temp_names(entries)
    skip, out = set() if inner else undo_only(entries, function_spans(entries)), []

    def own(words):
        return bool(words) and all(own_temp(w, temps) for w in words)

    def words_at(code, masked, at):
        raw = command_text(code, masked, at)[0]
        return raw.strip(), [w for w, _a, _b in cmd_words(raw, 0, len(raw))]

    def operands(words):
        words = words[1:next((i for i, w in enumerate(words) if re.match(r"\d*[<>]", w)), len(words))]
        return [w for w in words if not w.startswith("-")]

    def roots(words):                                   # where a find starts
        return words[1:next((i for i, w in enumerate(words) if i and w[0] in "-(!\\"), len(words))]
    for k, (n, code, masked) in enumerate(entries):
        for m in REMOVER.finditer(masked) if k not in skip else ():
            if OTHERS.search(masked[:m.start()]):
                continue
            raw, words = words_at(code, masked, m.start())
            found = [f.start() for f in re.finditer(r"(?<![\w./-])find(?=\s)", masked[:m.start()])]
            if not own(roots(words_at(code, masked, found[-1])[1]) if "{}" in words and found else operands(words)):
                out.append((n, raw))
    for k, n, _pos, i, _end, code, masked, word in simple_commands(entries):
        if k in skip:
            continue
        if word == "write":
            i = write_target(code, i)
            i += command_start(masked[i:])
        raw, words = words_at(code, masked, i)
        name = os.path.basename(words[0].strip("\\\"'")) if words else ""
        if name in ("rm", "unlink", "shred") and words[0][0] in "\"'" and not own(operands(words)):     # the command in quotes
            out.append((n, raw))
        if name == "find" and not own(roots(words)):
            if "-delete" in words:
                out.append((n, raw))
            words = next((words[x + 1:] for x, w in enumerate(words[:-1]) if w in ("-exec", "-execdir", "-ok", "-okdir")), [""])
            name = os.path.basename(words[0])
        if name in ("trap", "eval") or name in SHELLS and any(re.match(r"-\w*c\w*\Z", w) for w in words):
            out += [(n, what) for _n, what in removals(logical_lines(shell_text(name, words[1:])), temps)]
    return sorted(out, key=lambda x: x[0])


def removal_problems(s, entries):
    """[(line, problem)] of a hand-written baton that removes local files for good and does not declare it. A kit or kind is reviewed
    code; a kept baton runs on with bytes kept before this rule (pinned here, or reviewed on origin)."""
    if s.kit or s.kind is not None or "irreversible-delete" in s.stops()[0]:
        return []
    gone = removals(entries)
    if gone and s.kept is not None and (s.kept.pin(s.sha) or s.kept.reviewed(s.data)):
        return []
    return [(n, "removes files for good: %s; move them to the trash: `write \"trash <path>\" baton-trash <path>`, in undo "
                "`baton-trash --undo <path>`; or, for good, declare it (`# Stops: irreversible-delete`, then only the owner "
                "signs); or, where the word is no command here, put it in quotes" % what[:80]) for n, what in gone]
