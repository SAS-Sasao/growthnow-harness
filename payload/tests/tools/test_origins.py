"""「出典と生成」に、この文書の項目が、どの要件・どの問合せで決まったかを出す（554）。

1 行 = 項目 1 つ × 決めた所 1 つ。番号だけにせず概要を添える。概要の無い問合せは「概要なし」（問いの文を代わりにしない）。
社内のみの問合せ（answer_by: 内部）は客先の本に出さない。紐づけの無い項目は「紐づけなし」と、使う機能を示す。
Excel は業務ごとの基本設計書とシステム要件定義書、HTML は同じ 2 種の文書の頁の末尾（閉じておき、印刷では開く）。"""
import copy
import os
import pathlib
import shutil
import subprocess
import sys

import pytest
import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "tools"))
import design_books as DB  # noqa: E402
import origins as OR  # noqa: E402
import req_sheet  # noqa: E402
from test_visual_check import _chromium  # noqa: E402

BUSINESS = {
    "processes": [{"id": "BP-05", "name": "締め・請求", "inquiry": ["INQ-002"]}],
    "items": [{"id": "BR-014", "title": "締めて請求書を発行する", "process": "BP-05"}],
}
REQUIREMENTS = {
    "items": [{"id": "FN-025", "name": "締め", "kind": "機能", "br": ["BR-014"], "inquiry": ["INQ-003", "INQ-004", "INQ-900"],
               "description": "締め日に請求対象を区切る。残りは次の締めに回す"}],
    "screens": [{"id": "SC-12", "name": "締めの確認", "purpose": "締めの結果を確かめる。取り消せる", "functions": ["FN-025"], "inquiry": []}],
}
INQUIRIES = {"items": [
    {"id": "INQ-002", "status": "反映済", "question": "締め日はいつですか", "summary": "締め日は医療機関ごとに持つ",
     "answer": {"text": "はい", "answered_on": "2027-04-16"}},
    {"id": "INQ-003", "status": "仮置き", "question": "土曜はどうしますか", "summary": "土曜なら 17 時から締める",
     "answer": {"text": "A", "answered_on": "2026-12-24"}},
    {"id": "INQ-004", "status": "下書き", "question": "問いの文は概要の代わりにしない", "answer": {}},
    {"id": "INQ-900", "status": "回答済", "answer_by": "内部", "question": "社内の問い", "summary": "社内だけの概要",
     "answer": {"text": "はい", "answered_on": "2027-01-05"}},
]}


def _root(tmp_path, inquiries=INQUIRIES) -> pathlib.Path:
    root = tmp_path / "p"
    for rel, data in {"docs/01-requirements/02-business/business-requirements.yaml": BUSINESS,
                      "docs/01-requirements/03-system/functional-requirements.yaml": REQUIREMENTS,
                      "docs/01-requirements/shared/inquiries.yaml": inquiries}.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return root


def _data(inquiries=INQUIRIES) -> dict:
    return {"business-requirements": copy.deepcopy(BUSINESS), "functional-requirements": copy.deepcopy(REQUIREMENTS),
            "inquiries": copy.deepcopy(inquiries)}


def _rows(ws) -> list[list[str]]:
    """「どこで決まったか」の表の見出しより下の行。"""
    head = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == "この文書の章")
    return [[str(ws.cell(r, c).value or "") for c in range(1, 7)] for r in range(head + 1, ws.max_row + 1)]


def _requirements_sheet(tmp_path, data=None):
    openpyxl = pytest.importorskip("openpyxl")
    out = tmp_path / "r02.xlsx"
    req_sheet.build(data or _data(), out, "2027-01-01")
    return openpyxl.load_workbook(out)["出典と生成"]


