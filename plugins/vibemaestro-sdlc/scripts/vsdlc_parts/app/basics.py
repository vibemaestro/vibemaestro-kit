"""Small helpers of the hooks: files, git, the payload, the session's repository and the hook state."""
import json
import os
import re
import subprocess

import rules as R
import sdlc_config as C
from hookout import config_note_text, config_short_note, config_short_warn, config_warn_text, once
from vsdlc_parts.domain.constants import CORE_NAME, GIT_TIMEOUT

WORKTREES = ".claude/worktrees/"            # where the kit makes worktrees, below the main clone


# ── tiện ích nhỏ ───────────────────────────────────────────────────────────────
def read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def git_out(cwd, *args):
    """stdout đã strip nếu rc 0, None ở mọi nhánh lỗi (git thiếu, treo, repo lạ)."""
    try:
        r = subprocess.run(("git", "-C", cwd) + args, capture_output=True, text=True, encoding="utf-8", errors="surrogateescape",
                           timeout=GIT_TIMEOUT)   # git prints paths in UTF-8, whatever the system's code page
    except Exception:
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def in_git_work_tree(cwd):
    """`cwd` is inside a git work tree: `git rev-parse --is-inside-work-tree` prints `true`. Git missing, failing or timing out,
    a bare repository and the inside of `.git` all count as outside: there is no repository flow to follow there."""
    return git_out(cwd, "rev-parse", "--is-inside-work-tree") == "true"


def read_payload(raw):
    try:
        d = json.loads(raw)
        d = d if isinstance(d, dict) else {}
    except Exception:
        return {}
    if "worktrees" in raw:                     # a string test is all a call that names no worktree pays
        mark_used(d)
    return d


def mark_used(payload):
    """Set the time of the `.git` file of each worktree this payload names (its cwd, a command, a file, a subagent's brief): that is how
    worktrees.py, which removes old ones, learns of a session in a pod or a subagent that only reads. Naming one too many only keeps it.
    What a Write or an Edit puts into a file is not read: it can be long, and it names no place of work."""
    try:
        cwd, ti = payload.get("cwd"), payload.get("tool_input")
        ti = ti if isinstance(ti, dict) else {}
        said = [cwd, payload.get("prompt")] + [ti.get(k) for k in ("command", "file_path", "notebook_path", "prompt")]
        text = "\n".join(x for x in said if isinstance(x, str)).replace("\\ ", " ")
        cwd = os.path.abspath(cwd) if _path_str(cwd) else os.getcwd()
        places = {cwd} | set(re.findall(r"""[/~$][^\s"'`;:&|()<>*\]]*""", text)[:200])          # every path the text names
        for m in list(re.finditer(re.escape(WORKTREES[:-1]), text))[:50]:
            lead = text[max(0, m.start() - 300):m.start()]
            places |= {lead[k.start():] for k in re.finditer(r"(?<![\w./-])[/~$]", lead)}                    # one with spaces, wherever it starts
            places.add(os.path.join(cwd, re.split(r"""[\s"'`=(]""", lead)[-1]))                   # one below the cwd
        tops, seen = set(), set()
        for d in places:                       # the clone a place is in: the first folder above it that has .claude/worktrees
            d = os.path.expanduser(os.path.expandvars(d))
            while os.path.isabs(d) and len(d) < 1000 and d not in seen:
                seen.add(d)
                if os.path.isdir(os.path.join(d, WORKTREES)):
                    tops.add(d)
                    break
                d = os.path.dirname(d)
    except Exception:                          # odd input: the mark never costs the tool call
        return
    for top in tops:
        try:
            names = os.listdir(os.path.join(top, WORKTREES)) if os.path.isabs(top) else ()
        except OSError:
            continue
        for name in names:
            f = os.path.join(top, WORKTREES, name, ".git")
            if re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(name), text) and os.path.isfile(f) and not os.path.islink(f):
                try:
                    os.utime(f)
                except OSError:                # another account's worktree
                    pass


def plugin_problems(root):
    """Lý do bộ luật của plugin không dùng được; rỗng = dùng được. Plugin hỏng khi cài (thiếu rules/, thiếu lõi)."""
    out = []
    if not os.path.isdir(os.path.join(root, R.RULES_DIR)):
        out.append("the plugin lacks the directory %s/: %s" % (R.RULES_DIR, os.path.join(root, R.RULES_DIR)))
    elif not os.path.isfile(os.path.join(root, R.RULES_DIR, CORE_NAME)):
        out.append("the plugin lacks the process core %s/%s" % (R.RULES_DIR, CORE_NAME))
    return out


# ── gốc repo của phiên và trạng thái hook ──────────────────────────────────────
def _path_str(v):
    """A payload value that can be a path: a non-empty string with no NUL (os calls raise on one)."""
    return isinstance(v, str) and bool(v) and "\x00" not in v


def session_folder(payload):
    """Thư mục của PHIÊN: CLAUDE_PROJECT_DIR (Claude Code đặt), rồi cwd trong payload (real path)."""
    cwd = payload.get("cwd")
    return os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or (cwd if _path_str(cwd) else "") or os.getcwd())


def project_root(payload):
    """Gốc repo của PHIÊN: the work tree that holds session_folder, or that folder itself."""
    d = session_folder(payload)
    top = git_out(d, "rev-parse", "--show-toplevel") if os.path.isdir(d) else None
    return os.path.realpath(os.fsdecode(top.encode("utf-8", "surrogateescape"))) if top else d   # git's UTF-8 path, in the OS's form


def hook_state(troot, sid, start=None):
    """(config, silent, warning). The activation table of the config contract:

      silent  when `hooks` is `off`, or a config in a folder from `start` (the session's folder) up to `troot` sets it
              (sdlc_config.off_below); otherwise active. The repo's own `.claude/settings.json` plays no part: a repo that runs
              its own rule hooks next to the plugin's sets `hooks` to `off` to keep the reminders single.
      warning (text, short) for an INVALID config, once per session, else None. An invalid config means the defaults here,
              so `hooks` is `auto` and a warning never meets `silent`. A valid config with notes (keys this plugin does not
              know, deprecated keys) gives the notes' warning instead, once per session too.
    Never raises on a bad file, never blocks: the callers go on with `config`."""
    cfg, probs, _present = C.load(troot, quiet=True)
    if probs:
        warn = (config_warn_text(probs), config_short_warn(probs)) if once("config-invalid:" + troot, sid) else None
    else:
        notes = C.LAST_NOTES                           # what this load found: no second parse on the hook's hot path
        warn = (config_note_text(notes), config_short_note(notes)) if notes and once("config-notes:" + troot, sid) else None
    return cfg, cfg["hooks"] == "off" or bool(start and C.off_below(start, troot)), warn


def with_warn(warn, ctx, sysmsg=""):
    """(context, system message) with the config warning (if any) in front: the one place that merges it, so no branch of a hook
    drops it (`hook_state` has already used up its once-per-session mark)."""
    if not warn:
        return ctx, sysmsg
    return warn[0] + ("\n\n" + ctx if ctx else ""), (warn[1] + "; " + sysmsg) if sysmsg else warn[1]
