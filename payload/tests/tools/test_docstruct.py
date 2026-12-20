"""文書の作り（オーナー 2026-12-20）: 改版履歴・成果物の関連の図・根拠の表し方・目次と見出し・冒頭の文。"""
import itertools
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
           {"id": "DOC-D01", "name": "方式設計書"},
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
    assert "PJ計画書（体制と日程）を受けて作る" in txt and "システム要件定義書" in txt and "方式設計書" in txt
    svg = doc_map.svg(lay, m, focus="DOC-R01", uid="t")
    assert svg.startswith("<svg") and "業務要件定義書" in svg


def _segs(e):
    return list(itertools.pairwise(e["pts"]))


def test_関連の図の同じ列の線は箱の左に束ねず_1_つなら下辺から上辺_2_つ以上なら下げた箱へ幹から入れる():
    """オーナー指摘 2026-12-20「下に向かう線が左から下に全部出ているから矢印がごちゃごちゃしている」。"""
    cat = {"legend": {"phases": [{"name": "要件定義", "letters": ["R"]}, {"name": "基本設計", "letters": ["D"]}]},
           "documents": [
               {"id": "DOC-R01", "name": "業務要件定義書", "feeds": ["DOC-R02"]},
               {"id": "DOC-R02", "name": "システム要件定義書", "feeds": ["DOC-R11", "DOC-R12", "DOC-R13", "DOC-D01"]},
               {"id": "DOC-R11", "name": "非機能の表"}, {"id": "DOC-R12", "name": "要件定義書 様式"}, {"id": "DOC-R13", "name": "方針書"},
               {"id": "DOC-D01", "name": "方式設計書"}]}
    m = doc_map.model(cat)
    lay = doc_map.layout(m)
    bx, ed = lay["boxes"], {(e["from"], e["to"]): e for e in lay["edges"]}
    a, b = bx["DOC-R01"], bx["DOC-R02"]
    (p1, p2), = _segs(ed[("DOC-R01", "DOC-R02")])   # 子が 1 つ: 真下に置いて下辺 → 上辺の 1 本
    assert p1[0] == p2[0] and p1[1] == a["y"] + a["h"] and p2[1] == b["y"] and a["x"] < p1[0] < a["x"] + a["w"]
    kids = ["DOC-R11", "DOC-R12", "DOC-R13"]
    assert [k for k in m["order"] if k in kids] == kids and all(bx[k]["x"] == b["x"] + doc_map.INDENT for k in kids)   # 1 段下げる
    trunk = {e["pts"][0] for k in kids for e in [ed[("DOC-R02", k)]]}
    assert len(trunk) == 1 and next(iter(trunk))[1] == b["y"] + b["h"]   # 3 本とも元の下辺の同じ点から出る幹
    for k in kids:
        pts = ed[("DOC-R02", k)]["pts"]
        assert pts[-1] == (bx[k]["x"], pts[-1][1]) and bx[k]["y"] < pts[-1][1] < bx[k]["y"] + bx[k]["h"]   # 左辺へ入る
        assert all(x < b["x"] + doc_map.INDENT for x, _ in pts[:-1])   # 幹は下げた箱の左の空き（列の間の通り道を使わない）
    d = ed[("DOC-R02", "DOC-D01")]["pts"]
    assert d[0][0] == b["x"] + b["w"] and d[-1][0] == bx["DOC-D01"]["x"]   # 次の列へは右辺 → 左辺
    assert not any(x < b["x"] for e in lay["edges"] for x, _ in e["pts"]), "左の通り道に同じ列の線を出さない"
    # 位置づけの図（線をこの文書のものだけにする）でも、箱の並びは成果物一覧の図と同じ
    fm = doc_map.fold(m, "DOC-R13")
    assert [k for k in doc_map.layout(fm)["boxes"] if k.startswith("DOC-R")] == [k for k in lay["boxes"] if k.startswith("DOC-R")]


