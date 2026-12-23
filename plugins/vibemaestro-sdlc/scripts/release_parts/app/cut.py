"""The commands plan and cut: what a release, a fold or a hotfix writes, printed or written."""
import os

from release_parts.domain.constants import (
    Bad, CHANGELOG, CHANGES, CHANGE_NAME, CONTRACT, ENTRY_LINE, FIRST_RELEASE, FROZEN, LEVELS, PUBLIC_TAG, RELEASE,
    RELEASE_REF, TOGETHER)
from release_parts.domain.versions import base_for, branch_of, bump, fold_version, vtuple
from release_parts.domain.changes import marks_or_none, pending_changes, read_change_full
from release_parts.domain.changelog import changelog_after, entry, note, section_of, surface_of, together_in, unpublished
from release_parts.app.vcs import (
    change_files_here, default_ref, git, is_ancestor, main_commits, resolve, text_at, text_here, worktree_clean)
from release_parts.app.manifests import (
    base_carries_versions, change_names, changelog_section, last_release_commit, manifest_here, plugin_dirs, release_ref,
    released_here, sibling_deps, together_after)
from release_parts.app.changes import final_state
from release_parts.app.tags import foreign_tags, public_tags


class Refused(Exception):
    pass


def compute(repo, hotfix, base, tags=None, public="", fold=False):
    """What a cut does here: ({name: (old, new, level, [entry lines], [upgrade notes], [versions it absorbs], [(line, why) taken
    out])}, [change file paths], {contract path: new Frozen at}). With `tags` (the public repository's tag names, read from
    `public`) the lines and notes are the plugin's next public section whole (final_state): the unpublished sections it absorbs,
    then the pending files. A fold keeps the top version: new is old, level the highest of the section's lines.
    Raises Refused with the reason when a change file is broken, names an unknown plugin, a hotfix asks more than a patch, a
    named change's line cannot be found, or a fold cannot join a plugin's top section."""
    known = change_names(repo)
    if tags is not None and foreign_tags(repo, tags):
        raise Refused(foreign_tags(repo, tags))
    files, by, ups, found = [], {}, {}, {}
    for p in change_files_here(repo):
        full = os.path.join(repo, p)
        name = p[len(CHANGES) + 1:]
        if os.path.islink(full) or not os.path.isfile(full) or not CHANGE_NAME.fullmatch(name):
            raise Refused("%s is not a change file (%s/<a-z0-9 . _ ->.md, a regular file)" % (p, CHANGES))
        try:
            with open(full, encoding="utf-8") as f:
                found[p] = f.read()
            plugins, level, line, upgrade = read_change_full(found[p])
        except (Bad, OSError, UnicodeDecodeError) as e:
            raise Refused("%s: %s" % (p, e))
        unknown = [x for x in plugins if x not in known]
        if unknown:
            raise Refused("%s names %s, not a plugin of this repo" % (p, ", ".join(unknown)))
        if hotfix and level != "patch":
            raise Refused("%s: level %s; a hotfix is a patch" % (p, level))
        if hotfix and marks_or_none(found[p]):
            raise Refused("%s: supersedes:/cancels: in a hotfix: a hotfix names no earlier change (a release resolves them)" % p)
        files.append(p)
        for n in plugins:
            by.setdefault(n, []).append((level, line))
            if upgrade:
                ups.setdefault(n, []).append(note(upgrade))
    plan = {}
    for n, items in sorted(by.items()):
        if not manifest_here(repo, n)[0]:
            raise Refused("plugin %s is named by a change file and has no manifest here" % n)
        old = released_here(repo, n)
        if hotfix and old is None:
            raise Refused("plugin %s was never released: a hotfix patches a release" % n)
        level = max((l for l, _ in items), key=LEVELS.index)
        if tags is None:
            plan[n] = (old, bump(old, level) if old else FIRST_RELEASE, level, [entry(l, t) for l, t in items], ups.get(n, []), [], [])
            continue
        try:
            unpub, old_e, old_n, new_e, new_n, gone = final_state(repo, n, text_here(repo, "plugins/%s/%s" % (n, CHANGELOG)),
                                                                  pending_changes(found), tags)
        except Bad as e:
            raise Refused(str(e))
        if not old_e + new_e and old_n + new_n:
            raise Refused("plugin %s: every line of it is taken out (%s) but %d upgrade note(s) remain: write the line that goes "
                          "with them" % (n, "; ".join(sorted(set(why for _, why in gone))) or "none", len(old_n + new_n)))
        if not old_e + new_e and not unpub:
            print("plugin %s: every pending line of it is taken out (%s): not raised"
                  % (n, "; ".join(sorted(set(why for _, why in gone))) or "none"))
            continue
        if not old_e + new_e:
            raise Refused("plugin %s: every line of its unpublished `## %s` section and of its pending change files is taken out: "
                          "a section with no line cannot be written" % (n, unpub[0]))
        if fold:
            plan[n] = fold_plan(repo, n, old, level, unpub, old_e + new_e, old_n + new_n, gone, public)
        else:
            plan[n] = (old, bump(old, level) if old else FIRST_RELEASE, level, old_e + new_e, old_n + new_n, unpub, gone)
    if tags is not None and not plan:
        raise Refused("every pending line is taken out (cancelled, superseded or already published): nothing to release")
    for n in [] if tags is None else sorted(set(plugin_dirs(repo)) - set(plan)):
        try:
            stack = unpublished(text_here(repo, "plugins/%s/%s" % (n, CHANGELOG)), n, tags)
        except Bad as e:
            raise Refused(str(e))
        if len(stack) > 1:
            raise Refused("plugin %s has `## %s` cut and not published below its top `## %s`: name it in a change file, so this "
                          "cut joins them" % (n, stack[1], stack[0]))
    frozen = {}
    released_ref = release_ref(repo)
    for n in sorted(plugin_dirs(repo)):
        ref = released_ref or last_release_commit(repo, base, n) or base
        rel = "plugins/%s/%s" % (n, CONTRACT)
        here = surface_of(text_here(repo, rel))
        if here is None:
            continue
        if n in plan and plan[n][0] is None:
            frozen[rel] = plan[n][1]                    # the first release freezes the contract anew, whatever came before
            continue
        if here == surface_of(text_at(repo, ref, rel)):
            continue
        if hotfix:
            raise Refused("%s: the surface differs from %s; a hotfix does not change the contract" % (rel, RELEASE_REF))
        if n not in plan or plan[n][2] == "patch":
            raise Refused("%s: the surface differs from %s, and no change file names %s at minor or above"
                          % (rel, RELEASE_REF if ref != base else "the base", n))
        frozen[rel] = plan[n][1]
    return plan, files, frozen


