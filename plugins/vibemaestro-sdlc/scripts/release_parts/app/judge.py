"""The release-time kinds: a release, a fold, a hotfix and a back-merge, judged against the base."""
import os

from release_parts.domain.constants import (
    Bad, CHANGELOG, CHANGES, CONTRACT, ENTRY_LINE, FIRST_RELEASE, FROZEN, LEVELS, MANIFEST, MARKETPLACE, PUBLIC_TAG,
    RELEASE_REF, TOGETHER, UPGRADE_HEADING)
from release_parts.domain.versions import bump, fold_version, vtuple
from release_parts.domain.changes import marks_or_none, pending_changes, read_change_full
from release_parts.domain.changelog import (
    entries_of, entry, note, reworded, same_but, section_of, unpublished, upgrade_part, without_sections)
from release_parts.app.vcs import (
    change_files_here, default_ref, git, is_ancestor, main_commits, pending_on, resolve, show, special_under_plugins, text_at,
    text_here)
from release_parts.app.manifests import changelog_section, manifest_here, plugin_dirs, plugin_names, released_at, released_here
from release_parts.app.changes import final_state, judge_unique

# Set by release.py when it loads: its handle.
R = None


def release_scope(repo, mb, paths, bad):
    """A release PR changes only what a release changes (the docstring's list)."""
    for p in paths:
        parts = p.split("/")
        if p.startswith(CHANGES + "/"):
            if p != CHANGES + "/README.md" and not os.path.lexists(os.path.join(repo, p)):
                continue                                    # a consumed change file
            bad.append("%s: a release adds or edits no change file, it only consumes them" % p)
        elif len(parts) == 3 and parts[0] == "plugins" and parts[2] == CHANGELOG:
            if os.path.islink(os.path.join(repo, p)):
                bad.append("%s is a symlink" % p)
        elif len(parts) == 3 and parts[0] == "plugins" and parts[2] == CONTRACT:
            if not same_but(text_at(repo, mb, p), text_here(repo, p), FROZEN):
                bad.append("%s: a release changes only its `Frozen at` line" % p)
        else:
            bad.append("%s: a release PR changes only CHANGELOG.md, the consumed change files and `Frozen at` (no manifest, no "
                       "kb page); ship this change in an ordinary PR first" % p)


def judge_final(repo, name, now, base_text, unpub, gone, kept, bad):
    """What a release and a fold both ask of plugin `name`'s CHANGELOG: no line that goes is left in `## now`, and every section
    but it and the unpublished ones it joined is as on the base. Returns the lines left that go."""
    rel = "plugins/%s/%s" % (name, CHANGELOG)
    text = text_here(repo, rel)
    section = section_of(text, now) or []
    stale = [(l, why) for l, why in gone if l in section and l not in kept]
    for l, why in stale:
        bad.append("%s `## %s` still holds a line that goes (%s): %s" % (rel, now, why, l[:120]))
    outside = (without_sections(text, [now]), without_sections((base_text or "").replace("\r\n", "\n"), unpub))
    if base_text is not None and outside[0] != outside[1]:            # no CHANGELOG on the base: a first release writes it
        bad.append("%s changes %d line(s) outside its `## %s` section: the sections below it are frozen (only an unpublished "
                   "section it joins goes)" % (rel, R.lines_apart(*outside), now))
    return [l for l, _ in stale]


def below_published(repo, name, tags, bad):
    """Red for each section below the top one of plugin `name`'s CHANGELOG that is cut and not published."""
    rel = "plugins/%s/%s" % (name, CHANGELOG)
    try:
        stack = unpublished(text_here(repo, rel), name, tags)
    except Bad as e:
        bad.append(str(e))
        return
    for v in stack[1:]:
        bad.append("%s `## %s` is cut and not published, below the top section: its lines join the next public release "
                   "(release.py cut, or cut --fold, with --public)" % (rel, v))


