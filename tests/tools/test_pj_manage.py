"""PJ の目標と達成基準・PJ の運営（tools/pj_manage.py）と、その図・HTML・スライド・検査。"""
import copy
import re
from pathlib import Path

import pytest
import yaml

import diagrams as dg
import pj_manage as pm
from conftest import graded

ROOT = Path(__file__).resolve().parents[2]

GOALS = {
    "policy": "契約で約束した納期・範囲・品質・費用を守ることを目標にする",
    "items": [
        {"aspect": "納期", "goal": "2028-01-11 に稼働する", "criteria": "フェーズゲートを予定の日に通す", "measure": "予定と実績の差", "when": "各フェーズゲート"},
        {"aspect": "範囲", "goal": "承認した範囲を作る", "criteria": "受入で全件を確かめる", "measure": "要件と受入テストの対応", "when": "受入"},
        {"aspect": "品質", "goal": "受入テストに合格する", "criteria": "重大な不具合 0 件", "measure": "不具合の件数", "when": "受入"},
        {"aspect": "費用", "goal": "見積の内で作る", "criteria": "実績が見積の内", "measure": "予実の工数", "when": "毎月"},
    ],
}
MANAGEMENT = {
    "quality": {"policy": "内部レビューの後に客先レビューに出す",
                "goals": [{"item": "指摘の残り", "target": "0 件", "measure": "レビューの記録", "judge": "0 件で完了", "when": "文書ごと"}],
                "reviews": [{"target": "設計書", "how": "内部 → 客先", "who": ["SH-03"], "when": "文書ごと"}],
                "standards": [{"target": "文書", "standard": "自前の様式", "where": "様式"}]},
    "incident": {"policy": "見つけた人が起票する",
                 "flow": [{"step": "起票", "who": "見つけた人", "what": "書く", "within": "すぐ"}, {"step": "完了", "who": ["SH-03"], "what": "閉じる"}],
                 "severity": [{"level": "重大", "definition": "業務が止まる", "report": "30 分以内", "to": ["SH-02"], "target": "当日"}]},
    "escalation": {"policy": "抱えずに上げる",
                   "levels": [{"from": "開発側の担当", "to": ["SH-03"], "when": "1 日遅れる", "within": "2 時間"},
                              {"from": ["SH-03"], "to": ["SH-02"], "when": "フェーズゲートに響く", "within": "1 営業日"},
                              {"from": ["SH-02"], "to": ["SH-01"], "when": "予算に響く", "within": "次の会議"}]},
    "operations": {"policy": "稼働の後は保守の体制に移す",
                   "team": [{"role": "保守の担当", "who": ["SH-03"], "duty": "障害の対応", "period": "5 年"}],
                   "contact": [{"name": "窓口", "who": ["SH-02"], "hours": "平日", "means": "メール"}],
                   "in_scope": ["障害の対応"], "out_of_scope": ["機能の追加"],
                   "handover": [{"what": "引き継ぎの資料", "from": "設計チーム", "to": "保守", "when": "稼働の前"}]},
    "issue_change": {"policy": "変更は台帳に残す", "issues": "課題は課題・リスク管理表で追う",
                     "flow": [{"step": "依頼", "who": "依頼する人", "what": "台帳に起こす"}],
                     "ledger": {"name": "変更管理台帳", "where": "SharePoint", "columns": ["番号", "内容", "判断"]}},
    "communication": {"policy": "会議の外の連絡", "channels": [{"what": "週次の報告", "means": "メール", "to": ["SH-02"], "when": "金曜"}]},
    "configuration": {"policy": "正は 1 か所", "versioning": "req/vN のタグ",
                      "items": [{"target": "原本", "where": "リポジトリ", "how": "PR", "who": ["SH-03"]}]},
    "documents": {"policy": "SharePoint で回す", "place": {"name": "SharePoint", "where": "PJ のサイト"}},
}


