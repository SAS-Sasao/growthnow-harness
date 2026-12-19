# 要件定義書一式の YAML の形

例は架空の販売管理（受注・与信）のもの。形を示すだけで、この案件の要件ではない。

置き場所は `docs/01-requirements/` の下の工程ごとのディレクトリ（下の表。`docs/documents.yaml` の `layout` が原本）。1 ファイル 1 文書。
どのファイルも先頭に `meta`（どの文書の元か）を置き、`items:` の下に 1 行 1 件で並べ、各行に `id` を持たせる。
ID は他の文書から外部キーとして引かれるので、**一度付けた ID は変えない・使い回さない**（消すときは `status: 削除` にする）。
`tools/spec_check.py` がこの形を前提に検査する。

| 置き場所 | ファイル | 文書 | ID | 書く担当 | 元になる文書（meta.renders_to の既定） |
|---|---|---|---|---|---|
| `00-input/` | `rfp-items.yaml` | RFP 項目一覧 | `RFP-NNN` | req-elicitor | DOC-TRACE 1 |
| `00-input/` | `intake.yaml` | 入力の整理表 | `IN-NNN` | req-elicitor | DOC-TRACE 2 |
| `01-requests/` | `requests.yaml` | 要望一覧 | `RQ-NNN` | req-elicitor | DOC-TRACE 3・DOC-REQ-BIZ 4 |
| `01-requests/` | `scope.yaml` | スコープ定義・未決の一覧 | `Q-NN` | scope-analyst | DOC-REQ-BIZ 1・DOC-REQ-SYS 1 |
| `02-business/` | `stakeholders.yaml` | ステークホルダー一覧・会議体 | `SH-NN` | stakeholder-analyst | DOC-REQ-BIZ 2 |
| `02-business/` | `business-requirements.yaml` | 業務要件・業務フロー | `BR-NNN`・`BP-NN` | biz-analyst | DOC-REQ-BIZ 3 |
| `03-system/` | `functional-requirements.yaml` | 機能要件 | `FN-NNN` | fr-analyst | DOC-REQ-SYS 2 |
| `03-system/` | `nonfunctional-requirements.yaml` | 非機能要件 | `NF-NN` | nfr-analyst | DOC-REQ-SYS 3 |
| `03-system/` | `architecture.yaml` | アーキテクチャ全体図・構成の案 | `AR-NN` | system-architect | DOC-REQ-SYS 4 |
| `03-system/` | `tech-stack.yaml` | 技術スタックの**案** | `TS-NN` | system-architect | DOC-REQ-SYS 5 |
| `04-plan/` | `plan.yaml` | PJ 計画書・WBS | WBS 番号 | pm-planner（scope-analyst は読むだけ） | DOC-PLAN 1 |
| `04-plan/` | `risks.yaml` | 課題・リスク管理表 | `IS-NN`・`RK-NN` | risk-manager | DOC-PLAN 2 |
| `04-plan/` | `estimate.yaml` | 見積もり | `ES-NN` | estimator | DOC-PLAN 3 |
| `shared/` | `inquiries.yaml` | 問合せ一覧 | `INQ-NNN` | リード（候補は全員） | DOC-INQ 1・DOC-REQ-BIZ 6・DOC-REQ-SYS 7 |
| `shared/` | `glossary.yaml` | 用語集 | `TM-NNN` | 人が確定（候補は req-elicitor） | DOC-GLOSSARY 1・DOC-REQ-BIZ 5・DOC-REQ-SYS 6 |
| `docs/00-project/` | `decisions.yaml` | 決定の記録 | `DC-NNN` | リード（人が決めたことを写す） | DOC-DEC 1・DOC-REQ-BIZ 7 |

公的な様式（`templates/public/`）や発注元の様式（`docs/templates/`）に流し込む文書（`form` のある文書。要件定義書の標準テンプレート・PJ 計画書・WBS・課題管理簿・リスク管理簿・非機能要求グレード）は、`meta.renders_to` ではなく目録の `expects` で原本を選ぶ。原本の側で何かを書き足す必要は無い（非機能要件の `grade` だけは任意で書く）。

## meta（どの文書の元か）

