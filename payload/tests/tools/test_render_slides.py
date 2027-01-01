import pathlib
import re
from pathlib import Path

import pytest
import yaml
from lxml import etree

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


MAPS = {k: rs.SLIDES_DIR / f"{k}.yaml" for k in ("r01", "r02", "p01", "d01")}


def _mapping(tmp_path, drop_guide=False) -> Path:
    """R01 の対応表を、他の文書の対応表の無いフォルダに写す（文書をまたぐ網羅を切り離して見る）。"""
    m = yaml.safe_load(MAPS["r01"].read_text(encoding="utf-8"))
    if drop_guide:
        m["slides"] = [s for s in m["slides"] if s["type"] != "guide_map"]
    p = tmp_path / "solo" / "r01.yaml"
    p.parent.mkdir(exist_ok=True)
    p.write_text(yaml.safe_dump(m, allow_unicode=True), encoding="utf-8")
    return p


def test_様式にレイアウトがそろい崩れが無い(tmp_path):
    p = rs.build_template(tmp_path / "t.pptx")
    prs = Presentation(str(p))
    assert {lay.name for lay in prs.slide_layouts} == EXPECTED_LAYOUTS
    assert prs.slide_width == rs.W and prs.slide_height == rs.H  # 16:9
    assert len(prs.slides) >= 10  # 型の見本（体制図・全体図・表・マトリクス・比較・フロー・金額）
    assert rs.check_pptx(p, toc=False) == []   # 型の見本は目次と本編を持たない（目次と見出しの突き合わせは作った文書で見る）
    assert _thin_band(p) == []                  # 見本の図も下の帯との間を 0.1in 以上空ける
    assert any(x["kind"] == "見出しが目次に無い" for x in rs.check_pptx(p))


def _deck_text(path):
    prs = Presentation(str(path))
    titles = [s.shapes.title.text for s in prs.slides if s.shapes.title is not None]
    names = {sh.name for s in prs.slides for sh in s.shapes}
    # 文の中の改行（\v。「。」の後などで固定する。131）は除いてつなぐ
    texts = " ".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame).replace("\v", "")
    cells = " ".join(c.text for s in prs.slides for sh in s.shapes if sh.has_table for r in sh.table.rows for c in r.cells).replace("\v", "")
    return titles, names, texts, cells


TEXT_FRAMES = ("詳細と注記", "フッタ", "ページ", "見出し", "この文書について", "箇条書き", "冒頭の文", "目次の項目", "目次の頁")
BAND_SLACK = rs.Inches(0.1)


def _thin_band(path, slack=BAND_SLACK):
    """図・表の下端と下の帯（詳細と注記）の上端の間が slack より狭い図形（本物の PowerPoint は字が 1 割ほど広く、ここが伸びる）。
    表は字の見積もりの高さと行の高さの大きい方、ほかは図形の枠で測る。文の枠（本文・目次など、字が枠より短いもの）は見ない。"""
    out = []
    for n, s in enumerate(Presentation(str(path)).slides, 1):
        note = next((x.top for x in s.shapes if x.name == "詳細と注記"), rs.NOTE_TOP)
        for x in s.shapes:
            if x.width is None or x.name in TEXT_FRAMES or x.is_placeholder or x.top >= note:
                continue
            bot = x.top + x.height
            if x.has_table:
                cw = [c.width for c in x.table.columns]
                bot = x.top
                for r in x.table.rows:
                    ws = [sum(cw[j:j + c.span_width]) if c.is_merge_origin else cw[j] for j, c in enumerate(r.cells)]
                    bot += max(rs.row_height([c.text for c in r.cells], ws, rs.SIZES["table"]), r.height)
            if note - bot < slack:
                out.append((n, x.name, round((note - bot) / 914400, 3)))
    return out


def test_見本を作れて記載事項の必須の一覧を受け持つ(tmp_path, case):
    tpl = rs.build_template(tmp_path / "t.pptx")
    outs = {k: rs.render(case, tmp_path / "out", MAPS[k], tpl) for k in ("r01", "r02", "p01")}
    for r_ in outs.values():
        assert rs.check_pptx(Path(r_["path"])) == []
        assert _thin_band(r_["path"]) == []   # 図・表は下の帯との間を 0.1in 以上空ける（LibreOffice の測り）
    t1, n1, x1, c1 = _deck_text(outs["r01"]["path"])
    assert any(t.startswith("体制") for t in t1) and any(t.startswith("受注:") for t in t1)
    t2, n2, x2, c2 = _deck_text(outs["r02"]["path"])
    t3, n3, x3, c3 = _deck_text(outs["p01"]["path"])
    # 体制図の下の会議体は名前・目的・頻度の要約だけで、詳細は会議体一覧の Excel。関係者の一覧の付録は出さない（オーナー指摘 101）
    assert "会議体の詳細の置き場所" in n1 and "会議体の詳細の置き場所" in n3
    assert not any(t.startswith("ステークホルダーの一覧") for t in t1)
    # 図の要素は原本の ID を名前に持つ
    assert {"手順:BP-01-S1", "開始:BP-01-START", "終了:BP-01-END"} <= n1 and {"AR:AR-01", "AR:AR-02"} <= n2
    # 非機能要件は扉の 1 枚だけ（全件は DOC-R11-IPA）。グレードの全メトリクスの付録は出さない
    assert sum("DOC-R11-IPA" in t for t in t2) == 1 and not any("非機能要求グレード 全メトリクス" in t for t in t2)
    cov = rs.coverage(MAPS["r02"], outs["r02"]["covers"])
    assert cov["ipa-nfr-grade-2018.yaml"]["owner"] == "DOC-R11-IPA" and cov["ipa-nfr-grade-2018.yaml"]["missing"] == []
    assert "金額未定" in c3 or "まだ決まっていない" in " ".join(t3)   # 客先向けの見積は人日と単価を出さない（決定 96）
    x1, c1 = x1 + x2 + x3, c1 + c2 + c3
    texts, cells, titles, names = x1, c1, t1 + t2 + t3, n1
    assert "詳細:" in texts
    # 原本に flow が無いので開始・終了は不明と書き、分岐は推して作らない
    flat = re.sub(r"[\n\v]", "", texts)   # 括弧のある箱の文字は、禁則のため見積もりの折り目で改行を固定している
    assert "開始（きっかけ不明）" in flat and "終了（結果不明）" in flat
    assert not any(n.startswith("分岐:") for n in names)
    # 原本に costs が無いことを示す
    assert any("クラウド利用料などの費用が原本に無い" in t for t in titles)
    # 切った文字（…）はどこにも無い
    assert "…" not in texts and "…" not in cells


def test_網羅の検査が抜けを拾う(tmp_path):
    cov = rs.coverage(_mapping(tmp_path, drop_guide=True))
    g = cov["ipa-requirements-guide-2.yaml"]
    assert g["required"] and len(g["missing"]) > 0 and g["shared_with"] == []


def test_要件定義ガイドは_R01_R02_P01_を合わせて残り_0_で_1_つだけでは残る(tmp_path):
    for k in ("r01", "r02", "p01"):
        g = rs.coverage(MAPS[k])["ipa-requirements-guide-2.yaml"]
        assert g["missing"] == [] and g["total"] == 330 and len(g["shared_with"]) == 2, k
    solo = yaml.safe_load(MAPS["r02"].read_text(encoding="utf-8"))
    p = tmp_path / "solo2" / "r02.yaml"
    p.parent.mkdir()
    p.write_text(yaml.safe_dump(solo, allow_unicode=True), encoding="utf-8")
    assert len(rs.coverage(p)["ipa-requirements-guide-2.yaml"]["missing"]) > 0   # R02 だけでは足りない


def test_PJ_計画書は_DS120_の見出しを網羅し_対象外は理由つきの_3_件だけ():
    cov = rs.coverage(MAPS["p01"])["ds120-project-plan.yaml"]
    assert cov["total"] == 45 and cov["missing"] == [] and cov["excluded"] == 3 and cov["exclusions_without_reason"] == []
    cl = yaml.safe_load((rs.CHECKLISTS / "ds120-project-plan.yaml").read_text(encoding="utf-8"))
    assert cl["meta"]["counts"] == {"chapters": 9, "sections": 27, "subsections": 9, "items": 45, "skipped_heading8": 11}
    assert "PDL1.0" in cl["meta"]["terms"] and "加工" in cl["meta"]["terms"]


def test_対応表は文書ごとに_1_つで_廃止の_R03_は無い():
    ms = rs.mappings()
    assert set(ms) == {"DOC-R01", "DOC-R02", "DOC-P01", "DOC-D01", "DOC-T01", "DOC-P03", "DOC-I01", "DOC-I02", "DOC-D04",   # I01・I02 はインフラ・D04 は移行設計（2026-12-20）
                       "DOC-P90",   # 社内用の見積内訳（2026-12-20 決定 96）
                       "DOC-X04",   # 成果物定義書（目録から作る）
                       "DOC-O01", "DOC-O03"}   # 運用・保守設計書と操作マニュアル
    assert not (rs.SLIDES_DIR / "slides.yaml").exists()


def test_理由の無い対象外を拾う(tmp_path):
    m = yaml.safe_load(_mapping(tmp_path).read_text(encoding="utf-8"))
    m["checklists"][0]["excluded"] = [{"id": "GUIDE:DD.9.*"}]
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
    assert len(back) == 1 and back[0]["label"] == "いいえ"   # 戻る線の札は原本の when だけ（「差し戻し」を自動で足さない）
    assert not any("差し戻し" in (e.get("label") or "") for e in edges)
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
    # 箱の文は文節で折った所に改行（\v）が入る。改行を除いて全文を探す
    texts = " ".join(str(it.get("text", "")) for p in rs.flow_pages(lanes, nodes, edges, 0, 0, rs.Inches(12.3), rs.Inches(5.3)) for it in p[0]).replace("\v", "")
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
    # 月額 × 12 と年額の行の和（TBD の行は除く）。行の金額は千円で切り上げる（1,875 → 2,000、2,850 → 3,000。backlog 338）
    assert run_y == (18000 + 27000 + 2000 + 18000 + 9000 + 3000 + 50000) * 12 + 360000
    cols, trows, _, _, series = rs.tco_rows(sc["costs"], sc["assumptions"])
    assert cols[1] == "1 年目" and cols[-1] == "5 年の合計"
    assert rs.TCO_UNIT == "（単位：千円・税抜）" and rs.COST_COLS[5:7] == ["月額（千円）", "年額（千円）"]   # 総額は右上に単位を 1 回
    assert trows[-1][0] == "合計" and trows[-1][-1] == "40,620"                                          # 升は千円の数だけ
    assert 1200000 + 30000000 + run_y * 5 == 40_620_000                                                  # 円の計算は変えない


def test_Office_が無ければ使えないと返す(monkeypatch):
    import office_export
    monkeypatch.setattr(office_export.shutil, "which", lambda name: None)
    ok, why = office_export.available()
    assert not ok and "使えない" in why
    assert "error" in office_export.export(Path("x.pptx"), Path("."))


