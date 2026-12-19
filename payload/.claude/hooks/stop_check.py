#!/usr/bin/env python3
"""H6（Stop）— 実装のループ（GROWTHNOW_LOOP=1）でだけ、速い検査が落ちたまま終わらせない。
公式の決まりで、続けさせるのは連続 8 回で打ち切られる。"""
import json
import os
import subprocess
import sys

from _common import read_input, root

if os.environ.get("GROWTHNOW_LOOP") != "1":
    raise SystemExit(0)
inp = read_input()
base = root(inp)
fails = []
for name, cmd in [("単体テスト", [sys.executable, "-m", "pytest", "-q", "tests/unit", "-x"]),
                  ("spec-check", [sys.executable, "tools/spec_check.py", "--build"])]:
    p = subprocess.run(cmd, cwd=base, capture_output=True, text=True, timeout=300)
    if p.returncode not in (0, 5):  # pytest の 5 はテストが 1 本も無い
        fails.append(f"{name} が落ちている:\n{(p.stdout + p.stderr)[-1500:]}")
if fails:
    print(json.dumps({"decision": "block", "reason": "\n\n".join(fails) + "\n\n直してから終える。テストと仕様は直さない（直したくなったら loop:blocked で人を呼ぶ）"}, ensure_ascii=False))
