"""permissions: the owner's Claude Code rules for baton (printed and checked, never written)."""
import json
import os
import re
import shlex
import stat
import subprocess
import sys

from baton_parts.domain.constants import ENV, MAX_REGISTRY, OK, OTHER_SDLC, PERMS, SDLC, USAGE
from baton_parts.app.printing import esc, say, shown, shown_join
from baton_parts.app.script import read_small, usable_path
from baton_parts.app.phases import ensure_state, mode_source, read_mode, state_dir
from baton_parts.app.claude import rule_path, typed

# Set by baton.py when it loads (by the copy loaded last): its handle.
B = None

ALLOWED_SUBS = (("new", "act"), ("check", "act.sh"), ("rehearse", "act.sh"), ("run", "act.sh"), ("go", "act.sh"),
                ("list", "merge"), ("pack", "act.sh user:act"), ("log", "--tail 5"))
SEAL_PROBE = "--seal 0123456789abcdef.0123456789abcdef act.sh"
RULE_RE = re.compile(r"^\s*([A-Za-z0-9_]+)\s*(?:\((.*)\))?\s*$", re.S)
# a version directory of the sdlc cache, as Claude Code names it: X.Y.Z, X.Y.Z-<12 hex> (a tag-resolved dependency), <12 hex> (a git
# marketplace whose plugin carries no version), <12 hex>-<8 hex> (a git-subdir plugin source) or unknown (a directory marketplace without git)
VERSIONED = re.compile(r"/vibemaestro-sdlc/(\d+\.\d+\.\d+(?:-[0-9a-f]{12})?|[0-9a-f]{12}(?:-[0-9a-f]{8})?|unknown)/")
# The kit's machines commit without Claude Code's attribution (the owner's setup). The object form: old Claude Code versions reject a boolean `attribution`.
ATTRIBUTION_OFF = {"commit": "", "pr": "", "sessionUrl": False}


def claude_config_dir():
    c = os.environ.get("CLAUDE_CONFIG_DIR", "")
    return c if os.path.isabs(c) else os.path.join(os.path.expanduser("~"), ".claude")


def linked_home(cfg, name):
    """(the Claude config directory whose `name`, `plugins` or `settings.json`, the directory `cfg` uses, why it is refused).
    No link at <cfg>/<name>: (cfg, None). A link is accepted only as another Claude config directory of this user shares its
    own: its one-hop target is its real path (no chain, loop or dangling link) named `name`, in a directory D right in the
    home ($HOME or the password database's) named .claude*, D is not cfg, and D and the target are this uid's and not group- or
    world-writable; then (D, None). `settings.json` only with `plugins` linked to the same D: one rule set and one launcher.
    Anything else: (None, the reason, naming the real path). No uid (Windows): none accepted."""
    link = os.path.join(cfg, name)
    if not os.path.islink(link):
        return cfg, None
    real = os.path.realpath(link)
    d = os.path.dirname(real)
    homes = [os.path.expanduser("~")]
    try:
        import pwd
        homes.append(pwd.getpwuid(os.getuid()).pw_dir)
    except (ImportError, KeyError, AttributeError):    # no password entry: $HOME alone
        pass
    homes = {os.path.realpath(h) for h in homes if os.path.isabs(h)}
    try:
        target = os.path.normpath(os.path.join(cfg, os.readlink(link)))
        sts = [os.lstat(d), os.lstat(real)]
        uid = os.getuid()
    except (OSError, AttributeError):
        sts = None
    kind = stat.S_ISDIR if name == "plugins" else stat.S_ISREG
    if (sts and real == target and os.path.basename(real) == name and kind(sts[1].st_mode)
            and os.path.dirname(d) in homes and os.path.basename(d).startswith(".claude") and d != os.path.realpath(cfg)
            and all(st.st_uid == uid and not st.st_mode & 0o022 for st in sts)):
        if name == "plugins" or linked_home(cfg, "plugins")[0] == d:
            return d, None
        return None, ("%s is a symbolic link to %s, but %s does not link to %s: a profile shares its settings only with its "
                      "plugins" % (link, real, os.path.join(cfg, "plugins"), os.path.join(d, "plugins")))
    return None, ("%s is a symbolic link to %s, not the %s of another Claude config directory of this user (~/.claude*, one "
                  "link, owned by this user, not group- or world-writable)" % (link, real, name))


def plugins_home():
    """The Claude config directory whose plugins this one uses: the one an accepted `plugins` link leads to, else this one
    (a refused link is read as before: its rules and launcher are this directory's, and what reads through it refuses)."""
    cfg = claude_config_dir()
    return linked_home(cfg, "plugins")[0] or cfg


