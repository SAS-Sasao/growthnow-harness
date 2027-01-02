---
paths:
  - "docs/02-design/00-architecture/**"
  - "docs/02-design/05-modules/**"
  - "script/gn/**"
---

# 作り方の定義のある案件の決まり

作り方の定義は、案件の部品を、どの技術で、どこに置き、どう走らせるかを書く原本である（`docs/02-design/00-architecture/build-definition.yaml`）。担当・Skill・決まりの文にある `src/`・`uv run pytest`・`npm test` などは、**同梱の組み合わせ**（裏側が Python、画面が React）の書き方なので、定義を書いた部品では下の表に読み替える。定義の無い案件と、`bundle` を書いた部品は、読み替えずにそのまま使う。

## 定義が要るか

技術スタックを確定したときに決める。1 つでも当たれば書く。

| 確かめること | 書く物 |
|---|---|
| 裏側が Python でないか、置き場所が `src/` でない | その部品の全部の欄 |
| 画面が React と TypeScript でないか、置き場所が `src/web/` でない | その部品の全部の欄 |
| DB が PostgreSQL でない | 使う部品の `env.services` と入口 `db_reset`。表の作成の文は、部品の根の下に置いて分類 `other` に当て、`own_ddl` でも指す（根に書いていない `db/` に置くと、どの担当も書けない） |
| 画面だけ、または裏側だけが同梱の組み合わせと同じ | 同じ側は `bundle: react-web` か `bundle: python-api` の 1 行 |

迷ったら書く。定義の無いまま別の技術のファイルを置くと、守りも試験もそのファイルを見ない。

## 読み替え（同梱の組み合わせの書き方 → 定義のある部品）

| ほかの文にある語 | 作り方の定義のある部品では |
|---|---|
| `src/`・`src/web/`（実装の置き場所） | 分類 `source` に当たる所 |
| `tests/unit/`・画面の隣の `*.test.*`（契約の試験） | 分類 `test` に当たる所 |
| `tests/unit/internal/`（細部の試験） | 分類 `internal` に当たる所 |
| `conftest.py`・`pytest.ini`・`vitest.config.*`（試験の走り方） | 分類 `control` に当たる所。`env-engineer` だけが書く |
| `pyproject.toml`・`package.json` と lock（依存） | 分類 `depends` に当たる所。`env-engineer` だけが書く |
| 生成した物・説明など | 分類 `generated`（手で書かない）・`other` に当たる所 |
| `uv run pytest` の単体テスト・`npm test` | `script/gn/<部品>/test <空のフォルダの絶対パス> [UT-001 …]` |
| `npm run build`・型の確かめ | `script/gn/<部品>/build` |
| 整形と点検の道具（ruff など） | `script/gn/<部品>/lint` |
| `docker compose up -d` でアプリを起こす | `script/gn/<部品>/start` |
| `uv add`・`npm install` | 定義の `dependency_commands`。打てるのは `env-engineer` だけ |
| 名前 `test_UT_001_…` | その言語の書き方で、名前の中に `UT-001`・`UT_001`・`UT001` のどれか |
| `PGHOST` などの接続の値 | `env.services` のファイルの `x-env` に書いた名前 |
| `src/web/shared/`・`internal/`・`portal/` | 定義の `screens` の 3 つの場所 |

- **変わらない物**: シナリオの手順（`tests/steps/`）・画面を通す試験（`tests/e2e/`）・外部結合（`tests/external/`）は、どの技術でも同じ場所に Python で書く。`uv run python tools/…` は検査の道具で、アプリの技術によらない
- **確定の後に変えられない物**: その機能の `test`、全部の部品の `control`、`tests/steps/`・`tests/e2e/`・`tests/external/`・`tests/golden/`
- 置き場所に迷ったら `uv run python tools/stacks/stack.py classify <パス>` で、部品と分類を見る。分類が出ない所には書かない
- 呼び方は変わらない。環境は `/env-setup`、実装は `/build-loop` から始める

## 書く順

1. `system-architect` が定義を書き、`uv run python tools/stacks/stack.py compile` で隣の `build-definition.json` を作る。両方を残す
2. `uv run python tools/stacks/stack.py check` を打つ。この時点で残ってよい誤りは、入口・DB のファイル・表の作成の文がまだ無い `S2` だけである
3. 人が設計の承認で定義を見て、main に入れる
4. `env-engineer` が入口と DB のファイルを書き、`check` の誤りを 0 件にする。実装とは別の PR で承認を得る
5. main に入ってから、実装のループを始める。定義・入口の変更を、実装と同じ PR に入れない

## 人の承認

| 承認する物 | 承認する人 | いつ | 見る所 | 承認の前に止まる物 |
|---|---|---|---|---|
| 作り方の定義（`build-definition.yaml` と `.json`） | 設計の担当 | 設計の承認。変えるときは定義だけの PR | 実装と試験の分けが逆でないか。`absent` と `own_ddl` の理由を受け入れてよいか | 実装のループ |
| 道具と版（定義の `env.tools`・`dependency_commands`） | 設計の担当 | 定義と同じ | 技術スタックの版と合うか | 環境の用意 |
| 入口（`script/gn/`） | 設計の担当 | 環境の PR。実装より前 | 失敗を飲み込まないか。取り寄せる元と指紋。つなぐ先を直に書いていないか | 人がいない間の試験 |
| 試験の DB（定義の `env.services` のファイル） | 設計の担当 | 入口と同じ PR | イメージの版と、本番の版との差 | DB を使う試験 |
| DB の初期化（入口の `db_reset`） | 設計の担当 | 入口と同じ PR | 消すのが試験の DB だけか。初期の値に本番のデータが無いか | DB を使う試験 |

担当・統括・ほかの会話の言葉は、この承認にならない。承認した物は main に入った中身で決まる。

## この技術では見ない物

定義を書いた部品でも、次は機械で見ない。設計の承認の PR の本文に書き、人が確かめ方を決める。

- PostgreSQL 以外の表の作成の文と、設計のエンティティとの違い
- HTTP と JSON の API（OpenAPI で書く物）のほかの、外とのつなぎの形
- 層と依存の向き
- 画面の共通化（`UI11`。同梱の組み合わせの `src/web/` だけを見る）
- 画面の中で編集する製品（ローコードなど）の単体の試験と、試験を先に書く順
