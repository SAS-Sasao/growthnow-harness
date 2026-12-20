#!/usr/bin/env python3
"""review_sheet — 客先のレビュー指摘表（DOC-P15。成果物ごとの Excel の台帳。2026-12-20 オーナー指摘 111）。

台帳は Excel が正（客先とのやり取りは Excel の台帳で管理する）。生成器は空の台帳を作るだけで、行は人が書く。
- 対象: 目録の文書のうち、要件定義・基本設計で作る成果物（targets()）。1 成果物 1 ファイル
- 置き場所: deliverables/10-pm/_review/DOC-P15_レビュー指摘表_{成果物 ID}_{成果物のファイル名}.xlsx
  （台帳自身の ID で始める。「DOC-R01*」で成果物のファイルを探す道具や人が、台帳を拾わないように）
  名前が _ で始まるフォルダは render.py が「人が置いた文書」として消さず・比べず、Pages にも出さない
- 作るのは無いときだけ（同じ成果物 ID で始まる台帳があれば、名前が変わっていても作らない）。作り直しで人の書いた行を消さない
- 集計: 台帳ごとの「集計」のシート（数式）と、全成果物を並べた「DOC-P15_レビュー指摘の集計.xlsx」（render.py を回すたびに台帳の値から作り直す）

台帳のシート:
- 指摘: 1 行 1 指摘。指摘ステータス・重要度・対応ステータス・横展開の有無は一覧から選ぶ。指摘者・回答者・レビュー対応者は「関係者」のシートの一覧から選ぶ
- 集計: 指摘ステータス × 対応ステータスの件数・残り（完了と対応しない以外）・重要度別の残り・レビュー工数と指摘修正工数の合計（数式）
- 記入のしかた: 列ごとに書くことと記入例、指摘の閉じ方、WBS とのつながり
- 関係者: 人の一覧（関係者の短い呼び名と PJ の体制の個人）。人が足せる（名前つき範囲は値の数で伸び縮みする）
- 出典と生成・リスト（隠す。決まった一覧）

使い方:
  render.py が目録の builtin: review の文書（DOC-P15）を見て ensure() と summarize() を呼ぶ
  uv run python tools/review_sheet.py out.xlsx --name 業務要件定義書 --id DOC-R01   # 空の台帳を 1 つ作る（試し）
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import doc_layout as DL
import doc_style as ST

DOC_ID = "DOC-P15"
FOLDER = "_review"
PREFIX = f"{DOC_ID}_レビュー指摘表_"
SUMMARY_FILE = f"{DOC_ID}_レビュー指摘の集計.xlsx"
SHEET = "指摘"
PEOPLE_SHEET = "関係者"
NAME_PEOPLE = "L_review_people"

KINDS = ["修正依頼", "質問", "要望", "確認"]
STATUSES = ["未着手", "対応中", "回答済", "確認待ち", "完了", "対応しない"]
CLOSED = ("完了", "対応しない")
SPREAD = ["有", "無"]
DEFAULT_LISTS = {
    "review_kind": {"label": "指摘ステータス（指摘の区分）", "values": KINDS},
    "review_status": {"label": "レビュー指摘の対応ステータス", "values": STATUSES},
    "level3": {"label": "高・中・低", "values": ["高", "中", "低"]},
    "review_spread": {"label": "横展開の有無", "values": SPREAD},
}

# 列: (キー, 見出し, 幅, 種類)。種類: text・date・hours・int・list:{一覧}・person
COLS = [
    ("no", "No", 6, "int"),
    ("version", "成果物の版", 8, "text"),
    ("found", "レビュー確認日", 10, "date"),
    ("raised", "起票日", 10, "date"),
    ("by", "指摘者（客先）", 14, "person"),
    ("kind", "指摘ステータス", 10, "list:review_kind"),
    ("severity", "重要度", 7, "list:level3"),
    ("where", "該当指摘箇所", 22, "text"),
    ("what", "指摘内容", 40, "text"),
    ("answer", "指摘内容に関する回答", 40, "text"),
    ("answerer", "回答者", 14, "person"),
    ("answered", "回答日", 10, "date"),
    ("handler", "レビュー対応者", 14, "person"),
    ("status", "対応ステータス", 11, "list:review_status"),
    ("review_h", "レビュー工数（時間）", 9, "hours"),
    ("fix_h", "指摘修正工数（時間）", 9, "hours"),
    ("spread", "横展開の有無", 12, "list:review_spread"),
    ("spread_to", "横展開先", 22, "text"),
    ("closed", "完了確認日", 10, "date"),
]
C = {k: i for i, (k, _, _, _) in enumerate(COLS, 1)}
HEAD = 5            # 見出しの行（1 = 題・2 = 対象の成果物・3 = 説明の文）
FIRST = HEAD + 1
ROWS = 300          # 入力規則・書式・数式を付ける行の数（足りなければ行を挿入すると範囲が広がる）
DATE_FMT = "yyyy/m/d"

# 列ごとに書くことと記入例（記入のしかたのシート。台帳の本体には例の行を入れない）
GUIDE = {
    "no": ("指摘の番号。台帳の中で重ならない数（1 から）", "1"),
    "version": ("レビューした成果物の版（表紙の版）", "0.3"),
    "found": ("客先がレビューした日", "2027/4/12"),
    "raised": ("この台帳に指摘を書いた日", "2027/4/13"),
    "by": ("指摘した客先の人（関係者の一覧から選ぶ）", "情報システム部"),
    "kind": ("修正依頼（直してほしい）・質問（答えてほしい）・要望（範囲の外の望み）・確認（認識を合わせたい）", "修正依頼"),
    "severity": ("高（業務や後の工程に影響する）・中・低（表記など）", "中"),
    "where": ("章・節・表の行の ID など、どこへの指摘か", "3-2 受注の登録の流れ・手順 4"),
    "what": ("指摘の中身（客先の言葉のまま）", "返品の受注の手順が無い"),
    "answer": ("開発側の回答。直す・直さない・答えの中身と、その理由", "手順 4 の後に返品の受付を足す（0.4 版）"),
    "answerer": ("回答した開発側の人（関係者の一覧から選ぶ）", "開発側の PM"),
    "answered": ("回答した日", "2027/4/15"),
    "handler": ("指摘を直す・調べる開発側の人（関係者の一覧から選ぶ）", "要件定義チーム"),
    "status": ("未着手 → 対応中 → 回答済（直して答えた）→ 確認待ち（客先の確かめ）→ 完了。直さないと合意したものは対応しない", "確認待ち"),
    "review_h": ("その指摘のためにレビューにかけた時間（時間。0.5 刻みでよい）", "0.5"),
    "fix_h": ("その指摘を直す・答えるのにかけた時間（時間）", "2"),
    "spread": ("同じ直しをほかの成果物にも当てるか", "有"),
    "spread_to": ("横展開する成果物と場所", "システム要件定義書 2-1"),
    "closed": ("客先が直しを確かめて閉じた日（完了・対応しないにするときに入れる）", "2027/4/20"),
}

# 成果物の工程: 要件定義で作るもの（目録の stage が要件定義）と、基本設計で作るもの（phase が基本設計、
# または stage が設計で phase が詳細設計でないもの）。横断（問合せ一覧・用語集・決定の記録）・社内向け・廃止・
# 様式違い（-DS・-IPA などの同じ中身の別の様式）は除く。目録の review: true / false で個別に決められる
TARGET_STAGES = ("要件定義",)
EXCLUDE_PHASES = ("横断", "詳細設計")


def is_target(d: dict) -> bool:
    if not isinstance(d, dict) or not d.get("id"):
        return False
    if d.get("review") is not None:
        return bool(d["review"])
    if d.get("builtin") or d.get("status") == "廃止" or d.get("audience") == "社内":
        return False
    if re.fullmatch(r"DOC-[A-Z]\d{2}-.+", str(d["id"])):   # 様式違い（-DS・-IPA・-C1 …）
        return False
    phase = d.get("phase")
    if phase in EXCLUDE_PHASES:
        return False
    return d.get("stage") in TARGET_STAGES or phase == "基本設計" or (d.get("stage") == "設計" and phase != "詳細設計")


def targets(catalog: dict, made: dict[str, list[str]] | None = None) -> list[dict]:
    """台帳を作る成果物（目録の順）。made を渡すと、ファイルを作れた文書だけ（まだ作っていない成果物の台帳は作らない）。"""
    out = []
    for d in catalog.get("documents") or []:
        if is_target(d) and (made is None or made.get(str(d["id"]))):
            out.append(d)
    return out


def file_name(d: dict) -> str:
    """DOC-P15_レビュー指摘表_{成果物 ID}_{成果物のファイル名}.xlsx。成果物の名前は成果物のファイルと同じ付け方（render.file_stem: 目録の
    file_name か、name から括弧と空白を除いたもの）。"""
    name = str(d.get("file_name") or re.sub(r"（.*?）|\(.*?\)", "", str(d.get("name") or "")))
    name = re.sub(r'[\\/:*?"<>|\s]+', "", name) or "文書"
    return f"{PREFIX}{d['id']}_{name}.xlsx"


def existing(folder: pathlib.Path, did: str) -> pathlib.Path | None:
    """同じ成果物 ID の台帳（名前が変わっていても ID で探す）。"""
    if not folder.is_dir():
        return None
    return next((p for p in sorted(folder.glob(f"{PREFIX}{did}_*.xlsx")) if not p.name.startswith("~$")), None)


def ensure(folder: pathlib.Path, docs: list[dict], people: list[tuple[str, str]], lists: dict | None = None,
           today: str = "") -> tuple[list[pathlib.Path], list[pathlib.Path]]:
    """台帳が無い成果物にだけ空の台帳を作る。([全部の台帳], [今回作った台帳])。ある台帳は開かない・書かない。"""
    folder.mkdir(parents=True, exist_ok=True)
    allp, new = [], []
    for d in docs:
        p = existing(folder, str(d["id"]))
        if p is None:
            p = folder / file_name(d)
            build(p, d, people, lists, today)
            new.append(p)
        allp.append(p)
    return allp, new


def people_list(stakeholders: dict | None, plan: dict | None, short=None) -> list[tuple[str, str]]:
    """関係者の一覧: [(呼び名, 元の呼び名)]。関係者（stakeholders.yaml）の短い呼び名（abbr → label → role）と、
    PJ の体制（plan.yaml の team）の who の個人（SH の ID でない値）。WBS のチームと担当者の一覧（wbs_sheet.roster）と同じ元。"""
    out: dict[str, str] = {}
    for r in (stakeholders or {}).get("items") or (stakeholders or {}).get("stakeholders") or []:
        if not isinstance(r, dict) or not r.get("id"):
            continue
        shown = next((str(r[k]).strip() for k in ("abbr", "label", "role", "name") if r.get(k) and str(r[k]).strip()), str(r["id"]))
        full = next((str(r[k]).strip() for k in ("role", "label", "name") if r.get(k) and str(r[k]).strip()), "")
        out.setdefault(shown, full if full != shown else "")
    for row in (plan or {}).get("team") or [] if isinstance((plan or {}).get("team"), list) else []:
        ws = row.get("who") if isinstance(row, dict) else None
        for w in ws if isinstance(ws, list) else [ws]:
            w = str(w or "").strip()
            if w and not re.fullmatch(r"SH-\d{2,3}", w):
                out.setdefault(w, "")
    return list(out.items())


def head(label: str, width: float) -> str:
    """見出しの文字。列の幅に収まらなければ括弧の前で改行する（「レビュー工数（」で切れて「時間）」が次の行に回らないように）。"""
    if DL.dwidth(label) > width - 1 and "（" in label:
        return label.replace("（", "\n（", 1)
    return label


def _font(**kw):
    from openpyxl.styles import Font
    return Font(name=ST.font(), sz=kw.pop("sz", ST.pt("table", "excel")), **kw)


def _L(key: str) -> str:
    from openpyxl.utils import get_column_letter
    return get_column_letter(C[key])


def note(ws, r: int, text: str, span: int, width: float) -> None:
    c = ws.cell(row=r, column=1, value=DL.hard_wrap(text, width * 0.9))
    ST.excel_note(c)
    ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=span)
    ws.row_dimensions[r].height = DL.row_height_pt(DL.lines_needed(c.value, width), ST.pt("note", "excel"))


def build(path: pathlib.Path, d: dict, people: list[tuple[str, str]], lists: dict | None = None, today: str = "") -> None:
    """空の台帳を 1 つ作る。"""
    import render_forms
    from openpyxl import Workbook
    lists = {**DEFAULT_LISTS, **(lists or {})}
    wb = Workbook()
    ST.excel_workbook(wb)
    ws = wb.active
    ws.title = SHEET
    finding_sheet(wb, ws, d, lists)
    summary_sheet(wb, d)
    guide_sheet(wb)
    people_sheet(wb, people)
    render_forms.source_sheet(wb, f"本表は「{d.get('name')}」の客先レビューの指摘の台帳で、空の台帳を生成器が作った（行は人が書く。"
                                  "作り直しで上書きしない）。集計のシートは数式で、指摘の行を直すと変わる。",
                              {"date": today or "—", "revisions": None})
    render_forms.finish_book(wb, {})
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    wb.save(path)
    render_forms.fix_zip(path, render_forms.stamp(today))


def finding_sheet(wb, ws, d: dict, lists: dict) -> None:
    from openpyxl.formatting.rule import Rule
    from openpyxl.styles import Alignment
    from openpyxl.styles.differential import DifferentialStyle
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    last = FIRST + ROWS - 1
    width = sum(w for _, _, w, _ in COLS)
    ST.excel_title(ws.cell(row=1, column=1, value=f"{d.get('name')} のレビュー指摘表"))
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(COLS))
    ws.cell(row=2, column=1, value="対象の成果物").font = _font(bold=True, color=ST.color("ink"))
    ws.merge_cells(start_row=2, end_row=2, start_column=1, end_column=2)
    t = ws.cell(row=2, column=3, value=f"{d.get('name')}（{d['id']}）")
    t.font = _font(bold=True, color=ST.color("ink"))
    ws.merge_cells(start_row=2, end_row=2, start_column=3, end_column=9)
    note(ws, 3, "1 行に 1 つの指摘を書く。指摘ステータス・重要度・対応ステータス・横展開の有無は一覧から、"
                "指摘者・回答者・レビュー対応者は「関係者」のシートの一覧から選ぶ。工数は時間で書く。"
                "指摘は、対応ステータスを完了か対応しない（客先が合意したもの）にし、完了確認日を入れて閉じる。"
                "閉じた行は灰色になる。書き方と記入例は「記入のしかた」のシートにある。", len(COLS), width)
    for j, (k, label, w, _) in enumerate(COLS, 1):
        ws.cell(row=HEAD, column=j, value=head(label, w))
        ws.column_dimensions[get_column_letter(j)].width = w
    ST.excel_table(ws, HEAD, 1, last, len(COLS), id_col=None)
    for r in range(FIRST, last + 1):
        for j, (k, _, _, kind) in enumerate(COLS, 1):
            c = ws.cell(row=r, column=j)
            # 時間は右、番号・日付・版・一覧から選ぶ値は中央（隣の列の値とくっつかないように）、文と人は左
            h = "right" if kind == "hours" else "center" if kind in ("int", "date") or kind.startswith("list:") or k == "version" else "left"
            c.alignment = Alignment(horizontal=h, vertical="top", wrap_text=kind in ("text", "person"))
            if kind == "date":
                c.number_format = DATE_FMT
            elif kind == "hours":
                c.number_format = "0.0#"
    for j, (_, label, w, _) in enumerate(COLS, 1):
        ws.cell(row=HEAD, column=j).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[HEAD].height = DL.row_height_pt(max(sum(DL.lines_needed(x, w) for x in head(lb, w).split("\n"))
                                                          for _, lb, w, _ in COLS), ST.pt("table", "excel"))
    # 入力規則: 一覧（隠したシート「リスト」）・人（関係者のシート）・日付・時間
    for k, _, _, kind in COLS:
        if kind.startswith("list:"):
            DL.add_dropdown(wb, ws, C[k], FIRST, last, kind[5:], lists)
    people_dv = DataValidation(type="list", formula1=NAME_PEOPLE, allow_blank=True, showErrorMessage=True, errorStyle="stop",
                               errorTitle="一覧に無い人", showInputMessage=False,
                               error=f"「{PEOPLE_SHEET}」のシートの一覧にある人を選んでください（無ければ一覧に足してから選ぶ）。")
    date_dv = DataValidation(type="date", operator="greaterThan", formula1="DATE(2000,1,1)", allow_blank=True, showErrorMessage=True,
                             errorStyle="stop", errorTitle="日付ではない", error="日付（例 2027/4/1）を入れてください。")
    hours_dv = DataValidation(type="decimal", operator="between", formula1="0", formula2="1000", allow_blank=True, showErrorMessage=True,
                              errorStyle="stop", errorTitle="時間ではない", error="時間を 0 以上の数で入れてください（例 1.5）。")
    int_dv = DataValidation(type="whole", operator="greaterThan", formula1="0", allow_blank=True, showErrorMessage=True,
                            errorStyle="stop", errorTitle="番号ではない", error="1 以上の整数を入れてください。")
    for dv, kind in ((people_dv, "person"), (date_dv, "date"), (hours_dv, "hours"), (int_dv, "int")):
        for k, _, _, kd in COLS:
            if kd == kind:
                dv.add(f"{_L(k)}{FIRST}:{_L(k)}{last}")
        ws.add_data_validation(dv)
    # 閉じた行（完了・対応しない）は灰色の字。閉じたのに完了確認日が無い・番号が重なる は印の塗り
    st, cl, no = f"${_L('status')}{FIRST}", f"${_L('closed')}{FIRST}", f"${_L('no')}{FIRST}"
    gray = DifferentialStyle(font=_dxf_font("gray"))
    warn = DifferentialStyle(fill=_dxf_fill("warn"), font=_dxf_font("ng", True))
    end = get_column_letter(len(COLS))
    ws.conditional_formatting.add(f"{_L('closed')}{FIRST}:{_L('closed')}{last}", Rule(
        type="expression", formula=[f'AND(OR({st}="完了",{st}="対応しない"),NOT(ISNUMBER({cl})))'], dxf=warn, stopIfTrue=True))
    ws.conditional_formatting.add(f"{_L('no')}{FIRST}:{_L('no')}{last}", Rule(
        type="expression", formula=[f'AND({no}<>"",COUNTIF(${_L("no")}${FIRST}:${_L("no")}${last},{no})>1)'], dxf=warn, stopIfTrue=True))
    ws.conditional_formatting.add(f"A{FIRST}:{end}{last}", Rule(
        type="expression", formula=[f'OR({st}="完了",{st}="対応しない")'], dxf=gray))
    ws.auto_filter.ref = f"A{HEAD}:{end}{last}"
    DL.print_setup(ws, (1, HEAD), ST.excel_page({"orientation": "landscape", "paper": "A3"}), freeze=f"B{FIRST}")


def _argb(name: str) -> str:
    return "FF" + ST.color(name).lstrip("#").upper()


def _dxf_font(name: str, bold: bool = False):
    from openpyxl.styles import Font
    return Font(color=_argb(name), bold=bold or None)


def _dxf_fill(name: str):
    from openpyxl.styles import PatternFill
    c = "FF" + ST.mix(ST.color(name), ST.color("white"), 0.8).lstrip("#").upper()
    return PatternFill(bgColor=c)


def rng(key: str) -> str:
    return f"{quote(SHEET)}!${_L(key)}${FIRST}:${_L(key)}${FIRST + ROWS - 1}"


def quote(name: str) -> str:
    from openpyxl.utils import quote_sheetname
    return quote_sheetname(name)


def summary_sheet(wb, d: dict) -> None:
    """集計（数式）: 指摘ステータス × 対応ステータスの件数と残り、重要度別の残り、工数の合計。
    数える行 = 指摘内容か No のある行。残り = 対応ステータスが完了・対応しない以外（品質の目標「文書の指摘の残り」の数え方）。"""
    from openpyxl.styles import Alignment
    ws = wb.create_sheet("集計")
    heads = ["指摘ステータス"] + STATUSES + ["計", "残り", "レビュー工数（時間）", "指摘修正工数（時間）"]
    widths = [16] + [9] * len(STATUSES) + [7, 7, 11, 11]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + j)].width = w
    ST.excel_title(ws.cell(row=1, column=1, value=f"{d.get('name')} のレビュー指摘の集計"))
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(heads))
    note(ws, 2, "「指摘」のシートの行を数えた（指摘内容か No のある行）。残りは対応ステータスが完了・対応しない以外の件数で、"
                "成果物の客先レビューは残りが 0 件で完了とする。工数は時間の合計。", len(heads), sum(widths))
    h = 4
    for j, t in enumerate(heads, 1):
        ws.cell(row=h, column=j, value=head(t, widths[j - 1]))
    live = f'{rng("what")},"<>"'   # 指摘内容のある行（No だけの行は下の「（未記入）」で拾わない）
    kinds = KINDS + ["（区分なし）"]
    r = h + 1
    for k in kinds:
        ws.cell(row=r, column=1, value=k)
        kc = f'{rng("kind")},""' if k == "（区分なし）" else f'{rng("kind")},"{k}"'
        for j, s in enumerate(STATUSES, 2):
            ws.cell(row=r, column=j, value=f'=COUNTIFS({live},{kc},{rng("status")},"{s}")')
        n = len(STATUSES)
        ws.cell(row=r, column=n + 2, value=f"=COUNTIFS({live},{kc})")
        done = "-".join(f"{chr(64 + 2 + STATUSES.index(x))}{r}" for x in CLOSED)
        ws.cell(row=r, column=n + 3, value=f"={chr(64 + n + 2)}{r}-{done}")
        ws.cell(row=r, column=n + 4, value=f'=SUMIFS({rng("review_h")},{live},{kc})')
        ws.cell(row=r, column=n + 5, value=f'=SUMIFS({rng("fix_h")},{live},{kc})')
        r += 1
    ws.cell(row=r, column=1, value="計")
    for j in range(2, len(heads) + 1):
        col = chr(64 + j)
        ws.cell(row=r, column=j, value=f"=SUM({col}{h + 1}:{col}{r - 1})")
    ST.excel_table(ws, h, 1, r, len(heads), id_col=None)
    for j in range(1, len(heads) + 1):
        ws.cell(row=r, column=j).font = _font(bold=True, color=ST.color("ink"))
    for x in range(h + 1, r + 1):
        for j in range(2, len(heads) + 1):
            c = ws.cell(row=x, column=j)
            c.alignment = Alignment(horizontal="right", vertical="top")
            c.number_format = "0.0#" if j > len(STATUSES) + 3 else "0"
    for j in range(1, len(heads) + 1):
        ws.cell(row=h, column=j).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[h].height = DL.row_height_pt(2, ST.pt("table", "excel"))
    # 重要度別の残り
    r2 = r + 2
    ST.excel_title(ws.cell(row=r2, column=1, value="重要度別の残り"))
    ws.merge_cells(start_row=r2, end_row=r2, start_column=1, end_column=4)
    ws.cell(row=r2 + 1, column=1, value="重要度")
    ws.cell(row=r2 + 1, column=2, value="残り")
    ws.cell(row=r2 + 1, column=3, value="うち修正依頼")
    rr = r2 + 2
    for lv in ["高", "中", "低", "（未記入）"]:
        ws.cell(row=rr, column=1, value=lv)
        sc = f'{rng("severity")},""' if lv == "（未記入）" else f'{rng("severity")},"{lv}"'
        open_ = f'{rng("status")},"<>完了",{rng("status")},"<>対応しない"'
        ws.cell(row=rr, column=2, value=f"=COUNTIFS({live},{sc},{open_})")
        ws.cell(row=rr, column=3, value=f'=COUNTIFS({live},{sc},{open_},{rng("kind")},"修正依頼")')
        rr += 1
    ST.excel_table(ws, r2 + 1, 1, rr - 1, 3, id_col=None)
    for x in range(r2 + 2, rr):
        for j in (2, 3):
            ws.cell(row=x, column=j).alignment = Alignment(horizontal="right", vertical="top")
    DL.print_setup(ws, None, ST.excel_page({"orientation": "landscape", "paper": "A4"}), freeze="A5")


def guide_sheet(wb) -> None:
    """記入のしかた: 列ごとに書くことと記入例、指摘の閉じ方、WBS とのつながり。"""
    from openpyxl.styles import Alignment
    ws = wb.create_sheet("記入のしかた")
    widths = [20, 60, 30]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + j)].width = w
    ST.excel_title(ws.cell(row=1, column=1, value="記入のしかた"))
    ws.merge_cells("A1:C1")
    flow = [("指摘の流れ: 客先がレビューして指摘を書く（対応ステータスは未着手）→ 開発側が直すか調べる（対応中）→ "
            "直して回答する（回答済）→ 客先が確かめる（確認待ち）→ 客先が完了確認日を入れて閉じる（完了）。"
            "直さないと客先が合意した指摘は「対応しない」で閉じる。"),
            "成果物の客先レビューは、この台帳の残り（完了・対応しない以外の指摘）が 0 件で完了とする。",
            ("WBS の L5「客先レビュー」は客先が指摘を起こす期間、「客先指摘の修正」は修正依頼を直して回答する期間で、"
            "台帳の残りが 0 件になったら完了にする。")]
    for i, t in enumerate(flow, 2):   # 段落ごとに 1 行（1 つのセルに長く折り返すと、行の高さの見積もりと描き手の折り返しがずれる）
        note(ws, i, t, 3, sum(widths))
    h = len(flow) + 3
    for j, t in enumerate(["列", "書くこと", "記入例"], 1):
        ws.cell(row=h, column=j, value=t)
    r = h + 1
    for k, label, _, _ in COLS:
        what, ex = GUIDE[k]
        ws.cell(row=r, column=1, value=label)
        ws.cell(row=r, column=2, value=what)
        ws.cell(row=r, column=3, value=ex)
        r += 1
    ST.excel_table(ws, h, 1, r - 1, 3, id_col=None)
    for x in range(h + 1, r):
        for j in (1, 2, 3):
            ws.cell(row=x, column=j).alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
    DL.fit_rows(ws, h + 1, r - 1)
    DL.print_setup(ws, (1, h), ST.excel_page({"orientation": "portrait", "paper": "A4"}), freeze=f"A{h + 1}")


def people_sheet(wb, people: list[tuple[str, str]]) -> None:
    """関係者: 指摘者・回答者・レビュー対応者の選択肢。人が足せる（名前つき範囲は値の数で伸び縮みする）。"""
    from openpyxl.styles import Alignment
    from openpyxl.workbook.defined_name import DefinedName
    ws = wb.create_sheet(PEOPLE_SHEET)
    w_a = max([16] + [DL.dwidth(n) + 1.5 for n, _ in people])
    w_b = min(40, max([24] + [DL.dwidth(f) + 1.5 for _, f in people]))
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = w_a, w_b
    ST.excel_title(ws.cell(row=1, column=1, value=PEOPLE_SHEET))
    ws.merge_cells("A1:B1")
    note(ws, 2, "指摘者・回答者・レビュー対応者は、この一覧から選ぶ（一覧に無い人は入れられない）。"
                "人が増えたら、一覧のすぐ下の行に間を空けずに足す。呼び名は WBS のチームと担当者と同じ短い呼び名。", 2, w_a + w_b)
    h = 4
    ws.cell(row=h, column=1, value="呼び名")
    ws.cell(row=h, column=2, value="元の呼び名")
    for i, (n, f) in enumerate(people, h + 1):
        ws.cell(row=i, column=1, value=n)
        ws.cell(row=i, column=2, value=f or None)
    last = h + len(people) + 20
    ST.excel_table(ws, h, 1, last, 2, id_col=None)
    for r in range(h + 1, last + 1):
        for c in (1, 2):
            ws.cell(row=r, column=c).alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
    DL.fit_rows(ws, h + 1, last)
    sq = quote(PEOPLE_SHEET)
    wb.defined_names[NAME_PEOPLE] = DefinedName(
        NAME_PEOPLE, attr_text=f"OFFSET({sq}!$A${h + 1},0,0,MAX(1,COUNTA({sq}!$A${h + 1}:$A$1000)),1)")
    DL.print_setup(ws, (1, h), ST.excel_page({"orientation": "portrait", "paper": "A4"}), freeze=f"A{h + 1}")


# ---------------------------------------------------------------- 全成果物の集計（台帳の値から作る）
def read(path: pathlib.Path) -> list[dict]:
    """台帳の指摘の行（指摘内容か No のある行）: [{キー: 値}]。見出しの行は見出しの文字で探す（列を足されても読める）。"""
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    if SHEET not in wb.sheetnames:
        return []
    ws = wb[SHEET]
    labels = {label: k for k, label, _, _ in COLS}
    rows = list(ws.iter_rows(values_only=True))
    key = lambda v: re.sub(r"\s+", "", str(v or ""))
    labels = {key(lb): k for lb, k in labels.items()}
    hi = next((i for i, r in enumerate(rows[:20]) if r and "指摘内容" in [key(x) for x in r]), None)
    if hi is None:
        return []
    cols = {j: labels[key(v)] for j, v in enumerate(rows[hi]) if key(v) in labels}
    out = []
    for r in rows[hi + 1:]:
        rec = {k: r[j] for j, k in cols.items() if j < len(r)}
        if rec.get("what") not in (None, "") or rec.get("no") not in (None, ""):
            out.append(rec)
    return out


def counts(rows: list[dict]) -> dict:
    def num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return 0.0
    live = [r for r in rows if r.get("what") not in (None, "")]
    return {
        "total": len(live),
        "kinds": {k: sum(1 for r in live if str(r.get("kind") or "") == k) for k in KINDS},
        "open": sum(1 for r in live if str(r.get("status") or "") not in CLOSED),
        "open_high": sum(1 for r in live if str(r.get("status") or "") not in CLOSED and str(r.get("severity") or "") == "高"),
        "closed": sum(1 for r in live if str(r.get("status") or "") in CLOSED),
        "review_h": sum(num(r.get("review_h")) for r in live),
        "fix_h": sum(num(r.get("fix_h")) for r in live),
        "spread": sum(1 for r in live if str(r.get("spread") or "") == "有"),
    }


def summarize(folder: pathlib.Path, docs: list[dict], today: str = "") -> pathlib.Path:
    """全成果物の台帳を並べた集計（値）。render.py を回すたびに作り直す（PJ 管理の報告に使う）。"""
    import render_forms
    from openpyxl import Workbook
    from openpyxl.styles import Alignment
    wb = Workbook()
    ST.excel_workbook(wb)
    ws = wb.active
    ws.title = "集計"
    heads = ["成果物", "成果物 ID", "指摘の数"] + KINDS + ["残り", "うち重要度が高", "閉じた数", "横展開あり",
                                                   "レビュー工数（時間）", "指摘修正工数（時間）"]
    widths = [28, 11, 7] + [8] * len(KINDS) + [7, 12, 7, 8, 11, 11]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + j)].width = w
    ST.excel_title(ws.cell(row=1, column=1, value="レビュー指摘の集計（全成果物）"))
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(heads))
    note(ws, 2, "成果物ごとのレビュー指摘表（このファイルと同じフォルダの台帳）の値を数えた。台帳を直した後に文書を作り直すと、"
                "この表も作り直す。指摘の数は指摘内容のある行、残りは対応ステータスが完了・対応しない以外の件数。", len(heads), sum(widths))
    h = 4
    for j, t in enumerate(heads, 1):
        ws.cell(row=h, column=j, value=head(t, widths[j - 1]))
    r = h + 1
    for d in docs:
        p = existing(folder, str(d["id"]))
        c = counts(read(p)) if p else counts([])
        vals = [d.get("name"), d["id"], c["total"]] + [c["kinds"][k] for k in KINDS] + \
               [c["open"], c["open_high"], c["closed"], c["spread"], c["review_h"], c["fix_h"]]
        for j, v in enumerate(vals, 1):
            ws.cell(row=r, column=j, value=v)
        r += 1
    ws.cell(row=r, column=1, value="計")
    for j in range(3, len(heads) + 1):
        col = chr(64 + j)
        ws.cell(row=r, column=j, value=f"=SUM({col}{h + 1}:{col}{r - 1})" if r > h + 1 else 0)
    ST.excel_table(ws, h, 1, r, len(heads), id_col=None)
    for j in range(1, len(heads) + 1):
        ws.cell(row=h, column=j).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.cell(row=r, column=j).font = _font(bold=True, color=ST.color("ink"))
    for x in range(h + 1, r + 1):
        for j in range(3, len(heads) + 1):
            c = ws.cell(row=x, column=j)
            c.alignment = Alignment(horizontal="right", vertical="top")
            c.number_format = "0.0#" if j > len(heads) - 2 else "0"
    ws.row_dimensions[h].height = DL.row_height_pt(2, ST.pt("table", "excel"))
    DL.fit_rows(ws, h + 1, r, [1])
    DL.print_setup(ws, (1, h), ST.excel_page({"orientation": "landscape", "paper": "A4"}), freeze=f"C{h + 1}")
    render_forms.source_sheet(wb, "本表は成果物ごとのレビュー指摘表（Excel の台帳）の値を数えて作った。", {"date": today or "—", "revisions": None})
    render_forms.finish_book(wb, {})
    path = folder / SUMMARY_FILE
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    wb.save(path)
    render_forms.fix_zip(path, render_forms.stamp(today))
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", help="作る xlsx")
    ap.add_argument("--name", default="業務要件定義書")
    ap.add_argument("--id", default="DOC-R01")
    a = ap.parse_args(argv)
    p = pathlib.Path(a.out)
    if p.exists():
        print(f"review_sheet: {p} はもうある（上書きしない）")
        return 1
    build(p, {"id": a.id, "name": a.name}, [("開発側の PM", ""), ("情報システム部", "")])
    print(f"review_sheet: {p} を作った")
    return 0


if __name__ == "__main__":
    sys.exit(main())
