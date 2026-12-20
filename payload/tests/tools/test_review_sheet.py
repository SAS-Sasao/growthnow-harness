"""レビュー指摘表（DOC-P15。tools/review_sheet.py。2026-12-20 オーナー指摘 111）。"""
import pathlib
import sys

import yaml
from openpyxl import load_workbook

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import review_sheet as RS
import visual_check as V

CATALOG = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
OWNER_ITEMS = ["レビュー確認日", "指摘ステータス", "対応ステータス", "該当指摘箇所", "指摘内容", "指摘内容に関する回答",
               "レビュー工数（時間）", "指摘修正工数（時間）", "レビュー対応者", "回答者", "横展開の有無"]


def test_対象は要件定義と基本設計の成果物_横断_社内向け_様式違い_詳細設計_WBS_廃止は除く():
    # 基本設計は業務ごとの基本設計書（DOC-D03）。1 件ごとの設計書（DOC-D21〜D27）は詳細設計なので台帳を作らない（bdgroup の統合で D21〜D25 は詳細設計書）
    ids = [d["id"] for d in RS.targets(CATALOG)]
    for x in ("DOC-R01", "DOC-R02", "DOC-R04", "DOC-P01", "DOC-T01", "DOC-T02", "DOC-P03", "DOC-I01",
              "DOC-D01", "DOC-D03", "DOC-D11", "DOC-D13", "DOC-T03", "DOC-I02", "DOC-I12"):
        assert x in ids, x
    for x in ("DOC-X01", "DOC-P11", "DOC-X02", "DOC-P14", "DOC-P15", "DOC-P90", "DOC-R03", "DOC-R00-DS", "DOC-P01-DS",
              "DOC-R11-IPA", "DOC-D02", "DOC-D21", "DOC-D23", "DOC-D27", "DOC-T04", "DOC-P02"):
        assert x not in ids, x
    # 作ったファイルのある文書だけ（まだ作っていない成果物の台帳は作らない）
    assert [d["id"] for d in RS.targets(CATALOG, {"DOC-R01": ["a.html"], "DOC-X01": ["b.xlsx"]})] == ["DOC-R01"]
    assert RS.is_target({"id": "DOC-X09", "phase": "横断", "review": True})   # 目録の review が勝つ


def _people():
    sh = {"items": [{"id": "SH-06", "role": "情報システム部（発注の窓口）", "label": "情報システム部", "abbr": "情シス"},
                    {"id": "SH-16", "role": "開発側の PM"}]}
    plan = {"team": [{"role": "設計チーム", "who": ["佐藤", "SH-16"]}]}
    return RS.people_list(sh, plan)


def test_関係者の一覧は関係者の短い呼び名と体制の個人():
    assert _people() == [("情シス", "情報システム部（発注の窓口）"), ("開発側の PM", ""), ("佐藤", "")]


