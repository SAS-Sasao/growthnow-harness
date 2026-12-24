# 設計書の YAML の形

例は架空の販売管理（受注・与信）のもの。形を示すだけで、この案件の設計ではない。

基本設計（人が読む設計書の原本）は `docs/02-design/` の下の工程ごとのディレクトリ、詳細（AI 用の設計書）は `specs/design/{業務}/`。
業務の名前は `project.yaml` の `business`。一覧の設計書は 1 行を ID で特定し、ほかの設計書はその ID を外部キーで持つ（特許庁の設計書関連図の考え方）。
`docs/02-design/` の YAML は先頭に `meta`（どの文書のどの章の元か。形は要件と同じ、`req-docs` の schemas.md）を置く。置き場所の原本は `docs/documents.yaml` の `layout`。

| ファイル | 設計書 | ID | 書く担当 | meta.renders_to の既定 |
|---|---|---|---|---|
| `docs/02-design/00-architecture/architecture.yaml` | 方式（C4 のコンテナ・横断的な概念・諸元・全体図・ADR） | `AR-NN`・`ADR-NNN` | system-architect | DOC-D01 1 |
| `docs/02-design/00-architecture/tech-stack.yaml` | 技術スタック（**確定**） | `TS-NN`（要件の案を引き継ぐ） | system-architect | DOC-D01 4 |
| `docs/02-design/01-functions/functions.yaml` | 機能一覧・業務ごとの基本設計書・機能詳細設計書 | `FN-NNN`（要件から引き継ぐ） | function-designer | DOC-D11 1 |
| `docs/02-design/01-functions/batches.yaml` | バッチ一覧・バッチ詳細設計書 | `BT-NN` | function-designer | DOC-D12 1 |
| `docs/02-design/01-functions/function-specs.yaml` | 機能仕様（業務ごとに言葉で説明する節。業務ごとの基本設計書の 1 枚目） | 業務の名前 | function-designer | DOC-D03 1 |
| `docs/02-design/02-screens/screens.yaml` | 画面一覧・画面遷移図 | `SC-NN`（要件の想定の画面を引き継ぐ） | ux-designer | DOC-D13 2 |
| `docs/02-design/02-screens/reports.yaml` | 帳票一覧・帳票詳細設計書 | `RP-NN` | ux-designer | DOC-D14 1 |
| `docs/02-design/02-screens/ui-parts.yaml` | 画面の型と共通部品・共通メッセージ一覧（画面の詳細より先に書く） | `PT-NN`・`PA-NN`・`MSG-CNN` | ux-designer | DOC-D13 3・4 |
| `docs/02-design/03-interfaces/interfaces.yaml` | 外部 IF 一覧・データフロー・IF 詳細設計書 | `IF-NN` | interface-designer | DOC-D15 2 |
| `docs/02-design/04-data/crud.yaml` | CRUD マトリックス | — | data-architect | DOC-D18 1 |
| `docs/02-design/05-modules/modules.yaml` | モジュール構成・主要なクラス | `MD-NN` | module-designer | DOC-D02 1 |
| `docs/02-design/06-tests/integration-tests.yaml` | 結合テストのシナリオ・パターン・期待値 | `IT-NN` | test-designer | DOC-T03 1 |
| `docs/02-design/08-migration/migration-design.yaml` | 移行設計（移すまとまり・変換のルール・コードの読み替え・移行ツール・手順・検証・切り戻し） | `MS-NN`・`MR-NN`・`MC-NN`・`MIG-NN` | data-architect | DOC-D04 1〜4 |
| `docs/02-design/08-migration/migration-mapping.yaml` | データ移行の対応表（いまの項目 → エンティティの属性） | `MAP-NNN` | data-architect | DOC-D10 1 |
| `docs/02-design/08-migration/migration-tools.yaml` | 移行ツールの設計（ツールごとの手順・入力と出力・エラーとやり直し） | `MIG-NN`（移行設計の行を広げる） | function-designer | （DOC-D27 の元。`meta` は無くてよい） |
| `specs/design/{業務}/entities/*.yaml` | エンティティ定義（1 ファイル 1 エンティティ） | `EN-NNN` | data-architect |
| `specs/design/{業務}/openapi.yaml` | API 定義（OpenAPI 3.1） | `API-NNN`（`x-id`） | interface-designer |
| `specs/design/{業務}/screens/*.yaml` | 画面の詳細（レイアウト・項目・動き・メッセージ） | `SC-NN` | ux-designer |
| `specs/design/{業務}/rules/*.yaml` | 業務ルール（決定表） | `RL-NN` | function-designer |
| `specs/features/{業務}/*.feature` | Gherkin のシナリオ | タグに要件 ID | spec-writer |
| `specs/unit/{業務}/*.yaml` | 単体テスト仕様 | `UT-NNN` | test-designer |

### 人が読む設計書（`tools/render.py` が原本から作る。2026-12-20 オーナー指摘「基本設計書 1 冊だけは誤り」「基本設計は 1 業務レベルでまとめて。詳細設計書は記載の粒度でいい」）

基本設計の成果物は「業務ごとの基本設計書（Excel・1 業務 1 ファイル）」「一覧（HTML と Excel）」「方式設計書」「結合テスト仕様書」。
詳細設計の成果物は「1 件 1 ファイルの詳細設計書（Excel）」「モジュール設計書」「単体テスト仕様書」。
一覧の HTML・Excel の各行から詳細設計書へ、業務ごとの基本設計書の各行から詳細設計書へリンクし、
成果物一覧（DOC-X01）には 1 件 1 ファイルの文書を「機能詳細設計書（26 件）」「基本設計書（8 件）」の 1 行にまとめて一覧へリンクする。
ファイルは `deliverables/{工程}/{文書 ID}_{種類}/{ID}_{名前}.xlsx`（例 `30-設計/DOC-D21_機能詳細設計書/FN-001_受注登録.xlsx`・`30-設計/DOC-D03_基本設計書/BP-01_受注.xlsx`。
ID の無い業務（共通・行に書いた業務）は `{名前}.xlsx`）。

| 段 | 文書 | 元の原本 | シート・章 |
|---|---|---|---|
| 基本設計 | 方式設計書 DOC-D01（HTML と PowerPoint） | architecture・tech-stack | 方式の全体・横断的な決め事・諸元・技術スタック・方式の決定 |
| 基本設計 | 基本設計書 DOC-D03（業務ごとに 1 ファイルの Excel。HTML は業務の一覧） | functions・screens・reports・batches・interfaces・crud・機能要件・業務要件 | 業務の概要（機能・画面・帳票・バッチ・外部 IF・データの一覧と要件との対応）・機能（機能ごとの節: 処理の概要・使う人・入力・出力・業務ルールの名前・動かす画面とバッチ・使うデータ・関わる要件）・画面（項目の名前・移る先）・帳票・バッチ・外部 IF・データ（使うエンティティと CRUD）。該当の無いシートは作らない |
| 基本設計 | 機能一覧 DOC-D11・バッチ一覧 D12・画面一覧 D13（画面遷移図つき）・帳票一覧 D14・外部 IF 一覧 D15（データフローつき）・API 一覧 D16・エンティティ一覧 D17（論理データモデル。論理 ER 図つき）・CRUD マトリックス D18 | 各一覧の原本 | 一覧の表（機能一覧と画面一覧には業務の列。業務ごとの基本設計書へのリンク） |
| 基本設計 | 移行設計書 DOC-D04（HTML と PowerPoint） | migration-design | 移行の方式・移すまとまりと件数の見込み・入れる先のエンティティ・変換と洗い替えのルール・コードの読み替え・移行ツールの構成・手順・検証・切り戻し |
| 基本設計 | データ移行の対応表 DOC-D10（HTML と Excel） | migration-mapping・エンティティ | いまの項目 → 新しい項目（エンティティの属性の column）・変換のルール・既定値・対応しない項目の扱い |
| 基本設計 | 結合テスト仕様書 DOC-T03 | integration-tests・受け入れのシナリオ | シナリオ一覧・パターンと期待値（結果・確認日・確認者の列）・受け入れのシナリオとの対応 |
| 詳細設計 | 機能詳細設計書 DOC-D21 | functions・rules・crud・openapi・機能要件 | 概要・入力・処理・出力・業務ルール（決定表）・使う画面とバッチ・使うエンティティ・エラー・関わる要件 |
| 詳細設計 | バッチ詳細設計書 DOC-D22 | batches | 概要・入力・処理・出力・エラーと再実行・関わる機能 |
| 詳細設計 | 画面詳細設計書 DOC-D23 | screens・画面の詳細 | 概要・レイアウト・項目定義・動き・メッセージ・関わる機能 |
| 詳細設計 | 帳票詳細設計書 DOC-D24 | reports | 概要・レイアウト・項目・関わる機能 |
| 詳細設計 | IF 詳細設計書 DOC-D25 | interfaces | 概要・項目の対応・エラーと再送・関わる機能 |
| 詳細設計 | テーブル一覧 DOC-D19（物理データモデル。HTML と Excel。主題領域ごとの物理 ER 図つき） | エンティティ（table・column・type・fk） | テーブルの一覧（主題領域・列の数・主キー・外部キーの参照先）。表の作成の文（DDL）は詳細設計の終わりに `tools/gen_ddl.py` が同じ定義から作る |
| 詳細設計 | テーブル定義書 DOC-D26（1 テーブル 1 ファイル） | エンティティ・crud | 概要（テーブル・エンティティ・主題領域・元の概念のエンティティ）・列（型・桁・主キー・必須・外部キーの参照先）・状態の遷移・使う機能 |
| 詳細設計 | 移行ツール詳細設計書 DOC-D27（1 ツール 1 ファイル。HTML は移行設計書） | migration-design・migration-tools・対応表 | 概要・入力・処理・出力・変換のルールと読み替え・エラーとやり直し・照合 |
| 詳細設計 | モジュール設計書 DOC-D02（HTML） | modules | モジュール構成・主要なクラス |
| 詳細設計 | 単体テスト仕様書 DOC-T04（1 機能 1 ファイル） | 単体テスト仕様 | 概要・テストケース（結果・確認日・確認者の列） |

業務の分け方（`tools/design_books.py` の `Model.businesses`。WBS の行の案 `tools/wbs_plan.py` と spec_check の D8 も同じ判定）:

- 業務は要件の業務（業務要件定義書の `processes` の BP）。機能は機能要件の `br`（業務要件）の業務 → 載る画面の業務の順に引く。画面は要件の想定の画面の `bp`
- 名前に「マスタ」を含む業務は、画面ごとに「○○マスタ」の業務に分ける（種類が「マスタの保守」の画面はもとの業務に残す）
  - 分けた業務のファイル名と一覧の「業務の ID」は、親の業務の ID に枝番を付ける（`BP-07-1_医療機関マスタ.xlsx`。枝番はもとの業務の中の画面の一覧の順）。画面の ID は使わない（業務と画面の ID が同じ並びに出るため）
