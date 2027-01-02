# 作り方の定義

この頁で分かること: 案件の部品を、どの技術で、どこに置き、どう走らせるかを書く「作り方の定義」の欄の意味と、入口・結果・確定の一覧の約束。

- 定義は `docs/02-design/00-architecture/build-definition.yaml` に書き、人が設計の承認で見る。無い案件は、同梱の定義（裏側が Python、画面が React）で動く
- 試験を先に書く・確定した期待値を変えない・実装を隠さない、の守りは、言語ではなくこの定義の分類を見る
- 欄の名前と意味は、後で変えると案件の定義・入口・確定の一覧を書き直すことになる。変え方の決まりは「後で変えるとき」にある

定義を書いた案件では、書く場所の守り・確定の一覧・赤の確かめ・順の確かめ・終わりの確かめ・毎晩の検査を含む CI が、この定義で動く（「守りが見る物」「CI が部品ごとに走らせる物」）。定義の無い案件は、どれも今までどおりに動く。

## 例

裏側が Java、画面が同梱の React の案件。

```yaml
schema: 1
components:
  - id: api
    stack: [TS-01, TS-14]
    roots: [apps/api]
    files:
      source:    ["apps/api/src/main/**"]
      test:      ["apps/api/src/test/java/**", "!**/*DetailTest.java"]
      internal:  ["apps/api/src/test/java/**/*DetailTest.java"]
      control:   ["apps/api/src/test/resources/junit-platform.properties"]
      depends:   ["apps/api/pom.xml"]
      generated: [{glob: "apps/api/src/gen/**", from: ["specs/design/main/openapi.yaml"], command: script/gn/api/generate}]
      other:     [{glob: apps/api/README.md, reason: 説明だけ}]
    entry:   {setup: script/gn/api/setup, build: script/gn/api/build, test: script/gn/api/test, lint: script/gn/api/lint, start: script/gn/api/start, db_reset: script/gn/api/db_reset, seed: script/gn/api/seed}
    results: {unit: junit-xml}
    red:     {skeleton: true, marker: GN_NOT_IMPLEMENTED}
    alive:   {url: "http://127.0.0.1:8080/health", expect: 200}
    env:     {tools: [{name: java, version: "21"}], services: docker/services.compose.yaml}
    dependency_commands: [mvn versions:set]
    absent:  {screens: 画面が無い, layers: レビューで見る}
  - id: web
    stack: [TS-05]
    bundle: react-web
    files: {source: ["src/web/**/*.scss"]}      # 同梱の分類に無い種類のファイルだけを足す
outside: [{glob: "seeds/**", reason: 見本データ}]
```

## 打つ命令

| 命令 | すること |
|---|---|
| `uv run python tools/stacks/stack.py compile` | 定義から、守りが読む JSON（隣の `build-definition.json`）を作る。定義を直すたびに打ち、両方を commit する |
| `uv run python tools/stacks/stack.py check` | 定義と実物を確かめる。まだ試験の無い部品と、汎用版が見ていない物も出す |
| `uv run python tools/stacks/stack.py classify パス` | パスの部品と分類を出す |
| `uv run python tools/stacks/stack.py moved --base origin/main` | 定義を変えたときに、実装・契約の試験・試験の走り方から外れたファイル、消えた契約の試験、glob の前と今を並べる。定義の PR で人が見る |

## 欄

「書くか理由」の欄は、書かないなら `absent` に理由を書く。空のまま黙って通る欄は無い。表に無い欄を書くと誤りになる。

| 欄 | 型 | 要るか | 読む所 | 意味 |
|---|---|---|---|---|
| `schema` | 整数 | 必須 | 全部 | 形の版。今は 1。知らない番号は読まない |
| `components` | 並び | 必須 | 全部 | 部品の並び。1 つ以上 |
| `outside` | 並び | 任意 | 静的な確かめ | 部品でも汎用版の置き場所でもないファイル。`{glob, reason}` の並び |
| `own_ddl` | 欄の組 | 任意 | 表の作成の確かめ | 表の作成の文を案件が自分で持つ印。`{glob, reason}`。`glob` に当たる分だけを設計と照らさず、「照らしていない」と出す。ほかの分は照らす |
| `部品.id` | 文字 | 必須 | 全部 | 部品の名前。小文字の英字から始まる英数字とハイフン。入口のフォルダ・modules.yaml の `component`・確定の一覧が、この名前で指す |
| `部品.bundle` | 文字 | 任意 | 全部 | 同梱の部品の名前。書いたら、ほかに書けるのは `id`・`stack` と、`files` の追加だけ（`!` は書けない。同梱の分類と重なれば誤り） |
| `部品.stack` | 並び | 書くか理由 | 技術の組の確かめ・承認の表 | tech-stack.yaml の行の番号（TS-01）の並び |
| `部品.roots` | 並び | 必須 | 全部 | 部品のフォルダ。複数書ける。入れ子なら内側の部品が勝つ。`.` は直下（汎用版の置き場所を除いた全部） |
| `部品.files` | 欄の組 | 必須 | 守り・確定・順の確かめ | 分類ごとの glob。根の下の全部のファイルが、どれか 1 つに当たる |
| `部品.entry` | 欄の組 | 任意 | CI・担当 | 入口。`script/gn/<部品>/` の下の、実行できるファイル |
| `部品.entry.setup` | 文字 | 書くか理由 | CI | 道具と依存を、`env.tools` に書いた版で入れる |
| `部品.entry.build` | 文字 | 書くか理由 | CI | 組み立てる |
| `部品.entry.test` | 文字 | 書くか理由 | CI・赤の確かめ | 契約の試験と細部の試験を走らせ、渡されたフォルダに結果を書く |
| `部品.entry.lint` | 文字 | 書くか理由 | CI | 点検の道具を走らせる |
| `部品.entry.start` | 文字 | 書くか理由 | シナリオの試験 | 部品を起こす。常駐する物は前に出たまま動き、止める合図で終わる。終わる物は処理をして終わる |
| `部品.entry.db_reset` | 文字 | 書くか理由 | CI・シナリオの試験 | DB を、表と決まった初期の値だけがある状態に戻す。`env.services` が無ければ要らない |
| `部品.entry.seed` | 文字 | 任意 | 画面の試験 | 見本データを入れる。部品が全部起きた後に呼ばれる。無ければ、見本データは空のままと知らせる |
| `部品.entry.programs` | 文字 | 任意 | プログラム一覧 | 実装のファイルを読み、実コードの行数と呼ぶ相手を JSON で答える読み手。無ければ同梱の読み手が読める種類だけを数える |
| `部品.results` | 欄の組 | 書くか理由 | CI・赤の確かめ | 試験の結果の形。`entry.test` が無ければ要らない |
| `部品.results.unit` | 文字 | 組の中 | CI・赤の確かめ | junit-xml のどれか |
| `部品.red` | 欄の組 | 書くか理由 | 赤の確かめ・順の確かめ | 実装の前の赤の見分け方。`entry.test` が無ければ要らない |
| `部品.red.skeleton` | true か false | 任意 | 順の確かめ | 骨組み（署名と印だけの実装）を、試験の確定より前に置く技術か。書かなければ false |
| `部品.red.marker` | 文字か並び | 組の中 | 赤の確かめ | 未実装の印。落ちた試験の知らせにこの文字があるときだけ、正しい赤と認める。文字か、文字の並び（どれか 1 つでよい）。1 つ 4 文字以上 |
| `部品.red.isolate` | true か false | 任意 | 赤の確かめ | 1 件の中断が残りの試験を止める技術か。true なら、足りない番号だけを 1 件ずつ走らせ直す。書かなければ false |
| `部品.alive` | 欄の組 | 書くか理由 | シナリオの試験 | 起きたことの確かめ方。常駐する物は `url` と `expect`、終わる物は `exit` だけ。`entry.start` が無ければ要らない |
| `部品.alive.url` | 文字 | 組の中 | シナリオの試験 | 応答を見る URL。`http://127.0.0.1:番号/道筋` の形で全部書く。番号は部品ごとに変える |
| `部品.alive.expect` | 整数 | 組の中 | シナリオの試験 | 応答の番号（100 から 599。例は 200） |
| `部品.alive.exit` | 整数 | 組の中 | シナリオの試験 | 終了コード（0 から 255。例は 0） |
| `部品.env` | 欄の組 | 書くか理由 | CI | 試験に要る道具の版と DB。案件の側が用意する |
| `部品.env.tools` | 並び | 任意 | CI | `{name, version}` の並び。version は引用符で囲む。入った版の頭と照らす（"24" なら 24 の中のどれでもよい） |
| `部品.env.services` | 文字 | 任意 | CI | DB などを起こす compose のファイル。CI が起こし、healthcheck の合格まで待つ |
| `部品.env.pass` | 並び | 任意 | 入口を走らせる所 | 入口に渡す、手元の環境変数の名前の並び（JAVA_HOME など）。`PATH`・`HOME`・言語・証明書・代理の設定は、書かなくても渡る。つなぐ先と鍵になり得る名前は書けない |
| `部品.dependency_commands` | 並び | 書くか理由 | 守り | 依存を変える命令の頭の並び。実装と試験の担当には打たせない。包みの命令（`./mvnw` など）も書く |
| `部品.screens` | 欄の組 | 書くか理由 | 画面の共通化の確かめ | 画面の置き場所。根の下のフォルダ |
| `部品.screens.shared` | 文字 | 組の中 | 画面の共通化の確かめ | 共通の部品 |
| `部品.screens.internal` | 文字 | 任意 | 画面の共通化の確かめ | 社内向けの画面 |
| `部品.screens.external` | 文字 | 任意 | 画面の共通化の確かめ | 社外向けの画面 |
| `部品.unit_id` | 文字 | 任意 | 静的な確かめ・結果の読み取り | 試験の名前の中の番号の形。番号の所だけを ( ) で囲んだ正規表現。書かなければ UT-001・UT_001・UT001。題を行の頭や表に書く技術では書く |
| `部品.timeout` | 整数 | 任意 | CI・赤の確かめ | 試験の入口を 1 回走らせて待つ秒。書かなければ 600 |
| `部品.absent` | 欄の組 | 任意 | 承認の表 | 書かない欄 → 無くてよい理由。入口は `entry.` を付けずに書く。層の向き（`layers`）はどの技術でもまだ見ないので、代わりの確かめ方を書ける |

