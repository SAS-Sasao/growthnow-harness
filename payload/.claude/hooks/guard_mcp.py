#!/usr/bin/env python3
"""H13（PreToolUse: mcp__.*）— 人がいない間の案件リードでは、外へ送る MCP の道具を止める（権限の表の W06）。
道具の名前で見分けるため漏れは残る。人と話しているふつうのセッションは止めない。"""
import re

from _fail_closed import deny_unsure, fail_closed, read_strict

fail_closed(deny_unsure)   # 下の部品の読み込みで落ちても止める
from _common import LEAD_MARK, deny, lead_session

SEND = {"send", "post", "reply", "share", "forward", "publish", "upload", "invite", "respond", "comment"}
READ = {"get", "list", "read", "search", "fetch", "query", "describe"}

inp = read_strict()
if not lead_session(inp):
    raise SystemExit(0)
tool = str(inp.get("tool_name", "")).split("__")[-1]
words = [w.lower() for w in re.split(r"[_\-]|(?<=[a-z])(?=[A-Z])", tool) if w]
if words and words[0] not in READ and (SEND & set(words) or "create_draft" in tool):
    deny(f"{LEAD_MARK} W06 客先や外へ出すもの: 人がいない間は {tool} を呼ばない。受け箱の「聞きたいこと」にする")
