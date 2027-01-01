"""公開の雛形集（docs/templates/blank/）の表に、升の全部が同じ単位を持つ列が無い（単位は列名に書き、升は数だけ）。

雛形は全部の文書を道具が作ったもの（道具の出力と合うことは blank_templates --check が見る）。
"""
from __future__ import annotations

import html.parser
import pathlib
import re

import pytest

BLANK = pathlib.Path(__file__).resolve().parents[2] / "docs/templates/blank"
NUM = r"[\d,]+(?:\.\d+)?"
CELL = re.compile(rf"^{NUM} ?((?:（千円）)|円|USD|件|行|人|項目|人日|人月|%)$")
TEXT = re.compile(r"^(—|-|なし|無し|まだ無い|TBD.*|未定.*|未確認.*|未記入|)$")   # 数でない升は、今の文のまま
# 原本の字をそのまま出す表（理由の無いものは足さない）
SKIP_FILES = ("非機能要求グレード",)   # IPA の活用シート。レベルの値は公開の表の文のまま


def units_in_cells(rows: list[list[str]]) -> list[tuple[str, str]]:
    """[(列名, 単位)]。見出しの下の升が 1 つ以上数で、数の升の全部が同じ単位を持つ列。"""
    hits = []
    for j, head in enumerate(rows[0] if rows else []):
        vals = [re.sub(r"\s+", " ", r[j]).strip() for r in rows[1:] if j < len(r)]
        nums = [v for v in vals if not TEXT.match(v)]
        got = [CELL.match(v) for v in nums]
        if len(vals) >= 2 and nums and all(got) and len({m[1] for m in got}) == 1:
            hits.append((head, got[0][1]))
    return hits


class _Tables(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables, self.stack, self.cell = [], [], None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.stack.append([])
        elif tag == "tr" and self.stack:
            self.stack[-1].append([])
        elif tag in ("td", "th") and self.stack and self.stack[-1]:
            self.cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.stack[-1][-1].append("".join(self.cell))
            self.cell = None
        elif tag == "table" and self.stack:
            self.tables.append(self.stack.pop())

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)


def tables_of(path: pathlib.Path) -> list[list[list[str]]]:
    if path.suffix == ".html":
        p = _Tables()
        p.feed(path.read_text(encoding="utf-8"))
        return p.tables
    if path.suffix == ".pptx":
        pptx = pytest.importorskip("pptx")
        return [[[c.text for c in r.cells] for r in sh.table.rows]
                for s in pptx.Presentation(str(path)).slides for sh in s.shapes if sh.has_table]
    docx = pytest.importorskip("docx")
    return [[[c.text for c in r.cells] for r in t.rows] for t in docx.Document(str(path)).tables]


def test_雛形集の表に_升の全部が同じ単位を持つ列が無い():
    files = [p for p in sorted(BLANK.rglob("*")) if p.suffix in (".html", ".pptx", ".docx")
             and not any(w in p.name for w in SKIP_FILES)]
    assert {p.suffix for p in files} == {".html", ".pptx", ".docx"}
    hits = [(p.name, *h) for p in files for t in tables_of(p) for h in units_in_cells(t)]
    assert not hits, hits