def linked_install_paths():
    """The registry's installPath values spelled through this directory's accepted `plugins` link: a session of such a plugin
    types that spelling, which the rules (built on the real path) do not match as text."""
    cfg = claude_config_dir()
    if plugins_home() == cfg:
        return []
    try:
        data = json.loads(read_small(os.path.join(cfg, "plugins", "installed_plugins.json"), MAX_REGISTRY, nofollow=False))
    except (OSError, ValueError, RecursionError):
        return []
    ids = data.get("plugins") if isinstance(data, dict) else None
    pre = os.path.join(cfg, "plugins", "")
    return sorted({e["installPath"] for es in (ids.values() if isinstance(ids, dict) else []) if isinstance(es, list)
                   for e in es if isinstance(e, dict) and isinstance(e.get("installPath"), str) and e["installPath"].startswith(pre)})


# the launcher as the kit's text (the core, the rule, the skill) tells a session to type it: the default state directory, in the
# `~/` spelling the printed rules allow; SessionStart names this machine's launcher where it lies elsewhere (launcher_line)
TEXT_LAUNCHER = "~/.local/state/vibemaestro/baton/bin/baton"


def launcher_path():
    return os.path.join(state_dir(), "bin", "baton")


def launcher_current():
    """True when the installed launcher holds this machine's rendering of this version's launcher."""
    try:
        with open(launcher_path(), encoding="utf-8") as f:
            return f.read() == B.launcher_text()
    except (OSError, ValueError, B.Stop):
        return False


def registry_other():
    """(this version, the registry's version, the registry's plugin root) when this baton.py is an installed copy and the
    launcher would run another one: the registry's `vibemaestro-sdlc@vibemaestro` entry with the latest `lastUpdated` whose real
    path is a version directory of <claude dir>/plugins/cache/vibemaestro/vibemaestro-sdlc holding scripts/baton.py, read the way
    the launcher reads it, while no entry lists this copy any more (a plugin update moved it: a restart loads the new one). None
    in every other case: a copy outside that cache (a pod's sdlc, a clone), no registry, no entry, an entry the launcher refuses
    outright, or this copy still listed (another scope's entry is the latest: a restart would load this copy again); there the
    permission commands behave as before."""
    plugins = os.path.join(os.path.realpath(plugins_home()), "plugins")
    base = os.path.join(plugins, "cache", "vibemaestro", SDLC)
    me = B.plugin_real()
    if os.path.dirname(me) != base:
        return None
    try:
        data = json.loads(read_small(os.path.join(plugins, "installed_plugins.json"), MAX_REGISTRY, nofollow=False))
    except (OSError, ValueError, RecursionError):
        return None
    ids = data.get("plugins") if isinstance(data, dict) else None
    entries = ids.get("%s@vibemaestro" % SDLC) if isinstance(ids, dict) else None
    best, listed = None, False
    for e in entries if isinstance(entries, list) else []:
        path = e.get("installPath") if isinstance(e, dict) else None
        if not usable_path(path):
            return None
        real = os.path.realpath(path)
        if os.path.dirname(real) != base or not VERSIONED.fullmatch("/%s/%s/" % (SDLC, os.path.basename(real))):
            return None
        listed = listed or real == me
        stamp = e.get("lastUpdated") if isinstance(e.get("lastUpdated"), str) else ""
        if os.path.isfile(os.path.join(real, "scripts", "baton.py")) and (best is None or stamp > best[0]):
            best = (stamp, real)
    if best is None or listed:
        return None
    return os.path.basename(me), os.path.basename(best[1]), best[1]


def other_line(other):
    """The one line for a session whose sdlc is not the registry's: it never names this copy's --install-launcher, whose
    launcher would replace the installed sdlc's."""
    return shown("baton permissions: this session runs a different vibemaestro-sdlc version than the installed one (session %s, "
                 "installed %s): restart Claude Code", other[0], other[1])


LAUNCHER_PROBE = """import json, sys
def probe(src):
    ns = {"__name__": "baton_launcher_probe"}
    exec(compile(src, "<launcher>", "exec"), ns)
    try:
        ns["resolve"]()
    except ns["Refused"] as e:
        return str(e) or "no reason given"
with open(sys.argv[1], encoding="utf-8") as f:
    installed = f.read()
print(json.dumps([probe(installed), probe(sys.stdin.read())]))
"""


