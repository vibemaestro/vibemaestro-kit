"""Parameters: the values a kept baton takes, their checks, the settings and the copies of its inputs."""
import fnmatch
import glob
import hashlib
import os
import re
import shutil
import signal
import stat
import time
import unicodedata

from baton_parts.domain.constants import (
    BASENAME_MAX, DNS_LABEL, ENV, FILE_MAX, NOT_ON_WINDOWS, INPUTS_KEPT, LEAD_REFUSED, PARAMS_KEYS_MAX, PARAM_KEY, PARAM_TYPES, PATH_CHARS,
    PLACEHOLDER, PLUGIN_SCRIPTS_REFUSED, PLUGIN_SCRIPT_RUN, REFUSED, REF_CHARS, REF_SHADOWS, SECRET_KEY, SETTINGS_FILE,
    TARGET_SEP, TARGET_TYPES, URL_RE, USAGE, VALUES_MAX, WORD_RE)
from baton_parts.domain.shell import logical_lines, write_target
from baton_parts.app.interrupt import RUN, sigmask
from baton_parts.app.printing import esc, quoted, sha256, shown_join

# Set by baton.py when it loads (by the copy loaded last): its handle and the names of modules that load after this one.
B = None
ensure_state = None
simple_commands = None
staleness = None
state_dir = None


# Params: the declaration, the values of a call, and how they reach the script
def parse_params(value):
    """([(key, type, arg)], problems) of a `# Params:` value: `none`, or key=type words separated by single spaces. arg is the
    directory of `under:` and the words of `enum:`, else None."""
    if value == "none":
        return [], []
    if not value:
        return [], ["Params: empty; write `none`, or key=type words"]
    decls, probs, seen = [], [], set()
    toks = value.split(" ")
    if "" in toks:
        return [], ["Params: separate its key=type words by single spaces"]
    for tok in toks:
        key, eq, typ = tok.partition("=")
        if not eq or not PARAM_KEY.match(key):
            probs.append("Params: %s is not <key>=<type>, a key of [a-z][a-z0-9_] (at most 32)" % esc(tok))
            continue
        if key in seen:
            probs.append("Params: the key %s is given twice" % key)
            continue
        seen.add(key)
        if SECRET_KEY.search(key):
            probs.append("Params: the key %s names a secret (token, secret, passw, credential, apikey): a baton holds no secret, "
                         "and values are logged" % key)
        if typ in PARAM_TYPES:
            decls.append((key, typ, None))
        elif typ.startswith("under:") and under_base_problem(typ[len("under:"):]) is None:
            decls.append((key, "under", typ[len("under:"):]))
        elif typ.startswith("enum:") and all(WORD_RE["name"].match(w) for w in typ[len("enum:"):].split("|")):
            decls.append((key, "enum", tuple(typ[len("enum:"):].split("|"))))
        else:
            probs.append("Params: %s=%s: the type is one of %s, under:<an absolute directory, ~ or ~/dir>, or enum:<name>|<name>…"
                         % (key, esc(typ), ", ".join(PARAM_TYPES)))
    if len(seen) > PARAMS_KEYS_MAX:
        probs.append("Params: %d keys, at most %d (a list goes through a file parameter)" % (len(seen), PARAMS_KEYS_MAX))
    return decls, probs


def under_base_problem(d):
    if d == "~":
        return None
    return path_problem("/" + d[2:] if d.startswith("~/") else d)


def path_problem(v):
    """Why v is not a `path` value, or None: absolute, of [A-Za-z0-9._/@+-], at most 1024 characters, no . or .. segment, no //,
    no trailing /, no last segment (the basename) that starts with -, + or @: a middle segment may, as Claude Code's scratchpad does."""
    if not v.startswith("/"):
        return "is not an absolute path"
    if len(v) > 1024:
        return "is longer than 1024 characters"
    if not PATH_CHARS.match(v):
        return "holds a character outside [A-Za-z0-9._/@+-]"
    if "//" in v or v.endswith("/"):
        return "holds // or ends with /"
    segs = v.split("/")[1:]
    for seg in segs:
        if seg in (".", ".."):
            return "has a . or .. segment"
    if segs[-1][0] in "-+@":
        return "has a last segment that starts with %s" % segs[-1][0]
    return None


