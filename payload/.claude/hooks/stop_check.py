#!/usr/bin/env python3
"""H6（Stop）— 実装のループ（GROWTHNOW_LOOP=1）では速い検査が落ちたまま終わらせない。
案件リードが人のいない間に動くときは、記録が権限の表に合わないまま終わらせない（tools/lead_authority.py verify）。
公式の決まりで、続けさせるのは連続 8 回で打ち切られる。"""
import json
import os
import subprocess
import sys

from _common import HOOKS, lead_session, read_input, root
from _fail_closed import fail_closed

LIMIT = 120   # 秒。案件リードの記録の確かめ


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
fails = []
for name, cmd, limit in [("単体テスト", [sys.executable, "-m", "pytest", "-q", "tests/unit", "-x"], 300),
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
if fails:
    block("\n\n".join(fails) + "\n\n直してから終える。テストと仕様は直さない（直したくなったら loop:blocked で人を呼ぶ）")
