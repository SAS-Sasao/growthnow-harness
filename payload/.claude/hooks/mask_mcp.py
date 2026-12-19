#!/usr/bin/env python3
"""H13（PostToolUse: mcp__.*）— チケット・チャット・議事録の出力の個人情報を伏せてから AI に渡す。

伏せるもの: メールアドレス・電話番号と、対応表（環境変数 GROWTHNOW_MASK_DICT が指す JSON。
{"実名や発注元名": "P-07"}）にある名前。対応表はリポジトリの外に置き、AI に読ませない。
伏せる範囲は GrowthNow の N50 で未決。RFP は伏せない（D-19）が、MCP で読んだときは同じく通る（名前が対応表にあれば置き換わる）。
置き換わるのは Claude が見る出力だけで、OpenTelemetry などの計測には元の出力が残る（公式ドキュメント）。
"""
import json
import os
import pathlib
import re

from _common import read_input

inp = read_input()
out = inp.get("tool_response")
if out is None:
    raise SystemExit(0)
names = {}
dict_path = os.environ.get("GROWTHNOW_MASK_DICT")
if dict_path and pathlib.Path(dict_path).exists():
    names = json.loads(pathlib.Path(dict_path).read_text(encoding="utf-8"))
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"\b0\d{1,4}-\d{1,4}-\d{3,4}\b")
changed = False


def mask(v):
    global changed
    if isinstance(v, str):
        s = EMAIL.sub("[メール]", v)
        s = PHONE.sub("[電話]", s)
        for real, sym in sorted(names.items(), key=lambda x: -len(x[0])):
            s = s.replace(real, sym)
        changed |= s != v
        return s
    if isinstance(v, list):
        return [mask(x) for x in v]
    if isinstance(v, dict):
        return {k: mask(x) for k, x in v.items()}
    return v


masked = mask(out)  # 形はそのまま（形が合わないと元の出力が渡ることがある）
if changed:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": masked,
                                             "additionalContext": "MCP の出力の個人情報を伏せた（hooks H13）"}}, ensure_ascii=False))
