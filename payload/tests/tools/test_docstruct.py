"""文書の作り（オーナー 2026-12-20）: 改版履歴・成果物の関連の図・根拠の表し方・目次と見出し・冒頭の文。"""
import copy
import itertools
import pathlib
import subprocess

import pytest
import yaml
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
    assert "v2" in REV.lead(after) and "改版の記録はまだ無い" in REV.lead([])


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


def _on_side(p, b, side, shape):
    """点 p が箱 b の辺（side: r / l / bottom / top）の上にあるか。左右の辺は図形の出入りできる高さ（doc_map.SHAPES）の中。"""
    if side in ("r", "l"):
        x = b["x"] + (b["w"] if side == "r" else 0)
        lo, hi = doc_map.SHAPES[shape]["right" if side == "r" else "left"]
        return abs(p[0] - x) < 0.01 and b["y"] + b["h"] * lo - 0.01 <= p[1] <= b["y"] + b["h"] * hi + 0.01
    if side == "top":
        return abs(p[1] - b["y"]) < 0.01 and b["x"] < p[0] < b["x"] + b["w"]
    return abs(p[1] - (b["y"] + b["h"] * doc_map.SHAPES[shape]["bottom"][1])) < 0.01 and b["x"] < p[0] < b["x"] + b["w"]


def _check_lines(m, lay):
    """オーナー指摘 104 の線の決まり: 前のフェーズ → 後のフェーズは元の右の辺 → 先の左の辺（縦・横だけ、左へ戻らない）、
    同じフェーズは元の下の辺 → 真下の箱の上の辺の 1 本。後ろ向きの線は引かない。線は他の箱の中を通らない。"""
    bx = lay["boxes"]
    for e in lay["edges"]:
        a, b = bx[e["from"]], bx[e["to"]]
        pts = e["pts"]
        if a["col"] == b["col"]:
            assert len(pts) == 2 and pts[0][0] == pts[1][0], e
            assert _on_side(pts[0], a, "bottom", a["shape"]) and _on_side(pts[1], b, "top", b["shape"]), e
            assert not any(c["col"] == a["col"] and a["y"] < c["y"] < b["y"] for c in bx.values()), "真下の箱の間に別の箱がある"
        else:
            assert a["col"] < b["col"], "後ろ向きの線"
            assert _on_side(pts[0], a, "r", a["shape"]) and _on_side(pts[-1], b, "l", b["shape"]), e
            assert all(x2 >= x1 for (x1, _), (x2, _) in itertools.pairwise(pts)), "左へ戻る線"
        for (x1, y1), (x2, y2) in itertools.pairwise(pts):
            assert x1 == x2 or y1 == y2   # 縦・横の線だけ（斜めの線は引かない）
            for bx1, by1, bx2, by2, i in _box_rects(lay):
                if i not in (e["from"], e["to"]):
                    assert not (max(x1, x2) > bx1 + 1 and min(x1, x2) < bx2 - 1 and max(y1, y2) > by1 + 1 and min(y1, y2) < by2 - 1), (e, i)


def test_関連の図の線は右の辺から後の列の左の辺へと_同じ列の真下だけで_後ろ向きと飛ぶ線は引かず表と文に残す():
    """オーナー指摘 104: 箱は書類の形（2 冊以上は重ねた書類の形）。斜め・後ろ向き・回り込む線は出さない。"""
    cat = {"legend": {"phases": [{"name": "要件定義", "letters": ["R"]}, {"name": "基本設計", "letters": ["D"]},
                                 {"name": "移行", "letters": ["M"]}]},
           "documents": [
               {"id": "DOC-R01", "name": "業務要件定義書", "feeds": ["DOC-R02", "DOC-R03", "DOC-D01"]},
               {"id": "DOC-R02", "name": "システム要件定義書", "feeds": ["DOC-D01", "DOC-D02"]},
               {"id": "DOC-R03", "name": "方針書"},
               {"id": "DOC-D01", "name": "方式設計書", "feeds": ["DOC-M01"]},
               {"id": "DOC-D02", "name": "画面一覧"},
               {"id": "DOC-D12", "name": "画面設計書", "map": False, "map_with": "DOC-D02"},
               {"id": "DOC-M01", "name": "移行計画書", "feeds": ["DOC-D02"]}]}
    m = doc_map.model(cat)
    lay = doc_map.layout(m)
    _check_lines(m, lay)
    hidden = {(e["from"], e["to"]) for e in lay["hidden"]}
    assert ("DOC-M01", "DOC-D02") in hidden                      # 後ろ向き（移行 → 基本設計）は線にしない
    assert [(e["from"], e["to"]) for e in doc_map.backward(m)] == [("DOC-M01", "DOC-D02")]   # 黙って消さず、render が件数と一覧を出す
    assert ("DOC-R01", "DOC-R03") in hidden                      # 同じ列で真下でない（間に R02）
    drawn = {(e["from"], e["to"]) for e in lay["edges"]}
    assert drawn | hidden == {(e["from"], e["to"]) for e in m["edges"]} and not drawn & hidden
    assert lay["boxes"]["DOC-D02"]["shape"] == "multi" and lay["boxes"]["DOC-D01"]["shape"] == "doc"   # 2 冊の箱は重ねた形
    assert "DOC-D12" not in lay["boxes"] and m["box_of"]["DOC-D12"] == "DOC-D02"
    t = "".join(doc_map.position_text(m, "DOC-D02"))
    assert "移行計画書" in t and "システム要件定義書" in t   # 線の無いつながりも文に書く
    svg = doc_map.svg(lay, m, focus="DOC-D02")
    assert svg.count("<path") > len(lay["boxes"])   # 箱は書類の形の path（四角の rect ではない）


