#!/usr/bin/env python3
"""GitHub issue, comment and pull-request writes from one JSON spec, run as the kit baton kit:gh-write.

    gh_write.py --spec <file>                                  plan: conditions, one `op-plan:` line per op, `PLAN-COUNT <n>`
    gh_write.py --spec <file> --do <i> --expect-plan <file>    run op i, only when its plan line is line i of the signed plan
    gh_write.py --spec <file> --postcheck                      every op of the open run, read back by number, byte for byte
    gh_write.py --spec <file> --undo-plan                      one `undo-step: <i> …` line per op of the open run to undo
    gh_write.py --spec <file> --undo-step <i>                  undo op i, only while the live state is still the run's
    gh_write.py --spec <file> --recover [--do <k> --expect-plan <file> | --postcheck | --undo-plan]
                                                               the undo of a run left open (interrupted, or an undo that failed),
                                                               as a plan of its own: one `op-plan:` line per undo step

The plan mode is a read. It prints one condition line per check (`ok`, `FAIL`) and, when all hold, the plan. Every plan line
carries the sha256 of the spec file, so a signature over the plan binds the spec, and through its pins each body file.

Spec (JSON): {"gh-write": 1, "ops": [op, ...]}, 1 to 20 ops. Each op has `op` and `repo` (owner/name) and only the keys of its
kind:
  issue-create   title, body, marker [labels, id, infra]
  issue-comment  issue (a number, or "@<id>" of an earlier issue-create in the same repo), body, marker [closed_ok]
  comment-edit   comment (its id), body
  issue-edit     issue, title and/or body
  issue-labels   issue (an issue or a pull request number), add and/or remove (each at most 10 distinct names)
  pr-body-edit   pr, body
  issue-reopen   issue
  issue-close    issue, reason (completed | not_planned) [comment, or comment_file with sha256, and marker: a closing comment]
  pr-close       pr, head (the full 40-hex head SHA the PR must still have)
  pr-ready       pr, head: a draft pull request, open at that head, marked ready for review
  pr-create      base, branch, head, title, draft, body: a pull request from the existing branch of the same repository, open
                 at the head SHA, into base; refused while an open pull request from that branch into base exists
  file-pr        base, branch, path, content_file, content_sha256, title, draft, body: one file added, or replacing the
                 regular file at the path on base, proposed as a pull request: a new branch at base's tip with one commit
                 (author and committer the viewer's GitHub noreply address, never an e-mail of the account; a replaced file
                 keeps its mode), then the pull request. The plan line names base's tip, what the path holds there (`replaces
                 blob <sha> mode <mode>` or `replaces none`) and the author, so a base or file that moved since signing refuses
                 the op; a directory, a link, a submodule, content equal to the file, and a path under .github/workflows or
                 .github/actions (a workflow definition; any other file runs in CI as on a branch the session pushes) or under
                 .claude (Claude Code's project settings) are refused
A branch name is letters, digits and `._/-`: no `..`, no empty component, none that starts with `.` or ends in `.lock` or `.`,
no leading `-`, and none git reserves (HEAD, *_HEAD, AUTO_MERGE, BISECT_EXPECTED_REV, a first component refs, heads,
tags or remotes, 40 hex); a path is
segments of letters, digits and `._-`, no `.` or `..` segment and no `.git` segment. `content_file` is read like `body_file` and
pinned by `content_sha256` (at most 1 MiB, any bytes). `draft` is true or false, so the plan line says which.
A body is `body` (inline, pinned by the spec's own sha256) or `body_file` (inside the spec's directory, links resolved) with
`sha256` (of the file's bytes). `{{issue:<id>}}` in a body becomes `owner/name#N` of that earlier create when the op runs.
The posted body is the text with ONE final newline removed, if it has one (posted_body, the only place that handles it); the
post-check compares the live body with exactly those bytes. A marker is a string the body holds and no other op's body holds;
the plan refuses a create when an issue of the viewer already holds it, and a comment when a comment on the target already
holds it. The issue kinds (edit, reopen, close) refuse a pull request; a comment on one is fine; pr-close closes only a pull request,
open, whose head is still the pinned SHA (its plan line names it), and its undo reopens it only while it is closed, not merged,
and closed by the viewer (its `closed_by`), so a close by someone else after the run stays.
pr-ready's undo turns the pull request back into a draft while it is open, ready and still at the pinned head. pr-create's and
file-pr's undo closes the pull request the run opened while it is open, not merged and at the head the run gave it (a closed
pull request stays in the history). file-pr's branch stays: this baton never deletes, so while the branch is there its undo
names it and fails (the run ends with rc 5 and the owner, who may delete a branch, is told); once the branch is gone it holds.
issue-comment, issue-edit, issue-close, pr-body-edit and pr-close refuse a closed issue or a closed or merged pull request, except an issue-comment with `"closed_ok": true`: it passes there, and its plan line says
`on a closed target (closed_ok)`, so the signed plan and the baton log show it (a measured result posted after an auto-close or a merge).

An issue-close with a `comment` (read like a body, pinned the same way) and its `marker` posts the comment first and closes after it,
in one op: the plan line carries the comment's digest, the post-check reads both, and the undo retracts the comment (an edit, as
for issue-comment, never a deletion) and reopens the issue, only while the comment holds the posted body (or its retraction) and
the issue is closed as the run closed it (or already open); if either changed since the run, both are left alone (rc 5).

An issue-create with `"infra": true` asks for infrastructure help (runners, CI variables, secrets, a cluster…): its body holds
exactly one line `Infra: blocked: <what> · tried: <what>` (refused otherwise), and under `infra.label` of the config of the
repository the run stands in, the issue gets that label when op.repo has it, else its title starts with `[<label>] `; the
label is never created. The plan line names the title and labels the issue gets. infra.label unset: nothing is added.

issue-labels sets the labels of an existing issue or pull request to the live set less `remove` plus `add`, in one PATCH of
`labels` alone (the issues-labels endpoints would be a POST and a DELETE per name: two writes, and the engine has no DELETE).
Every name in `add` must exist in the repository (this op never creates a label, as issue-create never does), and the plan
refuses an op that changes nothing. The plan line names the before set and the after set, so a signature binds both and a
label someone changed since refuses the run. Its undo puts the before set back only while the live set is still the after
set, and only when each label it would put back is still in the repository; otherwise it names the labels it leaves (rc 5).
The one PATCH replaces the set, so a label someone adds between the run step's read and the PATCH is lost: the same few
milliseconds as any read-then-write here, and the plan line has refused every earlier change.

The scope fence: a deletion (`refuse-delete`), a repository creation (`refuse-repo-create`), an unknown kind or key, and a spec
that breaks the rules above are misuse (rc 64), refused before any call. A repository that is not private, or is internal
(`refuse-public`), fails the condition `private`, read at plan time and again inside each run step. Every `gh` call goes
through api(), which allows only GET reads, two GraphQL reads (VIEWER_QUERY: the login, which `GET user` refuses a GitHub App
installation token with HTTP 403; VIEWER_ID_QUERY: the login and its id, for file-pr's noreply address), two GraphQL
mutations (a pull request marked ready, or back to draft, by its node id), seven POSTs (an issue, a comment, a pull request,
and file-pr's blob, tree, commit and branch ref under refs/heads/) and three PATCHes (an issue, a comment, a pull request's body
or state), each with its own set of fields; anything else raises before `gh` runs. No call moves or deletes a ref.

The journal of a run, $XDG_STATE_HOME/vibemaestro/gh-write/<spec sha256>.json (else ~/.local/state/…), mode 0600, is created
atomically by op 1 and names the spec file's real path and a run id. It holds each op's before-state, saved before its write,
and what the write returned, or that GitHub refused it (an HTTP 4xx: nothing landed). It is `open` until a post-check passes
(`done`) or an undo ends (`undone`). The post-check and the undo find the run by the spec file's path, not by its current bytes,
so an edit of the spec during a run cannot hide the run from its undo. An open run of the same spec bytes or of the same spec
file fails the condition `journal`; `--recover` undoes it.

Exit codes: 0 every condition holds, or the step did what it said; 1 a condition fails (each named), a run step refuses (the
signed plan differs, the world moved, the journal), the post-check differs, or an undo step left a state alone (it changed
since the run, or a write may have landed and cannot be found); 2 could not conclude (a `gh` error, output that is not JSON,
the journal); 64 misuse (the spec breaks a rule, bad arguments).

Standard library only, Python 3.8+.
"""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse

