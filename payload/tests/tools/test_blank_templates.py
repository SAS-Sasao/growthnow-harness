"""tools/blank_templates.py（雛形集）のテスト。道具と空の原本だけを見る（生成した見本は汎用版のルートのテストで見る）。"""
import pathlib
import warnings

import pytest
import yaml

import blank_templates as B

ROOT = pathlib.Path(__file__).resolve().parents[2]
SOURCES = B.places(ROOT)["sources"]
# 案件のリポジトリでは目録の様式や選択肢を案件が変えるので、置いてある雛形との照合は汎用版でだけ行う
GENERIC = pytest.mark.skipif(not (ROOT.parent / "bin/sync_projects.py").exists(), reason="汎用版のリポジトリでだけ確認する")


def catalog() -> dict:
    return yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))


def files_of(d: dict) -> list[pathlib.Path]:
    rel = B.doc_dir(d)
    if not rel:
        return [p for p in BLANK.iterdir() if p.name.startswith(d["id"] + "_")]
    return [p for p in (BLANK / rel).rglob("*") if p.is_file()]


def test_値は空にして_ID_と決まった値は残し_表は1行にする():
    data = {"items": [{"id": "FN-001", "name": "受注登録", "kind": "機能", "br": ["BR-001"], "count": 30},
                      {"id": "FN-002", "extra": "追加の項目"}]}
    out = B.blank(data, "", {}, set())
    assert out == {"items": [{"id": "FN-001", "name": "ここに名前を書く", "kind": "機能", "br": ["BR-001"], "count": 0,
                              "extra": "ここにextraを書く"}]}
    # 1 つの原本だけの見出しは、原本のファイル名を渡して引く（用語集の yes・no）
    assert B.blank({"examples": {"yes": "例", "no": "例"}}, "", {}, set(), "glossary.yaml") == \
        {"examples": {"yes": "ここに当てはまる例を書く", "no": "ここに当てはまらない例を書く"}}
    assert B.blank({"与信の残り": 300000}, "input", {}, set()) == {"ここに項目の名前を書く": 0}
    assert B.blank("enum(登録,確定)", "type", {}, set()) == "enum(区分1,区分2)"


def test_無い行を指す_ID_は残した行に向ける():
    ids: dict[str, str] = {}
    data = {"items": [{"id": "SH-01"}], "meetings": [{"id": "MT-01", "members": ["SH-01", "SH-16"], "owner": "SH-09"}]}
    B.defined_ids(data, ids)
    out = B.point_refs(data, ids)
    assert out["meetings"] == [{"id": "MT-01", "members": ["SH-01"], "owner": "SH-01"}]


def test_自分の行を指すことになる欄は空にする():
    ids = {"SH": "SH-01"}
    data = {"items": [{"id": "SH-01", "reports_to": "SH-02", "next": ["SH-03"]}]}
    assert B.point_refs(data, ids) == {"items": [{"id": "SH-01", "reports_to": "", "next": []}]}


def test_案件では_tmp_の下に作り_Git_に入れない(tmp_path):
    root = tmp_path / "project"
    assert B.places(root) == {"blank": root / "tmp/blank", "sources": root / "tmp/blank" / B.SOURCES}
    pages = B.pages(root, {"documents": []})
    assert sorted(p.relative_to(root).as_posix() for p in pages) == ["tmp/blank/.gitignore", "tmp/blank/README.md"]
    assert pages[root / "tmp/blank/.gitignore"] == "*\n"


def head_of(text: str) -> str:
    return text.split("\n## ")[0]


