"""WBS の作業の前後関係（tools/wbs_deps.py・spec_check の W5・wbs_plan.py deps。オーナー指摘 110）。

先に終わっていないと始められない作業（受注の登録の実装は商品のマスタの実装の後、など）を、人が書いた after と、
設計の CRUD・機能要件のデータの行から導いた先行で確かめる。直しは wbs.items だけ（並べ替えと、後ろへのずらし）。
"""
import copy
import datetime as dt

import yaml

import wbs_deps as D
import wbs_plan as W
from test_render import make

D0 = dt.date

REQ = {
    "docs/01-requirements/02-business/business-requirements.yaml": """
        processes:
          - {id: BP-01, name: 受注}
          - {id: BP-07, name: マスタの管理}
        items:
          - {id: BR-001, process: BP-01}
          - {id: BR-018, process: BP-07}
    """,
    "docs/01-requirements/03-system/functional-requirements.yaml": """
        items:
          - {id: FN-001, name: 受注の登録, kind: 機能, br: [BR-001]}
          - {id: FN-009, name: 受注の照会, kind: 機能, br: [BR-001]}
          - {id: FN-034, name: 商品のマスタの管理, kind: 機能, br: [BR-018]}
          - {id: FN-035, name: 商品のマスタ, kind: データ, br: [BR-018], inputs: [商品のマスタの管理], outputs: [受注の登録]}
          - {id: FN-050, name: 売上のデータ, kind: データ, inputs: [受注の登録, 受注の照会], outputs: [商品のマスタの管理]}
    """,
}

PLAN = """
schedule:
  - {wbs: "1", label: 要件定義, start: 2027-03-01, end: 2027-05-31}
  - {wbs: "2", label: 設計, start: 2027-06-01, end: 2027-07-30}
  - {wbs: "3", label: 実装, start: 2027-08-02, end: 2027-10-29, after: ["2"]}
wbs:
  holidays:
    - {date: 2027-09-20, name: 敬老の日}
  items:
    # ---- 3 実装 ----
    - {phase: "3", area: アプリ, scope: 受注, task: 受注の実装, deliverable: ソース（受注）, by: SH-02, start: 2027-08-02, end: 2027-09-03}
    - phase: "3"   # ブロックの形の行
      area: アプリ
      scope: マスタ
      task: マスタの実装
      deliverable: ソース（マスタ）
      by: SH-02
      start: 2027-08-02
      end: 2027-09-17
    # 区切りのコメント（動かさない）
    - {phase: "3", area: インフラ, scope: 基盤, task: 環境の構築, deliverable: 記録, by: SH-02, start: 2027-08-02, end: 2027-08-13, steps: []}
"""


def _root(tmp_path, plan=PLAN, extra=None):
    files = {**REQ, "docs/01-requirements/04-plan/plan.yaml": plan, **(extra or {})}
    return make(tmp_path, files)


def _plan(root):
    return yaml.safe_load((root / W.PLAN).read_text(encoding="utf-8"))


def test_人が書いた_after_の破れ_輪_無い_ID_同じ_key_と並びの逆():
    plan = yaml.safe_load("""
schedule:
  - {wbs: "1", label: 実装, start: 2027-08-02, end: 2027-10-29}
  - {wbs: "1.1", task: 先の作業, start: 2027-08-02, end: 2027-08-20, depends_on: ["1.2"]}
  - {wbs: "1.2", task: 後の作業, start: 2027-08-10, end: 2027-08-31, after: ["1.1"]}
wbs:
  items:
    - {key: b, phase: "1", area: アプリ, scope: 受注, task: 受注, deliverable: ソース, start: 2027-08-02, end: 2027-08-31, after: [a, 無い行]}
    - {key: a, phase: "1", area: アプリ, scope: マスタ, task: マスタ, deliverable: ソース, start: 2027-08-02, end: 2027-08-20}
    - {key: a, phase: "1", area: アプリ, scope: マスタ, task: マスタ, deliverable: ソースの 2, start: 2027-08-02, end: 2027-08-20}
""")
    got = D.check(plan)
    errs = [m for lv, c, m in got if lv == "error" and c == "W5"]
    warns = [m for lv, c, m in got if lv == "warn" and c == "W5"]
    assert any("key「a」の行が 2 つ" in m for m in errs)
    assert any("after「無い行」" in m for m in errs)
    assert any("輪になって" in m and "大日程 1.1" in m and "大日程 1.2" in m for m in errs)   # depends_on も after として読む
    # 日付の破れ: 後の行の名前・先の行の名前・なぜ先行か（人が書いた after）を出す
    hit = next(m for m in errs if "1-1-1-1-1 受注 / ソース" in m and "予定の開始 2027-08-02" in m)
    assert "1-1-2-1-1 マスタ / ソース" in hit and "人が書いた先行（after）" in hit and "deps --write" in hit
    # 並びの逆（Excel で後の行が上）は警告。輪の中の組は並びを言わない
    assert any(m.startswith("「1-1-1-1-1 受注 / ソース」が、先に要る「1-1-2-1-1 マスタ / ソース」より上") for m in warns)
    assert not any("大日程 1.1" in m for m in warns)


