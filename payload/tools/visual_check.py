#!/usr/bin/env python3
"""visual_check — 人が読む文書（HTML・Word・Excel・PowerPoint）の見た目の崩れを、撮影と機械の検査で見つける。

  uv run python tools/visual_check.py                       # deliverables/ の全部
  uv run python tools/visual_check.py --files deliverables/10-PJ管理/DOC-P11_問合せ一覧/DOC-P11_問合せ一覧.xlsx
  uv run python tools/visual_check.py --no-pdf               # PDF にして撮る検査をしない（ファイルそのものの検査と HTML だけ）
  uv run python tools/visual_check.py --engine office        # 本物の Office（Windows の Word・Excel・PowerPoint）で PDF にする
  uv run python tools/visual_check.py --changed-from main     # main から変わった deliverables のファイルだけ（PR の CI はこれ）
  uv run python tools/visual_check.py --changed-from main --all   # 絞らずに全部
  uv run python tools/visual_check.py --kind pptx docx            # 形式で絞る（CI は形式の組ごとの job で回す）
  uv run python tools/visual_check.py --kind xlsx --shard 1/3     # 名前の並びで 3 つに分けた 1 つ目（CI は件数の多い xlsx を分ける）

絞り込み（--changed-from）: 比べる先（main・HEAD^1 など）と HEAD のあいだで変わった deliverables/ の文書だけを見る（消したものは見ない）。
見る側の道具（この visual_check・文の改行・レイアウト・render・図）・templates/・workflow の visual-check が変わったときは、
どの文書の見え方も変わりうるので全部を見る（FULL_WHEN）。設計で文書が数百に増え、全部を撮ると CI の 30 分を超えたため（2026-12-21）。

PDF にする描き手（--engine）: libreoffice（既定）・office・auto（手元に Windows の Office があれば本物の Office、無ければ LibreOffice）。
本物の Office は office か auto を指定したときだけ使う。どちらで撮ったかは report.json の files[].engine に残る。

出力: .claude/state/visual/{日時}/ に PNG と report.json（Git に入れない）。致命があれば終了コード 1。

見るもの（致命 = 読めない・切れる・はみ出す。警告 = 読みにくい・設定が無い）
- HTML（Playwright。デスクトップ 1280・タブレット 834・スマホ 390 とダークで撮る）: H1 横スクロール / H2 図の大きさが 0 /
         H3 文字と背景が同じ色 / H4 表が画面の外に出る / H5 文字と背景の対比が 3:1 未満（4.5:1 未満は警告）
- HTML の表の読みやすさ: T1 列が細すぎる（1 行 4 文字未満で折り返す）/ T2 1 つのセルが画面の高さを超える（警告）/
         T3 件数の多い表で見出しの行が固定されていない（警告）/ T4 リンク先のファイルかアンカー（id="id-{ID}"）が無い /
         T5 定義のある ID がリンクになっていない（警告）/ T6 表・カード・項目の見出しに YAML の項目名（英小文字の語）が出る
         「行の一番多い表」「列の一番多い表」は必ず撮る（__rows・__cols）
- Word: W1 表の幅が本文の幅を超える / W2 画像が本文の幅を超える / W3 見出しだけで中身が空（警告）/ W4 罫線の無い表（警告）
- Excel: E1 列幅に収まらない文字が隣のセルに隠れる（隣が空なら警告。字の色が背景と同じ見せない字は見ない）/ E2 折り返しの行の高さが固定で足りない /
         E3 横に広いシートに「横 1 ページに収める」の設定が無い / E4 結合したセルの左上以外に値がある・結合が重なる /
         E5 改行を含むのに折り返しが無い（警告）/ E6 行の多いシートで見出しの行が固定されていない（警告。図の下に表を置くシートは除く）
         E7 画像・グラフ・図形が値のあるセルや他の画像にかぶる（tools/xlsx_figures.py。高さを指定していない行は小さい側で見積もる）/
         E8 表の種類（一覧／項目と文章）ごとの線になっていない（警告。種類の決めは templates/style.yaml の table.excel_lines、
         見ない所は doc_layout.LINES_OUTSIDE。見分けた結果の一覧は --tables）/
         E9 表の行に高さの指定が無い（警告。本物の Excel では既定の高さになり、字の上下が切れる。LibreOffice の画像では分からない）
         E10 語の途中の改行 / E11 「。」の後で改行していない（スライドの P6・P10 と同じ見方。致命にするのは、題の下の説明の文と
         1 件 1 行の表（機能仕様）。ほかの表の中の文は升の数を数えて出すだけ）
- PowerPoint: P1 文字の量が枠に収まらない / P2 図形がスライドの外に出る /
         P3 本物の PowerPoint で開いた後の大きさで、表・図が下の帯（「詳細と注記」）に重なる（engine が office のときだけ）/
         P4 線が箱の文字・条件の札・線の名前を横切る / P5 線どうしの交わり（警告）・線どうしが重なって走る（クラウドの構成図。致命）
         P3 はどの描き手でも、PDF にした字の位置でも見る（本文の字が下の帯や紙の外に届く。致命）/ P12 字の行どうしが重なる（警告）
         P13 続きのある表の切れ目の前後が 3 行に満たず、割り方で直せる（警告。tools/render_slides.py の short_splits）
- PowerPoint の文の改行と文末（改行は PDF にした行の位置で見る。tools/line_breaks.py。すべて警告。オーナー指摘 115・131）:
         P6 語の途中の改行（カタカナ語・漢字の熟語・数と単位・ID・短い括弧の中・助詞の前。文節は budoux）/
         P7 最後の行が 1〜3 字だけ・句読点だけの行 / P8 行頭の禁則（、。）」ー など）/
         P9 1 行が横に長すぎる（全角で本文 45 字・冒頭の文 55 字・表のセル 30 字・題 32 字を超える）/
         P10 「。」の後で改行していない / P11 箇条書き・本文・冒頭の文・表の文の升が「。」で終わっていない
- 共通: S1 見本の記号の残り（○○・XX 等）
- PDF（Office か LibreOffice で変換。LibreOffice は SOFFICE の環境変数か PATH の soffice）: D1 文字が紙の外に出る / D2 ほぼ空のページ（警告）/
         D3 ページ数が異常（Excel の 1 シートが何枚にも割れる）

撮るもの: 各文書の 1 ページ目・線の一番多いページ（広い表の見込み）・Excel は各シートの 1 ページ目。
機械の検査は「潰れ・はみ出し・切れ」までしか分からない。詰まり・読む順・強弱は、撮った PNG を人（か担当）が見て判断する。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import functools
import json
import math
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import id_shapes  # noqa: E402
import pdf_guard
import deliverable_paths as DP  # noqa: E402
import doc_layout as L  # noqa: E402
import doc_style as ST  # noqa: E402
import line_breaks as LB  # noqa: E402  （スライドの文の改行の質）
import xlsx_figures as XF  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_DIR = DP.OUT
STATE = ".claude/state/visual"
SAMPLE = re.compile(r"○○|△△|●●|□□|ＸＸ|(?<![A-WYZa-wyz0-9])X{2,}(?![A-WYZa-wyz0-9])|（サンプル）")
VIEWS = [("desktop-light", 1280, 900, "light"), ("desktop-dark", 1280, 900, "dark"), ("tablet-light", 834, 1112, "light"),
         ("mobile-light", 390, 844, "light")]
ID_TOKEN = id_shapes.LINK_RE
KINDS = {".html": "html", ".htm": "html", ".docx": "docx", ".xlsx": "xlsx", ".pptx": "pptx"}
# これが変わったら --changed-from でも全部を見る（fnmatch の形。* は / もまたぐ）
FULL_WHEN = (".github/workflows/visual-check.yml", "tools/ci_apt.sh", "tools/visual_check.py", "tools/line_breaks.py", "tools/pdf_guard.py", "tools/xlsx_figures.py", "tools/doc_layout.py", "tools/doc_style.py", "tools/id_shapes.py",
             "tools/function_anchor.py", "tools/render*.py", "tools/diagrams.py", "templates/*")


class Rep:
    def __init__(self, path: pathlib.Path, root: pathlib.Path):
        try:
            self.name = str(path.resolve().relative_to(root.resolve()))
        except ValueError:
            self.name = str(path)
        self.root = root
        self.issues: list[dict] = []
        self.loose_breaks = [0, 0]   # 守らせない表の升の数: 語の途中の改行・「。」の後の改行なし
        self.shots: list[str] = []

    def add(self, level: str, code: str, where: str, msg: str) -> None:
        self.issues.append({"level": level, "code": code, "where": where, "msg": msg})

    def fatal(self, code, where, msg):
        self.add("fatal", code, where, msg)

    def warn(self, code, where, msg):
        self.add("warn", code, where, msg)


def jp_fonts() -> int:
    if not shutil.which("fc-list"):
        return 0
    r = subprocess.run(["fc-list", ":lang=ja", "family"], capture_output=True, text=True)
    return len([x for x in r.stdout.splitlines() if x.strip()])


def soffice() -> str | None:
    env = os.environ.get("SOFFICE")
    if env and pathlib.Path(env).exists():
        return env
    return shutil.which("soffice") or shutil.which("libreoffice")


def samples(rep: Rep, where: str, text: str) -> None:
    m = SAMPLE.search(text or "")
    if m:
        s = text[max(0, m.start() - 12): m.end() + 12].replace("\n", " ")
        rep.fatal("S1", where, f"見本の記号が残っている: …{s}…")


# ---------------------------------------------------------------- Word
def check_docx(path: pathlib.Path, rep: Rep) -> None:
    from docx import Document
    from docx.oxml.ns import qn
    doc = Document(str(path))
    body = doc.element.body
    # 節ごとの本文の幅（twips）。段落の中の sectPr はそれより前の節を閉じる
    blocks: list[tuple[object, int]] = []
    pending = []
    final = body.find(qn("w:sectPr"))

    def width_of(sect) -> int:
        if sect is None:
            return 9026
        pg, mar = sect.find(qn("w:pgSz")), sect.find(qn("w:pgMar"))
        w = int(pg.get(qn("w:w"))) if pg is not None and pg.get(qn("w:w")) else 11906
        left = int(mar.get(qn("w:left")) or 0) if mar is not None else 1440
        right = int(mar.get(qn("w:right")) or 0) if mar is not None else 1440
        return w - left - right
    for el in body.iterchildren():
        pending.append(el)
        sp = el.find(qn("w:pPr") + "/" + qn("w:sectPr")) if el.tag == qn("w:p") else None
        if sp is not None:
            w = width_of(sp)
            blocks += [(x, w) for x in pending]
            pending = []
    w = width_of(final)
    blocks += [(x, w) for x in pending]

    # 見出しの段落の階層
    levels = {}
    for s in doc.styles:
        try:
            sid, name = s.style_id, s.name or ""
        except (AttributeError, NotImplementedError):
            continue
        m = re.search(r"(?:Heading|見出し)\s*(\d)", name) or re.search(r"(?:Heading|見出し)\s*(\d)", sid or "")
        if m:
            levels[sid] = int(m.group(1))

    def heading_level(p) -> int | None:
        ps = p.find(qn("w:pPr") + "/" + qn("w:pStyle"))
        if ps is not None and ps.get(qn("w:val")) in levels:
            return levels[ps.get(qn("w:val"))]
        ol = p.find(qn("w:pPr") + "/" + qn("w:outlineLvl"))
        if ol is not None and ol.get(qn("w:val")) not in (None, "9"):
            return int(ol.get(qn("w:val"))) + 1
        return None

    def ptext(p) -> str:
        return "".join(t.text or "" for t in p.iter(qn("w:t")))

    open_heading = None
    n_table = 0
    for el, tw in blocks:
        if el.tag == qn("w:tbl"):
            n_table += 1
            open_heading = None
            grid = [int(g.get(qn("w:w")) or 0) for g in el.findall(qn("w:tblGrid") + "/" + qn("w:gridCol"))]
            tblW = el.find(qn("w:tblPr") + "/" + qn("w:tblW"))
            pct = tblW is not None and tblW.get(qn("w:type")) == "pct"
            ind = el.find(qn("w:tblPr") + "/" + qn("w:tblInd"))
            indent = int(ind.get(qn("w:w")) or 0) if ind is not None and ind.get(qn("w:type")) in (None, "dxa") else 0
            total = sum(grid) + max(indent, 0)
            first = ptext(el)[:20]
            if not pct and total > tw * 1.02 + 30:
                rep.fatal("W1", f"表 {n_table}（{first}…）", f"表の幅 {total / 567:.1f}cm が本文の幅 {tw / 567:.1f}cm を超える")
            styled = el.find(qn("w:tblPr") + "/" + qn("w:tblStyle")) is not None
            borders = el.find(qn("w:tblPr") + "/" + qn("w:tblBorders")) is not None
            if not styled and not borders and len(el.findall(qn("w:tr"))) > 1:
                rep.warn("W4", f"表 {n_table}（{first}…）", "表に罫線が無い（スタイルも罫線の指定も無い）")
        elif el.tag == qn("w:p"):
            lv = heading_level(el)
            txt = ptext(el).strip()
            has_draw = el.find(".//" + qn("w:drawing")) is not None
            if lv is not None and txt:
                if open_heading and lv <= open_heading[0]:
                    rep.warn("W3", f"見出し「{open_heading[1]}」", "見出しの下に中身が無い")
                open_heading = (lv, txt[:30])
            elif txt or has_draw:
                open_heading = None
        for ext in el.iter(qn("wp:inline")):
            e = ext.find(qn("wp:extent"))
            if e is not None and int(e.get("cx") or 0) > tw * 635 * 1.02:
                rep.fatal("W2", "画像", f"画像の幅 {int(e.get('cx')) / 360000:.1f}cm が本文の幅 {tw / 567:.1f}cm を超える")
    if open_heading:
        rep.warn("W3", f"見出し「{open_heading[1]}」", "見出しの下に中身が無い（文書の最後）")
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if re.fullmatch(r"word/(document|header\d*|footer\d*)\.xml", n):
                text = "\n".join(re.sub(r"<[^>]+>", "", p) for p in re.findall(r"<w:p[ >].*?</w:p>", z.read(n).decode("utf-8")))
                samples(rep, n, text)


# ---------------------------------------------------------------- Excel
def invisible(cell) -> bool:
    """字の色がセルの背景の色と同じ（見せないために字を背景の色にしたセル）。塗りの無いセルの背景は白。
    条件付き書式は見ない（セルに入れた字の色だけで決める）。"""
    fc = cell.font.color if cell.font is not None else None
    if fc is None or fc.type != "rgb" or not isinstance(fc.rgb, str):
        return False
    fill = cell.fill
    bg = fill.fgColor.rgb if fill is not None and fill.fill_type == "solid" and fill.fgColor.type == "rgb" else "FFFFFFFF"
    return isinstance(bg, str) and fc.rgb[-6:].upper() == bg[-6:].upper()


def gated_cells(ws, book: str, vals: dict) -> dict[tuple[int, int], float | None]:
    """改行の決め（E10・E11）を守らせる升と、その升の 1 行の全角の字数（折るしかない語を見分ける）:
    題の下の説明の文（A2）と、1 件 1 行の表（種類 items）。"""
    from openpyxl.utils import get_column_letter, range_boundaries
    merged = {(m.min_row, m.min_col): m.max_col for m in ws.merged_cells.ranges}
    out: dict[tuple[int, int], float | None] = {}
    if (1, 1) in vals and ST.is_excel_title(ws.cell(row=1, column=1)):   # 幅は Book._lead の折り方と同じ式
        wide = max(60.0, sum(ws.column_dimensions[get_column_letter(c)].width or 9 for c in range(1, merged.get((2, 1), 1) + 1))) * 0.9
        out[(2, 1)] = (min(wide, L.ITEM_LEAD) if ST.is_items(ws) else wide) / 2
    for b in L.table_blocks(ws, book):
        if b["kind"] in ("items", *L.SHEET_WIDTHS):
            c1, r1, c2, r2 = range_boundaries(b["range"])
            per = L.item_parts(b["kind"])
            out.update({(r, c): per.get((c, merged.get((r, c), c))) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)})
    return out


@functools.lru_cache(maxsize=8)
def _people(root: pathlib.Path) -> frozenset[str]:
    import function_anchor
    a = function_anchor.load(root)
    return frozenset(re.sub(r"\s", "", x) for f in a.functions() for x in a.row(f)["who"])


def name_cells(path: pathlib.Path, ws, gated: dict, vals: dict) -> tuple[set[tuple[int, int]], frozenset[str] | None]:
    """「機能要件」のシートの「誰が」の升（人の名前と場所を 1 行に 1 つずつ並べる）と、並べる名前の集まり。名前の切れ目と、名前の途中の
    改行は、字だけでは見分けられない（「営業事務⏎本社」と「営業事⏎務」）ので、名前は原本から引く。原本が近くに無ければ None。"""
    out, now = set(), None
    if "機能要件" in ws.title:
        heads = {m.min_row for m in ws.merged_cells.ranges if m.min_col == 1 and m.max_col > 1}   # 機能の見出し（頁の頭で繰り返す）
        for r in sorted({r for r, _ in gated} - heads):
            now = vals.get((r, 1)) or now   # 1 行の高さの上限や頁の終わりで分けた続きの行には、項目の名前が無い
            if now == "誰が":
                out.add((r, 2))
    root = next((x for x in path.resolve().parents if (x / "project.yaml").exists()), None) if out else None
    return out, _people(root) if root else None


FIGURE_TOP_ROWS = 10   # 図がこの行までに始まるシートは、図の下に表を置くシート


def check_xlsx(path: pathlib.Path, rep: Rep) -> None:
    import warnings

    from openpyxl import load_workbook
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = load_workbook(str(path))
    covered: dict[str, list] = {}
    for o in XF.overlaps(path, wb):
        covered.setdefault(o.sheet, []).append(o)
    drawn = XF.anchors(path)
    for name, items in covered.items():
        o = items[0]
        rep.fatal("E7", f"シート「{name}」", f"{o.figure.label}が {o.what}「{o.text[:16]}」にかぶる（このシートで {len(items)} 件）。"
                  "図がかかる行の高さを指定するか、図の位置をずらす（doc_layout.hold_rows）")
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            continue
        sh = f"シート「{ws.title}」"
        if gaps := L.line_gaps(ws, path.name):
            rep.warn("E8", f"{sh} {gaps[0][0]}", f"表の種類ごとの線になっていない（{gaps[0][1]}。このシートで {len(gaps)} 件）。"
                     "表の線は doc_style.excel_table か excel_lines で引く")
        if loose := L.loose_rows(ws, path.name):
            rep.warn("E9", f"{sh} {loose[0]} 行目", f"表の行に高さの指定が無く、本物の Excel では字の上下が切れる（このシートで {len(loose)} 件）。"
                     "書いてある行は doc_layout.fit_rows、人が書き込む行は open_rows を使う")
        widths = L.col_widths(ws)
        anchors, inner = L.merges(ws)
        # E4 結合
        rngs = list(ws.merged_cells.ranges)
        cells_seen: dict[tuple, str] = {}
        for m in rngs:
            for r in range(m.min_row, m.max_row + 1):
                for c in range(m.min_col, m.max_col + 1):
                    if (r, c) in cells_seen:
                        rep.fatal("E4", sh, f"結合 {m} と {cells_seen[(r, c)]} が重なる")
                    cells_seen[(r, c)] = str(m)
        hidden_rows = {r for r, d in ws.row_dimensions.items() if d.hidden}
        hidden_cols = {c for c, w in widths.items() if c and w == 0}
        last_used = 0
        e1 = e2 = e5 = e10 = e11 = 0
        maxc = ws.max_column   # 右のセルを読むのに ws.cell を使うと、無いセルを作って max_column が延びる
        vals = {(c.row, c.column): c.value for row in ws.iter_rows() for c in row if c.value is not None}
        gated = gated_cells(ws, path.name, vals)
        listed, names = name_cells(path, ws, gated, vals)
        for row in ws.iter_rows():
            for cell in row:
                v = cell.value
                if v is None:
                    continue
                r, c = cell.row, cell.column
                last_used = max(last_used, c)
                if (r, c) in inner:
                    rep.fatal("E4", f"{sh} {cell.coordinate}", "結合したセルの左上以外に値があり、表示されない")
                    continue
                if r in hidden_rows or c in hidden_cols or not isinstance(v, str):
                    continue
                if cell.data_type == "f":   # 数式: 見えるのは計算の結果で、式の文字（=IF(…)）ではないので、文字の長さでは測らない
                    continue
                samples(rep, f"{sh} {cell.coordinate}", v)
                al = cell.alignment
                mid, missing = LB.cell_breaks(v, gated.get((r, c)), names or frozenset() if (r, c) in listed else frozenset()) if al.wrap_text else ([], [])
                if (r, c) in listed and names is None:   # 原本の無い所に写したブックでは、名前の切れ目が分からないので見ない
                    mid = []
                if (r, c) not in gated:
                    rep.loose_breaks[0] += bool(mid)
                    rep.loose_breaks[1] += bool(missing)
                else:
                    if mid:
                        e10 += 1
                        if e10 <= 15:
                            rep.fatal("E10", f"{sh} {cell.coordinate}", f"語の途中で改行している: {mid[0]}")
                    if missing:
                        e11 += 1
                        if e11 <= 15:
                            rep.fatal("E11", f"{sh} {cell.coordinate}", f"「。」の後で改行していない: {missing[0]}")
                sz = L.font_size(cell)
                avail = L.avail_width(widths, anchors, r, c)
                if al.wrap_text or al.shrink_to_fit:
                    m = anchors.get((r, c))
                    rows = range(r, (m.max_row if m else r) + 1)
                    fixed = [ws.row_dimensions[x].height for x in rows]
                    if all(h is not None for h in fixed):
                        need = L.cell_need_pt(ws, cell, avail)
                        have = sum(fixed)
                        if need >= L.MAX_ROW_PT and have >= L.MAX_ROW_PT - 1 and L.own_book(ws):
                            rep.warn("E2", f"{sh} {cell.coordinate}", f"文が Excel の行の高さの上限（{L.MAX_ROW_PT}pt）を超え、終わりが切れる見込み。行を分ける: {v[:24]}…")
                        elif need >= have + sz * L.LINE and have < L.MAX_ROW_PT:   # 1 行分以上切れる
                            e2 += 1
                            if e2 <= 15:
                                rep.fatal("E2", f"{sh} {cell.coordinate}",
                                          f"行の高さ {have:.0f}pt に折り返した文字（約 {need:.0f}pt）が収まらず切れる: {v[:24]}…")
                    continue
                if invisible(cell):   # 字の色が背景と同じ（見せない字。WBS のかたまりの 2 行目からの名前）: 隠れても読めなくならない
                    continue
                if "\n" in v:
                    e5 += 1
                    if e5 <= 10:
                        rep.warn("E5", f"{sh} {cell.coordinate}", f"改行を含むのに折り返しが無い（1 行に詰まって見える）: {v[:24]}…")
                need = max(L.dwidth(x) for x in v.split("\n")) * sz / 11
                if need > avail * 1.05 + 1:
                    m = anchors.get((r, c))
                    nxt = (m.max_col if m else c) + 1
                    # 左寄せの文字は、右の空いたセルへはみ出して見える（Excel は値のあるセルの手前で止める）。はみ出しで入るなら崩れでない
                    if (al.horizontal or "general") in ("general", "left") and not al.indent:
                        while nxt <= maxc and (r, nxt) not in anchors and (r, nxt) not in inner and vals.get((r, nxt)) in (None, ""):
                            avail += widths.get(nxt, widths.get(0, 8.43))
                            nxt += 1
                        if need <= avail * 1.05 + 1:
                            continue
                    neighbor = vals.get((r, nxt))
                    e1 += 1
                    if e1 <= 15:
                        if neighbor not in (None, ""):
                            rep.fatal("E1", f"{sh} {cell.coordinate}", f"列幅に収まらず、隣のセルに隠れて読めない: {v[:24]}…")
                        else:
                            rep.warn("E1", f"{sh} {cell.coordinate}", f"列幅に収まらず、隣の空のセルにはみ出している: {v[:24]}…")
        for code, n in (("E1", e1), ("E2", e2), ("E5", e5), ("E10", e10), ("E11", e11)):
            if n > 15:
                rep.warn(code, sh, f"ほかに {n - 15} 件（上限まで出した）")
        if ws.max_row > 1 and last_used:
            wide = L.used_width_pt(ws, last_used)
            landscape = ws.page_setup.orientation == "landscape"
            fit = bool(ws.sheet_properties.pageSetUpPr and ws.sheet_properties.pageSetUpPr.fitToPage) and \
                (ws.page_setup.fitToWidth in (None, 1, "1"))
            scale = (ws.page_setup.scale or 100) / 100
            if not fit and wide * scale > L.printable_width_pt(ws, landscape) * 1.02:
                rep.fatal("E3", sh, f"表の幅 約 {wide / 28.35:.0f}cm が紙（A4・{'横' if landscape else '縦'}）の幅を超えるのに、"
                                    "印刷を横 1 ページに収める設定が無い（印刷・PDF で横に割れる）")
            # 2 列以下の文章のシート（凡例・使用条件）と、図の下に表を置くシート（固定すると図の行まで動かなくなる）は除く
            under_figure = any(f.rows[0] <= FIGURE_TOP_ROWS for f in XF.figures(ws, drawn.get(ws.title, [])))
            if ws.max_row > 30 and last_used > 2 and not ws.freeze_panes and not under_figure:
                rep.warn("E6", sh, f"{ws.max_row} 行あるのに見出しの行が固定されていない")


# ---------------------------------------------------------------- PowerPoint
def check_pptx(path: pathlib.Path, rep: Rep) -> None:
    from pptx import Presentation
    from pptx.util import Emu
    prs = Presentation(str(path))
    W, H = prs.slide_width, prs.slide_height
    from render_slides import MIN_ROWS, flow_overlap_fatal, line_crossings, line_cross_warnings, line_overlaps, short_splits   # 同じ tools/ の検査を使う
    for x in short_splits(prs):   # 続きのある表の端数: 警告
        rep.warn("P13", f"スライド {x['slide']}〜{x['slide'] + 1}「{x['title'][:30]}」",
                 f"続きのある表の切れ目の前が {x['before']} 行・後が {x['after']} 行（{MIN_ROWS} 行以上にできる）")
    flow_fatal = flow_overlap_fatal(rep.root)
    for i, slide in enumerate(prs.slides, 1):
        for c in line_crossings(slide):   # 箱の文字・条件の札を横切る: 致命
            rep.fatal("P4", f"スライド {i}「{c['shape']}」", f"{c['kind']}: {c['text']}")
        for c in line_cross_warnings(slide):   # 線どうしの交わり: 警告
            rep.warn("P5", f"スライド {i}「{c['shape']}」", f"線どうしが交わる: {c['text']}")
        for c in line_overlaps(slide, flow_fatal=flow_fatal):   # 線どうしが重なって走る: 構成図は致命。業務フローは件ごと
            (rep.fatal if c["fatal"] else rep.warn)("P5", f"スライド {i}「{c['shape']}」", f"{c['kind'].removesuffix('（警告）')}: {c['text']}")
        for sh in slide.shapes:
            where = f"スライド {i}「{sh.name}」"
            x, y, w, h = sh.left, sh.top, sh.width, sh.height
            if None in (x, y, w, h):
                continue
            if x < -Emu(9525) or y < -Emu(9525) or x + w > W * 1.005 or y + h > H * 1.005:
                rep.fatal("P2", where, "図形がスライドの外に出る")
            if not sh.has_text_frame or not sh.text_frame.text.strip():
                continue
            tf = sh.text_frame
            samples(rep, where, tf.text)
            body = tf._txBody.find("{http://schemas.openxmlformats.org/drawingml/2006/main}bodyPr")
            if body is not None and any(c.tag.endswith(("normAutofit", "spAutoFit")) for c in body):
                continue
            def _m(v, d):                            # 余白 0 は「指定なし」ではない（印の字は余白 0 で描く）
                return d if v is None else v
            ins_lr = _m(tf.margin_left, 91440) + _m(tf.margin_right, 91440)
            ins_tb = _m(tf.margin_top, 45720) + _m(tf.margin_bottom, 45720)
            usable_w = max((w - ins_lr) / 12700, 1)   # pt
            need = 0.0
            for p in tf.paragraphs:
                size = None
                for r in p.runs:
                    if r.font.size:
                        size = r.font.size.pt
                        break
                size = size or 18.0
                text = "".join(r.text for r in p.runs) or " "
                per = usable_w / (size / 2)          # 1 行に入る半角の数
                need += max(1, math.ceil(L.dwidth(text) / max(per, 1))) * size * 1.2
            if need > (h - ins_tb) / 12700 * 1.05 + 2:
                rep.fatal("P1", where, f"文字（約 {need:.0f}pt）が枠の高さ（{(h - ins_tb) / 12700:.0f}pt）に収まらない")


# ---------------------------------------------------------------- PDF（LibreOffice）
def to_pdf(src: pathlib.Path, outdir: pathlib.Path, office: str) -> pathlib.Path | None:
    pdf = outdir / (src.stem + ".pdf")
    pdf.unlink(missing_ok=True)   # 本が開けないときに、前の回の PDF を新しい結果と見ない
    prof = tempfile.mkdtemp(prefix="lo-profile-")
    try:
        r = subprocess.run([office, f"-env:UserInstallation=file://{prof}", "--headless", "--norestore",
                            "--convert-to", "pdf", "--outdir", str(outdir), str(src)],
                           capture_output=True, text=True, timeout=240)
    except subprocess.TimeoutExpired:
        return None
    finally:
        shutil.rmtree(prof, ignore_errors=True)
    return pdf if r.returncode == 0 and pdf.exists() else None


# ---------------------------------------------------------------- PDF（本物の Office）
OFFICE_APP = {"docx": "Word", "xlsx": "Excel", "pptx": "PowerPoint"}
_office_ok: dict = {}


def office_ready(kind: str) -> tuple[bool, str]:
    """この種類の文書を本物の Office で PDF にできるか（Windows の Office の COM。WSL から使う）。"""
    app = OFFICE_APP[kind]
    if app not in _office_ok:
        try:
            import office_export
            _office_ok[app] = office_export.available(app)
        except Exception as e:  # noqa: BLE001
            _office_ok[app] = (False, f"office_export を使えない: {e}")
    return _office_ok[app]


def office_pdf(src: pathlib.Path, outdir: pathlib.Path) -> pathlib.Path | None:
    import office_export
    res = office_export.export(src, outdir, pngs=False)
    return pathlib.Path(res["pdf"]) if res.get("pdf") else None


def engine_for(kind: str, engine: str, lo: str | None) -> str | None:
    """auto: Office があれば office、無ければ libreoffice。どちらも無ければ None。"""
    if engine in ("auto", "office") and office_ready(kind)[0]:
        return "office"
    if engine == "office":
        return None
    return "libreoffice" if lo else None


def check_pptx_office(path: pathlib.Path, rep: Rep) -> None:
    """P3: PowerPoint で開いた後の実際の大きさで、表・図の下端が下の帯（「詳細と注記」）に重ならないか。
    PowerPoint は表の行を字に合わせて伸ばすので、ファイルに書いた高さより高くなる（python-pptx からは読めない）。"""
    import office_export
    m = office_export.measure_pptx(path)
    if m.get("error"):
        rep.warn("P3", path.name, f"PowerPoint で測れない: {m['error'][:120]}")
        return
    band = {x["slide"]: x["top"] for x in m["shapes"] if x["name"] == "詳細と注記"}
    for x in m["shapes"]:
        if x["slide"] not in band or x["name"] == "詳細と注記" or not (x["table"] or ":" in x["name"]):
            continue
        lim = band[x["slide"]] - 2
        if x["top"] < lim < x["top"] + x["height"]:
            rep.fatal("P3", f"{x['slide']} 枚目「{x['name']}」", f"下の帯に {x['top'] + x['height'] - lim:.0f}pt 重なる（PowerPoint で測った）")


def expected_pages(ws) -> int:
    """印刷の設定と行の高さから見込むページ数（縦方向）。横に割れていればこれより大きく増える。"""
    widths = L.col_widths(ws)
    last_col = max((c.column for row in ws.iter_rows() for c in row if c.value is not None), default=1)
    used_w = sum(L.width_of(widths, c) for c in range(1, last_col + 1)) * L.UNIT_PT
    landscape = ws.page_setup.orientation == "landscape"
    pw = L.printable_width_pt(ws, landscape)
    pr = ws.sheet_properties.pageSetUpPr
    fit = bool(pr and pr.fitToPage) and ws.page_setup.fitToWidth in (None, 1, "1")
    scale = min(1.0, pw / used_w) if fit and used_w else (ws.page_setup.scale or 100) / 100
    default_h = ws.sheet_format.defaultRowHeight or 15
    total = sum((ws.row_dimensions[r].height or default_h) for r in range(1, ws.max_row + 1)
                if not ws.row_dimensions[r].hidden)
    page_h = ((595 if landscape else 842) if not str(ws.page_setup.paperSize) == str(ws.PAPERSIZE_A3)
              else (842 if landscape else 1191)) - 2 * 0.75 * 72
    areas = str(ws.print_area or "").count(",") + 1   # 印刷範囲が複数あれば範囲ごとに別のページ（移行手順書の線表は日ごと）
    return max(1, math.ceil(total * scale / page_h)) * areas


def only_sheet(workbook_xml: str, index: int) -> str:
    """xl/workbook.xml の index 番目のシートだけを見せる形にする（ほかは隠し、隠したシートの印刷範囲は外す）。"""
    tags = re.findall(r"<sheet\b[^>]*?/>", workbook_xml)
    out = workbook_xml
    for i, tag in enumerate(tags):
        t = re.sub(r'\sstate="[^"]*"', "", tag)
        if i != index:
            t = t.replace("<sheet ", '<sheet state="hidden" ', 1)
        out = out.replace(tag, t)
    out = re.sub(r'<definedName [^>]*name="_xlnm\.Print_Area"[^>]*>.*?</definedName>',
                 lambda m: m.group(0) if f'localSheetId="{index}"' in m.group(0) else "", out)
    out = re.sub(r'\sactiveTab="\d+"', "", out)
    return out.replace("<workbookView ", f'<workbookView activeTab="{index}" ', 1)


def sheet_copies(path: pathlib.Path, tmp: pathlib.Path) -> list[tuple[str, pathlib.Path, int]]:
    """Excel を見えるシートごとのブックに分ける（ほかのシートを隠す）。[(シート名, ファイル, 見込みのページ数)]

    部品（zip）のまま xl/workbook.xml だけを書き換える。openpyxl で読んで保存し直すと図形（システム化業務フローの図）が
    消え、撮った画像に図が写らなかった。"""
    import warnings

    from openpyxl import load_workbook
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = load_workbook(str(path))
    out = []
    with zipfile.ZipFile(path) as src:
        book = src.read("xl/workbook.xml").decode("utf-8")
        for i, ws in enumerate(wb.worksheets):
            if ws.sheet_state != "visible":
                continue
            p = tmp / f"{path.stem}__s{i + 1}.xlsx"
            with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
                for n in src.namelist():
                    z.writestr(n, only_sheet(book, i) if n == "xl/workbook.xml" else src.read(n))
            out.append((ws.title, p, expected_pages(ws)))
    return out


@pdf_guard.guard()
def check_pdf(pdf: pathlib.Path, rep: Rep, label: str, shots: pathlib.Path, expect_pages: int | None = None,
              first_only: bool = False) -> None:
    import pymupdf
    doc = pymupdf.open(str(pdf))
    n = doc.page_count
    if expect_pages is not None and n > expect_pages * 1.5 + 2:
        rep.fatal("D3", label, f"{n} ページになった（見込み {expect_pages} ページ）。横に何枚にも割れている見込み")
    empty, best, best_n = 0, 0, -1
    for i, page in enumerate(doc):
        rect = page.rect
        d = page.get_text("dict")
        out = 0
        chars = 0
        for b in d.get("blocks", []):
            for line in b.get("lines", []):
                for sp in line.get("spans", []):
                    t = sp.get("text", "").strip()
                    if not t:
                        continue
                    chars += len(t)
                    x0, y0, x1, y1 = sp["bbox"]
                    if x1 > rect.x1 + 2 or y1 > rect.y1 + 2 or x0 < rect.x0 - 2 or y0 < rect.y0 - 2:
                        out += 1
        if out:
            rep.fatal("D1", f"{label} {i + 1} ページ", f"文字が紙の外に出る（{out} か所）")
        drawings = len(page.get_drawings())
        if chars < 10 and not page.get_images() and drawings < 3 and n > 1:
            empty += 1
            if empty <= 3:
                rep.warn("D2", f"{label} {i + 1} ページ", "ほぼ空のページ")
        if drawings > best_n:
            best, best_n = i, drawings
    pages = [0] if first_only else sorted({0, best})
    for i in pages:
        if i >= n:
            continue
        png = shots / f"{rep.name.replace('/', '__')}__{label}__p{i + 1}.png"
        png = png.with_name(re.sub(r"[^\w.\-ぁ-んァ-ヶ一-龠ー]", "_", png.name))
        doc[i].get_pixmap(dpi=110).save(str(png))
        rep.shots.append(str(png))
    doc.close()


def _pdf_task(args: tuple) -> tuple[list[dict], list[str]]:
    """別のプロセスで 1 冊を撮る（--jobs）。(指摘, 撮った PNG)。"""
    path, root, kind, shots, office, engine = args
    rep = Rep(path, root)
    pdf_stage(path, kind, rep, shots, office, engine)
    return rep.issues, rep.shots


def pdf_stage(path: pathlib.Path, kind: str, rep: Rep, shots: pathlib.Path, office: str | None, engine: str = "libreoffice") -> None:
    """engine: office（本物の Office）か libreoffice（office は soffice のパス）。"""
    conv = (lambda src, out: office_pdf(src, out)) if engine == "office" else (lambda src, out: to_pdf(src, out, office))
    with tempfile.TemporaryDirectory(prefix="vc-") as t:
        tmp = pathlib.Path(t)
        if kind == "pptx" and engine == "office":
            check_pptx_office(path, rep)
        if kind == "xlsx":
            for name, p, pages in sheet_copies(path, tmp):
                pdf = conv(p, tmp)
                if pdf is None:
                    rep.fatal("D0", f"シート「{name}」", "PDF に変換できなかった（見ていないので合格にしない）")
                    continue
                check_pdf(pdf, rep, f"シート「{name}」", shots, expect_pages=pages, first_only=True)
        else:
            pdf = conv(path, tmp)
            if pdf is None:
                rep.fatal("D0", path.name, "PDF に変換できなかった（見ていないので合格にしない）")
                return
            check_pdf(pdf, rep, "文書", shots)
            if kind == "pptx":
                check_line_breaks(path, pdf, rep)
                check_layout(path, pdf, rep)


def check_line_breaks(pptx: pathlib.Path, pdf: pathlib.Path, rep: Rep) -> None:
    """P6〜P11: 描いた行から、語の途中の改行・短すぎる最後の行・行頭の禁則・横に長すぎる行・句読点の後の改行の漏れと、
    文末の「。」の漏れを見る（警告。優先度は templates/standards/check-levels.yaml の VC.P6〜VC.P11）。"""
    issues, _ = LB.check_deck(pptx, pdf)
    for it in issues:
        rep.warn(it["code"], f"スライド {it['slide']}「{it['shape']}」", it["msg"])


BAND_NAMES = ("詳細と注記", "フッタ", "ページ")   # 下の帯の図形（render_slides が付ける名前）


@pdf_guard.guard()
def layout_issues(pptx: pathlib.Path, pdf: pathlib.Path) -> list[tuple[str, int, str]]:
    """描いた PDF の字の位置で見る。[(記号, 枚, 文)]。
    P3: 本文・表の字が下の帯の上端より下か、紙の外に出る。P12: 字の行どうしが重なる（凡例が図に重なる等）。
    ファイルの上の大きさの見積もり（render_slides.check_pptx）では、描き手が行や図を伸ばした分が分からないので、描いた結果で確かめる。"""
    import pymupdf
    from pptx import Presentation
    squash = lambda s: re.sub(r"\s", "", s)  # noqa: E731
    out = []
    doc = pymupdf.open(str(pdf))
    for n, (slide, page) in enumerate(zip(Presentation(str(pptx)).slides, doc), 1):
        band = [s for s in slide.shapes if s.name in BAND_NAMES and s.has_text_frame]
        own = squash("".join(s.text_frame.text for s in band))
        limit = min((s.top / 12700 for s in band), default=page.rect.y1)
        lines = []
        for b in page.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                t = squash("".join(sp["text"] for sp in ln["spans"]))
                if t:
                    lines.append((pymupdf.Rect(ln["bbox"]), t))
        for r, t in lines:
            if r.y1 > limit + 2 and t not in own:
                out.append(("P3", n, f"下の帯に {r.y1 - limit:.0f}pt 届く: 「{t[:16]}」"))
            elif r.x1 > page.rect.x1 + 1 or r.y1 > page.rect.y1 + 1:
                out.append(("P3", n, f"紙の外に出る: 「{t[:16]}」"))
        for i, (a, ta) in enumerate(lines):
            for c, tc in lines[i + 1:]:
                x, y = min(a.x1, c.x1) - max(a.x0, c.x0), min(a.y1, c.y1) - max(a.y0, c.y0)
                if x > 3 and y > 0.35 * min(a.height, c.height):
                    out.append(("P12", n, f"字が重なる: 「{ta[:12]}」と「{tc[:12]}」"))
    doc.close()
    return out


def check_layout(pptx: pathlib.Path, pdf: pathlib.Path, rep: Rep) -> None:
    """P3（致命）・P12（警告）を 1 枚につき 1 件ずつ出す。"""
    seen = set()
    for code, n, msg in layout_issues(pptx, pdf):
        if (code, n) not in seen:
            seen.add((code, n))
            (rep.fatal if code == "P3" else rep.warn)(code, f"スライド {n}", msg)


# ---------------------------------------------------------------- HTML（Playwright）
HTML_JS = r"""
() => {
  const vw = window.innerWidth;
  const out = {hscroll: document.documentElement.scrollWidth > vw + 1, zero: [], same: [], tables: [], widest: -1};
  document.querySelectorAll('svg, img, canvas').forEach((e, i) => {
    if (e.closest('svg') && e.tagName.toLowerCase() !== 'svg') return;
    const r = e.getBoundingClientRect();
    const st = getComputedStyle(e);
    if (st.display === 'none' || st.visibility === 'hidden') return;
    if (r.width < 2 || r.height < 2) out.zero.push(`${e.tagName.toLowerCase()} ${i + 1} 番目`);
  });
  const rgb = s => (s.match(/[\d.]+/g) || []).map(Number);
  const bgOf = el => {
    while (el) {
      const c = getComputedStyle(el).backgroundColor;
      const v = rgb(c);
      if (v.length >= 3 && (v.length < 4 || v[3] > 0.5)) return v;
      el = el.parentElement;
    }
    return matchMedia('(prefers-color-scheme: dark)').matches ? [18, 18, 18] : [255, 255, 255];
  };
  const seen = new Set();
  document.querySelectorAll('body *').forEach(el => {
    if (out.same.length >= 5) return;
    const own = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (!own) return;
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return;
    const st = getComputedStyle(el);
    if (st.visibility === 'hidden' || +st.opacity === 0) return;
    const f = rgb(st.color), b = bgOf(el);
    const d = Math.abs(f[0] - b[0]) + Math.abs(f[1] - b[1]) + Math.abs(f[2] - b[2]);
    if (d < 30) {
      const t = el.textContent.trim().slice(0, 20);
      if (!seen.has(t)) { seen.add(t); out.same.push(`${el.tagName.toLowerCase()}「${t}」`); }
    }
  });
  const lum = c => { const a = c.slice(0, 3).map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); });
    return 0.2126 * a[0] + 0.7152 * a[1] + 0.0722 * a[2]; };
  out.contrast = [];
  const cseen = new Set();
  document.querySelectorAll('main *, nav *').forEach(el => {
    if (out.contrast.length >= 8) return;
    if (el.closest('svg')) return;
    const own = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (!own) return;
    const r = el.getBoundingClientRect(); if (r.width < 1 || r.height < 1) return;
    const st = getComputedStyle(el); if (st.visibility === 'hidden' || +st.opacity === 0) return;
    const f = rgb(st.color), b = bgOf(el);
    const L1 = lum(f), L2 = lum(b); const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
    if (ratio < 4.5) {
      const t = el.textContent.trim().slice(0, 16);
      const key = el.tagName + (el.className || '') + Math.round(ratio * 10);
      if (!cseen.has(key)) { cseen.add(key); out.contrast.push({ratio: Math.round(ratio * 100) / 100, what: `${el.tagName.toLowerCase()}「${t}」`}); }
    }
  });
  // 表の読みやすさ（入れ子の表は親の表に含めて見る）
  out.narrow = []; out.tallcell = []; out.nosticky = []; out.unlinked = [];
  const tops = [...document.querySelectorAll('main table')].filter(t => !t.parentElement.closest('table'));
  let mostRows = -1, mostCols = -1, nr = -1, nc = -1;
  tops.forEach((t, i) => {
    const recs = t.querySelectorAll(':scope > tbody > tr').length;
    const head = t.querySelector(':scope > thead > tr');
    const cols = head ? head.children.length : 0;
    if (recs > nr) { nr = recs; mostRows = i; }
    if (cols > nc) { nc = cols; mostCols = i; }
    const label = (t.closest('.table-wrap') || t).getAttribute('aria-label') || `表 ${i + 1}`;
    if (recs > 12 && head) {
      const th = head.querySelector('th');
      const vis = th && getComputedStyle(th).display !== 'none' && th.getBoundingClientRect().height > 2;
      if (vis && getComputedStyle(th).position !== 'sticky') out.nosticky.push(label);
    }
    let n1 = 0, n2 = 0;
    // セルの中身の高さで見る（行の高さは隣のセルで決まるため、セルの枠の高さでは見ない）。入れ子の表・図を持つセルは器なので除く
    t.querySelectorAll('td').forEach(td => {
      if (td.querySelector('table, svg, figure')) return;
      const r = td.getBoundingClientRect(); if (r.width < 1) return;
      const st = getComputedStyle(td);
      const fs = parseFloat(st.fontSize) || 14;
      const inner = r.width - parseFloat(st.paddingLeft) - parseFloat(st.paddingRight);
      const text = td.textContent.trim();
      const lh = parseFloat(st.lineHeight) || fs * 1.6;
      const rg = document.createRange(); rg.selectNodeContents(td);
      const ch = rg.getBoundingClientRect().height;
      if (text.length > 4 && inner / fs < 4 && ch > lh * 2.5 && n1 < 3) {
        n1++; out.narrow.push(`${label}: 「${text.slice(0, 12)}」の列が ${Math.round(inner / fs * 10) / 10} 文字幅`);
      }
      if (ch > window.innerHeight && n2 < 2) { n2++; out.tallcell.push(`${label}: 「${text.slice(0, 12)}」のセルの中身の高さ ${Math.round(ch)}px`); }
    });
  });
  out.mostRows = mostRows; out.mostCols = mostCols;
  // 定義のある ID（この頁のアンカー）がリンクになっていない
  const anchors = new Set([...document.querySelectorAll('[id^="id-"]')].map(e => e.id.slice(3)));
  const re = /__ID_LINK__/g;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);   // 題と位置づけは main の上（.page-top）にある。目次は下で除く
  const useen = new Set();
  while (walker.nextNode()) {
    const n = walker.currentNode, p = n.parentElement;
    if (!p || p.closest('a, svg, figure, caption, .sub-title, td.c-id, code, script, style, h1, h2, h3, .tbar, nav')) continue;
    for (const m of n.textContent.matchAll(re)) {
      if (p.closest(`[id="id-${m[1]}"]`)) continue;   // 定義の行の中で自分の ID を添えたもの（リンク先が自分）
      if (anchors.has(m[1]) && !useen.has(m[1]) && out.unlinked.length < 5) { useen.add(m[1]); out.unlinked.push(m[1]); }
    }
  }
  // 表の見出し・カードの見出し（data-label）・項目の見出し（dt）に YAML の項目名（英小文字の語）が出ている
  out.keyhead = [];
  const kre = /(?<![A-Za-z])[a-z][a-z_]{2,}(?![A-Za-z])/;
  const kseen = new Set();
  const heads = [...document.querySelectorAll('main th, main dt, .page-top dt')].map(e => e.textContent.trim())
    .concat([...document.querySelectorAll('main [data-label]')].map(e => e.getAttribute('data-label').trim()));
  for (const h of heads) {
    const m = h.match(kre);
    if (m && !kseen.has(h) && out.keyhead.length < 8) { kseen.add(h); out.keyhead.push(`「${h.slice(0, 20)}」`); }
  }
  let widest = 0;
  document.querySelectorAll('table').forEach((t, i) => {
    const r = t.getBoundingClientRect();
    if (r.width > widest) { widest = r.width; out.widest = i; }
    if (r.right <= vw + 1) return;
    let p = t.parentElement, ok = false;
    while (p && p !== document.body) {
      const ox = getComputedStyle(p).overflowX;
      if ((ox === 'auto' || ox === 'scroll') && p.getBoundingClientRect().right <= vw + 1) { ok = true; break; }
      p = p.parentElement;
    }
    if (!ok) out.tables.push(`表 ${i + 1}`);
  });
  return out;
}
""".replace("__ID_LINK__", id_shapes.LINK_RE.pattern)


def shot_table(page, loc, png: pathlib.Path, width: int) -> bool:
    """表の周り（上 80px から最大 1600px）を撮る。表が画面より大きくても撮れるように頁全体から切り出す。"""
    try:
        loc.scroll_into_view_if_needed()
        bb = loc.bounding_box()
        if not bb:
            return False
        y = max(0, bb["y"] - 80 + page.evaluate("scrollY"))
        page.screenshot(path=str(png), full_page=True, clip={"x": 0, "y": y, "width": width, "height": min(1600, bb["height"] + 120)})
        return True
    except Exception:   # 撮れないときは飛ばす（機械の検査は済んでいる）
        return False


def check_links(paths: list[tuple[pathlib.Path, Rep]]) -> None:
    """T4: HTML どうしのリンク（相対パスと #id-…）の先が在るか。ブラウザを使わずに全部の頁を見る。"""
    cache: dict[pathlib.Path, set[str]] = {}

    def anchors(p: pathlib.Path) -> set[str]:
        if p not in cache:
            cache[p] = set(re.findall(r'\bid="([^"]+)"', p.read_text(encoding="utf-8", errors="replace"))) if p.exists() else set()
        return cache[p]
    for path, rep in paths:
        text = path.read_text(encoding="utf-8", errors="replace")
        missing: dict[str, int] = {}
        for h in re.findall(r'\bhref="([^"]+)"', text):
            if re.match(r"[a-z]+:", h) or h.startswith("//"):
                continue
            target, _, frag = h.partition("#")
            tp = (path.parent / html_unescape(target)).resolve() if target else path.resolve()
            if target and not tp.exists():
                missing[f"ファイルが無い: {target}"] = missing.get(f"ファイルが無い: {target}", 0) + 1
            elif frag and tp.suffix == ".html" and html_unescape(frag) not in anchors(tp):
                key = f"アンカーが無い: {h}"
                missing[key] = missing.get(key, 0) + 1
        for k, n in list(missing.items())[:10]:
            rep.fatal("T4", "リンク", f"{k}（{n} 箇所）")
        if len(missing) > 10:
            rep.fatal("T4", "リンク", f"ほかに {len(missing) - 10} 種類のリンク切れ")


