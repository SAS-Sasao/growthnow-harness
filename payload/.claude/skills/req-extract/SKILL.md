---
name: req-extract
description: RFP・議事録・チケット・チャットを読み、RFP 項目一覧と入力の整理表にする手順。req-elicitor が使う。
---

# 入力の取り込みと整理

## 入力の場所

入力のパス（RFP・議事録・問合せの回答の Excel など）は `/pj` の Q&A（Q4）で受け取り、実行の記録（`docs/00-project/runs/`）に残っている。無ければリードに聞く。
要件定義の途中や PR のマージの後に届いた議事録・問合せの回答は、ここではなく `/doc-import`（`deliverables/_incoming/minutes/`・`inquiries/` に置く。`tools/intake.py`）で取り込む。分け方（回答・要望・決定・課題）と入力の整理の書き方はここと同じ

## 読み方

| 入力 | 読み方 |
|---|---|
| 手元の RFP（MD・PDF・Word・Excel・PowerPoint） | Read。Office のファイルは Plugin `document-skills` があれば使う |
| SharePoint・OneDrive・Teams | claude.ai の Microsoft 365 のコネクタ（Claude Code に claude.ai のアカウントでログインしているときだけ。読むだけ） |
| Backlog・Jira・Slack | `.mcp.json` の MCP（読むだけ。案件で設定してから） |

原文はリポジトリに置かない（GrowthNow の D-17）。出典には、ファイル・ページ（節）・取得日時だけを残す。

## RFP を 1 項目ずつに分ける

1. 節ごとに、要求・制約・前提・提出物・評価の基準を 1 文ずつ `RFP-NNN` にする。表は 1 行を 1 項目にする
2. 文は言い換えずに写す（言い換えは要望一覧で行う）
3. 全項目に行き先を付ける: 要望（`RQ`）・問合せ（`INQ`）・対象外（理由）
4. **誰が何をするかが書いてある文は、担当と手段も項目に写す**: `who`（RFP に書かれた言葉のまま。例「営業事務」「医療機関」「倉庫管理のシステム」）と `means`（電話・FAX・画面・自動・紙 等、書いてあれば）。業務フローの「誰が」は、まずここから取る（biz-analyst が flow の `actor` にする）
5. 最後に、節ごとの項目の数を数えて返す（人が読み落としを見るため）

## 議事録・チケット・チャットを整理する

1. 同じ話をまとめる
2. 種類に分ける: 要望・課題・決定・質問・前提（`docs/01-requirements/00-input/intake.yaml`）。発注元が決めたことは、リードに決定（`DC-NNN`）の候補として返す
3. 出典（システム・ID・URL・取得日時）を付ける
4. 言い方の割れと決まっていないことを分ける。決まっていないことは scope-analyst の未決へ、発注元に聞くことは問合せの候補へ
5. 個人の名前は hooks（H13）が伏せている。伏せ字のまま扱う

## 用語

発注元の言葉を `docs/01-requirements/shared/glossary.yaml` に当てる。無い言葉・言い方が割れる言葉は、出典を付けて `status: 候補` で足す。確定するのは人。
