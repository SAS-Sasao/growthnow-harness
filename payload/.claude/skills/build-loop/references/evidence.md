# テストのエビデンスの撮り方の約束（結合テスト成績書 DOC-T06・単体テスト成績書 DOC-T07）

テストの実行の記録と画面の画像から、`tools/evidence_book.py` が成績書の Excel を作る。手で Excel に貼らない。
この約束は、記録をテスト仕様書の 1 件ごとに 1 対 1 で結ぶためのもの。守らない記録は `evidence_book.py check` が誤りにする。

## 1. 結ぶキー（その段のテスト仕様書と同じ番号）

内部結合テスト仕様書（DOC-T03）の元 `docs/02-design/06-tests/integration-tests.yaml`（`IT-NN`）と、外部結合テスト仕様書（DOC-T08）の元 `external-tests.yaml`（`XT-NN`）のキーを使う。
撮り方と記録の形はどちらも同じ（下の例の `IT-01` が `XT-01` になるだけ）。段は `level_cover.scenario_levels` が決め、成績書は段のフォルダ（`42-内部結合テスト`・`43-外部結合テスト`）に分かれる。

| 記録の項目 | 仕様のキー | 例 |
|---|---|---|
| `it` | `items[].id`（仕様書のシナリオ No. は items の順番） | `IT-01`・`XT-01`（どちらもその段の仕様書のシナリオ No.1） |
| `pattern` | `items[].patterns[].id` | `P1` |
| `no`（`kind: step`） | `patterns[].steps` の順番（1 始まり） | `2` = 2 番目の手順 |
| `no`（`kind: expect`） | `patterns[].expected` の順番（1 始まり） | `1` = 1 番目の期待値 |

操作・期待値の文は道具が仕様から引く。記録には書かない（書くなら仕様と 1 字も違わない文。違えば誤り）。

## 2. 置き場所

- `out/evidence/<回>/`（`out/` は Git に入れない。非公開のリポジトリなら Actions の成果物で配る。`evidence_book.py attach-check` で確かめ、公開のリポジトリでは下の「長く残す所」のとおり置かない）。`<回>` は feature と回が分かる名前（例 `order-20280215-1000`）
- 1 回 = 1 つのフォルダ。再テストは新しいフォルダにする（前の回の画像を上書きしない）
- 単体テストは `out/evidence/unit/`

### 長く残す所（リポジトリに入れない）

| 時期 | 置く所 | 残る長さ |
|---|---|---|
| 実施の間（回ごと） | 非公開のリポジトリの Actions の成果物（`actions/upload-artifact`。保存の日数は指定しない） | GitHub の既定で 90 日（リポジトリの設定で変わる。出典: GitHub Docs「Removing workflow artifacts」） |
| 工程の関門（結合テストの完了） | 非公開のリポジトリの、その版のタグの GitHub Release に、成績書と記録を 1 つにまとめたファイルを添える | Release を消さない限り残る。1 ファイル 2 GiB 未満（出典: GitHub Docs「About releases」） |

