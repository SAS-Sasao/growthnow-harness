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
# オーナーの挙げた項目（2026-12-21）: ヘッダは対応工数・レビュー指摘対応者（5 行）・指摘対応者・レビュー日・完了日・起票日と工数、
# 表は指摘箇所・指摘内容・レビュー者・指摘対応者に絞る
OWNER_HEAD = ["レビュー者（発注元）", "指摘対応者（開発側）", "起票日", "レビュー日", "完了日", "レビュー工数（時間）", "対応工数（時間）"]
OWNER_COLS = ["No", "指摘箇所", "指摘内容", "レビュー者", "対応内容", "指摘対応者", "対応ステータス"]
# 前の形の台帳（2026-12-20 の雛形の 19 列）の見出し
OLD_HEADS = ["No", "成果物の版", "レビュー確認日", "起票日", "指摘者（客先）", "指摘ステータス", "重要度", "該当指摘箇所", "指摘内容",
             "指摘内容に関する回答", "回答者", "回答日", "レビュー対応者", "対応ステータス", "レビュー工数（時間）", "指摘修正工数（時間）",
             "横展開の有無", "横展開先", "完了確認日"]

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


def test_空の台帳はヘッダの欄と絞った列_書く側で色を分けた見出し_人と一覧の入力規則_集計の数式_記入のしかたを持つ(tmp_path):
    from openpyxl.utils import coordinate_to_tuple
    d = {"id": "DOC-R01", "name": "業務要件定義書"}
    p = tmp_path / RS.file_name(d)
    RS.build(p, d, _people(), None, "2026-12-20")
    wb = load_workbook(p)
    assert wb.sheetnames[:4] == ["指摘", "集計", "記入のしかた", "関係者"] and wb["リスト"].sheet_state == "hidden"
    ws = wb["指摘"]
    heads = [ws.cell(row=RS.HEAD, column=j).value.replace("\n", "") for j in range(1, len(RS.COLS) + 1)]
    assert heads == OWNER_COLS
    assert ws["C2"].value == "業務要件定義書（DOC-R01）"   # 対象の成果物名
    assert ws.cell(row=RS.FIRST, column=1).value is None   # 本体は空（記入例は記入のしかたのシート）
    # ヘッダの欄: 見出しの文字と値のセル。人の欄は 5 行
    cells = RS.head_cells()
    labels = set()
    for r in range(RS.HTOP, RS.HEAD - 1):
        for c in range(1, len(RS.COLS) + 1):
            v = ws.cell(row=r, column=c).value
            if v:
                labels.add(v)
    assert set(OWNER_HEAD) <= labels
    assert len(cells["reviewers"]) == 5 and len(cells["handlers"]) == 5
    # 書く側で見出しの色を分ける（発注元 = 濃い藍・開発側 = 薄い藍。style.yaml の色）。帯の文字でも分かる
    fill = lambda c: c.fill.fgColor.rgb[-6:]
    cust, vend = RS.ST.color("indigo"), RS.ST.color("indigo_light")
    assert [fill(ws.cell(row=RS.HEAD, column=j)) for j in range(1, len(RS.COLS) + 1)] == [cust] * 4 + [vend] * 3
    assert ws.cell(row=RS.HEAD - 1, column=1).value == "発注元（レビュー者）が書く" and ws.cell(row=RS.HEAD - 1, column=RS.SPLIT).value == "開発側（指摘対応者）が書く"
    r, _ = coordinate_to_tuple(cells["reviewers"][0])
    assert fill(ws.cell(row=r, column=1)) == cust and fill(ws.cell(row=r, column=RS.SPLIT)) == vend
    assert ws.cell(row=RS.HEAD, column=1).font.color.rgb[-6:] == RS.ST.color("white")
    # 入力規則: 対応ステータスの一覧・人（表の列とヘッダの人の欄）・日付と時間（ヘッダ）
    dvs = {dv.formula1: dv for dv in ws.data_validations.dataValidation}
    last = RS.FIRST + RS.ROWS - 1
    L = RS._L
    assert str(dvs["L_review_status"].sqref) == f"{L('status')}{RS.FIRST}:{L('status')}{last}"
    assert "L_review_kind" not in dvs and "L_review_spread" not in dvs
    people = {str(x) for x in dvs[RS.NAME_PEOPLE].sqref.ranges}
    assert {f"{L(k)}{RS.FIRST}:{L(k)}{last}" for k in ("by", "handler")} <= people
    assert set(cells["reviewers"]) | set(cells["handlers"]) <= people
    date_dv = next(dv for dv in ws.data_validations.dataValidation if dv.type == "date")
    assert {str(x) for x in date_dv.sqref.ranges} == {cells[k][0] for k in ("raised", "reviewed", "completed")}
    ref = wb.defined_names[RS.NAME_PEOPLE].attr_text
    assert ref.startswith("OFFSET('関係者'!$A$5,") and "COUNTA('関係者'!$A$5:$A$1000)" in ref
    assert [wb["関係者"].cell(row=r, column=1).value for r in (5, 6, 7)] == ["情シス", "開発側の PM", "佐藤"]
    lst = wb["リスト"]
    vals = {lst.cell(row=1, column=c).value: [lst.cell(row=r, column=c).value for r in range(2, 8)] for c in range(1, lst.max_column + 1)}
    assert vals["レビュー指摘の対応ステータス"] == RS.STATUSES
    # 集計: 対応ステータスごとの件数・残り・指摘対応者ごと・ヘッダの日付と工数（数式）
    sm = wb["集計"]
    col = {sm.cell(row=r, column=1).value: sm.cell(row=r, column=2).value for r in range(5, 60) if sm.cell(row=r, column=1).value}
    assert "COUNTIFS(" in col["未着手"] and f"'指摘'!${L('status')}$" in col["未着手"] and col["残り（完了・対応しない以外）"] == "=B12-B9-B10"
    assert cells["fix_h"][0] in col["対応工数（時間）"] and cells["completed"][0] in col["完了日"]
    hrow = next(r for r in range(5, 60) if sm.cell(row=r, column=1).value == "指摘対応者")
    assert cells["handlers"][0] in sm.cell(row=hrow + 1, column=1).value and f"'指摘'!${L('handler')}$" in sm.cell(row=hrow + 1, column=3).value
    # 記入のしかた: 欄ごとの書く側と記入例、閉じ方・WBS とのつながり
    g = wb["記入のしかた"]
    flow = "".join(g.cell(row=r, column=1).value for r in (2, 3, 4)).replace("\n", "")
    assert "残り（完了・対応しない以外の指摘）が 0 件で完了" in flow and "ヘッダの完了日" in flow
    guide = {g.cell(row=r, column=1).value: g.cell(row=r, column=2).value for r in range(7, 40) if g.cell(row=r, column=1).value}
    assert guide["対応内容（表）"] == "開発側" and guide["レビュー者（表）"] == "発注元" and guide["対応工数（時間）（ヘッダ）"] == "開発側"
    r = V.Rep(p, tmp_path)
    V.check_xlsx(p, r)
    assert not [i for i in r.issues if i["level"] == "fatal"]


