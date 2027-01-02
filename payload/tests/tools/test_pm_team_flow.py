"""PJ 管理チーム（/pm-team）と PJ 開始前の取り決め（docs/00-project/kickoff.yaml）のシナリオ（外の輪）。

各シナリオは 前提 → 操作 → 結果 の順に書く。振る舞いの細部は単体の仕様（tests/tools/specs/kickoff.yaml）と
tests/tools/test_kickoff.py（内の輪）が持つ。backlog 116・121・124・125。
"""
import pathlib
import re
import subprocess
import sys
import tempfile

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "kickoff.py"
CHECKLIST = ROOT / "templates" / "checklists" / "pj-kickoff.yaml"


def run(root: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), "--root", str(root), *args],
                          capture_output=True, text=True, encoding="utf-8", timeout=120)


def project(tmp_path: pathlib.Path) -> pathlib.Path:
    """取り決めの原本がまだ無い案件（00-project だけある）。"""
    (tmp_path / "docs" / "00-project").mkdir(parents=True)
    (tmp_path / "docs" / "01-requirements" / "02-business").mkdir(parents=True)
    (tmp_path / "docs" / "01-requirements" / "04-plan").mkdir(parents=True)
    return tmp_path


def write(root: pathlib.Path, rel: str, doc: dict) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")


AGREED = {"status": "合意", "agreed_on": "2026-12-01", "agreed_with": "発注元の PM", "due": "2027-01-15", "inquiry": "", "reason": ""}
PLAN = "docs/01-requirements/04-plan/plan.yaml"
STAKE = "docs/01-requirements/02-business/stakeholders.yaml"
EST = "docs/01-requirements/04-plan/estimate.yaml"


def agreed_project(tmp_path: pathlib.Path) -> pathlib.Path:
    """8 項目と開発方式を合意で埋めた案件（値の正はそれぞれの原本）。原本の形は schemas.md のとおり
    （PJ 計画の meetings・team・management.documents.place、関係者の items・meetings、見積の reserves・pricing）。"""
    root = project(tmp_path)
    run(root, "init")
    kp = root / "docs" / "00-project" / "kickoff.yaml"
    doc = yaml.safe_load(kp.read_text(encoding="utf-8"))
    doc["agreements"] = {g: dict(AGREED) for g in doc["agreements"]}
    doc["method"] = {"choice": "ウォーターフォール", "reason": "要件を要件定義で固め、請負で費用を最初に決めるため",
                     "scope": "", "agile_checks": []}
    doc["tools"] = {"pm": {"name": "課題管理の共有の場", "use": ["課題", "宿題", "提出の連絡"], "owner": "開発側"},
                    "meeting": {"name": "オンライン会議", "note": "定例は対面と併用"}}
    doc["minutes"] = {"author": "開発側の PM", "within": "会議の翌営業日まで", "attach": "会議のチケットに添付する",
                      "approver": "発注元の PM", "approve_within": "2 営業日以内", "revise_within": "指摘の翌営業日まで",
                      "actions": "宿題は担当・期限・チケットの番号を書く"}
    doc["review"] = {"notify": "課題管理の共有の場の提出のチケット", "within": 5, "overdue": "期限の翌日に定例で扱いを決める"}
    kp.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    write(root, PLAN, {
        "meta": {"title": "PJ 計画", "renders_to": [{"doc": "DOC-P01", "part": "1"}, {"doc": "DOC-P01", "part": "4"}]},
        "team": [{"role": "発注元の PM", "who": "SH-01"}, {"role": "開発側の PM", "who": "SH-02"}],
        "meetings": [{"name": "定例", "cadence": "週 1", "members": ["SH-01", "SH-02"], "purpose": "進み具合と問合せの回答"}],
        "management": {"documents": {"place": {"name": "文書の共有の場", "where": "共有のフォルダ", "how": "版ごとに置く",
                                               "notify": "提出のチケット"}}}})
    write(root, STAKE, {
        "meta": {"title": "関係者", "renders_to": [{"doc": "DOC-R01", "part": "2"}], "names": "fictional"},   # 公開のリポジトリの試しは架空の名前と印
        "items": [{"id": "SH-01", "role": "発注元の PM", "dept": "情報システム部", "side": "発注元", "name": "発注 花子", "decides": ["要件の確定"]},
                  {"id": "SH-02", "role": "開発側の PM", "dept": "開発部", "side": "開発側", "name": "開発 太郎", "decides": ["進め方"]}],
        "meetings": [{"name": "定例", "purpose": "進み具合の確認", "frequency": "週 1 回", "attendees": ["SH-01", "SH-02"],
                      "minutes": "文書の共有の場"}]})
    write(root, EST, {
        "meta": {"title": "見積もり", "renders_to": [{"doc": "DOC-P01", "part": "3"}]},
        "reserves": [{"name": "要件の膨らみ", "kind": "リスク", "ratio": 0.05, "basis": "過去の案件の実績"}],
        "pricing": {"margin_rate": 0.2}})
    return root