def judge_release(repo, base_ref, base, mb, paths, tags, bad):
    """The release kind; returns the (plugin, version) sections it joined."""
    levels, lines, ups = shipped(repo, base_ref, base, bad)
    pending = pending_changes(pending_on(repo, base))
    names, joined = plugin_names(repo, base), set()
    for name in names:
        old, now = released_at(repo, base, name), released_here(repo, name)
        exists = manifest_here(repo, name)[0]
        if name in levels:
            if show(repo, base, "plugins/%s/%s" % (name, MANIFEST)) is None or not exists:
                bad.append("plugin %s: a change file names it but it has no manifest on %s and here" % (name, base_ref))
                continue
            rel = "plugins/%s/%s" % (name, CHANGELOG)
            base_text = text_at(repo, base, rel)
            try:
                state = final_state(repo, name, base_text, pending, tags, ("HEAD", base)) if tags is not None else None
            except Bad as e:
                bad.append(str(e))
                continue
            if state and not state[1] + state[3] and state[2] + state[4]:
                bad.append("plugin %s: every line of it is taken out but %d upgrade note(s) remain" % (name, len(state[2] + state[4])))
                continue
            if state and not state[1] + state[3] and not state[0]:     # its pending lines all go: a cut does not raise it
                if now != old or (text_here(repo, rel) or "") != (base_text or ""):
                    bad.append("plugin %s: every pending line of it is taken out: it keeps %s and its CHANGELOG as on %s"
                               % (name, old or "unreleased", base_ref))
                else:
                    print("plugin %s: every pending line of it is taken out: not raised, ok" % name)
                continue
            want = bump(old, levels[name]) if old else FIRST_RELEASE
            if now != want:
                bad.append("plugin %s: %s -> %s; the change files ask %s: %s" % (
                    name, old or "unreleased", now or "unreleased",
                    "one %s step" % levels[name] if old else "its first release", want))
                continue
            section = changelog_section(repo, name, now)
            if section is None:
                bad.append("plugins/%s/%s has no `## %s` entry" % (name, CHANGELOG, now))
                continue
            if state is None:
                continue                                # red already: the publication was not read
            unpub, old_e, old_n, new_e, new_n, gone = state
            joined |= set((name, v) for v in unpub)
            want_e, want_n = old_e + new_e, old_n + new_n
            stale = judge_final(repo, name, now, base_text, unpub, gone, want_e + want_n, bad)
            have = [l for l in section if l.strip() and l != UPGRADE_HEADING and not l.startswith(TOGETHER)]
            missing = [l for l in want_e if l not in section]
            lacks = [l for l in want_n if l not in upgrade_part(section)]
            extra = [l for l in have if l not in want_e + want_n and l not in stale]
            twice = sorted(set(l for l in have if have.count(l) > 1))
            if missing:
                bad.append("plugins/%s/%s `## %s` lacks %d shipped line(s), first: %s" % (name, CHANGELOG, now, len(missing), missing[0]))
            elif lacks:
                bad.append("plugins/%s/%s `## %s` lacks %d line(s) under `%s`, first: %s"
                           % (name, CHANGELOG, now, len(lacks), UPGRADE_HEADING, lacks[0]))
            if extra:
                bad.append("plugins/%s/%s `## %s` gains %d line(s) no change ships, first: %s" % (name, CHANGELOG, now, len(extra), extra[0]))
            if twice:
                bad.append("plugins/%s/%s `## %s` holds a line twice: %s" % (name, CHANGELOG, now, twice[0]))
            if not (missing or lacks or extra or twice or stale):
                print("plugin %s: %s -> %s (%s), %d line(s) in its CHANGELOG: ok%s"
                      % (name, old or "unreleased", now, levels[name], len(want_e),
                         "".join(", joins unpublished %s" % v for v in unpub)))
        elif now != old:
            bad.append("plugin %s: %s -> %s, and no pending change file names it: a release raises only what it ships"
                       % (name, old or "unreleased", now or "unreleased"))
    for name in sorted(plugin_dirs(repo)) if tags is not None else []:
        below_published(repo, name, tags, bad)
    release_scope(repo, mb, paths, bad)
    for p in special_under_plugins(repo):
        bad.append("%s is a symlink or a submodule" % p)
    return joined


