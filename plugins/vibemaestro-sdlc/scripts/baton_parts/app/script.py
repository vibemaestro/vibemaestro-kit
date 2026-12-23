"""The script and the kept batons: kits, places, the pin, remotes."""
import hashlib
import json
import os
import re
import stat
import subprocess
import sys

from baton_parts.domain.constants import (
    ENV, INSTALL_DIR, KEPT_MAX, KEPT_NAME_MAX, KIT_NOT_ON_WINDOWS, KIT_RE, MAX_MANIFEST, MAX_REGISTRY, NOINPUT, PLACES,
    PREFIX_WORD, REFUSED, REGISTRY_VERSION, SDLC, USAGE, WINDOWS_KITS, WORD_RE)
from baton_parts.app.printing import esc, say, sha256

# Set by baton.py when it loads (by the copy loaded last): its handle and the names of modules that load after this one.
B = None
state_dir = None


class Kit:
    """Where a kit baton comes from: its file, the real batons/ it lies in (the binding), the plugin root BATON_PLUGIN_ROOT names,
    and the plugin id (None for sdlc's own)."""
    def __init__(self, path, batons, root, pid):
        self.path, self.batons, self.root, self.pid = path, batons, root, pid


KIT_ALIASES = {"coordinator-bootstrap": "bootstrap"}   # an old kit name: it runs the new one for one release, and says so
OLD_NAMES_SAID = set()


def kit_path(arg, quiet=False):
    """The Kit of `kit:<name>`: <sdlc>/batons/<name>.sh, else batons/<name>.sh of the one dependent plugin that ships it
    (dependent_kits). The name is lower-case letters, digits and '-' (no '/', no '.'), and the file must lie in its batons
    directory itself: a link that leads out is refused before anything runs, as are a name sdlc and a dependent plugin both
    ship, a name two dependent plugins ship, and a name only plugins that may not run it ship. An old name (KIT_ALIASES) is
    the new name's file, with one line on stderr per process unless `quiet` (a lookup nobody typed); a dependent plugin that
    ships the old name collides with it as with the new one."""
    name = arg[len("kit:"):]
    if not KIT_RE.match(name):
        raise B.Stop(USAGE, "%s: a kit baton is named by lower-case letters, digits and '-' only (no '/', no '.')", arg)
    if B.WINDOWS and not quiet and KIT_ALIASES.get(name, name) not in WINDOWS_KITS:   # a kit about to run, not a lookup
        raise B.Stop(ENV, KIT_NOT_ON_WINDOWS, arg, ", ".join("kit:" + k for k in WINDOWS_KITS))
    if name not in KIT_ALIASES:
        return B.kit_file(arg, name)
    found = dependent_kits(arg, name)[0]
    if found:
        try:
            B.kit_file("kit:" + KIT_ALIASES[name], KIT_ALIASES[name])
            hint = ": call kit:%s for %s's" % (KIT_ALIASES[name], SDLC)
        except B.Stop:
            hint = ""                                    # the new name is refused too: point at nothing that does not run
        raise B.Stop(USAGE, "%s: %s %s batons/%s.sh, and %s is the old name of %s's kit:%s; a kit name must be unique, so %s names "
                   "neither%s", arg, " and ".join(k.pid for k in found), "ships" if len(found) == 1 else "ship",
                   name, name, SDLC, KIT_ALIASES[name], arg, hint)
    kit = B.kit_file(arg, KIT_ALIASES[name])
    if not quiet and name not in OLD_NAMES_SAID:
        OLD_NAMES_SAID.add(name)
        say("%s is the old name of kit:%s; it runs in this release and leaves in the next: call kit:%s", arg,
            KIT_ALIASES[name], KIT_ALIASES[name], out=sys.stderr)
    return kit


def read_small(path, cap, nofollow=True):
    """The text of a regular file of at most `cap` bytes (read_capped); ValueError or OSError."""
    return B.read_capped(path, cap, nofollow)[0].decode("utf-8")