## 分類と glob

部品の根の下の全部のファイルが、次の分類のどれか 1 つに当たる。どれにも当たらない物と、2 つに当たる物は誤りになる。

| 分類 | 意味 | 書く担当 |
|---|---|---|
| `source` | 実装。広く書いてよく、ほかの分類にも当たればそちらが勝つ | `implementer` |
| `test` | 契約の試験。確定の対象 | `test-writer` |
| `internal` | 実装の担当が書く細部の試験。契約の試験の番号は置けない | `implementer` |
| `control` | 試験の走り方を変える物。確定の一覧に入り、後から足せない | `env-engineer` |
| `depends` | 依存の定義 | `env-engineer` |
| `generated` | 道具が作る物。`{glob, from, command}`（元のファイル・作り直す入口）か `{glob, reason}`（作り直して比べない理由） | 手では書かない（`command` の入口だけが作る） |
| `other` | 上のどれでもない物。`{glob, reason}` | `env-engineer` |

- glob は、いつもリポジトリの直下から書く。部品の根からの相対ではない
- `*` は 1 つのフォルダの中、`**` は 0 個以上のフォルダ、`?` は 1 文字、`{a,b}` はどれか 1 つ。角かっこは文字のまま読む。`*` と `**` は、`.` で始まる名前にも当たる
- `!` で始まる物は除く。書いた順は関係しない。大文字と小文字は分ける
- 根の外にある直下のファイル（`go.mod` など）は、フォルダの無い名前で指せば部品の物になる。ほかの根の外は指せない
- 汎用版が使う場所（`docs`・`specs`・`tools`・`script/gn`・`db`・`docker`・`tests/steps` など）は、どの部品の物でもない。根を `.` にしても入らない。`db` と `docker` と `tests/steps` は、根に名前で書けば部品の物になる（`roots: [., db]`）
- 直下の汎用版のファイル（`project.yaml`・`pyproject.toml`・`CLAUDE.md` など）と `tests/conftest.py` は、`*` や `?` のある glob では部品の物にならない。名前で書いたときだけなる
- 汎用版が配ったファイル（同期の記録にある物）は、部品の根の下でどの分類にも当たらなくてよい。新しい案件に入っている `src/app/` の雛形は、使わない技術なら消してよい
- 2 つの部品が使う直下のファイル（`settings.gradle.kts` など）は、どちらか 1 つの部品にだけ書く
- `script/gn/` の入口と、適合の例（`script/gn/<部品>/conform/`）を書く担当は `env-engineer` で、人の承認が要る

- `outside`（部品でも汎用版の場所でもない所。見本のデータなど）を書く担当は `env-engineer` である。`tests/` の下だけは `test-writer` が書く
- 細部の試験（`internal`）は、契約の試験とは別の置き場所に分ける。同じ入れ物（Go の package など）に置くと、初期化の処理が確定した試験にも効く言語がある

### 確定の対象

契約の試験の確定では、次のファイルの指紋を取り、後から変えさせない。

- その機能の `test` のファイル
- 全部の部品の `control` のファイル。どの部品の確定にも、全部の分を入れる
- `tests/` の下の汎用版の場所: `tests/e2e`・`tests/external`・`tests/golden`・`tests/steps`。シナリオの手順・画面の試験・正解の値で、定義に何を書いても対象から外れない。`tests/tools` は汎用版の道具の試験なので入らない

## 守りが見る物

定義を書いた案件だけが、次のとおりに動く。同梱の部品（`bundle`）の中は、担当の表（`.claude/hooks/policy.json`）のままである。

