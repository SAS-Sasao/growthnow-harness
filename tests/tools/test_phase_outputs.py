"""成果物に出るフェーズの並びが原本と同じであること（オーナー 2026-12-25「フェーズの単位の切り出しができていない個所ありそうだ」）。

PJ 計画書の開発計画の工程の表（大日程が無いときの既定）・目録から作る WBS の行の工程・成果物定義書の承認する会議体の引き方が、
フェーズの原本（tools/wbs_phases.py の load_phases）の順と名前で出る。原本を変えれば一緒に変わる。
"""
import deliverable_spec as DS
import pj_manage
import pytest
import wbs_catalog
import wbs_phases as P
import wbs_plan as W


def _names():
    return P.targets(P.load_phases())


def test_開発計画の工程の表の既定は原本のフェーズの順():
    got = [r["stage"] for r in pj_manage.dev_default("stages", {})["items"]]
    names = _names()
    assert got == [n for n in names if n in got]
    assert {"要件定義", "基本設計", "詳細設計", "内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト", "移行"} <= set(got)


def test_開発計画の工程の表は内部結合と外部結合で中身を分ける():
    inner, outer = pj_manage._stage_row("内部結合テスト"), pj_manage._stage_row("外部結合テスト")
    assert inner["work"] != outer["work"]
    assert "内部" in inner["work"] and "外部のシステム" in outer["work"]
    assert "内部結合テスト" in outer["entry"] and "外部結合テスト" in pj_manage._stage_row("総合テスト")["entry"]
    assert "発注元" in pj_manage._stage_row("受入テスト")["work"]


def test_目録から作る行の工程と成果物定義書の承認の引き方は同じ表():
    assert wbs_catalog.KIND_OF_STAGE == DS.KIND_OF_STAGE
    assert set(wbs_catalog.KIND_OF_STAGE.values()) <= set(_names())


