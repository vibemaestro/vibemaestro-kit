"""--behind: a head behind its base, the test merge, the path clashes, the base's planner, the shared files."""
import backends as B
import current_state as CS
import gate_common as G
import json
import os
import posixpath
import sdlc_config as C
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse

from merge_guard_parts.domain.constants import (
    BACKMERGE_RESOLVE, COMPARE_FILES_CAP, MERGE_BASE, NO_NET, PLANNER_TIMEOUT_S, SHA_RE, SUITE_RE, TEST_MERGE_READS,
    TEST_MERGE_WAIT_S)
from merge_guard_parts.domain.shapes import fold
from merge_guard_parts.app.cli import doc_path
from merge_guard_parts.app.pr_reads import base_modes


def behind(a, base_sha, files, paths, cfg, V):
    """(commits the head is behind, the shared files --behind-ok-clean accepted)."""
    try:
        cmp_ = B.api_retry("repos/%s/compare/%s...%s" % (a.repo, a.head, base_sha))
    except G.Infra as e:
        V.unknown("behind", "the comparison with the base cannot be read: %s" % e)
        return 0, []
    ahead = cmp_.get("ahead_by")
    if not isinstance(ahead, int):
        V.unknown("behind", "the comparison with the base has no ahead_by")
        return 0, []
    if ahead == 0:
        V.cond("behind", True, "not behind the base %s" % base_sha[:12])
        return 0, []
    bfiles = cmp_.get("files") or []
    base_files = sorted(set([f.get("filename") for f in bfiles if f.get("filename")] +
                            [f["previous_filename"] for f in bfiles if f.get("previous_filename")]))
    notes = ["base file since the merge base: %s" % f for f in base_files]
    listed, accepted = a.behind_globs + a.clean_globs, []
    if len(bfiles) >= COMPARE_FILES_CAP:
        V.unknown("behind", "behind by %d commits and %d or more base files: the list is cut" % (ahead, COMPARE_FILES_CAP), notes)
    elif a.auto and paths is None:
        V.unknown("behind", "behind by %d commit(s); the PR's files are not known, so --behind auto cannot decide" % ahead, notes)
    elif a.auto:
        accepted = behind_auto(a, base_sha, cmp_, files, paths, base_files, cfg, ahead, notes, V)
    elif not listed:
        V.cond("behind", False, "behind the base by %d commit(s), %d base file(s) listed below; --behind-ok <globs> accepts them "
               "when none is a file of this PR" % (ahead, len(base_files)), notes)
    elif paths is None:
        V.unknown("behind", "behind by %d commit(s); the PR's files are not known, so an overlap cannot be ruled out" % ahead, notes)
    else:
        unlisted = [f for f in base_files if not any(C.glob_match(g, f) for g in listed)]
        overlap = sorted(set(base_files) & set(paths))
        accepted, refused, unknown = [], overlap, []
        if overlap and a.clean_globs:
            accepted, refused, unknown = clean_shared(a, base_sha, cmp_, files, overlap, cfg)
        notes += ["accepted clean: %s (%s)" % acc for acc in accepted]
        why = (["not in --behind-ok: " + ", ".join(unlisted[:8])] if unlisted else []) + \
              (["also files of this PR: " + ", ".join(refused[:8])] if refused else [])
        if why or not unknown:
            V.cond("behind", not why, "behind the base by %d commit(s); %s" % (ahead, "; ".join(why) or (
                "only base files --behind-ok lists, none of the PR's" if not accepted else
                "only base files --behind-ok lists; %d file(s) of this PR merge clean (--behind-ok-clean)" % len(accepted))), notes)
        else:
            V.unknown("behind", "behind by %d commit(s); cannot tell whether a shared file merges clean: %s"
                      % (ahead, "; ".join(unknown[:4])), notes)
        if why or unknown:
            accepted = []
    return ahead, [p for p, _d in accepted]


