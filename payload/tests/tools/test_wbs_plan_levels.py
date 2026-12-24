"""WBS の工程をフェーズの原本から読む（tools/wbs_plan.py・wbs_deps.py・wbs_catalog.py。オーナー 2026-12-25）。

「内部結合：アプリ内部で完結する結合テスト　外部結合：アプリの外のシステムと連携するテストがメインだね　総合は業務シナリオに近い形で
全体通すテスト」と「これ要件定義とかWBSとかも見直し必要かも。フェーズの単位の切り出しができていない個所ありそうだ」を受けて、
WBS の工程の並び・名前・行の key の頭は原本から読み、結合テストは内部結合テストと外部結合テストの行に分け、受入テストの行を持つ。
受入テストは発注元が行い、開発側は支える（IPA 共通フレーム 2013 の 2.3.8 システム受入れ支援、DS-120 第 7 章）。
"""
import yaml

import wbs_deps as D
import wbs_phases as P
import wbs_plan as W
import wbs_sheet
from test_design_books import DESIGN
from test_render import make

PLAN = """
meta: {title: PJ 計画, renders_to: [{doc: DOC-P01, part: "1"}]}
team:
  - {role: 開発側の PM, who: SH-01}
  - {role: 開発側の設計チーム, who: SH-01}
  - {role: 開発側の実装チーム, who: [SH-02]}
  - {role: 開発側のテストチーム, who: [SH-03]}
schedule:
  - {wbs: "1", label: 要件定義, start: 2027-03-01, end: 2027-05-31}
  - {wbs: "2", label: 基本設計, start: 2027-06-01, end: 2027-06-30}
  - {wbs: "3", label: 詳細設計, start: 2027-07-01, end: 2027-07-31}
  - {wbs: "4", label: 実装と単体テスト, start: 2027-08-01, end: 2027-09-30}
  - {wbs: "5", label: 内部結合テスト, start: 2027-10-01, end: 2027-10-31}
  - {wbs: "6", label: 外部結合テスト, start: 2027-11-01, end: 2027-11-15}
  - {wbs: "7", label: 総合テスト, start: 2027-11-16, end: 2027-11-30}
  - {wbs: "8", label: 受入テスト, start: 2027-12-01, end: 2027-12-17}
wbs:
  items: []
"""

TEST_PLAN = """
meta: {title: 全体テスト計画, renders_to: [{doc: DOC-T01, part: "1"}]}
levels:
  - {name: 受入テスト, pairs_with: 要件定義, owner: [SH-06], approver: [SH-07]}
system_test:
  viewpoints:
    - {req: [BR-001], viewpoint: 注文を受注として登録できるか, method: 20 件を登録する, criteria: 全件が登録される}
"""

ACCEPT = """
meta: {title: 受入テスト, renders_to: [{doc: DOC-T09, part: "1"}]}
items:
  - {id: AT-01, name: 受注から出荷指示まで 1 日を回す, process: BP-01, steps: [受注を登録する], expected: [出荷指示が出る]}
  - {id: AT-02, name: 月末の締め, steps: [締める], expected: [請求書が出る]}
"""

# 外部 IF の無いシナリオ（内部結合）を 1 つ足す
INNER = """
          - id: IT-02
            name: 受注の登録から照会まで
            kind: 画面
            fn: [FN-001]
            screens: [SC-03]
            patterns:
              - {id: P1, name: 登録した受注が出る, steps: [登録する, 照会する], input: [数量 1], expected: [出る]}
"""   # 設計の見本の原本（test_design_books.DESIGN）と同じ字下げ


def _root(tmp_path, accept=True):
    files = dict(DESIGN)
    files["docs/02-design/06-tests/integration-tests.yaml"] = files["docs/02-design/06-tests/integration-tests.yaml"].rstrip() + "\n" + INNER
    files["docs/01-requirements/02-business/business-requirements.yaml"] = "processes:\n  - {id: BP-01, name: 受注}\n"
    files[W.PLAN] = PLAN
    files[W.TEST_PLAN] = TEST_PLAN
    if accept:
        files[W.ACCEPT] = ACCEPT
    return make(tmp_path, files)


def _rows(root):
    plan = yaml.safe_load((root / W.PLAN).read_text(encoding="utf-8"))
    return W.proposals(root, plan, W.load(root / W.CATALOG), "design")[0]


# ---------------------------------------------------------------- 工程の並びは原本から
def test_工程の並びと名前は原本のフェーズの順():
    names = P.targets(P.load_phases())
    assert W.KINDS == [k for k in names if k in W.KINDS]   # 原本の順
    assert {"基本設計", "詳細設計", "実装", "内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト", "移行"} <= set(W.KINDS)
    assert "結合テスト" not in W.KINDS and "単体テスト" not in W.KINDS   # 単体テストは実装の作業（L6）
    assert set(W.PREFIX) == set(W.KINDS) and len(set(W.PREFIX.values())) == len(W.KINDS)
    assert W.PREFIX["内部結合テスト"] == "it"   # 前の版の結合テストの行（it:）は内部結合テストとして読む
    assert set(W.KIND_STEPS) == set(W.KINDS) and set(W.TEAM_WORDS) >= set(W.KINDS)
    assert "単体テスト実施" in W.KIND_STEPS["実装"]["steps"]


