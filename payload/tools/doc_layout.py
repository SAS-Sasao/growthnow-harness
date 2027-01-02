#!/usr/bin/env python3
"""doc_layout — Word・Excel の体裁の既定と、見た目の検査（tools/visual_check.py）が使う見積もり。

生成器（render.py・render_forms.py）と検査が同じ見積もりを使うので、「作るときは収まると思ったのに検査で崩れと言われる」が起きない。
見積もりは概算（全角を 2・半角を 1 と数える）。実物の見た目は visual_check の撮影で確かめる。

案件の側で体裁を変えるときは、tools/ を直さず、文書の目録の layout で上書きする（docs/templates/templates.yaml に同じ id で書く）:

  layout:
    orientation: landscape     # portrait / landscape。Word は全体、Excel は流し込んだシートの印刷の向き（既定: 幅で自動）
    fit_width: true            # Excel: 印刷を横 1 ページに収める（既定 true）
    wrap: true                 # Excel: 入れたセルを折り返す（既定 true）
    font_size: 9               # Word: 表の文字の大きさ（pt。既定 9）/ Excel: 入れたセルの文字（既定は様式のまま）
    paper: A3                  # Excel: 紙（A4 / A3。既定: 横向きの A4 の 1.6 倍より広ければ A3）
    max_table_cols: 6          # Word: これより列の多い表は、1 件ずつ「項目 | 値」の表にする
    col_widths: {問い: 60}     # Excel: 列（見出しの文字列か列の記号）→ 幅（文字数）。Word: 列の見出し → 比
    max_col_width: 60          # Excel: 自動で決める列幅の上限（文字数）
    sheets: {シート名: {...}}  # Excel: シートごとの上書き（上と同じキー）
"""
from __future__ import annotations

import math
import re
import unicodedata

import doc_style as ST
import line_breaks as LB

LIST_SHEET = "リスト"
LINE = 1.3          # 行の高さ ÷ 文字の大きさ
PAD_PT = 4          # 行の上下の余白（pt）
HEAD_PAD_PT = 8     # 見出しの行と題の行の上下の余白（pt）。本体と同じ余白では、見出しの太字が線に触れて見える
UNIT_PT = 5.25      # Excel の列幅 1（標準の文字 1 つ分 = 7px）を pt にした値
MAX_ROW_PT = 409    # Excel の行の高さの上限


