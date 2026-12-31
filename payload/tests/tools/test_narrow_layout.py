"""フォントや描き手に依らず、スマホの幅と紙の幅に収めること。

試しの案件の CI（Ubuntu・Noto CJK・LibreOffice）で、手元（Windows のフォント・本物の Office）では出ない崩れが出た（2026-12-20）:
- スマホの幅で横にスクロールする: 人の呼び名のリンク（a.idl）と参照（a.pref）が折り返さない指定だった
- 「出典と生成」のシートで文字が紙の外に出る: LibreOffice の折り返しが、字体の無い環境で紙の幅を超えた
"""
import render
import doc_layout as DL


def test_狭い画面では_ID_参照_札も折り返す():
    """広い画面では折り返さない（表の列が詰まり、隣のセルが縦に伸びるため）。人の呼び名もこのリンクで出る"""
    src = open(render.__file__, encoding="utf-8").read()
    mobile = src[src.index("@media (max-width:700px){"):]
    mobile = mobile[:mobile.index("\n}\n")]
    assert "a.idl,a.pref,.ref{white-space:normal;overflow-wrap:anywhere}" in mobile


def test_行を先に切る_URL_は割らず_句読点を行頭に置かない():
    url = "https://www.ipa.go.jp/archive/digital/iot-en-ci/jyouryuu/hikinou/ent03-b.html"
    t = f"本表は、独立行政法人情報処理推進機構（IPA）「非機能要求グレード 2018 活用シート」（{url} ）を改変した。" * 2
    out = DL.hard_wrap(t, 40)
    lines = out.split("\n")
    assert url in lines[[i for i, x in enumerate(lines) if url in x][0]]   # URL は 1 行の中にある
    for x in lines:
        assert url in x or DL.dwidth(x) <= 40 + 2   # 句読点を前の行に付けた分の余裕だけ
        assert not x[:1] in DL.NO_LINE_START and not x[-1:] in DL.NO_LINE_END
    assert out.replace("\n", "").replace(" ", "") == t.replace(" ", "")   # 文字は落とさない（改行を入れるだけ）



IPA = "https://www.ipa.go.jp/archive/digital/iot-en-ci/jyouryuu/hikinou/ent03-b.html"


def same(out: str, t: str) -> bool:
    """入れたのは改行だけで、文字は 1 つも変えていない。"""
    return out.replace("\n", "") == t


def test_枠に近い長さの_URL_は_前の語とつながず_開き括弧ごと自分の行に置く():
    """「出典と生成」の行の枠は 88 で、先に 88 の 8 割で切る。URL が前の語とつながると、枠を超えて紙の外に出る。"""
    t = f"本表は、独立行政法人情報処理推進機構（IPA）「非機能要求グレード 2018 活用シート」（{IPA} ）を改変したものである。"
    out = DL.hard_wrap(t, 88 * 0.8)
    lines = out.split("\n")
    (line,) = [x for x in lines if IPA in x]
    assert line.strip() == f"（{IPA} ）"
    assert all(DL.dwidth(x) <= 88 for x in lines) and all(DL.dwidth(x) <= 88 * 0.8 for x in lines if x != line), lines
    assert not any(x.rstrip()[-1:] in DL.NO_LINE_END or x[:1] in DL.NO_LINE_START for x in lines), lines
    assert same(out, t)


def test_枠より長い_URL_は_割らずに_前後の文と別の行に置く():
    long = IPA + "?from=" + "a" * 60
    t = f"詳しい使い方は、公開のページ「{long}」に書いてある手引きを見る。"
    out = DL.hard_wrap(t, 60)
    lines = out.split("\n")
    (line,) = [x for x in lines if "https" in x]
    assert line == f"「{long}」" and all(DL.dwidth(x) <= 60 for x in lines if x != line), lines
    assert same(out, t)


def test_URL_だけの文は_そのまま_1_行():
    for width in (20, 70, 200):
        assert DL.hard_wrap(IPA, width) == IPA
    assert DL.hard_wrap(f"（{IPA}）", 40) == f"（{IPA}）"   # 括弧だけの行を作らない


def test_URL_が_2_つの文は_どちらも割らず_別の行に置く():
    other = IPA.replace("ent03-b", "ent03-b-1")
    t = f"様式は公開のページ（{IPA} ）から、使用条件は別のページ（{other} ）から取った。取った日は表紙に書く。"
    out = DL.hard_wrap(t, 88 * 0.8)
    lines = out.split("\n")
    assert [x.strip() for x in lines if "https" in x] == [f"（{IPA} ）", f"（{other} ）"]
    assert all(DL.dwidth(x) <= 88 for x in lines) and lines[-1] == "取った日は表紙に書く。"
    assert same(out, t)


def test_短い_URL_は_枠に入る限り前後の文とつなぐ():
    t = "手引きは https://example.org/a にある。"
    assert DL.hard_wrap(t, 60) == t


def test_機能仕様のシートの折り方でも_URL_の前の開き括弧を行の終わりに残さない():
    t = f"受け取る形は、相手の公開のページに書いてある（{IPA}）。版が上がったら見直す。"
    lines = DL.LB.wrap_keeping_urls(t, 40)
    assert "".join(lines) == t
    assert not any(x.rstrip()[-1:] in DL.NO_LINE_END for x in lines), lines

def test_幅に上限のあるセルと詳細の欄では_人の呼び名と参照も折り返す():
    """オーナー指摘（2026-12-20 昼）: PJ 計画書の体制の表で、長い人の呼び名（a.idl）が「誰」の列（td.c-refs。max-width あり）から
    隣の列にはみ出して字が重なった。上限のあるセル（参照・長い文・人）と詳細の欄（dl.kv）の中は、広い画面でも折り返す（略さない）"""
    import re
    css = render.CSS
    caps = set(re.findall(r"(td\.[\w.-]+)\{[^}]*max-width:(?!none)", css))
    assert caps >= {"td.c-refs", "td.c-long", "td.c-id.c-person"}
    # 幅は max-content（列の幅は名前の長さで決まり、最小まで細らない）・上限はセルの幅・中は折り返す
    rule = re.search(r"([^{}]*a\.idl[^{}]*)\{display:inline-block;width:max-content;max-width:100%;white-space:normal[^}]*\}", css)
    assert rule, "上限のあるセルの中の a.idl を折り返す指定が無い"
    sels = {s.strip() for s in rule.group(1).split(",")}
    for c in sorted(caps) + ["dl.kv dd"]:
        assert f"{c} a.idl" in sels and f"{c} span.idg" in sels, c   # span.idg = 名前と区切りの「・」の塊
