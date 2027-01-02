"""「機能要件」のシート（業務ごとの基本設計書）: 誰が・いつ・何のためにと守る原則を、機能ごとのまとまりで出す（tools/anchor_sheet.py）。

形は了承された見本のとおり: 横の紙・5 列（項目・番号・原則・根拠・確かめるシナリオ）・決まりと例外は 1 件 1 行・番号は「原則 1」「決まり 1」「例外 1」。
範囲（project.yaml の anchor_businesses）に入れた業務だけがこの形になり、設定の無い案件と範囲の外の業務は今までの「機能」のシートのまま。
"""
import re

import anchor_sheet as AS
import design_books as DB
import doc_layout as DL
import doc_style as ST
import function_anchor as FA
import line_breaks as LB
import pytest
import render
import visual_check as V
import yaml
from anchor_case import BR, FR, project
from openpyxl import load_workbook

HEADS = ["支える作業", "誰が", "いつ", "何のために", "処理の概要", "守る原則", "決まり", "例外", "入力", "出力", "業務ルール",
         "動かす画面・バッチ", "使うデータ", "関わる要件", "機能詳細設計書"]


def book(root, name="受注"):
    cat = yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))
    pr = yaml.safe_load((root / "project.yaml").read_text(encoding="utf-8"))["project"]
    m = DB.Model(root, cat, pr)
    g = next(g for g in m.businesses() if g["name"] == name)
    d = next(x for x in cat["documents"] if x["id"] == "DOC-D03")
    p = root / "out" / f"{name}.xlsx"
    DB.business_book(m, g, p, f"30-設計/31-基本設計/DOC-D03_基本設計書/{name}.xlsx", "2026-12-31", "0.1", d, None, "試しの案件")
    return p


def sheet(p):
    wb = load_workbook(p)
    return wb[next(n for n in wb.sheetnames if "機能要件" in n)]


def blocks(ws):
    """[(機能の見出し, [(項目, [行の値…])])]。見出しの行は A〜E を結合している。頁の続きの見出しは同じ機能にまとめる。"""
    wide = {m.min_row for m in ws.merged_cells.ranges if (m.min_col, m.max_col) == (1, 5) and m.min_row > 2}
    out = []
    for r in range(4, ws.max_row + 1):
        vals = [ws.cell(r, c).value for c in range(1, 6)]
        if r in wide:
            if not out or out[-1][0] != vals[0]:
                out.append((vals[0], []))
        elif any(v is not None for v in vals):
            if vals[0] is not None and not ST.is_repeat(ws.cell(r, 1)):   # 2 行目からの項目の名前は、同じ項目の続き
                out[-1][1].append((vals[0], []))
            out[-1][1][-1][1].append([v for v in vals[1:] if v is not None])
    return out


def flat(t):
    return re.sub(r"\s", "", str(t))


def test_見本の形で出る(tmp_path):
    ws = sheet(book(project(tmp_path)))
    assert re.fullmatch(r"\d\. 機能要件", ws["A1"].value)
    assert flat(ws["A2"].value) == flat("機能ごとに、誰が・いつ・何のために行う作業かと、守る原則を示す。詳細設計と実装で迷ったら、守る原則に戻って決める。"
                                        "処理の手順・決定表・エラーの扱いは詳細設計書にある。")
    assert ws.page_setup.orientation == "landscape"
    assert [ws.column_dimensions[c].width for c in "ABCDE"] == [20, 11, 54, 32, 42]
    got = blocks(ws)
    assert [h for h, _ in got] == ["1. 受注登録（機能一覧 No.1）", "2. 受注確定（機能一覧 No.5）", "3. 受注一覧（機能一覧 No.6）"]
    items = dict(got[0][1])
    assert [k for k, _ in got[0][1]] == HEADS
    assert items["誰が"] == [["営業事務\n本社（13 名）・営業所（6 か所）"]]
    assert items["守る原則"] == [["番号", "原則", "根拠", "確かめるシナリオ"],
                             ["原則 1", "単価は登録のときにシステムが当てる。\n営業事務は単価を書き換えない。", "発注元の回答（契約の単価の承認）",
                              "・契約の単価を当てる\n※ 書き換えられないことを見るテストは無い"],
                             ["原則 2", "同じ注文を 2 件にしない。", items["守る原則"][2][2], items["守る原則"][2][3]]]
    assert flat(items["守る原則"][2][2]) == "開発側の仮置き（発注元の回答待ち）"
    assert flat(items["守る原則"][2][3]).startswith(flat("・同じ注文を 2 回送っても 1 件になる"))
    assert items["決まり"] == [["番号", "内容"], ["決まり 1", "単価は契約の単価を当てる。\n手で書き換えない"], ["決まり 2", "与信の限度との比べを通す"]]
    assert items["例外"] == [["番号", "内容"], ["例外 1", "与信の限度を超えたら保留にする"]]


