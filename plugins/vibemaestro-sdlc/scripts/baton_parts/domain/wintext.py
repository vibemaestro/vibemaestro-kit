"""Windows text, read with no system call: the MSYS process table and a command line's words. Copied from vibemaestro-brain's
brain_store_parts/domain/wintext.py, which sdlc does not import (it installs without the brain, and a signed run loads no other
plugin's code); tests/test-baton-windows.sh [DRIFT] is red when a copy here and the brain's differ."""
import re
import struct


MSYS_ROW = re.compile(r"[ SIO] +([0-9]+) +([0-9]+) +[0-9]+ +([0-9]+) ")   # ps.cc's long form: status, PID PPID PGID WINPID


def msys_table(text):
    """({Windows pid: (Git Bash pid, its Git Bash parent)}, {Git Bash pid: Windows pid}) from the output of Git Bash's `ps`
    (its long form: a status letter, then PID PPID PGID WINPID …; a Git Bash pid shows the Windows pid of its newest program);
    OSError when it is not that output, or a row is not one. Rows end at a newline only, so a program's name cannot add one;
    a process ended and not yet reaped (`<defunct>`, its Windows pid free for another) is left out."""
    lines = text.split("\n")
    if lines[0].split()[:4] != ["PID", "PPID", "PGID", "WINPID"]:
        raise OSError("ps printed no process table")
    byw, byc = {}, {}
    for line in lines[1:]:
        m = MSYS_ROW.match(line)
        if not m:
            if line.strip():
                raise OSError("ps printed a row this check cannot read")
            continue
        if line.rstrip().endswith(" <defunct>"):
            continue
        pid, ppid, w = (int(g) for g in m.groups())
        byw[w], byc[pid] = (pid, ppid), w
    return byw, byc


def us_text(b, base):
    """The text of the UNICODE_STRING at the start of `b`, the bytes a call filled at address `base` (its Buffer points into
    them); None when a length or the pointer does not fit in `b`. Nothing is read outside `b`."""
    head = struct.calcsize("HHP")
    if len(b) < head:
        return None
    n, most, ptr = struct.unpack_from("HHP", b, 0)
    at = ptr - base
    if n % 2 or n > most or not head <= at <= len(b) - n:
        return None
    try:
        return b[at:at + n].decode("utf-16-le")
    except UnicodeDecodeError:
        return None


def split_cmdline(c):
    """The argv a Windows program's C runtime makes of the command line `c`: the first word ends at a space or tab outside
    quotes, with no escapes; in the others 2n backslashes and a quote are n backslashes and a quote that opens or closes,
    2n+1 and a quote are n backslashes and a literal quote, other backslashes are literal, and "" inside quotes is a quote."""
    out, i, n = [], 0, len(c)
    word, q = [], False
    while i < n and (q or c[i] not in " \t"):
        if c[i] == '"':
            q = not q
        else:
            word.append(c[i])
        i += 1
    out.append("".join(word))
    while True:
        while i < n and c[i] in " \t":
            i += 1
        if i >= n:
            return out
        word, q = [], False
        while i < n and (q or c[i] not in " \t"):
            if c[i] == "\\":
                j = i
                while j < n and c[j] == "\\":
                    j += 1
                if j < n and c[j] == '"':
                    word.append("\\" * ((j - i) // 2))
                    if (j - i) % 2:
                        word.append('"')
                        j += 1
                else:
                    word.append("\\" * (j - i))
                i = j
            elif c[i] == '"':
                if q and c[i + 1:i + 2] == '"':
                    word.append('"')
                    i += 2
                else:
                    q = not q
                    i += 1
            else:
                word.append(c[i])
                i += 1
        out.append("".join(word))


def split_cmdline_w(c):
    """The argv CommandLineToArgvW makes of `c` (what a program built on it, an older Bun's among them, sees): the first word
    ends at the next quote when it starts with one, and the next starts right there; backslashes as split_cmdline; in a run
    of quotes, every third is a literal quote and the run leaves the quotes."""
    out, i, n = [], 0, len(c)
    word = []
    if c[:1] == '"':
        i = 1
        while i < n and c[i] != '"':
            word.append(c[i])
            i += 1
        i += 1
    else:
        while i < n and c[i] not in " \t":
            word.append(c[i])
            i += 1
    out.append("".join(word))
    while i < n and c[i] in " \t":
        i += 1
    if i >= n:
        return out
    word, q, b = [], 0, 0
    while i < n:
        ch = c[i]
        if ch in " \t" and q == 0:
            out.append("".join(word))
            word, b = [], 0
            while i < n and c[i] in " \t":
                i += 1
            if i >= n:
                return out
            continue
        if ch == "\\":
            word.append(ch)
            b += 1
            i += 1
        elif ch == '"':
            if b % 2 == 0:
                del word[len(word) - b // 2:]
                q += 1
            else:
                del word[len(word) - b // 2 - 1:]
                word.append('"')
            i, b = i + 1, 0
            while i < n and c[i] == '"':
                q += 1
                if q == 3:
                    word.append('"')
                    q = 0
                i += 1
            if q == 2:
                q = 0
        else:
            word.append(ch)
            b = 0
            i += 1
    out.append("".join(word))
    return out
