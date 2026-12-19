"""WBS の Excel（DOC-P02。tools/wbs_sheet.py）: L1〜L5 の段・L5 の自動の展開・まとめの数式・遅延・線表・集計・休日と、
render・spec_check・visual_check とのつながり。見本の原本は templates/sheets/sample-wbs.yaml。"""
import datetime as dt
import pathlib
import shutil
import textwrap

import render
import spec_check
import visual_check as V
import wbs_sheet as W
import yaml
from openpyxl import load_workbook

ROOT = pathlib.Path(__file__).resolve().parents[2]
SAMPLE = yaml.safe_load((ROOT / "templates/sheets/sample-wbs.yaml").read_text(encoding="utf-8"))
D = dt.date


def test_L5_は省くと既定の_5_つを期間の比で割り振り_空の並びは一括_書けばその並び():
    wbs = {"reviewer": "アーキテクト", "approver": "発注元"}
    five = W.expand({"by": "SE", "start": "2027-04-01", "end": "2027-04-10"}, wbs)
    assert [x["step"] for x in five] == W.DEFAULT_STEPS
    assert five[0]["start"] == D(2027, 4, 1) and five[-1]["end"] == D(2027, 4, 10)
    for a, b in zip(five, five[1:]):   # 前から順に、隙間なく続く
        assert b["start"] == a["end"] + dt.timedelta(days=1)
    assert [x["by"] for x in five] == ["SE", "アーキテクト", "SE", "発注元", "SE"]
    assert all(x["status"] == "未着手" for x in five)
    one = W.expand({"by": "PM", "start": "2027-04-01", "end": "2027-04-02", "steps": [], "actual_start": "2027-04-01"}, wbs)
    assert len(one) == 1 and one[0]["step"] == W.ONE_ROW and one[0]["status"] == "作業中"
    two = W.expand({"by": "SE", "start": "2027-04-01", "end": "2027-04-03",
                    "steps": ["作成", "客先レビュー", "客先レビュー（2 回目）", {"step": "客先指摘の修正", "by": "別の人", "actual_end": "2027-04-03"}]}, wbs)
    assert [x["by"] for x in two] == ["SE", "発注元", "発注元", "別の人"]
    assert two[-1]["status"] == "完了"
    assert all(x["start"] and x["end"] and x["start"] <= x["end"] for x in two)   # 日数より作業が多くても 1 日以上（重ねる）


def test_行は_L1_から_L5_の段で_L1_の値は全部の行に入り_シートはフェーズの順():
    m = W.model(SAMPLE)
    assert [s["name"] for s in m["sheets"]] == ["要件定義", "基本設計", "実装（開発・単体テスト）", "テスト", "移行"]
    rows = m["sheets"][0]["rows"]
    assert rows[0]["level"] == 1 and all(r["L1"] == "要件定義" for r in rows)
    assert [r["level"] for r in rows[:9]] == [1, 2, 3, 4, 5, 5, 5, 5, 5]
    k = next(i for i, r in enumerate(rows) if r.get("L5") == W.ONE_ROW)   # L5 に分けない成果物は L4 の行の下に「一括」の 1 行
    assert rows[k]["L4"] == "会議体の一覧と議事録の様式" and rows[k]["level"] == 5
    assert rows[k - 1]["level"] == 4 and rows[k - 1]["L4"] == rows[k]["L4"] and not rows[k - 1].get("by")   # チームは L5 の行だけ
    assert m["first"] == D(2026, 10, 1) and m["last"] == D(2028, 1, 31)   # 月の初めから月の終わりまで
    assert set(m["areas"]) == {"アプリ", "インフラ", "共通"} and "発注元の情報システム部" in m["owners"]
    # 担当者（person）は作成と指摘の修正の作業に入り、レビューの作業には入らない（チームと担当者の 2 列。オーナー指摘 8f）
    jutyu = [r for r in rows if r.get("L4") == "業務要件定義書（受注の章）" and r["level"] == 5]
    assert {r["L5"]: r.get("person") for r in jutyu}["作成"] == "見本 太郎"
    assert all(not r.get("person") for r in jutyu if "レビュー" in r["L5"])
    review2 = [r["L5"] for r in m["sheets"][1]["rows"] if r.get("L4") == "基本設計書（請求の章）" and r["level"] == 5]
    assert review2[-2:] == ["客先レビュー（2 回目）", "客先指摘の修正（2 回目）"]


