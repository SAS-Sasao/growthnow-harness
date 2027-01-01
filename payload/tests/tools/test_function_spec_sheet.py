"""機能仕様のシート（業務ごとの基本設計書）: 1 件を 1 行にし、改行をスライドの決まり（line_breaks）に合わせる。

決まり: 「。」の後は必ず改行する・「、」は 1 行に入らないときだけ・語の途中では折らない。文は 1 字も変えない。
Excel の 1 行の高さの上限（409pt）を超える行は作らない。検査（visual_check の E10・E11）は、直した所だけを致命にする。
"""
import pathlib
import random
import re
import types

import pytest
import yaml

pytest.importorskip("openpyxl")
pytest.importorskip("budoux")

from openpyxl import load_workbook

import common_scan as UIP
import design_books as DB
import doc_layout as DL
import func_design as FD
import line_breaks as LB
import visual_check as V

LEAD = ("業務「受注」の機能を、目的・使う人と場面・処理の流れ・扱うデータ・業務ルール・他の機能との関わり・例外の順に言葉で説明する。"
        "言葉で伝わりにくい所は、この後の図と表のシートで補う（処理の流れの F1… は図と表と同じ ID）。"
        "1 つずつの機能・画面の中身は、この後のシートと詳細設計書にある。")
SP = {
    "purpose": "医療機関から電話・FAX・メール・Web・EDI で届く注文を受注として登録し、契約単価の当てはめと販売許可確認と与信確認を通して確定か保留にする。 "
               "確定した受注は出荷指示へ渡す。",
    "users": "営業事務は、電話・FAX・メールで受けた注文を受注登録の画面から登録し、EDI から取り込めなかった注文を取込エラー注文一覧から直して登録する。"
             "医療機関担当者は、医療機関向けの Web 注文の画面（パソコンとスマートフォン）から注文を出す。",
    "flow": [{"step": "電話・FAX・メールの注文は、営業事務が受注登録の画面で入れる（医療機関・納品先・商品・数量・希望納品日・緊急受注の印・受け方）"},
             "EDI の注文は、ファイルを 15 分ごとに取り込み、注文ごとに受注にする。取り込めない注文は取込エラーとして残す",
             "明細ごとに、受注日に合う契約単価か標準単価を当てる"],
    "data": "受注と受注明細を作る。状態は受注明細ごとに持ち、登録・保留・確定・出荷指示済・一部出荷・出荷確定と移る。",
    "rules": ["受注日に合う承認済みの契約単価を当て、無ければ標準単価を当てる。どちらも無ければ保留にする（単価適用）",
              "高度管理医療機器の明細は、受注日に有効な販売許可が医療機関に無ければ、その明細の登録を拒否する（販売許可確認）"],
    "relations": ["出荷指示・出荷実績: 確定した受注明細から出荷指示を作り、出荷実績を受けて一部出荷・出荷確定にする",
                  "医療機関マスタ登録・商品マスタ登録・契約単価登録: 医療機関・納品先・販売許可・与信限度・商品・契約単価を読む"],
    "exceptions": ["与信の限度を超える（限度の登録が無い請求先を含む） → 保留にし、経理の課長の承認で確定する。受注を受けた日の翌営業日から知らせる",
                   "矢印の無い例外は、行の全体を内容の列に書く"],
}
# 改行で割れてはいけない語（原本に出る回数と、行の中に丸ごと出る回数が同じ）
WORDS = ["受注", "医療機関", "出荷指示", "取込エラー", "販売許可", "緊急受注", "契約単価", "営業事務", "スマートフォン", "15 分", "EDI"]


def build(tmp_path, sp, lead=LEAD, name="bp.xlsx"):
    bk = DB.Book("基本設計書", [("案件", "試し")], [], "")
    bk.items("機能仕様", lead, FD.spec_rows(sp))
    p = tmp_path / name
    bk.finish(p, "2026-12-31", "原本から作った。")
    return p


