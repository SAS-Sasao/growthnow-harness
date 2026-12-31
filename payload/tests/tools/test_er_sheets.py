"""ER 図の Excel のシート: 主題領域ごとの図と表（エンティティ一覧・テーブル一覧）と、テーブル定義書の「ER 図」のシート。"""
import io
import re

import pytest
import yaml
from openpyxl import load_workbook

import design_books as DB
import render
import xlsx_figures as XF
from test_design_books import DESIGN
from test_render import make

DM_YAML = """
    areas:
      - {id: DA-01, name: 取引先, kind: マスタ}
      - {id: DA-04, name: 受注, kind: トランザクション}
    items:
      - {id: CE-003, name: 医療機関, area: DA-01}
      - {id: CE-010, name: 受注, area: DA-04}
"""


def _files():
    files = dict(DESIGN)
    files["docs/01-requirements/03-system/data-model.yaml"] = DM_YAML
    for n, c in (("001", "CE-010"), ("002", "CE-003")):
        k = f"specs/design/main/entities/EN-{n}.yaml"
        files[k] = files[k].replace(f"id: EN-{n}\n", f"id: EN-{n}\n        concept: {c}\n")
    return files


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    root = make(tmp_path_factory.mktemp("er"), _files())
    o = root / "deliverables"
    render.render(root, o, office_fit="off")
    assert render.check(root, o) == []
    return o


def _book(out, doc):
    return next(p for p in out.rglob("*.xlsx") if p.name.startswith(doc))


def _table(ws, first="No."):
    """見出しの行が first で始まる表の (見出しの行, 見出し, 行…)。"""
    head = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == first)
    cols = [c.value for c in ws[head] if c.value]
    rows = []
    for r in range(head + 1, ws.max_row + 1):
        if not str(ws.cell(r, 1).value or "").isdigit():
            break
        rows.append([ws.cell(r, j + 1).value for j in range(len(cols))])
    return head, cols, rows


@pytest.mark.parametrize("doc,noun", [("DOC-D17", "論理 ER 図"), ("DOC-D19", "物理 ER 図")])
def test_一覧は主題領域ごとに図と表のシートを持ち_今の表も残す(out, doc, noun):
    p = _book(out, doc)
    wb = load_workbook(p)
    names = [n for n in wb.sheetnames if re.match(r"\d+\.", n)]
    assert names[:2] == [f"1.{noun} 取引先", f"2.{noun} 受注"]
    assert names[2:] == (["3.関連の一覧", "4.エンティティ一覧"] if doc == "DOC-D17" else ["3.テーブル一覧"])
    assert DB.toc_mismatches(p) == []
    ws = wb[names[1]]
    head, cols, rows = _table(ws)
    assert cols == ["No.", "エンティティ" if doc == "DOC-D17" else "テーブル", "指す先", "多重度", "属性" if doc == "DOC-D17" else "列", "必須", "線"]
    assert len(rows) == 1 and rows[0][3] == "0 以上　対　1" and rows[0][5] == "○" and rows[0][6] == "破線（参照）"
    assert [b.id for b in ws.row_breaks.brk] == [head - 1]                 # 図と表の間で頁を変える
    assert ws.page_setup.orientation == "landscape" and int(ws.page_setup.paperSize) == 8
    assert "受注" in ws["A2"].value and "下の表" in ws["A2"].value