# ---------------------------------------------------------------- 行の中身
def test_システム要件定義書は_項目ごとに_要件と問合せを_1_行ずつ出す(tmp_path):
    ws = _requirements_sheet(tmp_path)
    assert [ws.cell(1, 1).value, ws.cell(3, 1).value] == ["出典", "更新日: 2027-01-01。"]     # 今の 3 行は残す
    texts = [str(ws.cell(r, 1).value or "") for r in range(1, 8)]
    assert "どこで決まったか" in texts
    assert [t for t in texts if t.startswith("この文書の項目 2 件が、どの要件・どの問合せで決まったかを示す。")]
    head = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == "この文書の章")
    assert [ws.cell(head, c).value for c in range(1, 7)] == ["この文書の章", "項目", "決まった所", "ID", "概要", "決まった日"]
    rows = _rows(ws)
    fn = [r for r in rows if r[1] == "締め"]
    assert [r[3] for r in fn] == ["BR-014", "INQ-003", "INQ-004"]
    assert fn[0][2:] == ["業務要件定義書\n3-1 業務要件", "BR-014", "締めて請求書を発行する", "—"]
    assert fn[1][2:] == ["問合せ一覧", "INQ-003", "土曜なら 17 時から締める", "2026-12-24\n（仮置き。回答待ち）"]
    assert fn[2][4:] == ["概要なし", "回答待ち"]
    assert {r[0] for r in fn} == {"機能要件"}


def test_社内のみの問合せは_客先の本に出さない(tmp_path):
    ws = _requirements_sheet(tmp_path)
    cells = "\n".join(str(c.value or "") for row in ws.iter_rows() for c in row)
    assert "INQ-900" not in cells and "社内だけの概要" not in cells
    html = OR.html(OR.requirement_items(_data()))
    assert "INQ-900" not in html and "社内だけの概要" not in html


def test_問いの文は概要の代わりにしない(tmp_path):
    cells = "\n".join(str(c.value or "") for row in _requirements_sheet(tmp_path).iter_rows() for c in row)
    assert "問いの文は概要の代わりにしない" not in cells


def test_紐づけの無い項目は_紐づけなしと使う機能を出す(tmp_path):
    ws = _requirements_sheet(tmp_path)
    sc = [r for r in _rows(ws) if r[1] == "締めの確認"]
    assert sc == [["画面一覧", "締めの確認", "紐づけなし", "—", "使う機能: 締め", "—"]]
    lead = "\n".join(str(ws.cell(r, 1).value or "") for r in range(1, 8)).replace("\n", "")
    assert "要件・問合せに直接ひも付かない項目は 1 件（画面一覧）で、「紐づけなし」と書き、使う機能を示す。" in lead


# ---------------------------------------------------------------- 形
def test_項目の列は全部の行に書き_2_行目からは薄い字_紙は横(tmp_path):
    import doc_layout as DL
    import doc_style as ST
    ws = _requirements_sheet(tmp_path)
    head = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == "この文書の章")
    first, second = ws.cell(head + 1, 2), ws.cell(head + 2, 2)
    assert first.value == second.value == "締め" and first.font.b and not second.font.b
    assert ST.is_repeat(second) and ST.is_repeat(ws.cell(head + 2, 1)) and not ST.is_repeat(first)
    assert ws.page_setup.orientation == "landscape"
    assert {ws.cell(head + 1, c).alignment.vertical for c in range(1, 7)} == {"center"}     # 見本は、升の字を縦の中央に置く
    assert ws.print_title_rows.replace("$", "") == f"{head}:{head}"
    assert ws.auto_filter.ref.startswith(f"A{head}:F")
    assert DL.line_gaps(ws) == []