| 守り | 定義の使い方 |
|---|---|
| 書く場所（`guard_write`・`guard_bash`） | `implementer`・`test-writer`・`env-engineer` は、分類の表の担当だけが書ける。フォルダや `*` を指す命令は、当たる今あるファイルの全部を見る。`cd`・`git -C`・呼び出したときの今の場所を追い、実際に書く場所で見る。場所か名前が決まらない書き先（変数で移る・`cd $(…)`・`xargs rm` など）は止めるので、直下からのパスをそのまま書く。`dependency_commands` の命令は、実装と試験の担当には打たせない。どの分類にも当たらないファイルは、3 つの担当のどれも書けない |
| テストの確定（`test_lock.py`） | 「確定の対象」のとおりに指紋を取り、`uts` を書く。試験の名前から番号が 1 つも読めなければ確定しない |
| 順の確かめ（`loop_check.py`） | 実装と試験の見分けを分類で決める。試験の確定が実装より先にあるか（DL2）は部品ごとに見る。入口・定義・試験の走り方の変更は、実装と同じコミットに入れない（DL3）。定義を足す・変える・消す変更は、実装の変更と同じ PR にも入れない（下の「定義を入れる順」） |
| 赤の確かめ（`red_check.py`） | 渡したパスを部品ごとに分け、部品の試験は `entry.test` で走らせて、落ちた理由に未実装の印があるかを見る。前に確定した UT は、通るか、印で落ちるかのどちらかであること |
| 仕様と試験の対応（`spec_check.py` の U3・U4） | 番号は、定義で選んだ契約の試験からも読む。部品の試験はここでは走らせず、その部品の名前を知らせに出す |
| 終わりの確かめ（`stop_check`） | 実装のループの終わりに、部品ごとの `entry.test` を走らせ、結果を「合格の条件」で見る。満たさなければ終わらせない。入口が main の記録と違う間は、走らせずに「人の承認を待っている」と出して止める。ほかの検査と合わせて 860 秒までに終わる長さにする |
| 人がいない間に打てる命令 | `script/gn/<部品>/` の入口は、中身・実行の印・ファイルの一覧が main の記録と同じときだけ打てる。入口の変更は、先に PR にして人の承認を得る（`CODEOWNERS` と、案件リードが人を待つ一覧に入っている）。入口を中で走らせる道具（環境をそろえる道具など）も、同じ照らしを通す。人がいる時は、承認の前でも、人が中身を読んで `! script/gn/<部品>/test <結果のフォルダ>` を打てる。同じ照らしを、入口を起こす直前にも `tools/stacks/launch.py` がする。道具・シェルの台本・pytest のどこから呼んでも止まる（台本に `script/gn/` の入口を直に書いた分は見えないので、入口は必ず道具から打つ）。人が打ったと見るのは、端末・Claude Code の会話・GitHub の job から打った時だけで、切り離した処理（`setsid -f` など）・定時の処理・コンテナの job では、承認された入口だけが動く。同じ案件（worktree も）のどこかで無人の作業が動いている間は、人が別の端末で打っても、承認の前の入口は動かない。終わるのを待つか、別の複製（`git clone` で作る。worktree は同じ案件と見る）で試す。会話が終わっても、会話が起こした常駐の処理が残っていると止まるので、止まる文に出た処理の中身を確かめて `kill 番号` で止める。人がいない間の目印（`GROWTHNOW_` の環境変数）を外す・書き換える命令は止める |

- 定義が使えない（写しが古い・壊れている・名前の書き間違い）間は、3 つの担当の書き込みと、確定・順・終わりの確かめを止める。定義を書く `system-architect` は止まらず、直せる
- 確定した UT の番号を題に書いた実装のコミット（`feat: 緑 UT-001 …`・`refactor: … UT-001`）は、同じ部品の別の機能を後から確定しても、今ある実装の直しなら DL2 に当たらない。新しい実装のファイルを足していれば DL2 で止める。通したコミットは知らせに出す
- 入口が呼ぶ台本は `script/gn/` の下に置く。ほかの場所の台本は、main の記録と比べる対象にも、人の承認の対象にも入らない
- `dependency_commands` には、包みの命令（`./mvnw`・`./gradlew` など）も書く。書いた名前の命令だけを止めるため、`mvn` だけを書くと `./mvnw` は止まらない
- `db` を部品の根に書いても、`db/schema.sql` と `db/migrations/` は、どの担当も手で書けない（`tools/gen_ddl.py` が作る物として、定義より先に止める）
- コマンドの文字から書き先を読むので、知らない命令や台本の中で書く物は分からない
- 緑の題にシナリオを書くときは、`.feature` にあるシナリオの名前をそのまま入れる

### 定義を入れる順

定義を足す・変える・消すときは、定義（`build-definition.yaml`・`.json`）と入口（`script/gn/`）だけの PR を先に出し、人の承認を得て main に入れる。実装はその後の PR に入れる。同じ範囲に実装があれば DL3 で止める。実装かどうかは、変える前の決めと変えた後の定義の両方で見て、どちらかが実装と言えば実装と数える。

### 骨組みのコミット

`red.skeleton: true` と `entry.test` のある部品では、試験の確定より前に、題が `feat: 骨組み …` のコミットで中身の無い実装を置ける。守りは、足した行に未実装の印（`red.marker`）があることと、後に同じ部品の試験が確定されることを見る（DL8）。

PR の CI は、UT を新しく確定したコミットを全部取り出し、その上で試験を走らせ直す。その確定で足した UT が印で落ちなければ（骨組みに答えが書いてあれば）止める。わざと通る試験は、赤の確かめと同じに、実行の記録の `red_allow` に理由を書く。試験の無い所に書いた答えは機械では分からないので、足した行数を知らせに出し、レビューで差分を読む。

## CI が部品ごとに走らせる物

`ci.yml` の `parts` が、案件が自分で書いた部品 1 つに 1 組を立て、次を順に走らせる。1 つの部品が落ちても、ほかの部品の結果は出る。道具は `tools/stacks/parts.py` で、手元でも同じ命令を打てる。

| 段 | 命令 | 見る物 |
|---|---|---|
| 用意 | `parts.py prepare <部品>` | `setup` と `build` が 0 で終わる。`env.services` があれば DB を起こす |
| 点検 | `parts.py lint <部品>` | `lint` が 0 で終わる |
| 試験 | `parts.py test <部品> --base <比べる元>` | 「合格の条件」を満たす |
| 生成物 | `parts.py generate <部品>` | `command` で作り直した物と差が無い |
| 赤の見直し（PR だけ） | `parts.py replay <部品> --base <比べる元>` | 確定のコミットの上で、足した UT が未実装の印で落ちる |

- 入口の無い段は「見ていない」と、`absent` の理由を付けて出す
- 部品が無い案件（定義が無い・同梱の部品だけ）では、無いことを定義から確かめた 1 組（名前は `-`）が合格を返す。定義が読めなければ不合格である
- 定義から部品を消すか名前を変えたとき、確定の一覧にその部品の UT が残っていれば不合格である。比べる元では走っていた試験の入口を無くしたときも同じである
- `app` の job は、シナリオが部品を外から叩けるように、全部の部品の用意を先にする。部品の DB のつなぐ先は、ほかの段に渡さない
- 毎晩の検査も、部品の用意と試験を回す。画面の試験（`tests/e2e/`）の前は、台本 `docker/e2e-up.sh` があればそれを、無ければこの定義の入口でアプリを起こす。取り寄せる道具の新しい版で動かなくなったことが分かる

