#!/usr/bin/env python3
"""pj_manage — PJ 計画書の「PJ の目標と達成基準」と「PJ の運営」の節を、文と表の並びにする。

原本は docs/01-requirements/04-plan/plan.yaml の 2 つの節（形は req-docs の schemas.md「PJ の目標と運営」）:
  project_goals  受託側（開発側）の PJ の目標と達成基準。納期・範囲・品質・費用（＋案件で足す観点）ごとに、
                 目標・達成の基準・測り方・測る時。客先の業務の目的（purpose。RFP の写し）とは別に持つ
  development    作る作業の進め方（第 5 部「開発計画」）。開発の方針・工程と入口出口・体制と役割・標準・環境・変更の流れ・
                 進捗・品質・引き渡し。方針のほかは既定の進め方が出る（dev_default）。検査は spec_check の O3
  management     PJ 全体の運営。品質管理・障害管理・エスカレーション・運用保守・変更管理・
                 コミュニケーション・構成管理・文書管理・レビュー管理の節（第 4 部）。課題管理（issues）・リスク管理（risks）は第 2 部
                 「課題とリスク」に出す（一覧は台帳の Excel。オーナー指摘 98。2026-12-20）

人が読む面（PJ 計画書の HTML・PowerPoint）には項目名（YAML の名前）を出さない。各節は「文（方針）＋表」で組む。
エスカレーションとレビューの流れ・版数の上げ方は図（HTML は tools/diagrams.py の escalation・doc_review・doc_versions、PowerPoint は図形）。
文書管理（フォルダ構成と配置・版数・改版履歴・ファイル名・保管と廃棄・アクセス権）は既定が出る（doc_control_default）。置き場は tools/deliverable_paths.py から引く。

記載事項の網羅は templates/checklists/pj-management.yaml（PJ 運営の記載事項）。各項目の key が原本のどこに書くかを持ち、
spec_check の O2 が空の項目を見る（tools/render_slides.py の網羅の検査はスライドの covers で見る）。

使い方（手元で中身を見る）:
  python tools/pj_manage.py --root .           # 節ごとの文と表を Markdown で出す
  python tools/pj_manage.py --root . --check   # spec_check の O1〜O3 と同じ検査だけ
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import deliverable_paths as DP  # noqa: E402
import revisions as REV  # noqa: E402
import source_yaml as yaml  # noqa: E402
import tailor  # noqa: E402

DP_ROOT = pathlib.Path(__file__).resolve().parent.parent   # このハーネス（案件）の根
PLAN = "docs/01-requirements/04-plan/plan.yaml"
CHECKLIST = "templates/checklists/pj-management.yaml"
DEV_CHECKLIST = "templates/checklists/dev-plan.yaml"   # 開発計画の記載事項（O3）
GOAL_ASPECTS = ("納期", "範囲", "品質", "費用")   # これが欠けると O1 の警告（案件で「体制」「安全」などを足してよい）
GOAL_COLS = [("aspect", "観点"), ("goal", "目標"), ("criteria", "達成の基準"), ("measure", "測り方"), ("when", "測る時"),
             ("basis", "根拠")]
GOAL_REQUIRED = ("aspect", "goal", "criteria", "measure")

# レビュー管理の既定（案件で名前・置き場所を変えられる。plan.yaml の management.documents）
DEFAULT_FOLDERS = {"requesting": "01.レビュー依頼中", "addressed": "02.レビュー指摘対応済", "done": "03.レビュー完了"}
FOLDER_MEANING = {"requesting": "作成者が置き、レビューを依頼している", "addressed": "指摘を直した（レビューアの確かめ待ち）",
                  "done": "レビューが済んだ（この版が正）"}
DEFAULT_ROLES = {"author": "作成者", "reviewer": "レビューア"}
# 品質管理の節の注記。客先のレビュー指摘表（DOC-P15）の扱いは節「客先レビューの指摘」が書くので、ここではその節を指すだけ（2026-12-20 親の決め）
QUALITY_FINDINGS_NOTE = "客先の指摘の扱いは節「客先レビューの指摘」による"
DEFAULT_VERSIONING = ("レビュー完了の後に内容を変えるときは、版数を上げて改版履歴（いつ・誰が・何を・なぜ）に書き、"
                      "「{requesting}」に置いて再びレビューを依頼する。誤字・体裁だけの直しは再びのレビューを依頼せず、改版履歴に書いて知らせる"
                      "（版数の付け方は節「文書管理」）")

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
     "read": "成果物の文書を、どのフォルダに置き、版数と名前をどう付け、いつまで残し、誰が見られるかを決める。図は版数の上げ方",
     "texts": [("structure_policy", None), ("history", "改版履歴")],
     "tables": [("numbering", "版数の付け方", [("version", "版"), ("kind", "種類"), ("approve", "承認する人の役割"), ("reason", "理由")]),
                ("route", "改訂の承認の経路", [("kind", "改訂の種別"), ("approve", "種別を決める人と承認"), ("notify", "発注元への知らせ"), ("object", "発注元の異議")]),
                ("boundary", "版を管理する対象の分担", [("target", "対象"), ("section", "決める所"), ("version", "版の付け方")]),
                ("naming", "ファイル名の付け方", [("part", "部分"), ("rule", "決まり"), ("example", "例")]),
                ("access", "アクセス権", [("who", "誰が"), ("range", "見られる範囲"), ("can", "できること")]),
                ("layout", "フォルダ構成と配置", [("folder", "フォルダ"), ("docs", "置く文書")]),
                ("retention", "保管と廃棄", [("target", "対象"), ("where", "保管の場所"), ("period", "保管する期間"), ("dispose", "廃棄の仕方")])],
     "figure": "doc_versions"},
    {"key": "review", "data": "documents", "title": "レビュー管理",
     "read": "成果物のレビューを、どこで依頼し、どのフォルダを通して完了とするかを決める。図は共有の場の中でフォルダを移る順で、番号は下の流れの表の順",
     "texts": [("policy", None)],
     "tables": [("_place", "レビューの依頼の場所", [("_item", "項目"), ("_text", "内容")]),
                ("_folders", "フォルダ", [("_name", "フォルダ"), ("_text", "意味")]),
                ("_flow", "レビューの流れ", [("_no", "順"), ("_who", "誰が"), ("_text", "すること"), ("_folder", "置く先")])],
     "figure": "doc_review"},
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
# 第 5 部「開発計画」: 作る作業の進め方（開発の方針・工程・体制・標準・環境・変更の流れ・進捗・品質・引き渡し）。原本は plan.yaml の development。
# 章立てと粒度は、デジタル庁の設計・開発の実施計画書／実施要領のテンプレート例を参考にした。
# PJ 全体の管理（品質・構成・変更など）は第 4 部（management）にあり、重なる所は文で参照する。
# 開発の方針（approach）は案件が決める。ほかの節は、このハーネスが実際に行う進め方を既定にする（dev_default。書いた項目が勝つ）
DEV_ROOT = "development"
SECTIONS += [
    {"key": "dev_approach", "conf": "approach", "title": "開発の方針", "group": "development",
     "read": "どの方式と手法で作るかを決める。表は、選んだものと、その理由と、適用する範囲",
     "texts": [("policy", None)],
     "tables": [("items", "開発の方式と手法", [("item", "項目"), ("choice", "選んだもの"), ("reason", "理由"), ("scope", "適用する範囲")])]},
    {"key": "dev_stages", "conf": "stages", "title": "工程と入口・出口", "group": "development",
     "read": "作る作業を工程に分け、工程ごとに始めてよい条件（入口）と終わったとする条件（出口）、承認を決める。図は工程の順で、番号は下の表の順",
     "texts": [("policy", None)],
     "tables": [("items", "工程ごとの入口と出口", [("_no", "順"), ("stage", "工程"), ("work", "すること"), ("entry", "入口の条件"), ("exit", "出口の条件"),
                                             ("outputs", "成果物"), ("approve", "承認")])],
     "figure": "dev_stages"},
    {"key": "dev_team", "conf": "team", "title": "開発の進め方の決まり", "group": "development",
     "read": "作った者と別の者が確かめること、作業ごとの決める人、何回で上に上げるかを決める。人数と役割の呼び名は体制の表に示す",
     "texts": [("policy", None), ("escalate", "上に上げる基準")],
     "tables": [("split", "作業の分担", [("work", "作業"), ("maker", "作った者がすること"), ("checker", "別の者が確かめること"), ("decide", "決める人")])],
     "note": "体制（役割・人数・期間）と会議体は「計画と WBS」の章の体制の表"},
    {"key": "dev_standards", "conf": "standards", "title": "開発の標準", "group": "development",
     "read": "作るときに守る決まりと、その置き場所と、守らせ方（自動の検査かレビュー）を決める",
     "texts": [("policy", None)],
     "tables": [("items", "守る決まり", [("target", "対象"), ("standard", "決まり"), ("where", "置き場所"), ("check", "守らせ方")])],
     "note": "文書の様式と運用保守の標準は、「PJ の運営」の章の品質管理の表"},
    {"key": "dev_environments", "conf": "environments", "title": "開発環境とツール", "group": "development",
     "read": "どの環境を何に使い、どのデータを置き、何で反映するかを決める。図は反映が進む順に左から並べる（破線は必要なときだけ使う環境）",
     "texts": [("policy", None)],
     "tables": [("items", "環境の分け方", [("env", "環境"), ("use", "用途"), ("tools", "使うもの"), ("data", "データ"), ("deploy", "反映の仕方")]),
                ("tools", "使うツール", [("use", "用途"), ("tool", "ツール"), ("version", "版")])],
     "figure": "dev_environments",
     "note": "環境ごとの詳しい定義はインフラ方針書（DOC-I01）"},
    {"key": "dev_source", "conf": "source", "title": "ソースの構成管理と変更の流れ", "group": "development",
     "read": "コードと仕様を、どの作業用の分岐で直し、何を満たせば基準の版に反映するかを決める。図は変更の流れで、番号は下の表の順",
     "texts": [("policy", None), ("branch", "作業用の分岐の決まり")],
     "tables": [("flow", "変更の流れ", [("_no", "順"), ("step", "段"), ("who", "誰が"), ("what", "すること"), ("condition", "次へ進む条件")]),
                ("merge", "基準の版に反映する条件", [("condition", "条件"), ("how", "確認の仕方")])],
     "figure": "dev_change_flow",
     "note": "版の付け方と置き場所は「PJ の運営」の章の構成管理。範囲・日程・費用に影響する変更は、変更管理で判断する"},
    {"key": "dev_progress", "conf": "progress", "title": "進捗管理", "group": "development",
     "read": "開発の進み具合を、何で、誰が、いつ見るかを決める",
     "texts": [("policy", None), ("delay", "遅れと行き詰まりの扱い")],
     "tables": [("items", "見るもの", [("what", "見るもの"), ("content", "中身"), ("tool", "道具"), ("who", "誰が"), ("when", "いつ")])],
     "note": "作業の分け方と日程は「計画と WBS」の章と WBS（DOC-P02）"},
    {"key": "dev_quality", "conf": "quality", "title": "開発の品質管理", "group": "development",
     "read": "開発の段ごとに、何を測り、何を満たせば次へ進むかを決める",
     "texts": [("policy", None)],
     "tables": [("goals", "指標と合格の基準", [("stage", "段"), ("metric", "指標"), ("target", "目標"), ("measure", "測り方"), ("judge", "合格の基準")])],
     "note": "テストの段・観点・合格の基準は全体テスト計画書（DOC-T01）。文書のレビューは「PJ の運営」の章の品質管理"},
    {"key": "dev_release", "conf": "release", "title": "リリースと移行への引き渡し", "group": "development",
     "read": "作ったものを、いつ、どの条件で、誰から誰へ渡すかを決める",
     "texts": [("policy", None)],
     "tables": [("handover", "引き渡し", [("what", "何を"), ("when", "いつ"), ("condition", "条件"), ("from", "誰から"), ("to", "誰へ")])],
     "note": "移行の手順は移行計画書（DOC-P03）。稼働の後の体制は「PJ の運営」の章の運用保守"},
]
SECTION_KEYS = [s["key"] for s in SECTIONS if s.get("group") != "development" and not s.get("data")]   # management に書ける節（review は documents に書く）
DEV_KEYS = [s["conf"] for s in SECTIONS if s.get("group") == "development"]     # development（開発計画）の節
GROUPS = {None: [s["key"] for s in SECTIONS if not s.get("group")], "issue_risk": ["issues", "risks"],
          "development": [s["key"] for s in SECTIONS if s.get("group") == "development"]}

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
    where = (f"{_s(place.get('name'))}（レビューの依頼と同じ置き場所）" if _s(place.get("name")) else "共有の置き場所（レビューの依頼と同じ）")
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
                       "intake": "レビュー指摘表の区分「要望」と、回答で範囲か費用が変わる問合せから、道具が起票の案を出す"},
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
            "review": f"レビューの記録に発注元と開発側の工数を残し、{reg}で回・人・所属ごとの集計と指摘の密度を見る。"
                      "あわせて、成果物ごとの台帳の残り（完了・対応しない以外）の件数を見る",
            # 台帳は共有の場（SharePoint 等）で発注元と回す（オーナーの決め 2026-12-20 夜）。共有の場はレビューの依頼の場所と同じと見なす
            # 取り込みの置き場所は固定のパス（deliverables/_incoming/review/。原本に持たない）、確認は review_sheet の「台帳の確認」（night-wbs）
            "ledger": {**ledger, "where": "成果物ごとに 1 ファイル。共有の場（"
                                          + ("。".join(x for x in (_s(place.get("name")), _s(place.get("where"))) if x) or "SharePoint 等")
                                          + "）で発注元と回す",
                       "intake": "リポジトリには成果物ごとの雛形を置く。共有の場から落とした台帳を取り込みの置き場所に置くと、道具が"
                                 "台帳の確認（記入の欠け・回答の遅れ・起票の漏れ・雛形との列のずれなど）と、完了の条件と指標の判定、レビュー指摘の集計をする",
                       "customer": "指摘の受け付け・回答・直しの確認は、この台帳で発注元とやり取りする",
                       "states": "・".join(FINDING_STATES), "header": FINDING_HEADER, "columns": FINDING_COLUMNS,
                       "sides": "表の見出しとヘッダの欄は、発注元（レビュー者）が書く欄と開発側（指摘対応者）が書く欄で色を分ける"},
            "flow": [
                {"step": "起票", "who": "発注元のレビューする人", "what": "成果物の台帳に指摘を書く（回・指摘箇所・区分・重要度・指摘内容・レビュー者・起票日）。"
                 "レビューの記録に実施日・人・工数（1 人 × 1 回 × 1 作業で 1 行）を、回の結論に結論を書く", "place": "台帳", "within": "WBS の「客先レビュー」の期間"},
                {"step": "回答・修正", "who": "開発側の担当", "what": "対応方針を決めて対応内容を書き、直す（原因と反映した版も書く）。要望は変更管理台帳に、"
                 "確認の依頼は問合せ一覧に起こして番号を対応内容に書く。状態を回答済にし、対応の工数をレビューの記録に書く",
                 "place": reg, "within": "WBS の「客先指摘の修正」の期間"},
                {"step": "客先の確認", "who": "発注元のレビューする人", "what": "回答と直しを確かめて確認日を書く。足りなければ再指摘にする（対応中に戻る）。"
                 "重要度「高」は次の回の再レビューで確かめる。確認の工数もレビューの記録に書く", "place": reg, "within": "回答の後の最初の定例"},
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


# 大日程のフェーズの名前に含む言葉 → その工程の (すること, 入口, 出口, 成果物, 承認)。上から順に当てる（「実装（単体のテスト）」は実装）
STAGE_KINDS = [
    (("移行のリハーサル", "リハーサル"), ("本番の前に移行の手順を試し、時間と照合の結果を確かめる", "移行ツールと移行の手順がそろう",
                                  "移行データの照合が合格の基準を満たす", "移行リハーサルの結果", "発注元の確認")),
    (("切り替え", "切替", "リリース", "移行"), ("本番への反映、データの移行、業務の切り替え", "受入と移行のリハーサルが完了",
                                    "本番の疎通と移行データの照合を確認", "移行の結果・反映の記録", "環境ごとの反映の承認")),
    (("運用", "保守"), ("稼働後の問合せと障害への対応、小さな改修", "本番の切り替えが完了", "引き継ぎと保守の契約の条件を満たす",
                    "運用の手順・障害の記録", "発注元の確認")),
    (("受入",), ("発注元が業務の流れを通して確認する", "総合テストに合格", "受入の基準を満たし、残る欠陥の扱いを合意",
                "受入の結果・E2E のエビデンス", "発注元の受入")),
    (("総合",), ("業務のシナリオに近い形で全体を通し、非機能（性能・セキュリティ・復旧）も確認する", "外部結合テストに合格し、検証の環境がそろう",
                "全体テスト計画の合格の基準を満たす", "総合テストの結果", "発注元の確認")),
    (("外部結合",), ("作るシステムの外（外部のシステム・外部のサービス）との連携を、相手の試験の環境とつないで確認する",
                  "内部結合テストに合格し、相手のシステムの試験の環境と日程がそろう", "全体テスト計画の合格の基準を満たす",
                  "外部結合テストの結果", "開発側の PM の確認")),
    (("内部結合",), ("作るシステムの内部で完結する機能どうし・業務のまとまりの間のつながりを確認する", "対象の機能が単体テストに合格し、確認して反映済",
                  "全体テスト計画の合格の基準を満たす", "内部結合テストの結果", "開発側の PM の確認")),
    (("結合",), ("機能どうし、外部のシステムとのつながりを確認する", "対象の機能が単体テストに合格し、確認して反映済",
                "全体テスト計画の合格の基準を満たす", "結合テストの結果", "開発側の PM の確認")),
    (("提案", "契約", "企画"), ("見積と提案をまとめ、範囲・費用・進め方を合意する", "発注元の要望（RFP・議事録など）がそろう",
                        "契約の締結", "提案書・見積書・契約書", "発注元の決裁")),
    (("要件",), ("業務要件・機能要件・非機能要件・PJ の計画を決める", "発注元の要望（RFP・議事録など）がそろう",
                "原本がそろい、自動の確認で誤りが 0 件", "要件定義書・PJ 計画書", "発注元の確認")),
    (("基本設計",), ("業務ごとの機能・画面・帳票・外部 IF・データを決める", "要件定義の入口の確認を通る",
                  "指摘が完了し、要件との対応に抜けが無い", "基本設計書・内部結合と外部結合のテスト仕様書", "発注元の確認")),
    (("詳細設計",), ("実装できる粒度まで決め、仕様にする", "対象の業務の基本設計が確認済", "設計のレビューを通り、仕様を確定できる",
                  "詳細設計書・単体テスト仕様書・仕様", "仕様の確定の承認")),
    (("設計",), ("業務ごとの機能・画面・帳票・外部 IF・データを決め、実装できる粒度の仕様にする", "要件定義の入口の確認を通る",
               "設計のレビューを通り、仕様を確定できる", "基本設計書・詳細設計書・テスト仕様書・仕様", "仕様の確定の承認")),
    (("実装", "開発", "製造"), ("テストを先に作り、実装してレビューする", "対象の機能の仕様が確定済で、開発の環境がある",
                        "テストが全て成功し、レビューが基準以上", "ソースコード・テスト・エビデンス", "開発側の承認")),
    (("テスト",), ("全体テスト計画の観点で確認する", "前の工程の出口を満たす", "全体テスト計画の合格の基準を満たす", "テストの結果", "発注元の確認")),
]
# 大日程が無いときの工程の表: フェーズの原本の要件定義から移行まで（tools/wbs_phases.py。原本の順と名前）
FIRST_STAGE, LAST_STAGE = "要件定義", "移行"


def generic_stages() -> list[str]:
    import wbs_phases
    names = wbs_phases.targets(wbs_phases.load_phases())
    return names[names.index(FIRST_STAGE):names.index(LAST_STAGE) + 1]


GENERIC_STAGES = generic_stages()


def _stage_row(name: str) -> dict:
    hit = next((v for words, v in STAGE_KINDS if any(w in name for w in words)), ("", "", "", "", ""))
    return dict(zip(("stage", "work", "entry", "exit", "outputs", "approve"), (name, *hit)))


def phase_names(plan: dict) -> list[str]:
    """大日程（master_schedule）のフェーズの名前の並び。"""
    ms = plan.get("master_schedule") if isinstance(plan, dict) else None
    return [_s(p.get("name")) for p in _rows(ms.get("phases") if isinstance(ms, dict) else None) if _s(p.get("name"))]


ENVIRONMENTS: list | None = None   # 案件のインフラ方針の環境（render.py・render_slides.py が use_origins で入れる。None・空なら汎用の 4 環境）


def infra_environments(root: pathlib.Path) -> list[dict]:
    """インフラ方針（infra-policy.yaml）の environments。無ければ空。"""
    import infra_docs
    p = pathlib.Path(root) / infra_docs.POLICY_PATH
    if not p.exists():
        return []
    try:
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return []
    return _rows(d.get("environments") if isinstance(d, dict) else None)


def use_origins(root: pathlib.Path, documents: list | None = None) -> None:
    """節の既定が引く案件の原本（目録の文書の並びと、インフラ方針の環境）を入れる。"""
    global CATALOG, ENVIRONMENTS
    CATALOG = documents or catalog_docs(root)
    ENVIRONMENTS = infra_environments(root)


def _env_rows(envs: list[dict]) -> list[dict]:
    """インフラ方針の環境の行 → 開発計画の環境の行。反映の順に入らない環境（反映元が無く、どの環境の反映元でもない）は破線にする。"""
    used = {_s(e.get("promote_from")) for e in envs} - {""}
    return [{"env": _s(e.get("name")), "use": _s(e.get("role")), "tools": _s(e.get("place")), "data": _s(e.get("data")),
             "deploy": _s(e.get("approval")),
             "optional": bool(used) and not _s(e.get("promote_from")) and _s(e.get("id")) not in used} for e in envs]


def _norm_name(v) -> str:
    import re
    return re.sub(r"（[^）]*）|\([^)]*\)|\s", "", _s(v))


def origin_gaps(plan: dict, environments: list | None = None) -> list[str]:
    """開発計画に書いた工程・環境が、大日程のフェーズ・インフラ方針の環境と食い違う所。手元と CI は開発の道具なので比べない。"""
    d = plan.get(DEV_ROOT) if isinstance(plan, dict) else None
    out = []
    for conf, key, label, origin, source in (
            ("stages", "stage", "工程", phase_names(plan), "大日程のフェーズ"),
            ("environments", "env", "環境", [_s(e.get("name")) for e in environments or []], "インフラ方針の環境")):
        items = _rows(((d or {}).get(conf) or {}).get("items") if isinstance((d or {}).get(conf), dict) else None)
        if not items or not origin:
            continue
        mine = [_s(r.get(key)) for r in items if not (conf == "environments" and _norm_name(r.get(key)).startswith(("手元", "CI")))]
        a, b = {_norm_name(x) for x in mine}, {_norm_name(x) for x in origin}
        missing, extra = [x for x in origin if _norm_name(x) not in a], [x for x in mine if _norm_name(x) not in b]
        if missing or extra:
            parts = ([f"開発計画に無い{source}: {'・'.join(missing)}"] if missing else []) + \
                    ([f"{source}に無い{label}: {'・'.join(extra)}"] if extra else [])
            out.append(f"開発計画の{label}が{source}と食い違う（{'。'.join(parts)}）。書いた行を消せば原本から引く")
    return out


def dev_default(conf: str, plan: dict) -> dict:
    """開発計画の節の既定（このハーネスが実際に行う進め方）。開発の方針（approach）は案件が決めるので既定を持たない。"""
    reg = _meeting(plan, "定例", "定例の会議")
    freq = next((_s(m.get("frequency") or m.get("cadence")) for m in _rows(plan.get("meetings") if isinstance(plan, dict) else None)
                 if _s(m.get("name")) == reg), "")
    if conf == "stages":
        return {"policy": "前の工程の出口を満たしてから次の工程に進む。仕様の確定の後に変えるときは、版を上げて影響する範囲を直す",
                "items": [_stage_row(n) for n in phase_names(plan) or GENERIC_STAGES]}
    if conf == "team":
        return {
            "policy": "作った者と別の者が確かめる。承認・受入・期待値の変更は、下の表の決める人が判断する",
            "escalate": "同じ検査に 3 回失敗した作業は、別の者に引き継ぐ。それでも通らないときは作業を止めて、開発側の PM が判断する",
            "split": [
                {"work": "要件と設計の文書を書く", "maker": "聞き取りと回答をもとに書き、自動の検査を通す", "checker": "内容の抜けと食い違いを確認して指摘する",
                 "decide": "開発側の PM・発注元"},
                {"work": "テストとコードを書く", "maker": "テストを先に作り、実装して検査を行う", "checker": "差分とエビデンスを確認する", "decide": "開発側"},
                {"work": "レビュー", "maker": "指摘を直し、直した内容を返す", "checker": "観点ごとに採点して指摘を書く", "decide": "開発側"},
                {"work": "検査・テストの期待値の変更", "maker": "理由と変更の案を出す", "checker": "要件と仕様に照らして確認する", "decide": "開発側の PM"},
                {"work": "承認・基準の版への反映・本番への反映", "maker": "確認の材料をそろえる", "checker": "内容を確認する", "decide": "開発側・発注元"},
            ],
        }
    if conf == "standards":
        rows = [("名前の付け方", "業務・機能・画面の名前は業務の用語の複合名詞。テーブルの物理名は英小文字のスネークケース・単数形",
                 "命名と設計の標準の定義", "自動の検査"),
                ("データ設計", "共通のカラム・履歴の持ち方・第 3 正規形", "データ設計の標準の定義", "自動の検査とレビュー"),
                ("コード", "設計のモジュール構成の層と依存の向きに従い、確定していない技術を使わない", "リポジトリのコーディング規約", "レビュー"),
                ("画面", "携帯の幅・キーボードの操作・色の対比に対応する", "リポジトリの画面の規約", "画面の見かけの検査とレビュー"),
                ("テスト", "単体テスト仕様の 1 パターンを 1 テストにし、期待値は仕様から写す", "リポジトリのテストの規約",
                 "仕様との対応の自動検査。確定した期待値は変えられない仕組み"),
                ("秘密情報と個人情報", "認証情報と個人の情報をリポジトリに置かない。本番への反映は自動の流れだけが行う", "リポジトリのセキュリティ規約",
                 "操作を止める仕組みとレビュー"),
                ("技術スタック", "開発の環境は Ubuntu と Docker、データベースは PostgreSQL。ほかは要件に合わせて選び、版を固定する",
                 "設計の技術スタック", "レビューと決定の記録")]
        return {"policy": "決まりはリポジトリで版を管理し、自動で判定できるものは検査で守らせる",
                "items": [dict(zip(("target", "standard", "where", "check"), r)) for r in rows]}
    if conf == "environments":
        items = _env_rows(ENVIRONMENTS or []) or [
            {"env": "手元（開発）", "use": "実装と単体テスト", "tools": "Ubuntu・Docker（compose・devcontainer）", "data": "架空のテストデータ",
             "deploy": "作業用の分岐で作業し、確認を受けて反映する"},
            {"env": "自動テスト", "use": "変更のたびの自動テストと検査", "tools": "GitHub Actions", "data": "架空のテストデータ",
             "deploy": "変更を出すたびと、基準の版への反映のたびに自動で実行"},
            {"env": "PoC（簡易の公開）", "use": "発注元との早い確認", "tools": "Vercel（アプリ）・Neon（PostgreSQL）", "data": "架空のデータ",
             "deploy": "環境の準備を確認してから、開発側が反映を起動する", "optional": True},
            {"env": "本番", "use": "稼働", "tools": "AWS（構成の定義は版を管理する）", "data": "本番のデータ（移行したデータ）",
             "deploy": "開発側が起動し、環境の承認の後に自動で反映する"}]
        return {
            "policy": "実装と単体テストは手元の環境で行い、外の環境への反映は開発側が起動して承認を得たときだけにする。本番のデータは開発と自動テストに使わない。移行データの写しは移行のリハーサルと受入テストにだけ使い、見られる人を限って、終わったら消去する",
            "items": items,
            "tools": [{"use": "ソースと変更の管理", "tool": "GitHub", "version": "—"},
                      {"use": "自動テストと検査", "tool": "GitHub Actions・pytest・pytest-bdd・Playwright（画面の通し）", "version": "設計の技術スタックで固定する"}],
        }
    if conf == "source":
        rows = [("作業用の分岐を作る", "作る者", "最新の基準の版から作業用の分岐を作る", "—"),
                ("テストと実装", "作る者", "テストを先に作り、実装する", "新しいテストの失敗を確認してから実装する"),
                ("自動の検査", "手元と自動テストの環境", "テストと、仕様との対応を検査する", "全て成功"),
                ("レビュー", "作った者と別の者", "仕様・セキュリティ・品質の 3 観点で採点する", "各観点 0.85 以上（1.00 満点）"),
                ("差分の確認と承認", "開発側", "変更の差分とエビデンスを確認する", "承認 1 件以上"),
                ("基準の版への反映", "作る者", "作業用の分岐を基準の版に反映する", "下の表の条件を満たす")]
        return {"policy": "原本・コード・仕様は版を管理するリポジトリに置き、変更は全て作業用の分岐と承認を通す。基準の版を直接は直さない",
                "branch": "作業は最新の基準の版から作った作業用の分岐で行う。分岐の名前は作業の種類・日付・内容（例 build/2027-06-01-order）",
                "flow": [dict(zip(("step", "who", "what", "condition"), r)) for r in rows],
                "merge": [{"condition": "自動のテストと検査が全て成功している", "how": "自動テストの結果"},
                          {"condition": "3 観点のレビューが各 0.85 以上（1.00 満点）である", "how": "変更の記録に残した点数"},
                          {"condition": "作った者と別の者の承認が 1 件以上ある", "how": "リポジトリの保護の設定"},
                          {"condition": "仕様とテストの期待値を実装に合わせて変えていない", "how": "差分の確認（確定した期待値は仕組みで止める）"},
                          {"condition": "秘密情報と個人情報を含まない", "how": "操作を止める仕組みとレビュー"}]}
    if conf == "progress":
        rows = [("予定と実績", "作業ごとの予定・実績・遅れ", "WBS（DOC-P02）", "作業した者が記入し、開発側の PM が確認する", "毎週"),
                ("機能ごとの開発の状況", "やり直しの回数・残る項目・失敗の内容", "変更の記録と作業の票", "作る者", "作業の区切りごと"),
                ("問合せと課題", "回答待ちと対応の状況", "問合せ一覧・課題管理簿", "開発側の PM", reg),
                ("進み具合の報告", "予定との差、遅れの理由と対策", reg, "開発側の PM から発注元へ", freq or reg)]
        return {"policy": "進み具合は WBS の予定と実績で管理し、定例の会議で報告する",
                "delay": "予定より遅れる見込みは、エスカレーションの段の基準で上げる。同じ検査の失敗が続くときは「開発の進め方の決まり」の基準で上げる",
                "items": [dict(zip(("what", "content", "tool", "who", "when"), r)) for r in rows]}
    if conf == "quality":
        rows = [("単体テスト", "テストの成功率", "100%", "自動テスト", "失敗が 0 件"),
                ("単体テスト", "単体テスト仕様との対応", "全てのパターンにテスト", "自動の対応の検査", "対応の無いパターンが 0 件"),
                ("レビュー", "仕様・セキュリティ・品質の点", "各 0.85 以上（1.00 満点）", "作った者と別の者が採点", "基準に満たないものは直して採点し直す"),
                ("受入", "要件とテストの対応", "全ての要件にテスト", "エビデンスの対応表", "対応の無い要件が 0 件")]
        return {"policy": "作る手段と確認する手段を分ける。テストの期待値は要件と仕様から決め、実装する者は変えない。受入は発注元が判断する",
                "goals": [dict(zip(("stage", "metric", "target", "measure", "judge"), r)) for r in rows]}
    if conf == "release":
        rows = [("アプリ（受入した版）", "受入の完了の後", "受入のエビデンスがそろう", "開発側", "本番への反映の流れ"),
                ("環境と構成の定義", "本番への反映の前", "環境の準備が反映済である", "開発側", "本番への反映の流れ"),
                ("移行ツールと移行の手順", "移行リハーサルの前", "移行の手順と照合の方法が決まっている", "開発側", "移行のリハーサル"),
                ("運用の手順と保守の体制", "稼働の前", "引き継ぎの内容を受け取る側が確認済", "開発側", "稼働後の体制")]
        return {"policy": "本番に反映するのは受入を終えた版だけにし、反映は自動の流れが行い、環境ごとに人が承認する",
                "handover": [dict(zip(("what", "when", "condition", "from", "to"), r)) for r in rows]}
    return {}


CATALOG: list | None = None   # 目録の文書の並び（render.py・render_slides.py が案件の目録を入れる。None なら汎用版の目録を読む）


def catalog_docs(root: pathlib.Path | None = None) -> list[dict]:
    """root の目録（案件の様式とテーラリングを重ねたもの）の文書。"""
    import render_forms
    docs = render_forms.load_catalog(pathlib.Path(root))[0].get("documents") if root else None
    return docs or render_forms.load_catalog(DP_ROOT)[0].get("documents") or []   # 目録の無い根は汎用版の目録


def level_pairs() -> dict[str, str]:
    """テストの段のフォルダ → V 字で対になる左の工程（フェーズの原本の pairs_with。tools/wbs_phases.py）。"""
    import wbs_phases
    folders = DP.LEVELS.get("T", ("", {}))[1]
    return {folders.get(_s(p.get("name")), _s(p.get("name"))): _s(p.get("pairs_with"))
            for p in wbs_phases.load_phases(DP_ROOT) if p.get("test") and _s(p.get("pairs_with"))}


def layout_rows(docs: list[dict]) -> list[dict]:
    """フォルダ構成と配置の行。置き場所は tools/deliverable_paths.py の関数から引く。発注元に見せる文書だけ（社内の文書・作らない文書・廃止は除く）。
    設計とテストは段のフォルダ（31-基本設計・41-単体テスト…）ごとの行にし、テストの段には V 字で対になる工程を添える。"""
    groups: dict[str, list[str]] = {}
    review = None
    for d in docs:
        if not isinstance(d, dict) or d.get("status") == "廃止" or tailor.excluded(d) or not tailor.published(d):
            continue
        if d.get("builtin") == "review":
            review = d
            continue
        if not DP.stage_dir(d):   # 直下の成果物一覧は、下の方針の文に書く
            continue
        name = _s(d.get("name"))
        if d.get("supplement"):   # 公的な様式の写しは、様式の名前を省いて 1 行に収める
            name = re.sub(r"（[^）]*）", "", name) + "（公的な様式）"
        folders = [DP.join(DP.stage_dir(d), DP.level_dir(d))]
        if d.get("per_level"):   # 段ごとに 1 ファイルの文書は、テストの段の全部のフォルダに載る
            import wbs_phases
            folders = [DP.level_doc_dir(d, p["name"]).rsplit("/", 1)[0] for p in wbs_phases.load_phases(DP_ROOT) if p.get("test")]
        for folder in folders:
            groups.setdefault(folder, []).append((_s(d.get("id")), name))
    own = {v: k for k, v in DP.STAGES.items()}

    def some(folder, docs_):   # 全部を並べると行が長くなり、表が何枚にも割れる。先の 3 つと件数だけを出し、全部は成果物一覧で見る
        names = [n for _, n in sorted(docs_)]
        if len(names) <= 4:
            return "・".join(names)
        # ID の工程の文字と違うフォルダに置く文書（インフラの文書を phase の工程に置く等）は、どこにあるか分かるよう名前を出す
        letter = own.get(folder.split("/")[0], "")
        guests = [n for i, n in sorted(docs_) if letter and not i.startswith(f"DOC-{letter}") and n not in names[:3]]
        return f"{'・'.join(names[:3])} ほか {len(names) - 3} 件" + (f"（{'・'.join(guests)}を含む）" if guests else "")
    pairs = level_pairs()

    def pair(k):
        left = pairs.get(k.split("/")[-1])
        return f"（{left}と対）" if left else ""
    rows = [{"folder": f"{DP.join(DP.OUT, k)}/", "docs": some(k, groups[k]) + pair(k)} for k in sorted(groups)]
    if review is not None:
        place = DP.join(DP.OUT, "{工程}", "{段}", "{文書のフォルダ}", DP.REVIEW)
        rows.append({"folder": f"{place}/", "docs": f"{_s(review.get('name'))}（成果物ごとに 1 ファイル。{{段}} は設計とテストだけ）"})
    return rows


def slide_layout_rows(rows: list) -> list[list[str]]:
    """スライド用のフォルダ構成の行（[フォルダ, 置く文書]）。段のフォルダ（31-基本設計・41-単体テスト…）の行は、工程のフォルダの 1 行にまとめ、
    段のフォルダの名前を並べる（スライドは要約。段ごとの行と置く文書は文書の表に残す。段ごとのままだと表が 3 枚に割れる）。"""
    out: list[list[str]] = []
    merged: dict[str, list[str]] = {}
    head = DP.OUT + "/"
    for r in rows:
        folder, docs = str(r[0]), str(r[1])
        parts = folder[len(head):].strip("/").split("/") if folder.startswith(head) else []
        if len(parts) == 2 and parts[0] in {DP.STAGES[k] for k in DP.LEVELS}:
            key = f"{head}{parts[0]}/"
            if key not in merged:
                merged[key] = []
                out.append([key, ""])
            merged[key].append(parts[1])
            continue
        out.append([folder, docs])
    for r in out:
        if r[0] in merged:
            r[1] = "段ごとのフォルダ: " + "・".join(merged[r[0]])
    return out


def doc_control_default(plan: dict) -> dict:
    """文書管理の節の既定。"""
    docs = CATALOG if CATALOG is not None else catalog_docs()
    sample = next((d for d in docs if isinstance(d, dict) and d.get("id") == "DOC-P01"), {"id": "DOC-P01", "name": "PJ 計画書"})
    path = DP.join(DP.OUT, DP.doc_file(sample, "html"))
    unit = "工程のフォルダの下の、文書ごとのフォルダ" if hasattr(DP, "REVIEW") else "工程ごとのフォルダ"   # 1 文書 1 フォルダの組み替えの後
    return {
        "structure_policy": f"成果物は{unit}に置き、最新の版は 1 か所だけに置く。直すときは docs/ の原本を直して作り直す。"
                            f"置き方の例: {path}。全部の置き場所は成果物一覧にある",
        "history": "版・日付・変更の概要・承認者を、各文書の末尾と Excel の「改版履歴」のシートに載せる。"
                   "変更の概要には、変えた箇所と理由（決定・問合せ・指摘の ID）を書く。改訂では、関連する文書も合わせて直す。"
                   f"承認の版から内容を変えた文書は、次の承認まで「{REV.label(2, draft=True)}」のように案を付けて示す。"
                   "改訂の種別（内容の改訂か誤字・体裁だけか）・理由・承認者は、改版の記録に書く（経路は表「改訂の承認の経路」）",
        "layout": layout_rows(docs),
        "numbering": REV.version_rules(),
        "route": REV.route_rules(),
        "naming": [
            {"part": "全体の形", "rule": "{成果物 ID}_{名前}.{拡張子}", "example": f"{DP.file_stem(sample)}.pptx"},
            {"part": "成果物 ID", "rule": "DOC- の後の 1 文字が工程、続く番号が文書の番号", "example": f"{_s(sample.get('id'))[4:]}（P は PJ 管理の工程）"},   # 成果物 ID の全体は描く側で文書名に置き換わる
            {"part": "名前", "rule": "文書の名前から括弧の中と記号を除く", "example": DP.file_part(sample)},
            {"part": "版と日付", "rule": "ファイル名に入れない（名前が変わると参照と履歴が切れるため）", "example": "版は表紙と成果物一覧に出す"},
        ],
        "retention": [
            {"target": "承認した版と原本", "where": "版を管理するリポジトリ（変更の履歴を含む）と共有の場", "period": "契約で定める期間。定めが無ければ保守の契約の終了まで",
             "dispose": "期間の後に、発注元の同意を得て削除する"},
            {"target": "承認の前の案", "where": "リポジトリの変更の履歴", "period": "承認した版と同じ", "dispose": "個別には廃棄しない"},
            {"target": "環境に置くデータ（移行データの写し・匿名にしたデータ）", "where": "使う環境。見られる人を限る",
             "period": "移行のリハーサルと受入テストの完了まで", "dispose": "環境から消去して、記録を残す"},
            {"target": "作らなくなった文書", "where": "目録で廃止にし、ファイルは変更の履歴に残す", "period": "承認した版と同じ", "dispose": "廃止の理由を記録する"},
            {"target": "発注元から受け取った資料", "where": "見られる人を限った共有の場", "period": "契約の終了まで", "dispose": "返却か削除をして、記録を残す"},
        ],
        "access": [
            {"who": "発注元の決裁者・PM・担当", "range": "共有の場に置く客先向けの成果物", "can": "閲覧・指摘の記入・承認"},
            {"who": "開発側の PM と担当", "range": "成果物と原本の全部", "can": "作成と変更（作業用の分岐と承認を通す）"},
            {"who": "開発側の PM", "range": "アクセス権の一覧", "can": "権限の付与と削除（参画と離任のたびに見直す）"},
            {"who": "上記以外の人", "range": "なし", "can": "発注元の同意がある場合に限り、必要な文書だけを渡す"},
        ],
        "boundary": [
            {"target": "文書のレビューと完了", "section": "節「レビュー管理」", "version": "完了の後に内容を変えるときは版を上げる"},
            {"target": "原本・プログラム・環境の構成", "section": "節「構成管理」", "version": "構成管理の版の付け方"},
            {"target": "作業用の分岐と承認（変更の流れ）", "section": "章「開発計画」の節「ソースの構成管理と変更の流れ」", "version": "版は付けず、基準の版に反映する条件で管理する"},
        ],
    }


def mgmt_conf(skey: str, plan: dict) -> dict:
    """節の中身。課題管理・リスク管理と開発計画は既定に原本（management.issues・risks、development.*）を重ねる（書いた項目が勝つ。台帳は項目ごと）。"""
    spec = next((s for s in SECTIONS if s["key"] == skey), None)
    if spec is not None and spec.get("group") == "development":
        d = plan.get(DEV_ROOT) if isinstance(plan, dict) else None
        sec = (d or {}).get(spec["conf"]) if isinstance(d, dict) else None
        sec = sec if isinstance(sec, dict) else {}
        out = {**dev_default(spec["conf"], plan), **{k: v for k, v in sec.items() if not empty(v)}}
        ko = plan.get("_kickoff") if isinstance(plan, dict) else None   # PJ 開始前の取り決めの開発方式（tools/kickoff.py。書いた行が勝つ）
        if spec["conf"] == "approach" and isinstance(ko, dict) \
                and not any(_s(r.get("item")) == "開発方式" for r in _rows(out.get("items"))):
            import kickoff
            row = kickoff.method_row(ko)   # 合意していなければ未合意の印、対象外なら出さない
            if row:
                out["items"] = [row] + _rows(out.get("items"))
        return out
    m = plan.get("management") if isinstance(plan, dict) else None
    sec = (m or {}).get((spec or {}).get("data", skey)) if isinstance(m, dict) else None
    sec = sec if isinstance(sec, dict) else {}
    if skey == "documents":
        return {**doc_control_default(plan), **{k: v for k, v in sec.items() if not empty(v)}}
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
        {"_no": "5", "_who": r["author"], "_text": "完了の後に内容を変えるときは、版数を上げて改版履歴に書き、もう一度 1 から回す",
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


def esc_side(sh: dict, side_of) -> str:
    """エスカレーションの図の側。所属（side）の無い人は、文字で書いた人と同じく役割の「開発側」の語で置く
    （図は 2 つの側の並び。体制図は推さずに置かず、検査 PK7 が知らせる。台帳に残す）。"""
    sd = _s(side_of(sh))
    if sd == "所属が未記入":
        sd = "開発側" if "開発側" in _s(sh.get("role")) else "発注元"
    return sd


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
                    nodes[k] = {"key": k, "label": _s(name(k)), "side": esc_side(sh, side_of), "tier": esc_tier(_s(sh.get("role")))}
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
        sd = esc_side(sh, side_of)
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
    if (skey, tkey) in (("dev_stages", "items"), ("dev_source", "flow")):   # 順の番号（図の箱の番号と同じ）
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


PERSON_COLS = {"who", "from", "to", "_who", "decide"}   # 人の列（表の升では呼び名の文字にする。リンクの札は長い名前で隣の列にはみ出す）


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
    if skey == "review":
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
    if skey == "communication" and isinstance(plan.get("_kickoff"), dict):   # PJ 開始前の取り決め（tools/kickoff.py が添える）
        import kickoff
        tr, mr = kickoff.tool_rows(plan["_kickoff"]), kickoff.minutes_rows(plan["_kickoff"])
        if tr:
            out.append(("h", "使うツール"))
            out.append(("table", ["区分", "ツール", "使い方", "環境"], [[r["kind"], r["name"], r["use"], r["owner"]] for r in tr]))
        if mr:
            out.append(("h", "議事録の承認"))
            out.append(("table", ["項目", "決め"], [[r["item"], r["rule"]] for r in mr]))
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
    if skey == "review" and isinstance(plan.get("_kickoff"), dict):   # 取り決めのレビューの期限（客先と合意する期限。独立レビュー S2）
        import kickoff
        rr = kickoff.review_rows(plan["_kickoff"])
        if rr:
            out.append(("h", "客先レビューの期限"))
            out.append(("table", ["項目", "決め"], [[r["item"], r["rule"]] for r in rr]))
    if skey == "quality" and len(out) > (1 if with_read else 0):   # 書いてあるときだけ（空の節の「まだ書いていない」を消さない）
        out.append(("note", QUALITY_FINDINGS_NOTE))
    if spec.get("note") and len(out) > (1 if with_read else 0):
        out.append(("note", spec["note"]))
    if len(out) == (1 if with_read else 0):
        out.append(("empty", f"{spec['title']}はまだ書いていない"))
    return out


def has_management(plan: dict) -> bool:
    return isinstance(plan, dict) and isinstance(plan.get("management"), dict) and any(
        not empty(v) for v in plan["management"].values())


# ---------------------------------------------------------------- HTML
def section_html(key: str, plan: dict, esc, table, figure=None, name=None, group: str | None = None) -> str:
    """HTML の節。key は project_goals か management か development。table は render.py の表（値の ID はリンク・人は呼び名）。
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
    if key in ("management", DEV_ROOT):
        out = []
        group = "development" if key == DEV_ROOT else group
        for i, s in enumerate([s for s in SECTIONS if s.get("group") == group], 1):
            out.append(f'<h4 id="pj-{esc(s["key"].replace("_", "-"))}">{i}. {esc(s["title"])}</h4>')
            parts = section_parts(s["key"], plan, name=name)
            out.append(emit(parts[:1]))
            if s.get("figure") and figure is not None and not any(p[0] == "empty" for p in parts):
                out.append(figure(s["figure"]))
            out.append(emit(parts[1:]))
        return "".join(out)
    return ""