```yaml
meta:
  title: 非機能要件
  renders_to:                         # docs/documents.yaml の文書 ID と章。複数の文書にまたがってよい
    - {doc: DOC-REQ-SYS, part: "3"}
  used_by: [system-architect, 設計チーム]   # 次に読む担当
items:
  - ...
```

- `meta` が無い・`renders_to` が空・目録に無い文書や章を指す → spec-check の M1・M2（警告。`--release req` のときはエラー）
- 置き場所が目録と違う → M3（警告）
- `tools/render.py` が `renders_to` に従って文書の章に流し込む。人が読む形を直したいときは原本の YAML を直す

## 共通

- `source`: 出典。`{file: samples/rfp/medical-sales-rfp.md, loc: "§3.2"}` のように、元の場所を指す。会議・チャットなら `{system: Teams, ref: "...", at: "2026-12-19"}`
- 人は**記号か役割**で書く（`SH-02`・「営業」）。名前・メールアドレスは書かない
- 決まっていない値は空にせず `TBD` と書き、`inquiry: INQ-NNN` か `question: Q-NN` を添える
- 人が決めて変えた行には `decided_by: [DC-NNN]` を付け、決定の記録（`docs/00-project/decisions.yaml`）を指す
- **ID を指す項目は常にリストで書く**（`inquiry: [INQ-003]`・`question: [Q-02]`・`blocks: [FN-001]`。1 つでもリスト）。`tools/inquiries.py link` と検査が同じ形で読むため
- **RFP・議事録の言葉を写すときは「」で囲む**（例: `change: RFP の「迅速に出荷する」を、15 時までの受注は当日出荷にする`）。「」の中は曖昧な言葉の検査（A2）と用語の検査（T1）の対象外になる。写しを地の文に混ぜない
- 一時のファイル（検査の結果の控え・逆引きのスクリプトなど）は `.claude/state/tmp/` に置く（Git に入らない）。`/tmp` や `out/` に置かない

### 問合せの候補（担当が書く。`shared/candidates/`）

担当は `shared/inquiries.yaml` を書かない。候補を自分のファイルに書き、番号（`INQ-NNN`）はリードが振る。

```yaml
# docs/01-requirements/shared/candidates/fr-analyst.yaml（担当ごとに 1 本。形は inquiries.yaml の items と同じ）
items:
  - id: C-FR-01                      # C-{担当の略}-NN。略は担当の定義に書いてある
    source: [RFP-007]
    kind: 粒度の不足
    question: 与信の限度を超えた受注は、保留にしますか、登録を拒否しますか？
    proposal: 保留にし、与信の担当が承認したら確定する
    blocks: [FN-002]
    stage: 要件                      # 要件（要件のタグを止める）/ 設計（設計のタグを止める）/ 見積もり
```

- 担当は自分の文書から候補を `inquiry: [C-FR-01]` と指してよい
- リードは段の終わりに `uv run python tools/inquiries.py merge`（番号を振って問合せ一覧に足し、`C-` の参照を `INQ-` に置き換え、候補のファイルを消す）→ `uv run python tools/inquiries.py link`（問合せ・未決の `blocks` と、行の `inquiry`・`question` を両方向にそろえる）の順に回す
- 検査の B1 は、両方向がそろっていない対応を警告する

## intake.yaml（入力の整理表）

RFP 以外の入力（議事録・チケット・チャット・既存の資料）を、1 件 1 行に分けて種類を付ける。要望になったものは requests.yaml へ、決まったことは決定の記録へ、聞くことは問合せの候補へ回す。

```yaml
meta: {title: 入力の整理表, renders_to: [{doc: DOC-TRACE, part: "2"}]}
items:
  - id: IN-001
    source: {system: 議事録, ref: "docs/00-project/minutes/2026-12-19.md", at: "2026-12-19"}
    kind: 要望                       # 要望 / 課題 / 決定 / 質問 / 前提
    text: 「締めは月末だけでなく 20 日もある」   # 元の言葉は「」で写す
    who: SH-04                       # 誰の発言か（役割）
    to: [RQ-012]                     # 行き先（要望・決定・問合せの候補・未決）。行き先が無ければ reason
    reason: ""
```

