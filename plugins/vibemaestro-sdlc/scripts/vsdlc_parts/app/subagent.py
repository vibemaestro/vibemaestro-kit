"""SubagentStart: the core a read-only subagent receives."""
import os

import rules as R
from hookout import short_warn, warn_text
from vsdlc_parts.app.basics import read_text
from vsdlc_parts.app.session import fit, strip_front
from vsdlc_parts.domain.constants import CORE_NAME, SUBAGENT_CORE, SUBAGENT_MAX


def subagent_core(root):
    """(context, system message) of the core for a subagent: `templates/subagent-core.md`, cut at SUBAGENT_MAX with a pointer to
    the file; a one-line warning when it cannot be read."""
    path = os.path.join(root, *SUBAGENT_CORE.split("/"))
    text = read_text(path)
    if text is None:
        msg = "cannot read the subagent core %s: read %s before you change anything" % (path, os.path.join(root, R.RULES_DIR, CORE_NAME))
        return warn_text([msg]), short_warn([msg])
    tail = "\n\n[… cut at %d characters: read it all at %s]" % (SUBAGENT_MAX, path)
    body, cut = fit(strip_front(text).strip(), SUBAGENT_MAX - len(tail))
    return body + (tail if cut else ""), ""