## 指摘

| 符号 | 止める物 | 直し方 |
|---|---|---|
| `S1` | JSON が定義と合わない。定義に似た名前のファイル（`build_definition.yaml` など）は知らせるだけ | `compile` を打って作り直す。名前を `build-definition.yaml` に直す |
| `S2` | 欄の誤り・理由の無い空・入口の実物が無い | 知らせの欄を直す |
| `S3` | 部品の中の、どの分類にも当たらないファイル | 正しい場所へ動かすか、分類に足す |
| `S4` | 部品でも汎用版の場所でもないファイル。`tools` などにある、同期の記録に無いファイル。汎用版と人の場所にある、部品の実装と同じ拡張子のファイルは知らせるだけ | 部品に入れるか、`outside` に理由を書く |
| `S5` | 2 つ以上の分類か部品に当たるファイル。確定の対象の場所（`tests/steps` など）を `source` か `internal` にした | 片方の glob から `!` で除く |
| `S6` | `source` か `internal` に、契約の試験の番号がある。`internal` は注記の行を除いてどこにあっても、`source` は題の頭か関数の名前にあれば止める | 試験を `test` の場所へ動かすか、glob を直す |
| `S7` | 大文字と小文字だけが違う 2 つの名前・別の分類やフォルダを指すリンク | 名前を変えるか、リンクをやめる |
| `S8` | 単体テスト仕様か確定の一覧の UT の部品が決まらない。確定した試験が確定の対象から外れた。一覧の UT が、仕様の部品か確定したファイルの中の番号と合わない | `modules.yaml` の行に `component` を書く。定義か一覧を直す |
| `S9` | 実装に汎用版の内部の語（道具が読む環境変数の名前・入口と確定の一覧の場所）がある。未実装の印は書ける | 実装から消す |

定義の無い案件では、どれも知らせるだけで止めない。

## 入口の約束

入口は `script/gn/<部品>/` に置く実行できるファイルで、言語は問わない。リポジトリの直下で走り、うまくいけば 0、だめなら 0 以外で終わる。

| 入口 | 渡される引数 | すること |
|---|---|---|
| `setup` | 空のフォルダの絶対パス | `env.tools` の版で道具を入れ、入った版を、渡されたフォルダの `versions.txt` に「名前・タブ・版」で 1 行ずつ書く |
| `build` | なし | 組み立てる |
| `test` | 1 つ目は結果を書く空のフォルダの絶対パス。続けて `UT-001` の形の番号を空白で区切って 0 個以上 | 試験を走らせ、結果を渡されたフォルダの下に `*.xml` で書く。何本に分けても、入れ子にしてもよい。番号があればその試験だけ、無ければ全部を走らせる |
| `lint` | なし | 点検する |
| `start`（常駐する物） | なし | `alive.url` に書いた番号（ポート）で起き、止める合図まで前に出たまま動く |
| `start`（終わる物） | 処理に渡す引数（ジョブの名前・対象の日など。中身は案件が決める） | 引数をそのまま処理に渡し、処理の成否を終了コードで返す |
| `db_reset` | なし | `env.services` が起きた後に呼ばれる。DB を、表と決まった初期の値だけがある状態に戻す。何度打っても同じ状態になる |
| `seed` | なし | 画面の試験のための見本データを入れる。`env.services` のある案件だけが書ける。`db_reset` の後の DB と、起きた後の部品に対して呼ばれる。アプリの API から入れても、DB に直に入れてもよい |
| `generated` の `command` | なし | 生成物を元の場所に作り直す。CI が差分の無いことを見る |

- 結果のフォルダは引数だけで渡る。環境変数で試験に渡してはいけない。試験の中で動く実装から、結果の置き場所が見えるためである
- 失敗を飲み込まない。1 件でも落ちたら 0 以外で終わる
- 手元の環境変数は、動くのに要る物（`PATH`・`HOME`・`USER`・`SHELL`・`LANG`・`LC_*`・`TZ`・`TMPDIR`・`CI`・証明書・代理の設定）だけが渡る。ほかに要る物は `env.pass` に名前を書く。落ちた時は、渡さなかった名前が知らせに出る
- 入口が終わると、残した子も組ごと止める。入口の中で、動かし続ける物を起こさない（起こすのは `start` だけ）
- 改行は LF で書き、1 行目を `#!` で始め、実行の印を付ける（`git update-index --chmod=+x <入口>`）。どれが欠けても `R0` になる
- 入った版は、点で区切った単位で `env.tools` の版と照らす。`3.1` と書けば `3.1.4` は合い、`3.10` は合わない
- `db_reset` は、試験の前と、シナリオの 1 本ごとの間に呼ばれる。2 つの部品が同じ DB を使うなら、片方に書き、もう片方は `absent` に理由を書く
- 部品は一緒に起こされるので、`alive.url` の番号は部品ごとに変える

## 道具と DB をそろえる

`env.tools` と `env.services` を書いた部品の道具と DB は、`tools/stacks/environment.py` が手元でも CI でも同じ手順でそろえる。定義の無い案件と同梱の部品では、何もせずに 0 で終わる。

| 命令 | すること |
|---|---|
| `uv run python tools/stacks/environment.py check` | DB を起こす compose のファイルを確かめる。Docker は要らない |
| `uv run python tools/stacks/environment.py prepare` | `check` → `setup` と版の照らし → DB を起こして healthcheck の合格まで待つ → `db_reset` を 2 度。2 度目で、表のある DB からも戻せることを見る。途中で落ちるか止められたら、起こした DB を片付ける |
| `uv run python tools/stacks/environment.py reset` | `db_reset` を打つ。この道具が起こした DB が動いている時だけ打つ |
| `uv run python tools/stacks/environment.py down` | この道具が起こした DB を、データごと消す |

- どの命令も `--component 部品` で部品を選べる。同じ DB を使う別の部品が `db_reset` を持つときは、その部品もそろえる
- 配る `ci.yml` と `nightly.yml` は、`parts.py prepare` からこの道具を呼ぶ。案件が足す job では、checkout と `uv sync` の後に `uses: ./tools/stacks/env` と書いて呼ぶ（`with: {component: 部品}`）。接続の値は、後の段に環境変数で渡る
- 試験の間に戻す道具は、`environment.Environment(root)` を 1 度作り、試験ごとに `reset()` を呼ぶ。接続の値は、その後の `values` にある。同じ DB を取り合うので、試験は 1 本ずつ回す
- 終了コードは 0 = そろった、1 = 確かめの誤りか入口・DB の失敗、2 = 始められない（定義が使えない・Docker が無いか別の機械の物・DB をまだ起こしていない・戻す入口が無い・入口を走らせられない）
- `setup` が取り寄せる物は、OS と機械の種類（`uname -s`・`uname -m`）で選ぶ。用意の無い種類なら、取り寄せる前に止まる。書き方は手本の「機械の種類」
- 人がいない間の照らしには限りが 3 つある。後から見る守りと、PR での人の承認で補う
    - 無人の作業が終わった後に動き出す処理と、別の利用者（`sudo`・`su`）で動かす処理は、見分けられない
    - 会話の途中で任せた時の印（`.claude/state/lead/active`）はファイルなので、消されれば外れる。古い印が残っていると人の入口も止まるので、止まった文にある `rm` を人が端末で打って外す
    - 目印を付けずに始めた `claude -p` は、人がいると見る。`/proc` の無い機械（Mac）では、`ps` が環境を出さない処理を見落とす
