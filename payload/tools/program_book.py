"""program_book — プログラム一覧の Excel の本。measure の結果だけから作る（ソースは読み直さない）。

シート: 読み方・サマリ・関連図・業務機能ごとの関連図・関連の表・設計とのずれ・関連の表（ファイル）・業務機能ごとの一覧・改版履歴。
列の幅は、行の高さの合計が小さくなる組を総当たりで選ぶ。行の高さは、字体で折り返しを数えて決める。同じ元からは、同じバイトの本ができる。
本には、元にした中身の指紋を入れる。説明や呼び合いだけが変わったときも、check が「古い」と知らせる。
"""
from __future__ import annotations

import collections
import functools
import itertools
import math
import pathlib
import re
import tempfile
import zipfile

import doc_layout
import doc_style
import id_shapes
import program_canvas
import program_graph
import program_list
import program_overview
import program_scan as S
import render_forms
from openpyxl import Workbook
from openpyxl.drawing.image import Image as Picture
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, TwoCellAnchor
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as letter
from openpyxl.utils.units import pixels_to_EMU as emu
from openpyxl.worksheet.pagebreak import Break

INK, INDIGO, LIGHT, GRAY, NG = (doc_style.color(x) for x in ("ink", "indigo", "indigo_light", "gray", "ng"))
ROW, PAD = 12.4, 3                                      # 1 行の字の高さと、行の余白（全部のシートで同じ）
FULL = 1290                                             # 横に結合した文の、字の入る幅（px）
CELL = 144                                              # 図のシートの 1 列の幅（px。列の幅 20）
TALLEST = 408                                           # 図を置く行の高さの上限（Excel の上限は 409）
NO_TEXT, UNKNOWN = "ソースに説明なし", "数えられない"
MARK = "program-list "                                  # 指紋の前に付ける字
SHORT_KIND = {"TypeScript": "TS", "JavaScript": "JS", "自動で作る物": "自動"}
HEAD = ("No.", "モジュール", "フォルダ", "ファイル", "種類", "実コード", "処理の概要", "使うテーブル", "呼ぶ相手", "使われる数", "対応する設計書")
NO_HEAD = "、。，．・）」』】〉》〕｝!?！？ー々ぁぃぅぇぉっゃゅょァィゥェォッャュョ:;,.)]}"


# ---------------------------------------------------------------- 字の幅と行の数
@functools.lru_cache(maxsize=None)
def px(text: str, bold: bool = False, pt: int = 10) -> float:
    """Excel での字の幅。1.024 は、本物の Excel の行の高さと 558 行で合わせた値（少なく見積もる行が 0 になる）。"""
    return program_canvas.face(round(pt * 96 / 72 * 8), bold).getlength(text) / 8 * 1.024


@functools.lru_cache(maxsize=None)
def rows_in(text: str, room: float, bold: bool = False, pt: int = 10) -> int:
    """幅 room で折り返したときの行の数（Excel と同じで、英数の語は途中で折らず、「-」の後ろでは折る）。"""
    n = 0
    for para in str(text).split("\n"):
        used, before = 0.0, 0.0
        n += 1
        for i, t in enumerate(re.findall(r"[!-,.-~]*-+|[!-,.-~]+|\s|[^!-~\s]", para)):
            w = px(t, bold, pt)
            if used + w <= room:
                used += w
            elif w > room:                              # 1 語が幅より長い: 字ごとに折る
                n, used = n + (used > 0), 0.0
                for ch in t:
                    c = px(ch, bold, pt)
                    if used + c > room:
                        n, used = n + 1, 0.0
                    used += c
            else:
                n += 1
                used = 0.0 if t.isspace() else w + (before if t in NO_HEAD and i else 0)
            before = w
    return n


def column_px(width: float) -> int:
    return int(width * 7 + 5)


def width_of(pixels: float) -> float:
    return round((pixels - 5) / 7, 2)


# ---------------------------------------------------------------- 表の部品
UNDER = Side(style="medium", color=INDIGO)                # 見出しの行の下の線
FILL = PatternFill("solid", fgColor=LIGHT)


def font(size: int = 10, color: str = INK, **more) -> Font:
    return Font(name=doc_style.font(), size=size, color=color, **more)


def text(v) -> object:
    """式に読まれる字（= から始まる説明など）と、Excel に書けない字を避ける。"""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", v) if isinstance(v, str) else v


