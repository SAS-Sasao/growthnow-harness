"""レビュー指摘表（DOC-P15。tools/review_sheet.py。2026-12-20 オーナー指摘 111）。"""
import pathlib
import re
import sys

import pytest
import yaml
from openpyxl import load_workbook

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ledger_1224 as O   # 前の形（2026-12-24 の形）の台帳
import review_sheet as RS
import visual_check as V

CATALOG = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
# 上の欄（指摘のシートがレビューの記録を兼ねる）と、指摘の表の列
OWNER_HEAD = ["対象の成果物", "対象の版", "起票日", "レビュー日", "完了日", "結論", "レビュー者（発注元）", "指摘対応者（開発側）"]
COLS = ["No", "回", "指摘箇所", "区分", "重要度", "指摘内容", "レビュー者", "起票日", "対応方針", "対応内容", "原因", "反映した版", "横展開",
        "横展開先", "指摘対応者", "対応期限", "回答日", "状態", "確認日"]
# 前の形（2026-12-21）の台帳の見出し
HEADS_1221 = ["No", "指摘箇所", "指摘内容", "レビュー者", "対応内容", "指摘対応者", "対応ステータス"]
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


def _sides():
    return RS.people_sides(*_sources())


def _sources():
    sh = {"items": [{"id": "SH-06", "role": "情報システム部（発注の窓口）", "label": "情報システム部", "abbr": "情シス"},
                    {"id": "SH-16", "role": "開発側の PM"}]}
    plan = {"team": [{"role": "設計チーム", "who": ["佐藤", "SH-16"]}]}
    return sh, plan


def _people():
    sh = {"items": [{"id": "SH-06", "role": "情報システム部（発注の窓口）", "label": "情報システム部", "abbr": "情シス"},
                    {"id": "SH-16", "role": "開発側の PM"}]}
    plan = {"team": [{"role": "設計チーム", "who": ["佐藤", "SH-16"]}]}
    return RS.people_list(sh, plan)


def test_関係者の一覧は関係者の短い呼び名と体制の個人():
    assert _people() == [("情シス", "情報システム部（発注の窓口）"), ("開発側の PM", ""), ("佐藤", "")]



def test_所属の無い前からの案件でも_記録表のどちら側の人かは_0_9_0_の前と同じ():
    """参画者の表に所属（side）が無い前からの案件（お試し案件も）で、レビュー記録表の側が変わらない（工数を顧客側と開発側に分けて数える元）。
    体制図は所属だけで厳しく見るが、記録表は所属が無ければ前と同じ見分け（部署と役割）で読む。所属があれば所属が先。"""
    st = {"items": [
        {"id": "SH-01", "abbr": "情シス", "role": "情報システム部（発注の窓口）", "dept": "情報システム部"},
        {"id": "SH-02", "abbr": "開発側の PM", "role": "開発側の PM", "dept": "開発部"},
        {"id": "SH-03", "abbr": "設計", "role": "設計の担当", "dept": "GrowthNow 開発部"},
        {"id": "SH-04", "abbr": "営業", "role": "営業", "dept": "営業本部", "side": "開発側"}]}   # 所属があれば所属が先
    got = {k: v[1] for k, v in RS._people(st, {"team": []}).items()}
    assert got == {"情シス": "発注元", "開発側の PM": "開発側", "設計": "開発側", "営業": "開発側"}, got


def test_空の台帳は指摘の_1_枚に記録の欄と表を持ち_人ごとの工数の欄と計_選ぶ欄の一覧_定義を持つ(tmp_path):
    d = {"id": "DOC-R01", "name": "業務要件定義書"}
    p = tmp_path / RS.file_name(d)
    RS.build(p, d, _people(), None, "2026-12-26", _sides())
    wb = load_workbook(p)
    assert wb.sheetnames[:4] == ["指摘", "集計", "記入のしかた", "関係者"] and wb["リスト"].sheet_state == "hidden"
    assert not {"レビューの記録", "回の結論"} & set(wb.sheetnames)   # 書くシートは指摘の 1 枚だけ
    ws = wb["指摘"]
    assert [ws.cell(row=RS.HEAD, column=j).value.replace("\n", "") for j in range(1, len(RS.COLS) + 1)] == COLS
    assert (RS.HEAD, ws.freeze_panes) == (12, "A13") and ws.cell(row=RS.FIRST, column=1).value is None
    # 上の欄: 左に成果物と日付と結論、名前の左横にその人の工数（5 人ずつ）、計は数式
    assert [ws.cell(row=r, column=1).value for r in range(3, 9)] == OWNER_HEAD[:6] and ws["C3"].value == "業務要件定義書（DOC-R01）"
    assert [h[1] for h in RS.HEAD_FIELDS] == OWNER_HEAD
    for hours, name, title in (("E", "F", "レビュー者（発注元）"), ("I", "J", "指摘対応者（開発側）")):
        assert (ws[f"{hours}3"].value, ws[f"{name}3"].value) == ("工数（時間）", title)
        assert all(ws[f"{c}{r}"].value is None for c in (hours, name) for r in range(4, 9))   # 人が書く欄
        assert (ws[f"{hours}9"].value, ws[f"{name}9"].value) == (f"=SUM({hours}4:{hours}8)", "計")
    cells = RS.head_cells()
    assert cells["reviewers"] == [f"F{r}" for r in range(4, 9)] and cells["handlers_h"] == [f"I{r}" for r in range(4, 9)]
    # 書く側で見出しの色を分ける（発注元 = 濃い藍・開発側 = 薄い藍）
    fill = lambda c: c.fill.fgColor.rgb[-6:]
    cust, vend = RS.ST.color("indigo"), RS.ST.color("indigo_light")
    got = [fill(ws.cell(row=RS.HEAD, column=j)) for j in range(1, len(RS.COLS) + 1)]
    assert got == [cust if RS.SIDE[k] == RS.CUSTOMER else vend for k, _, _, _ in RS.COLS] and got[-1] == cust
    assert (fill(ws["E3"]), fill(ws["F3"]), fill(ws["I3"]), fill(ws["J3"])) == (cust, cust, vend, vend)
    assert ws["A11"].value == "発注元（レビュー者）が書く" and ws["I11"].value == "開発側（指摘対応者）が書く"
    every = {ws.cell(row=RS.HEAD, column=j).value for j in range(1, len(RS.COLS) + 1)}
    assert not every & {"作り込み工程", "仕組みで止められたか", "再発防止の行き先"}
    # 入力規則: 上の欄（人・工数・日付・結論）と表の列
    dvs = {dv.formula1: {str(x) for x in dv.sqref.ranges} for dv in ws.data_validations.dataValidation if dv.type == "list"}
    last = RS.FIRST + RS.ROWS - 1
    L = RS._L
    for name, key in (("L_review_status", "status"), ("L_review_category", "category"), ("L_review_severity", "severity"),
                      ("L_review_policy", "policy"), ("L_review_cause", "cause"), ("L_review_spread", "spread")):
        assert dvs[name] == {f"{L(key)}{RS.FIRST}:{L(key)}{last}"}, name
    assert {f"{L(k)}{RS.FIRST}:{L(k)}{last}" for k in ("by", "handler")} <= dvs[RS.NAME_PEOPLE]
    covers = lambda kind, ref: any(ref in dv.sqref for dv in ws.data_validations.dataValidation if dv.type == kind)
    assert all(covers("list", x) for x in ("F4", "F8", "J4", "J8", "C8")) and all(covers("decimal", x) for x in ("E4", "E8", "I4", "I8"))
    assert all(covers("date", x) for x in ("C5", "C6", "C7"))
    lst = wb["リスト"]
    vals = {lst.cell(row=1, column=c).value: [lst.cell(row=r, column=c).value for r in range(2, 12) if lst.cell(row=r, column=c).value]
            for c in range(1, lst.max_column + 1)}
    assert vals["レビュー指摘の状態"] == RS.STATUSES and vals["レビューの結論"] == ["合格", "条件つき合格", "再レビュー"]
    assert vals["指摘の区分"] == ["誤り", "不足", "改善の提案", "質問", "要望", "確認の依頼"]
    assert vals["指摘の原因"] == ["記載の誤り", "考慮の漏れ", "表現の不明確", "文書間の不整合", "認識の相違", "標準・規約の違反", "レビュー不足", "前提の変化",
                             "情報の提供待ち"]
    assert RS.ORIGIN["レビュー不足"] == "開発側"
    assert [wb["関係者"].cell(row=r, column=3).value for r in (5, 6, 7)] == ["発注元", "開発側", "開発側"]
    # 集計: 状態・区分・原因・指摘対応者・回ごとの件数と、所属ごと・人ごとの工数（上の欄を足す数式）
    sm = wb["集計"]
    first = {str(sm.cell(row=r, column=1).value): r for r in range(1, sm.max_row + 1) if sm.cell(row=r, column=1).value}
    assert "COUNTIFS(" in sm.cell(row=first["未着手"], column=2).value and f"'指摘'!${L('status')}$" in sm.cell(row=first["未着手"], column=2).value
    assert {"再指摘", "レビュー不足", "確認の依頼", "1 回目", "所属ごとの工数（時間）", "人ごとの工数（時間）", "1 時間あたりの指摘の数"} <= set(first)
    row = lambda r: [str(sm.cell(row=r, column=j).value) for j in range(1, 6)]
    assert any("'指摘'!E9" in x for x in row(first["発注元"])) and any("'指摘'!I9" in x for x in row(first["開発側"]))
    body = " ".join(str(c.value) for r in sm.iter_rows() for c in r if c.value)
    assert all(f"'指摘'!{c}{r}" in body for c in "EFIJ" for r in range(4, 9)) and "レビューの記録" not in body and "規模" not in body
    # 記入のしかた: 定義と完了の条件、2 回目以降の書き方、上の欄の書き方
    text = "".join(str(c.value) for r in wb["記入のしかた"].iter_rows() for c in r if c.value).replace("\n", "")
    for w in ("合意した範囲の外の追加・変更", "再レビューで確認し、確認日を書く", "転記・計算・誤字", "残り（完了・対応しない以外の指摘）が 0 件",
              "変更管理台帳", "問合せ一覧", "横展開先の直しが済", "2 回目以降のレビュー", "=2+0.5", "指摘が 0 件", "前のレビューで見つけるべきだった"):
        assert w in text, w
    assert "「レビューの記録」" not in text and "「回の結論」" not in text
    r = V.Rep(p, tmp_path)
    V.check_xlsx(p, r)
    assert not [i for i in r.issues if i["level"] == "fatal"]


