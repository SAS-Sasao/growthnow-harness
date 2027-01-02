"""現行の引き継ぎの文書の表（tools/mig_books.py）。トレーサビリティマトリックス（DOC-R15）の 4 つの章。"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import design_books as DB  # noqa: E402
import mig_books as MB  # noqa: E402
import render  # noqa: E402
import test_render as TR  # noqa: E402
import yaml  # noqa: E402

VIEWS = ("tm_map", "tm_new", "tm_counts", "tm_open")

SPEC = """
items:
  - {id: LS-001, business: 受注登録, function: 金額の計算, statement: 受注の金額が 10 万円以上なら 1000 円を値引くこととする}
  - {id: LS-002, business: 受注登録, function: 金額の計算, statement: 端数は切り捨てる}
  - {id: LS-003, business: 受注登録, function: 受注の一覧, statement: 受注の順に出す}
  - {id: LS-004, business: 在庫引当, function: 引当, statement: 足りないときは保留にする}
  - {id: LS-005, business: 在庫引当, function: 棚卸し, statement: 月末に数える}
"""
TM = """
items:
  - {id: TL-001, business: 受注登録, function: 金額の計算, spec: [LS-001, LS-002], class: 踏襲, req: [FN-001, BR-001], how: 自動変換, decided: DC-001}
  - {id: TL-002, business: 受注登録, function: 受注の一覧, spec: [LS-003], class: 廃止, reason: 帳票を作らない, decided: DC-002}
  - {id: TL-003, business: 在庫引当, function: 引当, spec: [LS-004], class: 変更}
  - {id: TL-004, business: 受注登録, function: 消し込み, class: '', status: 削除}
new:
  - {id: TL-101, business: 受注登録, req: [FN-002], reason: 取引先の Web からの受注を足す}
