"""The shell reader's definitions that read a file name: the word a command runs, the commands of a script."""
import os
import re

from baton_parts.domain.constants import PRIVILEGED
from baton_parts.domain.shell import (
    BLOCK_END, BLOCK_LEAD, BLOCK_OPENERS, FUNC_HEAD, HEAD, LOCAL_RUN, SEPARATORS, WRAPPERS, WRAPPER_ARGS, command_text,
    function_spans, is_dry, statements, write_target)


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
