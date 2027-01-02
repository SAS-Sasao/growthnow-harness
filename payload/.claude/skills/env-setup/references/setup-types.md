# 道具の入れ方の型

言語の道具や製品が PC に入っていない技術を、どう入れるか・入れられないときに誰に何を頼むかを、8 つの型で決める。読むのは 2 回である。

| いつ | 読む担当 | すること |
|---|---|---|
| 技術を決める前（設計の初めの段） | `system-architect` | 下の「決める前の問い」に答える。作れない型なら、決めずに人に出す |
| 環境を作る時 | `env-engineer` | 型に合う形で、入口 `setup` を書く |

## 型の表

1 つの技術が 2 つ以上の型に当たることがある。7 と 8 は、ほかの型に重なる。全部の型を見て、当たる行を全部使う。

| 型 | 見分け方（例） | 手元の入れ方 | CI（GitHub の Ubuntu）の入れ方 | 担当だけでできるか |
|---|---|---|---|---|
| 1 圧縮ファイルを置く | 公式の頁に、機械の種類ごとの圧縮ファイルと指紋がある（Go・.NET の SDK・Node.js） | ホームの下の決めた場所に展開する。管理者の権限は要らない。形は [components.md](components.md) の Go の例。展開した物が OS の部品を要ることがある（.NET は ICU の部品が無いと起きない）ので、3 も見る | 手元と同じ | できる |
| 2 配布元の台本 | 公式の頁が、台本を取って走らせる形を勧める（Rust の rustup・.NET の dotnet-install） | 同じ技術に 1 の形もあれば 1 を使う。台本は毎回中身が変わり得て、取った物の指紋を照らさない台本もある。使うときは、台本を版で固定して取り、台本の指紋を照らし、置き場所と版を引数か環境変数で渡す。シェルの設定を書き換える台本なら、書き換えない指定を付ける | 手元と同じ | できる |
| 3 OS の部品が要る | 手引きに `apt-get install` や `sudo` がある。配られるのがソースで、手元で組み立てる（Ruby・多くの言語の拡張） | `setup` は `sudo` を打たない。無い部品を全部見つけて止まる（下の「人の用意を待つ」形）。4 に替えられないかを先に見る | **4 に替えないと CI は落ち、PR が入らない。** CI にだけ `sudo` の道を作ると、手元と違う物になる | 4 に替えればできる。替えられなければ PC の管理者に頼む |
| 4 Docker の中だけ | 手元に入れる形が公式に無いか手間が大きく、公式のイメージがある（PHP） | 版と指紋で固定した公式のイメージの中で、どの入口も動かす（下の「Docker の中だけ」の例） | 手元と同じ | できる。Docker が無ければ人が入れる（Docker Desktop は、会社の大きさにより有料の契約が要る。政府の機関は、大きさによらず有料）。1 つの回線を分け合う PC では、Docker Hub の取り寄せの上限（ログイン無しで 6 時間に 100 回）に当たることがある。当たったら、時間を置くか、人がログインする |
| 5 同意・契約・ログイン | 取る前に、使用許諾の同意・会員の登録・鍵のファイルが要る（商用の DB・帳票や連携の製品） | 人が取って決めた場所に置く。`setup` は、有るか・版が合うかだけを見る（「人の用意を待つ」形） | **そのままでは必ず落ち、PR が入らない。** 下の「人が置く物と CI」のどちらにするかを、決める前に人が選ぶ | できない。**同意と契約は人がする。** 同意を表す指定（`ACCEPT_EULA=Y` など）も、人が承認した後に書く |
| 6 Windows だけ・画面の中で編集 | 動く OS が Windows だけ（.NET Framework）。画面の中で作り、ファイルに出ない製品 | Linux の `setup` では作れない | 配る CI は Ubuntu だけで動く。Windows の機械を足すのは、案件が自分で決める事 | できない。技術の決定に戻す |
| 7 大きい・時間がかかる | 取る物か展開した後が 2 GB を超える。入れるのに 10 分を超える（モバイルの開発の道具・商用の DB のイメージ） | `setup` は 15 分で打ち切られる。大きい物は、始める前に人が 1 度だけ取っておき、`setup` は有るかと版だけを見る。イメージなら `docker pull <指紋つきの名前>`。ファイルなら `curl -fL -C - -o "$HOME/.cache/project-tools/<名前>" <URL>`（切れても、同じ命令で続きから取れる） | 1 つの job の上限は 30 分で、GitHub の標準の機械の置き場は 14 GB。毎回取り直すので、越えるなら回らない | 大きさしだい。先に量と時間を測る |
| 8 外に出られない網 | 社内の代理・証明書・社内の置き場を通す決まりがある。客先の PC か、閉じた網の中で作る | 下の「外に出られない網」 | GitHub の機械は客先の網の中に無い。客先の網の中だけにある物（社内の部品の置き場など）は取れない | 網の担当に、通してよい先と証明書をもらえばできる |

