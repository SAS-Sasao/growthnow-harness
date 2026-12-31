"""フェーズの切り直しの表の試験と、通しの移行の試験（独立レビューの S1〜S3・F1〜F9 を受けて。オーナー 2026-12-25「フェーズの単位の切り出しができていない個所ありそうだ」）。

1 件の直しが別の場合を壊さないよう、次の組をすべて回す。
- 第 1 階層の名前: 既定（設計・テスト）・開発（実装を「開発」と呼ぶ）・案件独自（外部設計・内部設計・製造・システムテスト・運用テスト）
- 外部 IF を通るシナリオ: あり・なし
- 切り直し: 前（同期した直後に from-design --write）・後（phases --write の後に from-design --write）
見るもの: WBS の行（同じ行が二重にならない・前後で黙って消えた行が無い）・工程ごとの行の有無・工数の重みの合計・見積の日数・
期間からはみ出す行が無いこと。

通しの移行: 前の版の道具が作った行（結合テストの行の key が it:）を持つ案件 → 同期（道具だけが新しくなる）→ 普段の操作
（from-design --write）→ 切り直し（phases --write）→ もう 1 回 from-design。二重も欠けも出ない。フェーズ完了台帳も切り直しに付いてくる。
"""
import datetime as dt

import pytest
import yaml

import estimate
import wbs_deps
import wbs_phases as P
import wbs_plan as W
from test_design_books import DESIGN
from test_render import make

SECOND_SCENARIO = """
          - id: IT-02
            name: 受注の取り消し
            kind: 画面
            fn: [FN-001]
            screens: [SC-03]
            patterns:
              - {id: P1, name: 確定の前, steps: [取り消す], input: [受注 1 件], expected: [取り消しになる]}
"""

# 第 1 階層の名前ごとの大日程（schedule）と master_schedule。日付は同じ。設計の下の行は業務ごと（詳細設計という名前の行が無い）
L1 = {
    "既定": """
  - {wbs: "1", task: 要件定義, start: "2027-03-01", end: "2027-05-28"}
  - {wbs: "1.1", task: フェーズゲート 1, start: "2027-05-28", end: "2027-05-28", gate: req/v1}
  - {wbs: "2", task: 設計, start: "2027-06-01", end: "2027-08-27", after: ["1.1"]}
  - {wbs: "2.1", task: 受注の設計, start: "2027-06-01", end: "2027-07-30"}
  - {wbs: "2.2", task: フェーズゲート 2, start: "2027-08-27", end: "2027-08-27", gate: spec/v1}
  - {wbs: "3", task: 実装, start: "2027-09-01", end: "2027-10-29", after: ["2.2"]}
  - {wbs: "4", task: テスト, start: "2027-11-01", end: "2028-01-28"}
  - {wbs: "4.1", task: 結合テスト, start: "2027-11-01", end: "2027-12-10"}
  - {wbs: "4.2", task: 総合テスト, start: "2027-12-13", end: "2028-01-14"}
  - {wbs: "4.3", task: 受入テスト, start: "2028-01-17", end: "2028-01-27"}
  - {wbs: "4.4", task: フェーズゲート 3, start: "2028-01-28", end: "2028-01-28", gate: 受入}
  - {wbs: "5", task: 移行, start: "2028-01-31", end: "2028-02-25"}
""",
    "開発": """
  - {wbs: "1", task: 要件定義, start: "2027-03-01", end: "2027-05-28"}
  - {wbs: "1.1", task: フェーズゲート 1, start: "2027-05-28", end: "2027-05-28", gate: req/v1}
  - {wbs: "2", task: 設計, start: "2027-06-01", end: "2027-08-27", after: ["1.1"]}
  - {wbs: "2.1", task: 受注の設計, start: "2027-06-01", end: "2027-07-30"}
  - {wbs: "2.2", task: フェーズゲート 2, start: "2027-08-27", end: "2027-08-27", gate: spec/v1}
  - {wbs: "3", task: 開発, start: "2027-09-01", end: "2027-10-29", after: ["2.2"]}
  - {wbs: "4", task: 結合テスト, start: "2027-11-01", end: "2027-12-10"}
  - {wbs: "5", task: 総合テスト, start: "2027-12-13", end: "2028-01-14"}
  - {wbs: "6", task: 受入テスト, start: "2028-01-17", end: "2028-01-28"}
  - {wbs: "6.1", task: フェーズゲート 3, start: "2028-01-28", end: "2028-01-28", gate: 受入}
  - {wbs: "7", task: 移行, start: "2028-01-31", end: "2028-02-25"}
""",
    "案件独自": """
  - {wbs: "1", task: 要件定義, start: "2027-03-01", end: "2027-05-28"}
  - {wbs: "1.1", task: フェーズゲート 1, start: "2027-05-28", end: "2027-05-28", gate: req/v1}
  - {wbs: "2", task: 外部設計, start: "2027-06-01", end: "2027-07-16", after: ["1.1"]}
  - {wbs: "3", task: 内部設計, start: "2027-07-19", end: "2027-08-27"}
  - {wbs: "3.1", task: フェーズゲート 2, start: "2027-08-27", end: "2027-08-27", gate: spec/v1}
  - {wbs: "4", task: 製造, start: "2027-09-01", end: "2027-10-29", after: ["3.1"]}
  - {wbs: "5", task: 結合テスト, start: "2027-11-01", end: "2027-12-10"}
  - {wbs: "6", task: システムテスト, start: "2027-12-13", end: "2028-01-07"}
  - {wbs: "7", task: 運用テスト, start: "2028-01-10", end: "2028-01-14"}
  - {wbs: "8", task: 受入れテスト, start: "2028-01-17", end: "2028-01-28"}
  - {wbs: "8.1", task: フェーズゲート 3, start: "2028-01-28", end: "2028-01-28", gate: 受入}
  - {wbs: "9", task: 移行, start: "2028-01-31", end: "2028-02-25"}
""",
}

