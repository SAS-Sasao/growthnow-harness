"""doc_style — 自前の様式の体裁（templates/style.yaml）を読み、Word・Excel・HTML に当てる。

当てるのは自前の様式（公的な様式・発注元の様式の無い文書と、様式に無いので足したシート・列）だけ。
公的な様式（templates/public/）と発注元の様式（docs/templates/）の体裁は触らない。

    import doc_style as ST
    ST.color("indigo")          # "234E70"（# なし。Office 用）
    ST.hex("indigo")            # "#234E70"（HTML 用）
    ST.pt("table", "word")      # 10.0
    ST.word_document(doc)       # 標準・見出し・題の字体と大きさ（東アジアの字体も）
    ST.word_table(table)        # 表: スタイルを外し、見出しの網・横の罫だけ・数の右寄せ・TBD・空欄
    ST.excel_table(ws, 1, 1, last, ncols)   # Excel の表: 字体・見出しの網・数の書式と、表の種類（一覧／項目と文章）ごとの線
    ST.css_vars()               # HTML の :root の色の変数（ライト・ダーク）
"""
from __future__ import annotations

import functools
import pathlib
import re

import source_yaml as yaml

HERE = pathlib.Path(__file__).resolve().parent
STYLE = HERE.parent / "templates/style.yaml"
NUM = re.compile(r"^[+\-]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?\s*(%|円|万円|人日|人月|件|日|時間|h)?$")


@functools.lru_cache(maxsize=None)
def load(path: str | None = None) -> dict:
    p = pathlib.Path(path) if path else STYLE
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


@functools.lru_cache(maxsize=None)
def color(name: str) -> str:
    """色の名前（ink・indigo…）か "#RRGGBB" を、# なしの大文字の 6 桁にする。"""
    v = str((load().get("color") or {}).get(name, name))
    return v.lstrip("#").upper()


def repeat_color() -> str:
    """繰り返して書く項目の名前の字の色。様式を直している・古い版のままの案件の様式には無いことがあるので、そのときは既定の色。"""
    return color("repeat") if "repeat" in (load().get("color") or {}) else "56636F"


def hex(name: str) -> str:  # noqa: A001  （HTML 用。組み込みの hex とは別の名前空間で使う）
    return "#" + color(name)


@functools.lru_cache(maxsize=None)
def pt(kind: str, medium: str) -> float:
    v = (load().get("size") or {}).get(kind)
    if isinstance(v, dict):
        v = v.get(medium, v.get("word"))
    return float(max(float(v or 10), float((load().get("size") or {}).get("min", 10))))


def font() -> str:
    return str((load().get("font") or {}).get("family", "BIZ UDPゴシック"))


def font_css() -> str:
    f = load().get("font") or {}
    names = [f.get("family_en", "BIZ UDPGothic"), f.get("family", "BIZ UDPゴシック"), *(f.get("fallback") or [])]
    return ",".join(n if n in ("sans-serif", "monospace", "serif") else f'"{n}"' for n in dict.fromkeys(names))


def mono_css() -> str:
    names = (load().get("font") or {}).get("mono") or ["monospace"]
    return ",".join(n if n in ("sans-serif", "monospace", "serif") else f'"{n}"' for n in names)


def table_rule() -> dict:
    return load().get("table") or {}


def is_num(text: str) -> bool:
    return bool(NUM.match(str(text).strip()))


def is_tbd(text: str) -> bool:
    return str(text).strip().upper().startswith("TBD")


@functools.lru_cache(maxsize=None)
def mix(a: str, b: str, t: float) -> str:
    """色 a と b を t（0〜1、b の割合）で混ぜる。ダークの表示の色を style.yaml の色から作るのに使う。"""
    ca, cb = color(a), color(b)
    out = []
    for i in (0, 2, 4):
        x, y = int(ca[i:i + 2], 16), int(cb[i:i + 2], 16)
        out.append(round(x + (y - x) * t))
    return "#" + "".join(f"{v:02X}" for v in out)


