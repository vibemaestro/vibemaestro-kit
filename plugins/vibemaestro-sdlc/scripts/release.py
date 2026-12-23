#!/usr/bin/env python3
"""Versions of a plugin marketplace repo: an ordinary PR records a change file, only a release or a hotfix changes a version.

  release.py check [--repo DIR] [--base REF] [--public REPO]
                                                        rc 0 ok, 1 red, 3 the check did not run, 64 usage
  release.py plan  [--repo DIR] [--hotfix | [--fold] --public REPO]
                                                        read-only: what a cut would do here; rc 0, 1 a change file is broken
  release.py cut   [--repo DIR] [--hotfix | [--fold] --public REPO] [--base REF]
                                                        edits the working tree into a release (or a hotfix, or a fold); rc 0,
                                                        1 refused
  release.py notes <plugin> <version> [--repo DIR]      the body of that version's public release on stdout: the lines of its
                                                        CHANGELOG section, then `### Updating` (a paragraph per sibling whose
                                                        floor moved, then how to update); rc 1 no such section

Why: a plugin's version exists only in the public release. The private repo
carries no plugin version: no manifest and no marketplace entry has a `version` key, so Claude Code keys an install by the
commit and every change reaches it. A plugin's RELEASED version is the first `## ` heading of its `CHANGELOG.md` when that
heading is a version X.Y.Z; any other first heading (the private history kept under one heading) or no CHANGELOG means it was never
released. The public export (scripts/export-public.sh) writes that version into each exported manifest. A PR that changes
`plugins/<name>/` adds one change file `.changes/<slug>.md`; a release PR (skill `release`) turns every pending change file into
one CHANGELOG section per plugin; a hotfix PR into the branch `release` adds a patch section; a back-merge PR brings a hotfix from
`release` to main; after a release or a hotfix merges, `release` moves to it, and the repository publishes it its own way (the
public tags are `<plugin>--v<version>`; the private repository has none).

A release and a fold read the public repository's tags with `git ls-remote --tags` (REPO is `owner/name` on GitHub, else a git URL
or a path, `./a/b` for a relative one): a version is published once its tag `<plugin>--v<version>` exists there. The branch
`release` cannot tell it: it moves when a release merges, before anything is published. A plugin's next public section is the
final state since its last published version: the lines of every section cut and not published (they join it and go), then the
pending change files', each once, less what a pending file's `supersedes:` or `cancels:` takes out and less a line already in a
published section; so at most one section is ever cut and not published, the top one.

The base is `--base`, else `origin/$GITHUB_BASE_REF` (the PR's base in CI), else `origin/main`. The change is the merge-base of HEAD
and the base against the working tree (committed, staged, unstaged and untracked), so a local run sees what CI will. The kind of the
change is read from the base and the diff, in this order:

  bootstrap  the history of the base never held `.changes/README.md`: the rule before change files, each plugin with changed files
             has a manifest version above the base's (numbers: 2.10.0 is above 2.9.0); a plugin new on the base passes, one removed
             whole passes. Once `.changes/README.md` reached the base, this kind is gone for good (deleting it later changes nothing).
  hotfix     the base is the branch `release`: each plugin with changed files goes exactly one patch above the base's released
             version (a hotfix adds no plugin and patches only a released one); each change file the PR's commits added is
             `level: patch`, names only raised plugins, and its line is in the raised plugin's `CHANGELOG.md` under `## <version>`;
             each raised plugin is named by one; no change file is left in `.changes/`; the marketplace does not change. (A
             `CONTRACT.md` surface change is red: tests/test-contract.sh.)
  back-merge `origin/release` exists and the commit the PR brings (HEAD, or the second parent of CI's test merge whose first parent
             is the base) is not on the base, with a clean working tree, and is either on `origin/release`, or one merge commit
             of exactly two parents, the `origin/release` tip and a commit on the base (a back-merge that conflicted, resolved
             above the release tip), while that tip is not on the base: every released version equals `origin/release`'s; no
             change file is needed (the hotfix consumed its own). Any other commit above the tip is no back-merge, and check
             prints why (`not a back-merge: …`) before judging it as the kind it is.
  release    a released version here is not the merge-base's (a new first `## X.Y.Z` heading); `--public REPO` names the public
             repository, and its tag list is read (else red):
             - every change file pending on the base tip is consumed and none is left or added in `.changes/`;
             - each plugin they name goes up exactly one step from the base's released version at the highest level naming it (a
               `major` on a 0.x plugin is a minor), or to 0.1.0 when it was never released; no other plugin's version moves;
             - each raised plugin's `CHANGELOG.md` has `## <version>` holding its next public section, the final state above (its
               entries and upgrade notes, no other line, none twice, no line taken out); the base's unpublished sections it joined
               are gone, every other section is as on the base, and no plugin has a section below its top one cut and not
               published; a plugin whose every pending line is taken out keeps its version and its CHANGELOG;
             - the change touches only `CHANGELOG.md` files, the consumed change files and a `CONTRACT.md`'s `Frozen at` line (no
               manifest, no kb page: no version number is written anywhere else);
             - when `origin/release` exists it is an ancestor of HEAD (hotfixes are back-merged first).
  fold       no released version moves, and the change deletes a pending change file of the merge-base that names a plugin still
             here whose `CHANGELOG.md` changed (`cut --fold`: the top version is cut but not published, so the pending files join
             it instead of raising it):
             - `--public REPO` names the public repository, and its tag `<plugin>--v<version>` of each folded version does not
               exist; with no `--public`, or a tag list that cannot be read, the fold is red (a fold whose publication was not
               read must not pass);
             - every change file pending on the base tip is consumed and none is left or added in `.changes/`;
             - each plugin they name keeps the base's released version; its section holds its next public section, the final
               state above (the base's lower unpublished sections join it and go), none of its lines twice; and the version is
               at least one step from the heading below it on the base at the highest level of the section's lines (0.1.0 with
               none; a section that joined lower ones stands further above);
             - a line the section keeps of the base's unpublished sections may be reworded, since it is not published: those
               lines and notes, the consumed lines left out, are paired by position, both counts stay, and an entry keeps its
               `- <level>:`; a published section, and every section below the top one but those it joins, stays frozen;
             - no CHANGELOG of a plugin no consumed file names changes; the rest of the release scope and ancestry as a release.
  ordinary   otherwise:
             - no released version differs from the merge-base's (only a release moves one), except on a base whose manifests still
               carry a `version` (the PR that retires them resets the CHANGELOGs too);
             - the marketplace changes only in `description` texts and in entries appended after the merge-base's, with no
               duplicate name (a removed, reordered or redirected entry, or another key such as `metadata`, ships something else);
             - each plugin with changed files is named by a change file this change ADDS;
             - each added change file is a regular file `.changes/<a-z0-9 . _ ->.md` (not README.md, no subdirectory, no symlink),
               with the frontmatter `plugins:` (marketplace names, comma-separated; `plugins/<name>/` names when there is no
               marketplace) and `level: patch|minor|major`, and a body of one line, its name without the date no other change
               file's of the merge-base's history or the working tree; each name its `supersedes:` or `cancels:`
               gives is a change file pending or consumed here, never itself, that names a plugin it names too and does not
               lead back to it (directly or through others), a consumed one's line and upgrade note still in a section of those
               plugins' CHANGELOG as written; a `cancels:` never names a file with marks of its own;
             - no change file of the merge-base is edited or deleted (only a release consumes them); `.changes/README.md` is not
               deleted or replaced by a symlink (editing its text is fine);
             - a plugin removed whole is the one exception: a marketplace entry of the merge-base may go when `plugins/<name>/`
               holds no file and its source is `./plugins/<name>`; then each pending change file naming a removed plugin
               must go: deleted when it names only removed plugins, else edited so that `plugins:` loses exactly the removed
               names, the level stays and the body names no removed plugin (its name or the part after its first `-`, as a
               word, in any case); the removed plugin needs no change file;
             - nothing under `plugins/` is a symlink or a submodule (their content would change without a path under `plugins/`).
In every kind but bootstrap, a `version` key in a manifest here or anywhere in `.claude-plugin/marketplace.json` is red: the
private repo carries none (Claude Code then takes the commit as the version). In every kind but bootstrap, a released
`## X.Y.Z` section of the merge-base (one above any private-history heading) whose `Released together:` line changes (a second
copy of it too), or that held one and is no longer a section here as git reads the file (split on LF), is red: the export reads
a plugin's dependency floor from its released section, so the floor of a version that does not move would move.

A change file may add one optional frontmatter line `upgrade: <one line>`: what an existing user must do or will notice on update.
A cut writes those lines, in the change files' order, under `### Upgrade notes` after the version's `- <level>: <line>` lines;
the release and hotfix kinds of `check` require them there. An ordinary change may edit a pending change file of the base only to
add, change or remove that line (plugins, level, line and marks stay as on the base).
It may also name earlier change files, comma-separated, by their name without `.md` and without a leading date (`kit-x` names the
one change file that is `kit-x.md` or `<YYYY-MM-DD>-kit-x.md`, pending or consumed; two such files are red, a full dated name
still works; a dated name repeats an intent's file name): `supersedes: <name>, …` (this change replaces
the behaviour they describe: their line and upgrade note go from the next public section, this file's line stays and says the
final behaviour) and `cancels: <name>, …` (this change undoes them: their line and note go, and this file's own go too unless
something it cancels was published, since then a user loses it). Each takes effect in the plugins the naming file names; a named
change already published stays where it is. A cut finds a consumed file's line by the text it last had, so a line a fold reworded
cannot be named (the cut and the check refuse, naming it). So that a mark keeps naming one file, a change file added in an
ordinary PR or a hotfix shares its name without the date with no other change file, pending or consumed.

`plan` reads the change files in the working tree and prints, per plugin, `old -> new (level)` (`unreleased -> 0.1.0` for a
plugin never released), each unpublished section that joins the new one and each line taken out with why, and each `CONTRACT.md` whose surface differs from `origin/release`'s (the base's when there is no
`release`) or whose plugin is released for the first time. When the marketplace has two or more plugins released once the cut is
written, it also prints `released together: <name> <version>, …` (every marketplace entry released then, in marketplace order,
raised or not) and, per raised plugin that depends on such a sibling, `needs <sibling> >=<its version>` (was: the floor of the
plugin's current released section). `cut` does it: it writes the CHANGELOG sections, each beginning, in that case, with the line
`Released together: <name> <version>, …`, removes the change files and sets `Frozen at`; it writes no manifest and no kb page.
That line is the plugin's dependency floor: the export writes `>=` the sibling's version on it into the public manifest (0.1.0
with no line), and `notes` tells the user to update a sibling whose floor moved. It refuses a dirty working tree, a detached HEAD, the branch
`release` or the base's own branch, a HEAD that does not descend from the base (`origin/main`, or `origin/release` with --hotfix),
a release whose HEAD lacks `origin/release`, nothing pending, and with --hotfix a level other than patch, a surface change, a
plugin never released, or a base whose manifests still carry a `version` (a `release` cut before the reset: release from main).
`plan` and `cut` of a release take `--public REPO` (a hotfix takes none): a cut writes each raised plugin's next public section
(the final state) and takes out the unpublished sections it joins. `cut --fold --public REPO` (and `plan --fold`) writes each
named plugin's next public section in place of its top `## X.Y.Z` section, which keeps its version and its `Released together:`
line, removes the change files and sets `Frozen at` to that version where the surface moved. Both refuse a tag list that cannot be read, one that holds no tag of any plugin here or none of a
plugin with versions below its top (another repository), a mark that matches two change files, a named line or note not found
as written, pending files whose marks
make a ring, a plugin the cut does not name with a section cut and not published below its top, a plugin left with upgrade notes
and no line, and a cut where every line is taken out (a plugin whose own lines all go is neither raised nor folded); a fold also refuses a folded version whose public tag exists, a plugin never released, and a fold
whose highest level asks another version than the section carries (a minor into a patch section): a plain cut raises the version
instead, joining the unpublished section.

A manifest is `plugins/<name>/.claude-plugin/plugin.json`; a symlink or a non-JSON file is red for a plugin the change touches. A
version is X.Y.Z (digits, no leading zero, no suffix). In the bootstrap kind the manifest `version` still decides, as it did. When the base does not resolve, or shares no history with HEAD (a
shallow clone), the check cannot run: rc 3 locally, red when GITHUB_ACTIONS is set (a check that did not run must not pass a PR).
Standard library only, Python 3.8+.
"""
import json
import os
import re
import subprocess
import sys
sys.dont_write_bytecode = True      # no __pycache__ in the plugin's directory (it may be the installed copy in the cache)
sys.path.append(os.path.dirname(os.path.realpath(__file__)))      # under -I or loaded by path, its parts still import
from release_parts import Handle  # noqa: E402                      (appended last: nothing in scripts/ shadows the standard library)
R = Handle(globals())               # this copy's own names: one that stays here is read as `R.<name>` by the code in release_parts

