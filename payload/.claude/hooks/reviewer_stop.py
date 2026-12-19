#!/usr/bin/env python3
"""H7（SubagentStop: レビュアー）— レビュアーの出力が決めた JSON の形か（verdict・composite・findings）。"""
import json
import re

from _common import read_input

inp = read_input()
if inp.get("stop_hook_active"):
    raise SystemExit(0)
msg = inp.get("last_assistant_message") or ""
blocks = re.findall(r"```json\s*(\{.*?\})\s*```", msg, flags=re.S)
ok = False
for b in blocks:
    try:
        d = json.loads(b)
        ok = {"verdict", "composite", "findings"} <= set(d)
    except Exception:
        pass
if not ok:
    print(json.dumps({"decision": "block", "reason": "結果を ```json ブロックで返す（verdict・composite・scores・findings・fix_suggestions）。.claude/skills/review/references/viewpoints.md の形"}, ensure_ascii=False))
