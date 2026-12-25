"""設計以降の WBS の行の案（tools/wbs_plan.py。オーナー指摘 2026-12-20）。

実装は L3 = 画面（画面の無い処理はバッチ・外部 IF など）・L4 = 機能名。基本設計・詳細設計も同じ単位でつながる。
L5 は工程ごとの既定の並び。既存の行は消さず、仮の行だけを設計に合わせて置き換える。規模は見積の sizes と同じ数え方。
"""
import yaml

import estimate
import wbs_plan as W
import wbs_sheet
from test_design_books import DESIGN, _biz_files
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
    assert W.kinds_of_name("テスト") == ["内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト"]   # 原本の工程（2026-12-25）
    assert W.kinds_of_name("受入テスト") == ["受入テスト"]   # 受入テストも WBS の行を持つ（発注元の実施と開発側の支援）
    assert W.kinds_of_name("実装と単体テスト") == ["実装"]
    pk = W.phase_kinds(yaml.safe_load(PLAN))
    assert pk["基本設計"]["phase"] == pk["詳細設計"]["phase"] == "2"
    assert pk["基本設計"]["end"] < pk["詳細設計"]["start"]
    over = yaml.safe_load(PLAN)
    over["wbs"]["phase_kinds"] = {"2": "基本設計"}
    assert "詳細設計" not in W.phase_kinds(over)


