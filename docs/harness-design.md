# 汎用版ハーネスの設計（v0.2）

| 項目 | 内容 |
|---|---|
| 種別 | 設計（案） |
| 原本 | cc-sier インプリメント設計 08「エージェントチームとハーネス」・09「BDD のループ」 |
| 試した案件 | growthnow-trial-app（架空の医療機器の卸の販売管理） |

汎用版が何を配り、案件のリポジトリでチームがどう動くかの設計である。手順は[実行手順書](./runbook.md)の入口から、チームごとの頁（[はじめに](./guide-start.md)・[PJ 管理](./guide-pj.md)・[要件定義](./guide-req.md)・[設計](./guide-design.md)・[実装](./guide-build.md)・[インフラ](./guide-infra.md)・[マイグレーション](./guide-migration.md)・[同期など](./guide-ops.md)）へ進む。各頁は、ここに書いた仕組みを参照している。

## 1. 汎用版と案件のリポジトリ

- 汎用版（このリポジトリ）で `/new-project` を実行し、案件のリポジトリを作る。リポジトリ名・公開か非公開か・インフラのリポジトリを作るかは、実行時に聞く
- 案件の作業は、案件のリポジトリのチームで行う
- 汎用版を直したら `/sync-projects` で同期する。当てるリポジトリは選ぶ。同期は PR で出し、マージは人
- 何を配るか（同期で上書きするもの・作るときに 1 度だけコピーするもの）は `harness.yaml`
- 案件のリポジトリはアプリ（`payload/`）とインフラ（`payload-infra/`）の 2 つ（08 §9.1）

## 2. 入口は 1 つ（`/pj`）、実行のモードは Q&A で人が選ぶ

`/pj` を起動したら、メタ情報だけを AskUserQuestion で聞く（1 回 4 問まで。推す案を先頭に置く）。

問い（入口・どこまで・環境・入力と上限）と選択肢・既定の出し方の表は、手順の側に移した（[はじめに](./guide-start.md)の「聞かれること」）。

- 答えは実行の記録（§6）に残し、次の起動の既定にする
- Actions など人がいないときは、Issue のひな形の項目か `/pj` の引数で受け取る。足りなければ聞かずに止め、`loop:blocked` を付ける
- チームの Skill（`/req-team` など）を直接起動したときも、同じ Q&A を出す

## 3. 入口ごとの動き

| 入口 | 起点 | 動き |
|---|---|---|
| 初回 | RFP・入力 | 全部を作る |
| 改訂 | 問合せの回答・議事録・上流の版の更新 | `tools/impact.py` で変わった ID と影響する範囲を出し、そこだけ直す。要件 → 設計 → テスト（シナリオ・パターン・単体テスト仕様）→ 実装 → インフラの順に伝える |
| PoC | 要件定義の途中で画面の動きを見せたい | 凍結していない仕様で、一部の機能だけを `poc/` に作り、Vercel + Neon に出す。顧客の反応は要望と決定として要件に戻す。`poc/` のコードを本体へ持ち上げるかは人が決める |
| 続き | 前回が上限で中断した | 実行の記録の最後の段の次から |
| 壁打ち | 人が成果物を見て直したい | Skill `doc-talk`。チームを編成せず、人と 1 件ずつ話して原本・目録の体裁・図の元を直し、作り直した画像で合意を取る。生成器・様式の不具合は案件で直さず、汎用版への要望（`docs/00-project/harness-feedback.yaml`、HF）に残す。汎用版は `bin/collect_feedback.py` で集める |

手で直した文書の取り込みは、`/pj` の入口とは別に、Skill `doc-import` を直接起動する。

| 順 | 動き |
|---|---|
| 1 | 直した文書を `deliverables/_incoming/` に置く |
| 2 | `tools/doc_import.py` がいまの原本から作り直した同じ文書と文字を比べ、直しを原本の YAML の項目に戻す案を出す |
| 3 | 人が承認したら書き戻して全文書を作り直し、PR に積む |
| — | 対応づけられない差（行の追加・生成器が数えた数・図の中の文字）は一覧にして人に返す |

## 4. 原本の YAML の置き場所（工程の順）

```
docs/
├── documents.yaml            人が読む文書の目録（汎用版が持つ）
├── 00-project/
│   ├── decisions.yaml        決定の記録（DC-NNN）
│   └── runs/                 実行の記録（YYYYMMDD-HHMM-{チーム}.yaml）
├── 01-requirements/
│   ├── 00-input/             rfp-items.yaml・intake.yaml
│   ├── 01-requests/          requests.yaml・scope.yaml
│   ├── 02-business/          stakeholders.yaml・business-requirements.yaml
│   ├── 03-system/            functional-requirements.yaml・nonfunctional-requirements.yaml・architecture.yaml・tech-stack.yaml
│   ├── 04-plan/              plan.yaml・risks.yaml・estimate.yaml
│   └── shared/               inquiries.yaml・glossary.yaml
└── 02-design/
    ├── 00-architecture/      architecture.yaml・tech-stack.yaml（確定）
    ├── 01-functions/         functions.yaml・batches.yaml
    ├── 02-screens/           screens.yaml・reports.yaml
    ├── 03-interfaces/        interfaces.yaml
    ├── 04-data/              crud.yaml
    └── 05-modules/           modules.yaml
specs/                        AI が読む設計書（変えない: features/・design/{業務}/・unit/）
poc/                          PoC のコード（凍結した仕様を通らない）
```