- ログイン・メニューの画面と、名前に「全体」「横断」「共通」を含む業務は「共通」。業務の引けない機能・画面も共通に入る（spec_check の D8 が警告）
- 帳票・バッチ・外部 IF は関わる機能の業務
- 機能・画面・帳票・バッチ・外部 IF の行に `business: 業務の名前` を書けばそれが勝つ（要件の業務の名前・「共通」・新しい名前のどれでもよい）

一覧と個別の設計書の中では、ほかの行を ID でなく「受注登録（機能一覧 No.1）」の形（名前 + 一覧の名前 + No.）で示す。No. は ID の番号の部分。

## functions.yaml

```yaml
items:
  - id: FN-001                      # 要件の FN をそのまま使う
    name: 受注登録
    summary: 営業事務が電話・FAX の注文を登録する   # 機能一覧の「処理の概要」（無ければ機能要件の description）
    input:                          # 文字列の並びでもよい。表にするなら項目ごとの dict
      - {name: 得意先, type: コード, required: true, from: 受注登録の画面}
      - 数量
    process: [得意先の取引の状態を確かめる, 与信の残りを計算する（RL-01）, 受注を作る]   # （RL-NN）はその手順の業務ルール
    output: [{name: 受注番号, to: 受注登録の画面}, 受注の状態]
    screens: [SC-01]                # 画面・API・バッチのどれか 1 つ以上
    apis: [API-001]
    batches: []
    rules: [RL-01]
    module: MD-01
    business: 受注                  # 任意。業務ごとの基本設計書のどの業務に入れるか（無ければ機能要件の業務要件の業務。画面・帳票・バッチ・外部 IF にも書ける）
    errors:                         # 機能詳細設計書の「エラー」のシート。API の x-error-codes も足して出す
      - {code: CREDIT_OVER, when: 与信の残りを超える, message: 与信の限度を超えています, action: 保留にして承認へ回す}
    backend:                        # バックエンドの処理（下の節。無いと D18）
      steps: []
```

## 機能仕様とバックエンドの処理（2026-12-21 追記。オーナー指摘「機能仕様書のような言葉で各モジュールを説明するドキュメントがない」「バックエンド側の処理について説明がなさすぎる」）

**機能仕様**（`function-specs.yaml`）は業務ごと（受注機能・出荷機能・商品マスタ機能など。業務ごとの基本設計書の 1 業務）に 1 行。表の羅列にせず、7 つの項目を文で書く。
業務ごとの基本設計書（DOC-D03）の 1 枚目「機能仕様」になる。業務に無い・項目が欠けると D18（設計の承認 `--release spec` では業務に無いことがエラー）。

```yaml
meta: {title: 機能仕様, renders_to: [{doc: DOC-D03, part: "1"}]}
items:
  - business: 受注                  # 業務ごとの基本設計書の業務の名前（要件の業務・○○マスタ・共通）。業務に無い名前はエラー
    purpose: 医療機関からの注文を受注として登録し、与信の範囲で確定する                       # 目的
    users: 営業事務が電話・FAX の注文を受けたときに登録する。経理の課長は与信を超えた受注を承認する   # 使う人と場面
    flow: [注文を受ける, 医療機関・商品・数量を入れる, 契約の単価と与信を確かめる, 確定か保留にする]  # 処理の流れ（F1・F2 … の ID つきで出る）
    # flow の行は {step, who, screen, fn, data} でもよい（そのとき手順ごとの担当・画面・データの表 1 が出る）
    # figures: [flow, states, screens_data]   # 任意。言葉の下に出す図と表を選ぶ（書かなければ中身があるものを出す）
    data: 受注と受注明細を作り、医療機関・商品・契約単価を読み、与信の残りを減らす               # 扱うデータ
    rules: [契約の単価を当てはめる（契約単価決定）, 与信の残りを超えたら保留（与信確認）]       # 業務ルール（決定表の名前を添える）
    relations: [出荷: 確定した受注を出荷指示に載せる, 請求: 出荷した受注を請求の元にする]      # 他の機能との関わり
    exceptions: [与信を超える → 保留にして承認へ回す, 同じ受注を同時に直した → 後の人に読み直させる]  # 例外
```

機能仕様は**言葉が主**で、言葉で伝わりにくい所を図と表で補う（2026-12-21 オーナー「機能仕様は言葉と必要なら絵や票でも説明ね」）。図と表だけの節にはしない。言葉のシート（1-1）の後に、図と表を 1 つ 1 枚のシート（1-2 から。印刷で列の見出しを続きの頁に出すため）で置き、図 1 処理の流れ（手順が 3 つ以上。箱の ID は言葉の F1… と同じ）・表 1 手順ごとの担当・画面・データ（flow を行で書いたとき）・表 2 この業務で状態が移るデータ（エンティティの states）・表 3 画面と機能とデータのつながり（CRUD から）が出る。

**バックエンドの処理**（`functions.yaml` の行の `backend`）は、サーバーの側で行う処理を段の順に書く。段の種類は
`検査`（入力の検査）・`読む`・`業務ルール`・`計算`・`更新`（データの更新。テーブルごとに 1 段、更新する順に）・`外部 IF`・`返す`（結果の返し方）。
`transaction` はトランザクションの範囲（どの更新を一緒に確定し、外部 IF をその内に入れるか外に出すか）、
`protection` は方式設計書の異常とデータの保護の決め事（`DP-NN`）。段ごとに `protection` を書いてもよい。

```yaml
    backend:
      steps:
        - {kind: 検査, what: 医療機関と商品がマスタにあり、数量が 1〜9999 か確かめる, detail: 医療機関コードで医療機関を読む。無ければ NO_MASTER}
        - {kind: 業務ルール, what: 契約の単価を当てはめ、与信の残りと比べる, rule: RL-01}
        - {kind: 計算, what: 金額 = 契約の単価 × 数量 の合計}
        - {kind: 更新, what: 受注を作る, entity: 受注ヘッダ, op: C}
        - {kind: 更新, what: 受注明細を作る, entity: 受注明細, op: C}
        - {kind: 更新, what: 与信の残りを減らす, entity: 与信, op: U, protection: DP-03, detail: 医療機関の与信の行を先に取る, on_error: ロールバックして LOCK_TIMEOUT を返す}
        - {kind: 外部 IF, what: 確定した受注を出荷指示に載せる（コミットの後。送るのはバッチ）, interface: IF-01}
        - {kind: 返す, what: 受注番号と状態を返す。業務のエラーはコードで返す}
      transaction: 受注・受注明細の作成と与信の残りの更新を 1 つのトランザクションにする。外部 IF はコミットの後
      protection: [DP-01, DP-02, DP-06]
      idempotency: 画面の受付の番号で二重の登録を弾く      # 任意。二重登録の防止（機能詳細設計書の表の下に出る）
```

基本設計と詳細設計の分担:

| | 業務ごとの基本設計書（DOC-D03。基本設計） | 機能詳細設計書（DOC-D21。詳細設計） |
|---|---|---|
| 書くこと | 段の順と何をするか（`what`）・更新するテーブルと順・トランザクションの範囲・使う保護の決め事・外部 IF をトランザクションの内か外か・何を返すか | 段ごとの条件と読み方・更新のキー（`detail`。版の比べ方・行を取る順・採番）・失敗したときの戻し方とエラーのコード（`on_error`）・二重登録の防止（`idempotency`） |
| 書かないこと | 項目ごとの検査の条件・決定表の規則・エラーの文言 | 方式（楽観ロックか悲観ロックか、どこで区切るか）の決め直し。方式は方式設計書を引く |

検査（D18）: バックエンドの処理が無い・CRUD で作る・更新・消すテーブルに更新の段が無い・更新があるのにトランザクションの範囲か排他の決め事（楽観ロック・悲観ロックの DP）が無い（どれも警告。`--release spec` ではエラー）、
検査・返すの段が無い・更新の段のテーブルが CRUD に無い（警告）、知らない段の種類・方式設計書に無い DP・外部 IF 一覧に無い IF（エラー）。
楽観ロックの DP を引いて更新するエンティティに版の列が無いと D16 の警告。版の列はデータ設計の標準の共通カラム（`templates/standards/data.yaml` の `version`）で全部のテーブルに付くので、エンティティの YAML には書かない。`common_omit: [version]` で外したテーブルを楽観ロックで更新するときだけ出る。

## screens.yaml / batches.yaml / reports.yaml / interfaces.yaml

```yaml
# screens.yaml（項目・動き・メッセージは specs/design/{業務}/screens/*.yaml）
items:
  - {id: SC-01, name: 受注登録, fn: [FN-001], next: [SC-02], roles: [SH-02]}   # 種類は要件の想定の画面の type を引き継ぐ（type で上書き可）
# batches.yaml
items:
  - id: BT-01
    name: 出荷指示連携
    fn: [FN-004]
    trigger: "毎時"
    summary: 確定した受注の出荷指示を倉庫へ送る
    input: [受注]
    output: [出荷指示]
    process: [送っていない出荷指示を集める, ファイルを置く]
    errors: [{when: 相手のフォルダに置けない, action: 次の回に置き直す}]
    rerun: 送った印を見て、送っていないものだけ送る       # 無いと D7 の警告
# reports.yaml
items:
  - id: RP-01
    name: 受注一覧
    fn: [FN-005]
    trigger: 画面から
    format: PDF
    paper: A4 横
    fields: [{name: 受注番号, maps_to: 受注ヘッダ.受注番号}, {name: 金額, maps_to: 受注ヘッダ.金額, format: 3 桁ごとにカンマ}, 状態]
    layout: {areas: [{name: 見出し, items: [帳票の名前, 出した日時]}, {name: 明細, items: [受注番号, 金額, 状態]}]}
# interfaces.yaml
items:
  - id: IF-01
    name: 倉庫出荷指示
    partner: 倉庫システム（架空）
    direction: 送る                 # 送る / 受ける
    method: CSV のファイル
    frequency: 毎時
    format: UTF-8 の CSV・見出しの行あり
    fields:                         # 入出力の項目の対応（相手の項目 → こちらのエンティティ.属性）。必須: 無いと D5 の警告（設計の承認 --release spec ではエラー）。型が無い項目も D5
      - {name: ORDER_NO, type: string(20), required: true, to: 受注.受注番号}
      - {name: ITEM_CD, type: string(13), required: true, to: 出荷指示.商品, convert: 相手のコードへ置き換える}
    errors: [{when: 相手のフォルダに置けない, action: 次の回に置き直す}]   # 無いと D5 の警告
    retry: {times: 3, interval: 10 分, then: 運用の担当へ知らせる}         # 無いと D5 の警告
    fn: [FN-004]
```

## integration-tests.yaml（結合テスト。基本設計で決める）

1 つのシナリオは 1 つの業務の流れで、機能・画面・外部 IF をまたぐ。パターンごとに手順と期待値を書く（期待値が無いと D6 のエラー）。
外部 IF はどれかのシナリオでまたぐ（またがない IF は D6 の警告）。`scenarios` は同じ流れを確かめる受け入れのシナリオ（Gherkin の @api・@e2e）の名前。

