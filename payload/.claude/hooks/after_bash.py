#!/usr/bin/env python3
"""実行の後に結果で見る守り — 命令が終わった後に、確定したテスト・確定の一覧・守りの設定が変わっていれば、1 度止めて、人に聞かせる。

命令の書き方は読まず、守る物の指紋で見る。本体は tools/after_guard.py。

動く時: Bash の後（失敗した命令の後も）・次の Bash と Edit と担当を起こす前・終わる時・設定の読み直し・人の入力と Esc（人が戻ったかを見るだけ）。
ここは速い道だけを持つ: 前に見た時から、守る物の stat（ctime を含む）が 1 つも変わっていなければ、中身を読まずに通す。
落ちたとき・何も出さずに終わったときは、settings.json の文が案件の側の物で見直し、それも動かなければ人に知らせる（無人なら止める）。通すときも必ず {} を出す。"""
import json
import os
import stat
import sys
import time

KEPT = "growthnow-after"                     # 控えの置き場（.git の下。担当が書く場所の外）
SEAL = 680
TURNS = ("UserPromptSubmit", "Interrupt")     # 番の初めと、止められた時。見るのは、人が戻ったかだけ
ACTIVE = ".claude/state/lead/active"         # 会話の中で任せている（人がいない）間の印
LOST = "unattended"                          # 控えの側の跡。印が消えた・変わったら置き、人が戻るか認めるまで、無人のままとみなす
BACK = "back"                                # 控えの側の跡。人が会話に戻った


def place(root: str) -> str:
    """控えの置き場。settings.json の文（git rev-parse --absolute-git-dir）と同じ所。Git の無い場所では .claude/state の下。"""
    at = root
    while True:
        git = os.path.join(at, ".git")
        if os.path.isdir(git):
            return os.path.join(git, KEPT)
        if os.path.isfile(git):
            with open(git, encoding="utf-8") as f:
                return os.path.join(os.path.normpath(os.path.join(at, f.read().partition("gitdir:")[2].strip())), KEPT)
        if os.path.dirname(at) == at:
            return os.path.join(root, ".claude/state", KEPT)
        at = os.path.dirname(at)


def entrusted(root: str) -> bool:
    """人がいない間か（印か、印が命令で消えた跡がある）。環境変数で始めた分は、呼ぶ側が見る。"""
    return os.path.lexists(os.path.join(root, ACTIVE)) or os.path.exists(os.path.join(place(root), LOST))


def alone(root: str) -> bool:
    """聞いても答える人がいないか。"""
    return bool(os.environ.get("GROWTHNOW_LEAD") == "1" or os.environ.get("GROWTHNOW_LOOP") == "1" or entrusted(root))


def sign(path: str = ACTIVE) -> str:
    """印の今の姿。無ければ空。"""
    try:
        return "-> " + os.readlink(path) if os.path.islink(path) else ascii(open(path, "rb").read(4096))
    except OSError:
        return ""


def look(path: str) -> tuple:
    """リンクそのものの stat。リンクなら、先の stat も足す。"""
    try:
        s = os.lstat(path)
    except OSError:
        return (-1,)
    out = (s.st_mtime_ns, s.st_ctime_ns, s.st_size, s.st_ino, s.st_mode, s.st_nlink)
    if stat.S_ISLNK(s.st_mode):
        try:
            s = os.stat(path)
            return out + (s.st_mtime_ns, s.st_ctime_ns, s.st_size, s.st_ino, s.st_mode)
        except OSError:
            pass
    return out


def total(paths: list[str]) -> str:
    """今の場所（案件の直下）からの相対で、全部の stat を 1 つの数にする。"""
    return str(hash((SEAL, *map(look, paths))))


def same(kept: str) -> bool:
    try:
        with open(os.path.join(kept, "quick"), encoding="utf-8", errors="surrogateescape", newline="") as f:
            want, *paths = f.read().split("\0")
    except OSError:
        return False
    return bool(paths) and total(paths) == want


