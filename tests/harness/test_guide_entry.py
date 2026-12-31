"""手引きの入口（docs/index.html）が、1 分で読む頁を選べる形になっているか。"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import build_docs
import pytest

FIGS = ("guide-entry", "guide-entry-narrow")   # 横長の図と、狭い画面で切り替わる縦の図
NAMES = {stem: name for _, pages in (*build_docs.USERS, ("", build_docs.MAKERS)) for stem, name, _ in pages}
NOTES = {stem: note for _, pages in (*build_docs.USERS, ("", build_docs.MAKERS)) for stem, _, note in pages}


@pytest.fixture(scope="module")
def main() -> str:
    page = build_docs.build()[build_docs.DOCS / "index.html"]
    return page[page.index("<main") : page.index("</main>")]


def links(name: str) -> list[ET.Element]:
    root = ET.fromstring((build_docs.DOCS / "img" / f"{name}.svg").read_text(encoding="utf-8"))
    assert root.get("role") != "img", "role=img にすると、図の中のリンクが読み上げから消える"
    return [el for el in root.iter() if el.tag.endswith("}a")]


def test_入口は_何の頁か_要点_図_頁の説明の順に並ぶ(main):
    marks = ["<h1>", 'class="lead"', 'class="points"', 'class="maps"', 'class="guide-list"', "作る人・オーナー向け</h2>"]
    at = [main.index(m) for m in marks]
    assert at == sorted(at)
    points = main[at[2] : main.index("</ul>", at[2])]
    assert 1 <= points.count("<li>") <= 3


def test_頁へのリンクは_図の外では_1_回だけ(main):
    """図の下に、同じ一覧を小見出しごとに繰り返さない。"""
    outside = re.sub(r"(?s)<svg.*?</svg>", "", main)
    rows = outside[outside.index('class="guide-list"') :]
    for stem in build_docs.ORDER:
        assert rows.count(f'href="./{stem}.html"') == 1, stem


@pytest.mark.parametrize("name", FIGS)
def test_図の箱は_ある頁へのリンクで_名前が左のメニューと同じ(name):
    for a in links(name):
        stem = a.get("href").removeprefix("./").removesuffix(".html")
        assert (build_docs.DOCS / f"{stem}.md").exists(), stem
        label = a.get("aria-label")
        shown = "".join(el.text or "" for el in a.iter() if el.tag.endswith("}text") and "b" in (el.get("class") or "").split())
        assert shown == NAMES[stem] and label.split("。")[0] == NAMES[stem]
        assert "。" in label, f"{label}: 読み上げで、どんなときに読む頁かが分からない"


def test_横長の図と縦の図は_同じ頁を選べる():
    wide, narrow = ({a.get("href") for a in links(n)} for n in FIGS)
    assert wide == narrow
    first = {f"./{stem}.html" for stem, _, _ in (*build_docs.START, *build_docs.TEAMS)}
    assert first <= wide


def test_縦の図の箱は_指で押せる大きさ():
    """縦の図は幅 350 で、幅 390 の画面にほぼ等倍で出る。押す所は 44 以上（WCAG 2.2 の 2.5.5）。"""
    for a in links(FIGS[1]):
        rect = next(el for el in a.iter() if el.tag.endswith("}rect"))
        assert float(rect.get("height")) >= 44 and float(rect.get("width")) >= 44, a.get("aria-label")


def test_図を頁に埋めても_色と矢印の名前がほかへ漏れない(main):
    figs = re.findall(r"(?s)<svg.*?</svg>", main)
    assert len(figs) == len(FIGS)
    ids = re.findall(r'\bid="([^"]+)"', "".join(figs))
    assert len(ids) == len(set(ids))
    for fig in figs:
        css = re.search(r"(?s)<style>(.*?)</style>", fig).group(1)
        for selectors in re.findall(r"([^{}]+)\{", css):
            for s in selectors.split(","):
                assert s.strip().startswith(("@media", ".map")), s
        for ref in re.findall(r"url\(#([^)]+)\)", fig):
            assert f'id="{ref}"' in fig


@pytest.mark.parametrize("stem", build_docs.ORDER)
def test_頁の一言は_分かることを書き_作りかけの状態や番号を書かない(stem):
    """状態は、その頁の「決まっていないこと」が持つ。入口に写すと、直したときに古いまま残る。"""
    assert not re.search(r"未実装|まだ無い|（\d+）|\d+\.\d+\.\d+", NOTES[stem]), NOTES[stem]
