"""Excel の見出しの行と節の題の行の高さ（backlog 398）。

高さを指定しない行は、開いた側が標準の高さ（字の大きさを見ない値）で描く。字が罫線に触れて見え、最初に目につく。
高さは字の大きさと折り返しの行数から決める。Office が無くても、保存した xlsx の行の高さと字の大きさの比で確かめられる。
"""
import datetime as dt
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
    """見出し（網と四方の線のセルが、行の全部か 2 つ以上隣り合う）と題（題の字の大きさで藍の太字）の行のうち、高さの指定が無いか低い行。
    見出しの網は薄い藍・藍・罫の灰の 3 色（レビュー指摘表は側ごとに色を分ける）。様式の体裁の行は対象にしない。"""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = load_workbook(path)
    title, indigo = ST.pt("h3", "word"), ST.color("indigo")
    fills = {ST.color(x) for x in ("indigo_light", "indigo", "rule")}

    def head(c) -> bool:
        return bool(c.font.b) and c.fill.fill_type == "solid" and str(c.fill.fgColor.rgb)[-6:] in fills and all(
            x is not None and x.style for x in (c.border.top, c.border.bottom, c.border.left, c.border.right))
    out = []
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            continue
        right = {(m.min_row, m.min_col): m.max_col for m in ws.merged_cells.ranges}   # 横に結合した見出しの右の端
        for row in ws.iter_rows():
            cs = [c for c in row if c.value not in (None, "")]
            if not cs:
                continue
            is_title = any(c.font.b and c.font.sz == title and str(c.font.color.rgb)[-6:] == indigo for c in cs if c.font.color)
            hs = {c.column for c in cs if head(c)}
            lone = len(hs) == len(cs) == 1 and not any(c.column > max(hs) and c.border.bottom and c.border.bottom.style for c in row)
            is_head = lone or any(right.get((row[0].row, x), x) + 1 in hs for x in hs)   # 1 つだけで右に罫のある欄が続くセルは、項目名（値が空の行）
            if not (is_title or is_head):
                continue
            h = ws.row_dimensions[row[0].row].height
            lines = max((str(c.value).count("\n") + 1 for c in cs if head(c)), default=1)
            need = max(c.font.sz for c in cs) * (ONE_LINE + (lines - 1) * DL.LINE)
            stuck = is_title and any(c.alignment.vertical != "center" for c in cs if c.font.b and c.font.sz == title)   # 下に付いた題は、下の罫に触れる
            if h is None or h < need or stuck:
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


def test_文書一式を作ると_どの_Excel_の表も四方に線を持つ(out):
    """線の無い所は、線表・公的な様式だけ（doc_layout.GRID_OUTSIDE に理由つき）。"""
    from test_xlsx_grid import book_gaps
    assert {p.relative_to(out).as_posix(): g for p in sorted(out.rglob("*.xlsx")) if (g := book_gaps(p))} == {}


def test_自前の_WBS_も_線表の日付が右に並ぶ見出しの行まで_字の大きさと行数に足りる高さを持つ(tmp_path):
    import wbs_sheet as W
    import yaml
    plan = yaml.safe_load((pathlib.Path(__file__).resolve().parents[2] / "templates/sheets/sample-wbs.yaml").read_text(encoding="utf-8"))
    assert W.build(plan, tmp_path / "w.xlsx", "2026-12-20") == []
    assert low_rows(tmp_path / "w.xlsx") == []
    ws = load_workbook(tmp_path / "w.xlsx").worksheets[0]
    assert ws.row_dimensions[W.HEAD].height < 3 * ST.pt("table_head", "excel") * DL.LINE   # 見出しは 2 行。隠した列の幅で数えると 6 行分になる


def narrow_dates(path: pathlib.Path) -> list[tuple[str, str, float, float]]:
    """日付の書式のセルのうち、一番幅を取る日付（2026/12/28）が入らない列。(シート, 列, 今の幅, 要る幅)。

    入らない日付は「#######」になり読めない。値が数か空（後で書く欄）か数式のセルを見る。線表の日の行（書式「d」）は年を持たないので外す。"""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = load_workbook(path)
    out = set()
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            continue
        widths, (anchors, inner) = DL.col_widths(ws), DL.merges(ws)
        for row in ws.iter_rows():
            for c in row:
                if (c.row, c.column) in inner or "yy" not in str(c.number_format).lower() or (
                        isinstance(c.value, str) and not c.value.startswith("=")):
                    continue
                have, need = DL.avail_width(widths, anchors, c.row, c.column), DL.date_width(DL.font_size(c))
                if have < need:
                    out.add((ws.title, c.column_letter, have, need))
    return sorted(out)