def behind_backmerge(a, base_sha, V):
    """`behind` in the back-merge lane (the condition in the docstring): commits the head is behind the base. A back-merge
    behind the base passes on GitHub's fresh test merge (parents base tip and head) with `mergeable` true; a conflict asks for the release skill's resolution, never for the base merged into the branch."""
    try:
        ahead = (B.api_retry("repos/%s/compare/%s...%s" % (a.repo, a.head, base_sha)) or {}).get("ahead_by")
    except G.Infra as e:
        V.unknown("behind", "the comparison with the base cannot be read: %s" % e)
        return 0
    if not isinstance(ahead, int):
        V.unknown("behind", "the comparison with the base has no ahead_by")
        return 0
    if ahead == 0:
        V.cond("behind", True, "not behind the base %s" % base_sha[:12])
        return 0
    head = "a back-merge behind the base by %d commit(s)" % ahead
    try:
        tm, why = fresh_test_merge(a, base_sha)
    except G.Infra as e:
        tm, why = None, ("??", "GitHub's test merge cannot be read: %s" % e)
    if tm:
        V.cond("behind", True, "%s: GitHub's test merge %s is fresh (parents base tip and head) and mergeable; the branch is "
               "never updated from the base" % (head, tm[:12]))
    elif why[0] == "FAIL":
        V.cond("behind", False, "%s: %s; %s" % (head, why[1], BACKMERGE_RESOLVE))
    else:
        V.unknown("behind", "%s: %s" % (head, why[1]))
    return ahead


def behind_auto(a, base_sha, cmp_, files, paths, base_files, cfg, ahead, notes, V):
    """--behind auto: a behind PR passes when (b) every file both sides changed is a docs file that merges clean, and (c) the
    base's files and the PR's wake no suite in common (the base's planner), or, with no planner (or in bootstrap), the base's
    files are all docs. The decision reads the compare API only (the merge base, the base's files since it, behind_by): GitHub's
    test merge is not a gate, since GitHub does not always rebuild it after the base moves. It is read where it still adds
    information, and only when fresh (parents base tip and head): `mergeable` false is a conflict; and a file both sides changed
    needs it as the second opinion on git's merge. A stale test merge on its own never refuses. Returns the shared files accepted
    clean."""
    head = "behind the base by %d commit(s); --behind auto" % ahead
    shared = sorted(set(base_files) & set(paths))
    clash = path_clashes(base_files, paths, dir_moves(cmp_.get("files")), dir_moves(files))
    if clash:
        notes.append("(b) and (c) not read")
        V.cond("behind", False, "%s: (b) a path of the base clashes with one of this PR: %s%s" % (head, "; ".join(clash[:4]), MERGE_BASE), notes)
        return []
    # a disjoint PR needs no test merge: one read, no waiting; a shared file waits for GitHub to rebuild it
    try:
        tm, why = fresh_test_merge(a, base_sha, TEST_MERGE_READS if shared else 1)
    except G.Infra as e:
        tm, why = None, ("??", "GitHub's test merge cannot be read: %s" % e)
    if tm is None and why[0] == "FAIL":
        notes.append("(b) and (c) not read")
        V.cond("behind", False, "%s: (a) %s%s" % (head, why[1], MERGE_BASE), notes)
        return []
    a_say = "(a) test merge %s fresh" % tm[:12] if tm else "(a) test merge not fresh: not needed"
    notes.append("(a) GitHub's test merge %s: parents base tip and head, mergeable" % tm[:12] if tm else
                 "(a) GitHub's test merge is not fresh (%s): the compare API decides" % why[1])
    planner = None if getattr(a, "boot", False) else cfg["merge"]["planner"]
    if getattr(a, "boot", False) and cfg["merge"]["planner"]:
        notes.append("(c) bootstrap: merge.planner is in the config this PR adds, so it is not used")
    accepted, refused, unknown = [], [], []
    if shared:
        accepted, refused, unknown = clean_shared(a, base_sha, cmp_, files, shared, cfg, lambda p: doc_path(p, cfg), tm,
                                                  None if tm else "cannot cross-check git's merge with GitHub's test merge: %s" % why[1])
        refused = ["%s (not docs: a clean merge of code, config or a planner's map is not a tested whole)" % p
                   if p in shared else p for p in refused]
    notes += ["(b) accepted clean: %s (%s)" % acc for acc in accepted]
    if refused:
        notes.append("(c) not read")
        V.cond("behind", False, "%s: (b) also files of this PR: %s%s" % (head, ", ".join(refused[:8]), MERGE_BASE), notes)
        return []
    if unknown:
        notes.append("(c) not read")
        V.unknown("behind", "%s: (b) cannot tell whether a shared file merges clean: %s" % (head, "; ".join(unknown[:4])), notes)
        return []
    # every base file counts on the base's side, a shared one too: its merged text is new to the suites that read it
    verdict, detail = suites_apart(a, base_sha, cmp_, planner, base_files, paths, notes, cfg)
    b = "(b) %s" % ("%d shared file(s) merge clean" % len(accepted) if accepted else "no file of this PR changed on the base")
    if verdict == "??":
        V.unknown("behind", "%s: %s; (c) %s" % (head, b, detail), notes)
        return []
    V.cond("behind", verdict == "ok", "%s: %s; %s; (c) %s%s" % (head, a_say, b, detail, "" if verdict == "ok" else MERGE_BASE), notes)
    return accepted if verdict == "ok" else []