def test_基本設計は業務ごと_詳細設計と実装は_L3_が画面_L4_が機能名(tmp_path):
    """基本設計は 1 業務 1 行（業務ごとの基本設計書）。詳細設計は実装と同じ単位で、1 件ごとの詳細設計書と単体テスト仕様書（オーナー指摘 2026-12-20）。"""
    files = _biz_files()
    files[XT_FILE] = XT_TEXT   # 外部結合の原本がある今の形（無い前の版の形は test_phase_cases）
    files["docs/01-requirements/04-plan/plan.yaml"] = PLAN
    root = make(tmp_path, files)
    rows, split, sizes = W.proposals(root, _plan(root), W.load(root / W.CATALOG), "design")
    by = {r["key"]: r for r in rows}
    impl = by["impl:FN-001"]
    assert impl["task"] == "受注登録（画面）" and impl["deliverable"] == "受注登録" and impl["phase"] == "3" and impl["scope"] == "受注"
    assert impl["steps"] == W.KIND_STEPS["実装"]["steps"] and impl["by"] == "SH-02" and impl["person"] == "山田"   # チーム = by・担当者 = person
    assert "team" not in impl and by["bd:BP-01"]["by"] == "SH-01" and "person" not in by["bd:BP-01"]
    # 基本設計: L2 = 業務・L3 = 業務の基本設計・L4 = 業務ごとの基本設計書（既定の 5 つの作業）
    assert by["bd:BP-01"]["scope"] == "受注" and by["bd:BP-01"]["task"] == "受注の基本設計"
    assert by["bd:BP-01"]["deliverable"] == "基本設計書（受注）" and "steps" not in by["bd:BP-01"]
    assert by["bd:SC-04"]["deliverable"] == "基本設計書（医療機関マスタ）" and by["bd:共通"]["scope"] == "共通"
    assert not any(k in by for k in ("bd:FN-001", "bd:SC-03", "bd:EN-001", "bd:IF-01"))   # 1 件ごとの設計書は詳細設計へ
    assert by["bd:DOC-D01"]["task"] == "方式" and by["bd:DOC-D11"]["task"] == "一覧"
    # 詳細設計: 実装と同じ単位で 1 件ごとの詳細設計書と単体テスト仕様書
    assert by["dd:FD:FN-001"]["task"] == impl["task"] and by["dd:FD:FN-001"]["deliverable"] == "機能詳細設計書（受注登録）"
    assert by["dd:FN-001"]["deliverable"] == "単体テスト仕様書（受注登録）" and by["dd:FN-001"]["scope"] == "受注"   # 前の版と同じ key
    assert by["dd:SC-03"]["deliverable"] == "画面詳細設計書（受注登録）" and by["dd:IF-01"]["deliverable"].startswith("IF 詳細設計書")
    assert by["dd:FD:FN-001"]["steps"] == ["作成", "内部レビュー", "内部指摘の修正"]
    # データは物理データモデル: 主題領域（無ければ作る機能の業務）ごとに L3、物理 ER 図とテーブル定義書。終わりに DDL
    assert by["dd:EN-001"]["task"] == "データ（受注）" and by["dd:EN-001"]["deliverable"] == "テーブル定義書（受注）"
    assert by["dd:ER:BP-01"]["deliverable"] == "物理 ER 図（受注）" and by["dd:ER:BP-01"]["task"] == "データ（受注）"
    assert by["dd:DDL"]["deliverable"] == "DDL（表の作成の文）" and by["dd:DDL"]["phase"] == by["dd:EN-001"]["phase"]
    assert "bd:DOC-D17" in by and "bd:DOC-D19" not in by                            # テーブル一覧は詳細設計（物理 ER 図の行）
    # 外部結合の原本がある案件では、結合テストの原本のシナリオは外部 IF（IF-01）を通っても内部結合テストの行（外の相手は模擬。決め 2026-12-25）
    assert by["it:IT-01:P1"]["task"] == "注文から出荷指示まで" and by["it:IT-01:P1"]["deliverable"] == "与信の内" and "xt:IT-01:P1" not in by
    # 業務は基本設計書と同じ分け方（マスタは画面ごと）。ログインとメニューの画面は共通
    assert by["impl:FN-004"]["scope"] == "医療機関マスタ" and by["impl:SC-01"]["scope"] == "共通"
    assert by["impl:SC-03"]["deliverable"] == "画面の表示と入力"
    assert by["impl:FN-003"]["task"] == "倉庫との連携（バッチ）" and by["impl:FN-003"]["scope"] == "受注"   # バッチは行に書いた業務
    assert sorted(r["key"] for r in rows if r["key"].startswith("impl:FN")) == ["impl:FN-001", "impl:FN-003", "impl:FN-004"]
    assert split["実装"] == 4 and sizes["機能"] == 3 and sizes["画面"] == 5
    # 作業の前後関係（wbs_deps）が人の行を業務で引くときも同じ分け方（マスタは画面ごと）
    import wbs_deps
    m = W.Source(root, W.load(root / W.CATALOG), "design").m
    assert [wbs_deps.business_of(m, f) for f in ("FN-001", "FN-004")] == ["受注", "医療機関マスタ"]
    # 人の行が要件の業務の単位（マスタ管理）で書かれていても当たるよう、分けた業務の次に元の業務でも探す
    assert wbs_deps.business_names(m, "FN-004") == ["医療機関マスタ", "マスタ管理"]
    # 設計に無く要件にだけある機能も、要件の業務の分け方で引く（設計の機能だけで引くと共通に落ち、人の行に当たらない）
    req_only = dict(files)
    req_only["docs/02-design/01-functions/functions.yaml"] = "\n".join(
        x for x in files["docs/02-design/01-functions/functions.yaml"].splitlines() if "id: FN-004" not in x) + "\n"
    (tmp_path / "req_only").mkdir()
    m2 = W.Source(make(tmp_path / "req_only", req_only), W.load(root / W.CATALOG), "design").m
    assert wbs_deps.business_names(m2, "FN-004") == ["医療機関マスタ", "マスタ管理"]


