"""The plugins here and at a rev: their manifests, released versions, marketplace names and siblings."""
import json
import os
import re

from release_parts.domain.constants import Bad, CHANGELOG, MANIFEST, MARKETPLACE, RELEASE_REF, SAFE_NAME
from release_parts.domain.versions import carries_version, released_of
from release_parts.domain.marketplace import json_or_none, marketplace_entries, version_keys
from release_parts.domain.changelog import section_of, together_lines
from release_parts.app.vcs import git, holds_file, plugin_names_at, resolve, show, text_at, text_here


def read_manifest(repo, name):
    """(exists, version) of the working-tree manifest; red on a symlink, a broken file or a missing version."""
    path = os.path.join(repo, "plugins", name, *MANIFEST.split("/"))
    if os.path.islink(path):
        raise Bad("plugins/%s/%s is a symlink: its version is whatever it points at" % (name, MANIFEST))
    if not os.path.isfile(path):
        return False, None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise Bad("plugins/%s/%s cannot be read as JSON: %s" % (name, MANIFEST, e))
    if not isinstance(data, dict) or "version" not in data:
        raise Bad("plugins/%s/%s has no version" % (name, MANIFEST))
    return True, data["version"]


def rev_version(repo, rev, name):
    out = show(repo, rev, "plugins/%s/%s" % (name, MANIFEST))
    if out is None:
        return None
    try:
        data = json.loads(out.decode("utf-8", "replace"))
    except ValueError:
        raise Bad("plugins/%s/%s on %s is not JSON" % (name, MANIFEST, rev[:12]))
    return data.get("version") if isinstance(data, dict) else None


def manifest_here(repo, name):
    """(exists, data) of the working-tree manifest; red on a symlink or a broken file. No version is asked of it."""
    path = os.path.join(repo, "plugins", name, *MANIFEST.split("/"))
    if os.path.islink(path):
        raise Bad("plugins/%s/%s is a symlink: what it says is whatever it points at" % (name, MANIFEST))
    if not os.path.isfile(path):
        return False, None
    try:
        with open(path, encoding="utf-8") as f:
            return True, json.load(f)
    except (OSError, ValueError) as e:
        raise Bad("plugins/%s/%s cannot be read as JSON: %s" % (name, MANIFEST, e))


def released_here(repo, name):
    path = os.path.join(repo, "plugins", name, CHANGELOG)
    if os.path.islink(path):
        raise Bad("plugins/%s/%s is a symlink: its released version is whatever it points at" % (name, CHANGELOG))
    return released_of(text_here(repo, "plugins/%s/%s" % (name, CHANGELOG)))


def released_at(repo, rev, name):
    return released_of(text_at(repo, rev, "plugins/%s/%s" % (name, CHANGELOG)))


def base_carries_versions(repo, rev):
    """The plugins whose manifest at `rev` has a `version` key (a base from before the version reset)."""
    out = []
    for name in plugin_names_at(repo, rev):
        if carries_version(json_or_none(show(repo, rev, "plugins/%s/%s" % (name, MANIFEST)) or b"null")):
            out.append(name)
    return out


def release_ref(repo):
    """origin/release, unless its manifests still carry a version: a `release` cut before the version reset (the first public
    release not promoted yet) records no released version to compare with; last_release_commit stands in for it."""
    rel = resolve(repo, RELEASE_REF)
    return rel if rel and not base_carries_versions(repo, rel) else None


def last_release_commit(repo, rev, name):
    """The commit on `rev` that wrote the plugin's released version (its `## X.Y.Z` heading, the oldest commit whose diff of the
    CHANGELOG touches that line), or None when the plugin is unreleased there."""
    v = released_at(repo, rev, name)
    if not v:
        return None
    rc, out = git(repo, "log", "--format=%H", "-G", "^## %s$" % re.escape(v), rev, "--", "plugins/%s/%s" % (name, CHANGELOG))
    found = out.decode().split() if rc == 0 else []
    return found[-1] if found else None


def check_no_versions(repo, bad):
    """The private repo carries no version: a `version` key in a manifest here, or anywhere in the marketplace, is red."""
    for name in sorted(plugin_dirs(repo)):
        try:
            exists, data = manifest_here(repo, name)
        except Bad as e:
            bad.append(str(e))
            continue
        keys = version_keys(data) if exists else []
        if keys:
            bad.append("plugins/%s/%s carries a version at %s (%s): the private repo carries none, not even a dependency range "
                       "(a range against a commit-keyed version fails to load); the public export writes them"
                       % (name, MANIFEST, keys[0][0], keys[0][1]))
    path = os.path.join(repo, MARKETPLACE)
    if os.path.isfile(path):
        keys = version_keys(json_or_none(open(path, "rb").read()))
        if keys:
            bad.append("%s carries a version key (%s): the private repo carries none" % (MARKETPLACE, keys[0][0]))


def plugin_dirs(repo):
    d = os.path.join(repo, "plugins")
    return set(n for n in os.listdir(d) if os.path.isfile(os.path.join(d, n, *MANIFEST.split("/")))) if os.path.isdir(d) else set()


