---
paths:
  - "tests/**"
  - "specs/unit/**"
---

# テストの決まり

作り方の定義のある部品では、単体テストの置き場所・走らせ方・走り方のファイルを `.claude/rules/build-definition.md` の表で読み替える。シナリオの手順（`tests/steps/`）・E2E・外部結合は、どの技術でも下のとおりである。

- 層: 単体（同梱の組み合わせでは `tests/unit/`）・ステップ定義（`tests/steps/`。pytest-bdd）・E2E（`tests/e2e/`。環境ができてから）・外部結合（`tests/external/`。`@外部結合` のシナリオ）
- テストの段（2026-12-25）: 内部結合はアプリの中で完結する結合で、外の相手は模擬（`EXTERNAL_IF_MODE=stub`）にし、`tests/steps`・`tests/e2e` で変更ごとに回す。外部結合は相手の検証環境とつなぐ日に `EXTERNAL_IF_MODE=partner uv run pytest tests/external` で回す。つなぐ前は、外部 IF の原本から作る相手の模擬（`tools/partner_mock.py write` と `docker compose -f docker/partner-mock/compose.yaml up -d`）で `EXTERNAL_IF_MODE=mock` を付けて先に回し、回した相手（模擬・本物）を外部結合の原本の `ran` に残す。模擬で通っても本物の相手で確かめたことにしない。作った模擬は手で直さない（確定の指紋の外に置き、検査 LV2 が原本から作り直した物と照らす）。どちらも付けなければ飛ぶ（conftest が理由つきで飛ばす。契約のテスト U4 の範囲の外）。総合は業務フローを通しで確かめ、自動にするものは `tests/e2e` に置く。段は Gherkin のタグ（`@外部結合`・`@総合`）で選べる（`-m 外部結合`）
- 単体テストは単体テスト仕様（`specs/unit/`）の 1 パターンを 1 テストに起こし、名前に UT 番号を入れる（`test_UT_001_...`。ほかの言語でも `UT-001`・`UT_001`・`UT001` のどれかを名前に入れる）
- 画面の単体の試験は、同梱の組み合わせでは `src/web/` のプログラムの隣に `*.test.*`・`*.spec.*` で置く。契約のテストと同じく確定の一覧に入り、`implementer` は書けない。PR の CI（`web`）が `tools/web_tests.py` で回し、全部のファイルが走って通ったと道具の記録にあるかまで見る。`scripts` の `test`・`test:*` は `&&` でつなぎ（`;`・`&`・`|`・`||` は前の失敗を隠すので落ちる）、試験を絞る指定（`-t`・`--changed` など）を残さない。名前か置き場所の違う試験（`*_test.*`・`tests/` の下など）は落とす
- 画面の試験の集め方は、同梱の組み合わせでは `vitest.config.*`（か `jest.config.*`）に書き、`env-engineer` だけが書く（`vite.config.*` に試験の設定があると CI で落ちる）。試験の前に読む台本（`setupFiles`）は `__tests__/` の下に置く。限り: 飛ばす印（`skip`・`todo`）は落とさず、数を CI の要約に出す。組み立ての部品（plugin）が試験の中身を書き換える形と、単体テスト仕様の UT 番号との対応は見ないので、PR の確認で見る
- 仕様の外の細部のテストは、同梱の組み合わせでは `tests/unit/internal/` に置く（定義のある部品では分類 `internal`。対応の検査で数えない）
- DB を使うテストは、接続先を環境変数で読み、値を直書きしない。作り方の定義で `env.services` を書いた部品では、そのファイルの `x-env` の名前で読む。同梱の組み合わせでは、接続先を環境変数 `PGHOST`・`PGPORT`・`PGUSER`・`PGPASSWORD`・`PGDATABASE` で読み、値を直書きしない。手元は `compose.yaml` の DB、案件の CI（workflow `ci`）は PostgreSQL 17 のサービス（表は `db/schema.sql`。初期のデータはテストの側で入れる）
- 画面を通す結合（`@e2e` のシナリオと `tests/e2e/`）は PR の CI では回らない（理由つきで飛ぶ）。手元で回し、結果を PR に書く。`tests/e2e/` は毎晩の `nightly` が main で全部を回し、落ちたら Issue になる。何度回しても同じ結果になるように書く
- 期待値は仕様から写し、テストの側で変えない。確定したテストは feature ごとの一覧（`docs/00-project/test-locks/`。`tools/test_lock.py` が書く）に載り、hooks が書き換えを止め、`spec_check.py --build`（U5）がファイルとの一致を見る
- 確定した試験を外せるのは人だけで、AI は理由を書いて申し出るだけである。外れるのは、仕様の改訂を人が凍結したときと、人が承認の記録（`docs/00-project/test-unlocks.yaml`。名前・日付・理由・外す試験）を書いて main に入れたときだけ。申し出は `tools/lock_release.py ask`。一覧のファイルを消す・名前を変える・別の一覧へ移すのも外したのと同じで、順の検査（DL9）と PR の検査が止める
- 確定の一覧に載るのは、渡した feature の試験だけ（フォルダの名前か、UT の番号の受け持ちで決める）。ほかの feature のフォルダにあるデータや補助のファイルを読む試験を書かない（その feature を確定するまで、後から変えられる）。共有の物は feature の名前の無いフォルダに置く
- 契約のテスト（同梱の組み合わせでは `tests/unit/` の internal 以外と `tests/steps/`）は、skip・xfail・選別での除外・収集の失敗を 0 件にする（`spec_check.py --build` の U4。案件の CI が飛ばす `tests/steps/` の `@e2e` だけは数えない。手元では数える）
- 同梱の組み合わせでは、確定の時点で `tests/` の下にあったファイル（期待値のデータ・補助のモジュール・golden も）は、全部一覧に入り、後から変えられない（`tests/unit/internal/`・`tests/tools/` と Git が無視する出力は除く）。新しいファイルは足せる
- 同梱の組み合わせでは、契約のテストに効く `conftest.py`・`__init__.py` も一覧に入る。確定したテストに効くもの（テストの名前でない `.py` も。import の先を横取りできる）は後から足せないので、新しい feature の分は下の階層（`tests/unit/<feature>/` など）に置く。`tests/conftest.py` は汎用版が持ち、担当は書けない
- 二重の輪で書く（Skill `build-loop` の 2.5 節）: シナリオのステップ定義を先に書いて赤を見る → 単体テストを書いて赤を見る → 確定 → 1 件ずつ緑とリファクタ → シナリオの緑。赤は `tools/red_check.py … --trailer` の行をテストのコミットの本文に残し、テストと実装は別のコミットにする（PR の CI の `tools/loop_check.py` が DL1〜DL9 で見る）
- テストを消す・飛ばす（`skip`）・期待値を緩めるのは人だけが決める
