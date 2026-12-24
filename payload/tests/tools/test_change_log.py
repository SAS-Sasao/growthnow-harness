"""変更管理台帳（DOC-P18。tools/change_log.py。管理の台帳の設計 2026-12-24 の 2 章）。"""
import datetime as dt
import pathlib
import sys

import yaml
from openpyxl import load_workbook

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import change_log as CL
import deliverable_paths as DP
import pj_manage as PM
import review_sheet as RS

TODAY = dt.date(2026, 12, 24)
CATALOG = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
DOC = next(d for d in CATALOG["documents"] if d["id"] == "DOC-P18")


def make(tmp: pathlib.Path, changes: str | None = None, inquiries: str | None = None) -> pathlib.Path:
    (tmp / "docs").mkdir(parents=True, exist_ok=True)
    (tmp / "docs/documents.yaml").write_text((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    for rel, body in ((CL.FILE, changes), (CL.INQUIRIES, inquiries)):
        if body is not None:
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp / rel).write_text(body, encoding="utf-8")
    return tmp


def ledger_with(root: pathlib.Path, rows: list[dict]) -> None:
    folder = root / DP.OUT / DP.REVIEW_DIR / DP.REVIEW_LEDGERS
    folder.mkdir(parents=True, exist_ok=True)
    d = {"id": "DOC-R01", "name": "業務要件定義書"}
    p = folder / RS.file_name(d)
    RS.build(p, d, [("情シス", "情報システム部")], None, "2026-12-20", {"情シス": RS.CUSTOMER})
    wb = load_workbook(p)
    ws = wb["指摘"]
    for i, row in enumerate(rows):
        for k, v in row.items():
            ws.cell(row=RS.FIRST + i, column=RS.C[k], value=v)
    wb.save(p)


WANT = {"no": 2, "round": 1, "where": "4 章", "category": "要望", "severity": "中", "what": "返品の受付を画面から行いたい",
        "by": "情シス", "raised": dt.date(2026, 12, 14), "status": "未着手"}
INQ = """items:
- id: INQ-005
  question: 返品の締め日はいつか
  status: 回答済
  scope_change: true
  answer: {source: メール, text: 返品は月の途中でも締めたい, answered_on: '2026-12-15', by: SH-06}
- id: INQ-006
  question: 画面の色はどうするか
  status: 回答済
"""


def codes(res):
    return {c for _, c, _ in res}


def test_指摘の要望と範囲を変える問合せから起票の案を出して足し_番号を書き戻す(tmp_path):
    root = make(tmp_path, inquiries=INQ)
    ledger_with(root, [WANT, {**WANT, "no": 1, "category": "誤り・不足"}])
    assert "CH7" in codes(CL.check_items(root, TODAY))
    rows = CL.draft(root, True, TODAY)
    assert [r["id"] for r in rows] == ["CR-001", "CR-002"]
    got = CL.load(root)
    assert got[0]["source"] == "業務要件定義書の指摘（第 1 回 No 2）" and got[0]["requested_by"] == "情シス"
    assert got[0]["impact"]["documents"] == ["DOC-R01"] and got[0]["decision"] == ""   # 判断は人がする
    assert got[1]["source"] == "問合せ INQ-005" and got[1]["content"] == "返品は月の途中でも締めたい"
    q = yaml.safe_load((root / CL.INQUIRIES).read_text(encoding="utf-8"))["items"]
    assert q[0]["cr"] == "CR-002" and "cr" not in q[1]
    assert CL.draft(root, True, TODAY) == [] and len(CL.load(root)) == 2   # 二度目は足さない
    assert "CH7" not in codes(CL.check_items(root, TODAY))


def test_指摘表に書いた番号が台帳に無ければ_その番号で起こす(tmp_path):
    root = make(tmp_path)
    ledger_with(root, [{**WANT, "answer": "CR-007 として起票した"}])
    assert [r["id"] for r in CL.draft(root, False, TODAY)] == ["CR-007"]
    assert not (root / CL.FILE).exists()   # --apply が無ければ書かない


def test_確認は記入の欠けと値の誤りと判断の記録の欠けを知らせる(tmp_path):
    root = make(tmp_path, changes="""items:
- {id: CR-001, raised_on: '2026-12-01', requested_by: 情シス, title: 返品, reason: 業務の変更, kind: 追加}
- {id: CR-001, raised_on: '2026-12-20', requested_by: 情シス, title: 帳票, reason: r, kind: 改造, decision: 承認}
- {id: CR-3, title: 締め, fixed_version: '1.1'}
""")
    res = CL.check_items(root, TODAY)
    assert {"CH1", "CH2", "CH3", "CH4", "CH5", "CH6"} <= codes(res)
    msgs = " ".join(m for _, _, m in res)
    assert "23 日" in msgs and "判断者・判断日・会議体" in msgs
    assert "影響・日程の影響の有無・費用の影響の有無・基準にした版・契約の扱い・契約の変更の要否" in msgs
    assert "受託側と発注元の承認（人と日）が無い" in msgs and "優先度が無い" in msgs
    assert any(lv == "error" for lv, _, _ in res)


OK = {"priority": "高", "baseline": "要件定義書 1.0", "decision": "承認", "decided_by": "情シス", "decided_on": "2026-12-20",
      "meeting": "定例会", "impact": {"documents": ["DOC-R01"], "schedule_effect": "無", "cost_effect": "有", "cost_amount": 300000},
      "contract": "追加費用", "contract_change": "要", "raised_on": "2026-12-16", "requested_by": "情シス", "reason": "r", "kind": "追加"}
BOTH = {"approved_vendor_by": "開発側の PM", "approved_vendor_on": "2026-12-20", "approved_client_by": "情シス", "approved_client_on": "2026-12-21"}


def test_双方の承認と変更契約の締結の前に版に反映すればエラー(tmp_path):
    items = [{**OK, "id": "CR-001", "title": "a", "fixed_version": "1.1"},
             {**OK, **BOTH, "id": "CR-002", "title": "b", "fixed_version": "1.1"},
             {**OK, **BOTH, "id": "CR-003", "title": "c", "fixed_version": "1.1", "contract_signed_on": "2026-12-22"},
             {**OK, **BOTH, "id": "CR-004", "title": "d", "impact": {"cost_effect": "有", "schedule_effect": "多分"}, "priority": "急ぎ"}]
    res = CL.check_items(make(tmp_path, changes=yaml.safe_dump({"items": items}, allow_unicode=True)), TODAY)
    errs = [m for lv, c, m in res if lv == "error" and c == "CH8"]
    assert len(errs) == 2 and "CR-001: 双方の承認が無いのに" in errs[0] and "CR-002: 契約の変更が要るのに" in errs[1]
    assert not [m for _, _, m in res if m.startswith("CR-003")]
    four = " ".join(m for _, _, m in res if m.startswith("CR-004"))
    assert "費用の額" in four and "「急ぎ」は選べる値" in four and "「多分」は選べる値" in four


def test_Excel_は_ID_でなく名前で出し_選ぶ欄とまとめを持つ(tmp_path):
    root = make(tmp_path)
    (root / "docs/01-requirements/02-business").mkdir(parents=True)
    (root / "docs/01-requirements/02-business/stakeholders.yaml").write_text(
        "items:\n- {id: SH-06, role: 情報システム部, abbr: 情シス}\n", encoding="utf-8")
    data = {"changes": {"items": [
        {"id": "CR-001", "raised_on": "2026-12-16", "requested_by": "SH-06", "title": "返品の画面", "kind": "追加", "priority": "高",
         "baseline": "要件定義書 1.0", "impact": {"documents": ["DOC-R01"], "effort_days": 3, "schedule_effect": "無",
                                              "cost_effect": "有", "cost_amount": 300000, "quality": "試験の追加"},
         "decision": "承認", "contract": "追加費用", "contract_change": "要", **BOTH},
        {"id": "CR-002", "raised_on": "2026-12-18", "requested_by": "情シス", "title": "帳票の列"}]}}
    out = tmp_path / "cr.xlsx"
    assert CL.build(data, DOC, out, "2026-12-24", "v1", "試し", root=root) == []
    wb = load_workbook(out)
    ws = wb["1.変更の一覧"]
    row = next(r for r in ws.iter_rows(values_only=True) if r[0] == "CR-001")
    assert row[2] == "情シス" and row[3] == "高" and row[7] == "要件定義書 1.0"
    assert len(ws.data_validations.dataValidation) == 3 or len(ws.data_validations.dataValidation) == 4
    im = wb["2.影響と承認"]
    r1 = next(r for r in im.iter_rows(values_only=True) if r[0] == "CR-001")
    assert r1[1] == "業務要件定義書" and r1[3] == "無" and "300,000 円" in r1[4] and r1[5] == "試験の追加"
    assert "開発側の PM" in r1[7] and "情シス" in r1[8] and r1[9] == "追加費用" and r1[10] == "要"
    blank = next(r for r in ws.iter_rows() if r[0].value == "CR-002")   # 判断の前の行は色を付ける
    assert blank[0].fill.fgColor.rgb != next(r for r in ws.iter_rows() if r[0].value == "CR-001")[0].fill.fgColor.rgb
    total = {r[0]: r for r in wb["3.判断ごとのまとめ"].iter_rows(values_only=True) if r[0] in ("承認", "判断の前")}
    assert total["承認"][1:4] == (1, 1, 300000) and total["判断の前"][1] == 1
    # 変更の影響の工数（人日）は台帳に持ち、発注元が承認する（2026-12-24 オーナー承認）
    heads = [str(c.value).replace("\n", "") for c in im[4] if c.value]
    assert heads[2] == "影響の工数（人日）" and r1[2] == 3
    sm = wb["3.判断ごとのまとめ"]
    sh = [str(c.value).replace("\n", "") for c in sm[4] if c.value]
    assert sh[-1] == "影響の工数の合計（人日）"
    assert next(r for r in sm.iter_rows(values_only=True) if r[0] == "承認")[4] == 3
    assert not [p for p in tmp_path.iterdir() if "社内" in p.name]
    assert CL.build({}, DOC, tmp_path / "x.xlsx") and not (tmp_path / "x.xlsx").exists()


def test_PJ_計画書の変更管理の節は台帳と流れと判断者と契約の扱いで_前の書き方の台帳も出す():
    plan = {"management": {}, "meetings": [{"name": "定例会"}, {"name": "ステアリング会議"}]}
    tables = {p[1][0]: p for p in PM.section_parts("issue_change", plan) if p[0] == "table"}
    heads = [p[1] for p in PM.section_parts("issue_change", plan) if p[0] == "h"]
    assert heads == ["台帳", "依頼から反映まで", "判断者と会議体", "契約の扱い"] and tables
    text = str(PM.section_parts("issue_change", plan))
    for word in ("変更管理台帳（Excel）", "DOC-P18", "追加費用", "ステアリング会議", "影響の調査"):
        assert word in text, word
    assert [r["step"] for r in PM.section_rows("issue_change", "flow", plan)] == ["起票", "影響の調査", "判断", "反映", "完了"]
    old = {"management": {"issue_change": {"ledger": "共有の場の台帳", "policy": "残す"}}}
    text = str(PM.section_parts("issue_change", old))
    assert "共有の場の台帳" in text and "変更管理台帳（Excel）" in text


def test_変更管理の流れの図は_HTML_とスライドで描ける():
    import diagrams as dg
    import render_slides as SL
    svg = dg.fig_change_flow({"plan": {"management": {}}}, doc_id="DOC-P01")
    assert "変更管理の流れ" in svg and "変更管理台帳" in svg and "fig-change-flow" in svg
    assert SL.mflow_need({"management": {}}, "issue_change", SL.Inches(12), 14) > 0


def test_PJ_計画書の台帳の列は_Excel_と同じで_原本に書いた前の列に負けない():
    cols = [c[0] for c in CL.COLS] + [c[0] for c in CL.IMPACT_COLS[1:]]
    old = {"management": {"issue_change": {"ledger": {"where": "共有の場", "columns": ["番号", "影響（工数・日程・費用）"]}}}}
    lg = PM.mgmt_conf("issue_change", old)["ledger"]
    assert lg["columns"] == cols and lg["where"] == "共有の場"
    assert PM.FINDING_COLUMNS == [c[1] for c in RS.COLS] and "工数" not in "".join(PM.FINDING_HEADER)
