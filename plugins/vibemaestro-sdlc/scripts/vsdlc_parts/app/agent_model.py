"""PreToolUse Agent: does this call start a subagent on the parent's model without saying so?"""
import glob
import os
import re

from vsdlc_parts.app.basics import git_out, read_text

# the built-in types that take the parent's model; Plan takes it too, but a design is work for that model
PARENT_MODEL_TYPES = ("generalpurpose", "claude", "explore")
FIELD = re.compile(r"^(name|model)[ \t]*:(.*)$", re.M)


def _type(name):
    """Claude Code finds a type whatever its case and separators: `General Purpose` is `general-purpose`."""
    return re.sub(r"[\s_-]+", "", name).lower()


def _person_chose():
    """The person set the model of every subagent. Under _FORCE Claude Code drops the call's `model` before the hook sees it: a refusal
    would loop."""
    return (os.environ.get("CLAUDE_CODE_SUBAGENT_MODEL", "").strip().lower() not in ("", "inherit")
            or os.environ.get("CLAUDE_CODE_SUBAGENT_MODEL_FORCE", "").strip().lower() in ("1", "true", "yes", "on"))


def unnamed_type(tool_input):
    """The type of a call that would run on the parent's model with no model named, else None."""
    if not isinstance(tool_input, dict) or tool_input.get("model") or _person_chose():
        return None
    kind = tool_input.get("subagent_type")
    if kind is None or kind == "":
        kind = "general-purpose"                    # what Claude Code starts when the call names no type
    return _type(kind) if isinstance(kind, str) and _type(kind) in PARENT_MODEL_TYPES else None


def own_file_sets_model(kind, start):
    """An agent file of the repo or the person has the name `kind` and sets a model. Any such file counts, whichever Claude Code would
    take: a wrong pass leaves the call as it was, a wrong refusal overrides the person's choice.
    shortcut: managed settings and `--agents` are not read, such a call is refused once; read them when someone uses them so."""
    folders, up = [], start
    while up not in folders:
        folders.append(up)
        up = os.path.dirname(up)
    common = git_out(start, "rev-parse", "--path-format=absolute", "--git-common-dir")    # a worktree also gets its main checkout's agents
    folders = [os.path.join(d, ".claude") for d in folders + ([os.path.dirname(common)] if common else [])]
    folders.append(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"))
    for folder in folders:
        for path in glob.iglob(os.path.join(glob.escape(folder), "agents", "**", "*.md"), recursive=True):
            head = (read_text(path) or "").lstrip("\ufeff").split("\n---", 1)[0]
            field = {k: re.sub(r"(^|\s)#.*", "", v).strip().strip("'\"") for k, v in FIELD.findall(head)}
            if _type(field.get("name", "")) == kind and field.get("model"):
                return True
    return False


def refusal(agents):
    """The reason the session reads; `agents` is the config's `agents`."""
    return ("This call names no model, so the subagent would run on this session's own. Call again with `model` set by the work:\n"
            "- search, reading, summarising, measuring, listing: `sonnet`, or the agent `vibemaestro-sdlc:researcher` on `%s` (it has no shell)\n"
            "- code, making a product: `%s`\n"
            "- review, grading: `%s`\n"
            "Mixed or not sure: as for code." % (agents["search_model"], agents["worker_model"], agents["review_model"]))
