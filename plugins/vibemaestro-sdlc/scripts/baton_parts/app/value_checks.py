"""The parameter checks that read a file name or the commands of a script."""
import os
import re

from baton_parts.domain.shell import function_spans, word_end, write_target
from baton_parts.app.shell_commands import simple_commands
from baton_parts.domain.param_checks import (
    DATA_OPTS, SEGMENT_SAFE_OPS, SHELLS, basename_exempt, carriers_of, cmd_words, reads_any, shell_refs, subst_end)


def basename_many(text, mtext):
    """True when the basename in a substitution's text may print more than one word: an option other than -z or --zero
    (-a, -s, --multiple, --suffix, any abbreviation or attached form; options end at the first operand, as getopt's "+"
    reads them), or more than two operands. Its words end at the first ; | & outside quotes (mtext is the masked text), and
    a redirection (2>&1, 2> /dev/null, >x) is no operand."""
    k = 2 if text.startswith("$(") else 1
    inner, minner = text[k:-1], mtext[k:-1]
    stop = re.search(r"[;|]|(?<![<>])&(?!>)", minner)
    inner, minner = inner[:stop.start()] if stop else inner, minner[:stop.start()] if stop else minner
    for m in reversed(list(re.finditer(r"\d*(?:&>>?|[<>]{1,2})(?:&[\d-]+|\s*[^\s;|&<>]+)?", minner))):
        inner = inner[:m.start()] + " " * (m.end() - m.start()) + inner[m.end():]
    words = [w for w, _a, _b in cmd_words(inner, 0, len(inner))]
    k = next((j for j, w in enumerate(words) if os.path.basename(w.strip("\"'")) == "basename"), None)
    if k is None:
        return True
    operands, opts = 0, True
    for w in words[k + 1:]:
        if opts and w == "--":
            opts = False
        elif opts and w.startswith("-") and w != "-":
            if w not in ("-z", "--zero"):
                return True
        else:
            opts, operands = False, operands + 1
    return operands > 2


def segment_problems(entries, names):
    """[(line, problem)]: basename of a value or a carrier, unless its result is passed as ./<name> or after --, and a prefix
    trim, substring, replacement or transform of a carrier that is not a P_ name (every operator on those is refused already)."""
    held, probs = carriers_of(entries, names), []
    copies = held - set(names)
    for k, n, pos, i, end, code, masked, word in simple_commands(entries):
        if word != "basename":
            continue
        s = pos - 2 if masked[max(pos - 2, 0):pos] == "$(" else pos - 1 if masked[pos - 1:pos] == "`" else None
        text = code[s:subst_end(masked, s)] if s is not None else code[i:end]
        if not reads_any(text, held):
            continue
        if s is None or basename_many(text, masked[s:s + len(text)]) or not basename_exempt(code, masked, s):
            probs.append((n, "basename of a parameter or its copy: a segment of a value can start with - (dest=/w/--force/x gives "
                             "--force): pass the result after -- or as ./<name>"))
    for n, code, _m in entries:
        for name, form, _ctx, _a, b in shell_refs(code):
            if form != "op" or name not in copies:
                continue
            e = code.find("]", b) + 1 if code.startswith("[", b) else b
            if code.startswith("}", e) or SEGMENT_SAFE_OPS.match(code, e):
                continue
            probs.append((n, "${%s…} cuts %s, which holds a parameter's value: a segment of a value can start with -; read it "
                             "whole, or take a segment with basename after -- or as ./<name>" % (name, name)))
    return probs


