#!/usr/bin/env python3
"""review_summary — レビュー指摘表の全シート集計（オーナー 2026-12-21「全シート集計用 py プログラムと全シート集計用のエクセルもほしい」）。

取り込んだ成果物ごとのレビュー指摘表（各文書のフォルダの _レビュー/ の直下の全部。新しい形も前の形の 19 列も
tools/review_sheet.py の parse で読む）から、1 つの集計の Excel を作る。人は書かない（作り直すと上書きする生成物）。

  uv run python tools/review_summary.py            # 集計の Excel を作り直す
  uv run python tools/review_summary.py --check    # 集計が台帳より古いか（作り直しが要れば終了コード 1）

出力: DOC-P15 の文書のフォルダの _集計/DOC-P15_レビュー指摘の集計.xlsx（名前が _ で始まるフォルダなので Pages に出さず、
render.py の --check でも比べない。古いかはこの道具の --check で見る）。
作るとき: review_sheet.py import --apply（取り込むたび）と render.py（取り込んだ台帳があるとき）。

シート:
- 成果物ごと: 1 成果物 1 行（成果物・ヘッダの起票日・レビュー日・完了日・レビュー者・指摘対応者・レビュー工数・対応工数・
  指摘の件数・対応ステータスごとの件数・残り）と合計の行（件数・工数）。台帳をまだ取り込んでいない成果物は 0 件の行
- 人ごと: レビュー者ごとの指摘の件数と成果物の数・指摘対応者ごとの担当件数と残り（表の行の人。ヘッダにだけ書いた人は 0 件）
- 全指摘: 全部の台帳の行を 1 つの表に（成果物の列を足す。絞り込みができる）
- 出典と生成: 読んだ台帳と、その中身の指紋（--check はこの指紋と今の台帳を比べる）
"""
from __future__ import annotations

import argparse
import hashlib
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import deliverable_paths as DP
import doc_layout as DL
import doc_style as ST
import review_sheet as RS

SHEETS = ["成果物ごと", "人ごと", "全指摘"]
UNSET = "（未記入）"


def ledgers(folder: pathlib.Path) -> list[pathlib.Path]:
    """folder が deliverables/ なら各文書の取り込んだ台帳を、台帳を直に並べたフォルダならその中の台帳を返す。"""
    if not folder.is_dir():
        return []
    return RS.DP.review_ledgers(folder) or sorted(p for p in folder.glob(f"{RS.PREFIX}*.xlsx") if not p.name.startswith("~$"))


def fingerprint(paths: list[pathlib.Path]) -> str:
    """読む台帳の名前と中身の指紋（台帳が変わる・増える・減ると変わる）。"""
    h = hashlib.sha256()
    for p in sorted(paths, key=lambda x: x.name):
        h.update(p.name.encode("utf-8"))
        h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()[:16]