def _fill(path, fields: dict, rows: list[dict]):
    """上の欄と表の行を書く（共有の場で回した台帳の代わり）。人は「名前」か「(名前, 工数)」。"""
    import datetime as dt
    wb = load_workbook(path)
    ws = wb["指摘"]
    cells = RS.head_cells()
    for k, v in fields.items():
        for i, x in enumerate(v if isinstance(v, list) else [v]):
            if k in ("reviewers", "handlers"):
                x, h = x if isinstance(x, tuple) else (x, None)
                ws[cells[f"{k}_h"][i]] = h
            ws[cells[k][i]] = dt.date.fromisoformat(x) if k in ("raised", "reviewed", "completed") and x else x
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
    _fill(allp[0], {"reviewers": ["情シス"], "handlers": ["佐藤", "開発側の PM"], "raised": "2027-04-13", "reviewed": "2027-04-12"},
          [{"no": i + 1, "what": f"指摘 {i + 1}", "status": st} for i, st in enumerate(["対応中", "完了", "回答済"])])
    before = allp[0].read_bytes()
    # 成果物の名前が変わっても、同じ ID の台帳があれば作らない・開かない
    allp2, new2 = RS.ensure(tmp_path, [{"id": "DOC-R01", "name": "業務要件定義書（改）"}] + docs[1:], _people(), None, "2026-12-21")
    assert new2 == [] and allp2[0] == allp[0] and allp[0].read_bytes() == before
    pr = RS.parse(allp[0])
    assert pr["fields"]["reviewers"] == ["情シス"] and pr["fields"]["handlers"] == ["佐藤", "開発側の PM"] and not pr["legacy"]
    c = RS.counts(RS.read(allp[0]), pr["fields"])
    assert c["total"] == 3 and c["open"] == 2 and c["closed"] == 1 and c["statuses"]["回答済"] == 1
    assert str(c["raised"]) == "2027-04-13"
    s = RS.summarize(tmp_path, docs, "2026-12-20")
    sw = lw(s)["成果物ごと"]
    row = [sw.cell(row=5, column=j).value for j in range(1, 17)]
    assert row[:2] == ["業務要件定義書", "DOC-R01"] and str(row[2])[:10] == "2027-04-13" and row[5] == "情シス" and row[6] == "佐藤・開発側の PM"
    assert row[7] == 3 and row[15] == 2   # 件数・残り
    assert [sw.cell(row=6, column=j).value for j in (1, 8)] == ["システム要件定義書", 0]
    assert (tmp_path / "_DOC-P15_内部レビューの集計_社内.xlsx").exists()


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
        assert pr["error"] == "" and pr["extra"] == [] and pr["legacy"] and pr["shape"] == RS.SHAPE_19
        assert "回" in pr["missing"] and "指摘内容" not in pr["missing"]   # 19 列の形に無い欄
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


LOG = [{"round": 1, "rtype": "客先", "person": "情シス", "work": "レビュー", "date": "2027-04-12", "hours": 1},
       {"round": 1, "rtype": "客先", "person": "要件定義チーム", "work": "指摘の対応", "hours": 2}]


def _ledger(path, d, rows, extra_col=None, fields=None, log=None):
    """前の形（2026-12-24 の形）の台帳に、レビューの記録・ヘッダ・行を書く。この形で回している台帳は今までどおり読める。"""
    O.ledger(path, d, rows, LOG if log is None else log, extra_col, fields)


def _new(path, d, rows, fields=None):
    """いまの形の台帳に、上の欄と行を書く（名前に「指摘表_社内」があれば社内の台帳）。"""
    RS.build(path, d, [("情シス", ""), ("開発側の PM", ""), ("要件定義チーム", "")], None, "2026-12-26",
             {"情シス": "発注元", "開発側の PM": "開発側", "要件定義チーム": "開発側"}, internal=RS.is_internal(path))
    _fill(path, HEAD_OK if fields is None else fields, rows)


HEAD_OK = {"version": "0.3 版", "raised": "2027-04-13", "reviewed": "2027-04-12", "reviewers": [("情シス", 2)], "handlers": [("要件定義チーム", 3)]}