def installed_sdlc():
    """(plugins directory, marketplace, registry) of this baton.py when it is an installed copy, or (None, None, why): its
    real plugin root is <plugins>/cache/<marketplace>/vibemaestro-sdlc/<version> and that directory's installed_plugins.json
    lists vibemaestro-sdlc@<marketplace> there."""
    me = B.plugin_real()
    parent = os.path.dirname(me)
    mdir = os.path.dirname(parent)
    cache = os.path.dirname(mdir)
    if os.path.basename(parent) != SDLC or os.path.basename(cache) != "cache":
        return None, None, (", and this baton.py (%s) is not an installed copy under <claude dir>/plugins/cache/, so no other "
                            "plugin's kit is looked up" % me)
    plugins, market = os.path.dirname(cache), os.path.basename(mdir)
    reg = os.path.join(plugins, "installed_plugins.json")
    try:
        data = json.loads(read_small(reg, MAX_REGISTRY, nofollow=False))     # followed, as the launcher reads it
    except (OSError, ValueError, RecursionError) as e:
        return None, None, ", and the plugin registry %s cannot be read (%s)" % (reg, getattr(e, "strerror", None) or e)
    ids = data.get("plugins") if isinstance(data, dict) and data.get("version") == REGISTRY_VERSION else None
    if not isinstance(ids, dict):
        return None, None, ", and the plugin registry %s is not a version-%d registry" % (reg, REGISTRY_VERSION)
    mine = ids.get("%s@%s" % (SDLC, market))
    if not any(isinstance(e, dict) and usable_path(e.get("installPath")) and os.path.realpath(e["installPath"]) == me
               for e in (mine if isinstance(mine, list) else [])):
        return None, None, ", and the plugin registry %s does not list %s@%s at %s" % (reg, SDLC, market, me)
    return plugins, market, ids


def usable_path(p):
    """An absolute path os.path.realpath can take: a str with no NUL that encodes to the file system's bytes."""
    if not isinstance(p, str) or not os.path.isabs(p) or "\0" in p:
        return False
    try:
        os.fsencode(p)
    except (UnicodeError, ValueError):
        return False
    return True


def latest_entry(entries):
    """The install entry with the latest `lastUpdated` (the first one on a tie), as the launcher picks sdlc's; None if none."""
    best = None
    for e in entries if isinstance(entries, list) else []:
        if isinstance(e, dict) and isinstance(e.get("installPath"), str):
            stamp = e.get("lastUpdated") if isinstance(e.get("lastUpdated"), str) else ""
            if best is None or stamp > best[0]:
                best = (stamp, e)
    return best[1] if best else None


def depends_on_sdlc(manifest, market):
    """A `dependencies` item, a string or an object's `name`, that is vibemaestro-sdlc or vibemaestro-sdlc@<market>."""
    deps = manifest.get("dependencies") if isinstance(manifest, dict) else None
    for d in deps if isinstance(deps, list) else []:
        n = d if isinstance(d, str) else d.get("name") if isinstance(d, dict) else None
        if n in (SDLC, "%s@%s" % (SDLC, market)):
            return True
    return False


def dependent_kits(arg, name):
    """([Kit] of the dependent plugins that may run batons/<name>.sh, [why each other plugin that ships it may not], why no
    plugin was looked up or ""). Every plugin of the registry beside this copy is looked at, sorted by id; only one that ships
    the file is read further. Never raises: a plugin that cannot be read is a refusal of its own."""
    plugins, market, ids = installed_sdlc()
    if plugins is None:
        return [], [], ids
    found, refused = [], []
    for pid in sorted(ids):
        p, _at, m = pid.partition("@")
        if p == SDLC or not p or not m:
            continue
        e = latest_entry(ids[pid])
        inst = e.get("installPath") if e else None
        if not usable_path(inst):
            continue
        try:
            real = os.path.realpath(inst)
            batons = os.path.join(real, "batons")
            path = os.path.join(batons, name + ".sh")
            if not os.path.lexists(path):
                continue
            ships = "%s: %s ships batons/%s.sh but " % (arg, pid, name)
            manifest = os.path.join(real, ".claude-plugin", "plugin.json")
            home = os.path.join(plugins, "cache", market, p)
            if m != market:
                refused.append(ships + "comes from marketplace %s, not %s (this %s's)" % (m, market, SDLC))
            elif os.path.dirname(real) != home or not INSTALL_DIR.match(os.path.basename(real)):
                refused.append(ships + "is installed at %s, not under %s/<version>" % (real, home))
            elif os.path.dirname(os.path.realpath(path)) != batons:
                refused.append(ships + "%s leads outside %s" % (path, batons))
            elif os.path.realpath(manifest) != manifest:
                refused.append(ships + "its %s is reached through a symlink" % manifest)
            elif not depends_on_sdlc(json.loads(read_small(manifest, MAX_MANIFEST)), market):
                refused.append(ships + "its plugin.json does not declare a dependency on %s" % SDLC)
            else:
                found.append(Kit(path, batons, real, pid))
        except (OSError, ValueError, RecursionError) as e:
            refused.append("%s: %s ships batons/%s.sh but its manifest cannot be read (%s)"
                           % (arg, pid, name, getattr(e, "strerror", None) or e))
    return found, refused, ""


