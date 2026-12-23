"""SessionStart: the core, the catalogue of rules, the flow and kb/ reminders; and the /init check of the brain."""
import os
import re
import subprocess
import sys

import rule_packs
import rules as R
import sdlc_config as C
from hookout import PLUGIN_NAME, short_warn, warn_text
from vsdlc_parts.app.basics import git_out, read_text
from vsdlc_parts.app.pretool import _oneline, _project, _short, _stale
from vsdlc_parts.domain.constants import (
    BRAIN_TIMEOUT, BUDGET, COORDINATED_NAME, CORE_NAME, OLD_PAIR_NOTE, PACK_WARN_MAX, ROLE_ENV, SANDBOX_ENV, SCAFFOLD_BRANCH,
    SCAFFOLD_BRANCH_OLD, SCAFFOLD_ON_BRANCH, SCAFFOLD_PROBE, UPSTREAM_HAS_KB
)


# ── SessionStart ───────────────────────────────────────────────────────────────
def strip_front(text):
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end >= 0:
            nl = text.find("\n", end + 4)
            return text[nl + 1:] if nl >= 0 else ""
    return text


def fit(body, limit):
    """(thân đã cắt, có cắt?) — cắt ở ranh giới đoạn nếu còn quá nửa."""
    if len(body) <= limit:
        return body, False
    cut = body[:limit]
    i = cut.rfind("\n\n")
    if i > limit // 2:
        cut = cut[:i]
    return cut.rstrip(), True


def coordinated_session(root, troot=""):
    """This session is a coordinated one (rule coordinated-work): a worker session (in_sandbox), or an enabled plugin of this copy's own
    marketplace that depends on it ships the marker file (rule_packs.coordinated)."""
    return in_sandbox() or rule_packs.coordinated(root, _project(troot)) is not None


def session_core(root, coordinated=False):
    """(nội dung lõi quy trình giao cho phiên, cảnh báo ngắn). With `coordinated`, rule coordinated-work follows the core in the
    same string (the core no longer holds that paragraph, so both together stay about the size the core alone had)."""
    path = os.path.join(root, R.RULES_DIR, CORE_NAME)
    text = read_text(path)
    if text is None:
        return warn_text(["cannot read the process core %s" % path]), short_warn(["cannot read the process core"])
    body = strip_front(text).strip()
    if coordinated:
        cpath = os.path.join(root, R.RULES_DIR, COORDINATED_NAME)
        ctext = read_text(cpath)
        body += ("\n\n" + strip_front(ctext).strip() if ctext is not None
                 else "\n\nThis is a coordinated session, but the rule %s cannot be read: read it before you start" % cpath)
    head = "The general way of working (read from the plugin at session start): %s\n\n" % path
    limit = BUDGET - len(head) - 900
    body, cut = fit(body, limit)
    ctx = head + body
    problems = []
    if cut:
        problems.append("the process core is longer than the hook cap; only its beginning was delivered. READ the rest at %s" % path)
        ctx += "\n\n[… cut at the hook's 10,000-character cap — read it all at %s]" % path
        ctx = warn_text(problems) + "\n\n" + ctx
    return ctx, (short_warn(problems) if problems else "")


def catalogue(root, troot=None, cfg=None, up=None, packs=()):
    """(dòng danh mục luật, ghi chú): tên + mô tả + applyTo/applyWhen của luật được GIAO (plugin + `rules.dirs`), không gồm
    lõi (đã giao nguyên văn). Ghi chú: luật plugin bị file cùng tên của repo thay hoặc bị `rules.disable` tắt. With `up`, the
    repo rules the default ref changed are listed as the ref has them (`from` in the row). A rule of a rule pack (`packs`, see
    rule_packs.load) names its plugin (`pack` in the row); those rows come last, so the size cap drops them first."""
    cfg = cfg or C.defaults()
    rules, _paths, notes = R.load_all(root, troot or "", cfg["rules"], keep=(CORE_NAME,), up=up, packs=packs)
    rows, dirs, stale, mine = [], R.repo_dirs(cfg["rules"], cfg.get("public")), _stale(notes), R.pack_of(notes)
    for name, text in rules:
        if name == CORE_NAME:
            continue
        f = {k: R.front(text, k) for k in ("applyTo", "applyWhen", "level", "description")}
        declared = f["applyTo"]
        f["applyTo"] = ",".join(R.apply_to_patterns(f["applyTo"], dirs))     # the tokens as what they stand for here
        if declared and not f["applyTo"] and not f["applyWhen"]:
            continue                           # it can never fire in this repo (`${public.tree}` where nothing is published)
        f["from"] = R.upstream_mark(up, stale[name][0], troot, stale[name][1]) if up and name in stale else ""
        f["pack"] = _short(mine[name]) if name in mine else ""
        if name in mine:                       # text of a file this plugin does not control: one line each
            f = {k: _oneline(v) for k, v in f.items()}
        rows.append((name, f))
    return rows, notes


