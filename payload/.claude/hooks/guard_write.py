#!/usr/bin/env python3
"""H3・H12（PreToolUse: Edit|Write|MultiEdit|NotebookEdit）— 合格の条件を守り、担当ごとに書いてよい場所を絞る。"""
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

if r is not None and match(r, pol["generated"]):
    deny(f"{r} は生成物。手で書かない（tools/gen_ddl.py がエンティティ定義の YAML から作る）")

if agent == "loop-main":
    if r is None or not match(r, pol["loop_main"]):
        deny(f"ループのオーケストレーターは {r or path} を書けない。書くのは担当の Subagent（test-writer・implementer）")
    raise SystemExit(0)

if not agent or agent not in pol["agents"]:
    raise SystemExit(0)  # 人が話すメインのセッションと、案件の外の担当は絞らない

if r is None:
    deny(f"{agent} はプロジェクトの外（{path}）を書けない")
if agent in pol["protected"]["agents"] and match(r, pol["protected"]["paths"]):
    deny(f"{agent} は仕様書・golden master（{r}）を書き換えられない。仕様が誤っていそうなら止めて人を呼ぶ（loop:blocked）")
lock = pol["locked_tests"]
if agent == "test-writer" and (base / lock["state_file"]).exists() and match(r, lock["paths"]) and not match(r, lock["except"]):
    deny(f"テストの期待値は確定している（{lock['state_file']}）。{r} を変えるには人の承認が要る（loop:blocked）")
allowed = pol["agents"][agent]
if not match(r, allowed):
    deny(f"{agent} が書いてよいのは {', '.join(allowed) or '（無し。読むだけ）'}。{r} は書けない")