sys.dont_write_bytecode = True
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import gate_common as G  # noqa: E402  (puts the loader's directory on the path)
from backends import json_values  # noqa: E402

# The definitions that left this file live in gh_write_parts/ (domain/: values and pure decisions, no input or output; app/:
# the rest), imported here under the names they had.
from gh_write_parts.domain.constants import (  # noqa: E402,F401
    OK, FAIL, INFRA, USAGE, GH_TIMEOUT_S, MAX_OPS, MAX_BODY, MAX_FILE, ARCHIVED_KEPT, KINDS, BODY_KEYS, BODY_KEYS_CLOSE,
    REPO_RE, ID_RE, TOKEN_RE, SHA_RE, HEAD_RE, CONTROL, BRANCH_RE, SEGMENT_RE, FENCED_DIRS, GIT_NAMES, FILE_MODES,
    NOREPLY_HOST, RETRACTED, REASONS, CLOSE_REASONS)
from gh_write_parts.app.common import say  # noqa: E402,F401
from gh_write_parts.domain.shapes import sha256  # noqa: E402,F401


class Refuse(Exception):
    """The spec breaks a rule: misuse, refused before any call."""
    def __init__(self, name, msg):
        Exception.__init__(self, "%s: %s" % (name, msg))
        self.name = name