def test_関連の図の横軸は工程の名前で_RFP_は提案の列_分けた版は同じフェーズの見出しの下():
    cat = {"legend": {"phases": doc_map.DEFAULT_PHASES},
           "documents": [
               {"id": "DOC-P01", "name": "PJ計画書", "feeds": ["DOC-R02"]},
               {"id": "DOC-R02", "name": "システム要件定義書", "feeds": ["DOC-D01"]},
               {"id": "DOC-R02-SS01", "name": "システム要件定義書 受注", "split_of": "DOC-R02", "split_label": "サブシステム別"},
               {"id": "DOC-D01", "name": "方式設計書"}]}
    m = doc_map.model(cat, [{"id": "RFP", "label": "RFP", "name": "提案依頼書", "feeds": ["DOC-P01"]}])
    names = [p["name"] for p in doc_map.DEFAULT_PHASES]
    assert names == ["提案", "プロジェクト計画", "要件定義", "基本設計", "詳細設計", "実装", "テスト", "移行", "運用保守"]
    assert m["docs"]["RFP"]["phase"] == "提案" and m["phases"].count("提案") == 1
    lay = doc_map.layout(m)
    assert [h[2] for h in lay["heads"]] == names   # 分けた版の列も見出しは「要件定義」1 つ。文書の無いフェーズも細い列で出す
    assert lay["narrow"] == ["詳細設計", "実装", "テスト", "移行", "運用保守"]
    r, ss = lay["boxes"]["DOC-R02"], lay["boxes"]["DOC-R02-SS01"]
    head = next(h for h in lay["heads"] if h[2] == "要件定義")
    assert ss["x"] > r["x"] + r["w"] and ss["x"] + ss["w"] <= head[0] + head[1] + 0.01
    txt = "".join(doc_map.position_text(m, "DOC-R02-SS01"))
    assert "要件定義のフェーズの成果物（サブシステム別の版" in txt and "提案のフェーズ" not in "".join(doc_map.position_text(m, "RFP"))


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
    # 文節の改行（指摘 115）で入れ物が別の run に分かれても、2 つ目以降（「本書」が無い）も番号にする。見つからない ID は章で言う
    rs.REF.home["RQ-009"] = ("DOC-T01", "2")
    tb3 = rs.textbox(list(prs.slides)[3], 0, 0, rs.Inches(3), rs.Inches(0.3), "x")
    para = tb3.text_frame.paragraphs[0]
    para.runs[0].text = "本書 p.⟦RQ_005⟧・"
    para.add_run().text = "p.⟦RQ_009⟧・RFP §2.1"
    rs.fill_pages(tmp)
    assert [r.text for r in para.runs] == ["本書 p.5・", "2 章・RFP §2.1"] and "⟦" not in tb3.text_frame.text
    tb4 = rs.textbox(list(prs.slides)[3], 0, 0, rs.Inches(3), rs.Inches(0.3), "x")
    para4 = tb4.text_frame.paragraphs[0]
    para4.runs[0].text = "本書 p.⟦RQ_005⟧・"
    para4.add_run().text = "p.⟦RQ_005⟧"
    rs.fill_pages(tmp)
    assert tb4.text_frame.text == "本書 p.5"                          # 分かれた run で同じ頁が二度出ない・区切りも残さない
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


def test_文の無い枚の直し方は_節に文が無ければ対応表の_lead_続きの枚なら要点の文(deck):
    deck.front = False
    row = (rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, ["a", "b"], [["1", "2"]])
    deck.section("文の無い節")
    rs.table(deck.add("図・表", "表だけ"), *row)
    deck.section("文のある節")
    with rs.with_lead(deck, "表の読み方を書く。"):
        rs.table(deck.add("図・表", "文と表"), *row)
    rs.table(deck.add("図・表", "文と表（続き）"), *row)
    bare, more = (w["kind"] for w in rs.bare_slides(deck.prs))
    assert "対応表の節に lead" in bare and "slide-points" not in bare
    assert "slide-points" in more and "対応表の節に lead" not in more


def test_下の帯の注記は_書いた見出しのまま出し_見出しが無ければ_注_にする(deck):
    deck.section("注記")
    for note, want in (("凡例: 破線は推定", "凡例: 破線は推定"), ("未確認: 相手の記載が無い", "未確認: 相手の記載が無い"),
                       ("スライドには全件を並べない", "注: スライドには全件を並べない")):
        s = deck.add("図・表", "注記", note=note)
        assert [x.text_frame.text for x in s.shapes if x.name == "詳細と注記"] == [want]


def test_表の前の説明は最初の枚だけに出し_行の割り方は変えない(deck):
    deck.section("対の表")
    made = rs.lead_table(deck, "対の表", "図の箱を業務と担当ごとに 1 行にした。" * 6, ["業務", "作業"],
                         [[f"業務 {i}", "請求を締める手順を書く。" * 4] for i in range(40)], [1, 3])
    assert len(made) >= 3
    assert [any(x.name == "この頁で言うこと" for x in s.shapes) for s in made] == [True] + [False] * (len(made) - 1)
    tables = [next(x for x in s.shapes if getattr(x, "has_table", False) and x.has_table) for s in made]
    assert all(t.top < tables[0].top for t in tables[1:])        # 空いた所に表を上げる
    n = [len(t.table.rows) - 1 for t in tables]
    assert sum(n) == 40 and set(n[1:-1]) <= {n[0]}               # 続きの枚に行を足さない（書いてある要点の文が当たらなくならないように）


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
LONG_LEAD = "この節の冒頭の文は" * 11 + "長い。"   # 2〜3 行になる冒頭の文（1 文。「。」ごとに改行する。131）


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
    names = ["提案と契約", "要件定義", "設計", "実装（単体のテストを含む）", "結合テスト", "総合テスト", "受入テスト", "移行のリハーサル", "切り替え", "運用保守"]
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



def _plan_phases():
    """フェーズの原本の段ごとの大日程（試しの案件の切り直し後と同じ 12 フェーズ）＋ 里程標 14。"""
    import wbs_phases
    names = [p["name"] for p in wbs_phases.load_phases()]
    phases = [{"id": f"PH-{k + 1:02d}", "name": n, "start": f"2027-{k % 12 + 1:02d}", "end": f"2027-{min(k + 2, 12):02d}"} for k, n in enumerate(names)]
    phases[2]["gate"], phases[4]["gate"] = "req/v1 要件の承認", "spec/v1 設計の承認"
    ms = [{"name": f"里程標の名前 {k + 1}", "date": f"{2027 + (k + 1) // 12}-{(k + 1) % 12 + 1:02d}-15"} for k in range(14)]
    return {"master_schedule": {"phases": phases, "from": "2027-01", "to": "2028-04"}, "milestones": ms}


