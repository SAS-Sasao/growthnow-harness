"""スライドの文の改行の質（オーナー指摘 115・131）: 句読点で改行する・文節で折る・文末・検査 P6〜P11。"""
import pymupdf
import pytest
from pptx import Presentation
from pptx.util import Emu, Inches

import line_breaks as LB
import render_slides as rs

TEXT = "受注から請求までの業務を、新しいシステムで 1 本につなぎ、医療機関の担当者からの問合せ（FN-048）に 15 分以内に答えられるようにする。"


@pytest.mark.parametrize("per", [8, 12, 20, 40])
def test_文節で折った行をつなぐと元の文に戻り_語の途中で折らない(per):
    lines = LB.wrap(TEXT, per)
    assert "".join(lines) == TEXT                                  # 字を落とさない（空白も）
    assert all(LB.zen(ln.rstrip()) <= per for ln in lines)
    assert LB.judge(lines, "body", per, TEXT) == [] or per == 8    # 8 字は「担当者からの問合せ」の文節が入らない
    joined = "⏎".join(lines)
    for word in ("システム", "FN-048", "15 分", "問合せ"):
        assert word in joined                                      # カタカナ語・ID・数と単位・熟語は切らない


def test_行の長さをならして最後の行だけ短く残さない():
    t = "発注元の情報システム部が、問合せ一覧を受け取って回答する。"
    lines = LB.wrap(t, 26)
    assert len(lines) == 2 and min(len(x) for x in lines) >= 8     # 26 字 + 3 字ではなく、ならした 2 行


def test_検査は語の途中_短い最後の行_行頭の禁則_長い行を拾う():
    codes = lambda lines, kind="body", text=None: [c for c, _ in LB.judge(lines, kind, None, text)]  # noqa: E731
    assert codes(["要件定義の期間中に発注", "元へ送る"]) == ["P6"]                  # 熟語の途中
    assert codes(["新しいシステムに切り替えてデータを移", "す"]) == ["P6", "P7"]    # 1 字だけの最後の行
    assert "P8" in codes(["請求の単価を確かめる", "、そのあとで送る"])              # 行頭の読点
    assert codes(["あ" * 46]) == ["P9"] and codes(["あ" * 46], "lead") == []        # 本文 45 字・冒頭の文 55 字
    assert codes(["あ" * 31], "cell") == ["P9"] and codes(["あ" * 33], "title") == ["P9"]
    assert codes(["基", "本", "設", "計"]) == []                                   # 1 字ずつの縦書きは見ない
    assert codes(["システムから 15 ", "分ごとに受け取る"], text="システムから 15 分ごとに受け取る") == ["P6"]   # 数と単位の間
    assert codes(["発注元の PM・", "開発側の PM"], text="発注元の PM・開発側の PM") == []                    # 「・」の後はよい
    assert codes(["ステアリング", "会議"]) == [] and codes(["新しい画面で注文", "する"]) == ["P6", "P7"]   # 語が最後の行に来るのはよい・送り仮名だけは切れ端


def test_括弧は短ければ_1_つの塊_1_行に入らなければ中の文節で折る():
    assert LB.wrap("担当者（Web で注文する）の確認", 10) == ["担当者", "（Web で注文する）の", "確認"]   # 括弧ごと次の行へ
    lines = LB.wrap("（受注から請求までのつなぎ）", 7)
    assert "".join(lines) == "（受注から請求までのつなぎ）" and lines[0] == "（受注から"
    assert LB.judge(lines, "cell", 7, "（受注から請求までのつなぎ）") == []
    assert LB.wrap("（受注・マスタ）", 5) == ["（受注・", "マスタ）"]


def test_textbox_は文節の区切りで改行を入れ_見積もりの行の数と合う():
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    w = Inches(3)
    tb = rs.textbox(s, 0, 0, w, Inches(2), TEXT, pt=12)
    p = tb.text_frame.paragraphs[0]
    parts = p.text.split("\v")
    assert len(parts) >= 2 and "".join(parts) == TEXT
    assert len(parts) == rs.est_lines(TEXT, w - Inches(0.08), 12)
    # 1 行に入る文は改行を入れない（呼ぶ側の折り目を崩さない）
    tb2 = rs.textbox(s, 0, 0, Inches(6), Inches(0.4), "短い文。", pt=12)
    assert "\v" not in tb2.text_frame.text


