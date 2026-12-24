"""社内の工数の記録（レビューと指摘の対応にかけた時間。2026-12-24 の決め: 工数は社内の管理で、客先と共有する出力に出さない）。

客先と回すレビュー指摘表（tools/review_sheet.py）には工数の欄が無い。時間はこの記録（1 つの Excel。全成果物の分を 1 行 = 1 人 × 1 回 × 1 作業）
に開発側が書き、台帳と一緒に取込の置き場所に置く。取込は「取り込んだ台帳」に最新の 1 つを置き、社内の集計（回と人ごとの工数・指摘の密度・
指摘の効率）と WBS の実績の工数に使う。名前が _ で始まるので、_review の下でも社内の物と分かる。

欠けのある行（成果物・回・種類・人・作業・工数）は取込を止める（RV3）。欠けを数えると、人ごとの合計と回ごとの合計が合わなくなるため。
"""
from __future__ import annotations

import pathlib
import re

import deliverable_paths as DP
import doc_layout as DL
import doc_style as ST
import review_sheet as RS

FILE = DP.REVIEW_EFFORT
MARK = "レビューの工数_社内"
SHEET = "工数の記録"
DOCS_SHEET = "成果物"
HEAD_ROW = 3
FIRST = HEAD_ROW + 1
ROWS = 500
COLS = [   # (キー, 見出し, 幅, 種類)
    ("did", "成果物 ID", 12, "list:review_doc"),
    ("round", "回", 5, "int"),
    ("rtype", "レビューの種類", 12, "list:review_type"),
    ("person", "人", 16, "person"),
    ("role", "役割", 9, "auto"),
    ("work", "作業", 11, "list:review_work"),
    ("hours", "工数（時間）", 9, "hours"),
    ("date", "実施日", 11, "date"),
]
C = {k: i for i, (k, _, _, _) in enumerate(COLS, 1)}
REQUIRED = ("did", "round", "rtype", "person", "work", "hours")


def is_effort(path: pathlib.Path) -> bool:
    return MARK in path.name


