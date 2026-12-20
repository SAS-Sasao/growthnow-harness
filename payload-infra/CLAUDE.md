# {{PROJECT_NAME}}（インフラ）

| 項目 | 内容 |
|---|---|
| アプリのリポジトリ | {{REPO}} |
| 作った日 | {{CREATED}}（汎用版 growthnow-harness から。版は `.harness/lock.yaml`） |

## この案件

- 環境の設計は `infra.yaml`。値はアプリのリポジトリのインフラ設計（`docs/02-design/07-infra/infra-design.yaml`。設計チームが書く）を写し、出典（`source`）にその行の ID を書く。人が読む設計書はアプリのリポジトリの `deliverables/60-infra/`
- ここに案件に固有の決まり（使える AWS のアカウント・リージョン・費用の上限など）を足していく

## 共通の決まり

@.claude/HARNESS.md
