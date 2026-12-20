"""設計以降の WBS の行の案（tools/wbs_plan.py。オーナー指摘 2026-12-20）。

実装は L3 = 画面（画面の無い処理はバッチ・外部 IF など）・L4 = 機能名。基本設計・詳細設計も同じ単位でつながる。
L5 は工程ごとの既定の並び。既存の行は消さず、仮の行だけを設計に合わせて置き換える。規模は見積の sizes と同じ数え方。
"""
import yaml

import estimate
import wbs_plan as W
import wbs_sheet
from test_design_books import DESIGN
from test_render import make

PLAN = """
meta: {title: PJ 計画, renders_to: [{doc: DOC-P01, part: "1"}]}
team:
  - {role: 開発側の PM, who: SH-01}
  - {role: 開発側の設計チーム, who: SH-01}
  - {role: 開発側の実装チーム, who: [SH-02], person: 山田}
schedule:
  - {wbs: "1", label: 要件定義, start: 2027-03-01, end: 2027-05-31}
  - {wbs: "2", label: 設計, start: 2027-06-01, end: 2027-07-31}
  - {wbs: "3", label: 実装, start: 2027-08-01, end: 2027-09-30}
  - {wbs: "4", label: テスト, start: 2027-10-01, end: 2027-11-30}
wbs:
  # 人が書いた行
  items:
    - {phase: "3", area: アプリ, scope: 受注, task: 受注の実装, deliverable: ソース, by: SH-02, start: 2027-08-01, end: 2027-09-30}
  reviewer: SH-01
"""


def _case(tmp_path, design=True):
    files = dict(DESIGN) if design else {k: v for k, v in DESIGN.items() if not k.startswith(("docs/02-design", "specs/"))}
    files["docs/01-requirements/04-plan/plan.yaml"] = PLAN
    return make(tmp_path, files)


def by_key(rows, key):
    return next(r for r in rows if r["key"] == key)


def _plan(root):
    return yaml.safe_load((root / W.PLAN).read_text(encoding="utf-8"))


def test_工程はフェーズの名前から推し_設計は基本と詳細に期間を分ける():
    assert W.kinds_of_name("設計") == ["基本設計", "詳細設計"]
    assert W.kinds_of_name("基本設計") == ["基本設計"]
    assert W.kinds_of_name("要件定義") == []
    assert W.kinds_of_name("テスト") == ["結合テスト", "総合テスト"]
    assert W.kinds_of_name("受入テスト") == []
    assert W.kinds_of_name("実装と単体テスト") == ["実装"]
    pk = W.phase_kinds(yaml.safe_load(PLAN))
    assert pk["基本設計"]["phase"] == pk["詳細設計"]["phase"] == "2"
    assert pk["基本設計"]["end"] < pk["詳細設計"]["start"]
    over = yaml.safe_load(PLAN)
    over["wbs"]["phase_kinds"] = {"2": "基本設計"}
    assert "詳細設計" not in W.phase_kinds(over)


