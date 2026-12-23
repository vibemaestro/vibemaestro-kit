"""The cells of a plan's table: a line split, a header named, the ids and files a cell lists."""
import re

from kb_plan_parts.domain.plan_constants import COLUMNS, MERGE_MAIN_RX, NONE_CELL


def _cells(line):
    """The cells of a markdown table line; `\\|` is a pipe inside a cell."""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.replace("\\|", "|").strip() for c in re.split(r"(?<!\\)\|", s)]


def _plain(cell):
    """A cell without markdown emphasis and code marks."""
    return re.sub(r"[*`]", "", cell).strip()


def _header_word(cell):
    """A header cell's words: plain, its parentheses and `@…` dropped, lower case."""
    return re.sub(r"\(.*?\)|@\S*", "", _plain(cell)).strip().lower()


def _header_key(cell):
    k = COLUMNS.get(_header_word(cell))
    return None if k == "current" and "@" not in cell else k     # `Current state` without `@SHA`: an older plan's own column


def header_keys(header):
    """The column kinds of a table's header cells. `Title` reads as the Must be true column (an earlier plan's) only when no other
    header is one; beside a Delivers or Must be true column it is the row's own short title."""
    keys = [_header_key(c) for c in header]
    if any(k == "must" and _header_word(c) != "title" for k, c in zip(keys, header)):
        keys = ["title" if k == "must" and _header_word(c) == "title" else k for k, c in zip(keys, header)]
    return keys


def _ids(cell):
    p = _plain(cell)
    if p.lower() in NONE_CELL:
        return []
    return [x for x in re.split(r"[,\s]+", p) if x and x.lower() not in NONE_CELL]


def _shared(cell):
    """(paths, merge main) of a Shared files cell."""
    p = _plain(cell)
    mm = bool(MERGE_MAIN_RX.search(p))
    p = MERGE_MAIN_RX.sub("", p)
    return [x for x in (y.strip() for y in re.split(r"[,;]", p)) if x and x.lower() not in NONE_CELL], mm


def row_cells(row):
    """A plan row's cells but its Link cell, each [its column's header, the cell]: what a plan signature binds of the row."""
    head = row["header"]
    return [[head[i] if i < len(head) else "", c] for i, c in enumerate(row["cells"]) if i != row["link_col"]]


def _line_of(text, needle, default=1):
    for i, ln in enumerate(text.split("\n"), 1):
        if needle in ln:
            return i
    return default
