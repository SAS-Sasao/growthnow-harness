"""flow_sheet — 業務要件定義書（DOC-R01）の Excel: 業務一覧と全体業務フロー（縦）。

業務フローの図（HTML・スライド）は業務ごとに横に流れる。全部の業務を 1 枚で上から下へ俯瞰する補足として、
Excel に次の 2 つのシートを作る。中身は diagrams.flow_model（図と同じ手順・担当・分岐）から作り、新しい事実は足さない。

- 業務一覧: 1 行 = 1 業務。名前が主で、ID は右の細い列
- 全体業務フロー: 1 行 = 1 手順。業務を時間の順（next_process の順、無ければ order と processes の順）に上から並べ、
  担当ごとの列（社外 → 社内 → システム → 外部 → 未定）のセルに手順の名前（label、無ければ全文）を置く。
  開始・終了・判断は記号（▶ 開始・■ 終了・◇ 判断）。右に「手段」「次へ／分岐の行き先」。
  使う手順が少ない人は「その他の社内／社外」、システムは「新しいシステム」「ほかのシステム」の列にまとめ、箱に呼び名を添える。
  未決が残る手順には［未決］の札（問合せの ID は出さない。問合せは文書の未決の章で見る）

体裁は templates/style.yaml（doc_style）。業務一覧は A3 横、全体業務フローは A3 縦（幅 1 ページ・見出しの行を各ページに出す）。

使い方（render.py から呼ぶ）:
  flow_sheet.build(data, path, today) -> list[str]（警告。空なら作れた）
"""
from __future__ import annotations

import pathlib

import diagrams as DG
import doc_layout as DL
import doc_style as ST
import naming

SYM = {"start": "▶", "end": "■", "decision": "◇"}


def process_order(data: dict) -> list[dict]:
    """業務の並び: order があればその順、無ければ processes の順。next_process があれば、つながりを辿る順にする。"""
    bps = [b for b in DG._items(data.get("business-requirements"), "processes") if b.get("id")]
    pos = {str(b["id"]): i for i, b in enumerate(bps)}

    def okey(b: dict) -> tuple:
        o = b.get("order")
        return (0, float(o), pos[str(b["id"])]) if isinstance(o, (int, float)) else (1, 0.0, pos[str(b["id"])])

    bps = sorted(bps, key=okey)
    by_id = {str(b["id"]): b for b in bps}
    nexts = {str(b["id"]): [DG.norm(x) for x in DG._as_list(b.get("next_process")) if DG.norm(x) in by_id] for b in bps}
    incoming = {t for ts in nexts.values() for t in ts}
    out: list[dict] = []
    seen: set[str] = set()

    def walk(i: str) -> None:
        if i in seen:
            return
        seen.add(i)
        out.append(by_id[i])
        for t in nexts[i]:
            walk(t)

    for b in bps:   # つながりの先頭（誰からも指されない業務）から辿る
        if str(b["id"]) not in incoming:
            walk(str(b["id"]))
    for b in bps:   # 輪になっていて辿れなかった業務
        walk(str(b["id"]))
    return out


def _models(data: dict) -> list[tuple[dict, dict | None, list[dict]]]:
    res = []
    for bp in process_order(data):
        m = DG.flow_model(data, str(bp["id"]))
        rows = DG.flow_table(data, str(bp["id"])) if m else []
        res.append((bp, m, rows))
    return res


def _undecided(n: dict, row: dict | None) -> list[str]:
    out = []
    if n["lane"] and n["lane"]["type"] == "tbd" and not n["synth"]:
        out.append("担当が未定")
    if n.get("unknown"):
        out.append("記載が無い")
    if row:
        out += [str(x) for x in row.get("inquiry") or []]
    return out


def _cell_text(n: dict) -> str:
    t = n["text"]
    if n["kind"] == "end" and not t.startswith("終了"):
        t = f"終了: {t}"
    return f"{SYM[n['kind']]} {t}" if n["kind"] in SYM else t