def notes_reminder(notes):
    """English lines for the SessionStart context about the repo's own rule settings (empty when there is nothing to say)."""
    out = []
    for kind, name, detail in notes:
        if kind == "replaced":
            out.append("WARNING: the repo rule %s/%s replaces the plugin rule of the same name (%s); the plugin text is not delivered."
                       % (detail, name, R.canonical(name)))
        elif kind == "disabled":
            out.append("The repo turned off the plugin rule %s (rules.disable)." % name if not detail else
                       "The repo turned off the rule %s of the rule pack of %s (rules.disable)." % (name, _short(detail)))
        elif kind == "renamed":
            out.append("WARNING: rules.disable names %s, which was renamed to %s; the old name still works, use the new one." % (name, detail))
        elif kind == "old-name":
            out.append("WARNING: the repo rule %s/%s has the old name of the plugin rule %s and replaces it; rename the file."
                       % (detail[0], name, detail[1]))
        elif kind == "pack-replaced":
            out.append("The repo rule %s/%s replaces the rule of the same name in the rule pack of %s." % (detail[1], name, _short(detail[0])))
    return out


def pack_warnings(notes, problems, limit=PACK_WARN_MAX):
    """(lines, count): the warning lines about rule packs, what rule_packs.load ignored (`problems`) and the names a pack may
    not take, one line each, at most `limit` (None: all), then one line with the count of the rest; and how many there are."""
    lines = ["WARNING: rule packs: %s" % _short(p, 300) for p in problems]
    for kind, name, detail in notes:
        if kind == "pack-sdlc-name":
            lines.append("WARNING: rule packs: %s ships %s, a name of a %s rule: the pack's file is not delivered; rename it in "
                         "the pack." % (_short(detail), name, PLUGIN_NAME))
        elif kind == "pack-shadowed":
            lines.append("WARNING: rule packs: %s and %s both ship %s: only the one of %s (the first plugin id in sort order) is "
                         "delivered." % (_short(detail[1]), _short(detail[0]), name, _short(detail[1])))
    count = len(lines)
    if limit is not None and count > limit:
        lines = lines[:limit] + ["WARNING: rule packs: and %d more problem(s) like these." % (count - limit)]
    return lines, count


def render_catalogue(rows, desc_len, short_from=False):
    lines = []
    for name, f in rows:
        trig = []
        if f["applyTo"]:
            trig.append("applyTo: " + f["applyTo"][:80])
        if f["applyWhen"]:
            trig.append("applyWhen: by command" + (" [BLOCK]" if f["level"] == "block" else ""))
        d = f["description"]
        if desc_len and d:
            d = d if len(d) <= desc_len else d[:desc_len].rstrip() + "…"
        else:
            d = ""
        lines.append("- %s%s%s%s%s" % (name, (" — " + d) if d else "", (" [" + "; ".join(trig) + "]") if trig else "",
                                       (" " + (f["from"].split(":", 1)[0] + ": the edit reminder has the command]" if short_from
                                               else f["from"])) if f.get("from") else "",
                                       (" [rule pack of %s]" % f["pack"]) if f.get("pack") else ""))
    return lines


def upstream_has_kb(troot):
    """True when the upstream (`@{u}`, as last fetched) of the current branch has `kb/intent`. Merged there: a tree with no `kb/` is not
    "not merged yet" (`scaffold_ref`), and a branch with no upstream is not covered."""
    return git_out(troot, "cat-file", "-e", "@{u}:" + SCAFFOLD_PROBE) is not None