def place_of(word):
    """The place a script word names: kit, kind, project or user; None for a path. Any other prefix (lib:, Kit:) and a bare
    name are refused: a call always names its place, and no place is searched on the caller's behalf."""
    m = PREFIX_WORD.match(word)
    if m and B.WINDOWS and re.match(r"[A-Za-z]:[\\/]", word):    # a drive letter (C:/…, C:\…): a path, never a place
        m = None
    if m:
        if m.group(1) in PLACES:
            return m.group(1)
        raise B.Stop(USAGE, "%s: %s: is not a place; a baton is kit:<name>, kind:<name>, project:<name> or user:<name>, or a "
                          "path (a file whose name looks like a prefix: ./%s)", word, m.group(1), word)
    if KIT_RE.match(word):
        held = places_holding(word)
        raise B.Stop(USAGE, "%s: a bare name names no place: %s", word, "call " + " or ".join(held) if held else
                                                                     "no place holds it; give a path (./%s) or a place" % word)
    return None


def places_holding(name):
    """[prefix:name] of each place that holds a baton of that name (for the refusal of a bare name)."""
    held = []
    for prefix in PLACES:
        try:
            if prefix == "kit":
                kit_path("kit:" + name, quiet=True)
            elif prefix == "kind":
                B.kind_path("kind:" + name)
            elif not os.path.lexists(Kept(prefix + ":" + name).path):
                continue
            held.append(prefix + ":" + (KIT_ALIASES.get(name, name) if prefix == "kit" else name))
        except B.Stop:
            pass
    return held


GIT_TOP = {}


def git_top(cwd):
    """(top level, common git directory) of the repository the directory is in, both real paths; (None, None) outside git."""
    if cwd not in GIT_TOP:
        try:
            r = subprocess.run(["git", "rev-parse", "--show-toplevel", "--git-common-dir"], cwd=cwd, capture_output=True,
                               text=True, timeout=10)
            out = r.stdout.splitlines() if r.returncode == 0 else []
        except (OSError, subprocess.SubprocessError):
            out = []
        GIT_TOP[cwd] = ((os.path.realpath(out[0]), os.path.realpath(os.path.join(cwd, out[1]))) if len(out) == 2
                        else (None, None))
    return GIT_TOP[cwd]


ROW_CHECKOUT = None    # go --row --checkout <dir>: where a project: baton is read; the approval stays the working directory's


def project_root(start=None):
    """(root, place key, in git) of `project:`: the git top level of `start` (the working directory) unless that is HOME (a
    dotfiles repository); otherwise the nearest directory from there up that holds .vibemaestro/, HOME and / not included. The
    place key names the keep records: of git's common directory, so every worktree of a repository shares its pins. (None,
    None, False) when there is no root."""
    home = os.environ.get("HOME", "")
    home = os.path.realpath(home) if os.path.isabs(home) else None
    cwd = os.path.realpath(start or os.getcwd())
    top, common = git_top(cwd)
    if top and top != home:
        return top, "project-" + sha256(common)[:16], True
    d = cwd
    while d not in ("/", home):
        if os.path.isdir(os.path.join(d, ".vibemaestro")):
            return d, "project-" + sha256(d)[:16], False
        up = os.path.dirname(d)
        if up == d:
            break
        d = up
    return None, None, False