from gh_write_parts.app.failures import Stop, NotFound, Rejected  # noqa: E402,F401


# ── the one door to GitHub ─────────────────────────────────────────────────────────────────────────────────────────────────────
from gh_write_parts.domain.constants import (  # noqa: E402,F401
    _R, WRITES, READS, VIEWER_QUERY, VIEWER_ID_QUERY, READY_MUTATION, DRAFT_MUTATION)
from gh_write_parts.domain.shapes import allowed, values_ok  # noqa: E402,F401
from gh_write_parts.app.github import api, get  # noqa: E402,F401


# ── the spec ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _pairs(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise Refuse("refuse-spec", "the key %r is given twice in one object" % k)
        d[k] = v
    return d


from gh_write_parts.domain.shapes import posted_body, branch_ok, path_ok, fence_open_at_end, same_repo  # noqa: E402,F401


def label_list(i, key, names):
    """A list of at most 10 distinct label names, 1 to 50 characters each: issue-create's `labels`, issue-labels' `add` and `remove`."""
    if not isinstance(names, list) or len(names) > 10 or any(
            not isinstance(x, str) or not 1 <= len(x) <= 50 or CONTROL.search(x) for x in names) or len(set(names)) != len(names):
        raise Refuse("refuse-spec", "op %d: %s is a list of at most 10 distinct names, 1 to 50 characters each" % (i, key))
    return names


from gh_write_parts.app.github import label_names, label_sets  # noqa: E402,F401


