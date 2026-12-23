"""--status: what the merge log holds for a PR that is not merged yet."""
import gate_common as G
import json

from merge_guard_parts.app.cli import say
from merge_guard_parts.app.pr_reads import pr_view
from merge_guard_parts.app.bootstrap import base_and_config, log_path

# Set by merge_guard.py when it loads: its handle.
M = None


def merge_pending(a):
    """True when the merge log holds a merge run of this repo, PR and head left pending (`merge-pending`, `merged-unconfirmed`)
    that no later `merged` line closed: a refused or failed retry does not clear it. A config or a log that cannot be read raises
    (could not conclude): `--status` never guesses `open`."""
    cfg = base_and_config(a)[2]
    pending = False
    try:
        with open(log_path(cfg), encoding="utf-8", errors="replace") as f:
            for ln in f:
                try:
                    d = json.loads(ln)
                except ValueError:
                    continue
                if not (isinstance(d, dict) and d.get("mode") == "merge" and str(d.get("repo")).lower() == a.repo.lower()
                        and d.get("pr") == int(a.pr) and d.get("head") == a.head):
                    continue
                if d.get("result") in ("merge-pending", "merged-unconfirmed"):
                    pending = True
                elif d.get("result") == "merged":
                    pending = False
    except FileNotFoundError:
        return False
    except OSError as e:
        raise G.Infra("the merge log %s cannot be read: %s" % (log_path(cfg), e.strerror or e))
    return pending


def status(a):
    """One line: `merged <sha>`, `queued` (an auto-merge request), `pending` (open, and a merge run of this head was left pending
    with no later run merging it), else the state; then `head <sha>`. Undo of the kit baton refuses all but open and closed. When
    the base config or the merge log cannot be read, rc 2 (could not conclude) rather than `open`."""
    st = pr_view(a, "state,mergeCommit,headRefOid,autoMergeRequest")
    head = st.get("headRefOid") or "?"
    pending = st.get("state") == "OPEN" and merge_pending(a)
    if st.get("state") == "MERGED":
        say("merged %s head %s" % ((st.get("mergeCommit") or {}).get("oid") or "?", head))
    elif st.get("state") == "OPEN" and st.get("autoMergeRequest"):
        say("queued head %s" % head)
    elif pending:
        say("pending head %s" % head)
    else:
        say("%s head %s" % ((st.get("state") or "?").lower(), head))
    return M.OK
