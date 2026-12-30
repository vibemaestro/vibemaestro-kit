#!/usr/bin/env python3
"""Open the key and compare the versions of one round.

  report.py KEY FILE... [--person FILE...] [--other NAME FILE...]... [--counts]

  FILE...     one per sheet, each accepted by marks.py
  --person    marks that a person gave on the same answers
  --other     marks from any other source, such as earlier graders; NAME is what the report calls them. Once per source
  --counts    numbers only: no guess's reason, no difference between two graders, no line that quotes an answer

Every view and every criterion is reported by itself; nothing is summed across them. Refuses marks of another round, a sheet that is
not graded, and a file marks.py would refuse.
"""
import argparse
import math
import os
import sys

sys.dont_write_bytecode = True
from agree import agreement, marks_of, refusal  # noqa: E402
from marks import ROUND_LIMIT, Bad, check, comparisons, cost_line, load_key, needed, sign_p, utf8  # noqa: E402

TOP = 0.95                  # every version at or above this share of a scale: the criterion no longer tells them apart
NOT_SHOWN = "This round did not show a difference; that is not the same as showing there is none."


def two_sided(hits, n, sides):
    """The chance of a hit rate at least this far from guessing one side in `sides`, both ways."""
    def tail(ks):
        return sum(math.comb(n, k) * (sides - 1) ** (n - k) for k in ks) / sides ** n
    return min(1.0, 2 * min(tail(range(hits, n + 1)), tail(range(0, hits + 1))))


def blinding(key, guesses, unread, counts):
    such = "" if counts or not unread else ", such as: " + unread[0]
    n, sides = len(guesses), len(key["versions"])
    if not n and unread:
        return ["blinding: not known, no guess could be read; %d lines were not used%s" % (len(unread), such)]
    if not n:
        return ["blinding: not checked, no grader was asked which version made which answer"]
    right = [i for i, (v, _) in guesses.items() if v == key["items"][i]["version"]]
    p = two_sided(len(right), n, sides)
    out = ["blinding: %d/%d guesses right, chance is %.4g/%d (p = %.2g): %s" % (
        len(right), n, n / sides, n, p, "far from chance" if p <= ROUND_LIMIT
        else "no sign that the graders could tell the versions apart")]
    if n < len(key["items"]):
        out.append("  only %d of %d answers were guessed%s" % (n, len(key["items"]), "; %d lines were not used%s" % (len(unread), such) if unread else ""))
    if p <= ROUND_LIMIT:
        out.append("  either a trace gave the versions away, or they differ in quality and the marks just given told which is which; the graders' reasons decide%s" % (", not shown with --counts" if counts else ":"))
        out += [] if counts else ["  - %s, said %s, was %s: %s" % (i, v, key["items"][i]["version"], why or "no reason given") for i, (v, why) in sorted(guesses.items())]
    return out