def build(data: dict, path: pathlib.Path, today: str = "", lay: dict | None = None) -> list[str]:
    """業務一覧と全体業務フローの 2 シートの xlsx を作る。processes が無ければ作らず、理由を返す。"""
    import render_forms
    from openpyxl import Workbook
    DG.set_people(data)   # 人は呼び名で出す（ID は出さない）
    models = _models(data)
    if not models:
        return ["全体業務フロー: 業務要件に業務の一覧が無い（Excel を作らなかった）"]
    wb = Workbook()
    ST.excel_workbook(wb)
    list_sheet(wb.active, models)
    flow_sheet(wb.create_sheet("全体業務フロー"), models, lay, data)
    render_forms.source_sheet(wb, "本表は業務要件定義書の業務の一覧（手順の流れ・業務の区分・業務のつながり）と、ステークホルダー・"
                                  "全体の構成から作った。業務フローの図と同じ手順を使う。",
                              {"date": today})
    for ws in wb.worksheets[:2]:   # 説明の文の ID を日本語に（人は呼び名・機能は名前・問合せの参照は文から消す）
        keep = {h.column for h in ws[1] if h.value in ("ID", "未決・問合せ")}   # ID と参照の列はそのまま
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.column not in keep:
                    c.value = DG.reader(c.value)
    render_forms.finish_book(wb, lay or {})
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    wb.save(path)
    render_forms.fix_zip(path, render_forms.stamp(today))
    return []


# ---------------------------------------------------------------- 業務一覧
LIST_COLS = [("業務", 22), ("業務の区分", 36), ("きっかけ", 50), ("終わり", 50), ("主な担当", 36), ("手順の数", 7),
             ("分岐の数", 7), ("未決の数", 7), ("次の業務", 26), ("ID", 8)]   # 横に長くてよい。文の列を広くして行を縦に伸ばさない


def list_sheet(ws, models: list) -> None:
    from openpyxl.utils import get_column_letter
    ws.title = "業務一覧"
    for j, (h, w) in enumerate(LIST_COLS, 1):
        ws.cell(row=1, column=j, value=h)
        ws.column_dimensions[get_column_letter(j)].width = w
    names = {str(bp["id"]): DG.label_of(bp, "name") for bp, _, _ in models}
    r = 2
    for bp, m, rows in models:
        steps = [n for n in (m["nodes"] if m else []) if not n["synth"]]
        by_no = {x["no"]: x for x in rows}
        cnt: dict[str, int] = {}
        for n in steps:
            if n["lane"] and n["kind"] not in ("start", "end"):
                cnt[n["lane"]["role"]] = cnt.get(n["lane"]["role"], 0) + 1
        main = "・".join(k for k, _ in sorted(cnt.items(), key=lambda kv: -kv[1])[:3])
        ends = [n["text"] for n in (m["nodes"] if m else []) if n["kind"] == "end"]
        nxt = [names.get(DG.norm(x), DG.norm(x)) for x in DG._as_list(bp.get("next_process"))]
        und = sum(1 for n in steps if _undecided(n, by_no.get(n["no"])))
        vals = [DG.label_of(bp, "name"), "→".join(m["phases"]) if m and m["phases"] else "（記載が無い）",
                (m["trigger"] if m and m["trigger"] else "（記載が無い）"),
                "／".join(e for e in ends if not e.endswith("（結果不明）")) or "（記載が無い）",
                main or "—", len([n for n in steps if n["kind"] not in ("start", "end")]),
                sum(1 for n in steps if n["kind"] == "decision"), und,
                "・".join(nxt) or "（記載が無い）", str(bp["id"])]
        for j, v in enumerate(vals, 1):
            ws.cell(row=r, column=j, value=v)
        r += 1
    last = r - 1
    ST.excel_table(ws, 1, 1, last, len(LIST_COLS))
    _small_gray(ws.cell(row=1, column=len(LIST_COLS)))
    for rr in range(2, last + 1):
        _small_gray(ws.cell(row=rr, column=len(LIST_COLS)))
        _font(ws.cell(row=rr, column=1), b=True)
    DL.fit_rows(ws, 1, last)
    nc = ws.cell(row=last + 2, column=1, value="名前が主で、ID は右の列。手順の並びと担当は「全体業務フロー」のシート、"
                                               "手順ごとの詳細は業務要件定義書の手順の表にある。")
    ST.excel_note(nc)
    ws.merge_cells(start_row=last + 2, end_row=last + 2, start_column=1, end_column=len(LIST_COLS))
    ws.row_dimensions[last + 2].height = DL.row_height_pt(2, ST.pt("note", "excel"))
    DL.print_setup(ws, (1, 1), {"paper": "A3", "orientation": "landscape", "fit_width": True}, freeze="B2")   # 横に長い表


