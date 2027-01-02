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

## 書き方

- 選んだ理由は、つながる要件の ID（BR・NF）で書く。「よく使われている」だけを理由にしない
- 既定から外れるとき、案から変えるときは、決定の記録（`docs/00-project/decisions.yaml` の `DC-NNN`）に理由を残す
- 確定していない技術を、設計・コード・環境に持ち込まない
- 版は確定のときに固定する（`latest` を使わない）。`version` は引用符で囲む（囲まないと 3.10 が 3.1 になる）

## 置き場所で動くかの照らし

技術を選んだら、`uv run python tools/tech_fit.py check` で、公式の頁から作った対応の表（`templates/standards/tech-fit.yaml`）と照らす。結果は 使える・条件つき・使えない・未確認 の 4 つ。

| 段 | すること |
|---|---|
| RFP を受けたとき | `uv run python tools/tech_fit.py rfp <RFP のファイル>`。条件つき・使えない・未確認の組を、問合せの候補か提案の前提に書く |
| 要件定義の案 | `check`。使えない組は、案を変えるか、理由を `reason` に書く |
| 設計の確定 | `check`。使えない組は凍結で止まる（spec_check の TF1）。使うと決めたときだけ、決定の記録を起こして `fit.accept` に書く |

- **未確認を「使える」と書かない。** 道具が出す頁を読み、見つけた文・URL・日付を `docs/00-project/tech-fit.yaml` の `rows` に書いて、もう一度打つ。記憶で埋めない
- 条件つきの条件（ベータ・コンテナで出す・期限など）は、`reason` か決定の記録に写す
- 道具は `choice` の名前を読む。読み違い・置き場所が複数ある案件は、行に `fit` で決まった値を書く（形は design-docs の schemas.md）
