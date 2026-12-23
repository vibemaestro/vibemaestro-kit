"""What `kb.py focus` reads of a repository: the words of a focus, the key and slug of a repo."""
import hashlib
import json
import os
import subprocess
import sys

from kb_parts.domain.command import SLUG_OF_URL_RX
from kb_parts.app.repository import _git


def focus_words(root, p):
    """{"done_when": …, "not_doing": …} of the focus `p`, as the brain beside this sdlc copy answers `brain show <p> --json` (the
    lookup intake uses); {} when no brain answers. The brain is a command here, never imported: sdlc does not depend on it."""
    import intent_branch
    brain = intent_branch.brain_script()
    if not brain:
        return {}
    try:
        r = subprocess.run([sys.executable, brain, "show", p, "--json"], cwd=root, capture_output=True, text=True, timeout=60)
        it = json.loads(r.stdout) if r.returncode == 0 else {}
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}
    it = it if isinstance(it, dict) else {}
    return {key: it[k].strip() for k, key in (("done", "done_when"), ("not_doing", "not_doing"))
            if isinstance(it.get(k), str) and it[k].strip()}


def place_key(root):
    """The place key baton gives this repository (baton.project_root): of git's common directory, so every worktree shares it.
    shortcut: None for a repository at HOME, where baton keys the nearest .vibemaestro/ instead; read that when a dotfiles repo
    needs counts."""
    home = os.environ.get("HOME", "")
    rc, out = _git(root, "rev-parse", "--git-common-dir")
    if rc != 0 or (os.path.isabs(home) and os.path.realpath(home) == root):
        return None
    common = os.path.realpath(os.path.join(root, out.decode("utf-8", "surrogateescape").strip()))
    return "project-" + hashlib.sha256(common.encode("utf-8", "surrogateescape")).hexdigest()[:16]


def own_slug(root):
    """owner/name of this repository's `origin`, lower case, or None."""
    rc, out = _git(root, "remote", "get-url", "origin")
    m = SLUG_OF_URL_RX.search(out.decode("utf-8", "replace").strip()) if rc == 0 else None
    return m.group(1).lower() if m else None