def _wbs(path: pathlib.Path) -> pathlib.Path:
    import wbs_sheet as W
    import yaml
    plan = yaml.safe_load((pathlib.Path(__file__).resolve().parents[2] / "templates/sheets/sample-wbs.yaml").read_text(encoding="utf-8"))
    assert W.build(plan, path, "2026-12-20") == []
    return path


def test_全部の_Excel_の日付の列は_一番幅を取る日付が入る幅を持つ(out, tmp_path):
    books = [*sorted(out.rglob("*.xlsx")), _wbs(tmp_path / "DOC-P02_WBS.xlsx")]
    assert {p.name: x for p in books if (x := narrow_dates(p))} == {}


def _phase_sheets(wb) -> list:
    """WBS のフェーズのシート（左の表の見出しを持つシート）。フェーズの名前は案件とフェーズの表で変わるので、名前では選ばない。"""
    import wbs_sheet as W
    return [ws for ws in wb.worksheets if ws.cell(row=W.HEAD, column=W.C["L1"]).value == "L1" and ws.cell(row=W.HEAD, column=W.C["status"]).value]


def _left_width_before(ws) -> float:
    """日付の列を広げる前の決め方で出した、左の表の全体の幅: 字の長さで決まる 3 列は「一番長い値（全角 2・半角 0.9）+ 1.5」、
    ほかは固定（L1〜L5 = 22.5、状況と日付の 4 列 = 各 10、遅延 = 6）。"""
    import wbs_sheet as W
    total = 22.5 + 10 * 5 + 6
    for k, low in (("L6", 15.5), ("by", 6.5), ("person", 6.5)):
        vals = [str(ws.cell(row=r, column=W.C[k]).value or "") for r in range(W.FIRST, ws.max_row + 1)]
        total += min(28, max([low] + [DL.dwidth(v) + 1.5 for v in vals]))
    return round(total, 1)


def test_WBS_の左の表の全体の幅は_日付の列を広げても前より広がらない(tmp_path):
    """日付の列に足す分は、余っている列から回す。左の表が広がると、線表が右へ押される。"""
    import wbs_sheet as W
    sheets = _phase_sheets(load_workbook(_wbs(tmp_path / "w.xlsx")))
    assert len(sheets) >= 5
    wide = {ws.title: (now, was) for ws in sheets
            if (now := round(sum(ws.column_dimensions[W.L(k)].width for k, _, _ in W.COLS), 1)) > (was := _left_width_before(ws))}
    assert wide == {}


def test_WBS_の見出しの上の線は_左の表の全部の列で途切れない(tmp_path):
    """線は見出しのセルの上の罫。すぐ上の行のセルが下の罫（凡例の札の白い枠）を持つと、Excel は太いほうを描いて線が隠れる。"""
    import wbs_sheet as W
    cells = [(ws, j) for ws in _phase_sheets(load_workbook(_wbs(tmp_path / "w.xlsx"))) for j in range(1, len(W.COLS) + 1)]
    assert cells
    for ws, j in cells:
        up, head = ws.cell(row=W.HEAD - 1, column=j).border.bottom, ws.cell(row=W.HEAD, column=j).border.top
        assert head.style == "thin" and (up is None or up.style is None), (ws.title, j, up and up.style)
        # 縦の枠も、見出しの線と同じか太いと、角で線を切る（本物の Excel の画像で見つけた）
        side = ws.cell(row=W.HEAD - 1, column=j).border
        assert {s.style for s in (side.left, side.right) if s is not None} <= {None, "hair", "thin"}, (ws.title, j, side.left, side.right)


