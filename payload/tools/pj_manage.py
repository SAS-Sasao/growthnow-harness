#!/usr/bin/env python3
"""pj_manage — PJ 計画書の「PJ の目標と達成基準」と「PJ の運営」の節を、文と表の並びにする。

原本は docs/01-requirements/04-plan/plan.yaml の 2 つの節（形は req-docs の schemas.md「PJ の目標と運営」）:
  project_goals  受託側（開発側）の PJ の目標と達成基準。納期・範囲・品質・費用（＋案件で足す観点）ごとに、
                 目標・達成の基準・測り方・測る時。客先の業務の目的（purpose。RFP の写し）とは別に持つ
  management     PJ 全体の運営。品質管理・障害管理・エスカレーション・運用保守・変更管理・
                 コミュニケーション・構成管理・文書管理の 8 つ（第 4 部）。課題管理（issues）・リスク管理（risks）は第 2 部
                 「課題とリスク」に出す（一覧は台帳の Excel。オーナー指摘 98。2026-12-20）

人が読む面（PJ 計画書の HTML・PowerPoint）には項目名（YAML の名前）を出さない。各節は「文（方針）＋表」で組む。
エスカレーションと文書管理の流れは図（HTML は tools/diagrams.py の escalation・doc_review、PowerPoint は図形）。

記載事項の網羅は templates/checklists/pj-management.yaml（PJ 運営の記載事項）。各項目の key が原本のどこに書くかを持ち、
spec_check の O2 が空の項目を見る（tools/render_slides.py の網羅の検査はスライドの covers で見る）。

使い方（手元で中身を見る）:
  python tools/pj_manage.py --root .           # 節ごとの文と表を Markdown で出す
  python tools/pj_manage.py --root . --check   # spec_check の O1・O2 と同じ検査だけ
"""
from __future__ import annotations

import argparse
import pathlib
import sys

import yaml

PLAN = "docs/01-requirements/04-plan/plan.yaml"
CHECKLIST = "templates/checklists/pj-management.yaml"
GOAL_ASPECTS = ("納期", "範囲", "品質", "費用")   # これが欠けると O1 の警告（案件で「体制」「安全」などを足してよい）
GOAL_COLS = [("aspect", "観点"), ("goal", "目標"), ("criteria", "達成の基準"), ("measure", "測り方"), ("when", "測る時"),
             ("basis", "根拠")]
GOAL_REQUIRED = ("aspect", "goal", "criteria", "measure")

# 文書管理の既定（案件で名前・置き場所を変えられる。plan.yaml の management.documents）
DEFAULT_FOLDERS = {"requesting": "01.レビュー依頼中", "addressed": "02.レビュー指摘対応済", "done": "03.レビュー完了"}
FOLDER_MEANING = {"requesting": "作成者が置き、レビューを依頼している", "addressed": "指摘を直した（レビューアの確かめ待ち）",
                  "done": "レビューが済んだ（この版が正）"}
DEFAULT_ROLES = {"author": "作成者", "reviewer": "レビューア"}
# 品質管理の節の注記。客先のレビュー指摘表（DOC-P15）の扱いは節「客先レビューの指摘」が書くので、ここではその節を指すだけ（2026-12-20 親の決め）
QUALITY_FINDINGS_NOTE = "客先の指摘の扱いは節「客先レビューの指摘」による"
DEFAULT_VERSIONING = ("レビュー完了の後に中身を変えるときは、版数を上げて改版履歴（いつ・誰が・何を・なぜ）に書き、"
                      "「{requesting}」に置いて再びレビューを依頼する。誤字だけの直しも版数を上げる")

