"""The checks `brain doctor` shows."""

import os
import shutil
import time

import brain_store as s

from brain_stale_parts.domain.constants import DOCTOR_DEADLINE, MAX_DOCTOR, REOPEN_WINDOW, DOCTOR_UNCHECKED, SET_IT
from brain_stale_parts.domain.anchors import candidates, distinct, unchecked
from brain_stale_parts.domain.answers import word, details
from brain_stale_parts.app.lookups import fetch, with_bases
from brain_stale_parts.app.closing import linked_items, reopen_keys, verdict, counted


def ignored_default():
    """BRAIN_DEFAULT_REPO when it is set (no longer read: doctor says so), else None."""
    return os.environ.get("BRAIN_DEFAULT_REPO") or None


def _doctor(st):
    ignored = ignored_default()
    out = []
    if ignored is not None:
        out.append(("warn", "BRAIN_DEFAULT_REPO is set (%s) but no longer read: a bare #N resolves only against the one "
                            "repository its item's other anchors name; write owner/name#N, and remove the variable"
                    % s.printable(ignored)[:60]))
    cands = candidates(st)
    now = time.time()
    reopen = reopen_keys(st, now)
    for it in sorted((i for i in st["items"].values() if i["status"] == "closed" and isinstance(i.get("linked"), dict)),
                     key=lambda i: i["touched"]):
        t = s.parse_iso(it["linked"].get("t") or "")
        if t is not None and 0 <= now - t < REOPEN_WINDOW:
            out.append(("info", "auto-closed: %s at %s, %s" % (it["id"], it["linked"]["t"], "; ".join(
                "%s %s" % (a.get("anchor"), a.get("state")) for a in it["linked"].get("anchors") or [] if isinstance(a, dict)))))
    nx = linked_items(st)
    links = [(None, None, k) for _, ks in nx for k in ks]             # a session item's text links, never in cands
    keys, total = distinct([(None, None, k) for k in reopen] + cands + links, MAX_DOCTOR)
    total = len(set(reopen) | {k for _, _, k in cands + links if k})
    skipped = unchecked(cands)
    if skipped:
        ids = {i for i, _ in skipped}
        out.append(("info", "stale anchors: %d bare anchor%s on %d item%s naming no single repository %s not checked; %s"
                    % (len(skipped), "" if len(skipped) == 1 else "s", len(ids), "" if len(ids) == 1 else "s",
                       "is" if len(skipped) == 1 else "are", SET_IT)))
    for iid, a in skipped[:DOCTOR_UNCHECKED]:
        out.append(("info", "not checked: %s %s" % (iid, s.clean_line(a))))
    if len(skipped) > DOCTOR_UNCHECKED:
        more = len(skipped) - DOCTOR_UNCHECKED
        out.append(("info", "not checked: +%d more anchor%s" % (more, "" if more == 1 else "s")))
    if not keys:
        return out
    if shutil.which("gh") is None:
        return out + [("info", "stale anchors: gh not found, nothing was checked")]
    t0 = time.monotonic()
    answers = fetch(keys, DOCTOR_DEADLINE)
    with_bases(answers, [k for _, ks in nx for k in ks], DOCTOR_DEADLINE - (time.monotonic() - t0))
    seen = set()
    for iid, a, k in cands:
        r = answers.get(k) if k else None
        if r and r["state"] in ("closed", "merged") and (iid, k) not in seen:
            seen.add((iid, k))
            via = "" if a.lower() == k else " (%s)" % k
            pin = (", owner retires it: brain owner unpin %s, or brain owner supersede %s --text …" % (iid, iid)
                   if iid[0] == "D" else "")
            out.append(("warn", "stale anchor: %s %s%s %s %s%s" % (iid, s.clean_line(a), via, word(r), r["date"], pin)))
    looked = {k for k, r in answers.items() if r is not None}
    would = [(it, ks) for it, ks in nx if verdict(st, it, ks, answers, looked) is None]
    for it, ks in would:
        out.append(("info", "would close: %s %s" % (it["id"], "; ".join(
            "%s %s %s" % (a["anchor"], a["state"], a["at"][:10]) for a in details(it, counted(st, it, ks, answers, looked),
                                                                                       answers)))))
    for k, pairs in sorted(reopen.items()):
        if (answers.get(k) or {}).get("state") == "open":
            for iid, a in pairs:
                out.append(("warn", "reopened: %s %s, re-add it with brain op add" % (iid, s.clean_line(a))))
    failed = sum(1 for k in keys if answers.get(k) is None)
    if failed:
        out.append(("info", "stale anchors: %d of %d lookups failed or timed out" % (failed, len(keys))))
    if total > len(keys):
        out.append(("info", "stale anchors: checked %d of %d" % (len(keys), total)))
    if not seen and not failed:
        out.append(("ok", "stale anchors: none among %d checked" % len(keys)))
    return out
