# 設計書の YAML の形

例は架空の販売管理（受注・与信）のもの。形を示すだけで、この案件の設計ではない。

基本設計（人が読む設計書の原本）は `docs/02-design/` の下の工程ごとのディレクトリ、詳細（AI 用の設計書）は `specs/design/{業務}/`。
業務の名前は `project.yaml` の `business`。一覧の設計書は 1 行を ID で特定し、ほかの設計書はその ID を外部キーで持つ（特許庁の設計書関連図の考え方）。
`docs/02-design/` の YAML は先頭に `meta`（どの文書のどの章の元か。形は要件と同じ、`req-docs` の schemas.md）を置く。置き場所の原本は `docs/documents.yaml` の `layout`。

| ファイル | 設計書 | ID | 書く担当 | meta.renders_to の既定 |
|---|---|---|---|---|
| `docs/02-design/00-architecture/architecture.yaml` | 方式（C4 のコンテナ・横断的な概念・諸元・全体図） | `AR-NN`・`ADR-NNN` | system-architect | DOC-D01 1 |
| `docs/02-design/00-architecture/tech-stack.yaml` | 技術スタック（**確定**） | `TS-NN`（要件の案を引き継ぐ） | system-architect | DOC-D01 2 |
| `docs/02-design/01-functions/functions.yaml` | 機能一覧・機能設計書 | `FN-NNN`（要件から引き継ぐ） | function-designer | DOC-D01 3 |
| `docs/02-design/01-functions/batches.yaml` | バッチ一覧 | `BT-NN` | function-designer | DOC-D01 3 |
| `docs/02-design/02-screens/screens.yaml` | 画面一覧・画面遷移 | `SC-NNN` | ux-designer | DOC-D01 4 |
| `docs/02-design/02-screens/reports.yaml` | 帳票一覧 | `RP-NN` | ux-designer | DOC-D01 4 |
| `docs/02-design/03-interfaces/interfaces.yaml` | 外部 IF 一覧・データフロー | `IF-NN` | interface-designer | DOC-D01 5 |
| `docs/02-design/04-data/crud.yaml` | CRUD マトリックス | — | data-architect | DOC-D01 6 |
| `docs/02-design/05-modules/modules.yaml` | モジュール構成・主要なクラス | `MD-NN` | module-designer | DOC-D01 7 |
| `specs/design/{業務}/entities/*.yaml` | エンティティ定義（1 ファイル 1 エンティティ） | `EN-NNN` | data-architect |
| `specs/design/{業務}/openapi.yaml` | API 定義（OpenAPI 3.1） | `API-NNN`（`x-id`） | interface-designer |
| `specs/design/{業務}/screens/*.yaml` | 画面の詳細（項目・入力チェック） | `SC-NNN` | ux-designer |
| `specs/design/{業務}/rules/*.yaml` | 業務ルール（決定表） | `RL-NN` | function-designer |
| `specs/features/{業務}/*.feature` | Gherkin のシナリオ | タグに要件 ID | spec-writer |
| `specs/unit/{業務}/*.yaml` | 単体テスト仕様 | `UT-NNN` | test-designer |

## functions.yaml

```yaml
items:
  - id: FN-001                      # 要件の FN をそのまま使う
    name: 受注の登録
    input: [得意先, 商品, 数量, 希望納期]
    process: [得意先の取引の状態を確かめる, 与信の残りを計算する（RL-01）, 受注を作る]
    output: [受注番号, 受注の状態]
    screens: [SC-001]               # 画面・API・バッチのどれか 1 つ以上
    apis: [API-001]
    batches: []
    rules: [RL-01]
    module: MD-01
```

## screens.yaml / batches.yaml / reports.yaml / interfaces.yaml

```yaml
# screens.yaml
items:
  - {id: SC-001, name: 受注登録, fn: [FN-001], next: [SC-002], roles: [営業]}
# batches.yaml
items:
  - {id: BT-01, name: 出荷の指示の連携, fn: [FN-004], trigger: "毎時", input: [受注], output: [出荷の指示]}
# reports.yaml
items:
  - {id: RP-01, name: 受注一覧, fn: [FN-005], trigger: 画面から, fields: [受注番号, 得意先, 金額, 状態]}
# interfaces.yaml
items:
  - id: IF-01
    name: 倉庫への出荷の指示
    partner: 倉庫システム（架空）
    direction: 送る                 # 送る / 受ける
    method: CSV のファイル
    frequency: 毎時
    fields: [{name: 受注番号, to: 受注.受注番号}]   # 項目の行き先（エンティティ.属性）
    fn: [FN-004]
```

## crud.yaml

```yaml
items:
  - {fn: FN-001, entity: 受注, ops: C}
  - {fn: FN-001, entity: 得意先, ops: R}
```

