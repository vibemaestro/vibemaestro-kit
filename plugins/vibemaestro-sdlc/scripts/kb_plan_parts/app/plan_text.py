"""A plan read into rows, and the kb paths and plan rows a document names (paths by posixpath, frontmatter by kb_index)."""
import kb_index
import os
import posixpath
import re

from kb_plan_parts.domain.plan_constants import (
    BRANCH_RX, DECISIONS_RX, DROPPED_RX, KB_PATH_RX, MD_LINK_RX, NONE_CELL, PLAN_REF_RX, PR_RX, PULL_RX, RAW_REL_RX, ROW_ID_RX,
    SHA_RX, VERSION_RX)
from kb_plan_parts.domain.table_cells import _cells, _ids, _plain, _shared, header_keys


def kb_paths(text, src=""):
    """[(repo path, anchor)] of the kb/ paths in `text`: written from the repo root (`kb/…`, `./kb/…`), or relative (a markdown
    link, or a path that starts with `../`) and resolved against the directory of `src`."""
    out = [(posixpath.normpath(p), a) for p, a in KB_PATH_RX.findall(text)]
    for t, a in MD_LINK_RX.findall(text) + RAW_REL_RX.findall(text):     # relative to the file: `[x](../a.md)`, `../a.md`
        if re.match(r"^[a-z]+:", t) or t.startswith("/"):
            continue
        q = posixpath.normpath(posixpath.join(posixpath.dirname(src), t)) if not t.startswith("kb/") else posixpath.normpath(t)
        if q.startswith("kb/") and (q, a) not in out:
            out.append((q, a))
    return out


def parse_link(cell, src=""):
    """{prs, pulls, branches, intents, dropped, empty} of a Link cell; `pulls` are (owner/repo, N) of PR URLs; `empty` is true when
    the cell is not `—`/`dropped:` and names no PR, branch or intent (a link the parser cannot read)."""
    plain = _plain(cell)
    m = DROPPED_RX.match(plain)
    seen = set()
    prs = [int(n) for n in PR_RX.findall(plain) if not (n in seen or seen.add(n))]
    pulls = [(o.lower(), int(n)) for o, n in PULL_RX.findall(plain)]
    branches = [b.rstrip(".") for b in BRANCH_RX.findall(plain) if not b.rstrip(".").endswith(".md")]
    intents = [p for p, _a in kb_paths(plain, src) if p.startswith("kb/intent/")]
    named = prs or pulls or branches or intents
    return {"prs": prs, "pulls": pulls, "branches": branches, "intents": intents,   # a dropped row still names its PR: a merge is drift
            "dropped": (m.group(1).strip() or "no reason written") if m else None,
            "empty": not named and not m and plain.split(" ")[0].lower() not in NONE_CELL}


def read_plan(root, rel):
    """{path, rows, problems, decision_lines} of a plan, or None when the file cannot be read. A row: {id, line, must, acceptance,
    depends, versions, model, link, cells, cols, current_cell, current, shared, merge_main, touches, header, link_col}; `current`
    is {sha, text} or None, `cols` the column kinds its table has, `touches` the Trust touches cell as written (None without the
    column), `title` the Title cell as written (None without it), `header` its table's header cells, `link_col` the index of its Link cell; problems: [(line, message)] of the table
    itself; focus: its frontmatter's `focus:` (None without one)."""
    try:
        with open(os.path.join(root, *rel.split("/")), encoding="utf-8") as f:
            return read_plan_text(f.read(), rel)
    except (OSError, UnicodeDecodeError):
        return None


