# 作り方の定義のある案件の、部品の道具と DB

`docs/02-design/00-architecture/build-definition.yaml`（作り方の定義）がある案件で、部品の試験に要る道具と DB をそろえるための手本。定義の無い案件と、同梱の部品（`bundle`）は、この頁の対象でない（SKILL.md の 1 のとおりに作る）。

道具の入れ方は技術で違う。**先に [setup-types.md](setup-types.md) の表で型を決める。** この頁の例は、圧縮ファイルを置く型（Go と Node）である。Docker の中だけで動かす型と、人の用意（同意・契約・OS の部品）を待つ型の例は、そちらにある。

## 作る順

1. 定義の `env.tools`（道具と版）・`env.services`（DB を起こす compose のファイル）・`entry`（入口）・`absent`（無い理由）を読む。定義は直さない。足りない・違うと思ったら、理由を返す
2. 確定した技術スタックの版と `env.tools`・DB のイメージの版が合うかを見る。違えば止めて返す
3. 下の例の形で、`script/gn/<部品>/` の入口と `docker/` の compose のファイルを書く。入口には実行の印を付ける（`chmod +x`）
4. `uv run python tools/stacks/environment.py check`（DB のファイルの確かめ。Docker は要らない）
5. `uv run python tools/stacks/environment.py prepare`（道具を入れて版を照らし、DB を起こし、`db_reset` を 2 度打つ。途中で落ちたら、起こした DB は片付く）
6. DB に行を 1 つ足し、`uv run python tools/stacks/environment.py reset` の後に消えていることを見る。足した命令と結果を返す（道具は、消えたかまでは見ない）。足す時は、`prepare` が出した組の名前（`gn-env-…`）を必ず付ける。付けないと、開発用の `compose.yaml` の DB に当たる。例: `docker compose -p gn-env-0123456789ab exec -T db mysql -uapp -pci-only-password app -e "INSERT INTO customers VALUES (2, 'x')"`
7. `uv run python tools/stacks/environment.py down`

## 書き方の決まり

| 物 | 決まり |
|---|---|
| `setup` | 道具を `env.tools` の版で入れ、依存を lock のとおりに入れる。渡されたフォルダの `versions.txt` に「名前・タブ・版」を書く。版は、入った道具に聞いた値を書く（決めた値を写さない）。取った物は、公式の指紋（sha256 か sha512）と照らす。lock が無いと黙って作る道具があるので、無ければ止める |
| 止まり方 | 無い物・取れない訳・する事・打ち直す命令を出して、0 以外で終わる。人に頼む物は、1 つ目で止まらず全部出す。取り寄せた物は、渡されたフォルダの中に置く（落ちても時間切れでも、道具が片付ける）。15 分で打ち切られる |
| 道具の場所 | 手元の別の版を使わないよう、`PATH` を足す文を `script/gn/<部品>/env.sh` に 1 度だけ書き、どの入口も始めに読む |
| 機械の種類 | 取り寄せる物は、OS と機械の種類（`uname -s` と `uname -m`）で選ぶ。作る人の Mac・arm の機械・CI で種類が違う。種類ごとの名前と指紋は `env.sh` の `case` の 1 か所に書き、決めていない種類は、取り寄せる前に「この機械用の物を決めていない」と出して止まる。置き場所の名前に種類を入れ、置く前に 1 度起こして版を確かめる。arm には、`x86_64` と違う名前が 2 つある（Linux は `aarch64`、Mac は `arm64`）。DB のイメージも、両方の種類がある物を選ぶ |
| 手元の環境変数 | 入口には、動くのに要る物（`PATH`・`HOME`・言語・証明書・代理の設定）だけが渡る。ほかに要る物（`JAVA_HOME` など）は、定義の `env.pass` に名前を書く。つなぐ先と鍵の名前は書けない。入口が落ちると、渡さなかった名前が出る |
| DB のファイル | 開発用の `compose.yaml` とは別のファイルにする。試験のたびに中身を消すため。イメージの版と `healthcheck` を必ず書く。`ports` は DB の中の番号だけを書く（`"3306"`）。外の番号は、道具が空いている物から取るので、開発用の DB と同時に起きてよい |
| 接続の値 | DB のファイルの一番外の `x-env` に「名前: 値」で書く。つなぐ先は穴で書く: `${db.host}`・`${db.port}`・`${db.address}`（`住所:番号`）。`db` は `services` の名前。道具が今の値を入れ、入口・試験・アプリに同じ名前の環境変数で渡す。穴の無い値（利用者・合言葉・DB の名前）は英数字と `_` と `-` だけ。合言葉は試験の間だけの値にし、ほかで使う値を書かない |
| `db_reset` | 表を消してから作り、決まった初期の値を入れる。まっさらな DB からも、表とデータのある DB からも、同じ状態になる。つなぐ先は、渡された環境変数だけを使う（番号は起こすたびに変わる）。`docker compose exec` は、組の名前を書かずに打てる（道具が渡す）。直に打たず、必ず `environment.py reset` から打つ。手元の接続の設定（`PGSERVICE` など）は渡らない |
| 1 度だけ動いて終わる物 | DB のファイルには書けない（全部が動き続けている事を見るため）。表の作成や初めのデータは `db_reset` に書く |
| ファイルだけの DB（SQLite など） | `env.services` も `db_reset` も書かず、`absent` に理由を書く。試験が、自分の一時のフォルダに作る |