- 成績書の Excel・画像・ログ・DB の記録は **リポジトリにコミットしない**（画像で履歴が重くなり、伏せる前の値が混ざると履歴から消せない）
- **公開のリポジトリでは、上の 2 つのどちらにも置かない**。Release の添付は誰でも、Actions の成果物はサインインした誰でも取れる（出典: GitHub Docs「Downloading workflow artifacts」: read access のある人が取れる）。置く前に `uv run python tools/evidence_book.py attach-check` を回す（REST の `gh api repos/<owner>/<name>` の `visibility`（`tools/gh_rest.py` と同じ呼び方） が private か internal のときだけ終了コード 0。公開と、権限が無い・通信の失敗・空で取れなかったときは公開とみなして 1）。公開のリポジトリの証跡は、PJ 計画書の文書の置き場所（`management.documents.place`）の、権限のある共有の場に置く。workflow で画面の画像や記録を成果物に上げる段は、`if: github.event.repository.private` を付けて非公開のときだけ動かす（案件に配る `visual-check.yml` の「PNG を残す」もそうしてある。付け忘れは `test_evidence_book` が止める）
- 関門で Release に添える手順（今は手で行う。道具にするのは backlog 356）:
  0. `uv run python tools/evidence_book.py attach-check` の終了コードが 0 であること（リポジトリの visibility が非公開。公開・不明なら添えない）
  1. 結合テストの完了をレビュー指摘表（DOC-P15。レビュー記録表）に記録し、その番号と確認者・確認日を、判定した回の頭 `run.json` の `review_no`・`reviewer`・`reviewed_on` に書いて成績書を作り直す（`uv run python tools/evidence_book.py it`）。zip にする前に行う（後で書くと、添えた冊の承認の欄が未記入のまま残る）
  2. 結合テストの完了を判定した回の `out/evidence/<回>/` と `out/evidence/成績書/`（下はテストの段のフォルダ。結合テスト成績書はシナリオの段で `42-内部結合テスト/`・`43-外部結合テスト/` に分かれ、混ざらない。単体テスト成績書は `41-単体テスト/`）がそろっていることを見る。テストを手元で回したなら手元にある。配る workflow に、この記録を成果物に上げる段はまだ無い（案件の workflow に `actions/upload-artifact` の段を足した場合だけ、`gh run download <run-id> -n <成果物の名前>` で取り出す）
  3. `uv run python tools/evidence_book.py check --strict` が誤り 0 件であることを確かめる（未実施が残る回は添えない）
  4. 2 つのフォルダを 1 つの zip にまとめる。回の `results.jsonl` がファイルの一覧と `sha256` を持つので、そのまま入れる（受け取った人は `check` で照らせる）。名前は `evidence_<版のタグ>_<回>.zip`（例 `evidence_v1.2.0_order-20280215-1000.zip`）
  5. `gh release upload <版のタグ> evidence_<版のタグ>_<回>.zip` で、その版の Release に添える（Release が無ければ、版の Release を先に作る）
  6. レビュー指摘表の行に、Release の URL と zip の名前を書く

## 3. 回の頭 `run.json`

```json
{"spec_tag": "spec/v3", "commit": "abc1234", "feature": "order", "executor": "E2E の自動テスト（Playwright）",
 "env": "Chromium 1.66.1・Linux・1280x800", "started": "2028-02-15T10:00:00+09:00", "finished": "2028-02-15T10:20:00+09:00"}
```

`spec_tag`・`commit`・`executor`・`started` は必須（版と実施者と時刻の分からないエビデンスにしない）。`spec_tag` は凍結した仕様のタグ `spec/vN`、`commit` は Git の番号（16 進の 7〜40 字）だけを受ける（「最新」「unknown」「abc1234-dirty」では、どの版か分からないので誤り）。

**外部結合（`XT-NN`）の回には、相手を `with` に書く**（`本物` か `模擬`。原本の回した記録 `ran` の `with` と同じ値）。`Recorder` は環境変数 `EXTERNAL_IF_MODE`（`partner` = 本物・`mock` = 模擬）から自分で入れる。どちらも無ければ、外部結合の手順を始めずに止まる。
時刻は `+09:00` の付いた ISO 8601（時差が無いと、どちらの回が新しいか決められないので誤り）。

**1 回の実施 = 1 つの新しいフォルダ**。`Recorder` は、前の回の `run.json` か `results.jsonl` があるフォルダでは始まらない（前の版の記録が、新しい版の結果に見えるのを防ぐ）。1 回の実施で `Recorder` は 1 つ作る（pytest なら `scope="session"` の fixture）。

確認と承認の欄は、成績書を確かめた後に書き足して成績書を作り直す: `reviewer`（確認者）・`reviewed_on`（確認日）・`review_no`（承認を記録したレビュー記録表（レビュー指摘表 DOC-P15）の番号）。表紙に出し、無ければ「未記入」と出す。

## 4. 記録 `results.jsonl`（1 行 1 件）

操作の後の画面:

```json
{"kind": "step", "it": "IT-01", "pattern": "P1", "no": 2, "image": "IT-01_P01_S02.png", "at": "2028-02-15T10:10:00+09:00"}
```

期待値の確かめ（`result` は `OK` か `NG`。`actual` は見たままの値や文。画像は任意）:

