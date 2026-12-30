"""The inputs of tests/test-baton-trash.sh.

  make <plugin> <out> <Stops> <act body> [<undo body> [<top lines>]]   a baton (Params: dir=path) with the skill's gate and dispatch
  table <plugin>                                                       every row of the check table: `ok|bad <label>` lines
  mounts <plugin> <scratch dir>                                        the cases that need a second mount, with a told `mount()`
  age <record> <seconds>                                               an item as if moved that long ago: its two records, in step
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile


def baton(plugin, stops, act, undo="echo none", top=""):
    with open(os.path.join(plugin, "skills", "batonrun", "SKILL.md"), encoding="utf-8") as f:
        text = re.search(r"<!-- baton-skeleton -->\n```bash\n(.*?)```", f.read(), re.S).group(1)
    gate = text[text.index("set -euo pipefail"):text.index("gh_state() {")]
    tail = text[text.index('case "$PHASE" in\n  rehearse) act;'):]
    n = len(re.findall(r"(?m)^\s*write ", act)) or 1
    return ("#!/usr/bin/env bash\n# Purpose: a test\n# Targets: {dir} {dir}/** — the folder\n# Blast: it\n# Undo: see below\n"
            "# Pre: none\n# Stops: %s\n# Params: dir=path\n%s%sP_DIR=\"$1\"\n%s\nact() {\n%s\n}\npostcheck() { true; }\n"
            "undo() {\n%s\n}\n%s" % (stops, "# Expect: *\n" * n, gate, top, act, undo, tail))


REFUSED = (
    ("rm", 'write "x $P_DIR" rm -rf -- "$P_DIR"', ""),
    ("unlink", 'write "x $P_DIR" unlink "$P_DIR"', ""),
    ("shred", 'write "x $P_DIR" shred -u "$P_DIR"', ""),
    ("find -delete", 'write "x $P_DIR" find "$P_DIR" -name "*.log" -delete', ""),
    ("find -exec rm", 'write "x $P_DIR" find "$P_DIR" -type f -exec rm -f {} +', ""),
    ("find -exec sh -c rm", "write \"x $P_DIR\" find \"$P_DIR\" -type f -exec sh -c 'rm \"$1\"' _ {} ';'", ""),
    ("a program by its path", 'write "x $P_DIR" /bin/rm -rf "$P_DIR"', ""),
    ("an escaped name", 'write "x $P_DIR" \\rm -rf "$P_DIR"', ""),
    ("sudo", 'write "x $P_DIR" sudo rm -rf "$P_DIR"', ""),
    ("xargs", 'write "x $P_DIR" sweep', 'sweep() { find "$P_DIR" -print0 | xargs -0 rm -f; }'),
    ("a function that write() runs", 'write "x $P_DIR" sweep', 'sweep() {\n  local f\n  for f in "$P_DIR"/*; do rm -- "$f"; done\n}'),
    ("a function that runs its arguments", 'write "x $P_DIR" retry rm -rf "$P_DIR"', 'retry() { "$@" || "$@"; }'),
    ("bash -c, single quotes", "write \"x $P_DIR\" bash -c 'cd /srv && rm -rf old'", ""),
    ("bash -ec, double quotes", 'write "x $P_DIR" bash -ec "rm -rf \\"/srv/old\\""', ""),
    ("trap", "trap 'rm -rf /srv/old' EXIT\nwrite \"x $P_DIR\" true", ""),
    ("after another command", 'write "x $P_DIR" sweep', 'sweep() { mkdir -p /srv/a && rm -rf /srv/b; }'),
    ("a plan line with a substitution", 'write "x $(date +%Y) $P_DIR" rm -rf "$P_DIR"', ""),
    ("an operand it cannot read", 'write "x $P_DIR" rm -rf "$(cat list)"', ""),
    ("a temp and another path", 'write "x $P_DIR" rm -rf "$T" "$P_DIR"', 'T=$(mktemp -d)'),
    ("a name mktemp and something else gave", 'write "x $P_DIR" rm -rf "$T"', 'T=$(mktemp -d)\nT="$P_DIR"'),
    ("up from a temp", 'write "x $P_DIR" rm -rf "$T/../old"', 'T=$(mktemp -d)'),
    ("a sibling of a temp", 'write "x $P_DIR" rm -rf "$T"-old', 'T=$(mktemp -d)'),
    ("a loop over a temp and another path", 'write "x $P_DIR" sweep',
     'T=$(mktemp -d)\nsweep() { for f in "$T"/* "$P_DIR"/*; do rm "$f"; done; }'),
    ("bash with an option that takes a word", "write \"x $P_DIR\" bash -euo pipefail -c 'rm -rf old'", ""),
    ("bash -o pipefail -c", "write \"x $P_DIR\" bash -o pipefail -c 'rm -rf old'", ""),
    ("bash --noprofile -ce", "write \"x $P_DIR\" bash --noprofile -ce 'rm -rf old'", ""),
    ("trap --", "trap -- 'rm -rf /srv/old' EXIT\nwrite \"x $P_DIR\" true", ""),
    ("a wrapper with a word of its own", 'write "x $P_DIR" retry 3 rm -rf "$P_DIR"', 'retry() { local n=$1; shift; "$@" || "$@"; }'),
    ("a wrapper around a wrapper", 'write "x $P_DIR" twice sudo rm -rf "$P_DIR"',
     'retry() { local n=$1; shift; "$@" || "$@"; }\ntwice() { retry 2 "$@"; }'),
    ("a wrapper that changes folder", 'write "x $P_DIR" in_dir "$P_DIR" rm -rf old', 'in_dir() { (cd "$1" && shift && "$@"); }'),
    ("sudo in a name", 'write "x $P_DIR" sweep', 'SUDO=sudo\nsweep() { $SUDO rm -rf "$P_DIR"; }'),
    ("ionice", 'write "x $P_DIR" ionice -c3 rm -rf "$P_DIR"', ""),
    ("a temp name that read fills again", 'write "x $P_DIR" sweep', 'T=$(mktemp -d)\nsweep() { read -r T < list; rm -rf "$T"; }'),
    ("a function that evals its arguments", 'write "x $P_DIR" run rm -rf "$P_DIR"', 'run() { eval "$@"; }'),
    ("a function that hands them to bash -c", 'write "x $P_DIR" run rm -rf "$P_DIR"', 'run() { bash -c "$*"; }'),
    ("a function that hands them to flock", 'write "x $P_DIR" locked rm -rf "$P_DIR"', 'locked() { flock /tmp/l "$@"; }'),
    ("a wrapper with a label", 'write "x $P_DIR" step cleanup rm -rf "$P_DIR"', 'step() { echo "$1"; shift; "$@"; }'),
    ("a wrapper that slices its words", 'write "x $P_DIR" in_dir /srv rm -rf old', 'in_dir() { cd "$1" && "${@:2}"; }'),
    ("flock on a file", 'write "x $P_DIR" flock /tmp/l rm -rf "$P_DIR"', ""),
    ("flock with options", 'write "x $P_DIR" flock -w 5 lock rm -rf "$P_DIR"', ""),
    ("a wrapper after a plan line with a substitution", 'write "remove $P_DIR ($(du -sh "$P_DIR" | cut -f1))" retry rm -rf -- "$P_DIR"',
     'retry() { "$@" || "$@"; }'),
    ("a wrapper with a substitution for its own word", 'write "x $P_DIR" retry "$(nproc)" rm -rf "$P_DIR"',
     'retry() { local n=$1; shift; "$@" || "$@"; }'),
    ("a wrapper with an option that takes a word", 'write "x $P_DIR" run -l label rm -rf "$P_DIR"',
     'run() {\n  if [ "$1" = -l ]; then\n    echo "$2"\n    shift 2\n  fi\n  "$@"\n}'),
    ("a wrapper with an option loop", 'write "x $P_DIR" run -l cleanup rm -rf "$P_DIR"',
     'run() {\n  local label=""\n  while [ $# -gt 0 ]; do\n    case "$1" in\n      -l) label=$2; shift ;;\n      -q) ;;\n      *) break ;;\n'
     '    esac\n    shift\n  done\n  echo "$label"\n  "$@"\n}'),
    ("a wrapper that shifts in an if", 'write "x $P_DIR" in_dir /srv/app rm -rf old', 'in_dir() { if cd "$1"; then shift; "$@"; fi; }'),
    ("a wrapper with a label it may lack", 'write "x $P_DIR" step cleanup rm -rf "$P_DIR"',
     'step() { if [ $# -gt 1 ]; then echo "$1"; shift; "$@"; fi; }'),
    ("a wrapper that shifts up to --", 'write "x $P_DIR" run a b c -- rm -rf "$P_DIR"',
     'run() { while [ "$1" != -- ]; do shift; done; shift; "$@"; }'),
    ("a wrapper given a folder named like a program", 'write "x $P_DIR" in_dir /var/lib/docker rm -rf old', 'in_dir() { ( cd "$1" && shift && "$@" ); }'),
    ("flock on a file named like a program", 'write "x $P_DIR" flock /var/lock/git rm -rf "$P_DIR"', ""),
    ("a wrapper with getopts", 'write "x $P_DIR" run -l cleanup -d /srv/app rm -rf "$P_DIR"',
     'run() { local o OPTIND=1; while getopts l:d: o; do :; done; shift $((OPTIND-1)); "$@"; }'),
    ("a folder named like a wrapper", 'write "x $P_DIR" in_dir "$P_DIR/env" rm -rf old', 'in_dir() { ( cd "$1" && shift && "$@" ); }'),
    ("a folder named like a function", 'write "x $P_DIR" in_dir build rm -rf old', 'build() { :; }\nin_dir() { ( cd "$1" && shift && "$@" ); }'),
    ("an array", 'write "x $P_DIR" "${C[@]}"', 'C=(rm -rf "$P_DIR")'),
    ("a bare rm for a remote host", 'write "x $P_DIR" ssh host rm -rf /srv/old', ""),
    ("a program with a slash before it", 'write "x $P_DIR" in_dir bin/git rm -rf old', 'in_dir() { ( cd "$1" && shift && "$@" ); }'),
    ("a bare rm at the end of a subshell", 'write "x $P_DIR" prune', 'prune() { (cd "$P_DIR" && ls -1t *.tgz | tail -n +6 | xargs rm); }'),
    ("a bare rm at the end of a substitution", 'write "x $P_DIR" prune', 'prune() { echo "gone: $(find "$P_DIR" -name "*.tgz" | xargs rm)"; }'),
    ("a bare rm at a line break in a quoted substitution", 'write "x $P_DIR" prune',
     'prune() {\n  echo "kept: $(\n    ls -1t *.tgz | tail -n +6 | xargs -r rm\n    ls | wc -l\n  )"\n}'),
    ("a script of several lines in quotes", 'write "x $P_DIR" bash -c \'\n  cd /srv\n  rm -rf old\n\'', ""),
    ("a command continued over two lines in a quoted substitution", 'write "x $P_DIR" prune',
     'prune() { echo "removed: $(find "$P_DIR" -name "*.log" \\\n    -mtime +30 -print -delete | wc -l)"; }'),
    ("a bare case label", 'write "x $P_DIR" use', 'use() { case "$1" in rm|del) echo a ;; esac; }'),
    ("an escaped name behind a wrapper", 'write "x $P_DIR" retry \\rm -rf "$P_DIR"', 'retry() { "$@" || "$@"; }'),
    ("a quoted program", 'write "x $P_DIR" "rm" -rf "$P_DIR"', ""),
    ("doas -u", 'write "x $P_DIR" doas -u bob rm -rf "$P_DIR"', ""),
    ("undo()'s helper by a quoted name", 'write "x $P_DIR" "gone"', 'gone() { rm -rf "$P_DIR"; }', 'write "y" gone'),
    ("a function undo() and a trap call", 'write "x $P_DIR" true', 'gone() { rm -rf "$P_DIR"; }\ntrap "gone" EXIT', 'write "y" gone'),
    ("a function undo() shares with the act", 'write "x $P_DIR" sweep', 'sweep() { rm -rf "$P_DIR"; }', 'write "y" sweep'),
)
PASSED = (
    ("a temp file", 'write "x $P_DIR" use', 'T=$(mktemp)\nuse() { echo a > "$T"; rm -f -- "$T"; }'),
    ("a temp folder in a trap", 'write "x $P_DIR" true', 'T="$(mktemp -d "${TMPDIR:-/tmp}/x.XXXXXX")"\ntrap \'rm -rf "$T"\' EXIT'),
    ("a path below a temp", 'write "x $P_DIR" rm -f "${T}/a" "$T"/b >/dev/null 2>&1', 'T=$(mktemp -d)'),
    ("a name made from a temp", 'write "x $P_DIR" rm -f "$O"', 'T=$(mktemp -d)\nO="$T/out.json"'),
    ("a loop below a temp", 'write "x $P_DIR" sweep', 'T=$(mktemp -d)\nsweep() { for f in "$T"/*; do rm "$f"; done; }'),
    ("a local temp", 'write "x $P_DIR" use',
     'use() {\n  local t=""\n  t=$(mktemp "$P_DIR/.x.XXXXXX")\n  mv "$t" "$P_DIR/a" || rm -f "$t"\n}'),
    ("a temp in a double-quoted trap", 'write "x $P_DIR" true', 'T=$(mktemp -d)\ntrap "rm -rf \'$T\'" EXIT'),
    ("a temp with a default", 'write "x $P_DIR" rm -rf "${T:-}" ${T:+"$T"}', 'T=$(mktemp -d)'),
    ("a temp made real", 'write "x $P_DIR" rm -rf "$T"', 'T=$(umask 077; mktemp -d)\nT=$(cd "$T" && pwd -P)'),
    ("an array of temps", 'write "x $P_DIR" rm -f "${T[@]}"', 'T=("$(mktemp)" "$(mktemp)")\nT+=("$(mktemp)")'),
    ("a temp made real in one step", 'write "x $P_DIR" rm -rf "$T" "$U"',
     'T=$(cd "$(mktemp -d)" && pwd -P)\nU=$(realpath "$(TMPDIR=/var/tmp mktemp -d)")'),
    ("another program's rm behind a wrapper",
     'write "x $P_DIR" retry docker rm -f app\nwrite "x $P_DIR" retry git rm -q --cached a\nwrite "x $P_DIR" retry npm rm b', 'retry() { "$@" || "$@"; }'),
    ("a remote rm behind a wrapper with a word of its own",
     'write "x $P_DIR" retry 3 ssh host "rm -rf /srv/old"\nwrite "x $P_DIR" retry 3 docker exec app sh -c "rm -rf /x"',
     'retry() { local n=$1; shift; "$@" || "$@"; }'),
    ("another program's rm behind a wrapper with an option of its own", 'write "x $P_DIR" run docker rm -f app',
     'run() { if [ "$1" = -q ]; then shift; "$@" >/dev/null; else "$@"; fi; }'),
    ("another program's rm behind a wrapper that slices twice", 'write "x $P_DIR" retry 3 docker rm app', 'retry() { "${@:2}" || "${@:2}"; }'),
    ("a quoted case label, a quoted word, a comment, a here-document",
     'write "x $P_DIR" use  # rm -rf old', 'use() {\n  case "$1" in "rm") echo "rm" ;; esac\n  cat <<X\nrm -rf old\nX\n}'),
    ("find -exec rm below a temp", 'write "x $P_DIR" find "$T" -type f -exec rm -f {} +', 'T=$(mktemp -d)'),
    ("a word in quotes for another program", 'write "x $P_DIR" ssh host "rm" -rf /srv/old\nwrite "x $P_DIR" docker compose "rm" -f', ""),
    ("a script of several lines for another host", 'write "x $P_DIR" ssh host \'\n  find . -name "*.log" -delete\n\'', ""),
    ("a read continued over two lines in a quoted substitution", 'echo "size: $(du -sk \\\n  "$P_DIR" | cut -f1)"\nwrite "x $P_DIR" true', ""),
    ("docker run --rm", 'write "x $P_DIR" docker run --rm img ls', ""),
    ("a remote rm behind a function that evals", "write \"x $P_DIR\" run ssh host 'rm -rf /srv/old'", 'run() { eval "$*"; }'),
    ("another program's rm behind $SUDO and flock", 'write "x $P_DIR" use\nwrite "x $P_DIR" flock /tmp/l git rm -q a',
     'SUDO=sudo\nuse() { $SUDO docker rm -f app; }'),
    ("a search for the word rm", 'find "$P_DIR" -name "*.sh" -exec grep -n "rm" {} +\nwrite "x $P_DIR" true', ""),
    ("find -exec git rm --cached", 'write "x $P_DIR" find "$P_DIR" -exec git rm --cached {} +', ""),
    ("undo()'s helper, its name in a plan line", 'echo "restore works"\nwrite "remove or restore $P_DIR" true',
     'restore() { rm -rf -- "$P_DIR"; }', 'write "y" restore'),
    ("undo()", 'write "x $P_DIR" true', "", 'write "remove" rm -rf -- "$P_DIR"'),
    ("what only undo() calls", 'write "x $P_DIR" true', 'gone() { rm -rf -- "$P_DIR"; }\ndrop() { gone; }', 'write "remove" drop'),
    ("rmdir", 'write "x $P_DIR" rmdir "$P_DIR"', ""),
    ("a word that is not the command", 'echo "rm -rf is refused"\nwrite "rm $P_DIR" echo "rm"', ""),
    ("git rm, another program", 'write "x $P_DIR" git rm -q --cached a', ""),
    ("a remote host", "write \"x $P_DIR\" ssh host 'rm -rf /srv/old'", ""),
    ("the trash", 'write "x $P_DIR" baton-trash "$P_DIR"', "", 'write "back" baton-trash --undo "$P_DIR"'),
)
MARK = "removes files for good"


def table(plugin):
    sys.path.insert(0, os.path.join(plugin, "scripts"))
    spec = importlib.util.spec_from_file_location("baton_under_test", os.path.join(plugin, "scripts", "baton.py"))
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    d = tempfile.mkdtemp()

    def check(text):
        path = os.path.join(d, "b.sh")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        with contextlib.redirect_stdout(io.StringIO()):
            return [p for _n, p in b.check_script(b.Script(path))]

    def problems(stops, label, act, top, undo="echo none"):
        return check(baton(plugin, stops, act, undo, top))

    def say(good, label, got):
        print("%s %s%s" % ("ok" if good else "bad", label, "" if good else " — got: %s" % "; ".join(got)[:300].replace("\n", " ")))

    for row in REFUSED:
        got = problems("none", *row)
        mine = [p for p in got if MARK in p]
        say(bool(mine) and mine == got and "baton-trash" in mine[0] and "Stops: irreversible-delete" in mine[0],
            "[refuse] %s: the only problem, and its line names both ways" % row[0], got or ["(nothing)"])
        got = problems("irreversible-delete", *row)
        say(not got, "[declared] %s: passes once declared" % row[0], got)
    for row in PASSED:
        got = problems("none", *row)
        say(not got, "[pass] %s" % row[0], got)
    got = problems("none", "", 'baton-trash "$P_DIR"\nwrite "x $P_DIR" true', "")
    say(any("outside write()" in p for p in got), "[refuse] baton-trash outside write()", got)
    got = problems("none", "", 'write "x $P_DIR" baton-trash "$P_DIR/refs/heads/old"', "")
    say(any("irreversible-delete" in p for p in got), "[refuse] baton-trash on a git ref file is a stop act", got)
    got = problems("none", "", 'write "x $P_DIR" drop', 'drop() { baton-trash "$HOME/.claude/settings.json"; }')
    say(any("security-boundary" in p for p in got), "[refuse] baton-trash on a Claude Code settings file is a stop act", got)

    kits = ["kit:" + n[:-3] for n in sorted(os.listdir(os.path.join(plugin, "batons"))) if n.endswith(".sh")]
    kinds = os.path.join(plugin, "templates", "baton-kinds")
    copies = [n[:-3] for n in sorted(os.listdir(kinds)) if n.endswith(".sh")]
    print("count %d kits, %d kinds" % (len(kits), len(copies)))
    for word in kits + ["kind:" + k for k in b.CALLABLE_KINDS]:
        got = [p for _n, p in b.check_script(b.Script(word))]
        say(not got, "[pass] %s, as shipped" % word, got)
    for name in copies:                                 # what `new --from` writes: a hand-written baton from then on
        with open(os.path.join(kinds, name + ".sh"), encoding="utf-8") as f:
            got = [p for p in check(f.read().replace("__NAME__", "copy")) if MARK in p]
        say(not got, "[pass] a copy of the kind %s" % name, got)


def load(plugin):
    spec = importlib.util.spec_from_file_location("trash_under_test", os.path.join(plugin, "scripts", "trash.py"))
    t = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(t)
    return t


def mounts(plugin, d):
    """A suite cannot mount: here the folder other/ (and item/inner/, for emptying) answers as another mount, the rest is real."""
    t = load(plugin)
    os.environ["XDG_DATA_HOME"], state = os.path.join(d, "data"), os.path.join(d, "state")
    other = os.path.join(d, "other")
    os.makedirs(os.path.join(other, "work"))
    os.makedirs(state)
    t.mount = lambda p: (1, "far") if (p + "/").startswith(other + "/") or p.endswith("/inner") else (1, "near")
    victim, mine = os.path.join(other, "work", "a"), os.path.join(other, ".Trash-%d" % os.getuid())

    def move():
        with open(victim, "w") as f:
            f.write("x")
        try:
            t.put(victim, state, "run-1", "baton", os.devnull)
            return None
        except t.Refuse as e:
            return str(e)

    def say(good, label):
        print("%s %s" % ("ok" if good else "bad", label))
    os.chmod(other, 0o777)
    why = move()
    say(why is not None and "no sticky bit" in why and os.path.exists(victim) and not os.path.lexists(mine),
        "[place] another mount whose root anyone may write, no sticky bit: refused, the path stays, no trash is made")
    os.chmod(other, 0o1777)
    subprocess.run(["git", "init", "-q", other], check=True)
    say(move() is None and os.listdir(os.path.join(mine, "files")) == ["a"] and os.stat(mine).st_mode & 0o777 == 0o700
        and not os.path.lexists(victim), "[place] another mount with a sticky root: .Trash-<uid> there, mode 700")
    got = subprocess.run(["git", "-C", other, "status", "--porcelain"], capture_output=True, text=True, check=True).stdout
    say(got == "", "[place] …and a repository whose root is that mount does not see it")
    os.chmod(mine, 0o775)
    why = move()
    say(why is not None and "other users may write" in why and os.path.exists(victim) and os.stat(mine).st_mode & 0o777 == 0o775,
        "[place] …once its group may write there: refused, the path and the mode stay")
    os.chmod(mine, 0o755)
    say(move() is None and sorted(os.listdir(os.path.join(mine, "files"))) == ["a", "a.2"] and os.stat(mine).st_mode & 0o777 == 0o700,
        "[place] …once others may only read it: closed to 700 and used, the item in it stays")
    os.chmod(mine, 0o755)
    chmod, t.os.chmod = os.chmod, lambda *a, **k: None  # a file system that keeps no modes answers so
    why = move()
    t.os.chmod = chmod
    say(why is not None and "cannot be closed" in why and os.path.exists(victim), "[place] …and where it cannot be closed: refused, the path stays")

    item = os.path.join(d, "item")
    os.makedirs(os.path.join(item, "inner"))
    for name in ("a", "inner/b"):
        open(os.path.join(item, name), "w").close()
    try:
        t.wipe(item, (1, "near"))
        why = ""
    except t.Refuse as e:
        why = str(e)
    say("another mount" in why and os.path.exists(os.path.join(item, "a")) and os.path.exists(os.path.join(item, "inner", "b")),
        "[empty] an item with another mount inside: nothing of it is removed")


def held(trash):
    """What lies in a trash, but the kit's own late… items: path, mode, inode, size, time and bytes, a line each."""
    for d, dirs, names in sorted(os.walk(trash)):
        for p in sorted(os.path.join(d, n) for n in names + dirs):
            st, rel = os.lstat(p), os.path.relpath(p, trash)
            if rel in ("files", "info") or "/late" in rel:
                continue
            body = open(p, "rb").read() if os.path.isfile(p) and not os.path.islink(p) else os.path.islink(p) and os.readlink(p)
            print(rel, oct(st.st_mode), st.st_ino, st.st_size, st.st_mtime_ns, body)


def age(path, seconds):
    with open(path, encoding="utf-8") as f:
        r = json.load(f)
    r["time"] -= seconds
    with open(path, "w", encoding="utf-8") as f:
        json.dump(r, f)
    info = os.path.join(r["place"], "info", r["name"] + ".trashinfo")
    with open(info, encoding="utf-8") as f:
        text = f.read()
    with open(info, "w", encoding="utf-8") as f:
        f.write(re.sub(r"(X-Vibemaestro=\w+) \d+ ", r"\1 %d " % r["time"], text))


if __name__ == "__main__":
    if sys.argv[1] == "mounts":
        mounts(*sys.argv[2:])
    elif sys.argv[1] == "held":
        held(sys.argv[2])
    elif sys.argv[1] == "age":
        age(sys.argv[2], int(sys.argv[3]))
    elif sys.argv[1] == "make":
        with open(sys.argv[3], "w", encoding="utf-8") as out:
            out.write(baton(sys.argv[2], *sys.argv[4:]))
    else:
        table(sys.argv[2])