def html_unescape(s: str) -> str:
    import html as _h
    import urllib.parse as _u
    return _u.unquote(_h.unescape(s))


def html_stage(paths: list[tuple[pathlib.Path, Rep]], shots: pathlib.Path) -> str | None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return "playwright が無い（uv sync で入れ、uv run playwright install chromium を 1 回）"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            for path, rep in paths:
                base = re.sub(r"[^\w.\-ぁ-んァ-ヶ一-龠ー]", "_", rep.name.replace("/", "__"))
                for view, w, h, scheme in VIEWS:
                    page = browser.new_page(viewport={"width": w, "height": h}, color_scheme=scheme)
                    page.goto(path.resolve().as_uri())
                    page.wait_for_load_state("load")
                    res = page.evaluate(HTML_JS)
                    if res["hscroll"]:
                        rep.fatal("H1", view, "ページが横にスクロールする（はみ出しがある）")
                    for z in res["zero"]:
                        rep.fatal("H2", view, f"図の大きさが 0（{z}）")
                    for s in res["same"]:
                        rep.fatal("H3", view, f"文字と背景が同じ色で読めない: {s}")
                    for t in res["tables"]:
                        rep.fatal("H4", view, f"{t}が画面の外に出る（横スクロールの枠に入っていない）")
                    for c in res["contrast"]:
                        (rep.fatal if c["ratio"] < 3 else rep.warn)(
                            "H5", view, f"文字と背景の対比が {c['ratio']}:1（WCAG は 4.5:1 以上）: {c['what']}")
                    for t in res["narrow"]:
                        rep.fatal("T1", view, f"列が細すぎて折り返しが多い（1 行 4 文字未満）: {t}")
                    for t in res["tallcell"]:
                        rep.warn("T2", view, f"1 つのセルが画面の高さを超える: {t}")
                    if view.startswith("desktop"):
                        for t in res["nosticky"]:
                            rep.warn("T3", view, f"件数の多い表で見出しの行が固定されていない: {t}")
                    if view == "desktop-light":
                        for k in res.get("keyhead", []):
                            rep.fatal("T6", view, f"見出しに YAML の項目名が出ている（人が読む面に出さない）: {k}")
                        for rid in res["unlinked"]:
                            rep.warn("T5", view, f"定義のある ID {rid} が、リンクになっていない箇所がある")
                    png = shots / f"{base}__{view}__fold.png"
                    page.screenshot(path=str(png))
                    rep.shots.append(str(png))
                    if view in ("desktop-light", "mobile-light"):
                        tops = page.locator("main table:not(table table)")
                        for tag, idx in (("rows", res["mostRows"]), ("cols", res["mostCols"])):
                            if idx is None or idx < 0 or (tag == "cols" and idx == res["mostRows"]):
                                continue
                            png = shots / f"{base}__{view}__{tag}.png"
                            if shot_table(page, tops.nth(idx), png, w):
                                rep.shots.append(str(png))
                    page.close()
            browser.close()
    except Exception as e:   # Chromium が無い等
        return f"HTML を撮れなかった: {str(e).splitlines()[0][:200]}（uv run playwright install chromium）"
    return None