def required_questions(choice: str = "") -> list[dict]:
    items = yaml.safe_load(CHECKLIST.read_text(encoding="utf-8"))["items"]
    return [i for i in items if i.get("required") and (not i.get("when") or choice in i["when"])]


def test_シナリオ1_空の見本から始めると決めていない取り決めが問いの一覧で出る(tmp_path):
    # 前提: 取り決めの原本が無い案件
    root = project(tmp_path)
    # 操作: 空の見本を置き、問いの一覧を出し、検査する
    r = run(root, "init")
    assert r.returncode == 0, r.stderr
    kickoff = root / "docs" / "00-project" / "kickoff.yaml"
    assert kickoff.exists(), "init で取り決めの原本ができる"
    q = run(root, "questions")
    c = run(root, "check")
    # 結果: 必須の問い（開発方式を決める前なのでアジャイルの問いは出ない）が全部、未決として出る
    assert q.returncode == 0, q.stderr
    for item in required_questions():
        assert item["id"] in q.stdout, f"{item['id']} の問いが一覧に無い"
    assert "KO.1.3" not in q.stdout, "開発方式を決める前にアジャイルの契約前の確認は問わない"
    # 結果: 検査は未記入を PK1 で知らせ、止める（終了コード 1）
    assert c.returncode == 1
    assert "PK1" in c.stdout
    # 結果: 空の見本は 9 つの合意の単位を全部持つ（合意の状態を書く所がある）
    doc = yaml.safe_load(kickoff.read_text(encoding="utf-8"))
    groups = yaml.safe_load(CHECKLIST.read_text(encoding="utf-8"))["groups"]
    assert set(doc["agreements"]) == set(groups)
    assert all(a["status"] == "未確認" for a in doc["agreements"].values())


def test_シナリオ2_8項目を合意で埋めると検査が0件になりPJ計画書にツールと議事録の承認の表が出る(tmp_path):
    # 前提: 8 項目と開発方式を、値の正の原本に書いて合意にした案件
    root = agreed_project(tmp_path)
    # 操作: 取り決めを検査し、PJ 計画書の元（原本の読み込み）を作る
    c = run(root, "check", "--today", "2027-01-10")
    sys.path.insert(0, str(ROOT / "tools"))
    import pj_manage
    import render
    srcs = render.sources(root)
    plan = srcs["docs/01-requirements/04-plan/plan.yaml"]
    parts = pj_manage.section_parts("communication", plan)
    # 結果: 検査は 0 件
    assert c.returncode == 0, c.stdout
    # 結果: PJ 計画書のコミュニケーションの節に、使うツールと議事録の承認の表が出る
    heads = [p[1] for p in parts if p[0] == "h"]
    assert "使うツール" in heads and "議事録の承認" in heads
    tables = [p for p in parts if p[0] == "table"]
    cells = " ".join(str(c) for t in tables for r in t[2] for c in r)
    assert "課題管理の共有の場" in cells and "オンライン会議" in cells
    assert "発注元の PM" in cells and "2 営業日以内" in cells


