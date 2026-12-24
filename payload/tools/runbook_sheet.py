"""移行手順書（DOC-P06）。原本（手順の行）から、(a) 時刻の線表と (b) 1 行 1 手順のシートを持つ Excel を作る。
ほかに作業のルール・判定の時刻と戻る期限・連絡先のシートがある（定義の 8 章の順）。

原本は docs/01-requirements/04-plan/migration-runbook.yaml。(a) と (b) は同じ行（手順 ID）から作り、当日に人が書くのは
(b) の実績の時刻と結果だけで、(a) の実績の段はその値を式で読む。線表の条件付き書式・色は WBS（wbs_sheet.py）と同じ定義を使う。
当日に Excel に書いた実績と結果は、pull で原本の actual_start・actual_end・result に書き戻す（作り直すと Excel は原本から作り直される）。

  uv run python tools/runbook_sheet.py init [--dry-run]   # 移行計画の切り替え（cutover）と切り戻し（fallback）から原本を起こす
  uv run python tools/runbook_sheet.py pull --from 当日の.xlsx [--dry-run]   # Excel の「手順」の実績と結果を原本に書き戻す（古い Excel で値を戻さないかを確かめる）
"""
import argparse
import datetime as dt
import pathlib
import sys

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import doc_style as ST  # noqa: E402
import wbs_sheet as W  # noqa: E402
import import_base as IB  # noqa: E402
import lead_authority as LA  # noqa: E402

FILE = "docs/01-requirements/04-plan/migration-runbook.yaml"
PLAN = "docs/01-requirements/04-plan/migration-plan.yaml"
UNITS = [15, 30, 60]          # 1 升の分。原本の step_minutes（無ければ 30）
SIDES = ["新", "旧", "共通"]
RESULTS = ["済", "中断", "切り戻し"]
JUDGE, DEADLINE = "判定の時刻", "戻る期限"
MARKS = [JUDGE, DEADLINE, f"{JUDGE}と{DEADLINE}"]
BEFORE, SPILL_HOURS = 60, 6     # 升は予定の始まりの 1 時間前から、次の日の終わりまで（遅れた実績が入る）。印刷は日ごとのページ
RESULT_COLORS = [("済", W.STATUSES.index("完了")), ("中断", W.STATUSES.index("保留")), ("切り戻し", W.STATUSES.index("レビュー中"))]
TIME_FMT = "m/d h:mm"
# (b) の列: (見出し, 幅, 種類, 原本のキー)
STEP_COLS = [("手順 ID", 9, "id", "id"), ("段", 8, "short", "stage"), ("区分", 6, "short", "side"), ("内容", 46, "text", "content"),
             ("担当", 14, "text", "who"), ("前提の手順", 10, "short", "needs"), ("予定の開始", 12, "short", "plan_start"),
             ("予定の終了", 12, "short", "plan_end"), ("実績の開始", 12, "short", "actual_start"), ("実績の終了", 12, "short", "actual_end"),
             ("成功の条件", 30, "text", "success"), ("確かめ方", 24, "text", "check"), ("失敗のときの対応", 14, "text", "on_fail"),
             ("結果", 9, "short", "result"), ("目印", 12, "short", "mark")]
COL = {k: i for i, (_, _, _, k) in enumerate(STEP_COLS, 1)}
TIME_KEYS = ("plan_start", "plan_end", "actual_start", "actual_end")
# (a) の左の列。時刻と結果は (b) を読む式で、隠した列
LEFT = [("id", "手順 ID", 9), ("content", "内容", 40), ("who", "担当", 14), ("plan_start", "予定の開始", 12), ("plan_end", "予定の終了", 12),
        ("actual_start", "実績の開始", 12), ("actual_end", "実績の終了", 12), ("result", "結果", 9)]
