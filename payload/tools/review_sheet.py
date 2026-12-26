#!/usr/bin/env python3
"""review_sheet — 客先のレビュー指摘表（DOC-P15。成果物ごとの Excel の台帳。2026-12-20 オーナー指摘 111）。

台帳は Excel で、客先とは共有の場（SharePoint 等）で回す（オーナー 2026-12-20 夜）。リポジトリに置くのは空の雛形だけで、
共有の場から落とした台帳を取込の置き場所に置くと、このハーネスで「確認」と「取込」ができる。

置き場所（名前が _ で始まるフォルダは Pages の外。決まりは tools/deliverable_paths.py）:
- 各文書のフォルダの _レビュー/雛形/DOC-P15_レビュー指摘表_{成果物 ID}_{成果物のファイル名}.xlsx: 空の雛形。render.py が無いときだけ作る（上書きしない）。
  これを共有の場に置いて客先と回す。台帳自身の ID で始める（「DOC-R01*」で成果物のファイルを探す道具や人が拾わないように）
- 各文書のフォルダの _レビュー/: import --apply が置く、成果物ごとに最新の台帳（人は直さない。直すのは共有の場の台帳）
- 10-PJ管理/DOC-P15_レビュー指摘表/_集計/DOC-P15_レビュー指摘の集計.xlsx: 全シート集計（tools/review_summary.py）。
  import --apply と render.py が取り込んだ台帳から作り直す。同じフォルダの README.md は上の説明

取込の置き場所: deliverables/_incoming/review/ に、共有の場から落とした台帳（成果物ごとの xlsx）を置く。
台帳の成果物は、ファイル名の成果物 ID か、指摘のシートの「対象の成果物」の欄の（DOC-…）で決める。

  uv run python tools/review_sheet.py check            # 確認: 置いた台帳を検査して一覧を出す（out/intake/review/check.md）
  uv run python tools/review_sheet.py import           # 取込の案: 集計・WBS の案・対応が要る指摘の一覧（out/intake/review/plan.md・pr.md）
  uv run python tools/review_sheet.py import --apply   # 取込: 台帳を文書のフォルダの _レビュー/ に置き、集計を作り直し、WBS の当たる行だけを
                                                       # plan.yaml に書き、文書を作り直し、置いた台帳を _incoming/done/{日時}/review/ に移す
  uv run python tools/review_sheet.py new OUT.xlsx     # 空の台帳を 1 つ作る（試し）

更新は影響のある所だけ（オーナー 2026-12-20）: WBS はその台帳の成果物に当たる行の「内部レビュー」「内部指摘の修正」「客先レビュー」
「客先指摘の修正」の L6 だけで、人が書いた実績・状況は上書きしない。書いた後に読み直し、狙った行の他が変わっていないことを確かめる
（確かめられなければ書かない）。対応が要る指摘の一覧に付ける原本の項目の候補は、該当箇所から根拠を示せるもの（該当箇所の ID が
その項目の id・章の番号が目録でその原本から作る章）だけ。

台帳のシート（管理の台帳の設計 2026-12-24。前の形〔2026-12-21 の形・19 列の形〕の台帳も見出しの名前で読める）:
- レビューの記録: 1 行 = 1 人 × 1 回 × 1 作業（回・種類〈客先と回す台帳は客先・社内の台帳は内部〉・対象の版と範囲・規模・実施日・形式・氏名・所属・作業・工数）。
  工数は発注元の人も開発側の人も書く（2026-12-24 オーナー訂正）
- 指摘: 上にヘッダの欄（レビュー者・指摘対応者・起票日・レビュー日・完了日。完了日のほかは数式）、下に 1 行 1 指摘の表
  （回・区分・重要度・起票日・対応方針・原因・反映した版・横展開・対応期限・回答日・確認日・状態）。発注元が書く欄と開発側が書く欄で見出しの色を分ける
  （発注元は濃い藍に白の字・開発側は薄い藍に墨の字。印刷しても濃さで分かる）
- 回の結論: 回ごとに発注元が合格・条件つき合格・再レビューを書く
- 集計: 状態・区分・重要度・原因・指摘対応者・回ごと、工数（回ごと・所属ごと・人ごと）、指摘の密度・レビューの密度・指摘効率（数式）
- 記入のしかた: 指摘の流れ・完了の条件・欄ごとの書き方・区分・重要度・対応方針・原因の定義
- 関係者: 人の一覧と側（関係者の短い呼び名と PJ の体制の個人）。人が足せる（名前つき範囲は値の数で伸び縮みする）
- 出典と生成・リスト（隠す。決まった一覧）
内部レビュー（受託側の中）の指摘は客先と回す台帳に置かない（2026-12-24 の決め）。同じ形の社内の台帳（_DOC-P15_レビュー指摘表_社内_…）
に分け、取込はファイル名で台帳の区分を見て、レビューの種類が違う行や回の分からない指摘があれば取り込まない（RV16）。
客先と共有する集計・完了の判定は客先の台帳だけを数え、内部で取れた割合などの品質の指標は両方を数えて社内の集計に出す。
工数は台帳に書き、共有の集計にも出す（review_summary.py）。回ごとと人ごとの合計が合わない・工数のある行の欄が空き・所属が分からないは RV3 で取込を止める。
社内だけの欄（作り込み工程・仕組みで止められたか・再発防止の行き先・横展開の直しの済）は
docs/00-project/review-analysis.yaml に持つ（tools/review_metrics.py。完了の判定と品質の指標もそこ）。
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import id_shapes  # noqa: E402
import deliverable_paths as DP
import doc_layout as DL
import doc_style as ST
import tailor

DOC_ID = "DOC-P15"
PREFIX = DP.REVIEW_PREFIX
SUMMARY_FILE = f"{DOC_ID}_レビュー指摘の集計.xlsx"
TEMPLATE_DIR = DP.REVIEW_TEMPLATE
INCOMING = f"{DP.OUT}/{DP.INCOMING}/review"
DONE = f"{DP.OUT}/{DP.INCOMING}/{DP.DONE}"   # 取り込んだ後は done/{日時}/review/（doc_import・議事録・問合せの回答と同じ形）
PLAN_DIR = "out/intake/review"
ANSWER_DAYS = 5   # 指摘に対応内容が無いまま、起票日（無ければレビュー日）からこの日数を過ぎたら確認の指摘（RV5）
README = f"""# 客先のレビュー指摘表（DOC-P15）

この下は、生成器と取込の道具（`tools/review_sheet.py`）が置くフォルダである。人はここを直さない。

| 置き場所（`{DP.OUT}/` の下） | 中身 |
|---|---|
| `{{工程}}/（{{段}}/）{{文書のフォルダ}}/{DP.REVIEW}/{TEMPLATE_DIR}/` | **空の雛形**。`render.py` が無いときだけ作る。これを共有の場（SharePoint 等）に置いて客先と回す。{{段}} は設計とテストの段のフォルダ（{'・'.join(next(iter(folders.values())) for _, folders in DP.LEVELS.values())} など） |
| `{{工程}}/（{{段}}/）{{文書のフォルダ}}/{DP.REVIEW}/{TEMPLATE_DIR}/_DOC-P15_レビュー指摘表_社内_…` | **社内だけ。** 内部レビュー（受託側の中）の指摘の台帳の雛形。客先に渡さない。社内の置き場所で回し、取込は客先の台帳と分けて扱う |
| `{{工程}}/（{{段}}/）{{文書のフォルダ}}/{DP.REVIEW}/` | 共有の場から落として取り込んだ、その文書の最新の台帳（`review_sheet.py import --apply` が置く） |
| `{DP.REVIEW_SUMMARY_DIR}/{SUMMARY_FILE}` | 全シート集計（成果物ごと・人ごと・全指摘・完了と結論・区分と原因・回と工数・人ごとの工数・品質の指標）。客先と行うレビューだけを数え、工数は発注元・開発側の両方を出す。取り込むたびに作り直す（`tools/review_summary.py`。古いかは `--check`）。客先と共有する |
| `{DP.REVIEW_SUMMARY_DIR}/{DP.REVIEW_INNER_SUMMARY}` | **社内だけ。** 内部レビューの回と工数・内部で取れた割合・打つ手・内部レビューの指摘。客先には渡さない |

**実際の台帳は共有の場で回す。** ここの雛形に指摘を書いても、どこにも反映されない。

取り込むとき:

1. 共有の場から台帳（成果物ごとの xlsx）を落とし、`{INCOMING}/` に置く。社内の台帳も同じ場所に置く。
   内部レビューの指摘は社内の台帳に、客先と行うレビューの指摘は客先と回す台帳に書く。混ざっていれば取り込まない（RV16）
