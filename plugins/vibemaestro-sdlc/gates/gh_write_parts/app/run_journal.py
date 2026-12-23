"""The journal of a run: where it lives, open, save, close and prune it, and the runs left open or lost."""
import gate_common as G
import json
import os
import tempfile
import time

from gh_write_parts.domain.constants import ARCHIVED_KEPT, LOST
from gh_write_parts.domain.shapes import sha256
from gh_write_parts.app.failures import Stop


def spec_sha_now(path):
    """The sha256 of the spec file's bytes now, or None when it cannot be read."""
    try:
        with open(path, "rb") as f:
            return sha256(f.read())
    except OSError:
        return None


def journal_dir():
    return os.path.join(G.state_home(), "vibemaestro", "gh-write")


def journal_file(sha):
    return os.path.join(journal_dir(), sha + ".json")


def journals():
    """Every journal in the directory, each with `_file`. One that cannot be read is Infra: it may be an open run, which must not
    be overlooked, so the error names the file for the owner."""
    d, out = journal_dir(), []
    if not os.path.isdir(d):
        return out
    for name in sorted(os.listdir(d)):
        if not name.endswith(".json") or name.startswith("."):
            continue
        p = os.path.join(d, name)
        try:
            with open(p, encoding="utf-8") as f:
                j = json.load(f)
        except (OSError, ValueError) as e:
            raise G.Infra("the journal %s cannot be read: %s" % (p, e))
        if not isinstance(j, dict) or not isinstance(j.get("entries"), dict) or not isinstance(j.get("spec"), str) \
                or not isinstance(j.get("paths"), list):
            raise G.Infra("the journal %s is not a journal of this version (no spec, entries or paths); when it is not an open "
                          "run, the owner may move it out of %s" % (p, d))
        j["_file"] = p
        out.append(j)
    return out


def spec_paths(path):
    """The spellings a run of this spec file is found by: as given (absolute) and with its links resolved."""
    return sorted(set((os.path.abspath(path), os.path.realpath(path))))


def open_runs(sha=None, path=None):
    names = set(spec_paths(path)) if path else set()
    return [j for j in journals() if j.get("state") == "open" and (j["spec"] == sha or names & set(j["paths"]))]


def lost_runs(sha=None, path=None):
    """Closed runs of this spec that left a write whose outcome is unknown (it may have landed, the list did not show it): a
    rerun could post it twice, so they block the spec until the owner has looked and moved the journal out of the directory."""
    names = set(spec_paths(path)) if path else set()
    return [j for j in journals() if j.get("state") == "left" and (j["spec"] == sha or names & set(j["paths"]))
            and any(e.get("status") == "left" and e.get("left") == LOST for e in j["entries"].values())]


def the_open_run(path):
    """The one open run of this spec file, None when there is none; Stop when there are several."""
    runs = open_runs(path=path)
    if len(runs) > 1:
        raise Stop("%d open runs of %s: left for the owner" % (len(runs), path))
    return runs[0] if runs else None


def write_json(path, j):
    fd, tmp = tempfile.mkstemp(prefix=".journal-", dir=journal_dir())
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in j.items() if k != "_file"}, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o600)
    return tmp


def save_journal(j):
    """Write the journal back, only while its file still holds this run (another process may have closed it meanwhile)."""
    try:
        with open(j["_file"], encoding="utf-8") as f:
            now = json.load(f)
    except (OSError, ValueError) as e:
        raise G.Infra("the journal %s cannot be read back: %s" % (j["_file"], e))
    if not isinstance(now, dict) or now.get("run") != j["run"]:
        raise Stop("journal: %s no longer holds run %s: left for the owner" % (j["_file"], j["run"]))
    os.replace(write_json(j["_file"], j), j["_file"])


def open_journal(spec, given):
    """Op 1: the run's journal <spec sha256>.json, which exists only while the run is open. It is written whole into a temporary
    file and linked into place (os.link fails when the name exists), so two runs of the same bytes never both start and no
    reader ever sees a half-written journal."""
    d = journal_dir()
    os.makedirs(d, mode=0o700, exist_ok=True)
    if open_runs(sha=spec.sha, path=given):
        raise Stop("journal: an unfinished run of this spec is open: recover it (--recover) or tell the owner")
    if lost_runs(sha=spec.sha, path=given):
        raise Stop("journal: a run of this spec left a write whose outcome is unknown: the owner looks first")
    j = {"spec": spec.sha, "paths": spec_paths(given), "n": spec.n, "state": "open", "run": os.urandom(8).hex(),
         "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "entries": {}}
    p = journal_file(spec.sha)
    tmp = write_json(p, j)
    try:
        for attempt in (1, 2):
            try:
                os.link(tmp, p)
                break
            except FileExistsError:
                held = _read(p)
                if attempt == 2 or held is None or held.get("state") == "open":
                    raise Stop("journal: another run of this spec holds %s" % p)
                try:                                    # a closed run that never moved aside (a crash while closing)
                    os.rename(p, os.path.join(journal_dir(), "%s.%s.json" % (spec.sha, held.get("run") or "closed")))
                except FileNotFoundError:
                    pass
    finally:
        os.unlink(tmp)
    j["_file"] = p
    prune_archived()
    return j


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else None
    except (OSError, ValueError):
        return None


def close_journal(j, state):
    """The run is over: its journal moves aside to <sha>.<run>.json first, by the process that closed it, and then records its
    end there. A crash in between leaves an open run under its archive name, which recovery still finds; <sha>.json is free."""
    dest = os.path.join(journal_dir(), "%s.%s.json" % (j["spec"], j["run"]))
    held = _read(j["_file"])
    if not held or held.get("run") != j["run"]:
        raise Stop("journal: %s no longer holds run %s: left for the owner" % (j["_file"], j["run"]))
    if j["_file"] != dest:
        try:
            os.rename(j["_file"], dest)
        except FileNotFoundError:
            raise Stop("journal: run %s was closed by another process meanwhile" % j["run"])
        j["_file"] = dest
    j["state"] = state
    j["closed"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    save_journal(j)


def prune_archived():
    """Keep the newest ARCHIVED_KEPT closed runs. Only a run that closed cleanly (done, undone) is ever deleted: an open run
    under its archive name, or one that left a state for the owner, stays whatever its age."""
    d, old = journal_dir(), []
    for n in os.listdir(d):
        if n.count(".") == 2 and n.endswith(".json"):
            held = _read(os.path.join(d, n))
            if not held or held.get("state") not in ("done", "undone"):
                continue
            try:
                old.append((os.path.getmtime(os.path.join(d, n)), n))
            except OSError:
                pass
    for _t, n in sorted(old)[:-ARCHIVED_KEPT] if len(old) > ARCHIVED_KEPT else []:
        try:
            os.unlink(os.path.join(d, n))
        except OSError:
            pass
