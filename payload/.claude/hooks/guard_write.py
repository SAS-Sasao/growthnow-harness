#!/usr/bin/env python3
"""H3・H12（PreToolUse: Edit|Write|MultiEdit|NotebookEdit）— 合格の条件を守り、担当ごとに書いてよい場所を絞る。"""
import os
import pathlib
import re

from _fail_closed import deny_unsure, fail_closed, read_strict

fail_closed(deny_unsure)   # 下の部品の読み込みで落ちても止める
from _answer import ANSWER, PLACE
import after_bash
from _common import (LEAD_MARK, SWITCH, deny, deploy_mode, lead_config, lead_session, local_source, match, mode_in,
                     nobody, policy, rel, root, test_locks, who)
from _definition import DEFINED, definition, place_reason, rules, table
from _web_tests import is_web_test
from _project_guards import LEDGER, approval_marks, is_user_config

inp = read_strict()
base = root(inp)
if not after_bash.sound(str(root(inp)), os.path.dirname(os.path.abspath(__file__))):      # 守りの写しが書き換わっている。settings.json の文が、案件の側で見直す
    raise SystemExit(3)
if why := after_bash.unsure(str(root(inp))):
    deny(why)
ti = inp.get("tool_input") or {}
path = ti.get("file_path") or ti.get("notebook_path") or ""
if not path:
    raise SystemExit(0)
r = rel(path, base)
pol = policy()
agent = who(inp)



def after_edit(path) -> str | None:
    """Edit・MultiEdit・Write の後の本文。再現できなければ None。"""
    if "content" in ti:
        return str(ti["content"])
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    for e in ti.get("edits") or [ti]:
        old, new = str(e.get("old_string") or ""), str(e.get("new_string") or "")
        if not old or old not in text:
            return None
        text = text.replace(old, new) if e.get("replace_all") else text.replace(old, new, 1)
    return text


# 反映の守りが読む値は、守られる側（AI。どのセッションも）が緩められないようにする
if re.search(r"(^|/)\.git/(refs/|logs/|packed-refs$|config(\.worktree)?$)", str(path)):
    deny("origin/main の記録（.git の参照と設定）は手で書かない（反映の守りが読む）")
if is_user_config(str(path)) and (source := local_source(base)):
    deny(f"デプロイのモードが local の間は、利用者の git の設定を書き換えない（origin の行き先を変えられる。{source}）")
if r == "project.yaml" and deploy_mode(base) == "local":
    after = after_edit(base / r)
    if after is None or mode_in(after) != "local":
        deny(f"run.deploy を local から緩めるのは人だけ（AI は書き換えない）。{SWITCH}")

if str(path).replace("\\", "/").endswith(LEDGER):      # 変更管理台帳。承認・却下の欄は、人が起動する workflow だけが書く
    ledger = base / path      # path が絶対なら path のまま
    after = after_edit(ledger)
    if after is None:          # 直す前の文が無い（道具も失敗する）か、新しいファイル。書く文だけを見る
        after = "\n".join(str(e.get("new_string") or "") for e in ti.get("edits") or [ti])
        before = []
    else:
        before = approval_marks(ledger.read_text(encoding="utf-8")) if ledger.exists() else []
    if approval_marks(after) != before:
        deny(f"{LEDGER} の承認・却下・判断の欄は手で書かない。人が GitHub の画面（Actions の「変更の承認」）で起動して記録する（判断は記録から導く。「保留」は書ける）")

if r is not None and match(r, pol["generated"]):
    deny(f"{r} は生成物。手で書かない（tools/gen_ddl.py がエンティティ定義の YAML から作る）")

if r is not None and (agent in pol["agents"] or agent in ("loop-main", "lead")) and match(r, [test_locks().LOCKS + "/*"]):
    deny(f"{r}（テストの確定の一覧）は tools/test_lock.py だけが書く。外すのは人の承認だけで、担当は理由を返し、統括が tools/lock_release.py ask で申し出る")

if r == "docs/00-project/test-unlocks.yaml" and (agent in pol["agents"] or nobody(inp)):      # 名前をここに書くのは、前の版の道具が残る案件でも止めるため
    deny(f"{r}（確定した試験を外す承認の記録）は人だけが書く。理由を書いて tools/lock_release.py ask で申し出て、次へ進む")

if r == PLACE and (agent in pol["agents"] or nobody(inp)):
    deny(ANSWER)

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
if agent in DEFINED:                       # 書く場所を作り方の定義が決める担当。定義が無ければ g は None で、下の表のまま
    g = definition(base)
if agent in pol["protected"]["agents"] and match(r, pol["protected"]["paths"]):
    deny(f"{agent} は仕様書・golden master（{r}）を書き換えられない。仕様が誤っていそうなら止めて人を呼ぶ（loop:blocked）")
deps = pol["dependencies"]
if agent in deps["agents"] and match(r, deps["paths"]):
    deny(f"{agent} は依存の定義と lock（{r}）を書かない。{deps['hint']}")
if match(pathlib.PurePosixPath(r).name, pol["test_config"].get(agent, [])):
    deny(f"{agent} は試験の集め方・飛ばし方を変えるファイル（{r}）を書けない")
if agent in pol["agents"] and r in test_locks().OUTER:
    deny(f"{agent} は契約のテスト全部に効くファイル（{r}）を書けない")
if agent == "implementer" and is_web_test(r):
    deny(f"{agent} は画面の単体の試験（{r}）を書けない。書くのは test-writer")
if agent == "test-writer" and r.startswith(test_locks().HARNESS_TESTS):
    deny(f"{agent} は汎用版の道具のテスト（{r}）を書けない")
if agent == "test-writer" or agent in DEFINED and g:      # 定義のある案件では、走り方のファイルを書く環境の担当にも当てる
    try:
        locked = test_locks().locked(rules(base))
    except ValueError as e:
        deny(f"テストの確定の一覧が読めないので、{agent} は書かない（{e}）")
    if r in locked:
        deny(f"テストの期待値は確定している（{test_locks().LOCKS}/）。{r} を変えるには人の承認が要る（loop:blocked）")
    if any(test_locks().affects(r, t) or agent in DEFINED and g and g.affects(r, t) for t in locked):
        deny(f"{r} は確定したテストに効く。下の階層の新しいディレクトリ（tests/unit/<feature>/ など）に置く")
allowed = pol["agents"][agent]
if agent in DEFINED and g:
    if not g.may(agent, r, table):
        deny(place_reason(g, agent, r))
    raise SystemExit(0)
if not match(r, allowed):
    deny(f"{agent} が書いてよいのは {', '.join(allowed) or '（無し。読むだけ）'}。{r} は書けない")
