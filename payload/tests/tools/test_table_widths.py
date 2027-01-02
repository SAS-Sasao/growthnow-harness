"""表の列の幅: 長い文と短い文が同じ表に混ざっても、HTML の表の列が潰れない（visual_check T1）。

短い見本の文では通り、案件の長い文で初めて崩れる。要件の文書の案件と設計の原本も持つ案件から頁を作り、できた表の文の升を
長い文と並の長さの文に置き換えて撮る（1 列おきに長くする組を 2 通り。どの列が長くても、隣の列が潰れないことを見る）。"""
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
KEEP = re.compile(r'class="[^"]*\b(c-id|c-num|c-short|ft-no)\b')   # 番号・数・短い値の列は、長い文が入らない


def pour(text: str, parity: int) -> str:
    """表の文の升を置き換える。parity の側の列を長い文、ほかを並の長さの文にする。畳んだ表は開く。"""
    def row(m):
        col = -1

        def cell(c):
            nonlocal col
            col += 1
            attrs, body = c.group(2), c.group(3)
            if c.group(1) == "th" or KEEP.search(attrs) or not re.sub(r"<[^>]+>", "", body).strip():
                return c.group(0)
            return f"<td{attrs}>{LONG if col % 2 == parity else MID}</td>"
        return re.sub(r"<(td|th)\b([^>]*)>((?:(?!<t[dhr]\b|<table\b).)*?)</\1>", cell, m.group(0), flags=re.S)
    text = re.sub(r"<tr\b[^>]*>(?:(?!<tr\b|<table\b).)*?</tr>", row, text, flags=re.S)
    return text.replace("<details", "<details open")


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
    kinds, narrow = collections.Counter(), []
    for root in projects(tmp_path):
        render.render(root, root / "deliverables", today="2026-12-19")
        pages = []
        for page in sorted((root / "deliverables").rglob("*.html")):
            text = page.read_text(encoding="utf-8")
            if "<table" not in text:
                continue
            kinds.update(kinds_of(text))
            for parity in (0, 1):
                out = page.with_name(f"{page.stem}.pour{parity}.html")
                out.write_text(pour(text, parity), encoding="utf-8")
                pages.append(str(out))
        rep = V.run(root, pages, root / "shots", pdf=False)
        narrow += [(f["file"], i["msg"]) for f in rep["files"] for i in f["issues"] if i["code"] == "T1"]
    assert len(kinds) >= 40 and any("origins" in k or "この文書の章" in k for k in kinds), sorted(kinds)
    assert narrow == []
