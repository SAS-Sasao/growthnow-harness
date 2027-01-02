#!/usr/bin/env python3
"""anchor_sheet — 業務ごとの基本設計書（DOC-D03）の「機能要件」のシート。機能ごとに、誰が・いつ・何のためにと守る原則を示す。

範囲（project.yaml の anchor_businesses）に入れた業務だけがこの形になる。ほかの業務は design_books の「機能」のシートのまま。
中身は function_anchor.Anchor.row から引き、ここでは並べ方だけを決める。

横の紙に 5 列（項目・番号・原則・根拠・確かめるシナリオ）。決まりと例外は 1 件 1 行。番号は並び順で付ける（原則だけは原本の番号）。
1 頁に入る機能は途中で切らず、頁をまたぐ機能は次の頁の頭に機能の見出しを繰り返す。印刷のタイトル行は 1 枚のシートに 1 つしか持てず、
機能ごとに見出しが違うので、行として入れる。
"""
from __future__ import annotations

import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import design_books as DB  # noqa: E402
import doc_layout as DL  # noqa: E402
import doc_style as ST  # noqa: E402
import function_anchor as FA  # noqa: E402
import line_breaks as LB  # noqa: E402

NAME = "機能要件"
LEAD = ("機能ごとに、誰が・いつ・何のために行う作業かと、守る原則を示す。詳細設計と実装で迷ったら、守る原則に戻って決める。"
        "処理の手順・決定表・エラーの扱いは詳細設計書にある。")
COLS = len(DL.ANCHOR_WIDTHS)
REPEATED = ("anchor", "change")   # 項目の名前を全部の行に書く種類（2 行目からは薄い字。機能仕様のシートと同じ）。ほかは、了承済みの見本のとおり縦に結合する
GAP_PT = 15.0   # 機能と機能の間の空の行


def name_lines(text: str, per: float) -> list[str]:
    """名前の並び（「・」でつないだ名前）を、名前の切れ目でだけ折る。括弧の中の「・」では折らない。1 つの名前が 1 行に入らなければふつうに折る。"""
    parts = [x for x in re.split(r"(?<=・)(?![^（]*）)", text) if x]
    if any(LB.zen(x) > per for x in parts):
        return LB.wrap(text, per)
    out = [""]
    for x in parts:
        if out[-1] and LB.zen(out[-1] + x) > per:
            out.append("")
        out[-1] += x
    return out


def _lines(text: str, per: float) -> list[str]:
    if text.count("・") >= 6 and "。" not in text:
        return name_lines(text, per * 0.9)
    return DB._item_lines(text, per)


def _groups(m: DB.Model, a: FA.Anchor, rid: str, f: dict, uses: str) -> list[tuple[str, list[tuple]]]:
    """1 機能の [(項目, [行])]。行 = (種類, [(左の列, 右の列, 文の並び)])。種類は "" ・ "head"（表の見出し）・ Link（文がリンク）。"""
    r, fr = a.row(rid), m.fr.get(rid) or {}

    def one(label, texts, kind=""):
        return label, [(kind, [(2, COLS, texts if isinstance(texts, list) else [texts])])]

    def table(label, prefix, rows):
        if not rows:
            return one(label, "—")
        return label, [("head", [(2, 2, ["番号"]), (3, COLS, ["内容"])])] + \
            [("", [(2, 2, [f"{prefix} {i}"]), (3, COLS, [x])]) for i, x in enumerate(rows, 1)]

    principles = one("守る原則", FA.UNDECIDED)
    if r["principles"]:
        principles = ("守る原則" + ("" if r["chosen"] else "（案）"),
                      [("head", [(2, 2, ["番号"]), (3, 3, ["原則"]), (4, 4, ["根拠"]), (5, 5, ["確かめるシナリオ"])])]
                      + [("", [(2, 2, [p["label"]]), (3, 3, [p["text"]]), (4, 4, [p["basis"] or "—"]),
                               (5, 5, ["・" + x for x in p["tests"]] + (["※ " + p["gap"]] if p["gap"] else []) or ["—"])]) for p in r["principles"]])
    link = DB._link(m, "functions", rid)
    return [one(name, r[key] or DB.EMPTY) for key, name in FA.ITEMS[:4]] + [
        one("処理の概要", DB._fn_summary(m, f) or "—"), principles, table("決まり", "決まり", r["rules"]), table("例外", "例外", r["exceptions"]),
        one("入力", DB._io_names(f.get("input")) or "—"), one("出力", DB._io_names(f.get("output")) or "—"),
        one("業務ルール", DB._names_inline(m, f.get("rules")) or "—"),
        one("動かす画面・バッチ", DB._names_inline(m, DB.as_list(f.get("screens")) + DB.as_list(f.get("batches"))) or "—"),
        one("使うデータ", uses or "—"), one("関わる要件", "・".join(m.name(b) for b in DB.as_list(fr.get("br"))) or "—"),
        one(m.set_name("functions", "機能詳細設計書"), DB.cell_text(link), link if isinstance(link, DB.Link) else "")]