# 節: (キー, 見出し, 何を言いたいか・どう読むか, [文の項目], [表の項目])
#   文の項目: (キー, 小見出し or None)。表の項目: (キー, 小見出し, [(列のキー, 列名)])
SECTIONS: list[dict] = [
    {"key": "quality", "title": "品質管理",
     "read": "何をもって品質が足りるとするかと、成果物をどうレビューするかを決める。表の判定の基準を、フェーズゲート（要件・設計・受入の承認）で確かめる",
     "texts": [("policy", None)],
     "tables": [("goals", "品質の目標と判定の基準", [("item", "指標"), ("target", "目標"), ("measure", "測り方"), ("judge", "判定の基準"), ("when", "いつ")]),
                ("reviews", "レビューの仕方", [("target", "対象"), ("how", "やり方"), ("who", "誰が"), ("when", "いつ"), ("record", "記録")]),
                ("standards", "開発と運用保守の標準", [("target", "対象"), ("standard", "標準・規約"), ("where", "置き場所")]),
                ("_criteria", "レビューの指標と基準値", [("_item", "指標"), ("_text", "出し方"), ("_value", "基準値"), ("_state", "状況"), ("_act", "超えた（下回った）ときに打つ手")])]},
    {"key": "incident", "title": "障害管理",
     "read": "障害を見つけてから閉じるまでの段と、重要度ごとの報告の期限を決める。重要度の表の上の行ほど早く、上の人へ知らせる",
     "texts": [("policy", None), ("tool", "起票の場所")],
     "tables": [("flow", "起票から完了まで", [("step", "段"), ("who", "誰が"), ("what", "すること"), ("within", "期限")]),
                ("severity", "重要度と報告の期限", [("level", "重要度"), ("definition", "当てはまるもの"), ("report", "報告の期限"),
                                                ("to", "報告する先"), ("target", "直す目安")])]},
    {"key": "escalation", "title": "エスカレーション",
     "read": "担当の中で決められないことを、誰から誰へ、どの基準で、どれだけの時間のうちに上げるかを決める。図は体制図と同じ並び（左に発注元・右に開発側、上ほど決める人）に、上げる道を番号つきの矢印で重ねたもの。番号は下の表の段",
     "texts": [("policy", None)],
     "tables": [("levels", "上げる段", [("_no", "段"), ("from", "誰から"), ("to", "誰へ"), ("when", "判断の基準"), ("within", "上げるまでの時間")])],
     "figure": "escalation"},
    {"key": "operations", "title": "運用保守",
     "read": "稼働の後に誰が何を受け持ち、問い合わせをどこで受け、保守で何をして何をしないかを決める。開発の体制からの引き継ぎも書く",
     "texts": [("policy", None)],
     "tables": [("team", "稼働後の体制", [("role", "役割"), ("who", "誰"), ("duty", "役目"), ("period", "期間")]),
                ("contact", "問い合わせの窓口", [("name", "窓口"), ("who", "誰"), ("hours", "受付の時間"), ("means", "手段")]),
                ("_scope", "保守の範囲と対象外", [("_kind", "区分"), ("_text", "内容")]),
                ("handover", "引き継ぎ", [("what", "何を"), ("from", "誰から"), ("to", "誰へ"), ("when", "いつ")])]},
    {"key": "issue_change", "title": "変更管理",   # 課題の管理は第 2 部「課題とリスク」の課題管理へ移した（オーナー指摘 98。2026-12-20）
     "read": "範囲・日程・費用を変える依頼を、どの台帳に起こし、誰がどの会議体で判断し、契約でどう扱うかを決める。"
             "個々の変更はこの計画書に載せず、変更管理台帳で管理する。図は依頼から反映までの流れ。課題の管理は「課題とリスク」の章",
     "texts": [("policy", None), ("review", "見直し")],
     "tables": [("_mledger", "台帳", [("_item", "項目"), ("_text", "内容")]),
                ("flow", "依頼から反映まで", [("_no", "順"), ("step", "段"), ("who", "誰が"), ("what", "すること"), ("place", "連携の場"), ("within", "期限")]),
                ("deciders", "判断者と会議体", [("size", "変更の大きさ"), ("who", "判断する人"), ("meeting", "会議体")]),
                ("contract", "契約の扱い", [("case", "場合"), ("handling", "扱い")])],
     "figure": "change_flow"},
    {"key": "communication", "title": "コミュニケーション",
     "read": "会議体の外で、何を誰へどの手段で伝えるかを決める。決める場は会議体（体制と会議体の章）で、ここは連絡と報告の道筋",
     "texts": [("policy", None)],
     "tables": [("channels", "連絡と報告", [("what", "何を"), ("means", "手段"), ("to", "誰へ"), ("when", "いつ")])]},
    {"key": "configuration", "title": "構成管理",
     "read": "原本・コード・文書・環境の正をどこに置き、版をどう付けるかを決める。表の置き場所に無いものは正としない",
     "texts": [("policy", None), ("versioning", "版の付け方")],
     "tables": [("items", "管理する対象と置き場所", [("target", "対象"), ("where", "置き場所"), ("how", "管理の仕方"), ("who", "誰が")])]},
    {"key": "documents", "title": "文書管理",
     "read": "レビューの依頼をどこで投げ、文書をどのフォルダで回すかを決める。フォルダの名前で、文書がいまどの段にあるかが分かる",
     "texts": [("policy", None)],
     "tables": [("_place", "レビューの依頼の場所", [("_item", "項目"), ("_text", "内容")]),
                ("_folders", "フォルダ", [("_name", "フォルダ"), ("_text", "意味")]),
                ("_flow", "レビューの流れ", [("_no", "順"), ("_who", "誰が"), ("_text", "すること"), ("_folder", "置く先")])],
     "figure": "doc_review"},
    # 客先レビューの指摘: 個々の指摘は成果物ごとのレビュー指摘表（Excel。DOC-P15。tools/review_sheet.py）で管理し、計画書には管理の仕方だけを
    # 書く（課題管理と同じ書き方。オーナー指摘 111。2026-12-20）。原本 plan.yaml の management.findings に書いた項目が既定を上書きする
    {"key": "findings", "title": "客先レビューの指摘",
     "read": "成果物の客先レビューで出た指摘を、どの台帳で、誰が起こし、どう回答・修正し、客先がどう確かめて閉じるかを決める。"
             "個々の指摘はこの計画書に載せず、成果物ごとのレビュー指摘表で管理する。図は起票から完了までの流れ",
     "texts": [("policy", None), ("wbs", "WBS とのつながり"), ("review", "見直し")],
     "tables": [("_mledger", "台帳", [("_item", "項目"), ("_text", "内容")]),
                ("flow", "起票から完了まで", [("_no", "順"), ("step", "段"), ("who", "誰が"), ("what", "すること"), ("place", "連携の場"), ("within", "期限")]),
                ("_categories", "指摘の区分と扱い", [("_item", "区分"), ("_text", "当てはまるもの"), ("_act", "扱い")]),
                ("_severities", "指摘の重要度", [("_item", "重要度"), ("_text", "当てはまるもの"), ("_act", "扱い")]),
                ("done", "完了の条件", [("state", "状態"), ("condition", "何をもって"), ("who", "誰が確かめる")])],
     "figure": "review_flow"},
]
# 第 2 部「課題とリスク」: 個々の課題・リスクは台帳（Excel）で管理し、計画書には管理の仕方だけを書く（オーナー指摘 98。2026-12-20）。
# 台帳は発注元とのやり取り（起票の受け付け・状況の共有・完了の確認）にも使う。原本 plan.yaml の management.issues・management.risks
# に書いた項目が既定（ISSUE_DEFAULT・RISK_DEFAULT）を上書きする
SECTIONS += [
    {"key": "issues", "title": "課題管理", "group": "issue_risk",
     "read": "課題（いま起きていて、手を打つこと）を、どの台帳で、誰がいつ起こし、どこで誰に連携し、何をもって完了とするかを決める。"
             "個々の課題はこの計画書に載せず、台帳で管理する。図は起票から完了までの流れ",
     "texts": [("policy", None), ("review", "見直し")],
     "tables": [("_mledger", "台帳", [("_item", "項目"), ("_text", "内容")]),
                ("flow", "起票から完了まで", [("_no", "順"), ("step", "段"), ("who", "誰が"), ("what", "すること"), ("place", "連携の場"), ("within", "期限")]),
                ("done", "完了の条件", [("state", "状態"), ("condition", "何をもって"), ("who", "誰が確かめる")])],
     "figure": "issue_flow"},
    {"key": "risks", "title": "リスク管理", "group": "issue_risk",
     "read": "リスク（まだ起きていないが、起きると PJ に影響すること）を、識別 → 評価（影響度 × 発生確率）→ 対応の方針 → 監視 の順に扱う。"
             "どの台帳で、どこで誰に連携し、何をもって完了（クローズ）とするかを決める。個々のリスクはこの計画書に載せず、台帳で管理する",
     "texts": [("policy", None), ("assess", "評価の仕方"), ("review", "見直し")],
     "tables": [("_mledger", "台帳", [("_item", "項目"), ("_text", "内容")]),
                ("flow", "識別から監視まで", [("_no", "順"), ("step", "段"), ("who", "誰が"), ("what", "すること"), ("place", "連携の場"), ("within", "期限")]),
                ("responses", "対応の方針", [("name", "方針"), ("meaning", "すること")]),
                ("done", "完了（クローズ）の条件", [("state", "状態"), ("condition", "何をもって"), ("who", "誰が確かめる")])],
     "figure": "risk_flow"},
]
SECTION_KEYS = [s["key"] for s in SECTIONS]
GROUPS = {None: [s["key"] for s in SECTIONS if not s.get("group")], "issue_risk": ["issues", "risks"]}

# 台帳の既定。名前と文書は管理簿の Excel（デジタル庁の様式。DOC-P12-DS・DOC-P13-DS）。状態は台帳の対応状況の選択肢（docs/lists.yaml の risk_status）
LEDGERS = {"issues": ("課題管理簿（Excel）", "DOC-P12-DS"), "risks": ("リスク管理簿（Excel）", "DOC-P13-DS"),
           "issue_change": ("変更管理台帳（Excel）", "DOC-P18"),
           "findings": ("レビュー指摘表（Excel）", "DOC-P15")}
STATES = ("未着手", "対応中", "完了", "取り下げ")
# レビュー指摘表の状態（tools/review_sheet.py の STATUSES と同じ。閉じた状態は 完了・対応しない）
FINDING_STATES = ("未着手", "対応中", "回答済", "確認待ち", "再指摘", "完了", "対応しない")
# review_sheet.COLS の見出し（表）と HEAD_FIELDS の見出し（表の上のヘッダの欄）。管理の台帳の設計 2026-12-24
FINDING_COLUMNS = ["No", "回", "指摘箇所", "区分", "重要度", "指摘内容", "レビュー者", "起票日", "対応方針", "対応内容", "原因", "反映した版",
                   "横展開", "横展開先", "対応者", "対応期限", "回答日", "状態", "確認日"]
