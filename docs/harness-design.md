# 汎用版ハーネスの設計（v0.2）

| 項目 | 内容 |
|---|---|
| 作成日 | 2026-12-19 |
| 種別 | 設計（案。オーナーの指示を反映したもの） |
| 原本 | cc-sier インプリメント設計 08「エージェントチームとハーネス」・09「BDD のループ」 |
| 試した案件 | growthnow-trial-app（架空の医療機器の卸の販売管理） |

汎用版が何を配り、案件のリポジトリでチームがどう動くかの設計である。手順は[実行手順書](./runbook.md)に書く。

## 1. 汎用版と案件のリポジトリ

- 汎用版（このリポジトリ）で `/new-project` を実行し、案件のリポジトリを作る。リポジトリ名・公開か非公開か・インフラのリポジトリを作るかは、実行時に聞く
- 案件の作業は、案件のリポジトリのチームで行う
- 汎用版を直したら `/sync-projects` で同期する。当てるリポジトリは選ぶ。同期は PR で出し、マージは人
- 何を配るか（同期で上書きするもの・作るときに 1 度だけコピーするもの）は `harness.yaml`
- 案件のリポジトリはアプリ（`payload/`）とインフラ（`payload-infra/`）の 2 つ（08 §9.1）

## 2. 入口は 1 つ（`/pj`）、実行のモードは Q&A で人が選ぶ

`/pj` を起動したら、メタ情報だけを AskUserQuestion で聞く（1 回 4 問まで。推す案を先頭に置く）。

| # | 問い | 選択肢（先頭が既定） | 既定の出し方 |
|---|---|---|---|
| Q1 | 入口 | 初回 / 改訂 / PoC | 関門のタグと原本の YAML が無ければ初回、あれば改訂 |
| Q2 | どのチームまで進めるか | 要件定義まで / 設計まで / 実装まで / インフラ（環境・デプロイ）まで | 前回の実行の記録で止まったところの次 |
| Q3 | 環境 | PoC は Vercel + Neon / AWS まで作る / 環境は作らない | Q2 がインフラまでのときだけ聞く |
| Q4 | 入力と上限 | 前回と同じ / 入力のパスを指定する | RFP・問合せの回答（Excel）・議事録のパス。改訂ならどの回答か。実行時間の上限（**既定 180 分**）もここで聞く |

- 答えは実行の記録（§6）に残し、次の起動の既定にする
- Actions など人がいないときは、Issue のひな形の項目か `/pj` の引数で受け取る。足りなければ聞かずに止め、`loop:blocked` を付ける
- チームの Skill（`/req-team` など）を直接起動したときも、同じ Q&A を出す

## 3. 入口ごとの動き

| 入口 | 起点 | 動き |
|---|---|---|
| 初回 | RFP・入力 | 全部を作る |
| 改訂 | 問合せの回答・議事録・上流の版の更新 | `tools/impact.py` で変わった ID と影響する範囲を出し、そこだけ直す。要件 → 設計 → テスト（シナリオ・パターン・単体テスト仕様）→ 実装 → インフラの順に伝える |
| PoC | 要件定義の途中で画面の動きを見せたい | 凍結していない仕様で、一部の機能だけを `poc/` に作り、Vercel + Neon に出す。顧客の反応は要望と決定として要件に戻す。`poc/` のコードを本体へ持ち上げるかは人が決める |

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
    - {doc: DOC-REQ-SYS, part: "3"}
    - {doc: DOC-NFR-GRADE, part: "1"}
  used_by: [system-architect, 設計チーム]
items:
  - ...