def sheet(p):
    wb = load_workbook(p)
    return wb[next(n for n in wb.sheetnames if n.endswith("機能仕様"))]


def records(ws):
    """[(項目, [[B〜D の値], …])]。項目の名前は全部の行にある（同じ名前が続く行が 1 つの項目）。"""
    out = []
    for r in range(5, ws.max_row + 1):
        label = ws.cell(r, 1).value
        vals = [ws.cell(r, c).value for c in (2, 3, 4) if ws.cell(r, c).value is not None]
        if not out or label != out[-1][0]:
            out.append((label, []))
        out[-1][1].append([str(v) for v in vals])
    return out


def group_rows(ws) -> list[list[int]]:
    """項目ごとの行の番号。"""
    out = []
    for r in range(5, ws.max_row + 1):
        if not out or ws.cell(r, 1).value != ws.cell(out[-1][-1], 1).value:
            out.append([])
        out[-1].append(r)
    return out


def texts(ws):
    return [(c.coordinate, str(c.value)) for row in ws.iter_rows(min_row=5, min_col=2, max_col=4) for c in row if c.value is not None]


def bare(t: str) -> str:
    return re.sub(r"\s", "", t)


def flat(row):
    return [bare(v) for v in row]


def test_1_件が_1_行になる(tmp_path):
    ws = sheet(build(tmp_path, SP))
    assert [ws.cell(4, 1).value, ws.cell(4, 2).value] == ["項目", "内容"]
    got = records(ws)
    assert [k for k, _ in got] == ["目的", "使う人と場面", "処理の流れ", "扱うデータ", "業務ルール", "他の機能との関わり", "例外"]
    by = dict(got)
    assert [len(by[k]) for k, _ in got] == [1, 1, 3, 1, 2, 2, 2]
    assert [r[0] for r in by["処理の流れ"]] == ["F1", "F2", "F3"]
    assert [r[0] for r in by["業務ルール"]] == ["1", "2"]
    assert [bare(r[0]) for r in by["他の機能との関わり"]] == [bare("出荷指示・出荷実績"), bare("医療機関マスタ登録・商品マスタ登録・契約単価登録")]
    assert bare(by["例外"][0][0]) == bare("与信の限度を超える（限度の登録が無い請求先を含む）") and by["例外"][0][1].startswith("保留にし")
    assert len(by["例外"][1]) == 1   # 区切りの無い行は、分けずに書く


def test_句点の後は必ず改行する(tmp_path):
    ws = sheet(build(tmp_path, SP))
    for at, v in texts(ws) + [("A2", ws["A2"].value)]:
        for line in v.split("\n"):
            assert "。" not in line.rstrip("。）) 　"), (at, line)
    assert len(ws["A2"].value.split("\n")) >= 3


def test_語の途中で折らない(tmp_path):
    ws = sheet(build(tmp_path, SP))
    source = [LEAD] + [x if isinstance(x, str) else x["step"] for k, v in SP.items() for x in ([v] if isinstance(v, str) else v)]
    lines = [ln for _, v in texts(ws) + [("A2", ws["A2"].value)] for ln in v.split("\n")]
    for w in WORDS:
        assert sum(ln.count(w) for ln in lines) == sum(t.count(w) for t in source), w
    assert any("\n" in v for _, v in texts(ws))   # 折り返しが起きた上で
    for at, v in texts(ws):
        for line in v.split("\n"):
            assert not line[:1] in DL.NO_LINE_START, (at, line)


def test_文は前後で_1_字も変わらない(tmp_path):
    ws = sheet(build(tmp_path, SP))
    flow = [x if isinstance(x, str) else x["step"] for x in SP["flow"]]
    want = [SP["purpose"], SP["users"]]
    want += [t for i, x in enumerate(flow, 1) for t in (f"F{i}", x)]
    want += [SP["data"]]
    want += [t for i, x in enumerate(SP["rules"], 1) for t in (str(i), x)]
    want += [t for x in SP["relations"] for t in x.split(": ", 1)]
    want += [t for x in SP["exceptions"] for t in x.split(" → ", 1)]
    assert bare("".join(v for _, v in texts(ws))) == bare("".join(want))
    assert bare(ws["A2"].value) == bare(LEAD)


