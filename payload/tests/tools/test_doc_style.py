"""自前の様式（DOC-P01・R01・X01・P11 など）の Word・Excel・HTML が templates/style.yaml の体裁（字体・色・表）にそろうこと。
公的な様式に足すシート（出典と生成）も同じ体裁。PowerPoint は test_render_slides.py が見る。"""
import pathlib
import re

import doc_style as ST
import render
from test_render import FILES, make, one

STYLE = ST.load()
FONT = STYLE["font"]["family"]
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def hexof(name: str) -> str:
    return STYLE["color"][name].lstrip("#").upper()


def test_style_yaml_を読み_色と_pt_を返す():
    assert ST.color("indigo") == hexof("indigo") and ST.hex("ink") == "#" + hexof("ink")
    assert ST.pt("table", "word") == float(STYLE["size"]["table"]["word"])
    assert ST.pt("table", "excel") >= STYLE["size"]["min"]
    assert FONT in ST.font_css() and STYLE["font"]["family_en"] in ST.font_css()


def test_Word_は字体が_BIZ_UDP_で_東アジアの字体も_表は縦罫なし_見出しの網と藍の線(tmp_path):
    from docx import Document
    root = make(tmp_path, FILES)
    out = tmp_path / "out"
    render.render(root, out, today="2026-12-19")
    d = Document(one(out, "DOC-R02", "docx"))
    for name in ("Normal", "Title", "Heading 1", "Heading 2", "Heading 3"):
        rf = d.styles[name].element.rPr.find(f"{W}rFonts")
        assert rf.get(f"{W}eastAsia") == FONT and rf.get(f"{W}ascii") == FONT, name
        assert rf.get(f"{W}eastAsiaTheme") is None and rf.get(f"{W}asciiTheme") is None, name
    assert d.styles["Normal"].font.size.pt == STYLE["size"]["body"]["word"]
    sec = d.sections[0]
    assert round(sec.left_margin.mm) == STYLE["page"]["word"]["margin_mm"] and round(sec.page_width.mm) in (210, 297)
    assert d.tables
    for t in d.tables:
        tblPr = t._tbl.tblPr
        assert tblPr.find(f"{W}tblStyle") is None                       # 表のスタイル（格子・縞）は使わない
        b = tblPr.find(f"{W}tblBorders")
        assert b.find(f"{W}insideV").get(f"{W}val") == "nil"            # 縦罫なし
        assert b.find(f"{W}left").get(f"{W}val") == "nil" and b.find(f"{W}right").get(f"{W}val") == "nil"   # 外枠なし
        assert b.find(f"{W}insideH").get(f"{W}color") == hexof("rule")  # 行の区切りは罫の色
    t = next(t for t in d.tables if t.rows[0]._tr.trPr is not None and t.rows[0]._tr.trPr.find(f"{W}tblHeader") is not None)
    shd = t.rows[0].cells[0]._tc.tcPr.find(f"{W}shd")
    assert shd.get(f"{W}fill") == hexof("indigo_light")                 # 見出しの行は薄い藍の網
    bottom = t.rows[0].cells[0]._tc.tcPr.find(f"{W}tcBorders").find(f"{W}bottom")
    assert bottom.get(f"{W}color") == hexof("indigo")                   # 見出しの下は藍の線
    assert all(r.bold for r in t.rows[0].cells[0].paragraphs[0].runs)
    sizes = {r.font.size.pt for tb in d.tables for row in tb.rows for c in row.cells for p in c.paragraphs for r in p.runs if r.font.size}
    assert sizes and min(sizes) >= STYLE["size"]["min"]                 # 9pt の表は無くなった


