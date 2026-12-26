"""レビュー指摘表の全シート集計（tools/review_summary.py。2026-12-21 オーナー「全シート集計用 py プログラムと全シート集計用のエクセルもほしい」）。"""
import pathlib
import sys

from openpyxl import load_workbook

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ledger_1224 as O
import review_sheet as RS
import review_summary as SM
import visual_check as V
from test_review_sheet import _fill, _old_ledger

PEOPLE = [("情シス", ""), ("物流部", ""), ("要件定義チーム", ""), ("佐藤", "")]
DOCS = [{"id": "DOC-R01", "name": "業務要件定義書"}, {"id": "DOC-R02", "name": "システム要件定義書"}, {"id": "DOC-D11", "name": "機能一覧"}]


def _new(folder, d, fields, rows):
    p = folder / RS.file_name(d)
    RS.build(p, d, PEOPLE, None, "2026-12-21")
    _fill(p, fields, rows)
    return p


def _case(tmp_path):
    f = tmp_path / "台帳"
    f.mkdir()
    _new(f, DOCS[0], {"reviewers": ["情シス", "物流部"], "handlers": ["要件定義チーム", "佐藤"], "raised": "2027-04-13",
                      "reviewed": "2027-04-12"},
         [{"no": 1, "where": "3-1", "what": "a", "by": "情シス", "answer": "直す", "handler": "要件定義チーム", "status": "回答済"},
          {"no": 2, "where": "1", "what": "b", "by": "物流部", "answer": "直した", "handler": "佐藤", "status": "完了"},
          {"no": 3, "where": "全体", "what": "c", "by": "情シス", "handler": "要件定義チーム", "status": "対応中"},
          {"no": 4, "where": "2"}])   # 指摘内容の無い行は数えない
    # 前の形の台帳（19 列）も同じ集計に入る
    _old_ledger(f / RS.file_name(DOCS[1]), "DOC-R02", "システム要件定義書", [
        {"No": 1, "指摘者（客先）": "情シス", "該当指摘箇所": "2", "指摘内容": "d", "レビュー対応者": "佐藤", "対応ステータス": "完了",
         "レビュー工数（時間）": 1, "指摘修正工数（時間）": 2},
        {"No": 2, "指摘内容": "e", "対応ステータス": "未着手", "レビュー工数（時間）": 0.5}])
    return f


