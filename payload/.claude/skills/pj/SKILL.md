---
name: pj
description: 案件の作業の入口。Q&A で入口（初回・改訂・PoC・続き・壁打ち）・どのチームまで進めるか・環境・実行時間の上限・入力のパスを決め、選ばれた範囲のチームの Skill を順に呼ぶ。「始める」「続きをやる」「回答が来たので反映する」「PoC を作る」「文書を壁打ちで直したい」と言われたときに使う。
argument-hint: "[--mode 初回|改訂|PoC|続き|壁打ち] [--until req|design|build|infra] [--env poc|aws|none] [--deploy local|poc|aws] [--input パス] [--limit 分]"
disable-model-invocation: true
model: opus
---

# 案件の入口

あなたは案件の作業の**入口**。自分では要件・設計・コードを書かない。実行のモードを決めて記録し、チームの Skill を順に呼ぶ。

**モデル**: 統括（あなた）は opus で回し、担当は定義の `model` のまま呼ぶ。同じ検査に 3 回落ちたら段を上げる（`.claude/HARNESS.md`「担当のモデルと段上げ」。`model` を上書きして呼ぶのはこのときだけ）。

引数: `$ARGUMENTS`

## 始める前に（必ず）

`.claude/rules/git-start.md` の手順で main の最新を取り込む。`git fetch origin` → 作業中の変更が無ければ main は `git pull --ff-only`。作業のブランチは最新の `origin/main` から切り、作業中のブランチで続けるなら `origin/main` を取り込んでから始める。

## 1. 実行のモードを決める

`.claude/skills/pj/references/qa.md` のとおり、既定を調べてから Q&A で聞く（引数があれば聞かない）。答えを復唱し、実行の記録 `docs/00-project/runs/YYYYMMDD-HHMM-pj.yaml` を書く。

## 2. 入口ごとに呼ぶ

| 入口 | 呼ぶ順（Q2 の範囲まで） |
|---|---|
| 初回 | `/req-team` → （設計に入る前の確かめ: `spec_check.py --ready design`）→ `/design-team` → （フェーズゲート: 設計の凍結 `spec/vN`）→ `/env-setup` → `/build-loop`（feature ごと）→ インフラのリポジトリの `/infra-team` |
| 改訂 | `tools/impact.py` で変わった範囲を出す → 範囲に当たるチームだけを同じ順に呼ぶ（要件 → 設計 → テスト → 実装 → インフラ） |
| PoC | `/poc`（凍結していない仕様で一部の機能を `poc/` に作り、Vercel + Neon に出す） |
| 続き | 前回の記録の `stages` の最後の次の段から、同じチームの Skill を呼ぶ |
| 壁打ち | `/doc-talk`（人が成果物を見ながら指摘し、AI が原本・目録の体裁・図の指定を直して見せる。チームは編成しない。Q2〜Q3 は聞かず、Q4 は対象の文書、Q5 の既定は 60 分） |

- 各チームの Skill には、決めた答え（入口・上限の残り・入力のパス・実行の記録のパス）を引数で渡す。チームの Skill はもう一度聞かない
- 要件から設計へ進むときは、要件のタグ（`req/vN`）を待たない（タグは任意。客先の承認の記録を残したいときに打つ。2026-12-21 オーナー決定）。代わりに `uv run python tools/spec_check.py --ready design` で要件定義が一通りできているかを確かめる。足りないものがあれば見せて止め、オーナーが「足りないまま進めて」と言ったときだけ進めて実行の記録に残す。進めるとき、先に `uv run python tools/wbs_plan.py from-requirements --write` で WBS の設計以降の仮の行（想定の画面と機能要件から。L4 = 画面・L5 = 機能名）を作り、PM に日付と担当の割り振りを頼む。設計の凍結の前に `/design-team` が設計の原本で置き換える
- **人のフェーズゲート（設計の凍結 `spec/vN`）は越えない。** その前まで進めたら、承認の手順（`gh workflow run spec-release -f version=N` など）を案内して止める。次に起動されたとき、タグがあれば先へ進む
- 各チームは PR の前に Skill `visual-check` で人が読む形と画面の見かけを確かめる（崩れを直すのは 1 回まで。残りは PR に書く）。終わりの報告にも残った崩れを書く
- インフラはインフラのリポジトリ（`project.yaml` の `infra_repo`）の作業。アプリのリポジトリからは案内だけする
- 実装チーム（`/build-loop`）には、デプロイのモード（`--deploy local|poc|aws`。既定 `local`）を渡す。`poc`・`aws` は `tools/deploy_gate.py check` が通らなければ渡さずに止め、インフラのリポジトリの `/infra-team --env <poc|aws>` を先に回すよう案内する（AWS は環境が無いかぎり強制的に止まる）

## 3. 上限

`qa.md` §6 のとおり、段の終わりごとに経過を確かめ、残り 20 分を切ったら次の段に入らずに PR まで出して `中断（上限）` で終える。

## 4. 終わりの報告

実行の記録のパス、呼んだチームと結果、PR の URL、人のフェーズゲートで待っていること、**確かめていないこと**。