def test_同じ日に終わって始まるのは破れでない_大日程の破れは人が直す():
    plan = yaml.safe_load("""
schedule:
  - {wbs: "1", task: A, start: 2027-08-02, end: 2027-08-20}
  - {wbs: "2", task: B, start: 2027-08-20, end: 2027-08-31, after: ["1"]}
  - {wbs: "3", task: C, start: 2027-08-10, end: 2027-08-31, after: ["1"]}
""")
    errs = [m for lv, _, m in D.check(plan) if lv == "error"]
    assert len(errs) == 1 and "大日程 3 C" in errs[0] and "人が直す" in errs[0]
    fx = D.plan_fix(plan)
    assert not fx["moves"] and len(fx["schedule"]) == 1


def test_原本から導く_受注の登録の実装は商品のマスタの管理の実装の後(tmp_path):
    root = _root(tmp_path)
    plan = _plan(root)
    got = D.check(plan, root)
    errs = [m for lv, c, m in got if lv == "error" and c == "W5"]
    hit = [m for m in errs if m.startswith("「3-1-1-1-1 受注の実装 / ソース（受注）」")]
    assert len(hit) == 1
    m = hit[0]
    assert "「3-1-2-1-1 マスタの実装 / ソース（マスタ）」の予定の終了 2027-09-17" in m
    assert "「受注の登録」は「商品のマスタ」を使う（機能要件のデータ「商品のマスタ」）" in m
    assert "作るのは「商品のマスタの管理」だけ" in m
    assert any(lv == "warn" and "3-1-1-1-1 受注の実装" in x and "より上の行" in x for lv, _, x in got)
    # 作り手が 2 つのデータ（売上のデータ）からは導かない。知らせだけ
    c = D.collect(plan, root)
    assert not any("売上" in e.why for e in c["edges"])
    assert any("売上のデータ" in n and "2 つ" in n for n in c["notes"])
    # 基盤の行（業務に当たらない）には何もつながない
    assert not any("環境の構築" in m for m in errs)


def test_設計の_CRUD_があれば作り手は_CRUD_から_同じ画面の機能どうしは導かない(tmp_path):
    design = {
        "docs/02-design/01-functions/functions.yaml": """
            items:
              - {id: FN-001, name: 受注の登録}
              - {id: FN-009, name: 受注の照会}
              - {id: FN-034, name: 商品のマスタの管理}
        """,
        "docs/02-design/04-data/crud.yaml": """
            items:
              - {fn: FN-001, entity: 受注, ops: C}
              - {fn: FN-009, entity: 受注, ops: R}
              - {fn: FN-034, entity: 商品, ops: CRU}
              - {fn: FN-001, entity: 商品, ops: R}
        """,
    }
    plan = PLAN.replace("""    # 区切りのコメント（動かさない）""", """    - {key: 'impl:FN-001', from: 設計, phase: '3', area: アプリ, scope: 受注, task: 受注の登録（画面）, deliverable: 受注の登録, start: 2027-08-02, end: 2027-08-13}
    - {key: 'impl:FN-009', from: 設計, phase: '3', area: アプリ, scope: 受注, task: 受注の登録（画面）, deliverable: 受注の照会, start: 2027-08-02, end: 2027-08-13}
    - {key: 'impl:FN-034', from: 設計, phase: '3', area: アプリ, scope: マスタの管理, task: 商品（画面）, deliverable: 商品のマスタの管理, start: 2027-08-02, end: 2027-08-13}
    # 区切りのコメント（動かさない）""")
    root = _root(tmp_path, plan, design)
    c = D.collect(_plan(root), root)
    pairs = {(e.pred, e.succ): e.why for e in c["edges"]}
    # 商品（CRUD の名前）と「商品のマスタ」（機能要件）を同じデータとして突き合わせ、作り手は CRUD の C
    assert "設計の CRUD（R）" in pairs[("impl:FN-034", "impl:FN-001")] and "「商品」を作るのは「商品のマスタの管理」だけ" in pairs[("impl:FN-034", "impl:FN-001")]
    # 照会は受注を読むが、登録と同じ画面（L3）の行なので導かない
    assert ("impl:FN-001", "impl:FN-009") not in pairs
    # 機能 → 行: impl の key の行があればそれだけ（同じ業務の人の大まかな行とは重なるので使わない）
    by = {n.id: n for n in c["nodes"]}
    assert by["#0"].name.startswith("受注の実装") and by["#1"].name.startswith("マスタの実装")
    assert not {("impl:FN-034", "#0"), ("#1", "impl:FN-001"), ("#1", "#0")} & set(pairs)
    # impl の行が無い機能は、作業範囲が業務と同じ（同じ名前が無ければ頭が当たる「マスタ」⊂「マスタの管理」）人の行で見る
    plan2 = _plan(root)
    plan2["wbs"]["items"] = [x for x in plan2["wbs"]["items"] if x.get("key") != "impl:FN-034"]
    pairs2 = {(e.pred, e.succ) for e in D.collect(plan2, root)["edges"]}
    assert ("#1", "impl:FN-001") in pairs2