def _measure(ws, groups: list, size: float, kind: str = "anchor") -> list[dict]:
    """行に折って高さを決める: [{label, kind, cells: [(左, 右, 文)], height}]。1 行の高さの上限を超える行は、続きの行に分ける。"""
    most = int((DL.MAX_ROW_PT - DL.PAD_PT) / (size * DL.LINE))
    out = []
    for label, rows in groups:
        named = DL.text_lines(label, DL.text_width_pt(ws, DL.SHEET_WIDTHS[kind][0], ST.excel_pad()), size) if kind in REPEATED else 1
        for i, (form, cells) in enumerate(rows):
            cut = []
            for c1, c2, texts in cells:
                wide = sum(DL.SHEET_WIDTHS[kind][c1 - 1:c2])
                room = DL.text_width_pt(ws, wide, 0 if c1 == c2 == 2 else ST.excel_pad())
                lines = [x for t in texts for x in _lines(t, DL.anchor_per(c1, c2, kind))]
                cut.append((c1, c2, DB._row_chunks(lines, [DL.text_lines(x, room, size) for x in lines], most)))
            for k in range(max(len(chunks) for _, _, chunks in cut)):
                got = [(c1, c2, *(chunks[k] if k < len(chunks) else ([], 1))) for c1, c2, chunks in cut]
                height = DL.row_height_pt(max(named, *(n for *_, n in got)), size) + (DL.HEAD_PAD_PT - DL.PAD_PT if form == "head" else 0)
                out.append({"label": None if i or k else label, "kind": form, "height": height,
                            "cells": [(c1, c2, "\n".join(x)) for c1, c2, x, _ in got]})
    return out


def page_room(ws, kind: str = "anchor") -> float:
    """1 頁に入る行の高さの合計（pt）。横を 1 頁に収める縮小を見込む。列の幅は、自前の字体の数字の幅（画素）で数える。
    本物の Excel は行を横より 8% ほど小さく刷る（doc_layout.PIC_ROW_SLACK の実測）ので、それより先に改頁を入れることになる。"""
    page = 595 - (ws.page_margins.top + ws.page_margins.bottom) * 72
    digit = round(DL.DIGIT_EM * float(ST.excel_fonts()[0].sz) * 96 / 72)
    wide = sum(w * digit + DL.CELL_PAD_PX for w in DL.SHEET_WIDTHS[kind]) * 0.75
    return page / min(1.0, DL.printable_width_pt(ws, True, False) / wide) * 0.98


def _pages(rows: list[dict], first: float, room: float, repeat: bool = False) -> list[list[dict]]:
    """1 機能の行を頁に分ける。first は始めの頁に残る高さ、room は次からの頁の高さ（どちらも機能の見出しを除く）。repeat は、頁の頭に表の見出しの行も繰り返す。"""
    out, left, head = [[]], first, None
    for i, r in enumerate(rows):
        need = r["height"] + (rows[i + 1]["height"] if r["kind"] == "head" and i + 1 < len(rows) else 0)   # 表の見出しだけを頁の終わりに残さない
        if need > left and out[-1]:
            out.append([])
            left = room
            if repeat and head and r["kind"] != "head":
                out[-1].append(head)
                left -= head["height"]
        head = r if r["kind"] == "head" else head
        out[-1].append(r)
        left -= r["height"]
    return out


def _whole(rows: list[dict], first: float, room: float) -> list[list[dict]]:
    """節の途中で頁を分けない分け方。残りに入らない節は、次の頁の頭から始める。1 頁より長い節だけは、その場から行の間で分ける。"""
    groups: list[list[dict]] = []
    for x in rows:
        if x["label"] is not None or not groups:
            groups.append([])
        groups[-1].append(x)
    out, left = [[]], first
    for g in groups:
        high = sum(x["height"] for x in g)
        if high > room:
            if out[-1] and sum(x["height"] for x in g[:2]) > left:   # 見出しと始めの行も入らなければ、次の頁から書く
                out.append([])
                left = room
            head, *more = _pages(g, left, room)
            out[-1] += head
            out += more
            left = room - sum(x["height"] for x in out[-1]) if more else left - high
            continue
        if high > left and out[-1]:
            out.append([])
            left = room
        out[-1] += g
        left -= high
    return out


def _head_pt(size: float) -> float:
    """表の頭の行（機能の名前など）の高さ。"""
    return DL.row_height_pt(1, size) + DL.HEAD_PAD_PT - DL.PAD_PT


