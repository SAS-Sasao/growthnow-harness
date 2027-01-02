"""WBS の Excel（DOC-P02。tools/wbs_sheet.py）: L1〜L6 の段・作業（L6）の自動の展開・まとめの数式・遅延・線表・集計・休日と、
render・spec_check・visual_check とのつながり。見本の原本は templates/sheets/sample-wbs.yaml。"""
import datetime as dt
import pathlib
import re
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


def test_作業の段_L6_は省くと既定の_5_つを期間の比で割り振り_空の並びは一括_書けばその並び():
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


def test_行は_L1_から_L6_の段で_WBS_番号を持ち_シートはフェーズの順():
    m = W.model(SAMPLE)
    # L1 はフェーズの原本の単位（テストは内部結合・外部結合・総合・受入に分ける。オーナー 2026-12-25）
    assert [s["name"] for s in m["sheets"]] == ["要件定義", "基本設計", "実装（開発・単体テスト）", "内部結合テスト", "外部結合テスト",
                                                "総合テスト", "受入テスト", "移行"]
    rows = m["sheets"][0]["rows"]
    assert rows[0]["level"] == 1 and all(r["L1"] == "要件定義" for r in rows)
    assert [r["level"] for r in rows[:11]] == [1, 2, 3, 4, 5, 6, 6, 6, 6, 6, 4]
    assert [rows[4][f"L{i + 1}"] for i in range(5)] == ["要件定義", "共通", "共通", "PJ の計画", "DOC-P01 PJ 計画書"]
    # WBS 番号は目次と同じ形（L1 は大日程の番号）。会議で指す番号（オーナー指摘 8g）
    assert [r["wbs"] for r in rows[:7]] == ["1", "1-1", "1-1-1", "1-1-1-1", "1-1-1-1-1", "1-1-1-1-1-1", "1-1-1-1-1-2"]
    assert len({r["wbs"] for r in rows}) == len(rows) and m["sheets"][1]["rows"][0]["wbs"] == "2"
    k = next(i for i, r in enumerate(rows) if r.get("L6") == W.ONE_ROW)   # 作業に分けない成果物は L5 の行の下に「一括」の 1 行
    assert rows[k]["L5"] == "会議体の一覧と議事録の様式" and rows[k]["level"] == 6
    assert rows[k - 1]["level"] == 5 and rows[k - 1]["L5"] == rows[k]["L5"] and not rows[k - 1].get("by")   # 担当は L6 の行だけ
    # 日付と状況を持つのは L1（まとめの数式）と L6 だけ（指摘 138 c）
    assert all(not any(r.get(k) for k in ("status", "ps", "pe", "as", "ae")) for r in rows if r["level"] < 6)
    assert m["first"] == D(2026, 10, 1) and m["last"] == D(2028, 1, 31)   # 月の初めから月の終わりまで
    assert set(m["areas"]) == {"アプリ", "インフラ", "共通"}
    assert "発注元の情報システム部" in m["owners"]
    # by はチーム、person は担当者（作成と指摘の修正に入り、レビューには入らない）。by が無ければ体制から担当者の所属を引く（8f）
    jutyu = {r["L6"]: (r["by"], r.get("person")) for r in rows if r.get("L5") == "DOC-R01 業務要件定義書（1〜2 章）" and r["level"] == 6}
    assert jutyu["作成"] == ("業務の SE 1", "見本 太郎") and jutyu["内部レビュー"] == ("アーキテクト", None)
    inq = [r for r in rows if r.get("L5", "").endswith(" 問合せ一覧") and r["level"] == 6]
    assert [(r["by"], r["person"]) for r in inq] == [("開発側の PMO", "見本 次郎")]
    assert "見本 太郎" in m["people"]
    review2 = [r["L6"] for r in m["sheets"][1]["rows"] if r.get("L5") == "請求の機能・画面の設計書" and r["level"] == 6]
    assert review2[-2:] == ["客先レビュー（2 回目）", "客先指摘の修正（2 回目）"]


def test_チームは_by_無ければ体制から担当者の所属_引けなければ空で_W2():
    plan = {"schedule": [{"wbs": "1", "task": "設計"}], "team": [{"role": "設計チーム", "who": ["佐藤"]}],
            "wbs": {"reviewer": "アーキテクト", "approver": "発注元", "items": [
                {"phase": "1", "area": "共通", "scope": "共通", "task": "設計", "deliverable": "設計書", "person": "佐藤",
                 "start": "2027-04-01", "end": "2027-04-30"},
                {"phase": "1", "area": "共通", "scope": "共通", "task": "移行", "deliverable": "移行計画書", "person": "鈴木",
                 "start": "2027-04-01", "end": "2027-04-30", "steps": []}]}}
    rows = W.model(plan)["sheets"][0]["rows"]
    leaves = {(r["L5"], r["L6"]): (r["by"], r["person"]) for r in rows if r["level"] == 6}
    assert leaves[("設計書", "作成")] == ("設計チーム", "佐藤") and leaves[("設計書", "内部レビュー")] == ("アーキテクト", None)
    migration = next(k for k in leaves if k[1] == W.ONE_ROW)   # 目録にある文書は「文書 ID と名前」で出る
    assert migration[0].startswith("DOC-") and migration[0].endswith(" 移行計画書") and leaves[migration] == (None, "鈴木")
    msgs = [x[2] for x in W.check(plan) if x[1] == "W2" and "担当が空" in x[2]]
    assert len(msgs) == 1 and "移行" in msgs[0] and "PJ の体制" in msgs[0]


def _sig(fill):
    """塗りの見分け（グラデーションは止めの色の並び、単色は色）。"""
    if fill is None:
        return None
    if fill.tagname == "gradientFill":
        return tuple(st.color.rgb for st in fill.stop)
    return (fill.fgColor.rgb if fill.fill_type == "solid" else fill.bgColor.rgb,)