def _plan(**over):
    p = {"meta": {"title": "PJ 計画"}, "project_goals": copy.deepcopy(GOALS), "management": copy.deepcopy(MANAGEMENT),
         "meetings": [{"name": "定例", "frequency": "週 1 回"}], "change_control": ["承認の後の変更は会議で決める"],
         "schedule": [{"wbs": "1", "task": "要件定義"}, {"wbs": "1.1", "task": "業務要件"}, {"wbs": "2", "task": "設計"}]}
    p.update(over)
    return p


def _cl():
    return pm.load_checklist(ROOT)


def _codes(res, level=None):
    return [(lv, c) for lv, c, _ in res if level is None or lv == level]


def test_全部書いた計画は_O1_O2_が出ない():
    assert pm.check(_plan(), None, _cl()) == []
    assert pm.check(_plan(), "req", _cl()) == []


def test_PJ_の目標が無いとエラー_行の欠けもエラー_観点の欠けは警告でフェーズゲートではエラー():
    res = pm.check(_plan(project_goals=None), None, _cl())
    assert ("error", "O1") in _codes(res)
    g = copy.deepcopy(GOALS)
    g["items"][0].pop("criteria")
    res = pm.check(_plan(project_goals=g), None, _cl())
    assert any(lv == "error" and "達成の基準" in m for lv, c, m in res)
    g = copy.deepcopy(GOALS)
    g["items"] = g["items"][:3]   # 費用が無い
    assert any(lv == "warn" and "費用" in m for lv, c, m in pm.check(_plan(project_goals=g), None, _cl()))
    assert any(lv == "error" and "費用" in m for lv, c, m in graded(pm.check(_plan(project_goals=g), "req", _cl()), "req"))
    # 行の並びだけでもよい（文が無いのは警告）
    res = pm.check(_plan(project_goals=GOALS["items"]), None, _cl())
    assert _codes(res, "error") == [] and any("なぜこの目標か" in m for _, _, m in res)


def test_運営の記載事項の空きは警告でフェーズゲートではエラー_知らない節はエラー():
    m = copy.deepcopy(MANAGEMENT)
    m["escalation"]["levels"][0].pop("within")
    res = pm.check(_plan(management=m), None, _cl())
    assert any(lv == "warn" and c == "O2" and "上げるまでの時間" in msg for lv, c, msg in res)
    assert any(lv == "error" and c == "O2" for lv, c, _ in graded(pm.check(_plan(management=m), "req", _cl()), "req"))
    m = copy.deepcopy(MANAGEMENT)
    m["quality_x"] = {}
    assert any(lv == "error" and "quality_x" in msg for lv, c, msg in pm.check(_plan(management=m), None, _cl()))
    m = copy.deepcopy(MANAGEMENT)
    m["documents"]["flow"] = [{"who": "作成者", "what": "置く", "folder": "requesting"}, {"who": "作成者", "what": "移す", "folder": "archive"}]
    assert any(lv == "error" and "archive" in msg for lv, c, msg in pm.check(_plan(management=m), None, _cl()))
    res = pm.check(_plan(management=None), None, _cl())
    assert [(lv, c) for lv, c, _ in res] == [("warn", "O2")]


def test_レビュー管理は既定のフォルダと流れを持ち_名前は設定で変えられる():
    p = _plan()
    rows = pm.section_rows("review", "_folders", p)
    assert [r["_name"] for r in rows] == ["01.レビュー依頼中", "02.レビュー指摘対応済", "03.レビュー完了"]
    p["management"]["documents"]["folders"] = {"requesting": "A_依頼", "done": "C_完了"}
    assert [r["_name"] for r in pm.section_rows("review", "_folders", p)] == ["A_依頼", "02.レビュー指摘対応済", "C_完了"]
    flow = pm.doc_flow(p)
    assert [f["_key"] for f in flow] == ["requesting", "requesting", "addressed", "done", "requesting"]
    assert "SharePoint" in flow[0]["_text"]
    text = " ".join(x[1] for x in pm.section_parts("review", p) if x[0] in ("p", "note"))
    assert "版数を上げて改版履歴" in text and "A_依頼" in text and "内部レビュー・客先レビュー" in text


