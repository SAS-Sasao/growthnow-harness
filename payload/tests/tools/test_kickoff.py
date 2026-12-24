"""tools/kickoff.py の単体の試験（内の輪）。仕様は tests/tools/specs/kickoff.yaml。"""
import pathlib
import re

import pytest
import yaml

import kickoff

ROOT = pathlib.Path(__file__).resolve().parents[2]
SPEC = pathlib.Path(__file__).with_name("specs") / "kickoff.yaml"
TODAY = "2027-01-10"


@pytest.fixture
def cl():
    return kickoff.load_checklist(ROOT)


def _project(tmp_path):
    for d in ("docs/00-project", "docs/01-requirements/02-business", "docs/01-requirements/04-plan"):
        (tmp_path / d).mkdir(parents=True, exist_ok=True)
    return tmp_path


def _codes(res):
    return [c for _, c, _ in res]


def test_KO_UT_01_空の見本は合意の単位を全部持ち状態は未確認(cl):
    doc = kickoff.blank(cl)
    assert set(doc["agreements"]) == set(cl["groups"])
    assert {a["status"] for a in doc["agreements"].values()} == {"未確認"}
    for a in doc["agreements"].values():
        assert {"agreed_on", "agreed_with", "due", "inquiry", "reason"} <= set(a)


def test_KO_UT_02_initは既にある原本を上書きしない(tmp_path, cl):
    root = _project(tmp_path)
    p = kickoff.init(root)
    p.write_text("meta: {title: 手で書いた}\n", encoding="utf-8")
    kickoff.init(root)
    assert "手で書いた" in p.read_text(encoding="utf-8")


def test_KO_UT_03_問いの一覧は未決の必須の問いを順に出しwhenの合わない問いを出さない(tmp_path, cl):
    root = _project(tmp_path)
    doc = kickoff.blank(cl)
    ids = [q["id"] for q in kickoff.questions(doc, cl, root)]
    order = [i["id"] for i in cl["items"] if i["id"] in ids]
    assert ids == order
    assert "KO.1.3" not in ids and "KO.1.2" not in ids
    doc["method"]["choice"] = "アジャイル"
    ids = [q["id"] for q in kickoff.questions(doc, cl, root)]
    assert "KO.1.3" in ids and "KO.1.2" not in ids
    doc["tools"]["pm"]["name"] = "課題管理の共有の場"
    ids = [q["id"] for q in kickoff.questions(doc, cl, root)]
    assert "KO.2" not in ids


def test_KO_UT_04_値の無い必須の問いはPK1でreleaseでエラー(tmp_path, cl):
    root = _project(tmp_path)
    doc = kickoff.blank(cl)
    res = kickoff.check(doc, cl, root, today=TODAY)
    pk1 = [(lv, m) for lv, c, m in res if c == "PK1"]
    assert pk1 and {lv for lv, _ in pk1} == {"warn"}
    assert any("KO.2" in m for _, m in pk1)
    res = kickoff.check(doc, cl, root, today=TODAY, release="req")
    assert {lv for lv, c, _ in res if c == "PK1"} == {"error"}


def test_KO_UT_05_対象外は値が無くてもよいが理由が要る(tmp_path, cl):
    root = _project(tmp_path)
    doc = kickoff.blank(cl)
    doc["agreements"]["pm_tool"]["status"] = "対象外"
    res = kickoff.check(doc, cl, root, today=TODAY)
    msgs = [m for _, c, m in res if c == "PK1"]
    assert any("PJ 管理ツール" in m and "理由" in m for m in msgs)
    assert not any(re.search(r"KO\.2\b", m) for m in msgs)
    doc["agreements"]["pm_tool"]["reason"] = "発注元の決まりでメールだけを使う"
    msgs = [m for _, c, m in kickoff.check(doc, cl, root, today=TODAY) if c == "PK1"]
    assert not any("PJ 管理ツール" in m for m in msgs)


def test_KO_UT_06_ほかの原本の値を読み原本が無ければPK3(tmp_path, cl):
    root = _project(tmp_path)
    doc = kickoff.blank(cl)
    res = kickoff.check(doc, cl, root, today=TODAY)
    pk3 = [m for _, c, m in res if c == "PK3"]
    assert any("plan.yaml" in m for m in pk3)
    (root / "docs/01-requirements/04-plan/plan.yaml").write_text(
        yaml.safe_dump({"management": {"documents": {"place": [{"name": "文書の共有の場", "where": "共有の場"}]}}},
                       allow_unicode=True), encoding="utf-8")
    assert kickoff.value(root, doc, "plan.yaml:management.documents.place")[0]["name"] == "文書の共有の場"
    res = kickoff.check(doc, cl, root, today=TODAY)
    assert not any("plan.yaml" in m for _, c, m in res if c == "PK3")
    assert not any("KO.4" in m for _, c, m in res if c == "PK1")


