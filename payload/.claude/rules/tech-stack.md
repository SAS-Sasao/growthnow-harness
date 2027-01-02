---
paths:
  - "docs/01-requirements/03-system/**"
  - "docs/02-design/00-architecture/**"
  - "Dockerfile"
  - "compose.yaml"
  - "docker/**"
  - ".devcontainer/**"
---

# 技術スタックの決まり

## 既定（理由が無い限り変えない）

| 項目 | 既定 |
|---|---|
| 開発の環境 | Ubuntu（Linux）と Docker（`compose.yaml`・devcontainer） |
| RDB | PostgreSQL |
| PoC の置き場所 | Vercel（アプリ）と Neon（PostgreSQL） |
| 本番の置き場所 | AWS（IaC はインフラのリポジトリ。何で書くかは未決、Terraform を仮置き） |

それ以外（言語・フレームワーク・認証・検索・帳票・メッセージングなど）は、要件に合わせて選ぶ。

## 段ごとの役割

| 段 | 誰が | 状態 | 置き場所 |
|---|---|---|---|
| 要件定義 | system-architect | 案（候補・選んだもの・理由・捨てた案） | `docs/01-requirements/03-system/tech-stack.yaml` |
| 設計 | system-architect | 確定（版まで決める） | `docs/02-design/00-architecture/tech-stack.yaml` |
| 実装の前 | env-engineer | 環境にする | `Dockerfile`・`compose.yaml`・`.devcontainer/` |

## 作り方の定義

確定した技術スタックに、同梱の組み合わせ（裏側が Python、画面が React、DB が PostgreSQL）と違う部品が 1 つでもあれば、同じ段で `system-architect` が作り方の定義（`docs/02-design/00-architecture/build-definition.yaml`）を書く。担当・守り・検査は、技術の名前でなくこの定義を読む。要るかの見分け・書く順・人の承認の表は `.claude/rules/build-definition.md` にある。

## 書き方

- 選んだ理由は、つながる要件の ID（BR・NF）で書く。「よく使われている」だけを理由にしない
- 既定から外れるとき、案から変えるときは、決定の記録（`docs/00-project/decisions.yaml` の `DC-NNN`）に理由を残す
- 確定していない技術を、設計・コード・環境に持ち込まない
- 版は確定のときに固定する（`latest` を使わない）。`version` は引用符で囲む（囲まないと 3.10 が 3.1 になる）

## 環境を作れるかの確かめ

確定の前に、PC に無い道具か製品（言語の SDK・商用の DB など）があれば、`.claude/skills/env-setup/references/setup-types.md` の型の表で「作業する PC・CI・客先の網で環境を作れるか」に答える。答えは作り方の定義の `env.tools` の上の注記に残す。「できない」が残るなら確定せず、人に出す。環境を作る段で初めて分かると、設計をやり直すことになる。

## 置き場所で動くかの照らし

技術を選んだら、行に `fit`（表の番号と版。形は design-docs の schemas.md）を書き、`uv run python tools/tech_fit.py check` で、公式の頁から作った対応の表（`templates/standards/tech-fit.yaml`）と照らす。結果は 使える・条件つき・使えない・未確認 の 4 つ。

| 段 | すること |
|---|---|
| RFP を受けたとき | `uv run python tools/tech_fit.py rfp <RFP のファイル>`。条件つき・使えない・未確認の組を、問合せの候補か提案の前提に書く |
| 要件定義の案 | `draft` で `fit` の下書きを出し、確かめて書いてから `check`。使えない組は、案を変えるか、理由を `reason` に書く |
| 設計の確定 | 版を 1 つに決めて `check`。使えない組と `fit` の誤りは凍結で止まる（spec_check の TF1。部分の凍結でも止まる）。使うと決めたときだけ、決定の記録を起こして `fit.accept` に書く |

- **未確認を「使える」と書かない。** 道具が出す頁を読み、見つけた文・URL・日付を `docs/00-project/tech-fit.yaml` の `rows` に書いて、もう一度打つ。記憶で埋めない
- 条件つきの条件（ベータ・コンテナで出す・期限など）は、`reason` か決定の記録に写す
- **止める・通すは `fit` の値だけで決まる。** `draft` の下書きは文から名前を読んだだけなので、`choice` と見比べてから書く。部品ごとに置き場所が違うときは、`at` に書く。表に無い物を `none` にしない（`other` と `name` で書き、未確認として残す）
- 凍結の検査（`spec_check --release spec`）は、全部の行の扱い（文・書いた番号・照らした結果・照らさない理由）を 1 行ずつ出す。**凍結の前に 1 行ずつ、文と番号を見比べる。** 「文に出る名前が fit に無い」「版が文に出てこない」の知らせは止まらず、漏れることもある
- 原本の先頭の `fit_required: true` は、要件の案と設計の確定の両方に書く。自分の判断で `false` にしない（理由と、承認した人の名前が要る）
