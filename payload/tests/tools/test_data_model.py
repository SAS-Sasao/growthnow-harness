"""データモデル（概念）（DOC-R04。オーナー指示 2026-12-20「ER や DDL に入る前の、機能全体を俯瞰で見るためのモデル図。Excel と HTML」）。

tools/data_model.py の組み立てと、図（主題領域の関係・主題領域ごと）・表・Excel・検査（spec_check の DM1〜DM3）を見る。
"""
import copy
import re
import xml.etree.ElementTree as ET

import pytest
import yaml

import data_model as DM
import er_diagram as ER
from conftest import graded
import diagrams as dg

BR = {"processes": [{"id": "BP-01", "name": "受注"}, {"id": "BP-02", "name": "請求"}, {"id": "BP-03", "name": "マスタの管理"},
                    {"id": "BP-04", "name": "会議"}],
      "items": [{"id": "BR-001", "title": "受注を登録する", "process": "BP-01"}, {"id": "BR-002", "title": "請求書を出す", "process": "BP-02"}]}
FR = {"items": [{"id": "FN-001", "name": "受注の登録", "kind": "機能", "br": ["BR-001"]},
                {"id": "FN-002", "name": "請求書の発行", "kind": "機能", "br": ["BR-002"]}]}
DMY = {
    "areas": [{"id": "DA-01", "name": "取引先", "kind": "マスタ", "summary": "医療機関と請求先"},
              {"id": "DA-02", "name": "受注", "kind": "トランザクション"},
              {"id": "DA-03", "name": "請求", "kind": "トランザクション"}],
    "items": [
        {"id": "CE-001", "name": "医療機関", "type": "リソース", "area": "DA-01", "uses": [{"process": "BP-03", "ops": "CRU"}, {"process": "BP-01", "ops": "R"}],
         "relations": [{"to": "CE-002", "card": "多対1", "what": "請求書を送る先"}]},
        {"id": "CE-002", "name": "請求先", "type": "リソース", "area": "DA-01", "uses": [{"process": "BP-03", "ops": "CRU"}]},
        {"id": "CE-003", "name": "受注", "type": "イベント", "area": "DA-02", "fn": ["FN-001"], "br": ["BR-001"],
         "uses": [{"process": "BP-01", "ops": "CRU"}, {"process": "BP-02", "ops": "R"}],
         "relations": [{"to": "CE-001", "card": "多対1", "what": "注文した医療機関"}, {"to": "CE-004", "card": "1対多", "what": "受注の明細"}]},
        {"id": "CE-004", "name": "受注の明細", "type": "イベント", "area": "DA-02", "uses": [{"process": "BP-01", "ops": "CRU"}]},
        {"id": "CE-005", "name": "請求", "type": "イベント", "area": "DA-03", "fn": ["FN-002"],
         "uses": [{"process": "BP-02", "ops": "cr"}], "relations": [{"to": "CE-002", "card": "多対1"}, {"to": "CE-003", "card": "1対多"}]},
        {"id": "CE-006", "name": "消費税率", "type": "ルール", "area": "DA-03", "uses": [{"process": "BP-02", "ops": "R"}]},
        {"id": "CE-007", "name": "古い区分", "type": "リファレンス", "area": "DA-01", "status": "削除"},
    ],
}


def _data(dm=None):
    return {"data-model": DMY if dm is None else dm, "business-requirements": BR, "functional-requirements": FR}


def _svgs(html: str) -> list[ET.Element]:
    return [ET.fromstring(m.group(0)) for m in re.finditer(r"(?ms)^<svg .*?^</svg>", html)]


