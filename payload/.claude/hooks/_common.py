"""hooks の共通部品（標準ライブラリだけで動く）。"""
import fnmatch
import json
import os
import pathlib
import re
import sys

HOOKS = pathlib.Path(__file__).resolve().parent
LEAD_ACTIVE = ".claude/state/lead/active"   # 対話で /lead 任せる と言われた印（/lead 戻り で消す）
LEAD_MARK = "[lead-guard]"                  # 案件リードの守りで止めた印（tools/lead_run.py が数える）


def read_input() -> dict:
    try:
        return json.load(sys.stdin)
    except Exception:
        return {}


def root(inp: dict) -> pathlib.Path:
    return pathlib.Path(os.environ.get("CLAUDE_PROJECT_DIR") or inp.get("cwd") or HOOKS.parent.parent).resolve()


def policy() -> dict:
    return json.loads((HOOKS / "policy.json").read_text(encoding="utf-8"))


LOCAL_ONLY = "ローカル限定の案件。公開・反映は project.yaml の設定を変えてから（人の判断）"


def local_only(base: pathlib.Path) -> bool:
    """project.yaml の run.local_only。無い・false・空なら絞らない。ほかの値（書き損じ）は止める側に倒す。"""
    try:
        text = (base / "project.yaml").read_text(encoding="utf-8")
    except OSError:
        return False
    text = re.sub(r"(?m)(^|\s)#.*", "", text)
    block = re.search(r"(?ms)^run:(.*?)(?=^\S|\Z)", text)
    value = block and re.search(r"\blocal_only[ \t]*:[ \t]*['\"]?([^\s'\",}]*)", block[1])
    return bool(value) and value[1].lower() not in ("", "false", "no", "off", "null", "~")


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


def lead_session(inp: dict) -> bool:
    """人がいない間の案件リードのセッションか（担当を含む）。人と話しているふつうのセッションは絞らない。"""
    return os.environ.get("GROWTHNOW_LEAD") == "1" or (root(inp) / LEAD_ACTIVE).exists()


def lead_config(inp: dict):
    """(tools/lead_authority のモジュール, 合わせた権限の表)。読めなければ例外（呼ぶ側は止める側に倒す）。"""
    sys.path.insert(0, str(HOOKS.parent.parent / "tools"))
    import lead_authority
    return lead_authority, lead_authority.load(root(inp))


def who(inp: dict) -> str:
    """どの担当で起きたか。メインのセッションは空。ループ（Actions）のメインは loop-main。案件リードのメインは lead。"""
    a = inp.get("agent_type") or ""
    if not a and os.environ.get("GROWTHNOW_LOOP") == "1":
        return "loop-main"
    if not a and lead_session(inp):
        return "lead"
    return a


def deny(reason: str) -> None:
    if os.environ.get("GROWTHNOW_LEAD") == "1" and not reason.startswith(LEAD_MARK):
        reason = f"{LEAD_MARK} {reason}"
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))
    sys.exit(0)


def context(event: str, text: str) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}, ensure_ascii=False))