def launcher_refuses():
    """The reason the installed launcher refuses every baton.py when this version's launcher would not (a reinstall fixes it),
    from each one's own resolve(): both are loaded under python3 -I without their __main__ (no re-exec, no baton.py started); the
    installed one is already what every allowed baton command runs. None when the installed one resolves, when this version's
    refuses too (the registry is at fault, not the copy), or when the probe cannot tell."""
    try:
        p = subprocess.run([sys.executable, "-I", "-c", LAUNCHER_PROBE, launcher_path()], input=B.launcher_text(),
                           capture_output=True, text=True, timeout=5)
        installed, mine = json.loads(p.stdout) if p.returncode == 0 else (None, None)
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, B.Stop):
        return None
    return installed if isinstance(installed, str) and mine is None else None


def tilde_launcher():
    """The launcher spelled from `~/` when it lies under HOME and needs no quoting, else None. The rules match the command text,
    and `~/…/bin/baton run …` is another text for the same command: a call through `~` matched no rule."""
    home = os.path.expanduser("~")
    if not os.path.isabs(home):
        return None
    rel = os.path.relpath(launcher_path(), home)
    if rel == ".." or rel.startswith("../") or shlex.quote(rel) != rel:
        return None
    return "~/" + rel


def entry_command():
    """The command to print in hints: the launcher when it is installed, else this baton.py. Windows: this baton.py always.
    shortcut: the launcher hands over with os.execv/execve, which on Windows may not keep the caller's output and exit code
    (not proved); upgrade when a Windows run measures it, then print the launcher there too."""
    if launcher_current() and not B.WINDOWS:
        return shlex.quote(typed(launcher_path()))
    return "python3 " + shlex.quote(typed(os.path.abspath(B.THIS_FILE)))


OLD_ASK_FINDING = "the old broad ask rule "     # its finding's text starts so: kit:bootstrap sets it aside
OLD_ASK_KIT = ": kit:permissions-upgrade replaces it with the anchored rules"   # …and ends so in the user settings, the kit's file
OWNER_SUBS = ("sign --by owner", "mode")


def spellings(path):
    """The ways a session spells one path as a program word: shell-quoted as the kit prints it, and in double or single quotes
    (each only where those quotes keep the path as it is), without repeats."""
    out = [shlex.quote(path)]
    if not re.search(r'["$`\\!]', path):
        out.append('"%s"' % path)
    if "'" not in path:
        out.append("'%s'" % path)
    return list(dict.fromkeys(out))


def home_spellings(path):
    """`~/rel`, `$HOME/rel` and `"$HOME/rel"` for a path under HOME whose rest needs no quoting, else []."""
    home = os.path.expanduser("~")
    if not os.path.isabs(home):
        return []
    rel = os.path.relpath(path, home)
    if rel == ".." or rel.startswith("../") or shlex.quote(rel) != rel or "*" in rel:
        return []
    return ["~/" + rel, "$HOME/" + rel, '"$HOME/%s"' % rel]


def owner_programs():
    """[(program, wild)]: every program word the ask rules anchor a `sign --by owner` or `mode` call to. wild: the word holds a
    `*` (the version directory under the Claude plugins directory), so its rules are wildcards, else `:*` prefixes. A star only
    ever follows a literal path of this machine: in Claude Code's wildcard `*` is any text, `/` and spaces included. Paths as
    a session types them (typed: `/` on Windows)."""
    lp, plugins = typed(launcher_path()), typed(os.path.join(plugins_home(), "plugins"))
    real = typed(os.path.abspath(B.THIS_FILE))
    progs = [(w, False) for w in spellings(lp) + home_spellings(lp) + ["baton"]]
    tail = "/*/scripts/baton.py"                        # the version directory (cache/…/<version>, or a marketplace's tree)
    lit = plugins.replace("\\", "\\\\").replace("*", "\\*")   # the literal part, escaped as Claude Code's wildcard reads it
    pys = []
    for w in spellings(plugins) + home_spellings(plugins):
        if len(w) > 1 and w[0] in "'\"" and w[-1] == w[0]:
            pys.append((w[0] + w[1:-1].replace(plugins, lit) + tail + w[-1], True))
        else:
            pys.append((w.replace(plugins, lit) + tail, True))
    if not real.startswith(plugins + "/"):
        pys += [(w, False) for w in spellings(real)]                 # a checkout: its own path, nothing wider
    return progs + pys + [("python3 " + w, wild) for w, wild in pys]


