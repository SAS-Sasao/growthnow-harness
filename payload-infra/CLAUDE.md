# {{PROJECT_NAME}}（インフラ）

| 項目 | 内容 |
|---|---|
| アプリのリポジトリ | {{REPO}} |
| 作った日 | {{CREATED}}（汎用版 growthnow-harness から。版は `.harness/lock.yaml`） |

## この案件

- 環境の設計は `infra.yaml`。値の出典はアプリのリポジトリの非機能要件（NF）と確定した技術スタック
- ここに案件に固有の決まり（使える AWS のアカウント・リージョン・費用の上限など）を足していく

## 共通の決まり

@.claude/HARNESS.md