def fold_plan(repo, n, old, level, unpub, lines, notes, gone, public):
    """A plan entry that joins plugin n's unpublished sections and pending lines into its top section `## old` (cut --fold), or
    Refused when it cannot. The version stays, and must be at least one step, at the highest level of the joined lines, above
    the heading below it (a section that joined lower ones already stands more than one step above the published heading)."""
    if old is None:
        raise Refused("plugin %s was never released: a fold joins a released section; cut without --fold" % n)
    if not unpub or unpub[0] != old:
        raise Refused("plugin %s %s is published (the tag %s exists in %s): a fold joins only a version not published; cut "
                      "without --fold" % (n, old, PUBLIC_TAG % (n, old), public))
    text = text_here(repo, "plugins/%s/%s" % (n, CHANGELOG))
    if section_of(text, old) is None:
        raise Refused("plugins/%s/%s: its first heading reads %s but no line is exactly `## %s` (trailing spaces?)"
                      % (n, CHANGELOG, old, old))
    level = max([level] + [ENTRY_LINE.match(l).group(1) for l in lines], key=LEVELS.index)
    want = fold_version(text, old, [level])
    if vtuple(want) > vtuple(old):
        raise Refused("plugin %s: its `## %s` section with the folded lines is a %s, which asks %s; cut without --fold"
                      % (n, old, level, want))
    return (old, old, level, lines, notes, unpub[1:], gone)


def show_together(repo, plan, pairs):
    """The `Released together:` line a cut writes, and each raised plugin's floor on a sibling it depends on (the export writes
    `>=` that version), with the floor of its current released section."""
    if not pairs:
        return
    print("released together: %s" % ", ".join("%s %s" % p for p in pairs))
    after = dict(pairs)
    for n, (old, new, level, lines, notes, _, _) in sorted(plan.items()):
        was = together_in(changelog_section(repo, n, old)) if old else None
        for s in sibling_deps(repo, n):
            if s in after:
                print("plugin %s: needs %s >=%s%s" % (n, s, after[s], "" if was is None else " (was >=%s)" % was.get(s, FIRST_RELEASE)))


def show_plan(plan, files, frozen, fold=False):
    for p in files:
        print("consume %s" % p)
    for n, (old, new, level, lines, notes, absorbed, gone) in sorted(plan.items()):
        how = ("fold, " + level) if fold else level if old else "first release"
        print("plugin %s: %s -> %s (%s), %d CHANGELOG line(s)%s" % (n, old or "unreleased", new, how,
                                                                   len(lines), ", %d upgrade note(s)" % len(notes) if notes else ""))
        for v in absorbed:
            print("plugin %s: joins its unpublished `## %s` section, which goes" % (n, v))
        for l, why in gone:
            print("plugin %s: takes out (%s): %s" % (n, why, l[:120]))
    for rel, v in sorted(frozen.items()):
        print("%s: Frozen at -> %s (the surface moved since the last release, or the first release)" % (rel, v))


NEEDS_PUBLIC = ("a release reads the public repository's tags to know what is published: name it with --public <repo> (its "
               "unpublished sections join the new one)")


