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
| `docs/02-design/06-tests/integration-tests.yaml` | 内部結合テストのシナリオ・パターン・期待値（アプリの中で完結する結合） | `IT-NN` | test-designer | DOC-T03 1 |
| `docs/02-design/06-tests/external-tests.yaml` | 外部結合テストの相手と環境・シナリオ・パターン・期待値（外のシステムとの連携） | `XT-NN` | test-designer | DOC-T08 2 |
| `docs/02-design/06-tests/system-tests.yaml` | 総合テストのシナリオ・手順・期待値（業務フローを通しで） | `ST-NN` | test-designer | DOC-T10 1 |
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

基本設計の成果物は「業務ごとの基本設計書（Excel・1 業務 1 ファイル）」「一覧（HTML と Excel）」「方式設計書」「内部結合テスト仕様書」「外部結合テスト仕様書」「総合テスト仕様書」。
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
| 基本設計 | 内部結合テスト仕様書 DOC-T03 | integration-tests・受け入れのシナリオ・画面・業務フロー | シナリオ一覧・パターンと期待値（結果・確認日・確認者の列）・受け入れのシナリオとの対応・機能のつながりとの対応 |
| 基本設計 | 外部結合テスト仕様書 DOC-T08 | external-tests・外部 IF 一覧・受け入れのシナリオ | 相手と環境・シナリオ一覧・パターンと期待値（結果・確認日・確認者・相手の確認者の列）・外部 IF との対応 |
| 基本設計 | 総合テスト仕様書 DOC-T10 | system-tests・業務フロー・総合テストの観点表 | シナリオ一覧・手順と期待値（結果・確認日・確認者の列）・業務フローと観点との対応 |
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

## テストの段（内部結合・外部結合・総合。2026-12-25）

オーナー（2026-12-25）「内部と外部結合の分けは必須だね … 内部結合：アプリ内部で完結する結合テスト　外部結合：アプリの外のシステムと連携するテストがメインだね　総合は業務シナリオに近い形で全体通すテスト」。
段は、JSTQB FL シラバス v4.0 の 2.2.1（p.29-30）がテストレベルを区別する 5 つの属性（テスト対象・テスト目的・テストベース・欠陥と故障・アプローチと責務）で分ける。
JSTQB の呼び名では、内部結合がコンポーネント統合テスト、外部結合がシステム統合テスト（「テスト対象システムと他のシステム、外部サービスとのインターフェース」「できれば運用環境に近い適切なテスト環境」）、総合がシステムテスト（「エンドツーエンドのタスクに対する機能テストや品質特性に対する非機能テスト」）である。方法の台帳は MT-TS-15。

| 属性 | 内部結合（IT・DOC-T03） | 外部結合（XT・DOC-T08） | 総合（ST・DOC-T10） |
|---|---|---|---|
| テスト対象 | アプリの中のつなぎ: 画面 → API → DB、機能と機能、バッチと表 | 外部 IF 1 本ごとの、新しいシステムと相手のシステムのつなぎ | 業務フロー 1 本ごとの、業務の流れの全体（受注から請求のように業務をまたぐ） |
| テスト目的 | 部品どうしの受け渡し（引数・表の状態・画面の遷移）が設計どおりか | 相手の形式・文字コード・件数・相手の異常・再送・二重の受け取りで、相手と食い違わないか | 業務の担当が業務の手順どおりに使って、業務の終わり（outcomes）に行き着くか。非機能（応答の時間・同時の利用）も見る |
| テストベース | 画面一覧の遷移（`next`）・業務フローの機能の受け渡し・CRUD・API 一覧・方式設計 | 外部 IF 一覧・IF 詳細設計書（`format`・`method`・`errors`・`retry`・`direction`）と相手の連携の仕様書 | 業務要件の業務フロー（`flow`・`outcomes`）と総合テストの観点表（DOC-T02） |
| 欠陥と故障の例 | 受け渡しの項目の取り違え・状態の更新の漏れ・画面の遷移の切れ | 桁・区切り・文字化け・件数の上限超え・再送で 2 重に取り込む・相手の停止で止まったまま | 業務の途中で先に進めない・業務をまたぐと金額や状態が合わない・ピークの件数で遅い |
| アプローチと責務 | 開発側。外の相手は模擬（スタブ。`EXTERNAL_IF_MODE=stub`）。自動のテスト（`tests/steps`・`tests/e2e`）で変更ごとに回す | 開発側と相手の持ち主。相手の検証環境（無いときだけ理由つきの模擬）でつなぐ日を相手と決めて回す（`tests/external`・`EXTERNAL_IF_MODE=partner`）。相手の環境の前は、原本から作る相手の模擬で先に回す（`EXTERNAL_IF_MODE=mock`。下の「相手の模擬」） | 開発側のテストの担当（独立したチームが望ましい）と業務の担当。本番に近い環境・データで、業務の手順どおりに通す。手で回す分は成績書（Excel）に記入する |