def test_シナリオ3_会議ツールを決めると会議体一覧の列に出て会議体の原本は1つのまま(tmp_path):
    # 前提: 取り決めで会議ツールの既定を決め、会議体の原本の 1 つにだけ別のツールを書いた案件
    root = agreed_project(tmp_path)
    st_path = root / "docs/01-requirements/02-business/stakeholders.yaml"
    st = yaml.safe_load(st_path.read_text(encoding="utf-8"))
    st["meetings"].append({"name": "課題検討会", "purpose": "重い課題を決める", "frequency": "随時", "tool": "対面"})
    st_path.write_text(yaml.safe_dump(st, allow_unicode=True, sort_keys=False), encoding="utf-8")
    # 操作: 会議体一覧の Excel を作る
    sys.path.insert(0, str(ROOT / "tools"))
    import diagrams
    import people_sheet
    from openpyxl import load_workbook
    out = tmp_path / "会議体一覧.xlsx"
    w = people_sheet.build("meetings", diagrams.load_data(root), out, "2027-01-10")
    # 結果: 会議ツールと議事録の承認の列が出る。既定は取り決めの会議ツール、会議体に書いたツールが勝つ
    assert w == []
    ws = load_workbook(out).active
    head = [c.value for c in ws[1]]
    assert "会議ツール" in head and "議事録の承認" in head
    rows = {r[0]: dict(zip(head, r)) for r in ws.iter_rows(min_row=2, values_only=True) if r[0]}
    assert rows["定例"]["会議ツール"] == "オンライン会議"
    assert rows["課題検討会"]["会議ツール"] == "対面"
    assert "発注元の PM" in str(rows["定例"]["議事録の承認"])
    # 結果: 会議体の原本は stakeholders.yaml の 1 つだけ（取り決めの原本に会議体の並びを持たない）
    kdoc = yaml.safe_load((root / "docs/00-project/kickoff.yaml").read_text(encoding="utf-8"))
    assert "meetings" not in kdoc


def priced_project(tmp_path: pathlib.Path) -> pathlib.Path:
    """合意の案件に、計画値（WBS ごとの工数 × 1 人日の単価）と利益率・リスク費を書いた見積の原本。"""
    root = agreed_project(tmp_path)
    write(root, EST, {
        "meta": {"title": "見積もり", "renders_to": [{"doc": "DOC-P01", "part": "3"}]},
        "method": {"day_rate": 60000},
        "items": [{"id": "ES-01", "wbs": "1", "effort_days": 50, "basis": "過去の実績"},
                  {"id": "ES-02", "wbs": "2", "effort_days": 50, "basis": "過去の実績"}],
        "reserves": [{"name": "要件の膨らみ", "kind": "リスク", "ratio": 0.05, "basis": "過去の案件の実績"}],
        "pricing": {"margin_rate": 0.2, "cost_ratio": 0.7}})
    return root


def test_シナリオ4_利益率とリスク費は客先向けの文書に出ず社内用の見積内訳に出て混入はPK4で止まる(tmp_path):
    # 前提: 利益率・原価の割合・リスク費を見積の原本の社内の節に書いた案件
    root = priced_project(tmp_path)
    sys.path.insert(0, str(ROOT / "tools"))
    import estimate
    est = yaml.safe_load((root / "docs/01-requirements/04-plan/estimate.yaml").read_text(encoding="utf-8"))
    # 操作: 客先向けの見積の文と、社内用の見積内訳の中身を作る
    customer = " ".join(t for _, t in estimate.customer_texts(est))
    inner = estimate.internal_model(est, {})
    # 結果: 客先向けの文に利益率は出ない。社内用の見積内訳に利益率・原価・提示額の目安と今の金額の差が出る
    assert "0.2" not in customer and "margin" not in customer
    items = {r["item"]: r for r in inner["pricing"]}
    assert items["利益率の想定"]["value"] == "20%"
    assert items["今の開発の金額（客先向け）"]["amount"] == 6000000
    assert items["原価"]["amount"] == 4200000
    assert items["提示額の目安"]["amount"] == 5625000   # (原価 420 万 + リスク費 30 万) ÷ (1 − 0.2)
    # 操作: 客先向けの文書（deliverables/ の社内向けでない生成物）に利益率を書いてしまう
    out = root / "deliverables" / "10-要件定義"
    out.mkdir(parents=True)
    (out / "PJ計画書.html").write_text("<p>利益率は 20% を見込む。予備費 300,000 円</p>", encoding="utf-8")
    c = run(root, "check", "--today", "2027-01-10")
    # 結果: PK4 で止まる（エラー）。社内向けの生成物（名前が _ で始まる）は数えない
    assert c.returncode == 1 and "PK4" in c.stdout and "エラー" in c.stdout
    (out / "PJ計画書.html").rename(out / "_見積内訳_社内用.html")
    c = run(root, "check", "--today", "2027-01-10")
    assert "PK4" not in c.stdout