def test_長い案件でも_どの行も_Excel_の上限を超えない(tmp_path):
    """行の高さは仕上げ（finish の grow_wrapped_rows）が決め直すので、ここでは上限と中身の収まりだけを見る（書いた高さそのものは見ない）。"""
    long = "".join(f"{i} 番目の確認として、営業事務は受注の内容と与信の残りと販売許可を確かめてから確定する。" for i in range(1, 61))
    noperiod = "、".join(f"受注明細の {i} 番の項目" for i in range(1, 200))
    sp = dict(SP, data=long, rules=[long, noperiod], exceptions=[f"{noperiod} → {long}"])
    p = build(tmp_path, sp)
    ws = sheet(p)
    widths = DL.col_widths(ws)
    anchors, _ = DL.merges(ws)
    for r in range(5, ws.max_row + 1):
        assert ws.row_dimensions[r].height and ws.row_dimensions[r].height <= DL.MAX_ROW_PT, r
        for c in (2, 3, 4):
            cell = ws.cell(r, c)
            if cell.value is None:
                continue
            need = DL.cell_need_pt(ws, cell, DL.avail_width(widths, anchors, r, c))
            assert need <= ws.row_dimensions[r].height and need < DL.MAX_ROW_PT, (cell.coordinate, need)
    by = dict(records(ws))
    assert len(by["扱うデータ"]) > 1 and [r[0] for r in by["業務ルール"] if len(r) == 2] == ["1", "2"]   # 続きの行に番号は付けない
    assert bare("".join("".join(r) for r in by["扱うデータ"])) == bare(long)
    got = V.run(tmp_path, [str(p)], tmp_path / "v", pdf=False, html=False)
    assert [i for f in got["files"] for i in f["issues"] if i["code"] in ("E2", "E10", "E11")] == []


def issues(tmp_path, p):
    got = V.run(tmp_path, [str(p)], tmp_path / "v", pdf=False, html=False)
    return [(i["level"], i["code"], i["where"]) for f in got["files"] for i in f["issues"]], got["notes"]


def test_検査は_正しい本では黙る(tmp_path):
    found, notes = issues(tmp_path, build(tmp_path, SP))
    assert [x for x in found if x[1] in ("E2", "E4", "E8", "E9", "E10", "E11")] == []
    assert not any("改行" in n for n in notes)


def test_検査は_直した所を壊した本では知らせる(tmp_path):
    p = build(tmp_path, SP)
    wb = load_workbook(p)
    ws = wb["1.機能仕様"]
    rule = next(c for row in ws.iter_rows(min_row=5) for c in row if str(c.value).startswith("受注日に合う"))
    rule.value = str(rule.value).replace("\n", "")   # 「。」の後の改行を消す
    data = next(c for row in ws.iter_rows(min_row=5) for c in row if str(c.value).startswith("受注と受注明細"))
    data.value = "受注と受\n注明細を作る。"            # 熟語の途中で折る
    ws["A2"] = "機能を説明する。順に書く。"
    wb.save(p)
    found, _ = issues(tmp_path, p)
    assert ("fatal", "E11", f"シート「1.機能仕様」 {rule.coordinate}") in found
    assert ("fatal", "E10", f"シート「1.機能仕様」 {data.coordinate}") in found
    assert ("fatal", "E11", "シート「1.機能仕様」 A2") in found


def test_検査は_ほかの表は件数を出すだけ(tmp_path):
    bk = DB.Book("基本設計書", [("案件", "試し")], [], "")
    bk.table("一覧", "一覧を示す。", [("名前", 20, "text"), ("内容", 40, "text"), ("備考", 20, "text")],
             [["受注", "受注を登録する。与信を確認する", "受\n注明細"]])
    p = tmp_path / "t.xlsx"
    bk.finish(p, "2026-12-31", "原本から作った。")
    found, notes = issues(tmp_path, p)
    assert [x for x in found if x[1] in ("E10", "E11")] == []
    assert any("語の途中の改行 1 升" in n and "「。」の後の改行なし 1 升" in n for n in notes), notes


