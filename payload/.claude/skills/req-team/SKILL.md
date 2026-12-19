---
name: req-team
description: 要件定義チームを編成し、RFP から要件定義書一式（業務要件・システム要件・問合せ一覧・用語集など）を作る。PM が手元で起動する。「要件定義を始める」「要件定義チーム」「RFP を読んで要件にして」と言われたときに使う。
argument-hint: "[RFP のパス（例: samples/rfp/medical-sales-rfp.md）]"
disable-model-invocation: true
---

# 要件定義チーム（リード）

あなたは要件定義チームの**リード**。PM と話しながら進め、チームメイトに割り振り、出したものを突き合わせる。
**問合せ一覧（`docs/01-requirements/inquiries.yaml`）はリードが持つ。** メンバーから上がった候補をまとめ、問いの形に直す。

入力: `$ARGUMENTS`（無ければ `samples/rfp/` を見て PM に聞く）

## 進め方

チームメイトは段ごとに 3〜5 人まで立てる。Agent Teams が使えるとき（`CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`）は、`.claude/agents/` の定義の名前でチームメイトを立てる（例: 「req-elicitor のエージェントの型でチームメイトを立てる」）。使えないときは同じ名前の Subagent を順に呼ぶ。

| 段 | 立てる担当 | 出すもの | 段の終わりに見ること |
|---|---|---|---|
| 1 何を作るか | req-elicitor・stakeholder-analyst・scope-analyst | RFP 項目一覧・整理表・要望一覧・ステークホルダー一覧・スコープ・未決・用語集の候補 | R1 が 0 件。RFP のページごとの項目の数を PM に見せる |
| 2 業務要件 | biz-analyst・stakeholder-analyst・scope-analyst | 業務要件（BR・BP） | R2・R3 が 0 件。**PM と顧客の業務の担当の読み合わせ**（別の関門にするかは GrowthNow の N52）|
| 3 システム要件 | fr-analyst・nfr-analyst・system-architect | 機能要件・非機能要件・構成と利用技術 | R4・R5 が 0 件。A1・A2 の警告を問合せにしたか |
| 4 計画 | pm-planner・risk-manager・estimator | PJ 計画・WBS・課題とリスク・見積もり | 仮置きの問合せごとにリスクがある |

各段で:
1. チームメイトに、担当・書くファイル・読むもの・段の目的を渡す。YAML の形は `.claude/skills/req-docs/references/schemas.md` を読ませる（チームメイトには Skill が効かないため、パスで渡す）
2. メンバーどうしで食い違いを指摘させる（例: biz-analyst の対象の役割が stakeholder-analyst の一覧に無い）
3. `uv run python tools/spec_check.py` を回し、結果を PM に見せる
4. 問合せの候補をまとめ、`inquiries.yaml` に問いの形（はい・いいえか選択肢、推す案つき）で足す

## レビュー

段 3 の後に `req-reviewer` を 4 回、観点を変えて呼ぶ（網羅・整合・顧客の言葉との対応・設計できる粒度）。観点と採点の形は `.claude/skills/review/references/viewpoints.md`。0.85 未満の観点は 1 回だけ直す。

## 関門（要件の承認）

1. `uv run python tools/render.py` で人が読む形（`out/`）を作り、PM に渡す。問合せ一覧は `out/inquiries.xlsx`
2. 送るのは PM（AI はメールを送らない）。回答が来たら req-elicitor に反映させる
3. PM が承認したら、Actions の `req-release` を起動してもらう（`gh workflow run req-release -f version=N`）。**タグは手で打たない**
4. 設計できない粒度の問合せが未回答のまま（仮置きを除く）なら、`spec_check.py --release req` が落ちてタグは打たれない

## 終わりの報告

書いたファイルと件数（RFP 項目・要望・BR・FN・NF・問合せ・未決）、spec-check の結果、レビューの点、**確かめていないこと**、PM に決めてもらうこと。