2 つの部品が同じ DB を使うときは、`env.services` に同じファイルを書き、`db_reset` は片方だけに書く。

アプリが DB につないだまま試験の間に戻すと、開いたままの取引が表を消すのを待たせ、120 秒で落ちる。アプリは、取引を 1 つの要求の中で終わらせる。

## 例

`api` は部品の名前、`apps/api` は部品の根。汎用版の試験が、この例を書いてあるまま動かしている。

### 例: Go と MySQL

定義には `env: {tools: [{name: go, version: "1.27"}], services: docker/services.compose.yaml}` と書く。表の作成の文は案件が持つ（`own_ddl`）。この例のように `db/` に置くなら、部品の `roots` に `db` も書き、分類 `other` に当てる（書かないと、どの担当も書けない）。

#### `docker/services.compose.yaml`

```yaml
services:
  db:
    image: mysql:8.4
    environment:
      MYSQL_DATABASE: app
      MYSQL_USER: app
      MYSQL_PASSWORD: ci-only-password
      MYSQL_RANDOM_ROOT_PASSWORD: "yes"
      TZ: Asia/Tokyo
    ports: ["3306"]
    healthcheck:      # 番号でつなぐ。初めの用意の間は、番号を開けていない
      test: [CMD, mysqladmin, ping, -h, 127.0.0.1, -uapp, -pci-only-password, --silent]
      interval: 3s
      timeout: 3s
      retries: 40
x-env:
  DB_HOST: ${db.host}
  DB_PORT: ${db.port}
  DB_USER: app
  DB_PASSWORD: ci-only-password
  DB_NAME: app
```

#### `script/gn/api/env.sh`

```bash
# どの入口も始めに読む。手元の Go でなく、setup が入れた版を使う
GO_VERSION=1.27.5
GO_FROM=https://go.dev/dl                                                    # 社内の置き場に写した物を使うなら、ここだけを直す。指紋は公式の値のまま
GO_MB=500                                                                    # 取った物と展開した物に要る空き
case "$(uname -s)-$(uname -m)" in                                            # この機械用の物の名前と、go.dev/dl にある指紋
  Linux-x86_64)               GO_FOR=linux-amd64  GO_SHA256=174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91 ;;
  Linux-aarch64|Linux-arm64)  GO_FOR=linux-arm64  GO_SHA256=6646f0fca41f88090aef3ebbfc2b93a80b33c329f16f8a140302809eea0ebbdb ;;
  Darwin-x86_64)              GO_FOR=darwin-amd64 GO_SHA256=830cfc7aa9cac957f03908131bee2a0e0e5d5b22f1596e2b5dcdd8740e1ee597 ;;
  Darwin-arm64)               GO_FOR=darwin-arm64 GO_SHA256=fc3e42ad253316ca380b8c79650e5949a2070035240bcba14020400eef19d2b0 ;;
  *) echo "Go $GO_VERSION: この機械（$(uname -s) $(uname -m)）用の物を決めていない。公式に有れば script/gn/api/env.sh に 1 行足す" >&2; exit 1 ;;
esac
GO_HOME="$HOME/.cache/project-tools/go-$GO_VERSION-$GO_FOR"                  # 機械の種類ごとに分け、別の種類の物を使い回さない
export PATH="$GO_HOME/bin:$PATH" GOTOOLCHAIN=local                           # local: go.mod を見て別の版を取りに行かない
```

