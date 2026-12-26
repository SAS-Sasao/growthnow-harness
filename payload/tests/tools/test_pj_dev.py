"""開発計画（PJ 計画書 DOC-P01 の第 5 部。plan.yaml の development）の節・既定・図・HTML・スライド・検査。"""
import copy
import re
from pathlib import Path

import pytest
import yaml

import diagrams as dg
import pj_manage as pm
from conftest import graded

ROOT = Path(__file__).resolve().parents[2]

TITLES = ["開発の方針", "工程と入口・出口", "開発の進め方の決まり", "開発の標準", "開発環境とツール",
          "ソースの構成管理と変更の流れ", "進捗管理", "開発の品質管理", "リリースと移行への引き渡し"]
APPROACH = {"policy": "仕様を固めてから作る",
            "items": [{"item": "開発手法", "choice": "ウォーターフォール", "reason": "業務の範囲が決まっている", "scope": "全体"},
                      {"item": "テストの作り方", "choice": "テストを先に作る", "reason": "期待値を先に決められる", "scope": "設計と実装"}]}


@pytest.fixture(autouse=True)
def _default_origins(monkeypatch):
    """render・render_slides が pj_manage に残す案件の目録とインフラ方針の環境を、前のテストから引き継がない。"""
    monkeypatch.setattr(pm, "CATALOG", None)
    monkeypatch.setattr(pm, "ENVIRONMENTS", None)


def _plan(**dev):
    return {"meta": {"title": "PJ 計画"}, "meetings": [{"name": "定例", "frequency": "週 1 回"}],
            "development": {"approach": copy.deepcopy(APPROACH), **dev}}


def _cl():
    return pm.load_dev_checklist(ROOT)


def _table(plan, skey, i=0):
    return [p for p in pm.section_parts(skey, plan) if p[0] == "table"][i]


def test_開発の方針を書けば_O3_は出ない_無ければ警告でフェーズゲートではエラー():
    assert pm.check_dev(_plan(), None, _cl()) == []
    res = pm.check_dev({"meta": {}}, None, _cl())
    assert [(lv, c) for lv, c, _ in res] == [("warn", "O3")]
    assert [(lv, c) for lv, c, _ in graded(res, "req")] == [("error", "O3")]
    res = pm.check_dev({"development": {"progress": {"delay": "すぐ上げる"}}}, None, _cl())
    assert any(c == "O3" and "開発の方式と手法" in m for _, c, m in res)


def test_理由の無い行と知らない節を知らせる():
    a = copy.deepcopy(APPROACH)
    a["items"][1].pop("reason")
    res = pm.check_dev({"development": {"approach": a}}, None, _cl())
    assert any(lv == "warn" and "理由" in m for lv, _, m in res), res
    res = pm.check_dev(_plan(schedule={"items": []}), None, _cl())
    assert any(lv == "error" and "schedule" in m for lv, _, m in res)
    res = pm.check_dev(_plan(stages=["要件定義"]), None, _cl())
    assert any(lv == "error" and "stages" in m for lv, _, m in res)


def test_PJ_の運営の節と混ざらない():
    assert [pm.TITLES[k] for k in pm.GROUPS["development"]] == TITLES
    assert not set(pm.GROUPS["development"]) & set(pm.GROUPS[None]) and not set(pm.GROUPS["development"]) & set(pm.SECTION_KEYS)
    assert [c for _, c, _ in pm.check({"project_goals": {}, "management": {}, "development": {"x": {}}}, None,
                                      pm.load_checklist(ROOT)) if c == "O3"] == []


def test_方針のほかは既定が出て_書いた項目が勝つ():
    plan = _plan()
    # 既定の工程はフェーズの原本の段（要件定義〜移行の 9。結合・総合・受入を 1 行に束ねない。オーナー 2026-12-25「内部と外部結合の分けは必須」）
    assert [r[0] for r in _table(plan, "dev_stages")[2]] == ["①", "②", "③", "④", "⑤", "⑥", "⑦", "⑧", "⑨"]
    for k in pm.GROUPS["development"][1:]:
        assert not [p for p in pm.section_parts(k, plan) if p[0] == "empty"], k
    assert [p for p in pm.section_parts("dev_approach", {}) if p[0] == "empty"]   # 方針だけは案件が書く
    plan = _plan(stages={"items": [{"stage": "試作", "work": "画面を作る", "entry": "依頼", "exit": "確認", "outputs": "画面", "approve": "窓口"}]})
    assert [r[1] for r in _table(plan, "dev_stages")[2]] == ["試作"]
    text = " ".join(str(p[1]) for p in pm.section_parts("dev_stages", plan) if p[0] == "p")
    assert "前の工程の出口" in text   # 表だけ差し替えても方針の文は既定が残る
    assert "週 1 回" in str(_table(plan, "dev_progress")[2])   # 会議の名前と頻度は会議体から