def ref_problem(v):
    if not REF_CHARS.match(v):
        return "is not 1 to 200 characters of [A-Za-z0-9._/-]"
    parts = v.split("/")
    if ".." in v or "//" in v or v[0] in "/.-" or v[-1] in "/." or any(p.startswith(".") or p.endswith(".lock") for p in parts):
        return "is not a name git check-ref-format accepts (no .., //, leading / . -, trailing / . or .lock)"
    if REF_SHADOWS.match(v) or parts[0] in ("refs", "heads", "tags", "remotes"):
        return ("is a name git resolves first as another ref (HEAD, *_HEAD, AUTO_MERGE, BISECT_EXPECTED_REV, a first component "
                "refs, heads, tags or remotes, a full SHA)")
    return None


def url_problem(v):
    m = URL_RE.match(v) if len(v) <= 2048 else None
    if not m:
        return "is not https://<host>[:<port>][/<path>], at most 2048 characters, with no userinfo, query or fragment"
    host, port, path = m.groups()
    labels = host.split(".")
    if re.match(r"[0-9.]+\Z", host):
        if len(labels) != 4 or not all(re.match(r"(?:0|[1-9][0-9]{0,2})\Z", x) and int(x) < 256 for x in labels):
            return "has a host that is not an IPv4 address"
    elif len(host) > 253 or not all(DNS_LABEL.match(x) for x in labels):
        return "has a host that is not lower-case DNS labels"
    if port and int(port) > 65535:
        return "has a port over 65535"
    p = path_problem(path) if path is not None else None
    return "has a path that " + p if p else None


def value_problem(typ, arg, v, home):
    """Why v is not a value of the type, or None. Every type refuses an empty value, a leading - + : @ = ~ %, any control,
    format or separator character, and bytes that are not UTF-8. A file or input value is read later (bind_call)."""
    if not v:
        return "is empty"
    if v[0] in LEAD_REFUSED:
        return "starts with %s" % v[0]
    try:
        v.encode("utf-8")
    except UnicodeEncodeError:
        return "is not valid UTF-8"
    for c in v:
        if ord(c) < 0x20 or 0x7f <= ord(c) <= 0x9f:
            return "holds a control character (%s)" % esc(c)
        if unicodedata.category(c) in ("Cf", "Zl", "Zp"):
            return "holds a format or separator character (%s)" % esc(c)
    if typ in WORD_RE:
        return None if WORD_RE[typ].match(v) else "is not a %s value (%s)" % (typ, WORD_RE[typ].pattern[:-2])
    if typ == "ref":
        return ref_problem(v)
    if typ == "url":
        return url_problem(v)
    if typ == "enum":
        return None if v in arg else "is not one of %s" % "|".join(arg)
    p = path_problem(v)
    if p:
        return p
    if typ == "under":
        base = home + arg[1:] if arg == "~" or arg.startswith("~/") else arg
        if v != base and not v.startswith(base + "/"):
            return "is neither %s nor under it" % base
    if in_state(v):
        return "names the baton state directory (%s), which no baton writes through a value" % state_dir()
    return None


def in_state(v):
    """True when the path, or what it resolves to, is the state directory or under it (its records, signatures, mode, launcher)."""
    st = state_dir()
    bases = set([st, os.path.realpath(st)])
    return any(p == b or p.startswith(b + "/") for b in bases for p in set([v, os.path.realpath(v)]))


def read_value_file(v):
    """(bytes, mtime) of a file value, or a problem text: a regular file, opened without following a link in its last part,
    at most FILE_MAX bytes, its name at most BASENAME_MAX bytes."""
    if len(os.path.basename(v).encode("utf-8")) > BASENAME_MAX:
        return None, "has a file name over %d bytes" % BASENAME_MAX
    try:
        data, st = B.read_capped(v, FILE_MAX)
    except OSError as e:
        return None, "cannot be read as a file (%s; a link is never followed)" % (e.strerror or e)
    except ValueError as e:
        return None, str(e)
    return (data, st.st_mtime), None