```json
{"kind": "expect", "it": "IT-01", "pattern": "P1", "no": 1, "actual": "画面に「受注を登録しました（受注番号 J0000001）。確定しました」",
 "result": "OK", "image": "IT-01_P01_E1.png", "at": "2028-02-15T10:10:01+09:00"}
```

Gherkin のシナリオから回したときは `"scenario": "<feature のシナリオ名>"` を足してよい。NG の記録には、起票した不具合の管理の番号を `"defect": "BUG-012"` で足す（パターンのシートと結果の一覧の「不具合 No.」に出る）。

記録は `Recorder` に書かせる（手で書かない）。`Recorder` は行ごとに次の控えを付ける。控えが無いか、今の物と合わない記録は、`check` の誤りになり、判定も未実施になる。

| 控え | 中身 | 合わなくなるとき |
|---|---|---|
| `spec_sha` | 実施したときの仕様の文（前提・入力・手順・期待値） | 実施の後に仕様を直した（今の仕様で取り直す） |
| `run_sha` | 回の頭（版・実施者・始めた時刻・外部結合の相手） | フォルダを使い回した・回の頭だけを差し替えた |
| `sha256` | 指すファイル（画像・ログ・DB の記録）の中身 | 撮った後に差し替えた・壊れた |

手順の始めには `{"kind": "begin", …}` の行も書く。終わりの行が無ければ、手順の途中で落ちたと分かる（未実施）。手順の後の取り込み（ログ・DB）に失敗したときは、行に `capture_error` を残してから例外を投げ直す（未実施）。

`evidence_capture` の `Recorder` で取った記録には、指すファイルの `sha256`（`{"IT-01_P01_S02.png": "…", "IT-01_P01_S02.log": "…"}`）が付く。`check` は今のファイルと照らし、合わなければ誤り（撮った後の差し替え・壊れ）、`sha256` の無い記録も誤りにする。手順で止まったときは `error`（例外の文の先頭）が付き、そのパターンは NG になる。

## 5. 画像

- 名前: `IT-01_P01_S02.png`（シナリオ・パターン 2 桁・手順 S 2 桁。回はフォルダの名前で分け、成績書の見出しに回の名前と撮った時刻を出す）、期待値は `IT-01_P01_E1.png`。後ろに `_見出し` を付けてよい（道具は先頭だけ読む）。同じ回で撮り直すと、前の画像を消さずに `_2回目` を付ける。名前と記録の番号が合わなければ誤り
- 画面の大きさ 1280×800、表示している範囲（`page.screenshot(path=..., full_page=False, animations="disabled", caret="hide")`）。日付・時刻など毎回変わる所は `mask` で隠してよい（`rec.step(..., mask=[page.locator("#now")])`・`rec.expect(..., mask=[…])`。Playwright の `screenshot(mask=...)` に渡る）
- ライトの表示で撮る。ダーク・スマホ幅は見かけの検査（段 5、`visual-check`）用で、エビデンスには入れない
- 個人の情報・本物の顧客の名前を写さない（テストの架空のデータだけ）

## 5-2. ログと DB（道具が取る。手で貼らない）

要る所のログと DB の記録も、手でなく道具が取る。E2E は `tools/evidence_capture.py` の `Recorder` で手順を包み、画面・ログ・DB の前後を道具に取らせる。

```python
from evidence_capture import Recorder
rec = Recorder(root, root / "out/evidence" / run_name, run_meta)        # run.json も書く
with rec.step("IT-01", "P1", 2, page=page, db=[{"table": "order_header", "where": "order_no = 'J00000001'"}]) as rid:
    page.set_extra_http_headers({"X-Request-ID": rid})                    # api のログをこの ID で絞る
    page.get_by_role("button", name="受注を登録").click()
rec.expect("IT-01", "P1", 1, actual="…", result="OK", page=page)
```

