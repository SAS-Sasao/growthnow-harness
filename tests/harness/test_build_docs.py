"""手順書の HTML と文書内検索の索引（bin/build_docs.py）のテスト。"""
from __future__ import annotations

import json
import re
import sys
import urllib.parse

import pytest

import build_docs

MD = """# 見本の手順書

冒頭の文。

## 2 回目以降（改訂）

回答・議事録が来たときの手順。

```claude 案件のリポジトリ
/pj --mode 改訂
```

### 取り込み

| 置き場所 | 道具 |
|---|---|
| minutes | intake |

""" + "## 長い節\n\n" + "あ" * 500 + """

<details id="s-対応表" markdown="1">
<summary>対応表</summary>

| 元 | 先 |
|---|---|
| 旧い章 | [新しい頁](./sample.md) |

</details>
"""


@pytest.fixture
def docs(tmp_path, monkeypatch):
    d = tmp_path / "docs"
    d.mkdir()
    (d / "sample.md").write_text(MD, encoding="utf-8")
    monkeypatch.setattr(build_docs, "ROOT", tmp_path)
    monkeypatch.setattr(build_docs, "DOCS", d)
    return d


def run(monkeypatch, *args: str) -> int:
    monkeypatch.setattr(sys, "argv", ["build_docs.py", *args])
    return build_docs.main()


def entries(files) -> list[dict[str, str]]:
    return json.loads(files[build_docs.DOCS / "search-index.json"])


def test_index_has_one_entry_per_section(docs):
    files = build_docs.build()
    got = entries(files)
    assert [e["h"] for e in got] == ["", "2 回目以降（改訂）", "取り込み", "長い節", "対応表"]
    assert {(e["p"], e["t"]) for e in got} == {("sample", "見本の手順書")}
    assert got[0]["x"] == "冒頭の文。"


def test_index_anchors_exist_in_html(docs):
    files = build_docs.build()
    page = files[docs / "sample.html"]
    for e in entries(files):
        if e["a"]:
            assert f'id="{e["a"]}"' in page


def test_index_text_keeps_commands_and_cells_apart(docs):
    got = {e["h"]: e["x"] for e in entries(build_docs.build())}
    assert "/pj --mode 改訂" in got["2 回目以降（改訂）"]
    assert "コピー" not in got["2 回目以降（改訂）"]
    assert got["取り込み"] == "置き場所 道具 minutes intake"
    assert len(got["長い節"]) == build_docs.SNIPPET


def test_index_text_skips_inline_figure(docs):
    """手順書に埋めた図（style と SVG）の中身は索引に入れない。図の下の説明の文は入れる。"""
    (docs / "fig.md").write_text(
        "# 図の頁\n\n## 全体\n\n"
        '<div class="cfig"><style>.cfig .bx{fill:red}</style><svg viewBox="0 0 10 10"><text>箱の名前</text></svg>'
        '<p class="cap">図 1 全体</p></div>\n\n本文の文。\n', encoding="utf-8")
    got = {e["h"]: e["x"] for e in entries(build_docs.build()) if e["p"] == "fig"}
    assert got["全体"] == "図 1 全体 本文の文。"


def test_details_keeps_markdown_and_links(docs):
    page = build_docs.build()[docs / "sample.html"]
    assert '<a href="./sample.html">新しい頁</a>' in page
    assert "<td>旧い章</td>" in page


def test_every_page_has_search_box(docs):
    files = build_docs.build()
    for path, text in files.items():
        if path.suffix == ".html":
            assert 'class="search"' in text and "search-index.json" in text


def test_check_sees_missing_and_stale_index(docs, monkeypatch, capsys):
    assert run(monkeypatch, "--check") == 1
    assert run(monkeypatch) == 0
    assert run(monkeypatch, "--check") == 0
    index = docs / "search-index.json"
    index.write_text("[]\n", encoding="utf-8")
    capsys.readouterr()
    assert run(monkeypatch, "--check") == 1
    out = capsys.readouterr().out
    assert "search-index.json" in out and "1 件が古い" in out
    index.unlink()
    assert run(monkeypatch, "--check") == 1
    assert not index.exists()  # --check は書かない