from release_parts.domain.constants import (  # noqa: E402,F401
    BASE_DEFAULT, MANIFEST, MARKETPLACE, CHANGES, RELEASE, RELEASE_REF, CHANGELOG, CONTRACT, SURFACE, FROZEN, LEVELS,
    UPGRADE_HEADING, VERSION, CHANGE_NAME, PLAIN_NAME, FIRST_RELEASE, PUBLIC_TAG, OWNER_NAME, ENTRY_LINE, TOGETHER, MARKS,
    DATE_PREFIX, Bad, SAFE_NAME)
from release_parts.app.vcs import (  # noqa: E402,F401
    git, changed, show, ever_had, holds_file, special_under_plugins, default_ref, resolve, is_ancestor, plugin_names_at,
    back_merge_tip, worktree_clean, above_release, pending_on, change_files_here, text_at, text_here)
from release_parts.domain.versions import (  # noqa: E402,F401
    vtuple, plugins_touched, released_of, carries_version, full_ref, branch_of, bump, previous_of, fold_version,
    released_versions)
from release_parts.app.manifests import (  # noqa: E402,F401
    read_manifest, rev_version, manifest_here, released_here, released_at, base_carries_versions, release_ref,
    last_release_commit, check_no_versions, plugin_dirs, removed_plugins, change_names, plugin_names, any_version_moved,
    changelog_section, market_names, together_after, together_frozen, sibling_deps)