def test_関連の図の横軸は工程の名前で_RFP_は提案の列_分けた版は同じフェーズの見出しの下():
    cat = {"legend": {"phases": doc_map.DEFAULT_PHASES},
           "documents": [
               {"id": "DOC-P01", "name": "PJ計画書", "feeds": ["DOC-R02"]},
               {"id": "DOC-R02", "name": "システム要件定義書", "feeds": ["DOC-D01"]},
               {"id": "DOC-R02-SS01", "name": "システム要件定義書 受注", "split_of": "DOC-R02", "split_label": "サブシステム別"},
               {"id": "DOC-D01", "name": "方式設計書"}]}
    m = doc_map.model(cat, [{"id": "RFP", "label": "RFP", "name": "提案依頼書", "feeds": ["DOC-P01"]}])
    names = [p["name"] for p in doc_map.DEFAULT_PHASES]
    assert names == ["提案", "プロジェクト計画", "要件定義", "基本設計", "詳細設計", "実装", "テスト", "移行"]
    assert m["docs"]["RFP"]["phase"] == "提案" and m["phases"].count("提案") == 1
    lay = doc_map.layout(m)
    assert [h[2] for h in lay["heads"]] == ["提案", "プロジェクト計画", "要件定義", "基本設計"]   # 分けた版の列も見出しは「要件定義」1 つ
    r, ss = lay["boxes"]["DOC-R02"], lay["boxes"]["DOC-R02-SS01"]
    head = next(h for h in lay["heads"] if h[2] == "要件定義")
    assert ss["x"] > r["x"] + r["w"] and ss["x"] + ss["w"] <= head[0] + head[1] + 0.01
    txt = "".join(doc_map.position_text(m, "DOC-R02-SS01"))
    assert "要件定義のフェーズの成果物（サブシステム別の版" in txt and "提案のフェーズ" not in "".join(doc_map.position_text(m, "RFP"))
    fm = doc_map.fold(m, "DOC-P01")   # 分けた版の列は、畳んでも同じ名前の細い列を 2 本並べない
    assert [f[2] for f in doc_map.layout(fm)["folds"]].count("要件定義") <= 1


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


# ---------------------------------------------------------------- 見出し・冒頭の文で低くなった本文に、大日程・位置づけ・見積の前提を収める
SLACK = rs.Inches(0.1)   # 下の帯との間に残す余裕（LibreOffice の測り。PowerPoint の字の幅の差を見込む）
LONG_LEAD = "この節の冒頭の文。" * 12   # 2〜3 行になる冒頭の文


def _band_slack(slide):
    """図（名前に「:」）・表の下端と、下の帯（詳細と注記）の上端の間（EMU）。表は字の見積もりの高さと行の高さの大きい方で測る。"""
    note = next((x.top for x in slide.shapes if x.name == "詳細と注記"), rs.NOTE_TOP)
    worst = None
    for x in slide.shapes:
        if x.width is None or x.name == "詳細と注記" or not (x.has_table or ":" in x.name):
            continue
        bot = x.top + x.height
        if x.has_table:
            cw = [c.width for c in x.table.columns]
            need = 0
            for r in x.table.rows:   # 結合した升は、またがる列の幅の合計で測る
                ws = [sum(cw[j:j + c.span_width]) if c.is_merge_origin else cw[j] for j, c in enumerate(r.cells)]
                need += max(rs.row_height([c.text for c in r.cells], ws, rs.SIZES["table"]), r.height)
            bot = x.top + need
        worst = note - bot if worst is None else min(worst, note - bot)
    return worst