def test_出典の表は_見本と同じ大きさで紙に出る(tmp_path):
    """了承した見本は、1 単位 = 7px の本で列の幅 15・27・21・12・64・22、余白 左右 0.5・上 0.55・下 0.8、下に「頁 / 全頁」。
    本の標準の字（10pt）は 1 単位が 10px なので、同じ数を置くと紙が 1.4 倍に広がり、字が 0.6 倍に縮んで読めない。紙の上の幅（画素）で見る。"""
    import doc_layout as DL
    ws = _requirements_sheet(tmp_path)
    digit = max(1, round(DL.DIGIT_EM * ws.parent._fonts[0].sz * 96 / 72))
    widths = DL.col_widths(ws)
    # 見本を実物の Excel で印刷して測った列の幅は、w × 7 + 5 px
    assert [widths[c] * digit for c in range(1, 7)] == pytest.approx([w * 7 + 5 for w in (15, 27, 21, 12, 64, 22)], abs=1)
    head = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == "この文書の章")
    assert [ws.cell(head, c).alignment.horizontal for c in range(1, 7)] == ["center"] * 6       # 見出しの行は中央
    m = ws.page_margins
    assert (m.left, m.right, m.top, m.bottom) == (0.5, 0.5, 0.55, 0.8)
    assert ws.oddFooter.center.text == "&P / &N"


def test_表の無い本の出典は_今までどおり縦の_3_行():
    openpyxl = pytest.importorskip("openpyxl")
    import render_forms
    wb = openpyxl.Workbook()
    ws = render_forms.source_sheet(wb, "本表は試しである。", {"date": "2027-01-01", "revisions": None})
    assert ws.max_row == 3 and ws.page_setup.orientation == "portrait"


# ---------------------------------------------------------------- 業務ごとの基本設計書
def test_基本設計書の項目は_業務の全体と_機能と_画面と_データ(tmp_path):
    m = DB.Model(_root(tmp_path))
    g = {"id": "BP-05", "bp": "BP-05", "name": "締め・請求", "functions": ["FN-025"], "screens": ["SC-12"],
         "reports": [], "batches": [], "interfaces": []}
    labels = {"業務の概要": "2. 業務の概要", "機能": "4. 機能", "画面": "6. 画面", "データ": "10. データ"}
    items = OR.design_items(m, g, labels, [("請求ヘッダ", {"FN-025": "CR"})])
    got = [(chapter, name, [r[1] for r in rows]) for chapter, name, rows in items]
    assert got == [("2. 業務の概要", "締め・請求（業務の全体）", ["BR-014", "INQ-002"]),
                   ("4. 機能", "締め", ["FN-025", "BR-014", "INQ-003", "INQ-004"]),
                   ("6. 画面", "締めの確認", ["SC-12"]),
                   ("10. データ", "請求ヘッダ", ["—"])]
    assert items[1][2][0] == ("システム要件定義書\n機能要件", "FN-025", "締め日に請求対象を区切る", "—")
    assert items[2][2][0] == ("システム要件定義書\n画面一覧", "SC-12", "締めの結果を確かめる", "—")
    assert items[3][2][0] == ("紐づけなし", "—", "使う機能: 締め", "—")


# ---------------------------------------------------------------- HTML
def test_HTML_の表は閉じておき_印刷では開く():
    html = OR.html(OR.requirement_items(_data()))
    assert html.startswith("<details") and "<details open" not in html and "どこで決まったか" in html
    assert "INQ-003" in html and "概要なし" in html
    import render
    assert "beforeprint" in render.JS and "details.origins" in render.JS


def test_HTML_の表の章と決まった所と日付は_字の途中で折り返さない():
    """幅の割り付けに任せると、日付が「2027-03-」と「19」に割れ、決まった所が 4 行になった。原本の改行の所だけで折る。"""
    h = OR.html(OR.requirement_items(_data()))
    for head in ("この文書の章", "決まった所", "決まった日"):
        cells = [c for c in h.split("<td ")[1:] if f'data-label="{head}"' in c]
        assert cells and all("c-short" in c.split(">", 1)[0] for c in cells), head


def test_HTML_の頁に足すのは_システム要件定義書と基本設計書だけ():
    assert OR.on_page({"xlsx": "req"}) and OR.on_page({"each": {"of": "businesses"}})
    assert not OR.on_page({"xlsx": "design"}) and not OR.on_page({"each": {"of": "functions"}}) and not OR.on_page({})