def secret_problem(data):
    """The refusal of a file or input value whose bytes look like key material (SECRET_CONTENT), naming the kind and never the
    bytes, or None. One verdict per content in a process: go binds the same values more than once."""
    sha = hashlib.sha256(data).digest()
    if sha not in SECRET_SEEN:
        SECRET_SEEN[sha] = next((kind for kind, rx in B.SECRET_CONTENT for m in rx.finditer(data)
                                 if len(set(next((g for g in m.groups() if g), m.group()))) >= 4), None)
    if SECRET_SEEN[sha] is None:
        return None
    return ("looks like a secret (%s): a file or input value is copied under the state directory and a run's copy is kept, so a secret is never "
            "one; declare it as a path Param under a key that names no secret (key_file, not token): the script reads it where "
            "it is (into a command's stdin, never printed) and nothing copies it. Text that only quotes a secret's shape: "
            "reword it" % SECRET_SEEN[sha])


SECRET_SEEN = {}

# A bound value that names a Claude Code settings file, or a settings directory itself, makes the call security-boundary
# whatever Stops says: `check` reads the text, so a script that writes "$1" or a Params value is seen only here, by the value.
# A settings directory is one named .claude (any case), the managed one (MANAGED_SETTINGS) or one CLAUDE_CONFIG_DIR names; a
# settings file has SETTINGS_FILE's name right in one; a subdirectory of one is not one. A value is read as one path.
SETTINGS_FILE_NAME = re.compile(r"\A" + SETTINGS_FILE + r"\Z")
SETTINGS_NAMES = ("settings.json", "settings.local.json", "managed-settings.json")   # what a glob in the name is tried on
GLOB_CHARS = re.compile(r"[*?\[]")
VAR_DEFAULT = re.compile(r"\$\{(\w+):?[-=]([^}]*)\}")                    # ${X:-d}, ${X-d}, ${X:=d}, ${X=d}
CONFIG_DIRS, SETTINGS_IDS = [], []                      # read once per process


def config_dirs():
    """The directories CLAUDE_CONFIG_DIR names, in baton's environment and in each ancestor's (the session's), absolute ones only,
    as written and with links followed."""
    if not CONFIG_DIRS:
        # shortcut: Windows reads no ancestor's environment, so a CLAUDE_CONFIG_DIR that only the session's Claude Code holds
        # (baton's own cleared) is not a settings directory here; upgrade if Windows ever gives another process's environment
        anc = [] if B.WINDOWS else B.ancestors()
        dirs = [os.environ.get("CLAUDE_CONFIG_DIR", "")] + [cfg for _a, _c, cfg, _h in anc]
        CONFIG_DIRS.append(set(p for d in dirs if d and os.path.isabs(d) for p in (os.path.normpath(d), os.path.realpath(d))))
    return CONFIG_DIRS[0]


def settings_dir(p):
    return os.path.basename(p).lower() == ".claude" or p in config_dirs() or p in [os.path.dirname(m) for m in B.MANAGED_SETTINGS]


def settings_kind(p):
    """"file" when the absolute path p is a Claude Code settings file, "directory" when it is a settings directory, else None."""
    if settings_dir(p):
        return "directory"
    d, name = os.path.split(p)
    if settings_dir(d) and (SETTINGS_FILE_NAME.match(name)
                            or (GLOB_CHARS.search(name) and any(fnmatch.fnmatchcase(n, name.lower()) for n in SETTINGS_NAMES))):
        return "file"
    return None