FINDING_HEADER = ["レビュー者（発注元）", "起票日", "レビュー日", "完了日", "指摘対応者（開発側）"]
FIXED_LEDGERS = ("issue_change", "findings")   # 列が生成器で決まる台帳。原本に書いた列より生成器の列が勝つ


def _meeting(plan: dict, pat: str, default: str) -> str:
    import re
    for m in _rows(plan.get("meetings")):
        if re.search(pat, _s(m.get("name"))):
            return _s(m.get("name"))
    return default


def mgmt_default(skey: str, plan: dict) -> dict:
    """課題管理・リスク管理の既定。会議体の名前と置き場所は原本（plan.yaml の meetings・management.documents.place）から取る。"""
    reg = _meeting(plan, "定例", "定例の会議")
    steer = _meeting(plan, "ステアリング", "ステアリング会議")
    docs = ((plan.get("management") or {}).get("documents") or {}) if isinstance(plan, dict) else {}
    place = docs.get("place") if isinstance(docs, dict) and isinstance(docs.get("place"), dict) else {}
    where = (f"{_s(place.get('name'))}（文書管理と同じ置き場所）" if _s(place.get("name")) else "共有の置き場所（文書管理と同じ）")
    name, doc = LEDGERS[skey]
    ledger = {"name": name, "doc": doc, "where": where, "owner": "開発側の PM",
              "customer": "発注元からの起票の受け付け・状況の共有・完了の確認は、この台帳で行う",
              "states": "・".join(STATES)}
    if skey == "issue_change":
        import change_log as CL   # 列は Excel と同じ（変更の一覧 ＋ 影響と承認）
        columns = [c[0] for c in CL.COLS] + [c[0] for c in CL.IMPACT_COLS[1:]]
        return {
            "policy": "合意した範囲・日程・費用を変える依頼は、全件を変更管理台帳に番号（CR）で起こし、影響を調べてから判断する。"
                      "承認の前には手を付けない",
            "review": f"{reg}で、判断の前と反映の前の変更を毎回見る。工数・日程・費用が変わる変更は{steer}で判断する",
            "ledger": {**ledger, "states": "判断の欄で表す（空きは判断の前・承認・却下・保留）。承認した変更は、反映した版を書いて終える",
                       "columns": columns,
                       "customer": "依頼の受け付け・影響の説明・判断の記録は、この台帳で発注元と共有する",
                       "intake": "レビュー指摘表の区分「要望」と、回答で範囲か費用が変わる問合せから、ハーネスが起票の案を出す"},
            "flow": [
                {"step": "起票", "who": "依頼を受けた人（開発側）", "what": "依頼の中身と理由を台帳に起こす（指摘や問合せから来たときは元を書く）",
                 "place": "台帳", "within": "受けた日のうち"},
                {"step": "影響の調査", "who": "開発側の PM と担当", "what": "影響する要件と成果物、影響の工数（人日）・日程・費用・品質への影響、基準にした版を台帳に書く",
                 "place": reg, "within": "起票から 1 週間"},
                {"step": "判断", "who": "判断者（下の表）",
                 "what": "承認・却下・保留を決め、判断者・判断日・会議体・契約の扱いを書き、受託側と発注元の責任者が承認する。契約の条件に影響するときは変更契約を締結する",
                 "place": steer, "within": "影響の調査の後の最初の会議"},
                {"step": "反映", "who": "開発側の担当", "what": "承認した変更の要件と成果物を直し、WBS と見積もりを直す", "place": reg, "within": "合意した日まで"},
                {"step": "完了", "who": "開発側の PM", "what": "直した成果物のレビューが終わったら、反映した版を書く", "place": "台帳", "within": "—"},
            ],
            "deciders": [
                {"size": "工数・日程・費用が変わらない", "who": "開発側の PM と発注の窓口", "meeting": reg},
                {"size": "工数・日程・費用のどれかが変わる", "who": "発注元の PM と開発側の PM", "meeting": steer},
            ],
            "contract": [
                {"case": "合意した範囲の中（誤りの直し・解釈の明確化）", "handling": "範囲内。追加の費用なし"},
                {"case": "範囲の追加・変更で工数が増える", "handling": "追加費用。見積もりを出し、合意してから手を付ける"},
                {"case": "範囲の削除・差し替え", "handling": "減る工数と増える工数を示し、相殺するかを協議する"},
            ],
        }
    if skey == "findings":
        return {
            "policy": f"レビューの指摘は、成果物ごとの{name}で 1 行 1 指摘で管理する。誰がいつレビューしたかは台帳の「レビューの記録」に、"
                      "回の結論（合格・条件つき合格・再レビュー）は「回の結論」に書く。客先が指摘を書き、開発側が回答して直し、客先が確かめて閉じる。"
                      "レビュー・指摘の対応・確認の工数は、発注元と開発側の両方が「レビューの記録」に書き、「集計」のシートで回ごと・所属ごと・人ごとに足す",
            "wbs": "WBS の L6「内部レビュー」「内部指摘の修正」「客先レビュー」「客先指摘の修正」の実績の工数は、台帳のレビューの記録の工数から出す（確認はレビューの作業に足す）。"
                   "客先の 2 作業の日付は台帳のレビュー日・起票日・完了日から出し、残りが 0 件で完了日を入れたら完了",
            "review": f"{reg}で、成果物ごとの台帳の残り（完了・対応しない以外）の件数と完了の条件、指摘の密度などの指標（節「品質管理」の基準値）を見る",
            # 台帳は共有の場（SharePoint 等）で発注元と回す（オーナーの決め 2026-12-20 夜）。共有の場は文書管理のレビューの依頼の場所と同じと見なす
            # 取り込みの置き場所は固定のパス（deliverables/_incoming/review/。原本に持たない）、確認は review_sheet の「台帳の確認」（night-wbs）
            "ledger": {**ledger, "where": "成果物ごとに 1 ファイル。共有の場（"
                                          + ("。".join(x for x in (_s(place.get("name")), _s(place.get("where"))) if x) or "SharePoint 等")
                                          + "）で発注元と回す",
                       "intake": "リポジトリには成果物ごとの雛形を置く。共有の場から落とした台帳を取り込みの置き場所に置くと、ハーネスが"
                                 "台帳の確認（記入の欠け・回答の遅れ・起票の漏れ・雛形との列のずれなど）と、完了の条件と指標の判定、レビュー指摘の集計をする",
                       "customer": "指摘の受け付け・回答・直しの確認は、この台帳で発注元とやり取りする",
                       "states": "・".join(FINDING_STATES), "header": FINDING_HEADER, "columns": FINDING_COLUMNS,
                       "sides": "表の見出しとヘッダの欄は、発注元（レビュー者）が書く欄と開発側（指摘対応者）が書く欄で色を分ける"},
            "flow": [
                {"step": "起票", "who": "発注元のレビューする人", "what": "成果物の台帳に指摘を書く（回・指摘箇所・区分・重要度・指摘内容・レビュー者・起票日）。"
                 "レビューの記録に実施日と人を、回の結論に結論を書く", "place": "台帳", "within": "WBS の「客先レビュー」の期間"},
                {"step": "回答・修正", "who": "開発側の担当", "what": "対応方針を決めて対応内容を書き、直す（原因と反映した版も書く）。要望は変更管理台帳に、"
                 "確認の依頼は問合せ一覧に起こして番号を対応内容に書く。状態を回答済にする",
                 "place": reg, "within": "WBS の「客先指摘の修正」の期間"},
                {"step": "客先の確認", "who": "発注元のレビューする人", "what": "回答と直しを確かめて確認日を書く。足りなければ再指摘にする（対応中に戻る）。"
                 "重要度「高」は次の回の再レビューで確かめる", "place": reg, "within": "回答の後の最初の定例"},
                {"step": "完了", "who": "発注元のレビューする人", "what": "完了か対応しない（直さないと合意したもの）にして閉じる。完了の条件を満たしたらヘッダの完了日を入れる",
                 "place": "台帳", "within": "—"},
            ],
            "done": [
                {"state": "完了", "condition": "直しを客先が確かめ、状態を完了にした", "who": "発注元のレビューする人"},
                {"state": "対応しない", "condition": "直さないことを客先と合意し（理由は対応内容に書く）、状態を対応しないにした",
                 "who": "発注元のレビューする人"},
                {"state": "成果物の客先レビューの完了", "condition": "残り（完了・対応しない以外の指摘）が 0 件で、重要度「高」は次の回の再レビューで確認済み、"
                              "要望は変更管理台帳に・確認の依頼は問合せ一覧に起票済み、横展開先の直しが済、客先の最後の回の結論が合格か条件つき合格。"
                              "満たしたらヘッダの完了日を入れる。"
                              "品質の目標「文書の指摘の残り」の測り方",
                 "who": "開発側の PM・発注の窓口"},
            ],
        }
    if skey == "issues":
        return {
            "policy": f"課題は{name}で 1 件ずつ管理する。発注元と開発側のどちらが見つけても同じ台帳に起こし、{reg}で状況と完了予定日を見る",
            "review": f"{reg}で、完了していない課題の対応状況と完了予定日を毎回見る。完了予定日を過ぎた課題はエスカレーションの段に沿って上げる",
            "ledger": {**ledger, "columns": ["番号", "登録日", "登録者", "課題の内容", "影響（工程と PJ 全体）", "優先順位", "対応策",
                                             "対応責任者", "完了予定日", "対応状況", "完了日"]},
            "flow": [
                {"step": "起票", "who": "見つけた人（発注元・開発側）", "what": f"{name}に起こす（登録日・登録者・課題の内容）", "place": "台帳", "within": "見つけた日のうち"},
                {"step": "割り当て", "who": "開発側の PM", "what": "優先順位・対応責任者・完了予定日を決める", "place": reg, "within": "起票の後の最初の定例"},
                {"step": "対応", "who": "対応責任者", "what": "対応策を決めて実施し、対応状況を台帳に書く", "place": reg, "within": "完了予定日まで"},
                {"step": "上げる", "who": "対応責任者・開発側の PM", "what": "完了予定日に間に合わない・担当の中で決められないときに上げる",
                 "place": "エスカレーション（PJ の運営の章）", "within": "エスカレーションの段の時間"},
                {"step": "完了", "who": "起票した人・開発側の PM", "what": "対応策の実施を確かめ、完了日を台帳に書く", "place": reg, "within": "—"},
            ],
            "done": [
                {"state": "完了", "condition": f"対応策を実施し、起票した人が結果を確かめた。範囲・日程・費用が動くものは{steer}で承認した",
                 "who": "起票した人・開発側の PM"},
                {"state": "取り下げ", "condition": f"起票した人が対応は要らないと判断し、{reg}で合意した", "who": "起票した人・開発側の PM"},
            ],
        }
    return {
        "policy": f"リスクは{name}で 1 件ずつ管理する。起きたら課題管理簿に課題として移し、課題の流れで扱う",
        "assess": "影響度と発生確率をそれぞれ 高・中・低 でつけ、その組で総合評価（優先して手を打つ順）を決める。両方が高いものから手を打つ",
        "review": f"{reg}で、総合評価が高いリスクの兆候と対応策の進みを毎回見る",
        "ledger": {**ledger, "columns": ["番号", "リスクの概要（要因と想定リスク）", "評価日", "評価者", "発生確率", "影響度", "総合評価",
                                         "対応（回避・低減・移転・受容）", "対応策", "担当"]},
        "flow": [
            {"step": "識別", "who": "誰でも（発注元・開発側）", "what": f"起こりうることを要因と想定リスクに分けて{name}に起こす", "place": "台帳", "within": "気づいた日のうち"},
            {"step": "評価", "who": "開発側の PM", "what": "発生確率・影響度・総合評価をつける", "place": reg, "within": "起票の後の最初の定例"},
            {"step": "対応の方針", "who": "開発側の PM・発注の窓口", "what": f"回避・低減・移転・受容のどれかと、対応策・担当を決める。総合評価が高いものは{steer}に諮る",
             "place": f"{reg}・{steer}", "within": "評価の後の最初の定例"},
            {"step": "監視", "who": "担当", "what": "兆候と対応策の進みを見て、台帳に書く", "place": reg, "within": "定例ごと"},
            {"step": "起きたら", "who": "担当・開発側の PM", "what": "課題管理簿に課題として移す（以後は課題の流れ）", "place": "課題管理", "within": "起きた日のうち"},
        ],
        "responses": [
            {"name": "回避", "meaning": "要因を取り除く（やり方・範囲・日程を変える）"},
            {"name": "低減", "meaning": "発生確率か影響度を下げる対策を打つ"},
            {"name": "移転", "meaning": "影響を他者と分け合う（契約・外部への委託・保険）"},
            {"name": "受容", "meaning": "対策を打たず、起きたときの手当てだけを決めておく"},
        ],
        "done": [
            {"state": "完了", "condition": "対応策を終え、発生確率か影響度が下がって総合評価が低になった", "who": "開発側の PM・発注の窓口"},
            {"state": "完了", "condition": "起こりうる時期を過ぎた、または要因が無くなった", "who": "開発側の PM・発注の窓口"},
            {"state": "完了", "condition": f"受容と決め、{steer}で承認した（起きたときの手当てを台帳に書く）", "who": steer},
            {"state": "完了", "condition": "起きて、課題管理簿に課題として移した（以後は課題の完了の条件で閉じる）", "who": "開発側の PM"},
            {"state": "取り下げ", "condition": f"起票した人がリスクではなかったと判断し、{reg}で合意した", "who": "起票した人・開発側の PM"},
        ],
    }


