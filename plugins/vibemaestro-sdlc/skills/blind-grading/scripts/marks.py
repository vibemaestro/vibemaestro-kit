#!/usr/bin/env python3
"""Check the marks of one grader against the key, before anything is unblinded.

  marks.py KEY FILE     FILE is the grader's transcript (JSON lines, as Claude Code writes it) or a text file with the marks.

Prints what is wrong, one line each (exit 1), or "ok", what the grader cost, and the question to ask it next: which version made
which answer. Never prints which version did. The other scripts of this folder import from here.
"""
import json
import math
import os
import re
import sys
from datetime import datetime

ROUND_LIMIT = 0.05      # the chance, for a whole round, of calling a difference clear when there is none
ANSWER = r"([a-z0-9]{5}|[\w-]+/[\w-]+/[\w-]+)"
SEP = r"[\s*`:,|]+"
LEAD = re.compile(r"^[\s>*`#|\u2022-]*(?:\d+[.)]\s+)?[\s*`|]*")          # a bullet, a number, a quote sign, a table's bar
SCORE = re.compile(ANSWER + SEP + r"([\w-]+\.[\w-]+(?:\.\d+)?)" + SEP + r"([^\s*`|]+)[\s*`]*(?:\|\s*(.*?))?[\s|`]*$")
# a version is read only when a separator or the line's end follows it: `new-5.5` is not the version `new-5`
GUESS = re.compile(r"(?i:GUESS\b)?[\s*`:,|]*" + ANSWER + SEP + r"([\w-]+)[*`]*(?:\.?\s*$|\.\s+|\s*[|:,;(\u2013\u2014]\s*|\s+-\s+)(.*?)[\s|`]*$")
NOTE = re.compile(r"(?i)wrong: *\S.*?(?:->|\u2192) *\S|missing: *\S")
HANDBACK = "SubagentHandback"      # Claude Code's tool through which a background agent may deliver its reply


class Bad(Exception):
    pass


def utf8():
    """Print any text on any console: answers and notes are in the project's language."""
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="backslashreplace")


def read(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise Bad("%s: cannot be read as UTF-8 text (%s)" % (path, e.__class__.__name__))


def load_key(path):
    try:
        key = json.loads(read(path))
        key["items"], key["criteria"], key["sheets"]
    except (ValueError, KeyError, TypeError):
        raise Bad("%s is not a key written by sheets.py" % path)
    return key


def sign_p(k, n):
    """Two-sided sign test: the chance that n fair coins fall at least as one-sided as k against n - k."""
    k = max(k, n - k)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n)


