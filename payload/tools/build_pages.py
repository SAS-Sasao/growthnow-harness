"""build_pages — 生成した文書（deliverables/）を GitHub Pages に出す形にまとめる。

- main の deliverables/ をサイトの直下に置く
- 開いている PR の deliverables/ を pr/{番号}/ に置き、各ページの先頭に「プレビュー」の帯を入れる
- サイトの直下の index.html の先頭に、プレビューの一覧の帯を入れる

使い方（workflow docs-pages の中で呼ぶ）:
    python tools/build_pages.py --main main/deliverables --preview 12=pr12/deliverables:"要件定義 1 回目" --out _site
"""
from __future__ import annotations

import argparse
import html
import re
import shutil
import sys
from pathlib import Path

STYLE = (
    "position:sticky;top:0;z-index:50;margin:0;padding:.5rem 1rem;font:14px/1.5 system-ui,sans-serif;"
    "background:#5a3d00;color:#fff7e0;border-bottom:1px solid #2b1d00"
)
LINK = "color:#ffe7a3;text-decoration:underline"


def _inject(page: Path, bar: str) -> None:
    s = page.read_text(encoding="utf-8")
    m = re.search(r"<body[^>]*>", s, re.I)
    s = s[: m.end()] + bar + s[m.end():] if m else bar + s
    page.write_text(s, encoding="utf-8")


def preview_bar(number: str, title: str, root: str) -> str:
    t = html.escape(title)
    return (f'<div role="note" style="{STYLE}">プレビュー: 変更の確認依頼 No.{html.escape(number)}「{t}」の文書。'
            f'まだ承認していない。<a style="{LINK}" href="{root}">承認済みの文書（main）へ</a></div>')


def index_bar(previews: list[tuple[str, str]]) -> str:
    if not previews:
        return ""
    items = "・".join(f'<a style="{LINK}" href="pr/{html.escape(n)}/">変更の確認依頼 No.{html.escape(n)} {html.escape(t)}</a>'
                      for n, t in previews)
    return f'<div role="note" style="{STYLE}">レビュー中の文書（プレビュー）: {items}</div>'


# 社内向けの頁（_trace.html など、名前が _ で始まるもの）は Pages に出さない。Pages は誰でも開けるため
INTERNAL = shutil.ignore_patterns("_*")


def build(main: Path | None, previews: list[tuple[str, Path, str]], out: Path) -> int:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / ".nojekyll").write_text("", encoding="utf-8")
    if main and main.is_dir():
        shutil.copytree(main, out, dirs_exist_ok=True, ignore=INTERNAL)
    listed: list[tuple[str, str]] = []
    for number, src, title in previews:
        if not src.is_dir():
            continue
        dst = out / "pr" / number
        shutil.copytree(src, dst, ignore=INTERNAL)
        for page in dst.rglob("*.html"):
            depth = len(page.relative_to(dst).parts) - 1
            _inject(page, preview_bar(number, title, "../" * (depth + 2)))
        listed.append((number, title))
    index = out / "index.html"
    if not index.exists():
        index.write_text('<!doctype html><html lang="ja"><head><meta charset="utf-8">'
                         '<meta name="viewport" content="width=device-width,initial-scale=1"><title>文書</title></head>'
                         '<body><main style="font:16px/1.7 system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem">'
                         '<h1>文書</h1><p>main にはまだ承認した文書が無い。レビュー中の文書は上の帯から開く。</p></main></body></html>',
                         encoding="utf-8")
    bar = index_bar(listed)
    if bar:
        _inject(index, bar)
    print(f"build_pages: main={'あり' if main and main.is_dir() else 'なし'}・プレビュー {len(listed)} 件 → {out}")
    return 0


def main_cli(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--main", type=Path, default=None)
    ap.add_argument("--preview", action="append", default=[], help="番号=ディレクトリ[:題名]")
    ap.add_argument("--out", type=Path, default=Path("_site"))
    a = ap.parse_args(argv)
    previews = []
    for p in a.preview:
        number, _, rest = p.partition("=")
        path, _, title = rest.partition(":")
        previews.append((number, Path(path), title or ""))
    return build(a.main, previews, a.out)


if __name__ == "__main__":
    sys.exit(main_cli())
