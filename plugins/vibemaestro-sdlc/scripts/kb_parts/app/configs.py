"""`kb.py init`, `config check` and `config migrate`."""
import init_setup
import json
import os
import re
import rule_packs
import rules as R
import sdlc_config as C
import sys
import vsdlc

from kb_parts.app.repository import kb_plan


def cmd_init(root, args):
    """`init` (see init_setup.py): the `kb/` scaffold, `.vibemaestro/sdlc.json`, the rules scaffold; `--adopt` for a repo that has process files."""
    return init_setup.run(root, args, kb_plan, cmd_config_check, config_notices)


def _paragraphs(text):
    """Normalised paragraphs (lower case, single spaces) of 120 characters or more, frontmatter removed."""
    body = vsdlc.strip_front(text)
    out = set()
    for para in re.split(r"\n\s*\n", body):
        norm = " ".join(para.lower().split())
        if len(norm) >= 120:
            out.add(norm)
    return out


def config_notices(root, cfg):
    """[stdout lines] for a VALID config: rule collisions, unknown disables, missing dirs, duplicate paragraphs, review items."""
    out = []
    plugin = vsdlc.plugin_root()
    rcfg = cfg["rules"]
    for d in rcfg["dirs"]:
        if not os.path.isdir(os.path.join(root, *d.split("/"))):
            out.append("WARNING rules.dirs: %s is not a directory here (nothing is delivered from it)" % d)
    packs, problems = rule_packs.load(root, root)
    plugin_names = {n for n, _t in R.load_rules(plugin)} | {n for _p, _d, prs in packs for n, _t in prs}
    for n in rcfg["disable"]:
        full = R.canonical(R.rule_file_name(n))         # an old name is warned about once below (note `renamed`)
        if full == vsdlc.CORE_NAME:
            out.append("WARNING rules.disable: %s is the process core, it is always delivered" % full)
        elif full not in plugin_names:
            out.append("WARNING rules.disable: %s matches no plugin rule" % n)
    rules, paths, notes = R.load_all(plugin, root, rcfg, keep=(vsdlc.CORE_NAME,), packs=packs)
    out.extend(vsdlc.pack_warnings(notes, problems, limit=None)[0])
    mine = R.pack_of(notes)
    for kind, name, detail in notes:
        if kind == "replaced":
            out.append("WARNING rule %s/%s replaces the plugin rule of the same name" % (detail, name))
        elif kind == "pack-replaced":
            out.append("WARNING rule %s/%s replaces the rule of the same name in the rule pack of %s" % (detail[1], name, vsdlc._short(detail[0])))
        elif kind == "renamed":
            out.append("WARNING rules.disable: %s was renamed to %s; the old name still works, use the new one" % (name, detail))
        elif kind == "old-name":
            out.append("WARNING rule %s/%s has the old name of the plugin rule %s and replaces it; the old name still works, rename "
                       "the file" % (detail[0], name, detail[1]))
        elif kind == "core-name":
            out.append("WARNING rule %s/%s has the name of the process core, which always comes from the plugin: this file is "
                       "not delivered; rename it" % (detail, name))
        elif kind == "shadowed":
            out.append("WARNING rule %s/%s has the name of %s/%s: only the first directory in rules.dirs is delivered; rename one"
                       % (detail[0], name, detail[1], detail[2]))
    repo_files = {n: paths[n] for n, _t in rules
                  if n not in mine and not paths[n].startswith(os.path.join(plugin, R.RULES_DIR) + os.sep)}
    texts = dict(rules)
    plugin_paras = {}
    for n, t in rules:
        if n not in repo_files:
            for para in _paragraphs(t):
                plugin_paras.setdefault(para, n)
    for n in sorted(repo_files):
        for para in sorted(_paragraphs(texts[n])):
            if para in plugin_paras:
                out.append("WARNING duplicate paragraph: %s repeats %s (\"%s...\"); delete one of them so it is not reminded twice"
                           % (os.path.relpath(repo_files[n], root), plugin_paras[para], para[:50]))
    if C.round_never_matches(cfg["commits"]["round_pattern"]):
        out.append("WARNING commits.round_pattern %s" % C.ROUND_NEVER_MATCHES)
    if cfg["current_state"]["gate"].startswith("external:"):
        out.append("REVIEW current_state.gate: %s runs a script of this repo (locally the working tree's, in CI the base "
                   "ref's); read it like code you are about to run" % cfg["current_state"]["gate"])
    return out


def cmd_config_migrate(root, write):
    """`kb.py config migrate [--write]`: the config carried up to the plugin's schema (sdlc_config.MIGRATIONS). Without --write
    it prints the result and changes nothing."""
    data, probs, present = C._read(root)
    if not present:
        sys.stdout.write("%s: no config file; nothing to migrate\n" % C.CONFIG_REL)
        return 0
    if probs:
        sys.stderr.write("kb: %s\n" % C.render_problems(probs))
        return 65
    try:
        out, steps = C.migrate(data)
    except ValueError as e:
        sys.stderr.write("kb: %s: %s\n" % (C.CONFIG_REL, e))
        return 65
    if not steps:
        sys.stdout.write("%s is schema %d, the schema this plugin reads: nothing to migrate\n" % (C.CONFIG_REL, out.get("schema", 1)))
        return 0
    bad = C.problems(out)
    if bad:
        sys.stderr.write("kb: the migrated config would be invalid, nothing written:\n%s\n" % C.render_problems(bad))
        return 65
    text = json.dumps(out, indent=2, ensure_ascii=False) + "\n"
    if write:
        tmp = C.config_path(root) + ".migrate.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, C.config_path(root))
        finally:
            if os.path.lexists(tmp):
                os.unlink(tmp)
        sys.stdout.write("%s migrated to schema %d (steps %s); review the diff and commit it\n"
                         % (C.CONFIG_REL, steps[-1], ", ".join(map(str, steps))))
    else:
        sys.stdout.write(text)
    return 0


def cmd_config_check(root):
    cfg, probs, present = C.load(root, quiet=True)
    if not present:
        sys.stdout.write("%s: no config file; the defaults apply (they equal the behaviour of a repo without one)\n" % C.CONFIG_REL)
        return 0
    lines = []
    if not probs:
        lines = config_notices(root, cfg)
    if probs:
        sys.stderr.write("kb: %s is invalid (%d problem(s)):\n%s\n" % (C.CONFIG_REL, len(probs), C.render_problems(probs)))
    else:
        sys.stdout.write("%s is valid (schema %d)\n" % (C.CONFIG_REL, cfg["schema"]))
        lines = ["WARNING %s: %s" % (k, why) for k, why in C.load_notes(root)] + lines
    for ln in lines:
        sys.stdout.write(ln + "\n")
    return 65 if probs else 0