def _r(no, **kw):
    base = {"no": no, "round": 1, "category": "誤り", "severity": "中", "by": "情シス", "where": "3-1 業務要件", "what": f"指摘 {no}", "status": "未着手"}
    out = {**base, **kw}
    if out["status"] != "未着手" and "policy" not in out:
        out["policy"] = "回答のみ"
    return out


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
        fields={"completed": "2027-04-20"},                                    # RV4
        log=[*LOG, {"round": 1, "rtype": "客先", "person": "鈴木", "work": "指摘の対応", "size": "たくさん"}])   # RV7（記録）
    odd = inc / "台帳.xlsx"
    _ledger(odd, {"id": "", "name": "何か"}, [_r(1)])                          # RV1 どの成果物か分からない
    _, finds, _ = RS.check_files(root, [r01, odd], today=dt.date(2027, 4, 30))
    got = {(f["code"], f["row"], f["col"]) for f in finds if f["file"] == r01.name}
    F = O.FIRST
    assert ("RV3", F, None) in got and ("RV5", F + 1, "対応内容") in got and ("RV5", F + 2, "対応内容") in got
    LF = O.LOG_FIRST
    assert ("RV7", F + 3, "レビュー者") in got and ("RV7", LF + 2, "氏名") in got
    assert ("RV4", O.ROW["completed"], "完了日") in got and "規模" not in {c for _, _, c in got}   # 規模は集計に使わないので、前の形の台帳に何が書いてあっても知らせない
    assert sorted(f["msg"].split(":")[0] for f in finds if f["code"] == "RV8") == ["文書に無い ID を指している", "文書に無い章を指している"]
    assert ("RV9", F + 5, "No") in got and ("RV10", F + 5, "状態") in got
    assert any(f["code"] == "RV2" and "客先の部署" in f["msg"] for f in finds)
    assert sum(1 for f in finds if f["code"] == "RV2" and "前の形の台帳（2026-12-24 の形）" in f["msg"]) == 1   # 読めるが、次からは今の雛形
    assert not any(c == "RV8" for c, r, _ in got if r != F + 4)   # 文書にある章（3-1）は知らせない
    assert not any(c in ("RV11", "RV12", "RV13", "RV14") for c, _, _ in got)
    assert [f["level"] for f in finds if f["file"] == odd.name] == ["error"]
    assert "| 警告 | RV4 |" in RS.findings_md(finds)
    # 全部閉じたのに完了日が無い
    done = inc / "DOC-P15_レビュー指摘表_DOC-R02_システム要件定義書.xlsx"
    _ledger(done, {"id": "DOC-R02", "name": "システム要件定義書"}, [_r(1, answer="直した", status="完了", closed=dt.date(2027, 4, 18))])
    _, f2, _ = RS.check_files(root, [done], today=dt.date(2027, 4, 30))
    assert [(f["code"], f["col"]) for f in f2] == [("RV2", None), ("RV4", "完了日")]
    # 前の形の台帳は読めるが、新しい雛形で回すよう知らせる
    old = inc / "DOC-P15_レビュー指摘表_DOC-R02_システム要件定義書.xlsx"
    old.unlink()
    _old_ledger(old, "DOC-R02", "システム要件定義書", [{"No": 1, "レビュー確認日": dt.date(2027, 4, 12), "指摘者（客先）": "情シス",
                                                      "指摘ステータス": "修正依頼", "該当指摘箇所": "1", "指摘内容": "a", "対応ステータス": "完了"}])
    _, f3, _ = RS.check_files(root, [old], today=dt.date(2027, 4, 30))
    assert {(f["code"], f["col"]) for f in f3} == {("RV2", None), ("RV4", "完了確認日"), ("RV5", "指摘内容に関する回答")}
    assert "19 列の形" in next(f["msg"] for f in f3 if f["code"] == "RV2")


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
        _r(1, round=2, where="3-1 BR-001 の手順", answer="手順を足す", status="対応中", handler="要件定義チーム"),
        _r(2, round=2, where="全体の書き方", answer="直す", status="対応中"),
        _r(3, round=2, answer="答え", status="完了"),
    ], log=[{"round": 2, "rtype": "客先", "person": "情シス", "work": "レビュー", "hours": 3, "date": "2027-04-12"},
            {"round": 2, "rtype": "客先", "person": "要件定義チーム", "work": "指摘の対応", "hours": 5}])
    f_in = inc / "_DOC-P15_レビュー指摘表_社内_DOC-R01_業務要件定義書.xlsx"
    _ledger(f_in, {"id": "DOC-R01", "name": "業務要件定義書"},
            [_r(1, what="社内だけの指摘", by="開発側の PM", severity="低", answer="直した", status="完了")],
            fields={"raised": "2027-04-08"},
            log=[{"round": 1, "rtype": "内部", "person": "開発側の PM", "work": "レビュー", "hours": 2, "date": "2027-04-08"}])
    f2 = inc / "DOC-P15_レビュー指摘表_DOC-R02_システム要件定義書.xlsx"
    _ledger(f2, {"id": "DOC-R02", "name": "システム要件定義書"}, [_r(1, where="1 範囲", answer="直した", status="完了")],
            fields={"raised": "2027-04-20", "completed": "2027-04-22"},
            log=[{"round": 1, "rtype": "客先", "person": "情シス", "work": "レビュー", "hours": 1, "date": "2027-04-19"}])
    f3 = inc / "DOC-P15_レビュー指摘表_DOC-D13_画面一覧.xlsx"
    _ledger(f3, {"id": "DOC-D13", "name": "画面一覧"}, [_r(1, where="2 一覧", answer="a", status="対応中")])
    p = RS.plan_import(root, [f, f_in, f2, f3], today=dt.date(2027, 4, 20))
    assert p["blocked"] == [] and p["summary"][0]["total"] == 3 and p["summary"][0]["open"] == 2
    assert [(x["did"], x["kind"], x["total"]) for x in p["summary"][:2]] == [("DOC-R01", "客先", 3), ("DOC-R01", "内部", 1)]
    acts = {(x["task"], x["step"], x["field"]): x["act"] for x in p["wbs_log"]}
    assert acts[("業務要件の作成", "客先レビュー", "actual_start")] == "書く"
    assert acts[("業務要件の作成", "客先レビュー", "status")] == "書く"            # 残りがあるのでレビュー中
    assert acts[("業務要件の作成", "客先指摘の修正", "actual_start")] == "書く"
    assert all(a.startswith("書かない（状況が人の値 保留）") for (task, step, field), a in acts.items()
               if task == "機能要件の作成" and step == "客先レビュー" and field != "actual_hours")
    assert acts[("機能要件の作成", "客先レビュー", "actual_hours")] == "書く"   # 工数は日付の食い違いと別に足す
    assert acts[("業務要件の作成", "内部レビュー", "actual_hours")] == "書く"
    assert acts[("機能要件の作成", "客先指摘の修正", "actual_end")] == "書く"
    assert all(a.startswith("書かない（どの行に当たるか") for (task, _, _), a in acts.items() if task == "受注の画面・出荷の画面")   # 章ごとの 2 行
    assert not any(task in ("問合せの管理", "方式の設計") for task, _, _ in acts)   # 他の成果物の行は見ない
    assert [q["internal_ratio"] for q in p["quality"] if q["did"] == "DOC-R01"] == [1 / 4]   # 指標は両方の台帳を数える
    fx = {(x["did"], x["no"]): x for x in p["fixes"]}
    assert set(fx) == {("DOC-R01", "1"), ("DOC-R01", "2"), ("DOC-D13", "1")}
    assert {(c["file"], c["at"]) for c in fx[("DOC-R01", "1")]["candidates"]} == {
        ("docs/01-requirements/02-business/business-requirements.yaml", "items[BR-001]")}   # 同じ原本のファイルの候補は重ねない
    assert fx[("DOC-R01", "2")]["candidates"] == []   # 根拠の無いものは候補に出さない
    md = RS.plan_md(p)
    assert "全体の書き方" in md and "根拠を示せる項目が無い" in md and "| 情シス | 要件定義チーム | 対応中 |" in md and "残り 3 件" in RS.pr_md(p)
    assert "うち社内 1 個" in RS.pr_md(p)
    plan_rel = "docs/01-requirements/04-plan/plan.yaml"
    before = yaml.safe_load((root / plan_rel).read_text(encoding="utf-8"))
    res = RS.apply_import(root, p, today="2027-04-20", render_after=False)
    text = (root / plan_rel).read_text(encoding="utf-8")
    after = yaml.safe_load(text)
    assert "# 計画（コメントは残る）" in text and "# 塊の形・steps なし" in text
    for i in (0, 3, 4, 5):
        assert after["wbs"]["items"][i] == before["wbs"]["items"][i], i   # 狙った行の他は変わらない
    st = {s["step"]: s for s in after["wbs"]["items"][1]["steps"] if isinstance(s, dict)}
    assert st["客先レビュー"] == {"step": "客先レビュー", "actual_start": dt.date(2027, 4, 12), "status": "レビュー中",
                             "actual_hours": [{"round": 2, "who": "情シス", "hours": 3}]}   # レビュー日と人ごと・回ごとの工数
    assert st["客先指摘の修正"] == {"step": "客先指摘の修正", "actual_start": dt.date(2027, 4, 13),
                              "actual_hours": [{"round": 2, "who": "要件定義チーム", "hours": 5}]}   # 起票日
    assert st["内部レビュー"] == {"step": "内部レビュー", "actual_hours": [{"round": 1, "who": "開発側の PM", "hours": 2}]}
    assert {k: v for k, v in after["wbs"]["items"][1].items() if k != "steps"} == before["wbs"]["items"][1]
    r02 = after["wbs"]["items"][2]["steps"]   # 客先レビューは人の状況（保留）なので残し、客先指摘の修正だけ書く
    assert r02[3] == {**before["wbs"]["items"][2]["steps"][3], "actual_hours": [{"round": 1, "who": "情シス", "hours": 1}]}
    assert r02[4] == {"step": "客先指摘の修正", "actual_start": dt.date(2027, 4, 20), "actual_end": dt.date(2027, 4, 22)}   # 起票日〜完了日
    assert t.read_bytes() == t_bytes   # 雛形は変えない
    recv = root / "deliverables/20-要件定義/DOC-R01_業務要件定義書/_レビュー/DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx"
    assert recv.exists() and not f.exists() and res["moved"].parent.parent.name == "done" and (res["moved"] / f.name).exists()
    sw = load_workbook(res["summary"])["成果物ごと"]
    row = next(r for r in range(5, 60) if sw.cell(row=r, column=2).value == "DOC-R01")
    assert [sw.cell(row=row, column=c).value for c in (8, 16)] == [3, 2]   # 件数・残り（社内の指摘は数えない）
    inner_stored = recv.with_name("_DOC-P15_レビュー指摘表_社内_DOC-R01_業務要件定義書.xlsx")
    assert inner_stored.exists() and not f_in.exists()
    # 客先と行うレビューの工数は発注元・開発側の両方が共有の集計に出る。内部レビューの指摘と工数は社内の集計だけ
    shared = load_workbook(res["summary"])
    inner = load_workbook(res["summary"].with_name("_DOC-P15_内部レビューの集計_社内.xlsx"))
    words = lambda wb_: [str(c.value) for n in wb_.sheetnames for r in wb_[n].iter_rows() for c in r if c.value]
    assert not [w for w in words(shared) if "社内だけの指摘" in w] and [w for w in words(inner) if "社内だけの指摘" in w]
    for x in recv.parent.glob("DOC-P15_*.xlsx"):   # 客先と回す台帳の控えに社内の指摘は無い
        assert not [w for w in words(load_workbook(x)) if "社内だけの指摘" in w], x.name
    ph = {r[0]: r[2:6] for r in shared["人ごとの工数"].iter_rows(min_row=5, values_only=True) if r[0]}
    assert ph["情シス"][:3] == (5, 0, 5) and ph["要件定義チーム"][:3] == (0, 7, 7) and "開発側の PM" not in ph
    assert ph["発注元"][:3] == (5, 0, 5) and ph["開発側"][:3] == (0, 7, 7)   # 所属ごとの合計
    head = [c.value.replace("\n", "") for c in shared["成果物ごと"][4] if c.value]
    assert head[-2:] == ["発注元の工数（時間）", "開発側の工数（時間）"]
    assert [sw.cell(row=row, column=c).value for c in (17, 18)] == [3, 5]
    iph = {r[0]: r[2:6] for r in inner["人ごとの工数"].iter_rows(min_row=5, values_only=True) if r[0]}
    assert iph["開発側の PM"] == (2, 0, 2) and "情シス" not in iph
    import review_metrics as RM
    rec = yaml.safe_load((root / RM.ANALYSIS).read_text(encoding="utf-8"))
    assert res["analysis_added"] == 0 and rec["items"] == []   # 直す指摘も横展開も無いので、指摘の行は足さない
    # 道具が WBS に入れた工数の控え（次の取り込みで置き換えてよい値か、人が直した値かを見分ける）
    assert {"doc": "DOC-R01", "step": "客先レビュー", "who": "情シス", "ledger": "前の形", "round": 2, "hours": 3} in rec["wbs_hours"]
    assert {x["doc"] for x in rec["wbs_hours"]} == {"DOC-R01", "DOC-R02"}
    import review_summary
    assert review_summary.stale(root) == ""   # 取込の集計は基準値と社内の記録を入れて作る（render が作り直さない）


def test_内部と客先の指摘の振り分けを間違えると_RV16_で取り込まない(tmp_path):
    import datetime as dt
    root = _case(tmp_path)
    inc = root / RS.INCOMING
    inc.mkdir(parents=True)
    R01, R02 = {"id": "DOC-R01", "name": "業務要件定義書"}, {"id": "DOC-R02", "name": "システム要件定義書"}
    inside = {"round": 1, "rtype": "内部", "person": "開発側の PM", "work": "レビュー", "date": "2027-04-08"}
    client = {"round": 2, "rtype": "客先", "person": "情シス", "work": "レビュー", "date": "2027-04-12"}
    f1 = inc / "DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx"   # 客先と回す台帳に内部の回
    _ledger(f1, R01, [_r(1, round=1, by="開発側の PM"), _r(2, round=2)], log=[inside, client])
    f2 = inc / "_DOC-P15_レビュー指摘表_社内_DOC-R01_業務要件定義書.xlsx"   # 社内の台帳に客先の回
    _ledger(f2, R01, [_r(1, round=2)], log=[client])
    f3 = inc / "DOC-P15_レビュー指摘表_DOC-R02_システム要件定義書.xlsx"   # 回が空きでどちらの指摘か分からない
    _ledger(f3, R02, [_r(1, round=None)], log=[client])
    p = RS.plan_import(root, [f1, f2, f3], today=dt.date(2027, 4, 20))
    assert sorted(p["blocked"]) == sorted(x.name for x in (f1, f2, f3)) and p["ok"] == []
    errs = {(x["file"], x["code"]) for x in p["findings"] if x["level"] == "error"}
    assert errs == {(f1.name, "RV16"), (f2.name, "RV16"), (f3.name, "RV16")}
    RS.apply_import(root, p, today="2027-04-20", render_after=False)
    out = root / "deliverables"
    assert not RS.DP.review_ledgers(out) and not RS.DP.review_ledgers(out, internal=True) and f1.exists() and f2.exists()


def test_雛形は客先と社内の_2_つで_社内の台帳は題とラベルで分かり_上の欄の人は書いた値のまま(tmp_path):
    import datetime as dt
    d = {"id": "DOC-R01", "name": "業務要件定義書"}
    folder = tmp_path / "雛形"
    allp, new = RS.ensure(folder, [d], _people(), None, "2026-12-20", _sides())
    assert [p.name for p in new] == [RS.file_name(d)]   # 社内の台帳は一覧に数えない
    inner = folder / "_DOC-P15_レビュー指摘表_社内_DOC-R01_業務要件定義書.xlsx"
    assert inner.exists()
    ws = load_workbook(inner)["指摘"]
    assert "客先に渡さない" in ws["A1"].value and (ws["F3"].value, ws["J3"].value) == ("レビュー者（社内）", "指摘対応者（社内）")
    _fill(inner, {"reviewed": "2027-04-08", "reviewers": [("開発側の PM", 1)], "handlers": [("佐藤", 0.5)]},
          [_r(1, by="開発側の PM", raised=dt.date(2027, 4, 9))])
    pr = RS.parse(inner)
    f = pr["fields"]
    assert f["reviewers"] == ["開発側の PM"] and f["handlers"] == ["佐藤"] and f["reviewed"].date() == dt.date(2027, 4, 8)
    assert f["raised"] == dt.date(2027, 4, 9)   # 上の欄の起票日が空きなら、指摘の行のいちばん早い日
    assert [(x["person"], x["role"], x["rtype"], x["work"], x["hours"]) for x in pr["log"]] == [
        ("開発側の PM", "開発側", "内部", "レビュー", 1), ("佐藤", "開発側", "内部", "指摘の対応", 0.5)]
    assert RS.drop_blank(folder, ["DOC-R01"]) == [allp[0]] and inner.exists()   # 書いた社内の台帳は残る


