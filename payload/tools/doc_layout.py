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

LIST_SHEET = "リスト"
LINE = 1.3          # 行の高さ ÷ 文字の大きさ
PAD_PT = 4          # 行の上下の余白（pt）
HEAD_PAD_PT = 8     # 見出しの行と題の行の上下の余白（pt）。見出しは上下に太い罫があり、本体と同じ余白では字が罫線に触れて見える
UNIT_PT = 5.25      # Excel の列幅 1（標準の文字 1 つ分 = 7px）を pt にした値
MAX_ROW_PT = 409    # Excel の行の高さの上限


def dwidth(s: str) -> float:
    """表示の幅（Excel の列幅の単位。標準の文字「0」が 1）。全角（W・F・A）を 2、半角の英数字・記号を 0.9 と数える。"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WFA" else 0.9 for ch in str(s))


NO_LINE_START = set("、。，．,.）)」』】〕・ー々ぁぃぅぇぉっゃゅょァィゥェォッャュョ")
NO_LINE_END = set("（(「『【〔")
URL_TOKEN = re.compile(r"https?://[^\s）)、。]+")


def hard_wrap(text: str, width_chars: float) -> str:
    """改行を自分で入れて、1 行を width_chars（Excel の列幅の単位）以内にする。URL は割らない。

    LibreOffice は、セルの字体が無い環境（CI の Ubuntu）で、測った幅と描いた幅がずれて折り返しが紙の外へ出ることがある。
    描き手の折り返しに頼らず、行を先に切っておく。"""
    out = []
    for para in str(text).split("\n"):
        toks, i = [], 0
        for m in URL_TOKEN.finditer(para):
            toks += list(para[i:m.start()]) + [m.group(0)]
            i = m.end()
        toks += list(para[i:])
        line, w = "", 0.0
        for t in toks:
            tw = dwidth(t)
            # 句読点・閉じ括弧は行頭に置かない（余裕の内で前の行に付ける）。空白では切らない（次の字で切り、行末の空白は落とす）
            if line and w + tw > width_chars and t not in NO_LINE_START and t != " ":
                carry = ""
                while line and line[-1] in NO_LINE_END:   # 開き括弧は行末に置かない（次の行へ送る）
                    carry, line = line[-1] + carry, line[:-1]
                out.append(line.rstrip())
                line, w = carry, dwidth(carry)
            line += t
            w += tw
        out.append(line.rstrip())
    return "\n".join(out)


def lines_needed(text: str, width_chars: float, font_scale: float = 1.0) -> int:
    """幅 width_chars（Excel の列幅の単位）に折り返して入れたときの行数。"""
    width_chars = max(width_chars, 1.0)
    n = 0
    for line in str(text).split("\n"):
        n += max(1, math.ceil(dwidth(line) * font_scale / (width_chars * 0.95)))
    return n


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


def fit_rows(ws, first: int, last: int, cols: list[int] | None = None, lay: dict | None = None,
             grow_only: bool = False) -> None:
    """入れた行を折り返し、行の高さを中身から決める（様式の見本の行の高さを写すと文字が切れるため）。"""
    from openpyxl.styles import Alignment, Font
    lay = lay or {}
    wrap = lay.get("wrap", True)
    size = lay.get("font_size")
    widths = col_widths(ws)
    anchors, inner = merges(ws)
    cols = cols or list(range(1, ws.max_column + 1))
    for r in range(first, last + 1):
        need = 1
        tall = 11.0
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
                cell.alignment = Alignment(horizontal=al.horizontal, vertical=al.vertical or "top", wrap_text=True,
                                           indent=al.indent)
            sz = font_size(cell)
            tall = max(tall, sz)
            m = anchors.get((r, c))
            if m is not None and m.max_row > m.min_row:
                continue   # 縦に結合したセルは高さを決めない
            need = max(need, lines_needed(cell.value, avail_width(widths, anchors, r, c), sz / 11))
        if wrap:
            h = max(row_height_pt(need, tall), row_height_pt(1, tall))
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
            sz = font_size(cell)
            h = row_height_pt(lines_needed(cell.value, avail_width(widths, anchors, cell.row, cell.column), sz / 11), sz)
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
                        error=f"「{lists[name]['label']}」の一覧にある値を選んでください（一覧は docs/lists.yaml）。",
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