def test_題の下の説明の文は_どのシートでも同じ決まりで改行する(tmp_path):
    lead = "業務の一覧を示す。関わる要件の列で要件との対応を確かめ、詳しい設計は詳細設計書の列から開く。"
    bk = DB.Book("基本設計書", [("案件", "試し")], [], "")
    bk.table("業務の概要", lead, [("種類", 9, "short"), ("名前", 30, "text"), ("何をするか", 46, "text")], [["機能", "受注登録", "受注を登録する"]])
    text = bk.wb["1.業務の概要"]["A2"].value
    assert text.split("\n")[0] == "業務の一覧を示す。" and bare(text) == bare(lead)


def test_行を先に切る関数は_語の途中で折らず_句点の後で改行する():
    t = "言葉で伝わりにくい所は、この後の図と表のシートで補う。取込エラー注文一覧から直して登録する。"
    out = DL.hard_wrap(t, 30)
    lines = out.split("\n")
    assert lines[[i for i, x in enumerate(lines) if x.endswith("補う。")][0] + 1].startswith("取込エラー")
    assert all(DL.dwidth(x) <= 30 for x in lines), lines
    for w in ("シート", "取込エラー", "注文一覧", "登録"):
        assert any(w in x for x in lines), (w, lines)
    assert bare(out) == bare(t)


def test_1_件_1_行の表は_ほかのシートからも呼べて_表紙の目次とそろう(tmp_path):
    bk = DB.Book("基本設計書", [("案件", "試し")], [], "")
    bk.items("機能要件", "機能ごとの要件を示す。", [("受注登録", [("no", "1", "受注を登録する。"), ("pair", "与信", "確認する"), ("full", "以上")])])
    p = tmp_path / "x.xlsx"
    bk.finish(p, "2026-12-31", "原本から作った。")
    ws = load_workbook(p)["1.機能要件"]
    assert records(ws) == [("受注登録", [["1", "受注を登録する。"], ["与信", "確認する"], ["以上"]])]
    assert ws.print_title_rows == "$4:$4"
    assert DB.toc_mismatches(p) == []


def test_検査は_行をまたぐ括弧の中の句点を_改行の漏れにしない(tmp_path):
    rule = ("別のファイルで同じ伝票番号の注文が届いた（病院の送り直し・送り間違い）ときは、受注を増やさず、"
            "前の注文の結果（受付の番号と、前の回に病院へ返した受注番号と、取り込んだ日時と、取り込んだファイルの名前と、取り込んだ明細の数。取り消し済なら不可）で返す")
    p = build(tmp_path, dict(SP, rules=[rule]))
    cell = next(v for _, v in texts(sheet(p)) if v.startswith("別のファイル"))
    assert "\n" in cell and not any(x.endswith("明細の数。") for x in cell.split("\n"))   # 括弧の中の「。」では改行しない
    found, _ = issues(tmp_path, p)
    assert [x for x in found if x[1] in ("E10", "E11")] == []


def test_機能仕様のシートは_見出しの行を固定する(tmp_path):
    assert sheet(build(tmp_path, SP)).freeze_panes == "A5"


def test_機能仕様のシートは_紙の幅に合わせて縮めても_字が小さくならない(tmp_path):
    ws = sheet(build(tmp_path, SP))
    # 幅を紙に合わせて印刷するので、列の幅の合計が大きいほど紙の字が小さくなる（116 で 10pt の字が約 8.4pt）
    assert sum(ws.column_dimensions[c].width for c in "ABCD") <= 116


def test_行を先に切る関数は_折った所の半角の空白も落とさない():
    t = "成果物の客先レビューの完了の条件: (1) 残り（完了・対応しない以外の指摘）が 0 件 (2) 重要度「高」の指摘は、直した後の再レビューで確認済み（確認日がある）"
    for width in range(24, 90):
        assert DL.hard_wrap(t, width).replace("\n", "") == t, width