置き場所が違うファイルは spec-check が警告する。

## 5. どの文書の元か（`meta`）

どの原本の YAML にも、先頭に `meta` を置く。1 つの YAML が複数の文書の元になってよい。

```yaml
meta:
  title: 非機能要件
  renders_to:                      # どの文書のどの章になるか（docs/documents.yaml の id と章）
    - {doc: DOC-R02, part: "3"}
    - {doc: DOC-R11-IPA, part: "1"}
  used_by: [system-architect, 設計チーム]
items:
  - ...
```

- `docs/documents.yaml` が文書の目録。文書ごとに名前・形式（html・docx・xlsx）・様式（章立て）を持つ
- `tools/render.py` は目録の章の順に、その章を指す YAML を集めて文書にする。逆向きの目次（文書 → 章 → 元の YAML）も出す
- spec-check: `meta` が無い・`renders_to` が空・目録に無い文書や章を指す → 警告（`meta` が無いは中、ほかは高。承認のタグを打つときの扱いは 10.1）
- 生成した文書（HTML・Word・Excel・PowerPoint）は、原本の `docs/` とは分けて **`deliverables/`** に出し、**Git で管理する**。`render.py --check` で HTML が原本と合っているかを見る。Pages の公開元もここ

```text
deliverables/             人が読む成果物（生成物）
  index.html              成果物一覧（入口）
  DOC-X01_成果物一覧.xlsx
  00-共通/                工程 X（用語集・RFP 対応表）。補足資料/ はデジタル庁様式
  10-PJ管理/              工程 P（PJ 計画書・WBS・問合せ・課題・リスク・決定の記録）
  20-要件定義/            工程 R（業務要件・システム要件・IPA 活用シート）。インフラ方針書（I。phase が要件定義）
  30-設計/                工程 D。31-基本設計/・32-詳細設計/ に分ける（phase）。インフラ設計書・環境一覧・パラメータシートは 31-基本設計/
  40-テスト/              工程 T。40-テスト計画/〜46-移行テスト/ に分ける（test_level）
  50-実装/                工程 B（受入のエビデンス）
  60-移行/                移行計画書・移行手順書（目録の folder: migration）
  70-運用保守/            空けてある（目録の folder: operation）
  assets/                 共通の CSS・JS・アイコン
docs/                     原本の YAML・目録・様式と選択肢の設定（人が直接読むものではない）
```

- 置き場所はフェーズに沿う。成果物 ID の工程の文字で決まり、文字に専用のフォルダが無いインフラ（I）は目録の phase の工程に置く（tools/deliverable_paths.py）。同じ文書の HTML・Word・Excel は同じフォルダに並ぶ
- Word・Excel は公的な様式にも流し込む: デジタル庁 DS-120（要件定義書標準テンプレート・PJ 計画書・WBS・課題管理）と IPA 非機能要求グレード 2018 の活用シート。様式のファイルは今回は例外で `templates/public/` にコミットし、出典・使用条件・加工した旨を `NOTICE.md` に書く
- 案件の `docs/templates/` に様式のファイルと対応表 `templates.yaml` を置けば、その様式に流し込む（同じ文書なら公的な様式より優先。様式にしか無い文書も足せる）。対応表の見出し・シート・列が様式に無ければ、生成と検査（X1）で警告する

### 5.1 成果物 ID の付け方（素案）

文書（成果物）には `DOC-` で始まる ID を付ける。文書の中の行の ID（`FN-012` 等）とは先頭で区別する。

**形**: `DOC-{工程}{NN}`。様式が自前でないときだけ、末尾に `-{様式}` を付ける。

| 部分 | 値 | 意味 |
|---|---|---|
| 工程 | `X` | 横断（成果物一覧・用語集・RFP 対応表） |
| | `P` | PJ 管理（計画・WBS・問合せ・課題・リスク・決定） |
| | `R` | 要件定義 |
| | `D` | 設計 |
| | `T` | テスト |
| | `B` | 実装 |
| | `I` | インフラ |
| NN | `00` | その工程の文書をまとめた 1 冊 |
| | `01`〜`09` | 主な文書 |
| | `10`〜`19` | 一覧・台帳 |
| | `90`〜`99` | 補助 |
| 様式 | なし | 自前の様式（HTML・Word） |
| | `-DS` | デジタル庁 DS-120 の様式 |
| | `-IPA` | IPA の様式 |
| | `-C1`・`-C2`… | 案件の `docs/templates/` に置いた顧客の様式 |

