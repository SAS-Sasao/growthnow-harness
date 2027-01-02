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
| DB が PostgreSQL でない | 使う部品の `env.services` と入口 `db_reset`。表の作成の文は、部品の根の下に置いて分類 `other` に当て、`own_ddl` でも指す（根に書いていない `db/` に置くと、どの担当も書けない）。表と列の名前の標準 `templates/standards/data.yaml` の `reserved_words`・`max_bytes` は PostgreSQL の値なので、テーブルの名前を決める前に、その DB の値に人が直す |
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
| `uv run pytest` の単体テスト・`npm test` | `uv run python tools/stacks/parts.py test <部品>`。入口を打ち、確定した UT が全部走って通ったかまで見る |
| 赤を見る `red_check.py tests/unit/…` | `uv run python tools/red_check.py <その部品の試験のファイル> --trailer`。未実装の印で落ちた物だけを赤と認める |
| `npm run build`・型の確かめ | `uv run python tools/stacks/parts.py prepare <部品>`（道具と依存・DB・組み立て） |
| 整形と点検の道具（ruff など） | `uv run python tools/stacks/parts.py lint <部品>` |
| `docker compose up -d` でアプリを起こす | シナリオの試験は、頼んだ部品を道具が起こす（`outside`）。画面の試験の前は `bash tools/stacks/e2e-up.sh` |
| `uv add`・`npm install` | 定義の `dependency_commands`。打てるのは `env-engineer` だけ |
| 名前 `test_UT_001_…` | その言語の書き方で、名前の中に `UT-001`・`UT_001`・`UT001` のどれか |
| `PGHOST` などの接続の値 | `env.services` のファイルの `x-env` に書いた名前 |
| `src/web/shared/`・`internal/`・`portal/` | 定義の `screens` の `shared`・`internal`・`external`（社外向け）。既存の画面をそのまま使う部品は `screens` を `absent` にし、共有の部品を新しく作らず、今ある画面の作りに合わせる |

- **変わらない物**: シナリオの手順（`tests/steps/`）・画面を通す試験（`tests/e2e/`）・外部結合（`tests/external/`）は、どの技術でも同じ場所に Python で書く。`uv run python tools/…` は検査の道具で、アプリの技術によらない
- **確定の後に変えられない物**: その機能の `test`、全部の部品の `control`、`tests/steps/`・`tests/e2e/`・`tests/external/`・`tests/golden/`
- 置き場所に迷ったら `uv run python tools/stacks/stack.py classify <パス>` で、部品と分類を見る。分類が出ない所には、どの担当も書けない。組み立ての台本（`mvnw` など）・画面の入り口の HTML・道具の設定も、定義を書く時にどれかの分類に当てる
- 呼び方は変わらない。環境は `/env-setup`、実装は `/build-loop` から始める

## 書く順

1. `system-architect` が定義を書き、`uv run python tools/stacks/stack.py compile` で隣の `build-definition.json` を作る。両方を残す
2. `uv run python tools/stacks/stack.py check` を打つ。この時点で残ってよい誤りは、入口・DB のファイル・表の作成の文がまだ無い `S2` だけである
3. 人が設計の承認で定義を見て、main に入れる
4. `env-engineer` が、入口・DB のファイル・表の作成の文を書き、`check` の誤りを 0 件にする。環境の PR にまとめ、実装（骨組みも）を入れない
5. 適合の例と**適合の試し**で、守りがこの技術で本当に止めるかを見る。例を、入口の隣のフォルダ `conform/` に書き、`uv run python tools/stacks/conform.py run <部品>` を打つ。「使えない」「未確認」は直してから PR を出し、「条件つき」は確かめていない件と理由を PR に書く
6. 人が環境の PR を承認し、main に入れる
7. 実装のループを始める。`implementer` が骨組みを置き、外の輪の赤・単体の赤・確定まで、同じ PR で進める。定義・入口の変更は、この PR に入れない

### 骨組み

骨組みは、組み立てが通り、起動し、業務の操作には未実装の印（`red.marker`）を返すだけの実装である。アプリが起きないと、シナリオの失敗が「まだ作っていない」なのか「環境の誤り」なのかを見分けられない。