2. `uv run python tools/review_sheet.py check` で確認する（欠け・閉じ方・回答の遅れ・列のずれ・起票の漏れ など）
3. `uv run python tools/review_sheet.py import` で案を見る（集計・完了の判定と品質の指標・WBS の案・対応が要る指摘）
4. `uv run python tools/review_sheet.py import --apply` で取り込む（置いた台帳は `{DONE}/{{日時}}/review/` に移る）
"""
SHEET = "指摘"
PEOPLE_SHEET = "関係者"
NAME_PEOPLE = "L_review_people"

KINDS = ["修正依頼", "質問", "要望", "確認"]   # 前の形（19 列）の台帳の「指摘ステータス」（読むだけ）
# 選ぶ値は道具が持つ（集計と判定がこの値に依るので、案件の lists.yaml では変えない）。定義は CATEGORY_DEFS など
STATUSES = ["未着手", "対応中", "回答済", "確認待ち", "再指摘", "完了", "対応しない"]
CLOSED = ("完了", "対応しない")
SPREAD = ["有", "無"]
SEVERITIES = ["高", "中", "低"]
CATEGORY_DEFS = [   # (区分, 定義, 行き先)
    ("誤り", "書いてあることが誤っている", "直す"),
    ("不足", "書くべきことが無い", "直す"),
    ("改善の提案", "誤りではないが、よりよくする案", "直すかを協議する"),
    ("質問", "意味・根拠を問う", "回答する。書き方が分かりにくいと分かったら、区分は質問のまま対応方針を「修正する」・原因を「表現の不明確」にする"),
    ("要望", "合意した範囲の外の追加・変更", "変更管理台帳に起こす（対応内容に CR の番号を書く）"),
    ("確認の依頼", "事実・前提の確認で、開発側が答えを持たない", "問合せ一覧に起こす（対応内容に INQ の番号を書く）。回答の後に決定を記録する"),
]
SEVERITY_DEFS = [
    ("高", "業務・範囲・費用・日程に響く、または他の文書に波及する", "次の回の再レビューで確認する"),
    ("中", "内容の誤り・不足で、業務には響かない", "回答と修正で閉じる"),
    ("低", "表記・体裁・誤字", "回答と修正で閉じる"),
]
POLICY_DEFS = [
    ("修正する", "成果物を直す。原因と反映した版を書く"),
    ("回答のみ", "直さず、対応内容に答えや理由を書く"),
    ("変更管理へ", "合意した範囲の外なので、変更管理台帳に起こす（CR の番号を書く）"),
    ("問合せへ", "開発側が答えを持たないので、問合せ一覧に起こす（INQ の番号を書く）"),
    ("次の工程で対応", "この工程の成果物では直さず、次の工程で反映する"),
    ("対応しない", "直さないことを発注元と合意した"),
]
CAUSE_DEFS = [   # (原因, 定義, 起因)。起因は原因から決め、列を持たない
    ("記載の誤り", "転記・計算・誤字", "開発側"),
    ("考慮の漏れ", "ケース・例外・非機能の抜け", "開発側"),
    ("表現の不明確", "読み手に伝わらない・あいまい", "開発側"),
    ("文書間の不整合", "他の章・他の文書と食い違う", "開発側"),
    ("認識の相違", "ヒアリング・要件の読み違い", "双方"),
    ("標準・規約の違反", "様式・用語・命名の決まりに合わない", "開発側"),
    ("前提の変化", "発注元の方針の変更・新しい情報", "発注元"),
    ("情報の提供待ち", "回答待ちで仮置きしていた", "発注元"),
]
CATEGORIES = [c for c, _, _ in CATEGORY_DEFS]
POLICIES = [p for p, _ in POLICY_DEFS]
CAUSES = [c for c, _, _ in CAUSE_DEFS]
ORIGIN = {c: o for c, _, o in CAUSE_DEFS}
CUSTOMER_TYPE, INTERNAL_TYPE = "客先", "内部"
# 内部レビュー（受託側の中だけ）の指摘は、客先と回す台帳に置かず社内の台帳に分ける（2026-12-24 の決め）。ファイル名で台帳の区分を見て、
# レビューの記録の「レビューの種類」がそれと違えば取込を止める（RV16）
INNER_MARK = "指摘表_社内"
INNER_LABELS = {"reviewers": "レビュー者（社内）", "handlers": "指摘対応者（社内）"}
REVIEW_TYPES = [INTERNAL_TYPE, CUSTOMER_TYPE]
REVIEW_FORMS = ["会議", "持ち回り"]
WORK_REVIEW, WORK_FIX, WORK_CHECK = "レビュー", "指摘の対応", "確認"
WORKS = [WORK_REVIEW, WORK_FIX, WORK_CHECK]
HOUR_KEYS = {WORK_REVIEW: "review_h", WORK_FIX: "fix_h", WORK_CHECK: "check_h"}
UNITS = ["枚", "行", "節"]   # 規模の単位: PowerPoint のスライド・Excel の表の行・HTML の章と節

# 書く側（2026-12-21 オーナー指摘「レビュー者（発注元）と指摘対応者（開発側）で表のヘッダの色分けてほしい」）
CUSTOMER, VENDOR, BOTH = "発注元", "開発側", "両方"
SIDES = [CUSTOMER, VENDOR]
SIDE_FILL = {CUSTOMER: "indigo", VENDOR: "indigo_light", BOTH: "rule"}   # style.yaml の色。濃さが違うので白黒の印刷でも分かる
SIDE_INK = {CUSTOMER: "white", VENDOR: "ink", BOTH: "ink"}
SIDE_BAND = {CUSTOMER: "発注元（レビュー者）が書く", VENDOR: "開発側（指摘対応者）が書く", BOTH: "レビュー・対応をした人が書く"}

INNER_BAND = {CUSTOMER: "レビューした人が書く", VENDOR: "指摘に対応した人が書く", BOTH: SIDE_BAND[BOTH]}
VERDICTS = ["合格", "条件つき合格", "再レビュー"]
INNER_TITLE = "（社内のレビュー。客先に渡さない）"
VERDICT_DEFS = [
    ("合格", "成果物をそのまま次へ進めてよい"),
    ("条件つき合格", "残りの指摘を対応期限までに直すことを条件に、次へ進めてよい。条件を書く"),
    ("再レビュー", "直した後に、もう一度レビューする。理由を書き、次の回の記録を足す"),
]
FIXED_LISTS = {
    "review_status": {"label": "レビュー指摘の状態", "values": STATUSES},
    "review_category": {"label": "指摘の区分", "values": CATEGORIES},
    "review_severity": {"label": "指摘の重要度", "values": SEVERITIES},
    "review_policy": {"label": "指摘の対応方針", "values": POLICIES},
    "review_cause": {"label": "指摘の原因", "values": CAUSES},
    "review_spread": {"label": "横展開の有無", "values": SPREAD},
    "review_type": {"label": "レビューの種類", "values": REVIEW_TYPES},
    "review_form": {"label": "レビューの形式", "values": REVIEW_FORMS},
    "review_work": {"label": "レビューの作業", "values": WORKS},
    "review_unit": {"label": "規模の単位", "values": UNITS},
    "review_side": {"label": "側", "values": SIDES},
    "review_verdict": {"label": "回の結論", "values": VERDICTS},
    # 前の形の台帳の確認だけに使う
    "review_kind": {"label": "指摘ステータス（前の形の区分）", "values": KINDS},
}

# 指摘の表の列: (キー, 見出し, 幅, 種類)。種類: text・date・int・list:{一覧}・person。並びは 2026-12-24 の設計の順
COLS = [
    ("no", "No", 5, "int"),
    ("round", "回", 4.5, "int"),
    ("where", "指摘箇所", 18, "text"),
    ("category", "区分", 11, "list:review_category"),
    ("severity", "重要度", 7, "list:review_severity"),
    ("what", "指摘内容", 34, "text"),
    ("by", "レビュー者", 11, "person"),
    ("raised", "起票日", 11, "date"),
    ("policy", "対応方針", 15, "list:review_policy"),
    ("answer", "対応内容", 34, "text"),
    ("cause", "原因", 13, "list:review_cause"),
    ("fixed_ver", "反映した版", 8, "text"),
    ("spread", "横展開", 7, "list:review_spread"),
    ("spread_to", "横展開先", 11, "text"),
    ("handler", "対応者", 11, "person"),
    ("due", "対応期限", 11, "date"),
    ("answered", "回答日", 11, "date"),
    ("status", "状態", 10, "list:review_status"),
    ("closed", "確認日", 11, "date"),
]
SIDE = {k: CUSTOMER for k in ("no", "round", "where", "category", "severity", "what", "by", "raised", "closed")}
SIDE.update({k: VENDOR for k in ("policy", "answer", "cause", "fixed_ver", "spread", "spread_to", "handler", "due", "answered", "status")})
C = {k: i for i, (k, _, _, _) in enumerate(COLS, 1)}
SPLIT = C["policy"]   # 開発側の欄の始まりの列

# レビューの記録の列: (キー, 見出し, 幅, 種類, 書く側)。1 行 = 1 人 × 1 回
LOG_SHEET = "レビューの記録"
LOG_COLS = [
    ("round", "回", 5, "int", VENDOR),
    ("rtype", "レビューの種類", 9, "list:review_type", VENDOR),
    ("version", "対象の版", 9, "text", VENDOR),
    ("scope", "対象の範囲", 18, "text", VENDOR),
    ("size", "規模", 8, "num", VENDOR),
    ("unit", "規模の単位", 7, "list:review_unit", VENDOR),
    ("date", "実施日", 11, "date", BOTH),
    ("form", "形式", 9, "list:review_form", BOTH),
    ("person", "氏名", 14, "person", BOTH),
    ("role", "所属", 9, "auto", BOTH),
    ("work", "作業", 11, "list:review_work", BOTH),
    ("hours", "工数（時間）", 9, "hours", BOTH),
]
# 回の結論の列: (キー, 見出し, 幅, 種類)。回ごとに 1 行。発注元が書く（デジタル庁の工程レビュー結果シートの結論と同じ使い方）
CONCL_SHEET = "回の結論"
CONCL_COLS = [
    ("round", "回", 6, "int"),
    ("verdict", "結論", 14, "list:review_verdict"),
    ("condition", "条件・再レビューの理由", 46, "text"),
    ("judge", "判断した人", 14, "person"),
    ("judged", "判断日", 11, "date"),
]
CC = {k: i for i, (k, _, _, _) in enumerate(CONCL_COLS, 1)}
CONCL_HEAD = 3
CONCL_ROWS = 10
LC = {k: i for i, (k, _, _, _, _) in enumerate(LOG_COLS, 1)}
LOG_HEAD = 4
LOG_FIRST = LOG_HEAD + 1
LOG_ROWS = 200
LOG_HELP = {"reviewers": len(LOG_COLS) + 1, "handlers": len(LOG_COLS) + 2, "people": len(LOG_COLS) + 3}   # 隠した補助の列（人の一覧を数式で作る）

# 前の形の台帳の見出し → キー。取り込みと確認のために読む（壊さない）。
# 2026-12-21 の形（指摘対応者・対応ステータス）と、2026-12-20 の 19 列の形。今の形と同じ見出しはそのまま当たる
LEGACY = {
    "指摘対応者": "handler", "対応ステータス": "status",
    "成果物の版": "version", "レビュー確認日": "found", "指摘者（客先）": "by", "指摘ステータス": "kind",
    "該当指摘箇所": "where", "指摘内容に関する回答": "answer", "回答者": "answerer",
    "レビュー対応者": "handler", "レビュー工数（時間）": "review_h", "指摘修正工数（時間）": "fix_h", "横展開の有無": "spread",
    "完了確認日": "closed",
}
OLD19 = ("指摘者（客先）", "該当指摘箇所", "指摘内容に関する回答", "指摘ステータス", "レビュー確認日")   # この見出しがあれば 19 列の形

# ヘッダの欄（表の上）: (キー, 見出し, 種類, 行の数, 書く側)。完了日のほかは、表とレビューの記録から数式で出る（人は二重に書かない）
HEAD_FIELDS = [
    ("reviewers", "レビュー者（発注元）", "person", 5, CUSTOMER),
    ("raised", "起票日", "date", 1, CUSTOMER),
    ("reviewed", "レビュー日", "date", 1, CUSTOMER),
    ("completed", "完了日", "date", 1, CUSTOMER),
    ("handlers", "指摘対応者（開発側）", "person", 5, VENDOR),
]
LEGACY_HEAD = [   # 前の形の台帳のヘッダにあった工数の欄（読むだけ。今の台帳には出さない）
    ("review_h", "レビュー工数（時間）", "hours", 1, CUSTOMER),
    ("fix_h", "対応工数（時間）", "hours", 1, VENDOR),
]
HF = {k: (lb, kind, n, side) for k, lb, kind, n, side in [*HEAD_FIELDS, *LEGACY_HEAD]}
BAND = 5            # 書く側の帯（ヘッダの欄の上）
HTOP = BAND + 1     # ヘッダの欄の最初の行
PEOPLE_N = 5        # レビュー者・指摘対応者の行の数（オーナー「複数人選択出来るよう 5 行くらい」）
HEAD = HTOP + PEOPLE_N + 3 + 2   # 表の見出しの行（ヘッダの欄 8 行 → 空き 1 行 → 帯 1 行 → 見出し）
FIRST = HEAD + 1
ROWS = 300          # 入力規則・書式・数式を付ける行の数（足りなければ行を挿入すると範囲が広がる）
DATE_FMT = "yyyy/m/d"


def head_cells() -> dict[str, list[str]]:
    """ヘッダの欄の値のセル（キー → ['D6', …]）。発注元の欄は A:C が見出しで D からが値、開発側は対応方針の列が見出し（左のセルに値を入れる）。"""
    from openpyxl.utils import get_column_letter
    out: dict[str, list[str]] = {}
    row = {CUSTOMER: HTOP, VENDOR: HTOP}
    col = {CUSTOMER: get_column_letter(C["category"]), VENDOR: get_column_letter(SPLIT + 1)}
    for k, _, _, n, side in HEAD_FIELDS:
        out[k] = [f"{col[side]}{row[side] + i}" for i in range(n)]
        row[side] += n
    return out


# 欄ごとに書くことと記入例（記入のしかたのシート。台帳の本体には例の行を入れない）
GUIDE = {
    "reviewers": ("自動。レビューの記録で、発注元の人が「レビュー」をした行の人（5 人まで）", "情報システム部"),
    "raised": ("自動。指摘の起票日のいちばん早い日", "2027/4/13"),
    "reviewed": ("自動。客先のレビューの実施日のいちばん早い日", "2027/4/12"),
    "completed": ("客先レビューを終えた日（全部の指摘を閉じ、発注元が確認した日）", "2027/4/20"),
    "handlers": ("自動。レビューの記録で「指摘の対応」をした人（5 人まで）", "開発側の担当"),
}
CONCL_GUIDE = {
    "round": ("レビューの回（レビューの記録の回）", "1"),
    "verdict": ("下の「回の結論」の表から選ぶ", "条件つき合格"),
    "condition": ("条件つき合格の条件、再レビューの理由", "指摘 3 を 4/20 までに直す"),
    "judge": ("結論を出した発注元の人", "情報システム部"),
    "judged": ("結論を出した日", "2027/4/16"),
}
LOG_GUIDE = {
    "round": ("レビューの回（1 回目は 1。再レビューは次の数）", "1"),
    "rtype": ("内部（開発側の中のレビュー）か客先（発注元のレビュー）", "客先"),
    "version": ("レビューに出した版", "0.3 版"),
    "scope": ("レビューした章。全体なら「全体」", "3 章"),
    "size": ("レビューした分量の数。空きなら取り込むときに道具が成果物から数える", "24"),
    "unit": ("規模の単位（PowerPoint は枚・Excel は行・HTML は節）", "枚"),
    "date": ("レビューした日", "2027/4/12"),
    "form": ("会議か持ち回り", "会議"),
    "person": ("その回にレビュー・対応・確認をした人（関係者の一覧から選ぶ）。発注元の人も開発側の人も書く", "情報システム部"),
    "role": ("自動。関係者の一覧の側（発注元・開発側）", "発注元"),
    "work": ("レビュー・指摘の対応・確認（直しを確かめる）。1 行は 1 人 × 1 回 × 1 作業", "レビュー"),
    "hours": ("その人がその回のその作業にかけた時間（時間）。回・氏名・作業を必ず書く", "1.5"),
}
COL_GUIDE = {
    "no": ("指摘の番号。台帳の中で重ならない数（1 から）", "1"),
    "round": ("どの回のレビューの指摘か（レビューの記録の回）", "1"),
    "where": ("章・節・表の行の ID など、どこへの指摘か", "3-2 受注の登録の流れ・手順 4"),
    "category": ("下の「区分」の表から選ぶ", "不足"),
    "severity": ("下の「重要度」の表から選ぶ", "中"),
    "what": ("指摘の中身（発注元の言葉のまま）", "返品の受注の手順が無い"),
    "by": ("その指摘をしたレビュー者", "情報システム部"),
    "raised": ("指摘を書いた日", "2027/4/13"),
    "policy": ("下の「対応方針」の表から選ぶ", "修正する"),
    "answer": ("直した中身・答え・理由。変更管理台帳や問合せ一覧に移したときは、その番号（CR-001・INQ-002）", "手順 4 の後に返品の受付を足す"),
    "cause": ("下の「原因」の表から選ぶ。対応方針が「修正する」のときは必ず書く", "考慮の漏れ"),
    "fixed_ver": ("直した中身を入れた版", "0.4 版"),
    "spread": ("同じ誤りが他の成果物にもあるか", "有"),
    "spread_to": ("横展開が「有」のとき、直す先の成果物 ID", "DOC-R02"),
    "handler": ("その指摘を直す・答える開発側の人", "開発側の担当"),
    "due": ("この指摘を直す・答える期限。重要度と対応方針が決まったら入れる", "2027/4/19"),
    "answered": ("発注元に答えた日", "2027/4/15"),
    "status": ("未着手 → 対応中 → 回答済 → 確認待ち → 完了。回答に納得できなければ再指摘（対応中に戻る）。直さないと合意したら対応しない", "確認待ち"),
    "closed": ("発注元が完了を確認した日", "2027/4/20"),
}


TARGET_STAGES = ("要件定義",)
EXCLUDE_PHASES = ("横断", "詳細設計")


def is_target(d: dict) -> bool:
    if not isinstance(d, dict) or not d.get("id"):
        return False
    if d.get("review") is not None:
        return bool(d["review"])
    if d.get("builtin") or d.get("status") == "廃止" or d.get("audience") == "社内" or tailor.excluded(d):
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
    """成果物ごとの台帳の名前（tools/deliverable_paths.py の review_name）。"""
    return DP.review_name(d)


def existing(folder: pathlib.Path, did: str, internal: bool = False) -> pathlib.Path | None:
    """同じ成果物 ID の台帳（名前が変わっていても ID で探す）。internal は社内のレビューの台帳。"""
    if not folder.is_dir():
        return None
    prefix = DP.REVIEW_INNER_PREFIX if internal else PREFIX
    return next((p for p in sorted(folder.glob(f"{prefix}{did}_*.xlsx")) if not p.name.startswith("~$")), None)


def ensure(folder: pathlib.Path, docs: list[dict], people: list[tuple[str, str]], lists: dict | None = None,
           today: str = "", sides: dict | None = None) -> tuple[list[pathlib.Path], list[pathlib.Path]]:
    """台帳が無い成果物にだけ空の台帳を作る。([全部の台帳], [今回作った台帳])。ある台帳は書かない。
    ただし前の形の空の雛形（指摘の行もヘッダの値も無いもの。生成器が作ったまま）は今の形で作り直し、関係者に足した人は残す。
    人が何か書いた雛形は作り直さない。"""
    folder.mkdir(parents=True, exist_ok=True)
    allp, new = [], []
    for d in docs:
        p = existing(folder, str(d["id"]))
        who, side_of_ = people, sides
        if p is not None and stale_template(p):
            pr = parse(p)
            who = list(dict.fromkeys([*people, *[(n, f) for n, f in pr["people"] if n not in {x for x, _ in people}]]))
            side_of_ = {**pr["sides"], **(sides or {})}
            p.unlink()
            p = None
        if p is None:
            p = folder / file_name(d)
            build(p, d, who, lists, today, side_of_)
            new.append(p)
        allp.append(p)
        if existing(folder, str(d["id"]), internal=True) is None:   # 社内のレビューの台帳（一覧には数えない）
            build(folder / DP.review_inner_name(d), d, people, lists, today, sides, internal=True)
    return allp, new


def _blank_ledger(pr: dict) -> bool:
    return not pr["error"] and not pr["rows"] and not pr["log"] and not any(pr["fields"].values())


def drop_blank(folder: pathlib.Path, ids: list[str]) -> list[pathlib.Path]:
    """作らないと決めた文書の台帳の雛形を消す。指摘の行もヘッダの値も無いものだけ（人が書いた台帳は残す）。消したファイル。"""
    gone = []
    for did, internal in ((i, k) for i in ids for k in (False, True)):
        p = existing(folder, did, internal)
        if p is None:
            continue
        if _blank_ledger(parse(p)):
            p.unlink()
            gone.append(p)
    return gone


def stale_template(p: pathlib.Path) -> bool:
    """前の形の空の雛形か（2026-12-21 の形か 19 列の形で、何も書いていない）。読めない台帳は作り直さない。"""
    pr = parse(p)
    if pr["error"] or pr["shape"] == NEW_SHAPE:
        return False
    return _blank_ledger(pr) if pr["shape"] == SHAPE_1221 else not pr["rows"]


def people_list(stakeholders: dict | None, plan: dict | None, short=None) -> list[tuple[str, str]]:
    """関係者の一覧: [(呼び名, 元の呼び名)]。関係者（stakeholders.yaml）の短い呼び名（abbr → label → role）と、
    PJ の体制（plan.yaml の team）の who の個人（SH の ID でない値）。WBS のチームと担当者の一覧（wbs_sheet.roster）と同じ元。"""
    return [(n, f) for n, (f, _) in _people(stakeholders, plan).items()]


def people_sides(stakeholders: dict | None, plan: dict | None) -> dict[str, str]:
    """呼び名（と元の呼び名）→ 側（発注元 / 開発側）。体制の個人は開発側。"""
    out: dict[str, str] = {}
    for n, (f, side) in _people(stakeholders, plan).items():
        out[n] = side
        if f:
            out.setdefault(f, side)
    return out


def _people(stakeholders: dict | None, plan: dict | None) -> dict[str, tuple[str, str]]:
    import org_layout
    out: dict[str, tuple[str, str]] = {}
    for r in (stakeholders or {}).get("items") or (stakeholders or {}).get("stakeholders") or []:
        if not isinstance(r, dict) or not r.get("id"):
            continue
        shown = next((str(r[k]).strip() for k in ("abbr", "label", "role", "name") if r.get(k) and str(r[k]).strip()), str(r["id"]))
        full = next((str(r[k]).strip() for k in ("role", "label", "name") if r.get(k) and str(r[k]).strip()), "")
        out.setdefault(shown, (full if full != shown else "", VENDOR if org_layout.side_or_guess(r) == VENDOR else CUSTOMER))   # 所属が無ければ前と同じ見分け
    for row in (plan or {}).get("team") or [] if isinstance((plan or {}).get("team"), list) else []:
        ws = row.get("who") if isinstance(row, dict) else None
        for w in ws if isinstance(ws, list) else [ws]:
            w = str(w or "").strip()
            if w and not re.fullmatch(id_shapes.of("SH"), w):
                out.setdefault(w, ("", VENDOR))
    return out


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


def build(path: pathlib.Path, d: dict, people: list[tuple[str, str]], lists: dict | None = None, today: str = "",
          sides: dict | None = None, internal: bool = False) -> None:
    """空の台帳を 1 つ作る。sides は呼び名 → 側（無ければ呼び名に「開発側」を含むものだけ開発側、ほかは空きで人が選ぶ）。
    internal は社内のレビューの台帳（客先に渡さない。レビューの種類は内部だけを選べる）。"""
    import render_forms
    from openpyxl import Workbook
    lists = {**(lists or {}), **FIXED_LISTS}
    lists["review_type"] = {**lists["review_type"], "values": [INTERNAL_TYPE if internal else CUSTOMER_TYPE]}
    wb = Workbook()
    ST.excel_workbook(wb)
    ws = wb.active
    ws.title = LOG_SHEET
    log_sheet(wb, ws, d, lists, internal)
    finding_sheet(wb, wb.create_sheet(SHEET), d, lists, internal)
    conclusion_sheet(wb, wb.create_sheet(CONCL_SHEET), d, lists, internal)
    summary_sheet(wb, d, internal)
    guide_sheet(wb, internal)
    people_sheet(wb, people, {n: (sides or {}).get(n) or (VENDOR if VENDOR in n else "") for n, _ in people}, lists)
    wb.active = 0
    where = ("社内の置き場所に置き、客先に渡さない。内部レビュー（受託側の中）の指摘だけを書く。" if internal
             else "共有の場（SharePoint 等）に置いて発注元と回す。客先と行うレビューの指摘だけを書く。")
    render_forms.source_sheet(wb, f"本表は「{d.get('name')}」のレビュー指摘の台帳の雛形で、生成器が作った。{where}"
                                  "行は人が書く。ヘッダの欄と集計のシートは数式で、行を直すと変わる。",
                              {"date": today or "—", "revisions": None})
    render_forms.finish_book(wb, {})
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    wb.save(path)
    render_forms.fix_zip(path, render_forms.stamp(today))


def _side_cell(c, side: str, bold: bool = True) -> None:
    """書く側の色の見出しのセル（発注元は濃い藍に白の字・開発側は薄い藍に墨の字・両方は罫の灰青に墨の字）。"""
    from openpyxl.styles import PatternFill
    ST.excel_header(c)
    c.fill = PatternFill("solid", fgColor=ST.color(SIDE_FILL[side]))
    c.font = _font(bold=bold, color=ST.color(SIDE_INK[side]))


def _band(ws, r: int, spans: list[tuple[str, int, int]], internal: bool = False) -> None:
    """書く側の帯（列のまとまりの上）。色だけに頼らず、文字でも書く側を示す。"""
    from openpyxl.styles import Alignment
    for side, c0, c1 in spans:
        c = ws.cell(row=r, column=c0, value=(INNER_BAND if internal else SIDE_BAND)[side] if c1 > c0
                    else "レビュー者" if internal and side == CUSTOMER else side)
        for j in range(c0, c1 + 1):
            _side_cell(ws.cell(row=r, column=j), side)
        c.alignment = Alignment(horizontal="center", vertical="center")
        if c1 > c0:
            ws.merge_cells(start_row=r, end_row=r, start_column=c0, end_column=c1)


def _runs(sides: list[str]) -> list[tuple[str, int, int]]:
    """列の書く側の並び → [(側, 始まりの列, 終わりの列)]。"""
    out: list[tuple[str, int, int]] = []
    for j, s_ in enumerate(sides, 1):
        if out and out[-1][0] == s_:
            out[-1] = (s_, out[-1][1], j)
        else:
            out.append((s_, j, j))
    return out


def _log_rng(key: str, fixed: bool = True) -> str:
    from openpyxl.utils import get_column_letter
    col = get_column_letter(LC[key] if key in LC else LOG_HELP[key])
    return f"{quote(LOG_SHEET)}!${col}${LOG_FIRST}:${col}${LOG_FIRST + LOG_ROWS - 1}"


def head_formula(key: str, i: int = 0, internal: bool = False) -> str:
    """ヘッダの欄の数式（完了日は人が書くので無い）。"""
    if key in ("reviewers", "handlers"):
        return f'=IFERROR(INDEX({_log_rng("person")},MATCH({i + 1},{_log_rng(key)},0)),"")'
    if key == "raised":
        r = f"${_L('raised')}${FIRST}:${_L('raised')}${FIRST + ROWS - 1}"
        cond = f'{_log_rng("rtype")},"{INTERNAL_TYPE if internal else CUSTOMER_TYPE}"'   # derived_head と同じ
        first = f'_xlfn.MINIFS({_log_rng("date")},{cond})'
        return (f'=IF(COUNT({r})=0,"",IF(COUNTIFS({cond},{_log_rng("date")},"<>")=0,MIN({r}),'
                f'IF(COUNTIF({r},">="&{first})=0,MIN({r}),_xlfn.MINIFS({r},{r},">="&{first}))))')
    if key == "reviewed":
        cond = f'{_log_rng("rtype")},"{INTERNAL_TYPE if internal else CUSTOMER_TYPE}"'
        return (f'=IF(COUNTIFS({cond},{_log_rng("date")},"<>")=0,"",'
                f'_xlfn.MINIFS({_log_rng("date")},{cond}))')
    return ""


def head_block(ws, internal: bool = False) -> None:
    """ヘッダの欄（表の上）: 発注元の欄は A:C に見出し・D からが値、開発側の欄は対応方針の列に見出し・右に値。人の欄は 5 行。"""
    from openpyxl.styles import Alignment, Border, Side
    from openpyxl.utils import coordinate_to_tuple
    _band(ws, BAND, [(CUSTOMER, 1, SPLIT - 1), (VENDOR, SPLIT, len(COLS))], internal)
    line = Side(style="thin", color=ST.color("rule"))
    lab_cols = {CUSTOMER: (1, C["where"]), VENDOR: (SPLIT, SPLIT)}
    val_end = {CUSTOMER: SPLIT - 1, VENDOR: len(COLS)}
    cells = head_cells()
    for k, lb, kind, n, side in HEAD_FIELDS:
        r0, _ = coordinate_to_tuple(cells[k][0])
        l0, l1 = lab_cols[side]
        width = sum(COLS[j - 1][2] for j in range(l0, l1 + 1))
        c = ws.cell(row=r0, column=l0, value=head(INNER_LABELS.get(k, lb) if internal else lb, width))
        for rr in range(r0, r0 + n):
            for j in range(l0, l1 + 1):
                _side_cell(ws.cell(row=rr, column=j), side)
        c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        if n == 1 and "\n" in c.value:
            ws.row_dimensions[r0].height = DL.row_height_pt(2, ST.pt("table", "excel"))
        if n > 1 or l1 > l0:
            ws.merge_cells(start_row=r0, end_row=r0 + n - 1, start_column=l0, end_column=l1)
        for i, ref in enumerate(cells[k]):
            r, cc = coordinate_to_tuple(ref)
            for j in range(cc, val_end[side] + 1):
                v = ws.cell(row=r, column=j)
                v.border = Border(top=line, bottom=line, left=line if j == cc else None, right=line if j == val_end[side] else None)
                v.font = _font(color=ST.color("ink"))
            v0 = ws.cell(row=r, column=cc, value=head_formula(k, i, internal) or None)
            v0.alignment = Alignment(horizontal="right" if kind == "hours" else "center" if kind == "date" else "left", vertical="center")
            if kind == "date":
                v0.number_format = DATE_FMT
            elif kind == "hours":
                v0.number_format = "0.0#"
            ws.merge_cells(start_row=r, end_row=r, start_column=cc, end_column=val_end[side])


def _validations(wb, ws, cols: list[tuple[int, str]], first: int, last: int, lists: dict, extra: dict | None = None) -> None:
    """列の入力規則: 一覧（隠したシート「リスト」）・人（関係者のシート）・日付・時間・番号。extra は {種類: [セル]}。"""
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    for j, kind in cols:
        if kind.startswith("list:"):
            DL.add_dropdown(wb, ws, j, first, last, kind[5:], lists)
    dvs = {
        "person": DataValidation(type="list", formula1=NAME_PEOPLE, allow_blank=True, showErrorMessage=True, errorStyle="stop",
                                 errorTitle="一覧に無い人", showInputMessage=False,
                                 error=f"「{PEOPLE_SHEET}」のシートの一覧にある人を選んでください（無ければ一覧に足してから選ぶ）。"),
        "date": DataValidation(type="date", operator="greaterThan", formula1="DATE(2000,1,1)", allow_blank=True, showErrorMessage=True,
                               errorStyle="stop", errorTitle="日付ではない", error="日付（例 2027/4/1）を入れてください。"),
        "hours": DataValidation(type="decimal", operator="between", formula1="0", formula2="10000", allow_blank=True,
                                showErrorMessage=True, errorStyle="stop", errorTitle="時間ではない",
                                error="時間を 0 以上の数で入れてください（例 1.5）。"),
        "num": DataValidation(type="decimal", operator="greaterThan", formula1="0", allow_blank=True, showErrorMessage=True,
                              errorStyle="stop", errorTitle="数ではない", error="0 より大きい数を入れてください。"),
        "int": DataValidation(type="whole", operator="greaterThan", formula1="0", allow_blank=True, showErrorMessage=True,
                              errorStyle="stop", errorTitle="番号ではない", error="1 以上の整数を入れてください。"),
    }
    for kind, dv in dvs.items():
        for j, kd in cols:
            if kd == kind:
                dv.add(f"{get_column_letter(j)}{first}:{get_column_letter(j)}{last}")
        for ref in (extra or {}).get(kind) or []:
            dv.add(ref)
        if dv.sqref.ranges:
            ws.add_data_validation(dv)


def log_sheet(wb, ws, d: dict, lists: dict, internal: bool = False) -> None:
    """レビューの記録: 1 行 = 1 人 × 1 回 × 1 作業。工数の合計（集計のシート）とヘッダの人はここから数式で出る。"""
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter
    last = LOG_FIRST + LOG_ROWS - 1
    width = sum(c[2] for c in LOG_COLS)
    ST.excel_title(ws.cell(row=1, column=1, value=f"{d.get('name')} のレビューの記録{INNER_TITLE if internal else ''}"))
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(LOG_COLS))
    note(ws, 2, "レビューの回ごとに、レビュー・指摘の対応・確認をした人と工数（時間）を、1 人 × 1 回 × 1 作業で 1 行ずつ書く。"
                "発注元の人も開発側の人も同じ表に書く。指摘のシートのヘッダの欄と集計のシートの工数は、この表から数式で出る。所属は関係者の一覧から出る。",
         len(LOG_COLS), width)
    for j, (_, _, w, _, _) in enumerate(LOG_COLS, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    _band(ws, LOG_HEAD - 1, _runs([c[4] for c in LOG_COLS]), internal)
    for j, (_, lb, w, _, _) in enumerate(LOG_COLS, 1):
        ws.cell(row=LOG_HEAD, column=j, value=head(lb, w))
    ST.excel_table(ws, LOG_HEAD, 1, last, len(LOG_COLS), id_col=None)
    for j, (_, _, _, _, side) in enumerate(LOG_COLS, 1):
        _side_cell(ws.cell(row=LOG_HEAD, column=j), side)
    ws.row_dimensions[LOG_HEAD].height = DL.row_height_pt(max(len(head(lb, w).split("\n")) + (DL.dwidth(lb) > w and "（" not in lb)
                                                              for _, lb, w, _, _ in LOG_COLS), ST.pt("table", "excel"))
    person = f"{get_column_letter(LC['person'])}"
    work, role = get_column_letter(LC["work"]), get_column_letter(LC["role"])
    sq = quote(PEOPLE_SHEET)
    for r in range(LOG_FIRST, last + 1):
        for j, (k, _, _, kind, _) in enumerate(LOG_COLS, 1):
            c = ws.cell(row=r, column=j)
            c.alignment = Alignment(horizontal="left" if kind in ("text", "person") else "center", vertical="top",
                                    wrap_text=kind in ("text", "person"))
            if kind == "date":
                c.number_format = DATE_FMT
            elif kind == "hours":
                c.number_format = "0.0#"
        p = f"${person}{r}"
        ws.cell(row=r, column=LC["role"], value=f'=IF({p}="","",IFERROR(VLOOKUP({p},{sq}!$A$5:$C$1000,3,FALSE)&"",""))')
        for key, side_, work_ in (("reviewers", VENDOR if internal else CUSTOMER, WORK_REVIEW), ("handlers", VENDOR, WORK_FIX)):
            j = LOG_HELP[key]
            col = get_column_letter(j)
            ws.cell(row=r, column=j, value=(
                f'=IF(AND({p}<>"",${work}{r}="{work_}",${role}{r}="{side_}"),IF(COUNTIFS(${person}${LOG_FIRST}:${person}{r},{p},'
                f'${work}${LOG_FIRST}:${work}{r},"{work_}",${role}${LOG_FIRST}:${role}{r},"{side_}")=1,'
                f'MAX({col}${LOG_HEAD}:{col}{r - 1})+1,""),"")'))
        j = LOG_HELP["people"]
        col = get_column_letter(j)
        ws.cell(row=r, column=j, value=(f'=IF({p}="","",IF(COUNTIF(${person}${LOG_FIRST}:${person}{r},{p})=1,'
                                        f'MAX({col}${LOG_HEAD}:{col}{r - 1})+1,""))'))
    for j in LOG_HELP.values():
        ws.column_dimensions[get_column_letter(j)].hidden = True
    for j, (_, lb, w, _, _) in enumerate(LOG_COLS, 1):
        ws.cell(row=LOG_HEAD, column=j).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    _validations(wb, ws, [(j, c[3]) for j, c in enumerate(LOG_COLS, 1)], LOG_FIRST, last, lists)
    ws.auto_filter.ref = f"A{LOG_HEAD}:{get_column_letter(len(LOG_COLS))}{last}"
    ws.print_area = f"A1:{get_column_letter(len(LOG_COLS))}{last}"
    DL.print_setup(ws, (LOG_HEAD - 1, LOG_HEAD), ST.excel_page({"orientation": "landscape"}), freeze=f"B{LOG_FIRST}")


def finding_sheet(wb, ws, d: dict, lists: dict, internal: bool = False) -> None:
    from openpyxl.formatting.rule import Rule
    from openpyxl.styles import Alignment
    from openpyxl.styles.differential import DifferentialStyle
    from openpyxl.utils import get_column_letter
    last = FIRST + ROWS - 1
    width = sum(w for _, _, w, _ in COLS)
    ST.excel_title(ws.cell(row=1, column=1, value=f"{d.get('name')} のレビュー指摘表{INNER_TITLE if internal else ''}"))
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(COLS))
    ws.cell(row=2, column=1, value="対象の成果物").font = _font(bold=True, color=ST.color("ink"))
    ws.merge_cells(start_row=2, end_row=2, start_column=1, end_column=C["where"])
    t = ws.cell(row=2, column=C["where"] + 1, value=f"{d.get('name')}（{d['id']}）")
    t.font = _font(bold=True, color=ST.color("ink"))
    ws.merge_cells(start_row=2, end_row=2, start_column=C["where"] + 1, end_column=len(COLS))
    who = ("濃い藍の欄はレビューした人が、薄い藍の欄は指摘に対応した人が書く。" if internal else "濃い藍の欄は発注元が、薄い藍の欄は開発側が書く。")
    agreed = "レビューした人" if internal else "発注元"
    note(ws, 3, f"下の表に 1 行 1 指摘を書く。{who}区分・重要度・対応方針・原因・状態は一覧から選ぶ"
                f"（定義は「記入のしかた」のシート）。指摘は状態を完了か対応しない（{agreed}が合意したもの）にして閉じる。"
                "全部を閉じたらヘッダの完了日を入れる。閉じた行は灰色になり、対応期限を過ぎた指摘は期限に色が付く。", len(COLS), width)
    for j, (_, _, w, _) in enumerate(COLS, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    head_block(ws, internal)
    _band(ws, HEAD - 1, _runs([SIDE[k] for k, _, _, _ in COLS]), internal)
    for j, (_, label_, w, _) in enumerate(COLS, 1):
        ws.cell(row=HEAD, column=j, value=head(label_, w))
    ST.excel_table(ws, HEAD, 1, last, len(COLS), id_col=None)
    for j, (k, _, _, _) in enumerate(COLS, 1):
        _side_cell(ws.cell(row=HEAD, column=j), SIDE[k])
    for r in range(FIRST, last + 1):
        for j, (_, _, _, kind) in enumerate(COLS, 1):
            c = ws.cell(row=r, column=j)
            # 番号・日付・一覧から選ぶ値は中央、文と人は左
            h = "center" if kind in ("int", "date") or kind.startswith("list:") else "left"
            c.alignment = Alignment(horizontal=h, vertical="top", wrap_text=kind in ("text", "person") or kind.startswith("list:"))
            if kind == "date":
                c.number_format = DATE_FMT
    for j, _ in enumerate(COLS, 1):
        ws.cell(row=HEAD, column=j).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[HEAD].height = DL.row_height_pt(max(sum(DL.lines_needed(x, w) for x in head(lb, w).split("\n"))
                                                          for _, lb, w, _ in COLS), ST.pt("table", "excel"))
    cells = head_cells()
    _validations(wb, ws, [(j, c[3]) for j, c in enumerate(COLS, 1)], FIRST, last, lists, {"date": cells["completed"]})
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
    # 修正するのに原因が空きの欄
    pol, cause = f"${_L('policy')}{FIRST}", _L("cause")
    ws.conditional_formatting.add(f"{cause}{FIRST}:{cause}{last}", Rule(
        type="expression", formula=[f'AND({pol}="修正する",{cause}{FIRST}="")'], dxf=warn, stopIfTrue=True))
    due = f"{_L('due')}{FIRST}"
    ws.conditional_formatting.add(f"{due}:{_L('due')}{last}", Rule(
        type="expression", formula=[f'AND(ISNUMBER({due}),{due}<TODAY(),{st}<>"完了",{st}<>"対応しない")'], dxf=warn, stopIfTrue=True))
    ws.conditional_formatting.add(f"A{FIRST}:{end}{last}", Rule(
        type="expression", formula=[f'OR({st}="完了",{st}="対応しない")'], dxf=gray))
    ws.auto_filter.ref = f"A{HEAD}:{end}{last}"
    # 印刷の見出しは帯と表の見出しの 2 行だけ（ヘッダの欄は 1 頁目に 1 回）。画面は表の見出しまでを固定する（ヘッダの欄も見えたまま）
    DL.print_setup(ws, (HEAD - 1, HEAD), ST.excel_page({"orientation": "landscape", "paper": "A3"}), freeze=f"C{FIRST}")


def conclusion_sheet(wb, ws, d: dict, lists: dict, internal: bool = False) -> None:
    """回の結論: 回ごとに 1 行。発注元が合格・条件つき合格・再レビューを書く。"""
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter
    width = sum(c[2] for c in CONCL_COLS)
    ST.excel_title(ws.cell(row=1, column=1, value=f"{d.get('name')} の回の結論{INNER_TITLE if internal else ''}"))
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(CONCL_COLS))
    note(ws, 2, f"レビューの回ごとに、{'レビューした人' if internal else '発注元'}が結論を書く。条件つき合格は条件を、再レビューは理由を書く。",
         len(CONCL_COLS), width)
    for j, (_, _, w, _) in enumerate(CONCL_COLS, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    last = CONCL_HEAD + CONCL_ROWS
    for j, (_, lb, _, _) in enumerate(CONCL_COLS, 1):
        ws.cell(row=CONCL_HEAD, column=j, value=lb)
    ST.excel_table(ws, CONCL_HEAD, 1, last, len(CONCL_COLS), id_col=None)
    for j in range(1, len(CONCL_COLS) + 1):
        _side_cell(ws.cell(row=CONCL_HEAD, column=j), CUSTOMER)
        ws.cell(row=CONCL_HEAD, column=j).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for r in range(CONCL_HEAD + 1, last + 1):
        ws.cell(row=r, column=CC["round"], value=r - CONCL_HEAD)
        for j, (_, _, _, kind) in enumerate(CONCL_COLS, 1):
            c = ws.cell(row=r, column=j)
            c.alignment = Alignment(horizontal="left" if kind in ("text", "person") else "center", vertical="top", wrap_text=True)
            if kind == "date":
                c.number_format = DATE_FMT
    _validations(wb, ws, [(j, c[3]) for j, c in enumerate(CONCL_COLS, 1)], CONCL_HEAD + 1, last, lists)
    DL.print_setup(ws, (CONCL_HEAD, CONCL_HEAD), ST.excel_page({"orientation": "landscape"}), freeze=f"B{CONCL_HEAD + 1}")


def _concl_rng(key: str) -> str:
    from openpyxl.utils import get_column_letter
    col = get_column_letter(CC[key])
    return f"{quote(CONCL_SHEET)}!${col}${CONCL_HEAD + 1}:${col}${CONCL_HEAD + CONCL_ROWS}"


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


def summary_sheet(wb, d: dict, internal: bool = False) -> None:
    """集計（数式）: 状態・区分・重要度・原因ごとの件数と残り、指摘対応者ごと、回ごと（結論）、ヘッダの日付。
    数える行 = 指摘内容のある行。残り = 状態が完了・対応しない以外（品質の目標「文書の指摘の残り」の数え方）。"""
    from openpyxl.styles import Alignment
    ws = wb.create_sheet("集計")
    widths = [26, 14, 13, 14, 14, 12]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + j)].width = w
    ST.excel_title(ws.cell(row=1, column=1, value=f"{d.get('name')} のレビュー指摘の集計{INNER_TITLE if internal else ''}"))
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(widths))
    note(ws, 2, "指摘のシートの表の行（指摘内容のある行）と、レビューの記録（工数を含む）と回の結論を数えた。残りは状態が完了・対応しない以外の件数。"
                "成果物の客先レビューの完了の条件は「記入のしかた」のシートにある。", len(widths), sum(widths))
    live = f'{rng("what")},"<>"'
    sq = quote(SHEET)
    cells = head_cells()
    heads: list[tuple[int, int]] = []   # (見出しの行, 列の数)

    def table(r: int, title: str | None, cols: list[str], rows: list[list], kinds: list[str]) -> int:
        if title:
            ST.excel_title(ws.cell(row=r, column=1, value=title))
            ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=len(widths))
            r += 1
        for j, t in enumerate(cols, 1):
            ws.cell(row=r, column=j, value=t)
        h = r
        for row in rows:
            r += 1
            for j, v in enumerate(row, 1):
                ws.cell(row=r, column=j, value=v)
        ST.excel_table(ws, h, 1, r, len(cols), id_col=None)
        for x in range(h + 1, r + 1):
            for j, k in enumerate(kinds, 1):
                c = ws.cell(row=x, column=j)
                # 数は中央。右寄せにすると、右隣の左寄せの文と間が無くくっつく
                c.alignment = Alignment(horizontal="left" if k == "text" else "center", vertical="top", wrap_text=True)
                c.number_format = {"date": DATE_FMT, "hours": "0.0#", "int": "0", "ratio": "0.00"}.get(k, "General")
        heads.append((h, len(cols)))
        return r + 2

    def bold(r: int, n: int) -> None:
        for j in range(1, n + 1):
            ws.cell(row=r, column=j).font = _font(bold=True, color=ST.color("ink"))

    # 状態ごと
    h = 4
    rows = [[s_, f'=COUNTIFS({live},{rng("status")},"{s_}")'] for s_ in STATUSES]
    rows.append(["（未記入）", f'=COUNTIFS({live},{rng("status")},"")'])
    total = h + len(rows) + 1
    rows.append(["計", f"=COUNTIFS({live})"])
    done = "-".join(f"B{h + 1 + STATUSES.index(x)}" for x in CLOSED)
    rows.append(["残り（完了・対応しない以外）", f"=B{total}-{done}"])
    r = table(h, None, ["状態", "件数"], rows, ["text", "int"])
    bold(total, 2)
    bold(total + 1, 2)
    open_ = f'{rng("status")},"<>完了",{rng("status")},"<>対応しない"'
    for title, key, values in (("区分ごと", "category", CATEGORIES), ("重要度ごと", "severity", SEVERITIES)):
        r = table(r, title, [next(lb for k, lb, _, _ in COLS if k == key), "件数", "残り"],
                  [[v, f'=COUNTIFS({live},{rng(key)},"{v}")', f'=COUNTIFS({live},{rng(key)},"{v}",{open_})'] for v in values]
                  + [["（未記入）", f'=COUNTIFS({live},{rng(key)},"")', f'=COUNTIFS({live},{rng(key)},"",{open_})']],
                  ["text", "int", "int"])
    r = table(r, "原因ごと（直したもの）", ["原因", "件数", "起因"],
              [[v, f'=COUNTIFS({live},{rng("cause")},"{v}")', ORIGIN[v]] for v in CAUSES], ["text", "int", "text"])
    r = table(r, "指摘対応者ごと", ["指摘対応者", "件数", "残り"],
              [[f'=IF({sq}!{ref}="","",{sq}!{ref})', f'=IF({sq}!{ref}="","",COUNTIFS({live},{rng("handler")},{sq}!{ref}))',
                f'=IF({sq}!{ref}="","",COUNTIFS({live},{rng("handler")},{sq}!{ref},{open_}))'] for ref in cells["handlers"]]
              + [["（未記入）", f'=COUNTIFS({live},{rng("handler")},"")', f'=COUNTIFS({live},{rng("handler")},"",{open_})']],
              ["text", "int", "int"])
    rounds = []
    for n in range(1, 6):
        has = f'COUNTIFS({_log_rng("round")},{n})=0'
        rounds.append([
            f"{n} 回目",
            f'=IF({has},"",INDEX({_log_rng("rtype")},MATCH({n},{_log_rng("round")},0))&"")',
            f'=IF(COUNTIFS({_log_rng("round")},{n},{_log_rng("date")},"<>")=0,"",_xlfn.MINIFS({_log_rng("date")},{_log_rng("round")},{n}))',
            f'=COUNTIFS({live},{rng("round")},{n})',
            f'=IFERROR(INDEX({_concl_rng("verdict")},MATCH({n},{_concl_rng("round")},0))&"","")',
        ])
    r = table(r, "回ごと", ["回", "種類", "実施日", "指摘の件数", "結論"], rounds, ["text", "text", "date", "int", "text"])
    r = hour_tables(table, bold, r)
    top = r
    r = metric_table(table, r, live)
    for x in range(top + 1, r - 1):   # 出し方の列は狭いので右の端まで結合する
        ws.merge_cells(start_row=x, end_row=x, start_column=3, end_column=len(widths))
    dates = []
    for k in ("raised", "reviewed", "completed"):
        lb, _, _, side = HF[k]
        side = VENDOR if internal else side
        dates.append([lb, f'=IF({sq}!{cells[k][0]}="","",{sq}!{cells[k][0]})', side])
    table(r, "日付（指摘のシートのヘッダ）", ["項目", "値", "書く側"], dates, ["text", "text", "text"])
    for x in range(2, 5):
        c = ws.cell(row=r + x, column=2)
        c.number_format = DATE_FMT
        c.alignment = Alignment(horizontal="center", vertical="top")
    for hh, n in heads:
        for j in range(1, n + 1):
            ws.cell(row=hh, column=j).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    DL.print_setup(ws, None, ST.excel_page({"orientation": "portrait", "paper": "A4"}), freeze="A5")


PEOPLE_HOUR_ROWS = 20


def _hsum(*conds: str) -> str:
    return f"SUMIFS({_log_rng('hours')},{','.join(conds)})"


def _by_work(*conds: str) -> list[str]:
    """レビュー・指摘の対応・確認の 3 列の数式と、その行の計。"""
    return [f"={_hsum(_log_rng('work') + f',\"{w}\"', *conds)}" for w in WORKS]


def hour_tables(table, bold, r: int) -> int:
    """工数の合計（時間）: 回ごと・所属ごと・人ごと。どの表の計も「レビューの記録」の行を足したもの。"""
    heads = ["レビュー", "指摘の対応", "確認", "計"]
    kinds = ["text", "hours", "hours", "hours", "hours"]

    def with_total(rows: list[list], first_row: int, cols: str) -> list[list]:
        for i, row in enumerate(rows):
            x = first_row + i
            row.append(f'=IF(COUNT({cols[0]}{x}:{cols[-1]}{x})=0,"",SUM({cols[0]}{x}:{cols[-1]}{x}))')
        return rows

    rows = []
    for n in range(1, 6):
        has = f"COUNTIFS({_log_rng('round')},{n},{_log_rng('hours')},\"<>\")=0"
        rows.append([f"{n} 回目", *[f'=IF({has},"",{f[1:]})' for f in _by_work(f"{_log_rng('round')},{n}")]])
    rows.append(["計", *_by_work()])
    start = r + 2
    r = table(r, "回ごとの工数（時間）", ["回", *heads], with_total(rows, start, "BCD"), kinds)
    bold(r - 2, 5)
    rows = [[side, *_by_work(f'{_log_rng("role")},"{side}"')] for side in (CUSTOMER, VENDOR)]
    rows.append(["計", *_by_work()])
    start = r + 2
    r = table(r, "所属ごとの工数（時間）", ["所属", *heads], with_total(rows, start, "BCD"), kinds)
    bold(r - 2, 5)
    rows = []
    start = r + 2
    for i in range(1, PEOPLE_HOUR_ROWS + 1):
        x = start + i - 1
        name = f'=IFERROR(INDEX({_log_rng("person")},MATCH({i},{_log_rng("people")},0))&"","")'
        side = f'=IF(A{x}="","",IFERROR(INDEX({_log_rng("role")},MATCH(A{x},{_log_rng("person")},0))&"",""))'
        rows.append([name, side, *[f'=IF(A{x}="","",{f[1:]})' for f in _by_work(f"{_log_rng('person')},A{x}")],
                     f'=IF(A{x}="","",SUM(C{x}:E{x}))'])
    last = start + PEOPLE_HOUR_ROWS
    rows.append(["計", "", *_by_work(), f"=SUM(C{last}:E{last})"])
    r = table(r, "人ごとの工数（時間）", ["氏名", "所属", *heads], rows, ["text", "text", "hours", "hours", "hours", "hours"])
    bold(r - 2, 6)
    return r


def metric_table(table, r: int, live: str) -> int:
    """指摘の指標（式は品質の指標の定義 tools/review_metrics.py の CRITERIA と同じ）。規模や工数が無ければ空き。"""
    size = f"MAX({_log_rng('size')})"
    hours = _hsum(_log_rng("work") + f',"{WORK_REVIEW}"')
    dev = "+".join(f'COUNTIFS({live},{rng("policy")},"修正する",{rng("cause")},"{c}")' for c in CAUSES if ORIGIN[c] == "開発側")
    rows = [["指摘の密度", f'=IF({size}=0,"",({dev})/{size})', "直した指摘のうち起因が開発側の件数 ÷ 規模"],
            ["レビューの密度", f'=IF(OR({size}=0,{hours}=0),"",{hours}/{size})', "レビューの工数（時間） ÷ 規模"],
            ["指摘効率", f'=IF({hours}=0,"",COUNTIFS({live})/{hours})', "指摘の件数 ÷ レビューの工数（件/時間）"]]
    return table(r, "指摘の指標", ["指標", "値", "出し方", "", "", ""], [[*x, "", "", ""] for x in rows],
                 ["text", "ratio", "text", "text", "text", "text"])


def hour_totals(rows: list[dict]) -> tuple[dict, dict]:
    """レビューの記録の行（did を持つ）の工数を足す: (回ごと {(成果物 ID, 回, 種類): {people, review_h, fix_h, check_h}},
    人ごと {人: {role, review_h, fix_h, check_h}})。作業が一覧に無い行は数えない。回は台帳ごとに 1 から振るので、種類ごとに分ける。"""
    rounds: dict = {}
    persons: dict = {}
    for x in rows:
        key = HOUR_KEYS.get(_s(x.get("work")))
        if key is None:
            continue
        who, n, h = _s(x.get("person")), _round(x.get("round")), _num(x.get("hours"))
        if n is not None:
            box = rounds.setdefault((_s(x.get("did")), n, _s(x.get("rtype"))),
                                    {"people": set(), "review_h": 0.0, "fix_h": 0.0, "check_h": 0.0})
            box[key] += h
            if key == "review_h" and who:
                box["people"].add(who)
        if who:
            p = persons.setdefault(who, {"role": _s(x.get("role")), "review_h": 0.0, "fix_h": 0.0, "check_h": 0.0})
            p["role"] = p["role"] or _s(x.get("role"))
            p[key] += h
    return rounds, persons


def hour_mismatches(rounds: dict, persons: dict) -> list[str]:
    """回ごとの合計と人ごとの合計が合わない作業。"""
    out = []
    for key, lb in (("review_h", "レビュー"), ("fix_h", "対応"), ("check_h", "確認")):
        a, b = sum(v.get(key, 0.0) for v in rounds.values()), sum(v.get(key, 0.0) for v in persons.values())
        if abs(a - b) > 1e-9:
            out.append(f"{lb}の工数の合計が合わない（回ごと {a:g} 時間・人ごと {b:g} 時間）")
    return out


def guide_sheet(wb, internal: bool = False) -> None:
    """記入のしかた: 指摘の流れ・完了の条件・欄ごとの書き方・区分・重要度・対応方針・原因の定義。"""
    from openpyxl.styles import Alignment
    ws = wb.create_sheet("記入のしかた")
    widths = [28, 10, 52, 26]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + j)].width = w
    ST.excel_title(ws.cell(row=1, column=1, value="記入のしかた"))
    ws.merge_cells("A1:D1")
    flow = [("指摘の流れ: 発注元がレビューして指摘を書く（状態は未着手）→ 開発側が調べて対応方針を決める（対応中）→ 直して対応内容を書き、"
             "発注元に答える（回答済）→ 発注元が確認する（確認待ち）→ 発注元が完了にして閉じる。回答に納得できなければ再指摘にする。"
             "直さないと発注元が合意した指摘は「対応しない」で閉じる。"),
            ("成果物の客先レビューの完了の条件: (1) 残り（完了・対応しない以外の指摘）が 0 件 (2) 重要度「高」の指摘は、次の回の再レビューで"
             "確認済み (3) 区分「要望」は変更管理台帳に、「確認の依頼」は問合せ一覧に起票済み (4) 横展開「有」は、横展開先の直しが済 "
             "(5) 客先の最後の回の結論が合格か条件つき合格。5 つを満たしたらヘッダの完了日を入れる。"),
            "「客先レビュー」は発注元が指摘を起こす期間、「客先指摘の修正」は指摘を直して対応内容を書く期間。",
            "欄の色: 濃い藍は発注元が、薄い藍は開発側が、灰青はレビュー・対応をした人が書く。"]
    if internal:
        flow = ["指摘の流れ: レビューした人が指摘を書く（状態は未着手）→ 直す人が調べて対応方針を決める（対応中）→ 直して対応内容を書く"
                "（回答済）→ レビューした人が確かめる（確認待ち）→ 完了にして閉じる。納得できなければ再指摘にする。",
                "この台帳は社内（受託側の中）のレビューの指摘を置く。客先に渡さない。客先と行うレビューの指摘は、客先と回す台帳に書く。"
                "重要度「高」の指摘は、次の回の再レビューで確認する。",
                "欄の色: 濃い藍はレビューした人が、薄い藍は直す人が、灰青はレビュー・対応をした人が書く。"]
    for i, t in enumerate(flow, 2):   # 段落ごとに 1 行（1 つのセルに長く折り返すと、行の高さの見積もりと描き手の折り返しがずれる）
        note(ws, i, t, 4, sum(widths))
    r = len(flow) + 3

    def table(r: int, title: str, cols: list[str], rows: list[list], side_col: int | None = None) -> int:
        ST.excel_title(ws.cell(row=r, column=1, value=title))
        ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=4)
        h = r + 1
        for j, t in enumerate(cols, 1):
            ws.cell(row=h, column=j, value=t)
        x = h
        for row in rows:
            x += 1
            for j, v in enumerate(row, 1):
                ws.cell(row=x, column=j, value=v)
        ST.excel_table(ws, h, 1, x, len(cols), id_col=None)
        for y in range(h + 1, x + 1):
            for j in range(1, len(cols) + 1):
                ws.cell(row=y, column=j).alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
            if side_col:
                _side_cell(ws.cell(row=y, column=side_col), ws.cell(row=y, column=side_col).value, bold=False)
                ws.cell(row=y, column=side_col).alignment = Alignment(horizontal="center", vertical="top")
        DL.fit_rows(ws, h + 1, x)
        return x + 2

    head_rows = [[lb + ("（5 行）" if n > 1 else ""), side, *GUIDE[k]] for k, lb, _, n, side in HEAD_FIELDS]
    r = table(r, "指摘のシートのヘッダ", ["欄", "書く側", "書くこと", "記入例"], head_rows, 2)
    r = table(r, "レビューの記録", ["欄", "書く側", "書くこと", "記入例"],
              [[lb, side, *LOG_GUIDE[k]] for k, lb, _, _, side in LOG_COLS], 2)
    r = table(r, "回の結論のシート", ["欄", "書く側", "書くこと", "記入例"],
              [[lb, CUSTOMER, *CONCL_GUIDE[k]] for k, lb, _, _ in CONCL_COLS], 2)
    r = table(r, "回の結論", ["結論", "", "定義", ""], [[v, "", t_, ""] for v, t_ in VERDICT_DEFS])
    r = table(r, "指摘の表", ["欄", "書く側", "書くこと", "記入例"],
              [[lb, SIDE[k], *COL_GUIDE[k]] for k, lb, _, _ in COLS], 2)
    r = table(r, "区分", ["区分", "起こすか", "定義", "扱い"], [[c, "", a, b] for c, a, b in CATEGORY_DEFS])
    r = table(r, "重要度", ["重要度", "", "定義", "扱い"], [[c, "", a, b] for c, a, b in SEVERITY_DEFS])
    r = table(r, "対応方針", ["対応方針", "", "すること", ""], [[c, "", a, ""] for c, a in POLICY_DEFS])
    table(r, "原因（直したもの）", ["原因", "起因", "定義", ""], [[c, o, a, ""] for c, a, o in CAUSE_DEFS])
    DL.print_setup(ws, None, ST.excel_page({"orientation": "portrait", "paper": "A4"}), freeze="A2")


def people_sheet(wb, people: list[tuple[str, str]], sides: dict, lists: dict) -> None:
    """関係者: レビュー者・指摘対応者の選択肢と側。人が足せる（名前つき範囲は値の数で伸び縮みする）。"""
    from openpyxl.styles import Alignment
    from openpyxl.workbook.defined_name import DefinedName
    ws = wb.create_sheet(PEOPLE_SHEET)
    w_a = max([16] + [DL.dwidth(n) + 1.5 for n, _ in people])
    w_b = min(40, max([24] + [DL.dwidth(f) + 1.5 for _, f in people]))
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width, ws.column_dimensions["C"].width = w_a, w_b, 10
    ST.excel_title(ws.cell(row=1, column=1, value=PEOPLE_SHEET))
    ws.merge_cells("A1:C1")
    note(ws, 2, "レビュー者・指摘対応者は、この一覧から選ぶ（一覧に無い人は入れられない）。人が増えたら、一覧のすぐ下の行に間を空けずに足し、"
                "側（発注元か開発側）も選ぶ。呼び名は WBS のチームと担当者と同じ短い呼び名。", 3, w_a + w_b + 10)
    h = 4
    for j, t in enumerate(["呼び名", "元の呼び名", "側"], 1):
        ws.cell(row=h, column=j, value=t)
    for i, (n, f) in enumerate(people, h + 1):
        ws.cell(row=i, column=1, value=n)
        ws.cell(row=i, column=2, value=f or None)
        ws.cell(row=i, column=3, value=sides.get(n) or None)
    last = h + len(people) + 20
    ST.excel_table(ws, h, 1, last, 3, id_col=None)
    for r in range(h + 1, last + 1):
        for c in (1, 2, 3):
            ws.cell(row=r, column=c).alignment = Alignment(horizontal="center" if c == 3 else "left", vertical="top", wrap_text=True)
    DL.fit_rows(ws, h + 1, last)
    DL.add_dropdown(wb, ws, 3, h + 1, last, "review_side", lists)
    sq = quote(PEOPLE_SHEET)
    wb.defined_names[NAME_PEOPLE] = DefinedName(
        NAME_PEOPLE, attr_text=f"OFFSET({sq}!$A${h + 1},0,0,MAX(1,COUNTA({sq}!$A${h + 1}:$A$1000)),1)")
    DL.print_setup(ws, (1, h), ST.excel_page({"orientation": "portrait", "paper": "A4"}), freeze=f"A{h + 1}")


# ---------------------------------------------------------------- 全成果物の集計（台帳の値から作る）
NEW_SHAPE, SHAPE_1221, SHAPE_19 = "今の形", "2026-12-21 の形", "19 列の形"


def _key(v) -> str:
    return re.sub(r"\s+", "", str(v or ""))


def parse(path: pathlib.Path) -> dict:
    """台帳を読む: {rows: [{_row: Excel の行, キー: 値}], head: 見出しの行, missing: 雛形にあって無い列, extra: 雛形に無い列,
    fields: ヘッダの欄の値 {キー: 値（人の欄は値の並び）}, field_rows: {キー: Excel の行}, log: レビューの記録の行, sides: {呼び名: 側},
    people: 関係者の一覧, shape: 台帳の形, legacy: 19 列の形か, target: 「対象の成果物」の欄の文字, error: 読めないわけ}。
    列は見出しの文字で探す（並べ替え・列の追加があっても読める）。前の形の台帳（2026-12-21 の形・19 列の形）も見出しの名前で読む（LEGACY）。
    ヘッダの欄の人と工数は、レビューの記録と指摘の行から同じ決まりで出し直す（数式の値は Excel で開くまで入らないため）。"""
    from openpyxl import load_workbook
    out = {"rows": [], "head": None, "missing": [], "extra": [], "keys": [], "labels": {}, "fields": {}, "field_rows": {}, "log": [],
           "verdicts": None,
           "sides": {}, "people": [], "shape": NEW_SHAPE, "legacy": False, "target": "", "error": "", "internal": is_internal(path)}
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
    if any(_key(x) in seen for x in OLD19):
        out["shape"], out["legacy"] = SHAPE_19, True
    elif LOG_SHEET not in wb.sheetnames and not {"round", "category"} & got:
        out["shape"] = SHAPE_1221
    out["missing"] = [lb for k, lb, _, _ in COLS if k not in got]
    out["extra"] = [str(rows[hi][j]).replace("\n", "") for j, v in enumerate(seen) if v and j not in cols]
    out["fields"], out["field_rows"] = _head_fields(rows[:hi], seen)
    for n, r in enumerate(rows[hi + 1:], hi + 2):
        rec = {k: r[j] for j, k in cols.items() if j < len(r)}
        if any(v not in (None, "") for v in rec.values()):
            rec["_row"] = n
            out["rows"].append(rec)
    out["people"], out["sides"] = _read_people(wb)
    out["log"] = _read_log(wb, out["sides"])
    out["verdicts"] = _read_verdicts(wb)
    for k, v in derived_head(out["rows"], out["log"], out["internal"]).items():
        out["fields"][k] = v
    return out


def _read_people(wb) -> tuple[list, dict]:
    if PEOPLE_SHEET not in wb.sheetnames:
        return [], {}
    people, sides, on = [], {}, False
    for r in wb[PEOPLE_SHEET].iter_rows(values_only=True):
        a, b, c = (list(r) + [None, None, None])[:3]
        if not on:
            on = _key(a) == "呼び名"
            continue
        if _s(a):
            people.append((_s(a), _s(b)))
            if _s(c) in SIDES:
                sides[_s(a)] = _s(c)
                if _s(b):
                    sides.setdefault(_s(b), _s(c))
    return people, sides


def _read_log(wb, sides: dict) -> list[dict]:
    if LOG_SHEET not in wb.sheetnames:
        return []
    labels = {_key(lb): k for k, lb, _, _, _ in LOG_COLS}
    rows = list(wb[LOG_SHEET].iter_rows(values_only=True))
    hi = next((i for i, r in enumerate(rows[:15]) if r and {"回", "氏名"} <= {_key(x) for x in r}), None)
    if hi is None:
        return []
    cols = {j: labels[_key(v)] for j, v in enumerate(rows[hi]) if _key(v) in labels}
    out = []
    for n, r in enumerate(rows[hi + 1:], hi + 2):
        rec = {k: r[j] for j, k in cols.items() if j < len(r)}
        if any(_s(v) for k, v in rec.items() if k != "role"):
            rec["role"] = sides.get(_s(rec.get("person"))) or _s(rec.get("role"))
            rec["_row"] = n
            out.append(rec)
    return out


def _read_verdicts(wb) -> dict | None:
    """回の結論のシート → {回: {verdict, condition, judge, judged, _row}}。シートが無い台帳は None（結論が分からない）。"""
    if CONCL_SHEET not in wb.sheetnames:
        return None
    labels = {_key(lb): k for k, lb, _, _ in CONCL_COLS}
    rows = list(wb[CONCL_SHEET].iter_rows(values_only=True))
    hi = next((i for i, r in enumerate(rows[:10]) if r and {"回", "結論"} <= {_key(x) for x in r}), None)
    if hi is None:
        return {}
    cols = {j: labels[_key(v)] for j, v in enumerate(rows[hi]) if _key(v) in labels}
    out = {}
    for n, r in enumerate(rows[hi + 1:], hi + 2):
        rec = {k: r[j] for j, k in cols.items() if j < len(r)}
        no = _round(rec.get("round"))
        if no is not None and any(_s(v) for k, v in rec.items() if k != "round"):
            out[no] = {**rec, "_row": n}
    return out


def rtype_of(log: list[dict]) -> dict:
    """回 → レビューの種類（その回の最初の行）。"""
    out: dict = {}
    for x in log:
        r = _round(x.get("round"))
        if r is not None and _s(x.get("rtype")):
            out.setdefault(r, _s(x.get("rtype")))
    return out


def _round(v) -> int | None:
    try:
        f = float(_s(v))
    except ValueError:
        return None
    return int(f) if f.is_integer() and f > 0 else None


def derived_head(rows: list[dict], log: list[dict], internal: bool = False) -> dict:
    """レビューの記録と指摘の行から出るヘッダの欄の値（数式 head_formula と同じ決まり）。出せない欄は入れない（人が書いた値を残す）。"""
    out: dict = {}
    kind = INTERNAL_TYPE if internal else CUSTOMER_TYPE
    for key, side, work in (("reviewers", VENDOR if internal else CUSTOMER, WORK_REVIEW), ("handlers", VENDOR, WORK_FIX)):
        v = list(dict.fromkeys(_s(x.get("person")) for x in log
                               if _s(x.get("person")) and _s(x.get("work")) == work and x.get("role") == side))
        if v:
            out[key] = v[:PEOPLE_N]
    first = min((d for d in (_date(x.get("date")) for x in log if _s(x.get("rtype")) == kind) if d), default=None)
    if first:
        out["reviewed"] = first
    days = [d for d in (_date(r.get("raised")) for r in rows) if d]
    after = [d for d in days if first and d >= first]   # レビュー日より前の日付の指摘は起票日に入れない
    if days:
        out["raised"] = min(after or days)
    return out


def _head_fields(rows: list, seen: list[str]) -> tuple[dict, dict]:
    """ヘッダの欄（表の見出しより上）を読む。見出しの文字で欄を探し、同じ側（発注元の列・開発側の列）の右のセルを値とする。
    人の欄（5 行）は、見出しの無い次の行も同じ欄の値として続けて読む。側の境目は開発側の欄の始まりの列（無ければ分けない）。"""
    names = {_key(lb): k for k, lb, _, _, _ in [*HEAD_FIELDS, *LEGACY_HEAD]}
    names.update({_key(lb): k for k, lb in INNER_LABELS.items()})
    starts = (_key(label("policy")), _key(label("answer")), _key("指摘内容に関する回答"))
    split = next((j for s_ in starts for j, v in enumerate(seen) if v == s_), None)
    fields: dict[str, object] = {}
    at: dict[str, int] = {}
    cur: dict[int, str | None] = {0: None, 1: None}
    bands = {_key(t) for t in [*SIDE_BAND.values(), *INNER_BAND.values()]}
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
                if any(_key(x) in names or _key(x) in bands for x in cells):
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
    """件数と工数（前の形の台帳のヘッダ・行の工数）。工数はヘッダの欄の値（19 列の形の台帳でヘッダが無ければ、行の工数の合計）。"""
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


def summarize(folder: pathlib.Path, docs: list[dict], today: str = "", dest: pathlib.Path | None = None,
              root: pathlib.Path | None = None) -> pathlib.Path:
    """全成果物の台帳（folder の下の成果物ごとの台帳）を並べた集計を dest（既定は folder）に作る。取り込むたびに作り直す。
    中身は tools/review_summary.py（2026-12-21 オーナー「全シート集計用の py とエクセル」）。root は案件の原本（基準値と社内の記録）。"""
    import review_summary
    data = review_summary.collect(folder, docs, root, today or None)
    review_summary.build_internal(data, (dest or folder) / review_summary.INTERNAL_FILE, today)
    return review_summary.build(data, (dest or folder) / SUMMARY_FILE, today)


# ---------------------------------------------------------------- 確認と取込（共有の場から落とした台帳。オーナー 2026-12-20 夜）
LEDGER_RE = re.compile(r"(DOC-[A-Z]\d{2}(?:-[A-Z0-9]+)?)")
CR_RE = re.compile(rf"(?<![A-Za-z0-9]){id_shapes.of('CR')}")
INQ_RE = re.compile(rf"(?<![A-Za-z0-9]){id_shapes.of('INQ')}")
REQUIRED = {NEW_SHAPE: ("no", "round", "where", "category", "severity", "what", "by", "status"),
            SHAPE_1221: ("no", "where", "what", "by", "status"), SHAPE_19: ("no", "where", "what", "by", "status")}
PEOPLE_KEYS = ("by", "handler", "answerer")          # answerer は 19 列の形の台帳だけ
LIST_KEYS = {"kind": "review_kind", "status": "review_status", "severity": "review_severity", "spread": "review_spread",
             "category": "review_category", "policy": "review_policy", "cause": "review_cause"}
LOG_LIST_KEYS = {"rtype": "review_type", "form": "review_form", "work": "review_work", "unit": "review_unit"}
ANSWERED = ("回答済", "確認待ち", "完了")
LEVEL = {"error": "エラー", "warn": "警告"}
CHAPTER_RE = [re.compile(r"^\s*(\d{1,2}(?:-\d{1,2}){0,3})(?![\d.])"), re.compile(r"(\d{1,2}(?:-\d{1,2}){0,3})\s*(?:章|節)")]


def is_internal(path) -> bool:
    """社内のレビューの台帳か（ファイル名で見る）。"""
    return INNER_MARK in pathlib.Path(str(path)).name


def label(key: str) -> str:
    """列かヘッダの欄の見出し（19 列の形の台帳だけの列は前の見出し）。"""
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
    """確認と取込に使う、案件の原本（目録・関係者・計画・選択肢・文書の章と ID・社内の記録）。"""

    def __init__(self, root: pathlib.Path, today=None):
        import datetime as dt

        import render
        import render_forms
        import review_metrics as RM
        self.root = root
        self.today = today or dt.date.today()
        self.catalog, _ = render_forms.load_catalog(root)
        self.srcs = render.sources(root)
        self.parts, _ = render.assign(self.catalog, self.srcs)
        self.docs = {str(d["id"]): d for d in self.catalog.get("documents") or [] if isinstance(d, dict) and d.get("id")}
        lists, _ = DL.load_lists(root)
        self.lists = {**(lists or {}), **FIXED_LISTS}
        doc_of = lambda name: next((x for r, x in self.srcs.items() if r.endswith(name) and isinstance(x, dict)), None)
        self.plan_rel = next((r for r, x in self.srcs.items() if r.endswith("/plan.yaml") and isinstance(x, dict)), None)
        self.plan = self.srcs.get(self.plan_rel) if self.plan_rel else None
        self.people = people_list(doc_of("stakeholders.yaml"), self.plan)
        self.sides = people_sides(doc_of("stakeholders.yaml"), self.plan)
        self.names = {n for n, _ in self.people} | {f for _, f in self.people if f}
        self.registry = {"CR": _ids(doc_of("changes.yaml"), "CR"), "INQ": _ids(doc_of("inquiries.yaml"), "INQ")}
        self.analysis = RM.load_analysis(root)
        self.criteria, self.provisional = RM.criteria(self.plan)
        self._html: dict[str, tuple[set, str] | None] = {}

    def html(self, did: str):
        """成果物の HTML の章の番号（「3」「3-1」）と本文の文字。HTML が無ければ None（章と ID の確認をしない）。"""
        if did not in self._html:
            hs = DP.find_files(self.root / DP.OUT, did, "html")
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


def _ids(data, prefix: str) -> set[str] | None:
    """原本の中の id（CR-・INQ-）。原本が無ければ None（番号があるかは確かめない）。"""
    if not isinstance(data, dict):
        return None
    return {str(x["id"]) for v in data.values() if isinstance(v, list) for x in v
            if isinstance(x, dict) and str(x.get("id", "")).startswith(prefix + "-")}


def chapters(where: str) -> list[str]:
    out = []
    for rx in CHAPTER_RE:
        out += [m.group(1) for m in rx.finditer(where)]
    return list(dict.fromkeys(out))


def ids_in(where: str) -> list[str]:
    import doc_import
    return list(dict.fromkeys(m.group(1) for m in doc_import.ID_RE.finditer(where) if not m.group(1).startswith("DOC-")))


def _person_msg(v: str) -> str:
    return f"関係者に無い人: {v}（stakeholders.yaml の呼び名か、PJ の体制の個人に足すか、台帳の値を直す）"


def check_ledger(path: pathlib.Path, ctx: Context, days: int | None = None) -> tuple[dict, list[dict]]:
    """1 つの台帳を確かめる。返す: (台帳の情報 {path, did, doc, rows, log, missing, extra}, 指摘 [{level, code, file, row, col, msg}])。"""
    import review_metrics as RM
    days = ctx.criteria["answer_days"] if days is None else days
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
    shape = parsed["shape"]
    crit = [lb for lb in parsed["missing"] if lb in (label("what"), label("status"))]
    if shape == NEW_SHAPE:
        if parsed["missing"]:
            add("error" if crit else "warn", "RV2", "雛形にある列が無い（見出しを変えたか消した）: " + "・".join(parsed["missing"])
                + ("。この列が無いと集計と取込ができない" if crit else "。この列の確認と集計はしない"))
        if not parsed["log"] and parsed["rows"]:
            add("warn", "RV2", f"「{LOG_SHEET}」が空き（回・種類・人が無いと、内部で取れた割合と回の結論が出ない）")
    else:
        add("warn", "RV2", f"前の形の台帳（{shape}）。読んで取り込めるが、無い欄（回・区分・原因・レビューの記録 など）は「分からない」と数える。"
            "次の版のレビューからは新しい雛形で回す")
        if crit:
            add("error", "RV2", "集計に要る列が無い: " + "・".join(crit))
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
    log = parsed["log"]
    names = ctx.names | {n for n, _ in parsed["people"]} & ctx.names
    nos: dict[str, list[int]] = {}
    html = ctx.html(did)
    # ヘッダの欄: 日付・工数の形、人、完了日と残りの食い違い
    for k in ("raised", "reviewed", "completed"):
        if _s(fields.get(k)) and _date(fields.get(k)) is None:
            add("warn", "RV10", f"日付でない: {_s(fields.get(k))}", frow.get(k), lab(k))
    for k in ("review_h", "fix_h"):
        v = _s(fields.get(k))
        if v and not re.fullmatch(r"\d+(\.\d+)?", v):
            add("warn", "RV10", f"時間でない: {v}", frow.get(k), lab(k))
    if not log:   # レビューの記録があれば、ヘッダの人はそこから出る（下の記録の行で確かめる）
        for k in ("reviewers", "handlers"):
            for v in fields.get(k) or []:
                if v not in names:
                    add("warn", "RV7", _person_msg(v), frow.get(k), lab(k))
    for x in log:   # レビューの記録の行
        n = x["_row"]
        where = f"{LOG_SHEET}の"
        lb = {k: v for k, v, _, _, _ in LOG_COLS}
        timed = bool(_s(x.get("hours")))   # 工数のある行の欠けは、回ごと・人ごとの合計が合わなくなるので取込を止める
        for k in ("round", "rtype", "person", "work"):
            if not _s(x.get(k)):
                add("error" if timed else "warn", "RV3", f"{where}必須の欄が空き: {lb[k]}", n, lb[k])
        if not timed:
            add("warn", "RV3", f"{where}工数が空き（かけた時間を書く）", n, lb["hours"])
        elif not re.fullmatch(r"\d+(\.\d+)?", _s(x.get("hours"))):
            add("error", "RV10", f"{where}時間でない: {_s(x.get('hours'))}", n, lb["hours"])
        if _s(x.get("round")) and _round(x.get("round")) is None:
            add("warn", "RV10", f"{where}回が整数でない: {_s(x.get('round'))}", n, lb["round"])
        if _s(x.get("date")) and _date(x.get("date")) is None:
            add("warn", "RV10", f"{where}日付でない: {_s(x.get('date'))}", n, lb["date"])
        if _s(x.get("size")) and not re.fullmatch(r"\d+(\.\d+)?", _s(x.get("size"))):
            add("warn", "RV10", f"{where}数でない: {_s(x.get('size'))}", n, lb["size"])
        for k, lst in LOG_LIST_KEYS.items():
            v = _s(x.get(k))
            vals = (ctx.lists.get(lst) or {}).get("values") or []
            if v and v not in vals:
                add("warn", "RV10", f"{where}一覧に無い値: {v}（選べる値: {'・'.join(vals)}）", n, lb[k])
        p = _s(x.get("person"))
        if p and timed and x.get("role") not in (CUSTOMER, VENDOR):   # 所属ごとの工数の表は 2 つの所属の行だけ
            add("error", "RV3", f"{where}{p} の所属（{CUSTOMER}・{VENDOR}）が分からないので、所属ごとの工数の合計が合わない"
                                f"（「{PEOPLE_SHEET}」のシートに所属を入れるか、氏名を直す）", n, "所属")
        elif p and p not in names:
            add("warn", "RV7", where + _person_msg(p), n, lb["person"])
        elif p and not x.get("role"):
            add("warn", "RV7", f"{where}{p} の側（発注元・開発側）が「{PEOPLE_SHEET}」のシートに無い", n, lb["person"])
    for msg in hour_mismatches(*hour_totals([{**x, "did": did} for x in log])):
        add("error", "RV3", f"{LOG_SHEET}の{msg}")
    live = [r for r in rows if _s(r.get("what"))]
    open_rows = [r for r in live if _s(r.get("status")) not in CLOSED]
    if frow and "completed" in frow:
        if live and not open_rows and _date(fields.get("completed")) is None:
            add("warn", "RV4", "全部の指摘を閉じたのに完了日が無い（発注元が確かめた日を入れる）", frow.get("completed"), lab("completed"))
        if open_rows and _date(fields.get("completed")) is not None:
            add("warn", "RV4", f"完了日が入っているのに、閉じていない指摘が {len(open_rows)} 件ある", frow.get("completed"), lab("completed"))
        elif _date(fields.get("completed")) is not None and shape == NEW_SHAPE:
            bad = [name for name, ok, _ in RM.completion(info, ctx.analysis, did, ctx.today)[1] if ok is False]
            if bad:
                add("warn", "RV4", "完了日が入っているのに、完了の条件を満たしていない: " + "・".join(bad), frow.get("completed"), lab("completed"))
    logged = {_round(x.get("round")) for x in log}
    since_head = _date(fields.get("raised")) or _date(fields.get("reviewed"))
    for r in rows:
        n = r["_row"]
        empty = [lab(k) for k in REQUIRED[shape] if k in have and _s(r.get(k)) == ""]
        if empty:
            add("warn", "RV3", "必須の欄が空き: " + "・".join(empty), n)
        st, kind = _s(r.get("status")), _s(r.get("kind"))
        if "due" in have and st not in CLOSED and _s(r.get("what")):
            due = _date(r.get("due"))
            if due and due < ctx.today:
                add("warn", "RV5", f"対応期限（{due:%Y-%m-%d}）を過ぎた指摘", n, lab("due"))
        for k in ("found", "raised", "due", "answered", "closed"):
            if k in have and _s(r.get(k)) and _date(r.get(k)) is None:
                add("warn", "RV10", f"日付でない: {_s(r.get(k))}", n, lab(k))
        for k, lst in LIST_KEYS.items():
            v = _s(r.get(k))
            vals = (ctx.lists.get(lst) or {}).get("values") or []
            if k in have and v and vals and v not in [str(x) for x in vals]:
                add("warn", "RV10", f"一覧に無い値: {v}（選べる値: {'・'.join(map(str, vals))}）", n, lab(k))
        if "round" in have and _s(r.get("round")):
            if _round(r.get("round")) is None:
                add("warn", "RV10", f"回が整数でない: {_s(r.get('round'))}", n, lab("round"))
            elif log and _round(r.get("round")) not in logged:
                add("warn", "RV3", f"回 {_s(r.get('round'))} が「{LOG_SHEET}」に無い", n, lab("round"))
        if "closed" in have and st in CLOSED and _date(r.get("closed")) is None:
            add("warn", "RV4", f"{st}にしたのに{lab('closed')}が無い（客先が確かめた日を入れて閉じる）", n, lab("closed"))
        if "answer" in have and _s(r.get("answer")) == "":
            if st in (*ANSWERED, "対応しない"):
                add("warn", "RV5", f"{lab('status')}が{st}なのに対応内容が無い", n, lab("answer"))
            elif st not in CLOSED and (kind in ("修正依頼", "質問") or "kind" not in have) and _s(r.get("what")):
                since = _date(r.get("raised")) or _date(r.get("found")) or since_head
                if since and (ctx.today - since).days > days:
                    add("warn", "RV5", f"対応内容が無いまま {(ctx.today - since).days} 日（{since:%Y-%m-%d} から。目安 {days} 日）", n,
                        lab("answer"))
        if "spread" in have and _s(r.get("spread")) == "有" and "spread_to" in have and _s(r.get("spread_to")) == "":
            add("warn", "RV6", "横展開が「有」なのに横展開先が無い", n, lab("spread_to"))
        if "policy" in have and _s(r.get("what")):
            pol, ans = _s(r.get("policy")), _s(r.get("answer"))
            if not pol and st and st != "未着手":
                add("warn", "RV13", f"{lab('status')}が{st}なのに対応方針が無い", n, lab("policy"))
            if pol == "修正する" and "cause" in have and not _s(r.get("cause")):
                add("warn", "RV13", "対応方針が「修正する」なのに原因が無い", n, lab("cause"))
            if pol == "修正する" and "fixed_ver" in have and st in ANSWERED and not _s(r.get("fixed_ver")):
                add("warn", "RV13", "直して答えたのに反映した版が無い", n, lab("fixed_ver"))
            cat = _s(r.get("category"))
            triaged = bool(pol) or (st and st != "未着手")
            for key, word, need, code, src in (("CR", "要望", cat == "要望" or pol == "変更管理へ", "RV11", "変更管理台帳"),
                                               ("INQ", "確認の依頼", cat == "確認の依頼" or pol == "問合せへ", "RV12", "問合せ一覧")):
                if not need or not triaged:
                    continue
                ids = (CR_RE if key == "CR" else INQ_RE).findall(ans)
                if not ids:
                    add("warn", code, f"{word}の指摘なのに、対応内容に{src}の番号（{key}-001 の形）が無い", n, lab("answer"))
                elif ctx.registry[key] is not None:
                    lost = [x for x in ids if x not in ctx.registry[key]]
                    if lost:
                        add("warn", code, f"{src}に無い番号: {'・'.join(lost)}", n, lab("answer"))
        for k in PEOPLE_KEYS:
            v = _s(r.get(k))
            if k in have and v and v not in names:
                add("warn", "RV7", _person_msg(v), n, lab(k))
        where = _s(r.get("where"))
        if where and html is not None:
            nums, text = html
            bad = [c for c in chapters(where) if nums and c not in nums]
            if bad:
                known = "・".join(sorted(nums, key=_chap_key)[:12]) + ("…" if len(nums) > 12 else "")
                add("warn", "RV8", f"文書に無い章を指している: {'・'.join(bad)}（{ctx.docs[did].get('name')}の章は {known}）", n, lab("where"))
            miss = [x for x in ids_in(where) if not re.search(r"(?<![A-Za-z0-9-])" + re.escape(x) + r"(?![A-Za-z0-9])", text)]
            if miss:
                add("warn", "RV8", f"文書に無い ID を指している: {'・'.join(miss)}", n, lab("where"))
        if _s(r.get("no")):
            nos.setdefault(_s(r.get("no")), []).append(n)
    verdicts = parsed.get("verdicts")
    if shape == NEW_SHAPE and verdicts is None:
        add("warn", "RV2", f"「{CONCL_SHEET}」のシートが無い（回の結論が分からない）")
    for no, v in sorted((verdicts or {}).items()):
        n, where = v["_row"], f"{CONCL_SHEET}の"
        lb = {k: t for k, t, _, _ in CONCL_COLS}
        word = _s(v.get("verdict"))
        if not word:
            add("warn", "RV3", f"{where}{no} 回目の結論が空き", n, lb["verdict"])
        elif word not in VERDICTS:
            add("warn", "RV10", f"{where}一覧に無い値: {word}（選べる値: {'・'.join(VERDICTS)}）", n, lb["verdict"])
        elif word != VERDICTS[0] and not _s(v.get("condition")):
            add("warn", "RV3", f"{where}{word}なのに条件・理由が無い", n, lb["condition"])
        if _s(v.get("judged")) and _date(v.get("judged")) is None:
            add("warn", "RV10", f"{where}日付でない: {_s(v.get('judged'))}", n, lb["judged"])
        if _s(v.get("judge")) and _s(v.get("judge")) not in names:
            add("warn", "RV7", where + _person_msg(_s(v.get("judge"))), n, lb["judge"])
    if shape == NEW_SHAPE:   # 社内と客先の指摘の振り分け
        want = INTERNAL_TYPE if parsed["internal"] else CUSTOMER_TYPE
        book = "社内の台帳" if parsed["internal"] else "客先と回す台帳"
        move = (f"客先と行うレビューは客先と回す台帳（{DP.REVIEW_PREFIX}…）に書く" if parsed["internal"]
                else f"内部レビューは社内の台帳（{DP.REVIEW_INNER_PREFIX}…）に移す")
        types = rtype_of(log)
        for x in log:
            word = _s(x.get("rtype"))
            if word != want:
                add("error", "RV16", f"{book}の「{LOG_SHEET}」に、レビューの種類が{'「' + word + '」' if word else '空き'}の行がある（{move}）",
                    x["_row"], "レビューの種類")
        for r in live:
            if types.get(_round(r.get("round"))) is None:
                add("error", "RV16", f"回が空きか「{LOG_SHEET}」に無いので、内部と客先のどちらの指摘か分からない（「{LOG_SHEET}」に回とレビューの種類を書き、指摘の回を選ぶ）", r["_row"], lab("round"))
    for r in RM.unconfirmed_high(info):
        add("warn", "RV14", "重要度「高」の指摘が、次の回の再レビューの記録が無いまま完了になっている", r["_row"], lab("status"))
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


def check_files(root: pathlib.Path, files: list[pathlib.Path], today=None, days: int | None = None) -> tuple[list[dict], list[dict], Context]:
    ctx = Context(root, today)
    infos, finds = [], []
    for f in files:
        i, fs = check_ledger(f, ctx, days)
        infos.append(i)
        finds += fs
    dup = {}
    for i in infos:
        if i["did"]:
            dup.setdefault((i["did"], i["internal"]), []).append(i["path"].name)
    for (did, _), names in dup.items():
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


# ---------------------------------------------------------------- WBS の案（その台帳の成果物に当たる行のレビューの 4 作業だけ）
WBS_REVIEW, WBS_FIX = "客先レビュー", "客先指摘の修正"
WBS_INNER, WBS_INNER_FIX = "内部レビュー", "内部指摘の修正"
HOUR_STEPS = {(INTERNAL_TYPE, WORK_REVIEW): WBS_INNER, (INTERNAL_TYPE, WORK_CHECK): WBS_INNER, (INTERNAL_TYPE, WORK_FIX): WBS_INNER_FIX,
              (CUSTOMER_TYPE, WORK_REVIEW): WBS_REVIEW, (CUSTOMER_TYPE, WORK_CHECK): WBS_REVIEW, (CUSTOMER_TYPE, WORK_FIX): WBS_FIX}


def wbs_rows(plan: dict | None, d: dict) -> list[int]:
    """台帳の成果物に当たる WBS の行（wbs.items の番号）: deliverable が成果物 ID・目録の名前・「名前（…）」（章ごとの行）のもの。"""
    items = ((plan or {}).get("wbs") or {}).get("items") if isinstance((plan or {}).get("wbs"), dict) else None
    out = []
    name = _s(d.get("name"))
    for i, it in enumerate(items or []):
        v = _s(it.get("deliverable")) if isinstance(it, dict) else ""
        if (isinstance(it, dict) and _s(it.get("doc")) == d["id"]) or (v and (v == d["id"] or v == name or (name and v.startswith(name + "（")))):
            out.append(i)
    return out


def wbs_hours(log: list[dict]) -> dict[str, list[dict]]:
    """レビューの記録の行から、WBS の 4 作業の実績の工数（確認はレビューの作業に足す） {作業の名前: [{round, who, hours}]}（同じ回・人は足す）。"""
    out: dict[str, dict] = {}
    for x in log or []:
        step = HOUR_STEPS.get((_s(x.get("rtype")), _s(x.get("work"))))
        n, who, h = _round(x.get("round")), _s(x.get("person")), _num(x.get("hours"))
        if step and n and who and h > 0:
            box = out.setdefault(step, {})
            box[(n, who)] = box.get((n, who), 0) + h
    return {s_: [{"round": n, "who": who, "hours": _plain(h)} for (n, who), h in sorted(v.items())] for s_, v in out.items()}


def _plain(h: float):
    return int(h) if float(h).is_integer() else round(float(h), 2)


def wbs_proposal(rows: list[dict], fields: dict | None = None, log: list[dict] | None = None) -> dict[str, dict]:
    """台帳から、レビューの作業の案 {作業の名前: {actual_start, actual_end, status, actual_hours}}。
    工数（actual_hours）: レビューの記録の人ごと・回ごとの時間（内部と客先の 4 作業。log はその成果物の台帳の行）。
    日付と状況（客先の 2 作業。ヘッダの欄のある台帳）:
      客先レビュー = 発注元が指摘を起こす期間: 開始 = レビュー日と起票日の早い方。残りが 0 件なら終了 = 遅い方（完了）、残りがあればレビュー中。
      客先指摘の修正 = 指摘を直して対応内容を書く期間: 開始 = 起票日（無ければレビュー日）。残りが 0 件で完了日があれば終了 = 完了日。
    ヘッダが無い台帳（19 列の形）: 行のレビュー確認日・回答日・完了確認日から。
    指摘が無い台帳は日付の案を出さない（レビューがまだか、指摘が無かったかを台帳から区別できない）。"""
    live = [r for r in rows if _s(r.get("what"))]
    out: dict[str, dict] = {}
    if live:
        open_ = [r for r in live if _s(r.get("status")) not in CLOSED]
        f = fields or {}
        rv = sorted(x for x in (_date(f.get("reviewed")), _date(f.get("raised"))) if x)
        if rv:
            out[WBS_REVIEW] = {"actual_start": rv[0], **({"actual_end": rv[-1]} if not open_ else {"status": "レビュー中"})}
            start = _date(f.get("raised")) or _date(f.get("reviewed"))
            end = _date(f.get("completed"))
            out[WBS_FIX] = {"actual_start": start, **({"actual_end": max(end, start)} if not open_ and end else {})}
        else:
            found = sorted(x for x in (_date(r.get("found")) for r in live) if x)
            answered = sorted(x for x in (_date(r.get("answered")) for r in live) if x)
            closed = sorted(x for x in (_date(r.get("closed")) for r in live) if x)
            if found:
                out[WBS_REVIEW] = {"actual_start": found[0], **({"actual_end": found[-1]} if not open_ else {"status": "レビュー中"})}
            if answered:
                end = (closed or answered)[-1]
                out[WBS_FIX] = {"actual_start": answered[0], **({"actual_end": max(end, answered[0])} if not open_ else {})}
    for step, hours in wbs_hours(log or []).items():
        out.setdefault(step, {})["actual_hours"] = hours
    return out


def _step_name(x) -> str:
    return _s(x.get("step") or x.get("name")) if isinstance(x, dict) else _s(x)


def _hours_text(v: list) -> str:
    return "・".join(f"{x.get('round')} 回目 {x.get('who')} {x.get('hours')} 時間" for x in v)


def wbs_changes(plan: dict, idx: list[int], prop: dict[str, dict]) -> tuple[dict[int, dict], list[dict]]:
    """WBS の行に当てる直し。返す: ({行の番号: 直した行}, 一覧 [{row, task, step, field, now, new, act}])。
    人が書いた値（実績・状況）がある欄は書かない（act = 残す）。工数は、無い（回・人）だけを足し、ある時間は変えない。
    状況が案と違う作業は、その作業の日付と状況を書かない（食い違いを足さない）。"""
    import copy
    wbs = plan.get("wbs") or {}
    default = [x for x in (wbs.get("steps") or ["作成", WBS_INNER, WBS_INNER_FIX, WBS_REVIEW, WBS_FIX])]
    new_items: dict[int, dict] = {}
    log: list[dict] = []
    for i in idx:
        it = wbs["items"][i]
        if "steps" in it and it["steps"] == []:
            log.append({"row": i, "task": _s(it.get("task")), "step": "—", "field": "—", "now": "L6 に分けない行（steps: []）", "new": "—", "act": "書かない"})
            continue
        steps = copy.deepcopy(it.get("steps") if isinstance(it.get("steps"), list) else default)
        changed = False
        for name, want in prop.items():
            j = next((k for k, x in enumerate(steps) if _step_name(x) == name), None)
            if j is None:
                log.append({"row": i, "task": _s(it.get("task")), "step": name, "field": "—", "now": "作業が無い", "new": "—", "act": "書かない"})
                continue
            cur = steps[j] if isinstance(steps[j], dict) else {"step": _s(steps[j])}
            base = {"row": i, "task": _s(it.get("task")), "step": name}
            st_now, st_new = _s(cur.get("status")), _s(want.get("status"))
            dates = {f: v for f, v in want.items() if f != "actual_hours"}
            conflict = bool(st_now) and st_now != (st_new or ("完了" if want.get("actual_end") else st_now))
            fills = {}
            for f, v in dates.items():
                now = cur.get(f)
                if conflict:
                    log.append({**base, "field": f, "now": _s(now) or "（空）", "new": str(v), "act": f"書かない（状況が人の値 {st_now}）"})
                elif _s(now) == "":
                    fills[f] = v
                    log.append({**base, "field": f, "now": "（空）", "new": str(v), "act": "書く"})
                elif (str(_date(now) or _s(now))) != str(v):
                    log.append({**base, "field": f, "now": _s(now), "new": str(v), "act": "残す（人の値）"})
            if want.get("actual_hours"):
                have = [x for x in cur.get("actual_hours") or [] if isinstance(x, dict)]
                seen = {(_s(x.get("round")), _s(x.get("who"))): x for x in have}
                add = []
                for x in want["actual_hours"]:
                    old = seen.get((_s(x["round"]), _s(x["who"])))
                    if old is None:
                        add.append(x)
                    elif _num(old.get("hours")) != _num(x["hours"]):
                        log.append({**base, "field": "actual_hours", "now": _hours_text([old]), "new": _hours_text([x]), "act": "残す（人の値）"})
                if add:
                    fills["actual_hours"] = have + add
                    log.append({**base, "field": "actual_hours", "now": _hours_text(have) or "（空）", "new": _hours_text(add), "act": "書く"})
            if fills:
                steps[j] = {**cur, **fills}
                changed = True
        if changed:
            new_items[i] = {**it, "steps": steps}
    return new_items, log


def _flow(v) -> str:
    import source_yaml as yaml
    return yaml.safe_dump(v, allow_unicode=True, default_flow_style=True, width=1 << 30, sort_keys=False).strip()


def write_wbs(text: str, new_items: dict[int, dict]) -> str:
    """plan.yaml の文字のうち、wbs.items の狙った行だけを書き換える（他の行・コメント・書き方は変えない）。
    行に steps があれば steps の値だけを、無ければ行が流れの形 {…} なら行ごと、塊の形なら steps の 1 行を足す。
    書いた後に読み直し、狙った行の他が変わっていないことを確かめる（確かめられなければ ValueError）。"""
    import source_yaml as yaml
    before = text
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
    yaml.check_keys(before, text, "plan.yaml")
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
    """閉じていない指摘（19 列の形の台帳では修正依頼だけ）: [{doc, did, no, row, where, what, by, handler, status, candidates: [{file, at, why}]}]。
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
def plan_import(root: pathlib.Path, files: list[pathlib.Path], today=None, days: int | None = None) -> dict:
    """取込の案: 確認の指摘・取り込める台帳・集計・完了の判定と品質の指標・WBS の案・対応が要る指摘・社内の記録の空き。
    原本は変えない。"""
    import review_metrics as RM
    infos, finds, ctx = check_files(root, files, today, days)
    blocked = {f["file"] for f in finds if f["level"] == "error"}
    ok = [i for i in infos if i["path"].name not in blocked]
    client = [i for i in ok if not i["internal"]]
    inner = {i["did"]: i for i in ok if i["internal"]}
    summary = [{"doc": i["doc"].get("name"), "did": i["did"], "kind": INTERNAL_TYPE if i["internal"] else CUSTOMER_TYPE,
                "file": i["path"].name, **counts(i["rows"], i.get("fields"))} for i in ok]
    wbs_items: dict[int, dict] = {}
    wbs_log: list[dict] = []
    if ctx.plan and isinstance(ctx.plan.get("wbs"), dict) and ctx.plan["wbs"].get("items"):
        plan_now = ctx.plan
        targets_ = list(client)
        have = {i["did"] for i in client}
        targets_ += [{**i, "rows": [], "fields": {}} for d, i in inner.items() if d not in have]   # 社内の台帳だけでも内部の工数は足す
        for i in targets_:
            hours_log = [*(i.get("log") or []), *((inner.get(i["did"]) or {}).get("log") or [] if not i.get("internal") else [])]
            prop = wbs_proposal(i["rows"], i.get("fields"), hours_log)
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
                    new = "・".join(_hours_text(v) if f == "actual_hours" else str(v) for f, v in want.items())
                    wbs_log.append({"doc": i["doc"].get("name"), "row": None, "task": "・".join(tasks), "step": name, "field": "・".join(want),
                                    "now": f"この成果物の WBS の行が {len(idx)} 本（章・機能ごと）", "new": new,
                                    "act": "書かない（どの行に当たるかを台帳から決められない。人が当てる行を選んで書く）"})
                continue
            items, log = wbs_changes(plan_now, idx, prop)
            for x in log:
                x["doc"] = i["doc"].get("name")
            wbs_items.update(items)
            wbs_log += log
    quality, sizes = [], {}
    for i in client + [x for x in inner.values() if x["did"] not in {c["did"] for c in client}]:
        other = None if i["internal"] else inner.get(i["did"])
        both = {"log": [*i["log"], *(other["log"] if other else [])]}
        size = RM.size_of(both, ctx.analysis, i["did"], root)
        if size:
            sizes[i["did"]] = size
        verdict, conds = ("客先の台帳が無い", []) if i["internal"] else RM.completion(i, ctx.analysis, i["did"], ctx.today)
        overdue = [] if i["internal"] else [_s(r.get("no")) for r in RM.overdue_conditional(i, ctx.today)]
        quality.append({"doc": i["doc"].get("name"), "did": i["did"], "verdict": verdict, "conditions": conds, "overdue": overdue,
                        **RM.metrics(i, size, ctx.criteria, ctx.today, inner=other)})
    return {"files": [str(f) for f in files], "ok": [str(i["path"]) for i in ok], "blocked": sorted(blocked), "findings": finds,
            "summary": summary, "wbs_items": wbs_items, "wbs_log": wbs_log, "plan_rel": ctx.plan_rel, "fixes": fix_list(ok, ctx),
            "quality": quality, "gaps": RM.gaps(ctx.analysis, ok), "provisional": sorted(ctx.provisional),
            "_infos": ok, "_ctx": ctx, "_sizes": sizes}


