"""tools/estimate.py（単金・作業日数・見積の前提・算出）と、spec_check の K2〜K4。"""
import html
import re
import pathlib
import sys
import textwrap

import estimate
import pytest
import spec_check
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
EST = "docs/01-requirements/04-plan/estimate.yaml"
FR = "docs/01-requirements/03-system/functional-requirements.yaml"
PLAN = "docs/01-requirements/04-plan/plan.yaml"

FR_BODY = """
items:
  - {id: FN-001, name: 受注登録, kind: 機能}
  - {id: FN-002, name: 受注の取り消し, kind: 機能}
  - {id: FN-003, name: 納品書, kind: 帳票}
  - {id: FN-004, name: 倉庫への出荷指示, kind: 外部IF}
screens:
  - {id: SC-01, name: 受注登録, functions: [FN-001]}
  - {id: SC-02, name: 受注の一覧, functions: [FN-002]}
  - {id: SC-03, name: メニュー}
"""

EST_BODY = """
# 見積もり（estimator）。この行は残る
meta: {title: 見積もり, renders_to: [{doc: DOC-P01, part: "3"}]}

method:
  day_rate: 60000
items:
  # ---- 2 要件定義 ----
  - {id: ES-01, wbs: "2.1", effort_days: 10, basis: 試し}
  - {id: ES-02, wbs: "3.1", effort_days: 20, basis: 試し}
"""

RATES = {"unit": "人月", "days_per_month": 20, "roles": [{"role": "SE", "rate": 1200000}, {"role": "PM", "rate": 1600000}]}
WORK = {"steps": estimate.STEPS, "types": [
    {"key": "設計-画面", "phase": "設計", "size": "画面", "role": "SE",
     "per_unit": {"作成": 3, "内部レビュー": 0.5, "内部指摘の修正": 0.5, "客先レビュー": 0.5, "客先指摘の修正": 0.5}},
    {"key": "設計-機能", "phase": "設計", "size": "機能", "role": "SE", "per_unit": 4},
    {"key": "基盤", "phase": "設計", "size": "式", "role": "SE", "per_unit": 10},
    {"key": "管理", "phase": "プロジェクト管理", "ratio": 0.1, "roles": {"PM": 1}},
]}


def make(tmp: pathlib.Path, files: dict[str, str]) -> pathlib.Path:
    (tmp / "project.yaml").write_text("project: {business: main}\n", encoding="utf-8")
    (tmp / "docs").mkdir(parents=True, exist_ok=True)
    (tmp / "docs/documents.yaml").write_text((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    for rel, body in files.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body).lstrip(), encoding="utf-8")
    return tmp


def run(root: pathlib.Path, *args: str, monkeypatch=None) -> int:
    monkeypatch.setattr(sys, "argv", ["estimate.py", "--root", str(root), *args])
    return estimate.main()