def _font(cell, **kw) -> None:
    from copy import copy
    f = copy(cell.font)
    for k, v in kw.items():
        setattr(f, k, v)
    cell.font = f


def _small_gray(cell) -> None:
    from openpyxl.styles import Font
    f = cell.font
    cell.font = Font(name=f.name, sz=max(ST.pt("note", "excel"), 8), color=ST.color("gray"), bold=False)


# ---------------------------------------------------------------- 全体業務フロー（縦）
MAX_LANES = 8          # 人とシステムの列の数の上限（目安）
MIN_PT = 9.0           # 印刷で縮めても保つ字の大きさ
LANE_W, FIXED_W = 13, {1: 12, 2: 10, "means": 22, "next": 16}   # 手段は機能の名前が入るので広め
OTHER = {"user_ext": ("@other_ext", "その他の社外"), "user": ("@other_in", "その他の社内")}
SYS_COL = {"system": ("@sys", "新しいシステム"), "external": ("@ext", "ほかのシステム")}
DONE = {"回答済", "反映済", "決定済", "取り下げ", "解消済", "完了"}


def _usage(models: list) -> tuple[dict, dict]:
    """担当（レーン）ごとの使う手順の数と、レーンの中身。"""
    use: dict[str, int] = {}
    lanes: dict[str, dict] = {}
    for _, m, _ in models:
        for n in (m["nodes"] if m else []):
            if n["lane"]:
                k = n["lane"]["key"]
                lanes.setdefault(k, n["lane"])
                use[k] = use.get(k, 0) + 1
            for e in n["ext"]:
                lanes.setdefault(e, {"key": e, "type": "external", "org": "外部のシステム", "role": e, "ref": None})
                use[e] = use.get(e, 0) + 1
    return use, lanes


def _group(use: dict, lanes: dict, few: int) -> tuple[dict, dict]:
    """レーン → 列。使う手順が few 以下の人は「その他の社内／社外」に、システムは「新しい」と「ほか」の 2 列にまとめる。
    まとめた先が 1 人だけなら、その人の列のまま（「その他」にしない）。"""
    col: dict[str, str] = {}
    for k, ln in lanes.items():
        t = ln["type"]
        if t in SYS_COL:
            col[k] = SYS_COL[t][0]
        elif t in OTHER and use.get(k, 0) <= few:
            col[k] = OTHER[t][0]
        else:
            col[k] = k
    for key, _ in OTHER.values():
        mem = [k for k, c in col.items() if c == key]
        if len(mem) == 1:
            col[mem[0]] = mem[0]
    rank = {"@other_ext": 0, "@other_in": 1, "@sys": 2, "@ext": 3}
    heads: dict[str, dict] = {}
    for k in sorted(lanes, key=lambda k: (DG.LANE_ORDER[lanes[k]["type"]], -use.get(k, 0), list(lanes).index(k))):
        c = col[k]
        h = heads.setdefault(c, {"key": c, "members": [], "type": lanes[k]["type"]})
        h["members"].append(k)
    for c, h in heads.items():
        if c in rank:
            h["title"] = {**{v[0]: v[1] for v in OTHER.values()}, **{v[0]: v[1] for v in SYS_COL.values()}}[c]
            h["box"] = c in ("@other_ext", "@other_in", "@ext") or len(h["members"]) > 1   # 箱に呼び名・名前を添える列
            h["sub"] = "箱に呼び名" if h["box"] else ""
        else:
            ln = lanes[c]
            h["title"], h["box"] = ln["role"], False
            h["sub"] = DG.norm(ln.get("org")) if DG.norm(ln.get("org")) != DG.norm(ln.get("role")) else ""
    order = sorted(heads, key=lambda c: (DG.LANE_ORDER[heads[c]["type"]], c in rank, list(heads).index(c)))
    return col, {c: heads[c] for c in order}