def test_決定の記録の要約は件数と分野と影響の広いもの():
    dec = {"items": [{"id": "DC-001", "decision": "日程を決める。詳細は次", "schedule": [{"phase": "設計"}], "affects": ["ES-01"]},
                     {"id": "DC-002", "decision": "機能を決める", "affects": ["FN-001", "FN-002", "BR-001"]},
                     {"id": "DC-003", "decision": "置き換える", "area": "業務", "affects": ["BR-001"], "supersedes": ["DC-002"]}]}
    s = pm.decision_summary(dec)
    assert s["total"] == 3 and dict(s["areas"]) == {"日程": 1, "機能": 1, "業務": 1}
    assert [r["id"] for r in s["top"]] == ["DC-001", "DC-003"]   # 置き換えられた DC-002 は主なものから外す
    parts = pm.decision_summary_parts(dec)
    assert "DOC-P14" in parts[0][1] and parts[2][2][0][0] == "日程を決める。"   # 最初の文だけ
    assert pm.decision_summary_parts({"items": []})[0][0] == "empty"


def test_エスカレーションと文書管理の図は切らずに描け_計画が無ければ描けないと言う():
    data = {"plan": _plan(), "stakeholders": {"items": [{"id": "SH-01", "role": "決裁者"}, {"id": "SH-02", "role": "窓口"},
                                                         {"id": "SH-03", "role": "開発側の PM"}]}}
    for k in ("escalation", "doc_review"):
        html = dg.render_figure(k, data, doc_id="T")
        assert "fig-missing" not in html and "…" not in html, html[:300]
        assert re.search(r"^<svg viewBox", html, re.M)
    esc = dg.render_figure("escalation", data, doc_id="T")
    assert "決裁者" in esc and "SH-01" not in re.sub(r"<title>.*?</title>", "", esc)   # 人は呼び名
    assert "fig-missing" in dg.render_figure("escalation", {"plan": {"schedule": []}}, doc_id="T")
    nodes = pm.escalation_model(_plan())
    assert [n["who"] for n in nodes] == ["開発側の担当", "SH-03", "SH-02", "SH-01"] and nodes[-1]["up"] is None


def test_エスカレーションは体制図の並びに上げる道を重ねる():
    """オーナー指摘（2026-12-20 昼）: 発注元と開発側の 2 つの側・上ほど決める人の段に、段ごとの期限と判断の基準を矢印で重ねる"""
    st = {"items": [{"id": "SH-01", "role": "経営層の担当役員（決裁者）"}, {"id": "SH-02", "role": "情報システム部（発注の窓口）"},
                    {"id": "SH-03", "role": "開発側の PM"}, {"id": "SH-04", "role": "営業"}, {"id": "SH-05", "role": "開発側の設計チーム"}]}
    em = pm.escalation_org(_plan(), st, side_of=dg.side_of)
    assert {n["key"]: (n["side"], n["tier"]) for n in em["nodes"]} == {
        "開発側の担当": ("開発側", 2), "SH-03": ("開発側", 1), "SH-02": ("発注元", 1), "SH-01": ("発注元", 0)}
    assert [(e["no"], e["a"], e["b"]) for e in em["edges"]] == [(1, "開発側の担当", "SH-03"), (2, "SH-03", "SH-02"), (3, "SH-02", "SH-01")]
    assert em["others"] == {("発注元", 2): ["SH-04"], ("開発側", 2): ["SH-05"]} and em["tiers"] == [0, 1, 2]
    html = dg.render_figure("escalation", {"plan": _plan(), "stakeholders": st}, doc_id="T")
    for t in ("発注元", "開発側", "決める人", "ほか 1", "① 2 時間", "判断の基準: 1 日遅れる", "③ 次の会議"):
        assert t in html, t
    tab = next(p for p in pm.section_parts("escalation", _plan()) if p[0] == "table")
    assert tab[1][0] == "段" and [r[0] for r in tab[2]] == ["①", "②", "③"]   # 表の段の番号は図の矢印の番号