def test_表の列は_1_行_30_字を超えないよう細くし_余りをほかの列へ回す():
    ws = rs.col_ws(rs.W - 2 * rs.MARGIN, [1, 6, 1], rs.SIZES["table"])
    cap = int(rs.Pt(rs.SIZES["table"]) * LB.CELL_MAX * 1.04) + Inches(0.14)
    assert max(ws) <= cap and ws[0] > (rs.W - 2 * rs.MARGIN) / 8   # 広い列は上限まで、細い列は広がる
    assert rs.table_height([["あ" * 80, "い", "う"]], [1, 6, 1], rs.W - 2 * rs.MARGIN) > rs.HEAD_H


def test_描いた行から図形ごとの行を取り出して検査する(tmp_path):
    prs = Presentation()
    prs.slide_width, prs.slide_height = rs.W, rs.H
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    tb.name = "本文の例"
    tb.text_frame.text = "要件定義の期間中に発注元へ送る"
    prs.save(tmp_path / "a.pptx")
    doc = pymupdf.open()
    page = doc.new_page(width=Emu(rs.W).pt, height=Emu(rs.H).pt)
    page.insert_text((76, 88), "要件定義の期間中に発注", fontname="japan", fontsize=12)   # 描き手が熟語の途中で折った
    page.insert_text((76, 104), "元へ送る", fontname="japan", fontsize=12)
    doc.save(tmp_path / "a.pdf")
    issues, st = LB.check_deck(tmp_path / "a.pptx", tmp_path / "a.pdf")
    assert st["shapes"] == 1
    assert [(i["slide"], i["shape"], i["code"]) for i in issues] == [(1, "本文の例", "P6")]
    assert "発注⏎元へ" in issues[0]["msg"]


def test_1_行に入らない語は字の数をそろえて分け_英語は語の間で折ってよい():
    assert LB.wrap("スマートフォン", 6.5) == ["スマート", "フォン"]
    assert LB.wrap("フェーズゲート", 6) == ["フェーズ", "ゲート"]
    assert LB.judge(["と OpenID", "Connect で"], "cell", 10, "と OpenID Connect で") == []


# ---------------------------------------------------------------- 改行の決まり・箇条書き・文末（オーナー指摘 131）
def test_句点の後で改行し_括弧の中では改行せず_閉じ括弧は前の行に付ける():
    assert LB.wrap("受注を受ける。出荷を指示する。", 40) == ["受注を受ける。", "出荷を指示する。"]
    assert LB.wrap("状態を変える（戻さない。消さない。）。次へ進む。", 60) == ["状態を変える（戻さない。消さない。）。", "次へ進む。"]
    t = "決めた。」と記録する。残りは次の回。"
    assert "".join(LB.wrap(t, 60)) == t and not any(x.startswith(("」", "）", "。")) for x in LB.wrap(t, 60))


def test_読点は_1_行に入らないときの改行の位置にする():
    t = "受注の内容を確かめ、在庫を引き当て、倉庫へ出荷を指示する。"
    lines = LB.wrap(t, 20)
    assert "".join(lines) == t and all(x.endswith(("、", "。")) for x in lines) and all(LB.zen(x) <= 20 for x in lines)
    for ch in LB.BREAK_ALWAYS:          # 必ず改行する字は、1 行に入るときも改行する
        assert LB.wrap(f"あい{ch}うえ", 40) == [f"あい{ch}", "うえ"]


def test_読点を優先すると行が増えるときは_文節だけで折る():
    t = "レビューア: 文書を読み、指摘を書く（依頼に返す）"
    assert len(LB.wrap(t, 16)) <= len(LB.wrap(t, 16, breaks=""))
    assert "".join(LB.wrap(t, 16)) == t


def test_改行の決まりの検査は_題と下の帯の注記を見ない():
    ch = LB.BREAK_ALWAYS[0]
    line = [f"受注を受ける{ch}出荷を指示する"]
    assert [c for c, _ in LB.judge(line, "body", None)] == ["P10"]
    assert LB.judge(line, "title", None) == [] and LB.judge(line, "note", None) == []
    assert LB.wrap(line[0], 40, breaks="") == line


