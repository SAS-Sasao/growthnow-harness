#!/usr/bin/env python3
"""H3（PreToolUse: Edit|Write|MultiEdit|NotebookEdit）— インフラの担当ごとに書いてよい場所を絞り、状態のファイルと秘密情報を守る。"""
from _common import deny, match, policy, read_input, rel, root, who

inp = read_input()
base = root(inp)
ti = inp.get("tool_input") or {}
path = ti.get("file_path") or ti.get("notebook_path") or ""
if not path:
    raise SystemExit(0)
r = rel(path, base)
pol = policy()
agent = who(inp)

if r is not None and match(r, pol["never"]):
    deny(f"{r} は状態・秘密情報のファイル。手で書かない（state は backend、値は secret と vars）")
if not agent or agent not in pol["agents"]:
    raise SystemExit(0)  # 人が話すメインのセッションは絞らない
if r is None:
    deny(f"{agent} はプロジェクトの外（{path}）を書けない")
allowed = pol["agents"][agent]
if not match(r, allowed):
    deny(f"{agent} が書いてよいのは {', '.join(allowed) or '（無し。読むだけ）'}。{r} は書けない")
