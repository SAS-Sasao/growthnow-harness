# 作り方の定義のある案件の、部品の道具と DB

`docs/02-design/00-architecture/build-definition.yaml`（作り方の定義）がある案件で、部品の試験に要る道具と DB をそろえるための手本。定義の無い案件と、同梱の部品（`bundle`）は、この頁の対象でない（SKILL.md の 1 のとおりに作る）。

## 作る順

1. 定義の `env.tools`（道具と版）・`env.services`（DB を起こす compose のファイル）・`entry`（入口）・`absent`（無い理由）を読む。定義は直さない。足りない・違うと思ったら、理由を返す
2. 確定した技術スタックの版と `env.tools`・DB のイメージの版が合うかを見る。違えば止めて返す
3. 下の例の形で、`script/gn/<部品>/` の入口と `docker/` の compose のファイルを書く。入口には実行の印を付ける（`chmod +x`）
4. `uv run python tools/stacks/environment.py check`（DB のファイルの確かめ。Docker は要らない）
5. `uv run python tools/stacks/environment.py prepare`（道具を入れて版を照らし、DB を起こし、`db_reset` を 2 度打つ）
6. DB に行を 1 つ足し、`uv run python tools/stacks/environment.py reset` の後に消えていることを見る。足した命令と結果を返す（道具は、消えたかまでは見ない）
7. `uv run python tools/stacks/environment.py down`

## 書き方の決まり

| 物 | 決まり |
|---|---|
| `setup` | 道具を `env.tools` の版で入れ、依存を lock のとおりに入れる。渡されたフォルダの `versions.txt` に「名前・タブ・版」を書く。版は、入った道具に聞いた値を書く（決めた値を写さない）。取った物は、公式の指紋（sha256）と照らす |
| 道具の場所 | 手元の別の版を使わないよう、`PATH` を足す文を `script/gn/<部品>/env.sh` に 1 度だけ書き、どの入口も始めに読む |
| DB のファイル | 開発用の `compose.yaml` とは別のファイルにする。試験のたびに中身を消すため。イメージの版・`healthcheck`・外の番号（`127.0.0.1:番号:番号`）を必ず書く。開発用の DB と同時に起こすなら、番号を変える |
| 接続の値 | DB のファイルの一番外の `x-env` に「名前: 値」で書く。入口・試験・アプリに、同じ名前の環境変数で渡る。つなぐ先は `127.0.0.1` だけ。パスワードは試験の間だけの値にし、ほかで使う値を書かない |
| `db_reset` | 表を消してから作り、決まった初期の値を入れる。まっさらな DB からも、表とデータのある DB からも、同じ状態になる。`docker compose exec` は、組の名前を書かずに打てる（道具が渡す）。直に打たず、必ず `environment.py reset` から打つ |

2 つの部品が同じ DB を使うときは、`env.services` に同じファイルを書き、`db_reset` は片方だけに書く。

アプリが DB につないだまま試験の間に戻すと、開いたままの取引が表を消すのを待たせ、120 秒で落ちる。アプリは、取引を 1 つの要求の中で終わらせる。

## 例

`api` は部品の名前、`apps/api` は部品の根。汎用版の試験が、この例を書いてあるまま動かしている。

### 例: Go と MySQL

定義には `env: {tools: [{name: go, version: "1.27"}], services: docker/services.compose.yaml}` と書く。表の作成の文は案件が持つ（`own_ddl`）。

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
    ports: ["127.0.0.1:3306:3306"]
    healthcheck:      # 番号でつなぐ。初めの用意の間は、番号を開けていない
      test: [CMD, mysqladmin, ping, -h, 127.0.0.1, -uapp, -pci-only-password, --silent]
      interval: 3s
      timeout: 3s
      retries: 40
x-env:
  DB_HOST: 127.0.0.1
  DB_PORT: "3306"
  DB_USER: app
  DB_PASSWORD: ci-only-password
  DB_NAME: app
```

#### `script/gn/api/env.sh`

```bash
# どの入口も始めに読む。手元の Go でなく、setup が入れた版を使う
GO_VERSION=1.27.5
GO_SHA256=174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91   # go.dev/dl の linux-amd64 の値
GO_HOME="${XDG_CACHE_HOME:-$HOME/.cache}/project-tools/go-$GO_VERSION"
export PATH="$GO_HOME/bin:$PATH" GOTOOLCHAIN=local                           # local: go.mod を見て別の版を取りに行かない
```

#### `script/gn/api/setup`

```bash
#!/usr/bin/env bash
set -euo pipefail
. script/gn/api/env.sh
if [ ! -x "$GO_HOME/bin/go" ]; then
  work=$(mktemp -d)
  curl -fsSL --retry 3 -o "$work/go.tar.gz" "https://go.dev/dl/go$GO_VERSION.linux-amd64.tar.gz"
  echo "$GO_SHA256  $work/go.tar.gz" | sha256sum --check --quiet
  tar -C "$work" -xzf "$work/go.tar.gz"
  mkdir -p "$(dirname "$GO_HOME")"
  mv "$work/go" "$GO_HOME"
fi
(cd apps/api && go mod download)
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
    ports: ["127.0.0.1:5432:5432"]
    healthcheck:
      test: [CMD-SHELL, pg_isready -h 127.0.0.1 -U app -d app]
      interval: 3s
      timeout: 3s
      retries: 30
x-env:
  PGHOST: 127.0.0.1
  PGPORT: "5432"
  PGUSER: app
  PGPASSWORD: ci-only-password
  PGDATABASE: app
  PGTZ: Asia/Tokyo
```

#### `script/gn/api/db_reset`

```bash
#!/usr/bin/env bash
set -euo pipefail
{ echo 'DROP SCHEMA public CASCADE; CREATE SCHEMA public;'; cat db/schema.sql db/seed.sql; } |
  docker compose exec -T db psql -X -q -v ON_ERROR_STOP=1 -1 -U "$PGUSER" -d "$PGDATABASE" -f -
```
