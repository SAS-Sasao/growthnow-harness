#!/usr/bin/env python3
"""xlsx_figures — Excel の図（画像・グラフ・図形）が、値のあるセルや他の図にかぶる所を数える。

  uv run python tools/xlsx_figures.py                                  # deliverables/ の全部
  uv run python tools/xlsx_figures.py <ファイルかディレクトリ> ...

図の下の行は、高さを指定していないと表示する側が標準の字体から決める。見込みより低い行になると、
セルに置いた図（大きさは固定）は次の表にかぶる。そのため、高さを指定していない行は小さい側（標準の字の大きさ × 1.2）で見積もる。
openpyxl は図形（DrawingML の sp・cxnSp）を読まないので、図は xl/drawings の XML を直接読む。

「図」と名の付くシートに図が 1 つも無い所も知らせる（字体の無い環境で作ると、図だけが抜けた Excel になる）。

どちらかが 1 件でもあれば終了コード 1。
"""
from __future__ import annotations

import argparse
import dataclasses
import pathlib
import posixpath
import re
import sys
import warnings
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import doc_layout as L  # noqa: E402

EMU_PT = 12700
MIN_LINE = 1.2      # 高さを指定していない行の見積もり（行の高さ ÷ 字の大きさ。小さい側）
TOUCH_PT = 1.0      # これ以下の重なりは、端が接しているだけとみなす
NS_XDR = "{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}"
NS_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
NS_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
NS_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
KINDS = {"pic": "画像", "graphicFrame": "グラフ", "sp": "図形", "cxnSp": "線", "grpSp": "図形"}


@dataclasses.dataclass
class Figure:
    kind: str                     # pic・graphicFrame・sp・cxnSp・grpSp
    anchor: str                   # absoluteAnchor・oneCellAnchor・twoCellAnchor
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0
    rows: tuple[int, int] = (0, 0)   # かかる行（1 始まり。両端を含む）

    @property
    def label(self) -> str:
        return f"{KINDS.get(self.kind, self.kind)}（{self.rows[0]}〜{self.rows[1]} 行目）"


@dataclasses.dataclass
class Overlap:
    sheet: str
    figure: Figure
    what: str        # セルの番地か、相手の図
    text: str = ""


def _rels(z: zipfile.ZipFile, part: str) -> dict[str, tuple[str, str]]:
    """部品の関係 ID → (種類, 部品の名前)。"""
    name = posixpath.join(posixpath.dirname(part), "_rels", posixpath.basename(part) + ".rels")
    if name not in z.namelist():
        return {}
    out = {}
    for r in ET.fromstring(z.read(name)).findall(f"{NS_REL}Relationship"):
        t = r.get("Target", "")
        full = t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(part), t))
        out[r.get("Id")] = (r.get("Type", "").rsplit("/", 1)[-1], full)
    return out


def anchors(path) -> dict[str, list]:
    """シート名 → 図の留め方の要素（xl/drawings の XML の要素）の並び。"""
    out: dict[str, list] = {}
    with zipfile.ZipFile(path) as z:
        book = "xl/workbook.xml"
        rels = _rels(z, book)
        for s in ET.fromstring(z.read(book)).iter(f"{NS_MAIN}sheet"):
            _, part = rels.get(s.get(f"{NS_R}id"), ("", ""))
            for kind, target in _rels(z, part).values() if part else []:
                if kind != "drawing":
                    continue
                items = [a for a in ET.fromstring(z.read(target)) if a.tag.endswith("Anchor")]
                out.setdefault(s.get("name"), []).extend(items)
    return out