def test_見本にだけあった説明と案の印は出さない(tmp_path):
    ws = sheet(book(project(tmp_path)))
    text = "\n".join(str(c.value) for row in ws.iter_rows() for c in row if c.value)
    assert "（案）" not in text and "見本" not in text


def test_まだ選ばれていない原則は_案と出す(tmp_path):
    ws = sheet(book(project(tmp_path, {FR: [("status: 採用\n  - {id: FN-005", "status: 案\n  - {id: FN-005")]})))
    heads = [k for k, _ in blocks(ws)[0][1]]
    assert "守る原則（案）" in heads and "守る原則" not in heads


def test_原則も決まりも無い機能でも作れる(tmp_path):
    ws = sheet(book(project(tmp_path)))
    items = dict(blocks(ws)[2][1])   # 受注一覧
    assert items["守る原則"] == [["（まだ決めていない）"]] and items["決まり"] == [["—"]] and items["例外"] == [["—"]]


@pytest.mark.parametrize("businesses", [None, "[]", "[医療機関マスタ]"])
def test_設定の無い案件と範囲の外の業務は_今までのシートのまま(tmp_path, businesses):
    wb = load_workbook(book(project(tmp_path, None, businesses)))
    name = next(n for n in wb.sheetnames if re.fullmatch(r"\d+\.機能", n))
    assert not any("機能要件" in n for n in wb.sheetnames)
    ws = wb[name]
    text = [str(c.value) for row in ws.iter_rows() for c in row if c.value]
    assert "使う人" in text and "守る原則" not in text and ws.page_setup.orientation == "portrait"


def test_使う人は誰がにまとめ_今までの項目は減らない(tmp_path):
    old = load_workbook(book(project(tmp_path / "a", None, None)))
    ws = old[next(n for n in old.sheetnames if re.fullmatch(r"\d+\.機能", n))]
    before = {ws.cell(r, 1).value: ws.cell(r, 2).value for r in range(5, ws.max_row + 1)}
    after = dict(blocks(sheet(book(project(tmp_path / "b"))))[2][1])   # 受注一覧（どちらも最後のまとまり）
    for k, v in before.items():
        if k and k != "使う人" and v:
            assert flat(after[k][0][0]) == flat(v), k
    assert before["使う人"] in after["誰が"][0][0]


def test_改行の決まりに合い_見た目の検査が鳴らない(tmp_path):
    long = "同じデータを 2 人が同時に直したときは版を比べ、後から保存した人に知らせを出して最新の内容を見てから直させる。先に保存した人の変更は消さない"
    p = book(project(tmp_path, {FR: [("与信の限度との比べを通す]", f"{long}]")]}))
    ws = sheet(p)
    rep = V.Rep(p, p.parent)
    V.check_xlsx(p, rep)
    bad = [i for i in rep.issues if i["code"] in ("E1", "E2", "E5", "E8", "E9", "E10", "E11") and "機能要件" in i["where"]]
    assert bad == []
    assert DL.line_gaps(ws, p.name) == []
    gated = V.gated_cells(ws, p.name, {(c.row, c.column): c.value for row in ws.iter_rows() for c in row if c.value is not None})
    assert len(gated) > 50   # 改行の検査の対象に入っている（鳴らないのが、見ていないためではない）
    assert not [c.coordinate for row in ws.iter_rows(min_row=4) for c in row if c.value and (c.row, c.column) not in gated]   # 見ない升を作らない
    for row in ws.iter_rows(min_row=4):
        for c in row:
            if c.value and ws.cell(c.row, 1).value != "誰が":   # 「誰が」は名前の並び。切れ目は下の試験で見る
                mid, missing = LB.cell_breaks(c.value, gated[(c.row, c.column)])
                assert not mid and not missing, (c.coordinate, c.value)


