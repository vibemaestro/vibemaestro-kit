"""The marketplace file: its entries, what may change in it, the version keys a manifest carries."""
import json

from release_parts.domain.constants import MARKETPLACE


def marketplace_entries(data):
    """{name: source as canonical JSON} of a marketplace document."""
    out = {}
    plugins = data.get("plugins") if isinstance(data, dict) else None
    for p in plugins if isinstance(plugins, list) else []:
        if isinstance(p, dict) and isinstance(p.get("name"), str):
            out[p["name"]] = json.dumps(p.get("source"), sort_keys=True)
    return out


def _no_description(v):
    if isinstance(v, dict):
        return {k: _no_description(x) for k, x in v.items() if not (k == "description" and isinstance(x, str))}
    if isinstance(v, list):
        return [_no_description(x) for x in v]
    return v


def marketplace_drift(old, now, removed=()):
    """What an ordinary PR may not do to the marketplace: anything but `description` texts (string values), entries appended
    at the end and the entries of plugins `removed` whole. Names are compared exactly: `Alpha` and `alpha` are two names."""
    if not isinstance(now, dict):
        return ["%s is not a JSON object" % MARKETPLACE] if now is not None or old is not None else []
    out = []
    names = [p.get("name") for p in now.get("plugins", []) if isinstance(p, dict)] if isinstance(now.get("plugins"), list) else []
    names = [json.dumps(n, sort_keys=True) if not isinstance(n, str) else n for n in names]     # an odd name is still compared
    dups = sorted(set(n for n in names if names.count(n) > 1))
    if dups:
        out.append("%s: the entry name %s appears more than once" % (MARKETPLACE, ", ".join(map(str, dups))))
    if not isinstance(old, dict):
        return out
    o, n = _no_description(old), _no_description(now)
    op, np_ = o.pop("plugins", None), n.pop("plugins", None)
    if o != n:
        keys = sorted(set(o) | set(n))
        out.append("%s: %s changed in an ordinary PR (only descriptions and appended entries may)"
                   % (MARKETPLACE, ", ".join(k for k in keys if o.get(k) != n.get(k))))
    op = [e for e in op if not (isinstance(e, dict) and isinstance(e.get("name"), str) and e["name"] in removed)] if isinstance(op, list) else []
    if not isinstance(np_, list) or np_[:len(op)] != op:
        out.append("%s: an entry of the merge-base is removed, moved or changed (a source, a ref): it would ship something "
                   "else; an ordinary PR only appends entries" % MARKETPLACE)
    return out


def version_keys(data, at=""):
    """Every `version` key of a JSON value, as (path, value) pairs."""
    out = []
    if isinstance(data, dict):
        for k, v in data.items():
            p = "%s.%s" % (at, k) if at else k
            if k == "version":
                out.append((p, json.dumps(v, sort_keys=True)))
            out += version_keys(v, p)
    elif isinstance(data, list):
        for i, v in enumerate(data):
            out += version_keys(v, "%s[%d]" % (at, i))
    return out


def json_or_none(raw):
    try:
        return json.loads(raw if isinstance(raw, str) else raw.decode("utf-8", "replace"))
    except ValueError:
        return None