def test_空の台帳はオーナーの挙げた項目の列_一覧と人の入力規則_集計の数式_記入のしかたを持つ(tmp_path):
    d = {"id": "DOC-R01", "name": "業務要件定義書"}
    p = tmp_path / RS.file_name(d)
    RS.build(p, d, _people(), None, "2026-12-20")
    wb = load_workbook(p)
    assert wb.sheetnames[:4] == ["指摘", "集計", "記入のしかた", "関係者"] and wb["リスト"].sheet_state == "hidden"
    ws = wb["指摘"]
    heads = [ws.cell(row=RS.HEAD, column=j).value.replace("\n", "") for j in range(1, len(RS.COLS) + 1)]
    assert ws.cell(row=RS.HEAD, column=RS.C["review_h"]).value == "レビュー工数\n（時間）"   # 括弧の前で改行（「（」で切れない）
    assert all(x in heads for x in OWNER_ITEMS) and heads[0] == "No"
    assert ws["C2"].value == "業務要件定義書（DOC-R01）"   # 対象の成果物名
    assert ws.cell(row=RS.FIRST, column=1).value is None   # 本体は空（記入例は記入のしかたのシート）
    dvs = {dv.formula1: str(dv.sqref) for dv in ws.data_validations.dataValidation}
    last = RS.FIRST + RS.ROWS - 1
    L = RS._L
    assert dvs["L_review_kind"] == f"{L('kind')}{RS.FIRST}:{L('kind')}{last}"
    assert dvs["L_review_status"] == f"{L('status')}{RS.FIRST}:{L('status')}{last}"
    assert dvs["L_review_spread"] == f"{L('spread')}{RS.FIRST}:{L('spread')}{last}" and "L_level3" in dvs
    people = next(dv for dv in ws.data_validations.dataValidation if dv.formula1 == RS.NAME_PEOPLE)
    assert {str(x) for x in people.sqref.ranges} == {f"{L(k)}{RS.FIRST}:{L(k)}{last}" for k in ("by", "answerer", "handler")}
    ref = wb.defined_names[RS.NAME_PEOPLE].attr_text
    assert ref.startswith("OFFSET('関係者'!$A$5,") and "COUNTA('関係者'!$A$5:$A$1000)" in ref
    assert [wb["関係者"].cell(row=r, column=1).value for r in (5, 6, 7)] == ["情シス", "開発側の PM", "佐藤"]
    lst = wb["リスト"]
    vals = {lst.cell(row=1, column=c).value: [lst.cell(row=r, column=c).value for r in range(2, 8)] for c in range(1, lst.max_column + 1)}
    assert vals["レビュー指摘の対応ステータス"] == RS.STATUSES
    # 集計: 指摘ステータス × 対応ステータスの件数・残り・工数（数式）
    sm = wb["集計"]
    row = [sm.cell(row=5, column=j).value for j in range(1, 13)]
    assert row[0] == "修正依頼" and "COUNTIFS(" in row[1] and '"未着手"' in row[1] and f"'指摘'!${L('kind')}$" in row[1] and f"'指摘'!${L('status')}$" in row[1]
    assert row[8] == "=H5-F5-G5" and "SUMIFS(" in row[9] and L("review_h") in row[9] and L("fix_h") in row[10]
    # 記入のしかた: 列ごとの記入例と、閉じ方・WBS とのつながり
    g = wb["記入のしかた"]
    flow = "".join(g.cell(row=r, column=1).value for r in (2, 3, 4)).replace("\n", "")
    assert "残り（完了・対応しない以外の指摘）が 0 件で完了" in flow and "「客先指摘の修正」は修正依頼を直して回答する期間" in flow
    assert [g.cell(row=r, column=1).value for r in range(7, 7 + len(RS.COLS))] == heads
    r = V.Rep(p, tmp_path)
    V.check_xlsx(p, r)
    assert not [i for i in r.issues if i["level"] == "fatal"]


def test_台帳は無いときだけ作り_ある台帳は名前が変わっていても上書きしない_集計は台帳の値から(tmp_path):
    from openpyxl import load_workbook as lw
    docs = [{"id": "DOC-R01", "name": "業務要件定義書"}, {"id": "DOC-R02", "name": "システム要件定義書"}]
    allp, new = RS.ensure(tmp_path, docs, _people(), None, "2026-12-20")
    assert [x.name for x in new] == ["DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx", "DOC-P15_レビュー指摘表_DOC-R02_システム要件定義書.xlsx"]
    # 人が行を書く（指摘 3 件。1 件は閉じた）
    wb = lw(allp[0])
    ws = wb["指摘"]
    L = RS.C
    for i, (kind, sev, st, rh, fh) in enumerate([("修正依頼", "高", "対応中", 0.5, 2), ("質問", "低", "完了", 0.5, 0),
                                                 ("修正依頼", "中", "回答済", 1, 1.5)]):
        r = RS.FIRST + i
        ws.cell(row=r, column=L["no"], value=i + 1)
        ws.cell(row=r, column=L["what"], value=f"指摘 {i + 1}")
        for k, v in (("kind", kind), ("severity", sev), ("status", st), ("review_h", rh), ("fix_h", fh)):
            ws.cell(row=r, column=L[k], value=v)
    wb.save(allp[0])
    before = allp[0].read_bytes()
    # 成果物の名前が変わっても、同じ ID の台帳があれば作らない・開かない
    allp2, new2 = RS.ensure(tmp_path, [{"id": "DOC-R01", "name": "業務要件定義書（改）"}] + docs[1:], _people(), None, "2026-12-21")
    assert new2 == [] and allp2[0] == allp[0] and allp[0].read_bytes() == before
    c = RS.counts(RS.read(allp[0]))
    assert c["total"] == 3 and c["kinds"]["修正依頼"] == 2 and c["open"] == 2 and c["open_high"] == 1
    assert c["review_h"] == 2.0 and c["fix_h"] == 3.5
    s = RS.summarize(tmp_path, docs, "2026-12-20")
    sw = lw(s)["集計"]
    row = [sw.cell(row=5, column=j).value for j in range(1, 16)]
    assert row[:4] == ["業務要件定義書", "DOC-R01", 3, 2] and row[7] == 2 and row[11] == 2.0 and row[12] == 3.5
    assert [sw.cell(row=6, column=j).value for j in (1, 3)] == ["システム要件定義書", 0]