| 取る物 | 取り方 | ファイル（results.jsonl の step の行のキー） |
|---|---|---|
| 画面 | 手順の後に `page.screenshot`（5 章の決まり） | `IT-01_P01_S02.png`（`image`） |
| ログ | api は標準出力に 1 行 1 件（JSON。`request_id` を含める）で出す。手順の始まりから終わりまでを `docker compose logs --no-color --timestamps --since <始まり> --until <終わり> api` で取り、要求の ID（画面からの要求に付けた見出し `X-Request-ID: IT-01_P01_S02`）を含む行に絞る。要求の ID を持たない処理（バッチ）は `rid=None` で時刻だけで絞る。0 行でもファイルを置く（取っていないのと分ける） | `IT-01_P01_S02.log`（`log`） |
| DB | 手順の前と後に、表ごとに `docker compose exec -T db psql … -c "set default_transaction_read_only = on" -c "select …"` で行を JSON にして取る（読むだけの取引。主キーの降順で新しい行を必ず含める。条件のある表は 200 行まで取り、超えたら切り捨てを `truncated` に記録して `check` の誤りにする。条件の無い表は新しい 20 行だけ）。表の名前は識別子だけ、条件に `;`・`--`・更新の語があれば取らない | `IT-01_P01_S02.db.json`（`db`）。`{tables: [{table, name, where, key, total_before, total_after, truncated, newest, before, after}], masked: [列]}` |

`IT-01_P01_S02.db.json` の `before` と `after` は主キー（エンティティ定義の `pk`）で結び、成績書には変わった行だけを「差・列・前・後」の表で出す（変わったセルに色と太字。差の列に追加・変更・削除）。表と列は発注元も読むので、エンティティ定義の論理名を主にし物理名を括弧で添える（受注ヘッダ（order_header）・受注番号（order_no））。

### どの手順で何を取るか

結合テスト仕様の原本のパターンに `evidence:` の欄を書く（任意）。書いた手順だけを取る。

```yaml
evidence:
  - {step: 2, db: [{table: order_header, where: "order_no = 'J00000001'"}, {table: order_detail, where: "order_no = 'J00000001'"}], log: true}
  - {step: 3, log: true}
  - {step: 4, screen: false, log: true}   # 画面の無い手順（バッチの起動など）。画面を求めない
```

欄の表には条件（`where`）を必ず書く（表全体を取ると上限で切れ、変わった行が見えない）。欄が無いパターンは、シナリオの機能（`fn`）が CRUD マトリックス（`docs/02-design/04-data/crud.yaml`）で作る・直す・消す（C・U・D）表を、全部の手順の前後で取り、ログも取る（`evidence_book.capture_plan`）。このときは条件が無いので、表全体でなく主キーの新しい順に 20 行だけを取る。作った行は見えるが古い行の変化は見えないので、`check` が知らせる（変化を確かめたい手順は欄に条件を書く）。手順の番号が仕様に無い・表がエンティティ定義（`specs/design/*/entities`）に無い・欄の表に条件が無いと、`check` が誤りにする。

### 伏せる値

記録のファイル（`run.json`・`results.jsonl`・`*.log`・`*.db.json`）と成績書の Excel に書く値は、どれも同じ 1 つの関数（`evidence_capture.scrub`）を通り、次の値を `＊伏せ＊` にする。生の値はどこにも残さない。ファイルに書く口は `put_json`・`put_log`、Excel に書く口は `evidence_book._cell` だけで、ほかから書くと試験が落ちる。

| 見方 | 伏せる物 | 例 |
|---|---|---|
| 名前（DB の列・JSON のキー・`k=v`・URL の問合せ・HTTP の見出し・SQL の条件） | エンティティ定義で `personal: true` の列、個人の情報らしい名前（`mail`・`tel`・`mobile`・`address`・`birth`・`kana`・`name`・`customer_name`・氏名・電話番号・住所 など）、認証の情報らしい名前（`password`・`pwd`・`token`・`api_key`・`secret`・`session`・`cookie`・`jwt`・`otp`・`card_no`・`account_number` など） | `{"password":"…"}`・`?token=…`・`email = '…'` |
| 値の形（名前が無くても、入れ子の JSON や備考の文の中でも） | メール、区切りのある電話・携帯・`+81`・全角の電話、Bearer・Basic、JWT、接続文字列の利用者とパスワード、クラウドと GitHub の鍵の形、秘密鍵、区切りのあるカードの番号 | `postgresql://＊伏せ＊@db/app` |

