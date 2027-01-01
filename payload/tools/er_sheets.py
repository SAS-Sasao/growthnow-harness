"""er_sheets — ER 図を Excel に入れる: 図の下に、線 1 本を 1 行にした表を対で置く。

- area_sheets: エンティティ一覧（論理）・テーブル一覧（物理）の、主題領域ごとのシート
- entity_sheet: テーブル定義書の「ER 図」のシート（直接つながるテーブルだけ。相手の定義書と、このブックの列の行へリンク）
- relation_rows: 全部の主題領域の「関連の一覧」の表（論理 ER 図の線と同じ数の行）
- figure: 図の画像をシートに置く（概念のデータモデルのブックも使う）

図は 1 頁に 1 枚。縮尺を決めて印刷し（字が 8pt を切らない）、図と表の間で頁を変える。
セルの中身と行の高さは、画像を作れたかどうかで変えない（字体の無い環境の render --check でも同じになる）。
"""
from __future__ import annotations

import sys

import er_diagram as ER

TABLE_NAMES = {"relations": "関連の一覧", "tables": "テーブル一覧"}   # 図のシートを足したときの、表のシートの名前
TABLE_LEADS = {
    "relations": "エンティティどうしの関連と多重度を、全部の主題領域について 1 本 1 行で示す。図は、主題領域ごとの論理 ER 図のシートにある。",
    "tables": "テーブルを主題領域の順に並べ、列の数・主キー・外部キーの参照先を示す。図は、主題領域ごとの物理 ER 図のシートにある。",
}
SPARE = 60   # 表の右の、幅の狭い列の数。Excel は列の境で頁を分けるので、図の右の端がかかる列を狭くして、図を切らない
NONE = "外部キーで直接つながるテーブルは無い。"


def _s(v) -> str:
    return ER._s(v)


def _names(m, i: str, physical: bool) -> str:
    e = m.entity(i) or {}
    nm, tbl = _s(e.get("name")) or i, _s(e.get("table"))
    return f"{nm}\n{tbl}" if physical and tbl else nm


def _column(m, i: str, ref: str) -> dict:
    return next((a for a in ER._attrs(m.entity(i) or {}) if ref in (_s(a.get("column")), _s(a.get("name")))), {"name": ref})


def _two(attrs: list[dict], physical: bool) -> str:
    """属性の組。物理は、上に論理名、下に物理名。"""
    out = []
    for a in attrs:
        nm, col = _s(a.get("name")), _s(a.get("column"))
        out.append(f"{nm}\n{col}" if physical and col and col != nm else nm)
    return "\n".join(out)


def _must(r: ER.Rel) -> str:
    return "○" if r.parent_end[0] else ""


def _cols(noun: str, attr: str) -> list[tuple[str, float, str]]:
    return [("No.", 5, "short"), (noun, 28, "text"), ("指す先", 28, "text"), ("多重度", 18, "short"), (attr, 22, "text"), ("必須", 7, "short"), ("線", 16, "text")]


def _unshown(lost: list[ER.Rel]) -> str:
    """指す先の定義が無い外部キーは図にも図の下の表にも出ないので、件数を書く。"""
    return f"指す先の定義が無い（定義なし）の外部キー {len(lost)} 件は、図と表に出していない。" if lost else ""


def _why(m, rels: list[ER.Rel]) -> str:
    """「1 以上」の線の根拠。"""
    got = [f"{_names(m, r.child, False)}と{_names(m, r.parent, False)}は「{r.reason}」" for r in rels if r.reason]
    return "「1 以上」の根拠: " + "、".join(got) + "。" if got else ""


def relation_rows(m) -> tuple[list, list[list], str]:
    """関連の一覧。指す先の定義が無い外部キーも、書き漏れに気づけるように行を残す（図には描けない）。"""
    rels, lost = ER.relations(m), ER.lost_relations(m)
    order = {_s(e.get("id")): k for k, e in enumerate(m.entities)}
    rows = [[str(k), _names(m, r.child, False), f"{r.parent}（定義なし）" if r in lost else _names(m, r.parent, False), ER.mult(r), _two(r.attrs, False), _must(r), ER.line_word(r)]
            for k, r in enumerate(sorted(rels + lost, key=lambda r: order[r.child]), 1)]
    return (_cols("エンティティ", "属性"), rows,
            "多重度は「エンティティ 対 指す先」。指す先は外部キーの行き先。「0 か 1」は、相手が無いこともある関連。"
            "実線は相手が無いと成り立たない関連、破線は相手を参照するだけの関連。" + _why(m, rels)
            + (f"「（定義なし）」の {len(lost)} 件は、指す先のエンティティの定義が無い外部キーで、図には描いていない。" if lost else ""))