# ---------------------------------------------------------------- 全体
def targets(root: pathlib.Path, files: list[str] | None, kinds: list[str] | None = None,
            shard: tuple[int, int] | None = None) -> list[pathlib.Path]:
    """見るファイル。kinds（KINDS の値）があれば、その形式だけにする。
    shard=(i, n) があれば、絞った後を名前の並びで n 個に 1 つずつ配った i 番目にする（近い名前の重い文書が 1 つの組に寄らない）。"""
    items = files or [DEFAULT_DIR]
    out = []
    for f in items:
        p = pathlib.Path(f)
        p = p if p.is_absolute() else root / p
        if p.is_dir():
            # 名前が _ で始まるフォルダ（人が直した文書の置き場所 _incoming/ など）は生成物ではないので見ない
            out += sorted(x for x in p.rglob("*") if x.suffix.lower() in KINDS and not x.name.startswith("~$")
                          and not any(s.startswith("_") for s in x.relative_to(p).parts[:-1]))
        elif p.exists() and p.suffix.lower() in KINDS:
            out.append(p)
    out = [x for x in out if not kinds or KINDS[x.suffix.lower()] in kinds]
    return sorted(out)[shard[0] - 1::shard[1]] if shard else out


def select_changed(changed: list[str]) -> tuple[list[str] | None, str]:
    """変わったファイルの一覧（リポジトリの根からのパス）→ (見るファイル, 理由)。見るファイルが None なら全部。
    見る側の道具・templates・workflow が変わっていれば全部。そうでなければ deliverables/ の文書（KINDS）だけ（_ で始まるフォルダは除く）。"""
    import fnmatch
    full = sorted({c for c in changed for pat in FULL_WHEN if fnmatch.fnmatch(c, pat)})
    if full:
        return None, "見る側の道具・templates・workflow が変わったので全部を見る: " + "・".join(full[:5]) + (f" ほか {len(full) - 5} 件" if len(full) > 5 else "")
    pre = DEFAULT_DIR + "/"
    files = sorted(c for c in changed if c.startswith(pre) and pathlib.PurePosixPath(c).suffix.lower() in KINDS
                   and not pathlib.PurePosixPath(c).name.startswith("~$")
                   and not any(x.startswith("_") for x in pathlib.PurePosixPath(c[len(pre):]).parts[:-1]))
    return files, f"変わった文書だけを見る: {len(files)} 件"