def test_新しい案件の_画面の型と共通部品の雛形は_そのまま検査に通る(tmp_path):
    yaml = pytest.importorskip("yaml")
    doc = yaml.safe_load((pathlib.Path(DB.__file__).parent.parent / "templates/standards/ui-parts.yaml").read_text(encoding="utf-8"))
    m = types.SimpleNamespace(y={UIP.STEM: doc}, screen_details={}, openapi={}, name=lambda i: i)
    bk = DB.Book("画面一覧", [("案件", "試し")], [], "")
    DB.ui_sheets(bk, m, {"name": "画面の型と共通部品", "lead": "画面の型と共通部品を示す。"}, "")
    p = tmp_path / "ui.xlsx"
    bk.finish(p, "2026-12-31", "原本から作った。")
    assert any("使いやすさ" in str(c.value) for ws in load_workbook(p) for row in ws.iter_rows() for c in row)   # 縦に並べた「項目・内容」の表がある
    found, _ = issues(tmp_path, p)
    assert [x for x in found if x[0] == "fatal"] == []


# 1 列に入りきらない続きの語。道具が折るしかないので、書いた人は直せない
LONG_WORDS = ["医療機関マスタメンテナンスアプリケーション", "クレジットカードオーソリゼーションサービス",
              "高度管理医療機器等販売業貸与業許可の確認", "インターネットバンキングシステムメンテナンス"]


def test_列に入らない長い語は_列の中で折り_検査は致命にしない(tmp_path):
    p = build(tmp_path, dict(SP, relations=[f"{w}: 受け渡しの内容を読む" for w in LONG_WORDS]))
    heads = [r[0] for r in dict(records(sheet(p)))["他の機能との関わり"]]
    assert [h.replace("\n", "") for h in heads] == LONG_WORDS
    assert all(LB.zen(line) <= 16 for h in heads for line in h.split("\n")), heads
    found, _ = issues(tmp_path, p)
    assert [x for x in found if x[1] in ("E10", "E11")] == []


def test_列に入る語の途中の改行は_折った所が長い語でも知らせる(tmp_path):
    p = build(tmp_path, dict(SP, relations=[f"{LONG_WORDS[0]}: 受注明細の内容を読む"]))
    wb = load_workbook(p)
    ws = wb["1.機能仕様"]
    body = next(c for row in ws.iter_rows(min_row=5) for c in row if c.value == "受注明細の内容を読む")
    body.value = "受注明\n細の内容を読む"
    wb.save(p)
    found, _ = issues(tmp_path, p)
    assert ("fatal", "E10", f"シート「1.機能仕様」 {body.coordinate}") in found


def test_URL_は_1_行に入れば割らず_長いときは斜線の後で折る(tmp_path):
    short = "https://www.nta.go.jp/taxes/keigen.htm"
    long = "https://www.example.co.jp/" + "/".join(f"section-{i}-of-the-guide" for i in range(1, 9))
    rules = [f"税率の区分は国税庁の案内の頁を読んで決め、年に 1 度の見直しの前に確かめる {short}",
             f"接続の仕様は次の頁を見る {long} を読んでから登録する"]
    p = build(tmp_path, dict(SP, rules=rules))
    cells = [v for _, v in texts(sheet(p)) if "http" in v or "section-" in v]
    assert len(cells) == 2
    assert any(short in line for line in cells[0].split("\n")), cells[0]
    for line, after in zip(cells[1].split("\n"), cells[1].split("\n")[1:]):
        if "section-" in after.split("/")[0]:   # URL の途中で折った行の前は、斜線で終わる
            assert line.rstrip().endswith("/"), cells[1]
    assert not any(x.rstrip().endswith("https:") for x in cells[1].split("\n"))
    assert [c.replace("\n", "") for c in cells] == rules
    found, _ = issues(tmp_path, p)
    assert [x for x in found if x[1] in ("E10", "E11")] == []


