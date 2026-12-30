"""What the guard reads of a PR: its view, its files, its links, the modes at its base, the accepted checks."""
import backends as B
import gate_common as G
import posixpath
import sdlc_config as C

from merge_guard_parts.domain.constants import IGNORED, LINK_MODES, PR_FILES_CAP
from merge_guard_parts.domain.ci_runs import accepted_prefixes, every_step_accepted, label, word_prefix


def pr_view(a, fields):
    rc, out, err = B.gh(["pr", "view", a.pr, "--repo", a.repo, "--json", fields])
    if rc != 0:
        raise G.Infra("gh pr view %s failed: %s" % (a.pr, err[:200]))
    vals = B.json_values(out)
    if len(vals) != 1 or not isinstance(vals[0], dict):
        raise G.Infra("gh pr view printed no JSON object")
    return vals[0]


def state_home():
    return G.state_home()


def match_fold(g, p):
    return C.glob_match(g.lower(), p.lower())


def acceptance(a, ci, r):
    """True when this red run is accepted, else the reason it is not ("" when no --accept names it)."""
    prefixes = accepted_prefixes(a, r.get("name"))
    if not prefixes:
        return ""
    if r.get("conclusion") != "failure":
        return " (only a failure can be accepted)"
    try:
        steps = ci.failed_steps(a.repo, r)
    except G.Infra as e:
        return " (its steps cannot be read: %s)" % e
    if steps is None:
        return " (its steps cannot be read)"
    if not steps:
        return " (no failed step to judge)"
    if every_step_accepted(steps, prefixes):
        return True
    return " (failed steps not accepted: %s)" % ", ".join(s for s in steps if not any(word_prefix(s, p) for p in prefixes))


def judge_run(a, ci, r):
    """(what one run is worth, its words when red): `green`, `ignored`, `accepted` (a red run --accept lets pass) or `red`. The one
    judgement of a run: `checks` reads the newest runs by it, `run-base` this PR's own."""
    concl = r.get("conclusion")
    if r.get("_bad_time"):
        return "red", "%s=%s with no readable start time" % (label(r), concl)
    if r.get("status") != "completed" or concl is None:
        return "red", "%s=pending" % label(r)
    if concl == "success" and r.get("kind") != "status":
        return "green", ""
    if concl == "success" or concl in IGNORED:          # a status in success is not counted: anyone with push access posts one
        return "ignored", ""
    why = acceptance(a, ci, r)
    return ("accepted", "") if why is True else ("red", "%s=%s%s" % (label(r), concl, why))


def pr_files(a):
    """The PR's changed files, read once per run."""
    if getattr(a, "_files", None) is None:
        a._files = B.api_list("repos/%s/pulls/%s/files?per_page=100" % (a.repo, a.pr))
    return a._files


def changed(a, pr, V):
    """(files, paths) of the PR, or (None, None) when they cannot be read whole."""
    n = pr.get("changedFiles")
    if not isinstance(n, int) or n > PR_FILES_CAP:
        V.unknown("files", "the PR counts %r changed files; the API lists at most %d" % (n, PR_FILES_CAP))
        return None, None
    try:
        files = pr_files(a)
    except G.Infra as e:
        V.unknown("files", "the changed files cannot be read: %s" % e)
        return None, None
    paths = []
    for f in files:
        paths.append(f.get("filename") or "")
        if f.get("previous_filename"):
            paths.append(f["previous_filename"])
    V.cond("files", len(files) == n, "%d changed files read, the PR counts %d (a rename counts its source too)" % (len(files), n))
    return files, sorted(set(p for p in paths if p))


def guard_inputs(cfg):
    """The files the guard reads at the base to judge every PR: the config, and each `external:` adapter it names."""
    out = {C.CONFIG_REL}
    reg = cfg["merge"]["image_bump"]["registry"] or {}
    for spec in (cfg["ci"]["backend"], reg.get("backend")):
        if isinstance(spec, str) and spec.startswith("external:"):
            out.add(posixpath.normpath(spec[len("external:"):]))     # as git prints it, whatever the config spelled
    return out


def base_modes(a, base_sha, paths):
    """{path: its git mode at the base, None when absent}, walking the base's trees one level at a time (a few small reads,
    never the whole tree). A directory on the way that is not a tree (a symlinked directory) gives that entry's mode."""
    trees, out = {}, {}

    def entries(sha):
        if sha not in trees:
            trees[sha] = B.api("repos/%s/git/trees/%s" % (a.repo, sha)).get("tree") or []
        return trees[sha]
    for p in paths:
        sha, mode, parts = base_sha, None, p.split("/")
        for i, seg in enumerate(parts):
            ent = next((e for e in entries(sha) if e.get("path") == seg), None)
            if ent is None:
                mode = None
                break
            if i < len(parts) - 1 and ent.get("mode") == "040000":
                sha = ent.get("sha")
                continue
            mode = ent.get("mode")
            break
        out[p] = mode
    return out


def own_inputs(cfg, paths, modes, V):
    """A PR that changes the guard's own inputs is refused whatever the deny globs say: once merged, it would judge every PR. An
    input that is a symlink at the base is refused too: the contents API serves its target, which a PR could change unseen. Every
    input exists by now (the config was read, each adapter loaded), so one the walk cannot find (a truncated tree) is unknown."""
    missing = sorted(p for p, m in modes.items() if m is None)
    if missing:
        V.unknown("own-inputs", "not found in the base's trees, so their mode is unknown: %s" % ", ".join(missing))
        return
    mine = sorted(set(paths) & guard_inputs(cfg))
    links = [p for p, m in sorted(modes.items()) if m is not None and m not in ("100644", "100755")]
    why = (["changed: " + ", ".join(mine)] if mine else []) + (["not a regular file at the base: " + ", ".join(links)] if links else [])
    V.cond("own-inputs", not why, "the config and the adapters it names%s" % (("; " + "; ".join(why)) if why else " are unchanged files"))


def links(a, files, V):
    try:
        tree = B.api("repos/%s/git/trees/%s?recursive=1" % (a.repo, a.head))
    except G.Infra as e:
        V.unknown("links", "the head's tree cannot be read: %s" % e)
        return
    if tree.get("truncated"):
        V.unknown("links", "GitHub truncated the head's tree: the modes of the changed files cannot all be read")
        return
    modes = dict((e.get("path"), e.get("mode")) for e in tree.get("tree") or [])
    found, missing = [], []
    for f in files:
        if f.get("status") == "removed":
            continue
        p = f.get("filename")
        m = modes.get(p)
        if m is None:
            missing.append(p)
        elif m in LINK_MODES:
            found.append("%s (%s)" % (p, LINK_MODES[m]))
    if found:
        V.cond("links", False, "a link can point anywhere, whatever glob it sits in: %s" % ", ".join(found[:8]))
    elif missing:
        V.unknown("links", "not in the head's tree: %s" % ", ".join(missing[:8]))
    else:
        V.cond("links", True, "no changed path is a symlink or a submodule")
