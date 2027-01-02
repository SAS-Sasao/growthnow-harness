# ほかの技術で作るとき

<p class="lead">裏側が Python でない、画面が React でない、DB が PostgreSQL でない案件で、作り始める前に足す物と、人が承認する物の順を示す。</p>

- **呼び方は変わらない**: `/new-project`・`/env-setup`・`/build-loop` を、今までと同じに打つ。
- **足す物は 2 つ**: 作り方の定義 1 枚と、部品ごとの入口（決まった名前の台本）。書くのは AI の担当で、人は承認する。
- **CI**: 部品ごとに、用意・点検・試験・赤の見直しと、適合の試し（3 章）を回す。足す設定は無い。
- **限り**: 守りがその技術で本当に止めるかは、適合の試し（3 章）が小さな例で確かめる。小さな例で見ない所は残るので、初めて使う技術では、最初の機能の PR を人が細かく見る。

欄の 1 つずつの意味と、入口の細かい約束は[作り方の定義](./stack-definition.md)にある。

## 全体の順

| 順 | すること | 書く担当 | 人がすること |
|---|---|---|---|
| 1 | [決める](#s-1-決める) | `system-architect` | 技術スタックを読む |
| 2 | [定義を書く](#s-2-定義を書く) | `system-architect` | なし |
| 3 | 設計の承認 | なし | [承認する](#s-4-承認する) |
| 4 | [入口を書く](#s-3-入口を書く) | `env-engineer` | なし |
| 5 | 適合の例を書き、適合の試しを通す | `env-engineer` | なし |
| 6 | 環境の PR の承認 | なし | [承認する](#s-4-承認する) |
| 7 | [回す](#s-5-回す) | `implementer`（骨組みと中身）・`test-writer`（試験） | 今までの PR の確認と同じ |

## 1. 決める

設計チーム（`/design-team`）が、最初の段で技術スタックを確定する。その時に、作り方の定義が要るかも決める。

| 確かめること | 定義 |
|---|---|
| 裏側が Python、画面が React と TypeScript、DB が PostgreSQL で、置き場所も `src/`・`src/web/` のまま | 要らない |
| どれか 1 つでも違う | 要る。違う部品だけ全部の欄を書き、同じ部品は `bundle` の 1 行で済む |

試験を自動で走らせる道具が無い技術（画面の中で編集する製品など）は、ここで分かる。試験を先に書く順は守れないので、その技術を選び直すか、守れないことを承認の表に書いて人が受け入れる。

DB が PostgreSQL でなければ、テーブルの名前を決める前に、`templates/standards/data.yaml` の予約語（`reserved_words`）と長さ（`max_bytes`）を、その DB の値に人が直す。直さないと、その DB で使えない名前が検査を通る。公式の頁の場所は、そのファイルに書いてある。

### 環境を作れるかを、決める前に見る

PC に入っていない言語の道具や製品を使うときは、確定の前に、担当が「作業する PC・CI・客先の網で環境を作れるか」を型で答える。型ごとの入れ方と、答える表の形は、案件の `.claude/skills/env-setup/references/setup-types.md` にある。

| 型 | 例 | 人がすること |
|---|---|---|
| 圧縮ファイルを置く・配布元の台本で入る | Go・.NET の SDK・Rust | なし |
| Docker の中だけで動かす | PHP | Docker を入れる（無ければ） |
| OS の部品が要る | Ruby（PC で組み立てるとき） | PC の管理者に頼む。Docker の中で動かす形に替えられれば、なし |
| 同意・契約・ログインが要る | 商用の DB・帳票の製品 | 使用許諾に同意し、取った物と鍵のファイルを決めた場所に置く。**そのままでは CI が必ず落ちる**ので、CI に置く段を足すか、CI で回せない試験と代わりの確かめを決める |
| Windows だけ・画面の中で編集する | .NET Framework | 技術を選び直すか、機械が確かめない所を受け入れる |
| 大きい・時間がかかる | モバイルの開発の道具 | 始める前に 1 度だけ取っておく。用意の入口は 15 分で打ち切られる |
| 外に出られない網 | 客先の PC・閉じた網 | 網の担当から、通してよい先・証明書・社内の置き場を聞く |

「できない」が残る技術は確定しない。答えは作り方の定義の `env.tools` の上に注記で残り、人がする事は、担当が設計の PR の本文にも表で出す。「未確認」の所は、承認の前に答えを決める。

環境を作る段では、次の命令が、足りない物・する事・聞く先を、全部の部品の分、最後にまとめて出す（Docker が無い時も）。そろえたら、同じ命令を打ち直す。

```bash 案件のリポジトリ
uv run python tools/stacks/environment.py prepare
```

同意と契約は、担当が代わりにしない。指紋が合わないと出たら、指紋を直さずに、取り寄せた元を人が確かめる。

## 2. 定義を書く

`docs/02-design/00-architecture/build-definition.yaml` に書く。次は、裏側が Go と MySQL、画面が同梱の React の例である。

```yaml
schema: 1
components:
  - id: api
    roots: [apps/api]
    files:
      source:   ["apps/api/**/*.go"]
      test:     ["apps/api/contract/**/*_test.go"]
      internal: ["apps/api/detail/**/*_test.go"]
      depends:  ["apps/api/go.{mod,sum}"]
      other:    [{glob: "apps/api/ddl/**", reason: MySQL の表の作成の文}]
    entry:
      setup: script/gn/api/setup
      build: script/gn/api/build
      test: script/gn/api/test
      lint: script/gn/api/lint
      start: script/gn/api/start
      db_reset: script/gn/api/db_reset
    results: {unit: junit-xml}
    red: {skeleton: true, marker: GN_NOT_IMPLEMENTED, isolate: true}
    alive: {url: "http://127.0.0.1:8080/health", expect: 200}
    env: {tools: [{name: go, version: "1.27"}], services: docker/services.compose.yaml}
    dependency_commands: [go get, go mod]
    absent: {stack: 例なので書いていない, screens: 画面が無い, layers: レビューで見る}
  - id: web
    bundle: react-web
own_ddl: {glob: "apps/api/ddl/**", reason: MySQL の表の作成の文は案件が持つ}
```

この例では、次のように分かれる。

| 置く物 | 場所の例 | 分類 |
|---|---|---|
| 裏側の実装 | `apps/api/order/credit.go` | `source` |
| 仕様の番号（UT）のある試験 | `apps/api/contract/credit_test.go` | `test` |
| 細部の試験 | `apps/api/detail/round_test.go` | `internal` |
| 依存の定義 | `apps/api/go.mod` | `depends` |
| 表の作成の文 | `apps/api/ddl/tables.sql` | `other` |
| 画面の実装 | `src/web/order/Entry.tsx` | `source` |

書いたら、担当が 2 つを打つ。

```bash 案件のリポジトリ
uv run python tools/stacks/stack.py compile
uv run python tools/stacks/stack.py check
```

`compile` は、守りが読む `build-definition.json` を隣に作る。両方を残す。表の作成の文は、部品の中に置いて `other` と書く。`db/` の下に置くと、担当が書けない。`check` の誤りは、次の 2 つだけになればよい。

| 残る誤り | すること |
|---|---|
| `S2`（入口・DB のファイル・表の作成の文がまだ無い） | そのまま進む。環境の PR で置く |
| `S4` の `src/app/__init__.py` | 案件を作った時に入る、同梱の見本である。定義に `src/` を使う部品（`bundle: python-api`）が無ければ消し、もう一度 `check` を打つ |

定義が決まったら、担当が次の 2 つも作る。作らなくても CI は「見ていない」「まだ作っていない」と出して通るので、ここで済ませる。

| 順 | 作る物 | 打つ命令 |
|---|---|---|
| 1 | コーディング規約。定義にある部品の拡張子と DB から、当たる決まりを選ぶ。技術か定義を変えたら作り直す | `uv run python tools/coding_std.py build` |
| 2 | プログラム一覧の分け方。モジュールが決まった後に、`templates/program-map.yaml` を `docs/02-design/05-modules/program-map.yaml` に写し、`roots` と glob を定義の置き場所に合わせる | `uv run python tools/program_list.py write` |

2 の `write` は、ソースを足すたびに打つ。最初の機能の PR からは、一覧とのずれで CI が止まる。

手で小さく試すときは、そのまま写せる一式が[最小の案件](./stack-definition.md#s-最小の案件)にある。

## 3. 入口を書く

設計の承認の後に、`/env-setup` を打つ。担当が、定義の `entry` に書いた入口を `script/gn/<部品>/` に作る。Go と MySQL・PostgreSQL・TypeScript と Node の例が、案件の `.claude/skills/env-setup/references/components.md` にある。

| 入口 | すること |
|---|---|
| `script/gn/<部品>/setup` | 道具と依存を、決めた版で入れる |
| `script/gn/<部品>/build` | 組み立てる |
| `script/gn/<部品>/test` | 試験を走らせ、結果を渡されたフォルダに書く |
| `script/gn/<部品>/lint` | 点検の道具を走らせる |
| `script/gn/<部品>/start` | アプリを起こす |
| `script/gn/<部品>/db_reset` | 試験の DB を、決まった初期の状態に戻す |

担当は、`check` の誤りを 0 件にし、`uv run python tools/stacks/environment.py prepare`・`reset`・`down` が通ることを見てから、PR を出す。この PR に実装は入れない。

適合の試しは、守りがこの技術で本当に止めるかを、小さな例で確かめる段である。担当は、例を、入口の隣のフォルダ `conform/` に書き（書き方は [作り方の定義](stack-definition.md) の「適合の試し」）、`uv run python tools/stacks/conform.py run <部品>` を打つ。「使えない」と「未確認」は、直してから PR を出す。「条件つき」は、確かめていない件の名前と理由を PR に書く。CI も同じ試しを部品ごとに回す。

組み立てか試験の遅い技術では、定義が正しくても時間の上限（CI は 1 つの部品で 25 分）に達し、「未確認」になる事がある。出た文に、どの件の前で止まったかと、長かった件の秒が出る。どの件も長いなら、GitHub の変数 `CONFORM_MINUTES` に job の上限の分を書いて延ばす（無ければ 30）。1 件だけが長いなら、延ばす前に、その件で入口が固まっていないかを見る。

## 4. 承認する

承認は、人が PR を読んで main に入れることである。担当や案件リードの「よい」は、承認にならない。

| 承認する物 | 承認する人 | いつ | 見る所 |
|---|---|---|---|
| 作り方の定義（`build-definition.yaml` と `.json`） | 設計を承認する人 | 設計の承認。変えるときは定義だけの PR | 実装と試験の分けが逆でないか。「無い」とした理由を受け入れてよいか |
| 道具と版（定義の `env.tools`・`dependency_commands`） | 設計を承認する人 | 定義と同じ | 技術スタックの版と合うか |
| 入口（`script/gn/`） | 設計を承認する人 | 環境の PR。実装より前 | 失敗を飲み込まないか。取り寄せる元と指紋。つなぐ先を直に書いていないか |
| 試験の DB（定義の `env.services` のファイル） | 設計を承認する人 | 入口と同じ PR | イメージの版と、本番の版との差 |
| 表の作成の文（定義の `own_ddl` が指す所） | 設計を承認する人 | 入口と同じ PR | 設計のエンティティと、列・型・制約が合うか（機械は照らさない） |
| DB の初期化（入口の `db_reset`） | 設計を承認する人 | 入口と同じ PR | 消すのが試験の DB だけか。初期の値に本番のデータが無いか |

設計を承認する人の名前は、案件の `.github/CODEOWNERS` の `/docs/02-design/` の行に書く。表の作成の文が `/db/`・`/docker/` の外にあるとき（上の例では `/apps/api/ddl/`）は、その場所の行も足す。

承認の前でも、人が中身を読んだ上で、端末から入口を試せる。AI が人のいない間に打てるのは、main に入った入口だけである。

## 5. 回す

`/build-loop` を、今までと同じに打つ。担当は、定義を見て置き場所と走らせ方を決める。

| 変わること | 変わらないこと |
|---|---|
| 単体テストを、その言語で書く | 業務のシナリオは Gherkin で書き、手順は Python のまま |
| 単体テストを、`uv run python tools/stacks/parts.py test <部品>` で走らせる | 試験を先に書き、確定してから実装する |
| 初めに、起動して「まだ作っていない」と答えるだけの骨組みを `implementer` が置く | 確定した試験と期待値は、担当が変えられない |
| DB は、試験の間だけ起こす物を使う | レビューの観点・証跡・PR の確認 |

- 後の機能で表が増えるときは、その機能を始める前に `/env-setup` を打ち、表の作成の文を環境の PR で承認する
- 画面を自分で定義した案件では、共有の画面の部品にも、設計の段で UT を書く。無いと、最初の周（共通部品）で試験を確定できない

骨組みには、業務の処理と値を書かない。HTTP の部品の例は、案件の `.claude/skills/build-loop/references/skeleton.md` にある。中身は、試験を確定した後に 1 件ずつ入れる。既存の画面をそのまま使う部品（定義で `screens` を `absent` にした部品）では、共有の画面の部品を作る周は回らない。

次は機械が見ない。PR で人が見る。

- PostgreSQL のほかの DB の、表の作成の文と設計の違い
- HTTP と JSON のほかの、外とのつなぎの形
- 層と依存の向き・画面の共通化

## 6. 止まったとき

| 出た文・起きたこと | すること |
|---|---|
| 「作り方の定義が使えないので書かない」 | 定義を直した後の `compile` を忘れている。`system-architect` に `uv run python tools/stacks/stack.py compile` を打たせ、`.json` も残す |
| `S2` で入口が無いと出る | 設計の段なら、そのままでよい。環境の PR の後なら、実行の印が付いているかを見る（`git update-index --chmod=+x <入口>`） |
| `S3`・`S4` で止まる | ファイルの置き場所が定義に無い。`uv run python tools/stacks/stack.py classify <パス>` で見て、置き場所を直すか、定義に足す |
| `S5` で止まる | 2 つの分類に当たっている。片方の glob から `!` で除く |
| 既存の画面を取り込む PR が `DL2`・`DL6` で止まる | 取り込みだけの PR に分け、実行の記録の `loop_allow` に、コミットごとに理由を書く。動きを変える直しは混ぜない |
| 実装の PR が `DL3` で止まる | 定義か入口の変更が混ざっている。定義と入口だけの PR に分け、先に main に入れる |
| 「人の承認を待っている」と出て終わらない | 入口が main の物と違う。環境の PR を承認して main に入れる |
| 赤の確かめで「未確認」と出る | 未実装の印まで届かずに落ちている。試験の書き間違いか、骨組みが印を返していないかを見る |
| 「UT の番号が読めないので確定しない」と出る | 試験の名前に番号が無い。共有の画面の部品で出たら、単体テスト仕様に UT が無いので、設計に戻して足す |
| 適合の試しが「時間の上限に達した」で「未確認」になる | 3 章のとおり、件の秒を見てから `CONFORM_MINUTES` で延ばす |
| 試験が 1 件も走っていないと出る | 試験の名前に `UT-001`・`UT_001`・`UT001` のどれかがあるか、`test` の glob に当たるかを見る |
| 用意の入口が「900 秒で終わらない」と出る | 取る物が大きいか、網が遅い。量を測り、人が 1 度だけ先に取っておく形に替える（上の「環境を作れるかを、決める前に見る」） |
| 「人の用意が要る」と出て終わる | 出た物を全部そろえ、同じ命令を打ち直す。1 つずつ打ち直さなくてよい |
| 環境の用意が終了コード 2 で終わる | Docker が無い、別の機械の Docker につながっている、定義が使えない、のどれか。出た文のとおりに直す |

ほかの符号は[作り方の定義の「指摘」](./stack-definition.md#s-指摘)にある。
