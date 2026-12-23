"""Build a bundle: this machine's paths in it made placeholders, the copies a scope takes."""
import os
import re
import time

import brain_store as s

from brain_transfer_parts.domain.bundle import BUNDLE_MAGIC, BUNDLE_VERSION, KEY_RE, NAME_RE, selection_seqs, texts_of


def bad_string(obj):
    """The first string of `obj` (a key or a value, at any depth) holding a character a write refuses: a control, format,
    invisible or noncharacter, a selector out of place, a stack of marks; None when it holds none."""
    stack = [obj]
    while stack:
        x = stack.pop()
        if isinstance(x, str):
            if x.isascii() and x.isprintable():
                continue
            if (any(s.is_bad(c) for c in x) or s._marks_run(x) > s.MARKS_RUN_MAX
                    or any(ord(c) in s.SELECTORS and not s.selector_fits(x, i) for i, c in enumerate(x))):
                return x
        elif isinstance(x, dict):
            stack.extend(x)
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)
    return None


def within(path, root):
    """`path` is `root` or lies under it, both resolved."""
    p, r = os.path.realpath(path), os.path.realpath(root)
    return p == r or p.startswith(r.rstrip(os.sep) + os.sep)


def machine_paths():
    """[(path, placeholder)] of this machine's own layout, longest first: the project's work trees, the brain's state root and
    the XDG_STATE_HOME it sits in, Claude Code's config directory and the home directory (by HOME and by the account), each as
    given and resolved."""
    out = {}
    xdg = os.environ.get("XDG_STATE_HOME", "")
    for p, ph in ((s.config_root(), "<project>"), (s.project_root(), "<project>"), (s.state_root(), "<brain-state>"),
                  (xdg if os.path.isabs(xdg) else "", "<state-home>"), (s.config_dir(), "<claude-dir>"), (s.home(), "~"),
                  (s.account_home(), "~")):
        for q in (p, os.path.realpath(p) if p else ""):
            q = (q or "").rstrip(os.sep)
            if os.path.isabs(q) and len(q) > 1:
                out.setdefault(q, ph)
                for v in other_spellings(q):
                    out.setdefault(v, ph)
    return sorted(out.items(), key=lambda kv: (-len(kv[0]), kv[0]))


def other_spellings(q):
    """The other ways a session writes the path `q` on Windows (C:\\x): C:/x, /c/x as Git Bash shows it, and C:\\\\x as a JSON or
    code text holds it; none elsewhere. A path there matches in any case (redacted)."""
    if not s.WINDOWS:
        return []
    f = q.replace("\\", "/")
    return [f, q.replace("\\", "\\\\")] + (["/" + f[0].lower() + f[2:]] if len(f) > 2 and f[1] == ":" else [])


def redacted(obj, paths, used):
    """`obj` with each of this machine's paths in a string replaced by its placeholder (a path ends where no path character
    follows); the placeholders used go into `used`."""
    if isinstance(obj, str):
        ci = re.I if s.WINDOWS else 0                    # Windows: a path in another case names the same folder
        for p, ph in paths:
            if p in obj or ci and p.lower() in obj.lower():
                obj, n = re.subn(re.escape(p) + r"(?![A-Za-z0-9._-])", lambda _: ph, obj, flags=ci)
                if n:
                    used.add(ph)
        return obj
    if isinstance(obj, dict):
        return {k: redacted(v, paths, used) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redacted(v, paths, used) for v in obj]
    return obj


def project_id(d):
    """{"name", "key"} of the state directory `d`: its base name and the 12 hex of its project path's hash, never the path."""
    name, _, key = os.path.basename(os.path.normpath(d)).rpartition("-")
    return {"name": name if NAME_RE.fullmatch(name) else "project", "key": key if KEY_RE.fullmatch(key) else "0" * 12}


def bundle_copies(st, ops, led_read=None):
    """(items, queue, ledger): what a bundle carries of its log's fold for readers, which every check computes again
    (`led_read`: the ledger already read from `ops`)."""
    import brain_ledger
    order = {letter: i for i, (letter, _) in enumerate(s.SECTIONS)}
    items = sorted((it for it in st["items"].values() if it["status"] in ("live", "queued")),
                   key=lambda i: (order[i["id"][0]], int(i["id"][1:])))
    waiting = {letter: [it["id"] for it in s.queue(st, letter)] for letter, _ in s.SECTIONS}
    led = {}
    for key, v in sorted((brain_ledger.read(ops) if led_read is None else led_read).items()):
        ev = v["events"]
        times = sorted(str(e["t"]) for e in ev if isinstance(e["t"], str))
        led[key] = {"held": sum(e["result"] == "held" for e in ev), "broke": sum(e["result"] == "broke" for e in ev),
                    "progress": sum(e["result"] == "progress" for e in ev),
                    "sessions": len({str(e["session"]) for e in ev if e["result"] in ("held", "broke")}),
                    "first": times[0] if times else None, "last": times[-1] if times else None}
    return items, {k: v for k, v in waiting.items() if v}, led


def build_bundle(d, scope="all", now=None):
    """(bundle, how many lines carry a placeholder) of the state directory `d`, its log read under the lock. Refused (1) when
    the sensitive-value filter finds a value in what it would carry (only the masked value is printed)."""
    now = time.time() if now is None else now
    with s.locked(d):
        raw, ops = s.verify(d)
    paths, used, log, bops, changed = machine_paths(), set(), [], [], 0
    for seq in range(1, len(raw) + 1) if scope == "all" else selection_seqs(s.fold(ops), ops, scope):
        op = ops[seq - 1]
        r = redacted(op, paths, used)
        if r == op:
            log.append({"seq": seq, "line": raw[seq - 1].decode("utf-8")})
        else:                                       # the line's own hash, so the chain is still checked across it
            log.append({"seq": seq, "line": s.dumps(r), "sha256": s.line_hash(raw[seq - 1])})
            changed += 1
        bops.append(r)
    items, waiting, led = bundle_copies(s.fold(bops), bops)
    b = {"bundle": BUNDLE_MAGIC, "version": BUNDLE_VERSION, "format": s.FORMAT, "exported": s.now_iso(now), "project": project_id(d),
         "scope": scope, "head": s.head_of(raw), "log": log, "items": items, "queue": waiting, "ledger": led,
         "placeholders": sorted(used)}
    s.sanitize(d, list(dict.fromkeys(texts_of(bops) + texts_of(items) + [b["project"]["name"]])))
    return b, changed


def section_counts(items):
    n = {}
    for it in items:
        n[it["id"][0]] = n.get(it["id"][0], 0) + 1
    return ", ".join("%s %d" % (letter, n[letter]) for letter, _ in s.SECTIONS if n.get(letter))
