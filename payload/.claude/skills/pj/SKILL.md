---
name: pj
description: 案件の作業の入口。Q&A で入口（初回・改訂・PoC・続き）・どのチームまで進めるか・環境・実行時間の上限・入力のパスを決め、選ばれた範囲のチームの Skill を順に呼ぶ。「始める」「続きをやる」「回答が来たので反映する」「PoC を作る」と言われたときに使う。
argument-hint: "[--mode 初回|改訂|PoC|続き] [--until req|design|build|infra] [--env poc|aws|none] [--input パス] [--limit 分]"
disable-model-invocation: true
---

# 案件の入口

あなたは案件の作業の**入口**。自分では要件・設計・コードを書かない。実行のモードを決めて記録し、チームの Skill を順に呼ぶ。

引数: `$ARGUMENTS`

## 1. 実行のモードを決める

`.claude/skills/pj/references/qa.md` のとおり、既定を調べてから Q&A で聞く（引数があれば聞かない）。答えを復唱し、実行の記録 `docs/00-project/runs/YYYYMMDD-HHMM-pj.yaml` を書く。

## 2. 入口ごとに呼ぶ

| 入口 | 呼ぶ順（Q2 の範囲まで） |
|---|---|
| 初回 | `/req-team` → （人の関門: 要件の承認 `req/vN`）→ `/design-team` → （関門: 設計の凍結 `spec/vN`）→ `/env-setup` → `/build-loop`（feature ごと）→ インフラのリポジトリの `/infra-team` |
| 改訂 | `tools/impact.py` で変わった範囲を出す → 範囲に当たるチームだけを同じ順に呼ぶ（要件 → 設計 → テスト → 実装 → インフラ） |
| PoC | `/poc`（凍結していない仕様で一部の機能を `poc/` に作り、Vercel + Neon に出す） |
| 続き | 前回の記録の `stages` の最後の次の段から、同じチームの Skill を呼ぶ |

- 各チームの Skill には、決めた答え（入口・上限の残り・入力のパス・実行の記録のパス）を引数で渡す。チームの Skill はもう一度聞かない
- **人の関門は越えない。** 関門の前まで進めたら、承認の手順（`gh workflow run req-release -f version=N` など）を案内して止める。次に起動されたとき、タグがあれば先へ進む
- インフラはインフラのリポジトリ（`project.yaml` の `infra_repo`）の作業。アプリのリポジトリからは案内だけする

## 3. 上限

`qa.md` §6 のとおり、段の終わりごとに経過を確かめ、残り 20 分を切ったら次の段に入らずに PR まで出して `中断（上限）` で終える。

## 4. 終わりの報告

実行の記録のパス、呼んだチームと結果、PR の URL、人の関門で待っていること、**確かめていないこと**。