def test_HTML_は_9_節と_3_つの図を出し_図は文字を切らない():
    import render
    plan = _plan()
    part = next(p for d in yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))["documents"]
                if d["id"] == "DOC-P01" for p in d["parts"] if p["part"] == "5")
    assert part["keys"] == ["development"] and part["always"] is True
    for doc in (plan, {"meta": {}}):   # development を書いていない案件にも章の中身が出る
        html = render.body_html("docs/01-requirements/04-plan/plan.yaml", doc, part={"keys": part["keys"], "always": True})
        assert [re.sub(r"<[^>]+>", "", h) for h in re.findall(r"<h4[^>]*>(.*?)</h4>", html)] == \
            [f"{i}. {t}" for i, t in enumerate(TITLES, 1)]
    for fig in part["figures"]:
        svg = dg.render_figure(fig["kind"], {"plan": plan}, doc_id="T")
        assert "fig-missing" not in svg and "…" not in svg, svg[:300]
        assert re.search(r"^<svg viewBox", svg, re.M)
    part1 = render.body_html("docs/01-requirements/04-plan/plan.yaml", plan, part={"skip_keys": ["development", "management"]})
    assert "開発手法" not in part1


def test_環境の図は必要なときだけ使う環境を破線にして本線から外す():
    d = pm.dev_flow("dev_environments", {})
    assert [b["head"] for b in d["boxes"]] == ["手元（開発）", "自動テスト", "PoC（簡易の公開）", "本番"]
    assert [b["dashed"] for b in d["boxes"]] == [False, False, True, False]
    assert any(k == "out" for k, _ in d["legend"])


def _project(tmp_path, plan):
    root = tmp_path / "p"
    for rel, data in (("project.yaml", {"project": {"name": "T"}}), ("docs/01-requirements/04-plan/plan.yaml", plan)):
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return root