def settings_ids():
    """{(st_dev, st_ino): (kind, path)} of the settings directories baton knows (the config directories, ~/.claude, the managed
    one, the .claude of the directory and of each one above it) and of the settings files in them, links followed: another
    name of one (a hard link, the file or directory a settings link points to) is the same file."""
    if not SETTINGS_IDS:
        dirs, d = set(config_dirs()) | set([os.path.join(os.path.expanduser("~"), ".claude")]), os.getcwd()
        dirs |= set(os.path.dirname(m) for m in B.MANAGED_SETTINGS)
        while True:
            dirs.add(os.path.join(d, ".claude"))
            if os.path.dirname(d) == d:
                break
            d = os.path.dirname(d)
        ids = {}
        for d in sorted(dirs):
            files = [f for f in sorted(glob.glob(os.path.join(glob.escape(d), "*.json")))     # no cap: a decoy never hides one
                     if SETTINGS_FILE_NAME.match(os.path.basename(f))]
            for kind, f in [("directory", d)] + [("file", f) for f in files]:
                try:
                    st = os.stat(f)
                except (OSError, ValueError):
                    continue
                m = st.st_mode                          # a link to /dev/null (a device) or a directory is no settings file
                if stat.S_ISDIR(m) if kind == "directory" else not (stat.S_ISDIR(m) or stat.S_ISCHR(m) or stat.S_ISBLK(m)):
                    ids.setdefault((st.st_dev, st.st_ino), (kind, f))
        SETTINGS_IDS.append(ids)
    return SETTINGS_IDS[0]


def value_paths(v, cwd):
    """The absolute paths a value may name: the value; without surrounding blanks and one pair of quotes; the part after its first
    `=`; without a leading file://. Each with $CLAUDE_CONFIG_DIR, other $VAR, ${VAR:-default} and ~ expanded and joined to cwd,
    as written (`..` folded) and with links followed; a glob in it expanded against the disk."""
    unq = lambda c: c[1:-1] if len(c) >= 2 and c[0] == c[-1] and c[0] in "'\"" else c
    cands = [v, unq(v.strip())]
    cands += [unq(c.split("=", 1)[1].strip()) for c in list(cands) if "=" in c]
    cands += [c[len("file://"):] for c in list(cands) if c[:7].lower() == "file://"]
    cfg = os.environ.get("CLAUDE_CONFIG_DIR", "")
    cfg = cfg if os.path.isabs(cfg) else os.path.join(os.path.expanduser("~"), ".claude")
    env = lambda name, dflt: cfg if name == "CLAUDE_CONFIG_DIR" else os.environ.get(name) or dflt
    out = []
    for c in cands:
        if not c:
            continue
        try:                                            # a NUL (a queued item's JSON) is no path
            c = re.sub(r"\$(?:CLAUDE_CONFIG_DIR\b|\{CLAUDE_CONFIG_DIR\})", lambda _m: cfg, c)
            c = os.path.expanduser(os.path.expandvars(VAR_DEFAULT.sub(lambda m: env(m.group(1), m.group(2)), c)))
            p = os.path.join(cwd, c)
            out += [os.path.normpath(p), os.path.realpath(p)]
            if GLOB_CHARS.search(c):
                out += [q for g in sorted(glob.glob(p))[:64] for q in (os.path.normpath(g), os.path.realpath(g))]
        except (OSError, ValueError):
            continue
    return list(dict.fromkeys(out))


def settings_value(pairs):
    """(label, value, what, path) of the first (label, value) pair whose value names a Claude Code settings file or directory,
    by its path or as another name of one (settings_ids), else None. A regular file with more than one hard link that is not
    one of those is "linked": its other names may be a settings file in a .claude no search reaches, so it counts as one."""
    cwd = os.getcwd()
    for label, v in pairs:
        for p in value_paths(v, cwd):
            kind = settings_kind(p)
            if kind:
                return label, v, kind, p
            try:
                st = os.stat(p)
            except (OSError, ValueError):
                continue
            hit = settings_ids().get((st.st_dev, st.st_ino))
            if hit:
                return (label, v) + hit
            if stat.S_ISREG(st.st_mode) and st.st_nlink > 1:
                return label, v, "linked", "%s, %d hard links" % (p, st.st_nlink)
    return None