def plan_md(p: dict) -> str:
    out = ["# レビュー指摘表の取込の案", "", f"置いた台帳 {len(p['files'])} 個（取り込める {len(p['ok'])} 個・エラーで取り込まない {len(p['blocked'])} 個）", "",
           "## 確認の指摘", "", findings_md(p["findings"]), "## 集計（取り込める台帳）", ""]
    if p["summary"]:
        out += ["| 成果物 | 区分 | 指摘の数 | 残り | 閉じた数 | 起票日 | レビュー日 | 完了日 |", "|---|---|---|---|---|---|---|---|"]
        out += [f"| {s['doc']}（{s['did']}） | {s['kind']} | {s['total']} | {s['open']} | {s['closed']} | " + " | ".join(
                    f"{s[k]:%Y-%m-%d}" if s[k] else "—" for k in ("raised", "reviewed", "completed")) + " |" for s in p["summary"]]
    else:
        out.append("無い")
    out += quality_md(p)
    out += ["", "## WBS の案（その成果物に当たる行のレビューの 4 作業だけ。--apply で「書く」の欄だけを書く）", ""]
    if p["wbs_log"]:
        out += ["| 成果物 | WBS の行（L4 タスク） | 作業 | 欄 | いま | 案 | 扱い |", "|---|---|---|---|---|---|---|"]
        out += [f"| {x.get('doc', '—')} | {x['task']} | {x['step']} | {x['field']} | {x['now']} | {x['new']} | {x['act']} |" for x in p["wbs_log"]]
    else:
        out.append("無い（指摘の無い台帳・WBS の無い案件は案を出さない）")
    out += ["", "## 対応が要る指摘（閉じていないもの。19 列の形の台帳では修正依頼だけ。原本の直しは人か /doc-talk）", ""]
    if p["fixes"]:
        out += ["| 成果物 | No | 指摘箇所 | 指摘内容 | レビュー者 | 対応者 | 状態 | 原本の項目の候補（根拠） |",
                "|---|---|---|---|---|---|---|---|"]
        for f in p["fixes"]:
            c = "<br>".join(f"{x['file']} {x['at']}（{x['why']}）" for x in f["candidates"]) or "—（該当箇所から根拠を示せる項目が無い）"
            out.append(f"| {f['doc']} | {f['no']} | {f['where']} | {f['what']} | {f['by'] or '—'} | {f['handler'] or '—'} | {f['status']} | {c} |")
    else:
        out.append("無い")
    return "\n".join(out) + "\n"