def test_原本を読み_削除の行を除き_関連の向きは多の側を子にする():
    m = DM.model(_data())
    assert list(m["ents"]) == ["CE-001", "CE-002", "CE-003", "CE-004", "CE-005", "CE-006"]   # 削除の CE-007 は出ない
    assert m["area_of"]["DA-02"]["ents"] == ["CE-003", "CE-004"]
    assert m["ents"]["CE-005"]["uses"] == [("BP-02", "CR")]                                    # CRUD の字は C・R・U・D の順にそろえる
    assert DM.creators(m["ents"]["CE-003"]) == ["BP-01"]
    assert DM._direction("CE-003", "CE-004", "1対多") == ("CE-004", "CE-003")                # 1対多 は相手（多の側）が子
    assert DM.ends("多対1") == ("多", "1") and DM.ends("いくつか") == ("", "")
    assert DM.fn_entities(m) == {"FN-001": ["CE-003"], "FN-002": ["CE-005"]}                 # 機能要件 → エンティティの逆引き
    links = {(x["a"], x["b"]): x["n"] for x in DM.area_links(m)}
    assert links == {("DA-02", "DA-01"): 1, ("DA-03", "DA-01"): 1, ("DA-02", "DA-03"): 1}   # 主題領域をまたぐ関連（子の領域 → 親の領域）


def _boxes_and_lines(lay):
    return [(b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]) for b in lay["boxes"].values()], lay["lines"]


def _crosses_box(lines, boxes) -> list:
    """線の線分が箱の内側を通るか（端点の辺に触れるのは良い）。"""
    bad = []
    for ln in lines:
        for (x1, y1), (x2, y2) in zip(ln["pts"], ln["pts"][1:]):
            for (l, t, r, b) in boxes:
                if x1 == x2 and l + 0.5 < x1 < r - 0.5 and min(y1, y2) < b - 0.5 and max(y1, y2) > t + 0.5:
                    bad.append((ln["a"], ln["b"], (l, t)))
                if y1 == y2 and t + 0.5 < y1 < b - 0.5 and min(x1, x2) < r - 0.5 and max(x1, x2) > l + 0.5:
                    bad.append((ln["a"], ln["b"], (l, t)))
    return bad


def test_主題領域ごとの図は_ほかの主題領域の相手も置き_線は箱を横切らない():
    m = DM.model(_data())
    page, = ER.concept_pages(m, "DA-02")
    assert {i: b["inner"] for i, b in page.boxes.items()} == {"CE-001": False, "CE-003": True, "CE-004": True, "CE-005": False}
    boxes, lines = _boxes_and_lines({"boxes": page.boxes, "lines": [{"a": ln["rel"].child, "b": ln["rel"].parent, "pts": ln["pts"]} for ln in page.lines]})
    assert len(lines) == 3 and not _crosses_box(lines, boxes)
    marks = {(ln["rel"].child, ln["rel"].parent): ln["marks"] for ln in page.lines}
    assert marks == {("CE-003", "CE-001"): ("foot", "bar"), ("CE-004", "CE-003"): ("foot", "bar"), ("CE-003", "CE-005"): ("foot", "bar")}


def test_エンティティが多くても線は箱を横切らない():
    areas = [{"id": f"DA-{k:02d}", "name": f"領域{k}", "kind": "マスタ" if k < 3 else "トランザクション"} for k in range(1, 6)]
    items = []
    for i in range(1, 61):
        rel = [{"to": f"CE-{(i * 7) % 60 + 1:03d}", "card": "多対1"}, {"to": f"CE-{(i * 13) % 60 + 1:03d}", "card": "1対多"}]
        items.append({"id": f"CE-{i:03d}", "name": f"エンティティ {i} の少し長い名前", "type": list(DM.TYPES)[i % 4],
                      "area": f"DA-{i % 5 + 1:02d}", "uses": [{"process": "BP-01", "ops": "R"}], "relations": rel})
    m = DM.model(_data({"areas": areas, "items": items}))
    for a in m["areas"]:
        for page in ER.concept_pages(m, a["id"]):
            assert ER.measure(page)["through"] == 0 and ER.print_pt(page) >= 8, a["id"]
    lay = DM.overview_layout(m)
    boxes, lines = _boxes_and_lines(lay)
    assert not _crosses_box(lines, boxes)
    assert all(len(DM._wrap(t, 999, 10)) == 1 for b in lay["boxes"].values() for t, _, _ in b["lines"])   # 切らずに折り返しただけ