# ---------------------------------------------------------------- シート
def figure(ws, page: ER.Page, row: int, what: str) -> int:
    """page の画像を row 行目から置き、図の下の 1 行を空けた次の行の番号を返す。"""
    import io

    import doc_layout as DL
    data = ER.png(page)
    w, h = ER.png_size(page)
    w, h = w / ER.ZOOM, h / ER.ZOOM
    if data:
        from openpyxl.drawing.image import Image as XLImage
        img = XLImage(io.BytesIO(data))
        img.width, img.height = int(w), int(h)
        ws.add_image(img, f"A{row}")
    else:
        print(f"er_sheets: {what} のシート「{ws.title}」に図の画像を貼れなかった（日本語の字体か Pillow が無い）。"
              "この環境で作った Excel はコミットしない（--check の照合には響かない）", file=sys.stderr)
    return DL.hold_rows(ws, row, h)


def page_setup(ws, scale: int, paper: str) -> None:
    """縮尺を決めて印刷する。幅に合わせる印刷（fitToPage）では、図と表の間の改頁が効かず、図の字の大きさも決まらない。"""
    ws.sheet_properties.pageSetUpPr.fitToPage = False
    ws.page_setup.fitToWidth = ws.page_setup.fitToHeight = None
    ws.page_setup.scale = scale
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4 if paper == "A4" else ws.PAPERSIZE_A3
    for side, inch in (("left", 0.3), ("right", 0.3), ("top", 0.5), ("bottom", 0.5)):
        setattr(ws.page_margins, side, inch)


def _table_breaks(ws, head: int, last: int, end: int, scale: int, paper: str) -> None:
    """表の改頁を決めておく。Excel に任せると、表がちょうど 1 頁に入りきったときに、下の注だけの頁ができる。

    Excel の行は計算より少し低く刷られることがある（高くはならない）ので、計算で入る行数で切れば、頁の中に必ず収まる。"""
    from openpyxl.worksheet.pagebreak import Break

    def h(r: int) -> float:
        return ws.row_dimensions[r].height or 15.0
    room = ({"A4": 595.3}.get(paper, 841.9) - 72) / (scale / 100) - 36      # 上下の余白 0.5 インチずつと、ゆとり
    first, used = head + 1, h(head)
    for r in range(head + 1, last + 1):
        tail = sum(h(x) for x in range(r, end + 1))                         # この行から注の終わりまで
        if used + tail <= room:
            return
        if r > first and (used + h(r) > room or r == last - 2):             # 入らないか、残り 3 行と注が入らない
            ws.row_breaks.append(Break(id=r - 1))
            first, used = r, h(head)
        used += h(r)