def _ratio(v, unit: str = "") -> str:
    return "—" if v is None else f"{v:.2f}{unit}"


def quality_md(p: dict) -> list[str]:
    """完了の判定と品質の指標、社内の記録の空き（取込の案の節）。"""
    out = ["", "## 完了の判定と品質の指標（基準値は PJ 計画書の品質管理。決めていない値は仮）", ""]
    if not p.get("quality"):
        return out + ["無い"]
    out += ["| 成果物 | 完了の判定 | 満たしていない条件 | 指摘の密度 | レビューの密度（時間） | 重要度「高」 | 内部で取れた割合 | 打つ手 |",
            "|---|---|---|---|---|---|---|---|"]
    for q in p["quality"]:
        unit = f"/{q['unit']}" if q["unit"] else ""
        bad = "<br>".join(f"{name}（{why}）" for name, ok, why in q["conditions"] if ok is not True) or "—"
        out.append(f"| {q['doc']}（{q['did']}） | {q['verdict']} | {bad} | {_ratio(q['finding_density'], unit)} | "
                   f"{_ratio(q['review_density'], unit)} | {'—' if q['high'] is None else q['high']} | {_ratio(q['internal_ratio'])} | "
                   f"{'<br>'.join(q['actions']) or '—'} |")
    if p.get("provisional"):
        import review_metrics as RM
        names = "・".join(dict.fromkeys(lb for k, lb, *_ in RM.CRITERIA if k in p["provisional"]))
        out += ["", f"仮の基準値を使った指標: {names}（plan.yaml の management.quality.review_criteria で決める）"]
    if p.get("gaps"):
        out += ["", "## 社内の記録の空き（docs/00-project/review-analysis.yaml。客先の台帳には出さない）", "",
                "| 成果物 ID | 回 | No | 空きの欄 |", "|---|---|---|---|"]
        out += [f"| {g['doc']} | {g['round']} | {g['no']} | {'・'.join(g['missing'])} |" for g in p["gaps"]]
    return out


