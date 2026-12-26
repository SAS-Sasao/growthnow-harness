"""test_sheet — 総合テストの観点表（DOC-T02）の Excel（オーナー 2026-12-20）。

要件定義で作る総合テスト計画の観点の一覧。1 行 = 1 つの観点。要件（業務要件・非機能要件）の名前を主に、ID は右の細い列に置く。
中身は全体テスト計画の原本（test-plan.yaml の system_test.viewpoints）から作り、新しい事実は足さない（tools/plan_docs.py）。

- 観点: No・要件の種類・要件・確かめる観点・確かめ方・合否の基準・段・使うデータ・結果（空欄。総合テストで書く）・要件の ID
- 要件ごとの数: 業務要件・非機能要件ごとの要件の数・観点の数・観点の無い要件（spec_check の Z2 と同じ数え方）

体裁は templates/style.yaml（doc_style）。見出しの行を固定し、絞り込み（オートフィルタ）を付ける。

使い方（render.py から呼ぶ）:
  test_sheet.build(data, path, today, lay, lists) -> list[str]（警告。観点が無ければ作らず理由を返す）
"""
from __future__ import annotations

import pathlib

import diagrams as DG
import plan_docs as PD
import req_sheet as RS

VP_COLS = [("No", 5, "text"), ("要件の種類", 11, "text"), ("要件", 34, "text"), ("確かめる観点", 44, "text"), ("確かめ方", 34, "text"),
           ("合否の基準", 38, "text"), ("段", 11, "text"), ("使うデータ", 22, "text"), ("結果", 10, "text"), ("要件の ID", 12, "id")]
SUM_COLS = [("要件の種類", 14, "text"), ("要件の数", 10, "text"), ("観点の数", 10, "text"), ("観点の無い要件", 70, "text")]
FALLBACK_LISTS = {"test_result": {"label": "テストの結果", "values": ["未実施", "合格", "不合格", "保留"]}}


def build(data: dict, path: pathlib.Path, today: str = "", lay: dict | None = None, lists: dict | None = None) -> list[str]:
    import render_forms
    from openpyxl import Workbook
    doc = data.get("test-plan") if isinstance(data.get("test-plan"), dict) else {}
    rows = PD.viewpoint_rows(doc, data)
    if not rows:
        return ["総合テストの観点表: 全体テスト計画に総合テストの観点（system_test.viewpoints）が無い（作らなかった）"]
    DG.set_people(data)
    lists = dict(lists or {})
    for k, v in FALLBACK_LISTS.items():
        lists.setdefault(k, v)
    wb = Workbook()
    RS.ST.excel_workbook(wb)
    warns: list[str] = []
    ws = wb.active
    ws.title = "総合テストの観点"
    body = [[r["_no"], r["_kind"], r["_req"], RS._txt(r["viewpoint"]), RS._txt(r["method"]), RS._txt(r["criteria"]), RS._txt(r["level"]),
             RS._txt(r["data"]), "", "\n".join(r["_ids"])] for r in rows]
    cov = PD.coverage(doc, data)
    miss = sum(len(m) for _, _, _, m in cov["kinds"])
    warns += RS._sheet(ws, VP_COLS, body, wb=wb, lists=lists, lists_cols={"結果": "test_result"}, freeze="D2",
                       note=f"総合テストの観点 {len(rows)} 件。1 行が 1 つの観点で、合否の基準を満たせばその観点を合格とする。"
                            "「結果」の列は総合テストで書く（プルダウン）。右の列の要件の ID で、業務要件定義書・システム要件定義書の行とつなぐ。"
                            + (f"観点の無い要件が {miss} 件ある（「要件ごとの数」のシート）。" if miss else ""))
    idx = PD.req_index(data)
    srows = [[k, f"{n} 件", f"{p} 件", "\n".join(f"{idx[i]['name']}（{i}）" for i in m) or "無し"] for k, n, p, m in cov["kinds"]]
    warns += RS._sheet(wb.create_sheet("要件ごとの数"), SUM_COLS, srows, wb=wb,
                       note="数える要件は、システムでやる業務要件（業務要件の範囲に「システム」があるもの）と、非機能要件の全件。"
                            "観点の無い要件は、観点を足すか、確かめない理由を全体テスト計画の総合テスト計画の方針に書く。")
    render_forms.source_sheet(wb, "この文書の元になる資料は、全体テスト計画の総合テスト計画（観点）と、業務要件・非機能要件である。", {"date": today})
    render_forms.finish_book(wb, lay or {})
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    wb.save(path)
    render_forms.fix_zip(path, render_forms.stamp(today))
    return warns
