#!/usr/bin/env python3
"""実行の後に結果で見る守り — 命令が終わった後に、確定したテスト・確定の一覧・守りの設定が変わっていれば、1 度止めて、人に聞かせる。

命令の書き方は読まず、守る物の指紋で見る。本体は tools/after_guard.py。

動く時: Bash の後（失敗した命令の後も）・次の Bash と Edit と担当を起こす前・終わる時・設定の読み直し・人の入力と Esc（人が戻ったかを見るだけ）。
ここは速い道だけを持つ: 前に見た時から、守る物の stat（ctime を含む）が 1 つも変わっていなければ、中身を読まずに通す。
落ちたとき・何も出さずに終わったときは、settings.json の文が案件の側の物で見直し、それも動かなければ人に知らせる（無人なら止める）。通すときも必ず {} を出す。"""
import atexit
import fnmatch
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile
import time

KEPT = "growthnow-after"                     # 控えの置き場（.git の下。担当が書く場所の外）
SEAL = 680
TURNS = ("UserPromptSubmit", "Interrupt")     # 番の初めと、止められた時。見るのは、人が戻ったかだけ
ACTIVE = ".claude/state/lead/active"         # 会話の中で任せている（人がいない）間の印
MARK = ".claude/state/after-guard.mark"      # 控えの要約（state.json・見た commit・rules.json・任せているか）。控えだけを替えても分かるように、別の所に置く
TRACE = "lead-entrusted"                     # .git の直下の跡。任せている間だけある。印も控えも読めない時は、これで無人とみなす
# 決まりのファイル: 守りが、止めるか通すかを決めるために読む物。作業の木からは読まず、人が最後に認めた版（view）を読む。
# 守りの台本と担当の表（.claude/hooks/・tools/）は、控えの写し（code/）の側で動くので、ここには無い
RULES = ("templates/standards/lead-authority.yaml", "docs/00-project/lead-policy.yaml", "docs/02-design/00-architecture/build-definition.*", "docs/00-project/test-locks/*.json")
VIEWS: dict[str, str] = {}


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


def mark(root: str) -> list[str]:
    """印の 4 つの値。無ければ空。"""
    try:
        with open(os.path.join(root, MARK), encoding="utf-8") as f:
            return [*f.read().split(" "), "", "", "", ""][:4]
    except (OSError, ValueError):
        return ["", "", "", ""]


def rules(root: str) -> dict | None:
    """控えのうち、前の守りも読む分（認めた版の決まり・無人か・写しの要約）。無い・壊れた・印と合わない時は None。
    並んで動く後ろの守りが書き換えている途中なら、少し待つ。"""
    path = os.path.join(place(root), "rules.json")
    for _ in range(20):
        try:
            with open(path, encoding="utf-8") as f:
                seal, _, body = f.read().partition("\n")
            if seal == hashlib.sha256(body.encode()).hexdigest() and mark(root)[2] in ("", seal):
                return json.loads(body) | {"seal": seal}
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            pass
        time.sleep(0.01)
    return None


def lay(files: dict[str, str]) -> str:
    """決まりの中身を、案件と同じ並びで一時のフォルダに置く。終わる時に消える。"""
    top = tempfile.mkdtemp(prefix="gn-rules.")
    atexit.register(shutil.rmtree, top, ignore_errors=True)
    for path, text in files.items():
        to = os.path.join(top, path)
        os.makedirs(os.path.dirname(to), exist_ok=True)
        with open(to, "wb") as f:
            f.write(text.encode("utf-8", "surrogateescape"))
    return top


def view(root: str) -> str:
    """決まりのファイルを読む時の根。人が最後に認めた版が並ぶ。守りがまだ 1 度も見ていない案件では、案件の根のまま。"""
    have = rules(str(root))
    if have is None:
        return str(root)
    key = f"{root} {have['seal']}"
    if key not in VIEWS:
        VIEWS[key] = lay({path: text for path, (_, text) in have["files"].items()})
    return VIEWS[key]


def ruled(path: str) -> bool:
    return any(fnmatch.fnmatch(path, g) for g in RULES)


def trace(root: str) -> str:
    return os.path.join(os.path.dirname(place(root)), TRACE)