def mgmt_conf(skey: str, plan: dict) -> dict:
    """節の中身。課題管理・リスク管理は既定に原本（management.issues・risks）を重ねる（書いた項目が勝つ。台帳は項目ごと）。"""
    m = plan.get("management") if isinstance(plan, dict) else None
    sec = (m or {}).get(skey) if isinstance(m, dict) else None
    sec = sec if isinstance(sec, dict) else {}
    if skey not in LEDGERS:
        return sec
    base = mgmt_default(skey, plan)
    out = {**base, **{k: v for k, v in sec.items() if not empty(v)}}
    if isinstance(sec.get("ledger"), dict):
        fixed = ("columns", "header") if skey in FIXED_LEDGERS else ()
        out["ledger"] = {**base["ledger"], **{k: v for k, v in sec["ledger"].items() if not empty(v) and k not in fixed}}
    elif _s(sec.get("ledger")):   # 前の書き方（台帳の説明を 1 つの文で）は補足の行にする
        out["ledger"] = {**base["ledger"], "note": sec["ledger"]}
    return out
TITLES = {s["key"]: s["title"] for s in SECTIONS}


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def empty(v) -> bool:
    return v is None or v == "" or v == [] or v == {}


def _rows(v) -> list[dict]:
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def goals_of(plan: dict) -> tuple[str, list[dict]]:
    """(なぜこの目標か の文, 行)。project_goals は {policy, items} か、行の並びだけでもよい。"""
    g = plan.get("project_goals") if isinstance(plan, dict) else None
    if isinstance(g, dict):
        return _s(g.get("policy")), _rows(g.get("items"))
    return "", _rows(g)


