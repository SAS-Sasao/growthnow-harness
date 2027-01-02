"""表の列の幅: 長い文と短い文が同じ表に混ざっても、HTML の表の列が潰れない（visual_check T1）。

短い見本の文では通り、案件の長い文で初めて崩れる。要件の文書の案件と設計の原本も持つ案件から頁を作り、できた表の文の升を
長い文と並の長さの文に置き換えて撮る。置き換え方は 3 通り（1 列おきに長くする 2 通りと、概要や説明の 1 列だけを長くする 1 通り。
1 列だけが長いと、隣の短い列が潰れる）。同じ種類の表は 1 回だけ撮る。"""
import collections
import pathlib
import re

import pytest
import yaml

import render
import visual_check as V
from test_design_books import DESIGN
from test_origins import INQUIRIES
from test_render import make
from test_visual_check import _chromium, many_business_project

LONG = "電話・FAX で受けた注文を受注として登録するときの入力の誤りを減らし、確定までの時間を短くするために確かめる" * 2
MID = "取引先の担当者と窓口"
NOWRAP = "システム要件定義書 3-1 業務要件"   # 折り返さない列（章・文書の名前）は、実の案件では長い
KEEP = re.compile(r'class="[^"]*\b(c-id|c-num|c-short|ft-no)\b')   # 番号・数・短い値の列は、長い文が入らない
PROSE_HEAD = re.compile(r"概要|説明|内容|目的|処理|理由|備考")
MODES = ("even", "odd", "one")
ROW = re.compile(r"<tr\b[^>]*>(?:(?!<tr\b|<table\b).)*?</tr>", re.S)
CELL = re.compile(r"<(td|th)\b([^>]*)>((?:(?!<t[dhr]\b|<table\b).)*?)</\1>", re.S)


def plain(body: str) -> str:
    return re.sub(r"<[^>]+>", "", body).strip()


def one_column(table: str) -> int:
    """1 列だけを長くするときの列: 見出しが概要・説明などの列。無ければ、いま文がいちばん長い列。"""
    size = collections.Counter()
    for row in ROW.findall(table):
        for col, (tag, attrs, body) in enumerate(CELL.findall(row)):
            if tag == "th" and PROSE_HEAD.search(plain(body)):
                return col
            if tag == "td" and not KEEP.search(attrs):
                size[col] += len(plain(body))
    return max(size, key=size.get, default=0)


def pour_table(table: str, mode: str) -> str:
    """表の文の升を置き換える。長くする列を長い文、ほかを並の長さの文にする。"""
    one = one_column(table)

    def row(m):
        col = -1

        def cell(c):
            nonlocal col
            col += 1
            attrs = c.group(2)
            if c.group(1) == "th" or not plain(c.group(3)):
                return c.group(0)
            if mode == "one" and "c-short" in attrs:
                return f"<td{attrs}>{NOWRAP}</td>"
            if KEEP.search(attrs):
                return c.group(0)
            long_ = col == one if mode == "one" else col % 2 == (mode == "odd")
            return f"<td{attrs}>{LONG if long_ else MID}</td>"
        return CELL.sub(cell, m.group(0))
    return ROW.sub(row, table)


def tables(text: str) -> list[tuple[int, int]]:
    """いちばん外の表の (始まり, 終わり)。中の表は外の表に含める。"""
    out, depth, start = [], 0, 0
    for m in re.finditer(r"<table\b|</table>", text):
        if m.group(0) == "</table>":
            depth -= 1
            if depth == 0:
                out.append((start, m.end()))
        else:
            start = m.start() if depth == 0 else start
            depth += 1
    return out


def pour(text: str, mode: str, new: list[tuple[int, int]]) -> str:
    """new の表だけを置き換えて残し、ほかの表は外す。畳んだ表は開く。"""
    out, last = [], 0
    for a, b in tables(text):
        out += [text[last:a], pour_table(text[a:b], mode) if (a, b) in new else ""]
        last = b
    return "".join([*out, text[last:]]).replace("<details", "<details open")


def poured(out: pathlib.Path, seen: set) -> list[str]:
    """out の頁のうち、まだ撮っていない種類の表がある物を、置き換え方ごとに書き出す。"""
    pages = []
    for page in sorted(out.rglob("*.html")):
        if ".pour-" in page.name:
            continue
        text, new = page.read_text(encoding="utf-8"), []
        for a, b in tables(text):
            if kinds := kinds_of(text[a:b]) - seen:
                seen |= kinds
                new.append((a, b))
        for mode in MODES if new else ():
            path = page.with_name(f"{page.stem}.pour-{mode}.html")
            path.write_text(pour(text, mode, new), encoding="utf-8")
            pages.append(str(path))
    return pages


def kinds_of(text: str) -> set[str]:
    """表の種類（class と見出しの並び）。"""
    out = set()
    for m in re.finditer(r'<table([^>]*)>(.*?)</thead>', text, flags=re.S):
        cls = re.search(r'class="([^"]*)"', m.group(1))
        out.add((cls.group(1) if cls else "") + "|" + "|".join(re.sub(r"<[^>]+>", "", h) for h in re.findall(r"<th\b[^>]*>(.*?)</th>", m.group(2), re.S)))
    return out


def projects(tmp: pathlib.Path) -> list[pathlib.Path]:
    (tmp / "a").mkdir()
    (tmp / "b").mkdir()
    linked = dict(DESIGN)
    linked["docs/01-requirements/shared/inquiries.yaml"] = yaml.safe_dump(INQUIRIES, allow_unicode=True)
    return [many_business_project(tmp / "a"), make(tmp / "b", linked)]


@pytest.mark.needs_chromium
@pytest.mark.skipif(not _chromium(), reason="Playwright の Chromium が無い")
def test_長い文と短い文が混ざっても_HTML_の表の列は潰れない(tmp_path):
    seen, narrow = set(), []
    for root in projects(tmp_path):
        render.render(root, root / "deliverables", today="2026-12-19")
        rep = V.run(root, poured(root / "deliverables", seen), root / "shots", pdf=False)
        narrow += [(f["file"], i["msg"]) for f in rep["files"] for i in f["issues"] if i["code"] == "T1"]
    assert len(seen) >= 40 and any("この文書の章" in k for k in seen), sorted(seen)
    assert narrow == []
