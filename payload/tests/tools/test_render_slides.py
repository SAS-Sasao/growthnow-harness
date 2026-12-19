from pathlib import Path

import pytest
import yaml

pptx = pytest.importorskip("pptx")
from pptx import Presentation  # noqa: E402

import render_slides as rs  # noqa: E402

EXPECTED_LAYOUTS = {"表紙", "目次", "章扉", "本文", "2 段", "比較", "図・表", "白紙"}


def _w(root: Path, rel: str, data) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")


@pytest.fixture
def case(tmp_path):
    """原本の YAML を最小限だけ持つ案件。"""
    root = tmp_path / "case"
    r = "docs/01-requirements"
    _w(root, "project.yaml", {"project": {"name": "テストの案件"}})
    _w(root, f"{r}/02-business/stakeholders.yaml", {
        "items": [{"id": "SH-01", "role": "決裁者", "dept": "TBD"}, {"id": "SH-02", "role": "窓口", "dept": "情シス"},
                  {"id": "SH-03", "role": "開発側の PM", "dept": "GrowthNow"}],
        "meetings": [{"name": "定例", "frequency": "週 1 回", "attendees": ["SH-02", "SH-03"], "purpose": "問合せ"}]})
    _w(root, f"{r}/04-plan/plan.yaml", {
        "team": [{"role": "経営層・決裁者", "who": "SH-01", "duty": "承認（権限は TBD）"},
                 {"role": "発注の窓口", "who": "SH-02", "duty": "回答"}, {"role": "開発側の PM", "who": "SH-03", "duty": "計画"},
                 {"role": "受入の承認", "who": "TBD", "duty": "承認"}],
        "schedule": [{"wbs": "1", "task": "要件定義"}, {"wbs": "2", "task": "設計"}]})
    _w(root, f"{r}/02-business/business-requirements.yaml", {"processes": [
        {"id": "BP-01", "name": "受注", "to_be": ["営業事務が受注を登録する", "システムが単価を当てる", "与信の限度を超えた受注の扱いは TBD"]}]})
    _w(root, f"{r}/03-system/architecture.yaml", {"items": [
        {"id": "AR-01", "layer": "アプリ", "choice": "案: Web のアプリ", "reason": "単純", "rejected": ["別案: 重い"]},
        {"id": "AR-02", "layer": "DB", "choice": "TBD（案: PostgreSQL）"},
        {"id": "AR-03", "layer": "認証", "choice": "TBD（案: OIDC）"}]})
    _w(root, f"{r}/04-plan/estimate.yaml", {"method": {"unit": "人日", "status": "案", "common_assumptions": ["前提 A", "B は含めない"]},
                                             "items": [{"id": "ES-01", "wbs": "1.1", "effort_days": 10}, {"id": "ES-02", "wbs": "2.1", "effort_days": "TBD"}]})
    _w(root, f"{r}/03-system/nonfunctional-requirements.yaml", {"items": [
        {"id": "NF-01", "category": "可用性", "requirement": "止めない", "target": "TBD", "grade": {"id": "A.1.1.1", "level": 2}}]})
    return root


def _mapping(tmp_path, drop_nfr=False) -> Path:
    m = yaml.safe_load(rs.MAPPING.read_text(encoding="utf-8"))
    if drop_nfr:
        m["slides"] = [s for s in m["slides"] if s["type"] != "nfr_grade"]
    p = tmp_path / "slides.yaml"
    p.write_text(yaml.safe_dump(m, allow_unicode=True), encoding="utf-8")
    return p


def test_様式にレイアウトがそろい崩れが無い(tmp_path):
    p = rs.build_template(tmp_path / "t.pptx")
    prs = Presentation(str(p))
    assert {lay.name for lay in prs.slide_layouts} == EXPECTED_LAYOUTS
    assert prs.slide_width == rs.W and prs.slide_height == rs.H  # 16:9
    assert len(prs.slides) >= 10  # 型の見本（体制図・全体図・表・マトリクス・比較・フロー・金額）
    assert rs.check_pptx(p) == []