def owner_asks():
    """The ask rules: each owner program, then `sign --by owner` or `mode`. A prefix rule matches the call and nothing before it;
    a wildcard rule names the subcommand right after the program, so a `run … mode fast` argument stays out."""
    out = []
    for sub in OWNER_SUBS:
        for prog, wild in owner_programs():
            out.append("Bash(%s %s *)" % (prog, sub) if wild else "Bash(%s %s:*)" % (prog, sub))
    return out


def snippet():
    L, plugins, st = shlex.quote(typed(launcher_path())), rule_path(os.path.join(plugins_home(), "plugins")), rule_path(state_dir())
    allow = ["Bash(%s %s:*)" % (L, sub) for sub, _a in ALLOWED_SUBS] + ["Bash(%s sign --by coordinator-auto:*)" % L]
    T = tilde_launcher()
    if T:                                               # the same commands spelled from ~/
        allow += ["Bash(%s %s:*)" % (T, sub) for sub, _a in ALLOWED_SUBS] + ["Bash(%s sign --by coordinator-auto:*)" % T]
    deny = ["Edit(/%s/**)" % plugins, "Edit(/%s/**)" % st]
    return {"permissions": {"allow": allow, "ask": owner_asks(), "deny": deny}, "attribution": dict(ATTRIBUTION_OFF)}


SCOPE_RANK = {"managed": 0, "project local": 1, "project": 2, "user": 3}


def attribution_warnings(sources):
    """Warnings (text) when Claude Code's attribution is on. Settings objects merge key by key, so each key comes from the first
    scope that sets it: managed, then the project's local file, the project's, the user's; among --settings files the last one
    wins. A key no scope sets is on (Claude Code's default)."""
    order = sorted(enumerate(sources), key=lambda x: (SCOPE_RANK.get(x[1][0], 9), -x[0]))
    got = {}
    for _i, (label, path) in order:
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or "attribution" not in data:
            continue
        a, where = data["attribution"], "%s %s" % (label, path)
        if not isinstance(a, dict):
            return ["`attribution` in %s is %s, not an object (old Claude Code versions reject a boolean)" % (where, json.dumps(a))]
        for k in ATTRIBUTION_OFF:
            if k in a and k not in got:
                got[k] = (a[k], where)
    on = ["%s (%s)" % (k, got[k][1] if k in got else "not set") for k, off in sorted(ATTRIBUTION_OFF.items())
          if k not in got or got[k][0] != off]
    return ["Claude Code's attribution is on: %s; commits and PRs carry it" % ", ".join(on)] if on else []


def wildcard_re(pattern):
    """Claude Code's wildcard: `\\*` a literal star, `*` any text, a single trailing ` *` also matches nothing."""
    out, i, stars = [], 0, 0
    while i < len(pattern):
        c = pattern[i]
        if c == "\\" and i + 1 < len(pattern) and pattern[i + 1] in "*\\":
            out.append(re.escape(pattern[i + 1]))
            i += 2
            continue
        if c == "*":
            stars += 1
            out.append(".*")
        else:
            out.append(re.escape(c))
        i += 1
    rx = "".join(out)
    if stars == 1 and rx.endswith(r"\ .*"):
        rx = rx[:-len(r"\ .*")] + "(?: .*)?"
    return re.compile("^" + rx + "$", re.S)


def has_wildcard(content):
    i = 0
    while i < len(content):
        if content[i] == "\\":
            i += 2
            continue
        if content[i] == "*":
            return True
        i += 1
    return False


def bash_matches(content, cmd):
    """Whether the content of a `Bash(…)` rule (None: a bare `Bash`) matches one simple command."""
    if content is None or content.strip() in ("", "*", ":*"):
        return True
    norm = re.sub(r"[ \t]+", " ", cmd.strip())
    c = content.strip()
    if c.endswith(":*"):
        prefix = re.sub(r"[ \t]+", " ", c[:-2])
        return norm == prefix or norm.startswith(prefix + " ")
    if has_wildcard(c):
        return bool(wildcard_re(re.sub(r"[ \t]+", " ", c)).match(norm))
    return norm == re.sub(r"[ \t]+", " ", c)


def glob_re(pattern):
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("^" + "".join(out) + "$", re.S)


def path_matches(content, path):
    """Whether a path rule covers an absolute path: `//abs`, `~/…` or `**/…` patterns, gitignore-style (a rule that matches a
    directory covers what is inside). Relative patterns depend on the settings file's place and are not counted."""
    if content is None or content.strip() in ("", "**", "*"):
        return True
    c = content.strip()
    if c.startswith("//"):
        rx = glob_re(c[1:])
    elif c.startswith("~/"):
        rx = glob_re(rule_path(os.path.join(os.path.expanduser("~"), c[2:])))
    elif c.startswith("**/"):
        rx = glob_re("/" + c)
    else:
        return False
    p = rule_path(os.path.normpath(path))              # Windows: the POSIX form Claude Code matches (C:\\x is /c/x)
    while True:
        if rx.match(p) or rx.match(p + "/"):
            return True
        up = os.path.dirname(p)
        if up == p:
            return False
        p = up