### 段ごとのシナリオの導き方（設計の原本の行 → 要るシナリオ。`tools/level_cover.py` が数える）

| 段 | 設計の原本の行 | 要るシナリオ | 確かめたことになる書き方 | 検査 |
|---|---|---|---|---|
| 内部結合 | 画面の遷移（`screens.yaml` の `next`）1 本 | 1 本以上 | 遷移の元と先の画面を `screens` に持つ IT | LV1 |
| 内部結合 | 業務フローの機能の受け渡し（`flow` で、機能のある手順から次の機能のある手順へ。判断・人の手順・帳票の手順は飛び越える）1 本 | 1 本以上 | 両方の機能を `fn` に持つ IT | LV1 |
| 外部結合 | 外部 IF（`interfaces.yaml`）1 本 | 1 本以上 | その IF を `interfaces` に持つ XT | LV2 |
| 外部結合 | 外部 IF の観点（下の表）1 つ | パターン 1 つ以上 | その XT のパターンの `aspect` | LV2 |
| 外部結合 | 外部 IF の相手 1 つ | 相手と環境の行 1 つ | `partners` の `environment`・`window`・`schedule`・`data`・`ready` | LV2 |
| 総合 | 業務フロー（`processes`。機能を使う手順のあるもの）1 本 | 1 本以上 | その業務を `processes` に持つ ST | LV3 |
| 総合 | 業務フローの終わり（`outcomes`）1 つ | パターン 1 つ以上 | パターンの `outcomes` に `BP-NN#OC-N` | LV3 |
| 総合 | 総合テストの観点（`test-plan.yaml` の `system_test.viewpoints` の `label`）1 つ | 1 本以上 | ST の `viewpoints` に観点の名前 | LV3 |

外部結合の観点（XT のパターンの `aspect`。IF の設計から要るものを導く。ほかの語はエラー）:

| 観点 | 要る IF（導き方） | パターンの例 |
|---|---|---|
| 正常 | どの IF にも | 1 回分（1 時間分・1 日分）を送り、相手の取り込みの件数と合う |
| 形式 | どの IF にも | 項目・桁・区切り・見出しの行が相手の連携の仕様書と合う。必須の項目が欠けた行の扱い |
| 文字コード | ファイルで受け渡す IF（`method`・`format` に CSV・ファイル・固定長・EDI・SFTP など）か、文字コードの決めのある IF | 外字・半角カナ・機種依存の文字・改行の符号 |
| 件数 | ファイルで受け渡す IF か、件数の見込み（「1 日 1,100 件」）のある IF | 0 件・最大の件数（ピーク）・最大を超える件数 |
| 相手の異常 | `errors` のある IF | つながらない・相手が拒む・時間切れ・置き場が満杯 |
| 再送 | `retry` のある IF | 決めた回数と間隔で送り直し、止めた後に知らせる。送り直しで相手に重ならない |
| 二重 | 受ける IF（`direction` が受ける） | 同じファイル・同じ電文を 2 度受けても 2 度取り込まない |
| 順序・時刻 | （導かない。書いてよい） | 届く順の入れ替わり・締めの時刻・営業日の境 |

### 段のタグ（Gherkin）と、どこで回すか

