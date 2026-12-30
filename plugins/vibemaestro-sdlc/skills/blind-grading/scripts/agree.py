#!/usr/bin/env python3
"""How far two sets of marks on the same answers agree: a person's and the agent's, or earlier graders' and these.

  agree.py KEY FILE... --against FILE... [--counts]     each set is one file or more, so a whole round goes in at once
  --counts    numbers only: no line that names an answer or quotes one

Each FILE is a grader's transcript or a text with mark lines. A line names an answer by its id on the sheet, or as
<version>/<run>/<case> for marks that were made elsewhere. Only marks that both sets have are compared. A
transcript is read as marks.py reads it. In a text, a line that names an answer of this round and is no mark stops the count, and lines for
answers that are not in the round are left out and counted.
"""
import argparse
import sys

sys.dont_write_bytecode = True
from marks import Bad, check, load_key, parse, read, shown, utf8  # noqa: E402


def agreement(key, one, two, names, counts=False):
    """Lines that say how often the marks {(id, criterion): (score, note)} of two sets are the same."""
    both = sorted(set(one) & set(two), key=lambda k: (k[1], k[0]))
    if not both:
        raise Bad("%s and %s have no mark in common" % names)
    out = ["%d marks compared; %d only in %s, %d only in %s" % (len(both), len(set(one) - set(two)), names[0], len(set(two) - set(one)), names[1])]
    for name, c in key["criteria"].items():
        ks = [k for k in both if ".".join(k[1].split(".")[:2]) == name]
        if ks:
            scores = [shown(two[k][0]) for k in ks]
            common = max(sorted(set(scores)), key=scores.count)
            out.append("%s: same score %d/%d (giving %s to every one of them would agree with %s on %d/%d)" % (
                name, sum(one[k][0] == two[k][0] for k in ks), len(ks), common, names[1], scores.count(common), len(ks)))
    for k in both if not counts else []:
        if one[k][0] != two[k][0]:
            it = key["items"][k[0]]
            out.append("  differs: %s (%s/%s/%s) %s: %s %s%s; %s %s%s" % (
                k[0], it["version"], it["run"], it["case"], k[1], names[0], shown(one[k][0]), " (%s)" % one[k][1] if one[k][1] else "",
                names[1], shown(two[k][0]), " (%s)" % two[k][1] if two[k][1] else ""))
    return out


def marks_of(key, paths, counts=False):
    """(the marks of one set of files, lines about what was left out because its answer is not in this round)."""
    marks, notes, problems = {}, [], []
    for path in paths:
        res = check(key, path)
        found, outside = res["problems"], res["unread"] + res["outside"]
        if not res["transcript"] and (found or res["unread"]):     # a part of a sheet, or marks without notes: fine to compare
            res = parse(key, read(path), notes=False)
            found, outside = [*res["wrong"].values(), *res["unread"]], res["outside"]
        problems += ["%s: %s" % (path, p) for p in found]
        twice = [k for k in res["marks"] if k in marks]
        if twice:
            problems.append("%s: %d marks that another file of the same set has too, such as %s %s; a set holds one mark each" % (path, len(twice), *twice[0]))
        marks.update(res["marks"])
        if outside:
            notes.append("%s: %d lines left out%s" % (path, len(outside), "" if counts else ", " + outside[0]))
    if problems:
        raise Bad("\n".join(problems))
    return marks, notes


def refusal(e, counts):
    """The text of a refusal; its lines quote answers, so --counts gives their number alone."""
    return "refused, %d line(s) say why; they may quote an answer: run it without --counts to read them" % len(str(e).split("\n")) if counts else str(e)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("key")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--against", nargs="+", action="extend", required=True, metavar="FILE")
    ap.add_argument("--counts", action="store_true")
    a = ap.parse_args(argv)
    try:
        key = load_key(a.key)
        (one, out1), (two, out2) = marks_of(key, a.files, a.counts), marks_of(key, a.against, a.counts)
        print("\n".join(agreement(key, one, two, ("the first", "the second"), a.counts) + out1 + out2))
    except Bad as e:
        raise Bad(refusal(e, a.counts))
    return 0


if __name__ == "__main__":
    utf8()
    try:
        sys.exit(main(sys.argv[1:]))
    except Bad as e:
        sys.exit("agree: %s" % e)