def test_文末は_箇条書きと文の升を句点にそろえ_語句には付けない():
    assert LB.end_maru("出荷を指示する") == "出荷を指示する。"
    for x in ("済んでいる。", "対象は次のとおり：", "—", "", "よいか？", "決めた（DS-01。）"):
        assert LB.end_maru(x) == x
    assert LB.maru_if_sentence("在庫が足りないときは出荷を止める") == "在庫が足りないときは出荷を止める。"
    assert LB.maru_if_sentence("締めの後は訂正できない（DP-04）") == "締めの後は訂正できない（DP-04）。"
    for x in ("受注の登録", "AWS 東京", "上げる", "要件にした", "1,200", "—", "情報システム部"):
        assert LB.maru_if_sentence(x) == x


def test_箇条書きは_文字の印でなく段落の箇条書きにし_文末をそろえる(tmp_path):
    import yaml
    from pptx.oxml.ns import qn
    root = tmp_path / "case"
    (root / "docs").mkdir(parents=True)
    (root / "docs/points.yaml").write_text(yaml.safe_dump(
        {"items": [{"id": "PT-01", "text": "受注は画面から登録する"}, {"id": "PT-02", "text": "出荷は倉庫の指示に合わせる。"}]},
        allow_unicode=True), encoding="utf-8")
    prs = Presentation(rs.build_template(tmp_path / "t.pptx"))
    deck = rs.Deck(prs, "DOC-X01", "試しの文書")
    rs.r_points(deck, root, {"type": "points", "source": "docs/points.yaml", "title": "決めたこと {n} 件", "key": "text"})
    boxes = [sh for s in prs.slides for sh in s.shapes if sh.name == "箇条書き"]
    paras = [p for b in boxes for p in b.text_frame.paragraphs if p.text.strip()]
    assert len(paras) == 2
    for p in paras:
        assert p._p.pPr.find(qn("a:buChar")).get("char") == "・"
        assert int(p._p.pPr.get("marL")) == -int(p._p.pPr.get("indent")) > 0
        assert not p.text.startswith("・") and "。" in p.text
    assert [c for s in prs.slides for c, _ in LB.ending_issues(s)] == []


def test_文末の漏れの検査は_箇条書きと表の文の升を拾う():
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = rs.textbox(s, 0, 0, Inches(4), Inches(1), "受注は画面から登録する", pt=12, name="箇条書き")
    g = s.shapes.add_table(3, 2, 0, Inches(2), Inches(6), Inches(1))
    for (i, j), v in {(0, 0): "項目", (0, 1): "決め事", (1, 0): "在庫", (1, 1): "在庫が足りないときは出荷を止める",
                      (2, 0): "締め", (2, 1): "月末"}.items():
        g.table.cell(i, j).text = v
    got = LB.ending_issues(s)
    assert [t for _, t in got] == ["受注は画面から登録する", "在庫が足りないときは出荷を止める"] and tb is not None


def test_1_行だけで入らない表の行は_文の区切りで続きの行に分ける():
    ws = rs.col_ws(rs.W - 2 * rs.MARGIN, [1, 3], rs.SIZES["table"])
    row = ["排他", "対象の行を先に取る。" * 60]
    avail = (rs.TABLE_ROOM - rs.BODY_TOP - rs.HEAD_H) / rs.ROW_SCALE
    out = rs.split_tall_row(row, ws, rs.SIZES["table"], avail)
    assert len(out) >= 2 and "".join(r[1] for r in out) == row[1]
    assert out[1][0] == "排他（続き）" and all(rs.row_height(r, ws, rs.SIZES["table"]) <= avail for r in out)
    assert rs.split_tall_row(["a", "短い。"], ws, rs.SIZES["table"], avail) == [["a", "短い。"]]


