#!/usr/bin/env python3
"""review_sheet — 客先のレビュー指摘表（DOC-P15。成果物ごとの Excel の台帳。2026-12-20 オーナー指摘 111）。

台帳は Excel で、客先とは共有の場（SharePoint 等）で回す（オーナー 2026-12-20 夜）。リポジトリに置くのは空の雛形だけで、
共有の場から落とした台帳を取込の置き場所に置くと、このハーネスで「確認」と「取込」ができる。

置き場所（deliverables/10-pm/_review/。名前が _ で始まるので render.py の作り直し・--check・Pages の外）:
- 雛形/DOC-P15_レビュー指摘表_{成果物 ID}_{成果物のファイル名}.xlsx: 空の雛形。render.py が無いときだけ作る（上書きしない）。
  これを共有の場に置いて客先と回す。台帳自身の ID で始める（「DOC-R01*」で成果物のファイルを探す道具や人が拾わないように）
- 取り込んだ台帳/: import --apply が置く、成果物ごとに最新の台帳（人は直さない。直すのは共有の場の台帳）
- DOC-P15_レビュー指摘の集計.xlsx: 全成果物を並べた集計。import --apply が取り込んだ台帳から作り直す
- README.md: 上の説明

取込の置き場所: deliverables/_incoming/review/ に、共有の場から落とした台帳（成果物ごとの xlsx）を置く。
台帳の成果物は、ファイル名の成果物 ID か、指摘のシートの「対象の成果物」の欄の（DOC-…）で決める。

  uv run python tools/review_sheet.py check            # 確認: 置いた台帳を検査して一覧を出す（out/intake/review/check.md）
  uv run python tools/review_sheet.py import           # 取込の案: 集計・WBS の案・対応が要る指摘の一覧（out/intake/review/plan.md・pr.md）
  uv run python tools/review_sheet.py import --apply   # 取込: 台帳を「取り込んだ台帳」に置き、集計を作り直し、WBS の当たる行だけを
                                                       # plan.yaml に書き、文書を作り直し、置いた台帳を _incoming/done/{日時}/review/ に移す
  uv run python tools/review_sheet.py new OUT.xlsx     # 空の台帳を 1 つ作る（試し）

更新は影響のある所だけ（オーナー 2026-12-20）: WBS はその台帳の成果物に当たる行の「客先レビュー」「客先指摘の修正」の L5 だけで、
人が書いた実績・状況は上書きしない。書いた後に読み直し、狙った行の他が変わっていないことを確かめる（確かめられなければ書かない）。
対応が要る指摘の一覧に付ける原本の項目の候補は、該当箇所から根拠を示せるもの（該当箇所の ID がその項目の id・章の番号が目録でその原本から作る章）だけ。

台帳のシート（2026-12-21 オーナー指摘で形を変えた。前の形の台帳も見出しの名前で読める）:
- 指摘: 上にヘッダの欄（レビュー者〔発注元。5 行〕・指摘対応者〔開発側。5 行〕・起票日・レビュー日・完了日・レビュー工数・対応工数）、
  下に 1 行 1 指摘の表（No・指摘箇所・指摘内容・レビュー者 ｜ 対応内容・指摘対応者・対応ステータス）。発注元が書く欄と開発側が書く欄で
  見出しの色を分ける（発注元は濃い藍に白の字・開発側は薄い藍に墨の字。印刷しても濃さで分かる）。人は「関係者」のシートの一覧から選ぶ
- 集計: 対応ステータスごとの件数と残り（完了と対応しない以外）・指摘対応者ごとの残り・ヘッダの日付と工数（数式）
- 記入のしかた: 欄ごとに書く側・書くことと記入例、指摘の閉じ方、WBS とのつながり
- 関係者: 人の一覧（関係者の短い呼び名と PJ の体制の個人）。人が足せる（名前つき範囲は値の数で伸び縮みする）
- 出典と生成・リスト（隠す。決まった一覧）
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
TEMPLATE_DIR = "雛形"
RECEIVED_DIR = "取り込んだ台帳"
INCOMING = "deliverables/_incoming/review"
DONE = "deliverables/_incoming/done"   # 取り込んだ後は done/{日時}/review/（doc_import・議事録・問合せの回答と同じ形）
PLAN_DIR = "out/intake/review"
ANSWER_DAYS = 5   # 指摘に対応内容が無いまま、起票日（無ければレビュー日）からこの日数を過ぎたら確認の指摘（RV5）
README = """# 客先のレビュー指摘表（DOC-P15）

この下は、生成器と取込の道具（`tools/review_sheet.py`）が置くフォルダである。人はここを直さない。

| 置き場所 | 中身 |
|---|---|
| `雛形/` | **空の雛形**（成果物ごと）。`render.py` が無いときだけ作る。これを共有の場（SharePoint 等）に置いて客先と回す |
| `取り込んだ台帳/` | 共有の場から落として取り込んだ、成果物ごとに最新の台帳（`review_sheet.py import --apply` が置く） |
| `DOC-P15_レビュー指摘の集計.xlsx` | 全成果物を並べた集計。取り込むたびに作り直す |

**実際の台帳は共有の場で回す。** ここの雛形に指摘を書いても、どこにも反映されない。

取り込むとき:

