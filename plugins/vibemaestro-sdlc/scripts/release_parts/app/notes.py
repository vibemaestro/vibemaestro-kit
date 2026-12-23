"""The command notes: a version's public release text."""

from release_parts.domain.constants import CHANGELOG, FIRST_RELEASE, MARKETPLACE, PLAIN_NAME
from release_parts.domain.versions import previous_of
from release_parts.domain.marketplace import json_or_none
from release_parts.domain.changelog import section_of, together_in
from release_parts.app.vcs import text_here
from release_parts.app.manifests import changelog_section, sibling_deps

UPDATING = ("In Claude Code, run `/plugin`, open Marketplaces and update `{market}` there (or turn on its auto-update), then run `/reload-plugins`. "
            "From a shell: `claude plugin marketplace update {market}`, then `claude plugin update {plugin}@{market}`, then open a new session.")
NEEDS = ("This version needs {sibling} {version} or later. Update {sibling} too, before this plugin or with it: `claude plugin update {sibling}@{market}`. "
         "Updated alone, this plugin fails to load, and `/plugin` names the version it requires.")


def release_notes(repo, name, version):
    """The body of the public release of plugin `name` at `version`: its CHANGELOG section (the heading is the release's title)
    and the Updating paragraph with the marketplace's own name, after one paragraph per sibling dependency whose floor (its
    version on the section's `Released together:` line) differs from the previous release's (0.1.0 when that section has no line;
    a first release has no such paragraph); None when the CHANGELOG has no such section."""
    section = changelog_section(repo, name, version)
    if section is None:
        return None
    while section and not section[0].strip():
        section = section[1:]
    while section and not section[-1].strip():
        section = section[:-1]
    data = json_or_none(text_here(repo, MARKETPLACE) or "")
    market = data.get("name") if isinstance(data, dict) else None
    market = market if isinstance(market, str) and PLAIN_NAME.fullmatch(market) else "<marketplace>"
    needs, now = [], together_in(section)
    text = text_here(repo, "plugins/%s/%s" % (name, CHANGELOG))
    prev = previous_of(text, version) if now else None
    if prev:                                            # a first release updates nothing: no floor paragraph
        before = together_in(section_of(text, prev))
        for s in sibling_deps(repo, name, now):
            if s in now and now[s] != before.get(s, FIRST_RELEASE):
                needs += [NEEDS.format(sibling=s, version=now[s], market=market), ""]
    return "\n".join(section + ["", "### Updating", ""] + needs + [UPDATING.format(market=market, plugin=name)]) + "\n"