def _sheet(bk: DB.Book, name: str, lead: str, kind: str) -> tuple:
    """題・説明・列の幅・印刷の決めまでを入れたシート: (シート, 字の大きさ, 1 頁の高さ, 始めの頁に残る高さ)。"""
    from openpyxl.utils import get_column_letter
    widths = DL.SHEET_WIDTHS[kind]
    ws, lead = bk._new(name, lead)
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(widths))
    bk._lead(ws, lead, len(widths))
    ST.mark_items(ws, kind)
    DL.print_setup(ws, None, {"orientation": "landscape", "fit_width": True}, freeze="A4")
    room = page_room(ws, kind)
    ws.row_dimensions[1].height, ws.row_dimensions[3].height = DL.row_height_pt(1, ST.pt("h3", "word")) + DL.HEAD_PAD_PT, GAP_PT
    return ws, float(ST.excel_fonts()[0].sz), room, room - sum(ws.row_dimensions[i].height for i in (1, 2, 3))


def _write(ws, rows: list[dict], title: str, r: int, left: float, room: float, kind: str, repeat: bool = False, whole: bool = False) -> tuple[int, float, list]:
    """_measure の行を r 行目から書く。頁をまたぐときは、次の頁の頭に title を繰り返す: (次の行, 頁に残る高さ, リンクの行)。whole は、節の途中で頁を分けない（_whole）。"""
    from openpyxl.styles import Border, Font, Side
    from openpyxl.worksheet.pagebreak import Break
    cols, head_pt = len(DL.SHEET_WIDTHS[kind]), _head_pt(float(ST.excel_fonts()[0].sz))
    line, soft = (Side(style="thin", color=ST.line_color(kind, k)) for k in ("frame", "row"))
    top, heads, subs, spans, links = r, [], [], [], []   # spans: 頁の中で同じ項目が続く行 [始め, 終わり, 項目の始めの頁か]
    label = None
    for i, page in enumerate(_whole(rows, left - head_pt, room - head_pt) if whole else _pages(rows, left - head_pt, room - head_pt, repeat)):
        if i:
            ws.row_breaks.append(Break(id=r - 1))
            left = room
        heads.append(r)
        ws.cell(row=r, column=1, value=title)
        ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=cols)
        ws.row_dimensions[r].height = head_pt
        r += 1
        for x in page:
            if x["label"] is not None or r - 1 == heads[-1]:
                spans.append([r, r, x["label"] is not None])
            spans[-1][1] = r
            label = x["label"] if x["label"] is not None else label
            if x["label"] is not None or kind in REPEATED:
                ws.cell(row=r, column=1, value=label)
            for c1, c2, text in x["cells"]:
                cell = ws.cell(row=r, column=c1, value=text or None)
                if cell.data_type == "f":   # 「=」で始まる文を数式にしない
                    cell.data_type = "s"
                if c2 > c1:
                    ws.merge_cells(start_row=r, end_row=r, start_column=c1, end_column=c2)
            if x["kind"] == "head":
                subs.append(r)
            elif isinstance(x["kind"], DB.Link):
                links.append((r, x["kind"]))
            ws.row_dimensions[r].height = x["height"]
            r += 1
        left -= head_pt + sum(x["height"] for x in page)
    if kind in REPEATED:
        _dress(ws, top, r - 1, heads, subs, [], line, soft, Border, kind)
        for a1, a2, first in spans:
            ST.excel_repeat_labels(ws, a1, a2, 1)
            if not first:   # 前の頁からの続きは、頁の頭の行も薄い字
                c = ws.cell(row=a1, column=1)
                c.font = Font(name=c.font.name, sz=c.font.sz, bold=False, color=ST.repeat_color())
        return r, left, links
    for a1, a2, _ in spans:
        if a2 > a1:
            ws.merge_cells(start_row=a1, end_row=a2, start_column=1, end_column=1)
    _dress(ws, top, r - 1, heads, subs, [x[:2] for x in spans], line, soft, Border, kind)
    return r, left, links


def add_table(bk: DB.Book, name: str, lead: str, title: str, groups: list, kind: str, right: dict[str, tuple] | None = None):
    """項目ごとの表を 1 枚のシートに書く（groups は _groups と同じ形）。項目の名前を結合する種類は、節の途中で頁を分けない。right は {項目: 右に寄せる列}（金額）。返すのはシート。"""
    from openpyxl.styles import Alignment
    ws, size, room, left = _sheet(bk, name, lead, kind)
    last = _write(ws, _measure(ws, groups, size, kind), title, 4, left, room, kind, whole=kind not in REPEATED)[0] - 1
    now = ()
    for r in range(5, last + 1):
        label = ws.cell(row=r, column=1).value
        now = (right or {}).get(label, ()) if label and label != title else now
        for c in now if label != title else ():
            cell = ws.cell(row=r, column=c)
            cell.alignment = Alignment(wrap_text=True, vertical=cell.alignment.vertical, horizontal="right", indent=1)
    return ws


