"""文書の作り（オーナー 2026-12-20）: 改版履歴・成果物の関連の図・根拠の表し方・目次と見出し・冒頭の文。"""
import subprocess

import pytest
from pptx import Presentation

import doc_map
import refs as REFS
import render
import render_forms
import render_slides as rs
import revisions as REV

CAT = {"legend": {"phases": [{"name": "計画", "letters": ["P"]}, {"name": "要件定義", "letters": ["R"]}, {"name": "設計", "letters": ["D"]}]},
       "documents": [
           {"id": "DOC-P01", "name": "PJ計画書", "feeds": [{"to": "DOC-R01", "what": "体制と日程"}]},
           {"id": "DOC-R01", "name": "業務要件定義書", "feeds": [{"to": "DOC-R02", "what": "業務要件"}, {"to": "DOC-D01", "what": "業務の流れ"}]},
           {"id": "DOC-R02", "name": "システム要件定義書", "feeds": [{"to": "DOC-D01", "what": "機能要件"}]},
           {"id": "DOC-D01", "name": "基本設計書"},
           {"id": "DOC-X02", "name": "用語集", "phase": "横断"},
           {"id": "DOC-X01", "name": "成果物一覧", "map": False}]}
INPUTS = [{"id": "RFP", "label": "RFP", "name": "販売管理の提案依頼書", "file": "rfp.md", "feeds": [{"to": "DOC-P01", "what": "目的"}]}]


def _git(root, *a):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)


# ---------------------------------------------------------------- 改版履歴
def test_改版履歴は承認のタグと改版の記録から作り_承認の前後で_check_の比べる中身が変わらない(tmp_path):
    (tmp_path / "docs/00-project").mkdir(parents=True)
    (tmp_path / "docs/a.yaml").write_text("x: 1\n", encoding="utf-8")
    (tmp_path / "docs/00-project/revisions.yaml").write_text(
        "revisions:\n  - {version: req/v1, date: 2026-12-01, summary: 初版, approved_by: SH-01}\n"
        "  - {version: req/v2, summary: 業務フローを足した, approved_by: SH-01}\n", encoding="utf-8")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "a")
    _git(tmp_path, "tag", "req/v1")
    (tmp_path / "docs/a.yaml").write_text("x: 2\n", encoding="utf-8")
    _git(tmp_path, "commit", "-qam", "b")
    name = {"SH-01": "発注元の PM"}.get
    before = REV.rows(tmp_path, "DOC-R01", "req", ["docs/a.yaml"], ("v2案", "作成中"), "2026-12-20", name)
    assert [r["version"] for r in before] == ["v1", "v2案"]
    assert before[0]["approver"] == "発注元の PM" and before[0]["date"] == "2026-12-01" and "〔原本の変更 1 件〕" in before[0]["summary"]
    assert before[1]["summary"] == "業務フローを足した" and before[1]["date"] == "2026-12-20"   # 承認の前の行に git log の数を付けない
    _git(tmp_path, "tag", "req/v2")
    after = REV.rows(tmp_path, "DOC-R01", "req", ["docs/a.yaml"], ("v2", "承認済"), "2026-12-21", name)
    assert [r["version"] for r in after] == ["v1", "v2"]
    # 承認のタグを打っても、--check の比べる中身（norm）は変わらない（作り直しを求めない）
    t = lambda rs_: render.norm(" ".join("|".join(r) for r in REV.table_rows(rs_)))
    assert t(before) == t(after)
    # スライドの指紋も同じ: 比べる指紋は同じ・作り直すかの指紋（strict）は変わる
    assert rs.revisions_digest(REV.table_rows(before)) == rs.revisions_digest(REV.table_rows(after))
    assert rs.revisions_digest(REV.table_rows(before), True) != rs.revisions_digest(REV.table_rows(after), True)
    assert "v2" in REV.lead(after) and "まだ版が無い" in REV.lead([])


def test_改版履歴のシートと_様式の改版の欄(tmp_path):
    from docx import Document
    from openpyxl import Workbook
    rows = [["v1", "2026-12-01", "初版", "発注元の PM"]]
    wb = Workbook()
    render_forms.revision_sheet(wb, rows)
    ws = wb["改版履歴"]
    assert [c.value for c in ws[3]] == ["版", "日付", "変更の概要", "承認者"] and [c.value for c in ws[4]] == rows[0]
    d = Document()
    t = d.add_table(rows=2, cols=4)
    for j, h in enumerate(["版数", "改訂日付", "改訂者", "改訂内容"]):
        t.rows[0].cells[j].text = h
    assert render_forms._fill_revision_table(d, rows)
    assert [c.text for c in d.tables[0].rows[1].cells] == ["v1", "2026-12-01", "発注元の PM", "初版"]   # 様式の列の並びに合わせる
    d2 = Document()
    assert not render_forms._fill_revision_table(d2, rows)
    render_forms._append_revisions(d2, rows, {})
    assert d2.paragraphs[-1].text == "改版履歴" and d2.tables[-1].rows[1].cells[2].text == "初版"


