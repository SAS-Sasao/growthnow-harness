"""手順書の HTML と文書内検索の索引（bin/build_docs.py）のテスト。"""
from __future__ import annotations

import json
import sys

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