class Op:
    def __init__(self, i, d, spec_dir, creates):
        self.i, self.raw = i, d
        if not isinstance(d, dict):
            raise Refuse("refuse-spec", "op %d is not an object" % i)
        kind = d.get("op")
        if not isinstance(kind, str):
            raise Refuse("refuse-spec", "op %d has no `op`" % i)
        low = kind.lower()
        if "delete" in low or "remove" in low:
            raise Refuse("refuse-delete", "op %d is %r: this baton never deletes; a deletion is hand-written and owner-signed" % (i, kind))
        if re.search(r"repo", low) and "create" in low:
            raise Refuse("refuse-repo-create", "op %d is %r: this baton never creates a repository" % (i, kind))
        if kind not in KINDS:
            raise Refuse("refuse-unknown-op", "op %d is %r; the kinds are %s" % (i, kind, ", ".join(sorted(KINDS))))
        self.kind = kind
        req, opt, body = KINDS[kind]
        self.bkey, self.fkey = ("comment", "comment_file") if kind == "issue-close" else ("body", "body_file")
        allowed_keys = {"op", "repo"} | req | opt | ((BODY_KEYS_CLOSE if kind == "issue-close" else BODY_KEYS) if body is not False else set())
        extra = sorted(set(d) - allowed_keys)
        if extra:
            raise Refuse("refuse-unknown-key", "op %d (%s) has %s; it takes %s" % (i, kind, ", ".join(extra), ", ".join(sorted(allowed_keys))))
        missing = sorted(req - set(d))
        if missing:
            raise Refuse("refuse-spec", "op %d (%s) needs %s" % (i, kind, ", ".join(missing)))
        repo = d.get("repo")
        if not isinstance(repo, str) or not REPO_RE.fullmatch(repo) or any(p in (".", "..") for p in repo.split("/")):
            raise Refuse("refuse-spec", "op %d: repo %r is not owner/name" % (i, repo))
        self.repo = repo
        self.id = d.get("id")
        if self.id is not None and (not isinstance(self.id, str) or not ID_RE.fullmatch(self.id)):
            raise Refuse("refuse-spec", "op %d: id %r is not lower-case letters, digits and '-' (at most 32)" % (i, self.id))
        self.title = d.get("title")
        if self.title is not None and (not isinstance(self.title, str) or not 1 <= len(self.title) <= 256
                                       or CONTROL.search(self.title)):
            raise Refuse("refuse-spec", "op %d: a title is 1 to 256 characters with no control character" % i)
        self.labels, self.add, self.remove = (label_list(i, k, d.get(k, [])) for k in ("labels", "add", "remove"))
        if kind == "issue-labels":
            if not (self.add or self.remove):
                raise Refuse("refuse-spec", "op %d (issue-labels) changes nothing: give names in add or remove" % i)
            both = {x.lower() for x in self.add} & {x.lower() for x in self.remove}
            if both:
                raise Refuse("refuse-spec", "op %d (issue-labels): %s is in add and in remove" % (i, ", ".join(sorted(both))))
        self.marker = d.get("marker")
        if self.marker is not None and (not isinstance(self.marker, str) or not 4 <= len(self.marker) <= 200
                                        or CONTROL.search(self.marker)):
            raise Refuse("refuse-spec", "op %d: a marker is 4 to 200 characters with no control character" % i)
        self.closed_ok = d.get("closed_ok", False)
        if not isinstance(self.closed_ok, bool):
            raise Refuse("refuse-spec", "op %d: closed_ok is true or false" % i)
        self.reason = d.get("reason")
        if kind == "issue-close" and self.reason not in REASONS:
            raise Refuse("refuse-spec", "op %d: reason is completed or not_planned" % i)
        self.head = d.get("head")
        if kind in ("pr-close", "pr-ready", "pr-create") and (not isinstance(self.head, str) or not HEAD_RE.fullmatch(self.head)):
            raise Refuse("refuse-spec", "op %d: head is the pull request's full head SHA, 40 lower-case hex digits" % i)
        self.base, self.branch = d.get("base"), d.get("branch")
        for k in ("base", "branch"):
            if k in d and not branch_ok(d[k]):
                raise Refuse("refuse-spec", "op %d: %s %r is not a branch name this op writes (letters, digits and ._/-; no '..', "
                             "no empty component, none starting with '.' or ending in '.lock' or '.', no leading '-', not HEAD "
                             "or *_HEAD, not under refs/, heads/, tags/ or remotes/, not 40 hex)" % (i, k, d[k]))
        if self.base is not None and self.base == self.branch:
            raise Refuse("refuse-spec", "op %d: branch and base are the same branch" % i)
        self.draft = d.get("draft")
        if "draft" in d and not isinstance(self.draft, bool):
            raise Refuse("refuse-spec", "op %d: draft is true or false" % i)
        self.path, self.content, self.content_pin = d.get("path"), None, None
        if kind == "file-pr":
            self.path = self.read_path(d)
            self.content, self.content_pin = self.read_content(d, spec_dir)
        self.number, self.ref = None, None
        key = {"comment-edit": "comment", "pr-body-edit": "pr", "pr-close": "pr", "pr-ready": "pr"}.get(kind, "issue")
        if key in d:
            v = d[key]
            if isinstance(v, str) and v.startswith("@") and kind == "issue-comment":
                ref = v[1:]
                if ref not in creates:
                    raise Refuse("refuse-ref", "op %d: %s is not the id of an earlier issue-create" % (i, v))
                if creates[ref].repo != repo:
                    raise Refuse("refuse-ref", "op %d: %s was created in %s, not in %s" % (i, v, creates[ref].repo, repo))
                self.ref = ref
            elif isinstance(v, int) and not isinstance(v, bool) and v > 0:
                self.number = v
            else:
                raise Refuse("refuse-spec", "op %d: %s %r is not a positive number%s" % (
                    i, key, v, " or @<id>" if kind == "issue-comment" else ""))
        self.template, self.pin = None, None
        bkey, fkey = self.bkey, self.fkey
        has = [k for k in (bkey, fkey) if k in d]
        if body is True and len(has) != 1 or body is None and len(has) > 1:
            raise Refuse("refuse-body", "op %d (%s): give %s one of %s and %s" % (i, kind, "exactly" if body else "at most", bkey, fkey))
        if "sha256" in d and fkey not in d:
            raise Refuse("refuse-body", "op %d: sha256 pins a %s" % (i, fkey))
        if bkey in d:
            if not isinstance(d[bkey], str):
                raise Refuse("refuse-body", "op %d: %s is a string" % (i, bkey))
            self.template = d[bkey]
        elif fkey in d:
            self.template = self.read_body(d, spec_dir)
        if self.template is not None:
            if "\x00" in self.template or "\r" in self.template:
                raise Refuse("refuse-body", "op %d: a body holds no NUL and no CR" % i)
            if len(posted_body(self.template)) > MAX_BODY:
                raise Refuse("refuse-body", "op %d: a body is at most %d characters" % (i, MAX_BODY))
            for t in TOKEN_RE.findall(self.template):
                if t not in creates:
                    raise Refuse("refuse-ref", "op %d: {{issue:%s}} names no earlier issue-create" % (i, t))
        if kind == "issue-close" and (self.template is None) != (self.marker is None):
            raise Refuse("refuse-spec", "op %d (issue-close): a comment and its marker go together" % i)
        if kind == "issue-edit" and self.title is None and self.template is None:
            raise Refuse("refuse-spec", "op %d (issue-edit) changes nothing: give a title or a body" % i)
        self.fence_open = self.template is not None and fence_open_at_end(self.template)
        self.infra, self.marked = d.get("infra", False), (self.title, self.labels)
        if not isinstance(self.infra, bool):
            raise Refuse("refuse-spec", "op %d: infra is true or false" % i)
        why = self.infra and G.sdlc_config.infra_problem(self.template)
        if why:
            raise Refuse("refuse-spec", "op %d (infra): %s" % (i, why))

    def read_pinned(self, refusal, key, pin_key, rel, pin, spec_dir, cap=None):
        """The bytes of a file a spec names beside it (body_file, content_file): a relative path without '..' that stays inside
        the spec's directory once links are resolved, pinned by a sha256, at most `cap` bytes. One reader for both, so the
        containment check exists once."""
        i = self.i
        if not isinstance(rel, str) or not rel or os.path.isabs(rel) or ".." in rel.replace("\\", "/").split("/"):
            raise Refuse(refusal, "op %d: %s is a relative path without '..'" % (i, key))
        if not isinstance(pin, str) or not SHA_RE.fullmatch(pin):
            raise Refuse(refusal, "op %d: %s needs %s, 64 lower-case hex digits" % (i, key, pin_key))
        path = os.path.join(spec_dir, rel)
        real, root = os.path.realpath(path), os.path.realpath(spec_dir)
        if os.path.commonpath([real, root]) != root:
            raise Refuse(refusal, "op %d: %s %s leads outside the spec's directory" % (i, key, rel))
        try:
            with open(real, "rb") as f:
                data = f.read() if cap is None else f.read(cap + 1)
        except OSError as e:
            raise Refuse(refusal, "op %d: cannot read %s %s: %s" % (i, key, rel, e.strerror or e))
        if cap is not None and len(data) > cap:
            raise Refuse(refusal, "op %d: %s %s is larger than %d bytes" % (i, key, rel, cap))
        return data, (rel, pin, sha256(data))

    def read_body(self, d, spec_dir):
        i, rel = self.i, d[self.fkey]
        data, self.pin = self.read_pinned("refuse-body", self.fkey, "sha256", rel, d.get("sha256"), spec_dir)
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            raise Refuse("refuse-body", "op %d: %s %s is not UTF-8" % (i, self.fkey, rel))

    def read_path(self, d):
        i, path = self.i, d["path"]
        segs = path.split("/") if isinstance(path, str) else []
        if not segs or any(not SEGMENT_RE.fullmatch(s) or s in (".", "..") or s.lower() == ".git" for s in segs):
            raise Refuse("refuse-spec", "op %d: path %r is not segments of letters, digits and ._- joined by '/' (no '.', '..' or "
                         ".git segment)" % (i, path))
        if any(path.lower().startswith(f) for f in FENCED_DIRS):
            raise Refuse("refuse-workflow", "op %d: path %s is under %s: this op does not write a workflow definition or Claude "
                         "Code's project settings; propose it through a reviewed branch instead" % (i, path, " or ".join(FENCED_DIRS)))
        return path

    def read_content(self, d, spec_dir):
        """(bytes, (rel, pin, actual)) of content_file: any bytes, at most MAX_FILE."""
        return self.read_pinned("refuse-content", "content_file", "content_sha256", d["content_file"], d["content_sha256"],
                                spec_dir, MAX_FILE)

    def refs(self):
        return sorted(set(TOKEN_RE.findall(self.template or "")))

    def target_key(self):
        if self.kind == "issue-create":
            return None
        if self.kind in ("pr-create", "file-pr"):
            return ("branch", self.repo.lower(), self.branch)
        if self.kind == "comment-edit":
            return ("comment", self.repo.lower(), self.number)
        return ("issue", self.repo.lower(), self.ref or self.number)