- 業務の値（受注番号・数量・金額・日時・商品名・医療機関名・倉庫名）は伏せない。伏せ過ぎて証跡にならないことが無いよう、試験で確かめてある
- 伏せた列だけが変わった行は「＊伏せ＊（変わった）」と出す。変わったかどうかと前後の行の結び付きは、伏せる前に決めて番号だけを残す（値のハッシュは、元の値を当てられるので残さない）
- `check` は、記録に伏せていない値があれば誤りにし、判定も未実施にする（成績書には伏せて出す）
- **道具では見つけられない物**: 区切りの無い固定電話の 10 桁（業務の番号と見分けが付かない。名前が付いていれば伏せる）、名前の付かない人名と住所、画面の画像の中。ログは要求の本文を出さない作りにし、テストのデータは架空の物だけを使う。`junit.xml` は pytest が書くので伏せられない（成績書には伏せて出す）。渡さない

ログを取る範囲は手順の始まりから終わりの 1 秒後まで（`docker compose logs --until` はその時刻の前までを返すため）。

## 6. 判定（道具が決める）

| 判定 | 条件 |
|---|---|
| OK | パターンの期待値が全部 `OK` で、全部の手順に求める記録があり、その回の記録に検査の誤りが 1 つも無い（今の仕様の文・同じ版・同じ回の記録だけ）。外部結合は、さらに本物の相手で回した回で、原本の回した記録 `ran` も済みのとき |
| NG | 期待値の 1 つでも `NG`（同じ回で後から `OK` と書いても NG のまま。備考に出す）、または手順の途中で止まった（記録の `error`） |
| 保留 | パターンに `pending`（問合せの回答待ち）がある。撮るが合否から外す |
| 未実施 | 記録が無い、外部結合を相手の模擬で回しただけ（模擬で NG でも同じ。備考に模擬での結果を出す）、期待値の確かめの記録が足りない、または手順に求める記録が足りない（備考に番号と足りない種類を出す）、記録に検査の誤りがある（仕様が変わった・控えと合わない・画像を開けない・名前が手順と合わない・伏せていない値がある など。備考に理由を出す） |

### OK と出す条件（決定表）

下の 7 つの条件が全部「ある」ときだけ OK になる。全部の組み合わせ（3 の 7 乗 = 2,187 通り）と、細かい崩し方の 2 つずつの組み合わせを試験（`test_evidence_gate.py`）で作り、そろっていない物が OK になる形が 0 であることを見ている。

| 条件 | ある | 無い | 食い違う |
|---|---|---|---|
| 記録 | 全部の手順と期待値の行がある | 未実施 | 未実施（行の文が仕様と違う・始めの行だけ・飛ばした） |
| 控え | `spec_sha`・`run_sha`・`sha256` が今の物と合う | 未実施 | 未実施 |
| 版 | `spec_tag`・`commit`・時差つきの `started` が決まった形 | 未実施 | 未実施（記録を取った後に回の頭を差し替えた・決まった形でない） |
| 画面の写し | 手順の番号の名前の画像があり、開ける | 未実施（`screen: false` の手順は求めない） | 未実施 |
| ログ | 1 行以上ある | 未実施（仕様が求めた手順だけ） | 未実施（求めていない手順に付けた物でも） |
| DB の前後 | 前と後の両方があり、表と条件が仕様と同じ | 未実施（仕様が求めた手順だけ） | 未実施（上限で切れた物も） |
| 判定の記録 | 期待値ごとに `OK` | 未実施 | NG（同じ期待値に `NG` と `OK` の両方がある）。`OK`・`NG` のほかの値は未実施 |

条件（`where`）は仕様の文と同じ物で取る（空白の数の違いは見ない）。実行のたびに変わる番号は条件に書かず、変わらない列（架空のデータの得意先・伝票の摘要など）で絞る。確認者・承認の番号は判定に使わない（表紙に「未記入」と出す）。

`check` と成績書（`it`・`unit`）は、記録の検査に同じ関数（`evidence_book.inspect`・`unit_results`）を使う。`check` が誤りにする記録は、`check` を回さずに成績書を作っても OK にならない。`it` と `unit` は冊を作ったうえで、記録の中身の誤り（控えや版が合わない・読めない・伏せていない値など）があれば終了コード 1 で終わる。求める記録が足りないだけの物は、冊に「未実施」（期待値が回答待ちなら「保留」）と出して 0 で終わり、`check` が誤りにする。