def _sheet(bk, name: str, lead: str, pages: list[ER.Page], cols: list, rows: list[list], note: str, base: str, empty: str = "") -> None:
    """図（1 頁に 1 枚）→ 改頁 → 表 → 注。"""
    import design_books as DB
    import doc_layout as DL
    import doc_style as ST
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.pagebreak import Break
    ws, lead = bk._new(name, lead)
    n = len(cols)
    widths = DL.number_widths(ws, [(h, w) for h, w, _ in cols], [[DB.cell_text(v) for v in r] for r in rows])
    cols = [(h, w, kind) for (h, _, kind), w in zip(cols, widths)]
    for j, (_, w, _) in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    for j in range(n + 1, n + 1 + SPARE):
        ws.column_dimensions[get_column_letter(j)].width = 4
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=n)
    bk._lead(ws, lead, n)
    ws.row_dimensions[1].height, ws.row_dimensions[3].height = 24.0, 8.0
    r = 4
    for k, p in enumerate(pages):
        if k:
            ws.row_breaks.append(Break(id=r - 1))
        if p.of > 1:   # 表の「図」の列から引ける番号
            c = ws.cell(row=r, column=1, value=f"図 {p.no}/{p.of}")
            c.font = Font(name=ws["A1"].font.name, sz=ST.pt("table", "excel"), bold=True, color=ST.color("indigo"))
            ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=n)
            ws.row_dimensions[r].height = 18.0
            r += 1
        r = figure(ws, p, r, bk.title)
    bk.scales[ws.title] = (min(ER.print_scale(p) for p in pages), pages[0].paper)
    if not rows and not empty:
        return
    if not rows:
        c = ws.cell(row=r, column=1, value=empty)
        ST.excel_note(c)
        ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=n)
        ws.row_dimensions[r].height = DL.row_height_pt(1, ST.pt("note", "excel"))
        return
    ws.row_breaks.append(Break(id=r - 1))
    head, last = r, r + len(rows)
    for j, (h, _, _) in enumerate(cols, 1):
        ws.cell(row=head, column=j, value=h)
    for i, row in enumerate(rows, head + 1):
        for j, v in enumerate(row, 1):
            c = ws.cell(row=i, column=j, value=DB.cell_text(v) or None)
            c.alignment = Alignment(wrap_text=True, vertical="top", horizontal="center" if cols[j - 1][2] == "short" else None)
            if isinstance(v, DB.Link) and v.target:
                DB._hyperlink(c, v.target, base)
    ST.excel_table(ws, head, 1, last, n)
    for i, row in enumerate(rows, head + 1):   # リンクは藍の下線（表の体裁の後で）
        for j, v in enumerate(row, 1):
            if isinstance(v, DB.Link) and v.target:
                f = ws.cell(row=i, column=j).font
                ws.cell(row=i, column=j).font = Font(name=f.name, sz=f.sz, color=ST.color("indigo"), underline="single")
    DL.fit_rows(ws, head, last)
    ws.print_title_rows = f"{head}:{head}"
    if note:
        nc = ws.cell(row=last + 2, column=1, value=DL.hard_wrap(note, sum(w for _, w, _ in cols) * 0.85))
        ST.excel_note(nc)
        ws.merge_cells(start_row=last + 2, end_row=last + 2, start_column=1, end_column=n)
        ws.row_dimensions[last + 2].height = DL.row_height_pt(nc.value.count("\n") + 1, ST.pt("note", "excel"))
    _table_breaks(ws, head, last, last + 2 if note else last, *bk.scales[ws.title])


def _warn(pages: list[ER.Page], what: str) -> None:
    """図に残った交わりなどは、生成物の中身にせず標準エラーへ知らせる（spec_check の D14 も同じ数を出す）。"""
    for p in pages:
        for w in ER.warnings_of(p, f"{what}" + (f"（{p.no}/{p.of}）" if p.of > 1 else "")):
            print(f"er_diagram: {w}", file=sys.stderr)


def concept_sheet(bk, dm: dict, area: dict) -> None:
    """データモデル（概念）の、主題領域 1 つの図のシート。線の意味は「関連の一覧」のシートにある（図の凡例に書いてある）。"""
    pages = ER.concept_pages(dm, area["id"])
    if not pages:
        return
    _warn(pages, f"データモデル（概念）　{area['name']}")
    lead = f"主題領域「{area['name']}」のエンティティと関連を示す。線の端の記号は、相手の 1 件に対する件数（1 か多）である。"
    _sheet(bk, f"図 {area['name']}", lead, pages, [("", 16, "text")] * 8, [], "", "")


