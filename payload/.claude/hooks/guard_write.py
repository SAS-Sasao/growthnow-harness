#!/usr/bin/env python3
"""H3・H12（PreToolUse: Edit|Write|MultiEdit|NotebookEdit）— 合格の条件を守り、担当ごとに書いてよい場所を絞る。"""
from _common import LEAD_MARK, deny, lead_config, lead_session, match, policy, read_input, rel, root, who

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

if lead_session(inp):
    try:
        LA, cfg = lead_config(inp)
    except Exception as e:
        deny(f"{LEAD_MARK} 権限の表が読めないので、人がいない間は書かない（{type(e).__name__}）")
    if r is None:
        deny(f"{LEAD_MARK} 人がいない間は、プロジェクトの外（{path}）を書かない")
    for op, what, g in LA.write_guards(cfg):
        if match(r, [g]):
            deny(f"{LEAD_MARK} {op} {what}: {r} は人がいない間は書かない（受け箱の「聞きたいこと」にする）")
    # 案件リードのメインと、書いてよい場所の決まりが無い担当は、リードの場所だけ
    if (agent == "lead" or agent not in pol["agents"]) and not match(r, pol["lead"]):
        deny(f"{LEAD_MARK} 案件リードが書くのは {', '.join(pol['lead'])} だけ。{r} は担当の Subagent が書く")

if agent == "loop-main":
    if r is None or not match(r, pol["loop_main"]):
        deny(f"ループのオーケストレーターは {r or path} を書けない。書くのは担当の Subagent（test-writer・implementer）")
    raise SystemExit(0)

if not agent or agent == "lead" or agent not in pol["agents"]:
    raise SystemExit(0)  # 人が話すメインのセッションと、案件の外の担当は絞らない

if r is None:
    deny(f"{agent} はプロジェクトの外（{path}）を書けない")
if agent in pol["protected"]["agents"] and match(r, pol["protected"]["paths"]):
    deny(f"{agent} は仕様書・golden master（{r}）を書き換えられない。仕様が誤っていそうなら止めて人を呼ぶ（loop:blocked）")
lock = pol["locked_tests"]
if agent == "test-writer" and (base / lock["state_file"]).exists() and match(r, lock["paths"]) and not match(r, lock["except"]):
    deny(f"テストの期待値は確定している（{lock['state_file']}）。{r} を変えるには人の承認が要る（loop:blocked）")
deps = pol["dependencies"]
if agent in deps["agents"] and match(r, deps["paths"]):
    deny(f"{agent} は依存の定義と lock（{r}）を書かない。{deps['hint']}")
allowed = pol["agents"][agent]
if not match(r, allowed):
    deny(f"{agent} が書いてよいのは {', '.join(allowed) or '（無し。読むだけ）'}。{r} は書けない")
