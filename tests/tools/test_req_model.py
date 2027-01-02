"""機能要件を業務単位に・画面の遷移・共通の画面の点検表・状態の表（2026-12-20 オーナー指摘 58・59・63・64・65・66）。

tools/req_model.py の組み立てと、それを使う HTML の図（diagrams）・スライド（render_slides）・Excel（req_sheet）・検査（spec_check）を見る。
"""
import pathlib
import textwrap

import pytest
import yaml

import req_model as RM

BR = {"processes": [{"id": "BP-01", "name": "受注", "order": 1,
                     "states": {"of": "受注", "order": ["登録", "保留", "確定"],
                                "transitions": [{"from": "登録", "to": "確定", "decision": "与信の限度を超えるか", "when": "超えない"},
                                                {"from": "登録", "to": "保留", "decision": "与信の限度を超えるか", "when": "超える",
                                                 "fn": ["FN-003"]}]}},
                    {"id": "BP-02", "name": "請求", "order": 2},
                    {"id": "BP-03", "name": "マスタの管理", "order": 3}],
      "items": [{"id": "BR-001", "process": "BP-01"}, {"id": "BR-002", "process": "BP-02"}, {"id": "BR-003", "process": "BP-03"}]}
FR = {"items": [{"id": "FN-001", "name": "請求書発行", "kind": "機能", "br": ["BR-002"]},
                {"id": "FN-002", "name": "受注確定", "kind": "機能", "br": ["BR-001"]},
                {"id": "FN-003", "name": "与信の限度との比べ", "kind": "機能", "br": ["BR-001", "BR-002"]},
                {"id": "FN-004", "name": "受注登録の画面", "kind": "画面", "br": ["BR-001"], "status": "削除", "replaced_by": "SC-02"},
                {"id": "FN-005", "name": "医療機関のマスタ", "kind": "データ", "br": ["BR-003"]}],
      "screens": [{"id": "SC-01", "name": "ログイン", "type": "ログイン・認証", "users": ["SH-01", "SH-02"]},
                  {"id": "SC-02", "name": "受注登録", "type": "登録・更新", "users": ["SH-01"], "bp": ["BP-01"]},
                  {"id": "SC-03", "name": "受注の検索と一覧", "type": "検索と一覧", "users": ["SH-01"], "bp": ["BP-01"]},
                  {"id": "SC-04", "name": "メニュー", "type": "メニュー", "users": ["SH-01", "SH-02"]},
                  {"id": "SC-05", "name": "消費の報告", "type": "登録・更新", "users": ["SH-09"], "bp": ["BP-01"]}]}


def test_機能は業務の順に並び_複数の業務の機能は全部の業務を持つ():
    pairs = RM.fn_by_process(FR, BR)
    assert [(f["id"], ps) for f, ps in pairs] == [("FN-002", ["BP-01"]), ("FN-003", ["BP-01", "BP-02"]),
                                                   ("FN-001", ["BP-02"]), ("FN-005", ["BP-03"])]   # 消した FN-004 は出ない
    assert RM.process_names(BR) == {"BP-01": "受注", "BP-02": "請求", "BP-03": "マスタの管理"}


def test_遷移は原本の_to_を使い_無ければ種類と使う人から推す():
    es = RM.screen_edges(FR["screens"])
    got = {(e["from"], e["to"], e["inferred"]) for e in es}
    assert ("SC-01", "SC-04", True) in got                     # ログイン → メニュー
    assert ("SC-03", "SC-02", True) in got                     # 検索と一覧 → 同じ業務で使う人が重なる登録
    assert ("SC-03", "SC-05", True) not in got                 # 使う人が重ならない画面へは推さない（社外の人の画面）
    assert ("SC-04", "SC-03", True) in got                     # メニュー → 他から入らない画面
    scs = [dict(s) for s in FR["screens"]]
    scs[2]["to"] = []                                          # 空の to は「遷移なし」（推さない）
    assert not [e for e in RM.screen_edges(scs) if e["from"] == "SC-03"]
    scs[2]["to"] = ["SC-05"]
    assert {"from": "SC-03", "to": "SC-05", "inferred": False} in RM.screen_edges(scs)


def _seg_hits_box(p, q, box, bw, bh):
    """線分 p-q（縦か横）が箱の内側（縁を除く）を通るか。"""
    x, y = box
    (x1, y1), (x2, y2) = p, q
    if x1 == x2:
        return x < x1 < x + bw and max(min(y1, y2), y) < min(max(y1, y2), y + bh)
    return y < y1 < y + bh and max(min(x1, x2), x) < min(max(x1, x2), x + bw)