def test_実装は_L3_が画面_L4_が機能名で_基本設計と詳細設計も同じ単位(tmp_path):
    root = _case(tmp_path)
    rows, split, sizes = W.proposals(root, _plan(root), W.load(root / W.CATALOG), "design")
    by = {r["key"]: r for r in rows}
    impl = by["impl:FN-001"]
    assert impl["task"] == "受注の登録（画面）" and impl["deliverable"] == "受注の登録" and impl["phase"] == "3"
    assert impl["steps"] == W.KIND_STEPS["実装"]["steps"] and impl["by"] == "SH-02" and impl["person"] == "山田"   # チーム = by・担当者 = person
    assert "team" not in impl and by_key(rows, "bd:FN-001")["by"] == "SH-01" and "person" not in by_key(rows, "bd:FN-001")
    assert by["impl:FN-003"]["task"] == "倉庫との連携（バッチ）"            # 画面の無い処理はバッチ
    assert by["impl:SC-03"]["deliverable"] == "画面の表示と入力"
    assert by["bd:FN-001"]["task"] == impl["task"] and by["bd:FN-001"]["deliverable"].startswith("機能設計書")
    assert by["bd:SC-03"]["deliverable"].startswith("画面設計書") and "steps" not in by["bd:SC-03"]   # 既定の 5 つと同じなら書かない
    assert by["dd:FN-001"]["task"] == impl["task"] and by["dd:FN-001"]["deliverable"].startswith("単体テスト仕様書")
    assert by["dd:FN-001"]["steps"] == ["作成", "内部レビュー", "内部指摘の修正"]
    assert by["bd:EN-001"]["task"] == "データ" and by["bd:IF-01"]["deliverable"].startswith("IF 設計書")
    assert by["it:IT-01:P1"]["task"] == "注文から出荷の指示まで" and by["it:IT-01:P1"]["deliverable"] == "与信の内"
    assert by["bd:DOC-D01"]["task"] == "方式"
    # どの機能も実装に 1 行だけ。ログインとメニューの画面は共通
    assert sorted(r["key"] for r in rows if r["key"].startswith("impl:FN")) == ["impl:FN-001", "impl:FN-003"]
    assert by["impl:SC-01"]["scope"] == "共通"
    assert split["実装"] == 4 and sizes["機能"] == 2 and sizes["画面"] == 3


def test_要件の段では想定の画面と機能要件から仮の行を作り_規模は見積と同じ数え方(tmp_path):
    root = _case(tmp_path, design=False)
    rows, _, sizes = W.proposals(root, _plan(root), W.load(root / W.CATALOG), "req")
    fr = yaml.safe_load((root / "docs/01-requirements/03-system/functional-requirements.yaml").read_text(encoding="utf-8"))
    assert sizes == {k: v[0] for k, v in estimate.count_sizes(fr).items()}
    impl = [r for r in rows if r["key"].startswith("impl:")]
    assert all(r["task"].endswith(W.DRAFT) and r["from"] == W.FROM_REQ for r in rows)
    fns = [r for r in impl if r["key"] in ("impl:FN-001", "impl:FN-002", "impl:FN-003")]
    assert len(fns) == 3   # 機能 2（受注の登録・与信の確認）と外部IF 1 が 1 行ずつ
    assert next(r for r in impl if r["key"] == "impl:FN-001")["task"] == "受注の登録（画面）" + W.DRAFT


def test_書くと既存の行は消さず_仮の行は設計で置き換え_二度目は同じ(tmp_path):
    root = _case(tmp_path)
    before = (root / W.PLAN).read_text(encoding="utf-8")
    assert W.run(root, "req", True) == 0
    plan = _plan(root)
    items = plan["wbs"]["items"]
    assert items[0]["task"] == "受注の実装"                          # 人の行はそのまま先頭に残る
    assert "# 人が書いた行" in (root / W.PLAN).read_text(encoding="utf-8")   # コメントを崩さない
    draft = next(x for x in items if x.get("key") == "impl:FN-001")
    assert draft["task"].endswith(W.DRAFT)
    assert W.run(root, "design", True) == 0
    plan = _plan(root)
    items = plan["wbs"]["items"]
    new = next(x for x in items if x.get("key") == "impl:FN-001")
    assert new["task"] == "受注の登録（画面）" and new["from"] == W.FROM_DESIGN
    assert sum(1 for x in items if x.get("key") == "impl:FN-001") == 1
    assert plan["wbs"]["split"]["実装"] == 4 and plan["wbs"]["reviewer"] == "SH-01"
    d = W.diff(plan, W.proposals(root, plan, W.load(root / W.CATALOG), "design")[0], "design")
    assert not d["add"] and not d["replace"] and len(d["human"]) == 1
    assert len((root / W.PLAN).read_text(encoding="utf-8")) > len(before)
    # 実績の入った仮の行は置き換えない（差として見せる）
    started = {**draft, "actual_start": "2027-08-02"}
    d2 = W.diff({"wbs": {"items": [started]}}, [new], "design")
    assert not d2["replace"] and d2["differ"]
    # WBS の Excel の原本の形として読める（L3 = 画面・L4 = 機能・L5 = 実装の作業）
    m = wbs_sheet.model(plan)
    sheet = next(sh for sh in m["sheets"] if sh["name"] == "実装")
    l5 = [r for r in sheet["rows"] if r["level"] == 5 and r.get("L4") == "受注の登録" and r.get("L3") == "受注の登録（画面）"]
    assert [r["L5"] for r in l5] == W.KIND_STEPS["実装"]["steps"]
    assert wbs_sheet.check(plan) == [] or all(c[0] != "W1" for c in wbs_sheet.check(plan))