def test_一覧の頁は_先頭で要点が分かり_工程ごとに分かれる(tmp_path):
    """75 件が 1 つの表に並ぶと、使う工程の文書を探せない。並びは成果物のフォルダと同じ、工程の順にする。"""
    docs = [{"id": "DOC-T04", "name": "単体テスト仕様書", "test_level": "単体テスト", "phase": "詳細設計"},
            {"id": "DOC-R01", "name": "業務要件定義書"}, {"id": "DOC-X01", "name": "成果物一覧"}, {"id": "DOC-R02", "name": "システム要件定義書"}]
    root = tmp_path / "project"
    text = B.pages(root, {"documents": [(d, [], True) for d in docs]})[root / "tmp/blank/README.md"]
    head = head_of(text)
    assert "この頁で分かること: " in head and "| 読む人 |" in head
    assert 1 <= sum(x.startswith("- ") for x in head.splitlines()) <= 3
    assert "./runbook.md" not in text                    # 案件の手元の頁には、手引きの頁が無い
    order = [text.index(x) for x in ("\n## 共通", "DOC-X01", "\n## 要件定義", "DOC-R01", "DOC-R02", "\n## テスト", "DOC-T04")]
    assert order == sorted(order)


@GENERIC
@pytest.mark.listing
def test_手引きの雛形集は_工程の節へ飛べ_全部の文書が_1_回ずつ載る():
    root = ROOT
    docs = [d for d in catalog()["documents"] if d.get("status") != "廃止"]
    text = B.pages(root, {"documents": [(d, [], True) for d in docs]})[root.parent / "docs/templates.md"]
    names = [x[3:] for x in text.splitlines() if x.startswith("## ")]
    assert len(names) == len(set(names)) >= 6
    assert all(f"[{n}](#s-{n})" in head_of(text) for n in names)
    assert all(text.count(f'| {d["id"]} |') == 1 for d in docs)


def test_一覧の頁は_補足資料の行に_いつ使うかの印を付ける(tmp_path):
    """工程の表に分けると、顧客が様式を指定した案件だけの文書が、ふだん作る文書と同じ並びになる。"""
    docs = [{"id": "DOC-R00-DS", "name": "要件定義書（様式）", "summary": "様式で出したもの", "supplement": True},
            {"id": "DOC-R01", "name": "業務要件定義書", "summary": "中身"}]
    root = tmp_path / "project"
    text = B.pages(root, {"documents": [(d, [], True) for d in docs]})[root / "tmp/blank/README.md"]
    rows = {x.split("|")[1].strip(): x for x in text.splitlines() if x.startswith("| DOC-")}
    assert rows["DOC-R00-DS"].endswith("（補足資料。顧客が様式を指定した案件だけ） |")
    assert "補足資料" not in rows["DOC-R01"]


@GENERIC
def test_手引きの雛形集の先頭は_欄の中身と_作るかを決める所を書く():
    """「使う場面」は文書の中身の説明で、作るかどうかは書いていない。決める所はテーラリングである。"""
    root = ROOT
    pages = B.pages(root, {"documents": [({"id": "DOC-R01", "name": "業務要件定義書"}, [], True)]})
    head = head_of(pages[root.parent / "docs/templates.md"])
    assert "作る文書かどうかが分かる" not in head
    assert "「使う場面」に、文書の中身がある" in head and "移行・インフラの文書は、作る工程" in head
    assert "(./guide-pj.md#s-テーラリング-作る文書-顧客提示-Pages)" in head
    assert "\n### テーラリング（作る文書・顧客提示・Pages）\n" in (root.parent / "docs/guide-pj.md").read_text(encoding="utf-8")


@GENERIC
def test_ひな形の_gitignore_は_tmp_を入れない():
    assert "/tmp/" in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()


@GENERIC
def test_payload_には生成した雛形を置かない():
    assert {p.suffix for p in (ROOT / B.DEST).rglob("*") if p.is_file()} == {".yaml", ".md"}


@GENERIC
def test_空の原本は読める_YAML_で_案件の原本の置き場所の外にある():
    files = sorted(SOURCES.rglob("*.yaml"))
    assert len(files) >= 30
    for p in files:
        assert isinstance(yaml.safe_load(p.read_text(encoding="utf-8")), dict), p
        assert p.relative_to(ROOT).parts[0] == "templates"   # render・spec_check が読む docs/・specs/ には入らない


