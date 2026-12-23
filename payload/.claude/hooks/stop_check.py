#!/usr/bin/env python3
"""H6（Stop）— 実装のループ（GROWTHNOW_LOOP=1）では速い検査が落ちたまま終わらせない。
案件リードが人のいない間に動くときは、記録が権限の表に合わないまま終わらせない（tools/lead_authority.py verify）。
公式の決まりで、続けさせるのは連続 8 回で打ち切られる。"""
import json
import os
import subprocess
import sys

from _common import HOOKS, lead_session, read_input, root

inp = read_input()
base = root(inp)
if os.environ.get("GROWTHNOW_LOOP") != "1":
    if lead_session(inp):
        p = subprocess.run([sys.executable, str(HOOKS.parent.parent / "tools/lead_authority.py"), "verify", "--root", str(base)],
                           capture_output=True, text=True, timeout=120)
        if p.returncode == 1 and p.stdout.strip():
            print(json.dumps({"decision": "block", "reason": "案件リードの記録が権限の表に合わない:\n" + p.stdout[-1500:]
                              + "\n直してから終える（権限の表は変えない）"}, ensure_ascii=False))
        elif p.returncode != 0:
            print(json.dumps({"systemMessage": "lead_authority verify を回せなかった: " + p.stderr[-300:]}, ensure_ascii=False))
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
    print(json.dumps({"decision": "block", "reason": "\n\n".join(fails) + "\n\n直してから終える。テストと仕様は直さない（直したくなったら loop:blocked で人を呼ぶ）"}, ensure_ascii=False))
