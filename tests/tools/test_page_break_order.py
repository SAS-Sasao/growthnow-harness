"""Excel の改頁は、番号の小さい順に保存する。本物の Excel は、小さい番号へ戻る改頁を読み飛ばす（2027-01-02 に実測。LibreOffice では出ない）。

読み飛ばされると頁の境がずれ、表の見出しだけが前の頁に残る。保存したファイルの中の並びを、本ごとに見る。
"""
import ast
import json
import pathlib
import random
import re
import zipfile

import pytest
import yaml
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.pagebreak import Break, ColBreak

import doc_layout as DL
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


@pytest.mark.listing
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


# ---------------------------------------------------------------- 見出しだけを前の頁に残さない（60 通り）
def _shaped(tmp: pathlib.Path, seed: int) -> tuple[pathlib.Path, pathlib.Path]:
    """前提・ログ・DB の行と列・実際の値の長さを変えた成績書。1 頁に入らない行（45 列）も含む。"""
    pick = random.Random(seed).choice
    root = TE.data_project(tmp)
    lead, logs, rows, cols, times = pick([0, 3, 8, 14, 20, 26, 33]), pick([1, 2, 8, 20, 40]), pick([0, 1, 2, 4, 12, 31]), pick([2, 6, 15, 45]), pick([1, 4, 12])
    spec = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
    spec["items"][0]["precondition"] = "\n".join(f"架空のデータ {i + 1}" for i in range(lead)) or "—"
    (root / EB.SPEC).write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8")
    d = TE._db_run(root)
    (d / "IT-01_P01_S02.log").write_text("".join(f'2028-02-15T10:02:00+09:00 {{"request_id": "IT-01_P01_S02", "msg": "{"処理 " * pick([1, 10, 60])}{i}"}}\n' for i in range(logs)), encoding="utf-8")
    after = [{"order_no": f"J{i:07d}"} | {f"col_{j}": "値 " * pick([1, 1, 12]) for j in range(cols)} for i in range(rows)]
    (d / "IT-01_P01_S02.db.json").write_text(json.dumps({"tables": [{"table": "order_header", "where": "order_no = 'J1'", "key": ["order_no"], "before": [], "after": after}]}, ensure_ascii=False), encoding="utf-8")
    recs = [json.loads(x) for x in (d / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    for r in recs:
        if r.get("actual"):
            r["actual"] = "\n".join([r["actual"]] * times)
    (d / "results.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
    TE.seal(root, d)
    return root, next(p for p in EB.build_it(root, root / "b", today="2028-02-16") if "_IT-01_" in p.name)


HEAD = re.compile(r"【|.*（続き）$|行 .*（.+い行）$|行 .*（変わった行）$|（IT|手順（|期待値と結果|No\.$|差$|新しい行$|変わった行$|消えた行$")


def _lonely(path: pathlib.Path) -> list[tuple]:
    """頁の一番下に残った、題か見出しの行。頁の境は、手で入れた改頁と、1 頁に入る高さの両方で見る。"""
    out = []
    for ws in [w for w in load_workbook(path) if w.title.startswith("2-")]:
        pics = [i.anchor._from.row + 1 for i in ws._images]
        text = lambda r: str(ws.cell(row=r, column=1).value or "")   # noqa: E731
        starts = DL.page_starts(ws, max([ws.max_row, *pics]), DL.page_room_pt(ws, EB.PRINT_SCALE))
        assert {s - 1 for s in starts[1:]} <= {int(b.id) for b in ws.row_breaks.brk}, "手で入れていない頁の境がある"
        for s, e in zip(starts, [*starts[1:], ws.max_row + 1]):
            if all((ws.row_dimensions[r].height or 15) <= EB.FLAT or not any(ws.cell(row=r, column=c).value for c in range(1, 6)) for r in range(s, e)) and not any(s <= p < e for p in pics):
                out.append((ws.title, s, "白紙の頁"))
        for s in starts[1:]:
            q = next((r for r in range(s - 1, 0, -1) if text(r) or r in pics), 1)
            if q not in pics and HEAD.match(text(q)) and not any(q < p < s for p in pics):
                out.append((ws.title, q, text(q)[:20]))
    return out


@pytest.mark.parametrize("group", range(6))
def test_60_通りの形で_見出しだけが残らず_改頁は番号順で_白紙の頁が無い(tmp_path, group):
    bad = {}
    for seed in range(group * 10, group * 10 + 10):
        _, book = _shaped(tmp_path / str(seed), seed)
        if got := wrong(book) + _lonely(book):
            bad[seed] = got
    assert bad == {}


def test_写しのすぐ下で頁が切れるときは_写しの題まで上げない(tmp_path):
    from openpyxl.drawing.image import Image
    ws = Workbook().active
    TE.png(tmp_path / "a.png", 40, 40)
    room = DL.page_room_pt(ws, EB.PRINT_SCALE)
    for r in range(1, 11):
        ws.row_dimensions[r].height = room / 10 - 0.5
    EB._head(ws, 2, "【画面】手順 1", 5)
    ws.row_dimensions[2].height = room / 10 - 0.5
    ws.add_image(Image(str(tmp_path / "a.png")), "A3")   # 3〜10 行目が写し（文字の無い行）
    ws.cell(row=11, column=1, value="本文")
    ws.row_dimensions[11].height = 30
    EB._fix_breaks(ws, 11)
    assert [int(b.id) for b in ws.row_breaks.brk] == [10]


# ---------------------------------------------------------------- 1 頁に入らない表・ログの続きの頁にも、題と見出しを置く
def _pages(ws) -> list[int]:
    pics = [i.anchor._from.row + 1 for i in ws._images]
    return DL.page_starts(ws, max([ws.max_row, *pics]), DL.page_room_pt(ws, EB.PRINT_SCALE))


def _line(ws, r: int) -> list[str]:
    return [str(ws.cell(row=r, column=c).value or "") for c in range(1, 5)]


DB_HEAD = ["差", "列", "前", "後"]


def _headless(path: pathlib.Path) -> list[tuple]:
    """題の無いまま始まる頁。画像で始まる頁も、題の行から始まる。表の行が続く頁は、題の下に見出しの行も要る。"""
    out = []
    for ws in [w for w in load_workbook(path) if w.title.startswith("2-")]:
        top = next((r for r in range(1, ws.max_row + 1) if _line(ws, r)[0].startswith("【")), ws.max_row + 1)   # 証跡の始まり（上の項目の表は、見出しの行を持たない）
        for s in [s for s in _pages(ws)[1:] if s >= top]:
            if not any(_line(ws, s)) and s not in [i.anchor._from.row + 1 for i in ws._images]:   # 塊の間の空きの 1 行が頁の頭に来てもよい（次の行は題）
                s += 1
            if not EB._is_lead(ws, s):
                out.append((ws.title, s, _line(ws, s)))
            elif _line(ws, s)[0].startswith("行 ") and _line(ws, s)[0].endswith("（続き）") and EB.ST.in_own_table(ws.cell(row=s + 1, column=1)) and _line(ws, s + 1) != DB_HEAD:
                out.append((ws.title, s, "見出しの行が無い"))
            elif _line(ws, s) == DB_HEAD:
                out.append((ws.title, s, "題が無い"))
    return out


@pytest.mark.parametrize("group", range(6))
def test_60_通りの形で_続きの頁も題と見出しから始まる(tmp_path, group):
    bad = {}
    for seed in range(group * 10, group * 10 + 10):
        if got := _headless(_shaped(tmp_path / str(seed), seed)[1]):
            bad[seed] = got
    assert bad == {}


def _wide(tmp: pathlib.Path, rows: int = 3, same: int = 0) -> pathlib.Path:
    """1 行が 1 頁に入らない表（90 列）が並び、その下に期待値の画面が続く成績書。"""
    root = TE.data_project(tmp)
    d = TE._db_run(root)
    row = lambda i: {"order_no": f"J{i:07d}"} | {f"col_{j}": f"値{i}-{j}" for j in range(90)}   # noqa: E731
    kept = [row(100 + i) for i in range(same)]
    (d / "IT-01_P01_S02.db.json").write_text(json.dumps({"tables": [{"table": "order_header", "where": "order_no = 'J1'", "key": ["order_no"], "before": kept,
                                                                      "after": kept + [row(i) for i in range(rows)]}]}, ensure_ascii=False), encoding="utf-8")
    TE.seal(root, d)
    return next(p for p in EB.build_it(root, root / "b", today="2028-02-16") if "_IT-01_" in p.name)


@pytest.mark.parametrize("same", [0, 2])
def test_続きの頁を足しても_表の行は漏れも重なりも無く_結合と画面の位置がそろう(tmp_path, same):
    book = _wide(tmp_path, same=same)
    ws = next(w for w in load_workbook(book) if w.title.startswith("2-1.P1"))
    got = [_line(ws, r)[3] for r in range(1, ws.max_row + 1) if re.match(r"値\d+-\d+$", _line(ws, r)[3])]
    assert got == [f"値{i}-{j}" for i in range(3) for j in range(90)]
    more = [r for r in range(1, ws.max_row + 1) if re.match(r"行 .*（続き）$", _line(ws, r)[0])]
    assert len(more) >= 3 and {r for r in more} <= set(_pages(ws))
    for r in more:
        assert "新しい行" in _line(ws, r)[0] and _line(ws, r + 1) == DB_HEAD and EB._is_lead(ws, r + 1)
    joined = {(m.min_row, m.min_col, m.max_col) for m in ws.merged_cells.ranges}
    for r in range(1, ws.max_row + 1):
        if _line(ws, r) == DB_HEAD or re.match(r"値\d+-\d+$", _line(ws, r)[3]):
            assert (r, 4, 5) in joined, r
        elif r in more or _line(ws, r)[0].startswith("【"):
            assert (r, 1, 5) in joined, r
    assert ws._images
    for i in ws._images:   # 画面は、その題のすぐ下にある
        assert _line(ws, i.anchor._from.row)[0].startswith("【画面】"), i.anchor._from.row
    assert _lonely(book) == [] and wrong(book) == [] and _headless(book) == []


def test_一頁に入る表には_続きの題を付けない(tmp_path):
    root = TE.data_project(tmp_path)
    TE._db_run(root)
    for ws in load_workbook(next(p for p in EB.build_it(root, root / "b", today="2028-02-16") if "_IT-01_" in p.name)):
        assert not [r for r in range(1, ws.max_row + 1) if re.match(r"(行 |【).*（続き）$", str(ws.cell(row=r, column=1).value or ""))]