def bind_call(s, args):
    """The binding words of a call. For a baton with Params: the key=value words in the declared order once every word is
    checked; s.argv (the script's arguments: the values, a file value as its copy), s.inputs ({key: sha256}), s.values and
    s.param_lines (the card lines) are set; any problem is Stop(USAGE) naming each one and the declared Params. Without Params
    the words are the arguments as given. s.value_stop: the value that names a Claude Code settings file (settings_value), or None."""
    if s.params is None:
        s.value_stop = settings_value(("argument %d" % (i + 1), a) for i, a in enumerate(args))
        return list(args)
    if s.params_problems:
        raise B.Stop(USAGE, "%s: its Params line does not parse: %s", s.path, "; ".join(s.params_problems))
    declared = dict((k, (t, a)) for k, t, a in s.params)
    probs, vals = [], {}
    for w in args:
        key, eq, v = w.partition("=")
        if not eq:
            probs.append("%s: no '=': each word after the baton is key=value" % quoted(w))
        elif key not in declared:
            probs.append("%s: no such key" % quoted(key))
        elif key in vals:
            probs.append("%s: given twice" % key)
        else:
            vals[key] = v
    probs += ["%s: missing" % k for k, _t, _a in s.params if k not in vals]
    home = os.environ.get("HOME", "")
    if any(t == "under" and (a == "~" or a.startswith("~/")) for _k, t, a in s.params) and not os.path.isabs(home):
        probs.append("HOME is %s, not absolute: an under:~ parameter has no base" % quoted(home))
    home = home.rstrip("/")
    files = {}
    for k, t, a in s.params:
        if k not in vals:
            continue
        p = value_problem(t, a, vals[k], home)
        if p is None and t in ("file", "input"):
            files[k], p = read_value_file(vals[k])
            if p is None:
                p = secret_problem(files[k][0])
        if p:
            probs.append("%s=%s: %s" % (k, quoted(vals[k]), p))
    total = sum(len(v.encode("utf-8", "surrogateescape")) for v in vals.values())
    if total > VALUES_MAX:
        probs.append("the values total %d bytes, over %d: a long body goes through a file or input parameter" % (total, VALUES_MAX))
    if probs:
        raise B.Stop(USAGE, "the call does not fit %s:\n%s\n  # Params: %s", s.word, shown_join("\n", ["  " + p for p in probs]),
                   s.field("Params"))
    s.value_stop = settings_value((k, vals[k]) for k, _t, _a in s.params)
    words, argv, inputs, lines, s.input_mtimes = [], [], {}, [], {}
    for k, t, _a in s.params:
        v = vals[k]
        words.append("%s=%s" % (k, v))
        if t in ("file", "input"):
            data, mtime = files[k]
            inputs[k] = sha256(data)
            copy = input_copy(v, data, inputs[k])
            argv.append(copy)
            s.input_mtimes[k] = (v, mtime, inputs[k], t)
            lines.append("param %s = %s sha256 %s copy %s" % (k, quoted(v), inputs[k], esc(copy)))
        else:
            argv.append(v)
            lines.append("param %s = %s" % (k, quoted(v)))
    s.argv, s.inputs, s.values, s.param_lines = argv, inputs, vals, lines
    return words