def test_テーブル定義書は全冊に_ER_図のシートを持ち_相手の定義書と列の行へ飛べる(out):
    wb = load_workbook(_book(out, "EN-001"))
    assert [n for n in wb.sheetnames if re.match(r"\d+\.", n)] == ["1.概要", "2.列", "3.ER 図", "4.状態の遷移", "5.使う機能"]
    ws = wb["3.ER 図"]
    head, cols, rows = _table(ws)
    assert cols == ["No.", "相手のテーブル", "向き", "多重度", "このテーブルの列", "相手の列", "線"]
    assert rows == [["1", "医療機関\ncustomers", "参照する", "0 以上　対　1", "医療機関\ncustomer_code", "医療機関コード\ncustomer_code", "破線（参照）"]]
    assert ws.cell(head + 1, 2).hyperlink.target == "EN-002_医療機関.xlsx"
    loc = ws.cell(head + 1, 5).hyperlink.location
    sheet, cell = loc.split("!")
    assert wb[sheet.strip("'")][cell].value == "customer_code"
    ws = load_workbook(_book(out, "EN-002"))["3.ER 図"]
    _, _, rows = _table(ws)
    assert rows[0][1:4] == ["受注\norders", "参照される", "1　対　0 以上"]


def test_図と名の付くシートに図が無ければ知らせる(out, tmp_path):
    from openpyxl import Workbook
    if XF.anchors(_book(out, "DOC-D17")).get("1.論理 ER 図 取引先"):       # 字体のある環境だけ画像が入る
        for doc in ("DOC-D17", "DOC-D19", "EN-001", "EN-002"):
            assert XF.missing(_book(out, doc)) == []
    wb = Workbook()
    wb.active.title = "1.ER 図"
    wb.create_sheet("2.列")
    wb.save(tmp_path / "a.xlsx")
    assert XF.missing(tmp_path / "a.xlsx") == ["1.ER 図"]


def test_図は表にかぶらない(out):
    for doc in ("DOC-D17", "DOC-D19", "EN-001"):
        assert XF.overlaps(_book(out, doc)) == []


def test_つながりの無いテーブルの_ER_図のシートは_無いことを書く(tmp_path):
    files = _files()
    files["specs/design/main/entities/EN-003.yaml"] = """
        id: EN-003
        name: 税区分
        table: tax_type
        attributes:
          - {name: 税区分コード, column: tax_type_code, type: string(2), pk: true}
    """
    root = make(tmp_path, files)
    render.render(root, root / "deliverables", office_fit="off")
    ws = load_workbook(next((root / "deliverables").rglob("EN-003*.xlsx")))["3.ER 図"]
    vals = [str(c.value) for r in ws.iter_rows() for c in r if c.value]
    assert any("つながるテーブルは無い" in v for v in vals)


def test_spec_check_は_ER_図の欄の形を見る(tmp_path):
    import spec_check
    files = _files()
    k = "specs/design/main/entities/EN-001.yaml"
    files[k] = files[k].replace("fk: EN-002.customer_code", "fk: EN-002.customer_code, at_least_one: true")
    cr = next((x for x in files if x.endswith("crud.yaml")), "docs/02-design/04-data/crud.yaml")
    d = yaml.safe_load(files.get(cr) or "items: []") or {}
    d["er_layout"] = [{"area": "DA-04", "columns": [["EN-001", "EN-777"]]}]
    files[cr] = yaml.safe_dump(d, allow_unicode=True)
    rep = spec_check.run(make(tmp_path, files), None, False)
    msgs = [i["msg"] for i in rep.items if i["code"] == "D14"]
    assert any("EN-777" in x for x in msgs) and any("at_least_one" in x and "根拠" in x for x in msgs)