- `reset --values <ファイル>` は、戻した後の接続の値を JSON で書く。案件の外の、まだ無いファイルだけに、本人だけが読める形で書く。戻しが落ちたら残さない
- `--past` は、赤の見直しの道具が、別の場所に作った写しに付ける指定である。人がいない間でも、main が前に指した版の入口と丸ごと同じなら打てる。手で付けるものではない
- `versions.txt` は `setup` の申告である。道具は、書かれた版を定義と照らすだけで、入口がその道具を使うかは見ない。どの入口も、始めに同じ `PATH` の文を読む

`db_reset` はデータを消すので、つなぐ先は人が書かず、道具が決める。外の番号は Docker が空いている物から取り、`prepare` と `reset` のたびに、今動いている自分の組に番号を聞いて渡す。手元の接続の設定は `db_reset` に渡さない。つなぐ先の Docker がこの機械の物でなければ（`DOCKER_HOST`・`DOCKER_CONTEXT`・`docker context`）、起こす・戻す・止めるのどれもしない。

DB のファイルの決まり。`check` が見る。

| 書く物 | 決まり |
|---|---|
| `x-env`（一番外） | 接続の値を「名前: 値」で書く。入口・試験・アプリに、同じ名前の環境変数で渡る |
| `x-env` のつなぐ先 | 穴で書く: `${db.host}`・`${db.port}`・`${db.address}`（`住所:番号`）。`db` は `services` の名前。URL なら `mysql://app:合言葉@${db.address}/app`。Oracle なら `jdbc:oracle:thin:@//${db.address}/名前` か `jdbc:oracle:thin:@${db.address}:名前`。名前に HOST・ADDR・SERVER・PORT・URL・DSN などのある値は、穴が無ければ誤り |
| `x-env` のほかの値 | 利用者・合言葉・DB の名前。英数字と `_` と `-` だけ |
| `image` | 版を固定する。`latest`・版なし・変数は誤り |
| `healthcheck` | 起きたことの確かめ方。無いと、起きる前に試験が始まる |
| `ports` | DB の中の番号だけを書く（`"3306"`）。穴を使う物は 1 つだけ |
| `volumes` | この組だけの入れ物は名前だけを書く。手元のフォルダは、読むだけ（`:ro`）の時だけ付けられる |
| 変数 | `${名前}` と、値の無い環境変数は誤り。手元の環境変数が DB に入り、手元と CI で違う物になる。入れ物の中で読む変数は `$$` と書く |
| 書ける欄 | 上のほかは `build`・`platform`・`environment`・`tmpfs`・`command`・`entrypoint`・`user`・`depends_on` など。`container_name`・`network_mode`・`env_file`・`profiles`・`extends`・`include` は書けない |

`check` が見るのは上の形だけで、別の DB につながる書き方の全部は見切れない。次は人の承認で見る: 入口の台本に直に書いたつなぐ先・手元の設定のファイル（`~/.my.cnf` など）を読む入口・つなぐ先だと名前から分からない値。

`env.services` の無い部品は `db_reset` を持てない。ファイルだけの DB（SQLite など）は、試験が自分の一時のフォルダに作る。

入口と DB のファイルの例は、案件の `.claude/skills/env-setup/references/components.md` にある。

## シナリオを外から叩く

受け入れのシナリオ（`specs/features/`）と手順（`tests/steps/`）は、部品を何の技術で作っても同じ書き方にする。手順は部品の中を呼ばず、起こしたアプリに HTTP を送るか、コマンドを打って、返ってきた物だけを見る。

```python
@when(parsers.parse("金額 {amount:d} の受注を登録する"))
def _(box, outside, amount):
    box["reply"] = outside.http("POST", "/orders", json={"amount": amount})

@then(parsers.parse('受注の状態は "{state}" になる'))
def _(box, state):
    assert box["reply"].status == 201, box["reply"].text
    assert box["reply"].json()["state"] == state
```

`outside` は `tests/conftest.py` が配る fixture で、頼んだ試験でだけ動く。頼まない試験と、定義の無い案件の動きは変わらない。

| 書き方 | すること |
|---|---|
| `outside.http(方法, 道筋, json=, data=, headers=, component=, timeout=30)` | 常駐する部品に送る。返り値は `status`・`headers`・`text`・`body`・`json()`。4xx と 5xx も返り値で受ける。転送（3xx）は追わない。常駐する部品が 1 つなら `component` は要らない |
| `outside.run(部品, 引数…)` | 終わる部品に引数を渡して走らせる。返り値は `code`・`out`・`err`・`ok`（`alive.exit` と同じ終了コードか） |
| `outside.url(部品)` | 部品の URL の頭（`http://127.0.0.1:番号`） |

### 起こす順

1. この案件と、使う番号（ポート）の鍵を取る。ほかの実行が使っているか、番号がふさがっていれば、ここで止まる。鍵は部品を止めるまで持つ
2. 起動の入口がある部品を全部 `build` する（1 回の実行で 1 度だけ。古い組み立てを試さないため）
3. `db_reset` を打つ。`env.services` を書いた案件では、DB をそろえる道具（`tools/stacks/environment.py`）に打たせ、接続の値を部品に渡す。その道具が起こした DB でなければ、データを消さずに止まる
4. 常駐する部品を全部 `start` し、どれも `alive.url` が `alive.expect` を返すまで待つ。上限は 120 秒。応えた相手が、起こした部品のプロセスかも見る
5. シナリオを 1 本走らせる。次のシナリオの前に、また `db_reset` を打つ
6. 全部終わったら 0.5 秒だけ待ち、部品がまだ応えるかをもう一度見る。最後の返事の後に落ちた部品を見逃さないためである。その後に止める合図を送り、20 秒で終わらなければ止め切る。止めた後に番号（ポート）が空かなければ、落ちる。試験が途中で止められても、部品は残らない

- 同じ案件を 2 つ同時に走らせることと、同じ番号を使う 2 つの作業場所を同時に走らせることはできない。後から始めた方が止まる。ほかのアプリに当たって合格と読まないことと、動いている側の DB を途中で消さないことのためである
- 番号を開いたプロセスを見分けられないとき（入れ物で動かす入口・`/proc` の無い OS）は、そう出して鍵だけで守る
- シナリオの途中で部品が落ちれば、そのシナリオが落ちる。どのシナリオの終わりにも、部品が応えるかを見る。合間に落ちていれば、次のシナリオが落ちる。どちらも、その次の前に起こし直す
- `db_reset` が戻すのは DB だけである。アプリのメモリーやファイルに残る物は戻らない
- DB の接続の値は、`db_reset` の後に打つ `start`・`seed` と終わる部品に渡る。初めの `build` には渡らない
- 部品に渡る環境変数は「入口の約束」のとおりで、手元の接続の値・鍵・試験の道具の物（結果の置き場所など）は渡らない