PLAN_HEAD = """
meta: {title: PJ 計画, renders_to: [{doc: DOC-P01, part: "1"}]}
team:
  - {role: 開発側の PM, who: SH-01}
  - {role: 開発側の設計チーム, who: SH-01}
  - {role: 開発側の実装チーム, who: [SH-02]}
  - {role: 開発側のテストチーム, who: [SH-02]}
schedule:
"""

TEST_PLAN = """
meta: {title: 全体テスト計画, renders_to: [{doc: DOC-T01, part: "1"}]}
levels:
  - {name: 単体テスト, pairs_with: 詳細設計, purpose: 部品を確かめる}
  - {name: 結合テスト, pairs_with: 基本設計, purpose: つながりを確かめる}
  - {name: 総合テスト, pairs_with: 要件定義, purpose: 業務の通し}
  - {name: 受入テスト, pairs_with: 要件定義, purpose: 発注元が確かめる, owner: [SH-01]}
system_test:
  viewpoints:
    - {req: [BR-001], viewpoint: 注文を受注として登録できるか, method: 20 件を登録する, criteria: 全件が登録される}
"""

ESTIMATE = """
meta: {title: 見積}
day_rate: 60000
sizes: {画面: 3, 機能: 2}
items:
  - {key: 設計-画面, name: 画面の設計, phase: 設計, size: 画面, per_unit: {作成: 3.0, 内部レビュー: 0.5, 内部指摘の修正: 0.5, 客先レビュー: 0.5, 客先指摘の修正: 0.5}, role: SE}
  - {key: 実装-画面, name: 画面の実装, phase: 実装, size: 画面, per_unit: 5.0, role: SE}
  - {key: テスト-機能, name: 機能のテスト, phase: テスト, size: 機能, per_unit: 3.0, role: SE}
contracts:
  - {name: 請負, phases: ["2", "3", "4"]}
"""