```yaml
meta: {title: 結合テスト, renders_to: [{doc: DOC-T03, part: "1"}]}
items:
  - id: IT-01
    name: 電話の注文から出荷指示まで
    kind: 画面                       # 画面 / API
    fn: [FN-001, FN-010, FN-013]
    screens: [SC-01, SC-17]
    interfaces: [IF-01]
    precondition: 架空の医療機関に与信の残り 999,999 円
    scenarios: [営業事務が受注を登録すると確定する]
    patterns:
      - {id: P1, name: 与信の内に収まる, steps: [ログインする, 数量 1 で登録する], input: [数量 1], expected: [受注が確定になる, 出荷指示のファイルに 1 行出る]}
      - {id: P2, name: 与信を超える, steps: [数量 9999 で登録する], expected: [受注が保留になる]}
```

移行ツールのつなぎ（抽出から照合まで）も結合テストのシナリオにする（2026-12-20。オーナー指摘「設計の中に移行ツールの設計が入っていないかも」）。
`kind: 移行` とし、`migration` に通す移行ツールの ID（`MIG-NN`）を書く。どのシナリオでも通らない移行ツールは Z5 の警告（設計の承認ではエラー）、
移行設計に無い ID はエラー。`migration` のあるシナリオは機能が 1 つでも D6 の「1 機能だけ」の警告を出さない。
移行リハーサル（本番と同じ手順を本番と同じ構成で通す）は結合テストでなく、全体テスト計画書（DOC-T01）のテストの段の 1 つで、中身は移行設計書の手順と検証の方法による。

```yaml
  - id: IT-05
    name: 移行のデータの取り込み（抽出から照合まで）
    kind: 移行
    fn: [FN-044]
    migration: [MIG-01, MIG-02, MIG-03, MIG-04, MIG-05]
    precondition: 架空の CSV（医療機関 10 件・受注 100 件）と、件数と金額の合計の CSV
    patterns:
      - {id: P1, name: 全件が通る, steps: [読み込む, 変換する, 投入する, 照合する], expected: [全部の表の件数と金額の差が 0]}
      - {id: P2, name: 投入をやり直す, steps: [投入を 2 回流す], expected: [2 回目の後も件数が同じ（重ならない）]}
```

## crud.yaml

```yaml
items:
  - {fn: FN-001, entity: 受注ヘッダ, ops: C}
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
data_protection: []                 # 異常とデータの保護（下の節。DOC-D01 の 6 章）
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

## 異常とデータの保護（architecture.yaml の data_protection。2026-12-21 追記。オーナー指摘「楽観ロックするの？悲観ロックするの？」）

方式設計書（DOC-D01）の 6 章。system-architect が書く。点検表 `templates/checklists/data-protection.yaml` の項目（トランザクションの境界・排他・途中で止まったとき・バッチの再開・二重登録の防止）ごとに 1 行以上。
欠けは D16 の警告（設計の承認 `--release spec` ではエラー）。排他の行は `method` が楽観ロックか悲観ロックのどちらかで（違えばエラー）、`when` にどの処理で使うかの基準を書く。
既定の案（点検表の hint）: 人が画面で読んでから更新するまで間がある更新は楽観ロック（版の列を更新の条件に入れる）、残りを減らす・番号を取る短い処理は悲観ロック（行を先に取る。取る順は主キーの昇順）。

```yaml
data_protection:
  - {id: DP-01, topic: トランザクションの境界, decision: 画面からの 1 回の登録・更新（API の 1 回の呼び出し）を 1 つのトランザクションにする。外部 IF の送受信は入れない}
  - id: DP-02
    topic: 排他
    method: 楽観ロック
    when: 人が画面で読んでから更新するまでに間がある更新（受注の変更・マスタの保守）
    decision: 版の列（共通カラム）を読んだ値と比べて更新し、更新が 0 件なら「ほかの人が先に更新しました」と出して読み直させる
    applies: [受注の変更, 商品マスタの保守]
  - {id: DP-03, topic: 排他, method: 悲観ロック, when: 残りを減らす・番号を取る短い処理（在庫の引当・与信の残り・採番）, decision: 更新の前に行を取る。取る順は主キーの昇順。5 秒待って取れなければ業務のエラー, applies: [与信の残り, 採番]}
  - {id: DP-04, topic: 途中で止まったとき, decision: トランザクションの中はロールバック。コミットの後の外部 IF の失敗は同じキーで再送（冪等）。相手の側の取り消しが要るものは取り消しの処理（補償）}
  - {id: DP-05, topic: バッチの再開, decision: 100 件ごとにコミットし、処理した印を同じトランザクションで付ける。再開は印の無いものから}
  - {id: DP-06, topic: 二重登録の防止, decision: 画面は送信ごとの受付の番号を 1 回だけ使う。取り込みは相手の伝票番号に一意の制約}
```

機能ごとの設計（`functions.yaml` の `backend`・バッチの `rerun`）は、この ID を `protection` で引く。方式を機能ごとに決め直さない。
楽観ロックの版は `templates/standards/data.yaml` の `version`（共通カラム。データ設計の標準）を使う。方式の側で別の列を決めない。

## 要件からアプリの設計への落とし込みと実装できるかの点検（2026-12-21 追記。`tools/design_trace.py`・spec_check D19〜D21）

オーナー指摘「RFP とかだとシステムへ落ちていないことが多い。設計チームでよりアプリケーションとしての設計を行っているか、抜け漏れないか、詳細設計→実装することが可能なのか」。新しい原本は無い。今の原本（要件と設計）を突き合わせる。点検の項目は `templates/checklists/implementability.yaml`。

| 表 | 1 行 | 出し方 |
|---|---|---|
| 要件 → 設計の部品 | 要件 1 つ（機能要件・想定の画面・非機能要件・業務ルールのある業務要件・データ） | `uv run python tools/design_trace.py`（`--gaps` で足りない行だけ） |
| 実装できるかの点検 | 設計の機能 1 つ | `uv run python tools/design_trace.py --impl` |

要件と設計の部品のつなぎ方: 機能・画面の機能要件 → 同じ ID の機能（と、その画面・API・バッチ・決定表・CRUD のエンティティ）/ 帳票の機能要件 → 帳票一覧の `fn` / 外部 IF の機能要件 → 外部 IF 一覧の `fn` / 想定の画面 → 同じ ID の画面 / 非機能要件 → 方式・インフラ設計・技術スタックの行の中の NF の ID / 業務要件の業務ルール → その業務要件の機能の決定表・業務ルールの段か、方式・インフラ設計の行の中の BR の ID / データ → データ設計の標準の `data_rows`（警告は D12）。テストの側の表（`tools/test_trace.py`）とは設計の部品の ID でつながる。

検査: D19 要件が設計の部品に落ちていない（警告。設計の承認 `--release spec` ではエラー。非機能要件は警告のまま）/ D20 粗い（要件の入出力の項目が設計に無い・要件の例外が設計に無い・設計の処理が要件の説明を写しただけ・決定表の規則が 1 つだけ。警告）/ D21 実装できるかの点検（入力と出力の型・入力の検査・決定表の条件と結果・データを変える機能のエラー・API の要求（requestBody）と応答（responses）・画面の使う人（roles）。警告。`--release spec` ではエラー）。

汎用版 0.4.3 で足したこと（試しの案件の独立レビュー R1-06・R2-05）:

| 見るもの | どう見るか | 記号 |
|---|---|---|
| 削除にした機能要件（`status: 削除`） | 「設計の機能が無い」と言わない。置き換え先（`replaced_by`。画面・機能・API・バッチ・帳票・外部 IF の ID。機能要件を指せばその先をたどる）が設計にあるかを見て、表の設計の部品の欄に出す。置き換え先が設計に無ければ言う | D19 |
| 要件の例外 | 数でなく 1 件ずつ、最初の文の語（漢字・片仮名・英数の 2 文字以上。どの機能にも出る語ほど軽い）が、その機能のエラー（`when`・`message`・`action`）・決定表の規則（`when`・`then`）・画面のメッセージ（`when`・`text`）・バッチのエラーのどれかに半分以上あるかを見る。当たらない例外を文のまま出し、一番近いものを添える | D20 |
| 機能の入力と API の要求の値 | 機能が `x-fn` の先頭の API だけ。項目は API の `title` が機能の入力の名前と同じか、その中に含まれるもので当てる。必須（`required` が両方で違う。新規の API〔POST〕だけ。「〜とき」だけ要る入力は見ない）・明細の行数（機能の入力かエラーの「1〜99 行」と配列の `minItems`・`maxItems`）・上限と下限（機能の入力の `min`・`max` か「1 以上」「9999 以下」と `minimum`・`maximum`。API にだけある上限は出どころが無いと言う）・選べる値（機能の型の「区分（a・b・c）」か `values` と `enum`）。名前で当てるので設計の承認でも警告のまま | D21 |

使うテーブルと更新の順・トランザクションと排他は D18、画面の項目と検索条件は D17 が言う。足りないものは推して埋めず、設計の未決（問合せの候補か設計の課題）に起こす。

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
name: 受注ヘッダ                     # 明細を持つ表は「〜ヘッダ」。用語集の term は「受注」のまま
concept: CE-002                      # どの概念のエンティティ（要件定義のデータモデル（概念）DOC-R04）から来たか。分けたときは同じ CE を複数の EN が指す。無い ID は Y3
table: order_header                 # 物理名。英小文字のスネークケース・単数。「ヘッダ」は _header、「明細」は _detail
tenant: false                        # テナントの表か（true なら tenant_id と RLS を付ける）
attributes:
  - {name: 受注番号, column: order_no, type: string(20), pk: true}
  - {name: 得意先, column: customer_code, type: string(10), required: true, fk: EN-002.customer_code}
  - {name: 金額, column: amount, type: "decimal(12,0)", required: true}
  - {name: 状態, column: status, type: "enum(登録,確定,保留)", required: true}
  - {name: 登録日時, column: created_at, type: timestamp, required: true}
states:                              # 状態の遷移（単体テスト仕様の網羅の出どころ）
  field: 状態
  transitions:
    - {from: 登録, to: 確定}
    - {from: 登録, to: 保留}
    - {from: 保留, to: 確定, by: 与信の担当}
```

型は `string(n)`・`integer`・`bigint`・`decimal(p,s)`・`date`・`timestamp`・`boolean`・`enum(a,b,…)`。名前を変えるときは `renamed_from: 古い列名` を書く。

### データ設計の標準（2026-12-21 追記。`templates/standards/data.yaml`・`tools/data_std.py`・spec_check の D9〜D15・D25）

オーナー指摘「エンティティやカラムが明らかに少ない。受注のステータスは何で管理するの？なんの商品を登録したの？」「共通のカラムはどのテーブルでも持つべき」「履歴が必要なテーブルは絶対ある」「テーブル名なのに『受注の明細』はない、名詞にするべき」「第 3 正規化まで考えるとテーブル数明確に足りなくね？」。上の例は形を示すための短いもので、実際の設計は次の決まりに従う。