def test_図は_HTML_の_figure_で凡例と多重度の字を持ち_原本が無ければ理由の1行():
    html = dg.render_figure("data_area", _data(), doc_id="DOC-R04", purpose="何がどうつながるか", detail="下の関連の一覧")
    svgs = _svgs(html)
    assert len(svgs) == 3                                    # of を省くと主題領域ごとに全部
    tx = "".join("".join(t.itertext()) for s in svgs for t in s.iter("text"))
    for w in ("この主題領域のエンティティ", "ほかの主題領域のエンティティ（中身はその領域の図にある）", "多", "1"):
        assert w in tx, w
    assert "…" not in html and "CE-0" not in tx and "DA-0" not in tx   # 図の文字に ID を出さない・切らない
    assert "stroke-dasharray" not in html                    # 概念の線は全部実線。ほかの主題領域の箱も破線にしない
    one = dg.render_figure("data_area", _data(), doc_id="DOC-R04", of="DA-01")
    assert len(_svgs(one)) == 1 and "取引先" in one
    ov = dg.render_figure("data_areas", _data(), doc_id="DOC-R04")
    assert "主題領域の関係" in ov and "トランザクションの主題領域" in ov
    assert dg.render_figure("data_areas", {}, doc_id="T").startswith('<p class="fig-missing">')


def test_表は名前が主で_ID_は右端_関連の相手に多重度_業務の_CRUD():
    m = DM.model(_data())
    cols, rows, note = DM.view_rows(m, "dm_entities")
    assert cols[-1] == ("ID", 8, "id") and rows[0][0] == "医療機関"
    juchu = next(r for r in rows if r[-1] == "CE-003")
    assert juchu[3] == "受注" and juchu[4] == "請求"                   # 作る業務・使う業務（業務の名前）
    assert "医療機関（1）" in juchu[6] and "受注の明細（多）" in juchu[6]  # 相手の件数
    assert "受注の登録（FN-001）" in juchu[7]                          # 根拠の要件は名前（ID）
    cols, rows, note = DM.view_rows(m, "dm_crud")
    assert [c[0] for c in cols] == ["主題領域", "エンティティ", "受注", "請求", "マスタの管理", "ID"]
    assert next(r for r in rows if r[-1] == "CE-003")[2:5] == ["CRU", "R", ""]
    assert "会議" in note                                              # どのエンティティも使わない業務を注記
    cols, rows, _ = DM.view_rows(m, "dm_relations")
    assert ["受注", "1 対 多", "受注の明細"] == rows[2][:3] or any(r[:3] == ["受注", "1 対 多", "受注の明細"] for r in rows)
    html = DM.view_html(m, "dm_entities", "エンティティ一覧")
    assert 'id="id-CE-003"' in html and "<th" in html and "data-label" in html
    _, rows, note = DM.view_rows(m, "dm_types")
    assert [r[0] for r in rows] == list(DM.TYPES) and "T 字形 ER" in note


def test_Excel_は表紙と図の画像のシートと表のシートを持つ(tmp_path):
    pytest.importorskip("openpyxl")
    import openpyxl
    import doc_map
    cat = yaml.safe_load((DM.pathlib.Path(__file__).resolve().parents[2] / "docs/documents.yaml").read_text(encoding="utf-8"))
    d = next(x for x in cat["documents"] if x["id"] == DM.DOC_ID)
    p = tmp_path / "r04.xlsx"
    w = DM.build_xlsx(_data(), d, p, "r04.xlsx", "2026-12-20", "v1", doc_map.model(cat), "試し")
    wb = openpyxl.load_workbook(p)
    names = wb.sheetnames
    assert names[0] == "表紙" and names[-1] == "出典と生成"
    for want in ("主題領域の関係", "図 取引先", "図 受注", "主題領域の一覧", "関連の一覧", "エンティティ一覧", "業務 × エンティティ", "種類の分け方"):
        assert any(n.endswith(want) for n in names), (want, names)
    img_sheets = [n for n in names if n.split(".", 1)[-1].startswith("図 ") or n.endswith("主題領域の関係")]
    assert not any("図の画像" in x for x in w)   # 画像の有無は警告（_trace に出る）にしない
    if DM.png(DM.overview_layout(DM.model(_data()))):   # 字体が無い環境では画像を貼らない（セルの中身は同じ）
        assert all(wb[n]._images for n in img_sheets)
    ent = wb[next(n for n in names if n.endswith("エンティティ一覧"))]
    vals = [str(c.value or "") for row in ent.iter_rows() for c in row]
    assert "医療機関" in vals and not any("原本" in v or ".yaml" in v for v in vals)