def folders(doc_conf: dict | None) -> dict:
    f = dict(DEFAULT_FOLDERS)
    conf = (doc_conf or {}).get("folders")
    if isinstance(conf, dict):
        f.update({k: _s(v) for k, v in conf.items() if k in DEFAULT_FOLDERS and _s(v)})
    elif isinstance(conf, list):   # 並びで書いたとき（依頼中・指摘対応済・完了の順）
        for k, v in zip(DEFAULT_FOLDERS, conf):
            if _s(v):
                f[k] = _s(v)
    return f


def roles(doc_conf: dict | None) -> dict:
    r = dict(DEFAULT_ROLES)
    conf = (doc_conf or {}).get("roles")
    if isinstance(conf, dict):
        r.update({k: _s(v) for k, v in conf.items() if k in DEFAULT_ROLES and _s(v)})
    return r


def review_steps(plan: dict) -> list[str]:
    """WBS の L6 のうちレビューの作業（plan.yaml の wbs.steps。無ければ見積の既定の段）。文書管理の流れとつなぐ。"""
    wbs = plan.get("wbs") if isinstance(plan, dict) else None
    steps = wbs.get("steps") if isinstance(wbs, dict) else None
    names = [(_s(x.get("step") or x.get("name")) if isinstance(x, dict) else _s(x)) for x in steps or []]
    names = names or ["作成", "内部レビュー", "内部指摘の修正", "客先レビュー", "客先指摘の修正"]
    return [n for n in names if "レビュー" in n]


def doc_flow(plan: dict) -> list[dict]:
    """文書管理の流れ（順・誰が・すること・置く先）。management.documents.flow があればそれ、無ければ既定。"""
    d = ((plan.get("management") or {}).get("documents") or {}) if isinstance(plan, dict) else {}
    f, r = folders(d), roles(d)
    if _rows(d.get("flow")):
        out = []
        for i, x in enumerate(_rows(d["flow"]), 1):
            fk = _s(x.get("folder"))
            out.append({"_no": str(i), "_who": x.get("who") or "", "_text": _s(x.get("what")), "_folder": f.get(fk, fk) or "—",
                        "_key": fk})
        return out
    place = d.get("place") if isinstance(d.get("place"), dict) else {}
    where = _s(place.get("name")) or "レビューの依頼の場所"
    return [
        {"_no": "1", "_who": r["author"], "_text": f"文書を置き、{where}でレビューを依頼する", "_folder": f["requesting"], "_key": "requesting"},
        {"_no": "2", "_who": r["reviewer"], "_text": "文書を読み、指摘を書く（依頼に返す）", "_folder": f["requesting"], "_key": "requesting"},
        {"_no": "3", "_who": r["author"], "_text": "指摘を直し、直した版を移す", "_folder": f["addressed"], "_key": "addressed"},
        {"_no": "4", "_who": r["reviewer"], "_text": "直したことを確かめ、完了に移す（直しが足りなければ 3 に戻す）", "_folder": f["done"], "_key": "done"},
        {"_no": "5", "_who": r["author"], "_text": "完了の後に変えるときは、版数を上げて改版履歴に書き、もう一度 1 から回す",
         "_folder": f["requesting"], "_key": "requesting"},
    ]


def escalation_model(plan: dict, name=None) -> list[dict]:
    """エスカレーションの段を、下から上へ積む箱の並びにする（図。HTML と PowerPoint で同じ並び）。
    [{"who": 人, "up": {when, within} | None, "break": 次の箱とつながらない}]（下が先）。
    前の段の「誰へ」と次の段の「誰から」が同じなら 1 つの箱にまとめる。違えば新しい箱から始める。name は人の ID を呼び名にする関数。"""
    name = name or _join
    m = plan.get("management") if isinstance(plan, dict) else None
    esc_ = (m or {}).get("escalation") if isinstance(m, dict) else None
    out: list[dict] = []
    for lv in _rows(esc_.get("levels")) if isinstance(esc_, dict) else []:
        a, b = _s(name(lv.get("from"))), _s(name(lv.get("to")))
        if not a or not b:
            continue
        if not out or out[-1]["who"] != a:
            if out:
                out[-1]["break"] = True
            out.append({"who": a, "up": None})
        out[-1]["up"] = {"when": _join(lv.get("when")), "within": _join(lv.get("within"))}
        out.append({"who": b, "up": None})
    return out


# エスカレーションの図は体制図の配置に重ねる（オーナー 2026-12-20 昼）: 発注元と開発側の 2 つの側に、上から 決める人・窓口と PM・担当 の段。
# 段の分け方は体制図（diagrams.fig_org）の並べ方と同じ（役割に 経営・決裁 → 一番上、窓口・PM → 2 段目、ほか → 3 段目）
ESC_SIDES = ("発注元", "開発側")
ESC_TIERS = ("決める人", "窓口と PM", "担当")   # 体制図（スライドの r_org の既定）と同じ語


def esc_tier(text: str) -> int:
    import re
    if re.search(r"経営|決裁|役員|ステアリング", text):
        return 0
    if re.search(r"窓口|PM", text):
        return 1
    return 2


def escalation_org(plan: dict, stakeholders, *, side_of, name=None) -> dict:
    """エスカレーションを体制図の配置に重ねる形にする（HTML と PowerPoint で同じ並び）。
    返り値: {"sides": [側], "tiers": [使う段の番号], "nodes": [{key, label, side, tier}], "edges": [{no, a, b, when, within}],
             "others": {(側, 段): [呼び名]}}（edges の a・b は nodes の key。no は段の番号 1〜）。
    人は ID（SH-NN）なら関係者の一覧の側と役割で、文字なら「開発側」を含むかで側を決める。side_of は関係者の 1 行から側を返す関数。"""
    name = name or _join
    m = plan.get("management") if isinstance(plan, dict) else None
    esc_ = (m or {}).get("escalation") if isinstance(m, dict) else None
    levels = _rows(esc_.get("levels")) if isinstance(esc_, dict) else []
    shs = {_s(x.get("id")): x for x in _rows((stakeholders or {}).get("items") if isinstance(stakeholders, dict) else stakeholders)}
    nodes: dict[str, dict] = {}

    def as_nodes(v) -> list[str]:
        keys = []
        for x in (v if isinstance(v, list) else [v]):
            k = _s(x)
            if not k:
                continue
            if k not in nodes:
                sh = shs.get(k)
                if sh is not None:
                    nodes[k] = {"key": k, "label": _s(name(k)), "side": _s(side_of(sh)), "tier": esc_tier(_s(sh.get("role")))}
                else:
                    nodes[k] = {"key": k, "label": _s(name(k)), "side": "開発側" if "開発側" in k else "発注元", "tier": esc_tier(k)}
            keys.append(k)
        return keys

    edges = []
    for no, lv in enumerate(levels, 1):
        for a in as_nodes(lv.get("from")):
            for b in as_nodes(lv.get("to")):
                edges.append({"no": no, "a": a, "b": b, "when": _join(lv.get("when")), "within": _join(lv.get("within"))})
    if not edges:
        return {"sides": [], "tiers": [], "nodes": [], "edges": [], "others": {}}
    sides = list(ESC_SIDES) + [n["side"] for n in nodes.values() if n["side"] not in ESC_SIDES]
    sides = list(dict.fromkeys(sides))
    others: dict[tuple[str, int], list[str]] = {}
    for k, sh in shs.items():
        sd = _s(side_of(sh))
        if k in nodes or sd not in sides:
            continue
        others.setdefault((sd, esc_tier(_s(sh.get("role")))), []).append(_s(name(k)))
    tiers = sorted({n["tier"] for n in nodes.values()} | {t for _, t in others})
    return {"sides": sides, "tiers": tiers, "nodes": list(nodes.values()), "edges": edges, "others": others}