def est_of(root: pathlib.Path) -> dict:
    return yaml.safe_load((root / EST).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 規模と算出
def test_規模は画面一覧と機能要件の種類から数える():
    c = estimate.count_sizes(yaml.safe_load(FR_BODY))
    assert {k: v[0] for k, v in c.items()} == {"画面": 3, "機能": 2, "帳票": 1, "外部IF": 1, "データ": 0}
    assert c["画面"][1] == "画面一覧"


def test_算出は_規模_x_単位あたりの日数_x_単金_管理は比率():
    est = {"rates": RATES, "work_days": WORK,
           "scope_basis": {"sizes": [{"unit": "画面", "count": 3}, {"unit": "機能", "count": 2, "override": 5, "reason": "試し"}]}}
    res = estimate.calc(est)
    rows = {r["key"]: r for r in res["rows"]}
    assert rows["設計-画面"]["days"] == pytest.approx(15)          # 3 画面 × 5 日
    assert rows["設計-画面"]["steps"]["作成"] == pytest.approx(9)  # L6 ごとにも数える
    assert rows["設計-機能"]["days"] == pytest.approx(20)          # 上書きの 5 機能 × 4 日
    assert rows["基盤"]["days"] == pytest.approx(10)               # 式は規模に依らない
    assert rows["管理"]["days"] == pytest.approx(4.5)              # (15 + 20 + 10) × 0.1
    assert rows["設計-画面"]["amount"] == 15 * 60000               # 1,200,000 円／人月 ÷ 20 人日
    assert rows["管理"]["amount"] == round(4.5 * 80000)
    assert res["days"] == pytest.approx(49.5)
    assert res["problems"] == []
    assert res["by_role"]["SE"]["months"] == pytest.approx(45 / 20)


def test_単金が人日なら割らない_単金の無い役割は算出できないと出す():
    est = {"rates": {"unit": "人日", "roles": [{"role": "SE", "rate": 50000}]},
           "work_days": {"types": [{"key": "a", "phase": "設計", "size": "式", "per_unit": 2, "roles": {"SE": 0.5, "PG": 0.5}}]},
           "scope_basis": {"sizes": []}}
    res = estimate.calc(est)
    assert res["rows"][0]["amount"] == 50000          # SE の 1 日分だけ
    assert any("PG" in p for p in res["problems"])


# ---------------------------------------------------------------- 原本の書き換え
def test_節の書き換えは他の節とコメントを崩さず_無い節は_meta_の直後に足す(tmp_path):
    root = make(tmp_path, {EST: EST_BODY})
    estimate.write_sections(root / EST, {"rates": RATES})
    text = (root / EST).read_text(encoding="utf-8")
    assert "# 見積もり（estimator）。この行は残る" in text and "# ---- 2 要件定義 ----" in text
    assert text.index("rates:") < text.index("method:")
    estimate.write_sections(root / EST, {"rates": {**RATES, "days_per_month": 21}})
    d = est_of(root)
    assert d["rates"]["days_per_month"] == 21 and text.count("rates:") == 1
    assert [i["id"] for i in d["items"]] == ["ES-01", "ES-02"]


def test_CLI_初期化_単金_作業日数_前提_算出_差(tmp_path, monkeypatch, capsys):
    root = make(tmp_path, {EST: EST_BODY, FR: FR_BODY})
    assert run(root, "init", monkeypatch=monkeypatch) == 0
    d = est_of(root)
    assert d["rates"]["unit"] == "人月" and d["work_days"]["types"]
    assert "架空" in d["work_days"]["basis"]
    sizes = {s["unit"]: s for s in d["scope_basis"]["sizes"]}
    assert sizes["画面"]["count"] == 3 and sizes["移行データ"]["count"] == "TBD"
    assert "変更管理台帳" in d["scope_basis"]["change_note"] and "追加の費用" in d["scope_basis"]["change_note"]

    assert run(root, "rates", "set", "SE", "1300000", "--basis", "DC-011", monkeypatch=monkeypatch) == 0
    assert run(root, "rates", "set", "保守", "1200000", monkeypatch=monkeypatch) == 0
    roles = {r["role"]: r for r in est_of(root)["rates"]["roles"]}
    assert roles["SE"] == {"role": "SE", "rate": 1300000, "basis": "DC-011"} and roles["保守"]["rate"] == 1200000

    assert run(root, "days", "set", "基本設計-画面", "--step", "作成=4", monkeypatch=monkeypatch) == 0
    t = next(x for x in est_of(root)["work_days"]["types"] if x["key"] == "基本設計-画面")
    assert t["per_unit"]["作成"] == 4 and list(t["per_unit"]) == estimate.STEPS
    with pytest.raises(SystemExit):
        run(root, "days", "set", "基本設計-画面", "--step", "読み合わせ=1", monkeypatch=monkeypatch)   # L6 に無い名前

    assert run(root, "sizes", "set", "移行データ", "4", "--reason", "移すデータ 4 種", monkeypatch=monkeypatch) == 0
    assert run(root, "sizes", "set", "画面", "5", "--reason", "メニューが増える見込み", monkeypatch=monkeypatch) == 0
    sizes = {s["unit"]: s for s in est_of(root)["scope_basis"]["sizes"]}
    assert sizes["移行データ"]["count"] == 4 and sizes["画面"] == {"unit": "画面", "count": 3, "from": "画面一覧", "override": 5,
                                                                "reason": "メニューが増える見込み"}

    capsys.readouterr()
    assert run(root, "calc", "--write", "--on", "2026-12-20", monkeypatch=monkeypatch) == 0
    out = capsys.readouterr().out
    assert "## 内訳（作業の種類ごと）" in out and "合計:" in out
    calc1 = est_of(root)["calculated"]
    assert calc1["calculated_on"] == "2026-12-20" and calc1["days"] > 0
    assert run(root, "sizes", "set", "画面", "6", "--reason", "もう 1 つ", monkeypatch=monkeypatch) == 0
    assert run(root, "diff", monkeypatch=monkeypatch) == 0
    out = capsys.readouterr().out
    assert "前回の算出（2026-12-20）" in out and "画面: 5 → 6" in out and "いまの工数の積み上げ" in out
    assert est_of(root)["items"][0]["effort_days"] == 10   # 算出は WBS ごとの工数を書き換えない


# ---------------------------------------------------------------- 人が読む面
def test_HTML_と_Word_の節に_YAML_の項目名を出さない():
    est = {"rates": RATES, "work_days": WORK, "calculated": {"calculated_on": "2026-12-20", "days": 1, "amount": 2, "by_phase": []},
           "scope_basis": {"sizes": [{"unit": "画面", "count": 3, "from": "画面一覧"}], "change_note": estimate.CHANGE_NOTE}}
    text = "".join(estimate.section_html(k, est[k], est, html.escape) for k in estimate.HTML_KEYS)
    for word in ("scope_basis", "per_unit", "work_days", "rates", "change_note", "days_per_month", "ratio", "calculated"):
        assert word not in text
    assert "画面 3 の規模を前提とする" in text and "変更管理台帳" in text and "他の作業の日数の 10%" in text
    word = estimate.section_parts("work_days", est["work_days"], est, compact=True)
    assert len(word[-1][1]) <= 6   # Word の表は 6 列まで（多いと 1 件ずつの表になる）


# ---------------------------------------------------------------- spec_check K2〜K4
def kmsgs(root, code, release=None, level=None):
    return [i["msg"] for i in spec_check.run(root, release, False).items if i["code"] == code and (level is None or i["level"] == level)]


def write_est(root, **sections):
    estimate.write_sections(root / EST, sections)


def test_K2_単金の無い役割はエラー(tmp_path):
    root = make(tmp_path, {EST: EST_BODY, FR: FR_BODY})
    write_est(root, rates={"unit": "人月", "roles": [{"role": "SE", "rate": 1}]}, work_days=WORK,
              scope_basis={"sizes": [{"unit": "画面", "count": 3}, {"unit": "機能", "count": 2}], "change_note": "x"})
    assert any("役割「PM」の単金が無い" in m for m in kmsgs(root, "K2", level="error"))
    write_est(root, rates=RATES)
    assert kmsgs(root, "K2") == []


def test_K3_作業日数の無い作業の種類_前提に無い単位_WBS_と突き合わない(tmp_path):
    root = make(tmp_path, {EST: EST_BODY, FR: FR_BODY, PLAN: """
        schedule:
          - {wbs: "2", task: 要件定義}
          - {wbs: "3", task: 設計}
          - {wbs: "3.1", task: 画面の設計}
        wbs:
          items:
            - {phase: "3", task: 画面の設計書の作成, steps: [作成, 内部レビュー, 読み合わせ, {step: 客先レビュー（2 回目）}, 内部指摘の修正(2 回目)]}
            - {phase: "3", task: 会議体の運営, steps: []}
    """})
    types = WORK["types"] + [{"key": "帳票", "phase": "3", "size": "帳票", "role": "SE"},   # L1 は番号でも受ける
                             {"key": "移行", "phase": "移行", "size": "移行データ", "role": "SE", "per_unit": 1}]
    write_est(root, rates=RATES, work_days={"steps": estimate.STEPS, "types": types},
              scope_basis={"sizes": [{"unit": "画面", "count": 3}, {"unit": "機能", "count": 2}, {"unit": "外部IF", "count": 1}],
                           "change_note": "x"})
    errs = kmsgs(root, "K3", level="error")
    warns = kmsgs(root, "K3", level="warn")
    assert any("帳票 に作業日数（per_unit）が無い" in m for m in errs)
    assert any("規模の単位「移行データ」" in m for m in errs)
    assert any("「外部IF」を使う作業の種類が無い" in m for m in warns)
    assert any("フェーズ「移行」が WBS の L1" in m for m in warns)
    assert any("WBS の L1「要件定義」に当たる作業の種類が無い" in m for m in warns)
    assert any("WBS の L6「読み合わせ」" in m for m in warns)
    assert not any("2 回目" in m or "一括" in m for m in warns)   # 括弧書きは外す。一括（作業に分けない行）は見ない


def test_K4_前提の画面数と画面一覧の件数の食い違い_フェーズゲートではエラー(tmp_path):
    root = make(tmp_path, {EST: EST_BODY, FR: FR_BODY})
    write_est(root, rates=RATES, work_days=WORK,
              scope_basis={"sizes": [{"unit": "画面", "count": 2}, {"unit": "機能", "count": 2, "override": 4}]})
    warns = kmsgs(root, "K4", level="warn")
    assert any("画面の数 2 が、画面一覧の件数 3 と食い違う" in m for m in warns)
    assert any("手で上書きしている（4）が、理由（reason）が無い" in m for m in warns)
    assert any("変更管理台帳" in m for m in warns)           # 前提の文が無い
    assert any("画面の数 2" in m for m in kmsgs(root, "K4", "req", level="error"))
    write_est(root, scope_basis={"sizes": [{"unit": "画面", "count": 3}, {"unit": "機能", "count": 2, "override": 4, "reason": "見込み"}],
                                 "change_note": estimate.CHANGE_NOTE})
    assert kmsgs(root, "K4") == []


def test_見積の節が無い原本は_K2_K4_を見ない(tmp_path):
    root = make(tmp_path, {EST: EST_BODY, FR: FR_BODY})
    assert [i for i in spec_check.run(root, "req", False).items if i["code"] in ("K2", "K3", "K4")] == []


@pytest.mark.listing
def test_既定値はすべての役割に単金があり架空と書いてある():
    d = yaml.safe_load((ROOT / estimate.DEFAULTS).read_text(encoding="utf-8"))
    rates = {r["role"] for r in d["rates"]["roles"]}
    for t in d["work_days"]["types"]:
        assert set(estimate.role_share(t)) <= rates, t["key"]
        if "per_unit" in t and isinstance(t["per_unit"], dict):
            assert set(t["per_unit"]) <= set(estimate.STEPS), t["key"]
    assert "架空" in d["work_days"]["basis"]
    assert all("架空" in r["basis"] for r in d["rates"]["roles"])


# ---------------------------------------------------------------- 客先向けの要約と社内用の見積内訳（オーナー指摘 2026-12-20・決定 96）
PLAN_BODY = """
schedule:
  - {wbs: "2", task: 要件定義}
  - {wbs: "3", task: 設計}
  - {wbs: "9", task: プロジェクト管理}
"""


def test_客先向けの見積は工程ごとの金額と前提だけ_人日と単金を出さない():
    est = {"rates": RATES, "work_days": WORK, "method": {"day_rate": 60000, "common_assumptions": ["保守は含めない", "画面は 3 つ"],
                                                         "internal_notes": ["SE の単価は 1,200,000 円"]},
           "items": [{"id": "ES-01", "wbs": "2.1", "effort_days": 10}, {"id": "ES-02", "wbs": "3.1", "effort_days": 20},
                     {"id": "ES-03", "wbs": "3.2", "effort_days": "TBD"}],
           "scope_basis": {"sizes": [{"unit": "画面", "count": 3}], "change_note": estimate.CHANGE_NOTE}}
    plan = yaml.safe_load(PLAN_BODY)
    for k in ("rates", "work_days", "calculated", "items", "reserves", "gap_reasons"):
        assert estimate.customer_parts(k, est.get(k), est, plan) == []         # 社内だけの節は出さない
    assert estimate.customer_parts("costs", [], est, plan) is None             # 費用はほかの組み立てに任せる
    parts = estimate.customer_parts("method", est["method"], est, plan)
    head, rows = next((p[1], p[2]) for p in parts if p[0] == "table")
    assert head[:2] == ["工程", "金額（千円）"]                                 # 金額は千円。升は数だけ
    amounts = {r[0]: r[1] for r in rows}
    assert (amounts["要件定義"], amounts["設計"], amounts["合計（税抜）"]) == ("600", "1,200", "1,800")   # 設計は 20 人日 × 60,000
    assert sum(r["amount"] or 0 for r in estimate.plan_by_phase(est, plan)) == 1_800_000      # 円の計算は変えない（千円にするのは表示だけ）
    text = estimate.parts_html(parts, html.escape)
    assert "金額（千円）" in text
    assert "1 件" in text                                                       # 金額が未定の作業
    assert "人日" not in text and "60,000" not in text and "単価" not in text   # 人日と 1 人日の単価を出さない
    assert "SE の単価" not in text and "保守は含めない" in text and "見積に含めないもの" in text


def test_人の作業の費用は単価と数量を消して金額だけ_クラウドの費用はそのまま():
    costs = [{"id": "CT-01", "item": "保守", "unit_price": 1200000, "quantity": 2, "unit": "人月"},
             {"id": "CT-02", "item": "サーバ", "unit_price": 90000, "quantity": 2, "unit": "台", "amount": 180000}]
    m = estimate.mask_costs(costs)
    assert m[0] == {"id": "CT-01", "item": "保守", "amount": 2400000}
    assert m[1] == costs[1] and "unit_price" in costs[0]                       # 原本は変えない


def test_社内用の内訳は計画値と算出を工程でそろえ_差の理由と予備費の積みを持つ():
    est = {"rates": RATES, "work_days": WORK, "method": {"day_rate": 60000},
           "scope_basis": {"sizes": [{"unit": "画面", "count": 3}, {"unit": "機能", "count": 2}]},
           "items": [{"id": "ES-01", "wbs": "3.1", "effort_days": 40}, {"id": "ES-02", "wbs": "9", "effort_days": 10}],
           "gap_reasons": [{"phase": "設計", "reason": "上からの見積"}, {"phase": "全体", "reason": "全体の理由"}],
           "reserves": [{"name": "予備費", "kind": "予備費", "ratio": 0.05}, {"name": "手戻り", "kind": "リスク", "amount": 100000, "risks": ["RK-01"]}]}
    m = estimate.internal_model(est, yaml.safe_load(PLAN_BODY))
    g = {x["no"]: x for x in m["gap"]}
    assert g["3"]["plan_days"] == 40 and g["3"]["calc_days"] == 3 * 5 + 2 * 4 + 10   # 算出のフェーズ「設計」を WBS の 3 にそろえる
    assert g["3"]["reason"] == "上からの見積" and m["gap_total_reason"] == "全体の理由"
    assert g["9"]["calc_days"] == pytest.approx(3.3)                             # プロジェクト管理（比率）も番号にそろう
    assert m["plan_amount"] == 50 * 60000
    assert [(r["how"], r["amount"]) for r in m["reserves"]] == [("開発の金額の 5%", 150000), ("金額で置く", 100000)]


def test_K5_客先向けの文と生成物に単金が出ていればエラー_社内向けのファイルは見ない(tmp_path):
    root = make(tmp_path, {EST: EST_BODY, FR: FR_BODY})
    write_est(root, rates=RATES)
    raw = (root / EST).read_text(encoding="utf-8").replace(
        "  day_rate: 60000\n", "  day_rate: 60000\n  common_assumptions: [\"SE は 1,200,000 円\", \"保守は含めない\"]\n"
                               "  internal_notes: [\"PM は 1,600,000 円・単金は社内\"]\n")
    (root / EST).write_text(raw, encoding="utf-8")
    out = root / "deliverables/10-PJ管理/DOC-P01_PJ計画書"
    out.mkdir(parents=True)
    (out / "DOC-P01_PJ計画書.html").write_text("<p>1 人日あたり 60,000 円</p>", encoding="utf-8")
    (out / "_DOC-P90_見積内訳_社内用.html").write_text("<p>単金 1,600,000 円</p>", encoding="utf-8")
    (root / "deliverables/_incoming").mkdir()
    (root / "deliverables/_incoming/x.html").write_text("単金", encoding="utf-8")
    items = [i for i in spec_check.run(root, None, False).items if i["code"] == "K5"]
    where = {i["where"] for i in items}
    assert all(i["level"] == "error" for i in items)
    assert any("common_assumptions[0]" in i["msg"] and "1,200,000" in i["msg"] for i in items)
    assert not any(i["msg"].startswith("method.internal_notes") for i in items)  # 社内だけの前提は見ない
    assert "deliverables/10-PJ管理/DOC-P01_PJ計画書/DOC-P01_PJ計画書.html" in where
    assert not any("_DOC-P90" in w or "_incoming" in w for w in where)
    (out / "DOC-P01_PJ計画書.html").write_text("<p>開発の金額 1,800,000 円</p>", encoding="utf-8")
    (root / EST).write_text(raw.replace("SE は 1,200,000 円", "SE の体制は 4 名"), encoding="utf-8")
    assert [i for i in spec_check.run(root, None, False).items if i["code"] == "K5"] == []


def test_K5_客先にも出している費用の数と同じ単金は数えない():
    est = {"rates": {"unit": "人日", "roles": [{"role": "SE", "rate": 80000}]},
           "costs": [{"id": "CT-07", "unit_price": 80000, "quantity": 1, "unit": "式", "amount": 80000}]}
    assert 80000 in estimate.rate_values(est)
    assert estimate.rate_hits("検証の環境 80,000 円", {80000}) == ["80,000"]   # 数だけでは見分けられない（spec_check が費用の数を除く）


# 単金の数は書き方を変えても見つける（backlog 493）。単金 1,600,000 円に対する書き方
RATE_FORMS = [
    "1,600,000 円", "1600000円", "1,600,000", "１，６００，０００円", "１６０００００円", "1， 600， 000 円", "1 600 000 円", "¥1,600,000", "￥1,600,000",
    "160 万円", "160万円", "１６０万円", "１６０　万円", "160 万", "PM の単価は 160 万", "160.0 万円", "1,600 千円", "1,600千円", "１，６００千円",
    "1.6 百万円", "1.6百万円", "0.016 億円", "160 万 0 円", "百六十万円", "百六十万", "一六〇万円", "壱百六拾万円", "一、六〇〇、〇〇〇円", "百六十 万円",
    "150〜160 万円", "160〜180 万円", "160・130 万円", "160\u200b万円", "1,600,000&nbsp;円", "160&#19975;円",
    # 後ろに月・人・時間が続いても単金（数える物の名詞が直に続くときだけ除く）
    "160万 月額", "160 万 人月", "160万 時間外込み", "百六十万人", "160万 本人希望", "160（万円）", "1,600K 円", "1.6M 円", "160 萬円", "1,600,000 人月",
]
NOT_RATE = [
    "3,160 万円", "1160 万円", "160 万 5,000 円", "1 億 160 万円", "16 万円", "1,600 万円", "1,600 円", "160 円", "1.60 万円", "二百六十万円",
    "160 万件の受注", "160万行", "約 160 万 明細", "160 万錠", "160 万ケース", "1,600,000 件", "11,600,000 円", "1,600,000,000 円", "160 万画素",
]


@pytest.mark.parametrize("form", RATE_FORMS)
def test_K5_単金は_万円_千円_全角_漢数字_空白入りの書き方でも見つける(form):
    assert estimate.rate_hits(f"体制の PM は {form} で見積る", {1600000}) == ["1,600,000"]


@pytest.mark.parametrize("form", NOT_RATE)
def test_K5_単金と違う金額と_金額でない数は_単金と読まない(form):
    assert estimate.rate_hits(f"体制の費用は {form} で見積る", {1600000}) == []


def test_K5_隣の文の数とくっつけて読まない():
    assert estimate.rate_hits("PM の単価は 160 万 12 最初に覚える言葉", {1600000}) == ["1,600,000"]


def test_K5_端数のある単金も_万円と千円の書き方で見つける():
    assert estimate.rate_hits("1 人日は 6 万 5,000 円", {65000}) == ["65,000"]
    assert estimate.rate_hits("1 人日は 6.5 万円（六万五千円）", {65000}) == ["65,000"]
    assert estimate.rate_hits("1 人日は 47.5 千円", {47500}) == ["47,500"]


def test_K5_単金の言い方は_全角と空白の違いがあっても見つける():
    assert estimate.rate_hits("1人日あたりの費用", set()) == ["1 人日あたり"]
    assert estimate.rate_hits("単価（円/人日）", set()) == ["単価（円／人日）"]
    assert estimate.rate_hits("手順が簡単 金額は別紙", set()) == []            # 語の切れ目をまたいで読まない


def test_K5_客先向けの原本の文の万円の書き方も止める(tmp_path):
    root = make(tmp_path, {EST: EST_BODY, FR: FR_BODY})
    write_est(root, rates=RATES)
    raw = (root / EST).read_text(encoding="utf-8").replace(
        "  day_rate: 60000\n", "  day_rate: 60000\n  common_assumptions: [\"SE は １２０万円\"]\n")
    (root / EST).write_text(raw, encoding="utf-8")
    assert ["1,200,000" in i["msg"] for i in spec_check.run(root, None, False).items if i["code"] == "K5"] == [True]


def test_社内用の見積内訳は_名前が_で始まり_成果物一覧に出さず_trace_に載せる(tmp_path):
    import render
    root = make(tmp_path, {EST: EST_BODY, FR: FR_BODY, PLAN: PLAN_BODY})
    rates = {"unit": "人月", "days_per_month": 20, "roles": [{"role": "SE", "rate": 1300000}, {"role": "PM", "rate": 1600000}]}
    write_est(root, rates=rates, work_days=WORK,
              scope_basis={"sizes": [{"unit": "画面", "count": 3}, {"unit": "機能", "count": 2}], "change_note": estimate.CHANGE_NOTE})
    with (root / EST).open("a", encoding="utf-8") as f:   # 差の理由は人が書く節（estimate.py は書かない）
        f.write("gap_reasons:\n  - {phase: 設計, reason: 上からの見積}\n")
    out = root / "deliverables"
    render.render(root, out, today="2026-12-20", office_fit="off")
    names = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    assert "10-PJ管理/DOC-P90_見積内訳_社内用/_DOC-P90_見積内訳_社内用.pptx" in names and not any(n.startswith("10-PJ管理/DOC-P90_見積内訳_社内用/DOC-P90") for n in names)
    idx = (out / "index.html").read_text(encoding="utf-8")
    assert "DOC-P90" not in idx and "見積内訳" not in idx
    assert "DOC-P90" in (out / "_trace.html").read_text(encoding="utf-8")
    p01 = re.sub(r"<[^>]+>", " ", (out / "10-PJ管理/DOC-P01_PJ計画書/DOC-P01_PJ計画書.html").read_text(encoding="utf-8"))
    assert "1,300,000" not in p01 and "1,600,000" not in p01 and "60,000" not in p01 and "単金" not in p01 and "人日" not in p01
    assert [i for i in spec_check.run(root, None, False).items if i["code"] == "K5"] == []
    from pptx import Presentation
    deck = Presentation(str(out / "10-PJ管理/DOC-P90_見積内訳_社内用/_DOC-P90_見積内訳_社内用.pptx"))
    text = " ".join(sh.text_frame.text if sh.has_text_frame else " ".join(c.text for r in sh.table.rows for c in r.cells) if sh.has_table else ""
                    for s in deck.slides for sh in s.shapes)
    assert "社内用" in text and "1,300,000" in text and "上からの見積" in text and "予備費・リスクの積み" in text
    import build_pages
    assert build_pages.INTERNAL(str(out / "10-PJ管理/DOC-P90_見積内訳_社内用"), ["_DOC-P90_見積内訳_社内用.pptx", "DOC-P01_PJ計画書.html"]) == {"_DOC-P90_見積内訳_社内用.pptx"}


# ---------------------------------------------------------------- 人ごとの集計（指摘 141）
PERSON_PLAN = {"schedule": [{"wbs": "2", "label": "要件定義"}, {"wbs": "3", "label": "設計"}], "wbs": {"reviewer": "SH-01", "items": [
    {"phase": "2", "deliverable": "a", "person": "SH-10", "effort": 11, "steps": [{"step": "作成", "effort": 10}, {"step": "内部レビュー"}]},
    {"phase": "3", "deliverable": "b", "person": "SE1", "effort": 10, "steps": []},
    {"phase": "3", "deliverable": "c", "by": "開発チーム", "effort": 5, "steps": []},
    {"phase": "3", "deliverable": "d"},
]}}


def _est(**kw):
    return {"rates": RATES, "work_days": WORK, "members": [{"person": "SH-10", "role": "PM"}], **kw}


def test_人月は_0_5_の単位で_金額は千円の単位で切り上げる():
    assert estimate.round_up(0.5, 0.5) == 0.5 and estimate.round_up(0.51, 0.5) == 1.0 and estimate.round_up(1.0, 0.5) == 1.0
    assert estimate.round_up(1200001, 1000) == 1201000


def test_人ごとに集め_担当の無い分は役割ごとの未割当にして止めない():
    res = estimate.by_person(_est(work_days={"types": []}), PERSON_PLAN)   # 規模の算出が無い → 残りは足さない
    rows = {r["person"]: r for r in res["rows"]}
    # SH-10 は作成 10 人日だけ（内部レビューは reviewer の SH-01）。役割は members の PM
    assert rows["SH-10"]["days"] == 10 and rows["SH-10"]["role"] == "PM" and rows["SH-10"]["months"] == 0.5
    assert rows["SH-10"]["amount"] == 800000
    assert rows["SH-01"]["days"] == 1 and rows["SH-01"]["months"] == 0.5
    assert rows["SE1"]["role"] == "SE" and rows["SE1"]["amount"] == 600000
    assert rows["未割当（SE）"]["days"] == 5
    assert res["source"] == "wbs" and any("未割当" in w for w in res["warnings"])
    assert res["months"] == 2.0 and res["days"] == 26
    assert "3 / 4 行（75%）" in res["coverage"]
    text = estimate.show_by_person(res)
    assert "人日の出どころ" in text and "人ごとの合計（WBS の effort）" in text and "参考（規模の算出" in text


def test_契約を工程で分ける案件は人と契約ごとに切り上げる():
    plan = {**PERSON_PLAN, "wbs": {"items": [
        {"phase": "2", "person": "SE1", "effort": 1, "steps": []}, {"phase": "3", "person": "SE1", "effort": 1, "steps": []}]}}
    assert estimate.by_person(_est(), plan)["months"] == 0.5
    split = estimate.by_person(_est(contracts=[{"name": "要件", "phases": ["2"]}, {"name": "設計", "phases": ["設計"]}]), plan)
    assert [r["contract"] for r in split["rows"]] == ["要件", "設計"] and split["months"] == 1.0


def test_WBS_に人日が無ければ規模の算出を未割当にして見積は出る():
    est = _est(scope_basis={"sizes": [{"unit": "画面", "count": 4}, {"unit": "機能", "count": 2}]})
    res = estimate.by_person(est, {"wbs": {"items": [{"phase": "3", "deliverable": "x"}]}})
    assert res["source"] == "calc" and {r["person"] for r in res["rows"]} == {"未割当（SE）", "未割当（PM）"}
    assert res["amount"] > 0


def test_人の単金は客先向けに出さない数に入る():
    values = estimate.rate_values(_est(members=[{"person": "SH-10", "role": "PM", "rate": 1700000}]))
    assert {1700000, 85000} <= values
    assert estimate.customer_parts("members", [], _est()) == []


def test_発注元の人は数えず_客先レビューは行の担当に寄せる():
    plan = {"wbs": {"approver": "SH-07", "items": [{"phase": "2", "person": "SH-10", "effort": 6, "steps": ["作成", "客先レビュー"]}]}}
    rows = {r["person"]: r["days"] for r in estimate.by_person(_est(), plan, {"SH-07"})["rows"]}
    assert rows == {"SH-10": 6}


def test_WBS_の人日が規模の算出と_3_割を超えて違えば知らせる():
    est = _est(scope_basis={"sizes": [{"unit": "画面", "count": 4}]})
    days = estimate.by_person(est, {})["calc"]["days"]
    plan = lambda d: {"wbs": {"items": [{"phase": "3", "person": "SE1", "effort": d, "steps": []}]}}
    near, far = estimate.by_person(est, plan(days * 1.25)), estimate.by_person(est, plan(days * 0.5))
    assert not any("±30%" in w for w in near["warnings"]) and any("±30%" in w for w in far["warnings"])
    assert near["coverage"] is None and far["rows"][0]["source"] == "wbs"


def _part(effort, person="SE1", extra=()):
    return {"schedule": [{"wbs": "3", "label": "設計"}], "wbs": {"items": [{"phase": "3", "person": person, "effort": effort, "steps": []}, *extra,
                              {"phase": "3", "deliverable": "effort の無い行"}]}}


def test_effort_が一部の行だけなら役割ごとの規模の算出の残りを未割当に足す():
    est = _est(scope_basis={"sizes": [{"unit": "画面", "count": 4}]})   # 規模の算出: SE 30・PM 3 人日
    res = estimate.by_person(est, _part(12))
    rows = {r["person"]: r for r in res["rows"]}
    assert rows["SE1"]["source"] == "wbs" and rows["未割当（SE）"]["source"] == "rest" and rows["未割当（SE）"]["days"] == 18
    assert rows["未割当（PM）"]["days"] == 3 and res["days"] == res["calc"]["days"] == 33 and res["source"] == "mix"
    text = estimate.show_by_person(res)
    assert "規模の算出の残り" in text and "うち WBS の effort 12 人日" in text
    over = estimate.by_person(est, _part(40))
    assert over["days"] == 43 and any("設計の SE 40 人日（算出 30）" in w for w in over["warnings"])
    # 担当の無い effort と残りは 1 行にまとめ、切り上げは 1 回
    merged = estimate.by_person(est, _part(12, extra=[{"phase": "3", "effort": 5, "steps": []}]))
    row = next(r for r in merged["rows"] if r["person"] == "未割当（SE）")
    assert row["days"] == 18 and row["source"] == "mix" and merged["days"] == 33
    assert any("担当者の無い工数が 5 人日" in w for w in merged["warnings"]) and not any("担当者の無い" in w for w in res["warnings"])


def test_残りは工程ごとに出し_ほかの工程の超過と相殺しない():
    est = _est(scope_basis={"sizes": [{"unit": "画面", "count": 4}]})   # 設計の SE 30 人日
    plan = {"schedule": [{"wbs": "2", "label": "要件定義"}, {"wbs": "3", "label": "設計"}], "wbs": {"items": [
        {"phase": "2", "person": "SE1", "effort": 30, "steps": []}, {"phase": "3", "deliverable": "effort の無い行"}]}}
    res = estimate.by_person(est, plan)
    rows = {r["person"]: r["days"] for r in res["rows"]}
    assert rows["SE1"] == 30 and rows["未割当（SE）"] == 30 and res["days"] == 63
    assert any("要件定義の SE 30 人日（算出 0）" in w for w in res["warnings"])


def test_役割不明の担当者の_effort_は知らせて_SE_に数え_SE_の残りから引く():
    est = _est(scope_basis={"sizes": [{"unit": "画面", "count": 4}]})
    res = estimate.by_person(est, _part(12, person="SH-09"))
    rows = {r["person"]: r for r in res["rows"]}
    assert rows["未割当（SE）"]["days"] == 18 and rows["SH-09"]["unknown_role"] and res["days"] == res["calc"]["days"] == 33
    assert any("役割の分からない担当者 12 人日を SE として数えた" in w and "SH-09" in w for w in res["warnings"]) and "役割不明（SE の単価）" in estimate.show_by_person(res)


PLAN_STEPS = """
wbs:
  steps: [作成, 内部レビュー, 内部指摘の修正, 客先レビュー, 客先指摘の修正]
  items:
    - {deliverable: 方式の検討, steps: [現地の確認, {step: 客先レビュー（2 回目）}]}
    - {deliverable: 会議, steps: []}
"""


def test_days_set_は_WBS_の作業の名前も受け_内訳の名前の一覧に足す(tmp_path, monkeypatch):
    """検査 K3 は作業日数の内訳の名前を WBS の作業の名前にそろえるよう求めるのに、5 つの名前しか受けなかった（backlog 675）。"""
    root = make(tmp_path, {EST: EST_BODY, "docs/01-requirements/04-plan/plan.yaml": PLAN_STEPS})
    assert run(root, "days", "set", "基本設計-画面", "--step", "現地の確認=1", "--step", "作成=4", monkeypatch=monkeypatch) == 0
    work = est_of(root)["work_days"]
    t = next(x for x in work["types"] if x["key"] == "基本設計-画面")
    assert t["per_unit"] == {"作成": 4, "現地の確認": 1} and list(t["per_unit"]) == ["作成", "現地の確認"]
    assert work["steps"] == [*estimate.STEPS, "現地の確認"]
    assert run(root, "days", "set", "基本設計-画面", "--step", "内部レビュー=0.5", monkeypatch=monkeypatch) == 0
    t = next(x for x in est_of(root)["work_days"]["types"] if x["key"] == "基本設計-画面")
    assert t["per_unit"] == {"作成": 4, "内部レビュー": 0.5, "現地の確認": 1}   # 前の内訳は消えない
    with pytest.raises(SystemExit):
        run(root, "days", "set", "基本設計-画面", "--step", "読み合わせ=1", monkeypatch=monkeypatch)   # どこにも無い名前


@pytest.mark.parametrize("step", ["作成=-3", "作成=三"])
def test_days_set_は_負の日数と数でない値を_言葉で断る(tmp_path, monkeypatch, step):
    root = make(tmp_path, {EST: EST_BODY})
    with pytest.raises(SystemExit, match="0 以上の数"):
        run(root, "days", "set", "基本設計-画面", "--step", step, monkeypatch=monkeypatch)
