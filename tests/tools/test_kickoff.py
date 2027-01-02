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
    doc = _agreed(cl)   # 合意した値はそのまま出る（未合意の印は KO-UT-48）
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
    rows = {r["name"]: r for r in people_sheet.meeting_rows(st, {}, _agreed(cl))}
    assert rows["定例"]["_tool"] == "オンライン会議" and rows["課題検討会"]["_tool"] == "対面"
    assert rows["定例"]["_approval"] == kickoff.approval_text(_agreed(cl))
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
    hits = kickoff.exposure(root)   # 社内の金額だけ（語が同じ行に無い）は警告。エラーは語と同じ行のとき（KO-UT-45）
    assert [(lv, c) for lv, c, _ in hits] == [("warn", "PK4.値")]
    (out / "a.html").write_text("<p>粗利率の見込み</p>", encoding="utf-8")
    assert [(lv, c) for lv, c, _ in kickoff.exposure(root)] == [("warn", "PK4.語")]
    (out / "a.html").write_text("<p>粗利率の見込みと提示 7,000,000 円</p>", encoding="utf-8")
    assert [(lv, c) for lv, c, _ in kickoff.exposure(root)] == [("error", "PK4")]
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
    ko = _agreed(cl)   # 未合意の印は KO-UT-48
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
    doc["agreements"] = {g: {**a, "status": "対象外", "reason": "この試しの案件では取り決めを使わないため"}   # 短い理由は通らない（KO-UT-41）
                         for g, a in doc["agreements"].items()}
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


# ---------------------------------------------------------------- 独立レビューの指摘（S1〜S5・F1〜F6。2026-12-25）
def _agreed(cl):
    doc = _filled(cl)
    doc["agreements"] = {g: {**a, "status": "合意", "agreed_on": "2026-12-01", "agreed_with": "発注元の PM", "due": "2027-01-15"}
                         for g, a in doc["agreements"].items()}
    return doc


@pytest.mark.parametrize("place", [
    {"name": "文書の共有の場", "where": "共有のフォルダ", "how": "版ごと", "notify": "チャット"},   # schemas.md の形
    "文書の共有の場（共有のフォルダ）",
    [{"name": "文書の共有の場", "where": "共有のフォルダ"}],
])
def test_KO_UT_33_文書の置き場所は辞書と文字と並びのどれでも読む(cl, place):
    html = kickoff.guide_html(["documents"], _agreed(cl), {"plan": {"management": {"documents": {"place": place}}}}, _esc, _table)
    assert "文書の共有の場" in html and "まだ決めていない" not in html


def test_KO_UT_34_レビュー管理の節に取り決めのレビューの期限を出す(cl):
    import pj_manage
    doc = _agreed(cl)
    doc["review"] = {"notify": "提出のチケット", "within": 5, "overdue": "期限の翌日の定例で扱いを決める"}
    parts = pj_manage.section_parts("review", {kickoff.ATTACH: doc})
    t = next(p for p in parts if p[0] == "table" and "提出の連絡" in str(p[2]))
    got = {r[0]: r[1] for r in t[2]}
    assert got == {"提出の連絡": "提出のチケット", "指摘を返す期限": "5 営業日以内", "期限を過ぎたとき": "期限の翌日の定例で扱いを決める"}
    assert not any(p[0] == "table" and "提出の連絡" in str(p[2]) for p in pj_manage.section_parts("review", {}))


# 参画者は名前で書く（前の「既定で名前を出さない」は取り消し）
ST2 = {"meta": {"names": "fictional"},
       "items": [{"id": "SH-01", "role": "発注元の PM", "side": "発注元", "dept": "情報システム部", "name": "山田 花子",
                  "decides": ["要件の確定"], "period": {"from": "2027-01", "to": "2027-06"}, "contact": "チャット"},
                 {"id": "SH-02", "role": "業務の担当", "side": "発注元", "dept": "営業部"},
                 {"id": "SH-03", "role": "開発側の PM", "side": "開発側", "dept": "開発部", "name": "Alexander Johnson-Smith",
                  "decides": ["進め方"]}]}
NAMED_DOCS = ("取り決めの原本", "ステークホルダー一覧", "PJ 計画書の体制", "会議体一覧", "レビュー記録表", "WBS の担当者", "案件概要",
              "問合せ一覧", "課題の担当")