def upstream_kb_ref(troot):
    """The name of the upstream when this tree is plainly only behind it: no `kb/` on disk (not even a file or a link in the way, which a
    pull would be refused over), HEAD itself tracks nothing under `kb` (a `kb/` only deleted from disk is restored by a checkout, not a pull),
    HEAD is not already at or ahead of `@{u}` (a pull then does nothing), and `@{u}` has `kb/intent`; else "". `kb_reminder` and
    `flow_reminder` ask this one question, so the sentence and the chain cannot disagree.
    A name with odd characters is shown as `@{u}`, which git reads the same."""
    kb = os.path.join(troot, "kb")
    if os.path.lexists(kb) or not upstream_has_kb(troot):
        return ""
    if git_out(troot, "cat-file", "-e", "HEAD:kb") is not None:
        return ""
    if git_out(troot, "merge-base", "--is-ancestor", "@{u}", "HEAD") is not None:
        return ""
    name = git_out(troot, "rev-parse", "--abbrev-ref", "@{u}") or ""
    return name if re.fullmatch(r"[\w./+-]+", name) else "@{u}"


def scaffold_ref(troot):
    """The ref of the init-kb scaffold branch (current name then old name, each local first, then `origin/`) that carries `kb/intent`, else "". Asked only when this
    tree has no `kb/`: the scaffold is made and pushed but not merged here, so the reminder must not say to scaffold it again. Also "" when the
    upstream (`@{u}`) of the current branch already has `kb/intent`: merged there, this tree is only behind, so "not merged yet" would be false
    (a branch with no upstream is not covered)."""
    if os.path.isdir(os.path.join(troot, "kb")):
        return ""
    if upstream_has_kb(troot):
        return ""       # the upstream of this branch already has kb/: it is merged there and only this tree is behind, not "not merged yet"
    for ref in (SCAFFOLD_BRANCH, "origin/" + SCAFFOLD_BRANCH, SCAFFOLD_BRANCH_OLD, "origin/" + SCAFFOLD_BRANCH_OLD):
        if git_out(troot, "cat-file", "-e", "%s:%s" % (ref, SCAFFOLD_PROBE)) is not None:
            return ref
    return ""


def kb_missing(troot):
    """This tree has no `kb/` directory: the one test of "no kb/", for `kb_reminder` and the `/init` hint."""
    return not os.path.isdir(os.path.join(troot, "kb"))


def kb_elsewhere(troot, lang="vi"):
    """For a tree with no `kb/`: the sentence that says where `kb/` already is (the upstream, or the unmerged scaffold branch) so it is
    not scaffolded twice, else ""."""
    up = upstream_kb_ref(troot)
    if up:
        return UPSTREAM_HAS_KB.get(lang, UPSTREAM_HAS_KB["vi"]) % (up, up)
    ref = scaffold_ref(troot)
    return SCAFFOLD_ON_BRANCH.get(lang, SCAFFOLD_ON_BRANCH["vi"]) % ref if ref else ""


def old_pair():
    """The deprecated worker signal: HAI biến cùng có và khác rỗng, `INTENT_SLUG` và `SEAT` (do hạ tầng dựng phiên đặt cho
    container của phiên). Một biến không đủ: máy cá nhân có thể tình cờ có `SEAT` (hay `INTENT_SLUG`) trong shell — khi đó
    plugin vẫn phải làm việc như ngoài sandbox."""
    return all(os.environ.get(v, "").strip() for v in SANDBOX_ENV)


def in_sandbox():
    """Phiên này là phiên worker? `VIBEMAESTRO_ROLE=worker` (exactly), or the deprecated pair (old_pair). A union: the switch
    only adds, so no check a worker session gets is ever loosened by it, and any other value of it adds nothing."""
    return os.environ.get(ROLE_ENV[0]) == ROLE_ENV[1] or old_pair()


def old_pair_note():
    """The deprecation line, when the old pair alone makes this a worker session; else empty."""
    return OLD_PAIR_NOTE if old_pair() and os.environ.get(ROLE_ENV[0]) != ROLE_ENV[1] else ""


def brain_missing(troot):
    """True only when the vibemaestro-brain installed beside this plugin says (read-only, `brain doctor --path`) this project's state
    directory and it holds no `hot.jsonl`, the test of brain's own `has_state`. No brain installed, a failing or slow brain: False."""
    try:
        import intent_branch
        script = intent_branch.brain_script()
        if not script:
            return False
        p = subprocess.Popen([sys.executable, script, "doctor", "--path"], cwd=troot, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True, encoding="utf-8")
        try:
            out = p.communicate(timeout=BRAIN_TIMEOUT)[0]
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
            return False
        state = out.strip()
        return p.returncode == 0 and os.path.isabs(state) and not os.path.isfile(os.path.join(state, "hot.jsonl"))
    except Exception:
        return False