def input_copy(v, data, sha):
    """The read-only copy a file value reaches the script as: <state>/inputs/<sha256>.<basename>/<basename>, written once
    through a temporary directory and a rename (file 0400, directory 0500), held (hold_copy) and checked like any existing copy.
    A copy that does not hold its bytes is removed and logged, and this step is refused (rc 3): the next call makes it again.
    One another baton process holds is left to it, and this step is refused too."""
    if B.WINDOWS:
        raise B.Stop(ENV, NOT_ON_WINDOWS, "a file value (a Params key of type file)")
    d = ensure_state()
    real = os.path.realpath(d)
    if path_problem(real):
        raise B.Stop(USAGE, "the state directory %s %s, so a file value's copy would not be a plain path: set XDG_STATE_HOME to "
                          "an absolute path of [A-Za-z0-9._/@+-]", real, path_problem(real))
    top = os.path.join(real, "inputs")
    base = os.path.basename(v)
    final = os.path.join(top, "%s.%s" % (sha, base))
    try:
        os.makedirs(top, mode=0o700, exist_ok=True)
        HELD_COPIES.setdefault(final, None)             # before it is made: a stop from here on still removes it
        for _attempt in range(3):                       # a copy another process removed meanwhile is made again
            if not os.path.lexists(final):
                B.make_copy(top, final, base, data)
            if B.hold_copy(final):
                break
        why = B.copy_problem(final, base, sha)
        if why:
            release_copy(final)
            if not B.remove_if_free(final):
                raise B.Stop(REFUSED, "the input copy %s %s, not sha256 %s, and another baton process holds it: nothing ran; "
                                    "call again once it ended", os.path.join(final, base), why, sha)
            B.log_event(d, event="input-copy", result="mismatch", output="%s: %s; removed" % (final, why))
            raise B.Stop(REFUSED, "the input copy %s %s, not sha256 %s: it was removed; nothing ran, and the next call makes it "
                                "again from the file", os.path.join(final, base), why, sha)
        if HELD_COPIES.get(final) is None:
            raise B.Stop(REFUSED, "the input copy %s was removed by another baton process each time it was made: nothing ran; "
                                "call again", os.path.join(final, base))
        os.utime(final)                                 # in use: the newest INPUTS_KEPT copies stay
    except OSError as e:
        raise B.Stop(ENV, "the input copy %s cannot be made: %s", final, e.strerror or e)
    prune_inputs(top)
    return os.path.join(final, base)


# A copy lives for the process that binds it, unless that process runs: each process holds a shared lock on every copy it bound
# (HELD_COPIES) until it ends, and one that never started a run phase removes them then (drop_copies), each only when no other
# baton process holds it. A copy a run used stays until the newest INPUTS_KEPT rule or a later call of the same bytes that never
# runs removes it. A process killed outright cannot remove its copy: the INPUTS_KEPT rule does.
HELD_COPIES = {}                                        # {copy directory: fd holding its shared lock, or None (not held yet)}


def release_copy(final):
    fd = HELD_COPIES.get(final)
    HELD_COPIES[final] = None
    if fd is not None:
        os.close(fd)


def drop_copies():
    """At the end of a process: release every copy it held, and remove each when no run phase started (RUN["consumed"]). The stop
    signals wait meanwhile, so a second interrupt does not leave a copy behind."""
    if not HELD_COPIES:                                 # every process that bound none
        return
    mask = sigmask("block", B.critical())
    try:
        for final in list(HELD_COPIES):
            release_copy(final)
            if not RUN["consumed"]:
                B.remove_if_free(final)
            del HELD_COPIES[final]
    finally:
        sigmask("set", mask)


def remove_tree(path):
    """Remove a copy directory baton made read-only; a link is removed itself, never followed."""
    try:
        if os.path.islink(path) or not os.path.isdir(path):
            os.unlink(path)
            return
        for root, dirs, _files in os.walk(path):
            for x in dirs:
                if not os.path.islink(os.path.join(root, x)):
                    os.chmod(os.path.join(root, x), 0o700)
        os.chmod(path, 0o700)
    except OSError:
        pass
    shutil.rmtree(path, ignore_errors=True)


def prune_inputs(top):
    """Keep the newest INPUTS_KEPT copies (by the time each was last used), as stdin/ keeps its scripts, the newest 20 copies set
    aside on a mismatch, and no temporary directory older than an hour (a make_copy that was killed). A copy another baton
    process holds (hold_copy) is never removed."""
    try:
        names = os.listdir(top)
        when = dict((n, os.lstat(os.path.join(top, n)).st_mtime) for n in names)
    except OSError:
        return
    for pattern, keep in ((r"[0-9a-f]{64}\.", INPUTS_KEPT), (r"\.mismatch-", 20)):
        group = sorted((n for n in names if re.match(pattern, n)), key=lambda n: when[n])
        for n in group[:-keep]:
            B.remove_if_free(os.path.join(top, n))      # a copy another process holds stays
    for n in names:
        if n.startswith(".tmp-") and time.time() - when[n] > 3600:
            remove_tree(os.path.join(top, n))


