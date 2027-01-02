#!/usr/bin/env python3
"""PreToolUse: Bash — git push の前に順の検査（tools/loop_check.py）を回し、テストと実装を混ぜた・順が逆などの、送った後では直せない順の誤りがあるコミットを止める。

誰の何を止めるか: 会話の中の担当と人の、うっかりした順の誤り（テストと実装を混ぜた・順が逆・赤の記録が無い・題の形）。わざと抜ける動きは対象でない。
壁: 命令の文の git push を見る hook。合否は PR の CI の loop_check が決める（この hook が回せないときは止めない）。

止めるのは DL1〜DL4・DL6（コミットの順・分け方・本文・題で、送った後は履歴を書き換えないと直せない）のうち、まだどの遠隔の枝にも無いコミットの分。
DL5（シナリオの結び付け）と DL7 は後のコミットで直せるので、PR の CI に任せる。命令の前に見るので、git commit と git push を
1 回の命令に並べたときは、まだ送っていない src/ か tests/ の変更があれば分けて打ち直させる。
見るのは送る作業場所の送る枝（cd・git -C を追う）。場所や枝が見分けられないときは、知らせて通す。
"""
import json
import pathlib
import re
import subprocess
import sys

from _common import read_input, root
from _lead_bash import PUSH_VALUE, located, moved, parse_git

BLOCK = ("DL1", "DL2", "DL3", "DL4", "DL6")
WATCHED = ("src/", "tests/")
BASE = "origin/main"
# 今の枝を聞く書き方。送る枝に書かれていれば HEAD と読む（送る前は中で走らせられない）
ASK = r"git\s+(?:branch\s+--show-current|rev-parse\s+--abbrev-ref\s+HEAD|symbolic-ref\s+--short\s+HEAD)"
CURRENT = re.compile(rf"\$\(\s*{ASK}\s*\)|`\s*{ASK}\s*`")
ASKED = "$CURRENT_BRANCH"


def git_calls(command: str, cwd: pathlib.Path) -> list[tuple[str, list[str], pathlib.Path | None]]:
    """命令の中の git の呼び出し: [(副コマンド, 引数, 働く場所)]。場所が読めないときは None。cd・前置き・bash -c の読み方は guard_bash と同じ部品。"""
    out = []
    for env, words, at in located(CURRENT.sub(lambda _: ASKED, command).replace("`", ";"), cwd):
        if words and words[0].rpartition("/")[2] == "git":
            sub, args, where = parse_git(words, moved(env, at))
            if "-C" not in words[:len(words) - len(args)]:   # git -C は、聞いた場所と送る場所が違うので読まない
                args = [a.replace(ASKED, "HEAD") for a in args]
            out.append((sub, args, None if any(w.startswith(("--git-dir", "--work-tree")) for w in words) else where))
    return out


def run(at: pathlib.Path, *args: str) -> str | None:
    p = subprocess.run(["git", "-C", str(at), "-c", "core.quotepath=false", *args], capture_output=True, encoding="utf-8", timeout=30)
    return p.stdout if p.returncode == 0 else None


def sent(at: pathlib.Path, sha: str) -> bool:
    return bool((run(at, "branch", "-r", "--contains", sha) or "").strip())


def unsure(what: str) -> None:
    print(f"check_push: {what}が見分けられないので、順の検査をせずに通す（合否は PR の CI）", file=sys.stderr)


def sources(at: pathlib.Path, args: list[str]) -> list[str] | None:
    """git push の引数から、送る枝（HEAD を含む）。消すだけ・タグだけなら空。読めないときは None。"""
    names, rest = [], list(args)
    repo_given = False
    while rest:
        a = rest.pop(0)
        if a in ("--all", "--mirror", "--branches"):
            return None
        if a in PUSH_VALUE:
            repo_given = repo_given or a == "--repo"
            rest = rest[1:]
        elif a.startswith("--repo="):
            repo_given = True
        elif not a.startswith("-"):
            names.append(a)
    specs = names if repo_given else names[1:]
    if not specs:
        return [] if "--tags" in args else ["HEAD"]
    out = []
    for spec in specs:
        if "$" in spec or "*" in spec:
            return None
        src = spec.lstrip("+").partition(":")[0].removeprefix("refs/heads/")
        if src in ("HEAD", "@"):
            out.append("HEAD")
        elif src and run(at, "rev-parse", "--verify", "-q", f"refs/heads/{src}") is not None:
            out.append(src)
        elif src and run(at, "rev-parse", "--verify", "-q", f"refs/tags/{src}") is None and src != "tag":
            return None
    return out