def test_塊の形の_steps_も狙った作業だけを書く():
    text = PLAN_YAML.replace("      end: 2027-04-30\n    - {phase", "      end: 2027-04-30\n      steps:   # 例\n        - 作成\n        - 客先レビュー\n    - {phase", 1)
    plan = yaml.safe_load(text)
    items, _log, _ = RS.wbs_changes(plan, [1], {"客先レビュー": {"actual_start": __import__("datetime").date(2027, 4, 12)}})
    new = yaml.safe_load(RS.write_wbs(text, items))
    assert new["wbs"]["items"][1]["steps"] == ["作成", {"step": "客先レビュー", "actual_start": __import__("datetime").date(2027, 4, 12)}]
    assert new["wbs"]["items"][2] == plan["wbs"]["items"][2]


def test_前の形の空の雛形だけを今の形で作り直し_人が書いた雛形は残す(tmp_path):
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
    # 2026-12-21 の形の空の雛形も作り直し、関係者に足した人は残す
    d3 = {"id": "DOC-D13", "name": "画面一覧"}
    p3 = tmp_path / RS.file_name(d3)
    _ledger_1221(p3, "DOC-D13", "画面一覧", [], people=[("共有の場で足した人", "")])
    _, new3 = RS.ensure(tmp_path, [d3], _people(), None, "2026-12-24")
    pr = RS.parse(p3)
    assert new3 == [p3] and pr["shape"] == RS.NEW_SHAPE and ("共有の場で足した人", "") in pr["people"]
    # 2026-12-24 の形も、何も書いていない雛形だけ作り直す（結論だけを書いた台帳も残す）
    d4, d5 = {"id": "DOC-D11", "name": "機能一覧"}, {"id": "DOC-D01", "name": "方式設計書"}
    p4, p5 = tmp_path / RS.file_name(d4), tmp_path / RS.file_name(d5)
    O.blank(p4, d4, people=[("共有の場で足した人", "発注元")])
    O.blank(p5, d5)
    inner4 = tmp_path / ("_" + RS.file_name(d4).replace("指摘表_", "指摘表_社内_"))   # 社内の空の雛形も一緒に作り直す
    O.blank(inner4, d4)
    O.verdict(p5, {1: {"verdict": "合格"}})
    kept = p5.read_bytes()
    _, new4 = RS.ensure(tmp_path, [d4, d5], _people(), None, "2026-12-26")
    pr = RS.parse(p4)
    assert new4 == [p4] and pr["shape"] == RS.NEW_SHAPE and pr["sides"]["共有の場で足した人"] == "発注元" and p5.read_bytes() == kept
    assert RS.parse(inner4)["shape"] == RS.NEW_SHAPE and RS.parse(inner4)["internal"]


def _ledger_1221(path, did, name, rows, people=(), head=()):
    """前の形（2026-12-21）の台帳を手で作る。見出しは 17 行目。"""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "指摘"
    ws["C2"] = f"{name}（{did}）"
    for ref, v in head:
        ws[ref] = v
    for j, h in enumerate(HEADS_1221, 1):
        ws.cell(row=17, column=j, value=h)
    for i, row in enumerate(rows, 18):
        for k, v in row.items():
            ws.cell(row=i, column=HEADS_1221.index(k) + 1, value=v)
    wp = wb.create_sheet("関係者")
    wp.append(["呼び名", "元の呼び名"])
    for x in people:
        wp.append(list(x))
    wb.save(path)


def test_2026_12_21_の形の台帳は前の形と知らせ_無い欄は分からないと数える(tmp_path):
    import datetime as dt
    import review_metrics as RM
    p = tmp_path / "DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx"
    _ledger_1221(p, "DOC-R01", "業務要件定義書", [{"No": 1, "指摘箇所": "3", "指摘内容": "a", "レビュー者": "情シス", "対応内容": "直した",
                                          "指摘対応者": "佐藤", "対応ステータス": "完了"}], head=[("A8", "起票日"), ("C8", dt.date(2027, 4, 13))])
    pr = RS.parse(p)
    assert pr["shape"] == RS.SHAPE_1221 and not pr["legacy"]
    r = pr["rows"][0]
    assert (r["handler"], r["status"], r["by"]) == ("佐藤", "完了", "情シス")
    verdict, conds = RM.completion(pr, {"items": []}, "DOC-R01")
    assert verdict == "分からない（前の形）" and [ok for _, ok, _ in conds] == [True, None, None, None, None]
    m = RM.metrics(pr, RM.criteria({})[0], dt.date(2027, 4, 30))
    assert m["efficiency"] is None and m["high"] is None and m["internal_ratio"] is None
    root = _case(tmp_path)
    _, finds, _ = RS.check_files(root, [p], today=dt.date(2027, 4, 30))
    assert "2026-12-21 の形" in next(f["msg"] for f in finds if f["code"] == "RV2")


def test_ヘッダの人はレビューの記録から出し_内部の指摘は起票日に入れない(tmp_path):
    import datetime as dt
    p = tmp_path / "a.xlsx"
    _ledger(p, {"id": "DOC-R01", "name": "業務要件定義書"},
            [_r(1, round=1, raised=dt.date(2027, 4, 8)), _r(2, round=2, raised=dt.date(2027, 4, 13))],
            fields={"raised": None},
            log=[{"round": 1, "rtype": "内部", "person": "開発側の PM", "work": "レビュー", "hours": 1, "date": "2027-04-08"},
                 {"round": 2, "rtype": "客先", "person": "情シス", "work": "レビュー", "hours": 1.5, "date": "2027-04-12"},
                 {"round": 2, "rtype": "客先", "person": "情シス", "work": "レビュー", "hours": 0.5, "date": "2027-04-14"},
                 {"round": 2, "rtype": "客先", "person": "要件定義チーム", "work": "指摘の対応", "hours": 4}])
    pr = RS.parse(p)
    f = pr["fields"]
    assert f["reviewers"] == ["情シス"] and f["handlers"] == ["要件定義チーム"] and "review_h" not in f
    assert f["reviewed"] == dt.date(2027, 4, 12) and f["raised"] == dt.date(2027, 4, 13)
    assert [x["role"] for x in pr["log"]] == ["開発側", "発注元", "発注元", "開発側"]
    assert RS.wbs_hours(pr["log"])[RS.WBS_REVIEW] == [{"round": 2, "who": "情シス", "hours": 2}]   # 同じ回・人は足す
    assert RS.wbs_hours(pr["log"])[RS.WBS_INNER] == [{"round": 1, "who": "開発側の PM", "hours": 1}]


def test_工数は道具が入れた値だけを置き換え_人が書いた時間は残す():
    row = lambda n, who, h: {"round": n, "who": who, "hours": h}   # noqa: E731
    plan = yaml.safe_load(PLAN_YAML)
    plan["wbs"]["items"][1]["steps"] = ["作成", {"step": "客先レビュー", "actual_hours": [row(1, "情シス", 9), row(1, "物流部", 1)]}]
    prop = {"客先レビュー": {"actual_hours": [row(1, "情シス", 2), row(2, "情シス", 1), row(2, "物流部", 4), row(2, "営業部", 5)]}}
    items, log, put = RS.wbs_changes(plan, [1], prop, {"客先レビュー": {"物流部": [row(1, "物流部", 1)]}})
    assert items[1]["steps"][1]["actual_hours"] == [row(1, "情シス", 9), row(2, "物流部", 4), row(2, "営業部", 5)]
    assert sorted(x["act"] for x in log) == ["書く", "残す（人の値）"]
    assert put == {("客先レビュー", "物流部"): [row(2, "物流部", 4)], ("客先レビュー", "営業部"): [row(2, "営業部", 5)]}   # 道具が入れた値の控え
    items2, log2, _ = RS.wbs_changes({"wbs": {"items": [items[1]]}}, [0], prop, {"客先レビュー": {w: v for (_, w), v in put.items()}})
    assert items2 == {} and [x["act"] for x in log2] == ["残す（人の値）"]   # 2 回目は何も書かない


def test_要望と確認の依頼は起票の番号が無いと知らせ_原因と反映した版の空きも知らせる(tmp_path):
    import datetime as dt
    root = _case(tmp_path)
    inc = root / RS.INCOMING
    inc.mkdir(parents=True)
    (root / "docs/01-requirements/shared").mkdir(parents=True, exist_ok=True)
    (root / "docs/01-requirements/shared/inquiries.yaml").write_text(yaml.safe_dump(
        {"meta": {"renders_to": []}, "items": [{"id": "INQ-001", "title": "a"}]}, allow_unicode=True), encoding="utf-8")
    p = inc / "DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx"
    ans = dt.date(2027, 4, 14)
    _ledger(p, {"id": "DOC-R01", "name": "業務要件定義書"}, [
        _r(1, category="要望", status="対応中", policy="変更管理へ", answer="検討します"),            # RV11 番号が無い
        _r(2, category="確認の依頼", status="対応中", policy="問合せへ", answer="INQ-009 で確認"),     # RV12 一覧に無い番号
        _r(3, category="確認の依頼", status="対応中", policy="問合せへ", answer="INQ-001 で確認"),
        _r(4, status="回答済", policy="修正する", answer="直す", answered=ans),                     # RV13 原因と反映した版が無い
        _r(5, status="対応中", answer="a", policy=None),                                           # RV13 対応方針が無い
        _r(6, severity="高", status="完了", policy="修正する", cause="考慮の漏れ", fixed_ver="0.4 版", answer="直した",
           closed=dt.date(2027, 4, 16)),                                                          # RV14 再レビューの前に完了
        _r(7, category="要望", status="未着手"),                                                  # まだ見ていない指摘は知らせない
    ])
    _, finds, _ = RS.check_files(root, [p], today=dt.date(2027, 4, 20))
    got = {(f["code"], f["row"] - O.FIRST + 1, f["col"]) for f in finds if f["code"] in ("RV11", "RV12", "RV13", "RV14")}
    assert got == {("RV11", 1, "対応内容"), ("RV12", 2, "対応内容"), ("RV13", 4, "原因"), ("RV13", 4, "反映した版"),
                   ("RV13", 5, "対応方針"), ("RV14", 6, "状態")}


