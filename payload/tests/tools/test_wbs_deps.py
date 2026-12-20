"""WBS の作業の前後関係（tools/wbs_deps.py・spec_check の W5・wbs_plan.py deps。オーナー指摘 110）。

先に終わっていないと始められない作業（受注の登録の実装は商品のマスタの実装の後、など）を、人が書いた after と、
設計の CRUD・機能要件のデータの行から導いた先行で確かめる。直しは wbs.items だけ（並べ替えと、後ろへのずらし）。
"""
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
    hit = next(m for m in errs if "1-1-1-1 受注 / ソース" in m and "予定の開始 2027-08-02" in m)
    assert "1-2-1-1 マスタ / ソース" in hit and "人が書いた先行（after）" in hit and "deps --write" in hit
    # 並びの逆（Excel で後の行が上）は警告。輪の中の組は並びを言わない
    assert any(m.startswith("「1-1-1-1 受注 / ソース」が、先に要る「1-2-1-1 マスタ / ソース」より上") for m in warns)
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
    hit = [m for m in errs if m.startswith("「3-1-1-1 受注の実装 / ソース（受注）」")]
    assert len(hit) == 1
    m = hit[0]
    assert "「3-2-1-1 マスタの実装 / ソース（マスタ）」の予定の終了 2027-09-17" in m
    assert "「受注の登録」は「商品のマスタ」を使う（機能要件のデータ「商品のマスタ」）" in m
    assert "作るのは「商品のマスタの管理」だけ" in m
    assert any(lv == "warn" and "3-1-1-1 受注の実装" in x and "より上の行" in x for lv, _, x in got)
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
    # 機能 → 行: impl の key の行と、作業範囲が業務と同じ（同じ名前が無ければ頭が当たる「マスタ」⊂「マスタの管理」）人の行
    by = {n.id: n for n in c["nodes"]}
    assert by["#0"].name.startswith("受注の実装") and by["#1"].name.startswith("マスタの実装")
    assert {("impl:FN-034", "#0"), ("#1", "impl:FN-001"), ("#1", "#0")} <= set(pairs)


def test_直す_並べ替えと後ろへのずらし_コメントと書き方は崩さない(tmp_path):
    root = _root(tmp_path)
    path = root / W.PLAN
    before = path.read_text(encoding="utf-8")
    fx = D.plan_fix(_plan(root), root)
    assert [(n.name, ns, ne) for n, _, _, ns, ne, _ in fx["moves"]] == [
        ("受注の実装 / ソース（受注）", D0(2027, 9, 21), D0(2027, 10, 25))]   # 9/17 の次の営業日（9/18-19 は土日・9/20 は休日）。期間 25 営業日を保つ
    assert fx["moves"][0][0].human   # 人が書いた行の日付を動かす → 知らせる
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
    fx2 = D.plan_fix(plan, root)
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
    assert "原本から導いた 1" in out and "ずらす【人が書いた日付】" in out and "--write で" in out
    rep = spec_check.run(root, None, False)
    w5 = [x for x in rep.items if x["code"] == "W5"]
    assert any(x["level"] == "error" and "受注の実装" in x["msg"] for x in w5)
    assert W.main(["deps", "--root", str(root), "--write"]) == 0
    out = capsys.readouterr().out
    assert "人が書いた日付を 1 行動かした" in out and "直した後の破れ: エラー 0 件" in out
    assert W.main(["deps", "--root", str(root)]) == 0


def test_番号と並びは_WBS_の_Excel_と同じ_領域ごとに_L2_をまとめる():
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
    excel = [r["wbs"] for sh in wbs_sheet.model(plan)["sheets"] for r in sh["rows"] if r["level"] == 4]
    assert mine == excel == ["4-1-1-1", "4-1-1-2", "4-2-1-1", "4-3-1-1"]
    assert by_id["c"].num == "4-2-1-1" and by_id["b"].num == "4-3-1-1"
    # 領域をまたぐ先行（受注が基盤の後）は、領域の組ごと上へ動かす
    plan["wbs"]["items"][0]["after"] = ["b"]
    fx = D.plan_fix(plan)
    assert fx["ops"] == [([1], 0)] and "領域「インフラ」を上へ" in fx["reorders"][0]


def test_WBS_の_Excel_に前後関係のシートと_破れた行の_WBS_番号の印(tmp_path):
    import openpyxl
    import wbs_sheet
    root = _root(tmp_path)
    plan = _plan(root)
    out = tmp_path / "wbs.xlsx"
    assert wbs_sheet.build(plan, out, "2027-08-01", deps=D.collect(plan, root)) == []
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames.index("集計") < wb.sheetnames.index("前後関係") < wb.sheetnames.index("休日")
    ws = wb["前後関係"]
    head = [c.value for c in ws[4]]
    assert head == ["状態", "後の作業の WBS 番号", "後の作業", "先に要る作業の WBS 番号", "先に要る作業", "なぜ先に要るか",
                    "先の予定の終了", "後の予定の開始"]
    row = [c.value for c in ws[5]]
    assert row[1] == "3-1-1-1" and row[3] == "3-2-1-1" and "商品のマスタの管理" in row[5]
    # 日付はフェーズのシートの L4 の行を指す数式。指した行の WBS 番号が表の番号と同じ
    sheet, r = row[7].split("!")[0].strip("='"), int(row[7].rsplit("$", 1)[1])
    assert wb[sheet].cell(row=r, column=1).value == "3-1-1-1"
    assert row[0].startswith("=IF(AND(ISNUMBER(G5),ISNUMBER(H5),G5>H5),\"日付の破れ\",\"並びが逆\")")
    # フェーズのシートの WBS 番号の列に、前後関係のシートを数える条件付き書式（凡例にも出す）
    rules = [r for cf in wb[sheet].conditional_formatting for r in cf.rules if "前後関係" in (r.formula or [""])[0]]
    assert rules and "日付の破れ" in rules[0].formula[0]
    texts = [c.value for row_ in wb[sheet].iter_rows(min_row=3, max_row=5) for c in row_ if isinstance(c.value, str)]
    assert "前後関係の破れ" in texts
    # 前後関係が 1 つも無ければシートを作らず、凡例にも出さない
    plain = {"schedule": [{k: v for k, v in r.items() if k != "after"} for r in plan["schedule"]],
             "wbs": {**plan["wbs"], "items": plan["wbs"]["items"][2:]}}
    assert wbs_sheet.build(plain, tmp_path / "plain.xlsx", "2027-08-01", deps=D.collect(plain)) == []
    wb2 = openpyxl.load_workbook(tmp_path / "plain.xlsx")
    assert "前後関係" not in wb2.sheetnames
    assert "前後関係の破れ" not in [c.value for row_ in wb2[wb2.sheetnames[0]].iter_rows(min_row=3, max_row=5) for c in row_]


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