def changed_files(root: pathlib.Path, base: str) -> list[str]:
    """base と HEAD のあいだで変わったファイル（消したものを除く）。base...HEAD（分かれた所から）で比べる。"""
    r = subprocess.run(["git", "-C", str(root), "diff", "--name-only", "--diff-filter=d", "-z", f"{base}...HEAD"],
                       capture_output=True, text=True, encoding="utf-8", check=False)
    if r.returncode != 0:
        raise SystemExit(f"visual_check: 変わったファイルを出せない（git diff {base}...HEAD）: {r.stderr.strip()[:300]}")
    return [x for x in r.stdout.split("\0") if x]


def run(root: pathlib.Path, files: list[str] | None, out: pathlib.Path, pdf: bool = True, html: bool = True, engine: str = "libreoffice",
        kinds: list[str] | None = None, shard: tuple[int, int] | None = None, jobs: int = 1, require_shots: bool = False) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    fonts = jp_fonts()
    office = soffice() if pdf else None
    report = {"generated": dt.datetime.now().isoformat(timespec="seconds"), "fonts_ja": fonts,
              "soffice": office, "engine": engine, "notes": [], "files": []}
    engines: dict = {}
    paths = targets(root, files, kinds, shard)
    reps = []
    htmls = []
    for p in paths:
        kind = KINDS[p.suffix.lower()]
        rep = Rep(p, root)
        reps.append((p, kind, rep))
        try:
            if kind == "docx":
                check_docx(p, rep)
            elif kind == "xlsx":
                check_xlsx(p, rep)
            elif kind == "pptx":
                check_pptx(p, rep)
        except Exception as e:   # 壊れたファイルは致命として出す
            rep.fatal("F1", p.name, f"開けない: {e}")
        if kind == "html":
            htmls.append((p, rep))
    shoot = fonts > 0
    if not shoot:
        report["notes"].append("日本語のフォントが 0 件。撮影すると文字が豆腐（□）になり、見た目を確かめたことにならないので撮らなかった"
                               "（Ubuntu: sudo apt-get install -y fonts-noto-cjk）")
    if htmls:
        check_links(htmls)
    if shoot and html and htmls:
        err = html_stage(htmls, out)
        if err:
            report["notes"].append(err)
    if shoot and pdf:
        skipped, todo = [], []
        for p, kind, rep in reps:
            if kind not in ("docx", "xlsx", "pptx"):
                continue
            eng = engine_for(kind, engine, office)
            engines[rep.name] = eng
            if eng is None:
                skipped.append(kind)
                continue
            todo.append((p, kind, rep, eng))
        # 本物の Office は 1 つの窓口を順に使うので並べない。LibreOffice は変換ごとに別の profile なので並べられる
        if jobs > 1 and len(todo) > 1 and all(t[3] == "libreoffice" for t in todo):
            with concurrent.futures.ProcessPoolExecutor(max_workers=jobs) as pool:
                got = pool.map(_pdf_task, [(p, root, kind, out, office, eng) for p, kind, _, eng in todo])
                for (_, _, rep, _), (issues, shots) in zip(todo, got):
                    rep.issues += issues
                    rep.shots += shots
        else:
            for p, kind, rep, eng in todo:
                pdf_stage(p, kind, rep, out, office, eng)
        if skipped and engine == "office":
            report["notes"].append("Windows の Office が無いので、本物の Office で PDF にする検査はしていない（--engine auto か libreoffice を使う）"
                                   f"（{'・'.join(sorted(set(office_ready(k)[1] for k in set(skipped))))}）")
        elif skipped:
            report["notes"].append("LibreOffice（soffice）が無いので、Word・Excel・PowerPoint を PDF にして撮る検査はしていない"
                                   "（本物の Office で撮るなら --engine office。Ubuntu: sudo apt-get install -y libreoffice-writer libreoffice-calc libreoffice-impress）")
    if require_shots:
        for p, kind, rep in reps:
            wanted = html if kind == "html" else pdf
            if wanted and not rep.shots and not any(i["code"] in ("D0", "F1") for i in rep.issues):
                rep.fatal("D0", p.name, "撮影が 0 枚（撮る対象なのに撮れていない。下の注意を見る）")
    mid, missing = (sum(rep.loose_breaks[i] for _, _, rep in reps) for i in (0, 1))
    if mid or missing:
        report["notes"].append(f"Excel の表の中の文の改行（件数を出すだけ。直すのは見本を出してから）: "
                               f"語の途中の改行 {mid} 升・「。」の後の改行なし {missing} 升")
    for p, kind, rep in reps:
        report["files"].append({"file": rep.name, "kind": kind, "engine": engines.get(rep.name), "issues": rep.issues, "shots": rep.shots})
    report["summary"] = {
        "files": len(reps),
        "fatal": sum(1 for _, _, r in reps for i in r.issues if i["level"] == "fatal"),
        "warn": sum(1 for _, _, r in reps for i in r.issues if i["level"] == "warn"),
        "shots": sum(len(r.shots) for _, _, r in reps),
    }
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


