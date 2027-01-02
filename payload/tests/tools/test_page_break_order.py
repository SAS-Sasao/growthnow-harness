"""Excel の改頁は、番号の小さい順に保存する。本物の Excel は、小さい番号へ戻る改頁を読み飛ばす（2027-01-02 に実測。LibreOffice では出ない）。

読み飛ばされると頁の境がずれ、表の見出しだけが前の頁に残る。保存したファイルの中の並びを、本ごとに見る。
"""
import ast
import pathlib
import re
import zipfile

import pytest
import yaml
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.pagebreak import Break, ColBreak

import evidence_book as EB
import render_forms as RF
import test_evidence_book as TE
from test_evidence_book import clock  # noqa: F401  時計を見本の日付に合わせる

ROOT = pathlib.Path(__file__).resolve().parents[2]
BLANKS = ROOT.parent / "docs/templates/blank"


def breaks(path: pathlib.Path) -> list[tuple[str, str, list[int]]]:
    """保存した本の全部のシートの改頁（シート, 行か列, 番号の並び）。読み直す道具が並べ替えても見逃さないよう、XML をそのまま読む。"""
    with zipfile.ZipFile(path) as z:
        return [(n, tag, [int(i) for i in re.findall(r'<brk\b[^>]*?\bid="(\d+)"', block)])
                for n in z.namelist() if n.startswith("xl/worksheets/sheet")
                for tag in ("rowBreaks", "colBreaks") for block in re.findall(rf"<{tag}\b.*?</{tag}>", z.read(n).decode("utf-8"), re.S)]


def wrong(path: pathlib.Path) -> list[tuple]:
    return [(path.name, *b) for b in breaks(path) if b[2] != sorted(set(b[2]))]


@pytest.mark.parametrize("lines", [0, 12, 30, 60])
def test_成績書の全部のシートで_改頁の番号が小さい順(tmp_path, lines):
    root = TE.data_project(tmp_path)
    spec = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
    for p in spec["items"][0]["patterns"]:
        p["input"] = [f"入力 {i}" for i in range(lines + 1)]   # 表の高さで決まる頁の境と、写しの前の改頁の両方を出す
    (root / EB.SPEC).write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8")
    TE._db_run_wrapping(root)
    made = EB.build_it(root, root / "b", today="2028-02-16")
    assert max(len(b[2]) for p in made for b in breaks(p)) >= 3   # 改頁が 1 つの見本では、並びを見たことにならない
    assert [w for p in made for w in wrong(p)] == []


@pytest.mark.skipif(not BLANKS.is_dir(), reason="空の雛形は汎用版のリポジトリにだけある")
def test_作って配っている全部の本で_改頁の番号が小さい順():
    books = sorted(BLANKS.rglob("*.xlsx"))
    assert len(books) >= 40 and [w for p in books for w in wrong(p)] == []


def test_仕上げの関数は_行と列の改頁を番号順に並べ_重なりを除く(tmp_path):
    wb = Workbook()
    for ws in (wb.active, wb.create_sheet("2 枚目")):
        ws.cell(row=90, column=9, value="x")
        ws.col_breaks = ColBreak()
        for i in (51, 79, 23, 51):
            ws.row_breaks.append(Break(id=i))
        for i in (7, 3):
            ws.col_breaks.append(Break(id=i))
    RF.finish_book(wb, {})
    wb.save(tmp_path / "a.xlsx")
    assert [b[1:] for b in breaks(tmp_path / "a.xlsx")] == [("rowBreaks", [23, 51, 79]), ("colBreaks", [3, 7])] * 2


def test_本を保存する所は_全部_仕上げの関数を通る():
    """新しい本を作る道具が増えても、並べ直しを通さずに保存できないようにする。"""
    missed = []
    for f in sorted((ROOT / "tools").glob("*.py")):
        for fn in [n for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))) if isinstance(n, ast.FunctionDef)]:
            calls = [(n.lineno, n.func.attr, ast.unparse(n.func)) for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]
            calls += [(n.lineno, n.func.id, n.func.id) for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
            saves = [ln for ln, name, full in calls if name == "save" and re.fullmatch(r"(self\.)?wb\.save", full)]
            done = [ln for ln, name, _ in calls if name == "finish_book"]
            missed += [f"{f.name}:{ln}" for ln in saves if not any(d < ln for d in done)]
    assert missed == []


def test_DB_の前後の表は_項目名の列の字下げがそろう(tmp_path):
    """「_」のある物理名だけ字体を変えるので、セルの値が文字の塊になる。塊のセルにも、ほかの行と同じ字下げを付ける。"""
    root = TE.data_project(tmp_path)
    TE._db_run(root)
    ws = load_workbook(next(p for p in EB.build_it(root, root / "b", today="2028-02-16") if "_IT-01_" in p.name), rich_text=True)["2-1.P1 通常の受注が確定する"]
    heads = [c.row for c in ws["B"] if c.value == "列"]
    assert len(heads) >= 2
    for head in heads:
        rows = []
        for r in range(head + 1, ws.max_row + 1):
            if ws.cell(row=r, column=2).value is None:
                break
            rows.append(ws.cell(row=r, column=2))
        assert {type(c.value).__name__ for c in rows} == {"str", "CellRichText"}   # 両方の形が並ぶ見本
        assert {(c.alignment.horizontal, c.alignment.indent) for c in rows} == {("left", 1)}, [(str(c.value), c.alignment.indent) for c in rows]
        assert not [c for c in rows if str(c.value) != str(c.value).strip("  \t\u3000")]
