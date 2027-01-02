#!/usr/bin/env python3
"""H6（Stop）— 実装のループ（GROWTHNOW_LOOP=1）では速い検査が落ちたまま終わらせない。
案件リードが人のいない間に動くときは、記録が権限の表に合わないまま終わらせない（tools/lead_authority.py verify）。
案件が作り方の定義を持てば、試験の入口（entry.test）のある部品の試験を全部走らせる。
公式の決まりで、続けさせるのは連続 8 回で打ち切られる。"""
import json
import os
import subprocess
import sys
import time

from _common import HOOKS, lead_session, read_input, root, test_locks
from _fail_closed import fail_closed

LIMIT = 120   # 秒。案件リードの記録の確かめ
WHOLE = 860   # 秒。部品の試験まで含めた全部。settings.json の timeout（900）に達すると、hook ごと取り消されて終われてしまう


def block(reason: str) -> None:
    print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))
    sys.exit(0)


def unsure(why: str) -> None:
    block(f"{why}。`uv run python tools/lead_authority.py verify` を手で打つ（ループでは単体テスト・test_lock・spec_check も）。"
          "通ったらもう一度終える。動かなければ uv sync を打ち、それでも動かなければ、確かめられなかったことを人に伝える（続けて止まる回数は 8 回までで、道具を呼ぶと数え直しになる）")


fail_closed(unsure)
inp = read_input()
base = root(inp)
if os.environ.get("GROWTHNOW_LOOP") != "1":
    if lead_session(inp):
        try:
            p = subprocess.run([sys.executable, str(HOOKS.parent.parent / "tools/lead_authority.py"), "verify", "--root", str(base)],
                               capture_output=True, text=True, timeout=LIMIT)
        except subprocess.TimeoutExpired:
            unsure(f"案件リードの記録の検査が {LIMIT} 秒で終わらず、確かめられなかった")
        if p.returncode == 1 and p.stdout.strip():
            block("案件リードの記録が権限の表に合わない:\n" + p.stdout[-1500:] + "\n直してから終える（権限の表は変えない）")
        elif p.returncode != 0:
            unsure(f"案件リードの記録を確かめられなかった（終了コード {p.returncode}: {p.stderr[-300:]}）")
    raise SystemExit(0)
fails, until = [], time.monotonic() + WHOLE
try:
    g = test_locks().own(base)
except Exception as e:                    # 定義が使えなければ、どの試験を走らせるかが決まらない
    if not type(e).__module__.startswith("stacks"):
        raise
    block(f"作り方の定義が使えない: {e}。直してから終える")
for name, cmd, limit in [*([("単体テスト", [sys.executable, "-m", "pytest", "-q", "tests/unit", "-x"], 300)]
                           if g is None or g.given("tests/unit/a/test_a.py") else []),
                         ("テストの確定", [sys.executable, "tools/test_lock.py", "check", "--require-all"], 30),
                         ("spec-check", [sys.executable, "tools/spec_check.py", "--build"], 480)]:
    try:
        p = subprocess.run(cmd, cwd=base, capture_output=True, text=True, timeout=limit)
    except subprocess.TimeoutExpired:     # 時間切れは「通った」にしない
        fails.append(f"{name} が {limit} 秒で終わらない")
        continue
    if p.returncode not in (0, 5):  # pytest の 5 はテストが 1 本も無い
        out = p.stdout + p.stderr
        rows = "\n".join(x for x in out.splitlines() if x.startswith("| エラー"))[:1500]   # 表は後ろを切ると重い行が落ちる
        fails.append(f"{name} が落ちている:\n{rows or out[-1500:]}")
told = []
if g:
    from stacks import results            # 結果のファイルを読み、確定した UT と照らす（0 件・飛ばし・失敗の印・壊れた結果・前の結果を通さない）
    for c in g.d.components:
        if "bundle" in c.data:
            continue
        name, limit = f"部品 {c.id} の試験", min(results.limit_of(c), int(until - time.monotonic()))
        if limit < 1:
            fails.append(f"{name} を走らせる時間が残っていない（全部で {WHOLE} 秒まで）")
            continue
        found, notes = results.check(base, g, c.id, limit)
        told += [x for x in notes if x.startswith("部品") and "見ていない" in x]
        if found:
            fails.append(f"{name}（{c.data['entry']['test']}）が通っていない:\n{results.report(found)}")
if fails:
    block("\n\n".join(fails) + "\n\n直してから終える。テストと仕様は直さない（直したくなったら loop:blocked で人を呼ぶ）")
if told:
    print(json.dumps({"systemMessage": "。".join(told)}, ensure_ascii=False))
