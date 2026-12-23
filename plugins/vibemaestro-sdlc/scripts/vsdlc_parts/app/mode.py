"""Everyday mode: which mode the session is in, and the core and rules it delivers."""
import os

import everyday
import rules as R
from hookout import PLUGIN_NAME, short_warn, warn_text
from vsdlc_parts.app.basics import read_text
from vsdlc_parts.app.session import coordinated_session, strip_front
from vsdlc_parts.domain.constants import EVERYDAY_CORE, EVERYDAY_RULES, MODE_CHANGE, MODE_WHY


def session_mode(root, troot, cfg):
    """(mode, reason) for this hook (everyday.mode); a worker or coordinated session stays developer: its brief, its first steps and
    rule coordinated-work are developer work."""
    m = everyday.mode(troot, cfg["profile"])
    return ("developer", "coordinated") if m[0] == "everyday" and coordinated_session(root, troot) else m


def everyday_rules(rules, paths, root, troot, cfg):
    """`rules` as delivered; in everyday mode without the plugin's own rules (the developer process) but EVERYDAY_RULES, the repo's
    and the packs' stay."""
    if session_mode(root, troot, cfg)[0] != "everyday":
        return rules
    mine = os.path.join(root, R.RULES_DIR) + os.sep
    return [(n, t) for n, t in rules if n in EVERYDAY_RULES or not (paths.get(n) or "").startswith(mine)]


def everyday_core(root, reason=None, troot=None, start=None):
    """(context, system message) of the everyday core; with `reason`, the mode line first, and with `troot` one more line when the
    last quiet save of that folder did not keep the work (everyday.save_trouble), and one when the session's folder `start` lies
    below `troot` and `troot` holds the kit's history (the saves of `start` go there). The lines go to Claude's context only: the hook
    cannot know the person's language, so Claude says them in it (the core tells it when); the person sees no fixed-language line."""
    path = os.path.join(root, *EVERYDAY_CORE.split("/"))
    text = read_text(path)
    line = "%s: everyday mode, because %s; %s." % (PLUGIN_NAME, MODE_WHY[reason], MODE_CHANGE[reason]) if reason else ""
    trouble = everyday.save_trouble(troot) if troot else ""
    if trouble:
        line += " %s: %s." % (PLUGIN_NAME, trouble)
    if troot and start and os.path.realpath(start) != os.path.realpath(troot) and everyday.kit_made(troot):
        line += (" %s: the quiet saves of this folder go into the history of the folder %s above it, which saves that whole folder "
                 "(all its subfolders but those whose .vibemaestro/sdlc.json turns the kit off)." % (PLUGIN_NAME, troot))
    if text is None:
        msg = "cannot read the everyday core %s" % path
        return warn_text([msg]) + ("\n\n" + line if line else ""), short_warn([msg])
    body = strip_front(text).strip()
    return (line + "\n\n" + body if line else body), ""