# ---------------------------------------------------------------- HTML
def css_vars() -> tuple[str, str]:
    """(:root のライトの変数, ダークの変数)。名前は render.py の CSS が使うもの。"""
    light = {
        "--bg": "#FCFCFB", "--bg2": hex("indigo_light"), "--bg3": mix("indigo_light", "indigo", 0.12),
        "--row": mix("indigo_light", "white", 0.6), "--text": hex("ink"), "--muted": hex("gray"),
        "--border": hex("rule"), "--rule": hex("rule"), "--accent": hex("indigo"),
        "--chip": mix("indigo_light", "white", 0.3), "--chip-t": hex("indigo"), "--nil": hex("gray"),
        "--mark": "#FFF0B3", "--border2": mix("rule", "gray", 0.4), "--head": hex("indigo"),
        "--warn": mix("warn", "ink", 0.22), "--ng": hex("ng"), "--ok": "#3B7D56", "--info": mix("indigo", "white", 0.25),
    }
    dark = {
        "--bg": mix("ink", "#000000", 0.35), "--bg2": mix("indigo", "ink", 0.55), "--bg3": mix("indigo", "ink", 0.35),
        "--row": mix("ink", "#000000", 0.2), "--text": mix("indigo_light", "white", 0.3), "--muted": mix("rule", "gray", 0.2),
        "--border": mix("gray", "ink", 0.45), "--rule": mix("gray", "ink", 0.65), "--accent": mix("indigo", "white", 0.55),
        "--chip": mix("indigo", "ink", 0.6), "--chip-t": mix("indigo_light", "indigo", 0.15), "--nil": mix("rule", "gray", 0.3),
        "--mark": "#4D4100", "--border2": mix("gray", "ink", 0.15), "--head": mix("indigo", "white", 0.55),
        "--warn": mix("warn", "white", 0.35), "--ng": mix("ng", "white", 0.45), "--ok": "#7CC49A", "--info": mix("indigo", "white", 0.6),
    }
    return (";".join(f"{k}:{v}" for k, v in light.items()), ";".join(f"{k}:{v}" for k, v in dark.items()))