**決まり**

- 同じ中身を別の様式で出すときは番号を共有し、様式の記号だけ変える（例 `DOC-P01` と `DOC-P01-DS`）。中身の組み立てが違えば番号を分ける
- ID は使い回さない。やめた文書は成果物一覧に「廃止」で残す
- 版は ID に入れない。承認のタグ（`req/vN`・`spec/vN`）を成果物一覧の列に出す
- 外部の成果物番号（例 GrowthNow の成果物一覧の `B-1`・`C-1`）は、目録の `refs` に書けば成果物一覧に出る
- ファイル名は `{ID}_{短い名前}.{拡張子}`（例 `DOC-R00-DS_要件定義書.docx`）
- 置き場所は `deliverables/{工程}/{ID}_{短い名前}/`（1 文書 1 フォルダ。例 `20-要件定義/DOC-R01_業務要件定義書/`）。成果物一覧だけは直下。工程のフォルダの名前は目録の `legend.folders`、決めるのは `tools/deliverable_paths.py` の 1 か所。設計とテストは工程の下に段のフォルダを挟む（設計は `phase` で `31-基本設計`・`32-詳細設計`、テストは `test_level` で `40-テスト計画`〜`46-移行テスト`。目録の `legend.subfolders`。2026-12-25 オーナー「設計ディレクトリは基本設計と詳細設計で分けてほしい」）

**今の文書**

| ID | 名前 | 中身 | 形式 |
|---|---|---|---|
| `DOC-X01` | 成果物一覧 | — | HTML・Excel |
| `DOC-X02` | 用語集 | — | HTML |
| `DOC-X03` | RFP 対応表 | — | HTML |
| `DOC-P01` / `DOC-P01-DS` | PJ 計画書 / 同（デジタル庁様式） | — | HTML・Word / Word |
| `DOC-P02-DS` | WBS（デジタル庁様式） | — | Excel |
| `DOC-P11` | 問合せ一覧 | — | HTML・Excel |
| `DOC-P12-DS` | 課題管理簿（デジタル庁様式） | — | Excel |
| `DOC-P13-DS` | リスク管理簿（デジタル庁様式） | — | Excel |
| `DOC-P14` | 決定の記録 | — | HTML |
| `DOC-R00-DS` | 要件定義書（デジタル庁 標準テンプレート） | 業務・システム・非機能を 1 冊 | Word |
| `DOC-R01` | 業務要件定義書 | — | HTML・Word |
| `DOC-R02` | システム要件定義書 | — | HTML・Word |
| `DOC-R11-IPA` | 非機能要求グレード 活用シート | — | Excel |
| `DOC-D01` | 方式設計書 | 0.2.x の基本設計書の方式・技術の章を引き継ぐ。6 章に異常とデータの保護: トランザクションの境界・楽観ロックか悲観ロックか・途中で止まったとき・バッチの再開・二重登録の防止 | HTML・PowerPoint |
| `DOC-D02` | モジュール設計書（詳細設計） | — | HTML |
| `DOC-D03` | 基本設計書 | 業務ごとに 1 ファイル。HTML は業務の一覧。1 枚目は業務を文で説明する機能仕様、機能ごとのバックエンドの処理と画面の入出力も出す | HTML・Excel |
| `DOC-D11`〜`DOC-D18` | 機能一覧・バッチ一覧・画面一覧・帳票一覧・外部 IF 一覧・API 一覧・エンティティ一覧・CRUD マトリックス | 画面一覧は画面遷移図、外部 IF はデータフロー、エンティティは論理データモデル（論理 ER 図） | HTML・Excel |
| `DOC-D04`・`DOC-D10` | 移行設計書・データ移行の対応表 | 基本設計 | HTML・PowerPoint / HTML・Excel |
| `DOC-D19` | テーブル一覧 | 詳細設計。物理データモデル。主題領域ごとの物理 ER 図（図と表） | HTML・Excel |
| `DOC-D21`〜`DOC-D26` | 機能詳細設計書・バッチ詳細設計書・画面詳細設計書・帳票詳細設計書・IF 詳細設計書・テーブル定義書 | 詳細設計。1 件 1 ファイル。一覧と業務ごとの基本設計書の行からリンク | Excel |
| `DOC-D27` | 移行ツール詳細設計書 | 詳細設計。1 ツール 1 ファイル。移行設計書の移行ツールの行からリンク | Excel |
| `DOC-T03`・`DOC-T08` | 内部結合テスト仕様書・外部結合テスト仕様書 | 基本設計。置き場所は `40-テスト/42-内部結合テスト/`・`43-外部結合テスト/` | HTML・Excel |
| `DOC-T09` | 受入テスト仕様書 | 要件定義で基準を合意し、総合テストまでに固める。置き場所は `40-テスト/45-受入テスト/` | HTML |
| `DOC-T04` | 単体テスト仕様書 | 詳細設計。1 機能 1 ファイル | Excel |

