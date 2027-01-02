#!/usr/bin/env python3
"""H11（SessionEnd）— 実行の記録を残す（.claude/run-log/。Git には入れない）。"""
import datetime
import json

from _common import read_input, root

inp = read_input()
base = root(inp)
d = base / ".claude/run-log"
d.mkdir(parents=True, exist_ok=True)
now = datetime.datetime.now().astimezone()
rec = {"at": now.isoformat(timespec="seconds"), "session_id": inp.get("session_id"), "reason": inp.get("reason"),
       "agent_type": inp.get("agent_type", "")}
with open(d / f"{now:%Y-%m-%d}.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
