"""The command line: the parser, the line a run says, the globs and the docs class it accepts."""
import argparse
import posixpath
import re
import sdlc_config as C
import sys

from merge_guard_parts.domain.constants import AGENT_DIRS, AGENT_MD, DOC_ROOTS_REFUSED, REPO_RE, SHA_RE, Usage
from merge_guard_parts.domain.shapes import branch_ok, docs_only


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Usage(message)


def say(msg, out=None):
    (out or sys.stdout).write(msg + "\n")
    (out or sys.stdout).flush()


def globs_of(text, where):
    out = []
    for g in text:
        if not C.glob_ok(g):
            raise Usage("%s: %r %s" % (where, g, C.GLOB_RULE))
        out.append(g)
    return out


def doc_path(p, cfg=None):
    """True when the path `p` is in the docs class of --behind auto: Markdown outside the test, plugin, CI and config trees (the
    rule a --behind-ok-clean glob follows, applied to a path), in no dot-directory (.claude/, .github/, …), no directory that
    holds agent instructions (skills/, rules/, …, and `rules.dirs` of the config) and not a file an agent loads as instructions
    (CLAUDE.md, AGENTS.md, SKILL.md, …): those are read as orders, not as text."""
    segs, low = p.split("/"), p.lower()
    dirs = [posixpath.normpath(d).lower() for d in ((cfg or {}).get("rules") or {}).get("dirs") or []]   # ./ops is ops, . is all
    return (p.endswith(".md") and segs[0].lower() not in DOC_ROOTS_REFUSED and not any(s.startswith(".") for s in segs)
            and segs[-1].lower().split(".")[0] not in AGENT_MD and not any(s.lower() in AGENT_DIRS for s in segs[:-1])
            and not any(d == "." or low.startswith(d + "/") for d in dirs))


def make_parser():
    p = Parser(prog="merge_guard.py", allow_abbrev=False, add_help=False, description="The guarded merge (dry run unless --merge).")
    p.add_argument("--repo", required=True)
    p.add_argument("--pr", required=True)
    p.add_argument("--head", required=True)
    p.add_argument("--brief", action="append", default=[])
    p.add_argument("--allow", action="append", default=[])
    p.add_argument("--base")
    p.add_argument("--accept", action="append", default=[])
    p.add_argument("--behind-ok", action="append", default=[], dest="behind_ok")
    p.add_argument("--behind-ok-clean", action="append", default=[], dest="behind_ok_clean")
    p.add_argument("--behind", dest="behind_mode")
    p.add_argument("--require-image", dest="require_image")
    p.add_argument("--image-bump", action="store_true", dest="image_bump")
    p.add_argument("--admin", action="store_true")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--merge", action="store_true")
    mode.add_argument("--status", action="store_true")
    p.add_argument("--expect-plan", dest="expect_plan")
    return p


def parse(argv):
    a = make_parser().parse_args(argv)
    if not REPO_RE.fullmatch(a.repo):
        raise Usage("--repo must be <owner>/<name>, got %r" % a.repo)
    if not re.fullmatch(r"[1-9][0-9]{0,9}", a.pr):
        raise Usage("--pr must be a pull request number, got %r" % a.pr)
    a.head = a.head.lower()
    if not SHA_RE.fullmatch(a.head):
        raise Usage("--head must be the full commit SHA the worker reported (40 or 64 hex digits): a short prefix can be "
                    "matched by another commit, got %r" % a.head)
    if a.base is not None and not branch_ok(a.base):
        raise Usage("--base must be a branch name, got %r" % a.base)
    if a.status:
        return a
    a.expected = None
    if a.expect_plan is not None:
        if not a.merge:
            raise Usage("--expect-plan goes with --merge (it is the plan the merge must still have)")
        try:
            with open(a.expect_plan, encoding="utf-8") as fh:
                a.expected = [ln for ln in fh.read().split("\n") if ln]
        except (OSError, UnicodeDecodeError) as e:
            raise Usage("--expect-plan %s cannot be read as UTF-8 text: %s" % (a.expect_plan, getattr(e, "strerror", None) or e))
    allowed = []
    for f in a.brief:
        try:
            with open(f, encoding="utf-8") as fh:
                lines = [ln.strip() for ln in fh.read().split("\n")]
        except (OSError, UnicodeDecodeError) as e:
            raise Usage("--brief %s cannot be read as UTF-8 text: %s" % (f, getattr(e, "strerror", None) or e))
        allowed += globs_of([ln for ln in lines if ln and not ln.startswith("#")], "--brief %s" % f)
    for v in a.allow:
        allowed += globs_of([g.strip() for g in v.split(",") if g.strip()], "--allow")
    if not allowed:
        raise Usage("give the brief's scope: --brief <file> (one glob per line) or --allow <glob,glob>")
    a.allowed = sorted(set(allowed))
    for r in a.accept:
        check, sep, prefix = r.partition(":")
        if not sep or not check or not prefix.strip():
            raise Usage("--accept takes '<check>:<step prefix>', got %r" % r)
    a.behind_globs = []
    for v in a.behind_ok:
        a.behind_globs += globs_of([g.strip() for g in v.split(",") if g.strip()], "--behind-ok")
    a.clean_globs = []
    for v in a.behind_ok_clean:
        for g in globs_of([g.strip() for g in v.split(",") if g.strip()], "--behind-ok-clean"):
            why = docs_only(g)
            if why:
                raise Usage("--behind-ok-clean %r is not a docs glob: %s" % (g, why))
            a.clean_globs.append(g)
    if a.behind_mode is not None and a.behind_mode != "auto":
        raise Usage("--behind takes auto, got %r" % a.behind_mode)
    a.auto = a.behind_mode == "auto"
    if a.auto and (a.behind_globs or a.clean_globs):
        raise Usage("--behind auto decides a behind PR by itself: it does not go with --behind-ok or --behind-ok-clean")
    if a.require_image is not None and not a.require_image.strip():
        raise Usage("--require-image takes a tag or a full image reference")
    return a
