# マイグレーションの原本の形

**書く・直す前に、成果物の種類ごとの決まりを、元になる文書の番号で引いて当てる**（出た行だけを読む。例の番号は `DOC-R14`）: `grep -e 全種類 -e {文書の番号} .claude/skills/customer-docs/references/deliverable-types.md`

道具のある文書だけを書く。ここに形の無い文書は、まだ道具が無い（`stages.md`）。
値は日本語の業務の漢語にする。**ソースの本文は写さない**。分からないことは `unknown` と書き、問合せの候補に回す。

## 現行資産一覧（DOC-R14）`docs/01-requirements/00-input/legacy-assets.yaml`

`tools/legacy_scan.py --source {パス} --write` が items を作る。作り直しても、人と担当が書いた項目（business・decision・reason・note）と ID は残る。行は消さない（消すときは `status: 削除`）。

```yaml
meta: {title: 現行資産一覧, renders_to: [{doc: DOC-R14, part: "1"}, {doc: DOC-R14, part: "2"}, {doc: DOC-R14, part: "3"}]}   # 道具が足す
items:
  - id: LA-001
    name: ORD001            # 道具（プログラム ID かファイルの名前）
    type: プログラム          # 道具（プログラム・JCL・画面・コピー句・DDL・データ・文書・種別不明）
    file: cbl/ORD001.cbl     # 道具（一式の中の相対パス。足りない資産は空）
    lines: 33                # 道具
    calls: [ORD002]          # 道具
    called_by: [ORDJ01]      # 道具
    unused: false            # 道具（どこからも呼ばれない）
    missing: false           # 道具（呼ばれているのに一式に無い）
    auto_note: ""            # 道具
    business: 受注登録        # 人と担当（分からなければ unknown）
    decision: 移す            # 人（移す・移さない・未定）
    reason_type: ""          # 移さないときの理由の区分（対象外・廃止・未使用・代替・次の回）
    reason: ""               # 移さない理由の文
    note: ""
survey:                      # 現行システムの調査（担当が書く）
  - {item: 有識者, content: 受注の処理は客先の担当 1 人が分かる, basis: [聞き取り 2026-12-22], asked: 客先担当A}
data:                        # 現行データの調査
  - {name: ORDERF, kind: ファイル, layout: 受注番号 8・商品 8・数量 5・単価 7（固定長 28）, count: 約 1 万件, encoding: unknown,
     retention: unknown, basis: [LA-004]}
```

根拠（basis）は、資産の ID・聞き取りの日・文書の名前で指す。人は記号か役割で書く。

## 現行仕様書（DOC-R05）`docs/01-requirements/00-input/legacy-spec.yaml`

業務ごとに担当を並べるときは、担当ごとの下書きを作らず、リードが業務の順に 1 人ずつ書かせる（同じファイルに足すため）。
Excel は 1 冊に業務ルールを業務ごとのシートで持つ。業務ルールが 200 行を超える案件は、業務ごとに 1 ファイルになる（`templates/standards/tailoring-defaults.yaml` の `legacy_spec_split`。どの業務とも言えない行は「共通」のファイル）。

```yaml
meta:
  title: 現行仕様書
  renders_to: [{doc: DOC-R05, part: "1"}, {doc: DOC-R05, part: "2"}, {doc: DOC-R05, part: "3"}, {doc: DOC-R05, part: "4"}, {doc: DOC-R05, part: "6"}]
items:                         # 業務ルール。1 行 1 文
  - id: LS-001
    business: 受注登録
    function: 金額の計算
    statement: 受注の金額が 10 万円以上なら 1,000 円を値引く
    condition: 受注の明細を 1 件読んだとき
    evidence: [{asset: LA-002, lines: "27-29"}]   # 資産一覧の ID と、ファイルの行の範囲（1 から）
    confidence: 根拠あり          # 根拠あり・根拠なし（根拠なしは inquiry が必須で、evidence は無くてよい）
    inquiry: ""                 # 問合せの候補の ID（C-LA-NN）か INQ-NNN
    review: {by: "", date: "", result: 未確認}     # 読み合わせ（客先の担当）: 未確認・確認済・要修正
dictionary:                    # データ項目の辞書
  - {item: 受注数量, type: 数値, length: 5, meaning: 受注した個数, assets: [LA-004], evidence: [{asset: LA-004, lines: "4"}], confidence: 根拠あり}
behaviors:                     # 画面・帳票・外部 IF の現行の振る舞い
  - {kind: 帳票, name: 受注の一覧, behavior: 受注の順に 1 件 1 行で出す, evidence: [{asset: LA-002, lines: "20-26"}], confidence: 根拠あり}
not_restored:                  # 復元しない資産と理由
  - {asset: LA-001, reason_type: 廃止, reason: 移さないと決めた帳票}
  - {asset: LA-007, reason_type: 次の回, reason: 締めの業務は次の回に復元する}
```

