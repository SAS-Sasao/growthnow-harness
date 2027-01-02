"""手引きの図（docs/img/*.svg）の試験。図は bin/guide_figs.py が描く。

- 台本を直して図を作り直し忘れる・図だけを手で直す、を止める（backlog 406）
- ノートパソコンの 1 画面に入る大きさを守る。字・箱・線・アイコンの重なりを 0 にする
- 図に書いた入口・担当・道具が、配る物から消えたか名前が変わったら落ちる
"""
from __future__ import annotations

import pathlib
import re

import pytest

import guide_figs as G

ROOT = pathlib.Path(__file__).resolve().parents[2]
NAMES = [
    "build-loop-use",
    "guide-cloud-day",
    "guide-cloud-day-narrow",
    "guide-cloud-map",
    "guide-cloud-map-narrow",
    "guide-entry",
    "guide-entry-narrow",
    "harness-overview",
    "harness-scenes",
    "team-build",
    "team-design",
    "team-infra",
    "team-lead",
    "team-migration",
    "team-pj",
    "team-req",
]


@pytest.fixture(scope="module")
def figs() -> dict[str, str]:
    return G.build()


def test_図の一覧は_docs_img_の_svg_と同じ(figs):
    assert sorted(figs) == NAMES == sorted(p.stem for p in (ROOT / "docs/img").glob("*.svg"))


@pytest.mark.parametrize("name", NAMES)
def test_台本の出力と_docs_img_の図が同じ(figs, name):
    assert figs[name] == (ROOT / "docs/img" / f"{name}.svg").read_text(encoding="utf-8"), "uv run python bin/guide_figs.py で作り直す"


@pytest.mark.parametrize("name", NAMES)
def test_図は_1_画面に入る大きさで_重なりが無い(figs, name):
    w, h = map(float, re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', figs[name]).groups())
    if name.endswith("-narrow"):
        assert w == 350   # 狭い画面で替わる縦の図。縦に送って読む
    else:
        assert w == 1054 and h <= 560
    assert G.problems(figs[name]) == []


@pytest.mark.parametrize("name", NAMES)
def test_図に書いた入口と担当と道具が_実物にある(figs, name):
    assert G.unknown_names(figs[name]) == []


@pytest.mark.parametrize(("name", "gate"), [
    ("harness-overview", "設計の承認"), ("harness-overview", "受入"), ("harness-overview", "本番の反映"),
    ("team-lead", "設計の承認"), ("team-lead", "受入"), ("team-lead", "本番の反映"),
    ("team-design", "設計を承認する"), ("team-build", "受け入れる"), ("team-infra", "本番を承認する"),
    ("build-loop-use", "これでよいか決める"),
])
def test_人の承認で止まる_3_か所が_図にある(figs, name, gate):
    """HARNESS.md「人のフェーズゲート」の、設計の承認・受入・本番への反映。"""
    assert gate in re.findall(r"<text[^>]*>([^<]*)</text>", figs[name])


def test_重なりの検査は_崩れた図を見つける():
    def found(draw) -> str:
        f = G.Fig(1054, 200, "試し", "試し")
        draw(f)
        return "\n".join(G.problems(f.svg()))

    assert found(lambda f: f.box(10, 10, 200, 60, "検査する", ["道具で見る"], ["Python"])) == ""
    assert "箱からはみ出す" in found(lambda f: f.box(10, 10, 60, 60, "長い名前がはみ出す"))
    assert "字が重なる" in found(lambda f: (f.text(20, 50, "一つ目の文"), f.text(40, 54, "二つ目の文")))
    assert "図の外" in found(lambda f: f.text(1000, 50, "右の端からはみ出す文"))
    assert "箱が重なる" in found(lambda f: (f.box(10, 10, 100, 60, "左"), f.box(90, 10, 100, 60, "右")))
    assert "線が字の上" in found(lambda f: (f.text(20, 50, "線の下の文"), f.line([(0, 46), (200, 46)])))
    assert "線が箱の中" in found(lambda f: (f.box(50, 10, 100, 60, "箱"), f.line([(0, 20), (300, 20)])))
    assert "アイコンと字" in found(lambda f: (f.text(20, 50, "絵の下の文"), f.icon("人", 30, 36)))


def test_名前の検査は_実物に無い名前を見つける():
    f = G.Fig(1054, 200, "試し", "試し")
    f.text(10, 20, "/pm-team・/no-such-team")
    f.text(10, 50, "pm-planner・no-such-agent")
    f.text(10, 80, "kickoff.py・no_such_tool.py")
    assert G.unknown_names(f.svg()) == ["/no-such-team", "no-such-agent", "no_such_tool.py"]


def test_check_は_ずれた図の名前を出して_1_で終わる(tmp_path, capsys):
    assert G.main(["--out", str(tmp_path)]) == 0
    assert G.main(["--check", "--out", str(tmp_path)]) == 0
    (tmp_path / "team-pj.svg").write_text("手で直した図", encoding="utf-8")
    capsys.readouterr()
    assert G.main(["--check", "--out", str(tmp_path)]) == 1
    assert "team-pj" in capsys.readouterr().out
