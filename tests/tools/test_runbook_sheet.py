"""tools/runbook_sheet.py（移行手順書の原本の下書きと、時刻の線表・手順の Excel）。"""
import datetime as dt
import pathlib
import textwrap

import pytest
import yaml

import runbook_sheet as R
import wbs_sheet as W

ROOT = pathlib.Path(__file__).resolve().parents[2]

PLAN = """
    meta: {title: 移行計画}
    cutover:
      policy: 判断の時刻に続けるか戻すかを決める
      steps:
        - {at: "2027-12-25 09:00", what: マスタを移す, who: [SH-18]}
        - {at: "2028-01-09 08:00", what: 取り込む, who: [SH-18]}
        - {at: "2028-01-09 20:00", what: 突き合わせて判断する, who: [SH-16], judge: true, criteria: 差 0}
        - {at: "2028-01-10 15:00", what: 稼働の判断, who: [SH-16], judge: true, criteria: 承認がある}
    fallback:
      policy: 基準を満たさなければ戻す
      deadline: "2028-01-10 15:00（稼働の判断）"
      steps:
        - {step: 戻すと決める, who: [SH-16], what: 知らせる, within: 30 分}
    team:
      roles:
        - {role: 移行の責任者, who: [SH-16]}
"""


def make(tmp: pathlib.Path) -> dict:
    p = tmp / R.PLAN
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(textwrap.dedent(PLAN).lstrip(), encoding="utf-8")
    assert R.init(tmp, False) == 0
    return yaml.safe_load((tmp / R.FILE).read_text(encoding="utf-8"))


def doc_entry() -> dict:
    return next(x for x in yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))["documents"] if x["id"] == "DOC-P06")


def build(tmp, doc) -> "object":
    openpyxl = pytest.importorskip("openpyxl")
    out = tmp / "p06.xlsx"
    assert R.build({"migration-runbook": doc}, doc_entry(), out, "2028-01-01", "v1案", "試し") == []
    return openpyxl.load_workbook(out)


def test_下書きは切り替えと切り戻しから起こし_ある原本は書き換えない(tmp_path, capsys):
    doc = make(tmp_path)
    s = doc["steps"]
    assert [r["id"] for r in s] == ["MS-01", "MS-02", "MS-03", "MS-04"] and [r["id"] for r in doc["rollback"]] == ["MR-01"]
    assert s[0]["plan_end"] == "2027-12-25 10:00" and s[1]["plan_end"] == "2028-01-09 20:00"    # 日をまたぐ次は 1 時間
    assert s[2]["mark"] == "判定の時刻" and s[3]["mark"] == "判定の時刻と戻る期限" and s[2]["on_fail"] == "MR-01"
    assert doc["rollback"][0]["content"] == "戻すと決める：知らせる（30 分）"
    text = (tmp_path / R.FILE).read_text(encoding="utf-8")
    assert R.init(tmp_path, False) == 0 and (tmp_path / R.FILE).read_text(encoding="utf-8") == text
    assert "すでにある" in capsys.readouterr().out


@pytest.mark.parametrize("unit,per_hour", [(15, 4), (30, 2), (60, 1)])
def test_升は予定のある日と次の日を_単位の分で並べる(tmp_path, unit, per_hour):
    doc = make(tmp_path)
    times = R.slots(R.rows_of(doc), unit)
    day = lambda *a: [t for t in times if t.date() == dt.date(*a)]   # noqa: E731
    assert sorted({t.date() for t in times}) == [dt.date(2027, 12, 25), dt.date(2027, 12, 26),
                                                 dt.date(2028, 1, 9), dt.date(2028, 1, 10), dt.date(2028, 1, 11)]
    assert day(2027, 12, 25)[0] == dt.datetime(2027, 12, 25, 8, 0) and len(day(2027, 12, 25)) == 16 * per_hour   # 1 時間前から 24 時まで
    assert len(day(2028, 1, 10)) == 24 * per_hour                                 # 続く日は 0 時から（日をまたぐ遅れが入る）
    assert all((b - a) == dt.timedelta(minutes=unit) for a, b in zip(day(2027, 12, 25), day(2027, 12, 25)[1:]))