- 受け入れのシナリオ（`specs/features/`）に段のタグを 1 つだけ付ける: `@外部結合`・`@総合`。タグの無いシナリオは内部結合（`@内部結合` と書いてもよい）。2 つ付けるのはエラー（LV4）
- 仕様の `scenarios` に書いたシナリオのタグは、仕様の段と合わせる（IT はタグなしか `@内部結合`・XT は `@外部結合`・ST は `@総合`。食い違いはエラー。LV4）。`@外部結合`・`@総合` のシナリオは、その段の仕様のどれかの `scenarios` に書く（無ければ警告）
- ステップ定義の置き場: 内部結合は `tests/steps/<feature>/`（画面を通すものは `tests/e2e/`）、外部結合は `tests/external/<feature>/`（本物の相手は `EXTERNAL_IF_MODE=partner`、相手の模擬は `EXTERNAL_IF_MODE=mock` で回す。ほかは理由つきで飛ぶ。契約のテスト U4 の範囲の外）、総合を自動にするときは `tests/e2e/`
- 回す: `uv run pytest -m 内部結合`・`-m "not 外部結合"` のように目印で選べる（`pyproject.toml` の markers）

### 相手の模擬（相手とつなぐ前に外部結合を回す。2026-12-25）

相手の検証環境が出るまで（試しの案件のように相手とつなげない案件も）、外部結合のシナリオを相手の模擬で回す。模擬は外部 IF の原本（`interfaces.yaml`。外部 IF 一覧 DOC-D15・IF 詳細設計書 DOC-D25）から道具で作り、手で直さない。方法の台帳は MT-TS-16。

```bash
uv run python tools/partner_mock.py plan     # IF ごとの模擬の種類と、観点ごとの起こし方（書かない）
uv run python tools/partner_mock.py write    # tests/external/mocks/ に compose.yaml・WireMock の対応・見本のファイル・README を書く
docker compose -f tests/external/mocks/compose.yaml up -d
EXTERNAL_IF_MODE=mock uv run pytest tests/external   # 模擬の相手で回す（本物の相手は EXTERNAL_IF_MODE=partner）
```

| 外部 IF の方式 | 模擬（Docker。版は固定） | 観点の起こし方 |
|---|---|---|
| ファイルで受け渡す（CSV・固定長・EDI・SFTP など） | SFTP の置き場（atmoz/sftp） | 受ける IF: 置き場に見本（正常・形の誤り・決めた文字コードで読めない崩れ・0 件・上限を超える件数・同じ中身の 2 つ）を置く。送る IF: 置かれたファイルを取り出して形・文字コード・件数を確かめる |
| こちらから呼ぶ API | WireMock の対応 | 要求の頭 `X-Mock-Case` で 正常 200・形の誤り 400・接続断・時間切れ・決めた回数だけ 503 の後に 200・外字の応答 を返す |
| 相手から呼ばれる API | 要求の見本（JSON） | 相手の代わりに正常・形の誤り・二重・外字の要求を送る |
| どれも | 間に挟む代理（Toxiproxy） | IF ごとの口に latency（遅延）・timeout（応答なし）・reset_peer（切断）を足し、外して戻す |

使う道具（2026-12-25 に GitHub・Docker Hub・ghcr.io で確かめた。像は版と digest で固定する。`tools/partner_mock.py` の `IMAGES`・`TOOLS`）:

| 道具 | ライセンス | 最後の更新 | 既定にするか |
|---|---|---|---|
| WireMock 3.13.3 | Apache-2.0 | 2026-12-15 に 3.13.3 を公開。リポジトリの最後の commit は 2026-12-23 | する（API の相手） |
| Toxiproxy 2.13.0 | MIT | 2026-10-14 に 2.13.0 を公開。最後の commit は 2026-12-17 | する（遅延と切断） |
| atmoz/sftp | MIT | 2026-12-09（Debian trixie に上げた）。その前の commit は 2024-09-14 で、2 年あまり止まっていた。版の名前を出さないので digest で固定する | する（ファイルの相手）。また 1 年を超えて止まれば SFTPGo に替える |
| SFTPGo（drakkan/sftpgo）v2.8.0 | AGPL-3.0 | 2026-12-08 に v2.8.0 を公開。最後の commit は 2026-12-24 | しない（代わりの候補）。更新は最も多いが、ライセンスが AGPL-3.0 で、改変して配るときの決まりが重い（像をそのまま使う分の扱いは未確認）。設定も atmoz/sftp の 1 行より重い |
| linuxserver/openssh-server | GPL-3.0 | 2026-12-20 に公開 | しない。毎週作り直されるが、SFTP の置き場の作り（利用者の家が /config）が atmoz/sftp と違い、見本の置き方を作り直すことになる |
| Prism v5.16.0 | Apache-2.0 | 2026-07-17 に v5.16.0 を公開。最後の commit は 2026-12-21 | しない（下の理由） |
| Pact（pact-js v17.1.6） | 未確認（GitHub の表示は NOASSERTION） | 2026-12-22 に v17.1.6 を公開 | しない（下の理由） |

