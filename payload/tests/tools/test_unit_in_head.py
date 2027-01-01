"""表の列の升が全部同じ単位を持つときは、単位を列名に書き、升は数だけにする（費用の表の決まりを、ほかの表にも当てる）。

数でない値（—・無し・まだ無い・TBD）の升は今の文のまま。名前と人数が混ざる列のように、単位が升ごとに違う列は升に書く。
"""
import copy
import html as html_
import re

import pytest

import mig_books as MB
import mig_design as MD
import org_layout
import pj_manage as pm
import plan_docs as pd
from test_mig_books import model
from test_mig_design import DESIGN, data
from test_plan_docs import REQS, TEST


def _table(rows):
    return "<table>" + "".join("<tr>" + "".join(f"<td>{v}</td>" for v in r.values()) + "</tr>" for r in rows) + "</table>"


def _heads(text: str) -> list[str]:
    return [re.sub(r"<[^>]+>", "", h) for h in re.findall(r"<th[^>]*>(.*?)</th>", text, re.S)]


def test_決定の要約の件数は_列名に件を書き升は数だけ():
    dec = {"items": [{"id": "DC-001", "decision": "日程を決める", "area": "日程", "affects": ["ES-01"]},
                     {"id": "DC-002", "decision": "機能を決める", "area": "機能", "affects": ["FN-001", "FN-002"]}]}
    tables = [(p[1], p[2]) for p in pm.decision_summary_parts(dec) if p[0] == "table"]
    (areas, counts), (head, rows) = tables
    assert areas == ["日程（件）", "機能（件）"] and counts == [["1", "1"]]
    assert head[3] == "影響する数（件）" and [str(r[3]) for r in rows] == ["2", "1"]


def test_総合テストの要件ごとの数は_列名に件を書き升は数だけ(tmp_path):
    text = pd.section_html("test", TEST, html_.escape, _table, data=REQS)
    assert "要件の数（件）" in str(pd.KINDS) and "観点の数（件）" in str(pd.KINDS) and " 件</td>" not in text
    openpyxl = pytest.importorskip("openpyxl")
    import test_sheet
    p = tmp_path / "t11.xlsx"
    test_sheet.build({"test-plan": copy.deepcopy(TEST), **REQS}, p, "2026-12-20")
    rows = [[c.value for c in r] for r in openpyxl.load_workbook(p)["要件ごとの数"].iter_rows()]
    at = next(i for i, r in enumerate(rows) if "要件の数（件）" in r)
    n, m = rows[at].index("要件の数（件）"), rows[at].index("観点の数（件）")
    body = [r for r in rows[at + 1:] if r[n] is not None]
    assert body and all(isinstance(r[n], int) and isinstance(r[m], int) for r in body), body


def test_移行のエンティティの対応は_列名に単位を書き升は数だけ():
    heads = [lab for s in MD.SECTIONS for t in s["tables"] if t[0] == "_md_entities" for _, lab in t[2]]
    assert "対応表の行数（行）" in heads and "対応しない項目の数（項目）" in heads
    for r in MD.derived("_md_entities", DESIGN, data()):
        assert re.fullmatch(r"\d+|まだ無い", r["_rows"]) and re.fullmatch(r"\d+|無し|未確認.*", r["_unmapped"]), r


def test_覆っていない行の率は_列名に割合の単位を書く():
    m = model()
    m.y["req:legacy-assets"] = {"items": [{"id": "LA-001", "name": "受注の画面"}]}
    m.y["req:legacy-coverage"] = {"items": [{"asset": "LA-001", "name": "受注の画面", "total": 10, "covered": 8, "uncovered_rate": 20}]}
    cols, rows, _ = MB.view_rows(m, "legacy_uncovered")
    assert cols[1][0] == "覆っていない行の率（%）" and rows[0][1] == "20"


def test_組の表は_全部が人数なら列名を人数にし升は数だけ():
    head, rows = org_layout.org_detail_table([["発注元", "営業", "80 人", "営業本部", "—"], ["発注元", "経理", "8 人", "経理", "—"]])
    assert head == ["側", "組", "人数（人）", "部署", "役割"] and [r[2] for r in rows] == ["80", "8"]
    mixed = [["発注元", "営業", "80 人", "営業本部", "—"], ["発注元", "経理", "佐藤", "経理", "—"]]
    assert org_layout.org_detail_table(mixed) == (["側", "組", "名前か人数", "部署", "役割"], mixed)