手順に求める記録は、仕様から決める。画面はどの手順にも要る（原本の `evidence` の欄に `screen: false` と書いた手順だけ要らない。画面の無い手順の印）。ログは欄に `log: true`、DB は欄に `db` を書いた手順にだけ要る。ログは 1 行以上ないと、DB は欄に書いた表が記録の DB のファイルに全部ないと、記録があっても数えない（0 行のログだけで手順を通したことにしない。足りない表の名前を出す）。足りない手順は `check` の誤りにする。

欄の書き間違いが黙って「求めない」側に倒れないよう、結合テストの原本は 1 つの入口（`evidence_book.spec_problems`）で読み、`check` も成績書を作る `it` も同じ入口を通る。シナリオ・パターン・`evidence` の行・`db` の表の段ごとに知っているキーの一覧（`ITEM_KEYS`・`PATTERN_KEYS`・`EVIDENCE_KEYS`・`DB_KEYS`）を持ち、無いキーのうち、証跡の判定に使う欄（シナリオの `id`・`patterns`・`pending`、パターンの `id`・`steps`・`expected`・`pending`・`evidence`、`evidence` の行と `db` の表の全部）に近い名前（`evidance`・`Evidence`・`expect`・`step`・`Patterns` など）は `check` の誤りにし、「evidence の書き間違いか」と出す。ほかの知らないキーは注意にとどめ、判定は変えない（ほかの道具が読む欄で正しい原本を未実施にしない）。シナリオの `id` とシナリオの中のパターンの `id` の重なりは誤りにし、重なった全部を未実施で出す（判定の行の数は、いつも原本のパターンの数と同じ）。キーの一覧は、schemas.md の例と、原本を読む道具（test_trace・spec_check・level_cover）が読む欄から外れると試験で落ちる。手順・期待値が文の list でない・`evidence` が list でない・`step` が 1 から始まる整数でないか範囲の外・`log`・`screen` が true か false でないときも誤りにする。誤りのある原本のパターンは、`check` を回さずに成績書を作っても未実施になり、備考に誤りの文が出る（`evidence` の誤りには正しい書き方を 1 行出す）。入口より前で原本を捨てない。id の無いシナリオ・dict でないシナリオ・list でない `patterns`・id の無いパターンも誤りにし、成績書には「番号の無いシナリオ N」「番号の無いパターン M」として未実施で出す（判定の数から黙って消さない。文は何番目のシナリオ・パターンかで書く）。欄を足すときはキーの一覧に足す（試験は一覧から書き間違いの形を作るので、足した欄も抜けない）。schemas.md の結合テストの例に出るキーが一覧に全部あることも試験で見るので、手引きだけに欄を足すと落ちる。全部の手順が `screen: false` で求める記録が 1 つも無いパターンは注意に出す。期待値の `result` が `OK`・`NG` 以外の記録は、確かめていないものとして数える。記録係（`Recorder.step`）に渡す表の指定のキーは `table`・`where`・`newest` だけで、ほかは取る前に止める。`run.json` と記録の行の知らないキー（`reviwer`・`defects` など）は注意に出す。

手順で止まったときの印は例外の種類で分ける。`Exception` と `pytest.fail` は `error`（NG）。`KeyboardInterrupt`・`SystemExit` は `aborted`（中断）、`pytest.skip`・`pytest.xfail` は `skipped`（飛ばした）で、どちらも NG にせず未実施にし、例外は投げ直す。判定から外すのは中断した回だけで、中断した回は最新の回として成績書の結果に使わない（前の回の結果を残す）。飛ばした回は判定に使い、未実施にする（前の回の OK を出さない）。中断と飛ばしの手順では画面・ログ・DB を取りにいかない。

同じパターンを何回か実施したら、新しい回（`started` を時差まで見た時刻）の判定を使い、回の数と前の回の判定を残す。手順の欠けの誤りも新しい回だけで見る（前の回の欠けは、後の回で取り直してあれば注意にとどめる。前の回は消さない）。迷う形は悪い側に倒す: 回の頭か時刻を読めない回に記録があれば、いちばん新しい回とみて未実施。使う回と同じか後に始めた回が途中で落ちていれば（記録が 1 件も無い・行が途中で切れた）、取り直すまで未実施（回の頭の `feature` が違う回は関係ないとみる）。開始時刻が同じ 2 回で判定が違えば悪い方。中断した回でも、その前に NG が出ていれば NG。