def test_見本を作れて記載事項の必須の一覧を受け持つ(tmp_path, case):
    tpl = rs.build_template(tmp_path / "t.pptx")
    res = rs.render(case, tmp_path / "out", rs.MAPPING, tpl)
    prs = Presentation(res["path"])
    titles = [s.shapes.title.text for s in prs.slides if s.shapes.title is not None]
    assert any(t.startswith("体制") for t in titles)
    assert any(t.startswith("BP-01") for t in titles)
    assert any(t.startswith("付録: 非機能要求グレード 全メトリクス") for t in titles)
    assert rs.check_pptx(Path(res["path"])) == []
    # 図の要素は原本の ID を名前に持つ
    names = {sh.name for s in prs.slides for sh in s.shapes}
    assert {"AR:AR-01", "AR:AR-02", "手順:BP-01-S1", "開始:BP-01-START", "終了:BP-01-END"} <= names
    cov = rs.coverage(rs.MAPPING, res["covers"])
    nfr = cov["ipa-nfr-grade-2018.yaml"]
    assert nfr["total"] == 238 and nfr["missing"] == []
    # 選んだレベルが付録の表に出る
    texts = " ".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
    cells = " ".join(c.text for s in prs.slides for sh in s.shapes if sh.has_table for r in sh.table.rows for c in r.cells)
    assert "NF-01" in cells and "単価未定" in cells
    assert "詳細:" in texts
    # 原本に flow が無いので開始・終了は不明と書き、分岐は推して作らない
    assert "開始（きっかけ不明）" in texts and "終了（結果不明）" in texts
    assert not any(n.startswith("分岐:") for n in names)
    # 原本に costs が無いことを示す
    assert any("クラウド利用料などの費用が原本に無い" in t for t in titles)
    # 切った文字（…）はどこにも無い
    assert "…" not in texts and "…" not in cells


def test_網羅の検査が抜けを拾う(tmp_path):
    cov = rs.coverage(_mapping(tmp_path, drop_nfr=True))
    nfr = cov["ipa-nfr-grade-2018.yaml"]
    assert nfr["required"] and len(nfr["missing"]) == 238


def test_理由の無い対象外を拾う(tmp_path):
    m = yaml.safe_load(_mapping(tmp_path).read_text(encoding="utf-8"))
    m["checklists"][1]["excluded"] = [{"id": "GUIDE:DD.9.*"}]
    p = tmp_path / "s2.yaml"
    p.write_text(yaml.safe_dump(m, allow_unicode=True), encoding="utf-8")
    cov = rs.coverage(p)
    assert cov["ipa-requirements-guide-2.yaml"]["exclusions_without_reason"] == ["GUIDE:DD.9.*"]


def _sample_flow():
    sf = yaml.safe_load(rs.SAMPLE_FLOW.read_text(encoding="utf-8"))
    return rs.parse_flow(next(p for p in sf["processes"] if p["id"] == "BP-S1"), {x["id"]: x for x in sf["stakeholders"]}, {})


def test_業務フローは開始終了分岐差し戻しを持つ():
    lanes, nodes, edges, notes = _sample_flow()
    kinds = [n["kind"] for n in nodes]
    assert kinds.count("start") == 1 and kinds.count("end") == 2 and kinds.count("decision") == 2
    back = [e for e in edges if e.get("back")]
    assert len(back) == 1 and "差し戻し" in back[0]["label"]
    assert {e.get("label") for e in edges if e.get("label")} >= {"はい", "承認しない"}
    # レーンの順: 社外 → 社内の人 → 新しいシステム → 外部のシステム
    assert [l["type"] for l in lanes] == ["社外の人", "社内の人", "社内の人", "新しいシステム", "外部のシステム"]
    assert notes == []


def test_配置の関数は図形の一覧を返す():
    lanes, nodes, edges, _ = _sample_flow()
    items, h = rs.layout_flow(lanes, nodes, edges, 0, 0, rs.Inches(12.3))
    shapes = {i["id"]: i for i in items if i["type"] == "node"}
    assert shapes["BP-S1-START"]["shape"] == "terminator" and shapes["BP-S1-E1"]["style"] == "end"
    assert shapes["BP-S1-S3"]["shape"] == "diamond"
    assert all({"x", "y", "w", "h", "text"} <= set(n) for n in shapes.values())
    # 手段のアイコンは図形として名前を持つ（後で差し替えられる）
    assert any(i.get("id", "").startswith("BP-S1-S2#手段") for i in items)
    assert any(i["type"] == "edge" and i["from"] == "BP-S1-S3" and i["to"] == "BP-S1-S2" for i in items)


