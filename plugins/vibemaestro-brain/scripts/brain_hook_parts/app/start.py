"""SessionStart: the shelf of skills, the cut of a string, the hand-over to strings 2 and up."""
import glob
import hashlib
import os
import re

from brain_hook_parts.domain.constants import PLUGIN_LINE, SHELF_LINE, SHELF_MAX
from brain_hook_parts.app.common import emit, has_state

# Set by brain_hook.py when it loads: the names kept there that these read.
CMD = None
STRINGS = None
resolve = None
store = None
taken_over = None


def frontmatter(path):
    """{key: value} of a SKILL.md's frontmatter (plain, quoted and block scalars)."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read(16384)
    except (OSError, UnicodeDecodeError):
        return {}
    m = re.match(r"---\r?\n(.*?)\r?\n---", text, re.S)
    if not m:
        return {}
    out, key, block = {}, None, []
    for line in m.group(1).splitlines():
        kv = re.match(r"([A-Za-z0-9_-]+):\s*(.*)$", line)
        if kv and not line.startswith((" ", "\t")):
            if key and block:
                out[key] = " ".join(block)
            key, v = kv.group(1), kv.group(2).strip()
            block = []
            if v in ("|", ">", "|-", ">-", "|+", ">+"):
                continue
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                v = v[1:-1]
            out[key], key = v, None
        elif key is not None and line.strip():
            block.append(line.strip())
    if key and block:
        out[key] = " ".join(block)
    return out


def skills(root):
    """[(name, first sentence)] of the model-invocable skills under root/*/SKILL.md, sorted by name."""
    out = []
    for p in sorted(glob.glob(os.path.join(root, "*", "SKILL.md"))):
        fm = frontmatter(p)
        if str(fm.get("disable-model-invocation", "")).lower() == "true":
            continue
        desc = re.sub(r"\s+", " ", fm.get("description", "")).strip()
        first = re.split(r"(?<=[.!?])\s", desc, 1)[0]
        out.append((fm.get("name") or os.path.basename(os.path.dirname(p)), first))
    return sorted(out)


def enabled_plugins(s, project):
    """{plugin name: install path} of the plugins the settings enable (user, then project, then local; later wins)."""
    cfg = s.config_dir()
    enabled = {}
    for p in (os.path.join(cfg, "settings.json"), os.path.join(project, ".claude", "settings.json"),
              os.path.join(project, ".claude", "settings.local.json")):
        obj = s._json_file(p)
        if isinstance(obj, dict) and isinstance(obj.get("enabledPlugins"), dict):
            enabled.update(obj["enabledPlugins"])
    reg = s._json_file(os.path.join(cfg, "plugins", "installed_plugins.json"))
    plugins = reg.get("plugins") if isinstance(reg, dict) else None
    out = {}
    for key, entries in sorted(plugins.items() if isinstance(plugins, dict) else []):
        if enabled.get(key) is not True:
            continue
        for e in entries if isinstance(entries, list) else []:
            path = str(e.get("installPath", "")) if isinstance(e, dict) else ""
            if os.path.isdir(path):
                out[key.split("@")[0]] = path
                break
    return out


def shelf_index(s, project):
    """The Shelf index, ≤ SHELF_MAX UTF-16 units (as Claude Code counts the string 1 it ends; an emoji is 2): project and user
    skills one line each, plugin skills as names per plugin. Lines are chosen round-robin across the three sources, so each shows
    when the cap is hit, and are dropped whole."""
    one = lambda name, first: s.cut_symbols("- %s — %s" % (s.clean_line(name), s.clean_line(first)), SHELF_LINE)
    proj = [one(*k) for k in skills(os.path.join(project, ".claude", "skills"))]
    user = [one(*k) for k in skills(os.path.join(s.config_dir(), "skills"))]
    plug, counts = [], {}
    for name, path in sorted(enabled_plugins(s, project).items()):
        names = [s.clean_line(k[0]) for k in skills(os.path.join(path, "skills"))]
        if not names:
            continue
        line = s.fit_items("- %s: " % s.clean_line(name), names, ", ", PLUGIN_LINE)
        plug.append(line)
        counts[line] = len(names)
    if not (proj or user or plug):
        return ""
    sources = [("project", proj), ("user", user), ("plugins", plug)]
    title = "## Shelf index (skills you can invoke; plugin skills by name)"
    chosen, used, dropped = {k: [] for k, _ in sources}, s.units(title) + 1, 0
    reserve = 40                                         # room for the dropped-count line
    for r in range(max([len(l) for _, l in sources] + [0])):
        for k, l in sources:
            if r < len(l):
                if used + s.units(l[r]) + 1 + reserve <= SHELF_MAX:
                    chosen[k].append(l[r])
                    used += s.units(l[r]) + 1
                else:
                    dropped += counts.get(l[r], 1)
    lines = [title]
    for k, _ in sources:
        lines += chosen[k] if k == "plugins" else sorted(chosen[k])
    if dropped:
        lines.append("(%d more skill%s not listed)" % (dropped, "" if dropped == 1 else "s"))
    return "\n".join(lines) + "\n"


def units(text):
    """The length Claude Code counts a hook string in (the store's measure: UTF-16 code units)."""
    return store().units(text)


def cut(block, limit):
    """The hard cut at `limit` UTF-16 units (a backstop): whole lines, then one line naming the sections it cut lines of."""
    if units(block) <= limit:
        return block, 0
    keep, size = [], 0
    lines = block.splitlines(True)
    for l in lines:
        if size + units(l) > limit - 120:
            break
        keep.append(l)
        size += units(l)
    gone = len(block) - len("".join(keep))
    titles = {t for _, t in store().SECTIONS} | {store().DONE_TITLE}
    sections, here = [], None
    for i, l in enumerate(lines):
        m = re.match(r"## ([^\n(]{1,60})", l)
        here = (re.sub(r" v[0-9]+ · .*", "", m.group(1)).strip() if m
                else l.rstrip("\n") if l.rstrip("\n") in titles else here)
        if i >= len(keep) and here and here not in sections:
            sections.append(here)
    named = "[brain: cut %d characters%s]\n" % (gone, ": " + ", ".join(sections) if sections else "")
    if size + units(named) > limit:                 # many sections named: the count alone, never past the limit
        named = "[brain: cut %d characters]\n" % gone
    return "".join(keep) + named, gone


def sources_ok(source):
    """BRAIN_TEST_SOURCES (a comma list), honoured only with BRAIN_TEST=1: inject at those SessionStart sources only, and log
    nothing at the others. The B1 probe (tests/live/brain-probe.sh) keeps arm H's block out until SessionStart:compact, so both
    arms share every byte before the compaction. Unset, or without BRAIN_TEST=1: every source."""
    if os.environ.get("BRAIN_TEST") != "1":
        return True
    names = [x for x in os.environ.get("BRAIN_TEST_SOURCES", "").split(",") if x]
    return not names or source in names


def read_state(s, d):
    """(state, ops), read under the store lock: a read between a write's line and its head would see a broken log (rc 5). When
    the lock stays held past LOCK_WAIT (a writer stuck), or the lock file cannot be opened (a read-only or full disk), the read
    goes on without it. The ops are those the read parsed anyway (the review card's ledger lines read them)."""
    try:
        with s.locked(d, s.LOCK_WAIT):
            return s.load_ops(d)[1:]
    except s.Refused as e:
        if e.rc != 1:                               # 1: the lock was not free in time; anything else is the log's answer
            raise
    except OSError:
        pass
    return s.load_ops(d)[1:]


def start_file(d, sid, n):
    """The hand-over of one session's SessionStart string `n` (2 … STRINGS), in the project's state directory."""
    return os.path.join(d, "starts", "%s.%d.json" % (hashlib.sha256(sid.encode("utf-8")).hexdigest()[:32], n))


def run_line(s):
    """String 1's line naming the one command that runs this, the installed, brain."""
    return s.clean_line("brain: the brain command is `%s`: type it where a skill or this text says `brain`; a bare `brain` is "
                        "not a command" % CMD)[:600]


def session_part(inp, n):
    """String `n` (2 … STRINGS): string 1's hand-over for this SessionStart, else that string rendered here from the log,
    without lookups."""
    s = store()
    project, d, _ = resolve(inp, record=False)      # string 1's command records the session
    if not has_state(d):
        return
    s.use_project(project)
    source = str(inp.get("source") or "startup")
    if not sources_ok(source):
        return
    sid = inp.get("session_id")
    sid = sid if isinstance(sid, str) else ""
    sd = os.path.join(d, "starts")
    waits = bool(sid) and (os.access(sd, os.W_OK | os.X_OK) if os.path.isdir(sd) else not os.path.lexists(sd))   # else no place
    h = taken_over(d, sid, source, n) if waits else None
    if h is not None and not h.get("error"):
        text = h["text"]
    else:
        try:
            st, _ = read_state(s, d)
        except s.Refused as e:
            if n == 2 and (h is None or h.get("error") != "refused"):   # once, and only if string 1 has not said it already
                emit("SessionStart", additionalContext="brain: strings 2 to %d were not injected: %s; run `brain doctor`"
                     % (STRINGS, s.printable(e.msg)))
            return
        strings = s.render_strings(st, limit=s.SLOTS)
        half, body = strings[n - 1] if n <= len(strings) else ("", "")
        text = cut(body + "stale-anchor check: skipped (string 1 handed nothing over)\n", s.STRING_MAX)[0] if (
            half == "left" or (half == "right" and not s.half_empty(st, "right"))) else ""
    if text:
        emit("SessionStart", additionalContext=text)
