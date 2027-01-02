"""「CR-NNN の中身」のシート（tools/change_sheet.py）。了承された見本と同じ形: 横の紙・5 列・節の並び・後の文の変わる所を太字。"""
import change_file as CF
import change_log as CL
import doc_layout as DL
import function_anchor as FA
import pytest
import visual_check as V
from anchor_case import freeze
from change_case import ADDED, BODY, LEDGER, NEW, OLD, ROW, approved, case, commit, dump, file_of, fixed, read, reflect, second, set_row, sign
from openpyxl import load_workbook
from openpyxl.cell.rich_text import CellRichText
from test_anchor_sheet import flat
from test_change_log import DOC


def built(root, name="cr.xlsx"):
    p = root / name
    assert CL.build({"changes": read(root, LEDGER)}, DOC, p, "2027-01-05", "0.1", "試し", root=root) == []
    return p


def rows(ws):
    """{節の名前: [行の値（空のセルを除く）]}。"""
    out, now = {}, None
    for r in range(5, ws.max_row + 1):
        vals = [ws.cell(r, c).value for c in range(1, 6)]
        if vals[0]:
            now = flat(vals[0])
        out.setdefault(now, []).append([flat(v) for v in vals[1:] if v is not None])
    return out


def test_節の中身は_変更のファイルと原本から引く(tmp_path):
    ws = load_workbook(built(case(tmp_path)))["4-1.CR-001 の中身"]
    assert ws.page_setup.orientation == "landscape"
    assert [ws.column_dimensions[c].width for c in "ABCDE"] == [20, 11, 30, 48, 50] == list(DL.SHEET_WIDTHS["change"])
    got = rows(ws)
    assert got["なぜ変えるか"] == [[flat(ROW["reason"] + "。")]]
    assert got["決めてほしいこと"][0] == ["番号", "決めること", "開発側の案", "これで決まるもの"] and got["決めてほしいこと"][1][0] == "確認1"
    assert got["決めてほしいこと"][1][2] == flat("取り出す時点のマスタの名前を入れる。") + flat("決まったこと: 案のとおり")
    assert got["機能の決まりの前と後"][1:] == [["変更1", "受注確定", "（無い。新しく足す）", ADDED], ["変更2", "受注登録", OLD, NEW]]
    assert [r[1:3] for r in got["残す値と今の値"][1:]] == [
        ["商品名", "残す（受注明細に）受注が確定した時点の値"], ["商品のメーカー名", "残さない。今のマスタの値を出す"], ["単価", "今も受注明細に残している。変えない"]]
    assert got["守る原則（受注登録）"][1:] == [
        ["原則1", flat("単価は登録のときにシステムが当てる。営業事務は単価を書き換えない。"), "守る", "単価の残し方は変えない"], ["ほか", "原則2", "関わらない", "—"]]
    assert ["影響1", "画面", "注文履歴", "商品名を、残した値から出す"] in got["影響する所"]
    assert got["受け入れの条件"][1][0] == "条件1" and got["費用・日程・承認"] == [[flat("「2. 影響と承認」のシートに書く。")]]


def test_前の文がある変更だけ_変わる所を太字にし_文字は変えない(tmp_path):
    ws = load_workbook(built(case(tmp_path)), rich_text=True)["4-1.CR-001 の中身"]
    at = {str(ws.cell(r, 2).value): ws.cell(r, 5).value for r in range(5, ws.max_row + 1)}
    rich = at["変更 2"]
    assert isinstance(rich, CellRichText) and flat(rich) == flat(NEW)
    bold = flat("".join(x.text for x in rich if getattr(x, "font", None) is not None and x.font.b))
    assert bold == flat("確定した受注の商品名は、受注に残した値を出す")
    assert not isinstance(at["変更 1"], CellRichText)


