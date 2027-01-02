"""プログラム一覧の本（Excel）の試験。作った本を読み直し、本数がソース・一覧・シートの合計で同じこと、同じソースから同じ物ができることを見る。"""
from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys
import warnings

import customer_words
import doc_layout
import doc_map
import openpyxl
import program_list
import program_scan
import pytest
import source_yaml as yaml
import xlsx_figures
from test_program_list import MAP, SPEC, commit, project, put, tool

pytestmark = pytest.mark.skipif(not doc_map._font_file("BIZ UDPGothic"), reason="和文の字体が無い")
NAMES = {"短い": "f{}", "200 字": "n" * 190 + "{}", "日本語と空白": "受注 の 部品 {}", "同じ名前": "{}/same"}
FIXED = ("読み方", "サマリ", "関連図", "関連の表", "設計とのずれ", "関連の表（ファイル）", "改版履歴")


def load(path: pathlib.Path):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return openpyxl.load_workbook(path)


def many(tmp_path, count: int, name: str) -> pathlib.Path:
    """同じ形のソースを count 本持つ案件。10 本に 1 本は前のファイルを呼ぶ。"""
    root = project(tmp_path)
    put(root, {rel: None for rel in SPEC["base"]["files"] if rel.startswith("src/")})
    put(root, {f"src/app/domain/g{i % 9}/{name.format(i)}.py": f'"""部品 {i}。"""\nX = {i}\n' + ("from g0.f0 import X as Y\n" if i % 10 == 1 and name == "f{}" else "") for i in range(count)})
    return root


def shown(wb, m: dict) -> dict[str, list[tuple]]:
    """業務機能のシート → 表の行。"""
    out = {}
    for a in m["areas"]:
        ws = wb[a["name"]]
        top = next(r for r in range(1, 9) if ws.cell(r, 1).value == "No.")
        out[a["id"]] = [tuple(c.value for c in row) for row in ws.iter_rows(min_row=top + 1, max_col=11) if row[0].value]
    return out


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("count", [0, 1, 40])
def test_本の本数は_ソースと一覧とシートの合計で同じ(tmp_path, count, name):
    root = many(tmp_path, count, NAMES[name])
    assert tool(root, "write")[0] == 0
    code, out = tool(root, "book")
    assert code == 0, out
    m = program_scan.measure(root)
    wb = load(root / program_list.BOOK)
    rows = shown(wb, m)
    assert sum(len(x) for x in rows.values()) == len(m["rows"]) == len((root / program_list.TABLE).read_text(encoding="utf-8").splitlines()) - 1 - len(m["tests"])
    counted = [r for r in m["rows"] if r["counted"]]
    total = next(row for row in wb["サマリ"].iter_rows(values_only=True) if row[0] == "合計")
    assert total[2:4] == (len(counted), sum(r["code"] for r in counted))
    assert len(wb.sheetnames) == len(set(x.lower() for x in wb.sheetnames)) and all(len(x) <= 31 for x in wb.sheetnames)
    assert all((d.height or 0) <= 409 for ws in wb for d in ws.row_dimensions.values())
    assert tool(root, "check", "--book")[0] == 0


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    root = project(tmp_path_factory.mktemp("book"))
    put(root, {"src/app/domain/broken.py": "def (:\n"})
    assert tool(root, "write")[0] == 0
    code, out = tool(root, "book")
    assert code == 0, out
    return root, program_scan.measure(root), load(root / program_list.BOOK)


def test_シートの並びと_リンクの行き先(made):
    _, m, wb = made
    names = [a["name"] for a in m["areas"]]
    drawn = [f"{a['name']}の関連図" for a in m["areas"] if any(r["area"] == a["id"] and r["counted"] for r in m["rows"])]
    assert wb.sheetnames == ["読み方", "サマリ", "関連図", *drawn, "関連の表", "設計とのずれ", "関連の表（ファイル）", *names, "改版履歴"]
    links = [(ws.title, c.hyperlink.location or c.hyperlink.target) for ws in wb for row in ws.iter_rows() for c in row if c.hyperlink]
    assert len(links) > len(names)
    for at, to in links:
        got = re.fullmatch(r"#?'(.+)'!([A-Z]+\d+)(:[A-Z]+\d+)?", to)
        assert got and got[1] in wb.sheetnames, (at, to)