# ---------------------------------------------------------------- 確認と取込（共有の場から落とした台帳）
PLAN_YAML = """# 計画（コメントは残る）
meta: {title: PJ 計画}
team: [{role: 要件定義チーム, who: [SH-17]}]
wbs:
  steps: [作成, 内部レビュー, 内部指摘の修正, 客先レビュー, 客先指摘の修正]
  items:
    - {phase: "2", area: 共通, scope: 共通, task: 問合せの管理, deliverable: DOC-P11, by: SH-16, start: 2027-03-08, end: 2027-05-21, steps: []}
    - phase: "2"   # 塊の形・steps なし
      area: アプリ
      scope: 共通
      task: 業務要件の作成
      deliverable: 業務要件定義書
      by: SH-17
      start: 2027-03-15
      end: 2027-04-30
    - {phase: "2", area: アプリ, scope: 共通, task: 機能要件の作成, deliverable: DOC-R02, by: SH-17, start: 2027-03-15, end: 2027-04-30,
       steps: [作成, 内部レビュー, 内部指摘の修正, {step: 客先レビュー, actual_start: 2027-04-01, status: 保留}, 客先指摘の修正]}
    - {phase: "3", area: アプリ, scope: 共通, task: 方式の設計, deliverable: 方式設計書, by: SH-17, start: 2027-06-01, end: 2027-06-30}
    - {phase: "3", area: アプリ, scope: 受注, task: 受注の画面, deliverable: 画面一覧（受注）, by: SH-17, start: 2027-06-01, end: 2027-06-30}
    - {phase: "3", area: アプリ, scope: 出荷, task: 出荷の画面, deliverable: 画面一覧（出荷）, by: SH-17, start: 2027-06-01, end: 2027-06-30}
"""
HTML = ('<h2 id="p1"><span>1.</span>目的と範囲</h2><h3 id="p1-1"><span>1-1</span>範囲</h3>'
        '<h2 id="p3"><span>3.</span>業務要件と業務フロー</h2><h3 id="p3-1"><span>3-1</span>業務要件</h3><p>BR-001 受注の登録</p>')


def _case(tmp_path):
    import shutil
    root = tmp_path / "case"
    (root / "docs").mkdir(parents=True)
    shutil.copy(ROOT / "docs/documents.yaml", root / "docs/documents.yaml")
    shutil.copy(ROOT / "docs/lists.yaml", root / "docs/lists.yaml")
    files = {
        "docs/01-requirements/04-plan/plan.yaml": PLAN_YAML,
        "docs/01-requirements/02-business/stakeholders.yaml": yaml.safe_dump(
            {"meta": {"title": "関係者", "renders_to": [{"doc": "DOC-R01", "part": "2"}]},
             "items": [{"id": "SH-06", "role": "情報システム部（発注の窓口）", "abbr": "情シス"}, {"id": "SH-16", "role": "開発側の PM"},
                       {"id": "SH-17", "role": "要件定義チーム"}]}, allow_unicode=True),
        "docs/01-requirements/02-business/business-requirements.yaml": yaml.safe_dump(
            {"meta": {"title": "業務要件", "renders_to": [{"doc": "DOC-R01", "part": "3"}]},
             "items": [{"id": "BR-001", "name": "受注の登録"}]}, allow_unicode=True),
        "deliverables/20-requirements/DOC-R01_業務要件定義書.html": HTML,
    }
    for rel, t in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(t, encoding="utf-8")
    return root


def _ledger(path, d, rows, extra_col=None):
    """雛形を作って行を書く（共有の場で客先と回した台帳の代わり）。"""
    import datetime as dt
    RS.build(path, d, [("情シス", ""), ("開発側の PM", ""), ("要件定義チーム", "")], None, "2026-12-20")
    wb = load_workbook(path)
    ws = wb["指摘"]
    if extra_col:
        ws.cell(row=RS.HEAD, column=len(RS.COLS) + 1, value=extra_col)
    for i, row in enumerate(rows):
        for k, v in row.items():
            ws.cell(row=RS.FIRST + i, column=RS.C[k], value=dt.date.fromisoformat(v) if k in ("found", "raised", "answered", "closed") and v else v)
    wb.save(path)


def _r(no, **kw):
    base = {"no": no, "found": "2027-04-12", "raised": "2027-04-13", "by": "情シス", "kind": "修正依頼", "severity": "中",
            "where": "3-1 業務要件", "what": f"指摘 {no}", "status": "未着手"}
    return {**base, **kw}


