"""線どうしの重なりの検査（render_slides.line_overlaps）: クラウドの構成図と業務フローで、重なり方ごとに何を止めるか。"""
import pytest
import render_slides as rs
import visual_check as V
from pptx import Presentation
from pptx.util import Inches, Pt

CLOUD, FLOW = "構成:CP-09", "手順:S9"
NEAR = 1 + 1 / 72   # 1pt だけ離れた y（インチ）

# 重なり方 → 線（名前, 通る点。単位はインチ）
SEPARATE = [("線:A→B", [(1, 1), (4, 1)]), ("線:C→D", [(2, NEAR), (5, NEAR)])]                      # 出る所も入る所も違う
TRUNK = [("線:A→B", [(1, 1), (3, 1), (3, 2)]), ("線:A→C", [(1, 1), (4, 1), (4, 3)])]               # 枝分かれの幹
MERGE = [("線:A→C", [(1, 1), (3, 1), (3, 2), (5, 2)]), ("線:B→C", [(1, 3), (3, 3), (3, 2), (5, 2)])]   # 合流
AGAIN_FROM = [("線:A→B", [(1, 1), (3, 1), (3, 2), (5, 2), (5, 3)]),                                 # 分かれた後にまた重なる
              ("線:A→C", [(1, 1), (2, 1), (2, 2), (6, 2), (6, 4)])]
AGAIN_TO = [("線:A→C", [(1, 1), (4, 1), (4, 3), (6, 3)]),                                           # 合流の前に一度重なって離れる
            ("線:B→C", [(1, 2), (2, 2), (2, 1), (3, 1), (3, 3), (6, 3)])]


def deck(box: str, lines):
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.shapes.add_shape(1, Inches(7), Inches(5), Inches(1), Inches(0.5)).name = box
    for name, pts in lines:
        n = len(pts) - 1
        for i in range(n):
            (x1, y1), (x2, y2) = pts[i], pts[i + 1]
            rs._seg(s, (Inches(x1), Inches(y1)), (Inches(x2), Inches(y2)), name=name + (f"（{i + 1}/{n}）" if n > 1 else ""))
    return prs, s


@pytest.mark.parametrize("lines", [SEPARATE, TRUNK, MERGE, AGAIN_FROM, AGAIN_TO], ids=["別", "幹", "合流", "再び_出", "再び_入"])
def test_構成図はどの重なり方も致命(lines):
    got = rs.line_overlaps(deck(CLOUD, lines)[1])
    assert [(x["kind"], x["fatal"]) for x in got] == [("線どうしが重なって走る", True)]


@pytest.mark.parametrize("lines", [TRUNK, MERGE], ids=["幹", "合流"])
def test_業務フローの枝分かれの幹と合流は通す(lines):
    assert rs.line_overlaps(deck(FLOW, lines)[1]) == []


@pytest.mark.parametrize("lines", [AGAIN_FROM, AGAIN_TO], ids=["出る所が同じ", "入る所が同じ"])
def test_業務フローの分かれた後の重なりは警告(lines):
    got = rs.line_overlaps(deck(FLOW, lines)[1])
    assert len(got) == 1 and not got[0]["fatal"] and got[0]["kind"].endswith("（警告）")


def test_業務フローの別々の線の重なりは致命で_設定で警告にできる():
    s = deck(FLOW, SEPARATE)[1]
    assert [(x["kind"], x["fatal"]) for x in rs.line_overlaps(s)] == [("線どうしが重なって走る", True)]
    assert [(x["kind"], x["fatal"]) for x in rs.line_overlaps(s, flow_fatal=False)] == [("線どうしが重なって走る（警告）", False)]


def test_ひとつの線と同じ向きに続く線分は分けて描いても幹に数える():
    lines = [("線:A→B", [(1, 1), (2, 1), (3, 1), (3, 2)]), ("線:A→C", [(1, 1), (4, 1), (4, 3)])]
    assert rs.line_overlaps(deck(FLOW, lines)[1]) == []


@pytest.mark.parametrize("setting, level", [(None, "fatal"), ("warn", "warn"), ("error", "fatal")])
def test_project_yaml_の設定が_検査の重さに届く(tmp_path, setting, level):
    if setting:
        (tmp_path / "project.yaml").write_text(f"checks:\n  flow_line_overlap: {setting}\n", encoding="utf-8")
    p = tmp_path / "a.pptx"
    deck(FLOW, SEPARATE)[0].save(p)
    fatal = rs.flow_overlap_fatal(tmp_path)
    assert fatal == (level == "fatal")
    hard = [x for x in rs.check_pptx(p, toc=False, flow_fatal=fatal) if "重なって走る" in x["kind"]]
    soft = [x for x in rs.pptx_warnings(p, fatal) if "重なって走る" in x["kind"]]
    assert (len(hard), len(soft)) == ((1, 0) if fatal else (0, 1))
    rep = V.Rep(p, tmp_path)
    V.check_pptx(p, rep)
    assert [i["level"] for i in rep.issues if i["code"] == "P5" and "重なって走る" in i["msg"]] == [level]