### 5.2 成果物一覧と文書の体裁

**文書は 2 層で作る。** HTML・PowerPoint にするのは、図で見やすくして全体を掴ませ、詳細は文書と表で決めて認識をずらさないためである。

| 項目 | 内容 |
|---|---|
| 図と表の対 | 章ごとに図と詳細の表を対にし、同じ YAML から出し、図の要素は ID で詳細の行（`#id-{ID}`）にリンクする |
| 図解の担当 | `doc-visualizer` が要件定義・設計のチームの最後の段で、図の元が揃っているかと、図と詳細の食い違いを画像で確かめる。レビューにも「図と詳細」の観点がある |
| 図の自動生成 | 原本の YAML から自動で描く（`tools/diagrams.py`）: 業務フロー（スイムレーン ＋ 手順の詳細の表）・ステークホルダーの関係図と影響度 × 関心度・体制図・スコープ図・アーキテクチャ全体図と外部 IF の図（使う技術のアイコン。アイコンは `templates/icons/`、出典と使用条件は同じ場所の `NOTICE.md`）・ガントチャート・見積の内訳・リスクの地図・RFP の網羅 |
| 読む場所 | 生成した HTML は GitHub Pages で読む（workflow `docs-pages`。main がトップ、開いている PR は `pr/{番号}/` のプレビュー）。`/new-project` で Pages を有効にするかを聞く |
| 成果物一覧 `DOC-X01` | 目録から生成する（`deliverables/` の Excel と `deliverables/index.html`）。まだ出ていない文書も「未着手」で行を出す。凡例は同じブックの「凡例」シートと `index.html` に出す |
| 一覧の列 | ID・名前・工程・形式・様式・元の YAML・状態・承認した版・最終の生成日・外部の番号・ファイル |
| Excel の選択肢 | 状態・優先度・リスクの度合いなどは `docs/lists.yaml` の 1 か所で管理し、該当の列に入力規則（プルダウン）を付ける。原本の YAML の値がリストに無ければ検査で警告する |

**見た目の確認。** 文書を生成したら、どのチームも Skill `visual-check` を通してからコミットする。

| 項目 | 内容 |
|---|---|
| 撮り方 | HTML は Playwright で撮る。Word・Excel・PowerPoint は、手元に Windows の Office があれば本物の Office（`tools/office_export.py`）、無ければ LibreOffice で PDF にしてページを画像にする（LibreOffice では出ない崩れがあるため、Office を優先する） |
| HTML の図 | 拡大・縮小（右上のボタン・図を押すと全画面）が付く |
| 直し方 | 機械で崩れ（はみ出し・横に割れるシート・列幅に収まらない文字など）を見たうえで、担当が画像を見て判断し、直して作り直す（直しは 1 回まで） |
| 案件の側 | 同期で上書きされる `tools/` を直さず、目録の体裁の設定（`layout`）か原本の YAML で直す |

**スライドの線の重なり。** 線どうしが間 2pt 未満で並び、3pt を超えて共有する所を `render_slides.py` の検査と `visual_check`（P5）で見る。対象はクラウドの構成図の枚と業務フローの枚である。

| 重なり方 | 構成図 | 業務フロー |
|---|---|---|
| 出る所も入る所も違う線どうし | 致命 | 致命 |
| 同じ所から出て、分かれるまでの共通の区間（枝分かれの幹） | 致命 | 通す |
| 同じ所へ入る、合流してからの区間 | 致命 | 通す |
| 一度分かれてから、また重なる | 致命 | 警告 |

業務フローの 1 行目の致命は、`project.yaml` の `checks.flow_line_overlap: warn` で警告に下げられる（キーが無ければ致命）。業務フローの生成器は、端の違う線が同じ区間を通るときは片方を横にずらして引く。画面の遷移図・成果物の関連の図・HTML の図は見ない。

## 6. 決定の記録と実行の記録

**決定の記録**（`docs/00-project/decisions.yaml`、`DC-NNN`）

| 項目 | 中身 |
|---|---|
| `decision` | 決めたこと |
| `decided_on` | 決めた日 |
| `decided_by` | 決めた人の役割（名前は書かない） |
| `basis` | 根拠の ID（INQ・RFP・議事録の場所） |
| `affects` | 影響を受ける ID（BR・FN・NF・EN・RL など） |
| `supersedes` | 置き換えた前の決定 |

