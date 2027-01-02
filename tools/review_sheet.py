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

台帳のシート（書くのは「指摘」の 1 枚だけ。2026-12-26。前の形〔2026-12-24 の形・2026-12-21 の形・19 列の形〕の台帳も見出しの名前で読める）:
- 指摘: レビューの記録を兼ねる。上の欄に対象の成果物・対象の版・起票日・レビュー日・完了日・結論と、レビュー者 5 人・指摘対応者 5 人。
  名前の左横がその人の工数（時間）で、発注元の人も開発側の人も書く。計は数式。指摘が 0 件のレビューは上の欄だけで記録になる。
  2 回目以降のレビューも同じ表に続ける（指摘の「回」を 2 にし、工数は同じ人の欄に足し、対象の版・レビュー日・結論は最後の回のものに書き換える）。
  下は 1 行 1 指摘の表（回・区分・重要度・起票日・対応方針・原因・反映した版・横展開・対応期限・回答日・確認日・状態）。
  発注元が書く欄と開発側が書く欄で見出しの色を分ける（発注元は濃い藍に白の字・開発側は薄い藍に墨の字。印刷しても濃さで分かる）
- 集計: 状態・区分・重要度・原因・指摘対応者・回ごとの件数、工数（所属ごと・人ごと）、1 時間あたりの指摘の数（数式）
- 記入のしかた: 指摘の流れ・完了の条件・欄ごとの書き方・区分・重要度・対応方針・原因の定義
- 関係者: 人の一覧と側（関係者の短い呼び名と PJ の体制の個人）。人が足せる（名前つき範囲は値の数で伸び縮みする）
- 出典と生成・リスト（隠す。決まった一覧）
内部レビュー（受託側の中）の指摘は客先と回す台帳に置かない（2026-12-24 の決め）。同じ形の社内の台帳（_DOC-P15_レビュー指摘表_社内_…）
に分け、取込はファイル名で台帳の区分を見て、客先の台帳に開発側のレビュー者がいる（またはその逆の）台帳は取り込まない（RV16）。
客先と共有する集計・完了の判定は客先の台帳だけを数え、内部で取れた割合などの品質の指標は両方を数えて社内の集計に出す。
工数は台帳に書き、共有の集計にも出す（review_summary.py）。名前の無い工数は RV3 で取込を止める。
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
    ("高", "業務・範囲・費用・日程に響く、または他の文書に波及する", "直した後の再レビューで確認し、確認日を書く"),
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
    ("レビュー不足", "前のレビューで見つけるべきだった誤り・抜けが残っていた", "開発側"),
    ("前提の変化", "発注元の方針の変更・新しい情報", "発注元"),
    ("情報の提供待ち", "回答待ちで仮置きしていた", "発注元"),
]
CATEGORIES = [c for c, _, _ in CATEGORY_DEFS]
POLICIES = [p for p, _ in POLICY_DEFS]
CAUSES = [c for c, _, _ in CAUSE_DEFS]
ORIGIN = {c: o for c, _, o in CAUSE_DEFS}
CUSTOMER_TYPE, INTERNAL_TYPE = "客先", "内部"
# 内部レビュー（受託側の中だけ）の指摘は、客先と回す台帳に置かず社内の台帳に分ける（2026-12-24 の決め）。ファイル名で台帳の区分を見て、
# レビュー者の側（前の形の台帳では「レビューの種類」）がそれと違えば取込を止める（RV16）
INNER_MARK = "指摘表_社内"
INNER_LABELS = {"reviewers": "レビュー者（社内）", "handlers": "指摘対応者（社内）"}
REVIEW_TYPES = [INTERNAL_TYPE, CUSTOMER_TYPE]
REVIEW_FORMS = ["会議", "持ち回り"]
WORK_REVIEW, WORK_FIX, WORK_CHECK = "レビュー", "指摘の対応", "確認"
WORKS = [WORK_REVIEW, WORK_FIX, WORK_CHECK]
HOUR_KEYS = {WORK_REVIEW: "review_h", WORK_FIX: "fix_h", WORK_CHECK: "check_h"}
PER_HOUR = "1 時間あたりの指摘の数"   # 指摘の件数 ÷ レビューの工数（台帳の「集計」・全シート集計・取込の案で同じ名前）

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
    ("条件つき合格", "残りの指摘を対応期限までに直すことを条件に、次へ進めてよい。条件は、残す指摘の行の対応期限と対応内容に書く"),
    ("再レビュー", "直した後に、もう一度レビューする。理由は指摘の行に書く。次の回が終わったら、その回の結論に書き換える"),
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
    "review_side": {"label": "側", "values": SIDES},
    "review_verdict": {"label": "レビューの結論", "values": VERDICTS},
    # 前の形の台帳の確認だけに使う（いまの雛形のリストには出ない）
    "review_kind": {"label": "指摘ステータス（前の形の区分）", "values": KINDS},
}

# 指摘の表の列: (キー, 見出し, 幅, 種類)。種類: text・date・int・list:{一覧}・person。並びは 2026-12-24 の設計の順。幅は上の欄と共用
COLS = [
    ("no", "No", 7, "int"),
    ("round", "回", 9, "int"),
    ("where", "指摘箇所", 19, "text"),
    ("category", "区分", 11, "list:review_category"),
    ("severity", "重要度", 14, "list:review_severity"),
    ("what", "指摘内容", 36, "text"),
    ("by", "レビュー者", 13, "person"),
    ("raised", "起票日", 13, "date"),
    ("policy", "対応方針", 14, "list:review_policy"),
    ("answer", "対応内容", 34, "text"),
    ("cause", "原因", 15, "list:review_cause"),
    ("fixed_ver", "反映した版", 13, "text"),
    ("spread", "横展開", 8, "list:review_spread"),
    ("spread_to", "横展開先", 16, "text"),
    ("handler", "指摘対応者", 13, "person"),
    ("due", "対応期限", 13, "date"),
    ("answered", "回答日", 13, "date"),
    ("status", "状態", 12, "list:review_status"),
    ("closed", "確認日", 13, "date"),
]
SIDE = {k: CUSTOMER for k in ("no", "round", "where", "category", "severity", "what", "by", "raised", "closed")}
SIDE.update({k: VENDOR for k in ("policy", "answer", "cause", "fixed_ver", "spread", "spread_to", "handler", "due", "answered", "status")})
C = {k: i for i, (k, _, _, _) in enumerate(COLS, 1)}
SPLIT = C["policy"]   # 開発側の欄の始まりの列

# 前の形（2026-12-24 の形）の台帳にあった 2 つのシートの列: {キー: 見出し}。読むだけ（いまは指摘のシートの上の欄が兼ねる）。規模の 2 列は使わない
LOG_SHEET = "レビューの記録"   # 1 行 = 1 人 × 1 回 × 1 作業
LOG_COLS = {"round": "回", "rtype": "レビューの種類", "version": "対象の版", "scope": "対象の範囲",
            "date": "実施日", "form": "形式", "person": "氏名", "role": "所属", "work": "作業", "hours": "工数（時間）"}
CONCL_SHEET = "回の結論"   # 回ごとに 1 行
CONCL_COLS = {"round": "回", "verdict": "結論", "condition": "条件・再レビューの理由", "judge": "判断した人", "judged": "判断日"}

# 前の形の台帳の見出し → キー。取り込みと確認のために読む（壊さない）。
# 2026-12-24 の形（対応者）・2026-12-21 の形（対応ステータス）・2026-12-20 の 19 列の形。今の形と同じ見出しはそのまま当たる
LEGACY = {
    "対応者": "handler", "対応ステータス": "status",
    "成果物の版": "version", "レビュー確認日": "found", "指摘者（客先）": "by", "指摘ステータス": "kind",
    "該当指摘箇所": "where", "指摘内容に関する回答": "answer", "回答者": "answerer",
    "レビュー対応者": "handler", "レビュー工数（時間）": "review_h", "指摘修正工数（時間）": "fix_h", "横展開の有無": "spread",
    "完了確認日": "closed",
}
OLD19 = ("指摘者（客先）", "該当指摘箇所", "指摘内容に関する回答", "指摘ステータス", "レビュー確認日")   # この見出しがあれば 19 列の形