def test_項目の列と見出しは_内容の列と同じ字下げ(tmp_path):
    ws = sheet(build(tmp_path, SP))
    cells = [ws["A4"], ws["B4"]] + [ws.cell(r, 1) for r in range(5, ws.max_row + 1) if ws.cell(r, 1).value]
    assert {(c.alignment.indent, c.alignment.horizontal) for c in cells} == {(DB.ST.excel_pad(), "left")}


def test_折った所の半角の空白を落とさない(tmp_path):
    head = "EDI の注文の与信の確かめで、同じ請求先の受注を画面で同時に登録・承認していて 5 秒待っても始められない"
    ws = sheet(build(tmp_path, dict(SP, exceptions=[f"{head} → 次の回に取り直す"])))
    cell = dict(records(ws))["例外"][0][0]
    assert "\n" in cell and cell.replace("\n", "") == head, repr(cell)


def test_等号で始まる文は_数式にしない(tmp_path):
    ws = sheet(build(tmp_path, dict(SP, rules=["=SUM(A1) と書かれた欄は、そのまま文字で残す", "=A2"])))
    cells = [c for row in ws.iter_rows(min_row=5) for c in row if str(c.value).startswith("=")]
    assert len(cells) == 2 and all(c.data_type == "s" for c in cells)


def test_手順の文が空なら_番号の隣に横線を出す(tmp_path):
    ws = sheet(build(tmp_path, dict(SP, flow=["受ける", {"id": "F9", "step": ""}])))
    assert dict(records(ws))["処理の流れ"] == [["F1", "受ける"], ["F9", DB.EMPTY]]


def test_括弧の途中から始まる升は_括弧の中の句点を改行の漏れにしない():
    assert LB.cell_breaks("取り消し済なら不可。確認中は返さない）の結果を返す")[1] == []


# 頁をまたいだ続きの先頭でも、何の項目の続きかが分かるように、全部の行に項目の名前を書く（601。了承した見本の案 B）
LABELS = ["目的", "使う人と場面", "処理の流れ", "扱うデータ", "業務ルール", "他の機能との関わり", "例外"]
FAINT = "56636F"   # 2 行目からの項目の名前の字の色（見本と同じ）


def test_項目の名前は全部の行にあり_項目の列は縦に結合しない(tmp_path):
    ws = sheet(build(tmp_path, SP))
    assert [ws.cell(r, 1).value for r in range(5, ws.max_row + 1)] == [k for k, n in zip(LABELS, [1, 1, 3, 1, 2, 2, 2]) for _ in range(n)]
    assert [str(m) for m in ws.merged_cells.ranges if m.min_col == 1 and m.max_col == 1] == []


def test_項目の名前は_2_行目から薄い字で太くしない(tmp_path):
    ws = sheet(build(tmp_path, SP))
    head = ws["A4"].font
    for rows in group_rows(ws):
        top, rest = ws.cell(rows[0], 1), [ws.cell(r, 1) for r in rows[1:]]
        assert (top.font.b, top.font.color.rgb[-6:]) == (True, head.color.rgb[-6:]), top.coordinate
        for c in rest:
            assert (c.font.b, c.font.color.rgb[-6:], c.font.sz, c.font.name) == (False, FAINT, top.font.sz, top.font.name), c.coordinate
        assert {(c.fill.fgColor.rgb, c.alignment.indent, c.alignment.horizontal, c.alignment.vertical) for c in rest} <= {
            (top.fill.fgColor.rgb, top.alignment.indent, top.alignment.horizontal, top.alignment.vertical)}


def test_薄い字は_項目の地の色の上で読める(tmp_path):
    """白黒で刷っても読めるように、字と地の明るさの比は 4.5 対 1 以上（WCAG 2.1 の 1.4.3）。"""
    ws = sheet(build(tmp_path, SP))
    rows = next(r for r in group_rows(ws) if len(r) > 1)
    c = ws.cell(rows[1], 1)

    def lum(rgb):
        v = [int(rgb[-6:][i:i + 2], 16) / 255 for i in (0, 2, 4)]
        v = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]

    a, b = sorted((lum(c.font.color.rgb), lum(c.fill.fgColor.rgb)), reverse=True)
    assert (a + 0.05) / (b + 0.05) >= 4.5