RULES_READ = {}


def load_rules(sources):
    """[(list, tool, content, rule text, label)] of the readable sources, and the problems of the unreadable ones (read once)."""
    key = tuple(sources)
    if key not in RULES_READ:
        RULES_READ[key] = read_rules(sources)
    return RULES_READ[key]


def read_rules(sources):
    rules, probs = [], []
    for label, path in sources:
        if not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            probs.append(("UNREADABLE", "%s settings %s cannot be read (%s): its rules are not checked" % (label, path, e)))
            continue
        perms = data.get("permissions") if isinstance(data, dict) else None
        if not isinstance(perms, dict):
            continue
        for kind in ("deny", "ask", "allow"):
            for r in perms.get(kind) or []:
                m = RULE_RE.match(r) if isinstance(r, str) else None
                if m:
                    rules.append((kind, m.group(1), m.group(2), r, "%s %s" % (label, path)))
    return rules, probs


def decide(rules, cmd):
    """(decision, rule) for one Bash command: the first match of deny, ask, allow; (None, None) when no rule matches."""
    for kind in ("deny", "ask", "allow"):
        for k, tool, content, text, where in rules:
            if k == kind and tool == "Bash" and bash_matches(content, cmd):
                return kind, (text, where)
    return None, None


def owner_probe_programs():
    """The program words of a real `sign --by owner` or `mode` call, written out for this machine as the kit prints them or a
    session types them: the launcher (bare, quoted, from ~/ or $HOME), a bare `baton`, and baton.py of a cached version, of the
    marketplace's tree and of this copy when it lies under the plugins directory, each bare, quoted and after python3. A checkout
    elsewhere is a developer's copy: --print names it when it prints, but another copy's check does not require it."""
    lp, plugins = typed(launcher_path()), typed(os.path.join(plugins_home(), "plugins"))
    real = typed(os.path.abspath(B.THIS_FILE))
    out = spellings(lp) + home_spellings(lp) + ["baton"]
    pys = [plugins + "/cache/vibemaestro/vibemaestro-sdlc/0.0.0/scripts/baton.py",
           plugins + "/marketplaces/vibemaestro/plugins/vibemaestro-sdlc/scripts/baton.py"]
    pys += [real] if real.startswith(plugins + "/") else []
    words = []
    for p in pys:
        words += spellings(p) + home_spellings(p)
    return list(dict.fromkeys(out + words + ["python3 " + w for w in words]))


def owner_probes():
    """The spellings of `sign --by owner` that the ask rules must catch."""
    out = []
    for prog in owner_probe_programs():
        out += ["%s sign --by owner %s" % (prog, SEAL_PROBE), "%s sign --by owner --queued 0123456789abcdef" % prog,
                "%s sign --by owner --approve /tmp/approval.json" % prog]
    return out


def mode_probes():
    """The spellings of a mode change that the ask rules must catch."""
    out = []
    for prog in owner_probe_programs():
        out += ["%s mode auto" % prog, "%s mode manual" % prog, "%s mode trust github.com/acme/app" % prog]
    return out


def mention_probes():
    """(what, command): commands that only mention a sign or a mode call; no ask rule may catch them."""
    L, real = shlex.quote(typed(launcher_path())), shlex.quote(typed(os.path.abspath(B.THIS_FILE)))
    return [("a printf piped to a message send", "printf 'next: %s sign --by owner %s\\n' | sandbox.sh send w -" % (L, SEAL_PROBE)),
            ("an echo", 'echo "then run %s mode auto"' % L),
            ("a python heredoc", "python3 - <<'EOF'\nprint('python3 %s sign --by owner %s')\nEOF" % (real, SEAL_PROBE)),
            ("a heredoc into a file", "cat > note.md <<'EOF'\n%s mode auto\nEOF" % L),
            ("a quoted string", "'%s sign --by owner' is the owner's line" % L),
            ("a gh comment body", 'gh issue comment 561 --body "the rule asked for python3 %s mode auto"' % real),
            ("a gh comment by its path", '/usr/bin/gh issue comment 561 --body "%s mode auto"' % real),
            ("a gh issue body", "gh issue create --title t --body 'baton sign --by owner and baton.py mode manual'"),
            ("a commit message", 'git commit -m "docs: %s sign --by owner, then python3 %s mode auto"' % (L, real)),
            ("a grep", "grep -rn 'baton sign --by owner' kb"), ("a grep", 'grep -rn "/baton mode auto" .')]