def note(kept: str, inp: dict, start: bool) -> dict:
    """動いている命令と書き込みの印（run/）。前に置き、後で消して、置いた時の中身を返す。"""
    path = os.path.join(kept, "run", "".join(c for c in str(inp.get("tool_use_id") or "none") if c.isalnum() or c in "_-")[:80])
    if not start:
        try:
            with open(path, encoding="utf-8") as f:
                row = json.load(f)
            os.unlink(path)
            return row
        except (OSError, ValueError):
            return {}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        row = {"agent": inp.get("agent_id") or "", "session": inp.get("session_id"), "at": time.time(), "tool": inp.get("tool_name"),
               "path": (inp.get("tool_input") or {}).get("file_path") or (inp.get("tool_input") or {}).get("notebook_path") or "",
               "bad": inp.get("bad", [])}
        json.dump(row, f)
    return row


def clear(kept: str, inp: dict) -> None:
    """終わる会話・担当が残した印を消す（ほかの守りに断られた命令と、取り消した命令には、後の知らせが来ない）。Esc は、担当の命令も取り消す。"""
    event = inp.get("hook_event_name")
    if event not in ("Stop", "SubagentStop", *TURNS) or not os.path.isdir(os.path.join(kept, "run")):
        return
    for e in os.scandir(os.path.join(kept, "run")):
        try:
            with open(e.path, encoding="utf-8") as f:
                row = json.load(f)
            if row["session"] == inp.get("session_id") and (event == "Interrupt" or row["agent"] == (inp.get("agent_id") or "")):
                os.unlink(e.path)
        except (OSError, ValueError, KeyError):
            continue


def turn(kept: str, inp: dict) -> None:
    """人が戻ったか。人だと言い切れるのは、人が止めた時（Interrupt の source が user）と、`/lead 戻り`・`/lead 止める` と打った時だけ。
    入力の知らせ（UserPromptSubmit）は、予定の作業・裏の担当の報告・ほかの会話の伝言でも起きる（公式の説明）。"""
    back, there = os.path.join(kept, BACK), os.path.lexists(ACTIVE)
    esc = inp["hook_event_name"] == "Interrupt"
    was = open(back, encoding="utf-8").read() if os.path.exists(back) else ""
    if inp.get("source") == "user" if esc else str(inp.get("prompt")).split()[:2] in (["/lead", "戻り"], ["/lead", "止める"]):
        os.makedirs(kept, exist_ok=True)
        with open(back, "w", encoding="utf-8") as f:
            f.write("esc" if esc and was != "lead" else "lead")
        if not there and os.path.exists(os.path.join(kept, LOST)):     # 印がもう無ければ、ここで終わる
            os.unlink(os.path.join(kept, LOST))
    elif not esc and there and was == "esc":                           # 止めた後に続きを頼んだ。任せたまま
        os.unlink(back)


def main() -> int:
    inp = json.load(sys.stdin)
    root = os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or inp.get("cwd") or os.getcwd())
    os.chdir(root)
    kept, event = place(root), inp.get("hook_event_name")
    acts = inp.get("tool_name") not in ("Agent", "Task")
    if event in TURNS:
        clear(kept, inp)
        turn(kept, inp)
        print("{}")
        return 0
    if event in ("PostToolUse", "PostToolUseFailure"):
        inp["began"] = note(kept, inp, False)
    if event != "Probe" and same(kept) and not (event == "Stop" and alone(root)):          # 無人の終わりには、docker の類の変わりも出す
        out = {}
        clear(kept, inp)
    else:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../tools"))
        import after_guard
        out = after_guard.handle(inp, root, kept)
    stopped = (out.get("hookSpecificOutput") or {}).get("permissionDecision") == "deny"
    if event == "PreToolUse" and acts and not stopped:
        note(kept, inp, True)
    print(json.dumps(out))
    if event == "TaskCompleted" and out.get("reason"):            # この時だけは、終了コード 2 と標準エラーで止める（公式の決まり）
        print(out["reason"], file=sys.stderr)
        sys.exit(2)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
