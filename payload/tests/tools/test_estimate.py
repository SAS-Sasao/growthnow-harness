"""tools/estimate.py（単金・作業日数・見積の前提・算出）と、spec_check の K2〜K4。"""
import html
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
  - {id: FN-001, name: 受注の登録, kind: 機能}
  - {id: FN-002, name: 受注の取り消し, kind: 機能}
  - {id: FN-003, name: 納品書, kind: 帳票}
  - {id: FN-004, name: 倉庫への出荷の指示, kind: 外部IF}
screens:
  - {id: SC-01, name: 受注の登録, functions: [FN-001]}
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
    assert rows["設計-画面"]["steps"]["作成"] == pytest.approx(9)  # L5 ごとにも数える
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

    assert run(root, "days", "set", "設計-画面", "--step", "作成=4", monkeypatch=monkeypatch) == 0
    t = next(x for x in est_of(root)["work_days"]["types"] if x["key"] == "設計-画面")
    assert t["per_unit"]["作成"] == 4 and list(t["per_unit"]) == estimate.STEPS
    with pytest.raises(SystemExit):
        run(root, "days", "set", "設計-画面", "--step", "読み合わせ=1", monkeypatch=monkeypatch)   # L5 に無い名前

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
    assert any("WBS の L5「読み合わせ」" in m for m in warns)
    assert not any("2 回目" in m or "一括" in m for m in warns)   # 括弧書きは外す。一括（L5 に分けない行）は見ない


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


def test_既定値はすべての役割に単金があり架空と書いてある():
    d = yaml.safe_load((ROOT / estimate.DEFAULTS).read_text(encoding="utf-8"))
    rates = {r["role"] for r in d["rates"]["roles"]}
    for t in d["work_days"]["types"]:
        assert set(estimate.role_share(t)) <= rates, t["key"]
        if "per_unit" in t and isinstance(t["per_unit"], dict):
            assert set(t["per_unit"]) <= set(estimate.STEPS), t["key"]
    assert "架空" in d["work_days"]["basis"]
    assert all("架空" in r["basis"] for r in d["rates"]["roles"])