STALE_ALLOW_KIT = ": kit:bootstrap removes it"   # a stale allow rule in the user settings ends so: the one rule kind kit:bootstrap removes


def stale_allows(rules):
    """The texts of the allow Bash rules in `rules` (as read_rules gives them) that name baton and an sdlc version other than the
    one this baton.py runs from. Nothing when this copy is not under a version directory: the installed version is then unknown."""
    mine = VERSIONED.search(typed(os.path.abspath(B.THIS_FILE)) + "/")
    if mine is None:
        return []
    return [text for k, tool, content, text, _w in rules if k == "allow" and tool == "Bash" and "baton" in (content or "")
            and VERSIONED.search(content or "") and VERSIONED.search(content).group(1) != mine.group(1)]


def perm_findings(sources):
    """[(kind, text)]: kind is MISSING, STALE, UNSAFE or UNREADABLE. Empty when the rules in force hold the snippet's split."""
    rules, probs = load_rules(sources)
    out = list(probs)
    L, real = shlex.quote(typed(launcher_path())), typed(os.path.abspath(B.THIS_FILE))
    q = lambda c: "`%s`" % c                                                          # noqa: E731
    want_allow = ["%s %s %s" % (L, sub, a) for sub, a in ALLOWED_SUBS]
    auto_sign = "%s sign --by coordinator-auto %s" % (L, SEAL_PROBE)
    owner, modes = owner_probes(), mode_probes()
    probes, T = want_allow + [auto_sign], tilde_launcher()
    if T:
        probes += ["%s %s %s" % (T, sub, a) for sub, a in ALLOWED_SUBS] + ["%s sign --by coordinator-auto %s" % (T, SEAL_PROBE)]
    for cmd in probes:
        d, r = decide(rules, cmd)
        if d is None:
            out.append(("MISSING", "no allow rule for %s" % q(cmd)))
        elif d == "ask" and cmd == auto_sign:
            out.append(("STALE", "the ask rule %s (%s) also asks for %s: a broad sign ask puts every normal baton in a dialog"
                        % (q(r[0]), r[1], q(cmd))))
        elif d != "allow":
            out.append(("STALE", "the %s rule %s (%s) catches %s, which should be allowed" % (d, q(r[0]), r[1], q(cmd))))
    for cmd in owner + modes:
        d, r = decide(rules, cmd)
        if d is None:
            out.append(("MISSING", "no ask rule for %s" % q(cmd)))
        elif d == "allow":
            out.append(("UNSAFE", "the allow rule %s (%s) lets %s run with no dialog" % (q(r[0]), r[1], q(cmd))))
        elif d == "deny":
            out.append(("MISSING", "the deny rule %s (%s) blocks %s: it must ask" % (q(r[0]), r[1], q(cmd))))
        for k, tool, content, text, where in rules:
            if k == "allow" and tool == "Bash" and bash_matches(content, cmd) and d != "allow":
                out.append(("UNSAFE", "the allow rule %s (%s) matches %s; only the ask rule in front of it makes a dialog"
                            % (q(text), where, q(cmd))))
    for k, tool, content, text, where in rules:
        if k == "ask" and tool == "Bash" and text in B.OLD_ASKS:
            out.append(("STALE", OLD_ASK_FINDING + "%s (%s) asks for any command that only mentions it (a printf, a heredoc, "
                                 "a commit message)%s" % (q(text), where, OLD_ASK_KIT if where.split(" ")[0] in ("user", "given")
                                                          else ": the owner removes it there by hand (kit:permissions-upgrade "
                                                               "changes only the user settings)")))
    serves = lambda content: content and any(bash_matches(content, c) for c in owner + modes)   # noqa: E731
    for what, cmd in mention_probes():
        for k, tool, content, text, where in rules:      # an owner's own ask rule (`git commit:*`) that asks no sign or mode is theirs
            if k == "ask" and tool == "Bash" and text not in B.OLD_ASKS and serves(content) and bash_matches(content, cmd):
                out.append(("STALE", "the ask rule %s (%s) asks for a command that only mentions a sign or a mode call (%s): "
                                     "a dialog must mean the call" % (q(text), where, what)))
    plugins, st = os.path.join(plugins_home(), "plugins"), state_dir()
    guarded = (os.path.join(plugins, "installed_plugins.json"),
               os.path.join(plugins, "cache", "vibemaestro", "vibemaestro-sdlc", "0.0.0", "scripts", "baton.py"),
               os.path.join(st, "bin", "baton"), os.path.join(st, "mode"), os.path.join(st, "remotes"),
               os.path.join(st, "signatures", "x.json"))
    for path in guarded:
        if not any(k == "deny" and tool == "Edit" and path_matches(content, path) for k, tool, content, _t, _w in rules):
            out.append(("MISSING", "no deny Edit rule covers %s" % path))
    mine = VERSIONED.search(real + "/")
    for k, tool, content, text, where in rules:
        if tool == "Write" and k == "deny" and any(path_matches(content, p) for p in guarded):
            out.append(("STALE", "%s (%s): Claude Code does not match Write(path) rules; Edit(path) covers every write tool"
                        % (q(text), where)))
        m = VERSIONED.search(content or "")
        if m and (mine is None or m.group(1) != mine.group(1)) and "baton" in (content or ""):
            kit = STALE_ALLOW_KIT if where.startswith("user ") and stale_allows([(k, tool, content, text, where)]) else ""
            out.append(("STALE", "%s (%s) names version %s%s" % (q(text), where, m.group(1), kit)))
    if not os.path.exists(launcher_path()):
        out.append(("MISSING", "the launcher %s is not installed" % launcher_path()))
    elif not launcher_current():
        why = launcher_refuses()
        if why:                                         # first: every baton fails until it is reinstalled; the reason is the
            # launcher's own text (it can carry registry values) and the SessionStart line formats findings raw: escaped here
            out.insert(0, ("STALE", "the launcher %s cannot run the installed vibemaestro-sdlc (%s): every baton is refused "
                                    "until --install-launcher from the installed sdlc" % (launcher_path(), esc(why))))
        else:
            out.append(("STALE", "the launcher %s differs from this version's" % launcher_path()))
    seen, uniq = set(), []
    for f in out:
        if f not in seen:
            seen.add(f)
            uniq.append(f)
    return uniq