#### `script/gn/api/setup`

```bash
#!/usr/bin/env bash
set -euo pipefail
. script/gn/api/env.sh
works() { [ "$("$1/bin/go" env GOVERSION 2>/dev/null)" = "go$GO_VERSION" ]; }   # 起こして聞く。動かない物・違う版は偽になる
stop() { printf '%s\n' "$@" "直したら、同じ命令を打ち直す" >&2; exit 1; }
if ! works "$GO_HOME"; then
  url="$GO_FROM/go$GO_VERSION.$GO_FOR.tar.gz" work="$1/work"                 # 渡されたフォルダは、落ちても時間切れでも、道具が片付ける
  mkdir -p "$work" "$(dirname "$GO_HOME")"
  for at in "$work" "$(dirname "$GO_HOME")"; do                              # 展開の途中で足りなくなると、何百行も出て訳が埋もれる
    free=$(df -Pk "$at" | awk 'NR == 2 { print int($4 / 1024) }')
    [ "$free" -ge "$GO_MB" ] || stop "空きが足りない: $at に $GO_MB MB 要る（今 $free MB）"
  done
  curl -fsSL --connect-timeout 20 --retry 3 -o "$work/go.tar.gz" "$url" ||
    stop "Go $GO_VERSION を取り寄せられない: $url" \
         "見る所: 上の curl の文、外に出られるか、代理（HTTPS_PROXY）、社内の証明書（CURL_CA_BUNDLE）。外に出られない網なら、社内の置き場を人に聞く"
  echo "$GO_SHA256  $work/go.tar.gz" | shasum -a 256 -c - > /dev/null ||       # shasum は Linux と Mac の両方にある
    stop "指紋が合わないので置かない: $url" \
         "見る所: 途中で切れたか、社内の網が別の頁を返したか、env.sh の値の写し間違い。取れた物に合わせて指紋を書き換えない。公式の頁の値と違えば、人に見せる"
  tar --no-same-owner -C "$work" -xzf "$work/go.tar.gz"                      # 管理者で動く入れ物の中でも、配布元の持ち主の番号にしない
  works "$work/go" || { "$work/go/bin/go" version >&2 || true                # 道具の言い分を隠さない
    stop "取り寄せた Go が $GO_VERSION（$GO_FOR）として動かないので、置かない" "見る所: 上の道具の文。OS の部品が足りないと出るなら、PC の管理者に頼むか、Docker の中だけで動かす型に替える"; }
  if [ -e "$GO_HOME" ]; then mv "$GO_HOME" "$work/old"; fi                   # 前に置いた、動かない物
  mv "$work/go" "$GO_HOME"
fi
(cd apps/api && go mod download) ||
  stop "依存を入れられない" "見る所: 上の go の文、外に出られるか、代理（HTTPS_PROXY）。外に出られない網なら、社内の置き場を人に聞く"
printf 'go\t%s\n' "$(go env GOVERSION | sed 's/^go//')" > "$1/versions.txt"
```

#### `script/gn/api/db_reset`

```bash
#!/usr/bin/env bash
set -euo pipefail
db() { docker compose exec -T -e MYSQL_PWD="$DB_PASSWORD" db mysql --default-character-set=utf8mb4 -u"$DB_USER" "$@"; }
db -e "DROP DATABASE IF EXISTS $DB_NAME; CREATE DATABASE $DB_NAME CHARACTER SET utf8mb4"
cat db/mysql/tables.sql db/seed.sql | db "$DB_NAME"
```

### 例: PostgreSQL

表の作成の文は、汎用版が設計から作る `db/schema.sql` を流す。

#### `docker/services.compose.yaml`

```yaml
services:
  db:
    image: postgres:17
    environment:
      POSTGRES_USER: app
      POSTGRES_PASSWORD: ci-only-password
      POSTGRES_DB: app
      TZ: Asia/Tokyo
      PGTZ: Asia/Tokyo
    ports: ["5432"]
    healthcheck:
      test: [CMD-SHELL, pg_isready -h 127.0.0.1 -U app -d app]
      interval: 3s
      timeout: 3s
      retries: 30
x-env:
  PGHOST: ${db.host}
  PGPORT: ${db.port}
  PGUSER: app
  PGPASSWORD: ci-only-password
  PGDATABASE: app
```

#### `script/gn/api/db_reset`