TEST_PLAN = """
meta: {title: 全体テスト計画, renders_to: [{doc: DOC-T01, part: "1"}]}
system_test:
  viewpoints:
    - {req: [BR-001], viewpoint: 注文を受注として登録できるか, method: 20 件を登録する, criteria: 全件が登録される}
    - {req: [BR-001], viewpoint: 誤りの注文を登録の前に止められるか, method: 誤りの 5 件を登録する, criteria: 5 件とも止まる}
    - {req: [NF-10, NF-11], viewpoint: 画面の応答が 2 秒以内か, method: 負荷をかけて操作する, criteria: 90% が 2 秒以内}
"""


def test_総合テストは_L3_が要件_L4_が観点で_key_は要件の_ID_から作る(tmp_path):
    files = dict(DESIGN)
    files["docs/01-requirements/04-plan/plan.yaml"] = PLAN
    files[W.TEST_PLAN] = TEST_PLAN
    root = make(tmp_path, files)
    rows, _, _ = W.proposals(root, _plan(root), W.load(root / W.CATALOG), "design")
    st = [r for r in rows if r["key"].startswith("st:")]
    assert [r["key"] for r in st] == ["st:BR-001", "st:BR-001#2", "st:NF-10+NF-11"]   # 並びを変えても同じ行に当たる
    assert st[0]["deliverable"] == "注文を受注として登録できるか" and st[0]["phase"] == "4"
    assert st[2]["scope"] == "非機能" and st[2]["area"] == "共通"
    assert all(r["steps"] == W.KIND_STEPS["総合テスト"]["steps"] for r in st)
    assert all(r["by"] == "SH-02" and r["person"] == "山田" for r in st)   # 体制にテストのチームが無ければ実装のチーム


def test_総合テストの名前は観点と要件の_label_が先_問いの文は行の_note_から_L4_のコメントへ(tmp_path):
    """リードの判断 2026-12-20（70-r）: 観点の問いの文（40 字前後）をそのまま L4 にすると WBS の Excel ではみ出す。"""
    files = dict(DESIGN)
    files["docs/01-requirements/04-plan/plan.yaml"] = PLAN
    files[W.TEST_PLAN] = TEST_PLAN.replace("viewpoint: 誤りの注文を登録の前に止められるか,",
                                           "label: 誤りを登録の前に止める, viewpoint: 誤りの注文を登録の前に止められるか,")
    root = make(tmp_path, files)
    rows, _, _ = W.proposals(root, _plan(root), W.load(root / W.CATALOG), "design")
    st = {r["key"]: r for r in rows if r["key"].startswith("st:")}
    assert st["st:BR-001#2"]["deliverable"] == "誤りを登録の前に止める" and st["st:BR-001#2"]["note"] == "誤りの注文を登録の前に止められるか"
    assert st["st:BR-001"]["deliverable"] == "注文を受注として登録できるか" and "note" not in st["st:BR-001"]   # label が無ければ文のまま
    plan = _plan(root)
    plan["wbs"]["items"] = [r for r in rows if r["key"].startswith("st:")]
    m = wbs_sheet.model(plan)
    l4 = [r for sh in m["sheets"] for r in sh["rows"] if r["level"] == 4 and r.get("L4") == "誤りを登録の前に止める"]
    assert l4 and l4[0]["L4_full"] == "誤りの注文を登録の前に止められるか"