def test_シナリオ5_合意の期限を過ぎた未合意の項目を知らせる(tmp_path):
    # 前提: 議事録の承認を確認中のまま、合意の期限を 1 月 9 日にした案件
    root = agreed_project(tmp_path)
    kp = root / "docs/00-project/kickoff.yaml"
    doc = yaml.safe_load(kp.read_text(encoding="utf-8"))
    doc["agreements"]["minutes"].update({"status": "確認中", "due": "2027-01-09", "inquiry": "INQ-012"})
    kp.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    # 操作: 期限の前の日と後の日に検査する
    before = run(root, "check", "--today", "2027-01-08")
    after = run(root, "check", "--today", "2027-01-10")
    # 結果: 期限の前は知らせない。過ぎたら PK2 で、単位の名前・期限・問合せの番号を出す
    assert "PK2" not in before.stdout
    assert after.returncode == 1
    line = next(x for x in after.stdout.splitlines() if "PK2" in x)
    assert "議事録の承認フロー" in line and "2027-01-09" in line and "INQ-012" in line


def test_シナリオ6_アジャイルを選ぶと契約前の確認9項目が問いに出て選んだ方式が開発計画の方針に出る(tmp_path):
    # 前提: 開発方式にアジャイルを選び、契約前の確認をまだしていない案件
    root = agreed_project(tmp_path)
    kp = root / "docs/00-project/kickoff.yaml"
    doc = yaml.safe_load(kp.read_text(encoding="utf-8"))
    doc["method"] = {"choice": "アジャイル", "reason": "発注元が優先順位を毎回決め、作りながら要件を固めるため", "scope": "",
                     "agile_checks": []}
    kp.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    # 操作: 問いの一覧を出し、検査する
    q = run(root, "questions")
    c = run(root, "check", "--today", "2027-01-10")
    # 結果: 契約前の確認の問いが出て、9 項目の空きが PK5 で出る
    assert "KO.1.3" in q.stdout
    assert c.returncode == 1 and "PK5" in c.stdout and "9 項目" in c.stdout
    # 操作: 9 項目の結果を書く
    cl = yaml.safe_load(CHECKLIST.read_text(encoding="utf-8"))
    doc["method"]["agile_checks"] = [{"no": a["no"], "result": "済", "note": ""} for a in cl["agile_checks"]]
    kp.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    c = run(root, "check", "--today", "2027-01-10")
    # 結果: PK5 は消え、PJ 計画書の開発の方針の表に選んだ方式と理由が出る
    assert "PK5" not in c.stdout and c.returncode == 0, c.stdout
    sys.path.insert(0, str(ROOT / "tools"))
    import pj_manage
    import render
    plan = render.sources(root)["docs/01-requirements/04-plan/plan.yaml"]
    t = next(p for p in pj_manage.section_parts("dev_approach", plan) if p[0] == "table")
    row = dict(zip(t[1], t[2][0]))
    assert row["項目"] == "開発方式" and row["選んだもの"] == "アジャイル" and "優先順位" in row["理由"]