def test_Excel_の中身は日本語の字体の有無で変わらない_字体の無い_CI_の_render_check_でも合う(tmp_path, monkeypatch, capsys):
    """試しの案件の CI（spec-check の job に日本語の字体が無い）で、render --check が DOC-R04 の Excel と _trace で落ちた（2026-12-21）。
    字体が無いと画像の代わりに文をセルに書き、警告も _trace に出ていたため。セルの中身・並びと警告を画像の有無で変えない。"""
    pytest.importorskip("openpyxl")
    import doc_map
    import render
    import render_forms
    cat = yaml.safe_load((DM.pathlib.Path(__file__).resolve().parents[2] / "docs/documents.yaml").read_text(encoding="utf-8"))
    d = next(x for x in cat["documents"] if x["id"] == DM.DOC_ID)
    a, b = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    wa = DM.build_xlsx(_data(), d, a, "r04.xlsx", "2026-12-20", "v1", doc_map.model(cat), "試し")
    for lay in [DM.overview_layout(DM.model(_data()))]:
        data = DM.png(lay) if lay else None
        if data:   # 字体があれば、描いた画像の大きさは png_size と同じ
            from PIL import Image
            import io
            assert Image.open(io.BytesIO(data)).size == DM.png_size(lay)
    monkeypatch.setattr(doc_map, "_font_file", lambda *x, **k: None)
    wb_ = DM.build_xlsx(_data(), d, b, "r04.xlsx", "2026-12-20", "v1", doc_map.model(cat), "試し")
    assert wa == wb_
    assert render.norm(render_forms.text_of_file(a)) == render.norm(render_forms.text_of_file(b))
    assert "図の画像を貼れなかった" in capsys.readouterr().err   # 知らせは標準エラーにだけ出す
    lay = DM.overview_layout(DM.model(_data()))
    assert DM.png(lay) is None and DM.png_size(lay)[0] > 0      # 大きさは字体が無くても決まる


def test_検査_形と業務とのつながりと関連():
    bad = {"areas": [{"id": "DA-01", "name": "取引先", "kind": "マスター"}, {"id": "X-1", "name": "変"}],
           "items": [{"id": "CE-001", "name": "医療機関", "type": "人", "area": "DA-01", "relations": [{"to": "CE-002", "card": "N:1"}]},
                     {"id": "CE-002", "name": "請求先", "type": "リソース", "area": "DA-09", "uses": [{"process": "BP-77", "ops": "R"}]},
                     {"id": "CE-003", "name": "孤立", "type": "イベント", "area": "DA-01", "uses": [{"process": "BP-01", "ops": "R"}]}]}
    out = DM.checks(_data(bad))
    msgs = {(lv, code, msg) for lv, code, msg in out}
    text = " ".join(m for _, _, m in msgs)
    assert ("error", "DM1") in {(lv, c) for lv, c, _ in msgs}
    for w in ("X-1", "DA-09", "BP-77", "マスター", "「人」", "N:1"):
        assert w in text, w
    assert any(c == "DM2" and "CE-001" in m for _, c, m in msgs)        # どの業務も使わず根拠も無い
    assert any(c == "DM2" and "BP-02" in m for _, c, m in msgs)         # どのエンティティも使わない業務
    assert any(c == "DM2" and "作る業務" in m for _, c, m in msgs)       # C の無いイベント
    assert any(c == "DM3" and "CE-003" in m for _, c, m in msgs)        # 関連の無いエンティティ
    assert all(lv == "warn" for lv, c, _ in msgs if c in ("DM2", "DM3"))
    rel = graded(DM.checks(_data(bad), "req"), "req")
    assert any(lv == "error" and c == "DM2" for lv, c, _ in rel) and any(lv == "error" and "マスター" in m for lv, _, m in rel)
    assert [(lv, c, m.split("「")[0]) for lv, c, m in DM.checks(_data())] == [("warn", "DM2", "業務 BP-04"), ("warn", "DM3", "エンティティ CE-006")]
    assert DM.checks({"business-requirements": BR}) == []
    assert graded(DM.checks({"business-requirements": BR}, "req"), "req")[0][:2] == ("error", "DM1")   # 要件の承認では原本が無いとエラー


