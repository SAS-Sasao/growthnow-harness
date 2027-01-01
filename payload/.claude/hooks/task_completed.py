#!/usr/bin/env python3
"""H8（TaskCompleted）— 壊れた YAML・実在しない ID・Gherkin の構文エラーが残っていたら、チームメイトのタスクを完了にしない。
つながりの不足（要件の抜けなど）は途中では当たり前なので止めず、リードとレビューに任せる。
確かめられなかったとき（時間切れ・例外・読めない出力）も完了にしない。"""
import json
import re
import subprocess
import sys

from _common import read_input, root
from _fail_closed import fail_closed

LIMIT = 100   # 秒。settings.json の timeout（120）より短くする。timeout に達すると hook ごと取り消されて完了が通る
CHECK = "uv run python tools/spec_check.py --basics"
# 標準エラーにこの文があると、Claude Code は「台本が無い」と読み、終了コード 2 でも完了を通す（公式の説明）
READ_AS_MISSING = re.compile(r"no such file|can't open", re.I)


def stop(text: str) -> None:
    print("完了にできない（hooks H8）。" + READ_AS_MISSING.sub("（ファイルが無い）", text), file=sys.stderr)
    sys.exit(2)


def unsure(why: str) -> None:
    stop(f"{why}。次の順に進める:\n"
         f"1. `{CHECK}` を手で打つ（hook と同じ検査。時間の上限は無い）\n"
         "2. エラーが出たら直す。命令そのものが動かなければ uv sync を打ってからもう一度\n"
         "3. エラー 0 件になったら、もう一度タスクを完了にする（ほかの重い処理が終わってから）\n"
         "4. 手では 0 件なのに 2 回続けて止まるなら、手で打った結果を添えて人を呼ぶ。完了にしないまま次へ進まない")


fail_closed(unsure)
base = root(read_input())
try:
    p = subprocess.run([sys.executable, "tools/spec_check.py", "--basics", "--json"], cwd=base, capture_output=True, text=True,
                       timeout=LIMIT)
except subprocess.TimeoutExpired:
    unsure(f"検査が {LIMIT} 秒で終わらず、確かめられなかった")
try:
    lines = [f"- {e['code']} {e['where']}: {e['msg']}" for e in json.loads(p.stdout)["errors"]]
except (ValueError, KeyError, TypeError):
    unsure(f"検査の出力が読めず（終了コード {p.returncode}）、確かめられなかった")
if lines:
    stop("次を直す:\n" + "\n".join(lines[:10]))
