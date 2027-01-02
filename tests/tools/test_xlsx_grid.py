"""Excel の表の線は、表の種類で決める（2026-12-26）。

一覧の表（3 列以上で 1 行が 1 件）は四方の細い線、項目と文章の 2 列の欄は外枠と行の間の薄い横線だけ、図・業務フロー・題・注記・説明の文には引かない。
種類と色の決めは templates/style.yaml の table.excel_lines の 1 か所で、書く側（doc_style.excel_table）と確かめる側（doc_layout.table_blocks。
visual_check の E8 も同じ物を使う）が同じ決めを読む。文書一式の確かめは test_xlsx_heads.py の同じ出力で行う。
"""
import pathlib
import re
import warnings

import doc_layout as DL
import doc_style as ST
import pytest
import visual_check as V
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Side

ROOT = pathlib.Path(__file__).resolve().parents[2]
EDGES = ("left", "right", "top", "bottom")
FRAME, SOFT = "8A97A3", "D3DAE0"


def book_gaps(path: pathlib.Path) -> dict[str, list]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = load_workbook(path)
    return {ws.title: g[:5] for ws in wb.worksheets if ws.sheet_state == "visible" and (g := DL.line_gaps(ws, path.name))}


def _sheet(rows, own: bool = True):
    wb = Workbook()
    if own:
        ST.excel_workbook(wb)
    ws = wb.active
    for i, row in enumerate(rows, 3):
        for j, v in enumerate(row, 2):
            ws.cell(row=i, column=j, value=v)
    return ws


def _table(rows, **kw):
    ws = _sheet(rows)
    ws.kind = ST.excel_table(ws, 3, 2, 2 + len(rows), 1 + len(rows[0]), **kw)
    return ws


LIST = (("名前", "内容", "数"), ("a", "b", 1), ("c", None, 2))
TEXT = (("項目", "内容"), ("目的", "文章"), ("例外", None))


def sides(ws, ref: str) -> dict[str, str | None]:
    b = ws[ref].border
    return {e: s.color.rgb[-6:] if (s := getattr(b, e)) is not None and s.style else None for e in EDGES}


def test_一覧の表は_空の欄も四方に同じ細い線を持つ():
    ws = _table(LIST)
    assert ws.kind == "list"
    for row in ws["B3:D5"]:
        for c in row:
            assert set(sides(ws, c.coordinate).values()) == {FRAME} and {getattr(c.border, e).style for e in EDGES} == {"thin"}
    assert DL.line_gaps(ws) == []


@pytest.mark.parametrize("label", [False, True])
def test_項目と文章の欄は_外枠と行の間の薄い横線だけで_中の縦線が無い(label):
    ws = _table(TEXT, label_col=label)
    assert ws.kind == "text"
    assert sides(ws, "B3") == {"left": FRAME, "right": None, "top": FRAME, "bottom": SOFT}
    assert sides(ws, "C4") == {"left": None, "right": FRAME, "top": SOFT, "bottom": SOFT}
    assert sides(ws, "B5") == {"left": FRAME, "right": None, "top": SOFT, "bottom": FRAME}
    assert DL.line_gaps(ws) == []


def test_種類は見える列の数と見出しで決め_2_列の一覧は理由つきで登録する():
    assert [ST.table_kind(n, ("a",) * n) for n in (1, 2, 3, 9)] == ["text", "text", "list", "list"]
    extra = ST.table_rule()["excel_lines"]["two_col_lists"]
    assert extra and all(len(x["heads"]) == 2 and len(x["why"]) >= 8 for x in extra)
    assert ST.table_kind(2, ("状態", "件数")) == "list" and ST.table_kind(2, ("項目", "内容")) == "text"
    # 横に結合した値は 1 列と数える（表紙の「項目名と値」）
    ws = _sheet([("案件", "見本", None), ("版", "1.0", None)])
    for r in (3, 4):
        ws.merge_cells(start_row=r, end_row=r, start_column=3, end_column=4)
    assert ST.excel_table(ws, 3, 2, 4, 4, label_col=True, head=False) == "text"
    assert DL.line_gaps(ws) == [] and [b["cols"] for b in DL.table_blocks(ws)] == [2]


def test_結合したセルの端も線が欠けない(tmp_path):
    ws = _table(LIST)
    ws.merge_cells("B4:C5")
    ws.parent.save(tmp_path / "a.xlsx")   # 保存して開き直しても残る
    ws = load_workbook(tmp_path / "a.xlsx").active
    assert DL.line_gaps(ws) == []
    assert ws["C5"].border.right.style == ws["C5"].border.bottom.style == "thin"