def test_確認は台帳_行_欄を示して欠けと食い違いを知らせる(tmp_path):
    import datetime as dt
    root = _case(tmp_path)
    inc = root / RS.INCOMING
    inc.mkdir(parents=True)
    r01 = inc / "DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx"
    _ledger(r01, {"id": "DOC-R01", "name": "業務要件定義書"}, [
        _r(1, by=None),                                                        # RV3 指摘者の空き
        _r(2, status="完了", answer="直した", answered="2027-04-14"),            # RV4 完了確認日が無い
        _r(3),                                                                 # RV5 回答が無いまま
        _r(4, spread="有", answer="答えた", status="回答済", answered="2027-04-14"),   # RV6 横展開先が無い
        _r(5, by="田中部長", answer="a", status="対応中"),                        # RV7 関係者に無い
        _r(6, where="9-2 謎の章 FN-999", answer="a", status="対応中"),           # RV8 章と ID
        _r(6, kind="指摘", answer="a", status="対応中"),                          # RV9 No の重なり・RV10 一覧に無い値
    ], extra_col="客先の部署")                                                 # RV2 雛形に無い列
    odd = inc / "台帳.xlsx"
    _ledger(odd, {"id": "", "name": "何か"}, [_r(1)])                          # RV1 どの成果物か分からない
    _, finds, _ = RS.check_files(root, [r01, odd], today=dt.date(2027, 4, 30))
    got = {(f["code"], f["row"], f["col"]) for f in finds if f["file"] == r01.name}
    F = RS.FIRST
    assert ("RV3", F, None) in got and ("RV4", F + 1, "完了確認日") in got and ("RV5", F + 2, "指摘内容に関する回答") in got
    assert ("RV6", F + 3, "横展開先") in got and ("RV7", F + 4, "指摘者（客先）") in got
    assert sorted(f["msg"].split(":")[0] for f in finds if f["code"] == "RV8") == ["文書に無い ID を指している", "文書に無い章を指している"] and ("RV9", F + 6, "No") in got and ("RV10", F + 6, "指摘ステータス") in got
    assert any(f["code"] == "RV2" and "客先の部署" in f["msg"] for f in finds)
    assert not any(c == "RV8" for c, r, _ in got if r != F + 5)   # 文書にある章（3-1）は知らせない
    assert [f["level"] for f in finds if f["file"] == odd.name] == ["error"]
    assert "| 警告 | RV4 |" in RS.findings_md(finds)