def dir_moves(entries):
    """[(source, destination)] of the renames in a compare or PR file list whose destination is outside some directory of the
    source: git may apply them to the other side's files of such a directory as a directory rename (moved into the new
    place, or a conflict). A copy is no move; a file moved down into a subdirectory leaves no directory."""
    return [(f["previous_filename"], f["filename"]) for f in entries or []
            if f.get("status") == "renamed" and f.get("previous_filename") and f.get("filename")
            and left_dirs(f["previous_filename"], f["filename"])]


def left_dirs(src, dst):
    """The directories of `src` (every ancestor, nearest first, the root excluded) that `dst` is not inside. Compared exactly,
    not folded: a directory renamed to another case or Unicode form is a rename for git on a case-sensitive checkout."""
    out, d = [], posixpath.dirname(src)
    while d:
        if not (dst + "/").startswith(d + "/"):
            out.append(d)
        d = posixpath.dirname(d)
    return out


def path_clashes(base_files, paths, base_moves=(), pr_moves=()):
    """The base's paths that clash with the PR's without being the same name, which a test merge would have shown as a conflict
    and the two file lists cannot: a file on one side where the other has a directory of that name, names that differ only in
    case or Unicode form (one file on a case-insensitive or normalising checkout), and a file moved out of a directory on one
    side (`base_moves`, `pr_moves`: dir_moves) while the other side has a path in that directory (a directory rename).
    [text] for each pair, sorted."""
    def dirs(ps):
        out = {}
        for p in ps:
            parts = p.split("/")
            for k in range(1, len(parts)):
                out.setdefault(fold("/".join(parts[:k])), p)
        return out

    def by_fold(ps):
        out = {}
        for p in ps:
            out.setdefault(fold(p), set()).add(p)
        return out
    bdirs, pdirs = dirs(base_files), dirs(paths)
    bfold, pfold = by_fold(base_files), by_fold(paths)
    found = []
    for k, bps in sorted(bfold.items()):
        for bp in sorted(bps):
            for pp in sorted(pfold.get(k, ())):
                if pp != bp:
                    found.append("%s and %s differ only in case or Unicode form" % (bp, pp))
            if k in pdirs:
                found.append("the base's file %s is a directory in this PR (%s)" % (bp, pdirs[k]))
    for k, pps in sorted(pfold.items()):
        for pp in sorted(pps):
            if k in bdirs:
                found.append("this PR's file %s is a directory in the base (%s)" % (pp, bdirs[k]))
    for who, moves, other, where in (("the base", base_moves, paths, "this PR"), ("this PR", pr_moves, base_files, "the base")):
        for src, dst in moves:
            hit = [p for d in left_dirs(src, dst) for p in other if fold(p).startswith(fold(d) + "/")]
            if hit:
                found.append("%s moved %s to %s, a directory rename git may apply to %s's %s" % (who, src, dst, where, hit[0]))
    return found