def _fill(path, fields: dict, rows: list[dict]):
    """ヘッダの欄と表の行を書く（共有の場で回した台帳の代わり）。"""
    import datetime as dt
    wb = load_workbook(path)
    ws = wb["指摘"]
    cells = RS.head_cells()
    for k, v in fields.items():
        for ref, x in zip(cells[k], v if isinstance(v, list) else [v], strict=False):
            ws[ref] = dt.date.fromisoformat(x) if k in ("raised", "reviewed", "completed") and x else x
    for i, row in enumerate(rows):
        for k, v in row.items():
            ws.cell(row=RS.FIRST + i, column=RS.C[k], value=v)
    wb.save(path)


def test_台帳は無いときだけ作り_ある台帳は名前が変わっていても上書きしない_集計は台帳の値から(tmp_path):
    from openpyxl import load_workbook as lw
    docs = [{"id": "DOC-R01", "name": "業務要件定義書"}, {"id": "DOC-R02", "name": "システム要件定義書"}]
    allp, new = RS.ensure(tmp_path, docs, _people(), None, "2026-12-20")
    assert [x.name for x in new] == ["DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx", "DOC-P15_レビュー指摘表_DOC-R02_システム要件定義書.xlsx"]
    # 人がヘッダと行を書く（指摘 3 件。1 件は閉じた）
    _fill(allp[0], {"reviewers": ["情シス"], "handlers": ["佐藤", "開発側の PM"], "raised": "2027-04-13", "reviewed": "2027-04-12",
                    "review_h": 2, "fix_h": 3.5},
          [{"no": i + 1, "what": f"指摘 {i + 1}", "status": st} for i, st in enumerate(["対応中", "完了", "回答済"])])
    before = allp[0].read_bytes()
    # 成果物の名前が変わっても、同じ ID の台帳があれば作らない・開かない
    allp2, new2 = RS.ensure(tmp_path, [{"id": "DOC-R01", "name": "業務要件定義書（改）"}] + docs[1:], _people(), None, "2026-12-21")
    assert new2 == [] and allp2[0] == allp[0] and allp[0].read_bytes() == before
    pr = RS.parse(allp[0])
    assert pr["fields"]["reviewers"] == ["情シス"] and pr["fields"]["handlers"] == ["佐藤", "開発側の PM"] and not pr["legacy"]
    c = RS.counts(RS.read(allp[0]), pr["fields"])
    assert c["total"] == 3 and c["open"] == 2 and c["closed"] == 1 and c["statuses"]["回答済"] == 1
    assert c["review_h"] == 2.0 and c["fix_h"] == 3.5 and str(c["raised"]) == "2027-04-13"
    s = RS.summarize(tmp_path, docs, "2026-12-20")
    sw = lw(s)["成果物ごと"]
    row = [sw.cell(row=5, column=j).value for j in range(1, 18)]
    assert row[:2] == ["業務要件定義書", "DOC-R01"] and str(row[2])[:10] == "2027-04-13" and row[5] == "情シス" and row[6] == "佐藤・開発側の PM"
    assert row[7:10] == [2.0, 3.5, 3] and row[16] == 2   # 工数・件数・残り
    assert [sw.cell(row=6, column=j).value for j in (1, 10)] == ["システム要件定義書", 0]


