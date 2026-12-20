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