def dwidth(s: str) -> float:
    """表示の幅（Excel の列幅の単位。標準の文字「0」が 1）。全角（W・F・A）を 2、半角の英数字・記号を 0.9 と数える。"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WFA" else 0.9 for ch in str(s))


NO_LINE_START = set("、。，．,.）)」』】〕・ー々ぁぃぅぇぉっゃゅょァィゥェォッャュョ")
NO_LINE_END = set("（(「『【〔")
URL_TOKEN = LB.URL_TOKEN
# 1 件 1 行のシート（design_books.Book.items）: 行の形ごとの (左の列, 右の列, 1 行の全角の字数。None は折らない) と、題の下の文の幅の上限
ITEM_PARTS = {"full": ((2, 4, LB.BODY_MAX),), "no": ((2, 2, None), (3, 4, LB.BODY_MAX)), "pair": ((2, 3, 16), (4, 4, 37))}
ITEM_LEAD = 96   # 列幅の単位（全角で 48 字）
# 「機能要件」のシート（anchor_sheet）の列の幅（項目・番号・原則・根拠・確かめるシナリオ）。1 行の字数は anchor_per
ANCHOR_WIDTHS = (20, 11, 54, 32, 42)
# 横の紙に縮めて刷る、項目と番号つきの表のシート（anchor_sheet）: 種類（style.yaml の table.excel_lines）→ 列の幅
SHEET_WIDTHS = {"anchor": ANCHOR_WIDTHS, "review": (18, 11, 34, 26, 26, 44)}   # review は計画の見直しの差（plan_review）


def anchor_per(c1: int, c2: int, kind: str = "anchor") -> float:
    """「機能要件」と同じ作りのシートの c1〜c2 列に入れる 1 行の全角の字数。横の紙に縮めて刷るので、列の幅いっぱいまで使う。"""
    return sum(SHEET_WIDTHS[kind][c1 - 1:c2]) / 2 * 1.15


def item_parts(kind: str) -> dict[tuple[int, int], float | None]:
    """1 件 1 行のシートの種類（items と SHEET_WIDTHS の種類）ごとの {(左の列, 右の列): 1 行の全角の字数}。書く側と検査（visual_check）が同じ値を使う。"""
    if kind in SHEET_WIDTHS:
        n = len(SHEET_WIDTHS[kind])
        return {(a, b): anchor_per(a, b, kind) for a, b in ((2, n), (3, n), *((c, c) for c in range(2, n + 1)))}
    return {(x, y): n for parts in ITEM_PARTS.values() for x, y, n in parts}


# 変更の中身のシート（change_sheet）: 項目・番号と 3 列。前と後の文を並べるので、機能要件より右の 2 列が広い（合計は同じ）
SHEET_WIDTHS["change"] = (20, 11, 30, 48, 50)


def hard_wrap(text: str, width_chars: float) -> str:
    """改行を自分で入れて、1 行を width_chars（Excel の列幅の単位）以内にする。改行の決まりはスライドと同じ（line_breaks.wrap）:
    「。」の後は必ず改行し、「、」は 1 行に入らないときだけ、語の途中では折らない。URL は割らず、前後の文とつなぐと入らないときは自分の行に置く
    （URL だけで width_chars を超える行は残る）。文字は変えない（段落の末尾の空白だけ落とす）。

    LibreOffice は、セルの字体が無い環境（CI の Ubuntu）で、測った幅と描いた幅がずれて折り返しが紙の外へ出ることがある。
    描き手の折り返しに頼らず、行を先に切っておく。"""
    out = []
    for para in str(text).split("\n"):
        cuts, at = [0], 0
        for line in LB.wrap_keeping_urls(para, width_chars, dwidth, "dwidth", cut=False)[:-1]:
            at += len(line)
            end = at + len(para[at:]) - len(para[at:].lstrip(" "))   # 切る所の空白は、前の行の末尾に残す（文字を変えない）
            if cuts[-1] < end < len(para):
                cuts.append(end)
        out += [para[a:b] for a, b in zip(cuts, cuts[1:] + [len(para.rstrip())])]
    return "\n".join(out)


def lines_needed(text: str, width_chars: float, font_scale: float = 1.0) -> int:
    """幅 width_chars（Excel の列幅の単位）に折り返して入れたときの行数。"""
    width_chars = max(width_chars, 1.0)
    n = 0
    for line in str(text).split("\n"):
        n += max(1, math.ceil(dwidth(line) * font_scale / (width_chars * 0.95)))
    return n


# 自前の字体（BIZ UDPゴシック。太字との広い側）の半角 0x20〜0x7E の幅（1/2048 em。字体のファイルの hmtx から取った。2026-12-26）。
# 全角のかなは 0.84〜1.0 em だが 1.0 と数える（5% ほど多めの見積もりになり、本物の Excel で切れない側に倒す）
ASCII_EM = [
    683, 758, 1065, 1925, 1638, 2048, 1864, 655, 1034, 1044, 1024, 1720, 676, 983, 676, 1024, 1556, 1290, 1556, 1556, 1556, 1556, 1556, 1556,
    1556, 1556, 696, 696, 1720, 1720, 1720, 1638, 2007, 1597, 1577, 1659, 1741, 1434, 1372, 1761, 1720, 901, 1147, 1556, 1249, 2048, 1720,
    1802, 1556, 1843, 1556, 1495, 1434, 1761, 1556, 2048, 1679, 1516, 1536, 1126, 1638, 1126, 1024, 625, 1024, 1352, 1495, 1311, 1495, 1413,
    1044, 1372, 1475, 655, 819, 1352, 737, 1966, 1475, 1434, 1495, 1495, 1004, 1208, 1004, 1475, 1229, 1843, 1270, 1311, 1188, 1106, 901, 1106, 1024]
HALF_EM = set("（）「」『』【】〔〕・")   # 全角の字の番号でも 0.5 em の字
DIGIT_EM = 0.76       # 数字の幅。列幅 1 は、既定の字体の数字 1 つ分（画素に丸める）
CELL_PAD_PX = 5       # 列幅のうち字に使えない画素（左右の合計）
WRAP_SAFETY = 0.95    # 横 1 頁に縮めて刷ると字が幅を 5〜10% 多く食う（date_width の実測）ので、使える幅を小さく見る
INDENT_PT = 10.0      # 字下げ 1 つ分（既定の字体の空白 3 つ分）
WORD = re.compile(r"[!-~]+")


def em_width(ch: str) -> float:
    if " " <= ch <= "~":
        return ASCII_EM[ord(ch) - 32] / 2048
    if ch in HALF_EM:
        return 0.5
    if ch in "、。":
        return 0.6
    return 1.0 if unicodedata.east_asian_width(ch) in "WFA" else 0.8


def own_book(ws) -> bool:
    """ブックの既定の字体が自前の字体か（doc_style.excel_workbook で作ったブック）。様式のブックは別の字体で、列幅の 1 の大きさも違う。"""
    fonts = getattr(ws.parent, "_fonts", None)
    return bool(fonts) and fonts[0].name == ST.font()


def text_lines(text: str, width_pt: float, size_pt: float) -> int:
    """自前の字体で、幅 width_pt に折り返したときの行数。英数字の並びは途中で割らず、句読点は行頭に置かない（Excel の折り返しと同じ）。"""
    n = 0
    for para in str(text).split("\n"):
        toks, i = [], 0
        for m in WORD.finditer(para):
            toks += [*para[i:m.start()], m.group(0)]
            i = m.end()
        toks += list(para[i:])
        lines, used, prev = 1, 0.0, 0.0
        for tok in toks:
            w = sum(em_width(ch) for ch in tok) * size_pt
            if tok != " " and used and used + w > width_pt:
                lines += 1
                used = prev if tok in NO_LINE_START else 0.0   # 句読点は前の字と一緒に次の行へ
            used += w
            if used > width_pt and used == w:   # 1 行より長い英数字は、字の所で割れる
                lines += math.ceil(used / width_pt) - 1
                used %= width_pt
            prev = w
        n += lines
    return n


NUMBER_HEADS = ("No.", "No", "番号")
SHRUNK = 1.22       # 表の幅が、用紙の刷れる幅のこの倍を超えると「大きく縮めて刷る」と見る。本物の Excel で、2 桁の番号は横向きの A4 の
#                     全幅 168 では 1 行、172 では折れ始めた（2027-01-01 に実測）
_NUMBER = re.compile(r"[0-9]+")


def number_widths(ws, cols: list[tuple[str, float]], rows: list[list], paper: str | None = None) -> list[float]:
    """列の幅の並び。番号の列（見出しが No.・No・番号 で、値が数）の番号が 1 行に入る幅にし、増えた分はいちばん広いほかの列から引く
    （印刷の幅の合計は変えない）。広げるのは 3 桁以上の番号がある表と、2 桁の番号があって大きく縮めて刷る表だけ（ほかは元の幅のまま）。
    cols: (見出し, 幅) の並び。rows: 升の値の並び。paper: 用紙を決めて刷る表は "A3" か "A4"（無ければ print_setup と同じに決める）。
    右寄せの升には字下げが 1 つ付くことがある（tools/design_books.py）ので、その分も見込む。横 1 頁に縮めて刷る表では字が幅を多く食うので、
    1 桁分の余りを見る（本物の Excel で、4 桁は余りを見ない幅 7 では 2 行に、3 桁は幅 5 では 1 字ずつに折れた）。"""
    widths = [w for _, w in cols]
    others = [k for k, (h, _) in enumerate(cols) if h not in NUMBER_HEADS]
    for j, (head, w) in enumerate(cols):
        if head not in NUMBER_HEADS or not others:
            continue
        digits = max((len(str(r[j])) for r in rows if j < len(r) and _NUMBER.fullmatch(str(r[j]))), default=0)
        used, a4 = sum(widths) * UNIT_PT, printable_width_pt(ws, True, a3=False)
        a3 = paper == "A3" or (paper is None and used > a4 * 1.6)
        if digits < 2 or digits == 2 and used <= printable_width_pt(ws, True, a3=a3) * SHRUNK:
            continue
        need = w
        while text_lines("0" * (digits + 1), text_width_pt(ws, need, 1), ST.pt("table", "excel")) > 1:
            need += 1
        widest = max(others, key=lambda k: widths[k])
        widths[widest] -= need - w
        widths[j] = need
    return widths


def digit_px(ws) -> int:
    """列幅 1 の画素数（本の標準の字の数字 1 つ分）。自前の字体のブック用。"""
    return max(1, round(DIGIT_EM * float(ws.parent._fonts[0].sz or 10) * 96 / 72))


def text_width_pt(ws, width_chars: float, indent: float = 0) -> float:
    """列幅 width_chars（Excel の単位）のうち、折り返しの見積もりで字に使える幅（pt）。自前の字体のブック用。"""
    digit = digit_px(ws)
    return max(1.0, ((width_chars * digit - CELL_PAD_PX) * 0.75 - indent * INDENT_PT) * WRAP_SAFETY)


def cell_need_pt(ws, cell, avail: float) -> float:
    """折り返しのセルの文が切れない行の高さ（pt）。avail は列幅（Excel の単位）。作る側と検査（visual_check の E2）が同じ見積もりを使う。"""
    sz = font_size(cell)
    if own_book(ws) and cell.font.name == ST.font():
        return row_height_pt(text_lines(str(cell.value), text_width_pt(ws, avail, cell.alignment.indent or 0), sz), sz)
    return row_height_pt(lines_needed(cell.value, avail, sz / 11), sz)


def row_height_pt(lines: int, size_pt: float = 11) -> float:
    return min(MAX_ROW_PT, round(lines * size_pt * LINE + PAD_PT, 1))


def date_width(size_pt: float) -> float:
    """西暦 4 桁の日付（yyyy/m/d）の列に要る幅（Excel の列幅の単位）。足りないと「#######」になって読めない。

    一番幅を取るのは 1 が 1 つだけの 2 桁の月日（2026/12/28）で、BIZ UDPゴシックでは標準も太字も字の大きさの 6.95 倍。
    本物の Excel（16.0）の PDF で測った入る最小の幅（0.25 刻み。2026-12-25）は 10pt で 10.75・9.5pt で 9.75・9pt で 9.25。
    等倍なら 10pt で 9.75 だが、横 1 頁に縮めて刷るほど字が幅を食う（縮尺 60% で 10・30% で 10.25・20% 以下で 10.75）。
    LibreOffice では狭くても入るので、そちらで確かめた値を使わない。測った値に 0.25 の余裕を足し、0.25 刻みに切り上げる。"""
    return math.ceil((size_pt * 1.075 + 0.25) * 4) / 4


def merged_layout(layout: dict | None, sheet: str | None = None) -> dict:
    """文書の layout に、シートごとの上書き（layout.sheets.{シート名}）を重ねる。"""
    base = dict(layout or {})
    per = base.pop("sheets", None) or {}
    if sheet and isinstance(per, dict) and isinstance(per.get(sheet), dict):
        base.update(per[sheet])
    return base


# ---------------------------------------------------------------- Excel
def col_widths(ws) -> dict[int, float]:
    """列の番号 → 幅。まとめて定義された列（min..max）と既定の幅を解く。"""
    default = ws.sheet_format.defaultColWidth or 8.43
    out: dict[int, float] = {}
    from openpyxl.utils import column_index_from_string
    for key, dim in ws.column_dimensions.items():
        lo, hi = dim.min or 0, dim.max or 0
        if not lo:   # 作ったばかりの列は min・max が保存するまで空なので、キー（列の記号）から取る
            try:
                lo = hi = column_index_from_string(str(dim.index or key))
            except ValueError:
                continue
        w = 0.0 if dim.hidden else (dim.width if dim.width else default)
        for c in range(lo, min(hi, 16384) + 1):
            out[c] = w
    out.setdefault(0, default)
    return out


def width_of(widths: dict[int, float], col: int) -> float:
    return widths.get(col, widths[0])


def font_size(cell) -> float:
    try:
        return float(cell.font.sz or 11)
    except (TypeError, ValueError, AttributeError):
        return 11.0


def merges(ws) -> tuple[dict, set]:
    """(左上のセル → 結合の範囲, 左上以外のセル)。"""
    anchors, inner = {}, set()
    for m in ws.merged_cells.ranges:
        anchors[(m.min_row, m.min_col)] = m
        for r in range(m.min_row, m.max_row + 1):
            for c in range(m.min_col, m.max_col + 1):
                if (r, c) != (m.min_row, m.min_col):
                    inner.add((r, c))
    return anchors, inner


def avail_width(widths, anchors, r: int, c: int) -> float:
    m = anchors.get((r, c))
    if m is None:
        return width_of(widths, c)
    return sum(width_of(widths, x) for x in range(m.min_col, m.max_col + 1))


def fit_columns(ws, cols: list[int], header_rows: tuple[int, int], first: int, last: int, lay: dict) -> None:
    """自分で作った列の幅を、中身の長さから決める（上限 max_col_width、指定 col_widths が勝つ）。"""
    from openpyxl.utils import get_column_letter
    cap = float(lay.get("max_col_width", 60))
    for c in cols:
        longest = 6
        for r in range(header_rows[0], last + 1):
            v = ws.cell(row=r, column=c).value
            if v is not None:
                longest = max(longest, max(dwidth(x) for x in str(v).split("\n")) + 2)
        ws.column_dimensions[get_column_letter(c)].width = min(cap, longest)
    apply_col_widths(ws, lay, header_rows)


def apply_col_widths(ws, lay: dict, header_rows: tuple[int, int]) -> list[str]:
    """layout.col_widths（列の見出しの文字列か列の記号 → 幅）を当てる。見つからない列は警告で返す。"""
    from openpyxl.utils import column_index_from_string, get_column_letter
    warns = []
    for ref, w in (lay.get("col_widths") or {}).items():
        ref = str(ref)
        col = None
        if re.fullmatch(r"[A-Z]{1,3}", ref):
            col = column_index_from_string(ref)
        else:
            want = re.sub(r"\s+", "", ref)
            for r in range(header_rows[0], header_rows[1] + 1):
                for c in range(1, ws.max_column + 1):
                    if re.sub(r"\s+", "", str(ws.cell(row=r, column=c).value or "")) == want:
                        col = c
                        break
                if col:
                    break
        if col is None:
            warns.append(f"layout.col_widths: 列「{ref}」がシート「{ws.title}」に無い")
            continue
        ws.column_dimensions[get_column_letter(col)].width = float(w)
    return warns


def pad_cells(ws, first: int, last: int, cols: list[int], widths, anchors, inner) -> None:
    """自前の表の左寄せの文字に字下げを 1 つ付け、線と字の間を空ける。Excel の字下げは寄せた側にだけ付くので、
    右の側は折り返しの余りで空く。数・日付（右寄せ）と中央寄せと狭い列は変えない。列の中でそろえる。"""
    from openpyxl.styles import Alignment
    for r in range(first, last + 1):
        for c in cols:
            if (r, c) in inner or not ST.excel_pad(avail_width(widths, anchors, r, c)):
                continue
            cell = ws.cell(row=r, column=c)
            al = cell.alignment
            if al.horizontal in (None, "general", "left") and not al.indent and isinstance(cell.value, str) and ST.in_own_table(cell):
                cell.alignment = Alignment(horizontal="left", vertical=al.vertical, wrap_text=al.wrap_text, indent=ST.excel_pad())


WIDEN_MAX = 120   # 行の高さの上限を超える文のために広げる列の幅の上限


def widen_tall(ws, first: int, last: int, cols: list[int], widths, anchors, inner) -> None:
    """文が Excel の行の高さの上限（409pt）を超えるセルの列を、上限に入る幅まで広げる（超えた分は画面でも紙でも切れて読めない）。"""
    from openpyxl.utils import get_column_letter
    for c in cols:
        for r in range(first, last + 1):
            cell = ws.cell(row=r, column=c)
            if (r, c) in inner or (r, c) in anchors or not isinstance(cell.value, str) or cell.font.name != ST.font():
                continue
            w = width_of(widths, c)
            if cell_need_pt(ws, cell, w) < MAX_ROW_PT or cell_need_pt(ws, cell, WIDEN_MAX) >= MAX_ROW_PT:
                continue   # 足りているか、改行の数だけで超えていて広げても入らない（後のほうは見た目の検査 E2 が言う）
            while cell_need_pt(ws, cell, w) >= MAX_ROW_PT:
                w = min(WIDEN_MAX, w + 2)
            widths[c] = ws.column_dimensions[get_column_letter(c)].width = w


def fit_rows(ws, first: int, last: int, cols: list[int] | None = None, lay: dict | None = None,
             grow_only: bool = False) -> None:
    """入れた行を折り返し、行の高さを中身から決める（様式の見本の行の高さを写すと文字が切れるため）。"""
    from openpyxl.styles import Font
    lay = lay or {}
    wrap = lay.get("wrap", True)
    size = lay.get("font_size")
    widths = col_widths(ws)
    anchors, inner = merges(ws)
    cols = cols or list(range(1, ws.max_column + 1))
    own = own_book(ws)
    pad_cells(ws, first, last, cols, widths, anchors, inner)
    if wrap and own:
        widen_tall(ws, first, last, cols, widths, anchors, inner)
    for r in range(first, last + 1):
        need = 1
        tall = 11.0
        high = 0.0
        for c in cols:
            if (r, c) in inner:
                continue
            cell = ws.cell(row=r, column=c)
            if size:
                f = cell.font
                cell.font = Font(name=f.name, sz=float(size), b=f.b, i=f.i, color=f.color)
            if cell.value is None:
                continue
            if wrap:
                al = cell.alignment
                cell.alignment = ST.excel_align(horizontal=al.horizontal, vertical=al.vertical or "top", wrap_text=True,
                                                indent=al.indent)
            sz = font_size(cell)
            tall = max(tall, sz)
            m = anchors.get((r, c))
            if m is not None and m.max_row > m.min_row:
                continue   # 縦に結合したセルは高さを決めない
            if own and cell.font.name == ST.font():
                high = max(high, cell_need_pt(ws, cell, avail_width(widths, anchors, r, c)))
                continue
            need = max(need, lines_needed(cell.value, avail_width(widths, anchors, r, c), sz / 11))
        if wrap:
            h = max(high, row_height_pt(need, tall))
            old = ws.row_dimensions[r].height
            ws.row_dimensions[r].height = max(h, old) if (grow_only and old) else h


def grow_wrapped_rows(ws) -> int:
    """折り返しのセルが行の高さに収まらない行だけを伸ばす（縮めない・折り返しの設定は変えない）。様式のシート用。伸ばした行の数。"""
    widths = col_widths(ws)
    anchors, inner = merges(ws)
    need_h: dict[int, float] = {}
    vertical: list[tuple[int, float]] = []
    for row in ws.iter_rows():
        for cell in row:
            if cell.value is None or not isinstance(cell.value, str) or (cell.row, cell.column) in inner:
                continue
            if cell.data_type == "f":   # 数式: 見えるのは計算の結果で、式の文字ではない
                continue
            if not cell.alignment.wrap_text or widths.get(cell.column) == 0:   # 隠した列のセルは見えないので測らない
                continue
            m = anchors.get((cell.row, cell.column))
            h = cell_need_pt(ws, cell, avail_width(widths, anchors, cell.row, cell.column))
            if m is not None and m.max_row > m.min_row:   # 縦に結合: 足りない分を最後の行に足す
                rows = range(m.min_row, m.max_row + 1)
                hs = [ws.row_dimensions[x].height for x in rows]
                if all(x is not None for x in hs) and sum(hs) < h:
                    last = m.max_row
                    vertical.append((last, hs[-1] + (h - sum(hs))))
                continue
            need_h[cell.row] = max(need_h.get(cell.row, 0), h)
    for r, h in vertical:
        need_h[r] = max(need_h.get(r, 0), h)
    n = 0
    for r, h in need_h.items():
        old = ws.row_dimensions[r].height
        if old is not None and h > old:
            ws.row_dimensions[r].height = h
            n += 1
    return n


def _is_wbs(ws) -> bool:
    import wbs_sheet as W
    return ws.cell(row=W.HEAD, column=W.C["L1"]).value == "L1" and bool(ws.cell(row=W.HEAD, column=W.C["status"]).value)


def _is_runbook(ws) -> bool:
    import runbook_sheet as R
    return [ws.cell(row=R.HEAD, column=j).value for j in range(1, R.SHOWN + 1)] == [x[1] for x in R.LEFT[:R.SHOWN]]


def _wbs_chart(r: int, c: int) -> bool:
    import wbs_sheet as W
    return r < W.HEAD or c >= W.G0


def _runbook_chart(r: int, c: int) -> bool:
    import runbook_sheet as R
    return r < R.HEAD or c >= R.G0


# 表の種類ごとの線（doc_style.excel_lines）を見ない所。ここだけに持つ。
#   sheet: そのシートか（シート, ブックの名前）/ cell: シートの中で見ないセルか（None はシートの全部）/ why: 理由
OPEN_ROW_PT = 15   # 人が書き込む空の行の、表の右の外の空のセルの字の大きさ。本物の Excel（16.0）で 1 行の高さが 17.4pt になる（2026-12-26 に測った）


def open_rows(ws, first: int, last: int, last_col: int) -> None:
    """人が書き込む行の高さを、1 行でも字が切れず、長い文を書けば伸びるようにする。

    高さを決めない行は、本物の Excel では既定の 12pt になって字の上下が切れる。決めると長い文を書いても伸びない。
    シートの既定の高さ（sheetFormatPr）は効かなかった。そこで表のすぐ右の空のセルの字だけを大きくし、Excel の自動の高さの下限にする。
    値・線・塗りの無いセルなので刷られない。"""
    from openpyxl.styles import Font
    for r in range(first, last + 1):
        ws.cell(row=r, column=last_col + 1).font = Font(name=ST.font(), sz=OPEN_ROW_PT)


def fit_plain_rows(ws) -> None:
    """値があるのに高さの指定が無い行を、1 行分の高さにする（折り返さない表・数式の行。文の長い行は fit_rows）。"""
    for row in ws.iter_rows():
        r = row[0].row
        if ws.row_dimensions[r].height is None and any(c.value is not None for c in row):
            ws.row_dimensions[r].height = row_height_pt(1, 11)


def loose_rows(ws, book: str = "") -> list[int]:
    """表の行のうち、高さの指定も open_rows の仕掛けも無い行。自前の体裁のシートだけを見る。"""
    from openpyxl.utils import range_boundaries
    if not own_book(ws):
        return []
    rows = {r for b in table_blocks(ws, book) for _, r1, _, r2 in [range_boundaries(b["range"])] for r in range(r1, r2 + 1)
            if ws.row_dimensions[r].height is None}
    return [r for r in sorted(rows) if not any(c.value is None and font_size(c) >= OPEN_ROW_PT for c in ws[r])]


LINES_OUTSIDE = [
    {"name": "WBS の線表と色の凡例", "sheet": lambda ws, book: _is_wbs(ws), "cell": _wbs_chart,
     "why": "日ごとの升に線を引くと予定と実績の帯が読めない。左の表（L1〜遅延）は一覧として見る"},
    {"name": "移行手順書のタイムチャートの線表と凡例", "sheet": lambda ws, book: _is_runbook(ws), "cell": _runbook_chart,
     "why": "時刻の縦の線と目印を読む図なので、升に四方の線を引かない。左の手順の列は一覧として見る"},
    {"name": "全体業務フロー", "sheet": lambda ws, book: ws.title == "全体業務フロー", "cell": None,
     "why": "業務フローを表の形で描いた図。担当の列の空きが多く、升に線を引くと流れが読めない（種類 flow の薄い横線だけ）"},
    {"name": "公的な様式のシート", "cell": None, "sheet": lambda ws, book: bool(re.search(r"-(DS|IPA)_", book)) and ws.title in (
        "WBS", "課題管理簿①", "リスク評価を行う際の書式例", "非機能要求グレード活用シート"),
     "why": "デジタル庁と IPA が配る様式は、線も含めて原本の体裁のまま使う。足したシートは対象に入る"},
]
_SIDES = {"top": ("bottom", -1, 0, "上"), "bottom": ("top", 1, 0, "下"), "left": ("right", 0, -1, "左"), "right": ("left", 0, 1, "右")}


def table_blocks(ws, book: str = "") -> list[dict]:
    """シートの中の表のかたまりごとに {range, cols, kind, heads, gaps}。kind は doc_style.table_kind の種類、
    gaps は種類ごとの線になっていない所 [(セル, 何が違うか)]。書いた側の指定は読まず、出来たブックだけから見分ける。
    自前の体裁（見出しの網か題）の無いシートは様式とみなして見ない。見ない所は LINES_OUTSIDE。"""
    outside = [x["cell"] for x in LINES_OUTSIDE if x["sheet"](ws, book)]
    if None in outside:
        return []
    cells = {(c.row, c.column): c for row in ws.iter_rows() for c in row if not any(f(c.row, c.column) for f in outside)}
    if not own_book(ws) and not any(ST.has_head_fill(c) or ST.is_excel_title(c) for c in cells.values()):
        return []
    box = {(r, c): m for m in ws.merged_cells.ranges for r in range(m.min_row, m.max_row + 1) for c in range(m.min_col, m.max_col + 1)}

    def line(at, edge):
        """セルの辺の線。隣のセルの側にあってもよい。"""
        opp, dr, dc, _ = _SIDES[edge]
        for x, e in ((at, edge), ((at[0] + dr, at[1] + dc), opp)):
            s = getattr(cells[x].border, e) if x in cells else None
            if s is not None and s.style:
                return s
        return None

    def lined(at) -> bool:
        b = cells[at].border
        return ST.has_head_fill(cells[at]) or any((s := getattr(b, e)) is not None and s.style for e in _SIDES)
    member = {at for at in cells if lined(at)}
    member |= {(r, c) for at in member if (m := box.get(at)) for r in range(m.min_row, m.max_row + 1) for c in range(m.min_col, m.max_col + 1)} & set(cells)
    blocks, seen = [], set()
    for start in sorted(member):
        if start in seen:
            continue
        todo, body = [start], set()
        while todo:
            r, c = at = todo.pop()
            if at in body:
                continue
            body.add(at)
            todo += [x for x in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)) if x in member and x not in body]
        seen |= body
        blocks.append(_judge(ws, cells, box, body, line))
    # 線の無い値: 項目名の右・見出しの下・2 行 2 列以上並ぶ値
    plain = {at for at, c in cells.items() if c.value not in (None, "") and at not in member}
    for r, c in sorted(plain):
        beside = (r, c - 1) in member or ((r - 1, c) in member and ST.has_head_fill(cells[(r - 1, c)]))
        alone = {(r, c + 1), (r + 1, c), (r + 1, c + 1)} <= plain and not plain & {(r - 1, c), (r, c - 1)}
        if beside or alone:
            blocks.append({"range": cells[(r, c)].coordinate, "cols": 0, "kind": "none", "heads": [str(cells[(r, c)].value)[:20]],
                           "gaps": [(cells[(r, c)].coordinate, "表の値なのに線が無い" if beside else "線の無い表")]})
    return blocks


def _judge(ws, cells: dict, box: dict, body: set, line) -> dict:
    from openpyxl.utils import get_column_letter
    rows: dict[int, list] = {}
    for r, c in sorted(body):
        m = box.get((r, c))
        if m is None or c == m.min_col:
            rows.setdefault(r, []).append((r, c))
    cols = max(len(x) for x in rows.values())
    first = [cells[(box[at].min_row, box[at].min_col) if at in box else at].value for at in rows[min(rows)]]
    left = min(c for _, c in body)
    kind = ST.items_kind(ws) or ST.table_kind(cols, first)
    want = {p: ST.line_color(kind, p) for p in ("frame", "row", "col")}
    label = ST.label_line(kind)   # 項目の列と内容の間の線（別の決めを持つ種類だけ）
    sub = ST.subhead_line(kind)   # 表の中の見出しの行（番号・内容など）の上と左の線（別の決めを持つ種類だけ）

    def subhead(x) -> bool:
        m = box.get(x)   # 結合した範囲の体裁は、左上のセルで見る
        return x in body and ST.has_head_fill(cells[(m.min_row, m.min_col) if m else x]) and (m.max_col if m else x[1]) > left
    gaps = []
    for at in sorted(body):
        m, wrong = box.get(at), []
        for e, (_, dr, dc, name) in _SIDES.items():
            to = (at[0] + dr, at[1] + dc)
            if m is not None and m.min_row <= to[0] <= m.max_row and m.min_col <= to[1] <= m.max_col:
                continue   # 結合した範囲の中
            part = ("row" if dr else "col") if to in body else "frame"
            if part == "col" and label and min(at[1], to[1]) == left:
                part, want["label"] = "label", label[0]
            s = line(at, e)
            # 繰り返した項目の章と名前の間は線を引かない。上が別の行（頁の頭の見出し）なら、そこは項目の始まりと同じに線を引く
            if part == "row" and at[1] == to[1] and ST.is_repeat(cells[max(at, to)]) and cells[min(at, to)].value == cells[max(at, to)].value:
                if s is not None and s.style != "dashed":
                    wrong.append(f"{name}に余分な線")
                continue
            if sub and part != "frame" and subhead(at if e in ("top", "left") else to):
                part, want["subhead"] = "subhead", sub
            if want[part] is None:
                if s is not None and s.style != "dashed":   # 破線は未決の印（doc_style.excel_undecided）
                    wrong.append(f"{name}に余分な線")
            elif s is None:
                wrong.append(f"{name}の線が無い")
            elif part == "subhead" and dr and subhead(at) and subhead(to) and ST._rgb(s.color) == want["row"]:
                continue   # 見出しの行が 2 つ続く間（機能の見出しのすぐ下に中の表の見出し）は、どちらの色でもよい
            elif s.style == "thin" and ST._rgb(s.color) != want[part]:
                wrong.append(f"{name}の線の色が違う")
        if wrong:
            gaps.append((cells[at].coordinate, "・".join(wrong)))
    cs = [c for _, c in body]
    return {"range": f"{get_column_letter(min(cs))}{min(rows)}:{get_column_letter(max(cs))}{max(rows)}", "cols": cols, "kind": kind,
            "heads": [str(v or "").replace("\n", "")[:20] for v in first], "gaps": gaps}


def line_gaps(ws, book: str = "") -> list[tuple[str, str]]:
    """表の種類ごとの線になっていない所 [(セル, 何が違うか)]。"""
    return [g for b in table_blocks(ws, book) for g in b["gaps"]]


def _header_cells(row, cells: list, anchors: dict) -> list:
    """見出しの行なら見出しのセル、そうでなければ空。見出しが 2 つ以上隣り合う行（右に線表の日付などが並んでもよい）か、
    1 列だけの表の見出し。1 つだけで、右に罫のある欄が続くセルは項目名（本体の行）である。"""
    heads = [c for c in cells if ST.is_excel_header(c)]
    cols = {c.column for c in heads}
    right = {c.column: m.max_col if (m := anchors.get((c.row, c.column))) else c.column for c in heads}   # 横に結合した見出しの右の端
    if any(x + 1 in cols for x in right.values()):
        return heads
    if len(heads) == len(cells) == 1 and not any(c.column > max(cols) and c.border.bottom and c.border.bottom.style for c in row):
        return heads
    return []


def fit_heads(ws) -> int:
    """表の見出しの行と題の行（doc_style の excel_header・excel_title を当てた行）の高さを、字の大きさと折り返しの行数から決める。

    高さを指定しない行は、開いた側が標準の高さで描き、字が罫線に触れて見える（オーナーが最初に目にする所。backlog 398）。
    題は行の中央に置く（下に付けると、すぐ下の表の太い罫に触れる）。伸ばすだけで縮めない。隠した列は数えない。様式の体裁の行と、項目名の列だけが見出しの体裁の行（本体）は変えない。変えた行の数を返す。"""
    from openpyxl.styles import Alignment
    widths = col_widths(ws)
    anchors, _ = merges(ws)
    n = 0
    for row in list(ws.iter_rows()):
        cells = [c for c in row if c.value not in (None, "") and width_of(widths, c.column) > 0]
        if not cells:
            continue
        titles = [c for c in cells if ST.is_excel_title(c)]
        for c in titles:
            al = c.alignment
            c.alignment = Alignment(horizontal=al.horizontal, vertical="center", wrap_text=al.wrap_text, indent=al.indent)
        heads = titles or _header_cells(row, cells, anchors)
        need = 0.0
        if not titles:   # 見出しの字も、下の値の字下げにそろえる
            pad_cells(ws, row[0].row, row[0].row, [c.column for c in heads if ws.cell(row=c.row + 1, column=c.column).alignment.indent],
                      widths, anchors, set())
        for c in heads:
            m = anchors.get((c.row, c.column))
            lines = 1
            if m is None or m.max_row == m.min_row:   # 縦に結合したセルの文字は、行をまたいで入る
                avail = avail_width(widths, anchors, c.row, c.column)
                lines = lines_needed(c.value, avail, font_size(c) / 11) if c.alignment.wrap_text else str(c.value).count("\n") + 1
            need = max(need, min(MAX_ROW_PT, round(lines * font_size(c) * LINE + HEAD_PAD_PT, 1)))
        if need > (ws.row_dimensions[row[0].row].height or 0):
            ws.row_dimensions[row[0].row].height = need
            n += 1
    return n


def settle_rows(ws) -> None:
    """冊の仕上げ（render_forms.finish_book）で決まる行の高さ。頁の切れ目を行の高さから決める所は、数える前にこれを呼ぶ（後で伸びると切れ目がずれる）。"""
    grow_wrapped_rows(ws)   # 様式の行の高さが足りず、折り返した文字が切れるのを防ぐ
    fit_heads(ws)   # 自前の体裁の見出しの行と題の行は、字が罫線に触れない高さにする


PIC_ROW_PT = 15.0   # 図がかかる行に指定する高さ（96 dpi の 20 px）
# 本物の Excel の印刷・PDF では、図が行より約 8% 大きく刷られた（実測 2026-12-24・Excel 16.0: 図の縮尺 0.930 と 0.660 に対し行は 0.861 と 0.616）。
# 画面で足りる高さだけだと PDF で次の行が図の下に隠れるので、1 割の余りを足して行を取る
PIC_ROW_SLACK = 1.1


def hold_rows(ws, first: int, height_px: float) -> int:
    """first 行目の上の端から置く図（高さ height_px）がかかる行の高さを指定し、図の下の 1 行を空けた次の行の番号を返す。

    高さを指定しない行は、表示する側が標準の字体から高さを決める。見込み（20 px）より低くなると、大きさが固定の図が次の表にかぶる
    （オーナー指摘 2026-12-24）。画像とグラフを置く所は、必ずここを通す（tools/xlsx_figures.py がかぶりを数える）。"""
    r, total = first, 0.0
    while total < height_px * 0.75 * PIC_ROW_SLACK:
        if ws.row_dimensions[r].height is None:
            ws.row_dimensions[r].height = PIC_ROW_PT
        total += ws.row_dimensions[r].height
        r += 1
    return r + 1


def used_width_pt(ws, last_col: int | None = None) -> float:
    widths = col_widths(ws)
    last_col = last_col or ws.max_column
    return sum(width_of(widths, c) for c in range(1, last_col + 1)) * UNIT_PT


def printable_width_pt(ws, landscape: bool, a3: bool | None = None) -> float:
    if a3 is None:
        a3 = str(ws.page_setup.paperSize) == str(ws.PAPERSIZE_A3)
    page = (1191 if landscape else 842) if a3 else (842 if landscape else 595)
    m = ws.page_margins
    return page - ((m.left or 0.7) + (m.right or 0.7)) * 72


# ---------------------------------------------------------------- 頁の切れ目（1〜2 行だけ次の頁に送られる崩れを止める）
DEFAULT_ROW_PT = 15.0   # 高さを指定しない行の見込み（pt）
ORPHAN_ROWS = 2         # 表の最後のこの行数以下だけが次の頁に送られると、ほぼ白紙の頁になる（パワポで直すよう言われた崩れと同じ形）
ROOM_SLACK = 0.97       # 頁に入る高さの見込みに残す余り（高さを指定しない行は、表示する側が少し高く決めることがある）


def rows_pt(ws, first: int, last: int) -> float:
    return sum(ws.row_dimensions[r].height or DEFAULT_ROW_PT for r in range(first, last + 1))


def page_room_pt(ws, scale: float | None = None) -> float:
    """1 頁に入る行の高さの合計（シートの上の pt）。print_setup の後に呼ぶ。
    scale は横 1 頁に収めるときの縮み。本物の Excel で測った値を渡す（列の幅からの見込みは、字体によって 1〜4 割ずれる）。"""
    landscape = ws.page_setup.orientation == "landscape"
    a3 = str(ws.page_setup.paperSize) == str(ws.PAPERSIZE_A3)
    long_side, short_side = (1191, 842) if a3 else (842, 595)
    m = ws.page_margins
    page = (short_side if landscape else long_side) - ((m.top if m.top is not None else 1.0) + (m.bottom if m.bottom is not None else 1.0)) * 72
    if scale is None:
        scale = min(1.0, printable_width_pt(ws, landscape, a3) / max(used_width_pt(ws), 1.0))
    return page / scale * ROOM_SLACK


def page_starts(ws, last: int, room: float) -> list[int]:
    """1 行目から last 行目までを刷ったときの、各頁の最初の行（手で入れた改頁と、高さで決まる改頁）。"""
    manual = {int(b.id) for b in ws.row_breaks.brk}
    starts, used = [1], 0.0
    for r in range(1, last + 1):
        h = ws.row_dimensions[r].height or DEFAULT_ROW_PT
        if r > 1 and (r - 1) in manual:
            starts.append(r)
            used = 0.0
        elif used > 0 and used + h > room:
            starts.append(r)
            used = 0.0
        used += h
    return starts


def sort_breaks(ws) -> None:
    """行と列の改頁を番号の小さい順に並べ、重なりを除く。本物の Excel は、小さい番号へ戻る改頁を読み飛ばし、頁の境がずれる
    （2027-01-02 に実測。51・79・23 の順で保存すると 23 が効かず、表の見出しだけが前の頁に残った）。"""
    for pages in (ws.row_breaks, ws.col_breaks):
        pages.brk = [b for _, b in sorted({int(b.id): b for b in pages.brk}.items())]


def keep_block(ws, first: int, last: int, room: float) -> str:
    """first〜last 行の塊（見出しと表。目次など）を頁で割らない。1 頁に入る塊は、またぐなら塊ごと次の頁から始める。
    1 頁に入らない長い塊は、最後の頁に ORPHAN_ROWS 行以下しか残らないとき、その前で頁を改めて残る行を増やす。
    何をしたか（"" / "moved" / "tail"）を返す。"""
    from openpyxl.worksheet.pagebreak import Break
    inside = [s for s in page_starts(ws, last, room) if first < s <= last]
    if not inside:
        return ""
    if rows_pt(ws, first, last) <= room:
        ws.row_breaks.append(Break(id=first - 1))
        return "moved"
    if last - inside[-1] + 1 <= ORPHAN_ROWS:
        ws.row_breaks.append(Break(id=last - ORPHAN_ROWS - 1))
        return "tail"
    return ""


def keep_table_tail(ws, head_row: int, last: int, room: float) -> None:
    """見出しの行（head_row）を各頁に繰り返す一覧の表: 頁の切れ目を全部手で入れ、最後の頁に ORPHAN_ROWS 行以下だけを残さない。
    本物の Excel は見込みより少し多く入るので、自動の切れ目に任せると、見込みで 2 行の最後の頁が 1 行になる。room は page_room_pt。"""
    from openpyxl.worksheet.pagebreak import Break
    rest = room - rows_pt(ws, head_row, head_row)   # 2 頁目からは、繰り返す見出しの分だけ狭い
    starts, used = [1], 0.0
    for r in range(1, last + 1):
        h = ws.row_dimensions[r].height or DEFAULT_ROW_PT
        if used > 0 and used + h > (rest if len(starts) > 1 else room):
            starts.append(r)
            used = 0.0
        used += h
    if len(starts) == 1:
        return
    if last - starts[-1] < ORPHAN_ROWS:
        starts[-1] = max(last - ORPHAN_ROWS, starts[-2] + 1)
        while starts[-1] < last and rows_pt(ws, starts[-1], last) > rest:   # 背の高い行は 3 行が 1 頁に入らないことがある
            starts[-1] += 1
    for s in starts[1:]:
        ws.row_breaks.append(Break(id=s - 1))


def print_setup(ws, header_rows: tuple[int, int] | None, lay: dict | None = None, freeze: str | None = None) -> None:
    """印刷: 横 1 ページに収める・幅が広ければ横向き・見出しの行を各ページに出す。画面: 見出しの行を固定する。"""
    lay = lay or {}
    orient = lay.get("orientation")
    if orient not in ("portrait", "landscape"):
        orient = "landscape" if used_width_pt(ws) > printable_width_pt(ws, False, a3=False) else "portrait"
    ws.page_setup.orientation = orient
    paper = lay.get("paper")
    if paper not in ("A4", "A3"):   # 横向きの A4 の 1.6 倍より広い表は、縮めると読めないので A3 にする
        paper = "A3" if used_width_pt(ws) > printable_width_pt(ws, True, a3=False) * 1.6 else "A4"
    ws.page_setup.paperSize = ws.PAPERSIZE_A3 if paper == "A3" else ws.PAPERSIZE_A4
    if lay.get("fit_width", True):
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
    if header_rows:
        ws.print_title_rows = f"{header_rows[0]}:{header_rows[1]}"
    if freeze and not ws.freeze_panes:
        ws.freeze_panes = freeze


# ---------------------------------------------------------------- 選択肢（プルダウン）
def load_lists(root) -> tuple[dict, list[str]]:
    """docs/lists.yaml の lists（名前 → {label, values}）。無ければ空（Excel にプルダウンを付けない）。"""
    import pathlib

    import source_yaml as yaml
    p = pathlib.Path(root) / "docs/lists.yaml"
    if not p.exists():
        return {}, ["docs/lists.yaml が無い（Excel にプルダウンを付けない）"]
    try:
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        return {}, [f"docs/lists.yaml が読めない: {e}"]
    out = {}
    for name, v in (d.get("lists") or {}).items():
        vals = v.get("values") if isinstance(v, dict) else v
        if isinstance(vals, list) and vals:
            out[str(name)] = {"label": (v.get("label") if isinstance(v, dict) else None) or str(name),
                              "values": [str(x) for x in vals]}
    return out, []


def add_dropdown(wb, ws, col: int, first: int, last: int, name: str, lists: dict) -> str | None:
    """ws の col 列 first..last 行に、リスト name のプルダウンを付ける。値はブックの「リスト」シート（非表示）に置く。"""
    from openpyxl.utils import get_column_letter, quote_sheetname
    from openpyxl.workbook.defined_name import DefinedName
    from openpyxl.worksheet.datavalidation import DataValidation
    if name not in lists:
        return f"リスト「{name}」が docs/lists.yaml に無い（プルダウンを付けなかった）"
    if LIST_SHEET in wb.sheetnames:
        ls = wb[LIST_SHEET]
    else:
        ls = wb.create_sheet(LIST_SHEET)
        ls.sheet_state = "hidden"
    dn = f"L_{name}"
    if dn not in wb.defined_names:
        c = (ls.max_column + 1) if ls.max_row > 1 or ls.cell(row=1, column=1).value else 1
        ls.cell(row=1, column=c, value=lists[name]["label"])
        for i, v in enumerate(lists[name]["values"], 2):
            ls.cell(row=i, column=c, value=v)
        L = get_column_letter(c)
        ref = f"{quote_sheetname(LIST_SHEET)}!${L}$2:${L}${len(lists[name]['values']) + 1}"
        wb.defined_names[dn] = DefinedName(dn, attr_text=ref)
    dv = DataValidation(type="list", formula1=dn, allow_blank=True, showErrorMessage=True, errorStyle="stop",
                        errorTitle="選べない値",
                        error=f"「{lists[name]['label']}」の一覧にある値を選んでください。",
                        showInputMessage=False)
    L = get_column_letter(col)
    dv.add(f"{L}{first}:{L}{max(last, first)}")
    ws.add_data_validation(dv)
    return None


# ---------------------------------------------------------------- Word
def text_width_twips(section) -> int:
    return int(section.page_width - section.left_margin - section.right_margin) // 635


def set_landscape(doc) -> None:
    from docx.enum.section import WD_ORIENT
    for s in doc.sections:
        if s.orientation != WD_ORIENT.LANDSCAPE:
            s.orientation = WD_ORIENT.LANDSCAPE
            s.page_width, s.page_height = s.page_height, s.page_width


def ensure_borders(table) -> None:
    """様式に「表 (格子)」のスタイルが無いと罫線の無い表になるので、罫線を直接付ける。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    tblPr = table._tbl.tblPr
    if tblPr.find(qn("w:tblBorders")) is not None:
        return
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), "4")
        e.set(qn("w:space"), "0")
        e.set(qn("w:color"), "808080")
        b.append(e)
    tblPr.append(b)