def test_数えていないファイルは_0_行でなく_数えられないと出し_合計に本数を付ける(made):
    _, m, wb = made
    cell = next(x for x in shown(wb, m)["order"] if x[3] == "broken.py")
    assert cell[5] == "数えられない"
    said = " ".join(str(c.value) for ws in (wb["サマリ"], wb["読み方"]) for row in ws.iter_rows() for c in row if c.value)
    assert said.count("うち 1 本は数えられない") >= 2, said[:900]                       # 文の読めない broken.py


def test_一覧の表は四方の線_図は表に重ならず_社内の語が無い(made):
    root, _, wb = made
    path = root / program_list.BOOK
    assert xlsx_figures.overlaps(path) == [] and xlsx_figures.missing(path) == []
    assert [(ws.title, *g) for ws in wb for g in doc_layout.line_gaps(ws, path.name)] == []
    assert customer_words.scan(root / "deliverables", root=root) == {}
    assert min(c.font.sz for ws in wb for row in ws.iter_rows() for c in row if c.value not in (None, "")) >= 10


def test_同じソースからは_別の言語の設定でも_同じバイトの本ができる(made, tmp_path):
    root, _, _ = made
    tools = pathlib.Path(program_list.__file__)
    r = subprocess.run([sys.executable, str(tools), "--root", str(root), "book", "--out", str(tmp_path / "x.xlsx")], capture_output=True, text=True,
                       env={**os.environ, "LANG": "C", "LC_ALL": "C", "PYTHONHASHSEED": "7"})
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "x.xlsx").read_bytes() == (root / program_list.BOOK).read_bytes()


def test_古い本は知らせ_納める前の確かめでは止める(tmp_path):
    root = project(tmp_path)
    assert tool(root, "write")[0] == 0
    assert tool(root, "check", "--book")[0] == 1                                          # 本が無い
    assert tool(root, "book")[0] == 0 and tool(root, "check", "--book")[0] == 0
    put(root, {"src/app/domain/order.py": '"""受注。"""\nLIMIT = 1\nMORE = 2\n'})
    assert tool(root, "write")[0] == 0
    code, out = tool(root, "check")
    assert code == 0 and "一覧より古い" in out
    assert tool(root, "check", "--book")[0] == 1


def test_文書や配った道具が増えただけでは_古いと言わない(tmp_path):
    """本の中身（ソースと試験）は変わらない。文書を作るたびに本が古くなると、知らせが読まれなくなる。"""
    root = project(tmp_path)
    assert tool(root, "write")[0] == 0 and tool(root, "book")[0] == 0
    put(root, {"deliverables/index.html": "<p>x</p>\n", "docs/figs/a.js": "1\n", "tests/tools/test_x.py": "x = 1\n", "tools/new.py": "x = 1\n", ".harness/lock.yaml": yaml.safe_dump({"files": {"tools/new.py": "x"}})})
    code, out = tool(root, "check", "--book")
    assert code == 0 and "古い" not in out, out


def test_仕上げの関数を通しても_行の高さは作った時のまま(tmp_path, monkeypatch):
    """改頁は作った高さで数えて入れる。後から行が伸びると、表が頁の境で割れ、図の上のリンクもずれる。"""
    import program_scan
    import render_forms
    from openpyxl import load_workbook
    before = {}
    finish = render_forms.finish_book
    monkeypatch.setattr(render_forms, "finish_book", lambda wb, lay: (before.update({(s.title, r): d.height for s in wb for r, d in s.row_dimensions.items()}), finish(wb, lay)))
    root = project(tmp_path)
    (root / program_list.BOOK).parent.mkdir(parents=True)
    program_list.make_book(program_scan.measure(root), root / program_list.BOOK)
    assert before
    after = {(s.title, r): d.height for s in load_workbook(root / program_list.BOOK) for r, d in s.row_dimensions.items()}
    assert {k: (v, after.get(k)) for k, v in before.items() if v and abs((after.get(k) or 0) - v) > 0.01} == {}


def test_集計の表は_本と一緒に出る(made):
    root, _, _ = made
    book = root / program_list.BOOK
    assert book.with_name(book.stem + "_規模.tsv").read_text(encoding="utf-8") == tool(root, "size")[1]


def test_3000_本の案件でも_一覧と集計が時間の内に出る(tmp_path):
    root = many(tmp_path, 3000, "f{}")
    assert tool(root, "write")[0] == 0
    total = tool(root, "size")[1].splitlines()[-1].split("\t")
    assert total[2] == "3000"