def test_取込は成果物に当たる行の客先レビューと修正だけを書き_人の値と他の行は変えない(tmp_path):
    import datetime as dt
    root = _case(tmp_path)
    tpl = root / "deliverables/10-pm/_review/雛形"
    tpl.mkdir(parents=True)
    t = tpl / "DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx"
    RS.build(t, {"id": "DOC-R01", "name": "業務要件定義書"}, [], None, "2026-12-20")
    t_bytes = t.read_bytes()
    inc = root / RS.INCOMING
    inc.mkdir(parents=True)
    f = inc / "DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書 (1).xlsx"   # 共有の場から落とすと名前に番号が付くことがある
    _ledger(f, {"id": "DOC-R01", "name": "業務要件定義書"}, [
        _r(1, where="3-1 BR-001 の手順", answer="手順を足す", answered="2027-04-15", status="対応中", handler="要件定義チーム"),
        _r(2, where="全体の書き方", answer="直す", answered="2027-04-16", status="対応中"),
        _r(3, kind="質問", answer="答え", answered="2027-04-14", status="完了", closed="2027-04-18"),
    ])
    f2 = inc / "DOC-P15_レビュー指摘表_DOC-R02_システム要件定義書.xlsx"
    _ledger(f2, {"id": "DOC-R02", "name": "システム要件定義書"}, [_r(1, where="1 範囲", answer="直した", answered="2027-04-20", status="完了", closed="2027-04-22")])
    f3 = inc / "DOC-P15_レビュー指摘表_DOC-D13_画面一覧.xlsx"
    _ledger(f3, {"id": "DOC-D13", "name": "画面一覧"}, [_r(1, where="2 一覧", answer="a", answered="2027-04-20", status="対応中")])
    p = RS.plan_import(root, [f, f2, f3], today=dt.date(2027, 4, 20))
    assert p["blocked"] == [] and p["summary"][0]["total"] == 3 and p["summary"][0]["open"] == 2
    acts = {(x["task"], x["step"], x["field"]): x["act"] for x in p["wbs_log"]}
    assert acts[("業務要件の作成", "客先レビュー", "actual_start")] == "書く"
    assert acts[("業務要件の作成", "客先レビュー", "status")] == "書く"            # 残りがあるのでレビュー中
    assert acts[("業務要件の作成", "客先指摘の修正", "actual_start")] == "書く"
    assert all(a.startswith("書かない（状況が人の値 保留）") for (task, step, _), a in acts.items() if task == "機能要件の作成" and step == "客先レビュー")
    assert acts[("機能要件の作成", "客先指摘の修正", "actual_end")] == "書く"
    assert all(a.startswith("書かない（どの行に当たるか") for (task, _, _), a in acts.items() if task == "受注の画面・出荷の画面")   # 章ごとの 2 行
    assert not any(task in ("問合せの管理", "方式の設計") for task, _, _ in acts)   # 他の成果物の行は見ない
    fx = {(x["did"], x["no"]): x for x in p["fixes"]}
    assert set(fx) == {("DOC-R01", "1"), ("DOC-R01", "2"), ("DOC-D13", "1")}
    assert {(c["file"], c["at"]) for c in fx[("DOC-R01", "1")]["candidates"]} == {
        ("docs/01-requirements/02-business/business-requirements.yaml", "items[BR-001]")}   # 同じ原本のファイルの候補は重ねない
    assert fx[("DOC-R01", "2")]["candidates"] == []   # 根拠の無いものは候補に出さない
    assert "全体の書き方" in RS.plan_md(p) and "根拠を示せる項目が無い" in RS.plan_md(p) and "残り 3 件" in RS.pr_md(p)
    plan_rel = "docs/01-requirements/04-plan/plan.yaml"
    before = yaml.safe_load((root / plan_rel).read_text(encoding="utf-8"))
    res = RS.apply_import(root, p, today="2027-04-20", render_after=False)
    text = (root / plan_rel).read_text(encoding="utf-8")
    after = yaml.safe_load(text)
    assert "# 計画（コメントは残る）" in text and "# 塊の形・steps なし" in text
    for i in (0, 3, 4, 5):
        assert after["wbs"]["items"][i] == before["wbs"]["items"][i], i   # 狙った行の他は変わらない
    st = {s["step"]: s for s in after["wbs"]["items"][1]["steps"] if isinstance(s, dict)}
    assert st["客先レビュー"] == {"step": "客先レビュー", "actual_start": dt.date(2027, 4, 12), "status": "レビュー中"}
    assert st["客先指摘の修正"] == {"step": "客先指摘の修正", "actual_start": dt.date(2027, 4, 14)}   # 最初の回答日
    assert {k: v for k, v in after["wbs"]["items"][1].items() if k != "steps"} == before["wbs"]["items"][1]
    r02 = after["wbs"]["items"][2]["steps"]   # 客先レビューは人の状況（保留）なので残し、客先指摘の修正だけ書く
    assert r02[3] == before["wbs"]["items"][2]["steps"][3]
    assert r02[4] == {"step": "客先指摘の修正", "actual_start": dt.date(2027, 4, 20), "actual_end": dt.date(2027, 4, 22)}
    assert t.read_bytes() == t_bytes   # 雛形は変えない
    recv = root / "deliverables/10-pm/_review/取り込んだ台帳/DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx"
    assert recv.exists() and not f.exists() and res["moved"].parent.parent.name == "done" and (res["moved"] / f.name).exists()
    sw = load_workbook(res["summary"])["集計"]
    row = next(r for r in range(5, 60) if sw.cell(row=r, column=2).value == "DOC-R01")
    assert [sw.cell(row=row, column=c).value for c in (3, 8)] == [3, 2]


def test_塊の形の_steps_も狙った作業だけを書く():
    text = PLAN_YAML.replace("      end: 2027-04-30\n    - {phase", "      end: 2027-04-30\n      steps:   # 例\n        - 作成\n        - 客先レビュー\n    - {phase", 1)
    plan = yaml.safe_load(text)
    items, _log = RS.wbs_changes(plan, [1], {"客先レビュー": {"actual_start": __import__("datetime").date(2027, 4, 12)}})
    new = yaml.safe_load(RS.write_wbs(text, items))
    assert new["wbs"]["items"][1]["steps"] == ["作成", {"step": "客先レビュー", "actual_start": __import__("datetime").date(2027, 4, 12)}]
    assert new["wbs"]["items"][2] == plan["wbs"]["items"][2]
