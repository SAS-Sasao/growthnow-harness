"""Excel の見出しの行と節の題の行の高さ（backlog 398）。

高さを指定しない行は、開いた側が標準の高さ（字の大きさを見ない値）で描く。字が罫線に触れて見え、最初に目につく。
高さは字の大きさと折り返しの行数から決める。Office が無くても、保存した xlsx の行の高さと字の大きさの比で確かめられる。
"""
import pathlib
import warnings

import doc_layout as DL
import doc_style as ST
import pytest
import relayout_case as C
import render
from openpyxl import Workbook, load_workbook

ONE_LINE = 1.9   # 1 行の見出しの行の高さ ÷ 字の大きさの下限（字の 1.3 倍の行に、上下の罫線からの余白を足した値）


def low_rows(path: pathlib.Path) -> list[tuple[str, int, float | None, str]]:
    """見出し（表の見出しの体裁）と題（題の字の大きさで藍の太字）の行のうち、高さの指定が無いか低い行。様式の体裁のシートは対象にしない。"""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = load_workbook(path)
    title, fill, indigo = ST.pt("h3", "word"), ST.color("indigo_light"), ST.color("indigo")
    out = []
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            continue
        for row in ws.iter_rows():
            cs = [c for c in row if c.value not in (None, "")]
            if not cs:
                continue
            is_title = any(c.font.b and c.font.sz == title and str(c.font.color.rgb)[-6:] == indigo for c in cs if c.font.color)
            is_head = all(c.fill.fill_type == "solid" and str(c.fill.fgColor.rgb)[-6:] == fill
                          and all(x is not None and x.style == "medium" for x in (c.border.top, c.border.bottom)) for c in cs)
            if not (is_title or is_head):
                continue
            h, sz = ws.row_dimensions[row[0].row].height, max(c.font.sz for c in cs)
            if h is None or h < sz * ONE_LINE:
                out.append((ws.title, row[0].row, h, str(cs[0].value)[:20]))
    return out


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    root = C.make(tmp_path_factory.mktemp("heads"))
    res = render.render(root, root / "deliverables", slides="plan", office_fit="off")   # スライドは作らない（見るのは Excel だけ）
    assert res["errors"] == [], res["errors"]
    return root / "deliverables"


# ---------------------------------------------------------------- 外の輪
def test_文書一式を作ると_どの_Excel_の見出しの行と題の行も字の大きさに足りる高さを持つ(out):
    books = sorted(out.rglob("*.xlsx"))
    assert len(books) >= 10
    low = {p.relative_to(out).as_posix(): x for p in books if (x := low_rows(p))}
    assert low == {}
