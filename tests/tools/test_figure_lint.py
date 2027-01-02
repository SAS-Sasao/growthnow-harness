"""図の部品の検査（tools/figure_lint.py）。崩れを 1 つずつ作り、指摘が出ることと、正しい図では出ないことを確かめる。"""
import figure_lint as FL


def box(i, x, y, w=60.0, h=30.0, shape="work"):
    return {"id": i, "shape": shape, "x": x, "y": y, "w": w, "h": h}


def line(a, b, pts, kind="work", **k):
    return {"from": a, "to": b, "pts": pts, "kind": kind, **k}


A, B = box("a", 0, 0), box("b", 0, 100)
DOWN = line("a", "b", [(30, 30), (30, 100)])


def test_正しい図は指摘が無い():
    assert FL.lint([A, B], [DOWN], legend={"work", "flow"}, entries={"a"}) == []


def test_入る線の無い箱を指摘し_始まりの箱は指摘しない():
    got = FL.check_incoming([A, B, box("c", 100, 0)], [DOWN], {"a"})
    assert len(got) == 1 and "「c」" in got[0]


def test_凡例に無い形と線の種類を指摘する():
    got = FL.check_legend([A, box("d", 100, 0, shape="decision")], [line("a", "d", [(60, 15), (100, 15)], kind="info")], {"work", "flow"})
    assert got == ["形「decision」が凡例に無い", "形「info」が凡例に無い"]


def test_形の重なりを指摘する():
    got = FL.check_overlap([A, box("e", 30, 10)])
    assert len(got) == 1 and "重なる" in got[0]
    assert FL.check_overlap([A, box("e", 60, 0)]) == []   # 辺が接するだけは良い


def test_形の中を通る線を指摘する():
    got = FL.check_through([A, B, box("f", 0, 50)], [DOWN])
    assert got and "「f」" in got[0]


def _fork():
    """分かれ目 (30, 40) から下と右へ。"""
    return [line("d", "x", [(30, 20), (30, 200)]), line("d", "y", [(30, 20), (30, 40), (150, 40), (150, 200)])]


def _label(x, y, to="x"):
    return {"x": x, "y": y, "w": 20.0, "h": 10.0, "text": "はい", "from": "d", "to": to}


def test_札はほかの線より自分の線の近くに置く():
    assert FL.check_labels(_fork(), [_label(5, 60)]) == []
    assert "ほかの線" in FL.check_labels(_fork(), [_label(5, 26)])[0]   # 2 本が同じ道を走る所に置いた札
    assert "離れている" in FL.check_labels(_fork(), [_label(90, 45)])[0]
    assert "線が無い" in FL.check_labels(_fork(), [_label(5, 60, to="z")])[0]


def test_札は線の始点の側に置く():
    assert "始点の側" in FL.check_labels(_fork(), [_label(5, 170)])[0]


def test_札は図の枠の中に置く():
    assert "枠の外" in FL.check_labels(_fork(), [_label(-8, 26)], right=300)[0]


SVG = ('<figure><svg viewBox="0 0 400 300"><defs><marker id="a"><path d="M0,0 L5,5"/></marker></defs>{}</svg></figure>')
RECT = '<rect x="{}" y="{}" width="{}" height="{}" stroke="#000" fill="none"/>'
ARROW = '<path d="{}" stroke="#000" fill="none" marker-end="url(#a)"/>'


def test_SVGの図_半端に重なる箱と箱を通る矢印を指摘する():
    over = SVG.format(RECT.format(0, 0, 100, 40) + RECT.format(50, 20, 100, 40))
    assert "重なる" in FL.lint_svg(over)[0]
    through = SVG.format(RECT.format(0, 0, 60, 30) + RECT.format(0, 60, 60, 30) + RECT.format(0, 120, 60, 30) + ARROW.format("M30,30 L30,120"))
    assert "中を通る" in FL.lint_svg(through)[0]


def test_SVGの図_入れ子と枠の中の矢印と縁に届く矢印は良い():
    ok = SVG.format(RECT.format(0, 0, 300, 200) + RECT.format(10, 10, 60, 30) + RECT.format(10, 100, 60, 30) + ARROW.format("M40,40 L40,100"))
    assert FL.lint_svg(ok) == []
    band = SVG.format(RECT.format(0, 0, 300, 40) + ARROW.format("M100,20 L130,20"))
    assert FL.lint_svg(band) == []


def test_札がひし形や箱に重なると指摘する():
    shapes = [{"id": "d", "shape": "decision", "x": 0, "y": 0, "w": 100, "h": 100}]
    lb = {"x": 40, "y": 40, "w": 30, "h": 14, "text": "あり", "from": "d", "to": "b"}
    assert FL.check_label_clear(shapes, [lb]) == ["札「あり」が形「d」に重なる"]
    assert FL.check_label_clear(shapes, [{**lb, "x": 80, "y": 0}]) == []   # ひし形の外の角は空いている
