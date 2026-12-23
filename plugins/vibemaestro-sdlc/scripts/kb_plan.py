#!/usr/bin/env python3
"""The multi-PR plan behind `kb.py plan status` and `kb.py check links`.

A plan (`kb/plans/<date>-<slug>.md`) is the one place a topic of two or more PRs is followed. It holds one row per PR in a
markdown table whose header names a row column and a link column (any other table is prose):

    | Row | Must be true | Acceptance | Depends on | Version | Model | Link |

    Row          a short id: letters, digits, `.`, `_`, `-` (`A`, `B1.1`, `13a`); `PR` is read as Row (older plans)
    Must be true one line; `Title` and `Delivers` are read as it (older plans)
    Depends on   row ids of the same plan, comma-separated; `—` for none
    Version      `<plugin> x.y.z`, comma-separated when the PR bumps several
    Current state @SHA   optional (the plan's recon; the header must hold `@`): one line ending in `@<sha>`, the `origin/main` it
                 was read at; `—` for none
    Shared files         optional: repo-root paths, `,` or `;` between them, that another row or an open PR touches too; `(merge main)` marks a row
                 that runs in parallel and merges main before it is ready
    Link         `#N` (a PR), `intent/<slug>` (a branch), `kb/intent/<file>.md` (an intent), `dropped: <reason>`, or `—`

The row is written before its PR is dispatched and is never edited for status. The work links ITSELF to the row: its intent (and
spec) carry `plan: kb/plans/<file>.md#<row id>` in the frontmatter, and its PR is the one whose head branch is
`intent/<intent file stem>`, or `intent/<key>-<slug>` when the intent's frontmatter says `key: <key>` (`issue.code`). A PR is linked to a row only by that or by the row's own Link cell, never by a mention of the row id in
its title or body. So parallel PRs of one plan never touch the plan file, and the status is read, not written.

plan status <plan> [--json]
    Each row's state from GitHub: planned · intent open (issue and its state) · PR open (number, head, draft or ready, CI) ·
    merged (number, merge commit) · dropped (reason). Drift: two PRs for one row; the row's version differs from the manifest at
    the merge commit; a dependency not merged while its dependant is open; a dropped row with a merged PR. Intents are read from
    the working tree, at each PR head on an `intent/*` branch, and on the local `origin/intent/*` refs (as of the last fetch); a
    commit missing from the local object store is read with `gh api`. A `planned` row gets a note when an open or merged PR's title
    names it as `(row <id>)` and nothing links them (the state does not change). Without `gh` or network: the rows as the file says, the
    GitHub part labelled `not checked (<reason>)`, rc 0. Read-only: no write, no `git fetch`.

check links [--base REF | --all]
    The links between kb/ intents, specs and plans: a `plan:` resolves (file and row id); a spec's `Intent:` path exists and that
    intent names the spec (frontmatter `spec:` or the path in its text), and the reverse; an intent and its spec agree on `plan:`;
    in a plan, row ids are unique and well formed, `Depends on` ids exist, every `kb/…md` path in the rows and in `## Decisions`
    exists (a `#<row>` anchor on a plan path must be a row), and an intent in a Link cell names that row. In a table with the recon
    columns: a Current state cell that is not `—` holds `@<7-40 hex>`, and two rows (not dropped) that share a file are ordered
    through `Depends on` (either way, transitively) or one of the two marks it `merge main`. A problem FAILS when its
    file or the file it points to changed against the merge base of REF (default `origin/HEAD`, else `origin/main`; the working
    tree and untracked kb/ files count); otherwise it is an `OLD` line. No base that resolves, or `--all`: every problem fails.

rc 0 done · 64 bad arguments · 65 check links failed · 66 the plan file cannot be read or has no row table.
Standard library only, Python 3.8+.
"""
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb_index  # noqa: E402
import sdlc_config  # noqa: E402

# The definitions that left this file live in kb_plan_parts/ (domain/: values and pure decisions, no input or output; app/:
# the rest), imported here under the names they had.
from kb_plan_parts.domain.plan_constants import (  # noqa: E402,F401
    COLUMNS, DECISIONS_RX, ROW_ID_RX, PLAN_REF_RX, KB_PATH_RX, RAW_REL_RX, MD_LINK_RX, PR_RX, PULL_RX, BRANCH_RX, VERSION_RX,
    SHA_RX, MERGE_MAIN_RX, DROPPED_RX, NONE_CELL, GH_TIMEOUT, PR_LIMIT)
PR_ARGS = ["pr", "list", "--state", "all", "--limit", str(PR_LIMIT), "--json",
           "number,state,headRefName,headRefOid,mergeCommit,isDraft,url,title,labels"]
from kb_plan_parts.domain.plan_constants import CI_FAIL  # noqa: E402,F401


# ── reading a plan ──────────────────────────────────────────────────────────────────────────────────
from kb_plan_parts.domain.table_cells import (  # noqa: E402,F401
    _cells, _plain, _header_word, _header_key, header_keys, _ids, _shared)
from kb_plan_parts.app.plan_text import (  # noqa: E402,F401
    kb_paths, parse_link, read_plan, read_plan_text, parse_plan_ref, _front)