def collect(folder: pathlib.Path, docs: list[dict]) -> dict:
    """台帳を読んで集計の中身を作る: {docs: [成果物ごと], total, reviewers, handlers, findings: [全指摘], files, errors}。
    docs は台帳を作る成果物（目録の順）。目録に無い成果物の台帳は、成果物 ID だけの行として後ろに足す。"""
    import re
    paths = ledgers(folder)
    by_id: dict[str, pathlib.Path] = {}
    errors = []
    for p in paths:
        m = re.search(r"レビュー指摘表_" + RS.LEDGER_RE.pattern, p.name)
        if m:
            by_id.setdefault(m.group(1), p)
        else:
            errors.append(f"{p.name}: どの成果物の台帳か分からない（読まない）")
    order = [d for d in docs] + [{"id": i, "name": i} for i in by_id if i not in {str(d["id"]) for d in docs}]
    out_docs, findings = [], []
    reviewers: dict[str, dict] = {}
    handlers: dict[str, dict] = {}
    for d in order:
        did = str(d["id"])
        p = by_id.get(did)
        pr = RS.parse(p) if p else {"rows": [], "fields": {}, "error": ""}
        if pr.get("error"):
            errors.append(f"{p.name}: {pr['error']}（0 件として数える）")
        live = [r for r in pr["rows"] if RS._s(r.get("what"))]
        f = pr.get("fields") or {}
        c = RS.counts(live, f)
        revs = list(dict.fromkeys(f.get("reviewers") or [])) or list(dict.fromkeys(RS._s(r.get("by")) for r in live if RS._s(r.get("by"))))
        hans = list(dict.fromkeys(f.get("handlers") or [])) or list(dict.fromkeys(RS._s(r.get("handler")) for r in live if RS._s(r.get("handler"))))
        out_docs.append({"name": d.get("name") or did, "did": did, "file": p.name if p else "", "legacy": bool(pr.get("legacy")),
                         "reviewers": revs, "handlers": hans, **c})
        for n in revs:
            reviewers.setdefault(n, {"count": 0, "docs": set()})
        for n in hans:
            handlers.setdefault(n, {"count": 0, "open": 0})
        for r in live:
            st = RS._s(r.get("status"))
            by, hd = RS._s(r.get("by")) or UNSET, RS._s(r.get("handler")) or UNSET
            reviewers.setdefault(by, {"count": 0, "docs": set()})
            reviewers[by]["count"] += 1
            reviewers[by]["docs"].add(did)
            handlers.setdefault(hd, {"count": 0, "open": 0})
            handlers[hd]["count"] += 1
            handlers[hd]["open"] += st not in RS.CLOSED
            findings.append({"name": d.get("name") or did, "did": did, "no": r.get("no"), "where": RS._s(r.get("where")),
                             "what": RS._s(r.get("what")), "by": RS._s(r.get("by")), "answer": RS._s(r.get("answer")),
                             "handler": RS._s(r.get("handler")), "status": st, "open": st not in RS.CLOSED})
    total = {k: sum(x[k] for x in out_docs) for k in ("total", "open", "closed", "review_h", "fix_h")}
    total["statuses"] = {s: sum(x["statuses"][s] for x in out_docs) for s in RS.STATUSES}
    return {"docs": out_docs, "total": total, "reviewers": reviewers, "handlers": handlers, "findings": findings,
            "files": [p.name for p in paths], "fingerprint": fingerprint(paths), "errors": errors}


def _heads(ws, r: int, heads: list[str], widths: list[float], start: int = 1) -> None:
    from openpyxl.styles import Alignment
    for j, (t, w) in enumerate(zip(heads, widths, strict=True), start):
        ws.cell(row=r, column=j, value=RS.head(t, w)).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[r].height = DL.row_height_pt(max(sum(DL.lines_needed(x, w) for x in RS.head(t, w).split("\n"))
                                                       for t, w in zip(heads, widths, strict=True)), ST.pt("table", "excel"))


def _fmt(c, kind: str) -> None:
    from openpyxl.styles import Alignment
    if kind == "date":
        c.number_format = RS.DATE_FMT
        c.alignment = Alignment(horizontal="center", vertical="top")
    elif kind == "hours":
        c.number_format = "0.0#"
        c.alignment = Alignment(horizontal="right", vertical="top")
    elif kind == "center":
        c.alignment = Alignment(horizontal="center", vertical="top")
    elif kind == "int":
        c.number_format = "0"
        c.alignment = Alignment(horizontal="right", vertical="top")
    else:
        c.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)


def _kinds(ws, first: int, last: int, col: int, kinds: list[str]) -> None:
    """表の体裁（数は右寄せ）を当てた後に、列ごとの書式と寄せを当て直す。"""
    for r in range(first, last + 1):
        for j, k in enumerate(kinds, col):
            _fmt(ws.cell(row=r, column=j), k)