def judge_fold(repo, base_ref, base, mb, paths, public, tags, bad):
    """The fold kind; returns the (plugin, version) sections it joined into a top one."""
    levels, lines, ups = shipped(repo, base_ref, base, bad)
    pending, joined = pending_changes(pending_on(repo, base)), set()
    for name in plugin_names(repo, base):
        old, now = released_at(repo, base, name), released_here(repo, name)
        if name not in levels:
            if "plugins/%s/%s" % (name, CHANGELOG) in paths:
                bad.append("plugins/%s/%s changed, and no consumed change file names %s: a fold writes only what it ships"
                           % (name, CHANGELOG, name))
            continue
        if show(repo, base, "plugins/%s/%s" % (name, MANIFEST)) is None or not manifest_here(repo, name)[0]:
            bad.append("plugin %s: a change file names it but it has no manifest on %s and here" % (name, base_ref))
            continue
        if old is None:
            bad.append("plugin %s was never released on %s: a fold joins a released section; cut without --fold" % (name, base_ref))
            continue
        if now != old:
            bad.append("plugin %s: %s -> %s; a fold keeps the released version" % (name, old, now or "unreleased"))
            continue
        text = text_here(repo, "plugins/%s/%s" % (name, CHANGELOG))
        base_text = (text_at(repo, base, "plugins/%s/%s" % (name, CHANGELOG)) or "").replace("\r\n", "\n")
        section = section_of(text, now)
        if section is None:
            bad.append("plugins/%s/%s: its first heading reads %s but no line is exactly `## %s` (trailing spaces?)"
                       % (name, CHANGELOG, now, now))
            continue
        if tags is None:
            continue                                    # red already: the publication was not read
        try:
            unpub, old_e, old_n, new_e, new_n, gone = final_state(repo, name, base_text, pending, tags, ("HEAD", base))
        except Bad as e:
            bad.append(str(e))
            continue
        if not old_e + new_e and old_n + new_n:
            bad.append("plugin %s: every line of it is taken out but %d upgrade note(s) remain" % (name, len(old_n + new_n)))
            continue
        if not old_e + new_e and not unpub:             # its pending lines all go: a fold does not touch it
            if (text or "").replace("\r\n", "\n") != base_text:
                bad.append("plugin %s: every pending line of it is taken out: its CHANGELOG stays as on %s" % (name, base_ref))
            else:
                print("plugin %s: every pending line of it is taken out: not folded, ok" % name)
            continue
        top = section_of(base_text, now) or []
        # what the section keeps of the base's unpublished sections, oldest first (a published top: the base's own section)
        was = old_e + [UPGRADE_HEADING] + old_n if unpub and unpub[0] == now else top
        pairs, why = reworded(was, section, new_e, new_n)
        if not unpub or unpub[0] != now:
            bad.append("plugin %s %s is published (the tag %s exists in %s): its section is frozen%s, and a fold joins only a "
                       "version not published; cut without --fold" % (name, now, PUBLIC_TAG % (name, now), public,
                                                                       ", this change rewords %d of its line(s)" % len(pairs) if pairs else ""))
        joined |= set((name, v) for v in unpub[1:])
        stale = judge_final(repo, name, now, base_text, unpub or [now], gone, old_e + old_n + new_e + new_n, bad)
        if why:
            bad.append("plugins/%s/%s `## %s`: %s" % (name, CHANGELOG, now, why))
        dropped = [l for l in old_e + old_n if l not in section and l not in [b for b, _ in pairs]]
        missing = [l for l in new_e if l not in entries_of(section)]
        lacks = [l for l in new_n if l not in upgrade_part(section)]
        listed = [l for l in section if l.startswith("- ")]
        twice = sorted(set(l for l in listed if listed.count(l) > 1))
        allowed = set(top) | set(old_e + old_n + new_e + new_n) | {UPGRADE_HEADING} | set(h for _, h in pairs)
        extra = [l for l in section if l.strip() and l not in allowed and l not in stale]
        moved = [l for l in old_e if l in section and l not in entries_of(section)]
        if extra:
            bad.append("plugins/%s/%s `## %s` gains %d line(s) no consumed change file ships, first: %s"
                       % (name, CHANGELOG, now, len(extra), extra[0]))
        if moved:
            bad.append("plugins/%s/%s `## %s` moves %d entry line(s) of %s below `%s`, first: %s"
                       % (name, CHANGELOG, now, len(moved), base_ref, UPGRADE_HEADING, moved[0]))
        want = fold_version(base_text, now, [levels[name]] + [ENTRY_LINE.match(l).group(1) for l in entries_of(section)])
        if dropped:
            bad.append("plugins/%s/%s `## %s` drops %d line(s) of %s, first: %s" % (name, CHANGELOG, now, len(dropped), base_ref,
                                                                                     dropped[0]))
        if missing:
            bad.append("plugins/%s/%s `## %s` lacks %d shipped line(s), first: %s" % (name, CHANGELOG, now, len(missing), missing[0]))
        elif lacks:
            bad.append("plugins/%s/%s `## %s` lacks %d line(s) under `%s`, first: %s"
                       % (name, CHANGELOG, now, len(lacks), UPGRADE_HEADING, lacks[0]))
        if twice:
            bad.append("plugins/%s/%s `## %s` holds a line twice: %s" % (name, CHANGELOG, now, twice[0]))
        if vtuple(want) > vtuple(now):
            bad.append("plugin %s: its `## %s` section, with the folded lines, asks %s; cut without --fold" % (name, now, want))
        if not (dropped or missing or lacks or twice or extra or moved or why or vtuple(want) > vtuple(now) or stale):
            print("plugin %s: %s keeps its version, %d line(s) folded into its CHANGELOG: ok%s"
                  % (name, now, len(new_e), "".join(", joins unpublished %s" % v for v in unpub[1:])))
            if pairs and not (tags is not None and PUBLIC_TAG % (name, now) in tags):
                print("plugin %s: rewords %d line(s) of its unpublished `## %s` section: ok" % (name, len(pairs), now))
    for name in sorted(plugin_dirs(repo)) if tags is not None else []:
        below_published(repo, name, tags, bad)
    release_scope(repo, mb, paths, bad)
    for p in special_under_plugins(repo):
        bad.append("%s is a symlink or a submodule" % p)
    return joined


