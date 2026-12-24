"""Excel の図（画像・グラフ・図形）が、表や他の図にかぶらないこと（オーナー指摘 2026-12-24「キャプチャが表とかにかぶってしまっている」）。

図の下の行の高さを指定していないと、表示する側が標準の字体から高さを決める。見込み（20 px）より低い行になると、
セルに置いた図（大きさは固定）が次の表にかぶる。生成器は図がかかる行の高さを指定し、tools/xlsx_figures.py がかぶりを数える。
"""
import io
import pathlib
import warnings
import zipfile

import pytest
import yaml

pytest.importorskip("openpyxl")
pytest.importorskip("PIL")

import data_model as DM
import design_books as DB
import doc_map
import render
import system_flow as SF
import visual_check as V
import xlsx_figures as XF
from openpyxl import Workbook, load_workbook
from openpyxl.drawing.image import Image as XLImage
from test_data_model import _data

CATALOG = pathlib.Path(__file__).resolve().parents[2] / "docs/documents.yaml"


def png(w: int, h: int) -> bytes:
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (w, h), (200, 200, 200)).save(b, "PNG")
    return b.getvalue()


def unheld(path) -> list[tuple[str, int]]:
    """画像・グラフがかかるのに、高さを指定していない行。"""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = load_workbook(path)
    out = []
    for name, items in XF.anchors(path).items():
        ws = wb[name]
        for f in XF.figures(ws, items):
            if f.kind in ("pic", "graphicFrame"):
                out += [(name, r) for r in range(f.rows[0], f.rows[1] + 1)
                        if ws.row_dimensions.get(r) is None or ws.row_dimensions[r].height is None]
    return out


def _book(path, row_height=None, text_row=26):
    """A4 に高さ 400 px（300pt）の画像、text_row 行目に表の見出し。"""
    wb = Workbook()
    ws = wb.active
    ws.title = "図"
    ws.add_image(XLImage(io.BytesIO(png(200, 400))), "A4")
    ws[f"A{text_row}"] = "表 1 の見出し"
    if row_height:
        for r in range(4, text_row):
            ws.row_dimensions[r].height = row_height
    wb.save(path)


def test_高さを指定していない行に置いた画像は次の表にかぶると数え_指定すれば数えない(tmp_path):
    _book(tmp_path / "a.xlsx")
    found = XF.overlaps(tmp_path / "a.xlsx")
    assert [(o.sheet, o.what) for o in found] == [("図", "A26")]
    assert found[0].figure.anchor == "oneCellAnchor"
    _book(tmp_path / "b.xlsx", row_height=15)
    assert XF.overlaps(tmp_path / "b.xlsx") == []


def test_画面では足りても印刷で隠れる高さは数える(tmp_path):
    """本物の Excel の PDF では図が行より約 8% 大きく刷られる。画面の高さちょうど（300pt＝20 行）では足りない。"""
    _book(tmp_path / "p.xlsx", row_height=15, text_row=24)
    assert [o.what for o in XF.overlaps(tmp_path / "p.xlsx")] == ["A24"]


def test_絶対位置の図形がセルにかぶれば数える_openpyxl_が読まない図形も見る(tmp_path):
    p = tmp_path / "s.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "流れ"
    ws["A3"] = "表の行"
    wb.save(p)
    d = SF.Drawing("1B2733", "234E70", "E4EBF1", "B9C4CE", "BIZ UDPゴシック")
    d.shape(0, 0, 100, 100, text=["箱"])
    SF.add_drawings(p, {"流れ": d})
    assert [(o.what, o.figure.kind, o.figure.anchor) for o in XF.overlaps(p)] == [("A3", "sp", "absoluteAnchor")]


def test_画像どうしの重なりも数える(tmp_path):
    p = tmp_path / "c.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.add_image(XLImage(io.BytesIO(png(200, 400))), "A1")
    ws.add_image(XLImage(io.BytesIO(png(200, 100))), "A10")
    wb.save(p)
    assert len(XF.overlaps(p)) == 1


def test_項目と内容のシートの下に足した図は_後の表にかぶらない(tmp_path):
    """基本設計書（業務ごと）の「1.機能仕様」: 図 → 表 1。図の下の行の高さを指定していなかった。"""
    bk = DB.Book("基本設計書", [("案件", "試し")], [], "")
    bk.kv("機能仕様", "業務の機能を示す。", [("目的", "受注を登録する")])
    bk.extras([("figure", "図 1　処理の流れ", png(760, 1088), (760, 1088)),
               ("table", "表 1　手順ごとの担当", [(f"F{i}", "営業事務が受注を登録する") for i in range(1, 12)])])
    p = tmp_path / "bp.xlsx"
    bk.finish(p, "2026-12-24", "原本から作った。")
    assert XF.overlaps(p) == []
    assert unheld(p) == []