def test_遷移の線は箱を横切らない():
    ids = [f"S{i}" for i in range(9)]
    edges = [{"from": "S0", "to": "S1", "inferred": False}] + \
            [{"from": "S1", "to": f"S{i}", "inferred": False} for i in range(2, 7)] + \
            [{"from": "S2", "to": "S7", "inferred": True}, {"from": "S3", "to": "S7", "inferred": False},
             {"from": "S1", "to": "S8", "inferred": False}, {"from": "S7", "to": "S8", "inferred": False},
             {"from": "S8", "to": "S2", "inferred": False}]           # 戻る線
    scs = [{"id": i} for i in ids]
    layer = RM.screen_layers(scs, edges)
    grid = RM.flow_grid(ids, edges, layer)
    bw, bh = 170.0, 54.0
    box, routes = RM.flow_routes(grid, edges, bw=bw, bh=bh, gx=64.0, gy=26.0)
    assert any(r["back"] for r in routes) and all(not r["pts"] for r in routes if r["back"])
    for r in routes:
        pts = r["pts"]
        for a, b in zip(pts, pts[1:]):
            assert a[0] == b[0] or a[1] == b[1]                       # 縦か横の線だけ
            for i, bx in box.items():
                assert not _seg_hits_box(a, b, bx, bw, bh), (r["from"], r["to"], i)


def test_メニューが_2_つなら枚を分け_ログインは枚ごとに描く():
    scs = FR["screens"] + [{"id": "SC-06", "name": "医療機関のメニュー", "type": "メニュー", "users": ["SH-09"]}]
    scs = [dict(s) for s in scs]
    scs[0]["to"] = ["SC-04", "SC-06"]
    scs[4]["users"] = ["SH-09"]
    es = RM.screen_edges(scs)
    ids = [s["id"] for s in scs]
    pages = RM.flow_pages(ids, {s["id"]: RM.stype(s) for s in scs}, es, RM.screen_layers(scs, es), max_rows=99)
    assert len(pages) == 2 and all("SC-01" in p for p in pages)
    assert sum(1 for p in pages if "SC-04" in p) == 1 and sum(1 for p in pages if "SC-06" in p) == 1


def test_共通の画面の点検表_足りない画面を挙げ_除外に書けば挙げない():
    gaps = {g["id"] for g in RM.common_screen_gaps(FR, BR)}
    assert "CS-01" not in gaps and "CS-07" not in gaps             # メニュー・ログインはある
    assert "CS-03" not in gaps                                     # 照会が無くても同じ業務の登録・更新で兼ねる
    fr = {**FR, "screens": [s for s in FR["screens"] if s["type"] != "メニュー"]}
    assert "CS-01" in {g["id"] for g in RM.common_screen_gaps(fr, BR)}
    fr["screens_excluded"] = [{"id": "CS-01", "reason": "画面が 3 つだけで、ログインの後は受注の一覧を開く"}]
    assert "CS-01" not in {g["id"] for g in RM.common_screen_gaps(fr, BR)}


def test_種類_画面の機能要件は画面一覧へ移す案を出す_消した行は出さない():
    fr = {"items": [{"id": "FN-009", "name": "受注登録の画面", "kind": "画面", "br": ["BR-001"]}] + FR["items"],
          "screens": [{"id": "SC-02", "name": "受注登録", "fn": "FN-009"}]}
    moves = RM.screen_kind_moves(fr)
    assert [m["fn"] for m in moves] == ["FN-009"] and "SC-02" in moves[0]["proposal"] and "status: 削除" in moves[0]["proposal"]


def test_状態は_1_遷移_1_行_機能は原本か推定():
    rows = RM.state_rows(BR, FR)
    assert [(r["from"], r["to"]) for r in rows] == [("登録", "確定"), ("登録", "保留")]
    assert rows[0]["fns"] == ["FN-002"] and rows[0]["fn_from"] == "推定"     # 遷移先「確定」を名前に持つ機能
    assert rows[1]["fns"] == ["FN-003"] and rows[1]["fn_from"] == "記載"


# ---------------------------------------------------------------- 図（HTML の SVG）
def test_画面の遷移図は推定を破線で描き_箱は名前と種類():
    import diagrams as dg
    html = dg.render_figure("screen_flow", {"functional-requirements": FR}, doc_id="T")
    assert 'id="fig-screen-flow"' in html and "fig-missing" not in html
    assert "受注の検索と一覧" in html and "［一覧］" in html and "stroke-dasharray" in html
    assert "…" not in html
    assert "fig-missing" in dg.render_figure("screen_flow", {"functional-requirements": {"items": []}}, doc_id="T")


