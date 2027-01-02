"""coding_book — コーディング規約の本（Excel）を作る。命令は tools/coding_std.py build。

表紙（目的・目次）→ 決まり一覧 → 章ごとの決まり（理由・良い例と悪い例・確かめ方）→ 確かめ方（道具の表・レビューの点検表・外すときの手順）→ 改版履歴。
客先に渡すので、社内の語（担当の呼び名・道具の操作）を書かない。一覧の表だけに四方の線を引き、説明の文と図には引かない（tools/doc_style.py）。
この案件の技術に当たる決まりの無い章は、シートを作らない。
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import pathlib
import unicodedata

import coding_check
import doc_style as ST
import pdf_guard
import people
import render_forms

TITLE = "コーディング規約"
NAMES = ("作成者", "レビュー者", "承認者")
EMPTY = "未記入"
NONE = "この技術の例は、まだ無い"
MONO = "BIZ UDゴシック"
WIDTHS, HEAD = [10, 31, 7, 40, 47, 52, 34], ["番号", "決まり", "強さ", "理由", "良い例", "悪い例", "確かめ方"]
SPANS = [(1, 2), (3, 4), (5, 5), (6, 6), (7, 7)]            # 置き場所の表と名前の表の列（章の表の列を結合して使う）
CHECKS = "8.確かめ方"
ALL = "道具が見ない形の全部を人が見る。"      # 行ごとに書くと大事な所が埋もれるので、表の上に 1 回だけ書く


def _wide(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WFA" else 1 for c in text)


def _lines(text, width: float) -> int:
    """列の幅に入れたときの行の数の見積もり。0.78 は、本物の Excel で出した画像に合わせた字の幅の割合。"""
    return sum(max(1, math.ceil(_wide(x) * 0.78 / max(1, width - 1.5))) for x in str(text or "").split("\n"))


def _sentences(text: str) -> str:
    return text.replace("。", "。\n").rstrip("\n") if text.count("。") > 1 else text


class Book:
    def __init__(self, s):
        from openpyxl import Workbook
        self.s, self.wb = s, Workbook()
        self.wb.remove(self.wb.active)
        ST.excel_workbook(self.wb)

    def sheet(self, title: str, widths: list[int], head: str, paper: int = 8):
        from openpyxl.utils import get_column_letter
        ws = self.wb.create_sheet(title)
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        ws["A1"] = head
        ST.excel_title(ws["A1"])
        ws.row_dimensions[1].height = 24
        ws.sheet_view.showGridLines, ws.sheet_view.zoomScale = False, 85
        ws.page_setup.orientation, ws.page_setup.paperSize = "landscape", paper
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        m = ws.page_margins
        m.left = m.right = 0.4
        m.top, m.bottom = 0.5, 0.6
        ws.oddFooter.left.text, ws.oddFooter.center.text, ws.oddFooter.right.text = TITLE, "&A", "&P / &N"
        return ws

    def width(self, ws, a: int, b: int) -> float:
        from openpyxl.utils import get_column_letter
        return sum(ws.column_dimensions[get_column_letter(i)].width for i in range(a, b + 1))

    def para(self, ws, r: int, text: str, cols: int) -> None:
        from openpyxl.styles import Alignment
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=cols)
        c = ws.cell(r, 1, text)
        c.font, c.alignment = ST.excel_fonts()[0], Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[r].height = 14.5 * _lines(text, self.width(ws, 1, cols)) + 3

    def subtitle(self, ws, r: int, text: str) -> None:
        from openpyxl.styles import Alignment, Font
        c = ws.cell(r, 1, text)
        c.font, c.alignment = Font(name=ST.font(), sz=11, bold=True, color=ST.color("indigo")), Alignment(vertical="center")
        ws.row_dimensions[r].height = 22

    def table(self, ws, r0: int, head: list, rows: list, id_col=None, mono=(), center=()) -> int:
        from openpyxl.styles import Alignment, Font
        for i, row in enumerate([head, *rows], r0):
            for j, v in enumerate(row, 1):
                ws.cell(i, j, v)
        last = r0 + len(rows)
        ST.excel_table(ws, r0, 1, last, len(head), id_col=id_col)
        for i in range(r0 + 1, last + 1):
            for j in range(1, len(head) + 1):
                c = ws.cell(i, j)
                if j in mono:
                    c.font = Font(name=MONO, sz=10, color=ST.color("ink"))
                if j in center:
                    c.alignment = Alignment(horizontal="center", vertical="top", wrap_text=True)
            ws.row_dimensions[i].height = min(400, 13.6 * max(_lines(v, self.width(ws, j, j)) for j, v in enumerate(rows[i - r0 - 1], 1)) + 7)
        ws.row_dimensions[r0].height = 20
        return last

    def merged(self, ws, r0: int, spans: list[tuple[int, int]], rows: list) -> int:
        """列を結合した表。rows の先頭は見出し。"""
        for i, row in enumerate(rows, r0):
            for (a, b), v in zip(spans, row):
                ws.cell(i, a, v)
                if b > a:
                    ws.merge_cells(start_row=i, start_column=a, end_row=i, end_column=b)
            ws.row_dimensions[i].height = 13.6 * max(_lines(v, self.width(ws, a, b)) for (a, b), v in zip(spans, row)) + 7
        ST.excel_table(ws, r0, 1, r0 + len(rows) - 1, spans[-1][1], kind="list")
        return r0 + len(rows) - 1

    def link(self, cell, sheet: str, at: str = "A1") -> None:
        from openpyxl.styles import Font
        cell.hyperlink = f"#'{sheet}'!{at}"
        cell.font = Font(name=cell.font.name, sz=cell.font.sz, bold=cell.font.b, color=ST.color("indigo"), underline="single")

    def pairs(self, ws, r: int, rows: list[tuple[str, str]]) -> int:
        for i, (a, b) in enumerate(rows, r):
            ws.cell(i, 1, a)
            ws.cell(i, 2, b)
            ws.merge_cells(start_row=i, start_column=2, end_row=i, end_column=3)
            ws.row_dimensions[i].height = 14 * _lines(b, self.width(ws, 2, 3)) + 6
        ST.excel_table(ws, r, 1, r + len(rows) - 1, 3, label_col=True, head=False, kind="text")
        return r + len(rows)


def _by(s, pp, key: str) -> str:
    ids = s.book.get(key)
    return "・".join(pp.byname(x) for x in (ids if isinstance(ids, list) else [ids])) if ids else EMPTY


def project_name(root: pathlib.Path) -> str:
    import source_yaml as yaml
    try:
        name = ((yaml.safe_load((root / "project.yaml").read_text(encoding="utf-8")) or {}).get("project") or {}).get("name")
    except (OSError, yaml.YAMLError, AttributeError):
        name = None
    return str(name) if name and "{{" not in str(name) else EMPTY


def _how(r) -> str:
    """確かめ方の欄。検査の番号は、止まった知らせと照らせるように書く。"""
    tools = "・".join(r.checks)
    nums = [c.split("/")[-1] + (" で始まる番号" if t == "Ruff" and not any(x.isdigit() for x in c) else "") for t, cs in r.checks.items() if t in ("Ruff", "Biome") for c in cs if c != "format"]
    see = f"道具: {r.see}\n人: {r.human}" if r.checks and r.human else r.see
    return r.way + (f"（{tools}）" if tools else "") + f"\n{see}" + (f"\n検査の番号: {'、'.join(nums)}" if nums else "")


def _tables(s, key: str) -> list[list[str]]:
    """置き場所・名前の表の行。共通と、この案件の技術の分。画面の場所は作り方の定義の値を入れる。"""
    out = []
    for p in [s.src.common, *(p for p in s.src.packs if p["tech"] in s.techs)]:
        for row in p.get(key) or []:
            hole = [k for k in ("internal", "external", "shared") if "{" + k + "}" in row[1]]
            if all(k in s.screens for k in hole):
                out.append([x if not hole else x.replace("{" + hole[0] + "}", s.screens[hole[0]] + "/") for x in row])
    return out


def _cover(b: Book, root: pathlib.Path, sheets: list[tuple[str, str]]) -> None:
    s, pp = b.s, people.load(root)
    must, auto = sum(r.level == "必須" for r in s.rules), [r for r in s.rules if r.auto]
    both, n = sum(bool(r.human) for r in auto), len(s.rules)
    ws = b.sheet("表紙", [22, 46, 92], TITLE, paper=9)
    r = b.pairs(ws, 3, [("案件", project_name(root)), ("成果物", TITLE), ("対象の技術", "・".join(s.techs) or "決まっていない"), ("版", str(s.book.get("version") or EMPTY)),
                        ("更新日", str(s.book.get("updated") or EMPTY)), *((h, _by(s, pp, k)) for h, k in zip(NAMES, ("author", "reviewer", "approver")))]) + 1
    about = [("目的", "誰が書いても同じ書き方・同じ名前・同じ置き場所になるようにし、\n引き継いだ人が探さずに直せるプログラムにする。"),
             ("概要", f"決まりは {n} 件（必須 {must} 件・推奨 {n - must} 件）。\n1 件ごとに、理由・良い例と悪い例・確かめ方を書く。\n"
                    + (f"{len(auto) - both} 件は、道具が決まりの全部を見る。\n{both} 件は、道具が一部を見て、残りを人が見る。\n{n - len(auto)} 件は、人だけが見る。人が見る所は、レビューの点検表（8 章）に並べる。" if auto else "すべて、人がレビューの点検表で見る。")),
             ("読む人", "開発の担当は、実装に入る前に全体を読み、迷ったときに番号で引く。\nレビューの担当は、点検表（8 章）を使う。\n発注元は、納品されるプログラムの品質の決め方を確かめる。"),
             ("決まりの強さ", "必須: 守る。外すときは 8 章の手順で理由を残す。\n推奨: 特に理由が無ければ守る。外しても理由は書かなくてよい。"),
             ("例の読み方", "良い例と悪い例は、受注・単価などの業務で書いた説明のための物である。\n説明に要る所だけを抜き出している。")]
    if s.missing or s.undecided:
        about.append(("まだ無い決まり", f"{'・'.join(s.missing)} の書き方の決まりは、まだ決めていない。この版は、技術によらない決まりだけを載せている。" if s.missing
                      else "使う技術が決まっていないので、この版は、技術によらない決まりだけを載せている。"))
    b.subtitle(ws, r, "この文書について")
    r = b.pairs(ws, r + 1, about) + 1
    b.subtitle(ws, r, "目次")
    for i, (x, y) in enumerate([("番号と名前", "何が書いてあるか"), *sheets], r + 1):
        ws.cell(i, 1, x)
        ws.cell(i, 2, y)
        ws.merge_cells(start_row=i, start_column=2, end_row=i, end_column=3)
        ws.row_dimensions[i].height = 20
    ST.excel_table(ws, r + 1, 1, r + 1 + len(sheets), 3, kind="text")
    for i, (x, _) in enumerate(sheets, r + 2):
        b.link(ws.cell(i, 1), x)
    ws.page_setup.fitToHeight = 1


@pdf_guard.guard()
def figure(s, root: pathlib.Path) -> bytes | None:
    """置き場所と読み込みの向きの図（PNG）。字は PyMuPDF が持つ日本語の字体で描くので、どの環境で作っても同じになる。"""
    import pymupdf as fitz
    web = all(k in s.screens for k in ("internal", "external", "shared")) and "TypeScript" in s.techs
    server = any(r.id == "CS-101" for r in s.rules)
    if not web and not server:
        return None
    rgb = lambda name: tuple(int(ST.hex(name).lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))      # noqa: E731
    ink, line, fill, blue, red, grey = rgb("ink"), (.54, .59, .64), rgb("indigo_light"), rgb("indigo"), (.64, .23, .23), (.3, .34, .38)
    shift = 0 if web else -648
    doc = fitz.open()
    page = doc.new_page(width=1240 if web and server else 592, height=520)
    font = fitz.Font("japan")
    page.insert_font(fontname="jp", fontbuffer=font.buffer)      # 組み込みの名前（japan）で書くと、英字の幅が全角になる

    def text(x, y, t, size=17, bold=False, middle=True, color=ink):
        x = x + shift - (font.text_length(t, size) / 2 if middle else 0)
        page.insert_text((x, y), t, fontsize=size, fontname="jp", color=color, fill=color, render_mode=2 if bold else 0, border_width=.035 if bold else 0)

    def box(x, y, w, h, title, *more):
        page.draw_rect(fitz.Rect(x + shift, y, x + w + shift, y + h), color=line, fill=fill, width=1)
        y0 = y + h / 2 - 12 * len(more) + 6
        text(x + w / 2, y0, title, bold=True)
        for i, m in enumerate(more):
            text(x + w / 2, y0 + 27 + 25 * i, m, 15)

    def arrow(points, color=blue, dash=None, both=False):
        ps = [fitz.Point(x + shift, y) for x, y in points]
        page.draw_polyline(ps, color=color, width=2, dashes=dash)
        for tip, before in [(ps[-1], ps[-2])] + ([(ps[0], ps[1])] if both else []):
            way = (before - tip).unit
            for turn in (.5, -.5):
                c, d = math.cos(turn), math.sin(turn)
                page.draw_line(tip, tip + fitz.Point(way.x * c - way.y * d, way.x * d + way.y * c) * 15, color=color, width=2)

    def cross(x, y):
        for a, c in ((-8, 8), (8, -8)):
            page.draw_line(fitz.Point(x + a + shift, y - 8), fitz.Point(x + c + shift, y + 8), color=red, width=2.6)

    def frame(x, title):
        page.draw_rect(fitz.Rect(x + shift, 16, x + 560 + shift, 436), color=line, width=1)
        text(x + 16, 44, title, bold=True, middle=False, color=blue)

    if web:
        tail = {k: v.rsplit("/", 1)[-1] for k, v in s.screens.items()}
        frame(16, f"画面（{pathlib.PurePosixPath(s.screens['shared']).parent}）")
        box(40, 76, 220, 92, "社内向けの画面", tail["internal"])
        box(332, 76, 220, 92, "社外向けの画面", tail["external"])
        box(186, 300, 220, 104, "画面の共通", tail["shared"], "部品・書式・API の呼び出し")
        arrow([(150, 168), (244, 298)])
        arrow([(442, 168), (348, 298)])
        arrow([(262, 122), (330, 122)], red, "[6 5] 0", both=True)
        cross(296, 122)
    if server:
        frame(664, "サーバ")
        order = coding_check.order(root) or []
        names = order if len(order) == 3 else []      # 設計の層の名前。3 つの層と読めるときだけ添える
        for n, (y, title, more) in enumerate(((64, "外部との接続", "API の入口・データベース・ファイル"), (194, "処理の流れ", "1 つの操作の始めから終わりまで"), (324, "業務の決まり", "単価の選び方・期限の判定・状態"))):
            box(700, y, 360, 92, title + (f"（{names[n]}）" if names else ""), more)
        arrow([(880, 156), (880, 192)])
        arrow([(880, 286), (880, 322)])
        arrow([(1060, 370), (1130, 370), (1130, 110), (1063, 110)], red, "[6 5] 0")
        cross(1130, 240)
    if web and server:
        arrow([(406, 352), (620, 352), (620, 110), (698, 110)], grey, "[2 4] 0")
    x = 24 - shift
    for color, dash, t, show in ((blue, None, "読み込んでよい向き", True), (red, "[6 5] 0", "読み込まない（検査で止める）", True), (grey, "[2 4] 0", "API で呼び出す", web and server)):
        if show:
            arrow([(x, 480), (x + 60, 480)], color, dash)
            if color == red:
                cross(x + 26, 480)
            text(x + 72, 485, t, 15, middle=False)
            x += 72 + font.text_length(t, 15) + 36
    return page.get_pixmap(matrix=fitz.Matrix(2, 2)).tobytes("png")


def _chapters(b: Book, root: pathlib.Path) -> dict[str, tuple[str, int]]:
    """章のシート。返すのは、決まりの番号 → (シート, 行)。"""
    from openpyxl.drawing.image import Image
    s, at = b.s, {}
    names = {r.id: r.name for r in s.rules}
    for c in s.src.chapters:
        mine = [r for r in s.rules if r.chapter == c["num"]]
        if not mine:
            continue
        title = f"{c['num']}.{c['name']}"
        ws = b.sheet(title, WIDTHS, f"{c['num']}. {c['name']}")
        b.para(ws, 2, c["lead"], 7)
        r, n = 4, 1
        if c["num"] == 1 and (png := figure(s, root)):
            b.subtitle(ws, r, "図 1 置き場所と読み込みの向き")
            im = Image(io.BytesIO(png))
            im.width, im.height = round(im.width * 419 / im.height), 419
            ws.add_image(im, f"A{r + 1}")
            for k in range(r + 1, r + 24):
                ws.row_dimensions[k].height = 14
            if any(x.id == "CS-101" for x in mine):
                b.para(ws, r + 24, "サーバの 3 つの層は、上から下へだけ読み込む（1 つ飛ばしてもよい）。業務の決まりは、ほかのどの層も読み込まない。", 7)
            r += 26
        rows = {1: ("フォルダごとに置く物", ["区分", "場所", "置く物", "例", "読み込んでよい相手"], _tables(s, "places")),
                2: ("対象ごとの名前の形", ["対象", "名前の形", "良い例", "悪い例", "決まり"], [[*x[:4], f"{x[4]} {names[x[4]]}"] for x in _tables(s, "names") if x[4] in names])}.get(c["num"])
        if rows and rows[2]:
            b.subtitle(ws, r, f"表 {n} {rows[0]}")
            r = b.merged(ws, r + 1, SPANS, [rows[1], *rows[2]]) + 2
            n += 1
        if n > 1:
            b.subtitle(ws, r, f"表 {n} {c['name']}の決まり")
            r += 1
        body = [(x.id, f"【{x.name}】\n{x.title}", x.level, _sentences(x.why), x.good.rstrip("\n") or NONE, x.bad.rstrip("\n") or NONE, _how(x)) for x in mine]
        b.table(ws, r, HEAD, body, id_col=1, mono=(5, 6), center=(3,))
        at.update({x.id: (title, r + 1 + k) for k, x in enumerate(mine)})
        if r == 4:
            ws.freeze_panes, ws.print_title_rows = f"C{r + 1}", f"{r}:{r}"
    return at


def _both(s) -> bool:
    """道具と人の両方で見る決まりがあるか。"""
    return any(r.auto and r.human for r in s.rules)


def _listing(b: Book) -> None:
    s = b.s
    ws = b.sheet("決まり一覧", [10, 24, 92, 7, 13, 12, 28, 50], "決まり一覧")
    b.para(ws, 2, "全部の決まりを 1 行ずつ並べる。守る品質は、JIS X 25010（ソフトウェアの品質の分け方）の言葉で、その決まりが主に何を守るかを示す。理由と例は、番号を選ぶと開く。"
           + (f"確かめ方が「自動検査とレビュー」の決まりでは、{ALL}各章の「確かめ方」の「人」は、その中でとくに見る所である。" if _both(s) else ""), 8)
    b.table(ws, 4, ["番号", "名前", "決まり", "強さ", "対象", "守る品質", "確かめ方", "もとにした決め・規約"],
            [(x.id, x.name, x.title, x.level, x.tech, x.quality, x.way + (f"（{'・'.join(x.checks)}）" if x.checks else ""), x.basis) for x in s.rules], id_col=1, center=(4,))
    ws.page_setup.fitToHeight, ws.freeze_panes, ws.print_title_rows = 1, "D5", "4:4"
    ws.auto_filter.ref = f"A4:H{4 + len(s.rules)}"


def _checks(b: Book) -> None:
    from openpyxl.worksheet.datavalidation import DataValidation
    s, n = b.s, 1
    ws = b.sheet(CHECKS, [30, 66, 50, 48, 50], "8. 確かめ方")
    b.para(ws, 2, "決まりは、道具が見つける物と、人がレビューで見る物に分ける。道具が一部しか見ない決まりは、人が見る所をレビューの点検表に載せる。", 5)
    label = lambda xs: "、".join(f"{x.id} {x.name}" for x in xs)      # noqa: E731
    rows, r = [], 4
    for name, what, when, then in s.src.common["checks"]:
        shape = name == "自動整形"
        hit = [x for x in s.rules if (x.way == "自動整形" if shape else name in x.checks and x.way != "自動整形")]
        if hit:
            rows.append((name + (f"（{'・'.join(dict.fromkeys(t for x in hit for t in x.checks))}）" if shape else ""), what, label(hit), when, then))
    if rows:
        b.subtitle(ws, r, f"表 {n} 自動で見る道具")
        r, n = b.table(ws, r + 1, ["確かめる道具", "何を見るか", "当たる決まり", "いつ動かすか", "止まったときにすること"], rows) + 2, n + 1
    b.subtitle(ws, r, f"表 {n} レビューの点検表")
    b.para(ws, r + 1, "変えた所に当たる行だけを見る。結果は「良・直す・対象外」から選ぶ。" + (f"表 1 の道具も見る決まりでは、{ALL}「見る所」は、その中でとくに見る所である。" if _both(s) else ""), 5)
    top = r + 2
    r = b.table(ws, top, ["番号と名前", "決まり", "見る所", "結果（良・直す・対象外）", "直す所・メモ"], [(f"{x.id} {x.name}", x.title, x.eye, None, None) for x in s.rules if x.eye])
    ws.print_title_rows = f"{top}:{top}"      # 点検表は 2 頁にまたがるので、見出しを次の頁にも出す
    dv = DataValidation(type="list", formula1='"良,直す,対象外"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"D{top + 1}:D{r}")
    b.subtitle(ws, r + 2, f"表 {n + 1} 決まりを外すとき・変えるとき")
    b.merged(ws, r + 3, [(1, 1), (2, 3), (4, 5)], [["場面", "書き方・手順", "例"], *s.src.common["exceptions"]])


def workbook(s, root: pathlib.Path):
    b = Book(s)
    of = {c["num"]: [r for r in s.rules if r.chapter == c["num"]] for c in s.src.chapters}
    _cover(b, root, [("決まり一覧", f"全 {len(s.rules)} 件を 1 行ずつ。番号から中身へ飛べる。"), *((f"{c['num']}.{c['name']}", f"{c['lead']}（{len(of[c['num']])} 件）") for c in s.src.chapters if of[c["num"]]),
                     (CHECKS, "自動で見る道具、レビューの点検表、決まりを外すときの手順。"), ("改版履歴", "版ごとの変更の中身と承認者。")])
    _listing(b)
    at = _chapters(b, root)
    for row in b.wb["決まり一覧"].iter_rows(min_row=5, max_col=1):
        b.link(row[0], at[row[0].value][0], f"A{at[row[0].value][1]}")
    _checks(b)
    pp = people.load(root)
    past = [h for h in s.book.get("history") or [] if isinstance(h, dict)]
    rows = [(str(h.get("version") or ""), str(h.get("date") or ""), str(h.get("summary") or ""), *(pp.byname(h[k]) if h.get(k) else EMPTY for k in ("author", "approver"))) for h in past]
    b.table(b.sheet("改版履歴", [10, 14, 90, 20, 20], "改版履歴", paper=9), 3, ["版", "日付", "変更の概要", "改版者", "承認者"],
            rows or [(str(s.book.get("version") or EMPTY), str(s.book.get("updated") or EMPTY), "初版", _by(s, pp, "author"), _by(s, pp, "approver"))])
    for ws in b.wb:
        ST.excel_no_formulas(ws)
    b.wb.properties.title, b.wb.properties.creator = TITLE, render_forms.GENERATOR
    return b.wb


def write(s, root: pathlib.Path, path: pathlib.Path) -> None:
    workbook(s, root).save(path)
    render_forms.fix_zip(path, render_forms.stamp(str(s.book.get("updated") or "")))      # 同じ中身なら同じバイト列にする


def digest_of(wb) -> str:
    """セルの字の指紋。名前の欄（作成者など）と改版履歴は、人が書いてよいので入れない。"""
    rows = [[ws.title, c.coordinate, str(c.value)] for ws in wb if ws.title != "改版履歴" for row in ws.iter_rows() for c in row
            if c.value not in (None, "") and not (ws.title == "表紙" and ws.cell(c.row, 1).value in NAMES)
            and not (ws.title == CHECKS and c.column in (4, 5) and str(ws.cell(c.row, 1).value or "")[:3] in ("CS-", "PJ-"))]      # 点検表の書き込む欄
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()[:16]


def digest(path: pathlib.Path) -> str:
    import zipfile
    import openpyxl
    try:
        return digest_of(openpyxl.load_workbook(path))
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        return "読めない"