def fresh_test_merge(a, base_sha, reads=TEST_MERGE_READS):
    """GitHub's test merge as --behind auto reads it: (test merge SHA, None) when it has the parents [base tip, head] and
    `mergeable` is true in the same answer; else (None, (verdict, why)): FAIL for `mergeable` false (a conflict, whatever the
    parents say: the parents of a test merge GitHub did not rebuild cannot tell an old conflict from a new one, and a refusal
    only asks for the base to be merged), ?? while it
    stays stale (asked again `reads` - 1 times, TEST_MERGE_WAIT_S apart: the read itself makes GitHub recompute it)."""
    seen = ""
    for i in range(reads):
        if i:
            time.sleep(TEST_MERGE_WAIT_S)
        pr = B.api("repos/%s/pulls/%s" % (a.repo, a.pr)) or {}
        m, ok = (pr.get("merge_commit_sha") or "").lower(), pr.get("mergeable")
        if ok is False:                                 # GitHub computed a conflict (it says null while it computes)
            return None, ("FAIL", "GitHub reports this PR does not merge with its base (mergeable false)")
        if not SHA_RE.fullmatch(m):
            seen = "no test merge, mergeable %s" % json.dumps(ok)
            continue
        got = merge_parents(a, m)
        if got != [base_sha, a.head]:
            seen = "test merge %s has the parents %s" % (m[:12], ", ".join(x[:12] for x in got) or "none")
            continue
        if ok is True:
            return m, None
        seen = "test merge %s is fresh, mergeable %s" % (m[:12], json.dumps(ok))
    return None, ("??", "GitHub's test merge is still stale after %d read(s) (%s): re-run once GitHub has recomputed it"
                  % (reads, seen))


def merge_parents(a, m):
    """The parents of the commit `m` (GitHub's test merge), in order, lower case."""
    return [((x or {}).get("sha") or "").lower() for x in (B.api("repos/%s/git/commits/%s" % (a.repo, m)) or {}).get("parents") or []]