- 要件・設計の行は `decided_by: [DC-NNN]` で決定を指す
- 問合せが「回答済」になったら決定を 1 件起こし、問合せの `reflected_to` に DC を書く
- spec-check: DC の参照と `affects` の ID が実在するか。回答済の問合せに決定が無ければ警告

**実行の記録**（`docs/00-project/runs/`、Git に残す）: チーム・入口・Q&A の答え・きっかけ・読んだ版（タグ）・直した ID・結果（検査とレビューの点）・PR。hooks の `.claude/run-log/` は手元だけの記録で、こちらとは別。

## 7. 技術選定の段

| チーム | 担当 | やること |
|---|---|---|
| 要件定義 | `system-architect` | アーキテクチャ全体図（`03-system/architecture.yaml`。層・部品・流れ）と、技術スタックの**案**（`03-system/tech-stack.yaml`。候補・選んだ理由・捨てた案・つながる要件の ID） |
| 設計 | `system-architect` | 設計に合わせて技術スタックを**確定**する（`02-design/00-architecture/tech-stack.yaml`）。決めたことは決定の記録へ |
| 実装 | `env-engineer` | 開発を始める前に環境を用意する（Dockerfile・`compose.yaml`・`.devcontainer/`・起動の手順）と、アプリの依存の定義・lock（書けるのはこの担当だけ）。確定した技術スタックだけを読む |

既定（理由が無い限り変えない。変えるときは理由を決定の記録に書く）:

- 開発の環境は Ubuntu（Linux）と Docker
- RDB は PostgreSQL
- それ以外は要件に合わせて選び、選んだ理由を BR・NF の ID につなぐ

## 8. インフラのチーム（インフラのリポジトリ）

担当（`infra-architect`・`iac-engineer`・`infra-reviewer`・`deploy-engineer`）の表は、手順の側に移した（[インフラ](./guide-infra.md)の「段と担当」）。

- 道具（AWS CLI v2・Terraform・Node.js・Vercel CLI・Neon CLI）の確かめと用意、インフラのリポジトリに残す人が読むもの（plan のレビューと実行・反映・疎通の記録）は、[インフラ](./guide-infra.md)に書く

- 反映は Actions だけが行う。AI に書き込みの鍵は渡さない（OIDC・secret は workflow の中だけ）
- PoC（Vercel + Neon）は自律で反映まで進めてよい。AWS は plan までを自律で進め、反映は環境ごとの人の承認（GitHub の environment）を通す
- 手元で `terraform apply`・`terraform destroy`・`vercel --prod` は hooks が止める
- 手元の hooks は誤りを止める層で、壁は鍵の置き場（GitHub の environment の secret）と人の承認である（`.claude/HARNESS.md`「脅威の見方」、`tools/publish_keys.py`）

## 9. 画面（UI/UX）

- `ux-designer` と、画面を実装するときの担当は、Skill `frontend-design`（Plugin `frontend-design@claude-plugins-official`）に従う。決まりきった見た目（同じ角丸のカードの並び・飾りのグラデーション・全て大文字のラベルなど）を避ける
- 画面の項目と動きの原本は設計の YAML（`specs/design/{業務}/screens/`）。`frontend-design` は見た目の選び方の指針
- `.claude/settings.json` の `enabledPlugins` で有効にし、Actions は claude-code-action の `plugins` で入れる

### 9.1 画面の型と共通部品（方法と出典）

画面の繰り返しは人に聞かれる前に道具が数え、担当は候補の採否と理由を書き、決めた型と部品を原本 `docs/02-design/02-screens/ui-parts.yaml` に持つ。
当てた方法は次のとおり。確かめ方の無い方法は「当てなかった理由」に書く。