def test_シナリオ7_PJ運営ガイドラインの初版は社内向けHTMLでツールと文書の置き場所と議事録の章を持つ(tmp_path):
    # 前提: 取り決めを合意で埋めた案件と、汎用版の目録
    root = agreed_project(tmp_path)
    cat = yaml.safe_load((ROOT / "docs" / "documents.yaml").read_text(encoding="utf-8"))
    guide = next(d for d in cat["documents"] if d.get("name") == "PJ 運営ガイドライン")
    # 結果: 目録の行は社内向け（Pages に出すかは案件の設定で決める。目録には印を持たない）
    assert guide["audience"] == "社内" and "pages" not in guide and guide["formats"] == ["html"]
    # 操作: 案件の原本から HTML の文書を作る
    sys.path.insert(0, str(ROOT / "tools"))
    import render
    # 案件の目録（案件には汎用版の目録が同期で入る）。一覧は同期しないので、案件の物でなく配る既定の写しを使う
    for name, src in (("documents.yaml", ROOT / "docs/documents.yaml"), ("lists.yaml", ROOT / "tests/tools/fixtures/lists.yaml")):
        (root / "docs" / name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    out = tmp_path / "out"
    render.render(root, out, today="2027-01-10")
    files = list(out.rglob("*.html"))
    page = next(p for p in files if "PJ運営ガイドライン" in p.name)
    html = page.read_text(encoding="utf-8")
    # 結果: 社内向けの名前（_ で始まる）で、ツール・文書の置き場所・会議体と議事録の章があり、値は原本から引く
    assert page.name.startswith("_")
    for chap in ("使うツール", "文書の置き場所", "会議体と議事録"):
        assert chap in html, chap
    assert "課題管理の共有の場" in html and "文書の共有の場" in html and "発注元の PM" in html
    assert "Git" in html   # 原本（Git）と共有の場のどちらが正かの線引き


SKILLS = ROOT / ".claude" / "skills"


def test_シナリオ8_初回の呼ぶ順でPJ管理チームが要件定義チームより前にありフェーズ完了のモードが台帳の確かめを呼ぶ(tmp_path):
    # 前提: 汎用版の統括の呼ぶ順と、PJ 管理チームの Skill
    order = (SKILLS / "lead" / "references" / "order.md").read_text(encoding="utf-8")
    first = next(line for line in order.splitlines() if line.startswith("| 初回 |"))
    skill = SKILLS / "pm-team" / "SKILL.md"
    # 結果: 初回は PJ 管理チームから始まり、要件定義チームより前
    assert "/pm-team" in first and first.index("/pm-team") < first.index("/req-team")
    # 結果: PJ 管理チームの Skill は、壁打ち → 取り決め → PJ 計画書とガイドライン → WBS と見積 → フェーズ完了 の段を持つ
    text = skill.read_text(encoding="utf-8")
    assert text.startswith("---\nname: pm-team\n")
    for word in ("kickoff.py questions", "kickoff.py check", "PJ 運営ガイドライン", "wbs_plan", "estimate.py", "phase_close.py check"):
        assert word in text, word
    assert "phase_close.py approve" in text and "人" in text   # 承認は人（Skill は打たない）
    # 操作: 要件定義のフェーズに、取り決めの未記入が残ったまま完了を確かめる
    sys.path.insert(0, str(ROOT / "tools"))
    import phase_close
    root = project(tmp_path)
    run(root, "init")
    plan = {"master_schedule": {"phases": [{"id": "PH-1", "name": "要件定義", "gate": "req/v1"}]}}
    write(root, "docs/01-requirements/04-plan/plan.yaml", plan)
    a = phase_close.assess(root, plan, plan["master_schedule"]["phases"][0])
    # 結果: 取り決めの条件が満たさないになる（PK1 の件数を根拠に出す）
    r, why = a["results"]["取り決め"]
    assert r == "満たさない" and "PK1" in why


# ---------------------------------------------------------------- シナリオ 9: 点検表の全項目を回す表（独立レビューの S1・S4。統括 2026-12-25）
# この表が値の行き先の仕様。点検表（templates/checklists/pj-kickoff.yaml）に項目を足したら、ここに行を足すまで落ちる。
# 行き先の符号: P01.<節のキー>（PJ 計画書の運営と開発計画の節）・P01.team（PJ 計画書の体制の表）・P19.<章のキー>（PJ 運営ガイドライン）・
# R12（ステークホルダー一覧の Excel）・R13（会議体一覧の Excel）・P90（見積内訳（社内用）の中身）
DEST_LABEL = {"P01.dev_approach": "PJ 計画書の開発の方針", "P01.communication": "PJ 計画書のコミュニケーション",
              "P01.review": "PJ 計画書のレビュー管理", "P01.team": "PJ 計画書の体制",
              "P19.method": "PJ 運営ガイドラインの開発方式と進め方", "P19.tools": "PJ 運営ガイドラインの使うツール",
              "P19.documents": "PJ 運営ガイドラインの文書の置き場所", "P19.meetings": "PJ 運営ガイドラインの会議体と議事録",
              "P19.review": "PJ 運営ガイドラインの成果物のレビュー", "R12": "ステークホルダー一覧", "R13": "会議体一覧",
              "P90": "見積内訳（社内用）"}
COMM, GUIDE_MEET = ["P01.communication", "P19.meetings"], ["P19.meetings"]
# 項目 → (入れる値, 行き先に出る文字, 行き先)
FLOW = {
    "KO.1": ("混在", "混在", ["P01.dev_approach", "P19.method"]),
    "KO.1.1": ("印-方式の理由", "印-方式の理由", ["P01.dev_approach", "P19.method"]),
    "KO.1.2": ("印-アジャイルの範囲", "印-アジャイルの範囲", ["P01.dev_approach", "P19.method"]),
    "KO.1.3": ([{"no": i, "result": "済", "note": "印-確認の記録"} for i in range(1, 10)], "印-確認の記録", ["P19.method"]),
    "KO.2": ("印-PJ管理ツール", "印-PJ管理ツール", ["P01.communication", "P19.tools"]),
    "KO.2.1": (["印-管理するもの"], "印-管理するもの", ["P01.communication", "P19.tools"]),
    "KO.2.2": ("印-ツールの環境", "印-ツールの環境", ["P01.communication", "P19.tools"]),
    "KO.3": ("印-会議ツール", "印-会議ツール", ["P01.communication", "P19.tools", "P19.meetings", "R13"]),
    "KO.4": ({"name": "印-共有の場", "where": "印-置き場所", "how": "版ごとに置く", "notify": "提出のチケット"}, "印-共有の場",
             ["P01.review", "P19.documents"]),
    "KO.5": ("印-議事録を書く人", "印-議事録を書く人", COMM),
    "KO.5.1": ("印-議事録を出す期限", "印-議事録を出す期限", COMM),
    "KO.5.2": ("印-議事録の置き方", "印-議事録の置き方", COMM),
    "KO.5.3": ("印-議事録の承認者", "印-議事録の承認者", COMM + ["R13"]),
    "KO.5.4": ("印-承認の期限", "印-承認の期限", COMM + ["R13"]),
    "KO.5.5": ("印-再提出の期限", "印-再提出の期限", COMM + ["R13"]),
    "KO.5.6": ("印-宿題の書き方", "印-宿題の書き方", COMM),
    "KO.6": ("印-提出の連絡", "印-提出の連絡", ["P01.review", "P19.review"]),
    "KO.6.1": (17, "17 営業日", ["P01.review", "P19.review"]),
    "KO.6.2": ("印-期限を過ぎた扱い", "印-期限を過ぎた扱い", ["P01.review", "P19.review"]),
    "KO.7": ([{"name": "印-会議体", "purpose": "進み具合の確認", "frequency": "週 1 回", "attendees": ["SH-01", "SH-02"]}],
             "印-会議体", ["R13", "P19.meetings"]),
    "KO.8": ([{"id": "SH-01", "role": "発注元の PM", "dept": "情報システム部", "side": "発注元", "name": "印-発注元の名前", "decides": ["要件の確定"]},
              {"id": "SH-02", "role": "開発側の PM", "dept": "開発部", "side": "開発側", "name": "開発 太郎", "decides": ["進め方"]}],
             "印-発注元の名前", ["R12", "P01.team", "R13"]),   # 参画者は名前で書く（オーナー 12-25 10:00）
    "KO.9": ([{"name": "印-リスクの積み", "kind": "リスク", "ratio": 0.05, "basis": "過去の案件の実績"}], "印-リスクの積み", ["P90"]),
    "KO.9.1": (0.23, "23%", ["P90"]),
    "KO.9.2": (0.65, "65%", ["P90"]),
}
EMPTY = ["", "未定", "TBD", "検討中", "-"]   # 値が無いのと同じに扱う語（S4）
TODAY = "2027-01-10"


def checklist() -> dict:
    return yaml.safe_load(CHECKLIST.read_text(encoding="utf-8"))


def item_of(item_id: str) -> dict:
    return next(i for i in checklist()["items"] if i["id"] == item_id)


def set_value(root: pathlib.Path, key: str, value) -> None:
    """点検表の key（kickoff.yaml の「節.項目」か「ファイル名:節.項目」）に値を書く。"""
    name, _, path = key.rpartition(":")
    rel = {"": "docs/00-project/kickoff.yaml", "plan.yaml": PLAN, "stakeholders.yaml": STAKE, "estimate.yaml": EST}[name]
    p = root / rel
    doc = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}
    cur = doc
    *head, last = path.split(".")
    for k in head:
        cur = cur.setdefault(k, {})
    cur[last] = value
    write(root, rel, doc)