def test_遅れた実績と次の日の実績が線表の升に入り_印刷は日ごとのページにする(tmp_path):
    doc = make(tmp_path)
    rows = R.rows_of(doc)
    times = R.slots(rows, 30)
    for late in (dt.datetime(2028, 1, 10, 23, 30), dt.datetime(2028, 1, 11, 9, 0)):   # 当日に Excel に書く（原本には無い）
        assert R.slot_at(times, late, 30) is not None
    areas = [(times[a], times[b]) for a, b in R.print_areas(rows, 30, times)]
    assert [a.date() for a, _ in areas] == [dt.date(2027, 12, 25), dt.date(2028, 1, 9), dt.date(2028, 1, 10)]   # 余りだけの日は刷らない
    assert [b for _, b in areas] == [dt.datetime(2027, 12, 26, 5, 30), dt.datetime(2028, 1, 9, 23, 30),   # 次の日に予定が無ければ 6 時まで
                                     dt.datetime(2028, 1, 11, 5, 30)]           # 当日に書く日またぎの実績が入る
    ws = build(tmp_path, doc)["2.タイムチャート"]
    assert len(ws.print_area.split(",")) == 3 and ws.print_title_cols == "$A:$C"
    assert ws.page_setup.fitToWidth == 1 and ws.page_setup.fitToHeight == 0       # 日ごとのページを横 1 ページに収める
    doc["steps"][0].update(actual_start="2028-01-12 01:00", actual_end="2028-01-12 02:00")   # 原本の実績は日が離れても並ぶ
    assert R.slot_at(R.slots(R.rows_of(doc), 30), dt.datetime(2028, 1, 12, 1, 30), 30) is not None


def test_Excel_の線表の実績は手順の表を読み_目印の線を引く(tmp_path):
    doc = make(tmp_path)
    wb = build(tmp_path, doc)
    assert wb.sheetnames[:6] == ["表紙", "1.作業のルール", "2.タイムチャート", "3.手順", "4.判定の時刻と戻る期限", "5.連絡先"]
    assert wb["1.作業のルール"].cell(row=5, column=1).value == "判断の時刻に続けるか戻すかを決める"
    jw = wb["4.判定の時刻と戻る期限"]
    assert [jw.cell(row=5, column=c).value for c in (1, 2, 3, 6)] == ["MS-03", "2028-01-09 20:00", "判定の時刻", "差 0"]
    assert jw.cell(row=6, column=1).value == "MS-04" and jw.cell(row=7, column=1).value is None
    cw = wb["5.連絡先"]
    assert [cw.cell(row=4, column=c).value for c in (1, 2, 3)] == ["呼び名", "役割", "連絡の手段"] and cw.cell(row=5, column=2).value == "移行の責任者"
    ws, sw = wb["2.タイムチャート"], wb["3.手順"]
    assert [sw.cell(row=4, column=c).value for c in (1, 4, 9, 14)] == ["手順 ID", "内容", "実績の開始", "結果"]
    assert sw.cell(row=5, column=7).value == dt.datetime(2027, 12, 25, 9, 0) and sw.cell(row=5, column=9).value is None
    # (a) の実績の欄は (b) を読む式（人は (b) にだけ書く）。条件付き書式はその欄を読む
    assert ws.cell(row=R.FIRST, column=6).value == "=IF('3.手順'!I5=\"\",\"\",'3.手順'!I5)"
    assert ws.cell(row=R.FIRST + 4, column=1).value == "MR-01"
    rules = [r.formula[0] for cf in ws.conditional_formatting for r in cf.rules]
    assert any(f"ISNUMBER($F{R.FIRST})" in f for f in rules) and any("NOW()" in f for f in rules)
    cols = {ws.cell(row=R.DT_ROW, column=c).value: c for c in range(R.G0, ws.max_column + 1)}
    judge, dead = cols[dt.datetime(2028, 1, 9, 20, 0)], cols[dt.datetime(2028, 1, 10, 15, 0)]
    assert ws.cell(row=R.FIRST + 2, column=judge).value == "◆" and ws.cell(row=R.FIRST, column=judge).border.left.style == "medium"
    assert ws.cell(row=R.FIRST, column=dead).border.left.style == "thick"
    assert ws.cell(row=R.HEAD, column=judge).value == "00" and ws.column_dimensions["D"].hidden


def test_条件の式は分の升で終了の時刻を含まない():
    plan, act, late, over = W.timeline_exprs("H$5", "$D9", "$E9", "$F9", "$G9", 30)
    assert plan == "AND(ISNUMBER($D9),ISNUMBER($E9),H$5<$E9-1/86400,(H$5+30/1440)>$D9+1/86400)"
    assert "NOW()" in act and "H$5>=$E9" in late and "TODAY()" not in over
    day = W.timeline_exprs("H$7", "$D9", "$E9", "$F9", "$G9")   # WBS（日の升）は今のまま
    assert day[0] == "AND(ISNUMBER($D9),ISNUMBER($E9),H$7>=$D9,H$7<=$E9)"