class Spec:
    def __init__(self, path):
        try:
            with open(path, "rb") as f:
                self.raw = f.read()
        except OSError as e:
            raise Refuse("refuse-spec", "cannot read the spec %s: %s" % (path, e.strerror or e))
        self.path, self.given = os.path.realpath(path), path
        self.sha = sha256(self.raw)
        try:
            d = json.loads(self.raw.decode("utf-8"), object_pairs_hook=_pairs)
        except Refuse:
            raise
        except (UnicodeDecodeError, ValueError) as e:
            raise Refuse("refuse-spec", "the spec is not UTF-8 JSON (%s)" % e)
        if not isinstance(d, dict) or set(d) != {"gh-write", "ops"} or d.get("gh-write") != 1:
            raise Refuse("refuse-spec", 'the spec is {"gh-write": 1, "ops": [...]} and nothing else')
        ops = d["ops"]
        if not isinstance(ops, list) or not 1 <= len(ops) <= MAX_OPS:
            raise Refuse("refuse-spec", "ops is a list of 1 to %d operations" % MAX_OPS)
        creates, self.ops, seen, markers = {}, [], {}, set()
        for i, od in enumerate(ops, 1):
            op = Op(i, od, os.path.dirname(self.path), creates)
            if op.id is not None:
                if op.id in creates:
                    raise Refuse("refuse-spec", "op %d: id %r is given twice" % (i, op.id))
                creates[op.id] = op
            if op.marker is not None:
                if op.marker in markers:
                    raise Refuse("refuse-spec", "op %d: the marker is used by an earlier op" % i)
                markers.add(op.marker)
            k = op.target_key()
            if k is not None:
                prev = seen.get(k)
                if prev is not None and not (prev == "issue-comment" and op.kind == "issue-comment"):
                    raise Refuse("refuse-same-target", "op %d (%s) targets what an earlier op (%s) already does: one op per "
                                 "issue, PR or comment, except several comments" % (i, op.kind, prev))
                seen[k] = op.kind if prev is None else prev
            self.ops.append(op)
        for op in self.ops:                             # a marker in another op's body would fail that op mid-run
            for other in self.ops:
                if other is not op and op.marker is not None and other.template is not None and op.marker in other.template:
                    raise Refuse("refuse-spec", "op %d's marker is in the body of op %d: a marker belongs to one op" % (op.i, other.i))
        self.n = len(self.ops)
        self.by_id = creates
        self.infra_label = None                         # `infra.label` of the repository the run stands in, read only when used
        if any(op.infra for op in self.ops):
            try:
                self.infra_label = G.load_config(os.getcwd())["infra"]["label"]
            except G.ConfigError as e:
                raise Refuse("refuse-spec", "an infra op reads infra.label, and the config is invalid:\n%s" % e)