_FULL: list[pathlib.Path] = []


def full_project(tmp_path: pathlib.Path) -> pathlib.Path:
    """全部の問いが当てはまる案件（混在で契約前の確認を全部済み・見積の計画値と社内の前提もある）。検査は 0 件。
    1 度だけ作り、試験ごとに写す（表の試験は数が多いので、init の起動を 1 回にする）。"""
    import shutil
    if not _FULL:
        base = pathlib.Path(tempfile.mkdtemp(prefix="pm-full-"))
        root = priced_project(base)
        set_value(root, "method.choice", "混在")
        set_value(root, "method.scope", "画面の部分")
        set_value(root, "method.agile_checks", [{"no": i, "result": "済", "note": ""} for i in range(1, 10)])
        _FULL.append(root)
    dest = tmp_path / "pj"
    shutil.copytree(_FULL[0], dest)
    return dest


def _esc(s) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;")


def _table(rows) -> str:
    return "<table>" + "".join("<tr>" + "".join(f"<td>{_esc(v)}</td>" for v in r.values()) + "</tr>" for r in rows) + "</table>"


def dest_text(root: pathlib.Path, code: str, tmp: pathlib.Path) -> str:
    """行き先の文書の、その節・章の文字（道具が作るそのままの中身）。"""
    sys.path.insert(0, str(ROOT / "tools"))
    import diagrams
    import estimate
    import kickoff
    import people
    import people_sheet
    import pj_manage
    import render
    srcs = render.sources(root)
    plan = srcs[PLAN]
    if code == "P01.team":
        old = render.PEOPLE
        render.PEOPLE = people.load(root)
        try:
            return render._body_html(PLAN, plan, False, {"keys": ["team"]})
        finally:
            render.PEOPLE = old
    if code.startswith("P01."):
        return str(pj_manage.section_parts(code[4:], plan))
    if code.startswith("P19."):
        return kickoff.guide_html([code[4:]], kickoff.load(root), diagrams.load_data(root), _esc, _table)
    if code in ("R12", "R13"):
        from openpyxl import load_workbook
        out = tmp / f"{code}.xlsx"
        people_sheet.build({"R12": "stakeholders", "R13": "meetings"}[code], diagrams.load_data(root), out, TODAY)
        return " ".join(str(c.value) for row in load_workbook(out).active.iter_rows() for c in row if c.value is not None)
    if code == "P90":
        return str(estimate.internal_model(srcs[EST], plan))
    raise AssertionError(f"行き先の符号が無い: {code}")