# ---------------------------------------------------------------- 成果物の関連の図
def _box_rects(lay):
    return [(b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"], i) for i, b in lay["boxes"].items()]


def test_関連の図はフェーズの列に並べ_線は他の箱の中を通らない():
    m = doc_map.model(CAT, INPUTS)
    assert m["docs"]["DOC-R01"]["phase"] == "要件定義" and m["docs"]["RFP"]["phase"] == doc_map.INPUT
    assert "DOC-X01" not in m["docs"] and m["docs"]["DOC-X02"]["phase"] == doc_map.CROSS
    lay = doc_map.layout(m)
    assert [h[2] for h in lay["heads"]][:2] == [doc_map.INPUT, "計画"]
    for e in lay["edges"]:
        for (x1, y1), (x2, y2) in zip(e["pts"], e["pts"][1:]):
            assert x1 == x2 or y1 == y2   # 縦・横の線だけ
            for bx1, by1, bx2, by2, i in _box_rects(lay):
                if i in (e["from"], e["to"]):
                    continue
                inside_x = max(x1, x2) > bx1 + 1 and min(x1, x2) < bx2 - 1
                inside_y = max(y1, y2) > by1 + 1 and min(y1, y2) < by2 - 1
                assert not (inside_x and inside_y), (e["from"], e["to"], i)
    txt = "".join(doc_map.position_text(m, "DOC-R01"))
    assert "PJ計画書（体制と日程）を受けて作る" in txt and "システム要件定義書" in txt and "基本設計書" in txt
    svg = doc_map.svg(lay, m, focus="DOC-R01", uid="t")
    assert svg.startswith("<svg") and "業務要件定義書" in svg


def test_この文書についての文は目録の目的_概要_読む人から():
    d = {"purpose": "業務を合意する。", "summary": "業務フロー、業務要件",
         "readers": [{"who": "発注元の業務の担当", "why": "業務と合っているかを確かめる"}]}
    got = dict(doc_map.about_sentences(d, [{"label": "RFP", "name": "提案依頼書"}]))
    assert got["目的"] == "業務を合意する。" and got["概要"] == "この文書に書いてあるのは、業務フロー、業務要件である。"
    assert got["読む人"] == "発注元の業務の担当は、業務と合っているかを確かめるために読む。" and "「RFP」は「提案依頼書」" in got["根拠の表し方"]


# ---------------------------------------------------------------- 根拠の表し方
def test_根拠の_ID_は文書の名前と節_頁で表す(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/rfp-items.yaml").write_text(
        "meta: {renders_to: [{doc: DOC-X03, part: '1'}]}\nitems:\n"
        "  - {id: RFP-018, source: {file: rfp.md, loc: '§1.3 第 1 項'}}\n  - {id: RFP-019, source: {file: rfp.md, loc: '§1.3 第 2 項'}}\n",
        encoding="utf-8")
    (tmp_path / "docs/requests.yaml").write_text(
        "meta: {renders_to: [{doc: DOC-R01, part: '4'}]}\nitems:\n  - {id: RQ-005, text: 受注}\n", encoding="utf-8")
    cat = {"documents": [{"id": "DOC-R01", "name": "業務要件定義書（スライド）", "formats": ["html"], "parts": [{"part": "1"}, {"part": "4"}]},
                         {"id": "DOC-X03", "name": "RFP対応表", "formats": ["html"], "parts": [{"part": "1"}]}]}
    R = REFS.Refs(tmp_path, cat, INPUTS)
    assert R.slide_text(["RFP-018", "RFP-019"]) == "RFP §1.3"          # 同じ節は 1 つに
    assert R.slide_text(["RQ-005"]) == "業務要件定義書 4 章"
    tok = R.slide_text(["RQ-005"], {"RQ-005"})
    assert tok == "本書 p." + REFS.PAGE_OPEN + "RQ_005" + REFS.PAGE_CLOSE    # 頁は作った後に埋める
    h = R.html(["RFP-018", "RFP-019"])
    assert 'href="#id-RFP-018"' in h and ">§1.3<" in h and 'title="販売管理の提案依頼書"' in h
    render_forms.REF = R
    try:
        assert render_forms.source_text({"file": "rfp.md", "loc": "§1.3 第 1 項"}) == "RFP §1.3 第 1 項"
    finally:
        render_forms.REF = None


# ---------------------------------------------------------------- 目次と見出し・冒頭の文
@pytest.fixture()
def deck(tmp_path):
    tpl = rs.build_template(tmp_path / "t.pptx")
    prs = Presentation(str(tpl))
    lst = prs.slides._sldIdLst
    for sid in list(lst):
        prs.part.drop_rel(sid.rId)
        lst.remove(sid)
    d = rs.Deck(prs, "DOC-T01", "試し")
    d.add("表紙", "試し")
    return d


def test_目次は章_節_項の番号と頁を持ち_本文の見出しが目次と合う(deck, tmp_path):
    at = len(deck.prs.slides)
    deck.front = False
    deck.chapter_slide("目的と範囲")
    deck.section("目的")
    with rs.with_lead(deck, "目的を文で示す。"):
        deck.add("図・表", "目的: 3 つ")
    deck.section("付録だけの節")          # 枚を作らない節は目次に出さず、番号も飛ばさない
    deck.section("業務フロー")
    deck.sub("受注")
    deck.add("図・表", "受注の流れ")
    deck.sub("請求")
    deck.add("図・表", "請求の流れ")
    rs.toc_pages(deck, at)
    deck.finish()
    p = tmp_path / "d.pptx"
    deck.prs.save(p)
    prs = Presentation(str(p))
    toc = [sh.text_frame.text for sh in list(prs.slides)[1].shapes if sh.name == "目次の項目"]
    assert toc == ["1. 目的と範囲", "1-1 目的", "1-2 業務フロー", "1-2-1 受注", "1-2-2 請求"]
    pages = [sh.text_frame.text for sh in list(prs.slides)[1].shapes if sh.name == "目次の頁"]
    assert pages == ["p.3", "p.4", "p.5", "p.5", "p.6"]
    heads = [next((x.text_frame.text for x in s.shapes if x.name == "見出し"), None) for s in prs.slides]
    assert heads[3:] == ["1-1 目的", "1-2-1 受注", "1-2-2 請求"]
    assert rs.toc_mismatches(prs) == []
    rs.REF = REFS.Refs()
    rs.REF.home["RQ-005"] = ("DOC-T01", "4")
    s3 = list(prs.slides)[4]
    tb = rs.textbox(s3, 0, 0, rs.Inches(3), rs.Inches(0.3), "RQ-005")   # この ID の行がある枚（5 枚目）
    tb2 = rs.textbox(list(prs.slides)[3], 0, 0, rs.Inches(3), rs.Inches(0.3), rs.REF.slide_text(["RQ-005", "RFP-001"], {"RQ-005"}))
    tmp = rs.Deck(prs, "DOC-T01", "試し")
    rs.fill_pages(tmp)
    assert tb2.text_frame.text == "本書 p.5・RFP"                    # 頁を埋め、後ろの根拠との区切りは残す
    lead = next(x for x in list(prs.slides)[3].shapes if x.name == "冒頭の文")
    assert lead.text_frame.text == "目的を文で示す。" and rs.BODY_TOP == rs.Inches(1.2)   # 節を出たら本文の上端を戻す
    # 見出しを書き換えると致命
    sh = next(x for x in list(prs.slides)[4].shapes if x.name == "見出し")
    sh.text_frame.text = "1-9 無い項目"
    bad = rs.toc_mismatches(prs)
    assert bad and bad[0]["kind"] == "見出しが目次に無い" and bad[0]["fatal"]


def test_文の無い枚_表だけ_は警告_冒頭の文があれば出ない(deck):
    deck.front = False
    deck.section("表")
    s = deck.add("図・表", "表だけ")
    rs.table(s, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, ["a", "b"], [["1", "2"]])
    with rs.with_lead(deck, "表の読み方を書く。"):
        s2 = deck.add("図・表", "文と表")
        rs.table(s2, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, ["a", "b"], [["1", "2"]])
    got = rs.bare_slides(deck.prs)
    assert [w["slide"] for w in got] == [2]


# ---------------------------------------------------------------- 統合（PJ の運営・決定の要約・「2.1」の部・決定の記録の Excel）
def test_HTML_の目次は_2_1_の部を章の節の続きに振り_最初に出す項目と決定の要約も節にする():
    d = {"id": "DOC-T02", "name": "試し", "parts": [
        {"part": "1", "name": "計画", "first_keys": ["project_goals"], "summaries": ["decisions"]},
        {"part": "2", "name": "機能"}, {"part": "2.1", "name": "画面"}]}
    srcs = {"docs/plan.yaml": {"meta": {"title": "PJ 計画"}, "project_goals": {"policy": "守る", "items": [
                {"aspect": "納期", "goal": "期日に稼働する", "criteria": "動かない", "measure": "予実", "when": "毎月"}]},
                                "meetings": [{"name": "定例"}]},
            "docs/fr.yaml": {"meta": {"title": "機能要件"}, "items": [{"id": "FN-001", "name": "受注"}]},
            "docs/sc.yaml": {"meta": {"title": "画面一覧"}, "items": [{"id": "SC-01", "name": "受注の画面"}]},
            "docs/00-project/decisions.yaml": {"items": [{"id": "DC-001", "decision": "決めた", "affects": ["FN-001"]}]}}
    parts = {("DOC-T02", "1"): ["docs/plan.yaml", "docs/00-project/decisions.yaml"], ("DOC-T02", "2"): ["docs/fr.yaml"],
             ("DOC-T02", "2.1"): ["docs/sc.yaml"]}
    h = render.document_html(d, parts, srcs, set(), {"name": "T"}, "v1案", "2026-12-20")
    nav = h[h.index('<nav class="toc"'):h.index("</nav>")]
    import re
    got = [(n, t) for n, t in re.findall(r"<span>([^<]*)</span>([^<]*)</a>", nav) if n]
    nos = [n for n, _ in got]
    assert len(nos) == len(set(nos)), got                                    # 同じ番号が 2 つ無い
    assert ("1-1", "PJ の目標と達成基準（開発側）") in got and ("1-2", "PJ 計画") in got
    assert ("1-3", "決定の記録（要約）") in got and ">決めた<" not in h.split("決定の記録（要約）")[0]   # 決定は要約だけ
    assert ("2-1", "機能要件") in got and ("2-2", "画面") in got and ("2-2-1", "画面一覧") in got


def test_決定の記録の_Excel_にも改版履歴のシート(tmp_path):
    import openpyxl
    render_forms.REVISIONS = [["v1", "2026-12-01", "初版", "発注元の PM"]]
    try:
        render.decisions_xlsx({"items": [{"id": "DC-001", "decision": "決めた", "decided_on": "2026-12-01"}]},
                              tmp_path / "d.xlsx", "2026-12-20", {"id": "DOC-P14"}, {})
    finally:
        render_forms.REVISIONS = None
    wb = openpyxl.load_workbook(tmp_path / "d.xlsx")
    assert "改版履歴" in wb.sheetnames and wb["改版履歴"].cell(4, 3).value == "初版"


def test_決定と問合せの根拠は一覧の名前と_No_で出し_ID_を並べない(tmp_path):
    (tmp_path / "docs/00-project").mkdir(parents=True)
    (tmp_path / "docs/00-project/decisions.yaml").write_text(
        "meta: {renders_to: [{doc: DOC-P14, part: '1'}, {doc: DOC-R01, part: '7'}]}\nitems:\n"
        "  - {id: DC-001, decision: 稼働日を決めた}\n  - {id: DC-004, decision: 体制を決めた}\n", encoding="utf-8")
    cat = {"documents": [{"id": "DOC-P14", "name": "決定の記録", "formats": ["html", "xlsx"], "parts": [{"part": "1"}]},
                         {"id": "DOC-R01", "name": "業務要件定義書", "formats": ["html"], "parts": [{"part": "1"}, {"part": "7"}]}]}
    R = REFS.Refs(tmp_path, cat, INPUTS)
    assert R.place("DC-004") == ("決定の記録", "No.4") and REFS.list_no("INQ-027") == "27"
    assert R.slide_text(["DC-001", "DC-004"]) == "決定の記録 No.1・No.4"
    assert R.in_list("DC-001") and not R.in_list("FN-001")
    old = render.REF
    render.REF = R
    try:
        h = render.ref_cell("basis", ["DC-001", "DC-004"])          # 根拠の列
        assert ">No.1<" in h and ">DC-001<" not in h
        h2 = render.ref_cell("decision", ["DC-001"])               # 決定の番号だけの列も同じ形
        assert "決定の記録" in h2 and ">DC-001<" not in h2
        assert "FN-001" in render.ref_cell("functions", ["FN-001"])   # 機能などは今までどおり
        assert "決定の記録" in render.aux_html("decision", ["DC-001"])
        assert render.ref_cell("根拠", "DC-004").count("No.4") == 1   # 生成器が見出しを日本語にした表の「根拠」の列
    finally:
        render.REF = old