## 決める前の問い

技術スタックに、PC に無い道具か製品が 1 つでもあれば、確定の前に次の表を埋める。答えは、公式の頁を読むか、命令を打って確かめる。確かめていない所は「未確認」と書き、「できる」と書かない。

| 道具と版 | 型 | 作業する PC | CI | 納める先の網（客先の PC かサーバ）で動かせるか | 大きさと時間 | 人が用意する物（誰に・いつまでに） |
|---|---|---|---|---|---|---|
| 例: PHP 8.4 | 4 | できる（Docker 29 あり） | できる | 未確認（イメージを社内に置くかを聞く） | 41 MB・30 秒 | 無し |
| 例: 帳票の製品 | 5 | 人の用意が要る | できない（下の「人が置く物と CI」で決める） | 人の用意が要る | 1.2 GB | 鍵のファイル（契約の窓口・環境を作る週の前の週まで） |

- **「できない」が 1 つでもあれば、確定しない。** 別の版・別の製品・型 4 への置き換えの案を添えて、リードに返す。できないまま使うと人が決めたら、決定の候補（`DC`）に、回せない試験と代わりの確かめ方を書く
- 「未確認」と「人の用意が要る」は、問合せの候補（`C-SA-NN`）にする。聞く文には、物の名前・版・置く場所・要る日を書く。**開発側で用意する物（PC の管理者への依頼・自社の契約・置く場所）には、必ず `answer_by: 内部` を書く。** 書かないと客先向けの問合せ一覧に出る。客先に聞くのは、客先の網・証明書・客先が持つ契約だけにする
- この表を、技術スタックの `reason` に写さない。客先の文書に出る

### 答えを残す所

答えは、作り方の定義 `docs/02-design/00-architecture/build-definition.yaml` の `env.tools` の、その道具の行のすぐ上に、注記（`#`）で残す。この原本は客先の文書に出ず、`env-engineer` が必ず読む。注記を足した後も `compile` を打つ。PR の本文には、人が読むために同じ表を貼る。正は原本の注記である。

```yaml
    env:
      tools:
        # 入れ方の型 4。PC: できる。CI: できる。納める先: 未確認（INQ-041）。41 MB・30 秒。人の用意: 無し。2027-01-03 に命令を打って確かめた
        - {name: php, version: "8.4"}
```

定義が要らない案件（同梱の組み合わせに、製品だけを足すとき）と PoC では、実行の記録 `docs/00-project/runs/` の `notes` に同じ 1 行を残す。次の担当は、定義の注記、無ければ実行の記録の `notes` を先に読み、答えがあれば聞き直さない。

## 人が置く物と CI（型 5・7、替えられない型 3）

配る CI の部品の job（`ci.yml` の `parts` と `nightly.yml`）は、人が PC に置いた物も鍵も受け取らない。`setup` が「人の用意が要る」で止まり、job が落ち、PR が入らない。落ちるのを飛ばす形（`|| true`・`continue-on-error`・CI の時だけ 0 で終わる `setup`）にしない。技術を確定する前に、人が次のどちらかを選ぶ。

