"""vibemaestro-brain stale anchors, auto-close and the sweep: a live Now (N), Next (X), session (S), queue (Q), request (R), trap
(T), fact (F) or pinned (D) item whose anchor names a closed issue or a merged or closed PR on GitHub is marked, a live N, X, S, Q
or R item whose declared `closes` anchors are all done closes itself (a session item also on its full anchors and the full
links of its text, at most 4), and a live right-brain item untouched past its kind's
threshold (`untouched` in .vibemaestro/brain.json) is marked; nothing closes for age. A queue item's `blocks` anchors are
checked as its own: once every one is closed, its blocked work is done. The marked right-brain items are the sweep's
candidates: one `sweep:` line in string 1, and `brain sweep` lists them with the characters each would free.

An anchor counts only as a whole string: `#N` (against the item's own repository: the one repository its `owner/name#N`
anchors, URLs and `closes` name, when they name exactly one; else it is not checked), `owner/name#N` (as written) or a GitHub
`https://github.com/<owner>/<name>/issues/<N>` or `/pull/<N>` URL. BRAIN_DEFAULT_REPO is no longer read: in a session across
several repositories it resolved an item's `#N` against the wrong one. Each one is one
`gh api repos/<o>/<r>/issues/<n> --hostname github.com` (the issues endpoint answers for a PR too: `pull_request.merged_at`, and
`state_reason` for an issue). A merged PR that would close an item is also looked up at `…/pulls/<n>`: it closes only when it was
merged into its repository's default branch.

    annotate(parts, st, d, sid, ops)  SessionStart: the three parts of the render (one string each) with ` · stale: #7 closed 2026-10-20`
                               after each stale item and note lines, each in the part that holds its item; answers come from a
                               cache (600 s; a failed lookup 120 s), the rest are looked up in parallel under one 2.0 s deadline, ≤ 12
                               anchors, least recently checked first; in the writer's SessionStart (`sid` is the last claim) an item
                               whose every `closes` anchor is done closes (the op `link-close`), at most 5 at once; no `gh`, no
                               network, any error: no close, no marks and one note line, never a failure
    doctor_lines(st)           `brain doctor`: fresh lookups (no cache read or write, 20 s, ≤ 40 anchors): a warn per stale anchor,
                               what would close, what closed in 24 h, reopened issues, pins for the owner; it writes nothing
    close_linked()             `brain op close-linked`: the same checks with fresh lookups under doctor's bounds, no cap of 5
    closes_form(a), closes_check(anchors)   `--closes`: the stored form of an anchor, and its write-time lookup
    bare_warning(anchors)      the line `brain op` and `brain owner` print after a write that leaves a bare `#N` its item cannot resolve
    sweep_cmd()                `brain sweep`: the candidates by reason, each with the characters it would free; fresh lookups
                               under doctor's bounds, nothing written

The only log write is `link-close`, by the store's writer, at its SessionStart or in `close-linked`; besides it this module writes
`stale-cache.json` (not part of the log). Standard library only, Python 3.8.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time

import brain_store as s

# The definitions that left this file live in brain_stale_parts/ (domain/: fixed values and decisions, no input or output;
# app/: the rest); each is imported again here, so `brain_stale.<name>` still answers.
from brain_stale_parts.domain.constants import (  # noqa: F401
    DEADLINE, DOCTOR_DEADLINE, WRITE_DEADLINE, MAX_START, MAX_PULLS, MAX_REOPEN, MAX_DOCTOR, BURST_MAX, REOPEN_WINDOW,
    DOCTOR_UNCHECKED, TTL_ANSWER, TTL_FAILURE, CACHE_MAX, CACHE_KEEP, CACHE_FILE, CACHE_V, CACHE_BYTES, MARKS_MAX, NOTE_MAX,
    PER_ITEM, LETTERS, HOST, JQ
)
JQ_TITLE = JQ.replace('] | @tsv', ', (.title // "")] | @tsv')
from brain_stale_parts.domain.constants import (  # noqa: E402,F401
    PULLS_JQ, REPO, ANCHOR, URL, DATE, STAMP, REASON, REF, SHA, SHA12, SET_IT, NOTHING, BLOCKS_ANCHORS, SESSION_LINKS, ENTRY_FIELDS, REASONS,
    MERGE_FILE, MERGE_LOOK, MERGE_TRIES, MERGE_WAIT, LABELS, CODES_MAX, LABEL_LINE, END, PR_KEY, ANSWERS, BODY_JQ
)
from brain_stale_parts.domain.anchors import (  # noqa: E402,F401
    own_repo, repo_ok, parse_anchor, label, blocks_anchors, prose_anchors, anchor_key, candidates, distinct, bare_skipped, unchecked,
    bare_warning, api_argv
)
from brain_stale_parts.domain.answers import (  # noqa: E402,F401
    parse, parse_pulls, entry_ok, detail_ok, fresh, settled, entry, answer_of, is_done, is_final, word, details, _short,
    merged_marks, round_one, answers_header, label_codes, accepted
)
from brain_stale_parts.app.lookups import (  # noqa: E402,F401
    _drain, _harvest, _kill, run, fetch, fetch_pulls, with_bases, read_cache, write_cache
)
from brain_stale_parts.app.closing import (  # noqa: E402,F401
    closes_form, links_of, linked_items, reopen_keys, done_after, why_not, context, counted, may_close, verdict, close_linked,
    closes_check
)
from brain_stale_parts.app.marks import (  # noqa: E402,F401
    stale_items, card_stale, lay_out, fit, auto_line, last_touched, untouched, item_units, sweep_rows, sweep_line, sweep_cmd,
    round_two, _annotate
)
from brain_stale_parts.app.evidence import (  # noqa: E402,F401
    merge_log, merged_since, pr_session, known_repos, read_mem, rule_skip, write_codes, merge_evidence
)
from brain_stale_parts.app.doctor import ignored_default, _doctor  # noqa: E402,F401


def annotate(strings, st, d, sid=None, ops=None):
    """([(half, text to inject)], the number of stale items, what auto-close did: {"closed": [(id, anchors)], "held": n, "error":
    text or None, "noted": {indexes of the strings given a note line}, "stale": [(id, its first closed anchor)] for the review
    card, "sweep": string 1's sweep line or ""}, the state after). With the log's `ops`, an item untouched past its kind's
    threshold is marked too, without any lookup. `strings` is the render's
    (`brain_store.render_strings`); a mark goes after its item's line, an auto-close line in the first string of the item's
    half, and the check's own note, a held burst and an error in string 1. Never raises: an error is no marks and one note line
    in string 1."""
    try:
        return _annotate(strings, st, d, sid, ops)
    except Exception as e:  # noqa: BLE001 — a SessionStart must never fail for a lookup
        out = list(strings)
        out[0] = (out[0][0], out[0][1] + "stale-anchor check: skipped (%s)\n" % e.__class__.__name__)
        return out, 0, dict(NOTHING, noted={0}), st


# --- brain doctor -------------------------------------------------------------------------------------------------------------

def doctor_lines(st):
    """[(level, text)] for `brain doctor`; fresh lookups, nothing read from or written to the cache."""
    try:
        return _doctor(st)
    except Exception as e:  # noqa: BLE001 — a doctor line must not hide the others
        return [("info", "stale anchors: the check failed (%s)" % e.__class__.__name__)]


# The names of this file that a module of the package reads, set on it each time this file loads.
from brain_stale_parts.app import closing as _closing  # noqa: E402
_closing.JQ_TITLE = JQ_TITLE