def test_Excel_は段を隠す書式_まとめの数式_遅延の数式_線表_集計とグラフ_休日を持つ(tmp_path):
    p = tmp_path / "wbs.xlsx"
    assert W.build(SAMPLE, p, "2026-12-20") == []
    wb = load_workbook(p)
    assert wb.sheetnames[:5] == ["要件定義", "基本設計", "実装（開発・単体テスト）", "テスト", "移行"]
    assert {"集計", "休日", "出典と生成"} <= set(wb.sheetnames)
    ws = wb["要件定義"]
    head = [ws.cell(row=W.HEAD, column=j).value for j in range(1, len(W.COLS) + 1)]
    assert head[2:8] == ["L1 フェーズ", "領域", "L2 作業範囲", "L3 タスク", "L4 成果物", "L5 作業"]
    assert head[8:16] == ["チーム", "担当者", "状況", "予定の開始", "予定の終了", "実績の開始", "実績の終了", "遅延（日）"]
    c = W.C
    f = W.FIRST
    L = W.L
    # L1 の行: 開始 = 最小・終了 = 最大・状況 = まとめ
    assert ws.cell(row=f, column=c["ps"]).value.startswith(f'=IF(COUNT({L("ps")}') and f"MIN({L('ps')}" in ws.cell(row=f, column=c["ps"]).value
    assert f"MAX({L('pe')}" in ws.cell(row=f, column=c["pe"]).value and f"COUNTIF({L('status')}" in ws.cell(row=f, column=c["status"]).value
    # 遅延は L5 の遅延の最大でなく、自分の予定の終了と実績の終了（無ければ L5 の最後の実績と今日）の差（試しの指摘 8b）
    sd = ws.cell(row=f, column=c["delay"]).value
    assert f"MAX({L('delay')}" not in sd and f"{L('pe')}{f}" in sd and f"{L('ae')}{f}" in sd and "TODAY()" in sd and W.NAME_MODE in sd
    # L5 の行: 値を持ち、遅延は数式（暦日・営業日の切り替え・今日）
    leaf = next(r for r in range(f, ws.max_row + 1) if ws.cell(row=r, column=c["level"]).value == 5)
    assert ws.cell(row=leaf, column=c["status"]).value in W.STATUSES
    dl = ws.cell(row=leaf, column=c["delay"]).value
    assert "NETWORKDAYS" in dl and "TODAY()" in dl and W.NAME_MODE in dl and W.NAME_HOLIDAYS in dl
    # 段の見せ方: L1〜L4 と領域に「上の行と同じなら白」（絞り込みで隠れた行は SUBTOTAL で見る）
    rules = [(str(cf.sqref), r) for cf in ws.conditional_formatting for r in cf.rules]
    hide = [r for rng, r in rules if rng.startswith(("C", "D", "E", "F", "G")) and r.dxf and r.dxf.font is not None
            and r.dxf.font.color is not None and r.dxf.font.color.rgb == "FFFFFFFF"]
    assert len(hide) == 5 and all("SUBTOTAL(103" in r.formula[0] for r in hide)
    # 線表: 上下 2 段（グラデーションの塗り）、土日・休日の網、今日
    grads = [r for _, r in rules if r.dxf and r.dxf.fill is not None and r.dxf.fill.tagname == "gradientFill"]
    assert len(grads) == 6 and all(r.stopIfTrue for r in grads)
    assert any("WEEKDAY(" in r.formula[0] for _, r in rules) and any("=TODAY()" in r.formula[0] for _, r in rules)
    # 線表の日付はこのフェーズの期間だけ（全シート共通にしない。試しの指摘 8a）: 始めは月曜、終わりは最後の日付の 2 週間後の日曜
    days = [ws.cell(row=W.HEAD, column=j).value.date() for j in range(W.G0, ws.max_column + 1)]
    sh = W.model(SAMPLE)["sheets"][0]
    ds = [r[k] for r in sh["rows"] if r["level"] == 5 for k in ("ps", "pe", "as", "ae") if r.get(k)] + [sh["start"], sh["end"]]
    assert days[0] == min(ds) - dt.timedelta(days=min(ds).weekday()) and days[0].weekday() == 0
    assert days[-1].weekday() == 6 and max(ds) + dt.timedelta(days=W.SHEET_MARGIN) <= days[-1] < max(ds) + dt.timedelta(days=W.SHEET_MARGIN + 7)
    assert len(days) < 488   # 全期間（2026-10-01〜2028-01-31）より短い
    from openpyxl.utils import get_column_letter
    assert ws.freeze_panes == f"{get_column_letter(W.G0)}{W.FIRST}" and ws.auto_filter.ref.startswith(f"A{W.HEAD}:{L('delay')}")
    # 文の列は折り返さず 1 行。L1〜L4 は狭い幅（線表を広く見せる。オーナー指摘 8d）
    for k in ("L1", "L2", "L3", "L4", "L5", "by", "person"):
        assert not ws.cell(row=f + 1, column=c[k]).alignment.wrap_text
    assert all(ws.column_dimensions[L(k)].width <= 9 for k in ("L1", "L2", "L3", "L4"))
    # 色の凡例（見出しの上の行。オーナー指摘 8e）
    lg = str(ws.cell(row=W.HEAD - 1, column=1).value)
    assert all(x in lg for x in ("予定", "実績", "予定の終了を過ぎた実績", "土日・休日", "今日"))
    # プルダウン（状況・領域）
    dvs = {dv.formula1 for dv in ws.data_validations.dataValidation}
    assert {"L_wbs_status", "L_wbs_area"} <= dvs
    # 集計: 数式で各シートを数え、グラフが 3 つ
    sm = wb["集計"]
    vals = [x for row in sm.iter_rows(values_only=True) for x in row if isinstance(x, str)]
    assert any("COUNTIFS('要件定義'!$B$" in x for x in vals) and any("_xlfn.MAXIFS(" in x for x in vals)
    assert len(sm._charts) == 3
    # 休日: 数え方（既定は暦日）と休日の一覧に名前を付ける
    hs = wb["休日"]
    assert hs["B4"].value == "暦日" and W.NAME_MODE in wb.defined_names and W.NAME_HOLIDAYS in wb.defined_names