def test_大日程は_1_枚に入らなければフェーズの行で枚を分け_どの枚も下の帯との間を空ける(deck, tmp_path):
    """フェーズの原本の段（13）と長い冒頭の文では、字の下限（MIN_PT）でも 1 枚の表に入らない。
    字を下限より下げず、フェーズの行を 2 枚以上に分ける（月の列は同じ。里程標は最後の枚）。"""
    plan = _plan_phases()
    (tmp_path / "plan.yaml").write_text(yaml.safe_dump(plan, allow_unicode=True), encoding="utf-8")
    sec = {"source": {"plan": "plan.yaml"}, "lead": LONG_LEAD}
    deck.front = False
    deck.section("大日程")
    n0 = len(deck.slides)
    with rs.with_lead(deck, LONG_LEAD):
        rs.r_master_schedule(deck, tmp_path, sec)
    made = [x for x in deck.slides[n0:] if any(y.name == "表:大日程" for y in x["slide"].shapes)]
    assert len(made) >= 2
    assert [x["title"].endswith(f"（{k}/{len(made)}）") for k, x in enumerate(made, 1)] == [True] * len(made)
    rows = [len([y for y in x["slide"].shapes if y.name.startswith("矢羽根:")]) for x in made]
    assert sum(rows) == len(plan["master_schedule"]["phases"]) and max(rows) - min(rows) <= 1
    dia = [y for x in made for y in x["slide"].shapes if y.name.startswith("里程標:")]
    assert len(dia) == 14 and all(y.name.startswith("里程標:") for y in made[-1]["slide"].shapes if y in dia)
    for x in made:
        assert _band_slack(x["slide"]) >= SLACK
    p = tmp_path / "s.pptx"
    deck.prs.save(p)
    assert [x for x in rs.check_pptx(p, toc=False) if "下" in x["kind"]] == []


def test_大日程は_1_枚に入れば分けない(deck, tmp_path):
    (tmp_path / "plan.yaml").write_text(yaml.safe_dump(_plan10(), allow_unicode=True), encoding="utf-8")
    deck.front = False
    deck.section("大日程")
    n0 = len(deck.slides)
    rs.r_master_schedule(deck, tmp_path, {"source": {"plan": "plan.yaml"}})
    made = [x for x in deck.slides[n0:] if any(y.name == "表:大日程" for y in x["slide"].shapes)]
    assert len(made) == 1 and "（1/" not in made[0]["title"]

def _cat(n_plan):
    docs = [{"id": f"DOC-P{k + 1:02d}", "name": f"計画の成果物 {k + 1}"} for k in range(n_plan)]
    docs[0]["feeds"] = [{"to": f"DOC-P{k + 1:02d}", "what": "計画"} for k in range(1, n_plan)] + [{"to": "DOC-R01", "what": "体制"}]
    docs += [{"id": "DOC-R01", "name": "業務要件定義書", "feeds": [{"to": "DOC-D01", "what": "業務要件"}]}, {"id": "DOC-D01", "name": "方式設計書"}]
    return {"legend": CAT["legend"], "documents": docs}


def _shapes(s):
    """位置づけの図の形（名前と、図の左上からの位置・大きさ）。色と線の太さは比べない。冒頭の文の行数で図全体が上下するのは比べない。"""
    xs = [x for x in s.shapes if x.name.startswith(("文書:", "線:", "フェーズ"))]
    x0, y0 = min(x.left for x in xs), min(x.top for x in xs)
    return sorted((x.name, x.left - x0, x.top - y0, x.width, x.height) for x in xs)


def test_位置づけの図は冒頭の文の下に収め_全部の文書で同じ絵で_違うのは太い枠だけ(deck, tmp_path):
    """オーナー指摘 103: 箱・並び・線は成果物一覧の図と同じで、どの文書でも同じ。この文書の箱だけを強調する。"""
    rs.REF = REFS.Refs()
    cat = _cat(6)
    seen = []
    for focus in ("DOC-P01", "DOC-P04", "DOC-D01"):
        n0 = len(deck.slides)
        rs.front_pages(deck, tmp_path, cat, focus, [])
        s = next(x["slide"] for x in deck.slides[n0:] if x["title"] == "この文書の位置づけ")
        lead = next(x for x in s.shapes if x.name == "冒頭の文")
        boxes = [x for x in s.shapes if x.name.startswith("文書:")]
        assert min(x.top for x in boxes) >= lead.top + lead.height
        assert _band_slack(s) >= SLACK
        assert rs.line_crossings(s) == []
        hot = [x.name for x in boxes if x.line.width == rs.Pt(2.25)]
        assert hot == [f"文書:{focus}"]
        assert "図の太い枠がこの文書（図は成果物全体の流れで、全部の文書で同じ）。図の線は前から後のフェーズへと、同じフェーズの真下へだけ引いた。" in lead.text_frame.text.replace("\x0b", "")   # 文節の改行（指摘 115）は除いて比べる
        seen.append(_shapes(s))
    assert seen[0] == seen[1] == seen[2]
    assert {x.auto_shape_type for x in boxes} <= {rs.MSO_SHAPE.FLOWCHART_DOCUMENT, rs.MSO_SHAPE.FLOWCHART_MULTIDOCUMENT}
    p = tmp_path / "m.pptx"
    deck.prs.save(p)
    assert rs.check_pptx(p, toc=False) == []