選んだ理由（出典は台帳 MT-TS-16）: WireMock は遅延と接続の異常を JSON で決められ、Docker で動く。Toxiproxy は相手の種類（SFTP・HTTP）によらず遅延と切断を足せる。atmoz/sftp は 1 行で置き場を立てられる。Prism（OpenAPI の定義から模擬を作る）は、相手が OpenAPI を出すときの API の模擬の代わりにする（遅延と接続断の機能は未確認）。Pact（契約のテスト）は、相手のチームも Pact を使うときに限る（公式の文書は、相手が使わない API・公開の API には向かないとする）。外部結合の相手は別の会社のシステムなので既定にしない。

回した記録: 外部結合のパターンに `ran: [{with: 模擬|本物, on: 日付, result: 合格|不合格}]` を足す。本物の相手では回さないと決めたパターンは `mock_only` に理由を書く。`tools/level_cover.py --counts` と外部結合テスト成績書（パターンの表の「回した相手」・外部 IF との対応の「本物でまだ」）が、本物で済んだ・模擬で済んだ（本物でまだ）・模擬だけと決めた・本物でまだ の数を出す。語の誤りはエラー、`mock_only` の空は警告、回し始めたら本物でまだの数を情報で出す（LV2）。

模擬で確かめられること・確かめられないこと:

| | 中身 | 確かめ方 |
|---|---|---|
| 確かめられる | こちらの作りの正常の流れ（作る・置く・取る・取り込む） | 模擬で、毎回同じ見本で回す |
| 確かめられる | 形の誤り・文字コードの崩れ・0 件・上限を超える件数・二重の扱い | 本物の相手では作りにくい誤りの見本を、模擬で何度でも置く |
| 確かめられる | 相手の異常（つながらない・切れる・時間切れ・置けない）と再送 | Toxiproxy と WireMock で、決めた回数・時間だけ起こす |
| 確かめられない | 相手の実際の振る舞い（項目の解釈・コードの置き換え・相手の業務の判断） | 模擬は IF の設計から作るので、設計の誤りや相手の仕様書との食い違いは模擬でも同じに誤る。本物の相手で回す |
| 確かめられない | 相手の性能（応答の時間・処理できる件数・混む時間帯） | 模擬の遅延は決めた値を返すだけ。本物の相手か、相手が出す値で確かめる |
| 確かめられない | 認証と鍵の運用（鍵の発行・期限・入れ替え・接続元の許可） | 模擬は固定の鍵とパスワード。運用は相手と手順を合わせて確かめる |
| 確かめられない | 相手の環境の設定（置き場の権限・ファイルの消し方・文字コードの設定） | 本物の置き場の設定は、相手とつなぐ日に確かめる |
| 確かめられない | 相手の止まり方と戻り方（計画の停止・障害の後の再開） | 相手の停止の連絡と再開の手順は、運用の取り決めで確かめる |

### 外す（理由つき）

各原本の先頭の `not_needed` に、外す行の対象と理由を書く。理由の無い行は外さない（警告）。外した行は検査の情報と表に「外した（理由）」で出る。

```yaml
not_needed:
  - {target: "SC-14→SC-03", reason: メニューからの遷移で、受け渡す値が無い（画面の単体の試験で見る）}
  - {target: "IF-08#件数", reason: 銀行の入金の明細は 1 日 1 ファイル 50 件までと相手の仕様書で決まり、上限の試しは相手が出せない（DC-201）}
  - {target: BP-08, reason: 移行・切替は移行リハーサル（全体テスト計画の段）で通す}
```