HTML_KEYS = {"project_goals", "management", DEV_ROOT}


# ---------------------------------------------------------------- 開発計画の図（工程・環境・変更の流れ。HTML と PowerPoint で同じ並び）
DEV_FIGS = {"dev_stages": "dev_stages", "dev_environments": "dev_environments", "dev_change_flow": "dev_source",
            "doc_versions": "documents"}   # 箱を左から右へ並べる図（版数の上げ方も同じ描き方）
DEV_ROW_MAX = 6   # 1 段に並べる箱の上限。多いとき（大日程のフェーズが多い案件の工程の図）は 2 段に分ける


def dev_flow(kind: str, plan: dict, name=None) -> dict:
    """図の中身。{"title", "desc", "boxes": [{"head", "sub", "under": [文], "dashed"}], "legend": [(種類, 説明)]}。箱は左から右へ進む順。
    name は人の列（who）の呼び名にする関数。"""
    name = name or _join
    skey = DEV_FIGS[kind]
    tkey = {"dev_change_flow": "flow", "doc_versions": "numbering"}.get(kind, "items")
    boxes, legend = [], []
    for r in section_rows(skey, tkey, plan):
        if kind == "dev_stages":
            under = [f"出口: {_join(r.get('exit'))}" if not empty(r.get("exit")) else "出口: 未定",
                     f"承認: {_join(r.get('approve'))}" if not empty(r.get("approve")) else "承認: 未定"]
            boxes.append({"head": f"{r.get('_no', '')} {_join(r.get('stage'))}", "sub": "", "under": under, "dashed": False})
        elif kind == "dev_environments":
            under = [f"{lab}: {_join(r.get(k))}" for k, lab in (("data", "データ"), ("deploy", "反映")) if not empty(r.get(k))]
            boxes.append({"head": _join(r.get("env")), "sub": _join(r.get("use")), "under": under, "dashed": bool(r.get("optional"))})
        elif kind == "doc_versions":
            under = [f"{lab}: {_join(r.get(k))}" for k, lab in (("kind", "種類"), ("approve", "承認")) if not empty(r.get(k))]
            boxes.append({"head": _join(r.get("head") or r.get("version")), "sub": "", "under": under, "dashed": bool(r.get("optional"))})
        else:
            who = r.get("who")
            under = [f"条件: {_join(r.get('condition'))}"] if not empty(r.get("condition")) and _join(r.get("condition")) != "—" else []
            boxes.append({"head": f"{r.get('_no', '')} {_join(r.get('step'))}", "sub": "" if empty(who) else str(name(who)),
                          "under": under, "dashed": False})
    n = len(boxes)
    if kind == "dev_stages":
        title, desc = "工程の流れと、各工程の出口と承認", f"開発の工程の流れ。{n} 工程。工程ごとの出口の条件と承認を箱の下に書く。"
        legend = [("box", "工程（番号は下の表の順）"), ("line", "出口と承認を満たして次の工程へ")]
    elif kind == "dev_environments":
        title, desc = "環境の分け方と反映の順", f"開発の環境の分け方。{n} 環境。環境ごとの用途・データ・反映の仕方。"
        legend = [("box", "環境"), ("line", "反映が進む順")] + \
                 ([("out", "反映の順の外の環境（試し・待機・写し）")] if any(b["dashed"] for b in boxes) else [])
    elif kind == "doc_versions":
        title, desc = "版数の上げ方", f"文書の版数の上げ方。{n} つの版と、その種類と承認。"
        legend = [("box", "版"), ("line", "承認を経て次の版へ")] + ([("out", "発注元の承認を通さない版（開発側の PM が承認）")] if any(b["dashed"] for b in boxes) else [])
    else:
        title, desc = "変更の流れ（作業用の分岐から基準の版への反映まで）", f"変更の流れ。{n} 段。段ごとの担当と、次へ進む条件。"
        legend = [("box", "段（番号は下の表の順）"), ("line", "条件を満たして次の段へ")]
    return {"title": title, "desc": desc, "boxes": boxes, "legend": legend}


