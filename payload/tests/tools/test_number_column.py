"""Excel の表の番号の列（No.）の幅は、入る番号の桁で決める（backlog 638）。

1〜2 桁は今の幅のまま。3 桁以上は 1 行に入る幅にする。印刷の幅の合計は変えず、いちばん広いほかの列から引く。
3 桁の幅は 7、4 桁は 8、5 桁は 9: 横 1 頁に縮めて刷る表では字が幅を多く食い、本物の Excel で 3 桁は幅 5 で 1 字ずつ、4 桁は幅 7 でも 2 行に
折れた（2027-01-01 に実測）。
"""
import pytest
from openpyxl import Workbook
from openpyxl.utils import get_column_letter

import design_books as DB
import doc_layout as DL
import req_sheet as RS

COLS = [("No.", 5, "short"), ("ケース", 28, "text"), ("入力", 40, "text"), ("ID", 9, "id")]


def _rows(last):
    return [["1", "締め日に締める", "受注 1 件", "UT-001"], [last, "返品を登録する", "返品 1 件", "UT-002"]]


def _book():
    return DB.Book("題", [("案件", "試し")], [("この文書", "試し")], "位置づけ")


def _widths(ws, n):
    return [ws.column_dimensions[get_column_letter(j)].width for j in range(1, n + 1)]


def _lines(ws, column, text):
    """その列で text を持つ升が、何行に折り返すか（作る側と検査が使う見積もり）。"""
    cell = next(c for c in ws[get_column_letter(column)] if str(c.value) == text)
    return DL.text_lines(text, DL.text_width_pt(ws, ws.column_dimensions[cell.column_letter].width, cell.alignment.indent or 0), cell.font.sz)


def _table(last):
    bk = _book()
    bk.table("テストケース", "ケースを示す。", COLS, _rows(last))
    return bk.wb.worksheets[-1]


@pytest.mark.parametrize("last", ["9", "99"])
def test_2桁までの番号の列は_今の幅のまま(last):
    assert _widths(_table(last), 4) == [5, 28, 40, 9]


@pytest.mark.parametrize("last,width", [("100", 7), ("999", 7), ("1000", 8), ("1701", 8), ("9999", 8), ("10000", 9), ("12345", 9)])
def test_3桁以上の番号は_1行に入る幅にし_合計は変えず_いちばん広い列から引く(last, width):
    ws = _table(last)
    no, case, given, rid = _widths(ws, 4)
    assert _lines(ws, 1, last) == 1
    assert no == width
    assert (case, rid) == (28, 9) and no + given == 45      # 増えた分は、いちばん広い「入力」の列から引く


def test_縦に積んだ表の番号の列も_下の表の桁まで見る():
    bk = _book()
    bk.stacked("画面の型", "型を示す。", [("上", COLS, _rows("2")), ("下", COLS, _rows("12345"))])
    ws = bk.wb.worksheets[-1]
    assert _lines(ws, 1, "12345") == 1 and sum(_widths(ws, 4)) == 82


def test_観点の表の番号の列も_同じ決め方にする():
    wb = Workbook()
    import doc_style as ST
    ST.excel_workbook(wb)
    cols = [("No", 5, "text"), ("要件", 34, "text"), ("確かめる観点", 44, "text"), ("要件の ID", 12, "id")]
    RS._sheet(wb.active, cols, [["1", "締める", "締まる", "BR-001"], ["12345", "返す", "返る", "BR-002"]], note="注", wb=wb)
    assert _lines(wb.active, 1, "12345") == 1 and sum(_widths(wb.active, 4)) == 95


def test_図と対の表の番号の列も_同じ決め方にする():
    import er_diagram as ER
    import er_sheets as ES
    from test_er_diagram import ent, fk, model
    m = model([ent(1, fk(2), name="受注"), ent(2, name="取引先")])
    cols, rows, note = ES.relation_rows(m)
    bk = _book()
    rows = rows + [["12345"] + rows[0][1:]]
    ES._sheet(bk, "関連の一覧", "関連を示す。", ER.area_pages(m, "DA-01", physical=False), cols, rows, note, "")
    ws = bk.wb.worksheets[-1]
    assert _lines(ws, 1, "12345") == 1 and sum(_widths(ws, len(cols))) == sum(w for _, w, _ in cols)


def _wide(total, last, *, table=None):
    """全幅が total になる表（いちばん広い列で調える）。"""
    cols = [("No.", 5, "short"), ("ケース", 28, "text"), ("入力", total - 5 - 28 - 9, "text"), ("ID", 9, "id")]
    return cols, _rows(last)


@pytest.mark.parametrize("total,last,width", [(172, "13", 6), (187, "99", 6), (218, "41", 6), (187, "9", 5), (165, "13", 5), (168, "99", 5)])
def test_2桁の番号の列は_大きく縮めて刷る表だけ広げる(total, last, width):
    cols, rows = _wide(total, last)
    bk = _book()
    bk.table("テストケース", "ケースを示す。", cols, rows)
    got = _widths(bk.wb.worksheets[-1], 4)
    assert got[0] == width and sum(got) == total


def test_A3_で刷る表の2桁の番号の列は_縮め方が小さいので_そのまま():
    import doc_style as ST
    wb = Workbook()
    ST.excel_workbook(wb)
    cols = [("No", 5, "text"), ("要件", 100, "text"), ("確かめる観点", 104, "text"), ("要件の ID", 12, "id")]      # 全幅 221。A3 の横
    RS._sheet(wb.active, cols, [["1", "締める", "締まる", "BR-001"], ["35", "返す", "返る", "BR-002"]], note="注", wb=wb)
    assert _widths(wb.active, 4) == [5, 100, 104, 12]