def traced(root: str) -> bool:
    """控えが読めない時に、任せていた跡があるか（.git の直下か、印の中）。"""
    return os.path.lexists(trace(root)) or mark(root)[3] == "lead"


def entrusted(root: str) -> bool:
    """人がいない間か。印がある・控えに「任せたまま人が戻っていない」とある・控えが読めず任せた跡だけがある、のどれか。環境変数で始めた分は、呼ぶ側が見る。"""
    if os.path.lexists(os.path.join(root, ACTIVE)):
        return True
    have = rules(root)
    return have["lead"] if have else traced(root)


def headless() -> bool:
    return os.environ.get("GROWTHNOW_LEAD") == "1" or os.environ.get("GROWTHNOW_LOOP") == "1"


def copied(code: str) -> list[str]:
    """守りの写しのファイル全部（python の作り置きは除く）と、そのフォルダ。"""
    out = []
    for at, dirs, names in os.walk(code):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        out += [os.path.join(at, n) for n in names]
    return sorted(out)


def sums(code: str) -> dict[str, str]:
    out = {}
    for path in copied(code):
        with open(path, "rb") as f:
            out[os.path.relpath(path, code)] = hashlib.sha256(f.read()).hexdigest()
    return out


def sound(root: str, here: str) -> bool:
    """この写し（code/）が、後ろの守りの置いたままか。違えば写しの起動口を外し、settings.json の文が案件の側へ進む（後ろの守りが写しを作り直す）。
    前の守りと後ろの守りの両方が見るので、片方の台本を替えても、もう片方が見つける。"""
    code = os.path.join(place(root), "code")
    if os.path.realpath(here) != os.path.realpath(os.path.join(code, ".claude/hooks")):
        return True
    for _ in range(3):
        have = rules(root)
        if have is None or have["code"][0] == total(copied(code)) or have["code"][1] == sums(code):
            return True
        time.sleep(0.02)
    try:
        os.unlink(os.path.join(code, ".claude/hooks/run.sh"))
    except OSError:
        pass
    return False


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
    return bool(paths) and f"{headless()} {total(paths)}" == want         # 人がいる・いないが変わったら、初めから見る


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
               "bad": inp.get("bad", []), "lone": headless() or os.path.lexists(ACTIVE)}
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


def turn(root: str, inp: dict) -> str:
    """人が戻ったか（esc・lead）、止めた後に続きを頼んだか（go）。人だと言い切れるのは、人が止めた時（Interrupt の source が user）と、`/lead 戻り`・`/lead 止める` と打った時だけ。
    入力の知らせ（UserPromptSubmit）は、予定の作業・裏の担当の報告・ほかの会話の伝言でも起きる（公式の説明）。"""
    if not entrusted(root):
        return ""
    if inp["hook_event_name"] == "Interrupt":
        return "esc" if inp.get("source") == "user" else ""
    if str(inp.get("prompt")).split()[:2] in (["/lead", "戻り"], ["/lead", "止める"]):
        return "lead"
    return "go" if os.path.lexists(ACTIVE) and (rules(root) or {}).get("back") == "esc" else ""


def main() -> int:
    inp = json.load(sys.stdin)
    root = os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or inp.get("cwd") or os.getcwd())
    os.chdir(root)
    kept, event = place(root), inp.get("hook_event_name")
    acts = inp.get("tool_name") not in ("Agent", "Task")
    waits = False                               # 終わりには、docker の類の変わりも出す（無人の間と、人が戻った後の 1 度）
    if event in TURNS:
        clear(kept, inp)
        if not (said := turn(root, inp)):
            print("{}")
            return 0
        inp["turn"] = said
    elif event in ("PostToolUse", "PostToolUseFailure"):
        inp["began"] = note(kept, inp, False)
    elif event == "Stop":
        have = rules(root) or {}
        waits = headless() or entrusted(root) or bool(have.get("docker")) and str(inp.get("session_id")) not in have["told"]
    if event != "Probe" and event not in TURNS and not waits and same(kept):
        out = {}
        clear(kept, inp)
    else:
        if not sound(root, os.path.dirname(os.path.abspath(__file__))):
            sys.exit(1)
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