def test_システム要件定義書の頁は_末尾に表を足す():
    import render
    d = {"id": "DOC-R02", "name": "システム要件定義書", "xlsx": "req", "parts": []}
    page = render.document_html(d, {}, {}, set(), {}, "v1", "2027-01-01", data=_data(), revs=[])
    assert page.index('id="revisions"') < page.index('<details class="origins"')
    assert "INQ-003" in page and "INQ-900" not in page
    other = render.document_html({"id": "DOC-R04", "name": "データモデル", "parts": []}, {}, {}, set(), {}, "v1", "2027-01-01", data=_data())
    assert "origins" not in other


# ---------------------------------------------------------------- 概要の欄
def test_概要の欄は_文書の問合せの表に列を足さない():
    import render
    text = render.body_html("docs/01-requirements/shared/inquiries.yaml", copy.deepcopy(INQUIRIES))
    assert "締め日は医療機関ごとに持つ" not in text and "記載概要" not in text


def test_概要の足し忘れは検査が知らせる(tmp_path):
    import spec_check as SC
    gaps = SC.inquiry_summary_gaps(INQUIRIES["items"])
    assert gaps == ["INQ-004"]                                     # 社内のみの行は見ない
    assert SC.inquiry_summary_gaps([{**r, "summary": "x"} for r in INQUIRIES["items"]]) == []


def test_業務ごとの本と_業務の一覧にも_社内のみの問合せを出さない(tmp_path):
    """社内のみの問合せが業務にも機能にもひも付いていても、設計の本（Excel の行）と業務の一覧の頁のどちらにも、番号も概要も出ない。"""
    business = copy.deepcopy(BUSINESS)
    business["processes"][0]["inquiry"] = ["INQ-002", "INQ-900"]
    root = _root(tmp_path)
    (root / "docs/01-requirements/02-business/business-requirements.yaml").write_text(
        yaml.safe_dump(business, allow_unicode=True), encoding="utf-8")
    m = DB.Model(root)
    g = {"id": "BP-05", "bp": "BP-05", "name": "締め・請求", "functions": ["FN-025"], "screens": ["SC-12"],
         "reports": [], "batches": [], "interfaces": []}
    for items in (OR.design_items(m, g, {}, []), OR.business_list_items(m, [g], "1. 業務の一覧")):
        text = repr(items)
        assert "INQ-002" in text and "INQ-900" not in text and "社内だけの概要" not in text