def worktree_of(at: pathlib.Path, branch: str) -> pathlib.Path | None:
    """branch を開いている作業場所。HEAD はここ。"""
    if branch == "HEAD" or (run(at, "branch", "--show-current") or "").strip() == branch:
        return at
    path = None
    for line in (run(at, "worktree", "list", "--porcelain") or "").splitlines():
        if line.startswith("worktree "):
            path = pathlib.Path(line[len("worktree "):])
        elif line == f"branch refs/heads/{branch}":
            return path
    return None


def order_errors(at: pathlib.Path) -> str:
    """at の枝の、まだ送っていないコミットの、後では直せない順の誤り。無ければ空。"""
    changed = run(at, "diff", "--name-only", "-z", f"{BASE}...HEAD")
    if changed is None or not any(x.startswith(WATCHED) for x in changed.split("\0")):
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
    return "\n".join(bad[:8])


def unsent_work(at: pathlib.Path) -> bool:
    """まだ送っていないコミットか、作業の木に、src/ か tests/ の変更があるか。"""
    names = (run(at, "log", "--name-only", "-z", "--format=", f"{BASE}..HEAD", "--not", "--remotes") or "").split("\0")
    names += [x[3:] if x[2:3] == " " else x for x in (run(at, "status", "--porcelain", "-z", "--untracked-files=all") or "").split("\0")]   # 名前を変えた物は、前の名前だけの欄が続く
    return any(x.strip().startswith(WATCHED) for x in names)


def problem(command: str, cwd: pathlib.Path) -> str:
    """止める理由。止めないなら空。"""
    committed = set()   # この命令の中で、push の前にコミットする作業場所
    for sub, args, where in git_calls(command, cwd):
        if sub not in ("commit", "push") or {"--delete", "-d", "--dry-run", "-n"} & set(args) and sub == "push":
            continue
        if where is None:
            if sub == "push":
                unsure("送る場所")
            continue
        top = (run(where, "rev-parse", "--show-toplevel") or "").strip() if where.is_dir() else ""
        if not top or not (pathlib.Path(top) / "tools/loop_check.py").is_file():
            continue
        top = pathlib.Path(top)
        if sub == "commit":
            committed.add(top)
            continue
        branches = sources(top, args)
        if branches is None:
            unsure("送る枝")
            continue
        for branch in branches:
            at = worktree_of(top, branch)
            if at is None:
                unsure(f"枝 {branch} を開いている作業場所")
            elif at in committed:
                if unsent_work(at):
                    return ("git commit と git push を 1 回の命令に並べない。順の検査は送る前に、コミットした後の形を見るので、"
                            "コミットしてから git push を別の呼び出しで打つ")
            elif bad := order_errors(at):
                return ("順の検査（loop_check）が通らないので送らない。まだ送っていないコミットなので、作り直して直せる:\n" + bad
                        + "\n例外にするのは人と相談して、実行の記録の loop_allow に理由を書く")
    return ""


def main() -> int:
    inp = read_input()
    command = str((inp.get("tool_input") or {}).get("command") or "")
    if "push" not in command:
        return 0
    try:
        why = problem(command, pathlib.Path(inp.get("cwd") or root(inp)))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as e:   # 回せないときは止めない（合否は PR の CI）
        print(f"check_push: 順の検査を回せなかった（{type(e).__name__}）", file=sys.stderr)
        return 0
    if why:
        print(why, file=sys.stderr)
        sys.exit(2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