@GENERIC
def test_現行の引き継ぎの原本の_function_は機能と書く(tmp_path):
    B.write_sources(ROOT, catalog(), tmp_path)
    for name in ("legacy-spec.yaml", "traceability.yaml"):
        body = next(p for n, p in B.files_under(tmp_path).items() if n.endswith("/" + name)).read_text(encoding="utf-8")
        assert "ここに機能を書く" in body and "関数" not in body, name


def test_テストの段ごとに空の原本を置き_結合テストの原本は段の欄を持たない(tmp_path):
    """段は原本で決まる: 内部結合 integration-tests・外部結合 external-tests・総合 system-tests（2026-12-25 の決め）。
    前の版の、結合テストの原本の段（level）で 2 冊に分ける形の例は置かない。"""
    B.write_sources(ROOT, catalog(), tmp_path)
    files = B.files_under(tmp_path)

    def body(stem):
        return yaml.safe_load(next(p for n, p in files.items() if n.endswith(f"/06-tests/{stem}.yaml")).read_text(encoding="utf-8"))
    its = body("integration-tests")["items"]
    assert its and not any("level" in x for x in its) and len({x["id"] for x in its}) == len(its)
    xts = body("external-tests")
    assert xts["items"] and xts["partners"] and all(p.get("aspect") for x in xts["items"] for p in x["patterns"])
    assert body("system-tests")["items"]


# ---------------------------------------------------------------- 比べ方（置いてある見本が古いかを、字と体裁の両方で見る）
def _xlsx(path: pathlib.Path, change=None) -> pathlib.Path:
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["項目", "中身"])
    ws.append(["名前", "ここに名前を書く"])
    if change:
        change(ws)
    wb.save(path)
    return path


def _pptx(path: pathlib.Path, change=None) -> pathlib.Path:
    from pptx import Presentation
    from pptx.util import Pt
    deck = Presentation()
    box = deck.slides.add_slide(deck.slide_layouts[6]).shapes.add_textbox(Pt(10), Pt(10), Pt(200), Pt(40))
    box.text_frame.text = "ここに題を書く"
    if change:
        change(box)
    deck.save(str(path))
    return path


def _docx(path: pathlib.Path, change=None) -> pathlib.Path:
    from docx import Document
    doc = Document()
    run = doc.add_paragraph().add_run("ここに本文を書く")
    if change:
        change(run)
    doc.save(str(path))
    return path


def _set(obj, name, value):
    setattr(obj, name, value)


def _looks():
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from pptx.util import Pt
    return {
        "行の高さ": (_xlsx, lambda ws: _set(ws.row_dimensions[1], "height", 21)),
        "列の幅": (_xlsx, lambda ws: _set(ws.column_dimensions["A"], "width", 30)),
        "字の大きさ": (_xlsx, lambda ws: _set(ws["A1"], "font", Font(sz=14))),
        "字の位置": (_xlsx, lambda ws: _set(ws["A1"], "alignment", Alignment(vertical="center"))),
        "結合": (_xlsx, lambda ws: ws.merge_cells("A3:B3")),
        "罫線": (_xlsx, lambda ws: _set(ws["A1"], "border", Border(top=Side(style="medium")))),
        "塗り": (_xlsx, lambda ws: _set(ws["A1"], "fill", PatternFill("solid", fgColor="FFDDEEFF"))),
        "図形の位置": (_pptx, lambda box: _set(box, "left", Pt(50))),
        "図形の字の大きさ": (_pptx, lambda box: _set(box.text_frame.paragraphs[0].font, "size", Pt(30))),
        "Word の字の大きさ": (_docx, lambda run: _set(run.font, "size", Pt(20))),
    }


def test_体裁だけが変わった見本を_古いと知らせ_作り直しで書き換える(tmp_path):
    """体裁の道具を直しても字は変わらない。字だけを比べると、作り直しても「書き換え 0 件」で古い体裁の見本が置かれ続ける。"""
    fresh, dest = tmp_path / "fresh", tmp_path / "docs/blank"
    fresh.mkdir()
    dest.mkdir(parents=True)
    _xlsx(fresh / "a.xlsx", lambda ws: _set(ws.row_dimensions[1], "height", 21))
    _xlsx(dest / "a.xlsx")
    assert [x.split(":")[0] for x in B.sync_dir(fresh, dest, tmp_path, write=False)] == ["体裁が違う"]
    B.sync_dir(fresh, dest, tmp_path, write=True)
    assert B.sync_dir(fresh, dest, tmp_path, write=False) == []
    assert (dest / "a.xlsx").read_bytes() == (fresh / "a.xlsx").read_bytes()


