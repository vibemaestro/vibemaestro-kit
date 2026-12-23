"""Windows text, read with no system call: a SID, a security descriptor, the MSYS process table, a command line's words."""
import re
import struct

SID_TRUSTED = ("S-1-5-18", "S-1-5-32-544", "S-1-3-4", "S-1-3-0")   # SYSTEM, Administrators, OWNER RIGHTS, CREATOR OWNER
SYNCHRONIZE = 0x00100000                            # waiting on an object: the one right another account may hold


def sid_text(b, at):
    """The SID at offset `at` of the bytes `b` as text ("S-1-5-18"), None when it does not fit in `b` or is not a SID."""
    if not 0 <= at <= len(b) - 8 or b[at] != 1 or b[at + 1] > 15 or at + 8 + 4 * b[at + 1] > len(b):
        return None
    return "S-1-%d" % int.from_bytes(b[at + 2:at + 8], "big") + "".join(
        "-%d" % x for x in struct.unpack_from("<%dI" % b[at + 1], b, at + 8))


def sd_problem(sd, mine, owner_only=False):
    """Why the self-relative security descriptor `sd` (bytes: owner and DACL) does not keep what it guards to this account,
    None when it does: its owner is one of `mine`, and each allow rule names `mine`, SYSTEM, Administrators, OWNER RIGHTS or
    CREATOR OWNER, or grants nothing but SYNCHRONIZE. A rule only children inherit counts too: the brain's files would get it.
    No DACL (everyone may do anything), a rule of a kind other than allow or deny, and an offset or a length that does not fit
    are problems: nothing is answered from part of a descriptor. With owner_only, only the owner is read."""
    cut = "its security descriptor does not add up"
    if len(sd) < 20:
        return cut
    rev, _, ctrl, o_owner, _, _, o_dacl = struct.unpack_from("<BBHIIII", sd, 0)
    if rev != 1 or not ctrl & 0x8000:               # SE_SELF_RELATIVE: offsets into these bytes, not pointers
        return cut
    owner = sid_text(sd, o_owner) if o_owner else None
    if owner is None:
        return cut
    if owner not in mine:
        return "it is not this account's (its owner is %s)" % owner
    if owner_only:
        return None
    if not ctrl & 0x0004 or not o_dacl:             # SE_DACL_PRESENT
        return "it has no access list, so everyone can use it"
    if o_dacl > len(sd) - 8:
        return cut
    arev, _, size, count, _ = struct.unpack_from("<BBHHH", sd, o_dacl)
    at, end = o_dacl + 8, o_dacl + size
    if arev not in (2, 4) or size < 8 or end > len(sd):
        return cut
    for _ in range(count):
        if at > end - 4:
            return cut
        kind, _, asize = struct.unpack_from("<BBH", sd, at)
        if asize < 4 or at + asize > end:
            return cut
        if kind not in (1, 6, 10, 12):              # a deny rule only takes access away
            if kind != 0:                           # ACCESS_ALLOWED_ACE is the one allow rule read here
                return "it has an access rule of a kind this check does not read (type %d)" % kind
            sid = sid_text(sd[at + 8:at + asize], 0) if asize >= 16 else None
            if sid is None:
                return cut
            mask = struct.unpack_from("<I", sd, at + 4)[0]
            if mask & ~SYNCHRONIZE and sid not in mine and sid not in SID_TRUSTED:
                return "%s can use it (access 0x%08x)" % (sid, mask)
        at += asize
    return None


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