def test_直す_並べ替えと後ろへのずらし_コメントと書き方は崩さない(tmp_path):
    root = _root(tmp_path)
    path = root / W.PLAN
    before = path.read_text(encoding="utf-8")
    # 人が書いた日付は既定では動かさず知らせる（proposals）。--move-human で動かす
    fx0 = D.plan_fix(_plan(root), root)
    assert not fx0["moves"] and [n.name for n, *_ in fx0["proposals"]] == ["受注の実装 / ソース（受注）"]
    fx = D.plan_fix(_plan(root), root, move_human=True)
    assert [(n.name, ns, ne) for n, _, _, ns, ne, _ in fx["moves"]] == [
        ("受注の実装 / ソース（受注）", D0(2027, 9, 21), D0(2027, 10, 25))]   # 9/17 の次の営業日（9/18-19 は土日・9/20 は休日）。期間 25 営業日を保つ
    assert fx["moves"][0][0].human
    n_mv, n_ro, fail = D.write(path, fx)
    assert (n_mv, n_ro, fail) == (1, 1, [])
    after = path.read_text(encoding="utf-8")
    lines = after.splitlines()
    # マスタの行（ブロックの形・コメントつき）が受注の行の上に来た。区切りのコメントと見出しのコメントはその場所のまま
    assert lines.index("    # ---- 3 実装 ----") < lines.index('    - phase: "3"   # ブロックの形の行') < next(
        i for i, ln in enumerate(lines) if "受注の実装" in ln) < lines.index("    # 区切りのコメント（動かさない）")
    assert "start: 2027-09-21, end: 2027-10-25" in after and after.count("2027-09-17") == 1   # マスタの終了は動かさない
    assert len(before.splitlines()) == len(lines)
    plan = _plan(root)
    assert not [m for lv, _, m in D.check(plan, root) if lv == "error"]
    assert not [m for lv, _, m in D.check(plan, root) if lv == "warn"]
    # 2 回目は何もしない
    fx2 = D.plan_fix(plan, root, move_human=True)
    assert not fx2["moves"] and not fx2["ops"]


def test_実績のある行と作業ごとに日付を書いた行は動かさない_作業の日付は替えない(tmp_path):
    plan = PLAN.replace("start: 2027-08-02, end: 2027-09-03}", "start: 2027-08-02, end: 2027-09-03, actual_start: 2027-08-02}")
    root = _root(tmp_path, plan)
    fx = D.plan_fix(_plan(root), root)
    assert not fx["moves"] and fx["kept"] and "実績" in fx["kept"][0][1]
    # ブロックの形の行の steps の中の start は替えない（行の直下の鍵だけ）
    text = """    - phase: "3"
      start: 2027-08-02
      end: 2027-08-31
      steps:
        - {step: 作成, start: 2027-08-02}"""
    out, ok = D.set_date(text, "start", D0(2027, 8, 2), D0(2027, 9, 1), "    ")
    assert ok and out.count("2027-09-01") == 1 and "{step: 作成, start: 2027-08-02}" in out
    flow = "    - {phase: '3', start: '2027-08-02', steps: [{step: 作成, start: '2027-08-02'}]}"
    out, ok = D.set_date(flow, "start", D0(2027, 8, 2), D0(2027, 9, 1), "    ")
    assert ok and out == "    - {phase: '3', start: '2027-09-01', steps: [{step: 作成, start: '2027-08-02'}]}"