# ---------------------------------------------------------------- Word
def _rfonts(el, name: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    rpr = el.get_or_add_rPr() if hasattr(el, "get_or_add_rPr") else el
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.insert(0, rf)
    for a in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rf.set(qn(a), name)
    for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if rf.get(qn(a)) is not None:
            del rf.attrib[qn(a)]


def word_document(doc) -> None:
    """標準・題・見出し 1〜4・表の字体を style.yaml に合わせる（東アジアの字体も。テーマの字体は外す）。"""
    from docx.shared import Pt, RGBColor
    name = font()
    sizes = {"Normal": pt("body", "word"), "Title": pt("h1", "word"), "Heading 1": pt("h2", "word"),
             "Heading 2": pt("h3", "word"), "Heading 3": pt("body", "word") + 0.5, "Heading 4": pt("body", "word")}
    for st in doc.styles:
        if getattr(st, "type", None) not in (1, 3):   # 段落・表のスタイル
            continue
        try:
            st.font.name = name
            _rfonts(st.element, name)
        except (AttributeError, ValueError):
            continue
        if st.name in sizes:
            st.font.size = Pt(sizes[st.name])
            if st.name != "Normal":
                st.font.bold = True
                st.font.color.rgb = RGBColor.from_string(color("ink") if st.name != "Heading 1" else color("indigo"))
                st.font.italic = False
    # 見出し 1 の下に藍の線（スライドの題の下線と同じ見せ方）
    try:
        _para_bottom_rule(doc.styles["Heading 1"].element, color("indigo"), 12)
        _para_bottom_rule(doc.styles["Title"].element, color("indigo"), 12)   # 既定の題の線（明るい青）を藍にする
    except KeyError:
        pass


def _para_bottom_rule(style_el, col: str, sz_eighths: int) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    ppr = style_el.get_or_add_pPr()
    old = ppr.find(qn("w:pBdr"))
    if old is not None:
        ppr.remove(old)
    b = OxmlElement("w:pBdr")
    e = OxmlElement("w:bottom")
    for k, v in (("w:val", "single"), ("w:sz", str(sz_eighths)), ("w:space", "2"), ("w:color", col)):
        e.set(qn(k), v)
    b.append(e)
    ppr.append(b)


def _border(parent, edges: dict) -> None:
    """edges: {"top": (val, 1/8pt, color) …}。val が nil なら線を引かない。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    for edge, (val, sz, col) in edges.items():
        old = parent.find(qn(f"w:{edge}"))
        if old is not None:
            parent.remove(old)
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), val)
        if val != "nil":
            e.set(qn("w:sz"), str(sz))
            e.set(qn("w:space"), "0")
            e.set(qn("w:color"), col)
        parent.append(e)


def _shade(cell, col: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    tcPr = cell._tc.get_or_add_tcPr()
    old = tcPr.find(qn("w:shd"))
    if old is not None:
        tcPr.remove(old)
    s = OxmlElement("w:shd")
    s.set(qn("w:val"), "clear")
    s.set(qn("w:color"), "auto")
    s.set(qn("w:fill"), col)
    tcPr.append(s)


def _cell_borders(cell, edges: dict) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    tcPr = cell._tc.get_or_add_tcPr()
    b = tcPr.find(qn("w:tcBorders"))
    if b is None:
        b = OxmlElement("w:tcBorders")
        tcPr.append(b)
    _border(b, edges)


def word_table(table, header: bool = True, label_col: bool = False, id_col: int | None = None, size: float | None = None,
               fill_empty: bool = True) -> None:
    """表を style.yaml の作りにする: 表のスタイルを外し、上と見出しの下に藍の線、行の区切りは細い罫、縦の罫と外枠なし。
    見出しの行（label_col なら 1 列目）は薄い藍の網と太字。数は右寄せ、空欄は「—」（灰）、TBD は太字と下線。"""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor
    tr = table_rule()
    tbl = table._tbl
    tblPr = tbl.tblPr
    st = tblPr.find(qn("w:tblStyle"))
    if st is not None:
        tblPr.remove(st)
    look = tblPr.find(qn("w:tblLook"))
    if look is not None:
        tblPr.remove(look)
    rule = (int(float((tr.get("row_rule") or {}).get("width_pt", 0.5)) * 8), color((tr.get("row_rule") or {}).get("color", "rule")))
    head = (int(float((tr.get("head_rule") or {}).get("width_pt", 1.5)) * 8), color((tr.get("head_rule") or {}).get("color", "indigo")))
    b = tblPr.find(qn("w:tblBorders"))
    if b is None:
        b = OxmlElement("w:tblBorders")
        tblPr.append(b)
    nil = ("nil", 0, "")
    _border(b, {"top": ("single", head[0], head[1]) if header else ("single", rule[0], rule[1]),
                "left": nil, "bottom": ("single", rule[0], rule[1]), "right": nil,
                "insideH": ("single", rule[0], rule[1]), "insideV": nil if not tr.get("vertical_rules") else ("single", rule[0], rule[1])})
    mar = tblPr.find(qn("w:tblCellMar"))
    if mar is None:
        mar = OxmlElement("w:tblCellMar")
        tblPr.append(mar)
    pad = tr.get("cell_pad_pt") or {}
    for edge, v in (("top", pad.get("y", 2)), ("bottom", pad.get("y", 2)), ("left", pad.get("x", 4)), ("right", pad.get("x", 4))):
        old = mar.find(qn(f"w:{edge}"))
        if old is not None:
            mar.remove(old)
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:w"), str(int(float(v) * 20)))
        e.set(qn("w:type"), "dxa")
        mar.append(e)
    fill = color(tr.get("head_fill", "indigo_light"))
    body_pt, head_pt = pt("table", "word"), pt("table_head", "word")
    if size and float(size) >= pt("min", "word"):   # 文書の layout.font_size（下限より小さい指定は使わない）
        body_pt = head_pt = float(size)
    gray, ink = RGBColor.from_string(color("gray")), RGBColor.from_string(color("ink"))
    empty = str(tr.get("empty", "—"))
    for i, row in enumerate(table.rows):
        is_head = header and i == 0
        for j, cell in enumerate(row.cells):
            lab = is_head or (label_col and j == 0)
            if lab:
                _shade(cell, fill)
            if is_head:
                _cell_borders(cell, {"bottom": ("single", head[0], head[1])})
            text = cell.text
            if not text.strip() and not is_head and fill_empty:
                cell.paragraphs[0].add_run(empty)
            for p in cell.paragraphs:
                if not lab and not label_col and is_num(text) and len(cell.paragraphs) == 1:   # 「項目 | 値」の表は寄せない
                    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                for r in p.runs:
                    r.font.size = Pt(head_pt if is_head else body_pt)
                    r.font.color.rgb = ink
                    if (lab and tr.get("head_bold", True)) or (j == id_col and not is_head and tr.get("id_bold", True)):
                        r.bold = True
                    if r.text == empty and not lab:
                        r.font.color.rgb = gray
                if not lab:
                    _mark_tbd(p, tr.get("tbd") or {})
            for p in cell.paragraphs:   # 表のスタイルを外すと本文の段落の間隔（後ろの空き）が付くので、セルの中は詰める
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.0
    if header and table.rows:
        trPr = table.rows[0]._tr.get_or_add_trPr()
        if trPr.find(qn("w:tblHeader")) is None:
            trPr.append(OxmlElement("w:tblHeader"))
    widen_for_tokens(table, body_pt)


TBD_RE = re.compile(r"(?<![A-Za-z0-9_])(TBD)(?![A-Za-z0-9_])")


def _mark_tbd(p, tb: dict) -> None:
    """段落の中の「TBD」だけを太字と下線にする（前後の文は元のまま。run を分ける）。"""
    import copy
    for r in list(p.runs):
        parts = TBD_RE.split(r.text)
        if len(parts) == 1:
            continue
        anchor = r._r
        r.text = parts[0]
        for k, part in enumerate(parts[1:], 1):
            if not part:
                continue
            el = copy.deepcopy(r._r)
            anchor.addnext(el)
            anchor = el
            from docx.text.run import Run
            nr = Run(el, p)
            nr.text = part
            if k % 2 == 1:   # 分けた奇数番目が TBD
                nr.bold = bool(tb.get("bold", True))
                nr.underline = bool(tb.get("underline", True))
        if not parts[0]:
            r._r.getparent().remove(r._r)


TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/\-]*")


def widen_for_tokens(table, size_pt: float, cap: int = 12) -> None:
    """ID（RFP-018・SH-11 など）や短い英数字が途中で折れないよう、列を最長の語の幅まで広げる（広い列から借りる）。
    cap より長い語（パスなど）は折れてもよいとして cap で打ち切る。表の幅の合計は変えない。"""
    from docx.oxml.ns import qn
    from docx.shared import Twips
    import doc_layout as DL
    grid = table._tbl.tblGrid.findall(qn("w:gridCol"))
    if not grid or not table.rows:
        return
    widths = [int(g.get(qn("w:w")) or 0) for g in grid]
    pad = int(float((table_rule().get("cell_pad_pt") or {}).get("x", 4)) * 2 * 20) + 140
    unit = size_pt * 0.72 * 20   # 半角 1 文字（dwidth 1）の幅（twips）。BIZ UDP の英数字は広いので多めに見積もる（Word で実測して決めた）
    need = []
    for c in range(len(widths)):
        longest = 0
        for row in table.rows:
            cells = row.cells
            if c < len(cells):
                for t in TOKEN.findall(cells[c].text):
                    longest = max(longest, min(DL.dwidth(t), cap))
        need.append(int(longest * unit) + pad if longest else 0)
    for c in range(len(widths)):
        lack = need[c] - widths[c]
        while lack > 0:
            slack = [(widths[k] - max(need[k], 900), k) for k in range(len(widths)) if k != c]
            if not slack:
                break
            room, k = max(slack)
            if room <= 0:
                break
            take = min(room, lack)
            widths[k] -= take
            widths[c] += take
            lack -= take
    for g, w in zip(grid, widths):
        g.set(qn("w:w"), str(w))
    for row in table.rows:
        for cell, w in zip(row.cells, widths):
            cell.width = Twips(w)


def word_shade(cell, name: str = "indigo_light") -> None:
    """セルに網（style.yaml の色の名前）。大日程の期間のセルなど。"""
    _shade(cell, color(name))


def word_undecided(cell) -> None:
    """未決のセル: 破線の枠（marks.undecided。色は warn）。白黒でも破線で分かる。"""
    mk = (load().get("marks") or {}).get("undecided") or {}
    col = color(mk.get("color", "warn"))
    val = "dashed" if mk.get("frame", "dashed") == "dashed" else "single"
    _cell_borders(cell, {e: (val, 6, col) for e in ("top", "left", "bottom", "right")})


def excel_undecided(cell) -> None:
    from openpyxl.styles import Border, Font, Side
    mk = (load().get("marks") or {}).get("undecided") or {}
    col = color(mk.get("color", "warn"))
    side = Side(style="dashed" if mk.get("frame", "dashed") == "dashed" else "thin", color=col)
    cell.border = Border(left=side, right=side, top=side, bottom=side)
    cell.font = Font(name=font(), sz=pt("table", "excel"), color=col, bold=True)


def word_page(doc) -> None:
    """紙と余白（style.yaml の page.word）。向きは文書の layout が決める（横なら set_landscape の後に呼ぶ）。"""
    from docx.shared import Mm
    pg = (load().get("page") or {}).get("word") or {}
    m = Mm(float(pg.get("margin_mm", 20)))
    for s in doc.sections:
        if str(pg.get("size", "A4")).upper() == "A4":
            w, h = Mm(210), Mm(297)
            if s.page_width > s.page_height:
                w, h = h, w
            s.page_width, s.page_height = w, h
        s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = m


# ---------------------------------------------------------------- Excel
@functools.lru_cache(maxsize=None)
def excel_fonts():
    """(本文の字, 見出しの字)。どのセルにも同じ 1 つを使う。書き換えない（変えたいときは新しい Font を作る）。"""
    from openpyxl.styles import Font
    name, sz = font(), pt("table", "excel")
    return (Font(name=name, sz=sz, color=color("ink")), Font(name=name, sz=pt("table_head", "excel"), bold=True, color=color("ink")))


def quick_styles(wb) -> None:
    """ブックの体裁の一覧（字・塗り・線・そろえ・保護）を StyleIndex に替える。様式から読んだブックにも使える（並びと番号は変わらない）。"""
    import style_index   # openpyxl を読むので、Excel を作るときだけ
    for table in ("_fonts", "_fills", "_borders", "_alignments", "_protections"):
        setattr(wb, table, style_index.StyleIndex(getattr(wb, table)))
    for value in (*excel_fonts(), excel_grid()):   # どのセルにも同じ 1 つを使う物。中身を比べるのを 1 度で済ませる
        style_index.share(value)


def excel_align(**kw):
    """そろえ方。同じ指定には同じ 1 つを返すので、書き換えない。"""
    import style_index
    return style_index.align(**kw)


def excel_workbook(wb) -> None:
    """新しく作ったブックの既定の字体（styles.xml の fonts[0]）を style.yaml の字体にする。
    空のセル・後で足す行・行の既定の高さもこの字体になる。様式から読んだブックには使わない（様式の既定を守る）。"""
    from openpyxl.styles import Font
    from openpyxl.utils.indexed_list import IndexedList
    if len(wb._fonts) == 1:   # Workbook() の直後だけ（まだ誰も字体を足していない）
        wb._fonts = IndexedList([Font(name=font(), sz=pt("body", "excel"), family=3, charset=128)])
    quick_styles(wb)


def _line_spec() -> dict:
    return table_rule().get("excel_lines") or {}


# 1 件 1 行の表（design_books.Book.items）を置いたシートの印（シート単位の隠し名前）。見出しと列の数では、同じ「項目・内容」の
# 別の表と見分けられないので、書く側が印を付け、確かめる側（doc_layout.table_blocks）は印を読む
ITEMS_MARK = "_gn_items"


def mark_items(ws, kind: str = "items") -> None:
    """kind は style.yaml の表の種類（items: 1 件 1 行の項目と内容 / anchor: 機能要件 / review: 計画の見直しの差）。"""
    from openpyxl.workbook.defined_name import DefinedName
    ws.defined_names[ITEMS_MARK] = DefinedName(ITEMS_MARK, attr_text="TRUE" if kind == "items" else f'"{kind}"', hidden=True)


def items_kind(ws) -> str | None:
    """印を付けたシートの表の種類。印が無ければ None。"""
    mark = ws.defined_names.get(ITEMS_MARK)
    return None if mark is None else "items" if '"' not in (mark.attr_text or "") else mark.attr_text.strip('"')


def is_items(ws) -> bool:
    return items_kind(ws) == "items"


def table_kind(cols: int, heads=()) -> str:
    """Excel の表の種類（style.yaml の table.excel_lines）。書く側（excel_table）と確かめる側（doc_layout.table_blocks）が同じ決めを使う。
    3 列以上は一覧（list）、2 列以下は項目と文章（text）。2 列でも 1 行が 1 件の表は two_col_lists に見出しで登録する。
    cols は見える列の数（横に結合した列は 1 つと数える）、heads は先頭の行の文字。1 件 1 行の表（items）はここでは決めない（印で見分ける）。"""
    heads = [str(h or "").replace("\n", "") for h in heads]
    if cols >= 3:
        return "list"
    for x in _line_spec().get("two_col_lists") or []:
        want = x["heads"]
        if len(heads) == len(want) and all(h.startswith(w) for h, w in zip(heads, want)):
            return "list"
    return "text"


@functools.lru_cache(maxsize=None)
def line_color(kind: str, part: str) -> str | None:
    """種類 kind の表の、外枠（frame）・行の間（row）・列の間（col）の線の色。引かないなら None。"""
    v = _line_spec()["kinds"][kind][part]
    return None if v in (None, "none") else color(v)


def label_line(kind: str) -> tuple[str | None] | None:
    """種類 kind が、項目の列と内容の間の線を別に決めているときの色（1 つ組。(None,) は引かない）。決めていなければ None。"""
    spec = _line_spec()["kinds"][kind]
    return (line_color(kind, "label"),) if "label" in spec else None


def subhead_line(kind: str) -> str | None:
    """種類 kind が、表の中の見出しの行の上と左の線を別に決めているときの色。決めていなければ None。"""
    return line_color(kind, "subhead") if "subhead" in _line_spec()["kinds"][kind] else None


def excel_pad(width: float | None = None) -> int:
    """Excel の表の左寄せのセルの字下げの数（決めは style.yaml の table.excel_pad）。width は列幅で、狭い列は 0。"""
    rule = table_rule()["excel_pad"]
    return 0 if width is not None and width < rule["min_width"] else rule["indent"]


def _make_edges(left: str | None, right: str | None, top: str | None, bottom: str | None):
    """四方の細い線（色。None は引かない）。"""
    from openpyxl.styles import Border, Side
    import style_index
    return style_index.share(Border(**{k: Side(style="thin", color=v) if v else Side()
                                       for k, v in (("left", left), ("right", right), ("top", top), ("bottom", bottom))}))


# 同じ指定には同じ 1 つを返す。飾り（@）で書くと、スライドの指紋（tools/gen_fingerprint.py）に入り、案件の PowerPoint が古い扱いになる
_edges = functools.lru_cache(maxsize=None)(_make_edges)


def excel_lines(ws, r1: int, c1: int, r2: int, c2: int, kind: str) -> None:
    """表の範囲に、種類ごとの線を引く。Excel の表の線の色と引き方を決めるのはここだけ。結合した範囲は、中のセルにも引いてよい（見えない）。"""
    side = {p: line_color(kind, p) for p in ("frame", "row", "col")}
    side["label"] = side["col"]
    if label := label_line(kind):
        side["label"] = label[0]
    for r in range(r1, r2 + 1):
        for c in range(c1, c2 + 1):
            around = ("frame" if c == c1 else "label" if c == c1 + 1 else "col", "frame" if c == c2 else "label" if c == c1 else "col",
                      "frame" if r == r1 else "row", "frame" if r == r2 else "row")
            ws.cell(row=r, column=c).border = _edges(*[side[k] for k in around])   # 組は多くて十数とおり


@functools.lru_cache(maxsize=None)
def excel_grid():
    """一覧の表のセル 1 つの四方の線。範囲で引けない所（入力の欄が離れて並ぶ上の欄など）だけで使う。"""
    from openpyxl.styles import Border, Side
    side = Side(style="thin", color=line_color("list", "frame"))
    return Border(left=side, right=side, top=side, bottom=side)


def excel_same(src, dst) -> None:
    """src の体裁（字・網・線・位置）を、値を変えずに dst へ写す。"""
    from copy import copy
    dst._style = copy(src._style)


def excel_close(cell, head) -> None:
    """頁で切る表の、前の頁の最後の行の下に、表の外枠の線を引く（外枠は見出しの行の上の線と同じ）。"""
    from openpyxl.styles import Border
    b = cell.border
    cell.border = Border(left=b.left, right=b.right, top=b.top, bottom=head.border.top)


def excel_header(cell) -> None:
    from openpyxl.styles import Alignment, PatternFill
    tr = table_rule()
    _, hf = excel_fonts()
    cell.font = hf
    cell.fill = PatternFill("solid", fgColor=color(tr.get("head_fill", "indigo_light")))
    cell.border = excel_grid()
    cell.alignment = Alignment(wrap_text=True, vertical="center")


def excel_label(cell) -> None:
    """項目名のセル: 見出しと同じ字と網で、文の 1 行目とそろうように上に置く。線は変えない（表の種類が決める）。"""
    from openpyxl.styles import Alignment, PatternFill
    cell.font = excel_fonts()[1]
    cell.fill = PatternFill("solid", fgColor=color(table_rule().get("head_fill", "indigo_light")))
    cell.alignment = Alignment(wrap_text=True, vertical="top")


def excel_repeat_labels(ws, first: int, last: int, col: int = 1) -> None:
    """項目名の列の first〜last の行（同じ項目）の全部に first の行の名前を書く。印刷で頁をまたいでも、続きの先頭で何の項目かが分かり、
    フィルターで項目ごとに絞れる（縦の結合はしない）。2 行目からは薄い字で太くせず、項目の中の行の間には線を引かない。
    excel_table の後（線と項目の体裁を当てた後）に呼ぶ。"""
    from openpyxl.styles import Border, Font
    top = ws.cell(row=first, column=col)
    for r in range(first, last + 1):
        c = ws.cell(row=r, column=col)
        o = c.border
        c.border = Border(left=o.left, right=o.right, top=o.top if r == first else None, bottom=o.bottom if r == last else None)
        if r > first:
            c.value = top.value
            f = c.font
            c.font = Font(name=f.name, sz=f.sz, bold=False, color=repeat_color())


def is_repeat(cell) -> bool:
    """繰り返して書いた項目の名前（excel_repeat_labels の 2 行目から）か。上の行との間に線を引かない。"""
    return _rgb(cell.font.color) == repeat_color()


def excel_no_formulas(ws) -> None:
    """原本の文を書いた升が「=」で始まると数式になり、Excel がブックを開けないことがある。式を書かないシートは、全部を文のままにする。"""
    for row in ws.iter_rows():
        for c in row:
            if c.data_type == "f":
                c.data_type = "s"


@functools.lru_cache(maxsize=None)
def _body_align(wrap: bool, horizontal: str | None):
    from openpyxl.styles import Alignment
    return Alignment(wrap_text=wrap, vertical="top", horizontal=horizontal)


def excel_body(cell) -> None:
    from openpyxl.styles import Font
    tr = table_rule()
    bf, _ = excel_fonts()
    v = cell.value
    f = bf
    if isinstance(v, str) and is_tbd(v):
        tb = tr.get("tbd") or {}
        f = Font(name=bf.name, sz=bf.sz, color=bf.color, bold=bool(tb.get("bold", True)),
                 underline="single" if tb.get("underline", True) else None)
    cell.font = f
    cell.border = excel_grid()
    al = cell.alignment
    horiz = al.horizontal
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        horiz = "right"
        if not cell.number_format or cell.number_format == "General":
            cell.number_format = "#,##0" if float(v).is_integer() else "#,##0.###"
    elif isinstance(v, str) and is_num(v):
        horiz = "right"
    import style_index
    cell.alignment = style_index.share(_body_align(True if al.wrap_text is None else al.wrap_text, horiz))


def excel_table(ws, head_row: int, first_col: int, last_row: int, last_col: int, label_col: bool = False,
                id_col: int | None = None, head: bool = True, kind: str | None = None) -> str:
    """Excel の表に style.yaml の体裁を当て、種類ごとの線を引く。返すのは表の種類。
    種類は見える列の数と見出しで決める（table_kind）ので、横に結合する列は先に結合しておく。kind は業務フロー（flow）と 1 件 1 行の表（items）だけで渡す。
    label_col は左の列を項目名にする。head=False は見出しの行が無い表（1 行目から項目名と値）。
    id_col（列の番号）は太字。空のセルは空のまま（入力する欄・絞り込みを壊さないため。「—」は Word・HTML だけ）。"""
    from openpyxl.styles import Font
    tr = table_rule()
    inner = {(r, c) for m in ws.merged_cells.ranges for r in range(m.min_row, m.max_row + 1) for c in range(m.min_col + 1, m.max_col + 1)}
    for r in range(head_row, last_row + 1):
        for c in range(first_col, last_col + 1):
            cell = ws.cell(row=r, column=c)
            if head and r == head_row:
                excel_header(cell)
                continue
            excel_body(cell)
            if label_col and c == first_col:
                excel_label(cell)
            elif c == id_col and tr.get("id_bold", True):
                f = cell.font
                cell.font = Font(name=f.name, sz=f.sz, color=f.color, bold=True, underline=f.underline)
    if kind is None:
        seen = [[c for c in range(first_col, last_col + 1) if (r, c) not in inner] for r in range(head_row, last_row + 1)]
        kind = table_kind(max(len(x) for x in seen), [ws.cell(row=head_row, column=c).value for c in seen[0]])
    excel_lines(ws, head_row, first_col, last_row, last_col, kind)
    return kind


def excel_page(lay: dict | None = None) -> dict:
    """自前の Excel の印刷の既定（style.yaml の page.excel）に、文書の layout を重ねる。
    紙は決めない（doc_layout の既定: 横向きの A4 の 1.6 倍より広い表だけ A3。縮めすぎて読めなくなるのを防ぐ）。"""
    pg = (load().get("page") or {}).get("excel") or {}
    lay = dict(lay or {})
    lay.setdefault("orientation", pg.get("orientation", "landscape"))
    lay.setdefault("fit_width", bool(pg.get("fit_width", 1)))
    return lay


def excel_title(cell) -> None:
    from openpyxl.styles import Font
    cell.font = Font(name=font(), sz=pt("h3", "word"), bold=True, color=color("indigo"))


def _rgb(col) -> str:
    v = getattr(col, "rgb", None)
    return v[-6:].upper() if isinstance(v, str) else ""


def is_excel_title(cell) -> bool:
    """excel_title を当てたセルか（題の字の大きさ・太字・藍）。"""
    f = cell.font
    return bool(f.b) and f.sz == pt("h3", "word") and _rgb(f.color) == color("indigo").upper()


def has_head_fill(cell) -> bool:
    """見出しの体裁の網（太字と自前の網の色）を持つセルか。罫は見ない。
    網は薄い藍のほか、側ごとに色を分ける表（レビュー指摘表）の藍と灰も見出しとみなす。"""
    fills = {color(x).upper() for x in (table_rule().get("head_fill", "indigo_light"), "indigo_light", "indigo", "rule")}
    return bool(cell.font.b) and cell.fill.fill_type == "solid" and _rgb(cell.fill.fgColor) in fills


def is_excel_header(cell) -> bool:
    """表の見出しの体裁のセルか（太字・自前の網の色・上と下の線）。左の項目名の列も同じ体裁なので、見出しの行かは並びで見分ける
    （doc_layout の _header_cells: 1 つだけで右に欄が続くセルは項目名）。"""
    return has_head_fill(cell) and all(x is not None and x.style for x in (cell.border.top, cell.border.bottom))


def in_own_table(cell) -> bool:
    """自前の体裁の表のセルか（excel_lines の色の細い線がある）。様式の表は含めない。"""
    b, own = cell.border, {color("line"), color("line_soft")}
    return any(s is not None and s.style and _rgb(s.color) in own for s in (b.top, b.bottom, b.left, b.right))


def excel_note(cell) -> None:
    from openpyxl.styles import Alignment, Font
    cell.font = Font(name=font(), sz=pt("note", "excel"), color=color("gray"))
    cell.alignment = Alignment(wrap_text=True, vertical="top")