def test_見本の_Excel_は崩れの検査で致命_0(tmp_path):
    p = tmp_path / "wbs.xlsx"
    W.build(SAMPLE, p, "2026-12-20")
    r = V.Rep(p, tmp_path)
    V.check_xlsx(p, r)
    assert [i for i in r.issues if i["level"] == "fatal"] == []


def test_検査_フェーズ_タスクが無い_日付が逆は_W1_担当_成果物が無い_状況と実績の食い違い_二重は_W2():
    plan = {"schedule": [{"wbs": "1", "task": "要件定義", "start": "2027-01-04", "end": "2027-03-31"},
                         {"wbs": "1.1", "task": "細かい作業", "start": "2027-01-04", "end": "2027-01-29"}],
            "wbs": {"items": [
                {"phase": "9", "area": "共通", "scope": "共通", "task": "知らないフェーズ", "deliverable": "X", "by": "A", "start": "2027-01-04", "end": "2027-01-08"},
                {"phase": "1", "area": "共通", "scope": "共通", "task": "逆", "deliverable": "Y", "by": "A", "start": "2027-02-10", "end": "2027-02-01"},
                {"phase": "1", "task": "抜け", "start": "2027-01-04", "end": "2027-04-30",
                 "steps": [{"step": "作成", "status": "完了"}, {"step": "内部レビュー", "actual_start": "2027-01-10", "actual_end": "2027-01-11"}]},
            ]}}
    out = W.check(plan)
    e = " ".join(m for lv, code, m in out if lv == "error" and code == "W1")
    w = " ".join(m for lv, code, m in out if lv == "warn" and code == "W2")
    assert "知らないフェーズ" in e and "「9」" in e and "逆" in e and "より後" in e
    assert "担当が空" in w and "L4 の成果物" in w and "完了だが、実績の終了が無い" in w
    assert "実績の終了があるのに、状況が「作業中」" not in w   # 状況を書かなければ実績から決める（完了）
    assert "期間" in w and "二重に持たない" in w
    assert W.check({"schedule": []}) == [] and W.check(SAMPLE) == []


PLAN = {"meta": {"title": "PJ 計画", "renders_to": [{"doc": "DOC-P01", "part": "1"}]},
        "schedule": SAMPLE["schedule"], "wbs": SAMPLE["wbs"]}