# ---------------------------------------------------------------- スライド
def _case(root: pathlib.Path):
    def w(rel, data):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    r = "docs/01-requirements"
    w("project.yaml", {"project": {"name": "テストの案件"}})
    w(f"{r}/02-business/stakeholders.yaml", {"items": [{"id": "SH-01", "role": "営業事務"}, {"id": "SH-02", "role": "経理"},
                                                        {"id": "SH-09", "role": "病院の担当者"}]})
    w(f"{r}/02-business/business-requirements.yaml", BR)
    w(f"{r}/03-system/functional-requirements.yaml", FR)


def test_スライドは業務ごとの機能の表と画面の遷移図を出し_崩れも線の交わりも無い(tmp_path):
    pytest.importorskip("pptx")
    import render_slides as rs
    _case(tmp_path / "c")
    tpl = rs.build_template(tmp_path / "t.pptx")
    res = rs.render(tmp_path / "c", tmp_path / "o", rs.SLIDES_DIR / "r02.yaml", tpl)
    from pptx import Presentation
    prs = Presentation(str(res["path"]))
    titles = [s.shapes.title.text for s in prs.slides if s.shapes.title is not None]
    assert "機能要件 4 件: 機能 3・データ 1。画面は想定 5（画面一覧）" in titles   # 消した行は数えない・画面は別に数える
    fn = next(s for s in prs.slides if s.shapes.title is not None and s.shapes.title.text.startswith("機能 3 件（業務ごと）"))
    tb = next(sh.table for sh in fn.shapes if sh.has_table)
    rows = [[tb.cell(i, j).text for j in range(len(tb.columns))] for i in range(len(tb.rows))]
    assert rows[0][:3] == ["業務", "機能", "処理概要"]
    assert [r[0] for r in rows[1:]] == ["受注", "受注・請求", "請求"] and rows[2][1] == "与信の限度との比べ"
    flow = [s for s in prs.slides if s.shapes.title is not None and s.shapes.title.text.startswith("画面の遷移（想定）")]
    assert flow
    names = [sh.name for sh in flow[0].shapes]
    assert any(n.startswith("画面遷移:SC-03") for n in names) and any(n.startswith("線:SC-03→SC-02") for n in names)
    assert rs.line_crossings(flow[0]) == []
    assert [i for i in rs.check_pptx(res["path"]) if i.get("slide") in {titles.index(t) + 1 for t in titles if "遷移" in t}] == []