def test_図を何枚かに分けたときは_どの図にも番号の行があり_番号の行から頁が変わる():
    """表の「図」の列（1/2 など）から図を引けるように、図の上に同じ番号を書く。"""
    import er_diagram as ER
    import er_sheets as ES
    from test_er_diagram import many
    m = many(40, per=40)
    pages = ER.area_pages(m, "DA-01", physical=True)
    assert len(pages) > 1
    bk = DB.Book("テーブル一覧", [], [], "")
    assert ES.area_sheets(bk, m, "tables", "")
    ws = bk.wb[bk.wb.sheetnames[1]]
    caps = [r for r in range(1, ws.max_row + 1) if str(ws.cell(r, 1).value or "").startswith("図 ")]
    assert [ws.cell(r, 1).value for r in caps] == [f"図 {p.no}/{p.of}" for p in pages]
    head, cols, rows = _table(ws)
    assert {f"図 {r[cols.index('図')]}" for r in rows} <= {ws.cell(r, 1).value for r in caps}
    nm = lambda i: f"{m.entity(i)['name']}\n{m.entity(i)['table']}"             # noqa: E731
    drew = {(nm(ln["rel"].child), nm(ln["rel"].parent), "・".join(a["name"] for a in ln["rel"].attrs)): f"{p.no}/{p.of}" for p in pages for ln in p.lines}
    assert len(drew) == len(rows) and [r[-1] for r in rows] == [drew[(r[1], r[2], r[4].split("\n")[0])] for r in rows]   # 行ごとに、その線を描いた図
    assert [b.id for b in ws.row_breaks.brk if b.id < head] == [r - 1 for r in caps[1:]] + [head - 1]   # 表の途中の改頁は下の試験で見る
    if ws._images:                                                          # 画像は番号のすぐ下から
        assert [i.anchor for i in ws._images] == [f"A{r + 1}" for r in caps]


def test_テーブル定義書の図を分けたときも_表に図の番号の列がある():
    import er_diagram as ER
    import er_sheets as ES
    from test_er_diagram import ent, fk, model
    m = model([ent(1)] + [ent(n, fk(1)) for n in range(2, 40)])
    pages = ER.star_pages(m, "EN-001")
    assert len(pages) > 1
    bk = DB.Book("テーブル定義書", [], [], "")
    ES.entity_sheet(bk, m, m.entity("EN-001"), "2.列", "")
    head, cols, rows = _table(bk.wb[bk.wb.sheetnames[1]])
    assert cols[-1] == "図" and len(rows) == 38
    drew = {f"{m.entity(ln['rel'].child)['name']}\n{m.entity(ln['rel'].child)['table']}": f"{p.no}/{p.of}" for p in pages for ln in p.lines}
    assert {r[-1] for r in rows} == set(drew.values()) and [r[-1] for r in rows] == [drew[r[1]] for r in rows]   # 行ごとに、その線を描いた図


@pytest.mark.parametrize("paper,size", [("A3", 420), ("A4", 297)])
def test_いちばん幅の広い図でも_右の端の列までが_1_頁の幅に入る(paper, size):
    """Excel は列の境で頁を分ける。図の右の端がかかる列が紙からはみ出すと、その列ごと次の頁へ送られて図が切れる。"""
    import er_diagram as ER
    import er_sheets as ES
    from openpyxl.utils import get_column_letter
    from test_er_diagram import many
    m = many(12)
    for made in ("area", "star"):
        bk = DB.Book("テーブル一覧", [], [], "")
        ES.area_sheets(bk, m, "tables", "") if made == "area" else ES.entity_sheet(bk, m, m.entity("EN-001"), "2.列", "")
        ws = bk.wb[bk.wb.sheetnames[1]]
        ES.page_setup(ws, ER.SCALE, paper)
        g = ws.page_margins
        room = (size / 25.4 - g.left - g.right) * 96 / (ER.SCALE / 100)
        for digit in (7, 8):                                                # 数字 1 字の幅は、本の字体で 7 か 8 px
            x = k = 0
            while x < {"A3": ER.A3, "A4": ER.A4}[paper][0]:
                k += 1
                d = ws.column_dimensions
                w = d[get_column_letter(k)].width if get_column_letter(k) in d else 8.43
                x += int(w * digit + 5)
            assert x <= room, (made, paper, digit, x, room)


def _last_page_rows(ws, head, last, room):
    """表の最後の頁に、データの行が何行のるか。行の高さと改頁から、Excel と同じ順に上から詰めて数える。"""
    brk = {b.id for b in ws.row_breaks.brk}
    h = lambda r: ws.row_dimensions[r].height or 15.0                       # noqa: E731
    used, n = h(head), 0
    for r in range(head + 1, ws.max_row + 1):
        if r - 1 in brk or used + h(r) > room:
            used, n = h(head), 0                                            # 見出しの行は頁ごとに刷る
        used += h(r)
        n += r <= last
    return n