from release_parts.domain.marketplace import (  # noqa: E402,F401
    marketplace_entries, _no_description, marketplace_drift, version_keys, json_or_none)
from release_parts.domain.changes import (  # noqa: E402,F401
    names_removed, undated, read_change, upgrade_of, change_head, marks_of, read_change_full, mark_ring, marks_or_none,
    pending_changes)
from release_parts.app.changes import (  # noqa: E402,F401
    pending_left, upgrade_edit, judge_pending, change_text, _EVER, changes_ever, mark_target, judge_unique, resolved_marks,
    judge_marks, final_state, locate)
from release_parts.app.ordinary import judge_bootstrap, judge_ordinary  # noqa: E402,F401
from release_parts.app.kinds import kind_of, folded  # noqa: E402,F401
from release_parts.domain.changelog import (  # noqa: E402,F401
    section_of, without_sections, entries_of, public_url, unpublished, notes_of, changelog_after, entry, note, upgrade_part,
    together_in, together_lines, same_but, reworded)
from release_parts.app.tags import public_tags, foreign_tags, read_tags  # noqa: E402,F401
from release_parts.app.judge import release_scope, judge_final, below_published, judge_release  # noqa: E402,F401


def lines_apart(a, b):
    """How many lines two line lists differ in: each changed, added or removed run counts its longer side."""
    import difflib
    return sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
               if op != "equal")


