"""The plan of a spec: one condition line per check and one plan line per op, read from the live state."""
import gate_common as G
import json

from gh_write_parts.domain.constants import FILE_MODES, TOKEN_RE
from gh_write_parts.domain.shapes import posted_body
from gh_write_parts.domain.facts import body_of, git_blob_sha, is_private, kind_of_draft, noreply, short
from gh_write_parts.app.common import say
from gh_write_parts.app.github import label_sets
from gh_write_parts.app.world import open_prs_from, q, ref_tip, tree_entry
from gh_write_parts.app.run_journal import lost_runs, open_runs


class Plan:
    """The conditions and the plan line of each op, read from the live state (and the journal, for @refs)."""
    def __init__(self, spec, world, journal=None, only=None):
        self.spec, self.w, self.journal = spec, world, journal
        self.conds, self.lines = [], {}
        self.files = {}                                 # file-pr: op -> (base tip, its tree, mode, replaces, author e-mail, login)
        self.sets = {}                                  # issue-labels: op -> (before, after)
        self.only = only

    def cond(self, name, good, detail):
        self.conds.append((name, bool(good), detail))
        return bool(good)

    def created(self, ref):
        """The number an earlier create of this run got, from the journal (None at plan time)."""
        if not self.journal:
            return None
        for e in self.journal["entries"].values():
            if e.get("id") == ref and e.get("number") and e.get("status") == "done":
                return e["number"]
        return None

    def render(self, op):
        """(text to post, digest for the plan line). A body citing a create is shown by its template's digest at every phase,
        so the plan line is the same at rehearse and at run; the posted bytes are fixed once the create's number is known."""
        if op.template is None:
            return None, None
        if op.refs():
            text = posted_body(op.template)
            nums = {r: self.created(r) for r in op.refs()}
            if all(nums.values()):
                text = TOKEN_RE.sub(lambda m: "%s#%d" % (self.spec.by_id[m.group(1)].repo, nums[m.group(1)]), text)
            else:
                text = None
            return text, "body template %s %dB" % (short(op.template), len(op.template.encode("utf-8")))
        text = posted_body(op.template)
        return text, "body %s %dB" % (short(text), len(text.encode("utf-8")))

    def go(self):
        sp, w = self.spec, self.w
        if self.only is None:
            runs, lost = open_runs(sha=sp.sha, path=sp.given), lost_runs(sha=sp.sha, path=sp.given)
            self.cond("journal", not runs and not lost,
                      "an unfinished run of this spec or this spec file is open: recover it (--recover) or tell the owner" if runs
                      else "run %s left a write whose outcome is unknown: the owner checks GitHub, then moves %s out of the journal "
                           "directory" % (lost[0]["run"], lost[0]["_file"]) if lost else "no unfinished run of this spec")
        viewer = w.viewer()
        for repo in sorted(set(op.repo for op in sp.ops if self.only is None or op.i == self.only)):
            r = w.read("repos/%s" % repo)
            if r is None:
                self.cond("exists", False, "repository %s not found" % repo)
                continue
            vis = r.get("visibility")
            self.cond("private", is_private(r), "%s is %s" % (repo, vis) if is_private(r)
                      else "refuse-public %s is not private (private %s, visibility %s): this baton writes to private "
                           "repositories only" % (repo, r.get("private"), vis))
        for op in sp.ops:
            if self.only is not None and op.i != self.only:
                continue
            self.lines[op.i] = self.one(op, viewer)

    def marker_absent(self, op, tag, num):
        """No comment on the target holds the op's marker (an issue-comment's, or an issue-close's closing comment)."""
        cs = self.w.read("repos/%s/issues/%d/comments?per_page=100" % (op.repo, num), pages=True)
        hit = [x.get("id") for x in (cs or []) if op.marker in body_of(x)]
        self.cond("marker-absent", not hit, "%s: %s" % (tag, "no comment on %s#%d holds the marker" % (op.repo, num)
                                                        if not hit else "comment %s already holds the marker" % hit[0]))

    def one(self, op, viewer):
        w, sp = self.w, self.spec
        tag = "op %d (%s)" % (op.i, op.kind)
        if op.pin:
            rel, pin, actual = op.pin
            self.cond("pinned", pin == actual, "%s: %s %s sha256 %s%s" % (
                tag, op.fkey, rel, actual[:16], "" if pin == actual else ", pinned %s" % pin[:16]))
        text, digest = self.render(op)
        if op.template is not None:
            self.cond("fences", not op.fence_open, "%s: %s" % (
                tag, "a fenced block of the body is still open at its end (an inner fence closed the outer one)"
                if op.fence_open else "every fenced block of the body is closed"))
        if op.marker is not None:
            self.cond("marker-in-body", op.template is not None and op.marker in op.template, "%s: the body %s the marker" % (
                tag, "holds" if op.template is not None and op.marker in op.template else "does not hold"))
        head = "gh-write %d/%d spec %s %s" % (op.i, sp.n, sp.sha, op.kind)
        if op.kind == "pr-create":
            return self.pr_create(op, tag, head, digest)
        if op.kind == "file-pr":
            return self.file_pr(op, tag, head, digest)
        if op.kind == "issue-create":
            for lab in op.labels:
                self.cond("labels", w.read("repos/%s/labels/%s" % (op.repo, q(lab))) is not None,
                          "%s: label %s in %s" % (tag, json.dumps(lab), op.repo))
            title, labels = op.marked = op.title, op.labels
            if op.infra and sp.infra_label:                 # the label when the repository has it, else the title prefix
                has = w.read("repos/%s/labels/%s" % (op.repo, q(sp.infra_label))) is not None
                title, labels = op.marked = G.sdlc_config.infra_mark(sp.infra_label, has, op.title, op.labels)
                self.cond("title", len(title) <= 256, "%s: the marked title is %d characters (at most 256)" % (tag, len(title)))
            mine = w.read("repos/%s/issues?state=all&creator=%s&per_page=100" % (op.repo, q(viewer)), pages=True)
            hit = [x.get("number") for x in (mine or []) if op.marker in body_of(x)]
            self.cond("marker-absent", not hit, "%s: %s" % (tag, "no issue of %s holds the marker" % viewer if not hit
                                                            else "issue #%s already holds the marker" % hit[0]))
            return "%s %s title %s labels %s %s%s" % (head, op.repo, json.dumps(title), json.dumps(labels), digest,
                                                     " as @%s" % op.id if op.id else "")
        if op.kind == "comment-edit":
            c = w.read("repos/%s/issues/comments/%d" % (op.repo, op.number))
            if not self.cond("exists", c is not None, "%s: comment %d in %s" % (tag, op.number, op.repo)):
                return None
            login = (c.get("user") or {}).get("login")
            self.cond("author", login == viewer, "%s: comment %d is by %s%s" % (
                tag, op.number, login, "" if login == viewer else ", not by %s: this baton edits only its own" % viewer))
            was = body_of(c)
            self.cond("changes", text != was, "%s: the new body %s the live one" % (tag, "differs from" if text != was else "equals"))
            return "%s %s comment %d was %s %s" % (head, op.repo, op.number, short(was), digest)
        target = "#%d" % op.number if op.number else "@%s" % op.ref
        if op.ref:
            num = self.created(op.ref)
            if num is None:
                self.cond("exists", self.only is None, "%s: %s is created by an earlier op of this spec" % (tag, target))
                if op.kind == "issue-comment":
                    self.cond("open", True, "%s: %s is new" % (tag, target))
                    self.cond("marker-absent", True, "%s: %s is new" % (tag, target))
                return "%s %s%s %s" % (head, op.repo, target, digest)
        else:
            num = op.number
        if op.kind in ("pr-body-edit", "pr-close", "pr-ready"):
            obj = w.read("repos/%s/pulls/%d" % (op.repo, num))
        else:
            obj = w.read("repos/%s/issues/%d" % (op.repo, num))
        if not self.cond("exists", obj is not None, "%s: %s%s%s" % (tag, op.repo, "#%d" % num, " is not a pull request (an issue, or no such number)" if
                                                                     obj is None and op.kind in ("pr-close", "pr-ready") else "")):
            return None
        if op.kind == "issue-labels":                   # an issue or a pull request, open or closed
            return self.issue_labels(op, tag, head, obj, target)
        if op.kind in ("issue-edit", "issue-reopen", "issue-close"):
            pr = obj.get("pull_request") is not None
            self.cond("not-pr", not pr, "%s: %s#%d is %s" % (tag, op.repo, num, "a pull request: an issue op does not act on "
                                                              "one" if pr else "an issue"))
        state = obj.get("state")
        if op.kind == "issue-reopen":
            self.cond("closed", state == "closed", "%s: %s#%d is %s" % (tag, op.repo, num, state))
            return "%s %s%s was closed %s" % (head, op.repo, target, obj.get("state_reason") or "none")
        closed_ok = op.kind == "issue-comment" and op.closed_ok and state == "closed"
        self.cond("open", state == "open" or closed_ok, "%s: %s#%d is %s%s" % (tag, op.repo, num, state, " (closed_ok)" if closed_ok else ""))
        if op.kind == "issue-close":
            if op.template is not None:
                self.marker_absent(op, tag, num)
            return "%s %s%s reason %s%s" % (head, op.repo, target, op.reason, " comment %s" % digest if digest else "")
        if op.kind in ("pr-close", "pr-ready"):
            live = (obj.get("head") or {}).get("sha")
            self.cond("head", live == op.head, "%s: %s#%d head %s%s" % (tag, op.repo, num, live, "" if live == op.head
                                                                          else ", pinned %s: the PR moved" % op.head))
            if op.kind == "pr-ready":
                self.cond("draft", obj.get("draft") is True, "%s: %s#%d is %s" % (
                    tag, op.repo, num, "a draft" if obj.get("draft") is True else "not a draft: nothing to mark ready"))
            return "%s %s%s head %s" % (head, op.repo, target, op.head)
        if op.kind == "issue-comment":
            self.marker_absent(op, tag, num)
            return "%s %s%s %s%s" % (head, op.repo, target, "on a closed target (closed_ok) " if closed_ok else "", digest)
        was = body_of(obj)
        if op.kind == "pr-body-edit":
            self.cond("changes", text != was, "%s: the new body %s the live one" % (tag, "differs from" if text != was else "equals"))
            return "%s %s%s was %s %s" % (head, op.repo, target, short(was), digest)
        parts, change = [], False
        if op.title is not None:
            parts.append("title %s was-title %s" % (json.dumps(op.title), short(obj.get("title") or "")))
            change = change or op.title != obj.get("title")
        if op.template is not None:
            parts.append("was %s %s" % (short(was), digest))
            change = change or text != was
        self.cond("changes", change, "%s: the edit %s" % (tag, "changes something" if change else "changes nothing"))
        return "%s %s%s %s" % (head, op.repo, target, " ".join(parts))

    def issue_labels(self, op, tag, head, obj, target):
        canon = {}
        for lab in op.add:
            got = self.w.read("repos/%s/labels/%s" % (op.repo, q(lab)))
            real = isinstance(got, dict) and isinstance(got.get("name"), str) and got["name"].lower() == lab.lower()
            self.cond("labels", real, "%s: label %s in %s" % (tag, json.dumps(lab), op.repo))
            canon[lab] = got["name"] if real else lab
        before, after = self.sets[op.i] = label_sets(op, obj, canon)
        self.cond("changes", before != after, "%s: the labels %s" % (tag, "change" if before != after else "stay the same"))
        return "%s %s%s labels before %s after %s" % (head, op.repo, target, json.dumps(before), json.dumps(after))

    def branch_tip(self, repo, branch):
        return ref_tip(self.w, repo, branch)

    def pr_create(self, op, tag, head, digest):
        base_tip = self.branch_tip(op.repo, op.base)
        self.cond("base", base_tip is not None, "%s: base branch %s of %s %s" % (
            tag, op.base, op.repo, "exists" if base_tip else "does not exist"))
        live = self.branch_tip(op.repo, op.branch)
        self.cond("head", live == op.head, "%s: branch %s of %s %s" % (
            tag, op.branch, op.repo, "is at the pinned head" if live == op.head else
            "does not exist: push it first" if live is None else "is at %s, pinned %s: the branch moved" % (live, op.head)))
        prs = open_prs_from(self.w, op.repo, op.branch, op.base)
        self.cond("pr-absent", not prs, "%s: %s" % (tag, "no open pull request %s -> %s" % (op.branch, op.base) if not prs
                                                     else "pull request #%s %s -> %s is already open" % (prs[0].get("number"), op.branch, op.base)))
        return "%s %s base %s branch %s at %s %s title %s %s" % (head, op.repo, op.base, op.branch, op.head,
                                                                kind_of_draft(op.draft), json.dumps(op.title), digest)

    def file_pr(self, op, tag, head, digest):
        """Adds the file, or replaces the one at the path on base. The plan line names the base tip, what the path holds there
        (`replaces blob <sha> mode <mode>` or `replaces none`) and the commit's author, so the signature binds all three."""
        rel, pin, actual = op.content_pin
        self.cond("pinned", pin == actual, "%s: content_file %s sha256 %s%s" % (
            tag, rel, actual[:16], "" if pin == actual else ", pinned %s" % pin[:16]))
        base_tip = self.branch_tip(op.repo, op.base)
        self.cond("base", base_tip is not None, "%s: base branch %s of %s %s" % (
            tag, op.base, op.repo, "is at %s" % base_tip if base_tip else "does not exist"))
        live = self.branch_tip(op.repo, op.branch)
        self.cond("branch-absent", live is None, "%s: branch %s of %s %s" % (
            tag, op.branch, op.repo, "does not exist yet" if live is None else "already exists (at %s)" % live))
        replaces, mode, root = "none", FILE_MODES[0], None
        if base_tip:
            entry, root = tree_entry(self.w, op.repo, base_tip, op.path)
            kind = None if entry is None else ("file" if entry.get("type") == "blob" and entry.get("mode") in FILE_MODES
                                               else entry.get("type") if entry.get("type") in ("tree", "blocked")
                                               else "link" if entry.get("mode") == "120000" else "submodule or other")
            self.cond("path", kind in (None, "file"), "%s: %s on %s %s" % (
                tag, op.path, op.base, "is absent: the file is added" if kind is None else
                "is a file: it is replaced" if kind == "file" else "is a directory" if kind == "tree" else
                "lies under a file, a link or a submodule" if kind == "blocked" else "is a %s, not a regular file" % kind))
            if kind == "file":
                replaces, mode = "blob %s mode %s" % (entry.get("sha"), entry.get("mode")), entry.get("mode")
                self.cond("changes", entry.get("sha") != git_blob_sha(op.content), "%s: the content %s the file on %s" % (
                    tag, "differs from" if entry.get("sha") != git_blob_sha(op.content) else "equals", op.base))
        login, did = self.w.viewer_id()
        self.files[op.i] = (base_tip, root, mode, replaces, noreply(login, did), login)
        return "%s %s base %s at %s branch %s path %s replaces %s content %s %dB author %s %s title %s %s" % (
            head, op.repo, op.base, base_tip, op.branch, json.dumps(op.path), replaces, actual[:16], len(op.content),
            noreply(login, did), kind_of_draft(op.draft), json.dumps(op.title), digest)

    def failed(self):
        return [c for c in self.conds if not c[1]]

    def show(self):
        for name, good, detail in self.conds:
            say("  %-4s  %s: %s" % ("ok" if good else "FAIL", name, detail))
