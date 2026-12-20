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
    ids = [d["id"] for d in RS.targets(CATALOG)]
    for x in ("DOC-R01", "DOC-R02", "DOC-R04", "DOC-P01", "DOC-T01", "DOC-T02", "DOC-P03", "DOC-I01",
              "DOC-D01", "DOC-D11", "DOC-D13", "DOC-D21", "DOC-D23", "DOC-T03", "DOC-I02", "DOC-I12"):
        assert x in ids, x
    for x in ("DOC-X01", "DOC-P11", "DOC-X02", "DOC-P14", "DOC-P15", "DOC-P90", "DOC-R03", "DOC-R00-DS", "DOC-P01-DS",
              "DOC-R11-IPA", "DOC-D02", "DOC-D27", "DOC-T04", "DOC-P02"):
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