def test_KO_UT_35_参画者は名前で書きステークホルダー一覧と体制と会議体一覧に名前が出る(tmp_path, cl):
    import people_sheet
    from openpyxl import load_workbook
    st = {**ST2, "meetings": [{"name": "定例", "attendees": ["SH-01", "SH-02", "SH-03"]}]}

    def sheet(kind):
        out = tmp_path / f"{kind}.xlsx"
        people_sheet.build(kind, {"stakeholders": st, "kickoff": _agreed(cl)}, out, TODAY)
        ws = load_workbook(out).active
        return [c.value for c in ws[1]], [[c.value for c in row] for row in ws.iter_rows(min_row=2)]
    head, rows = sheet("stakeholders")
    for col in ("名前", "所属", "部署", "役割", "決めること", "参加する期間", "連絡の手段"):
        assert col in head, col
    by = {r[head.index("役割")]: r for r in rows}
    assert by["発注元の PM"][head.index("名前")] == "山田 花子"
    assert by["発注元の PM"][head.index("参加する期間")] == "2027-01〜2027-06"
    assert by["業務の担当"][head.index("名前")] == "営業部・業務の担当（名前は未確認）"   # 分からない人は空にしない
    head, rows = sheet("meetings")
    att = rows[0][head.index("出る人")]
    assert "山田 花子" in att and "Alexander Johnson-Smith" in att and "名前は未確認" in att
    srcs = {"docs/01-requirements/04-plan/plan.yaml": {"team": [{"role": "発注元の PM", "who": "SH-01"}, {"role": "業務", "who": "SH-02"}]},
            "docs/01-requirements/02-business/stakeholders.yaml": st}
    team = kickoff.attach(dict(srcs))["docs/01-requirements/04-plan/plan.yaml"]["team"]
    assert [r.get("name") for r in team] == ["山田 花子", "営業部・業務の担当（名前は未確認）"]
    # 名前を書く文書と書かない本文の決まりは 1 か所（security.md）。ほかの決まりと担当の定義はそこを指す
    sec = (ROOT / ".claude/rules/security.md").read_text(encoding="utf-8")
    assert "## 人の名前" in sec and all(d in sec for d in NAMED_DOCS) and "メールアドレス・電話番号はどこにも書かない" in sec
    for f in [ROOT / ".claude/HARNESS.md", *sorted((ROOT / ".claude/agents").glob("*.md"))]:
        for line in f.read_text(encoding="utf-8").splitlines():
            if "個人の名前" in line:
                assert "security.md" in line, f"{f.name}: 名前の決まりを自分で書いている（security.md を指す）: {line}"
    ko8 = next(i for i in cl["items"] if i["id"] == "KO.8")
    assert "名前" in ko8["question"] and "部署" in ko8["question"]


@pytest.mark.parametrize("private,mark,err", [(False, "", True), (None, "", True), (False, "fictional", False), (True, "", False)])
def test_KO_UT_36_公開のリポジトリで架空の印の無い名前はPK6(tmp_path, cl, private, mark, err):
    root = _project(tmp_path)
    st = {**ST2, "meta": {"names": mark} if mark else {}}
    (root / "docs/01-requirements/02-business/stakeholders.yaml").write_text(yaml.safe_dump(st, allow_unicode=True), encoding="utf-8")
    res = kickoff.check(_agreed(cl), cl, root, today=TODAY, private=private)   # None は確かめられなかった（公開とみなす）
    assert (("error", "PK6") in [(lv, c) for lv, c, _ in res]) is err
    assert kickoff.repo_private(root, run=lambda *a, **k: (1, ""), env={}) is None   # gh が答えないときは分からない（CI の event は見せない）


def test_KO_UT_37_決める人と窓口に名前が無ければ警告ほかは知らせ(tmp_path, cl):
    root = _project(tmp_path)
    st = {"meta": {"names": "fictional"},
          "items": [{"id": "SH-01", "role": "発注元の PM", "dept": "情報システム部", "decides": ["要件の確定"]},
                    {"id": "SH-02", "role": "発注元の窓口", "dept": "情報システム部", "name": "P-07"},   # H13 の伏せ字
                    {"id": "SH-03", "role": "業務の担当", "dept": "営業部"}]}
    (root / "docs/01-requirements/02-business/stakeholders.yaml").write_text(yaml.safe_dump(st, allow_unicode=True), encoding="utf-8")
    res = kickoff.check(_agreed(cl), cl, root, today=TODAY)
    pk7 = {(lv, m.split(":")[0]) for lv, c, m in res if c == "PK7"}
    assert ("warn", "KO.8 発注元の PM") in pk7 and ("warn", "KO.8 発注元の窓口") in pk7 and ("info", "KO.8 業務の担当") in pk7
    assert any("伏せ字" in m for _, c, m in res if c == "PK7")


@pytest.mark.parametrize("change", [{"agreed_with": ""}, {"agreed_with": "TBD"}, {"agreed_on": ""}, {"agreed_on": "2027-02-01"},
                                    {"agreed_on": "先週"}])
def test_KO_UT_38_合意には相手と今日までの日付が要る(tmp_path, cl, change):
    root = _project(tmp_path)
    doc = _agreed(cl)
    doc["agreements"]["minutes"].update(change)
    msgs = [m for _, c, m in kickoff.check(doc, cl, root, today=TODAY) if c == "PK1"]
    assert any("議事録の承認フロー" in m and "合意" in m for m in msgs), msgs
    doc["agreements"]["minutes"].update({"agreed_with": "発注元の PM", "agreed_on": TODAY})   # 当日はよい
    assert not any("議事録の承認フロー" in m for _, c, m in kickoff.check(doc, cl, root, today=TODAY))