class Grid:
    """1 シートの行と列の位置（pt。シートの左上が原点）。"""

    def __init__(self, ws):
        self.ws = ws
        self.widths = L.col_widths(ws)
        normal = ws.parent._fonts[0] if len(ws.parent._fonts) else None
        self.base = float(getattr(normal, "sz", None) or 11)
        self.merged, self.inner = L.merges(ws)
        self.text_h: dict[int, float] = {}
        for row in ws.iter_rows():
            for c in row:
                if c.value is None or not c.alignment.wrap_text or (c.row, c.column) in self.inner:
                    continue
                m = self.merged.get((c.row, c.column))
                if m is not None and m.max_row > m.min_row:
                    continue
                sz = L.font_size(c)
                n = L.lines_needed(c.value, L.avail_width(self.widths, self.merged, c.row, c.column), sz / 11)
                self.text_h[c.row] = max(self.text_h.get(c.row, 0.0), n * sz * MIN_LINE)
        self._tops = [0.0]

    def height(self, row: int) -> float:
        d = self.ws.row_dimensions.get(row)
        if d is not None and d.hidden:
            return 0.0
        if d is not None and d.height is not None:
            return float(d.height)
        return max(self.base * MIN_LINE, self.text_h.get(row, 0.0))

    def top(self, row: int) -> float:
        """row（1 始まり）の上の端。"""
        while len(self._tops) < row:
            self._tops.append(self._tops[-1] + self.height(len(self._tops)))
        return self._tops[row - 1]

    def row_at(self, y: float) -> int:
        r = 1
        while self.top(r + 1) <= y:
            r += 1
        return r

    def left(self, col: int) -> float:
        return sum(L.width_of(self.widths, c) for c in range(1, col)) * L.UNIT_PT


def _marker(el, grid: Grid) -> tuple[float, float]:
    col, coff, row, roff = (int(el.findtext(f"{NS_XDR}{k}", "0")) for k in ("col", "colOff", "row", "rowOff"))
    return grid.left(col + 1) + coff / EMU_PT, grid.top(row + 1) + roff / EMU_PT


def figures(ws, items: list) -> list[Figure]:
    grid = Grid(ws)
    out = []
    for a in items:
        tag = a.tag.rsplit("}", 1)[-1]
        kind = next((c.tag.rsplit("}", 1)[-1] for c in a if c.tag.rsplit("}", 1)[-1] in KINDS), "sp")
        f = Figure(kind, tag)
        ext = a.find(f"{NS_XDR}ext")
        if tag == "absoluteAnchor":
            pos = a.find(f"{NS_XDR}pos")
            f.x, f.y = int(pos.get("x")) / EMU_PT, int(pos.get("y")) / EMU_PT
        else:
            f.x, f.y = _marker(a.find(f"{NS_XDR}from"), grid)
        if tag == "twoCellAnchor":
            x2, y2 = _marker(a.find(f"{NS_XDR}to"), grid)
            f.w, f.h = x2 - f.x, y2 - f.y
        else:
            f.w, f.h = int(ext.get("cx")) / EMU_PT, int(ext.get("cy")) / EMU_PT
        f.rows = (grid.row_at(f.y), grid.row_at(max(f.y, f.y + f.h - TOUCH_PT)))
        out.append(f)
    return out


def _hit(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]) > TOUCH_PT and min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]) > TOUCH_PT


def cell_rects(ws) -> list[tuple[str, str, tuple[float, float, float, float]]]:
    """値のあるセルの (番地, 文字, (x, y, 幅, 高さ))。折り返さない文字は、右の空いたセルへ出る分も含める。"""
    grid = Grid(ws)
    out = []
    used = {(c.row, c.column) for row in ws.iter_rows() for c in row if c.value is not None}
    for row in ws.iter_rows():
        for c in row:
            if c.value is None or c.value == "" or (c.row, c.column) in grid.inner:
                continue
            m = grid.merged.get((c.row, c.column))
            last_row, last_col = (m.max_row, m.max_col) if m else (c.row, c.column)
            x = grid.left(c.column)
            w = grid.left(last_col + 1) - x
            if not c.alignment.wrap_text and not c.alignment.shrink_to_fit and isinstance(c.value, str) and c.data_type != "f":
                need = max(L.dwidth(t) for t in c.value.split("\n")) * L.font_size(c) / 11 * L.UNIT_PT
                nxt = last_col + 1
                while w < need and (c.row, nxt) not in used and nxt < last_col + 40:
                    w += grid.left(nxt + 1) - grid.left(nxt)
                    nxt += 1
                w = min(w, max(need, grid.left(last_col + 1) - x))
            y = grid.top(c.row)
            out.append((c.coordinate, str(c.value), (x, y, w, grid.top(last_row + 1) - y)))
    return out