```yaml
id: EN-002
name: 受注明細                       # 業務の用語の複合名詞。「受注の明細」は D11 のエラー。明細を持つ表は「受注ヘッダ」、明細は「受注明細」
concept: CE-013
table: order_detail                  # 受注ヘッダ = order_header と対にする
kind: トランザクション               # マスタ / トランザクション / コード。書かなければ concept の主題領域の区分
history: {way: 履歴テーブル}         # 履歴テーブル / 版の行（columns: [適用開始の列, 適用終了の列]）/ 持たない（reason: 理由）
attributes:
  - {name: 受注番号, column: order_no, type: string(20), pk: true, fk: EN-001.order_no}
  - {name: 行番号, column: line_no, type: integer, pk: true}
  - {name: 商品, column: item_code, type: string(13), required: true, fk: EN-004.item_code}
  - {name: 数量, column: qty, type: integer, required: true}
  - {name: 単価, column: unit_price, type: "decimal(10,0)", required: true, snapshot: 受注の時点の契約単価を残す（後で契約単価が変わっても受注の金額は変えない）}
  - {name: 状態, column: status, type: "enum(登録,保留,確定,出荷指示済,一部出荷,出荷済,請求済,返品,取消)", required: true}   # 値は業務要件の状態の並びと同じ言葉。状態の単位が明細なら明細に持つ
# 共通カラム（作成日時・作成者・作成プログラム・更新日時・更新者・更新プログラム・版）は書かない（生成器が足す）
# common_omit: [version]  common_omit_reason: …   # 外すときだけ
# standalone: …                                    # どのエンティティとも外部キーでつながらないときの理由
```

| 項目 | 決まり | 検査 |
|---|---|---|
| 共通カラム | 全テーブルに付く。エンティティには書かない（gen_ddl・テーブル一覧 D19・テーブル定義書 D26 が足す）。業務の日付（受注日・出荷日）は別の列 | D9: 属性に同じ列がある（警告）・外す理由が無い（エラー） |
| 版（`version`） | 楽観ロックの版。更新のたびに 1 足し、更新の条件に前の版を入れる。ロックの方針（楽観・悲観）は方式設計 | — |
| 履歴 | `history.way` を全エンティティに書く。履歴テーブルは `{table}_history`（履歴番号・操作〈登録・更新・削除〉・元の列・共通カラム。外部キーは付けない）を gen_ddl が作る | D10: 無い（警告）・持たない理由が無い・版の行の列が無い（エラー） |
| 適用期間 | 税率・料率・単価・レートのように時期で値が変わるマスタ・コードには、適用期間（開始日と終了日）を持たせる（2026-12-22 オーナー承認）。版の行（`history: {way: 版の行, columns: [適用開始の列, 適用終了の列]}`）か、適用開始日と適用終了日の属性。新しい行を足して参照する側を付け替える持ち方は、改定の日の前の伝票を後で直すときにどの値かを引けないので、期間の代わりにしない。改定しない値は属性に `fixed_reason: 理由`。伝票に写した値（`snapshot`）とトランザクションの値は対象でない。見る名前は `templates/standards/data.yaml` の `time_varying` | D25: 期間が無い（警告・高） |
| 名前 | 業務の用語の複合名詞。「の」で繋がない。明細を持つ表は「〜ヘッダ」、明細は「〜明細」（受注ヘッダと受注明細）。明細の無い表に「ヘッダ」は付けない。概念・業務・用語の呼び名は「受注」のまま | D11: 「の」（エラー）・明細の名前・属性の名前の「の」（警告）。D11.ヘッダ: ヘッダの有無（中） |
| 物理名（`table`） | 論理名（`name`）と 1 対 1。英小文字のスネークケース（`[a-z0-9]` と `_`）・単数形。「〜ヘッダ」は `_header`、「〜明細」は `_detail` で、対になる 2 つは接尾の前をそろえる（`order_header`・`order_detail`、`invoice_header`・`invoice_detail`。`lines` で明細を表さない）。英単語は略さない（`cust`・`qty` は使わない）。`m_`・`t_` を付けない。DB の予約語 1 語だけにしない（利用者は `app_user`）。同じ業務の語にはいつも同じ英単語を当てる。末尾は区分 `type`・種別 `kind`・分類 `category`・記録 `log`。明細の下の表は親の物理名に語を足す（`order_detail_lot`）。ローマ字は使わない。63 バイト以内（`_history` 等を足した名前も）。命名規則表の原本は `templates/standards/data.yaml` の `naming.table` | D11.物理名: 決まりに合わない・ヘッダと明細が対でない（中）・2 つの表の物理名が同じ（履歴テーブル・大文字小文字だけの違いを含む）・DB に作る名前が 63 バイトを越える（エラー） |
| 網羅 | 概念のエンティティ → 論理のエンティティ（作らないものは `crud.yaml` の `concepts_excluded: [{id: CE-NNN, reason: …}]`）。業務の状態（業務要件の `states`）→ 状態の列（enum の値か、コードの表への外部キー） | D12（警告） |
| 正規化 | 第 3 正規形まで。繰り返しの列は明細に分ける。外部キーで引けるマスタの属性を写さない（写すなら `snapshot: 理由`） | D13（警告。第 2 正規形と名詞の抜けは design-reviewer のデータの観点） |
| ER | 全エンティティに主キー。関連は外部キー。孤立するなら `standalone: 理由` | D14: 主キー・外部キーの先（エラー）・孤立（警告） |
| 規模の目安 | 属性（共通カラムを除く）がトランザクション 5・マスタ 3 より少ない（仮の目安。根拠は標準のファイル）・業務が使う概念のエンティティより論理のエンティティが少ない | D15（警告） |
| 番号の採り方 | 機能の段・方式の文で「DB のシーケンスで取る」「採番の表から取る」と書いた番号は、属性に `numbering: {way: シーケンス, format: 番号の形}` か `numbering: {way: 採番の表, table: EN-NNN, format: …}` を書く。シーケンスは gen_ddl が `CREATE SEQUENCE {table}_{column}_seq` を出す（数の列は既定の値が nextval）。欠番を許さない番号は採番の表（番号の種類〈主キー〉・次の値。名前は「採番」）を案件のエンティティとして作り、同じトランザクションで行を悲観ロックで取って 1 足す。文字の番号は `format` に桁・前ゼロ・年を含むかを書く | D18: 文に書いた番号に numbering が無い・採番の表のエンティティが無い・知らない way（エラー。文に書いた番号の抜けは警告・高）・文字の番号に format が無い（警告） |
| 文に出る表 | 機能の段（`backend.steps` の what・detail）・バッチの手順（`process`）・方式の異常とデータの保護（`data_protection` の decision・when）に出る「〜の表」「〜の記録」はエンティティにする（名前・テーブル名・`aliases: [別の呼び方]` で当てる）。表でないもの（文書・ログ）は `crud.yaml` の `not_tables: [{name: 決定の記録, reason: …}]`。段の `entity` もエンティティの名前で書く。CRUD の注記で表を「この回では置いていない」「詳細設計で足す」と先送りしない | D18: 「〜の表」「〜の記録」が無い・段の entity が無い・CRUD の注記の先送り（警告・高） |
| 状態の遷移 | 終わりの状態（出る遷移が無い・`（終わり）` へ出る）でない状態には、人が動かす遷移（取り消す・打ち切る。`by` に役割）を置く。相手のシステムの応答を待つ状態（出荷の指示を送った・送信エラー）が典型。置かないときは `states.no_manual_end: [{state: 状態, reason: 理由}]`。始まりの状態（`（始まり）` から入る・最初の遷移の from・`states.initial`）は見ない。保留の理由のような「{状態}理由」の属性の値は、決定表の then と、その状態へ入る遷移の `when` で同じ語を使う | D23: 行き止まり・システムが送り直しを続けて人が止められない（警告・高）/ 決定表の then の理由が遷移の when に無い・決定表が読める遷移が無い（警告・中） |
| 操作した人の列 | 名前が `_by` で終わる列（received_by・approved_by）は利用者のエンティティを外部キーで指す（共通カラムの作成者・更新者と同じ）。業務上の担当者を社員で持つときは属性に `actor_reason: 理由`（標準の `actor_columns`） | D24（警告） |

警告のうち D9 の同じ列・D10 の無い・D12・D13・D14 の孤立は設計の承認（`spec_check --release spec`）ではエラーになる。移行の対応表は共通カラムに行を置かなくてよい（移行ツールが作成プログラム・作成者を入れる。移行ツールの設計に書く）。

データの設計は 3 段（2026-12-20 オーナーとの話）: 要件定義の**概念データモデル**（データモデル（概念）DOC-R04。主題領域 `DA-NN` と概念のエンティティ `CE-NNN`。属性なし）→ 基本設計の**論理データモデル**（エンティティ一覧 DOC-D17 と論理 ER 図。エンティティ・関連と多重度・主キーまで）→ 詳細設計の**物理データモデル**（テーブル一覧 DOC-D19 と主題領域ごとの物理 ER 図、テーブル定義書 DOC-D26、DDL）。1 つのエンティティ定義（この YAML）が論理と物理の両方の元で、論理の図と表は `name`・`pk`・`fk` だけを、物理の図と表は `table`・`column`・`type` も使う。

```yaml
concept: CE-010                     # 元の概念のエンティティ（1 つか並び [CE-010, CE-011]）。主題領域はここから引く（並びなら先頭の CE の主題領域）
                                    # 主題領域はエンティティに書かない（概念データモデルと二重に持たない）。concept が無ければ作る機能の業務、それも無ければ「その他」
```

論理 ER 図の多重度は外部キーから決める: 外部キーが主キーと同じ列なら「1 対 1」、そうでなければ「多 対 1」。外部キーが必須でなければ指される側は「0..1」。論理 ER 図はエンティティが 30 を超えると主題領域ごとに分け、物理 ER 図はいつも主題領域ごとに 1 枚にする（ほかの主題領域の相手は枠の外の破線の箱）。

## ui-parts.yaml（画面の型と共通部品）

画面をいくつかの型と共通の部品で組むための決め。**画面の詳細（`specs/design/{業務}/screens/*.yaml`）を書く担当を並べる前に、ux-designer 1 人が書き終える**。
雛形は `templates/standards/ui-parts.yaml`（型と部品と使いやすさの決まり・色と寸法のトークンと対比の組・書式・方式の共通エラーの文言）。写して、案件の業務の言葉に直す。画面一覧（DOC-D13）の 3 章と 4 章になる（客先の承認に入る）。