@pytest.mark.listing
def test_every_md_is_in_the_page_table():
    """docs に頁を足したら、区分と短い名前の表にも足す。"""
    assert sorted(build_docs.ORDER) == sorted(p.stem for p in build_docs.DOCS.glob("*.md"))


def test_menu_splits_readers_and_opens_only_the_current_page(docs):
    (docs / "guide-req.md").write_text("# 要件定義チーム\n\n## 手順\n\n本文。\n\n### 細かい手順\n\n本文。\n", encoding="utf-8")
    (docs / "backlog.md").write_text("# 後でやること\n\n## 残り\n\n手順の残り。\n", encoding="utf-8")
    files = build_docs.build()
    page = files[docs / "guide-req.html"]
    nav = page[page.index("<nav") : page.index("</nav>")]
    assert nav.index("使う人向け") < nav.index("guide-req.html") < nav.index("作る人・オーナー向け") < nav.index("backlog.html")
    assert nav.count('aria-current="page"') == 1 and 'href="./guide-req.html" aria-current="page"' in nav
    assert "#s-手順" in nav and "#s-残り" not in nav
    assert "#s-細かい手順" not in nav and '<h3 id="s-細かい手順">' in page  # メニューは h2 だけ
    top = files[docs / "index.html"]
    main = top[top.index("<main") : top.index("</main>")]
    assert main.index("guide-req.html") < main.index("作る人・オーナー向け") < main.index("backlog.html")
    got = entries(files)
    assert [e["p"] for e in got if not e.get("g")] == ["guide-req"] * 3
    assert [e["p"] for e in got][:3] == ["guide-req"] * 3