def build(path: pathlib.Path, docs: list[dict], people: list[tuple[str, str]], sides: dict | None = None,
          lists: dict | None = None, today: str = "") -> None:
    """空の工数の記録を作る（社内だけ）。"""
    import render_forms
    from openpyxl import Workbook
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter
    lists = {**(lists or {}), **RS.FIXED_LISTS, "review_doc": {"label": "成果物 ID", "values": [str(d["id"]) for d in docs]}}
    wb = Workbook()
    ST.excel_workbook(wb)
    ws = wb.active
    ws.title = SHEET
    width = sum(c[2] for c in COLS)
    ST.excel_title(ws.cell(row=1, column=1, value="レビューの工数の記録（社内だけ。客先に渡さない）"))
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(COLS))
    RS.note(ws, 2, "レビューした時間と指摘に対応した時間を、1 人 × 1 回 × 1 作業で 1 行に書く。どの欄も空けない（実施日は任意）。"
                   "台帳と一緒に取込の置き場所に置くと、社内の集計と WBS の実績になる。", len(COLS), width)
    for j, (_, lb, w, _) in enumerate(COLS, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
        ws.cell(row=HEAD_ROW, column=j, value=RS.head(lb, w))
    last = FIRST + ROWS - 1
    ST.excel_table(ws, HEAD_ROW, 1, last, len(COLS), id_col=None)
    for j in range(1, len(COLS) + 1):
        ws.cell(row=HEAD_ROW, column=j).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[HEAD_ROW].height = DL.row_height_pt(2, ST.pt("table", "excel"))
    person, sq = get_column_letter(C["person"]), RS.quote(RS.PEOPLE_SHEET)
    for r in range(FIRST, last + 1):
        for j, (k, _, _, kind) in enumerate(COLS, 1):
            c = ws.cell(row=r, column=j)
            c.alignment = Alignment(horizontal="left" if kind == "person" else "center", vertical="top")
            if kind == "date":
                c.number_format = RS.DATE_FMT
            elif kind == "hours":
                c.number_format = "0.0#"
        p = f"${person}{r}"
        ws.cell(row=r, column=C["role"], value=f'=IF({p}="","",IFERROR(VLOOKUP({p},{sq}!$A$5:$C$1000,3,FALSE)&"",""))')
    RS._validations(wb, ws, [(j, c[3]) for j, c in enumerate(COLS, 1)], FIRST, last, lists)
    ws.auto_filter.ref = f"A{HEAD_ROW}:{get_column_letter(len(COLS))}{last}"
    DL.print_setup(ws, (HEAD_ROW, HEAD_ROW), ST.excel_page({"orientation": "portrait"}), freeze=f"B{FIRST}")
    wd = wb.create_sheet(DOCS_SHEET)
    wd.column_dimensions["A"].width, wd.column_dimensions["B"].width = 14, 40
    ST.excel_title(wd.cell(row=1, column=1, value="成果物の ID と名前"))
    wd.cell(row=3, column=1, value="成果物 ID")
    wd.cell(row=3, column=2, value="名前")
    for i, d in enumerate(docs, 4):
        wd.cell(row=i, column=1, value=str(d["id"]))
        wd.cell(row=i, column=2, value=str(d.get("name") or d["id"]))
    ST.excel_table(wd, 3, 1, max(4, 3 + len(docs)), 2, id_col=None)
    DL.print_setup(wd, (3, 3), ST.excel_page({"orientation": "portrait"}), freeze="A4")
    RS.people_sheet(wb, people, {n: (sides or {}).get(n) or (RS.VENDOR if RS.VENDOR in n else "") for n, _ in people}, lists)
    render_forms.source_sheet(wb, "本表はレビューと指摘の対応の工数を開発側が記録する社内の雛形で、生成器が作った。客先と共有しない。",
                              {"date": today or "—", "revisions": None})
    render_forms.finish_book(wb, {})
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    render_forms.fix_zip(path, render_forms.stamp(today))


def parse(path: pathlib.Path) -> dict:
    """{rows: [{_row, did, round, rtype, person, role, work, hours, date}], sides, error}。何か書いた行だけを返す。"""
    from openpyxl import load_workbook
    out = {"rows": [], "sides": {}, "error": ""}
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except Exception as e:   # noqa: BLE001  壊れた xlsx
        out["error"] = f"Excel として読めない（{type(e).__name__}）"
        return out
    if SHEET not in wb.sheetnames:
        out["error"] = f"「{SHEET}」のシートが無い"
        return out
    rows = list(wb[SHEET].iter_rows(values_only=True))
    labels = {RS._key(lb): k for k, lb, _, _ in COLS}
    hi = next((i for i, r in enumerate(rows[:10]) if r and {"回", "人"} <= {RS._key(x) for x in r}), None)
    if hi is None:
        out["error"] = "見出しの行（「回」「人」の列）が見つからない"
        return out
    cols = {j: labels[RS._key(v)] for j, v in enumerate(rows[hi]) if RS._key(v) in labels}
    _, out["sides"] = RS._read_people(wb)
    for n, r in enumerate(rows[hi + 1:], hi + 2):
        rec = {k: r[j] for j, k in cols.items() if j < len(r)}
        if any(RS._s(v) for k, v in rec.items() if k != "role"):
            rec["role"] = out["sides"].get(RS._s(rec.get("person"))) or RS._s(rec.get("role"))
            rec["_row"] = n
            out["rows"].append(rec)
    return out


def _valid_hours(v) -> bool:
    return bool(re.fullmatch(r"\d+(\.\d+)?", RS._s(v)))


def aggregate(rows: list[dict]) -> tuple[dict, dict]:
    """(回ごと {(成果物 ID, 回, 種類): {rtype, people, review_h, fix_h}}, 人ごと {人: {role, review_h, fix_h}})。作業が一覧に無い行は数えない。
    回は客先と回す台帳と社内の台帳でそれぞれ 1 から振るので、種類ごとに分ける。"""
    rounds: dict = {}
    persons: dict = {}
    for x in rows:
        work, who, n = RS._s(x.get("work")), RS._s(x.get("person")), RS._round(x.get("round"))
        key = {RS.WORK_REVIEW: "review_h", RS.WORK_FIX: "fix_h"}.get(work)
        if key is None:
            continue
        h = RS._num(x.get("hours"))
        if n is not None:
            box = rounds.setdefault((RS._s(x.get("did")), n, RS._s(x.get("rtype"))),
                                    {"rtype": RS._s(x.get("rtype")), "people": set(), "review_h": 0.0, "fix_h": 0.0})
            box[key] += h
            if key == "review_h" and who:
                box["people"].add(who)
        if who:
            p = persons.setdefault(who, {"role": RS._s(x.get("role")), "review_h": 0.0, "fix_h": 0.0})
            p["role"] = p["role"] or RS._s(x.get("role"))
            p[key] += h
    return rounds, persons


def mismatches(rounds: dict, persons: dict) -> list[str]:
    """回ごとの表と人ごとの表の合計が合わない欄。"""
    out = []
    for key, lb in (("review_h", "レビュー"), ("fix_h", "対応")):
        a, b = sum(v[key] for v in rounds.values()), sum(v[key] for v in persons.values())
        if abs(a - b) > 1e-9:
            out.append(f"{lb}の工数の合計が合わない（回ごと {a:g} 時間・人ごと {b:g} 時間）")
    return out


def review_hours(rows: list[dict], did: str) -> float:
    return sum(RS._num(x.get("hours")) for x in rows if RS._s(x.get("did")) == did and RS._s(x.get("work")) == RS.WORK_REVIEW)


def check(files: list[pathlib.Path], ctx, infos: list[dict]) -> list[dict]:
    """工数の記録の確認（tools/review_sheet.py の check_files が呼ぶ）。欠けと不正な値はエラー（取込を止める）。"""
    out: list[dict] = []

    def add(level, code, msg, file, row=None, col=None):
        out.append({"level": level, "code": code, "file": file, "row": row, "col": col, "msg": msg})
    if not files:
        return out
    if len(files) > 1:
        for f in files:
            add("error", "RV1", f"工数の記録が {len(files)} つ置かれている（1 つにする）", f.name)
        return out
    path = files[0]
    name = path.name
    pr = parse(path)
    if pr["error"]:
        add("error", "RV1", f"工数の記録を読めない: {pr['error']}", name)
        return out
    lb = {k: v for k, v, _, _ in COLS}
    targets = {str(d["id"]) for d in RS.targets(ctx.catalog)}
    names = ctx.names
    for x in pr["rows"]:
        n = x["_row"]
        for k in REQUIRED:
            if not RS._s(x.get(k)):
                add("error", "RV3", f"必須の欄が空き: {lb[k]}", name, n, lb[k])
        did = RS._s(x.get("did"))
        if did and did not in targets:
            add("error", "RV10", f"レビュー指摘表を作る成果物に無い ID: {did}", name, n, lb["did"])
        if RS._s(x.get("round")) and RS._round(x.get("round")) is None:
            add("error", "RV10", f"回が整数でない: {RS._s(x.get('round'))}", name, n, lb["round"])
        for k, vals in (("rtype", RS.REVIEW_TYPES), ("work", RS.WORKS)):
            if RS._s(x.get(k)) and RS._s(x.get(k)) not in vals:
                add("error", "RV10", f"一覧に無い値: {RS._s(x.get(k))}（選べる値: {'・'.join(vals)}）", name, n, lb[k])
        if RS._s(x.get("hours")) and not _valid_hours(x.get("hours")):
            add("error", "RV10", f"時間でない: {RS._s(x.get('hours'))}", name, n, lb["hours"])
        if RS._s(x.get("date")) and RS._date(x.get("date")) is None:
            add("warn", "RV10", f"日付でない: {RS._s(x.get('date'))}", name, n, lb["date"])
        who = RS._s(x.get("person"))
        if who and who not in names:
            add("warn", "RV7", RS._person_msg(who), name, n, lb["person"])
    for msg in mismatches(*aggregate(pr["rows"])):
        add("error", "RV3", msg, name)
    # 台帳の「レビューの記録」との突き合わせ（置いた台帳の分だけ）
    have = {(RS._s(x.get("did")), RS._round(x.get("round")), RS._s(x.get("person")), RS._s(x.get("work")), RS._s(x.get("rtype")))
            for x in pr["rows"]}
    for i in infos:
        for x in i.get("log") or []:
            key = (i.get("did"), RS._round(x.get("round")), RS._s(x.get("person")), RS._s(x.get("work")), RS._s(x.get("rtype")))
            if all(key) and key not in have:
                add("warn", "RV15", f"{key[1]} 回目の {key[2]}（{key[3]}）の時間が工数の記録に無い（{i['did']}）", name)
    return out