def make(tmp: pathlib.Path, plan: dict) -> pathlib.Path:
    (tmp / "project.yaml").write_text("project: {name: 試しの案件, business: main}\n", encoding="utf-8")
    (tmp / "docs").mkdir(parents=True, exist_ok=True)
    cat = (ROOT / "docs/documents.yaml").read_text(encoding="utf-8").replace("formats: [html, pptx, xlsx]", "formats: [html, docx, xlsx]")
    (tmp / "docs/documents.yaml").write_text(cat, encoding="utf-8")
    shutil.copy(ROOT / "docs/lists.yaml", tmp / "docs/lists.yaml")
    p = tmp / "docs/01-requirements/04-plan/plan.yaml"
    p.parent.mkdir(parents=True)
    p.write_text(yaml.safe_dump(plan, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return tmp


def test_render_は_wbs_があれば_DOC_P02_を作り_成果物一覧に載せ_check_で合う_PJ_計画書には詳細を出さない(tmp_path):
    root = make(tmp_path, PLAN)
    out = root / "deliverables"
    res = render.render(root, out, slides="plan")   # 日付は check と同じ決め方（原本の日付）
    files = dict(res["documents"])
    assert files["DOC-P02"] == ["10-pm/DOC-P02_WBS.xlsx"]
    assert not any("DOC-P02:" in w for w in res["warnings"]), res["warnings"]
    row = next(r for r in res["deliverables"] if r["id"] == "DOC-P02")
    assert row["status"] == "作成中" and row["name"] == "WBS"
    p01 = next(f for f in files["DOC-P01"] if f.endswith(".html"))
    html = (out / p01).read_text(encoding="utf-8")
    assert "会議体の一覧と議事録の様式" not in html   # 詳細な WBS は Excel だけ
    from docx import Document
    word = "\n".join(c.text for t in Document(out / next(f for f in files["DOC-P01"] if f.endswith(".docx"))).tables
                     for row in t.rows for c in row.cells)
    assert "会議体の一覧と議事録の様式" not in word
    assert render.check(root, out) == []


def test_render_は_wbs_が無ければ_DOC_P02_を作らず未着手(tmp_path):
    plan = {k: v for k, v in PLAN.items() if k != "wbs"}
    root = make(tmp_path, plan)
    res = render.render(root, root / "deliverables", today="2026-12-20", slides="plan")
    assert "DOC-P02" not in dict(res["documents"])
    assert next(r for r in res["deliverables"] if r["id"] == "DOC-P02")["status"] == "未着手"


def test_spec_check_は_wbs_を_W_で見て_領域と状況の値を一覧で見る(tmp_path):
    plan = dict(PLAN)
    plan["wbs"] = {"items": [{"phase": "1", "area": "その他", "scope": "共通", "task": "作業", "deliverable": "X",
                              "by": "A", "start": "2027-01-10", "end": "2027-01-05", "steps": [], "status": "済み"}]}
    root = make(tmp_path, plan)
    rep = spec_check.run(root, None, False)
    msgs = {(i["code"], i["level"]): i["msg"] for i in rep.items if i["code"] in ("W1", "W2", "L1")}
    assert ("W1", "error") in msgs and "より後" in msgs[("W1", "error")]
    l1 = " ".join(i["msg"] for i in rep.items if i["code"] == "L1")
    assert "その他" in l1 and "済み" in l1


def test_数式のセルは式の文字の長さで崩れと見ない(tmp_path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws["A1"] = "=IF(COUNT(K5:K20)=0,\"\",MIN(K5:K20))+IF(COUNT(K5:K20)=0,\"\",MIN(K5:K20))"
    ws["B1"] = "隣"
    ws.column_dimensions["A"].width = 6
    p = tmp_path / "f.xlsx"
    wb.save(p)
    r = V.Rep(p, tmp_path)
    V.check_xlsx(p, r)
    assert not [i for i in r.issues if i["code"] == "E1"]
    ws["A1"] = "とても長い文字で列の幅に入らない値"
    wb.save(p)
    r = V.Rep(p, tmp_path)
    V.check_xlsx(p, r)
    assert [i for i in r.issues if i["code"] == "E1" and i["level"] == "fatal"]


def test_見本の原本は書き方の説明を持つ():
    text = (ROOT / "templates/sheets/sample-wbs.yaml").read_text(encoding="utf-8")
    assert "実在の案件の計画ではない" in text and textwrap.dedent(text).count("phase:") >= 20


def test_線表がフェーズの期間だけなので_端の短い月の札は短くし_隣に隠れない(tmp_path):
    plan = {"schedule": [{"wbs": "1", "task": "設計", "start": "2027-05-31", "end": "2027-06-30"}],
            "wbs": {"items": [{"phase": "1", "area": "共通", "scope": "共通", "task": "設計書の作成", "deliverable": "基本設計書",
                               "by": "設計チーム", "start": "2027-05-31", "end": "2027-06-30"}]}}
    p = tmp_path / "wbs.xlsx"
    assert W.build(plan, p, "2026-12-20") == []
    ws = load_workbook(p)["設計"]
    first = ws.cell(row=W.HEAD, column=W.G0).value.date()
    assert first == D(2027, 5, 31)                                    # 始まりの週の月曜から
    assert ws.cell(row=W.HEAD - 2, column=W.G0).value in ("5月", None)   # 1 日しかない 5 月は「2027年5月」が入らない
    r = V.Rep(p, tmp_path)
    V.check_xlsx(p, r)
    assert [i for i in r.issues if i["level"] == "fatal"] == []