def test_太字は_読点で区切った中の_変わらない所には付けない(tmp_path):
    body = {"changes": [{"at": "FN-001", "field": "rules", "before": "明細は 99 行まで、1 明細の数量は 9,999 まで。超える注文は分ける",
                         "after": "明細は 50 行まで、1 明細の数量は 9,999 まで。超える注文は分ける"}]}
    ws = load_workbook(built(case(tmp_path, body=body)), rich_text=True)["4-1.CR-001 の中身"]
    rich = next(ws.cell(r, 5).value for r in range(5, ws.max_row + 1) if ws.cell(r, 2).value == "変更 1")
    assert flat("".join(x.text for x in rich if x.font.b)) == flat("明細は 50 行まで、")


def test_書く物の無い節は出さず_変更が_1_件なら_1_頁に収まる(tmp_path):
    root = case(tmp_path, body={k: [] for k in ("master_values", "principles", "acceptance", "questions", "unchanged")} | {"changes": BODY["changes"][:1]})
    ws = load_workbook(built(root))["4-1.CR-001 の中身"]
    assert list(rows(ws)) == ["なぜ変えるか", "基準にした版", "機能の決まりの前と後", "影響する所", "費用・日程・承認"]
    assert not ws.row_breaks.brk


def test_1_件に_1_枚で_ファイルの無い件と読めない件には足さない(tmp_path):
    root = case(tmp_path)
    doc = read(root, LEDGER)
    doc["items"] += [{**ROW, "id": f"CR-00{i}", "title": f"件 {i}"} for i in (2, 3, 4)]
    dump(root, LEDGER, doc)
    dump(root, CF.path_of("CR-003"), BODY | {"id": "CR-003"})
    (root / CF.path_of("CR-004")).write_text("id: [", encoding="utf-8")
    names = load_workbook(built(root)).sheetnames
    assert [n for n in names if "の中身" in n] == ["4-1.CR-001 の中身", "4-2.CR-003 の中身"]


def test_影響する要件と成果物は_変更のファイルがある件では道具が入れる(tmp_path):
    ws = load_workbook(built(case(tmp_path)))["2.影響と承認"]
    row = next(r for r in ws.iter_rows(values_only=True) if r[0] == "CR-001")
    names = row[1].split("\n")
    assert flat(row[1]).startswith(flat("受注確定・受注登録")) and "工数" not in str(row)
    assert "画面一覧" in names[-1] or "帳票" in flat(row[1])


def test_見た目の検査の指摘が_0_件(tmp_path):
    p = built(case(tmp_path))
    rep = V.Rep(p, tmp_path / "v")
    V.check_xlsx(p, rep)
    assert not [i for i in rep.issues if "中身" in i["where"]]


@pytest.mark.parametrize("propose", ["今の上限のまま継続", "案 A を採用", "A 案", "移行は対象外", "運用で対応。", "次の版で入れるか？", "（別の件で決める）"])
def test_案が漢字で終わっても_見た目の検査の指摘が_0_件(tmp_path, propose):
    ask = lambda a: {"questions": [{"ask": "どうするか", "propose": propose, "stops": "移行の対応表", "answer": a}]}   # noqa: E731
    for n, answer in enumerate(("案のとおり", "")):
        p = built(case(tmp_path / str(n), body=ask(answer)))
        rep = V.Rep(p, tmp_path / f"v{n}")
        V.check_xlsx(p, rep)
        assert not [i for i in rep.issues if "中身" in i["where"]]
        text = flat(next(r for r in rows(load_workbook(p)["4-1.CR-001 の中身"])["決めてほしいこと"] if r[0] == "確認1")[2])
        assert text.startswith(flat(propose)) and "。。" not in text and "？。" not in text and "）。" not in text


def test_残している値の理由が漢字で終わって並んでも_見た目の検査の指摘が_0_件(tmp_path):
    root = case(tmp_path)
    p = root / "specs/design/main/entities/EN-001.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("受注の日の単価を残す（後で単価が変わっても受注の金額は変えない）", "受注の日の単価を保存")
                 + "  - {name: 数量, column: qty, type: integer, snapshot: 当時の数量を保存}\n", encoding="utf-8")
    out = built(root)
    rep = V.Rep(out, tmp_path / "v")
    V.check_xlsx(out, rep)
    assert not [i for i in rep.issues if "中身" in i["where"]]