def has_development(plan: dict) -> bool:
    return isinstance(plan, dict) and isinstance(plan.get(DEV_ROOT), dict) and any(not empty(v) for v in plan[DEV_ROOT].values())


def check_dev(plan: dict, release: str | None = None, checklist: dict | None = None,
              environments: list | None = None) -> list[tuple[str, str, str]]:
    """[(level, code, msg)]。O3 開発計画（plan.yaml の development）。無い・開発の方針の空き・理由の無い行は警告。知らない節の名前はエラー。"""
    out: list[tuple[str, str, str]] = []
    if not isinstance(plan, dict):
        return out
    d = plan.get(DEV_ROOT)
    if d is None or d == {}:
        return [("warn", "O3", "開発計画（development）が無い。開発の方針（方式・手法）を書く。ほかの節は既定の進め方が出るので、案件で変える所を書く")]
    if not isinstance(d, dict):
        return [("error", "O3", "開発計画（development）の形が違う（節の名前 → 中身 の辞書にする）")]
    for k, v in d.items():
        if k not in DEV_KEYS:
            out.append(("error", "O3", f"開発計画に知らない節「{k}」がある（使える節: {'・'.join(DEV_KEYS)}）"))
        elif not empty(v) and not isinstance(v, dict):
            out.append(("error", "O3", f"開発計画の節「{k}」の形が違う（項目の名前 → 中身 の辞書にする）"))
    out += [("warn", "O3", m) for m in origin_gaps(plan, environments)]
    for it in (checklist or {}).get("items") or []:
        if int(it.get("level", 1)) < 2 or not (it.get("key") or it.get("keys")):
            continue
        if not item_filled(plan, it):
            where = it.get("key") or "・".join(it.get("keys") or [])
            extra = f"（全行に「{it.get('field_label') or it['field']}」）" if it.get("field") else ""
            out.append(("warn", "O3", f"開発計画の記載事項「{it.get('chapter', '')} {it['name']}」が空{extra}。書く所: {where}"))
    return out