def test_Excel_はグループ無し_領域の段_まとめの数式_遅延の数式と赤字_線表と凡例_番号の一覧_集計_休日を持つ(tmp_path):
    p = tmp_path / "wbs.xlsx"
    assert W.build(SAMPLE, p, "2026-12-20") == []
    wb = load_workbook(p)
    assert wb.sheetnames[:8] == ["要件定義", "基本設計", "実装（開発・単体テスト）", "内部結合テスト", "外部結合テスト", "総合テスト",
                                 "受入テスト", "移行"]   # L1 はフェーズの原本の単位（2026-12-25）
    assert {"WBS 番号の一覧", "集計", "休日", "出典と生成"} <= set(wb.sheetnames)
    ws = wb["要件定義"]
    head = [ws.cell(row=W.HEAD, column=j).value for j in range(1, len(W.COLS) + 1)]
    # 見える面に WBS 番号の列は無い（別紙の一覧。オーナー指摘 106）
    assert [h.replace("\n", "") for h in head] == ["L1", "L2領域", "L3", "L4", "L5成果物", "L6 作業", "チーム", "担当者", "状況",
                                                 "予定の開始", "予定の終了", "実績の開始", "実績の終了", "遅延（日）"]
    c, f, L = W.C, W.FIRST, W.L
    # 段・絞り込みの値・元の順は、遅延の右の隠した列。行と列のグループ（＋／−）は無い（106）
    for k, _, _ in W.HIDDEN:
        d = ws.column_dimensions[L(k)]
        assert d.hidden and not d.outline_level and d.width > 3
    assert not any(d.outline_level for d in ws.column_dimensions.values())
    assert not any(d.outline_level for d in ws.row_dimensions.values())
    # 領域の列は L4 と同じ狭い幅（106）
    assert ws.column_dimensions[L("L2")].width == ws.column_dimensions[L("L4")].width == 4.5
    assert ws.column_dimensions[L("status")].width == 10   # 「レビュー中」が入る幅。日付を 4 桁で出す分 11 → 10（backlog 340）
    assert c["level"] == c["delay"] + 1 and W.G0 == c["order"] + 1
    rows = W.model(SAMPLE)["sheets"][0]["rows"]
    assert [r["level"] for r in rows[:4]] == [1, 2, 3, 4]
    areas = [r["L2"] for r in rows if r["level"] == 2]
    assert len(areas) == len(set(areas)) >= 2   # 領域は L2 の段。変わる所だけ
    for i, row in enumerate(rows):
        r = f + i
        assert ws.cell(row=r, column=c["level"]).value == row["level"] and ws.cell(row=r, column=c["order"]).value == i + 1
        # L1〜L5 は、その段の行と下の全部の行に値（空欄にしない。オーナー指摘 108）。L6 は自分の行だけ
        filled = {k for k in ("L1", "L2", "L3", "L4", "L5", "L6") if ws.cell(row=r, column=c[k]).value not in (None, "")}
        assert filled == {k for k in W.PATH_KEYS if W.KEY_LEVEL[k] <= row["level"] and row.get(k)} | ({"L6"} if row["level"] == 6 else set())
        assert ws.cell(row=r, column=c["L1"]).value == "要件定義"
        # 行の背景: 段が下がるほど薄く、L5・L6 の行は L4 と同じ（指摘 138 e）。見える左の列の全部に付ける
        bg = W._fill(W.level_fill(row["level"])).fgColor.rgb
        assert {ws.cell(row=r, column=j).fill.fgColor.rgb for j in range(1, len(W.COLS) + 1)} == {bg}
        # 見える字（黒）は自分の段の列だけ。上の段の名前は字を行の背景の色に
        for k in W.PATH_KEYS:
            cell = ws.cell(row=r, column=c[k])
            if cell.value in (None, ""):
                continue
            own = k in W.OWN[row["level"]]
            assert (cell.font.color.rgb[-6:] == bg[-6:]) is (not own), (r, k)
        # 日付・状況・遅延は L1 と L6 の行だけ（指摘 138 c）
        dated = [ws.cell(row=r, column=c[k]).value for k in ("status", "ps", "pe", "as", "ae", "delay")]
        if row["level"] in (2, 3, 4, 5):
            assert dated == [None] * 6, r
        elif row["level"] == 1:
            assert str(dated[0]).startswith("=IF(COUNTIFS(")
    shades = [W._fill(k).fgColor.rgb for k in ("l1", "l2", "l3", "l4")]
    light = [sum(int(x[i:i + 2], 16) for i in (2, 4, 6)) for x in shades]
    assert light == sorted(light) and len(set(light)) == 4   # L1 が一番濃い
    # WBS 番号の一覧: 番号のある行を 1 行 1 件。シートと元の順でフェーズのシートの行とつながる
    nl = wb["WBS 番号の一覧"]
    nh = [x.value for x in nl[4]]
    assert nh == [label for _, label, _ in W.NUMBER_COLS]
    got = {(r[nh.index("シート")], r[nh.index("元の順")]): r for r in nl.iter_rows(min_row=5, values_only=True) if r[0]}
    for i, row in enumerate(rows):
        x = got[("要件定義", i + 1)]
        assert x[0] == row["wbs"] and x[nh.index("段")] == row["level"] and x[nh.index("L1 フェーズ")] == "要件定義"
        assert x[nh.index("L2 領域")] == row.get("L2") and x[nh.index("L5 成果物")] == row.get("L5")
    assert [x[0] for x in nl.iter_rows(min_row=5, max_row=7, values_only=True)] == ["1", "1-1", "1-1-1"]
    # L1 の行: 開始 = 最小・終了 = 最大・状況 = まとめ
    assert ws.cell(row=f, column=c["ps"]).value.startswith(f'=IF(COUNT({L("ps")}') and f"MIN({L('ps')}" in ws.cell(row=f, column=c["ps"]).value
    assert f"MAX({L('pe')}" in ws.cell(row=f, column=c["pe"]).value
    st = ws.cell(row=f, column=c["status"]).value   # 間の L2〜L5 は状況が空なので、段の列で作業（L6）だけを数える
    assert f"COUNTIFS({L('status')}" in st and f"{L('level')}{f + 1}:{L('level')}" in st and ",6)" in st
    # 遅延は L6 の遅延の最大でなく、自分の予定の終了と実績の終了（無ければ L6 の最後の実績と今日）の差（試しの指摘 8b）
    sd = ws.cell(row=f, column=c["delay"]).value
    assert f"MAX({L('delay')}" not in sd and f"{L('pe')}{f}" in sd and f"{L('ae')}{f}" in sd and "TODAY()" in sd and W.NAME_MODE in sd
    leaf = next(r for r in range(f, ws.max_row + 1) if ws.cell(row=r, column=c["level"]).value == 6)
    assert ws.cell(row=leaf, column=c["status"]).value in W.STATUSES
    dl = ws.cell(row=leaf, column=c["delay"]).value
    assert "NETWORKDAYS" in dl and "TODAY()" in dl and W.NAME_MODE in dl and W.NAME_HOLIDAYS in dl
    rules = [(str(cf.sqref), r) for cf in ws.conditional_formatting for r in cf.rules]
    # 条件付き書式: 上の行と同じで上の行が見えていれば行の背景の色（段ごと）、ほかは黒。並べ替え・絞り込みの後も効く（108）
    for k in W.PATH_KEYS:
        mine = [(r.formula[0], r.dxf.font.color.rgb, r.stopIfTrue) for rng, r in rules if rng == f"{L(k)}{f}:{L(k)}{f + len(rows) - 1 + W.SPARE}"]
        assert [x[1][-6:] for x in mine] == [W._fill(f"l{n}").fgColor.rgb[-6:] for n in (1, 2, 3, 4)] + [W._argb("ink")[-6:]]
        assert all(x[2] for x in mine) and f"SUBTOTAL(103,${L('order')}{f - 1})=1" in mine[0][0] and f"{L(k)}{f}={L(k)}{f - 1}" in mine[1][0]
    # 字を白にして隠す書式は L1〜L5 の列だけ（オーナー指摘 108。8d の「見える面を空に」はこれに置き換えた）
    path_cols = {W.L(k) for k in W.PATH_KEYS}
    assert all(rng.split(":")[0].rstrip("0123456789") in path_cols for rng, r in rules if r.dxf and r.dxf.font is not None
               and r.dxf.font.color is not None and r.dxf.font.color.rgb == "FFFFFFFF")
    # 遅延（日）が 1 以上は赤字・太字（全部の行。線表の「予定の終了を過ぎた実績」と同じ赤。8h）
    red = [r for rng, r in rules if rng.startswith(f"{L('delay')}{f}:") and ">=1" in r.formula[0]]
    ng = W._argb("ng")
    assert len(red) == 1 and red[0].dxf.font.color.rgb == ng and red[0].dxf.font.b
    # 線表: 上下 2 段（グラデーションの塗り）、土日・休日の網、今日。予定と実績は状況ごとの色（指摘 138 b）
    grads = [r for _, r in rules if r.dxf and r.dxf.fill is not None and r.dxf.fill.tagname == "gradientFill"]
    assert len(grads) == 3 + 3 * len(W.STATUSES) and all(r.stopIfTrue for r in grads)
    assert ng in {st.color.rgb for r in grads for st in r.dxf.fill.stop}
    actual = [W._fill(f"act{i}").stop[-1].color.rgb for i in range(len(W.STATUSES))]
    planned = [W._fill(f"plan{i}").stop[0].color.rgb for i in range(len(W.STATUSES))]
    assert len(set(actual)) == len(W.STATUSES) == len(set(planned)) and ng not in actual
    assert all(sum(int(p[i:i + 2], 16) for i in (2, 4, 6)) > sum(int(a[i:i + 2], 16) for i in (2, 4, 6))
               for p, a in zip(planned, actual))   # 予定は淡い色、実績は濃い色
    for i, name in enumerate(W.STATUSES[1:], 1):
        mine = [r for _, r in rules if f'${L("status")}{f}="{name}"' in r.formula[0] and r.dxf.fill.tagname == "gradientFill"]
        assert [_sig(r.dxf.fill) for r in mine] == [_sig(W._fill(f"{k}{i}")) for k in ("plan_act", "plan", "act")]
    assert any("WEEKDAY(" in r.formula[0] for _, r in rules) and any("=TODAY()" in r.formula[0] for _, r in rules)
    # 色の凡例: 1 行 1 組（左に組の名前、右に色で塗った札）。本体の書式と同じ色の定義から作る（指摘 138 a・8e）
    texts = {ws.cell(row=r, column=j).value: (r, j) for r in range(3, W.HEAD) for j in range(1, len(W.COLS) + 1)
             if isinstance(ws.cell(row=r, column=j).value, str)}
    used = {_sig(r.dxf.fill) for _, r in rules if r.dxf and r.dxf.fill is not None}
    for n, (group, items) in enumerate(W.LEGEND):
        assert texts[group] == (3 + n, 1)
        for key, label, color in items:
            r, j = texts[label]
            sw = ws.cell(row=r, column=j)
            assert r == 3 + n and sw.font.color.rgb[-6:] == W.ST.color(color).lstrip("#")[-6:].upper()
            if key:
                assert _sig(sw.fill) == _sig(W._fill(key))
                if key.startswith("chip") and key[4:].isdigit():   # 状況の札は線表の実績の色
                    assert W._fill(key).fgColor.rgb in {x for sig in used for x in sig}
    assert set(texts) >= {*W.STATUSES, "L1 フェーズ", "L2 領域", "L3 作業範囲", "L4〜L6", "上段＝予定（淡）", "下段＝実績（濃）"}
    # 線表の日付はこのフェーズの期間だけ（全シート共通にしない。試しの指摘 8a）: 始めは月曜、終わりは最後の日付の 2 週間後の日曜
    days = [ws.cell(row=W.HEAD, column=j).value.date() for j in range(W.G0, ws.max_column + 1)]
    sh = W.model(SAMPLE)["sheets"][0]
    ds = [r[k] for r in sh["rows"] if r["level"] == 6 for k in ("ps", "pe", "as", "ae") if r.get(k)] + [sh["start"], sh["end"]]
    assert days[0] == min(ds) - dt.timedelta(days=min(ds).weekday()) and days[0].weekday() == 0
    assert days[-1].weekday() == 6 and max(ds) + dt.timedelta(days=W.SHEET_MARGIN) <= days[-1] < max(ds) + dt.timedelta(days=W.SHEET_MARGIN + 7)
    from openpyxl.utils import get_column_letter
    assert ws.freeze_panes == f"{get_column_letter(W.G0)}{W.FIRST}" and ws.auto_filter.ref.startswith(f"A{W.HEAD}:{L('order')}")
    assert ws.print_title_cols == f"$A:${L('order')}" or ws.print_title_cols == f"A:{L('order')}"
    # 文の列は折り返さず 1 行。L1〜L5 は狭い固定の幅（線表を広く見せる。オーナー指摘 8d）
    for k in ("L1", "L2", "L3", "L4", "L5", "L6", "by", "person"):
        assert not ws.cell(row=f + 1, column=c[k]).alignment.wrap_text
    assert all(ws.column_dimensions[L(k)].width <= 6.5 for k in ("L1", "L2", "L3", "L4", "L5"))
    # L6 の列は既定の作業の名前が入る幅。長い名前（2 回目）は縮めて、元の名前はコメントに
    assert W.L6_W <= ws.column_dimensions[L("L6")].width <= W.L6_W + 2
    ki = wb["基本設計"]
    two = [ki.cell(row=r, column=c["L6"]) for r in range(f, ki.max_row + 1) if ki.cell(row=r, column=c["L6"]).comment]
    assert [x.value for x in two] == ["客先レビュー 2", "客先指摘の修正 2"] and two[0].comment.text == "客先レビュー（2 回目）"
    # プルダウン（状況・領域）
    dvs = {dv.formula1 for dv in ws.data_validations.dataValidation}
    assert {"L_wbs_status", "L_wbs_area"} <= dvs
    # 集計: 数式で各シートを数え（段は非表示の列）、グラフが 3 つ。チーム別と担当者別。遅れは赤字
    sm = wb["集計"]
    vals = [x for row in sm.iter_rows(values_only=True) for x in row if isinstance(x, str)]
    assert any(f"COUNTIFS('要件定義'!${L('level')}$" in x for x in vals) and any("_xlfn.MAXIFS(" in x for x in vals)
    assert any(f"'要件定義'!${L('L2')}$" in x for x in vals) and any(f"'要件定義'!${L('person')}$" in x for x in vals)
    assert "チーム別の件数と遅れ" in vals and "担当者別の件数と遅れ" in vals and "見本 太郎" in vals
    assert len(sm._charts) == 3
    sred = [r for cf in sm.conditional_formatting for r in cf.rules if r.dxf and r.dxf.font is not None and r.dxf.font.color is not None
            and r.dxf.font.color.rgb == ng]
    assert len(sred) == 2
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
    assert "担当が空" in w and "L5 の成果物" in w and "完了だが、実績の終了が無い" in w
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
    shutil.copy(ROOT / "tests/tools/fixtures/lists.yaml", tmp / "docs/lists.yaml")   # 案件の一覧は読まない（同期しないので古いことがある）
    p = tmp / "docs/01-requirements/04-plan/plan.yaml"
    p.parent.mkdir(parents=True)
    p.write_text(yaml.safe_dump(plan, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return tmp


def test_render_は_wbs_があれば_DOC_P02_を作り_成果物一覧に載せ_check_で合う_PJ_計画書には詳細を出さない(tmp_path):
    root = make(tmp_path, PLAN)
    out = root / "deliverables"
    res = render.render(root, out, slides="plan")   # 日付は check と同じ決め方（原本の日付）
    files = dict(res["documents"])
    assert files["DOC-P02"] == ["10-PJ管理/DOC-P02_WBS/DOC-P02_WBS.xlsx"]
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
    # slides="plan" はスライドを作らないので、目録だけで作る成果物定義書（pptx だけ）は「無い」になる
    assert [d for d in render.check(root, out) if "DOC-X04" not in d] == []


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


def test_spec_check_は_Excel_に出す呼び名が_8_字を超えると_W3(tmp_path):
    plan = dict(PLAN)
    plan["wbs"] = {"items": [{"phase": "1", "area": "共通", "scope": "共通", "task": "作業", "deliverable": "X",
                              "by": "SH-21", "start": "2027-01-05", "end": "2027-01-10", "steps": []}]}
    root = make(tmp_path, plan)
    sh = root / "docs/01-requirements/02-business/stakeholders.yaml"
    sh.parent.mkdir(parents=True, exist_ok=True)
    sh.write_text("items:\n  - {id: SH-21, role: 営業, label: 預託在庫の補充を決める営業}\n", encoding="utf-8")
    rep = spec_check.run(root, None, False)
    w3 = [i["msg"] for i in rep.items if i["code"] == "W3"]
    assert len(w3) == 1 and "預託在庫の補充を決める営業" in w3[0] and "abbr" in w3[0]
    sh.write_text("items:\n  - {id: SH-21, role: 営業, label: 預託在庫の補充を決める営業, abbr: 預託の営業}\n", encoding="utf-8")
    assert not [i for i in spec_check.run(root, None, False).items if i["code"] == "W3"]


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


def test_見本の原本は要件定義の文書を章の範囲だけで分け_W10_を出さない():
    """見本は案件の原本を書くときの手本になる。前の見本は業務要件定義書の 3 章を業務ごとに 3 行に分けており、
    試しの案件はそれに倣って業務ごとの行（DOC-R01 が 5 行・DOC-R02 が 9 行）を書いていた（backlog 341）。"""
    assert [x for x in W.check_docs(SAMPLE, W.default_catalog(), None) if x[1] == "W10"] == []
    r01 = [it for it in SAMPLE["wbs"]["items"] if it.get("doc") == "DOC-R01"]
    assert 1 < len(r01) <= W.MAX_DOC_ROWS and all(it.get("parts") and "（" not in it["deliverable"] for it in r01)


def test_見本の原本は書き方の説明を持つ():
    text = (ROOT / "templates/sheets/sample-wbs.yaml").read_text(encoding="utf-8")
    assert "実在の案件の計画ではない" in text and textwrap.dedent(text).count("phase:") >= 20


def test_線表がフェーズの期間だけなので_端の短い月の札は短くし_隣に隠れない(tmp_path):
    plan = {"schedule": [{"wbs": "1", "task": "設計", "start": "2027-05-31", "end": "2027-06-30"}],
            "wbs": {"items": [{"phase": "1", "area": "共通", "scope": "共通", "task": "設計書の作成", "deliverable": "方式設計書",
                               "by": "設計チーム", "start": "2027-05-31", "end": "2027-06-30"}]}}
    p = tmp_path / "wbs.xlsx"
    assert W.build(plan, p, "2026-12-20") == []
    ws = load_workbook(p)["設計"]
    first = ws.cell(row=W.HEAD, column=W.G0).value.date()
    assert first == D(2027, 5, 31)                                    # 始まりの週の月曜から
    assert ws.cell(row=W.HEAD - 2, column=W.G0).value in ("2027/5", None)   # 1 日しかない 5 月は「2027年5月」が入らない（年は落とさない）
    r = V.Rep(p, tmp_path)
    V.check_xlsx(p, r)
    assert [i for i in r.issues if i["level"] == "fatal"] == []


def test_日付は全部のシートで西暦_4_桁の年を出し_字はほかの列と同じ_値は日付のまま(tmp_path):
    """backlog 340（オーナー 2026-12-24）: 年はシートごとに出たり出なかったりさせず、2027・2028 の形（2027/1/4）で出す。
    前は 1 つの年のシートが「m/d」＋見出し「（2027）」、年をまたぐシートが「27/11/1」で、シートごとに年の出方が違った。
    字の大きさはほかの列と同じで、足りない幅は、字の長さより広く取っている列（チーム・L6・担当者・L3）から回す。
    セルは日付の値のまま（文字にしない）なので、絞り込み・並べ替え・まとめの数式は前と同じに動く。"""
    p = tmp_path / "wbs.xlsx"
    W.build(SAMPLE, p, "2026-12-20")
    wb = load_workbook(p)
    c, f = W.C, W.FIRST
    date_cols = [c[k] for k in W.DATE_KEYS]
    seen = set()
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                v = cell.value
                is_date = isinstance(v, (dt.date, dt.datetime)) or (isinstance(v, str) and v.startswith("=") and ("MIN(" in v or "MAX(" in v)
                                                                       and cell.column in date_cols and cell.row >= f)
                if not is_date:
                    continue
                if cell.row == W.HEAD and cell.column >= W.G0 and ws.title in [s["name"] for s in W.model(SAMPLE)["sheets"]]:
                    continue   # 線表の日の行（「d」）。年は上の月の札に出す（下で見る）
                assert "yyyy" in cell.number_format, (ws.title, cell.coordinate, cell.number_format)
                seen.add(ws.title)
    phases = [s["name"] for s in W.model(SAMPLE)["sheets"]]
    assert set(phases) <= seen   # 年をまたぐ要件定義（2026〜2027）も、1 つの年の基本設計も
    for name in phases:
        ws = wb[name]
        assert all("（20" not in str(ws.cell(row=W.HEAD, column=c[k]).value) for k in W.DATE_KEYS)   # 見出しには年を付けない
        assert ws.cell(row=W.HEAD, column=c["ps"]).value == "予定の\n開始"
        for k in W.DATE_KEYS:
            assert ws.column_dimensions[W.L(k)].width == W.DATE_W
            assert ws.cell(row=f, column=c[k]).font.sz == W.DATE_PT == ws.cell(row=f, column=c["L6"]).font.sz   # 日付の字はほかの列と同じ大きさ
        months = [ws.cell(row=W.HEAD - 2, column=j).value for j in range(W.G0, ws.max_column + 1)]
        assert [x for x in months if x] and all(re.fullmatch(r"\d{4}(年\d{1,2}月|/\d{1,2})", x) for x in months if x), months
    for name in phases:   # L6 の日付は日付の値（文字にしない）、L1 はまとめの数式のまま
        ws = wb[name]
        for r in range(f, ws.max_row + 1):
            lv = ws.cell(row=r, column=c["level"]).value
            for k in W.DATE_KEYS:
                v = ws.cell(row=r, column=c[k]).value
                if lv == 6:
                    assert v is None or isinstance(v, dt.datetime), (name, r, k, v)
                elif lv == 1 and k in ("ps", "pe"):
                    assert str(v).startswith("=") and ("MIN(" if k == "ps" else "MAX(") in str(v), (name, r, k, v)
    # 集計のグラフの軸も年を出す
    from openpyxl.chart import LineChart
    lines = [ch for ws in wb.worksheets for ch in ws._charts if isinstance(ch, LineChart)]   # 日の軸のグラフ（残りの作業の推移）
    assert lines and all(getattr(ch.x_axis.number_format, "formatCode", ch.x_axis.number_format) == W.DATE_FMT for ch in lines)   # 表と同じ「2027/1/4」



def test_チームと担当者は短い呼び名_元の呼び名はコメント_長い呼び名は_W3(tmp_path):
    import people
    import render_forms
    keep = render_forms.PEOPLE
    try:
        render_forms.PEOPLE = people.People([
            {"id": "SH-01", "role": "開発側の要件定義チーム（業務の SE 4 名）", "label": "開発側の要件定義チーム", "abbr": "要件定義チーム"},
            {"id": "SH-02", "role": "預託在庫の補充を決める営業", "label": "預託在庫の補充を決める営業"}])
        plan = {"schedule": [{"wbs": "1", "task": "設計"}],
                "wbs": {"reviewer": "SH-02", "approver": "SH-02", "items": [
                    {"phase": "1", "area": "共通", "scope": "共通", "task": "設計", "deliverable": "設計書", "by": "SH-01",
                     "start": "2027-04-01", "end": "2027-04-30"}]}}
        p = tmp_path / "wbs.xlsx"
        W.build(plan, p, "2026-12-20", who=render_forms.flat_abbr, team=render_forms.flat_abbr, full=render_forms.flat)
        ws = load_workbook(p)["設計"]
        cells = {ws.cell(row=r, column=W.C["L6"]).value: ws.cell(row=r, column=W.C["by"]) for r in range(W.FIRST, ws.max_row + 1)
                 if ws.cell(row=r, column=W.C["level"]).value == 6}
        assert cells["作成"].value == "要件定義チーム" and cells["作成"].comment.text == "開発側の要件定義チーム（業務の SE 4 名）"
        assert cells["内部レビュー"].value == "預託在庫の補充を決める営業"
        longs = W.long_names(plan, render_forms.flat_abbr, render_forms.flat_abbr)
        assert longs == [("SH-02", "預託在庫の補充を決める営業")]
    finally:
        render_forms.PEOPLE = keep


def test_L1_L5_の名前が右の空いた列に入りきらなければ_L6_の列を広げ_W4(tmp_path):
    """リードの判断 2026-12-20（70-r）。L2〜L5 の行は日付を持たないので、名前は遅延の列まではみ出せる（指摘 138 c）。"""
    long = "システムが止まったとき、決めた代わりの手段で受注・出荷指示・消費の報告・回収の一覧・返品の受付・請求の締めを回せるか（夜間と休日を含む）"
    plan = {"schedule": [{"wbs": "1", "task": "テスト"}, {"wbs": "2", "task": "設計"}],
            "wbs": {"reviewer": "SH-01", "approver": "SH-01", "items": [
                {"phase": "1", "area": "共通", "scope": "非機能", "task": "代わりの手段", "deliverable": long, "by": "SH-01",
                 "start": "2027-10-01", "end": "2027-10-31"},
                {"phase": "2", "area": "共通", "scope": "共通", "task": "方式", "deliverable": "方式設計書", "by": "SH-01",
                 "start": "2027-06-01", "end": "2027-06-30"}]}}
    m = W.model(plan)
    test, design = m["sheets"]
    plain = W.column_widths(m, test, fit=False)
    wide = W.column_widths(m, test)
    assert wide["L6"] > plain["L6"] and W.spill_need(test, wide)[0] <= 0
    assert W.column_widths(m, design)["L6"] == W.column_widths(m, design, fit=False)["L6"]   # 入るシートは広げない
    got = W.widened(plan)
    assert len(got) == 1 and got[0][0] == "テスト" and got[0][1] > 0 and got[0][2] == long
    p = tmp_path / "wbs.xlsx"
    W.build(plan, p, "2026-12-20")
    r = V.Rep(p, tmp_path)
    V.check_xlsx(p, r)
    assert not [i for i in r.issues if i["level"] == "fatal"]


def test_古いフェーズの名前_稼働後の支え_は_W2_で運用保守へ寄せるよう知らせる():
    """2026-12-20 オーナー指摘 107: 「稼働後の支え」は「運用保守」に言い換えた。古い名前のままでも作れるが知らせる。"""
    plan = {"schedule": [{"wbs": "1", "task": "要件定義"}, {"wbs": "2", "task": "稼働後の支え"}, {"wbs": "2.1", "task": "稼働後の支え"}]}
    msgs = [m for lv, code, m in W.check(plan) if code == "W2" and lv == "warn"]
    assert len(msgs) == 1 and "フェーズ 2" in msgs[0] and "「運用保守」" in msgs[0]
    plan["schedule"][1]["task"] = "運用保守"
    assert not [m for _, code, m in W.check(plan) if "古い言い方" in m]


def test_チームと担当者は見えるシートの一覧で持ち_フェーズのシートのチームと担当者の列に伸び縮みする入力規則を付ける(tmp_path):
    """2026-12-20 オーナー指摘 109: チームと担当はリストで管理する（別紙のリスト用のシート）。"""
    plan = {"schedule": [{"wbs": "1", "task": "設計"}],
            "team": [{"role": "設計チーム", "who": ["佐藤", "SH-01"]}, {"role": "発注元", "who": "SH-02"}],
            "wbs": {"reviewer": "アーキテクト", "approver": "発注元", "items": [
                {"phase": "1", "area": "共通", "scope": "共通", "task": "方式", "deliverable": "方式設計書", "by": "設計チーム",
                 "person": "鈴木", "start": "2027-06-01", "end": "2027-06-30"},
                {"phase": "1", "area": "共通", "scope": "共通", "task": "画面", "deliverable": "画面設計書", "person": "佐藤",
                 "start": "2027-06-01", "end": "2027-06-30"}]}}
    m = W.model(plan)
    teams, persons = W.roster(plan, m)
    names = [t for t, _ in teams]
    assert names[:3] == ["設計チーム", "アーキテクト", "発注元"] and {"SH-01", "SH-02"} <= set(names)
    assert dict(persons) == {"鈴木": "設計チーム", "佐藤": "設計チーム"}
    p = tmp_path / "wbs.xlsx"
    W.build(plan, p, "2026-12-20")
    wb = load_workbook(p)
    order = wb.sheetnames
    assert order.index("集計") < order.index("WBS 番号の一覧") < order.index("チームと担当者") < order.index("休日")
    ts = wb["チームと担当者"]
    assert ts.sheet_state == "visible" and ts["A4"].value == "チーム" and ts["D4"].value == "担当者" and ts["E4"].value == "所属のチーム"
    assert [ts.cell(row=r, column=1).value for r in range(5, 5 + len(names))] == names
    # 名前つき範囲は値の数で伸び縮みする（行を足せば選べる値に出る）
    for name, col in (("L_wbs_team", "A"), ("L_wbs_person", "D")):
        ref = wb.defined_names[name].attr_text
        assert ref.startswith(f"OFFSET('チームと担当者'!${col}$5,") and f"COUNTA('チームと担当者'!${col}$5:${col}$1000)" in ref
    ws = wb["設計"]
    dvs = {dv.formula1: str(dv.sqref) for dv in ws.data_validations.dataValidation}
    last = W.FIRST + len(m["sheets"][0]["rows"]) - 1 + W.SPARE
    assert dvs["L_wbs_team"] == f"{W.L('by')}{W.FIRST}:{W.L('by')}{last}"
    assert dvs["L_wbs_person"] == f"{W.L('person')}{W.FIRST}:{W.L('person')}{last}"
    assert all(dv.errorStyle == "stop" for dv in ws.data_validations.dataValidation if dv.formula1 in ("L_wbs_team", "L_wbs_person"))
    # 所属のチームもチームの一覧から選ぶ
    assert any(dv.formula1 == "L_wbs_team" and str(dv.sqref).startswith("E5:") for dv in ts.data_validations.dataValidation)


def _cat():
    return W.catalog_docs(W.default_catalog())


def test_成果物の行は_doc_parts_か_key_か名前から文書_ID_と章とファイルを引く():
    """指摘 138: L5 は文書 ID・章の範囲・ファイル。原本の前の形（doc が無い）もそのまま読める。"""
    docs = _cat()
    say = str

    def shown(it):
        ref = W.deliverable_ref(it, docs)
        return W.deliverable_label(it, ref, say), ref["problems"]

    assert shown({"doc": "DOC-R01", "parts": "1-3", "deliverable": "業務要件定義書"}) == ("DOC-R01 業務要件定義書（1〜3 章）", [])
    assert shown({"doc": "DOC-R01", "parts": "1・4"}) == ("DOC-R01 業務要件定義書（1・4 章）", [])
    assert shown({"key": "req:DOC-R01#1-3", "deliverable": "業務要件定義書"}) == ("DOC-R01 業務要件定義書（1〜3 章）", [])
    assert shown({"deliverable": "DOC-R02 2〜3 章"}) == ("DOC-R02 システム要件定義書（2〜3 章）", [])
    assert shown({"deliverable": "システム要件定義書（非機能要件）"}) == ("DOC-R02 システム要件定義書（3 章）", [])
    assert shown({"deliverable": "画面詳細設計書（ログイン）"})[0].endswith(" 画面詳細設計書（ログイン）")
    assert shown({"deliverable": "ソースと単体テストの結果（受注）"}) == ("ソースと単体テストの結果（受注）", [])   # 文書でなければそのまま
    assert shown({"doc": "DOC-Z99", "deliverable": "何か"})[1] == ["文書 ID「DOC-Z99」が目録（documents.yaml）に無い"]
    assert "章 8〜9 が DOC-R01 の章" in shown({"doc": "DOC-R01", "parts": "8-9"})[1][0]
    assert "読めない" in shown({"doc": "DOC-R01", "parts": "まえがき"})[1][0]
    assert "の章（目録の parts）に無い" in shown({"deliverable": "業務要件定義書（受注の章）"})[1][0]
    where = W.files_of(W.deliverable_ref({"doc": "DOC-R01"}, docs))[0]
    assert where.startswith("deliverables/20-要件定義/") and "DOC-R01" in where
    where = W.files_of(W.deliverable_ref({"deliverable": "画面詳細設計書（ログイン）"}, docs))[0]
    assert where.startswith("deliverables/30-設計/") and where.endswith("/（ログイン）.xlsx")


def test_成果物の行はコメントに章の名前とファイル_番号の一覧に文書_ID_と章とファイル(tmp_path):
    plan = {"schedule": [{"wbs": "1", "task": "要件定義"}],
            "wbs": {"reviewer": "A", "approver": "B", "items": [
                {"phase": "1", "area": "アプリ", "scope": "受注", "task": "業務要件の作成", "doc": "DOC-R01", "parts": "1-3",
                 "deliverable": "業務要件定義書", "by": "設計", "start": "2027-01-04", "end": "2027-01-29"}]}}
    row = next(r for r in W.model(plan)["sheets"][0]["rows"] if r["level"] == 5)
    assert row["L5"] == "DOC-R01 業務要件定義書（1〜3 章）" and row["doc"] == "DOC-R01" and row["parts"] == "1〜3 章"
    assert "章: 1 目的と範囲／2 ステークホルダーと会議体／3 業務要件と業務フロー" in row["L5_full"]
    assert "ファイル: deliverables/20-要件定義/" in row["L5_full"]
    p = tmp_path / "wbs.xlsx"
    assert W.build(plan, p, "2026-12-20") == []
    nl = load_workbook(p)["WBS 番号の一覧"]
    head = [x.value for x in nl[4]]
    got = [dict(zip(head, r)) for r in nl.iter_rows(min_row=5, values_only=True) if r[head.index("段")] == 5]
    assert got[0]["文書 ID"] == "DOC-R01" and got[0]["章"] == "1〜3 章" and got[0]["ファイル"].startswith("deliverables/20-要件定義/")
    # 客先が読む Excel のフェーズのシートでも、L5 は「名前（章の範囲）」の形（backlog 341）
    ws = load_workbook(p).worksheets[0]
    l5 = [ws.cell(row=r, column=W.C["L5"]).value for r in range(W.FIRST, ws.max_row + 1) if ws.cell(row=r, column=W.C["level"]).value == 5]
    assert l5 == ["DOC-R01 業務要件定義書（1〜3 章）"]


def test_検査_W7_目録に無い_W8_廃止の文書_W9_作成が終わったのにファイルが無い(tmp_path):
    cat = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
    dead = next(d for d in cat["documents"] if d.get("status") == "廃止")
    base = {"phase": "1", "area": "共通", "scope": "共通", "task": "作成", "by": "A", "start": "2027-01-04", "end": "2027-01-29"}
    done = [{"step": "作成", "actual_start": "2027-01-04", "actual_end": "2027-01-08"}]
    plan = {"wbs": {"items": [
        {**base, "doc": "DOC-R01", "parts": "9"},
        {**base, "doc": dead["id"]},
        {**base, "doc": "DOC-R01", "parts": "1", "steps": done},
        {**base, "doc": "DOC-R02", "steps": ["作成"]},
    ]}}
    codes = lambda root=None: [(c, m) for _, c, m in W.check_docs(plan, cat, root)]   # noqa: E731
    got = codes()
    assert [c for c, _ in got] == ["W7", "W8"] and "章 9" in got[0][1] and "廃止" in got[1][1]
    assert [c for c, _ in codes(tmp_path)] == ["W7", "W8"]   # 生成前（deliverables が無い）は W9 を出さない
    (tmp_path / "deliverables/10-PJ管理/DOC-P01_PJ計画書").mkdir(parents=True)
    (tmp_path / "deliverables/10-PJ管理/DOC-P01_PJ計画書/DOC-P01_PJ 計画書.html").write_text("x", encoding="utf-8")
    got = codes(tmp_path)
    w9 = [m for c, m in got if c == "W9"]
    assert len(w9) == 1 and "DOC-R01" in w9[0]   # 作成の終わっていない DOC-R02 は出さない
    pat = W.files_of(W.deliverable_ref({"doc": "DOC-R01"}, W.catalog_docs(cat)))[1]
    f = tmp_path / "deliverables" / pat.replace(".*", ".docx")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("x", encoding="utf-8")
    assert not [c for c, _ in codes(tmp_path) if c == "W9"]


def test_spec_check_は成果物の行の文書を_W7_W8_で知らせる(tmp_path):
    plan = dict(PLAN)
    plan["wbs"] = {"items": [{"phase": "1", "area": "共通", "scope": "共通", "task": "作業", "doc": "DOC-Z99",
                              "deliverable": "X", "by": "A", "start": "2027-01-05", "end": "2027-01-10", "steps": []}]}
    root = make(tmp_path, plan)
    items = [i for i in spec_check.run(root, None, False).items if i["code"] in ("W7", "W8", "W9")]
    assert [(i["code"], i["level"]) for i in items] == [("W7", "warn")] and "DOC-Z99" in items[0]["msg"]


def test_検査_W8_テーラリングで作らない文書の行と_内部管理の文書の客先の作業(tmp_path):
    cat = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
    by = {d["id"]: d for d in cat["documents"]}
    by["DOC-R01"]["tailoring"] = {"create": "作成しない"}
    by["DOC-R02"]["tailoring"] = {"create": "作成する", "show": "内部管理"}
    by["DOC-P01"]["tailoring"] = {"create": "作成する", "show": "顧客提示"}
    base = {"phase": "1", "area": "共通", "scope": "共通", "task": "作成", "by": "A", "start": "2027-01-04", "end": "2027-01-29"}
    plan = {"wbs": {"items": [
        {**base, "doc": "DOC-R01"},
        {**base, "doc": "DOC-R02"},                               # 既定の 5 段には客先の作業がある
        {**base, "phase": "2", "doc": "DOC-R02", "steps": ["作成", "内部レビュー"]},   # 同じフェーズに全体の行を 2 つ置くと W10
        {**base, "doc": "DOC-P01"},
    ]}}
    got = [(c, m) for _, c, m in W.check_docs(plan, cat, None)]
    assert [c for c, _ in got] == ["W8", "W8"]
    assert "DOC-R01 はテーラリングで「作成しない」" in got[0][1]
    assert "DOC-R02 は内部管理" in got[1][1] and "客先レビュー" in got[1][1]


def test_W7_は_括弧が作業範囲の名前で始まる行を_章の指定と読まない():
    """「業務要件定義書（受注の章）」は、受注の担当分を指す案件の書き方。章の名前でも、作業範囲と関係の無い括弧は今までどおり知らせる。"""
    docs = {"DOC-R01": {"id": "DOC-R01", "name": "業務要件定義書", "parts": [{"part": "1", "name": "目的"}, {"part": "2", "name": "業務"}]}}

    def problems(scope, paren):
        return W.deliverable_ref({"scope": scope, "task": "作成", "deliverable": f"業務要件定義書（{paren}）"}, docs)["problems"]
    assert problems("受注", "受注の章") == [] and problems("在庫と預託在庫", "在庫と預託在庫の機能") == []
    assert W.deliverable_ref({"scope": "受注", "deliverable": "業務要件定義書（受注の章）"}, docs)["target"] == "受注の章"
    assert problems("外部 IF", "外部 IF の章") == [] and problems("受注", "受注・出荷の章") == []
    for scope, paren in (("受注", "出荷の章"), ("受注", "受注の 9 章"), ("共通", "共通の章"), ("", "受注の章"), ("受", "受注の章"), ("受注", "受注管理の章")):
        assert problems(scope, paren), (scope, paren)


def test_W2_二重の知らせは_両方に書いた作業の名前を出す():
    """どれが重なっているかが分からないと、直しようがない。数え方（段ごとに 1 件）は変えない。"""
    plan = {"schedule": [{"wbs": "1", "task": "要件定義"}, {"wbs": "1.1", "task": "受注の要件（受注の登録・確定）"}, {"wbs": "1.2", "task": "会議体の立ち上げ"},
                         {"wbs": "1.3", "task": "大日程だけの作業"}, {"wbs": "2", "task": "基本設計"}, {"wbs": "2.1", "task": "帳票の設計"}],
            "wbs": {"items": [{"phase": "1", "task": "受注の要件の作成"}, {"phase": "要件定義", "task": "受注の要件"},
                              {"phase": "1", "task": "会議体の立ち上げ"}, {"phase": "2", "task": "画面の設計"}]}}
    said = {m.split(" の作業が")[0]: m for _, code, m in W.check(plan) if code == "W2" and "の両方にある" in m}
    assert sorted(said) == ["フェーズ 1", "フェーズ 2"]
    assert "同じ名前の作業: 「受注の要件（受注の登録・確定）」・「会議体の立ち上げ」" in said["フェーズ 1"] and "大日程だけ" not in said["フェーズ 1"].split("同じ名前の作業")[1]
    assert "同じ名前の作業" not in said["フェーズ 2"]