`target` の書き方: 内部結合は `SC-NN→SC-NN`・`BP-NN: FN-NNN→FN-NNN`、外部結合は `IF-NN`（観点だけは `IF-NN#観点`）、総合は `BP-NN`・`BP-NN#OC-N`・`観点「名前」`。`uv run python tools/level_cover.py --gaps` の ID の列をそのまま写す。

## integration-tests.yaml（内部結合テスト。基本設計で決める）

内部結合は、アプリの中で完結する結合（画面 → API → DB、機能と機能、バッチと表）を確かめる。`interfaces` に書いた外部 IF は、内部結合では模擬（スタブ）に置き換えて通す（相手とつなぐのは外部結合）。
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

## external-tests.yaml（外部結合テスト。基本設計で決める）

外部 IF 1 本ごとに 1 本以上のシナリオ。相手と環境（`partners`。外部結合テスト仕様書の 1 章）を IF ごとに先に決める（相手の準備とつなぐ日程が要るので、基本設計の内に相手と合意する）。
`environment` は `相手の検証環境`・`本番の相手`・`模擬` のどれか。`模擬` は相手が環境を出せないときだけで、`reason` が要る（相手の連携の仕様書の写しで作る）。

```yaml
meta: {title: 外部結合テスト, renders_to: [{doc: DOC-T08, part: "1"}, {doc: DOC-T08, part: "2"}, {doc: DOC-T08, part: "3"}]}
partners:
  - interface: IF-01
    environment: 相手の検証環境          # 相手の検証環境 / 本番の相手 / 模擬（reason が要る）
    window: 発注元の物流部（SH-12）       # 相手の窓口
    schedule: 2027-09 第 2 週（相手と合意。DC-210）   # つなぐ日程
    data: 架空の出荷指示 1,100 行と、相手の検証環境の架空の商品 20 件   # 相手と合わせるテストのデータ
    ready: 連携の口の仕様書の受領（2027-04-30）と、相手の検証環境の口と鍵の発行   # 相手の準備（入る条件）
items:
  - id: XT-01
    name: 倉庫出荷指示の送信（倉庫管理システム）
    interfaces: [IF-01]
    fn: [FN-012, FN-013]
    precondition: 架空の確定した受注 3 件（明細 5 行）
    scenarios: [確定した受注の出荷指示を毎時 0 分に作って倉庫管理システムへ送る]   # @外部結合 のシナリオ
    patterns:
      - {id: P1, name: 1 時間分を送る, aspect: 正常, steps: [毎時 0 分の送信を待つ], expected: [相手の取り込みの記録が 5 行, 出荷指示が送信済],
         ran: [{with: 模擬, on: 2027-08-02, result: 合格}]}   # 回した相手（模擬・本物）と結果。本物の相手でまだなら --counts の「本物でまだ」に数える
      - {id: P2, name: 外字の納品先, aspect: 文字コード, input: [納品先「髙橋医院」], expected: [相手の画面で「髙橋医院」と読める],
         mock_only: 相手の検証環境に外字の納品先を作れない（相手の文字の対応表の写しで確かめる）}   # 本物の相手では回さないと決めた理由
      - {id: P3, name: 置き場が満杯, aspect: 相手の異常, steps: [相手の置き場を満杯にする], expected: [送信回数が 1 増え、5 分後に送り直す]}
      - {id: P4, name: 3 回とも失敗, aspect: 再送, expected: [出荷指示が送信エラー, 情報システム部へメール 1 通]}
```

## system-tests.yaml（総合テスト。基本設計で決める）

業務フロー 1 本ごとに 1 本以上のシナリオ。業務の担当の役割で、業務の手順どおりに通す。1 本のシナリオは業務をまたいでよい（受注 → 出荷 → 締め → 請求 → 入金）。
パターンは業務の終わり（`outcomes`）ごとに 1 つ以上置き、手順（`steps`）は業務フローの手順（`flow` の `BP-NN-SNN`）を指す。総合テストの観点表（DOC-T02）の観点は、`viewpoints` に観点の名前（`label`）を書いてつなぐ。