# ── trust touches: what a row declares it changes in the trust layer (plan-approved merges, gates/merge_guard.py `touches`) ──
# the kinds a path touch may name: `other` is one exact path (and object) no gate judged otherwise, `test` test data by its path
# a touch a gate finds and names exactly, but no rule judges: each one used once, on a line of its own on the owner's card.
# `boundary`: a rendered object and one security-boundary word of it; `unjudged`: a rendered unit the gate names but cannot judge
# (its content unchecked). Both name the render root and the gate's object label, as risk-tier's trust-touches v2 block writes them.
TOUCH_ONCE_KINDS = ("boundary", "unjudged")
TOUCH_KINDS = ("script", "baton", "workflow", "rbac", "admission", "vault-policy", "config", "other", "test") + TOUCH_ONCE_KINDS
TOUCH_OBJECT_KINDS = ("rbac", "admission", "vault-policy")     # these name the rendered object <Kind>/<namespace or ->/<name>
# what judges a later PR, whatever a repository's config adds (judges): the floor, never covered by a plan signature
TOUCH_JUDGES = (".vibemaestro/sdlc.json", ".vibemaestro/risk-tier.yaml")
TOUCH_JUDGE_DIRS = (".vibemaestro/gates/",)
TOUCH_REPO_RX = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9_.-]+):(.+)$")
TOUCH_PATH_RX = re.compile(r"^[^\x00-\x20\x7f*?\[\]{}\\:]+$")             # exact: no glob, space, control or backslash
TOUCH_OBJECT_RX = re.compile(r"^[A-Za-z][A-Za-z0-9]*/(?:-|[a-z0-9][a-z0-9.-]*)/[A-Za-z0-9][A-Za-z0-9.:_-]*$")
TOUCH_OTHER_OBJECT_RX = re.compile(r"^[^\x00-\x20\x7f]+(?: [^\x00-\x20\x7f]+)?$")   # risk-tier's label `<group/Kind> <ns/name>` or a key
# `[<group>/]<Kind> [<namespace>/]<name>`, a boundary one then its word (the gate holds the closed list of words; a word it never
# writes covers nothing)
TOUCH_ONCE_OBJECT_RX = re.compile(r"^(?:[A-Za-z0-9.-]+/)?([A-Za-z][A-Za-z0-9]*) (?:[a-z0-9][a-z0-9.-]*/)?[A-Za-z0-9][A-Za-z0-9.:_-]*"
                                  r"( [a-z][a-z-]*)?$")
TOUCH_WORD_RX = re.compile(r"^[a-z][a-z-]*$")
TOUCH_RUN_RX = re.compile(r"^(?:kit|project):[a-z0-9][a-z0-9._-]*$")      # a reviewed baton: never user:, a session file or a kind:
TOUCH_RUNS_RX = re.compile(r"\sruns:\s*(\S*)\s*$")
TOUCH_PRS_RX = re.compile(r"^PRs:\s*(\S*)$")
TOUCH_AGAIN = "(signs again)"
TOUCH_COUNT_MAX = 20                                           # `PRs: <n>` and `runs: <n>`: 1 to this, 1 when absent
# a run touch's target (question 5 of the signing review, choice A): the fields a row names for these kit batons, each in its
# engine's own grammar (script_run.py's REPO_RE and SCRIPT_RE; vault_put's NAME_RE for the mount, SEGMENT_RE for each
# segment). The commit and the arguments are never a field. The rehearse of such a baton presents
# its target in one line `TARGET <field>=<value>...`, which the same grammar reads.
TARGET_SEG = r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}"
TARGET_FIELDS = {"repo": re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+/%s/%s\Z" % (TARGET_SEG, TARGET_SEG)),
                 "script": re.compile(r"%s(?:/%s){0,15}\Z" % (TARGET_SEG, TARGET_SEG)),
                 "path": re.compile(r"[a-z0-9][a-z0-9_-]{0,63}(?:/[A-Za-z0-9_][A-Za-z0-9_.-]*)*\Z")}
RUN_TARGETS = {"kit:script-run": ("repo", "script"), "kit:script-run-upload": ("repo", "script"),
               "kit:vault-put-text": ("path",), "kit:vault-put-file": ("path",), "kit:vault-put-random": ("path",)}
# a boundary run's target (question 6, choice B): a kit: run outside RUN_TARGETS whose Stops hold security-boundary may name
# fields of these names, each value in TARGET_FIELDS' grammar for its name, else one TARGET_SEG; which fields a baton must name is
# baton's PLAN_BOUNDARY_KITS, judged by its run_floor
TARGET_NAME_RX = re.compile(r"[a-z][a-z_]{0,31}\Z")
TARGET_ANY = re.compile(TARGET_SEG + r"\Z")
PLUGIN_DIR = ".claude-plugin"
# test data by its path (risk-tier's rule less what reads the content): no agent instruction file or directory, no secret-file name
TEST_DIRS = ("tests", "test")
TEST_AGENT_MD = ("claude", "agents", "agent", "gemini", "qwen", "crush", "skill")
TEST_AGENT_DIRS = ("skills", "agents", "commands", "rules", "prompts", "hooks")