# ---------------------------------------------------------------- Excel
def test_Excel_は業務で絞り込め_画面一覧と遷移と状態のシートを持つ(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    import req_sheet
    p = tmp_path / "r02.xlsx"
    w = req_sheet.build({"functional-requirements": FR, "business-requirements": BR,
                         "stakeholders": {"items": [{"id": "SH-01", "role": "営業事務"}]}}, p, "2026-12-20")
    assert w == [] and p.exists()
    wb = openpyxl.load_workbook(p)
    assert wb.sheetnames[:4] == ["機能要件", "画面一覧", "画面の遷移", "状態"]
    ws = wb["機能要件"]
    head = [c.value for c in ws[1]]
    assert head[:4] == ["業務", "機能", "種類", "処理概要"] and head[-3:] == ["受注", "請求", "マスタの管理"]
    assert ws.auto_filter.ref and ws.freeze_panes
    multi = next(r for r in ws.iter_rows(min_row=2, values_only=True) if r[1] == "与信の限度との比べ")
    assert multi[0] == "受注\n請求" and multi[-3:] == ("●", "●", None)       # どちらの業務で絞っても出る
    assert not any(r[1] == "受注登録の画面" for r in ws.iter_rows(min_row=2, values_only=True))
    st = wb["状態"]
    assert [c.value for c in st[1]][:4] == ["業務", "対象", "遷移元", "遷移先"] and st.auto_filter.ref
    assert st.data_validations.dataValidation                         # 業務・対象にプルダウン
    vals = list(st.iter_rows(min_row=2, max_row=3, values_only=True))
    assert vals[0][2:4] == ("登録", "確定") and vals[1][9] == "記載"
    sc = wb["画面一覧"]
    assert any(dv.type == "list" for dv in sc.data_validations.dataValidation)
    assert all("SC-" not in str(c.value or "") for row in ws.iter_rows(min_row=2, max_col=10) for c in row)   # 文の列に ID を出さない


# ---------------------------------------------------------------- 検査
def _spec_root(tmp_path, fr_body: str):
    import test_spec_check as T
    files = dict(T.OK_REQ)
    files[T.R("functional-requirements.yaml")] = fr_body
    return T.make(tmp_path, files)


def test_検査_遷移先が無い画面は_V1_種類_画面と共通の画面の抜けは_V3(tmp_path):
    import spec_check
    root = _spec_root(tmp_path, textwrap.dedent("""
        items:
          - {id: FN-001, name: 受注登録, kind: 機能, br: [BR-001]}
          - {id: FN-002, name: 受注登録の画面, kind: 画面, br: [BR-001]}
        screens:
          - {id: SC-01, name: 受注登録, users: [SH-01], type: 登録・更新, functions: [FN-001], fn: FN-002, to: [SC-77]}
        screens_excluded:
          - {id: CS-05}
    """))
    rep = spec_check.run(root, None, False)
    v1 = " ".join(i["msg"] for i in rep.items if i["code"] == "V1")
    v3 = [i for i in rep.items if i["code"] == "V3"]
    assert "SC-77" in v1
    assert all(i["level"] == "warn" for i in v3)
    msgs = " ".join(i["msg"] for i in v3)
    assert "FN-002" in msgs and "SC-01" in msgs                       # 種類 画面 → 画面一覧へ移す案
    assert "メニュー" in msgs and "ログイン" in msgs                   # 共通の画面の抜け
    assert "理由" in msgs                                              # 理由の無い除外


def test_同じ画面へ入る線は入る高さを分け_重ならない_飛ぶ線の通り道は交わりの少ない段():
    # メニュー → 照会 → 登録 と、メニュー → 登録（列を飛ぶ）。同じ高さで入ると最後の横の線が重なって 1 本に見えた（試しの指摘 9d）
    ids = ["M", "Q", "S", "R"]
    edges = [{"from": "M", "to": "Q", "inferred": False}, {"from": "Q", "to": "S", "inferred": False},
             {"from": "S", "to": "R", "inferred": False}, {"from": "M", "to": "R", "inferred": False},
             {"from": "Q", "to": "R", "inferred": False}]
    grid = {"M": (0, 0), "Q": (1, 0), "S": (2, 0), "R": (3, 0)}
    bw, bh = 170.0, 54.0
    box, routes = RM.flow_routes(grid, edges, bw=bw, bh=bh, gx=64.0, gy=26.0)
    into = [r for r in routes if r["to"] == "R" and r["pts"]]
    ys = sorted(r["pts"][-1][1] for r in into)
    assert len(into) == 3 and len(set(ys)) == 3 and box["R"][1] < ys[0] and ys[-1] < box["R"][1] + bh
    for r in routes:   # 縦か横の線だけ・箱を横切らない
        for a, b in zip(r["pts"], r["pts"][1:]):
            assert a[0] == b[0] or a[1] == b[1]
            for i, bx in box.items():
                assert not _seg_hits_box(a, b, bx, bw, bh), (r["from"], r["to"], i)
    # 入る線どうしは交わらない
    segs = {(r["from"], r["to"]): list(zip(r["pts"], r["pts"][1:])) for r in routes if r["pts"]}
    for (f1, t1), s1 in segs.items():
        for (f2, t2), s2 in segs.items():
            if (f1, t1) < (f2, t2) and f1 != f2:
                assert not any(RM._orth_cross(a, b, c, d) for a, b in s1 for c, d in s2), ((f1, t1), (f2, t2))


# ---------------------------------------------------------------- 状態のシートの「問合せ」の列（backlog 604 の③）
_INQ_ROWS = [{"id": "INQ-001", "question": "保留にする限度はいくらか？", "stage": "要件", "status": "下書き"},
             {"id": "INQ-002", "question": "限度の残りをいつ計算するかを開発側で決める", "stage": "要件", "status": "下書き", "answer_by": "内部"},
             {"id": "INQ-003", "question": "返品の扱いはどうするか？", "stage": "要件", "status": "下書き"}]


def _asked():
    """遷移に問合せを書いた業務要件。1 本目は客先向けと社内向けの 2 件、2 本目は社内向けだけ、3 本目は無し、4 本目は 2 件。"""
    trs = [{"from": "登録", "to": "確定", "trigger": "確かめた", "inquiry": ["INQ-001", "INQ-002"]},
           {"from": "登録", "to": "保留", "trigger": "限度を超えた", "inquiry": "INQ-002"},
           {"from": "保留", "to": "確定", "trigger": "承認した"},
           {"from": "確定", "to": "保留", "trigger": "直した", "inquiry": ["INQ-003", "INQ-001"]}]
    bp = dict(BR["processes"][0], states={"of": "受注", "order": ["登録", "保留", "確定"], "transitions": trs})
    return dict(BR, processes=[bp] + BR["processes"][1:])


def _state_sheet(tmp_path, inquiries):
    openpyxl = pytest.importorskip("openpyxl")
    import req_sheet
    p = tmp_path / "r02.xlsx"
    data = {"functional-requirements": FR, "business-requirements": _asked(), **({"inquiries": {"items": inquiries}} if inquiries is not None else {})}
    assert req_sheet.build(data, p, "2026-12-20") == []
    return openpyxl.load_workbook(p)["状態"]


def _column(ws, head):
    i = [c.value for c in ws[1]].index(head)
    return [r[i] or "" for r in ws.iter_rows(min_row=2, max_row=5, values_only=True)]


def test_状態の行は_遷移に書いた問合せの番号を持つ():
    assert [r["inquiry"] for r in RM.state_rows(_asked())] == [["INQ-001", "INQ-002"], ["INQ-002"], [], ["INQ-003", "INQ-001"]]


def test_1_つの文字列に番号を_2_つ書いても_番号ごとに拾う():
    trs = [{"from": "登録", "to": "確定", "trigger": "確かめた", "inquiry": "INQ-001、INQ-002"},
           {"from": "確定", "to": "保留", "trigger": "直した", "inquiry": ["INQ-003・INQ-001", "C-01-02"]}]
    bp = dict(BR["processes"][0], states={"of": "受注", "order": ["登録", "保留", "確定"], "transitions": trs})
    assert [r["inquiry"] for r in RM.state_rows(dict(BR, processes=[bp]))] == [["INQ-001", "INQ-002"], ["INQ-003", "INQ-001", "C-01-02"]]


def test_状態のシートの右端に問合せの列があり_社内向けの番号は出さない(tmp_path):
    ws = _state_sheet(tmp_path, _INQ_ROWS)
    head = [c.value for c in ws[1]]
    assert head == ["業務", "対象", "遷移元", "遷移先", "きっかけ", "判断", "条件", "誰が", "関わる機能", "機能の出どころ", "問合せ"]
    assert _column(ws, "問合せ") == ["INQ-001", "", "", "INQ-003\nINQ-001"]
    assert "INQ-002" not in "".join(str(c.value or "") for r in ws.iter_rows() for c in r)


def test_状態のシートは_客先向けに絞った問合せ一覧を渡しても_社内向けの番号を出さない(tmp_path):
    import inquiries as IQ
    ws = _state_sheet(tmp_path, IQ.client_view({"items": _INQ_ROWS})["items"])      # render.py はこの形で渡す
    assert _column(ws, "問合せ") == ["INQ-001", "", "", "INQ-003\nINQ-001"]


def test_状態のシートは_問合せ一覧の原本が無ければ_書いた番号をそのまま出す(tmp_path):
    ws = _state_sheet(tmp_path, None)
    assert _column(ws, "問合せ") == ["INQ-001\nINQ-002", "INQ-002", "", "INQ-003\nINQ-001"]


def test_状態のシートの列の幅は合計_232_のままで_説明に問合せの読み方を書く(tmp_path):
    ws = _state_sheet(tmp_path, _INQ_ROWS)
    widths = {c.value: ws.column_dimensions[c.column_letter].width for c in ws[1]}
    assert (widths["対象"], widths["遷移元"], widths["遷移先"], widths["問合せ"]) == (10, 13, 13, 10)
    assert sum(widths.values()) == 232
    text = "".join(str(c.value or "") for r in ws.iter_rows() for c in r)
    assert "問合せは、その遷移の決めに関わる問合せの番号（中身は問合せ一覧）。" in text


def test_作った_Excel_の状態のシートに_社内向けの問合せの番号が出ない(tmp_path):
    """render.py を通して作る（客先向けに絞った一覧と、作った後の番号の消し込みの両方を通る）。"""
    openpyxl = pytest.importorskip("openpyxl")
    import test_render as TR
    y = lambda v: yaml.safe_dump(v, allow_unicode=True, sort_keys=False)
    root = TR.make(tmp_path, {"docs/01-requirements/02-business/business-requirements.yaml": y(_asked()),
                              "docs/01-requirements/03-system/functional-requirements.yaml": y(FR),
                              "docs/01-requirements/shared/inquiries.yaml": y({"items": _INQ_ROWS})})
    out = root / "deliverables"
    TR.render.render(root, out, today="2027-05-28")
    ws = openpyxl.load_workbook(TR.one(out, "DOC-R02", "xlsx"))["状態"]
    assert _column(ws, "問合せ") == ["INQ-001", "", "", "INQ-003\nINQ-001"]