def library_dir():
    """The user library: $XDG_DATA_HOME/vibemaestro/batons (an absolute value only), else ~/.local/share/vibemaestro/batons."""
    x = os.environ.get("XDG_DATA_HOME", "")
    base = x if os.path.isabs(x) else os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "vibemaestro", "batons")


def loose_dir(path):
    """Why a directory of a project's place cannot be trusted (another user owns it, its group or others can write it), or None."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    if not B.WINDOWS and (st.st_uid != os.getuid() or st.st_mode & 0o022):   # Windows has neither; nothing kept runs there
        return "%s is owned by uid %d, mode %o: a project root and its .vibemaestro/batons are yours and writable by you only" \
               % (esc(path), st.st_uid, stat.S_IMODE(st.st_mode))
    return None


class Kept:
    """A project: or user: baton: the file in its place, the place key of its keep records, and (after read) its pin."""

    def __init__(self, word):
        self.prefix, self.name = word.split(":", 1)
        if not KIT_RE.match(self.name) or len(self.name) > KEPT_NAME_MAX:
            raise B.Stop(USAGE, "%s: a kept baton is named by lower-case letters, digits and '-', at most %d characters", word, KEPT_NAME_MAX)
        self.word, self.git = word, False
        if self.prefix == "project":
            self.root, self.key, self.git = project_root(ROW_CHECKOUT)
            if self.root is None:
                raise B.Stop(NOINPUT, "%s: no project root here: not in a git repository (other than HOME), and no .vibemaestro/ "
                                    "from %s up to HOME", word, os.path.realpath(ROW_CHECKOUT or os.getcwd()))
            self.dir = os.path.join(self.root, ".vibemaestro", "batons")
            for p in (self.root, os.path.dirname(self.dir), self.dir):
                why = loose_dir(p)
                if why:
                    raise B.Stop(REFUSED, "%s: %s", word, why)
            want = os.path.join(self.root, ".vibemaestro", "batons")
        else:
            self.root, self.key, self.dir = None, "user", library_dir()
            want = os.path.join(os.path.realpath(os.path.dirname(os.path.dirname(self.dir))), "vibemaestro", "batons")
        if os.path.lexists(self.dir) and os.path.realpath(self.dir) != want:
            raise B.Stop(USAGE, "%s: the place %s leads to %s: a kept baton's place is never reached through a link", word, self.dir,
                       os.path.realpath(self.dir))
        self.path = os.path.join(self.dir, self.name + ".sh")
        self.pinned, self.by, self.newest, self.retired = False, None, None, False
        self.review, self.review_why = None, None

    def read(self):
        """(bytes, mtime) of the file, opened without following a link, at most KEPT_MAX bytes."""
        try:
            data, st = B.read_capped(self.path, KEPT_MAX)
        except OSError as e:
            if os.path.islink(self.path):
                raise B.Stop(USAGE, "%s: %s is a link to %s: a kept baton is never read through a link", self.word, self.path,
                           os.path.realpath(self.path))
            raise B.Stop(NOINPUT, "%s: no such baton in %s (%s)", self.word, self.dir, e.strerror or e)
        except ValueError as e:
            raise B.Stop(NOINPUT, "%s: %s %s: it cannot be called", self.word, self.path, e)
        return data, st.st_mtime

    def pin(self, sha):
        self.sha = sha
        self.pinned, self.by, self.newest, self.retired = pin_state(self.prefix, kept_records(self.key, self.name), sha)
        return self.pinned

    def reviewed(self, data):
        """True when these bytes run without a pin (Q2b): see reviewed_on. Sets review, or review_why for the refusal."""
        self.review, self.review_why = reviewed_on(self, data)
        return self.review is not None

    def label(self):
        if self.review:
            return "reviewed on %s %s" % (esc(self.review[0]), esc(self.review[1]))
        return kept_label(self.by) if self.by else "not kept on this machine"

    def refusal(self):
        """The rc 3 refusal of bytes that are not pinned: their sha, the name's newest keep, and what to do."""
        why = "these bytes were retired" if self.retired else "no keep record pins these bytes on this machine"
        msg = "%s: %s (sha256 %s, %s)" % (esc(self.word), why, self.sha, esc(self.path))
        if self.newest and self.newest.get("sha256") != self.sha:
            msg += "; %s was kept with sha256 %s, %s" % (self.word, self.newest.get("sha256"), kept_label(self.newest)[len("not reviewed, "):])
        if self.review_why:
            msg += "; origin's default branch does not stand in for a pin: %s" % self.review_why
        return msg + (". Read it; keep it only if you have read it and mean these bytes (run a scratch copy, then pack); a change "
                      "you did not expect goes to the owner")