def _derived_rows(key: str, sec: dict, plan: dict) -> list[dict]:
    """原本の形と表の形が違う節（範囲と対象外・台帳・置き場所・フォルダ・流れ）を表の行にする。"""
    if key == "_scope":
        ins = [_s(x) for x in sec.get("in_scope") or [] if _s(x)]
        outs = [_s(x) for x in sec.get("out_of_scope") or [] if _s(x)]
        return ([{"_kind": "保守の範囲", "_text": ins}] if ins else []) + ([{"_kind": "対象外", "_text": outs}] if outs else [])
    if key in ("_categories", "_severities"):   # 指摘の区分と重要度の定義（レビュー指摘表と同じもの）
        import review_sheet as RS
        if key == "_categories":
            return [{"_item": c, "_text": d, "_act": a} for c, d, a in RS.CATEGORY_DEFS]
        return [{"_item": c, "_text": d, "_act": a} for c, d, a in RS.SEVERITY_DEFS]
    if key == "_criteria":   # 品質管理の節に書いた案件だけ、レビューの指標の基準値（決めていない値は仮）
        if not sec:
            return []
        import review_metrics as RM
        crit, provisional = RM.criteria(plan)
        out = []
        for k, lab, how, side, act in RM.CRITERIA:
            v = crit[k]
            text = "・".join(f"{u} {x:g}" for u, x in v.items()) if isinstance(v, dict) else f"{v:g}"
            out.append({"_item": lab, "_text": how, "_value": f"{side} {text}", "_state": "仮" if k in provisional else "決定", "_act": act})
        return out
    if key == "_mledger":   # 課題管理簿・リスク管理簿
        lg = sec.get("ledger") if isinstance(sec.get("ledger"), dict) else {}
        out = []
        for k, lab, v in (("name", "台帳", None), ("doc", "成果物", None), ("where", "置き場所", None), ("owner", "管理する人", None),
                          ("header", "ヘッダの欄（表の上）", None), ("columns", "記載する項目", None), ("sides", "書く側の色", None),
                          ("states", "状態", None), ("approve", "承認する場", None), ("note", "補足", None), ("customer", "発注元とのやり取り", None),
                          ("intake", "リポジトリと取り込み", None)):
            v = v if v is not None else lg.get(k)
            if not empty(v):
                out.append({"_item": lab, "_text": "・".join(_s(x) for x in v) if isinstance(v, list) else v})
        return out
    if key == "_place":
        p = sec.get("place")
        if isinstance(p, str):
            return [{"_item": "置き場所", "_text": p}] if _s(p) else []
        if not isinstance(p, dict):
            return []
        out = []
        for k, lab in (("name", "置き場所"), ("where", "場所"), ("how", "依頼の仕方"), ("notify", "知らせ方")):
            if not empty(p.get(k)):
                out.append({"_item": lab, "_text": p.get(k)})
        return out
    if key == "_folders":
        f = folders(sec)
        return [{"_name": f[k], "_text": FOLDER_MEANING[k]} for k in DEFAULT_FOLDERS]
    if key == "_flow":
        return doc_flow(plan)
    return []


def section_rows(skey: str, tkey: str, plan: dict) -> list[dict]:
    sec = mgmt_conf(skey, plan) if isinstance(plan, dict) else {}
    if not isinstance(sec, dict):
        return []
    if tkey.startswith("_"):
        return _derived_rows(tkey, sec, plan)
    if skey in LEDGERS and tkey == "flow":   # 順の番号（図の箱の番号と同じ）
        return [{**r, "_no": circled(i)} for i, r in enumerate(_rows(sec.get(tkey)), 1)]
    if skey == "escalation" and tkey == "levels":   # 段の番号（図の矢印の番号と同じ）
        return [{**r, "_no": circled(i)} for i, r in enumerate(_rows(sec.get(tkey)), 1)]
    return _rows(sec.get(tkey))


def circled(n: int) -> str:
    return chr(0x2460 + n - 1) if 1 <= n <= 20 else str(n)


def _join(v) -> str:
    if isinstance(v, list):
        return "・".join(_s(x) for x in v if _s(x))
    return _s(v)


def goal_parts(plan: dict) -> list[tuple]:
    """PJ の目標と達成基準の節。[("lead", 読み方の文) | ("p", 文) | ("note", 文) | ("table", 列名, 行（値は原本のまま）)]。"""
    policy, rows = goals_of(plan)
    out: list[tuple] = []
    aspects = [_s(r.get("aspect")) for r in rows if _s(r.get("aspect"))]
    lead = (f"開発側（受託側）がこの PJ で守る目標を、{'・'.join(aspects)}の {len(aspects)} つの観点で決める。"
            "各行の達成の基準を満たせば、その観点の目標を達成したとする。" if aspects else "開発側（受託側）の PJ の目標と達成基準がまだ無い。")
    out.append(("lead", lead))
    if policy:
        out.append(("p", policy))
    out.append(("note", "発注元の業務の目的（RFP の写し）と効果の測り方は、次の「目的」に分けて置く（発注元が稼働の後に測る）"))
    if rows:
        cols = [c for c in GOAL_COLS if any(not empty(r.get(c[0])) for r in rows)]
        out.append(("table", [c[1] for c in cols], [[r.get(k) for k, _ in cols] for r in rows]))
    return out


PERSON_COLS = {"who", "from", "to", "_who"}   # 人の列（表の升では呼び名の文字にする。リンクの札は長い名前で隣の列にはみ出す）