@pytest.mark.parametrize("name", list(_looks()))
def test_体裁の違いを_1_つずつ見分ける(tmp_path, name):
    make, change = _looks()[name]
    suffix = {_xlsx: ".xlsx", _pptx: ".pptx", _docx: ".docx"}[make]
    a, b = make(tmp_path / f"a{suffix}"), make(tmp_path / f"b{suffix}", change)
    assert B.text_of(a) == B.text_of(b)   # 字は同じ
    assert not B.same(a, b)


@pytest.mark.parametrize("make", [_xlsx, _pptx, _docx])
def test_作った時刻と文書情報だけの違いは_同じとみなす(tmp_path, make):
    """毎回「違う」になると、作り直すたびに全部の見本が書き換わり、本当に変わった物が分からなくなる。"""
    import zipfile
    a = make(tmp_path / f"a.{make.__name__[1:]}")
    b = tmp_path / f"b.{make.__name__[1:]}"
    with zipfile.ZipFile(a) as src, zipfile.ZipFile(b, "w") as out:
        for n in src.namelist():
            data = src.read(n)
            if n == "docProps/core.xml":
                data = data.replace(b"</cp:coreProperties>", b"<cp:category>x</cp:category></cp:coreProperties>")
            out.writestr(zipfile.ZipInfo(n, (2030, 1, 2, 3, 4, 6)), data)
    assert a.read_bytes() != b.read_bytes()
    assert B.same(a, b)


def _png(width: int, height: int, ink: str) -> bytes:
    import io

    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (width, height), ink).save(buf, "PNG")
    return buf.getvalue()


def _figure(path: pathlib.Path, image: bytes | None, change=None) -> pathlib.Path:
    """図を貼った Excel（image が None なら、字体が無くて図を作れなかった形）。"""
    import io

    from openpyxl.drawing.image import Image as XLImage

    def put(ws):
        if image is not None:
            ws.add_image(XLImage(io.BytesIO(image)), "A5")
        if change:
            change(ws)
    return _xlsx(path, put)


def _dirs(tmp_path) -> tuple[pathlib.Path, pathlib.Path]:
    fresh, dest = tmp_path / "fresh", tmp_path / "docs/blank"
    fresh.mkdir()
    dest.mkdir(parents=True)
    return fresh, dest


def _font(monkeypatch, found: bool) -> None:
    monkeypatch.setattr(B.doc_map, "_font_file", lambda family: ("/fonts/ja.ttf", 0) if found else None)


@pytest.mark.parametrize(("size", "ink", "same"), [((40, 30), "black", True), ((40, 31), "white", False), ((41, 30), "white", False)])
def test_貼った画像は_画素でなく縦横の大きさで比べる(tmp_path, size, ink, same):
    """字体の違う PC では、同じ図でも画素が変わる。"""
    a = _figure(tmp_path / "a.xlsx", _png(40, 30, "white"))
    b = _figure(tmp_path / "b.xlsx", _png(*size, ink))
    assert B.same(a, b) is same


def test_字体が無くて図を作れないときは_字だけを比べ_体裁を見ていないファイルの名前を返す(tmp_path, monkeypatch):
    _font(monkeypatch, False)
    fresh, dest = _dirs(tmp_path)
    _figure(fresh / "a.xlsx", None)
    _figure(dest / "a.xlsx", _png(40, 30, "white"))
    unseen: list[str] = []
    assert B.sync_dir(fresh, dest, tmp_path, write=False, unseen=unseen) == []
    assert unseen == ["a.xlsx"]
    assert B.unseen_note(unseen) == "字体が無いので体裁は見ていない: 1 冊（a.xlsx）"