def _ms(names: str) -> str:
    """大日程（master_schedule）。名前ごとの L1 に合わせ、設計とテストのまとまりにゲートを置く。"""
    rows = {
        "既定": [("PH-2", "要件定義", "2027-03", "2027-05", ["1"], "req/v1"), ("PH-3", "設計", "2027-06", "2027-08", ["2"], "spec/v1"),
                ("PH-4", "実装", "2027-09", "2027-10", ["3"], ""), ("PH-5", "テスト", "2027-11", "2028-01", ["4"], "受入"),
                ("PH-6", "移行", "2028-01", "2028-02", ["5"], "")],
        "開発": [("PH-2", "要件定義", "2027-03", "2027-05", ["1"], "req/v1"), ("PH-3", "設計", "2027-06", "2027-08", ["2"], "spec/v1"),
                ("PH-4", "開発", "2027-09", "2027-10", ["3"], ""), ("PH-5", "結合テスト", "2027-11", "2027-12", ["4"], ""),
                ("PH-6", "総合テスト", "2027-12", "2028-01", ["5"], ""), ("PH-7", "受入テスト", "2028-01", "2028-01", ["6"], "受入"),
                ("PH-8", "移行", "2028-01", "2028-02", ["7"], "")],
        "案件独自": [("PH-2", "要件定義", "2027-03", "2027-05", ["1"], "req/v1"), ("PH-3", "外部設計", "2027-06", "2027-07", ["2"], ""),
                  ("PH-4", "内部設計", "2027-07", "2027-08", ["3"], "spec/v1"), ("PH-5", "製造", "2027-09", "2027-10", ["4"], ""),
                  ("PH-6", "結合テスト", "2027-11", "2027-12", ["5"], ""), ("PH-7", "システムテスト", "2027-12", "2028-01", ["6"], ""),
                  ("PH-8", "運用テスト", "2028-01", "2028-01", ["7"], ""), ("PH-9", "受入れテスト", "2028-01", "2028-01", ["8"], "受入"),
                  ("PH-10", "移行", "2028-01", "2028-02", ["9"], "")],
    }[names]
    out = ["master_schedule:", '  from: "2027-03"', '  to: "2028-02"', "  phases:"]
    for pid, name, a, b, wbs, gate in rows:
        g = f", gate: {gate}" if gate else ""
        out.append(f'    - {{id: {pid}, name: {name}, start: "{a}", end: "{b}", wbs: {yaml.safe_dump(wbs, default_flow_style=True).strip()}{g}}}')
    return "\n".join(out) + "\n"


def _case(tmp_path, names: str, ifs: bool):
    files = dict(DESIGN)
    it = files["docs/02-design/06-tests/integration-tests.yaml"]
    it = it.rstrip() + "\n" + SECOND_SCENARIO.strip("\n") + "\n"
    if not ifs:
        it = it.replace("interfaces: [IF-01]", "interfaces: []")
    files["docs/02-design/06-tests/integration-tests.yaml"] = it
    files["docs/01-requirements/04-plan/plan.yaml"] = PLAN_HEAD.lstrip("\n") + L1[names].lstrip("\n") + _ms(names) + "wbs:\n  items: []\n"
    files["docs/01-requirements/04-plan/test-plan.yaml"] = TEST_PLAN
    files["docs/01-requirements/04-plan/estimate.yaml"] = ESTIMATE
    return make(tmp_path, files)


def _plan(root):
    return yaml.safe_load((root / W.PLAN).read_text(encoding="utf-8"))


def _rows(plan) -> list[dict]:
    return [x for x in (plan.get("wbs") or {}).get("items") or [] if isinstance(x, dict)]


def _ident(x: dict) -> str:
    """行の同じさ: key の工程の頭を除いた所（内部結合と外部結合で頭が変わっても同じ行）。key の無い行は作業と成果物。"""
    k = str(x.get("key") or "")
    if ":" in k:
        head, rest = k.split(":", 1)
        return ("test:" if head in ("it", "xt") else head + ":") + rest
    return f"{x.get('task')}/{x.get('deliverable')}"


def _heads(plan) -> dict[str, int]:
    out: dict[str, int] = {}
    for x in _rows(plan):
        h = str(x.get("key") or ":").split(":")[0]
        out[h] = out.get(h, 0) + 1
    return out


def _weight(root) -> float:
    plan = _plan(root)
    c = wbs_deps.collect(plan, root)
    return round(sum(wbs_deps.weights(c["nodes"], root, plan).values()), 3)


def _date(v):
    return v if isinstance(v, dt.date) else dt.date.fromisoformat(str(v)[:10]) if v else None


def _outside(plan) -> list[str]:
    """フェーズ（第 1 階層）の期間からはみ出す行。"""
    tops = {str(r["wbs"]): r for r in plan.get("schedule") or [] if isinstance(r, dict) and "." not in str(r.get("wbs"))}
    out = []
    for x in _rows(plan):
        ph = tops.get(str(x.get("phase")))
        a, b = _date(x.get("start")), _date(x.get("end"))
        if not ph or not a or not b:
            continue
        if a < _date(ph["start"]) or b > _date(ph["end"]):
            out.append(f"{x.get('key') or x.get('task')} {a}〜{b}（{ph.get('task')} {ph['start']}〜{ph['end']}）")
    return out


def _from_design(root, capsys, write=True) -> str:
    rc = W.main(["from-design", "--root", str(root)] + (["--write"] if write else []))
    out = capsys.readouterr().out
    assert rc in (0, 1), out
    return out


