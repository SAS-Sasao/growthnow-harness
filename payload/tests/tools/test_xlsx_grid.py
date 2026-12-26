"""Excel の表は、見出しも本体も、どのセルも四方に細い線を持つ（2026-12-26）。

線は共通の様式（doc_style.excel_grid）の 1 か所で決める。確かめは doc_layout.grid_gaps（visual_check の E8 も同じ物を使う）で、
対象の外（線表・公的な様式）は doc_layout.GRID_OUTSIDE に理由つきで持つ。文書一式の確かめは test_xlsx_heads.py の同じ出力で行う。
"""
import pathlib
import re
import warnings

import doc_layout as DL
import doc_style as ST
import pytest
import visual_check as V
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Border, Side

ROOT = pathlib.Path(__file__).resolve().parents[2]
EDGES = ("left", "right", "top", "bottom")


def book_gaps(path: pathlib.Path) -> dict[str, list]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = load_workbook(path)
    return {ws.title: g[:5] for ws in wb.worksheets if ws.sheet_state == "visible" and (g := DL.grid_gaps(ws, path.name))}


def _table(rows=(("項目", "内容", "数"), ("a", "b", 1), ("c", None, 2)), **kw):
    ws = Workbook().active
    for i, row in enumerate(rows, 3):
        for j, v in enumerate(row, 2):
            ws.cell(row=i, column=j, value=v)
    ST.excel_table(ws, 3, 2, 2 + len(rows), 1 + len(rows[0]), **kw)
    return ws


@pytest.mark.parametrize("label", [False, True])
def test_表の見出しと本体と空の欄は_四方に同じ細い線を持つ(label):
    ws = _table(label_col=label)
    sides = {(s.style, s.color.rgb[-6:]) for row in ws["B3:D5"] for c in row for e in EDGES if (s := getattr(c.border, e))}
    assert sides == {("thin", ST.color("rule"))}
    assert all(getattr(c.border, e).style for row in ws["B3:D5"] for c in row for e in EDGES)
    assert DL.grid_gaps(ws) == []


def test_結合したセルの端も線が欠けない(tmp_path):
    ws = _table()
    ws.merge_cells("B4:C5")
    ws.merge_cells("B3:D3")
    ws.parent.save(tmp_path / "a.xlsx")   # 保存して開き直しても残る
    ws = load_workbook(tmp_path / "a.xlsx").active
    assert DL.grid_gaps(ws) == []
    assert ws["C5"].border.right.style == ws["C5"].border.bottom.style == ws["D3"].border.right.style == "thin"


def test_線の欠けた所を_セルと辺で言う():
    side = Side(style="thin")
    ws = _table()
    ws["C4"].border = Border(top=side, bottom=side)   # 左右は隣のセルの線がある
    assert DL.grid_gaps(ws) == []
    ws["B4"].border = Border(top=side, bottom=side)
    assert [x[0] for x in DL.grid_gaps(ws)] == ["B4", "C4"]   # B4 は左と右、C4 は左が欠ける
    # 項目名の右の値に線が無い表・見出しの下の値に線が無い表・線の無い表
    ws = Workbook().active
    ws["A1"], ws["B1"] = "項目", "値"
    ST.excel_header(ws["A1"])
    assert [x[0] for x in DL.grid_gaps(ws)] == ["B1"]
    ws = Workbook().active
    ws["A1"], ws["A2"] = "見出し", "値"
    ST.excel_header(ws["A1"])
    assert [x[0] for x in DL.grid_gaps(ws)] == ["A2"]
    ws = Workbook().active
    for r in (("a", "b"), ("c", "d")):
        ws.append(r)
    assert [x[0] for x in DL.grid_gaps(ws)] == ["A1"]