## rfp-items.yaml

```yaml
items:
  - id: RFP-001
    text: 受注を画面から登録できること          # RFP の文をそのまま写す（言い換えない）
    source: {file: samples/rfp/medical-sales-rfp.md, loc: "§3.1 (1)"}
    kind: 要求          # 要求 / 制約 / 前提 / 提出物 / 評価の基準
    route:              # 行き先。どれか 1 つ以上
      to: [RQ-001]      # 要望 RQ・問合せ INQ のどちらか
      # out_of_scope: "理由"   # 対象外にするなら to の代わりに理由を書く
```

## requests.yaml

```yaml
items:
  - id: RQ-001
    text: 営業が受注を画面から登録したい
    source: [RFP-001]               # RFP 項目か、整理表の IN
    requester: 営業                 # 記号か役割
    handling: 要件にした            # 要件にした / 対象外 / 未決
    reason: ""                      # 対象外・未決のとき理由
```

## glossary.yaml

```yaml
items:
  - id: TM-001
    term: 受注                       # 仕様で使う言い方（1 つ）
    definition: 得意先から商品の注文を受けた記録。登録した時点で発生し、出荷の指示を作った時点で終わる
    context: BP-01                  # どの業務での意味か
    customer_terms: [オーダー]       # 発注元の別の言い方（見つけたら term に寄せる）
    avoid: [注文]                    # 仕様に書かない言い方
    maps_to: {entity: 受注}          # 設計のエンティティ名（設計が始まったら入れる）
    examples: {yes: "電話で受けた注文を登録したもの", no: "見積もり"}
    source: [RFP-001]
    status: 候補                     # 候補 / 確定（確定にするのは人）
```

## stakeholders.yaml

```yaml
items:
  - id: SH-01
    role: 営業                       # 役割で書く
    dept: 営業部
    count: 30                        # 人数（分かれば）
    decides: []                      # 何を決めるか
    interests: [受注の入力の手間]
    meetings: [週次定例]
```

## scope.yaml

```yaml
in_scope: [受注の登録, 与信の確認]
out_of_scope:
  - {item: 請求, reason: RFP §2 で別の案件とされている}
assumptions: []
constraints: []
items:                               # 未決（プレースホルダ）
  - id: Q-01
    question: 締めの時刻は何時か？    # 疑問形で書く
    blocks: [FN-003]                 # 止まるもの
    owner: 業務の担当                 # 決める人（役割）
    due: TBD
```

## inquiries.yaml（問合せ一覧）

```yaml
items:
  - id: INQ-001
    source: [RFP-007]
    kind: 粒度の不足                 # 不明確 / 粒度の不足 / 矛盾 / 抜け
    question: 与信の限度を超えた受注は、保留にしますか、登録を拒否しますか？
    proposal: 保留にし、与信の担当が承認したら確定する
    blocks: [FN-002]                 # 答えが無いと止まる要件の ID
    stage: 設計                      # 要件（要件のタグ req/vN を止める）/ 設計（設計のタグ spec/vN を止める）/ 見積もり
    due: TBD
    status: 下書き                   # 下書き / 送付済み / 回答済み / 反映済み / 仮置き
    answer: {source: "", text: ""}
    reflected_to: []                 # 反映した要件の ID
```

## business-requirements.yaml（業務要件）

```yaml
processes:                           # 業務フロー
  - id: BP-01
    name: 受注
    as_is: [電話・FAX で受ける, 紙の受注票に書く, 事務が基幹に手で入れる]
    to_be: [営業が画面で登録する, システムが与信を確かめる, 出荷の指示を作る]
items:
  - id: BR-001
    title: 受注の入力の二度手間をなくす
    purpose: 受注から出荷の指示までの時間を短くする
    target_roles: [SH-01, SH-02]     # 誰の業務か（ステークホルダー一覧の ID）
    process: BP-01
    problem: 紙と基幹への二重の入力で、1 件あたり 10 分かかる
    change: 営業が 1 回登録すれば出荷の指示まで進む
    volume: {count: "1 日 300 件", peak: "月末は 2 倍", when: "平日 8〜20 時", where: 本社と営業所}
    kpi: [{name: 受注から出荷の指示までの時間, target: "TBD", inquiry: INQ-003}]
    rules: [与信の残りを超える受注は保留にする]
    system_scope:
      - {step: 受注の登録, by: システム}
      - {step: 与信の超過の承認, by: 人}
    continuity: システムが止まったときは紙の受注票で受け、復旧後に登録する
    requests: [RQ-001, RQ-002]       # つながる要望（要件にした RQ は必ずどこかの BR に入れる）
    terms: [TM-001]
```