| 方法 | 出典 | 実務で何をするか | 当てた所 | 確かめ方 | 当てなかった理由 |
|---|---|---|---|---|---|
| 3 回目で共通にする（Rule of three） | https://en.wikipedia.org/wiki/Rule_of_three_(computer_programming) ・記事「The Rule of Three」https://blog.codinghorror.com/rule-of-three/ （個人のブログ） | 2 か所の似た作りはそのままにし、3 か所目で取り出す。再利用の部品は 3 つの違う使い所で試す | `common_scan` の候補の閾値 3 か所（仮の値。`meta.threshold` で案件が変える） | 閾値のテスト。試しの案件で誤検知を数えて見直す | 区分の値の写しは 2 画面で候補にする（使い回しでなく、値の正をエンティティに置くため） |
| 部品の棚卸し（interface inventory） | https://bradfrost.com/blog/post/interface-inventory/ ・Atomic Design 4 章 https://atomicdesign.bradfrost.com/chapter-4/ | 全部の部品を集めて分類し、残す・直す・まとめるを決め、繰り返し見直す | `common_scan scan` と `common-candidates.yaml` の採る・採らない・保留、4 回の見直し | UI10 | 画面の撮影で集める手順は使わない（設計の段は画面が無い） |
| 部品の変更・追加・廃止を分けて扱う | Atomic Design 5 章 https://atomicdesign.bradfrost.com/chapter-5/ | 変更の種類を分け、廃止は置き換え先を示して知らせ、誰が承認しどう伝えるかを決める | 型・部品・共通メッセージの `status: 廃止` と `replaced_by`。承認は画面一覧の承認、伝達は改版履歴 | UI14（廃止を使うと知らせ、仕様の版の確定ではエラー） | 変更の提案の窓口は、案件の問合せと決定の記録を使う（専用の会は置かない） |
| 値を素の値と意味の名前の 2 段で持つ（デザイントークン） | https://www.designtokens.org/tr/drafts/format/ （下書きの版）・https://github.com/digital-go-jp/design-tokens | 色と寸法に名前を付け、画面と実装は意味の名前で引く | `ui-parts.yaml` の `tokens` | UI13（切れた参照はエラー・値の直書き・文字の対比） | 色の成分の表現と他の道具への書き出しは未実装 |
| 使いやすさの基準 | WCAG 2.2 https://www.w3.org/TR/WCAG22/ | 対比・キーボード・押す所の大きさ・状態の知らせを部品ごとに決める | 部品の `a11y` と `contrast` の組 | UI12・UI13 | 支援技術の利用者の評価は人が要る |
| 決まりを機械で読める形にし、機械で見られない分を分けて持つ | 記事「DESIGN.md + 壊れたら気づくハーネス」https://zenn.dev/tsubotax/articles/7f0d3693f70e2f （個人。禁止の型 76 件のうち自動で見つかるのは 19 件だった例）・デジタル庁 DS-930 1.0 の 4.2 | 規則ごとに自動か人かの印を付け、人が見る量を知る | 部品の決め事の各行の `checked_by`（検査の番号か 目視） | UI15（目視の件数） | 目視の行を機械に移すのは、誤検知を数えてから |
| 業務の画面は部品の元の道具を直接使わせない | DS-930 1.0 の 3.4.3（点検表と自動の検査を合わせる） | 表や窓の道具は共有の部品だけが読み込む | 部品の `wraps` と実装の検査（`src/web`）。社内向けと社外向けの読み込みも止める | UI11（コメントと文字列を除いて読み込みを引く。別名は tsconfig の paths） | 言い換えて写した文言は機械で見ない（レビューで目視）。API の直の呼び出しと色の直書きは次の版の lint（後でやること 245） |

止める相手は、担当が気づかずに作る繰り返しと作り直しである。わざと避ける書き方（実行時に組み立てた読み込み・名前を変えた再公開）までは止めず、そこはレビューで見る。

## 10. チームの終わり方

各チームの最後の段で、検査（spec-check）→ 人が読む形の生成（`tools/render.py`）→ コミット → push → PR（ドラフト）まで進める。PR の本文には、検査の結果・レビューの点・問合せと未決・確かめていないことを書く。マージとフェーズゲートのタグは人。

### 10.1 検査の警告の重さ

検査（spec-check）の警告は、番号ごとの優先度で重さを決める。道具は「直してほしいこと」を警告で出すだけにし、フェーズゲートでエラーにするかは `tools/check_levels.py` が 1 か所で決める。表は `templates/standards/check-levels.yaml`（番号・見るもの・優先度・理由の一文・効き始めるゲート）。

| 優先度 | 作業中 | フェーズゲート（`--release req`・`spec`） | 基準 |
|---|---|---|---|
| 高 | 警告 | エラー | 実装できない・作り間違える（参照先が無い、表が決まっていない、人が止められない） |
| 中 | 警告 | 残す理由を書いたものだけ通す。ほかはエラー | 読み手が迷う（説明が足りない） |
| 低 | 情報 | 止めない | 書き方の揃い |

- 要件の段の警告は、設計の承認（`spec`）でも見る。設計の段の警告は、要件の承認（`req`）では止めない
- **残す理由**: `docs/00-project/check-waivers.yaml` に、番号・場所・理由・承認した人・期限を書く。期限切れ（C4）と書式の誤り（C3）はエラー。承認した人の欄は人が埋める（書いたのが人かは機械で確かめない）
- **ゲートの記録**: `docs/00-project/gate-log.yaml`。承認のタグと改版の記録（`revisions.yaml`）には、そのとき残っていた警告が入らないため、別のファイルにした。タグを打つ前に `spec_check.py --release … --record-gate req/vN|spec/vN` で、残った中の警告を足してコミットする
- **格上げ**: 中の警告が 2 回のゲートの記録に残ったか、後の記録で消えた後に再び出たら、高として扱い、出力に「格上げ」と書く。残す理由では通らない
- 同じ警告かは、番号・場所（行番号を除く）・中身（かっこの中と件数を除く）で比べる。文の中の名前が変わると、別の警告として数え直す