def test_HTML_は目標を最初に出し_項目名を出さない():
    import render
    html = render.body_html("docs/01-requirements/04-plan/plan.yaml", _plan(purpose=[{"text": "業務の目的"}]))
    assert html.index("PJ の目標と達成基準") < html.index("業務の目的")
    part4 = render.body_html("docs/01-requirements/04-plan/plan.yaml", _plan(), part={"keys": ["management"]})
    for t in ("品質管理", "障害管理", "エスカレーション", "運用保守", "変更管理", "コミュニケーション", "構成管理", "文書管理",
              "変更の決め事", "02.レビュー指摘対応済"):
        assert t in part4, t
    heads4 = " ".join(re.findall(r"<h4[^>]*>(.*?)</h4>", part4))
    assert "課題管理" not in heads4 and "リスク管理" not in heads4   # 課題とリスクの管理は第 2 部
    visible = re.sub(r"<[^>]+>", " ", part4)
    for key in ("in_scope", "out_of_scope", "issue_change", "versioning", "_scope", "policy"):
        assert key not in visible, key


def test_課題とリスクの章は管理の仕方だけで_一覧は台帳の_Excel():
    """オーナー指摘 98（2026-12-20）: 個々の課題・リスクの一覧は載せず、台帳・起票・連携の場・完了の条件を書く。
    客先向けなので社内の管理の道具（GitHub の Issues・Projects）は書かない。"""
    import diagrams as dg
    import render
    cat = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
    p2 = next(p for d in cat["documents"] if d["id"] == "DOC-P01" for p in d["parts"] if p["part"] == "2")
    assert p2["expects"] == ["docs/01-requirements/04-plan/plan.yaml"] and p2["sections"] == "issue_risk"
    plan = _plan()
    plan["meetings"] = [{"name": "要件定義の定例"}, {"name": "ステアリング会議"}]
    html = render.body_html("docs/01-requirements/04-plan/plan.yaml", plan, part=p2)
    for t in ("課題管理", "リスク管理", "課題管理簿（Excel）", "リスク管理簿（Excel）", "DOC-P12-DS", "DOC-P13-DS", "発注元とのやり取り",
              "起票から完了まで", "完了の条件", "連携の場", "要件定義の定例", "ステアリング会議", "回避", "低減", "移転", "受容",
              "完了（クローズ）の条件"):
        assert t in html, t
    for t in ("品質管理", "障害管理", "GitHub", "Projects", "Issues"):
        assert t not in re.sub(r"<[^>]+>", " ", html), t
    # 原本に書いた項目が既定に勝つ（台帳は項目ごと）
    plan["management"]["issues"] = {"ledger": {"where": "共有のフォルダ"}, "review": "毎週見る"}
    rows = {r["_item"]: r["_text"] for r in pm.section_rows("issues", "_mledger", plan)}
    assert rows["置き場所"] == "共有のフォルダ" and rows["台帳"] == "課題管理簿（Excel）" and rows["成果物"] == "DOC-P12-DS"
    assert any(p[0] == "p" and p[1] == "見直し: 毎週見る" for p in pm.section_parts("issues", plan))
    for kind in ("issue_flow", "risk_flow"):
        svg = dg.render_figure(kind, {"plan": plan}, doc_id="T")
        assert "台帳:" in svg and "場: " in svg and "①" in svg, kind


def test_PJ_計画書の_WBS_は一番上の段だけで_詳細は_WBS_の_Excel():
    import render
    cat = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
    p1 = next(p for d in cat["documents"] if d["id"] == "DOC-P01" for p in d["parts"] if p["part"] == "1")
    html = render.body_html("docs/01-requirements/04-plan/plan.yaml", _plan(), part=p1)
    assert "設計" in html and "業務要件" not in html and "DOC-P02" in html
    assert "品質管理" not in html   # 運営は 4 章