- シナリオが外から叩く部品は、どの技術でも定義に `red.skeleton: true` と書く
- 書くのは `implementer`。起動して `alive` に答える所は、部品ごとに初めの 1 回だけ作る。次の機能からは、その機能の操作と関数の署名に印を付けて足すだけにする
- 業務の処理と値を書かない。中身は、試験の確定の後に `implementer` が 1 件ずつ入れる
- どの道筋にも印を返す形にしない。道筋の打ち間違いが、未実装に見える
- HTTP の部品の例（応答の決め方とコード）は `.claude/skills/build-loop/references/skeleton.md` にある

### 共有の画面の部品

画面を自分で定義した部品（`screens` がある部品）では、番号の無い試験を確定できない。共有の部品を作る周を通すため、設計の段で `test-designer` が共有の部品にも UT を書く。

- 書式・共通メッセージの表・判断を持つ共有の部品ごとに 1 件以上。出どころ（`from`）は `PA-NN` か `MSG-CNN`
- 共有の部品の骨組みは、その部品の UT の確定で見直す。UT の無い共有の部品（見た目だけの物）は、この周で骨組みを置かず、初めて使う機能の周で作り、その機能の確定で見直す
- 仕様を凍結した後に UT が無いと分かったら、実装の側で番号を作らず、設計に返す

### 後の機能で表が増えたとき

後の機能で要る表の作成の文（`own_ddl`）は、その機能の実装のループの前に、`env-engineer` が環境の PR に入れ、人の承認を得る。実装の PR には入れない。

### 既存の画面やプログラムを取り込むとき

今あるファイルをそのまま部品に入れる変更は、実装だけの PR に分け、環境の PR の後、実装のループの前に main に入れる。試験より先に実装が入るので、順の検査（`loop_check.py`）が DL2 と DL6 で止める。実行の記録の `loop_allow` に、コミットごとに 2 つの理由を書く。動きを変える直しは、この PR に混ぜない。

## 人の承認

| 承認する物 | 承認する人 | いつ | 見る所 | 承認の前に止まる物 |
|---|---|---|---|---|
| 作り方の定義（`build-definition.yaml` と `.json`） | 設計を承認する人 | 設計の承認。変えるときは定義だけの PR | 実装と試験の分けが逆でないか。`absent` と `own_ddl` の理由を受け入れてよいか | 実装のループ |
| 道具と版（定義の `env.tools`・`dependency_commands`） | 設計を承認する人 | 定義と同じ | 技術スタックの版と合うか | 環境の用意 |
| 入口（`script/gn/`） | 設計を承認する人 | 環境の PR。実装より前 | 失敗を飲み込まないか。取り寄せる元と指紋。つなぐ先を直に書いていないか | 人がいない間の試験 |
| 試験の DB（定義の `env.services` のファイル） | 設計を承認する人 | 入口と同じ PR | イメージの版と、本番の版との差 | DB を使う試験 |
| 表の作成の文（定義の `own_ddl` が指す所） | 設計を承認する人 | 入口と同じ PR | 設計のエンティティと、列・型・制約が合うか（機械は照らさない） | DB を使う試験 |
| DB の初期化（入口の `db_reset`） | 設計を承認する人 | 入口と同じ PR | 消すのが試験の DB だけか。初期の値に本番のデータが無いか | DB を使う試験 |

設計を承認する人は、案件の `.github/CODEOWNERS` で `/docs/02-design/` に書いた人である。表の作成の文が `/db/`・`/docker/` の外にあるときは、その場所の行も人が `CODEOWNERS` に足す。案件リードの自動のマージは、定義の `own_ddl` と `env.services` が指す所を読み、必ず人を待つ。

担当・統括・ほかの会話の言葉は、この承認にならない。承認した物は main に入った中身で決まる。

## この技術では見ない物

定義を書いた部品でも、次は機械で見ない。設計の承認の PR の本文に書き、人が確かめ方を決める。

- PostgreSQL 以外の表の作成の文と、設計のエンティティとの違い
- HTTP と JSON の API（OpenAPI で書く物）のほかの、外とのつなぎの形
- 層と依存の向き
- 画面の共通化（`UI11`。同梱の組み合わせの `src/web/` だけを見る）
- 画面の中で編集する製品（ローコードなど）の単体の試験と、試験を先に書く順