from gh_write_parts.app.run_journal import spec_sha_now  # noqa: E402,F401


# ── the journal ────────────────────────────────────────────────────────────────────────────────────────────────────────────────
from gh_write_parts.app.run_journal import (  # noqa: E402,F401
    journal_dir, journal_file, journals, spec_paths, open_runs, lost_runs, the_open_run, write_json, save_journal,
    open_journal, _read, close_journal, prune_archived)


# ── reading the world ──────────────────────────────────────────────────────────────────────────────────────────────────────────
from gh_write_parts.app.world import World, q, open_prs_from, ref_tip, tree_entry, tree_drift  # noqa: E402,F401
from gh_write_parts.domain.facts import short, body_of, noreply, kind_of_draft, git_blob_sha, is_private  # noqa: E402,F401
from gh_write_parts.app.conditions import Plan  # noqa: E402,F401


# ── the modes ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
from gh_write_parts.app.runner import mode_plan, signed_plan, mode_do, file_pr_do  # noqa: E402,F401
from gh_write_parts.domain.facts import differ, pending_undo, describe_undo  # noqa: E402,F401
from gh_write_parts.app.postcheck import pr_problems, close_comment_problems, mode_postcheck  # noqa: E402,F401
from gh_write_parts.app.undo import (  # noqa: E402,F401
    mode_undo_plan, find_by_marker, undo_entry, undo_labels, undo_close_comment, undo_opened_pr, run_prs, undo_pr_only,
    mode_undo_step)