def test_出典の道具は_読み込むだけでは名前の決まりが要らず_表を作るときに無ければ何が無いかを知らせる(tmp_path):
    """古い版の案件を同期する途中は、新しい道具があって templates/standards/naming.yaml がまだ無い。成果物を移すだけの道具
    （deliverable_paths.py migrate）は様式の道具を読み込むので、読み込むだけで落ちると同期が止まる。"""
    here = pathlib.Path(__file__).resolve().parents[2]
    shutil.copytree(here / "tools", tmp_path / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(here / "templates", tmp_path / "templates", ignore=shutil.ignore_patterns("blank", "naming.yaml"))
    run = lambda code: subprocess.run([sys.executable, "-c", code], cwd=tmp_path / "tools", capture_output=True, text=True,  # noqa: E731
                                      encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    r = run("import render_forms, origins")
    assert r.returncode == 0, r.stderr[-800:]
    r = run("import origins; origins.Sources()")
    assert r.returncode != 0 and "Traceback" not in r.stderr
    assert "出典の表" in r.stderr and "naming.yaml が無い" in r.stderr


# ---------------------------------------------------------------- 問合せの側の「反映先」（reflected_to）も引く
def _with(*extra):
    return {"items": copy.deepcopy(INQUIRIES["items"]) + list(extra)}


def _ids_of(items, name: str) -> list[str]:
    return [r[1] for _, n, rows in items if n == name for r in rows]


def _inq(iid: str, **kw) -> dict:
    return {"id": iid, "status": "反映済", "summary": f"{iid} の概要", "answer": {"text": "はい", "answered_on": "2027-02-01"}, **kw}


def test_問合せの側だけが指す項目にも_決まった所が出る():
    items = OR.requirement_items(_data(_with(_inq("INQ-010", reflected_to=["SC-12", "DC-001"]))))
    assert _ids_of(items, "締めの確認") == ["INQ-010"]
    assert "直接ひも付かない" not in OR.lead(items)                        # 「紐づけなし」の件数も同じ数え方


def test_両側から出る問合せは_1_行():
    items = OR.requirement_items(_data({"items": [{**r, "reflected_to": ["FN-025"]} if r["id"] == "INQ-003" else r
                                                  for r in copy.deepcopy(INQUIRIES["items"])]}))
    assert _ids_of(items, "締め") == ["BR-014", "INQ-003", "INQ-004"]


def test_反映先でも_社内のみと削除の問合せは出さず_待っている印の_blocks_は引かない():
    items = OR.requirement_items(_data(_with(_inq("INQ-010", reflected_to=["SC-12"], answer_by="内部"),
                                             _inq("INQ-011", reflected_to=["SC-12"], status="削除"),
                                             _inq("INQ-012", blocks=["SC-12"], status="送付済"))))
    assert _ids_of(items, "締めの確認") == ["—"]
    assert "INQ-010" not in OR.html(items)


def test_削除した問合せは_項目の側が指していても出さない():
    data = _data(_with(_inq("INQ-005", status="削除")))
    data["functional-requirements"]["items"][0]["inquiry"].append("INQ-005")
    assert "INQ-005" not in _ids_of(OR.requirement_items(data), "締め")


def test_問合せは番号の順に並ぶ():
    data = _data(_with(*(_inq(i, reflected_to=["SC-12"]) for i in ("INQ-1000", "INQ-99", "INQ-100"))))
    assert _ids_of(OR.requirement_items(data), "締めの確認") == ["INQ-99", "INQ-100", "INQ-1000"]


def test_状態の_済み_の書き方も同じに扱う():
    data = _data(_with(_inq("INQ-010", reflected_to=["SC-12"], status="送付済み", answer={})))
    (row,) = [r for _, n, rows in OR.requirement_items(data) if n == "締めの確認" for r in rows]
    assert row[3] == "回答待ち"


def test_基本設計書の項目も_業務_機能_画面_データ_帳票_バッチ_外部_IF_の反映先を引く(tmp_path):
    targets = {"INQ-101": "BP-05", "INQ-102": "FN-025", "INQ-103": "SC-12", "INQ-104": "EN-001", "INQ-105": "RP-01",
               "INQ-106": "BT-01", "INQ-107": "IF-01"}
    m = DB.Model(_root(tmp_path, _with(*(_inq(i, reflected_to=[t]) for i, t in targets.items()))))
    m.entity = lambda name: {"id": "EN-001"}
    m.ref = lambda rid: "請求ヘッダ" if rid == "EN-001" else str(rid)
    g = {"id": "BP-05", "bp": "BP-05", "name": "締め・請求", "functions": ["FN-025"], "screens": ["SC-12"],
         "reports": ["RP-01"], "batches": ["BT-01"], "interfaces": ["IF-01"]}
    got = {name: [r[1] for r in rows] for _, name, rows in OR.design_items(m, g, {}, [("請求ヘッダ", {"FN-025": "C"})])}
    for inq, target in targets.items():
        assert [n for n, ids in got.items() if inq in ids], f"{target} を指す {inq} が出ない"
    assert [sum(ids.count(i) for ids in got.values()) for i in targets] == [1] * len(targets)
    assert "INQ-101" in got["締め・請求（業務の全体）"] and "INQ-104" in got["請求ヘッダ"]


# ---------------------------------------------------------------- 「=」で始まる文
def _formulas(wb) -> list[str]:
    return [f"{ws.title}!{c.coordinate}" for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.data_type == "f"]


def test_等号で始まる文は_システム要件定義書のどの升でも数式にしない(tmp_path):
    """数式として書くと、Excel がブックを開けないことがある。"""
    openpyxl = pytest.importorskip("openpyxl")
    data = _data()
    fn, screen = data["functional-requirements"]["items"][0], data["functional-requirements"]["screens"][0]
    fn["name"], fn["description"] = "=締め", "=1+1"
    screen["name"], screen["purpose"] = "=締めの確認", "=A1"
    data["business-requirements"]["processes"][0]["name"] = "=締め・請求"
    data["inquiries"]["items"][1]["summary"] = "=SUM(A1:A2)"
    out = tmp_path / "r02.xlsx"
    req_sheet.build(data, out, "2027-01-01")
    wb = openpyxl.load_workbook(out)
    assert _formulas(wb) == []
    values = {str(c.value) for ws in wb.worksheets for row in ws.iter_rows() for c in row}
    assert {"=締め", "=1+1", "=SUM(A1:A2)"} <= values                      # 文は変えない


def test_等号で始まる文は_出典の表でも数式にしない():
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    OR.excel(wb.active, 1, [("=章", "=項目", [("=所", "=ID", "=概要", "=日")] * 2)])
    assert _formulas(wb) == []
    assert wb.active.cell(5, 2).value == "=項目"


def test_等号で始まる文は_設計の本の形の台帳でも数式にしない(tmp_path):
    """基本設計書・変更の記録などの本（design_books.Book）の、どのシートでも同じ守りを通す。"""
    openpyxl = pytest.importorskip("openpyxl")
    import change_log
    data = {"changes": {"items": [{"id": "CR-001", "title": "=1+1", "reason": "=A1", "source": "=出どころ", "kind": "追加"}]}}
    out = tmp_path / "cr.xlsx"
    assert change_log.build(data, {"id": "DOC-P13", "name": "変更の記録", "layout": {}}, out, "2027-01-01", "v1", "試し", root=tmp_path) == []
    wb = openpyxl.load_workbook(out)
    assert _formulas(wb) == []
    assert "=1+1" in {str(c.value) for ws in wb.worksheets for row in ws.iter_rows() for c in row}


# ---------------------------------------------------------------- 作った物の中身で見る（道具のつなぎ忘れを落とす）
def test_基本設計書の本に_どこで決まったかの表が入り_見出しは毎頁に出る(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    from anchor_case import project
    root = project(tmp_path)
    cat = yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))
    pr = yaml.safe_load((root / "project.yaml").read_text(encoding="utf-8"))["project"]
    m = DB.Model(root, cat, pr)
    g = next(g for g in m.businesses() if g["name"] == "受注")
    d = next(x for x in cat["documents"] if x["id"] == "DOC-D03")
    out = tmp_path / "受注.xlsx"
    DB.business_book(m, g, out, "30-設計/31-基本設計/DOC-D03_基本設計書/受注.xlsx", "2027-01-01", "0.1", d, None, "試し")
    ws = openpyxl.load_workbook(out)["出典と生成"]
    head = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == "この文書の章")
    assert "どこで決まったか" in [ws.cell(r, 1).value for r in range(1, head)]
    assert any(r[1] == "受注登録" for r in _rows(ws))
    assert ws.print_title_rows.replace("$", "") == f"{head}:{head}"


