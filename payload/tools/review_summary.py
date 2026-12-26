#!/usr/bin/env python3
"""review_summary — レビュー指摘表の全シート集計（オーナー 2026-12-21「全シート集計用 py プログラムと全シート集計用のエクセルもほしい」）。

取り込んだ成果物ごとのレビュー指摘表（各文書のフォルダの _レビュー/ の直下の全部。今の形も前の形も
tools/review_sheet.py の parse で読む）から、2 つの集計の Excel を作る。工数は台帳の上の欄（前の形はレビューの記録の行）を足す。
人は書かない（作り直すと上書きする生成物）。

  uv run python tools/review_summary.py            # 集計の Excel を作り直す
  uv run python tools/review_summary.py --check    # 集計が台帳より古いか（作り直しが要れば終了コード 1）

出力（DOC-P15 の文書のフォルダの _集計/。名前が _ で始まるフォルダなので Pages に出さず、render.py の --check でも比べない。古いかはこの道具の --check で見る）:
- DOC-P15_レビュー指摘の集計.xlsx（客先と共有する。客先と行うレビューだけを数え、社内の指摘は入れない。工数は発注元・開発側の両方）:
  - 成果物ごと: 1 成果物 1 行（成果物・上の欄の起票日・レビュー日・完了日・レビュー者・指摘対応者・指摘の件数・状態ごとの件数・残り・
    発注元と開発側の工数）と合計の行
  - 人ごと: レビュー者ごとの指摘の件数と成果物の数・指摘対応者ごとの担当件数と残り（表の行の人。ヘッダにだけ書いた人は 0 件）
  - 全指摘: 全部の台帳の行を 1 つの表に（成果物の列を足す。絞り込みができる）
  - 完了と結論: 取り込んだ成果物ごとの完了の判定・満たしていない条件・回ごとの結論・重要度「高」の件数
  - 区分と原因: 区分 × 重要度の件数と、原因ごとの直した件数（全成果物）
  - 回と工数・人ごとの工数（所属ごとの合計）・品質の指標（指摘の密度・レビューの密度・指摘効率・原因の偏り・回答の超過・基準値）
  - 出典と生成: 読んだ台帳と、その中身の指紋（--check はこの指紋と今の台帳・社内の記録・基準値を比べる）
- _DOC-P15_内部レビューの集計_社内.xlsx（社内だけ）: 内部レビューの回と工数・人ごとの工数・品質の指標（客先の指摘と合わせた
  内部で取れた割合・打つ手）・社内の指摘（社内の台帳の行）
作るとき: review_sheet.py import --apply（取り込むたび）と render.py（取り込んだ台帳があるとき）。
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
import review_metrics as RM
import review_sheet as RS

SHEETS = ["成果物ごと", "人ごと", "全指摘", "完了と結論", "区分と原因", "回と工数", "人ごとの工数", "品質の指標"]
INTERNAL_SHEETS = ["回と工数", "人ごとの工数", "品質の指標", "社内の指摘"]
INTERNAL_FILE = DP.REVIEW_INNER_SUMMARY
UNSET = "（未記入）"


def ledgers(folder: pathlib.Path, internal: bool = False) -> list[pathlib.Path]:
    """folder が deliverables/ なら各文書の取り込んだ台帳を、台帳を直に並べたフォルダならその中の台帳を返す。internal は社内のレビューの台帳。"""
    if not folder.is_dir():
        return []
    prefix = RS.DP.REVIEW_INNER_PREFIX if internal else RS.PREFIX
    return RS.DP.review_ledgers(folder, internal) or sorted(p for p in folder.glob(f"{prefix}*.xlsx") if not p.name.startswith("~$"))


def every(folder: pathlib.Path) -> list[pathlib.Path]:
    return ledgers(folder) + ledgers(folder, internal=True)


def fingerprint(paths: list[pathlib.Path], root: pathlib.Path | None = None, analysis: str | None = None) -> str:
    """読む台帳の名前と中身の指紋（変わる・増える・減ると変わる）。root があれば社内の記録と基準値も入れる
    （analysis は置き換える前の社内の記録の中身）。"""
    h = hashlib.sha256()
    if root is not None:
        rec = pathlib.Path(root) / RM.ANALYSIS
        h.update(analysis.encode("utf-8") if analysis is not None else rec.read_bytes() if rec.exists() else b"")
        h.update(repr(sorted(RM.criteria(RM.plan_of(root))[0].items())).encode("utf-8"))
    for p in sorted(paths, key=lambda x: x.name):
        h.update(p.name.encode("utf-8"))
        h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()[:16]


def collect(folder: pathlib.Path, docs: list[dict], root: pathlib.Path | None = None, today=None,
            analysis: str | None = None) -> dict:
    """台帳を読んで集計の中身を作る: {docs: [成果物ごと], total, reviewers, handlers, findings: [全指摘], quality, rounds,
    hours: {人: 工数}, criteria, provisional, files, errors}。docs は台帳を作る成果物（目録の順）。目録に無い成果物の台帳は、成果物 ID だけの
    行として後ろに足す。root は案件の原本（基準値・社内の記録・成果物の規模）。無ければ基準値は仮、規模はレビューの記録の値だけ。
    客先の値（docs・quality・rounds・hours）は客先と回す台帳だけ、社内の値（inner_*）は社内の台帳から作る。
    回ごとの工数と人ごとの工数の合計が合わなければ errors に書く（工数の欄の欠けは取込の確認で止まる）。"""
    import re
    paths, inner_paths = ledgers(folder), ledgers(folder, internal=True)
    by_id: dict[str, pathlib.Path] = {}
    inner_id: dict[str, pathlib.Path] = {}
    past_of: dict[tuple[str, bool], pathlib.Path] = {}   # 途中で新しい形へ移した成果物の、前の形の台帳
    errors = []
    for found, box in ((paths, by_id), (inner_paths, inner_id)):
        for p in found:
            m = re.search(r"レビュー指摘表_(?:社内_)?" + RS.LEDGER_RE.pattern, p.name)
            if m and DP.is_review_past(p):
                past_of[m.group(1), RS.is_internal(p)] = p
            elif m:
                box.setdefault(m.group(1), p)
            else:
                errors.append(f"{p.name}: どの成果物の台帳か分からない（読まない）")
    for did, inner in [k for k in past_of if k[0] not in (inner_id if k[1] else by_id)]:   # 新しい台帳が無ければ、前の形の台帳だけを数える
        (inner_id if inner else by_id)[did] = past_of.pop((did, inner))
    known = {str(d["id"]) for d in docs}
    order = [d for d in docs] + [{"id": i, "name": i} for i in dict.fromkeys([*by_id, *inner_id]) if i not in known]
    out_docs, findings, inner_findings, quality, inner_quality = [], [], [], [], []
    client_log, inner_log, books = [], [], []
    crit, provisional = RM.criteria(RM.plan_of(root))
    record = RM.load_analysis(root, analysis)
    reviewers: dict[str, dict] = {}
    handlers: dict[str, dict] = {}

    def read(p: pathlib.Path | None) -> dict:
        pr = RS.parse(p) if p else {"rows": [], "fields": {}, "error": ""}
        if pr.get("error"):
            errors.append(f"{p.name}: {pr['error']}（0 件として数える）")
        return pr

    def row_of(name: str, did: str, r: dict) -> dict:
        row = {"name": name, "did": did, "open": RS._s(r.get("status")) not in RS.CLOSED}
        for k, _, _, kind in RS.COLS:
            row[k] = RS._date(r.get(k)) if kind == "date" else r.get(k) if kind == "int" else RS._s(r.get(k))
        return row

    for d in order:
        did, name = str(d["id"]), d.get("name") or str(d["id"])
        p, ip = by_id.get(did), inner_id.get(did)
        pr, ipr = (RS.joined(read(past_of[did, k]), read(x)) if x and (did, k) in past_of else read(x) for x, k in ((p, False), (ip, True)))
        live = [r for r in pr["rows"] if RS._s(r.get("what"))]
        inner_live = [r for r in ipr["rows"] if RS._s(r.get("what"))]
        ok, iok = bool(p) and not pr.get("error"), bool(ip) and not ipr.get("error")
        client_log += [{**x, "did": did} for x in pr.get("log") or []]
        inner_log += [{**x, "did": did} for x in ipr.get("log") or []]
        if ok:   # 客先と共有する集計の指標と完了の判定は、客先の台帳だけ
            size = RM.size_of(pr, record, did, root)
            verdict, conds = RM.completion(pr, record, did, today)
            m = RM.metrics(pr, size, crit, today)
            quality.append({"name": name, "did": did, "verdict": verdict, "conditions": conds,
                            "verdicts": pr.get("verdicts") or {}, **m})
        if ok or iok:   # 内部で取れた割合は両方の台帳を数える（社内の集計）
            base = pr if ok else ipr
            other = ipr if ok and iok else None
            size = RM.size_of({"log": [*(base.get("log") or []), *((other or {}).get("log") or [])]}, record, did, root)
            inner_quality.append({"name": name, "did": did, **RM.metrics(base, size, crit, today, inner=other)})
        for x, kind, book, rows_ in ((p, RS.CUSTOMER_TYPE, pr, live), (ip, RS.INTERNAL_TYPE, ipr, inner_live)):
            if x:
                books += [(name, did, kind, b, [r for r in rs if RS._s(r.get("what"))]) for b, rs in book.get("parts") or [(book, rows_)]]
        inner_findings += [row_of(name, did, r) for r in inner_live]
        f = pr.get("fields") or {}
        c = RS.counts(live, f)
        revs = list(dict.fromkeys(f.get("reviewers") or [])) or list(dict.fromkeys(RS._s(r.get("by")) for r in live if RS._s(r.get("by"))))
        hans = list(dict.fromkeys(f.get("handlers") or [])) or list(dict.fromkeys(RS._s(r.get("handler")) for r in live if RS._s(r.get("handler"))))
        side_h = {side: sum(RS._num(x.get("hours")) for x in pr.get("log") or []
                            if RS._s(x.get("work")) in RS.WORKS and x.get("role") == side) for side in (RS.CUSTOMER, RS.VENDOR)}
        out_docs.append({"name": name, "did": did, "file": p.name if p else "", "legacy": bool(pr.get("legacy")),
                         "reviewers": revs, "handlers": hans, "customer_h": side_h[RS.CUSTOMER], "vendor_h": side_h[RS.VENDOR], **c})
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
            findings.append(row_of(name, did, r))
    by_round, hours = RS.hour_totals(client_log)
    inner_by_round, inner_hours = RS.hour_totals(inner_log)
    errors += RS.hour_mismatches(by_round, hours) + RS.hour_mismatches(inner_by_round, inner_hours)
    rounds, inner_rounds = [], []
    for name, did, kind, book, rows_ in books:
        box, into = (by_round, rounds) if kind == RS.CUSTOMER_TYPE else (inner_by_round, inner_rounds)
        into += _rounds(name, did, book, rows_, box, kind)
    total = {k: sum(x[k] for x in out_docs) for k in ("total", "open", "closed", "customer_h", "vendor_h")}
    total["statuses"] = {s: sum(x["statuses"][s] for x in out_docs) for s in RS.STATUSES}
    return {"docs": out_docs, "total": total, "reviewers": reviewers, "handlers": handlers, "findings": findings,
            "inner_findings": inner_findings,
            "quality": quality, "inner_quality": inner_quality, "rounds": rounds, "inner_rounds": inner_rounds,
            "hours": hours, "inner_hours": inner_hours, "criteria": crit, "provisional": sorted(provisional),
            "files": [p.name for p in paths], "inner_files": [p.name for p in inner_paths],
            "fingerprint": fingerprint(every(folder), root, analysis), "errors": errors}


def _rounds(name: str, did: str, book: dict, live: list[dict], by_round: dict, kind: str) -> list[dict]:
    """1 つの台帳の回ごとの行（kind は内部か客先。回は台帳ごとに 1 から振る）。
    今の形の台帳は、工数が人ごとの全部の回の合計なので 1 行にまとめ、回は「1〜2」と書く。"""
    log = book.get("log") or []
    if book.get("shape") == RS.NEW_SHAPE:
        n, f = book["round"], book["fields"]
        if not live and not log:
            return []
        h = by_round.get((did, n, kind)) or {"review_h": 0.0, "fix_h": 0.0, "check_h": 0.0}
        first = book.get("first") or 1   # 前の形から移した台帳は、前の形の最後の回の次から
        return [{"name": name, "did": did, "round": n if n == first else f"{first}〜{n}", "rtype": kind, "version": RS._s(f.get("version")),
                 "date": RS._date(f.get("reviewed")), "people": len(f.get("reviewers") or []),
                 **{k: h[k] for k in ("review_h", "fix_h", "check_h")},
                 "count": len(live), "fixed": sum(1 for r in live if RS._s(r.get("policy")) == "修正する")}]
    nums = sorted({RS._round(x.get("round")) for x in log} - {None})
    out = []
    for n in nums:
        mine = [x for x in log if RS._round(x.get("round")) == n]
        rows = [r for r in live if RS._round(r.get("round")) == n]
        days = [d for d in (RS._date(x.get("date")) for x in mine) if d]
        h = {k: sum(v[k] for (d, r, _), v in by_round.items() if d == did and r == n) for k in ("review_h", "fix_h", "check_h")}
        people = {RS._s(x.get("person")) for x in mine if RS._s(x.get("work")) == RS.WORK_REVIEW and RS._s(x.get("person"))}
        out.append({"name": name, "did": did, "round": n, "rtype": kind,
                    "version": next((RS._s(x.get("version")) for x in mine if RS._s(x.get("version"))), ""),
                    "date": min(days) if days else None, "people": len(people), **h,
                    "count": len(rows), "fixed": sum(1 for r in rows if RS._s(r.get("policy")) == "修正する")})
    return out


def _heads(ws, r: int, heads: list[str], widths: list[float], start: int = 1) -> None:
    from openpyxl.styles import Alignment
    for j, (t, w) in enumerate(zip(heads, widths, strict=True), start):
        ws.cell(row=r, column=j, value=RS.head(t, w)).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[r].height = DL.row_height_pt(max(sum(DL.lines_needed(x, w) for x in RS.head(t, w).split("\n"))
                                                       for t, w in zip(heads, widths, strict=True)), ST.pt("table", "excel"))


def _fmt(c, kind: str) -> None:
    """数と日付は中央。右寄せにすると、右隣の左寄せの文と間が無くくっつく。"""
    from openpyxl.styles import Alignment
    formats = {"date": RS.DATE_FMT, "hours": "0.0#", "int": "0", "ratio": "0.00", "percent": "0%"}
    if kind in formats:
        c.number_format = formats[kind]
    if kind in formats or kind == "center":
        c.alignment = Alignment(horizontal="center", vertical="top")
    else:
        c.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)


def _kinds(ws, first: int, last: int, col: int, kinds: list[str]) -> None:
    """表の体裁（数は右寄せ）を当てた後に、列ごとの書式と寄せを当て直す。"""
    for r in range(first, last + 1):
        for j, k in enumerate(kinds, col):
            _fmt(ws.cell(row=r, column=j), k)


def _table(ws, h: int, cols: list[tuple[str, float, str]], rows: list[list], start: int = 1) -> int:
    """見出しの行 h から表を書く。最後の行の番号。"""
    _heads(ws, h, [t for t, _, _ in cols], [w for _, w, _ in cols], start=start)
    r = h
    for vals in rows:
        r += 1
        for j, v in enumerate(vals, start):
            ws.cell(row=r, column=j, value=v if v != "" else None)
    ST.excel_table(ws, h, start, max(r, h + 1), start + len(cols) - 1, id_col=None)
    _kinds(ws, h + 1, max(r, h + 1), start, [k for _, _, k in cols])
    DL.fit_rows(ws, h + 1, max(r, h + 1), [start + j for j, (_, _, k) in enumerate(cols) if k == "text"])
    return max(r, h + 1)


def _title(ws, r: int, title: str, text: str, widths: list[float]) -> None:
    from openpyxl.utils import get_column_letter
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ST.excel_title(ws.cell(row=r, column=1, value=title))
    ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=len(widths))
    RS.note(ws, r + 1, text, len(widths), sum(widths))


def _completion_sheet(ws, data: dict) -> None:
    cols = [("成果物", 28, "text"), ("成果物 ID", 10, "text"), ("完了の判定", 14, "text"), ("満たしていない条件", 40, "text"),
            ("回の結論", 40, "text"), ("重要度「高」の指摘", 12, "int")]
    _title(ws, 1, "完了の判定と回の結論", "成果物の客先レビューの完了の条件は、残り 0 件・重要度「高」は再レビューで確認済み・"
           "要望は変更管理台帳に起票済み・確認の依頼は問合せ一覧に起票済み・横展開先の直しが済・最後の回の結論が合格か条件つき合格。",
           [w for _, w, _ in cols])

    def words(v: dict) -> str:
        return "\n".join(f"{n} 回目 {RS._s(x.get('verdict'))}" + (f"（{RS._s(x.get('condition'))}）" if RS._s(x.get("condition")) else "")
                         for n, x in sorted(v.items()) if RS._s(x.get("verdict")))
    rows = [[q["name"], q["did"], q["verdict"], "\n".join(f"{n}（{why}）" for n, ok, why in q["conditions"] if ok is not True),
             words(q["verdicts"]), q["high"]] for q in data["quality"]]
    _table(ws, 4, cols, rows)
    DL.print_setup(ws, (4, 4), ST.excel_page({"orientation": "landscape"}), freeze="C5")


def _quality_sheet(ws, data: dict, internal: bool = False) -> None:
    """客先と共有する集計は客先のレビューだけの指標。社内の集計は内部の指摘と合わせた割合と打つ手も出す。"""
    from openpyxl.utils import get_column_letter
    cols = [("成果物", 24, "text"), ("成果物 ID", 10, "text"), ("規模", 12, "center"), ("レビュー（時間）", 10, "hours"),
            ("指摘の密度", 8, "ratio"), ("レビューの密度", 11, "ratio"), ("指摘効率", 9, "ratio")]
    cols += [("内部で取れた割合", 9, "percent")] if internal else []
    cols += [("原因の偏り", 18, "text"), ("回答の超過", 18, "text")]
    cols += [("打つ手", 30, "text")] if internal else []
    text = ("指摘の密度は直した指摘のうち起因が開発側の件数 ÷ 規模、レビューの密度はレビューの時間 ÷ 規模（規模は PowerPoint のスライド、Excel の表の件数、HTML の見出しの数）、指摘効率は指摘の件数 ÷ "
            "レビューの時間（件/時間）。基準値は PJ 計画書の品質管理で決め、決めていない値は下の表に「仮」と出す。")
    _title(ws, 1, "品質の指標（内部と客先の指摘を合わせる。社内だけ）" if internal else "品質の指標", text, [w for _, w, _ in cols])
    rows = []
    for q in data["inner_quality" if internal else "quality"]:
        row = [q["name"], q["did"], RM.size_text(q["size"], q["unit"]), q["review_h"], q["finding_density"], q["review_density"], q["efficiency"]]
        row += [q["internal_ratio"]] if internal else []
        row += ["\n".join(f"{c} {v:.0%}" for c, v in q["bias"]), "\n".join(f"No {n}: {d} 日" for n, d in q["late"][:10])]
        row += ["\n".join(q["actions"])] if internal else []
        rows.append(row)
    last = _table(ws, 4, cols, rows)
    r = last + 2
    ST.excel_title(ws.cell(row=r, column=1, value="基準値"))
    crit, prov = data["criteria"], set(data["provisional"])
    out = []
    for k, lb, how, side, act in RM.CRITERIA:
        if k == "internal_ratio_min" and not internal:
            continue
        v = crit[k]
        text = "・".join(f"{RM.per_text(u)} {x:g}" for u, x in v.items()) if isinstance(v, dict) else f"{v:g}"
        out.append([lb, how, f"{side} {text}", "仮" if k in prov else "決定", act])
    from openpyxl.styles import Alignment
    spans = [(1, 1), (2, 4), (5, 6), (7, 7), (8, len(cols))]   # 幅は上の表と共通なので、列を結合して書く
    block = [["指標", "出し方", "基準値", "状況", "超えた（下回った）ときの打つ手"], *out]
    for i, vals in enumerate(block, r + 1):
        for (c0, _), v in zip(spans, vals, strict=True):
            ws.cell(row=i, column=c0, value=v)
    ST.excel_table(ws, r + 1, 1, r + len(block), len(cols), id_col=None)
    for i, vals in enumerate(block, r + 1):
        widths = []
        for (c0, c1), v in zip(spans, vals, strict=True):
            ws.cell(row=i, column=c0).alignment = Alignment(horizontal="center" if i == r + 1 else "left", vertical="top", wrap_text=True)
            if c1 > c0:
                ws.merge_cells(start_row=i, end_row=i, start_column=c0, end_column=c1)
            widths.append((str(v), sum(ws.column_dimensions[get_column_letter(j)].width for j in range(c0, c1 + 1))))
        ws.row_dimensions[i].height = DL.row_height_pt(max(DL.lines_needed(v, w) for v, w in widths), ST.pt("table", "excel"))
    DL.print_setup(ws, (4, 4), ST.excel_page({"orientation": "landscape", "paper": "A3"}), freeze="C5")


def _total_row(ws, r: int, vals: list, cols: list) -> None:
    for j, v in enumerate(vals, 1):
        c = ws.cell(row=r, column=j, value=v)
        _fmt(c, cols[j - 1][2])
        c.font = RS._font(bold=True, color=ST.color("ink"))


def _hour_cols(mine: list[dict], widths: tuple) -> list[tuple[str, str, float]]:
    """工数の列 [(キー, 見出し, 幅)]。確認の工数を分けて持つのは前の形の台帳だけなので、無ければ列を出さない。"""
    cols = list(zip(("review_h", "fix_h", "check_h"), ("レビュー（時間）", "対応（時間）", "確認（時間）"), widths, strict=True))
    return cols if any(x["check_h"] for x in mine) else cols[:2]


def _rounds_sheet(ws, data: dict, internal: bool = False) -> None:
    mine = data["inner_rounds" if internal else "rounds"]
    hours = _hour_cols(mine, (12, 10, 10))
    cols = [("成果物", 24, "text"), ("成果物 ID", 10, "text"), ("回", 6, "int"), ("種類", 7, "center"), ("対象の版", 9, "text"),
            ("レビュー日", 11, "date"), ("レビューした人数", 14, "int"), *((t, w, "hours") for _, t, w in hours),
            ("指摘の件数", 10, "int"), ("直した件数", 10, "int")]
    _title(ws, 1, "回と工数（社内だけ）" if internal else "回と工数",
           "取り込んだ台帳の上の欄（工数）と指摘の表を、成果物ごとに数えた。回は指摘の「回」のいちばん大きい番号。2 回以上レビューした台帳は、"
           "工数が全部の回の合計なので 1 行にまとめる。",
           [w for _, w, _ in cols])
    keys = ("name", "did", "round", "rtype", "version", "date", "people", *(k for k, _, _ in hours), "count", "fixed")
    last = _table(ws, 4, cols, [[x[k] for k in keys] for x in mine])
    _total_row(ws, last + 1, ["合計", None, None, None, None, None, None, *(sum(x[k] for x in mine) for k, _, _ in hours), None, None], cols)
    DL.print_setup(ws, (4, 4), ST.excel_page({"orientation": "landscape"}), freeze="C5")


def _people_hours_sheet(ws, data: dict, internal: bool = False) -> None:
    hrs = sorted(data["inner_hours" if internal else "hours"].items(), key=lambda kv: (kv[1]["role"], kv[0]))   # {(人, 所属): 工数}
    hours = _hour_cols([v for _, v in hrs], (17, 14, 14))
    cols = [("氏名", 22, "text"), ("所属", 9, "center"), *((t, w, "hours") for _, t, w in hours), ("計（時間）", 12, "hours")]
    _title(ws, 1, "人ごとの工数（社内だけ）" if internal else "人ごとの工数",
           "取り込んだ台帳の工数を人ごとに足し、下で所属ごとに足した。合計は「回と工数」の合計と同じになる。", [w for _, w, _ in cols])
    keys = [k for k, _, _ in hours]
    line = lambda who, side, mine: [who, side, *(sum(v[k] for v in mine) for k in keys), sum(v[k] for v in mine for k in keys)]
    rows = [line(who, v["role"], [v]) for (who, _), v in hrs]
    last = _table(ws, 4, cols, rows)
    r = last + 2
    ST.excel_title(ws.cell(row=r, column=1, value="所属ごと"))
    sides = [line(side, None, [v for _, v in hrs if v["role"] == side]) for side in (RS.CUSTOMER, RS.VENDOR)]
    end = _table(ws, r + 1, [("所属", 22, "text"), ("", 9, "center"), *cols[2:]], sides)
    _total_row(ws, end + 1, line("合計", None, [v for _, v in hrs]), cols)
    DL.print_setup(ws, (4, 4), ST.excel_page({"orientation": "portrait"}), freeze="B5")


def _category_sheet(ws, data: dict) -> None:
    cols = [("区分", 26, "text")] + [(f"重要度「{s}」", 9, "int") for s in RS.SEVERITIES] + [("未記入", 9, "int"), ("計", 9, "int")]
    _title(ws, 1, "区分と原因", "上は区分ごと・重要度ごとの指摘の件数、下は直した指摘（対応方針が「修正する」）の原因ごとの件数。全部の台帳を足した。",
           [w for _, w, _ in cols])
    finds = data["findings"]

    def line(label_: str, mine: list[dict]) -> list:
        n = [sum(1 for f in mine if f["severity"] == s) for s in RS.SEVERITIES]
        return [label_, *n, len(mine) - sum(n), len(mine)]
    rows = [line(c, [f for f in finds if f["category"] == c]) for c in RS.CATEGORIES]
    rows.append(line(UNSET, [f for f in finds if f["category"] not in RS.CATEGORIES]))
    rows.append(line("計", finds))
    last = _table(ws, 4, cols, rows)
    r = last + 2
    ST.excel_title(ws.cell(row=r, column=1, value="原因（直した指摘）"))
    fixed = [f for f in finds if f["policy"] == "修正する"]
    out = [[c, RS.ORIGIN[c], sum(1 for f in fixed if f["cause"] == c)] for c in RS.CAUSES]
    out.append([UNSET, "", sum(1 for f in fixed if f["cause"] not in RS.CAUSES)])
    from openpyxl.styles import Alignment
    for j, t_ in enumerate(["原因", "起因", "件数"], 1):
        ws.cell(row=r + 1, column=j, value=t_).alignment = Alignment(horizontal="center", vertical="center")
    for i, vals in enumerate(out, r + 2):
        for j, v in enumerate(vals, 1):
            ws.cell(row=i, column=j, value=v if v != "" else None)
    ST.excel_table(ws, r + 1, 1, r + 1 + len(out), 3, id_col=None)
    _kinds(ws, r + 2, r + 1 + len(out), 1, ["text", "center", "int"])
    DL.print_setup(ws, (4, 4), ST.excel_page({"orientation": "portrait"}), freeze="A5")


def _findings_sheet(wf, findings: list[dict], title: str, text: str) -> None:
    from openpyxl.utils import get_column_letter
    fc = [("成果物", 22, "text", None), ("成果物 ID", 10, "text", None)] + \
         [(lb, w, "center" if kind == "int" else "date" if kind == "date" else "text", k) for k, lb, w, kind in RS.COLS]
    for j, (_, w, _, _) in enumerate(fc, 1):
        wf.column_dimensions[get_column_letter(j)].width = w
    RS.ST.excel_title(wf.cell(row=1, column=1, value=title))
    wf.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(fc))
    RS.note(wf, 2, text, len(fc), sum(w for _, w, _, _ in fc))
    h = 4
    _heads(wf, h, [t for t, _, _, _ in fc], [w for _, w, _, _ in fc])
    r = h + 1
    for x in findings:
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
    for i, x in enumerate(findings, h + 1):
        if not x["open"]:
            for j in range(1, len(fc) + 1):
                c = wf.cell(row=i, column=j)
                c.font = RS._font(color=gray)
    DL.fit_rows(wf, h + 1, last, [j for j, (_, _, k, _) in enumerate(fc, 1) if k == "text"])
    wf.auto_filter.ref = f"A{h}:{get_column_letter(len(fc))}{last}"
    DL.print_setup(wf, (h, h), ST.excel_page({"orientation": "landscape"}), freeze=f"C{h + 1}")


def build(data: dict, path: pathlib.Path, today: str = "") -> pathlib.Path:
    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ST.excel_workbook(wb)
    # 成果物ごと
    ws = wb.active
    ws.title = SHEETS[0]
    cols = ([("成果物", 26, "text"), ("成果物 ID", 10, "text"), ("起票日", 10, "date"), ("レビュー日", 10, "date"), ("完了日", 10, "date"),
             ("レビュー者", 26, "text"), ("指摘対応者", 26, "text"), ("指摘の件数", 9, "int")] + [(s, 7, "int") for s in RS.STATUSES] + [("残り", 7, "int")]
            + [("発注元の工数（時間）", 11, "hours"), ("開発側の工数（時間）", 11, "hours")])
    widths = [w for _, w, _ in cols]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    RS.ST.excel_title(ws.cell(row=1, column=1, value="レビュー指摘の集計（全成果物）"))
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(cols))
    RS.note(ws, 2, "取り込んだ成果物ごとのレビュー指摘表を数えた（台帳をまだ取り込んでいない成果物は 0 件）。指摘の件数は指摘内容のある行、"
                   "残りは状態が完了・対応しない以外の件数。日付・レビュー者・指摘対応者・工数は台帳の上の欄の値（"
                   "上の欄の無い前の形の台帳は行の値）。この表は生成物で、取り込むたびに作り直す。", len(cols), sum(widths))
    h = 4
    _heads(ws, h, [t for t, _, _ in cols], widths)
    r = h + 1
    for d in data["docs"]:
        vals = [d["name"], d["did"], d["raised"], d["reviewed"], d["completed"], "・".join(d["reviewers"]) or None,
                "・".join(d["handlers"]) or None, d["total"]] + [d["statuses"][s] for s in RS.STATUSES] + [d["open"], d["customer_h"], d["vendor_h"]]
        for j, (v, (_, _, kind)) in enumerate(zip(vals, cols, strict=True), 1):
            _fmt(ws.cell(row=r, column=j, value=v), kind)
        r += 1
    t = data["total"]
    tot = ["合計", None, None, None, None, None, None, t["total"]] + [t["statuses"][s] for s in RS.STATUSES] + [t["open"], t["customer_h"], t["vendor_h"]]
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
                   "上の欄にだけ書いた人は 0 件で出す。人の書かれていない行は（未記入）。", len(pw), sum(pw))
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
    _findings_sheet(wb.create_sheet(SHEETS[2]), data["findings"], "全指摘の一覧",
                    "客先と回す台帳の指摘の行を 1 つの表にした（指摘内容のある行）。見出しの絞り込みで成果物・人・対応ステータスごとに見られる。"
                    "閉じた指摘（完了・対応しない）は灰色の字。直すのは共有の場の台帳で、この表は直さない。")
    _completion_sheet(wb.create_sheet(SHEETS[3]), data)
    _category_sheet(wb.create_sheet(SHEETS[4]), data)
    _rounds_sheet(wb.create_sheet(SHEETS[5]), data)
    _people_hours_sheet(wb.create_sheet(SHEETS[6]), data)
    _quality_sheet(wb.create_sheet(SHEETS[7]), data)
    files = "・".join(data["files"]) or "無い"
    return _save(wb, path, data, today, f"本表は取り込んだレビュー指摘表（{files}）の値を数えて作った。"
                                        f"台帳の指紋 {data['fingerprint']}。")


def build_internal(data: dict, path: pathlib.Path, today: str = "") -> pathlib.Path:
    """社内の集計（内部レビューの回と工数・人ごとの工数・内部で取れた割合を含む指標・社内の指摘）。客先に渡さない。"""
    from openpyxl import Workbook
    wb = Workbook()
    ST.excel_workbook(wb)
    ws = wb.active
    ws.title = INTERNAL_SHEETS[0]
    _rounds_sheet(ws, data, internal=True)
    _people_hours_sheet(wb.create_sheet(INTERNAL_SHEETS[1]), data, internal=True)
    _quality_sheet(wb.create_sheet(INTERNAL_SHEETS[2]), data, internal=True)
    _findings_sheet(wb.create_sheet(INTERNAL_SHEETS[3]), data["inner_findings"], "社内のレビューの指摘（社内だけ）",
                    "社内の台帳の指摘の行を 1 つの表にした。閉じた指摘は灰色の字。直すのは社内の台帳で、この表は直さない。")
    src = "・".join((*data["files"], *data["inner_files"])) or "無い"
    return _save(wb, path, data, today, f"本表は社内の資料。取り込んだレビュー指摘表（{src}）から作った。客先に渡さない。"
                                        f"台帳の指紋 {data['fingerprint']}。")


def _save(wb, path: pathlib.Path, data: dict, today: str, source: str) -> pathlib.Path:
    import render_forms
    render_forms.source_sheet(wb, source, {"date": today or "—", "revisions": None})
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
    data = collect(folder, docs, root, today or None)
    build_internal(data, dest.with_name(INTERNAL_FILE), today)
    return build(data, dest, today)


def current(dest: pathlib.Path) -> str:
    """集計の Excel に書いた台帳の指紋（無ければ空）。"""
    from openpyxl import load_workbook
    if not dest.exists():
        return ""
    return (load_workbook(dest, read_only=True).properties.subject or "").removeprefix("review-ledgers:")


def refresh(folder: pathlib.Path, dest: pathlib.Path, docs: list[dict], today: str = "",
            root: pathlib.Path | None = None) -> pathlib.Path | None:
    """台帳があり、集計が無いか台帳と指紋が違うときだけ作り直す（render.py が呼ぶ。同じ台帳なら書かない）。"""
    ps = every(folder)
    want = fingerprint(ps, root) if ps else ""
    if not ps or (current(dest) == want and current(dest.with_name(INTERNAL_FILE)) == want):
        return None
    data = collect(folder, docs, root, today or None)
    build_internal(data, dest.with_name(INTERNAL_FILE), today)
    return build(data, dest, today)


def stale(root: pathlib.Path) -> str:
    """集計が古いわけ（古くなければ空）。台帳が無ければ集計も要らない。"""
    recv, out = paths(root)
    ps = every(recv)
    if not ps:
        return ""
    if not out.exists():
        return f"集計が無い（取り込んだ台帳 {len(ps)} 個）"
    if not out.with_name(INTERNAL_FILE).exists():
        return f"社内の集計が無い（取り込んだ台帳 {len(ps)} 個）"
    got = current(out)
    want = fingerprint(ps, root)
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
    if not every(recv):
        print(f"review_summary: 取り込んだ台帳が無い（{recv.relative_to(root)}）。review_sheet.py import --apply で取り込む")
        return 0
    catalog, _ = render_forms.load_catalog(root)
    data = collect(recv, RS.targets(catalog), root)
    today = a.today or dt.date.today().isoformat()
    build(data, out, today)
    build_internal(data, out.with_name(INTERNAL_FILE), today)
    for e in data["errors"]:
        print(f"review_summary: 警告 {e}")
    print(f"review_summary: {out.relative_to(root)} を作った（台帳 {len(data['files'])} 個・指摘 {data['total']['total']} 件・"
          f"残り {data['total']['open']} 件）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