def shipped(repo, base_ref, base, bad):
    """What a release or a fold ships: ({plugin: highest level}, {plugin: [entry lines]}, {plugin: [upgrade notes]}) of the change
    files pending on the base tip; and the checks both share (ancestry of `release`, nothing left in .changes/, the README, every
    named plugin a plugin of the base)."""
    rel = resolve(repo, RELEASE_REF)
    if rel and not is_ancestor(repo, rel, "HEAD"):
        bad.append("%s is not an ancestor of HEAD: a hotfix on it is not on main yet; merge its back-merge PR first, then "
                   "branch the release again" % RELEASE_REF)
    levels, lines, ups = {}, {}, {}
    for p, text in sorted(pending_on(repo, base).items()):
        try:
            plugins, level, line, upgrade = read_change_full(text)
        except Bad as e:
            bad.append("%s on %s: %s" % (p, base_ref, e))
            continue
        for name in plugins:
            levels[name] = max(levels.get(name, level), level, key=LEVELS.index)
            lines.setdefault(name, []).append(entry(level, line))
            if upgrade:
                ups.setdefault(name, []).append(note(upgrade))
        print("ships %s: %s, %s: %s" % (p, ", ".join(plugins), level, line))
    for p in change_files_here(repo):
        bad.append("%s is in .changes/: a release consumes every pending change file and adds none (when main moved, merge "
                   "it and cut again)" % p)
    readme = os.path.join(repo, CHANGES, "README.md")
    if os.path.islink(readme) or not os.path.isfile(readme):
        bad.append("%s/README.md is gone or a symlink: it stays" % CHANGES)
    names = plugin_names(repo, base)
    for name in sorted(set(levels) - set(names)):
        bad.append("a pending change file names %s, which has no plugins/%s/ manifest: a release cannot ship it (fix the change "
                   "file, or add the plugin, in an ordinary PR)" % (name, name))
    return levels, lines, ups


