# GrowthNow ハーネス（汎用版）

受託開発の成果物（要件定義・設計・実装・インフラ）を AI のチームで作るハーネスである。  
この汎用版から案件のリポジトリを作り（`/new-project`）、汎用版を直したら案件へ配る（`/sync-projects`）。  
成果物は人が読む文書として出る。設計を人が承認するまで実装は始まらず、受入と本番への反映も人が承認する。

**手順書のサイト: <https://sas-sasao.github.io/growthnow-harness/>**

| 読む人 | 入口 |
|---|---|
| 案件を進める PM・担当者 | [使う人向け](#使う人向け) |
| 汎用版を直す人・オーナー | [作る人・オーナー向け](#作る人オーナー向け) |

## 使う人向け

何ができる仕組みかは、[1 枚で見る頁](https://sas-sasao.github.io/growthnow-harness/showcase.html)にまとめた。

初めての人は、次の順に読む。

1. [はじめに](https://sas-sasao.github.io/growthnow-harness/guide-start.html): 全体の流れ、準備、案件の作り方
2. [実行手順書](https://sas-sasao.github.io/growthnow-harness/runbook.html): PM 向け・担当者向けの手順と、止まった・エラーが出たときの対処
3. 担当するチームの手順: [要件定義](https://sas-sasao.github.io/growthnow-harness/guide-req.html)・[設計](https://sas-sasao.github.io/growthnow-harness/guide-design.html)・[実装](https://sas-sasao.github.io/growthnow-harness/guide-build.html)・[インフラ](https://sas-sasao.github.io/growthnow-harness/guide-infra.html)・[PJ 管理](https://sas-sasao.github.io/growthnow-harness/guide-pj.html)（[マイグレーション](https://sas-sasao.github.io/growthnow-harness/guide-migration.html)は最初の版で、現行資産の解析と現行仕様の復元まで）

手元で引く頁は、[書き方の決まり](https://sas-sasao.github.io/growthnow-harness/rules.html)・[成果物の形](https://sas-sasao.github.io/growthnow-harness/deliverable-specs.html)・[同期・困ったとき](https://sas-sasao.github.io/growthnow-harness/guide-ops.html)である。

### 使い始める

準備（手元の道具、GitHub の secret）は[はじめにの「準備」](https://sas-sasao.github.io/growthnow-harness/guide-start.html#s-準備)にある。

```bash
git clone https://github.com/SAS-Sasao/growthnow-harness.git
cd growthnow-harness
uv sync
claude            # 起動したら /new-project
```

### 主なコマンド

| 場面 | 打つ所 | コマンド |
|---|---|---|
| 案件を作る | 汎用版 | `/new-project` |
| 案件を回す | 案件 | `/pj` |
| 文書を話しながら直す | 案件 | `/doc-talk` |
| 手で直した文書・議事録・回答を取り込む | 案件 | `/doc-import` |
| 見積を出す | 案件 | `/estimate` |
| 汎用版の直しを案件に配る | 汎用版 | `/sync-projects` |

全部の Skill と何をするかは[Skill の一覧](https://sas-sasao.github.io/growthnow-harness/guide-ops.html#s-Skill-の一覧)にある。

既に案件があり、新しい版を当てるときは `/sync-projects` を使う。依存が増えた版では案件の側でも手順が要る（[依存が増えたとき](https://sas-sasao.github.io/growthnow-harness/guide-ops.html#s-依存が増えたとき-pyproject-toml-は同期しない)）。

### 出る成果物

- 案件の `deliverables/` に工程ごとに出て、GitHub Pages で読む（main がトップ、PR は `pr/{番号}/` にプレビュー）
- 章ごとに図と詳細の表が対になる。同じ原本の YAML から出るので食い違わない
- 自前の様式の文書は HTML と PowerPoint、一覧・台帳と基本設計書・詳細設計書は Excel。公的な様式（IPA・デジタル庁）には Word・Excel で流し込む
- 欠け・古さと見た目の崩れは、機械の検査で見る

文書ごとの形式・中身・検査は[成果物の形](https://sas-sasao.github.io/growthnow-harness/deliverable-specs.html)にある。

## 作る人・オーナー向け

汎用版そのものを直すときに読む。使うだけなら読まなくてよい。

| 頁 | 中身 |
|---|---|
| [ハーネスの設計](https://sas-sasao.github.io/growthnow-harness/harness-design.html) | チームの組み方、成果物 ID、置き場所、同期の仕組み |
| [決定の一覧](https://sas-sasao.github.io/growthnow-harness/owner-decisions.html) | オーナーに判断してほしいことと推奨の案 |
| [後でやること](https://sas-sasao.github.io/growthnow-harness/backlog.html) | 残っている指摘と次の進め方 |
| [知見集](https://sas-sasao.github.io/growthnow-harness/lessons.html) | 作って試して分かったこと |
| [改版履歴](https://sas-sasao.github.io/growthnow-harness/changelog.html) | 版ごとの変更。今の版は [`harness.yaml`](harness.yaml) の `version` |

### 直すとき

ブランチ、テスト、版、PR の決まりは [`CLAUDE.md`](CLAUDE.md) にある。

```bash
uv run pytest -q                              # 管理コマンドのテスト
cd payload && uv sync && uv run pytest -q tests   # 案件に配る道具のテスト
uv run python tools/spec_check.py             # 配る原本の検査（エラー 0 であること）
cd .. && uv run python bin/build_docs.py      # 手順書のサイトを作り直す
```

- 手順書の原本は `docs/*.md`。HTML は生成物で、手で直さない
- サイトの頁の並び・区分・短い名前は `bin/build_docs.py` の先頭の表で決める
- 案件から上がった要望は `uv run python bin/collect_feedback.py --all` で集める
- 直したら `docs/changes/` に改版履歴の断片を置く。版は区切りで `bin/release.py build` が上げる（[docs/changes/README.md](docs/changes/README.md)）。`/sync-projects` で配る

### リポジトリの中身

```text
harness.yaml       何を配るか（sync: 同期で上書きする / template: 作るときに 1 度だけ写す）
bin/               管理コマンド（new_project.py・sync_projects.py・collect_feedback.py・build_docs.py・release.py）
.claude/skills/    汎用版の Skill（new-project・sync-projects）
payload/           案件（アプリ）のリポジトリに配るもの。チーム・Skill・生成器・検査・様式
payload-infra/     インフラのリポジトリに配るもの（IaC は Terraform を仮置き）
docs/              設計と手順書
samples/rfp/       試しの RFP
tests/harness/     管理コマンドのテスト
```

`payload/` の中の主なもの:

| 場所 | 中身 |
|---|---|
| `.claude/agents/` | チームの担当 35（業務分析・非機能・アーキテクト・見積・PM・図・設計・実装・テスト・レビューなど） |
| `.claude/skills/` | `/pj`・`/doc-talk`・各チームと工程の Skill |
| `tools/` | 検査 `spec_check.py`、文書の生成 `render.py`、図 `diagrams.py`、スライド `render_slides.py`、成果物の関連の図 `doc_map.py`、根拠の表し方 `refs.py`、改版履歴 `revisions.py`、見た目の検査 `visual_check.py` など |
| `templates/` | 公的な様式 `public/`、スライドの様式 `slides/`、記載事項の一覧 `checklists/`、アイコン `icons/`、体裁 `style.yaml` |
| `docs/documents.yaml` | 文書の目録（どの文書をどの様式で、どの章に何の図と表を出すか。目的・読む人・引き継ぎ先） |

## 様式とアイコンの出典

- 公的な様式（デジタル庁 DS-120 の要件定義書標準テンプレートほか、IPA 非機能要求グレード 2018）: [`payload/templates/public/NOTICE.md`](payload/templates/public/NOTICE.md)
- アイコン（AWS・Simple Icons）: [`payload/templates/icons/NOTICE.md`](payload/templates/icons/NOTICE.md)

## 確かめていないこと

- GitHub を実際に使う経路（`/new-project` でリポジトリを作る、`/sync-projects` で PR を出す）は、手元の偽のリポジトリでしか試していない
- Mac の Office、Windows のブラウザ（BIZ UDPゴシック入り）での見た目
- ほかは手順書の各頁の「確かめていないこと」と、[ハーネスの設計の 12 章](https://sas-sasao.github.io/growthnow-harness/harness-design.html#s-12-確かめていないこと)にある