def test_完了の条件は残り_高の再レビュー_起票_横展開_客先の結論の_5_つ(tmp_path):
    import datetime as dt
    import review_metrics as RM
    p = tmp_path / "a.xlsx"
    rows = [_r(1, severity="高", status="完了", policy="修正する", cause="考慮の漏れ", spread="有", spread_to="DOC-R02", answer="直した"),
            _r(2, category="要望", status="対応しない", answer="CR-001 に起票", policy="変更管理へ")]
    _ledger(p, {"id": "DOC-R01", "name": "業務要件定義書"}, rows)
    pr = RS.parse(p)
    v, c = RM.completion(pr, {"items": []}, "DOC-R01")
    assert v == "満たさない" and [ok for _, ok, _ in c] == [True, False, True, False, False]
    O.log(p, [*LOG, {"round": 2, "rtype": "客先", "person": "情シス", "work": "レビュー", "date": "2027-04-18"}])
    done = {"items": [{"doc": "DOC-R01", "round": 1, "no": 1, "spread_done": "済"}]}
    v, c = RM.completion(RS.parse(p), done, "DOC-R01")
    assert v == "満たさない" and c[-1][1:] == (False, "2 回目の結論が未記入")
    O.verdict(p, {2: {"verdict": "再レビュー", "condition": "直しを見直す"}})
    assert RM.completion(RS.parse(p), done, "DOC-R01")[1][-1][1] is False
    O.verdict(p, {2: {"verdict": "条件つき合格", "condition": "誤字を直す"}})
    v, c = RM.completion(RS.parse(p), done, "DOC-R01")
    assert v == "満たす" and all(ok for _, ok, _ in c)
    RS.build(tmp_path / "b.xlsx", {"id": "DOC-R01", "name": "業務要件定義書"}, [], None, "2026-12-24")
    assert RM.completion(RS.parse(tmp_path / "b.xlsx"), {"items": []}, "DOC-R01")[0] == "レビュー前"


def test_品質の指標は基準値と比べ_打つ手を出し_決めていない基準は仮(tmp_path):
    import datetime as dt
    import review_metrics as RM
    p = tmp_path / "a.xlsx"
    rows = [_r(i, round=2, status="回答済", policy="修正する", cause="考慮の漏れ", severity="高" if i == 1 else "中",
               raised=dt.date(2027, 4, 13), answered=dt.date(2027, 4, 14 if i < 5 else 25), answer="直す") for i in range(1, 7)]
    rows.append(_r(7, round=1, status="完了", policy="修正する", cause="認識の相違", answer="直した"))
    _ledger(p, {"id": "DOC-R01", "name": "業務要件定義書"}, rows, log=[
        {"round": 1, "rtype": "内部", "person": "開発側の PM", "work": "レビュー", "hours": 0.2, "size": 5, "unit": "枚", "date": "2027-04-08"},
        {"round": 2, "rtype": "客先", "person": "情シス", "work": "レビュー", "hours": 0.2, "size": 3, "unit": "枚", "date": "2027-04-12"}])
    pr = RS.parse(p)
    crit, prov = RM.criteria({})
    assert set(prov) == set(RM.DEFAULTS)
    m = RM.metrics(pr, crit, dt.date(2027, 4, 30))
    assert m["efficiency"] == 7 / 0.4 and m["review_h"] == 0.4   # 1 時間あたりの指摘の数 = 指摘の件数 ÷ レビューの工数
    openp = tmp_path / "open.xlsx"   # 取込の --today は文字列で来る。未回答の行の日数もそのまま数える
    _ledger(openp, {"id": "DOC-R01", "name": "業務要件定義書"}, [_r(1, status="対応中", raised=dt.date(2027, 4, 13))])
    assert RM.metrics(RS.parse(openp), crit, "2027-04-30")["late"] == [("1", 17)]
    assert m["fixed"] == 7 and m["high"] == 1 and m["internal_ratio"] == 1 / 7
    assert m["bias"] == [("考慮の漏れ", 6 / 7)] and [x[0] for x in m["late"]] == ["5", "6"]
    assert m["actions"] == ["再レビュー（重要度「高」あり）", "内部レビューの見直し", "再発防止（原因: 考慮の漏れ）", "回答の遅れの解消"]
    blank, pb = RM.criteria({"management": {"quality": {"review_criteria": {"cause_share_max": 0, "answer_days": 0}}}})
    assert blank == crit and pb == prov   # 空の見本の 0 は書いていないのと同じ
    # 前の版の計画書に残っている、規模で割る基準値は読まない
    crit2, prov2 = RM.criteria({"management": {"quality": {"review_criteria": {"finding_density_max": {"枚": 3}, "answer_days": 20}}}})
    assert crit2 == {**crit, "answer_days": 20} and "answer_days" not in prov2 and "cause_share_max" in prov2
    assert RM.metrics(pr, crit2, dt.date(2027, 4, 30))["late"] == []


def test_規模と_規模で割った値を_台帳にも集計にも取込の案にも出さない(tmp_path):
    """規模の欄を無くしたので、道具が成果物から数えた規模も、それで割った値も出さない。代わりに 1 時間あたりの指摘の数を見る。"""
    import datetime as dt
    import review_metrics as RM
    import review_summary as SM
    root, inc = _inbox(tmp_path)
    inner = "_DOC-P15_レビュー指摘表_社内_DOC-R01_業務要件定義書.xlsx"
    _new(inc / R01_FILE, R01, [_r(1), _r(2)])
    _new(inc / inner, R01, [_r(1, by="開発側の PM")], {**HEAD_OK, "reviewers": [("開発側の PM", 1)]})
    plan = RS.plan_import(root, [inc / R01_FILE, inc / inner], today=dt.date(2027, 4, 20))
    assert plan["blocked"] == []
    RS.apply_import(root, plan, today="2027-04-20", render_after=False)
    out = root / "deliverables" / RS.DP.REVIEW_SUMMARY_DIR
    books = [*out.glob("*.xlsx"), *RS.DP.review_ledgers(root / "deliverables"), *RS.DP.review_ledgers(root / "deliverables", internal=True)]
    assert len(books) == 4
    words = re.compile("規模|密度|スライドあたり|見出しあたり")
    for f in books:
        text = [str(c) for ws in load_workbook(f) for r in ws.iter_rows(values_only=True) for c in r if c is not None]
        assert not [x for x in text if words.search(x)], f.name
    assert not words.search(RS.plan_md(plan)) and "1 時間あたりの指摘の数" in RS.plan_md(plan)
    q = load_workbook(out / RS.SUMMARY_FILE)["品質の指標"]
    got = dict(zip([str(c.value or "").replace("\n", "") for c in q[4]], [c.value for c in q[5]], strict=True))
    assert got["1 時間あたりの指摘の数"] == 2 / 2
    assert "sizes" not in RM.load_analysis(root)
    schemas = (ROOT / ".claude/skills/req-docs/references/schemas.md").read_text(encoding="utf-8")
    assert "finding_density_max" not in schemas and "review_density_min" not in schemas and "指摘の密度" not in schemas
    assert "review_unit" not in RS.FIXED_LISTS


OLD_UNITS = re.compile(r"""(?<![ぁ-んァ-ヶー一-龥\d ])["']?(枚|行|節)["']?(\s*:\s*[\d.]+)?\s*[・、,/／と]\s*["']?(枚|行|節)["']?(?![ぁ-んァ-ヶー一-龥])""")


def test_数え方に枚と行と節を並べない():
    """「枚・行・節」は、何を数えたのかが読む人に伝わらない。スライド・件・見出しと書く。"""
    for bad in ("規模の単位（枚・行・節）", "{枚: 1.0, 行: 0.1, 節: 1.0}", '["枚", "行", "節"]', "（行/節）"):
        assert OLD_UNITS.search(bad), bad
    for ok in ("1 行 = 1 指摘", "表の行・列", "図の枚数", "3 枚、2 行の見出し", '{"枚": "スライド", "行": "件", "節": "見出し"}'):
        assert not OLD_UNITS.search(ok), ok
    places = [ROOT / d for d in ("tools", ".claude", "templates")]
    if (ROOT.parent / "bin/release.py").exists():   # 汎用版のリポジトリでは、配る原本の雛形と手引きも見る（版の履歴と調べた記録は、当時の言葉のまま残す）
        places += [ROOT / "docs", ROOT.parent / "docs"]
    # 案件の docs は案件の言葉なので、同期で配る目録だけを見る
    hits = [f"{f.relative_to(ROOT.parent)}:{n}" for f in {ROOT / "docs/documents.yaml", *(f for d in places for f in d.rglob("*"))}
            if f.suffix in (".py", ".md", ".yaml", ".json", ".txt") and f.is_file() and not {"notes", "changes"} & set(f.parts) and f.name not in ("changelog.md", "search-index.json")
            for n, x in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1) if OLD_UNITS.search(x)]
    assert hits == []


def test_社内の記録は直す指摘の枠を足し_書いた値は変えない(tmp_path):
    import render
    import review_metrics as RM
    assert render.REVIEW_ANALYSIS == RM.ANALYSIS
    root = tmp_path
    info = {"did": "DOC-R01", "rows": [{"what": "a", "round": 1, "no": 1, "policy": "修正する"},
                                      {"what": "b", "round": 1, "no": 2, "policy": "回答のみ"},
                                      {"what": "c", "round": 1, "no": 3, "spread": "有", "policy": "回答のみ"}]}
    f = root / RM.ANALYSIS
    text, n = RM.analysis_text(root, [info])   # 書くのは取込（review_sheet.apply_import）
    assert n == 2
    f.parent.mkdir(parents=True)
    f.write_text(text, encoding="utf-8")
    data = yaml.safe_load(f.read_text(encoding="utf-8"))
    assert set(data) == {"items"} and [x["no"] for x in data["items"]] == [1, 3]
    f.write_text(f.read_text(encoding="utf-8").replace("injected_phase: null", "injected_phase: 前工程", 1), encoding="utf-8")
    assert RM.analysis_text(root, [info]) == (None, 0)   # 足す物が無ければ書かない
    assert yaml.safe_load(f.read_text(encoding="utf-8"))["items"][0]["injected_phase"] == "前工程" and "# レビューの指摘の社内の記録" in f.read_text(encoding="utf-8")
    gaps = RM.gaps(RM.load_analysis(root), [info])
    assert gaps[0]["no"] == "1" and "作り込み工程" not in gaps[0]["missing"] and "仕組みで止められたか" in gaps[0]["missing"]
    assert "横展開の直し" in gaps[1]["missing"] and "横展開の直し" not in gaps[0]["missing"]