from release_parts.app.judge import judge_fold, shipped, added_in_commits, judge_hotfix, judge_back_merge  # noqa: E402,F401
from release_parts.app.vcs import main_commits  # noqa: E402,F401
from release_parts.app.check_cmd import check, not_run  # noqa: E402,F401
from release_parts.app.cut import (  # noqa: E402,F401
    Refused, compute, fold_plan, show_together, show_plan, NEEDS_PUBLIC, do_plan, together_of, do_cut)
from release_parts.domain.changelog import surface_of  # noqa: E402,F401
from release_parts.domain.versions import base_for  # noqa: E402,F401
from release_parts.app.notes import UPDATING, NEEDS, release_notes  # noqa: E402,F401


def do_notes(argv):
    repo, rest = ".", list(argv)
    if len(rest) == 4 and rest[2] == "--repo":
        repo, rest = rest[3], rest[:2]
    if len(rest) != 2 or not PLAIN_NAME.fullmatch(rest[0]) or not VERSION.fullmatch(rest[1]):
        sys.stderr.write(__doc__)
        return 64
    body = release_notes(repo, rest[0], rest[1])
    if body is None:
        print("red: plugins/%s/%s has no `## %s` section" % (rest[0], CHANGELOG, rest[1]), file=sys.stderr)
        return 1
    sys.stdout.write(body)
    return 0


