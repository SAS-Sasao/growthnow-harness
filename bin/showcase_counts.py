#!/usr/bin/env python3
"""showcase_counts — 強みを伝える頁（docs/showcase.html）の数を、今の中身から数え直す。

  uv run python bin/showcase_counts.py            # 数え直して、頁に書く
  uv run python bin/showcase_counts.py --check    # 頁が古くないかだけを見る

数える物: AI の担当（payload/.claude/agents）、作れる文書（documents.yaml。廃止を除く）、仕組みを確かめる試験（payload/tests/tools の件数）、
工程ごとの文書の数。粒の元の数も試験の件数に合わせる。版を出す直前に 1 回打つ（試験を集めるので 1 分ほどかかる）。
終わりの値: 0 = 書いた・古くない / 1 = --check で古い / 2 = 数えられない。
"""
from __future__ import annotations

import argparse
import datetime
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "payload/tools"))
import source_yaml as yaml  # noqa: E402

PAGE = ROOT / "docs/showcase.html"
# 頁に並ぶ順の工程と、そこで作る文書。書いていない物は documents.yaml の phase で決める
STAGES = ("現行の調査", "要件定義", "設計", "試験", "実装", "移行", "運用")
PICKED = {
    "現行の調査": "R14 R05 R06",
    "要件定義": "R01 R02 R04 R12 R13 X03 R15 R16 I01",
    "試験": "T01 T02 T03 T04 T08 T09 T10 T21 T06 T07",
    "移行": "P03 D04 D10 D05 D06 D27 T05 T11 P06",
}
BY_PHASE = {"基本設計": "設計", "詳細設計": "設計", "運用保守": "運用", "テスト": "試験", "移行": "移行"}


def documents() -> tuple[list[int], list[str], int]:
    """工程ごとの数・どの工程にも入れない文書（全体に関わる物・様式ちがい・社内の物）・全部の数。"""
    rows = [x for x in yaml.safe_load((ROOT / "payload/docs/documents.yaml").read_text(encoding="utf-8"))["documents"] if x.get("status") != "廃止"]
    picked = {f"DOC-{i}": stage for stage, ids in PICKED.items() for i in ids.split()}
    where = {x["id"]: picked.get(x["id"]) or BY_PHASE.get(x.get("phase")) for x in rows}
    return [sum(v == s for v in where.values()) for s in STAGES], [k for k, v in where.items() if v is None], len(rows)


def count() -> dict:
    out = subprocess.run(["uv", "run", "pytest", "--collect-only", "-q", "tests/tools"], cwd=ROOT / "payload", capture_output=True, text=True)
    got = re.search(r"(\d+) tests? collected", out.stdout)
    if out.returncode or not got:
        sys.exit(f"試験を数えられない（終わりの値 {out.returncode}）\n{out.stdout[-400:]}{out.stderr[-400:]}")
    stages, _, total = documents()
    today = datetime.date.today()
    return {"agents": len(list((ROOT / "payload/.claude/agents").glob("*.md"))), "documents": total, "tests": int(got[1]), "stages": stages,
            "day": f"{today.year}年{today.month}月{today.day}日"}


def rewrite(page: str, n: dict) -> str:
    def put(pattern: str, new: str, text: str) -> str:
        text, times = re.subn(pattern, lambda m: m[1] + new + m[2], text)
        if times != 1:
            sys.exit(f"頁に、数を書く場所が {times} 個ある（1 個のはず）: {pattern}")
        return text

    for mark, value in (("A", str(n["agents"])), ("D", str(n["documents"])), ("N", f"{n['tests']:,}"), ("T", n["day"])):
        page = put(rf"(<!--{mark}-->)[^<]*(<!--/{mark}-->)", value, page)
    page = put(r"(\n  tests: )\d+( )", str(n["tests"]), page)
    return put(r"(TEETH = \[)[\d, ]+(\])", ", ".join(map(str, n["stages"])), page)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="書かずに、古いかだけを見る")
    check = ap.parse_args().check
    old = PAGE.read_text(encoding="utf-8")
    n = count()
    if check:                       # 日だけの違いは古いと見ない
        n["day"] = re.search(r"<!--T-->([^<]*)<!--/T-->", old)[1]
    new = rewrite(old, n)
    print(f"担当 {n['agents']}・文書 {n['documents']} 種・試験 {n['tests']:,} 件・工程ごと {n['stages']}")
    if new == old:
        print("頁の数は、今の中身と合う")
        return 0
    if check:
        print("頁の数が古い: uv run python bin/showcase_counts.py")
        return 1
    PAGE.write_text(new, encoding="utf-8")
    print("頁を書き直した。止まった絵（立体を描けない時と印刷の時の絵）の中の数は変わらないので、工程ごとの数が変わった時は絵も撮り直す")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
