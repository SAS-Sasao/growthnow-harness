"""PJ 管理チーム（/pm-team）と PJ 開始前の取り決め（docs/00-project/kickoff.yaml）のシナリオ（外の輪）。

各シナリオは 前提 → 操作 → 結果 の順に書く。振る舞いの細部は単体の仕様（tests/tools/specs/kickoff.yaml）と
tests/tools/test_kickoff.py（内の輪）が持つ。backlog 116・121・124・125。
"""
import os
import pathlib
import subprocess
import sys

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


AGREED = {"status": "合意", "agreed_on": "2027-01-08", "agreed_with": "発注元の PM", "due": "2027-01-15", "inquiry": "", "reason": ""}


def agreed_project(tmp_path: pathlib.Path) -> pathlib.Path:
    """8 項目と開発方式を合意で埋めた案件（値の正はそれぞれの原本）。"""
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
    write(root, "docs/01-requirements/04-plan/plan.yaml", {
        "meetings": [{"name": "定例", "frequency": "週 1 回", "phase": "全期間", "decides_here": "進み具合と課題"}],
        "management": {"documents": {"place": [{"name": "文書の共有の場", "where": "共有のフォルダ", "how": "版ごとに置く",
                                                "notify": "提出のチケット"}]}}})
    write(root, "docs/01-requirements/02-business/stakeholders.yaml", {
        "items": [{"id": "SH-01", "role": "発注元の PM", "dept": "情報システム部", "decides": ["要件の確定"]},
                  {"id": "SH-02", "role": "開発側の PM", "name": "開発 太郎", "decides": ["進め方"]}],
        "meetings": [{"name": "定例", "purpose": "進み具合の確認", "frequency": "週 1 回", "attendees": ["SH-01", "SH-02"],
                      "minutes": "文書の共有の場"}]})
    write(root, "docs/01-requirements/04-plan/estimate.yaml", {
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
    write(root, "docs/01-requirements/04-plan/estimate.yaml", {
        "method": {"day_rate": 60000},
        "items": [{"wbs": "1", "name": "要件定義", "effort_days": 50}, {"wbs": "2", "name": "設計", "effort_days": 50}],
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
    # 結果: 目録の行は社内向けで、Pages に載せる印を持つ（載せるかは公開の範囲を見て決める）
    assert guide["audience"] == "社内" and guide.get("pages") == "出す" and guide["formats"] == ["html"]
    # 操作: 案件の原本から HTML の文書を作る
    sys.path.insert(0, str(ROOT / "tools"))
    import render
    for name in ("documents.yaml", "lists.yaml"):   # 案件の目録（案件には汎用版の目録が同期で入る）
        (root / "docs" / name).write_text((ROOT / "docs" / name).read_text(encoding="utf-8"), encoding="utf-8")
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


def fake_gh(tmp_path: pathlib.Path, visibility: str, pages_public: str) -> dict:
    """GitHub の API の答えを決めた gh（repos/{r} の visibility と repos/{r}/pages の public）。空なら答えない（失敗）。"""
    bin_ = tmp_path / f"bin-{visibility or 'none'}-{pages_public or 'none'}"
    bin_.mkdir()
    gh = bin_ / "gh"
    gh.write_text("#!/bin/sh\n"
                  'case "$*" in\n'
                  f'  *"/pages"*) [ -n "{pages_public}" ] && echo "{pages_public}" && exit 0; exit 1;;\n'
                  f'  *) [ -n "{visibility}" ] && echo "{visibility}" && exit 0; exit 1;;\n'
                  "esac\n", encoding="utf-8")
    gh.chmod(0o755)
    return dict(os.environ, PATH=f"{bin_}{os.pathsep}{os.environ['PATH']}")


def test_シナリオ9_社内向けでPagesに載せる文書はリポジトリもサイトも非公開のときだけ載る(tmp_path):
    # 前提: 取り決めを合意で埋めた案件の生成物（社内向けの PJ 運営ガイドラインと、載せない社内向けの _trace.html）
    root = agreed_project(tmp_path)
    sys.path.insert(0, str(ROOT / "tools"))
    import render
    for name in ("documents.yaml", "lists.yaml"):
        (root / "docs" / name).write_text((ROOT / "docs" / name).read_text(encoding="utf-8"), encoding="utf-8")
    out = tmp_path / "deliverables"
    render.render(root, out, today="2027-01-10")
    guide = next(p for p in out.rglob("*.html") if "PJ運営ガイドライン" in p.name).relative_to(out).as_posix()
    tool = ROOT / "tools" / "build_pages.py"

    def site(env: dict, name: str) -> pathlib.Path:
        dst = tmp_path / name
        p = subprocess.run([sys.executable, str(tool), "--main", str(out), "--out", str(dst), "--repo", "o/r"],
                           capture_output=True, text=True, env=env, timeout=120)
        assert p.returncode == 0, p.stderr
        return dst
    # 操作: 公開のリポジトリで組む → 結果: 載らない
    assert not (site(fake_gh(tmp_path, "public", "true"), "s1") / guide).exists()
    # 操作: 非公開のリポジトリでも、Pages のサイトが公開 → 結果: 載らない（非公開のリポジトリでもサイトは公開になり得る）
    assert not (site(fake_gh(tmp_path, "private", "true"), "s2") / guide).exists()
    # 操作: 公開の範囲が分からない（API が答えない）→ 結果: 載らない
    assert not (site(fake_gh(tmp_path, "", ""), "s3") / guide).exists()
    # 操作: 非公開のリポジトリで、Pages も非公開（私的な公開）→ 結果: 載る。載せる印の無い社内向けの頁は載らないまま
    s4 = site(fake_gh(tmp_path, "private", "false"), "s4")
    assert (s4 / guide).exists()
    assert not (s4 / render.TRACE).exists()