def test_wbs_plan_deps_は破れを見せ_write_で直す_spec_check_の_W5(tmp_path, capsys):
    import spec_check
    root = _root(tmp_path)
    assert W.main(["deps", "--root", str(root)]) == 1   # 破れ（エラー）があれば 1
    out = capsys.readouterr().out
    assert "原本から導いた 1" in out and "知らせる【人が書いた日付・動かしていない】" in out and "--move-human" in out and "--write で" in out
    rep = spec_check.run(root, None, False)
    w5 = [x for x in rep.items if x["code"] == "W5"]
    assert any(x["level"] == "error" and "受注の実装" in x["msg"] for x in w5)
    # --write だけでは人が書いた日付は動かさない（並べ替えだけ書き、破れは残る）
    assert W.main(["deps", "--root", str(root), "--write"]) == 0
    out = capsys.readouterr().out
    assert "人が書いた日付 0）" in out and "直した後の破れ: エラー 1 件" in out
    assert W.main(["deps", "--root", str(root), "--write", "--move-human"]) == 0
    out = capsys.readouterr().out
    assert "人が書いた日付 1）" in out and "直した後の破れ: エラー 0 件" in out
    assert W.main(["deps", "--root", str(root)]) == 0


def test_番号と並びは_WBS_の_Excel_と同じ_領域の段の下に作業範囲をまとめる():
    import wbs_sheet
    plan = yaml.safe_load("""
schedule:
  - {wbs: "4", label: 実装, start: 2027-08-02, end: 2027-10-29}
wbs:
  items:
    - {key: a, phase: "4", area: アプリ, scope: 受注, task: 受注, deliverable: ソース, start: 2027-08-02, end: 2027-08-31}
    - {key: b, phase: "4", area: インフラ, scope: 基盤, task: 環境, deliverable: 記録, start: 2027-08-02, end: 2027-08-31}
    - {key: c, phase: "4", area: アプリ, scope: マスタ, task: マスタ, deliverable: ソース, start: 2027-08-02, end: 2027-08-31}
    - {key: d, phase: "4", area: アプリ, scope: 受注, task: 受注, deliverable: 試験, start: 2027-08-02, end: 2027-08-31}
""")
    by_id, nodes, _ = D.nodes_of(plan)
    mine = [n.num for n in sorted((n for n in nodes if n.kind == "item"), key=lambda n: n.pos[1:])]
    excel = [r["wbs"] for sh in wbs_sheet.model(plan)["sheets"] for r in sh["rows"] if r["level"] == 5]
    assert mine == excel == ["4-1-1-1-1", "4-1-1-1-2", "4-1-2-1-1", "4-2-1-1-1"]
    assert by_id["c"].num == "4-1-2-1-1" and by_id["b"].num == "4-2-1-1-1"
    # 領域をまたぐ先行（受注が基盤の後）は並びを見ない（並行に進む組）。同じ領域の中（受注がマスタの後）は作業範囲ごと上へ
    plan["wbs"]["items"][0]["after"] = ["b"]
    assert D.plan_fix(plan)["ops"] == [] and not [m for lv, _, m in D.check(plan) if lv == "warn"]
    plan["wbs"]["items"][0]["after"] = ["c"]
    fx = D.plan_fix(plan)
    assert fx["ops"] == [([2], 0)] and "作業範囲「マスタ」を上へ" in fx["reorders"][0]


def test_導いた先行の理由は毎回同じ_render_の照合が揺れない(tmp_path):
    """同じ行の組に理由が 2 つ（商品・医療機関など）あるとき、どれを出すかを文字列の hash の順に任せない。"""
    import os
    import pathlib
    import subprocess
    import sys
    extra = {"docs/01-requirements/03-system/functional-requirements.yaml": REQ["docs/01-requirements/03-system/functional-requirements.yaml"].rstrip() + "\n"
             + "          - {id: FN-032, name: 医療機関のマスタの管理, kind: 機能, br: [BR-018]}\n"
             + "          - {id: FN-033, name: 医療機関のマスタ, kind: データ, inputs: [医療機関のマスタの管理], outputs: [受注の登録]}\n"}
    root = _root(tmp_path, extra=extra)
    tools = pathlib.Path(D.__file__).parent
    code = (f"import sys,pathlib,yaml; sys.path.insert(0, {str(tools)!r}); import wbs_deps as D; r=pathlib.Path({str(root)!r});"
            "p=yaml.safe_load((r/'docs/01-requirements/04-plan/plan.yaml').read_text(encoding='utf-8'));"
            "print([(e.pred, e.succ, e.why) for e in D.collect(p, r)['edges']])")
    outs = {subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                           env={**os.environ, "PYTHONHASHSEED": seed}).stdout for seed in ("1", "2", "3")}
    assert len(outs) == 1 and "医療機関" in next(iter(outs))


CATALOG = {"documents": [
    {"id": "DOC-R02", "name": "システム要件定義書", "feeds": [{"to": "DOC-D15", "what": "外部 IF の機能要件を IF の設計にする"}]},
    {"id": "DOC-R01", "name": "業務要件定義書", "feeds": ["DOC-R02"]},
    {"id": "DOC-D15", "name": "外部 IF 一覧"},
]}