def style_table(doc, table, header: bool = True) -> None:
    names = {s.name for s in doc.styles}
    if "Table Grid" in names:
        table.style = "Table Grid"
    ensure_borders(table)
    if header and table.rows:
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        trPr = table.rows[0]._tr.get_or_add_trPr()
        if trPr.find(qn("w:tblHeader")) is None:
            trPr.append(OxmlElement("w:tblHeader"))   # 見出しの行をページごとに繰り返す


def distribute(texts_per_col: list[list[str]], total: int, ratios: list[float] | None = None,
               min_frac: float = 0.08) -> list[int]:
    """列ごとの文字の長さから、合計 total（twips）を列に配る。ratios があればそれを使う。"""
    n = len(texts_per_col)
    if n == 0:
        return []
    if ratios and len(ratios) == n and all(r > 0 for r in ratios):
        weights = list(ratios)
    else:
        weights = []
        for texts in texts_per_col:
            lens = sorted(max([dwidth(x) for x in str(t).split("\n")] or [0]) for t in texts) or [0]
            p90 = lens[min(len(lens) - 1, int(len(lens) * 0.9))]
            weights.append(min(max(p90, 4), 80))
    s = sum(weights)
    fr = [max(w / s, min_frac) for w in weights]
    s = sum(fr)
    widths = [int(total * f / s) for f in fr]
    widths[-1] += total - sum(widths)
    return widths