def _old_ledger(path, did, name, rows):
    """前の形の台帳（19 列。見出しは 5 行目）を手で作る。"""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "指摘"
    ws["A1"] = f"{name} のレビュー指摘表"
    ws["C2"] = f"{name}（{did}）"
    for j, h in enumerate(OLD_HEADS, 1):
        ws.cell(row=5, column=j, value=h)
    for i, row in enumerate(rows, 6):
        for k, v in row.items():
            ws.cell(row=i, column=OLD_HEADS.index(k) + 1, value=v)
    wb.save(path)


def test_前の形の台帳も見出しの名前で読める():
    import datetime as dt
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        p = pathlib.Path(t) / "DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx"
        _old_ledger(p, "DOC-R01", "業務要件定義書", [
            {"No": 1, "レビュー確認日": dt.date(2027, 4, 12), "指摘者（客先）": "情シス", "指摘ステータス": "修正依頼", "該当指摘箇所": "3-1",
             "指摘内容": "手順が無い", "指摘内容に関する回答": "足す", "回答日": dt.date(2027, 4, 14), "レビュー対応者": "佐藤",
             "対応ステータス": "対応中", "レビュー工数（時間）": 1, "指摘修正工数（時間）": 2},
            {"No": 2, "レビュー確認日": dt.date(2027, 4, 12), "指摘ステータス": "質問", "指摘内容": "なぜ", "対応ステータス": "完了",
             "完了確認日": dt.date(2027, 4, 15), "レビュー工数（時間）": 0.5}])
        pr = RS.parse(p)
        assert pr["error"] == "" and pr["missing"] == [] and pr["extra"] == [] and pr["legacy"]
        r1 = pr["rows"][0]
        assert (r1["where"], r1["by"], r1["answer"], r1["handler"]) == ("3-1", "情シス", "足す", "佐藤")   # 新しいキーで読む
        c = RS.counts(RS.read(p), pr["fields"])
        assert c["total"] == 2 and c["open"] == 1 and c["review_h"] == 1.5 and c["fix_h"] == 2.0   # ヘッダが無いので行の工数の合計
        prop = RS.wbs_proposal(pr["rows"], pr["fields"])
        assert prop[RS.WBS_REVIEW] == {"actual_start": dt.date(2027, 4, 12), "status": "レビュー中"}
        assert prop[RS.WBS_FIX] == {"actual_start": dt.date(2027, 4, 14)}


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
    shutil.copy(ROOT / "tests/tools/fixtures/lists.yaml", root / "docs/lists.yaml")
    files = {
        "docs/01-requirements/04-plan/plan.yaml": PLAN_YAML,
        "docs/01-requirements/02-business/stakeholders.yaml": yaml.safe_dump(
            {"meta": {"title": "関係者", "renders_to": [{"doc": "DOC-R01", "part": "2"}]},
             "items": [{"id": "SH-06", "role": "情報システム部（発注の窓口）", "abbr": "情シス"}, {"id": "SH-16", "role": "開発側の PM"},
                       {"id": "SH-17", "role": "要件定義チーム"}]}, allow_unicode=True),
        "docs/01-requirements/02-business/business-requirements.yaml": yaml.safe_dump(
            {"meta": {"title": "業務要件", "renders_to": [{"doc": "DOC-R01", "part": "3"}]},
             "items": [{"id": "BR-001", "name": "受注の登録"}]}, allow_unicode=True),
        "deliverables/20-要件定義/DOC-R01_業務要件定義書/DOC-R01_業務要件定義書.html": HTML,
    }
    for rel, t in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(t, encoding="utf-8")
    return root