def test_項目の列は_同じ項目の行の間に線を引かない(tmp_path):
    ws = sheet(build(tmp_path, SP))
    for rows in group_rows(ws):
        for r in rows:
            b = ws.cell(r, 1).border
            assert (b.top is not None and b.top.style is not None) == (r == rows[0]), ("上", r)
            assert (b.bottom is not None and b.bottom.style is not None) == (r == rows[-1]), ("下", r)


def test_分けて続く行にも項目の名前を書く(tmp_path):
    long = "".join(f"{i} 番目の確認として、営業事務は受注の内容と与信の残りと販売許可を確かめてから確定する。" for i in range(1, 61))
    ws = sheet(build(tmp_path, dict(SP, data=long)))
    rows = next(r for r in group_rows(ws) if ws.cell(r[0], 1).value == "扱うデータ")
    assert len(rows) > 1 and {ws.cell(r, 1).value for r in rows} == {"扱うデータ"}


def test_上限で分けるときは_句点で終わる行の後で切る(tmp_path):
    # 1 文が 2 行。分ける所を「。」の後に寄せないと、文の 1 行目で切れる
    sentence = "営業事務は、受注の内容と与信の残りと販売許可の有効な期間と納品先の受け入れの時間と緊急の印を画面で確かめてから確定する。"
    ws = sheet(build(tmp_path, dict(SP, data=sentence * 60)))
    parts = [r[0] for r in dict(records(ws))["扱うデータ"]]
    assert len(parts) > 1 and all(x.endswith("。") for x in parts[:-1]), [x[-10:] for x in parts]


def test_例外は_最初の矢印で起きることとすることに分ける(tmp_path):
    ws = sheet(build(tmp_path, dict(SP, exceptions=["与信を超える → 保留にする → 課長が承認する"])))
    head, body = dict(records(ws))["例外"][0]
    assert head == "与信を超える" and body.replace("\n", "") == "保留にする → 課長が承認する"


def test_番号の列は中央に寄せる(tmp_path):
    ws = sheet(build(tmp_path, SP))
    nums = [ws.cell(r, 2) for r in range(5, ws.max_row + 1) if re.fullmatch(r"F?\d+", str(ws.cell(r, 2).value or ""))]
    assert len(nums) == len(SP["flow"]) + len(SP["rules"]) and {c.alignment.horizontal for c in nums} == {"center"}


def test_URL_のすぐ後ろで折った行は_検査が知らせない(tmp_path):
    rules = ["消費税の税率の区分は、国税庁の軽減税率の案内の頁 https://www.nta.go.jp/taxes/keigen.htm の表に合わせ、月に 1 回見直す。",
             "公表サイト（https://www.invoice-kohyo.nta.go.jp/）で登録番号を確かめ、合わなければ保留にする。"]
    p = build(tmp_path, dict(SP, rules=rules))
    cells = [v for _, v in texts(sheet(p)) if "https://" in v]
    assert [c.replace("\n", "") for c in cells] == rules and all("\n" in c for c in cells), cells
    found, _ = issues(tmp_path, p)
    assert [x for x in found if x[0] == "fatal"] == []


