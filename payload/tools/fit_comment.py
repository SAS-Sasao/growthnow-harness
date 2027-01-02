#!/usr/bin/env python3
"""fit_comment — 検査の結果を、PR のコメントに書ける長さに収める。長すぎると、知らせそのものが出ない。

  uv run python tools/fit_comment.py full.md --max 200000 > body.md

長さはバイトで数える。GitHub の断りの文は「maximum is 65536 characters」だが、約 22 万バイト（12 万字）のコメントは書けている。
Infracost の道具も、この文の上限を 262144 バイトと読み、それでも断られたので 200000 バイトにしている。公式の文書に数は見つからない。
そのため workflow は、まず 200000 バイトで書き、断られたら 60000 バイト（必ず 65536 字より短い）で書き直す。
省く順: 表の「情報」の行を後ろから → それでも長ければ真ん中。一番上の「人が見る」節・エラー・警告・終わりの文を残す。
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys

INFO = "| 情報 |"
ROOM = 600      # 省いた事を書く文の分


def _size(text: str) -> int:
    return len(text.encode("utf-8"))


def _note(what: str) -> str:
    repo, run = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_RUN_ID")
    log = f"[この検査の実行の記録]({os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{repo}/actions/runs/{run})か、" if repo and run else ""
    return f"**長すぎてコメントに書けないので、{what}を省いた。** 全部は、{log}手元の `uv run python tools/spec_check.py` で見る。\n\n"


def _clip(text: str, size: int, tail: bool = False) -> str:
    """初めか終わりの size バイトまで。字の途中では切らず、行の切れ目があれば、そこで切る。"""
    raw = text.encode("utf-8")
    got = (raw[-size:] if tail else raw[:size]).decode("utf-8", "ignore")
    half = len(got) // 2        # 切れ目が遠い（1 行がとても長い）なら、行の途中で切る
    if tail:
        at = got.find("\n")
        return got[at + 1:] if 0 <= at < half else got
    at = got.rfind("\n")
    return got[:at + 1] if at >= half else got


def fit(text: str, limit: int) -> str:
    if _size(text) <= limit:
        return text
    lines, over = text.splitlines(keepends=True), _size(text) - (limit - ROOM)
    gone = set()
    for i in range(len(lines) - 1, -1, -1):
        if over <= 0:
            break
        if lines[i].startswith(INFO):
            gone.add(i)
            over -= _size(lines[i])
    kept = "".join(x for i, x in enumerate(lines) if i not in gone)
    what = [f"表の「情報」の {len(gone)} 行"] if gone else []
    if over > 0:
        room = limit - ROOM - 10
        kept = _clip(kept, room * 3 // 4) + "\n\n（中略）\n\n" + _clip(kept, room // 4 - 20, tail=True)
        what.append("真ん中の部分")
    head, sep, rest = kept.partition("\n\n") if kept.startswith("#") else ("", "", kept)
    return head + sep + _note("と、".join(what)) + rest


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--max", type=int, default=200_000, help="上限（バイト）")
    a = ap.parse_args()
    sys.stdout.write(fit(pathlib.Path(a.file).read_text(encoding="utf-8"), a.max))
    return 0


if __name__ == "__main__":
    sys.exit(main())