def test_字体があるのに図が消えた見本は_違うと知らせる(tmp_path, monkeypatch):
    _font(monkeypatch, True)
    fresh, dest = _dirs(tmp_path)
    _figure(fresh / "a.xlsx", None)
    _figure(dest / "a.xlsx", _png(40, 30, "white"))
    unseen: list[str] = []
    assert [x.split(":")[0] for x in B.sync_dir(fresh, dest, tmp_path, write=False, unseen=unseen)] == ["体裁が違う"]
    assert unseen == []


def test_字体が無くても_図の無いファイルは体裁まで比べる(tmp_path, monkeypatch):
    _font(monkeypatch, False)
    fresh, dest = _dirs(tmp_path)
    _xlsx(fresh / "a.xlsx", lambda ws: _set(ws.row_dimensions[1], "height", 21))
    _xlsx(dest / "a.xlsx")
    unseen: list[str] = []
    assert [x.split(":")[0] for x in B.sync_dir(fresh, dest, tmp_path, write=False, unseen=unseen)] == ["体裁が違う"]
    assert unseen == []


def test_字体が無いときに字が違えば知らせ_作り直しでも図の入った見本を上書きしない(tmp_path, monkeypatch):
    _font(monkeypatch, False)
    fresh, dest = _dirs(tmp_path)
    _figure(fresh / "a.xlsx", None, lambda ws: _set(ws["A1"], "value", "別の項目"))
    before = _figure(dest / "a.xlsx", _png(40, 30, "white")).read_bytes()
    for write in (False, True):
        diffs = B.sync_dir(fresh, dest, tmp_path, write=write, unseen=[])
        assert [x.split(":")[0] for x in diffs] == ["字体が無いので作り直せない" if write else "中身が違う"]
        assert (dest / "a.xlsx").read_bytes() == before


@GENERIC
def test_置いてある空の原本が_目録と原本の形に合っている(tmp_path):
    B.write_sources(ROOT, catalog(), tmp_path)
    want = {n: p.read_text(encoding="utf-8") for n, p in B.files_under(tmp_path).items()}
    have = {n: p.read_text(encoding="utf-8") for n, p in B.files_under(SOURCES).items()}
    assert sorted(have) == sorted(want), "`uv run python tools/blank_templates.py` で作り直してコミットする"
    assert [n for n in want if want[n] != have[n]] == [], "`uv run python tools/blank_templates.py` で作り直してコミットする"


@GENERIC
def test_置いてある見本が_今の道具で作り直したものと合っている():
    """render などの道具を直して見本を作り直し忘れると、古い形の見本が置かれ続ける（`blank_templates.py --check` と同じ判定）。"""
    diffs, result = B.run(ROOT, write=False)
    if result["unseen"]:
        warnings.warn(B.unseen_note(result["unseen"]), stacklevel=1)   # 合格でも試験の最後の一覧に出る
    assert diffs == [], "`uv run python tools/blank_templates.py` で作り直してコミットする"


@GENERIC
@pytest.mark.listing
def test_全部の見本の_Excel_の_出典と生成の行は_列の幅に入る():
    """行を先に切るシートなので、列の幅を超える行は紙の外に出る。前の試験は URL のある行を幅の照合から外していて、気づけなかった。"""
    from openpyxl import load_workbook
    import doc_layout as DL
    seen, wide = 0, []
    for p in sorted((B.places(ROOT)["blank"]).rglob("*.xlsx")):
        wb = load_workbook(p)
        if "出典と生成" in wb.sheetnames:
            seen += 1
            ws = wb["出典と生成"]
            widths = DL.col_widths(ws)
            for (cell,) in ws.iter_rows(max_col=1):
                # 「どこで決まったか」の表がある本は、上の文を表の幅いっぱいに結合する。結合した幅に字の大きさで 1 行に入るかを見る
                # （本の標準の字が 10pt の本は列の幅 1 単位が 10px なので、全角 = 2 単位の数え方は合わない）。ほかは A 列の 88
                over = next((sum(widths.get(c, 9) for c in range(m.min_col, m.max_col + 1)) for m in ws.merged_cells.ranges
                             if cell.coordinate in m), None)
                wide += [(p.name, line) for line in str(cell.value or "").split("\n")
                         if (DL.dwidth(line) > 88 if over is None
                             else DL.text_lines(line, DL.text_width_pt(ws, over), DL.font_size(cell)) > 1)]
    assert seen >= 40 and not wide, (seen, wide)