def _plan10():
    names = ["提案と契約", "要件定義", "設計", "実装（単体のテストを含む）", "結合テスト", "総合テスト", "受入テスト", "移行のリハーサル", "切り替え", "稼働の後の支え"]
    phases = [{"id": f"PH-{k + 1:02d}", "name": n, "start": f"2027-{k + 1:02d}", "end": f"2027-{k + 2:02d}"} for k, n in enumerate(names)]
    phases[1]["gate"], phases[2]["gate"] = "req/v1 要件の承認", "spec/v1 設計の承認"
    ms = [{"name": f"里程標の名前 {k + 1}", "date": f"{2027 + (k + 1) // 12}-{(k + 1) % 12 + 1:02d}-15"} for k in range(14)]
    return {"master_schedule": {"phases": phases, "from": "2027-01", "to": "2028-04"}, "milestones": ms}


@pytest.mark.parametrize("scale", [rs.ROW_SCALE_BASE, rs.ROW_SCALE_BASE + 0.18])   # PowerPoint の測りで倍率を 3 回上げても
def test_見出しと冒頭の文のある大日程はフェーズ_10_と里程標_14_でも下の帯との間を空ける(deck, tmp_path, scale, monkeypatch):
    monkeypatch.setattr(rs, "ROW_SCALE", scale)
    deck.front = False
    deck.section("大日程")
    model = rs.schedule_model(_plan10())
    with rs.with_lead(deck, LONG_LEAD):
        s = deck.add("図・表", rs.schedule_title(model), note="未確認の注記")
        gs = rs.draw_schedule(s, model, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, rs.BODY_BOTTOM - rs.BODY_TOP)
        top = rs.BODY_TOP
    assert gs.top >= top
    assert _band_slack(s) >= SLACK
    dia = [x for x in s.shapes if x.name.startswith("里程標:")]
    assert len(dia) == 14 and all(x.top + x.height <= rs.NOTE_TOP - SLACK for x in dia)
    # 里程標の行は「里程標」の字が入る高さ（低いと PowerPoint が行を伸ばす）
    last = gs.table.rows[len(gs.table.rows) - 1]
    assert last.height >= rs.row_height(["里程標"], [gs.table.columns[0].width], rs.SIZES["table"])
    p = tmp_path / "s.pptx"
    deck.prs.save(p)
    assert [x for x in rs.check_pptx(p, toc=False) if "下" in x["kind"]] == []


def _cat(n_plan):
    docs = [{"id": f"DOC-P{k + 1:02d}", "name": f"計画の成果物 {k + 1}"} for k in range(n_plan)]
    docs[0]["feeds"] = [{"to": f"DOC-P{k + 1:02d}", "what": "計画"} for k in range(1, n_plan)] + [{"to": "DOC-R01", "what": "体制"}]
    docs += [{"id": "DOC-R01", "name": "業務要件定義書", "feeds": [{"to": "DOC-D01", "what": "業務要件"}]}, {"id": "DOC-D01", "name": "方式設計書"}]
    return {"legend": CAT["legend"], "documents": docs}


@pytest.mark.parametrize("n_plan", [6, 14])
def test_位置づけの図は冒頭の文の下に収め_箱が多い列は間を詰め_それでも入らなければ_2_列に分ける(deck, tmp_path, n_plan):
    rs.REF = REFS.Refs()
    cat = _cat(n_plan)
    rs.front_pages(deck, tmp_path, cat, "DOC-P01", [])
    s = next(x["slide"] for x in deck.slides if x["title"] == "この文書の位置づけ")
    lead = next(x for x in s.shapes if x.name == "冒頭の文")
    boxes = [x for x in s.shapes if x.name.startswith("文書:")]
    assert len(boxes) == n_plan + 1                      # 設計の列（この文書とつながらない）は畳む
    assert min(x.top for x in boxes) >= lead.top + lead.height
    assert _band_slack(s) >= SLACK
    heads = [x.text_frame.text for x in s.shapes if x.name == "フェーズ"]
    assert heads == ["計画", "要件定義"]                 # 列を分けても見出しは 1 つ
    assert [x.text_frame.text for x in s.shapes if x.name == "畳んだ列の名前"] == ["設計"]
    cols = {x.left + x.width for x in boxes}   # 列の右端（下げた箱も右端はそろう）
    assert (len(cols) > 2) == (n_plan == 14)             # 6 つは箱の間を詰めるだけで入る。14 は計画の列を分ける
    assert rs.line_crossings(s) == []                    # 分けても線は箱の字を横切らない