class Sheet:
    """題（1 行目）・説明（2 行目から）・表はその次。全部のシートで同じ書き方にする。"""

    def __init__(self, wb: Workbook, title: str, widths: list[float], head: str, notes=(), at: int | None = None):
        self.ws = ws = wb.create_sheet(title, at)
        self.widths = [column_px(w) for w in widths]
        ws.sheet_view.showGridLines = False
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[letter(i)].width = w
        self.put(1, 1, head, font(14, INDIGO, bold=True), Alignment(vertical="center"))
        ws.row_dimensions[1].height = 21
        self.next = 2
        for t in notes:
            self.say(t)
        page = ws.page_setup
        page.orientation, page.paperSize, page.fitToWidth, page.fitToHeight = "landscape", 9, 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        m = ws.page_margins
        m.left = m.right = 0.4
        m.top = m.bottom = 0.75
        ws.oddFooter.center.text = "&A　&P / &N"

    def put(self, r: int, c: int, value, style: Font, align: Alignment | None = None):
        x = self.ws.cell(r, c)
        x.value = text(value)
        if x.data_type == "f":                          # 字が = で始まっても、式にしない
            x.data_type = "s"
        x.font = style
        if align:
            x.alignment = align
        return x

    def say(self, t: str, r: int | None = None, pad: float = 4) -> None:
        """横の全部に結合した文。"""
        r = r or self.next
        self.put(r, 1, t, font(), Alignment(wrap_text=True, vertical="top"))
        self.ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=len(self.widths))
        self.ws.row_dimensions[r].height = min(409, rows_in(t, min(sum(self.widths), FULL) - 8) * ROW + pad)
        self.next = max(self.next, r + 1)

    def link(self, r: int, c: int, t: str, to: str, last: int | None = None, middle: bool = False) -> None:
        x = self.put(r, c, t, font(color=INDIGO, underline="single"), Alignment(vertical="center" if middle else "top"))
        x.hyperlink = to
        if last:
            self.ws.merge_cells(start_row=r, start_column=c, end_row=r, end_column=last)

    def lines(self, top: int, end: int, last: int, kind: str = "list") -> None:
        """表の線。一覧は四方の線で、見出しの行の下だけを太くする。"""
        doc_style.excel_lines(self.ws, top, 1, end, last, kind)
        for c in range(1, last + 1) if kind == "list" else ():
            x = self.ws.cell(top, c)
            x.border = Border(left=x.border.left, right=x.border.right, top=x.border.top, bottom=UNDER)

    def table(self, heads, rows: list, *, num=(), center=(), bold=(), repeat=(), links=None, total=False, filtered=True, reds=(), extra=0, kind="list") -> int:
        """一覧の表（四方の線）。kind が text なら、項目と文章の 2 列の欄（外枠と、行の間の薄い横線）。repeat の列は、同じ値が続く 2 行目から字を背景と同じ色にする（絞り込みで値が残る）。見出しの行を返す。"""
        top, last = self.next, len(rows) - 1 if total else None
        for c, h in enumerate(heads):
            x = self.put(top, c + 1, h, font(color=INDIGO, bold=True),
                         Alignment(wrap_text=True, vertical="center", horizontal="center" if c in num or c in center else "left"))
            x.fill = FILL
        self.ws.row_dimensions[top].height = max(rows_in(h, w - 8, True) for h, w in zip(heads, self.widths)) * ROW + 6 + extra
        before = None
        for k, row in enumerate(rows):
            r, high = top + 1 + k, 1
            for c, v in enumerate(row):
                strong = c in bold or k == last or (k, c) in reds
                hidden = c in repeat and before and before[c] == v and k != last
                color = "FFFFFF" if hidden else NG if (k, c) in reds else GRAY if v in ("", None, NO_TEXT, UNKNOWN) else INK
                x = self.put(r, c + 1, "—" if v in ("", None) else v, font(color=color, bold=strong),
                             Alignment(wrap_text=not hidden, vertical="top", horizontal="right" if c in num else "center" if c in center else "left"))
                if k == last:
                    x.fill = FILL
                if c in num and isinstance(v, (int, float)):
                    x.number_format = "#,##0.00" if isinstance(v, float) else "#,##0"
                if links and (k, c) in links:
                    x.hyperlink = links[k, c]
                    x.font = font(color=INDIGO, bold=strong, underline="single")
                if isinstance(v, str) and not hidden:
                    high = max(high, rows_in(v, self.widths[c] - 8, strong))
            self.ws.row_dimensions[r].height = min(409, high * ROW + PAD)
            before = row
        end = top + len(rows)
        self.lines(top, end, len(heads), kind)
        self.ws.freeze_panes = self.ws.cell(top + 1, 1)
        self.ws.print_title_rows = f"{top}:{top}"
        if filtered and rows:
            self.ws.auto_filter.ref = f"A{top}:{letter(len(heads))}{end - (1 if total else 0)}"
        self.next = end + 1
        return top


def sheet_link(name: str, cell: str = "A1") -> str:
    return f"#'{name}'!{cell}"