def test_箱の文字は切らない():
    lanes, nodes, edges, _ = _sample_flow()
    for its, _, _ in rs.flow_pages(lanes, nodes, edges, 0, 0, rs.Inches(12.3), rs.Inches(5.3)):
        for it in its:
            assert "…" not in str(it.get("text", ""))
    full = {n["id"]: n.get("box") or n["text"] for n in nodes}  # 箱には短い名前（label）か全文。切らない
    texts = " ".join(str(it.get("text", "")) for p in rs.flow_pages(lanes, nodes, edges, 0, 0, rs.Inches(12.3), rs.Inches(5.3)) for it in p[0])
    assert all(t in texts for t in full.values())


def test_要素の種類で形を変える():
    shapes = {k: rs.elem_items(k, "X", 0, 0, rs.Inches(2), rs.Inches(0.8), "X")[0].get("shape", "rect") for k in ("db", "queue", "document", "external", "app")}
    assert shapes == {"db": "can", "queue": "hcan", "document": "document", "external": "external", "app": "rect"}
    # バッチは二重線と歯車の印
    batch = rs.elem_items("batch", "X", 0, 0, rs.Inches(2), rs.Inches(0.8), "X")
    assert batch[0].get("compound") == "dbl" and any("gear" == i.get("shape") for i in batch)
    assert rs.infer_kind("DB", "PostgreSQL") == "db"


def test_費用の表と総額():
    sc = yaml.safe_load(rs.SAMPLE_COSTS.read_text(encoding="utf-8"))
    rows, strong, emph, notes, tbd_n, run_y = rs.cost_table(sc["costs"], sc["assumptions"])
    assert tbd_n == 2 and len(notes) == 10  # 初期の行は表に出さない
    assert rows[-1][0] == "合計（税込）" and len(strong) == 4 + 3
    # 月額 × 12 と年額の行の和（TBD の行は除く）
    assert run_y == (18000 + 27000 + 1875 + 18000 + 9000 + 2850 + 50000) * 12 + 360000
    cols, trows, _, _, series = rs.tco_rows(sc["costs"], sc["assumptions"])
    assert cols[1] == "1 年目" and cols[-1] == "5 年の合計"
    assert trows[-1][-1] == f"{1200000 + 30000000 + run_y * 5:,.0f}"


def test_Office_が無ければ使えないと返す(monkeypatch):
    import office_export
    monkeypatch.setattr(office_export.shutil, "which", lambda name: None)
    ok, why = office_export.available()
    assert not ok and "使えない" in why
    assert "error" in office_export.export(Path("x.pptx"), Path("."))


def test_出力先は工程の置き場(tmp_path):
    assert rs.deliverable_dir(tmp_path, "DOC-R03") == tmp_path / "deliverables/20-requirements"
    assert rs.deliverable_dir(tmp_path, "DOC-P01-DS") == tmp_path / "deliverables/10-pm"
    with pytest.raises(ValueError):
        rs.deliverable_dir(tmp_path, "DOC-Z01")


def test_要件定義ガイドの記載項目は全て置き場所がある():
    cov = rs.coverage(rs.MAPPING)
    g = cov["ipa-requirements-guide-2.yaml"]
    assert g["required"] and g["total"] == 330 and g["missing"] == []


def test_担当は_RFP_の_who_から取り_推した担当は推定と出す():
    shs = {"SH-02": {"id": "SH-02", "role": "営業事務", "dept": "営業部", "side": "発注元"}}
    rfp = {"RFP-021": {"id": "RFP-021", "who": ["営業事務"], "means": "画面"}}
    bp = {"id": "BP-T", "name": "試し", "flow": {"trigger": "t", "outcomes": ["o"],
                                              "steps": [{"id": "S1", "step": "受注を入れる", "source": ["RFP-021"], "fn": ["FN-001"]}]}}
    lanes, nodes, _, notes = rs.parse_flow(bp, shs, {}, None, rfp)
    s1 = next(n for n in nodes if n["id"] == "BP-T-S1")
    assert s1["lane"]["key"] == "SH-02" and s1["means"] == "screen"
    assert any("RFP" in x for x in notes)
    bp2 = {"id": "BP-U", "name": "試し", "to_be": ["営業事務が注文を受ける"]}
    lanes, nodes, _, notes = rs.parse_flow(bp2, shs, {}, [("営業事務", ["営業事務"], "SH-02", None)])
    s1 = next(n for n in nodes if n["id"] == "BP-U-S1")
    assert "推定" in s1["lane"]["rid"] and any("推定" in x for x in notes)