def test_trial_usage_page_appears_only_with_records(docs):
    """試しの案件の利用量の頁は、記録のフォルダを消せばメニュー・入口・索引から外れる。"""
    (docs / "backlog.md").write_text("# 後でやること\n\n本文。\n", encoding="utf-8")
    link = "trial-usage/index.html"
    files = build_docs.build()
    assert docs / link not in files
    assert all(link not in text for text in files.values())
    records = docs / "trial-usage" / "records"
    records.mkdir(parents=True)
    row = {"k": "a", "s": "x", "run": "x-1", "at": "2026-01-05T00:00:00Z", "team": "req-team", "stage": "統括（リード）",
           "agent": "lead", "work": "lead", "call": 1, "round": 0, "model": "claude-opus-5-5",
           "n": 1, "sec": 0, "n200": 0, "compact": 0, "in": 1, "out": 1, "read": 1, "w5": 0, "w1": 0}
    (records / "20260105-0000-x.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    files = build_docs.build()
    page = files[docs / link]
    assert 'href="../index.html"' in page and "いずれ外す" in page and "__DATA__" not in page
    top = files[docs / "index.html"]
    assert top.index("作る人・オーナー向け") < top.index(f'href="./{link}"')
    nav = files[docs / "backlog.html"]
    nav = nav[nav.index("<nav") : nav.index("</nav>")]
    assert nav.index("作る人・オーナー向け") < nav.index(f'href="./{link}"')
    assert [e.get("g") for e in entries(files) if e["p"] == "trial-usage/index"] == [1]


def test_番号で始まる太字の段落は_手順の番号の丸で出す(docs):
    """間に打つ物の枠や表が入る手順は、番号つきの一覧にできない。見た目は番号つきの一覧とそろえる。"""
    (docs / "steps.md").write_text("# 手順\n\n**1. 頼む**\n\n```claude 案件のリポジトリ\n/pj\n```\n\n**12. 読む**（1 回だけ）\n\n**強い言葉**で始まる文。\n", encoding="utf-8")
    page = build_docs.build()[docs / "steps.html"]
    assert '<p class="step"><span class="no">1</span><strong>頼む</strong></p>' in page
    assert '<p class="step"><span class="no">12</span><strong>読む</strong>（1 回だけ）</p>' in page
    assert "<p><strong>強い言葉</strong>で始まる文。</p>" in page


def test_手引きの中のリンクは_飛び先がある():
    """見出しを変えると、ほかの頁からの飛び先（#）が切れる。"""
    files = {p.name: text for p, text in build_docs.build().items() if p.suffix == ".html" and p.parent == build_docs.DOCS}
    ids = {name: set(re.findall(r'\bid="([^"]+)"', text)) for name, text in files.items()}
    lost = []
    for name, text in files.items():
        for href in re.findall(r'href="([^"]+)"', text):
            if re.match(r"[a-z]+:", href):
                continue
            path, _, anchor = urllib.parse.unquote(href).partition("#")   # 雛形集のリンクは、日本語の名前を % の形で書く
            path = path.removeprefix("./") or name
            if path in files:
                if anchor and anchor not in ids[path]:
                    lost.append(f"{name} → {href}")
            elif path.endswith(".html") and not (build_docs.DOCS / path).exists():
                lost.append(f"{name} → {href}")
    assert not lost, lost


FIG_MD = """# 図のある頁

本文。

<p class="fig"><a href="./img/x.svg"><img src="./img/x.svg" alt="見本の図" style="width:100%;height:auto"></a></p>
"""


def _fig_zoom():
    import importlib.util
    spec = importlib.util.spec_from_file_location("fig_zoom", build_docs.PAYLOAD / "tools" / "fig_zoom.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_図は案件の文書と同じ部品で拡大縮小でき_本文の幅の中で中央に置く(docs):
    """オーナー 2026-12-25「図の拡大縮小の機能ほしい」「図が左寄せになっている」。
    左寄せの原因: p の max-width:42em が図の段落にも効き、図が本文の幅（1200px の画面で 888px）の左の 672px に詰まっていた。"""
    (docs / "fig.md").write_text(FIG_MD, encoding="utf-8")
    page = build_docs.build()[docs / "fig.html"]
    fz = _fig_zoom()
    assert fz.JS in page                     # 案件の文書（tools/render.py）と同じ JS をそのまま使う（写さない）
    assert "figOverlay" in page and "f.insertBefore(b, f.firstChild)" in page
    css = page[page.index("<style>"):page.index("</style>")]
    assert ".fig-zoom{" in css and "#figOverlay{" in css
    printing = css[css.rindex("@media print"):]
    assert ".fig-zoom" in printing and "#figBar" in printing   # 印刷では拡大の部品を隠す
    # 図の段落は本文の文の幅（42em）に縛らず、図を本文の幅の中で中央に置く
    fig = re.search(r"\.fig\{[^}]*\}", css).group(0)
    assert "max-width:none" in fig
    img = re.search(r"\.fig img\{[^}]*\}", css).group(0)
    assert "margin:0 auto" in img and "display:block" in img and "max-width:100%" in img
    assert "cdn" not in page.lower() and "<script src" not in page   # 外部から読まない


def test_実際の手引きの図のある頁は全部_拡大の部品と中央寄せを持つ():
    files = build_docs.build()
    with_fig = [p for p, text in files.items() if p.suffix == ".html" and 'class="fig"' in text]
    assert len(with_fig) >= 8, with_fig   # guide-start・lead・pj・req・design・build・infra・migration
    fz = _fig_zoom()
    for p in with_fig:
        assert fz.JS in files[p], p.name
    # MD に直に書いたインラインの SVG（.cfig。入口の図）も拡大の入れ物に入れ、図の色の CSS（.cfig の下）を拡大の中でも効かせる
    inline = [p for p, text in files.items() if p.suffix == ".html" and re.search(r'class="cfig[ "]', text)]
    assert inline, "インラインの SVG の図がある頁が無い"
    assert "querySelectorAll('.fig, .cfig')" in fz.JS and "box.className" in fz.JS
    assert 'svg:not([aria-hidden="true"])' in fz.JS   # 記号だけを持つ隠れた svg を図と取り違えない


def test_手引きの図は_拡大できる入れ物に入れる():
    """`![](…)` で置いた図は幅が決まらず、スマホの幅で頁ごと横にはみ出す。`<p class="fig">` に入れると、幅に縮み、拡大もできる。"""
    for path, text in build_docs.build().items():
        if path.suffix == ".html":
            assert "<img" not in re.sub(r'<p class="fig">.*?</p>', "", text, flags=re.S), path.name


def test_表の長い升は_1_文ごとに段を分けて見せる():
    long = "一つ目の文は、置き場所の決まりを長めに書いて、何がどこに入るかを読み手に伝える。（中の。は切らない。）二つ目の文は、版と日付の扱いを書く。最後の文は `a。b` を含めて、道具の名前と検査の番号を添える。"
    page = build_docs.decorate(build_docs.markdown.markdown(f"| 項目 | 内容 |\n|---|---|\n| 短い | 一文だけ。二文目。 |\n| 長い | {long} |\n", extensions=["tables"]))
    before, cell = page.split("長い</td>")
    parts = re.findall(r'<span class="s">(.*?)</span>', cell, re.S)
    assert len(parts) == 3 and parts[1].startswith("（中の。は切らない。）") and "a。b" in parts[2]
    assert 'class="s"' not in before                                       # 短い升はそのまま
    assert re.sub(r"<[^>]+>|\s", "", cell) == re.sub(r"`|\s", "", long)    # 字は変えない


def test_長い升は_閉じ括弧だけの番号の後でも_括弧の中で切らない():
    """「1) …」のような閉じ括弧だけの字で深さが下がったままになると、後の（ ）の中の「。」で切れる。"""
    long = "1) 一つ目は、置き場所の決まりを長めに書いて、何がどこに入るかを読み手に伝える（中の文。続きの文）と書く。2) 二つ目は、版と日付の扱いを書いて、読み手が迷わないようにする。3) 三つ目は、道具の名前と検査の番号を添えて、確かめ方を伝える。"
    parts = re.findall(r'<span class="s">(.*?)</span>', build_docs.sentences(long))
    assert len(parts) == 3 and [p[:2] for p in parts] == ["1)", "2)", "3)"]


@pytest.mark.parametrize("stem", ["guide-cloud"])
def test_横長の図は_狭い画面で縦の図に替わる(stem):
    """幅 1054 の図を 390 の画面に縮めると、12px の字が 4px になる。"""
    text = (build_docs.DOCS / f"{stem}.md").read_text(encoding="utf-8")
    wide = re.findall(r'<div class="wide">\n<p class="fig">.*?src="\./img/([\w-]+)\.svg"', text)
    narrow = re.findall(r'<div class="narrow">\n<p class="fig">.*?src="\./img/([\w-]+)\.svg"', text)
    assert len(wide) == text.count("<img ") / 2 and narrow == [f"{w}-narrow" for w in wide]


def test_設計の頁に_成果物の一覧を手で持たない():
    """文書は目録（documents.yaml）が増やす。手で写した表は 75 件中 36 件が欠けていた。一覧は、目録から作る雛形集に任せる。"""
    text = (build_docs.DOCS / "harness-design.md").read_text(encoding="utf-8")
    assert not re.findall(r"^\| `DOC-[A-Z0-9-]+`", text, re.M)
    assert "](./templates.md)" in text


def test_台帳のほかの頁に_人の発言を写さない():
    """公開の文書には、決めたことと日付だけを書く。"""
    records = {"changelog", "backlog", "methods", "sources",
               "guide-design"}   # 設計の頁の経緯の 1 行は、頁の書き直しで直す。直したら外す
    for p in sorted(build_docs.DOCS.glob("*.md")):
        if p.stem not in records:
            hit = re.findall(r"(?:オーナー|指摘)[^。「」が\n]{0,40}「[^」\n]{8,}」", p.read_text(encoding="utf-8"))
            assert not hit, (p.name, hit)


def test_台帳の頁は_先頭で要点と_引き方が分かる():
    """長い台帳は、先頭に「この頁で分かること」と、どこを見るかの表が無いと、読む所が決まらない。"""
    for stem in ("lessons", "owner-decisions", "backlog"):
        text = (build_docs.DOCS / f"{stem}.md").read_text(encoding="utf-8")
        head = text.split("\n## ")[0]
        assert "この頁で分かること: " in head and "| 読む人 |" in head, stem
        assert 1 <= len(re.findall(r"^- ", head, re.M)) <= 3, stem
        assert not re.search(r"\d\.\d\.\d", text.split("\n", 1)[0]), stem   # 題に版を書かない
