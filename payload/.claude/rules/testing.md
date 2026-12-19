---
paths:
  - "tests/**"
  - "specs/unit/**"
---

# テストの決まり

- 層: 単体（`tests/unit/`）・ステップ定義（`tests/steps/`。pytest-bdd）・E2E（`tests/e2e/`。環境ができてから）
- 単体テストは単体テスト仕様（`specs/unit/`）の 1 パターンを 1 テストに起こし、名前に UT 番号を入れる（`test_UT_001_...`）
- 仕様の外の細部のテストは `tests/unit/internal/` に置く（対応の検査で数えない）
- 期待値は仕様から写し、テストの側で変えない。確定のあと（`.claude/state/tests-locked`）は hooks が止める
- テストを消す・飛ばす（`skip`）・期待値を緩めるのは人だけが決める
