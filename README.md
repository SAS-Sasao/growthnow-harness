# GrowthNow ハーネス（汎用版）

GrowthNow の AI チームの**汎用版**である。ここから案件のリポジトリを作り（`/new-project`）、汎用版を直したら案件へ配る（`/sync-projects`）。

案件のリポジトリでは、AI のチームが RFP から要件定義・設計・実装・インフラまでを回す。チームは要件定義・設計・実装・インフラの 4 つある。成果物は、人が読む文書として出す。自前の様式の文書は HTML と PowerPoint、一覧・台帳は Excel で出し、公的な様式（IPA・デジタル庁）には Word・Excel で流し込む。

| 読むもの | 中身 |
|---|---|
| [実行手順書](https://sas-sasao.github.io/growthnow-harness/runbook.html)（[MD](docs/runbook.md)） | 案件を作ってから回すまでの手順。打つコマンド・聞かれること・Skill の一覧 |
| [汎用版の設計](https://sas-sasao.github.io/growthnow-harness/harness-design.html)（[MD](docs/harness-design.md)） | チームの組み方・成果物 ID・置き場所・同期の仕組み・確かめていないこと |

版: 0.2.0（`harness.yaml`）

---

## 1. 何ができるか

| 場面 | Skill | 中身 |
|---|---|---|
| 案件を作る | `/new-project` | Q&A（リポジトリ名・公開範囲・案件の型・インフラのリポジトリ・Pages に出すか など）で、`payload/` から案件のリポジトリを作る |
| 案件を回す | `/pj` | 入口（初回・改訂・PoC・続き・壁打ち）と範囲を選び、チームを動かす。実行時間の上限は既定 180 分 |
| 文書を直す | `/doc-talk` | 文書を開いて話しながら直す（壁打ち）。直す前と後の画像を見せ、汎用版への要望は `harness-feedback.yaml` に残す |
| 手で直した文書を取り込む | `/doc-import` | 人が PowerPoint・Excel 等で直した文書を `deliverables/_incoming/` に置くと、直しを原本の YAML に戻す案を見せ、承認されたら書き戻して全文書を作り直し、PR に積む |
| 見積を出す | `/estimate` | 単金（役割ごとの単価）と作業日数（画面 1 つ・機能 1 つあたりの日数を WBS の L5 に分けて）を対話で設定し、規模 × 日数 × 単金 で費用を算出して前回との差を見せる。何画面・何機能分の見積かを前提に持つ |
| 汎用版を配る | `/sync-projects` | トピック `growthnow-project` の付いた案件を一覧にし、選んだものに同期の PR を出す。案件で書き換えたファイルは上書きせず衝突として出す |

案件のリポジトリの Skill は 18 個、インフラのリポジトリは `/infra-team` の 1 個、汎用版は上の 2 個（`/new-project`・`/sync-projects`）。一覧は手順書の §7.5。

## 2. 人が読む成果物

案件のリポジトリの `deliverables/` に、工程ごとのフォルダで出る。GitHub Pages で読む（main がトップ、PR は `pr/{番号}/` にプレビュー）。

- **図と詳細の 2 層**: 章ごとに、図（HTML・PowerPoint）と詳細の表が対になる。図は業務フロー・業務の全体の流れ・体制図・ステークホルダーの関係図・アーキテクチャ全体図（技術のアイコンつき）・大日程・ガント・見積と費用など。図の要素は ID で表の行へリンクする。図と表は同じ原本の YAML から出るので食い違わない
- **形式**: PJ 計画書・業務要件定義書・システム要件定義書・方式設計書は HTML と PowerPoint（Word は作らない）。基本設計は一覧（機能・バッチ・画面・帳票・外部 IF・API・エンティティ・CRUD。HTML と Excel）と 1 件 1 ファイルの個別の設計書（機能設計書・画面設計書・IF 設計書など。Excel）の組で、一覧の行から個別のファイルを開く。結合テスト仕様書（基本設計）と単体テスト仕様書（詳細設計。1 機能 1 ファイル）も設計の原本から作る。業務要件の補足に Excel の業務一覧と縦の全体業務フロー。詳細な WBS は Excel（フェーズごとのシート・L1〜L5 の段・予実と遅延・日単位の線表・集計のグラフ）。`render.py` が全部を作り、`render.py --check` が欠け・古さ・記載事項の網羅の残りを止める
- **読みやすさの決まり**: 名前が主・ID は従。人は ID でなく呼び名（「開発側の PM」）。説明の文に ID を並べない。YAML のファイル名・項目名を出さない。前提・制約などは箇条書きの文で、比べる項目だけ表
- **PJ 計画書**: 最初の頁は開発側の PJ の目標と達成基準（発注元の業務の目的とは別）。PJ の運営の部（品質管理・障害管理・エスカレーション・運用保守・課題管理と変更管理・コミュニケーション・構成管理・文書管理。エスカレーションと文書のレビューの流れは図）。WBS は一番上の段だけで詳細は WBS の Excel、決定の記録は要約だけで全件は決定の記録の Excel（分野のプルダウン・フィルタ）、問合せは「全量は問合せ一覧を参照」
- **テストと移行の計画**: 要件定義チームが全体テスト計画書（テストの段と V 字の図・入る条件と出る条件・環境・道具と自動化・不具合の管理・品質の目標〔障害の割合と密度・テストの合格率と最低ライン・非機能の品質〕・日程・成果物）・総合テストの観点表（要件ごとの観点と合否の基準。Excel）・移行計画書（方針・対象・データ移行・リハーサル・切り替えのタイムラインと判断の時刻・切り戻し。移行の全体像の図）を作る。結合テスト・単体テストの仕様書は設計で作る
- **移行の設計**: 設計チームが移行計画書の下に、移行設計書（移行の方式・移すまとまり・変換と洗い替えのルール・コードの読み替え・移行ツールの構成〔抽出・変換・投入・照合〕・手順と移行リハーサル・件数と金額の突き合わせ・切り戻し）・データ移行の対応表（いまの項目 → 新しいエンティティの属性。Excel）・移行ツール設計書（1 ツール 1 ファイルの Excel）を作り、ID でつなぐ
- **システム要件の画面**: 想定の画面一覧（画面数・使う人・端末・載る機能・行き先の画面）と図「使う人 → 画面 → 機能」・画面の遷移図。画面は機能要件の種類に入れず画面一覧に一本化し、共通の画面（メニュー・検索と一覧・照会・マスタ・利用者と権限など）を点検表で足す。設計で確定する
- **機能要件は業務単位**: 業務 → 機能 → 処理概要 の順。複数の業務にまたがる機能は全部の業務に出る（HTML の絞り込み・Excel の業務ごとの列）。システム要件定義書の Excel に 機能要件・画面一覧・画面の遷移・状態のシート
- **データモデル（概念）**（2026-12-20）: ER や DDL に入る前に、業務が扱うデータのまとまり（エンティティ）と関連を俯瞰する文書（`DOC-R04`。HTML と Excel）。主題領域の関係図と主題領域ごとの図（多重度・種類の色と形）、エンティティ一覧（名前が主）、関連の一覧、業務 × エンティティ（CRUD）。基本設計のエンティティ一覧（`DOC-D17`）の出発点
- **大規模はサブシステムごと**（2026-12-20）: アーキテクチャの原本にサブシステムを定義すると、システム要件定義書を全体の版（構成の図・一覧・共通の部分）とサブシステム別の版（`DOC-R02-SS01` …）に分けて作る。定義が無ければ 1 冊。`/req-team --mode 分割` が分け方の対話・割り当ての案・生成まで回す
- **インフラの方針と設計**（2026-12-20）: 要件定義チームがインフラ方針書（`DOC-I01`。環境の役割と段階・クラウドの選定・可用性・バックアップと DR・セキュリティ・運用と監視・コスト・IaC と変更管理を非機能要件を根拠に。図は環境の全体像）を、設計チームがインフラ設計書（`DOC-I02`）と環境一覧（`DOC-I11`）・パラメータシート（`DOC-I12`）を出す。インフラのリポジトリはインフラ設計を写して IaC にする（二重に設計しない）
- **実装のデプロイのモード**（2026-12-20）: `local`（既定。ローカルで実施まで）・`poc`（Vercel + Neon の簡易デプロイまで）・`aws`（AWS へのデプロイ）。`poc`・`aws` はインフラのチームが環境を用意していないとフェーズゲート（`tools/deploy_gate.py`）が止め、先にインフラのリポジトリで `/infra-team --env poc|aws` を回すよう促す。デプロイの後は疎通とエビデンス（URL・アプリの版・インフラの版）を残す
- **成果物 ID**: `DOC-{工程の文字}{番号}`（例 `DOC-R01` 業務要件定義書）。サブシステム別の版は `-SS{番号}` を足す。一覧と凡例は成果物一覧 `DOC-X01`
- **体裁は 1 か所**: 自前の様式は、字体（BIZ UDPゴシック）・色・表の作りを `payload/templates/style.yaml` でそろえる。公的な様式・発注元の様式（案件の `docs/templates/`）は、その様式の体裁を守る
- **見た目の検査**: 生成した文書は撮影して崩れを機械で見る（`tools/visual_check.py`）。手元に Windows の Office があれば本物の PowerPoint・Word・Excel で、無ければ LibreOffice で描く。人の ID・YAML の名が見える、線が箱を横切る、は致命

## 3. このリポジトリの中身

```text
harness.yaml       何を配るか（sync: 同期で上書きする / template: 作るときに 1 度だけ写す）
bin/               管理コマンド（new_project.py・sync_projects.py・collect_feedback.py・build_docs.py）
.claude/skills/    汎用版の Skill（new-project・sync-projects）
payload/           案件（アプリ）のリポジトリに配るもの。チーム・Skill・生成器・検査・様式
payload-infra/     インフラのリポジトリに配るもの（IaC は Terraform を仮置き）
docs/              設計と手順書（MD が原本。HTML は bin/build_docs.py で作る）
samples/rfp/       試しの RFP
tests/harness/     管理コマンドのテスト
```

`payload/` の中の主なもの:

| 場所 | 中身 |
|---|---|
| `.claude/agents/` | チームの担当 30（業務分析・ステークホルダー・非機能・アーキテクト・見積・PM・図の担当・設計・実装・テスト・レビュー など） |
| `.claude/skills/` | `/pj`・`/doc-talk`・各チームと工程の Skill |
| `tools/` | 検査 `spec_check.py`・文書の生成 `render.py`・図 `diagrams.py`・スライド `render_slides.py`・成果物の関連の図 `doc_map.py`・根拠の表し方 `refs.py`・改版履歴 `revisions.py`・見た目の検査 `visual_check.py` など |
| `templates/` | 公的な様式 `public/`・スライドの様式 `slides/`・記載事項の一覧 `checklists/`・アイコン `icons/`・体裁 `style.yaml` |
| `docs/documents.yaml` | 文書の目録（どの文書をどの様式で、どの章に何の図と表を出すか。各文書の目的・読む人・引き継ぎ先〈成果物の関連の図〉） |

## 4. 使い始める

準備（手元の道具・GitHub の secret）は手順書の §2 にある。

```bash
git clone https://github.com/SAS-Sasao/growthnow-harness.git
cd growthnow-harness
uv sync
claude            # 起動したら /new-project
```

### 既存の案件に新しい版を当てるとき

汎用版で `/sync-projects` を実行し、出た同期の PR を案件でマージする。`pyproject.toml` は同期しないので、依存が増えた版では案件のリポジトリで次も打つ（手順書の §7.1）。

```bash
uv add --dev playwright==1.66.1 pymupdf==2.3 python-pptx==1.0.2
uv run playwright install chromium
```

`docs/lists.yaml`・`docs/00-project/harness-feedback.yaml` が案件に無ければ、`payload/docs/` から写す。

## 5. 汎用版を直すとき

```bash
uv run pytest -q                              # 管理コマンドのテスト
cd payload && uv sync && uv run pytest -q tests   # 案件に配る道具のテスト
uv run python tools/spec_check.py             # 配る原本の検査（エラー 0 であること）
cd .. && uv run python bin/build_docs.py      # 手順書・設計の HTML を作り直す
```

- 案件から上がった要望は `uv run python bin/collect_feedback.py --all` で集める
- 直したら `harness.yaml` の `version` を上げ、`/sync-projects` で配る

## 6. 様式とアイコンの出典

- 公的な様式（デジタル庁 DS-120 の要件定義書標準テンプレート ほか、IPA 非機能要求グレード 2018）: `payload/templates/public/NOTICE.md`
- アイコン（AWS・Simple Icons）: `payload/templates/icons/NOTICE.md`

## 7. 確かめていないこと

- GitHub を実際に使う経路（`/new-project` でリポジトリを作る・`/sync-projects` で PR を出す）は、手元の偽のリポジトリでしか試していない
- Mac の Office、Windows のブラウザ（BIZ UDPゴシック入り）での見た目
- ほかは手順書の §9 と設計の §11