def test_語の途中の改行を入れると_見た目の検査が鳴る(tmp_path):
    p = book(project(tmp_path))
    wb = load_workbook(p)
    ws = wb[next(n for n in wb.sheetnames if "機能要件" in n)]
    c = next(c for row in ws.iter_rows() for c in row if c.value == "与信の限度との比べを通す")
    c.value = "与信の限\n度との比べを通す"
    wb.save(p)
    rep = V.Rep(p, p.parent)
    V.check_xlsx(p, rep)
    assert any(i["code"] == "E10" and c.coordinate in i["where"] for i in rep.issues)


LONG_STEP = "電話とファクシミリで受けた医療機関からの注文を受注の画面で一件ずつ登録し契約の単価と販売の許可の有無を確かめて控えを残して保管し翌朝の打ち合わせで件数を報告する"


def refold(p, item, old, new):
    """出来たブックの、項目 item の升（始めの機能）の文を書き換え、見た目の検査が知らせた (番号, 所) を返す。"""
    wb = load_workbook(p)
    ws = wb[next(n for n in wb.sheetnames if "機能要件" in n)]
    c = next(ws.cell(r, 2) for r in range(4, ws.max_row + 1) if ws.cell(r, 1).value == item)
    assert old in c.value
    c.value = c.value.replace(old, new)
    wb.save(p)
    rep = V.Rep(p, p.parent)
    V.check_xlsx(p, rep)
    return [i["code"] for i in rep.issues if "機能要件" in i["where"] and c.coordinate in i["where"]]


@pytest.mark.parametrize("item,old,new", [("支える作業", "医療機関", "医療機\n関"), ("支える作業", "受注受付", "受注受\n付"),
                                          ("誰が", "営業事務", "営業事\n務"), ("誰が", "本社（13 名）", "本\n社（13 名）")])
def test_支える作業と誰がを語の途中で折ると_見た目の検査が鳴る(tmp_path, item, old, new):
    p = book(project(tmp_path, {BR: [("label: 電話の注文を登録,", f"label: {LONG_STEP},")]}))
    assert refold(p, item, old, old) == []   # 折り方が正しいうちは鳴らない
    assert "E10" in refold(p, item, old, new)


def test_誰がに名前が続いても_名前の切れ目では鳴らない(tmp_path):
    """人の名前と場所を 1 行に 1 つずつ並べる。漢字の名前が続いても、語の途中の改行とは言わない。"""
    root = project(tmp_path, {FR: [("roles: [営業事務]\n", "roles: [営業事務, 経理の課長, 出荷担当, 倉庫責任者, 委託先の配送業者]\n")]})
    p = book(root)
    assert refold(p, "誰が", "出荷担当\n倉庫責任者", "出荷担当\n倉庫責任者") == []
    assert "E10" in refold(p, "誰が", "倉庫責任者", "倉庫責\n任者")


def test_誰がが頁をまたいで続いても_名前の切れ目では鳴らない(tmp_path):
    """次の頁の頭には機能の見出しと「誰が」の項目の名前を繰り返す。続きの升も、名前の並びとして見る。"""
    roles = ", ".join(f"担当の役割その{i}番" for i in range(1, 120))
    p = book(project(tmp_path, {FR: [("roles: [営業事務]\n", f"roles: [{roles}]\n")]}))
    ws = sheet(p)
    tops = [r for r in range(4, ws.max_row + 1) if str(ws.cell(r, 1).value or "").startswith("1. 受注登録")]
    top = ws.cell(tops[1] + 1, 1)
    assert len(tops) > 1 and top.value == "誰が" and ST.is_repeat(top)   # 「誰が」の途中で頁が変わる例になっている
    rep = V.Rep(p, p.parent)
    V.check_xlsx(p, rep)
    assert [i for i in rep.issues if i["code"] == "E10"] == []
    assert "E10" in refold(p, "誰が", "その3番", "その3\n番")


