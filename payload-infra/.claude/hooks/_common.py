"""hooks の共通部品（標準ライブラリだけで動く）。"""
import fnmatch
import json
import os
import pathlib
import sys

HOOKS = pathlib.Path(__file__).resolve().parent


def read_input() -> dict:
    try:
        return json.load(sys.stdin)
    except Exception:
        return {}


def root(inp: dict) -> pathlib.Path:
    return pathlib.Path(os.environ.get("CLAUDE_PROJECT_DIR") or inp.get("cwd") or HOOKS.parent.parent).resolve()


def policy() -> dict:
    return json.loads((HOOKS / "policy.json").read_text(encoding="utf-8"))


def rel(path: str, base: pathlib.Path) -> str | None:
    """プロジェクトからの相対パス。プロジェクトの外なら None。"""
    p = pathlib.Path(path)
    if not p.is_absolute():
        p = base / p
    try:
        return p.resolve().relative_to(base).as_posix()
    except ValueError:
        return None


def match(path: str, globs) -> bool:
    return any(fnmatch.fnmatch(path, g) for g in globs)


def who(inp: dict) -> str:
    """どの担当で起きたか。メインのセッションは空。ループ（Actions）のメインは loop-main。"""
    a = inp.get("agent_type") or ""
    if not a and os.environ.get("GROWTHNOW_LOOP") == "1":
        return "loop-main"
    return a


def deny(reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))
    sys.exit(0)


def context(event: str, text: str) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}, ensure_ascii=False))