@pytest.mark.parametrize("ifs", [True, False], ids=["外部IFあり", "外部IFなし"])
@pytest.mark.parametrize("names", list(L1))
def test_第_1_階層の名前と外部_IF_の有無と切り直しの前後で_行と工数と金額が保たれる(tmp_path, capsys, names, ifs):
    root = _case(tmp_path, names, ifs)
    days0 = estimate.calc(estimate.load(root / "docs/01-requirements/04-plan/estimate.yaml"))["days"]
    # 切り直しの前（同期した直後の普段の操作）
    out = _from_design(root, capsys)
    before = _plan(root)
    heads = _heads(before)
    assert heads.get("impl", 0) > 0, f"実装の行が出ない（{names}）: {heads}\n{out}"            # S2: 「開発」「製造」も実装
    assert heads.get("bd", 0) > 0 and heads.get("dd", 0) > 0 and heads.get("st", 0) > 0, heads
    assert (heads.get("xt", 0) > 0) == ifs, f"外部 IF を通るシナリオの行（{names}）: {heads}\n{out}"   # F9: 黙って落ちない
    assert heads.get("it", 0) > 0, heads
    idents = [_ident(x) for x in _rows(before)]
    assert len(idents) == len(set(idents)), f"二重の行: {sorted(i for i in idents if idents.count(i) > 1)}"
    w0 = _weight(root)
    # 切り直し
    rc = W.main(["phases", "--write", "--root", str(root)])
    cut = capsys.readouterr().out
    assert rc == 0, cut
    mid = _plan(root)
    assert sorted(_ident(x) for x in _rows(mid)) == sorted(idents), "切り直しで行が消えたか増えた"
    tops = [str(r.get("task")) for r in mid["schedule"] if "." not in str(r["wbs"])]
    assert len(tops) == len(set(tops)), f"同じフェーズが 2 度ある: {tops}"                     # F3
    if names == "案件独自":
        assert "運用テスト" in tops, tops                                                       # F3: 束ねとみなさない
    # 切り直しの後の普段の操作
    out2 = _from_design(root, capsys)
    after = _plan(root)
    idents2 = [_ident(x) for x in _rows(after)]
    assert len(idents2) == len(set(idents2)), f"二重の行: {sorted(i for i in idents2 if idents2.count(i) > 1)}"
    assert set(idents2) >= set(idents), f"黙って消えた行: {sorted(set(idents) - set(idents2))}"
    assert "原本に無くなった" not in out2 or "原本に無くなった 0" in out2, out2
    assert _weight(root) == w0
    assert estimate.calc(estimate.load(root / "docs/01-requirements/04-plan/estimate.yaml"))["days"] == days0
    assert not _outside(after), "\n".join(_outside(after))                                    # S3
    # もう 1 回: 何も変わらない
    out3 = _from_design(root, capsys, write=False)
    assert "足す 0・仮の行を置き換える 0" in out3 and "原本に無くなった 0" in out3, out3
    assert P.run(root, False) == 0 and "直すものは無い" in capsys.readouterr().out


OLD_LEDGER = """
meta: {title: フェーズ完了台帳}
phases:
  - id: PH-2
    name: 要件定義
    status: 承認済
    gate: req/v1
  - id: PH-3
    name: 設計
    status: 実施中
    gate: spec/v1
    plan_start: "2027-06"
    plan_end: "2027-08"
  - id: PH-4
    name: 実装
    status: 未着手
    gate: ""
  - id: PH-5
    name: テスト
    status: 未着手
    gate: 受入
  - id: PH-6
    name: 移行
    status: 未着手
    gate: ""
conditions:
  - {id: PH-3-C1, phase: PH-3, check: ゲートの記録, text: フェーズゲートを通した記録がある, result: 未確認, evidence: ""}
  - {id: PH-3-C2, phase: PH-3, check: WBS, text: このフェーズの WBS の作業がすべて完了している, result: 未確認, evidence: ""}
"""


def _old_tool_rows(root) -> str:
    """前の版の道具が作った行の形: 結合テストの行は全部 it:（外部 IF を通るシナリオも）、受入テストの行は無い。"""
    plan = _plan(root)
    rows, _, _ = W.proposals(root, plan, W.load(root / W.CATALOG), "design")
    out = []
    for r in rows:
        r = dict(r)
        if r["key"].startswith("xt:"):
            r["key"] = "it:" + r["key"][3:]
            r["steps"] = W.KIND_STEPS[W.INNER]["steps"]
        if r["key"].startswith("at:"):
            continue
        out.append("    - " + W.flow(r))
    return "\n".join(out)