def test_名前の並びは_名前の切れ目でだけ折る():
    names = "・".join(["受注ヘッダ（作る・読む・更新）", "受注明細（作る・読む・更新）", "医療機関（読む）", "納品先（読む）", "商品（読む）", "契約単価（読む）",
                      "標準単価（読む）", "販売許可（読む）", "利用者（読む）", "税区分（読む）", "受付記録（作る・読む・更新・消す）"])
    got = AS.name_lines(names, 30)
    assert "".join(got) == names and len(got) > 2 and all(LB.zen(x) <= 30 for x in got)
    assert all(x.endswith("・") and x.count("（") == x.count("）") for x in got[:-1])
    assert AS.name_lines("とても長い名前" * 10, 30) != ["とても長い名前" * 10]   # 1 つの名前が 1 行に入らないときは、ふつうの折り方


def long_case(tmp_path, n):
    rules = ", ".join(f"{i} 番目の確認として内容と残りを確かめてから確定する" for i in range(1, n + 1))
    return sheet(book(project(tmp_path, {FR: [("[単価は契約の単価を当てる。手で書き換えない, 与信の限度との比べを通す]", f"[{rules}]")]})))


def test_頁をまたぐ機能は_次の頁の頭に機能の見出しを繰り返す(tmp_path):
    ws = long_case(tmp_path, 60)
    head = "1. 受注登録（機能一覧 No.1）"
    rows = [r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == head]
    breaks = sorted(b.id for b in ws.row_breaks.brk)
    assert len(rows) >= 3 and [r - 1 for r in rows[1:]] == [b for b in breaks if b + 1 in rows]   # 2 つ目からは、改頁のすぐ後
    room = AS.page_room(ws)
    tops = [1] + [b + 1 for b in breaks] + [ws.max_row + 1]
    for a, b in zip(tops, tops[1:]):
        assert sum(ws.row_dimensions[r].height or 15 for r in range(a, b)) <= room, (a, b)
    got = dict(blocks(ws)[0][1])
    assert [x[0] for x in got["決まり"][1:]] == [f"決まり {i}" for i in range(1, 61)]   # 欠けも重なりも無い


def test_1_頁に入る機能は途中で切らない(tmp_path):
    ws = sheet(book(project(tmp_path)))
    rows = {}
    for r in range(4, ws.max_row + 1):
        if m := re.match(r"(\d+)\. ", str(ws.cell(r, 1).value or "")):
            rows.setdefault(m.group(1), []).append(r)
    assert {k: len(v) for k, v in rows.items()} == {"1": 1, "2": 1, "3": 1}   # 見出しは 1 回だけ
    assert [b.id + 1 for b in ws.row_breaks.brk] == rows["2"]   # 残りに入りきらない機能は次の頁の頭から、入る機能は続けて置く


def test_箇条の行は別の文として見て_文の途中の改行は今までどおり知らせる():
    assert LB.cell_breaks("・受注は 1 件になる\n・二重の登録を断る\n※ 画面のテストは無い", 30) == ([], [])
    mid, _ = LB.cell_breaks("・受注は 1 件になる\n・二重の登\n録を断る", 30)
    assert len(mid) == 1


@pytest.mark.parametrize("text", ["受注ヘッダと受注明細\n・納品先を更新する", "在庫の引き当てを行い、出荷\n・請求の両方に渡す"])
def test_文の途中の改行は_次の行が箇条の印で始まっていても知らせる(text):
    """箇条とみなすのは、まとまりの 1 行目も箇条の印で始まるときだけ（どの文書でも、文の途中の「・」の前の改行を見逃さない）。"""
    assert len(LB.cell_breaks(text, 30)[0]) == 1


def test_中身は_function_anchor_の引き方から作る(tmp_path):
    """シートに別の引き方を持たない。実装の担当が読む出力（function_anchor.py show）と、客先が読む文書が食い違わない。"""
    root = project(tmp_path)
    a = FA.load(root).row("FN-001")
    got = dict(blocks(sheet(book(root)))[0][1])
    for key, name in (("work", "支える作業"), ("who", "誰が"), ("when", "いつ"), ("why", "何のために")):
        assert flat(got[name][0][0]) == flat("".join(a[key]))


def test_ほかの文書には_機能要件の欄が出ない(tmp_path):
    """原則はシート「機能要件」の 1 か所に出す。システム要件定義書などの表に、欄の名前（main_br・number）のまま並べない。"""
    root = project(tmp_path)
    render.render(root, root / "deliverables", today="2026-12-31", office_fit="off")
    (p,) = (root / "deliverables").rglob("DOC-R02_*.html")
    text = p.read_text(encoding="utf-8")
    for word in ("main_br", "出荷指示を送る前に、変更", "同じ注文を 2 件にしない", "principle"):
        assert word not in text, word
    assert "与信の限度との比べを通す" in text   # 今までの欄は残る