1. 共有の場から台帳（成果物ごとの xlsx）を落とし、`deliverables/_incoming/review/` に置く
2. `uv run python tools/review_sheet.py check` で確認する（欠け・閉じ方・回答の遅れ・列のずれ など）
3. `uv run python tools/review_sheet.py import` で案を見る（集計・WBS の案・対応が要る指摘）
4. `uv run python tools/review_sheet.py import --apply` で取り込む（置いた台帳は `deliverables/_incoming/done/{日時}/review/` に移る）
"""
SHEET = "指摘"
PEOPLE_SHEET = "関係者"
NAME_PEOPLE = "L_review_people"

KINDS = ["修正依頼", "質問", "要望", "確認"]   # 前の形の台帳の「指摘ステータス」（読むだけ）
STATUSES = ["未着手", "対応中", "回答済", "確認待ち", "完了", "対応しない"]
CLOSED = ("完了", "対応しない")
SPREAD = ["有", "無"]
DEFAULT_LISTS = {
    "review_status": {"label": "レビュー指摘の対応ステータス", "values": STATUSES},
    # 前の形の台帳の確認だけに使う（新しい形の台帳には列が無い）
    "review_kind": {"label": "指摘ステータス（指摘の区分）", "values": KINDS},
    "level3": {"label": "高・中・低", "values": ["高", "中", "低"]},
    "review_spread": {"label": "横展開の有無", "values": SPREAD},
}

# 書く側（2026-12-21 オーナー指摘「レビュー者（発注元）と指摘対応者（開発側）で表のヘッダの色分けてほしい」）
CUSTOMER, VENDOR = "発注元", "開発側"
SIDE_FILL = {CUSTOMER: "indigo", VENDOR: "indigo_light"}   # style.yaml の色。濃さが違うので白黒の印刷でも分かる
SIDE_INK = {CUSTOMER: "white", VENDOR: "ink"}
SIDE_BAND = {CUSTOMER: "発注元（レビュー者）が書く", VENDOR: "開発側（指摘対応者）が書く"}

# 表の列: (キー, 見出し, 幅, 種類)。種類: text・date・hours・int・list:{一覧}・person。発注元が書く列が左、開発側が書く列が右
COLS = [
    ("no", "No", 6, "int"),
    ("where", "指摘箇所", 26, "text"),
    ("what", "指摘内容", 44, "text"),
    ("by", "レビュー者", 14, "person"),
    ("answer", "対応内容", 44, "text"),
    ("handler", "指摘対応者", 14, "person"),
    ("status", "対応ステータス", 12, "list:review_status"),
]
SIDE = {"no": CUSTOMER, "where": CUSTOMER, "what": CUSTOMER, "by": CUSTOMER, "answer": VENDOR, "handler": VENDOR, "status": VENDOR}
C = {k: i for i, (k, _, _, _) in enumerate(COLS, 1)}
SPLIT = C["answer"]   # 開発側の欄の始まりの列

# 前の形の台帳（2026-12-20 の 19 列）の見出し → キー。取り込みと確認のために読む（壊さない）。
# 同じキーの新しい見出し（指摘箇所・レビュー者・対応内容・指摘対応者）は、前の見出し（該当指摘箇所・指摘者（客先）・
# 指摘内容に関する回答・レビュー対応者）でも当たる
LEGACY = {
    "成果物の版": "version", "レビュー確認日": "found", "起票日": "raised", "指摘者（客先）": "by", "指摘ステータス": "kind",
    "重要度": "severity", "該当指摘箇所": "where", "指摘内容に関する回答": "answer", "回答者": "answerer", "回答日": "answered",
    "レビュー対応者": "handler", "レビュー工数（時間）": "review_h", "指摘修正工数（時間）": "fix_h", "横展開の有無": "spread",
    "横展開先": "spread_to", "完了確認日": "closed",
}

# ヘッダの欄（表の上）: (キー, 見出し, 種類, 行の数, 書く側)。工数は表の行から足さず、人がヘッダに入れる（オーナー 2026-12-21）
HEAD_FIELDS = [
    ("reviewers", "レビュー者（発注元）", "person", 5, CUSTOMER),
    ("raised", "起票日", "date", 1, CUSTOMER),
    ("reviewed", "レビュー日", "date", 1, CUSTOMER),
    ("completed", "完了日", "date", 1, CUSTOMER),
    ("review_h", "レビュー工数（時間）", "hours", 1, CUSTOMER),
    ("handlers", "指摘対応者（開発側）", "person", 5, VENDOR),
    ("fix_h", "対応工数（時間）", "hours", 1, VENDOR),
]
HF = {k: (lb, kind, n, side) for k, lb, kind, n, side in HEAD_FIELDS}
BAND = 5            # 書く側の帯（ヘッダの欄の上）
HTOP = BAND + 1     # ヘッダの欄の最初の行
PEOPLE_N = 5        # レビュー者・指摘対応者の行の数（オーナー「複数人選択出来るよう 5 行くらい」）
HEAD = HTOP + PEOPLE_N + 4 + 2   # 表の見出しの行（ヘッダの欄 9 行 → 空き 1 行 → 帯 1 行 → 見出し）
FIRST = HEAD + 1
ROWS = 300          # 入力規則・書式・数式を付ける行の数（足りなければ行を挿入すると範囲が広がる）
DATE_FMT = "yyyy/m/d"


def head_cells() -> dict[str, list[str]]:
    """ヘッダの欄の値のセル（キー → ['C6', …]）。発注元の欄は C:D、開発側の欄は F:G（左のセルに値を入れる）。"""
    from openpyxl.utils import get_column_letter
    out: dict[str, list[str]] = {}
    row = {CUSTOMER: HTOP, VENDOR: HTOP}
    col = {CUSTOMER: get_column_letter(3), VENDOR: get_column_letter(SPLIT + 1)}
    for k, _, _, n, side in HEAD_FIELDS:
        out[k] = [f"{col[side]}{row[side] + i}" for i in range(n)]
        row[side] += n
    return out


# 欄ごとに書くことと記入例（記入のしかたのシート。台帳の本体には例の行を入れない）
GUIDE = {
    "reviewers": ("レビューした発注元の人（関係者の一覧から選ぶ。5 人まで）", "情報システム部"),
    "raised": ("この台帳に指摘を書き始めた日（起票した日）", "2027/4/13"),
    "reviewed": ("発注元が成果物をレビューした日（会議で見たならその日）", "2027/4/12"),
    "completed": ("全部の指摘を閉じた日（発注元が確かめた日。残りが 0 件になったら入れる）", "2027/4/20"),
    "review_h": ("この成果物のレビューにかけた時間の合計（時間。発注元の人の合計）", "3"),
    "handlers": ("指摘を直す・答える開発側の人（関係者の一覧から選ぶ。5 人まで）", "要件定義チーム"),
    "fix_h": ("指摘を直す・答えるのにかけた時間の合計（時間。開発側の人の合計）", "8"),
    "no": ("指摘の番号。台帳の中で重ならない数（1 から）", "1"),
    "where": ("章・節・表の行の ID など、どこへの指摘か", "3-2 受注の登録の流れ・手順 4"),
    "what": ("指摘の中身（発注元の言葉のまま）", "返品の受注の手順が無い"),
    "by": ("その指摘をしたレビュー者（関係者の一覧から選ぶ）", "情報システム部"),
    "answer": ("開発側の対応。直す・直さない・答えの中身と、その理由", "手順 4 の後に返品の受付を足す（0.4 版）"),
    "handler": ("その指摘を直す・答える開発側の人（関係者の一覧から選ぶ）", "要件定義チーム"),
    "status": ("未着手 → 対応中 → 回答済（直して答えた）→ 確認待ち（発注元の確かめ）→ 完了。直さないと合意したものは対応しない", "確認待ち"),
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
    """台帳が無い成果物にだけ空の台帳を作る。([全部の台帳], [今回作った台帳])。ある台帳は書かない。
    ただし前の形の空の雛形（19 列で、行もヘッダの値も無いもの。生成器が作ったまま）は新しい形で作り直す（2026-12-21 に形を変えたため。
    人が何か書いた雛形は作り直さない）。"""
    folder.mkdir(parents=True, exist_ok=True)
    allp, new = [], []
    for d in docs:
        p = existing(folder, str(d["id"]))
        if p is not None and stale_template(p):
            p.unlink()
            p = None
        if p is None:
            p = folder / file_name(d)
            build(p, d, people, lists, today)
            new.append(p)
        allp.append(p)
    return allp, new


def stale_template(p: pathlib.Path) -> bool:
    """前の形の空の雛形か（見出しが前の形で、指摘の行が無い）。読めない台帳は作り直さない。"""
    pr = parse(p)
    return not pr["error"] and pr["legacy"] and not pr["rows"]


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
    render_forms.source_sheet(wb, f"本表は「{d.get('name')}」の客先レビューの指摘の台帳の雛形で、生成器が作った。共有の場（SharePoint 等）"
                                  "に置いて客先と回し、行は人が書く。集計のシートは数式で、指摘の行を直すと変わる。",
                              {"date": today or "—", "revisions": None})
    render_forms.finish_book(wb, {})
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    wb.save(path)
    render_forms.fix_zip(path, render_forms.stamp(today))


def _side_cell(c, side: str, bold: bool = True) -> None:
    """書く側の色の見出しのセル（発注元は濃い藍に白の字・開発側は薄い藍に墨の字）。"""
    from openpyxl.styles import PatternFill
    ST.excel_header(c)
    c.fill = PatternFill("solid", fgColor=ST.color(SIDE_FILL[side]))
    c.font = _font(bold=bold, color=ST.color(SIDE_INK[side]))


def _band(ws, r: int) -> None:
    """書く側の帯（発注元の列の上・開発側の列の上）。色だけに頼らず、文字でも書く側を示す。"""
    from openpyxl.styles import Alignment
    for side, c0, c1 in ((CUSTOMER, 1, SPLIT - 1), (VENDOR, SPLIT, len(COLS))):
        c = ws.cell(row=r, column=c0, value=SIDE_BAND[side])
        for j in range(c0, c1 + 1):
            _side_cell(ws.cell(row=r, column=j), side)
        c.alignment = Alignment(horizontal="center", vertical="center")
        ws.merge_cells(start_row=r, end_row=r, start_column=c0, end_column=c1)


def head_block(ws) -> None:
    """ヘッダの欄（表の上）: 発注元の欄は A:B に見出し・C:D に値、開発側の欄は E に見出し・F:G に値。人の欄は 5 行。"""
    from openpyxl.styles import Alignment, Border, Side
    from openpyxl.utils import coordinate_to_tuple
    _band(ws, BAND)
    line = Side(style="thin", color=ST.color("rule"))
    lab_cols = {CUSTOMER: (1, 2), VENDOR: (SPLIT, SPLIT)}
    val_end = {CUSTOMER: SPLIT - 1, VENDOR: len(COLS)}
    cells = head_cells()
    for k, lb, kind, n, side in HEAD_FIELDS:
        r0, _ = coordinate_to_tuple(cells[k][0])
        l0, l1 = lab_cols[side]
        c = ws.cell(row=r0, column=l0, value=lb)
        for rr in range(r0, r0 + n):
            for j in range(l0, l1 + 1):
                _side_cell(ws.cell(row=rr, column=j), side)
        c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        if n > 1 or l1 > l0:
            ws.merge_cells(start_row=r0, end_row=r0 + n - 1, start_column=l0, end_column=l1)
        for ref in cells[k]:
            r, cc = coordinate_to_tuple(ref)
            for j in range(cc, val_end[side] + 1):
                v = ws.cell(row=r, column=j)
                v.border = Border(top=line, bottom=line, left=line if j == cc else None, right=line if j == val_end[side] else None)
                v.font = _font(color=ST.color("ink"))
            v0 = ws.cell(row=r, column=cc)
            v0.alignment = Alignment(horizontal="right" if kind == "hours" else "center" if kind == "date" else "left", vertical="center")
            if kind == "date":
                v0.number_format = DATE_FMT
            elif kind == "hours":
                v0.number_format = "0.0#"
            ws.merge_cells(start_row=r, end_row=r, start_column=cc, end_column=val_end[side])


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
    ws.merge_cells(start_row=2, end_row=2, start_column=3, end_column=len(COLS))
    note(ws, 3, "上のヘッダの欄にレビュー者・指摘対応者・日付・工数を、下の表に 1 行 1 指摘を書く。濃い藍の欄は発注元（レビュー者）が、"
                "薄い藍の欄は開発側（指摘対応者）が書く。人は「関係者」のシートの一覧から、対応ステータスは一覧から選ぶ。工数は時間で書く。"
                "指摘は、対応ステータスを完了か対応しない（発注元が合意したもの）にして閉じる。全部を閉じたらヘッダの完了日を入れる。"
                "閉じた行は灰色になる。書き方と記入例は「記入のしかた」のシートにある。", len(COLS), width)
    for j, (k, label, w, _) in enumerate(COLS, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    head_block(ws)
    _band(ws, HEAD - 1)
    for j, (k, label, w, _) in enumerate(COLS, 1):
        ws.cell(row=HEAD, column=j, value=head(label, w))
    ST.excel_table(ws, HEAD, 1, last, len(COLS), id_col=None)
    for j, (k, _, _, _) in enumerate(COLS, 1):
        _side_cell(ws.cell(row=HEAD, column=j), SIDE[k])
    for r in range(FIRST, last + 1):
        for j, (k, _, _, kind) in enumerate(COLS, 1):
            c = ws.cell(row=r, column=j)
            # 番号・一覧から選ぶ値は中央、文と人は左
            h = "center" if kind == "int" or kind.startswith("list:") else "left"
            c.alignment = Alignment(horizontal=h, vertical="top", wrap_text=kind in ("text", "person"))
    for j, (_, label, w, _) in enumerate(COLS, 1):
        ws.cell(row=HEAD, column=j).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[HEAD].height = DL.row_height_pt(max(sum(DL.lines_needed(x, w) for x in head(lb, w).split("\n"))
                                                          for _, lb, w, _ in COLS), ST.pt("table", "excel"))
    # 入力規則: 一覧（隠したシート「リスト」）・人（関係者のシート）・日付・時間・番号
    for k, _, _, kind in COLS:
        if kind.startswith("list:"):
            DL.add_dropdown(wb, ws, C[k], FIRST, last, kind[5:], lists)
    people_dv = DataValidation(type="list", formula1=NAME_PEOPLE, allow_blank=True, showErrorMessage=True, errorStyle="stop",
                               errorTitle="一覧に無い人", showInputMessage=False,
                               error=f"「{PEOPLE_SHEET}」のシートの一覧にある人を選んでください（無ければ一覧に足してから選ぶ）。")
    date_dv = DataValidation(type="date", operator="greaterThan", formula1="DATE(2000,1,1)", allow_blank=True, showErrorMessage=True,
                             errorStyle="stop", errorTitle="日付ではない", error="日付（例 2027/4/1）を入れてください。")
    hours_dv = DataValidation(type="decimal", operator="between", formula1="0", formula2="10000", allow_blank=True, showErrorMessage=True,
                              errorStyle="stop", errorTitle="時間ではない", error="時間を 0 以上の数で入れてください（例 1.5）。")
    int_dv = DataValidation(type="whole", operator="greaterThan", formula1="0", allow_blank=True, showErrorMessage=True,
                            errorStyle="stop", errorTitle="番号ではない", error="1 以上の整数を入れてください。")
    cells = head_cells()
    for dv, kind in ((people_dv, "person"), (date_dv, "date"), (hours_dv, "hours"), (int_dv, "int")):
        for k, _, _, kd in COLS:
            if kd == kind:
                dv.add(f"{_L(k)}{FIRST}:{_L(k)}{last}")
        for k, _, kd, _, _ in HEAD_FIELDS:
            if kd == kind:
                for ref in cells[k]:
                    dv.add(ref)
        if dv.sqref.ranges:
            ws.add_data_validation(dv)
    # 閉じた行（完了・対応しない）は灰色の字。番号が重なる・全部閉じたのに完了日が無い は印の塗り
    st, no = f"${_L('status')}{FIRST}", f"${_L('no')}{FIRST}"
    gray = DifferentialStyle(font=_dxf_font("gray"))
    warn = DifferentialStyle(fill=_dxf_fill("warn"), font=_dxf_font("ng", True))
    end = get_column_letter(len(COLS))
    stc, whc = f"${_L('status')}${FIRST}:${_L('status')}${last}", f"${_L('what')}${FIRST}:${_L('what')}${last}"
    comp = cells["completed"][0]
    ws.conditional_formatting.add(comp, Rule(
        type="expression", formula=[(f'AND(COUNTIF({whc},"<>")>0,COUNTIFS({whc},"<>",{stc},"<>完了",{stc},"<>対応しない")=0,'
                                     f'NOT(ISNUMBER({comp})))')], dxf=warn, stopIfTrue=True))
    ws.conditional_formatting.add(f"{_L('no')}{FIRST}:{_L('no')}{last}", Rule(
        type="expression", formula=[f'AND({no}<>"",COUNTIF(${_L("no")}${FIRST}:${_L("no")}${last},{no})>1)'], dxf=warn, stopIfTrue=True))
    ws.conditional_formatting.add(f"A{FIRST}:{end}{last}", Rule(
        type="expression", formula=[f'OR({st}="完了",{st}="対応しない")'], dxf=gray))
    ws.auto_filter.ref = f"A{HEAD}:{end}{last}"
    # 印刷の見出しは帯と表の見出しの 2 行だけ（ヘッダの欄は 1 頁目に 1 回）。画面は表の見出しまでを固定する（ヘッダの欄も見えたまま）
    DL.print_setup(ws, (HEAD - 1, HEAD), ST.excel_page({"orientation": "landscape", "paper": "A3"}), freeze=f"B{FIRST}")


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
    """集計（数式）: 対応ステータスごとの件数と残り、指摘対応者ごとの残り、ヘッダの日付と工数。
    数える行 = 指摘内容のある行。残り = 対応ステータスが完了・対応しない以外（品質の目標「文書の指摘の残り」の数え方）。"""
    from openpyxl.styles import Alignment
    ws = wb.create_sheet("集計")
    widths = [26, 13, 10, 10]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + j)].width = w
    ST.excel_title(ws.cell(row=1, column=1, value=f"{d.get('name')} のレビュー指摘の集計"))
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(widths))
    note(ws, 2, "「指摘」のシートの表の行を数えた（指摘内容のある行）。残りは対応ステータスが完了・対応しない以外の件数で、"
                "成果物の客先レビューは残りが 0 件で完了とする。日付と工数は「指摘」のシートのヘッダの欄の値。", len(widths), sum(widths))
    live = f'{rng("what")},"<>"'
    sq = quote(SHEET)
    cells = head_cells()
    # 対応ステータスごとの件数
    h = 4
    for j, t in enumerate(["対応ステータス", "件数"], 1):
        ws.cell(row=h, column=j, value=t)
    r = h + 1
    for s_ in STATUSES:
        ws.cell(row=r, column=1, value=s_)
        ws.cell(row=r, column=2, value=f'=COUNTIFS({live},{rng("status")},"{s_}")')
        r += 1
    ws.cell(row=r, column=1, value="（未記入）")
    ws.cell(row=r, column=2, value=f'=COUNTIFS({live},{rng("status")},"")')
    r += 1
    ws.cell(row=r, column=1, value="計")
    ws.cell(row=r, column=2, value=f"=COUNTIFS({live})")
    total = r
    r += 1
    ws.cell(row=r, column=1, value="残り（完了・対応しない以外）")
    done = "-".join(f"B{h + 1 + STATUSES.index(x)}" for x in CLOSED)
    ws.cell(row=r, column=2, value=f"=B{total}-{done}")
    ST.excel_table(ws, h, 1, r, 2, id_col=None)
    for x in (total, r):
        for j in (1, 2):
            ws.cell(row=x, column=j).font = _font(bold=True, color=ST.color("ink"))
    for x in range(h + 1, r + 1):
        ws.cell(row=x, column=2).alignment = Alignment(horizontal="right", vertical="top")
        ws.cell(row=x, column=2).number_format = "0"
    # 指摘対応者ごとの件数と残り（ヘッダの指摘対応者の欄の人）
    r2 = r + 2
    ST.excel_title(ws.cell(row=r2, column=1, value="指摘対応者ごと"))
    ws.merge_cells(start_row=r2, end_row=r2, start_column=1, end_column=3)
    for j, t in enumerate(["指摘対応者", "件数", "残り"], 1):
        ws.cell(row=r2 + 1, column=j, value=t)
    rr = r2 + 2
    open_ = f'{rng("status")},"<>完了",{rng("status")},"<>対応しない"'
    for ref in cells["handlers"]:
        a = f"{sq}!{ref}"
        ws.cell(row=rr, column=1, value=f'=IF({a}="","",{a})')
        ws.cell(row=rr, column=2, value=f'=IF({a}="","",COUNTIFS({live},{rng("handler")},{a}))')
        ws.cell(row=rr, column=3, value=f'=IF({a}="","",COUNTIFS({live},{rng("handler")},{a},{open_}))')
        rr += 1
    ws.cell(row=rr, column=1, value="（未記入）")
    ws.cell(row=rr, column=2, value=f'=COUNTIFS({live},{rng("handler")},"")')
    ws.cell(row=rr, column=3, value=f'=COUNTIFS({live},{rng("handler")},"",{open_})')
    ST.excel_table(ws, r2 + 1, 1, rr, 3, id_col=None)
    for x in range(r2 + 2, rr + 1):
        for j in (2, 3):
            ws.cell(row=x, column=j).alignment = Alignment(horizontal="right", vertical="top")
    # ヘッダの日付と工数
    r3 = rr + 2
    ST.excel_title(ws.cell(row=r3, column=1, value="日付と工数（ヘッダの欄）"))
    ws.merge_cells(start_row=r3, end_row=r3, start_column=1, end_column=3)
    for j, t in enumerate(["項目", "値", "書く側"], 1):
        ws.cell(row=r3 + 1, column=j, value=t)
    r4 = r3 + 2
    for k in ("raised", "reviewed", "completed", "review_h", "fix_h"):
        lb, kind, _, side = HF[k]
        ws.cell(row=r4, column=1, value=lb)
        c = ws.cell(row=r4, column=2, value=f'=IF({sq}!{cells[k][0]}="","",{sq}!{cells[k][0]})')
        c.number_format = DATE_FMT if kind == "date" else "0.0#"
        c.alignment = Alignment(horizontal="right", vertical="top")
        ws.cell(row=r4, column=3, value=side).alignment = Alignment(horizontal="center", vertical="top")
        r4 += 1
    ST.excel_table(ws, r3 + 1, 1, r4 - 1, 3, id_col=None)
    for j in range(1, 4):
        for hh in (h, r2 + 1, r3 + 1):
            ws.cell(row=hh, column=j).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    DL.print_setup(ws, None, ST.excel_page({"orientation": "portrait", "paper": "A4"}), freeze="A5")


def guide_sheet(wb) -> None:
    """記入のしかた: 欄ごとに書く側・書くことと記入例、指摘の閉じ方、WBS とのつながり。"""
    from openpyxl.styles import Alignment
    ws = wb.create_sheet("記入のしかた")
    widths = [28, 10, 52, 26]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + j)].width = w
    ST.excel_title(ws.cell(row=1, column=1, value="記入のしかた"))
    ws.merge_cells("A1:D1")
    flow = [("指摘の流れ: 発注元がレビューして指摘を書く（対応ステータスは未着手）→ 開発側が直すか調べる（対応中）→ "
            "直して対応内容を書く（回答済）→ 発注元が確かめる（確認待ち）→ 発注元が完了にして閉じる。"
            "直さないと発注元が合意した指摘は「対応しない」で閉じる。全部を閉じたら、ヘッダの完了日を入れる。"),
            "成果物の客先レビューは、この台帳の残り（完了・対応しない以外の指摘）が 0 件で完了とする。",
            ("WBS の L5「客先レビュー」は発注元が指摘を起こす期間（レビュー日・起票日）、「客先指摘の修正」は指摘を直して"
            "対応内容を書く期間で、台帳の残りが 0 件になり完了日を入れたら完了にする。"),
            "欄の色: 濃い藍の欄は発注元（レビュー者）が、薄い藍の欄は開発側（指摘対応者）が書く。"]
    for i, t in enumerate(flow, 2):   # 段落ごとに 1 行（1 つのセルに長く折り返すと、行の高さの見積もりと描き手の折り返しがずれる）
        note(ws, i, t, 4, sum(widths))
    h = len(flow) + 3
    for j, t in enumerate(["欄", "書く側", "書くこと", "記入例"], 1):
        ws.cell(row=h, column=j, value=t)
    r = h + 1
    rows = [(lb + ("（ヘッダ・5 行）" if n > 1 else "（ヘッダ）"), side, k) for k, lb, _, n, side in HEAD_FIELDS] + \
           [(lb + "（表）", SIDE[k], k) for k, lb, _, _ in COLS]
    for lb, side, k in rows:
        what, ex = GUIDE[k]
        ws.cell(row=r, column=1, value=lb)
        ws.cell(row=r, column=2, value=side)
        ws.cell(row=r, column=3, value=what)
        ws.cell(row=r, column=4, value=ex)
        r += 1
    ST.excel_table(ws, h, 1, r - 1, 4, id_col=None)
    for x in range(h + 1, r):
        for j in (1, 2, 3, 4):
            ws.cell(row=x, column=j).alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
        side = ws.cell(row=x, column=2).value
        _side_cell(ws.cell(row=x, column=2), side, bold=False)   # 書く側の欄は表の見出しと同じ色
        ws.cell(row=x, column=2).alignment = Alignment(horizontal="center", vertical="top")
    DL.fit_rows(ws, h + 1, r - 1)
    DL.print_setup(ws, (1, h), ST.excel_page({"orientation": "portrait", "paper": "A4"}), freeze=f"A{h + 1}")


def people_sheet(wb, people: list[tuple[str, str]]) -> None:
    """関係者: レビュー者・指摘対応者の選択肢。人が足せる（名前つき範囲は値の数で伸び縮みする）。"""
    from openpyxl.styles import Alignment
    from openpyxl.workbook.defined_name import DefinedName
    ws = wb.create_sheet(PEOPLE_SHEET)
    w_a = max([16] + [DL.dwidth(n) + 1.5 for n, _ in people])
    w_b = min(40, max([24] + [DL.dwidth(f) + 1.5 for _, f in people]))
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = w_a, w_b
    ST.excel_title(ws.cell(row=1, column=1, value=PEOPLE_SHEET))
    ws.merge_cells("A1:B1")
    note(ws, 2, "レビュー者・指摘対応者は、この一覧から選ぶ（一覧に無い人は入れられない）。"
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
def _key(v) -> str:
    return re.sub(r"\s+", "", str(v or ""))


def parse(path: pathlib.Path) -> dict:
    """台帳を読む: {rows: [{_row: Excel の行, キー: 値}], head: 見出しの行, missing: 雛形にあって無い列, extra: 雛形に無い列,
    fields: ヘッダの欄の値 {キー: 値（人の欄は値の並び）}, field_rows: {キー: Excel の行}, legacy: 前の形の台帳か,
    target: 「対象の成果物」の欄の文字, error: 読めないわけ}。列は見出しの文字で探す（並べ替え・列の追加があっても読める）。
    前の形の台帳（2026-12-20 の 19 列）も見出しの名前で読む（LEGACY）。"""
    from openpyxl import load_workbook
    out = {"rows": [], "head": None, "missing": [], "extra": [], "keys": [], "fields": {}, "field_rows": {}, "legacy": False, "target": "",
           "error": ""}
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except Exception as e:   # noqa: BLE001  壊れた xlsx・別の形式
        out["error"] = f"Excel として読めない（{type(e).__name__}）"
        return out
    if SHEET not in wb.sheetnames:
        out["error"] = f"「{SHEET}」のシートが無い"
        return out
    rows = list(wb[SHEET].iter_rows(values_only=True))
    labels = {_key(lb): k for k, lb, _, _ in COLS}
    legacy = {_key(lb): k for lb, k in LEGACY.items()}
    hi = next((i for i, r in enumerate(rows[:40]) if r and "指摘内容" in [_key(x) for x in r]), None)
    if hi is None:
        out["error"] = "見出しの行（「指摘内容」の列）が見つからない"
        return out
    for r in rows[:hi]:
        t = " ".join(str(x) for x in r or [] if x not in (None, ""))
        if "（DOC-" in t:
            out["target"] = t
    out["head"] = hi + 1
    seen = [_key(v) for v in rows[hi]]
    cols: dict[int, str] = {}
    for j, v in enumerate(seen):
        k = labels.get(v) or legacy.get(v)
        if k and k not in cols.values():
            cols[j] = k
    got = set(cols.values())
    out["keys"] = sorted(got)
    out["labels"] = {k: str(rows[hi][j]).replace("\n", "") for j, k in cols.items()}   # 台帳の見出しの文字（前の形なら前の見出し）
    out["legacy"] = any(v in legacy and v not in labels for v in seen)
    out["missing"] = [lb for k, lb, _, _ in COLS if k not in got]
    out["extra"] = [str(rows[hi][j]).replace("\n", "") for j, v in enumerate(seen) if v and j not in cols]
    out["fields"], out["field_rows"] = _head_fields(rows[:hi], seen)
    for n, r in enumerate(rows[hi + 1:], hi + 2):
        rec = {k: r[j] for j, k in cols.items() if j < len(r)}
        if any(v not in (None, "") for v in rec.values()):
            rec["_row"] = n
            out["rows"].append(rec)
    return out


def _head_fields(rows: list, seen: list[str]) -> tuple[dict, dict]:
    """ヘッダの欄（表の見出しより上）を読む。見出しの文字で欄を探し、同じ側（発注元の列・開発側の列）の右のセルを値とする。
    人の欄（5 行）は、見出しの無い次の行も同じ欄の値として続けて読む。側の境目は表の見出しの「対応内容」の列（無ければ分けない）。"""
    names = {_key(lb): k for k, lb, _, _, _ in HEAD_FIELDS}
    split = next((j for j, v in enumerate(seen) if v in (_key(label("answer")), _key("指摘内容に関する回答"))), None)
    fields: dict[str, object] = {}
    at: dict[str, int] = {}
    cur: dict[int, str | None] = {0: None, 1: None}
    for n, r in enumerate(rows, 1):
        r = list(r or [])
        for side, (c0, c1) in enumerate(((0, split if split else len(r)), (split if split else len(r), len(r)))):
            cells = r[c0:c1]
            idx = next((i for i, x in enumerate(cells) if _key(x) in names), None)
            if idx is not None:
                k = names[_key(cells[idx])]
                vals = [x for x in cells[idx + 1:] if x not in (None, "")]
                cur[side] = k if HF[k][2] > 1 else None
                at.setdefault(k, n)
            elif cur[side]:
                k = cur[side]
                vals = [x for x in cells if x not in (None, "")]
                if any(_key(x) in names or _key(x) in (_key(t) for t in SIDE_BAND.values()) for x in cells):
                    cur[side] = None
                    continue
            else:
                continue
            if HF[k][2] > 1:
                fields.setdefault(k, [])
                fields[k] += [_s(x) for x in vals if _s(x)]
            elif vals and k not in fields:
                fields[k] = vals[0]
    for k, _, _, n, _ in HEAD_FIELDS:
        if n > 1:
            fields.setdefault(k, [])
    return fields, at


def read(path: pathlib.Path) -> list[dict]:
    """台帳の指摘の行（指摘内容か No のある行）: [{キー: 値}]。"""
    return [r for r in parse(path)["rows"] if r.get("what") not in (None, "") or r.get("no") not in (None, "")]


def _num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def counts(rows: list[dict], fields: dict | None = None) -> dict:
    """件数と工数。工数はヘッダの欄の値（前の形の台帳でヘッダが無ければ、行の工数の合計）。"""
    live = [r for r in rows if r.get("what") not in (None, "")]
    f = fields or {}
    rh = _num(f.get("review_h")) if _s(f.get("review_h")) else sum(_num(r.get("review_h")) for r in live)
    fh = _num(f.get("fix_h")) if _s(f.get("fix_h")) else sum(_num(r.get("fix_h")) for r in live)
    return {
        "total": len(live),
        "statuses": {s_: sum(1 for r in live if _s(r.get("status")) == s_) for s_ in STATUSES},
        "open": sum(1 for r in live if _s(r.get("status")) not in CLOSED),
        "closed": sum(1 for r in live if _s(r.get("status")) in CLOSED),
        "review_h": rh,
        "fix_h": fh,
        "raised": _date(f.get("raised")),
        "reviewed": _date(f.get("reviewed")),
        "completed": _date(f.get("completed")),
    }


def summarize(folder: pathlib.Path, docs: list[dict], today: str = "", dest: pathlib.Path | None = None) -> pathlib.Path:
    """全成果物の台帳（folder の下の成果物ごとの台帳）を並べた集計（値）を dest（既定は folder）に作る。取り込むたびに作り直す。"""
    import render_forms
    from openpyxl import Workbook
    from openpyxl.styles import Alignment
    wb = Workbook()
    ST.excel_workbook(wb)
    ws = wb.active
    ws.title = "集計"
    heads = ["成果物", "成果物 ID", "指摘の数", "残り", "閉じた数", "起票日", "レビュー日", "完了日", "レビュー工数（時間）", "対応工数（時間）"]
    widths = [28, 11, 7, 7, 7, 11, 11, 11, 11, 11]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + j)].width = w
    ST.excel_title(ws.cell(row=1, column=1, value="レビュー指摘の集計（全成果物）"))
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(heads))
    note(ws, 2, "共有の場から落として取り込んだ成果物ごとのレビュー指摘表の値を数えた（取り込んでいない成果物は 0 件）。取り込むたびに"
                "作り直す。指摘の数は指摘内容のある行、残りは対応ステータスが完了・対応しない以外の件数。日付と工数は台帳のヘッダの欄の値。",
         len(heads), sum(widths))
    h = 4
    for j, t in enumerate(heads, 1):
        ws.cell(row=h, column=j, value=head(t, widths[j - 1]))
    r = h + 1
    for d in docs:
        p = existing(folder, str(d["id"]))
        pr = parse(p) if p else {"rows": [], "fields": {}}
        c = counts([x for x in pr["rows"] if x.get("what") not in (None, "")], pr["fields"])
        vals = [d.get("name"), d["id"], c["total"], c["open"], c["closed"], c["raised"], c["reviewed"], c["completed"], c["review_h"], c["fix_h"]]
        for j, v in enumerate(vals, 1):
            ws.cell(row=r, column=j, value=v)
        r += 1
    ws.cell(row=r, column=1, value="計")
    for j in (3, 4, 5, 9, 10):
        col = chr(64 + j)
        ws.cell(row=r, column=j, value=f"=SUM({col}{h + 1}:{col}{r - 1})" if r > h + 1 else 0)
    ST.excel_table(ws, h, 1, r, len(heads), id_col=None)
    for j in range(1, len(heads) + 1):
        ws.cell(row=h, column=j).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.cell(row=r, column=j).font = _font(bold=True, color=ST.color("ink"))
    for x in range(h + 1, r + 1):
        for j in range(3, len(heads) + 1):
            c = ws.cell(row=x, column=j)
            c.alignment = Alignment(horizontal="center" if j in (6, 7, 8) else "right", vertical="top")
            c.number_format = DATE_FMT if j in (6, 7, 8) else "0.0#" if j > 8 else "0"
    ws.row_dimensions[h].height = DL.row_height_pt(2, ST.pt("table", "excel"))
    DL.fit_rows(ws, h + 1, r, [1])
    DL.print_setup(ws, (1, h), ST.excel_page({"orientation": "landscape", "paper": "A4"}), freeze=f"C{h + 1}")
    render_forms.source_sheet(wb, "本表は成果物ごとのレビュー指摘表（Excel の台帳）の値を数えて作った。", {"date": today or "—", "revisions": None})
    render_forms.finish_book(wb, {})
    path = (dest or folder) / SUMMARY_FILE
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    wb.save(path)
    render_forms.fix_zip(path, render_forms.stamp(today))
    return path


# ---------------------------------------------------------------- 確認と取込（共有の場から落とした台帳。オーナー 2026-12-20 夜）
LEDGER_RE = re.compile(r"(DOC-[A-Z]\d{2}(?:-[A-Z0-9]+)?)")
REQUIRED = ("no", "where", "what", "by", "status")   # 指摘の行に要る欄（RV3）
PEOPLE_KEYS = ("by", "handler", "answerer")          # answerer は前の形の台帳だけ
LIST_KEYS = {"kind": "review_kind", "status": "review_status", "severity": "level3", "spread": "review_spread"}
LEVEL = {"error": "エラー", "warn": "警告"}
CHAPTER_RE = [re.compile(r"^\s*(\d{1,2}(?:-\d{1,2}){0,3})(?![\d.])"), re.compile(r"(\d{1,2}(?:-\d{1,2}){0,3})\s*(?:章|節)")]


def label(key: str) -> str:
    """列かヘッダの欄の見出し（前の形の台帳だけの列は前の見出し）。"""
    return next((lb for k, lb, _, _ in COLS if k == key), None) or (HF[key][0] if key in HF else None) \
        or next(lb for lb, k in LEGACY.items() if k == key)


def ledger_id(path: pathlib.Path, parsed: dict) -> str:
    """台帳の成果物 ID: ファイル名の「レビュー指摘表_」の後ろ → 指摘のシートの対象の成果物の（DOC-…）→ ファイル名の DOC-…（DOC-P15 を除く）。"""
    m = re.search(r"レビュー指摘表_" + LEDGER_RE.pattern, path.name)
    if m:
        return m.group(1)
    m = re.search(r"（" + LEDGER_RE.pattern + r"）", parsed.get("target") or "")
    if m:
        return m.group(1)
    ids = [x for x in LEDGER_RE.findall(path.name) if x != DOC_ID]
    return ids[0] if len(ids) == 1 else ""


def _date(v):
    import datetime as dt
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    m = re.fullmatch(r"\s*(\d{4})[/-](\d{1,2})[/-](\d{1,2})\s*", str(v or ""))
    if m:
        try:
            return dt.date(*map(int, m.groups()))
        except ValueError:
            return None
    return None


def _s(v) -> str:
    return "" if v is None else str(v).strip()


class Context:
    """確認と取込に使う、案件の原本（目録・関係者・計画・選択肢・文書の章と ID）。"""

    def __init__(self, root: pathlib.Path, today=None):
        import datetime as dt

        import render
        import render_forms
        self.root = root
        self.today = today or dt.date.today()
        self.catalog, _ = render_forms.load_catalog(root)
        self.srcs = render.sources(root)
        self.parts, _ = render.assign(self.catalog, self.srcs)
        self.docs = {str(d["id"]): d for d in self.catalog.get("documents") or [] if isinstance(d, dict) and d.get("id")}
        lists, _ = DL.load_lists(root)
        self.lists = {**DEFAULT_LISTS, **(lists or {})}
        doc_of = lambda name: next((x for r, x in self.srcs.items() if r.endswith(name) and isinstance(x, dict)), None)
        self.plan_rel = next((r for r, x in self.srcs.items() if r.endswith("/plan.yaml") and isinstance(x, dict)), None)
        self.plan = self.srcs.get(self.plan_rel) if self.plan_rel else None
        self.people = people_list(doc_of("stakeholders.yaml"), self.plan)
        self.names = {n for n, _ in self.people} | {f for _, f in self.people if f}
        self._html: dict[str, tuple[set, str] | None] = {}

    def html(self, did: str):
        """成果物の HTML の章の番号（「3」「3-1」）と本文の文字。HTML が無ければ None（章と ID の確認をしない）。"""
        if did not in self._html:
            base = self.root / "deliverables"
            hs = [p for p in base.rglob(f"{did}_*.html") if not any(x.startswith("_") for x in p.relative_to(base).parts)] if base.exists() else []
            if not hs:
                self._html[did] = None
            else:
                h = hs[0].read_text(encoding="utf-8", errors="ignore")
                nums = set()
                for m in re.finditer(r"<h[2-4][^>]*>(.*?)</h[2-4]>", h, re.DOTALL):
                    t = re.sub(r"<[^>]+>", " ", m.group(1)).strip()
                    mm = re.match(r"(\d{1,2}(?:-\d{1,2}){0,3})\.?(?:\s|$)", t)
                    if mm:
                        nums.add(mm.group(1))
                self._html[did] = (nums, re.sub(r"<[^>]+>", " ", h))
        return self._html[did]


def chapters(where: str) -> list[str]:
    out = []
    for rx in CHAPTER_RE:
        out += [m.group(1) for m in rx.finditer(where)]
    return list(dict.fromkeys(out))


def ids_in(where: str) -> list[str]:
    import doc_import
    return list(dict.fromkeys(m.group(1) for m in doc_import.ID_RE.finditer(where) if not m.group(1).startswith("DOC-")))


def check_ledger(path: pathlib.Path, ctx: Context, days: int = ANSWER_DAYS) -> tuple[dict, list[dict]]:
    """1 つの台帳を確かめる。返す: (台帳の情報 {path, did, doc, rows, missing, extra}, 指摘 [{level, code, file, row, col, msg}])。"""
    parsed = parse(path)
    did = ledger_id(path, parsed) if not parsed["error"] else ""
    info = {**parsed, "path": path, "did": did, "doc": ctx.docs.get(did)}
    out: list[dict] = []

    def add(level, code, msg, row=None, col=None):
        out.append({"level": level, "code": code, "file": path.name, "row": row, "col": col, "msg": msg})
    if parsed["error"]:
        add("error", "RV1", f"台帳を読めない: {parsed['error']}")
        return info, out
    if not did or did not in ctx.docs:
        add("error", "RV1", "どの成果物の台帳か分からない（ファイル名の成果物 ID・指摘のシートの「対象の成果物」の（DOC-…）が無いか、目録に無い ID）"
            + (f": {did}" if did else ""))
        return info, out
    if not is_target(ctx.docs[did]):
        add("warn", "RV1", f"{ctx.docs[did].get('name')}（{did}）はレビュー指摘表を作る成果物ではない（目録の review か工程を確かめる）")
    crit = [lb for lb in parsed["missing"] if lb in (label("what"), label("status"))]
    if parsed["missing"]:
        add("error" if crit else "warn", "RV2", "雛形にある列が無い（見出しを変えたか消した）: " + "・".join(parsed["missing"])
            + ("。この列が無いと集計と取込ができない" if crit else "。この列の確認と集計はしない"))
    if parsed["legacy"]:
        add("warn", "RV2", "前の形の台帳（19 列。2026-12-20 の雛形）。読んで取り込めるが、ヘッダの欄（レビュー者・指摘対応者・日付・工数）が無いので、"
            "次の版のレビューからは新しい雛形で回す")
    if parsed["extra"]:
        add("warn", "RV2", "雛形に無い列がある（客先が足した列。集計・取込では読まない。要るなら雛形に足す）: " + "・".join(parsed["extra"]))
    if crit:
        return info, out
    rows = [r for r in parsed["rows"] if any(r.get(k) not in (None, "") for k in ("no", "what", "where", "kind", "status"))]
    info["rows"] = rows
    def lab(k: str) -> str:
        return (parsed.get("labels") or {}).get(k) or label(k)
    have = set(parsed["keys"])
    fields, frow = parsed["fields"], parsed["field_rows"]
    nos: dict[str, list[int]] = {}
    html = ctx.html(did)
    # ヘッダの欄（新しい形の台帳）: 日付・工数の形、人、完了日と残りの食い違い
    for k in ("raised", "reviewed", "completed"):
        if _s(fields.get(k)) and _date(fields.get(k)) is None:
            add("warn", "RV10", f"日付でない: {_s(fields.get(k))}", frow.get(k), lab(k))
    for k in ("review_h", "fix_h"):
        v = _s(fields.get(k))
        if v and not re.fullmatch(r"\d+(\.\d+)?", v):
            add("warn", "RV10", f"時間でない: {v}", frow.get(k), lab(k))
    for k in ("reviewers", "handlers"):
        for v in fields.get(k) or []:
            if v not in ctx.names:
                add("warn", "RV7", f"関係者に無い人: {v}（stakeholders.yaml の呼び名か、PJ の体制の個人に足すか、台帳の値を直す）", frow.get(k), lab(k))
    live = [r for r in rows if _s(r.get("what"))]
    open_rows = [r for r in live if _s(r.get("status")) not in CLOSED]
    if frow and "completed" in frow:
        if live and not open_rows and _date(fields.get("completed")) is None:
            add("warn", "RV4", "全部の指摘を閉じたのに完了日が無い（発注元が確かめた日を入れる）", frow.get("completed"), lab("completed"))
        if open_rows and _date(fields.get("completed")) is not None:
            add("warn", "RV4", f"完了日が入っているのに、閉じていない指摘が {len(open_rows)} 件ある", frow.get("completed"), lab("completed"))
    since_head = _date(fields.get("raised")) or _date(fields.get("reviewed"))
    for r in rows:
        n = r["_row"]
        empty = [lab(k) for k in REQUIRED if k in have and _s(r.get(k)) == ""]
        if empty:
            add("warn", "RV3", "必須の欄が空き: " + "・".join(empty), n)
        st, kind = _s(r.get("status")), _s(r.get("kind"))
        for k in ("found", "raised", "answered", "closed"):   # 前の形の台帳の行の日付
            if k in have and _s(r.get(k)) and _date(r.get(k)) is None:
                add("warn", "RV10", f"日付でない: {_s(r.get(k))}", n, lab(k))
        for k, lst in LIST_KEYS.items():
            v = _s(r.get(k))
            vals = (ctx.lists.get(lst) or {}).get("values") or []
            if k in have and v and vals and v not in [str(x) for x in vals]:
                add("warn", "RV10", f"一覧に無い値: {v}（選べる値: {'・'.join(map(str, vals))}）", n, lab(k))
        if "closed" in have and st in CLOSED and _date(r.get("closed")) is None:
            add("warn", "RV4", f"{st}にしたのに完了確認日が無い（客先が確かめた日を入れて閉じる）", n, lab("closed"))
        if "answer" in have and _s(r.get("answer")) == "":
            if st in ("回答済", "確認待ち", "完了", "対応しない"):
                add("warn", "RV5", f"対応ステータスが{st}なのに対応内容が無い", n, lab("answer"))
            elif st not in CLOSED and (kind in ("修正依頼", "質問") or "kind" not in have) and _s(r.get("what")):
                since = _date(r.get("raised")) or _date(r.get("found")) or since_head
                if since and (ctx.today - since).days > days:
                    add("warn", "RV5", f"対応内容が無いまま {(ctx.today - since).days} 日（{since:%Y-%m-%d} から。目安 {days} 日）", n,
                        lab("answer"))
        if "spread" in have and _s(r.get("spread")) == "有" and "spread_to" in have and _s(r.get("spread_to")) == "":
            add("warn", "RV6", "横展開が「有」なのに横展開先が無い", n, lab("spread_to"))
        for k in PEOPLE_KEYS:
            v = _s(r.get(k))
            if k in have and v and v not in ctx.names:
                add("warn", "RV7", f"関係者に無い人: {v}（stakeholders.yaml の呼び名か、PJ の体制の個人に足すか、台帳の値を直す）", n, lab(k))
        where = _s(r.get("where"))
        if where and html is not None:
            nums, text = html
            bad = [c for c in chapters(where) if nums and c not in nums]
            if bad:
                add("warn", "RV8", f"文書に無い章を指している: {'・'.join(bad)}（{ctx.docs[did].get('name')}の章は {'・'.join(sorted(nums, key=_chap_key)[:12])}…）"
                    if len(nums) > 12 else f"文書に無い章を指している: {'・'.join(bad)}（{ctx.docs[did].get('name')}の章は {'・'.join(sorted(nums, key=_chap_key))}）",
                    n, lab("where"))
            miss = [x for x in ids_in(where) if not re.search(r"(?<![A-Za-z0-9-])" + re.escape(x) + r"(?![A-Za-z0-9])", text)]
            if miss:
                add("warn", "RV8", f"文書に無い ID を指している: {'・'.join(miss)}", n, lab("where"))
        if _s(r.get("no")):
            nos.setdefault(_s(r.get("no")), []).append(n)
    for no, ns in nos.items():
        if len(ns) > 1:
            add("warn", "RV9", f"No {no} が重なっている（{len(ns)} 行: Excel の {'・'.join(map(str, ns))} 行目）", ns[1], lab("no"))
    return info, out


def _chap_key(c: str):
    return [int(x) for x in c.split("-")]


def incoming_files(root: pathlib.Path) -> list[pathlib.Path]:
    d = root / INCOMING
    if not d.is_dir():
        return []
    return sorted(p for p in d.iterdir() if p.is_file() and p.suffix.lower() == ".xlsx" and not p.name.startswith(("~$", ".")))


def check_files(root: pathlib.Path, files: list[pathlib.Path], today=None, days: int = ANSWER_DAYS) -> tuple[list[dict], list[dict], Context]:
    ctx = Context(root, today)
    infos, finds = [], []
    for f in files:
        i, fs = check_ledger(f, ctx, days)
        infos.append(i)
        finds += fs
    dup = {}
    for i in infos:
        if i["did"]:
            dup.setdefault(i["did"], []).append(i["path"].name)
    for did, names in dup.items():
        if len(names) > 1:
            finds.append({"level": "error", "code": "RV1", "file": names[0], "row": None, "col": None,
                          "msg": f"同じ成果物（{did}）の台帳が {len(names)} つ置かれている: {'・'.join(names)}（1 つにする）"})
    return infos, finds, ctx


def findings_md(finds: list[dict]) -> str:
    if not finds:
        return "確認の指摘は無い。\n"
    lines = ["| 重さ | 記号 | 台帳 | Excel の行 | 欄 | 指摘 |", "|---|---|---|---|---|---|"]
    for f in sorted(finds, key=lambda x: (x["file"], x["row"] or 0, x["code"])):
        lines.append(f"| {LEVEL[f['level']]} | {f['code']} | {f['file']} | {f['row'] or '—'} | {f['col'] or '—'} | {f['msg'].replace('|', '｜')} |")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- WBS の案（その台帳の成果物に当たる行の客先レビュー・客先指摘の修正だけ）
WBS_REVIEW, WBS_FIX = "客先レビュー", "客先指摘の修正"


def wbs_rows(plan: dict | None, d: dict) -> list[int]:
    """台帳の成果物に当たる WBS の行（wbs.items の番号）: deliverable が成果物 ID・目録の名前・「名前（…）」（章ごとの行）のもの。"""
    items = ((plan or {}).get("wbs") or {}).get("items") if isinstance((plan or {}).get("wbs"), dict) else None
    out = []
    name = _s(d.get("name"))
    for i, it in enumerate(items or []):
        v = _s(it.get("deliverable")) if isinstance(it, dict) else ""
        if v and (v == d["id"] or v == name or (name and v.startswith(name + "（"))):
            out.append(i)
    return out


def wbs_proposal(rows: list[dict], fields: dict | None = None) -> dict[str, dict]:
    """台帳から、客先レビュー・客先指摘の修正の案 {作業の名前: {actual_start, actual_end, status}}。
    新しい形の台帳（ヘッダの欄）:
      客先レビュー = 発注元が指摘を起こす期間: 開始 = レビュー日と起票日の早い方。残りが 0 件なら終了 = 遅い方（完了）、残りがあればレビュー中。
      客先指摘の修正 = 指摘を直して対応内容を書く期間: 開始 = 起票日（無ければレビュー日）。残りが 0 件で完了日があれば終了 = 完了日。
    前の形の台帳（ヘッダが無い）: 行のレビュー確認日・回答日・完了確認日から（前のとおり）。
    指摘が無い台帳は案を出さない（レビューがまだか、指摘が無かったかを台帳から区別できない）。"""
    live = [r for r in rows if _s(r.get("what"))]
    if not live:
        return {}
    open_ = [r for r in live if _s(r.get("status")) not in CLOSED]
    f = fields or {}
    out: dict[str, dict] = {}
    rv = sorted(x for x in (_date(f.get("reviewed")), _date(f.get("raised"))) if x)
    if rv:
        out[WBS_REVIEW] = {"actual_start": rv[0], **({"actual_end": rv[-1]} if not open_ else {"status": "レビュー中"})}
        start = _date(f.get("raised")) or _date(f.get("reviewed"))
        end = _date(f.get("completed"))
        out[WBS_FIX] = {"actual_start": start, **({"actual_end": max(end, start)} if not open_ and end else {})}
        return out
    found = sorted(x for x in (_date(r.get("found")) for r in live) if x)
    answered = sorted(x for x in (_date(r.get("answered")) for r in live) if x)
    closed = sorted(x for x in (_date(r.get("closed")) for r in live) if x)
    if found:
        out[WBS_REVIEW] = {"actual_start": found[0], **({"actual_end": found[-1]} if not open_ else {"status": "レビュー中"})}
    if answered:
        end = (closed or answered)[-1]
        out[WBS_FIX] = {"actual_start": answered[0], **({"actual_end": max(end, answered[0])} if not open_ else {})}
    return out


def _step_name(x) -> str:
    return _s(x.get("step") or x.get("name")) if isinstance(x, dict) else _s(x)


def wbs_changes(plan: dict, idx: list[int], prop: dict[str, dict]) -> tuple[dict[int, dict], list[dict]]:
    """WBS の行に当てる直し。返す: ({行の番号: 直した行}, 一覧 [{row, task, step, field, now, new, act}])。
    人が書いた値（実績・状況）がある欄は書かない（act = 残す）。状況が案と違う作業は、その作業のどの欄も書かない（食い違いを足さない）。"""
    import copy
    wbs = plan.get("wbs") or {}
    default = [x for x in (wbs.get("steps") or ["作成", "内部レビュー", "内部指摘の修正", WBS_REVIEW, WBS_FIX])]
    new_items: dict[int, dict] = {}
    log: list[dict] = []
    for i in idx:
        it = wbs["items"][i]
        if "steps" in it and it["steps"] == []:
            log.append({"row": i, "task": _s(it.get("task")), "step": "—", "field": "—", "now": "L5 に分けない行（steps: []）", "new": "—", "act": "書かない"})
            continue
        steps = copy.deepcopy(it.get("steps") if isinstance(it.get("steps"), list) else default)
        changed = False
        for name, want in prop.items():
            j = next((k for k, x in enumerate(steps) if _step_name(x) == name), None)
            if j is None:
                log.append({"row": i, "task": _s(it.get("task")), "step": name, "field": "—", "now": "作業が無い", "new": "—", "act": "書かない"})
                continue
            cur = steps[j] if isinstance(steps[j], dict) else {"step": _s(steps[j])}
            st_now, st_new = _s(cur.get("status")), _s(want.get("status"))
            if st_now and st_now != (st_new or ("完了" if want.get("actual_end") else st_now)):
                for f, v in want.items():
                    log.append({"row": i, "task": _s(it.get("task")), "step": name, "field": f, "now": _s(cur.get(f)) or "（空）", "new": str(v),
                                "act": f"書かない（状況が人の値 {st_now}）"})
                continue
            fills = {}
            for f, v in want.items():
                now = cur.get(f)
                if _s(now) == "":
                    fills[f] = v
                    log.append({"row": i, "task": _s(it.get("task")), "step": name, "field": f, "now": "（空）", "new": str(v), "act": "書く"})
                elif (str(_date(now) or _s(now))) != str(v):
                    log.append({"row": i, "task": _s(it.get("task")), "step": name, "field": f, "now": _s(now), "new": str(v), "act": "残す（人の値）"})
            if fills:
                steps[j] = {**cur, **fills}
                changed = True
        if changed:
            new_items[i] = {**it, "steps": steps}
    return new_items, log


def _flow(v) -> str:
    import yaml
    return yaml.safe_dump(v, allow_unicode=True, default_flow_style=True, width=1 << 30, sort_keys=False).strip()


def write_wbs(text: str, new_items: dict[int, dict]) -> str:
    """plan.yaml の文字のうち、wbs.items の狙った行だけを書き換える（他の行・コメント・書き方は変えない）。
    行に steps があれば steps の値だけを、無ければ行が流れの形 {…} なら行ごと、塊の形なら steps の 1 行を足す。
    書いた後に読み直し、狙った行の他が変わっていないことを確かめる（確かめられなければ ValueError）。"""
    import yaml
    want = yaml.safe_load(text)
    for i, it in new_items.items():
        want["wbs"]["items"][i] = it
    for i in sorted(new_items, reverse=True):   # 後ろの行から（前の位置がずれない）
        root = yaml.compose(text, Loader=yaml.SafeLoader)
        wbs = next(v for k, v in root.value if k.value == "wbs")
        items = next(v for k, v in wbs.value if k.value == "items")
        node = items.value[i]
        steps_node = next((v for k, v in node.value if k.value == "steps"), None)
        if steps_node is not None:
            s, e = steps_node.start_mark.index, steps_node.end_mark.index
            span = text[s:e]
            tail = span[len(span.rstrip()):]
            text = text[:s] + _flow(new_items[i]["steps"]) + tail + text[e:]
        elif node.flow_style:
            s, e = node.start_mark.index, node.end_mark.index
            text = text[:s] + _flow(new_items[i]) + text[e:]
        else:
            last = node.value[-1][1]
            k = text.find("\n", last.end_mark.index)
            k = len(text) if k < 0 else k
            ind = " " * node.value[0][0].start_mark.column
            text = text[:k] + f"\n{ind}steps: {_flow(new_items[i]['steps'])}" + text[k:]
    if yaml.safe_load(text) != want:
        raise ValueError("WBS を書いた後の plan.yaml が、狙った行の他も変わっている（書かない）")
    return text


# ---------------------------------------------------------------- 対応が要る指摘と、原本の項目の候補（根拠のあるものだけ）
def id_paths(srcs: dict) -> dict[str, list[tuple[str, str]]]:
    """原本の id → [(原本のファイル, 項目の位置)]。"""
    import doc_import
    out: dict[str, list[tuple[str, str]]] = {}

    def walk(rel, data, x, path):
        if isinstance(x, dict):
            if isinstance(x.get("id"), str):
                out.setdefault(x["id"], []).append((rel, doc_import.path_text(tuple(path), data)))
            for k, v in x.items():
                walk(rel, data, v, path + [k])
        elif isinstance(x, list):
            for n, v in enumerate(x):
                walk(rel, data, v, path + [n])
    for rel, data in srcs.items():
        walk(rel, data, data, [])
    return out


def fix_list(infos: list[dict], ctx: Context) -> list[dict]:
    """閉じていない指摘（前の形の台帳では修正依頼だけ）: [{doc, did, no, row, where, what, by, handler, status, candidates: [{file, at, why}]}]。
    候補は該当箇所から根拠を示せるものだけ: 該当箇所の ID が原本の項目の id（その成果物の元の原本を先に）・章の番号が目録でその原本から作る章。"""
    ids = id_paths(ctx.srcs)
    out = []
    for i in infos:
        d = i.get("doc")
        if not d:
            continue
        mine = {r for (doc, _), rels in ctx.parts.items() if doc == i["did"] for r in rels}
        for r in i.get("rows") or []:
            if ("kind" in r and _s(r.get("kind")) != "修正依頼") or _s(r.get("status")) in CLOSED or not _s(r.get("what")):
                continue
            where = _s(r.get("where"))
            cands = []
            for x in ids_in(where):
                hits = ids.get(x) or []
                hits = [h for h in hits if h[0] in mine] or hits
                cands += [{"file": f, "at": at, "why": f"該当箇所の ID {x} がこの項目の id"} for f, at in hits]
            html = ctx.html(i["did"])
            for c in chapters(where):
                if html is not None and html[0] and c not in html[0]:
                    continue   # 文書に無い章（確認の RV8）は根拠にしない
                top = c.split("-")[0]
                for f in ctx.parts.get((i["did"], top)) or []:
                    if not any(x["file"] == f for x in cands):   # 同じ原本の項目の候補があれば、ファイルの候補は足さない
                        cands.append({"file": f, "at": "（ファイル）", "why": f"該当箇所の章 {c} は、目録で第 {top} 章をこの原本から作る"})
            out.append({"doc": d.get("name"), "did": i["did"], "no": _s(r.get("no")), "row": r["_row"], "where": where, "what": _s(r.get("what")),
                        "by": _s(r.get("by")), "handler": _s(r.get("handler")), "status": _s(r.get("status")), "candidates": cands})
    return out


# ---------------------------------------------------------------- 取込
def plan_import(root: pathlib.Path, files: list[pathlib.Path], today=None, days: int = ANSWER_DAYS) -> dict:
    """取込の案: 確認の指摘・取り込める台帳・集計・WBS の案・対応が要る指摘。原本は変えない。"""
    infos, finds, ctx = check_files(root, files, today, days)
    blocked = {f["file"] for f in finds if f["level"] == "error"}
    ok = [i for i in infos if i["path"].name not in blocked]
    summary = [{"doc": i["doc"].get("name"), "did": i["did"], "file": i["path"].name, **counts(i["rows"], i.get("fields"))} for i in ok]
    wbs_items: dict[int, dict] = {}
    wbs_log: list[dict] = []
    if ctx.plan and isinstance(ctx.plan.get("wbs"), dict) and ctx.plan["wbs"].get("items"):
        plan_now = ctx.plan
        for i in ok:
            prop = wbs_proposal(i["rows"], i.get("fields"))
            idx = wbs_rows(plan_now, i["doc"])
            if not idx:
                wbs_log.append({"row": None, "task": f"{i['doc'].get('name')}（{i['did']}）", "step": "—", "field": "—", "now": "当たる WBS の行が無い",
                                "new": "—", "act": "書かない"})
                continue
            if not prop:
                continue
            if len(idx) > 1:   # 章・機能ごとの行: どの行の客先レビューかを台帳から決められないので書かない（影響のある所だけ。オーナー 2026-12-20）
                tasks = [_s(plan_now["wbs"]["items"][k].get("task")) for k in idx]
                for name, want in prop.items():
                    wbs_log.append({"doc": i["doc"].get("name"), "row": None, "task": "・".join(tasks), "step": name, "field": "・".join(want),
                                    "now": f"この成果物の WBS の行が {len(idx)} 本（章・機能ごと）", "new": "・".join(str(v) for v in want.values()),
                                    "act": "書かない（どの行に当たるかを台帳から決められない。人が当てる行を選んで書く）"})
                continue
            items, log = wbs_changes(plan_now, idx, prop)
            for x in log:
                x["doc"] = i["doc"].get("name")
            wbs_items.update(items)
            wbs_log += log
    return {"files": [str(f) for f in files], "ok": [str(i["path"]) for i in ok], "blocked": sorted(blocked), "findings": finds,
            "summary": summary, "wbs_items": wbs_items, "wbs_log": wbs_log, "plan_rel": ctx.plan_rel, "fixes": fix_list(ok, ctx),
            "_infos": ok, "_ctx": ctx}


def plan_md(p: dict) -> str:
    out = ["# レビュー指摘表の取込の案", "", f"置いた台帳 {len(p['files'])} 個（取り込める {len(p['ok'])} 個・エラーで取り込まない {len(p['blocked'])} 個）", "",
           "## 確認の指摘", "", findings_md(p["findings"]), "## 集計（取り込める台帳）", ""]
    if p["summary"]:
        out += ["| 成果物 | 指摘の数 | 残り | 閉じた数 | 起票日 | レビュー日 | 完了日 | レビュー工数（時間） | 対応工数（時間） |",
                "|---|---|---|---|---|---|---|---|---|"]
        out += [f"| {s['doc']}（{s['did']}） | {s['total']} | {s['open']} | {s['closed']} | " + " | ".join(
                    f"{s[k]:%Y-%m-%d}" if s[k] else "—" for k in ("raised", "reviewed", "completed"))
                + f" | {s['review_h']:g} | {s['fix_h']:g} |" for s in p["summary"]]
    else:
        out.append("無い")
    out += ["", "## WBS の案（その成果物に当たる行の客先レビュー・客先指摘の修正だけ。--apply で「書く」の欄だけを書く）", ""]
    if p["wbs_log"]:
        out += ["| 成果物 | WBS の行（L3 タスク） | 作業 | 欄 | いま | 案 | 扱い |", "|---|---|---|---|---|---|---|"]
        out += [f"| {x.get('doc', '—')} | {x['task']} | {x['step']} | {x['field']} | {x['now']} | {x['new']} | {x['act']} |" for x in p["wbs_log"]]
    else:
        out.append("無い（指摘の無い台帳・WBS の無い案件は案を出さない）")
    out += ["", "## 対応が要る指摘（閉じていないもの。前の形の台帳では修正依頼だけ。原本の直しは人か /doc-talk）", ""]
    if p["fixes"]:
        out += ["| 成果物 | No | 指摘箇所 | 指摘内容 | レビュー者 | 指摘対応者 | 対応ステータス | 原本の項目の候補（根拠） |",
                "|---|---|---|---|---|---|---|---|"]
        for f in p["fixes"]:
            c = "<br>".join(f"{x['file']} {x['at']}（{x['why']}）" for x in f["candidates"]) or "—（該当箇所から根拠を示せる項目が無い）"
            out.append(f"| {f['doc']} | {f['no']} | {f['where']} | {f['what']} | {f['by'] or '—'} | {f['handler'] or '—'} | {f['status']} | {c} |")
    else:
        out.append("無い")
    return "\n".join(out) + "\n"


def pr_md(p: dict) -> str:
    """PR の本文の節（件数・残り・確認の指摘）。"""
    tot = sum(s["total"] for s in p["summary"])
    rem = sum(s["open"] for s in p["summary"])
    by = {}
    for f in p["findings"]:
        by[f["code"]] = by.get(f["code"], 0) + 1
    w = sum(1 for x in p["wbs_log"] if x["act"] == "書く")
    lines = ["## 客先のレビュー指摘表の取込", "",
             f"- 台帳 {len(p['ok'])} 個（{'・'.join(s['doc'] for s in p['summary']) or '—'}）: 指摘 {tot} 件・残り {rem} 件・対応が要る指摘 {len(p['fixes'])} 件",
             f"- 確認の指摘 {len(p['findings'])} 件" + (f"（{'・'.join(f'{k} {v}' for k, v in sorted(by.items()))}）" if by else ""),
             f"- WBS に書いた欄 {w} 個（その成果物の客先レビュー・客先指摘の修正の行だけ。人の値は残した）",
             ""]
    if p["blocked"]:
        lines.insert(-1, f"- 取り込まなかった台帳（エラー）: {'・'.join(p['blocked'])}")
    return "\n".join(lines)


def apply_import(root: pathlib.Path, p: dict, today: str = "", render_after: bool = True, keep: bool = False) -> dict:
    """取込: 台帳を「取り込んだ台帳」に置く（同じ成果物の前の台帳と入れ替え）・集計を作り直す・WBS の狙った行を書く・作り直す・
    置いた台帳を done/{日時}/review/ に移す。雛形は変えない。"""
    import datetime as dt
    import shutil
    ctx: Context = p["_ctx"]
    rdir = root / "deliverables" / "10-pm" / FOLDER
    recv = rdir / RECEIVED_DIR
    recv.mkdir(parents=True, exist_ok=True)
    for i in p["_infos"]:
        old = existing(recv, i["did"])
        if old is not None:
            old.unlink()
        shutil.copy2(i["path"], recv / file_name(i["doc"]))
    if not (rdir / "README.md").exists():
        (rdir / "README.md").write_text(README, encoding="utf-8")
    summary = summarize(recv, targets(ctx.catalog), today, dest=rdir) if p["_infos"] else None
    wrote = 0
    if p["wbs_items"] and p["plan_rel"]:
        f = root / p["plan_rel"]
        f.write_text(write_wbs(f.read_text(encoding="utf-8"), p["wbs_items"]), encoding="utf-8")
        wrote = sum(1 for x in p["wbs_log"] if x["act"] == "書く")
    if render_after and wrote:
        import render
        render.render(root, root / render.OUT, office_fit="off")
    moved = None
    if not keep:
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        moved = root / DONE / stamp / "review"
        moved.mkdir(parents=True, exist_ok=True)
        for i in p["_infos"]:
            if i["path"].exists() and i["path"].resolve().is_relative_to((root / INCOMING).resolve()):
                shutil.move(str(i["path"]), str(moved / i["path"].name))
        (moved / "plan.md").write_text(plan_md(p), encoding="utf-8")
    return {"summary": summary, "wbs_written": wrote, "moved": moved}


def _write_out(root: pathlib.Path, name: str, text: str) -> pathlib.Path:
    d = root / PLAN_DIR
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(text, encoding="utf-8")
    return d / name


def main(argv=None) -> int:
    import json
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, hlp in (("check", "置いた台帳を確かめる"), ("import", "取込の案（--apply で取り込む）")):
        s = sub.add_parser(name, help=hlp)
        s.add_argument("files", nargs="*", help=f"台帳（省略すると {INCOMING}/ の全部）")
        s.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
        s.add_argument("--days", type=int, default=ANSWER_DAYS, help="指摘に対応内容が無いまま、この日数を過ぎたら知らせる")
        s.add_argument("--today", default=None, help="今日の日付（YYYY-MM-DD。試し用）")
        if name == "import":
            s.add_argument("--apply", action="store_true", help="取り込む（台帳を置く・集計・WBS の狙った行・作り直し・done へ移す）")
            s.add_argument("--no-render", action="store_true", help="--apply の後に作り直さない（テスト用）")
            s.add_argument("--keep", action="store_true", help="--apply の後に置いた台帳を done/ に移さない")
    s = sub.add_parser("new", help="空の台帳を 1 つ作る（試し）")
    s.add_argument("out")
    s.add_argument("--name", default="業務要件定義書")
    s.add_argument("--id", default="DOC-R01")
    a = ap.parse_args(argv)
    if a.cmd == "new":
        p = pathlib.Path(a.out)
        if p.exists():
            print(f"review_sheet: {p} はもうある（上書きしない）")
            return 1
        build(p, {"id": a.id, "name": a.name}, [("開発側の PM", ""), ("情報システム部", "")])
        print(f"review_sheet: {p} を作った")
        return 0
    import datetime as dt
    root = pathlib.Path(a.root).resolve()
    today = dt.date.fromisoformat(a.today) if a.today else None
    files = [pathlib.Path(f).resolve() for f in a.files] if a.files else incoming_files(root)
    if not files:
        print(f"review_sheet: 台帳が無い（共有の場から落とした台帳を {INCOMING}/ に置く）")
        return 0
    if a.cmd == "check":
        _, finds, _ = check_files(root, files, today, a.days)
        out = _write_out(root, "check.md", "# レビュー指摘表の確認\n\n" + findings_md(finds))
        err = sum(1 for f in finds if f["level"] == "error")
        print(f"review_sheet check: 台帳 {len(files)} 個・エラー {err} 件・警告 {len(finds) - err} 件（{out.relative_to(root)}）")
        print(findings_md(finds), end="")
        return 1 if err else 0
    p = plan_import(root, files, today, a.days)
    md = plan_md(p)
    _write_out(root, "plan.md", md)
    _write_out(root, "pr.md", pr_md(p))
    _write_out(root, "plan.json", json.dumps({k: v for k, v in p.items() if not k.startswith("_")}, ensure_ascii=False, indent=2, default=str))
    w = sum(1 for x in p["wbs_log"] if x["act"] == "書く")
    print(f"review_sheet import: 取り込める台帳 {len(p['ok'])} 個・エラー {len(p['blocked'])} 個・確認の指摘 {len(p['findings'])} 件・"
          f"WBS に書く欄 {w} 個・対応が要る指摘 {len(p['fixes'])} 件（案: {PLAN_DIR}/plan.md・pr.md）")
    if not a.apply:
        return 0
    if not p["_infos"]:
        print("review_sheet import: 取り込める台帳が無い")
        return 1
    try:
        res = apply_import(root, p, today=(today or dt.date.today()).isoformat(), render_after=not a.no_render, keep=a.keep)
    except ValueError as e:
        print(f"review_sheet import: 取り込めない: {e}")
        return 1
    print(f"review_sheet import: 集計を作り直した（{res['summary'].relative_to(root)}）・WBS に {res['wbs_written']} 欄を書いた"
          + (f"・置いた台帳を {res['moved'].relative_to(root)}/ に移した" if res["moved"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