`ops` は C・R・U・D の組み合わせ（`CRU` など）。誰も C しないエンティティは検査で警告になる。

## architecture.yaml / modules.yaml

```yaml
# architecture.yaml（全体図の diagram は要件の architecture.yaml と同じ形。設計に合わせて描き直す）
meta: {title: 方式, renders_to: [{doc: DOC-D01, part: "1"}]}
diagram:
  layers: [{id: L1, name: アプリ, components: [{id: api, name: 業務の API, tech: TS-02}]}]
  flows: []
containers:
  - {name: api, tech: FastAPI, responsibility: 受注の API}
crosscutting: [{topic: 認証, decision: ""}, {topic: ログ, decision: ""}]
sizing: [{item: 受注の件数, value: "1 日 300 件", nf: NF-02}]
items:                              # ADR
  - {id: ADR-001, title: "", context: "", options: [], decision: "", consequences: ""}
# modules.yaml
items:
  - id: MD-01
    name: order
    layer: domain                   # domain / application / adapter
    depends_on: []                  # 依存の向き（domain は何にも依存しない）
    classes: [{name: Order, kind: 集約, term: TM-001}]
```

## tech-stack.yaml（技術スタックの確定）

要件定義の案（`docs/01-requirements/03-system/tech-stack.yaml`）の `TS` の ID を引き継ぎ、`status: 確定` にする。
案から変えたもの・新しく決めたものは決定の記録（`DC`）を起こし、`decided_by` で指す。既定（Ubuntu + Docker・PostgreSQL）から外すときは理由を必ず書く。
実装チームの `env-engineer` は、この確定したファイルだけを読んで環境を用意する。

```yaml
meta: {title: 技術スタック（確定）, renders_to: [{doc: DOC-D01, part: "2"}]}
items:
  - {id: TS-03, layer: RDB, choice: PostgreSQL 17, status: 確定, version: "17", decided_by: [DC-004], nf: [NF-13]}
  - {id: TS-07, layer: 帳票, choice: TBD, status: 確定, inquiry: [INQ-031]}   # 新しく決めたもの（新しい ID）
```

## entities/*.yaml（エンティティ定義。DDL はここから生成する）

```yaml
id: EN-001
name: 受注                           # 用語集の term と合わせる
table: orders
tenant: false                        # テナントの表か（true なら tenant_id と RLS を付ける）
attributes:
  - {name: 受注番号, column: order_no, type: string(20), pk: true}
  - {name: 得意先, column: customer_code, type: string(10), required: true, fk: EN-002.customer_code}
  - {name: 金額, column: amount, type: decimal(12,0), required: true}
  - {name: 状態, column: status, type: "enum(登録,確定,保留)", required: true}
  - {name: 登録日時, column: created_at, type: timestamp, required: true}
states:                              # 状態の遷移（単体テスト仕様の網羅の出どころ）
  field: 状態
  transitions:
    - {from: 登録, to: 確定}
    - {from: 登録, to: 保留}
    - {from: 保留, to: 確定, by: 与信の担当}
```

型は `string(n)`・`integer`・`decimal(p,s)`・`date`・`timestamp`・`boolean`・`enum(a,b,…)`。名前を変えるときは `renamed_from: 古い列名` を書く。

## openapi.yaml

OpenAPI 3.1。操作ごとに `x-id: API-001` と `x-fn: [FN-001]` を付け、エラーは `responses` に業務のエラーのコードを `x-error-codes: [CREDIT_OVER]` で並べる（単体テスト仕様の網羅の出どころ）。

## screens/*.yaml

```yaml
id: SC-001
fields:
  - {name: 数量, maps_to: 受注明細.数量, type: integer, required: true, min: 1, max: 9999}
```

## rules/*.yaml（決定表）

```yaml
id: RL-01
name: 与信の確認
inputs: [与信の残り, 受注の金額]
rules:                               # 列（規則）ごとに 1 行。単体テスト仕様はこの規則ごとに 1 つ以上
  - {id: R1, when: "受注の金額 <= 与信の残り", then: 受注は確定}
  - {id: R2, when: "受注の金額 > 与信の残り", then: 受注は保留}
```

## specs/unit/{業務}/*.yaml（単体テスト仕様）

```yaml
items:
  - id: UT-001
    target: {module: MD-01, function: check_credit}
    fn: [FN-001]
    technique: 境界値               # 同値分割 / 境界値 / デシジョンテーブル / 状態遷移 / エラー / 権限 / 組み合わせ
    from: RL-01#R1                  # 出どころ: RL-NN#Rn / EN-NNN#遷移元->遷移先 / API-NNN#エラーのコード / SC-NNN#項目
    input: {与信の残り: 300000, 受注の金額: 300000}
    expected: 確定
```