def pr_md(p: dict) -> str:
    """PR の本文の節（件数・残り・確認の指摘）。"""
    tot = sum(s["total"] for s in p["summary"])
    rem = sum(s["open"] for s in p["summary"])
    by = {}
    for f in p["findings"]:
        by[f["code"]] = by.get(f["code"], 0) + 1
    w = sum(1 for x in p["wbs_log"] if x["act"] == "書く")
    inner = sum(1 for s in p["summary"] if s["kind"] == INTERNAL_TYPE)
    lines = ["## 客先のレビュー指摘表の取込", "",
             f"- 台帳 {len(p['ok'])} 個（うち社内 {inner} 個。{'・'.join(dict.fromkeys(s['doc'] for s in p['summary'])) or '—'}）: "
             f"指摘 {tot} 件・残り {rem} 件・対応が要る指摘 {len(p['fixes'])} 件",
             f"- 確認の指摘 {len(p['findings'])} 件" + (f"（{'・'.join(f'{k} {v}' for k, v in sorted(by.items()))}）" if by else ""),
             f"- WBS に書いた欄 {w} 個（その成果物のレビューの 4 作業の行だけ。人の値は残した）",
             f"- 完了の条件を満たした成果物 {sum(1 for q in p.get('quality', []) if q['verdict'] == '満たす')} 個・"
             f"打つ手が出た成果物 {sum(1 for q in p.get('quality', []) if q['actions'])} 個（案の「完了の判定と品質の指標」）",
             ""]
    late = [f"{q['doc']}（No {'・'.join(q['overdue'])}）" for q in p.get("quality", []) if q.get("overdue")]
    if late:
        lines.insert(-1, f"- 条件つき合格の対応期限を過ぎた成果物（完了にしない）: {'、'.join(late)}")
    if p["blocked"]:
        lines.insert(-1, f"- 取り込まなかった台帳（エラー）: {'・'.join(p['blocked'])}")
    return "\n".join(lines)