def test_WBS_の色の凡例は_全部の札の字が同じ高さに並ぶ(tmp_path):
    """本物の Excel は、結合したセルの字を縮尺によらず 0.48pt 上に置く（2026-12-25 に PDF で測った）。2 割ほどに縮めて刷る WBS では
    字の高さの 4 分の 1 に当たり、結合した札だけ字が上に寄って端が欠ける。凡例は結合せず「選択範囲内で中央」で置く。"""
    import wbs_sheet as W
    names = {t for _, items in W.LEGEND for _, t, _ in items}
    for ws in _phase_sheets(load_workbook(_wbs(tmp_path / "w.xlsx"))):
        rows = range(3, W.HEAD)
        assert [str(m) for m in ws.merged_cells.ranges if m.min_row in rows and m.min_col <= len(W.COLS)] == [], ws.title
        chips = [c for r in rows for c in ws[r][:len(W.COLS)] if c.value in names]
        assert {c.value for c in chips} == names, ws.title
        assert {(c.alignment.horizontal, c.alignment.vertical) for c in chips} == {("centerContinuous", "center")}, ws.title


# ---------------------------------------------------------------- 内の輪: wbs_sheet.legend
def test_凡例の札は_入る幅だけ列をまたいで中央に置き_隣の札の範囲に入らない():
    """widths は 1 列 5。「あいうえ」（幅 8 + 余白）は 2 列をまたぐ。またいだ列は空のまま同じ置き方・同じ塗りにする。"""
    import wbs_sheet as W
    from openpyxl import Workbook
    ws = Workbook().active
    assert W.legend(ws, 3, [5] * 8, [("組", [("chip0", "あいうえ", "white"), ("chip1", "か", "white")])]) == 0
    a, b, c = ws["B3"], ws["C3"], ws["D3"]
    assert (a.value, b.value, c.value) == ("あいうえ", None, "か")
    assert {x.alignment.horizontal for x in (a, b, c)} == {"centerContinuous"}
    assert a.fill.fgColor.rgb == b.fill.fgColor.rgb != c.fill.fgColor.rgb
    assert not ws.merged_cells.ranges and ws["A3"].alignment.horizontal == "left"


# ---------------------------------------------------------------- 内の輪: doc_layout.date_width
@pytest.mark.parametrize(("pt", "measured"), [(10, 10.75), (9.5, 9.75), (9, 9.25)])
def test_日付の要る幅は_本物の_Excel_で測った入る幅より広く_広げすぎない(pt, measured):
    """measured: 本物の Excel（16.0）の PDF で「2026/12/28」が「#」にならなかった最小の幅（0.25 刻み。縮尺 100〜14% のうち一番要る値。2026-12-25）。"""
    assert measured + 0.25 <= DL.date_width(pt) <= measured + 0.75


# ---------------------------------------------------------------- 内の輪: doc_layout.fit_heads
def _sheet(cols: list[tuple[str, float]], body: int = 2):
    """1 行目 題・3 行目 表の見出し・4 行目から本体。"""
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ST.excel_workbook(wb)
    ws = wb.active
    ST.excel_title(ws.cell(row=1, column=1, value="1. 判定"))
    for j, (h, w) in enumerate(cols, 1):
        ws.cell(row=3, column=j, value=h)
        ws.column_dimensions[get_column_letter(j)].width = w
        for r in range(4, 4 + body):
            ws.cell(row=r, column=j, value="値")
    ST.excel_table(ws, 3, 1, 3 + body, len(cols))
    return ws


def test_1_行の見出しと題は_字の大きさに上下の余白を足した高さになる():
    ws = _sheet([("番号", 10), ("根拠", 40)])
    DL.fit_heads(ws)
    assert ws.row_dimensions[1].height >= ST.pt("h3", "word") * ONE_LINE
    assert ws.row_dimensions[3].height >= ST.pt("table_head", "excel") * ONE_LINE
    assert ws.row_dimensions[1].height > ws.row_dimensions[3].height   # 大きい字の行のほうが高い


def test_折り返す見出しは_行数の分だけ高くなる():
    one, three = _sheet([("理由", 10)]), _sheet([("満たさないまま進める理由", 10)])
    DL.fit_heads(one)
    DL.fit_heads(three)
    lines = DL.lines_needed("満たさないまま進める理由", 10)
    assert lines == 3
    sz = ST.pt("table_head", "excel")
    assert three.row_dimensions[3].height - one.row_dimensions[3].height == pytest.approx((lines - 1) * sz * DL.LINE, abs=0.2)