### 済んだ数（テスト結果報告書 DOC-T21・フェーズ完了）

結合テストの段の 計画・実施・合格 の数は、`uv run python tools/stage_report.py collect` がこの記録から段ごとに数えて `docs/00-project/test-counts.yaml` に書く。手で書いた件数・集計の後に変わった記録や仕様では、段を合格にできない（`stage_report.py check` の TR3）。フェーズ完了（`phase_close.py check`）も同じ件数を見る。単体テストの段は、`out/evidence/unit/junit.xml` があるときだけ同じに数える。

## 7. 単体テスト

画面が無いので画像は撮らない。pytest の前に `evidence_book.py unit-head` で回の頭 `out/evidence/unit/run.json` を書き（今の仕様のケースの控えが入る）、pytest に `--junitxml=out/evidence/unit/junit.xml` を付ける。

回の頭が無い・欠けている、`junit.xml` が回の頭より古い・途中で切れている、仕様のケースが実施の後に変わった、同じ番号のケースが 2 つある、ケースの試験の一部が飛ばし、のどれかなら OK にしない（未実施）。仕様のケースに結べない試験は件数を成績書の「機能ごとの結果」の頭に出し、不合格があれば `check` の誤りにする。
テストの名前に UT 番号を入れる（`test_ut_001_数量1は登録できる`。spec_check の U3 と同じ）。不合格は失敗の内容の先頭 8 行を成績書に出す。

## 8. コマンド

```bash
uv run python tools/evidence_book.py check --feature specs/features/sales/order.feature   # 誤り 0 件まで直す。未実施は数で出る
uv run python tools/evidence_book.py check --feature specs/features/sales/order.feature --strict   # 未実施も誤りにする
uv run python tools/evidence_book.py it     # out/evidence/成績書/ にシナリオ 1 件 1 ファイル + 一覧
uv run python tools/evidence_book.py unit-head --spec-tag spec/v3 --commit "$(git rev-parse --short HEAD)" --executor "単体テストの自動テスト（pytest）"   # 単体の pytest の直前に
uv run python tools/evidence_book.py unit   # out/evidence/成績書/DOC-T07_単体テスト成績書.xlsx
```

## 9. 貼り方でよくある失敗と、この約束での防ぎ方

| 失敗 | 防ぎ方 |
|---|---|
| 画像を貼っただけで、何を確かめた画面か分からない | 画像の上に「手順 2: （操作の文）（操作の後）」「期待値 1: （期待値の文）（確かめ）」の見出しを道具が付け、手順と期待値の表の行と同じ番号・同じ文にする。ファイル名・回・時刻は次の行に薄く出す |
| どの版で確かめたか分からない | 回の頭の `spec_tag`・`commit` が無い記録は誤り。表紙と各シートに版を出す |
| ログの端末の色・`=` で始まる値・長い値で、Excel が作れない・式になる・途中で黙って切れる | 値は文字として入れ、端末の色と制御文字を取り、行の高さに入る長さで切って「…ほか N 字（全文は記録のファイル）」と書く |
| 画像が表にかぶる・頁の途中で切れる | 画像は表の下に 1 枚ずつ置き、画像の高さの分の行を確保して文字を置かない。画像の前で頁を改める |
| 再テストで前の回の画像を上書きする | 回ごとにフォルダを分け、新しい回の判定を使い、前の回の判定を残す |
| やっていないパターンが成績書から消える | 結果の一覧に仕様の全パターンを並べ、記録の無いものは「未実施」と出し、件数を表紙と一覧の頭に書く。証跡のシートは記録のあるパターンだけに作る（記録の無いパターンの手順と期待値は仕様書を見る。一覧の頭に仕様書の名前と置き場所が出る） |
| ログや DB の画面を手で撮って貼り、どの手順の前後か分からない・本物の個人の情報が写る | 道具が手順の前後で取り、手順の番号の名前で記録に結ぶ。個人の情報らしい列は書く前に伏せる |