def test_画面の見本の画像は_かかる行の高さを指定して置く(tmp_path):
    (tmp_path / "shot.png").write_bytes(png(900, 600))
    bk = DB.Book("画面詳細設計書", [("案件", "試し")], [], "")
    bk.table("レイアウト", "区画を示す。", [("区画", 20, "text"), ("項目", 60, "text")], [["見出し", "題"], ["本文", "項目"]])
    DB._add_image(bk.wb[bk.toc[-1][1]], tmp_path / "shot.png", 10)
    p = tmp_path / "sc.xlsx"
    bk.finish(p, "2026-12-24", "原本から作った。")
    assert XF.overlaps(p) == []
    assert unheld(p) == []


def test_データモデルの図の下の注記は画像にかぶらない(tmp_path, monkeypatch):
    monkeypatch.setattr(DM, "png", lambda lay, *a, **k: png(*DM.png_size(lay)))   # 字体の無い CI でも画像を貼る
    cat = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    d = next(x for x in cat["documents"] if x["id"] == DM.DOC_ID)
    p = tmp_path / "r04.xlsx"
    DM.build_xlsx(_data(), d, p, "r04.xlsx", "2026-12-24", "v1", doc_map.model(cat), "試し")
    assert XF.anchors(p)   # 画像を貼っている
    assert XF.overlaps(p) == []
    assert unheld(p) == []


def test_成果物一覧の関連図はかかる行の高さを指定する(tmp_path, monkeypatch):
    cat = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    monkeypatch.setattr(render, "MAP", doc_map.model(cat))
    monkeypatch.setattr(doc_map, "png", lambda *a, **k: png(1600, 900))
    wb = Workbook()
    render.map_sheet(wb, "2026-12-24")
    p = tmp_path / "x01.xlsx"
    wb.save(p)
    assert XF.anchors(p)
    assert XF.overlaps(p) == []
    assert unheld(p) == []


def test_visual_check_は図が表にかぶるブックを致命の_E7_にする(tmp_path):
    bad, good = tmp_path / "bad.xlsx", tmp_path / "good.xlsx"
    _book(bad)
    _book(good, row_height=15)
    rep = V.Rep(bad, tmp_path)
    V.check_xlsx(bad, rep)
    hit = [i for i in rep.issues if i["code"] == "E7"]
    assert [i["level"] for i in hit] == ["fatal"] and "A26" in hit[0]["msg"]
    rep = V.Rep(good, tmp_path)
    V.check_xlsx(good, rep)
    assert not [i for i in rep.issues if i["code"] == "E7"]


def test_撮影のためにシートを分けても図形は残る(tmp_path):
    """openpyxl で読んで保存し直すと図形（システム化業務フロー）が消え、撮った画像に図が 1 つも写らなかった。"""
    p = tmp_path / "f.xlsx"
    wb = Workbook()
    wb.active.title = "表"
    wb.active["A1"] = "表"
    wb.create_sheet("流れ")["A20"] = "図の下の表"
    wb.save(p)
    d = SF.Drawing("1B2733", "234E70", "E4EBF1", "B9C4CE", "BIZ UDPゴシック")
    d.shape(0, 0, 100, 40, text=["箱"])
    SF.add_drawings(p, {"流れ": d})
    out = tmp_path / "s"
    out.mkdir()
    copies = {name: path for name, path, _ in V.sheet_copies(p, out)}
    assert list(copies) == ["表", "流れ"]
    for name, path in copies.items():
        with zipfile.ZipFile(path) as z:
            assert any(n.startswith("xl/drawings/drawing") and b":sp " in z.read(n) for n in z.namelist()), name
        got = load_workbook(path)
        assert [w.title for w in got.worksheets if w.sheet_state == "visible"] == [name]
        assert got.active.title == name


def test_図と別の表を下に足すシートは_先頭の表の見出しを各頁に繰り返さない(tmp_path):
    """印刷タイトルはシートに 1 つだけ。「項目／内容」が図の頁と「ID・名前／内容」の表の頁の上にも刷られ、見出しが二重になった（本物の Excel の PDF）。"""
    bk = DB.Book("基本設計書", [("案件", "試し")], [], "")
    bk.kv("機能仕様", "業務の機能を示す。", [("目的", "受注を登録する")], repeat_head=False)
    bk.kv("概要", "図を足さないシート。", [("目的", "受注を登録する")])
    p = tmp_path / "t.xlsx"
    bk.finish(p, "2026-12-24", "原本から作った。")
    wb = load_workbook(p)
    own = {n.split(".", 1)[-1]: wb[n] for n in wb.sheetnames}
    assert not own["機能仕様"].print_title_rows
    assert own["概要"].print_title_rows