"""


def model(tm: str = TM, spec: str = SPEC) -> DB.Model:
    m = DB.Model()
    m.y["req:traceability"] = yaml.safe_load(tm) if tm else {}
    m.y["req:legacy-spec"] = yaml.safe_load(spec)
    m.y["req:functional-requirements"] = {"items": [{"id": "FN-001", "name": "受注登録"}, {"id": "FN-002", "name": "Web の受注"}]}
    m.y["req:business-requirements"] = {"items": [{"id": "BR-001", "title": "受注を当日に締める"}]}
    m.y["pj:decisions"] = {"items": [{"id": "DC-001", "decision": "帳票は作らない"},
                                     {"id": "DC-002", "decision": "受注の締めは翌営業日の 9 時にする。締めの後の訂正は翌月の伝票で行い、当月の請求には含めない"}]}
    m.index()
    return m


def heads(cols) -> list[str]:
    return [c[0] for c in cols]


def test_列は名前が先で_ID_は右(tmp_path):
    m = model()
    got = {v: DB.view_rows(m, v)[0] for v in VIEWS}
    assert heads(got["tm_map"]) == ["業務", "現行の機能", "現行仕様", "区分", "理由", "新しい要件", "移し方", "決定", "ID"]
    assert heads(got["tm_new"]) == ["業務", "新しい要件", "理由", "ID"]
    assert heads(got["tm_counts"]) == ["業務", "踏襲", "変更", "非互換による変更", "廃止", "新規", "未決", "計"]
    assert heads(got["tm_open"]) == ["業務", "現行の機能", "足りないもの", "ID"]
    for v in ("tm_map", "tm_new", "tm_open"):
        assert got[v][-1][2] == "id" and got[v][0][0] == "業務", v
    assert all(4 <= len(c) <= 10 for c in got.values())


def test_対応の行は現行仕様の頭と件数と要件の名前を出す():
    cols, rows, note = DB.view_rows(model(), "tm_map")
    by = {r[-1]: dict(zip(heads(cols), r)) for r in rows}
    assert [r[-1] for r in rows] == ["TL-001", "TL-002", "TL-003"]   # 削除の行は出さない
    one = by["TL-001"]
    assert one["現行仕様"] == "受注の金額が 10 万円以上なら…\n（2 件）"
    assert one["新しい要件"] == "受注登録\n受注を当日に締める" and one["移し方"] == "自動変換" and one["決定"] == "帳票は作らない\n（DC-001）"
    assert by["TL-002"]["理由"] == "帳票を作らない" and by["TL-002"]["新しい要件"] == "—" and by["TL-002"]["移し方"] == "—"
    assert by["TL-003"]["区分"] == "変更" and by["TL-003"]["現行仕様"] == "足りないときは保留にする\n（1 件）"
    assert "未決" not in note


def test_決定は名前を添え_名前は1文目で長ければ文節で切る():
    cols, rows, _ = DB.view_rows(model(), "tm_map")
    assert dict(zip(heads(cols), rows[1]))["決定"] == "受注の締めは翌営業日の 9 時にする\n（DC-002）"   # 2 文目は出さない
    m = model()
    m.y["pj:decisions"]["items"][0]["decision"] = "帳票の出力は画面の照会に置き換えて紙の帳票は新しいシステムでは作らないことにする（月次を除く）"
    cols, rows, _ = DB.view_rows(m, "tm_map")
    one = dict(zip(heads(cols), rows[0]))["決定"]
    assert one.startswith("帳票の出力は") and one.endswith("…\n（DC-001）") and len(one.split("\n")[0]) <= 30 + len("…")
    m = model("items:\n  - {id: TL-001, business: 受注登録, function: 金額の計算, decided: DC-009}\n")
    cols, rows, _ = DB.view_rows(m, "tm_map")
    assert dict(zip(heads(cols), rows[0]))["決定"] == "DC-009"   # 記録が無い ID はそのまま（MG1 がエラーにする）


def test_決定の_ID_の括弧は自分の行に置く():
    m = model("items:\n  - {id: TL-001, business: 受注登録, function: 金額の計算, decided: [DC-001, DC-002]}\n")
    cols, rows, _ = DB.view_rows(m, "tm_map")
    lines = dict(zip(heads(cols), rows[0]))["決定"].split("\n")
    assert lines[1::2] == ["（DC-001）", "（DC-002）"]   # 折り返しで「（」と ID が別の行にならないようにする
    assert not any("（DC-" in x for x in lines[0::2])


def test_現行仕様の頭は数と語の途中で切らない():
    text = "受注の金額が 10 万円以上なら 1,000 円を値引いてから受注の明細に記録する"
    assert MB.head(text, 20) == "受注の金額が 10 万円以上なら…"
    assert MB.head("端数は切り捨てる", 20) == "端数は切り捨てる"
    assert MB.head("A" * 30, 20) == "A" * 20 + "…"   # 区切りが無ければ字数で切る


def test_削除にした要件は_ID_でなく名前と削除を出す():
    m = model("items:\n  - {id: TL-001, business: 受注登録, function: 金額の計算, class: 踏襲, req: [FN-003]}\n"
              "new:\n  - {id: TL-101, business: 受注登録, req: [BR-002], reason: x}\n")
    m.y["req:functional-requirements"]["items"].append({"id": "FN-003", "name": "旧の受注の画面", "status": "削除"})
    m.y["req:business-requirements"]["items"].append({"id": "BR-002", "title": "紙で締める", "status": "削除"})
    m.index()
    cols, rows, _ = DB.view_rows(m, "tm_map")
    assert dict(zip(heads(cols), rows[0]))["新しい要件"] == "旧の受注の画面（削除）"
    assert DB.view_rows(m, "tm_new")[1][0][1] == "紙で締める（削除）"


def test_件数の列は数の列():
    cols = DB.view_rows(model(), "tm_counts")[0]
    assert [c[2] for c in cols[1:]] == ["num"] * 7


def test_区分の空きは未決と出して注記に件数を書く():
    m = model("items:\n  - {id: TL-001, business: 受注登録, function: 金額の計算}\n")
    cols, rows, note = DB.view_rows(m, "tm_map")
    assert dict(zip(heads(cols), rows[0]))["区分"] == "未決" and "未決の行が 1 件" in note


def test_新規と区分ごとの件数():
    m = model()
    cols, rows, _ = DB.view_rows(m, "tm_new")
    assert rows == [["受注登録", "Web の受注", "取引先の Web からの受注を足す", "TL-101"]]
    cols, rows, _ = DB.view_rows(m, "tm_counts")
    got = {r[0]: dict(zip(heads(cols)[1:], r[1:])) for r in rows}
    assert [r[0] for r in rows] == ["受注登録", "在庫引当", "計"]
    assert got["受注登録"] == {"踏襲": "1", "変更": "0", "非互換による変更": "0", "廃止": "1", "新規": "1", "未決": "0", "計": "3"}
    assert got["在庫引当"]["変更"] == "1" and got["計"]["計"] == "4"


def test_対応の無い行は区分と要件と対応の行の無い機能を出す():
    m = model(TM + "  - {id: TL-102, business: 受注登録, reason: x}\n")
    cols, rows, _ = DB.view_rows(m, "tm_open")
    got = {(r[0], r[1]): (r[2], r[3]) for r in rows}
    assert got == {("在庫引当", "引当"): ("要件", "TL-003"), ("在庫引当", "棚卸し"): ("対応の行", "—")}
    m = model("items:\n  - {id: TL-001, business: 受注登録, function: 金額の計算}\n",
              "items:\n  - {id: LS-001, business: 受注登録, function: 金額の計算, statement: x}\n")
    assert DB.view_rows(m, "tm_open")[1] == [["受注登録", "金額の計算", "区分", "TL-001"]]


def test_対応の無い行が無ければそう書く_原本が無ければ空():
    m = model("items:\n  - {id: TL-001, business: 受注登録, function: 金額の計算, class: 踏襲, req: [FN-001]}\n",
              "items:\n  - {id: LS-001, business: 受注登録, function: 金額の計算, statement: x}\n")
    assert DB.view_rows(m, "tm_open")[1] == [["—", "対応の無い行は無い", "—", "—"]]
    for v in VIEWS:
        assert DB.view_rows(model(""), v)[1] == [], v


def test_Excel_の_4_シートと_HTML_を出す(tmp_path):
    root = TR.make(tmp_path, {
        "docs/01-requirements/03-system/functional-requirements.yaml": "items:\n  - {id: FN-001, name: 受注登録}\n  - {id: FN-002, name: Web の受注}\n",
        "docs/01-requirements/00-input/legacy-spec.yaml": SPEC,
        "docs/01-requirements/03-system/traceability.yaml": "meta: {title: トレーサビリティマトリックス}\n" + TM,
        "docs/00-project/decisions.yaml": "items:\n  - {id: DC-001, decision: 帳票は作らない, decided_on: 2026-12-01, decided_by: 会議}\n",
    })
    out = root / "deliverables"
    res = render.render(root, out)
    assert not res["errors"], res["errors"]
    page = TR.one(out, "DOC-R15", "html").read_text(encoding="utf-8")
    assert "取引先の Web からの受注を足す" in page and "非互換による変更" in page
    from openpyxl import load_workbook
    wb = load_workbook(TR.one(out, "DOC-R15", "xlsx"))
    names = [s for s in wb.sheetnames if "." in s]
    assert names == ["1.対応", "2.新規", "3.区分ごとの件数", "4.対応の無い行"], names
    ws = wb["1.対応"]
    assert [c.value for c in ws[4]][:3] == ["業務", "現行の機能", "現行仕様"] and ws.cell(5, 9).value == "TL-001"
    assert "帳票は作らない<br>（DC-001）" in page and '<th class="c-num" scope="col">踏襲</th>' in page
    assert ws.cell(5, 8).value == "帳票は作らない\n（DC-001）"
    ws = wb["3.区分ごとの件数"]
    for col in range(2, 9):   # 数の列は、見出しも値も右寄せ
        assert ws.cell(4, col).alignment.horizontal == "right" and ws.cell(5, col).alignment.horizontal == "right", col
    assert render.check(root, out) == []


def test_決まった語でない区分は未決として_表と件数と検査でそろえる():
    m = model("items:\n  - {id: TL-001, business: 受注登録, function: 金額の計算, class: 継続}\n",
              "items:\n  - {id: LS-001, business: 受注登録, function: 金額の計算, statement: x}\n")
    assert DB.view_rows(m, "tm_open")[1] == [["受注登録", "金額の計算", "区分", "TL-001"]]
    cols, rows, _ = DB.view_rows(m, "tm_counts")
    assert dict(zip(heads(cols), rows[0]))["未決"] == "1"
    cols, rows, note = DB.view_rows(m, "tm_map")
    assert dict(zip(heads(cols), rows[0]))["区分"] == "継続" and "未決の行が 1 件" in note


def test_対応表の原本が無ければ作らない_あれば現行仕様と要件も元に数える():
    cat = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
    d = next(x for x in cat["documents"] if x["id"] == "DOC-R15")
    m = model()
    m.paths = {"req:legacy-spec": "s.yaml", "req:functional-requirements": "f.yaml", "req:business-requirements": "b.yaml",
               "pj:decisions": "d.yaml"}
    assert m.sources_of(d) == []   # 要件と現行仕様だけの案件で、空の対応表を作らない
    m.paths["req:traceability"] = "t.yaml"
    assert sorted(m.sources_of(d)) == ["b.yaml", "d.yaml", "f.yaml", "s.yaml", "t.yaml"]