def plugin_path(path):
    """True when a path has a `.claude-plugin` segment at any depth, its case ignored (and the trailing dots and spaces a Windows
    disk drops): a marketplace or plugin manifest, which chooses the code every machine installs. The floor."""
    return any(s.rstrip(" .").casefold() == PLUGIN_DIR for s in path.split("/"))


def test_data_path(path):
    """True when `path` is test data by its path alone: a directory segment exactly `tests` or `test`, no `templates` or `batons`
    one above it, no dot segment, not `*.sh`, Markdown or an agent file, not under an agent directory, not a secret-file name
    (as risk-tier's rule names them). Other test code is test data too, as risk-tier reads it. A path ending in `/` is a
    directory, read as a file directly inside it."""
    segs = (path + "x" if path.endswith("/") else path).split("/")
    low = [s.casefold() for s in segs]
    return (any(s in TEST_DIRS for s in segs[:-1]) and "templates" not in low[:-1] and "batons" not in low[:-1]
            and not any(s.startswith(".") for s in segs) and not low[-1].endswith((".sh", ".md", ".markdown", ".mdx"))
            and low[-1].split(".")[0] not in TEST_AGENT_MD and not any(s in TEST_AGENT_DIRS for s in low[:-1])
            and not any(".sops." in s or s.endswith(".sops") or "kubeconfig" in s for s in low))


def secret_touch(path, obj):
    """True when a touch names a secret, never declarable: its object label's Kind is `Secret` or ends in `Secret` (an ExternalSecret,
    a SealedSecret makes one; a SecretStore does not), or holds `sops`, case ignored; or its path has a secret-file name."""
    m = TOUCH_ONCE_OBJECT_RX.match(obj or "")
    kind = (m.group(1) if m else (obj or "").split(" ")[0].split("/")[-1]).casefold()
    low = [s.casefold() for s in (path or "").split("/")]
    return (kind.endswith("secret") or "sops" in kind or any(".sops." in s or s.endswith(".sops") or "kubeconfig" in s for s in low))


def parse_target(baton, words, want=None):
    """(target, problems) of the words that name a run's target, in a plan cell or a TARGET line: for a baton of RUN_TARGETS, or
    the fields `want` names, one `<field>=<value>` per field, each once, in its grammar (target {field: value}); for any other
    baton no word (target None)."""
    want = want or RUN_TARGETS.get(baton)
    if want is None:
        return None, ["%s names no target (only %s do)" % (baton, ", ".join(sorted(RUN_TARGETS)))] if words else []
    got, probs = {}, []
    for w in words:
        k, eq, v = w.partition("=")
        if not eq or k not in want:
            probs.append("%s is not a target field of %s (%s)" % (w, baton, " ".join("%s=" % f for f in want)))
        elif k in got:
            probs.append("the target field %s= is given twice" % k)
        elif not TARGET_FIELDS.get(k, TARGET_ANY).match(v) or k == "repo" and v.endswith(".git"):
            probs.append("the target field %s=%s is not in its engine's grammar" % (k, v))
        else:
            got[k] = v
    missing = [f for f in want if f not in got and not any(w.startswith(f + "=") for w in words)]
    if missing:
        probs.append("a run of %s names its target: %s missing" % (baton, " ".join("%s=" % f for f in missing)))
    return (None if probs else got), probs


def target_differs(declared, presented):
    """The first field (by name) of a declared target that a presented one does not match, else None: `path` a prefix by whole
    segments (a/b holds a/b and a/b/c, never a/bc), every other field equal."""
    for k in sorted(declared):
        d, p = declared[k], presented.get(k)
        if p is None or (p.split("/")[:len(d.split("/"))] != d.split("/") if k == "path" else p != d):
            return k
    return None


def _count(text, what):
    """(n, problem) of a `PRs:` or `runs:` value: 1 to TOUCH_COUNT_MAX."""
    ok = re.fullmatch(r"[1-9][0-9]?", text or "") and int(text) <= TOUCH_COUNT_MAX
    return (int(text), None) if ok else (None, "%s: a count of 1 to %d" % (what, TOUCH_COUNT_MAX))