GATED = """
schedule:
  - {wbs: "1", label: 要件定義, start: 2027-03-01, end: 2027-05-28}
  - {wbs: "1.9", task: "フェーズゲート 1: 要件の承認", start: 2027-05-28, end: 2027-05-28, gate: req/v1}
  - {wbs: "2", label: 設計, start: 2027-05-31, end: 2027-07-30, after: ["1.9"]}
wbs:
  items:
    - {key: r01, phase: "1", area: アプリ, scope: 受注, task: 受注の業務要件, deliverable: 業務要件定義書（受注の章）, start: 2027-03-15, end: 2027-04-30}
    - {key: r02, phase: "1", area: アプリ, scope: 受注, task: 受注の機能要件, deliverable: システム要件定義書（受注の機能）, start: 2027-04-05, end: 2027-05-21}
    - {key: r02s, phase: "1", area: アプリ, scope: 出荷, task: 出荷の機能要件, deliverable: システム要件定義書（出荷の機能）, start: 2027-04-05, end: 2027-06-04}
    - {key: d15, phase: "2", area: アプリ, scope: 受注, task: 一覧, deliverable: DOC-D15, start: 2027-05-17, end: 2027-06-25}
    - {key: d15x, phase: "2", area: アプリ, scope: 受注, task: 調べ, deliverable: 外部 IF 一覧（受注の調べ）, start: 2027-05-17, end: 2027-05-31, not_after: [r02, "1.9"]}
"""


def test_フェーズをまたぐ文書のつながりとゲート_外部_IF_一覧はシステム要件定義書と要件の承認の後(tmp_path):
    plan = yaml.safe_load(GATED)
    c = D.collect(plan, None, CATALOG)
    pairs = {(e.pred, e.succ) for e in c["edges"]}
    # 文書のつながり: 前のフェーズの元の文書の行 → 次の文書の行。違う業務（出荷 → 受注）と同じフェーズ（業務要件 → システム要件）は導かない
    assert ("r02", "d15") in pairs and ("r02s", "d15") not in pairs and ("r01", "r02") not in pairs
    # ゲート: 設計のフェーズの全部の行は要件の承認の後。not_after で外した組は無い
    assert ("1.9", "d15") in pairs and ("1.9", "d15x") not in pairs and ("r02", "d15x") not in pairs
    errs = [m for lv, _, m in D.check(plan, None, CATALOG) if lv == "error"]
    # 元の文書は客先の承認と指摘の修正まで（r02 の終わり 05-21）を待つ（オーナー確認 2026-12-20）
    assert any("「外部 IF 一覧」は「システム要件定義書」を元にする" in m and "予定の終了 2027-05-21" in m and "客先の承認" in m and "d15" not in m for m in errs)
    assert any("フェーズ「設計」は「フェーズゲート 1: 要件の承認」（承認のタグ req/v1）の後に始める" in m for m in errs)
    assert not any("調べ" in m for m in errs)
    # 直す: 人が書いた日付を、ゲートの次の営業日へ（期間は保つ）
    fx = D.plan_fix(plan, None, CATALOG, move_human=True)
    mv = {n.id: (ns, ne) for n, _, _, ns, ne, _ in fx["moves"]}
    assert mv == {"d15": (D0(2027, 5, 31), D0(2027, 7, 9))}
    p = tmp_path / "plan.yaml"
    p.write_text(GATED, encoding="utf-8")
    D.write(p, fx)
    after = yaml.safe_load(p.read_text(encoding="utf-8"))
    assert not [m for lv, _, m in D.check(after, None, CATALOG) if lv == "error"]
    assert p.read_text(encoding="utf-8").count("not_after: [r02, \"1.9\"]") == 1


STEPS = """
schedule:
  - {wbs: "2", label: 設計, start: 2027-06-01, end: 2027-07-30}
wbs:
  items:
    - {key: s1, phase: "2", area: アプリ, scope: 受注, task: 受注の設計, deliverable: 基本設計書,
       steps: [{step: 作成, start: 2027-06-01, end: 2027-06-15}, {step: 内部レビュー, start: 2027-06-10, end: 2027-06-11}, 内部指摘の修正]}
    - key: s2
      phase: "2"
      area: アプリ
      scope: 出荷
      task: 出荷の設計
      deliverable: 基本設計書
      steps:
        - step: 作成
          start: 2027-06-01
          end: 2027-06-15
        - step: 内部レビュー   # レビューの日
          start: 2027-06-10
          end: 2027-06-11
    - {key: s3, phase: "2", area: アプリ, scope: 請求, task: 請求の設計, deliverable: 基本設計書, start: 2027-06-01, end: 2027-06-30,
       steps: [内部レビュー, 作成]}
    - {key: s4, phase: "2", area: アプリ, scope: 回収, task: 回収の設計, deliverable: 基本設計書, start: 2027-06-01, end: 2027-06-30,
       steps: [作成, 内部レビュー, 内部指摘の修正, 客先レビュー, 客先指摘の修正, 客先レビュー（2 回目）, 客先指摘の修正（2 回目）]}
"""