@pytest.mark.listing
def test_承認する会議体は原本の工程の名前と_PJ_管理で引け_目録の文書の工程はどれも引ける():
    import yaml
    names = _names()
    assert not set(DS.PHASE_WORDS) & set(names), "原本にある工程は原本の名前で引く（PHASE_WORDS は原本に無い工程だけ）"
    got = DS.phase_approvers({"phases": [{"name": n, "approver": f"{n}の会議"} for n in [*names, "PJ 管理"]]})
    assert got == {**{n: f"{n}の会議" for n in names}, "PJ管理": "PJ 管理の会議"}
    cat = yaml.safe_load((P.ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
    docs = [d for d in cat["documents"] if not DS.crossing(d)]
    lost = [(d["id"], d.get("wbs_phase") or d.get("stage")) for d in docs if not DS.approver({**d, "approver": None}, got)]
    assert docs and not lost, f"工程の名前が原本に無く、承認する会議体を引けない文書: {lost}"


def test_工程の表の名前はどれも原本にある():
    names = set(_names())
    assert set(W.KINDS) <= names


# ---------------------------------------------------------------- 見積の工程（独立レビュー F6）
OLD_TOTALS = {"設計-画面": 5.0, "設計-機能": 5.0, "設計-帳票": 3.0, "設計-外部IF": 8.0, "設計-データ": 2.5, "設計-基盤": 30.0,
              "テスト-画面": 3.0, "テスト-機能": 5.0, "テスト-帳票": 2.0, "テスト-外部IF": 10.0, "テスト-受入の支え": 20.0}


def _defaults():
    import estimate
    return estimate.defaults(P.ROOT)


def test_見積の既定の作業は原本のフェーズの単位で_束ねの名前を使わない():
    phases = P.load_phases()
    types = _defaults()["work_days"]["types"]
    bundled = [t["key"] for t in types if len(P.match(t.get("phase"), phases)) > 1]
    assert not bundled, f"束ねたフェーズの名前の作業: {bundled}"
    got = {t["phase"] for t in types}
    assert {"基本設計", "詳細設計", "内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト"} <= got, got


def test_見積の既定の作業を分けても_前の作業の日数の合計は変わらない():
    import estimate
    types = _defaults()["work_days"]["types"]
    for old, total in OLD_TOTALS.items():
        parts = [t for t in types if t.get("split_from") == old]
        assert parts, f"{old} を分けた作業が無い"
        assert round(sum(estimate.per_unit(t)[0] for t in parts), 3) == total, old


def test_切り直すと_見積の束ねた既定の作業も原本のフェーズに分け_日数は変わらない(tmp_path):
    import estimate
    import yaml
    from test_render import make
    from test_wbs_phases import PLAN
    d = _defaults()
    old_types = [
        {"key": "設計-画面", "name": "画面の設計", "phase": "設計", "size": "画面",
         "per_unit": {"作成": 3.0, "内部レビュー": 0.5, "内部指摘の修正": 0.5, "客先レビュー": 0.5, "客先指摘の修正": 0.5}, "role": "SE"},
        {"key": "テスト-機能", "name": "機能のテスト", "phase": "テスト", "size": "機能",
         "per_unit": {"作成": 3.0, "内部レビュー": 0.5, "内部指摘の修正": 0.5, "客先レビュー": 0.5, "客先指摘の修正": 0.5}, "roles": {"SE": 0.6, "プログラマ": 0.4}},
        {"key": "設計-帳票", "name": "帳票の設計", "phase": "設計", "size": "帳票", "per_unit": 9.0, "role": "SE"},   # 人が直した作業
    ]
    lines = ["meta: {title: 見積}", "scope_basis:", "  sizes:", "    - {unit: 画面, count: 10}", "    - {unit: 機能, count: 20}",
             "    - {unit: 帳票, count: 2}", "rates:", "  unit: 人月", "  days_per_month: 20", "  roles:",
             *[f"    - {yaml.safe_dump(r, allow_unicode=True, default_flow_style=True, width=10**6).strip()}" for r in d["rates"]["roles"]],
             "work_days:", "  types:", *[f"    - {yaml.safe_dump(t, allow_unicode=True, default_flow_style=True, sort_keys=False, width=10**6).strip()}" for t in old_types]]
    root = make(tmp_path, {"docs/01-requirements/04-plan/plan.yaml": PLAN, "docs/01-requirements/04-plan/estimate.yaml": "\n".join(lines) + "\n"})
    path = root / "docs/01-requirements/04-plan/estimate.yaml"
    before = estimate.calc(estimate.load(path))
    assert P.run(root, True) == 0
    after = estimate.calc(estimate.load(path))
    assert round(after["days"], 3) == round(before["days"], 3)
    phases = {r["phase"] for r in after["rows"]}
    assert "設計" in phases   # 人が直した作業は分けない（知らせる）
    assert {"基本設計", "詳細設計", "内部結合テスト", "総合テスト"} <= phases and "テスト" not in phases, phases


# ---------------------------------------------------------------- 客先が読む文（独立レビュー F8）
def test_全体テスト計画書の文は原本の段で書き_内部の言い方を出さない():
    import yaml
    cl = yaml.safe_load((P.ROOT / "templates/checklists/test-plan.yaml").read_text(encoding="utf-8"))
    shown = [str(x.get(k) or "") for x in cl.get("items") or [] if isinstance(x, dict) for k in ("chapter", "name")]
    assert shown and not [x for x in shown if "原本" in x], "客先が読む記載事項の名前に内部の言い方（原本）を出さない"
    cat = yaml.safe_load((P.ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
    t01 = next(d for d in cat["documents"] if d.get("id") == "DOC-T01")
    text = yaml.safe_dump(t01, allow_unicode=True)
    assert "内部結合" in t01["summary"] and "外部結合" in t01["summary"], t01["summary"]
    assert "単体・結合・総合" not in text


def test_切り直しは_見積の前回の算出の控えを書き換えず_作業の行だけを分ける(tmp_path):
    """前回の算出の控え（calculated.by_type）にも同じ key の 1 行の行がある。控えは estimate.py calc が書く所で、切り直しは触らない
    （試しの案件の写しで、控えの行が分けた作業に置き換わり、作業の行が残った）。"""
    import estimate
    from test_render import make
    from test_wbs_phases import PLAN
    d = _defaults()
    est = "\n".join([
        "meta: {title: 見積}",
        "scope_basis:", "  sizes:", "    - {unit: 画面, count: 10}",
        "calculated:", "  calculated_on: '2026-12-20'", "  days: 50.0", "  by_type:",
        "    - {key: 設計-画面, days: 50.0, amount: 3000000}",
        "rates:", "  unit: 人月", "  days_per_month: 20", "  roles:",
        *[f"    - {{role: {r['role']}, rate: {r['rate']}}}" for r in d["rates"]["roles"]],
        "work_days:", "  types:",
        "    - {key: 設計-画面, name: 画面の設計, phase: 設計, size: 画面, per_unit: {作成: 3.0, 内部レビュー: 0.5, 内部指摘の修正: 0.5, 客先レビュー: 0.5, 客先指摘の修正: 0.5}, role: SE}",
    ]) + "\n"
    root = make(tmp_path, {"docs/01-requirements/04-plan/plan.yaml": PLAN, "docs/01-requirements/04-plan/estimate.yaml": est})
    path = root / "docs/01-requirements/04-plan/estimate.yaml"
    assert P.run(root, True) == 0
    got = estimate.load(path)
    assert got["calculated"]["by_type"] == [{"key": "設計-画面", "days": 50.0, "amount": 3000000}]
    assert [t["key"] for t in got["work_days"]["types"]] == ["基本設計-画面", "詳細設計-画面"]
    assert P.run(root, True) == 0   # もう 1 回回しても変わらない
    assert path.read_text(encoding="utf-8").count("split_from") == 2
