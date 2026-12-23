---
paths:
  - "tests/**"
  - "specs/unit/**"
---

# テストの決まり

- 層: 単体（`tests/unit/`）・ステップ定義（`tests/steps/`。pytest-bdd）・E2E（`tests/e2e/`。環境ができてから）
- 単体テストは単体テスト仕様（`specs/unit/`）の 1 パターンを 1 テストに起こし、名前に UT 番号を入れる（`test_UT_001_...`）
- 仕様の外の細部のテストは `tests/unit/internal/` に置く（対応の検査で数えない）
- 期待値は仕様から写し、テストの側で変えない。確定したテストは feature ごとの一覧（`docs/00-project/test-locks/`。`tools/test_lock.py` が書く）に載り、hooks が書き換えを止め、`spec_check.py --build`（U5）がファイルとの一致を見る
- 契約のテスト（`tests/unit/` の internal 以外と `tests/steps/`）は、skip・xfail・選別での除外・収集の失敗を 0 件にする（`spec_check.py --build` の U4）
- 確定の時点で `tests/` の下にあったファイル（期待値のデータ・補助のモジュール・golden も）は、全部一覧に入り、後から変えられない（`tests/unit/internal/`・`tests/tools/` と Git が無視する出力は除く）。新しいファイルは足せる
- 契約のテストに効く `conftest.py`・`__init__.py` も一覧に入る。確定したテストに効くものは後から足せないので、新しい feature の分は下の階層（`tests/unit/<feature>/` など）に置く。`tests/conftest.py` は汎用版が持ち、担当は書けない
- テストを消す・飛ばす（`skip`）・期待値を緩めるのは人だけが決める
