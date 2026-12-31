"""設計を回して凍結するまでに打つコマンドの順が、手順を書いた 3 つの頁で同じ。頁ごとに順が違うと、読む頁によって段が抜ける。"""
import pathlib

import pytest

DOCS = pathlib.Path(__file__).resolve().parents[2] / "docs"
ORDER = (
    "tools/wbs_plan.py from-requirements --write",       # 要件定義と設計の間（WBS の仮の行）
    "/design-team --mode 初回 --limit 180",
    "tools/spec_check.py --release spec",
    "tools/spec_check.py --release spec --record-gate spec/v1",
    "gh pr merge",                                       # 記録まで入れてから、設計の PR を 1 本でマージする
    "gh workflow run spec-release -f version=1",
)


@pytest.mark.parametrize(("page", "start"), [
    ("guide-start.md", "### 初めて回すとき（設計の承認まで）"),
    ("guide-design.md", "### 設計"),
    ("runbook.md", "### 設計を承認して、仕様書を凍結する"),
])
def test_設計から凍結までに打つ順が_どの頁でも同じ(page, start):
    text = (DOCS / page).read_text()
    assert f"\n{start}\n" in text
    at = text.index(f"\n{start}\n")
    for command in ORDER:
        found = text.find(command, at)
        assert found >= 0, f"{page}: 「{command}」が、前のコマンドの後に無い"
        at = found + len(command)


def test_済んだ要件定義から設計へ進むときに_pj_の設計までを案内しない():
    """`/pj --until design` は PJ 管理チームから呼ぶ。要件定義が済んだ案件で打つと、済んだチームから回り直す。"""
    for page in ("guide-start.md", "guide-design.md", "runbook.md"):
        lines = [ln for ln in (DOCS / page).read_text().splitlines()
                 if "/pj --until design" in ln and "--mode 改訂" not in ln]
        assert lines == [], page
