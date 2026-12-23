"""The brain that is installed and the plugins that extend it: its place and bins on PATH, the extensions enabled for a project."""
import os
import stat

from brain_store_parts.domain.claude import depends_on
from brain_store_parts.app.places import bound, config_dir, env_marked, same_path, session_id, shell_dir, worker
from brain_store_parts.app.config import _PROJECT

# Set by brain_store.py when it loads: its handle and the names kept there that these read.
BRAIN_ROOT = None
MANAGED_SETTINGS = None
S = None
json_capped = None


def installed_brain(project=None):
    """Real path of the vibemaestro-brain install the settings enable for the session's project (installed_plugins.json, the
    entry that applies to it); None when that cannot be told: no registry or one that does not read, none enabled, two
    enabled, or a path that is not a directory."""
    project = project or session_project()
    if not os.path.isabs(project):                  # the shell's directory was deleted: no project's settings to read
        return None
    project = os.path.realpath(project)
    reg = json_capped(os.path.join(config_dir(), "plugins", "installed_plugins.json"), EXT_FILE_MAX)
    ids = reg.get("plugins") if isinstance(reg, dict) else None
    enabled = enabled_ids(project) if isinstance(ids, dict) else {}
    found = {}
    for pid in sorted(ids) if isinstance(ids, dict) else []:
        if pid.split("@")[0] != "vibemaestro-brain" or enabled.get(pid) is not True:
            continue
        e = applicable(ids[pid], project)
        p = e.get("installPath") if isinstance(e, dict) else None
        if isinstance(p, str) and os.path.isabs(p) and os.path.isdir(p):
            found[os.path.normcase(os.path.realpath(p))] = os.path.realpath(p)
    return list(found.values())[0] if len(found) == 1 else None


def in_tree(root):
    """A brain's real root runs from a repository's tree: a `.git` beside `plugins/`, outside Claude Code's plugins directory
    (a marketplace clone there is an install copy). Such a brain only warns, here and in the hook."""
    return (os.path.lexists(os.path.join(os.path.dirname(os.path.dirname(root)), ".git"))
            and not inside(os.path.normcase(root), os.path.normcase(os.path.realpath(os.path.join(config_dir(), "plugins")))))


def foreign_brain():
    """(this brain's root, the installed one's, runs from a repository's tree) when this brain is not the installed one; None
    when it is, or when the installed one cannot be told."""
    inst = installed_brain()
    own = os.path.realpath(BRAIN_ROOT)
    if inst is None or same_path(own, inst):
        return None
    return own, inst, in_tree(own)


def brain_bins():
    """[(PATH entry, its brain's real root)] of the PATH entries that hold a brain (bin/brain beside scripts/brain.py, executable
    off Windows), in PATH order, each brain once. Not shutil.which: on Windows it finds no `brain`, which has no extension."""
    out, seen = [], set()
    for p in os.environ.get("PATH", "").split(os.pathsep):
        if not os.path.isabs(p):
            continue
        r = os.path.dirname(os.path.realpath(p))
        b = os.path.join(p, "brain")
        if (os.path.normcase(r) not in seen and os.path.isfile(b) and (S.WINDOWS or os.access(b, os.X_OK))
                and os.path.isfile(os.path.join(r, "scripts", "brain.py"))):
            seen.add(os.path.normcase(r))
            out.append((p, r))
    return out