def test_成果物ごと_合計_人ごと_全指摘が台帳の値と合う(tmp_path):
    f = _case(tmp_path)
    data = SM.collect(f, DOCS)
    by = {d["did"]: d for d in data["docs"]}
    assert [d["did"] for d in data["docs"]] == ["DOC-R01", "DOC-R02", "DOC-D11"]   # 取り込んでいない成果物は 0 件の行
    assert by["DOC-R01"]["total"] == 3 and by["DOC-R01"]["open"] == 2
    assert by["DOC-R01"]["reviewers"] == ["情シス", "物流部"] and by["DOC-R01"]["handlers"] == ["要件定義チーム", "佐藤"]
    assert by["DOC-R02"]["legacy"] and by["DOC-R02"]["total"] == 2 and by["DOC-R02"]["handlers"] == ["佐藤"]
    assert by["DOC-D11"]["total"] == 0 and by["DOC-D11"]["file"] == ""
    t = data["total"]
    assert t["total"] == 5 == sum(d["total"] for d in data["docs"]) == len(data["findings"])
    assert t["open"] == 3 and t["closed"] == 2 and sum(t["statuses"].values()) == t["total"]
    assert data["reviewers"]["情シス"]["count"] == 3 and data["reviewers"][SM.UNSET]["count"] == 1 and data["reviewers"]["物流部"]["count"] == 1
    assert (data["handlers"]["要件定義チーム"]["count"], data["handlers"]["要件定義チーム"]["open"]) == (2, 2)
    assert (data["handlers"]["佐藤"]["count"], data["handlers"]["佐藤"]["open"]) == (2, 0)
    assert sum(v["count"] for v in data["reviewers"].values()) == sum(v["count"] for v in data["handlers"].values()) == t["total"]
    # Excel
    p = SM.build(data, tmp_path / RS.SUMMARY_FILE, "2026-12-21")
    wb = load_workbook(p)
    assert wb.sheetnames[:9] == ["成果物ごと", "人ごと", "全指摘", "完了と結論", "区分と原因", "回と工数", "人ごとの工数", "品質の指標", "出典と生成"]
    ws = wb["成果物ごと"]
    heads = [ws.cell(row=4, column=j).value.replace("\n", "") for j in range(1, 17)]
    assert heads[:8] == ["成果物", "成果物 ID", "起票日", "レビュー日", "完了日", "レビュー者", "指摘対応者", "指摘の件数"]
    assert heads[8:15] == RS.STATUSES and heads[15] == "残り"
    tot = [ws.cell(row=8, column=j).value for j in range(1, 17)]
    assert tot[0] == "合計" and tot[7] == 5 and tot[15] == 3 and sum(tot[8:15]) == 5
    assert ws.auto_filter.ref == "A4:R7"
    wp = wb["人ごと"]
    assert [wp.cell(row=r, column=1).value for r in (5, 6, 7, 8)] == ["情シス", "物流部", SM.UNSET, "合計"] and wp["B8"].value == 5
    assert [wp.cell(row=r, column=5).value for r in (5, 6, 7, 8)] == ["佐藤", "要件定義チーム", SM.UNSET, "合計"]
    assert wp["F8"].value == 5 and wp["G8"].value == 3
    wf = wb["全指摘"]
    n = len(RS.COLS) + 2
    assert [wf.cell(row=4, column=j).value.replace("\n", "") for j in range(1, n + 1)] == ["成果物", "成果物 ID"] + [c[1] for c in RS.COLS]
    from openpyxl.utils import get_column_letter
    assert [wf.cell(row=r, column=2).value for r in range(5, 10)] == ["DOC-R01"] * 3 + ["DOC-R02"] * 2
    assert wf.auto_filter.ref == f"A4:{get_column_letter(n)}9"
    assert wf.cell(row=8, column=2 + RS.C["where"]).value == "2" and wf.cell(row=8, column=2 + RS.C["handler"]).value == "佐藤"   # 前の形の列も今の列に入る
    wq = wb["完了と結論"]
    got = {wq.cell(row=r, column=2).value: wq.cell(row=r, column=3).value for r in (5, 6)}
    assert got == {"DOC-R01": "満たさない", "DOC-R02": "満たさない"}   # どちらも残りがある
    r = V.Rep(p, tmp_path)
    V.check_xlsx(p, r)
    assert not [i for i in r.issues if i["level"] == "fatal"]


def test_集計の回と工数は台帳の工数を数え_所属ごとに足し_区分と原因は指摘を数える(tmp_path):
    f = tmp_path / "取り込んだ台帳"
    f.mkdir()
    p = f / RS.file_name(DOCS[0])   # 前の形（2026-12-24 の形）は、回ごとの行のまま集計に入る
    O.blank(p, DOCS[0], [("情シス", "発注元"), ("佐藤", "開発側")])
    O.fill(p, {}, [{"no": 1, "round": 1, "category": "不足", "severity": "高", "what": "a", "policy": "修正する", "cause": "考慮の漏れ",
                               "status": "完了"},
                              {"no": 2, "round": 1, "category": "質問", "severity": "低", "what": "b", "status": "対応中"}])
    O.log(p, [{"round": 1, "rtype": "客先", "person": "情シス", "work": "レビュー", "hours": 2, "size": 4, "unit": "枚", "date": "2027-04-12"},
             {"round": 1, "rtype": "客先", "person": "佐藤", "work": "指摘の対応", "hours": 3},
             {"round": 1, "rtype": "客先", "person": "情シス", "work": "確認", "hours": 0.5}])
    data = SM.collect(f, DOCS[:1])
    assert [(x["round"], x["review_h"], x["fix_h"], x["check_h"], x["count"], x["fixed"]) for x in data["rounds"]] == [(1, 2.0, 3.0, 0.5, 2, 1)]
    assert data["hours"][("佐藤", "開発側")]["fix_h"] == 3.0
    wb = load_workbook(SM.build(data, tmp_path / "s.xlsx"))
    for n in ("回と工数", "人ごとの工数"):   # 見出しは 2 行まで
        assert all(str(c.value).count("\n") <= 1 for c in wb[n][4] if c.value), n
    q = wb["品質の指標"]
    heads = [c.value.replace("\n", "") for c in q[4] if c.value]
    got = dict(zip(heads, [c.value for c in q[5]], strict=False))
    assert (got["レビュー（時間）"], got["1 時間あたりの指摘の数"]) == (2, 2 / 2)
    assert "内部で取れた割合" not in heads and "打つ手" not in heads and "規模" not in heads
    base = {r[0]: [x for x in r[1:] if x] for r in q.iter_rows(min_row=6, values_only=True) if r[0]}
    assert set(base) == {"基準値", "指標", "原因の偏り", "原因の偏りを見る件数", "回答の日数"}
    ca = wb["区分と原因"]
    rows = {ca.cell(row=r, column=1).value: [ca.cell(row=r, column=j).value for j in range(2, 7)] for r in range(5, 40) if ca.cell(row=r, column=1).value}
    assert rows["不足"] == [1, 0, 0, 0, 1] and rows["質問"] == [0, 0, 1, 0, 1] and rows["考慮の漏れ"][:2] == ["開発側", 1]
    inner = load_workbook(SM.build_internal(data, tmp_path / SM.INTERNAL_FILE))
    assert inner.sheetnames[:4] == SM.INTERNAL_SHEETS
    for x in (tmp_path / "s.xlsx", tmp_path / SM.INTERNAL_FILE):
        r = V.Rep(x, tmp_path)
        V.check_xlsx(x, r)
        assert not [i for i in r.issues if i["level"] == "fatal"]


