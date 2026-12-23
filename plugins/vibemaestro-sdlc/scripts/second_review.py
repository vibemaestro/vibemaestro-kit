#!/usr/bin/env python3
"""Whether the built-in /code-review (effort high) runs beside review round 1 on a diff, by `review.second` (rule before-ready item 5).

    python3 second_review.py <base> [--root DIR]        (for example `origin/main`; the head is the checkout's HEAD)

The changed paths are those of `git diff <base>...HEAD`, read with core.quotePath off (a name outside ASCII stays as it is, not
C-quoted), NUL-separated, and with --no-renames (a file moved out of a high-risk directory still shows its old path). A path is code
when it is outside kb/ and not Markdown.
`review.second`: "off" skips; "always" runs when any changed path is code; "high_risk" runs when a code path matches a glob of
`review.second_paths` (null or empty: never). rc 0 with one line `run: <why>` or `skip: <why>`; 64 bad usage, an invalid config or a base git cannot diff.

Standard library only, Python 3.8+.
"""
import os
import subprocess
import sys

sys.dont_write_bytecode = True
import sdlc_config as C  # noqa: E402


def second_review(cfg, paths):
    """("run" | "skip", why) for a diff that changes `paths`."""
    mode, globs = cfg["review"]["second"], cfg["review"]["second_paths"] or []
    code = [p for p in paths if not p.startswith("kb/") and not p.lower().endswith(".md")]
    if mode == "off":
        return "skip", "review.second is off"
    if mode == "high_risk":
        hit = [p for p in code if any(C.glob_match(g, p) for g in globs)]
        return (("run", "review.second is high_risk and %s matches review.second_paths" % hit[0]) if hit else
                ("skip", "review.second is high_risk and no code file matches review.second_paths"))
    return (("run", "review.second is always and %s is code" % code[0]) if code else
            ("skip", "review.second is always and no changed file is code (only kb/ or Markdown)"))


def main(argv):
    root = os.getcwd()
    if len(argv) == 3 and "--root" in argv[:2]:
        i = argv.index("--root")
        root, argv = argv[i + 1], argv[:i] + argv[i + 2:]
    if len(argv) != 1 or argv[0].startswith("-"):
        sys.stderr.write("usage: second_review.py <base> [--root DIR]\n")
        return 64
    root = C.repo_root(root)
    cfg, probs, _present = C.load(root, quiet=True)
    if probs:
        sys.stderr.write(C.render_problems(probs) + "\n")
        return 64
    r = subprocess.run(["git", "-C", root, "-c", "core.quotePath=false", "diff", "-z", "--name-only", "--no-renames",
                        argv[0] + "...HEAD"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode:
        sys.stderr.write("second_review: git diff %s...HEAD failed: %s\n" % (argv[0], r.stderr.decode("utf-8", "replace").strip()))
        return 64
    verdict, why = second_review(cfg, [p for p in r.stdout.decode("utf-8", "surrogateescape").split("\0") if p])
    sys.stdout.write("%s: %s\n" % (verdict, why))
    return 0


if __name__ == "__main__":
    for _s in filter(None, (sys.stdout, sys.stderr)):   # Windows writes a pipe in the system code page
        _s.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main(sys.argv[1:]))
