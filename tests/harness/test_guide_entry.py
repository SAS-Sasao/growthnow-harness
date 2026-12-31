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


def test_入口は_何の手引きかの_1_文のすぐ後に図が来る(main):
    """読む頁を選ぶ所なので、開いた 1 画面目に図を見せる。図の前に置くのは、題・1 文・図の見出しだけ。"""
    marks = ["<h1>", 'class="lead"', 'class="pick"', 'class="maps"', 'class="guide-list"', "作る人・オーナー向け</h2>"]
    at = [main.index(m) for m in marks]
    assert at == sorted(at)
    before = main[: at[3]]
    assert len(re.findall(r"<(?:h[1-6]|p|ul|ol|table)\b", before)) == 4, before   # 題・1 文・図の見出し・押し方の 1 文
    assert "<ul" not in before


def test_実行手順書の場面は_終わりが分かり_場面の表へ戻れる():
    text = (build_docs.DOCS / "runbook.md").read_text(encoding="utf-8")
    body = text[text.index("\n## PM 向け\n") : text.index("\n## 止まった・エラーが出た\n")]
    scenes = re.split(r"\n### ", body)[1:]
    assert len(scenes) == 10
    table = text[text.index("\n## 場面から探す\n") : text.index("\n## 自動でやることと人が確かめること\n")]
    assert table.count("](#s-") == len(scenes) + 1   # 場面ごとに 1 行と、ほかの頁にある手順
    for scene in scenes:
        tail = re.sub(r"\n## .*", "", scene, flags=re.S).rstrip()
        assert tail.endswith('<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>'), scene[:30]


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


def test_手引きで打つ_push_は_送り先を書く():
    """送り先の無い `git push` は、上流の無いブランチで値 128 で止まる。気づかずにマージすると、記録が main に入らない。"""
    bare = [f"{p.name}:{n}" for p in sorted(build_docs.DOCS.glob("*.md"))
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if re.match(r"\s*git push\s*(#.*)?$", line)]
    assert not bare, bare


def test_承認の記録を足す手順は_記録が_PR_に入ったことを人が確かめる():
    text = (build_docs.DOCS / "runbook.md").read_text(encoding="utf-8")
    scene = text.split("\n### 設計を承認して、仕様書を凍結する\n")[1].split("\n### ")[0]
    record, merge = scene.index("--record-gate"), scene.index("**7. PR をマージする**")
    assert "gate-log.yaml" in scene[merge:].split("```")[0]            # マージの手順の中で見る
    check = scene.split('<div class="check" markdown="1">')[1].split("</div>")[0]
    assert "承認の記録" in check and "gate-log.yaml" in check and record < merge


def test_凍結は_検査の合格でなく_人の承認を受けてから動かす():
    text = (build_docs.DOCS / "runbook.md").read_text(encoding="utf-8")
    scene = text.split("\n### 設計を承認して、仕様書を凍結する\n")[1].split("\n### ")[0]
    assert "PM と業務の担当が承認したら" in scene.split("**8. 仕様書を凍結する**")[1].split("gh workflow run spec-release")[0]


def test_本番の承認を書く所には_承認する人の設定が条件だと書く():
    """environment `production` に承認する人の設定が無いと、承認を待たずに反映される。先頭の要点と、本番へ出す場面の両方で言う。"""
    text = (build_docs.DOCS / "runbook.md").read_text(encoding="utf-8")
    point = next(x for x in text.splitlines() if x.startswith("- **人の承認を待つ所は 3 つ**"))
    deploy = text.split("**4. 動く環境へ出すときは、デプロイを起動する**")[1].split("\n### ")[0]
    for part in (point, deploy):
        assert "承認する人" in part and "設定が無いと" in part and "./guide-start.md#s-GitHub-の-secret-と変数" in part