def _filled(cl):
    doc = kickoff.blank(cl)
    doc["tools"] = {"pm": {"name": "課題管理の共有の場", "use": ["課題", "宿題"], "owner": "開発側"},
                    "meeting": {"name": "オンライン会議", "note": ""}}
    doc["minutes"].update({"author": "開発側の PM", "within": "翌営業日まで", "attach": "会議のチケットに添付",
                           "approver": "発注元の PM", "approve_within": "2 営業日以内", "revise_within": "翌営業日まで"})
    return doc


def test_KO_UT_07_使うツールと議事録の承認の行を作る(cl):
    doc = _filled(cl)
    tools = kickoff.tool_rows(doc)
    assert [r["kind"] for r in tools] == ["PJ 管理ツール", "会議ツール"]
    assert tools[0]["name"] == "課題管理の共有の場" and "課題" in tools[0]["use"]
    mins = kickoff.minutes_rows(doc)
    got = {r["item"]: r["rule"] for r in mins}
    assert got["承認者"] == "発注元の PM" and got["承認の期限"] == "2 営業日以内" and got["書く人"] == "開発側の PM"
    assert kickoff.tool_rows(kickoff.blank(cl)) == [] and kickoff.minutes_rows(kickoff.blank(cl)) == []


def test_KO_UT_08_取り決めがあればPJ計画の原本に添える(tmp_path, cl):
    import render
    root = _project(tmp_path)
    plan = root / "docs/01-requirements/04-plan/plan.yaml"
    plan.write_text("meetings: []\n", encoding="utf-8")
    assert kickoff.ATTACH not in render.sources(root)["docs/01-requirements/04-plan/plan.yaml"]
    (root / kickoff.FILE).write_text(yaml.safe_dump(_filled(cl), allow_unicode=True), encoding="utf-8")
    got = render.sources(root)["docs/01-requirements/04-plan/plan.yaml"]
    assert got[kickoff.ATTACH]["tools"]["pm"]["name"] == "課題管理の共有の場"


def test_KO_UT_09_コミュニケーションの節に使うツールと議事録の承認の表(cl):
    import pj_manage
    plan = {"meetings": [{"name": "定例"}]}
    before = pj_manage.section_parts("communication", plan)
    assert not any(p[0] == "h" and p[1] in ("使うツール", "議事録の承認") for p in before)
    parts = pj_manage.section_parts("communication", {**plan, kickoff.ATTACH: _filled(cl)})
    heads = [p[1] for p in parts if p[0] == "h"]
    assert heads.index("使うツール") < heads.index("議事録の承認")
    t = next(p for p in parts if p[0] == "table" and "課題管理の共有の場" in str(p[2]))
    assert t[1][:2] == ["区分", "ツール"]


def test_KO_UT_10_決めることのある参画者に名前も部署も無ければPK1(tmp_path, cl):
    root = _project(tmp_path)
    st = root / "docs/01-requirements/02-business/stakeholders.yaml"
    st.write_text(yaml.safe_dump({"items": [{"id": "SH-01", "role": "発注元の PM", "decides": ["要件の確定"]},
                                            {"id": "SH-02", "role": "利用者", "decides": []}]}, allow_unicode=True),
                  encoding="utf-8")
    msgs = [m for _, c, m in kickoff.check(kickoff.blank(cl), cl, root, today=TODAY) if c == "PK1"]
    assert any("発注元の PM" in m and "名前" in m for m in msgs)
    assert not any("利用者" in m for m in msgs)
    st.write_text(yaml.safe_dump({"items": [{"id": "SH-01", "role": "発注元の PM", "dept": "情報システム部",
                                             "decides": ["要件の確定"]}]}, allow_unicode=True), encoding="utf-8")
    msgs = [m for _, c, m in kickoff.check(kickoff.blank(cl), cl, root, today=TODAY) if c == "PK1"]
    assert not any("発注元の PM" in m for m in msgs)


def test_KO_UT_11_PJ計画書のHTMLは添えた取り決めを汎用の表で出さない(cl):
    import render
    html = render._body_html("docs/01-requirements/04-plan/plan.yaml", {"meetings": [{"name": "定例"}], kickoff.ATTACH: _filled(cl)},
                             False, None)
    assert kickoff.ATTACH not in html and "課題管理の共有の場" not in html