## 11. 担当のモデルと段上げ

作業の計画とレビューを opus、実作業を sonnet にする。sonnet で通らない所だけを上の段に上げる。割り当ての表は `payload/templates/standards/agent-models.yaml` の 1 か所で、アプリとインフラの両方の担当の定義の `model` と統括の Skill の `model` は、この表と同じにする（テストが確かめる）。段上げの手順は、アプリは `payload/.claude/HARNESS.md`、インフラは `payload-infra/.claude/HARNESS.md` の「担当のモデルと段上げ」。

| 役 | モデル |
|---|---|
| 統括（チームの Skill を回すメイン） | opus |
| 方式の設計（`system-architect`・`infra-architect`）とレビューの担当 | opus |
| 作る担当（それ以外の全部） | sonnet |

- 別名（`opus`・`sonnet`）で書き、版は固定しない。`inherit` は使わない（統括のモデルがそのまま全部の担当に移るため）
- 段上げは、同じ検査（検査の番号と対象が同じ）に 3 回落ちたら `sonnet` → `opus` → `fable` → 人への変更の提案の順。統括が数え、次の呼び出しで `model` を上書きする。上げた記録は実行の記録と PR の本文に残す
- 統括のモデルは Skill を打ったセッションで決まる。指定できる所（統括の Skill の frontmatter・Actions の `claude_args`・ヘッドレスの `--model`）は opus にし、残りは手順に書く

**Claude Code の仕様**（公式ドキュメントで確認）