@pytest.mark.parametrize("name", ["あ" * 27, "a/b", "受注", "サマリ"])
def test_シートの名前にできない業務機能は_作る前に止める(tmp_path, name):
    root = project(tmp_path)
    data = yaml.safe_load((root / MAP).read_text(encoding="utf-8"))
    data["areas"][1]["name"] = name
    put(root, {MAP: yaml.safe_dump(data, allow_unicode=True, sort_keys=False)})
    code, out = tool(root, "write")
    assert code == 1 and "areas" in out and "シート" in out


def test_サマリの_10_本の表は_説明を省かず_見出しの行が上の表より高くない(tmp_path):
    """10 本の表には設計書の列が無い。番号を省くと、どの設計の物か分からなくなる。"""
    root = project(tmp_path)
    put(root, {"src/app/domain/big.py": '"""受注の大きな部品（MD-01）。"""\n' + "".join(f"X{i} = {i}\n" for i in range(90))})
    assert tool(root, "write")[0] == 0 and tool(root, "book")[0] == 0
    ws = load(root / program_list.BOOK)["サマリ"]
    heads = [r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == "業務機能"]
    assert len(heads) == 2 and ws.row_dimensions[heads[1]].height <= ws.row_dimensions[heads[0]].height
    assert ws.cell(heads[1] + 1, 6).value == "受注の大きな部品（MD-01）。"


@pytest.mark.parametrize("part, after", [
    ("説明", {"src/app/domain/order.py": '"""受注(MD-01)。別の決まり。"""\nLIMIT = 1\n'}),
    ("書くテーブル", {"src/app/adapter/persistence.py": '"""受注の保存。"""\nfrom app.application.order_app import run\n\nSAVE = "DELETE FROM orders"\n'}),
    ("呼び合い", {"src/app/adapter/persistence.py": '"""受注の保存。"""\nfrom app.domain.order import LIMIT\n\nSAVE = "INSERT INTO orders SELECT id FROM items"\n'}),
    ("分け方の業務機能の説明", {MAP: None}),
])
def test_行数が同じでも_本に出る中身が変われば_古いと知らせる(tmp_path, part, after):
    """一覧（TSV）には説明と呼び合いが無いので、一覧だけを比べると、古い本を見逃す。"""
    root = project(tmp_path)
    assert tool(root, "write")[0] == 0 and tool(root, "book")[0] == 0
    if MAP in after:
        plan = yaml.safe_load((root / MAP).read_text(encoding="utf-8"))
        plan["areas"][0]["about"] = "別の説明"
        after = {MAP: yaml.safe_dump(plan, allow_unicode=True)}
    put(root, after)
    code, out = tool(root, "check")
    assert code == 0 and "古い" in out, (part, out)
    assert tool(root, "check", "--book")[0] == 1
    assert tool(root, "book")[0] == 0 and tool(root, "check", "--book")[0] == 0


def words(path: pathlib.Path) -> str:
    return customer_words.text_of(path)


def test_本は客先に渡す物なので_開発の仕組みのファイルとソースの控えの番号を載せない(tmp_path):
    """.github と .devcontainer は、文字の一覧には残し、本からは外す。規模に数えていないので、合計は変わらない。"""
    root = project(tmp_path)
    plan = yaml.safe_load((root / MAP).read_text(encoding="utf-8"))
    plan["roots"] += [".github", ".devcontainer"]
    plan["files"].append({"glob": ["**"], "area": "common"})
    plan["kinds"].append({"glob": "**", "kind": "設定", "count": False})
    put(root, {MAP: yaml.safe_dump(plan, allow_unicode=True), ".github/workflows/build-loop.yml": "# 自動の検査\nname: x\n", ".devcontainer/setup.sh": "# 準備\necho 1\n"})
    commit(root)
    assert tool(root, "write")[0] == 0 and tool(root, "book")[0] == 0
    table, said = (root / program_list.TABLE).read_text(encoding="utf-8"), words(root / program_list.BOOK)
    assert ".github/workflows/build-loop.yml" in table and ".devcontainer/setup.sh" in table
    assert [x for x in ("build-loop", ".github", ".devcontainer", "setup.sh", "控え") if x in said] == []
    assert program_scan.measure(root)["commit"] not in said
    assert tool(root, "check", "--book")[0] == 0


@pytest.mark.parametrize("files", [{"src/app/domain/stock.py": '"""在庫。GitHub の PR で見る。"""\nX = 1\n'}, {"src/app/domain/stock.py": '"""在庫。tools/gen_ddl.py が作る。"""\nX = 1\n'},
                                   {"src/app/domain/Claude.py": '"""補助。"""\nX = 1\n'}], ids=["説明", "説明の中の道具の場所", "ファイルの名前"])