@pytest.mark.parametrize("status", ["未確認", "確認中"])
def test_KO_UT_39_未確認と確認中には期限が要る(tmp_path, cl, status):
    root = _project(tmp_path)
    doc = _agreed(cl)
    doc["agreements"]["review"].update({"status": status, "due": ""})
    msgs = [m for _, c, m in kickoff.check(doc, cl, root, today=TODAY) if c == "PK1"]
    assert any("成果物のレビュー期限" in m and "agreements.review.due" in m for m in msgs)
    doc["agreements"]["review"]["due"] = "2027-01-20"
    assert not any("agreements.review" in m for _, c, m in kickoff.check(doc, cl, root, today=TODAY))   # 値の未記入（KO.6）は別の指摘


@pytest.mark.parametrize("v", ["未定", "TBD", "tbd", "検討中", "-", "－", "  ", ["未定"], {"name": "TBD"}, [{"name": "-"}]])
def test_KO_UT_40_未定などの語は空と同じ(v):
    assert kickoff.filled(v) is False
    assert kickoff.filled("オンライン会議") and kickoff.filled(["課題", ""]) and kickoff.filled(5)


@pytest.mark.parametrize("reason,ok", [("なし", False), ("社内", False), ("試し", False), ("-", False),
                                       ("発注元の決まりでメールだけを使う", True)])
def test_KO_UT_41_対象外の理由は中身を見る(tmp_path, cl, reason, ok):
    root = _project(tmp_path)
    doc = _agreed(cl)
    doc["agreements"]["pm_tool"].update({"status": "対象外", "reason": reason})
    msgs = [m for _, c, m in kickoff.check(doc, cl, root, today=TODAY) if c == "PK1" and "PJ 管理ツール" in m]
    assert (not msgs) is ok, msgs


@pytest.mark.parametrize("result,ok", [("済", True), ("NG", False), ("未", False), ("", False)])
def test_KO_UT_42_アジャイルの確認は済だけを満たす(tmp_path, cl, result, ok):
    root = _project(tmp_path)
    doc = _agreed(cl)
    doc["method"] = {"choice": "アジャイル", "reason": "優先順位を毎回決めるため", "scope": "",
                     "agile_checks": [{"no": a["no"], "result": result} for a in cl["agile_checks"]]}
    assert ("PK5" not in _codes(kickoff.check(doc, cl, root, today=TODAY))) is ok


@pytest.mark.parametrize("key,v,ok", [
    ("review.within", 0, False), ("review.within", -3, False), ("review.within", 5, True), ("review.within", "提出の翌週の金曜", True),
    ("estimate.yaml:pricing.margin_rate", 20, False), ("estimate.yaml:pricing.margin_rate", 0, False),
    ("estimate.yaml:pricing.margin_rate", "20%", True), ("estimate.yaml:pricing.margin_rate", 0.2, True),
    ("estimate.yaml:pricing.cost_ratio", 70, False), ("estimate.yaml:pricing.cost_ratio", 0.7, True)])
def test_KO_UT_43_数の値の形(tmp_path, cl, key, v, ok):
    root = _project(tmp_path)
    doc = _agreed(cl)
    est = {"reserves": [{"name": "予備費", "kind": "予備費", "ratio": 0.05}], "pricing": {"margin_rate": 0.2}}
    if key.startswith("estimate.yaml:"):
        est["pricing"][key.rsplit(".", 1)[1]] = v
    else:
        doc["review"]["within"] = v
    (root / "docs/01-requirements/04-plan/estimate.yaml").write_text(yaml.safe_dump(est, allow_unicode=True), encoding="utf-8")
    item = next(i["id"] for i in cl["items"] if i["key"] == key)
    msgs = [m for _, c, m in kickoff.check(doc, cl, root, today=TODAY) if c == "PK1" and re.search(rf"{re.escape(item)}(?![\d.])", m)]
    assert (not msgs) is ok, msgs


def test_KO_UT_44_フェーズ完了の取り決めはPK1からPK6と未合意の数を見る(tmp_path, cl):
    import phase_close
    root = _project(tmp_path)
    req = PHASES["master_schedule"]["phases"][0]
    doc = _agreed(cl)
    doc["agreements"] = {g: {**a, "status": "対象外", "reason": "この試しの案件では取り決めを使わないため"} for g, a in doc["agreements"].items()}
    (root / kickoff.FILE).write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    assert phase_close.assess(root, PHASES, req)["results"]["取り決め"][0] == "満たす"
    doc["agreements"]["minutes"] = {"status": "確認中", "due": "2099-01-01", "agreed_on": "", "agreed_with": "", "inquiry": "", "reason": ""}
    (root / kickoff.FILE).write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    r, why = phase_close.assess(root, PHASES, req)["results"]["取り決め"]
    assert r == "満たさない" and "未合意" in why   # 期限の前でも、未合意が残れば満たさない
    assert "PK1〜PK6" in phase_close.CONDITIONS["取り決め"] and "未合意" in phase_close.CONDITIONS["取り決め"]