def add_front(bk: DB.Book, name: str, lead: str, title: str, tries: list[tuple[list, list]], kind: str, more: str) -> tuple:
    """1 頁目に収める表と、次の頁から始める続きの一覧を、1 枚のシートに書く。tries は (1 頁目の節, 続きの節) の候補で、始めの節が 1 頁に入る最初の物を使う（どれも入らなければ最後の物）。
    続きは表の名前を more とし、各頁の頭に表の名前と見出しの行を繰り返す。返すのは (シート, 1 頁目に入ったか)。"""
    from openpyxl.worksheet.pagebreak import Break
    ws, size, room, left = _sheet(bk, name, lead, kind)
    for groups, rest in tries:
        rows = _measure(ws, groups, size, kind)
        if fit := _head_pt(size) + sum(x["height"] for x in rows) <= left:
            break
    r = _write(ws, rows, title, 4, left, room, kind, whole=not fit)[0]   # あふれるときも、節の名前と見出しを中身から離さない
    if rest:
        ws.row_breaks.append(Break(id=r - 1))
        _write(ws, _measure(ws, rest, size, kind), more, r, room, room, kind, repeat=True)
    return ws, fit


def add(bk: DB.Book, m: DB.Model, g: dict, fns: dict, uses, base: str) -> None:
    """「機能要件」のシートを足す。fns は {機能の ID: 機能一覧の行}、uses(ID) は使うデータの文。"""
    from openpyxl.styles import Font
    from openpyxl.worksheet.pagebreak import Break
    a = FA.Anchor(m)
    ws, size, room, left = _sheet(bk, NAME, LEAD, "anchor")
    head_pt, r = _head_pt(size), 4
    for k, rid in enumerate(g["functions"], 1):
        f = fns.get(rid) or {"id": rid}
        rows = _measure(ws, _groups(m, a, rid, f, uses(rid)), size)
        if k > 1:   # 機能の間に 1 行空ける。残りに入りきらない機能は、次の頁の頭から始める
            if head_pt + sum(x["height"] for x in rows) + GAP_PT > left:
                ws.row_breaks.append(Break(id=r - 1))
                left = room
            else:
                ws.row_dimensions[r].height = GAP_PT
                left -= GAP_PT
                r += 1
        r, left, links = _write(ws, rows, f"{k}. {m.ref(rid)}", r, left, room, "anchor")
        for at, link in links:
            c = ws.cell(row=at, column=2)
            if link.target:
                DB._hyperlink(c, link.target, base)
                c.font = Font(name=c.font.name, sz=c.font.sz, color=ST.color("indigo"), underline="single")


def _dress(ws, top: int, last: int, heads: list, subs: list, spans: list, line, soft, border, kind: str = "anchor") -> None:
    """1 機能の表の体裁: 線は style.yaml の種類 kind。中の表の見出しの行は、上と左に枠と同じ色の線を引く。"""
    import copy

    from openpyxl.styles import Alignment
    pad, cols = ST.excel_pad(), len(DL.SHEET_WIDTHS[kind])
    ST.excel_table(ws, top, 1, last, cols, label_col=True, kind=kind)
    merged = {(x.min_row, x.min_col): x.max_col for x in ws.merged_cells.ranges if x.min_row >= top}
    for r in range(top, last + 1):
        for c in range(1, cols + 1):
            cell, number = ws.cell(row=r, column=c), c == 2 and merged.get((r, 2), 2) == 2
            box = copy.copy(cell.border)
            if r in heads or (r in subs and c > 1):
                ST.excel_header(cell)
                cell.border = border(left=line, right=line, top=line, bottom=soft)
            elif (r + 1 in heads or r + 1 in subs) and r < last:   # 次の行の上の線とそろえる（描き手により、どちらの線が出るかが違う）
                cell.border = border(left=box.left, right=box.right, top=box.top, bottom=box.bottom if r + 1 in subs and c == 1 else line)
            cell.alignment = Alignment(wrap_text=True, vertical="center" if r in heads or (r in subs and c > 1) else "top",
                                       horizontal="center" if number else "left", indent=0 if number else pad)
    for a, b in spans:   # openpyxl は読むときに結合の左上の線を端のセルへ写すので、下の線は最後の行と同じにしておく
        ws.cell(row=a, column=1).border = copy.copy(ws.cell(row=b, column=1).border)