def kept_records(key, name):
    """[(seq, record)] of the keep and retire records of (place key, name), oldest first. A keep record holds `sha256` (and
    place, root, name, params, stops, prev_sha256, kept_by, kept_at, and never_ran for a pod's keep of bytes that declare no
    stop, on a mode-manual stop); a retire record holds `retired` (and kept_by, kept_at).
    Each is <state>/kept/<place key>/<name>/<seq>.json, seq six digits; any other file there is not a record."""
    d = os.path.join(state_dir(), "kept", key, name)
    try:
        names = os.listdir(d)
    except OSError:
        return []
    out = []
    for n in names:
        m = re.match(r"([0-9]{6})\.json\Z", n)
        if not m:
            continue
        try:
            r = json.loads(read_small(os.path.join(d, n), 64 << 10))
        except (OSError, ValueError, RecursionError):
            continue
        if isinstance(r, dict) and (is_keep(r) or is_retire(r)):
            out.append((int(m.group(1)), r))
    return sorted(out, key=lambda x: x[0])


def is_keep(r):
    return isinstance(r.get("sha256"), str) and WORD_RE["sha256"].match(r["sha256"]) is not None and "retired" not in r


def is_retire(r):
    return isinstance(r.get("retired"), str) and WORD_RE["sha256"].match(r["retired"]) is not None


def pin_state(prefix, recs, sha):
    """(pinned, the keep that pins these bytes, the newest keep of the name, retired) for bytes of sha256 `sha`. project: a sha
    is pinned while the newest record naming it is a keep, so the versions of several branches each run. user: one file, no
    branches: the name is pinned only at its newest keep, and not at all once a later retire names that sha (no older keep
    comes back). retired: the newest record naming these bytes is a retire."""
    keeps = [(q, r) for q, r in recs if is_keep(r)]
    newest = keeps[-1] if keeps else None
    naming = [(q, r) for q, r in recs if (is_keep(r) and r["sha256"] == sha) or (is_retire(r) and r["retired"] == sha)]
    retired = bool(naming) and is_retire(naming[-1][1])
    if prefix == "project":
        by = naming[-1][1] if naming and not retired else None
    else:
        by = newest[1] if newest and newest[1]["sha256"] == sha and not any(
            q > newest[0] and is_retire(r) and r["retired"] == sha for q, r in recs) else None
    return by is not None, by, newest[1] if newest else None, retired


def kept_who(rec):
    """Who kept it, shortened: the first 8 characters of the session, then the seat and the intent, each only when it is a valid
    `name` value; `local` when none is. kept_by is an object {session, seat, intent} (each optional) or the word `local`."""
    kb = rec.get("kept_by") if isinstance(rec, dict) else None
    parts = []
    if isinstance(kb, dict):
        for k, cut in (("session", 8), ("seat", 100), ("intent", 100)):
            v = kb.get(k)
            if isinstance(v, str) and WORD_RE["name"].match(v):
                parts.append(v[:cut])
    return esc(" ".join(parts) or "local")


NEVER_RAN = "it never ran: Stops none, held only by a sandbox pod's mode manual, so the coordinator's go is its first run"