def test_KO_UT_12_会議ツールは会議体の原本が勝ち無ければ既定(cl):
    import people_sheet
    st = {"meetings": [{"name": "定例"}, {"name": "課題検討会", "tool": "対面"}]}
    rows = {r["name"]: r for r in people_sheet.meeting_rows(st, {}, _filled(cl))}
    assert rows["定例"]["_tool"] == "オンライン会議" and rows["課題検討会"]["_tool"] == "対面"
    assert rows["定例"]["_approval"] == kickoff.approval_text(_filled(cl))
    assert "発注元の PM" in rows["定例"]["_approval"] and "2 営業日以内" in rows["定例"]["_approval"]


def test_KO_UT_13_取り決めが無ければ会議ツールの列を出さない():
    import people_sheet
    rows = people_sheet.meeting_rows({"meetings": [{"name": "定例"}]}, {})
    cols = [c[1] for c in people_sheet.columns("meetings", rows)]
    assert "会議ツール" not in cols and "議事録の承認" not in cols


EST = {"method": {"day_rate": 50000}, "items": [{"wbs": "1", "effort_days": 100}],
       "reserves": [{"name": "予備", "kind": "予備費", "amount": 250000}], "pricing": {"margin_rate": 0.25}}


def test_KO_UT_14_pricingは社内の節():
    import estimate
    assert "pricing" in estimate.INTERNAL_KEYS
    est = {**EST, "pricing": {"margin_rate": 0.25, "note": "利益は 25% を見込む"}}
    assert not any("利益" in t for _, t in estimate.customer_texts(est))


def test_KO_UT_15_利益の行は提示額の目安と差を出す():
    import estimate
    rows = {r["item"]: r for r in estimate.pricing_rows(EST, 5000000)}
    assert rows["原価"]["amount"] == 5000000   # 原価の割合が無いときは開発の金額
    assert rows["予備費・リスクの積み"]["amount"] == 250000
    assert rows["提示額の目安"]["amount"] == 7000000   # (500 万 + 25 万) ÷ 0.75
    assert rows["差（目安 − 今の金額）"]["amount"] == 2000000
    assert rows["今の金額での利益"]["amount"] == -250000
    assert estimate.pricing_rows({k: v for k, v in EST.items() if k != "pricing"}, 5000000) == []


def test_KO_UT_16_客先向けの生成物の利益率と社内の金額はPK4(tmp_path, cl):
    root = _project(tmp_path)
    (root / "docs/01-requirements/04-plan/estimate.yaml").write_text(yaml.safe_dump(EST, allow_unicode=True), encoding="utf-8")
    out = root / "deliverables"
    out.mkdir()
    (out / "a.html").write_text("<p>この案件の提示は 7,000,000 円</p>", encoding="utf-8")
    hits = kickoff.exposure(root)
    assert hits and all(lv == "error" and c == "PK4" for lv, c, _ in hits)
    (out / "a.html").write_text("<p>粗利率の見込み</p>", encoding="utf-8")
    assert [c for _, c, _ in kickoff.exposure(root)] == ["PK4"]
    (out / "a.html").rename(out / "_社内.html")
    assert kickoff.exposure(root) == []


def test_KO_UT_17_合意の期限を過ぎた未合意はPK2(tmp_path, cl):
    root = _project(tmp_path)
    doc = kickoff.blank(cl)
    doc["agreements"]["review"].update({"status": "確認中", "due": "2027-01-09", "inquiry": "INQ-003"})
    doc["agreements"]["minutes"].update({"status": "未確認", "due": "2027-01-10"})
    doc["agreements"]["pm_tool"].update({"status": "合意", "due": "2027-01-01"})
    pk2 = [m for _, c, m in kickoff.check(doc, cl, root, today=TODAY) if c == "PK2"]
    assert len(pk2) == 1 and "成果物のレビュー期限" in pk2[0] and "2027-01-09" in pk2[0] and "INQ-003" in pk2[0]
    assert {lv for lv, c, _ in kickoff.check(doc, cl, root, today=TODAY, release="req") if c == "PK2"} == {"error"}


def test_KO_UT_18_合意の期限が日付でなければPK1(tmp_path, cl):
    root = _project(tmp_path)
    doc = kickoff.blank(cl)
    doc["agreements"]["review"]["due"] = "来週"
    msgs = [m for _, c, m in kickoff.check(doc, cl, root, today=TODAY) if c == "PK1"]
    assert any("成果物のレビュー期限" in m and "日付" in m for m in msgs)