def test_エンティティの決めで残した値も_もう残している値に出す(tmp_path):
    """残す先の項目の理由は master_values に書くので、snapshot が無い。"""
    root = case(tmp_path)
    p = root / "specs/design/main/entities/EN-001.yaml"
    p.write_text(p.read_text(encoding="utf-8")
                 + "  - {name: 倉庫, column: warehouse_code, type: string(4), master_values: {keep: [倉庫名], into: [出荷時の倉庫名], when: 出荷した時, reason: 出した倉庫を後から確かめるため}}\n"
                 + "  - {name: 出荷時の倉庫名, column: shipped_warehouse_name, type: string(40)}\n", encoding="utf-8")
    text = flat("".join(str(c) for sheet in load_workbook(built(root)) for r in sheet.iter_rows(values_only=True) for c in r if c))
    assert flat("出荷時の倉庫名") in text and flat("出した倉庫を後から確かめるため") in text


def summary(p):
    return {r[0]: r[1:4] for r in load_workbook(p)["3.判断ごとのまとめ"].iter_rows(min_row=5, values_only=True) if r[0]}


@pytest.mark.parametrize("both", [True, False])
def test_やめた件は_承認と判断の前の件数と額に入れず_色も付けない(tmp_path, both):
    root = case(tmp_path, row={"contract": "追加費用", "impact": {**ROW["impact"], "cost_effect": "有", "cost_amount": 300000}}, main=True)
    approved(root) if both else (sign(root), commit(root, main=True))
    was = summary(built(root))
    assert "やめた" not in was and was["承認" if both else "判断の前"] == (1, 1, 300)
    second(root, withdraws=["CR-001"])
    assert "やめた" not in summary(built(root))             # やめる件の承認の前
    approved(root, cid="CR-002")
    p = built(root)
    assert summary(p) == {"承認": (1, 0, 0), "却下": (0, 0, 0), "保留": (0, 0, 0), "判断の前": (0, 0, 0), "やめた": (1, 1, 300)}
    for name in ("1.変更の一覧", "2.影響と承認"):
        cells = {r[0].value: r[0].fill.fgColor.rgb for r in load_workbook(p)[name].iter_rows(min_row=5) if r[0].value}
        assert cells["CR-001"] == cells["CR-002"]


def test_中身のシートを足しても_台帳の前の_3_枚は変わらない(tmp_path):
    need = {"impact": {**ROW["impact"], "requirements": ["FN-005", "FN-001"]}}
    a, b = built(case(tmp_path / "a", row=need)), built(case(tmp_path / "b", row=need, file=False))
    for name in ("1.変更の一覧", "3.判断ごとのまとめ"):
        x, y = load_workbook(a)[name], load_workbook(b)[name]
        assert [[c.value for c in r] for r in x.iter_rows()] == [[c.value for c in r] for r in y.iter_rows()]
        assert {k: d.width for k, d in x.column_dimensions.items()} == {k: d.width for k, d in y.column_dimensions.items()}


def test_承認した後のシートは_反映しても変わらない(tmp_path):
    root = case(tmp_path, main=True)
    approved(root)
    was = rows(load_workbook(built(root))["4-1.CR-001 の中身"])
    reflect(root)
    p = root / "specs/design/main/screens/SC-07.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("商品.商品名", "受注明細.商品名"), encoding="utf-8")
    assert rows(load_workbook(built(root, "b.xlsx"))["4-1.CR-001 の中身"]) == was


def test_客先に見せる文は_誰が何をするかが分かり_作業のメモを書かない(tmp_path):
    ws = load_workbook(built(case(tmp_path)))["4-1.CR-001 の中身"]
    text = flat("".join(str(c.value) for r in ws.iter_rows() for c in r if c.value))
    assert flat("変わる可能性がある。設計で確かめ、変わる物を知らせる") in text and flat("開発側が、直す試験とやり直す試験を選ぶ") in text
    assert flat("合わせるかを見る") not in text and flat("この中から") not in text


