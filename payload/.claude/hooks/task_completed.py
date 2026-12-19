#!/usr/bin/env python3
"""H8（TaskCompleted）— 壊れた YAML・実在しない ID・Gherkin の構文エラーが残っていたら、チームメイトのタスクを完了にしない。
つながりの不足（要件の抜けなど）は途中では当たり前なので止めず、リードとレビューに任せる。"""
import json
import subprocess
import sys

from _common import read_input, root

inp = read_input()
base = root(inp)
p = subprocess.run([sys.executable, "tools/spec_check.py", "--json"], cwd=base, capture_output=True, text=True, timeout=120)
try:
    res = json.loads(p.stdout)
except Exception:
    raise SystemExit(0)
hard = [e for e in res.get("errors", []) if e["code"] in ("Y1", "Y2", "Y3", "G1")]
if hard:
    lines = [f"- {e['code']} {e['where']}: {e['msg']}" for e in hard[:10]]
    print("完了にできない（hooks H8）。次を直す:\n" + "\n".join(lines), file=sys.stderr)
    sys.exit(2)
