"""hooks の共通部品（標準ライブラリだけで動く）。"""
import fnmatch
import json
import os
import pathlib
import re
import subprocess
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


LOCAL_MODE = "デプロイのモードが local の案件。公開・反映はモードを変えてから（人が原本の値を変えて PR）"
SWITCH = ("PoC に切り替えるのは人で、人が project.yaml の run.deploy を poc にして main にマージする（AWS は aws）。"
          "切り替えた後の PoC の反映は、権限の表の N05 のとおり AI が進める（マージ済みなら git fetch）")


def mode_in(text: str) -> str:
    """project.yaml の本文の run.deploy（local・poc・aws）。tools/deploy_gate.default_mode と同じく、未設定・知らない値は local
    （hooks は標準ライブラリだけで読む。run の直下の行と {…} の形だけを見る）。"""
    text = re.sub(r"(?m)(^|\s)#.*", "", text)
    block = re.search(r"(?ms)^run:(.*?)(?=^\S|\Z)", text)
    if not block:
        return "local"
    key = r"deploy[ \t]*:[ \t]*['\"]?([^\s'\",}]*)"
    if block[1].lstrip().startswith("{"):
        value = re.search(r"[{,]\s*" + key, block[1])
    else:
        indent = re.search(r"(?m)^([ \t]+)\S", block[1])
        value = indent and re.search(rf"(?m)^{indent[1]}" + key, block[1])
    mode = value[1].lower() if value else ""
    return mode if mode in ("poc", "aws") else "local"


def deploy_mode(base: pathlib.Path) -> str:
    """作業中の project.yaml のモード。ファイルが無ければ local。"""
    try:
        return mode_in((base / "project.yaml").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return "local"


def merged_mode(base: pathlib.Path) -> str:
    """main に入った project.yaml のモード（origin/main の記録を読む。読めなければ local）。
    完全な参照名と --no-replace-objects で、同じ名前の枝・タグや差し替えの指定にはだまされない。"""
    try:
        p = subprocess.run(["git", "--no-replace-objects", "show", "refs/remotes/origin/main:./project.yaml"], cwd=base,
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired, UnicodeDecodeError):
        return "local"
    return mode_in(p.stdout) if p.returncode == 0 else "local"


def local_source(base: pathlib.Path) -> str | None:
    """反映の守りが local と見るときの、どちらの値か。作業中と main のどちらかが local なら local
    （作業中の値は AI が触れ得るので、人がマージした値も local でないときだけ外す）。"""
    if deploy_mode(base) == "local":
        return "作業中の project.yaml の run.deploy（未設定も local）"
    if merged_mode(base) == "local":
        return "main に入った project.yaml の run.deploy（未設定・読めないときも local）"
    return None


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