def section_parts(skey: str, plan: dict, *, with_read: bool = True, name=None) -> list[tuple]:
    """運営の 1 つの節を、文と表の並びにする。[("p", 文) | ("h", 小見出し) | ("note", 文) | ("table", 列名, 行)]。"""
    spec = next(s for s in SECTIONS if s["key"] == skey)
    sec = mgmt_conf(skey, plan) if isinstance(plan, dict) else {}
    out: list[tuple] = []
    if with_read:
        out.append(("lead", spec["read"]))
    for k, lab in spec["texts"]:
        v = sec.get(k)
        if empty(v):
            continue
        out.append(("p", (f"{lab}: " if lab else "") + _join(v)))
    if skey == "documents":
        steps = review_steps(plan)
        f = folders(sec)
        out.append(("p", DEFAULT_VERSIONING.format(**f) if empty(sec.get("versioning")) else _join(sec.get("versioning"))))
        if steps:
            out.append(("note", f"WBS の作業の段のうち、{'・'.join(steps)}がこの流れに当たる（レビューの依頼から完了までを 1 回と数える）"))
    if skey == "issue_change" and isinstance(plan.get("change_control"), list) and plan["change_control"]:
        out.append(("h", "変更の決め事"))
        out.append(("list", [_join(x) if not isinstance(x, dict) else _s(x.get("text") or x.get("rule") or x.get("name"))
                             for x in plan["change_control"]]))
    elif skey == "issue_change" and _s(plan.get("change_control")):
        out.append(("p", "変更の決め事: " + _s(plan["change_control"])))
    if skey == "communication" and _rows(plan.get("meetings")):
        ms = _rows(plan["meetings"])
        out.append(("note", f"決める場は会議体の {len(ms)} つ（{'・'.join(_s(x.get('name')) for x in ms if _s(x.get('name')))}）。"
                            "頻度と決めることは「体制と会議体」の会議体の表"))
    for tkey, title, cols in spec["tables"]:
        rows = section_rows(skey, tkey, plan)
        if not rows:
            continue
        cols_ = [c for c in cols if any(not empty(r.get(c[0])) for r in rows)]
        out.append(("h", title))
        out.append(("table", [c[1] for c in cols_],
                    [[name(r.get(k)) if name and k in PERSON_COLS and not empty(r.get(k)) else r.get(k) for k, _ in cols_] for r in rows]))
    if skey == "quality" and len(out) > (1 if with_read else 0):   # 書いてあるときだけ（空の節の「まだ書いていない」を消さない）
        out.append(("note", QUALITY_FINDINGS_NOTE))
    if len(out) == (1 if with_read else 0):
        out.append(("empty", f"{spec['title']}はまだ書いていない"))
    return out


def has_management(plan: dict) -> bool:
    return isinstance(plan, dict) and isinstance(plan.get("management"), dict) and any(
        not empty(v) for v in plan["management"].values())


# ---------------------------------------------------------------- HTML
def section_html(key: str, plan: dict, esc, table, figure=None, name=None, group: str | None = None) -> str:
    """HTML の節。key は project_goals か management。table は render.py の表（値の ID はリンク・人は呼び名）。
    figure(kind) は図の HTML（tools/diagrams.py の render_figure）。group は出す節の組（None: PJ の運営、issue_risk: 課題とリスク。
    documents.yaml の部の sections）。"""
    def emit(parts) -> str:
        o = []
        for p in parts:
            if p[0] == "lead":
                o.append(f'<p class="lead-sum">{esc(p[1])}</p>')
            elif p[0] == "p":
                o.append(f"<p>{esc(p[1])}</p>")
            elif p[0] == "note":
                o.append(f'<p class="fig-note">{esc(p[1])}</p>')
            elif p[0] == "h":
                o.append(f'<h5 style="font-size:.95rem;margin:1.25rem 0 .3rem">{esc(p[1])}</h5>')
            elif p[0] == "list":
                o.append('<ul class="prose">' + "".join(f"<li>{esc(x)}</li>" for x in p[1] if x) + "</ul>")
            elif p[0] == "empty":
                o.append(f'<p class="empty">{esc(p[1])}</p>')
            elif p[0] == "table" and p[2]:
                o.append(table([dict(zip(p[1], r)) for r in p[2]]))
        return "".join(o)
    if key == "project_goals":
        return '<h4 id="pj-goals">PJ の目標と達成基準（開発側）</h4>' + emit(goal_parts(plan))
    if key == "management":
        out = []
        for i, s in enumerate([s for s in SECTIONS if s.get("group") == group], 1):
            out.append(f'<h4 id="pj-{esc(s["key"])}">{i}. {esc(s["title"])}</h4>')
            parts = section_parts(s["key"], plan, name=name)
            out.append(emit(parts[:1]))
            if s.get("figure") and figure is not None and not any(p[0] == "empty" for p in parts):
                out.append(figure(s["figure"]))
            out.append(emit(parts[1:]))
        return "".join(out)
    return ""


HTML_KEYS = {"project_goals", "management"}


# ---------------------------------------------------------------- 決定の記録の要約（詳細は決定の記録 DOC-P14 の Excel）
DECISION_DOC = "DOC-P14"
# 分野: 決定に area があればそれ。無ければ影響する ID の種類の多いもの（同数は並びの先）。一覧は docs/lists.yaml の decision_area
AREA_OF_PREFIX = [("WBS", "日程"), ("ES", "見積・費用"), ("RK", "リスク・課題"), ("IS", "リスク・課題"), ("AR", "方式"),
                  ("NF", "非機能"), ("FN", "機能"), ("BR", "業務"), ("BP", "業務"), ("RQ", "範囲・要望"), ("Q", "範囲・要望")]
SUMMARY_TOP = 5


def decision_area(it: dict) -> tuple[str, bool]:
    """(分野, 推したか)。"""
    if _s(it.get("area")):
        return _s(it["area"]), False
    if it.get("schedule"):
        return "日程", True
    count: dict[str, int] = {}
    for a in it.get("affects") or []:
        pre = str(a).split("-")[0]
        area = next((v for k, v in AREA_OF_PREFIX if k == pre), None)
        if area:
            count[area] = count.get(area, 0) + 1
    if not count:
        return "その他", True
    order = [v for _, v in AREA_OF_PREFIX]
    return max(count, key=lambda k: (count[k], -order.index(k))), True


def first_sentence(text) -> str:
    """要約の表に出す、決めたことの最初の文（全文は決定の記録の Excel）。"""
    t = _s(text)
    i = t.find("。")
    return t[: i + 1] if 0 <= i < len(t) - 1 else t


def decision_rows(dec: dict | None) -> list[dict]:
    rows = _rows((dec or {}).get("items")) if isinstance(dec, dict) else []
    out = []
    for it in rows:
        area, guessed = decision_area(it)
        out.append({**it, "_area": area, "_guessed": guessed, "_n": len(it.get("affects") or [])})
    return out


def decision_summary(dec: dict | None) -> dict:
    """{total, areas: [(分野, 件数)], top: [行], guessed: 推した件数, superseded: 置き換えられた件数}。"""
    rows = decision_rows(dec)
    areas: dict[str, int] = {}
    for r in rows:
        areas[r["_area"]] = areas.get(r["_area"], 0) + 1
    replaced = {str(x) for r in rows for x in (r.get("supersedes") or [])}
    live = [r for r in rows if str(r.get("id")) not in replaced]
    top = sorted(live, key=lambda r: (-r["_n"], str(r.get("id"))))[:SUMMARY_TOP]
    return {"total": len(rows), "areas": sorted(areas.items(), key=lambda kv: -kv[1]), "top": top,
            "guessed": sum(1 for r in rows if r["_guessed"]), "superseded": len(replaced)}


def decision_summary_parts(dec: dict | None) -> list[tuple]:
    s = decision_summary(dec)
    if not s["total"]:
        return [("empty", "決定の記録はまだ無い")]
    areas = "・".join(f"{a} {n} 件" for a, n in s["areas"])
    out = [("lead", f"決めたことは {s['total']} 件（{areas}）。ここは要約で、全件の一覧（決めた日・決めた人・根拠・影響する ID）は"
                    f"決定の記録（{DECISION_DOC}）の Excel を参照する。下の表は影響の広い順に {len(s['top'])} 件"),
           ("table", [a for a, _ in s["areas"]], [[f"{n} 件" for _, n in s["areas"]]]),   # 分野ごとの件数（横に 1 行）
           ("table", ["決めたこと", "決めた日", "分野", "影響する数", "ID"],
            [[r.get("label") or first_sentence(r.get("decision")), r.get("decided_on"), r["_area"], f"{r['_n']} 件", r.get("id")]
             for r in s["top"]])]
    notes = []
    if s["guessed"]:
        notes.append(f"分野の書かれていない決定 {s['guessed']} 件は、影響する ID の種類の多いもので分けた（推定）")
    if s["superseded"]:
        notes.append(f"置き換えられた決定 {s['superseded']} 件は件数に含め、主なものからは外した")
    if notes:
        out.append(("note", "。".join(notes)))
    return out