# CI の組: (名前, 形式, 名前の並びで分けた I/N, LibreOffice が要るか)
GROUPS = (("xlsx-1", ("xlsx",), (1, 2), True), ("xlsx-2", ("xlsx",), (2, 2), True),
          ("pptx", ("pptx", "docx"), (1, 1), True), ("html", ("html",), (1, 1), False))


def plan(root: pathlib.Path, files: list[str] | None) -> list[dict]:
    """当たる文書がある組だけ（workflow の matrix の include）。"""
    out = []
    for group, kinds, shard, office in GROUPS:
        n = len(targets(root, files, list(kinds), shard)) if files != [] else 0
        if n:
            out.append({"group": group, "kinds": " ".join(kinds), "shard": f"{shard[0]}/{shard[1]}", "office": office, "files": n})
    return out


def shard_of(value: str) -> tuple[int, int]:
    m = re.fullmatch(r"(\d+)/(\d+)", value)
    if not m or not 1 <= int(m[1]) <= int(m[2]):
        raise argparse.ArgumentTypeError(f"I/N の形（1 <= I <= N）で指定する: {value}")
    return int(m[1]), int(m[2])


KIND_LABELS = {"list": "一覧", "text": "項目と文章", "none": "線の無い値"}


def print_tables(files: list[pathlib.Path]) -> None:
    """Excel の表を種類に見分けた結果を、冊・シート・範囲ごとに 1 行ずつ出す（タブ区切り）。"""
    from openpyxl import load_workbook
    print("\t".join(("ブック", "シート", "範囲", "見える列", "種類", "先頭の行", "種類どおりでない所")))
    for p in files:
        for ws in load_workbook(p).worksheets:
            if ws.sheet_state != "visible":
                continue
            for b in L.table_blocks(ws, p.name):
                print("\t".join((p.name, ws.title, b["range"], str(b["cols"]), KIND_LABELS[b["kind"]], "｜".join(b["heads"][:6]), str(len(b["gaps"])))))