```yaml
# ui-parts.yaml（雛形の全体は templates/standards/ui-parts.yaml）
placeholder: "{項目名}"                 # 文言の差し込みの書き方は 1 つ
wording: {back: ["一覧へ戻る", "メニューに戻る"], suru: 付けない}
common_codes: [VERSION_CONFLICT, LOCK_TIMEOUT]   # 画面に扱いが要る、方式の共通のエラーのコード
patterns:
  - {id: PT-06, name: 伝票型の登録, areas: ["見出し", "操作"], slots: [header, lines, summary], parts: [PA-01, PA-07], use: 伝票の見出しと明細を入れて登録する}
parts:
  - {id: PA-01, name: 操作の帯, rules: [{rule: 主な操作は 1 つだけにする, checked_by: UI5}, {rule: 主な操作は色で区別する, checked_by: 目視}]}
  - {id: PA-07, name: メッセージ, handles: [VALIDATION_ERROR], wraps: ["antd#message"],
     a11y: [{sc: "4.1.3", rule: 操作の位置を動かさずに読み上げに伝える, checked_by: 目視}], rules: [{rule: エラーの文言は何が起きたかと次にすることを書く, checked_by: 目視}]}
tokens:                                  # 色と寸法。base は素の値、role は意味の名前（base を {道} で指す）。画面と実装は role の名前で引く
  color:
    $type: color
    base: {黒: {$value: "#1F2328"}, 白: {$value: "#FFFFFF"}}
    role: {文字: {$value: "{color.base.黒}"}, 面: {$value: "{color.base.白}"}}
contrast:                                # 文字と地の組。kind は 文字（4.5 対 1 以上）・大きい文字・部品（3 対 1 以上）
  - {fg: color.role.文字, bg: color.role.面, kind: 文字, use: 表の中の文字}
formats:
  - {name: 金額, match: decimal, format: 3 桁ごとのカンマと円を付けて右に寄せる}
messages:                                # code は API のエラーのコード。words は画面の「出る場面」に含まれると当たる言葉
  - {id: MSG-C01, kind: エラー, code: VERSION_CONFLICT, when: ほかの人が先に変えた, text: "ほかの人が先に変えました。最新の内容を読み直してから、もう一度直してください。"}
  - {id: MSG-C10, kind: 情報, words: ["0 件"], when: 探した結果が 0 件, text: "条件に合う{対象}はありません。"}
  - {id: MSG-C11, kind: 確認, when: 取り返せない操作の前, text: "{操作}を行います。よろしいですか。"}
```

部品の `rules` と `a11y` の各行は `checked_by`（確認する検査の番号。機械で確認しないものは `目視`）を持つ。目視の件数は UI15 が情報で出し、設計とコードのレビューで見る。
`wraps` は部品の元の道具（`module` か `module#名前`）。`src/web/internal/`・`src/web/portal/` の業務の画面が直接読み込むと UI11 になる。技術スタックに合わせて直す。
型・部品・共通メッセージをやめるときは行を消さず、`status: 廃止` と `replaced_by`（置き換え先の ID）を足す。文書には出ず、使っている所は UI14 が知らせる（仕様の版の確定の検査ではエラー）。

検査（`spec_check` の UI1〜UI15。`tools/common_scan.py`。UI9 は欠番）: 型が無い・型に無い区画（UI1）・共通メッセージの場面に文言を書いている・無い ref（UI2。無い ref はエラー）・
一覧の上限と API の件数・並べ替え（UI3）・呼ぶ API の共通のエラーの扱い（UI4）・操作の帯と確認（UI5）・差し込みの書き方（UI6）・区分の値の写し（UI7）・
戻ると語尾の言い方（UI8）・共通の候補の採否と理由（UI10）・実装の画面が部品の元の道具を直接使う、表や確認の窓を作る、共通の文言を写す（UI11。社内向けと社外向けの読み込みはエラー。言い換えた写しは機械で見ないので目視）・
部品の使いやすさの決まり（UI12）・色と寸法のトークンと文字の対比（UI13。切れた参照はエラー）・廃止を使っている（UI14）・目視の決め事の件数（UI15）。
直すときの影響は `uv run python tools/common_scan.py uses MSG-C01`。

## common-candidates.yaml

共通にする候補と採否（社内向け。客先に出さない。文書の原本ではない）。`uv run python tools/common_scan.py scan` が `docs/02-design/common-candidates.yaml` を作り直し、
担当が書くのは `decision`（採る・採らない・保留）・`to`（採る行き先。`ui-parts.yaml#MSG-C01` の形かファイル名）・`reason`（採らない・保留は必須）・`owner` だけ（ほかの欄は作り直しで消える）。
部品の原本に同じ場面の共通の文言がもうある候補は、道具が「採る」を入れる。`meta.threshold`（同じ形が何か所で候補にするか。既定 3 は仮の値）は案件で変えてよい。

## openapi.yaml

OpenAPI 3.1。操作ごとに `x-id: API-001` と `x-fn: [FN-001]` を付け、エラーは `responses` に業務のエラーのコードを `x-error-codes: [CREDIT_OVER]` で並べる（単体テスト仕様の網羅の出どころ）。

## screens/*.yaml

画面詳細設計書（DOC-D23）のレイアウト・項目定義・動き・メッセージのシートの元。画面一覧の画面に詳細が無いと D4 の警告。

```yaml
id: SC-01
purpose: 営業事務が電話・FAX の注文を受注として登録する
pattern: PT-06                       # 画面の型（ui-parts.yaml の patterns）。無いと UI1
slots: {header: 受注の見出し, lines: 明細}   # 型の差し込む口に入れる区画の名前。型の区画でも口でもない区画は UI1
layout:                              # 区画ごとに並ぶ項目（上から・左から）。image に画面の見本の画像（任意）
  areas:
    - {name: 受注の見出し, items: [医療機関, 希望の納品日]}
    - {name: 明細, items: [商品, 数量, 単価]}
actions:                             # 操作の帯のボタン。kind: 主 / 通常 / 取り返せない / 戻る。取り返せない操作は confirm が要る（UI5）
  - {label: 受注を登録, kind: 主}
  - {label: 一覧へ戻る, kind: 戻る}
fields:
  - {name: 数量, area: 明細, maps_to: 受注明細.数量, type: integer, required: true, default: "1", min: 1, max: 9999}
  - {name: 医療機関, area: 受注の見出し, maps_to: 受注ヘッダ.医療機関, type: string(10), required: true, check: 医療機関のマスタにあること}
events:                              # きっかけ → 処理 → 移る先（画面一覧の画面）。無いと D4 の警告。行き先が無ければ D4 のエラー
  - {trigger: 登録のボタン, action: 受注を登録する, api: API-001, next: SC-17, message: MSG-01}   # api / fn: 呼ぶ API・機能（無いと D10 の警告）
messages:                            # 共通の場面は文言を書かず ref で指す。差し込みは vars。画面だけの文言にする理由は own
  - {id: MSG-01, kind: 完了, text: 受注を登録しました, when: 登録できた}
  - {ref: MSG-C01}
```

### 画面の入出力と検索条件（2026-12-21 追記。オーナー指摘「画面モジュールの In/OUT 情報・IF 情報足りなくね？受注検索画面で検索項目にするのは何？受注番号だけでは利用しづらい」）

画面ごとに、入力の項目（`fields` の `io: 入力`。省くと入力）・出力の項目（`io: 表示` と、一覧の `list.columns`）・検索条件（`search`）・並び順（`list.sort`）・
件数（`list.page`）・移る先（`events` の `next`）・呼ぶ API・機能（`events` の `api` / `fn`）を書く。業務ごとの基本設計書の「画面」の節と、画面詳細設計書の
「検索条件」「一覧」のシートになる。

検索の画面（種類が検索と一覧・マスタの保守）は検索条件が要る。**番号だけにしない**。業務の原本から導く: 業務フローでその画面を開く人が何を手がかりに探すか
（電話で「先週の○○病院の注文」と聞かれる、など）と、一覧に出すエンティティの日付・人・取引先・商品・状態の属性。目安は 日付の範囲・担当者・取引先・商品・状態。

```yaml
search:                              # 探し方: 一致 / 部分一致 / 範囲 / 選択 / 複数選択。日付の範囲が要らない画面は {conditions: [...], no_date: 理由}
  - {name: 受注日, kind: 範囲, maps_to: 受注ヘッダ.受注日, default: 今月の 1 日〜今日}
  - {name: 受注番号, kind: 一致, maps_to: 受注ヘッダ.受注番号}
  - {name: 登録担当者, kind: 選択, maps_to: 受注ヘッダ.登録者}
  - {name: 医療機関, kind: 部分一致, maps_to: 受注ヘッダ.医療機関}
  - {name: 商品, kind: 部分一致, maps_to: 受注明細.商品}
  - {name: 状態, kind: 複数選択, maps_to: 受注ヘッダ.状態, type: enum}   # 値の並びは写さない（maps_to の属性から引く。UI7）
list:                                # 一覧（出力の項目）
  columns: [受注番号, 受注日, 医療機関, 金額, 状態, 登録担当者]
  sort: [{by: 受注日, order: 降順}, {by: 受注番号, order: 降順}]
  page: {size: 50, max: 1000, over: 条件を絞るよう出す}   # 1 ページの件数・出せる上限・超えたとき。型の既定と同じなら書かない
  sortable: [受注日, 医療機関]         # 列の見出しで並べ替えてよい列。API の sort の enum と同じ（UI3）
  next: SC-17                        # 一覧の行を選んで移る先
fields:
  - {name: 金額, io: 表示, maps_to: 受注ヘッダ.金額, type: "decimal(12,0)"}
```

検査（D17。どれも警告。共通の画面の点検表 `templates/checklists/common-screens.yaml` の CS-02 の `search` が基準）: 検索の画面に検索条件が無い・
**検索条件が番号 1 つだけ**（番号・コードだけ）・**日付の範囲が無い**・一覧の列・並び順・件数が無い・知らない探し方・画面が呼ぶ API・機能が無い。
警告の文に、画面の機能が扱うエンティティの日付・指す先・状態の属性から出した候補を添える。

## rules/*.yaml（決定表）

```yaml
id: RL-01
name: 与信確認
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
    from: RL-01#R1                  # 出どころ: RL-NN#Rn / EN-NNN#遷移元->遷移先 / API-NNN#エラーのコード / SC-NN#項目
    input: {与信の残り: 300000, 受注の金額: 300000}
    expected: 確定
    pending: INQ-143                # 任意。期待値が問合せの回答待ち（推す案で書いた）とき、その問合せ（並びも可。候補なら C-XX-NN）。
                                    # 合否から外し、test_trace --pending の一覧に出す。回答が出たら期待値を直して外す（TC4）
```


## infra-design.yaml（インフラ設計。`docs/02-design/07-infra/`。2026-12-20 追記）

インフラ設計書（DOC-I02。HTML と PowerPoint）・環境一覧（DOC-I11。Excel）・パラメータシート（DOC-I12。Excel）の原本。書くのは設計チームの infra-planner。承認したインフラ方針（要件の `04-plan/infra-policy.yaml`）を、環境ごとの値に落とす。

