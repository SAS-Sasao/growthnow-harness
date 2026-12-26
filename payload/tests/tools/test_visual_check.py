"""見かけの検査（visual_check）と、生成の見かけの既定・上書き（doc_layout）、選択肢のプルダウン、成果物一覧。"""
import os
import pathlib
import re
import shutil
import sys
import textwrap

import doc_layout as DL
import pytest
import render
import spec_check
import visual_check as V
from docx import Document
from docx.shared import Cm
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment

REPO = pathlib.Path(__file__).resolve().parents[2]
CATALOG = REPO / "docs/documents.yaml"
LISTS = REPO / "tests/tools/fixtures/lists.yaml"   # 配る既定の一覧の写し。案件の docs/lists.yaml は読まない


def codes(rep: V.Rep, level: str | None = None) -> set[str]:
    return {i["code"] for i in rep.issues if level is None or i["level"] == level}


def rep_for(p: pathlib.Path) -> V.Rep:
    return V.Rep(p, p.parent)


# ---------------------------------------------------------------- ファイルの中身の検査
def test_Excel_はみ出し_行の高さ不足_印刷の幅_結合の誤り_見本の印を見つける(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "一覧"
    ws.column_dimensions["A"].width = 6
    ws["A1"] = "とても長い文字列がこの狭い列からはみ出して隣のセルに重なる"
    ws["B1"] = "隣"                                                   # E1 致命（隣が空でない）
    ws["A2"] = "折り返すが行の高さが足りないので切れてしまう長い長い文字列です"
    ws["A2"].alignment = Alignment(wrap_text=True)
    ws.row_dimensions[2].height = 14                                   # E2 致命
    for c in range(1, 30):
        ws.cell(row=3, column=c, value="列" * 8)                       # 広いのに幅に合わせていない → E3
    ws.merge_cells("A5:B5")
    ws.merge_cells("B5:C5")                                            # E4 結合が重なる
    ws["A6"] = "○○株式会社"                                            # S1
    p = tmp_path / "a.xlsx"
    wb.save(p)
    r = rep_for(p)
    V.check_xlsx(p, r)
    assert {"E1", "E2", "E3", "S1"} <= codes(r, "fatal")
    assert "E4" in codes(r)


def test_Excel_生成の既定で整えれば致命は出ない(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.append(["ID", "内容", "状態"])
    for i in range(40):
        ws.append([f"X-{i:02d}", "折り返して読める長さの説明の文章です。" * 3, "未着手"])
    DL.fit_columns(ws, [1, 2, 3], (1, 1), 2, ws.max_row, {})
    DL.fit_rows(ws, 2, ws.max_row)
    DL.print_setup(ws, (1, 1), {}, freeze="A2")
    p = tmp_path / "b.xlsx"
    wb.save(p)
    r = rep_for(p)
    V.check_xlsx(p, r)
    assert codes(r, "fatal") == set()
    ws2 = load_workbook(p).active
    assert ws2.page_setup.fitToWidth == 1 and ws2.sheet_properties.pageSetUpPr.fitToPage
    assert ws2.print_title_rows and ws2.freeze_panes == "A2"
    assert ws2.row_dimensions[2].height > 15                         # 中身から行の高さを決めた


def test_Word_本文より広い表と空の見出しを見つけ_fit_table_で収まる(tmp_path):
    doc = Document()
    doc.add_heading("中身の無い節", level=1)                             # W3（次も同じ段の見出し）
    doc.add_heading("次の節", level=1)
    t = doc.add_table(rows=2, cols=3)
    for col in t.columns:
        col.width = Cm(12)                                             # 36cm > A4 の本文の幅 → W1
    p = tmp_path / "a.docx"
    doc.save(p)
    r = rep_for(p)
    V.check_docx(p, r)
    assert "W1" in codes(r, "fatal") and "W3" in codes(r)
    DL.fit_table(doc, t, doc.sections[0])
    doc.save(p)
    r = rep_for(p)
    V.check_docx(p, r)
    assert "W1" not in codes(r) and "W4" not in codes(r)               # 幅に収まり、罫線もある


def test_PowerPoint_枠からはみ出す文字とスライドの外の図形を見つける(tmp_path):
    from pptx import Presentation
    from pptx.util import Emu, Pt
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s.shapes.add_textbox(Emu(0), Emu(0), Emu(914400), Emu(300000))
    from pptx.enum.text import MSO_AUTO_SIZE
    tb.text_frame.word_wrap = True
    tb.text_frame.auto_size = MSO_AUTO_SIZE.NONE                       # 枠が伸びない
    tb.text_frame.text = "とても長い文章がこの小さな枠に入りきらずに下にはみ出してしまう" * 3
    tb.text_frame.paragraphs[0].runs[0].font.size = Pt(18)
    s.shapes.add_textbox(prs.slide_width - Emu(100000), Emu(0), Emu(914400), Emu(300000)).text_frame.text = "外"
    p = tmp_path / "a.pptx"
    prs.save(p)
    r = rep_for(p)
    V.check_pptx(p, r)
    assert {"P1", "P2"} <= codes(r)


def test_PowerPoint_余白_0_の小さな印の字は_はみ出しにしない(tmp_path):
    from pptx import Presentation
    from pptx.enum.text import MSO_AUTO_SIZE
    from pptx.util import Emu, Pt
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s.shapes.add_textbox(Emu(0), Emu(0), Emu(Pt(14)), Emu(Pt(14)))     # 「手段 未定」の（?）の印と同じ大きさ
    tf = tb.text_frame
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.text = "?"
    tf.paragraphs[0].runs[0].font.size = Pt(10)
    p = tmp_path / "a.pptx"
    prs.save(p)
    r = rep_for(p)
    V.check_pptx(p, r)
    assert "P1" not in codes(r)


# ---------------------------------------------------------------- 見かけの既定と上書き（layout）
def test_layout_の上書き_シートごと_向き_用紙_列幅():
    lay = {"orientation": "landscape", "paper": "A3", "sheets": {"一覧": {"font_size": 8, "col_widths": {"内容": 40}}}}
    m = DL.merged_layout(lay, "一覧")
    assert m["orientation"] == "landscape" and m["font_size"] == 8 and m["col_widths"] == {"内容": 40}
    wb = Workbook()
    ws = wb.active
    ws.append(["ID", "内容"])
    ws.append(["A", "x"])
    warns = DL.apply_col_widths(ws, m, (1, 1))
    assert ws.column_dimensions["B"].width == 40 and not warns
    DL.print_setup(ws, (1, 1), m, freeze="A2")
    assert ws.page_setup.orientation == "landscape" and str(ws.page_setup.paperSize) == str(ws.PAPERSIZE_A3)


# ---------------------------------------------------------------- 選択肢のプルダウン
def test_プルダウンは隠しシートのリストを名前で指す(tmp_path):
    (tmp_path / "docs").mkdir()
    shutil.copy(LISTS, tmp_path / "docs/lists.yaml")
    lists, notes = DL.load_lists(tmp_path)
    assert notes == [] and "未着手" in lists["deliverable_status"]["values"]
    wb = Workbook()
    ws = wb.active
    ws.append(["ID", "状態"])
    DL.add_dropdown(wb, ws, 2, 2, 50, "risk_status", lists)
    lst = wb[DL.LIST_SHEET]
    dv = ws.data_validations.dataValidation[0]
    assert dv.type == "list" and dv.formula1 == "L_risk_status" and "B2:B50" in str(dv.sqref)
    # 客先も開く表なので、案内に作る側のファイルの名前を出さず、一覧の名前で伝える
    assert dv.showErrorMessage and lists["risk_status"]["label"] in dv.error and ".yaml" not in dv.error
    ref = wb.defined_names["L_risk_status"].attr_text
    assert ref.startswith("'リスト'!$") and [c.value for c in next(lst.iter_cols(min_col=1, max_col=1))][1:5] == \
        lists["risk_status"]["values"][:4]


def test_lists_yaml_の既定は原本の形の選択肢と合う():
    import yaml
    conf = yaml.safe_load(LISTS.read_text(encoding="utf-8"))
    assert conf["lists"]["inquiry_status"]["values"] == ["下書き", "送付済", "回答済", "反映済", "仮置き"]
    schemas = (REPO / ".claude/skills/req-docs/references/schemas.md").read_text(encoding="utf-8")
    for v in conf["lists"]["inquiry_status"]["values"]:
        assert v in schemas


# ---------------------------------------------------------------- 成果物一覧・ファイルの名前・前の ID
def make(tmp: pathlib.Path) -> pathlib.Path:
    (tmp / "project.yaml").write_text("project: {name: 試しの案件, business: main}\n", encoding="utf-8")
    (tmp / "docs").mkdir(parents=True, exist_ok=True)
    shutil.copy(CATALOG, tmp / "docs/documents.yaml")
    shutil.copy(LISTS, tmp / "docs/lists.yaml")
    p = tmp / "docs/01-requirements/shared/inquiries.yaml"
    p.parent.mkdir(parents=True)
    p.write_text(textwrap.dedent("""
        meta:
          title: 問合せ一覧
          renders_to: [{doc: DOC-INQ, part: "1"}]          # 前の ID（formerly）でも入る
        items:
          - {id: INQ-001, question: 締めは月末ですか？, status: 下書き, kind: 不明確, stage: 要件}
          - {id: INQ-002, question: 与信は？, status: 送り済み, kind: 抜け, stage: 要件}
    """), encoding="utf-8")
    return tmp


def test_成果物一覧とファイルの名前と前の_ID(tmp_path):
    root = make(tmp_path)
    out = root / "deliverables"
    res = render.render(root, out, today="2026-12-19")
    names = sorted(p.name for p in out.rglob("*") if p.is_file())
    assert "DOC-P11_問合せ一覧.xlsx" in names and "DOC-P11_問合せ一覧.html" in names
    x01 = out / "DOC-X01_成果物一覧.xlsx"
    wb = load_workbook(x01)
    assert {"成果物一覧", "凡例"} <= set(wb.sheetnames) and wb[DL.LIST_SHEET].sheet_state == "hidden"
    ws = wb["成果物一覧"]
    head = [c.value for c in ws[1]]
    assert head[:7] == ["ID", "名前", "記載概要", "工程", "形式", "様式", "状態"] and "元の YAML" not in head   # 発注元に渡すので原本の場所は出さない
    rows = {r[0]: r for r in ws.iter_rows(min_row=2, values_only=True)}
    st = head.index("状態")
    assert rows["DOC-P11"][st] == "作成中" and rows["DOC-R01"][st] == "未着手"     # 元の YAML が無い文書も並ぶ
    assert not any("元の YAML" == str(c.value) for c in wb["凡例"]["A"])          # 凡例にも出さない
    sm = head.index("記載概要")
    assert rows["DOC-P11"][sm] and rows["DOC-R01"][sm]                             # 目録の summary（無ければ章の名前）
    assert any(dv.formula1 == "L_deliverable_status" for dv in ws.data_validations.dataValidation)
    idx = (out / "index.html").read_text(encoding="utf-8")
    assert idx.index("成果物一覧") < idx.index("凡例") < idx.index("DOC-P11_問合せ一覧.xlsx")
    # 問合せ一覧の Excel の状態の列はプルダウン
    q = load_workbook(out / "10-PJ管理/DOC-P11_問合せ一覧/DOC-P11_問合せ一覧.xlsx").active
    assert any(dv.formula1 == "L_inquiry_status" for dv in q.data_validations.dataValidation)
    assert res["deliverables"]


def test_ファイル名に版を入れない(tmp_path):
    root = make(tmp_path)
    out = root / "deliverables"
    render.render(root, out)
    assert not any("_v" in p.stem for p in out.rglob("*") if p.is_file())
    assert render.check(root, out) == []


def test_spec_check_成果物_ID_の形と重複_前の_ID_と選択肢(tmp_path):
    root = make(tmp_path)
    rep = spec_check.run(root, None, False)
    got = {(i["code"], i["level"]) for i in rep.items}
    assert ("M4", "info") in got                                       # 前の ID（INQ）を指している
    assert ("L1", "warn") in got                                       # 「送り済み」は一覧に無い
    assert not any(i["code"] in ("N1", "N2") for i in rep.items)
    cat = (root / "docs/documents.yaml").read_text(encoding="utf-8")
    (root / "docs/documents.yaml").write_text(cat.replace("id: DOC-P14", "id: DOC-P11").replace("id: DOC-X03", "id: DOC-Z03"),
                                              encoding="utf-8")
    rep = spec_check.run(root, None, False)
    errs = {i["code"] for i in rep.items if i["level"] == "error"}
    assert {"N1", "N2"} <= errs


# ---------------------------------------------------------------- LibreOffice で描く（無ければ飛ばす）
@pytest.mark.needs_libreoffice
@pytest.mark.skipif(V.soffice() is None or V.jp_fonts() == 0, reason="LibreOffice か日本語のフォントが無い")
def test_LibreOffice_で_PDF_にして撮り_ページ数を見る(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.append(["ID", "内容"])
    for i in range(30):
        ws.append([f"X-{i:02d}", "説明の文章です。" * 4])
    DL.fit_rows(ws, 2, ws.max_row)
    DL.print_setup(ws, (1, 1), {}, freeze="A2")
    p = tmp_path / "a.xlsx"
    wb.save(p)
    rep = V.run(tmp_path, [str(p)], tmp_path / "shots", html=False, engine="libreoffice")
    assert rep["summary"]["fatal"] == 0 and rep["summary"]["shots"] >= 1
    assert all((tmp_path / "shots" / s).exists() for f in rep["files"] for s in f["shots"])
    assert rep["files"][0]["engine"] == "libreoffice"


# ---------------------------------------------------------------- 本物の Office で描く（Windows の Office が無ければ飛ばす。CI は飛ぶ）
def _office(kind):
    try:
        return V.office_ready(kind)[0]
    except Exception:
        return False


def test_Office_が無ければ_auto_は_LibreOffice_を選ぶ(monkeypatch):
    monkeypatch.setattr(V, "office_ready", lambda kind: (False, "無い"))
    assert V.engine_for("docx", "auto", "/usr/bin/soffice") == "libreoffice"
    assert V.engine_for("docx", "office", "/usr/bin/soffice") is None
    assert V.engine_for("xlsx", "auto", None) is None
    monkeypatch.setattr(V, "office_ready", lambda kind: (True, "Word 16.0"))
    assert V.engine_for("docx", "auto", None) == "office"
    assert V.engine_for("docx", "libreoffice", "/usr/bin/soffice") == "libreoffice"


def test_既定の描き手は_LibreOffice_で_本物の_Office_は指定したときだけ(tmp_path, monkeypatch):
    """Office が使える手元でも、--engine を付けなければ本物の Office を動かさない（163）。"""
    d = Document()
    d.add_paragraph("本文の文章です。")
    p = tmp_path / "a.docx"
    d.save(p)
    used = []
    monkeypatch.setattr(V, "office_ready", lambda kind: (True, "Word 16.0"))
    monkeypatch.setattr(V, "soffice", lambda: "/usr/bin/soffice")
    monkeypatch.setattr(V, "jp_fonts", lambda: 1)
    monkeypatch.setattr(V, "pdf_stage", lambda path, kind, rep, shots, office, engine="libreoffice": used.append(engine))
    V.run(tmp_path, [str(p)], tmp_path / "s1", html=False)
    monkeypatch.setattr(sys, "argv", ["visual_check.py", "--root", str(tmp_path), "--files", str(p), "--no-html",
                                      "--out", str(tmp_path / "s2")])
    V.main()
    assert used == ["libreoffice", "libreoffice"]
    V.run(tmp_path, [str(p)], tmp_path / "s3", html=False, engine="office")
    assert used[-1] == "office"


@pytest.mark.needs_office
@pytest.mark.skipif(not (_office("docx") and _office("xlsx")) or V.jp_fonts() == 0, reason="Windows の Word・Excel か日本語のフォントが無い（本物の Office が要るものは手元だけ。CI では飛ぶ）")
def test_Office_で_Word_と_Excel_を_PDF_にして撮る(tmp_path):
    d = Document()
    d.add_heading("見出し", 1)
    d.add_paragraph("本文の文章です。" * 10)
    pd = tmp_path / "a.docx"
    d.save(pd)
    wb = Workbook()
    ws = wb.active
    ws.append(["ID", "内容"])
    for i in range(10):
        ws.append([f"X-{i:02d}", "説明"])
    DL.print_setup(ws, (1, 1), {}, freeze="A2")
    px = tmp_path / "b.xlsx"
    wb.save(px)
    rep = V.run(tmp_path, [str(pd), str(px)], tmp_path / "shots", html=False, engine="office")
    assert {f["engine"] for f in rep["files"]} == {"office"}
    assert rep["summary"]["shots"] >= 2 and rep["summary"]["fatal"] == 0


@pytest.mark.needs_office
@pytest.mark.skipif(not _office("pptx"), reason="Windows の PowerPoint が無い（本物の Office が要るものは手元だけ。CI では飛ぶ）")
def test_Office_の_PowerPoint_で測って下の帯に重なる表を_P3(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    band = s.shapes.add_textbox(Inches(0.5), Inches(6.56), Inches(12), Inches(0.4))
    band.name = "詳細と注記"
    band.text_frame.text = "詳細: 見本"
    # 行の高さを小さく書いても、PowerPoint は字に合わせて伸ばす → 帯に重なる
    t = s.shapes.add_table(12, 2, Inches(0.5), Inches(4.0), Inches(12), Inches(2.4)).table
    for r in range(12):
        t.rows[r].height = Inches(0.2)
        t.cell(r, 0).text = "長い文章の行です。" * 2
    p = tmp_path / "c.pptx"
    prs.save(p)
    rep = V.Rep(p, tmp_path)
    V.check_pptx_office(p, rep)
    assert any(i["code"] == "P3" and i["level"] == "fatal" for i in rep.issues)


# ---------------------------------------------------------------- HTML の表の読みやすさ
def test_HTML_のリンク先のファイルとアンカーが無いと_T4(tmp_path):
    (tmp_path / "b.html").write_text('<html><body><main><p id="id-FN-001">x</p></main></body></html>', encoding="utf-8")
    a = tmp_path / "a.html"
    a.write_text('<html><body><main><a href="b.html#id-FN-001">ok</a><a href="b.html#id-FN-002">no</a>'
                 '<a href="c.html#id-X-1">no file</a><a href="#id-Q-01">no</a><a href="https://example.com/">ext</a>'
                 '</main></body></html>', encoding="utf-8")
    rep = V.run(tmp_path, [str(a)], tmp_path / "shots", pdf=False, html=False)
    msgs = [i["msg"] for f in rep["files"] for i in f["issues"] if i["code"] == "T4"]
    assert len(msgs) == 3 and any("id-FN-002" in m for m in msgs) and any("c.html" in m for m in msgs)


def _chromium() -> bool:
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            p.chromium.launch().close()
        return True
    except Exception:
        return False


@pytest.mark.needs_chromium
@pytest.mark.skipif(not _chromium(), reason="Playwright の Chromium が無い")
def test_HTML_の細すぎる列_固定されない見出し_薄い文字を見つけ_render_の出力は致命が出ない(tmp_path):
    rows = "".join(f"<tr><td>ID-{i}</td><td>{'長い説明の文章です。' * 3}</td>" + "<td>x</td>" * 14 + "</tr>" for i in range(20))
    bad = tmp_path / "bad.html"
    bad.write_text("<html><body><main><p style='color:#bbb'>うすい文字の段落</p>"
                   f"<table style='width:600px;table-layout:fixed'><thead><tr>{'<th>h</th>' * 16}</tr></thead>"
                   f"<tbody>{rows}</tbody></table></main></body></html>", encoding="utf-8")
    rep = V.run(tmp_path, [str(bad)], tmp_path / "shots", pdf=False)
    got = {(i["code"], i["level"]) for f in rep["files"] for i in f["issues"]}
    assert ("T1", "fatal") in got and ("T3", "warn") in got and ("H5", "fatal") in got
    shots = [s for f in rep["files"] for s in f["shots"]]
    assert any(s.endswith("__desktop-light__rows.png") for s in shots)
    # render の出力（図・表・成果物一覧）は致命が 0
    (tmp_path / "proj").mkdir()
    root = make(tmp_path / "proj")
    render.render(root, root / "deliverables", today="2026-12-19")
    rep = V.run(root, None, tmp_path / "shots2", pdf=False)
    fatal = [(f["file"], i["code"], i["msg"]) for f in rep["files"] for i in f["issues"] if i["level"] == "fatal"]
    assert fatal == []


# 表の列の幅は、業務が多く名前が長い案件で初めて崩れる（見本の短い名前では通る）。その形の案件を汎用版の CI で毎回撮る
LONG_BUSINESS = ["受注", "出荷指示・出荷実績", "物流センター在庫", "預託在庫・消費報告", "締め・請求", "回収", "マスタ管理",
                 "返品・交換の受け付け", "販売実績の集計と分析"]


def many_business_project(tmp: pathlib.Path) -> pathlib.Path:
    """業務 9 本（1 本 4 手順）の案件。担当・機能・画面・データは対の表のどの列にも値が入るように持つ。"""
    from test_render import make as make_project
    from test_system_flow import BR_PATH, DATA_MODEL, FUNCTIONAL, STAKEHOLDERS, SYS_PATH
    procs = []
    for i, name in enumerate(LONG_BUSINESS, 1):
        bp = f"BP-{i:02d}"
        procs.append(f"""  - id: {bp}
    name: {name}
    trigger: 注文が届く
    outcomes: [{{id: OC-{i}, label: {name}が終わる}}]
    flow:
      - {{id: {bp}-S01, kind: start, actor: SH-01, step: 医療機関の担当者が{name}の依頼を画面から送る, means: screen, fn: [FN-001]}}
      - {{id: {bp}-S02, actor: SH-02, step: 依頼の内容を確かめて{name}を登録する, means: screen, fn: [FN-002]}}
      - {{id: {bp}-S03, actor: system, step: {name}の結果を倉庫の管理システムへ送る, means: auto, fn: [FN-006]}}
      - {{id: {bp}-S04, actor: SH-03, step: 月末にまとめて承認する, means: screen, fn: [FN-004], next: OC-{i}}}
""")
    business = "overview: {system: 販売管理システム}\nprocesses:\n" + "".join(procs)
    return make_project(tmp, {f"{BR_PATH}/business-requirements.yaml": business, f"{BR_PATH}/stakeholders.yaml": STAKEHOLDERS,
                              f"{SYS_PATH}/functional-requirements.yaml": FUNCTIONAL, f"{SYS_PATH}/data-model.yaml": DATA_MODEL})


@pytest.mark.needs_chromium
@pytest.mark.skipif(not _chromium(), reason="Playwright の Chromium が無い")
def test_業務が多く名前が長い案件の_render_の表は列が潰れない(tmp_path):
    root = many_business_project(tmp_path)
    render.render(root, root / "deliverables", today="2026-12-19")
    # 撮る物に、潰れる形の表が入っていること（入っていなければ、下の 0 件は何も確かめていない）
    r02 = next((root / "deliverables").rglob("DOC-R02_*.html")).read_text(encoding="utf-8")
    pair = r02[r02.index("図の対の表（業務 × 担当）"):]
    pair = pair[:pair.index("</table>")]
    assert all(f"<td>{n}</td>" in pair for n in LONG_BUSINESS)
    assert 'class="flow-table bo-table"' in "".join(p.read_text(encoding="utf-8") for p in (root / "deliverables").rglob("DOC-R0*.html"))
    rep = V.run(root, None, tmp_path / "shots", pdf=False)
    fatal = [(f["file"], i["code"], i["msg"]) for f in rep["files"] for i in f["issues"] if i["level"] == "fatal"]
    assert fatal == []


@pytest.mark.needs_chromium
@pytest.mark.skipif(not _chromium(), reason="Playwright の Chromium が無い")
def test_HTML_の見出しやカードの項目名に_YAML_の項目名が出ると_T6_自分の行の_ID_は_T5_にしない(tmp_path):
    bad = tmp_path / "bad.html"
    bad.write_text('<html><body><main><table><thead><tr><th>ID</th><th>answered_on</th></tr></thead><tbody>'
                   '<tr><td id="id-SC-01">画面 <small>SC-01</small></td><td data-label="label">x</td></tr></tbody></table>'
                   '<dl><dt>本文</dt><dd>y</dd></dl></main></body></html>', encoding="utf-8")
    rep = V.run(tmp_path, [str(bad)], tmp_path / "shots", pdf=False)
    iss = [i for f in rep["files"] for i in f["issues"]]
    t6 = [i["msg"] for i in iss if i["code"] == "T6"]
    assert len(t6) == 2 and all(i["level"] == "fatal" for i in iss if i["code"] == "T6")
    assert any("answered_on" in m for m in t6) and any("label" in m for m in t6)
    assert not [i for i in iss if i["code"] == "T5"]


def test_左寄せの文字は右の空いたセルへはみ出して入れば崩れと見ず_値のあるセルで止まれば致命(tmp_path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment
    wb = Workbook()
    ws = wb.active
    for col in "ABCDE":
        ws.column_dimensions[col].width = 6
    ws["A1"] = "右の空いた列へはみ出す名前"       # B〜D が空: 幅 24 に入る
    ws["E1"] = "隣"
    ws["A2"] = "右の空いた列へはみ出す名前"       # C に値: B の分しかはみ出せない
    ws["C2"] = "値"
    ws["A3"] = "右寄せは右へはみ出さない名前です"
    ws["A3"].alignment = Alignment(horizontal="right")
    ws["B3"] = "値"
    p = tmp_path / "w.xlsx"
    wb.save(p)
    r = V.Rep(p, tmp_path)
    V.check_xlsx(p, r)
    e1 = {i["where"]: i["level"] for i in r.issues if i["code"] == "E1"}
    assert e1 == {"シート「Sheet」 A2": "fatal", "シート「Sheet」 A3": "fatal"}


def test_字の色が背景と同じセルは隠れても_E1_にしない_背景と違えば致命(tmp_path):
    """WBS の L1〜L5 の名前は、かたまりの 2 行目から字を背景の色にして見せない（2026-12-20 オーナー指摘 108）。見せない字は読めなくならない。"""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.column_dimensions["A"].width = 4.5
    for r, (font, fill) in enumerate([("FFFFFF", None), ("DDE3F5", "DDE3F5"), ("1B2733", None), ("FFFFFF", "DDE3F5")], 1):
        ws.cell(row=r, column=1, value="要件定義の名前").font = Font(color=font)
        if fill:
            ws.cell(row=r, column=1).fill = PatternFill("solid", fgColor=fill)
        ws.cell(row=r, column=2, value="隣")
    p = tmp_path / "w.xlsx"
    wb.save(p)
    r = V.Rep(p, tmp_path)
    V.check_xlsx(p, r)
    e1 = {i["where"]: i["level"] for i in r.issues if i["code"] == "E1"}
    assert e1 == {"シート「Sheet」 A3": "fatal", "シート「Sheet」 A4": "fatal"}


# ---------------------------------------------------------------- 見る文書の絞り込み（PR の CI。2026-12-21 試しの案件の PR #6 で 30 分を超えた）
def test_変わった文書だけを見て_見る側の道具か_templates_が変わったら全部():
    files, why = V.select_changed([
        "docs/02-design/01-functions/functions.yaml",                  # 原本は見ない（生成した文書で見る）
        "deliverables/30-設計/32-詳細設計/DOC-D21_機能詳細設計書/FN-001_受注登録.xlsx",
        "deliverables/30-設計/31-基本設計/DOC-D11_機能一覧/DOC-D11_機能一覧.html",
        "deliverables/30-設計/_incoming/手で直した.xlsx",             # _ で始まるフォルダは生成物ではない
        "deliverables/30-設計/~$開いている.xlsx",
        "deliverables/30-設計/図/構成図.png",                          # 文書の種類でない
        "tools/spec_check.py",                                          # 見る側の道具ではない
    ])
    assert files == ["deliverables/30-設計/31-基本設計/DOC-D11_機能一覧/DOC-D11_機能一覧.html", "deliverables/30-設計/32-詳細設計/DOC-D21_機能詳細設計書/FN-001_受注登録.xlsx"]
    assert "2 件" in why
    assert V.select_changed(["docs/02-design/x.yaml"])[0] == []                 # 変わった文書が無い
    for full in ("tools/visual_check.py", "tools/render_slides.py", "tools/line_breaks.py", "templates/slides/i01.yaml",
                 ".github/workflows/visual-check.yml"):
        files, why = V.select_changed(["deliverables/a.xlsx", full])
        assert files is None and full in why, full


def test_changed_from_は_git_の差で文書を選び_消した文書と_all_は絞らない(tmp_path, monkeypatch, capsys):
    import subprocess
    if shutil.which("git") is None:
        pytest.skip("git が無い")

    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True)

    def book(rel, text):
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        wb = Workbook()
        wb.active["A1"] = text
        wb.save(p)

    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    book("deliverables/a.xlsx", "前")
    book("deliverables/b.xlsx", "そのまま")
    book("deliverables/gone.xlsx", "消す")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "work")
    book("deliverables/a.xlsx", "後")
    book("deliverables/new.xlsx", "足した")
    (tmp_path / "deliverables/gone.xlsx").unlink()
    git("add", "-A")
    git("commit", "-q", "-m", "change")
    assert V.changed_files(tmp_path, "main") == ["deliverables/a.xlsx", "deliverables/new.xlsx"]   # 消したものは見ない

    seen = []
    monkeypatch.setattr(V, "run", lambda root, files, out, **k: seen.append(files) or
                        {"fonts_ja": 1, "files": [], "notes": [], "summary": {"files": 0, "fatal": 0, "warn": 0, "shots": 0}})
    base = ["visual_check.py", "--root", str(tmp_path), "--out", str(tmp_path / "out"), "--no-pdf", "--no-html"]
    monkeypatch.setattr("sys.argv", base + ["--changed-from", "main"])
    assert V.main() == 0
    assert seen[-1] == ["deliverables/a.xlsx", "deliverables/new.xlsx"]
    monkeypatch.setattr("sys.argv", base + ["--changed-from", "main", "--all"])
    assert V.main() == 0 and seen[-1] is None                                                    # --all は全部
    git("checkout", "-q", "main")
    monkeypatch.setattr("sys.argv", base + ["--changed-from", "main"])
    n = len(seen)
    assert V.main() == 0 and len(seen) == n                                                      # 差が無ければ撮らずに 0 で終わる
    assert "0 ファイル" in capsys.readouterr().out
    monkeypatch.setattr("sys.argv", base + ["--changed-from", "no-such-ref"])
    with pytest.raises(SystemExit):
        V.main()


def test_kind_で形式を絞ると_組の件数の和が全部の件数になる(tmp_path, monkeypatch, capsys):
    d = tmp_path / "deliverables/30-設計"
    d.mkdir(parents=True)
    for name in ("a.xlsx", "b.xlsx", "c.pptx", "d.docx", "e.html", "f.htm", "g.png"):
        (d / name).write_bytes(b"x")
    every = V.targets(tmp_path, None)
    parts = [V.targets(tmp_path, None, kinds) for kinds in (["xlsx"], ["pptx", "docx"], ["html"])]
    assert [len(p) for p in parts] == [2, 2, 2] and len(every) == 6
    assert sorted(x for p in parts for x in p) == sorted(every)
    seen = []
    monkeypatch.setattr(V, "run", lambda root, files, out, **k: seen.append((files, k.get("kinds"))) or
                        {"fonts_ja": 1, "files": [], "notes": [], "summary": {"files": 0, "fatal": 0, "warn": 0, "shots": 0}})
    monkeypatch.setattr("sys.argv", ["visual_check.py", "--root", str(tmp_path), "--kind", "pptx", "docx"])
    assert V.main() == 0 and seen[-1] == (None, ["pptx", "docx"])


def test_shard_は名前の並びで分け_合わせると全部を_1_回ずつ見る(tmp_path, monkeypatch, capsys):
    d = tmp_path / "deliverables/30-設計"
    d.mkdir(parents=True)
    for i in range(8):
        (d / f"{i}.xlsx").write_bytes(b"x")
    (d / "z.html").write_bytes(b"x")
    every = V.targets(tmp_path, None, ["xlsx"])
    parts = [V.targets(tmp_path, None, ["xlsx"], (i, 3)) for i in (1, 2, 3)]   # 形式で絞ってから分ける
    assert [[p.name for p in x] for x in parts] == [["0.xlsx", "3.xlsx", "6.xlsx"], ["1.xlsx", "4.xlsx", "7.xlsx"], ["2.xlsx", "5.xlsx"]]
    assert sorted(x for p in parts for x in p) == every and len(every) == 8
    # 変わった文書だけを見るとき（files を渡す）も、渡す順に関係なく名前の並びで分ける
    files = ["deliverables/30-設計/5.xlsx", "deliverables/30-設計/1.xlsx"]
    assert [[p.name for p in V.targets(tmp_path, files, None, (i, 3))] for i in (1, 2, 3)] == [["1.xlsx"], ["5.xlsx"], []]

    seen = []
    monkeypatch.setattr(V, "run", lambda root, files, out, **k: seen.append(k.get("shard")) or
                        {"fonts_ja": 1, "files": [], "notes": [], "summary": {"files": 0, "fatal": 0, "warn": 0, "shots": 0}})
    base = ["visual_check.py", "--root", str(tmp_path), "--kind", "xlsx"]
    monkeypatch.setattr("sys.argv", base + ["--shard", "2/3"])
    assert V.main() == 0 and seen[-1] == (2, 3)
    for bad in ("0/3", "4/3", "3", "a/b"):
        monkeypatch.setattr("sys.argv", base + ["--shard", bad])
        with pytest.raises(SystemExit):
            V.main()


def test_shard_に当たる文書が無くても_0_で終わる(tmp_path, monkeypatch, capsys):
    d = tmp_path / "deliverables"
    d.mkdir()
    wb = Workbook()
    wb.active["A1"] = "1 件だけ"
    wb.save(d / "a.xlsx")
    monkeypatch.setattr("sys.argv", ["visual_check.py", "--root", str(tmp_path), "--out", str(tmp_path / "out"), "--no-pdf", "--no-html",
                                     "--shard", "2/3"])
    assert V.main() == 0 and "0 ファイル" in capsys.readouterr().out


@pytest.mark.needs_chromium
@pytest.mark.skipif(not _chromium(), reason="Playwright の Chromium が無い")
def test_スマホのカードの欄で区切りの無い長い値も折り_頁が横に送られない(tmp_path):
    """2026-12-21 試しの案件の設計の PR（API 一覧）: 操作の欄の長い path（/api/internal/institutions/{…}/licenses/{…}/{…}）が
    スマホのカードで折れず、頁が横にスクロールした（H1 致命）。カードの欄は区切りの無い値も欄の幅で折る。"""
    long_path = "PUT /api/internal/institutions/{institution_code}/licenses/{license_type_code}/{valid_from}"
    rows = [{"id": f"API-{i:03d}", "API": "販売許可変更", "操作": long_path, "業務のエラー": "VERSION_CONFLICT"} for i in range(1, 4)]

    def build(d, css):
        (d / "assets").mkdir(parents=True)
        (d / "assets/doc.css").write_text(css, encoding="utf-8")
        (d / "api.html").write_text(render.page("API 一覧", "<h2>API</h2>" + render.table(rows), at="api.html"), encoding="utf-8")
        rep = V.run(d, [str(d / "api.html")], d / "shots", pdf=False)
        return {(i["code"], i["where"]) for f in rep["files"] for i in f["issues"] if i["level"] == "fatal"}
    rule = "table.rt>tbody.rec>tr>td{overflow-wrap:anywhere}"
    assert rule in render.CSS
    assert build(tmp_path / "now", render.CSS) == set()
    assert ("H1", "mobile-light") in build(tmp_path / "old", render.CSS.replace(rule, ""))   # 直す前の CSS では横に送られる


def test_plan_は当たる文書がある組だけを出し_HTML_の組は_Office_を入れない(tmp_path, monkeypatch, capsys):
    import json
    d = tmp_path / "deliverables/30-設計"
    d.mkdir(parents=True)
    for name in ("a.xlsx", "b.html"):
        (d / name).write_bytes(b"x")
    base = ["visual_check.py", "--root", str(tmp_path), "--plan"]
    monkeypatch.setattr(V, "run", lambda *a, **k: pytest.fail("--plan は撮らない"))
    monkeypatch.setattr("sys.argv", base)
    assert V.main() == 0
    got = json.loads(capsys.readouterr().out)["include"]                  # 標準出力は workflow が読む 1 行の JSON だけ
    assert [(g["group"], g["kinds"], g["shard"], g["office"], g["files"]) for g in got] == [
        ("xlsx-1", "xlsx", "1/2", True, 1), ("html", "html", "1/1", False, 1)]
    monkeypatch.setattr("sys.argv", base + ["--files", "deliverables/30-設計/b.html"])
    assert V.main() == 0 and [g["group"] for g in json.loads(capsys.readouterr().out)["include"]] == ["html"]
    monkeypatch.setattr(V, "changed_files", lambda root, base_ref: ["docs/a.md"])   # 成果物が変わっていない
    monkeypatch.setattr("sys.argv", base + ["--changed-from", "HEAD^1"])
    assert V.main() == 0
    out = capsys.readouterr()
    assert json.loads(out.out) == {"include": []} and "変わった文書だけ" in out.err


def test_組は全部の形式を_1_回ずつ見る():
    shards: dict[str, list[str]] = {}
    for group, kinds, shard, office in V.GROUPS:
        assert office == (kinds != ("html",)), group
        for kind in kinds:
            shards.setdefault(kind, []).append(shard)
    assert sorted(shards) == sorted(set(V.KINDS.values()))
    for kind, got in shards.items():
        assert got == [(i, len(got)) for i in range(1, len(got) + 1)], kind   # 抜けも重なりも無い


def test_jobs_で並べて撮っても_1_本のときと同じ結果になる(tmp_path, monkeypatch):
    """LibreOffice の代わりに、1 ページの PDF を書く偽の soffice を使う（並べるのは別のプロセスなので環境変数で渡す）。"""
    if sys.platform == "win32":
        pytest.skip("偽の soffice は実行権のあるスクリプト")
    d = tmp_path / "deliverables"
    d.mkdir()
    for i in range(3):
        wb = Workbook()
        wb.active["A1"] = f"{i} 冊目"
        wb.save(d / f"{i}.xlsx")
    fake = tmp_path / "soffice"
    fake.write_text(f"#!{sys.executable}\n" + textwrap.dedent("""\
        import os, pathlib, sys
        import pymupdf
        out = pathlib.Path(sys.argv[sys.argv.index("--outdir") + 1])
        doc = pymupdf.open()
        doc.new_page().insert_text((72, 72), "page")
        doc.save(str(out / (pathlib.Path(sys.argv[-1]).stem + ".pdf")))
        with open(pathlib.Path(__file__).with_name("pids"), "a") as f:
            f.write(f"{os.getppid()}\\n")
        """), encoding="utf-8")
    fake.chmod(0o755)
    monkeypatch.setenv("SOFFICE", str(fake))
    monkeypatch.setattr(V, "jp_fonts", lambda: 1)

    def result(jobs, out):
        rep = V.run(tmp_path, None, tmp_path / out, html=False, jobs=jobs)
        return rep["summary"], [(f["file"], f["engine"], f["issues"], [pathlib.Path(s).name for s in f["shots"]]) for f in rep["files"]]

    one = result(1, "one")
    assert one[0]["files"] == 3 and one[0]["shots"] >= 3
    (tmp_path / "pids").unlink()
    assert result(2, "two") == one
    pids = set((tmp_path / "pids").read_text().split())
    assert str(os.getpid()) not in pids   # 別のプロセスで変換している


def three_books(tmp_path):
    d = tmp_path / "deliverables"
    d.mkdir()
    for i in range(3):
        wb = Workbook()
        wb.active["A1"] = f"{i} 冊目"
        wb.save(d / f"{i}.xlsx")


def call_main(monkeypatch, capsys, root, *args):
    monkeypatch.setattr("sys.argv", ["visual_check.py", "--root", str(root), "--no-html", "--out", str(root / "out"), *args])
    code = V.main()
    return code, capsys.readouterr().out


@pytest.mark.parametrize("jobs", ["1", "2"])
def test_PDF_への変換に失敗したら合格にしない(tmp_path, monkeypatch, capsys, jobs):
    """見ていない文書を合格にしない。毎回失敗する偽の soffice で確かめる。"""
    if sys.platform == "win32":
        pytest.skip("偽の soffice は実行権のあるスクリプト")
    three_books(tmp_path)
    fake = tmp_path / "soffice"
    fake.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    fake.chmod(0o755)
    monkeypatch.setenv("SOFFICE", str(fake))
    monkeypatch.setattr(V, "jp_fonts", lambda: 1)
    code, out = call_main(monkeypatch, capsys, tmp_path, "--jobs", jobs)
    assert code == 1 and "致命 D0" in out and "撮影 0 枚" in out


def test_require_shots_は撮る対象が撮れなければ落とす(tmp_path, monkeypatch, capsys):
    """CI は LibreOffice を入れてから撮る。入っていないのに注意だけで通さない。手元は今までどおり注意だけ。"""
    three_books(tmp_path)
    monkeypatch.setattr(V, "soffice", lambda: None)
    monkeypatch.setattr(V, "jp_fonts", lambda: 1)
    code, out = call_main(monkeypatch, capsys, tmp_path)
    assert code == 0 and "撮る検査はしていない" in out
    code, out = call_main(monkeypatch, capsys, tmp_path, "--require-shots")
    assert code == 1 and "致命 D0" in out


# ---------------------------------------------------------------- CI が起動する条件と、全部を撮る条件
def gh_glob(pattern: str, path: str) -> bool:
    """GitHub Actions の paths の形（* は / をまたがない。** はまたぐ）。"""
    return re.fullmatch(re.escape(pattern).replace(r"\*\*", ".*").replace(r"\*", "[^/]*"), path) is not None


def not_triggering(paths: list[str]) -> list[str]:
    """全部を撮る条件（FULL_WHEN。* は / もまたぐ）のうち、その変更だけの PR で workflow が起動しないもの。"""
    return [p for p in V.FULL_WHEN if not any(gh_glob(q, p.replace("*", "x/y" if p.endswith("/*") else "x")) for q in paths)]


def workflow_paths() -> list[str]:
    import yaml
    wf = yaml.safe_load((REPO / ".github/workflows/visual-check.yml").read_text(encoding="utf-8"))
    return wf.get("on", wf.get(True))["pull_request"]["paths"]   # YAML 1.1 では on が真偽値になる


def test_全部を撮る条件は_どれも_workflow_が起動する():
    paths = workflow_paths()
    assert not_triggering(paths) == []
    assert any(gh_glob(q, f"{V.DEFAULT_DIR}/a/b.xlsx") for q in paths)
    assert not_triggering([q for q in paths if q != "tools/line_breaks.py"]) == ["tools/line_breaks.py"]   # ずれた見本では落ちる


def test_見る道具が読み込む道具は_全部を撮る条件にある():
    import fnmatch
    other = {"office_export": "本物の Office の撮影だけに使う（CI は LibreOffice で撮る）",
             "deliverable_paths": "文書の置き場を読むだけで、見え方は変えない"}
    src = (REPO / "tools/visual_check.py").read_text(encoding="utf-8")
    used = {m for m in re.findall(r"^\s*(?:from|import) (\w+)", src, re.M) if (REPO / f"tools/{m}.py").exists()}
    assert used - set(other) and [m for m in sorted(used - set(other))
                                  if not any(fnmatch.fnmatch(f"tools/{m}.py", pat) for pat in V.FULL_WHEN)] == []