def test_帳票_バッチ_外部_IF_の行にも_元の機能が出る(tmp_path):
    m = DB.Model(_root(tmp_path))
    rows = {"reports": [{"id": "RP-01", "name": "請求書", "fn": ["FN-025"]}], "batches": [{"id": "BT-01", "name": "締めのバッチ", "fn": "FN-025"}],
            "interfaces": [{"id": "IF-01", "name": "会計への連携", "fn": ["FN-025"]}]}
    m.items = lambda stem: rows.get(stem, [])
    g = {"id": "BP-05", "bp": "BP-05", "name": "締め・請求", "functions": [], "screens": [],
         "reports": ["RP-01"], "batches": ["BT-01"], "interfaces": ["IF-01"]}
    got = {name: [r[1] for r in found] for _, name, found in OR.design_items(m, g, {}, [])}
    assert [got[n] for n in ("請求書", "締めのバッチ", "会計への連携")] == [["FN-025"]] * 3


def test_spec_check_は_概要の足し忘れを_B2_で知らせる(tmp_path):
    import spec_check
    root = _root(tmp_path)
    (root / "project.yaml").write_text("project: {name: 試し}\n", encoding="utf-8")
    got = [i for i in spec_check.run(root, None, False).items if i["code"] == "B2"]
    assert len(got) == 1 and "INQ-004" in got[0]["msg"]