def test_出力先は工程の置き場(tmp_path):
    doc = {"id": "DOC-R03", "file_name": "業務の定義"}
    assert rs.deliverable_dir(tmp_path, doc) == tmp_path / "deliverables" / rs.DP.doc_dir(doc)
    assert rs.deliverable_dir(tmp_path, {"id": "DOC-P01-DS", "supplement": True, "file_name": "PJ計画書"}) == \
        tmp_path / "deliverables" / rs.DP.SUPPLEMENT / "DOC-P01-DS_PJ計画書"
    with pytest.raises(ValueError):
        rs.deliverable_dir(tmp_path, {"id": "DOC-Z01"})


def test_要件定義ガイドの記載項目は全て置き場所がある():
    cov = rs.coverage(MAPS["r01"])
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
    assert s1["lane"]["guess"] and s1["lane"]["rid"] == "SH-02" and any("推定" in x for x in notes)   # 推定は ID にくっつけない（見出しの札）


def test_業務フローは区分の帯を持ち_見本は_1_枚に収まる():
    import yaml
    sf = yaml.safe_load(rs.SAMPLE_FLOW.read_text(encoding="utf-8"))
    bp = next(p for p in sf["processes"] if p["id"] == "BP-S1")
    lanes, nodes, edges, _ = rs.parse_flow(bp, {x["id"]: x for x in sf["stakeholders"]}, {})
    assert [n["phase"] for n in nodes if n["id"].endswith(("S1", "S3", "S5", "S7"))] == ["受注受付", "確認と承認", "受注確定", "出荷指示"]
    pages = rs.flow_pages(lanes, nodes, edges, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, rs.BODY_BOTTOM - rs.BODY_TOP)
    assert len(pages) == 1
    roles = {it.get("role") for it in pages[0][0] if it["type"] == "node"}
    assert {"区分:受注受付", "区分:出荷指示"} <= roles
    # 長い文で label が無くても、箱には全文（1 枚に入らないときだけ ID。draw_flow が決める）
    bp2 = {"id": "BP-L", "name": "長い", "flow": {"trigger": "t", "outcomes": ["o"], "steps": [{"id": "S1", "actor": "システム", "step": "あ" * 30}]}}
    _, n2, _, notes = rs.parse_flow(bp2, {}, {})
    s1 = next(n for n in n2 if n["id"] == "BP-L-S1")
    assert s1["box"] == "あ" * 30 and s1["box_short"] == "S1" and not any("ID だけ" in x for x in notes)


@pytest.mark.needs_trial
def test_試しの原本の業務は_label_か全文の箱で_2_枚までに入る():
    root = Path.home() / "growthnow-trial-app"
    if not (root / "docs/01-requirements/02-business/business-requirements.yaml").exists():
        pytest.skip("試しのリポジトリが無い")
    b = yaml.safe_load((root / "docs/01-requirements/02-business/business-requirements.yaml").read_text(encoding="utf-8"))
    st = yaml.safe_load((root / "docs/01-requirements/02-business/stakeholders.yaml").read_text(encoding="utf-8"))
    sec = next(x for x in yaml.safe_load(MAPS["r01"].read_text(encoding="utf-8"))["slides"] if x.get("type") == "flow")
    lr = [(l["name"], l["match"], l.get("actor"), l.get("type")) for l in sec.get("lanes", [])]
    for bp in b["processes"]:
        lanes, nodes, edges, _ = rs.parse_flow(bp, {x["id"]: x for x in st["items"]}, {}, lr)
        assert all(n["box"] == ((n.get("src") or {}).get("label") or n["text"]) for n in nodes if n["kind"] not in ("start", "end"))   # label があれば label、無ければ全文
        # 1 業務 1 枚が原則。label と分岐の入った新しい flow（2026-12-19）の BP-01（手順 11・分岐 3）は 2 枚（README の未確認）
        assert len(rs.flow_pages(lanes, nodes, edges, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, rs.BODY_BOTTOM - rs.BODY_TOP)) <= 2, bp["id"]


def test_業務の全体の流れは全ての業務を帯で並べ_行は担当_セルは手順の名前で_ID_は従():
    lane = {"社外": {"key": "SH-08#推定", "role": "医療機関", "type": "社外の人", "rid": "SH-08", "guess": True},
            "社内": {"key": "SH-02", "role": "営業事務", "type": "社内の人", "rid": "SH-02"},
            "SYS": {"key": "SYS", "role": "システム", "type": "新しいシステム"}}
    procs = [{"id": f"BP-0{i}", "name": "業務", "next": [], "steps": 2,
              "lanes": {"SYS": lane["SYS"], "SH-02": lane["社内"], "SH-08#推定": lane["社外"]},
              "cells": {"SYS": [(1, "単価を当てる")], "SH-02": [(2, "受ける")], "SH-08#推定": [(3, "出す"), (4, "直す")]}} for i in range(1, 10)]
    procs[0]["name"] = "受注"
    its, h, given, fits = rs.layout_overview(procs, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, rs.BODY_BOTTOM - rs.BODY_TOP)
    bands = [it for it in its if it.get("role", "").startswith("業務:")]
    assert len(bands) == 9 and bands[0]["shape"] == "pentagon" and bands[1]["shape"] == "chevron"
    assert not given and fits and h <= rs.BODY_BOTTOM - rs.BODY_TOP
    # 帯は名前が主（太字）、ID は灰色の 2 行目
    assert bands[0]["text"][0] == {"t": "受注", "bold": True} and bands[0]["text"][1]["t"] == "BP-01" and bands[0]["text"][1]["muted"]
    assert h > (rs.BODY_BOTTOM - rs.BODY_TOP) * 0.95  # 高さを使い切る（下に余白を残さない）
    heads = [it["text"] for it in its if it["type"] == "text" and it.get("bold")]
    assert heads == ["医療機関", "営業事務", "システム"]  # 社外 → 社内 → システム
    cells = [it["text"] for it in its if it.get("role", "").startswith("担当の手順:")]
    assert ["③ 出す", "④ 直す"] in cells and ["① 単価を当てる"] in cells   # 「N 手順（番号）」ではなく手順の名前
    assert not any("手順" in t for c in cells for t in c)
    # 推定は呼び名の後ろの小さな札。人（SH）のレーンに ID の 2 行目を出さない（オーナー方針 2026-12-19）
    assert sum(it["type"] == "tag" and it["text"] == "推定" for it in its) == 1
    assert not any(it["type"] == "text" and "SH-" in str(it["text"]) for it in its)
    assert all(it.get("pt", 10) >= 10 for it in its if "pt" in it)


@pytest.mark.needs_office
@pytest.mark.skipif(not __import__("office_export").available("PowerPoint")[0], reason="Windows の PowerPoint が無い（本物の Office が要るものは手元だけ。CI では飛ぶ）")
def test_PowerPoint_で測ると様式の表は下の帯に重ならず文字もあふれない(tmp_path):
    p = rs.build_template(tmp_path / "t.pptx")
    assert rs.office_layout_issues(p) == []