def test_表の下の注だけの頁を作らない():
    """表がちょうど 1 頁に入りきると、下の注だけが次の頁へ送られる。表の最後の行を何行か一緒に送る。"""
    import er_diagram as ER
    import er_sheets as ES
    from test_er_diagram import ent, fk, model
    pages = ER.star_pages(model([ent(1), ent(2, fk(1))]), "EN-001")
    pages[0].paper = "A3"
    got = {}
    for n in range(20, 80):
        bk = DB.Book("テーブル一覧", [], [], "")
        ES._sheet(bk, "表", "", pages, ES._cols("テーブル", "列"), [[str(k), "名前\nname", "名前\nname", "0 以上　対　1", "列\ncol", "○", "破線（参照）"] for k in range(1, n + 1)],
                  "多重度は「テーブル 対 指す先」。テーブルと列は、上が論理名、下が物理名。", "")
        ws = bk.wb[bk.wb.sheetnames[-1]]
        head, _, rows = _table(ws)
        for gap in (0, 15, 30):                                             # Excel の行の高さのわずかな差
            got[(n, gap)] = _last_page_rows(ws, head, head + len(rows), (841.9 - 72) / (ER.print_scale(pages[0]) / 100) - gap)
    assert {k: v for k, v in got.items() if v < 1} == {}


def _own_column_links(ws, m, eid):
    """「ER 図」のシートの「このテーブルの列」の (行き先の列の名前, 書いてある列の名前) の組。行き先は、列の表（5 行目から）の行の番号で引く。"""
    import data_std
    attrs = data_std.physical_attributes(m.entity(eid), data_std.load_standard())
    head, cols, rows = _table(ws)
    out = []
    for i in range(len(rows)):
        c = ws.cell(head + 1 + i, cols.index("このテーブルの列") + 1)
        at = c.hyperlink and c.hyperlink.location
        out.append((attrs[int(at.rsplit("!B", 1)[1]) - 5]["column"] if at else None, str(c.value or "").split("\n")[-1]))
    return out


def test_どの定義書でも_このテーブルの列のリンクは_その列の行へ飛ぶ(out):
    """列の行の番号の対応は定義書ごとに作る（1 冊目の対応を使い回すと、2 冊目より後のリンクが消える）。"""
    for eid, col in (("EN-001", "customer_code"), ("EN-002", "customer_code")):
        wb = load_workbook(_book(out, eid))
        ws = wb["3.ER 図"]
        head, _, _ = _table(ws)
        sheet, cell = ws.cell(head + 1, 5).hyperlink.location.split("!")
        assert wb[sheet.strip("'")][cell].value == col, eid


def test_続けて作る定義書でも_列の行の対応は_そのテーブルの物():
    import er_sheets as ES
    from test_er_diagram import ent, fk, model, plain
    m = model([ent(1, plain(1), plain(2)), ent(2, plain(3), fk(1)), ent(3, fk(2), fk(1))])
    bk = DB.Book("テーブル定義書", [], [], "")
    for eid in ("EN-001", "EN-002", "EN-003"):
        ES.entity_sheet(bk, m, m.entity(eid), "2.列", "")
        got = _own_column_links(bk.wb[bk.wb.sheetnames[-1]], m, eid)
        assert got and all(a == b for a, b in got), (eid, got)


