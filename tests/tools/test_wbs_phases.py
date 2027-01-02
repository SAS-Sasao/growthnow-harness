"""大日程の第 1 階層をフェーズの原本の単位で切り直す（tools/wbs_phases.py。オーナー 2026-12-25「フェーズの単位の切り出しができていない個所ありそうだ」）。

「設計」「テスト」「結合テスト」のように、1 つの行が原本の複数のフェーズを束ねていると、WBS のシート・大日程・全体テスト計画の段が
フェーズの単位でそろわない。束ねた行を原本のフェーズごとの行に分け、番号を振り直し、番号を指す所（WBS の行の phase・after、
大日程の master_schedule、全体テスト計画の levels の wbs、見積の契約の phases）を一緒に直す。
"""
import yaml

import wbs_phases as P
from test_render import make

# 原本の形（name・aliases・WBS で束ねる相手）。原本そのものを使う試験は下の方
PHASES = [
    {"name": "提案"},
    {"name": "要件定義"},
    {"name": "基本設計", "aliases": ["外部設計"]},
    {"name": "詳細設計", "aliases": ["内部設計"]},
    {"name": "実装", "aliases": ["製造"]},
    {"name": "単体テスト", "wbs_group": "実装", "pairs_with": "実装"},
    {"name": "内部結合テスト", "pairs_with": "詳細設計"},
    {"name": "外部結合テスト", "pairs_with": "基本設計"},
    {"name": "総合テスト", "aliases": ["システムテスト"], "pairs_with": "要件定義"},
    {"name": "受入テスト", "aliases": ["受け入れテスト"], "pairs_with": "要件定義"},
    {"name": "移行"},
    {"name": "運用保守"},
]

PLAN = """
meta: {title: PJ 計画, renders_to: [{doc: DOC-P01, part: "1"}]}
master_schedule:
  from: "2027-03"
  to: "2028-01"
  phases:
    - {id: PH-2, name: 要件定義, start: "2027-03", end: "2027-05", wbs: ["1"], gate: req/v1}
    - {id: PH-3, name: 設計, start: "2027-06", end: "2027-08", wbs: ["2"], gate: spec/v1}
    - {id: PH-4, name: 実装（単体のテストを含む）, start: "2027-09", end: "2027-09", wbs: ["3"]}
    - {id: PH-5, name: 結合テスト, start: "2027-10", end: "2027-11", wbs: ["4.1"]}
    - {id: PH-6, name: 総合テスト, start: "2027-11", end: "2027-12", wbs: ["4.2"]}
    - {id: PH-7, name: 受入テスト, start: "2027-12", end: "2027-12", wbs: ["4.3"], gate: 受入}
schedule:
  # ---- 1 要件定義 ----
  - {wbs: "1", task: 要件定義, start: "2027-03-01", end: "2027-05-28"}
  - {wbs: "1.1", task: フェーズゲート 1, start: "2027-05-28", end: "2027-05-28", gate: req/v1}
  # ---- 2 設計 ----
  - {wbs: "2", task: 設計, start: "2027-06-01", end: "2027-08-27", after: ["1.1"]}
  - {wbs: "2.1", task: 受注の設計, start: "2027-06-01", end: "2027-07-30"}
  - {wbs: "2.2", task: フェーズゲート 2：設計の承認, start: "2027-08-27", end: "2027-08-27", gate: spec/v1}
  # ---- 3 実装 ----
  - {wbs: "3", task: 実装（単体のテストを含む）, start: "2027-09-01", end: "2027-09-30", after: ["2.2"]}
  # ---- 4 テスト ----
  - {wbs: "4", task: テスト, start: "2027-10-01", end: "2027-12-20"}
  - {wbs: "4.1", task: 結合テスト, start: "2027-10-01", end: "2027-11-30"}
  - {wbs: "4.1.1", task: 業務のまとまりの間の結合, start: "2027-10-01", end: "2027-11-12"}
  - {wbs: "4.1.2", task: 外部 IF の接続のテスト, start: "2027-10-18", end: "2027-11-30", after: ["4.1.1"]}
  - {wbs: "4.2", task: 総合テスト, start: "2027-11-15", end: "2027-12-10"}
  - {wbs: "4.2.1", task: 業務の通し, start: "2027-11-15", end: "2027-12-10"}
  - {wbs: "4.3", task: 受入テスト（発注元が行う）, start: "2027-12-01", end: "2027-12-17"}
  - {wbs: "4.4", task: フェーズゲート 3：受入, start: "2027-12-20", end: "2027-12-20", gate: 受入}
  # ---- 5 移行 ----
  - {wbs: "5", task: 移行, start: "2027-11-01", end: "2028-01-10"}
  - {wbs: "5.1", task: 移行の予行, start: "2027-11-08", end: "2027-12-17", after: ["4.1"]}
  # ---- 6 プロジェクト管理 ----
  - {wbs: "6", task: プロジェクト管理, start: "2027-03-01", end: "2028-01-31"}
wbs:
  items:
    - {key: "bd:BP-01", from: 設計, phase: "2", area: アプリ, scope: 受注, task: 受注の基本設計, deliverable: 基本設計書（受注）}
    - {key: "dd:FN-001", from: 設計, phase: "2", area: アプリ, scope: 受注, task: 受注登録（画面）, deliverable: 単体テスト仕様書（受注登録）}
    - {key: "impl:FN-001", from: 設計, phase: "3", area: アプリ, scope: 受注, task: 受注登録（画面）, deliverable: 受注登録}
    - {key: "it:IT-01:P1", from: 設計, phase: "4", area: アプリ, scope: 受注, task: 注文から出荷指示まで, deliverable: 与信の内}
    - {key: "st:BR-001", from: 設計, phase: "4", area: アプリ, scope: 受注, task: 受注, deliverable: 注文を登録できるか}
    - {phase: "4", area: 共通, scope: 共通, task: 受入テストの支援, deliverable: 受入テストの記録, after: ["4.2"]}
    - {phase: "5", area: 共通, scope: 移行, task: 移行のリハーサル, deliverable: 1 回目}
"""