def needed(n, limit):
    """How many of n differing cases must lean one way for the sign test to pass, or None when all n are not enough."""
    return next((k for k in range(n // 2, n + 1) if k and sign_p(k, n) <= limit), None)


def comparisons(key):
    return len(key["decides"]) * (len(key["versions"]) - 1)


def shown(score):
    return "n/a" if score is None else str(score)


def expected(key, sheet=None):
    """{(answer id, criterion or criterion.point): (lowest, highest score, whether n/a is allowed)} of one sheet, or of the round."""
    out = {}
    for i, it in key["items"].items():
        if sheet in (None, it["sheet"]):
            for name, c in key["criteria"].items():
                for k in ["%s.%d" % (name, n + 1) for n in range(it["points"])] if c["each"] else [name]:
                    out[i, k] = (c["min"], c["max"], c.get("na", False))
    return out


def transcript(text):
    """(the grader's words, its usage, [(tool, file, whether it worked)]) from a transcript; (text, None, None) from a plain text."""
    first = next((ln for ln in text.split("\n") if ln.strip()), "")
    if not first.lstrip().startswith("{"):
        return text, None, None
    words, opened, failed, usage, times, says = [], [], set(), {}, [], []
    for ln in text.split("\n"):                              # not splitlines: a line separator inside a reply is no new line
        try:
            e = json.loads(ln)
        except ValueError:
            continue                                        # a last line cut short; missing marks show below
        if not isinstance(e, dict):
            continue
        m = e.get("message")
        if not isinstance(m, dict):
            continue
        blocks = [b for b in m["content"] if isinstance(b, dict)] if isinstance(m.get("content"), list) else []
        failed |= {b.get("tool_use_id") for b in blocks if b.get("type") == "tool_result" and b.get("is_error")}
        if e.get("type") != "assistant":
            continue
        if e.get("timestamp"):
            times.append(e["timestamp"])
        u = m.get("usage") or {}
        new = [u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")]
        usage[m.get("id")] = [max(a, b) for a, b in zip(new, usage.get(m.get("id"), new))]     # one reply spans several lines
        before = len(words)
        for b in blocks:
            if b.get("type") == "text":
                words.append(b["text"])
            elif b.get("type") == "tool_use" and b.get("name") == HANDBACK:
                words.append(str((b.get("input") or {}).get("message", "")))
            elif b.get("type") == "tool_use":
                opened.append((b.get("name"), str((b.get("input") or {}).get("file_path", "")), b.get("id")))
        says.append((e.get("timestamp") or "", "\n".join(words[before:])))
    cost = [sum(v[i] for v in usage.values()) for i in range(4)]
    return "\n".join(words), {"tokens": sum(cost), "output": cost[3], "from": min(times, default=""), "to": max(times, default=""), "says": says}, [(tool, f, i not in failed) for tool, f, i in opened]


def parse(key, words, notes=True):
    """One grader's lines: marks {(id, criterion): (score or None for n/a, note)}, guesses {id: (version, why)}, wrong {(id, criterion): what is wrong},
    unread [lines that name an answer of this round and are neither], outside [lines for an answer that is not in it]. Every line that
    names an answer or a criterion lands in one of the five. `version/run/case` names an answer too."""
    names = {"%(version)s/%(run)s/%(case)s" % it: i for i, it in key["items"].items()}
    r = {"marks": {}, "guesses": {}, "wrong": {}, "unread": [], "outside": []}
    want, marks, wrong, changed = expected(key), r["marks"], r["wrong"], {}
    about = re.compile(r"(?<![\w.-])(?:%s)(?![\w-])" % "|".join(map(re.escape, key["criteria"])))
    for ln in words.split("\n"):
        t = LEAD.sub("", ln)
        m, g = SCORE.match(t), GUESS.match(t)
        i = names.get((m or g).group(1), (m or g).group(1)) if m or g else None
        if i not in key["items"]:
            if any(w in key["items"] or w in names for w in re.findall(r"[\w-]+(?:/[\w-]+)*", ln)):
                r["unread"].append("not in the form of a mark or a guess: " + ln.strip())
            elif m or about.search(ln):
                r["outside"].append("for no answer of this round: " + ln.strip())
        elif m:
            k, score, note = m.group(2), m.group(3), m.group(4) or ""
            if (i, k) not in want:
                r["unread"].append("no such criterion in this round: " + ln.strip())
                continue
            low, top, na = want[i, k]
            value = None if score.lower() == "n/a" else int(score) if re.fullmatch(r"[0-9]+", score) else -1
            if not na if value is None else not low <= value <= top:
                wrong[i, k] = "%s %s: the score %s is not a whole number from %d to %d%s" % (i, k, score, low, top, ", nor n/a" if na else "")
            elif notes and value is not None and value < top and not NOTE.match(note):
                wrong[i, k] = "%s %s: a score below %d needs `| wrong: <the wrong statement> -> <the right value>` or `| missing: <what>`" % (i, k, top)
            elif marks.get((i, k), (value,))[0] != value:
                changed[i, k] = "%s %s: scored %s and then %s; a mark does not change: use a fresh grader" % (i, k, shown(marks[i, k][0]), score)
            else:
                marks[i, k] = (value, note)
                wrong.pop((i, k), None)                      # a line sent again in the right form
        elif g.group(2) not in key["versions"]:
            r["unread"].append("names no version of this round: " + ln.strip())
        elif r["guesses"].setdefault(i, (g.group(2), g.group(3)))[0] != g.group(2):
            r["unread"].append("a second guess, the first one counts: " + ln.strip())
    wrong.update(changed)                                    # no later line takes this back
    return r


def check(key, path):
    """One grader's file: what parse finds in it, with its sheet, usage and problems (a list of lines, empty when all is well)."""
    words, usage, opened = transcript(read(path))
    res = parse(key, words)
    marks, wrong = res["marks"], res["wrong"]
    if usage:                                                # the grading ends with the last marks before the first guess
        usage["graded"] = ""
        for at, said in usage.pop("says"):
            now = parse(key, said)
            if now["guesses"] and usage["graded"]:
                break
            if now["marks"] or now["wrong"]:
                usage["graded"] = at
        usage["guessed"] = bool(res["guesses"])
    sheets = sorted({key["items"][i]["sheet"] for i, _ in marks})
    res.update(sheet=sheets[0] if len(sheets) == 1 else None, usage=usage, problems=[], transcript=opened is not None)
    if len(sheets) != 1:
        res["problems"] = ["%s: marks for %s; a file holds the marks of exactly one sheet" % (path, ", ".join(sheets) or "no answer of this round")]
        res["problems"] += [*wrong.values(), *res["unread"], *res["outside"]][:20]
        return res
    missing = [k for k in expected(key, sheets[0]) if k not in marks]
    res["problems"] = [wrong.get(k) or "%s %s: no mark" % k for k in missing] + [w for k, w in wrong.items() if k in marks]
    if missing:
        res["problems"] += res["unread"] + res["outside"]
    if opened is not None:
        pictures = [p for it in key["items"].values() if it["sheet"] == sheets[0] for p in it["pictures"]] + key["case_pictures"].get(sheets[0], [])
        own = {os.path.join(key["sheets"], f): f for f in [sheets[0] + ".md", *pictures]}
        seen = {os.path.realpath(f) for tool, f, worked in opened if f and worked}
        for tool, f, worked in opened:
            if tool != "Read" or worked and os.path.realpath(f or ".") not in own:
                res["problems"].append("the grader used %s on %s, not its sheet or a picture of it: grade this sheet again with a fresh grader" % (tool, f or "?"))
        res["problems"] += ["%s: the grader never saw this file" % f for path, f in sorted(own.items()) if path not in seen]
    return res


def cost_line(graded):
    """What the graders cost; graded is [(usage or None, number of answers)], one per sheet."""
    known, answers = [u for u, _ in graded if u], sum(n for u, n in graded if u)
    if not known:
        return "cost: not known (the marks came as plain text)"
    tokens = sum(u["tokens"] for u in known)
    line = "cost: %s tokens (%s of them output) for %d answers = %s per answer" % (
        "{:,}".format(tokens), "{:,}".format(sum(u["output"] for u in known)), answers, "{:,}".format(round(tokens / answers)))
    if len(known) < len(graded):
        line += "; the cost of %d more sheet(s) is not known" % (len(graded) - len(known))
    try:
        first, marked, last = (f(datetime.fromisoformat(u[k].replace("Z", "+00:00")) for u in known) for f, k in ((min, "from"), (max, "graded"), (max, "to")))
        line += "; %.1f minutes of grading, from the first grader's start to the last mark" % ((marked - first).total_seconds() / 60)
        if last > marked and any(u["guessed"] for u in known):
            line += "; %.1f to the last word, the wait for the guess question included" % ((last - first).total_seconds() / 60)
    except ValueError:
        pass
    return line


def main(argv):
    if len(argv) != 2:
        sys.stderr.write(__doc__)
        return 64
    key = load_key(argv[0])
    res = check(key, argv[1])
    for p in res["problems"]:
        print(p)
    if res["problems"]:
        print("%d to fix: send these lines back to the same grader, unless one asks for a fresh one" % len(res["problems"]))
        return 1
    ids = [i for i, it in key["items"].items() if it["sheet"] == res["sheet"]]
    print("ok: sheet %s, %d answers, %d marks" % (res["sheet"], len(ids), len(res["marks"])))
    for s in res["unread"] + res["outside"]:
        print("not used: " + s)
    print(cost_line([(res["usage"], len(ids))]))
    print("guesses: %d of %d answers" % (len(res["guesses"]), len(ids)))
    if len(res["guesses"]) < len(ids):
        print("\nNow send the same grader this, as it stands:\n")
        print("Your marks are final; do not repeat or change them. The answers on your sheet came from these versions:")
        for v, about in key["versions"].items():
            print("- %s: %s" % (v, about))
        print("For every answer of the sheet write one line, a guess where you do not know:\nGUESS <answer> <version> | <what gave it away, or: no idea>")
    return 0


if __name__ == "__main__":
    utf8()
    try:
        sys.exit(main(sys.argv[1:]))
    except Bad as e:
        sys.exit("marks: %s" % e)