```

- `docs/documents.yaml` が文書の目録。文書ごとに名前・形式（html・docx・xlsx）・様式（章立て）を持つ
- `tools/render.py` は目録の章の順に、その章を指す YAML を集めて文書にする。逆向きの目次（文書 → 章 → 元の YAML）も出す
- spec-check: `meta` が無い・`renders_to` が空・目録に無い文書や章を指す → 警告（承認のタグを打つときはエラー）
- 生成した文書（HTML・Word・Excel）は `docs/rendered/` に出し、**Git で管理する**（オーナー指示 2026-12-19）。`render.py --check` で HTML が原本と合っているかを見る
- Word・Excel は公的な様式にも流し込む: デジタル庁 DS-120（要件定義書標準テンプレート・PJ 計画書・WBS・課題管理）と IPA 非機能要求グレード 2018 の活用シート。様式のファイルは今回は例外で `templates/public/` にコミットし、出典・使用条件・加工した旨を `NOTICE.md` に書く
- 案件の `docs/templates/` に様式のファイルと対応表 `templates.yaml` を置けば、その様式に流し込む（同じ文書なら公的な様式より優先。様式にしか無い文書も足せる）。対応表の見出し・シート・列が様式に無ければ、生成と検査（X1）で警告する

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
- 問合せが「回答済み」になったら決定を 1 件起こし、問合せの `reflected_to` に DC を書く
- spec-check: DC の参照と `affects` の ID が実在するか。回答済みの問合せに決定が無ければ警告

**実行の記録**（`docs/00-project/runs/`、Git に残す）: チーム・入口・Q&A の答え・きっかけ・読んだ版（タグ）・直した ID・結果（検査とレビューの点）・PR。hooks の `.claude/run-log/` は手元だけの記録で、こちらとは別。

## 7. 技術選定の段

| チーム | 担当 | やること |
|---|---|---|
| 要件定義 | `system-architect` | アーキテクチャ全体図（`03-system/architecture.yaml`。層・部品・流れ）と、技術スタックの**案**（`03-system/tech-stack.yaml`。候補・選んだ理由・捨てた案・つながる要件の ID） |
| 設計 | `system-architect` | 設計に合わせて技術スタックを**確定**する（`02-design/00-architecture/tech-stack.yaml`）。決めたことは決定の記録へ |
| 実装 | `env-engineer` | 開発を始める前に環境を用意する（Dockerfile・`compose.yaml`・`.devcontainer/`・起動の手順）。確定した技術スタックだけを読む |

既定（理由が無い限り変えない。変えるときは理由を決定の記録に書く）:
- 開発の環境は Ubuntu（Linux）と Docker
- RDB は PostgreSQL
- それ以外は要件に合わせて選び、選んだ理由を BR・NF の ID につなぐ

## 8. インフラのチーム（インフラのリポジトリ）

| 担当 | やること |
|---|---|
| `infra-architect` | 確定した技術スタックと非機能要件から、環境の設計（`infra.yaml`）を書く。PoC は Vercel + Neon、本番は AWS |
| `iac-engineer` | IaC を書く（`envs/`・`modules/`）。何で書くかは cc-sier の N41 で未決のため、Terraform を仮置きにする |
| `infra-reviewer` | plan の差分を、セキュリティ・コスト・壊す変更の観点で見る（読むだけ） |
| `deploy-engineer` | workflow を書き、反映の結果を確かめる（疎通・ヘルスチェック） |

- 反映は Actions だけが行う。AI に書き込みの鍵は渡さない（OIDC・secret は workflow の中だけ）
- PoC（Vercel + Neon）は自律で反映まで進めてよい。AWS は plan までを自律で進め、反映は環境ごとの人の承認（GitHub の environment）を通す
- 手元で `terraform apply`・`terraform destroy`・`vercel --prod` は hooks が止める

## 9. 画面（UI/UX）

- `ux-designer` と、画面を実装するときの担当は、Skill `frontend-design`（Plugin `frontend-design@claude-plugins-official`）に従う。決まりきった見た目（同じ角丸のカードの並び・飾りのグラデーション・全て大文字のラベルなど）を避ける
- 画面の項目と動きの原本は設計の YAML（`specs/design/{業務}/screens/`）。`frontend-design` は見た目の選び方の指針
- `.claude/settings.json` の `enabledPlugins` で有効にし、Actions は claude-code-action の `plugins` で入れる

## 10. チームの終わり方

各チームの最後の段で、検査（spec-check）→ 人が読む形の生成（`tools/render.py`）→ コミット → push → PR（ドラフト）まで進める。PR の本文には、検査の結果・レビューの点・問合せと未決・確かめていないことを書く。マージと関門のタグは人。

## 11. 確かめていないこと

- Agent Teams でチームメイトとして動かしたとき、hooks の入力に `agent_type` が入るか
- Plugin をプロジェクトの設定で有効にしたとき、clone した人の手元で `claude plugin install` を別に要するか（公式ドキュメントでは要る。手元では未実行）
- Terraform の Neon のプロバイダの扱い（公式のものがあるかは未確認）
- `/sync-projects` の 3 方向の判定を、実際の案件のリポジトリで回したこと