def read_plan_text(text, rel):
    """read_plan of a plan's text (as read at a commit through the API)."""
    lines = text.split("\n")
    rows, probs, decision_lines, head_lines, tables = [], [], [], [], 0
    fence, in_decisions, in_comment, seen_h2 = None, False, False, False
    front, flen = kb_index.front_block(lines)
    i = flen
    while i < len(lines):
        ln = lines[i]
        if in_comment or re.match(r"^ {0,3}<!--", ln):              # an HTML comment block is not rendered: no rows, no links
            in_comment = "-->" not in ln
            i += 1
            continue
        fm = re.match(r"^ {0,3}(`{3,}|~{3,})", ln)
        if fm:
            fence = None if fence and fm.group(1)[0] == fence[0] and len(fm.group(1)) >= len(fence) else (fence or fm.group(1))
            i += 1
            continue
        if fence:
            i += 1
            continue
        h = re.match(r"^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$", ln)
        if h:
            if len(h.group(1)) == 2:
                in_decisions, seen_h2 = bool(DECISIONS_RX.search(h.group(2))), True
            i += 1
            continue
        if in_decisions:
            decision_lines.append((i + 1, ln))
        elif not seen_h2 and i >= flen:                               # the preamble: the plan's own Intent/Spec/Issue lines
            head_lines.append((i + 1, ln))
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if ln.lstrip().startswith("|") and re.match(r"^\s*\|?\s*:?-{3,}", nxt):
            header = _cells(ln)
            keys = header_keys(header)
            j = i + 2
            if "row" in keys and "link" in keys:
                tables += 1
                col = {}
                for n, k in enumerate(keys):
                    if k and k not in col:          # the first column of a kind wins
                        col[k] = n
                while j < len(lines) and lines[j].lstrip().startswith("|"):
                    cells = _cells(lines[j])
                    get = lambda k: cells[col[k]] if k in col and col[k] < len(cells) else ""  # noqa: E731
                    rid = _plain(get("row"))
                    if not ROW_ID_RX.match(rid):
                        probs.append((j + 1, "row id '%s' is not a short id (letters, digits, . _ -)" % rid))
                    else:
                        cur = _plain(get("current"))
                        sha = SHA_RX.search(cur)
                        shared, mm = _shared(get("shared"))
                        rows.append({"id": rid, "line": j + 1, "must": _plain(get("must")), "acceptance": get("acceptance"),
                                     "depends": _ids(get("depends")), "versions": VERSION_RX.findall(_plain(get("version"))),
                                     "model": _plain(get("model")), "link": parse_link(get("link"), rel), "cells": cells,
                                     "cols": set(col), "current_cell": cur,
                                     "current": {"sha": sha.group(1), "text": cur} if sha else None,
                                     "shared": shared, "merge_main": mm,
                                     "touches": get("touches") if "touches" in col else None,
                                     "title": get("title") if "title" in col else None,
                                     "header": header, "link_col": col["link"]})
                    j += 1
            else:
                while j < len(lines) and lines[j].lstrip().startswith("|"):
                    j += 1
            i = j
            continue
        i += 1
    seen = {}
    for r in rows:
        if r["id"] in seen:
            probs.append((r["line"], "row id '%s' is used twice (first on line %d)" % (r["id"], seen[r["id"]])))
        else:
            seen[r["id"]] = r["line"]
    return {"path": rel, "rows": rows, "problems": probs, "decision_lines": decision_lines, "head_lines": head_lines, "tables": tables,
            "focus": front.get("focus") or None}


def parse_plan_ref(value):
    """(plan path, row id) of a `plan:` value, or None."""
    m = PLAN_REF_RX.match((value or "").strip())
    return (posixpath.normpath(m.group(1)), m.group(2)) if m else None


def _front(text):
    return kb_index.front_block(text.split("\n"))[0]


def plan_refs(doc):
    """((intent path, spec path), problems) of a parsed plan: the one `kb/intent/` path after `Intent:` and the one `kb/specs/`
    path after `Spec:` on its preamble line(s)."""
    text = " ".join(ln for _n, ln in doc.get("head_lines") or [])
    out, probs = [], []
    for key, d in (("Intent", "kb/intent/"), ("Spec", "kb/specs/")):
        m = re.search(r"\b%s:([^·]*)" % key, text)
        got = list(dict.fromkeys(q for q, _a in kb_paths(m.group(1), doc.get("path") or "") if q.startswith(d))) if m else []
        if len(got) != 1:
            probs.append("the plan's preamble names %d %s path(s) after `%s:`, not one" % (len(got), d, key))
        out.append(got[0] if len(got) == 1 else None)
    return tuple(out), probs