def test_spec_check_は_DM_と主題領域の_ID_を読み_関連の相手が無いと_Y3(tmp_path):
    import spec_check
    import test_spec_check as T
    files = dict(T.OK_REQ)
    files[T.R("data-model.yaml")] = """
        meta: {renders_to: [{doc: DOC-R04, part: "1"}]}
        areas:
          - {id: DA-01, name: 受注, kind: トランザクション}
        items:
          - {id: CE-001, name: 受注, type: イベント, area: DA-01, fn: [FN-001], uses: [{process: BP-01, ops: CRU}],
             relations: [{to: CE-009, card: 多対1}]}
          - {id: CE-002, name: 受注の明細, type: イベント, area: DA-01, fn: [FN-001], uses: [{process: BP-01, ops: CRU}]}
    """
    root = T.make(tmp_path, files)
    rep = spec_check.run(root, None, False)
    y3 = [i["msg"] for i in rep.items if i["code"] == "Y3"]
    assert any("CE-009" in m for m in y3) and not any("DA-01" in m or "CE-001" in m for m in y3)
    assert any(i["code"] == "DM3" for i in rep.items)                # 関連が実在しない → 関連 0 本
    assert not [i for i in rep.items if i["code"] in ("M1", "M2", "M3", "M4", "F1", "F2", "E1", "E2", "E3") and "data-model" in i["where"]]
    assert not [i for i in rep.items if i["code"] in ("F1", "F2", "E1", "E2", "E3")]   # 目録の DOC-R04 の章・図・冒頭の文
    (tmp_path / "b").mkdir()
    root2 = T.make(tmp_path / "b", dict(T.OK_REQ))
    assert "DM1" in T.codes(root2, release="req") and "DM1" not in T.codes(root2)


def test_自分を指す関連だけのエンティティにも_つながりが無いと知らせる():
    d = _data()
    alone = next(e for e in d["data-model"]["items"] if e["id"] == "CE-006")
    alone["relations"] = [{"to": "CE-006", "card": "1対多", "what": "上位"}]
    assert any(c == "DM3" and "CE-006" in m for _, c, m in DM.checks(d))


def test_図の置き場所の知らない_ID_と重複を知らせる():
    d = _data()
    a = d["data-model"]["areas"][0]
    a["er_columns"] = [["CE-001", "CE-777"], ["CE-001"]]
    got = [m for lv, c, m in DM.checks(d) if c == "DM1" and "er_columns" in m]
    assert len(got) == 2 and any("CE-777" in m and a["id"] in m for m in got) and any("CE-001" in m and "2 回" in m for m in got)
    a["er_columns"] = [["CE-001"]]
    assert not [m for _, _, m in DM.checks(d) if "er_columns" in m]