### 未実装と、誤りの見分け

| 起きたこと | 出る物 | 読み方 |
|---|---|---|
| 応答（404 と 405 を除く）か出力に `red.marker` の印がある | `Unimplemented`（`AssertionError` の仲間） | 未実装 |
| 印が無く、手順の `assert` が落ちた | `AssertionError` | 実装の前なら、URL や項目の名前の打ち間違いを疑う |
| 起きない・応えない・入口が落ちた・番号が使われている | `StackError` | 環境か入口の誤り。部品の記録の終わりも出す |
| `outside` を使う手順が、起動の入口を持つ部品の中を import した | `StackError` | 手順を、外から叩く形に直す |
| 手順が `Unimplemented` を `except` や `pytest.raises` で受けた | `StackError` | 受けない形に直す。実装の前から通って見えるためである |

骨組みを置く段では、アプリが起きて `alive.url` に応え、まだ無い機能には印を含む応答（HTTP なら 501）を返す所まで作る。起きないと、赤でなく環境の誤りになる。どの道筋にも印を返す骨組みにしない。道筋の打ち間違いが、未実装に見えるためである。

`outside` を使った試験には、結果の記録に印（`outside`）が付く。

- 部品の中の import は、手順のファイルと `conftest.py`、そこから import する `tests/` の下のファイルまでたどって見る
- 手順が部品のファイルをコマンドで直に打つ形は、機械では見ない。レビューで見る
- 「fixture 'outside' not found」と出たら、`tests/conftest.py` が前の版のままである。案件で直していると、同期で入れ替わらない。汎用版の物に合わせる

## 画面の試験の起動と見本データ

毎晩の画面の試験（`tests/e2e/`）の前に、部品を起こして見本データを入れる。

| 命令 | すること |
|---|---|
| `bash tools/stacks/e2e-up.sh` | `docker/e2e-up.sh` があれば、それを打つ。無ければ次の `up` を打つ。`--check` を付けると、起こし方があるかだけを見る |
| `uv run python tools/stacks/outside.py up` | `build` → `db_reset` → `start` → `seed` の順に打ち、部品を起こしたまま終わる（見張りのプロセスが 1 つ残る）。途中で落ちるかやめたら、起こした物を止めて 0 以外で終わる |
| `uv run python tools/stacks/outside.py down` | `up` が起こした部品だけを止める。DB は止めない。番号（ポート）が空かなければ 1 で終わり、記録を残す。`up` の記録が無ければ、そう言う |
| `uv run python tools/stacks/outside.py url 部品` | 部品の URL の頭を出す |

- DB を使う案件では、先に `uv run python tools/stacks/environment.py prepare` で道具と DB をそろえる
- 承認の前の入口を `up` で起こせるのは、人が端末か会話から打ち、この案件で無人の作業が動いていない時だけである。起きた部品は、`up` が終わった後も動き続ける
- `up` は `db_reset` を打つので、`env.services` の DB の中身は消える
- `db_reset` と `seed` は、道具が起こした DB（`env.services`）のある案件でだけ書ける。無い案件で打つと、手元の設定が指す開発用や外の DB に届くためである
- 部品の記録は `out/nightly/app/` に残る。`up` の記録は `up.log`。このフォルダを消すか、作業場所を動かすと、見張りが気づいて部品を止める
- 起動の入口が無い部品（同梱の `python-api` と `react-web` など）は起こさず、名前と理由を出す。その部品も要る画面の試験は、今までどおり `docker/e2e-up.sh` を書く

## 結果の読み取りの約束

**合格の条件**: 入口の終わりの値が 0 で、確定した UT が全部 1 回以上走り、全部の試験に印（落ちた・誤り・飛ばした・知らない物）が無い。CI と終わりの確かめは、この 1 つで決める。

| 符号 | 止める物 |
|---|---|
| `R0` | 確かめていない: 入口を走らせられない・時間切れ・試験の前に DB を戻せない。合格とも、試験が落ちたとも言わないが、CI は不合格にする |
| `R1` | 結果のファイルが無い・壊れている・前の結果である・集計の数と試験の行の数が違う |
| `R2` | 終わりの値と結果が食い違う（落ちた試験があるのに 0・落ちた試験が無いのに 0 以外） |
| `R3` | 1 件も走っていない |
| `R4` | 落ちた試験がある。同じ UT の試験が複数あれば、1 つでも落ちたら止める |
| `R5` | 飛ばした試験か、合格と言えない印の試験がある。番号の無い細部の試験も同じである |
| `R6` | 確定した UT が走っていない |
| `R8` | 1 つの試験の名前に UT が 2 つ以上ある |

- 判定は結果のファイルでする。渡したフォルダの下の全部の `*.xml` を読む。壊れた XML があるとき、`*.xml` が無くほかの拡張子のファイルだけがあるときは不合格である
- 1 件も走っていなければ、終了コードによらず「走っていない」とする。落ちた印が無いのに入口が 0 以外で終わったら不合格である
- 集計の数（`tests`・`skipped` など）は合否に使わない。試験の行の数と違うときだけ、行が抜けているとして止める
- 赤は、落ちた試験の理由（`failure`・`error` の中）に未実装の印（`red.marker`）があるときだけ正しい赤と認める。試験の名前や標準出力にある印は数えない。骨組みを使わない技術でも同じである。結果のファイルが無い（組み立ての失敗など）ときは「確かめていない」とし、赤の記録を出さない
- 合格と数えるのは、落ちた・誤り・飛ばしたの印が無く、`status` の欄が無いか、合格を表すと決めた値のときだけである。知らない値は合格にしない
- 番号は試験の名前から読む。入れ物（クラスなど）の名前にだけある番号は、走ったことにしない
- 1 つの試験の名前に書ける UT は 1 つまでである。1 つの UT を、いくつかの試験に分けるのはよい
- 走ったかを求める UT は、確定の一覧に載った物だけである。仕様をまとめて凍結し、1 機能ずつ作ってよい。一覧に無い UT が走ったときは知らせる（確定していない試験を止めるのは、確定の確かめである）
- 確定の一覧にその部品の試験が 1 件も無く、契約の試験のファイルも無い間は「まだ無い」と出して通す。1 件でも確定した後の 0 件は不合格である。まだ無い間でも、細部の試験があるのに 1 件も走らなかった時（`R1`・`R3`）、実装か細部の試験があるのに入口が 0 以外で終わった時と、入口の中の道具が無い時（126・127）は `R2` で止める。試験が無いと 0 以外で終わる道具は、入口の中で 0 に直す
- 赤の確かめは、見た物を全部出す。契約の試験に混ざった番号の無い試験・試験の外の失敗（前準備や後始末）・走らなくなった確定済みの UT・ファイルから読めない番号も行になり、正しい赤か、理由を書いて許した物でなければ確定しない。通った細部の試験は、名前か入れ物の名前が契約の試験のファイルに無ければ、行にしない

## 確定の一覧の形

