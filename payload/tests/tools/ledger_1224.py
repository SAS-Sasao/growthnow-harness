"""前の形（2026-12-24 の形）のレビュー指摘表を手で組む。

シートは「レビューの記録」（1 行 = 1 人 × 1 回 × 1 作業）・「指摘」（上に見出しの欄、下に表）・「回の結論」・「関係者」。
いまの雛形はこの形を作らないが、回している台帳は今までどおり読めなければならない。道具の定数に頼らず、当時の配置をここに書く。
"""
import datetime as dt

from openpyxl import Workbook, load_workbook

COLS = {"no": "No", "round": "回", "where": "指摘箇所", "category": "区分", "severity": "重要度", "what": "指摘内容", "by": "レビュー者",
        "raised": "起票日", "policy": "対応方針", "answer": "対応内容", "cause": "原因", "fixed_ver": "反映した版", "spread": "横展開",
        "spread_to": "横展開先", "handler": "対応者", "due": "対応期限", "answered": "回答日", "status": "状態", "closed": "確認日"}
LOG = {"round": "回", "rtype": "レビューの\n種類", "version": "対象の版", "scope": "対象の範囲", "size": "規模", "unit": "規模の単位", "date": "実施日",
       "form": "形式", "person": "氏名", "role": "所属", "work": "作業", "hours": "工数\n（時間）"}
CONCL = {"round": "回", "verdict": "結論", "condition": "条件・再レビューの理由", "judge": "判断した人", "judged": "判断日"}
C = {k: i for i, k in enumerate(COLS, 1)}
LC = {k: i for i, k in enumerate(LOG, 1)}
CC = {k: i for i, k in enumerate(CONCL, 1)}
HEAD, LOG_HEAD, CONCL_HEAD = 16, 4, 3
FIRST, LOG_FIRST = HEAD + 1, LOG_HEAD + 1
ROW = {"reviewers": 6, "raised": 11, "reviewed": 12, "completed": 13, "handlers": 6}   # 見出しの欄の Excel の行
PEOPLE = [("情シス", "発注元"), ("開発側の PM", "開発側"), ("要件定義チーム", "開発側")]


def blank(path, d, people=None):
    wb = Workbook()
    lg = wb.active
    lg.title = "レビューの記録"
    for k, j in LC.items():
        lg.cell(row=LOG_HEAD, column=j, value=LOG[k])
    ws = wb.create_sheet("指摘")
    ws["A1"] = f"{d['name']} のレビュー指摘表"
    ws["A2"], ws["D2"] = "対象の成果物", f"{d['name']}（{d['id']}）"
    ws["A5"], ws["I5"] = "発注元（レビュー者）が書く", "開発側（指摘対応者）が書く"
    ws["A6"], ws["A11"], ws["A12"], ws["A13"], ws["I6"] = "レビュー者\n（発注元）", "起票日", "レビュー日", "完了日", "指摘対応者\n（開発側）"
    for i in range(5):   # 人の欄は数式だった（Excel で開くまで値は無い）
        ws.cell(row=6 + i, column=4, value='=""')
        ws.cell(row=6 + i, column=10, value='=""')
    for k, j in C.items():
        ws.cell(row=HEAD, column=j, value=COLS[k])
    cl = wb.create_sheet("回の結論")
    for k, j in CC.items():
        cl.cell(row=CONCL_HEAD, column=j, value=CONCL[k])
    for n in range(1, 11):
        cl.cell(row=CONCL_HEAD + n, column=1, value=n)
    wb.create_sheet("集計")
    wp = wb.create_sheet("関係者")
    wp["A1"] = "関係者"
    wp.append([])
    for j, t in enumerate(("呼び名", "元の呼び名", "側"), 1):
        wp.cell(row=4, column=j, value=t)
    for i, (n, side) in enumerate(PEOPLE if people is None else people, 5):
        wp.cell(row=i, column=1, value=n)
        wp.cell(row=i, column=3, value=side)
    wb.save(path)


def fill(path, fields, rows):
    wb = load_workbook(path)
    ws = wb["指摘"]
    for k, v in fields.items():
        for i, x in enumerate(v if isinstance(v, list) else [v]):
            ws.cell(row=ROW[k] + i, column=10 if k == "handlers" else 4, value=_day(x) if k in ("raised", "reviewed", "completed") else x)
    for i, row in enumerate(rows):
        for k, v in row.items():
            ws.cell(row=FIRST + i, column=C[k], value=v)
    wb.save(path)


def log(path, rows):
    wb = load_workbook(path)
    for i, row in enumerate(rows):
        for k, v in row.items():
            wb["レビューの記録"].cell(row=LOG_FIRST + i, column=LC[k], value=_day(v) if k == "date" else v)
    wb.save(path)


def verdict(path, verdicts):
    wb = load_workbook(path)
    for no, row in verdicts.items():
        for k, v in row.items():
            wb["回の結論"].cell(row=CONCL_HEAD + no, column=CC[k], value=v)
    wb.save(path)


def ledger(path, d, rows, log_rows, extra_col=None, fields=None):
    blank(path, d)
    if extra_col:
        wb = load_workbook(path)
        wb["指摘"].cell(row=HEAD, column=len(COLS) + 1, value=extra_col)
        wb.save(path)
    fill(path, {"raised": "2027-04-13", **(fields or {})}, rows)
    log(path, log_rows)


def _day(v):
    return dt.date.fromisoformat(v) if isinstance(v, str) else v