def do_plan(repo, hotfix, given, public="", fold=False):
    base_ref = base_for(hotfix, given)
    base = resolve(repo, base_ref) or "HEAD"
    if not change_files_here(repo):
        print("nothing pending: no change file in %s/" % CHANGES)
        return 0
    try:
        if not hotfix and not public:
            raise Refused(NEEDS_PUBLIC)
        tags = public_tags(public) if public else None
        plan, files, frozen = compute(repo, hotfix, base, tags, public, fold)
    except (Refused, Bad) as e:
        print("red: %s" % e)
        return 1
    if not files:
        print("nothing pending: no change file in %s/" % CHANGES)
        return 0
    show_plan(plan, files, frozen, fold)
    if not fold:
        show_together(repo, plan, together_after(repo, plan))
    print("plan only: nothing written (release.py cut%s does it)"
          % (" --hotfix" if hotfix else (" --fold" if fold else "") + " --public %s" % public))
    return 0


def together_of(repo, name, version):
    """The `Released together:` line of the plugin's `## <version>` section as it stands, or ""."""
    return next((l for l in changelog_section(repo, name, version) or [] if l.startswith(TOGETHER)), "")


def do_cut(repo, hotfix, given, public="", fold=False):
    base_ref = base_for(hotfix, given)
    try:
        base = resolve(repo, base_ref)
        if base is None:
            raise Refused("%s does not resolve: fetch it first" % base_ref)
        if not worktree_clean(repo):
            raise Refused("the working tree is not clean: commit or remove what is there first")
        rc, out = git(repo, "symbolic-ref", "--short", "-q", "HEAD")
        branch = out.decode().strip()
        if rc != 0 or not branch:
            raise Refused("HEAD is detached: cut on a branch of its own")
        default = branch_of(default_ref(repo))
        if branch in (RELEASE, branch_of(base_ref), default):
            raise Refused("on branch %s: cut on a branch of its own, cut from %s" % (branch, base_ref))
        if not is_ancestor(repo, base, "HEAD"):
            raise Refused("HEAD does not hold the tip of %s: branch from it (or merge it) and cut again" % base_ref)
        if hotfix and base_carries_versions(repo, base):
            raise Refused("the manifests on %s carry a version (%s): that %s predates the version reset; the first public "
                          "release comes from main" % (base_ref, ", ".join(base_carries_versions(repo, base)), RELEASE))
        if hotfix and main_commits(repo, base):
            raise Refused("HEAD holds commits of %s that %s lacks: branch the hotfix from %s" % (default_ref(repo), base_ref, base_ref))
        rel = resolve(repo, RELEASE_REF)
        if not hotfix and rel and not is_ancestor(repo, rel, "HEAD"):
            raise Refused("%s holds a hotfix that HEAD lacks: merge its back-merge PR into main first" % RELEASE_REF)
        if not change_files_here(repo):
            raise Refused("nothing pending: no change file in %s/" % CHANGES)
        if not hotfix and not public:
            raise Refused(NEEDS_PUBLIC)
        tags = public_tags(public) if public else None
        plan, files, frozen = compute(repo, hotfix, base, tags, public, fold)
        if not files:
            raise Refused("nothing pending: no change file in %s/" % CHANGES)
        pairs = [] if fold else together_after(repo, plan)
        together = "%s%s" % (TOGETHER, ", ".join("%s %s" % p for p in pairs)) if pairs else ""
        texts = {}
        for n, (old, new, level, lines, notes, absorbed, gone) in sorted(plan.items()):
            here = text_here(repo, "plugins/%s/%s" % (n, CHANGELOG))
            texts[n] = changelog_after(here or "# Changelog of %s\n\nNewest first.\n" % n, new, lines, notes,
                                       together_of(repo, n, old) if fold else together, ([old] if fold else []) + list(absorbed))
        if fold and all(texts[n] == (text_here(repo, "plugins/%s/%s" % (n, CHANGELOG)) or "").replace("\r\n", "\n") for n in texts):
            raise Refused("nothing to fold: every line the pending change files ship is already in its section, so a fold "
                          "would change no CHANGELOG")
    except (Refused, Bad) as e:
        print("cut refused: %s" % e)
        return 1
    show_plan(plan, files, frozen, fold)
    show_together(repo, plan, pairs)
    for n, text in sorted(texts.items()):
        with open(os.path.join(repo, "plugins", n, CHANGELOG), "w", encoding="utf-8") as f:
            f.write(text)
    for p in files:
        os.remove(os.path.join(repo, p))
    for rel, v in frozen.items():
        full = os.path.join(repo, rel)
        with open(full, encoding="utf-8") as f:
            text = f.read()
        with open(full, "w", encoding="utf-8") as f:
            f.write(FROZEN.sub("Frozen at: " + v, text, count=1))
    print("cut: written, nothing committed. Next: release.py check --base %s%s, then commit and open the PR (skill release)"
          % (base_ref, " --public %s" % public if public else ""))
    return 0