def suites_apart(a, base_sha, cmp_, planner, base_side, paths, notes, cfg=None):
    """(c) of --behind auto: (verdict ok|FAIL|??, detail). With a planner, the suites the base's files wake (`--suites --woken`:
    no @always set but what a path wakes; with the merge base's inputs as --old when the base changed one, so a changed map
    line wakes its suite) and the suites CI plans for the PR's files (`--suites`: the @always set included; a PR that changes
    the map is @full, since its map is never read) must not meet. Without a planner, every base file must be docs."""
    if not planner:
        code = [f for f in base_side if not doc_path(f, cfg)]
        if code:
            return "FAIL", "no planner (merge.planner): base file(s) that are not docs may change what this PR's tests see: %s" \
                % ", ".join(code[:8])
        return "ok", "no planner (merge.planner): every base file is docs (%d)" % len(base_side)
    if not base_side:
        return "ok", "the base changed no file"
    try:
        texts = planner_files(a, base_sha, [planner["script"]] + planner["inputs"], "the base")
        old = None
        if any(p in base_side for p in planner["inputs"]):
            mb = ((cmp_.get("merge_base_commit") or {}).get("sha") or "").lower()
            if not SHA_RE.fullmatch(mb):
                raise G.Infra("the comparison names no merge base, so the planner inputs from before the change cannot be read")
            old = planner_files(a, mb, planner["inputs"], "the merge base %s" % mb[:12], absent_ok=True)
        sides = run_planner(texts, planner["script"], [(base_side, ["--woken"]), (paths, [])], old)
    except G.Infra as e:
        return "??", "the planner %s cannot answer: %s" % (planner["script"], e)
    a.auto_suites = dict((k, sorted(v) if v is not None else "full") for k, (v, _w) in zip(("base", "pr"), sides))
    (bs, bwhy), (ps, pwhy) = sides
    notes.append("(c) the base's files wake: %s" % (" ".join(sorted(bs)) or "no suite" if bs is not None else "every suite (%s)" % bwhy))
    notes.append("(c) this PR's files wake: %s" % (" ".join(sorted(ps)) or "no suite" if ps is not None else "every suite (%s)" % pwhy))
    if bs is None and ps is None:
        return "FAIL", "the base's files and this PR's files both need every suite (%s; %s)" % (bwhy, pwhy)
    if bs is None:
        meet = sorted(ps)
        why = "the base's files need every suite (%s), and this PR's files wake %s" % (bwhy, " ".join(meet))
    elif ps is None:                                    # its map or an unmapped file: the base map's exclusions may not hold
        meet = sorted(bs) or base_side
        why = "this PR's files need every suite (%s), and the base's files %s" % (
            pwhy, "wake " + " ".join(meet) if bs else "are " + ", ".join(base_side[:8]) + " (any file may be one its own map reads)")
    else:
        meet = sorted(bs & ps)
        why = "the base's files and this PR's files wake the same suite(s): %s" % " ".join(meet)
    if meet:
        return "FAIL", why
    return "ok", "the base's files and this PR's files wake no suite in common (planner %s, read at the base)" % planner["script"]


def planner_files(a, sha, rels, where, absent_ok=False):
    """{repo path: text} of the planner's files at the commit `sha` (the base tip, or the merge base for --old: both on the base
    branch, never the head), each a regular file there (walked like the guard's own inputs: the contents API serves a
    symlink's target, which a PR could change). absent_ok: a file not there is left out (an input new since the merge base)."""
    rels = sorted(set(rels), key=rels.index)
    modes = base_modes(a, sha, rels)
    bad = [p for p in rels if modes.get(p) not in ("100644", "100755") and not (absent_ok and modes.get(p) is None)]
    if bad:
        raise G.Infra("not regular files at %s: %s" % (where, ", ".join("%s (%s)" % (p, modes.get(p) or "absent") for p in bad)))
    texts = {}
    for rel in rels:
        if modes.get(rel) is None:
            continue
        t = raw_at(a, rel, sha)
        if t is None:
            raise G.Infra("%s is not at %s" % (rel, where))
        texts[rel] = t
    return texts


def run_planner(texts, script, queries, old=None):
    """[(suites, None), or (None, why) when the paths need every suite]: the planner's `--suites` answer for each (paths, extra
    arguments) in `queries`, the first with `--old <dir>` when `old` holds the inputs from before the change. It runs in a fresh directory
    holding only `texts` at their repo paths (and `old` beside it), through NO_NET, with an environment of an empty PATH, HOME
    that directory and LC_ALL=C (no token, no proxy, no git variable), Python in isolated mode, and a timeout per run."""
    with tempfile.TemporaryDirectory(prefix="merge-planner-") as d:
        for top, files in (("repo", texts), ("old", old or {})):
            for rel, text in files.items():
                dst = os.path.join(d, top, *rel.split("/"))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(dst, "w", encoding="utf-8", errors="surrogateescape") as f:
                    f.write(text)
        root = os.path.join(d, "repo")
        env = {"PATH": "", "HOME": root, "LC_ALL": "C"}
        out = []
        for i, (paths, extra) in enumerate(queries):
            stdin = b"".join(p.encode("utf-8", "surrogateescape") + b"\0" for p in paths)
            argv = [sys.executable, "-I", "-B", "-c", NO_NET, os.path.join(root, *script.split("/")), "--suites"]
            try:
                p = subprocess.run(argv + extra + (["--old", os.path.join(d, "old")] if i == 0 and old is not None else []), cwd=root,
                                   env=env, input=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=PLANNER_TIMEOUT_S)
            except (OSError, subprocess.TimeoutExpired) as e:
                raise G.Infra("it did not run: %s" % e)
            out.append(planner_answer(p))
    return out