def baton_rules_present(sources):
    rules, _p = load_rules(sources)                                  # read once by perm_findings already
    return any("baton" in (content or "") or state_dir() in (content or "") for _k, _t, content, _x, _w in rules)


def fix_hint():
    me = "python3 " + shlex.quote(os.path.abspath(B.THIS_FILE))
    if launcher_current():
        return "%s permissions --print" % me
    return "%s permissions --install-launcher, then %s permissions --print" % (me, me)


def launcher_line():
    """The SessionStart line naming an installed launcher that does not lie at TEXT_LAUNCHER, spelled as the printed rules allow
    it (the `~/` spelling, else the quoted path), or None: at the default place the kit's text is already right."""
    if not os.path.isfile(launcher_path()):
        return None
    typed = tilde_launcher() or shlex.quote(launcher_path())
    if typed == TEXT_LAUNCHER:
        return None
    return shown("baton launcher: here it is %s; type it where the kit's text says %s", typed, TEXT_LAUNCHER)


def session_warning():
    """One line for SessionStart's session context, or None. In mode manual with no baton rule anywhere, a missing rule is not a
    finding: there every baton command opening a dialog is the intended behaviour; a stale or unsafe rule still is. A session
    whose sdlc is not the registry's gets the restart line only: its view of the rules and the launcher is another version's. A
    launcher away from TEXT_LAUNCHER adds launcher_line. The person never sees the line (the hook cannot know their language): it
    tells the session what to say and which kit to offer, never a command for the person. It goes into the session context as
    it is, so it is built by shown: a path in a finding cannot start a line there."""
    other = registry_other()
    if other:
        return shown("%s; tell the person this in one plain line, in their language", other_line(other))
    sources, mode = B.settings_sources(), read_mode()
    found = perm_findings(sources)
    if mode == "manual" and not baton_rules_present(sources):
        found = [f for f in found if f[0] != "MISSING"]
    parts = [launcher_line()]
    if found:
        kinds = sorted(set(k for k, _t in found))
        head = shown("baton permissions (mode %s): %d %s (first: %s)", mode, len(found), "/".join(k.lower() for k in kinds),
                     found[0][1])
        # what each kit clears (gates/permissions_upgrade.py: an old ask in the user settings; gates/bootstrap.py: a rule it
        # adds and the launcher, the old asks set aside for permissions-upgrade); anything else both refuse
        old = [t.startswith(OLD_ASK_FINDING) and t.endswith(OLD_ASK_KIT) for _k, t in found]
        hand = [t for (k, t), o in zip(found, old) if not (o or t.startswith("the launcher ") or t.endswith(STALE_ALLOW_KIT)
                                                            or (k == "MISSING" and not t.startswith("the deny rule ")))]
        if hand:
            parts.insert(0, shown("%s. No kit fixes %s: name it to the owner, who removes or changes it in Claude Code's "
                                  "permission settings; hand the person no command. Tell the person in one plain line, in their "
                                  "language, that a baton permission rule on this machine needs their change", head, hand[0]))
        else:
            parts.insert(0, shown("%s. Offer the fix, %s, run through the owner's dialog; hand the person no command. Tell the "
                                  "person in one plain line, in their language, that the baton permissions on this machine are "
                                  "out of date and the session can fix them with one approval", head,
                                  "kit:permissions-upgrade (skill batonrun)" if all(old)
                                  else "skill vibemaestro-sdlc:bootstrap (kit:bootstrap)"))
    parts = [x for x in parts if x]
    return shown_join("; ", parts) if parts else None