def test_スライドは目標を最初に置き_運営の記載事項を残り_0_で受け持つ(tmp_path):
    pytest.importorskip("pptx")
    import render_slides as rs
    from pptx import Presentation
    root = tmp_path / "case"
    for rel, data in (("project.yaml", {"project": {"name": "T"}}),
                      ("docs/01-requirements/04-plan/plan.yaml", _plan()),
                      ("docs/01-requirements/02-business/stakeholders.yaml",
                       {"items": [{"id": "SH-01", "role": "決裁者"}, {"id": "SH-02", "role": "窓口"}, {"id": "SH-03", "role": "開発側の PM"}]}),
                      ("docs/00-project/decisions.yaml", {"items": [{"id": "DC-001", "decision": "決めた", "affects": ["FN-001"]}]})):
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    res = rs.build(root, tmp_path / "out" / "p01.pptx", rs.SLIDES_DIR / "p01.yaml", office_fit="off")
    assert res["issues"] == [], res["issues"][:3]
    assert res["coverage"]["pj-management.yaml"]["missing"] == []
    prs = Presentation(res["path"])
    titles = [s.shapes.title.text for s in prs.slides if s.shapes.title is not None]
    body = [t for t in titles if t not in ("この文書について", "この文書の位置づけ", "改版履歴") and not t.startswith(("PJ 計画書", "目次"))]
    assert body[1].startswith("PJ の目標と達成基準")   # 章扉の次
    # 文書の作り（docstruct）: 運営の枚も目次と見出しが合い、読み方の文（冒頭の文）は 1 枚に 1 つ、文の無い枚は要点の文を待つ続きの枚だけ
    assert rs.toc_mismatches(prs) == [] and {w["slide"] for w in rs.bare_slides(prs)} <= {n for n, _ in res["points"]["empty"]}
    heads = {sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.name == "見出し"}
    assert {h.split(" ", 1)[1] for h in heads} >= {"PJ の目標と達成基準", "品質管理", "エスカレーション", "文書管理", "レビュー管理"}
    assert all(sum(sh.name == "冒頭の文" for sh in s.shapes) <= 1 for s in prs.slides)
    for t in ("品質管理", "エスカレーション", "文書管理", "レビュー管理", "決定の記録（要約）"):
        assert any(x.startswith(t) for x in titles), t
    names = {sh.name for s in prs.slides for sh in s.shapes}
    assert {"文書を移す", "改版の戻り"} <= names and any(n.startswith("上げる向き") for n in names)   # 図は図形（矢印のコネクタ。折れ線は継ぎの番号つき）
    # エスカレーションは体制図の並び: 発注元・開発側の区画と段の名前、上げる道に出ない人は「ほか N」
    assert {"区画:発注元", "区画:開発側", "段の名前", "上げる基準"} <= names
    # 課題とリスク（オーナー指摘 98）: 管理の仕方の枚（台帳の帯・段の箱・台帳に書く線）で、一覧の枚は無い
    for t in ("課題管理", "リスク管理"):
        assert any(x.startswith(t) for x in titles), t
    assert {"台帳", "台帳に書く", "次の段へ", "段:起票", "段:識別"} <= names
    assert not any(t.startswith(("リスクと課題の一覧", "課題 ", "リスク ")) for t in titles)
    texts = " ".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
    assert "…" not in texts and "SH-0" not in texts
    assert not any(re.match(r"WBS のガント", t) for t in titles)   # 詳細の WBS（下の段のガント）は出さない