def test_見積の前提の_2_段は冒頭の文の下から始め_仮の札は文と重ねない(deck, tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/estimate.yaml").write_text(
        "method: {status: 仮, common_assumptions: [開発側の人数は月ごとに数える, 保守は含めない]}\n"
        "items: [{wbs: '1.1', effort_days: 10}, {wbs: '2.1', effort_days: 20}]\n", encoding="utf-8")
    (tmp_path / "docs/plan.yaml").write_text("schedule: [{wbs: '1', task: 要件定義}, {wbs: '2', task: 設計}]\n", encoding="utf-8")
    deck.front = False
    deck.section("見積")
    with rs.with_lead(deck, "見積もりの金額を、内訳ごとに示す。"):
        rs.r_money(deck, tmp_path, {"source": {"estimate": "docs/estimate.yaml", "plan": "docs/plan.yaml"}})
    for d in deck.slides:
        s = d["slide"]
        lead = next((x for x in s.shapes if x.name == "冒頭の文"), None)
        if lead is None:
            continue
        lb, lr = lead.top + lead.height, lead.left + lead.width
        for x in s.shapes:
            if x.name in ("冒頭の文", "見出し", "詳細と注記") or (x.is_placeholder and x.placeholder_format.idx == 0) or x.width is None:
                continue
            assert not (x.top < lb and x.top + x.height > lead.top and x.left < lr and x.left + x.width > lead.left), (d["title"], x.name)
    assert any(d["title"].startswith("見積の前提") for d in deck.slides)
    assert any(x.name == "印:仮（数字は案）" for d in deck.slides for x in d["slide"].shapes)