def test_要件の段では想定の画面と機能要件から仮の行を作り_規模は見積と同じ数え方(tmp_path):
    root = _case(tmp_path, design=False)
    rows, _, sizes = W.proposals(root, _plan(root), W.load(root / W.CATALOG), "req")
    fr = yaml.safe_load((root / "docs/01-requirements/03-system/functional-requirements.yaml").read_text(encoding="utf-8"))
    assert sizes == {k: v[0] for k, v in estimate.count_sizes(fr).items()}
    impl = [r for r in rows if r["key"].startswith("impl:")]
    assert all(r["task"].endswith(W.DRAFT) and r["from"] == W.FROM_REQ for r in rows)
    fns = [r for r in impl if r["key"] in ("impl:FN-001", "impl:FN-002", "impl:FN-003")]
    assert len(fns) == 3   # 機能 2（受注登録・与信確認）と外部IF 1 が 1 行ずつ
    assert next(r for r in impl if r["key"] == "impl:FN-001")["task"] == "受注登録（画面）" + W.DRAFT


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
    assert new["task"] == "受注登録（画面）" and new["from"] == W.FROM_DESIGN
    assert sum(1 for x in items if x.get("key") == "impl:FN-001") == 1
    assert plan["wbs"]["split"]["実装"] == 4 and plan["wbs"]["reviewer"] == "SH-01"
    d = W.diff(plan, W.proposals(root, plan, W.load(root / W.CATALOG), "design")[0], "design")
    assert not d["add"] and not d["replace"] and len(d["human"]) == 1
    assert len((root / W.PLAN).read_text(encoding="utf-8")) > len(before)
    # 実績の入った仮の行は置き換えない（差として見せる）
    started = {**draft, "actual_start": "2027-08-02"}
    d2 = W.diff({"wbs": {"items": [started]}}, [new], "design")
    assert not d2["replace"] and d2["differ"]
    # WBS の Excel の原本の形として読める（L4 = 画面・L5 = 機能・L6 = 実装の作業）
    m = wbs_sheet.model(plan)
    sheet = next(sh for sh in m["sheets"] if sh["name"] == "実装")
    l6 = [r for r in sheet["rows"] if r["level"] == 6 and r.get("L5") == "受注登録" and r.get("L4") == "受注登録（画面）"]
    assert [r["L6"] for r in l6] == W.KIND_STEPS["実装"]["steps"]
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


def test_総合テストの名前は観点と要件の_label_が先_問いの文は行の_note_から_L5_のコメントへ(tmp_path):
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
    l5 = [r for sh in m["sheets"] for r in sh["rows"] if r["level"] == 5 and r.get("L5") == "誤りを登録の前に止める"]
    assert l5 and l5[0]["L5_full"] == "誤りの注文を登録の前に止められるか"


def test_大日程に置くフェーズの無い工程の行は_黙って落とさず知らせる(tmp_path, capsys):
    """第 1 階層に内部結合テストはあるが外部結合テストが無いと、外部結合テストの原本のシナリオの行は置く所が無い。黙って落とさず数を出す（独立レビュー F9）。"""
    root = _level_case(tmp_path)
    text = (root / W.PLAN).read_text(encoding="utf-8").replace("label: テスト,", "label: 内部結合テスト,")
    (root / W.PLAN).write_text(text, encoding="utf-8")
    assert W.run(root, "design", False) == 0
    out = capsys.readouterr().out
    assert "外部結合テスト" in out and "置くフェーズが無い" in out, out


def test_前の版の_it_の行は_外部_IF_を通るシナリオなら_xt_の行と同じとみなし_key_を直す():
    """切り直しの前に from-design --write を回しても、前の版の it: の行と新しい xt: の行が二重にならない（独立レビュー S1）。"""
    old = {"key": "it:IT-01:P1", "from": "設計", "phase": "4", "area": "アプリ", "scope": "受注", "task": "注文から出荷指示まで", "deliverable": "与信の内"}
    new = {**old, "key": "xt:IT-01:P1"}
    d = W.diff({"wbs": {"items": [old]}}, [new], "design")
    assert not d["add"] and not d["gone"] and d["rekey"] == [(old, new)]