def param_problems(s, entries, bodies):
    """[(line, problem)] of the parameter checks of a baton that declares Params: one values block, quoted expansions only, no
    value in eval, a command name, gh -F or curl -d, or a here-document."""
    if s.params is None or s.params_problems:
        return []
    names = dict((k, "P_" + k.upper()) for k, _t, _a in s.params)
    NAMES = set(names.values())
    spans = function_spans(entries)
    in_fn = set()
    for v in spans.values():
        in_fn |= v
    probs = []
    keys = [names[k] for k, _t, _a in s.params]
    want = [re.compile(r'\s*%s="\$(?:%s\{%d\})"\s*\Z' % (n, "%d|" % (j + 1) if j < 9 else "", j + 1)) for j, n in enumerate(keys)]
    top = [k for k in range(len(entries)) if k not in in_fn]
    first = next((k for k in top if re.match(r"\s*P_[A-Za-z0-9_]*\+?=", entries[k][1])), None)
    block = set()
    if keys:
        run = [k for k in range(first, first + len(keys))] if first is not None else []
        if first is None or run[-1] >= len(entries) or any(k in in_fn or not want[j].match(entries[k][1]) for j, k in enumerate(run)):
            probs.append((entries[first][0] if first is not None else 0,
                          "the values block is one top-level line per declared key, in the declared order: %s"
                          % "; ".join('%s="$%s"' % (n, j + 1 if j < 9 else "{%d}" % (j + 1)) for j, n in enumerate(keys))))
        else:
            block = set(run)
    start = min(block) if block else None
    seen = set()

    def bad(n, msg):
        if (n, msg) not in seen:
            seen.add((n, msg))
            probs.append((n, msg))

    for k, (n, code, _m) in enumerate(entries):
        for name, form, ctx, a, b in shell_refs(code):
            if ((name.isdigit() and name != "0") or name in ("@", "*")) and form != "bare" and k not in in_fn and k not in block:
                bad(n, "a positional parameter ($1…, $@, $*) is read outside the values block: a value is read once, there")
            if form == "bare" and name.startswith("P_") and (code[b:b + 1] in ("=", "[") or code[b:b + 2] == "+=") and k not in block:
                bad(n, "%s is assigned outside the values block: a P_ name is set there only" % name)
            if name not in NAMES or k in block:
                if form == "indirect" and name.startswith("P_"):
                    bad(n, "${!%s…}: an indirect expansion of a parameter" % name)
                continue
            if form == "bare":
                bad(n, "%s is named bare (assigned, read, exported, declared or in arithmetic): a value is read only as "
                       "\"$%s\" or \"${%s}\"" % (name, name, name))
            elif form in ("op", "indirect"):
                bad(n, "${%s…} with an operator: a value is read only as \"$%s\" or \"${%s}\"" % (name, name, name))
            elif ctx == "c":
                bad(n, "$%s is unquoted: a value is read only as \"$%s\" or \"${%s}\"" % (name, name, name))
            if start is not None and k < start and k not in in_fn:
                bad(n, "%s is read at the top level before the values block" % name)
    cmds = list(simple_commands(entries))
    for k, n, pos, i, end, code, masked, word in cmds:
        if k not in in_fn and k not in block and (word in ("shift", "getopts") or (word == "set" and re.search(r"\s--(?:\s|$)", masked[i:end]))):
            bad(n, "`%s` at the top level reads or replaces the positional parameters: a value is read once, in the values block" % word)
        raw = code[i:end]
        held = sorted(x for x in NAMES if re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % x, raw))
        if not held:
            continue
        head = code[i:word_end(code, i)]
        if not re.match(r"[A-Za-z_][A-Za-z0-9_]*\+?=", head) and re.search(r"\$\{?(?:%s)\b" % "|".join(held), head):
            bad(n, "%s is the command name: a value never names the command" % held[0])
        if word in ("eval", "trap") or (word in SHELLS and re.search(r"\s-[A-Za-z]*c", masked[i:end])):
            bad(n, "%s in `%s`: the value would be parsed as code" % (held[0], word))
        cw = cmd_words(code, i, end)
        if word == "write" and len(cw) > 2:
            cw = cmd_words(code, write_target(code, i), end)
        prog = os.path.basename(cw[0][0]) if cw else ""
        for j, (w, _a, _b) in enumerate(cw):
            opt = next((o for o in DATA_OPTS.get(prog, ()) if w == o or w.startswith(o + "=") or (len(o) == 2 and w.startswith(o)
                                                                                                    and len(w) > 2)), None)
            val = (cw[j + 1][0] if j + 1 < len(cw) else "") if opt == w else w[len(opt):] if opt else ""
            if opt and any(re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % x, val) for x in held):
                bad(n, "a parameter is the value of %s %s, which reads @<file>: pass it with %s" % (prog, opt, "-f" if prog == "gh" else "--data-raw"))
    for ln, msg in segment_problems(entries, NAMES):
        bad(ln, msg)
    for ln, lines, _closed in bodies:
        for x in sorted(NAMES):
            if any(re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % x, line) for line in lines):
                bad(ln, "%s in the body of a here-document: a program sent elsewhere reads its own variables, and a value never "
                        "becomes code" % x)
    return probs