def test_道具が書いた数式は_数式のまま残す(tmp_path):
    """移行手順書のタイムチャートは、手順のシートの値を数式で読む。原本の文の守りで壊さない。"""
    openpyxl = pytest.importorskip("openpyxl")
    bk = DB.Book("試し", [("案件", "試し")], [("この文書", "試し")], "")
    bk.table("手順", "手順の表。", [("内容", 40, "text")], [["=原本の文"]])
    ws = bk.wb[bk.toc[-1][1]]
    ws["C9"] = "=A5"
    out = tmp_path / "b.xlsx"
    bk.finish(out, "2027-01-01", "試し")
    got = openpyxl.load_workbook(out)[ws.title]
    assert (got["C9"].data_type, got["A5"].data_type, got["A5"].value) == ("f", "s", "=原本の文")


def test_業務の状態と手順に反映した問合せは_業務の全体の行に_1_回出る(tmp_path):
    inqs = _with(_inq("INQ-110", reflected_to=["BP-05.states(保留→確定)"]), _inq("INQ-111", reflected_to=["BP-05-S08"]),
                 _inq("INQ-112", reflected_to=["BP-05", "BP-05-S01"]))
    m = DB.Model(_root(tmp_path, inqs))
    g = {"id": "BP-05", "bp": "BP-05", "name": "締め・請求", "functions": ["FN-025"], "screens": ["SC-12"]}
    got = {name: [r[1] for r in rows] for _, name, rows in OR.design_items(m, g, {}, [])}
    assert [got["締め・請求（業務の全体）"].count(i) for i in ("INQ-110", "INQ-111", "INQ-112")] == [1, 1, 1]


# ---------------------------------------------------------------- HTML の列の幅（visual_check の T1: 1 行 4 文字未満）
LONG_NAME = "物流センターで受け取った返品と交換の受け付けおよび検品の結果の登録と請求への反映" * 2
LONG_SUMMARY = "電話・FAX で受けた注文を受注として登録するときの入力の誤りを減らし、確定までの時間を短くする" * 2


@pytest.mark.needs_chromium
@pytest.mark.skipif(not _chromium(), reason="Playwright の Chromium が無い")
@pytest.mark.parametrize("name, summary", [("物流センター在庫", LONG_SUMMARY), (LONG_NAME, "使う機能: 締め")], ids=["長い概要", "長い項目の名前"])
def test_HTML_の表は_片方の文が長くても_項目と概要の列が潰れない(tmp_path, name, summary):
    """概要の長い文が入ると「項目」の列が 3 文字幅になり、visual_check の T1（致命）で落ちた。逆に項目の名前が長いと「概要」の列が
    潰れる。どちらの長さでも、広い画面・狭い画面・スマホで致命が出ないことを見る。"""
    import render
    import visual_check as V
    rows = [("業務要件定義書\n3-1 業務要件", "BR-001", summary, "2027-01-01"), ("問合せ一覧", "INQ-001", summary, "2027-01-01")]
    items = [("1. 業務の一覧", f"{name}{i}", rows) for i in range(8)]
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets/doc.css").write_text(render.CSS, encoding="utf-8")
    page = tmp_path / "origins.html"
    page.write_text(render.page("出典", "<h2>出典</h2>" + OR.html(items), at="origins.html"), encoding="utf-8")
    rep = V.run(tmp_path, [str(page)], tmp_path / "shots", pdf=False)
    fatal = [(i["code"], i["where"], i["msg"]) for f in rep["files"] for i in f["issues"] if i["level"] == "fatal"]
    assert fatal == []