def test_社内の語が残る本は_納める前の確かめで止める(tmp_path, files):
    """ふだんの check は知らせるだけ。--book（納める前）は、本の全部の字を見て止める。"""
    root = project(tmp_path)
    put(root, files)
    assert tool(root, "write")[0] == 0 and tool(root, "book")[0] == 0
    assert tool(root, "check")[0] == 0
    code, out = tool(root, "check", "--book")
    assert code == 1 and "本に社内の語が残っている" in out and next(iter(files)) in out, out


def test_読み方に_全部のソースの内訳と_数えられない試験の本数が出る(tmp_path):
    root = project(tmp_path)
    put(root, {"src/app/domain/Credit.java": "class Credit {}\n", "src/web/internal/Orders.test.tsx": "it(title, () => {});\n"})
    assert tool(root, "write")[0] == 0 and tool(root, "book")[0] == 0
    rows = {r[0]: r[1] for r in load(root / program_list.BOOK)["読み方"].iter_rows(min_row=3, max_col=2, values_only=True)}
    assert "全部のソース 13 本 ＝ 実コード 6 ＋ 試験 4 ＋ 自動で作った物 1 ＋ 数えられない 1 ＋ 外すと決めた物 1" in rows["全部のソースの内訳"]
    assert "空のフォルダを残すための印 1" in rows["全部のソースの内訳"]
    assert "数えられない試験 1 本" in rows["数えていないファイル"] and "Orders.test.tsx" in rows["数えていないファイル"]


def test_本の置き場所は_文書の目録の番号と名前から決まる(tmp_path):
    """目録の文書として、ほかの成果物と同じ決まりの場所に置く。"""
    import deliverable_paths
    doc = next(d for d in yaml.safe_load((pathlib.Path(program_list.__file__).parents[1] / "docs/documents.yaml").read_text(encoding="utf-8"))["documents"] if d["id"] == "DOC-B10")
    assert doc["name"] == "プログラム一覧" and doc["xlsx"] == "programs"
    assert program_list.BOOK == "deliverables/" + deliverable_paths.doc_file(doc, "xlsx")


def test_文書一式には_できている本を載せるだけで_ソースの読み手を走らせない(tmp_path, monkeypatch):
    """読み手は案件が書く物なので、走らせるのは program_list.py だけにする（人がいない間の承認の照らしは、その道具で掛かる）。"""
    import program_scan
    import render
    root, out = project(tmp_path), tmp_path / "deliverables"
    doc = {"id": "DOC-B10", "name": "プログラム一覧", "stage": "運用保守", "phase": "実装", "file_name": "プログラム一覧", "formats": ["xlsx"], "xlsx": "programs", "purpose": "規模を示す。",
           "parts": [{"part": "1", "name": "一覧", "expects": [MAP]}]}
    put(root, {"docs/documents.yaml": yaml.safe_dump({"documents": [doc]}, allow_unicode=True), "project.yaml": "project: {name: 試し, business: main}\n"})
    assert tool(root, "book")[0] == 0
    book, name = root / program_list.BOOK, program_list.BOOK.removeprefix("deliverables/")
    monkeypatch.setattr(program_scan, "measure", lambda *a, **k: pytest.fail("読み手を走らせた"))
    put(root, {"docs/00-project/tailoring.yaml": yaml.safe_dump({"items": [{"doc": "DOC-B10", "create": "作成する", "reason": "保守に渡す", "decided_on": "2028-04-01"}]}, allow_unicode=True)})
    res = render.render(root, out, today="2028-04-01")
    assert res["errors"] == [] and dict(res["documents"])["DOC-B10"] == [name], res["warnings"]
    assert book.is_file() and book.with_name(book.stem + "_規模.tsv").is_file()          # 古い生成物として消さない
    assert [x for x in render.check(root, out) if "B10" in x] == []
    monkeypatch.undo()
    assert tool(root, "write")[0] == 0
    assert tool(root, "check", "--book")[0] == 0, tool(root, "check", "--book")[1]         # 文書一式の側が書く印を足しても、指紋が読める
    book.unlink()
    res = render.render(root, out, today="2028-04-01")
    assert any("DOC-B10" in w and "program_list.py book" in w for w in res["warnings"]), "無い本は、作り方を知らせる"