def build(data: dict, path: pathlib.Path, today: str = "") -> pathlib.Path:
    import render_forms
    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ST.excel_workbook(wb)
    # 成果物ごと
    ws = wb.active
    ws.title = SHEETS[0]
    cols = ([("成果物", 26, "text"), ("成果物 ID", 10, "text"), ("起票日", 10, "date"), ("レビュー日", 10, "date"), ("完了日", 10, "date"),
             ("レビュー者", 26, "text"), ("指摘対応者", 26, "text"), ("レビュー工数（時間）", 9, "hours"), ("対応工数（時間）", 9, "hours"),
             ("指摘の件数", 9, "int")] + [(s, 7, "int") for s in RS.STATUSES] + [("残り", 7, "int")])
    widths = [w for _, w, _ in cols]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    RS.ST.excel_title(ws.cell(row=1, column=1, value="レビュー指摘の集計（全成果物）"))
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(cols))
    RS.note(ws, 2, "取り込んだ成果物ごとのレビュー指摘表を数えた（台帳をまだ取り込んでいない成果物は 0 件）。指摘の件数は指摘内容のある行、"
                   "残りは対応ステータスが完了・対応しない以外の件数。日付・レビュー者・指摘対応者・工数は台帳のヘッダの欄の値"
                   "（前の形の台帳はヘッダが無いので、人は行の値、工数は行の合計）。この表は生成物で、取り込むたびに作り直す。", len(cols), sum(widths))
    h = 4
    _heads(ws, h, [t for t, _, _ in cols], widths)
    r = h + 1
    for d in data["docs"]:
        vals = [d["name"], d["did"], d["raised"], d["reviewed"], d["completed"], "・".join(d["reviewers"]) or None,
                "・".join(d["handlers"]) or None, d["review_h"], d["fix_h"], d["total"]] + [d["statuses"][s] for s in RS.STATUSES] + [d["open"]]
        for j, (v, (_, _, kind)) in enumerate(zip(vals, cols, strict=True), 1):
            _fmt(ws.cell(row=r, column=j, value=v), kind)
        r += 1
    t = data["total"]
    tot = ["合計", None, None, None, None, None, None, t["review_h"], t["fix_h"], t["total"]] + [t["statuses"][s] for s in RS.STATUSES] + [t["open"]]
    for j, (v, (_, _, kind)) in enumerate(zip(tot, cols, strict=True), 1):
        _fmt(ws.cell(row=r, column=j, value=v), kind)
    ST.excel_table(ws, h, 1, r, len(cols), id_col=None)
    _kinds(ws, h + 1, r, 1, [k for _, _, k in cols])
    for j in range(1, len(cols) + 1):
        ws.cell(row=r, column=j).font = RS._font(bold=True, color=ST.color("ink"))
    DL.fit_rows(ws, h + 1, r, [j for j, (_, _, k) in enumerate(cols, 1) if k == "text"])
    ws.auto_filter.ref = f"A{h}:{get_column_letter(len(cols))}{r - 1}"
    DL.print_setup(ws, (h, h), ST.excel_page({"orientation": "landscape"}), freeze=f"C{h + 1}")
    # 人ごと
    wp = wb.create_sheet(SHEETS[1])
    pw = [22, 10, 10, 4, 22, 10, 10]
    for j, w in enumerate(pw, 1):
        wp.column_dimensions[get_column_letter(j)].width = w
    RS.ST.excel_title(wp.cell(row=1, column=1, value="人ごとの集計"))
    wp.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(pw))
    RS.note(wp, 2, "左はレビュー者（発注元）ごとの指摘の件数、右は指摘対応者（開発側）ごとの担当の件数と残り。表の行に書いた人で数え、"
                   "ヘッダの欄にだけ書いた人は 0 件で出す。人の書かれていない行は（未記入）。", len(pw), sum(pw))
    h = 4
    _heads(wp, h, ["レビュー者", "指摘の件数", "成果物の数"], pw[:3])
    _heads(wp, h, ["指摘対応者", "担当の件数", "残り"], pw[4:], start=5)
    rv = sorted(data["reviewers"].items(), key=lambda kv: (kv[0] == UNSET, -kv[1]["count"], kv[0]))
    hd = sorted(data["handlers"].items(), key=lambda kv: (kv[0] == UNSET, -kv[1]["count"], kv[0]))
    for i, (n, v) in enumerate(rv, h + 1):
        for j, (x, kind) in enumerate(((n, "text"), (v["count"], "int"), (len(v["docs"]), "int")), 1):
            _fmt(wp.cell(row=i, column=j, value=x), kind)
    for i, (n, v) in enumerate(hd, h + 1):
        for j, (x, kind) in enumerate(((n, "text"), (v["count"], "int"), (v["open"], "int")), 5):
            _fmt(wp.cell(row=i, column=j, value=x), kind)
    rr = h + 1 + len(rv)
    for j, (x, kind) in enumerate((("合計", "text"), (sum(v["count"] for _, v in rv), "int")), 1):
        _fmt(wp.cell(row=rr, column=j, value=x), kind)
        wp.cell(row=rr, column=j).font = RS._font(bold=True, color=ST.color("ink"))
    rh = h + 1 + len(hd)
    for j, (x, kind) in enumerate((("合計", "text"), (sum(v["count"] for _, v in hd), "int"), (sum(v["open"] for _, v in hd), "int")), 5):
        _fmt(wp.cell(row=rh, column=j, value=x), kind)
        wp.cell(row=rh, column=j).font = RS._font(bold=True, color=ST.color("ink"))
    ST.excel_table(wp, h, 1, rr, 3, id_col=None)
    ST.excel_table(wp, h, 5, rh, 7, id_col=None)
    for j in (1, 2, 3, 5, 6, 7):   # 合計の行は太字（表の体裁が字を当て直すので、その後に）
        wp.cell(row=rr if j < 4 else rh, column=j).font = RS._font(bold=True, color=ST.color("ink"))
    for j in range(1, 4):
        RS._side_cell(wp.cell(row=h, column=j), RS.CUSTOMER)
    for j in range(5, 8):
        RS._side_cell(wp.cell(row=h, column=j), RS.VENDOR)
    DL.print_setup(wp, (h, h), ST.excel_page({"orientation": "portrait"}), freeze=f"A{h + 1}")
    # 全指摘
    wf = wb.create_sheet(SHEETS[2])
    fc = [("成果物", 22, "text", None), ("成果物 ID", 10, "text", None)] + \
         [(lb, w, "center" if kind == "int" else "text", k) for k, lb, w, kind in RS.COLS]
    for j, (_, w, _, _) in enumerate(fc, 1):
        wf.column_dimensions[get_column_letter(j)].width = w
    RS.ST.excel_title(wf.cell(row=1, column=1, value="全指摘の一覧"))
    wf.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(fc))
    RS.note(wf, 2, "全部の台帳の指摘の行を 1 つの表にした（指摘内容のある行）。見出しの絞り込みで成果物・人・対応ステータスごとに見られる。"
                   "閉じた指摘（完了・対応しない）は灰色の字。直すのは共有の場の台帳で、この表は直さない。", len(fc), sum(w for _, w, _, _ in fc))
    h = 4
    _heads(wf, h, [t for t, _, _, _ in fc], [w for _, w, _, _ in fc])
    r = h + 1
    for x in data["findings"]:
        vals = [x["name"], x["did"]] + [x[k] for _, _, _, k in fc[2:]]
        for j, (v, (_, _, kind, _)) in enumerate(zip(vals, fc, strict=True), 1):
            c = wf.cell(row=r, column=j, value=v if v not in ("",) else None)
            _fmt(c, kind)
        r += 1
    last = max(r - 1, h + 1)
    ST.excel_table(wf, h, 1, last, len(fc), id_col=None)
    _kinds(wf, h + 1, last, 1, [k for _, _, k, _ in fc])
    for j, (_, _, _, k) in enumerate(fc, 1):
        RS._side_cell(wf.cell(row=h, column=j), RS.SIDE.get(k, RS.CUSTOMER))
    gray = ST.color("gray")
    for i, x in enumerate(data["findings"], h + 1):
        if not x["open"]:
            for j in range(1, len(fc) + 1):
                c = wf.cell(row=i, column=j)
                c.font = RS._font(color=gray)
    DL.fit_rows(wf, h + 1, last, [j for j, (_, _, k, _) in enumerate(fc, 1) if k == "text"])
    wf.auto_filter.ref = f"A{h}:{get_column_letter(len(fc))}{last}"
    DL.print_setup(wf, (h, h), ST.excel_page({"orientation": "landscape"}), freeze=f"C{h + 1}")
    files = "・".join(data["files"]) or "無い"
    render_forms.source_sheet(wb, f"本表は取り込んだレビュー指摘表（{files}）の値を数えて作った（tools/review_summary.py）。"
                                  f"台帳の指紋 {data['fingerprint']}。", {"date": today or "—", "revisions": None})
    render_forms.finish_book(wb, {})
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    wb.properties.subject = f"review-ledgers:{data['fingerprint']}"
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    render_forms.fix_zip(path, render_forms.stamp(today))
    return path


