"""The command check: the kind of the change, then its rules."""
import os

from release_parts.domain.constants import BASE_DEFAULT, Bad, CHANGES, RELEASE_REF
from release_parts.domain.versions import plugins_touched
from release_parts.app.vcs import changed, git, resolve
from release_parts.app.manifests import check_no_versions, together_frozen
from release_parts.app.tags import read_tags
from release_parts.app.ordinary import judge_bootstrap, judge_ordinary
from release_parts.app.kinds import kind_of
from release_parts.app.judge import judge_back_merge, judge_fold, judge_hotfix, judge_release


def check(repo, given, public=""):
    base_ref = given or (("origin/" + os.environ["GITHUB_BASE_REF"]) if os.environ.get("GITHUB_BASE_REF") else BASE_DEFAULT)
    base = resolve(repo, base_ref)
    if base is None:
        if given:
            print("red: base ref %s does not resolve" % given)
            return 1
        return not_run("%s does not resolve" % base_ref)
    rc, out = git(repo, "merge-base", "HEAD", base)
    if rc != 0 or not out.strip():
        return not_run("HEAD and %s share no history (a shallow clone?)" % base_ref)
    mb = out.decode().strip()
    paths, added = changed(repo, mb)
    touched = plugins_touched(paths)
    bad, tags, joined, why = [], None, set(), []
    kind = kind_of(repo, base_ref, base, mb, why)
    for w in why:
        print("not a back-merge: " + w)
    if kind == "bootstrap":
        print("kind: bootstrap (the history of %s never held %s/README.md)" % (base_ref, CHANGES))
        for name in touched:
            try:
                judge_bootstrap(repo, base, base_ref, name, bad)
            except Bad as e:
                bad.append("plugin %s: %s" % (name, e))
    else:
        print({"hotfix": "kind: hotfix (into %s)",
               "back-merge": "kind: back-merge (%s brings " + RELEASE_REF + ")",
               "release": "kind: release (a released version moves against %s; only a release PR, skill `release`, moves one)",
               "fold": "kind: fold (pending change files join an unpublished released version against %s: release.py cut --fold)",
               "ordinary": "kind: ordinary (against %s)"}[kind] % base_ref)
        try:
            if kind == "hotfix":
                judge_hotfix(repo, base_ref, base, mb, paths, touched, bad)
            elif kind == "back-merge":
                judge_back_merge(repo, bad)
            elif kind == "release":
                tags = read_tags(public, kind, bad, repo)
                joined = judge_release(repo, base_ref, base, mb, paths, tags, bad)
            elif kind == "fold":
                tags = read_tags(public, kind, bad, repo)
                joined = judge_fold(repo, base_ref, base, mb, paths, public, tags, bad)
            else:
                judge_ordinary(repo, mb, paths, added, touched, bad)
            together_frozen(repo, mb, bad, joined)
        except Bad as e:
            bad.append(str(e))
        check_no_versions(repo, bad)
    for b in bad:
        print("red: " + b)
    if not bad and not touched:
        print("ok: no file under plugins/<name>/ changed against %s" % base_ref)
    return 1 if bad else 0


def not_run(why):
    if os.environ.get("GITHUB_ACTIONS"):
        print("red: the version check cannot run (%s), and in CI a check that did not run must not pass" % why)
        return 1
    print("version check not run: %s" % why)
    return 3