def planner_answer(p):
    """(suites, None) or (None, why) from one finished planner run; Infra when it failed or printed something else."""
    err = p.stderr.decode("utf-8", "replace").strip()
    if p.returncode != 0:
        raise G.Infra("it exits %d: %s" % (p.returncode, err[-200:] or "no message"))
    lines = [ln for ln in p.stdout.decode("utf-8", "replace").split("\n") if ln]
    if lines and lines[0].startswith("@full"):
        if len(lines) != 1:
            raise G.Infra("it printed @full and more lines")
        return None, lines[0][len("@full"):].strip() or "@full"
    bad = [ln for ln in lines if not SUITE_RE.fullmatch(ln)]
    if bad:
        raise G.Infra("it printed a line that is not a suite name: %r" % bad[0][:80])
    return set(lines), None


def raw_at(a, rel, ref):
    return B.api_raw("repos/%s/contents/%s?ref=%s" % (a.repo, urllib.parse.quote(rel, safe="/"), ref))


def merge_file(ours, base, theirs):
    """(rc, merged bytes) of `git merge-file -p <ours> <base> <theirs>` on three texts, outside any repository, with git's system
    and global config off: rc 0 clean, 1-127 the number of conflicts. No git, or git failing, is Infra."""
    git = shutil.which("git")
    if not git:
        raise G.Infra("no git on PATH for git merge-file")
    env = dict((k, v) for k, v in os.environ.items() if not k.startswith("GIT_"))
    with tempfile.TemporaryDirectory() as d:
        # no system or global config, and no repository found above the temp dir: nothing can set a merge option
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_CEILING_DIRECTORIES=os.path.dirname(d), LC_ALL="C")
        for name, text in (("ours", ours), ("base", base), ("theirs", theirs)):
            with open(os.path.join(d, name), "wb") as f:
                f.write(text.encode("utf-8", "surrogateescape"))
        try:
            p = subprocess.run([git, "merge-file", "-p", "ours", "base", "theirs"], cwd=d, env=env, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise G.Infra("git merge-file did not run: %s" % e)
    if not 0 <= p.returncode <= 127:
        raise G.Infra("git merge-file failed (rc %d): %s" % (p.returncode, p.stderr.decode("utf-8", "replace").strip()[:120]))
    return p.returncode, p.stdout


def test_merge(a, base_sha):
    """The SHA of GitHub's test merge of this PR when its parents are exactly [base tip, head], else Infra (stale, or none)."""
    m = (B.api("repos/%s/pulls/%s" % (a.repo, a.pr)) or {}).get("merge_commit_sha") or ""
    if not SHA_RE.fullmatch(m):
        raise G.Infra("GitHub has no test merge of this PR (merge_commit_sha %r)" % (m or None))
    parents = merge_parents(a, m)
    if parents != [base_sha, a.head]:
        raise G.Infra("GitHub's test merge %s has the parents %s, not the base tip and the head: it is stale, re-run once GitHub "
                      "has recomputed it" % (m[:12], ", ".join(str(x)[:12] for x in parents) or "none"))
    return m


def clean_shared(a, base_sha, cmp_, files, overlap, cfg, may=None, tm=None, no_tm=None):
    """([(path, detail)] accepted, [path (why)] refused, [why] could not tell) for the files both the base and the PR changed.
    Two independent merges must agree: git's own (`git merge-file` exits 0 on the three texts) and GitHub's test merge (the
    same bytes at a test merge whose parents are the base tip and the head), so a rename GitHub pairs differently, a merge
    attribute or another diff algorithm shows as a disagreement. A file added, removed or renamed on either side is refused
    outright: a 3-way merge of one path means nothing there. --behind auto passes `may` (the clean classes, instead of the
    --behind-ok-clean globs) and `tm` (the fresh test merge it already read; `no_tm`, the reason there is none, makes a file
    that passes the other checks `??` instead: the second opinion is missing)."""
    accepted, refused, unknown = [], [], []
    cand = [p for p in overlap if any(C.glob_match(g, p) for g in a.clean_globs)]
    if may is not None:
        cand = [p for p in overlap if may(p)]
    refused += [p for p in overlap if p not in cand]
    pr_by = dict((f.get("filename"), f) for f in files or [])
    pr_prev = set(f.get("previous_filename") for f in files or [] if f.get("previous_filename"))
    bfiles = cmp_.get("files") or []
    base_by = dict((f.get("filename"), f) for f in bfiles)
    base_prev = set(f.get("previous_filename") for f in bfiles if f.get("previous_filename"))
    todo = []
    for p in cand:
        side = [("the PR", pr_by, pr_prev), ("the base", base_by, base_prev)]
        bad = [(who, "a rename's source" if p in prev else (by.get(p) or {}).get("status") or "absent")
               for who, by, prev in side if p in prev or (by.get(p) or {}).get("status") != "modified"]
        if bad:
            refused.append("%s (%s; only a file both sides modify in place is merged)" % (
                p, ", ".join("%s in %s" % (st, who) for who, st in bad)))
        else:
            todo.append(p)
    if not todo:
        return accepted, refused, unknown
    if no_tm:
        return accepted, refused, unknown + ["%s: %s" % (p, no_tm) for p in todo]
    mb = ((cmp_.get("merge_base_commit") or {}).get("sha") or "").lower()
    if not SHA_RE.fullmatch(mb):
        return accepted, refused, unknown + ["the comparison names no merge base"]
    try:
        modes = base_modes(a, base_sha, todo)
        tm = tm or test_merge(a, base_sha)
    except G.Infra as e:
        return accepted, refused, unknown + [str(e)]
    led = cfg["current_state"]["path"]
    for p in todo:
        if modes.get(p) not in ("100644", "100755"):
            refused.append("%s (not a regular file at the base: mode %s)" % (p, modes.get(p)))
            continue
        try:
            texts = [raw_at(a, p, ref) for ref in (base_sha, mb, a.head, tm)]
        except G.Infra as e:
            unknown.append("%s: %s" % (p, e))
            continue
        if any(t is None for t in texts):
            unknown.append("%s: not found at one of base tip, merge base, head, test merge" % p)
            continue
        if any("\x00" in t or "\ufffd" in t for t in texts):
            refused.append("%s (not UTF-8 text)" % p)
            continue
        try:
            rc, merged = merge_file(texts[0], texts[1], texts[2])
        except G.Infra as e:
            unknown.append("%s: %s" % (p, e))
            continue
        if rc:
            refused.append("%s (git merge-file: %d conflict(s))" % (p, rc))
            continue
        if merged != texts[3].encode("utf-8", "surrogateescape"):
            refused.append("%s (GitHub's test merge %s holds other bytes than git merge-file)" % (p, tm[:12]))
            continue
        detail = "git merge-file clean, the same bytes as GitHub's test merge %s" % tm[:12]
        if p == led:
            prof = CS.profile_from_config(cfg)
            probs = CS.problems(merged, prof)
            if probs:
                refused.append("%s (the merged text fails the current-state check: %s)" % (
                    p, "; ".join(("line %d: %s" % (n, w)) if n else w for n, w in probs[:3])))
                continue
            detail += "; the merged current-state passes its check, %d of %d bytes" % (len(merged), prof["limits"]["bytes"])
        accepted.append((p, detail))
    return accepted, refused, unknown