# ---------------------------------------------------------------- 検査（spec_check の O1・O2）
def load_checklist(root: pathlib.Path) -> dict:
    for base in (root, pathlib.Path(__file__).resolve().parent.parent):
        p = base / CHECKLIST
        if p.exists():
            return yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return {}


def _at(plan: dict, path: str):
    v = plan
    for k in path.split("."):
        v = v.get(k) if isinstance(v, dict) else None
    return v


def item_filled(plan: dict, it: dict) -> bool:
    """記載事項の一覧の項目が原本に書かれているか。keys のどれかに中身があり、field があれば全行にその欄がある。既定のある項目は常に満たす。"""
    if it.get("default"):
        return True
    keys = it.get("keys") or ([it["key"]] if it.get("key") else [])
    if not keys:
        return True
    vals = [_at(plan, k) for k in keys]
    if all(empty(v) for v in vals):
        return False
    if it.get("field"):
        rows = [r for v in vals for r in _rows(v)]
        return bool(rows) and all(not empty(r.get(it["field"])) for r in rows)
    return True


def check(plan: dict, release: str | None = None, checklist: dict | None = None) -> list[tuple[str, str, str]]:
    """[(level, code, msg)]。O1 PJ の目標と達成基準 / O2 PJ の運営（記載事項の一覧の空き）。
    O1: 目標が無い・行に目標・達成の基準・測り方が無いはエラー（いつも）。測る時が無い・観点の欠け・TBD は警告。
    O2: 運営の節が無い・記載事項の項目が空は警告。知らない節の名前はエラー。"""
    out: list[tuple[str, str, str]] = []
    if not isinstance(plan, dict):
        return out
    soft = "warn"   # 重さは優先度の表（check_levels）
    policy, rows = goals_of(plan)
    if not rows:
        out.append(("error", "O1", "PJ の目標と達成基準（project_goals）が無い。納期・範囲・品質・費用の観点ごとに、目標・達成の基準・測り方・測る時を書く"))
    else:
        for i, r in enumerate(rows, 1):
            name = _s(r.get("aspect")) or f"{i} 行目"
            lack = [lab for k, lab in GOAL_COLS if k in GOAL_REQUIRED and empty(r.get(k))]
            if lack:
                out.append(("error", "O1", f"PJ の目標「{name}」に {'・'.join(lack)} が無い"))
            if empty(r.get("when")):
                out.append((soft, "O1", f"PJ の目標「{name}」に測る時（when）が無い"))
            if any("TBD" in _s(r.get(k)) for k, _ in GOAL_COLS):
                out.append((soft, "O1", f"PJ の目標「{name}」に TBD が残る"))
        have = {_s(r.get("aspect")) for r in rows}
        miss = [a for a in GOAL_ASPECTS if a not in have]
        if miss:
            out.append((soft, "O1", f"PJ の目標に {'・'.join(miss)} の観点が無い（無くてよい理由があれば、その観点の行に書く）"))
        if not policy:
            out.append(("warn", "O1", "PJ の目標に、なぜこの目標か（project_goals.policy）の文が無い（PJ 計画書の最初の頁の文になる）"))
    m = plan.get("management")
    if m is None:
        out.append((soft, "O2", "PJ の運営（management）が無い。品質管理・障害管理・エスカレーション・運用保守・変更管理・"
                                "コミュニケーション・構成管理・文書管理を書く"))
        return out
    if not isinstance(m, dict):
        out.append(("error", "O2", "PJ の運営（management）の形が違う（節の名前 → 中身 の辞書にする）"))
        return out
    for k in m:
        if k not in SECTION_KEYS:
            out.append(("error", "O2", f"PJ の運営に知らない節「{k}」がある（使える節: {'・'.join(SECTION_KEYS)}）"))
    cl = checklist or {}
    for it in cl.get("items") or []:
        if int(it.get("level", 1)) < 2 or not (it.get("key") or it.get("keys")):
            continue
        if not item_filled(plan, it):
            where = it.get("key") or "・".join(it.get("keys") or [])
            extra = f"（全行に「{it.get('field_label') or it['field']}」）" if it.get("field") else ""
            out.append((soft, "O2", f"PJ の運営の記載事項「{it.get('chapter', '')} {it['name']}」が空{extra}。書く所: {where}"))
    for r in _rows(((m.get("escalation") or {}) if isinstance(m.get("escalation"), dict) else {}).get("levels")):
        if empty(r.get("from")) or empty(r.get("to")):
            out.append(("error", "O2", "エスカレーションの段に、誰から（from）か誰へ（to）が無い"))
    d = m.get("documents")
    if isinstance(d, dict) and isinstance(d.get("folders"), dict):
        bad = [k for k in d["folders"] if k not in DEFAULT_FOLDERS]
        if bad:
            out.append(("error", "O2", f"文書管理のフォルダに知らない段「{'・'.join(map(str, bad))}」がある"
                                       f"（使える段: {'・'.join(DEFAULT_FOLDERS)}。名前は値で変える）"))
    if isinstance(d, dict):
        bad = [_s(r.get("folder")) or f"{i} 段目（空）" for i, r in enumerate(_rows(d.get("flow")), 1) if _s(r.get("folder")) not in DEFAULT_FOLDERS]
        if bad:
            out.append(("error", "O2", f"文書管理の流れの置く先（folder）が {'・'.join(bad)}（使える段: {'・'.join(DEFAULT_FOLDERS)}）"))
    return out


# ---------------------------------------------------------------- CLI
def _md(parts) -> str:
    out = []
    for p in parts:
        if p[0] in ("p", "lead", "note", "empty"):
            out.append(p[1])
        elif p[0] == "h":
            out.append(f"#### {p[1]}")
        elif p[0] == "list":
            out += [f"- {x}" for x in p[1]]
        elif p[0] == "table":
            out.append("| " + " | ".join(p[1]) + " |")
            out.append("|" + "---|" * len(p[1]))
            out += ["| " + " | ".join(_join(c) for c in r) + " |" for r in p[2]]
        out.append("")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--release", choices=["req", "spec"])
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    p = root / PLAN
    plan = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}
    if a.check:
        import check_levels
        res = check_levels.grade_results(check(plan or {}, a.release, load_checklist(root)), a.release, root)
        for lv, code, msg in res:
            print(f"{ {'error': 'エラー', 'warn': '警告', 'info': '情報'}[lv]} {code} {msg}")
        return 1 if any(lv == "error" for lv, _, _ in res) else 0
    print("### PJ の目標と達成基準\n")
    print(_md(goal_parts(plan or {})))
    for s in SECTIONS:
        print(f"### {s['title']}\n")
        print(_md(section_parts(s["key"], plan or {})))
    return 0


if __name__ == "__main__":
    sys.exit(main())