```bash
#!/usr/bin/env bash
set -euo pipefail
{ echo 'DROP SCHEMA public CASCADE; CREATE SCHEMA public;'; cat db/schema.sql db/seed.sql; } |
  docker compose exec -T db psql -X -q -v ON_ERROR_STOP=1 -1 -U "$PGUSER" -d "$PGDATABASE" -f -
```

### 例: TypeScript と Node

DB の無い HTTP の部品。Node 24 は TypeScript の型を外してそのまま走らせるので、組み立て（`build`）は無い。

- **lock**: `apps/api/package-lock.json` は、下の `package.json` を置いてから `cd apps/api && npm install --package-lock-only` で作り、一緒に残す。無いと `npm ci` が落ちる
- **試験が 0 個の間**: `test` は、試験のファイルを自分で数えてから渡す。0 個のまま `node --test` を打つと、Node がリポジトリの全部から試験を探し、関係の無いファイルを走らせる
- **骨組み**: `apps/api/src/` に初めに置くコードの例は、`.claude/skills/build-loop/references/skeleton.md` にある

#### `docs/02-design/00-architecture/build-definition.yaml`

```yaml
schema: 1
components:
  - id: api
    stack: [TS-01]
    roots: [apps/api]
    files:
      source:   ["apps/api/src/**/*.ts"]
      test:     ["apps/api/test/**/*.test.ts"]
      internal: ["apps/api/detail/**/*.test.ts"]
      depends:  ["apps/api/package.json", "apps/api/package-lock.json"]
      other:    [{glob: apps/api/tsconfig.json, reason: 型の確かめの設定}]
    entry:
      setup: script/gn/api/setup
      lint: script/gn/api/lint
      test: script/gn/api/test
      start: script/gn/api/start
    results: {unit: junit-xml}
    red: {skeleton: true, marker: GN_NOT_IMPLEMENTED}
    alive: {url: "http://127.0.0.1:18080/health", expect: 200}
    env: {tools: [{name: node, version: "24.16.0"}]}
    dependency_commands: [npm install, npm ci, npm update]
    absent:
      build: Node が型を外して直に走らせるので、組み立てが無い
      screens: 画面が無い
      layers: レビューで見る
```

#### `script/gn/api/env.sh`

```bash
# どの入口も始めに読む。手元の Node でなく、setup が置いた版を使う
NODE_VERSION=24.16.0
NODE_FROM=https://nodejs.org/dist                                            # 社内の置き場に写した物を使うなら、ここだけを直す。指紋は公式の値のまま
NODE_MB=500                                                                  # 取った物と展開した物に要る空き
case "$(uname -s)-$(uname -m)" in                                            # この機械用の物の名前と、nodejs.org/dist にある指紋（SHASUMS256.txt の .tar.gz の行）
  Linux-x86_64)               NODE_FOR=linux-x64    NODE_SHA256=2faf6a387e9b62b888e21c54f01249fb27537ffecf1842f29f4c919d0a59a0ff ;;
  Linux-aarch64|Linux-arm64)  NODE_FOR=linux-arm64  NODE_SHA256=589f5b6dd4fcfee4dfda73013903c966abaa8abd93dbc9d436544e472b4f0e74 ;;
  Darwin-x86_64)              NODE_FOR=darwin-x64   NODE_SHA256=298b4c7b3cb80765c8703e42b90324a4ece3b6634947b89e769c3c980ab55185 ;;
  Darwin-arm64)               NODE_FOR=darwin-arm64 NODE_SHA256=39189dab4eeb15706c424af0ac08a3044c9e48f7db12a7d77f6b7aafc7dd5df6 ;;
  *) echo "Node $NODE_VERSION: この機械（$(uname -s) $(uname -m)）用の物を決めていない。公式に有れば script/gn/api/env.sh に 1 行足す" >&2; exit 1 ;;
esac
NODE_HOME="$HOME/.cache/project-tools/node-$NODE_VERSION-$NODE_FOR"          # 機械の種類ごとに分け、別の種類の物を使い回さない
export PATH="$NODE_HOME/bin:$PATH"
```

#### `script/gn/api/setup`