def test_いまの形の台帳は_台帳ごとに_1_行で工数を足し_確認の列は前の形があるときだけ出す(tmp_path):
    f = tmp_path / "取り込んだ台帳"
    f.mkdir()
    sides = {"情シス": "発注元", "物流部": "発注元", "佐藤": "開発側"}
    RS.build(f / RS.file_name(DOCS[0]), DOCS[0], PEOPLE, None, "2026-12-26", sides)
    _fill(f / RS.file_name(DOCS[0]), {"version": "0.4 版", "reviewed": "2027-04-19", "verdict": "合格",
                                      "reviewers": [("情シス", 2.5), ("物流部", 1)], "handlers": [("佐藤", 3)]},
          [{"no": 1, "round": 1, "category": "不足", "severity": "中", "what": "a", "policy": "修正する", "cause": "レビュー不足", "status": "完了"},
           {"no": 2, "round": 2, "category": "誤り", "severity": "低", "what": "b", "status": "対応中"}])
    data = SM.collect(f, DOCS[:1])
    assert data["errors"] == []
    assert [(x["round"], x["version"], x["people"], x["review_h"], x["fix_h"], x["count"], x["fixed"]) for x in data["rounds"]] == [
        ("1〜2", "0.4 版", 2, 3.5, 3.0, 2, 1)]
    assert (data["docs"][0]["customer_h"], data["docs"][0]["vendor_h"]) == (3.5, 3.0) and data["quality"][0]["efficiency"] == 2 / 3.5
    wb = load_workbook(SM.build(data, tmp_path / "s.xlsx"))
    for n in ("回と工数", "人ごとの工数"):
        assert "確認（時間）" not in [str(c.value).replace("\n", "") for c in wb[n][4]], n
    ph = {r[0]: r[2:5] for r in wb["人ごとの工数"].iter_rows(min_row=5, values_only=True) if r[0]}
    assert ph["情シス"] == (2.5, 0, 2.5) and ph["佐藤"] == (0, 3, 3) and ph["発注元"] == (3.5, 0, 3.5) and ph["合計"] == (3.5, 3, 6.5)
    causes = {r[0]: r[2] for r in wb["区分と原因"].iter_rows(min_row=5, values_only=True) if r[0]}
    assert causes["レビュー不足"] == 1
    # 前の形の台帳が混ざると、確認の列が出て、回ごとの行と台帳ごとの行が並ぶ
    O.blank(f / RS.file_name(DOCS[1]), DOCS[1], [("情シス", "発注元")])
    O.fill(f / RS.file_name(DOCS[1]), {}, [{"no": 1, "round": 1, "what": "c", "status": "対応中"}])
    O.log(f / RS.file_name(DOCS[1]), [{"round": 1, "rtype": "客先", "person": "情シス", "work": "確認", "hours": 0.5}])
    data = SM.collect(f, DOCS[:2])
    wb = load_workbook(SM.build(data, tmp_path / "s2.xlsx"))
    assert [x["round"] for x in data["rounds"]] == ["1〜2", 1] and "確認（時間）" in [str(c.value).replace("\n", "") for c in wb["回と工数"][4]]