def parse_cell(cell, repo):
    """({touches, prs}, problems) of a Trust touches cell: None for no cell (empty or `—`); {[], 1} for `none`; else one item per
    `;`, each a touch `<kind> [<owner/repo>:]<path> [<object>] [Stops: <words>]`, `run <kit:name or project:name> [<field>=<value>...]
    Stops: <words> [runs: <n>]` (the target parse_target reads, which a baton of RUN_TARGETS must name, and a kit: one whose Stops
    hold security-boundary may: a boundary run) or `PRs: <n>` (the row's PRs, 1 when absent); a touch may end in `(signs again)`. A touch is {kind, repo, path,
    object, stops, runs, again}: repo defaults to the plan's `repo`; stops None or the words as baton's stops_of joins them (sorted,
    `, `); object None, <Kind>/<namespace or ->/<name>, or for `other` the exact object of its finding; runs the count of a run
    touch, else None; a run touch also has target (None or parse_target's); a `test` path may end in `/` (every file under that directory); `boundary` and `unjudged` name a render
    root and the gate's object label (a boundary one with its word), never a secret (secret_touch), never twice in one cell. A path with a `.claude-plugin` segment is
    refused unless marked `(signs again)`. Which Stops words exist, and the rest of the floor, are baton's to judge."""
    p = (cell or "").replace("`", "").strip()                         # not _plain: a `*` is a glob here, never emphasis
    if p in ("", "—", "–", "-"):
        return None, []
    if p.lower() == "none":
        return {"touches": [], "prs": 1}, []
    out, probs, prs = [], [], None
    for raw in p.split(";"):
        t = raw.strip()
        again = t.endswith(TOUCH_AGAIN)
        t = t[:-len(TOUCH_AGAIN)].strip() if again else t
        pm = TOUCH_PRS_RX.match(t)
        if pm:
            n, why = _count(pm.group(1), "PRs")
            why = why or ("PRs is given twice" if prs is not None else "PRs takes no mark" if again else None)
            if why:
                probs.append("%s: %s" % (raw.strip(), why))
            prs = prs or n
            continue
        rm = TOUCH_RUNS_RX.search(t)
        if rm:
            t = t[:rm.start()]
        head, sep, words = t.partition("Stops:")
        ws = head.split()
        if not ws:
            probs.append("an empty touch in %r" % p)
            continue
        kind = ws[0]
        if kind not in TOUCH_KINDS + ("run",):
            probs.append("%s: the kind is none of %s" % (raw.strip(), ", ".join(TOUCH_KINDS + ("run",))))
            continue
        m = TOUCH_REPO_RX.match(ws[1]) if len(ws) > 1 and kind != "run" else None
        where, path = (m.group(1), m.group(2)) if m else (repo, ws[1] if len(ws) > 1 else "")
        obj = " ".join(ws[2:]) or None
        stops = sorted(set(w.strip() for w in words.split(",") if w.strip())) if sep else None
        runs, why, target = None, [], None
        if kind == "run":
            if not TOUCH_RUN_RX.match(path):
                why.append("a run touch names one kit: or project: baton, never a user: baton, a session file or a kind:")
            runs, w = _count(rm.group(1), "runs") if rm else (1, None)
            why += [w] if w else []
        elif rm:
            why.append("only a run touch names runs")
        segs = (path[:-1] if kind == "test" and path.endswith("/") else path).split("/")
        if kind != "run" and (not path or not TOUCH_PATH_RX.match(path) or path.startswith("/") or path == "-"
                              or any(s in ("", ".", "..") for s in segs)):
            why.append("the path is exact and relative: no glob, space, `:`, `.` or `..` part, never `-`")
        elif kind == "test" and not test_data_path(path):
            why.append("test names test data: a path under a `tests` or `test` directory (no templates, batons, dot or agent "
                       "directory above it; not *.sh, Markdown, an agent or a secret-file name), or such a directory ending in `/`")
        if kind in TOUCH_OBJECT_KINDS:
            if obj is None or not TOUCH_OBJECT_RX.match(obj):
                why.append("%s names one object <Kind>/<namespace or ->/<name>" % kind)
        elif kind == "other":
            if obj is not None and not TOUCH_OTHER_OBJECT_RX.match(obj):
                why.append("other names one path and at most one object (a rendered object's `<group/Kind> <ns/name>`, a key)")
        elif kind in TOUCH_ONCE_KINDS:
            om = TOUCH_ONCE_OBJECT_RX.match(obj or "")
            if not om or (om.group(2) is None) == (kind == "boundary"):
                why.append("%s names one render root and one object as the gate labels it, `<group/Kind> <namespace/name>`%s" % (
                    kind, " and its boundary word" if kind == "boundary" else ", no more"))
            elif secret_touch(path, obj):
                why.append("%s names a secret (a Kind Secret, ending in Secret or holding sops, or a secret-file path): never "
                           "declarable, the owner merges it" % kind)
            elif any(x["kind"] == kind and x["repo"].lower() == where.lower() and x["path"] == path and x["object"] == obj for x in out):
                why.append("declared twice: each %s touch is used once" % kind)
        elif kind == "run":
            bound = path.startswith("kit:") and path not in RUN_TARGETS and "security-boundary" in (stops or [])
            names = tuple(dict.fromkeys(w.partition("=")[0] for w in ws[2:] if TARGET_NAME_RX.match(w.partition("=")[0])))
            target, tw = parse_target(path, ws[2:], names if bound else None)
            why += tw
        elif obj is not None:
            why.append("only %s, %s and other name an object" % (", ".join(TOUCH_OBJECT_KINDS), ", ".join(TOUCH_ONCE_KINDS)))
        if (kind in ("baton", "run")) != (stops is not None) or (stops is not None and not (stops and all(TOUCH_WORD_RX.match(w) for w in stops))):
            why.append("a %s touch names its Stops: <words> (stop words, none%s)" % (kind, " or removed" if kind == "baton" else "")
                       if kind in ("baton", "run") else "only a baton or run touch names Stops")
        if kind != "run" and plugin_path(path) and not again:
            why.append("a .claude-plugin path is the floor (it chooses the code every machine installs): mark it %s" % TOUCH_AGAIN)
        if why:
            probs.append("%s: %s" % (raw.strip(), "; ".join(why)))
        else:
            out.append(dict({"kind": kind, "repo": where, "path": path, "object": obj, "stops": ", ".join(stops) if stops else None,
                             "runs": runs, "again": again}, **({"object": None, "target": target} if kind == "run" else {})))
    return {"touches": out, "prs": prs or 1}, probs