def test_シナリオ9_表は点検表の全部の項目を持ち合意の単位の行き先と合う():
    # 前提: 点検表と、この試験の行き先の表
    cl = checklist()
    # 結果: 点検表の全部の項目に行き先の行がある（足したら表にも足す）
    assert set(FLOW) == {i["id"] for i in cl["items"]}
    # 結果: 合意の単位の行き先（feeds。人が読む名前）は、その単位の項目の行き先を合わせたものと同じ
    for g, gd in cl["groups"].items():
        want = {DEST_LABEL[d] for i in cl["items"] if i["group"] == g for d in FLOW[i["id"]][2]}
        assert set(gd["feeds"]) == want, g


@pytest.fixture(scope="module")
def marked(tmp_path_factory):
    """全部の項目に、ほかと重ならない値（印）を入れた案件。"""
    root = full_project(tmp_path_factory.mktemp("marked"))
    for item_id, (value, _, _) in FLOW.items():
        set_value(root, item_of(item_id)["key"], value)
    return root


@pytest.mark.parametrize("item_id", list(FLOW))
def test_シナリオ9_点検表の値を入れると決めた先の全部に出る(marked, item_id, tmp_path):
    # 前提: 全部の項目に印の値を入れた案件（原本の形は schemas.md のとおり）
    _, shown, dests = FLOW[item_id]
    # 操作: 行き先の文書の節を作る
    # 結果: 決めた行き先の全部に、入れた値が出る
    for d in dests:
        assert shown in dest_text(marked, d, tmp_path), f"{item_id} の値が{DEST_LABEL[d]}に出ない"


def empty_value(item_id: str, v):
    """必須の項目を、形はそのままで中身を v にした値。"""
    return {"KO.1.3": [{"no": i, "result": v} for i in range(1, 10)],
            "KO.2.1": [v],
            "KO.4": {"name": v, "where": v, "how": v, "notify": v},
            "KO.7": [{"name": v, "frequency": v}],
            "KO.8": [{"id": "SH-01", "role": "発注元の PM", "dept": v, "side": "発注元", "decides": ["要件の確定"]}],
            "KO.9": [{"name": v, "kind": v, "ratio": v}]}.get(item_id, v)