def _plan(models: list) -> tuple[dict, dict, dict]:
    """列の数が MAX_LANES 以内で、A3 縦の幅 1 ページに縮めても MIN_PT を保つところまで、人の列をまとめる。"""
    use, lanes = _usage(models)
    printable = 842 - 1.4 * 72
    fixed = sum(FIXED_W.values())
    few = 2
    while True:
        col, heads = _group(use, lanes, few)
        width = (fixed + LANE_W * len(heads)) * DL.UNIT_PT
        scale = min(1.0, printable / width)
        if (len(heads) <= MAX_LANES and ST.pt("table", "excel") * scale >= MIN_PT) or few > max(use.values() or [0]):
            return col, heads, lanes
        few += 1


def _status_index(data: dict) -> dict[str, str]:
    """問合せ・論点の ID → 状態（回答済・決定済 など）。"""
    out: dict[str, str] = {}
    stack = list((data or {}).values())
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            if isinstance(x.get("id"), str) and x.get("status") is not None:
                out.setdefault(x["id"], str(x["status"]))
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)
    return out


def _open_reasons(n: dict, row: dict | None, status: dict, in_tbd_col: bool) -> list[str]:
    """手順に残る未決（担当が未定・記載が無い・答えの出ていない問合せ）。ID は返さない。"""
    out = []
    if n["lane"] and n["lane"]["type"] == "tbd" and not n["synth"] and not in_tbd_col:
        out.append("担当が未定")
    if n.get("unknown"):
        out.append("記載が無い")
    if row and any(i in status and naming.sumi(status[i]) not in DONE for i in (row.get("inquiry") or [])):
        out.append("問合せの答えが未着")
    return out


def _means(n: dict, fn_short: dict) -> str:
    """手段（「画面 受注入力」）。機能は短い名前（label）で。"""
    m = n.get("means")
    if not m:
        return ""
    fns = [fn_short.get(f, f) for f in (n.get("fn") or [])]
    return DG.means_name(m) + (" " + "・".join(fns) if fns else "")


