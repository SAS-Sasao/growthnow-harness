#!/usr/bin/env python3
"""SessionStart — 手元の main が origin/main より遅れていたら 1 行で知らせる（手順は .claude/rules/git-start.md）。

fetch は 5 秒で打ち切る。失敗しても止めない。pull はしない（作業中の変更とブランチは人とリードが扱う）。
"""
import os
import signal
import subprocess

from _common import context, read_input, root

TIMEOUT = 5


def git(base, *a):
    try:
        r = subprocess.run(["git", *a], cwd=base, capture_output=True, text=True, timeout=TIMEOUT)
    except Exception:
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def fetch(base) -> bool:
    """origin の main を取る。出力は捨てる（時間切れの後に、残った子のプロセスの出力を待たないため）。"""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")   # 認証を聞かれて止まらない
    env.setdefault("GIT_SSH_COMMAND", "ssh -oBatchMode=yes")
    try:
        p = subprocess.Popen(["git", "fetch", "--quiet", "origin", "main"], cwd=base, env=env, start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        return False
    try:
        return p.wait(timeout=TIMEOUT) == 0
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except Exception:
            p.kill()
        p.wait()
        return False


def message(base) -> str:
    """知らせる 1 行。知らせることが無ければ空。"""
    if not git(base, "remote", "get-url", "origin") or not git(base, "rev-parse", "--verify", "--quiet", "refs/heads/main"):
        return ""
    fetched = fetch(base)
    n = git(base, "rev-list", "--count", "refs/heads/main..refs/remotes/origin/main")
    if n.isdigit() and int(n):
        return (f"手元の main が origin/main より {n} コミット遅れている。作業を始める前に "
                ".claude/rules/git-start.md の手順で最新を取り込む")
    if not fetched:
        return "origin の main を取得できなかった（手元が最新かは未確認）"
    return ""


if __name__ == "__main__":
    text = message(root(read_input()))
    if text:
        context("SessionStart", text)