def path_chain():
    """[(short command, {PATH entries it was started with})] of the processes above this one, nearest first; [] where their
    environment cannot be read (Linux /proc only)."""
    out, pid = [], os.getppid()
    while pid > 1 and len(out) < 64:
        try:
            with open("/proc/%d/environ" % pid, "rb") as f:
                env = f.read().split(b"\0")
            with open("/proc/%d/cmdline" % pid, "rb") as f:
                argv = [os.fsdecode(a) for a in f.read().split(b"\0") if a]
            with open("/proc/%d/stat" % pid) as f:
                ppid = int(f.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
        path = next((os.fsdecode(kv[5:]) for kv in env if kv.startswith(b"PATH=")), "")
        name = " ".join(os.path.basename(a) for a in argv[:2 if argv[1:2] and not argv[1].startswith("-") else 1])
        out.append((name[:60] or "?", {os.path.normpath(x) for x in path.split(os.pathsep) if x}))
        pid = ppid
    return out


def path_origin(entry, chain, marked):
    """Where a PATH entry came from: the session start's own line, else the process that started the outermost one holding it
    (in a session, a process that started Claude Code, or its Bash shell: the profile it snapshots, CLAUDE_ENV_FILE, the
    command)."""
    if marked and same_path(entry, marked):
        return "put first by the brain's session start, CLAUDE_ENV_FILE"
    if not chain:
        return "its source cannot be read on this system"
    held = [i for i, (_, dirs) in enumerate(chain) if os.path.normpath(entry) in dirs]
    if not held:
        return "set by %s, which started this brain" % chain[0][0]
    i = held[-1]
    if i + 1 < len(chain):
        return "from %s, which started %s with it" % (chain[i + 1][0], chain[i][0])
    return "inherited from %s, the first process read" % chain[i][0]


def path_lines():
    """doctor's lines on which brain runs: this one against the installed one, then each brain on PATH in order."""
    inst = installed_brain()
    out = []
    other = foreign_brain() if inst else None
    if inst is None:
        out.append(("info", "the installed brain cannot be told (no single enabled vibemaestro-brain in installed_plugins.json "
                            "that reads): nothing is refused"))
    elif other:
        out.append(("warn", "this brain %s is not the installed one %s: %s" % (other[0], inst, "it runs from a repository's tree, "
                    "so its writes are let through" if other[2] else "its writes are refused")))
    bins = brain_bins()
    if not bins:
        out.append(("info", "no brain on PATH"))
    sid = session_id()
    chain, marked = path_chain(), env_marked(sid) if sid else None
    for n, (p, r) in enumerate(bins, 1):
        tags = (["a bare `brain` runs it"] if n == 1 else []) + (["installed"] if inst and same_path(r, inst) else [])
        level = "info" if n > 1 else "ok" if inst is None or same_path(r, inst) else "warn"
        out.append((level, "brain on PATH %d of %d: %s (%s)" % (n, len(bins), p, "; ".join(tags + [path_origin(p, chain, marked)]))))
    return out


EXT_MARKER = "brain-extension.json"                 # at an extension plugin's root, a regular file
EXT_DEPENDENCY = "vibemaestro-brain"
EXT_FILE_MAX = 1024 * 1024                          # bytes of a settings file or the registry read
SCOPE_RANK = {"local": 0, "project": 1}             # an install entry of the project before the user's
_EXT_FOUND = {}


def session_project():
    """The session's project directory, whose `.claude/settings*.json` Claude Code reads: the hooks' CLAUDE_PROJECT_DIR, else
    the session's record, else the working directory."""
    return _PROJECT[0] if _PROJECT else (bound() or {}).get("project") or shell_dir()


def plain(path):
    """"file", "dir", "link" or "other" for what `path` itself is (never followed), None when it is not there."""
    try:
        m = os.lstat(path).st_mode
    except (OSError, ValueError):
        return None
    return "link" if stat.S_ISLNK(m) else "dir" if stat.S_ISDIR(m) else "file" if stat.S_ISREG(m) else "other"


def inside(path, root):
    """`path` lies strictly below `root` (both real paths)."""
    return path.startswith(root.rstrip(os.sep) + os.sep)


def applicable(entries, project):
    """The install entry of one plugin that applies to `project` (a real path): an entry with `projectPath` applies to that
    project only; a local entry before a project one before the rest. None when none does."""
    best = None
    for e in entries if isinstance(entries, list) else []:
        if not isinstance(e, dict):
            continue
        pp = e.get("projectPath")
        if pp is not None and (not isinstance(pp, str) or os.path.realpath(pp) != project):
            continue
        rank = SCOPE_RANK.get(e.get("scope"), len(SCOPE_RANK)) if isinstance(e.get("scope"), str) else len(SCOPE_RANK)
        if best is None or rank < best[0]:
            best = (rank, e)
    return best[1] if best else None


def enabled_ids(project):
    """{plugin id: bool} of `enabledPlugins` in the user, project, local and managed settings, a later file winning."""
    out = {}
    for p in [os.path.join(config_dir(), "settings.json"), os.path.join(project, ".claude", "settings.json"),
              os.path.join(project, ".claude", "settings.local.json")] + list(MANAGED_SETTINGS):
        obj = json_capped(p, EXT_FILE_MAX)
        ep = obj.get("enabledPlugins") if isinstance(obj, dict) else None
        if isinstance(ep, dict):
            out.update((k, v) for k, v in ep.items() if isinstance(v, bool))
    return out


def extension_roots(project=None):
    """[(plugin id, real root)] of the plugins that extend the brain, in plugin-id order: an install entry that applies to the
    session's project, enabled by a settings file, its root inside `<config dir>/plugins/`, its manifest depending on
    vibemaestro-brain, and EXT_MARKER a regular file at its root. Read once per process and project; never raises."""
    if worker() or os.environ.get("BRAIN_OFF", "") not in ("", "0"):
        return []                                   # a brain that is off, or a worker's, calls no extension
    project = project or session_project()
    if not os.path.isabs(project):                  # no project to read (the shell's directory was deleted): no extension
        return []
    project = os.path.realpath(project)
    if project in _EXT_FOUND:
        return _EXT_FOUND[project]
    out = []
    try:
        plugins = os.path.join(config_dir(), "plugins")
        reg = json_capped(os.path.join(plugins, "installed_plugins.json"), EXT_FILE_MAX)
        ids = reg.get("plugins") if isinstance(reg, dict) else None
        top, enabled = os.path.realpath(plugins), None
        for pid in sorted(ids) if isinstance(ids, dict) else []:
            e = applicable(ids[pid], project)
            inst = e.get("installPath") if isinstance(e, dict) else None
            if not isinstance(inst, str) or not os.path.isabs(inst):
                continue
            root = os.path.realpath(inst)
            if not inside(root, top) or plain(os.path.join(root, EXT_MARKER)) != "file":
                continue
            if enabled is None:
                enabled = enabled_ids(project)
            if enabled.get(pid) is True and depends_on(json_capped(os.path.join(root, ".claude-plugin", "plugin.json"), 65536,
                                                                    follow=False), EXT_DEPENDENCY):
                out.append((pid, root))
    except Exception:  # noqa: BLE001 — finding an extension must never stop the brain
        out = []
    _EXT_FOUND[project] = out
    return out


def extensions(project=None):
    """The extensions of the session's project as brain_ext checked them (a list, with the skipped ones' notes in
    brain_ext.notes()); [] without importing brain_ext when no plugin ships the marker."""
    if not extension_roots(project):
        return []
    import brain_ext
    return brain_ext.found(project)