def area_sheets(bk, m, view: str, base: str) -> bool:
    """一覧の本に、主題領域ごとの ER 図のシートを足す。view は relations（論理）か tables（物理）。足したら True。"""
    physical = view == "tables"
    kind, noun = ("物理 ER 図", "テーブル") if physical else ("論理 ER 図", "エンティティ")
    done = False
    for aid, name in m.data_areas():
        pages = ER.area_pages(m, aid, physical=physical)
        if not pages:
            continue
        done = True
        _warn(pages, f"{kind}　{name}")
        split = len(pages) > 1
        cols = _cols(noun, "列" if physical else "属性") + ([("図", 7, "short")] if split else [])
        rows, rels = [], []
        for p in pages:
            for ln in p.lines:
                r = ln["rel"]
                rels.append(r)
                rows.append([str(len(rows) + 1), _names(m, r.child, physical), _names(m, r.parent, physical), ER.mult(r), _two(r.attrs, physical), _must(r), ER.line_word(r)]
                            + ([f"{p.no}/{p.of}"] if split else []))
        lead = f"主題領域「{name}」の{noun}と、直接つながるほかの主題領域の{noun}を示す。図でつながりをつかみ、下の表で線を 1 本ずつ確かめる。"
        if split:
            lead += f"{noun}が多いので、図を {len(pages)} 枚に分けた。表の「図」の列が、線を描いた図の番号である。"
        lost = [r for r in ER.lost_relations(m) if r.child in ER._area_ids(m, aid)]
        note = f"多重度は「{noun} 対 指す先」。" + ("テーブルと列は、上が論理名、下が物理名。" if physical else "") + _why(m, rels) + _unshown(lost)
        _sheet(bk, f"{kind} {name}", lead, pages, cols, rows, note, base, empty=_unshown(lost) or f"この主題領域の{noun}に、外部キーのつながりは無い。")
    return done


def entity_sheet(bk, m, e: dict, column_sheet: str, base: str) -> None:
    """テーブル定義書の「ER 図」のシート。column_sheet は、列の表のシートの名前（行は data_std.physical_attributes の順に 5 行目から）。"""
    import data_std
    import design_books as DB
    eid = _s(e.get("id"))
    pages = ER.star_pages(m, eid)
    std = getattr(m, "_er_std", None)   # 標準のファイルは 1 冊ごとに読み直さない
    if std is None:
        std = m._er_std = data_std.load_standard()
    attrs = data_std.physical_attributes(e, std)   # id() で引くので、並びは使い終わるまで持つ（手放すと、番号が別の辞書に使い回される）
    at = {id(a): k for k, a in enumerate(attrs, 5)}
    split = len(pages) > 1
    no = {id(ln["rel"]): f"{p.no}/{p.of}" for p in pages for ln in p.lines}   # 線を描いた図の番号
    rows = []

    def row(r: ER.Rel, out: bool) -> None:
        other = r.parent if out else r.child
        far = [_column(m, r.parent, c) for c in r.targets]
        mine, theirs = (r.attrs, far) if out else (far, r.attrs)
        cell = at.get(id(mine[0]))
        rows.append([str(len(rows) + 1), DB.Link(_names(m, other, True), m.item_file("entities", other)), "参照する" if out else "参照される",
                     ER.mult(r, turn=not out), DB.Link(_two(mine, True), f"#'{column_sheet}'!B{cell}" if cell else None), _two(theirs, True), ER.line_word(r)] + ([no[id(r)]] if split else []))
    rels = [ln["rel"] for p in pages for ln in p.lines]
    for r in rels:
        if r.child == eid:
            row(r, True)
    for r in rels:
        if r.child != eid:
            row(r, False)
    _warn(pages, f"テーブル定義書 {_s(e.get('name'))} の ER 図")
    lost = [r for r in ER.lost_relations(m) if r.child == eid]
    d = m.set_doc.get("entities") or {}
    whole = "全体の図は、テーブル一覧の物理 ER 図のシートにある。" if d else ""
    _sheet(bk, "ER 図", "このテーブルと、外部キーで直接つながるテーブルを示す。" + whole, pages,
           [("No.", 5, "short"), ("相手のテーブル", 30, "text"), ("向き", 12, "short"), ("多重度", 20, "short"), ("このテーブルの列", 20, "text"), ("相手の列", 20, "text"),
            ("線", 16, "text")] + ([("図", 7, "short")] if split else []), rows,
           "テーブルと列は、上が論理名、下が物理名。多重度は「このテーブル 対 相手のテーブル」。相手のテーブルを押すと定義書が、"
           f"このテーブルの列を押すと「{column_sheet.replace('.', '. ', 1)}」の行が開く。" + _why(m, rels) + _unshown(lost), base, empty=_unshown(lost) or NONE)