全体に効く非機能の根拠には `BR-000`（全体）を使ってよい。`BR-000` は書かなくても在るものとして扱う。

### 状態の遷移（業務の対象が状態を持つとき）

業務の対象（受注・出荷・請求など）の状態と遷移は、**業務要件の業務フローの側**（`processes` の各 BP）に `states` と `transitions` で書く。機能要件（FN）からは `process: BP-NN` で指すだけにし、同じ遷移を 2 か所に書かない。設計ではエンティティの `states` に引き継ぐ。

```yaml
processes:
  - id: BP-05
    name: 請求
    subject: 請求書                  # 状態を持つ単位（請求書ごとか明細ごとかをここで決める）
    states: [作成, 確定, 送付済み, 入金済み, 取消]
    transitions:
      - {from: 作成, to: 確定, by: 営業事務, when: 締めの処理, rule: "金額が 0 でない"}
      - {from: 確定, to: 取消, by: 経理, when: 誤りが見つかった, rule: "入金前に限る", decided_by: []}
    inquiry: []                      # 遷移が決まっていなければ問合せを指す
```

## functional-requirements.yaml（機能要件）

```yaml
items:
  - id: FN-001
    name: 受注の登録
    kind: 機能                       # 機能 / 画面 / 帳票 / データ / 外部IF
    br: [BR-001]                     # 根拠の業務要件（1 つ以上。多対多）
    description: 営業が得意先・商品・数量・納期を入れて受注を登録する
    # 設計に要る項目（空なら問合せの候補になる）
    inputs: [得意先, 商品, 数量, 希望納期]
    outputs: [受注番号, 受注の状態]
    rules: [与信の残りを超えたら保留]
    volume: "1 日 300 件"
    roles: [営業]
    exceptions: [得意先が取引停止なら登録できない]
```

## nonfunctional-requirements.yaml（非機能要件）

```yaml
items:
  - id: NF-01
    category: 性能・拡張性           # 可用性 / 性能・拡張性 / 運用・保守性 / 移行性 / セキュリティ / システム環境・エコロジー
    requirement: 受注の登録の応答
    target: "2 秒以内"
    measure: 登録のボタンから結果の表示まで。同時 30 人のとき
    br: [BR-001]                     # 全体に効くものは BR-000 か RFP-NNN
    grade: {id: B.2.1.1, level: 3}   # 任意。IPA 非機能要求グレード 2018 の活用シートの項番と選ぶレベル（DOC-NFR-GRADE に入る）
```

## architecture.yaml（アーキテクチャ全体図と構成の案）

`diagram` に層・部品・流れを書くと、`tools/render.py` が全体図（SVG）を描く。`items` は構成の判断（選んだもの・理由・捨てた案）。

```yaml
meta:
  title: アーキテクチャ全体図
  renders_to: [{doc: DOC-REQ-SYS, part: "4"}]
diagram:
  layers:                             # 上から下へ並ぶ
    - {id: L1, name: 利用者, components: [{id: web, name: 社内の画面}, {id: portal, name: 医療機関の画面}]}
    - {id: L2, name: アプリ, components: [{id: api, name: 業務の API, tech: TS-02}]}
    - {id: L3, name: データ, components: [{id: db, name: 業務の DB, tech: TS-03}]}
  flows:
    - {from: web, to: api, label: HTTPS}
    - {from: api, to: db}
items:
  - {id: AR-01, layer: アプリ, choice: "案: 1 つの Web のアプリ", reason: "", rejected: [], nf: [NF-01], source: [RFP-067]}
```

## tech-stack.yaml（技術スタックの案）