確定の一覧（`docs/00-project/test-locks/<機能>.json`）に、確定した UT と部品を `uts` で持つ。1 つの一覧に 2 つの部品の UT を入れてよい。

```json
{"feature": "sales/order", "files": {"パス": "指紋"}, "uts": [{"id": "UT-001", "component": "api"}]}
```

- 載せる UT は、その機能が受け持つ分（単体テスト仕様の機能から決まる）である
- 一覧の UT は、仕様の部品と同じ部品で、確定したファイルのどれかに番号があること。確定したファイルの試験の番号は、どれかの一覧に載っていること。違えば `check` が止める
- `uts` の無い一覧は、確定したファイルの中の番号と、そのファイルの部品で読む。前に作った一覧は直さなくてよい
- 骨組みの後の赤の見直しは、その確定で足した UT だけが赤で、前からある UT は通ることを見る
- 見直しは、確定した時の入口で走らせる。人がいない間は、その入口が、main が一度でも指した版と丸ごと同じ時だけ走る。履歴の浅い取り出しでは前の版が見つからないので、見直しの前に止まる（CI の job には `fetch-depth: 0` を書く）

## UT と部品の対応

契約の試験を持つ部品が 1 つなら、何も書かなくてよい。2 つ以上なら、`modules.yaml` の行に `component: 部品の名前` を書く。単体テスト仕様の `target.module` から部品を引く。

### 番号の書き方

`unit_id` を書かなければ、契約の試験の番号は、引用符で囲んだ題の頭か、関数の名前から読む。注記や、文の途中の番号は読まない。

題を行の頭・表・段落の名前に書く技術（Robot Framework・COBOL・CSV の表など）では、`unit_id: 'UT-(\d+)'` のように番号の形を書く。書いた部品では、契約の試験のファイルの、注記の行を除いた全部の番号を読む。

- 契約の試験でない UT の番号を、注記の外に書かない。その番号も確定の対象になり、走らなければ止まる
- 結果のファイルの試験の名前にも、同じ形の番号が要る

### COBOL の例（COBOL Check）

COBOL Check は題を `TESTCASE 'UT-001 …'` と引用符で書くので、`unit_id` は要らない。結果は、設定 `test.results.format = xml` と `test.results.format.style = JUnit` で、この約束の形になる。

```yaml
    files:
      source:  ["apps/batch/src/**/*.cbl", "apps/batch/copy/**/*.cpy"]
      test:    ["apps/batch/test/**/*.cut"]
      control: ["apps/batch/config.properties"]
    results: {unit: junit-xml}
    red:     {skeleton: true, marker: GN_NOT_IMPLEMENTED}
```

入口 `test` は、COBOL Check を打った後に、結果を渡されたフォルダへ写し、落ちた試験があれば 0 以外で終わる。

```sh
#!/bin/sh
out=$1
cd apps/batch || exit 2
rm -rf testruns                                          # 前の回の物を全部消す
java -jar "$COBOL_CHECK_JAR" -p GOUKEI || exit 2          # 渡された番号では絞れないので、いつも全部を走らせる
cp testruns/testResults.xml "$out/" || exit 2
! grep -q '<failure' testruns/testResults.xml
```

- 公式の起動の台本は、組み立て（`cobc`）の成否を見ずに `testruns/` の実行の物を起こす。前の回の物が残っていると、組み立てに落ちても前の版の試験が走って合格するので、始めにフォルダごと消す
- 落ちた試験があっても、COBOL Check 自身は失敗として終わらない（試験のプログラムの終了コードが 4 までなら続ける作り）。最後の行が無いと `R2` で止まる
- 題は 80 バイトまでで、半角のピリオドから後ろは結果に出ない。番号は題の先頭に書く
- 落ちた理由には、比べた項目の値が `EXPECTED <…>, WAS <…>` の形で出る。未実装の印は、骨組みで文字の項目に入れる。数の項目だけを返す処理は、状態を返す文字の項目を 1 つ設計で決め、期待に書く。項目が短ければ `red.marker` を 4 文字以上の短い印にする
- 1 件が異常終了すると残りが走らず、番号でも絞れない。その回は「走っていない」で止まるので、異常終了を先に直す
- `COBOL_CHECK_JAR` は `env.pass` に名前を書くか、`setup` が置いた場所を入口に書く
- 形は公式のリポジトリ（github.com/openmainframeproject/cobol-check、2025-11-27 の版）の設定の説明と出力の部分を読んで決め、同じ形の結果を読めることを試験で見ている。COBOL Check と GnuCOBOL を実際に動かして通すことは、まだしていない

## 最小の案件

道具と CI の動きを、小さな案件で確かめるための物である。客先の案件は `/new-project` と `/pj` から始める。次の順に、書いてあるまま置けば、骨組みから緑まで CI に通る。汎用版の試験が、この順で動かしている。

1. 汎用版のリポジトリで `uv run python bin/new_project.py --repo <持ち主>/<名前> --dest <置き場所> --local` を打ち、案件を手元に作る。できた案件で `uv lock` を打ち、`uv.lock` も残す
2. 同梱の見本 `src/app/__init__.py` を消す（定義に `src/` を使う部品が無いため。残すと `S4` になる）
3. 定義と入口と依存の定義を置く。`.claude/skills/env-setup/references/components.md` の「例: TypeScript と Node」にある。入口には実行の印を付け、`package-lock.json` を作る
4. 下の原本を置く。要件 5 つ・技術スタック・モジュール・プログラムの分け方・単体テスト仕様・シナリオである
5. `uv run python tools/stacks/stack.py compile`、`uv run python tools/coding_std.py build`、`uv run python tools/program_list.py write` の順に打つ
6. `uv run python tools/stacks/stack.py check` と `uv run python tools/spec_check.py --build` が 0 で終わることを見て、main に入れる。ここまでが設計と環境である
7. 枝 `build/fee` を切り、1 つずつコミットする。順と題は `/build-loop` と同じである

| 順 | 置く物 | 打つ命令 | コミットの題 |
|---|---|---|---|
| 1 | 骨組み（`apps/api/src/`）。例は `.claude/skills/build-loop/references/skeleton.md` | なし | `feat: 骨組み locker/fee` |
| 2 | シナリオの手順（`tests/steps/locker/fee/test_fee.py`） | `uv run python tools/red_check.py tests/steps/locker/fee --trailer` | `test: 赤 シナリオ locker/fee`。命令の最後の行を本文に貼る |
| 3 | 単体の試験（`apps/api/test/fee.test.ts`） | `uv run python tools/red_check.py apps/api/test/fee.test.ts --trailer` | `test: 赤 UT-001・UT-002・UT-003`。同じ |
| 4 | 確定の一覧 | `uv run python tools/test_lock.py lock --feature locker/fee` | `test: 確定 locker/fee` |
| 5 | 実装（`apps/api/src/fee.ts` の中身）と、プログラム一覧 | `uv run python tools/program_list.py write` | `feat: 緑 UT-001・UT-002・UT-003` |

- タグ `spec/v1` を打っていない間、単体テストの抜け（U3）は「見ていない」の知らせのまま通る
- 最小なので、設計の凍結（`spec_check.py --release spec`）は通らない。足りない原本の名前が出る