def test_行の中の作業_L5_の並びと日付_日付を書いた作業は前の作業の後ろへずらす(tmp_path):
    plan = yaml.safe_load(STEPS)
    errs = [m for lv, _, m in D.check(plan) if lv == "error"]
    assert any("受注の設計" in m and "作業「内部レビュー」の予定の開始 2027-06-10" in m and "deps --write" in m for m in errs)
    assert any("出荷の設計" in m and "作業「内部レビュー」" in m for m in errs)
    assert any("請求の設計" in m and "「作成」が「内部レビュー」の後に書かれている" in m for m in errs)
    assert not any("回収の設計" in m for m in errs)   # 2 回目のレビューは 1 周目の後でよい。割り振りだけの行は重ならない
    fx = D.plan_fix(plan)
    assert [(n.id, name, ns, ne) for n, _, name, _, _, ns, ne in fx["steps"]] == [
        ("s1", "内部レビュー", D0(2027, 6, 16), D0(2027, 6, 17)), ("s2", "内部レビュー", D0(2027, 6, 16), D0(2027, 6, 17))]
    p = tmp_path / "plan.yaml"
    p.write_text(STEPS, encoding="utf-8")
    D.write(p, fx)
    text = p.read_text(encoding="utf-8")
    assert "{step: 内部レビュー, start: 2027-06-16, end: 2027-06-17}" in text and "# レビューの日" in text
    assert text.count("start: 2027-06-16") == 2 and text.count("start: 2027-06-10") == 0
    assert text.count("{step: 作成, start: 2027-06-01, end: 2027-06-15}") == 1 and text.count("- step: 作成\n          start: 2027-06-01") == 1   # 作成は替えない
    left = [m for lv, _, m in D.check(yaml.safe_load(text)) if lv == "error"]
    assert len(left) == 1 and "請求の設計" in left[0]   # 並びの逆は人が直す


TOOLS = """
schedule:
  - {wbs: "4", label: 実装, start: 2027-07-05, end: 2027-10-29}
wbs:
  items:
    - {key: "impl:FN-001", from: 設計, phase: "4", area: アプリ, scope: 受注, task: 受注の登録（画面）, deliverable: 受注の登録, start: 2027-07-05, end: 2027-10-29, after: ["impl:FN-034"]}
    - {key: "impl:FN-034", from: 設計, phase: "4", area: アプリ, scope: マスタ, task: 商品（画面）, deliverable: 商品のマスタの管理, start: 2027-07-05, end: 2027-10-29}
    - {key: "impl:FN-090", from: 設計, phase: "4", area: アプリ, scope: 回収, task: 回収（画面）, deliverable: 回収の検索, start: 2027-07-05, end: 2027-10-29}
"""


def test_仮の行はつながりの長さでフェーズの期間を割って詰め_フェーズの中に収める():
    plan = yaml.safe_load(TOOLS)
    fx = D.plan_fix(plan)
    mv = {n.id: (ns, ne, n.human) for n, _, _, ns, ne, _ in fx["moves"]}
    hol = D.workdays(plan)
    half = D.count_work(D0(2027, 7, 5), D0(2027, 10, 29), hol) // 2
    assert mv["impl:FN-034"] == (D0(2027, 7, 5), D.add_work(D0(2027, 7, 5), half, hol), False)
    a, b, _ = mv["impl:FN-001"]
    assert a == D.next_work(mv["impl:FN-034"][1], hol) and b <= D0(2027, 10, 29)
    assert "impl:FN-090" not in mv   # 前後関係の無い行は動かさない
    assert fx["ops"] and "作業範囲「マスタ」を上へ" in fx["reorders"][0]


def test_wbs_plan_が行を作って書いた後は前後関係を直す(tmp_path, capsys):
    from test_wbs_plan import _case
    root = _case(tmp_path)
    assert W.main(["from-design", "--root", str(root), "--write"]) == 0
    assert "wbs_plan deps: 前後関係" in capsys.readouterr().out
    plan = _plan(root)
    assert not [m for lv, _, m in D.check(plan, root) if lv == "error" and "予定の開始" in m]