def test_Excel_に書いた実績と結果は原本に書き戻し_作り直しても残る(tmp_path, capsys):
    doc = make(tmp_path)
    wb = build(tmp_path, doc)
    sw = wb["3.手順"]
    sw.cell(row=5, column=R.COL["actual_start"], value=dt.datetime(2027, 12, 25, 9, 4, 59, 999000))
    sw.cell(row=5, column=R.COL["actual_end"], value="2027/12/25 10:30")
    sw.cell(row=5, column=R.COL["result"], value="済")
    sw.cell(row=9, column=R.COL["actual_start"], value=dt.datetime(2028, 1, 10, 16, 0))    # 切り戻し（MR-01）
    sw.cell(row=6, column=R.COL["result"], value="だいたい済")
    wb.save(tmp_path / "当日.xlsx")
    before = (tmp_path / R.FILE).read_text(encoding="utf-8")
    assert R.pull(tmp_path, tmp_path / "当日.xlsx", True) == 1 and (tmp_path / R.FILE).read_text(encoding="utf-8") == before
    assert R.pull(tmp_path, tmp_path / "当日.xlsx", False) == 1                              # 読めない欄があれば 1（ほかは書く）
    out = capsys.readouterr().out
    assert "MS-02 の結果「だいたい済」" in out and "2 手順" in out
    new = yaml.safe_load((tmp_path / R.FILE).read_text(encoding="utf-8"))
    first = new["steps"][0]
    assert (first["actual_start"], first["actual_end"], first["result"]) == ("2027-12-25 09:05", "2027-12-25 10:30", "済")
    assert new["rollback"][0]["actual_start"] == "2028-01-10 16:00" and new["steps"][1]["result"] == ""
    assert (tmp_path / R.FILE).read_text(encoding="utf-8").startswith("# 移行手順書の原本")
    sw = build(tmp_path, new)["3.手順"]                                                      # 作り直した Excel にも残る
    assert sw.cell(row=5, column=R.COL["result"]).value == "済"
    assert sw.cell(row=5, column=R.COL["actual_start"]).value == dt.datetime(2027, 12, 25, 9, 5)


# ---------------------------------------------------------------- 書き戻しの前の基準の確かめ（backlog 185）
def _day(tmp_path, doc, name, stamp=False, **values):
    import import_base as IB
    wb = build(tmp_path, doc)
    for key, v in values.items():
        wb["3.手順"].cell(row=5, column=R.COL[key], value=v)
    wb.save(tmp_path / name)
    if stamp:
        IB.write_stamp(tmp_path / name, IB.item_base(tmp_path, [R.FILE]))   # render.py が書く記録
    return tmp_path / name


def test_古い_Excel_は_後から入った実績を上書きしない(tmp_path, capsys):
    doc = make(tmp_path)
    old = _day(tmp_path, doc, "古い.xlsx", stamp=True, result="中断")
    new = _day(tmp_path, doc, "新しい.xlsx", result="済")
    assert R.pull(tmp_path, new, False) == 0                  # 空の欄を埋めるのは、記録が無くても書く
    before = (tmp_path / R.FILE).read_bytes()
    assert R.pull(tmp_path, old, False) == 1 and (tmp_path / R.FILE).read_bytes() == before
    out = capsys.readouterr().out
    assert "MS-01" in out and "--accept-changed-base" in out
    assert R.pull(tmp_path, old, False, accept=True) == 0
    assert yaml.safe_load((tmp_path / R.FILE).read_text(encoding="utf-8"))["steps"][0]["result"] == "中断"


def test_同じ_Excel_に書き足して何度も取り込める(tmp_path):
    doc = make(tmp_path)
    xlsx = _day(tmp_path, doc, "当日.xlsx", stamp=True, actual_start="2027/12/25 09:05")
    assert R.pull(tmp_path, xlsx, False) == 0
    import openpyxl
    wb = openpyxl.load_workbook(xlsx)
    wb["3.手順"].cell(row=5, column=R.COL["actual_end"], value="2027/12/25 10:30")
    wb.save(xlsx)
    assert R.pull(tmp_path, xlsx, False) == 0
    first = yaml.safe_load((tmp_path / R.FILE).read_text(encoding="utf-8"))["steps"][0]
    assert (first["actual_start"], first["actual_end"]) == ("2027-12-25 09:05", "2027-12-25 10:30")


def test_作り直した_Excel_の記録があれば_実績の訂正はそのまま書ける(tmp_path):
    doc = make(tmp_path)
    assert R.pull(tmp_path, _day(tmp_path, doc, "a.xlsx", result="中断"), False) == 0
    now = yaml.safe_load((tmp_path / R.FILE).read_text(encoding="utf-8"))
    assert R.pull(tmp_path, _day(tmp_path, now, "b.xlsx", stamp=True, result="済"), False) == 0
