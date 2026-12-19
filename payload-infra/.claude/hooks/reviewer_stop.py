#!/usr/bin/env python3
"""H7（SubagentStop: infra-reviewer）— レビューの出力が決めた JSON の形か（verdict・composite・findings）。"""
import json
import re

from _common import read_input

inp = read_input()
if inp.get("stop_hook_active"):
    raise SystemExit(0)
msg = inp.get("last_assistant_message") or ""
ok = False
for b in re.findall(r"```json\s*(\{.*?\})\s*```", msg, flags=re.S):
    try:
        ok = ok or {"verdict", "composite", "findings"} <= set(json.loads(b))
    except Exception:
        pass
if not ok:
    print(json.dumps({"decision": "block", "reason": "結果を ```json ブロックで返す（verdict・composite・scores・findings・destructive）。.claude/skills/infra-team/references/review.md の形"}, ensure_ascii=False))