def _est_project(tmp_path):
    root = _project(tmp_path)
    (root / "docs/01-requirements/04-plan/estimate.yaml").write_text(yaml.safe_dump({
        "method": {"day_rate": 60000}, "items": [{"id": "ES-01", "wbs": "1", "effort_days": 100}],
        "reserves": [{"name": "予備費", "kind": "予備費", "ratio": 0.05}], "pricing": {"margin_rate": 0.2}},
        allow_unicode=True), encoding="utf-8")
    out = root / "deliverables" / "20-要件定義"
    out.mkdir(parents=True)
    return root, out


@pytest.mark.parametrize("body,want", [
    ("<p>粗利率を出す</p><p>与信限度額 300,000 円</p>", {("warn", "PK4.語"), ("warn", "PK4.値")}),   # 業務の語と偶然同じ金額
    ("<table><tr><td>予備費</td><td>300,000 円</td></tr></table>", {("error", "PK4")}),
    ("<p>利益率は 20% を見込む</p>", {("error", "PK4")}),
    ("<p>受注の画面を作る</p>", set()),
])
def test_KO_UT_45_語だけと値だけは警告で同じ行のときだけエラー(tmp_path, body, want):
    root, out = _est_project(tmp_path)
    (out / "DOC-R01_業務要件定義書.html").write_text(body, encoding="utf-8")
    assert {(lv, c) for lv, c, _ in kickoff.exposure(root)} == want


@pytest.mark.parametrize("body", ["<p>予備費 300 千円</p>", "<p>予備費は 30 万円</p>", "<p>マージンは 20%</p>", "<p>予備費は開発の金額の 5％</p>"])
def test_KO_UT_46_金額の単位違いと率も見る(tmp_path, body):
    root, out = _est_project(tmp_path)
    (out / "DOC-P01_PJ計画書.html").write_text(body, encoding="utf-8")
    assert ("error", "PK4") in {(lv, c) for lv, c, _ in kickoff.exposure(root)}


@pytest.mark.parametrize("name", ["DOC-R01_業務要件定義書.xlsx", "DOC-R01_業務要件定義書.pptx", "DOC-R01_業務要件定義書.docx"])
def test_読めない客先向けの生成物は_確かめていないと言ってエラーにする(tmp_path, name):
    """中を読めないのに「社内の値は無い」と合格にしない。"""
    root, out = _est_project(tmp_path)
    (out / name).write_bytes("壊れた文書".encode())
    got = kickoff.exposure(root)
    assert [(lv, c) for lv, c, _ in got] == [("error", "PK4")] and "読めない" in got[0][2]


def test_確かめの途中のメモリー不足は_合格にせず止まる(tmp_path, monkeypatch):
    import openpyxl
    root, out = _est_project(tmp_path)
    (out / "DOC-R01_業務要件定義書.xlsx").write_bytes(b"x")

    def short(*a, **k):
        raise MemoryError("足りない")
    monkeypatch.setattr(openpyxl, "load_workbook", short)
    with pytest.raises(MemoryError):
        kickoff.exposure(root)