**インフラのリポジトリとの関係**: インフラの値を決める原本はこの 1 つ。インフラのリポジトリ（`/infra-team`）の infra-architect は、この原本を読んで infra.yaml（`source` にこの原本の行の ID）と IaC に写す。インフラのリポジトリで値を変えたくなったら、ここを直す PR を出す（二重に設計しない）。

```yaml
meta: {title: インフラ設計, renders_to: [{doc: DOC-I02, part: "1"}]}
environments:                        # 環境一覧。ID は方針と同じ（違うと I3）。必須: id・name・region・url
  - {id: ENV-05, name: 本番, purpose: 業務で使う, account: "prod（アカウントの番号）", region: ap-northeast-1, url: "https://…", deploy_mode: aws, iac_dir: envs/aws/prod, status: 決定}
network:  [{id: NW-01, env: ENV-05, name: 本番の VPC, kind: VPC, cidr: 10.50.0.0/16, zone: "1a・1c", routing: "…"}]            # 必須: env・name・cidr。サブネットの行に area（public・app・data）を書くと構成図の詳しい版にアドレスが出る
traffic:  [{id: TR-01, env: ENV-05, from: "…", to: "…", port: "443", protocol: HTTPS, purpose: "…", nf: [NF-35]}]               # 通信の許可。必須: env・from・to・port。表に無い通信は閉じる。flow（方針の FL-NN）を書くと構成図の詳しい版の線に ID とポートが出る
services: [{id: SV-01, env: ENV-05, name: 画面と API, service: ECS on Fargate, size: "1 vCPU・2 GB", units: "2（最大 6）", settings: "…", nf: [NF-02]}]   # 構成。必須: env・name・service・size・units。component（方針の CP-NN）を書くと構成図の詳しい版の箱に大きさと台数が出る
iam:      [{id: IM-01, env: ENV-05, name: デプロイのロール, who: "GitHub Actions（OIDC）", allows: "…"}]                     # 権限。必須: env・name・allows
secrets:  [{id: SK-01, name: DB の接続のパスワード, place: Secrets Manager, who: "…", rotation: "…"}]                         # 秘密情報の置き場所（値は書かない）。必須: name・place
encryption: [{id: EC-01, of: 通信, method: "TLS 1.2 以上", key: "…"}]                                                         # 必須: of・method
monitoring: [{id: MN-01, env: ENV-05, item: 死活, threshold: "…", notify: "…", when: "…", nf: [NF-20]}]                      # 必須: env・item・threshold・notify
backup:   [{id: BK-01, env: ENV-05, of: DB, method: "…", frequency: 毎日, keep: 7 世代, rpo: 直前, rto: 1 時間, restore: "…", nf: [NF-05]}]   # 必須: env・of・frequency・keep
deploy_flow: [{id: DF-01, step: 開発へ, action: "…", approval: "…", env: ENV-02}]                                             # デプロイの流れ（CI/CD）。必須: step・action。env は ID・ID の並び・「—」
costs:    [{id: CS-01, env: ENV-05, item: "…", monthly: "約 6 万円", basis: "…", status: 仮}]                                  # コストの見積。必須: env・item
```

- `env` は環境の ID（一覧に無いとエラー）か「共通」・「—」
- 検査（spec_check の I2・I3）: 原本が無い（設計の原本がある案件で警告）・節が空・必須の欄の欠けは警告で、設計の承認（`--release spec`）ではエラー。一覧に無い環境を指す・知らないデプロイのモード・poc か aws の出す先が 2 つ以上はいつもエラー（I2）。方針と設計の環境の食い違いは警告で `--release spec` ではエラー、同じ環境のデプロイのモードが違うのはいつもエラー（I3）。`area`・`flow`・`component` が方針に無い値を指すのもいつもエラー（I3。2026-12-21）
- クラウドの構成図の詳しい版（インフラ設計書の第 2 部。2026-12-21）: インフラ方針の構成図に、方針の `cloud.env` の環境の行だけを重ねる（サブネットのアドレスはゾーンごとに「1a 10.50.0.0/24」の行、線の名前は「通信の許可の ID ポート 番号」、箱の下に大きさと台数）。していることは載せない（方針の図にある）

## 移行の設計（`docs/02-design/08-migration/`。2026-12-20 追記）

オーナー指摘（2026-12-20 昼「設計の中に移行ツールの設計が入っていないかも」）。移行計画書（DOC-P03。要件定義の `04-plan/migration-plan.yaml`）のデータの行（`MP-NN`）を、
移すまとまり・移行ツール（抽出・変換・投入・照合）・項目の対応に下ろす。3 つの原本と 3 つの文書:

| 原本 | 書く担当 | 文書 |
|---|---|---|
| `migration-design.yaml` | data-architect | 移行設計書 DOC-D04（HTML と PowerPoint。節の組み立ては `tools/mig_design.py`、記載事項は `templates/checklists/migration-design.yaml`、スライドは `templates/slides/d04.yaml`） |
| `migration-mapping.yaml` | data-architect | データ移行の対応表 DOC-D10（HTML と Excel。項目の対応・対応しない項目の 2 章） |
| `migration-tools.yaml` | function-designer | 移行ツール詳細設計書 DOC-D27（Excel。1 ツール 1 ファイル。バッチ詳細設計書の形） |

```yaml
# migration-design.yaml
meta: {title: 移行設計, renders_to: [{doc: DOC-D04, part: "1"}, {doc: DOC-D04, part: "2"}, {doc: DOC-D04, part: "3"}, {doc: DOC-D04, part: "4"}]}
policy:
  approach: 一括                     # 移行計画の方式と同じ（違うと Z5 の警告）
  text: マスタは先に移し、本番の日には差分と取引を移す。抽出は発注元が頼む保守の会社が CSV で出す
  plan: [MP-01, MP-02]               # 移行計画のデータの行
  principles: [変換は取り込み用の置き場で行い、通った行だけを本番の表に入れる]
sets:                                # 移すデータのまとまり。必須: plan・count。entities が無いときは note に理由
  - {id: MS-01, name: 医療機関と納品先, plan: MP-01, source: "得意先マスタ（TKS_MST）", count: "1,200", entities: [EN-003], when: 先に移す, load: 洗い替え}
rules:                               # kind は 変換・クレンジング・洗い替え
  - {id: MR-01, name: 名前の揺れの寄せ, kind: クレンジング, sets: [MS-01], rule: 同じコードの重なりを 1 つに寄せる}
codes:                               # コードの読み替え
  - {id: MC-01, name: 受注の状態, old: 受注区分（0〜4）, new: 受注の状態, map: "0→登録・1→確定", owner: [SH-18], note: ""}
tools:                               # kind は 抽出・変換・投入・照合。まとまりごとに 4 つそろう（欠けは Z5）
  - {id: MIG-01, name: 取り込み用の置き場への読み込み, kind: 抽出, sets: [MS-01], input: 保守の会社が出した CSV, output: 取り込み用の表}
  - {id: MIG-02, name: マスタの変換, kind: 変換, sets: [MS-01], input: 取り込み用の表, output: 変換済みの表, rules: [MR-01], codes: [MC-01]}
steps:   [{no: "1", what: CSV を読み込む, tools: [MIG-01], who: [SH-18], time: 2 時間}]
rehearsals: {count: 2, text: 移行計画の移行リハーサルの 2 回と同じ}   # 回数が移行計画と違うと Z5 の警告
verify:  [{what: 件数, how: 表ごとに並べる, sets: [MS-01], tool: MIG-05, criteria: 差 0}]
fallback: {policy: 新しいシステムの表を空にして戻す, steps: [{step: 受付を止める, who: [SH-18], within: 30 分}]}

# migration-mapping.yaml（1 行 = いまの項目 1 つ）
items:
  - {id: MAP-001, set: MS-01, old_table: TKS_MST, old_field: TKS_CD, old_name: 得意先コード, entity: EN-003, attr: customer_code, rule: そのまま}
  - {id: MAP-002, set: MS-01, old_table: TKS_MST, old_field: YSN_GK, old_name: 与信限度額, entity: EN-003, attr: credit_limit, rule: 円の整数にする, default: "0（空のとき）", rules: [MR-01]}
  - {id: MAP-003, set: MS-01, old_table: TKS_MST, old_field: FAX_NO, old_name: FAX 番号, unmapped: 移さない（新しいシステムで使わない）}

# migration-tools.yaml（移行設計の tools の行を、同じ ID で広げる）
items:
  - id: MIG-01
    trigger: 移行の担当が手で起動する
    input: [保守の会社が出した CSV]
    output: [取り込み用の表, 読み込みの記録]
    process: [ファイルがそろうかを確かめる, 文字コードを変える, 表を空にしてから読み込む]
    errors: [{when: ファイルが足りない, action: 読み込まずに止める}]
    rerun: 表を空にしてから読むので、何度流しても同じ結果になる
    verify: 照合の結果の表を情報システム部と経理が承認する
```

- `attr` はエンティティ（`specs/design/{業務}/entities/EN-NNN.yaml`）の属性の `column`（無ければ `name`）。行き先が無い項目は `unmapped` に扱いを書く
- 検査（spec_check の Z5）: 原本が無い（ほかの設計の原本があるとき警告）・移行計画のデータを受け持つまとまりが無い・件数の見込み・ツールの 4 つの役割・検証・切り戻しの欠け・対応表の行き先も理由も無い行・移行ツールの設計の欠け・全体テスト計画に移行リハーサルの段が無い・移行ツールを通す結合テストのシナリオが無いは警告で、設計の承認（`--release spec`）ではエラー。知らない ID（移行計画・エンティティ・属性・まとまり・ルール・コード・ツール）と、ツールの役割が 4 つのどれでもないのはいつもエラー
- 移行計画のデータの行には `id: MP-NN` を書く（要件定義の migration-planner。無いと Z5）

## environments.yaml（環境の記録。`docs/00-project/`。2026-12-20 追記）

実装チームのデプロイのフェーズゲート（`tools/deploy_gate.py`）の材料。**書くのはインフラのチーム**（インフラのリポジトリの deploy-engineer が、反映と疎通の後にこのリポジトリへ PR を出す）。アプリのチームと AI は書き換えない。人が読む文書には出さない（render の対象外）。

```yaml
environments:
  - name: aws                         # デプロイのモードの名前（poc・aws）。local は記録が要らない
    label: AWS
    status: 反映済                  # 反映済 のときだけフェーズゲートを通す（未構築・構築中・止めた は止まる）
    env_id: ENV-02                    # インフラ設計の環境の ID（任意）
    url: "https://dev.example.jp"     # https。疎通は url + health
    health: /health
    region: ap-northeast-1
    applied_on: "2027-09-10"          # 反映した日
    iac_version: "infra/v3"           # インフラのリポジトリの版（タグかコミット）
    infra_run: "docs/runs/20270910-1030-aws.yaml"   # インフラのリポジトリの反映の記録
    github: {environment: production, vars: [AWS_DEPLOY_ROLE_ARN], secrets: []}   # Actions の deploy の job が要る値（中身は deploy_gate --ci が見る）
```

