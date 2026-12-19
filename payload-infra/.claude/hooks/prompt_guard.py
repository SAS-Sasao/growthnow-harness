#!/usr/bin/env python3
"""H2（UserPromptSubmit）— 貼り付けた文にメールアドレス・電話番号らしき文字列があれば警告する（止めない）。"""
import json
import re

from _common import read_input

inp = read_input()
text = inp.get("prompt", "")
hits = []
if re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text):
    hits.append("メールアドレス")
if re.search(r"\b0\d{1,4}-\d{1,4}-\d{3,4}\b", text):
    hits.append("電話番号")
if hits:
    msg = f"入力に{'・'.join(hits)}らしき文字列がある。要件・仕様には書かず、人は記号か役割で書く（伏せる範囲は GrowthNow の N50）"
    print(json.dumps({"systemMessage": msg, "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": msg}}, ensure_ascii=False))