def flow_sheet(ws, models: list, lay: dict | None = None, data: dict | None = None) -> None:
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    from openpyxl.cell.text import InlineFont
    from openpyxl.styles import Alignment, Border, PatternFill, Side
    from openpyxl.utils import get_column_letter
    col_of, heads, lanes = _plan(models)
    status = _status_index(data or {})
    fn_short = {str(f.get("id")): DG.label_of(f, "name")
                for f in DG._items((data or {}).get("functional-requirements"))}
    lcol = {c: 3 + i for i, c in enumerate(heads)}
    c_means, c_next = 3 + len(heads), 4 + len(heads)
    last_col = c_next
    for c, h in {1: "業務", 2: "業務の区分", c_means: "手段", c_next: "次へ／分岐の行き先"}.items():
        ws.cell(row=1, column=c, value=h)
    sz, small = ST.pt("table", "excel"), max(MIN_PT, ST.pt("table", "excel") - 1)

    def ifont(**kw):
        return InlineFont(rFont=ST.font(), **kw)

    def rich(main: str, bold: bool, sub: str, und: bool, gray: bool = False):
        blocks = []
        if und:
            blocks.append(TextBlock(ifont(sz=small, b=True, color=ST.color("warn")), "［未決］"))
        blocks.append(TextBlock(ifont(sz=sz, b=bold, color=ST.color("gray" if gray else "ink")), DG.reader(main)))
        if sub:
            blocks.append(TextBlock(ifont(sz=small, color=ST.color("gray")), "\n" + sub))
        return CellRichText(*blocks)

    names = {str(bp["id"]): DG.label_of(bp, "name") for bp, _, _ in models}
    r = 2
    bp_rows: list[tuple[int, int]] = []
    phase_runs: list[tuple[int, int, str]] = []
    marks: dict[tuple[int, int], str] = {}
    for bp, m, rows in models:
        r0 = r
        if not m or not m["nodes"]:
            ws.cell(row=r, column=1, value=DG.label_of(bp, "name"))
            ws.cell(row=r, column=2, value="—")
            ws.cell(row=r, column=c_next, value=rich("手順の記載が無い", False, "", True))
            marks[(r, c_next)] = "und"
            bp_rows.append((r, r))
            r += 1
            continue
        nodes = m["nodes"]
        by_key = {n["key"]: n for n in nodes}
        by_no = {x["no"]: x for x in rows}
        idx = {n["key"]: i for i, n in enumerate(nodes)}
        cur, start = None, r
        for i, n in enumerate(nodes):
            ph = n["phase_name"] if m["phases"] else "（記載が無い）"
            if ph != cur:
                if cur is not None:
                    phase_runs.append((start, r - 1, cur))
                cur, start = ph, r
            ws.cell(row=r, column=1, value=DG.label_of(bp, "name"))
            cells: dict[int, list] = {}   # 列 → [(文, 太字, 呼び名, 灰色)]
            if n["lane"]:
                k = n["lane"]["key"]
                h = heads[col_of[k]]
                cells.setdefault(lcol[col_of[k]], []).append(
                    (_cell_text(n), n["kind"] in ("start", "end", "decision"), lanes[k]["role"] if h["box"] else "", False))
            for e in n["ext"]:
                h = heads[col_of[e]]
                cells.setdefault(lcol[col_of[e]], []).append(("↔ やり取り", False, lanes[e]["role"] if h["box"] else "", True))
            und = _open_reasons(n, by_no.get(n["no"]), status, bool(n["lane"]) and heads[col_of[n["lane"]["key"]]]["type"] == "tbd")
            for cc, parts in cells.items():
                main = "／".join(p[0] for p in parts)
                sub = "・".join(dict.fromkeys(p[2] for p in parts if p[2]))
                own = n["lane"] and cc == lcol[col_of[n["lane"]["key"]]]
                ws.cell(row=r, column=cc, value=rich(main, any(p[1] for p in parts), sub, bool(und) and bool(own),
                                                     gray=all(p[3] for p in parts)))
                marks[(r, cc)] = n["kind"] if own else "ext"
                if own and und:
                    marks[(r, cc)] = "und:" + n["kind"]
            ws.cell(row=r, column=c_means, value=_means(n, fn_short) or None)
            outs = [e for e in m["edges"] if e["a"] == n["key"]]
            nx = []
            for e in outs:
                t = by_key[e["b"]]
                if e["when"] or len(outs) > 1 or idx[t["key"]] != i + 1:
                    nx.append((f"{e['when']} → " if e["when"] else "→ ") + t["text"])
            if i == len(nodes) - 1:   # 業務の最後の行に次の業務
                nb = [names.get(DG.norm(x), DG.norm(x)) for x in DG._as_list(bp.get("next_process"))]
                if nb:
                    nx.append("次の業務へ: " + "・".join(nb))
            ws.cell(row=r, column=c_next, value="\n".join(nx) or None)
            r += 1
        phase_runs.append((start, r - 1, cur))
        bp_rows.append((r0, r - 1))
    last = r - 1
    ST.excel_table(ws, 1, 1, last, last_col, kind="flow")
    # 担当の見出し: 呼び名（太字）の下に小さく灰色で組織（ID は出さない）
    _, hf = ST.excel_fonts()
    for c, h in heads.items():
        cell = ws.cell(row=1, column=lcol[c])
        blocks = [TextBlock(ifont(sz=hf.sz, b=True, color=ST.color("ink")), h["title"])]
        if h["sub"]:
            blocks.append(TextBlock(ifont(sz=small, color=ST.color("gray")), "\n" + h["sub"]))
        cell.value = CellRichText(*blocks)
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    # 業務・業務の区分は結合して帯にする
    band = PatternFill("solid", fgColor=ST.color("indigo_light"))
    for a, b in bp_rows:
        c = ws.cell(row=a, column=1)
        if b > a:
            ws.merge_cells(start_row=a, end_row=b, start_column=1, end_column=1)
        c.fill = band
        _font(c, b=True)
        c.alignment = Alignment(wrap_text=True, vertical="top")
    for a, b, ph in phase_runs:
        c = ws.cell(row=a, column=2, value=ph)
        if b > a:
            ws.merge_cells(start_row=a, end_row=b, start_column=2, end_column=2)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ST.excel_body(c)
    ST.excel_lines(ws, 1, 1, last, last_col, "flow")   # 帯の体裁を当てた後で、線を業務フローの引き方に戻す
    # 手順のセル: 判断は網、未決の手順と未定の担当の列は未決の枠
    wside = Side(style="dashed", color=ST.color("warn"))
    tbd_cols = {lcol[c] for c, h in heads.items() if h["type"] == "tbd"}
    for (rr, cc), kind in marks.items():
        cell = ws.cell(row=rr, column=cc)
        cell.alignment = Alignment(wrap_text=True, vertical="top", horizontal="left")
        if kind.endswith("decision"):
            cell.fill = PatternFill("solid", fgColor=ST.color("indigo_light"))
        if kind.startswith("und") or (cc in tbd_cols and kind != "ext"):
            cell.border = Border(left=wside, right=wside, top=wside, bottom=wside)
    # 業務の境目は太い横線
    thick = Side(style="medium", color=ST.color("ink"))
    for a, _ in bp_rows[1:]:
        for cc in range(1, last_col + 1):
            cell = ws.cell(row=a, column=cc)
            cell.border = Border(top=thick, bottom=cell.border.bottom, left=cell.border.left, right=cell.border.right)
    for c, w in {1: FIXED_W[1], 2: FIXED_W[2], c_means: FIXED_W["means"], c_next: FIXED_W["next"]}.items():
        ws.column_dimensions[get_column_letter(c)].width = w
    for c in heads:
        ws.column_dimensions[get_column_letter(lcol[c])].width = LANE_W
    DL.fit_rows(ws, 2, last)
    ws.row_dimensions[1].height = DL.row_height_pt(5, ST.pt("table_head", "excel"))   # 呼び名と組織が 2〜3 行になる
    note = ("上から時間の順（業務のつながりの順。無ければ業務の並び順）。1 行 = 1 手順で、担当の列に手順の名前を置いた"
            "（▶ 開始・■ 終了・◇ 判断。条件と行き先は右の列）。使う手順の少ない人は「その他」の列にまとめ、箱に呼び名を添えた。"
            "システムは新しいシステムとほかのシステムの 2 列。［未決］の札は、担当が未定・記載が無い・問合せの答えが未着の手順。"
            "問合せの中身は業務要件定義書の未決の章にある。業務の境目は太い線。")
    nc = ws.cell(row=last + 2, column=1, value=note)
    ST.excel_note(nc)
    ws.merge_cells(start_row=last + 2, end_row=last + 2, start_column=1, end_column=last_col)
    ws.row_dimensions[last + 2].height = DL.row_height_pt(3, ST.pt("note", "excel"))
    DL.print_setup(ws, (1, 1), {**(lay or {}), "paper": "A3", "orientation": "portrait", "fit_width": True}, freeze="C2")


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="業務一覧と全体業務フロー（縦）の Excel を作る（試し用）")
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    w = build(DG.load_data(pathlib.Path(a.root)), pathlib.Path(a.out), "2026-12-19")
    for x in w:
        print(x)
    print(f"flow_sheet: → {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