def test_右寄せの数のすぐ右に左寄せの文を置かない_台帳と集計の全シート(tmp_path):
    """右寄せの数と左寄せの文が隣り合うと、間の余白が無く「1再レビュー」「0.05直した指摘の…」と読める。"""
    f = _case(tmp_path)
    data = SM.collect(f, DOCS)
    books = [*sorted(f.glob("*.xlsx")), SM.build(data, tmp_path / "s.xlsx"), SM.build_internal(data, tmp_path / SM.INTERNAL_FILE)]
    stuck = [f"{p.name}!{ws.title}!{a.coordinate}" for p in books for ws in load_workbook(p).worksheets for row in ws.iter_rows()
             for a, b in zip(row, row[1:])
             if a.value is not None and a.alignment.horizontal == "right"
             and isinstance(b.value, str) and b.alignment.horizontal in (None, "general", "left")]
    assert stuck == []


def test_台帳が空でも作れる(tmp_path):
    f = tmp_path / "台帳"
    f.mkdir()
    RS.build(f / RS.file_name(DOCS[0]), DOCS[0], PEOPLE, None, "2026-12-21")
    data = SM.collect(f, DOCS[:1])
    assert data["total"]["total"] == 0 and data["findings"] == [] and data["reviewers"] == {} and data["errors"] == []
    wb = load_workbook(SM.build(data, tmp_path / "s.xlsx"))
    assert wb["成果物ごと"]["A6"].value == "合計" and wb["全指摘"].cell(row=5, column=1).value is None


def test_古いかを指紋で見て_同じ台帳なら作り直さない(tmp_path):
    root = tmp_path / "case"
    recv, out = SM.paths(root)
    recv.mkdir(parents=True)
    assert SM.stale(root) == ""   # 台帳が無ければ集計も要らない
    _new(recv, DOCS[0], {"raised": "2027-04-13"}, [{"no": 1, "what": "a", "status": "未着手"}])
    assert "集計が無い" in SM.stale(root)
    assert SM.refresh(recv, out, DOCS, root=root) == out and SM.stale(root) == ""
    before = out.read_bytes()
    assert SM.refresh(recv, out, DOCS, root=root) is None and out.read_bytes() == before   # 同じ台帳なら書かない
    _fill(recv / RS.file_name(DOCS[0]), {}, [{"no": 1, "what": "a", "status": "完了"}])
    assert "古い" in SM.stale(root) and SM.main(["--root", str(root), "--check"]) == 1
    SM.refresh(recv, out, DOCS, root=root)
    assert SM.stale(root) == "" and SM.main(["--root", str(root), "--check"]) == 0


def test_1_人がレビューと対応の両方をしても_所属ごとの工数が_2_つのシートで合う(tmp_path):
    f = tmp_path / "取り込んだ台帳"
    f.mkdir()
    p = f / RS.file_name(DOCS[0])
    RS.build(p, DOCS[0], [("情シス", ""), ("佐藤", "")], None, "2026-12-26", {"情シス": "発注元", "佐藤": "開発側"})
    wb = load_workbook(p)
    ws, cells = wb["指摘"], RS.head_cells()
    for key, vals in (("reviewers", [("情シス", 2)]), ("handlers", [("情シス", 3), ("佐藤", 1)])):
        for i, (who, h) in enumerate(vals):
            ws[cells[key][i]], ws[cells[f"{key}_h"][i]] = who, h
    wb.save(p)
    data = SM.collect(f, DOCS[:1])
    assert data["errors"] == []
    wb = load_workbook(SM.build(data, tmp_path / "s.xlsx"))
    docs = wb["成果物ごと"]
    heads = [str(c.value or "").replace("\n", "") for c in docs[4]]
    row = dict(zip(heads, [c.value for c in docs[5]], strict=True))
    assert (row["発注元の工数（時間）"], row["開発側の工数（時間）"]) == (2, 4)
    rows = [[c for c in r if c is not None] for r in wb["人ごとの工数"].iter_rows(min_row=5, values_only=True)]
    assert ["情シス", "発注元", 2, 0, 2] in rows and ["情シス", "開発側", 0, 3, 3] in rows and ["佐藤", "開発側", 0, 1, 1] in rows
    assert ["発注元", 2, 0, 2] in rows and ["開発側", 0, 4, 4] in rows   # 所属ごと