def test_題と説明の文には線を引かず_数えない():
    ws = _table()
    ws["B1"], ws["B2"], ws["B7"] = "題", "説明の文", "注記"
    ST.excel_title(ws["B1"])
    ST.excel_note(ws["B7"])
    assert DL.grid_gaps(ws) == [] and not any(getattr(ws[x].border, e) and getattr(ws[x].border, e).style for x in ("B1", "B7") for e in EDGES)


def test_対象の外は理由つきで_1_か所に持ち_左の表は対象に残す(tmp_path):
    import wbs_sheet as W
    import yaml
    assert DL.GRID_OUTSIDE and all(len(x["why"]) >= 10 for x in DL.GRID_OUTSIDE)
    plan = yaml.safe_load((ROOT / "templates/sheets/sample-wbs.yaml").read_text(encoding="utf-8"))
    assert W.build(plan, tmp_path / "WBS.xlsx", "2026-12-20") == []
    assert book_gaps(tmp_path / "WBS.xlsx") == {}
    wb = load_workbook(tmp_path / "WBS.xlsx")
    ws = wb.worksheets[0]
    assert ws.cell(row=W.HEAD, column=W.C["L1"]).value == "L1"
    ws.cell(row=W.FIRST, column=2).border = Border()   # 左の表の線を消すと落ちる
    ws.cell(row=W.FIRST, column=1).border = Border()
    assert DL.grid_gaps(ws, "WBS.xlsx")


def test_移行手順書の線表の左の表にも線がある(tmp_path):
    import test_runbook_sheet as T
    T.build(tmp_path, T.make(tmp_path))
    assert book_gaps(tmp_path / "p06.xlsx") == {}


def test_レビュー指摘表と集計の全部のシートに_四方の線がある(tmp_path):
    from test_review_summary import DOCS, SM, _case
    f = _case(tmp_path)
    data = SM.collect(f, DOCS)
    books = [*sorted(f.glob("*.xlsx")), SM.build(data, tmp_path / "s.xlsx"), SM.build_internal(data, tmp_path / SM.INTERNAL_FILE)]
    assert len(books) >= 4 and {p.name: g for p in books if (g := book_gaps(p))} == {}


def test_空の雛形の全冊に_四方の線がある():
    base = ROOT.parent / "docs/templates/blank"
    if not base.exists():
        pytest.skip("雛形の公開の頁は汎用版のリポジトリにだけある")
    books = sorted(base.rglob("*.xlsx"))
    assert len(books) >= 40
    assert {p.name: g for p in books if (g := book_gaps(p))} == {}


def test_見た目の検査_E8_も同じ確かめをする(tmp_path):
    ws = _table()
    ws.parent.save(tmp_path / "ok.xlsx")
    ws["D4"].border = Border()
    ws["D5"].border = Border()
    ws.parent.save(tmp_path / "ng.xlsx")

    def codes(name):
        r = V.Rep(tmp_path / name, tmp_path)
        V.check_xlsx(tmp_path / name, r)
        return [(i["level"], i["code"]) for i in r.issues if i["code"] == "E8"]
    assert codes("ok.xlsx") == [] and codes("ng.xlsx") == [("warn", "E8")]


def test_表の線の指定を_個別の道具に散らさない():
    """Excel の細い線の四方の枠は doc_style.excel_grid だけが作る。ほかの Border は、下の用途（理由つき）だけ。"""
    allowed = {
        "doc_style.py": "共通の様式（excel_grid と未決の枠）",
        "flow_sheet.py": "未決の手順の破線の枠と、業務の境目の太い線",
        "runbook_sheet.py": "線表の升（時刻の縦の線）",
        "wbs_sheet.py": "線表の凡例の札の白い枠",
        "convert_xls.py": "公的な様式（xls）の写し。様式の線をそのまま移す",
    }
    use = {p.name for p in (ROOT / "tools").glob("*.py") if re.search(r"openpyxl", t := p.read_text(encoding="utf-8")) and re.search(r"\bBorder\(", t)}
    assert use == set(allowed)
