#!/usr/bin/env python3
"""SessionStart của plugin vibemaestro-sdlc. Đối số: `core` (lõi quy trình, and rule coordinated-work in a coordinated session), `context`
(danh mục luật + lời nhắc luồng/kb/skill; the old names `loi` and `boi-canh` are still read) hoặc `index` (the repo's current-state index, when
`current_state.inject` is on), or `subagent` (the SubagentStart hook: a short core for a subagent, which gets no SessionStart
context). Separate hooks because the 10,000-character cap counts EACH string a hook prints. Logic ở vsdlc.py; import hỏng ở đây → rc 0 kèm cảnh báo (hookout.py)."""
import io
import os
import sys

sys.dont_write_bytecode = True
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import vsdlc
except BaseException as _e:
    # import hỏng (rules.py/vsdlc.py nổ…): vẫn rc 0, công cụ không bị chặn — nhưng nói to một lần (hookout chỉ dùng thư viện chuẩn)
    try:
        import hookout
        hookout.import_failed("SubagentStart" if sys.argv[1:2] == ["subagent"] else "SessionStart", _e)
    except BaseException:
        pass
    sys.exit(0)

def with_baton_warning(emit):
    """`emit` with baton's one-line permission warning (baton.session_warning) appended to the session context, when there is one.
    Never to the system message the person sees: the hook cannot know their language, so the line tells the session what to say
    (as the everyday core's lines do). The check runs only when the hook speaks (not with `hooks: off`) and lives in baton.py; a
    failure of it costs the line, never the hook."""
    def emit_with_line(event, ctx="", sysmsg="", extra=None):
        try:
            import baton
            line = baton.session_warning()
        except BaseException:
            line = None
        try:
            baton.start_emptying()                     # the trash of the batons, once a day, on its own
        except BaseException:
            pass
        if line:
            ctx = ctx + "\n\n" + line if ctx else line
        emit(event, ctx, sysmsg, extra)
    return emit_with_line


def compact_start():
    """True when this SessionStart is a compaction's (source `compact`); stdin is put back for session_start. A read that fails is
    not a compaction: the hook goes on as before."""
    try:
        raw = sys.stdin.read()
    except BaseException:
        return False
    sys.stdin = io.StringIO(raw)
    return vsdlc.read_payload(raw).get("source") == "compact"


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "context"
    if mode == "subagent":
        sys.exit(vsdlc.run(vsdlc.subagent_start))
    if mode in vsdlc.CORE_MODES and not compact_start():   # one of the two hooks, so the line comes once; not again at a compaction
        vsdlc.emit = with_baton_warning(vsdlc.emit)
    sys.exit(vsdlc.run(vsdlc.session_start, mode))
