"""The public repository's tags: read them, and refuse a list that belongs to another repository."""
import os
import subprocess

from release_parts.domain.constants import Bad, CHANGELOG
from release_parts.domain.versions import released_versions
from release_parts.domain.changelog import public_url
from release_parts.app.vcs import text_here
from release_parts.app.manifests import plugin_dirs


def public_tags(public):
    """The tag names the public repository holds (one `git ls-remote --tags`). Bad when they cannot be read: an unread list
    never says a version is unpublished."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    try:
        p = subprocess.run(["git", "ls-remote", "--tags", public_url(public)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           env=env, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Bad("the tags of %s cannot be read (%s): a release or a fold needs them to know a version is not published" % (public, e))
    if p.returncode != 0:
        why = (p.stderr.decode("utf-8", "replace").strip().splitlines() or [""])[-1][:200]
        raise Bad("the tags of %s cannot be read (git ls-remote rc %d%s): a release or a fold needs them to know a version is not published"
                  % (public, p.returncode, ": " + why if why else ""))
    tags = set()
    for line in p.stdout.decode("utf-8", "replace").splitlines():
        ref = line.split("\t", 1)[1] if "\t" in line else ""
        if ref.startswith("refs/tags/"):
            tags.add(ref[len("refs/tags/"):].rsplit("^{}", 1)[0])
    return tags


def foreign_tags(repo, tags):
    """The reason a tag list reads as another repository's: no plugin here with a released version has a tag in it (one that
    was never published reads the same: publish its top version first); None when some plugin has one."""
    names = sorted(n for n in plugin_dirs(repo) if released_versions(text_here(repo, "plugins/%s/%s" % (n, CHANGELOG))))
    if names and not any(t.startswith(n + "--v") for t in tags for n in names):
        return ("the public repository holds no tag of any plugin here (%s): is --public the repository they are published to? "
                "(when none was ever published, publish the top version first)" % ", ".join(names))
    return None


def read_tags(public, kind, bad, repo="."):
    """The public repository's tag names, or None with the reason in `bad`: a release or a fold whose publication was not read
    must not pass."""
    if not public:
        bad.append("a %s needs --public <repo>: whether each version is published decides what it ships, and a %s whose "
                   "publication was not read must not pass" % (kind, kind))
        return None
    try:
        tags = public_tags(public)
    except Bad as e:
        bad.append(str(e))
        return None
    why = foreign_tags(repo, tags)
    if why:
        bad.append(why)
        return None
    return tags