def kept_label(rec):
    """`not reviewed, kept by <who> <YYYY-MM-DD>`: the one label of a kept baton, on list, the sign line, go's line and the card;
    `, kept before any run` for a pod's keep of bytes that had not run (true for good, even after a later run)."""
    at = rec.get("kept_at") if isinstance(rec, dict) else None
    day = at[:10] if isinstance(at, str) and re.match(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", at) else "(no date)"
    return "not reviewed, kept by %s %s%s" % (kept_who(rec), day, ", kept before any run" if isinstance(rec, dict) and
                                              rec.get("never_ran") else "")


def drop_userinfo(url):
    """A remote URL without its userinfo (`https://<token>@host/…` or `user@host:path`): a token never reaches the transcript."""
    return re.sub(r"^(?:([A-Za-z][A-Za-z0-9+.-]*://)[^/@]*@|[^/@:]+@(?=[^/:]+:))", lambda m: m.group(1) or "", url)


def git_env():
    """The environment for the git that reads origin: the caller's without its GIT_* variables, so GIT_DIR, GIT_WORK_TREE or
    GIT_CONFIG_* cannot lead the read to another repository."""
    return dict((k, v) for k, v in os.environ.items() if not k.startswith("GIT_"))


def top_of(root):
    """git's top level of `root` read as git_top reads it (the first line, whitespace kept), without GIT_*; None outside git."""
    r = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=root, capture_output=True, text=True, timeout=10, env=git_env())
    out = r.stdout.splitlines() if r.returncode == 0 else []
    return os.path.realpath(out[0]) if out else None


def origin_blobs(root):
    """(url, branch, {name: blob id}, object format, the repository's top) of the project batons on origin's default branch, read
    from the local ref
    refs/remotes/origin/HEAD, which must name a branch of origin (refs/remotes/origin/<branch>, never a local branch); None
    without it or without git."""
    def git(*a):
        r = subprocess.run(["git"] + list(a), cwd=root, capture_output=True, text=True, timeout=10, env=git_env())
        return r.stdout.strip() if r.returncode == 0 else None
    try:
        ref = git("symbolic-ref", "-q", "refs/remotes/origin/HEAD")
        if not ref or not ref.startswith("refs/remotes/origin/"):
            return None
        fmt = git("rev-parse", "--show-object-format") or "sha1"
        top = top_of(root)
        listing = git("ls-tree", "--full-tree", ref, "--", ".vibemaestro/batons/") or ""   # from the top: a second guard
        url = git("remote", "get-url", "origin") or "(no url)"            # the URL git fetches from (insteadOf, the first one)
    except (OSError, subprocess.SubprocessError):
        return None
    blobs = {}
    for ln in listing.splitlines():
        m = re.match(r"100(?:644|755) blob ([0-9a-f]+)\t\.vibemaestro/batons/([a-z0-9][a-z0-9-]*)\.sh\Z", ln)
        if m:
            blobs[m.group(2)] = m.group(1)
    return drop_userinfo(url), ref[len("refs/remotes/origin/"):], blobs, fmt, top


def blob_id(data, fmt):
    h = hashlib.new("sha256" if fmt == "sha256" else "sha1")
    h.update(b"blob %d\0" % len(data) + data)
    return h.hexdigest()


def origin_note(kept, data, blobs=None):
    """`(matches origin <url> <branch>)` when the bytes that run are, as a git blob, the blob at the baton's path on origin's
    default branch; "" otherwise. Shown beside the label, never instead of it, and it never makes a baton callable. kept: a
    Kept, or (prefix, name, root, in git)."""
    prefix, name, root, git = (kept.prefix, kept.name, kept.root, kept.git) if isinstance(kept, Kept) else kept
    if prefix != "project" or not git or isinstance(kept, Kept) and kept.review:     # a reviewed label already names origin
        return ""
    got = blobs if blobs is not None else origin_blobs(root)
    if not got or got[2].get(name) != blob_id(data, got[3]) or got[4] != os.path.realpath(root):
        return ""
    return " (matches origin %s %s)" % (esc(got[0]), esc(got[1]))


# Q2b: the owner's remote list. A project baton whose bytes are the blob on origin's default branch runs without a pin only when
# origin is on it; the list is the owner's, set with `mode trust|untrust` (each change takes the owner's dialog record), and empty until the owner sets it
_REMOTE_HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+(?::[0-9]{1,5})?\Z")
_REMOTE_SEG = re.compile(r"[A-Za-z0-9_~][A-Za-z0-9._~-]*\Z")