def test_前の版の案件を同期して_普段の操作と切り直しをもう一度回しても_二重も欠けも出ない(tmp_path, capsys):
    root = _case(tmp_path, "既定", True)
    (root / "docs/00-project").mkdir(parents=True, exist_ok=True)
    (root / "docs/00-project/phases.yaml").write_text(OLD_LEDGER.lstrip("\n"), encoding="utf-8")
    text = (root / W.PLAN).read_text(encoding="utf-8").replace("  items: []\n", "  items:\n" + _old_tool_rows(root) + "\n")
    text = text.replace("wbs:\n", "wbs:\n  phase_kinds: {\"4\": [結合テスト, 総合テスト, 受入テスト]}\n"
                        "  kind_steps: {結合テスト: [テストの準備, テスト実施, 不具合の修正, 結果のレビュー]}\n", 1)
    (root / W.PLAN).write_text(text, encoding="utf-8")
    old = _plan(root)
    old_ids = [_ident(x) for x in _rows(old)]
    # 同期の直後の普段の操作（切り直しの前）: 前の it: の行と、新しい xt: の行が二重にならない（S1）
    out = _from_design(root, capsys)
    a = _plan(root)
    ids = [_ident(x) for x in _rows(a)]
    assert len(ids) == len(set(ids)), f"二重の行: {sorted(i for i in ids if ids.count(i) > 1)}\n{out}"
    assert set(ids) >= set(old_ids)
    assert any(str(x.get("key")).startswith("xt:IT-01") for x in _rows(a)), "外部 IF を通るシナリオの行が外部結合テストの key にならない"
    # 古い名前の phase_kinds・kind_steps が効く（F1 の (a)(c)）
    pk = W.phase_kinds(a)
    assert W.INNER in pk and W.OUTER in pk, pk
    assert W.kind_steps(a, W.INNER)[0] == ["テストの準備", "テスト実施", "不具合の修正", "結果のレビュー"]
    assert W.kind_steps(a, W.OUTER)[0] == ["テストの準備", "テスト実施", "不具合の修正", "結果のレビュー"]
    # 切り直し
    assert W.main(["phases", "--write", "--root", str(root)]) == 0, capsys.readouterr().out
    capsys.readouterr()
    b = _plan(root)
    tops = {str(r["wbs"]): str(r["task"]) for r in b["schedule"] if "." not in str(r["wbs"])}
    # F1 (b): phase_kinds の番号が切り直しに付いてくる（どの番号も、その番号のフェーズの名前の工程を指す）
    for no, ks in (b["wbs"].get("phase_kinds") or {}).items():
        names = ks if isinstance(ks, list) else [ks]
        assert all(P.match(tops[str(no)], P.load_phases(root)) == [n] or n == tops[str(no)] for n in names), (no, ks, tops)
    for x in _rows(b):
        k = str(x.get("key") or "")
        want = {v: k_ for k_, v in W.PREFIX.items()}.get(k.split(":")[0]) if ":" in k else None
        if want:
            assert tops[str(x["phase"])] == want, f"{k} が {tops[str(x['phase'])]} にある"
    # フェーズ完了台帳が切り直しに付いてくる（F4）: 設計 → 基本設計（ゲート無し）・詳細設計（spec/v1）
    led = yaml.safe_load((root / "docs/00-project/phases.yaml").read_text(encoding="utf-8"))
    ms = {p["id"]: p for p in b["master_schedule"]["phases"]}
    rows = {r["id"]: r for r in led["phases"]}
    assert set(ms) <= set(rows), f"台帳に無いフェーズ: {sorted(set(ms) - set(rows))}"
    for pid, p in ms.items():
        assert rows[pid]["name"] == p["name"] and str(rows[pid].get("gate") or "") == str(p.get("gate") or ""), (pid, rows[pid], p)
    gates = [r["id"] for r in led["phases"] if r.get("gate") == "spec/v1"]
    assert len(gates) == 1, f"spec/v1 を 2 つのフェーズが条件に持つ: {gates}"
    # 切り直しの後の普段の操作ともう 1 回
    out = _from_design(root, capsys)
    c = _plan(root)
    ids2 = [_ident(x) for x in _rows(c)]
    assert len(ids2) == len(set(ids2)) and set(ids2) >= set(ids), out
    assert not _outside(c), "\n".join(_outside(c))
    out = _from_design(root, capsys, write=False)
    assert "足す 0・仮の行を置き換える 0" in out and "原本に無くなった 0" in out, out
    assert P.run(root, False) == 0 and "直すものは無い" in capsys.readouterr().out