def test_仮の行は見積の作業日数の比でフェーズを割り付ける(tmp_path):
    est = tmp_path / "docs/01-requirements/04-plan/estimate.yaml"
    est.parent.mkdir(parents=True)
    est.write_text("""work_days:
  types:
    - {key: 実装-画面, phase: 実装, size: 画面, per_unit: {作成: 2, 内部レビュー: 1}}
    - {key: 実装-機能, phase: 実装, size: 機能, per_unit: {作成: 1}}
""", encoding="utf-8")
    plan = yaml.safe_load(TOOLS.replace('"impl:FN-034"', '"impl:SC-06"'))
    w = D.weights(D.nodes_of(plan)[1], tmp_path, plan)
    assert w["impl:SC-06"] == 3 and w["impl:FN-001"] == 1
    fx = D.plan_fix(plan, tmp_path)
    mv = {n.id: (ns, ne) for n, _, _, ns, ne, _ in fx["moves"]}
    hol = D.workdays(plan)
    left = D.count_work(D0(2027, 7, 5), D0(2027, 10, 29), hol)
    assert mv["impl:SC-06"] == (D0(2027, 7, 5), D.add_work(D0(2027, 7, 5), left * 3 // 4, hol))   # 鎖の重み 3 + 1 のうち 3
    assert mv["impl:FN-001"][0] == D.next_work(mv["impl:SC-06"][1], hol) and mv["impl:FN-001"][1] <= D0(2027, 10, 29)
    # 見積が無ければ等分（前のテストと同じ）
    assert D.weights(D.nodes_of(plan)[1], tmp_path / "無い", plan)["impl:SC-06"] == 1


def test_フェーズに入りきらないつながりは書かずにエラーで知らせる(tmp_path, capsys):
    text = TOOLS.replace('''    - {key: "impl:FN-034", from: 設計''', '''    - {key: h, phase: "4", area: アプリ, scope: マスタ, task: 基盤の準備, deliverable: 記録, start: 2027-07-05, end: 2027-10-28}
    - {key: "impl:FN-034", after: [h], from: 設計''')
    plan = yaml.safe_load(text)
    fx = D.plan_fix(plan)
    # 商品は基盤の準備の後の 1 日（10/29）に入る。受注はその後でフェーズを越えるので書かない（前の行は書く）
    assert {n.id for n, *_ in fx["over"]} == {"impl:FN-001"} and {n.id for n, *_ in fx["held"]} == {"impl:FN-001"}
    assert [(n.id, ns, ne) for n, _, _, ns, ne, _ in fx["moves"]] == [("impl:FN-034", D0(2027, 10, 29), D0(2027, 10, 29))]
    root = tmp_path
    p = root / W.PLAN
    p.parent.mkdir(parents=True)
    p.write_text(text, encoding="utf-8")
    assert D.run(root, True, W.PLAN) == 1
    out = capsys.readouterr().out
    assert "計画がフェーズに入りきらない" in out and "フェーズ 4「実装」の終わりは 2027-10-29" in out
    assert "start: 2027-07-05, end: 2027-10-29, after: [\"impl:FN-034\"]" in p.read_text(encoding="utf-8")   # 書いていない


def test_テストの段は単体_結合_総合の順():
    plan = yaml.safe_load("""
schedule:
  - {wbs: "4", label: 実装, start: 2027-07-05, end: 2027-08-31}
  - {wbs: "5", label: 結合テスト, start: 2027-09-01, end: 2027-10-29}
  - {wbs: "6", label: 総合テスト, start: 2027-11-01, end: 2027-12-24}
wbs:
  items:
    - {key: "impl:FN-001", from: 設計, phase: "4", area: アプリ, scope: 受注, task: 受注, deliverable: ソース, start: 2027-07-05, end: 2027-08-31}
    - {key: "impl:FN-090", from: 設計, phase: "4", area: アプリ, scope: 回収, task: 回収, deliverable: ソース, start: 2027-07-05, end: 2027-08-31}
    - {key: "it:受注", from: 設計, phase: "5", area: アプリ, scope: 受注, task: 受注の結合, deliverable: 結合テスト成績書, start: 2027-08-16, end: 2027-10-29}
    - {key: "it:回収", from: 設計, phase: "5", area: アプリ, scope: 回収, task: 回収の結合, deliverable: 結合テスト成績書, start: 2027-09-01, end: 2027-10-29}
    - {key: "st:全体", from: 設計, phase: "6", area: アプリ, scope: 全体, task: 総合, deliverable: 総合テスト成績書, start: 2027-11-01, end: 2027-12-24}
""")
    pairs = {(e.pred, e.succ): e.why for e in D.collect(plan)["edges"]}
    assert ("impl:FN-001", "it:受注") in pairs and ("impl:FN-090", "it:受注") not in pairs   # 結合は同じ業務の実装の後
    assert ("it:受注", "st:全体") in pairs and ("it:回収", "st:全体") in pairs                # 同じ業務の結合が無ければ全部の結合の後
    errs = [m for lv, _, m in D.check(plan) if lv == "error"]
    assert any("受注の結合" in m and "同じ業務の実装と単体テストが終わってから" in m for m in errs)


def test_W6_同じフェーズ_同じ業務に人の行と作った行があれば二重に数えている疑い():
    plan = yaml.safe_load(TOOLS.replace('''    - {key: "impl:FN-034"''', '''    - {phase: "4", area: アプリ, scope: 受注, task: 受注の実装と単体テスト, deliverable: ソース, start: 2027-07-05, end: 2027-10-29}
    - {phase: "4", area: アプリ, scope: 共通, task: 結合の準備, deliverable: 手順書, start: 2027-07-05, end: 2027-10-29}
    - {key: "impl:FN-200", from: 設計, phase: "4", area: アプリ, scope: 共通, task: ログイン（画面）, deliverable: ログイン, start: 2027-07-05, end: 2027-10-29}
    - {phase: "4", area: アプリ, scope: 移行, task: 移行の準備, deliverable: 手順書, start: 2027-07-05, end: 2027-10-29}
    - {phase: "4", area: アプリ, scope: マスタの管理, task: マスタの実装, deliverable: ソース, start: 2027-07-05, end: 2027-10-29}
    - {key: "impl:FN-034"'''))
    w6 = [m for lv, code, m in D.check(plan) if code == "W6"]
    assert all(lv == "warn" for lv, code, _ in D.check(plan) if code == "W6")
    assert len(w6) == 2 and any("作業範囲「受注」" in m and "受注の実装と単体テスト" in m and "二重に数えている疑い" in m for m in w6)
    assert any("作業範囲「マスタの管理」" in m for m in w6)   # 「マスタ」の頭に当たる
    assert not any("移行" in m for m in w6)                  # 作った行の無い業務は出さない
    assert not any("共通" in m for m in w6)                  # 「共通」は業務でないので比べない


def test_W6_文のとおりに_after_で役割を分けた行は数えない():
    """知らせの文は「after で役割を分ける」と言うので、そのとおりに書いたら消える。関係を書いていない行は残る。"""
    human = '''    - {key: "h:受入", phase: "4", area: アプリ, scope: 受注, task: 受注の画面の確認, deliverable: 記録, start: 2027-07-05, end: 2027-10-29}
    - {key: "impl:FN-034"'''
    base = yaml.safe_load(TOOLS.replace('''    - {key: "impl:FN-034"''', human))
    w6 = lambda plan: [m for _, code, m in D.check(plan) if code == "W6"]
    assert len(w6(base)) == 1
    after_tool = copy.deepcopy(base)   # 人の行を、道具の行の後にする
    next(x for x in after_tool["wbs"]["items"] if x["key"] == "h:受入")["after"] = ["impl:FN-001"]
    assert w6(after_tool) == []
    before_tool = copy.deepcopy(base)   # 道具の行を、人の行の後にする
    next(x for x in before_tool["wbs"]["items"] if x["key"] == "impl:FN-001")["after"].append("h:受入")
    assert w6(before_tool) == []
    other = copy.deepcopy(base)   # ほかの業務の行への after では消えない
    next(x for x in other["wbs"]["items"] if x["key"] == "h:受入")["after"] = ["impl:FN-090"]
    assert len(w6(other)) == 1


def test_W6_移行のリハーサルの行は_リハーサルを書いた人の行とだけ比べる():
    """リハーサルの回は移行の仕事の一部。人が書いた移行の計画・本番の移行・突き合わせは、別の作業なので二重と言わない。"""
    rows = "".join(f'    - {{phase: "10", area: 共通, scope: 移行, task: {t}, deliverable: 記録, start: 2027-07-05, end: 2027-10-29{k}}}\n' for t, k in (
        ("移行の計画", ""), ("本番の移行", ""), ("移したデータの突き合わせ", ""), ("移行のリハーサルの実施", ""),
        ("移行のリハーサル", ', from: 目録, key: "mig:R1"')))
    plan = yaml.safe_load('schedule:\n  - {wbs: "10", label: 移行, start: 2027-07-05, end: 2027-10-29}\nwbs:\n  items:\n' + rows)
    w6 = [m for lv, code, m in D.check(plan) if code == "W6"]
    assert len(w6) == 1 and "移行のリハーサルの実施" in w6[0], w6
