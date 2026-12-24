---
paths:
  - "tests/**"
  - "specs/unit/**"
---

# テストの決まり

- 層: 単体（`tests/unit/`）・ステップ定義（`tests/steps/`。pytest-bdd）・E2E（`tests/e2e/`。環境ができてから）・外部結合（`tests/external/`。`@外部結合` のシナリオ）
- テストの段（2026-12-25）: 内部結合はアプリの中で完結する結合で、外の相手は模擬（`EXTERNAL_IF_MODE=stub`）にし、`tests/steps`・`tests/e2e` で変更ごとに回す。外部結合は相手の検証環境とつなぐ日に `EXTERNAL_IF_MODE=partner uv run pytest tests/external` で回す。つなぐ前は、外部 IF の原本から作る相手の模擬（`tools/partner_mock.py write` と `docker compose -f tests/external/mocks/compose.yaml up -d`）で `EXTERNAL_IF_MODE=mock` を付けて先に回し、回した相手（模擬・本物）を外部結合の原本の `ran` に残す。模擬で通っても本物の相手で確かめたことにしない（ほかは conftest が理由つきで飛ばす。契約のテスト U4 の範囲の外）。総合は業務フローを通しで確かめ、自動にするものは `tests/e2e` に置く。段は Gherkin のタグ（`@外部結合`・`@総合`）で選べる（`-m 外部結合`）
- 単体テストは単体テスト仕様（`specs/unit/`）の 1 パターンを 1 テストに起こし、名前に UT 番号を入れる（`test_UT_001_...`）
- 仕様の外の細部のテストは `tests/unit/internal/` に置く（対応の検査で数えない）
- DB を使うテストは、接続先を環境変数 `PGHOST`・`PGPORT`・`PGUSER`・`PGPASSWORD`・`PGDATABASE` で読み、値を直書きしない。手元は `compose.yaml` の DB、案件の CI（workflow `ci`）は PostgreSQL 17 のサービス（表は `db/schema.sql`。初期のデータはテストの側で入れる）
- 画面を通す結合（`@e2e` のシナリオと `tests/e2e/`）は案件の CI では回らない（理由つきで飛ぶ）。手元で回し、結果を PR に書く
- 期待値は仕様から写し、テストの側で変えない。確定したテストは feature ごとの一覧（`docs/00-project/test-locks/`。`tools/test_lock.py` が書く）に載り、hooks が書き換えを止め、`spec_check.py --build`（U5）がファイルとの一致を見る
- 契約のテスト（`tests/unit/` の internal 以外と `tests/steps/`）は、skip・xfail・選別での除外・収集の失敗を 0 件にする（`spec_check.py --build` の U4。案件の CI が飛ばす `tests/steps/` の `@e2e` だけは数えない。手元では数える）
- 確定の時点で `tests/` の下にあったファイル（期待値のデータ・補助のモジュール・golden も）は、全部一覧に入り、後から変えられない（`tests/unit/internal/`・`tests/tools/` と Git が無視する出力は除く）。新しいファイルは足せる
- 契約のテストに効く `conftest.py`・`__init__.py` も一覧に入る。確定したテストに効くもの（テストの名前でない `.py` も。import の先を横取りできる）は後から足せないので、新しい feature の分は下の階層（`tests/unit/<feature>/` など）に置く。`tests/conftest.py` は汎用版が持ち、担当は書けない
- 二重の輪で書く（Skill `build-loop` の 2.5 節）: シナリオのステップ定義を先に書いて赤を見る → 単体テストを書いて赤を見る → 確定 → 1 件ずつ緑とリファクタ → シナリオの緑。赤は `tools/red_check.py … --trailer` の行をテストのコミットの本文に残し、テストと実装は別のコミットにする（PR の CI の `tools/loop_check.py` が DL1〜DL6 で見る）
- テストを消す・飛ばす（`skip`）・期待値を緩めるのは人だけが決める