def test_種類ごとの線になっていない所を_セルと違いで言う():
    thin = Side(style="thin", color=FRAME)
    ws = _table(LIST)
    ws["C4"].border = Border(top=thin, bottom=thin)   # 左右は隣のセルの線がある
    assert DL.line_gaps(ws) == []
    ws["B4"].border = Border(top=thin, bottom=thin)
    assert DL.line_gaps(ws) == [("B4", "左の線が無い・右の線が無い"), ("C4", "左の線が無い")]
    ws = _table(TEXT)
    ws["B4"].border = Border(left=thin, right=thin, top=Side(style="thin", color=SOFT), bottom=thin)
    assert dict(DL.line_gaps(ws))["B4"] == "下の線の色が違う・右に余分な線"
    # 項目名の右の値・見出しの下の値に線が無い表と、線の無い表
    ws = _sheet([("項目", "値")])
    ST.excel_header(ws["B3"])
    assert [x[0] for x in DL.line_gaps(ws)] == ["C3"]
    ws = _sheet([("見出し",), ("値",)])
    ST.excel_header(ws["B3"])
    assert [x[0] for x in DL.line_gaps(ws)] == ["B4"]
    assert DL.line_gaps(_sheet([("a", "b"), ("c", "d")])) == [("B3", "線の無い表")]
    assert DL.line_gaps(_sheet([("a", "b"), ("c", "d")], own=False)) == []   # 発注元の様式は、様式の体裁のまま


def test_題と説明の文には線を引かず_未決の破線の枠は残る():
    ws = _table(LIST)
    ws["B1"], ws["B2"], ws["B7"] = "題", "説明の文", "注記"
    ST.excel_title(ws["B1"])
    ST.excel_note(ws["B7"])
    ST.excel_undecided(ws["C4"])
    assert DL.line_gaps(ws) == [] and all(set(sides(ws, x).values()) == {None} for x in ("B1", "B2", "B7"))


def test_見ない所は理由つきで_1_か所に持ち_左の表は一覧として見る(tmp_path):
    import wbs_sheet as W
    import yaml
    assert {x["name"] for x in DL.LINES_OUTSIDE} == {"WBS の線表と色の凡例", "移行手順書のタイムチャートの線表と凡例", "全体業務フロー", "公的な様式のシート"}
    assert all(len(x["why"]) >= 10 for x in DL.LINES_OUTSIDE)
    plan = yaml.safe_load((ROOT / "templates/sheets/sample-wbs.yaml").read_text(encoding="utf-8"))
    assert W.build(plan, tmp_path / "WBS.xlsx", "2026-12-20") == []
    assert book_gaps(tmp_path / "WBS.xlsx") == {}
    ws = load_workbook(tmp_path / "WBS.xlsx").worksheets[0]
    assert ws.cell(row=W.HEAD, column=W.C["L1"]).value == "L1"
    ws.cell(row=W.FIRST, column=2).border = Border()   # 左の表の線を消すと落ちる
    ws.cell(row=W.FIRST, column=1).border = Border()
    assert DL.line_gaps(ws, "WBS.xlsx")


def test_移行手順書の線表の左の表も一覧の線を持つ(tmp_path):
    import test_runbook_sheet as T
    T.build(tmp_path, T.make(tmp_path))
    assert book_gaps(tmp_path / "p06.xlsx") == {}


def test_レビュー指摘表と集計の全部のシートが_種類ごとの線を持つ(tmp_path):
    from test_review_summary import DOCS, SM, _case
    f = _case(tmp_path)
    data = SM.collect(f, DOCS)
    books = [*sorted(f.glob("*.xlsx")), SM.build(data, tmp_path / "s.xlsx"), SM.build_internal(data, tmp_path / SM.INTERNAL_FILE)]
    assert len(books) >= 4 and {p.name: g for p in books if (g := book_gaps(p))} == {}


def test_空の雛形の全冊が_種類ごとの線を持つ():
    base = ROOT.parent / "docs/templates/blank"
    if not base.exists():
        pytest.skip("雛形の公開の頁は汎用版のリポジトリにだけある")
    books = sorted(base.rglob("*.xlsx"))
    assert len(books) >= 40
    assert {p.name: g for p in books if (g := book_gaps(p))} == {}


def test_見た目の検査_E8_も同じ確かめをし_種類の一覧を出せる(tmp_path, capsys):
    ws = _table(LIST)
    ws.parent.save(tmp_path / "ok.xlsx")
    ws["D4"].border = Border()
    ws["D5"].border = Border()
    ws.parent.save(tmp_path / "ng.xlsx")

    def codes(name):
        r = V.Rep(tmp_path / name, tmp_path)
        V.check_xlsx(tmp_path / name, r)
        return [(i["level"], i["code"]) for i in r.issues if i["code"] == "E8"]
    assert codes("ok.xlsx") == [] and codes("ng.xlsx") == [("warn", "E8")]
    V.print_tables([tmp_path / "ok.xlsx"])
    line = capsys.readouterr().out.splitlines()[-1].split("\t")
    assert line[0] == "ok.xlsx" and line[2:5] == ["B3:D5", "3", "一覧"] and line[5].startswith("名前｜内容｜数")