def paths(root: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    """(取り込んだ台帳を探すフォルダ, 集計の Excel)。"""
    return root / DP.OUT, root / DP.OUT / DP.REVIEW_SUMMARY_DIR / RS.SUMMARY_FILE


def make(root: pathlib.Path, docs: list[dict], today: str = "", folder: pathlib.Path | None = None,
         dest: pathlib.Path | None = None) -> pathlib.Path:
    recv, out = paths(root)
    folder, dest = folder or recv, dest or out
    return build(collect(folder, docs), dest, today)


def current(dest: pathlib.Path) -> str:
    """集計の Excel に書いた台帳の指紋（無ければ空）。"""
    from openpyxl import load_workbook
    if not dest.exists():
        return ""
    return (load_workbook(dest, read_only=True).properties.subject or "").removeprefix("review-ledgers:")


def refresh(folder: pathlib.Path, dest: pathlib.Path, docs: list[dict], today: str = "") -> pathlib.Path | None:
    """台帳があり、集計が無いか台帳と指紋が違うときだけ作り直す（render.py が呼ぶ。同じ台帳なら書かない）。"""
    ps = ledgers(folder)
    if not ps or current(dest) == fingerprint(ps):
        return None
    return build(collect(folder, docs), dest, today)


def stale(root: pathlib.Path) -> str:
    """集計が古いわけ（古くなければ空）。台帳が無ければ集計も要らない。"""
    recv, out = paths(root)
    ps = ledgers(recv)
    if not ps:
        return ""
    if not out.exists():
        return f"集計が無い（取り込んだ台帳 {len(ps)} 個）"
    got = current(out)
    want = fingerprint(ps)
    return "" if got == want else f"集計が台帳より古い（集計の指紋 {got or '無し'}・今の台帳 {want}）"


def main(argv=None) -> int:
    import datetime as dt

    import render_forms
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    ap.add_argument("--check", action="store_true", help="集計が台帳より古いかだけを見る（古ければ終了コード 1）")
    ap.add_argument("--today", default=None)
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root).resolve()
    if a.check:
        why = stale(root)
        print(f"review_summary: {why}" if why else "review_summary: 集計は最新（または取り込んだ台帳が無い）")
        return 1 if why else 0
    recv, out = paths(root)
    if not ledgers(recv):
        print(f"review_summary: 取り込んだ台帳が無い（{recv.relative_to(root)}）。review_sheet.py import --apply で取り込む")
        return 0
    catalog, _ = render_forms.load_catalog(root)
    data = collect(recv, RS.targets(catalog))
    build(data, out, a.today or dt.date.today().isoformat())
    for e in data["errors"]:
        print(f"review_summary: 警告 {e}")
    print(f"review_summary: {out.relative_to(root)} を作った（台帳 {len(data['files'])} 個・指摘 {data['total']['total']} 件・"
          f"残り {data['total']['open']} 件）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