要件定義では**案**、設計で**確定**する（設計の `docs/02-design/00-architecture/tech-stack.yaml`。同じ `TS` の ID を引き継ぐ）。

**既定**（理由が無い限り変えない。変えるときは `reason` に書き、決定の記録に残す）: 開発の環境は Ubuntu（Linux）と Docker、RDB は PostgreSQL。それ以外は要件に合わせて選び、理由を `BR`・`NF` の ID につなぐ。

```yaml
meta:
  title: 技術スタックの案
  renders_to: [{doc: DOC-REQ-SYS, part: "5"}]
items:
  - id: TS-01
    layer: 開発の環境                  # 開発の環境 / 言語 / 画面 / API / RDB / バッチ / 認証 / 帳票 / 監視 / 実行の基盤 など
    choice: Ubuntu + Docker（Docker Compose）
    status: 案                         # 案 / 確定（確定は設計チーム）
    default: true                      # 既定のまま
    candidates: [Ubuntu + Docker]
    reason: 既定
    rejected: []
    nf: []
    br: []
  - id: TS-03
    layer: RDB
    choice: PostgreSQL 17
    status: 案
    default: true
    reason: 既定。受注から請求までを 1 つのトランザクションで守る（NF-13）
    rejected: ["MySQL: 既定から外す理由が無い"]
    nf: [NF-13]
    inquiry: [INQ-070]                 # 提供元・地域が未決なら問合せにつなぐ
```

## plan.yaml・risks.yaml・estimate.yaml

```yaml
# plan.yaml
meta: {title: PJ 計画, renders_to: [{doc: DOC-PLAN, part: "1"}]}
purpose: ""
team: [{role: PM, who: SH-03}]
schedule: [{wbs: "1.1", task: 要件定義, start: TBD, end: TBD, depends_on: [], deliverable: "", owner: PM}]
milestones: [{name: 要件の承認, date: TBD, gate: req/v1}]
meetings: [{name: 定例, cadence: 週 1, members: [SH-01, SH-03], purpose: 進み具合と問合せの回答}]
communication: {inquiries: 問合せ一覧（Excel）を週 1 で送る, minutes: "docs/00-project/minutes/"}
quality: {reviews: 要件定義書は req-reviewer の 4 観点 + 人の読み合わせ}
change_control: ""
assumptions: []
# risks.yaml（source は全行に付ける。何から見つけたか）
meta: {title: 課題・リスク, renders_to: [{doc: DOC-PLAN, part: "2"}]}
items:
  - {id: RK-01, kind: リスク, text: "", source: [INQ-005], impact: 中, likelihood: 中, response: "", due: TBD, owner: PM}
  - {id: IS-01, kind: 課題, text: "", source: [Q-03], response: "", due: TBD, owner: PM}
# estimate.yaml
meta: {title: 見積もり, renders_to: [{doc: DOC-PLAN, part: "3"}]}
items:
  - {id: ES-01, wbs: "2.1", effort_days: TBD, basis: "", assumptions: []}
```

## decisions.yaml（決定の記録。`docs/00-project/`）

要件定義と設計の両方で使う。決めたことは消さない。置き換えるときは新しい決定を起こし、`supersedes` で前の決定を指す。

```yaml
meta:
  title: 決定の記録
  renders_to: [{doc: DOC-DEC, part: "1"}, {doc: DOC-REQ-BIZ, part: "7"}]
items:
  - id: DC-001
    decision: 与信の限度を超えた受注は保留にし、与信の担当が承認したら確定する
    decided_on: 2026-12-19
    decided_by: PM（発注元の営業部長の回答を受けて）   # 役割で書く。名前は書かない
    basis: [INQ-001]                  # 根拠: 問合せ・RFP・議事録の場所
    affects: [BR-003, FN-002]         # 影響を受ける ID（tools/impact.py の起点になる）
    supersedes: []
```

- 問合せが「回答済み」になったら決定を 1 件起こし、問合せの `reflected_to` に `DC-NNN` を書く（無いと C1 の警告）
- `decision`・`decided_on`・`decided_by` が無い → C2（エラー）。`affects` が無い → C2（警告）。`affects`・`basis` の ID が無い → Y3