def test_表の線の指定を_個別の道具に散らさない():
    """Excel の表の線は doc_style だけが作る。ほかの Border は、下の用途（理由つき）だけ。"""
    allowed = {
        "doc_style.py": "共通の様式（種類ごとの線と未決の枠）",
        "flow_sheet.py": "未決の手順の破線の枠と、業務の境目の太い線",
        "runbook_sheet.py": "線表の升（時刻の縦の線）",
        "wbs_sheet.py": "線表の凡例の札の白い枠",
        "program_book.py": "了承済みの見本の、見出しの行の下の太い線（四方の線は doc_style が引く）",
        "convert_xls.py": "公的な様式（xls）の写し。様式の線をそのまま移す",
    }
    use = {p.name for p in (ROOT / "tools").glob("*.py") if re.search(r"openpyxl", t := p.read_text(encoding="utf-8")) and re.search(r"\bBorder\(", t)}
    assert use == set(allowed)
    for p in (ROOT / "tools").glob("*.py"):   # 色の決めも 1 か所（style.yaml）
        assert not re.search(f"{FRAME}|{SOFT}", p.read_text(encoding="utf-8"), re.I), p.name


# ---------------------------------------------------------------- 余白・行の高さ・項目名の位置
LONG = "いまの仕組みからマスタと過去 5 年の取引を新しいシステムへ移し、2028-01-11 に全機能・全拠点を一斉に切り替える。" * 4


def _fitted(text: str, width: float = 84):
    ws = _table((("項目", "内容"), ("目的", text)), label_col=True)
    ws.column_dimensions["B"].width, ws.column_dimensions["C"].width = 20, width
    DL.fit_rows(ws, 4, 4)
    DL.fit_heads(ws)
    return ws


def test_項目名は文の_1_行目とそろうように上に置き_左に余白を取る():
    ws = _fitted(LONG)
    assert ws["B4"].alignment.vertical == ws["C4"].alignment.vertical == "top"
    assert [ws[x].alignment.indent for x in ("B3", "C3", "B4", "C4")] == [1, 1, 1, 1]
    # 狭い列（字下げで折り返しが増える）・中央寄せ・数・様式のセルは変えない
    ws = _table((("No.", "名前", "数"), ("1", "a", 3)))
    ws["C4"].alignment = Alignment(horizontal="center")
    ws.column_dimensions["B"].width = 5
    ws.column_dimensions["C"].width = ws.column_dimensions["D"].width = 30
    DL.fit_rows(ws, 4, 4)
    assert [ws[x].alignment.indent for x in ("B4", "C4", "D4")] == [0, 0, 0]
    ws = _sheet([("a", LONG)], own=False)
    DL.fit_rows(ws, 3, 3)
    assert ws["C3"].alignment.indent == 0


def test_行の高さは字の幅から数えた行数に合わせる():
    """列幅 84 は 840 画素（BIZ UDPゴシック 10pt の数字は 10 画素）で、全角は 1 行に 58 字入る（字下げと縮めて刷る分を引く）。全角を 2 と数える概算では 44 字で、
    文より 4 割高い行になっていた。"""
    ws = _fitted("漢" * 58 * 3)
    assert ws.row_dimensions[4].height == DL.row_height_pt(3, 10)
    assert _fitted("漢" * (58 * 3 + 1)).row_dimensions[4].height == DL.row_height_pt(4, 10)
    assert _fitted("一行").row_dimensions[4].height == DL.row_height_pt(1, 11)   # 1 行だけの行は、詰めすぎない高さを下限にする
    # 英数字の並びは途中で割らないので、行の終わりが空く
    assert DL.text_lines("漢" * 9 + "ABCDEFGH", 100, 10) == 2 and DL.text_lines("漢" * 10 + "、", 100, 10) == 2


def test_行の高さが足りない行と_1_行に入り切らない文を_検査が言う(tmp_path):
    ws = _fitted(LONG)
    ws.row_dimensions[4].height -= 26
    ws.parent.save(tmp_path / "low.xlsx")
    ws = _fitted("一行\n" * 60)
    ws.parent.save(tmp_path / "cap.xlsx")
    got = {}
    for n in ("low", "cap"):
        r = V.Rep(tmp_path / f"{n}.xlsx", tmp_path)
        V.check_xlsx(tmp_path / f"{n}.xlsx", r)
        got[n] = [(i["level"], i["code"]) for i in r.issues if i["code"] == "E2"]
    assert got == {"low": [("fatal", "E2")], "cap": [("warn", "E2")]}