def _ledger(path, d, rows, extra_col=None, fields=None):
    """雛形を作ってヘッダと行を書く（共有の場で客先と回した台帳の代わり）。"""
    RS.build(path, d, [("情シス", ""), ("開発側の PM", ""), ("要件定義チーム", "")], None, "2026-12-20")
    if extra_col:
        wb = load_workbook(path)
        wb["指摘"].cell(row=RS.HEAD, column=len(RS.COLS) + 1, value=extra_col)
        wb.save(path)
    f = {"reviewers": ["情シス"], "handlers": ["要件定義チーム"], "raised": "2027-04-13", "reviewed": "2027-04-12"}
    _fill(path, {**f, **(fields or {})}, rows)


def _r(no, **kw):
    base = {"no": no, "by": "情シス", "where": "3-1 業務要件", "what": f"指摘 {no}", "status": "未着手"}
    return {**base, **kw}


def test_確認は台帳_行_欄を示して欠けと食い違いを知らせる(tmp_path):
    import datetime as dt
    root = _case(tmp_path)
    inc = root / RS.INCOMING
    inc.mkdir(parents=True)
    r01 = inc / "DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx"
    _ledger(r01, {"id": "DOC-R01", "name": "業務要件定義書"}, [
        _r(1, by=None),                                                        # RV3 レビュー者の空き
        _r(2, status="完了"),                                                  # RV5 完了なのに対応内容が無い
        _r(3),                                                                 # RV5 対応内容が無いまま（起票日から）
        _r(4, by="田中部長", answer="a", status="対応中"),                        # RV7 関係者に無い
        _r(5, where="9-2 謎の章 FN-999", answer="a", status="対応中"),           # RV8 章と ID
        _r(5, answer="a", status="済み"),                                       # RV9 No の重なり・RV10 一覧に無い値
    ], extra_col="客先の部署",                                                  # RV2 雛形に無い列
        fields={"handlers": ["要件定義チーム", "鈴木"], "completed": "2027-04-20", "fix_h": "たくさん"})   # RV7・RV4・RV10（ヘッダ）
    odd = inc / "台帳.xlsx"
    _ledger(odd, {"id": "", "name": "何か"}, [_r(1)])                          # RV1 どの成果物か分からない
    _, finds, _ = RS.check_files(root, [r01, odd], today=dt.date(2027, 4, 30))
    got = {(f["code"], f["row"], f["col"]) for f in finds if f["file"] == r01.name}
    F = RS.FIRST
    cells = RS.head_cells()
    from openpyxl.utils import coordinate_to_tuple as ct
    hr = {k: ct(v[0])[0] for k, v in cells.items()}
    assert ("RV3", F, None) in got and ("RV5", F + 1, "対応内容") in got and ("RV5", F + 2, "対応内容") in got
    assert ("RV7", F + 3, "レビュー者") in got and ("RV7", hr["handlers"], "指摘対応者（開発側）") in got
    assert ("RV4", hr["completed"], "完了日") in got and ("RV10", hr["fix_h"], "対応工数（時間）") in got
    assert sorted(f["msg"].split(":")[0] for f in finds if f["code"] == "RV8") == ["文書に無い ID を指している", "文書に無い章を指している"]
    assert ("RV9", F + 5, "No") in got and ("RV10", F + 5, "対応ステータス") in got
    assert any(f["code"] == "RV2" and "客先の部署" in f["msg"] for f in finds)
    assert not any(f["code"] == "RV2" and "前の形" in f["msg"] for f in finds)
    assert not any(c == "RV8" for c, r, _ in got if r != F + 4)   # 文書にある章（3-1）は知らせない
    assert [f["level"] for f in finds if f["file"] == odd.name] == ["error"]
    assert "| 警告 | RV4 |" in RS.findings_md(finds)
    # 全部閉じたのに完了日が無い
    done = inc / "DOC-P15_レビュー指摘表_DOC-R02_システム要件定義書.xlsx"
    _ledger(done, {"id": "DOC-R02", "name": "システム要件定義書"}, [_r(1, answer="直した", status="完了")])
    _, f2, _ = RS.check_files(root, [done], today=dt.date(2027, 4, 30))
    assert [(f["code"], f["col"]) for f in f2] == [("RV4", "完了日")]
    # 前の形の台帳は読めるが、新しい雛形で回すよう知らせる
    old = inc / "DOC-P15_レビュー指摘表_DOC-R02_システム要件定義書.xlsx"
    old.unlink()
    _old_ledger(old, "DOC-R02", "システム要件定義書", [{"No": 1, "レビュー確認日": dt.date(2027, 4, 12), "指摘者（客先）": "情シス",
                                                      "指摘ステータス": "修正依頼", "該当指摘箇所": "1", "指摘内容": "a", "対応ステータス": "完了"}])
    _, f3, _ = RS.check_files(root, [old], today=dt.date(2027, 4, 30))
    assert {(f["code"], f["col"]) for f in f3} == {("RV2", None), ("RV4", "完了確認日"), ("RV5", "指摘内容に関する回答")}