def compare(key, name, marks, limit):
    """The lines of one criterion: every version's total and run totals, then each version against the baseline."""
    c, items, base = key["criteria"][name], key["items"], key["baseline"]
    mine = {k: s for k, (s, _) in marks.items() if ".".join(k[1].split(".")[:2]) == name}
    without = {i for (i, _), s in mine.items() if s is None}
    left, cases = {items[i]["case"] for i in without}, {it["case"] for it in items.values()}
    mine = {k: s for k, s in mine.items() if items[k[0]]["case"] not in left}      # for every version alike: one denominator

    def total(**want):
        return sum(s for (i, _), s in mine.items() if all(items[i][f] == x for f, x in want.items()))

    def top(**want):
        return c["max"] * sum(all(items[i][f] == x for f, x in want.items()) for i, _ in mine)
    runs = {v: sorted({it["run"] for it in items.values() if it["version"] == v}) for v in key["versions"]}
    out = ["", "%s%s" % (name, "" if name in key["decides"] else " (described, not tested)")]
    if left:
        out.append("  %d of %d cases left out for every version, since an answer to them was marked n/a: %s" % (len(left), len(cases), ", ".join(
            "%s %d/%d answers" % (v, sum(items[i]["version"] == v for i in without), sum(it["version"] == v for it in items.values())) for v in key["versions"])))
    if left == cases:
        return out + ["  no case is left to compare"]
    for v in key["versions"]:
        out.append("  %s: %d/%d; by run %s" % (v, total(version=v), top(version=v), ", ".join("%s %d/%d" % (r, total(version=v, run=r), top(version=v, run=r)) for r in runs[v])))
    low = c["min"] / c["max"]
    if all((total(version=v) / top(version=v) - low) / (1 - low) >= TOP for v in key["versions"]):
        out.append("  every version is at %g %% or more of the scale: this criterion no longer tells them apart" % (TOP * 100))
    for v in key["versions"]:
        if v == base:
            continue
        lean = [total(version=v, case=k) - total(version=base, case=k) for k in sorted(cases - left)]
        up, down = sum(x > 0 for x in lean), sum(x < 0 for x in lean)
        n, k = up + down, max(up, down)
        said = "%d cases better for %s, %d better for %s, %d even" % (up, v, down, base, len(lean) - n)
        if name not in key["decides"]:
            out.append("  %s against %s: %s" % (v, base, said))
            continue
        a, b = (v, base) if up >= down else (base, v)
        apart = min(total(version=a, run=r) for r in runs[a]) > max(total(version=b, run=r) for r in runs[b])
        p = sign_p(k, n) if n else 1.0
        if apart and p <= limit:
            out.append("  %s against %s: CLEAR DIFFERENCE, %s is better: %s; sign test p = %.2g, limit %.3g; every run of %s is above every run of %s" % (
                v, base, a, said, p, limit, a, b))
            continue
        need = needed(n, limit)
        out.append("  %s against %s: no clear difference: %s" % (v, base, said))
        out.append("    the rule asks for %s, and for every run of one version above every run of the other (%s). %s" % (
            "%d of the %d cases that differ to lean one way" % (need, n) if need else "more cases that differ than these %d" % n,
            "so it was" if apart else "not so here", NOT_SHOWN))
    return out


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("key")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--person", nargs="+", action="extend", metavar="FILE")
    ap.add_argument("--other", nargs="+", action="append", default=[], metavar=("NAME", "FILE"))
    ap.add_argument("--counts", action="store_true")
    a = ap.parse_args(argv)
    for o in a.other:
        if len(o) < 2 or os.path.exists(o[0]):
            ap.error("--other takes a name first, then one file or more; %s stands where the name belongs" % o[0])
    try:
        return report(a)
    except Bad as e:
        raise Bad(refusal(e, a.counts))


def report(a):
    key = load_key(a.key)
    marks, guesses, usages, seen, problems, unread = {}, {}, [], {}, [], []
    for f in a.files:
        res = check(key, f)
        problems += res["problems"]
        if res["sheet"] in seen:
            problems.append("sheet %s is in %s and in %s; one grading per sheet" % (res["sheet"], seen[res["sheet"]], f))
        seen[res["sheet"]] = f
        marks.update(res["marks"])
        guesses.update(res["guesses"])
        unread += res["unread"] + res["outside"]
        usages.append((res["usage"], sum(it["sheet"] == res["sheet"] for it in key["items"].values())))
    problems += ["sheet %s is not graded" % s for s in sorted({it["sheet"] for it in key["items"].values()} - set(seen))]
    if problems:
        raise Bad("\n".join(problems))
    cases, limit = len({it["case"] for it in key["items"].values()}), ROUND_LIMIT / comparisons(key)
    print("round: %d answers of %d versions on the same %d cases, baseline %s. These scores compare with no other round's." % (
        len(key["items"]), len(key["versions"]), cases, key["baseline"]))
    print("\n".join(blinding(key, guesses, unread, a.counts)))
    others = [("a person", "the person", a.person)] if a.person else []
    others += [(o[0], o[0], o[1:]) for o in a.other]
    for who, name, files in others:
        print("%s graded some of the same answers:" % who)
        theirs, out = marks_of(key, files, a.counts)
        print("\n".join("  " + ln for ln in agreement(key, marks, theirs, ("the agent", name), a.counts) + out))
    if not a.person:
        print("agreement with a person: not measured, no person graded a sample")
    print(cost_line(usages))
    for name in key["criteria"]:
        print("\n".join(compare(key, name, marks, limit)))
    return 0


if __name__ == "__main__":
    utf8()
    try:
        sys.exit(main(sys.argv[1:]))
    except Bad as e:
        sys.exit("report: %s" % e)