def test_頁の頭の見出しのすぐ下に_中の表の見出しが来ても線の検査が鳴らない(tmp_path):
    hit = 0
    for n in range(18, 40):   # 決まりの行を増やし、「例外」の表の始まりが頁の頭に来る所を探す
        ws = long_case(tmp_path / str(n), n)
        heads = [b.id + 1 for b in ws.row_breaks.brk if ws.cell(b.id + 1, 1).value == "1. 受注登録（機能一覧 No.1）"]
        if any(ws.cell(r + 1, 2).value == "番号" for r in heads):
            hit += 1
            assert DL.line_gaps(ws, "受注.xlsx") == []
            break
    assert hit


def test_中の表の見出しの線を消すと_線の検査が鳴る(tmp_path):
    from openpyxl.styles import Border
    ws = sheet(book(project(tmp_path)))
    r = next(r for r in range(5, ws.max_row + 1) if ws.cell(r, 2).value == "番号")
    ws.cell(r, 2).border = Border()
    ws.cell(r - 1, 2).border = Border()
    assert DL.line_gaps(ws, "受注.xlsx")


@pytest.mark.parametrize("color", ["00FF0000", "00D3DAE0"], ids=["決めに無い色", "行の間の色"])
def test_中の表の見出しの線の色を変えると_線の検査が鳴る(tmp_path, color):
    """どちらの色でもよいのは、機能の見出しのすぐ下に中の表の見出しが来たときだけ。"""
    from copy import copy

    from openpyxl.styles import Side
    ws = sheet(book(project(tmp_path)))
    r = next(r for r in range(5, ws.max_row + 1) if ws.cell(r, 2).value == "番号")
    assert DL.line_gaps(ws, "受注.xlsx") == []
    for row, edge in ((r, "top"), (r - 1, "bottom")):   # 隣り合う 2 つの升の、同じ線
        for col in range(2, 6):
            b = copy(ws.cell(row, col).border)
            setattr(b, edge, Side(style="thin", color=color))
            ws.cell(row, col).border = b
    assert any("色が違う" in why for _, why in DL.line_gaps(ws, "受注.xlsx"))


def test_機能要件のシートも_全部の行に項目の名前を書き_2_行目からは薄い字(tmp_path):
    """機能仕様のシートと同じ決まり。頁をまたいだ続きの先頭でも、何の項目の続きかが分かる。"""
    ws = long_case(tmp_path, 60)
    wide = {m.min_row for m in ws.merged_cells.ranges if (m.min_col, m.max_col) == (1, 5) and m.min_row > 2}
    assert [str(m) for m in ws.merged_cells.ranges if m.min_col == 1 and m.max_col == 1] == []
    seen, page_top, continued = set(), False, 0
    for r in range(4, ws.max_row + 1):
        c = ws.cell(r, 1)
        if r in wide:
            page_top = True
            function = c.value
            continue
        if not any(ws.cell(r, k).value for k in range(2, 6)):
            continue
        assert c.value, r
        key = (function, c.value)
        assert (ST.is_repeat(c), bool(c.font.b)) == ((True, False) if key in seen else (False, True)), (r, c.value)
        if key in seen and not page_top:   # 同じ項目の行の間に線を引かない
            assert not (c.border.top and c.border.top.style) and not (ws.cell(r - 1, 1).border.bottom and ws.cell(r - 1, 1).border.bottom.style), r
        continued += bool(page_top and key in seen)
        seen.add(key)
        page_top = False
    assert continued >= 1
    assert DL.line_gaps(ws, "受注.xlsx") == []

    def lum(rgb):
        v = [int(rgb[-6:][i:i + 2], 16) / 255 for i in (0, 2, 4)]
        v = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]

    faint = next(ws.cell(r, 1) for r in range(4, ws.max_row + 1) if ws.cell(r, 1).value and ST.is_repeat(ws.cell(r, 1)))
    a, b = sorted((lum(faint.font.color.rgb), lum(faint.fill.fgColor.rgb)), reverse=True)
    assert (a + 0.05) / (b + 0.05) >= 4.5
