#!/usr/bin/env python3
"""H1（SessionStart）— インフラのリポジトリの状態を渡す: ブランチ・環境・最後の反映。"""
import subprocess

from _common import context, read_input, root

inp = read_input()
base = root(inp)


def git(*a):
    try:
        return subprocess.run(["git", *a], cwd=base, capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return ""


envs = sorted(p.name for p in (base / "envs").iterdir() if p.is_dir()) if (base / "envs").exists() else []
context("SessionStart", f"インフラのリポジトリ。ブランチ: {git('branch', '--show-current') or '不明'}。環境: {', '.join(envs) or '無し'}。"
        "手元は fmt・validate・plan まで。反映は Actions（infra-apply）だけ。始めるときは /infra-team")
