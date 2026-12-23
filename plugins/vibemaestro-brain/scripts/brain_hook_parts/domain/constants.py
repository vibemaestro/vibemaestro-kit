"""The hook's fixed values: sizes, limits and the texts it says."""

SHELF_MAX = 1000
SHELF_LINE = 100
PLUGIN_LINE = 200
TAIL_BYTES = 256 * 1024                 # design value: the transcript tail read for the last `usage`
SUMMARIES_KEPT = 200
TEST_ASK_MODES = ("plan", "bypassPermissions")   # the only modes BRAIN_TEST_ASK_MODES may add, and only with BRAIN_TEST=1
LITERAL = ("write one `brain owner …` command alone in the Bash call, with literal arguments: no variable, substitution, "
           "backslash, glob, ~ or redirect, and nothing before or after it, so the dialog shows exactly what runs")

# The store needs fcntl and pwd (POSIX), or ctypes and msvcrt (Windows): a Python without them cannot run the brain. Claude is
# told in its context, never a fixed-language line to the person, and the guards that need the store refuse instead of passing.
NO_STORE = ("vibemaestro-brain cannot run on this machine yet: its store does not load with the Python here, so nothing is "
            "remembered across sessions and the `brain` command does not work. Do not raise this unprompted; when it matters (the "
            "person asks you to remember something for a later session, or asks about the brain), tell them in their own language "
            "that the brain cannot run with this machine's Python.")
NO_STORE_DENY = "brain: the brain's store does not load on this machine, so its memory is not changed here"
STAMPS = {"close-linked": "close-linked.json", "merge-evidence": "merge-evidence-bg.json"}   # each job's last start
CLOSE_EVERY = 600       # seconds between two background close-linked runs of one brain, started by the writer's prompts