def _check(root: pathlib.Path) -> list:
    sys.path.insert(0, str(ROOT / "tools"))
    import kickoff
    return kickoff.check(kickoff.load(root), kickoff.load_checklist(root), root, today=TODAY)


def test_シナリオ9_全部を合意で埋めた案件は検査が0件でフェーズ完了の取り決めを満たす(tmp_path):
    root = full_project(tmp_path)
    assert _check(root) == []
    assert phase_result(root)[0] == "満たす"


def phase_result(root: pathlib.Path) -> tuple:
    sys.path.insert(0, str(ROOT / "tools"))
    import phase_close
    plan = {"master_schedule": {"phases": [{"id": "PH-1", "name": "要件定義", "gate": "req/v1"}]}}
    return phase_close.assess(root, plan, plan["master_schedule"]["phases"][0])["results"]["取り決め"]


REQUIRED = [i["id"] for i in yaml.safe_load(CHECKLIST.read_text(encoding="utf-8"))["items"] if i.get("required")]
EXTRA = [("KO.6.1", 0), ("KO.6.1", -3), ("KO.7", [{}]), ("KO.2.1", [""]), ("KO.9.1", 20), ("KO.9.1", "20"), ("KO.9.1", 0),
         ("KO.1.3", [{"no": i, "result": "NG"} for i in range(1, 10)]), ("KO.1.3", [{"no": i, "result": "未"} for i in range(1, 10)])]


@pytest.mark.parametrize("item_id,v", [(i, empty_value(i, v)) for i in REQUIRED for v in EMPTY] + EXTRA)
def test_シナリオ9_必須の項目を空や未定にすると止まる(tmp_path, item_id, v):
    # 前提: 全部を合意で埋めた案件
    root = full_project(tmp_path)
    # 操作: 1 つの必須の項目を、空・未定などの語・形だけある値にして検査する
    set_value(root, item_of(item_id)["key"], v)
    res = _check(root)
    # 結果: その項目の番号を挙げて PK1（アジャイルの契約前の確認は PK5）で止まる
    assert any(c in ("PK1", "PK5") and re.search(rf"{re.escape(item_id)}(?![\d.])", m) for _, c, m in res), res


AGREEMENT_CASES = {
    "合意で相手が空": ({"status": "合意", "agreed_with": ""}, "PK1"),
    "合意で相手が未定": ({"status": "合意", "agreed_with": "未定"}, "PK1"),
    "合意で日が空": ({"status": "合意", "agreed_on": ""}, "PK1"),
    "合意で日が先": ({"status": "合意", "agreed_on": "2099-01-01"}, "PK1"),
    "合意で日が日付でない": ({"status": "合意", "agreed_on": "先週"}, "PK1"),
    "未確認で期限が無い": ({"status": "未確認", "agreed_on": "", "agreed_with": "", "due": ""}, "PK1"),
    "確認中で期限が無い": ({"status": "確認中", "due": "", "inquiry": ""}, "PK1"),
    "対象外で理由がなし": ({"status": "対象外", "reason": "なし"}, "PK1"),
    "対象外で理由が社内": ({"status": "対象外", "reason": "社内"}, "PK1"),
    "確認中で期限切れ": ({"status": "確認中", "due": "2027-01-09"}, "PK2"),
}
GROUPS = list(yaml.safe_load(CHECKLIST.read_text(encoding="utf-8"))["groups"])


@pytest.mark.parametrize("group", GROUPS)
@pytest.mark.parametrize("case", list(AGREEMENT_CASES))
def test_シナリオ9_合意の状態に中身が無いと止まりフェーズ完了の取り決めを満たさない(tmp_path, group, case):
    # 前提: 全部を合意で埋めた案件
    root = full_project(tmp_path)
    kp = root / "docs/00-project/kickoff.yaml"
    doc = yaml.safe_load(kp.read_text(encoding="utf-8"))
    change, code = AGREEMENT_CASES[case]
    # 操作: 1 つの合意の単位の状態を、相手・日付・期限・理由の中身が無い形にする
    doc["agreements"][group].update(change)
    kp.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    name = checklist()["groups"][group]["name"]
    # 結果: その単位の名前を挙げて止まり、要件定義のフェーズの完了の条件「取り決め」を満たさない
    assert any(c == code and name in m for _, c, m in _check(root)), (case, _check(root))
    assert phase_result(root)[0] == "満たさない"
