# {{PROJECT_NAME}}

| 項目 | 内容 |
|---|---|
| 発注元 | {{CUSTOMER}} |
| 案件の型 | {{PROJECT_TYPE}}（`project.yaml` の `project_type`。混在のまとまりは `scopes`、データ移行の有無は `data_migration`） |
| インフラのリポジトリ | {{INFRA_REPO}} |
| 作った日 | {{CREATED}}（汎用版 growthnow-harness から。版は `.harness/lock.yaml`） |

## この案件

- 入力（RFP・議事録・問合せの回答）の場所は、`/pj` の Q&A で受け取り、実行の記録（`docs/00-project/runs/`）に残す。原文はリポジトリに置かない
- 用語は `docs/01-requirements/shared/glossary.yaml` の**確定した用語だけ**で書く。無い言葉は自分で定義せず候補にする
- ここに案件に固有の決まり（業務の前提・発注元との約束・使えない技術など）を足していく

## 共通の決まり

@.claude/HARNESS.md
