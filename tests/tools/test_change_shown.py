"""変更管理台帳（客先に渡す本）に出る日・版・語。日は 2027-01-08 の形でそろえ、版は凍結の版の名前でなく「設計の第 2 版」と書き、社内の語と数字を出さない。"""
import unicodedata

import change_file as CF
import change_log as CL
import customer_words as W
import pytest
from anchor_case import freeze
from change_case import BODY, LEDGER, NEW, ROW, approved, case, commit, fixed, read, reflect, reviewed, second, set_row, sign
from openpyxl import load_workbook
from test_change_log import DOC

LIST, IMPACT = "1.変更の一覧", "2.影響と承認"
COST = {"contract": "追加費用", "impact": {**ROW["impact"], "effort_days": 7.25, "cost_effect": "有", "cost_amount": 300000, "cost": "画面と試験の追加"}}


def built(root, name="cr.xlsx"):
    p = root / name
    assert CL.build({"changes": read(root, LEDGER)}, DOC, p, "2027-01-20", "0.1", "試し", root=root) == []
    return p


def row_of(path, sheet, cid="CR-001"):
    """{列の見出し: 値}。"""
    ws = load_workbook(path)[sheet]
    heads = [c.value for c in ws[4]]
    return dict(zip(heads, next(r for r in ws.iter_rows(min_row=5, values_only=True) if r[0] == cid)))


# ---- 日
@pytest.mark.parametrize("vendor, client, days, decided", [
    ("2027/01/08", "2027-01-09", ("2027-01-08", "2027-01-09"), "2027-01-09"),
    ("2027-01-09", "2027/01/08", ("2027-01-09", "2027-01-08"), "2027-01-09"),
    ("2027-01-08", "2027/01/09", ("2027-01-08", "2027-01-09"), "2027-01-09"),
    ("20270110", "2027-01-09", ("2027-01-10", "2027-01-09"), "2027-01-10"),
    ("2027-W01-5", "2027-01-07", ("2027-01-08", "2027-01-07"), "2027-01-08"),
    (" 2027-01-08 ", "2027/01/08", ("2027-01-08", "2027-01-08"), "2027-01-08"),
])
def test_承認の日は_どの書き方で受けても同じ形で残し_遅いほうを判断の日にする(tmp_path, vendor, client, days, decided):
    root = case(tmp_path, main=True)
    sign(root, on=vendor)
    commit(root, main=True)
    sign(root, "発注元", "発注元の PM", client)
    commit(root, main=True)
    row = CL.settled(root, CL.load(root))[0]
    assert (str(row["approved_vendor_on"]), str(row["approved_client_on"])) == days and row["decided_on"] == decided
    got = row_of(built(root), IMPACT)
    assert decided in got["判断の記録"] and days[0] in got["受託側の承認"] and days[1] in got["発注元の承認"]


@pytest.mark.parametrize("vendor, client, decided", [("2027/01/08", "2027-01-09", "2027-01-09"), ("2027-01-08", "20270109", "2027-01-09"), ("2027/01/10", "2027-01-09", "2027-01-10")])
def test_前に別の書き方で残した承認の日も_日付として比べて読む(tmp_path, vendor, client, decided):
    root = case(tmp_path, main=True)
    sign(root)
    sign(root, "発注元", "発注元の PM", "2027-01-09")
    set_row(root, approved_vendor_on=vendor, approved_client_on=client)
    commit(root, main=True)
    assert CL.settled(root, CL.load(root))[0]["decided_on"] == decided and CF.check(root) == []
    got = row_of(built(root), IMPACT)
    text = "".join(map(str, got.values()))
    assert decided in got["判断の記録"] and "/01/" not in text and "20270109" not in text


def test_却下の日も_同じ形で残す(tmp_path):
    root = case(tmp_path, main=True)
    assert sign(root, on="2027/01/08", verdict="却下")["rejected_on"] == "2027-01-08"
    set_row(root, rejected_on="2027/01/08")
    assert CL.settled(root, CL.load(root))[0]["decided_on"] == "2027-01-08"


def test_人が書く日も_本では同じ形で出し_読めない日は書いたまま出す(tmp_path):
    root = case(tmp_path, row={"raised_on": "2027/01/05", "contract_change": "要", "contract_signed_on": "2027/01/20"}, main=True)
    p = built(root)
    assert row_of(p, LIST)["起票日"] == "2027-01-05" and "2027-01-20" in row_of(p, IMPACT)["契約の変更"]
    set_row(root, raised_on="1 月の初め")
    assert row_of(built(root), LIST)["起票日"].replace("\n", "") == "1 月の初め"


# ---- 版と語
def whole(tmp_path):
    """手順のとおりに、反映した版まで書いた件・やめた件・却下した件・承認の前の件を持つ案件。"""
    root = case(tmp_path, row=COST, main=True)
    approved(root)
    reflect(root)
    reviewed(root)
    commit(root, "反映", main=True)
    freeze(root, "spec/v2")
    fixed(root)
    commit(root, "反映した版", main=True)
    rule = lambda a, b: {"changes": [{"at": "FN-001", "field": "rules", "before": a, "after": b}], "acceptance": BODY["acceptance"]}   # noqa: E731
    second(root, "CR-002", row=COST, **rule(NEW, "限度を超える受注は保留にする"))
    approved(root, cid="CR-002")
    second(root, "CR-003", row=COST, **rule(NEW, "限度を超える受注は営業の責任者に知らせる"), withdraws=["CR-002"])
    approved(root, cid="CR-003")
    second(root, "CR-004", changes=[{"at": "FN-006", "field": "rules", "after": "一覧は 50 件ずつ出す"}], acceptance=BODY["acceptance"])
    sign(root, cid="CR-004", verdict="却下")
    commit(root, main=True)
    second(root, "CR-005", changes=[{"at": "新規", "name": "定期の注文", "field": "rules", "after": "毎月 1 日に受注を作る"}], acceptance=BODY["acceptance"])
    return root