NO_FONT = pytest.mark.skipif(not B.doc_map._font_file("BIZ UDPGothic"), reason="和文の字体が無い")


@NO_FONT
def test_プログラム一覧の見本は_分け方のひな形と小さいソースから_毎回同じ本を作る(tmp_path):
    """本は render.py が作らないので（tools/program_list.py だけが作る）、見本もここで作る。"""
    from openpyxl import load_workbook
    d = next(d for d in catalog()["documents"] if d["id"] == "DOC-B10")
    made = [B.OWN_TOOL["DOC-B10"](d, ROOT, tmp_path / n / "work", tmp_path / n / "out") for n in "ab"]
    assert [[p.suffix for p in x] for x in made] == [[".xlsx"]] * 2 and made[0][0].read_bytes() == made[1][0].read_bytes()
    assert [p.name for p in made[0][0].parent.iterdir()] == [made[0][0].name]
    wb = load_workbook(made[0][0])
    text = "\n".join(str(c.value) for ws in wb for row in ws.iter_rows() for c in row if c.value)
    assert {"読み方", "サマリ", "関連図", "受注"} <= set(wb.sheetnames) and "ここに処理の概要を書く" in text and str(tmp_path) not in text


@NO_FONT
def test_別の道具が本を作る文書は_対応の表の番号が目録にあり_表から外すと見本が足りない(tmp_path, monkeypatch):
    """次に同じ形の文書が増えて表に書き忘れると、章立てだけの HTML になり、雛形集の試験（形式ごとの見本がある）が赤になる。"""
    docs = {d["id"]: d for d in catalog()["documents"]}
    assert set(B.OWN_TOOL) <= set(docs)
    monkeypatch.setattr(B.R.render_forms, "load_catalog", lambda root: ({**catalog(), "documents": [docs["DOC-B10"]]}, {}))
    monkeypatch.setattr(B, "write_sources", lambda *a: {})
    monkeypatch.setattr(B, "project_dir", lambda *a: None)
    monkeypatch.setattr(B.R, "render", lambda *a, **k: {"documents": [], "errors": []})
    kinds = lambda out: sorted(pathlib.Path(f).suffix for _, files, _ in B.build(ROOT, out)["documents"] for f in files)  # noqa: E731
    assert kinds(tmp_path / "a") == [".xlsx"]
    monkeypatch.setattr(B, "OWN_TOOL", {})
    assert kinds(tmp_path / "b") == [".html"]


@pytest.mark.parametrize("placed", [True, False], ids=["見本が置いてある", "まだ無い"])
def test_字体が無くて作れない見本は_止めずに_置いてある物を残して知らせる(tmp_path, monkeypatch, placed):
    """字体の無い機械（CI の一部・案件のコンテナ）でも、ほかの文書の見本の照合と作り直しは続ける。"""
    _font(monkeypatch, False)
    d = next(d for d in catalog()["documents"] if d["id"] == "DOC-B10")
    at = tmp_path / "blank" / B.DP.doc_file(d, "xlsx")
    if placed:
        at.parent.mkdir(parents=True)
        _figure(at, None)
    monkeypatch.setattr(B, "places", lambda root: {"blank": tmp_path / "blank", "sources": tmp_path / "sources"})
    kept: list[str] = []
    made = B.own_blanks({"documents": [d]}, ROOT, tmp_path / "work", tmp_path / "out", kept)
    assert [p.read_bytes() for p in made["DOC-B10"]] == ([at.read_bytes()] if placed else [])
    assert kept == ([at.name] if placed else [])


