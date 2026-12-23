"""The repository and git: the root, a new file, the merge base, a file at a ref, the config at a ref."""
import kb_plan as plans
import os
import sdlc_config as C
import sys
import vsdlc

from kb_parts.domain.scaffold import CURRENT_STATE, DIRS, README, skeleton_table
from kb_parts.domain.shapes import INPUTS_FROM, SPEC_DATE_RX, fill, lang_of


def placeholder_marks(sp):
    """The placeholder of `sp` first, then that of every language preset: a spec written before the repo changed language still
    has the other language's blanks."""
    marks = [sp["placeholder"]]
    for lang in C.LANGUAGES:
        m = C.effective({"language": lang})["tokens"]["spec"]["placeholder"]
        if m not in marks:
            marks.append(m)
    return marks


def die(msg, rc):
    sys.stderr.write("kb: %s\n" % msg)
    return rc


def repo_root():
    top = vsdlc.git_out(os.getcwd(), "rev-parse", "--show-toplevel")
    return os.path.realpath(top) if top else None


def write_new(path, text):
    """Ghi file nếu CHƯA có; trả True nếu đã ghi. `x` = lỗi nếu tồn tại (không đè kể cả khi race)."""
    try:
        with open(path, "x", encoding="utf-8") as f:
            f.write(text)
    except FileExistsError:
        return False
    return True


def kb_plan(root, state_rel, template, table_cols=None, cfg=None):
    """[(rel path, text | None)] of what `init` writes for `kb/`: a `.gitkeep` per empty directory, the README and the current-state
    skeleton (at `current_state.path`; with a table of `table_cols` columns when the profile requires one), in the language of `cfg`
    (the effective config the scaffold is for; default: the plugin defaults). None = a directory that already holds files: kept as it is."""
    lang, sp = lang_of(cfg or C.defaults())
    plan = []
    for d in DIRS:
        p = os.path.join(root, "kb", d)
        plan.append(("kb/%s/.gitkeep" % d, "") if not os.path.isdir(p) or not os.listdir(p) else ("kb/%s/" % d, None))
    plan.append(("kb/README.md", fill(README[lang], sp)))
    plan.append((state_rel, CURRENT_STATE[lang] + (skeleton_table(table_cols) if table_cols else "")))
    return plan


def new_in_change(path):
    """(True | False | None, why): the file is absent from the merge base `kb.py check links` judges by (kb_plan.merge_base);
    None when there is no git or no base."""
    d = os.path.dirname(os.path.abspath(path))
    top = vsdlc.git_out(d, "rev-parse", "--show-toplevel")
    if top:
        mb, ref = plans.merge_base(top)
        if mb:
            rel = _repo_rel(path, top)
            listed = vsdlc.git_out(top, "ls-tree", "--name-only", mb, "--", rel)
            if listed is not None:
                return (not listed), "%s %s on the merge base of %s (%s)" % (rel, "is not" if not listed else "is", ref, mb[:7])
    return None, "no git base to read"


def spec_is_new(path):
    """(True | False | None, why): the spec is new in this change (new_in_change); with no git or no base, its file-name date
    against INPUTS_FROM; None when neither can say."""
    new, why = new_in_change(path)
    if new is not None:
        return new, why
    m = SPEC_DATE_RX.match(os.path.basename(path))
    if m:
        return m.group(1) >= INPUTS_FROM, "no git base to read; the file name is dated %s (the section is required from %s)" % (
            m.group(1), INPUTS_FROM)
    return None, "no git base to read and no date in the file name"


def base_text(path, base=None):
    """(the text of `path` at the merge base of `base` (kb_plan.merge_base) or None when it is not there, whether a base was read)."""
    top = vsdlc.git_out(os.path.dirname(os.path.abspath(path)), "rev-parse", "--show-toplevel")
    mb = plans.merge_base(top, base)[0] if top else None
    return (vsdlc.git_out(top, "show", "%s:%s" % (mb, _repo_rel(path, top))) if mb else None), mb is not None


def _repo_rel(path, root):
    """`path` as git prints it from the top of the worktree that holds it, through its directory's real path (a symlinked directory
    or another worktree of the repo names the same page; a page that is itself a symlink keeps its own name); `root` when git cannot say."""
    real = os.path.join(os.path.realpath(os.path.dirname(os.path.abspath(path))), os.path.basename(path))
    top = vsdlc.git_out(os.path.dirname(real), "rev-parse", "--show-toplevel") or root
    return os.path.relpath(real, os.path.realpath(top)).replace(os.sep, "/")


def _git(root, *args):
    import subprocess
    try:
        r = subprocess.run(("git", "-C", root) + args, capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return 1, b""
    return r.returncode, r.stdout


def config_at_ref(root, ref, scratch):
    """(effective config, problems, script root) of the config committed at `ref`. The file is written into `scratch`, where
    `load` reads it; absent at the ref means the defaults. The external script, if the profile names one, is extracted too."""
    rc, out = _git(root, "show", "%s:%s" % (ref, C.CONFIG_REL))
    if rc == 0:
        os.makedirs(os.path.dirname(C.config_path(scratch)), exist_ok=True)
        with open(C.config_path(scratch), "wb") as f:
            f.write(out)
    cfg, probs, _present = C.load(scratch)
    gate = cfg["current_state"]["gate"]
    if not probs and gate.startswith("external:"):
        rel = gate[len("external:"):]
        rc, out = _git(root, "show", "%s:%s" % (ref, rel))
        if rc == 0:
            dest = os.path.join(scratch, *rel.split("/"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "wb") as f:
                f.write(out)
            # a script that finds the ledger relative to its own location needs it beside it: the ledger of the checkout
            led = cfg["current_state"]["path"]
            try:
                with open(os.path.join(root, *led.split("/")), "rb") as f:
                    data = f.read()
                os.makedirs(os.path.dirname(os.path.join(scratch, *led.split("/"))), exist_ok=True)
                with open(os.path.join(scratch, *led.split("/")), "wb") as f:
                    f.write(data)
            except OSError:
                pass
    return cfg, probs