def remote_canon(url, strict=False):
    """The canonical form of a network remote, `host/path`: no scheme, userinfo, trailing `/` or `.git`, `git@host:path` as
    host/path, the host lower-cased (`github.com/owner/repo`); None for anything else (a local path, a file:
    URL, a host with no dot or no path, a `.` or `..` segment, a character outside the URL's plain ones). strict: a URL git
    reads, where `host/path` is a relative local path, so only `scheme://` and `host:path` count."""
    if not isinstance(url, str) or not re.match(r"[\x21-\x7e]+\Z", url):
        return None
    u = drop_userinfo(url)
    m = re.match(r"([A-Za-z][A-Za-z0-9+.-]*)://([^/]*)/(.*)\Z", u)
    if m:
        if m.group(1).lower() not in ("https", "http", "ssh", "git", "git+ssh", "ssh+git"):
            return None
        host, path = m.group(2), m.group(3)
    else:
        m = re.match(r"([^/:]+):([^/].*)\Z", u) or (None if strict else re.match(r"([^/:]+)/(.+)\Z", u))
        if not m:
            return None
        host, path = m.group(1), m.group(2)
    path = path.rstrip("/")
    path = (path[:-4] if path.endswith(".git") and not path.endswith("/.git") else path).rstrip("/")
    segs = path.split("/")
    if not _REMOTE_HOST.match(host.lower()) or not path or not all(_REMOTE_SEG.match(x) and x not in (".", "..") for x in segs):
        return None
    return host.lower() + "/" + path


def plain_remote(word):
    """`word` names a network remote with no userinfo (a user or token before `@`), git's own `git@host:path` aside: what a
    trust dialog shows is then the remote written, never a trusted-looking host placed before `@` and another host after it."""
    return remote_canon(word) is not None and (drop_userinfo(word) == word or re.fullmatch(r"git@[^@/:]+:[^@]+", word) is not None)


def remotes_path():
    return os.path.join(state_dir(), "remotes")


# A mode or remote list file counts only with the line `dialog <id>` of the owner's dialog record that set it (cmd_mode,
# cmd_remotes): a copy of baton.py from before the record (an older version left in the plugin cache, a checkout) writes no
# such line, so what it writes, through any wrapper, reads as not chosen. Writing the line by hand is forgery of the state.
PROOF_LINE = re.compile(r"dialog [0-9a-f]{32}\Z")


def proven(lines):
    return any(PROOF_LINE.match(ln.strip()) for ln in lines)


def read_remotes():
    """The owner's remote list, in its file's order: each line that is a canonical remote (any other line is not on it). No
    file, or one without the owner's dialog line (PROOF_LINE), is the empty list."""
    try:
        text = read_small(remotes_path(), 64 << 10)
    except (OSError, ValueError):
        return []
    lines = text.split("\n")
    if not proven(lines):
        return []
    out = []
    for ln in lines:
        if ln and remote_canon(ln) == ln and ln not in out:
            out.append(ln)
    return out


def reviewed_on(kept, data, blobs=None):
    """((url, branch), None) when the bytes that run may run without a pin (Q2b): a project: baton in git whose bytes are, as a
    git blob, the blob at its path on origin's default branch, origin's URL on the owner's remote list; else (None, why), why
    None when there is nothing to say (user:, no git). kept: a Kept, or (prefix, name, root, in git)."""
    prefix, name, root, git = (kept.prefix, kept.name, kept.root, kept.git) if isinstance(kept, Kept) else kept
    if prefix != "project":
        return None, None
    if not git:
        return None, "the project root is not in git"
    got = blobs if blobs is not None else origin_blobs(root)
    if not got:
        return None, "no refs/remotes/origin/HEAD naming a branch of origin"
    if got[4] != os.path.realpath(root):
        return None, "the project root %s is not the top of its repository (%s)" % (esc(root), esc(got[4] or "unknown"))
    if got[2].get(name) != blob_id(data, got[3]):
        return None, "these bytes are not the blob at .vibemaestro/batons/%s.sh on origin %s" % (name, esc(got[1]))
    canon = remote_canon(got[0], strict=True)
    if canon not in read_remotes():
        return None, ("%s is not on the owner's remote list (`mode remotes`; the owner sets it)" % esc(canon) if canon else
                      "%s is not a network remote (a relative or local path, a file: URL, a host with no dot or a URL "
                      "ending in /.git is never on the list)" % esc(got[0]))
    return (got[0], got[1]), None