def test_まとまり_map_group_は_1_つの箱にまとめ_中の文書が中心なら箱を強調して字をその文書の名前にする(deck, tmp_path):
    rs.REF = REFS.Refs()
    cat = _cat(3)
    cat["documents"] += [{"id": "DOC-D11", "name": "機能一覧", "map_group": "設計の一覧"},
                         {"id": "DOC-D13", "name": "画面一覧", "map_group": "設計の一覧"},
                         {"id": "DOC-D14", "name": "画面設計書", "map": False, "map_with": "DOC-D13"}]
    cat["documents"][3]["feeds"].append({"to": "DOC-D11", "what": "機能"})   # 業務要件定義書 → 機能一覧
    m = doc_map.model(cat)
    cm = doc_map.compact(m)
    assert cm["box_of"]["DOC-D13"] == cm["box_of"]["DOC-D14"] == "G:設計の一覧"
    assert cm["docs"]["G:設計の一覧"]["short"] == "設計の一覧（3 種）" and cm["docs"]["G:設計の一覧"]["multi"]
    assert ("DOC-R01", "G:設計の一覧") in {(e["from"], e["to"]) for e in cm["edges"]}
    _check_lines(cm, doc_map.layout(cm, tags=True))
    rs.front_pages(deck, tmp_path, cat, "DOC-D13", [])
    s = next(x["slide"] for x in deck.slides if x["title"] == "この文書の位置づけ")
    g = next(x for x in s.shapes if x.name == "文書:G:設計の一覧")
    # 箱の字はこの文書の名前に入れ替える（行は足さない。まとまりの名前は冒頭の文で言う）。箱の大きさはほかの文書の頁と同じ
    assert g.line.width == rs.Pt(2.25) and g.text_frame.text == "画面一覧"
    assert g.auto_shape_type == rs.MSO_SHAPE.FLOWCHART_MULTIDOCUMENT
    lead = next(x for x in s.shapes if x.name == "冒頭の文").text_frame.text.replace("\x0b", "")   # 文節の改行（指摘 115）は除く
    assert "図の太い枠の箱は、ほかの文書の図では「設計の一覧」としてまとめて示す箱で、ここではこの文書の名前を出した。" in lead
    rs.front_pages(deck, tmp_path, cat, "DOC-R01", [])
    s2 = [x["slide"] for x in deck.slides if x["title"] == "この文書の位置づけ"][-1]
    g2 = next(x for x in s2.shapes if x.name == "文書:G:設計の一覧")
    assert g2.text_frame.text == "設計の一覧（3 種）" and (g2.width, g2.height) == (g.width, g.height)
    p = tmp_path / "m.pptx"
    deck.prs.save(p)
    assert rs.check_pptx(p, toc=False) == [] and _band_slack(s) >= SLACK
    assert "設計の一覧" not in {d["name"] for d in m["docs"].values()}   # 成果物一覧の詳しい図ではまとめない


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



def test_見積の金額の表はフェーズの原本の段の数と長い工程の名前でも下の帯にはみ出さない(deck, tmp_path):
    """試しの案件でフェーズを原本の段に分けたら、工程ごとの金額の表（工程 + 合計・税の 3 行）が下へはみ出した（7.5pt）。
    1 枚に入らなければ、ほかの長い表と同じく字を下限（MIN_PT）まで下げるか、行で枚を分ける（見出しの行を繰り返し、
    合計の行は最後の枚）。12 工程と 16 行は 10pt でも 1 枚に入らない（1 行 0.30in × 倍率 1.12）。"""
    import wbs_phases
    names = [p["name"] for p in wbs_phases.load_phases() if p["name"] != "単体テスト"]
    names[-1] = "プロジェクト管理（会議体の運営・問合せと未決の管理・変更の管理・品質と進捗の報告）"
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/plan.yaml").write_text(yaml.safe_dump({"schedule": [{"wbs": str(k), "task": n} for k, n in enumerate(names, 1)]},
                                                            allow_unicode=True), encoding="utf-8")
    (tmp_path / "docs/estimate.yaml").write_text(yaml.safe_dump(
        {"method": {"day_rate": 50000, "status": "仮"}, "items": [{"wbs": f"{k}.1", "effort_days": 10 * k} for k in range(1, len(names) + 1)]},
        allow_unicode=True), encoding="utf-8")
    deck.front = False
    deck.section("見積")
    n0 = len(deck.slides)
    with rs.with_lead(deck, "開発の金額を工程ごとに示し、何画面・何機能分の見積かという前提と、含めないものを示す。"):
        rs.r_money(deck, tmp_path, {"source": {"estimate": "docs/estimate.yaml", "plan": "docs/plan.yaml"}})
    made = [d for d in deck.slides[n0:] if d["title"].startswith("見積: 開発の金額")]
    body = []
    for d in made:
        s = d["slide"]
        tb = next(x for x in s.shapes if x.has_table)
        assert [c.text for c in tb.table.rows[0].cells] == rs.MONEY_COLS      # どの枚も見出しの行がある
        body += [r.cells[0].text for r in list(tb.table.rows)[1:]]
        # 表の字の大きさで見積もった下端と、下の帯の間（_band_slack は既定の字で測るので、字を下げた表は表の字で測る）
        pts = [x.font.size.pt for r in tb.table.rows for c in r.cells for q in c.text_frame.paragraphs for x in q.runs if x.font.size]
        assert min(pts) >= rs.MIN_PT
        cw = [c.width for c in tb.table.columns]
        bot = tb.top + sum(max(rs.row_height([c.text for c in r.cells], cw, max(pts)), r.height) for r in tb.table.rows)
        note = next((x.top for x in s.shapes if x.name == "詳細と注記"), rs.NOTE_TOP)
        assert note - bot >= SLACK, d["title"]
    assert [b.replace("\x0b", "") for b in body][:len(names)] == names
    assert len(body) == len(names) + 3 and body[-1] == "合計（税込）"
    assert any(x.name == "印:仮（数字は案）" for x in made[0]["slide"].shapes)
    p = tmp_path / "s.pptx"
    deck.prs.save(p)
    assert [x for x in rs.check_pptx(p, toc=False) if "下" in x["kind"]] == []