| 契約が CI の機械での利用を | すること | 残る手間 |
|---|---|---|
| 許す | 人が、`parts` の job の「道具と依存・組み立て」の前に、製品と鍵を取り寄せて決めた場所に置く段を足す。鍵は GitHub の environment の secret に置き、担当に渡さない。`nightly.yml` も同じにする | 配る workflow を案件で書き換えるので、汎用版の同期のたびに衝突として残り、人が合わせる。この形は、汎用版ではまだ試していない（未確認） |
| 許さない・分からない | 定義の `entry` から、その製品の要る入口を外し、`absent` に決定の番号と理由を書く（例: `test: DC-021。契約で CI の機械に置けない`）。決定の候補（`DC`）には、CI で回せない試験と、代わりの確かめ（誰が・どの PC で・いつ・証跡をどこに残すか）を書く | CI は毎回「見ていない」と理由を出す。この部品の試験は、機械では守られない |

## 始める前に人が用意する物を出す

環境を作る段では、次の 1 つの命令が、全部の部品の足りない物を 1 度に出す。Docker が無くても、走らせられない入口が混ざっていても、残りを見る。最後の「足りない物がある」から下が、人に渡すまとめである。DB は、全部の `setup` が通ってから起きる。

```bash
uv run python tools/stacks/environment.py prepare
```

担当は、まとめをそのまま人に渡す。代わりの物を推して入れたり、`setup` の確かめを外したりしない。

## 例: 人の用意を待つ（型 3・5）

無い物を 1 つ見つけて止まると、人に何度も頼むことになる。全部を見てから、無い物・する事・聞く先と、終わったら打つ命令を出して止まる。

#### `script/gn/batch/env.sh`

```bash
# どの入口も始めに読む。製品は、人がこの場所に置く
TOOL_HOME="$HOME/.cache/project-tools/report-tool-12.1"
export PATH="$TOOL_HOME/bin:$PATH"
```

#### `script/gn/batch/setup`

```bash
#!/usr/bin/env bash
set -euo pipefail
. script/gn/batch/env.sh
list="$1/need"
need() { printf -- '- 無い物: %s\n  する事: %s\n  聞く先: %s\n' "$1" "$2" "$3" >> "$list"; }
command -v cc > /dev/null || need "C の組み立ての道具（cc）" "管理者の権限で apt-get install -y build-essential を打つ" "PC の管理者"
[ -x "$TOOL_HOME/bin/report-tool" ] || need "帳票の製品 12.1" "製品の頁にログインし、使用許諾を読んで同意し、取った物を $TOOL_HOME に展開する" "製品の契約の窓口"
[ -s "$TOOL_HOME/license.dat" ] || need "製品の鍵のファイル" "受け取ったファイルを $TOOL_HOME/license.dat に置く。Git に入れない" "製品の契約の窓口"
if [ -s "$list" ]; then
  { echo "人の用意が要る（$(grep -c '^- ' "$list") 件）。担当だけでは進められない"
    cat "$list"
    echo "全部そろえてから打つ: uv run python tools/stacks/environment.py prepare"; } >&2
  exit 1
fi
version=$(report-tool --version | grep -oE '[0-9]+(\.[0-9]+)+' | sed -n 1p)      # 「Report Tool 12.1.3 (build 88)」と答える製品でも、番号だけを書く
printf 'report-tool\t%s\n' "$version" > "$1/versions.txt"
```

命令の無い部品（ライブラリ）は、`command -v` では見つからない。Linux なら `ldconfig -p | grep -q libicuuc` のように見るか、それを使う道具を 1 度起こし、出た文を隠さずに見せる。

鍵の中身は出さない。有るかだけを見る。鍵を環境変数で渡す製品でも、名前に KEY や PASS のある物は入口に渡らないので、ファイルで置く。

## 例: Docker の中だけ（型 4）

PHP を PC に入れず、画面の部品 `web` を動かす例。汎用版の試験が、この例を書いてあるまま動かしている。

#### `script/gn/web/env.sh`