def test_取込は成果物に当たる行の客先レビューと修正だけを書き_人の値と他の行は変えない(tmp_path):
    import datetime as dt
    root = _case(tmp_path)
    tpl = root / "deliverables/20-要件定義/DOC-R01_業務要件定義書/_レビュー/雛形"
    tpl.mkdir(parents=True)
    t = tpl / "DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx"
    RS.build(t, {"id": "DOC-R01", "name": "業務要件定義書"}, [], None, "2026-12-20")
    t_bytes = t.read_bytes()
    inc = root / RS.INCOMING
    inc.mkdir(parents=True)
    f = inc / "DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書 (1).xlsx"   # 共有の場から落とすと名前に番号が付くことがある
    _ledger(f, {"id": "DOC-R01", "name": "業務要件定義書"}, [
        _r(1, where="3-1 BR-001 の手順", answer="手順を足す", status="対応中", handler="要件定義チーム"),
        _r(2, where="全体の書き方", answer="直す", status="対応中"),
        _r(3, answer="答え", status="完了"),
    ], fields={"review_h": 3, "fix_h": 5})
    f2 = inc / "DOC-P15_レビュー指摘表_DOC-R02_システム要件定義書.xlsx"
    _ledger(f2, {"id": "DOC-R02", "name": "システム要件定義書"}, [_r(1, where="1 範囲", answer="直した", status="完了")],
            fields={"raised": "2027-04-20", "reviewed": "2027-04-19", "completed": "2027-04-22"})
    f3 = inc / "DOC-P15_レビュー指摘表_DOC-D13_画面一覧.xlsx"
    _ledger(f3, {"id": "DOC-D13", "name": "画面一覧"}, [_r(1, where="2 一覧", answer="a", status="対応中")])
    p = RS.plan_import(root, [f, f2, f3], today=dt.date(2027, 4, 20))
    assert p["blocked"] == [] and p["summary"][0]["total"] == 3 and p["summary"][0]["open"] == 2
    assert p["summary"][0]["review_h"] == 3 and p["summary"][0]["fix_h"] == 5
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
    md = RS.plan_md(p)
    assert "全体の書き方" in md and "根拠を示せる項目が無い" in md and "| 情シス | 要件定義チーム | 対応中 |" in md and "残り 3 件" in RS.pr_md(p)
    plan_rel = "docs/01-requirements/04-plan/plan.yaml"
    before = yaml.safe_load((root / plan_rel).read_text(encoding="utf-8"))
    res = RS.apply_import(root, p, today="2027-04-20", render_after=False)
    text = (root / plan_rel).read_text(encoding="utf-8")
    after = yaml.safe_load(text)
    assert "# 計画（コメントは残る）" in text and "# 塊の形・steps なし" in text
    for i in (0, 3, 4, 5):
        assert after["wbs"]["items"][i] == before["wbs"]["items"][i], i   # 狙った行の他は変わらない
    st = {s["step"]: s for s in after["wbs"]["items"][1]["steps"] if isinstance(s, dict)}
    assert st["客先レビュー"] == {"step": "客先レビュー", "actual_start": dt.date(2027, 4, 12), "status": "レビュー中"}   # レビュー日
    assert st["客先指摘の修正"] == {"step": "客先指摘の修正", "actual_start": dt.date(2027, 4, 13)}   # 起票日
    assert {k: v for k, v in after["wbs"]["items"][1].items() if k != "steps"} == before["wbs"]["items"][1]
    r02 = after["wbs"]["items"][2]["steps"]   # 客先レビューは人の状況（保留）なので残し、客先指摘の修正だけ書く
    assert r02[3] == before["wbs"]["items"][2]["steps"][3]
    assert r02[4] == {"step": "客先指摘の修正", "actual_start": dt.date(2027, 4, 20), "actual_end": dt.date(2027, 4, 22)}   # 起票日〜完了日
    assert t.read_bytes() == t_bytes   # 雛形は変えない
    recv = root / "deliverables/20-要件定義/DOC-R01_業務要件定義書/_レビュー/DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx"
    assert recv.exists() and not f.exists() and res["moved"].parent.parent.name == "done" and (res["moved"] / f.name).exists()
    sw = load_workbook(res["summary"])["成果物ごと"]
    row = next(r for r in range(5, 60) if sw.cell(row=r, column=2).value == "DOC-R01")
    assert [sw.cell(row=row, column=c).value for c in (8, 9, 10, 17)] == [3, 5, 3, 2]   # レビュー工数・対応工数・件数・残り