def test_生成した_HTML_の_PJ_計画書に開発計画の章が入る(tmp_path):
    import render
    plan = _plan()
    plan["meta"]["renders_to"] = [{"doc": "DOC-P01", "part": "1"}, {"doc": "DOC-P01", "part": "4"}]   # 既存の案件の meta のまま
    root = _project(tmp_path, plan)
    (root / "docs/documents.yaml").write_text((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    render.render(root, root / "deliverables", today="2026-12-24", slides="skip", office_fit="off")
    html = next((root / "deliverables").rglob("DOC-P01_*.html")).read_text(encoding="utf-8")
    assert "開発計画" in html and "工程と入口・出口" in html and "fig-dev-change" in html


def test_スライドに開発計画の章が出て_記載事項の残りが無い(tmp_path):
    pytest.importorskip("pptx")
    import render_slides as rs
    from pptx import Presentation
    res = rs.build(_project(tmp_path, _plan()), tmp_path / "out" / "p01.pptx", rs.SLIDES_DIR / "p01.yaml", office_fit="off")
    assert res["issues"] == [], res["issues"][:3]
    assert res["coverage"]["dev-plan.yaml"]["missing"] == []
    prs = Presentation(res["path"])
    titles = [s.shapes.title.text for s in prs.slides if s.shapes.title is not None]
    for head in ("開発の方針", "工程と入口・出口", "開発の進め方の決まり", "開発の標準", "開発環境とツール", "構成管理と変更の流れ",
                 "進捗管理", "開発の品質管理", "リリースと移行への引き渡し"):
        assert any(t.startswith(head) for t in titles), head
    n = sum(t.startswith("文書管理") for t in titles)
    assert n <= 6, f"文書管理が {n} 枚（表を 1 つずつ 1 枚にすると余白ばかりになる）"
    assert sum(1 for s in prs.slides for sh in s.shapes if sh.name.startswith("開発の箱:")) == 9 + 4 + 6   # 工程の箱はフェーズの原本の段の 9
    assert rs.toc_mismatches(prs) == []


ROLE_WORD = re.compile(r"(?:開発側|発注元)の ?(?:PM|PMO)|[一-龠ァ-ヶー]*の?(?:担当|チーム|窓口|責任者)")


def test_開発計画に出る役割の名前は体制の表にあるものだけ(tmp_path):
    import render
    plan = _plan()
    plan["team"] = [{"role": "開発側の PM", "who": "SH-01", "duty": "管理"}]
    plan["master_schedule"] = {"from": "2027-01", "to": "2027-09", "phases": [
        {"id": f"PH-{i}", "name": n, "start": "2027-01", "end": "2027-02"}
        for i, n in enumerate(["提案と契約", "要件定義", "基本設計", "詳細設計", "実装", "結合テスト", "総合テスト", "受入テスト", "移行のリハーサル",
                               "切り替え", "運用保守"], 1)]}
    root = _project(tmp_path, plan)
    (root / "docs/documents.yaml").write_text((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    render.render(root, root / "deliverables", today="2026-12-24", slides="skip", office_fit="off")
    html = next((root / "deliverables").rglob("DOC-P01_*.html")).read_text(encoding="utf-8")
    start = re.search(r"<h\d[^>]*>(?:(?!</h\d>).)*?開発の方針", html).start()   # 目次でなく本文の見出しから
    part = html[start:html.index('id="revisions"', start)]
    text = re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style)\b.*?</\1>", " ", part))
    assert "工程と入口・出口" in text and "引き渡し" in text
    roles = [r["role"] for r in plan["team"]]
    unknown = sorted({w for w in ROLE_WORD.findall(text) if not any(w in r for r in roles)})
    assert unknown == [], f"体制の表に無い役割が開発計画に出ている: {unknown}"
    assert "開発の進め方の決まり" in text and "同じ検査に 3 回失敗" in text and "作った者と別の者" in text


def test_工程が多いときは図を_2_段に分けて箱を細くしない():
    pytest.importorskip("pptx")
    import render_slides as rs
    names = ["提案と契約", "要件定義", "設計", "実装", "結合テスト", "総合テスト", "受入テスト", "移行のリハーサル", "切り替え", "運用保守"]
    plan = {"master_schedule": {"phases": [{"name": n} for n in names]}}
    m = rs.dflow_layout(plan, "dev_stages", rs.W - 2 * rs.MARGIN, 11)
    assert m["cols"] == 5 and m["bw"] >= rs.Inches(2.0)
    assert m["total"] < rs.Inches(5.0), m["total"] / 914400
    svg = dg.render_figure("dev_stages", {"plan": plan}, doc_id="T")
    boxes = [(float(x), float(y), float(w)) for x, y, w in re.findall(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)"', svg)]
    big = [b for b in boxes if b[2] > 100]
    assert len({y for _, y, _ in big}) == 2 and len(big) == 10, boxes
    assert "…" not in svg


def test_大日程のフェーズゲートの版は_承認の呼び名で出し_タグ名を出さない(tmp_path):
    pytest.importorskip("pptx")
    import render
    import render_slides as rs
    from pptx import Presentation
    plan = _plan()
    plan["master_schedule"] = {"from": "2027-01", "to": "2027-09", "phases": [
        {"id": "PH-1", "name": "要件定義", "start": "2027-01", "end": "2027-04", "gate": "req/v1"},
        {"id": "PH-2", "name": "設計", "start": "2027-05", "end": "2027-09", "gate": "spec/v1"}]}
    plan["milestones"] = [{"name": "要件の承認", "date": "2027-04-28", "gate": "req/v1"}]
    plan["deliverables"] = [{"what": "要件定義書", "gate": "req/v1"}]
    root = _project(tmp_path, plan)
    (root / "docs/documents.yaml").write_text((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    render.render(root, root / "deliverables", today="2026-12-24", slides="skip", office_fit="off")
    html = next((root / "deliverables").rglob("DOC-P01_*.html")).read_text(encoding="utf-8")
    text = re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style)\b.*?</\1>", " ", html))
    res = rs.build(root, tmp_path / "out" / "p01.pptx", rs.SLIDES_DIR / "p01.yaml", office_fit="off")
    for s in Presentation(res["path"]).slides:
        for sh in s.shapes:
            if sh.has_text_frame:
                text += " " + sh.text_frame.text
            elif sh.has_table:
                text += " " + " ".join(c.text for r in sh.table.rows for c in r.cells)
    assert not re.findall(r".{0,20}(?:req|spec)/v\d.{0,10}", text)
    assert "要件の承認" in text and "設計の承認" in text