def sheet_overlaps(ws, items: list) -> list[Overlap]:
    figs = figures(ws, items)
    out = []
    cells = cell_rects(ws) if figs else []
    for f in figs:
        # 画像とグラフは、印刷・PDF で行より大きく刷られる分（doc_layout.PIC_ROW_SLACK）を高さに足して比べる
        rect = (f.x, f.y, f.w, f.h * L.PIC_ROW_SLACK if f.kind in ("pic", "graphicFrame") else f.h)
        out += [Overlap(ws.title, f, at, text) for at, text, r in cells if _hit(rect, r)]
    # 画像とグラフどうしの重なり（図形と線は、図の中で重ねて描くので見ない）
    solid = [f for f in figs if f.kind in ("pic", "graphicFrame")]
    for i, f in enumerate(solid):
        out += [Overlap(ws.title, f, g.label) for g in solid[i + 1:] if _hit((f.x, f.y, f.w, f.h), (g.x, g.y, g.w, g.h))]
    return out


def overlaps(path, wb=None) -> list[Overlap]:
    """ブックの全部のシートのかぶり。wb は読み込み済みの openpyxl のブック（無ければ読む）。"""
    drawn = anchors(path)
    if not drawn:
        return []
    if wb is None:
        from openpyxl import load_workbook
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            wb = load_workbook(str(path))
    return [o for ws in wb.worksheets if ws.title in drawn and ws.sheet_state == "visible" for o in sheet_overlaps(ws, drawn[ws.title])]


def missing(path) -> list[str]:
    """名前に「図」と付くのに、図（画像・グラフ・図形）が 1 つも無いシート。字体の無い環境で作った Excel を見つける。"""
    with zipfile.ZipFile(path) as z:
        names = [s.get("name") for s in ET.fromstring(z.read("xl/workbook.xml")).iter(f"{NS_MAIN}sheet") if s.get("state", "visible") == "visible"]
    drawn = anchors(path)
    return [n for n in names if re.search(r"(^|[\s.0-9-])(ER )?図($|\s)", n) and not drawn.get(n)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="*", default=["deliverables"], help="Excel のファイルかディレクトリ")
    a = ap.parse_args()
    files = []
    for p in map(pathlib.Path, a.paths):
        files += sorted(p.rglob("*.xlsx")) if p.is_dir() else [p]
    books = sheets = total = lost = 0
    for f in files:
        for name in missing(f):
            lost += 1
            print(f"{f}\tシート「{name}」\t図が無い（日本語の字体か Pillow の無い環境で作った）")
        found = overlaps(f)
        if not found:
            continue
        books += 1
        by: dict[str, list[Overlap]] = {}
        for o in found:
            by.setdefault(o.sheet, []).append(o)
        for name, items in by.items():
            sheets += 1
            total += len({o.what for o in items})
            print(f"{f}\tシート「{name}」\tかぶるセル {len({o.what for o in items})}\t図 {len({id(o.figure) for o in items})}\t例 "
                  f"{items[0].figure.label} → {items[0].what} {items[0].text[:20]}")
    print(f"xlsx_figures: {len(files)} ファイル中、かぶりのあるファイル {books}・シート {sheets}・セル {total}・図の無いシート {lost}")
    return 1 if total or lost else 0


if __name__ == "__main__":
    sys.exit(main())