def parse_touches(cell, repo):
    """(touches, problems) of a Trust touches cell, as parse_cell reads it: touches None for no cell."""
    c, probs = parse_cell(cell, repo)
    return (c["touches"] if c is not None else None), probs


from kb_plan_parts.domain.table_cells import row_cells  # noqa: E402,F401
from kb_plan_parts.app.plan_text import plan_refs  # noqa: E402,F401


# a spec's acceptance criteria: the `## ` section `kb.py check spec` requires, by the name each language preset gives it
# shortcut: not a repo's own tokens.spec.criteria; read the plan repository's config when one renames it
CRITERIA_HEADINGS = tuple(sdlc_config.effective({"language": lang})["tokens"]["spec"]["criteria"] for lang in sdlc_config.LANGUAGES)


def criteria(text):
    """The numbered items of a spec's acceptance criteria section, each item's lines joined by one space; [] when none."""
    items, inside, fence = [], False, False
    for ln in text.split("\n"):
        if re.match(r"^\s*(```|~~~)", ln):                         # a heading inside a fence, anywhere, is an example
            fence = not fence
        h = None if fence else re.match(r"^##?\s+(.*?)(?:\s+#+)?\s*$", ln)
        if h:
            inside = ln.startswith("## ") and h.group(1).strip().casefold() in [c.casefold() for c in CRITERIA_HEADINGS]
            continue
        if not inside:
            continue
        m = None if fence else re.match(r"^ {0,3}\d+[.)]\s+(.*)$", ln)
        if m:
            items.append(m.group(1).strip())
        elif items and ln.strip():
            items[-1] += " " + ln.strip()
    return items


def touch_kind(path):
    """The kind of a changed path the merge guard denies, by a fixed table; `judges` and a `.claude-plugin` segment come first
    (the floor, whatever this says), and rbac, admission and vault-policy come only from a touch check's findings."""
    parents = [s.casefold() for s in path.split("/")[:-1]]          # a baton directory as signing-rules finds one
    if "batons" in parents or any(parents[i:i + 2] == ["templates", "baton-kinds"] for i in range(len(parents))):
        return "baton"
    if path.startswith((".github/workflows/", ".github/actions/")):
        return "workflow"
    if path.startswith(".vibemaestro/"):
        return "config"
    if path.endswith(".sh"):
        return "script"
    return "test" if test_data_path(path) else "other"


def judges(cfg):
    """The paths that judge a later PR under a repository's config (parsed, effective or as written; None for none): the config,
    each `external:` adapter, the planner's script and inputs, every merge.touch_inputs workflow and path, and TOUCH_JUDGES."""
    cfg = cfg if isinstance(cfg, dict) else {}
    m = cfg.get("merge") if isinstance(cfg.get("merge"), dict) else {}
    reg = (m.get("image_bump") or {}).get("registry") if isinstance(m.get("image_bump"), dict) else None
    out = set(TOUCH_JUDGES)
    for spec in ((cfg.get("ci") or {}).get("backend") if isinstance(cfg.get("ci"), dict) else None,
                 reg.get("backend") if isinstance(reg, dict) else None):
        if isinstance(spec, str) and spec.startswith("external:"):
            out.add(spec[len("external:"):])
    pl = m.get("planner") if isinstance(m.get("planner"), dict) else {}
    named = [pl.get("script")] + list(pl.get("inputs") or [])
    for v in (m.get("touch_inputs") or {}).values() if isinstance(m.get("touch_inputs"), dict) else ():
        if isinstance(v, dict):
            named += [v.get("workflow")] + list(v.get("paths") or [])
    return set(posixpath.normpath(p) for p in out.union(x for x in named if isinstance(x, str) and x))


def is_judge(path, judged):
    """True when `path` judges a later PR, its case ignored: a deny glob matches whatever the case, and a checkout on a
    case-insensitive disk reads `.vibemaestro/SDLC.json` as the config."""
    p = path.casefold()
    return p in set(j.casefold() for j in judged) or p.startswith(tuple(d.casefold() for d in TOUCH_JUDGE_DIRS))


# ── git and gh, read-only ───────────────────────────────────────────────────────────────────────────
from kb_plan_parts.app.vcs import _git, git_read_many, git_has  # noqa: E402,F401