@pytest.mark.parametrize("ref", ["EN-001.nocol", "EN-001.created_at", "EN-001"])
def test_指す先の列が無い外部キーで_関係の無い列の行へリンクしない(ref):
    import er_sheets as ES
    from test_er_diagram import ent, fk, model
    bad = {"name": "相手", "column": "other_no", "type": "string(20)", "fk": ref}
    m = model([ent(1), ent(2, bad), ent(3, fk(1))])
    bk = DB.Book("テーブル定義書", [], [], "")
    ES.entity_sheet(bk, m, m.entity("EN-001"), "2.列", "")
    got = _own_column_links(bk.wb[bk.wb.sheetnames[-1]], m, "EN-001")
    assert len(got) == 2 and all(a in (None, b) for a, b in got), got
    assert ("ledger_1_no", "ledger_1_no") in got                                            # 列がある方のリンクは残る


def _words(ws):
    return "".join(str(c.value) for r in ws.iter_rows() for c in r if c.value).replace("\n", "")


@pytest.mark.parametrize("view", ["relations", "tables"])
def test_指す先が全部定義なしのとき_つながりは無いと言い切らない(view):
    import er_sheets as ES
    from test_er_diagram import ent, fk, model
    m = model([ent(1, fk(9, name="消えた相手"), fk(8, name="別の相手")), ent(2)])
    bk = DB.Book("一覧", [], [], "")
    assert ES.area_sheets(bk, m, view, "")
    ES.entity_sheet(bk, m, m.entity("EN-001"), "2.列", "")
    for name in bk.wb.sheetnames[1:]:
        said = _words(bk.wb[name])
        assert "定義なし" in said and "2 件" in said and "つながりは無い" not in said and "テーブルは無い" not in said, (name, said)
    bk = DB.Book("一覧", [], [], "")
    ES.entity_sheet(bk, m, m.entity("EN-002"), "2.列", "")                                  # 外部キーの無いテーブルは、今までどおり
    said = _words(bk.wb[bk.wb.sheetnames[-1]])
    assert "つながるテーブルは無い" in said and "定義なし" not in said


@pytest.mark.parametrize("view", ["relations", "tables"])
def test_一部の指す先が定義なしのときは_図の下の注に件数を書く(view):
    import er_sheets as ES
    from test_er_diagram import ent, fk, model
    m = model([ent(1), ent(2, fk(1), fk(9, name="消えた相手"))])
    bk = DB.Book("一覧", [], [], "")
    ES.area_sheets(bk, m, view, "")
    ES.entity_sheet(bk, m, m.entity("EN-002"), "2.列", "")
    for name in bk.wb.sheetnames[1:]:
        assert "（定義なし）の外部キー 1 件は、図と表に出していない" in _words(bk.wb[name]), name
    bk = DB.Book("一覧", [], [], "")
    ES.area_sheets(bk, model([ent(1), ent(2, fk(1))]), view, "")
    assert "定義なし" not in _words(bk.wb[bk.wb.sheetnames[-1]])


@pytest.mark.parametrize("made", ["area", "star"])
def test_図を分けたシートには_頁ごとの画像を順に貼る(monkeypatch, made):
    import er_diagram as ER
    import er_sheets as ES
    from PIL import Image
    from test_er_diagram import ent, fk, many, model

    def png(page):   # 頁の番号を画像の幅にした、頁ごとに違う画像（字体の無い環境でも見られる）
        b = io.BytesIO()
        Image.new("RGB", (page.no, 1)).save(b, "PNG")
        return b.getvalue()
    monkeypatch.setattr(ER, "png", png)
    bk = DB.Book("テーブル一覧", [], [], "")
    if made == "area":
        m = many(40, per=40)
        pages = ER.area_pages(m, "DA-01", physical=True)
        ES.area_sheets(bk, m, "tables", "")
    else:
        m = model([ent(1)] + [ent(n, fk(1)) for n in range(2, 40)])
        pages = ER.star_pages(m, "EN-001")
        ES.entity_sheet(bk, m, m.entity("EN-001"), "2.列", "")
    assert len(pages) > 1
    assert [i.ref.getvalue() for i in bk.wb[bk.wb.sheetnames[1]]._images] == [png(p) for p in pages]