def test_見積の金額の表は字を下げれば_1_枚に入るなら分けない(deck, tmp_path):
    """9 工程 + 合計・税の 3 行は、11pt では入らず 10pt なら入る（1 行 0.36in と 0.34in。倍率 1.12 込み）。客先向けの金額の表は
    合計と同じ枚に置きたいので、分ける前に字を下限（MIN_PT）まで下げてみる。"""
    import wbs_phases
    names = [p["name"] for p in wbs_phases.load_phases() if p["name"] not in ("単体テスト", "提案")][:8]
    names.append("プロジェクト管理（会議体の運営・問合せと未決の管理・変更の管理・品質と進捗の報告）")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/plan.yaml").write_text(yaml.safe_dump({"schedule": [{"wbs": str(k), "task": n} for k, n in enumerate(names, 1)]},
                                                            allow_unicode=True), encoding="utf-8")
    (tmp_path / "docs/estimate.yaml").write_text(yaml.safe_dump(
        {"method": {"day_rate": 50000, "status": "仮"}, "items": [{"wbs": f"{k}.1", "effort_days": 10 * k} for k in range(1, len(names) + 1)]},
        allow_unicode=True), encoding="utf-8")
    deck.front = False
    deck.section("見積")
    n0 = len(deck.slides)
    with rs.with_lead(deck, "開発の金額を工程ごとに示し、何画面・何機能分の見積かという前提と、含めないものを示す。"):
        rs.r_money(deck, tmp_path, {"source": {"estimate": "docs/estimate.yaml", "plan": "docs/plan.yaml"}})
    made = [d for d in deck.slides[n0:] if d["title"].startswith("見積: 開発の金額")]
    assert len(made) == 1 and "（1/" not in made[0]["title"]
    tb = next(x for x in made[0]["slide"].shapes if x.has_table)
    assert len(tb.table.rows) == len(names) + 4
    pts = {x.font.size.pt for r in tb.table.rows for c in r.cells for q in c.text_frame.paragraphs for x in q.runs if x.font.size}
    assert min(pts) >= rs.MIN_PT
    p = tmp_path / "s.pptx"
    deck.prs.save(p)
    assert [x for x in rs.check_pptx(p, toc=False) if "下" in x["kind"]] == []

# ---------------------------------------------------------------- 試しの案件の指摘（2026-12-20 夜）
def test_見積は客先向けなので金額のサマリだけ_人日と単価を出さず_合計の範囲は前提の側(deck, tmp_path):
    """オーナー指摘 2026-12-20: 単金は内部の管理。人日と金額が並ぶと単金が割り出せるので、PJ 計画書には金額だけを出す（決定 96）。"""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/plan.yaml").write_text("schedule: [{wbs: '1', task: 要件定義}]\n", encoding="utf-8")
    (tmp_path / "docs/estimate.yaml").write_text(
        "method: {day_rate: 50000, assumed_total: {days: 10, note: 提案と契約を除く}, common_assumptions: [保守は含めない]}\n"
        "items: [{wbs: '1.1', effort_days: 12}]\n"
        "costs: [{id: CT-01, category: 保守運用, item: 保守, env: 本番, kind: 月額, unit_price: 1200000, quantity: 2, unit: 人月, amount: 2400000, basis: 保守}]\n",
        encoding="utf-8")
    deck.front = False
    rs.r_money(deck, tmp_path, {"source": {"estimate": "docs/estimate.yaml", "plan": "docs/plan.yaml"}})
    titles = [d["title"] for d in deck.slides]
    assert "見積: 開発の金額は 600,000 円（税抜）" in titles, titles
    text = " ".join(sh.text_frame.text if sh.has_text_frame else " ".join(c.text for r in sh.table.rows for c in r.cells) if sh.has_table else ""
                    for d in deck.slides for sh in d["slide"].shapes)
    assert "人日" not in text and "50,000" not in text and "単価（円／人日）" not in text   # 人日と 1 人日の単価を出さない
    assert "1,200,000" not in text and "2,400,000" in text                                # 人の作業の費用は単価を消し、金額だけ
    pre = next(d["slide"] for d in deck.slides if d["title"].startswith("見積の前提"))
    inc, exc = [p.text_frame.text for p in pre.placeholders if p.placeholder_format.idx != 0][:2]
    assert "見積の合計の範囲: 提案と契約を除く" in inc and "保守は含めない" in exc
    assert rs.day_rate_of({"rates": {"roles": [{"rate": 1_000_000}, {"rate": 1_000_000}]}}) == 50000   # 人月 ÷ 20 日
    assert rs.day_rate_of({"rates": {"roles": [{"rate": 1_000_000}, {"rate": 800_000}]}}) is None    # 単金が分かれると決めない


def test_題の未決の数が_0_のときは言い回しを変える():
    t = "目的: {n} つ。{tbd?測り方は # つが未決|測り方に未決は無い}"
    assert rs._fill_title(t, [["a"], ["b"]], 2) == "目的: 2 つ。測り方に未決は無い"
    assert rs._fill_title(t, [["TBD"], ["b"]], 2) == "目的: 2 つ。測り方は 1 つが未決"


