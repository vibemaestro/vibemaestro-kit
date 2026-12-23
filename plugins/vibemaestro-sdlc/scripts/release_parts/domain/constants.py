"""The fixed names of the release check: paths, the branch, the forms of a version, a tag, a change file."""
import re

BASE_DEFAULT = "origin/main"
MANIFEST = ".claude-plugin/plugin.json"
MARKETPLACE = ".claude-plugin/marketplace.json"
CHANGES = ".changes"
RELEASE = "release"
RELEASE_REF = "origin/" + RELEASE
CHANGELOG = "CHANGELOG.md"
CONTRACT = "CONTRACT.md"
SURFACE = ("<!-- surface:begin -->", "<!-- surface:end -->")
FROZEN = re.compile(r"^Frozen at: .*$", re.M)
LEVELS = ("patch", "minor", "major")
UPGRADE_HEADING = "### Upgrade notes"     # in a version's section, after its lines: the change files' upgrade lines
VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", re.ASCII)
CHANGE_NAME = re.compile(r"[a-z0-9][a-z0-9._-]*\.md", re.ASCII)
PLAIN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+)*", re.ASCII)   # a plugin or marketplace name: no path, no `..`
FIRST_RELEASE = "0.1.0"
PUBLIC_TAG = "%s--v%s"                   # a published version's tag in the public repository: <plugin>--v<version>
OWNER_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", re.ASCII)
ENTRY_LINE = re.compile(r"- (patch|minor|major): ", re.ASCII)
TOGETHER = "Released together: "         # a cut section's first line: every plugin of the marketplace released with it, at its version
MARKS = ("supersedes", "cancels")         # a change file's optional lines: the earlier change files it replaces or undoes
DATE_PREFIX = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}-", re.ASCII)   # a change file named after its intent starts with its date


class Bad(Exception):
    pass


SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*", re.ASCII)