class GitHub:
    """The read-only calls `plan status` makes. `reason` is set when GitHub cannot be read at all (no gh, or the PR list failed);
    `errors` lists every later call that failed, so a status read in part says so instead of passing for checked. `repo`
    (owner/name) reads that repository instead of the one at `root`; a JSON answer is read once per set of arguments."""

    def __init__(self, root, repo=None):
        self.root, self.reason, self.errors, self.calls, self.down = root, None, [], 0, False
        self.repo, self.memo = repo, {}
        self.gh = shutil.which("gh")
        if not self.gh:
            self.reason = "no gh on PATH"

    def _run(self, args):
        if self.reason or self.down:
            return None
        if self.repo:
            args = [a.replace("{owner}/{repo}", self.repo) for a in args] if args[0] == "api" else args[:2] + ["-R", self.repo] + args[2:]
        self.calls += 1
        env = {k: v for k, v in os.environ.items() if k not in ("GH_PAGER", "PAGER")}
        env["GH_PAGER"], env["NO_COLOR"] = "cat", "1"
        try:
            return subprocess.run([self.gh] + args, cwd=self.root, capture_output=True, text=True, timeout=GH_TIMEOUT, env=env)
        except (OSError, subprocess.SubprocessError) as e:
            self.down = True                      # one timeout is enough: every later call would wait as long
            self.errors.append("gh %s did not answer (%s); later calls skipped" % (" ".join(args[:2]), e.__class__.__name__))
            return None

    @staticmethod
    def _last(r):
        return (r.stderr.strip().splitlines() or ["rc %d" % r.returncode])[-1][:160]

    def json(self, args):
        """The parsed answer, or None with the failure in `errors`."""
        key = tuple(args)
        if key not in self.memo:
            self.memo[key] = self._json(args)
        return self.memo[key]

    def _json(self, args):
        r = self._run(args)
        if r is None:
            return None
        if r.returncode != 0:
            self.errors.append("gh %s: %s" % (" ".join(args[:2]), self._last(r)))
            return None
        try:
            return json.loads(r.stdout or "null")
        except ValueError:
            self.errors.append("gh %s returned no JSON" % " ".join(args[:2]))
            return None

    def file_at(self, sha, path):
        """(text, read): the text of `path` at commit `sha` through the contents API. A 404 is (None, True), the file is absent; any
        other failure is (None, False), recorded in `errors`."""
        r = self._run(["api", "repos/{owner}/{repo}/contents/%s?ref=%s" % (path, sha), "-H", "Accept: application/vnd.github.raw"])
        if r is None:
            return None, False
        if r.returncode == 0:
            return r.stdout, True
        if "HTTP 404" in r.stderr or "Not Found" in r.stderr:
            return None, True
        self.errors.append("gh api %s at %s: %s" % (path, sha[:7], self._last(r)))
        return None, False

    def tree(self, *dirs):
        """{path: text} of the files of each directory at the head of `repo`'s default branch, in one GraphQL call; None when it
        fails. A directory that does not exist reads as empty."""
        owner, name = self.repo.split("/", 1)
        q = "query($o:String!,$n:String!){repository(owner:$o,name:$n){%s}}" % " ".join(
            'd%d:object(expression:"HEAD:%s"){...on Tree{entries{name object{...on Blob{text}}}}}' % (i, d) for i, d in enumerate(dirs))
        got = self.json(["api", "graphql", "-f", "query=" + q, "-f", "o=" + owner, "-f", "n=" + name])
        repo = ((got or {}).get("data") or {}).get("repository")
        if repo is None:
            if got is not None:
                self.errors.append("gh api graphql: %s has no repository %s" % (" ".join(dirs), self.repo))
            return None
        return {"%s/%s" % (d, e["name"]): (e.get("object") or {}).get("text")
                for i, d in enumerate(dirs) for e in ((repo.get("d%d" % i) or {}).get("entries") or [])}


# ── plan status ─────────────────────────────────────────────────────────────────────────────────────
from kb_plan_parts.domain.branches import ci_state  # noqa: E402,F401
from kb_plan_parts.app.intents import local_intents  # noqa: E402,F401


# ── key branches (`issue.code`): `intent/<key>-<slug>` is the intent kb/intent/<date>-<slug>.md whose frontmatter says `key: <key>` ──
from kb_plan_parts.domain.branches import KEY_RX, KEY_BRANCH_RX, DATE_STEM_RX, branch_names, key_candidates  # noqa: E402,F401
from kb_plan_parts.app.intents import intent_of_branch, intent_names_at, manifest_version, gather_intents  # noqa: E402,F401