# ---------------------------------------------------------------- 本
class Book:
    def __init__(self, m: dict, folder: pathlib.Path):
        self.m, self.folder, self.plan, self.design = m, folder, m["plan"], m["design"]
        self.rows, self.by = program_list.outward(m), {r["path"]: r for r in m["rows"]}
        self.area, self.module = {a["id"]: a for a in m["areas"]}, {x["key"]: x for x in m["modules"]}
        self.counted = [r for r in self.rows if r["counted"]]
        self.unknown = [r for r in self.counted if r["code"] is None]
        self.tests, self.tests_fn = S.tests_by_area(m), S.tests_by_function(m)
        self.figures = {a["id"]: program_graph.figures(m, a["id"], self.said) for a in m["areas"]}
        self.order = {x["key"]: i for i, x in enumerate(m["modules"])}
        self.wb = Workbook()
        self.wb.remove(self.wb.active)
        self.rest = f"。うち {len(self.unknown)} 本は数えられない" if self.unknown else ""

    def of(self, area: str) -> list[dict]:
        return [r for r in self.rows if r["area"] == area]

    def name(self, r: dict) -> str:
        return self.area[r["area"]]["name"]

    def module_name(self, r: dict) -> str:
        return self.module[r["module"]]["name"] if r["module"] in self.module else ""

    def code(self, rows: list[dict]) -> int:
        return sum(r["code"] or 0 for r in rows if r["counted"])

    # ------------------------------------------------ セルの文
    def each(self, r: dict) -> list[str]:
        return [f"{x} {self.design.name(x)}".strip() for x in sorted(set(r["ids"]))]

    def said(self, r: dict) -> str:
        """ソースの先頭の説明。「対応する設計書」の列と重なる所（末尾の番号だけの括弧・先頭の「番号 名前。」）は省く。"""
        t = id_shapes.without_tail(r["desc"] or NO_TEXT, S.NAMED)
        for x in self.each(r):
            if t.startswith(x + "。") and len(t) > len(x) + 12:
                t = t[len(x) + 1:]
        return t

    def said_in(self, r: dict, room: float) -> str:
        """概要を 3 行に収める。本物の Excel との差を見込んで、少し狭い幅で数える。"""
        t, room = self.said(r), room - 5

        def need(x):
            return rows_in(x, room) + any(px(w) > room + 5 for w in re.findall(r"[!-,.-~]*-+|[!-,.-~]+", x))
        if need(t) <= 3:
            return t
        lo, hi = 0, len(t)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            lo, hi = (mid, hi) if need(t[:mid] + "…") <= 3 else (lo, mid - 1)
        return t[:lo] + "…"

    @staticmethod
    def fit(items: list[str], room: float, total: int | None = None, unit: str = "本", head: str = "") -> str:
        """1 行に入るだけ並べ、残りは「ほか N 本」と書く。1 つも入らないときは 1 つだけ書く。"""
        total = total or len(items)
        for n in range(len(items), 0, -1):
            t = head + "・".join(items[:n]) + (f" ほか {total - n} {unit}".rstrip() if total > n else "")
            if px(t) <= room or n == 1:
                return t
        return ""

    def callees(self, r: dict, room: float) -> str:
        """呼ぶ相手。1 行目は同じ業務機能の主な 2 本、2 行目はほかのモジュール。"""
        to = [self.by[t] for t in dict.fromkeys(r["uses"])]
        same = sorted((q for q in to if q["area"] == r["area"]), key=lambda q: (-(q["code"] or 0), q["path"]))
        names = [bare(q["path"]) for q in same if not q["part"]][:2]
        parts = collections.Counter(q["part"] for q in same if q["part"])
        others = collections.Counter(self.module_name(q) or self.name(q) for q in to if q["area"] != r["area"]).most_common()
        out = [self.fit(names, room, len(same))] if names else ["・".join(f"{k} {n} 本" for k, n in sorted(parts.items()))] if parts else []
        if others:
            left = sum(n for _, n in others[1:])
            out.append(f"{others[0][0]} {others[0][1]}" + (f"・ほか {left} 本" if left else " 本"))
        return "\n".join(out)

    def tables(self, r: dict, room: float) -> str:
        names = self.design.table_names
        out = [self.fit([names.get(t) or t for t in some], room, unit="", head=mark + " ") for mark, some in (("書", r["writes"]), ("読", r["reads"])) if some]
        return "\n".join([*out, *(["呼ぶ側が指定"] if r["any_table"] else [])])

    def designs(self, r: dict, room: float) -> str:
        """対応する設計書。続く番号は「〜」でつなぎ、2 行に入らない分は「ほか N 件」。"""
        out = []
        for kind in S.NAMED:
            ids = sorted({x for x in r["ids"] if x.startswith(kind + "-")}, key=lambda x: int(x.rsplit("-", 1)[1]))
            runs: list[list[str]] = []
            for x in ids:
                if runs and int(x.rsplit("-", 1)[1]) == int(runs[-1][-1].rsplit("-", 1)[1]) + 1 and len(ids) > 4:
                    runs[-1].append(x)
                else:
                    runs.append([x])
            out += [f"{g[0]}{'〜' + g[-1].rsplit('-', 1)[1] if len(g) > 1 else ''} {self.design.name(g[0])}{'など' if len(g) > 1 else ''}".strip() for g in runs]
        for n in range(len(out), 0, -1):
            t = "\n".join(out[:n]) + (f" ほか {len(out) - n} 件" if len(out) > n else "")
            if rows_in(t, room) <= 2 or n == 1:
                return t
        return ""

    # ------------------------------------------------ シート
    def reading(self) -> None:
        m, areas = self.m, [a["name"] for a in self.m["areas"]]
        some = next((a["name"] for a in m["areas"] if self.figures[a["id"]]), areas[0])
        why = program_list.reasons(m, "外すと決めた物")
        missed = [*([f"数えられないファイル {len(self.unknown)} 本（{self._some([r['path'] for r in self.unknown])}）。文が読めないか、数え方の決まりが無い。0 行とはみなさず、本数にだけ入れた"] if self.unknown else []),
                  *([f"数えられない試験 {sum(map(len, lost.values()))} 本（{self._some(lost)}）。書き方が読めないので、試験の本数に入れていない"] if (lost := m["unknown_tests"]) else []),
                  *([f"1 本も読めない試験のファイル {len(m['unread_tests'])} 本（{self._some([p for p, _ in m['unread_tests']])}）"] if m["unread_tests"] else [])]
        rows = [
            ["元のソース", f"{m['date'] or '日付なし'} の時点"],
            ["この本で分かる大きさ", f"手で書いたソース {len(self.counted)} 本・実コード {self.code(self.rows) / 1000:.1f} キロライン・試験 {sum(sum(t.values()) for t in self.tests.values()):,} 本{self.rest}"],
            ["使い方 1: 直す所を探す", f"「サマリ」で業務機能を選び、そのシートの「処理の概要」で探す。{'・'.join(self.plan.layers)}の順に並ぶ。"],
            ["使い方 2: 影響を見る", f"「使われる数」が多いファイルほど、直したときの影響が広い。全体は「関連図」、ファイルどうしのつながりは「{some}の関連図」などの業務機能ごとの図、全部の組は「関連の表（ファイル）」で見る。"],
            ["使い方 3: 見積に使う", "似た業務機能の本数・実コード・試験の本数を、追加する機能の規模の目安にする。同じ数は、隣の「規模」の表（タブ区切り）にもある。"],
            ["実コードの数え方", "空行・コメントだけの行・説明の文字列（先頭と途中の説明）を除いた行。コードと同じ行にあるコメントは、その行を実コードに数える。1 キロライン（KL）は、実コード 1,000 行。"],
            ["数えていないファイル", "。".join(missed) or "無し"],
            ["全部のソースの内訳", program_list.whole(m) + "。" + (f"外すと決めた物は、{why}。" if why else "") + "どれにも入らないソースがあると、この本は作れない"],
            ["規模に数えない物", "自動で作るファイル・データ・設定は、空行とコメントを除いた行を載せるが、本数とキロラインの合計には足さない。"],
            ["載せない物", "文書・設計・試験のソース・開発の道具。試験は本数だけをサマリに載せる。"],
            ["フォルダ", f"先頭の {'・'.join(self.plan.data.get('trim') or [])} は省いた。" if self.plan.data.get("trim") else "一番上のフォルダから書いた。"],
            ["処理の概要", f"ソースの先頭の説明から写した。説明が無いファイルは「{NO_TEXT}」と書き、文を補わない。「対応する設計書」と重なる番号と名前は省き、3 行に入らない分は … で切った。"],
            ["使うテーブル", "ソースの SQL に出るテーブル。「書」は登録・更新・削除、「読」は参照だけ。「呼ぶ側が指定」は、テーブルの名前を引数で受け取る共通の部品。全部のテーブルは「関連の表（ファイル）」にある。"],
            ["呼ぶ相手", "読み込んでいるファイル。1 行目は同じ業務機能の中の主な相手（実コードの多い順）、2 行目はほかのモジュールと本数。画面から API を呼ぶ所は「関連の表（ファイル）」にある。"],
            ["使われる数", "このファイルを読み込んでいるファイルの本数。"],
            ["対応する設計書", "ソースの先頭の説明に書いてある設計の番号と名前。全部の番号は「関連の表（ファイル）」にある。"],
        ]
        Sheet(self.wb, "読み方", [24, 118], "プログラム一覧", ["どのモジュールのどのファイルを直せばよいかと、その大きさを、ソースを開かずにつかむための本。運用・保守と、追加開発の見積に使う。"]).table(["項目", "内容"], rows, filtered=False, kind="text")

    def _some(self, paths, most: int = 9) -> str:
        names = [self.plan.short(p) for p in paths]
        return "・".join(names[:most]) + (f" ほか {len(names) - most} 本" if len(names) > most else "")

    def summary(self) -> None:
        s = Sheet(self.wb, "サマリ", [17, 51, 8, 9, 10.5, 11, 8, 9, 8, 44, 7.5], "サマリ: 業務機能ごとの大きさ",
                  [f"名前を押すと、そのファイルの一覧へ移る。本数と実コードは、手で書いたソースだけを数えた。「全部の行」は、空行とコメントも数えた参考の数{self.rest}。"])
        rows, links = [], {}
        for i, a in enumerate(self.m["areas"]):
            mine = self.of(a["id"])
            counted, t = [r for r in mine if r["counted"]], self.tests[a["id"]]
            fns = sorted({x for r in mine for x in r["ids"] if x.startswith("FN-")})
            code, figs = self.code(mine), bool(self.figures[a["id"]])
            rows.append([a["name"], a["about"], len(counted), code, round(code / 1000, 2), sum(r["lines"] for r in counted), *(t[k] for k in S.TEST_KINDS),
                         "\n".join(f"{x} {self.design.name(x)}".strip() for x in fns), "開く" if figs else ""])
            links[i, 0] = sheet_link(a["name"])
            if figs:
                links[i, 10] = sheet_link(f"{a['name']}の関連図")
        add = [sum(r[k] for r in rows) for k in range(2, 9)]
        rows.append(["合計", "", *add[:2], round(add[1] / 1000, 2), *add[3:], "", ""])
        s.table(["業務機能", "概要", "本数", "実コード（行）", "キロ\nライン", "全部の行\n（参考）", "単体の試験", "シナリオ", "画面の試験", "対応する機能", "関連図"], rows,
                num=range(2, 9), bold=(0,), links=links, total=True)
        self._largest(s)
        s.ws.print_title_rows = None
        if missing := self.m["missing_modules"]:
            s.next += 1
            s.say("設計にあって、ソースがまだ無いモジュール: " + "・".join(f"{x} {self.design.name(x)}".strip() for x in missing))

    def _largest(self, s: Sheet) -> None:
        """実コードの多いファイル 10 本。"""
        ws, top = s.ws, s.next + 1
        s.put(top, 1, "実コードの多いファイル 10 本: 直しの規模を見るときに、先に確かめる", font(12, INDIGO, bold=True))
        ws.row_dimensions[top].height = 20
        big = sorted((r for r in self.counted if r["code"] is not None), key=lambda r: (-r["code"], r["path"]))[:10]
        rows = [["業務機能", "ファイル", "順", "実コード（行）", "キロ\nライン", "処理の概要"], *([self.name(r), self.plan.short(r["path"]), i, r["code"], round(r["code"] / 1000, 2), r["desc"] or NO_TEXT] for i, r in enumerate(big, 1))]
        for k, row in enumerate(rows):
            r, room = top + 1 + k, sum(s.widths[5:]) - 8
            for c in range(1, 12) if not k else ():
                ws.cell(r, c).fill = FILL
            for c, v in enumerate(row, 1):
                x = s.put(r, c, v, font(color=INK if k else INDIGO, bold=not k or c == 2),
                          Alignment(wrap_text=True, vertical="top" if k else "center", horizontal=("right" if k else "center") if 2 < c < 6 else "left"))
                if isinstance(v, (int, float)):
                    x.number_format = "#,##0.00" if isinstance(v, float) else "#,##0"
            ws.merge_cells(start_row=r, start_column=6, end_row=r, end_column=11)
            ws.row_dimensions[r].height = min(409, max(rows_in(row[5], room), rows_in(row[1], s.widths[1] - 8, True), rows_in(row[4], 60) if not k else 1) * ROW + (PAD if k else 6))
        s.lines(top + 1, top + len(rows), 11)
        s.next = top + 1 + len(rows)

    def _picture(self, s: Sheet, file: pathlib.Path, r: int, w: float, h: float) -> int:
        """図を r 行目から置き、次の行を返す。行の高さには上限があるので、高い図は 2 行以上に置く。
        絵は行の上と下に留める（印刷では行と絵の伸び方が違うので、大きさを固定すると下の字に重なる）。"""
        points = h * .75 * doc_layout.PIC_ROW_SLACK + 6
        n = math.ceil(points / TALLEST)
        for k in range(n):
            s.ws.row_dimensions[r + k].height = points / n
        pic, last = Picture(str(file)), (h + 4) - (n - 1) * points / n / .75
        pic.width, pic.height = w, h
        col, off = divmod(8 + w, CELL)
        pic.anchor = TwoCellAnchor(editAs="twoCell", _from=AnchorMarker(col=0, colOff=emu(8), row=r - 1, rowOff=emu(4)),
                                   to=AnchorMarker(col=int(col), colOff=emu(off), row=r + n - 2, rowOff=emu(last)))
        s.ws.add_image(pic)
        return r + n

    def whole(self) -> list[tuple]:
        """全体の関連図。押す所の並びを返す。"""
        linked = {k for k, v in self.figures.items() if v}
        o = program_overview.overview(self.m, linked)
        if bad := o.canvas.bad():
            raise S.CannotMeasure(f"全体の関連図の線か字が重なる: {bad[:3]}")
        file = self.folder / "all.png"
        o.canvas.png(file)
        s = Sheet(self.wb, "関連図", [20] * 9, "関連図: 業務機能と層の大きさ、どのモジュールがどれを使うか")
        s.next = self._picture(s, file, 2, o.canvas.w, o.canvas.h)
        loose = [r for r in self.counted if not r["layer"]]
        s.say("上の段の業務機能を押すと、濃い枠はファイルどうしの関連図へ、薄い枠はファイルの一覧へ移る。" + (f"層の合計に入らない物（モジュールに分けていないファイル）は {len(loose)} 本・{self.code(loose) / 1000:.2f} KL。" if loose else "")
              + "1 組ずつの数は「関連の表」にある。")
        for t in o.notes:
            s.say(t)
        return [(8 + x, 28 + 4 + y, w, h, sheet_link(self.area[k]["name"] + ("の関連図" if k in linked else "")), self.area[k]["name"] + ("の関連図へ" if k in linked else "の一覧へ"))
                for k, (x, y, w, h) in o.hot.items()]

    def area_figures(self, a: dict) -> None:
        figs, name = self.figures[a["id"]], f"{a['name']}の関連図"
        mine = [r for r in self.of(a["id"]) if r["counted"]]
        tests, by_fn = sum(self.tests[a["id"]].values()), self.tests_fn[a["id"]]
        s = Sheet(self.wb, name, [20] * 9, f"{name}: {len(mine)} 本・実コード {self.code(mine) / 1000:.2f} キロライン・試験 {tests} 本")
        ws = s.ws
        for c, (t, to) in enumerate((("全体の関連図へ", "関連図"), ("ファイルの一覧へ", a["name"]), ("サマリへ", "サマリ")), 1):
            s.link(2, c, t, sheet_link(to))
        ws.row_dimensions[2].height = ROW + PAD
        s.next = 3
        s.say("箱 = ファイル 1 本（名前・概要・実コードの行数）。線は矢印の先を呼ぶ（読み込む）。破線は画面から API への通信。丸は線の合流で、丸の無い交わりはつながらない。"
              "線の色は行き先の見分けだけで、赤だけが直す候補（循環・層の逆向き）。点線の箱は、ほかの図のファイルで、つながりを見せるために出した。", pad=3)
        given = {f.id.rsplit("-", 1)[0] if f.fn else f.id: sum(by_fn[x] for x in f.fn) for f in figs}
        loose = tests - sum(given.values())
        s.say("下の箱は、その層から呼ぶ図の外のファイルの本数。テーブルは、そのファイルが使う全部。"
              + (f"試験 {tests} 本のうち {loose} 本は、機能の番号が無いか、図に無い機能の番号なので、下の図には割り当てていない。" if len(figs) > 1 and loose and any(f.fn for f in figs) else ""), pad=3)
        index = s.next
        if len(figs) > 1:
            s.next += -(-len(figs) // 4)
            for r in range(index, s.next):
                ws.row_dimensions[r].height = ROW + PAD
        for n, f in enumerate(figs):
            top = s.next
            file = self.folder / f"{a['id']}-{n}.png"
            f.canvas.png(file)
            size = f"{f.name}: {len(f.core)} 本・実コード {self.code([self.by[p] for p in f.core]):,} 行"
            size += f"・試験 {sum(by_fn[x] for x in f.fn)} 本（{'・'.join(f.fn)}）" if f.fn else f"・試験 {tests} 本" if len(figs) == 1 else ""
            s.put(top, 1, size, font(12, INDIGO, bold=True), Alignment(vertical="center"))
            ws.row_dimensions[top].height = 18
            s.next = self._picture(s, file, top + 1, f.canvas.w, f.canvas.h)
            if len(figs) > 1:
                s.link(index + n // 4, 1 + n % 4 * 2, f.name, sheet_link(name, f"A{top}"), 2 + n % 4 * 2)
                s.link(top, 9, "上へ戻る", sheet_link(name), middle=True)
            if n:
                ws.row_breaks.append(Break(id=top - 1))
            s.say(self._under(f), pad=3)

    def _under(self, f: program_graph.Figure) -> str:
        """図の下の注: 箱に畳んだ物と、図の外から呼ばれる本数。"""
        core = set(f.core)
        folds = collections.defaultdict(list)
        for p in f.core:
            if self.by[p]["part"]:
                folds[self.by[p]["part"]].append(self.by[p])
        said = [f"{'型だけのファイル' if k == '型' else k} {len(some)} 本・{self.code(some)} 行（{'・'.join(r['path'].split('/')[-1] for r in some)}）" for k, some in sorted(folds.items())]
        out = ("箱に畳んだ物: " + "、".join(said) if said else "この図のファイルで、箱に畳んだ物は無い") + "。"
        if far := sorted({t for p, t, _ in f.folded if p in f.box and t not in core}):
            out += f"＋{'・＋'.join(sorted({self.by[t]['part'] for t in far}))} の先にある図の外のファイルは {len(far)} 本（{'・'.join(t.split('/')[-1] for t in far)}）。"
        callers = {r["path"] for r in self.rows if core & {*r["uses"], *r["calls"]} and r["path"] not in f.box and r["path"] not in core}
        return out + f"この図のファイルを呼ぶ図の外のファイルは {len(callers)} 本。" + ("" if f.tables else "テーブルを直に使うファイルは無い。")

    def grid(self) -> None:
        """モジュールどうしの関連の表。"""
        keys = [x["key"] for x in self.m["modules"]]
        pair = {(e["a"], e["b"]): e for e in self.m["edges"]}
        rows, reds = [], set()
        for i, a in enumerate(keys):
            rows.append([self.module[a]["name"], *("＼" if a == b else pair[a, b]["n"] if (a, b) in pair else None for b in keys)])
            reds |= {(i, j + 1) for j, b in enumerate(keys) if (a, b) in pair and pair[a, b]["back"]}
        s = Sheet(self.wb, "関連の表", [19, *[6.6] * len(keys)], "関連の表: 使う側（行）と使われる側（列）",
                  ["数は、行のモジュールが列のモジュールを読み込む所の数。関連図と同じ並び。斜めの線より左下に数があれば、後ろから前へ戻る読み込みで、赤にした。画面から API を呼ぶ所は通信なので、ここには出ない。"])
        top = s.table(["使う側 ＼ 使われる側", *(self.module[k]["name"] for k in keys)], rows, center=range(1, len(keys) + 1), bold=(0,), filtered=False, reds=reds, extra=20)
        for i, j in itertools.product(range(len(keys)), repeat=2):
            x = s.ws.cell(top + 1 + i, j + 2)
            x.value = None if x.value == "—" else x.value
        s.ws.freeze_panes = s.ws.cell(top + 1, 2)

    def gaps(self) -> None:
        """設計とのずれ。"""
        rows = []
        for e in sorted(self.m["edges"], key=lambda e: not e["back"]):
            if e["back"] or e["designed"] is False:
                a, b = ([self.plan.short(x[i]) for x in e["sites"]] for i in (0, 1))
                rows.append(["循環・逆向き" if e["back"] else "設計に無い", self.module[e["a"]]["name"], self.module[e["b"]]["name"], e["n"], *("\n".join(list(dict.fromkeys(x))[:20]) for x in (a, b))])
        s = Sheet(self.wb, "設計とのずれ", [14, 22, 22, 9, 46, 46], "設計とのずれ: 関連のうち、直すか設計に足すかを決める物",
                  ["「循環・逆向き」は関連図の赤い線。「設計に無い」は、モジュール構成の「使う相手」に書かれていない読み込み。ソースが誤りとは限らず、設計の書き漏れのこともある。"])
        if not rows:
            s.say("ずれは無い。")
            return
        s.table(["種類", "使う側", "使われる側", "所の数", "使う側のファイル", "使われる側のファイル"], rows, num=(3,), repeat=(0,), reds={(i, 0) for i, r in enumerate(rows) if r[0] != "設計に無い"})

    def pairs(self) -> None:
        """ファイルごとの全部の相手。"""
        at, short, rows = {a["id"]: i for i, a in enumerate(self.m["areas"])}, self.plan.short, []
        names, at_path = self.design.table_names, {r["path"] for r in self.rows}
        for r in sorted(self.rows, key=lambda r: (at[r["area"]], r["path"])):
            me = [self.name(r), short(r["path"])]
            for t in sorted({t for t in r["uses"] if t in at_path}, key=lambda t: (at[self.by[t]["area"]], t)):
                rows.append([*me, "読み込む", self.name(self.by[t]), short(t)])
            rows += [[*me, "API を呼ぶ", self.name(self.by[t]), short(t)] for t in r["calls"] if t in at_path]
            rows += [[*me, how, "テーブル", f"{names[t]}（{t}）" if names.get(t, t) != t else t] for how, some in (("書く", r["writes"]), ("読む", r["reads"])) for t in some]
            rows += [[*me, "読み書き", "テーブル", "呼ぶ側が指定したテーブル"]] if r["any_table"] else []
            rows += [[*me, "設計書", "設計書", t] for t in self.each(r)]
        s = Sheet(self.wb, "関連の表（ファイル）", [17, 64, 10, 17, 66], "関連の表（ファイル）: ファイルごとの全部の相手",
                  ["直すファイルを「相手」の列で絞り込むと、影響を受けるファイルが分かる。テーブルの名前で絞り込むと、そのテーブルを読み書きするファイルが分かる。設計書の番号でも同じように探せる。「API を呼ぶ」は、画面が呼ぶ宛先を定義したファイル。"])
        s.table(["業務機能", "ファイル", "使い方", "相手の業務機能", "相手（ファイル・テーブル・設計書）"], rows, repeat=(0, 1))

    def listing(self, a: dict) -> None:
        """業務機能ごとの、ファイルの一覧。"""
        def place(r):
            folder, _, name = r["path"].rpartition("/")
            return (not r["counted"], "" if r["counted"] else r["kind"], self.order.get(r["module"], 999), folder, name)
        rows = sorted(self.of(a["id"]), key=place)
        counted = [r for r in rows if r["counted"]]
        folders = [folder_rows(self.plan.short(r["path"]).rpartition("/")[0], 130) or "（一番上）" for r in rows]
        wide, room = self._widths(rows, folders)
        said, tables, callee, used, design = room
        other, tests = len(rows) - len(counted), sum(self.tests[a["id"]].values())
        lost = sum(r["code"] is None for r in counted)
        s = Sheet(self.wb, a["name"], [width_of(x) for x in wide], f"{a['name']}: ファイルの一覧",
                  [f"{a['about']}。ソース {len(counted)} 本・実コード {self.code(rows) / 1000:.2f} キロライン・試験 {tests} 本" + (f"・規模に数えないファイル {other} 本" if other else "")
                   + (f"。うち {lost} 本は数えられない" if lost else "") + "。"])
        out = [[i, self.module_name(r), folders[i - 1], r["path"].split("/")[-1], SHORT_KIND.get(r["kind"], r["kind"]), UNKNOWN if r["code"] is None else r["code"],
                self.said_in(r, said - 8), self.tables(r, tables - 8), self.callees(r, callee - 8), r["used_by"], self.designs(r, design - 8)] for i, r in enumerate(rows, 1)]
        heads = [{"使うテーブル": "使う\nテーブル", "使われる数": "使われる\n数"}.get(h, h) if h != "使うテーブル" or tables < 100 else h for h in HEAD]
        top = s.table(heads, out, num=(0, 5, 9), repeat=(1, 2), bold=(3,))
        s.ws.freeze_panes = s.ws.cell(top + 1, 5)
        figs = bool(self.figures[a["id"]])
        s.link(1, 9, "関連図へ" if figs else "全体の関連図へ", sheet_link(f"{a['name']}の関連図" if figs else "関連図"), middle=True)
        s.link(1, 11, "サマリへ", sheet_link("サマリ"), middle=True)

    def _widths(self, rows: list[dict], folders: list[str]) -> tuple[list[float], tuple]:
        """列の幅。概要・テーブル・呼ぶ相手・設計書の 4 列は、行の高さの合計が小さくなる組を選ぶ（多いときは 120 行おきに選んだ行で見る）。"""
        name = min(260, max([px(r["path"].split("/")[-1], True) for r in rows] or [60]) + 10)
        place = min(200, max(64, max([px(x) for f in folders for x in f.split("\n")] or [0]) + 14))
        size = max(62, max([px(f"{r['code']:,}" if r["code"] is not None else UNKNOWN) for r in rows] or [0]) + 14)
        left, used = [42 if len(rows) > 99 else 36, 80, place, name, 64, size], 66
        free = max(560, 1318 - sum(left) - used)
        some = rows[::max(1, len(rows) // 120)]
        has = any(r["reads"] or r["writes"] or r["any_table"] for r in rows)
        base = [rows_in(f, place - 8) if not i or f != folders[i - 1] else 1 for i, f in enumerate(folders)][::max(1, len(rows) // 120)]

        @functools.lru_cache(maxsize=None)
        def high(f, w):
            return [rows_in(f(r, w - 8), w - 8) for r in some]
        best = None
        for callee, design, tables in itertools.product(range(130, 321, 10), range(120, 241, 20), range(110, 241, 10) if has else (72,)):
            said = int(free - callee - design - tables)
            if said < 150:
                continue
            h = [max(x) for x in zip(base, high(self.said_in, said), high(self.callees, callee), high(self.designs, design), high(self.tables, tables))]
            cost = sum(h) + 4 * sum(h[:13]) + 50 * sum(x > 3 for x in h)
            if best is None or cost < best[0]:
                best = (cost, said, tables, callee, used, design)
        return [*left, *best[1:]], best[1:]

    def history(self) -> None:
        Sheet(self.wb, "改版履歴", [8, 14, 70, 18], "改版履歴").table(["版", "日付", "変更の概要", "承認者"],
                                                            [["", self.m["date"], "ソースから作り直した", ""]], filtered=False)

    def make(self, out: pathlib.Path, mark: str) -> None:
        self.reading()
        self.summary()
        hot = self.whole()
        for a in self.m["areas"]:
            if self.figures[a["id"]]:
                self.area_figures(a)
        self.grid()
        self.gaps()
        self.pairs()
        for a in self.m["areas"]:
            self.listing(a)
        self.history()
        self.wb.properties.title, self.wb.properties.creator, self.wb.properties.keywords = "プログラム一覧", "", MARK + mark
        out.parent.mkdir(parents=True, exist_ok=True)
        heights = {(s.title, r): d.height for s in self.wb for r, d in s.row_dimensions.items()}
        render_forms.finish_book(self.wb, {})                                       # 改頁を番号順にする
        for (title, r), pt in heights.items():                                      # 行の高さは戻す。改頁とリンクの位置は、この高さで決めてある
            self.wb[title].row_dimensions[r].height = pt
        self.wb.save(out)
        cover(out, self.wb.sheetnames.index("関連図") + 1, hot)
        render_forms.fix_zip(out, render_forms.stamp(self.m["date"]))


def bare(path: str) -> str:
    return re.sub(r"\.\w+$", "", program_graph.file_name(path)) if "/__init__" not in path else path.split("/")[-2] + "/"


def folder_rows(path: str, room: float) -> str:
    """フォルダを / の後ろで折る。"""
    out = [""]
    for part in (x + "/" for x in path.split("/") if x):
        if out[-1] and px(out[-1] + part) > room:
            out.append("")
        out[-1] += part
    return "\n".join(out)


SHAPE = ('<xdr:absoluteAnchor xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
         '<xdr:pos x="{x}" y="{y}"/><xdr:ext cx="{w}" cy="{h}"/><xdr:sp macro="" textlink=""><xdr:nvSpPr><xdr:cNvPr id="{n}" name="link{n}" descr="{tip}">'
         '<a:hlinkClick xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:id="rIdL{n}" tooltip="{tip}"/></xdr:cNvPr><xdr:cNvSpPr/></xdr:nvSpPr>'
         '<xdr:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
         '<a:solidFill><a:srgbClr val="FFFFFF"><a:alpha val="0"/></a:srgbClr></a:solidFill><a:ln><a:noFill/></a:ln></xdr:spPr></xdr:sp><xdr:clientData/></xdr:absoluteAnchor>')
LINK = '<Relationship Id="rIdL{n}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="{to}"/>'


def cover(path: pathlib.Path, sheet: int, hot: list[tuple]) -> None:
    """全体の図の業務機能の箱に、移るためのリンクを重ねる（見えない四角）。openpyxl は図形を書けないので、保存した後に足す。"""
    from xml.sax.saxutils import quoteattr

    def safe(x):
        return quoteattr(x)[1:-1].replace('"', "&quot;")
    with zipfile.ZipFile(path) as z:
        data = {n: z.read(n) for n in z.namelist()}
    rels = data[f"xl/worksheets/_rels/sheet{sheet}.xml.rels"].decode("utf-8")
    drawing = "xl/drawings/" + re.search(r"drawings/(drawing\d+\.xml)", rels)[1]
    links = drawing.replace("drawings/", "drawings/_rels/") + ".rels"
    boxes = "".join(SHAPE.format(x=emu(x), y=emu(y), w=emu(w), h=emu(h), n=100 + n, tip=safe(tip)) for n, (x, y, w, h, _, tip) in enumerate(hot))
    data[drawing] = re.sub(r"</(?:xdr:)?wsDr>", lambda m: boxes + m[0], data[drawing].decode("utf-8")).encode("utf-8")
    data[links] = data[links].decode("utf-8").replace("</Relationships>", "".join(LINK.format(n=100 + n, to=safe(x[4])) for n, x in enumerate(hot)) + "</Relationships>").encode("utf-8")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in data.items():
            z.writestr(name, body)


def made_from(path: pathlib.Path) -> str | None:
    """本に入れた、元の一覧の指紋。"""
    try:
        with zipfile.ZipFile(path) as z:
            got = re.search(rf"<cp:keywords>{re.escape(MARK)}(\w+)</cp:keywords>", z.read("docProps/core.xml").decode("utf-8"))
    except (OSError, KeyError, zipfile.BadZipFile):
        return None
    return got[1] if got else None


def build(m: dict, out: pathlib.Path, mark: str) -> None:
    try:
        with tempfile.TemporaryDirectory() as tmp:
            Book(m, pathlib.Path(tmp)).make(out, mark)
    except program_canvas.NoFont as e:
        raise S.CannotMeasure(str(e)) from None