def test_大日程は_WBS_の一番上の階層から作り_TBD_の端とフェーズゲートを拾う():
    plan = {"schedule": [
        {"wbs": "1", "task": "提案と契約", "start": "2027-01-10", "end": "TBD"},
        {"wbs": "1.1", "task": "提案", "start": "2027-01-10", "end": "2027-02-14"},
        {"wbs": "2", "task": "要件定義", "start": "TBD", "end": "TBD"},
        {"wbs": "2.8", "task": "フェーズゲート 1: 要件の承認（タグ req/v1。workflow が打つ）", "start": "TBD", "end": "TBD"},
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
    # 見本はフェーズの原本の単位（基本設計・詳細設計、内部結合・外部結合・総合・受入）で切る（CI の W12 の後に見本を切り直した）
    assert [p["name"] for p in sm["phases"]][2:4] == ["基本設計", "詳細設計"], [p["name"] for p in sm["phases"]]
    assert len(arrows) == 10 and arrows[0].auto_shape_type == rs.MSO_SHAPE.PENTAGON and arrows[1].auto_shape_type == rs.MSO_SHAPE.CHEVRON
    assert names.count("印:終了 未決") == 1 and names.count("印:開始 未決") == 1 and names.count("印:仮") == 9
    assert sum(n.startswith("里程標:") for n in names) == 4 and "今月の線" in names


def test_大日程の月が未決のフェーズは前後の分かっている月の間に並びの順で等分して置く():
    plan = {"schedule": [
        {"wbs": "1", "task": "提案", "start": "2027-01", "end": "2027-02"},
        {"wbs": "2", "task": "要件", "start": "TBD", "end": "TBD"},
        {"wbs": "3", "task": "設計", "start": "TBD", "end": "TBD"},
        {"wbs": "4", "task": "稼働", "start": "2027-09", "end": "2027-12"}]}
    m = rs.schedule_model(plan, today=__import__("datetime").date(2026, 12, 19))
    sp = rs.phase_spans(m)
    a0 = rs._ym("2027-01")
    assert sp[0] == (a0, a0 + 2) and sp[3] == (a0 + 8, a0 + 12)
    assert sp[1] == (a0 + 2, a0 + 5) and sp[2] == (a0 + 5, a0 + 8)   # 2027-03〜09 の 6 か月を 2 つで等分
    prs = Presentation(str(rs.TEMPLATE))
    s = rs.Deck(prs, "DOC-T", "試し").add("図・表", "大日程")
    gs = rs.draw_schedule(s, m, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, rs.BODY_BOTTOM - rs.BODY_TOP)
    ar = {sh.name.split(":")[1]: sh for sh in s.shapes if sh.name.startswith("矢羽根:")}
    assert ar["WBS 2"].left < ar["WBS 3"].left < ar["WBS 4"].left   # 1 月の列に集まらない
    tags = [sh for sh in s.shapes if sh.name == "印:期間 未決"]
    assert len(tags) == 2 and all(t.left > ar["WBS 1"].left + ar["WBS 1"].width for t in tags)
    assert any("期間を表さない" in x for x in rs.schedule_notes(m))
    assert gs.top + sum(r.height for r in gs.table.rows) <= rs.TABLE_ROOM


def test_原本が無い枚は空の表を出さず_原本がまだ無いと書く(tmp_path, case):
    tpl = rs.build_template(tmp_path / "t.pptx")
    res = rs.render(case, tmp_path / "out", MAPS["d01"], tpl)
    titles, _, texts, _ = _deck_text(res["path"])
    tables = sum(1 for s in yaml.safe_load(MAPS["d01"].read_text(encoding="utf-8"))["slides"] if s.get("type") == "table")
    assert tables >= 6   # 方式設計書: 構成要素・横断的な決め事・諸元・技術スタック・ADR・異常とデータの保護（設計の原本が無いので全部）
    assert sum(t.endswith("原本がまだ無い") for t in titles) >= tables and ".yaml" not in texts and "元になる記録がまだ無い" in texts
    # 要件の architecture.yaml（別の工程の同じ名前）を設計の原本として拾わない
    assert not any(t.startswith("方式の決定（ADR）") for t in titles)
    assert rs.check_pptx(Path(res["path"])) == []


def test_作った元の指紋を残し_原本や生成器が変わると古いと言う(tmp_path, case):
    out = tmp_path / "o" / "DOC-P01_PJ計画書.pptx"
    r_ = rs.build(case, out, MAPS["p01"], office_fit="off")
    assert r_["missing"] == 0 and r_["issues"] == []
    st = rs.read_stamp(out)
    assert "docs/01-requirements/04-plan/plan.yaml" in st["sources"] and st["generator"]
    assert rs.stale_reasons(case, out, MAPS["p01"]) == []
    p = case / "docs/01-requirements/04-plan/plan.yaml"
    p.write_text(p.read_text(encoding="utf-8") + "\n# 変えた\n", encoding="utf-8")
    assert any("原本が変わった" in x for x in rs.stale_reasons(case, out, MAPS["p01"]))
    m2 = tmp_path / "m2" / "p01.yaml"
    m2.parent.mkdir()
    m2.write_text(MAPS["p01"].read_text(encoding="utf-8") + "\n# 変えた\n", encoding="utf-8")
    assert any("生成器" in x for x in rs.stale_reasons(case, out, m2))


def test_全体の流れは入らなければ字を_10pt_まで下げ_それでも入らなければ業務を分ける():
    lane = {"key": "SH-02", "role": "営業事務", "type": "社内の人", "rid": "SH-02"}
    long = [(i, "医療機関から電話とファクスで受けた注文の内容を確かめて受注として登録する") for i in range(1, 9)]
    procs = [{"id": f"BP-{i:02d}", "name": f"業務 {i}", "next": [], "steps": 8, "lanes": {"SH-02": lane}, "cells": {"SH-02": long}} for i in range(1, 10)]
    pages = rs.overview_pages(procs, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, rs.BODY_BOTTOM - rs.BODY_TOP)
    assert len(pages) >= 2 and [p["id"] for _, g, _, _ in pages for p in g] == [p["id"] for p in procs]   # 並び順のまま分ける
    assert all(pt == 10 for _, _, pt, _ in pages) or len(pages) == 1
    few = procs[:2]
    one = rs.overview_pages(few, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, rs.BODY_BOTTOM - rs.BODY_TOP)
    assert len(one) == 1 and one[0][2] >= 10


def test_label_の無い手順は括弧書きと書き出しの担当を省く_言葉は足さない():
    t = "営業事務が電話・FAX で受けた注文を受注として画面から登録する（メールは TBD・INQ-028）"
    assert rs.short_step(t, "営業事務") == "電話・FAX で受けた注文を受注として画面から登録する"
    assert rs.short_step("システムが単価を当てる", "システム") == "単価を当てる"
    assert rs.short_step("（TBD）", "x") == "（TBD）"   # 全部が括弧なら元のまま


def test_手順の箱の番号は丸数字の印_題は名前が先_詳細は文書の名前が先(tmp_path, case):
    assert rs.box_text({"kind": "step", "num": 3, "text": "受ける", "box": "受ける"}) == "③ 受ける"
    assert rs.circled(21) == "(21)"
    rs.DOC_NAMES.update({"DOC-R01": "業務要件定義書"})
    assert rs.detail_text("DOC-R01 第 3 部（業務要件と業務フロー）・BP-07") == "業務要件定義書 第 3 部（DOC-R01・BP-07）"
    tpl = rs.build_template(tmp_path / "t.pptx")
    res = rs.render(case, tmp_path / "out", MAPS["r01"], tpl)
    titles, names, texts, cells = _deck_text(res["path"])
    assert any(t.startswith("受注:") for t in titles) and not any(t.startswith("BP-01") for t in titles)
    assert "詳細: 業務要件定義書 " in texts and "（DOC-R01" in texts and "詳細: DOC-R01" not in texts
    # 会議体の出席は ID でなく名前。体制図の下の会議体の表は名前・目的・頻度だけになり（オーナー指摘 101）、出る人は「会議体の出席」の枚（役割 × 会議体）で見る
    assert "役割 ＼ 会議体 定例 窓口 ○ 開発側の PM ○" in cells and "SH-02" not in cells and "会議体 目的 頻度 定例 問合せ 週 1 回" in cells


def test_ID_だけの行は灰色の従の行_名前の行が主(tmp_path):
    prs = Presentation(str(rs.TEMPLATE))
    s = rs.Deck(prs, "DOC-T", "試し").add("白紙", "x")
    b = rs.box(s, 0, 0, rs.Inches(2), rs.Inches(1), "経営層・決裁者\nSH-07")
    r0, r1 = (p.runs[0] for p in b.text_frame.paragraphs)
    assert r1.font.color.rgb == rs.MUTED and r0.font.color.rgb != rs.MUTED
    rs.NAMES.clear()
    rs.NAMES.update({"SH-07": ("経営層・決裁者", "docs/x.yaml"), "BP-01": ("受注", "docs/y.yaml")})
    assert rs.named("SH-07") == "経営層・決裁者（SH-07）" and rs.named(["SH-07", "SH-99"]) == "経営層・決裁者、SH-99"
    assert rs.named("RFP-001") == "RFP-001" and rs.named("ふつうの文") == "ふつうの文" and rs.named("SH-07・BP-01") == "経営層・決裁者、受注"


def test_30_字を超える名前も_ID_でなく名前を主に出す(tmp_path):
    """リード指摘 2026-12-20: 名前が 30 字を超える行（非機能要件 NF-42 等）が ID のまま出ていた。図のレーンの札だけは長い名前を借りない。"""
    long = "外部のシステム（倉庫管理のシステム・会計のシステム・医療機関の EDI）とのつなぎ方"
    assert len(long) > rs.LABEL_MAX
    d = tmp_path / "docs/01-requirements/03-system"
    d.mkdir(parents=True)
    (d / "nonfunctional-requirements.yaml").write_text(yaml.safe_dump(
        {"items": [{"id": "NF-42", "requirement": long}, {"id": "AR-09", "name": long}]}, allow_unicode=True), encoding="utf-8")
    rs.index_names(tmp_path)
    assert rs.named("NF-42") == f"{long}（NF-42）"
    assert rs.named(["NF-42", "AR-09"]) == f"{long}、{long}"
    assert rs.human("NF-42 を満たす") == f"{long}を満たす"
    assert rs._rid({"rid": "AR-09", "role": "x"}) == ""   # 図の札には入れない（「…」で切らない）
    rs.NAMES.clear()


def test_文の項目は箇条書き_画面は使う人の表_状態は1枚の遷移図(tmp_path, case):
    """オーナー指摘 2026-12-19: 目的・背景・前提・制約は表にせず文で、ID は後ろに小さく。R02 に画面（想定）。状態の遷移は分岐を入れる。"""
    r = "docs/01-requirements"
    _w(case, f"{r}/04-plan/plan.yaml", dict(yaml.safe_load((case / f"{r}/04-plan/plan.yaml").read_text(encoding="utf-8")),
                                            purpose=[{"rfp": "RFP-001", "text": "受注から請求までをつなぐ", "measure": "TBD", "question": ["Q-01"]}]))
    _w(case, f"{r}/03-system/functional-requirements.yaml", {
        "items": [{"id": "FN-001", "kind": "機能", "name": "受注登録"}, {"id": "FN-002", "kind": "機能", "name": "単価の当てはめ"}],
        "screens": [{"id": "SC-01", "name": "受注登録", "users": ["SH-02"], "type": "登録・更新", "device": ["PC"], "functions": ["FN-001", "FN-002"]},
                    {"id": "SC-02", "name": "在庫照会", "users": ["SH-02", "SH-03"], "type": "照会", "device": ["PC", "スマートフォン"], "functions": ["FN-001"]}]})
    _w(case, f"{r}/02-business/business-requirements.yaml", {"processes": [
        {"id": "BP-01", "name": "受注", "to_be": ["営業事務が受注を登録する"],
         "states": {"of": "受注", "order": ["登録", "確定", "取り消し"],
                    "transitions": [{"from": "登録", "to": "確定", "decision": "与信の限度を超えるか", "when": "超えない", "by": "SH-02"},
                                    {"from": "登録", "to": "取り消し", "decision": "与信の限度を超えるか", "when": "超える"}]}},
        {"id": "BP-02", "name": "請求", "to_be": ["経理が締める"],
         "states": {"of": "請求書", "order": ["作成", "確定", "取消"],
                    "transitions": [{"from": "作成", "to": "確定", "trigger": "締めた"}, {"from": "作成", "to": "取消", "trigger": "誤り"}]}}]})
    tpl = rs.build_template(tmp_path / "t.pptx")
    # R01: 目的は箇条書きの文（表に入らない）、状態は分かれ目つき
    res = rs.render(case, tmp_path / "o1", MAPS["r01"], tpl)
    prs = Presentation(str(res["path"]))
    titles, names, texts, cells = _deck_text(res["path"])
    purpose = next(s for s in prs.slides if s.shapes.title is not None and s.shapes.title.text.startswith("目的:"))
    assert not any(sh.has_table for sh in purpose.shapes)
    runs = [r_ for sh in purpose.shapes if sh.name == "箇条書き" for p in sh.text_frame.paragraphs for r_ in p.runs]
    # 目的は文章（オーナー 2026-12-20: 背景・目的は箇条書きでなく文で）。根拠は文書の名前と節で、後ろに小さく灰色
    assert runs[0].text.startswith("受注から請求までをつなぐ") and runs[-1].text.startswith("（RFP") and runs[-1].font.color.rgb == rs.MUTED
    st = [s for s in prs.slides if s.shapes.title is not None and "の状態:" in s.shapes.title.text]
    # 2026-12-31: 対象ごとに 1 枚の状態遷移図（箱は 1 つずつ・矢印にきっかけと［条件］）。判断のひし形・番号・誰が・件数は図から外し、Excel の「状態」のシートで読む
    assert [s.shapes.title.text for s in st] == ["受注の状態: 登録から確定まで", "請求書の状態: 作成から確定まで"]
    st_text = " ".join(sh.text_frame.text for sh in st[0].shapes if sh.has_text_frame)
    assert "［超えない］" in st_text and "［超える］" in st_text and "SH-02" not in st_text and "◇" not in st_text
    assert not any(sh.name.startswith(("判断", "条件")) for sh in st[0].shapes)
    assert sorted(sh.name for sh in st[1].shapes if sh.name.startswith("状態:")) == ["状態:作成", "状態:取消", "状態:確定"]
    assert "窓口" in cells and "SH-0" not in cells   # 会議体の出席の行は役割の呼び名（人は ID で見せない）
    # R02: 画面（想定）
    res = rs.render(case, tmp_path / "o2", MAPS["r02"], tpl)
    titles, names, texts, cells = _deck_text(res["path"])
    # 画面は「画面と使う人」の表と、機能要件との対応の表（2026-12-26。図と画面の一覧はやめた。中身は test_screen_table.py）
    assert any(t.startswith("画面と使う人: ") for t in titles) and any(t.startswith("機能要件 2 件と画面の対応") for t in titles)
    assert not any("使う人 → 画面" in t or t.startswith("画面の一覧") for t in titles)
    flat_cells = cells.replace("\v", "")
    assert "FN-001、FN-002" in flat_cells and "SC-01" in flat_cells and "SH-0" not in flat_cells


def test_人の_ID_と_YAML_の名前は人が読む面に出さない_出たら崩れの検査が拾う(tmp_path):
    """オーナー指示 2026-12-19: 誰を ID で見せない・YAML を出典として書かない。"""
    import people
    rs.PEOPLE = people.People([{"id": "SH-16", "role": "開発側の PM"}, {"id": "SH-02", "role": "営業事務"}])
    assert rs.named("SH-16") == "開発側の PM" and rs.fmt_cell(["SH-16"]) == "開発側の PM"
    assert rs.human("SH-16 が plan.yaml に書く") == "開発側の PM が PJ 計画 に書く"
    assert rs.human("docs/x/unknown.yaml") == "元の記録"
    prs = Presentation(str(rs.TEMPLATE))
    d = rs.Deck(prs, "DOC-T", "試し")
    s = d.add("白紙", "x", detail="DOC-R01 第 1 部", source="plan.yaml の purpose")
    assert not any(".yaml" in sh.text_frame.text for sh in s.shapes if sh.has_text_frame)   # 出典は帯に出さない
    rs.textbox(s, rs.MARGIN, rs.BODY_TOP, rs.Inches(4), rs.Inches(0.5), "担当: SH-02（stakeholders.yaml）")
    p = tmp_path / "x.pptx"
    prs.save(p)
    kinds = {i["kind"] for i in rs.check_pptx(p)}
    assert {"人の ID（SH-NN）が見える", "YAML の名前が見える"} <= kinds
    rs.humanize_deck(prs)
    prs.save(p)
    assert not {"人の ID（SH-NN）が見える", "YAML の名前が見える"} & {i["kind"] for i in rs.check_pptx(p)}
    rs.PEOPLE = people.People()


def test_スライドの文に_FN_001_などの_ID_が出ない_ID_の列と小さな札は除く(tmp_path, case):
    """オーナー指摘 2026-12-19: 機能要件や業務フローの説明に ID が目立ち視認性が悪い。文は日本語（名前）で、参照の ID は文から消す。"""
    r = "docs/01-requirements"
    _w(case, f"{r}/03-system/functional-requirements.yaml", {"items": [
        {"id": "FN-001", "kind": "機能", "name": "受注登録", "description": "単価の当てはめ（FN-002）を通して登録する。扱いは TBD（INQ-071）", "br": ["BR-001"]},
        {"id": "FN-002", "kind": "機能", "name": "単価の当てはめ", "description": "FN-001 から呼ばれる", "br": ["BR-001"]}]})
    tpl = rs.build_template(tmp_path / "t.pptx")
    res = rs.render(case, tmp_path / "o", MAPS["r02"], tpl)
    assert rs.prose_ids(res["path"]) == []
    titles, names, texts, cells = _deck_text(res["path"])
    assert "単価の当てはめを通して登録する。扱いは TBD" in cells or "単価の当てはめを通して登録する。扱いは TBD" in texts
    assert "FN-001" in cells          # ID の列には残る（従の印）
    assert rs.human("FN-001・FN-002") == "FN-001・FN-002"   # ID だけの升はそのまま


def test_業務フローの枚は_ID_だけの行を出さず_同じ行き先の印は_1_つ_閉じ括弧を行頭に落とさない():
    """親の指摘 2026-12-19（業務フローの枚）: FN の ID の行・システムのレーンの AR の ID・「2 枚目へ」の重複・行頭の「）」。"""
    rs.LABELS.clear()
    rs.NAMES.clear()
    rs.LABELS.update({"FN-003": "Web の注文", "AR-01": "販売管理のアプリ"})
    # 1. 箱の下は機能の短い名前を 1 つ（ID は出さない）。label の無い機能は出さない
    assert rs.fn_line({"fn": ["FN-003", "FN-004"], "means": "screen", "box": "Web で注文を出す"}) == "機能: Web の注文 ほか"
    assert rs.fn_line({"fn": ["FN-009"], "means": "auto", "box": "x"}) == ""
    # 2. システムのレーンの 2 行目は構成要素の短い名前（無ければ出さない）。組織の TBD は「組織は未定」
    assert rs._sub_line({"role": "システム", "type": "新しいシステム", "rid": "AR-01", "org": "自動の処理"}).startswith("販売管理のアプリ")
    assert rs._rid({"role": "システム", "rid": "AR-99"}) == ""
    assert rs._sub_line({"role": "営業事務", "type": "社内の人", "rid": "SH-02", "org": "TBD"}) == "組織は未定"
    # 4. 行頭に閉じ括弧が来ない
    for w in (0.9, 1.0, 1.1, 1.2, 1.4):
        t = rs.kinsoku("開始: 医療機関が注文する（電話・FAX・Web・EDI）", int(rs.Inches(w)), 10)
        assert not any(ln[:1] in rs.CLOSE_P for ln in t.split("\n")[1:]) and not any(ln[-1:] in rs.OPEN_P for ln in t.split("\n")[:-1]), t
    # 3. 試しの原本: 枚をまたぐ印は、同じレーン・同じ行き先なら 1 つ
    root = Path.home() / "growthnow-trial-app"
    if not (root / "docs/01-requirements/02-business/business-requirements.yaml").exists():
        return
    b = yaml.safe_load((root / "docs/01-requirements/02-business/business-requirements.yaml").read_text(encoding="utf-8"))
    st = yaml.safe_load((root / "docs/01-requirements/02-business/stakeholders.yaml").read_text(encoding="utf-8"))
    sec = next(x for x in yaml.safe_load(MAPS["r01"].read_text(encoding="utf-8"))["slides"] if x.get("type") == "flow")
    lr = [(l["name"], l["match"], l.get("actor"), l.get("type")) for l in sec.get("lanes", [])]
    for bp in b["processes"]:
        lanes, nodes, edges, _ = rs.parse_flow(bp, {x["id"]: x for x in st["items"]}, {}, lr)
        for its, _, _ in rs.flow_pages(lanes, nodes, edges, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, rs.BODY_BOTTOM - rs.BODY_TOP):
            offs = [(it["y"], str(it.get("text"))) for it in its if it.get("type") == "node" and it.get("role") == "別の枚" and "へ" in str(it.get("text"))]
            assert len(offs) == len(set(offs)), (bp["id"], offs)
            boxes = [it for it in its if it.get("type") == "node" and it.get("role") in ("手順", "開始", "終了", "分岐")]
            assert not any(isinstance(l_, str) and re.search(r"\bFN-\d", l_) for it in boxes for l_ in (it["text"] if isinstance(it["text"], list) else [it["text"]])
                           ), bp["id"]
    rs.LABELS.clear()


def _blank_slide():
    from pptx import Presentation
    prs = Presentation()
    prs.slide_width, prs.slide_height = rs.W, rs.H
    return prs.slides.add_slide(prs.slide_layouts[6])


def test_線が箱の文字を横切ると致命_端の箱に触れるだけは数えない():
    s = _blank_slide()
    rs.draw_layout(s, [
        {"type": "node", "id": "A", "role": "手順", "x": rs.Inches(1), "y": rs.Inches(2), "w": rs.Inches(1), "h": rs.Inches(0.6), "text": "A", "shape": "rect", "style": "node", "pt": 10},
        {"type": "node", "id": "B", "role": "手順", "x": rs.Inches(2.5), "y": rs.Inches(2), "w": rs.Inches(1), "h": rs.Inches(0.6), "text": "B", "shape": "rect", "style": "node", "pt": 10},
        {"type": "node", "id": "C", "role": "手順", "x": rs.Inches(4), "y": rs.Inches(2), "w": rs.Inches(1), "h": rs.Inches(0.6), "text": "C", "shape": "rect", "style": "node", "pt": 10},
        {"type": "edge", "from": "A", "to": "B", "from_side": "right", "to_side": "left", "name": "線:A→B"},
        {"type": "edge", "from": "A", "to": "C", "from_side": "right", "to_side": "left", "name": "線:A→C"}])
    hits = rs.line_crossings(s)
    assert [(h["shape"], h["text"], h["fatal"]) for h in hits] == [("線:A→C", "手順:B", True)]


def test_入りの印の縦の線が先に上の辺を取り_2_本目の出口は下を回る():
    lane = lambda k: {"key": k, "role": k, "type": "社内の人"}
    nodes = [dict(id="D", kind="decision", col=1, lane=lane("L2")), dict(id="X", kind="step", col=2, lane=lane("L2")),
             dict(id="Y", kind="step", col=4, lane=lane("L2")), dict(id="Z", kind="step", col=3, lane=lane("L2")),
             dict(id="off:in", kind="offpage", col=1, lane=lane("L1"), _in_to="D")]
    edges = [{"from": "D", "to": "X", "label": "はい"}, {"from": "D", "to": "Y", "label": "いいえ"}, {"from": "off:in", "to": "D"}]
    got = {(e["from"], e["to"]): (fs, ts) for e, fs, ts, _ in rs.flow_sides(nodes, edges, ["L1", "L2"])}
    assert got[("off:in", "D")] == ("bottom", "top")     # 上の印から短い縦の線で上の辺に入る
    assert got[("D", "X")] == ("right", "left")
    assert got[("D", "Y")] == ("bottom", "bottom")       # 上は入りの線が使うので下を回る（間の箱もよける）


def test_行頭の中黒も禁則():
    for w in (0.9, 1.0, 1.1, 1.2, 1.4):
        t = rs.kinsoku("開始: 医療機関が注文する（電話・FAX・Web・EDI）", int(rs.Inches(w)), 10)
        assert not any(ln[:1] == "・" for ln in t.split("\n")[1:]), t


@pytest.mark.needs_trial
def test_試しの業務フローは全ての枚で線が箱の文字も条件の札も横切らず_入りの印は行き先の列():
    root = Path.home() / "growthnow-trial-app"
    if not (root / "docs/01-requirements/02-business/business-requirements.yaml").exists():
        pytest.skip("試しのリポジトリが無い")
    b = yaml.safe_load((root / "docs/01-requirements/02-business/business-requirements.yaml").read_text(encoding="utf-8"))
    st = yaml.safe_load((root / "docs/01-requirements/02-business/stakeholders.yaml").read_text(encoding="utf-8"))
    sec = next(x for x in yaml.safe_load(MAPS["r01"].read_text(encoding="utf-8"))["slides"] if x.get("type") == "flow")
    lr = [(l["name"], l["match"], l.get("actor"), l.get("type")) for l in sec.get("lanes", [])]
    for bp in b["processes"]:
        lanes, nodes, edges, _ = rs.parse_flow(bp, {x["id"]: x for x in st["items"]}, {}, lr)
        for its, _, _ in rs.flow_pages(lanes, nodes, edges, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, rs.BODY_BOTTOM - rs.BODY_TOP):
            s = _blank_slide()
            rs.draw_layout(s, its)
            assert rs.line_crossings(s) == [], (bp["id"], rs.line_crossings(s))
            byid = {it["id"]: it for it in its if it.get("type") == "node" and it.get("id")}
            for i_, it in byid.items():
                if it.get("role") == "別の枚" and "<" in i_:
                    tgt = byid.get(i_.split("<", 1)[1])
                    assert tgt is None or it["x"] == tgt["x"] or it["x"] + it["w"] <= tgt["x"] + rs.Inches(0.3), (bp["id"], i_)   # 行き先の列（上下）か、すぐ左


def test_戻る線に原本に無い差し戻しの札を付けず_部署のある人は社内と推す():
    shs = {"SH-19": {"id": "SH-19", "role": "経理の課長（与信の承認）", "dept": "経理"},
           "SH-08": {"id": "SH-08", "role": "医療機関の担当者", "dept": "医療機関（病院）"}}
    rules = [("医療機関", ["医療機関の担当者", "医療機関"], "SH-08", "社外の人")]
    assert rs.side_guess(shs["SH-19"], rules) == "社内の人"
    assert rs.side_guess(shs["SH-08"], rules) == "社外の人"
    assert rs.side_guess({"role": "だれか"}, rules) is None
    bp = {"id": "BP-09", "name": "見本", "flow": {"steps": [
        {"id": "BP-09-S01", "kind": "start", "actor": "SH-19", "step": "始まる"},
        {"id": "BP-09-S02", "kind": "decision", "actor": "SH-19", "step": "通るか", "branch": [{"when": "通る", "to": "S04"}, {"when": "通らない", "to": "S03"}]},
        {"id": "BP-09-S03", "kind": "task", "actor": "SH-19", "step": "直す", "next": "S02"},
        {"id": "BP-09-S04", "kind": "end", "outcome": "OC-1"}]}, "outcomes": [{"id": "OC-1", "result": "終わる"}]}
    lanes, nodes, edges, notes = rs.parse_flow(bp, shs, {}, rules)
    assert not any("差し戻し" in (e.get("label") or "") for e in edges)
    assert any(e.get("back") and not e.get("label") for e in edges)          # 戻る線はあるが札は無い（原本に when が無い）
    assert {l["type"] for l in lanes} == {"社内の人"}


def test_レーンの見出しも禁則():
    t = rs.role_text({"role": "経理の課長（与信の承認）"})
    assert not any(ln[-1:] in rs.OPEN_P for ln in t.split("\n")[:-1]) and not any(ln[:1] in rs.CLOSE_P for ln in t.split("\n")[1:]), t


def test_線どうしの交わりは警告_同じ出口と同じ入口は数えない():
    s = _blank_slide()
    n = lambda i, x, y: {"type": "node", "id": i, "role": "手順", "x": rs.Inches(x), "y": rs.Inches(y), "w": rs.Inches(0.8), "h": rs.Inches(0.4),
                         "text": i, "shape": "rect", "style": "node", "pt": 10}
    rs.draw_layout(s, [n("A", 1, 2), n("B", 4, 2), n("C", 2.5, 1), n("D", 2.5, 3),
                       {"type": "edge", "from": "A", "to": "B", "from_side": "right", "to_side": "left", "name": "線:A→B"},
                       {"type": "edge", "from": "C", "to": "D", "from_side": "bottom", "to_side": "top", "name": "線:C→D"},
                       {"type": "edge", "from": "A", "to": "D", "from_side": "bottom", "to_side": "left", "name": "線:A→D"}])
    w = rs.line_cross_warnings(s)
    assert [(x["shape"], x["text"]) for x in w] == [("線:A→B", "線:C→D")]
    assert rs.line_crossings(s) == []   # 箱は横切らない（警告だけ）


def test_入りの印は上下に空きが無ければ行き先の箱の上に重ねる():
    lane = {"key": "L", "role": "L", "type": "社内の人"}
    nodes = [dict(id="X", kind="step", col=0, lane=lane, tbd=False, text="x", box="x", box_short="x", means=None, fn=[], num=1),
             dict(id="off", kind="offpage", col=0, lane=lane, tbd=False, text="1 枚目から", _in_to="X", _above="X", num=0)]
    sides = rs.flow_sides(nodes, [{"from": "off", "to": "X"}], ["L"])
    assert [(fs, ts) for _, fs, ts, _ in sides] == [("bottom", "top")]
    its, _ = rs.layout_flow([lane], nodes, [{"from": "off", "to": "X"}], rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN)
    a, b = (next(i for i in its if i.get("id") == k and i["type"] == "node") for k in ("off", "X"))
    assert a["x"] == b["x"] and a["y"] + a["h"] < b["y"]   # 同じ列で箱の上


def test_大日程は里程標の名前を_2_段まで_フェーズは名前だけ():
    ms = [{"name": f"里程標の名前 {i}", "date": f"2027-0{1 + i % 3}-1{i}"} for i in range(9)]
    model = rs.schedule_model({"master_schedule": {"phases": [{"id": "PH-01", "name": "提案と契約", "start": "2027-01", "end": "2027-03"}]}, "milestones": ms})
    placed, _, over = rs.mil_lanes(model["milestones"], rs.Inches(0.5), model["from"], rs.Inches(8), 10)
    assert len({y for _, _, y, _, _ in placed}) <= 2 and len(placed) + len(over) == 9 and over
    s = _blank_slide()
    rs.draw_schedule(s, model, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, rs.BODY_BOTTOM - rs.BODY_TOP)
    cells = [c.text for sh in s.shapes if sh.has_table for r in sh.table.rows for c in r.cells]
    assert "提案と契約" in cells and not any("PH-01" in c for c in cells)
    names = {sh.name for sh in s.shapes}
    assert "表:里程標の一覧" in names or model.get("_ms_over")   # 入らない分は表の下の一覧か、次の枚の一覧


def test_総額の棒の札は文字の幅で測り_枠からあふれない():
    its = rs.layout_stack([("初期費用", [3750000, 0, 0, 0, 0]), ("開発費", [0] * 5), ("ランニング", [39060000] * 5)],
                          rs.MARGIN, rs.Inches(3.5), rs.W - 2 * rs.MARGIN, rs.Inches(3.4))
    labs = [i for i in its if i["type"] == "text" and "ランニング" in str(i["text"]) and i["text"] != "ランニング"]
    assert len(labs) == 5
    for i in labs:
        assert all(rs.label_w(ln, 10) <= i["w"] for ln in str(i["text"]).split("\n"))
        assert i["x"] + i["w"] <= rs.W - rs.MARGIN


def test_システムのレーンは_2_行目を出さない():
    assert rs._sub_line({"type": "新しいシステム", "role": "新しい販売管理のシステム", "org": "全体"}) == ""
    assert rs._sub_line({"type": "外部のシステム", "role": "会計", "org": "連携"}) == ""


def test_作った文に原本の項目名が見えたら崩れ_表の升は警告(tmp_path):
    from pptx import Presentation
    prs = Presentation()
    prs.slide_width, prs.slide_height = rs.W, rs.H
    s = prs.slides.add_slide(prs.slide_layouts[6])
    rs.textbox(s, rs.MARGIN, rs.BODY_TOP, rs.Inches(6), rs.Inches(0.5), "原本に side が無く、部署から推した", pt=12)
    rs.table(s, rs.MARGIN, rs.Inches(3), rs.Inches(8), ["問い"], [["volume の when が TBD"]])
    f = tmp_path / "k.pptx"
    prs.save(f)
    bad = [x for x in rs.check_pptx(f) if x["kind"] == "原本の項目名が見える"]
    assert [x["text"] for x in bad] == ["side"]
    assert any(w["kind"] == "表の升に原本の項目名（警告）" for w in rs.pptx_warnings(f))
    assert not rs.KEY_RE.search("sidebar・labels・Flow・ID・spec/v1")   # 語の一部や大文字は数えない


def test_大日程の矢羽根は入らなければ短い名前か先頭の語():
    plan = {"master_schedule": {"phases": [
        {"id": "PH-1", "name": "実装（単体のテストを含む）", "start": "2027-01", "end": "2027-02"},
        {"id": "PH-2", "name": "結合テスト", "start": "2027-03", "end": "2027-04"},
        {"id": "PH-3", "name": "稼働の後の支えと引き継ぎの全部", "label": "支え", "start": "2027-05", "end": "2027-06"}]}}
    model = rs.schedule_model(plan)
    model["to"] = model["from"] + 11
    s = _blank_slide()
    rs.draw_schedule(s, model, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, rs.BODY_BOTTOM - rs.BODY_TOP)
    got = {sh.name.split(":")[1]: sh.text_frame.text for sh in s.shapes if sh.name.startswith("矢羽根")}
    assert got["PH-1"] in ("実装（単体のテストを含む）", "実装") and got["PH-2"] in ("結合テスト", "結合") and got["PH-3"] in ("稼働の後の支えと引き継ぎの全部", "支え")
    assert all(got.values())


def test_大日程のフェーズゲートの札は古い表記の関門も読む():
    for text in ("フェーズゲート 1: 要件の承認（タグ req/v1）", "関門 1: 要件の承認（タグ req/v1）"):
        m = rs.GATE_RE.search(text)
        assert m and m.group(1).strip() == "要件の承認" and m.group(2) == "req/v1"


# ---------------------------------------------------------------- 本物の Office は明示の指定のときだけ（163 と同じ決まり）
def test_高さの確かめと描き手の既定は本物の_Office_を使わない(tmp_path, monkeypatch, case):
    import inspect

    import office_export
    import render
    assert inspect.signature(render.render).parameters["office_fit"].default == "off"
    assert inspect.signature(rs.build).parameters["office_fit"].default == "off"
    assert inspect.signature(rs.visual).parameters["engine"].default == "libreoffice"

    used = []
    monkeypatch.setattr(rs, "fit_with_office", lambda again, path: used.append("fit") or {"office": False, "issues": []})
    monkeypatch.setattr(rs, "build_template", lambda out: Presentation().save(out) or out)
    monkeypatch.setattr(rs, "check_pptx", lambda *a, **k: [])
    monkeypatch.setattr(office_export, "available", lambda app: used.append("visual") or (False, "無い"))
    monkeypatch.setattr(rs.subprocess, "run", lambda *a, **k: type("R", (), {"stderr": ""})())
    out = tmp_path / "t.pptx"
    assert rs.main(["template", "--out", str(out)]) == 0
    rs.visual(out, tmp_path / "png")
    rs.main(["visual", str(out), "--out", str(tmp_path / "png2")])
    assert used == []
    rs.main(["template", "--out", str(out), "--office-fit", "auto"])      # 指定すれば使う
    rs.visual(out, tmp_path / "png3", engine="auto")
    assert used == ["fit", "visual"]

    class Seen(Exception):
        pass

    def seen(*a, **k):
        raise Seen(k.get("office_fit"))
    monkeypatch.setattr(render, "render", seen)
    with pytest.raises(Seen, match="^off$"):
        render.main(["--root", str(case)])
    monkeypatch.setattr(rs, "build", lambda root, out_file, mp, office_fit="?": seen(office_fit=office_fit))
    with pytest.raises(Seen, match="^off$"):
        rs.main(["render", "--root", str(case), "--mapping", str(MAPS["p01"]), "--out", str(tmp_path)])


# ---------------------------------------------------------------- 体制図（独立レビュー T2。2026-12-25）
# 左右は参画者の表の side だけで分ける（部署の文字の会社名で分けない）。箱は 1 行目が名前（太字）、2 行目が役割・部署（小さく）。
# 名前の分からない人は 1 行目が役割、2 行目が「名前は未確認」。同じ役割の何人かは 1 つの箱に 1 行 1 人。
# 1 枚に入らなければ字を縮めずに分ける（1 枚目は全体: 決める人・PM・窓口と担当の組の名前と人数、続く枚に組ごとの名前）。
# 見本の名前は 30 人とも別の人（発注元と開発側で同じ名前が出ない組。名前の並びの長さは 30 人の形の人数）
SHORT = ["佐藤 一郎", "鈴木 花子", "高橋 次郎", "田中 三郎", "伊藤 四郎", "渡辺 五郎", "山本 六子", "中村 七美", "小林 八郎", "加藤 九美",
         "吉田 十和", "山田 一花", "佐々木 二葉", "山口 三咲", "松本 四季", "井上 五月", "木村 六実", "林 七海", "斎藤 八雲", "清水 九実",
         "山崎 十和子", "森 一樹", "池田 二郎", "橋本 三奈", "阿部 四葉", "石川 五郎", "山下 六花", "中島 七瀬", "石井 八千代", "小川 九郎"]
NAME20 = "勘解由小路左衛門三郎太郎兵衛之丞助右衛門"
CUST = [("決裁者", "経営企画部"), ("発注元の PM", "情報システム部"), ("発注元の窓口", "営業管理部"), ("営業", "営業部"), ("倉庫", "物流部"),
        ("経理", "経理部"), ("購買", "購買部"), ("品質", "品質保証部")]
DEV = [("開発側の決裁者", "開発本部"), ("開発側の PM", "開発部"), ("開発側の窓口", "開発部"), ("アーキテクト", "開発部"), ("設計の担当", "開発部"),
       ("テストの担当", "品質部"), ("インフラの担当", "基盤部"), ("移行の担当", "開発部")]


def _org_root(tmp_path, rows, tag="org"):
    """rows: [(side, role, dept, [名前, …])]。名前の数だけ参画者の行を作り、PJ 計画の役割 1 つにまとめる（side が None なら書かない）。"""
    root = tmp_path / tag
    items, team, n = [], [], 0
    for side, role, dept, names in rows:
        ids = []
        for nm in names:
            n += 1
            it = {"id": f"SH-{n:02d}", "role": role, "dept": dept, "name": nm}
            if side:
                it["side"] = side
            items.append(it)
            ids.append(it["id"])
        team.append({"role": role, "who": ids if len(ids) > 1 else ids[0], "duty": "受け持つ"})
    _w(root, "docs/01-requirements/02-business/stakeholders.yaml",
       {"meta": {"names": "fictional"}, "items": items,
        "meetings": [{"name": "定例", "purpose": "進み具合の確認", "frequency": "週 1 回", "attendees": [i["id"] for i in items]}]})
    _w(root, "docs/01-requirements/04-plan/plan.yaml", {"team": team})
    return root, items


def _org_deck(tmp_path, root, name="org.pptx"):
    sec = next(s for s in yaml.safe_load(MAPS["p01"].read_text(encoding="utf-8"))["slides"] if isinstance(s, dict) and s.get("type") == "org")
    prs = Presentation(str(rs.TEMPLATE))
    lst = prs.slides._sldIdLst   # 様式の型の見本の枚は外す（体制図の枚だけを見る。道具の render と同じ外し方）
    for sid in list(lst):
        prs.part.drop_rel(sid.rId)
        lst.remove(sid)
    deck = rs.Deck(prs, "DOC-T", "試し")
    with rs.with_lead(deck, sec.get("lead")):
        rs.r_org(deck, root, sec)
    out = tmp_path / name
    prs.save(str(out))
    return out


def _org_boxes(prs):
    """枚ごとの体制の箱（名前が「体制:」で始まる図形）。"""
    return [(n, sh) for n, s in enumerate(prs.slides, 1) for sh in s.shapes if sh.name.startswith("体制:")]


def _overlap(a, b):
    return a.left < b.left + b.width and b.left < a.left + a.width and a.top < b.top + b.height and b.top < a.top + a.height


def _org_ok(path, items):
    """崩れ 0・枚の外 0・箱と注記の重なり 0・名前の途中の折れ 0・字は縮めない。返す: 箱の段落の文字の一覧（枚ごと）。"""
    bad = [x for x in rs.check_pptx(path, toc=False)]
    assert not bad, bad
    prs = Presentation(str(path))
    sw, sh_ = prs.slide_width, prs.slide_height
    texts = {}
    for n, s in enumerate(prs.slides, 1):
        boxes = [x for x in s.shapes if x.name.startswith("体制:")]
        others = [x for x in s.shapes if x.width and not x.name.startswith(("体制:", "枠", "線", "印", "担当のまとまり")) and x.name not in ("見出し",)
                  and not x.is_placeholder]
        for i, a in enumerate(boxes):
            assert a.left >= 0 and a.top >= 0 and a.left + a.width <= sw and a.top + a.height <= sh_, a.name
            assert a.height <= a.width * 1.5, f"{a.name}: 細く高い箱（{a.width}×{a.height}）"
            for b in boxes[i + 1:]:
                assert not _overlap(a, b), (a.name, b.name)
            for o in others:
                assert not _overlap(a, o), (a.name, o.name)
            inner = a.width - a.text_frame.margin_left - a.text_frame.margin_right
            paras = a.text_frame.paragraphs
            for p in paras:
                for r in p.runs:
                    assert r.font.size.pt >= rs.MIN_PT
            texts.setdefault(n, []).append([p.text for p in paras])
            for it in items:   # 名前は途中で折らない（1 行に入る幅の箱）
                for p in paras:
                    if it.get("name") and p.text.startswith(it["name"]):
                        assert rs.est_lines(p.text, inner, p.runs[0].font.size.pt) == 1, (it["name"], a.width)
                        assert p.runs[0].font.bold and p.runs[0].font.size.pt == rs.SIZES["box"]   # 名前が主（太字・縮めない）
    return prs, texts


def _all_paras(texts):
    return [p for v in texts.values() for b in v for p in b]


def _org_cells(prs):
    """体制図に続く表の升の文字（組の細目は箱でなく表に出す）。"""
    return [c.text for s in prs.slides for x in s.shapes if x.has_table for row in x.table.rows for c in row.cells]


def test_体制図の左右は参画者の表の_side_だけで分け_無い人は推さずに図の下と検査で知らせる(tmp_path):
    import kickoff
    rows = [("発注元", "決裁者", "経営企画部", ["佐藤 一郎"]), ("発注元", "発注元の PM", "GrowthNow 情報システム部", ["鈴木 花子"]),
            ("開発側", "開発側の PM", "開発部", ["高橋 次郎"]), ("開発側", "設計の担当", "開発部", ["田中 三郎"]),
            (None, "営業", "営業部", ["伊藤 四郎"])]
    root, items = _org_root(tmp_path, rows)
    path = _org_deck(tmp_path, root)
    prs, texts = _org_ok(path, items)
    s = prs.slides[0]
    frames = sorted([x for x in s.shapes if x.name.startswith("枠")], key=lambda x: x.left)
    side_txt = [x.text_frame.text for x in s.shapes if x.has_text_frame and x.text_frame.text in ("発注元", "開発側")]
    assert sorted(side_txt) == ["発注元", "開発側"] and len(frames) == 2
    def where(name):
        b = next(x for x in s.shapes if x.name.startswith("体制:") and x.text_frame.paragraphs[0].text.startswith(name))
        return next(i for i, f in enumerate(frames) if f.left <= b.left and b.left + b.width <= f.left + f.width)
    assert where("鈴木 花子") == 0   # 部署に GrowthNow とあっても side が発注元なら左
    assert where("高橋 次郎") == 1 and where("田中 三郎") == 1
    assert not any("伊藤 四郎" in p for p in _all_paras(texts))   # side の無い人は推して置かない
    note = " ".join(x.text_frame.text for x in s.shapes if x.has_text_frame)
    fr = [x for x in s.shapes if x.name.startswith("所属が未記入")]   # 黙って空にしない: 図の下の枠に人数と名前（統括の 4 点の 4）
    assert fr and "所属が未記入（1 人）" in fr[0].text_frame.text and "伊藤 四郎" in fr[0].text_frame.text
    assert fr[0].top + fr[0].height <= rs.FIG_BOTTOM and "side" not in note   # 原本の項目名（side）は面に出さない（検査の決まり）
    f = [x for x in kickoff.name_findings(root, private=True) if "所属" in x[2]]
    assert f and f[0][0] == "warn" and f[0][1] == "PK7.所属" and "営業" in f[0][2] and "side" in f[0][2]
    # PK7 の文に、どのファイルのどの欄に何を書くかを出す
    assert "docs/01-requirements/02-business/stakeholders.yaml" in f[0][2] and "SH-05" in f[0][2] and "side: 発注元" in f[0][2], f[0][2]
    # 部署の文字の会社名で分ける規則を、ハーネスの対応表・道具に持たない
    for m in ("p01", "r01"):
        assert "GrowthNow" not in "".join(l for l in MAPS[m].read_text(encoding="utf-8").splitlines() if "dept:" in l)
    assert "GrowthNow" not in Path(rs.__file__).read_text(encoding="utf-8").split("def r_org", 1)[1].split("\ndef ", 1)[0]


@pytest.mark.parametrize("n", [7, 16, 30])
def test_体制図は_7_人_16_人_30_人で崩れず_名前が主で途中で折れない(tmp_path, n):
    if n == 7:
        rows = [("発注元",) + CUST[i] + ([SHORT[i]],) for i in range(4)] + [("開発側",) + DEV[i] + ([SHORT[4 + i]],) for i in (1, 4, 5)]
    elif n == 16:
        rows = [("発注元",) + c + ([SHORT[i]],) for i, c in enumerate(CUST)] + [("開発側",) + d + ([SHORT[8 + i]],) for i, d in enumerate(DEV)]
    else:
        cnt = [1, 1, 1, 3, 3, 3, 2, 1]
        cnt2 = [1, 1, 1, 1, 3, 3, 2, 3]
        rows = [("発注元",) + c + ([SHORT[sum(cnt[:i]) + j] for j in range(cnt[i])],) for i, c in enumerate(CUST)]
        rows += [("開発側",) + d + ([SHORT[sum(cnt) + sum(cnt2[:i]) + j] for j in range(cnt2[i])],) for i, d in enumerate(DEV)]
    root, items = _org_root(tmp_path, rows)
    assert len(items) == n
    prs, texts = _org_ok(_org_deck(tmp_path, root), items)
    paras = _all_paras(texts) + _org_cells(prs)
    for it in items:   # 全員の名前がどこかの枚に出る（何人もいる組は 1 行 1 人。入らなければ組ごとの表）
        assert any(p == it["name"] for p in paras), it["name"]
    for b in (b for v in texts.values() for b in v):
        assert b[0] and not b[0].startswith("名前は未確認")
    if n == 30:
        first = [b for b in texts[1]]
        assert set(texts) == {1} and len(prs.slides) >= 2   # 組織図は 1 枚。入らない細目は続く枚の表
        for team, base in (("営業", 3), ("倉庫", 6), ("経理", 9)):   # 何人もいる組は、入る分の名前・入らない人数・組の名前。足すと組の人数（3 人）になる
            assert [SHORT[base], "ほか 2 人", team] in [[p.replace("\u00a0", " ") for p in b] for b in first], (team, first)
        assert any(b[0].startswith("ほか 2 組") for b in first)
        assert any(b[0] == "佐藤 一郎" for b in first)   # 決める人・PM・窓口は 1 枚目に名前で



def test_体制図を分けたとき_1_枚目に続く枚の案内を必ず出す_30_人(tmp_path):
    """1 枚目に全員の名前が入らないとき（ほか N 人）は、組ごとの名前が続く枚にあることを 1 枚目の図の下に必ず書く（場所が無いからと落とさない）。"""
    cnt, cnt2 = [1, 1, 1, 3, 3, 3, 2, 1], [1, 1, 1, 1, 3, 3, 2, 3]
    rows = [("発注元",) + c + ([SHORT[sum(cnt[:i]) + j] for j in range(cnt[i])],) for i, c in enumerate(CUST)]
    rows += [("開発側",) + d + ([SHORT[sum(cnt) + sum(cnt2[:i]) + j] for j in range(cnt2[i])],) for i, d in enumerate(DEV)]
    root, items = _org_root(tmp_path, rows)
    prs = Presentation(str(_org_deck(tmp_path, root)))
    assert {n for n, _ in _org_boxes(prs)} == {1} and len(prs.slides) >= 2
    for page in list(prs.slides)[1:]:   # 組の枚の冒頭の文は、その枚の中身を言う（矢印の無い枚で矢印を説明しない）
        lead = next(x for x in page.shapes if x.name == "冒頭の文").text_frame.text
        assert "矢印" not in lead, lead
        if page.shapes.title.text.startswith("体制: 組ごとの名前と部署"):
            assert "組ごと" in lead, lead
    first = prs.slides[0]
    guide = [sh for sh in first.shapes if sh.name == "続く枚の案内"]
    assert guide and "続く枚" in guide[0].text_frame.text
    assert guide[0].top + guide[0].height <= rs.FIG_BOTTOM


def _edge(slide, a, b):
    """体制図の問合せ・回答の線（名前「線:a→b」。折れ線は何本かの直線に分かれる）。"""
    return [x for x in slide.shapes if x.name.startswith(f"線:{a}→{b}")]


def _ends(cs):
    xml = "".join(etree.tostring(c._element, encoding="unicode") for c in cs)
    return "headEnd" in xml, "tailEnd" in xml


def test_体制図の問合せの矢印は両向きで_窓口を内側に置いて窓口どうしをつなぐ_16_人(tmp_path):
    rows = [("発注元",) + c + ([SHORT[i]],) for i, c in enumerate(CUST)] + [("開発側",) + d + ([SHORT[8 + i]],) for i, d in enumerate(DEV)]
    root, items = _org_root(tmp_path, rows)
    prs, _ = _org_ok(_org_deck(tmp_path, root), items)
    s = prs.slides[0]
    box = lambda nid: next(x for x in s.shapes if x.name == f"体制:{nid}")
    cust_win, dev_pm, dev_win = "team2", "team9", "team10"   # CUST[2] 発注元の窓口・DEV[1] 開発側の PM・DEV[2] 開発側の窓口
    assert box(dev_win).left < box(dev_pm).left   # 開発側は窓口を内側（左）、PM を外側
    cs = _edge(s, cust_win, dev_win)
    assert cs and _ends(cs) == (True, True)   # 問合せと回答なので両向き
    assert not _edge(s, cust_win, dev_pm)
    names = [x.name for x in s.shapes]
    assert any(n.startswith("線:team9") for n in names) and not any(n.startswith("線:team10") for n in names)   # 担当は PM の下につなぐ（窓口の下にしない）
    lead = next(x for x in s.shapes if x.name == "冒頭の文").text_frame.text
    assert "2 つの窓口をつなぐ" in lead and "{" not in lead


def test_体制図で窓口の無い側は_PM_へつなぎ_文も窓口と_PM_にする_7_人(tmp_path):
    rows = [("発注元",) + CUST[i] + ([SHORT[i]],) for i in range(4)] + [("開発側",) + DEV[i] + ([SHORT[8 + i]],) for i in (1, 4, 5)]
    root, items = _org_root(tmp_path, rows)
    prs, _ = _org_ok(_org_deck(tmp_path, root), items)
    s = prs.slides[0]
    cs = _edge(s, "team2", "team4")   # 発注元の窓口 → 開発側の PM（開発側に窓口が無い）
    assert cs and _ends(cs) == (True, True)
    lead = next(x for x in s.shapes if x.name == "冒頭の文").text_frame.text
    assert "発注元の窓口と開発側の PM をつなぐ" in lead and "2 つの窓口" not in lead, lead


def test_体制図は_1_枚に全部出るとき続く枚も案内も出さず_名前だけ出ているときの案内は部署だけを言う(tmp_path):
    """続く枚と案内は、1 枚目で出し切れない物があるときだけ。案内は送った中身だけを言う（名前が全部出ていれば「名前」と言わない）。"""
    rows = [("発注元",) + c + ([SHORT[i]],) for i, c in enumerate(CUST)] + [("開発側",) + d + ([SHORT[8 + i]],) for i, d in enumerate(DEV)]
    none = [(sd, role, "", names) for sd, role, _, names in rows]   # 部署が無ければ、1 枚に全部出る
    root, items = _org_root(tmp_path, none, "full")
    prs, texts = _org_ok(_org_deck(tmp_path, root, "full.pptx"), items)
    assert not [s for s in prs.slides if s.shapes.title.text.startswith("体制: 組ごと")]
    assert not [x for x in prs.slides[0].shapes if x.name == "続く枚の案内"]
    root, items = _org_root(tmp_path, rows)   # 16 人: 名前は 1 枚目に全部出て、部署は続く枚
    prs, texts = _org_ok(_org_deck(tmp_path, root), items)
    first = " ".join(p for b in texts[1] for p in b)
    for it in items:
        assert it["name"] in first
    assert len(prs.slides) > 1
    guide = [x.text_frame.text for x in prs.slides[0].shapes if x.name == "続く枚の案内"]
    assert guide and "部署" in guide[0] and "名前" not in guide[0], guide


def test_体制図は担当だけの側も空の枠にしない_3_つの側(tmp_path):
    """決める人・PM・窓口の無い側（担当だけ）は、1 枚目で担当を続く枚に送っても、枠を空にしない（rev105 V3）。"""
    rows = [("発注元",) + c + ([NAME20 if i in (0, 1, 2) else SHORT[i]],) for i, c in enumerate(CUST)] + \
           [("開発側",) + d + ([NAME20 + "二" if i in (0, 1, 2) else SHORT[8 + i]],) for i, d in enumerate(DEV)] + \
           [("発注元の取引先", "取引先の担当", "取引先の会社", [SHORT[20], SHORT[21]])]
    root, items = _org_root(tmp_path, rows)
    prs, texts = _org_ok(_org_deck(tmp_path, root), items)
    s = prs.slides[0]
    boxes = [x for x in s.shapes if x.name.startswith("体制:")]
    for f in (x for x in s.shapes if x.name.startswith("枠:")):
        assert any(f.left <= b.left and b.left + b.width <= f.left + f.width for b in boxes), f.name

def test_体制図は所属の無い参画者を黙って空にせず_図の下の枠に人数と名前で出す_お試し案件の形(tmp_path):
    """0.9.0 を取り込んだ案件は所属の無い形から始まる（お試し案件の 22 人）。左右の枠が空でも、図の下に誰が未記入かを出す。"""
    import kickoff
    root = tmp_path / "noside"
    items = [{"id": "SH-01", "role": "経営層・決裁者", "dept": "経営層", "name": SHORT[0]},
             {"id": "SH-02", "role": "発注の窓口", "dept": "情報システム部", "count": 9},
             {"id": "SH-03", "role": "開発側の PM", "dept": "開発部", "name": SHORT[1]},
             {"id": "SH-04", "role": "営業", "dept": "営業本部", "count": 80}]
    _w(root, "docs/01-requirements/02-business/stakeholders.yaml", {"meta": {"names": "fictional"}, "items": items, "meetings": []})
    _w(root, "docs/01-requirements/04-plan/plan.yaml", {"team": [{"role": x["role"], "who": x["id"]} for x in items]
                                                       + [{"role": "業務の担当", "who": ["SH-04", "SH-01"]}]})   # 2 つの役割にいる人は 1 度だけ数える
    prs, _ = _org_ok(_org_deck(tmp_path, root, "noside.pptx"), items)
    s = prs.slides[0]
    fr = [x for x in s.shapes if x.name.startswith("所属が未記入")]
    assert fr, [x.name for x in s.shapes]
    t = fr[0].text_frame.text
    assert "所属が未記入（91 人）" in t   # 名前の分かる 2 人と、集まり 9 人・80 人
    assert t.count(SHORT[0]) == 1
    for want in (SHORT[0], SHORT[1], "情報システム部・発注の窓口（9 人）", "営業本部・営業（80 人）"):
        assert want in t, (want, t)
    assert fr[0].top + fr[0].height <= rs.FIG_BOTTOM
    assert s.shapes.title.text.startswith("体制: 役割 5 つ"), s.shapes.title.text   # 題の役割の数は、所属が未記入の役割も数える
    f = [x for x in kickoff.name_findings(root, private=True) if x[1] == "PK7.所属"]
    assert len(f) == 4 and all("stakeholders.yaml" in x[2] for x in f)


def _trial8(root):
    """お試し案件の 8 役の形（名前が無く、人数の集まりと 1 人の役割が混ざる。2 つの役割にいる人がいる）。"""
    groups = [("営業", "営業本部", 80), ("営業事務", "営業本部の業務課", 25), ("倉庫", "物流部", 40), ("経理", "経理", 8), ("品質", "品質保証の部署", 4)]
    items = [{"id": "SH-07", "role": "経営層・決裁者", "dept": "経営層", "side": "発注元"},
             {"id": "SH-06", "role": "情報システム部（発注の窓口）", "dept": "情報システム部", "count": 9, "side": "発注元"},
             {"id": "SH-16", "role": "開発側の PM", "dept": "開発部", "side": "開発側"},
             {"id": "SH-17", "role": "開発側の要件定義チーム", "dept": "開発部", "count": 6, "side": "開発側"},
             {"id": "SH-18", "role": "開発側の設計・実装チーム", "dept": "開発部", "count": 14, "side": "開発側"},
             {"id": "SH-20", "role": "連携先のシステムの持ち主", "dept": "外部の会社", "count": 3, "side": "関係する外部"}]
    items += [{"id": f"SH-{i:02d}", "role": r, "dept": d, "count": c, "side": "発注元"} for i, (r, d, c) in enumerate(groups, 1)]
    _w(root, "docs/01-requirements/02-business/stakeholders.yaml", {"meta": {"names": "fictional"}, "items": items, "meetings": []})
    _w(root, "docs/01-requirements/04-plan/plan.yaml", {"team": [
        {"role": "経営層・決裁者", "who": "SH-07"}, {"role": "情報システム部（発注の窓口）", "who": "SH-06"},
        {"role": "業務の担当", "who": [f"SH-{i:02d}" for i in range(1, 6)]}, {"role": "品質の確認", "who": ["SH-05", "SH-04"]},
        {"role": "開発側の PM", "who": "SH-16"}, {"role": "開発側の要件定義チーム", "who": "SH-17"},
        {"role": "開発側の設計・実装チーム", "who": "SH-18"}, {"role": "連携先", "who": "SH-20"}]})
    return items


def _org_shapes_text(prs):
    return [x.text_frame.text for s in prs.slides for x in s.shapes
            if x.has_text_frame and x.name.startswith(("体制:", "所属が未記入"))]


@pytest.mark.parametrize("form", ["7", "16", "36", "none", "noside", "trial8"])
def test_体制図はどの形でも原本の人_部署_役割の全部をどこかの枚に出す(tmp_path, form):
    """抜けを止める: 参画者の表の人（名前）・部署・役割（PJ 計画の役割）の全部が、体制図のどこかの枚に出る。
    人数は人を 1 回だけ数える（所属が未記入の枠の「N 人」は、2 つの役割にいる人を 2 度数えない）。"""
    root = tmp_path / form
    if form == "trial8":
        items = _trial8(root)
    else:
        if form == "7":
            rows = [("発注元",) + CUST[i] + ([SHORT[i]],) for i in range(4)] + [("開発側",) + DEV[i] + ([SHORT[8 + i]],) for i in (1, 4, 5)]
        elif form in ("16", "none", "noside"):
            nm = (lambda i: "") if form == "none" else (lambda i: SHORT[i])
            sd = (lambda s_: None) if form == "noside" else (lambda s_: s_)
            rows = [(sd("発注元"),) + c + ([nm(i)],) for i, c in enumerate(CUST)] + [(sd("開発側"),) + d + ([nm(8 + i)],) for i, d in enumerate(DEV)]
        else:
            cnt, cnt2 = [1, 1, 1, 3, 4, 4, 3, 1], [1, 1, 1, 2, 3, 4, 3, 3]
            rows = [("発注元",) + c + ([SHORT[(sum(cnt[:i]) + j) % 30] if sum(cnt[:i]) + j < 30 else f"見本 {sum(cnt[:i]) + j}" for j in range(cnt[i])],)
                    for i, c in enumerate(CUST)]
            rows += [("開発側",) + d + ([f"見本 開発{sum(cnt2[:i]) + j}" for j in range(cnt2[i])],) for i, d in enumerate(DEV)]
        root, items = _org_root(tmp_path, rows, form)
        if form == "36":
            assert len(items) == 36
    prs, _ = _org_ok(_org_deck(tmp_path, root, f"{form}.pptx"), items)
    allt = "\n".join(_org_shapes_text(prs) + _org_cells(prs))
    plan = yaml.safe_load((root / "docs/01-requirements/04-plan/plan.yaml").read_text(encoding="utf-8"))
    for it in items:
        if it.get("name"):
            assert it["name"] in allt, (form, it["name"])
        assert it["dept"] in allt, (form, it["dept"])
    for t in plan["team"]:
        assert t["role"] in allt, (form, t["role"])
    for t in (x.text_frame.text for s in prs.slides for x in s.shapes if x.name.startswith("所属が未記入")):
        heads = sum(int(it.get("count") or 1) for it in items)
        assert f"所属が未記入（{heads} 人）" in t, (form, t)

def test_体制図は_20_字の名前でも折れず_全員の名前が分からなければ役割が_1_行目(tmp_path):
    rows = [("発注元",) + c + ([NAME20 if i in (0, 3) else SHORT[i]],) for i, c in enumerate(CUST)] + \
           [("開発側",) + d + ([NAME20 + "二" if i == 1 else SHORT[8 + i]],) for i, d in enumerate(DEV)]
    root, items = _org_root(tmp_path, rows, "long")
    prs, _ = _org_ok(_org_deck(tmp_path, root, "long.pptx"), items)
    for page in list(prs.slides)[1:]:   # 1 人ずつの組だけの枚で「何人もいる組は先頭を責任者」と書かない（中身と合わない文を出さない）
        lead = next((x.text_frame.text for x in page.shapes if x.name == "冒頭の文"), "")
        assert "責任者" not in lead, lead
    rows = [("発注元",) + c + ([""],) for c in CUST] + [("開発側",) + d + ([""],) for d in DEV]
    root, items = _org_root(tmp_path, rows, "none")
    prs, texts = _org_ok(_org_deck(tmp_path, root, "none.pptx"), items)
    boxes = [b for v in texts.values() for b in v]   # 1 枚に入らなければ全体の枚と組の枚に分かれ、担当の組は両方に出る
    roles = {r for r, _ in CUST + DEV}
    assert {b[0] for b in boxes} == roles
    for b in boxes:
        assert b[0] in roles and b[1].startswith("名前は未確認"), b
    s = prs.slides[0]
    small = [x for x in s.shapes if x.name.startswith("体制:")][0].text_frame.paragraphs[1].runs[0].font.size.pt
    assert rs.MIN_PT <= small < rs.SIZES["box"]


def test_体制図は_1_つの役割の_3_人を_1_つの箱に_1_行_1_人で並べ_責任者の印は原本に無ければ付けない(tmp_path):
    """前は並びの先頭に「（責任者）」を付けた。参画者の表に責任者を書く欄は無く、先頭が責任者とは限らないので、
    事実でないことを客先の文書に書かない（統括の V5）。欄を足すまでは印を付けない。"""
    rows = [("発注元", "決裁者", "経営企画部", ["佐藤 一郎"]), ("発注元", "発注元の PM", "情報システム部", ["鈴木 花子"]),
            ("発注元", "営業", "営業部", ["田中 三郎", "伊藤 四郎", "渡辺 五郎"]), ("開発側", "開発側の PM", "開発部", ["高橋 次郎"])]
    root, items = _org_root(tmp_path, rows)
    prs, texts = _org_ok(_org_deck(tmp_path, root), items)
    b = next(b for b in texts[1] if b[0].startswith("田中 三郎"))
    assert b == ["田中 三郎", "伊藤 四郎", "渡辺 五郎", "営業"]   # 部署は続く枚の表
    for s in prs.slides:
        assert "責任者" not in " ".join(x.text_frame.text for x in s.shapes if x.has_text_frame and x.name != "見出し"), s.shapes.title.text


def test_体制図は人数の集まりを部署と役割と人数で出し_部署を落とさない_お試し案件の形(tmp_path):
    """お試し案件と同じ形: 個人の名前が無く、人数のある集まり（count）が 1 つの役割に並ぶ。"""
    root = tmp_path / "trial"
    groups = [("営業", "営業本部", 80), ("営業事務", "営業本部の業務課", 25), ("倉庫", "物流部", 40), ("経理", "経理", 8), ("品質", "品質保証の部署", 4)]
    items = [{"id": "SH-07", "role": "経営層・決裁者", "dept": "経営層", "side": "発注元"},
             {"id": "SH-06", "role": "情報システム部（発注の窓口）", "dept": "情報システム部", "count": 9, "side": "発注元"},
             {"id": "SH-16", "role": "開発側の PM", "dept": "開発部", "side": "開発側"},
             {"id": "SH-17", "role": "開発側の要件定義チーム", "dept": "開発部", "count": 6, "side": "開発側"}]
    items += [{"id": f"SH-{i:02d}", "role": r, "dept": d, "count": c, "side": "発注元"} for i, (r, d, c) in enumerate(groups, 1)]
    _w(root, "docs/01-requirements/02-business/stakeholders.yaml", {"meta": {"names": "fictional"}, "items": items, "meetings": []})
    _w(root, "docs/01-requirements/04-plan/plan.yaml", {"team": [
        {"role": "経営層・決裁者", "who": "SH-07"}, {"role": "情報システム部（発注の窓口）", "who": "SH-06"},
        {"role": "業務の担当", "who": [f"SH-{i:02d}" for i in range(1, 6)]},
        {"role": "開発側の PM", "who": "SH-16"}, {"role": "開発側の要件定義チーム", "who": "SH-17"}]})
    prs, texts = _org_ok(_org_deck(tmp_path, root, "trial.pptx"), items)
    cells = _org_cells(prs)
    for r, d, c in groups:
        assert d in cells and (r in cells if r != d else "—" in cells) and f"{c} 人" in cells, (r, cells)
    paras = _all_paras(texts)
    assert "9 人" in paras and "6 人" in paras, paras   # 箱は組の名前と人数まで


def test_要件定義ガイドの帳票の項目の置き場所は_帳票の文書を指す():
    """帳票レイアウトの置き場所に「画面詳細設計書で確定」と書いていた（backlog 576）。"""
    root = pathlib.Path(__file__).resolve().parents[2] / "templates"

    def walk(v):
        if isinstance(v, dict):
            yield v
            v = list(v.values())
        for x in v if isinstance(v, list) else []:
            yield from walk(x)

    names = {d["id"]: d["name"] for d in walk(yaml.safe_load((root / "checklists/ipa-requirements-guide-2.yaml").read_text(encoding="utf-8")))
             if str(d.get("id", "")).startswith("DD.") and "帳票" in str(d.get("name", ""))}
    places = {k: v["place"] for d in walk(yaml.safe_load((root / "slides/r01.yaml").read_text(encoding="utf-8")))
              for k, v in d.items() if k in names and isinstance(v, dict) and v.get("place")}
    assert "帳票レイアウト" in names.values() and places, (names, places)
    bad = {names[k]: p for k, p in places.items() if "画面詳細設計書" in p or "帳票" not in p}
    assert not bad, bad