def main() -> int:
    ap = argparse.ArgumentParser(description="人が読む文書の見た目の崩れを撮影と機械の検査で見つける")
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--files", nargs="*", help="見るファイルかディレクトリ（既定: deliverables）")
    ap.add_argument("--out", help="出力先（既定: .claude/state/visual/{日時}）")
    ap.add_argument("--kind", nargs="+", choices=sorted(set(KINDS.values())), help="この形式の文書だけを見る（絞り込みの後に掛ける）")
    ap.add_argument("--shard", type=shard_of, metavar="I/N", help="絞った後の文書を名前の並びで N 個に分けた I 番目だけを見る")
    ap.add_argument("--no-pdf", action="store_true", help="PDF にして撮る検査をしない")
    ap.add_argument("--engine", choices=["auto", "office", "libreoffice"], default="libreoffice",
                    help="PDF にする描き手（既定 libreoffice）。office: 本物の Office。auto: 手元に Windows の Office があれば office")
    ap.add_argument("--no-html", action="store_true", help="HTML を撮らない")
    ap.add_argument("--changed-from", metavar="REF", help="REF と HEAD のあいだで変わった deliverables の文書だけを見る（見る側の道具が変われば全部）")
    ap.add_argument("--all", action="store_true", help="--changed-from があっても絞らずに全部を見る")
    ap.add_argument("--plan", action="store_true", help="撮らずに、当たる文書がある CI の組を 1 行の JSON で出す")
    ap.add_argument("--jobs", type=int, default=1, help="PDF にして撮る検査を並べる数（LibreOffice のとき。既定 1）")
    ap.add_argument("--require-shots", action="store_true", help="撮る対象の文書が 1 枚も撮れなければ落とす（CI。描く道具が入っていないのを合格にしない）")
    ap.add_argument("--tables", action="store_true", help="撮らずに、Excel の表を種類（一覧／項目と文章）に見分けた結果の一覧を出す（--files で絞る）")
    a = ap.parse_args()
    root = pathlib.Path(a.root)
    out = pathlib.Path(a.out) if a.out else root / STATE / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    files = a.files
    if a.changed_from and not a.all and not files:
        files, why = select_changed(changed_files(root, a.changed_from))
        print(f"visual_check: {a.changed_from} からの差 — {why}", file=sys.stderr if a.plan else sys.stdout, flush=True)
        if files == [] and not a.plan:
            print(f"visual_check: 0 ファイル（{a.changed_from} から変わった deliverables の文書が無い）")
            return 0
    if a.plan:
        print(json.dumps({"include": plan(root, files)}, ensure_ascii=False))
        return 0
    if a.tables:
        print_tables(targets(root, files, ["xlsx"]))
        return 0
    rep = run(root, files, out, pdf=not a.no_pdf, html=not a.no_html, engine=a.engine, kinds=a.kind, shard=a.shard, jobs=a.jobs,
              require_shots=a.require_shots)
    if rep["fonts_ja"] == 0 and not a.no_html:
        print("visual_check: 日本語のフォントが 0 件。豆腐の画像で通ったと誤認しないため止める（sudo apt-get install -y fonts-noto-cjk）")
        return 2
    for f in rep["files"]:
        for i in f["issues"]:
            mark = "致命" if i["level"] == "fatal" else "警告"
            print(f"{mark} {i['code']} {f['file']} {i['where']}: {i['msg']}")
    for n in rep["notes"]:
        print(f"注意: {n}")
    s = rep["summary"]
    used = sorted({f["engine"] for f in rep["files"] if f.get("engine")})
    print(f"visual_check: {s['files']} ファイル・致命 {s['fatal']} 件・警告 {s['warn']} 件・撮影 {s['shots']} 枚"
          f"（PDF の描き手: {'・'.join(used) or 'なし'}）→ {out}")
    return 1 if s["fatal"] else 0


if __name__ == "__main__":
    sys.exit(main())
