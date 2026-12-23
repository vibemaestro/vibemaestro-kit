"""The store's fixed values: the kinds and their letters, the caps' defaults, the sizes a text may have, the config file's keys."""

KINDS = {"goal": "G", "decision": "D", "window": "W", "focus": "P", "request": "R", "now": "N", "next": "X", "trap": "T",
         "session": "S", "queue": "Q", "fact": "F"}
LEFT_LETTERS = ("G", "D", "W")                      # the left brain: the owner's, through the dialog, no overflow
FOCUSED = ("X", "S")                                # the kinds `--focus` ties to a live focus: Next, a running session
SECTIONS = (("G", "Goals (owner)"), ("D", "Pinned (owner)"), ("W", "Windows"), ("P", "Focus"), ("R", "Requests"), ("N", "Now"),
            ("S", "Sessions"), ("Q", "Owner queue"), ("X", "Next"), ("T", "Traps"), ("F", "Facts"))
HALVES = (("left", ("G", "D", "W")), ("right", ("P", "R", "N", "S", "Q", "X", "T", "F")))   # Done sits between Traps and Facts
# the caps' defaults; `.vibemaestro/brain.json` changes them per project
DEFAULT_CAPS = {"G": 5, "D": 20, "W": 10, "P": 5, "R": 20, "N": 5, "X": 30, "S": 20, "Q": 15, "T": 20, "F": 25}
# the line after the head line of string 1: which source wins goes by the kind of question; the five chains are in the skill's
# key rules and the rulebook's chapter 7, too long for string 1's reserve (FIRST_RESERVE)
PRECEDENCE = ("Precedence, only when two sources disagree, goes by the kind of question: 1 rules and decisions, 2 order of work, "
              "3 one work's contract, 4 the present state, 5 history and evidence (each chain: skill brain, rulebook chapter 7). "
              "The machine never overrides the owner. Auto-memory ranks last: never edit it, report a contradiction to the "
              "owner.")
CONFIG_LEFT = ("G", "D", "W")                       # a left cap off its default is the owner's decision: flagged
STRING_MAX = 9500                                   # every SessionStart string, by its own hard cut (Claude Code replaces one
                                                    # over 10,000 by a 2,000-character preview)
SLOTS = 14                                          # SessionStart string commands in hooks.json (14 × 9,500 measured inline)
LAST_RESERVE = 200                                  # the last slot's room for the line naming what was not injected
WARN_RATIO = 0.85
TEXT_MAX = 300
QUOTE_MAX = 600
MEMORY_TARGET = 20000                               # UTF-16 units of the hot memory's strings past which the card says so
DONE_LETTERS = ("R", "N", "X", "S", "Q")
DONE_TITLE = "Done (24 h)"
DONE_SHOWN = 7                                      # Done lines, then one `(+N more: brain doctor)`
STATUS_LETTERS = ("S", "Q")                         # status, not decisions: a supersede spends no budget and may shrink
FIELD_MAX = {"text": TEXT_MAX, "quote": QUOTE_MAX, "where": 60, "pointer": 80, "reason": 150, "anchor": 80, "link": 80,
             "done": 200, "not-doing": 200}
LIST_MAX = 8                                        # anchors, links
CLOSES_LETTERS = ("N", "X", "S", "Q", "R")
# Unicode's Default_Ignorable_Code_Point ranges: rendered as nothing, so refused, even where an older Python calls them
# unassigned. The one exception is SELECTORS (text or emoji presentation), one, right after a non-ASCII symbol or in a keycap
# (`#`, `*` or a digit, the selector, U+20E3): after a letter it changes nothing on screen, so a choice of selector, like any
# other selector or a run of them, could carry text the owner never sees in the dialog
DEFAULT_IGNORABLE = ((0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C), (0x115F, 0x1160), (0x17B4, 0x17B5),
                     (0x180B, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F), (0x3164, 0x3164),
                     (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8), (0x1BCA0, 0x1BCA3),
                     (0x1D173, 0x1D17A), (0xE0000, 0xE0FFF))
# characters that can pass for the dialog's `"` (or flip the line's order) inside the quoted source or pointer, which sit
# before the text: an imitation there would show a fake text first (round 5); the text itself is last and needs none of this
QUOTE_NAMES = ("QUOTATION", "PRIME", "GERSHAYIM", "DITTO", "DOUBLE APOSTROPHE", "DOUBLE ACUTE", "SALTILLO", "CLICK")
GENESIS = "0" * 64
SESSION_SOURCE = {"type": "coordinator"}            # the log's word, since its first format, for an item `brain op` wrote
# Claude Code's managed settings file (code.claude.com/docs/en/managed-settings); on Windows its path and the legacy one it no
# longer reads, read here too: one more place to look only makes the answerer check stricter
POSIX_MANAGED = ("/etc/claude-code/managed-settings.json", "/Library/Application Support/ClaudeCode/managed-settings.json")
WINDOWS_MANAGED = (r"C:\Program Files\ClaudeCode\managed-settings.json", r"C:\ProgramData\ClaudeCode\managed-settings.json")
CONFIG_FILE = ".vibemaestro/brain.json"             # a repository path in messages: `/` on every system, as the docs write it
CONFIG_SCHEMA = 1
CONFIG_BYTES = 65536
RANGES = {"caps": (1, 100), "text_max": (50, 1000), "text_caps": (50, 1000), "quote_max": (100, 2000), "untouched": (1, 365),
          "memory_target": (2000, SLOTS * STRING_MAX)}
# the ledger's thresholds (brain_ledger), each with its default
LEDGER_DEFAULTS = {"promote_held": 5, "promote_sessions": 3, "promote_days": 7, "promote_clean_days": 30, "drift_broke": 2,
                   "drift_sessions": 2, "drift_checks": 3, "drift_one_in": 3, "drift_days": 30, "dormant_days": 30}


def _int_in(v, key):
    lo, hi = RANGES[key]
    return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi


def left_cap_notes(c):
    return ["%s: the left cap %s is %d, not its default %d: changing it is the owner's decision" % (CONFIG_FILE, k, v, dv)
            for k, v, dv in c["left"]]