def status(root, rel, gh=None, src=None):
    """The status of the plan at `rel` as a dict (what `--json` prints), or None when it cannot be read. `src`: {path: text} of
    another repository's kb at its default branch (gh then reads that repository), in place of the working tree."""
    plan = read_plan(root, rel) if src is None else read_plan_text(src[rel], rel) if src.get(rel) is not None else None
    if plan is None:
        return None
    gh = gh or GitHub(root)

    prs = gh.json(PR_ARGS)
    if prs is None:
        gh.reason = gh.reason or (gh.errors[-1] if gh.errors else "gh pr list failed")
    elif len(prs) >= PR_LIMIT:
        gh.errors.append("the PR list is capped at %d: older PRs were not read" % PR_LIMIT)
    by_branch, by_num, slug = {}, {}, None
    for p in prs or []:
        by_num[p["number"]] = p
        by_branch.setdefault(p.get("headRefName") or "", []).append(p)
        m = re.match(r"https?://[^/]+/([^/]+/[^/]+)/pull/\d+", p.get("url") or "")
        slug = slug or (m.group(1).lower() if m else None)
    ci, ci_read = {}, True
    n_open = sum(1 for p in prs or [] if p["state"] == "OPEN")
    if n_open:
        got = gh.json(["pr", "list", "--state", "open", "--limit", "200", "--json", "number,statusCheckRollup"])
        ci_read = got is not None and len(got) < 200           # a missing PR's CI is `not checked`, never `none`
        if got is not None and len(got) >= 200:
            gh.errors.append("the open-PR CI list is capped at 200")
        for c in got or []:
            ci[c["number"]] = ci_state(c.get("statusCheckRollup"))

    intents = gather_intents(root, gh, prs, src)

    back = {}
    for p, fm in intents.items():
        ref = parse_plan_ref(fm.get("plan"))
        if ref and ref[0] == rel:
            back.setdefault(ref[1], []).append(p)

    checked = prs is not None
    res_rows, drift, notes, issue_cache = [], [], [], {}
    intent_of = {b: p for p, fm in sorted(intents.items()) for b in branch_names(p, fm)}
    for r in plan["rows"]:
        link = r["link"]
        linked = list(dict.fromkeys(link["intents"] + [intent_of.get(b[len("intent/"):], "kb/intent/%s.md" % b[len("intent/"):])
                                                       for b in link["branches"]] + back.get(r["id"], [])))
        row = {"id": r["id"], "line": r["line"], "must": r["must"], "depends": r["depends"],
               "version": ", ".join("%s %s" % v for v in r["versions"]), "model": r["model"],
               "intents": linked, "prs": [], "state": None, "notes": [],
               "current": r["current"], "shared": r["shared"], "merge_main": r["merge_main"],
               "jira": next((str(intents[p]["jira"]) for p in linked if p in intents and intents[p].get("jira")), None)}   # shown, never synced
        if not checked:
            row["state"] = "dropped" if link["dropped"] else "not checked"
            if link["dropped"]:
                row["reason"] = link["dropped"]
            row["prs"] = [{"number": n} for n in link["prs"]] + [{"number": n, "repo": o} for o, n in link["pulls"]]   # unverified
            res_rows.append(row)
            continue
        cands = {}
        for o, n in link["pulls"]:
            if slug and o == slug:
                link["prs"].append(n)
            else:
                row["notes"].append("a PR URL of another repository is not this row's PR: %s/pull/%d" % (o, n))
        for n in link["prs"]:
            if n in by_num:
                cands[n] = by_num[n]
            else:
                row["notes"].append("#%d is not a PR of this repository" % n)
        for p in linked:
            for b in branch_names(p, intents.get(p, {})):
                for pr in by_branch.get("intent/" + b, []):
                    cands[pr["number"]] = pr
        for p in back.get(r["id"], []):
            n = intents[p].get("pr")
            if n in by_num:
                cands[n] = by_num[n]
        merged = sorted((p for p in cands.values() if p["state"] == "MERGED"), key=lambda p: p["number"])
        opened = sorted((p for p in cands.values() if p["state"] == "OPEN"), key=lambda p: p["number"])
        for p in sorted(cands.values(), key=lambda p: p["number"]):
            row["prs"].append({"number": p["number"], "state": p["state"], "head": (p.get("headRefOid") or "")[:7],
                               "merge": ((p.get("mergeCommit") or {}).get("oid") or "")[:7], "draft": p.get("isDraft"),
                               "ci": ci.get(p["number"], "none" if ci_read else "not checked") if p["state"] == "OPEN" else None,
                               "url": p.get("url")})
            if p["state"] == "CLOSED":
                row["notes"].append("PR #%d closed unmerged" % p["number"])
        if link["dropped"]:
            row["state"], row["reason"] = "dropped", link["dropped"]
            if merged:
                drift.append("%s: dropped (%s) but PR #%d merged" % (r["id"], link["dropped"], merged[0]["number"]))
        elif merged:
            m = merged[-1]
            row.update(state="merged", pr=m["number"], merge=(m.get("mergeCommit") or {}).get("oid", ""))
            if len(merged) > 1:
                drift.append("%s: %d PRs merged for one row (%s)" % (r["id"], len(merged), ", ".join("#%d" % p["number"] for p in merged)))
            if opened:
                drift.append("%s: merged as #%d, and PR #%d is still open for it" % (r["id"], m["number"], opened[0]["number"]))
            got = []
            for name, want_v in r["versions"]:
                have = manifest_version(root, gh, row["merge"], name) if row["merge"] else None
                got.append({"plugin": name, "planned": want_v, "merged": have})
                if have is None:
                    row["notes"].append("%s version at the merge commit not checked (no manifest read)" % name)
                elif have != want_v:
                    drift.append("%s: planned %s %s, merged %s %s (#%d)" % (r["id"], name, want_v, name, have, m["number"]))
            row["versions"] = got
        elif opened:
            o = opened[-1]
            row.update(state="PR open", pr=o["number"], head=o.get("headRefOid", ""), draft=o.get("isDraft"),
                       ci=ci.get(o["number"], "none" if ci_read else "not checked"))
            if len(opened) > 1:
                drift.append("%s: %d PRs open for one row (%s)" % (r["id"], len(opened), ", ".join("#%d" % p["number"] for p in opened)))
        elif linked and any(p in intents for p in linked):
            row["state"] = "intent open"
            fm = intents[next(p for p in linked if p in intents)]
            num = str(fm.get("issue") or "").strip()
            if num.isdigit():
                if num not in issue_cache:
                    js = gh.json(["issue", "view", num, "--json", "state"])
                    issue_cache[num] = (js or {}).get("state", "not checked")
                row["issue"] = {"number": int(num), "state": issue_cache[num]}
                if issue_cache[num] == "CLOSED":
                    row["notes"].append("issue #%s is closed and no PR of the row merged" % num)
        else:
            row["state"] = "planned"
            if linked:
                row["notes"].append("linked intent not found: %s" % ", ".join(linked))
            # a hint, never a state: the title of an open or merged PR that names this row as `(row <id>)`, a row nothing links to
            title_rx = re.compile(r"\(row %s\)" % re.escape(r["id"]), re.I)
            for p in sorted(prs, key=lambda p: p["number"]):
                if p["state"] in ("OPEN", "MERGED") and title_rx.search(p.get("title") or ""):
                    row["notes"].append("PR #%d (%s) has a title that names this row, but the row does not link it: write its number in the Link cell"
                                        % (p["number"], p["state"].lower()))
        if len(back.get(r["id"], [])) > 1:
            row["notes"].append("%d intents name this row: %s" % (len(back[r["id"]]), ", ".join(back[r["id"]])))
        res_rows.append(row)

    if checked:
        st = {x["id"]: x["state"] for x in res_rows}
        for x in res_rows:
            if x["state"] in ("intent open", "PR open"):
                for d in x["depends"]:
                    if d not in st:
                        drift.append("%s depends on %s, which is not a row of this plan" % (x["id"], d))
                    elif st[d] != "merged":
                        drift.append("%s is %s but its dependency %s is %s" % (x["id"], x["state"], d, st[d]))
    for line, msg in plan["problems"]:
        notes.append("line %d: %s" % (line, msg))
    return {"plan": rel, "rows": res_rows, "drift": drift, "notes": notes, "tables": plan["tables"],
            "github": ("not checked (%s)" % gh.reason if not checked else "checked (%d PRs read)" % len(prs) if not gh.errors
                       else "partly checked (%d PRs read; %d call(s) failed: %s)" % (len(prs), len(gh.errors), gh.errors[0])),
            "github_errors": list(gh.errors),
            "github_checked": checked}