# ---------------------------------------------------------------- 公的な様式から引き継ぐ、元の機関の印
LABEL_XML = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><clbl:labelList xmlns:clbl="http://schemas.microsoft.com/office/2020/mipLabelMetadata">'
             '<clbl:label id="{00000000-0000-0000-0000-000000000000}" enabled="1" method="Standard" siteId="{00000000-0000-0000-0000-000000000000}"/></clbl:labelList>')
CUSTOM_XML = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties" '
              'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"><property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="2" '
              'name="MSIP_Label_x_Enabled"><vt:lpwstr>true</vt:lpwstr></property></Properties>')


def _labelled(path):
    """機密ラベルの情報を足した Office のファイル（公的な様式の形）。"""
    import zipfile
    with zipfile.ZipFile(path) as z:
        items = {i.filename: z.read(i.filename) for i in z.infolist()}
    items["docMetadata/LabelInfo.xml"] = LABEL_XML.encode()
    items["docProps/custom.xml"] = CUSTOM_XML.encode()
    items["_rels/.rels"] = items["_rels/.rels"].replace(b"</Relationships>", (
        b'<Relationship Id="rId98" Type="http://schemas.microsoft.com/office/2020/02/relationships/classificationlabels" Target="docMetadata/LabelInfo.xml"/>'
        b'<Relationship Id="rId99" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/custom-properties" Target="docProps/custom.xml"/></Relationships>'))
    items["[Content_Types].xml"] = items["[Content_Types].xml"].replace(b"</Types>", (
        b'<Override PartName="/docProps/custom.xml" ContentType="application/vnd.openxmlformats-officedocument.custom-properties+xml"/></Types>'))
    with zipfile.ZipFile(path, "w") as z:
        for name, data in items.items():
            z.writestr(name, data)
    return path


def _parts(path) -> bytes:
    import zipfile
    with zipfile.ZipFile(path) as z:
        return b"".join(n.encode() + z.read(n) for n in z.namelist())


def test_空の見本からは_元の機関の機密ラベルと印刷の_Confidential_を落とす(tmp_path):
    from docx import Document
    from openpyxl import load_workbook

    def footer(ws):
        ws.oddFooter.left.text = "Confidential"
        ws.oddFooter.center.text = "&P/&N"

    for path in (_labelled(_docx(tmp_path / "a.docx")), _labelled(_xlsx(tmp_path / "b.xlsx", footer))):
        B.strip_marks(path)
        left = _parts(path)
        for word in (b"LabelInfo", b"MSIP_Label", b"Confidential"):
            assert word not in left, (path.name, word)
    assert Document(str(tmp_path / "a.docx")).paragraphs[0].text == "ここに本文を書く"
    ws = load_workbook(tmp_path / "b.xlsx").active
    assert ws["A1"].value == "項目" and ws.oddFooter.center.text == "&P/&N" and not ws.oddFooter.left.text


@GENERIC
def test_プログラム一覧の見本は_字体が_1_つも無くても_置いてある物と同じ本になる(tmp_path, monkeypatch):
    """字の幅を PC の字体で測ると、行の高さ・列の幅・図の大きさが PC ごとに変わる（別の PC・GitHub・クラウドで体裁の違う本になる）。
    図に字を描く所だけは Pillow に入っている英字の字体で代える（照合は画像の大きさだけを見る）。"""
    from PIL import ImageFont
    import program_book
    import program_canvas

    def forget():   # ほかの試験が本物の字体で測った値を使わない
        for f in (program_canvas.width, program_book.px, program_book.rows_in):
            f.cache_clear()

    monkeypatch.setattr(B.doc_map, "_font_file", lambda family: None)
    monkeypatch.setattr(program_canvas, "face", lambda size, bold=False: ImageFont.load_default(size))
    monkeypatch.setattr(B, "no_font", lambda: False)
    d = next(d for d in catalog()["documents"] if d["id"] == "DOC-B10")
    forget()
    try:
        made = B.program_blank(d, ROOT, tmp_path / "work", tmp_path / "out")[0]
    finally:
        forget()
    assert B.same(made, B.places(ROOT)["blank"] / B.DP.doc_file(d, "xlsx"))
