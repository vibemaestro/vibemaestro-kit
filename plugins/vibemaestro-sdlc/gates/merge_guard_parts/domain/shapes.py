"""What a name, a path or a text is: a branch name, a digest, a docs glob, a folded path, an image tag."""
import hashlib
import unicodedata

from merge_guard_parts.domain.constants import BRANCH_BAD, DOC_ROOTS_REFUSED, TAG_RE, Usage


def branch_ok(name):
    if not isinstance(name, str) or not name or BRANCH_BAD.search(name):
        return False
    try:
        name.encode("utf-8")                           # a lone surrogate (bytes that are not UTF-8 on the command line)
    except UnicodeEncodeError:
        return False
    return True


def sha256(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode("utf-8", "surrogateescape")).hexdigest()


def docs_only(g):
    """None when `g` can only match Markdown files outside test, plugin, CI and config trees, else why not. A docs glob ends in the
    literal `.md` (so no plugin.json, lockfile or code file matches) and starts with a literal segment (so it cannot reach
    `tests/**`, `plugins/**` or `.github/**` through a wildcard)."""
    segs = g.split("/")
    if any(c in segs[0] for c in "*?"):
        return "its first segment must be a literal name, not a wildcard (it could reach tests/, plugins/ or .github/)"
    if segs[0].lower() in DOC_ROOTS_REFUSED:
        return "it starts in %s/, which holds code, tests or the guard's own inputs" % segs[0]
    if not segs[-1].endswith(".md"):
        return "its last segment must end in the literal .md (Markdown only: no plugin.json, lockfile or code file)"
    return None


def plugin_path(p):
    """True when a path has a `.claude-plugin` segment at any depth, its case ignored (and the trailing dots and spaces a Windows
    disk drops): a marketplace or plugin manifest chooses the code every machine installs. Denied in every lane whatever
    merge.deny_globs says (they hold only the root `.claude-plugin/**`), never a scaffold path, never covered by a plan."""
    return any(s.rstrip(" .").casefold() == ".claude-plugin" for s in p.split("/"))


def fold(p):
    """A path as a case-insensitive, normalising checkout (macOS, Windows) sees it: NFC, case-folded."""
    return unicodedata.normalize("NFC", p).casefold()


def diff_blocks(patch):
    """([(removed lines, added lines)], problem): the change blocks of a unified diff; problem names a block that adds or removes
    lines instead of replacing them one for one."""
    blocks, minus, plus = [], [], []

    def flush():
        if minus or plus:
            blocks.append((list(minus), list(plus)))
            del minus[:]
            del plus[:]
    for ln in patch.split("\n"):
        if ln.startswith("\\"):                          # "\ No newline at end of file": about the line before it, not a line
            continue
        if ln.startswith("-"):
            if plus:
                flush()
            minus.append(ln[1:])
        elif ln.startswith("+"):
            plus.append(ln[1:])
        else:                                           # a context line or a hunk header
            flush()
    flush()
    uneven = [b for b in blocks if len(b[0]) != len(b[1])]
    return blocks, ("a block removes %d line(s) and adds %d" % (len(uneven[0][0]), len(uneven[0][1])) if uneven else None)


def image_ref(a, reg):
    """(image, tag) of --require-image: a tag, or a full reference that must name the configured registry and image."""
    v = a.require_image.strip()
    if TAG_RE.fullmatch(v):
        return reg["image"], v
    want = "%s/%s:" % (reg["host"], reg["image"])
    if v.startswith(want) and TAG_RE.fullmatch(v[len(want):]):
        return reg["image"], v[len(want):]
    raise Usage("--require-image %r names another image than the configured %s<tag> (merge.image_bump.registry)" % (v, want))
