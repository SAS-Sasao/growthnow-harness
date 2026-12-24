# テストのエビデンスの撮り方の約束（結合テスト成績書 DOC-T06・単体テスト成績書 DOC-T07）

テストの実行の記録と画面の画像から、`tools/evidence_book.py` が成績書の Excel を作る。手で Excel に貼らない。
この約束は、記録をテスト仕様書の 1 件ごとに 1 対 1 で結ぶためのもの。守らない記録は `evidence_book.py check` が誤りにする。

## 1. 結ぶキー（結合テスト仕様書と同じ番号）

結合テスト仕様書（DOC-T03）の元 `docs/02-design/06-tests/integration-tests.yaml` のキーを使う。

| 記録の項目 | 仕様のキー | 例 |
|---|---|---|
| `it` | `items[].id`（仕様書のシナリオ No. は items の順番） | `IT-01`（シナリオ No.1） |
| `pattern` | `items[].patterns[].id` | `P1` |
| `no`（`kind: step`） | `patterns[].steps` の順番（1 始まり） | `2` = 2 番目の手順 |
| `no`（`kind: expect`） | `patterns[].expected` の順番（1 始まり） | `1` = 1 番目の期待値 |

操作・期待値の文は道具が仕様から引く。記録には書かない（書くなら仕様と 1 字も違わない文。違えば誤り）。

## 2. 置き場所

- `out/evidence/<回>/`（`out/` は Git に入れない。Actions では成果物として配る）。`<回>` は feature と回が分かる名前（例 `order-20280215-1000`）
- 1 回 = 1 つのフォルダ。再テストは新しいフォルダにする（前の回の画像を上書きしない）
- 単体テストは `out/evidence/unit/`

## 3. 回の頭 `run.json`

```json
{"spec_tag": "spec/v3", "commit": "abc1234", "feature": "order", "executor": "E2E の自動テスト（Playwright）",
 "env": "Chromium 1.66.1・Linux・1280x800", "started": "2028-02-15T10:00:00+09:00", "finished": "2028-02-15T10:20:00+09:00"}
```

`spec_tag`・`commit`・`executor`・`started` は必須（版と実施者と時刻の分からないエビデンスにしない）。時刻は `+09:00` の付いた ISO 8601。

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

Gherkin のシナリオから回したときは `"scenario": "<feature のシナリオ名>"` を足してよい。

## 5. 画像

- 名前: `IT-01_P01_S02.png`（シナリオ・パターン 2 桁・手順 S 2 桁）、期待値は `IT-01_P01_E1.png`。後ろに `_見出し` を付けてよい（道具は先頭だけ読む）。名前と記録の番号が合わなければ誤り
- 画面の大きさ 1280×800、表示している範囲（`page.screenshot(path=..., full_page=False, animations="disabled", caret="hide")`）。日付・時刻など毎回変わる所は `mask` で隠してよい
- ライトの表示で撮る。ダーク・スマホ幅は見かけの検査（段 5、`visual-check`）用で、エビデンスには入れない
- 個人の情報・本物の顧客の名前を写さない（テストの架空のデータだけ）

## 6. 判定（道具が決める）

| 判定 | 条件 |
|---|---|
| OK | パターンの期待値が全部 `OK` |
| NG | 期待値の 1 つでも `NG` |
| 保留 | パターンに `pending`（問合せの回答待ち）がある。撮るが合否から外す |
| 未実施 | 記録が無い、または期待値の確かめの記録が足りない（備考に番号を出す） |

同じパターンを何回か実施したら、新しい回（`started`）の判定を使い、回の数と前の回の判定を残す。

## 7. 単体テスト

画面が無いので画像は撮らない。pytest に `--junitxml=out/evidence/unit/junit.xml` を付け、`out/evidence/unit/run.json` に回の頭を書く。
テストの名前に UT 番号を入れる（`test_ut_001_数量1は登録できる`。spec_check の U3 と同じ）。不合格は失敗の内容の先頭 8 行を成績書に出す。

## 8. コマンド

```bash
uv run python tools/evidence_book.py check --feature specs/features/sales/order.feature   # 誤り 0 件まで直す。未実施は数で出る
uv run python tools/evidence_book.py check --feature specs/features/sales/order.feature --strict   # 未実施も誤りにする
uv run python tools/evidence_book.py it     # out/evidence/成績書/ にシナリオ 1 件 1 ファイル + 一覧
uv run python tools/evidence_book.py unit   # out/evidence/成績書/DOC-T07_単体テスト成績書.xlsx
```

## 9. 貼り方でよくある失敗と、この約束での防ぎ方

| 失敗 | 防ぎ方 |
|---|---|
| 画像を貼っただけで、何を確かめた画面か分からない | 画像の上に「手順 2 の後」「期待値 1 の確かめ」の見出しを道具が付け、手順と期待値の表の行と同じ番号にする |
| どの版で確かめたか分からない | 回の頭の `spec_tag`・`commit` が無い記録は誤り。表紙と各シートに版を出す |
| 画像が表にかぶる・頁の途中で切れる | 画像は表の下に 1 枚ずつ置き、画像の高さの分の行を確保して文字を置かない。画像の前で頁を改める |
| 再テストで前の回の画像を上書きする | 回ごとにフォルダを分け、新しい回の判定を使い、前の回の判定を残す |
| やっていないパターンが成績書から消える | 仕様の全パターンを並べ、記録の無いものは「未実施」と出す |