def test_作業が空きの工数は対応に数えず_取込を止める(tmp_path):
    import datetime as dt
    import review_summary as SM
    root = _case(tmp_path)
    inc = root / RS.INCOMING
    inc.mkdir(parents=True)
    f = inc / "DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx"
    _ledger(f, {"id": "DOC-R01", "name": "業務要件定義書"}, [_r(1)], log=[
        {"round": 1, "rtype": "客先", "person": "情シス", "work": "レビュー", "hours": 2},
        {"round": 1, "rtype": "客先", "person": "情シス", "work": None, "hours": 0.75},   # 作業が空き
        {"round": 1, "rtype": "客先", "person": "要件定義チーム", "work": "指摘の対応", "hours": 3}])
    data = SM.collect(inc, [{"id": "DOC-R01", "name": "業務要件定義書"}], root)
    for key, want in (("review_h", 2), ("fix_h", 3)):   # 回ごとの表と人ごとの表が合う
        assert sum(v[key] for v in data["hours"].values()) == sum(x[key] for x in data["rounds"]) == want
    p = RS.plan_import(root, [f], today=dt.date(2027, 4, 20))
    assert p["blocked"] == [f.name] and ("error", "RV3", "作業") in {(x["level"], x["code"], x["col"]) for x in p["findings"]}


def test_所属の分からない人の工数は_取込を止めて行を示す(tmp_path):
    """所属ごとの表は発注元と開発側の行だけ。所属の無い工数があると、行の和と計が合わない。"""
    import datetime as dt
    root = _case(tmp_path)
    inc = root / RS.INCOMING
    inc.mkdir(parents=True)
    f = inc / "DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx"
    _ledger(f, {"id": "DOC-R01", "name": "業務要件定義書"}, [_r(1)], log=[
        {"round": 1, "rtype": "客先", "person": "情シス", "work": "レビュー", "hours": 2},
        {"round": 1, "rtype": "客先", "person": "外の人", "work": "確認", "hours": 0.5},        # 関係者に無い
        {"round": 1, "rtype": "客先", "person": "もう一人", "work": "確認"}])                   # 工数が無ければ止めない
    p = RS.plan_import(root, [f], today=dt.date(2027, 4, 20))
    errors = [x for x in p["findings"] if x["level"] == "error"]
    assert p["blocked"] == [f.name]
    assert [(x["code"], x["col"], x["row"]) for x in errors] == [("RV3", "所属", O.LOG_FIRST + 1)] and "外の人" in errors[0]["msg"]


def test_回ごとと人ごとの合計が合わなければ_RV3_のエラー(tmp_path):
    rounds = {("DOC-R01", 1): {"review_h": 4.0, "fix_h": 0.0, "check_h": 0.0}}
    off = {"情シス": {"review_h": 4.75, "fix_h": 0.0, "check_h": 0.0}}
    assert RS.hour_mismatches(rounds, off) == ["レビューの工数の合計が合わない（回ごと 4 時間・人ごと 4.75 時間）"]
    assert RS.hour_mismatches(rounds, {"情シス": {"review_h": 4.0, "fix_h": 0.0, "check_h": 0.0}}) == []
    import datetime as dt
    root = _case(tmp_path)
    inc = root / RS.INCOMING
    inc.mkdir(parents=True)
    f = inc / "DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx"
    _ledger(f, {"id": "DOC-R01", "name": "業務要件定義書"}, [_r(1)],
            log=[{"round": None, "rtype": "客先", "person": "情シス", "work": "レビュー", "hours": 1}])   # 回が空き
    _, finds, _ = RS.check_files(root, [f], today=dt.date(2027, 4, 20))
    assert [x for x in finds if x["level"] == "error" and x["code"] == "RV3" and "合計が合わない" in x["msg"]]


def test_条件つき合格の対応期限を過ぎたら完了にせず_取込の報告に出す(tmp_path):
    import datetime as dt
    import review_metrics as RM
    root = _case(tmp_path)
    inc = root / RS.INCOMING
    inc.mkdir(parents=True)
    f = inc / "DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx"
    _ledger(f, {"id": "DOC-R01", "name": "業務要件定義書"},
            [_r(1, answer="直した", status="完了"), _r(2, status="対応中", answer="直す", due=dt.date(2027, 4, 15))])
    O.verdict(f, {1: {"verdict": "条件つき合格", "condition": "指摘 2 を 4/15 までに直す", "judge": "情シス"}})
    name = "客先の最後の回の結論が合格"
    before = {n: (ok, why) for n, ok, why in RM.completion(RS.parse(f), {"items": []}, "DOC-R01", dt.date(2027, 4, 15))[1]}
    assert before[name][0] is True   # 期限の日まで
    after = {n: (ok, why) for n, ok, why in RM.completion(RS.parse(f), {"items": []}, "DOC-R01", dt.date(2027, 4, 16))[1]}
    assert after[name][0] is False and "対応期限を過ぎた指摘 1 件" in after[name][1]
    p = RS.plan_import(root, [f], today=dt.date(2027, 4, 20))
    assert p["blocked"] == []   # 台帳の記録は取り込む。完了にしない
    assert "条件つき合格の対応期限を過ぎた成果物" in RS.pr_md(p) and "業務要件定義書（No 2）" in RS.pr_md(p)
    assert "対応期限を過ぎた指摘 1 件" in RS.plan_md(p)


def test_取込が途中で落ちても_台帳と原本は前のまま残る(tmp_path, monkeypatch):
    import datetime as dt
    import review_summary as SM
    root = _case(tmp_path)
    inc = root / RS.INCOMING
    inc.mkdir(parents=True)
    d = {"id": "DOC-R01", "name": "業務要件定義書"}
    recv = root / "deliverables" / RS.DP.review_dir(d)
    recv.mkdir(parents=True)
    old = recv / RS.file_name(d)
    _ledger(old, d, [_r(1)])
    before = old.read_bytes()
    f = inc / old.name
    _ledger(f, d, [_r(1), _r(2)])
    plan = (root / "docs/01-requirements/04-plan/plan.yaml").read_text(encoding="utf-8")
    p = RS.plan_import(root, [f], today=dt.date(2027, 4, 20))

    def boom(*a, **kw):
        raise RuntimeError("集計の途中で落ちた")
    monkeypatch.setattr(SM, "build", boom)
    try:
        RS.apply_import(root, p, today="2027-04-20", render_after=False)
    except RuntimeError:
        pass
    assert old.read_bytes() == before and [x.name for x in recv.iterdir()] == [old.name]
    assert not (root / "docs/00-project/review-analysis.yaml").exists()
    assert (root / "docs/01-requirements/04-plan/plan.yaml").read_text(encoding="utf-8") == plan
    assert f.exists()


# ---------------------------------------------------------------- 指摘の 1 枚がレビューの記録を兼ねる形（2026-12-26）
R01 = {"id": "DOC-R01", "name": "業務要件定義書"}
R01_FILE = "DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx"


def _inbox(tmp_path):
    root = _case(tmp_path)
    inc = root / RS.INCOMING
    inc.mkdir(parents=True)
    return root, inc


def test_上の欄から人ごとの工数と結論を読み_人を足しても計まで読む(tmp_path):
    p = tmp_path / R01_FILE
    _new(p, R01, [_r(1), _r(2, round=2)], {**HEAD_OK, "verdict": "条件つき合格", "completed": "2027-04-20",
                                         "reviewers": [("情シス", 2), ("物流部", 1.5)]})
    pr = RS.parse(p)
    assert pr["shape"] == RS.NEW_SHAPE and pr["error"] == "" and pr["missing"] == pr["extra"] == [] and not pr["legacy"]
    f = pr["fields"]
    assert (f["version"], f["verdict"], f["reviewers"], f["handlers"]) == ("0.3 版", "条件つき合格", ["情シス", "物流部"], ["要件定義チーム"])
    assert "業務要件定義書（DOC-R01）" in pr["target"]
    # 下流（WBS・集計）は前の形と同じ行の形で受け取る。回は指摘の最後の回
    assert [(x["round"], x["rtype"], x["person"], x["role"], x["work"], x["hours"]) for x in pr["log"]] == [
        (2, "客先", "情シス", "発注元", "レビュー", 2), (2, "客先", "物流部", "発注元", "レビュー", 1.5), (2, "客先", "要件定義チーム", "開発側", "指摘の対応", 3)]
    assert {n: v["verdict"] for n, v in pr["verdicts"].items()} == {2: "条件つき合格"}
    # 6 人目は行を挿入して足す（表は下へずれる）
    wb = load_workbook(p)
    ws = wb["指摘"]
    ws.insert_rows(8)
    ws["E8"], ws["F8"] = 0.5, "開発側の PM"
    wb.save(p)
    assert [x["person"] for x in RS.parse(p)["log"] if x["work"] == "レビュー"] == ["情シス", "物流部", "開発側の PM"]


def test_書く側の帯と人の列は_左に余白を取る(tmp_path):
    p = tmp_path / R01_FILE
    _new(p, R01, [_r(1)])
    ws = load_workbook(p)["指摘"]
    band = [c for c in ws[RS.HEAD - 1] if c.value]
    assert len(band) == 3 and [c.alignment.indent for c in band] == [1, 1, 1]
    assert ws["F4"].alignment.indent == ws["J4"].alignment.indent == 1


def test_指摘が_0_件のレビューも_上の欄だけで記録になり_完了まで判定できる(tmp_path):
    import datetime as dt
    import review_metrics as RM
    root, inc = _inbox(tmp_path)
    p = inc / R01_FILE
    _new(p, R01, [], {"version": "1.0", "raised": "2027-04-12", "reviewed": "2027-04-12", "completed": "2027-04-13", "verdict": "合格",
                      "reviewers": [("情シス", 1.5)]})
    v, conds = RM.completion(RS.parse(p), {"items": []}, "DOC-R01")
    assert v == "満たす", conds
    plan = RS.plan_import(root, [p], today=dt.date(2027, 4, 20))
    assert plan["blocked"] == [] and plan["findings"] == []
    wrote = {(x["step"], x["field"]): x["new"] for x in plan["wbs_log"] if x["act"] == "書く"}
    assert wrote == {("客先レビュー", "actual_start"): "2027-04-12", ("客先レビュー", "actual_end"): "2027-04-13",
                     ("客先レビュー", "actual_hours"): "1 回目 情シス 1.5 時間"}
    RS.apply_import(root, plan, today="2027-04-20", render_after=False)
    assert RS.DP.review_ledgers(root / "deliverables")