def test_PJ_の運営の節の冒頭の文は丸で終える(tmp_path):
    import yaml
    import render_slides as rs
    from pptx import Presentation
    tpl = rs.build_template(tmp_path / "t.pptx")
    prs = Presentation(str(tpl))
    deck = rs.Deck(prs, "DOC-X01", "試しの文書")
    deck.front = False
    (tmp_path / "docs").mkdir()
    rows = [{"aspect": "納期", "goal": "期日に出す", "criteria": "遅れが無い", "measure": "日付を見る", "when": "受入の承認の時", "basis": "決定の記録 No.1"}]
    (tmp_path / "docs/plan.yaml").write_text(yaml.safe_dump({"project_goals": {"items": rows}}, allow_unicode=True), encoding="utf-8")
    rs.r_manage(deck, tmp_path, {"part": "project_goals", "source": "docs/plan.yaml"})
    leads = [x.text_frame.text for d in deck.slides for x in d["slide"].shapes if x.has_text_frame and x.name == "冒頭の文"]
    assert leads and all(t.rstrip().endswith("。") for t in leads), leads


def _deck(tmp_path):
    import render_slides as rs
    from pptx import Presentation
    prs = Presentation(str(rs.build_template(tmp_path / "t.pptx")))
    deck = rs.Deck(prs, "DOC-X01", "試しの文書")
    deck.front = False
    return rs, prs, deck


def test_描いた_PDF_で下の帯に届く字と重なる字を見つける(tmp_path):
    import pymupdf
    import visual_check as V
    rs, prs, deck = _deck(tmp_path)
    base = len(prs.slides)   # 様式に入っている見本の枚
    for _ in range(2):
        deck.add("図・表", "題", detail="DOC-R01 第 1 部")
    pptx = tmp_path / "x.pptx"
    prs.save(pptx)
    doc = pymupdf.open()
    w, h = prs.slide_width / 12700, prs.slide_height / 12700
    band = rs.NOTE_TOP / 12700
    for _ in range(base):
        doc.new_page(width=w, height=h)
    ok = doc.new_page(width=w, height=h)
    ok.insert_text((40, 200), "本文の行", fontname="japan", fontsize=14)
    ng = doc.new_page(width=w, height=h)
    ng.insert_text((40, band + 20), "下まで伸びた行", fontname="japan", fontsize=14)
    ng.insert_text((40, 200), "図の中の字", fontname="japan", fontsize=14)
    ng.insert_text((60, 201), "重ねた凡例の字", fontname="japan", fontsize=14)
    pdf = tmp_path / "x.pdf"
    doc.save(pdf)
    got = V.layout_issues(pptx, pdf)
    assert {(c, n) for c, n, _ in got} == {("P3", base + 2), ("P12", base + 2)}, got


def test_長い集計表は続きの枚に分け_合計の行だけを残さない(tmp_path):
    rs, prs, deck = _deck(tmp_path)
    avail = int((rs.TABLE_ROOM - rs.BODY_TOP - rs.HEAD_H) / rs.ROW_SCALE / rs.row_height(["使う人", "1"], [rs.Inches(3), rs.Inches(3)], rs.SIZES["table"]))
    rows = [[f"使う人{i}", "1"] for i in range(avail)] + [["計", str(avail)]]
    made = rs.paged_table(deck, "画面の数", ["使う人", "計"], rows, [3, 3], width=rs.Inches(6), strong_last=True)
    assert len(made) == 2
    last = next(x.table for x in made[-1].shapes if x.has_table)
    assert len(last.rows) >= 3 and last.cell(len(last.rows) - 1, 0).text == "計"
    for slide in made:
        for x in slide.shapes:
            if x.has_table:
                assert x.top + x.height <= rs.TABLE_ROOM


def test_URL_の後ろの閉じ括弧と句読点も_幅に数えて折る():
    """URL の後ろの「）。」は URL の行に付ける。付けた後の長さが指定の幅を超えないように、付ける前に幅を比べる（backlog 629）。"""
    url = "https://example.com/aa/bb"
    text = f"出典は公開の頁（{url}）。次の文もある。"
    for cut in (True, False):
        for half in range(int(LB.zen(url) * 2) + 6, 80):
            per = half / 2
            lines = LB.wrap_keeping_urls(text, per, cut=cut)
            assert "".join(lines) == text
            assert all(LB.zen(x.rstrip()) <= per for x in lines), (cut, per, lines)