def test_Word_の表は_空欄を横棒_TBD_だけ太字と下線_ID_は折り返さない幅():
    from docx import Document
    import doc_layout as DL
    d = Document()
    ST.word_document(d)
    t = d.add_table(rows=1, cols=3)
    for j, x in enumerate(["ID", "本文", "件数"]):
        t.rows[0].cells[j].text = x
    c = t.add_row().cells
    c[0].text, c[1].text, c[2].text = "RFP-018", "日は TBD（案）" + "長い本文" * 30, "1,200"
    c = t.add_row().cells
    c[0].text, c[1].text, c[2].text = "RFP-019", "", "3"
    DL.fit_table(d, t)
    ST.word_table(t, id_col=0)
    runs = t.rows[1].cells[1].paragraphs[0].runs
    tbd = [r for r in runs if r.text == "TBD"]
    assert tbd and tbd[0].bold and tbd[0].underline
    assert not any(r.underline for r in runs if r.text != "TBD")        # 前後の文は元のまま
    assert t.rows[2].cells[1].text == STYLE["table"]["empty"]           # 空欄は横棒
    assert t.rows[1].cells[0].paragraphs[0].runs[0].bold                # ID は太字
    assert str(t.rows[1].cells[2].paragraphs[0].alignment).endswith("RIGHT (2)")   # 数は右寄せ
    w0 = int(t._tbl.tblGrid.findall(f"{W}gridCol")[0].get(f"{W}w"))
    assert w0 >= 7 * ST.pt("table", "word") * 0.72 * 20                 # RFP-018 が 1 行に収まる幅


def test_Excel_は字体と見出しの網_縦罫なし_見出しの行の固定_横向き(tmp_path):
    from openpyxl import load_workbook
    root = make(tmp_path, FILES)
    out = tmp_path / "out"
    render.render(root, out, today="2026-12-19")
    for path, sheet in ((one(out, "DOC-P11", "xlsx"), "問合せ一覧"), (out / "DOC-X01_成果物一覧.xlsx", "成果物一覧")):
        wb = load_workbook(path)
        ws = wb[sheet]
        h, b = ws.cell(row=1, column=1), ws.cell(row=2, column=1)
        assert h.font.name == FONT and h.font.b and h.fill.fgColor.rgb.endswith(hexof("indigo_light"))
        assert h.border.bottom.color.rgb.endswith(hexof("indigo"))
        assert b.font.name == FONT and b.font.sz == STYLE["size"]["table"]["excel"] and b.font.b   # 1 列目は ID（太字）
        assert all(getattr(side, "style", None) is None for side in (b.border.left, b.border.right))   # 縦罫なし
        assert b.border.bottom.color.rgb.endswith(hexof("rule"))
        assert ws.freeze_panes and ws.print_title_rows
        assert ws.page_setup.orientation == "landscape" and ws.page_setup.fitToWidth == 1
        assert wb._fonts[0].name == FONT                                  # 空のセル・後で足す行も同じ字体
        if "出典と生成" in wb.sheetnames:   # 成果物一覧（と様式に流し込んだ Excel）の末尾に足すシート
            src = wb["出典と生成"]["A1"]
            assert src.font.name == FONT and src.font.color.rgb.endswith(hexof("indigo"))


def test_HTML_の色と字体は_style_yaml_から作る_拡大の帯も藍():
    css = render.CSS
    assert "@@" not in css
    assert f'"{STYLE["font"]["family_en"]}"' in css.split("body{", 1)[1].split("}", 1)[0]
    root = css.split(":root{", 1)[1].split("}", 1)[0]
    assert f"--text:#{hexof('ink')}" in root and f"--accent:#{hexof('indigo')}" in root and f"--bg2:#{hexof('indigo_light')}" in root
    dark = css.split("prefers-color-scheme:dark){:root{", 1)[1].split("}", 1)[0]
    assert "--head:" in dark and "--accent:" in dark
    assert re.search(r"thead th\{[^}]*border-bottom:2px solid var\(--head\)", css)
    assert "nth-of-type(even)>tr>td{background" not in css                # 縞なし
    assert f"background:#{hexof('indigo')};color:#fff" in css             # 図の拡大の帯
    assert render.linkify("日は TBD") == '日は <b class="tbd">TBD</b>'


def test_図の字体も_style_yaml():
    import diagrams
    assert STYLE["font"]["family_en"] in diagrams.FONT and '"' not in diagrams.FONT


PLAN = """
    meta: {title: PJ 計画, renders_to: [{doc: DOC-P01, part: "1"}]}
    schedule:
      - {wbs: "1", task: 要件定義, start: "2027-03-01", end: TBD}
      - {wbs: "1.1", task: 業務要件, start: "2027-03-01", end: "2027-04-30"}
      - {wbs: "2", task: 設計, start: TBD, end: TBD}
    milestones: [{name: 要件の承認, date: "2027-05-31", gate: req/v1}]
"""
MS = """
    master_schedule:
      from: "2027-03"
      to: "2027-10"
      phases:
        - {id: PH-1, name: 要件定義, start: "2027-03", end: "2027-05", wbs: ["1"], gate: req/v1, status: 仮}
        - {id: PH-2, name: 設計, start: "2027-06", end: TBD, wbs: ["2"], gate: spec/v1, inquiry: INQ-027}
"""