def load_dev_checklist(root: pathlib.Path) -> dict:
    return load_checklist(root, DEV_CHECKLIST)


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
def load_checklist(root: pathlib.Path, rel: str = CHECKLIST) -> dict:
    for base in (root, pathlib.Path(__file__).resolve().parent.parent):
        p = base / rel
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
                                "コミュニケーション・構成管理・文書管理・レビュー管理を書く"))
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
            out.append(("error", "O2", f"レビュー管理のフォルダに知らない段「{'・'.join(map(str, bad))}」がある"
                                       f"（使える段: {'・'.join(DEFAULT_FOLDERS)}。名前は値で変える）"))
    if isinstance(d, dict):
        bad = [_s(r.get("folder")) or f"{i} 段目（空）" for i, r in enumerate(_rows(d.get("flow")), 1) if _s(r.get("folder")) not in DEFAULT_FOLDERS]
        if bad:
            out.append(("error", "O2", f"レビュー管理の流れの置く先（folder）が {'・'.join(bad)}（使える段: {'・'.join(DEFAULT_FOLDERS)}）"))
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
    global CATALOG
    use_origins(root)
    p = root / PLAN
    plan = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}
    if a.check:
        import check_levels
        raw = check(plan or {}, a.release, load_checklist(root)) + \
            check_dev(plan or {}, a.release, load_dev_checklist(root), infra_environments(root))
        res = check_levels.grade_results(raw, a.release, root)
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