def test_古い名前の工程の対応と作業の段も効く():
    plan = yaml.safe_load(PLAN)
    plan["wbs"]["phase_kinds"] = {"4": ["結合テスト", "総合テスト"]}
    plan["wbs"]["kind_steps"] = {"結合テスト": ["準備", "実施"]}
    pk = W.phase_kinds(plan)
    assert pk[W.INNER]["phase"] == pk[W.OUTER]["phase"] == "4" and "総合テスト" in pk
    assert W.kind_steps(plan, W.INNER)[0] == ["準備", "実施"] and W.kind_steps(plan, W.OUTER)[0] == ["準備", "実施"]


# ── テストの段の原本（決め 2026-12-25）: 外部結合の行は external-tests.yaml、総合の行は system-tests.yaml から起こす ──
XT_FILE = "docs/02-design/06-tests/external-tests.yaml"
ST_FILE = "docs/02-design/06-tests/system-tests.yaml"
XT_TEXT = """
meta: {title: 外部結合テスト}
items:
  - id: XT-01
    name: 倉庫出荷指示の送信
    interfaces: [IF-01]
    fn: [FN-003]
    patterns:
      - {id: P1, name: 1 時間分を送る, aspect: 正常, steps: [毎時 0 分の送信を待つ], expected: [相手の取り込みの記録が 5 行]}
      - {id: P2, name: 置き場が満杯, aspect: 相手の異常, steps: [相手の置き場を満杯にする], expected: [5 分後に送り直す]}
"""
ST_TEXT = """
meta: {title: 総合テスト}
items:
  - id: ST-01
    name: 電話の注文から出荷まで
    processes: [BP-01]
    patterns:
      - id: P1
        name: 与信の内の注文が出荷まで進む
        outcomes: [BP-01#OC-1]
        steps:
          - {flow: BP-01-S01, who: SH-02, step: 受注を登録する, expected: [受注が確定]}
"""


def _level_case(tmp_path, xt=True, st=True):
    files = dict(DESIGN)
    files["docs/01-requirements/04-plan/plan.yaml"] = PLAN
    if xt:
        files[XT_FILE] = XT_TEXT
    if st:
        files[ST_FILE] = ST_TEXT
    return make(tmp_path, files)


def test_段の原本_外部結合の行は外部結合テストの原本から_結合テストの原本は外部_IF_があっても内部結合(tmp_path):
    root = _level_case(tmp_path)
    rows, _, sizes = W.proposals(root, _plan(root), W.load(root / W.CATALOG), "design")
    by = {r["key"]: r for r in rows}
    assert by["it:IT-01:P1"]["task"] == "注文から出荷指示まで"                  # 外部 IF を持つ IT も内部結合（外の相手は模擬）
    assert "xt:IT-01:P1" not in by
    assert by["xt:XT-01:P1"]["task"] == "倉庫出荷指示の送信" and by["xt:XT-01:P1"]["deliverable"] == "1 時間分を送る"
    assert by["xt:XT-01:P2"]["deliverable"] == "置き場が満杯"
    assert W.scenario_levels(root) == {"IT-01": W.INNER, "XT-01": W.OUTER, "ST-01": "総合テスト"}
    assert sizes["外部結合テストのシナリオ"] == 1 and sizes["総合テストのシナリオ"] == 1


def test_段の原本_総合の行は総合テストの原本から_無ければ全体テスト計画の観点から(tmp_path):
    root = _level_case(tmp_path)
    rows, _, _ = W.proposals(root, _plan(root), W.load(root / W.CATALOG), "design")
    st = [r for r in rows if r["key"].startswith("st:")]
    assert [(r["key"], r["task"], r["deliverable"]) for r in st] == [("st:ST-01:P1", "電話の注文から出荷まで", "与信の内の注文が出荷まで進む")]
    (tmp_path / "old").mkdir()
    old = _level_case(tmp_path / "old", st=False)
    rows, _, _ = W.proposals(old, _plan(old), W.load(old / W.CATALOG), "design")
    assert not any(r["key"].startswith("st:ST-") for r in rows)                # 原本が無ければ前のとおり観点から（観点が無ければ行も無い）