def test_新しい形の確認は_上の欄の欠けと食い違いを行と欄で知らせる(tmp_path):
    import datetime as dt
    root, inc = _inbox(tmp_path)
    p = inc / R01_FILE

    def finds(fields, rows):
        _new(p, R01, rows, fields)
        return {(x["level"], x["code"], x["row"], x["col"]) for x in RS.check_files(root, [p], today=dt.date(2027, 4, 20))[1]}
    ok = _r(1, answer="直した", status="完了", closed=dt.date(2027, 4, 16), raised=dt.date(2027, 4, 13), answered=dt.date(2027, 4, 14))
    good = {**HEAD_OK, "completed": "2027-04-20", "verdict": "合格"}
    assert finds(good, [ok]) == set()
    # 名前の無い工数・時間でない工数は足し方が決まらないので取込を止める。工数の無い名前は知らせるだけ
    got = finds({**good, "reviewers": [(None, 2), ("情シス", "二時間")], "handlers": [("要件定義チーム", None), ("外の人", 1)]}, [ok])
    assert got == {("error", "RV3", 4, "レビュー者（発注元）"), ("error", "RV10", 5, "工数（時間）"), ("warn", "RV3", 4, "工数（時間）"),
                   ("warn", "RV7", 5, "指摘対応者（開発側）")}
    # 上の欄の空き・一覧に無い結論・完了日があるのに結論が無い
    assert finds({"reviewers": [("情シス", 1)]}, [_r(1, answer="a", status="対応中")]) >= {
        ("warn", "RV3", 4, "対象の版"), ("warn", "RV3", 6, "レビュー日")}
    assert ("warn", "RV10", 8, "結論") in finds({**good, "verdict": "だいたい合格"}, [ok])
    assert ("warn", "RV4", 7, "完了日") in finds({**good, "verdict": None}, [ok])
    # 条件つき合格の条件は、残した指摘の対応期限で示す
    assert ("warn", "RV3", 8, "結論") in finds({**HEAD_OK, "verdict": "条件つき合格"}, [_r(1, answer="a", status="対応中")])
    assert not [x for x in finds({**HEAD_OK, "verdict": "条件つき合格"}, [_r(1, answer="a", status="対応中", due=dt.date(2027, 4, 25))]) if x[3] == "結論"]
    # 工数の欄の見出しを消した台帳は、工数を黙って落とさず止める
    _new(p, R01, [ok], good)
    wb = load_workbook(p)
    wb["指摘"]["E3"] = "時間"
    wb.save(p)
    assert [x["code"] for x in RS.check_files(root, [p], today=dt.date(2027, 4, 20))[1] if x["level"] == "error"] == ["RV2"]


def test_新しい形でも_社内のレビューを客先の台帳に書くと_RV16_で止める(tmp_path):
    import datetime as dt
    root, inc = _inbox(tmp_path)
    p, q = inc / R01_FILE, inc / ("_DOC-P15_レビュー指摘表_社内_DOC-R01_業務要件定義書.xlsx")
    _new(p, R01, [_r(1, by="開発側の PM")], {**HEAD_OK, "reviewers": [("開発側の PM", 1)]})
    _new(q, R01, [_r(1, by="情シス")], {**HEAD_OK, "reviewers": [("情シス", 1)]})
    _, finds, _ = RS.check_files(root, [p, q], today=dt.date(2027, 4, 20))
    got = {(x["file"], x["row"]) for x in finds if x["code"] == "RV16" and x["level"] == "error"}
    assert got == {(p.name, 4), (p.name, RS.FIRST), (q.name, 4), (q.name, RS.FIRST)}
    _new(p, R01, [_r(1)])
    _new(q, R01, [_r(1, by="開発側の PM")], {**HEAD_OK, "reviewers": [("開発側の PM", 1)]})
    assert not [x for x in RS.check_files(root, [p, q], today=dt.date(2027, 4, 20))[1] if x["code"] == "RV16"]


def test_重要度の高い指摘は_直した後の確認日で確認済みと見る(tmp_path):
    import datetime as dt
    import review_metrics as RM
    p = tmp_path / R01_FILE
    base = {"severity": "高", "status": "完了", "policy": "修正する", "cause": "レビュー不足", "answer": "直した", "answered": dt.date(2027, 4, 14)}

    def high(**kw):
        _new(p, R01, [_r(1, **{**base, **kw})])
        return RM.completion(RS.parse(p), {"items": []}, "DOC-R01")[1][1][:2]
    assert high() == ("重要度「高」は再レビューで確認済み", False)
    assert high(closed=dt.date(2027, 4, 13))[1] is False   # 直す前の日付
    assert high(closed=dt.date(2027, 4, 16))[1] is True


def test_2_回目のレビューの後に取り込んでも_WBS_の工数を二重に足さない(tmp_path):
    """人ごとの工数は回を通した合計なので、前に入れた時間を今の合計で置き換える。"""
    import datetime as dt
    root, inc = _inbox(tmp_path)
    plan = root / "docs/01-requirements/04-plan/plan.yaml"

    def run(rows, fields):
        p = inc / R01_FILE
        _new(p, R01, rows, fields)
        x = RS.plan_import(root, [p], today=dt.date(2027, 4, 30))
        assert x["blocked"] == [], x["findings"]
        RS.apply_import(root, x, today="2027-04-30", render_after=False)
        steps = yaml.safe_load(plan.read_text(encoding="utf-8"))["wbs"]["items"][1]["steps"]
        return {s["step"]: s.get("actual_hours") for s in steps if isinstance(s, dict)}
    one = {"客先レビュー": [{"round": 1, "who": "情シス", "hours": 2}], "客先指摘の修正": [{"round": 1, "who": "要件定義チーム", "hours": 3}]}
    first = [_r(1, answer="直した", status="回答済")]
    assert run(first, HEAD_OK) == one
    assert run(first, HEAD_OK) == one   # 同じ台帳をもう一度
    second = [*first, _r(2, round=2, answer="直す", status="対応中")]
    want = {"客先レビュー": [{"round": 2, "who": "情シス", "hours": 2.5}], "客先指摘の修正": one["客先指摘の修正"]}   # 台帳の今の合計で置き換える
    assert run(second, {**HEAD_OK, "reviewers": [("情シス", 2.5)]}) == want
    assert run(second, {**HEAD_OK, "reviewers": [("情シス", 1)]})["客先レビュー"] == [{"round": 2, "who": "情シス", "hours": 1}]


def test_台帳を回している途中の案件でも_本物の_12_24_の形の台帳を同じ値で読む():
    """当時の道具が作った台帳（tests/tools/fixtures/review-ledger-1224.xlsx）。手で組んだ台帳だけでは、当時の書き方の違いを見落とす。"""
    import datetime as dt
    import review_metrics as RM
    pr = RS.parse(ROOT / "tests/tools/fixtures/review-ledger-1224.xlsx")
    assert pr["shape"] == RS.SHAPE_1224 and pr["error"] == "" and pr["missing"] == pr["extra"] == [] and len(pr["rows"]) == 2
    assert pr["rows"][0]["handler"] == "要件定義チーム" and pr["rows"][0]["closed"].date() == dt.date(2027, 4, 20)
    assert [(x["round"], x["person"], x["role"], x["work"], x.get("hours")) for x in pr["log"]] == [
        (1, "情シス", "発注元", "レビュー", 2), (1, "要件定義チーム", "開発側", "指摘の対応", 3), (2, "情シス", "発注元", "確認", 0.5)]
    assert {n: v["verdict"] for n, v in pr["verdicts"].items()} == {1: "再レビュー", 2: "条件つき合格"}
    f = pr["fields"]
    assert (f["reviewers"], f["handlers"], f["reviewed"], f["raised"]) == (["情シス"], ["要件定義チーム"], dt.date(2027, 4, 12), dt.date(2027, 4, 12))
    assert RM.completion(pr, {"items": []}, "DOC-R01", "2027-04-14")[0] == "満たさない"
    assert RS.wbs_hours(pr["log"]) == {"客先レビュー": [{"round": 1, "who": "情シス", "hours": 2}, {"round": 2, "who": "情シス", "hours": 0.5}],
                                      "客先指摘の修正": [{"round": 1, "who": "要件定義チーム", "hours": 3}]}


def _import(root, path, blocked=()):
    """取り込んで、(取込の案, WBS の {作業: 工数の行})。"""
    import datetime as dt
    x = RS.plan_import(root, [path], today=dt.date(2027, 5, 31))
    assert x["blocked"] == list(blocked), x["findings"]
    if not blocked:
        RS.apply_import(root, x, today="2027-05-31", render_after=False)
    steps = yaml.safe_load((root / "docs/01-requirements/04-plan/plan.yaml").read_text(encoding="utf-8"))["wbs"]["items"][1].get("steps") or []
    return x, {s["step"]: s.get("actual_hours") or [] for s in steps if isinstance(s, dict)}


def _summary(root):
    import review_summary as SM
    return SM.collect(root / "deliverables", [R01], root, "2027-05-31")


def _closed(no, **kw):
    import datetime as dt
    return _r(no, **{**dict(answer="直した", policy="修正する", cause="考慮の漏れ", fixed_ver="0.4 版", status="完了", raised=dt.date(2027, 4, 13),
                            answered=dt.date(2027, 4, 15), closed=dt.date(2027, 4, 20)), **kw})