def test_KO_UT_47_目録で社内向けの文書は名前に下線が無くても数えない(tmp_path):
    root, out = _est_project(tmp_path)
    (root / "docs/documents.yaml").write_text((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    (out / "DOC-P19_PJ運営ガイドライン.html").write_text("<p>利益率は 20% を見込む</p>", encoding="utf-8")
    assert kickoff.exposure(root) == []
    (out / "DOC-P01_PJ計画書.html").write_text("<p>利益率は 20% を見込む</p>", encoding="utf-8")
    assert [c for _, c, _ in kickoff.exposure(root)] == ["PK4"]


def test_KO_UT_48_未合意には印を付け対象外は出さない(cl):
    import pj_manage
    import people_sheet
    doc = _filled(cl)   # 状態は未確認のまま
    parts = pj_manage.section_parts("communication", {kickoff.ATTACH: doc})
    assert "未合意" in str(parts) and "課題管理の共有の場" in str(parts)
    assert "未合意" in kickoff.approval_text(doc)
    html = kickoff.guide_html(["tools"], doc, {}, _esc, _table)
    assert "未合意" in html
    doc = _agreed(cl)
    assert "未合意" not in str(pj_manage.section_parts("communication", {kickoff.ATTACH: doc}))
    doc["agreements"]["meeting_tool"].update({"status": "対象外", "reason": "会議はすべて対面で行うため"})
    doc["agreements"]["minutes"].update({"status": "対象外", "reason": "議事録は発注元の決まりの様式で書くため"})
    text = str(pj_manage.section_parts("communication", {kickoff.ATTACH: doc}))
    assert "オンライン会議" not in text and "2 営業日以内" not in text and "課題管理の共有の場" in text
    rows = people_sheet.meeting_rows({"meetings": [{"name": "定例"}]}, {}, doc)
    assert not rows[0]["_tool"] and not rows[0]["_approval"]


@pytest.mark.parametrize("body", [None, "", "- a\n- b\n", "a: [\n"])
def test_KO_UT_49_原本が無い空い並びYAMLでないときcheckは1で終わる(tmp_path, capsys, body):
    root = _project(tmp_path)
    if body is not None:
        (root / kickoff.FILE).write_text(body, encoding="utf-8")
    assert kickoff.main(["check", "--root", str(root), "--today", TODAY]) == 1
    assert "PK1" in capsys.readouterr().out


def test_KO_UT_50_見積内訳は20パーセントの書き方を読む():
    import estimate
    est = {"pricing": {"margin_rate": "20%", "cost_ratio": "70%"}}
    rows = {r["item"]: r for r in estimate.pricing_rows(est, 6000000)}
    assert rows["利益率の想定"]["value"] == "20%" and rows["原価"]["amount"] == 4200000


def test_KO_UT_51_取り決めが無ければ次にすることはPJ管理チームが先(tmp_path):
    import lead_brief as LB
    from test_lead_brief import NOW, fake, project
    root = project(tmp_path)
    text = LB.brief(root, [], fake(offline=True), NOW)
    assert "/pm-team" in text and text.index("/pm-team") < text.index("/req-team")
    kickoff.init(root)
    text = LB.brief(root, [], fake(offline=True), NOW)
    assert "取り決めを決める（/pm-team" not in text


def _choices(tool: str) -> set[str]:
    import subprocess
    import sys
    out = subprocess.run([sys.executable, str(ROOT / "tools" / f"{tool}.py"), "--help"], capture_output=True, text=True,
                         encoding="utf-8", timeout=60).stdout
    pos = out.split("positional arguments:", 1)
    m = re.search(r"\{([\w,-]+)\}", pos[1]) if len(pos) == 2 else None   # 位置の引数（サブコマンド）の選び方だけ（--release などの選び方は見ない）
    return set(m.group(1).split(",")) if m else set()


def test_KO_UT_52_Skillの手順はそのとおりに進められる():
    skill = (ROOT / ".claude/skills/pm-team/SKILL.md").read_text(encoding="utf-8")
    for tool in sorted(set(re.findall(r"tools/(\w+)\.py", skill))):
        subs = _choices(tool)
        if not subs:
            continue
        for m in re.finditer(rf"python tools/{tool}\.py(?: ([\w-]+))?", skill):   # 呼び出し（uv run python …）だけ。道具の名前を挙げた所は見ない
            assert m.group(1) in subs, f"tools/{tool}.py の後にサブコマンドが無い（{m.group(0)}。{sorted(subs)}）"
    assert "estimate.py init" in skill
    stages = {int(x) for x in re.findall(r"^\| (\d+) ", skill, re.M)}
    said = {int(x) for x in re.findall(r"段 (\d+)", skill)}
    assert stages and said <= stages, f"表に無い段: {sorted(said - stages)}"
    assert re.search(r"^#+ .*続き", skill, re.M), "続きのモードの節が無い"


def test_仕様のidが全部試験にある():
    spec = yaml.safe_load(SPEC.read_text(encoding="utf-8"))
    names = " ".join(n for n in globals() if n.startswith("test_"))
    for it in spec["items"]:
        assert it["id"].replace("-", "_") in names, f"{it['id']} の試験が無い"


# ---------------------------------------------------------------- 公開・非公開の見分けと名前の検査（独立レビュー T1）
# 公開か非公開かは CI の event（GITHUB_EVENT_PATH の repository.private）、無ければ gh（GH_TOKEN）。どちらでも分からなければエラーのまま
# （実名を公開に出したら戻せないため緩めない）。名前の検査は取り決めの検査から切り離し、参画者の表があればいつも見る
VIS = {"公開": False, "非公開": True, "分からない": None}
NAMES = {
    "実名": {"items": [{"id": "SH-01", "role": "発注元の PM", "dept": "情報システム部", "name": "山田 花子", "decides": ["要件の確定"]}]},
    "架空の印": {"meta": {"names": "fictional"},
              "items": [{"id": "SH-01", "role": "発注元の PM", "dept": "情報システム部", "name": "山田 花子", "decides": ["要件の確定"]}]},
    "名前は未確認": {"items": [{"id": "SH-01", "role": "発注元の PM", "dept": "情報システム部", "decides": ["要件の確定"]}]},
}


def _where(monkeypatch, tmp_path, ctx, vis):
    """手元・CI の PR・予定の実行の環境を作る。gh は vis を答える（分からないときは答えない）。"""
    import gh_rest
    for k in ("GITHUB_EVENT_PATH", "GITHUB_ACTIONS", "GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GH_REPO", "o/r")
    asked = []

    def fake(cmd, cwd, timeout=60):
        asked.append(cmd)
        if VIS[vis] is None:
            return (1, "HTTP 401")
        return (0, '{"visibility": "%s"}' % ("private" if VIS[vis] else "public"))
    monkeypatch.setattr(gh_rest, "sh", fake)
    if ctx != "手元":
        monkeypatch.setenv("GITHUB_ACTIONS", "true")
        ev = tmp_path / "event.json"
        if ctx == "CI の PR" and VIS[vis] is not None:
            ev.write_text('{"pull_request": {"number": 1}, "repository": {"private": %s}}' % ("true" if VIS[vis] else "false"), encoding="utf-8")
        else:   # 予定の実行の event には repository が無い（GitHub の文書で schedule の payload は Not applicable）
            ev.write_text('{"schedule": "0 0 * * *"}', encoding="utf-8")
            monkeypatch.setenv("GH_TOKEN", "x")
        monkeypatch.setenv("GITHUB_EVENT_PATH", str(ev))
    return asked


@pytest.mark.parametrize("ko", ["あり", "対象外", "無し"])
@pytest.mark.parametrize("names", list(NAMES))
@pytest.mark.parametrize("ctx", ["手元", "CI の PR", "予定の実行"])
@pytest.mark.parametrize("vis", list(VIS))
def test_KO_UT_53_実名は非公開と分かったときだけ通り_分からなければ理由と次の手つきで止まる(tmp_path, monkeypatch, cl, vis, ctx, names, ko):
    import spec_check
    root = _project(tmp_path / "p")
    (root / "docs/01-requirements/02-business/stakeholders.yaml").write_text(yaml.safe_dump(NAMES[names], allow_unicode=True), encoding="utf-8")
    if ko != "無し":
        doc = _agreed(cl)
        if ko == "対象外":
            doc["agreements"]["members"] = {"status": "対象外", "reason": "体制は別の契約書の体制表で決めるため"}
        (root / kickoff.FILE).write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    _where(monkeypatch, tmp_path, ctx, vis)
    rep = spec_check.Report()
    spec_check.check_kickoff(spec_check.Repo(root, rep), rep, None)
    pk6 = [i for i in rep.items if i["code"] == "PK6"]
    want = names == "実名" and VIS[vis] is not True
    assert bool(pk6) is want and all(i["level"] == "error" for i in pk6)
    if want and VIS[vis] is None:   # 分からなかった理由と次の手
        m = pk6[0]["msg"]
        assert "確かめられない" in m and ("GH_TOKEN" in m or "gh auth" in m)


def test_KO_UT_54_検査を呼ぶworkflowの段は全部GH_TOKENを渡す():
    found = 0
    for f in sorted((ROOT / ".github/workflows").glob("*.yml")):
        wf = yaml.safe_load(f.read_text(encoding="utf-8"))
        top = (wf.get("env") or {})
        for jn, job in (wf.get("jobs") or {}).items():
            for st in job.get("steps") or []:
                if "tools/spec_check.py" in str(st.get("run") or ""):
                    found += 1
                    env = {**top, **(job.get("env") or {}), **(st.get("env") or {})}
                    assert "GH_TOKEN" in env, f"{f.name} {jn} の段「{st.get('name')}」に GH_TOKEN が無い（公開か非公開かを聞けない）"
    assert found >= 4


def test_KO_UT_55_所属の無い人は推さずにPK7の警告(tmp_path):
    root = tmp_path
    _wst = root / "docs/01-requirements/02-business/stakeholders.yaml"
    _wst.parent.mkdir(parents=True, exist_ok=True)
    _wst.write_text(yaml.safe_dump({"meta": {"names": "fictional"}, "items": [
        {"id": "SH-01", "role": "決裁者", "name": "佐藤 一郎", "side": "発注元"},
        {"id": "SH-02", "role": "開発側の PM", "name": "鈴木 花子", "dept": "GrowthNow"}]}, allow_unicode=True), encoding="utf-8")
    got = [x for x in kickoff.name_findings(root, private=True) if "所属" in x[2]]
    assert len(got) == 1 and got[0][:2] == ("warn", "PK7.所属") and "開発側の PM" in got[0][2] and "side" in got[0][2]


def test_KO_UT_61_所属の無い人の知らせはフェーズゲートを止めず_部署と役割から推した案を出す(tmp_path):
    """前からの案件（所属の無い参画者の表）は、0.9.0 を取り込んだ後の凍結で止めず、先に知らせて埋め方を出す。"""
    import check_levels
    root = tmp_path
    _wst = root / "docs/01-requirements/02-business/stakeholders.yaml"
    _wst.parent.mkdir(parents=True, exist_ok=True)
    _wst.write_text(yaml.safe_dump({"meta": {"names": "fictional"}, "items": [
        {"id": "SH-01", "role": "決裁者", "name": "佐藤 一郎"},
        {"id": "SH-02", "role": "開発側の PM", "name": "鈴木 花子", "dept": "開発部"}]}, allow_unicode=True), encoding="utf-8")
    got = {x[2].split(":")[0]: x for x in kickoff.name_findings(root, private=True) if x[1] == "PK7.所属"}
    assert set(got) == {"KO.8 決裁者", "KO.8 開発側の PM"}, got
    assert "案: side: 発注元" in got["KO.8 決裁者"][2] and "案: side: 開発側" in got["KO.8 開発側の PM"][2]
    ent = check_levels.entry(check_levels.load_table(ROOT), "PK7.所属")
    assert ent["level"] == "低", ent   # フェーズゲートで止めない（体制図の図の下と、この知らせで埋める）



def test_内数の行の元が_表に無いか自分か内数の行なら_PK7_で書き直し方を知らせる(tmp_path):
    root = tmp_path / "p"
    d = root / "docs/01-requirements/02-business"
    d.mkdir(parents=True)
    row = lambda i, role, **more: {"id": f"SH-{i:02d}", "role": role, "side": "発注元", "count": 5, **more}
    write = lambda items: (d / "stakeholders.yaml").write_text(yaml.safe_dump({"items": items}, allow_unicode=True), encoding="utf-8")
    found = lambda: [x for x in kickoff.name_findings(root, private=True) if "part_of" in x[2]]
    write([row(1, "営業", count=80), row(2, "補充営業", part_of="SH-01")])
    assert found() == []
    write([row(1, "営業", part_of="SH-01"), row(2, "補充営業", part_of="SH-99"), row(3, "経理"), row(4, "経理の課長", part_of="SH-03"), row(5, "発送", part_of="SH-04"),
           row(6, "与信", part_of="SH-03", count=6)])
    got = found()
    assert [x[:2] for x in got] == [("warn", "PK7")] * 4 and [next(r for r in ("営業", "補充営業", "発送", "与信") if x[2].startswith(f"KO.8 {r}:")) for x in got] == ["営業", "補充営業", "発送", "与信"]
    assert all("stakeholders.yaml" in x[2] for x in got)
    write([row(1, "営業", count=80), row(2, "補充営業", part_of="SH-01", count=50), row(3, "新規営業", part_of="SH-01", count=50)])   # 1 行ずつなら収まるが、足すと元を超える
    assert [x[2].split(":")[0] for x in found()] == ["KO.8 営業"] and "100 人" in found()[0][2] and "80 人" in found()[0][2]
    write([{k: v for k, v in row(1, "営業").items() if k != "count"}, row(2, "補充営業", part_of="SH-01")])
    assert len(found()) == 1 and "人数" in found()[0][2] and "SH-01" in found()[0][2]
    write([row(1, "営業"), row(2, "補充営業", part_of=["SH-01"])])
    assert len(found()) == 1 and "1 つだけ" in found()[0][2]


def test_人数の書き方の誤りを_PK7_で知らせる(tmp_path):
    root = tmp_path / "p"
    d = root / "docs/01-requirements/02-business"
    d.mkdir(parents=True)
    (d / "stakeholders.yaml").write_text(yaml.safe_dump({"items": [
        {"id": "SH-01", "role": "営業", "side": "発注元", "count": "約 80"}, {"id": "SH-02", "role": "経理", "side": "発注元", "count": "8"},
        {"id": "SH-03", "role": "薬事", "side": "発注元", "name": "佐藤 一郎", "count": 80}, {"id": "SH-04", "role": "法務", "side": "発注元", "count": 3}]}, allow_unicode=True), encoding="utf-8")
    got = [x for x in kickoff.name_findings(root, private=True) if "count" in x[2]]
    assert [x[2].split(":")[0] for x in got] == ["KO.8 営業", "KO.8 薬事"] and all(x[:2] == ("warn", "PK7") for x in got), got


def test_KO_UT_62_所属の値が決まった_4_つの外ならPK7で書ける値を添えて知らせる(tmp_path):
    import org_layout
    root = tmp_path
    _wst = root / "docs/01-requirements/02-business/stakeholders.yaml"
    _wst.parent.mkdir(parents=True, exist_ok=True)
    _wst.write_text(yaml.safe_dump({"meta": {"names": "fictional"}, "items": [
        {"id": "SH-01", "role": "決裁者", "name": "佐藤 一郎", "side": "発注元"},
        {"id": "SH-02", "role": "設計の担当", "name": "鈴木 花子", "side": "協力会社"}]}, allow_unicode=True), encoding="utf-8")
    got = [x for x in kickoff.name_findings(root, private=True) if "協力会社" in x[2]]
    assert len(got) == 1 and got[0][:2] == ("warn", "PK7") and "SH-02" in got[0][2], got
    for v in org_layout.SIDES:
        assert v in got[0][2], (v, got[0][2])

def test_KO_UT_56_率の読み方は取り決めと見積で同じ():
    import estimate
    for v in (0.2, "0.2", "20%", "20％", 20, "x", None, True, ""):
        assert estimate.ratio(v) == kickoff.rate(v), v
    assert estimate.ratio("0.2") == 0.2 and estimate.pricing_rows({"pricing": {"margin_rate": "0.2"}}, 1000000)


@pytest.mark.parametrize("body,want", [
    ("<p>粗利率 5% 未満の受注は承認が要る</p>", {("warn", "PK4.語"), ("warn", "PK4.値")}),   # 業務の規則（予備費の率と同じ数というだけ）
    ("<p>受注の 5% を見込む</p>", {("warn", "PK4.値")}),
    ("<p>予備費は開発の金額の 5%</p>", {("error", "PK4")}),
    ("<p>粗利率は 20% を見込む</p>", {("error", "PK4")}),
])
def test_KO_UT_57_率はその率の語と並ぶときだけエラー(tmp_path, body, want):
    root, out = _est_project(tmp_path)
    (out / "DOC-R01_業務要件定義書.html").write_text(body, encoding="utf-8")
    assert {(lv, c) for lv, c, _ in kickoff.exposure(root)} == want


@pytest.mark.parametrize("contact,bad", [("taro.yamada@example.com", True), ("03-1234-5678", True), ("09012345678", True),
                                         ("会議ツール", False), ("課題管理簿", False), ("2027-01-31 から", False)])
def test_KO_UT_58_メールアドレスと電話番号はPK8のエラー(tmp_path, contact, bad):
    st = tmp_path / "docs/01-requirements/02-business/stakeholders.yaml"
    st.parent.mkdir(parents=True, exist_ok=True)
    st.write_text(yaml.safe_dump({"meta": {"names": "fictional"}, "items": [
        {"id": "SH-01", "role": "決裁者", "name": "佐藤 一郎", "side": "発注元", "contact": contact}]}, allow_unicode=True), encoding="utf-8")
    got = [x for x in kickoff.name_findings(tmp_path, private=True) if x[1] == "PK8"]
    assert bool(got) == bad and all(x[0] == "error" for x in got)
    if bad:
        assert contact not in got[0][2]   # 指摘の文に番号そのものを写さない
    ko = tmp_path / "docs/00-project/kickoff.yaml"
    ko.parent.mkdir(parents=True, exist_ok=True)
    ko.write_text(yaml.safe_dump({"tools": {"pm": {"name": f"課題管理簿（{contact}）"}}}, allow_unicode=True), encoding="utf-8")
    got = [x for x in kickoff.name_findings(tmp_path, private=True) if x[1] == "PK8"]
    assert len(got) == (2 if bad else 0)


def test_KO_UT_59_架空の印は作った一覧にも出る(tmp_path):
    import people_sheet as ps
    from openpyxl import load_workbook
    st = {"meta": {"names": "fictional"}, "items": [{"id": "SH-01", "role": "営業", "name": "佐藤 一郎", "side": "発注元"}],
          "meetings": [{"name": "定例", "attendees": ["SH-01"]}]}
    for kind, title in (("stakeholders", "ステークホルダー一覧"), ("meetings", "会議体一覧")):
        out = tmp_path / f"{kind}.xlsx"
        ps.build(kind, {"stakeholders": st, "plan": {}}, out, "2026-12-25")
        ws = load_workbook(out)[title]
        cells = " ".join(str(c.value) for row in ws.iter_rows() for c in row if c.value)
        assert "架空" in cells, kind
    st.pop("meta")
    ps.build("stakeholders", {"stakeholders": st, "plan": {}}, tmp_path / "real.xlsx", "2026-12-25")
    ws = load_workbook(tmp_path / "real.xlsx")["ステークホルダー一覧"]
    assert "架空" not in " ".join(str(c.value) for row in ws.iter_rows() for c in row if c.value)


def test_KO_UT_60_原本の説明の参画者の例は貼ると名前の検査が0件(tmp_path):
    text = (ROOT / ".claude/skills/req-docs/references/schemas.md").read_text(encoding="utf-8")
    block = text.split("\n## stakeholders.yaml\n", 1)[1].split("```yaml\n", 1)[1].split("```", 1)[0]
    doc = yaml.safe_load(block)
    assert doc["meta"]["names"] == "fictional" and doc["meta"].get("renders_to") and doc["meta"].get("title")
    st = tmp_path / "docs/01-requirements/02-business/stakeholders.yaml"
    st.parent.mkdir(parents=True, exist_ok=True)
    st.write_text(block, encoding="utf-8")
    got = [x for x in kickoff.name_findings(tmp_path, private=False) if x[0] != "info"]
    assert got == []
    ids = {it["id"] for it in doc["items"]}
    assert all(a in ids for m in doc.get("meetings") or [] for a in m.get("attendees") or [])   # 出る人は表にいる人