def test_運営の枚の続きの枚も同じ目次の項目_対応表の_lead_は最初の枚だけに出る(tmp_path):
    pytest.importorskip("pptx")
    import render_slides as rs
    from pptx import Presentation
    root = tmp_path / "case"
    plan = _plan()
    plan["management"]["quality"]["goals"] = [dict(plan["management"]["quality"]["goals"][0], item=f"指標 {i}") for i in range(40)]
    for rel, data in (("project.yaml", {"project": {"name": "T"}}), ("docs/01-requirements/04-plan/plan.yaml", plan),
                      ("docs/01-requirements/02-business/stakeholders.yaml",
                       {"items": [{"id": "SH-01", "role": "決裁者"}, {"id": "SH-02", "role": "窓口"}, {"id": "SH-03", "role": "開発側の PM"}]})):
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    tpl = yaml.safe_load((rs.SLIDES_DIR / "p01.yaml").read_text(encoding="utf-8"))
    for sec in tpl["slides"]:
        if sec.get("type") == "manage" and sec.get("part") == "quality":
            sec["lead"] = "品質の目標と判定の基準を示す。"
    t = tmp_path / "p01.yaml"
    t.write_text(yaml.safe_dump(tpl, allow_unicode=True, sort_keys=False), encoding="utf-8")
    res = rs.build(root, tmp_path / "out" / "p01.pptx", t, office_fit="off")
    assert res["issues"] == [], res["issues"][:3]
    prs = Presentation(res["path"])
    q = [s for s in prs.slides if s.shapes.title is not None and s.shapes.title.text.startswith("品質管理")]
    assert len(q) >= 2 and "続き" in q[-1].shapes.title.text                 # 入らない表は続きの枚へ
    assert {next(sh.text_frame.text for sh in s.shapes if sh.name == "見出し") for s in q} == {next(
        sh.text_frame.text for sh in q[0].shapes if sh.name == "見出し")}       # 続きの枚も同じ目次の項目
    assert rs.toc_mismatches(prs) == []
    # 対応表の lead が読み方の文になり、生成器の読み方の文と二重にならない。続きの枚では繰り返さず、要点の文を待つ枚に数える
    leads = [[sh.text_frame.text for sh in s.shapes if sh.name == "冒頭の文"] for s in q]
    assert leads == [["品質の目標と判定の基準を示す。"]] + [[]] * (len(q) - 1)
    nos = [n for n, s in enumerate(prs.slides, 1) if s.shapes.title is not None and s.shapes.title.text.startswith("品質管理")]
    assert set(nos[1:]) <= {n for n, _ in res["points"]["empty"]}


def test_品質管理の節は客先の指摘の扱いを節_客先レビューの指摘_に任せ_空の節には付けない():
    plan = _plan()
    notes = [x for x in pm.section_parts("quality", plan) if x[0] == "note"]
    assert notes == [("note", pm.QUALITY_FINDINGS_NOTE)] and "「客先レビューの指摘」" in pm.QUALITY_FINDINGS_NOTE
    empty = pm.section_parts("quality", {"management": {}})
    assert not [x for x in empty if x[0] == "note"] and empty[-1][0] == "empty"


def test_PJ_計画書のスライドは運営の文の生成器が指紋に入る():
    pytest.importorskip("pptx")
    import gen_fingerprint as fp
    import render_slides as rs
    used = fp.reachable(Path(rs.__file__).resolve().parent, "render_slides")
    assert "def section_parts(" in used["pj_manage"]   # 変えると古くなるかは test_gen_fingerprint.py