def removed_plugins(repo, mb):
    """The plugins removed whole: entries of the merge-base's marketplace that are gone here, whose source is `./plugins/<name>`
    (a source elsewhere, or a directory of another name, is never a removal) and whose plugins/<name>/ holds no file."""
    raw = show(repo, mb, MARKETPLACE)
    old = marketplace_entries(json_or_none(raw)) if raw is not None else {}
    path = os.path.join(repo, MARKETPLACE)
    now = marketplace_entries(json_or_none(open(path, "rb").read())) if os.path.isfile(path) else {}
    out = set()
    for n, src in old.items():
        src = json.loads(src)
        if n in now or not SAFE_NAME.fullmatch(n) or ".." in n:
            continue
        if not isinstance(src, str) or os.path.normpath(src).replace(os.sep, "/") != "plugins/" + n:
            continue
        if not holds_file(repo, "plugins/" + n):
            out.add(n)
    return out


def change_names(repo):
    """The names a change file may give: the marketplace's entries, or `plugins/<name>/` with a manifest when there is none."""
    path = os.path.join(repo, MARKETPLACE)
    if os.path.isfile(path):
        return set(marketplace_entries(json_or_none(open(path, "rb").read())))
    return plugin_dirs(repo)


def plugin_names(repo, rev):
    """The plugin directories with a manifest in the working tree and at `rev`."""
    return sorted(set(plugin_names_at(repo, rev)) | plugin_dirs(repo))


def any_version_moved(repo, rev):
    """Whether a plugin of the merge-base records a released version here that the merge-base does not (a new first `## X.Y.Z`): a
    release. Losing one (the reset, or a broken CHANGELOG), or a plugin new here, is not a release; the ordinary kind judges it."""
    for name in plugin_names_at(repo, rev):
        try:
            now = released_here(repo, name)
        except Bad:
            continue
        if now is not None and now != released_at(repo, rev, name):
            return True
    return False


def changelog_section(repo, name, version):
    """The lines under `## <version>` in plugins/<name>/CHANGELOG.md, or None when that heading is not there."""
    path = os.path.join(repo, "plugins", name, CHANGELOG)
    if os.path.islink(path) or not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8", errors="replace") as f:
        return section_of(f.read(), version)


def market_names(repo):
    """The marketplace's entry names, in its order ([] when there is none)."""
    return list(marketplace_entries(json_or_none(text_here(repo, MARKETPLACE) or "")))


def together_after(repo, plan):
    """[(name, version)] of every marketplace entry released once a cut of `plan` is written, in marketplace order: the plugins
    its `Released together:` line names; [] when fewer than two (a plugin alone is released with nothing)."""
    out = []
    for n in market_names(repo):
        v = plan[n][1] if n in plan else released_here(repo, n)
        if v:
            out.append((n, v))
    return out if len(out) >= 2 else []


def together_frozen(repo, mb, bad, joined=()):
    """A released `## X.Y.Z` section of the merge-base keeps its `Released together:` line as it was, wherever the section sits
    here (a heading put above it hides nothing), and a section that held one is still here while the CHANGELOG is (a lone CR
    cannot hide it): the export reads a plugin's dependency floor from its released section, so an edit there would move the
    floor of a version that does not move. A section never published that this release or fold joined (`joined`, (plugin,
    version) pairs) may go."""
    for name in sorted(plugin_dirs(repo)):
        rel = "plugins/%s/%s" % (name, CHANGELOG)
        path = os.path.join(repo, rel)
        raw = None if os.path.islink(path) or not os.path.isfile(path) else open(path, "rb").read().decode("utf-8", "replace")
        if raw is None:
            continue                                    # no CHANGELOG file here: the released-version rule names that
        was, now = together_lines(text_at(repo, mb, rel), True), together_lines(raw, False)   # raw: a lone CR is no line break
        for v in sorted(was):
            if (name, v) in joined:
                continue                                # cut, never published: this release or fold joined it into its section
            if was[v] and v not in now:
                bad.append("%s `## %s`: the section that holds its `Released together:` line is gone (as git and the export "
                           "read it, split on LF); a released section stays" % (rel, v))
            elif v in now and was[v] != now[v]:
                bad.append("%s `## %s`: its `Released together:` line changed (%s -> %s); a section on the merge-base keeps it, "
                           "since the export reads the plugin's dependency floor from it"
                           % (rel, v, " | ".join(was[v]) or "none", " | ".join(now[v]) or "none"))


def sibling_deps(repo, name, floors=None):
    """The marketplace siblings plugin `name`'s manifest depends on, as the export ranges them (a bare name, or an object with no
    `version` and no `marketplace`), in its order; with `floors` (sibling: version) also the form the export writes, `>=` that
    floor; [] when the manifest cannot be read."""
    try:
        data = manifest_here(repo, name)[1]
    except Bad:
        return []
    deps = data.get("dependencies") if isinstance(data, dict) else None
    names, out = market_names(repo), []
    for d in deps if isinstance(deps, list) else []:
        n = d if isinstance(d, str) else d.get("name") if isinstance(d, dict) and "marketplace" not in d else None
        if isinstance(d, dict) and "version" in d and not (isinstance(n, str) and n in (floors or {}) and d["version"] == ">=" + floors[n]):
            continue
        if isinstance(n, str) and n in names and n != name and n not in out:
            out.append(n)
    return out