```bash
# どの入口も始めに読む。PHP は PC に入れず、決めたイメージの中だけで動かす
PHP_IMAGE=php:8.4.29-cli-alpine@sha256:c9d55046ede7de592a7af08e95bad3d634c9872042ecc4dfc6c86309dc7a3f0e      # 指紋まで書くと、同じ名前で中身が替わっても入らない
BOX_HOME="$HOME/.cache/project-tools/box-web"                                # 入れ物の中のホーム。PC に残すので、setup で取った依存を次の入口でも使える
more=()                                                                      # docker run に足す指定
in_box() {                                                                   # in_box <入口の名前> <命令…>
  local v name; name="gn-web-$1-$(printf '%s' "$PWD" | cksum | cut -d' ' -f1)"; shift      # 作業場所ごとの名前
  for v in HTTP_PROXY HTTPS_PROXY NO_PROXY http_proxy https_proxy no_proxy; do
    if [ -n "${!v:-}" ]; then more+=(-e "$v"); fi                            # 有る物だけ渡す。無い名前まで渡すと、Docker の設定の代理が消える
  done
  mkdir -p "$BOX_HOME"
  docker rm -f "$name" > /dev/null 2>&1 || true                              # 前の回が時間切れで止められると、入れ物だけが動き続ける
  docker run --rm --init --name "$name" -u "$(id -u):$(id -g)" -v "$BOX_HOME:/box-home" -e HOME=/box-home \
    -v "$PWD:$PWD" -w "$PWD/apps/web" ${more[@]+"${more[@]}"} "$PHP_IMAGE" "$@"      # PC と同じ場所に置く。渡された絶対パスが、中でも通じる
}
with_db() {                                                                  # 試験の DB と同じ網に入る。渡された番号（PGPORT）を出している入れ物から、網の名前を引く
  local net
  net=$(docker ps --format '{{.Networks}} {{.Ports}}' | awk -v at="127.0.0.1:$PGPORT->" 'index($0, at) { print $1; ok = 1 } END { exit !ok }') ||
    { echo "試験の DB が動いていない。先に environment.py prepare を打つ" >&2; exit 1; }
  more+=(--network "$net" -e PGHOST=db -e PGPORT=5432 -e PGUSER -e PGPASSWORD -e PGDATABASE)
}
```

#### `script/gn/web/setup`

```bash
#!/usr/bin/env bash
set -euo pipefail
. script/gn/web/env.sh
stop() { printf '%s\n' "$@" "直したら、同じ命令を打ち直す" >&2; exit 1; }
docker info > /dev/null 2>&1 || stop "Docker が無いか、動いていない。入れるか起こす。権限が無いと出るなら、PC の管理者に頼む"
docker image inspect "$PHP_IMAGE" > /dev/null 2>&1 || docker pull -q "$PHP_IMAGE" ||
  stop "イメージを取り寄せられない: $PHP_IMAGE" \
       "見る所: 上の docker の文。代理と証明書は、手元の環境変数でなく Docker の側の設定が使われる。外に出られない網なら、社内のイメージの置き場を人に聞く" \
       "指紋が見つからないと出ても、指紋を消したり書き換えたりしない。公式の頁の値と見比べ、違えば人に見せる"
printf 'php\t%s\n' "$(in_box setup php -r 'echo PHP_VERSION;')" > "$1/versions.txt"
```

#### `script/gn/web/start`

```bash
#!/usr/bin/env bash
set -euo pipefail
. script/gn/web/env.sh
more=(-p 127.0.0.1:8080:8080)
with_db
in_box start php -S 0.0.0.0:8080 -t src src/index.php
```

#### `script/gn/web/test`

```bash
#!/usr/bin/env bash
set -euo pipefail
. script/gn/web/env.sh
out=$1; shift                                                                # 結果を書くフォルダ。続けて UT-001 の形の番号が来ることがある
pick=()
if [ $# -gt 0 ]; then pick=(--filter "$(printf '%s\n' "$@" | sed 's/-/[-_]?/' | paste -sd '|' -)"); fi
with_db
in_box test php vendor/bin/phpunit --log-junit "$out/unit.xml" ${pick[@]+"${pick[@]}"}
```