def input_staleness(s):
    """(key, path, why, sha256) of the first `input` value older than FRESH_SECONDS, else None: an input file is written for
    this call. go checks it (unless --reuse); sign and run do not, so a signature made later still runs."""
    for k, (v, mtime, sha, t) in sorted(getattr(s, "input_mtimes", {}).items()):
        why = staleness(mtime) if t == "input" else None
        if why:
            return k, v, why, sha
    return None


# Targets of a baton with Params: testable patterns
def target_looking(w):
    """A word that names a target: an absolute path, owner/name (optionally #<n>), <host>:/<path>, a URL, a refs/ name."""
    return (w.startswith("/") or "://" in w or w.startswith("refs/") or re.match(r"[^\s/:]+:/", w) is not None
            or re.match(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9][A-Za-z0-9._-]{0,99}(?:#[0-9]+)?\Z", w) is not None)


def target_patterns(s):
    """([pattern], problems): the words of the Targets value before ` — `, each literal text with {key} placeholders of
    declared word keys, or a target-looking word as written; `*` only as a trailing /** right after a placeholder."""
    head = s.field("Targets").split(TARGET_SEP, 1)[0]
    words, probs = head.split(), []
    types = dict((k, t) for k, t, _a in s.params or [])
    if not words:
        probs.append("no pattern before ' \u2014 '")
    for w in words:
        keys = PLACEHOLDER.findall(w)
        rest = PLACEHOLDER.sub("", w)
        if [k for k in keys if k not in types]:
            probs.append("%s names %s, not a declared key" % (esc(w), ", ".join(k for k in keys if k not in types)))
        elif [k for k in keys if types[k] not in TARGET_TYPES]:
            probs.append("%s holds a %s placeholder: file and input values are never targets"
                         % (esc(w), "/".join(types[k] for k in keys if types[k] not in TARGET_TYPES)))
        if "{" in rest or "}" in rest:
            probs.append("%s holds a brace that is not a {key} placeholder" % esc(w))
        if "*" in w and not (w.count("*") == 2 and w.endswith("}/**")):
            probs.append("%s: `*` only as a trailing /** right after a placeholder" % esc(w))
        if not keys and not target_looking(w):
            probs.append("%s is neither a pattern with a placeholder nor a target-looking word" % esc(w))
    return words, probs


def targets_table(s, plan):
    """(table lines, reasons) of the plan against the declared Targets, for a baton with Params whose Targets parse; ([], [])
    for any other. Every plan line holds a declared target as a whole word, and every target-looking word before its first
    ` — ` matches one; a word with a .. segment fails first; a copy under <state>/inputs and a run record under
    <state>/records are exempt from both."""
    if s.params is None or getattr(s, "values", None) is None:
        return [], []
    patterns, probs = target_patterns(s)
    if probs:
        return [], []
    vals = s.values
    declared = [PLACEHOLDER.sub(lambda m: vals.get(m.group(1), ""), p) for p in patterns]
    st = [state_dir(), os.path.realpath(state_dir())]
    exempt = tuple(os.path.join(b, sub) + "/" for b in st for sub in ("inputs", "records"))

    def matches(w):
        return any(w == d or (d.endswith("/**") and (w == d[:-3] or w.startswith(d[:-2]))) for d in declared)

    table, reasons = ["== plan against Targets (%s)" % esc(" ".join(declared))], []
    for i, line in enumerate(plan):
        words = line.split(TARGET_SEP, 1)[0].split()
        why = None
        for w in words:
            if ".." in re.split(r"[/=:]", w):          # any word, after `/`, `=` or `:`: a plan line names resolved paths
                why = "%s has a .. segment" % esc(w)
                break
        if why is None:
            live = [w for w in words if not w.startswith(exempt)]
            outside = [w for w in live if target_looking(w) and not matches(w)]
            if outside:
                why = "%s is not a declared target" % esc(outside[0])
            elif not any(matches(w) for w in live):
                why = "it names no declared target"
        table.append("  %s %s" % ("FAIL" if why else "ok  ", esc(line)))
        if why and len(reasons) < 10:
            reasons.append("plan line %d is outside the declared Targets: %s" % (i + 1, why))
    return table, reasons


def plugin_runs(text):
    """[file] of each `"$BATON_PLUGIN_ROOT/scripts/<file>"` run as the command of a write() call, in order."""
    out = []
    entries = logical_lines(text)
    for k, _n, _p, i, _e, code, _m, word in simple_commands(entries):
        if word == "write":
            m = PLUGIN_SCRIPT_RUN.match(code, write_target(code, i))
            if m:
                out.append(m.group(1) or m.group(2))
    return out


def plugin_name_count(text):
    """How often the variable's name occurs in the text, a backslash-newline joined first (as bash reads it); comments and
    heredoc bodies count too."""
    return len(re.findall(r"BATON_PLUGIN_ROOT", text.replace("\\\n", "")))


def plugin_script_sha(name):
    d = os.path.join(B.plugin_real(), "scripts")
    path = os.path.join(d, name)
    if name.lower() in PLUGIN_SCRIPTS_REFUSED or os.path.islink(path) or os.path.dirname(os.path.realpath(path)) != d \
            or not os.path.isfile(path) or any(same_file(path, os.path.join(d, x)) for x in PLUGIN_SCRIPTS_REFUSED):
        return None
    try:
        with open(path, "rb") as f:
            return sha256(f.read())
    except OSError:
        return None


def same_file(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def scripts_links():
    """The links under <real plugin root>/scripts: a plugin root that holds one runs no plugin script."""
    top, out = os.path.join(B.plugin_real(), "scripts"), []
    for root, dirs, files in os.walk(top):
        dirs[:] = [x for x in dirs if x != "__pycache__" or os.path.islink(os.path.join(root, x))]
        out += [os.path.relpath(os.path.join(root, x), top) for x in dirs + files if os.path.islink(os.path.join(root, x))]
    return sorted(out)


def scripts_tree_sha():
    """One sha256 over every name and byte under <real plugin root>/scripts (a link by its target), bytecode left out."""
    top, parts = os.path.join(B.plugin_real(), "scripts"), []
    for root, dirs, files in os.walk(top):
        dirs[:] = sorted(x for x in dirs if x != "__pycache__")
        for name in sorted(dirs + files):
            p = os.path.join(root, name)
            rel = os.path.relpath(p, top)
            if os.path.islink(p):
                parts.append("L %s %s" % (rel, os.readlink(p)))
            elif name in files and not name.endswith(".pyc"):
                try:
                    with open(p, "rb") as f:
                        parts.append("F %s %s" % (rel, sha256(f.read())))
                except OSError:
                    parts.append("E %s" % rel)
    return sha256("\n".join(parts))


def plugin_script_problems(s):
    """[(line, problem)]: in a session baton, a mention of BATON_PLUGIN_ROOT that is not a plugin script run by write(), and
    a named file that is not a plugin script baton may run."""
    if s.kit:
        return []
    probs = []
    runs, names = len(plugin_runs(s.text)), plugin_name_count(s.text)
    if names != runs:
        probs.append((0, 'BATON_PLUGIN_ROOT occurs %d time%s, but only %d %s write "<plan>" bash|python3 -I -B '
                         '"$BATON_PLUGIN_ROOT/scripts/<file>" …: a session baton names it nowhere else (not in a read, an '
                         'argument, a comment or a heredoc)' % (names, "" if names == 1 else "s", runs,
                                                               "is" if runs == 1 else "are")))
    for name, sha in sorted(s.plugin_scripts.items()):
        if sha is None:
            probs.append((0, "scripts/%s is not a plugin script baton may run (missing, a link, not directly in %s, or "
                             "baton itself)" % (name, os.path.join(B.plugin_real(), "scripts"))))
    links = scripts_links() if s.plugin_scripts else []
    if links:
        probs.append((0, "the plugin's scripts/ holds a link (%s): baton runs no plugin script from it" % ", ".join(links)))
    return probs
