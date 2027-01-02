"""Excel の体裁（字・塗り・線・そろえ）の探し方（tools/style_index.py）。

openpyxl は、セルに体裁を 1 つ入れるたびに、その中身を文字に直して 2 回ずつ比べる。成果物の Excel を作る時間の半分がこれだった。
探し方だけを替え、並び順・番号・できるファイルが openpyxl と 1 つも変わらないことを、ここで止める。
"""
import pathlib
import random
import subprocess
import sys

import doc_style as ST
import pytest
import style_index as SI
from openpyxl import Workbook
from openpyxl.descriptors.serialisable import Serialisable
from openpyxl.styles import Alignment, Border, Color, Font, GradientFill, PatternFill, Protection, Side
from openpyxl.utils.indexed_list import IndexedList

TABLES = ("_fonts", "_fills", "_borders", "_alignments", "_protections")


def samples() -> list:
    """同じ中身の別の物・一部だけ違う物・入れ子の色と線・段の並びを混ぜる。"""
    def one(n):
        side = Side(style="thin", color="FF112233") if n % 2 else Side()
        return [Font(name="A", sz=11, bold=n % 3 == 0), Font(name="A", sz=11.0, bold=False), Font(name="A", sz=11, color="FF000000"),
                Font(name="A", sz=11, color=Color(theme=1)), Font(name="A", sz=11, color=Color(theme=1, tint=0.5)), Font(name="A", sz=n % 4 + 1),
                PatternFill("solid", fgColor="FFFFFF"), PatternFill("solid", bgColor="FFFFFF"), PatternFill(),
                GradientFill(degree=90, stop=("FF0000", "00FF00")), GradientFill(degree=90, stop=("FF0000", "0000FF")),
                Border(left=side), Border(right=side), Border(left=side, right=side), Border(diagonal=side, diagonalUp=True),
                Alignment(wrap_text=True), Alignment(wrap_text=False), Alignment(), Alignment(indent=n % 3), Protection(locked=bool(n % 2))]
    out = [x for n in range(8) for x in one(n)]
    random.Random(1).shuffle(out)
    return out


def test_番号も並びも_openpyxl_の一覧と同じ():
    plain, fast = IndexedList(), SI.StyleIndex()
    values = samples()
    assert [fast.add(v) for v in values] == [plain.add(v) for v in values]
    assert list(fast) == list(plain) and len(plain) > 20
    assert all(v in fast and fast.index(v) == plain.index(v) for v in values)


def test_途中まで入った一覧から始めても_番号が続く():
    first, rest = samples()[:30], samples()[30:]
    plain = IndexedList(first)
    fast = SI.StyleIndex(plain)
    assert [fast.add(v) for v in rest] == [plain.add(v) for v in rest] and list(fast) == list(plain)


def test_入れた後に書き換えた物の番号も_openpyxl_の一覧と同じ():
    """openpyxl の一覧は、入れた後に書き換えた物の番号を約束しない（起動ごとに変わるハッシュの並びで 0 か 1 になる）。
    どちらになっても openpyxl と同じになることだけを見る。"""
    got = []
    for index in (IndexedList(), SI.StyleIndex()):
        f = Font(name="A", sz=11)
        first = index.add(f)
        f.b = True
        got.append((first, index.add(f), len(index)))
    assert got[0] == got[1] and got[0][0] == 0


def test_新しいブックは_体裁の一覧が全部_速い探し方になる():
    wb = Workbook()
    ST.excel_workbook(wb)
    assert [type(getattr(wb, t)) for t in TABLES] == [SI.StyleIndex] * len(TABLES)
    assert wb._fonts[0].name == ST.font()


def test_同じ体裁を何度入れても_中身を文字に直して比べるのは_1_種類につき数回(monkeypatch):
    calls, real = [], Serialisable.__hash__
    monkeypatch.setattr(Serialisable, "__hash__", lambda self: calls.append(1) or real(self))
    wb = Workbook()
    ST.excel_workbook(wb)
    ws = wb.active
    calls.clear()
    for r in range(1, 101):
        c = ws.cell(row=r, column=1, value="受注")
        ST.excel_body(c)
    assert len(calls) < 60, "セルごとに体裁の中身を比べ直している"


def test_使い回す体裁は_2_度目から中身を比べない(monkeypatch):
    """表のセルの体裁は数とおりしかないのに、セルごとに中身を取り出して比べ、Excel を作る時間の 4 割を使っていた。"""
    wb = Workbook()
    ST.excel_workbook(wb)
    ws = wb.active
    ws.cell(row=1, column=1, value="受注")
    ST.excel_body(ws.cell(row=1, column=1))
    calls, real = [], SI._style_key
    monkeypatch.setattr(SI, "_style_key", lambda v: calls.append(1) or real(v))
    for r in range(2, 101):
        c = ws.cell(row=r, column=1, value="受注")
        ST.excel_body(c)
        c.alignment = ST.excel_align(horizontal="left", vertical="top", wrap_text=True)
    ST.excel_lines(ws, 2, 1, 99, 1, "list")
    assert len(calls) < 30


def test_使い回す体裁の番号は_ブックごとに_openpyxl_の一覧と同じ():
    shared = [ST.excel_fonts()[0], ST.excel_fonts()[1], ST.excel_grid(), ST.excel_align(horizontal="left"), ST.excel_align(horizontal="left"),
              ST.excel_align(horizontal="center", vertical="top")]
    assert shared[3] is shared[4]
    for values in (shared + samples(), samples() + shared, shared[::-1] + shared):
        plain, fast = IndexedList(), SI.StyleIndex()
        assert [fast.add(v) for v in values] == [plain.add(v) for v in values] and list(fast) == list(plain)


@pytest.mark.parametrize("kind", ["一覧", "台帳"])
def test_できるファイルは_openpyxl_の探し方で作ったものと_バイトまで同じ(tmp_path, monkeypatch, kind):
    import review_sheet
    from render_forms import fix_zip, stamp

    def build(p):
        if kind == "台帳":
            review_sheet.build(p, {"id": "DOC-R01", "name": "業務要件定義書"}, [("情シス", "")], None, "2026-12-23")
            return p.read_bytes()
        wb = Workbook()
        ST.excel_workbook(wb)
        ws = wb.active
        for r, row in enumerate([["番号", "名前", "数"], ["1", "受注", 12000], ["2", "TBD", 3.5], ["3", "", "1,200 円"]], 1):
            for c, v in enumerate(row, 1):
                ws.cell(row=r, column=c, value=v)
        ST.excel_table(ws, 1, 1, 4, 3, id_col=1)
        wb.properties.created = wb.properties.modified = stamp("2026-12-23")
        wb.save(p)
        fix_zip(p, stamp("2026-12-23"))
        return p.read_bytes()
    fast = build(tmp_path / "a.xlsx")
    monkeypatch.setattr(SI, "StyleIndex", IndexedList)
    assert build(tmp_path / "b.xlsx") == fast


@pytest.mark.parametrize("tool", ["doc_style", "doc_layout", "render_forms", "spec_check"])
def test_Excel_を作らない道具は_openpyxl_が無くても読み込める(tool):
    """原本の検査だけを回す所（汎用版の根の試験など）には、Excel の部品が入っていない。"""
    code = f"import sys; sys.modules['openpyxl'] = None; sys.path.insert(0, {str(pathlib.Path(ST.__file__).parent)!r}); import {tool}"
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-400:]