```yaml docs/01-requirements/00-input/rfp-items.yaml
items:
  - {id: RFP-001, text: 貸しロッカーの料金を、預けた時間から出す, kind: 要求, route: {to: [RQ-001]}}
```

```yaml docs/01-requirements/01-requests/requests.yaml
items:
  - {id: RQ-001, text: 預けた時間を入れると料金が分かるようにしたい, source: [RFP-001], handling: 要件にした}
```

```yaml docs/01-requirements/02-business/stakeholders.yaml
items:
  - {id: SH-01, role: 受付係}
```

```yaml docs/01-requirements/02-business/business-requirements.yaml
processes:
  - {id: BP-01, name: 料金の案内}
items:
  - {id: BR-001, target_roles: [SH-01], process: BP-01, requests: [RQ-001], system_scope: [{step: 料金の計算, by: システム}]}
```

```yaml docs/01-requirements/03-system/functional-requirements.yaml
items:
  - {id: FN-001, name: 料金の計算, kind: 機能, br: [BR-001], inputs: [預けた時間], outputs: [料金], rules: ["3 時間までは 300 円", "3 時間を超えると 1 時間ごとに 100 円を足す", "1,000 円を上限にする"], volume: 1 日 100 件, roles: [受付係], exceptions: [預けた時間が無い]}
```

```yaml docs/02-design/00-architecture/tech-stack.yaml
meta: {title: 技術スタック（確定）, renders_to: [{doc: DOC-D01, part: "2"}]}
fit_required: true
items:
  - {id: TS-01, layer: 裏側, choice: Node.js 24 と TypeScript, status: 確定, version: "24", fit: {tech: [node@24]}, nf: []}
```

```yaml docs/02-design/05-modules/modules.yaml
items:
  - {id: MD-01, name: 料金, fn: [FN-001], component: api}
```

```yaml docs/02-design/05-modules/program-map.yaml
schema: 1
roots: [apps, script]
trim: [apps/]
skip:
  - {glob: "script/gn/**", reason: 開発の道具の入口}
layers:
  - {name: 外とのつなぎ, column: API}
  - {name: 業務の中心, column: 業務の中心}
areas:
  - {id: fee, name: 料金, about: 預けた時間から料金を出す}
  - {id: common, name: 共通, about: 起動と受け口, common: true}
files:
  - {glob: "apps/api/**/*fee*", area: fee}
  - {glob: "apps/**", area: common}
modules:
  - {glob: "apps/api/src/main.ts", key: main, name: 起動と受け口, layer: 外とのつなぎ, role: entry}
  - {glob: "apps/api/src/fee.ts", key: fee, name: 料金, layer: 業務の中心, md: MD-01}
  - {glob: "apps/**", key: null, reason: 図に出さない物}
kinds:
  - {glob: "**/*.{json,txt}", kind: データ, count: false}
  - {glob: "**", kind: プログラム, count: true}
tests:
  kinds:
    - {glob: "tests/steps/**", kind: シナリオ}
    - {glob: "apps/**", kind: 単体}
  areas:
    - {glob: "tests/**", area: common}
figures: []
```

```yaml specs/unit/locker/fee.yaml
items:
  - {id: UT-001, name: 3 時間ちょうどは基本の料金, fn: [FN-001], target: {module: MD-01, function: fee}, input: {時間: 3}, expected: 300}
  - {id: UT-002, name: 3 時間を 1 時間超える, fn: [FN-001], target: {module: MD-01, function: fee}, input: {時間: 4}, expected: 400}
  - {id: UT-003, name: 上限を超える, fn: [FN-001], target: {module: MD-01, function: fee}, input: {時間: 11}, expected: 1000}
```

```gherkin specs/features/locker/fee.feature
# language: ja
機能: 貸しロッカーの料金

  @FN-001
  シナリオ: 4 時間預けた料金を出す
    もし 4 時間預けた料金を問い合わせる
    ならば 料金は 400 円になる

  @FN-001
  シナリオ: 長く預けても上限を超えない
    もし 11 時間預けた料金を問い合わせる
    ならば 料金は 1000 円になる
```

```python tests/steps/locker/fee/test_fee.py
"""貸しロッカーの料金のシナリオを、起動したアプリに外から問い合わせて確かめる。"""
from pytest_bdd import parsers, scenarios, then, when

scenarios("locker/fee.feature")


@when(parsers.parse("{hours:d} 時間預けた料金を問い合わせる"), target_fixture="reply")
def ask(outside, hours):
    return outside.http("GET", f"/fee?hours={hours}")


@then(parsers.parse("料金は {yen:d} 円になる"))
def see(reply, yen):
    assert reply.status == 200, reply.text
    assert reply.json()["fee"] == yen
```

```ts apps/api/test/fee.test.ts
/** 料金の単体の試験。番号は単体テスト仕様と対応する。 */
import assert from "node:assert/strict";
import { test } from "node:test";
import { fee } from "../src/fee.ts";

test("UT-001 3 時間ちょうどは基本の料金", () => {
  assert.equal(fee(3), 300);
});

test("UT-002 3 時間を 1 時間超える", () => {
  assert.equal(fee(4), 400);
});

test("UT-003 上限を超える", () => {
  assert.equal(fee(11), 1000);
});
```

## 後で変えるとき

- 欄を足す: この形を配った後に足す欄は「任意」だけにする。必須や「書くか理由」の欄を足すと、今ある定義が全部誤りになる
- 欄の名前や意味を変える・消す・必須にする: `schema` の番号を上げ、この節に前の番号からの書き直し方を書く。古い番号の定義には、道具が書き直しを案内する
- 部品の `id` は、契約の試験を確定した後は変えない。確定の一覧が部品をこの名前で指すため、変えると一覧が定義と合わなくなる
- 同梱の定義で動いていた案件が自分の定義を書くときは、`python-api` と `react-web` の名前を `id` に引き継ぐ
- 分類の glob を変える: `moved` の結果を PR に貼り、人が見る。確定した試験が確定の対象から外れる変更は `check` が止める

## まだ決まっていないこと・見ていない物

- PostgreSQL 以外の表の作成の文（`own_ddl` の `glob` に当たる分。当たらない分は今までどおり照らす）と、OpenAPI 以外の IF は、設計と照らさない。層の向きも見ない
- `db_reset` が本当に前のデータを消したかは、どの DB にも効く確かめ方が無いので、機械では見ない。環境の担当が、足した行の消えることを見て返す
- 画面越しにしか確かめられない製品（ローコードなど）は、単体の試験と、試験を先に書く順を守れない。受けるときは、守れないことを承認の表に書く
- CI で確かめた技術は Node の JavaScript と Go の小さな案件である。ほかの技術は、案件で初めて使うときに確かめる
- 印まで届かずに落ちた試験は、試験の打ち間違いと、値の違いを、どの技術でも見分けられる形が無い。赤の確かめは「未確認」として止め、人が見る
- 適合の件（守りが本当に止めるかを確かめる件）の一覧は `tools/stacks/conform-cases.yaml` にあり、走らせる道具はまだ無い