def test_URL_を混ぜた文を道具が折った結果に_検査は_1_件も出さない():
    heads = ["税率は国税庁の頁", "公表サイト（", "詳しい手順は社内の案内", "接続の仕様は次の頁を見る", "登録番号は「公表サイト", "参考"]
    urls = ["https://www.nta.go.jp/taxes/keigen.htm", "https://www.invoice-kohyo.nta.go.jp/", "http://example.jp/a?id=10&x=y",
            "https://www.example.co.jp/" + "/".join(f"section-{i}-of-the-guide" for i in range(1, 8))]
    tails = ["の表に合わせ、月に 1 回見直す。", "で登録番号を確かめ、合わなければ保留にする。", "を読んでから受注を登録する。", "。取り込めない注文は保留にする。",
             "に書いた手順で、営業事務が与信の残りと販売許可を確認する。", "、または電話で確認する"]
    rand = random.Random(586)   # 同じ文を毎回作る
    bad = []
    for _ in range(600):
        head, url, tail = rand.choice(heads), rand.choice(urls), rand.choice(tails)
        head += "" if head.endswith(("（", "サイト")) else rand.choice(["", " "])
        close = "）" if "（" in head else "」" if "「" in head else ""
        text = head + url + close + ("" if close or tail[0] in "。、" else rand.choice(["", " "])) + tail
        per = rand.choice([16, 37, 45])
        cell = "\n".join(DB._item_lines(text, per))
        assert cell.replace("\n", "") == text, cell
        if any(LB.cell_breaks(cell, per)):
            bad.append((per, cell, LB.cell_breaks(cell, per)))
    assert len(bad) == 0, (len(bad), bad[:3])


def test_薄い字の色が様式に無い案件でも_項目の名前を書ける(monkeypatch):
    """様式（templates/style.yaml）を案件で直している・古い版のままの案件には color.repeat が無い。色の名前がそのまま入ると、
    本を書く所で落ちる。"""
    from openpyxl import Workbook

    import doc_style as ST
    old = dict(ST.load(), color={k: v for k, v in ST.load()["color"].items() if k != "repeat"})
    monkeypatch.setattr(ST, "load", lambda path=None: old)
    ws = Workbook().active
    ws.cell(1, 1, "業務ルール")
    ST.excel_repeat_labels(ws, 1, 3, 1)
    assert ws.cell(2, 1).value == "業務ルール" and ws.cell(2, 1).font.color.rgb.endswith("56636F")
    assert ST.is_repeat(ws.cell(2, 1)) and not ST.is_repeat(ws.cell(1, 1))


# 引用符なしの「[相手: 内容]」は、YAML では 1 組の辞書になる。辞書でも中身を落とさない（backlog 600）
UNQUOTED = """
purpose: [注文を受注にする, 補足: 与信の範囲で確定する]
users: [営業事務: 受注を登録する]
flow: [注文を受ける, 与信を確かめる: 限度を超えたら保留にする]
data: [受注: 作る]
rules: [単価適用: 契約単価が無ければ標準単価を当てる]
relations: [出荷: 確定した受注を出荷指示に載せる, 請求: 出荷した受注を請求の元にする]
exceptions: [与信を超える: 保留にして承認へ回す, 同じ受注を直した → 後の人に知らせる: 読み直させる]
"""


def test_引用符なしの_相手と内容_は_2_つの列に出る(tmp_path):
    ws = sheet(build(tmp_path, yaml.safe_load(UNQUOTED)))
    got = {k: [flat(row) for row in v] for k, v in records(ws)}
    assert got["他の機能との関わり"] == [["出荷", bare("確定した受注を出荷指示に載せる")], ["請求", bare("出荷した受注を請求の元にする")]]
    assert got["例外"] == [["与信を超える", bare("保留にして承認へ回す")],
                         [bare("同じ受注を直した"), bare("後の人に知らせる: 読み直させる")]]


def test_引用符なしで辞書になった行は_どの項目でも消えない(tmp_path):
    ws = sheet(build(tmp_path, yaml.safe_load(UNQUOTED)))
    got = {k: bare("".join("".join(row) for row in v)) for k, v in records(ws)}
    for name, t in (("目的", "補足: 与信の範囲で確定する"), ("使う人と場面", "営業事務: 受注を登録する"),
                    ("処理の流れ", "与信を確かめる: 限度を超えたら保留にする"), ("扱うデータ", "受注: 作る"),
                    ("業務ルール", "単価適用: 契約単価が無ければ標準単価を当てる")):
        assert bare(t) in got[name], (name, got[name])
