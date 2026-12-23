"""site_links — 生成した文書（deliverables/）か Pages に出す形（build_pages の出力 _site/）のリンク切れを見る。

見るもの:
- 全部の HTML の href・src の相対パス（外のサイト・mailto:・data: 等は除く）が実在のファイルに当たるか。
  #アンカー があれば、先の頁にその id があるか（同じ頁の中の #アンカー も見る）
- 全部の Excel のセルの相対のハイパーリンク（個別の設計書と一覧の間など）が実在のファイルに当たるか
- 名前が _ で始まるフォルダ（_incoming/・_review/ など。人が置いたもの・取り込んだもの）の中のファイルは、リンク元として見ない

_site/ では _ で始まるものを出していないので、そこを指すリンクは「先が無い」になる。意図したリンクは --allow で除く。

使い方:
    python tools/site_links.py deliverables
    python tools/site_links.py _site --allow 'pr/*'
終了コード: 切れたリンクがあれば 1。
"""
from __future__ import annotations

import argparse
import fnmatch
import pathlib
import re
import sys
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")   # http: mailto: data: javascript: など


class _Page(HTMLParser):
    """1 枚の頁の id（と a の name）と、href・src。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: set[str] = set()
        self.links: list[str] = []

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if v is None:
                continue
            if k == "id" or (k == "name" and tag == "a"):
                self.ids.add(v)
            elif k in ("href", "src", "xlink:href"):
                self.links.append(v)


def _page(path: pathlib.Path) -> _Page:
    p = _Page()
    p.feed(path.read_text(encoding="utf-8", errors="replace"))
    p.close()
    return p


def _excel_links(path: pathlib.Path) -> list[tuple[str, str]]:
    """[(シート!セル, 相対のリンク先)]。"""
    from openpyxl import load_workbook
    wb = load_workbook(path)
    out = []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                t = c.hyperlink.target if c.hyperlink is not None else None
                if t and not t.startswith("#") and not SCHEME.match(t):
                    out.append((f"{ws.title}!{c.coordinate}", t))
    return out


def check(base: pathlib.Path, allow: tuple[str, ...] = ()) -> list[str]:
    """切れたリンクの一覧（"頁: リンク（理由）"）。allow は base からの相対パス（リンク先）の glob。"""
    base = base.resolve()
    pages: dict[pathlib.Path, _Page] = {}

    def page_of(p: pathlib.Path) -> _Page:
        if p not in pages:
            pages[p] = _page(p)
        return pages[p]

    def target(src: pathlib.Path, link: str) -> tuple[pathlib.Path, str] | str:
        """(先のファイル, アンカー)。見ない形なら ""。"""
        if not link or link == "#" or SCHEME.match(link) or link.startswith("//"):
            return ""
        u = urlsplit(link)
        path = unquote(u.path)
        dest = src if not path else (base / path.lstrip("/") if path.startswith("/") else src.parent / path)
        dest = dest.resolve()
        if dest.is_dir():
            dest = dest / "index.html"
        return dest, unquote(u.fragment)

    bad: list[str] = []

    def see(src: pathlib.Path, where: str, link: str, anchors: bool) -> None:
        t = target(src, link)
        if t == "":
            return
        dest, frag = t
        rel = dest.relative_to(base).as_posix() if dest.is_relative_to(base) else None
        if rel is not None and any(fnmatch.fnmatch(rel, a) for a in allow):
            return
        name = src.relative_to(base).as_posix() + (f" {where}" if where else "")
        if rel is None:
            bad.append(f"{name}: {link}（出力の外を指す）")
        elif not dest.is_file():
            bad.append(f"{name}: {link}（先のファイルが無い）")
        elif frag and anchors and dest.suffix == ".html" and frag not in page_of(dest).ids:
            bad.append(f"{name}: {link}（先の頁に id が無い）")

    def sources(pattern: str) -> list[pathlib.Path]:
        return sorted(p for p in base.rglob(pattern) if not p.name.startswith("~$")
                      and not any(x.startswith("_") for x in p.relative_to(base).parts[:-1]))

    for p in sources("*.html"):
        for link in page_of(p).links:
            see(p, "", link, True)
    for p in sources("*.xlsx"):
        for where, link in _excel_links(p):
            see(p, where, link, False)
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dir", help="見るディレクトリ（deliverables/ か _site/）")
    ap.add_argument("--allow", action="append", default=[], help="切れていてよいリンク先（dir からの相対の glob。複数可）")
    a = ap.parse_args(argv)
    base = pathlib.Path(a.dir)
    if not base.is_dir():
        print(f"site_links: {base} が無い")
        return 1
    bad = check(base, tuple(a.allow))
    for b in bad:
        print(f"  {b}")
    print(f"site_links: {base} のリンク切れ {len(bad)} 件")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