def apply_import(root: pathlib.Path, p: dict, today: str = "", render_after: bool = True, keep: bool = False) -> dict:
    """取込: 台帳を文書のフォルダの _レビュー/ に置く（同じ成果物の前の台帳と入れ替え）・社内の記録と集計を作り直す・WBS の狙った行を書く・
    置いた台帳を done/{日時}/review/ に移す・作り直す。雛形は変えない。
    書く物は全部を一時のフォルダで作り終えてから置き換える（途中で落ちたら、台帳も原本も前のまま）。"""
    import datetime as dt
    import shutil
    import tempfile

    import review_metrics as RM
    import review_summary as SM
    ctx: Context = p["_ctx"]
    rdir = root / DP.OUT / DP.REVIEW_SUMMARY_DIR
    rdir.mkdir(parents=True, exist_ok=True)
    wrote, added, summary = 0, 0, None
    with tempfile.TemporaryDirectory(dir=rdir, prefix=".staging-") as tmp:
        tmp = pathlib.Path(tmp)
        stage = tmp / "received"   # 取り込んだ台帳を 1 か所に写して、入れ替えた後の形を先に作る
        stage.mkdir()
        where: dict[str, pathlib.Path] = {}   # 台帳の名前 → 今の置き場
        for internal in (False, True):
            for f in DP.review_ledgers(root / DP.OUT, internal):
                shutil.copy2(f, stage / f.name)
                where[f.name] = f
        gone: list[str] = []
        new: dict[str, pathlib.Path] = {}   # 台帳の名前 → 置く先
        for i in p["_infos"]:
            old = existing(stage, i["did"], i["internal"])
            if old is not None:
                old.unlink()
                gone.append(old.name)
            name = DP.review_inner_name(i["doc"]) if i["internal"] else file_name(i["doc"])
            shutil.copy2(i["path"], stage / name)
            new[name] = root / DP.OUT / DP.review_dir(i["doc"]) / name
        analysis, added = RM.analysis_text(root, p["_infos"], p.get("_sizes") or {}) if p["_infos"] else (None, 0)
        writes: list[tuple[pathlib.Path, pathlib.Path]] = []   # (一時の置き場, 置き換える先)
        if analysis is not None:
            (tmp / "analysis.yaml").write_text(analysis, encoding="utf-8")
            writes.append((tmp / "analysis.yaml", root / RM.ANALYSIS))
        if new:
            data = SM.collect(stage, targets(ctx.catalog), root, today or None, analysis)
            SM.build(data, tmp / SUMMARY_FILE, today)
            SM.build_internal(data, tmp / SM.INTERNAL_FILE, today)
            summary = rdir / SUMMARY_FILE
            writes += [(tmp / SUMMARY_FILE, summary), (tmp / SM.INTERNAL_FILE, rdir / SM.INTERNAL_FILE)]
        if p["wbs_items"] and p["plan_rel"]:
            f = root / p["plan_rel"]
            (tmp / "plan.yaml").write_text(write_wbs(f.read_text(encoding="utf-8"), p["wbs_items"]), encoding="utf-8")
            writes.append((tmp / "plan.yaml", f))
            wrote = sum(1 for x in p["wbs_log"] if x["act"] == "書く")
        if not (rdir / "README.md").exists():
            (tmp / "README.md").write_text(README, encoding="utf-8")
            writes.append((tmp / "README.md", rdir / "README.md"))
        # ここから置き換え（作るのは全部終わっている）
        for name, dst in new.items():
            dst.parent.mkdir(parents=True, exist_ok=True)
            (stage / name).replace(dst)
        for name in gone:
            if name in where and where[name] != new.get(name):
                where[name].unlink()
        for src, dst in writes:
            dst.parent.mkdir(parents=True, exist_ok=True)
            src.replace(dst)
    moved = None
    if not keep:
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        moved = root / DONE / stamp / "review"
        moved.mkdir(parents=True, exist_ok=True)
        incoming = (root / INCOMING).resolve()
        for f in (i["path"] for i in p["_infos"]):
            if f.exists() and f.resolve().is_relative_to(incoming):
                shutil.move(str(f), str(moved / f.name))
        (moved / "plan.md").write_text(plan_md(p), encoding="utf-8")
    if render_after and wrote:
        import render
        render.render(root, root / render.OUT, office_fit="off")
    return {"summary": summary, "wbs_written": wrote, "moved": moved, "analysis_added": added}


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
        s.add_argument("--days", type=int, default=None,
                       help=f"指摘に対応内容が無いまま、この日数を過ぎたら知らせる（省くと PJ 計画書の基準値。無ければ {ANSWER_DAYS} 日）")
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
          + (f"・社内の記録に {res['analysis_added']} 件の枠を足した" if res["analysis_added"] else "")
          + (f"・置いた台帳を {res['moved'].relative_to(root)}/ に移した" if res["moved"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