from kb_plan_parts.app.report import render  # noqa: E402,F401


# ── check links ─────────────────────────────────────────────────────────────────────────────────────
from kb_plan_parts.app.links import _read, _docs, link_problems, check_links  # noqa: E402,F401
from kb_plan_parts.domain.table_cells import _line_of  # noqa: E402,F401
from kb_plan_parts.app.vcs import merge_base, changed_files  # noqa: E402,F401


# ── command line (called by kb.py) ──────────────────────────────────────────────────────────────────
from kb_plan_parts.domain.plan_constants import USAGE  # noqa: E402,F401


def main(root, cmd, args, trace=None, guard=None):
    if cmd == "plan":
        if not args or args[0] != "status":
            return kb_index._die("usage: " + USAGE, 64)
        pos = [a for a in args[1:] if a != "--json"]
        if len(pos) != 1 or any(a.startswith("--") and a != "--json" for a in args[1:]):
            return kb_index._die("usage: " + USAGE, 64)
        full = os.path.realpath(pos[0] if os.path.isabs(pos[0]) else os.path.join(os.getcwd(), pos[0]))
        rel = os.path.relpath(full, root).replace(os.sep, "/")
        st = status(root, rel)
        if st is None:
            return kb_index._die("cannot read %s" % pos[0], 66)
        if not st["tables"]:
            return kb_index._die("%s has no row table (a header with Row and Link columns)" % rel, 66)
        sys.stdout.write((json.dumps(st, ensure_ascii=False, indent=1) if "--json" in args else render(st)) + "\n")
        return 0
    if cmd == "links":
        base, all_, i = None, False, 0
        while i < len(args):
            if args[i] == "--all":
                all_, i = True, i + 1
            elif args[i] == "--base" and i + 1 < len(args):
                base, i = args[i + 1], i + 2
            else:
                return kb_index._die("usage: " + USAGE, 64)
        if all_ and base:
            return kb_index._die("--base and --all exclude each other (usage: %s)" % USAGE, 64)
        return check_links(root, base, all_, trace, guard)
    return kb_index._die("usage: " + USAGE, 64)