def test_KO_UT_19_アジャイルの契約前の確認の空きはPK5(tmp_path, cl):
    root = _project(tmp_path)
    doc = kickoff.blank(cl)
    doc["method"].update({"choice": "混在", "reason": "理由", "scope": "画面",
                          "agile_checks": [{"no": n, "result": "済"} for n in range(1, 8)] + [{"no": 8, "result": ""}]})
    res = kickoff.check(doc, cl, root, today=TODAY)
    pk5 = [m for _, c, m in res if c == "PK5"]
    assert len(pk5) == 1 and "8" in pk5[0] and "9" in pk5[0] and "ユーザ（発注元）の体制" in pk5[0]
    assert not any("KO.1.3" in m for _, c, m in res if c == "PK1")
    doc["method"]["choice"] = "ウォーターフォール"
    assert not [c for _, c, _ in kickoff.check(doc, cl, root, today=TODAY) if c == "PK5"]


def test_KO_UT_20_開発の方針の表の先頭に開発方式の行(cl):
    import pj_manage
    ko = kickoff.blank(cl)
    ko["method"].update({"choice": "ウォーターフォール", "reason": "要件を先に固める"})
    plan = {"development": {"approach": {"items": [{"item": "テスト", "choice": "テスト駆動"}]}}, kickoff.ATTACH: ko}
    rows = pj_manage.section_rows("dev_approach", "items", plan)
    assert [r["item"] for r in rows] == ["開発方式", "テスト"] and rows[0]["choice"] == "ウォーターフォール"
    plan["development"]["approach"]["items"].insert(0, {"item": "開発方式", "choice": "アジャイル"})
    rows = pj_manage.section_rows("dev_approach", "items", plan)
    assert [r["choice"] for r in rows if r["item"] == "開発方式"] == ["アジャイル"]


def test_KO_UT_21_開発方式の値は3つのどれか(tmp_path, cl):
    root = _project(tmp_path)
    doc = kickoff.blank(cl)
    doc["method"]["choice"] = "スクラム"
    msgs = [m for _, c, m in kickoff.check(doc, cl, root, today=TODAY) if c == "PK1"]
    assert any("開発方式" in m and "ウォーターフォール" in m for m in msgs)


def _esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;")


def _table(rows):
    return "<table>" + "".join("<tr>" + "".join(f"<td>{_esc(v)}</td>" for v in r.values()) + "</tr>" for r in rows) + "</table>"


DATA = {"plan": {"management": {"documents": {"place": [{"name": "文書の共有の場", "where": "共有のフォルダ", "how": "版ごと"}]}}},
        "stakeholders": {"meetings": [{"name": "定例", "frequency": "週 1 回", "tool": "対面"}]}}


def test_KO_UT_22_ガイドラインの章を作り決めていない章はそう書く(cl):
    assert [k for k, _ in kickoff.CHAPTERS] == ["method", "tools", "documents", "meetings", "review", "agreements"]
    html = kickoff.guide_html(["tools"], _filled(cl), DATA, _esc, _table)
    assert "課題管理の共有の場" in html and "オンライン会議" in html
    empty = kickoff.guide_html(["tools"], kickoff.blank(cl), {}, _esc, _table)
    assert "まだ決めていない" in empty


def test_KO_UT_23_文書の置き場所はPJ計画を引きGitとの線引きを書く(cl):
    html = kickoff.guide_html(["documents"], _filled(cl), DATA, _esc, _table)
    assert "文書の共有の場" in html and "Git" in html and "原本" in html


def test_KO_UT_24_会議体と議事録は会議体と議事録の承認を並べる(cl):
    html = kickoff.guide_html(["meetings"], _filled(cl), DATA, _esc, _table)
    assert "定例" in html and "対面" in html and "発注元の PM" in html and "2 営業日以内" in html


def test_KO_UT_25_文書のHTMLで取り決めは汎用の表でなくガイドラインの章(cl):
    import render
    html = render._body_html(kickoff.FILE, _filled(cl), False, {"keys": ["tools"]})
    assert "課題管理の共有の場" in html and "PJ 管理ツール" in html and "議事録" not in html   # 章の keys の章だけ


def test_KO_UT_26_目録のPJ運営ガイドラインは社内向けで関連の図の線を持つ():
    cat = yaml.safe_load((ROOT / "docs" / "documents.yaml").read_text(encoding="utf-8"))
    d = next(x for x in cat["documents"] if x.get("name") == "PJ 運営ガイドライン")
    assert d["audience"] == "社内" and "pages" not in d   # Pages に出す仕組みは案件の設定（統括の決め 12-25）
    assert d.get("map") is False   # 社内向けの文書は位置づけの図の箱にしない（test_docstruct）。引き継ぎの線は feeds に書いて残す
    assert {f["to"] for f in d["feeds"]} == {"DOC-P01", "DOC-R13"} and all(f.get("what") for f in d["feeds"])
    assert [p["keys"] for p in d["parts"]] == [[k] for k, _ in kickoff.CHAPTERS]
    assert all(p["expects"] == [kickoff.FILE] for p in d["parts"])