# ---------------------------------------------------------------- 試しの案件の指摘（2026-12-20 夜）
def test_見積の単価は原本の_1_人日の単価か単金の日割りで_合計の注記は前提の側(deck, tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/plan.yaml").write_text("schedule: [{wbs: '1', task: 要件定義}]\n", encoding="utf-8")
    (tmp_path / "docs/estimate.yaml").write_text(
        "method: {day_rate: 50000, assumed_total: {days: 10, note: 提案と契約を除く}, common_assumptions: [保守は含めない]}\n"
        "items: [{wbs: '1.1', effort_days: 10}]\n", encoding="utf-8")
    deck.front = False
    rs.r_money(deck, tmp_path, {"source": {"estimate": "docs/estimate.yaml", "plan": "docs/plan.yaml"}})
    titles = [d["title"] for d in deck.slides]
    assert any("1 人日の単価 50,000 円 = 500,000 円" in t for t in titles), titles
    assert not any("未定" in t for t in titles)
    pre = next(d["slide"] for d in deck.slides if d["title"].startswith("見積の前提"))
    inc, exc = [p.text_frame.text for p in pre.placeholders if p.placeholder_format.idx != 0][:2]
    assert "見積の合計は 10 人日（提案と契約を除く）" in inc and "見積の合計" not in exc and "保守は含めない" in exc
    assert rs.day_rate_of({"rates": {"roles": [{"rate": 1_000_000}, {"rate": 1_000_000}]}}) == 50000   # 人月 ÷ 20 日
    assert rs.day_rate_of({"rates": {"roles": [{"rate": 1_000_000}, {"rate": 800_000}]}}) is None    # 単金が分かれると決めない


def test_題の未決の数が_0_のときは言い回しを変える():
    t = "目的: {n} つ。{tbd?測り方は # つが未決|測り方に未決は無い}"
    assert rs._fill_title(t, [["a"], ["b"]], 2) == "目的: 2 つ。測り方に未決は無い"
    assert rs._fill_title(t, [["TBD"], ["b"]], 2) == "目的: 2 つ。測り方は 1 つが未決"


def test_PJ_の目標は文と表を_1_枚に収める_前の枚を文だけにしない(deck, tmp_path):
    (tmp_path / "docs").mkdir()
    rows = [{"aspect": a, "goal": "目標の文。" * 6, "criteria": "達成の基準の文。" * 9, "measure": "測り方の文。" * 6, "when": "受入の承認の時",
             "basis": "決定の記録 No.1"} for a in ("納期", "範囲", "品質", "費用")]
    import yaml as _y
    (tmp_path / "docs/plan.yaml").write_text(_y.safe_dump({"project_goals": {"policy": "なぜこの目標かの文。" * 12, "items": rows}},
                                                           allow_unicode=True), encoding="utf-8")
    deck.front = False
    n0 = len(deck.slides)
    rs.r_manage(deck, tmp_path, {"part": "project_goals", "source": "docs/plan.yaml", "title": "PJ の目標と達成基準"})
    made = deck.slides[n0:]
    assert len(made) == 1, [d["title"] for d in made]
    tb = next(x for x in made[0]["slide"].shapes if x.has_table)
    sizes = {r.font.size.pt for row in tb.table.rows for c in row.cells for p in c.text_frame.paragraphs for r in p.runs if r.font.size}
    assert sizes and rs.MIN_PT <= min(sizes) < rs.SIZES["table"]   # 1 枚に入れるため字を下げた（下限は守る）


def test_成果物一覧の関連図は図だけのシートと_見出しを固定した関連の一覧のシートに分ける():
    from openpyxl import Workbook
    render.MAP = doc_map.model(CAT, INPUTS)
    wb = Workbook()
    render.map_sheet(wb, "2026-12-20")
    assert {"関連図", "関連の一覧"} <= set(wb.sheetnames)
    ws, wt = wb["関連図"], wb["関連の一覧"]
    assert "関連の一覧" in str(ws["A2"].value) and ws.max_row <= 3   # 図のシートに表を置かない（図と見出しが重なった）
    assert wt.freeze_panes == "A5" and wt.cell(row=4, column=1).value   # 4 行目が見出しで、固定する
    assert wt.max_row >= 5


def test_絞り込みの欄は画面の幅を超えない():
    for sel in (".tbar select{", ".tbar label{"):   # スマホで横に流れないように（試しの指摘 7）
        assert "max-width:100%" in render.CSS.split(sel, 1)[1].split("}", 1)[0] and "min-width:0" in render.CSS.split(sel, 1)[1].split("}", 1)[0]


def test_改版の記録が壊れていれば_render_はエラーにし_黙って空にしない(tmp_path):
    (tmp_path / "docs/00-project").mkdir(parents=True)
    (tmp_path / REV.FILE).write_text("revisions:\n  - {version: req/v1, summary: [壊れ\n", encoding="utf-8")
    assert REV.problems(tmp_path) and "読めない" in REV.problems(tmp_path)[0]
    with pytest.raises(REV.Broken):
        REV.load(tmp_path)
    (tmp_path / REV.FILE).write_text("revisions:\n  - {version: req/v1, summary: 初版, approver: 発注元}\n", encoding="utf-8")
    assert REV.problems(tmp_path) == [] and REV.load(tmp_path)[0]["summary"] == "初版"


def test_WBS_の担当者とチームは人の短い呼び名():
    keep = render_forms.PEOPLE
    try:
        import people
        render_forms.PEOPLE = people.People([{"id": "SH-05", "label": "品質保証・薬事の部署", "role": "品質保証・薬事の部署（回収と販売の許可の確認の責任者）"}])
        assert render_forms.flat_short("SH-05") == "品質保証・薬事の部署"
        assert render_forms.flat("SH-05") == "品質保証・薬事の部署（回収と販売の許可の確認の責任者）"
        assert render_forms.flat_short("開発側の PM") == "開発側の PM"
    finally:
        render_forms.PEOPLE = keep


def test_工程ごとの工数の名前が折り返しても次の行の名前に重ならない():
    rows = [("プロジェクト管理（会議体の運営・問合せと未決の管理・変更の管理・課題とリスクの管理）", 456, 0), ("WBS 保守（5 年。2028-04〜2033-03。WBS の外）", 0, 0),
            ("要件定義", 290, 0)]
    items = rs.layout_bars(rows, 0, 0, rs.W - 2 * rs.MARGIN, rs.BODY_BOTTOM - rs.BODY_TOP)
    names = [x for x in items if x["type"] == "text" and x["x"] == 0]
    for a, b in zip(names, names[1:]):
        assert a["y"] + a["h"] <= b["y"]


def _many_phases():
    """フェーズ 9 つ（計画〜運用）に文書が並ぶ目録。要件定義の文書は計画と設計の両方とつながる。"""
    names = ["計画", "要件定義", "サブシステム別の要件", "基本設計", "詳細設計", "インフラ設計", "実装", "テスト", "移行"]
    legend = {"phases": [{"name": n, "letters": [chr(ord("A") + k)]} for k, n in enumerate(names)]}
    docs = []
    for k, n in enumerate(names):
        for j in range(3 if k in (1, 3) else 1):
            docs.append({"id": f"DOC-{chr(ord('A') + k)}{j + 1:02d}", "name": f"{n}の成果物 {j + 1}"})
    ids = [d["id"] for d in docs]
    for a, b in itertools.pairwise(ids):
        next(d for d in docs if d["id"] == a)["feeds"] = [{"to": b, "what": "内容"}]
    return {"legend": legend, "documents": docs}


@pytest.mark.parametrize("focus", ["DOC-B01", "DOC-D02", "DOC-I01"])
def test_フェーズが_9_列でも位置づけの図は前後の列だけ開き_ほかは縦書きの名前で畳んで崩れない(deck, tmp_path, focus):
    rs.REF = REFS.Refs()
    cat = _many_phases()
    rs.front_pages(deck, tmp_path, cat, focus, [])
    s = next(x["slide"] for x in deck.slides if x["title"] == "この文書の位置づけ")
    heads = [x.text_frame.text for x in s.shapes if x.name == "フェーズ"]
    folds = [x.text_frame.text for x in s.shapes if x.name == "畳んだ列の名前"]
    assert 1 <= len(heads) <= 3 and len(heads) + len(folds) == 9          # 全部のフェーズの名前が出る（略さない）
    assert all("…" not in t for t in heads + folds)
    lead = next(x for x in s.shapes if x.name == "冒頭の文")
    assert "縦書きの名前だけの細い列" in lead.text_frame.text
    lines = [x.name.split(":", 1)[1] for x in s.shapes if x.name.startswith("線:")]
    assert lines and all(focus in ln.split("（")[0].split("→") for ln in lines)   # 線はこの文書に出入りするものだけ（ほかの線は成果物一覧の図）
    assert "つながりだけを示す" in lead.text_frame.text
    p = tmp_path / "m.pptx"
    deck.prs.save(p)
    assert rs.check_pptx(p, toc=False) == [] and _band_slack(s) >= SLACK
    assert rs.line_crossings(s) == []
    # 成果物一覧の図（畳まない）: 列の間は通る線の本数で詰め、前の固定の間（72pt）より狭い
    m = doc_map.model(cat)
    lay = doc_map.layout(m)
    assert lay["w"] < 9 * doc_map.COL_W + 8 * doc_map.GAP
    for e in lay["edges"]:                     # 詰めても線は他の箱の中を通らない
        for (x1, y1), (x2, y2) in itertools.pairwise(e["pts"]):
            for bx1, by1, bx2, by2, i in _box_rects(lay):
                if i not in (e["from"], e["to"]):
                    assert not (max(x1, x2) > bx1 + 1 and min(x1, x2) < bx2 - 1 and max(y1, y2) > by1 + 1 and min(y1, y2) < by2 - 1)
    svg = doc_map.svg(doc_map.layout(doc_map.fold(m, focus)), doc_map.fold(m, focus), focus=focus)
    assert "writing-mode:vertical-rl" in svg
    assert len(lay["edges"]) == len(m["edges"])   # 成果物一覧の全体の図は全部の線


def _crowded():
    """要件定義の列に箱が 8 つ、この文書（DOC-R01）から次の列の 12 の箱へ矢印が出る目録（畳むだけでは縦に入らない）。"""
    legend = {"phases": [{"name": n, "letters": [c]} for n, c in (("計画", "P"), ("要件定義", "R"), ("基本設計", "D"), ("テスト", "T"))]}
    docs = [{"id": "DOC-P01", "name": "PJ計画書", "feeds": [{"to": "DOC-R01", "what": "体制"}]}]
    docs += [{"id": f"DOC-R{k:02d}", "name": f"要件定義の成果物 {k}"} for k in range(1, 9)]
    docs[1]["feeds"] = [{"to": f"DOC-D{k:02d}", "what": "要件"} for k in range(1, 13)]
    docs += [{"id": f"DOC-D{k:02d}", "name": f"基本設計の成果物 {k}"} for k in range(1, 13)]
    docs += [{"id": "DOC-X02", "name": "用語集", "phase": "横断"}, {"id": "DOC-X03", "name": "RFP対応表", "phase": "横断"},
             {"id": "DOC-X04", "name": "決定の記録", "phase": "横断"}]
    return {"legend": legend, "documents": docs}


def test_畳んでも入らなければ_直接つながる箱だけにし_冒頭の文でそう言う(deck, tmp_path):
    rs.REF = REFS.Refs()
    rs.front_pages(deck, tmp_path, _crowded(), "DOC-R01", [])
    s = next(x["slide"] for x in deck.slides if x["title"] == "この文書の位置づけ")
    lead = next(x for x in s.shapes if x.name == "冒頭の文").text_frame.text
    assert "直接つながる成果物だけ" in lead
    boxes = {x.name.split(":", 1)[1] for x in s.shapes if x.name.startswith("文書:")}
    assert boxes == {"DOC-P01", "DOC-R01"} | {f"DOC-D{k:02d}" for k in range(1, 13)}   # 同じ列のつながらない箱は出さない
    assert [x.text_frame.text for x in s.shapes if x.name == "畳んだ列の名前"] == []   # 3 列ともこの文書とつながる
    p = tmp_path / "m.pptx"
    deck.prs.save(p)
    assert rs.check_pptx(p, toc=False) == [] and _band_slack(s) >= SLACK
    assert rs.line_crossings(s) == []


def test_横断の文書の位置づけは列を全部畳み_帯の箱の幅を保つ(deck, tmp_path):
    rs.REF = REFS.Refs()
    rs.front_pages(deck, tmp_path, _crowded(), "DOC-X03", [])
    s = next(x["slide"] for x in deck.slides if x["title"] == "この文書の位置づけ")
    assert [x.text_frame.text for x in s.shapes if x.name == "フェーズ"] == []
    assert len([x for x in s.shapes if x.name == "畳んだ列の名前"]) == 3   # 箱の無いフェーズ（テスト）は列にならない
    band = [x for x in s.shapes if x.name.startswith("文書:")]
    assert len(band) == 3 and min(x.width for x in band) >= rs.Pt(doc_map.BAND_MIN_W) - 2
    p = tmp_path / "m.pptx"
    deck.prs.save(p)
    assert rs.check_pptx(p, toc=False) == []


def test_相手が_3_つ以上で文が長すぎるときは数で言う():
    m = doc_map.model(_crowded())
    t = "".join(doc_map.position_text(m, "DOC-R01", what=False, names=False))
    assert "12 つの成果物（図の右へ出る矢印の先）へ引き継ぐ" in t and "PJ計画書を受けて作る" in t   # 2 つ以下は名前のまま