def cmd_permissions(rest):
    usage = "usage: baton.py permissions --print | --check [--settings F]... | --install-launcher [--force]"
    other = registry_other()
    if rest == ["--print"]:
        for ln in json.dumps(snippet(), indent=2).split("\n"):      # json writes every control character as \uXXXX
            say("%s", ln)
        if other:
            say("%s", other_line(other), out=sys.stderr)
        if not other and not launcher_current():
            say("baton: the launcher these rules name is not installed (or not current): run %s permissions --install-launcher",
                "python3 " + shlex.quote(os.path.abspath(B.THIS_FILE)), out=sys.stderr)
        return OK
    if rest[:1] == ["--install-launcher"] and rest[1:] in ([], ["--force"]):
        force = rest[1:] == ["--force"]
        if other and not force:                         # a code, not a Stop: the bootstrap gate calls this in process
            say("baton: %s; nothing written. The installed one writes its launcher: python3 -I %s permissions "
                "--install-launcher (--force overrides this refusal)", other_line(other)[len("baton permissions: "):],
                shlex.quote(os.path.join(other[2], "scripts", "baton.py")), out=sys.stderr)
            return OTHER_SDLC
        d = ensure_state()
        try:
            os.makedirs(os.path.join(d, "bin"), mode=0o700, exist_ok=True)
            B.write_private(launcher_path(), B.launcher_text())
            os.chmod(launcher_path(), 0o700)
        except OSError as e:
            raise B.Stop(ENV, "the launcher cannot be installed: %s", e.strerror or e)
        say("launcher %s installed: the permission rules name it (%s permissions --print)", launcher_path(), entry_command())
        return OK
    if not rest or rest[0] != "--check":
        raise B.Stop(USAGE, "%s", usage)
    files, i = [], 1
    while i < len(rest):
        if rest[i] == "--settings" and i + 1 < len(rest):
            files.append(rest[i + 1])
            i += 2
        else:
            raise B.Stop(USAGE, "%s", usage)
    sources = [("given", os.path.abspath(f)) for f in files] or B.settings_sources()
    for f in files:
        if not os.path.isfile(f):
            raise B.Stop(USAGE, "--settings %s: no such file", f)
    if other:
        say("%s", other_line(other))
        return OTHER_SDLC
    found = perm_findings(sources)
    m, src = mode_source()
    say("baton permissions: mode %s (from %s); settings read: %s", m, B.SOURCES[src],
        ", ".join(p for _l, p in sources if os.path.exists(p)) or "none")
    ignored = B.machine_policy()[1]
    if ignored:
        say("%-10s the machine policy is ignored: %s (it does not change the exit code)", "NOTE", ignored)
    linked = linked_install_paths()
    if linked:
        say("%-10s the plugin registry names %s (%d in all) through the plugins link to %s: the rules name the real path, so "
            "a call typed this way meets no ask rule by its text (it does not change the exit code)", "NOTE", linked[0],
            len(linked), os.path.join(plugins_home(), "plugins"))
    for kind, text in found:
        say("%-10s %s", kind, text)
    for text in attribution_warnings(sources):
        say("%-10s %s; --print has the block that turns it off (it does not change the exit code)", "WARNING", text)
    if not found:
        say("ok: the rules hold the split (the session signs Stops: none in mode auto; the owner's signature and mode ask)")
        return OK
    say("fix: %s; apply the printed rules through Claude Code's settings (/permissions or settings.json): baton never writes "
        "them", fix_hint())
    return PERMS