```bash
#!/usr/bin/env bash
set -euo pipefail
. script/gn/api/env.sh
works() { [ "$("$1/bin/node" --version 2>/dev/null)" = "v$NODE_VERSION" ]; }   # 起こして聞く。動かない物・違う版は偽になる
stop() { printf '%s\n' "$@" "直したら、同じ命令を打ち直す" >&2; exit 1; }
if ! works "$NODE_HOME"; then
  name="node-v$NODE_VERSION-$NODE_FOR" work="$1/work"                        # 渡されたフォルダは、落ちても時間切れでも、道具が片付ける
  url="$NODE_FROM/v$NODE_VERSION/$name.tar.gz"
  mkdir -p "$work" "$(dirname "$NODE_HOME")"
  for at in "$work" "$(dirname "$NODE_HOME")"; do
    free=$(df -Pk "$at" | awk 'NR == 2 { print int($4 / 1024) }')
    [ "$free" -ge "$NODE_MB" ] || stop "空きが足りない: $at に $NODE_MB MB 要る（今 $free MB）"
  done
  curl -fsSL --connect-timeout 20 --retry 3 -o "$work/node.tar.gz" "$url" ||
    stop "Node $NODE_VERSION を取り寄せられない: $url" \
         "見る所: 上の curl の文、外に出られるか、代理（HTTPS_PROXY）、社内の証明書（CURL_CA_BUNDLE）。外に出られない網なら、社内の置き場を人に聞く"
  echo "$NODE_SHA256  $work/node.tar.gz" | shasum -a 256 -c - > /dev/null ||   # shasum は Linux と Mac の両方にある
    stop "指紋が合わないので置かない: $url" \
         "見る所: 途中で切れたか、社内の網が別の頁を返したか、env.sh の値の写し間違い。取れた物に合わせて指紋を書き換えない。公式の頁の値と違えば、人に見せる"
  tar --no-same-owner -C "$work" -xzf "$work/node.tar.gz"
  works "$work/$name" || { "$work/$name/bin/node" --version >&2 || true      # 道具の言い分を隠さない
    stop "取り寄せた Node が $NODE_VERSION（$NODE_FOR）として動かないので、置かない" "見る所: 上の道具の文。OS の部品が足りないと出るなら、PC の管理者に頼むか、Docker の中だけで動かす型に替える"; }
  if [ -e "$NODE_HOME" ]; then mv "$NODE_HOME" "$work/old"; fi               # 前に置いた、動かない物
  mv "$work/$name" "$NODE_HOME"
fi
(cd apps/api && npm ci --no-audit --no-fund) ||
  stop "依存を入れられない" "見る所: 上の npm の文、package-lock.json があり package.json と合うか、外に出られるか、代理（HTTPS_PROXY）。外に出られない網なら、社内の置き場を人に聞く"
printf 'node\t%s\n' "$(node --version | tr -d v)" > "$1/versions.txt"
```

#### `script/gn/api/lint`

```bash
#!/usr/bin/env bash
set -euo pipefail
. script/gn/api/env.sh
cd apps/api
if [ -z "$(find src test detail -name '*.ts' 2>/dev/null)" ]; then echo "TypeScript のファイルがまだ無い"; exit 0; fi
node node_modules/typescript/bin/tsc --project tsconfig.json
```

#### `script/gn/api/test`

```bash
#!/usr/bin/env bash
set -euo pipefail
. script/gn/api/env.sh
out=$1; shift
only=$(echo "$*" | tr ' ' '|')
files=$(find apps/api/test apps/api/detail -name '*.test.ts' 2>/dev/null | sort || true)
if [ -z "$files" ]; then echo "試験のファイルがまだ無い"; exit 0; fi          # 0 個のまま渡すと、Node がリポジトリ全部から試験を探す
exec node --test --test-reporter=junit --test-reporter-destination="$out/unit.xml" ${only:+--test-name-pattern="$only"} $files
```

#### `script/gn/api/start`

```bash
#!/usr/bin/env bash
set -euo pipefail
. script/gn/api/env.sh
exec node apps/api/src/main.ts
```

#### `apps/api/package.json`

```json
{
  "name": "api",
  "private": true,
  "type": "module",
  "devDependencies": {
    "@types/node": "24.19.5",
    "typescript": "5.9.3"
  }
}
```

#### `apps/api/tsconfig.json`

```json
{
  "compilerOptions": {
    "target": "es2024",
    "module": "nodenext",
    "strict": true,
    "noEmit": true,
    "allowImportingTsExtensions": true,
    "erasableSyntaxOnly": true,
    "types": ["node"]
  },
  "include": ["src", "test", "detail"]
}
```