def test_業務フローは区分の帯を持ち_見本は_1_枚に収まる():
    import yaml
    sf = yaml.safe_load(rs.SAMPLE_FLOW.read_text(encoding="utf-8"))
    bp = next(p for p in sf["processes"] if p["id"] == "BP-S1")
    lanes, nodes, edges, _ = rs.parse_flow(bp, {x["id"]: x for x in sf["stakeholders"]}, {})
    assert [n["phase"] for n in nodes if n["id"].endswith(("S1", "S3", "S5", "S7"))] == ["受注の受付", "確認と承認", "受注の確定", "出荷の指示"]
    pages = rs.flow_pages(lanes, nodes, edges, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, rs.BODY_BOTTOM - rs.BODY_TOP)
    assert len(pages) == 1
    roles = {it.get("role") for it in pages[0][0] if it["type"] == "node"}
    assert {"区分:受注の受付", "区分:出荷の指示"} <= roles
    # 長い文で label が無くても、箱には全文（1 枚に入らないときだけ ID。draw_flow が決める）
    bp2 = {"id": "BP-L", "name": "長い", "flow": {"trigger": "t", "outcomes": ["o"], "steps": [{"id": "S1", "actor": "システム", "step": "あ" * 30}]}}
    _, n2, _, notes = rs.parse_flow(bp2, {}, {})
    s1 = next(n for n in n2 if n["id"] == "BP-L-S1")
    assert s1["box"] == "あ" * 30 and s1["box_short"] == "S1" and not any("ID だけ" in x for x in notes)


def test_試しの原本の業務は全文の箱で_1_業務_1_枚に入る():
    root = Path("/home/toyoki05/growthnow-trial-app")
    if not (root / "docs/01-requirements/02-business/business-requirements.yaml").exists():
        pytest.skip("試しのリポジトリが無い")
    b = yaml.safe_load((root / "docs/01-requirements/02-business/business-requirements.yaml").read_text(encoding="utf-8"))
    st = yaml.safe_load((root / "docs/01-requirements/02-business/stakeholders.yaml").read_text(encoding="utf-8"))
    sec = next(x for x in yaml.safe_load(rs.MAPPING.read_text(encoding="utf-8"))["slides"] if x.get("type") == "flow")
    lr = [(l["name"], l["match"], l.get("actor"), l.get("type")) for l in sec.get("lanes", [])]
    for bp in b["processes"]:
        lanes, nodes, edges, _ = rs.parse_flow(bp, {x["id"]: x for x in st["items"]}, {}, lr)
        assert all(n["box"] == n["text"] for n in nodes if n["kind"] not in ("start", "end"))
        assert len(rs.flow_pages(lanes, nodes, edges, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, rs.BODY_BOTTOM - rs.BODY_TOP)) == 1, bp["id"]