def test_判断の欄は導いた判断を出し_やめた件は反映した版の欄にその番号を出す(tmp_path):
    root = case(tmp_path, main=True)
    approved(root)
    first = lambda: [str(v or "") for v in next(r for r in load_workbook(built(root))["1.変更の一覧"].iter_rows(values_only=True) if r[0] == "CR-001")]   # noqa: E731
    assert first()[8:10] == ["承認", ""]
    doc = read(root, LEDGER)
    doc["items"].append({**ROW, "id": "CR-002", "title": "やめる"})
    dump(root, LEDGER, doc)
    dump(root, file_of("CR-002"), {"id": "CR-002", "base": "spec/v1", "withdraws": ["CR-001"]})
    commit(root, main=True)
    assert first()[8:10] == ["承認", ""]           # やめる件の承認の前
    approved(root, cid="CR-002")
    assert first()[8] == "承認" and flat(first()[9]) == flat("CR-002 でやめた")
    ws = load_workbook(built(root))["4-2.CR-002 の中身"]
    assert ["影響1", "変更の要求", flat("CR-001 確定した受注の商品名を残す"), "やめる（原本に入れない）"] in rows(ws)["影響する所"]


def test_却下した件は_判断の欄に却下と出る(tmp_path):
    root = case(tmp_path, main=True)
    sign(root, "発注元", "発注元の PM", "2027-01-09", verdict="却下")
    set_row(root, decision="")
    row = next(r for r in load_workbook(built(root))["1.変更の一覧"].iter_rows(values_only=True) if r[0] == "CR-001")
    assert row[8] == "却下"


# ---- 原則の「いつから・由来」
P2, P2_NEW = "同じ注文を 2 件にしない。", "同じ注文を 2 件にしない。電話の注文は受付番号で見分ける。"
CHANGED = {"principles": [{"at": "FN-001", "number": 2, "effect": "変える", "how": "x"}, {"at": "FN-001", "number": 1, "effect": "守る", "how": "x"}],
           "changes": [{"at": "FN-001", "field": "principles", "before": P2, "after": P2_NEW}]}


def test_いつからは_反映した変更が変えたか足した原則にだけ出る(tmp_path):
    root = case(tmp_path, body=CHANGED)
    basis = lambda: {p["number"]: p["basis"] for p in FA.load(root).row("FN-001")["principles"]}   # noqa: E731
    was = basis()
    approved(root)
    fixed(root)
    assert basis() == was            # 後の文が原本に入っていなければ、版を書いても出さない
    fixed(root, "")
    reflect(root)
    freeze(root, "spec/v2")
    assert basis() == was            # 反映した版を書くまでは出さない
    fixed(root)
    assert basis() == was | {2: was[2] + "\n第 2 版から（CR-001 で変更）"}
    fixed(root, "要件定義書 1.1")
    assert basis()[2].endswith("\n要件定義書 1.1 から（CR-001 で変更）")


def test_いつからは_足した原則では追加と出て_承認の無い変更からは出ない(tmp_path):
    body = {"principles": [{"at": "FN-001", "number": 3, "effect": "足す", "how": "x"}],
            "changes": [{"at": "FN-001", "field": "principles", "after": "登録した人を必ず残す。"}]}
    root = case(tmp_path, body=body)
    reflect(root)
    fixed(root, "spec/v1")
    assert CF.since(root) == {}
    fixed(root, "")
    approved(root)
    fixed(root, "spec/v1")
    assert CF.since(root) == {("FN-001", "3"): "第 1 版から（CR-001 で追加）"}


def test_いつからが出ても_機能要件のシートの列と幅と_ほかの升は変わらない(tmp_path):
    from test_anchor_sheet import book, sheet
    root = case(tmp_path, body=CHANGED)
    approved(root)
    reflect(root)
    old = sheet(book(root))
    fixed(root)
    new = sheet(book(root))
    size = lambda ws: ({k: d.width for k, d in ws.column_dimensions.items()}, ws.max_column, ws.max_row, ws.page_setup.orientation)   # noqa: E731
    assert size(new) == size(old)
    diff = {c.coordinate: (old[c.coordinate].value, c.value) for r in new.iter_rows() for c in r if c.value != old[c.coordinate].value}
    assert len(diff) == 1
    (was, now), = diff.values()
    assert now == was + "\n第 2 版から（CR-001 で変更）"
