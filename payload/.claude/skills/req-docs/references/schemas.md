# 要件定義書一式の YAML の形

例は架空の販売管理（受注・与信）のもの。形を示すだけで、この案件の要件ではない。

置き場所は `docs/01-requirements/`。1 ファイル 1 文書。どのファイルも `items:` の下に 1 行 1 件で並べ、各行に `id` を持たせる。
ID は他の文書から外部キーとして引かれるので、**一度付けた ID は変えない・使い回さない**（消すときは `status: 削除` にする）。
`tools/spec_check.py` がこの形を前提に検査する。

| ファイル | 文書 | ID | 書く担当 |
|---|---|---|---|
| `rfp-items.yaml` | RFP 項目一覧 | `RFP-NNN` | req-elicitor |
| `intake.yaml` | 入力の整理表 | `IN-NNN` | req-elicitor |
| `requests.yaml` | 要望一覧 | `RQ-NNN` | req-elicitor |
| `glossary.yaml` | 用語集 | `TM-NNN` | 人が確定（候補は req-elicitor） |
| `stakeholders.yaml` | ステークホルダー一覧・会議体 | `SH-NN` | stakeholder-analyst |
| `scope.yaml` | スコープ定義・未決の一覧 | `Q-NN` | scope-analyst |
| `inquiries.yaml` | 問合せ一覧 | `INQ-NNN` | リード（候補は全員） |
| `business-requirements.yaml` | 業務要件・業務フロー | `BR-NNN`・`BP-NN` | biz-analyst |
| `functional-requirements.yaml` | 機能要件 | `FN-NNN` | fr-analyst |
| `nonfunctional-requirements.yaml` | 非機能要件 | `NF-NN` | nfr-analyst |
| `architecture.yaml` | システム構成の全体イメージ・利用技術 | `AR-NN` | system-architect |
| `plan.yaml` | PJ 計画書・WBS | WBS 番号 | pm-planner・scope-analyst |
| `risks.yaml` | 課題・リスク管理表 | `IS-NN`・`RK-NN` | risk-manager |
| `estimate.yaml` | 見積もり | `ES-NN` | estimator |

## 共通

- `source`: 出典。`{file: samples/rfp/medical-sales-rfp.md, loc: "§3.2"}` のように、元の場所を指す。会議・チャットなら `{system: Teams, ref: "...", at: "2026-12-19"}`
- 人は**記号か役割**で書く（`SH-02`・「営業」）。名前・メールアドレスは書かない
- 決まっていない値は空にせず `TBD` と書き、`inquiry: INQ-NNN` か `question: Q-NN` を添える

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
    customer_terms: [オーダー]       # 顧客の別の言い方（見つけたら term に寄せる）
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
    stage: 設計                      # 要件 / 設計 / 見積もり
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
```

## architecture.yaml・plan.yaml・risks.yaml・estimate.yaml

```yaml
# architecture.yaml
items:
  - {id: AR-01, layer: アプリ, choice: Python + FastAPI, reason: 試しのリポジトリの言語に合わせる, nf: [NF-01]}
# plan.yaml
purpose: ""
team: [{role: PM, who: SH-03}]
schedule: [{wbs: "1.1", task: 要件定義, start: TBD, end: TBD}]
change_control: ""
# risks.yaml
items:
  - {id: RK-01, kind: リスク, text: "", impact: 中, likelihood: 中, response: "", due: TBD, owner: PM}
  - {id: IS-01, kind: 課題, text: "", response: "", due: TBD, owner: PM}
# estimate.yaml
items:
  - {id: ES-01, wbs: "2.1", effort_days: TBD, basis: "", assumptions: []}
```
