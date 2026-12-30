#!/usr/bin/env python3
"""PreToolUse Agent of the plugin vibemaestro-sdlc: a general-purpose, `claude` or Explore call that names no model is refused, with the
model of each kind of work as the reason (vsdlc.pretool_agent). Silent when the config sets `hooks: off`; an error never refuses."""
import os
import sys

sys.dont_write_bytecode = True      # không đẻ __pycache__ vào thư mục plugin (có thể là bản cài trong cache)
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import vsdlc
except BaseException as _e:
    # import hỏng (rules.py/vsdlc.py nổ…): vẫn rc 0, công cụ không bị chặn — nhưng nói to một lần (hookout chỉ dùng thư viện chuẩn)
    try:
        import hookout
        hookout.import_failed("PreToolUse", _e)
    except BaseException:
        pass
    sys.exit(0)

if __name__ == "__main__":
    sys.exit(vsdlc.run(lambda: vsdlc.pretool_agent(sys.stdin.read())))