PHASES = {"master_schedule": {"phases": [{"id": "PH-1", "name": "要件定義", "gate": "req/v1"},
                                         {"id": "PH-2", "name": "基本設計", "gate": "spec/v1"}]}}


def test_KO_UT_27_取り決めの条件は要件定義のフェーズにだけ(cl):
    import phase_close
    _, conds = phase_close._new_rows(PHASES, set())
    got = {(c["phase"], c["check"]) for c in conds}
    assert ("PH-1", "取り決め") in got and ("PH-2", "取り決め") not in got


def test_KO_UT_28_取り決めの条件はPK1の件数で決まる(tmp_path, cl):
    import phase_close
    root = _project(tmp_path)
    req, design = PHASES["master_schedule"]["phases"]
    kickoff.init(root)
    r, why = phase_close.assess(root, PHASES, req)["results"]["取り決め"]
    assert r == "満たさない" and "PK1" in why
    doc = _filled(cl)
    doc["agreements"] = {g: {**a, "status": "対象外", "reason": "試し"} for g, a in doc["agreements"].items()}
    (root / kickoff.FILE).write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    r, why = phase_close.assess(root, PHASES, req)["results"]["取り決め"]
    assert r == "満たす", why
    assert "取り決め" not in phase_close.assess(root, PHASES, design)["results"]


def test_KO_UT_29_入口の範囲にPJ管理までがあり初回の先頭がPJ管理チーム():
    lead = ROOT / ".claude/skills/lead/references"
    qa = (lead / "qa.md").read_text(encoding="utf-8")
    q2 = next(x for x in qa.splitlines() if x.startswith("| Q2 |"))
    assert "PJ 管理まで" in q2
    assert "--until pm|req" in (ROOT / ".claude/skills/pj/SKILL.md").read_text(encoding="utf-8")
    first = next(x for x in (lead / "order.md").read_text(encoding="utf-8").splitlines() if x.startswith("| 初回 |"))
    assert first.split("|")[2].strip().startswith("`/pm-team`")


def test_KO_UT_30_取り決めの原本が無ければ条件は対象外(tmp_path):
    import phase_close
    root = _project(tmp_path)
    r, why = phase_close.assess(root, PHASES, PHASES["master_schedule"]["phases"][0])["results"]["取り決め"]
    assert r == "対象外" and kickoff.FILE in why


def test_KO_UT_31_スライドの運営の枚もPJ計画に取り決めを添えて読む(tmp_path, cl):
    import render_slides
    root = _project(tmp_path)
    sec = {"source": "docs/01-requirements/04-plan/plan.yaml", "part": "communication"}
    (root / "docs/01-requirements/04-plan").mkdir(parents=True, exist_ok=True)
    (root / sec["source"]).write_text("meetings: []\n", encoding="utf-8")
    assert kickoff.ATTACH not in render_slides.manage_source(root, sec)
    (root / kickoff.FILE).parent.mkdir(parents=True, exist_ok=True)
    (root / kickoff.FILE).write_text(yaml.safe_dump(_filled(cl), allow_unicode=True), encoding="utf-8")
    src = render_slides.manage_source(root, sec)
    assert src[kickoff.ATTACH]["tools"]["pm"]["name"] and "meetings" in src


def test_KO_UT_32_コミュニケーションの枚の題の数は連絡と報告の行だけ(cl):
    import render_slides
    plan = {"management": {"communication": {"channels": [{"what": "週報", "means": "メール", "to": "発注元の PM", "when": "毎週"}]}},
            kickoff.ATTACH: _filled(cl)}
    tables = [("使うツール", ["区分"], [["PJ 管理ツール"], ["会議ツール"]]), ("議事録の承認", ["項目"], [["a"], ["b"], ["c"]]),
              ("連絡と報告", ["何を"], [["週報"]])]
    assert render_slides.title_count("communication", plan, tables) == 1
    assert render_slides.title_count("communication", {kickoff.ATTACH: _filled(cl)}, tables[:2]) == 0
    assert render_slides.title_count("configuration", {}, [("x", ["a"], [["1"], ["2"]])]) == 2


def test_仕様のidが全部試験にある():
    spec = yaml.safe_load(SPEC.read_text(encoding="utf-8"))
    names = " ".join(n for n in globals() if n.startswith("test_"))
    for it in spec["items"]:
        assert it["id"].replace("-", "_") in names, f"{it['id']} の試験が無い"