@pytest.mark.parametrize("empty", ["", None, "欄なし"])
def test_相手の定義が無い関連も_空の相手の関連も_一覧と注に残し_空は_DM1_で知らせる(tmp_path, empty):
    """設計の側（指す先の定義が無い外部キー）と同じに扱う。図には描けないが、書いたことが表から消えない。"""
    d = _data(copy.deepcopy(DMY))
    blank = {"what": "送り先"} if empty == "欄なし" else {"to": empty, "what": "送り先"}
    d["data-model"]["items"][0]["relations"] += [{"to": "CE-099", "card": "1対多", "what": "担当"}, blank]
    m = DM.model(d)
    _, rows, note = DM.view_rows(m, "dm_relations")
    assert [r[:4] for r in rows[:3]] == [["医療機関", "多 対 1", "請求先", "請求書を送る先"], ["医療機関", "1 対 多", "CE-099（定義なし）", "担当"],
                                         ["医療機関", "? 対 ?", "（相手が空）", "送り先"]]
    assert [r[4] for r in rows[1:3]] == ["取引先", "取引先"] and [r[6] for r in rows[1:3]] == ["CE-099", "—"]
    assert len(rows) == 7 and "関連 7。" in note and "多重度が決まっていない関連は 1 件" in note
    assert "「（定義なし）」の 1 件" in note and "「（相手が空）」の 1 件" in note and "図には描いていない" in note
    mates = next(r for r in DM.view_rows(m, "dm_entities")[1] if r[-1] == "CE-001")[6]
    assert "CE-099（定義なし）" in mates and "（相手が空）" in mates
    html = DM.view_html(m, "dm_relations")
    assert "CE-099（定義なし）" in html and "（相手が空）" in html and 'id="id-CE-099"' not in html
    assert len(ER.concept_pages(m, "DA-01")[0].lines) == len(ER.concept_pages(DM.model(_data(copy.deepcopy(DMY))), "DA-01")[0].lines)
    said = [(lv, msg) for lv, c, msg in DM.checks(d) if c == "DM1" and "相手（to）が空" in msg]
    assert len(said) == 1 and said[0][0] == "warn" and "CE-001" in said[0][1] and "送り先" in said[0][1]
    assert [lv for lv, c, msg in graded(DM.checks(d, "req"), "req") if "相手（to）が空" in msg] == ["error"]


def test_相手がそろっている関連の一覧には_定義なしも空も書かない():
    _, rows, note = DM.view_rows(DM.model(_data(copy.deepcopy(DMY))), "dm_relations")
    assert "定義なし" not in note + str(rows) and "相手が空" not in note + str(rows)


@pytest.mark.parametrize("bad", [["CE-002"], "CE-002"])
def test_関連の行が_to_と_card_の形でなければ知らせる(bad):
    d = _data(copy.deepcopy(DMY))
    d["data-model"]["items"][0]["relations"] = bad
    assert [c for lv, c, msg in DM.checks(d) if "CE-001" in msg and "関連の行" in msg] == ["DM1"]


@pytest.mark.parametrize("value", [["CE-001", "CE-002"], "CE-001", {"左": ["CE-001"]}, ["CE-001", ["CE-002"]], [[["CE-001"]]], [[{"id": "CE-001"}]]])
def test_形の違う図の置き場所は_黙って読み替えず知らせる(value):
    d = _data(copy.deepcopy(DMY))
    d["data-model"]["areas"][0]["er_columns"] = value
    got = [(lv, msg) for lv, c, msg in DM.checks(d) if c == "DM1" and "er_columns" in msg and "の形でない" in msg]
    assert len(got) == 1 and got[0][0] == "warn" and "DA-01" in got[0][1]


@pytest.mark.parametrize("value", [None, [], [["CE-001", "CE-002"]], [["CE-001"], [], ["CE-002"]]])
def test_正しい形の図の置き場所には何も言わない(value):
    d = _data(copy.deepcopy(DMY))
    d["data-model"]["areas"][0]["er_columns"] = value
    assert not [msg for _, _, msg in DM.checks(d) if "er_columns" in msg]


def test_図の置き場所に_図に出ないほかの主題領域のエンティティを書いたら知らせる():
    d = _data(copy.deepcopy(DMY))
    d["data-model"]["areas"][0]["er_columns"] = [["CE-001", "CE-003", "CE-006"]]     # CE-003 は CE-001 の関連の相手、CE-006 は無関係
    got = [msg for lv, c, msg in DM.checks(d) if c == "DM1" and "er_columns" in msg]
    assert len(got) == 1 and "CE-006" in got[0] and "図に出ない" in got[0] and "CE-003" not in got[0]