TEST_PLAN = """
meta: {title: 全体テスト計画, renders_to: [{doc: DOC-T01, part: "1"}]}
levels:
  - {name: 単体テスト, pairs_with: 詳細設計, purpose: 部品を確かめる, wbs: ["3"]}
  - {name: 結合テスト, pairs_with: 基本設計, purpose: つながりを確かめる, exit: 合格率 95% 以上, wbs: ["4.1"]}
  - {name: 総合テスト, pairs_with: 要件定義, purpose: 業務の通し, wbs: ["4.2"]}
  - {name: 受入テスト, pairs_with: 要件定義, purpose: 発注元が確かめる, gate: 受入, wbs: ["4.3", "4.4"]}
"""

ESTIMATE = """
meta: {title: 見積}
contracts:
  - {name: 準委任（要件定義）, phases: ["1"]}
  - {name: 請負（設計から受入まで）, phases: ["2", "3", "4"]}
"""


def _root(tmp_path, plan=PLAN):
    return make(tmp_path, {"docs/01-requirements/04-plan/plan.yaml": plan,
                           "docs/01-requirements/04-plan/test-plan.yaml": TEST_PLAN,
                           "docs/01-requirements/04-plan/estimate.yaml": ESTIMATE})


def _load(root, rel):
    return yaml.safe_load((root / rel).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 名前から原本のフェーズを引く
def test_名前は原本の名前と別名で引き_束ねた名前は同じ言葉で終わるフェーズを全部引く():
    assert P.match("基本設計", PHASES) == ["基本設計"]
    assert P.match("外部設計", PHASES) == ["基本設計"]
    assert P.match("システムテスト", PHASES) == ["総合テスト"]
    assert P.match("設計", PHASES) == ["基本設計", "詳細設計"]
    assert P.match("結合テスト", PHASES) == ["内部結合テスト", "外部結合テスト"]
    assert P.match("テスト", PHASES) == ["内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト"]   # 単体テストは実装に束ねる
    assert P.match("実装（単体のテストを含む）", PHASES) == ["実装"]
    assert P.match("単体テスト", PHASES) == ["実装"]
    assert P.match("プロジェクト管理", PHASES) == []
    assert P.targets(PHASES) == [p["name"] for p in PHASES if p["name"] != "単体テスト"]


def test_束ねた行の下の行は_候補の中の違いの言葉で振り分ける():
    cands = ["内部結合テスト", "外部結合テスト"]
    assert P.match("外部 IF の接続のテスト", PHASES, within=cands) == ["外部結合テスト"]
    assert P.match("業務のまとまりの間の結合", PHASES, within=cands) == []
    assert P.match("受入テスト（発注元が行う）", PHASES, within=["総合テスト", "受入テスト"]) == ["受入テスト"]
    assert P.match("フェーズゲート 3：受入", PHASES, within=["総合テスト", "受入テスト"]) == ["受入テスト"]


# ---------------------------------------------------------------- 切り直し
def test_束ねた第_1_階層を原本のフェーズごとに分け_原本の順に番号を振り直す(tmp_path):
    plan = yaml.safe_load(PLAN)
    res = P.split(plan, PHASES)
    tops = [(r["wbs"], r["task"]) for r in res.schedule if "." not in r["wbs"]]
    assert tops == [("1", "要件定義"), ("2", "基本設計"), ("3", "詳細設計"), ("4", "実装（単体のテストを含む）"), ("5", "内部結合テスト"),
                    ("6", "外部結合テスト"), ("7", "総合テスト"), ("8", "受入テスト（発注元が行う）"), ("9", "移行"), ("10", "プロジェクト管理")]
    # 第 1 階層に上げた行（4.3 受入テスト（発注元が行う））は人の書いた行なので、名前を原本の名前に書き換えない（rev104 指摘 1・統括の決め 2026-12-25）
    by = {r["task"]: r for r in res.schedule}
    # 束ねた行の下の行: 違いの言葉で振り分け、当たらなければ候補の最初、ゲートは候補の最後
    assert by["受注の設計"]["wbs"] == "2.1"
    assert by["フェーズゲート 2：設計の承認"]["wbs"] == "3.1"
    assert by["業務のまとまりの間の結合"]["wbs"] == "5.1" and by["外部 IF の接続のテスト"]["wbs"] == "6.1"
    assert by["業務の通し"]["wbs"] == "7.1"                       # 総合テストの行は第 1 階層に上がり、その下はそのまま 1 段上がる
    assert by["フェーズゲート 3：受入"]["wbs"] == "8.1"
    assert by["移行の予行"]["wbs"] == "9.1"
    # 前の番号 → 新しい番号。消えた束ねの行（設計・テスト・結合テスト）は分けた先の最初の行
    assert res.renumber["2.2"] == "3.1" and res.renumber["4.1.2"] == "6.1" and res.renumber["5.1"] == "9.1" and res.renumber["6"] == "10"
    assert res.renumber["4.1"] == "5" and res.renumber["4.2"] == "7"
    # 番号を指す所も直る
    assert by["外部 IF の接続のテスト"]["after"] == ["5.1"]
    assert by["移行の予行"]["after"] == ["5", "6"]                 # 束ねの行を指す先行は、分けた先の全部
    assert by["実装（単体のテストを含む）"]["after"] == ["3.1"]
    # 分けた行の期間: 下の行の期間（里程標とゲートは数えない）。下の行の無いフェーズは、前後のフェーズの間の空き
    # （束ねた行の期間の中。等分すると、下の行の期間が上の行からはみ出す）
    assert (by["内部結合テスト"]["start"], by["内部結合テスト"]["end"]) == ("2027-10-01", "2027-11-12")
    assert (by["外部結合テスト"]["start"], by["外部結合テスト"]["end"]) == ("2027-10-18", "2027-11-30")
    assert by["基本設計"]["start"] == "2027-06-01" and by["詳細設計"]["end"] == "2027-08-27"
    assert by["基本設計"]["end"] < by["詳細設計"]["start"]
    assert (by["基本設計"]["end"], by["詳細設計"]["start"]) == ("2027-07-30", "2027-07-31")
    assert any("受注の設計" in n for n in res.notes)                # 候補の最初に置いた行は、人が確かめるように知らせる


def test_詳細な_WBS_の行は_key_の工程か名前でフェーズを決める(tmp_path):
    res = P.split(yaml.safe_load(PLAN), PHASES)
    ph = {x.get("key") or x["task"]: x["phase"] for x in res.items}
    assert ph == {"bd:BP-01": "2", "dd:FN-001": "3", "impl:FN-001": "4", "it:IT-01:P1": "5", "st:BR-001": "7",
                  "受入テストの支援": "8", "移行のリハーサル": "9"}
    assert next(x for x in res.items if x["task"] == "受入テストの支援")["after"] == ["7"]


def test_工程も名前も引けない行は_始まりの日を含むフェーズに置く(tmp_path):
    plan = yaml.safe_load(PLAN)
    plan["wbs"]["items"] += [
        {"phase": "4", "area": "インフラ", "scope": "基盤", "task": "非機能の確認と脆弱性の診断", "deliverable": "診断の報告",
         "start": "2027-11-20", "end": "2027-11-30"},
        {"phase": "4", "area": "アプリ", "scope": "共通", "task": "業務のまとまりの間の確認", "deliverable": "確認の結果",
         "start": "2027-10-01", "end": "2027-11-12"}]
    res = P.split(plan, PHASES)
    ph = {x["task"]: x["phase"] for x in res.items}
    assert ph["非機能の確認と脆弱性の診断"] == "7"    # 総合テスト（2027-11-15〜12-10）
    assert ph["業務のまとまりの間の確認"] == "5"      # 内部結合テスト（2027-10-01〜11-12）
    assert any("非機能の確認と脆弱性の診断" in n and "期間" in n for n in res.notes)


def test_大日程のフェーズと全体テスト計画の段も同じ単位に分ける(tmp_path):
    res = P.split(yaml.safe_load(PLAN), PHASES, test_plan=yaml.safe_load(TEST_PLAN))
    ms = [(p["id"], p["name"], p["wbs"]) for p in res.master_schedule["phases"]]
    assert ms == [("PH-2", "要件定義", ["1"]), ("PH-3", "基本設計", ["2"]), ("PH-8", "詳細設計", ["3"]), ("PH-4", "実装（単体のテストを含む）", ["4"]),
                  ("PH-5", "内部結合テスト", ["5"]), ("PH-9", "外部結合テスト", ["6"]), ("PH-6", "総合テスト", ["7"]), ("PH-7", "受入テスト", ["8"])]
    gates = {p["name"]: p.get("gate") for p in res.master_schedule["phases"]}
    assert gates["基本設計"] is None and gates["詳細設計"] == "spec/v1"   # ゲートは分けた先の最後
    lv = [(x["name"], x.get("pairs_with"), x["wbs"]) for x in res.test_plan["levels"]]
    assert lv == [("単体テスト", "詳細設計", ["4"]), ("内部結合テスト", "詳細設計", ["5"]), ("外部結合テスト", "基本設計", ["6"]),
                  ("総合テスト", "要件定義", ["7"]), ("受入テスト", "要件定義", ["8", "8.1"])]
    assert all(x.get("exit") == "合格率 95% 以上" for x in res.test_plan["levels"] if x["name"].endswith("結合テスト"))
    assert any("内部結合テスト" in n and "外部結合テスト" in n for n in res.notes)   # 分けた段の目的と範囲は、人が書き分ける


def test_書くと計画と全体テスト計画と見積の契約を直し_二度目は何もしない(tmp_path):
    root = _root(tmp_path)
    assert P.run(root, True, PHASES) == 0
    plan, tp, est = (_load(root, f"docs/01-requirements/04-plan/{f}") for f in ("plan.yaml", "test-plan.yaml", "estimate.yaml"))
    assert [r["task"] for r in plan["schedule"] if "." not in r["wbs"]][1:4] == ["基本設計", "詳細設計", "実装（単体のテストを含む）"]
    assert [x["phase"] for x in plan["wbs"]["items"]] == ["2", "3", "4", "5", "7", "8", "9"]
    assert [x["name"] for x in tp["levels"]] == ["単体テスト", "内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト"]
    assert est["contracts"][1]["phases"] == ["2", "3", "4", "5", "6", "7", "8"]
    text = (root / "docs/01-requirements/04-plan/plan.yaml").read_text(encoding="utf-8")
    assert "# ---- 5 内部結合テスト ----" in text and "# ---- 4 テスト ----" not in text   # 区切りの注記も新しい番号
    assert "renders_to" in text.splitlines()[1]   # ほかの節は崩さない
    again = (root / "docs/01-requirements/04-plan/plan.yaml").read_text(encoding="utf-8")
    assert P.run(root, True, PHASES) == 0
    assert (root / "docs/01-requirements/04-plan/plan.yaml").read_text(encoding="utf-8") == again


def test_分けなくてよい大日程は何も変えない(tmp_path):
    plan = yaml.safe_load(PLAN)
    res = P.split(P.split(plan, PHASES).as_plan(plan), PHASES)
    assert not res.changed and res.renumber == {}


def test_振り分けは人が番号で決められる(tmp_path):
    res = P.split(yaml.safe_load(PLAN), PHASES, assign={"2.1": "詳細設計"})
    assert next(r for r in res.schedule if r["task"] == "受注の設計")["wbs"] == "3.1"


# ---------------------------------------------------------------- 原本を使う
def test_原本のフェーズの並びで切り直す():
    """原本から読んだフェーズでも、束ねた行は分かれ、原本の順に並ぶ（原本を変えれば並びも変わる）。"""
    phases = P.load_phases()
    tops = [r["task"] for r in P.split(yaml.safe_load(PLAN), phases).schedule if "." not in r["wbs"]]
    tops = [(P.match(n, phases) if len(P.match(n, phases)) == 1 else [n])[0] for n in tops]   # 人の書いた名前は残る（rev104 指摘 1）
    names = P.targets(phases)
    hit = [n for n in names if n in tops]
    assert hit == [n for n in names if n in hit]   # 原本の順
    assert {"基本設計", "詳細設計", "内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト"} <= set(hit)


# ---------------------------------------------------------------- 確かめ（spec_check の W12）
def test_W12_束ねた第_1_階層と原本の順でない並びを知らせる():
    got = P.check(yaml.safe_load(PLAN), PHASES)
    assert all(lv == "warn" and code == "W12" for lv, code, _ in got)
    msgs = [m for _, _, m in got]
    assert any("「設計」" in m and "基本設計・詳細設計" in m for m in msgs)
    assert any("「テスト」" in m and "内部結合テスト・外部結合テスト・総合テスト・受入テスト" in m for m in msgs)
    assert any("wbs_plan.py phases" in m for m in msgs)   # 直し方
    fixed = P.split(yaml.safe_load(PLAN), PHASES).as_plan(yaml.safe_load(PLAN))
    assert P.check(fixed, PHASES) == []
    swapped = yaml.safe_load(PLAN)
    swapped["schedule"] = [{"wbs": "1", "task": "詳細設計"}, {"wbs": "2", "task": "基本設計"}]
    assert any("原本の順" in m for _, _, m in P.check(swapped, PHASES))


def test_W12_は確かめの段の表にある():
    levels = yaml.safe_load((P.ROOT / "templates/standards/check-levels.yaml").read_text(encoding="utf-8"))
    assert levels["levels"]["W12"]["level"] == "中"


def test_見本の_WBS_は原本のフェーズの単位で切れている():
    sample = yaml.safe_load((P.ROOT / "templates/sheets/sample-wbs.yaml").read_text(encoding="utf-8"))
    assert P.check(sample, P.load_phases()) == []


def test_下の行の無いフェーズは期間を決め直すよう知らせる():
    res = P.split(yaml.safe_load(PLAN), PHASES)
    msg = [n for n in res.notes if "詳細設計" in n and "下の行が無い" in n]
    assert msg and "2027-07-31" in msg[0] and "2027-08-27" in msg[0]
    assert not [n for n in res.notes if "内部結合テスト" in n and "下の行が無い" in n]


# ---------------------------------------------------------------- 名前の引き方の穴（独立レビュー S2・F3・F9）
def test_開発も実装と読み_束ねの言葉は語の頭にあるときだけ束ねとみなす():
    phases = P.load_phases()
    assert P.match("開発", phases) == ["実装"]                                         # S2: 前の道具は「開発」を実装と読んでいた
    assert P.match("設計・開発", phases) == ["基本設計", "詳細設計", "実装"]           # 名前と束ねの言葉が並ぶ
    assert P.match("結合テスト・総合テスト", phases) == ["内部結合テスト", "外部結合テスト", "総合テスト"]
    for name in ("運用テスト", "性能テスト", "連結テスト", "負荷テスト", "システム設計書の作成"):   # F3: 別の語が前に付く名前は束ねでない
        assert P.match(name, phases) == [], name
    assert P.match("テスト", phases) == ["内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト"]
    assert P.match("移行の設計", phases) == ["基本設計", "詳細設計"]
    assert P.match("受注の設計", phases, within=["基本設計", "詳細設計"]) == ["基本設計", "詳細設計"]


def test_束ねた行は_第_1_階層にもうあるフェーズを作らない():
    """「テスト」の隣に「受入テスト」が第 1 階層にあれば、テストは内部結合・外部結合・総合だけに分ける（同じフェーズを 2 度作らない。F3）。"""
    plan = {"schedule": [
        {"wbs": "1", "task": "テスト", "start": "2027-10-01", "end": "2027-12-10"},
        {"wbs": "1.1", "task": "結合テスト", "start": "2027-10-01", "end": "2027-11-12"},
        {"wbs": "1.2", "task": "総合テスト", "start": "2027-11-15", "end": "2027-12-10"},
        {"wbs": "2", "task": "受入テスト", "start": "2027-12-13", "end": "2027-12-24"},
        {"wbs": "3", "task": "運用テスト", "start": "2027-12-27", "end": "2027-12-28"},
    ]}
    res = P.split(plan, P.load_phases())
    tops = [r["task"] for r in res.schedule if "." not in r["wbs"]]
    assert tops == ["内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト", "運用テスト"]


def test_W12_外部結合テストの原本のシナリオがあるのに外部結合テストのフェーズが無ければ知らせる(tmp_path):
    from test_design_books import DESIGN
    from test_wbs_plan import XT_FILE, XT_TEXT
    plan = ("schedule:\n  - {wbs: \"1\", task: 基本設計}\n  - {wbs: \"2\", task: 詳細設計}\n  - {wbs: \"3\", task: 実装}\n"
            "  - {wbs: \"4\", task: 内部結合テスト}\n  - {wbs: \"5\", task: 総合テスト}\nwbs:\n  items: []\n")
    root = make(tmp_path, {**DESIGN, XT_FILE: XT_TEXT, "docs/01-requirements/04-plan/plan.yaml": plan})
    got = P.check_kinds(root, yaml.safe_load(plan))
    assert got and got[0][:2] == ("warn", "W12") and "外部結合テスト" in got[0][2] and "1" in got[0][2], got   # F9: 行の数も出す
    (tmp_path / "it_only").mkdir()   # 結合テストの原本だけ（外部 IF を通っても内部結合）なら、外部結合のフェーズは求めない
    assert P.check_kinds(make(tmp_path / "it_only", {**DESIGN, "docs/01-requirements/04-plan/plan.yaml": plan}), yaml.safe_load(plan)) == []
    ok = plan.replace('  - {wbs: "5", task: 総合テスト}', '  - {wbs: "5", task: 外部結合テスト}\n  - {wbs: "6", task: 総合テスト}')
    assert P.check_kinds(root, yaml.safe_load(ok)) == []


def test_W12_大日程がまだ無ければ_シナリオの置き場を知らせない(tmp_path):
    """大日程（plan.yaml の schedule）が無い案件（設計の凍結の直前の見本など）では、置くフェーズが無いとは言わない
    （CI の test_frozen_sample で、plan.yaml の無い見本に W12 がエラーで出た）。"""
    from test_design_books import DESIGN
    root = make(tmp_path, dict(DESIGN))
    assert P.check_kinds(root, {}) == []
    assert P.check_kinds(root, {"wbs": {"items": []}}) == []


def test_W12_束ねた第_1_階層でシナリオの置き場が無いときは_切り直しの道具を次の手として出す(tmp_path):
    from test_design_books import DESIGN
    plan = ("schedule:\n  - {wbs: \"1\", task: 設計}\n  - {wbs: \"2\", task: 実装}\n  - {wbs: \"3\", task: テスト}\nwbs:\n  items: []\n")
    root = make(tmp_path, {**DESIGN, "docs/01-requirements/04-plan/plan.yaml": plan})
    doc = yaml.safe_load(plan)
    got = P.check(doc, P.load_phases(root)) + P.check_kinds(root, doc)
    assert got and all(P.CMD in m for _, _, m in got), got   # 同期の後・切り直しの前に出る W12 は、どれも次の手（切り直しの道具）を出す


# ---------------------------------------------------------------- 引き継ぎの漏れ（独立レビュー S1・F1・F2・F4）
def test_切り直しは_wbs_の_phase_kinds_の番号と工程の名前も直す():
    plan = yaml.safe_load(PLAN)
    plan["wbs"]["phase_kinds"] = {"2": ["基本設計", "詳細設計"], "3": "実装", "4": ["結合テスト", "総合テスト"], "5": "移行"}
    res = P.split(plan, PHASES)
    tops = {r["wbs"]: r["task"] for r in res.schedule if "." not in r["wbs"]}
    pk = res.phase_kinds
    assert pk is not None
    assert pk.get("4") == "実装" and pk.get("9") == "移行", pk        # 番号の変わった行は新しい番号
    assert not {"2", "3", "5", "6", "7"} & {k for k in pk if pk[k] != tops.get(k)}, pk   # 分けた行は名前で引けるので外す
    assert all(v in [p["name"] for p in PHASES] for vs in pk.values() for v in (vs if isinstance(vs, list) else [vs]))


def test_全体テスト計画の段だけが束ねでも_書くと分ける(tmp_path):
    plan = yaml.safe_load(PLAN)
    fixed = P.split(plan, PHASES).as_plan(plan)
    root = make(tmp_path, {"docs/01-requirements/04-plan/plan.yaml": yaml.safe_dump(fixed, allow_unicode=True, sort_keys=False),
                           "docs/01-requirements/04-plan/test-plan.yaml": TEST_PLAN})
    assert P.check_levels(_load(root, "docs/01-requirements/04-plan/test-plan.yaml"), PHASES)
    assert P.run(root, True, PHASES) == 0
    tp = _load(root, "docs/01-requirements/04-plan/test-plan.yaml")
    assert [x["name"] for x in tp["levels"]] == ["単体テスト", "内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト"]
    assert P.check_levels(tp, PHASES) == []


LEDGER = """
meta: {{title: フェーズ完了台帳}}
phases:
  - id: PH-3
    name: 設計
    status: {status}
    gate: spec/v1
conditions:
  - {{id: PH-3-C1, phase: PH-3, check: ゲートの記録, text: フェーズゲートを通した記録がある, result: 未確認, evidence: ""}}
"""


def test_承認したフェーズを分けるときは_台帳を変えずに止める(tmp_path):
    root = _root(tmp_path)
    (root / "docs/00-project").mkdir(parents=True, exist_ok=True)
    (root / "docs/00-project/phases.yaml").write_text(LEDGER.format(status="承認済"), encoding="utf-8")
    before = (root / "docs/01-requirements/04-plan/plan.yaml").read_text(encoding="utf-8")
    assert P.run(root, True, PHASES) == 1
    assert (root / "docs/01-requirements/04-plan/plan.yaml").read_text(encoding="utf-8") == before


def test_台帳は分けたフェーズの名前とゲートに合わせ_新しいフェーズの行を足す(tmp_path):
    root = _root(tmp_path)
    (root / "docs/00-project").mkdir(parents=True, exist_ok=True)
    (root / "docs/00-project/phases.yaml").write_text(LEDGER.format(status="実施中"), encoding="utf-8")
    assert P.run(root, True, PHASES) == 0
    led = _load(root, "docs/00-project/phases.yaml")
    rows = {r["id"]: r for r in led["phases"]}
    assert rows["PH-3"]["name"] == "基本設計" and not rows["PH-3"].get("gate")
    assert rows["PH-8"]["name"] == "詳細設計" and rows["PH-8"]["gate"] == "spec/v1"
    c1 = next(c for c in led["conditions"] if c["id"] == "PH-3-C1")
    assert c1["result"] == "対象外" and "PH-8" in c1["evidence"]                 # ゲートは詳細設計へ移った
    assert any(c["phase"] == "PH-8" and c["check"] == "ゲートの記録" for c in led["conditions"])


# ---------------------------------------------------------------- 期間（独立レビュー S3）
def test_下の大日程の行が無いフェーズの期間は_そこに入る_WBS_の行の日付から決める():
    plan = yaml.safe_load(PLAN)
    for x in plan["wbs"]["items"]:
        if x.get("key") == "dd:FN-001":
            x["start"], x["end"] = "2027-07-01", "2027-08-20"
        if x.get("key") == "bd:BP-01":
            x["start"], x["end"] = "2027-06-01", "2027-08-10"
    res = P.split(plan, PHASES)
    by = {r["task"]: r for r in res.schedule}
    assert (by["詳細設計"]["start"], by["詳細設計"]["end"]) == ("2027-07-01", "2027-08-27")   # 行の最初の日とゲートの日
    assert (by["基本設計"]["start"], by["基本設計"]["end"]) == ("2027-06-01", "2027-08-10")   # 大日程の下の行と WBS の行の両方を覆う
    assert not [n for n in res.notes if "詳細設計" in n and "下の行が無い" in n]
