#!/usr/bin/env python3
"""render — 原本の YAML を、文書の目録（docs/documents.yaml）の様式に流し込んで人が読む形を作る。

  python tools/render.py                  # deliverables/ に 文書ごとの HTML・Word（docx）・Excel と成果物一覧を書く（Git で管理する）
  python tools/render.py --check          # deliverables/ が原本の YAML と合っているか（合わなければ終了コード 1）
  python tools/render.py --root R --out O # テスト用

- 様式のファイル（Word・Excel）に流し込む文書は tools/render_forms.py が作る。公的な様式は templates/public/、
  案件の様式は docs/templates/（対応表は docs/templates/templates.yaml。同じ文書の id なら案件の様式が勝つ）
- 生成物は毎回同じ中身にする。「原本の日付」は原本の YAML の最終コミット日（コミット前は「未コミット」）

- どの YAML がどの文書のどの章になるかは、各 YAML の meta.renders_to が決める（harness-design §5）
- meta の無い YAML は、目録の expects（想定）で章に入れ、目次に「meta なし」と出す
- 置き場所: deliverables/ の直下に入口（index.html = 成果物一覧）と DOC-X01 の Excel。各文書はフェーズに沿う工程のフォルダ
  00-共通（X）・10-PJ管理（P）・20-要件定義（R）・30-設計（D）・40-テスト（T）・50-実装（B）・60-移行（目録の folder: migration）の下の
  文書ごとのフォルダ {成果物 ID}_{短い名前}/ に置く。インフラ（I）は目録の phase の工程。設計とテストは工程の下に段のフォルダ
  （31-基本設計・41-単体テスト…）を挟む（決まりは tools/deliverable_paths.py）。
  補足資料（目録の `supplement: true`。デジタル庁の様式に流し込んだ文書）は 00-共通/補足資料 に置き、成果物一覧と関連の図には出さない（オーナー指摘 99）
  同じ文書の HTML・Word・Excel は同じフォルダ。共通の CSS・JS は deliverables/assets/
- 入口（deliverables/index.html）には、成果物一覧と逆向きの目次（文書 → 章 → 元の YAML）を出す
- 表の ID は、定義のある行（id="id-{ID}"）へのリンクにする（同じ文書か、他の文書の HTML）
- HTML の色はテーマ（明るい・暗い）に追従する変数で描く。全体図（architecture.yaml）は SVG
- Word は python-docx で同じ構成を出す。全体図は Word に入れない（HTML を見る）
- ファイル名は {成果物 ID}_{名前}.{拡張子}（例 DOC-R01_業務要件定義書.docx）。版はファイル名に入れず、表紙と成果物一覧に出す
- 成果物一覧（DOC-X01。Excel と index.html の先頭の表）を目録から作る。凡例は目録の legend
- 体裁（表の列幅・Excel の折り返し・行の高さ・印刷・見出しの固定）は tools/doc_layout.py の既定。文書の layout で上書きする
- Excel の選択肢の列には docs/lists.yaml の一覧からプルダウンを付ける（目録の lists）
- 目録で split を持つ文書（システム要件定義書）は、原本にサブシステムの定義があれば全体の版とサブシステム別の版
  （{ID}-SS01 …）に分けて作る（tools/subsystems.py）。定義が無ければ 1 冊
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import html
import itertools
import pathlib
import posixpath
import re
import subprocess
import sys
import id_shapes

import source_yaml as yaml


import book_pool
import design_books as DB
import mig_design
import diagrams
import doc_map
import doc_map_grid as DMG
import estimate
import infra_docs
import import_base as IB
import inquiries as INQ
import line_breaks as LB
import origins
import people
import kickoff
import pj_manage
import plan_docs
import refs as REFS
import revisions as REV
import subsystems as SUBSYS
import tailor
import tech_fit
import wbs_uid
import deliverable_paths as DP
import doc_layout as DL
import doc_style as ST
import fig_zoom
import function_anchor
import made_files as MF
import render_forms

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE_DIRS = ("docs/00-project", "docs/01-requirements", "docs/02-design", "docs/03-operations")
CATALOG = "docs/documents.yaml"
TRACE = "_trace.html"   # 社内向け: 文書 → 章 → 元の YAML（人が読む面には原本の YAML を出さない）
OUT = DP.OUT
ENV_RECORD = "docs/00-project/environments.yaml"   # 環境の記録（インフラのチームが書き、tools/deploy_gate.py が読む）
OLD_OUTS = ("docs/rendered",)   # 前の置き場所。道具が作った物が残っていれば render が消す（移した旨を出す）
GENERATED = (".html", ".docx", ".xlsx", ".pptx", ".css", ".js")
VER_RE = __import__("re").compile(r"_v\d+案?(?=[.\s<\"]|$)")

TITLES = {
    "rfp-items.yaml": "RFP 項目一覧", "intake.yaml": "入力の整理表", "requests.yaml": "要望一覧",
    "glossary.yaml": "用語集", "stakeholders.yaml": "ステークホルダー一覧", "scope.yaml": "スコープ定義・未決",
    "inquiries.yaml": "問合せ一覧", "business-requirements.yaml": "業務要件", "functional-requirements.yaml": "機能要件",
    "nonfunctional-requirements.yaml": "非機能要件", "architecture.yaml": "アーキテクチャ", "tech-stack.yaml": "技術スタック",
    "plan.yaml": "PJ 計画", "risks.yaml": "課題・リスク管理表", "estimate.yaml": "見積もり", "functions.yaml": "機能一覧",
    "screens.yaml": "画面一覧", "batches.yaml": "バッチ一覧", "reports.yaml": "帳票一覧", "interfaces.yaml": "外部 IF 一覧",
    "crud.yaml": "CRUD マトリックス", "modules.yaml": "モジュール構成", "decisions.yaml": "決定の記録",
    "phases.yaml": "フェーズ完了台帳", "migration-runbook.yaml": "移行手順書", "changes.yaml": "変更管理台帳", "plan-reviews.yaml": "計画の見直し",
    "operations.yaml": "運用・保守設計", "ops-procedures.yaml": "運用手順", "user-manual.yaml": "操作マニュアル", "handover.yaml": "引継ぎ一覧",
    "test-results.yaml": "テスト結果",
    "acceptance-tests.yaml": "受入テスト",
}
render_forms.YAML_TITLES.update(TITLES)   # 文の中の「…yaml」を文書の中の名前に置き換える（人が読む面に YAML を出さない）
# 項目名の日本語の見出し（無いものはキーのまま出す）
LABELS = {
    "subsystem": "サブシステム",   # tools/subsystems.py（分けた版では名前で出す）
    "id": "ID", "name": "名前", "names": "名前の扱い（架空の印）", "title": "題名", "text": "本文", "kind": "種類", "source": "出典", "route": "行き先",
    "handling": "扱い", "reason": "理由", "requests": "要望", "target_roles": "対象", "process": "業務フロー",
    "problem": "課題", "change": "変えること", "as_is": "今", "to_be": "これから", "system_scope": "システムの範囲",
    "br": "業務要件", "fn": "機能要件", "nf": "非機能要件", "inputs": "入力", "outputs": "出力", "rules": "決まり",
    "volume": "量", "roles": "使う人", "exceptions": "例外", "category": "区分", "requirement": "要件",
    "target": "目標値", "measure": "測り方", "layer": "層", "choice": "選んだもの", "rejected": "捨てた案",
    "candidates": "候補", "question": "問い", "proposal": "推す案", "blocks": "止まるもの", "stage": "段",
    "due": "期限", "status": "状態", "answer": "回答", "reflected_to": "反映先", "term": "用語",
    "needed_by": "回答の要る時期", "answer_by": "回答する側", "scope_change": "範囲か費用が変わる", "cr": "変更管理の番号",
    "approved_file": "承認した中身の指紋", "approved_commit": "承認した時点の記録", "new_ids": "新しい機能の番号",
    "approved_vendor_login": "受託側の承認を記録した人", "approved_client_login": "発注元の承認を記録した人", "target_version": "入れる版",
    "rejected_side": "却下した側", "rejected_by": "却下した人", "rejected_on": "却下した日", "rejected_login": "却下を記録した人", "withdraws": "やめる変更",
    "case": "場合", "meeting": "会議体",
    "definition": "定義", "avoid": "避ける言い方", "customer_terms": "発注元の言い方", "maps_to": "対応するもの",
    "role": "役割", "inquiry": "問合せ", "decided_by": "決定", "decision": "決めたこと", "decided_on": "決めた日",
    "basis": "根拠", "affects": "影響する ID", "supersedes": "置き換えた決定", "owner": "担当", "response": "対応",
    "impact": "影響", "likelihood": "起こりやすさ", "effort_days": "工数（人日）", "assumptions": "前提",
    "wbs": "WBS", "task": "作業", "start": "開始", "end": "終了", "priority": "優先度", "description": "説明",
    "purpose": "目的", "terms": "用語", "context": "文脈", "depends_on": "依存", "next": "次", "screens": "画面",
    "apis": "API", "batches": "バッチ", "module": "モジュール", "steps": "手順", "actor": "誰が", "by": "誰が",
    "step": "手順", "tech": "技術", "default": "既定", "overview": "概要", "sizing": "規模", "item": "項目",
    "value": "値", "constraints": "制約", "in_scope": "対象", "out_of_scope": "対象外", "open": "未決",
    "team": "体制", "schedule": "日程", "change_control": "変更管理", "who": "誰", "loc": "場所", "file": "ファイル",
    "to": "行き先", "from": "元", "note": "注記", "count": "件数", "after": "後", "requester": "依頼した人",
    "trigger": "きっかけ", "sort": "並び", "when": "いつ", "meetings": "会議体", "peak": "ピーク", "where": "どこで",
    "kpi": "指標", "continuity": "業務の継続", "phase": "フェーズ", "dept": "部署", "location": "場所",
    "decides": "決めること", "interests": "関心", "related": "関連", "days": "日数", "per": "単位", "what": "何を",
    "frequency": "頻度", "items": "項目", "duty": "役目", "attendees": "出る人", "ref": "参照", "gate": "フェーズゲート",
    "unit": "単位", "uid": "変わらない印", "how": "どう", "states": "状態", "of": "対象", "order": "順", "transitions": "状態の遷移", "main_path": "普段の流れ",
    "date": "日付", "examples": "例", "rfp": "RFP", "transitions_note": "遷移の注記", "communication": "連絡の方法",
    "processes": "業務フロー", "method": "方法", "fn_count": "機能の数", "coefficients": "係数",
    "common_assumptions": "共通の前提", "assumed_total": "仮の合計", "dates": "日付", "decides_here": "ここで決めること",
    "deliverables": "成果物", "milestones": "マイルストーン", "quality": "品質", "subject": "状態を持つ単位",
    "deliverable": "成果物", "cadence": "頻度", "members": "出る人", "minutes": "議事録", "reviews": "レビュー",
    "from_candidate": "元の候補", "from_check": "点検の項目", "alternatives": "代案", "no": "番号",
    # 機能要件の守る原則（tools/function_anchor.py）
    "gap": "足りないテスト", "main_br": "主の業務要件", "number": "番号", "principle": "原則の番号", "principle_checks": "原則の確かめ方",
    "principles_retired": "やめた原則",
    # 2026-12-20 試しの作り直しで見出しに項目名が出ていた分（人が読む面に YAML の項目名を出さない）
    "label": "短い名前", "abbr": "略称", "part_of": "人数が含まれる元の行", "answered_on": "回答の日", "amount": "金額", "ar": "構成要素", "bp": "業務", "branch": "分岐",
    "cost_basis": "費用の根拠", "costs": "費用", "currency": "通貨", "day_rate": "1 人日の単価", "days_per_month": "1 か月の日数",
    "device": "端末", "env": "環境", "environments": "環境", "flow": "手順の流れ", "functions": "載る機能", "grade": "グレード",
    "level": "レベル", "means": "手段", "next_process": "次の業務", "outcome": "結果", "outcomes": "結果", "per_month": "月額",
    "phases": "業務の区分", "premises": "前提", "quantity": "数量", "result": "結果", "summary": "記載概要", "type": "種類",
    "unit_price": "単価", "unit_price_yen": "単価（円）", "unit_price_sen": "単価（千円）", "unit_price_usd": "単価（USD）", "amount_usd": "金額（USD）", "amount_sen": "金額（千円）", "monthly_sen": "月額（千円）", "unit_price_yen_per_month": "月の単価（円）", "users": "使う人", "years": "年数",
    "master_schedule": "大日程", "detail": "詳細", "people": "人", "numbers": "数", "values": "値", "list": "一覧",
    "map": "対応", "documents": "文書", "doc": "文書", "part": "章", "parts": "章", "key": "鍵", "keys": "鍵",
    "places": "拠点", "on_overview": "全体図に描く", "on_overview_note": "全体図に描かない理由",
    # PJ 開始前の取り決め（docs/00-project/kickoff.yaml）と、見積の社内の前提（estimate.yaml の pricing）
    "agile_checks": "契約前の確認", "agreed_on": "合意した日", "agreed_with": "合意した相手", "agreements": "合意の状態",
    "approve_within": "承認の期限", "attach": "置き場所と知らせ方", "overdue": "期限を過ぎたとき", "pm": "PJ 管理ツール",
    "revise_within": "指摘があったときの再提出", "pricing": "値付けの前提", "margin_rate": "利益率の想定", "cost_ratio": "原価の割合",
}
# 移行ツールの設計（migration-tools.yaml）を meta.renders_to で章に出したときの見出し（0.4.4）
LABELS.update({"dev_total": "開発費"})
LABELS.update({"fit": "置き場所で動くかの照らし", "fit_required": "照らしを全部の行に求める印", "fit_off": "照らしを求めない理由と承認"})   # tech-stack.yaml。文書には出さない（tech_fit.hidden）
LABELS.update({"input": "入力", "output": "出力", "errors": "エラー", "rerun": "やり直し", "verify": "検証の方法"})
LABELS.update({"work": "作業", "maker": "作る担当がすること", "checker": "確認する担当がすること", "decide": "決める人", "deploy": "反映の仕方", "object": "発注元の異議"})
# 原本のファイルごとの見出し（同じ項目名でも意味が違うもの。process は業務要件では業務フロー）
FILE_LABELS = {"migration-tools.yaml": {"process": "処理の手順"},
               "integration-tests.yaml": {"where": "行を絞る条件", "evidence": "手順ごとに取る記録", "db": "前後を取る DB の表", "log": "ログを取るか"},   # evidence の DB の欄（backlog 350）
               # fit（置き場所で動くかを照らす値）は文書に出さないので、空の原本の書き方の説明だけに使う
               "tech-stack.yaml": {"tech": "技術の番号と版（java@21 の形。表に無ければ other）", "at": "その技術を置く場所の番号（aws-ecs など）",
                                   "place": "この行が表す置き場所の番号（技術の行には書かない）", "none": "技術でも置き場所でもない理由（ほかの欄と一緒に書かない）"}}
# 受入テスト仕様書（DOC-T09。docs/02-design/06-tests/acceptance-tests.yaml）
FILE_LABELS["acceptance-tests.yaml"] = {"policy": "受入テストの進め方", "who": "受入テストを行う人", "support": "開発側の支え",
                                        "accept": "受け入れの判定", "items": "シナリオ", "process": "業務", "actor": "行う人",
                                        "criteria": "合否の基準"}
FILE_LABELS["plan.yaml"] = {"staffing": "計画の人数", "development": "開発計画", "stages": "工程", "progress": "進捗管理", "delay": "遅れと行き詰まりの扱い", "escalate": "上に上げる基準", "release": "引き渡し", "merge": "反映の条件", "optional": "必要なときだけ"}
FILE_LABELS["glossary.yaml"] = {"yes": "当てはまる例", "no": "当てはまらない例"}   # no は、ほかの原本では番号
FILE_LABELS["migration-design.yaml"] = {"no": "段"}
FILE_LABELS["interfaces.yaml"] = {"owner": "管理する人", "check": "照合の仕方"}   # 取り決めのファイル（agreement）の欄
FILE_LABELS["impact-reviews.yaml"] = {"on": "確かめた日", "added": "初めて書いた欄"}   # 影響の確かめの記録
# フェーズ完了台帳（tools/phase_close.py）。phases は業務要件では「業務の区分」なので、このファイルでは別の見出し
FILE_LABELS["functional-requirements.yaml"] = {"summary": "できること", "group": "業務の組", "no_screen": "画面が無い理由"}   # 画面と使う人の表の任意の欄
FILE_LABELS["phases.yaml"] = {
    "phases": "フェーズ", "conditions": "完了の条件", "phase": "フェーズ", "status": "状態", "gate": "フェーズゲート",
    "plan_start": "開始（予定）", "plan_end": "完了（予定）", "actual_start": "開始（実績）", "actual_end": "完了（実績）",
    "approver": "承認する会議体", "approved_by": "承認した人", "approved_on": "承認日", "pr": "変更の確認依頼 No.",
    "open_inquiries": "未回答の問合せ", "open_issues": "残る課題", "baseline_on": "基準を取った日", "baseline_commit": "基準のコミット",
    "report": "報告", "approve_reason": "条件を満たさずに承認した理由", "check": "確かめる対象", "text": "条件",
    "result": "結果", "evidence": "根拠",
    "reports": "完了の報告", "written_on": "数えた日", "asks": "決めてほしいこと", "ask": "決めること", "proposal": "開発側の案", "otherwise": "選ばないと・間に合わないと",
    "due": "期限", "left": "残り", "schedule": "予定と実績", "item": "区切り", "plan": "予定", "actual": "実績", "late": "遅れの営業日", "note": "理由",
    "documents": "成果物", "version": "版", "total": "指摘の数", "open": "残る指摘の数", "carried": "次へ持ち越す物", "ref": "元の番号", "owner": "担当",
    "lessons": "次に生かすこと", "what": "起きたこと", "cause": "原因", "fix": "直すこと", "start": "いつから", "vendor_by": "受託側の承認者", "vendor_on": "受託側の承認日",
}
# 計画の見直し（tools/plan_review.py）
FILE_LABELS["plan-reviews.yaml"] = {
    "thresholds": "見直しの線", "delay_business_days": "遅れの営業日", "progress_ratio": "進み具合の比", "progress_notice": "知らせる進み具合の比",
    "notice_weeks": "続いた週の数", "reviews": "見直し", "id": "番号", "version": "計画の版", "trigger": "きっかけ", "refs": "きっかけの元", "ref_uids": "終わったフェーズの印",
    "changes": "変更管理の番号", "raised_on": "起こした日", "reason": "見直した理由", "result": "結果", "asks": "決めてほしいこと", "ask": "決めること",
    "proposal": "開発側の案", "otherwise": "選ばないと", "due": "期限", "notes": "差の理由", "part": "節", "item": "対象", "mark": "物ごとの印", "why": "理由",
    "alternatives": "ほかの案", "plan": "案", "cost_diff": "費用の差", "cost_note": "費用の補足", "go_live": "稼働の日", "why_not": "選ばなかった理由",
    "meeting": "承認する会議体", "approved_vendor_by": "受託側の承認者", "approved_vendor_on": "受託側の承認日", "approved_client_by": "発注元の承認者",
    "approved_client_on": "発注元の承認日", "contract_change": "契約の変更", "contract_signed_on": "変更契約の締結日", "based_on": "基準にした日",
    "copy_sha": "写しの指紋", "added_sha": "足した作業の元と行き先の指紋", "withdrawn_by": "取り下げを決めた人", "withdrawn_on": "取り下げた日", "withdrawn_reason": "取り下げの理由", "crossed": "線を越えた項目", "dropped": "計画から外した作業", "seen": "起こしたときの数", "work": "工数の合計の指紋",
    "added": "足した作業の元", "uid": "作業かフェーズの印", "name": "作業かフェーズの名前", "phase": "足した先のフェーズ", "from": "元（前の作業の印・フェーズの番号・新しい作業のどれか）",
    "moved_phases": "無くなったフェーズの行き先", "moved_milestones": "無くなった区切りの行き先", "renamed_steps": "無くなった手順の今の名前", "to": "行き先か今の名前", "step": "手順", "works": "当たる作業の印", "change": "変更管理の番号",
}
# 移行手順書（tools/runbook_sheet.py）
FILE_LABELS["migration-runbook.yaml"] = {
    "rules": "作業のルール", "steps": "手順", "rollback": "切り戻しの手順", "contacts": "連絡先", "id": "手順 ID", "stage": "段",
    "side": "区分", "content": "内容", "who": "担当", "needs": "前提の手順", "plan_start": "予定の開始", "plan_end": "予定の終了",
    "actual_start": "実績の開始", "actual_end": "実績の終了", "success": "成功の条件", "check": "確かめ方", "on_fail": "失敗のときの対応",
    "result": "結果", "mark": "目印", "role": "役割", "means": "連絡の手段",
}
# 2026-12-20 画面の遷移・共通の画面の点検（オーナー指摘）
LABELS.update({"screens_excluded": "要らないとした共通の画面", "fn_from": "機能の出どころ", "replaced_by": "置き換え先"})
# 2026-12-24 システム化業務フロー（手順の screen・data の上書き）
LABELS.update({"screen": "画面", "counterpart": "相手"})
LABELS.update({"operation": "画面の操作", "batch": "起動するバッチ", "writes": "書くテーブル"})   # システム化業務フローの操作（system-flows.yaml）
LABELS.update({"on": "確かめた日"})   # 影響の確かめの記録（impact-reviews の on。YAML 1.1 で真偽値に化けないよう引用符で囲む）
LABELS.update({"ran": "回した記録", "with": "回した相手"})   # 外部結合のパターンの回した記録（ran の with・on・result）
LABELS.update({"mock_only": "模擬だけで確かめる理由"})   # 本物の相手では回さないと決めたパターン（外部結合テストの原本）
LABELS.update({"partners": "相手と環境", "window": "相手の窓口", "ready": "相手の準備"})   # 外部結合テストの原本（external-tests.yaml）
LABELS.update({"short_purpose": "目的の要点"})   # 成果物定義書の記載の定義（tools/deliverable_spec.py）
LABELS.update({"changes": "直した件", "reviewed_by": "レビュー者"})   # 改版の記録（tools/revisions.py）
# 2026-12-20 インフラ方針書・インフラ設計書（tools/infra_docs.py。前からある見出しは変えない）
for _k, _v in infra_docs.LABELS.items():
    LABELS.setdefault(_k, _v)
# 2026-12-25 案件概要（DOC-X05）の受け入れの窓口・影響の確かめの記録・参画の記録（schemas.md）
LABELS.update({"onboarding": "受け入れ", "origin": "起点", "fingerprint": "起点の中身の指紋", "joined_on": "参画の日",
               "first_task_on": "最初の作業の日", "answers": "1 週目の問いの値", "purpose_scope": "目的と範囲を説明できる",
               "open_items": "まだ決まっていないことを知っている", "unclear": "分からなかったこと"})
# 原本の形（各 Skill の references/schemas.md）の項目のうち、上の表に無いもの（backlog 166。無いと英字の項目名のまま出る）。
# 上の表にある項目は変えない。項目を原本の形に足したら、ここにも足す（tests/tools/test_render_labels.py が見る）
SCHEMA_LABELS = {
    "actual_end": "完了（実績）", "actual_start": "開始（実績）", "address": "住所", "addressed": "対応内容", "api": "API",
    "applied_on": "反映日", "applies": "適用先", "approach": "進め方", "approve": "承認者", "approved_by": "承認者",
    "approved_on": "承認日", "approver": "承認者", "areas": "領域", "as_of": "基準の日", "asked": "問合せ先", "aspect": "観点",
    "assess": "評価の仕方", "asset": "資産", "assets": "資産", "at": "日時", "at_least_one": "必ず 1 件以上ある根拠", "attr": "属性", "attributes": "属性",
    "author": "作成者", "auto_note": "ツールの注記", "automation": "自動化の方針", "backend": "バックエンドの処理",
    "baseline_commit": "基準のコミット", "baseline_on": "基準を取った日", "behavior": "振る舞い", "behaviors": "現行の振る舞い",
    "business": "業務の名前", "by_phase": "工程ごとの内訳", "by_type": "種類ごとの内訳", "calculated": "算出結果",
    "calculated_on": "算出日", "called_by": "呼ばれる元", "calls": "呼ぶ先", "card": "カードの見出し", "change_note": "変更内容",
    "channels": "連絡の手段", "check": "確認すること", "classes": "クラス", "cleansing": "データの整備", "code": "コード",
    "codes": "コードの読み替え", "column": "列の名前", "columns": "列", "common": "共通の画面との対応", "concept": "概念エンティティ",
    "condition": "条件", "conditions": "条件", "confidence": "確度", "configuration": "構成管理", "consequences": "決定の影響",
    "contact": "連絡の窓口", "contacts": "連絡先", "containers": "コンテナ", "container": "構成要素", "agreement": "取り決めのファイル", "http_api": "HTTP の API の有無", "content": "内容", "contracts": "契約",
    "convert": "変換方法", "counting": "算出方法", "criteria": "基準", "crosscutting": "横断の方針", "customer": "発注元",
    "cutover": "本番切り替え", "data_policy": "データの扱いの方針", "data_protection": "データの保護", "deadline": "期限",
    "defect_rate": "障害の割合と密度", "defects": "障害管理", "delay_days": "遅延日数", "density": "密度", "diagram": "図",
    "dictionary": "データ項目の辞書", "direction": "送受の区分", "docs": "対象の文書", "done": "完了の条件", "downtime": "停止時間",
    "encoding": "文字コード", "entities": "エンティティ", "entity": "エンティティ", "entry": "開始の条件", "env_id": "環境の ID",
    "environment": "環境", "er_columns": "図の箱の置き場所", "er_layout": "ER 図の箱の置き場所", "error": "エラー", "escalation": "エスカレーション", "events": "画面の操作と処理", "evidence": "根拠",
    "exit": "終了の条件", "expected": "期待する結果", "fallback": "切り戻し", "field": "項目", "fields": "入出力の項目",
    "findings": "指摘", "fix_by": "是正期限", "fk": "外部キー", "floor": "下限", "folder": "フォルダ", "folders": "フォルダ",
    "format": "形式", "function": "関数の名前", "functions_excluded": "要らないとした共通の機能", "fx": "為替",
    "gap_reasons": "差異の理由", "gate_rule": "ゲートの条件", "github": "GitHub の設定", "goal": "目標", "goals": "目標",
    "handover": "引き継ぎ", "health_status": "疎通で期待する応答の番号", "health_text": "疎通で本文にあるはずの語",
    "history": "履歴の持ち方", "holidays": "休日", "hours": "時間", "iac_version": "インフラのコードの版",
    "idempotency": "二重登録の防止", "incident": "障害管理", "influence": "影響力", "infra_run": "反映の記録",
    "inquiries": "問合せ", "interest": "関心", "interface": "外部 IF", "interfaces": "外部 IF", "internal_notes": "社内向けの注記",
    "interval": "間隔", "into": "残す先の項目", "io": "入出力の区分", "issue_change": "課題と変更の管理", "issues": "課題管理", "judge": "判定方法",
    "kind_steps": "工程ごとの作業", "layers": "レイヤー", "layout": "レイアウト", "ledger": "管理台帳", "length": "桁数",
    "levels": "段", "lines": "行の範囲", "links": "つながり", "live": "今のマスタから出す値", "load": "取込方法", "made_in": "作成工程",
    "management": "PJ の運営", "mark": "目印", "master": "マスタ", "master_values": "残す値と今の値", "materials": "資料", "max": "上限", "meaning": "意味", "message": "文言",
    "messages": "メッセージ", "metric": "指標", "migration": "移行の観点", "min": "下限", "missing": "不足", "needs": "前提の手順",
    "new": "新しい値", "no_impact": "影響が無い理由", "not_after": "並行で始める作業", "not_restored": "復元しない資産",
    "not_tested": "試験対象外の要件", "old": "現行の値", "old_field": "現行の項目", "old_name": "現行の名前", "old_table": "現行のテーブル",
    "on_error": "異常時の処理", "on_fail": "失敗時の対応", "op": "操作", "open_inquiries": "未回答の問合せ",
    "open_issues": "残る課題", "ops": "操作", "options": "選択肢", "over": "超過時", "page": "ページ送り",
    "pairs_with": "対になる段", "paper": "紙の扱い", "parallel_run": "並行稼働", "partner": "相手先", "pass_rate": "合格率",
    "path": "パス", "patterns": "テストのパターン", "pending": "回答待ちの問合せ", "per_unit": "単位工数", "split_from": "分けた元の作業", "period": "期間",
    "person": "担当者", "phase_kinds": "フェーズの種類", "pk": "主キー", "plan": "移行計画の行", "plan_end": "完了（予定）",
    "plan_start": "開始（予定）", "pr": "変更の確認依頼 No.", "precondition": "前提条件", "privacy": "個人情報の扱い",
    "project_goals": "PJ の目標", "protection": "データの保護", "rate": "単価", "rates": "単価", "ratio": "比率",
    "reason_type": "理由の区分", "reasons": "理由", "record": "記録", "rehearsals": "移行リハーサル",
    "relations": "他の機能との関わり", "report": "報告", "reports_to": "報告先", "req": "要件", "requesting": "依頼する側",
    "required": "必須", "reserves": "予備費", "responses": "対応の方針", "responsibility": "責任", "retention": "保持の期間",
    "retry": "再送", "review": "レビュー", "reviewer": "レビュー者", "revisions": "改版の記録", "risk": "リスク", "risks": "リスク",
    "rollback": "切り戻しの手順", "rule": "決まり", "run": "実行方法", "scenarios": "シナリオ", "scope": "範囲",
    "scope_basis": "見積の前提", "search": "検索条件", "set": "データのまとまり", "sets": "移すデータ", "setup": "準備",
    "severity": "重大度", "side": "区分", "sizes": "規模", "snapshot": "時点の値の保持", "split": "期間の配分", "standard": "基準",
    "standards": "適用する基準", "state": "状態", "statement": "ルール", "step_minutes": "線表の刻み（分）",
    "subsystems": "サブシステム", "subsystems_common": "共通の部分", "success": "成功の条件", "survey": "現行システムの調査",
    "system": "システム", "system_test": "総合テスト計画", "table": "テーブル名", "targets": "対象", "technique": "テスト技法",
    "tenant": "テナント別の表", "test_data": "テストデータ", "then": "結果", "time": "時間", "times": "回数", "tool": "ツール",
    "tools": "ツール", "topic": "議題", "transaction": "トランザクションの範囲", "transform": "変換の内容", "types": "作業の種類",
    "unmapped": "対応しない項目", "unused": "未使用", "usd_jpy": "為替（1 米ドル）", "used_by": "次に読む担当", "uses": "業務ごとの CRUD",
    "v": "V 字への組み込み", "vars": "変数", "version": "版", "versioning": "版の管理", "viewpoint": "観点", "viewpoints": "観点",
    "way": "保持方式", "when_over": "超過時の扱い", "within": "期限", "work_days": "作業日数の標準",
}
# 変更管理台帳の欄・レビューの指標の基準値・レビュー指摘の社内の記録（2026-12-24）
SCHEMA_LABELS.update({
    "raised_on": "起票日", "requested_by": "依頼元", "requirements": "要件", "baseline": "基準にした版",
    "schedule_effect": "日程の影響の有無", "cost_effect": "費用の影響の有無", "cost_amount": "費用の額",
    "approved_vendor_by": "受託側の承認者", "approved_vendor_on": "受託側の承認日",
    "approved_client_by": "発注元の承認者", "approved_client_on": "発注元の承認日",
    "contract": "契約の扱い", "contract_change": "契約の変更の要否", "contract_signed_on": "変更契約の締結日",
    "fixed_version": "反映した版", "deciders": "判断者と会議体", "review_criteria": "レビューの指標の基準値",
    "finding_density_max": "指摘の密度の上限", "review_density_min": "レビューの密度の下限",   # 前の版の計画書に残る欄（もう使わない）
    "internal_ratio_min": "内部で取れた割合の下限", "cause_share_max": "同じ原因の割合の上限",
    "cause_min_count": "原因の偏りを見る最少の件数", "answer_days": "回答の目安の日数",
    "round": "回", "injected_phase": "作り込み工程", "caught_by": "仕組みで止められたか",
    "prevention": "再発防止の行き先", "spread_done": "横展開の直しの済", "wbs_hours": "WBS に入れた工数の控え",
})
for _k, _v in SCHEMA_LABELS.items():
    LABELS.setdefault(_k, _v)
# 画面の型と共通部品（ui-parts.yaml）と画面の詳細の項目（オーナー指摘 2026-12-24）
for _k, _v in {"a11y": "使いやすさの決まり", "checked_by": "確認の方法", "common_codes": "共通のエラーのコード", "handles": "扱うエラー",
               "match": "項目の型", "pattern": "画面の型", "placeholder": "差し込みの書き方", "slots": "差し込む区画",
               "sortable": "並べ替えできる列", "suru": "語尾の決め", "use": "使う場面", "words": "当たる言葉", "wraps": "部品の元の道具",
               "header": "見出しの区画", "back": "戻るの言い方", "actions": "画面の操作", "base": "素の値", "bg": "地の色", "color": "色",
               "contrast": "文字と地の対比", "fg": "文字の色", "formats": "書式", "sc": "達成基準", "tokens": "色と寸法", "wording": "言い方の決め"}.items():
    LABELS.setdefault(_k, _v)
FILE_LABELS["ui-parts.yaml"] = {"areas": "区画", "parts": "部品", "lines": "明細の区画", "rule": "決め事", "rules": "決め事",
                                "target": "目標", "basis": "根拠", "ref": "共通メッセージ"}
FILE_LABELS["screen-detail.yaml"] = {"areas": "区画", "lines": "明細の区画", "ref": "共通メッセージ"}
FILE_LABELS["data-model.yaml"] = {"areas": "主題領域"}
FILE_LABELS["legacy-spec.yaml"] = {"review": "読み合わせ"}
FILE_LABELS.setdefault("traceability.yaml", {}).update({"class": "現行の機能の区分", "spec": "根拠の現行仕様", "decided": "区分の決定の記録", "incompat": "非互換の元"})
FILE_LABELS["deliverable-definitions.yaml"] = {"grain": "作成の単位"}
# 運用保守の原本（docs/03-operations/）とテスト結果（docs/00-project/test-results.yaml）
FILE_LABELS["operations.yaml"] = {
    "what": "内容", "parties": "受け持ち", "operation": "運用", "maintenance": "保守", "excluded": "対象外", "calendar": "サービスの時間", "hours": "使える時間", "stop": "計画停止",
    "org": "体制と連絡先", "means": "連絡の手段", "tasks": "作業の一覧", "area": "運用・保守", "kind": "区分", "when": "行うとき", "who": "行う人", "procedure": "手順書",
    "record": "記録を残す所", "refs": "関わる設計", "alerts": "監視と通知の後の対応", "threshold": "しきい値", "first": "最初に見る人", "action": "対応",
    "escalate": "上に上げる条件", "incident": "障害の連絡と復旧", "severity": "重さごとの目標", "level": "重さ", "first_report": "初報", "recover": "復旧の目標",
    "report_to": "知らせる相手", "flow": "流れ", "service_levels": "サービスレベル", "in_scope": "受け持つ契約", "releases": "変更とリリース", "judge": "承認する人",
    "review": "報告と見直し", "to": "報告先", "items": "項目"}
FILE_LABELS["ops-procedures.yaml"] = {
    "task": "作業", "before": "事前条件", "done": "完了条件", "minutes": "目安の時間（分）", "caution": "注意", "do": "操作", "expect": "期待値", "danger": "取り返せない操作",
    "on_fail": "失敗のときの対応", "rehearsed_on": "通しで確かめた日", "rehearsed_by": "確かめた人"}
FILE_LABELS["user-manual.yaml"] = {"shot": "画面の写し", "mark": "写しの印", "shot_ng_words": "写しに出さない字",   # 客先の頁には出さない（manual_hidden）
    "not_covered": "載せない画面", "why": "理由", "screen": "画面", "intro": "はじめに", "what": "項目", "text": "内容", "do": "操作", "expect": "画面の動き",
                                   "faq": "よくある質問", "who": "行う人", "name": "したいこと", "question": "質問"}
FILE_LABELS["handover.yaml"] = {"plan": "引継ぎの計画", "from": "渡す側", "to": "受け取る側", "how": "方法", "kind": "区分", "received": "受け取りの記録",
                                "received_on": "受け取った日", "by": "受け取った人", "understood": "理解度の確認", "finished_on": "引継ぎを終えた日", "ref": "引き渡す物"}
FILE_LABELS["test-results.yaml"] = {
    "defect_source": "不具合を数える台帳", "stages": "テストの段", "level": "段", "test_level": "テストの段（決まった値）", "verdict": "判定", "judged_on": "判定した日", "judged_by": "判定した人", "summary": "総評",
    "exit": "終了基準", "num": "番号", "accepted_by": "受け入れた人", "accepted_on": "受け入れた日", "counts": "件数", "planned": "計画した数", "done": "実施した数",
    "ok": "合格した数", "place": "台帳の場所", "counted_on": "集計した日", "counted_by": "集計した人", "external_defects": "外部の台帳の不具合", "total": "件数",
    "open": "残り", "remaining": "残る不具合", "defect": "不具合", "workaround": "回避策", "zero_check": "0 件のときの確かめ", "deviations": "計画との差", "plan": "計画",
    "actual": "実績", "why": "理由", "blockers": "妨げ", "lessons": "教訓", "unpassed": "合格していないテスト",
    "not_run": "実施していない結合テストのパターン", "reason": "理由"}
TITLES.update({infra_docs.POLICY: "インフラ方針", infra_docs.DESIGN: "インフラ設計"})
render_forms.YAML_TITLES.update({infra_docs.POLICY: "インフラ方針", infra_docs.DESIGN: "インフラ設計"})
VALUE_TEXT = dict(infra_docs.VALUE_TEXT)   # 決まった値の欄 → 人が読む言葉（ref_cell）
# 色と字体は templates/style.yaml（自前の様式の体裁。Word・Excel・PowerPoint と同じ）から作る。下の @@…@@ を差し替える
CSS = """:root{@@LIGHT@@}
@media (prefers-color-scheme:dark){:root{@@DARK@@}}
*{box-sizing:border-box}
html{scroll-padding-top:3.5rem}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.75 @@FONT@@;
-webkit-text-size-adjust:100%}
p,li,h1,h2,h3,h4,figcaption,.lead{line-break:strict;word-break:auto-phrase}   /* 文節の区切りで折る（オーナー指摘 115。対応しないブラウザは今までどおり）。表のセルは列の幅を変えないよう対象外 */
a{color:var(--accent);text-underline-offset:2px}
a:focus-visible,input:focus-visible,summary:focus-visible,.table-wrap:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
.layout{display:grid;grid-template-columns:15rem minmax(0,1fr);gap:0 2.5rem;max-width:1440px;margin:0 auto;padding:0 1.5rem}
.layout.solo{grid-template-columns:minmax(0,1fr)}
.page-top{max-width:1440px;margin:0 auto;padding:1.75rem 1.5rem 0}   /* 題と位置づけの図。図を成果物一覧と同じ大きさで出すため、目次の上に頁の幅いっぱいで置く */
.page-top h2{margin-top:1.5rem}.page-top~.layout{margin-top:1.5rem}
nav.toc{position:sticky;top:0;align-self:start;max-height:100vh;overflow:auto;padding:1.75rem 0 2rem;font-size:13.5px;line-height:1.55}
nav.toc .doc{font-weight:700;margin:0 0 .75rem}
nav.toc ol{list-style:none;margin:0;padding:0;border-left:2px solid var(--rule)}
nav.toc li a{display:block;padding:.3rem .75rem;color:var(--muted);text-decoration:none;border-left:2px solid transparent;margin-left:-2px}
nav.toc li a:hover{color:var(--text);border-left-color:var(--accent)}
nav.toc li span{display:inline-block;min-width:1.6em;color:var(--accent);font-variant-numeric:tabular-nums}
nav.toc .back{margin:1.25rem .75rem 0;font-size:13px}
main{min-width:0;padding:1.75rem 0 4rem}
h1{font-size:1.75rem;line-height:1.35;margin:0 0 .25rem}
h2{font-size:1.3rem;line-height:1.4;margin:3rem 0 .75rem;padding-top:.75rem;border-top:3px solid var(--head)}
h2 .no{color:var(--accent);margin-right:.5em;font-variant-numeric:tabular-nums}
h3{font-size:1.05rem;margin:2rem 0 .25rem}h4{font-size:.95rem;margin:1.5rem 0 .25rem}
.lead{color:var(--muted);margin:0 0 1rem}
.fresh{display:flex;flex-wrap:wrap;gap:.35rem 1.5rem;margin:.5rem 0 1.5rem;padding:.5rem .75rem;border:1px solid var(--border2);border-radius:4px;background:var(--bg2);font-size:13px}
.cover{display:grid;grid-template-columns:repeat(auto-fit,minmax(12rem,1fr));gap:.75rem 2rem;margin:1rem 0 2rem;padding:1rem 0;
border-top:1px solid var(--border);border-bottom:1px solid var(--border)}
.cover div{min-width:0}.cover dt{font-size:12px;color:var(--muted)}.cover dd{margin:0;font-weight:700;overflow-wrap:anywhere}
.cover .note{grid-column:1/-1}.cover .note dd{font-weight:400;color:var(--muted);font-size:13px}
.src{font-size:13px;color:var(--muted);margin:0 0 .75rem}.src a{color:var(--muted)}
.meta{color:var(--muted);font-size:13px}small.meta{font-size:11.5px}small.meta a.ref{font-size:11px}.tag{display:inline-block;border:1px solid var(--warn);color:var(--warn);border-radius:3px;padding:0 .35em;font-size:11.5px;line-height:1.5;font-weight:700;vertical-align:1px}.lead-sum{margin:.25rem 0 .6rem}.nil,.empty{color:var(--nil)}b.tbd{font-weight:700;text-decoration:underline;text-underline-offset:2px}
.tbar{display:flex;flex-wrap:wrap;align-items:center;gap:.5rem 1rem;margin:.5rem 0 .4rem;font-size:13px;color:var(--muted)}
.tbar input{font:inherit;font-size:14px;color:var(--text);background:var(--bg);border:1px solid var(--border);border-radius:4px;padding:.3rem .6rem;width:16rem;max-width:100%}
.tbar .count{font-variant-numeric:tabular-nums}
.table-wrap{overflow:auto;margin:.25rem 0 1.25rem;border:0;border-top:2px solid var(--head);background:var(--bg)}
.table-wrap.tall{max-height:78vh}
table{border-collapse:separate;border-spacing:0;width:100%;font-size:13.5px;line-height:1.6}
th,td{padding:.5rem .7rem;vertical-align:top;text-align:left;border-bottom:1px solid var(--rule)}
thead th{position:sticky;top:0;z-index:2;background:var(--bg2);font-weight:700;font-size:13.5px;white-space:nowrap;border-bottom:2px solid var(--head)}
tbody.rec>tr>td.c-id{position:sticky;left:0;z-index:1;background:var(--bg)}
thead th.c-id{left:0;z-index:3}
td.c-id{white-space:nowrap;font-weight:700;font-variant-numeric:tabular-nums}
td.c-id.c-person{white-space:normal;min-width:9rem;max-width:14rem}
td:target,td:target~td{background:var(--mark)!important}
td.c-short{white-space:nowrap}td.c-num,th.c-num{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
td.c-refs{min-width:7.5rem;max-width:16rem}dl.kv dd{overflow-wrap:anywhere}td.c-refs a.idl,td.c-long a.idl,td.c-id.c-person a.idl,dl.kv dd a.idl,td.c-refs a.pref,td.c-long a.pref,dl.kv dd a.pref,td.c-refs span.idg,td.c-long span.idg,td.c-id.c-person span.idg,dl.kv dd span.idg{display:inline-block;width:max-content;max-width:100%;white-space:normal;vertical-align:top}td span.idg>a.idl,dl.kv dd span.idg>a.idl{display:inline;width:auto}   /* 幅に上限のあるセルと詳細の欄では、人の呼び名と参照もセルの幅で折り返す（折り返さないと隣の列に字が重なる。オーナー指摘 2026-12-20）。幅は max-content にして、列の幅は今までどおり名前の長さ（上限まで）で決める（列を最小まで細らせない） */td.c-text{min-width:8rem}td.c-mid{min-width:12rem}td.c-long{min-width:28em;max-width:44em}
td.w-desc,th.w-desc{min-width:28em}td.w-rule,th.w-rule{min-width:22em}td.c-short,th.c-short,td.c-id{white-space:nowrap}
.ref{display:inline-block;white-space:nowrap;margin:0 .25rem .2rem 0;padding:0 .35rem;border-radius:3px;background:var(--chip);color:var(--chip-t);
font-size:12px;line-height:1.75;text-decoration:none;font-variant-numeric:tabular-nums}
a.ref:hover{text-decoration:underline}
span.ref{background:transparent;box-shadow:inset 0 0 0 1px var(--border);color:var(--muted)}
td a.ref:only-child{margin-bottom:0}
a.idl{color:var(--accent);text-decoration:underline dotted;text-underline-offset:3px;white-space:nowrap}
ul.vals{margin:0;padding-left:1.1em}ul.vals li{margin:0 0 .15rem}
dl.kv{margin:0;display:grid;grid-template-columns:max-content minmax(0,1fr);gap:.1rem .6rem}
dl.kv dt{color:var(--muted);font-size:12px;padding-top:.15rem;white-space:nowrap}dl.kv dd{margin:0;min-width:0}
td.more{padding:.15rem .7rem .85rem;border-bottom:1px solid var(--border)}
ul.prose{margin:.25rem 0 1.5rem;padding-left:1.3em;max-width:62rem}ul.prose>li{margin:0 0 .6rem;line-height:1.8}ul.prose>li::marker{color:var(--accent)}ul.prose>li:target{background:var(--mark)}
.paux{margin-left:.15em}a.pref{font-size:12px;color:var(--muted);margin-left:.4em;white-space:nowrap;text-decoration:underline dotted;text-underline-offset:3px;font-variant-numeric:tabular-nums}a.pref:not([href]){text-decoration:none}
.pnote{font-size:12px;color:var(--muted);margin-left:.5em}.pextra{display:block;font-size:13.5px;color:var(--muted);line-height:1.7;margin-top:.1rem}
td.more>dl.kv,tr.sub>td>dl.kv{display:grid;grid-template-columns:repeat(auto-fill,minmax(17rem,1fr));gap:.5rem 1.75rem}
td.more>dl.kv>div,tr.sub>td>dl.kv>div{min-width:0}td.more>dl.kv>div>dt,tr.sub>td>dl.kv>div>dt{white-space:normal}
td.more>dl.kv>div.wide{grid-column:1/-1}
tr.sub>td{padding:.25rem .7rem .9rem 2rem;border-bottom:1px solid var(--border)}
.sub-title{margin:.25rem 0 .3rem;color:var(--muted);font-size:12px}
tr.sub .table-wrap{margin:0;max-height:none}tr.sub table{font-size:12.5px}
figure{margin:1rem 0 1.5rem}figcaption{color:var(--muted);font-size:13px;margin-top:.4rem}
.figs{margin:.5rem 0 1.5rem}
.fig{margin:1rem 0 1.75rem;padding:.9rem 1rem .7rem;border:1px solid var(--border);border-radius:6px;background:var(--bg)}
.fig-scroll{overflow-x:auto}.fig svg{display:block;margin:0 auto}.fig svg a:focus-visible{outline:2px solid var(--accent)}
.fig-purpose,.fig-note{font-size:13px;color:var(--muted);margin:.35rem 0 0}.fig-purpose{color:var(--text)}
.fig-missing{color:var(--warn);font-size:13px;border-left:3px dashed var(--warn);padding:.2rem .6rem;margin:.5rem 0}
.ft-wrap{overflow-x:auto;margin:.25rem 0 1.75rem;border:0;border-top:2px solid var(--head)}
.flow-table{border-collapse:collapse;font-size:13px;min-width:900px;width:100%}
.flow-table caption{text-align:left;font-weight:700;padding:.5rem .7rem;caption-side:top}
.flow-table th,.flow-table td{border-top:1px solid var(--rule);padding:.4rem .6rem;vertical-align:top;text-align:left}
.flow-table thead th{background:var(--bg2);position:sticky;top:0;font-size:13px;border-bottom:2px solid var(--head)}
.flow-table tr:target td{background:var(--mark)}
.flow-table .ft-no{text-align:right;font-weight:700;white-space:nowrap}
.flow-table a{white-space:nowrap;color:var(--accent)}
.flow-table .ft-ref,.flow-table .ft-more{color:var(--muted);font-size:12px}
.flow-table tr.ft-tbd td:nth-child(2){color:var(--warn)}
a.idl:not([href]){color:inherit;text-decoration:none}
.flow-table th{min-width:7.5em}.flow-table th.ft-seq{min-width:0}.flow-table th.ft-step{min-width:13em}   /* どの表にも当てる指定は、何列目かでなく列の中身の class で決める（列の並びが違う表の列が潰れる） */
.flow-table col{width:auto!important}
.ft-detail th:nth-child(3){min-width:13em}.ft-detail th:nth-child(4){min-width:24em}.ft-detail th:nth-child(9),.ft-detail th:nth-child(10){min-width:18em}   /* 詳細の表だけ。作業・業務ルール・例外は文の列。横に広く（表は横に送る） */
a.ref:not([href]){background:transparent;box-shadow:inset 0 0 0 1px var(--border);color:var(--muted)}
.legend-box{border:1px solid var(--border);background:var(--bg2);padding:.5rem 1rem;margin:.5rem 0 1rem;border-radius:4px}
.legend-box summary{cursor:pointer;font-weight:700}.legend-box h3{margin:.75rem 0 .2rem;font-size:.95rem}
dl.legend{display:grid;grid-template-columns:10em 1fr;gap:2px 12px;margin:0;font-size:13px}dl.legend dt{color:var(--muted)}
code{font-family:@@MONO@@;font-size:.9em;background:var(--bg2);padding:.05rem .3rem;border-radius:3px;overflow-wrap:anywhere}
@media (max-width:900px){
.layout{grid-template-columns:minmax(0,1fr);padding:0 1rem}.page-top{padding:1rem 1rem 0}
nav.toc{position:static;max-height:none;padding:1rem 0 .5rem;border-bottom:1px solid var(--border)}
nav.toc ol{display:flex;flex-wrap:wrap;gap:.35rem .4rem;border-left:0}
nav.toc li a{padding:.1rem .6rem;border:1px solid var(--border);border-radius:999px;margin:0;font-size:12.5px}
nav.toc .back{margin:.6rem 0 0}
main{padding-top:1rem}h1{font-size:1.4rem}
td.c-long{min-width:20em}td.c-mid{min-width:10rem}td.w-desc,th.w-desc{min-width:20em}td.w-rule,th.w-rule{min-width:16em}
}
@media (max-width:700px){
.table-wrap,.table-wrap.tall{max-height:none;overflow:visible;border:0;background:transparent}
table.rt>thead{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
table.rt,table.rt>tbody.rec,table.rt>tbody.rec>tr,table.rt>tbody.rec>tr>td{display:block;width:auto}
table.rt>tbody.rec{border:1px solid var(--border);border-radius:4px;margin:0 0 .6rem;padding:.35rem 0;background:var(--bg)}
table.rt>tbody.rec>tr>td{border:0;padding:.2rem .8rem;min-width:0;max-width:none;white-space:normal;position:static;background:transparent!important}
table.rt>tbody.rec>tr>td[data-label]::before{content:attr(data-label);display:block;font-size:11.5px;color:var(--muted)}
table.rt>tbody.rec>tr>td.c-id{font-size:1.05em}
table.rt>tbody.rec>tr>td.c-num{text-align:left}
a.idl,a.pref,.ref{white-space:normal;overflow-wrap:anywhere}   /* 狭い画面では ID・参照・札も折り返す。字の幅はフォントで変わり、CI（Noto）でだけはみ出すことがある */
table.rt>tbody.rec>tr>td{overflow-wrap:anywhere}   /* カードの欄の、区切りの無い長い値（API の path・URL・コード・ファイル名）も欄の幅で折る。折らないと頁が横に送られる（2026-12-21 試しの案件の API 一覧。visual_check H1） */
td.more{padding-top:.1rem}td.more>dl.kv{grid-template-columns:minmax(0,1fr)}
tr.sub>td{padding-left:.8rem}
}
@media print{
@page{size:A4 landscape;margin:12mm}
body{font-size:10pt;background:#fff;color:#000}
nav.toc,.tbar,.fig-zoom,#figOverlay,#figBar{display:none !important}.layout{display:block;padding:0}.page-top{padding:0}
.table-wrap,.table-wrap.tall{overflow:visible;max-height:none;border:0}
thead{display:table-header-group}thead th,tbody.rec>tr>td.c-id{position:static}
tbody.rec,tr{break-inside:avoid}h2,h3{break-after:avoid}a{color:#000;text-decoration:none}
/* 表の切れ目の前後に 3 行以上を残す（backlog 337）: 見出しの行と先頭の 3 行、末尾の 3 行をまとめる。行の単位は tr、記録の表は tbody.rec */
thead{break-after:avoid}
table>tbody:not(.rec)>tr:nth-child(-n+2),table>tbody.rec:nth-of-type(-n+2),table>tbody.rec:nth-of-type(-n+2)>tr{break-after:avoid}
table>tbody:not(.rec)>tr:nth-last-child(-n+2),table>tbody.rec:nth-last-of-type(-n+2),table>tbody.rec:nth-last-of-type(-n+2)>tr:first-child{break-before:avoid}
}
"""
CSS += """
details.origins{margin:2rem 0}details.origins>summary{cursor:pointer;font-weight:700;color:var(--accent)}
details.origins td.rep{color:var(--muted)}details.origins td.item{font-weight:700}
/* 文の列（項目の名前・概要）は、片方の文が長くても潰さない（visual_check T1）。章も item・rep の class を持つが、折り返さない列（c-short）には当てない。
   :where と属性の指定は、700px 以下のカードの指定（table.rt>tbody.rec>tr>td の min-width:0）より弱くする */
details.origins td.item:where(:not(.c-short)),details.origins td.rep:where(:not(.c-short)){min-width:7em}details.origins td[data-label="概要"]{min-width:12em}
"""
CSS += """
.fr-biz td.c-biz{white-space:normal;min-width:7em}.fr-biz td.c-biz .biz{display:block}.fr-biz tbody.rec.cont td.c-biz{color:var(--muted)}
.tbar select{font:inherit;font-size:14px;color:var(--text);background:var(--bg);border:1px solid var(--border);border-radius:4px;padding:.3rem .4rem;max-width:100%;min-width:0}
.tbar label{display:inline-flex;flex-wrap:wrap;align-items:center;gap:.3rem;max-width:100%;min-width:0}
"""
# 文書の作り（目次の段・章の冒頭の文・この文書について・改版履歴・根拠）。オーナー 2026-12-20
CSS += """nav.toc ol ol{border-left:0;margin-left:.9rem}nav.toc li.lv2 a,nav.toc li.lv3 a{padding:.15rem .75rem;font-size:12.5px}
nav.toc li.lv3 a{font-size:12px}nav.toc li span{margin-right:.35em}
.sec-lead{margin:.25rem 0 1rem;max-width:62rem;line-height:1.85}.paras p.para{margin:.4rem 0 .8rem;max-width:62rem;line-height:1.9}.paras .paux{margin-left:.4em}p.about{margin:.35rem 0 .75rem;max-width:62rem;line-height:1.85}
p.about b{display:inline-block;min-width:6.5em;color:var(--accent);margin-right:.5em}h3 .no,h4 .no{color:var(--accent);margin-right:.5em;font-variant-numeric:tabular-nums}
.refgrp{white-space:normal}.refgrp a.ref{font-size:12.5px}table.rev td.c-text{min-width:18rem}
@media (max-width:900px){nav.toc ol ol{display:none}}
"""
_LIGHT, _DARK = ST.css_vars()
CSS = (CSS.replace("@@LIGHT@@", _LIGHT).replace("@@DARK@@", _DARK).replace("@@FONT@@", ST.font_css())
       .replace("@@MONO@@", ST.mono_css()).replace("@@INDIGO@@", ST.hex("indigo")))
# 図の拡大・縮小（汎用版の手引きの頁と同じ部品。tools/fig_zoom.py）
CSS += fig_zoom.css(button_bg="var(--bg2)", border="var(--border2)", bar=ST.hex("indigo"))
CSS += DMG.CSS   # 成果物の関連の図: 触れた文書と前後だけを浮かせる（tools/doc_map_grid.py）

JS = """document.querySelectorAll('[data-filter]').forEach(function (inp) {
  var id = inp.getAttribute('data-filter');
  var t = document.getElementById(id), out = document.getElementById(id + '-n');
  var recs = t.querySelectorAll(':scope > tbody.rec'), total = recs.length;
  inp.addEventListener('input', function () {
    var q = inp.value.trim().toLowerCase(), n = 0;
    recs.forEach(function (r) {
      var hit = !q || r.textContent.toLowerCase().indexOf(q) >= 0;
      r.hidden = !hit; if (hit) n++;
    });
    out.textContent = q ? (total + ' 件中 ' + n + ' 件') : (total + ' 件');
  });
});
"""
# 図の拡大・縮小は汎用版の手引きの頁（bin/build_docs.py）と同じ部品を読む（tools/fig_zoom.py）
JS += """
window.addEventListener('beforeprint', function () {   // 閉じた表（どこで決まったか）は、印刷では開いて刷る
  document.querySelectorAll('details.origins').forEach(function (d) { if (!d.open) { d.open = true; d.setAttribute('data-was-closed', ''); } });
});
window.addEventListener('afterprint', function () {
  document.querySelectorAll('details.origins[data-was-closed]').forEach(function (d) { d.open = false; d.removeAttribute('data-was-closed'); });
});
"""
JS += fig_zoom.JS
JS += DMG.JS
JS += """
// 機能要件の表（業務単位）: 業務を選ぶと、その業務に入る機能を全部出す（複数の業務にまたがる機能は、どの業務を選んでも出る）
document.querySelectorAll('[data-pfilter]').forEach(function (bar) {
  var id = bar.getAttribute('data-pfilter');
  var t = document.getElementById(id), out = document.getElementById(id + '-n');
  var sel = bar.querySelector('select'), inp = bar.querySelector('input');
  var recs = t.querySelectorAll(':scope > tbody.rec'), total = recs.length;
  function run() {
    var p = sel ? sel.value : '', q = inp ? inp.value.trim().toLowerCase() : '', n = 0;
    recs.forEach(function (r) {
      var hit = (!p || (' ' + (r.getAttribute('data-proc') || '') + ' ').indexOf(' ' + p + ' ') >= 0) &&
                (!q || r.textContent.toLowerCase().indexOf(q) >= 0);
      r.hidden = !hit; if (hit) n++;
    });
    out.textContent = (p || q) ? (total + ' 件中 ' + n + ' 件') : (total + ' 件');
  }
  if (sel) sel.addEventListener('change', run);
  if (inp) inp.addEventListener('input', run);
});
"""


# ---------------------------------------------------------------- 読み込み
REVIEW_ANALYSIS = "docs/00-project/review-analysis.yaml"   # tools/review_metrics.py の ANALYSIS と同じ（tests で突き合わせる）


def load(path: pathlib.Path):
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return {"_broken": True}


def manual_hidden(doc: dict) -> dict:
    """操作マニュアルの原本のうち、写しをつなぐための欄（shot・mark・shot_ng_words）は客先の頁に出さない。"""
    if not isinstance(doc, dict):
        return doc
    doc = {k: v for k, v in doc.items() if k != "shot_ng_words"}
    for it in doc.get("items") or []:
        if isinstance(it, dict) and isinstance(it.get("steps"), list):
            it["steps"] = [{k: v for k, v in s_.items() if k not in ("shot", "mark")} if isinstance(s_, dict) else s_ for s_ in it["steps"]]
    return doc


def sources(root: pathlib.Path) -> dict[str, dict]:
    out = {}
    for d in SOURCE_DIRS:
        base = root / d
        if base.exists():
            for p in sorted(base.rglob("*.yaml")):
                rel = str(p.relative_to(root))
                if not rel.startswith("docs/00-project/runs/") and rel not in (REV.FILE, ENV_RECORD, tailor.FILE, REVIEW_ANALYSIS, "docs/02-design/common-candidates.yaml"):   # 実行の記録・改版の記録・環境の記録・テーラリング・レビュー指摘の社内の記録は文書の元ではない（改版履歴は全部の文書に出す。環境の記録はデプロイのフェーズゲートが読む。テーラリングは成果物一覧の列。共通の候補の採否は社内向けの作業の記録）
                    out[rel] = wbs_uid.hidden(REV.gate_words(load(p))) if p.name == "plan.yaml" else tech_fit.hidden(load(p)) if p.name == "tech-stack.yaml" else manual_hidden(load(p)) if p.name == "user-manual.yaml" else load(p)   # フェーズゲートの版は呼び名で出し、変わらない印は出さない。技術スタックの照らす欄（fit）も出さない
    return kickoff.attach(out)   # PJ 開始前の取り決めを PJ 計画の原本に添える（PJ 計画書のコミュニケーションの節。tools/kickoff.py）


def assign(catalog: dict, srcs: dict[str, dict]) -> tuple[dict, set[str]]:
    """{(doc, part): [rel]} と、meta が無く目録の想定で入れた YAML の集合。

    様式のファイルに流し込む文書（form のある文書）は、いつも目録の想定（expects）で章に入れる（同じ原本の別の見せ方のため）。
    想定のパスに無いときは、同じファイル名の原本を使う（古い置き方の原本でも流し込めるように。置き場所は spec_check の M3 が見る）。
    """
    parts: dict[tuple[str, str], list[str]] = {}
    no_meta: set[str] = set()
    expects: dict[str, list[tuple[str, str]]] = {}
    by_name: dict[str, list[str]] = {}
    for rel in srcs:
        by_name.setdefault(pathlib.PurePosixPath(rel).name, []).append(rel)

    def real(e: str) -> str | None:
        if e in srcs:
            return e
        stage = pathlib.PurePosixPath(e).parts[:2]   # 同じ段（docs/01-requirements など）の中だけで探す
        same = [r for r in by_name.get(pathlib.PurePosixPath(e).name, []) if pathlib.PurePosixPath(r).parts[:2] == stage]
        return same[0] if len(same) == 1 else None
    for d in catalog.get("documents") or []:
        for p in d.get("parts") or []:
            for e in p.get("expects") or []:
                if d.get("form"):
                    rel = real(e)
                    if rel:
                        parts.setdefault((d["id"], str(p["part"])), []).append(rel)
                else:
                    expects.setdefault(e, []).append((d["id"], str(p["part"])))
    alias = {str(o): d["id"] for d in catalog.get("documents") or [] for o in d.get("formerly") or []}
    for rel, doc in srcs.items():
        meta = doc.get("meta") if isinstance(doc, dict) else None
        if isinstance(meta, dict) and meta.get("renders_to"):
            targets = [(alias.get(t.get("doc"), t.get("doc")), str(t.get("part"))) for t in meta["renders_to"] if isinstance(t, dict)]
        else:
            targets = [t for e, ts in expects.items() if real(e) == rel for t in ts]
            if targets:
                no_meta.add(rel)
        for t in targets:
            parts.setdefault(t, []).append(rel)
    # 章の keys（その YAML の一部の項目だけを出す章。例: 機能要件の screens → 画面（想定））は、meta に無くても目録の想定で入れる
    for d in catalog.get("documents") or []:
        if d.get("form"):
            continue
        for p in d.get("parts") or []:
            if not p.get("keys"):
                continue
            for e in p.get("expects") or []:
                rel = real(e)
                doc = srcs.get(rel) if rel else None
                if isinstance(doc, dict) and (p.get("always") or any(doc.get(k) for k in p["keys"])):   # always: 項目が無くても既定が出る章
                    lst = parts.setdefault((d["id"], str(p["part"])), [])
                    if rel not in lst:
                        lst.append(rel)
    return parts, no_meta


def source_date(root: pathlib.Path) -> str:
    """生成物に書く「原本の日付」。原本にコミットしていない変更があれば今日、無ければ原本の最終コミット日。

    今日の日付をいつも使うと、原本を変えていないのに作り直すたびに差分が出る。--check は日付と版を比べない。
    """
    paths = ["--", *SOURCE_DIRS, CATALOG, "docs/templates", "project.yaml"]
    st = subprocess.run(["git", "-C", str(root), "status", "--porcelain", *paths], capture_output=True, text=True)
    if st.returncode != 0:
        return "未コミット"
    if st.stdout.strip():
        return dt.date.today().isoformat()
    r = subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%cs", *paths], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else "未コミット"


def cover_version(ver: str, status: str) -> str:
    """表紙の版。成果物一覧の版・改版履歴と同じ doc_version の結果から作る（タグ名は出さない）。"""
    return f"{ver}（{status if status in ('承認済', '未着手') else '承認前'}）"


def git_lines(root: pathlib.Path, *a) -> list[str] | None:
    r = subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True)
    return r.stdout.split("\n") if r.returncode == 0 else None


def tag_prefix(d: dict) -> str:
    """承認のタグの頭。設計・テスト・実装の文書は spec、ほかは req。"""
    letter = str(d.get("id", ""))[4:5]
    if d.get("stage") == "要件定義":   # 要件定義で作るテストの文書（全体テスト計画書 DOC-T01 など）は要件の承認で承認する
        return "req"
    return "spec" if letter in ("D", "T", "B") or d.get("stage") == "設計" else "req"


def doc_version(root: pathlib.Path, d: dict, rels: list[str]) -> tuple[str, str, str]:
    """(ファイル名の版数, 成果物一覧の状態, 承認済みの版)。

    元の YAML が最新の承認のタグ（req/vN・spec/vN）のときから変わっていなければ「vN」・承認済。
    変えた後か、まだ承認していなければ、次の版の案「v(N+1)案」・作成中。
    要件のタグは任意（2026-12-21 オーナー決定。設計はタグを待たない）。打たない案件では要件の文書は作成中のまま。
    """
    pf = tag_prefix(d)
    tags = [t for t in (git_lines(root, "tag", "-l", f"{pf}/v*", "--sort=-v:refname") or []) if t.strip()]
    src = level_source(d)
    lv = _level_state(root, src) if src else ""   # 段の仕様書: シナリオの原本が無いか 0 本なら、ほかの原本が承認の時のままでも承認済にしない
    latest = tags[0] if tags else ""
    n = 0
    if latest:
        try:
            n = int(latest.split("/v", 1)[1].split(".")[0])
        except ValueError:
            n = 0
    if lv:
        return REV.label(n + 1, draft=True), lv, latest
    rels = history_rels(d, rels)   # 段のシナリオの原本も承認のタグの時点に有り、変わっていないときだけ承認済
    if latest and rels:
        inside = all(git_lines(root, "cat-file", "-e", f"{latest}:{r}") is not None for r in rels)
        diff = git_lines(root, "diff", "--name-only", latest, "--", *rels)
        dirty = git_lines(root, "status", "--porcelain", "--", *rels)
        if inside and diff is not None and not any(x.strip() for x in diff) and not any(x.strip() for x in (dirty or [])):
            return REV.label(n), "承認済", latest
    return REV.label(n + 1, draft=True), "作成中", latest


def level_source(d: dict) -> str:
    """テストの段の仕様書（test_level がある文書）の、段のシナリオの原本（root からの相対パス）。段の仕様書でなければ空。
    目録の文書の parts の expects のうち、段を返す所（level_cover.SOURCE）にあるファイルを引く（2 つ目の表を作らない）。"""
    import level_cover
    if not d.get("test_level"):
        return ""
    names = set(level_cover.SOURCE.values())
    return next((str(e) for p in d.get("parts") or [] if isinstance(p, dict)
                 for e in p.get("expects") or [] if posixpath.basename(str(e)) in names), "")


def _level_state(root: pathlib.Path, src: str) -> str:
    """段のシナリオの原本 src に生きたシナリオがあれば ""（版の決め方のとおり）。無いか 0 本なら「未着手」。
    外部結合で、前の版の形として結合テストから外部結合に数えた分があれば「作成中」。"""
    import level_cover

    def live(rel):
        try:
            x = yaml.safe_load((root / rel).read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            return []
        return [i for i in (x.get("items") or []) if isinstance(i, dict) and i.get("status") != "削除"] if isinstance(x, dict) else []

    if live(src):
        return ""
    if posixpath.basename(src) == level_cover.SOURCE["外部結合"]:
        inner = posixpath.join(posixpath.dirname(src), level_cover.SOURCE["内部結合"])
        if level_cover.scenario_levels({"items": live(inner)}, None)["moved"]:
            return "作成中"
    return "未着手"


def history_rels(d: dict, rels: list[str]) -> list[str]:
    """改版履歴の行を決める原本。段の仕様書は段のシナリオの原本も足す（その原本がまだ無かったタグの版の行を出さない）。"""
    src = level_source(d)
    return rels + [src] if src and src not in rels else rels


def file_stem(d: dict, ver: str) -> str:
    """{成果物 ID}_{名前}（決まりは tools/deliverable_paths.py の file_stem）。引数 ver は互換のために残す。"""
    return DP.file_stem(d)


def internal_doc(d: dict) -> bool:
    """社内向けの文書か（目録の audience: 社内。例 見積内訳）。ファイル名を _ で始め、Pages（tools/build_pages.py が _ で始まる名前を除く）と
    成果物一覧（index.html・DOC-X01）に出さない。社内向けの _trace.html にだけ載せる。オーナー指摘 2026-12-20（単金は内部の管理）。
    テーラリングで Pages に出すと決めた社内向けの文書（open_internal）は、名前の _ を外し、成果物一覧の頁（index.html）の一番上と表に
    出す。客先に渡す成果物一覧の Excel（DOC-X01）には載せない（統括 2026-12-25）"""
    return tailor.internal(d)   # 見積内訳は audience に依らず社内向け（独立レビュー rev107 の指摘 4）


def open_internal(d: dict) -> bool:
    """Pages に出すと決めた社内向けの文書か（テーラリングの pages: 出す と理由・決めた日。tools/tailor.py の published）。"""
    return internal_doc(d) and tailor.published(d)


def on_pages(d: dict) -> bool:
    """社内向けの文書が Pages に載るか（公開でも載る・非公開のサイトでだけ載る）。載る頁から社内の対応の頁（_trace.html。Pages に載らない）へ
    リンクしない（統括 2026-12-25）。"""
    return open_internal(d) or (internal_doc(d) and bool(tailor.private_only(d)))


INTERNAL_PAGES_HEAD = "社内向けの文書（Pages に出すと決めたもの）"
INTERNAL_NOTE, SAMPLE_NOTE = tailor.INTERNAL_NOTE, tailor.SAMPLE_NOTE
_NOTE_MARK = tailor.NOTE_MARK


def block_public(d: dict, why: str) -> None:
    """公開に載せないと決める（名前を _ に戻し、成果物一覧の頁からリンクせず、非公開のサイトでだけ載り、公開のサイトでは Pages の
    組み立てを止める）。テーラリングの効いている値を書き換えるので、後で読む成果物一覧・案件概要・build_pages の一覧が同じ結果を読む。"""
    d["tailoring"] = {**tailor.info(d), "pages": "出さない", "private_only": "行", "gate": why}


def decide_public(root: pathlib.Path, catalog: dict, srcs: dict, project: dict, today: str) -> list[str]:
    """公開に載せる社内向けの文書を最初に 1 回決める（統括 2026-12-25）。テーラリングで通った文書（tools/tailor.py の public_gate）の
    うち、案件概要は公開に出す版の本文を先に作り、単金と、出してよいと決まっていない金額（estimate.public_hits）が無いかを見る。落とした文書は
    block_public。知らせ（警告）の一覧を返す。"""
    notes = []
    fictional = tailor.fictional_names(root)
    for d in catalog.get("documents") or []:
        if not (isinstance(d, dict) and tailor.internal(d) and tailor.published(d)):
            continue
        hits: list[str] = []
        why = ""
        if d.get("builtin") == "onboarding":
            import onboarding as OB_
            try:
                m_ = OB_.model({**srcs, **OB_.extra_sources(root)}, catalog, project, today, public=True)
                hits = estimate.public_hits(root, OB_.body_html(m_)[0])
            except Exception as ex:   # noqa: BLE001  確かめられないなら載せない
                why = f"公開に出す版の本文を確かめられない（{type(ex).__name__}）"
        why = why or tailor.public_gate(d, fictional, hits)
        if why:
            block_public(d, why)
            notes.append(f"{d['id']}: 公開に載せない（{why}）。非公開のサイトでだけ載る")
    return notes


def mark_internal_page(text: str, note: str = INTERNAL_NOTE) -> str:
    """頁の上（body の直後）に note の 1 行（既定は「社内向けの文書（客先には出さない）」）を入れる。既に入っていれば変えない（統括 2026-12-25）。"""
    if INTERNAL_NOTE in text or _NOTE_MARK in text:
        return text
    line = (f'<p role="note" {_NOTE_MARK} style="margin:0;padding:.4rem 1rem;background:#fff4d6;color:#4a3400;'
            f'border-bottom:1px solid #d9b860;font-weight:bold">{note}</p>')
    m = re.search(r"<body[^>]*>", text, re.I)
    return text[: m.end()] + line + text[m.end():] if m else line + text


def pages_internal_rows(written: list[tuple[dict, list[str]]]) -> list[tuple[str, bool]]:
    """非公開のサイトでだけ載る社内向けの文書のファイル（名前は _ のまま）と、公開のサイトでは Pages の組み立てを止めるか
    （単金・見積・個人の名前を持つ文書に「出す」の行がある）。tools/build_pages.py が一覧（LIST）で読む。統括 2026-12-25"""
    return [(f, tailor.private_only(d) == "行") for d, fs in written if internal_doc(d) and tailor.private_only(d) for f in fs]


def pages_internal(written: list[tuple[dict, list[str]]]) -> list[str]:
    return [f for f, _stop in pages_internal_rows(written)]


def write_pages_internal(out: pathlib.Path, written: list[tuple[dict, list[str]]]) -> None:
    """一覧（_pages-internal.txt。1 行 1 ファイル、止める印はタブの後）を書く。載せる文書が無ければ消す。"""
    import build_pages as BP
    rows = pages_internal_rows(written)
    p = out / BP.LIST
    if rows:
        p.write_text("".join(f"{f}\t{BP.STOP}\n" if stop else f"{f}\n" for f, stop in rows), encoding="utf-8")
    elif p.exists():
        p.unlink()


def mark_internal_files(out: pathlib.Path, written: list[tuple[dict, list[str]]], fictional: bool = False) -> None:
    """Pages に載せる社内向けの文書（公開でも載るものと、非公開のサイトでだけ載るもの）の HTML に、頁の上の 1 行を入れる
    （作った道具に依らず、書いた後に入れる）。公開に出す文書で、案件が架空（fictional）なら、見本の 1 行にする（backlog 580）。"""
    for d, fs in written:
        if not on_pages(d):
            continue
        for f in fs:
            p = out / f
            if f.endswith(".html") and p.is_file():
                text = p.read_text(encoding="utf-8")
                new = mark_internal_page(text, SAMPLE_NOTE if fictional and tailor.published(d) else INTERNAL_NOTE)
                if new != text:
                    p.write_text(new, encoding="utf-8")


def internal_pages_html(docs: list[tuple[dict, list[str]]]) -> str:
    """成果物一覧の頁の一番上の節: Pages に出すと決めた社内向けの文書へのリンク。目録の pages_entry（例「はじめて参画する方へ」）の
    ある文書はその見出しで先に置き、ほかは「社内向けの文書（Pages に出すと決めたもの）」にまとめる。出す文書が無ければ空（切れた
    リンクを作らない）。"""
    def link(d: dict, fs: list[str]) -> str:
        h = next((f for f in fs if f.endswith(".html")), fs[0] if fs else "")
        return f'<a href="{esc(h)}">{esc(d.get("name", d.get("id", "")))}</a>' if h else ""
    named = [(str(d["pages_entry"]), d, fs) for d, fs in docs if d.get("pages_entry") and link(d, fs)]
    rest = [(d, fs) for d, fs in docs if not d.get("pages_entry") and link(d, fs)]
    if not (named or rest):
        return ""
    body = "".join(f'<h2>{esc(head)}</h2><p class="lead">{link(d, fs)}（社内向け。客先に渡す成果物一覧には載せない）</p>'
                   for head, d, fs in named)
    if rest:
        body += (f"<h2>{esc(INTERNAL_PAGES_HEAD)}</h2><ul>"
                 + "".join(f"<li>{link(d, fs)}（客先に渡す成果物一覧には載せない）</li>" for d, fs in rest) + "</ul>")
    return f'<section id="pages-internal" class="pages-internal">{body}</section>'


# ---------------------------------------------------------------- HTML の表
def esc(v) -> str:
    return html.escape(str(v))


ID_RE = id_shapes.LINK_RE
NIL = '<span class="nil">—</span>'
WIDE = 8            # 列がこれより多い表は、主な列だけを表にし、残りを行の下に「項目: 値」で並べる
# 文の列（説明・規則・例外など）: 中の ID を日本語に言い換え（people.Names.prose）、表では横に広く取る（オーナー 2026-12-19
# 「ID の記載が目立ち視認性が悪い。表は横長でもよい。説明の枠が縦長で見づらい」）。列の多い表でも行の下に回さず列のまま出す
DESC_COLS = ("description", "purpose", "problem", "as_is", "to_be", "change", "detail", "summary",
             "text", "requirement", "proposal", "answer", "reason", "why", "effect", "action", "mitigation", "note", "notes")
RULE_COLS = ("rules", "rule", "exceptions", "exception", "conditions", "condition", "constraints")
SAY_KINDS = ("text", "mid", "long")
SAY_MAX = 6         # 列の多い表で、行の下に回さず列に残す文の列の数
FILTER_MIN = 12     # 件数がこれより多い表には、絞り込みと件数を付け、表の枠の中で縦に送る
PRIMARY = ("id", "title", "name", "term", "question", "requirement", "task", "decision", "text", "item", "choice",   # 重要さの順
           "status", "priority", "kind", "category", "layer", "stage", "due", "owner", "role", "impact", "likelihood")


class Links:
    """頁ごとの行のアンカー（id="id-{ID}"）。同じ ID のアンカーを 1 頁に 2 つ作らない。リンクの張り直しは resolve_links。"""

    def __init__(self):
        self.page = ""
        self.anchored: set[str] = set()

    def start(self, page: str) -> None:
        self.page = page
        self.anchored = set()
        _Seq.n = 0   # 表の番号（t1, t2…）は頁ごとに振り直す（作るたびに同じ中身にするため）
        for name in ("_seq", "_icon_seq"):   # 図の中の id の番号も頁ごとに振り直す（同じ処理の中で 2 回作っても同じ中身）
            if hasattr(diagrams, name):
                setattr(diagrams, name, itertools.count(1))

    def anchor(self, rid) -> str:
        """この頁で最初に出た行だけにアンカーを付ける（同じ ID のアンカーを 2 つ作らない）。"""
        rid = str(rid or "")
        if not rid or rid in self.anchored or not ID_RE.fullmatch(rid):
            return ""
        self.anchored.add(rid)
        return f' id="id-{esc(rid)}"'


LINKS = Links()


def row_id(r: dict) -> str:
    """表の行の ID。id が無く wbs（WBS の番号）だけある行は WBS-{番号}（図の線表・工程の流れがこの形でリンクする）。"""
    if isinstance(r.get("id"), str) and r["id"]:
        return r["id"]
    if r.get("wbs") not in (None, ""):
        return f"WBS-{r['wbs']}"
    return ""


def ref_tag(rid: str) -> str:
    """ID の札。リンク先は仮に #id-{ID} にしておき、全部の頁を作った後で resolve_links が張り直す（定義が無ければ外す）。"""
    return f'<a class="ref" href="#id-{esc(rid)}">{esc(rid)}</a>'


def linkify(text: str) -> str:
    """文の中の ID を、定義のある行へのリンクにする（定義の無い ID は文字のまま）。人の ID は呼び名、YAML の名前は文書の名前に。"""
    text = render_forms.human(text)
    out, last = [], 0
    for m in ID_RE.finditer(text):
        out.append(tbd(esc(text[last:m.start()])))
        rid = m.group(1)
        out.append(f'<a class="idl" href="#id-{esc(rid)}">{esc(rid)}</a>')   # 張り直しは resolve_links
        last = m.end()
    out.append(tbd(esc(text[last:])))
    return "".join(out).replace("\n", "<br>")


TBD_RE = re.compile(r"(?<![A-Za-z0-9_])TBD(?![A-Za-z0-9_])")


def tbd(h: str) -> str:
    """TBD を太字と下線にする（templates/style.yaml の table.tbd。色に頼らない）。"""
    return TBD_RE.sub('<b class="tbd">TBD</b>', h)


def is_empty(v) -> bool:
    if v is None or v == "" or v == [] or v == {}:
        return True
    if isinstance(v, dict):
        return all(is_empty(x) for x in v.values())
    if isinstance(v, list):
        return all(is_empty(x) for x in v)
    return False


def num(v) -> str:
    if isinstance(v, int):
        return f"{v:,}"
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def split_refs(v) -> list[str] | None:
    """ID だけでできた値（例 "RFP-031 RFP-032"、[RQ-005, RQ-006]）なら ID の並び。そうでなければ None。"""
    if isinstance(v, str):
        xs = [x for x in re.split(r"[\s,、・]+", v.strip()) if x]
    elif isinstance(v, list) and all(isinstance(x, str) for x in v):
        xs = [x.strip() for x in v]
    else:
        return None
    return xs if xs and all(ID_RE.fullmatch(x) for x in xs) else None


def cell(v) -> str:
    if is_empty(v):
        return NIL
    refs = split_refs(v)
    if refs:   # 人は ID の札でなく呼び名の文字のリンク（オーナー 2026-12-19）
        # 区切りの「・」は前の名前と 1 つの塊にする（折り返した行の頭に「・」だけが来ないように）
        return "".join(f'<span class="idg"><a class="idl" href="#id-{esc(x)}">{esc(PEOPLE.name(x))}</a>{"・" if i < len(refs) - 1 else ""}</span>'
                       if PEOPLE.is_person(x) else ref_tag(x) for i, x in enumerate(refs))
    if isinstance(v, dict) and "file" in v:   # 出典の場所: RFP の節だけ（原本の YAML の場所は出さない）
        return esc(render_forms.source_text(v)) or NIL
    if isinstance(v, bool):
        return "はい" if v else "いいえ"
    if isinstance(v, (int, float)):
        return num(v)
    if isinstance(v, list):
        vals = [x for x in v if not is_empty(x)]
        if len(vals) == 1:
            return cell(vals[0])
        return '<ul class="vals">' + "".join(f"<li>{cell(x)}</li>" for x in vals) + "</ul>"
    if isinstance(v, dict):
        return ('<dl class="kv">' + "".join(f"<dt>{esc(LABELS.get(str(k), k))}</dt><dd>{ref_cell(k, x)}</dd>"
                                          for k, x in v.items() if not is_empty(x)) + "</dl>")
    return linkify(str(v))


def columns(rows: list[dict]) -> list[str]:
    cols: list[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    return cols


def is_rows(v) -> bool:
    """dict のリスト（入れ子の表にする値）か。"""
    return isinstance(v, list) and len(v) > 0 and all(isinstance(x, dict) for x in v)


def plain(v) -> str:
    if isinstance(v, list):
        return " ".join(plain(x) for x in v)
    if isinstance(v, dict):
        return " ".join(plain(x) for x in v.values())
    return "" if v is None else str(v)


def col_kind(c: str, rows: list[dict]) -> str:
    """列の種類（幅と折り返しを決める）: id / refs / num / short / long / mid / text。"""
    if c == "id" or (c == "wbs" and "id" not in columns(rows)):
        return "id"
    vals = [r.get(c) for r in rows if not is_empty(r.get(c))]
    if not vals:
        return "short"
    if all(split_refs(v) for v in vals):
        return "refs"
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals):
        return "num"
    lens = [len(plain(v)) for v in vals]
    if max(lens) <= 8 and all(not isinstance(v, (list, dict)) for v in vals):
        return "short"
    avg = sum(lens) / len(lens)
    return "long" if avg >= 40 else "mid" if avg >= 16 else "text"


def split_columns(rows: list[dict], cols: list[str]) -> tuple[list[str], list[str]]:
    """列の多い表を「表に出す主な列」と「行の下に並べる残り」に分ける（全部の列を並べると 1 列が数文字の幅になるため）。"""
    if len(cols) <= WIDE:
        return cols, []
    kinds = {c: col_kind(c, rows) for c in cols}
    ranked = sorted((c for c in cols if c in PRIMARY and kinds[c] != "refs"), key=PRIMARY.index)
    keep = ranked[:5]
    for k in ("id", "wbs"):
        if k in cols and k not in keep:
            keep.insert(0, k)
            break
    says = [c for c in cols if c not in keep and kinds[c] in SAY_KINDS and (c in DESC_COLS or c in RULE_COLS)
            and c not in ("note", "notes")]
    keep += sorted(says, key=lambda c: (c not in DESC_COLS, cols.index(c)))[:SAY_MAX]   # 説明→規則・例外の順。横に並べる
    if not any(kinds[c] in ("long", "mid") for c in keep):   # 何の行かが分かる長めの列を 1 つは表に残す
        rest = [c for c in cols if c not in keep and kinds[c] in ("long", "mid", "text")]
        if rest:
            keep.append(max(rest, key=lambda c: sum(len(plain(r.get(c))) for r in rows)))
    keep = [c for c in cols if c in keep]
    order = DESC_COLS + RULE_COLS   # 文の列は 説明 → 決まり → 例外 の順に、何の行かが分かる列の右へ並べる
    keep = [c for c in keep if c not in order] + sorted((c for c in keep if c in order), key=order.index)
    return keep, [c for c in cols if c not in keep]


class _Seq:
    n = 0


def say(v):
    """文の値の中の ID を日本語に（名前の ID は名前に、参照だけの ID は消す）。ID の並び・数・入れ子の表はそのまま。"""
    if isinstance(v, str):
        return v if split_refs(v) else PROSE.prose(render_forms.human(v))
    if isinstance(v, list) and not is_rows(v) and not split_refs(v):
        return [say(x) for x in v]
    if isinstance(v, dict) and "file" not in v and not any(is_rows(x) for x in v.values()):
        return {k: say(x) for k, x in v.items()}
    return v


def width_class(c: str, kind: str) -> str:
    """文の列は横に広く（説明 28em・規則と例外 22em）。表全体は .table-wrap で横に送る。"""
    if kind not in SAY_KINDS:
        return ""
    if c in RULE_COLS:
        return " w-rule"
    if c in DESC_COLS or kind == "long":
        return " w-desc"
    return ""


def table(rows: list[dict], *, nested: bool = False) -> str:
    """行の表。

    - 列の種類で幅と折り返しを変える（ID は折り返さず左に固定・ID の並びは札・数は右寄せ桁区切り・長文に幅を回す）
    - 見出しの行は固定（表の枠の中で縦に送っても残る）。空欄は「—」。行の ID にアンカー（id="id-{ID}"）
    - 列の多い表は、主な列だけを表にし、残りを行の下に「項目: 値」で並べる
    - 入れ子の表（dict のリスト）は、その行の下に小さな表で出す
    - 1 件ごとに tbody にまとめる（絞り込みで、行とその下の詳細を一緒に隠す）
    """
    def nests(v) -> bool:   # 表を中に持つ値（dict のリスト、または dict のリストを持つ dict）。行の下に出す
        return is_rows(v) or (isinstance(v, dict) and any(is_rows(x) for x in v.values()))
    sub_cols = [c for c in columns(rows) if any(nests(r.get(c)) for r in rows)]
    # 人の表（ステークホルダー）: ID の列に呼び名を出し、呼び名の元の列（role）は重ねて出さない（人は ID で見せない）
    persons = bool(rows) and all(PEOPLE.is_person(r.get("id")) for r in rows)
    base = [c for c in columns(rows) if c not in sub_cols and not (persons and c == "role")]
    cols, more = split_columns(rows, base)
    kinds = {c: col_kind(c, rows) for c in cols}
    if persons and "id" in kinds:
        kinds["id"] = "id"
    head = "".join(f'<th class="c-{kinds[c]}{width_class(c, kinds[c])}" scope="col">'
                   f'{esc("役割" if persons and c == "id" else LABELS.get(str(c), c))}</th>' for c in cols)
    body = []
    for r in rows:
        rid = row_id(r)
        idc = "id" if "id" in cols else "wbs" if "wbs" in cols else ""
        tr = ["<tr>"]
        for c in cols:
            if c == idc and persons:
                tr.append(f'<td class="c-id c-person"{LINKS.anchor(rid)}>{esc(PEOPLE.name(r.get(c)))}</td>')
            elif c == idc:
                tr.append(f'<td class="c-id"{LINKS.anchor(rid)}>{esc(r.get(c)) if not is_empty(r.get(c)) else NIL}</td>')
            else:
                v = say(r.get(c)) if kinds[c] in SAY_KINDS else r.get(c)
                tr.append(f'<td class="c-{kinds[c]}{width_class(c, kinds[c])}" data-label="{esc(LABELS.get(str(c), c))}">{ref_cell(c, v)}</td>')
        tr.append("</tr>")
        extra = [(c, say(r.get(c))) for c in more if not is_empty(r.get(c))]
        if extra:
            dl = "".join(f'<div class="{"wide" if len(plain(v)) > 120 else ""}"><dt>{esc(LABELS.get(str(c), c))}</dt><dd>{ref_cell(c, v)}</dd></div>'
                         for c, v in extra)
            tr.append(f'<tr class="more-row"><td class="more" colspan="{len(cols)}"><dl class="kv">{dl}</dl></td></tr>')
        for c in sub_cols:
            v = r.get(c)
            if is_rows(v):
                tr.append(f'<tr class="sub"><td colspan="{len(cols)}"><p class="sub-title">{esc(PROSE.name(rid))}の{esc(LABELS.get(str(c), c))}</p>'
                          f'{table(v, nested=True)}</td></tr>')
            elif nests(v):
                flat = {k: say(x) for k, x in v.items() if not is_rows(x) and not is_empty(x)}
                inner = ('<dl class="kv">' + "".join(f"<div><dt>{esc(LABELS.get(str(k), k))}</dt><dd>{ref_cell(k, x)}</dd></div>"
                                                     for k, x in flat.items()) + "</dl>") if flat else ""
                inner += "".join(f'<p class="sub-title">{esc(LABELS.get(str(k), k))}</p>{table(x, nested=True)}'
                                 for k, x in v.items() if is_rows(x))
                tr.append(f'<tr class="sub"><td colspan="{len(cols)}"><p class="sub-title">{esc(PROSE.name(rid))}の{esc(LABELS.get(str(c), c))}</p>'
                          f'{inner}</td></tr>')
            elif not is_empty(v):
                tr.append(f'<tr class="sub"><td colspan="{len(cols)}">{esc(LABELS.get(str(c), c))}: {ref_cell(c, v)}</td></tr>')
        body.append('<tbody class="rec">' + "".join(tr) + "</tbody>")
    n = len(rows)
    tall = n > FILTER_MIN and not nested
    _Seq.n += 1
    tid = f"t{_Seq.n}"
    bar = ""
    if tall:
        bar = (f'<div class="tbar"><label>表の中を絞り込む <input type="search" data-filter="{tid}" placeholder="ID や言葉"></label>'
               f'<span class="count" id="{tid}-n" aria-live="polite">{n} 件</span></div>')
    return (f'{bar}<div class="table-wrap{" tall" if tall else ""}" tabindex="0" role="region" aria-label="表（{n} 件）">'
            f'<table class="rt" id="{tid}"><thead><tr>{head}</tr></thead>{"".join(body)}</table></div>')


# ---------------------------------------------------------------- 文で読む項目と、表で比べる項目の出し分け（HTML・Word 共通）
# 文で読む: 前提・制約・目的・背景・方針・注意・除外・想定・補足のように、行が「文 1 つ（＋出典・問合せ・状態くらい）」のもの。
# 表で比べる: ID と複数の属性（担当・期限・状態・数値）を持つもの。
# 上書き: 目録（documents.yaml）の章に as: prose|table（章の全部）か as: {項目: prose|table}、
#         原本の YAML の meta.as: {項目: prose|table}。上書きが無ければ下の prose_mode が決める。
PROSE_KEYS = {"purpose", "purposes", "objectives", "goals", "background", "assumptions", "constraints", "premises",
              "policy", "policies", "principles", "notes", "caveats", "cautions", "exclusions", "out_of_scope",
              "in_scope", "supplements", "remarks", "conditions", "expectations"}
AUX_KEYS = {"id", "source", "sources", "rfp", "inquiry", "inquiries", "question", "questions", "refs", "related",
            "status", "br", "nf", "fn", "rq", "requests", "terms"}   # 文の後ろに小さく添える（名前が主・ID は従）


def as_override(key: str, part: dict | None = None, doc: dict | None = None) -> str | None:
    """目録の章・原本の meta の as（prose|table）。章の as が文字なら章の全部、dict なら項目ごと。YAML の meta が章より勝つ。"""
    for src in ((doc or {}).get("meta") if isinstance((doc or {}).get("meta"), dict) else {}, part or {}):
        a = src.get("as")
        if isinstance(a, dict) and str(a.get(key, "")) in ("prose", "table"):
            return str(a[key])
        if isinstance(a, str) and a in ("prose", "table") and src is part:
            return a
    return None


def prose_mode(key: str, rows: list[dict], part: dict | None = None, doc: dict | None = None) -> bool:
    """この項目（dict のリスト）を、表でなく箇条書きの文で出すか。"""
    ov = as_override(key, part, doc)
    if ov:
        return ov == "prose"
    if not is_rows(rows) or any(is_rows(r.get(c)) for r in rows for c in r):   # 入れ子の表を持つものは表
        return False
    cols = columns(rows)
    main = [c for c in cols if c not in AUX_KEYS and col_kind(c, rows) not in ("id", "refs")]
    if not main or col_kind(main[0], rows) not in ("text", "mid", "long", "short"):
        return False
    if not all(isinstance(r.get(main[0]), str) or is_empty(r.get(main[0])) for r in rows):   # 主の項目は文
        return False
    attrs = [c for c in main[1:] if col_kind(c, rows) in ("short", "num")]
    if len(main) == 1:
        return True                                         # 文 1 つ（＋出典・問合せ・状態）
    return key in PROSE_KEYS and len(main) <= 3 and not attrs   # 前提・制約・目的などは、補足の文が 1〜2 つあっても文で読む


def prose_parts(rows: list[dict]) -> list[tuple[str, list[tuple[str, object]], list[tuple[str, object]]]]:
    """各行を (主の文, 補足の (項目, 値), 添える (項目, 値)) に分ける。HTML と Word が同じ分け方を使う。"""
    cols = columns(rows)
    main = [c for c in cols if c not in AUX_KEYS and col_kind(c, rows) not in ("id", "refs")]
    out = []
    for r in rows:
        head = plain(r.get(main[0])) if main else ""
        extra = [(c, r.get(c)) for c in main[1:] if not is_empty(r.get(c))]
        aux = [(c, r.get(c)) for c in cols if c not in main and not is_empty(r.get(c))]
        out.append((head, extra, aux))
    return out


def prose_docx(doc, rows: list[dict]) -> None:
    """Word の箇条書きの文。補足は次の行、出典・問合せ・未決・ID は文の後ろに小さく灰色で添える。"""
    from docx.shared import Pt, RGBColor
    gray, small = RGBColor.from_string(ST.color("gray")), Pt(ST.pt("note", "word"))
    for head, extra, aux in prose_parts(rows):
        para = doc.add_paragraph(style="List Bullet" if "List Bullet" in {x.name for x in doc.styles} else None)
        para.add_run(head or "—")
        for c, v in extra:
            r = para.add_run(f"\n{LABELS.get(c, c)}: {text_of(v)}")
            r.font.color.rgb, r.font.size = gray, small
        tags = []
        for c, v in aux:
            refs = split_refs(v)
            tags.append(" ".join(refs) if refs else f"{LABELS.get(c, c)}: {' '.join(plain(x) for x in v.values()) if isinstance(v, dict) else text_of(v)}")
        if tags:
            r = para.add_run("  " + "  ".join(tags))
            r.font.color.rgb, r.font.size = gray, small


def aux_html(c: str, v) -> str:
    refs = split_refs(v)
    if refs and c in REFS.REF_KEYS and all(REF.is_ref(x) for x in refs):   # 根拠は文書の名前と節（オーナー 2026-12-20）
        return f'<span class="pnote">根拠: {REF.html(refs, esc)}</span>'
    if refs and all(REF.in_list(x) for x in refs):   # 決定・問合せは「決定: 決定の記録 No.20・No.21」（ID を並べない）
        return f'<span class="pnote">{esc(LABELS.get(c, c))}: {REF.html(refs, esc)}</span>'
    if refs:
        return " ".join(f'<a class="pref" href="#id-{esc(x)}">{esc(PEOPLE.name(x) if PEOPLE.is_person(x) else x)}</a>' for x in refs)   # 空白で区切る（区切りが無いと折り返せず、モバイルで横にはみ出す）
    if isinstance(v, dict) and "file" in v:   # 出典の場所: RFP の節だけ（原本の YAML の場所は出さない）
        t = render_forms.source_text(v)
        return f'<span class="pnote">{esc(LABELS.get(c, c))}: {esc(t)}</span>' if t else ""
    return f'<span class="pnote">{esc(LABELS.get(c, c))}: {cell(v)}</span>'


def _aux_dedupe(aux):
    """根拠の ID（rfp など）があれば、同じ所を指す出典の場所（file・loc の dict）は重ねて出さない。"""
    if any(c in REFS.REF_KEYS and not isinstance(v, dict) for c, v in aux):
        return [(c, v) for c, v in aux if not (isinstance(v, dict) and "file" in v)]
    return aux


def prose(rows: list[dict]) -> str:
    """文で読む項目: 見出しの下に箇条書きの文。出典・問合せ・未決・ID は文の後ろに小さく灰色のリンクで添える。"""
    items = []
    for r, (head, extra, aux) in zip(rows, prose_parts(rows)):
        rid = row_id(r)
        text = linkify(say(head)) if head else NIL   # 文の中の ID は日本語に（ID は後ろに小さく添える）
        body = text + "".join(f'<span class="pextra">{esc(LABELS.get(c, c))}: {cell(say(v))}</span>' for c, v in extra)   # 補足の文は次の行に
        tags = " ".join(t for t in (aux_html(c, v) for c, v in _aux_dedupe(aux)) if t)
        tail = f'<span class="paux">{tags}</span>' if tags else ""
        items.append(f'<li{LINKS.anchor(rid)}>{body}{tail}</li>')
    return f'<ul class="prose">{"".join(items)}</ul>'


PARA_KEYS = {"purpose", "purposes", "objectives", "goals", "background"}   # 箇条書きでなく文章（段落）で読ませる項目（オーナー 2026-12-20）


def paragraphs(rows: list[dict]) -> str:
    """背景・目的: 箇条書きでなく段落の文章。補足（測り方など）は「測り方は、…。」と文で続け、根拠と問合せは段落の後ろに小さく。
    同じ根拠が続く文は 1 つの段落にまとめる。"""
    blocks: list[list] = []
    for r, (head, extra, aux) in zip(rows, prose_parts(rows)):
        sent = linkify(say(head)).rstrip("。") + "。" if head else ""
        for c, v in extra:
            sent += f"{esc(LABELS.get(c, c))}は、{cell(say(v)).rstrip('。')}。"
        tags = " ".join(t for t in (aux_html(c, v) for c, v in _aux_dedupe(aux)) if t)
        sent = f'<span{LINKS.anchor(row_id(r))}>{sent}</span>'   # 行の ID のアンカーは文ごと（段落にまとめてもリンクが届く）
        if blocks and blocks[-1][1] == tags and tags:
            blocks[-1][0].append(sent)
        else:
            blocks.append([[sent], tags])
    out = "".join('<p class="para">' + "".join(ss) + (f'<span class="paux">{tg}</span>' if tg else "") + "</p>" for ss, tg in blocks)
    return f'<div class="paras">{out}</div>'


def diagram_model(doc: dict) -> tuple[list[dict], list[dict]] | None:
    """architecture.yaml の diagram（layers・flows）。無ければ items の layer から層ごとに並べる。"""
    dg = doc.get("diagram") if isinstance(doc, dict) else None
    if isinstance(dg, dict) and dg.get("layers"):
        return [l for l in dg["layers"] if isinstance(l, dict)], [f for f in dg.get("flows") or [] if isinstance(f, dict)]
    layers: dict[str, list[dict]] = {}
    for it in (doc.get("items") or []) if isinstance(doc, dict) else []:
        if isinstance(it, dict) and it.get("layer"):
            label = str(it.get("name") or it.get("choice") or "").removeprefix("案:").strip()
            layers.setdefault(str(it["layer"]), []).append({"id": it.get("id"), "name": f"{it.get('id')} {label}"})
    if not layers:
        return None
    return [{"id": k, "name": k, "components": v} for k, v in layers.items()], []


def wrap(text: str, n: int, lines: int = 2) -> list[str]:
    cut = [text[i:i + n] for i in range(0, len(text), n)]
    got = LB.mend(text, cut, n, len, "len")
    if len(got) > lines >= len(cut):   # 切らずに出ていた文を、折り直しで切らない
        got = cut
    out = got[:lines]
    if len(got) > lines:
        out[-1] = out[-1][:n - 1] + "…"
    return out


def svg_diagram(doc: dict, title: str) -> str:
    model = diagram_model(doc)
    if not model:
        return ""
    layers, flows = model
    derived = not (isinstance(doc.get("diagram"), dict) and doc["diagram"].get("layers"))
    W, LW, BAND, GAP = 1120, 150, 96, 14
    pos: dict[str, tuple[float, float, float]] = {}
    body = []
    for li, layer in enumerate(layers):
        y = 20 + li * (BAND + GAP)
        comps = [c for c in layer.get("components") or [] if isinstance(c, dict)]
        body.append(f'<rect x="10" y="{y}" width="{W - 20}" height="{BAND}" fill="var(--bg2)" stroke="var(--border)"/>')
        for k, line in enumerate(wrap(str(layer.get("name", "")), 9)):
            body.append(f'<text x="22" y="{y + 40 + k * 18}" font-size="13" font-weight="700" fill="var(--text)">{esc(line)}</text>')
        n = max(len(comps), 1)
        bw = min(220, (W - LW - 30 - GAP * (n - 1)) / n)
        for ci, c in enumerate(comps):
            x = LW + ci * (bw + GAP)
            body.append(f'<rect x="{x:.0f}" y="{y + 16}" width="{bw:.0f}" height="{BAND - 32}" rx="3" fill="var(--bg)" stroke="var(--accent)"/>')
            label = str(c.get("name", c.get("id", "")))
            per = max(int(bw // 13), 4)
            lines = wrap(label, per) + ([f"（{c['tech']}）"] if c.get("tech") else [])
            for k, line in enumerate(lines[:3]):
                body.append(f'<text x="{x + 8:.0f}" y="{y + 36 + k * 16}" font-size="12" fill="var(--text)">{esc(line[:per])}</text>')
            pos[str(c.get("id"))] = (x + bw / 2, y + 16, y + BAND - 16)
    for f in flows:
        a, b = pos.get(str(f.get("from"))), pos.get(str(f.get("to")))
        if not a or not b:
            continue
        down = b[1] >= a[1]
        y1, y2 = (a[2], b[1]) if down else (a[1], b[2])
        body.append(f'<line x1="{a[0]:.0f}" y1="{y1}" x2="{b[0]:.0f}" y2="{y2}" stroke="var(--accent)" stroke-width="1.5" marker-end="url(#arr)"/>')
        if f.get("label"):
            body.append(f'<text x="{(a[0] + b[0]) / 2 + 6:.0f}" y="{(y1 + y2) / 2:.0f}" font-size="11" fill="var(--muted)">{esc(f["label"])}</text>')
    H = 20 + len(layers) * (BAND + GAP)
    names = "・".join(str(l.get("name")) for l in layers)
    return (f'<figure><svg viewBox="0 0 {W} {H}" role="img" aria-label="{esc(title)}の全体図。層: {esc(names)}" '
            f'style="width:100%;height:auto;max-width:{W}px">'
            '<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
            '<path d="M0,0 L10,5 L0,10 z" fill="var(--accent)"/></marker></defs>'
            + "".join(body) + '</svg><figcaption>' + esc(title) + ('の全体図（層ごとに並べただけ。流れは描いていない）' if derived
                                         else 'の全体図') + '</figcaption></figure>')


# ---------------------------------------------------------------- 想定の画面（functional-requirements の screens。DOC-R02）
NAMES: dict[str, str] = {}   # ID → 名前（document_html が原本の全部から作る。画面の表で ID の代わりに名前を出す）
PEOPLE = people.People()     # 人の呼び名（document_html が読み込む）。人は ID で見せない（オーナー 2026-12-19）
PROSE = people.Names()       # 説明の文の ID を日本語にする（document_html が読み込む。オーナー 2026-12-19）


def build_names(srcs: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    for doc in srcs.values():
        if not isinstance(doc, dict):
            continue
        for key in ("items", "processes", "screens"):
            for r in doc.get(key) or [] if isinstance(doc.get(key), list) else []:
                if isinstance(r, dict) and isinstance(r.get("id"), str):
                    nm = r.get("label") or r.get("name") or r.get("role") or r.get("term")
                    if nm:
                        out.setdefault(r["id"], str(nm))
    for rel, doc in srcs.items():   # 画面の名前は画面一覧を正にする（要件の想定の画面の古い名前を出さない）
        if str(rel).endswith("02-screens/screens.yaml") and isinstance(doc, dict):
            out.update({r["id"]: str(r["name"]) for r in doc.get("items") or [] if isinstance(r, dict) and isinstance(r.get("id"), str) and r.get("name")})
    return out


def _named(ids) -> str:
    """ID の並びを「名前（小さな ID の札）」の並びにする。名前が主、ID は従（オーナーの方針 2026-12-19）。"""
    out = []
    for x in ids if isinstance(ids, list) else ([ids] if ids not in (None, "") else []):
        x = str(x)
        if people.SH_ID.fullmatch(x) or x.startswith("TBD"):
            out.append(esc(PEOPLE.name(x) if PEOPLE.is_person(x) else NAMES.get(x, "未定" if x.startswith("TBD") else x)))
            continue
        nm = NAMES.get(x)
        out.append(f'{esc(nm)} <small class="meta">{ref_tag(x)}</small>' if nm else (ref_tag(x) if ID_RE.fullmatch(x) else esc(x)))
    return "<br>".join(out) or NIL


def screens_summary(rows: list[dict]) -> str:
    def count(key: str) -> str:
        c: dict[str, int] = {}
        for r in rows:
            vals = r.get(key) if isinstance(r.get(key), list) else [r.get(key)]
            for v in vals or ["（未記入）"]:
                v = ("未定" if str(v).startswith("TBD") else PEOPLE.name(v) if PEOPLE.is_person(v)
                     else NAMES.get(str(v), str(v))) if v not in (None, "") else "（未記入）"
                c[v] = c.get(v, 0) + 1
        return "・".join(f"{k} {n}" for k, n in c.items())
    n_fn = len({str(f) for r in rows for f in (r.get("functions") or []) if f})
    opened = sum(1 for r in rows if diagrams.screen_open(r))
    asked = sum(1 for r in rows if r.get("inquiry") or r.get("question"))
    return (f'<p class="lead-sum">画面数 <b>{len(rows)}</b>（載る機能 {n_fn}）。'
            f'使う人ごと（1 つの画面を何人もが使うので、合計は画面数より多い）: {esc(count("users"))}。'
            f'端末ごと: {esc(count("device"))}。種類ごと: {esc(count("type"))}。'
            + (f"有無・分け方・使う人が決まっていない画面 {opened}（橙の札）。" if opened else "")
            + (f"問合せ・未決を添えた画面 {asked}。" if asked else "") + "</p>")


def screens_html(rows: list[dict], tag: str | None = None) -> str:
    """想定の画面一覧。上に画面数の内訳（文）、下に表（画面・使う人・種類・端末・載る機能・業務・目的）。"""
    rows = [r for r in rows if isinstance(r, dict)]
    if not rows:
        return '<p class="empty">想定の画面が原本に無い</p>'
    head = ("<h4>想定の画面一覧" + (f'　<span class="tag">{esc(tag)}</span>' if tag else "") + "</h4>")
    cols = [("画面", "mid"), ("目的", "long"), ("使う人", "mid"), ("種類", "short"), ("端末", "short"), ("載る機能", "long"),
            ("業務", "mid"), ("問合せ・未決", "refs")]   # 表は横に長くてよい。文の列を広く（オーナー 2026-12-19）
    th = "".join(f'<th class="c-{k}" scope="col">{esc(n)}</th>' for n, k in cols)
    body = []
    for r in rows:
        sid = str(r.get("id") or "")
        name = esc(r.get("name") or r.get("label") or sid)
        st = r.get("status")
        if diagrams.screen_open(r):
            st = f"{st}・未決" if st else "未決"
        refs = [str(x) for k in ("inquiry", "question") for x in (r.get(k) or []) if x]
        tds = [f'<td class="c-mid"{LINKS.anchor(sid)}><b>{name}</b> <small class="meta">{esc(sid)}</small>'
               + (f' <span class="tag">{esc(st)}</span>' if st else "") + "</td>",
               f'<td class="c-long" data-label="目的">{esc(PROSE.prose(PEOPLE.humanize(r.get("purpose") or ""))) or NIL}</td>',
               f'<td class="c-mid" data-label="使う人">{_named(r.get("users"))}</td>',
               f'<td class="c-short" data-label="種類">{esc(r.get("type") or "") or NIL}</td>',
               f'<td class="c-short" data-label="端末">{esc("・".join(map(str, r.get("device") or [])) if isinstance(r.get("device"), list) else (r.get("device") or "")) or NIL}</td>',
               f'<td class="c-long" data-label="載る機能">{_named((r.get("functions") or []) + ([r["fn"]] if r.get("fn") else []))}</td>',
               f'<td class="c-mid" data-label="業務">{_named(r.get("bp"))}</td>',
               f'<td class="c-refs" data-label="問合せ・未決">{ref_cell("inquiry", refs) if refs else NIL}</td>']   # 問合せ一覧 No.27 の形
        body.append('<tbody class="rec"><tr>' + "".join(tds) + "</tr></tbody>")
    return (head + screens_summary(rows) + '<div class="table-wrap"><table class="rt"><thead><tr>' + th + "</tr></thead>"
            + "".join(body) + "</table></div>")


# ---------------------------------------------------------------- 機能要件を業務単位に（オーナー指摘 2026-12-20）
ALL_SRCS: dict = {}   # document_html が入れる（全部の原本。業務要件を引く）
FR_MAIN = [("description", "処理概要"), ("roles", "使う人"), ("rules", "決まり"), ("exceptions", "例外")]   # 文の列は横に並べる（行の下に回さない）
FR_MORE = ["inputs", "outputs", "volume", "br", "inquiry", "question", "decided_by", "source"]


def _br_doc() -> dict:
    return next((d for r, d in ALL_SRCS.items() if str(r).endswith("business-requirements.yaml") and isinstance(d, dict)), {})


def fr_table_html(doc: dict) -> str:
    """機能要件の表: 業務 → 機能 → 種類 → 処理概要 → 使う人 → ID。業務は 機能要件 → 業務要件（br）→ 業務（process）でたどる。
    複数の業務にまたがる機能は業務の欄に全部書き、業務の絞り込みではどの業務を選んでも出る（オーナー決定 2026-12-20）。
    並びは最初の業務の順。入力・出力・決まり・量・例外・根拠などは行の下に並べる。"""
    import req_model as RM
    br = _br_doc()
    pairs = RM.fn_by_process(doc, br)
    names = RM.process_names(br)
    if not pairs:
        return '<p class="empty">機能要件が原本に無い</p>'
    rows_ = [it for it, _ in pairs]
    kinds = {k: col_kind(k, rows_) for k, _ in FR_MAIN}
    cls = {k: f"c-{kinds[k]}{width_class(k, kinds[k])}" for k, _ in FR_MAIN}
    cols = ["業務", "機能", "種類"] + [lb for _, lb in FR_MAIN] + ["ID"]
    head = ('<th class="c-biz" scope="col">業務</th><th class="c-mid" scope="col">機能</th><th class="c-short" scope="col">種類</th>'
            + "".join(f'<th class="{cls[k]}" scope="col">{esc(lb)}</th>' for k, lb in FR_MAIN)
            + '<th class="c-short" scope="col">ID</th>')
    body, prev = [], None
    for it, ps in pairs:
        fid = str(it.get("id") or "")
        first = ps[0] if ps else ""
        biz = "".join(f'<span class="biz">{esc(names.get(b, b))}</span>' for b in ps) or '<span class="nil">（業務が引けない）</span>'
        tds = [f'<td class="c-biz" data-label="業務">{biz}</td>',
               f'<td class="c-mid" data-label="機能"><b>{esc(it.get("name") or it.get("label") or fid)}</b></td>',
               f'<td class="c-short" data-label="種類">{esc(it.get("kind") or "機能")}</td>']
        for k, lb in FR_MAIN:
            v = say(it.get(k)) if kinds[k] in SAY_KINDS else it.get(k)
            tds.append(f'<td class="{cls[k]}" data-label="{esc(lb)}">{cell(v)}</td>')
        tds.append(f'<td class="c-short meta" data-label="ID"{LINKS.anchor(fid)}>{esc(fid) or NIL}</td>')   # ID は右端の従（名前が主）
        extra = [(c, say(it.get(c)) if c not in AUX_KEYS else it.get(c)) for c in FR_MORE if not is_empty(it.get(c))]
        extra += [(c, say(v)) for c, v in it.items() if c not in FR_MORE and c not in ("id", "name", "label", "kind", "description", "roles")
                  and not is_empty(v)]
        more = ""
        if extra:
            dl = "".join(f'<div class="{"wide" if len(plain(v)) > 120 else ""}"><dt>{esc(LABELS.get(str(c), c))}</dt><dd>{ref_cell(c, v)}</dd></div>'
                         for c, v in extra)
            more = f'<tr class="more-row"><td class="more" colspan="{len(cols)}"><dl class="kv">{dl}</dl></td></tr>'
        cont = " cont" if first and first == prev else ""
        prev = first
        body.append(f'<tbody class="rec{cont}" data-proc="{esc(" ".join(ps))}"><tr>' + "".join(tds) + "</tr>" + more + "</tbody>")
    _Seq.n += 1
    tid = f"t{_Seq.n}"
    opts = "".join(f'<option value="{esc(b)}">{esc(n)}</option>' for b, n in names.items()
                   if any(b in ps for _, ps in pairs))
    n_multi = sum(1 for _, ps in pairs if len(ps) > 1)
    lead = (f'<p class="lead-sum">機能要件 <b>{len(pairs)}</b> 件を業務ごとに並べた（業務 → 機能 → 処理概要）。'
            f'業務は、機能の根拠の業務要件が属する業務からたどる。複数の業務にまたがる機能 {n_multi} 件は、業務の欄に全部の業務を書き、'
            '最初の業務の所に置いた。業務を選んで絞り込むと、その業務に入る機能が全部出る。画面は「画面（想定）」の画面一覧にある。</p>')
    bar = (f'<div class="tbar" data-pfilter="{tid}"><label>業務で絞り込む <select><option value="">全部の業務</option>{opts}</select></label>'
           f'<label>言葉で絞り込む <input type="search" placeholder="機能の名前や言葉"></label>'
           f'<span class="count" id="{tid}-n" aria-live="polite">{len(pairs)} 件</span></div>')
    return (lead + bar + f'<div class="table-wrap tall fr-biz" tabindex="0" role="region" aria-label="機能要件（業務単位。{len(pairs)} 件）">'
            f'<table class="rt" id="{tid}"><thead><tr>{head}</tr></thead>{"".join(body)}</table></div>')


def screen_flow_note(screens: list) -> str:
    """画面一覧の下に、遷移の一覧（画面 → 行き先の画面。推したものは「推定」）。"""
    import req_model as RM
    scs = RM.live([s for s in screens if isinstance(s, dict)])
    es = RM.screen_edges(scs)
    if not es:
        return ""
    nm = {str(s.get("id")): str(s.get("label") or s.get("name") or s.get("id")) for s in scs}
    by: dict[str, list[dict]] = {}
    for e in es:
        by.setdefault(e["from"], []).append(e)
    rows_ = "".join(
        f'<tbody class="rec"><tr><td class="c-mid"><b>{esc(nm.get(a, a))}</b> <small class="meta"><a class="idl" href="#id-{esc(a)}">{esc(a)}</a></small></td>'
        f'<td class="c-long">{"、".join(f'<a class="idl" href="#id-{esc(e["to"])}">' + esc(nm.get(e["to"], e["to"])) + "</a>" + (" <small class=meta>（推定）</small>" if e["inferred"] else "") for e in ls)}</td></tr></tbody>'
        for a, ls in by.items())
    n_inf = sum(1 for e in es if e["inferred"])
    return (f'<h4>画面の遷移（想定）</h4><p class="lead-sum">遷移 {len(es)} 本'
            + (f'（うち遷移先の記載が無く、画面の種類から推した遷移 {n_inf} 本。「推定」と書いた）' if n_inf else "")
            + '。図は上の「画面の遷移図」。画面の項目と細かな遷移は設計で決める。</p>'
            f'<div class="table-wrap"><table class="rt"><thead><tr><th class="c-mid" scope="col">画面</th>'
            f'<th class="c-long" scope="col">行き先の画面</th></tr></thead>{rows_}</table></div>')


@contextlib.contextmanager
def file_labels(rel: str):
    """この原本を描く間だけ、原本ごとの見出し（FILE_LABELS）に替える。HTML・Word・発注元の様式（render_forms）で使う。"""
    over = FILE_LABELS.get(pathlib.PurePosixPath(rel).name, {})
    saved = {k: LABELS.get(k) for k in over}
    LABELS.update(over)
    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                LABELS.pop(k, None)
            else:
                LABELS[k] = v


def body_html(rel: str, doc: dict, old_figure: bool = True, part: dict | None = None) -> str:
    """原本の YAML の中身（詳細の層: 表と値）。old_figure は、章に figures が無いときの前の全体図（層ごとの箱）。"""
    if pathlib.PurePosixPath(rel).name == "inquiries.yaml":
        doc = origins.without_summary(doc)
    with file_labels(rel):
        return _body_html(rel, doc, old_figure, part)


def _body_html(rel: str, doc: dict, old_figure: bool, part: dict | None) -> str:
    if not isinstance(doc, dict) or doc.get("_broken"):
        return '<p class="empty">この節の内容を読み込めなかった（作り直しが必要）</p>'
    out = []
    if old_figure and pathlib.PurePosixPath(rel).name == "architecture.yaml":
        out.append(svg_diagram(doc, TITLES["architecture.yaml"]))
    if rel == kickoff.FILE:   # PJ 開始前の取り決め → PJ 運営ガイドライン（社内向け）の章（tools/kickoff.py）
        return kickoff.guide_html(list((part or {}).get("keys") or [k for k, _ in kickoff.CHAPTERS]), doc, _FIG_DATA, esc, table)
    if plan_docs.kind_of(rel):   # 全体テスト計画・移行計画（文＋表＋図の節。tools/plan_docs.py）
        return plan_docs.section_html(plan_docs.kind_of(rel), doc, esc, table, figure=_figure, name=render_forms.flat, part=part,
                                      data=_FIG_DATA)
    only = set((part or {}).get("keys") or [])
    skip = set((part or {}).get("skip_keys") or [])
    levels = (part or {}).get("levels") or {}      # {項目: 何段目まで}。例: PJ 計画書の WBS は一番上の段だけ（詳細は WBS の Excel）
    notes = (part or {}).get("key_notes") or {}    # {項目: 表の前に置く 1 文}
    where = (part or {}).get("key_where") or {}    # {項目: {列: 正規表現}}。全部の列が合う行だけを出す（スライドの where と同じ）
    keep = (part or {}).get("key_cols") or {}      # {項目: [出す列]}。詳細の列は別の文書（Excel）で管理するとき（オーナー指摘 101）
    is_plan = pathlib.PurePosixPath(rel).name == "plan.yaml"
    items = sorted(doc.items(), key=lambda kv: kv[0] != "project_goals") if is_plan else doc.items()   # PJ の目標を最初に（業務の目的より前）
    if (part or {}).get("always"):   # 原本に項目が無くても出す章（開発計画の既定の節）
        items = list(items) + [(k, None) for k in (part.get("keys") or []) if k not in doc]
    for key, val in items:
        if key in ("meta", "diagram", kickoff.ATTACH) or (only and key not in only) or key in skip:
            continue
        if key == "overview" and pathlib.PurePosixPath(rel).name == "business-requirements.yaml":
            continue   # 業務全体図の設定（図と直後の表に出す。tools/business_overview.py）
        with_ = ((part or {}).get("rows_with") or {}).get(key)   # {項目: 値のある行だけにする欄}
        if with_ and isinstance(val, list):
            val = [r for r in val if isinstance(r, dict) and r.get(with_)]
        if key in ("subsystems", "subsystems_common"):   # サブシステムの定義は全体の版の構成の章にだけ出す（tools/subsystems.py）
            if key == "subsystems" and (part or {}).get("subsystem_overview"):
                out.append(SUBSYS.overview_html(SPLIT.get("srcs") or {rel: doc}, SPLIT.get("docs") or {}, esc,
                                                lambda x: PEOPLE.name(x) if PEOPLE.is_person(x) else str(x)))
            continue
        if is_plan and key in pj_manage.HTML_KEYS:   # PJ の目標と達成基準・PJ の運営（文＋表＋図。tools/pj_manage.py）
            out.append(pj_manage.section_html(key, doc, esc, table, figure=_figure, name=render_forms.flat,
                                              group=(part or {}).get("sections")))   # 部ごとに出す節の組（課題とリスク・PJ の運営）
            if key == "project_goals" and plan_docs.quality_note(_FIG_DATA.get("test-plan"), _FIG_DATA):   # 品質の目標の要約と全体テスト計画書への参照
                out.append(f'<p class="fig-note">{esc(plan_docs.quality_note(_FIG_DATA.get("test-plan"), _FIG_DATA))}</p>')
            continue
        if key in levels and isinstance(val, list):
            n = int(levels[key])
            val = [r for r in val if not isinstance(r, dict) or str(r.get("wbs", "")).count(".") < n]
        if key == "screens" and isinstance(val, list):
            out.append(screens_html(val, (part or {}).get("tag")))
            out.append(screen_flow_note(val))
            continue
        if key == "items" and pathlib.PurePosixPath(rel).name == "functional-requirements.yaml" and isinstance(val, list):
            out.append(fr_table_html(doc))   # 業務 → 機能 → 処理概要（オーナー指摘 2026-12-20）
            continue
        if pathlib.PurePosixPath(rel).name == "estimate.yaml":   # 客先向けの見積: 金額のサマリと前提だけ（単金・作業日数・人日は社内用の見積内訳）
            parts_ = estimate.customer_parts(key, val, doc, _FIG_DATA.get("plan"))
            if parts_ is not None:
                out.append(estimate.parts_html(parts_, esc, table))
                continue
            if key == "costs":
                val = estimate.mask_costs(val)   # 人の作業の費用は単価と数量を出さない（単価が単金になる）
            if key == "assumptions":
                val = estimate.assumptions_shown(val)
        note = None
        if key == "costs" and isinstance(val, list):
            note = estimate.monthly_note(val)
            val = estimate.costs_shown(val)   # 費用の金額は千円
        label = "" if key == "items" else f"<h4>{esc(LABELS.get(key, key))}</h4>"
        if notes.get(key):
            label += f'<p class="fig-note">{esc(notes[key])}</p>'
        if key in where and isinstance(val, list):
            val = [x for x in val if isinstance(x, dict) and all(re.search(p, str(x.get(c) or "")) for c, p in where[key].items())]
        if key in keep and isinstance(val, list):
            val = [{c: x.get(c) for c in keep[key] if c in x} if isinstance(x, dict) else x for x in val]
        if isinstance(val, list) and val and all(isinstance(x, dict) for x in val):
            out.append(label + ((paragraphs(val) if key in PARA_KEYS else prose(val)) if prose_mode(key, val, part, doc) else table(val)))
        else:
            out.append(label + f'<div class="val">{cell(val)}</div>')
        if note:
            out.append(f'<p class="note">{esc(note)}</p>')
    return "".join(out)


_FIG_DATA: dict = {}
_FIG_DOC = ""
SPLIT: dict = {}   # サブシステムごとに分けたとき: {srcs: 全部の原本, docs: {SS-01: (文書の名前, HTML のファイル名)}}（render が入れる）


def shipped(text: str) -> str:
    """文書と一緒に配る css・js から、作る側のコメントを除く（js は行の頭の // だけ。文字列の中の // は残す）。"""
    text = re.sub(r"(?s)/\*.*?\*/", "", text)
    return re.sub(r"\n{2,}", "\n", re.sub(r"(?m)^\s*//.*$", "", text))


def _figure(kind: str) -> str:
    """節の中に置く図（PJ の運営のエスカレーション・版数の上げ方・レビューの流れ）。document_html が入れた原本で描く。"""
    return diagrams.render_figure(kind, _FIG_DATA, doc_id=_FIG_DOC)


def page(title: str, body: str, nav: str = "", at: str = "index.html", top: str = "") -> str:
    """1 枚の HTML。CSS と JS は deliverables/assets/ を相対で読む（at は deliverables/ からのこの頁のパス）。
    top: 目次と本文の上に、頁の幅いっぱいで置く部分（各文書の題と位置づけの図）。"""
    up = "../" * (len(pathlib.PurePosixPath(at).parts) - 1)
    lay = "layout" if nav else "layout solo"
    return ('<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{esc(title)}</title><link rel="stylesheet" href="{up}assets/doc.css"></head>'
            f'<body>{f'<header class="page-top">{top}</header>' if top else ""}<div class="{lay}">{nav}<main>{body}</main></div>'
            f'<script src="{up}assets/doc.js"></script></body></html>')


def title_of(rel: str, doc: dict) -> str:
    meta = doc.get("meta") if isinstance(doc, dict) else None
    if isinstance(meta, dict) and meta.get("title"):
        return str(meta["title"])
    return TITLES.get(pathlib.PurePosixPath(rel).name, pathlib.PurePosixPath(rel).stem)


_WEB: dict[str, str | None] = {}


def repo_web(root: pathlib.Path | None) -> str | None:
    """原本の YAML を開く GitHub の URL の頭（https://github.com/{owner}/{repo}/blob/{既定のブランチ}）。分からなければ None。
    作ったときのブランチは指さない（マージの後に消すとリンクが切れる）。origin/HEAD が分からなければ main。
    --check ではブランチの部分を比べない（norm）。"""
    if root is None:
        return None
    key = str(root)
    if key not in _WEB:
        url = ((git_lines(root, "remote", "get-url", "origin") or [""]) or [""])[0].strip()
        m = re.match(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([^/]+/[^/]+?)(?:\.git)?/?$", url)
        head = ((git_lines(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD") or [""]) or [""])[0].strip()
        ref = head.removeprefix("origin/") or "main"
        _WEB[key] = f"https://github.com/{m.group(1)}/blob/{ref}" if m else None
    return _WEB[key]


def src_link(root: pathlib.Path | None, rel: str) -> str:
    base = repo_web(root)
    if not base:
        return f"<code>{esc(rel)}</code>"
    return f'<a href="{esc(base)}/{esc(rel)}"><code>{esc(rel)}</code></a>'


NOTE_RE = re.compile(r'<p class="fig-note">.*?</p>', re.S)


def link_doc_numbers(fig: str) -> str:
    """図の注の文書の番号（（DOC-R01））を、その文書の頁へのリンクにする。頁を出さない文書は番号のまま。"""
    here = posixpath.dirname(LINKS.page) or "."

    def one(m: re.Match) -> str:
        h = DOC_HTML.get(m.group(1))
        return f'（<a href="{esc(posixpath.relpath(h, here))}">{m.group(1)}</a>）' if h else m.group(0)
    return NOTE_RE.sub(lambda note: re.sub(r"（(DOC-[A-Z]\d{2})）", one, note.group(0)), fig)


def figures_html(p: dict, data: dict, doc_id: str) -> tuple[str, int]:
    """章の図（見せる層）。figures の各行を diagrams.render_figure に渡す。swimlane で of が無ければ業務ごとに全部。
    table: flow なら図の直後に手順の表。返すのは (HTML, 描けた図の数)。"""
    out, n = [], 0
    for f in p.get("figures") or []:
        if not isinstance(f, dict) or not f.get("kind") or f.get("inline"):   # inline: 節の中で描く（PJ の運営の図）
            continue
        kind = str(f["kind"])
        targets = [f.get("of")]
        if kind == "swimlane" and not f.get("of"):
            bps = (data.get("business-requirements") or {}).get("processes") if isinstance(data.get("business-requirements"), dict) else None
            targets = [str(bp.get("id")) for bp in bps or [] if isinstance(bp, dict) and bp.get("id")] or [None]
        elif kind in ("er", "er_physical") and not f.get("of"):   # ER 図は主題領域ごと
            import design_figs
            targets = design_figs.er_targets(kind, data)
        for of in targets:
            fig = diagrams.render_figure(kind, data, doc_id=doc_id, of=of, purpose=f.get("purpose"), detail=f.get("detail"))
            if kind == "system_flow":
                fig = link_doc_numbers(fig)
            n += fig.count('<figure class="fig"')
            out.append(fig)
            if f.get("table") == "flow" and of:
                out.append(diagrams.flow_table_html(data, str(of)))
            elif f.get("table") == "system_flow":
                import system_flow
                out.append(system_flow.table_html(data, of))
            elif f.get("table") == "overview":
                out.append(diagrams.business_overview_table_html(data))
    return "".join(out), n


def see_sources(srcs: dict, root: pathlib.Path | None = None) -> None:
    """ID の名前・人の呼び名を引く原本を srcs にする（頁と表を作る関数が読む）。"""
    NAMES.clear()
    NAMES.update(build_names(srcs))
    ALL_SRCS.clear()
    ALL_SRCS.update(srcs)   # 機能要件を業務単位に並べるとき業務要件を引く（fr_table_html）
    global PEOPLE, PROSE
    sh_rows = next((d.get("items") for r, d in srcs.items() if r.endswith("stakeholders.yaml") and isinstance(d, dict)), None)
    PEOPLE = people.People(sh_rows)
    PROSE = people.load_names(root) if root is not None else people.Names(
        [x for d in srcs.values() if isinstance(d, dict) for k in ("items", "processes", "screens")
         for x in (d.get(k) or []) if isinstance(x, dict)], sh_rows)
    render_forms.PEOPLE = PEOPLE   # 文の中の人の ID も呼び名に（render_forms.human）


def document_html(d: dict, parts: dict, srcs: dict, no_meta: set, project: dict, ver: str, today: str,
                  root: pathlib.Path | None = None, at: str = "", data: dict | None = None, revs: list[dict] | None = None) -> str:
    at = at or f'{d["id"]}.html'
    LINKS.start(at)
    up = "../" * (len(pathlib.PurePosixPath(at).parts) - 1)
    toc: list[tuple[int, str, str, str]] = []   # (段, 番号, 名前, アンカー)。目次は本文と同じ番号（1. → 1-1 → 1-1-1。オーナー 2026-12-20）
    out = [f'<h1>{esc(d["name"])}</h1>',
           f'<p class="lead">{esc(project.get("name", ""))}</p>',
           '<dl class="cover">'
           f'<div><dt>成果物 ID</dt><dd>{esc(d["id"])}</dd></div>'
           f'<div><dt>版</dt><dd>{esc(ver)}</dd></div>'
           f'<div><dt>更新日</dt><dd>{today}</dd></div>'
           f'<div><dt>様式</dt><dd>{esc(render_forms.human(d.get("template")) or "自前の様式")}</dd></div>'
           '<div class="note"><dd>表の中の ID（札の形）は、定義のある行へのリンク。</dd></div></dl>']
    see_sources(srcs, root)
    global _FIG_DATA, _FIG_DOC
    _FIG_DATA, _FIG_DOC = (data or {}), d["id"]
    about = about_html(d)
    if about:   # 冒頭の記載目的・概要（オーナー 2026-12-20）
        out.append(about)
        toc.append((1, "", "この文書について", "about"))
    pos = position_html(d, at)
    top = ""
    if pos:     # この文書の位置づけ（成果物の関連の図でこの文書を強調）。ここまでを目次の上に、頁の幅いっぱいで置く
        out.append(pos)
        toc.append((1, "", "この文書の位置づけ", "position"))
        top, out = "".join(out), []
    next_sec: dict[str, int] = {}   # 章ごとに、次に振る節の番号（章の原本の見出し・「2.1」の部が同じ番号の並びを使う）
    repeated = repeated_names(d, parts, srcs)   # 章をまたいで同じになる節の名前（同じ原本を何章にも分けて出す文書）
    for p in d.get("parts") or []:
        no = part_no(p["part"])
        lv = 2 if "-" in no else 1
        if lv == 2:   # 目録の「2.1」の部は、章 2 の節の続きの番号（章 2 の原本の見出しと番号がぶつからないように）
            chap = no.split("-")[0]
            next_sec[chap] = next_sec.get(chap, 0) + 1
            no = f"{chap}-{next_sec[chap]}"
        head = f"{no}." if lv == 1 else no
        out.append(f'<h2 id="p{esc(p["part"])}"><span class="no">{esc(head)}</span>{esc(p["name"])}</h2>')
        toc.append((lv, head, str(p["name"]), f'p{p["part"]}'))
        if p.get("lead") and not p.get("see_only"):   # 章の冒頭の 1〜3 文（何を言う章か・どう読むか。オーナー 2026-12-20「表だけ・絵だけにしない」）
            out.append(f'<p class="sec-lead">{linkify(say(str(p["lead"])))}</p>')
        if p.get("split_note"):   # サブシステムごとに分けた版の注記（どの行を載せたか・全体の版の参照。tools/subsystems.py）
            out.append(p["split_note"])
        if p.get("view"):   # 生成器が組む表（設計の一覧・結合テスト。tools/design_books.py）。図は原本があるときだけ
            if p.get("figures") and data is not None and DB.view_rows(DESIGN, str(p["view"]))[1]:
                figs, _ = figures_html(p, data, d["id"])
                out.append(f'<div class="figs">{figs}</div>')
            out.append(DB.view_html(DESIGN, str(p["view"]), at))
            continue
        if p.get("see_only"):     # 全サブシステムに共通の章: 注記（冒頭の文の代わり）だけ
            continue
        if p.get("flow_view"):   # システム化業務フロー: 図と対の表だけ（原本の項目は他の章に出る。tools/system_flow.py）
            figs, n = figures_html(p, data or {}, d["id"]) if (data or {}).get("business-requirements") else ("", 0)
            out.append(f'<div class="figs">{figs}</div>' if n else '<p class="empty">この章はまだ書いていない</p>')
            continue
        if p.get("dm_view"):   # データモデル（概念）の章: 図と、生成器が組む表（tools/data_model.py。オーナー 2026-12-20）
            import data_model as DMX
            dmm = DMX.model(data or {})
            if not dmm["ents"]:
                out.append('<p class="empty">この章はまだ書いていない</p>')
                continue
            if p.get("figures") and data is not None:
                figs, _ = figures_html(p, data, d["id"])
                out.append(f'<div class="figs">{figs}</div>')
            out.append(DMX.view_html(dmm, str(p["dm_view"]), str(p.get("name") or "")))
            continue
        rels = parts.get((d["id"], str(p["part"])), [])
        fb = p.get("fallback") if isinstance(p.get("fallback"), dict) else None
        if not rels and fb:
            # 設計の原本がまだ無い章は、要件の想定を「想定」の札つきで出す（例: 画面一覧 ← 要件定義の screens）
            frel = next((r for r in srcs if any(r == e or r.endswith("/" + pathlib.PurePosixPath(e).name) for e in fb.get("expects") or [])), None)
            if frel and isinstance(srcs.get(frel), dict) and any(srcs[frel].get(k) for k in fb.get("keys") or []):
                out.append(f'<p class="fig-note">{esc(fb.get("note") or "設計の画面一覧がまだ無いため、要件定義の想定の画面を出す")}</p>')
                out.append(body_html(frel, srcs[frel], old_figure=False, part={"keys": fb.get("keys"), "tag": "想定"}))
                continue
        if "decisions" in (p.get("summaries") or []):   # 決定の記録を要約で出す章は、全件の表を出さない（全件は決定の記録 DOC-P14）
            rels = [r for r in rels if not r.endswith("decisions.yaml")]
        if not rels and "decisions" not in (p.get("summaries") or []):
            out.append('<p class="empty">この章はまだ書いていない</p>')   # 原本の YAML の場所は書かない（オーナー 2026-12-19）
        has_figs = "figures" in p
        first = list(p.get("first_keys") or [])   # 章の図より前に出す項目（PJ 計画書の PJ の目標と業務の目的。オーナー 2026-12-20）
        lead_secs = 0   # 章の最初に出した項目（PJ の目標・目的）の数。目次では章の節として先に数える
        if first:
            for rel in rels:
                if isinstance(srcs[rel], dict) and any(srcs[rel].get(k) for k in first):
                    fb_ = body_html(rel, srcs[rel], old_figure=False, part={**p, "keys": first, "skip_keys": []})

                    def as_sec(m, rel_=rel):   # 項目の見出し（h4）を章の節（h3）にし、目次に載せる
                        nonlocal lead_secs
                        lead_secs += 1
                        sub_, a_ = f"{no}-{lead_secs}", f'p{p["part"]}-f{lead_secs}'
                        name_ = re.sub(r"^\d+\.\s*", "", m.group(1))
                        toc.append((lv + 1, sub_, html.unescape(re.sub(r"<[^>]+>", "", name_)), a_))
                        return f'<h3 id="{esc(a_)}"><span class="no">{esc(sub_)}</span>{name_}</h3>'
                    out.append(H4_RE.sub(as_sec, fb_) if lv == 1 else fb_)
            p = {**p, "skip_keys": list(p.get("skip_keys") or []) + first}
        if rels and p.get("figures") and data is not None:
            figs, _ = figures_html(p, data, d["id"])
            out.append(f'<div class="figs">{figs}</div>')
        for k, rel in enumerate(rels, 1 + lead_secs):
            if lv == 1:
                next_sec[no] = k
            sub = f"{no}-{k}"
            anchor = f'p{p["part"]}-{k}'
            name = str(p.get("section_name") or title_of(rel, srcs[rel]))   # 節の名前（目録の section_name。無ければ原本の題）
            # 章の節が 1 つだけで、名前がほかの章と同じになるときは、節の見出しを出さない（中身の見出しに章の続きの番号を振る）
            lone = len(rels) == 1 and not lead_secs and "decisions" not in (p.get("summaries") or []) and name in repeated
            if lone:
                out.append(f'<span id="{esc(anchor)}"></span>')   # ほかの文書や表からのリンク先は残す
            else:
                out.append(f'<h3 id="{esc(anchor)}"><span class="no">{esc(sub)}</span>{esc(name)}</h3>')   # 原本の場所は社内の _trace.html にだけ出す
                toc.append((lv + 1, sub, name, anchor))
            if rel.endswith("inquiries.yaml") and d["id"] != INQ_DOC:   # 問合せの全量は問合せ一覧（オーナー 2026-12-20）
                out.append(f'<p class="fig-note">全量は問合せ一覧（{INQ_DOC}。発注元に渡す Excel）を参照。ここは同じ原本から作った写し</p>')
            body = body_html(rel, srcs[rel], old_figure=not has_figs, part=p)
            if lv == 1:   # 目次は 3 段まで（「2.1」の部の中の項目の見出しには番号を振らない）
                body, subs = number_h4(body, no if lone else sub, anchor)
                if lone and subs:
                    next_sec[no] = len(subs)
                toc += [(lv + (1 if lone else 2), n_, t_, a_) for n_, t_, a_ in subs]
            out.append(body)
        if "decisions" in (p.get("summaries") or []):   # 決定の記録は要約だけ。詳細は決定の記録（DOC-P14）の Excel
            dec = next((v for r, v in srcs.items() if r.endswith("decisions.yaml") and isinstance(v, dict)), None)
            k_ = len(rels) + lead_secs + 1   # 目次に節として出す（番号は章の原本の後ろ）
            if lv == 1:
                next_sec[no] = k_
            sub, anchor = f"{no}-{k_}", f'p{p["part"]}-{k_}'
            out.append(decisions_summary_html(dec).replace(
                '<h3 id="decisions-summary">決定の記録（要約）</h3>',
                f'<h3 id="{esc(anchor)}"><span class="no">{esc(sub)}</span>決定の記録（要約）</h3>', 1))
            toc.append((lv + 1, sub, "決定の記録（要約）", anchor))
    if revs is not None:   # 改版履歴（末尾。オーナー 2026-12-20）
        out.append(revisions_html(revs))
        toc.append((1, "", "改版履歴", "revisions"))
    if origins.on_page(d):   # どこで決まったか（頁の末尾。閉じておく。tools/origins.py）
        if d.get("xlsx") == "req":
            got = origins.requirement_items(data or {})
        else:
            got = origins.business_list_items(DESIGN, DESIGN.businesses(), "1. 業務の一覧")
        out.append(origins.html(got))
        if got:
            toc.append((1, "", origins.TITLE, origins.ANCHOR))
    nav = (f'<nav class="toc" aria-label="目次"><p class="doc">{esc(d["id"])}</p>{toc_html(toc)}'
           f'<p class="back"><a href="{up}index.html">成果物一覧へ</a></p></nav>')
    return page(f'{d["id"]} {d["name"]}', "".join(out), nav, at, top)


# ---------------------------------------------------------------- 文書の作り（冒頭の説明・位置づけ・改版履歴・目次の番号。オーナー 2026-12-20）
DOC_HTML: dict[str, str] = {}   # 文書 ID → deliverables/ からの HTML のパス（関連の図の箱を押すとその文書へ）
MAP: dict = {}                  # 成果物の関連の図の中身（doc_map.model）。render が目録と project.yaml の inputs から作る
REF = REFS.Refs()               # 根拠の ID → 文書の名前と節（render が作り直す）
DESIGN = DB.Model()             # 設計の原本（一覧の表・個別の設計書。render が作り直す）
H4_RE = re.compile(r'<h4(?: id="[^"]*")?>(.*?)</h4>')   # 原本の項目の見出し（PJ の運営の節は id と「1. 」つき）


def repeated_names(d: dict, parts: dict, srcs: dict) -> set[str]:
    """原本を出す章のあいだで 2 回以上になる節の名前。生成器が組む表の章（view など）は節を持たないので数えない。"""
    seen: dict[str, int] = {}
    for p in d.get("parts") or []:
        if any(p.get(k) for k in ("view", "see_only", "flow_view", "dm_view")):
            continue
        for rel in parts.get((d["id"], str(p["part"])), []):
            if "decisions" in (p.get("summaries") or []) and rel.endswith("decisions.yaml"):
                continue
            name = str(p.get("section_name") or title_of(rel, srcs[rel]))
            seen[name] = seen.get(name, 0) + 1
    return {k for k, v in seen.items() if v > 1}


def part_no(part) -> str:
    """章の番号の見せ方。目録の「2.1」は目次と同じ「2-1」にする（スライドの目次・ヘッダと同じ番号の体系）。"""
    return str(part).replace(".", "-")


def number_h4(body: str, prefix: str, anchor: str) -> tuple[str, list[tuple[str, str, str]]]:
    """原本の中の項目の見出し（h4）に「1-1-1」の番号とアンカーを付ける。見出しが 2 つ以上あるときだけ（1 つなら h3 と同じ）。"""
    hs = H4_RE.findall(body)
    if len(hs) < 2:
        return body, []
    subs, n = [], iter(range(1, len(hs) + 1))

    def one(m):
        k = next(n)
        a = f"{anchor}-{k}"
        inner = re.sub(r"^\d+\.\s*", "", m.group(1))   # 生成器が付けた「1. 」は目次の番号に置き換える
        subs.append((f"{prefix}-{k}", html.unescape(re.sub(r"<[^>]+>", "", inner)), a))
        return f'<h4 id="{esc(a)}"><span class="no">{prefix}-{k}</span>{inner}</h4>'
    return H4_RE.sub(one, body), subs


def toc_html(toc: list[tuple[int, str, str, str]]) -> str:
    """入れ子の目次（li の中に ol）。段は 1 つずつしか下げない（飛んだ段は詰める）。"""
    out, depth = [], 0
    for lv, no, name, anchor in toc:
        lv = max(1, min(lv, depth + 1))
        if lv > depth:
            out.append("<ol>")
        else:
            out.append("</li>" + "</ol></li>" * (depth - lv))
        depth = lv
        out.append(f'<li class="lv{lv}"><a href="#{esc(anchor)}"><span>{esc(no)}</span>{esc(name)}</a>')
    if depth:
        out.append("</li>" + "</ol></li>" * (depth - 1) + "</ol>")
    return "".join(out)


def about_html(d: dict) -> str:
    paras = doc_map.about_sentences(d, REF.inputs.values())
    if not paras:
        return ""
    who = {h for h, _ in d.get("byline") or []}   # 人の行は、所属を小さい字で添える
    body = "".join(f'<p class="about"><b>{esc(h)}</b>' + (re.sub(r"（[^）]*）", r"<small>\g<0></small>", esc(t)) if h in who else esc(t)) + "</p>"
                   for h, t in paras)
    return f'<h2 id="about">この文書について</h2>{body}'


def map_plan() -> dict:
    """画面と Excel の関連の図の形（1 枚か、全体図と分野ごとの図か）。目録だけで決まり、成果物一覧でもどの文書の頁でも同じ。"""
    if MAP_PLAN.get("of") is not MAP:
        MAP_PLAN.clear()
        MAP_PLAN.update(of=MAP, plan=DMG.web_plan(MAP))
    return MAP_PLAN["plan"]


MAP_PLAN: dict = {}


def map_figure_html(at: str, focus: str | None = None, uid: str = "dm") -> str:
    """成果物の関連の図（SVG。拡大縮小は他の図と同じ .fig の仕組み）。画面の幅と高さの両方に収まる大きさで出す（tools/doc_map_grid.py）。
    文書に触れると前後の文書だけが浮き、押すとその文書の HTML へ。成果物一覧でも各文書の位置づけでも同じ絵で、違うのは focus の強調だけ（103）。
    文書が多くて字が下限を割るときは、線を束ねた全体図の後に分野ごとの図を並べる（位置づけでは focus の分野の図だけ）。"""
    if not MAP or not MAP.get("order"):
        return ""
    p = map_plan()
    here = posixpath.dirname(at) or "."

    def link(i):
        h = DOC_HTML.get(i)
        return posixpath.relpath(h, here) if h else None

    def figure(m, lay, k, cap, label):
        svg = DMG.svg(lay, m, focus=focus, font="font-family:" + ST.font_css().replace('"', "'"), link=link, uid=f"{uid}{k}", label=label)
        return f'<figure class="fig"><div class="fig-scroll">{svg}</div><figcaption class="fig-purpose">{esc(cap)}</figcaption></figure>'
    use = (DMG.key_of(p["m"], focus) if focus else "") + "文書に触れると前後の文書だけが浮き、押すとその文書を開く。"
    out = figure(p["m"], p["lay"], "", "この図で分かること: 成果物がどのフェーズで作られ、どの文書の内容がどの文書に引き継がれるか。" + use
                 + DMG.legend(p["lay"], "触れると名前が出る", "下の") + DMG.empty_key(p["lay"]), "成果物の関連の図")
    mine = p["m"]["docs"].get(DMG.box_of(p["m"], focus) or "", {}).get("area")
    parts = [(a, d) for a, d in p["details"].items() if not focus or a == mine]
    if parts:
        out += "" if focus else "<h3>分野ごとの図</h3>"
        for k, (a, d) in enumerate(parts):
            out += figure(d["m"], d["lay"], k, f"この図で分かること: 「{a}」の分野の文書と、線でつながるほかの分野の文書（灰色の字）の引き継ぎ。"
                          + DMG.legend(d["lay"], "触れると名前が出る"), f"成果物の関連の図（{a}）")
    return out


def position_html(d: dict, at: str) -> str:
    """この文書の位置づけ（文 + 全部の文書で同じ図）。図に箱の無い文書（組の一覧の箱に含める設計書など）は、含める箱を強調する。"""
    if not MAP:
        return ""
    docs = MAP.get("docs", {})
    if d["id"] not in docs:
        lid = MAP.get("box_of", {}).get(d["id"]) or (DB.partner(d) if DB.partner(d) in docs else "")
        if not lid:
            return ""
        text = DB.position_of(DESIGN, d, MAP) + "".join(doc_map.figure_note("この文書", docs[lid]["name"]))
        focus = d["id"] if d["id"] in MAP.get("box_of", {}) else lid
        return f'<h2 id="position">この文書の位置づけ</h2><p class="sec-lead">{esc(text)}</p>{map_figure_html(at, focus, uid="dp")}'
    text = "".join(doc_map.position_text(MAP, d["id"], note=False))   # 図の読み方は図の説明（figcaption）に書く
    return f'<h2 id="position">この文書の位置づけ</h2><p class="sec-lead">{esc(text)}</p>{map_figure_html(at, d["id"], uid="dp")}'


def map_rows() -> list[dict]:
    """関連の一覧（前の文書・次の文書・引き継ぐもの）。目録のつながりの全部（図で 1 つの箱に含めた文書も、自分の名前で）を表で（Excel の関連図のシートと index.html）。"""
    if not MAP:
        return []
    return [{"from": MAP["names"][e["from"]], "to": MAP["names"][e["to"]], "what": e["what"] or "—",
             "phase": f'{doc_map.head_name(MAP["phase_of"][e["from"]])} → {doc_map.head_name(MAP["phase_of"][e["to"]])}'}
            for e in MAP["links"]]


MAP_LEAD = ("成果物を、作るフェーズ（横軸）と分野（縦軸）で並べ、ある文書の内容がどの文書に引き継がれるかを矢印で示す。"
            "フェーズをまたいで使う文書（用語集・問合せ・決定の記録など）は下の帯に並べた。"
            "矢印は左から右と真下への流れだけで、ほかのつながり（前のフェーズへ戻る流れなど）は図に線を引かず、図の下の表にだけ書いた。"
            "矢印の意味（何を引き継ぐか）も図の下の表にある。")


MAP_HELD_TITLE = "図の箱に含む文書"
MAP_HELD_LEAD = "図で名前の後に「＋2」のように冊数を付けた箱と、その箱に含む文書を示す。"


def map_held() -> list[tuple[str, str]]:
    """図の 1 枚目で、ほかの文書も含む箱と、含める文書の名前（箱の中には冊数しか出ないので、図の下の表で読めるようにする）。"""
    return [(f"{n}＋{len(ns)}", "、".join(ns)) for n, ns in DMG.inside(map_plan())]


def map_held_html() -> str:
    body = "".join(f'<tbody class="rec"><tr><td class="c-mid" data-label="図の箱">{esc(box)}</td>'
                   f'<td class="c-text" data-label="含む文書">{esc(names)}</td></tr></tbody>' for box, names in map_held())
    if not body:
        return ""
    return (f'<p class="sec-lead">{esc(MAP_HELD_LEAD)}</p><div class="table-wrap" tabindex="0" role="region" aria-label="{MAP_HELD_TITLE}">'
            '<table class="rt"><thead><tr><th class="c-mid" scope="col">図の箱</th><th class="c-text" scope="col">含む文書</th></tr></thead>'
            f"{body}</table></div>")


def map_section_html() -> str:
    """成果物一覧（index.html）の「成果物の関連」の節: 文章 + 図 + 表（オーナー 2026-12-20）。"""
    if not MAP or not MAP.get("order"):
        return ""
    rows = map_rows()
    body = "".join(f'<tbody class="rec"><tr><td class="c-mid" data-label="前の文書">{esc(r["from"])}</td><td class="c-mid" data-label="次の文書">{esc(r["to"])}</td>'
                   f'<td class="c-text" data-label="引き継ぐもの">{esc(r["what"])}</td><td class="c-short" data-label="フェーズ">{esc(r["phase"])}</td></tr></tbody>'
                   for r in rows)
    table_ = ('<div class="table-wrap" tabindex="0" role="region" aria-label="成果物の関連"><table class="rt"><thead><tr>'
              '<th class="c-mid" scope="col">前の文書</th><th class="c-mid" scope="col">次の文書</th>'
              '<th class="c-text" scope="col">引き継ぐもの</th><th class="c-short" scope="col">フェーズ</th></tr></thead>'
              f"{body}</table></div>") if rows else ""
    return f'<h2 id="map">成果物の関連</h2><p class="sec-lead">{esc(MAP_LEAD)}</p>{map_figure_html("index.html")}{map_held_html()}{table_}'


MAP_TABLE_LEAD = ("前のシート「関連図」の矢印を 1 本 1 行の表にしたもの。前の文書の内容が、どの次の文書に何として引き継がれるかを示す。"
                  "フェーズの列は、前の文書と次の文書のフェーズである。")


def map_sheet(wb, today: str) -> None:
    """成果物一覧（Excel）の「関連図」のシート（文章・図）と「関連の一覧」のシート（文章・表。見出しの行を固定）。
    図と表を 1 枚に重ねると、図の高さの見込みが Excel の行の高さとずれて表の見出しに図が重なるため、シートを分けた（2026-12-20）。"""
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.styles import Alignment
    if not MAP or not MAP.get("order"):
        return

    def head(ws, title: str, lead: str, width: int) -> None:
        ST.excel_title(ws.cell(row=1, column=1, value=title))
        c = ws.cell(row=2, column=1, value=DL.hard_wrap(lead, width))
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=4)
        c.alignment = Alignment(vertical="top", wrap_text=True)
        ST.excel_note(c)
        ws.row_dimensions[2].height = 15 * (c.value.count("\n") + 1) + 4
    ws = wb.create_sheet("関連図")
    for col, w in zip("ABCD", (30, 30, 50, 18)):
        ws.column_dimensions[col].width = w
    lead = MAP_LEAD.replace("図の下の表にある", "次のシート「関連の一覧」の表にある")
    head(ws, "成果物の関連", lead, 100)
    colors = {k: ST.color(k) for k in ("white", "ink", "gray", "rule", "indigo", "indigo_light")}
    import io
    p, row = map_plan(), 4
    family = str((ST.load().get("font") or {}).get("family_en") or "BIZ UDPGothic")
    for title, part in [("", p), *p["details"].items()]:   # 1 枚の図か、全体図の下に分野ごとの図
        data = DMG.png(part["lay"], part["m"], colors, family=family)
        if not data:
            continue
        if title:
            ws.cell(row=row, column=1, value=f"分野ごとの図: {title}")
            row += 1
        img = XLImage(io.BytesIO(data))
        scale = 980 / img.width   # 印刷の幅（A4 横）に収まる大きさ
        img.width, img.height = 980, int(img.height * scale)
        ws.add_image(img, f"A{row}")
        row = DL.hold_rows(ws, row, img.height)
    DL.print_setup(ws, None, {"orientation": "landscape"})

    def table_sheet(name: str, title: str, lead: str, heads: list, widths: tuple, data: list) -> None:
        if not data:
            return
        wt = wb.create_sheet(name)
        for col, w in zip("ABCD", widths):
            wt.column_dimensions[col].width = w
        head(wt, title, lead, 100)
        top = 4
        for j, h in enumerate(heads, 1):
            wt.cell(row=top, column=j, value=h)
        for i, r in enumerate(data, top + 1):
            for j, v in enumerate(r, 1):
                wt.cell(row=i, column=j, value=v).alignment = Alignment(vertical="top", wrap_text=True)
        ST.excel_table(wt, top, 1, top + len(data), len(heads))
        DL.fit_rows(wt, top + 1, top + len(data), list(range(1, len(heads) + 1)))
        DL.print_setup(wt, (top, top), {"orientation": "landscape"}, freeze=f"A{top + 1}")

    table_sheet("関連の一覧", "成果物の関連（一覧）", MAP_TABLE_LEAD, ["前の文書", "次の文書", "引き継ぐもの", "フェーズ"], (30, 30, 50, 18),
                [[r["from"], r["to"], r["what"], r["phase"]] for r in map_rows()])
    table_sheet(MAP_HELD_TITLE, MAP_HELD_TITLE, MAP_HELD_LEAD, ["図の箱", "含む文書"], (34, 94), [list(x) for x in map_held()])


def revisions_html(revs: list[dict]) -> str:
    head = "".join(f'<th class="c-{"text" if k == "summary" else "short"}" scope="col">{esc(lab)}</th>' for k, lab, _ in REV.COLUMNS)
    # 行ごとの tbody.rec（スマホでは行をカードにして縦に並べる。他の表と同じ形）
    body = "".join('<tbody class="rec"><tr>' + "".join(f'<td class="c-{"text" if k == "summary" else "short"}" data-label="{esc(lab)}">{esc(v)}</td>'
                                                       for (k, lab, _), v in zip(REV.COLUMNS, row)) + "</tr></tbody>" for row in REV.table_rows(revs))
    if not body:
        body = f'<tbody class="rec"><tr><td colspan="{len(REV.COLUMNS)}">{esc(REV.lead(revs))}</td></tr></tbody>'
    return (f'<h2 id="revisions">改版履歴</h2><p class="sec-lead">{esc(REV.lead(revs))}</p>'
            f'<div class="table-wrap" tabindex="0" role="region" aria-label="改版履歴"><table class="rt rev"><thead><tr>{head}</tr></thead>'
            f"{body}</table></div>")


def ref_cell(c, v) -> str:
    """表の升。根拠の欄（source・basis 等）の ID は文書の名前と節・章にする（オーナー 2026-12-20）。それ以外は cell。
    決まった値（英字の記号）の欄は人が読む言葉にする（VALUE_TEXT。例 deploy_mode）。"""
    if str(c) in VALUE_TEXT and isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip():
        return esc(VALUE_TEXT[str(c)](v))
    ids = split_refs(v)
    if str(c) in REFS.REF_KEYS or str(c) in REFS.REF_LABELS:
        if ids and all(REF.is_ref(x) for x in ids):
            return REF.html(ids, esc)
    elif ids and all(REF.in_list(x) for x in ids):   # 決定・問合せの番号だけの列も「決定の記録 No.1」の形に（ID を並べない）
        return REF.html(ids, esc)
    return cell(v)


# ---------------------------------------------------------------- Word
def text_of(v) -> str:
    if v is None:
        return ""
    if isinstance(v, dict) and "file" in v:   # 出典の場所: RFP の節だけ
        return render_forms.source_text(v)
    if isinstance(v, list) and v and all(isinstance(x, str) and PEOPLE.is_person(x) for x in v):
        return "・".join(PEOPLE.names(v))
    if not isinstance(v, (list, dict)):
        return render_forms.human(v)
    if isinstance(v, list):
        return "\n".join(text_of(x) for x in v)
    if isinstance(v, dict):
        return "\n".join(f"{LABELS.get(k, k)}: {text_of(x)}" for k, x in v.items())
    return str(v)


# ---------------------------------------------------------------- 大日程（plan.yaml の master_schedule。Word・Excel の表）
YM_RE = re.compile(r"^(\d{4})-(\d{1,2})")


def ym(v) -> tuple[int, int] | None:
    m = YM_RE.match(str(v or "").strip())
    return (int(m[1]), int(m[2])) if m and 1 <= int(m[2]) <= 12 else None


def ym_next(a: tuple[int, int]) -> tuple[int, int]:
    return (a[0] + 1, 1) if a[1] == 12 else (a[0], a[1] + 1)


def ym_text(a: tuple[int, int] | None) -> str:
    return f"{a[0]}-{a[1]:02d}" if a else "TBD"


def master_schedule(plan: dict, today: str = "") -> dict | None:
    """大日程の表のもと: 月の並びと、フェーズごとの月の印（fill・end（▶）・tbd（未決））。
    master_schedule が無ければ WBS の一番上の階層（wbs が 1 段）をフェーズとみなし、その下の行の start・end の最小と最大の月で作る。"""
    if not isinstance(plan, dict):
        return None
    ms = plan.get("master_schedule") if isinstance(plan.get("master_schedule"), dict) else {}
    derived = not ms.get("phases")
    phases = []
    if not derived:
        for ph in ms.get("phases") or []:
            if isinstance(ph, dict):
                s, e = ym(ph.get("start")), ym(ph.get("end"))
                phases.append({"id": ph.get("id", ""), "name": ph.get("name", ""), "start": s, "end": e, "known": e or s,
                               "gate": ph.get("gate", ""), "status": ph.get("status", ""), "inquiry": ph.get("inquiry"),
                               "wbs": ph.get("wbs")})
    else:
        sched = [r for r in plan.get("schedule") or [] if isinstance(r, dict)]
        for t in [r for r in sched if re.fullmatch(r"\d+", str(r.get("wbs", "")))]:
            w = str(t["wbs"])
            kids = [r for r in sched if str(r.get("wbs", "")) == w or str(r.get("wbs", "")).startswith(w + ".")]
            starts = [x for x in (ym(r.get("start")) for r in kids) if x]
            ends = [x for x in (ym(r.get("end")) for r in kids) if x]
            open_end = ym(t.get("end")) is None and any(ym(r.get("end")) is None for r in kids)
            known = max(starts + ends) if starts or ends else None
            phases.append({"id": f"WBS-{w}", "name": t.get("task", ""), "start": min(starts) if starts else None,
                           "end": None if open_end else (max(ends) if ends else None), "known": known,
                           "gate": "", "status": "", "inquiry": t.get("inquiry"), "wbs": [w]})
        if not phases:
            return None
    stones = []
    for m in plan.get("milestones") or []:
        if isinstance(m, dict):
            stones.append({"name": m.get("name", ""), "at": ym(m.get("date")), "gate": m.get("gate", ""), "date": m.get("date", "")})
    pts = [x for ph in phases for x in (ph["start"], ph["end"], ph["known"]) if x] + [m["at"] for m in stones if m["at"]]
    first = ym(ms.get("from")) or (min(pts) if pts else None)
    last = ym(ms.get("to")) or (max(pts) if pts else None)
    months: list[tuple[int, int]] = []
    if first and last and first <= last:
        cur = first
        while cur <= last and len(months) < 60:
            months.append(cur)
            cur = ym_next(cur)
    for ph in phases:
        marks = {}
        s, e, k = ph["start"], ph["end"], ph["known"]
        if s and e:
            for mo in months:
                if s <= mo <= e:
                    marks[mo] = "fill"
            if e in marks:
                marks[e] = "end"
        elif s:
            k = max(k or s, s)
            for mo in months:
                if s <= mo <= k:
                    marks[mo] = "fill"
            if ym_next(k) in months:
                marks[ym_next(k)] = "tbd"
        ph["marks"] = marks
        span = f"{ym_text(s)}〜{ym_text(e)}" if (s or e) else "TBD"
        if ph.get("status") == "仮":
            span += "（仮）"
        ph["span"] = span
    return {"months": months, "phases": phases, "milestones": stones, "derived": derived, "now": ym(today)}


def month_label(mo: tuple[int, int], i: int) -> str:
    return f"{mo[0]}\n{mo[1]}月" if i == 0 or mo[1] == 1 else f"{mo[1]}月"


def schedule_note(ms: dict) -> str:
    out = ["薄い網はフェーズの期間、藍の ▶ は終わりの月（矢羽根の先）、「未決」は終わりの月が決まっていない（破線の枠）。◆ は里程標。"]
    if ms["derived"]:
        out.append("大日程は WBS から作った（WBS の一番上の階層をフェーズとみなした）。")
    if not ms["months"]:
        out.append("月が 1 つも決まっていないため、月の列は無い（期間はすべて TBD）。")
    return "".join(out)


def schedule_docx(doc, ms: dict) -> None:
    """大日程の表（Word）。列 = フェーズ・期間・フェーズゲート + 月。期間の月に網、最後の月に▶、未決の月は網なしで「未決」（破線）。"""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor
    months = ms["months"]
    fixed = ["フェーズ", "期間", "フェーズゲート"]
    t = doc.add_table(rows=1, cols=len(fixed) + len(months))
    for j, lab in enumerate(fixed + [month_label(mo, i) for i, mo in enumerate(months)]):
        t.rows[0].cells[j].text = lab
    rows = []
    for ph in ms["phases"]:
        c = t.add_row().cells
        c[0].text = render_forms.human(ph["name"])
        inq = ph.get("inquiry")
        c[1].text = ph["span"] + (f"\n{', '.join(inq) if isinstance(inq, list) else inq}" if inq and "TBD" in ph["span"] else "")
        c[2].text = render_forms.human(ph.get("gate") or "")
        for i, mo in enumerate(months):
            mk = ph["marks"].get(mo)
            c[3 + i].text = {"end": "▶", "tbd": "未決"}.get(mk, "")
        rows.append(("phase", ph))
    for st in ms["milestones"]:
        c = t.add_row().cells
        c[0].text = f"◆ {render_forms.human(st['name'])}"
        c[1].text = str(st.get("date") or "TBD")
        c[2].text = render_forms.human(st.get("gate") or "")
        for i, mo in enumerate(months):
            c[3 + i].text = "◆" if st["at"] == mo else ""
        rows.append(("stone", st))
    sec = doc.sections[-1]
    total = DL.text_width_twips(sec)
    mw = max(420, min(900, int(total * 0.68 / max(len(months), 1)))) if months else 0
    rest = total - mw * len(months)
    widths = [int(rest * 0.42), int(rest * 0.33), rest - int(rest * 0.42) - int(rest * 0.33)] + [mw] * len(months)
    DL.style_table(doc, t)
    DL.set_widths(t, widths)
    ST.word_table(t, fill_empty=False)
    ink = RGBColor.from_string(ST.color("indigo"))
    for r, (kind, obj) in enumerate(rows, 1):
        cells = t.rows[r].cells
        for i, mo in enumerate(months):
            cell = cells[3 + i]
            for p in cell.paragraphs:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            mk = obj["marks"].get(mo) if kind == "phase" else ("stone" if obj["at"] == mo else None)
            if mk == "fill":
                ST.word_shade(cell)
            if mk == "end":   # 矢羽根の先: 終わりの月は藍で塗り、白い▶（網の帯と合わせて右向きの矢に見せる）
                ST.word_shade(cell, "indigo")
            if mk == "tbd":
                ST.word_undecided(cell)
            for run in cell.paragraphs[0].runs:
                if mk == "end":
                    run.font.color.rgb = RGBColor.from_string(ST.color("white"))
                    run.bold = True
                if mk == "stone":
                    run.font.color.rgb = ink
                    run.bold = True
                if mk == "tbd":
                    run.font.color.rgb = RGBColor.from_string(ST.color("warn"))
                    run.bold = True
                    run.font.size = Pt(ST.pt("note", "word"))
    for i in range(len(months)):
        for p in t.rows[0].cells[3 + i].paragraphs:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    note = doc.add_paragraph(schedule_note(ms))
    for run in note.runs:
        run.font.size = Pt(ST.pt("note", "word"))
        run.font.color.rgb = RGBColor.from_string(ST.color("gray"))


def schedule_sheet(wb, ms: dict, lay: dict | None = None) -> None:
    """大日程のシート（Excel）。列 = フェーズ・期間 + 月 + フェーズゲート、行 = フェーズ。期間のセルを塗り、最後のセルに▶。
    milestones は下の行に◆。印刷は A4 横 1 頁の幅。"""
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    ws = wb.active
    ws.title = "大日程"
    months = ms["months"]
    heads = ["フェーズ", "期間"] + [month_label(mo, i) for i, mo in enumerate(months)] + ["フェーズゲート"]
    for j, h in enumerate(heads, 1):
        ws.cell(row=1, column=j, value=h)
    gate_col = len(heads)
    r = 2
    for ph in ms["phases"]:
        ws.cell(row=r, column=1, value=render_forms.human(ph["name"]))
        inq = ph.get("inquiry")
        ws.cell(row=r, column=2, value=ph["span"] + (f"\n{', '.join(inq) if isinstance(inq, list) else inq}" if inq and "TBD" in ph["span"] else ""))
        for i, mo in enumerate(months):
            v = {"end": "▶", "tbd": "未決"}.get(ph["marks"].get(mo))
            ws.cell(row=r, column=3 + i, value=render_forms.human(v) if isinstance(v, str) else v)
        ws.cell(row=r, column=gate_col, value=render_forms.human(ph.get("gate") or "") or None)
        r += 1
    for st in ms["milestones"]:
        ws.cell(row=r, column=1, value=f"◆ {render_forms.human(st['name'])}")
        ws.cell(row=r, column=2, value=str(st.get("date") or "TBD"))
        for i, mo in enumerate(months):
            if st["at"] == mo:
                ws.cell(row=r, column=3 + i, value="◆")
        ws.cell(row=r, column=gate_col, value=render_forms.human(st.get("gate") or "") or None)
        r += 1
    last = r - 1
    ST.excel_table(ws, 1, 1, last, gate_col)
    fill = PatternFill("solid", fgColor=ST.color("indigo_light"))
    ink = ST.color("indigo")
    for row_i, ph in enumerate(ms["phases"], 2):
        for i, mo in enumerate(months):
            cell = ws.cell(row=row_i, column=3 + i)
            mk = ph["marks"].get(mo)
            if mk == "fill":
                cell.fill = fill
            if mk == "end":   # 矢羽根の先: 藍で塗り、白い▶
                cell.fill = PatternFill("solid", fgColor=ink)
                cell.font = Font(name=ST.font(), sz=ST.pt("table", "excel"), bold=True, color=ST.color("white"))
            if mk == "tbd":
                ST.excel_undecided(cell)
    for row_i in range(len(ms["phases"]) + 2, last + 1):
        for i in range(len(months)):
            cell = ws.cell(row=row_i, column=3 + i)
            if cell.value == "◆":
                cell.font = Font(name=ST.font(), sz=ST.pt("table", "excel"), bold=True, color=ink)
    for row_i in range(1, last + 1):
        for i in range(len(months)):
            c = ws.cell(row=row_i, column=3 + i)
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 20
    for i in range(len(months)):
        ws.column_dimensions[get_column_letter(3 + i)].width = 6.5
    ws.column_dimensions[get_column_letter(gate_col)].width = 16
    DL.fit_rows(ws, 1, last, [1, 2, gate_col])
    if months:   # 月の見出しは 2 行（年と月）になることがある
        ws.row_dimensions[1].height = max(ws.row_dimensions[1].height or 0, DL.row_height_pt(2, ST.pt("table_head", "excel")))
    nc = ws.cell(row=last + 2, column=1, value=schedule_note(ms))
    ST.excel_note(nc)
    ws.merge_cells(start_row=last + 2, end_row=last + 2, start_column=1, end_column=gate_col)
    ws.row_dimensions[last + 2].height = DL.row_height_pt(2, ST.pt("note", "excel"))
    DL.print_setup(ws, (1, 1), ST.excel_page({**(lay or {}), "paper": "A4", "orientation": "landscape"}), freeze="C2")


def plan_xlsx(plan: dict, d: dict, path: pathlib.Path, today: str) -> list[str]:
    """PJ 計画書の Excel: シート「大日程」（と末尾の出典と生成）。"""
    from openpyxl import Workbook
    ms = master_schedule(plan, today)
    if ms is None:
        return ["大日程: plan.yaml に master_schedule も WBS（schedule）の一番上の階層も無い（Excel を作らなかった）"]
    wb = Workbook()
    ST.excel_workbook(wb)
    schedule_sheet(wb, ms, DL.merged_layout(d.get("layout"), "大日程"))
    render_forms.source_sheet(wb, "本表は PJ 計画の大日程（無ければ WBS の一番上の階層）と里程標から作った。",
                              {"date": today})
    render_forms.finish_book(wb, d.get("layout") or {})
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    wb.save(path)
    render_forms.fix_zip(path, render_forms.stamp(today))
    return []


def plan_source(rels: list[str], srcs: dict) -> dict | None:
    for rel in rels:
        src = srcs.get(rel)
        if isinstance(src, dict) and not src.get("_broken") and (src.get("master_schedule") or src.get("schedule")):
            return src
    return None


def review_log(out: pathlib.Path, doc_id: str) -> list[dict]:
    """取り込んだレビュー記録表（客先と社内）の、この文書のレビューの記録の行。"""
    import review_sheet as RS
    made = [p for inner in (False, True) for p in RS.DP.review_ledgers(out, inner)
            if doc_id in [x for x in RS.LEDGER_RE.findall(p.name) if x != RS.DOC_ID]]
    return [x for p in made for x in RS.parse(p)["log"]]


def document_docx(d: dict, parts: dict, srcs: dict, no_meta: set, project: dict, ver: str, today: str, path: pathlib.Path) -> None:
    from docx import Document
    doc = Document()
    lay = d.get("layout") or {}
    ST.word_document(doc)   # 字体・見出し・余白は templates/style.yaml（自前の様式の体裁）
    if lay.get("orientation") == "landscape":
        DL.set_landscape(doc)
    ST.word_page(doc)
    doc.add_heading(d["name"], level=0)
    for k, v in (("案件", project.get("name", "")), ("版", ver), ("更新日", today), ("様式", render_forms.human(d.get("template", "")))):
        doc.add_paragraph(f"{k}: {v}")
    doc.add_heading("目次", level=1)
    for p in d.get("parts") or []:
        doc.add_paragraph(f"{p['part']}. {p['name']}")
    sched_done = False
    for p in d.get("parts") or []:
        rels = parts.get((d["id"], str(p["part"])), [])
        plan_src = None if sched_done else plan_source(rels, srcs)
        ms = master_schedule(plan_src, today) if plan_src else None
        if ms:   # 大日程はこの部の先頭。月の列が読めるよう横向きの節にする
            sched_done = True
            wide = lay.get("orientation") == "landscape"
            if not wide:
                from docx.enum.section import WD_ORIENT, WD_SECTION
                s1 = doc.add_section(WD_SECTION.NEW_PAGE)   # この節だけ横（DL.set_landscape は全部の節を横にする）
                s1.orientation = WD_ORIENT.LANDSCAPE
                s1.page_width, s1.page_height = max(s1.page_width, s1.page_height), min(s1.page_width, s1.page_height)
                ST.word_page(doc)
        doc.add_heading(f"{p['part']}. {p['name']}", level=1)
        if ms:
            doc.add_heading("大日程", level=2)
            schedule_docx(doc, ms)
            if not wide:
                from docx.enum.section import WD_ORIENT, WD_SECTION
                s2 = doc.add_section(WD_SECTION.NEW_PAGE)
                s2.orientation = WD_ORIENT.PORTRAIT
                s2.page_width, s2.page_height = min(s2.page_width, s2.page_height), max(s2.page_width, s2.page_height)
                ST.word_page(doc)
        if not rels:
            doc.add_paragraph("この章はまだ書いていない")
        for rel in rels:
            src = srcs[rel]
            doc.add_heading(title_of(rel, src), level=2)
            if not isinstance(src, dict) or src.get("_broken"):   # 原本の YAML の場所は書かない（オーナー 2026-12-19）
                doc.add_paragraph("この節の内容を読み込めなかった（作り直しが必要）")
                continue
            if p.get("figures") or (pathlib.PurePosixPath(rel).name == "architecture.yaml" and diagram_model(src)):
                doc.add_paragraph("この章の図は HTML 版にある（Word には入れていない）")
            with file_labels(rel):
                for key, val in src.items():
                    if key in ("meta", "diagram", "master_schedule") or key in (p.get("skip_keys") or []):   # 大日程は部の先頭の表に出した
                        continue
                    if key == "overview" and pathlib.PurePosixPath(rel).name == "business-requirements.yaml":   # 業務全体図の設定
                        continue
                    if key != "items":
                        doc.add_heading(LABELS.get(key, key), level=3)
                    if isinstance(val, list) and val and all(isinstance(x, dict) for x in val) and prose_mode(key, val, p, src):
                        prose_docx(doc, val)   # 前提・制約・目的など: 箇条書きの文（HTML と同じ判断）
                    elif isinstance(val, list) and val and all(isinstance(x, dict) for x in val):
                        cols = columns(val)
                        if len(cols) <= int(lay.get("max_table_cols", 6)):
                            t = doc.add_table(rows=1, cols=len(cols))
                            labels = [LABELS.get(c, c) for c in cols]
                            for j, c in enumerate(cols):
                                t.rows[0].cells[j].text = labels[j]
                                for run in t.rows[0].cells[j].paragraphs[0].runs:
                                    run.bold = True
                            for r in val:
                                cells = t.add_row().cells
                                for j, c in enumerate(cols):
                                    cells[j].text = text_of(r.get(c))
                            DL.fit_table(doc, t, layout=lay, labels=labels)
                            ST.word_table(t, id_col=cols.index("id") if "id" in cols else None, size=lay.get("font_size"))
                        else:   # 列が多いと Word では読めないので、1 件ずつ「項目 | 値」の表にする
                            for r in val:
                                doc.add_paragraph(str(r.get("id", "")), style="Heading 4")
                                t = doc.add_table(rows=0, cols=2)
                                for c in cols:
                                    if c != "id" and r.get(c) not in (None, "", []):
                                        cells = t.add_row().cells
                                        cells[0].text, cells[1].text = LABELS.get(c, c), text_of(r.get(c))
                                if t.rows:
                                    DL.fit_table(doc, t, layout=lay, header=False)
                                    ST.word_table(t, header=False, label_col=True, size=lay.get("font_size"))
                    else:
                        doc.add_paragraph(text_of(val))
    cp = doc.core_properties
    cp.title, cp.author, cp.last_modified_by = d["name"], render_forms.GENERATOR, render_forms.GENERATOR
    cp.created = cp.modified = cp.last_printed = render_forms.stamp(today)
    cp.revision = 1
    doc.save(path)
    render_forms.fix_zip(path, render_forms.stamp(today))


# ---------------------------------------------------------------- Excel（問合せ一覧）
def inquiries_xlsx(doc: dict, out: pathlib.Path, today: str = "", d: dict | None = None, lists: dict | None = None,
                   title: str = "問合せ一覧") -> list[str]:
    """問合せ一覧の Excel（1 シート）。客先向けは内部の問合せを除いた doc を渡す。内部の問合せは社内用の別ファイル（title「内部回答」）。"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment
    cols = [("id", "ID", 10), ("kind", "種類", 12), ("question", "問い", 60), ("proposal", "推す案", 50),
            ("source", "出典", 14), ("blocks", "止まるもの", 14), ("stage", "段", 8), ("due", "回答期限", 12),
            ("status", "状態", 10), ("answer", "回答", 60), ("_answered_on", "回答日", 12), ("_answered_by", "回答者", 16),
            ("reflected_to", "反映先", 14)]
    # 回答日・回答者は回答（answer）の answered_on・by から。客先がこの Excel に回答を書いて返すと、取込（tools/intake.py）が読み戻す
    rows_ = [x for x in (doc.get("items") or []) if isinstance(x, dict)]
    extra = [c for c in (("alternatives", "代案", 40), ("reason", "当てはまった理由", 40)) if any(r.get(c[0]) for r in rows_)]
    if extra:   # 共通の機能・画面の点検の「提案」（tools/common_check.py）がある問合せ一覧だけ、推す案の右に足す
        cols = cols[:4] + extra + cols[4:]
    triage = [c for c in (("needed_by", "回答の要る時期", 16), ("answer_by", "回答する側", 12)) if any(r.get(c[0]) for r in rows_)]
    if triage:   # 振り分け（tools/inquiries.py triage）を書いた問合せ一覧だけ、段の右に足す
        at = next(i for i, c in enumerate(cols) if c[0] == "stage") + 1
        cols = cols[:at] + triage + cols[at:]
    says = {"question", "proposal", "answer", "alternatives", "reason"}   # 文の列: 中の ID を日本語に、幅を広く（折り返しは残す）
    sheets = [(title, rows_)]
    d = d or {}
    names = dict(d.get("lists") or {})
    for _, label, _w in triage:
        names[label] = "inquiry_needed_by" if label == "回答の要る時期" else "inquiry_answer_by"
    lists = {**INQ.LISTS, **(lists or {})}   # 案件の lists.yaml に振り分けの一覧が無くても、プルダウンを付ける
    wb = Workbook()
    ST.excel_workbook(wb)
    warns: list[str] = []
    for n, (title, rows) in enumerate(sheets):
        ws = wb.active if n == 0 else wb.create_sheet()
        ws.title = title
        for j, (_, label, width) in enumerate(cols, 1):
            c = ws.cell(row=1, column=j, value=label)
            ws.column_dimensions[c.column_letter].width = width
        for i, it in enumerate(rows, 2):
            for j, (key, _, _) in enumerate(cols, 1):
                ans = it.get("answer") if isinstance(it.get("answer"), dict) else {}
                raw = ans.get("answered_on") if key == "_answered_on" else ans.get("by") if key == "_answered_by" else it.get(key)
                v = render_forms.flat_short(raw) if key == "_answered_by" else render_forms.flat(raw)   # 人は呼び名・YAML の名前は出さない
                if key in says and v:
                    v = PROSE.prose(v)
                ws.cell(row=i, column=j, value=v).alignment = Alignment(wrap_text=True, vertical="top")
        lay = DL.merged_layout(d.get("layout"), "問合せ一覧")
        last = max(ws.max_row, 2)
        ST.excel_table(ws, 1, 1, ws.max_row, len(cols), id_col=1)
        DL.fit_rows(ws, 1, last, None, lay)
        warns += DL.apply_col_widths(ws, lay, (1, 1))
        DL.print_setup(ws, (1, 1), ST.excel_page(lay), freeze="B2")
        warns += render_forms.apply_lists(wb, ws, names, (1, 1), 2, last, {"lists": lists})
    if render_forms.REVISIONS is not None:   # 改版履歴のシート（全部の Excel の成果物に。オーナー 2026-12-20）
        render_forms.revision_sheet(wb, render_forms.REVISIONS)
    render_forms.finish_book(wb, DL.merged_layout(d.get("layout"), "問合せ一覧"))
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    wb.save(out)
    render_forms.fix_zip(out, render_forms.stamp(today))
    return warns


# ---------------------------------------------------------------- 決定の記録（DOC-P14）: 要約（他の文書）と Excel（全件）
INQ_DOC = "DOC-P11"   # 問合せ一覧（全量はここ）


def decisions_summary_html(dec: dict | None) -> str:
    """決定の記録の要約（件数・分野ごと・影響の広いもの数件）。詳細は決定の記録の Excel（オーナー 2026-12-20）。"""
    out = ['<h3 id="decisions-summary">決定の記録（要約）</h3>']
    for p in pj_manage.decision_summary_parts(dec):
        if p[0] == "lead":
            out.append(f'<p class="lead-sum">{esc(p[1])}</p>')
        elif p[0] in ("note", "empty"):
            out.append(f'<p class="fig-note">{esc(p[1])}</p>')
        elif p[0] == "table" and p[2]:
            out.append(table([dict(zip(p[1], r)) for r in p[2]]))
    return "".join(out)


DECISION_COLS = [("id", "ID", 10), ("decision", "決めたこと", 70), ("_area", "分野", 12), ("decided_on", "決めた日", 12),
                 ("decided_by", "決めた人", 30), ("basis", "根拠", 24), ("affects", "影響する ID", 30), ("supersedes", "置き換えた決定", 12),
                 ("_replaced_by", "置き換えられた先", 12)]


def decisions_xlsx(doc: dict, out: pathlib.Path, today: str = "", d: dict | None = None, lists: dict | None = None) -> list[str]:
    """決定の記録の Excel（全件の一覧。分野はプルダウン、見出しで絞り込み）。PJ 計画書などには要約だけを出す。"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment
    rows = pj_manage.decision_rows(doc)
    by = {}
    for r in rows:
        for x in r.get("supersedes") or []:
            by.setdefault(str(x), []).append(str(r.get("id")))
    wb = Workbook()
    ST.excel_workbook(wb)
    ws = wb.active
    ws.title = "決定の記録"
    for j, (_, label, width) in enumerate(DECISION_COLS, 1):
        c = ws.cell(row=1, column=j, value=label)
        ws.column_dimensions[c.column_letter].width = width
    for i, it in enumerate(rows, 2):
        for j, (key, _, _) in enumerate(DECISION_COLS, 1):
            v = by.get(str(it.get("id"))) if key == "_replaced_by" else it.get(key)
            ids = (split_refs(v) or []) if key == "basis" else []
            # 根拠は文書の名前と節・番号（「RFP §2.1・問合せ一覧 No.27」。オーナー 2026-12-20）
            v = REF.slide_text(ids) if ids and all(REF.is_ref(x) for x in ids) else render_forms.flat(v)
            if key in ("decision", "decided_by") and v:
                v = PROSE.prose(v)
            ws.cell(row=i, column=j, value=v).alignment = Alignment(wrap_text=True, vertical="top")
    d = d or {}
    lay = DL.merged_layout(d.get("layout"), ws.title)
    last = max(ws.max_row, 2)
    ST.excel_table(ws, 1, 1, ws.max_row, len(DECISION_COLS), id_col=1)
    ws.auto_filter.ref = f"A1:{ws.cell(row=1, column=len(DECISION_COLS)).column_letter}{last}"   # 見出しで絞り込む
    DL.fit_rows(ws, 1, last, None, lay)
    warns = DL.apply_col_widths(ws, lay, (1, 1))
    DL.print_setup(ws, (1, 1), ST.excel_page(lay), freeze="C2")
    warns += render_forms.apply_lists(wb, ws, d.get("lists"), (1, 1), 2, last, {"lists": lists or {}})
    if render_forms.REVISIONS is not None:   # 改版履歴のシート（全部の Excel の成果物に。オーナー 2026-12-20）
        render_forms.revision_sheet(wb, render_forms.REVISIONS)
    render_forms.finish_book(wb, lay)
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    wb.save(out)
    render_forms.fix_zip(out, render_forms.stamp(today))
    return warns


# ---------------------------------------------------------------- 成果物一覧（DOC-X01）
STAGE_ORDER = "XPRDTBIO"
LIST_COLS = [("id", "ID", 14), ("name", "名前", 30), ("summary", "記載概要", 56), ("stage", "工程", 9), ("formats", "形式", 10), ("template", "様式", 34),
             ("sources", "元の YAML", 40), ("status", "状態", 10), ("approved", "承認済みの版", 13), ("date", "最終の生成日", 12),
             ("refs", "外部の番号", 12), ("files", "ファイル", 44)]
# テーラリングの列（tools/tailor.py。作成の要否・顧客提示・Pages に出すか・理由・決めた日）は状態の後ろに置く
LIST_COLS[8:8] = [("create", "作成の要否", 12), ("show", "顧客提示", 10), ("pages", "Pages", 8), ("reason", "理由", 30), ("decided_on", "決めた日", 12)]
# Excel の成果物一覧は発注元にも渡すので、社内の原本の場所（元の YAML）は出さない（オーナー指示 2026-12-19）。HTML の一覧には残す
XLSX_HIDDEN = {"sources"}
XLSX_LIST_COLS = [c for c in LIST_COLS if c[0] not in XLSX_HIDDEN]


def last_change(root: pathlib.Path, rels: list[str], today: str) -> str:
    if not rels:
        return ""
    dirty = git_lines(root, "status", "--porcelain", "--", *rels)
    if dirty and any(x.strip() for x in dirty):
        return today
    r = git_lines(root, "log", "-1", "--format=%cs", "--", *rels)
    return (r[0].strip() if r and r[0].strip() else today)


def doc_summary(d: dict) -> str:
    """記載概要。目録の summary、無ければ章の名前を並べる（形の様式は章が多いので先頭の 6 つまで）。"""
    if d.get("summary"):
        return str(d["summary"]).strip()
    names = [str(p.get("name")) for p in d.get("parts") or [] if isinstance(p, dict) and p.get("name")]
    return "・".join(names[:6]) + ("ほか" if len(names) > 6 else "")


def deliverable_rows(root: pathlib.Path, catalog: dict, made: dict, rels_of: dict, today: str, pages: bool = False) -> list[dict]:
    """成果物一覧の行。pages=True は成果物一覧の頁（index.html）の行で、Pages に出すと決めた社内向けの文書も載せる
    （客先に渡す Excel の DOC-X01 には載せない。統括 2026-12-25）。"""
    legend = catalog.get("legend") or {}
    stages = legend.get("stages") or {}
    rows = []
    for d in catalog.get("documents") or []:
        if (internal_doc(d) and not (pages and open_internal(d))) or d.get("supplement"):   # 社内向けの文書（_trace.html に載せる）と補足資料（オーナー指摘 99）は成果物一覧に載せない
            continue
        did = str(d.get("id", ""))
        letter = did[4:5]
        files = made.get(did, [])
        rels = rels_of.get(did, [])
        if d.get("status"):
            status, approved = str(d["status"]), ""
        elif tailor.excluded(d):   # 作らない文書は状態を持たない（作成の要否と理由の列で分かる）
            status, approved = "", ""
        elif d.get("builtin") and (files or d.get("builtin") not in ("review", "evidence")):
            status, approved = "作成中", ""
        elif not files:
            status, approved = "未着手", ""
        else:
            ver, status, _ = doc_version(root, d, rels)
            approved = ver if status == "承認済" else ""
        name = d.get("name", "")
        if d.get("builtin") == "review":   # レビュー指摘表は台帳の数だけを出す（台帳は Pages に出さないフォルダにあり、リンクしない）
            name, files = f"{name}（{len(files)} 件）" if files else name, []
        ea = d.get("each") if isinstance(d.get("each"), dict) else {}
        split = not ea.get("only_large") or any(f"/{ea.get('folder')}/" in f for f in files)   # only_large は分けたときだけ
        if ea and files and split:   # 個別の設計書は 1 行にまとめ、一覧へリンクする（ファイルを 1 行ずつ並べない。オーナー 2026-12-20）
            name = f"{name}（{sum(1 for f in files if not f.endswith('.html'))} 件）"   # 業務の一覧の HTML（DOC-D03）は数えない
            lst = made.get(str((d.get("each") or {}).get("list") or ""), [])
            files = [next((f for f in lst if f.endswith(".html")), lst[0] if lst else files[0])]
        t = tailor.info(d)
        rows.append({
            "create": t.get("create", ""), "show": t.get("show", ""), "pages": t.get("pages", ""),
            "reason": t.get("reason", ""), "decided_on": t.get("decided_on", ""), "_published": tailor.published(d),
            "id": did, "name": name, "summary": doc_summary(d), "stage": str(stages.get(letter, d.get("stage", ""))).split("（")[0],
            "formats": "・".join(d.get("formats") or []), "template": render_forms.human(d.get("template", "")),
            "sources": "\n".join(rels) if rels else ("（Excel の台帳。人が書く）" if d.get("builtin") == "review"
                                                     else "（テストの実行の記録から作る）" if d.get("builtin") == "evidence"
                                                     else "（目録から作る）" if d.get("builtin") else "（元の YAML がまだ無い）"),
            "status": status, "approved": approved, "date": last_change(root, rels, today) if files else "",
            "refs": "・".join(map(str, d.get("refs") or [])), "files": "\n".join(files),
        })
    rows.sort(key=lambda r: (STAGE_ORDER.find(r["id"][4:5]) if r["id"][4:5] in STAGE_ORDER else 99, r["id"]))
    return rows


def legend_items(catalog: dict) -> list[tuple[str, list[tuple[str, str]]]]:
    """凡例（目録の legend）を (見出し, [(項目, 説明)]) の並びにする。Excel と HTML の両方がこれを使う。"""
    lg = catalog.get("legend") or {}
    out = []
    if lg.get("id_form"):
        out.append(("ID の形", [("形", str(lg["id_form"]))]))
    for key, title in (("stages", "工程の文字"), ("numbers", "番号の帯"), ("forms", "様式の記号"), ("status", "状態"),
                       ("columns", "列の意味")):
        if isinstance(lg.get(key), dict):   # 元の YAML の列は人が読む一覧に出さないので、その凡例も出さない
            out.append((title, [(str(k), legend_text(v)) for k, v in lg[key].items() if "YAML" not in str(k)]))
    kinds = id_kind_rows(catalog)
    if kinds:
        out.append(("文書の中の ID の頭の文字", kinds))
    if lg.get("rules"):
        out.append(("決まり", [(str(i), legend_text(x)) for i, x in enumerate(lg["rules"], 1)]))
    return out


def id_kind_rows(catalog: dict) -> list[tuple[str, str]]:
    """文書の中の ID（FN-012 など）の頭の文字 → 何の番号か・一覧が載っている文書（元は id_shapes の 1 か所）。
    社内向けの文書と、作らないと決めた文書にだけ載る種類は出さない。"""
    names = {str(d.get("id")): str(d.get("name")) for d in catalog.get("documents") or [] if isinstance(d, dict)
             and d.get("status") != "廃止" and not tailor.internal(d) and not tailor.excluded(d)}
    out = []
    for k in id_shapes.KINDS:
        docs = [f"{i} {names[i]}" for i in id_shapes.KIND_DOCS[k] if i in names]
        if docs:
            out.append((k, f"{id_shapes.KIND_NAMES[k]}。一覧: {'・'.join(docs)}"))
    return out


def legend_text(v) -> str:
    """凡例の説明の文: 原本の YAML の名前を出さない（オーナー 2026-12-19）。"""
    return render_forms.human(str(v).replace("元の YAML", "原本").replace("原本の YAML", "原本"))


def deliverables_xlsx(rows: list[dict], catalog: dict, d: dict, path: pathlib.Path, today: str, lists: dict) -> list[str]:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment
    wb = Workbook()
    ST.excel_workbook(wb)
    ws = wb.active
    ws.title = "成果物一覧"
    lists = {**tailor.LISTS, **lists}   # 案件の lists.yaml にテーラリングの一覧が無くても、プルダウンを付ける
    for j, (_, label, width) in enumerate(XLSX_LIST_COLS, 1):
        c = ws.cell(row=1, column=j, value=label)
        ws.column_dimensions[c.column_letter].width = width
    for i, r in enumerate(rows, 2):
        for j, (key, _, _) in enumerate(XLSX_LIST_COLS, 1):
            ws.cell(row=i, column=j, value=r[key] or None)
    last = max(len(rows) + 1, 2)
    ST.excel_table(ws, 1, 1, len(rows) + 1, len(XLSX_LIST_COLS), id_col=1)
    lay = DL.merged_layout(d.get("layout"), ws.title)
    DL.fit_rows(ws, 1, last, None, lay)
    warns = DL.apply_col_widths(ws, lay, (1, 1))
    DL.print_setup(ws, (1, 1), ST.excel_page(lay), freeze="C2")
    cols = {"作成の要否": "tailoring_create", "顧客提示": "tailoring_show", "Pages": "tailoring_pages"}
    warns += render_forms.apply_lists(wb, ws, {**cols, **(d.get("lists") or {})}, (1, 1), 2, last, {"lists": lists})
    lg = wb.create_sheet("凡例")
    lg.column_dimensions["A"].width = 18
    lg.column_dimensions["B"].width = 80
    r = 1
    ST.excel_title(lg.cell(row=r, column=1, value="成果物 ID の付け方と、成果物一覧の凡例"))
    r += 2
    hidden = {label for k, label, _ in LIST_COLS if k in XLSX_HIDDEN}
    for title, items in legend_items(catalog):
        items = [(k, v) for k, v in items if k not in hidden]
        lg.cell(row=r, column=1, value=title)
        top = r
        r += 1
        for k, v in items:
            lg.cell(row=r, column=1, value=k).alignment = Alignment(vertical="top", wrap_text=True)
            lg.cell(row=r, column=2, value=v).alignment = Alignment(vertical="top", wrap_text=True)
            r += 1
        ST.excel_table(lg, top, 1, r - 1, 2, id_col=1)
        r += 1
    DL.fit_rows(lg, 1, r, [1, 2])
    DL.print_setup(lg, None, {"orientation": "portrait"})
    map_sheet(wb, today)   # 成果物の関連の図（オーナー 2026-12-20）
    render_forms.source_sheet(wb, "本表は文書の目録と、作った成果物のファイルから作った。状態は自動（未着手・作成中・承認済）。"
                                  "レビュー中・廃止は目録で決める。",
                              {"date": today})
    render_forms.finish_book(wb, lay)
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    wb.save(path)
    render_forms.fix_zip(path, render_forms.stamp(today))
    return warns


A_ID = re.compile(r'<a(?P<pre>[^>]*?)\shref="(?P<path>[^"#]*)#id-(?P<rid>[^"]+)"(?P<post>[^>]*)>')
ANCHOR = re.compile(r'\sid="id-([^"]+)"')


def _public(name: str) -> bool:
    """Pages に出す頁か（名前が _ で始まる頁は出さない）。"""
    return not posixpath.basename(name).startswith("_")


def resolve_links(pages: dict[str, str], order: list[str]) -> dict[str, int]:
    """文書の中の ID のリンク（#id-{ID}）を、実際にアンカーのある頁へ張り直す。
    同じ頁にあればその頁の中、無ければ目録の順で最初に定義している頁へ相対パスで、どこにも無ければリンクを外す。
    図（diagrams）は頁を知らずに #id-… で描くので、ここでまとめて直す。返すのは数（同じ頁・他の頁・外した）。"""
    have = {name: set(html.unescape(x) for x in ANCHOR.findall(text)) for name, text in pages.items()}
    first: dict[str, str] = {}
    public: dict[str, str] = {}   # Pages に出す頁から張るときの行き先（出さない頁へは張らない）
    for name in order:
        for rid in sorted(have.get(name, ())):
            first.setdefault(rid, name)
            if _public(name):
                public.setdefault(rid, name)
    count = {"same": 0, "other": 0, "dropped": 0}
    for name, text in pages.items():
        def fix(m: re.Match) -> str:
            rid = html.unescape(m.group("rid"))
            pre, post = m.group("pre"), m.group("post")
            if rid in have[name]:
                count["same"] += 1
                return f'<a{pre} href="#id-{esc(rid)}"{post}>'
            found = (public if _public(name) else first).get(rid)
            if found:
                count["other"] += 1
                rel = posixpath.relpath(found, posixpath.dirname(name) or ".")
                return f'<a{pre} href="{esc(rel)}#id-{esc(rid)}"{post}>'
            count["dropped"] += 1
            return f'<a{pre}{post} title="この ID の定義の行は文書に無い">'
        pages[name] = A_ID.sub(fix, text)
    return count


def deliverables_html(rows: list[dict], catalog: dict) -> str:
    def files_cell(fs: str, public: bool = True) -> str:
        links = [f'<a href="{esc(f)}">{esc(posixpath.basename(f))}</a>' if public else f"{esc(posixpath.basename(f))}（Pages に出さない）"
                 for f in fs.split("\n") if f]
        return "<br>".join(links) or NIL
    kinds = {"id": "id", "stage": "short", "formats": "short", "status": "short", "approved": "short", "date": "short",
             "name": "mid", "summary": "text", "template": "text", "sources": "mid", "refs": "text", "files": "mid",
             "create": "short", "show": "short", "pages": "short", "reason": "text", "decided_on": "short"}
    shown = [c for c in LIST_COLS if c[0] != "sources"]   # 元の YAML の列は出さない（社内の _trace.html にある）
    head = "".join(f'<th class="c-{kinds.get(k, "text")}" scope="col">{esc(label)}</th>' for k, label, _ in shown)
    body = []
    for r in rows:
        tds = []
        for k, _, _ in shown:
            v = str(r.get(k) or "")
            lab = f' data-label="{esc(dict((a, b) for a, b, _ in LIST_COLS)[k])}"'
            if k == "id":
                tds.append(f'<td class="c-id" id="id-{esc(v)}">{esc(v)}</td>')
            elif k == "files":
                tds.append(f'<td class="c-mid"{lab}>{files_cell(v, r.get("_published", True))}</td>')
            elif k == "sources":
                tds.append(f'<td class="c-mid"{lab}>' + ("<br>".join(f"<code>{esc(x)}</code>" for x in v.split("\n") if x)
                                                     if v and not v.startswith("（") else esc(v) or NIL) + "</td>")
            elif k in ("summary", "template", "refs"):   # 文の中の文書の ID は一覧の行へのリンクに
                tds.append(f'<td class="c-{kinds.get(k, "text")}"{lab}>{linkify(v) if v else NIL}</td>')
            else:
                tds.append(f'<td class="c-{kinds.get(k, "text")}"{lab}>{esc(v) if v else NIL}</td>')
        body.append('<tbody class="rec"><tr>' + "".join(tds) + "</tr></tbody>")
    legend = "".join(
        f"<h3>{esc(t)}</h3><dl class=\"legend\">" + "".join(f"<dt>{esc(k)}</dt><dd>{linkify(str(v))}</dd>" for k, v in items) + "</dl>"
        for t, items in legend_items(catalog))
    n = len(rows)
    return ('<h2 id="list">成果物一覧</h2><details class="legend-box"><summary>凡例（成果物 ID の付け方・状態・列の意味）</summary>'
            f"{legend}</details>"
            f'<div class="tbar"><label>表の中を絞り込む <input type="search" data-filter="deliverables" placeholder="ID・名前・状態"></label>'
            f'<span class="count" id="deliverables-n" aria-live="polite">{n} 件</span></div>'
            f'<div class="table-wrap tall" tabindex="0" role="region" aria-label="成果物一覧（{n} 件）">'
            f'<table class="rt" id="deliverables"><thead><tr>{head}</tr></thead>{"".join(body)}</table></div>')


# ---------------------------------------------------------------- 全体
def place(d: dict) -> str:
    """文書を置く deliverables/ の下のフォルダ（tools/deliverable_paths.py）。雛形の道具はここを差し替える。"""
    return DP.doc_dir(d)


def internal_dir(out: pathlib.Path, p: pathlib.Path) -> bool:
    """名前が _ で始まるフォルダの下（_incoming/ など）か。生成物ではない（人が置いた文書）ので、消さず・比べない。Pages にも出ない。"""
    return any(x.startswith("_") for x in p.relative_to(out).parts[:-1])


def generated_files(out: pathlib.Path) -> list[pathlib.Path]:
    return sorted(p for p in out.rglob("*") if p.is_file() and p.suffix in GENERATED and not p.name.startswith("~$")
                  and not internal_dir(out, p))


def others(out: pathlib.Path, keep) -> list[str]:
    """out の下の、いま作る物（keep）でないファイル。_ で始まるフォルダの下・移動の記録・開いている間の一時のファイルは除く。"""
    found = [p for p in out.rglob("*") if p.is_file() and not p.name.startswith(("~$", ".")) and not internal_dir(out, p)]
    return sorted(x for x in (p.relative_to(out).as_posix() for p in found) if x not in keep and x != DP.MOVED)


def made_record(root: pathlib.Path, out: pathlib.Path) -> dict[str, str] | None:
    """作った物の記録。記録は deliverables/ の物だけを持つので、ほかの出力先・前の置き場所では None（文書の中の印で見分ける）。"""
    return MF.read(root) if out.resolve() == (root / OUT).resolve() else None


def made_elsewhere(root: pathlib.Path) -> tuple[str, ...]:
    """render.py が作らない文書（テストの成績書: tools/evidence_book.py が作る）の名前の頭。人が成果物のフォルダに写した物は、
    道具の印と名前の形を持っていても、ここでは作り直せないので消さない。"""
    docs = render_forms.load_catalog(root)[0].get("documents") or []   # 目録の無い案件でも止まらない読み方
    return tuple(f"{d['id']}_" for d in docs if isinstance(d, dict) and d.get("builtin") == "evidence" and d.get("id"))


def made_places(root: pathlib.Path, catalog: dict | None = None, flat: bool = False) -> DP.MadePlaces:
    """今の目録（サブシステムごとに分けた版 catalog を含む）と、Git にある前の目録から、道具が作り得る置き場所と名前。"""
    def catalogs():
        yield catalog or {}
        yield render_forms.load_catalog(root)[0]
        yield from DP.past_catalogs(root)
    return DP.MadePlaces(catalogs(), flat)


def split_others(root: pathlib.Path, out: pathlib.Path, keep, catalog: dict | None = None) -> tuple[list[str], list[str]]:
    """いま作る物でないファイルを、（道具が作った古い物, 残す物）に分ける（見分け方は tools/made_files.py）。"""
    rest, record = others(out, keep), made_record(root, out)
    possible = made_places(root, catalog, flat=out in old_outs(root))
    elsewhere = made_elsewhere(root)
    old = {x for x in rest if not pathlib.PurePosixPath(x).name.startswith(elsewhere)
           and MF.own(out, x, record, possible)}
    return sorted(old), [x for x in rest if x not in old]


def old_outs(root: pathlib.Path) -> list[pathlib.Path]:
    return [root / o for o in OLD_OUTS if (root / o).is_dir()]


def clear_old(root: pathlib.Path, out: pathlib.Path) -> list[str]:
    """前の置き場所（docs/rendered/）に残った、道具が作った物を消す。出力先が既定（deliverables/）のときだけ。消したファイルの一覧。"""
    if out.resolve() != (root / OUT).resolve():
        return []
    moved = []
    for d in old_outs(root):
        for x in split_others(root, d, ())[0]:
            moved.append((d / x).relative_to(root).as_posix())
            (d / x).unlink()
        for sub in sorted((x for x in d.rglob("*") if x.is_dir()), key=lambda x: len(x.parts), reverse=True):
            if not any(sub.iterdir()):
                sub.rmdir()
        if not any(d.iterdir()):
            d.rmdir()
    return moved


def slides_lib():
    """スライドの生成器（tools/render_slides.py）。python-pptx が要るので使うときに読み込む。"""
    import render_slides
    return render_slides


def book_weight(item) -> int:
    """冊の重さの目安（秒）。並べて作るとき、重い冊から始めて終わりをそろえる。外れても遅くなるだけで、できる物は変わらない。"""
    d = item[0]
    fmts = d.get("formats") or ["html"]
    return (25 if d.get("xlsx") == "wbs" else 12 if d.get("each") or d.get("xlsx") == "design" else 3 if "xlsx" in fmts else 0) \
        + (15 if "pptx" in fmts else 0) + (2 if "html" in fmts else 0)


def render(root: pathlib.Path, out: pathlib.Path, today: str | None = None, slides: str = "build", office_fit: str = "off",
           base_stamp: bool = True) -> dict:
    """slides: build（formats に pptx を持つ文書のスライドを作る。原本と生成器が作った時から変わっていなければ作り直さない）・
    plan（作らずに置き場所だけ決める。--check が使う）。office_fit: off（既定）・auto（PowerPoint があれば測って直す）。"""
    gap = DP.legend_gap()
    if gap:   # 段の表の無い目録のまま作ると、phase で決まる文書（インフラ）を 90-その他 に作る。1 つも作らずに止める
        raise DP.MigrationError(gap)
    today = today or source_date(root)
    catalog, notes = render_forms.load_catalog(root)
    if slides != "plan" and out.resolve() == (root / OUT).resolve():   # 前の構成の案件は、作る前に移す（tools/deliverable_paths.py）
        DP.migrate(root, catalog)
    proj = load(root / "project.yaml") if (root / "project.yaml").exists() else {}
    project = proj.get("project", {}) if isinstance(proj, dict) else {}
    lists, list_notes = DL.load_lists(root)
    srcs = sources(root)
    internal_inq = [r for rel, v in srcs.items() if rel.endswith("inquiries.yaml") and isinstance(v, dict)
                    for r in v.get("items") or [] if INQ.is_internal(r)]
    dropped: list[str] = []          # 要らなくなって消した社内用のファイル
    internal_files: list[str] = []   # 社内用のファイル（一覧には出さないが、古い生成物として消さない）
    srcs = {rel: INQ.client_view(v) if rel.endswith("inquiries.yaml") else v for rel, v in srcs.items()}   # 客先向けの成果物に内部の行を出さない
    srcs = {rel: function_anchor.plain_view(rel, v) for rel, v in srcs.items()}   # 守る原則などの欄は「機能要件」のシートにだけ出す
    parts, no_meta = assign(catalog, srcs)
    pj_manage.use_origins(root, catalog.get("documents"))   # PJ 計画書の文書管理のフォルダ構成（分ける前の目録）と開発計画の環境（インフラ方針）
    catalog, parts, views = SUBSYS.expand(catalog, parts, srcs)   # サブシステムごとに分ける（定義が無ければ 1 冊のまま）
    SPLIT.clear()
    if views:
        SPLIT.update({"srcs": srcs, "docs": {str(x["subsystem"]): (x["name"], SUBSYS.html_name(x))
                                             for x in catalog.get("documents") or [] if x.get("subsystem")}})
    global PEOPLE   # 人の呼び名（HTML・Excel・Word・様式の全部で、人は ID で見せない）
    PEOPLE = render_forms.PEOPLE = people.People(next((x.get("items") for r, x in srcs.items()
                                                       if r.endswith("stakeholders.yaml") and isinstance(x, dict)), None))
    global PROSE   # 文の列の ID を日本語に（Excel・様式でも使う）
    PROSE = render_forms.NAMES = people.load_names(root)
    out.mkdir(parents=True, exist_ok=True)
    (out / "assets").mkdir(exist_ok=True)
    (out / "assets/doc.css").write_text(shipped(CSS), encoding="utf-8")
    (out / "assets/doc.js").write_text(shipped(JS), encoding="utf-8")
    written, rows, warnings, forms = [], [], [f"目録: {n}" for n in notes + list_notes], {}
    errors: list[str] = []
    slide_plan: list = []
    slide_revs: dict = {}   # 文書 ID → 改版履歴の行（--check がスライドの作った元と比べる）
    slide_by: dict = {}     # 文書 ID → 表紙の人（同じ）
    slide_res: dict = {}
    helpers = {"text_of": text_of, "columns": columns, "labels": LABELS, "file_labels": file_labels}
    made: dict[str, list[str]] = {}
    rels_of: dict[str, list[str]] = {}
    builtin = None
    onboarding_doc = None   # 案件概要（DOC-X05。tools/onboarding.py。backlog 132）
    review_doc = None   # レビュー指摘表（成果物ごとの Excel の台帳。tools/review_sheet.py。オーナー指摘 111）
    plan = []
    trimmed: dict[str, dict] = {}   # テーラリングで節を絞る文書のスライドの作り方
    pages: dict[str, str] = {}
    base_data = diagrams.load_data(root)
    if "inquiries" in base_data:
        base_data["inquiries"] = INQ.client_view(base_data["inquiries"])
    global DESIGN   # 設計の一覧と個別の設計書（tools/design_books.py。オーナー 2026-12-20）
    DESIGN = DB.Model(root, catalog, project, place)
    base_data["_design"] = DESIGN   # 設計の図（画面遷移図・ER 図・データフロー）が読む
    base_data["_entities"] = mig_design.load_entities(root)   # 移行設計書の対応の表（tools/mig_design.py）
    figs: dict[str, int] = {}
    warnings += decide_public(root, catalog, srcs, project, today)   # 公開に載せる社内向けの文書を、置き場所を決める前に 1 回決める
    # 置き場所を決める（ID のリンクは、全部の頁を作った後で resolve_links が張る）
    slide_maps = {}
    if any("pptx" in (d.get("formats") or []) and d.get("status") != "廃止" for d in catalog.get("documents") or []):
        slide_maps = slides_lib().mappings()
    for d in catalog.get("documents") or []:
        rels = list(dict.fromkeys(r for p in d.get("parts") or [] for r in parts.get((d["id"], str(p["part"])), [])))
        if not d.get("parts") and "pptx" in (d.get("formats") or []) and d["id"] in slide_maps:   # 部を持たないスライドだけの文書: 対応表の原本で決める（部があれば部の原本で決める。共有の問合せ一覧だけでは作らない）
            srcs_ = slides_lib().mapping_sources(slide_maps[d["id"]])
            # 主の原本（対応表の最初の原本。見積内訳なら見積の原本）が無ければ作らない（計画の原本だけでは作らない）
            rels = [r for r in srcs_ if (root / r).exists()] if srcs_ and (root / srcs_[0]).exists() else []
        if d.get("each") or any(isinstance(p, dict) and p.get("view") for p in d.get("parts") or []):
            rels += [r for r in DESIGN.sources_of(d) if r not in rels]   # 詳細の設計書（specs/）も元に数える
        rels_of[d["id"]] = rels
        if d.get("builtin") == "deliverables":
            builtin = d
            continue
        if d.get("builtin") == "review":
            review_doc = d
            continue
        if d.get("builtin") == "evidence":   # テストの成績書は実行の記録から tools/evidence_book.py が作る（原本の YAML から作らない）
            continue
        if d.get("builtin") == "onboarding":   # 案件概要（社内向け）: 全部の原本から作る。中身は tools/onboarding.py。他の文書の後で作る
            onboarding_doc = d
            continue
        if d.get("builtin") == "definitions":   # 成果物定義書: 元は目録・テーラリング・記載の定義（中身は tools/deliverable_spec.py）
            import deliverable_spec as DS_
            rels = [r for r in ("docs/documents.yaml", "docs/templates/templates.yaml", tailor.FILE, DS_.DEFAULT_FILE, DS_.PROJECT_FILE)
                    if (root / r).exists()]
            rels_of[d["id"]] = rels
        if not rels or d.get("status") == "廃止" or tailor.excluded(d):   # テーラリングで作らない文書は作らない（一覧には行と理由が残る）
            continue
        if tailor.only(d):   # 作る節だけの章にする。スライドは同じ節の枚だけ（tools/tailor.py の slide_variant）
            trimmed[d["id"]] = tailor.slide_variant(d)
            d = tailor.narrow(d)
        ver, _, _ = doc_version(root, d, rels)
        folder = place(d)
        stem = DP.join(folder, file_stem(d, ver))
        plan.append((d, rels, ver, stem))
    global MAP, REF   # 成果物の関連の図と根拠の表し方（目録と project.yaml の inputs から。オーナー 2026-12-20）
    inputs = REFS.load_inputs(root)
    MAP = doc_map.model(catalog, inputs)
    warnings += MAP["notes"]
    REF = render_forms.REF = REFS.Refs(root, catalog, inputs)
    DOC_HTML.clear()
    DOC_HTML.update({d["id"]: f"{stem}.html" for d, _, _, stem in plan if "html" in (d.get("formats") or ["html"])
                     and tailor.published(d)})   # Pages に出さない文書へは、関連の図の箱から張らない
    try:   # 改版の記録が壊れていたらエラー（黙って空にしない）。文書は記録の無い行で作る
        rev_recs = REV.load(root)
    except REV.Broken as e:
        errors.append(f"改版の記録が読めない: {e}")
        rev_recs = []
    def variant_of(d: dict):
        """スライドの絞り方: サブシステムごとに分けた版・節を絞る版（無ければ None）。関数を含むので、冊の答えでは渡さない。"""
        return SUBSYS.slide_variant(d, srcs, catalog) if d["id"] in views else trimmed.get(d["id"])

    def book(item) -> dict:
        """1 冊分を作る。別の処理で回ることがある（tools/book_pool.py）ので、外の一覧には足さず、答えで返す。"""
        d, rels, ver, stem = item
        files, pages, figs, forms, warnings, errors = [], {}, {}, {}, [], []
        internal_files, dropped = [], []
        slide_plan, slide_revs, slide_by, slide_res = [], {}, {}, {}
        LINKS.start(f"{stem}.html")   # 冊ごとに、前の冊が残した番号と名前を引き継がない（作る順で中身が変わらない）
        see_sources(views.get(d["id"], srcs), root)
        diagrams.set_people(base_data)   # 図の道具の ID の名前の表。環境一覧のように、自分では用意しない冊がある
        _, status_, tag_ = doc_version(root, d, rels)
        if tag_ and rels:   # 2 版目からの版に、改版の記録（種別・承認者）の欠けや食い違いがあれば黙らず出す
            warnings += [f"{d['id']}: {m}" for m in REV.doc_problems(root, rev_recs, tag_.split("/")[0], int(re.findall(r"\d+", tag_)[0]),
                                                                    d["id"], rels, PEOPLE.by_id, status_ == "承認済")]
        revs = REV.rows(root, d["id"], tag_prefix(d), history_rels(d, rels), (ver, status_), today, PEOPLE.byname, rev_recs)   # 改版履歴（全部の形式に同じ行）
        render_forms.REVISIONS = REV.table_rows(revs)
        render_forms.BYLINE = REV.byline(revs, PEOPLE)
        d = {**d, "byline": render_forms.BYLINE}   # 表紙の 作成者・レビュー者・承認者（doc_map.about_sentences が出す）
        if any(r["ids"]["reviewer"] for r in revs):
            warnings += [f"{d['id']}: 改版履歴の {v} のレビュー者 {n} が、同じ版のレビュー記録表にいない。どちらかを直す"
                         for v, n in REV.not_in_ledger(revs, review_log(out, d["id"]), PEOPLE)]
        cover = cover_version(ver, status_)
        fmts = d.get("formats") or ["html"]
        vs = views.get(d["id"], srcs)   # サブシステムごとに分けた版は、その版の行に絞った原本で作る
        form = d.get("form") if isinstance(d.get("form"), dict) else None
        (out / stem).parent.mkdir(parents=True, exist_ok=True)
        if "html" in fmts:
            name = f"{stem}.html"
            data = {**base_data, **{pathlib.PurePosixPath(r).stem: vs[r] for r in rels
                                    if isinstance(vs.get(r), dict) and not vs[r].get("_broken")}}   # この文書の原本が勝つ（specs/ の詳細は原本の表に無い）
            if d["id"] in views:
                data["_subsystems_srcs"] = srcs   # サブシステムの構成の図は全部の原本で数える
            pages[name] = document_html(d, parts, vs, no_meta, project, cover, today,
                                        root, name, data, revs)
            figs[d["id"]] = pages[name].count('<figure class="fig"')
            files.append(name)
        if form:
            tpl = render_forms.form_path(root, ROOT, str(form.get("file", "")))
            name = f"{stem}.{form.get('kind', 'docx')}"
            if tpl is None:
                warnings.append(f"{d['id']}: 様式のファイル {form.get('file')} が無い（作らなかった）")
            else:
                ctx = {"name": project.get("name", ""), "customer": project.get("customer", ""), "date": today,
                       "date_ja": jdate(today), "version": cover, "template": form.get("file", ""),
                       "lists": lists}
                res = render_forms.fill(form, tpl, d, parts, srcs, no_meta, ctx, out / name, helpers)
                warnings += [f"{d['id']}: {w}" for w in res.pop("warnings", [])]
                if not res.pop("skipped", False):
                    files.append(name)
                    forms[d["id"]] = res
        elif "docx" in fmts:
            name = f"{stem}.docx"
            document_docx(d, parts, srcs, no_meta, project, cover, today, out / name)
            files.append(name)
        per = []
        if d.get("each"):   # 個別の設計書（1 件 1 ファイルの Excel。tools/design_books.py）
            per, w = DB.build_each(DESIGN, d, out, today, ver, MAP, project.get("name", ""))
            files += per
            warnings += w
        if d.get("each") and (per or not d["each"].get("only_large")):   # only_large は、分けないときは 1 冊で作る
            pass
        elif "xlsx" in fmts and not form and d.get("xlsx") == "design":   # 設計の一覧・結合テスト仕様書（表紙と章ごとのシート）
            name = f"{stem}.xlsx"
            w = DB.list_book(DESIGN, d, out / name, name, today, ver, MAP, project.get("name", ""))
            warnings += [f"{d['id']}: {x}" for x in w]
            if (out / name).exists() and not w:
                files.append(name)
        elif "xlsx" in fmts and not form and d.get("xlsx") == "wbs":   # WBS（自前の様式）: plan.yaml の wbs から（tools/wbs_sheet.py）
            import wbs_sheet
            wplan = next((srcs[r] for r in rels if isinstance(srcs[r], dict) and not srcs[r].get("_broken")
                          and isinstance(srcs[r].get("wbs"), dict)), None)
            name = f"{stem}.xlsx"
            names = {str(x.get("id")): str(x.get("name")) for x in catalog.get("documents") or [] if x.get("id")}
            w = wbs_sheet.build(wplan or {}, out / name, today, d.get("layout"), lists, names,
                                who=render_forms.flat_abbr, say=render_forms.say, team=render_forms.flat_abbr, full=render_forms.flat,
                                catalog=catalog)
            warnings += [f"{d['id']}: {x}" for x in w if not x.startswith("WBS: plan.yaml に")]
            if (out / name).exists() and not any(x.startswith("WBS: plan.yaml に") for x in w):
                files.append(name)
        elif "xlsx" in fmts and not form and d.get("xlsx") in ("stakeholders", "meetings"):
            # ステークホルダー一覧・会議体一覧（tools/people_sheet.py）。詳細は Excel で管理し、業務要件定義書には要約だけ（オーナー指摘 101）
            import people_sheet
            name = f"{stem}.xlsx"
            w = people_sheet.build(d["xlsx"], base_data, out / name, today, d, lists, side_of=diagrams.side_of)
            warnings += [f"{d['id']}: {x}" for x in w]
            if (out / name).exists():
                files.append(name)
        elif "xlsx" in fmts and not form and d.get("xlsx") in ("infra_env", "infra_params"):   # 環境一覧・パラメータシート（tools/infra_docs.py）
            name = f"{stem}.xlsx"
            idata = {**base_data, **{pathlib.PurePosixPath(r).stem: vs[r] for r in rels if isinstance(vs[r], dict) and not vs[r].get("_broken")}}
            w = infra_docs.build_xlsx("env" if d["xlsx"] == "infra_env" else "params", idata, out / name, today, d.get("layout"))
            warnings += [f"{d['id']}: {x}" for x in w]
            if (out / name).exists():
                files.append(name)
        elif "xlsx" in fmts and not form and d.get("xlsx") == "req":   # システム要件定義書: 機能要件（業務単位）・画面一覧・遷移・状態（tools/req_sheet.py）
            import req_sheet
            name = f"{stem}.xlsx"
            rdata = {**base_data, **{pathlib.PurePosixPath(r).stem: vs[r] for r in rels
                                     if isinstance(vs[r], dict) and not vs[r].get("_broken")}}
            if d["id"] in views:   # サブシステムごとに分けた版: 全体の版はサブシステムの一覧のシート、別の版は状態をその業務に絞る
                rdata["_split"] = {"srcs": srcs, "subsystem": d.get("subsystem"), "docs": catalog.get("documents") or []}
            w = req_sheet.build(rdata, out / name, today, d.get("layout"), lists)
            warnings += [f"{d['id']}: {x}" for x in w]
            if (out / name).exists():
                files.append(name)
        elif "xlsx" in fmts and not form and d.get("xlsx") == "datamodel":   # データモデル（概念）: 図の画像と表のシート（tools/data_model.py）
            import data_model as DMX
            name = f"{stem}.xlsx"
            mdata = {**base_data, **{pathlib.PurePosixPath(r).stem: vs[r] for r in rels
                                     if isinstance(vs.get(r), dict) and not vs[r].get("_broken")}}
            w = DMX.build_xlsx(mdata, d, out / name, name, today, ver, MAP, project.get("name", ""))
            warnings += [f"{d['id']}: {x}" for x in w]
            if (out / name).exists():
                files.append(name)
        elif "xlsx" in fmts and not form and d.get("xlsx") == "runbook":   # 移行手順書の線表と手順（tools/runbook_sheet.py）
            import runbook_sheet
            name = f"{stem}.xlsx"
            rdata = {pathlib.PurePosixPath(r).stem: srcs[r] for r in rels if isinstance(srcs[r], dict) and not srcs[r].get("_broken")}
            w = runbook_sheet.build(rdata, d, out / name, today, ver, project.get("name", ""),
                                    names=lambda x: PEOPLE.name(x) if PEOPLE.is_person(x) else str(x))
            warnings += [f"{d['id']}: {x}" for x in w]
            if (out / name).exists():
                files.append(name)
        elif "xlsx" in fmts and not form and d.get("xlsx") in ("ops_procedures", "handover"):   # 運用手順書・引継ぎ一覧（tools/ops_docs.py）
            import ops_docs
            name = f"{stem}.xlsx"
            who = lambda x: PEOPLE.name(x) if PEOPLE.is_person(x) else str(x)   # noqa: E731
            common = (root, d, out / name, today, ver, project.get("name", ""), who)
            w = ops_docs.build_handover(*common, catalog=catalog) if d["xlsx"] == "handover" else ops_docs.build_procedures(*common)
            warnings += [f"{d['id']}: {x}" for x in w]
            if (out / name).exists() and not w:
                files.append(name)
        elif "xlsx" in fmts and not form and d.get("xlsx") == "stage_report":   # テスト結果報告書（段ごとに 1 ファイル。tools/stage_report.py）
            import stage_report
            books, w = stage_report.build(root, d, (out / stem).parent, today, ver, project.get("name", ""),
                                         names=lambda x: PEOPLE.name(x) if PEOPLE.is_person(x) else str(x),
                                         folder=(lambda lv: out / DP.level_doc_dir(d, lv)) if d.get("per_level") else None)
            warnings += [f"{d['id']}: {x}" for x in w]
            files += [p.relative_to(out).as_posix() for p in books]
        elif "xlsx" in fmts and not form and d.get("xlsx") == "programs":   # プログラム一覧。案件の書いた読み手を走らせるので、ここでは作らない（作るのは tools/program_list.py book だけ）
            name = f"{stem}.xlsx"
            if any((x / name).exists() for x in (out, root / OUT)):
                files.append(name)
                internal_files.append(f"{stem}{DP.SIZES}")   # 見積の道具が読む、同じ集計の文字の表
            else:
                warnings.append(f"{d['id']}: 本がまだ無い。uv run python tools/program_list.py book で作る（ソースから作るので、ここでは作らない）")
        elif "xlsx" in fmts and not form and d.get("xlsx") == "phases":   # フェーズ完了台帳（tools/phase_close.py）
            import phase_close
            name = f"{stem}.xlsx"
            pdata = {pathlib.PurePosixPath(r).stem: srcs[r] for r in rels if isinstance(srcs[r], dict) and not srcs[r].get("_broken")}
            w = phase_close.build(pdata, d, out / name, today, ver, project.get("name", ""), root)
            warnings += [f"{d['id']}: {x}" for x in w]
            if (out / name).exists():
                files.append(name)
        elif "xlsx" in fmts and not form and d.get("xlsx") == "changes":   # 変更管理台帳（tools/change_log.py）
            import change_log
            name = f"{stem}.xlsx"
            cdata = {pathlib.PurePosixPath(r).stem: srcs[r] for r in rels if isinstance(srcs[r], dict) and not srcs[r].get("_broken")}
            w = change_log.build(cdata, d, out / name, today, ver, project.get("name", ""), root=root)
            warnings += [f"{d['id']}: {x}" for x in w]
            if (out / name).exists():
                files.append(name)
        elif "xlsx" in fmts and not form and d.get("xlsx") == "plan_reviews":   # 計画の見直し（tools/plan_review.py）
            import plan_review
            name = f"{stem}.xlsx"
            rdata = {pathlib.PurePosixPath(r).stem: srcs[r] for r in rels if isinstance(srcs[r], dict) and not srcs[r].get("_broken")}
            w = plan_review.build(rdata, d, out / name, today, ver, project.get("name", ""), root=root)
            warnings += [f"{d['id']}: {x}" for x in w]
            if (out / name).exists():
                files.append(name)
        elif "xlsx" in fmts and not form and d.get("xlsx") == "test_viewpoints":   # 総合テストの観点表（tools/test_sheet.py）
            import test_sheet
            name = f"{stem}.xlsx"
            tdata = {**base_data, **{pathlib.PurePosixPath(r).stem: srcs[r] for r in rels
                                     if isinstance(srcs[r], dict) and not srcs[r].get("_broken")}}
            w = test_sheet.build(tdata, out / name, today, d.get("layout"), lists)
            warnings += [f"{d['id']}: {x}" for x in w]
            if (out / name).exists():
                files.append(name)
        elif "xlsx" in fmts and not form and plan_source(rels, srcs) is not None:   # PJ 計画書: 大日程のシート
            name = f"{stem}.xlsx"
            w = plan_xlsx(plan_source(rels, srcs), d, out / name, today)
            warnings += [f"{d['id']}: {x}" for x in w]
            if not w:
                files.append(name)
        elif "xlsx" in fmts and not form and any(str(e).endswith("business-requirements.yaml")
                                                 for p in d.get("parts") or [] for e in p.get("expects") or []):
            # 業務要件定義書: 業務一覧と全体業務フロー（縦）のシート（tools/flow_sheet.py）。原本がまだ無ければ作らない
            if any(r.endswith("business-requirements.yaml") for r in rels):
                import flow_sheet
                name = f"{stem}.xlsx"
                fdata = {**base_data, **{pathlib.PurePosixPath(r).stem: srcs[r] for r in rels
                                         if isinstance(srcs[r], dict) and not srcs[r].get("_broken")}}
                w = flow_sheet.build(fdata, out / name, today, d.get("layout"))
                warnings += [f"{d['id']}: {x}" for x in w]
                if not w:
                    files.append(name)
        elif "xlsx" in fmts and not form:
            for rel in rels:
                if rel.endswith("inquiries.yaml") and isinstance(srcs[rel], dict) and not srcs[rel].get("_broken"):
                    name = f"{stem}.xlsx"
                    warnings += [f"{d['id']}: {w}" for w in inquiries_xlsx(srcs[rel], out / name, today, d, lists)]
                    files.append(name)
                    inner = (out / name).with_name(f"_{d['id']}_内部問合せ一覧.xlsx")   # 社内用（名前が _ で始まるので Pages に出ない。一覧にも出さない）
                    if internal_inq:
                        warnings += [f"{d['id']}: {w}" for w in inquiries_xlsx({"items": internal_inq}, inner, today, d, lists, title="内部回答")]
                        internal_files.append(inner.relative_to(out).as_posix())
                    elif inner.is_file() and MF.own(out, inner.relative_to(out).as_posix(), made_record(root, out),
                                                          made_places(root, catalog)):
                        inner.unlink()
                        dropped.append(inner.relative_to(out).as_posix())
                    break
                if rel.endswith("decisions.yaml") and isinstance(srcs[rel], dict) and not srcs[rel].get("_broken"):
                    name = f"{stem}.xlsx"   # 決定の記録: 全件の一覧（他の文書は要約だけを出し、ここを参照させる）
                    warnings += [f"{d['id']}: {w}" for w in decisions_xlsx(srcs[rel], out / name, today, d, lists)]
                    files.append(name)
                    break
        if "pptx" in fmts:   # スライド（tools/render_slides.py。templates/slides/ の対応表の document.id で文書と結ぶ）
            name = f"{stem}.pptx"
            mp = slide_maps.get(d["id"]) or slide_maps.get(d.get("split_of"))   # サブシステム別の版は、もとの文書の対応表で作る
            if mp is None:
                errors.append(f"{d['id']}: formats に pptx があるが、templates/slides/ に document.id が {d['id']} の対応表が無い")
            elif slides == "plan":
                slide_plan.append((d["id"], name, mp))
                slide_revs[d["id"]], slide_by[d["id"]] = render_forms.REVISIONS, d["byline"]
                files.append(name)
            else:
                lib = slides_lib()
                lib.FRONT[d["id"]] = {"revisions": render_forms.REVISIONS,   # 改版履歴の枚（HTML・Excel と同じ行）
                                      "byline": d["byline"],
                                      "catalog": catalog}   # この文書について・位置づけは、サブシステムごとに分けた版を含む目録で作る
                old_p = out / name
                variant = variant_of(d)
                if old_p.exists() and IB.read_stamp(old_p) and not lib.stale_reasons(
                        root, old_p, mp, revisions=render_forms.REVISIONS, strict=True, variant=variant, catalog=catalog, byline=d["byline"]):
                    files.append(name)   # 原本・生成器が作った時のまま。作り直さない（バイナリの差分を出さない）
                    slide_res[d["id"]] = {"kept": True}
                    lib.FRONT.pop(d["id"], None)
                else:
                    try:
                        r_ = lib.build(root, out / name, mp, office_fit, variant=variant)
                    except MemoryError:   # 並べているときは 1 本でやり直す（tools/book_pool.py）。1 本でも足りなければ止まる
                        raise
                    except Exception as ex:   # 握り潰さない: 失敗として数え、終了コード 1 にする
                        errors.append(f"{d['id']}: スライドを作れなかった（{type(ex).__name__}: {ex}）")
                        r_ = None
                    finally:
                        lib.FRONT.pop(d["id"], None)   # この案件の目録を次の呼び出し（別の案件の render_slides.render）へ持ち越さない
                    if r_ is not None:
                        files.append(name)
                        r_["points"].pop("pages", None)   # 枚の中身（要点の文を書く道具だけが使う）は、処理の間で渡せない
                        slide_res[d["id"]] = r_
                        if r_["issues"]:
                            errors.append(f"{d['id']}: スライドの崩れ {len(r_['issues'])} 件（例 {r_['issues'][0]}）")
                        if r_["missing"]:
                            errors.append(f"{d['id']}: 必須の記載事項の一覧の残り {r_['missing']} 件")
        render_forms.REVISIONS, render_forms.BYLINE = None, []
        return {"files": files, "byline": d["byline"], "pages": pages, "figs": figs, "forms": forms, "warnings": warnings, "errors": errors,
                "internal_files": internal_files, "dropped": dropped,
                "slide_plan": slide_plan, "slide_revs": slide_revs, "slide_by": slide_by, "slide_res": slide_res}

    if MAP.get("order"):
        map_plan()   # どの冊の頁でも同じ図の形。枝分かれの前に 1 回だけ決める
    jobs = book_pool.workers(len(plan)) if office_fit == "off" else 1   # PowerPoint は 1 つの起動を分け合うので、並べるとほかの冊の測りを閉じる
    first = next((slide_maps[d["id"]] for d, _, _, _ in plan if "pptx" in (d.get("formats") or []) and d["id"] in slide_maps), None)
    if jobs > 1 and slides != "plan" and first:
        slides_lib().generator_digest(first)   # スライドの生成器の指紋（数秒）。どのスライドでも使うので、枝分かれの前に 1 回だけ読む
    fell: list[str] = []
    for (d, _, _, _), got in zip(plan, book_pool.run(book, plan, jobs, weight=book_weight, name=lambda x: x[0]["id"], fell=fell)):
        files, d = got["files"], {**d, "byline": got["byline"]}
        for whole, part in ((pages, "pages"), (figs, "figs"), (forms, "forms"), (slide_revs, "slide_revs"), (slide_by, "slide_by"),
                            (slide_res, "slide_res")):
            whole.update(got[part])
        for whole, part in ((warnings, "warnings"), (errors, "errors"), (internal_files, "internal_files"), (dropped, "dropped")):
            whole += got[part]
        slide_plan += [(*x, variant_of(d)) for x in got["slide_plan"]]
        made[d["id"]] = files
        written.append((d, files))
        for p in d.get("parts") or []:
            prels = parts.get((d["id"], str(p["part"])), [])
            rows.append((d, f'{p["part"]}. {p["name"]}', prels, files))
    see_sources(srcs, root)
    diagrams.set_people(base_data)
    if review_doc is not None and review_doc.get("status") != "廃止":
        # 要件定義・基本設計の成果物ごとの空の雛形を、無いときだけ作る（tools/review_sheet.py。実際の台帳は共有の場で客先と回し、
        # 落とした台帳は review_sheet.py import で取り込む）。置き場所は名前が _ で始まるフォルダ（作り直しで消さず、--check で比べず、
        # Pages に出さない）。全シート集計（tools/review_summary.py）は、取り込んだ台帳があり、集計が台帳と合っていないときだけ作り直す
        import review_sheet
        import review_summary
        tg = review_sheet.targets(catalog, made)
        doc_of = lambda name: next((x for r, x in srcs.items() if r.endswith(name) and isinstance(x, dict)), None)   # noqa: E731
        folder_of = lambda d: out / DP.join(place(d), DP.REVIEW, DP.REVIEW_TEMPLATE)   # noqa: E731  文書のフォルダの下の雛形
        for d in catalog.get("documents") or []:   # 作らない文書の、中身の無い雛形は残さない
            if tailor.excluded(d):
                review_sheet.drop_blank(folder_of(d), [str(d["id"])])
                for x in (folder_of(d), folder_of(d).parent, folder_of(d).parent.parent):
                    if x.is_dir() and x != out and not any(x.iterdir()):
                        x.rmdir()
        ppl = review_sheet.people_list(doc_of("stakeholders.yaml"), doc_of("/plan.yaml"))
        sides = review_sheet.people_sides(doc_of("stakeholders.yaml"), doc_of("/plan.yaml"))
        allp = [p for d in tg for p in review_sheet.ensure(folder_of(d), [d], ppl, lists, today, sides)[0]]
        summary_dir = out / place(review_doc) / DP.SUMMARY
        if tg and not (summary_dir / "README.md").exists():
            summary_dir.mkdir(parents=True, exist_ok=True)
            (summary_dir / "README.md").write_text(review_sheet.README, encoding="utf-8")
        review_summary.refresh(out, summary_dir / review_sheet.SUMMARY_FILE, review_sheet.targets(catalog), today, root=root)
        made[review_doc["id"]] = [x.relative_to(out).as_posix() for x in allp]
    dl_rows = page_rows = []
    if builtin is not None:
        all_rels = sorted({r for rs in rels_of.values() for r in rs})
        ver, _, _ = doc_version(root, builtin, all_rels)
        name = f"{file_stem(builtin, ver)}.xlsx"
        made[builtin["id"]] = [name]
        dl_rows = deliverable_rows(root, catalog, made, rels_of, today)
        page_rows = deliverable_rows(root, catalog, made, rels_of, today, pages=True)
        _, st_x, _ = doc_version(root, builtin, all_rels)
        x_revs = REV.rows(root, builtin["id"], tag_prefix(builtin), all_rels, (ver, st_x), today, PEOPLE.byname, rev_recs)
        render_forms.REVISIONS, render_forms.BYLINE = REV.table_rows(x_revs), REV.byline(x_revs, PEOPLE)
        warnings += [f"{builtin['id']}: {w}" for w in deliverables_xlsx(dl_rows, catalog, builtin, out / name, today, lists)]
        render_forms.REVISIONS, render_forms.BYLINE = None, []
        written.insert(0, (builtin, [name]))
    if onboarding_doc is not None and onboarding_doc.get("status") != "廃止" and not tailor.excluded(onboarding_doc):
        import onboarding as OB_
        d = onboarding_doc
        name = f"{DP.join(place(d), file_stem(d, ''))}.html"
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        doc_of_rel: dict[str, list[str]] = {}
        for did, rs in rels_of.items():
            for r in rs:
                doc_of_rel.setdefault(r, []).append(did)
        ob_srcs = {**srcs, **OB_.extra_sources(root)}
        rels_of[d["id"]] = sorted(r for r in ob_srcs if not r.startswith(OB_.RUNS))
        try:   # 案件概要が作れなくても他の文書は作り、作れない理由をエラーに残す（独立レビュー rev83 の指摘 4）
            here = posixpath.dirname(name) or "."
            LINKS.start(name)
            m_ = OB_.model(ob_srcs, catalog, project, today, made=made, doc_of_rel=doc_of_rel, public=tailor.published(d))
            fig_ = OB_.default_figure(ob_srcs, today)
            body_, toc_ = OB_.body_html(m_, figure=lambda kind, **kw: link_doc_numbers(fig_(kind, **kw)), map_figure=map_figure_html(name),
                                        href=lambda did: posixpath.relpath(DOC_HTML[did], here) if did in DOC_HTML else None)
            about_ = about_html(d)
            up_ = "../" * (len(pathlib.PurePosixPath(name).parts) - 1)
            nav_ = (f'<nav class="toc" aria-label="目次"><p class="doc">{esc(d["id"])}</p>'
                    f'{toc_html(([(1, "", "この文書について", "about")] if about_ else []) + toc_)}'
                    + (f'<p class="back"><a href="{up_}index.html">成果物一覧へ</a></p></nav>' if on_pages(d) else   # Pages に _trace.html は載らない
                       f'<p class="back"><a href="{up_}_trace.html">原本との対応（社内向け）へ</a></p></nav>'))
            hits_ = estimate.public_hits(root, about_ + body_) if tailor.published(d) else []
            if hits_:   # 最初に決めた一覧（decide_public）を通ったのに、作った本文に単金・見積がある。載せず、エラーで止める
                block_public(d, f"本文に単金・見積の数がある（{'・'.join(list(dict.fromkeys(hits_))[:4])}）")
                name = posixpath.join(posixpath.dirname(name), "_" + posixpath.basename(name))
                errors.append(f"{d['id']}: 公開に出す版の本文に単金・見積がある（最初の確かめと食い違う）。{name} に作り、公開に載せない")
            pages[name] = page(f'{d["id"]} {d["name"]}', f'<h1>{esc(d["name"])}</h1><p class="lead">{esc(project.get("name", ""))}</p>'
                               + about_ + body_, nav_, name)
        except Exception as ex:   # noqa: BLE001  原本の書き方の揺れで落ちた。--check と CI は errors で止まる
            errors.append(f"{d['id']}: 案件概要を作れなかった（{type(ex).__name__}: {ex}）")
            pages.pop(name, None)
        else:
            made[d["id"]] = [name]
            written.append((d, [name]))
    # 章の原本に加え、文書ごとの元（each の 1 件 1 ファイルの文書だけが使う原本。例 移行ツール詳細設計書の migration-tools.yaml）も入っている数に
    live = {d["id"] for d in catalog.get("documents") or [] if d.get("status") != "廃止"}
    orphans = sorted(set(srcs) - {r for rs in parts.values() for r in rs} - {r for did, rs in rels_of.items() if did in live for r in rs})
    LINKS.start("index.html")

    def doc_link(d: dict, files: list[str]) -> str:
        h = next((f for f in files if f.endswith(".html")), files[0] if files else "")
        return f'<a href="{esc(h)}">{esc(d["name"])}</a>' if h else esc(d["name"])
    rev = "".join(
        f'<tbody class="rec"><tr><td class="c-mid" data-label="文書">{doc_link(d, fs)}</td><td class="c-text" data-label="章">{esc(b)}</td>'
        '<td class="c-mid" data-label="元の YAML">'
        + ("<br>".join(src_link(root, r) + ("（meta なし）" if r in no_meta else "") for r in rels) or NIL) + "</td></tr></tbody>"
        for d, b, rels, fs in rows)
    # 入口（人が読む面）には原本の YAML を出さない（オーナー 2026-12-19）。逆向きの目次・どの文書にも入っていない YAML・警告は
    # 社内向けの _trace.html に分ける（成果物一覧には載せない。名前が _ で始まるので Pages には出さない。tools/build_pages.py が除く）
    idx = (f'<h1>成果物一覧</h1><p class="lead">{esc(project.get("name", ""))}</p>'
           f'<p class="meta">更新日: {today}。ファイル名は {{成果物 ID}}_{{名前}}（版は表紙とこの一覧に出す）。'
           '公的な様式に流し込んだ文書の出典と加工した旨は、各ファイルの末尾（Excel は「出典と生成」のシート）にある。</p>'
           + internal_pages_html([(d, fs) for d, fs in written if open_internal(d)])
           + (deliverables_html(page_rows, catalog) if page_rows else "")
           + (map_section_html() if dl_rows else "")
           + (revisions_html(x_revs) if builtin is not None else ""))
    pages["index.html"] = page("成果物一覧", idx)
    trace = (f'<h1>原本との対応（社内向け）</h1><p class="lead">{esc(project.get("name", ""))}</p>'
             f'<p class="meta">原本の日付: {today}・目録: <code>{CATALOG}</code>（案件の様式: <code>{render_forms.LOCAL_CATALOG}</code>・'
             '選択肢: <code>docs/lists.yaml</code>）。文書は原本の YAML から生成している。直すときは原本を直して '
             '<code>uv run python tools/render.py</code> で作り直す。この頁は作る側の確認用で、発注元には見せない（成果物一覧に載せない）。</p>'
             + '<h2 id="reverse">逆向きの目次（文書 → 章 → 元の YAML）</h2>'
           '<div class="table-wrap" tabindex="0" role="region" aria-label="逆向きの目次"><table class="rt"><thead><tr>'
           '<th class="c-mid" scope="col">文書</th><th class="c-text" scope="col">章</th><th class="c-mid" scope="col">元の YAML</th></tr></thead>'
           f"{rev}</table></div>"
           '<h2 id="orphans">どの文書にも入っていない YAML</h2>'
           + ("<ul>" + "".join(f"<li>{src_link(root, o)}</li>" for o in orphans) + "</ul>" if orphans else "<p>無い</p>")
           + '<h2 id="internal">社内向けの文書（成果物一覧と Pages に出さない）</h2>'
           + ("<ul>" + "".join(f'<li>{esc(d["id"])} {doc_link(d, fs)}</li>' for d, fs in written if internal_doc(d)) + "</ul>"
              if any(internal_doc(d) for d, _ in written) else "<p>無い</p>")
           + '<h2 id="warnings">様式との食い違い（警告）</h2>'
           + ("<ul>" + "".join(f"<li>{esc(w)}</li>" for w in warnings) + "</ul>" if warnings else "<p>無い</p>"))
    pages[TRACE] = page("原本との対応（社内向け）", trace)
    links = resolve_links(pages, [n for n in pages if n not in ("index.html", TRACE)] + ["index.html", TRACE])
    for name, text in pages.items():   # 客先向けの頁は版の略号（req/v1 等）をフェーズゲートの呼び名にする
        (out / name).write_text(text if name == TRACE else REV.gate_words(text), encoding="utf-8")
    mark_internal_files(out, written, tailor.fictional_names(root))
    write_pages_internal(out, written)
    keep = {"index.html", TRACE, "assets/doc.css", "assets/doc.js", *internal_files, *(f for _, fs in written for f in fs)}
    gone, kept = split_others(root, out, keep, catalog)   # 目録から消えた文書・置き場所の変わった古い生成物は消す。道具が作ったと分からない物は残して知らせる
    for x in gone:
        (out / x).unlink()
    for sub in sorted((x for x in out.rglob("*") if x.is_dir() and not internal_dir(out, x / "_")), key=lambda x: len(x.parts), reverse=True):
        if not any(sub.iterdir()):
            sub.rmdir()
    if internal_inq:   # 客先向けの生成物と、公開に出す案件概要には内部の問合せの ID も出さない（名前が _ で始まる社内用は除く）
        hidden = INQ.numbers_of(internal_inq)
        for p in generated_files(out):   # 人が置いた物は書き換えない（出ていれば spec_check の Q5 が止める）
            rel = p.relative_to(out).as_posix()
            if rel in keep and not any(x.startswith("_") for x in p.relative_to(out).parts):
                INQ.hide_in_file(p, hidden)
    if base_stamp:   # 人が直して返す文書に、作った時の原本の指紋を書く（取り込みで、今の原本と比べる。tools/import_base.py。backlog 185）
        names = [rel for rel in srcs if rel.endswith("stakeholders.yaml")]   # 人の呼び名は全部の文書に出る
        for d, fs in written:
            if d.get("builtin"):
                continue
            base = IB.item_base(root, [*rels_of.get(d["id"], []), *names])
            for f in fs:
                if (out / f).suffix in (".xlsx", ".html", ".docx") and (out / f).exists():   # pptx はスライドの生成器が書く
                    IB.write_stamp(out / f, base)
        if out.resolve() == (root / OUT).resolve():
            MF.write(root, out, keep)   # 中身を書き終えた後に、作った物の記録を書く
    moved = clear_old(root, out)
    # 記載事項の一覧を丸ごと別の文書に受け持たせた対応表（例: 非機能要求グレード → DOC-R11-IPA）は、その文書が作られていること
    for did, mp in slide_maps.items():
        if not made.get(did):
            continue
        m_ = yaml.safe_load(mp.read_text(encoding="utf-8")) or {}
        ids = {str(x.get("id")) for x in catalog.get("documents") or []}
        skipped = {str(x.get("id")) for x in catalog.get("documents") or [] if tailor.excluded(x)}
        for c in m_.get("checklists") or []:
            if not c.get("owner"):
                continue
            if c["owner"] not in ids:
                errors.append(f"{did}: 記載事項の一覧 {c['file']} の受け持ち {c['owner']} が目録に無い")
            elif rels_of.get(c["owner"]) and not made.get(c["owner"]) and c["owner"] not in skipped:   # 原本はあるのに作れていない（元の YAML がまだ無い「未着手」は対象外）
                errors.append(f"{did}: 記載事項の一覧 {c['file']} の受け持ち {c['owner']} が作られていない")
    return {"documents": [(d["id"], fs) for d, fs in written], "sources": rels_of, "no_meta": sorted(no_meta), "orphans": orphans,
            "errors": errors, "jobs": 1 if fell else jobs, "jobs_began": jobs, "slides": slide_plan, "slide_results": slide_res, "slide_revisions": slide_revs, "slide_byline": slide_by, "catalog": catalog,
            "warnings": warnings, "forms": forms, "deliverables": dl_rows, "moved": moved, "figures": figs, "links": links,
            "keep": keep, "gone": sorted([*gone, *dropped]), "kept": kept,
            "map_backward": [(MAP["docs"][e["from"]]["name"], MAP["docs"][e["to"]]["name"]) for e in doc_map.backward(MAP)],
            "map_hidden": len(DMG.undrawn(map_plan())) if MAP.get("order") else 0,
            "map_shape": map_shape() if MAP.get("order") else ""}


def map_shape() -> str:
    """関連の図の形と字の大きさ（render の最後に出す 1 行。文書を足して読みにくくなったことに気づけるように）。"""
    p = map_plan()
    pt = min(x["lay"]["scale"] for x in [p, *p["details"].values()]) * DMG.FONT
    n = len(p["m"]["order"])
    head = f"全体図と分野ごとの図 {len(p['details'])} 枚（文書の箱 {n}）" if p["bundle"] else f"1 枚（文書の箱 {n}" + (f"・ほかの箱に含めた文書 {len(p['folded'])}" if p["folded"] else "") + "）"
    return head + f"・1366×768 の画面での字 {pt:.1f}px" + (f"（下限 {DMG.WEB_MIN:g}px を割る。目録の map: false と map_with で近い文書を 1 つの箱に含める）" if pt < DMG.WEB_MIN - 0.005 else "")


def jdate(date: str) -> str:
    try:
        d = dt.datetime.strptime(date, "%Y-%m-%d")
        return f"{d.year}年{d.month}月{d.day}日"
    except ValueError:
        return date


def norm(text: str) -> str:
    """--check で比べない部分（版数・承認のタグ・承認による状態の変化・日付）を消す。タグを打った直後に作り直しを求めないため。"""
    import re as _re
    text = VER_RE.sub("", text)
    text = _re.sub(r"(?:req|spec)/v[\w.]+", "", text)
    text = _re.sub(r"承認済|作成中", "", text)
    # 改版履歴: 承認前の版「v2案」はタグを打つと「v2」になり、承認した版の行にはコミットの数〔原本の変更 N 件〕が付く（比べない）
    text = _re.sub(r"(?<![\w.])v(\d+)案", r"v\1", text)
    text = REV.GIT_NOTE.sub("", text)
    # 原本へのリンクは比べない。ブランチ名は「req/2026-12-19-…」のように / を含み、CI は切り離した HEAD で作り、
    # remote の無い写しではリンク自体が付かない。リンクの文字（原本のパス）だけ比べる
    text = _re.sub(r'<a href="https://github\.com/[^"]*/blob/[^"]*">(.*?)</a>', r"\1", text)
    # 作った日で変わる所（案件概要の次のマイルストーン・大日程の今日の線）は比べない。印は tools/onboarding.py の DATED_*
    import onboarding as _ob
    text = _re.sub(_re.escape(_ob.DATED_OPEN) + r".*?" + _re.escape(_ob.DATED_CLOSE), "", text, flags=_re.S)
    return _re.sub(r"\d{4}-\d{2}-\d{2}", "", text)


GONE_HEAD = "原本に無い（古い）: "


def kept_lines(root: pathlib.Path, out: pathlib.Path, kept: list[str]) -> list[str]:
    """残した物の知らせ（前の置き場所に残る物も含む）。止めない。"""
    base = out.relative_to(root).as_posix() if out.is_relative_to(root) else out.as_posix()
    names = [f"{base}/{x}" for x in kept]
    if out.resolve() == (root / OUT).resolve():
        names += [(d / x).relative_to(root).as_posix() for d in old_outs(root) for x in split_others(root, d, ())[1]]
    return MF.listing(f"警告: {MF.KEPT_HEAD}", names,
                      f"（要らなければ人が消す。道具が作った物の一覧がある案件では、ここに挙げた物は Pages に出ない。生成物を手で直した物は {OUT}/{DP.INCOMING}/ に置いて取り込む）")


def left_lines(out: pathlib.Path, catalog: dict, told) -> list[str]:
    """前の構成のフォルダに残る、移さないファイルの知らせ。先に別の知らせに出した物（told）は重ねない。止めない。"""
    return MF.listing(f"警告: {DP.LEFTOVERS_HEAD}", [f"{OUT}/{x}" for x in DP.leftovers(out, catalog) if x not in told])


def check(root: pathlib.Path, out: pathlib.Path, kept: list[str] | None = None) -> list[str]:
    """out の生成物が、いま作り直したものと同じか。版（タグで変わる）と原本の日付は比べない。違うものの一覧。
    kept を渡すと、道具が作った物ではないファイル（人が置いた物。違いに数えない）を足す。"""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        fresh = pathlib.Path(tmp)
        res = render(root, fresh, slides="plan")
        if not out.exists():   # まだ 1 度も作っていない（作ったばかりの案件）。チームの最後の段で作ってコミットする
            return []
        if out.resolve() == (root / OUT).resolve():
            why = DP.pending(out, res["catalog"])
            if why:
                return [why]
        if kept is not None:
            kept += split_others(root, out, res["keep"], res["catalog"])[1]
            if n := MF.outdated(root, out, res["keep"]):   # 止めない（記録が無くても、消さない側に倒れるだけ）
                print(f"  警告: 作った物の記録（{MF.RECORD}）が成果物と合わない（{n} 件）。render.py を回した後の {MF.RECORD} を、成果物と同じコミットに入れる")
        # フォルダの下まで、deliverables/ からの相対パスで突き合わせる（共通の CSS・JS も比べる）
        want = {p.relative_to(fresh).as_posix(): p for p in generated_files(fresh)}
        have = {p.relative_to(out).as_posix(): p for p in generated_files(out) if p.suffix != ".pptx"}
        diffs = [f"無い: {n}" for n in sorted(set(want) - set(have))] + \
                [f"{GONE_HEAD}{n}" for n in split_others(root, out, res["keep"], res["catalog"])[0]]   # 人が置いた物は数えない（main が知らせる）
        diffs += [f"作れない: {e}" for e in res["errors"]]
        # スライドはバイトで比べられないので、作った時の原本の指紋（pptx の文書のプロパティ）を今の原本と比べる
        for did, name, mp, variant in res["slides"]:
            if not (out / name).exists():
                diffs.append(f"無い: {name}")
                continue
            for why in slides_lib().stale_reasons(root, out / name, mp, revisions=res["slide_revisions"].get(did), variant=variant,
                                                  catalog=res["catalog"], byline=res["slide_byline"].get(did)):
                diffs.append(f"古い: {name}（{why}）")
        for n in sorted(set(want) & set(have)):
            if norm(render_forms.text_of_file(want[n])) != norm(render_forms.text_of_file(have[n])):
                diffs.append(f"中身が違う: {n}")
        old = [x for d in old_outs(root) for x in split_others(root, d, ())[0]]
        if old and out.resolve() == (root / OUT).resolve():
            diffs.append(f"前の置き場所に生成物が残っている（{OLD_OUTS[0]}/ の {len(old)} 件。render.py を回すと消える）")
    return diffs


def jobs_line(res: dict) -> str:
    """何本で作ったか。途中で 1 本に切り替えた回は、始めの本数ではなく、作り終えた形を先に書く。"""
    again = f"{res['jobs_began']} 本で始め、途中から 1 本でやり直した。" if res["jobs"] != res["jobs_began"] else ""
    return f"  作った本数: {res['jobs']} 本（{again}並べる本数は {book_pool.ENV}=数 で決められる。1 なら並べない）"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--out", default=None)
    ap.add_argument("--check", action="store_true", help="作り直さず、deliverables/ が原本と合っているかだけ見る")
    ap.add_argument("--office-fit", choices=["auto", "off"], default="off",
                    help="スライド: auto は Windows の PowerPoint（本物の Office）があれば起動して実際の高さを測り、表が帯に重なれば作り直す。"
                         "既定は off。auto は人が指定したときだけ")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    out = pathlib.Path(a.out) if a.out else root / OUT
    if a.check:
        if not out.exists():
            print(f"render --check: {OUT}/ がまだ無い（各チームの最後の段で render.py を回してコミットする）。照合しない")
            return 0
        gap = DP.legend_gap()
        if gap:
            print(f"render --check: {gap}")
            return 1
        kept: list[str] = []
        diffs = check(root, out, kept)
        cat = render_forms.load_catalog(root)[0]
        for x in kept_lines(root, out, kept) + left_lines(out, cat, {*kept, *(d.removeprefix(GONE_HEAD) for d in diffs)}):   # 知らせるだけ（失敗にはしない）
            print(x)
        for x in DP.undecided(cat):   # 案件が足した設計・テストの文書に段の項目が無い（独立レビュー 9）
            print(f"  警告: {x}")
        if diffs:
            print(f"render --check: {out.relative_to(root) if out.is_relative_to(root) else out} が原本と合わない（{len(diffs)} 件）。"
                  "`uv run python tools/render.py --office-fit off` で作り直してコミットする")
            for x in diffs:
                print(f"  - {x}")
            return 1
        print("render --check: 生成物は原本と合っている")
        return 0
    try:
        res = render(root, out, office_fit=a.office_fit)
    except DP.MigrationError as e:
        print(f"成果物の置き場所の移し替えで止まった: {e}")   # 「render: 」で始めない（同期が書けたと見なさないように）
        return 1
    n = sum(len(fs) for _, fs in res["documents"])
    print(f"render: {out.relative_to(root) if out.is_relative_to(root) else out}/ に {len(res['documents'])} 文書（{n} ファイル）と成果物一覧（index.html）を書いた"
          f"・meta なし {len(res['no_meta'])} 件・どの文書にも入らない YAML {len(res['orphans'])} 件・様式との食い違い {len(res['warnings'])} 件")
    print(jobs_line(res))
    print("  図: " + "・".join(f"{k} {v} 枚" for k, v in res["figures"].items() if v)
          + f"・ID のリンク 同じ頁 {res['links']['same']}・他の頁 {res['links']['other']}・定義が無く外した {res['links']['dropped']}")
    # 関連の図に線を引かないつながり（表と位置づけの文には出る）。後ろ向きは目録の phase の誤りの印（親の決定 104）
    back = res.get("map_backward") or []
    print(f"  関連の図: 線にしないつながり {res.get('map_hidden', 0)} 件・うち後ろ向き {len(back)} 件"
          + (f"（目録の phase を作る工程に直す: {'・'.join(f'{a} → {b}' for a, b in back)}）" if back else "") + (f"・{res['map_shape']}" if res.get("map_shape") else ""))
    for k, v in res["forms"].items():
        print(f"  {k}: " + "・".join(f"{a} {b}" for a, b in v.items()))
    for w in res["warnings"]:
        print(f"  警告: {w}")
    base = out.relative_to(root).as_posix() if out.is_relative_to(root) else out.as_posix()
    for x in MF.listing(MF.GONE_HEAD, [*(f"{base}/{x}" for x in res["gone"]), *res["moved"]]) \
            + kept_lines(root, out, res["kept"]) + left_lines(out, res["catalog"], res["kept"]):
        print(x)
    for w in DP.undecided(res["catalog"]):
        print(f"  警告: {w}")
    if res["moved"]:
        print(f"  前の置き場所の生成物 {len(res['moved'])} 件を消した（{OUT}/ に移した。git add -A {OLD_OUTS[0]} {OUT} で記録する）")
    for did, r_ in res["slide_results"].items():
        if r_.get("kept"):
            print(f"  スライド {did}: 原本と生成器が作った時のままなので作り直さなかった")
        elif r_.get("kept_old"):
            for w_ in r_["warnings"]:
                print(f"  警告: スライド {did}: {w_['text']}")
        else:
            cov = "・".join(f"{f} 残り {len(v['missing'])}" if not v.get("owner") else f"{f} 受け持ち {v['owner']}" for f, v in r_["coverage"].items())
            print(f"  スライド {did}: {r_['slides']} 枚・崩れ {len(r_['issues'])} 件・PowerPoint で測った {'はい' if r_['fit'].get('office') else 'いいえ'}"
                  + (f"・網羅 {cov}" if cov else "") + f"・上部の文の無い枚 {len(r_['points']['empty'])}")
            for b in r_["points"]["bad"]:
                print(f"    警告: 上部の文（--check で止まる） {b}")
            for w_ in [x for x in r_.get("warnings") or [] if str(x.get("kind")).startswith("画面の写し")]:
                print(f"    {'' if w_['kind'].endswith('大きさ') else '警告: '}{w_['text']}")
    for e in res["errors"]:
        print(f"  エラー: {e}")
    return 1 if res["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