# 上の欄（表の上。レビューの記録を兼ねる）: (キー, 見出し, 種類, 行の数, 書く側)。全部を人が書く（工数の計だけが数式）
HEAD_FIELDS = [
    ("target", "対象の成果物", "text", 1, VENDOR),
    ("version", "対象の版", "text", 1, VENDOR),
    ("raised", "起票日", "date", 1, CUSTOMER),
    ("reviewed", "レビュー日", "date", 1, CUSTOMER),
    ("completed", "完了日", "date", 1, CUSTOMER),
    ("verdict", "結論", "list:review_verdict", 1, CUSTOMER),
    ("reviewers", "レビュー者（発注元）", "person", 5, CUSTOMER),
    ("handlers", "指摘対応者（開発側）", "person", 5, VENDOR),
]
HOURS_LABEL, TOTAL_LABEL = "工数（時間）", "計"   # 工数の欄は、人の欄のすぐ左の列
LEGACY_HEAD = [   # 前の形の台帳のヘッダにあった工数の欄（読むだけ）
    ("review_h", "レビュー工数（時間）", "hours", 1, CUSTOMER),
    ("fix_h", "対応工数（時間）", "hours", 1, VENDOR),
]
HF = {k: (lb, kind, n, side) for k, lb, kind, n, side in [*HEAD_FIELDS, *LEGACY_HEAD]}
HTOP = 3            # 上の欄の最初の行（人の欄は見出しの行）
PEOPLE_N = 5        # レビュー者・指摘対応者の行の数（オーナー「複数人選択出来るよう 5 行くらい」）
HEAD = HTOP + PEOPLE_N + 1 + 3   # 表の見出しの行（見出し 1 行・人 5 行・計 1 行 → 空き 1 行 → 帯 1 行 → 見出し）
FIRST = HEAD + 1
ROWS = 300          # 入力規則・書式を付ける行の数（足りなければ行を挿入すると範囲が広がる）
DATE_FMT = "yyyy/m/d"


def head_cells() -> dict[str, list[str]]:
    """上の欄の値のセル（キー → ['C4', …]）。左は A:B が見出しで C からが値。人は重要度と対応方針の列に工数、その右の列に名前（{キー}_h が工数）。"""
    from openpyxl.utils import get_column_letter
    out = {k: [f"{get_column_letter(C['where'])}{HTOP + i}"] for i, (k, *_) in enumerate(x for x in HEAD_FIELDS if x[3] == 1)}
    for k, col in (("reviewers", C["severity"]), ("handlers", SPLIT)):
        rows = range(HTOP + 1, HTOP + 1 + PEOPLE_N)
        out[f"{k}_h"] = [f"{get_column_letter(col)}{r}" for r in rows]
        out[k] = [f"{get_column_letter(col + 1)}{r}" for r in rows]
    return out


