"""Versions and refs: X.Y.Z read and raised, a released version from a CHANGELOG, a ref's full name."""

from release_parts.domain.constants import BASE_DEFAULT, Bad, FIRST_RELEASE, LEVELS, RELEASE_REF, VERSION


def vtuple(v):
    if not isinstance(v, str) or not VERSION.fullmatch(v):
        raise Bad("not a version X.Y.Z: %r" % (v,))
    return tuple(int(x) for x in v.split("."))


def plugins_touched(paths):
    return sorted(set(p.split("/")[1] for p in paths if len(p.split("/")) >= 3 and p.startswith("plugins/") and p.split("/")[1]))


def released_of(text):
    """The released version a CHANGELOG text records: its first `## ` heading when that is X.Y.Z, else None."""
    for line in (text or "").split("\n"):
        if line.startswith("## "):
            v = line[3:].strip()
            return v if VERSION.fullmatch(v) else None
    return None


def carries_version(data):
    return isinstance(data, dict) and "version" in data


def full_ref(ref):
    """`origin/<x>` as the full remote-tracking ref: a pushed tag named `origin/<x>` (refs/tags/origin/<x>) must not stand in
    for the branch, and git resolves the short name to the tag first."""
    return "refs/remotes/" + ref if ref.startswith("origin/") else ref


def branch_of(ref):
    """The branch a base ref names: `origin/release`, `refs/remotes/origin/release` and `release` are all `release`."""
    for prefix in ("refs/remotes/", "refs/heads/"):
        if ref.startswith(prefix):
            ref = ref[len(prefix):]
    return ref[len("origin/"):] if ref.startswith("origin/") else ref


def bump(v, level):
    """One step of `v` at `level`; a major on a 0.x version is a minor (SemVer lets 0.x break in a minor)."""
    x, y, z = vtuple(v)
    if level == "major" and x > 0:
        return "%d.0.0" % (x + 1)
    if level in ("major", "minor"):
        return "%d.%d.0" % (x, y + 1)
    return "%d.%d.%d" % (x, y, z + 1)


def previous_of(text, version):
    """The `## X.Y.Z` heading right after `## <version>` in a CHANGELOG text: the release before it, or None (the first)."""
    lines = (text or "").split("\n")
    for line in lines[lines.index("## " + version) + 1:]:
        if line.startswith("## "):
            v = line[3:].strip()
            return v if VERSION.fullmatch(v) else None
    return None


def fold_version(text, version, levels):
    """The version a section of `text` must carry once it holds lines at `levels`: one step from the release before it at the
    highest level, or 0.1.0 when it is the first."""
    prev = previous_of(text, version)
    return bump(prev, max(levels, key=LEVELS.index)) if prev else FIRST_RELEASE


def released_versions(text):
    """The `## X.Y.Z` headings of a CHANGELOG text from the top down, above its first other `## ` heading (a private history)."""
    out = []
    for line in (text or "").split("\n"):
        if line.startswith("## "):
            v = line[3:].strip()
            if not VERSION.fullmatch(v):
                break
            out.append(v)
    return out


def base_for(hotfix, given):
    return given or (RELEASE_REF if hotfix else BASE_DEFAULT)
