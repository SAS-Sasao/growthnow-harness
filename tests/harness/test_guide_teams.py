"""チームの頁 7 つの形。先頭の表から場面を選び、書いてある物をそのまま打てて、場面の終わりから表へ戻れる。"""
import pathlib
import re

import pytest

DOCS = pathlib.Path(__file__).resolve().parents[2] / "docs"
PAGES = ["guide-pj", "guide-req", "guide-design", "guide-build", "guide-infra", "guide-migration", "guide-lead"]
BACK = '<a href="#s-場面から探す">場面から探すへ戻る</a></p>'


def section(text: str, title: str) -> str:
    assert f"\n## {title}\n" in text, title
    return text.split(f"\n## {title}\n", 1)[1].split("\n## ", 1)[0]


def rows(text: str) -> list[list[str]]:
    lines = [ln for ln in section(text, "場面から探す").splitlines() if ln.startswith("|")]
    assert lines[0] == "| 今の場面 | 打つ物 | 終わると |"
    return [[c.strip() for c in ln.strip("|").split("|")] for ln in lines[2:]]


@pytest.mark.parametrize("page", PAGES)
def test_場面の表は_先頭の要点の次にあり_場面ごとに飛び先がある(page):
    text = (DOCS / f"{page}.md").read_text(encoding="utf-8")
    assert re.findall(r"(?m)^## (.+)$", text)[0] == "場面から探す"
    assert 1 <= len(re.findall(r"(?m)^- \*\*", text.split("\n## ", 1)[0])) <= 3   # 要点は 3 つまで
    assert len(rows(text)) >= 3
    assert [r[0] for r in rows(text) if not re.match(r"\[[^\]]+\]\((#s-|\./[\w-]+\.md#s-)[^)]+\)", r[0])] == []


@pytest.mark.parametrize("page", PAGES)
def test_打つ物は_そのまま打てる(page):
    """道具の名前だけ（tailor.py など）では打てない。/ で始まる Skill・ターミナルのコマンド・話す言葉・画面の操作のどれかで書く。"""
    for r in rows((DOCS / f"{page}.md").read_text(encoding="utf-8")):
        codes = re.findall(r"`([^`]+)`", r[1])
        assert codes or "「" in r[1] or "GitHub" in r[1] or "開く" in r[1], r
        assert [c for c in codes if re.match(r"(tools/)?\w+\.py\b", c)] == [], r


@pytest.mark.parametrize("page", PAGES)
def test_頁の中の場面は_終わりから表へ戻れる(page):
    text = (DOCS / f"{page}.md").read_text(encoding="utf-8")
    scenes = re.split(r'<p class="scene" markdown="1">', text)[1:]
    assert scenes
    for scene in scenes:
        assert BACK in re.split(r"(?m)^#{2,3} ", scene)[0], scene[:40]