def test_業務の全体の流れは全ての業務を帯で並べ_行は担当_セルは手順の数():
    lane = {"社外": {"key": "SH-08", "role": "医療機関", "type": "社外の人", "rid": "SH-08"},
            "社内": {"key": "SH-02", "role": "営業事務", "type": "社内の人", "rid": "SH-02"},
            "SYS": {"key": "SYS", "role": "システム", "type": "新しいシステム"}}
    procs = [{"id": f"BP-0{i}", "name": "業務", "next": [], "steps": 2,
              "lanes": {"SYS": lane["SYS"], "SH-02": lane["社内"], "SH-08": lane["社外"]},
              "cells": {"SYS": [(1, "システムが当てる")], "SH-02": [(2, "受ける")], "SH-08": [(3, "出す")]}} for i in range(1, 10)]
    its, h, given, lv = rs.layout_overview(procs, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, rs.BODY_BOTTOM - rs.BODY_TOP)
    bands = [it for it in its if it.get("role", "").startswith("業務:")]
    assert len(bands) == 9 and bands[0]["shape"] == "pentagon" and bands[1]["shape"] == "chevron"
    assert not given and h <= rs.BODY_BOTTOM - rs.BODY_TOP
    assert h > (rs.BODY_BOTTOM - rs.BODY_TOP) * 0.95  # 高さを使い切る（下に余白を残さない）
    heads = [it["text"] for it in its if it["type"] == "text" and it.get("bold")]
    assert heads == ["医療機関", "営業事務", "システム"]  # 社外 → 社内 → システム
    cells = [it["text"] for it in its if it.get("role", "").startswith("担当の手順:")]
    assert all(c[0] == "1 手順" for c in cells)
    assert all(it.get("pt", 10) >= 10 for it in its if "pt" in it)


@pytest.mark.skipif(not __import__("office_export").available("PowerPoint")[0], reason="Windows の PowerPoint が無い")
def test_PowerPoint_で測ると様式の表は下の帯に重ならず文字もあふれない(tmp_path):
    p = rs.build_template(tmp_path / "t.pptx")
    assert rs.office_layout_issues(p) == []


def test_大日程は_WBS_の一番上の階層から作り_TBD_の端と関門を拾う():
    plan = {"schedule": [
        {"wbs": "1", "task": "提案と契約", "start": "2027-01-10", "end": "TBD"},
        {"wbs": "1.1", "task": "提案", "start": "2027-01-10", "end": "2027-02-14"},
        {"wbs": "2", "task": "要件定義", "start": "TBD", "end": "TBD"},
        {"wbs": "2.8", "task": "関門 1: 要件の承認（タグ req/v1。workflow が打つ）", "start": "TBD", "end": "TBD"},
        {"wbs": "3", "task": "切り替え", "start": "TBD", "end": "2028-03（日は TBD）"}]}
    m = rs.schedule_model(plan, today=__import__("datetime").date(2026, 12, 19))
    assert m["from_wbs"] and [p["id"] for p in m["phases"]] == ["WBS 1", "WBS 2", "WBS 3"]
    p1, p2, p3 = m["phases"]
    assert (p1["s"], p1["e"], p1["s_tbd"], p1["e_tbd"]) == (rs._ym("2027-01"), rs._ym("2027-02"), False, True)
    assert p2["s"] is None and p2["e"] is None and p2["gate"] == "req/v1 要件の承認"
    assert p3["s_tbd"] and p3["e"] == rs._ym("2028-03")
    assert m["to"] - m["from"] + 1 == 15
    assert any("WBS の一番上" in x for x in rs.schedule_notes(m))


def test_大日程の見本は表の格子に矢羽根を重ね_未決と仮の札と里程標を出す(tmp_path):
    sm = rs.schedule_model(yaml.safe_load(rs.SAMPLE_SCHEDULE.read_text(encoding="utf-8")), today=__import__("datetime").date(2026, 12, 19))
    prs = Presentation(str(rs.TEMPLATE))
    d = rs.Deck(prs, "DOC-T", "試し")
    s = d.add("図・表", "大日程")
    gs = rs.draw_schedule(s, sm, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, rs.BODY_BOTTOM - rs.BODY_TOP)
    t = gs.table
    assert len(t.columns) == 15 + 2 and t.cell(1, 1).text == "10月" and t.cell(0, 1).text == "2026 年"
    assert gs.top + sum(r.height for r in t.rows) <= rs.TABLE_ROOM
    names = [sh.name for sh in s.shapes]
    arrows = [sh for sh in s.shapes if sh.name.startswith("矢羽根:")]
    assert len(arrows) == 6 and arrows[0].auto_shape_type == rs.MSO_SHAPE.PENTAGON and arrows[1].auto_shape_type == rs.MSO_SHAPE.CHEVRON
    assert names.count("印:終了 未決") == 1 and names.count("印:開始 未決") == 1 and names.count("印:仮") == 5
    assert sum(n.startswith("里程標:") for n in names) == 4 and "今月の線" in names