SHOWN = 3
G0 = len(LEFT) + 1             # 線表の最初の列
DT_ROW, DAY_ROW, HOUR_ROW, HEAD = 5, 6, 7, 8   # 升の始まりの時刻（隠した行）・日・時・分と左の見出し
FIRST = HEAD + 1
LEGEND = [
    ("結果の色", [("chip0", "未記入", "white")] + [(f"chip{i}", name, "white") for name, i in RESULT_COLORS]),
    ("線表", [(None, "上段＝予定（淡）", "ink"), (None, "下段＝実績（濃）", "ink"), ("chip_late", "超過の実績", "white"),
              ("chip_over", "未完で超過", "ink"), ("today", "今の時刻", "ink"), (None, "◆＝判定の時刻（縦の線）", "ink"),
              (None, "赤の縦の線＝戻る期限", "ng")]),
]


def when(v) -> dt.datetime | None:
    """原本の時刻（"2028-01-09 08:00"）→ datetime。読めなければ None。"""
    if isinstance(v, dt.datetime):
        return v.replace(tzinfo=None)
    try:
        return dt.datetime.strptime(str(v or "").strip()[:16], "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def _s(v) -> str:
    return "" if v is None else str(v)


def rows_of(doc: dict) -> list[dict]:
    """手順の行（steps の後に切り戻しの rollback）。切り戻しの行は段が空なら「切り戻し」。"""
    out = [r for r in doc.get("steps") or [] if isinstance(r, dict)]
    return out + [{**r, "stage": r.get("stage") or "切り戻し"} for r in doc.get("rollback") or [] if isinstance(r, dict)]


def unit_of(doc: dict) -> int:
    u = doc.get("step_minutes")
    return u if u in UNITS else 30


def _spans(rows: list[dict], unit: int) -> list[tuple[dt.datetime, dt.datetime]]:
    """手順の予定と、原本に書いた実績の (始まり, 終わり)。終わりが無ければ始まりから 1 升。"""
    out = []
    for r in rows:
        for a, b in ((when(r.get("plan_start")), when(r.get("plan_end"))), (when(r.get("actual_start")), when(r.get("actual_end")))):
            a = a or b
            if a is not None:
                out.append((a, max(b or a + dt.timedelta(minutes=unit), a)))
    return out


def slots(rows: list[dict], unit: int) -> list[dt.datetime]:
    """線表の升の始まりの時刻。予定か実績のある日と、その次の日（当日に Excel に書く遅れた実績が入る）を並べ、ほかの日は飛ばす。
    続く日の並びの最初の日は始まりの 1 時間前から、後の日は 0 時から。終わりは各日の 24 時。"""
    first: dict[dt.date, int] = {}
    for a, b in _spans(rows, unit):
        day = a.date()
        while day <= b.date():
            lo = a.hour * 60 + a.minute if day == a.date() else 0
            first[day] = min(first.get(day, lo), lo)
            day += dt.timedelta(days=1)
    days = set(first) | {d + dt.timedelta(days=1) for d in first}
    out = []
    for day in sorted(days):
        lo = 0 if day - dt.timedelta(days=1) in days else max(0, first[day] - BEFORE) // unit * unit
        base = dt.datetime.combine(day, dt.time())
        out += [base + dt.timedelta(minutes=m) for m in range(lo, 24 * 60, unit)]
    return out


def print_areas(rows: list[dict], unit: int, times: list[dt.datetime]) -> list[tuple[int, int]]:
    """印刷する升の範囲（最初と最後の番号）。予定か原本の実績のある日ごとに 1 つで、その日の 24 時まで。次の日に予定が無ければ、
    日をまたいだ実績が入るように次の日の 6 時まで（当日に Excel に書く分。それより後は画面だけ。backlog 159）。"""
    days: set[dt.date] = set()
    for a, b in _spans(rows, unit):
        day = a.date()
        while day == a.date() or dt.datetime.combine(day, dt.time()) < b:
            days.add(day)
            day += dt.timedelta(days=1)
    out = []
    for day in sorted(days):
        nxt = day + dt.timedelta(days=1)
        end = dt.datetime.combine(nxt, dt.time(0 if nxt in days else SPILL_HOURS))
        at = [i for i, t in enumerate(times) if t.date() >= day and t < end]
        if at:
            out.append((at[0], at[-1]))
    return out


def slot_at(times: list[dt.datetime], t: dt.datetime, unit: int) -> int | None:
    return next((i for i, s in enumerate(times) if s <= t < s + dt.timedelta(minutes=unit)), None)


def legend(ws) -> int:
    """色の凡例（3・4 行目）。最後に使った列を返す。左の列は幅が広いので、札は線表の升を何個かまとめて置く（WBS の legend は左の列に置く作り）。"""
    from openpyxl.styles import Alignment
    end = G0
    for r, (group, items) in enumerate(LEGEND, 3):
        c = ws.cell(row=r, column=1, value=group)
        c.font = W._font(bold=True, color=ST.color("ink"), sz=ST.pt("note", "excel"))
        col = G0
        for fill, text, color in items:
            span = max(2, -(-(len(text) * 2 + 1) // int(W.DAY_W)))   # 升の数（全角 1 字を幅 2 と数える）
            c = ws.cell(row=r, column=col, value=text)
            c.font = W._font(color=ST.color(color), sz=ST.pt("note", "excel"))
            c.alignment = Alignment(horizontal="center", vertical="center")
            if fill:
                for k in range(col, col + span):
                    ws.cell(row=r, column=k).fill = W._fill(fill)
            ws.merge_cells(start_row=r, end_row=r, start_column=col, end_column=col + span - 1)
            col += span
        end = max(end, col - 1)
    return end


def chart(bk, ws, rows: list[dict], unit: int, step_sheet: str, names, lead: str) -> int:
    """(a) タイムチャート。1 行 = 1 手順。上の段 = 予定、下の段 = 実績。凡例の最後の列を返す。"""
    from openpyxl.formatting.rule import Rule
    from openpyxl.styles import Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    times = slots(rows, unit)
    last = FIRST + len(rows) - 1
    lastc = G0 + max(len(times), 1) - 1
    bk._lead(ws, lead, len(LEFT))
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=SHOWN)
    for j, (_, label, w) in enumerate(LEFT, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
        ws.cell(row=HEAD, column=j, value=label)
        if j > SHOWN:
            ws.column_dimensions[get_column_letter(j)].hidden = True
    legend_end = legend(ws)
    for i, r in enumerate(rows):
        n = FIRST + i
        who = r.get("who") or []
        ws.cell(row=n, column=1, value=_s(r.get("id")))
        ws.cell(row=n, column=2, value=_s(r.get("content")))
        ws.cell(row=n, column=3, value="、".join(names(x) for x in (who if isinstance(who, list) else [who])))
        for j, (k, _, _) in enumerate(LEFT[SHOWN:], SHOWN + 1):   # (b) の値を読む（人は (b) にだけ書く）
            ref = f"'{step_sheet}'!{get_column_letter(COL[k])}{5 + i}"
            c = ws.cell(row=n, column=j, value=f'=IF({ref}="","",{ref})')
            if k in TIME_KEYS:
                c.number_format = TIME_FMT
    ST.excel_table(ws, HEAD, 1, last, len(LEFT), id_col=None)
    for n in range(FIRST, last + 1):
        ws.row_dimensions[n].height = 26
        for j in range(1, SHOWN + 1):
            ws.cell(row=n, column=j).alignment = Alignment(vertical="center", wrap_text=True)
    ws.row_dimensions[DT_ROW].hidden = True
    # ---- 時刻の見出し（日・時・分）
    runs: dict[int, list] = {DAY_ROW: [], HOUR_ROW: []}
    for i, t in enumerate(times):
        col = G0 + i
        ws.column_dimensions[get_column_letter(col)].width = W.DAY_W
        ws.cell(row=DT_ROW, column=col, value=t).number_format = TIME_FMT
        c = ws.cell(row=HEAD, column=col, value=f"{t.minute:02d}")
        c.font = W._font(sz=ST.pt("note", "excel"))
        c.alignment = Alignment(horizontal="center", vertical="center")
        for row, key, label in ((DAY_ROW, t.date(), f"{t.month}/{t.day}"), (HOUR_ROW, (t.date(), t.hour), f"{t.hour}時")):
            if runs[row] and runs[row][-1][0] == key:
                runs[row][-1][2] = col
            else:
                runs[row].append([key, col, col, label])
    for row, rs in runs.items():
        for _, a, b, label in rs:
            c = ws.cell(row=row, column=a, value=label)
            c.font = W._font(bold=(row == DAY_ROW), color=ST.color("ink"), sz=ST.pt("note", "excel"))
            c.alignment = Alignment(horizontal="left", vertical="center")
            if b > a:
                ws.merge_cells(start_row=row, end_row=row, start_column=a, end_column=b)
    if not times:
        return legend_end
    # ---- 升の色（WBS の線表と同じ条件。単位は分）
    g0, gz = get_column_letter(G0), get_column_letter(lastc)
    body = f"{g0}{FIRST}:{gz}{last}"
    ref = lambda k: f"${get_column_letter(1 + [x[0] for x in LEFT].index(k))}{FIRST}"   # noqa: E731
    head = f"{g0}${DT_ROW}"
    plan, act, late, over = W.timeline_exprs(head, ref("plan_start"), ref("plan_end"), ref("actual_start"), ref("actual_end"), unit)
    W.add_timeline(ws, body, W.timeline_rules(plan, act, late, over, ref("result"), RESULT_COLORS))
    ws.conditional_formatting.add(f"{g0}{HEAD}:{gz}{last}", Rule(
        type="expression", formula=[f"AND({head}<=NOW(),NOW()<{head}+{unit}/1440)"], stopIfTrue=True, dxf=W.dxf("today")))
    # ---- 目印と縦の線（原本の予定の時刻の位置）
    day_line = Side(style="medium", color=W._argb("ink"))
    hour_line = Side(style="hair", color=W._argb("rule"))
    judge_line = Side(style="medium", color=W._argb("indigo"))
    dead_line = Side(style="thick", color=W._argb("ng"))
    lines: dict[int, Side] = {}
    for i, r in enumerate(rows):
        t, mark = when(r.get("plan_start")), _s(r.get("mark"))
        k = slot_at(times, t, unit) if t else None
        if k is None or not mark:
            continue
        if DEADLINE in mark:
            lines[k] = dead_line
        elif lines.get(k) is not dead_line:
            lines[k] = judge_line
        if JUDGE in mark:
            c = ws.cell(row=FIRST + i, column=G0 + k, value="◆")
            c.font = W._font(bold=True, color=ST.color("ink"))
    for k, t in enumerate(times):
        left = lines.get(k) or (day_line if k == 0 or times[k - 1].date() != t.date() else (hour_line if t.minute == 0 else None))
        for n in range(HEAD, last + 1):
            c = ws.cell(row=n, column=G0 + k)
            c.border = Border(left=left, bottom=Side(style="thin", color=W._argb("rule")))
            if n > HEAD:
                c.alignment = Alignment(horizontal="center", vertical="center")
    return legend_end


def setup_print(ws, rows: list[dict], unit: int, legend_end: int) -> None:
    """タイムチャートの印刷: A3 横に日ごとに 1 ページ（日ごとの印刷範囲）。左の手順の列と時刻の見出しは各ページに出す。"""
    import doc_layout as DL
    from openpyxl.utils import get_column_letter
    DL.print_setup(ws, (DAY_ROW, HEAD), {"orientation": "landscape", "paper": "A3"}, freeze=ws.cell(row=FIRST, column=G0).coordinate)
    ws.print_title_cols = f"A:{get_column_letter(SHOWN)}"
    times, last = slots(rows, unit), FIRST + len(rows) - 1
    areas = print_areas(rows, unit, times)
    if not areas:
        return
    refs = [f"A1:{get_column_letter(max(G0 + areas[0][1], legend_end))}{last}"]   # 1 ページ目は冒頭の文と凡例も
    ws.print_area = refs + [f"{get_column_letter(G0 + a)}{FIRST}:{get_column_letter(G0 + b)}{last}" for a, b in areas[1:]]


def build(data: dict, d: dict, path: pathlib.Path, today: str = "", ver: str = "", project_name: str = "", names=_s) -> list[str]:
    """移行手順書の Excel（表紙・作業のルール・タイムチャート・手順・判定の時刻と戻る期限・連絡先・改版履歴・出典と生成）。
    names は担当の ID → 呼び名。"""
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    import design_books as DB
    doc = data.get("migration-runbook") if isinstance(data.get("migration-runbook"), dict) else {}
    rows = rows_of(doc)
    if not rows:
        return ["移行手順書: 原本に手順が無い（tools/runbook_sheet.py init。作らなかった）"]
    warns = []
    ids = [_s(r.get("id")) for r in rows]
    for r in rows:
        missing = [x for x in r.get("needs") or [] if _s(x) not in ids]
        if missing:
            warns.append(f"移行手順書: {r.get('id')} の前提の手順が原本に無い（{'・'.join(map(_s, missing))}）")
        if r.get("stage") != "切り戻し" and not when(r.get("plan_start")):
            warns.append(f"移行手順書: {r.get('id')} の予定の開始が読めない（\"YYYY-MM-DD HH:MM\" で書く）")
    unit = unit_of(doc)
    bk = DB.Book(d["name"], [("案件", project_name or "—"), ("成果物", f"{d['name']}（{d['id']}）"), ("版", ver), ("更新日", today)],
                 DB.about_pairs(d), "")
    listed = lambda v: v if isinstance(v, list) else ([v] if v else [])   # noqa: E731
    people = lambda v: "、".join(names(x) for x in listed(v))             # noqa: E731
    bk.table("作業のルール", "当日の連絡・判断・記録の決まり。", [("作業のルール", 80, "text")], [[_s(x)] for x in listed(doc.get("rules"))])
    ws, lead = bk._new("タイムチャート", f"時刻の線表。1 升は {unit} 分。予定と実績のある日と、その次の日（遅れた実績が入る）を並べる。印刷は日ごとのページ。実績の時刻と結果は「手順」のシートに書く。")
    step_sheet = f"{len(bk.toc) + 1}.手順"
    body = []
    for r in rows:
        out = []
        for _, _, _, k in STEP_COLS:
            v = r.get(k)
            if k in TIME_KEYS:
                v = ""
            elif k == "who":
                v = people(v)
            elif k == "needs":
                v = "、".join(_s(x) for x in listed(v))
            out.append(_s(v))
        body.append(out)
    bk.table("手順", "1 行 = 1 手順。当日は実績の開始・終了（例 2028/1/9 8:05）と結果を書く。",
             [(h, w, kind) for h, w, kind, _ in STEP_COLS], body)
    sw = bk.wb[step_sheet]
    for i, r in enumerate(rows):
        for k in TIME_KEYS:
            c = sw.cell(row=5 + i, column=COL[k])
            c.value = when(r.get(k)) or (_s(r.get(k)) or None)
            c.number_format = TIME_FMT
    end = 5 + len(rows) - 1
    dv = DataValidation(type="list", formula1=f'"{",".join(RESULTS)}"', allow_blank=True)
    tv = DataValidation(type="date", operator="greaterThan", formula1="DATE(2000,1,1)", allow_blank=True, showErrorMessage=True,
                        errorStyle="stop", errorTitle="時刻ではない", error="日付と時刻（例 2028/1/9 8:05）を入れてください。")
    sw.add_data_validation(dv)
    sw.add_data_validation(tv)
    dv.add(f"{get_column_letter(COL['result'])}5:{get_column_letter(COL['result'])}{end}")
    tv.add(f"{get_column_letter(COL['actual_start'])}5:{get_column_letter(COL['actual_end'])}{end}")
    marked = [r for r in rows if _s(r.get("mark"))]
    bk.table("判定の時刻と戻る期限", "続けるか戻すかを判断する時刻と、戻すと決められる最後の時刻。",
             [("手順 ID", 9, "id"), ("時刻", 16, "short"), ("目印", 20, "short"), ("判断すること", 46, "text"), ("判断する人", 16, "text"),
              ("続ける条件", 30, "text")],
             [[_s(r.get("id")), _s(r.get("plan_start")), _s(r.get("mark")), _s(r.get("content")), people(r.get("who")), _s(r.get("success"))]
              for r in sorted(marked, key=lambda r: _s(r.get("plan_start")))])
    bk.table("連絡先", "当日の連絡先。連絡の手段が空の行は、切り替えの前に書く。",
             [("呼び名", 30, "text"), ("役割", 30, "text"), ("連絡の手段", 50, "text")],
             [[people(c.get("who")), _s(c.get("role")), _s(c.get("means"))] for c in listed(doc.get("contacts")) if isinstance(c, dict)])
    setup_print(ws, rows, unit, chart(bk, ws, rows, unit, step_sheet, names, lead))
    bk.finish(path, today, "本表は移行手順書の原本（migration-runbook.yaml）から作った。当日に書いた実績は runbook_sheet.py pull で原本に書き戻す（戻さずに作り直すと消える）。")
    return warns


# ---------------------------------------------------------------- 原本を起こす
def draft(plan: dict) -> dict:
    """移行計画の cutover.steps・fallback・team から手順の原本の下書きを作る。終了の予定は仮置き（次の手順の開始。日をまたぐなら 1 時間）。"""
    cut, back = plan.get("cutover") or {}, plan.get("fallback") or {}
    steps = [s for s in cut.get("steps") or [] if isinstance(s, dict)]
    limit = when(back.get("deadline"))
    rollback = []
    for i, s in enumerate([x for x in back.get("steps") or [] if isinstance(x, dict)], 1):
        text = "：".join(_s(s.get(k)) for k in ("step", "what") if s.get(k))
        if s.get("within"):
            text += f"（{s['within']}）"
        rollback.append(_row(f"MR-{i:02d}", "切り戻し", text, s.get("who") or []))
    out = []
    for i, s in enumerate(steps):
        start = when(s.get("at"))
        nxt = when(steps[i + 1].get("at")) if i + 1 < len(steps) else None
        end = None
        if start:
            minutes = 30 if s.get("judge") else 60
            end = nxt if nxt and nxt.date() == start.date() and nxt > start and not s.get("judge") else start + dt.timedelta(minutes=minutes)
        row = _row(f"MS-{i + 1:02d}", "判断" if s.get("judge") else "作業", _s(s.get("what")), s.get("who") or [])
        row.update(plan_start=_fmt(start) or _s(s.get("at")), plan_end=_fmt(end), success=_s(s.get("criteria")))
        dead = bool(limit and start == limit)
        row["mark"] = f"{JUDGE}と{DEADLINE}" if s.get("judge") and dead else (JUDGE if s.get("judge") else (DEADLINE if dead else ""))
        if s.get("judge") and rollback:
            row["on_fail"] = rollback[0]["id"]
        out.append(row)
    contacts = [{"who": r.get("who") or [], "role": _s(r.get("role")), "means": ""}
                for r in (plan.get("team") or {}).get("roles") or [] if isinstance(r, dict)]
    return {"meta": {"title": "移行手順書", "renders_to": [{"doc": "DOC-P06", "part": str(n)} for n in range(1, 6)]},
            "step_minutes": 30,
            "rules": [_s(x) for x in (cut.get("policy"), back.get("policy")) if x],
            "steps": out, "rollback": rollback, "contacts": contacts}


def _row(rid: str, stage: str, content: str, who) -> dict:
    return {"id": rid, "stage": stage, "side": "共通", "content": content, "who": who, "needs": [], "plan_start": "", "plan_end": "",
            "actual_start": "", "actual_end": "", "success": "", "check": "", "on_fail": "", "result": "", "mark": ""}


def _fmt(t: dt.datetime | None) -> str:
    return t.strftime("%Y-%m-%d %H:%M") if t else ""


HEADER = """# 移行手順書の原本（DOC-P06）。tools/runbook_sheet.py init が移行計画の切り替えと切り戻しから起こした下書き。
# 終了の予定は仮置き。前提の手順・確かめ方・成功の条件の空欄・連絡の手段は人（移行の担当）が埋める。
# 行の書き方は .claude/skills/req-docs/references/schemas.md の「migration-runbook.yaml」。
"""


def init(root: pathlib.Path, dry: bool) -> int:
    path, src = root / FILE, root / PLAN
    if path.exists():
        print(f"init: {FILE} はすでにある（書き換えない）")
        return 0
    if not src.exists():
        print(f"init: {PLAN} が無い（移行計画を作ってから起こすか、原本を手で書く）", file=sys.stderr)
        return 1
    doc = draft(yaml.safe_load(src.read_text(encoding="utf-8")) or {})
    if not doc["steps"]:
        print(f"init: {PLAN} に切り替えの手順（cutover.steps）が無い", file=sys.stderr)
        return 1
    text = HEADER + yaml.safe_dump(doc, allow_unicode=True, sort_keys=False, default_flow_style=False, width=1000)
    if not dry:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    print(f"init: 手順 {len(doc['steps'])} 件・切り戻し {len(doc['rollback'])} 件・連絡先 {len(doc['contacts'])} 件"
          + ("（--dry-run。書いていない）" if dry else f"を {FILE} に書いた"))
    return 0


def read_actuals(path: pathlib.Path) -> tuple[dict[str, dict], list[str]]:
    """Excel の「手順」のシートの実績の開始・終了・結果。手順 ID → {原本のキー: 値}（空の欄は持たない）と、読めなかった欄。"""
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    ws = next((wb[n] for n in wb.sheetnames if n.split(".", 1)[-1] == "手順"), None)
    if ws is None:
        raise ValueError(f"{path.name}: 「手順」のシートが無い")
    heads = {"id": "手順 ID", "actual_start": "実績の開始", "actual_end": "実績の終了", "result": "結果"}
    at = {}
    for row in ws.iter_rows(min_row=1, max_row=10):
        found = {k: c.column for c in row for k, h in heads.items() if c.value == h}
        if len(found) == len(heads):
            at, head_row = found, row[0].row
            break
    if not at:
        raise ValueError(f"{path.name}: 「手順」のシートに見出し（{'・'.join(heads.values())}）が無い")
    out, bad = {}, []
    for n in range(head_row + 1, ws.max_row + 1):
        rid = _s(ws.cell(row=n, column=at["id"]).value).strip()
        if not rid:
            continue
        got = {}
        for k in ("actual_start", "actual_end", "result"):
            v = ws.cell(row=n, column=at[k]).value
            if v is None or _s(v).strip() == "":
                continue
            if k == "result":
                if _s(v).strip() in RESULTS:
                    got[k] = _s(v).strip()
                else:
                    bad.append(f"{rid} の{heads[k]}「{v}」は {' / '.join(RESULTS)} でない")
                continue
            if isinstance(v, dt.datetime):
                t = v + dt.timedelta(seconds=30)   # Excel の時刻の端数は分に丸める（_fmt が秒を落とす）
            else:
                t = when(_s(v).strip().replace("/", "-"))
                if t is None:
                    try:
                        t = dt.datetime.strptime(_s(v).strip().replace("/", "-"), "%Y-%m-%d %H:%M")
                    except ValueError:
                        pass
            if t is None:
                bad.append(f"{rid} の{heads[k]}「{v}」は日付と時刻（2028-01-09 08:05）でない")
            else:
                got[k] = _fmt(t)
        out[rid] = got
    return out, bad


def pull(root: pathlib.Path, src: pathlib.Path, dry: bool, accept: bool = False) -> int:
    """Excel に書いた実績と結果を原本に書き戻す。空の欄は原本を消さない。他の項目と書き方は変えない。
    原本の空の欄を埋めるのはそのまま書く。値のある欄を書き換えるのは、Excel を作った後にその手順が変わっていないときだけ
    （tools/import_base.py。古い Excel で後の実績を戻さないため。accept は人の指定）。"""
    from intake import set_fields
    path = root / FILE
    if not path.exists() or not src.exists():
        print(f"pull: {FILE if not path.exists() else src} が無い", file=sys.stderr)
        return 1
    text = path.read_text(encoding="utf-8")
    doc = yaml.safe_load(text) or {}
    try:
        got, bad = read_actuals(src)
        rows = {_s(r.get("id")): (key, r) for key in ("steps", "rollback") for r in doc.get(key) or [] if isinstance(r, dict)}
        new, changed, over = text, 0, []
        for rid, fields in got.items():
            if rid not in rows:
                bad.append(f"{rid} は原本に無い（手順は原本に足してから書き戻す）")
                continue
            key, row = rows[rid]
            diff = {k: v for k, v in fields.items() if _s(row.get(k)) != v}
            if not diff:
                continue
            if any(_s(row.get(k)) != "" for k in diff):
                over.append((FILE, f"{key}/{rid}"))
            new = set_fields(new, key, rid, diff)
            changed += 1
            print(f"{rid}: " + "・".join(f"{k}={v}" for k, v in diff.items()))
        yaml.safe_load(new)
        notes = IB.require(root, IB.read_stamp(src), over, accept, src.name) if over else []
    except IB.BaseChanged as e:
        print(f"pull: 書かなかった（{e}）")
        print("pull: 値のある欄を書き換える。render.py で作り直した Excel に実績を写してから取り込む")
        print("pull: " + IB.ONLY_HUMAN)
        return 1
    except (ValueError, KeyError, yaml.YAMLError) as e:
        print(f"pull: 書かなかった（{e}）", file=sys.stderr)
        return 1
    for w in bad:
        print(f"取り込まなかった: {w}")
    for n in notes:
        print(n)
    if changed and not dry:
        try:
            IB.swap(path, text, new)
        except ValueError as e:
            print(f"pull: {e}", file=sys.stderr)
            return 1
    print(f"pull: {changed} 手順の実績と結果" + ("（--dry-run。書いていない）" if dry else f"を {FILE} に書いた"))
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    ap.add_argument("cmd", choices=["init", "pull"])
    ap.add_argument("--from", dest="src", help="pull で読む Excel")
    ap.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument(IB.ACCEPT, action="store_true", help="Excel を作った後に変わった手順の値も上書きする（人だけ）")
    a = ap.parse_args()
    if a.cmd == "pull":
        if not a.src:
            ap.error("pull には --from で Excel を渡す")
        if a.accept_changed_base and LA.refuse(pathlib.Path(a.root), IB.ACCEPT):
            return 1
        return pull(pathlib.Path(a.root), pathlib.Path(a.src), a.dry_run, a.accept_changed_base)
    return init(pathlib.Path(a.root), a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