def test_フェーズの名前から工程を推す_束ねた名前は原本の同じ言葉で終わる工程():
    assert W.kinds_of_name("テスト") == ["内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト"]
    assert W.kinds_of_name("結合テスト") == ["内部結合テスト", "外部結合テスト"]
    assert W.kinds_of_name("受入テスト") == ["受入テスト"]
    assert W.kinds_of_name("実装と単体テスト") == ["実装"]
    assert W.kinds_of_name("設計") == ["基本設計", "詳細設計"]
    assert W.kinds_of_name("要件定義") == []


# ---------------------------------------------------------------- 内部結合と外部結合
def test_結合テストは外部_IF_の無いシナリオが内部結合_有るシナリオが外部結合(tmp_path):
    by = {r["key"]: r for r in _rows(_root(tmp_path))}
    inner, outer = W.PREFIX["内部結合テスト"], W.PREFIX["外部結合テスト"]
    assert by[f"{inner}:IT-02:P1"]["phase"] == "5" and by[f"{inner}:IT-02:P1"]["task"] == "受注の登録から照会まで"
    assert by[f"{outer}:IT-01:P1"]["phase"] == "6" and f"{inner}:IT-01:P1" not in by
    assert by[f"{outer}:IT-01:P1"]["steps"] == W.KIND_STEPS["外部結合テスト"]["steps"]
    assert all(r["by"] == "SH-03" for k, r in by.items() if k.startswith((inner + ":", outer + ":")))   # テストのチーム


def test_シナリオに段を書けば推さずにその段(tmp_path):
    root = _root(tmp_path)
    p = root / "docs/02-design/06-tests/integration-tests.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("  - id: IT-02\n", "  - id: IT-02\n    level: 外部結合テスト\n"), encoding="utf-8")
    by = {r["key"]: r for r in _rows(root)}
    assert f"{W.PREFIX['外部結合テスト']}:IT-02:P1" in by


# ---------------------------------------------------------------- 受入テスト
def test_受入テストは発注元の実施の行と開発側の支援の行を分ける(tmp_path):
    rows = [r for r in _rows(_root(tmp_path)) if r["key"].startswith(W.PREFIX["受入テスト"] + ":")]
    do = [r for r in rows if r["task"] == W.ACCEPT_DO]
    help_ = [r for r in rows if r["task"] == W.ACCEPT_SUPPORT]
    assert [r["deliverable"] for r in do] == ["受注から出荷指示まで 1 日を回す", "月末の締め"]   # 1 シナリオ 1 行
    assert all(r["by"] == "SH-06" and r["phase"] == "8" for r in do)                         # 全体テスト計画の受入テストの段の担当（発注元）
    assert do[0]["scope"] == "受注" and do[1]["scope"] == "共通"
    assert all(r["steps"] == W.ACCEPT_DO_STEPS for r in do)
    assert help_ and all(r["by"] == "SH-03" for r in help_)                                   # 支援は開発側のテストのチーム
    assert {r["scope"] for r in help_} == {"受注", "共通"}                                     # 業務ごとに 1 行
    assert all(r["steps"] == W.KIND_STEPS["受入テスト"]["steps"] for r in help_)


def test_受入テストの原本が無ければ全体テスト計画の段から_1_行ずつ(tmp_path):
    rows = [r for r in _rows(_root(tmp_path, accept=False)) if r["key"].startswith(W.PREFIX["受入テスト"] + ":")]
    assert [(r["task"], r["scope"]) for r in rows] == [(W.ACCEPT_DO, "共通"), (W.ACCEPT_SUPPORT, "共通")]


def test_受入テストの行は_WBS_の_Excel_の行になる(tmp_path):
    root = _root(tmp_path)
    plan = yaml.safe_load((root / W.PLAN).read_text(encoding="utf-8"))
    plan["wbs"]["items"] = _rows(root)
    m = wbs_sheet.model(plan)
    assert any(sh["name"] == "受入テスト" for sh in m["sheets"])
    assert not [c for c in wbs_sheet.check(plan) if c[0] == "error" and c[1] == "W1"]


# ---------------------------------------------------------------- 前後関係
def test_テストの段は原本の順_実装_内部結合_外部結合_総合_受入():
    plan = yaml.safe_load(PLAN)
    inner, outer, st, at = (W.PREFIX[k] for k in ("内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト"))
    plan["wbs"]["items"] = [
        {"key": "impl:FN-001", "from": "設計", "phase": "4", "area": "アプリ", "scope": "受注", "task": "受注", "deliverable": "ソース"},
        {"key": f"{inner}:IT-02:P1", "from": "設計", "phase": "5", "area": "アプリ", "scope": "受注", "task": "受注の結合", "deliverable": "P1"},
        {"key": f"{outer}:IT-01:P1", "from": "設計", "phase": "6", "area": "アプリ", "scope": "受注", "task": "出荷指示", "deliverable": "P1"},
        {"key": f"{st}:BR-001", "from": "設計", "phase": "7", "area": "アプリ", "scope": "受注", "task": "受注", "deliverable": "観点"},
        {"key": f"{at}:DO:AT-01", "from": "設計", "phase": "8", "area": "アプリ", "scope": "受注", "task": W.ACCEPT_DO, "deliverable": "AT-01"},
    ]
    pairs = {(e.pred, e.succ) for e in D.collect(plan)["edges"]}
    assert ("impl:FN-001", f"{inner}:IT-02:P1") in pairs
    assert (f"{inner}:IT-02:P1", f"{outer}:IT-01:P1") in pairs
    assert (f"{outer}:IT-01:P1", f"{st}:BR-001") in pairs
    assert (f"{st}:BR-001", f"{at}:DO:AT-01") in pairs