def added_in_commits(repo, mb):
    """[(path, text)] of each change file a commit in mb..HEAD added (merges are not diffed), with its last text: the one before
    the commit that removed it (the cut), else the working tree's."""
    # --full-history: on CI's test merge .changes/ is the same on both parents (added and consumed inside the PR), and the default history simplification would follow the base alone and skip the PR's commits
    rc, out = git(repo, "log", "--full-history", "--format=", "--diff-filter=A", "--name-only", "--no-renames", "%s..HEAD" % mb, "--", CHANGES + "/")
    found = []
    for p in sorted(set(l for l in out.decode("utf-8", "surrogateescape").split("\n") if l.strip() and l != CHANGES + "/README.md")):
        rc, gone = git(repo, "log", "--full-history", "-1", "--format=%H", "--diff-filter=D", "--no-renames", "%s..HEAD" % mb, "--", p)
        text = show(repo, gone.decode().strip() + "^", p) if gone.strip() else (text_here(repo, p) or "").encode()
        found.append((p, (text or b"").decode("utf-8", "replace")))
    return found


def judge_hotfix(repo, base_ref, base, mb, paths, touched, bad):
    carried = main_commits(repo, base)
    if carried:
        bad.append("HEAD holds %d commit(s) of %s that %s lacks: a hotfix branches from %s, so unreleased work never rides it"
                   % (carried, default_ref(repo), base_ref, base_ref))
    named, ups = {}, {}
    for p, text in added_in_commits(repo, mb):
        try:
            plugins, level, line, upgrade = read_change_full(text)
        except Bad as e:
            bad.append("%s: %s" % (p, e))
            continue
        if level != "patch":
            bad.append("%s: level %s; a hotfix is a patch (a feature waits for the next release)" % (p, level))
        if marks_or_none(text):
            bad.append("%s: supersedes:/cancels: in a hotfix: a hotfix names no earlier change (a release resolves them)" % p)
        for name in plugins:
            named.setdefault(name, []).append(entry(level, line))
            if upgrade:
                ups.setdefault(name, []).append(note(upgrade))
        main = resolve(repo, default_ref(repo))
        judge_unique(repo, p, (mb,) + ((main,) if main else ()), bad)   # main's history too: a back-merge brings the file there
        print("hotfix change file %s: %s, %s: %s" % (p, ", ".join(plugins), level, line))
    for p in change_files_here(repo):
        if show(repo, base, p) is None:
            bad.append("%s is left in .changes/: the hotfix consumes its change file into the CHANGELOG (release.py cut --hotfix)" % p)
    for name in touched:
        if show(repo, base, "plugins/%s/%s" % (name, MANIFEST)) is None:
            bad.append("plugin %s is not on %s: a hotfix adds no plugin" % (name, base_ref))
            continue
        if not manifest_here(repo, name)[0]:
            bad.append("plugin %s lost its manifest in a hotfix" % name)
            continue
        old, now = released_at(repo, base, name), released_here(repo, name)
        if old is None:
            bad.append("plugin %s was never released on %s: a hotfix patches a release" % (name, base_ref))
            continue
        want = bump(old, "patch")
        if now != want:
            bad.append("plugin %s changed: a hotfix raises it one patch above %s on %s, to %s (it is %s)" % (name, old, base_ref, want, now))
            continue
        if name not in named:
            bad.append("plugin %s: no change file of this hotfix names it" % name)
            continue
        section = changelog_section(repo, name, now) or []
        missing = [l for l in named[name] if l not in section]
        missing += [l for l in ups.get(name, []) if l not in upgrade_part(section)]
        if missing:
            bad.append("plugins/%s/%s `## %s` lacks: %s" % (name, CHANGELOG, now, missing[0]))
        else:
            print("plugin %s: %s -> %s (hotfix): ok" % (name, old, now))
    for name in sorted(set(named) - set(touched)):
        bad.append("a hotfix change file names %s, which this hotfix does not change" % name)
    if MARKETPLACE in paths:
        bad.append("%s changes in a hotfix: a hotfix only fixes" % MARKETPLACE)
    for p in special_under_plugins(repo):
        bad.append("%s is a symlink or a submodule" % p)


def judge_back_merge(repo, bad):
    rel = resolve(repo, RELEASE_REF)
    for name in sorted(plugin_dirs(repo)):
        theirs, now = released_at(repo, rel, name), released_here(repo, name)
        if theirs is not None and now != theirs:
            bad.append("plugin %s: %s here, %s on %s: a back-merge brings %s's versions" % (name, now, theirs, RELEASE_REF, RELEASE_REF))
        elif theirs is not None:
            print("plugin %s: %s, as on %s: ok" % (name, now, RELEASE_REF))