def test_塊の形の_steps_も狙った作業だけを書く():
    text = PLAN_YAML.replace("      end: 2027-04-30\n    - {phase", "      end: 2027-04-30\n      steps:   # 例\n        - 作成\n        - 客先レビュー\n    - {phase", 1)
    plan = yaml.safe_load(text)
    items, _log = RS.wbs_changes(plan, [1], {"客先レビュー": {"actual_start": __import__("datetime").date(2027, 4, 12)}})
    new = yaml.safe_load(RS.write_wbs(text, items))
    assert new["wbs"]["items"][1]["steps"] == ["作成", {"step": "客先レビュー", "actual_start": __import__("datetime").date(2027, 4, 12)}]
    assert new["wbs"]["items"][2] == plan["wbs"]["items"][2]


def test_前の形の空の雛形だけを新しい形で作り直し_人が書いた雛形は残す(tmp_path):
    import datetime as dt
    d1, d2 = {"id": "DOC-R01", "name": "業務要件定義書"}, {"id": "DOC-R02", "name": "システム要件定義書"}
    empty = tmp_path / RS.file_name(d1)
    _old_ledger(empty, "DOC-R01", "業務要件定義書", [])
    used = tmp_path / RS.file_name(d2)
    _old_ledger(used, "DOC-R02", "システム要件定義書", [{"No": 1, "レビュー確認日": dt.date(2027, 4, 12), "指摘内容": "a"}])
    before = used.read_bytes()
    _, new = RS.ensure(tmp_path, [d1, d2], _people(), None, "2026-12-21")
    assert new == [empty] and not RS.parse(empty)["legacy"] and RS.parse(empty)["missing"] == []
    assert used.read_bytes() == before