- 必須（無いとフェーズゲートが止める）: status が「反映済」・url（https）・applied_on・iac_version・infra_run。aws は project.yaml の `infra_repo` も要る


## 名前の決まり（業務用語の複合名詞。オーナー指摘 102、2026-12-20 追記）

機能・画面・帳票・バッチ・外部 IF の名前は、要件と同じく業務で使う用語の複合名詞で付ける（受注登録・出荷指示連携・受注一覧・倉庫出荷指示）。
「受注の登録」「出荷の指示の連携」のような「〜の〜」の言い換えや文にしない。要件から引き継ぐ名前は要件の名前に合わせ、要件の側が決まりに合っていなければ設計のリードから問合せの候補にする。
`summary`・`process` など説明の文は平易な書き方のまま。決まりの全文は req-docs の `schemas.md`「名前の決まり」。spec_check の T4（警告）が見る。

**処理・確認・状態の呼び名も業務の漢語にする**（2026-12-21 追記）: 「販売許可の確かめ」でなく販売許可確認、「与信比べ」でなく与信確認、状態は「請求した」でなく請求確定・請求済（「済み」でなく「済」）。
決定表の理由・状態の遷移・画面の区分の値・単体テストの期待値に、同じ語をそろえて書く。決まりの全文は req-docs の `schemas.md`「処理・確認・状態の呼び名」。spec_check の T4.状態（中）・T4.文（低）が見る。

## テストの点検（抜けと、実行できる書き方。2026-12-21 追記）

オーナー指摘（2026-12-21）「RFP からシステム要件にした内容は、設計チームでアプリケーションとしての設計をしているか・抜け漏れは無いか・詳細設計から実装できるかをよく考慮してほしい」「テストも同様だよ！」。
設計の側の点検は別の節。ここはテストの側で、要件と設計の部品が、どのテストで確かめられるかを部品の ID でつなぐ。

| 確かめる対象 | 総合テストの観点（T02） | 結合テストのシナリオ（T03） | 単体テストのケース（T04） |
|---|---|---|---|
| 機能（FN） | 観点の `req` が機能か、その機能要件の `br` の業務要件を指す | シナリオかパターンの `fn` | ケースの `fn`（単体テストの仕様を書き始めた後は要る） |
| 画面・API・バッチ（SC・API・BT） | — | `screens`・`apis`・`batches`（API は機能の `apis`、バッチは機能の重なりでも当たる） | 画面の項目の範囲は `from: SC-NN#項目` |
| 外部 IF（IF） | — | `interfaces`（無ければ D6） | — |
| 決定表・状態の遷移・API のエラー | — | — | `from`（数は U1） |
| 業務ルールのある業務要件（BR） | 観点の `req` | — | — |
| 業務の状態の移り（BP の transitions） | 観点の期待に移った先の状態 | パターンの期待に移った先の状態 | `from: EN-NNN#移る前->移った後` |

**観点の種類（`aspect`）**: 総合テストの観点・結合テストのパターン・単体テストのケースに書く。値は `正常`・`入力の誤り`・`境界値`・`排他の衝突`・`途中で止まったときの戻し`・`二重登録`・`権限`（ほかの語はエラー）。
単体テストの技法（`technique`）の `境界値`・`権限` は同じ観点の種類として数える。部品に要る観点の種類は設計から導く。

| 観点の種類 | 要る部品（導き方） |
|---|---|
| 入力の誤り | 必須の入力（機能の `input` か画面の項目の `required`）か入力の確かめ（画面の項目の `check`）のある機能 |
| 境界値 | 範囲（`min`・`max`）のある項目か、使う決定表の条件に大小の比べ（`<=`・`以上` など）のある機能 |
| 二重登録 | 画面か API から使い、CRUD で C のある機能・やり直し（`rerun`）の決めのあるバッチ |
| 排他の衝突 | CRUD で U か D のある機能・データの保護（`architecture.yaml` の `data_protection`）の topic が `排他` の行（どれかのテストに 1 つ。その行を `backend.protection` で引く機能にも要る）・方式の横断（`crosscutting`）に排他の決めがあるとき |
| 途中で止まったときの戻し | CRUD で 2 つ以上の表に書く機能・バッチか外部 IF を通る機能・失敗の扱い（`errors`）のあるバッチ・エラーか再送の決めのある外部 IF・方式の横断に異常時の戻しの決めがあるとき |
| 権限 | 画面か API から使い、機能要件の `roles` か画面の `roles` がある機能 |

機能のエラー（`errors` の `code`）は、パターンかケースの `error` にコードを書くか、期待にコードかメッセージを書けば確かめたことになる。

```yaml
# integration-tests.yaml のパターン（足した欄: aspect・error・precondition）
patterns:
  - {id: P2, name: マスタに無い商品, aspect: 入力の誤り, error: NO_MASTER, precondition: 架空の商品「ZZZ」はマスタに無い,
     steps: [商品 ZZZ で登録する], input: [商品 ZZZ], expected: [メッセージ「マスタに無いコードです」, 受注は 0 件のまま]}
  - {id: P3, name: 二度押し, aspect: 二重登録, steps: [登録を 2 回押す], input: [数量 1], expected: [受注は 1 件だけできる]}
  - {id: P4, name: 与信の残りと同額, aspect: 境界値, pending: INQ-143, precondition: "架空の医療機関「テスト病院 A」の与信の残り 300,000 円",
     steps: ["300,000 円の受注を登録する"], input: [受注の金額 300000], expected: [受注は確定（INQ-143 の回答待ち。推す案は税抜で比べる）]}
# シナリオに足した欄: apis・batches（通す API・バッチの ID）・pending（シナリオに書くと全部のパターンが回答待ち）
# specs/unit のケース（足した欄: aspect・error）
  - {id: UT-021, target: {module: MD-02, function: register}, fn: [FN-001], aspect: 排他の衝突,
     input: {版: 3, 画面の版: 2}, expected: "VERSION_CONFLICT を返し、受注は版 3 のまま"}
```

**実行できる書き方**: 前提のデータ（シナリオかパターンの `precondition`。架空のデータの名前・件数・値）・手順・入力の値・期待する結果（画面の表示・データの状態・外への送り）・合否の基準を具体の値で書く。
期待と合否の基準に「正しく・正常に・適切に・問題なく・想定どおり・仕様どおり・期待どおり・うまく・動作する」は書かない。データを書く機能を通るシナリオの期待には、どの表に何が何件・どの状態かを書く。外部 IF をまたぐシナリオの期待には、外へ送ったもの（ファイル・件数）を書く。単体テストには呼ぶ所（`target` の `module` と `function`）を書く。

- 検査（spec_check の TC。`tools/test_trace.py`。設計の原本 functions.yaml がある案件だけ）: TC1 確かめるテストの段の抜け・TC2 異常系と境界値の抜け（機能のエラー・方式の横断を含む）・TC3 実行できる書き方か。どれも警告で、設計の承認（`--release spec`）ではエラー。知らない観点の種類はいつもエラー（TC2）
- 期待値の確かさ（汎用版 0.4.3。試しの案件の独立レビュー R3-01・R3-03。どれも警告）:
  - TC4 回答待ちの印: 期待する結果（総合テストは合否の基準）に「回答待ち」「INQ-NNN の回答」「INQ-NNN の推す案」「回答で見直す」があるのに `pending` が無い / `pending` の問合せが一覧に無い・もう回答済か反映済 / 回答待ちのテストの一覧（問合せごと）。`pending` のテストは合否から外し、TC5・TC6 でも見ない
  - TC5 同じ決定表の規則を引く単体テストどうしで、期待する状態（その決定表の `then` に出る状態の名前と、エラーのコード）が重ならない。規則はケースの `from: RL-NN#Rn`。`from` が規則でないケースは、期待するエラーのコードの、機能の `errors` の `when` が、その機能の決定表の規則の `when` と語で重なれば（2 文字の組の半分以上）その規則を引くと見る（例: 画面の受注のマスタに無い商品は 422 で拒否 ／ 決定表は保留）
  - TC6 結合テストのパターンの `error` のコードが、シナリオの機能の `errors`・通る API の `x-error-codes`・バッチの `errors`・方式の横断（`crosscutting`）の共通のコードのどれにも無い / 異常系のパターンの名前がバッチの `errors` の `when` に当たるのに、そのバッチの `fn` の機能の `errors` に当たる `when` が無い（機能の設計から作ると結合テストで落ちる）
- 点検表: `templates/checklists/test-design.yaml`（TD.N.N。`check: 人` の項目は機械で見ない。書いた人とレビューが読む）
- 表を見る: `uv run python tools/test_trace.py`（部品ごとの表）・`--gaps`（足りない行だけ）・`--check`（TC1〜TC6）・`--pending`（回答待ちのテストの一覧）
- データの保護（`data_protection` の DP-NN）の topic と観点の種類: `排他` → 排他の衝突 / `途中で止まったとき`・`トランザクションの境界`・`バッチの再開` → 途中で止まったときの戻し / `二重登録の防止` → 二重登録。機能が `backend.protection`（と `backend.steps[].protection`）で引けば、その機能にも同じ観点が要る
- 受け持ち: 決めそのものが無いこと（データを変える機能にエラーが無い・排他の決めが無い）は設計の側の点検（D16・D21）が言う。TC2 は「設計に決めはあるのに、確かめるテストが無い」側だけを言う
- 設計の側の点検の表（`tools/design_trace.py`。要件 1 つにつき 1 行、列「設計の部品」に ID の並び）とは、部品の ID（FN・SC・API・BT・RP・IF・RL・EN・DP）でつなぐ。テストの表は部品 1 つにつき 1 行

## 運用保守とテスト結果の原本（`docs/03-operations/`・`docs/00-project/test-results.yaml`）

作る時期は、運用・保守設計書と運用手順書が総合テストの開始前に案・稼働の前に確定、操作マニュアルが教育の 1 週間前、引継ぎ一覧が稼働の前、テスト結果報告書が各段の完了の判定の前である。作るフェーズが来るまでは「無い」と言わない（`tools/doc_due.py`。フェーズ完了台帳の状態で、未着手は何も言わず、実施中は警告、承認待ちと承認済はエラー）。検査は `tools/ops_docs.py`（OM1〜OM6）と `tools/stage_report.py`（TR1〜TR6）で、spec_check からも回る。

- 作業の一覧の正は `operations.yaml` の `tasks`。手順書はその ID を指し、行うとき・行う人を写さない
- 監視の項目としきい値の設計はインフラ設計書（DOC-I02）、バッチの再実行はバッチ詳細設計書（DOC-D22）にある。ここは「知らせが来た後に誰が何をするか」を決める
- 切り替えの当日の手順は移行手順書（DOC-P06）。運用手順書には稼働の後にくり返す作業を書く

### operations.yaml（運用・保守設計書 DOC-O01。`docs/03-operations/`）

章は、全体（1）→ 運用（2〜6）→ 保守（7〜9）→ 見直し（10）の順に並べる。運用を別の会社が受け持つ案件は、この並びのまま運用と保守に分けられる。