def test_客先レビューの指摘は成果物ごとのレビュー指摘表で管理し_計画書は管理の仕方だけ():
    """オーナー指摘 111（2026-12-20）: 課題管理と同じ書き方で、台帳（DOC-P15）・起票 → 回答・修正 → 客先の確認 → 完了・完了の条件（残り 0 件）を書く。"""
    import diagrams as dg
    import render
    import review_sheet
    assert pm.FINDING_STATES == tuple(review_sheet.STATUSES)                      # 状態は台帳の対応ステータスと同じ
    assert pm.FINDING_COLUMNS == [c[1] for c in review_sheet.COLS]                # 記載する項目は台帳の列の見出しと同じ
    assert pm.FINDING_HEADER == [h[1] for h in review_sheet.HEAD_FIELDS]          # 上の欄も台帳と同じ（2026-12-21）
    plan = _plan()
    plan["meetings"] = [{"name": "要件定義の定例"}, {"name": "ステアリング会議"}]
    assert [r["step"] for r in pm.section_rows("findings", "flow", plan)] == ["起票", "回答・修正", "客先の確認", "完了"]
    rows = {r["_item"]: r["_text"] for r in pm.section_rows("findings", "_mledger", plan)}
    assert rows["台帳"] == "レビュー指摘表（Excel）" and rows["成果物"] == "DOC-P15" and "対応しない" in rows["状態"]
    assert rows["置き場所"] == "成果物ごとに 1 ファイル。共有の場（SharePoint。PJ のサイト）で発注元と回す"   # オーナーの決め（12-20 夜）。場の名前は文書管理の place
    assert rows["上の欄（表の上）"].startswith("対象の成果物・対象の版・起票日・レビュー日・完了日・結論・レビュー者（発注元）") and "発注元" in rows["書く側の色"]
    assert "台帳を定期に確かめ（" in rows["台帳の起票と確認"] and "レビュー指摘の集計" in rows["台帳の起票と確認"] and "リポジトリ" not in " ".join(rows.values())   # 作る側の手順は出さない
    plan2 = copy.deepcopy(plan)
    plan2["management"]["documents"] = {}   # 場の名前が無ければ「SharePoint 等」
    assert {r["_item"]: r["_text"] for r in pm.section_rows("findings", "_mledger", plan2)}["置き場所"] == \
        "成果物ごとに 1 ファイル。共有の場（SharePoint 等）で発注元と回す"
    part4 = render.body_html("docs/01-requirements/04-plan/plan.yaml", plan, part={"keys": ["management"]})
    text = re.sub(r"<[^>]+>", " ", part4)
    for t in ("客先レビューの指摘", "レビュー指摘表（Excel）", "DOC-P15", "客先の確認", "上の欄の完了日", "残り（完了・対応しない以外の指摘）が 0 件",
              "WBS とのつながり", "要件定義の定例"):
        assert t in text, t
    for t in ("GitHub", "Issues"):
        assert t not in text, t
    svg = dg.render_figure("review_flow", {"plan": plan}, doc_id="T")
    assert "台帳: レビュー指摘表（Excel）" in svg and "fig-review-flow" in svg and "④" in svg
    # 原本に書いた項目が既定に勝つ
    plan["management"]["findings"] = {"review": "毎週見る", "ledger": {"where": "共有のフォルダ"}}
    assert {r["_item"]: r["_text"] for r in pm.section_rows("findings", "_mledger", plan)}["置き場所"] == "共有のフォルダ"
    cat = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
    p4 = next(p for d in cat["documents"] if d["id"] == "DOC-P01" for p in d["parts"] if p["part"] == "4")
    assert any(f["kind"] == "review_flow" and f.get("inline") for f in p4["figures"])
    assert any(d["id"] == "DOC-P15" for d in cat["documents"])                    # 計画書が指す台帳は目録にある


def test_変更の判断者は_客先と共有する台帳にある欄だけで分ける():
    """影響の工数は客先に渡す台帳に無いので、判断者と会議体を工数では分けない。"""
    d = pm.mgmt_default("issue_change", {})
    assert [x["size"] for x in d["deciders"]] == ["日程・費用が変わらない", "日程・費用のどちらかが変わる"]
    assert "工数" not in d["review"]


def test_指摘の管理は_指摘のシートの上の欄に人ごとの工数を書き_定例で集計を見る():
    """レビューの記録は指摘のシートが兼ねる。工数は名前の左の欄に、発注元と開発側の両方が人ごとに書く。"""
    plan = _plan()
    plan["meetings"] = [{"name": "要件定義の定例"}]
    d = pm.mgmt_default("findings", plan)
    for t in ("発注元と開発側の人ごとの工数を残し", "要件定義の定例で人・所属ごとの集計", "残り（完了・対応しない以外）の件数"):
        assert t in d["review"], t
    every = str(d)
    assert "名前の左の欄" in every and "2 回目" in every
    for t in ("レビューの記録に", "「レビューの記録」", "回の結論", "1 人 × 1 回 × 1 作業"):
        assert t not in every, t