- 行の範囲は、ソースを `cat -n` で読んだ行の番号。**その文の元になる行だけを指す**（手続きの全体のような広い範囲を引くと、復元していない率が低く出て、抜けが見えなくなる。無いことを言う文は、根拠なしにせず、調べた行を狭く引けないなら not_restored ではなく問合せに回す）
- 広すぎる根拠は spec_check が知らせ（LG3）、覆った行にも数えない。目安は、1 つの行の根拠を合わせて 40 行超か、同じファイルで 10 行を超えて半分超（`templates/standards/tailoring-defaults.yaml` の `legacy_evidence`）
- 復元の対象は、資産一覧のプログラム・JCL・画面・種別不明のうち、一式にあって「移さない」でないもの。対象の全部が、どれかの行の根拠か `not_restored` に出ること（LG4）
- 移さない・復元しないには、理由の区分（`reason_type`: 対象外・廃止・未使用・代替・次の回）と文（`reason`）の両方が要る。欠けると分母から外れない（LG4）。次の回は分母に残る。外した資産は、区分ごとの件数と一覧が率の出力と現行仕様書の「復元していない所」に出る。呼ぶ元がある資産を未使用にすると知らせる（LG4）
- 復元していない行の率は `uv run python tools/legacy_scan.py --source {パス} --coverage --write` で数える（`legacy-coverage.yaml`。手で直さない）。PR の本文に全体の率を書く

## トレーサビリティマトリックス（DOC-R15）`docs/01-requirements/03-system/traceability.yaml`

現行の機能 1 つにつき 1 行で、次のシステムでどうなるかをつなぐ。「現行の機能」は現行仕様書の業務ルールの `business`・`function` の組を単位にする（資産は 1 本が複数の機能を持つので、行の単位にしない）。

```yaml
meta:
  title: トレーサビリティマトリックス
  renders_to: [{doc: DOC-R15, part: "1"}, {doc: DOC-R15, part: "2"}, {doc: DOC-R15, part: "3"}, {doc: DOC-R15, part: "4"}]
items:                         # 1 行 = 現行の機能 1 つ
  - id: TL-001
    business: 受注登録            # 現行仕様書の business と同じ語
    function: 金額の計算          # 現行仕様書の function と同じ語
    spec: [LS-001, LS-002]       # 根拠の現行仕様の行
    assets: [LA-002]             # 根拠の資産
    class: 踏襲                   # 踏襲 / 変更 / 非互換による変更 / 廃止 / 新規（要件定義が書く。空は未決）
    reason: ""                   # 廃止・変更・非互換による変更の理由
    decided: DC-012              # 区分を人が決めた決定の記録
    req: [FN-003, BR-010]        # 新しい要件（廃止は空）
    how: 自動変換                   # 流用 / 自動変換 / 手修正 / 再作成（設計が書く）
    incompat: [IC-003]           # 非互換による変更の元（設計が書く）
new:                           # 現行に無い要件（新規）
  - {id: TL-101, business: 受注登録, req: [FN-020], reason: 取引先の Web からの受注を足す}
```

行は担当ごとに分けず、**列の持ち主**を分ける。持ち主でない列は書き換えない。

| 列 | 持ち主 |
|---|---|
| `id`・`business`・`function`・`spec`・`assets` | マイグレ（migration-mapper） |
| `class`・`reason`・`decided`・`req`・`new` の行 | 要件定義 |
| `how`・`incompat` | 設計 |

- 区分は人が決める。AI は空のままにする（`decided` の無い区分を書かない）
- 検査は MG1（`tools/mig_check.py`）: 現行仕様書の機能に対応の行が無い（中）・区分の空き（低。要件定義の残りとして件数）・踏襲・変更なのに `req` が無い（高）・廃止なのに `reason` か `decided` が無い（中）・`req`・`spec`・`assets`・`incompat`・`decided` が原本に無い ID を指す（エラー）・削除にした行を指す（Y4。置き換え先を出す警告）。`incompat` は、非互換の一覧（DOC-D05）の原本ができるまで見ない
- Excel は 4 シート（対応・新規・区分ごとの件数・対応の無い行）。件数は道具が数える。原本に件数を書かない