from gh_write_parts.domain.constants import LOST  # noqa: E402,F401


# ── --recover: the undo of a run left open, as a plan of its own ────────────────────────────────────────────────────────────────
from gh_write_parts.domain.facts import recover_lines  # noqa: E402,F401
from gh_write_parts.app.recover import mode_recover_plan, mode_recover_do, mode_recover_postcheck  # noqa: E402,F401


USAGE_TEXT = __doc__.split("\n\n")[0]


def main(argv):
    if argv in (["-h"], ["--help"]):
        say(__doc__.strip())
        return OK
    a, k = {}, 0
    flags = {"--spec": True, "--do": True, "--expect-plan": True, "--postcheck": False, "--undo-plan": False, "--undo-step": True,
             "--recover": False}
    while k < len(argv):
        f = argv[k]
        if f not in flags or f in a:
            say("gh_write: unknown or repeated argument %r\n%s" % (f, USAGE_TEXT), sys.stderr)
            return USAGE
        if flags[f]:
            if k + 1 >= len(argv):
                say("gh_write: %s needs a value" % f, sys.stderr)
                return USAGE
            a[f] = argv[k + 1]
            k += 2
        else:
            a[f] = True
            k += 1
    modes = [m for m in ("--do", "--postcheck", "--undo-plan", "--undo-step") if m in a]
    if "--spec" not in a or len(modes) > 1 or ("--do" in a) != ("--expect-plan" in a) or ("--recover" in a and "--undo-step" in a):
        say("gh_write: --spec, and at most one of --do (with --expect-plan), --postcheck, --undo-plan, --undo-step\n%s"
            % USAGE_TEXT, sys.stderr)
        return USAGE
    for f in ("--do", "--undo-step"):
        if f in a and not re.fullmatch(r"[1-9][0-9]*", a[f]):
            say("gh_write: %s takes a step number" % f, sys.stderr)
            return USAGE
    path = a["--spec"]
    try:
        if "--recover" in a:                            # the spec's bytes may be anything now: the run is found by its path
            if "--do" in a:
                return mode_recover_do(path, int(a["--do"]), a["--expect-plan"])
            if "--postcheck" in a:
                return mode_recover_postcheck(path)
            if "--undo-plan" in a:
                raise Stop("a recovery is an undo; it is not undone in turn: tell the owner what it left")
            return mode_recover_plan(path)
        if "--postcheck" in a:
            return mode_postcheck(path)
        if "--undo-plan" in a:
            return mode_undo_plan(path)
        if "--undo-step" in a:
            return mode_undo_step(path, int(a["--undo-step"]))
        spec = Spec(path)
        if "--do" in a:
            return mode_do(spec, int(a["--do"]), a["--expect-plan"])
        return mode_plan(spec)
    except Refuse as e:
        say("REFUSE %s" % e, sys.stderr)
        return USAGE
    except Stop as e:
        say("REFUSE %s" % e, sys.stderr)
        return FAIL
    except (G.Infra, OSError) as e:
        say("gh_write: could not conclude: %s" % e, sys.stderr)
        return INFRA


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
