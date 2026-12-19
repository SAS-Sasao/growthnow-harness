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
| 本番の置き場所 | AWS（IaC はインフラのリポジトリ。何で書くかは cc-sier の N41 で未決、Terraform を仮置き） |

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
- 版は確定のときに固定する（`latest` を使わない）