def test_PJ_の目標は文と表を_1_枚に収める_前の枚を文だけにしない(deck, tmp_path):
    (tmp_path / "docs").mkdir()
    # 升は長い 1 文（「。」ごとに改行するので、短い文を並べると行が増えて 1 枚の狙いと別の話になる。131）
    one = lambda x, n: (x * n)[:-1] + "。"  # noqa: E731
    rows = [{"aspect": a, "goal": one("目標の文の", 6), "criteria": one("達成の基準の文の", 9), "measure": one("測り方の文の", 6),
             "when": "受入の承認の時", "basis": "決定の記録 No.1"} for a in ("納期", "範囲", "品質", "費用")]
    import yaml as _y
    (tmp_path / "docs/plan.yaml").write_text(_y.safe_dump({"project_goals": {"policy": one("なぜこの目標かの文の", 12), "items": rows}},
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
def test_フェーズが_9_列でも位置づけの図は全部の列を出し_文書の無いフェーズは細い列で崩れない(deck, tmp_path, focus):
    rs.REF = REFS.Refs()
    cat = _many_phases()
    rs.front_pages(deck, tmp_path, cat, focus, [])
    slides = [x["slide"] for x in deck.slides if x["title"].startswith("この文書の位置づけ")]
    heads = [x.text_frame.text for s in slides for x in s.shapes if x.name == "フェーズ"]
    names = [p["name"] for p in cat["legend"]["phases"]]
    assert all(n.replace("\n", "") in {h.replace("\n", "") for h in heads} for n in names)   # 全部のフェーズの名前が出る（略さない）
    assert all("…" not in t for t in heads)
    p = tmp_path / "m.pptx"
    deck.prs.save(p)
    assert rs.check_pptx(p, toc=False) == []
    for s in slides:
        assert _band_slack(s) >= SLACK and rs.line_crossings(s) == []
    m = doc_map.model(cat)
    lay = doc_map.layout(m)
    _check_lines(m, lay)
    assert len(lay["edges"]) + len(lay["hidden"]) == len(m["edges"])


def _stairs():
    """3 つの列に 4・4・3 つ、前の列の最後の箱から次の列の最初の箱へ流れる目録（10pt では 1 枚の高さに入らず、字を下げれば入る。
    冒頭の文は文ごとに改行するので、下限の字でも 3 行の文が上に入る大きさにする。131）。"""
    legend = {"phases": [{"name": n, "letters": [c]} for n, c in (("要件定義", "R"), ("基本設計", "D"), ("テスト", "T"))]}
    docs = []
    for c in "RDT":
        docs += [{"id": f"DOC-{c}{k:02d}", "name": f"{c} の成果物 {k}", "feeds": []} for k in range(1, 4 if c == "T" else 5)]
    ids = [d["id"] for d in docs]
    for a, b in itertools.pairwise(ids):
        next(d for d in docs if d["id"] == a)["feeds"] = [{"to": b, "what": "内容"}]
    docs += [{"id": "DOC-X02", "name": "用語集", "phase": "横断"}]
    return {"legend": legend, "documents": docs}


def _sizes(slide):
    return {r.font.size.pt for x in slide.shapes if x.has_text_frame and rs.is_doc_map_shape(x.name)
            for pa in x.text_frame.paragraphs for r in pa.runs if r.font.size}


def test_位置づけの図が_1_枚に入らなければ図の字を下げて_1_枚に入れ_2_枚には分けない(deck, tmp_path):
    """オーナーの決定（2026-12-20）: 位置づけの枚は全部の文書で 1 枚。入らなければ図の字を 10pt から 0.5pt ずつ下げる（下限は
    style.yaml の size.doc_map.slide_min）。字と配置は目録だけで決まり、どの文書でも同じ。"""
    rs.REF = REFS.Refs()
    cat = _stairs()
    m = doc_map.compact(doc_map.model(cat))
    sc, _ = rs.doc_map_scale(m, (rs.W - 2 * rs.MARGIN) / rs.Pt(1), rs.doc_map_room(rs.DOC_MAP_LEAD_LINES))
    assert sc < 1 and doc_map.FONT * sc >= rs.DOC_MAP_MIN_PT   # 10pt では入らない目録
    for did in ("DOC-R02", "DOC-T03"):
        rs.front_pages(deck, tmp_path, cat, did, [])
    slides = [x["slide"] for x in deck.slides if x["title"].startswith("この文書の位置づけ")]
    assert [x["title"] for x in deck.slides if x["title"].startswith("この文書の位置づけ")] == ["この文書の位置づけ"] * 2
    assert _sizes(slides[0]) == _sizes(slides[1]) == {doc_map.FONT * sc}   # 箱・見出し・帯の名前の字は全部同じ大きさで、どの文書でも同じ
    assert _shapes(slides[0]) == _shapes(slides[1])
    p = tmp_path / "m.pptx"
    deck.prs.save(p)
    assert rs.check_pptx(p, toc=False) == []
    for s in slides:
        assert _band_slack(s) >= SLACK and rs.line_crossings(s) == []
        assert all(r.font.size is None or r.font.size.pt >= rs.MIN_PT for x in s.shapes if x.has_text_frame and not rs.is_doc_map_shape(x.name)
                   for pa in x.text_frame.paragraphs for r in pa.runs)   # 下げるのは図の字だけ（冒頭の文・題は下げない）


def test_図の字の下限は位置づけの枚の図だけに効き_ほかの枚や図の外の字は_size_min_で見る(deck, tmp_path):
    assert rs.DOC_MAP_MIN_PT < rs.MIN_PT and rs.DOC_MAP_PTS[0] == doc_map.FONT and rs.DOC_MAP_PTS[-1] == rs.DOC_MAP_MIN_PT
    for title in ("この文書の位置づけ", "別の図の枚"):
        s = deck.add("図・表", title)
        rs.textbox(s, rs.MARGIN, rs.BODY_TOP, rs.Inches(3), rs.Inches(0.5), "箱", pt=rs.DOC_MAP_MIN_PT, name="文書:DOC-R01")
        rs.textbox(s, rs.MARGIN, rs.BODY_TOP + rs.Inches(1), rs.Inches(3), rs.Inches(0.5), "文", pt=rs.DOC_MAP_MIN_PT, name="説明")
        rs.textbox(s, rs.MARGIN, rs.BODY_TOP + rs.Inches(2), rs.Inches(3), rs.Inches(0.5), "小さすぎる", pt=rs.DOC_MAP_MIN_PT - 0.5, name="文書:DOC-R02")
    p = tmp_path / "m.pptx"
    deck.prs.save(p)
    small = {(x["slide"], x["shape"]) for x in rs.check_pptx(p, toc=False) if "未満の字" in x["kind"]}
    n = len(deck.prs.slides)
    assert small == {(n - 1, "説明"), (n - 1, "文書:DOC-R02"), (n, "文書:DOC-R01"), (n, "説明"), (n, "文書:DOC-R02")}


def _crowded(n=8):
    """要件定義の列に箱が n（既定 8）、この文書（DOC-R01）から次の列の 12 の箱へ矢印が出る目録（畳むだけでは縦に入らない）。"""
    legend = {"phases": [{"name": n, "letters": [c]} for n, c in (("計画", "P"), ("要件定義", "R"), ("基本設計", "D"), ("テスト", "T"))]}
    docs = [{"id": "DOC-P01", "name": "PJ計画書", "feeds": [{"to": "DOC-R01", "what": "体制"}]}]
    docs += [{"id": f"DOC-R{k:02d}", "name": f"要件定義の成果物 {k}"} for k in range(1, n + 1)]
    docs[1]["feeds"] = [{"to": f"DOC-D{k:02d}", "what": "要件"} for k in range(1, 13)]
    docs += [{"id": f"DOC-D{k:02d}", "name": f"基本設計の成果物 {k}"} for k in range(1, 13)]
    docs += [{"id": "DOC-X02", "name": "用語集", "phase": "横断"}, {"id": "DOC-X03", "name": "RFP対応表", "phase": "横断"},
             {"id": "DOC-X04", "name": "決定の記録", "phase": "横断"}]
    return {"legend": legend, "documents": docs}


def test_下限の字でも入らない図は_1_枚のまま検査で下の帯に重なると出る(deck, tmp_path):
    """下限（size.doc_map.slide_min）より字を下げず、2 枚にも分けない。入らないことは検査が崩れとして出す（黙って通さない。
    直し方は目録の map_group で箱をまとめる）。"""
    rs.REF = REFS.Refs()
    rs.front_pages(deck, tmp_path, _crowded(16), "DOC-R01", [])   # 要件定義の列に箱が 16（8pt でも縦に入らない）
    slides = [x["slide"] for x in deck.slides if x["title"].startswith("この文書の位置づけ")]
    assert len(slides) == 1 and _sizes(slides[0]) == {rs.DOC_MAP_MIN_PT}
    p = tmp_path / "m.pptx"
    deck.prs.save(p)
    found = rs.check_pptx(p, toc=False)
    kinds = {x["kind"] for x in found}
    assert "図が下の帯に重なる" in kinds or "スライドの外" in kinds
    assert not any("未満の字" in k for k in kinds)
    assert any("map_group" in x.get("hint", "") for x in found)   # 直し方（箱をまとめる）も言う


# マイグレで増える 8 文書（今の目録では、今ある箱に含めて図の箱は増やしていない）
MIG_EIGHT = ("DOC-R06", "DOC-R15", "DOC-R16", "DOC-P17", "DOC-D05", "DOC-D06", "DOC-T05", "DOC-T11")


def _bundled_catalog(tmp_path):
    """同梱の目録（docs/documents.yaml）だけを読む。案件の種類・テーラリング・案件の様式は重ねない（重ねると案件ごとに結果が変わる）。"""
    docs = tmp_path / "bundled/docs"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "documents.yaml").write_bytes((pathlib.Path(render.__file__).resolve().parents[1] / "docs/documents.yaml").read_bytes())
    return render_forms.load_catalog(docs.parent)[0]


def _bundled_with_own_boxes(tmp_path):
    """同梱の目録で、マイグレで増える 8 文書を今ある箱に含めず、1 文書 1 箱にしたもの（箱が 8 つ増える）。"""
    cat = copy.deepcopy(_bundled_catalog(tmp_path))
    for d in cat["documents"]:
        if d.get("id") in MIG_EIGHT:
            for k in ("map", "map_with", "map_group"):
                d.pop(k, None)
    return cat


def _position_slides(deck):
    return [x["slide"] for x in deck.slides if x["title"] == "この文書の位置づけ"]


def test_同梱の目録で確かめるテストは_案件のテーラリングを重ねない(tmp_path, monkeypatch):
    """案件で作らないと決めた文書があると位置づけの図の箱が変わり、同梱の目録を見るテストが案件の CI で落ちた（マイグレの文書を作らない案件）。"""
    case = tmp_path / "case"
    (case / "docs/00-project").mkdir(parents=True)
    (case / "docs/documents.yaml").write_bytes((pathlib.Path(render.__file__).resolve().parents[1] / "docs/documents.yaml").read_bytes())
    rows = "".join(f"  - {{doc: {d}, create: 作成しない}}\n" for d in MIG_EIGHT)
    (case / "docs/00-project/tailoring.yaml").write_text("items:\n" + rows, encoding="utf-8")
    clean = tmp_path / "clean"
    (clean / "docs").mkdir(parents=True)
    (clean / "docs/documents.yaml").write_bytes((case / "docs/documents.yaml").read_bytes())
    plain = doc_map.compact(doc_map.model(render_forms.load_catalog(clean)[0], []))["order"]
    monkeypatch.setattr(render, "__file__", str(case / "tools/render.py"))
    cm = doc_map.compact(doc_map.model(_bundled_with_own_boxes(tmp_path), []))
    assert len(cm["order"]) >= len(plain) + 6


def test_位置づけの図はマイグレの_8_文書を_1_つずつ箱にしても_余白を詰めて_1_枚に_8pt_以上で入る(deck, tmp_path):
    """backlog 167: 下限の字でも入らないときは、字を下げずに、箱の余白を詰め、それでも入らなければ冒頭の文を減らす。
    1 枚のまま・線は引いたまま（2 枚に分けない。オーナーの決定 2026-12-20）。"""
    rs.REF = REFS.Refs()
    cat = _bundled_with_own_boxes(tmp_path)
    cm = doc_map.compact(doc_map.model(cat, []))
    normal, _ = rs.doc_map_scale(cm, (rs.W - 2 * rs.MARGIN) / rs.Pt(1), rs.doc_map_room(rs.DOC_MAP_LEAD_LINES))
    assert len(cm["order"]) >= len(doc_map.compact(doc_map.model(_bundled_catalog(tmp_path), []))["order"]) + 6
    assert doc_map.FONT * normal == rs.DOC_MAP_MIN_PT
    for did in ("DOC-R15", "DOC-D05", "DOC-P17", "DOC-D11"):   # 増えた箱・まとまりの箱の中の文書・帯の文書
        rs.front_pages(deck, tmp_path, cat, did, [])
    slides = _position_slides(deck)
    assert len(slides) == 4 and all(min(_sizes(x)) >= rs.DOC_MAP_MIN_PT for x in slides)
    assert _shapes(slides[0]) == _shapes(slides[1])   # 図はどの文書でも同じ（違うのは太い枠だけ）
    p = tmp_path / "m.pptx"
    deck.prs.save(p)
    assert rs.check_pptx(p, toc=False) == []
    for s in slides:
        assert rs.line_crossings(s) == []
        # 箱の余白を詰めても、字は枠の左の線から 3pt 以上離す
        assert min(x.text_frame.margin_left for x in s.shapes if x.name.startswith("文書:")) >= rs.Pt(3)


def test_今の目録の位置づけの図は_余白を詰めずに今までの形(deck, tmp_path):
    cat = _bundled_catalog(tmp_path)
    cm = doc_map.compact(doc_map.model(cat, []))
    avail = (rs.W - 2 * rs.MARGIN) / rs.Pt(1)
    sc, lay = rs.doc_map_plan(cm, avail)
    assert (sc, lay) == rs.doc_map_scale(cm, avail, rs.doc_map_room(rs.DOC_MAP_LEAD_LINES)) and lay["pad"] == doc_map.PAD


def test_横断の文書の位置づけも同じ図で_帯の箱を強調する(deck, tmp_path):
    rs.REF = REFS.Refs()
    rs.front_pages(deck, tmp_path, CAT, "DOC-X02", [])
    s = next(x["slide"] for x in deck.slides if x["title"] == "この文書の位置づけ")
    band = [x for x in s.shapes if x.name.startswith("文書:DOC-X")]
    assert len(band) == 1 and band[0].line.width == rs.Pt(2.25) and band[0].width >= rs.Pt(doc_map.BAND_MIN_W) - 2
    assert [x.text_frame.text for x in s.shapes if x.name == "フェーズ"][:2] == ["計画", "要件定義"]
    p = tmp_path / "m.pptx"
    deck.prs.save(p)
    assert rs.check_pptx(p, toc=False) == []


def test_相手が_3_つ以上で文が長すぎるときは数で言う():
    m = doc_map.model(_crowded())
    t = "".join(doc_map.position_text(m, "DOC-R01", what=False, names=False))
    assert "12 つの成果物へ引き継ぐ" in t and "PJ計画書を受けて作る" in t   # 2 つ以下は名前のまま


def test_同梱の目録の位置づけの図は_8pt_以上で_1_枚に入り_社内向け_補足資料_図に出さない文書は箱にしない(tmp_path):
    """全部の担当の目録を混ぜた後に 8pt でも入らなかった（2026-12-20）。要件定義の列を map_group でまとめて入れた。
    目録に文書を足して入らなくなったら、ここが落ちる（同じ列の近い文書を map_group でまとめる）。"""
    cat = _bundled_catalog(tmp_path)
    m = doc_map.model(cat, [])
    cm = doc_map.compact(m)
    sc, lay = rs.doc_map_scale(cm, (rs.W - 2 * rs.MARGIN) / rs.Pt(1), rs.doc_map_room(rs.DOC_MAP_LEAD_LINES))
    assert doc_map.FONT * sc >= rs.DOC_MAP_MIN_PT
    assert lay["h"] * sc <= rs.doc_map_room(rs.DOC_MAP_LEAD_LINES) + 0.01 and lay["w"] * sc <= (rs.W - 2 * rs.MARGIN) / rs.Pt(1) + 0.01
    hidden = {d["id"] for d in cat["documents"] if d.get("supplement") or d.get("map") is False or render.internal_doc(d)}
    assert {"DOC-P90", "DOC-P15", "DOC-R00-DS"} <= hidden
    assert not hidden & set(cm["docs"]) and not hidden & set(m["docs"])
    members = {x for x, _ in itertools.chain.from_iterable(cm["members"].values())}   # 箱にまとめた中の文書（map: false でも相手の箱に入る文書がある）
    assert not {"DOC-P90", "DOC-P15", "DOC-R00-DS", "DOC-P01-DS", "DOC-P02-DS"} & members


def test_同梱の目録は後ろ向きのつながりが無く_全体テスト計画書は移行計画書を受けて作る(tmp_path):
    """オーナー 2026-12-20: 移行設計書（基本設計）→ 全体テスト計画書（要件定義）は順が逆なので外した。移行設計書は結合テスト仕様書で受ける。"""
    cat = _bundled_catalog(tmp_path)
    m = doc_map.model(cat, [])
    assert doc_map.backward(m) == []
    assert ("DOC-D04", "DOC-T03") in {(e["from"], e["to"]) for e in m["edges"]}
    t = "".join(doc_map.position_text(m, "DOC-T01", what=False))
    assert "移行計画書を受けて作る" in t and "移行設計書" not in t


def test_入力の文書があるマイグレの案件でも位置づけの図は_1_枚に入る(tmp_path):
    """案件の位置づけの図には、入力（RFP）の箱も足される。全部の文書を作る案件（マイグレ）で、下の帯に重ならないこと。"""
    cat = _bundled_catalog(tmp_path)
    rfp = {"id": "RFP", "label": "RFP", "name": "提案依頼書", "file": "samples/rfp/a.md",
           "feeds": [{"to": "DOC-X03", "what": "RFP の項目を写して行き先を決める"}, {"to": "DOC-P01", "what": "業務の目的・日程の期限・提案の範囲を受ける"}]}
    cm = doc_map.compact(doc_map.model(cat, [rfp]))
    sc, lay = rs.doc_map_scale(cm, (rs.W - 2 * rs.MARGIN) / rs.Pt(1), rs.doc_map_room(rs.DOC_MAP_LEAD_LINES))
    assert lay["h"] * sc <= rs.doc_map_room(rs.DOC_MAP_LEAD_LINES) + 0.01