def main(argv):
    sys.stdout.reconfigure(errors="backslashreplace")       # a plugin directory whose name is not UTF-8 is still named, not a crash
    if argv[:1] == ["notes"]:
        return do_notes(argv[1:])
    if not argv or argv[0] not in ("check", "plan", "cut"):
        sys.stderr.write(__doc__)
        return 64
    cmd, repo, base, hotfix, fold, public, rest = argv[0], ".", "", False, False, "", argv[1:]
    while rest:
        if rest[0] in ("--repo", "--base", "--public") and len(rest) >= 2 and not (cmd == "plan" and rest[0] == "--base"):
            if rest[0] == "--repo":
                repo = rest[1]
            elif rest[0] == "--base":
                base = rest[1]
            else:
                public = rest[1]
            rest = rest[2:]
        elif rest[0] == "--hotfix" and cmd != "check":
            hotfix, rest = True, rest[1:]
        elif rest[0] == "--fold" and cmd != "check":
            fold, rest = True, rest[1:]
        else:
            sys.stderr.write(__doc__)
            return 64
    # a release or a fold reads the public tags, so it names where they are; a hotfix reads none, so --public there is refused
    if public.startswith("-") or (cmd != "check" and (hotfix and (fold or public) or fold and not public)):
        sys.stderr.write(__doc__)
        return 64
    try:
        if cmd == "plan":
            return do_plan(repo, hotfix, base, public, fold)
        if cmd == "cut":
            return do_cut(repo, hotfix, base, public, fold)
        return check(repo, base, public)
    except Bad as e:
        print("red: %s" % e)
        return 1


# The definitions that left this file live in release_parts/ (domain/: values and decisions, no handle, no input or output;
# app/: the rest), imported above under the names they had here. The load hands this file's handle to the app module that
# reads a name kept here through it.
from release_parts.app import judge as _judge  # noqa: E402
_judge.R = R


if __name__ == "__main__":
    for _s in filter(None, (sys.stdout, sys.stderr)):   # Windows writes a pipe in the system code page, which lacks Vietnamese and the arrows
        _s.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main(sys.argv[1:]))