```yaml
meta: {title: 運用・保守設計書, renders_to: [{doc: DOC-O01, part: "1"}, {doc: DOC-O01, part: "2"}, {doc: DOC-O01, part: "3"}, {doc: DOC-O01, part: "4"}, {doc: DOC-O01, part: "5"}, {doc: DOC-O01, part: "6"}, {doc: DOC-O01, part: "7"}, {doc: DOC-O01, part: "8"}, {doc: DOC-O01, part: "9"}, {doc: DOC-O01, part: "10"}]}
overview:                    # 1 章。運用と保守の全体
  text: 稼働の後に、誰が何を受け持つかを決める
  parties:                   # 受け持ち
    - {who: 発注元の情報システムの担当, operation: 問い合わせの一次の受付, maintenance: 変更の依頼と承認}
  excluded: [端末と社内の回線の保守]   # 対象外
calendar:                    # 2 章。サービスを使える時間
  - {what: 画面の利用, hours: 平日 8:00〜20:00, stop: 毎月第 1 日曜の計画停止}
org:                         # 3 章。体制と連絡先（連絡の手段は値でなく置き場所を書いてもよい）
  - {role: 運用の責任者, who: [SH-02], duty: 障害の重さと復旧の方針を決める, when: 平日の日中, means: 電話}
tasks:                       # 4 章（運用）と 8 章（保守）。作業の一覧
  - id: OW-01
    name: 夜間の取り込みの確認
    area: 運用               # 運用 / 保守
    kind: 定常               # 定常 / 非定常
    when: 毎営業日 8:00      # 行うとき・きっかけ
    who: [SH-18]
    procedure: 要            # 要 / 不要。客先と約束した作業か、誤ると業務に影響する作業なら要
    record: 運用の日誌       # 記録を残す所
    refs: [BT-01]            # 任意。関わるバッチ・機能・非機能要件
  - {id: OW-02, name: 部品の更新の適用, area: 保守, kind: 定常, when: 毎月, who: [SH-19], procedure: 不要, record: 変更管理台帳, refs: []}
alerts:                      # 5 章。監視の知らせが来た後の対応
  - {id: OA-01, what: 画面の応答の時間, threshold: 3 秒を超える状態が 5 分続く, notify: 運用の担当, first: 運用の担当, action: OP-02, escalate: 30 分で直らなければ運用の責任者}
incident:                    # 5 章。障害の連絡と復旧
  severity:                  # 重さごとの初動と復旧の目標
    - {level: 重大, definition: 受注の業務が止まる, first_report: 30 分, recover: 4 時間, report_to: 発注元の責任者}
  flow:
    - {step: 初動, who: 運用の担当, what: 影響の範囲を確かめて連絡する, within: 30 分}
service_levels:              # 6 章。値は非機能要件を指す（ここで決め直さない）
  - {nf: [NF-01], what: 稼働率, measure: 監視の記録から月ごとに出す, report: 月次の報告}
maintenance:                 # 7 章。保守の範囲と、契約不適合責任の範囲の作業との分担
  text: 保守の契約の範囲と、開発の契約で無償で直す範囲を分ける
  items:
    - {what: 設計書と違う動き, in_scope: 契約不適合責任, who: 開発側, condition: 引き渡しから 1 年以内に知らせたもの}
releases:                    # 9 章。変更とリリース
  - {step: 本番に入れる, who: 開発側, what: 承認の記録がある変更だけを入れる, judge: 運用の責任者}
review:                      # 10 章。報告と見直し
  - {what: 月次の報告, when: 毎月, items: [稼働率, 障害の件数, 残っている課題], to: 発注元の責任者}
```

### ops-procedures.yaml（運用手順書 DOC-O02。`docs/03-operations/`）

1 件が 1 つの作業の手順で、Excel では 1 シートになる。分かれ道を手順の中に書かず、期待値と違ったら `on_fail` で別の手順か連絡先へ渡す。実測値・結果・記録は原本に持たず、作業のたびに Excel の写しに書く。

```yaml
meta: {title: 運用手順書, renders_to: [{doc: DOC-O02, part: "1"}, {doc: DOC-O02, part: "2"}]}
items:
  - id: OP-01
    task: OW-01              # 運用・保守設計書の作業
    name: 夜間の取り込みの確認の手順
    before: [運用の利用者で画面に入れる]   # 事前条件（満たさなければ始めない）
    done: [取り込みの件数の差が 0]          # 完了条件（作業の目的を満たしたか）
    minutes: 10              # 目安の時間（分）
    caution: ""              # 任意。作業の全体の注意
    steps:
      - do: 取り込みの結果の画面を開く      # 操作（1 行に 1 つ）
        expect: 状態が「完了」と出る         # 期待値（目で見比べられる形）
        on_fail: OP-02                      # 失敗のときの対応（手順の ID か連絡先）
        danger: false                       # 取り返せない操作は true（【注意】と出る）
    rehearsed_on: ""         # 通しで確かめた日（運用テスト）
    rehearsed_by: ""
  - id: OP-02
    task: OW-01
    name: 取り込みをやり直す手順
    before: [運用の責任者の許可がある]
    done: [状態が「完了」と出る]
    steps:
      - {do: 取り込みのバッチをもう一度流す, expect: 状態が「完了」と出る, on_fail: 保守の窓口へ連絡する}
```

### user-manual.yaml（操作マニュアル DOC-O03。`docs/03-operations/`）

画面の順でなく、利用者の業務の順に書く。画面の項目の説明は画面詳細設計書（DOC-D23）から引けるので写さない。

```yaml
meta: {title: 操作マニュアル, renders_to: [{doc: DOC-O03, part: "1"}, {doc: DOC-O03, part: "2"}, {doc: DOC-O03, part: "3"}]}
intro:                       # この本の使い方。項目は足してよい
  - {what: 画面の入り方, text: 社内の入口の頁から「受注」を選ぶ}
  - {what: 問い合わせの窓口, text: 情報システムの担当（平日 9:00〜17:00）}
items:
  - id: UM-01
    name: 受注を登録する     # 利用者がしたいこと
    who: [営業の担当]
    process: [BP-01]         # 業務フロー
    screens: [SC-01]
    steps:
      - {do: 得意先を選ぶ, expect: 得意先の名前と与信の残りが出る, screen: SC-01, note: ""}
faq:
  - {question: 登録した受注を取り消したい, answer: 受注の照会の画面から取り消す, screens: [SC-02]}
not_covered:                 # 載せない画面と理由。画面一覧の画面は、items・faq・ここのどれかに出す（OM8）
  - {screen: SC-09, why: 運用の担当だけが使う。運用手順書にある}
```

### handover.yaml（引継ぎ一覧 DOC-O11。`docs/03-operations/`）

作る成果物の全件は目録から、残っている課題の全件は課題管理簿から出るので、`items` には文書でない物だけを書く。鍵・パスワード・利用者の番号は値を書かず、置き場所だけを書く（値らしい文字があると OM5 で止まり、Excel も作らない。値は画面にもログにも出さない）。

```yaml
meta: {title: 引継ぎ一覧, renders_to: [{doc: DOC-O11, part: "1"}, {doc: DOC-O11, part: "2"}]}
plan:
  from: [SH-18]              # 渡す側
  to: [SH-02]                # 受け取る側
  period: 2028-04-01〜2028-04-30
  how: 運用手順書を使い、受け取る側が操作して渡す側が横で確かめる   # 方法
  done: [受け取る側だけで定常の作業を 1 週行えた]                    # 完了の条件
items:
  - {id: HO-01, kind: ソースコード, name: アプリと基盤の定義の一式, place: 案件のリポジトリの版 v1.0}
  - {id: HO-02, kind: 鍵とアカウント, name: 本番の管理者のアカウント, place: 鍵の保管庫の「本番」の棚}
received:                    # 受け取りの記録（ref は文書・課題・items の ID）
  - {ref: HO-01, result: 受け取った, received_on: 2028-04-10, by: [SH-02], understood: 手元で作り直して動いた, note: ""}
finished_on: ""              # 引継ぎを終えた日。書くと全件の受け取りの記録と理解度の確認が要る（OM6）
```

### test-results.yaml（テスト結果報告書 DOC-T21。`docs/00-project/`）

`tools/stage_report.py init` が全体テスト計画の段と終了基準から下書きを起こす。終了基準の文は全体テスト計画、実施と合格の数は実行の記録（`collect` が `test-counts.yaml` に書く）から出すので、ここに写さない。不具合の件数は、案件で 1 つに決めた台帳から数える。客先の課題管理のツールで持つ案件は `defect_source: 外部の台帳` にし、`external_defects` の 4 つの欄をすべて書く（欠けると合格にできない）。ツールの名前は PJ 開始前の取り決め（`docs/00-project/kickoff.yaml` の `tools.pm.name`）に書く。

```yaml
meta: {title: テスト結果報告書, renders_to: [{doc: DOC-T21, part: "1"}, {doc: DOC-T21, part: "2"}, {doc: DOC-T21, part: "3"}, {doc: DOC-T21, part: "4"}, {doc: DOC-T21, part: "5"}, {doc: DOC-T21, part: "6"}]}
defect_source: 外部の台帳    # こちらの台帳 / 外部の台帳。1 つの案件で混ぜない
stages:
  - level: 総合テスト        # 全体テスト計画の段の名前
    verdict: 条件付き合格    # 合格 / 条件付き合格 / 不合格。空なら未判定
    judged_on: 2028-03-10
    judged_by: [SH-02]
    summary: 性能の 1 件を残して終える
    exit:                    # num は全体テスト計画の終了基準の順番（1 始まり）
      - {num: 1, result: 満たす, evidence: 総合テスト仕様書の結果の列}
      - {num: 2, result: 満たさない, evidence: 性能の測定の記録, reason: 本番の環境で測り直す, accepted_by: [SH-02], accepted_on: 2028-03-10}
    counts: {planned: 120, done: 120, ok: 119, place: 総合テスト仕様書の結果の列, counted_on: 2028-03-09, counted_by: [SH-18]}   # 実行の記録が無い段だけ
    external_defects:
      place: 課題管理の「総合テスト」の一覧
      counted_on: 2028-03-09
      counted_by: [SH-18]
      counts:
        - {severity: 重大, total: 2, open: 0}
        - {severity: 軽微, total: 9, open: 1}
    remaining:               # 残る不具合 1 件ごと（まとめるときは count）
      - {defect: "No.31", count: 1, impact: 印刷の余白がずれる, workaround: 画面で確かめる, accepted_by: [SH-02], accepted_on: 2028-03-10}
    zero_check: ""           # 不具合が 0 件のとき、テストが届いていない疑いをどう確かめたか
    deviations: [{what: 期間, plan: 2 週, actual: 3 週, why: 環境の準備が遅れた}]   # 計画との差
    blockers: [{what: 外部の環境が使えない, workaround: 代わりの応答で確かめた}]     # 妨げ
    lessons: [外部の環境は 1 か月前に予約する]
```
