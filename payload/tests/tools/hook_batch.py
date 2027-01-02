"""守りの hook を、1 つの過程の中で何件も走らせる（表で総当たりを作る試験のため。1 件ずつ起こすと数分かかる）。

  asks(root, [(hook の名前, 担当, 道具の入力), …]) → [止めた理由か None, …]

hook の台本はそのまま読んで走らせる。中で落ちたときは、起動口（run.sh）と同じく止めたと数え、理由を「落ちた: …」にする。"""
import contextlib
import io
import json
import os
import pathlib
import sys

HOOKS = pathlib.Path(__file__).resolve().parents[2] / ".claude/hooks"
MODES = ("GROWTHNOW_LOOP", "GROWTHNOW_LEAD", "GROWTHNOW_LEAD_BASE")


def ask(root, script, agent, tool_input, mode="", hooks=HOOKS, cwd="", _code={}):
    path = hooks / script
    code = _code.setdefault(path, None) or compile(path.read_text(encoding="utf-8"), str(path), "exec")
    _code[path] = code
    payload = {"hook_event_name": "PreToolUse", "agent_type": agent, "tool_input": tool_input, "cwd": str(pathlib.Path(root) / cwd)}
    was, out, hook, paths = dict(os.environ), io.StringIO(), sys.excepthook, list(sys.path)
    for k in MODES:
        os.environ.pop(k, None)
    os.environ["CLAUDE_PROJECT_DIR"] = str(root)
    if mode:
        os.environ[mode] = "1"
    stdin, sys.stdin = sys.stdin, io.StringIO(json.dumps(payload))
    sys.path.insert(0, str(hooks))
    try:
        with contextlib.redirect_stdout(out):
            exec(code, {"__name__": "__main__", "__file__": str(path)})
    except SystemExit:
        pass
    except Exception as e:
        return f"落ちた: {type(e).__name__}: {e}"
    finally:
        sys.path[:] = paths                      # hook も中で足す
        sys.stdin, sys.excepthook = stdin, hook
        os.environ.clear()
        os.environ.update(was)
    if not out.getvalue().strip():
        return None
    answer = json.loads(out.getvalue())["hookSpecificOutput"]
    return answer["permissionDecisionReason"] if answer["permissionDecision"] == "deny" else None


def write(root, agent, path, mode="", hooks=HOOKS):
    full = path if path.startswith("/") else str(pathlib.Path(root) / path)
    return ask(root, "guard_write.py", agent, {"file_path": full, "content": "x"}, mode, hooks)


def bash(root, agent, cmd, mode="", hooks=HOOKS, cwd=""):
    return ask(root, "guard_bash.py", agent, {"command": cmd}, mode, hooks, cwd)