def set_widths(table, widths: list[int], font_pt: float | None = None) -> None:
    """表の列幅を固定し（自動調整で紙からはみ出さないように）、文字の大きさをそろえる。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, Twips
    tbl = table._tbl
    tblPr = tbl.tblPr
    w = tblPr.find(qn("w:tblW"))
    if w is None:
        w = OxmlElement("w:tblW")
        tblPr.append(w)
    w.set(qn("w:w"), str(sum(widths)))
    w.set(qn("w:type"), "dxa")
    lay = tblPr.find(qn("w:tblLayout"))
    if lay is None:
        lay = OxmlElement("w:tblLayout")
        tblPr.append(lay)
    lay.set(qn("w:type"), "fixed")
    grid = tbl.tblGrid
    for gc, wd in zip(grid.findall(qn("w:gridCol")), widths):
        gc.set(qn("w:w"), str(wd))
    for row in table.rows:
        for cell, wd in zip(row.cells, widths):
            cell.width = Twips(wd)
            if font_pt:
                for p in cell.paragraphs:
                    for r in p.runs:
                        r.font.size = Pt(font_pt)


def fit_table(doc, table, section=None, layout: dict | None = None, labels: list[str] | None = None,
              total: int | None = None, header: bool = True) -> None:
    """表を本文の幅に収める: 列幅を中身の長さで配り、固定にする。layout.col_widths（列の見出し → 比）が勝つ。"""
    layout = layout or {}
    total = total or text_width_twips(section or doc.sections[-1])
    rows = table.rows
    ncols = len(table.columns)
    texts = [[rows[r].cells[c].text for r in range(len(rows))] for c in range(ncols)]
    ratios = None
    cw = layout.get("col_widths") or {}
    if labels and cw and any(lbl in cw for lbl in labels):
        ratios = [float(cw.get(lbl, 0)) or 1.0 for lbl in labels]
    if ncols == 2 and ratios is None:
        ratios = [1, 3]
    style_table(doc, table, header=header)
    set_widths(table, distribute(texts, total, ratios), float(layout.get("font_size", 9)))
