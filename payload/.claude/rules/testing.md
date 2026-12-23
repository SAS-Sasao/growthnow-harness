---
paths:
  - "tests/**"
  - "specs/unit/**"
---

# テストの決まり

- 層: 単体（`tests/unit/`）・ステップ定義（`tests/steps/`。pytest-bdd）・E2E（`tests/e2e/`。環境ができてから）
- 単体テストは単体テスト仕様（`specs/unit/`）の 1 パターンを 1 テストに起こし、名前に UT 番号を入れる（`test_UT_001_...`）
- 仕様の外の細部のテストは `tests/unit/internal/` に置く（対応の検査で数えない）
- DB を使うテストは、接続先を環境変数 `PGHOST`・`PGPORT`・`PGUSER`・`PGPASSWORD`・`PGDATABASE` で読み、値を直書きしない。手元は `compose.yaml` の DB、案件の CI（workflow `ci`）は PostgreSQL 17 のサービス（表は `db/schema.sql`。初期のデータはテストの側で入れる）
- 画面を通す結合（`@e2e` のシナリオと `tests/e2e/`）は案件の CI では回らない（理由つきで飛ぶ）。手元で回し、結果を PR に書く
- 期待値は仕様から写し、テストの側で変えない。確定のあと（`.claude/state/tests-locked`）は hooks が止める
- テストを消す・飛ばす（`skip`）・期待値を緩めるのは人だけが決める
