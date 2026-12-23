"""The plan status as text."""
import kb_index


def render(st):
    n = len(st["rows"])
    out = ["%s: %d row%s · GitHub: %s" % (st["plan"], n, "" if n == 1 else "s", st["github"])]
    w = max([len(r["id"]) for r in st["rows"]] + [3])
    for r in st["rows"]:
        s = r["state"]
        if s == "merged":
            vs = "".join(" · %s %s%s" % (v["plugin"], v["merged"] or v["planned"] + " (not checked)",
                                          "" if v["merged"] in (None, v["planned"]) else " ≠ planned " + v["planned"])
                         for v in r.get("versions", []))
            detail = "#%d %s%s" % (r["pr"], r["merge"][:7], vs)
        elif s == "PR open":
            detail = "#%d head %s · %s · CI %s" % (r["pr"], r["head"][:7], "draft" if r.get("draft") else "ready", r.get("ci") or "none")
        elif s == "intent open":
            iss = r.get("issue")
            detail = ", ".join(r["intents"][:1]) + (" · issue #%d %s" % (iss["number"], iss["state"].lower()) if iss else "")
        elif s == "dropped":
            detail = r.get("reason", "")
        elif s == "not checked":
            known = ["#%d" % p["number"] for p in r["prs"]] + r["intents"]
            detail = ", ".join(known) if known else "no link written"
        else:
            detail = " · ".join(([("depends on " + ", ".join(r["depends"]))] if r["depends"] else [])
                                + (["@" + r["current"]["sha"][:7]] if r.get("current") else []))
        detail += " · jira %s" % r["jira"] if r.get("jira") else ""
        what = kb_index.cut(r["must"], 60)
        out.append("  %-*s  %-11s  %s%s" % (w, r["id"], s, detail, ("  — " + what) if what else ""))
        for n in r["notes"]:
            out.append("  %-*s  note: %s" % (w, "", n))
    if st["drift"]:
        out.append("drift (%d):" % len(st["drift"]))
        out.extend("  - " + d for d in st["drift"])
    elif st["github_checked"] and not st["github_errors"]:
        out.append("drift: none")
    elif st["github_checked"]:
        out.append("drift: none found, but GitHub was read only in part: a state or drift may be missing")
    for e in st["github_errors"]:
        out.append("not checked: " + e)
    for n in st["notes"]:
        out.append("note: " + n)
    return "\n".join(out)