def test_改行を入れた題は_折り返しの指定が無くても改行の数だけ高くなる():
    ws = _sheet([("番号", 10)])
    ws["A1"] = "1. 判定\n（総合テスト）"
    DL.fit_heads(ws)
    assert ws.row_dimensions[1].height >= 2 * ST.pt("h3", "word") * DL.LINE


def test_低い指定は伸ばし_高い指定は縮めない():
    ws = _sheet([("番号", 10)])
    ws.row_dimensions[1].height, ws.row_dimensions[3].height = 15, 60
    DL.fit_heads(ws)
    assert ws.row_dimensions[1].height >= ST.pt("h3", "word") * ONE_LINE
    assert ws.row_dimensions[3].height == 60


def test_本体の行と_項目名の列だけが見出しの体裁の行は変えない():
    ws = _sheet([("項目", 10), ("内容", 40)])
    ST.excel_header(ws.cell(row=4, column=1))   # 左の項目名だけ見出しの体裁（右は本体）
    ST.excel_header(ws.cell(row=5, column=1))
    ws["B5"] = None                             # 値がまだ空の行も同じ
    DL.fit_heads(ws)
    assert ws.row_dimensions[4].height is None and ws.row_dimensions[5].height is None


def test_縦に結合した見出しは_1_行分の高さにとどめる():
    ws = _sheet([("区分", 10), ("件数", 10)])
    for j in (1, 2):
        ST.excel_header(ws.cell(row=2, column=j))
    ws["A2"], ws["A3"], ws["B2"] = "とても長い名前の見出しの列", None, "件数"
    ws.merge_cells("A2:A3")
    DL.fit_heads(ws)
    one = ws.row_dimensions[3].height
    assert ws.row_dimensions[2].height == one


def test_様式の体裁の見出しは変えない():
    """様式から読んだシートは、様式の行の高さを守る（見出しの網・罫・字の色が自前の体裁でない行は対象にしない）。"""
    from openpyxl.styles import Font, PatternFill
    ws = _sheet([("番号", 10)])
    c = ws.cell(row=10, column=1, value="様式の見出し")
    c.font, c.fill = Font(bold=True, sz=12), PatternFill("solid", fgColor="FFFF00")
    DL.fit_heads(ws)
    assert ws.row_dimensions[10].height is None


def test_見出しの右に見出しでない値が並ぶ行も_見出しが_2_つ以上隣り合えば伸ばす():
    ws = _sheet([("開始", 10), ("終了", 10)])
    ws.cell(row=3, column=3, value=45000)   # 線表の日付（見出しの体裁でない）
    DL.fit_heads(ws)
    assert ws.row_dimensions[3].height >= ST.pt("table_head", "excel") * ONE_LINE


@pytest.mark.parametrize("fill", ["indigo", "rule"])
def test_側ごとに色を分けた見出しも伸ばす(fill):
    from openpyxl.styles import PatternFill
    ws = _sheet([("発注元", 10), ("開発側", 10)])
    ws["A3"].fill = PatternFill("solid", fgColor=ST.color(fill))
    DL.fit_heads(ws)
    assert ws.row_dimensions[3].height >= ST.pt("table_head", "excel") * ONE_LINE


def test_横に結合した見出しも_隣り合う見出しと数える():
    ws = _sheet([("番号と名前", 10), ("", 10), ("何が書いてあるか", 40)])
    ws.merge_cells("A3:B3")
    DL.fit_heads(ws)
    assert ws.row_dimensions[3].height >= ST.pt("table_head", "excel") * ONE_LINE


def test_隠した列の見出しは高さに数えない():
    ws = _sheet([("番号", 10), ("根拠", 40), ("元の順の番号", 9)])
    ws.column_dimensions["C"].hidden = True
    DL.fit_heads(ws)
    assert ws.row_dimensions[3].height < 2 * ST.pt("table_head", "excel") * DL.LINE


def test_題は行の中央に置き_横の位置と折り返しは変えない():
    from openpyxl.styles import Alignment
    ws = _sheet([("番号", 10)])
    ws["A1"].alignment = Alignment(horizontal="center", wrap_text=True)
    DL.fit_heads(ws)
    al = ws["A1"].alignment
    assert (al.vertical, al.horizontal, al.wrap_text) == ("center", "center", True)