```yaml
meta: {title: 総合テスト, renders_to: [{doc: DOC-T10, part: "1"}, {doc: DOC-T10, part: "2"}]}
items:
  - id: ST-01
    name: 電話の注文から入金の消込まで（月末の締め）
    processes: [BP-01, BP-02, BP-05]
    viewpoints: [入力の誤りを登録の前に止める, 同時の更新]
    roles: [SH-02, SH-19]                 # 演じる業務の担当
    environment: 総合テストの環境（本番と同じ構成。外部 IF は相手の検証環境）
    data: 架空の医療機関 3 件・商品 20 件・前月の受注 300 件
    scenarios: [受注から入金の消込まで通す]   # @総合 のシナリオ（自動にするとき）
    patterns:
      - id: P1
        name: 与信の内の注文が入金まで進む
        outcomes: [BP-01#OC-1, BP-05#OC-1]
        steps:
          - {flow: BP-01-S04, who: SH-02, step: 電話の注文を受注登録の画面で登録する, expected: [受注が確定（受注ヘッダ 1 件・明細 2 行）]}
          - {flow: BP-05-S03, who: SH-04, step: 月末に締める, expected: ["請求書 1 通。金額は受注の合計と同じ 12,100 円"]}
      - id: P2
        name: 与信を超えた注文を断る
        outcomes: [BP-01#OC-2]
        steps:
          - {flow: BP-01-S12, who: SH-19, step: 与信超過の保留を承認しない, expected: [受注が取消。出荷指示は 0 件]}
```

### 段ごとの仕様書の章と列（人が読む形。`tools/design_books.py` の view）

| 文書 | 章 | 列 |
|---|---|---|
| 内部結合テスト仕様書 DOC-T03 | 1 シナリオ一覧（`it_scenarios`） | No.・シナリオ・種類（画面・API・移行）・またぐ機能・画面・模擬にする外部 IF・パターンの数・ID |
| | 2 パターンと期待値（`it_patterns`） | シナリオ・パターン・観点・前提・手順・入力・期待値。Excel は 結果・確認日・確認者 |
| | 3 受け入れのシナリオとの対応（`it_gherkin`） | 受け入れのシナリオ・種類・関わる機能・確かめる内部結合テスト（段のタグが内部結合のものだけ） |
| | 4 機能のつながりとの対応（`it_links`） | 区分（画面の遷移・業務フローの機能の受け渡し）・つながり・ID・確かめるシナリオ（無ければ「足す候補」、外したものは理由） |
| 外部結合テスト仕様書 DOC-T08 | 1 相手と環境（`xt_partners`） | 外部 IF・相手のシステム・向き・受け渡しの方式・環境・相手の窓口・つなぐ日程・テストのデータ・相手の準備 |
| | 2 シナリオ一覧（`xt_scenarios`） | No.・シナリオ・通す外部 IF・関わる機能・パターンの数・ID |
| | 3 パターンと期待値（`xt_patterns`） | シナリオ・パターン・観点・前提・手順・入力・期待値。Excel は 結果・確認日・確認者・相手の確認者 |
| | 4 外部 IF との対応（`xt_cover`） | 外部 IF・要る観点・確かめるパターン・足りない観点（外したものは理由） |
| 総合テスト仕様書 DOC-T10 | 1 シナリオ一覧（`st_scenarios`） | No.・シナリオ・通す業務フロー・演じる担当・環境・総合テストの観点・パターンの数・ID |
| | 2 手順と期待値（`st_steps`） | シナリオ・パターン・行き着く終わり・No.・業務の手順（業務フローの手順の ID）・担当・操作・期待値。Excel は 結果・確認日・確認者 |
| | 3 業務フローと観点との対応（`st_cover`） | 区分（業務フロー・業務フローの終わり・総合テストの観点）・対象・確かめるシナリオ（無ければ「足す候補」、外したものは理由） |

- 検査（spec_check の LV。`tools/level_cover.py`。設計の原本 functions.yaml がある案件だけ）: LV1 内部結合・LV2 外部結合（知らない観点・知らない IF・期待値の無いパターンはいつもエラー）・LV3 総合（知らない業務フロー・手順・終わりはいつもエラー）・LV4 段のタグ。どれも警告で、設計の承認（`--release spec`）ではエラー
- 表を見る: `uv run python tools/level_cover.py`（段ごとの表）・`--gaps`（足りない行だけ。ID つき）・`--counts`（段ごとの数）・`--check`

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