def test_大日程は_master_schedule_から月ごとの印を作り_無ければ_WBS_の一番上の階層から作る():
    import textwrap
    import yaml
    plan = yaml.safe_load(textwrap.dedent(PLAN) + textwrap.dedent(MS))
    ms = render.master_schedule(plan)
    assert ms["months"][0] == (2027, 3) and ms["months"][-1] == (2027, 10) and not ms["derived"]
    req, des = ms["phases"]
    assert [req["marks"].get((2027, m)) for m in (3, 4, 5, 6)] == ["fill", "fill", "end", None]   # 最後の月が▶
    assert des["marks"][(2027, 6)] == "fill" and des["marks"][(2027, 7)] == "tbd"                   # 終わりが TBD → 次の月に「未決」
    assert req["span"] == "2027-03〜2027-05（仮）"
    plan2 = yaml.safe_load(textwrap.dedent(PLAN))
    ms2 = render.master_schedule(plan2)
    assert ms2["derived"] and [p["name"] for p in ms2["phases"]] == ["要件定義", "設計"]
    assert ms2["phases"][0]["marks"][(2027, 5)] == "tbd"          # 子の終わりは 4 月まで・上の行の終わりは TBD
    assert ms2["phases"][1]["span"] == "TBD" and ms2["milestones"][0]["at"] == (2027, 5)
    assert "WBS から作った" in render.schedule_note(ms2)


def test_PJ_計画書の_Word_は横向きの節に大日程の表_Excel_は大日程のシート(tmp_path):
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from openpyxl import load_workbook
    root = make(tmp_path, {"docs/01-requirements/04-plan/plan.yaml": PLAN + MS})
    out = tmp_path / "out"
    render.render(root, out, today="2026-12-19")
    d = Document(one(out, "DOC-P01", "docx"))
    assert [s.orientation for s in d.sections][:3] == [WD_ORIENT.PORTRAIT, WD_ORIENT.LANDSCAPE, WD_ORIENT.PORTRAIT]
    t = next(t for t in d.tables if t.rows[0].cells[0].text == "フェーズ")
    head = [c.text for c in t.rows[0].cells]
    assert head[:3] == ["フェーズ", "期間", "フェーズゲート"] and head[3] == "2027\n3月" and len(head) == 3 + 8
    row = [c.text for c in t.rows[1].cells]
    assert row[0] == "要件定義" and row[2] == "要件定義 v1" and row[5] == "▶" and row[3] == ""
    assert t.rows[1].cells[3]._tc.tcPr.find(f"{W}shd").get(f"{W}fill") == hexof("indigo_light")
    assert t.rows[1].cells[5]._tc.tcPr.find(f"{W}shd").get(f"{W}fill") == hexof("indigo")       # 矢羽根の先
    assert t.rows[2].cells[3 + 4].text == "未決"
    assert t.rows[3].cells[0].text == "◆ 要件の承認" and t.rows[3].cells[3 + 2].text == "◆"
    assert "master_schedule" not in "".join(p.text for p in d.paragraphs if p.style.name.startswith("Heading"))
    wb = load_workbook(one(out, "DOC-P01", "xlsx"))
    ws = wb["大日程"]
    assert ws.cell(row=1, column=1).value == "フェーズ" and ws.cell(row=1, column=3 + 8).value == "フェーズゲート"
    assert ws.cell(row=2, column=5).value == "▶" and ws.cell(row=2, column=5).fill.fgColor.rgb.endswith(hexof("indigo"))
    assert ws.cell(row=2, column=3).fill.fgColor.rgb.endswith(hexof("indigo_light"))
    assert ws.cell(row=3, column=7).value == "未決" and ws.cell(row=3, column=7).border.left.style == "dashed"
    assert ws.cell(row=4, column=5).value == "◆" and ws.cell(row=2, column=11).value == "要件定義 v1"
    assert ws.page_setup.orientation == "landscape" and ws.page_setup.fitToWidth == 1 and ws.freeze_panes == "C2"
    assert len({ws.column_dimensions[c].width for c in "CDEFGHIJ"}) == 1   # 月の列の幅はそろえる
