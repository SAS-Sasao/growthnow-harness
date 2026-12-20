"""スライドの文の改行の質（オーナー指摘 115）: 文節で折る・検査 P6〜P9。"""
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
    assert codes(["新しいシステムに切り替え、データを移", "す"]) == ["P6", "P7"]    # 1 字だけの最後の行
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
