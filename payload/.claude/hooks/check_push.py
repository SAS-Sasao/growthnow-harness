#!/usr/bin/env python3
"""PreToolUse: Bash — git push の前に順の検査（tools/loop_check.py）を回し、テストと実装を混ぜた・順が逆などの、送った後では直せない順の誤りがあるコミットを止める。

誰の何を止めるか: 会話の中の担当と人の、うっかりした順の誤り（テストと実装を混ぜた・順が逆・赤の記録が無い・題の形）。わざと抜ける動きは対象でない。
壁: 命令の文の git push を見る hook。合否は PR の CI の loop_check が決める（この hook が回せないときは止めない）。

止めるのは DL1〜DL4・DL6（コミットの順・分け方・本文・題で、送った後は履歴を書き換えないと直せない）のうち、まだどの遠隔の枝にも無いコミットの分。
DL5（シナリオの結び付け）と DL7 は後のコミットで直せるので、PR の CI に任せる。命令の前に見るので、git commit と git push を
1 回の命令に並べたときは、src/ か tests/ に変更があれば分けて打ち直させる。
"""
import json
import pathlib
import re
import shlex
import subprocess
import sys

from _common import read_input, root

BLOCK = ("DL1", "DL2", "DL3", "DL4", "DL6")
WATCHED = ("src/", "tests/")
BASE = "origin/main"


def git_calls(command: str) -> list[tuple[str, str, list[str]]]:
    """命令の中の git の呼び出し: [(サブコマンド, -C の場所, 残りの引数)]。引用の中の文字は呼び出しに数えない。"""
    text = command.replace("\\\n", " ").replace("\n", " ; ")
    try:
        lex = shlex.shlex(text, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        words = list(lex)
    except ValueError:
        words = re.sub(r"([;&|()]+)", r" \1 ", text).split()
    parts: list[list[str]] = [[]]
    for w in words:
        if w and not w.strip(";&|()<>"):
            parts.append([])
        else:
            parts[-1].append(w)
    out = []
    for p in parts:
        while p and re.match(r"[A-Za-z_]\w*=", p[0]):
            p = p[1:]
        if not p or p[0] != "git":
            continue
        i, at = 1, ""
        while i < len(p) and p[i].startswith("-"):
            if p[i] in ("-C", "-c"):
                at = p[i + 1] if p[i] == "-C" and i + 1 < len(p) else at
                i += 1
            i += 1
        if i < len(p):
            out.append((p[i], at, p[i + 1:]))
    return out


def run(at: pathlib.Path, *args: str) -> str | None:
    p = subprocess.run(["git", "-C", str(at), "-c", "core.quotepath=false", *args], capture_output=True, encoding="utf-8", timeout=30)
    return p.stdout if p.returncode == 0 else None


def sent(at: pathlib.Path, sha: str) -> bool:
    return bool((run(at, "branch", "-r", "--contains", sha) or "").strip())


def problem(command: str, base_dir: pathlib.Path) -> str:
    """止める理由。止めないなら空。"""
    calls = git_calls(command)
    pushes = [k for k, (sub, _, rest) in enumerate(calls)
              if sub == "push" and not {"--delete", "-d", "--dry-run", "-n"} & set(rest)]
    if not pushes:
        return ""
    at = (base_dir / calls[pushes[0]][1]).resolve()
    top = (run(at, "rev-parse", "--show-toplevel") or "").strip()
    if not top or not (pathlib.Path(top) / "tools/loop_check.py").is_file():
        return ""
    at = pathlib.Path(top)
    changed = run(at, "diff", "--name-only", f"{BASE}...HEAD")
    if changed is None:
        return ""
    if any(sub == "commit" for sub, _, _ in calls[:pushes[0]]):
        pending = [x[3:] for x in (run(at, "status", "--porcelain", "--untracked-files=all") or "").splitlines()]
        if any(x.strip('"').startswith(WATCHED) for x in [*changed.splitlines(), *pending]):
            return ("git commit と git push を 1 回の命令に並べない。順の検査は送る前に、コミットした後の形を見るので、"
                    "コミットしてから git push を別の呼び出しで打つ")
        return ""
    if not any(x.startswith(WATCHED) for x in changed.splitlines()):
        return ""
    p = subprocess.run([sys.executable, str(at / "tools/loop_check.py"), "--root", str(at), "--base", BASE, "--json"],
                       capture_output=True, encoding="utf-8", timeout=90)
    if p.returncode != 1:
        return ""
    bad = []
    for i in json.loads(p.stdout)["items"]:
        if i["kind"] != "error" or i["code"] not in BLOCK:
            continue
        shas = [i["where"]] if re.fullmatch(r"[0-9a-f]{7,40}", i["where"]) else re.findall(r"（([0-9a-f]{7,40})）", i["msg"])
        if not shas or not all(sent(at, s) for s in shas):
            bad.append(f"- {i['code']}: {i['msg']}")
    if not bad:
        return ""
    return ("順の検査（loop_check）が通らないので送らない。まだ送っていないコミットなので、作り直して直せる:\n" + "\n".join(bad[:8])
            + "\n例外にするのは人と相談して、実行の記録の loop_allow に理由を書く")


def main() -> int:
    inp = read_input()
    command = str((inp.get("tool_input") or {}).get("command") or "")
    if "push" not in command:
        return 0
    try:
        why = problem(command, root(inp))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as e:   # 回せないときは止めない（合否は PR の CI）
        print(f"check_push: 順の検査を回せなかった（{type(e).__name__}）", file=sys.stderr)
        return 0
    if why:
        print(why, file=sys.stderr)
        sys.exit(2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