def test_手順のとおりに書いた本の_どのシートにも社内の語が無い(tmp_path):
    root = whole(tmp_path)
    wb = load_workbook(built(root))
    assert len([n for n in wb.sheetnames if n.endswith("の中身")]) == 5
    for ws in wb:
        text = "\n".join(str(c.value) for r in ws.iter_rows() for c in r if c.value is not None)
        assert W.find(text, root, changes=True) == W.find(text.replace("\n", ""), root, changes=True) == [], ws.title
    assert W.find(W.text_of(root / "cr.xlsx"), root, changes=True) == []


def test_社内の工数の数字は_どのシートにも出ない(tmp_path):
    wb = load_workbook(built(whole(tmp_path)))
    assert not [(ws.title, c.coordinate) for ws in wb for r in ws.iter_rows() for c in r if "7.25" in str(c.value)]


@pytest.mark.parametrize("wrote, shown", [("spec/v2", "設計の第 2 版"), ("req/v3", "要件の第 3 版"), ("spec/v12（2027-01-20 承認）", "設計の第 12 版（2027-01-20 承認）"),
                                          ("設計の第 2 版", "設計の第 2 版"), ("要件定義書 1.1", "要件定義書 1.1")])
def test_版は_凍結の版の名前でなく_何の第何版かで出す(tmp_path, wrote, shown):
    root = case(tmp_path, row={"fixed_version": wrote, "baseline": wrote})
    p = built(root)
    flat = lambda v: str(v).replace("\n", "")   # noqa: E731
    got = row_of(p, LIST)
    assert flat(got["反映した版"]) == flat(got["基準にした版"]) == shown
    sheet = "".join(flat(c.value) for r in load_workbook(p)["4-1.CR-001 の中身"].iter_rows() for c in r if c.value)
    assert shown in sheet and ("spec/v" in wrote or "req/v" in wrote) != (wrote in sheet)
    assert read(root, LEDGER)["items"][0]["fixed_version"] == wrote       # 原本は書き換えない


def test_反映した版の列は_やめた件の番号も版も_1_行に収まる(tmp_path):
    root = whole(tmp_path)
    p = built(root)
    col = next(c for c in load_workbook(p)[LIST][4] if c.value == "反映した版")
    width = load_workbook(p)[LIST].column_dimensions[col.column_letter].width
    for cid, want in (("CR-001", "設計の第 2 版"), ("CR-002", "CR-003 でやめた")):
        assert row_of(p, LIST, cid)["反映した版"] == want
        assert sum(2 if unicodedata.east_asian_width(x) in "WFA" else 1 for x in want) + 1 <= width


# ---- 社内の数字（工数と原価）
@pytest.mark.parametrize("text", [
    "3 人日", "3 人日分の追加", "5人日程度の作業", "2 人月相当", "３人日かかる見込み", "３　人日超", "0.5 人日弱", "1,200 人日規模", "合計 12 人日見込み", "10 人月規模の開発",
    "原価 20 万円", "原価20万円を超える", "原価率は 65%", "原価は 200,000 円", "原価：１５０千円", "原価率 0.65 で計算", "原価（外注費を含む）は 20 万円", "原価は 1 件あたり 3,000 円",
    "原価 ¥200,000", "原価に占める割合は ６５％", "原価は 20 万を超える", "原価は 200,000 を見込む",
    "5 人・日", "3 人/日", "3MD", "3 人／日で見込む", "12 MD の作業", "粗利 35%", "粗利率は 35%", "外注費 20 万円", "人件費 20 万円", "人件費は 200,000 円",
])
def test_工数と原価の数字は_客先に出る欄で止める(tmp_path, text):
    assert W.find(f"追加の開発。{text}", None, changes=True)
    root = case(tmp_path, row={"impact": {**ROW["impact"], "cost_effect": "有", "cost_amount": 300000, "cost": f"追加の開発 {text}"}}, main=True)
    assert [c for _, c, _, _ in CF.check(root)] == ["CH10.社内の語"]
    with pytest.raises(ValueError, match="社内の語"):
        sign(root)


@pytest.mark.parametrize("text", [
    "3 人で日を分けて入れる", "営業の 3 人が日次で見る", "1 人 1 日 10 件まで", "2 人の月の合計", "新人日報の画面", "外国人月別の集計", "月 3 人まで", "3 名の日程", "5 人/日の来店", "担当の 2 人、月末に締める",
    "原価計算の画面", "標準原価マスタ", "原価の 3 項目", "原価の計算方法を 2 つから選ぶ", "原価マスタの 2 万件を移す", "原価を 10 円単位で丸める", "原価の 1 円未満は切り捨てる",
    "原価計算の画面に税率 10% を出す", "原価の税率 10% を別に持つ", "原価の一覧は 50 件ずつ出す", "原価の履歴 2,000,000 件を移す", "原価は出さない。送料は 500 円", "原価区分のコードは 4 桁",
    "5,000 円/人月額", "利用者 1 人月額 500 円", "人月額で請求する", "3 人日報を出す", "2 人日付を入れる", "2 人月末に締める", "3 人月曜に来る",
    "原価率が 70% を超えたら赤で出す", "仕入原価 1,000 円以上の品は承認を受ける", "粗利率が 20% を下回ったら知らせる", "外注費の一覧を出す", "人件費の区分を 3 つに分ける",
])
def test_工数と原価に似た業務の文は_止めない(text):
    assert W.find(text, None, changes=True) == []


def test_原価の金額は_変更の欄のほかの文書では止めない():
    assert W.find("原価 20 万円・3 人日分", None) == []