| 決まり | 理由 |
|---|---|
| DB には、DB と同じ網に入って、`services` の名前（`db`）と中の番号でつなぐ | 渡される `127.0.0.1` は PC の住所で、入れ物の中からは自分自身を指す。`--network host` は、Docker Desktop では設定を変えないと効かない |
| アプリは `0.0.0.0` で待ち、外には `127.0.0.1` だけを開ける | 入れ物の中の `127.0.0.1` で待つと、PC からつながらない |
| 案件を、PC と同じ絶対パスに置く | `test` に渡る結果のフォルダは PC の絶対パスである。別の場所に置くと、入れ物の中に無い所へ書いて消える |
| 依存の取り寄せは、`setup` の中で `in_box setup …` として打つ | 入れ物は毎回捨てられる。残るのは、案件のフォルダと、入れ物のホーム（`BOX_HOME`）だけである |
| 利用者の番号（`-u`）を渡す | 渡さないと、作ったファイルが管理者の物になり、手元で消せない |
| 入れ物に決まった名前を付け、起こす前に同じ名前の物を消す | 時間切れで止められた入口の入れ物は、動いたまま残る。`docker run` を直に書かず、`in_box` を通す |
| 拡張や道具を足すときは、`docker/<部品>/Dockerfile` を書き、`FROM` に指紋つきの名前を書く。`setup` で `docker build` する | 起こすたびに入れると、遅く、外に出られない時に動かない |

## 外に出られない網（型 8）

| 物 | 効く設定 |
|---|---|
| `setup` の `curl` | 環境変数 `HTTPS_PROXY`・`NO_PROXY`・`CURL_CA_BUNDLE`。書かなくても入口に渡る |
| Docker のイメージを取る時の代理 | 手元の環境変数は使われない。Linux の Docker は、`/etc/docker/daemon.json` の `proxies` に書き、Docker を起こし直す（管理者の権限が要る）。Docker Desktop は `daemon.json` の代理を読まないので、画面の設定の Proxies に書く |
| Docker のイメージを取る時の証明書 | Linux の Docker は、`/etc/docker/certs.d/<置き場の名前>/ca.crt` か、OS の証明書の置き場。管理者の要らない形（rootless）の Docker は `~/.config/docker/certs.d/`。Docker Desktop は、PC の証明書の置き場（Windows は「信頼されたルート証明機関」、Mac はキーチェーン）に入れて起こし直す |
| 入れ物の中からの通信の代理 | `in_box` が、手元の環境変数のうち有る物を渡す。`~/.docker/config.json` の `proxies` に書いた物も、新しい入れ物に入る。代理の住所が `127.0.0.1` だと、入れ物の中からは届かない |
| 入れ物の中からの通信の証明書 | PC に入れた証明書は、入れ物の中では効かない。`docker/<部品>/Dockerfile` で社内の証明書を足したイメージを作って使う。Debian と Ubuntu の系統なら、`/usr/local/share/ca-certificates/` に置いて `update-ca-certificates` を打つ。ほかの系統と、OS の置き場を読まない言語では、その公式の頁を見る |
| 言語の部品（NuGet・npm・Composer など） | その道具の設定のファイル（ホームの下か案件の中）。社内の置き場を環境変数で指す形のうち、名前に URL・HOST などのある物（`PIP_INDEX_URL` など）は入口に渡らない |
| 社内の置き場に写した圧縮ファイル・イメージ | `env.sh` の取り寄せる元だけを直す。指紋は公式の値のままにする。中身が同じなら合う。イメージは、全部の機械の種類を丸ごと写す（`docker buildx imagetools create -t <社内の名前> <公式の名前@指紋>`）。`docker pull` と `docker push` で 1 つの種類だけを写すと、指紋が変わる |

利用者の名前と合言葉の入った代理の設定を、`env.sh` や案件のファイルに書かない。