@pytest.mark.parametrize("found", [True, False], ids=["指摘あり", "指摘なし"])
@pytest.mark.parametrize("way", ["前の形", "新しい形", "途中で移した"])
def test_人の書いた値は_取り込みの前後で_1_つも消えない(tmp_path, way, found):
    """人が書いた指摘・工数・関係者を、集計と WBS と作り直した雛形の全部で数え直す。1 回目 → 指摘の増えない 2 回目 → 指摘の増えた 3 回目 →
    同じ台帳をもう一度、の順に取り込む。「途中で移した」は、前の形で 1 回目を終え、2 回目から新しい雛形に書いた台帳。"""
    people = {"情シス": "発注元", "開発側の PM": "開発側", "要件定義チーム": "開発側"}
    tpl = tmp_path / "雛形"   # 人が関係者に足した人は、客先と社内のどちらの空の雛形を作り直しても残る
    tpl.mkdir()
    for name in (RS.file_name(R01), RS.DP.review_inner_name(R01)):
        if way == "新しい形":
            RS.build(tpl / name, R01, [*((n, "") for n in people), ("田中", "")], None, "2026-12-26", {**people, "田中": "開発側"}, internal=name.startswith("_"))
        else:
            O.blank(tpl / name, R01, [*people.items(), ("田中", "開発側")])
    RS.ensure(tpl, [R01], [(n, "") for n in people], None, "2026-12-27", people)
    for f in sorted(tpl.glob("*.xlsx")):
        pr = RS.parse(f)
        assert pr["shape"] == RS.NEW_SHAPE and ("田中", "") in pr["people"] and pr["sides"]["田中"] == "開発側", f.name

    root, inc = _inbox(tmp_path)
    p = inc / R01_FILE
    log = lambda n, review, fix: [   # noqa: E731
        {"round": n, "rtype": "客先", "person": "情シス", "work": "レビュー", "hours": review, "date": "2027-04-12"},
        {"round": n, "rtype": "客先", "person": "要件定義チーム", "work": "指摘の対応", "hours": fix}]
    top = lambda review, fix, **kw: {**HEAD_OK, "reviewers": [("情シス", review)], "handlers": [("要件定義チーム", fix)], **kw}   # noqa: E731
    one = [_closed(1)] if found else []
    two = [_closed(2, round=2 if way == "途中で移した" else 3)]
    done = {"version": "0.4 版", "reviewed": "2027-04-20", "completed": "2027-04-21", "verdict": "合格"}
    old1 = lambda: _ledger(p, R01, one, log=log(1, 2, 3))   # noqa: E731
    write = {
        "前の形": [old1, lambda: _ledger(p, R01, one, log=[*log(1, 2, 3), *log(2, 0.5, 1)]),
                *[lambda: _ledger(p, R01, one + two, log=[*log(1, 2, 3), *log(2, 0.5, 1), *log(3, 2, 0.25)])] * 2],
        "新しい形": [lambda: _new(p, R01, one, top(2, 3)), lambda: _new(p, R01, one, top(2.5, 4, **done)),
                 *[lambda: _new(p, R01, one + two, top(4.5, 4.25, **done))] * 2],
        "途中で移した": [old1, lambda: _new(p, R01, [], top(0.5, 1, **done)), *[lambda: _new(p, R01, two, top(2.5, 1.25, **done))] * 2],
    }[way]
    for n, (put, review, fix, finds) in enumerate(zip(write, (2, 2.5, 4.5, 4.5), (3, 4, 4.25, 4.25), (one, one, one + two, one + two), strict=True), 1):
        put()
        _, wbs = _import(root, p)
        got = {k: sum(x["hours"] for x in v) for k, v in wbs.items()}
        assert got == {"客先レビュー": review, "客先指摘の修正": fix}, (n, wbs)
        d = _summary(root)
        assert sorted(x["what"] for x in d["findings"]) == sorted(x["what"] for x in finds) and d["total"]["total"] == len(finds), n
        assert {who: v["review_h"] + v["fix_h"] for (who, _), v in d["hours"].items()} == {"情シス": review, "要件定義チーム": fix}, n
        assert (d["total"]["customer_h"], d["total"]["vendor_h"]) == (review, fix), n
        assert (sum(x["review_h"] for x in d["rounds"]), sum(x["count"] for x in d["rounds"])) == (review, len(finds)), n
        assert d["quality"][0]["review_h"] == review and d["errors"] == [], n
    if way != "前の形":
        assert d["quality"][0]["verdict"] == "満たす", d["quality"][0]["conditions"]


@pytest.mark.parametrize("way", ["前の形", "新しい形", "途中で移した"])
def test_WBS_の工数は_どの順で取り込んでも最後の台帳の合計になり_人が直した値は変えない(tmp_path, way):
    """取込は、道具が前に入れた工数を、台帳の今の合計で置き換える（足し算をしない）。人が WBS を直していたら、上書きも足し算もせず差を知らせる。"""
    root, inc = _inbox(tmp_path)
    plan, p = root / "docs/01-requirements/04-plan/plan.yaml", inc / R01_FILE
    log = lambda n, h: {"round": n, "rtype": "客先", "person": "情シス", "work": "レビュー", "hours": h}   # noqa: E731
    base = 0
    if way == "途中で移した":   # 前の形で 1 回目の 2 時間を取り込んである。新しい台帳には移した後の分だけを書く
        base = 2
        _ledger(p, R01, [_r(1)], log=[log(1, base)])
        _import(root, p)

    def take(hours, more=False):
        """(WBS の合計, 工数の知らせ, 移した内訳の知らせ)"""
        if way == "前の形":
            _ledger(p, R01, [_r(1)], log=[log(1, 1), log(2, hours - 1)])
        else:
            rows = [_r(1, round=1 + (base > 0)), *([_r(2, round=2 + (base > 0))] if more else [])]
            _new(p, R01, rows, {**HEAD_OK, "reviewers": [("情シス", hours)], "handlers": []})
        x, wbs = _import(root, p)
        told = {c: [f["msg"] for f in x["findings"] if f["code"] == c and (c == "RV18" or "合わせて数える" in f["msg"])] for c in ("RV17", "RV18")}
        return sum(h["hours"] for h in wbs["客先レビュー"]), told["RV18"], told["RV17"]

    def by_hand(hours):   # 人が WBS の情シスの時間を直す
        text = plan.read_text(encoding="utf-8")
        item = yaml.safe_load(text)["wbs"]["items"][1]
        [step] = [s for s in item["steps"] if isinstance(s, dict) and s["step"] == "客先レビュー"]
        step["actual_hours"] = [{"round": 1, "who": "情シス", "hours": hours}]
        plan.write_text(RS.write_wbs(text, {1: item}), encoding="utf-8")

    for what, h, more in (("初めて", 3, False), ("同じ台帳を 2 回", 3, False), ("指摘が増えずに工数だけ増える", 3.5, False), ("減る", 1.5, False),
                          ("減ってから戻る", 3.5, False), ("指摘も増える", 4, True), ("また減る", 2, True)):
        total, human, parts = take(h, more)
        assert (total, human) == (base + h, []), what
        # 途中で移した成果物は、前の形の台帳の分と新しい台帳の分の内訳を、取込のたびに 1 行で出す
        assert parts == [] if not base else len(parts) == 1 and f"情シス（レビュー）2＋{h:g}＝{base + h:g} 時間" in parts[0], what

    by_hand(9)   # 人が直した後に取り込む: 何度取り込んでも人の値のまま
    for h in (2, 2.5):
        total, [msg], _ = take(h, True)
        assert total == 9 and "情シス" in msg and "9 時間" in msg and f"{base + h:g} 時間" in msg
    by_hand(base + 3)   # 人の値と台帳の合計が同じになったら、食い違いは無い。次からはまた台帳の合計に合わせる
    assert take(3, True)[:2] == (base + 3, [])
    assert take(3.5, True)[:2] == (base + 3.5, [])


def test_工数を_0_にした人の時間は_WBS_からも消え_空いた欄にはもう一度入れる(tmp_path):
    root, inc = _inbox(tmp_path)
    p = inc / R01_FILE
    top = lambda *who: {**HEAD_OK, "reviewers": list(who), "handlers": []}   # noqa: E731
    _new(p, R01, [_r(1)], top(("情シス", 2), ("物流部", 1)))
    assert [x["who"] for x in _import(root, p)[1]["客先レビュー"]] == ["情シス", "物流部"]
    _new(p, R01, [_r(1)], top(("情シス", 2)))   # 物流部の時間は書き間違いだった
    assert _import(root, p)[1]["客先レビュー"] == [{"round": 1, "who": "情シス", "hours": 2}]
    _new(p, R01, [_r(1)], top(("情シス", 0)))
    assert _import(root, p)[1]["客先レビュー"] == []
    _new(p, R01, [_r(1)], top(("情シス", 2)))
    assert _import(root, p)[1]["客先レビュー"] == [{"round": 1, "who": "情シス", "hours": 2}]


def test_移した台帳で値を失う書き方は_RV17_で止める(tmp_path):
    """前の形の台帳は「前の形」と名前に付けて残し、新しい台帳と合わせて数える。番号の重なり・指摘の抜け・前の形への逆戻りは取り込まない。"""
    root, inc = _inbox(tmp_path)
    p = inc / R01_FILE
    rv17 = lambda x: [(f["level"], f["msg"]) for f in x["findings"] if f["code"] == "RV17"]   # noqa: E731
    log = [{"round": 1, "rtype": "客先", "person": "情シス", "work": "レビュー", "hours": 2}]
    _ledger(p, R01, [_closed(1), _r(2, answer="直す", status="対応中")], log=log)
    _import(root, p)
    # 前の台帳の 1 回目 No 1 と同じ番号の、別の指摘
    _new(p, R01, [_r(1, what="別の指摘")])
    assert rv17(_import(root, p, [p.name])[0])[0][0] == "error"
    # 閉じていない指摘は、同じ回・No・文のまま書き写して続ける。2 件に数えず、状態は新しい台帳の方を読む
    _new(p, R01, [_closed(2), _r(1, round=2)], {**HEAD_OK, "reviewers": [("情シス", 0.5)]})
    x, wbs = _import(root, p)
    assert wbs["客先レビュー"] == [{"round": 1, "who": "情シス", "hours": 2}, {"round": 2, "who": "情シス", "hours": 0.5}]
    # 全部の回の合計を書くと二重になるので、前の形の台帳の分と新しい台帳の分の内訳を知らせる
    [(level, msg)] = rv17(x)
    assert level == "warn" and "移した後の分だけ" in msg and "情シス（レビュー）2＋0.5＝2.5 時間" in msg
    d = _summary(root)
    assert [(f["round"], f["no"], f["status"]) for f in d["findings"]] == [(1, 1, "完了"), (1, 2, "完了"), (2, 1, "未着手")]
    assert [(r["round"], r["review_h"], r["count"]) for r in d["rounds"]] == [(1, 2.0, 2), (2, 0.5, 1)]
    assert len(RS.DP.review_ledgers(root / "deliverables")) == 2   # 前の形の台帳も残る
    # 取り込み済みの指摘が無い台帳・前の形への逆戻り
    _new(p, R01, [_r(3, round=2)])
    assert "2 回目 No 1" in rv17(_import(root, p, [p.name])[0])[0][1]
    _ledger(p, R01, [_closed(1), _closed(2), _r(1, round=2)], log=log)
    assert rv17(_import(root, p, [p.name])[0])[0][0] == "error"
    # 工数が前より少ないのは打ち間違いの直しもあるので、知らせるだけ。WBS も台帳の合計に合わせる
    _new(p, R01, [_closed(2), _r(1, round=2)], {**HEAD_OK, "reviewers": [("情シス", 0.25)]})
    x, after = _import(root, p)
    assert [lv for lv, _ in rv17(x)] == ["warn", "warn"] and [h["hours"] for h in after["客先レビュー"]] == [2, 0.25]