def test_行の高さの上限を超える文は_続きの行に分けて切れない(tmp_path):
    import design_books as D
    text = "\n".join(f"{i} 番目の移り方（{'理由' * 20}）" for i in range(50))
    bk = D.Book("見本", [("案件", "見本")], [], "")
    bk.kv("概要", "説明。", [("状態", text), ("例外", "無い")])
    ws = bk.wb.worksheets[1]
    got = [(ws.cell(row=r, column=1).value, ws.cell(row=r, column=2).value) for r in range(5, ws.max_row + 1)]
    assert [k for k, _ in got] == ["状態", "状態（続き）", "例外"]
    assert "\n".join(v for _, v in got[:2]) == text
    assert all(ws.row_dimensions[r].height < DL.MAX_ROW_PT for r in range(5, ws.max_row + 1)) and DL.line_gaps(ws) == []


def test_一覧の表で行の高さの上限を超える文は_列を広げて切れない():
    ws = _table((("名前", "説明", "数"), ("a", "移すのはマスタと過去の取引。" * 40, 1)))
    for c in "BCD":
        ws.column_dimensions[c].width = 20
    DL.fit_rows(ws, 4, 4)
    assert ws.row_dimensions[4].height < DL.MAX_ROW_PT
    assert 20 < ws.column_dimensions["C"].width < 60 and ws.column_dimensions["B"].width == ws.column_dimensions["D"].width == 20


def test_列を広げても入らない文では_幅を変えない_名前の並びは多ければ中黒でつなぐ():
    import design_books as DB
    ws = _table((("名前", "説明", "数"), ("a", "\n".join(f"画面 {k}" for k in range(60)), 1)))
    ws.column_dimensions["C"].width = 20
    DL.fit_rows(ws, 4, 4)
    assert ws.column_dimensions["C"].width == 20
    few, many = [f"画面 {k}" for k in range(5)], [f"画面 {k}" for k in range(32)]
    assert DB.name_list(few) == "\n".join(few) and DB.name_list(many) == "・".join(many)


def test_人が書き込む空の行は_高さを決めずに_表の外のセルの字で字の切れない高さから伸びる(tmp_path):
    ws = _table((("名前", "説明", "数"), (None, None, None), (None, None, None)))
    ws.row_dimensions[3].height = 20
    assert DL.loose_rows(ws) == [4, 5]                  # 高さの指定も、伸びる仕掛けも無い
    ws.parent.save(tmp_path / "ng.xlsx")
    DL.open_rows(ws, 4, 5, 4)
    c = ws["E4"]
    assert c.value is None and c.font.sz == DL.OPEN_ROW_PT and c.font.sz * DL.LINE > DL.row_height_pt(1, 10) - DL.PAD_PT
    assert not c.border.left.style and c.fill.fill_type is None   # 表の外の空のセルなので刷られない
    assert ws.row_dimensions[4].height is None and DL.loose_rows(ws) == []
    ws.parent.save(tmp_path / "ok.xlsx")

    def codes(name):
        r = V.Rep(tmp_path / name, tmp_path)
        V.check_xlsx(tmp_path / name, r)
        return [(i["level"], i["code"]) for i in r.issues if i["code"] == "E9"]
    assert codes("ok.xlsx") == [] and codes("ng.xlsx") == [("warn", "E9")]


def test_レビュー指摘表のどのシートの表にも_本物の_Excel_で字が切れる行が無い(tmp_path):
    from openpyxl import load_workbook
    import review_sheet as RS
    for internal in (False, True):
        p = tmp_path / ("_DOC-P15_レビュー指摘表_社内_a.xlsx" if internal else "a.xlsx")
        RS.build(p, {"id": "DOC-R01", "name": "業務要件定義書"}, [("情シス", "")], None, "2026-12-26", {"情シス": "発注元"}, internal=internal)
        wb = load_workbook(p)
        assert {ws.title: DL.loose_rows(ws, p.name) for ws in wb.worksheets
                if ws.sheet_state == "visible" and DL.loose_rows(ws, p.name)} == {}
        ws = wb[RS.SHEET]
        assert ws.row_dimensions[RS.FIRST].height is None and ws.row_dimensions[RS.FIRST + RS.ROWS - 1].height is None   # 長い指摘で伸びる
        assert ws.cell(row=RS.FIRST, column=len(RS.COLS) + 1).font.sz == DL.OPEN_ROW_PT
        assert all(wb["集計"].row_dimensions[r].height for r in range(1, wb["集計"].max_row + 1) if wb["集計"].cell(row=r, column=1).value)