# 欄ごとに書くことと記入例（記入のしかたのシート。台帳の本体には例の行を入れない）
GUIDE = {
    "target": ("レビューする成果物の名前と ID（雛形に入れてある）", "業務要件定義書（DOC-R01）"),
    "version": ("レビューした版。2 回目以降は最後にレビューした版に書き換える", "0.3 版"),
    "raised": ("最初の指摘を書いた日。空きなら、指摘の起票日のいちばん早い日とみなす", "2027/4/13"),
    "reviewed": ("レビューした日。2 回目以降は最後の回の日に書き換える", "2027/4/12"),
    "completed": ("レビューを終えた日（全部の指摘を閉じ、発注元が確認した日）", "2027/4/20"),
    "verdict": ("下の「結論」の表から選ぶ。2 回目以降は最後の回の結論に書き換える", "条件つき合格"),
    "reviewers": ("レビューした発注元の人（関係者の一覧から選ぶ）と、名前の左に、その人がレビューと直しの確認にかけた時間", "1.5｜情報システム部"),
    "handlers": ("指摘に対応した開発側の人と、名前の左に、その人が指摘の対応にかけた時間", "3｜開発側の担当"),
}
ROUND_GUIDE = [   # 2 回目以降の書き方: (書く所, 書き方, 記入例)
    ("指摘の表", "同じ表の続きに書き、「回」を 2（3 回目は 3）にする。前の回の行は消さない", "回 2"),
    ("工数（時間）", "同じ人の欄に、その回の時間を足す。「=2+0.5」と式で書くと、回ごとの内訳が残る。新しい人は空いた行に書く", "式で =2+0.5"),
    ("対象の版・レビュー日・結論", "最後の回のものに書き換える。前の回の日付と直した版は、指摘の行の起票日と反映した版で分かる", "合格"),
    ("起票日", "最初の回のまま変えない", "2027/4/13"),
]
COL_GUIDE = {
    "no": ("指摘の番号。台帳の中で重ならない数（1 から）", "1"),
    "round": ("何回目のレビューの指摘か（1 回目は 1。再レビューは次の数）", "1"),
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
    "closed": ("発注元が、直しか答えを確かめて閉じた日。重要度「高」は、直した後の再レビューで確かめた日", "2027/4/20"),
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
    return next((p for p in sorted(folder.glob(f"{prefix}{did}_*.xlsx")) if not p.name.startswith("~$") and not DP.is_review_past(p)), None)


def _blank_place(folder: pathlib.Path, d: dict, people: list[tuple[str, str]], lists: dict | None, today: str, sides: dict | None,
                 internal: bool) -> tuple[pathlib.Path, bool]:
    """1 つの空の雛形（客先か社内）。(台帳, 今回作ったか)。前の形の空の雛形は作り直し、関係者に足した人と側は残す。"""
    p = existing(folder, str(d["id"]), internal)
    if p is not None:
        if not stale_template(p):
            return p, False
        pr = parse(p)
        known = {n for n, _ in people}
        people = [*people, *dict.fromkeys((n, f) for n, f in pr["people"] if n not in known)]
        sides = {**pr["sides"], **(sides or {})}
        p.unlink()
    p = folder / (DP.review_inner_name(d) if internal else file_name(d))
    build(p, d, people, lists, today, sides, internal=internal)
    return p, True


def ensure(folder: pathlib.Path, docs: list[dict], people: list[tuple[str, str]], lists: dict | None = None,
           today: str = "", sides: dict | None = None) -> tuple[list[pathlib.Path], list[pathlib.Path]]:
    """台帳が無い成果物にだけ空の台帳を作る。([全部の台帳], [今回作った台帳])。ある台帳は書かない。
    ただし前の形の空の雛形（指摘の行もヘッダの値も無いもの。生成器が作ったまま）は今の形で作り直し、関係者に足した人は残す。
    人が何か書いた雛形は作り直さない。"""
    folder.mkdir(parents=True, exist_ok=True)
    allp, new = [], []
    for d in docs:
        p, made = _blank_place(folder, d, people, lists, today, sides, internal=False)
        allp.append(p)
        new += [p] if made else []
        _blank_place(folder, d, people, lists, today, sides, internal=True)   # 社内のレビューの台帳（一覧には数えない）
    return allp, new


def _blank_ledger(pr: dict) -> bool:
    return not pr["error"] and not pr["rows"] and not pr["log"] and not pr["verdicts"] and not any(pr["fields"].values())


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


def _unwritten(pr: dict) -> bool:
    """何も書いていない台帳か。19 列の形は指摘の行だけで見る。"""
    return not pr["rows"] if pr["legacy"] else _blank_ledger(pr)


def stale_template(p: pathlib.Path) -> bool:
    """前の形の空の雛形か（何も書いていない）。読めない台帳は作り直さない。"""
    pr = parse(p)
    return not pr["error"] and pr["shape"] != NEW_SHAPE and _unwritten(pr)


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
    internal は社内のレビューの台帳（客先に渡さない）。"""
    import render_forms
    from openpyxl import Workbook
    lists = {**(lists or {}), **FIXED_LISTS}
    wb = Workbook()
    ST.excel_workbook(wb)
    ws = wb.active
    ws.title = SHEET
    finding_sheet(wb, ws, d, lists, internal)
    summary_sheet(wb, d, internal)
    guide_sheet(wb, internal)
    people_sheet(wb, people, {n: (sides or {}).get(n) or (VENDOR if VENDOR in n else "") for n, _ in people}, lists)
    wb.active = 0
    where = ("社内の置き場所に置き、客先に渡さない。内部レビュー（受託側の中）の指摘だけを書く。" if internal
             else "共有の場（SharePoint 等）に置いて発注元と回す。客先と行うレビューの指摘だけを書く。")
    render_forms.source_sheet(wb, f"本表は「{d.get('name')}」のレビュー指摘の台帳の雛形で、生成器が作った。{where}"
                                  "上の欄と行は人が書く。工数の計と集計のシートは数式で、書いた値を直すと変わる。",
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
        c.alignment = Alignment(horizontal="left", vertical="center", indent=ST.excel_pad())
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


def head_block(ws, d: dict, internal: bool = False) -> None:
    """上の欄: 左に成果物・日付・結論、中にレビュー者、右に指摘対応者。名前の左横がその人の工数で、下に計（数式）を置く。"""
    from openpyxl.styles import Alignment
    from openpyxl.utils import coordinate_to_tuple
    cells = head_cells()

    def value(ref: str, kind: str, v=None):
        c = ws[ref]
        c.value = v
        c.border = ST.excel_grid()
        c.font = _font(color=ST.color("ink"))
        c.alignment = Alignment(horizontal="center" if kind == "hours" else "left", vertical="center", indent=0 if kind == "hours" else ST.excel_pad())
        c.number_format = {"date": DATE_FMT, "hours": "0.0#"}.get(kind, "General")

    def title(r: int, col: int, text: str, side: str, horizontal: str = "left"):
        c = ws.cell(row=r, column=col, value=text)
        _side_cell(c, side)
        c.alignment = Alignment(horizontal=horizontal, vertical="center", indent=ST.excel_pad() if horizontal == "left" else 0)
        return c
    for k, lb, kind, n, _ in HEAD_FIELDS:
        r, col = coordinate_to_tuple(cells[k][0])
        if n == 1:
            title(r, 1, lb, VENDOR)
            _side_cell(ws.cell(row=r, column=2), VENDOR)
            value(cells[k][0], kind, f"{d.get('name')}（{d['id']}）" if k == "target" else None)
            value(f"{_L('category')}{r}", kind)
            ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=2)
            ws.merge_cells(start_row=r, end_row=r, start_column=col, end_column=col + 1)
            continue
        side = CUSTOMER if k == "reviewers" else VENDOR
        title(r - 1, col - 1, HOURS_LABEL, side, "center")
        title(r - 1, col, INNER_LABELS[k] if internal else lb, side)
        for h, name in zip(cells[f"{k}_h"], cells[k], strict=True):
            value(h, "hours")
            value(name, "person")
        t = title(r + n, col - 1, f"=SUM({cells[f'{k}_h'][0]}:{cells[f'{k}_h'][-1]})", VENDOR, "center")
        t.number_format = "0.0#"
        title(r + n, col, TOTAL_LABEL, VENDOR)
    first = coordinate_to_tuple(cells["target"][0])[0]
    for r in range(first, coordinate_to_tuple(cells["reviewers"][-1])[0] + 2):   # 人が書き込む欄なので、字が線に触れない高さにする
        ws.row_dimensions[r].height = DL.row_height_pt(1, 11)


def _validations(wb, ws, cols: list[tuple[int, str]], first: int, last: int, lists: dict, extra: dict | None = None) -> None:
    """列の入力規則: 一覧（隠したシート「リスト」）・人（関係者のシート）・日付・時間・番号。extra は {種類: [セル]}。"""
    from openpyxl.utils import coordinate_to_tuple, get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    for j, kind in cols:
        if kind.startswith("list:"):
            DL.add_dropdown(wb, ws, j, first, last, kind[5:], lists)
    for kind, refs in (extra or {}).items():
        if kind.startswith("list:"):
            r, j = coordinate_to_tuple(refs[0])
            DL.add_dropdown(wb, ws, j, r, r + len(refs) - 1, kind[5:], lists)
    dvs = {
        "person": DataValidation(type="list", formula1=NAME_PEOPLE, allow_blank=True, showErrorMessage=True, errorStyle="stop",
                                 errorTitle="一覧に無い人", showInputMessage=False,
                                 error=f"「{PEOPLE_SHEET}」のシートの一覧にある人を選んでください（無ければ一覧に足してから選ぶ）。"),
        "date": DataValidation(type="date", operator="greaterThan", formula1="DATE(2000,1,1)", allow_blank=True, showErrorMessage=True,
                               errorStyle="stop", errorTitle="日付ではない", error="日付（例 2027/4/1）を入れてください。"),
        "hours": DataValidation(type="decimal", operator="between", formula1="0", formula2="10000", allow_blank=True,
                                showErrorMessage=True, errorStyle="stop", errorTitle="時間ではない",
                                error="時間を 0 以上の数で入れてください（例 1.5）。"),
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


def finding_sheet(wb, ws, d: dict, lists: dict, internal: bool = False) -> None:
    from openpyxl.formatting.rule import Rule
    from openpyxl.styles import Alignment
    from openpyxl.styles.differential import DifferentialStyle
    from openpyxl.utils import get_column_letter
    last = FIRST + ROWS - 1
    ST.excel_title(ws.cell(row=1, column=1, value=f"{d.get('name')} のレビュー指摘表{INNER_TITLE if internal else ''}"))
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(COLS))
    for j, (_, _, w, _) in enumerate(COLS, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    head_block(ws, d, internal)
    _band(ws, HEAD - 1, _runs([SIDE[k] for k, _, _, _ in COLS]), internal)
    for j, (_, label_, w, _) in enumerate(COLS, 1):
        ws.cell(row=HEAD, column=j, value=head(label_, w))
    ST.excel_table(ws, HEAD, 1, last, len(COLS), id_col=None)
    for j, (k, _, _, _) in enumerate(COLS, 1):
        _side_cell(ws.cell(row=HEAD, column=j), SIDE[k])
    for r in range(FIRST, last + 1):
        for j, (_, _, w, kind) in enumerate(COLS, 1):
            c = ws.cell(row=r, column=j)
            # 番号・日付・一覧から選ぶ値は中央、文と人は左
            h = "center" if kind in ("int", "date") or kind.startswith("list:") else "left"
            c.alignment = ST.excel_align(horizontal=h, vertical="top", wrap_text=kind in ("text", "person") or kind.startswith("list:"),
                                         indent=ST.excel_pad(w) if h == "left" else 0)
            if kind == "date":
                c.number_format = DATE_FMT
    DL.open_rows(ws, FIRST, last, len(COLS))
    for j, _ in enumerate(COLS, 1):
        ws.cell(row=HEAD, column=j).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[HEAD].height = DL.row_height_pt(max(sum(DL.lines_needed(x, w) for x in head(lb, w).split("\n"))
                                                          for _, lb, w, _ in COLS), ST.pt("table", "excel"))
    cells = head_cells()
    _validations(wb, ws, [(j, c[3]) for j, c in enumerate(COLS, 1)], FIRST, last, lists,
                 {"date": [cells[k][0] for k in ("raised", "reviewed", "completed")], "hours": [*cells["reviewers_h"], *cells["handlers_h"]],
                  "person": [*cells["reviewers"], *cells["handlers"]], "list:review_verdict": cells["verdict"]})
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
    # 印刷の見出しは帯と表の見出しの 2 行だけ（上の欄は 1 頁目に 1 回）。画面は表の見出しまでを固定する（上の欄も見えたまま）
    DL.print_setup(ws, (HEAD - 1, HEAD), ST.excel_page({"orientation": "landscape", "paper": "A3"}), freeze=f"A{FIRST}")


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
    """集計（数式）: 状態・区分・重要度・原因ごとの件数と残り、指摘対応者ごと、回ごと、工数（所属ごと・人ごと）、上の欄の日付と結論。
    数える行 = 指摘内容のある行。残り = 状態が完了・対応しない以外（品質の目標「文書の指摘の残り」の数え方）。"""
    from openpyxl.styles import Alignment
    ws = wb.create_sheet("集計")
    widths = [26, 14, 13, 14, 14, 12]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + j)].width = w
    ST.excel_title(ws.cell(row=1, column=1, value=f"{d.get('name')} のレビュー指摘の集計{INNER_TITLE if internal else ''}"))
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(widths))
    note(ws, 2, "指摘のシートの表の行（指摘内容のある行）と、上の欄の工数を数えた。残りは状態が完了・対応しない以外の件数。"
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
    r = table(r, "回ごとの指摘", ["回", "指摘の件数", "残り"],
              [[f"{n} 回目", f'=COUNTIFS({live},{rng("round")},{n})', f'=COUNTIFS({live},{rng("round")},{n},{open_})'] for n in range(1, 6)],
              ["text", "int", "int"])
    r = hour_tables(table, bold, r, internal)
    top = r
    hours = f"{sq}!{total_cells()['reviewers']}"
    r = table(r, "指摘の指標", ["指標", "値", "出し方", "", "", ""],
              [[PER_HOUR, f'=IF({hours}=0,"",COUNTIFS({live})/{hours})', "指摘の件数 ÷ レビューの工数（件/時間）", "", "", ""]],
              ["text", "ratio", "text", "text", "text", "text"])
    for x in range(top + 1, r - 1):   # 出し方の列は狭いので右の端まで結合する
        ws.merge_cells(start_row=x, end_row=x, start_column=3, end_column=len(widths))
    keys = [k for k, _, _, n, _ in HEAD_FIELDS if n == 1 and k != "target"]
    table(r, "指摘のシートの上の欄", ["項目", "値"],
          [[HF[k][0], f'=IF({sq}!{cells[k][0]}="","",{sq}!{cells[k][0]})'] for k in keys], ["text", "text"])
    for x, k in enumerate(keys, r + 2):
        c = ws.cell(row=x, column=2)
        c.number_format = DATE_FMT if HF[k][1] == "date" else "General"
        c.alignment = Alignment(horizontal="center", vertical="top", wrap_text=True)
    for hh, n in heads:
        for j in range(1, n + 1):
            ws.cell(row=hh, column=j).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    DL.fit_plain_rows(ws)
    DL.print_setup(ws, None, ST.excel_page({"orientation": "portrait", "paper": "A4"}), freeze="A5")


def total_cells() -> dict[str, str]:
    """工数の計のセル（レビュー者・指摘対応者）。"""
    from openpyxl.utils import coordinate_to_tuple, get_column_letter
    out = {}
    for k in ("reviewers", "handlers"):
        r, col = coordinate_to_tuple(head_cells()[f"{k}_h"][-1])
        out[k] = f"{get_column_letter(col)}{r + 1}"
    return out


def hour_tables(table, bold, r: int, internal: bool = False) -> int:
    """工数の合計（時間）: 所属ごと・人ごと。どちらも指摘のシートの上の欄から引く。"""
    sq, cells, tot = quote(SHEET), head_cells(), total_cells()
    who = [("reviewers", VENDOR if internal else CUSTOMER, WORK_REVIEW), ("handlers", VENDOR, WORK_FIX)]
    rows = [[side, work, f"={sq}!{tot[k]}"] for k, side, work in who]
    r = table(r, "所属ごとの工数（時間）", ["所属", "作業", "工数"], [*rows, ["計", "", "=" + "+".join(f"{sq}!{tot[k]}" for k, _, _ in who)]],
              ["text", "center", "hours"])
    bold(r - 2, 3)
    rows = [[f'=IF({sq}!{name}="","",{sq}!{name})', f'=IF({sq}!{name}="","","{side}")', f'=IF({sq}!{name}="","","{work}")',
             f'=IF({sq}!{h}="","",{sq}!{h})'] for k, side, work in who for name, h in zip(cells[k], cells[f"{k}_h"], strict=True)]
    r = table(r, "人ごとの工数（時間）", ["氏名", "所属", "作業", "工数"], rows, ["text", "center", "center", "hours"])
    return r


def hour_totals(rows: list[dict]) -> tuple[dict, dict]:
    """レビューの記録の行（parse の log。did を持つ）の工数を足す: (回ごと {(成果物 ID, 回, 種類): {people, review_h, fix_h, check_h}},
    人ごと {(人, 所属): {role, review_h, fix_h, check_h}})。所属は書いた欄（レビュー者・指摘対応者）で決まるので、両方をした人は 2 行になる。
    作業が一覧に無い行は数えない。回は台帳ごとに 1 から振るので、種類ごとに分ける。"""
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
            role = _s(x.get("role"))
            persons.setdefault((who, role), {"role": role, "review_h": 0.0, "fix_h": 0.0, "check_h": 0.0})[key] += h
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
            ("成果物の客先レビューの完了の条件: (1) 残り（完了・対応しない以外の指摘）が 0 件 (2) 重要度「高」の指摘は、直した後の再レビューで"
             "確認済み（確認日がある） (3) 区分「要望」は変更管理台帳に、「確認の依頼」は問合せ一覧に起票済み (4) 横展開「有」は、横展開先の直しが済 "
             "(5) 結論（最後の回）が合格か条件つき合格。5 つを満たしたら上の欄の完了日を入れる。"),
            "「客先レビュー」は発注元が指摘を起こす期間、「客先指摘の修正」は指摘を直して対応内容を書く期間。",
            "指摘のシートの 1 枚が、レビューの記録と指摘の表を兼ねる。指摘が 0 件のレビューも、上の欄（版・日付・結論・レビュー者と工数）を書けば記録になる。",
            "人の欄と指摘の表の見出しの色: 濃い藍は発注元が、薄い藍は開発側が書く。"]
    if internal:
        flow = ["指摘の流れ: レビューした人が指摘を書く（状態は未着手）→ 直す人が調べて対応方針を決める（対応中）→ 直して対応内容を書く"
                "（回答済）→ レビューした人が確かめる（確認待ち）→ 完了にして閉じる。納得できなければ再指摘にする。",
                "この台帳は社内（受託側の中）のレビューの指摘を置く。客先に渡さない。客先と行うレビューの指摘は、客先と回す台帳に書く。"
                "重要度「高」の指摘は、直した後の再レビューで確認する。",
                "指摘のシートの 1 枚が、レビューの記録と指摘の表を兼ねる。指摘が 0 件のレビューも、上の欄（版・日付・結論・レビュー者と工数）を書けば記録になる。",
                "人の欄と指摘の表の見出しの色: 濃い藍はレビューした人が、薄い藍は直す人が書く。"]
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

    who = {CUSTOMER: VENDOR, VENDOR: VENDOR} if internal else {CUSTOMER: CUSTOMER, VENDOR: VENDOR}
    head_rows = [[(INNER_LABELS.get(k, lb) if internal else lb) + ("と工数（5 人分）" if n > 1 else ""), who[side], *GUIDE[k]] for k, lb, _, n, side in HEAD_FIELDS]
    r = table(r, "指摘のシートの上の欄（レビューの記録）", ["欄", "書く側", "書くこと", "記入例"], head_rows, 2)
    r = table(r, "2 回目以降のレビュー（新しいシートや台帳は作らず、同じ 1 枚に続ける）", ["書く所", "", "書き方", "記入例"],
              [[a, "", b, c] for a, b, c in ROUND_GUIDE])
    r = table(r, "結論", ["結論", "", "定義", ""], [[v, "", t_, ""] for v, t_ in VERDICT_DEFS])
    r = table(r, "指摘の表", ["欄", "書く側", "書くこと", "記入例"],
              [[lb, SIDE[k], *COL_GUIDE[k]] for k, lb, _, _ in COLS], 2)
    r = table(r, "区分", ["区分", "起こすか", "定義", "扱い"], [[c, "", a, b] for c, a, b in CATEGORY_DEFS])
    r = table(r, "重要度", ["重要度", "", "定義", "扱い"], [[c, "", a, b] for c, a, b in SEVERITY_DEFS])
    r = table(r, "対応方針", ["対応方針", "", "すること", ""], [[c, "", a, ""] for c, a in POLICY_DEFS])
    table(r, "原因（直したもの）", ["原因", "起因", "定義", ""], [[c, o, a, ""] for c, a, o in CAUSE_DEFS])
    DL.fit_plain_rows(ws)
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
NEW_SHAPE, SHAPE_1224, SHAPE_1221, SHAPE_19 = "今の形", "2026-12-24 の形", "2026-12-21 の形", "19 列の形"
FULL_SHAPES = (NEW_SHAPE, SHAPE_1224)   # 回・区分・原因・工数の記録を持つ形


def _key(v) -> str:
    return re.sub(r"\s+", "", str(v or ""))


def parse(path: pathlib.Path) -> dict:
    """台帳を読む: {rows: [{_row: Excel の行, キー: 値}], head: 見出しの行, missing: 雛形にあって無い列, extra: 雛形に無い列,
    fields: 上の欄の値 {キー: 値（人の欄は値の並び）}, field_rows: {キー: Excel の行}, log: 人ごとの工数の行（回・種類・氏名・所属・作業・工数）,
    round: 最後の回（今の形）, verdicts: {回: 結論}, sides: {呼び名: 側},
    people: 関係者の一覧, shape: 台帳の形, legacy: 19 列の形か, target: 「対象の成果物」の欄の文字, error: 読めないわけ}。
    列は見出しの文字で探す（並べ替え・列の追加があっても読める）。前の形の台帳も見出しの名前で読む（LEGACY）。
    今の形の上の欄は、下流（WBS・集計・完了の判定）が前の形と同じ行の形で受け取れるように log と verdicts に直す。
    2026-12-24 の形のヘッダの人と日付は、レビューの記録と指摘の行から出し直す（数式の値は Excel で開くまで入らないため）。"""
    from openpyxl import load_workbook
    out = {"rows": [], "head": None, "missing": [], "extra": [], "keys": [], "labels": {}, "fields": {}, "field_rows": {}, "log": [],
           "verdicts": None, "round": None, "head_missing": [],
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
    elif LOG_SHEET in wb.sheetnames:
        out["shape"] = SHAPE_1224
    elif not {"round", "category"} & got:
        out["shape"] = SHAPE_1221
    out["missing"] = [lb for k, lb, _, _ in COLS if k not in got]
    out["extra"] = [str(rows[hi][j]).replace("\n", "") for j, v in enumerate(seen) if v and j not in cols]
    for n, r in enumerate(rows[hi + 1:], hi + 2):
        rec = {k: r[j] for j, k in cols.items() if j < len(r)}
        if any(v not in (None, "") for v in rec.values()):
            rec["_row"] = n
            out["rows"].append(rec)
    out["people"], out["sides"] = _read_people(wb)
    if out["shape"] == NEW_SHAPE:
        _read_top(out, rows[:hi])
        return out
    out["fields"], out["field_rows"] = _head_fields(rows[:hi], seen)
    out["log"] = _read_log(wb, out["sides"])
    out["verdicts"] = _read_verdicts(wb)
    for k, v in derived_head(out["rows"], out["log"], out["internal"]).items():
        out["fields"][k] = v
    return out


def _copied(old: dict, rows: list[dict]) -> dict | None:
    """前の形の台帳の指摘を、同じ回・No・文のまま新しい台帳に書き写した行（閉じていない指摘の続き）。"""
    n = _round(old.get("round"))
    return next((r for r in rows if _s(r.get("no")) == _s(old.get("no")) and _s(r.get("what")) == _s(old.get("what"))
                 and n in (None, _round(r.get("round")))), None)


def joined(past: dict | None, cur: dict) -> dict:
    """途中で新しい形へ移した成果物を 1 つの台帳として読む: 前の形の台帳（past）の回の後ろに、今の形の台帳（cur）を続ける。
    指摘・工数・回の結論は両方を持ち（書き写した指摘は新しい台帳の方だけ）、版・レビュー日・完了日・結論は新しい台帳の値。
    parts は回ごとの集計のために、[(台帳, その台帳の指摘)] を前から並べたもの。"""
    if not past or past.get("error") or cur.get("error") or not cur.get("round"):
        return cur
    last = max((n for n in [*(_round(x.get("round")) for x in [*past["rows"], *past["log"]]), *(past["verdicts"] or {})] if n), default=1)
    n = max(cur["round"], last + 1)
    before = [_copied(r, cur["rows"]) or {**r, "_past": True} for r in past["rows"]]
    used = {id(r) for r in before}
    after = [r for r in cur["rows"] if id(r) not in used]
    log = [{**x, "round": n} for x in cur["log"]]
    f, g = past["fields"], cur["fields"]
    fields = {**f, **{k: v for k, v in g.items() if _s(v)}, "verdict": g.get("verdict"), "completed": g.get("completed")}
    for k in ("reviewers", "handlers"):
        fields[k] = list(dict.fromkeys([*(f.get(k) or []), *(g.get(k) or [])]))
    fields["raised"] = min((d for d in (_date(f.get("raised")), _date(g.get("raised"))) if d), default=None)
    mine = {**cur, "round": n, "first": last + 1, "log": log, "verdicts": {n: v for v in (cur["verdicts"] or {}).values()}}
    import review_metrics as RM
    return {**mine, "rows": before + after, "log": past["log"] + log, "fields": fields,
            "verdicts": {**(past["verdicts"] or {}), **mine["verdicts"]},
            "past_h": 0 if RM.logged_review_hours(past) else RM.legacy_review_hours(past),
            "parts": [(past, before), (mine, after)]}


def _read_top(out: dict, rows: list) -> None:
    """今の形の上の欄を読み、fields・field_rows・log・round・verdicts・head_missing（見つからない欄）を入れる。
    人の欄は「工数（時間）」の右隣の見出しで探し、「計」の行まで読む（行を足した台帳も読める）。"""
    singles = {_key(lb): k for k, lb, _, n, _ in HEAD_FIELDS if n == 1}
    marks = {"reviewers": "レビュー者（", "handlers": "指摘対応者（"}
    fields, at = out["fields"], out["field_rows"]
    blocks: dict[str, tuple[int, int]] = {}
    for n, r in enumerate(rows, 1):
        for j, v in enumerate(r or []):
            k = next((k for k, m in marks.items() if _key(r[j + 1] if j + 1 < len(r) else "").startswith(_key(m))), None)
            if _key(v) == _key(HOURS_LABEL) and k and k not in blocks:
                blocks[k], at[k] = (n, j), n
    right = min((j for _, j in blocks.values()), default=None)   # 左の欄の値は、工数の列より左にある
    for n, r in enumerate(rows, 1):
        k = singles.get(_key((r or [None])[0]))
        if k and k not in at:
            at[k] = n
            v = next((x for x in r[1:right] if x not in (None, "")), None)
            if k != "target":
                fields[k] = v
    out["round"] = max((x for x in (_round(r.get("round")) for r in out["rows"]) if x), default=1)
    kind = INTERNAL_TYPE if out["internal"] else CUSTOMER_TYPE
    for k, side, work in (("reviewers", VENDOR if out["internal"] else CUSTOMER, WORK_REVIEW), ("handlers", VENDOR, WORK_FIX)):
        fields[k] = []
        if k not in blocks:
            continue
        top, j = blocks[k]
        for n, r in enumerate(rows[top:], top + 1):
            hours, name = (r[x] if x < len(r) else None for x in (j, j + 1))
            if _key(name) == TOTAL_LABEL:
                break
            if _s(hours) or _s(name):
                out["log"].append({"round": out["round"], "rtype": kind, "version": fields.get("version"), "date": fields.get("reviewed"),
                                   "person": _s(name), "role": side, "work": work, "hours": hours, "_row": n, "_block": k})
                fields[k] += [_s(name)] if _s(name) and _s(name) not in fields[k] else []
    days = [d for d in (_date(r.get("raised")) for r in out["rows"]) if d]
    if not _s(fields.get("raised")) and days:
        fields["raised"] = min(days)
    word = _s(fields.get("verdict"))
    out["verdicts"] = {out["round"]: {"round": out["round"], "verdict": word, "_row": at["verdict"]}} if word else {}
    out["head_missing"] = [HOURS_LABEL + "と" + HF[k][0] if n > 1 else HF[k][0] for k, _, _, n, _ in HEAD_FIELDS if k not in at]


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
    labels = {_key(lb): k for k, lb in LOG_COLS.items()}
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
    labels = {_key(lb): k for k, lb in CONCL_COLS.items()}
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
    """2026-12-24 の形: レビューの記録と指摘の行から出るヘッダの欄の値（当時の数式と同じ決まり）。出せない欄は入れない（人が書いた値を残す）。"""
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
    """前の形の台帳のヘッダの欄（表の見出しより上）を読む。見出しの文字で欄を探し、同じ側（発注元の列・開発側の列）の右のセルを値とする。
    人の欄（5 行）は、見出しの無い次の行も同じ欄の値として続けて読む。側の境目は開発側の欄の始まりの列（無ければ分けない）。"""
    new = ("target", "version", "verdict")   # 今の形だけにある欄
    names = {_key(lb): k for k, lb, _, _, _ in [*HEAD_FIELDS, *LEGACY_HEAD] if k not in new}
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
REQUIRED = {**dict.fromkeys(FULL_SHAPES, ("no", "round", "where", "category", "severity", "what", "by", "status")),
            SHAPE_1221: ("no", "where", "what", "by", "status"), SHAPE_19: ("no", "where", "what", "by", "status")}
PEOPLE_KEYS = ("by", "handler", "answerer")          # answerer は 19 列の形の台帳だけ
LIST_KEYS = {"kind": "review_kind", "status": "review_status", "severity": "review_severity", "spread": "review_spread",
             "category": "review_category", "policy": "review_policy", "cause": "review_cause"}
LOG_LIST_KEYS = {"rtype": "review_type", "form": "review_form", "work": "review_work"}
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
        self._stored: dict[tuple[str, bool], tuple[dict | None, dict | None]] = {}

    def stored(self, did: str, internal: bool) -> tuple[dict | None, dict | None]:
        """取り込み済みの台帳（最新, 途中で移した成果物の前の形）。無ければ None。何も書いていない台帳は無いのと同じ。"""
        if (did, internal) not in self._stored:
            got: list[dict | None] = [None, None]
            for p in DP.review_ledgers(self.root / DP.OUT, internal):
                m = re.search(r"レビュー指摘表_(?:社内_)?" + LEDGER_RE.pattern, p.name)
                if m and m.group(1) == did:
                    pr = parse(p)
                    got[DP.is_review_past(p)] = None if pr["error"] or _unwritten(pr) else pr
            self._stored[did, internal] = (got[0], got[1])
        return self._stored[did, internal]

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


def _check_top(parsed: dict, rows: list[dict], names: set[str], add) -> None:
    """今の形の上の欄の確認: 人と工数の対・版・レビュー日・結論、客先と社内の取り違え。"""
    fields, at, log = parsed["fields"], parsed["field_rows"], parsed["log"]
    live = [r for r in rows if _s(r.get("what"))]
    for x in log:
        n, who, h, lb = x["_row"], x["person"], _s(x["hours"]), HF[x["_block"]][0]
        if h and not who:
            add("error", "RV3", f"工数（{h} 時間）の右に名前が無い（誰の工数か分からないので足せない）", n, lb)
        if not h:
            add("warn", "RV3", f"{who} の工数が空き（かけた時間を名前の左に書く）", n, HOURS_LABEL)
        elif not re.fullmatch(r"\d+(\.\d+)?", h):
            add("error", "RV10", f"時間でない: {h}", n, HOURS_LABEL)
        if who and who not in names:
            add("warn", "RV7", _person_msg(who), n, lb)
    if live or log or any(_s(fields.get(k)) for k in ("reviewed", "completed", "verdict")):
        if not fields["reviewers"]:
            add("warn", "RV3", "レビュー者が空き（誰がレビューしたかと工数が残らない）", at.get("reviewers"), HF["reviewers"][0])
        for k in ("version", "reviewed"):
            if k in at and not _s(fields.get(k)):
                add("warn", "RV3", f"{HF[k][0]}が空き", at[k], HF[k][0])
    word = _s(fields.get("verdict"))
    if word and word not in VERDICTS:
        add("warn", "RV10", f"一覧に無い値: {word}（選べる値: {'・'.join(VERDICTS)}）", at["verdict"], HF["verdict"][0])
    if word == VERDICTS[1] and any(_s(r.get("status")) not in CLOSED and not _s(r.get("due")) for r in live):
        add("warn", "RV3", f"{word}なのに、残した指摘に対応期限が無い（いつまでに直すかが条件になる）", at["verdict"], HF["verdict"][0])
    if word == VERDICTS[0] and not live and not _s(fields.get("completed")):
        add("warn", "RV4", "指摘が 0 件で合格なのに完了日が無い", at.get("completed"), HF["completed"][0])
    # 内部レビューの指摘が客先と回す台帳に（客先のレビューが社内の台帳に）紛れていないか。人の側は「関係者」のシートで分かる
    wrong = CUSTOMER if parsed["internal"] else VENDOR
    book, move = (("社内の台帳", f"客先と行うレビューは客先と回す台帳（{DP.REVIEW_PREFIX}…）に書く") if parsed["internal"]
                  else ("客先と回す台帳", f"内部レビューは社内の台帳（{DP.REVIEW_INNER_PREFIX}…）に移す"))
    for n, who, lb in [*((x["_row"], x["person"], HF["reviewers"][0]) for x in log if x["_block"] == "reviewers"),
                       *((r["_row"], _s(r.get("by")), label("by")) for r in live)]:
        if parsed["sides"].get(who) == wrong:
            add("error", "RV16", f"{book}のレビュー者に{wrong}の人がいる: {who}（{move}。側が違うなら「{PEOPLE_SHEET}」のシートを直す）", n, lb)


def _finding_name(r: dict) -> str:
    return (f"{_round(r.get('round'))} 回目 " if _round(r.get("round")) else "") + f"No {_s(r.get('no')) or '（空き）'}"


def _hours_by(log: list[dict]) -> dict[tuple[str, str], float]:
    """工数の行の {(人, 作業): 時間の合計}。"""
    out: dict[tuple[str, str], float] = {}
    for x in log:
        k = (_s(x.get("person")), _s(x.get("work")))
        out[k] = out.get(k, 0) + _num(x.get("hours"))
    return out


def _sum_text(old: dict, new: dict) -> str:
    """移した成果物の人ごとの時間の内訳（情シス（レビュー）2＋0.5＝2.5 時間）。"""
    return "・".join(f"{who}（{work}）{old.get((who, work), 0):g}＋{new.get((who, work), 0):g}＝{old.get((who, work), 0) + new.get((who, work), 0):g} 時間"
                    for who, work in dict.fromkeys([*old, *new])) or "工数の行は無い"


def _check_kept(parsed: dict, rows: list[dict], prev: dict | None, past: dict | None, add) -> dict | None:
    """取り込み済みの台帳（prev）にある、人の書いた値が、置いた台帳で消えないかを確かめる（RV17）。
    返す: 今の形の台帳と合わせて数える、前の形の台帳（無ければ None）。"""
    now = parsed["shape"] == NEW_SHAPE
    if prev is None:
        return past if now else None
    live = [r for r in rows if _s(r.get("what"))]
    if prev["shape"] == NEW_SHAPE and not now:
        add("error", "RV17", "この成果物は、もう今の形の台帳を取り込んでいる（前の形の台帳に戻すと、今の形の台帳に書いた値が消える）")
        return None
    moved = now and prev["shape"] != NEW_SHAPE
    if moved:
        past = prev
    key = lambda r: (_round(r.get("round")), _s(r.get("no")))   # noqa: E731
    old = [r for r in (past or {}).get("rows") or [] if _s(r.get("what"))] if now else []
    heads = {key(r): r for r in old if _s(r.get("no"))}
    for r in live:
        if key(r) in heads and _copied(heads[key(r)], [r]) is None:
            add("error", "RV17", f"{_finding_name(r)} が、前の形の台帳の別の指摘と同じ番号になっている（新しい台帳の指摘は次の回の番号で書く。"
                                 "前の台帳の指摘の続きなら、指摘内容の文を変えずに書き写す）", r["_row"], label("no"))
    if moved:
        return past
    have, words = {key(r) for r in live if _s(r.get("no"))}, {_s(r.get("what")) for r in live}
    lost = [_finding_name(r) for r in prev["rows"] if _s(r.get("what")) and key(r) not in have and _s(r.get("what")) not in words]
    if lost:
        add("error", "RV17", f"取り込み済みの指摘が無い: {'・'.join(lost)}（同じ成果物のレビューは同じ台帳に続ける。要らない指摘は消さずに、状態を「対応しない」にする）")
    new = _hours_by(parsed["log"])
    for (who, work), h in _hours_by(prev["log"]).items():
        if new.get((who, work), 0) < h - 1e-9:
            add("warn", "RV17", f"{who} の工数（{work}）が、前に取り込んだ {h:g} 時間より少ない（{new.get((who, work), 0):g} 時間）。"
                                "工数は全部の回の合計を書く。取り込むと WBS もこの時間になる")
    return past if now else None


def _check_log(log: list[dict], did: str, names: set[str], ctx: Context, add) -> None:
    """2026-12-24 の形の「レビューの記録」の行の確認。"""
    where, lb = f"{LOG_SHEET}の", LOG_COLS
    for x in log:
        n = x["_row"]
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
        if parsed["head_missing"]:   # 工数や結論を黙って落とさない
            add("error", "RV2", "上の欄が見つからない（見出しを変えたか消した）: " + "・".join(parsed["head_missing"]))
    else:
        add("warn", "RV2", f"前の形の台帳（{shape}）。読んで取り込める"
            + ("。" if shape == SHAPE_1224 else "が、無い欄（回・区分・原因・工数の記録 など）は「分からない」と数える。")
            + "回している途中の成果物は、終わるまでこの台帳で続けてよい。新しい雛形は、まだレビューを始めていない成果物から使う")
        if shape == SHAPE_1224 and not parsed["log"] and parsed["rows"]:
            add("warn", "RV2", f"「{LOG_SHEET}」が空き（回・種類・人が無いと、内部で取れた割合と回の結論が出ない）")
        if crit:
            add("error", "RV2", "集計に要る列が無い: " + "・".join(crit))
    if parsed["extra"]:
        add("warn", "RV2", "雛形に無い列がある（客先が足した列。集計・取込では読まない。要るなら雛形に足す）: " + "・".join(parsed["extra"]))
    if crit:
        return info, out
    rows = [r for r in parsed["rows"] if any(r.get(k) not in (None, "") for k in ("no", "what", "where", "kind", "status"))]
    info["rows"] = rows
    prev, past = ctx.stored(did, parsed["internal"])
    past = _check_kept(parsed, rows, prev, past, add)
    whole = joined(past, info)   # 途中で移した成果物は、前の形の台帳と合わせて判定・集計・WBS に渡す
    # 取り込み済みの台帳の値（WBS に足す工数は、これとの差）
    kept = None if prev is None else joined(ctx.stored(did, parsed["internal"])[1], prev)
    more = {"moved": past is not None and past is prev, "before": kept, "first": whole["parts"][1][0]["first"] if whole.get("parts") else 0}
    if whole.get("parts"):
        add("warn", "RV17", "前の形の台帳と合わせて数える（前の形の台帳の分＋この台帳の分）: "
                            f"{_sum_text(_hours_by(past['log']), _hours_by(parsed['log']))}。この台帳の工数には、移した後の分だけを書く（前の回との合計を書くと二重になる）")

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
    if shape == NEW_SHAPE:
        _check_top(parsed, rows, names, add)
    else:
        _check_log(log, did, names, ctx, add)
    live = [r for r in rows if _s(r.get("what"))]
    open_rows = [r for r in live if _s(r.get("status")) not in CLOSED]
    if frow and "completed" in frow:
        if live and not open_rows and _date(fields.get("completed")) is None:
            add("warn", "RV4", "全部の指摘を閉じたのに完了日が無い（発注元が確かめた日を入れる）", frow.get("completed"), lab("completed"))
        if open_rows and _date(fields.get("completed")) is not None:
            add("warn", "RV4", f"完了日が入っているのに、閉じていない指摘が {len(open_rows)} 件ある", frow.get("completed"), lab("completed"))
        elif _date(fields.get("completed")) is not None and shape in FULL_SHAPES:
            bad = [name for name, ok, _ in RM.completion(whole, ctx.analysis, did, ctx.today)[1] if ok is False]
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
            elif shape == SHAPE_1224 and log and _round(r.get("round")) not in logged:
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
    if shape == SHAPE_1224 and verdicts is None:
        add("warn", "RV2", f"「{CONCL_SHEET}」のシートが無い（回の結論が分からない）")
    for no, v in sorted((verdicts or {}).items()) if shape != NEW_SHAPE else ():
        n, where, lb = v["_row"], f"{CONCL_SHEET}の", CONCL_COLS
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
    if shape == SHAPE_1224:   # 社内と客先の指摘の振り分け（今の形は _check_top が人の側で見る）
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
        add("warn", "RV14", "重要度「高」の指摘が、直した後の確認日が無いまま完了になっている" if shape == NEW_SHAPE
            else "重要度「高」の指摘が、次の回の再レビューの記録が無いまま完了になっている", r["_row"], lab("status"))
    for no, ns in nos.items():
        if len(ns) > 1:
            add("warn", "RV9", f"No {no} が重なっている（{len(ns)} 行: Excel の {'・'.join(map(str, ns))} 行目）", ns[1], lab("no"))
    return {**whole, **more}, out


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
    指摘が無い台帳は、レビュー日・完了日・結論がそろっているときだけ客先レビューの完了の案を出す（指摘が 0 件だったと分かる）。
    そろっていなければ日付の案を出さない（レビューがまだか、指摘が無かったかを区別できない）。"""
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
    elif fields and _s(fields.get("verdict")) and (start := _date(fields.get("reviewed"))) and (end := _date(fields.get("completed"))):
        out[WBS_REVIEW] = {"actual_start": start, "actual_end": max(start, end)}
    for step, hours in wbs_hours(log or []).items():
        out.setdefault(step, {})["actual_hours"] = hours
    return out


def _step_name(x) -> str:
    return _s(x.get("step") or x.get("name")) if isinstance(x, dict) else _s(x)


def _hours_text(v: list) -> str:
    return "・".join(f"{x.get('round')} 回目 {x.get('who')} {x.get('hours')} 時間" for x in v)


def _hour_key(rows: list[dict]) -> list[tuple[str, float]]:
    return sorted((_s(x.get("round")), round(_num(x.get("hours")), 2)) for x in rows)


def _hour_sum(rows: list[dict]) -> float:
    return round(sum(_num(x.get("hours")) for x in rows), 2)


def _new_hours(have: list[dict], want: list[dict], put: dict[str, list[dict]]) -> tuple[list[dict], dict, list[dict]]:
    """1 つの作業の工数を、台帳の今の合計に合わせる。have は WBS の行、want は台帳の行、put は前の取込で道具が入れた {人: 行}。
    人ごとに、WBS の値が道具の入れた値のままなら台帳の行で置き換え、人が直していれば（違っていれば）変えない。足し算はしない。
    返す: (WBS の新しい行, 道具の値として控える {人: 行}, 人の値を残した [{who, now, new}])。"""
    out, note, kept = list(have), {}, []
    for who in dict.fromkeys([_s(x["who"]) for x in want] + list(put)):
        now = [x for x in have if _s(x.get("who")) == who]
        new = [x for x in want if _s(x["who"]) == who]
        if now and (_hour_sum(now) == _hour_sum(new)):
            note[who] = now   # もう合っている（人が先に直していても、食い違いは無い）
        elif now and _hour_key(now) != _hour_key(put.get(who, [])):
            kept.append({"who": who, "now": now, "new": new})
        else:   # 道具が入れた値のままか、欄が空き
            at = next((k for k, x in enumerate(out) if _s(x.get("who")) == who), len(out))
            rest = [x for x in out if _s(x.get("who")) != who]
            out = rest[:at] + new + rest[at:]
            note[who] = new
    return out, note, kept


def wbs_changes(plan: dict, idx: list[int], prop: dict[str, dict],
                put: dict[str, dict[str, list[dict]]] | None = None) -> tuple[dict[int, dict], list[dict], dict]:
    """WBS の行に当てる直し。返す: ({行の番号: 直した行}, 一覧 [{row, task, step, field, now, new, act}], 道具が入れた工数の控え {(作業, 人): 行})。
    人が書いた値（実績・状況）がある欄は書かない（act = 残す）。工数は人ごとに、道具が前に入れた値（put。{作業: {人: 行}}）のままなら
    台帳の今の値で置き換え、人が直していれば上書きも足し算もしない（何度取り込んでも同じ結果になる）。
    状況が案と違う作業は、その作業の日付と状況を書かない（食い違いを足さない）。"""
    import copy
    wbs = plan.get("wbs") or {}
    default = [x for x in (wbs.get("steps") or ["作成", WBS_INNER, WBS_INNER_FIX, WBS_REVIEW, WBS_FIX])]
    new_items: dict[int, dict] = {}
    log: list[dict] = []
    note: dict[tuple[str, str], list[dict]] = {}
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
            if "actual_hours" in want:
                have = [x for x in cur.get("actual_hours") or [] if isinstance(x, dict)]
                rows, mine, kept = _new_hours(have, want["actual_hours"], (put or {}).get(name) or {})
                note.update({(name, who): v for who, v in mine.items()})
                log += [{**base, "field": "actual_hours", "now": _hours_text(k["now"]), "new": _hours_text(k["new"]) or "（空）",
                         "act": "残す（人の値）", "kept": k} for k in kept]
                if rows != have:
                    fills["actual_hours"] = rows
                    log.append({**base, "field": "actual_hours", "now": _hours_text([x for x in have if x not in rows]) or "（空）",
                                "new": _hours_text([x for x in rows if x not in have]) or "（空）", "act": "書く"})
            if fills:
                steps[j] = {**cur, **fills}
                if not steps[j].get("actual_hours", True):
                    del steps[j]["actual_hours"]
                changed = True
        if changed:
            new_items[i] = {**it, "steps": steps}
    return new_items, log, note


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
    wbs_put: dict[tuple[str, str, str], list[dict]] = {}   # 道具が WBS に入れた工数の控え（社内の記録に残す）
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
            if len(idx) > 1:   # 章・機能ごとの行: どの行の客先レビューかを台帳から決められないので書かない（影響のある所だけ。オーナー 2026-12-20）
                tasks = [_s(plan_now["wbs"]["items"][k].get("task")) for k in idx]
                for name, want in prop.items():
                    new = "・".join(_hours_text(v) if f == "actual_hours" else str(v) for f, v in want.items())
                    wbs_log.append({"doc": i["doc"].get("name"), "row": None, "task": "・".join(tasks), "step": name, "field": "・".join(want),
                                    "now": f"この成果物の WBS の行が {len(idx)} 本（章・機能ごと）", "new": new,
                                    "act": "書かない（どの行に当たるかを台帳から決められない。人が当てる行を選んで書く）"})
                continue
            books = [i, *([inner[i["did"]]] if i["did"] in inner else [])]
            put: dict[str, dict[str, list[dict]]] = {}
            for b in books:
                mine = RM.put_hours(ctx.analysis, i["did"])
                was = wbs_hours(b["before"]["log"]) if b.get("before") else {}   # 控えの無い前の版の取込は、取り込み済みの台帳の値を入れたと見る
                kind = INTERNAL_TYPE if b["internal"] else CUSTOMER_TYPE
                for step in dict.fromkeys(s_ for (k, _), s_ in HOUR_STEPS.items() if k == kind):
                    people = {}
                    for x in was.get(step) or []:
                        people.setdefault(x["who"], []).append(x)
                    put[step] = {**people, **mine.get(step, {})}
                    if put[step]:
                        prop.setdefault(step, {}).setdefault("actual_hours", [])
            if not prop:
                continue
            items, log, note = wbs_changes(plan_now, idx, prop, put)
            first = {s_: b["first"] if b.get("first") else (1 if b["shape"] == NEW_SHAPE else 10**6) for b in books
                     for (k, _), s_ in HOUR_STEPS.items() if k == (INTERNAL_TYPE if b["internal"] else CUSTOMER_TYPE)}
            for (step, who), rows in note.items():
                wbs_put[i["did"], step, who] = [
                    {"doc": i["did"], "step": step, "who": who, "ledger": "今の形" if (_round(x.get("round")) or 1) >= first.get(step, 1) else "前の形",
                     "round": x.get("round"), "hours": x.get("hours")} for x in rows]
            for x in log:
                if x.get("kept"):
                    k = x["kept"]
                    a, z = _hour_sum(k["now"]), _hour_sum(k["new"])
                    b = next((b for b in books if (INTERNAL_TYPE if b["internal"] else CUSTOMER_TYPE, x["step"]) in {(kd, s_) for (kd, _), s_ in HOUR_STEPS.items()}), i)
                    finds.append({"level": "warn", "code": "RV18", "file": b["path"].name, "row": None, "col": None,
                                  "msg": f"WBS の「{x['step']}」の {k['who']} の工数 {a:g} 時間は、人が書いた値なので変えない。台帳の合計は {z:g} 時間（差 {z - a:+g} 時間）。"
                                         "台帳に合わせるなら、WBS のその時間を消して取り込み直す"})
            for x in log:
                x["doc"] = i["doc"].get("name")
            wbs_items.update(items)
            wbs_log += log
    quality = []
    for i in client + [x for x in inner.values() if x["did"] not in {c["did"] for c in client}]:
        other = None if i["internal"] else inner.get(i["did"])
        verdict, conds = ("客先の台帳が無い", []) if i["internal"] else RM.completion(i, ctx.analysis, i["did"], ctx.today)
        overdue = [] if i["internal"] else [_s(r.get("no")) for r in RM.overdue_conditional(i, ctx.today)]
        quality.append({"doc": i["doc"].get("name"), "did": i["did"], "verdict": verdict, "conditions": conds, "overdue": overdue,
                        **RM.metrics(i, ctx.criteria, ctx.today, inner=other)})
    return {"files": [str(f) for f in files], "ok": [str(i["path"]) for i in ok], "blocked": sorted(blocked), "findings": finds,
            "summary": summary, "wbs_items": wbs_items, "wbs_log": wbs_log, "plan_rel": ctx.plan_rel, "fixes": fix_list(ok, ctx),
            "quality": quality, "gaps": RM.gaps(ctx.analysis, ok), "provisional": sorted(ctx.provisional),
            "_infos": ok, "_ctx": ctx, "_wbs_put": wbs_put}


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


def _ratio(v) -> str:
    return "—" if v is None else f"{v:.2f}"


def quality_md(p: dict) -> list[str]:
    """完了の判定と品質の指標、社内の記録の空き（取込の案の節）。"""
    import review_metrics as RM
    out = ["", "## 完了の判定と品質の指標（基準値は PJ 計画書の品質管理。決めていない値は仮）", ""]
    if not p.get("quality"):
        return out + ["無い"]
    out += [f"| 成果物 | 完了の判定 | 満たしていない条件 | レビュー（時間） | {PER_HOUR} | 重要度「高」 | 内部で取れた割合 | 打つ手 |",
            "|---|---|---|---|---|---|---|---|"]
    for q in p["quality"]:
        bad = "<br>".join(f"{name}（{why}）" for name, ok, why in q["conditions"] if ok is not True) or "—"
        out.append(f"| {q['doc']}（{q['did']}） | {q['verdict']} | {bad} | {'—' if q['review_h'] is None else format(q['review_h'], 'g')} | "
                   f"{_ratio(q['efficiency'])} | {'—' if q['high'] is None else q['high']} | {_ratio(q['internal_ratio'])} | "
                   f"{'<br>'.join(q['actions']) or '—'} |")
    if p.get("provisional"):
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
    """取込: 台帳を文書のフォルダの _レビュー/ に置く（同じ成果物の前の台帳と入れ替え。途中で新しい形へ移したときは、
    前の形の台帳も「_前の形」を付けて残す）・社内の記録と集計を作り直す・WBS の狙った行を書く・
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
            name = DP.review_inner_name(i["doc"]) if i["internal"] else file_name(i["doc"])
            if old is not None:
                gone.append(old.name)
                if i["moved"]:   # 途中で新しい形へ移した: 前の形の台帳は名前を変えて残し、合わせて数える
                    kept = DP.review_past_name(name)
                    old.replace(stage / kept)
                    new[kept] = root / DP.OUT / DP.review_dir(i["doc"]) / kept
                else:
                    old.unlink()
            shutil.copy2(i["path"], stage / name)
            new[name] = root / DP.OUT / DP.review_dir(i["doc"]) / name
        analysis, added = RM.analysis_text(root, p["_infos"], p["_wbs_put"]) if p["_infos"] else (None, 0)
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