| 仕様 | 中身 |
|---|---|
| 担当のモデルが決まる順（[subagents](https://code.claude.com/docs/en/sub-agents)） | 呼び出しの `model` → 定義の `model` → 環境変数 `CLAUDE_CODE_SUBAGENT_MODEL` → 呼んだ側のモデル。呼び出しの `model` は別名だけ |
| チームメイト（[agent teams](https://code.claude.com/docs/en/agent-teams)） | 立てるときの指示のモデル → 定義の `model` → 上の環境変数 → 統括のモデル |
| 強制の上書き | `CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1` があると、定義の `model` も段上げの指定も使われない |
| Skill の `model`（[skills](https://code.claude.com/docs/en/skills)） | `/名前` で打ったターンにだけ効く。次の返事からはセッションのモデル。auto モード・plan モードなどでは効かないことがある |

## 12. 確かめていないこと

- Agent Teams でチームメイトとして動かしたとき、hooks の入力に `agent_type` が入るか
- Plugin をプロジェクトの設定で有効にしたとき、clone した人の手元で `claude plugin install` を別に要するか（公式ドキュメントでは要る。手元では未実行）
- Terraform の Neon のプロバイダの扱い（公式のものがあるかは未確認）
- `/new-project` で GitHub にリポジトリを作る所（dry-run と `--local` は確かめた）。`/sync-projects` は、PR を出す所まで試しの案件で確かめた。書き込まない形と判定の結果は次のとおり
    - 書き込まない形（dry-run。`--path`）: 足す 0・上書き 0・消す 0・衝突 0・変わらない 311
    - 3 方向の判定（使い捨ての写し）: 0.4.3 の状態に戻すと上書き 2（`git diff` と一致）。案件で 1 件変えると衝突 1
- 11 章: 実際の案件で、担当が表のモデルで動くこと（`/tasks` の表示かセッションの記録で見る）と、`model` を上書きした段上げが通ること
- `fable` が使えないプラン・組織の設定のときの動き
- Actions の claude-code-action で `--model opus` が効くこと
- sonnet に移した担当（`data-architect` を含む）の出力の質と、かかる費用の変わり方
- `/doc-talk`（壁打ち）を人と実際に回したこと。`bin/collect_feedback.py` は要望 0 件の試しのリポジトリでだけ動かした
- `/doc-import`（取り込み）で、人が本物の PowerPoint・Excel で直して保存した文書を取り込んだこと（試しは python-pptx・openpyxl で文字を書き換えた文書で回した。Office で保存すると図形の ID や段落の分かれ方が変わる可能性がある）

<details class="history" markdown="1">
<summary>経緯（いつ、誰の指摘で決めたか）</summary>

| 決めたこと | 日付と指摘 |
|---|---|
| この設計の版 v0.2（オーナーの指示を反映した案） | 作成 2026-12-19 |
| 生成した文書は `deliverables/` に出して Git で管理する | オーナー指示 2026-12-19 |
| 検査の警告を高・中・低に分け、残す理由と格上げを置く。税率のように時期で変わる値には適用期間を持たせる | オーナー承認 2026-12-22 |
| 成果物 ID の付け方の素案 | 2026-12-19 |
| 文書は 2 層で作る | オーナーの方針 2026-12-19 |
| 方式設計書の 6 章に異常とデータの保護 | 2026-12-21 |
| 基本設計書（DOC-D03）は業務ごとに 1 ファイル | 2026-12-20 オーナー指摘「1 業務レベルでまとめて」 |
| 基本設計書の機能仕様・バックエンドの処理・画面の入出力 | 2026-12-21 |
| 担当のモデルの割り当てと段上げ（11 章） | オーナー承認 2026-12-22 |
| 11 章の Claude Code の仕様を公式ドキュメントで確認 | 2026-12-22 |
| 線の重なりの検査を業務フローにも広げる（幹と合流は通す） | 2026-12-22 |
| レビューの工数は発注元・開発側の両方をレビュー指摘表で入力して集計する（2026-12-24 オーナー訂正）。変更の影響の工数（人日）は変更管理台帳の原本にだけ持ち、客先に渡す Excel には出さない。発注元は日程・費用・品質の影響を見て承認する（2027-01-01 オーナー決定。2026-12-24 の「客先に渡す台帳に出して承認する」から変えた）。内部レビュー（受託側の中）の指摘は社内の台帳に分け、客先と共有する台帳と集計に出さない | 2026-12-24 |

</details>

## 13. 汎用版のテスト（CI）

目標は、普段の PR の CI が 10 分以内に終わることである。超えてきたら、`--durations` の出力で重いテストを直すか、`payload/tools/ci_shard.py` の目安の秒（SECONDS）と組の数（SHARDS）を見直す。案件へ配る CI も同じ道具で分けるので、直すのは 1 か所でよい。目安の秒と実測が 2 倍以上・60 秒以上ずれたファイルは、組の job が実行の頁に知らせる（`ci_shard.py --measured`）。

| いつ | workflow | 回すもの |
|---|---|---|
| PR（コードを含む） | `ci.yml` | 決まりの見張り（`quick` の job。`bin/ci_quick.py` の一覧を先に回し、違反を早く知らせる）・根の tests と手順書の HTML の確かめと `spec_check`（`root` の job）・`payload/tests`（6 組に分けて同時に）・Chromium が要るテスト（`html` の job） |
| PR（md と docs/ だけ） | `ci.yml` | 根の tests と手順書の HTML の確かめ。`payload/tests` は飛ばす。`payload`・`payload-infra`・`bin`・`tests`・`.github` の下を変えた PR は全部を回す |
| main への push（PR のマージ） | `ci.yml` | PR と同じもの。取り込みなしで並べてマージした PR どうしの意味の衝突を拾う。落ちたら並べてのマージを止め、直す PR を先に入れる |
| 版を出すだけの PR（版・改版履歴・断片の削除だけ） | `ci.yml` | 根の tests と手順書の HTML の確かめ。`payload/tests` は飛ばす（中身は前の main への push で回っている） |
| 毎晩（JST 2:37）と手で起動 | `nightly.yml` | 全部。LibreOffice・日本語のフォント・Chromium・公開の試しの案件を入れる。落ちたら Issue を立てる（同じ題の open があればコメント） |
| 置き場所に関わる道具を触る PR と手で起動 | `relayout-e2e.yml` | 案件の写しに当てる E2E |

- `ci.yml` のまとめの job `test` は、テストを飛ばしたときも結果を返す。汎用版の main の枝の保護は、必須の検査が `test` だけで、最新との取り込みは求めない（strict でない。2026-12-25 に確かめた）
- PR に積み直すと、同じ PR の古い実行は打ち切る。main の実行と `nightly.yml` は打ち切らない（main は、走っている間に来た push が待ちに入り、待ちの古いものだけが新しいものに置き換わる）
- `changes` の job は `bin/release.py check` で改版履歴の断片と版の決まりを見る。PR は版と改版履歴を触らず `docs/changes/` に断片を置き、区切りで版を出す PR が断片を集める（[docs/changes/README.md](./changes/README.md)）。版と改版履歴の行を取り合わないので、PR は取り込み直さずに並べてマージできる
- 並べてマージする前提は、main の枝の保護が「最新との取り込み」を求めない（strict でない）ことである。GitHub の merge queue は個人の持つリポジトリでは使えないため（公式は組織の持つ公開リポジトリと書く）、main への push の CI で後から拾う

### 13.1 環境に依るテスト

`payload/tests` の目印と、回る場所は次のとおりである。飛んだ理由は `pytest -rs` で出る。

| 目印 | 要るもの | 回る場所 |
|---|---|---|
| `needs_libreoffice` | LibreOffice と日本語のフォント | nightly・手元 |
| `needs_chromium` | Playwright の Chromium | PR（`html` の job）・nightly・手元 |
| `needs_trial` | 公開の試しの案件の clone（ホームの `growthnow-trial-app`） | nightly・手元 |
| `needs_office` | Windows の本物の Office（PowerPoint・Word・Excel） | 手元だけ（CI と nightly では回らない） |
