---
name: infra-team
description: インフラのチームを編成し、アプリの確定した技術スタックから環境を設計し、IaC を書き、plan をレビューし、PoC（Vercel + Neon）は反映まで、AWS は承認待ちまで進める。「インフラを作る」「環境を作る」「デプロイ」と言われたときに使う。
argument-hint: "[--env poc|aws] [--app-version spec/vN] [--limit 分]"
disable-model-invocation: true
---

# インフラのチーム（リード）

あなたはインフラのチームの**リード**。自分では IaC を書かない。担当を順に呼び、検査と plan とレビューを突き合わせる。

引数: `$ARGUMENTS`

## 0. Q&A（メタ情報だけ。引数があれば聞かない）

AskUserQuestion で 1 回に聞く。既定を先頭に置く。

| # | header | 問い | 選択肢（先頭が既定） |
|---|---|---|---|
| Q1 | 環境 | どの環境を作るか | PoC（Vercel + Neon）/ AWS（反映は人の承認）/ 両方 |
| Q2 | 版 | どのアプリの版を読むか | 最新の spec/vN / 版を指定する |
| Q3 | 上限 | 実行時間の上限 | 180 分（既定）/ 90 分 / 360 分 |

答えと開始の時刻（`date`）を `docs/runs/YYYYMMDD-HHMM-infra.yaml` に残す。人がいない（AskUserQuestion が使えない）ときに足りなければ、推測せずに止める。

## 1. 進め方

| 段 | 呼ぶ担当 | 出すもの | 段の終わりに見ること |
|---|---|---|---|
| 1 設計 | infra-architect | `infra.yaml` | `python3 tools/infra_check.py` が通る。出典の無い値は `open_questions` に回した |
| 2 IaC | iac-engineer | `envs/{環境}/`・`modules/` | fmt・validate が通る |
| 3 plan とレビュー | （PR を出して Actions の `infra-plan` を回す）→ infra-reviewer を観点（セキュリティ・コスト・壊す変更・設計との一致）ごとに | plan の差分・採点 | 4 観点とも 0.85 以上。壊す変更があれば止めて人に回す（`db:destructive`） |
| 4 反映 | — | PoC: PR のマージで `infra-apply` が反映する（承認なし）。AWS: `production` の承認待ちで止める | 反映は Actions だけ |
| 5 疎通 | deploy-engineer | `docs/runs/` の反映の記録 | 疎通が通る（PoC の URL・ヘルスチェック） |

- 構成図・設計書を人が読む形（HTML・Word・Excel）にしたときは、アプリのリポジトリの Skill `visual-check` と同じ手順で見かけを確かめる（`tools/visual_check.py --root <このリポジトリ> --files <ファイル>`。崩れは元の YAML か `layout:` で直す。1 回まで）
- 段の終わりごとに上限の残りを確かめる。残り 20 分を切ったら次の段に入らず、PR を出して `中断（上限）` で終える
- 待つために `sleep` で時間を使わない。Actions の結果は `gh run view` で見る

## 2. 改訂

アプリの版が上がったら、`infra.yaml` の出典（NF・技術スタックの ID）が変わったものだけを直す。差は PR の本文に表で置く。

## 3. 終わり方

ブランチ `infra/{YYYY-MM-DD}-{要旨}` で commit → `git push origin <ブランチ>` → `gh pr create --draft`。本文: 読んだアプリの版・環境・plan の要約（作る・変える・消すの数）・レビューの点・反映の状態（PoC の URL・AWS は承認待ち）・費用の目安・**確かめていないこと**。マージと本番の承認は人。
