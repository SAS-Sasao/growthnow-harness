# はじめに（全体の流れ・準備・案件の作り方）

汎用版から案件のリポジトリを作り、`/pj` で AI のチームを動かし始めるまでの手順である。チームごとの手順は、下の「チームの一覧と読む順」の各頁にある。

| 項目 | 内容 |
|---|---|
| 対象 | 汎用版（版は[改版履歴](./changelog.md)） |
| 読む人 | 案件を始める PM |
| 関連 | [手順書の入口](./runbook.md)・[汎用版ハーネスの設計](./harness-design.md) |

打つ場所は枠の見出しで分ける。

| 枠の見出し | 打つ所 | 行頭の記号（打たない） |
|---|---|---|
| **ターミナル** | Ubuntu（WSL 可）のシェル | `$` |
| **Claude Code** | ターミナルで `claude` を起動した後の入力欄 | `>` |

枠の右上の「コピー」で、打つ文字だけを写せる。

## ハーネスの全体図

### 全体の動き

案件の流れ（RFP の受け取りから移行・切り替えまで）に、チーム・入口のコマンド・主な成果物・人の確認を並べた。下の段は、汎用版のリポジトリと案件のリポジトリの行き来である。

<p class="fig"><a href="./img/harness-overview.svg"><img src="./img/harness-overview.svg" alt="ハーネス全体の動きの図" style="width:100%;height:auto"></a></p>

色の意味は全部の図でそろえてある（青 = 入口・段、緑 = 担当・チーム、橙 = 道具・検査、紫 = hooks、赤 = 人、灰 = 成果物）。破線は案（未実装）。◆ は model が opus の担当。図をクリックすると原寸で開く。

### 使う場面

どういう場面で使うかを、入口のコマンド → チーム → できること の 1 行で並べた。

<p class="fig"><a href="./img/harness-scenes.svg"><img src="./img/harness-scenes.svg" alt="使う場面の図" style="width:100%;height:auto"></a></p>

各チームの中身（担当・Skill・hooks・道具）の図は、チームごとの頁にある。

## このハーネスでできること

- 汎用版から案件のリポジトリ（アプリ・インフラ）を作る（`/new-project`）
- 案件のリポジトリの入口 `/pj` から、要件定義・設計・実装・インフラの AI のチームを順に動かす
- 人が読む成果物（HTML・PowerPoint・Excel・Word）を原本の YAML から作り、GitHub Pages で読む
- 人のフェーズゲート（要件の確認・設計の承認・受入）を越えないと、次のチームは動かない
- 汎用版を直したら、案件のリポジトリへ PR で配る（`/sync-projects`。[汎用版の同期と Skill の一覧](./guide-ops.md)）

## PM が見る要点

| 見る点 | 内容 |
|---|---|
| いつ回すか | 案件の始めに 1 回（`/new-project`）。その後の作業は `/pj` から回す |
| 次へ進む条件 | 案件のリポジトリができ、フォルダを信頼し、`/pj` が起動できる |
| PM が判断する所 | 公開範囲・Pages の公開・案件の型・インフラのリポジトリの同時作成。dry-run の結果を見て実行する |

## 担当者の早見表

| やりたいこと | コマンド・操作 | この頁の節 |
|---|---|---|
| 手元の道具を確かめる | `gh auth status`・`uv --version` など | [手元](#s-手元) |
| フォルダを信頼する | `claude` を 1 回起動する | [手元](#s-手元) |
| ヘッドレスでチームを回す | `claude -p` に `--allowedTools` | [手元](#s-手元) |
| Agent Teams を使う | `.claude/settings.local.json` | [Agent Teams（使うときだけ）](#s-Agent-Teams-使うときだけ) |
| secret と変数を登録する | GitHub の設定 | [GitHub の secret と変数](#s-GitHub-の-secret-と変数) |
| 案件のリポジトリを作る | 汎用版で `/new-project` | [案件のリポジトリを作る（/new-project）](#s-案件のリポジトリを作る-new-project) |
| 案件を回し始める | 案件で `/pj` | [案件を回す（/pj）](#s-案件を回す-pj) |
| 問いに引数で答える | `/pj --mode 初回 --until req --input {パス}` | [聞かれること](#s-聞かれること) |

## チームの一覧と読む順

| 順 | 頁 | チーム | 状態 |
|---|---|---|---|
| 1 | この頁 | はじめに | 実装済 |
| 2 | [PJ 管理チーム](./guide-pj.md) | 提案書・PJ 運営ガイドライン・PJ 計画・WBS と見積・計画の見直し | **未実装（現時点の案）**。見積の算出（`/estimate`）だけ今ある |
| 3 | [要件定義チーム](./guide-req.md) | 要件定義書一式・人が読む成果物・壁打ち・取り込み | 実装済 |
| 4 | [設計チーム](./guide-design.md) | 基本設計・詳細設計・テストの仕様・AI 用の設計書 | 実装済 |
| 5 | [実装チーム](./guide-build.md) | 環境の用意・実装のループ・デプロイ・PoC | 実装済（Actions は一度も動かしていない） |
| 6 | [インフラ](./guide-infra.md) | インフラのリポジトリでの IaC・plan・反映 | 実装済（Actions は一度も動かしていない） |
| 7 | [マイグレーションチーム](./guide-migration.md) | 現行資産の解析・移行の照合・トレーサビリティマトリックス | **未実装（現時点の案）** |
| 8 | [汎用版の同期・Skill の一覧・困ったとき](./guide-ops.md) | 汎用版の担当・全員 | 実装済 |

順は案件を進める順である。PJ 管理チームは、決まっている範囲では要件定義チームより前に回す（[PJ 管理チームの頁](./guide-pj.md)）。

## 入口のコマンド

| 打つ場所 | コマンド | 何をするか |
|---|---|---|
| 汎用版のリポジトリ | `/new-project` | 案件のリポジトリを作る |
| 案件のリポジトリ | `/pj` | 案件を回す入口。入口（初回・改訂・PoC・続き・壁打ち）と、どこまで進めるかを聞かれる |
| 汎用版のリポジトリ | `/sync-projects` | 汎用版の改善を案件へ配る |

## 全体の流れ

| # | どこで・誰が | 何をする | コマンド |
|---|---|---|---|
| 1 | 汎用版・PM | 案件のリポジトリを作る | `/new-project` |
| 2 | 案件（アプリ）・PM | 要件定義を回す | `/pj`（入口: 初回、範囲: 要件定義まで） |
| 3 | 案件（アプリ）・PM | 要件定義が一通りできたかを確かめる（足りなければ設計チームは止まる）。客先の承認の記録を残したいときだけタグ `req/vN` を打つ（任意） | `spec_check.py --ready design`（タグは Actions の `req-release`） |
| 4 | 案件（アプリ）・設計の担当 | 設計を回す | `/pj`（範囲: 設計まで） |
| 5 | GitHub・PM・業務の担当 | 設計を承認し、仕様書を凍結する（タグ `spec/vN`） | Actions の `spec-release` |
| 6 | 案件（アプリ）・Actions | 環境を用意し、実装のループを回す | Issue にラベル `loop:run` |
| 7 | 案件（インフラ）・インフラの担当 | 環境を作り、反映する | `/infra-team` |
| 8 | GitHub・PM | 受入（E2E のエビデンスを見て PR を承認する） | PR の承認 |
| 9 | 案件・PM | 回答・議事録が来たら直す（2 回目以降） | `/pj`（入口: 改訂） |
| 10 | 汎用版・汎用版の担当 | 汎用版の改善を案件へ配る | `/sync-projects` |

人のフェーズゲート（3・5・8）を越えないと、次のチームは動かない。タグを打てるのは workflow だけで、手で打つと hooks と設定が止める。

## 準備

### 手元

<div class="steps" markdown="1">

1. 下の表の道具をそろえる。
2. 案件のリポジトリを clone するたびに、依存と Plugin `frontend-design` を入れる。
3. 対話の `claude` を 1 回起動し、フォルダを信頼するかの確認で「信頼する」を選ぶ。

</div>

| もの | 確かめ方 | 備考 |
|---|---|---|
| Ubuntu（WSL 可） | `uname -a` | 開発の既定は Ubuntu と Docker |
| git・GitHub CLI | `gh auth status` | リポジトリを作る・PR を出すのに使う |
| uv | `uv --version` | Python 3.12 と検査の道具を入れる |
| Claude Code | `claude --version` | |
| Docker | `docker compose version` | 実装の前に `env-engineer` が環境を作る |
| Plugin `frontend-design` | `claude plugin install frontend-design@claude-plugins-official --scope project` | 案件のリポジトリを clone するたびに 1 回。設定で有効にしてあっても、手元に入れないと使えない |

<div class="check" markdown="1">

- 信頼していないフォルダでは、ヘッドレス（`claude -p`）のとき `.claude/settings.json` の許可が無視される

</div>

<details class="note" markdown="1">
<summary>補足: まとめて確かめる・clone した直後のコマンド</summary>

```bash 手元（どこでも）
uname -a
gh auth status
uv --version
claude --version
docker compose version
```

```bash 案件のリポジトリ（clone した直後に 1 回）
cd ~/{name}
uv sync
claude plugin install frontend-design@claude-plugins-official --scope project
claude                                  # 起動したら「信頼する」を選び、/exit で抜ける
```

</details>

### ヘッドレス（`claude -p`）で回すとき

<p class="scene" markdown="1">場面: 画面で答えずに、チームを回したい。</p>

<div class="steps" markdown="1">

1. 先に一度、対話で開いてフォルダを信頼しておく。
2. 統括は opus で回すので、`claude -p` に `--model opus` を付ける。担当のモデルは担当の定義のとおりで、指定しない。
3. 環境変数 `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1` と `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0` を付ける。付けないと、統括の手番が終わってから 10 分で裏の担当が打ち切られ、途中の変更が残る。全体の上限は `timeout` で持つ。
4. 信頼していないフォルダで回すときは、`--allowedTools` に `.claude/settings.json` の許可と同じもの（少なくとも `git add`・`git commit`・`git push`・`uv run python tools/*`。PR は `tools/gh_rest.py` で出す）を渡す。

</div>

<div class="check" markdown="1">

- 信頼していないフォルダでは許可（`permissions.allow`）だけが無視される。hooks は動くので、検査や生成は進んでも最後のコミットで権限の確認が出て止まる。ヘッドレスでは答える人がいない

</div>

<details class="note" markdown="1">
<summary>補足: 許可を渡して回すコマンド</summary>

```bash 案件のリポジトリ（信頼していないフォルダでヘッドレスで回すとき）
CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1 CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0 \
timeout 10800 claude -p "{頼むこと}" --model opus --permission-mode acceptEdits --max-turns 400 \
  --allowedTools "Bash(uv run python tools/*)" "Bash(git add *)" "Bash(git commit *)" "Bash(git push origin *)"
```

</details>

### Agent Teams（使うときだけ）

手元だけの設定 `.claude/settings.local.json`（Git に入れない）に書く。

```json .claude/settings.local.json
{ "env": { "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS": "1" } }
```

使わないときは、チームの Skill が同じ名前の Subagent を順に呼んで動く。

### GitHub の secret と変数

| 名前 | 種類 | どこで | 何に使う |
|---|---|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` | secret | アプリ | 実装のループ（`build-loop`）。手元で `claude setup-token` を実行して作る |
| `VERCEL_TOKEN` | secret | アプリ・インフラ | PoC の反映（名前は仮） |
| `VERCEL_ORG_ID`・`VERCEL_PROJECT_ID` | 変数 | アプリ | PoC の反映（名前は仮） |
| `NEON_API_KEY` | secret | アプリ・インフラ | PoC の DB（名前は仮） |
| `NEON_PROJECT_ID` | 変数 | アプリ | PoC の DB（名前は仮） |
| AWS のロールの ARN | 変数 | インフラ | OIDC で AWS に入る。長期の鍵は置かない |
| `AWS_DEPLOY_ROLE_ARN` | 変数（environment `production`） | アプリ | 実装チームのデプロイのモード `aws`（workflow `deploy`）が OIDC で引き受けるデプロイのロール（名前は仮。環境の記録の `github` で変えられる） |
| environment `poc`・`production` | 環境 | アプリ | workflow `deploy` の PoC・AWS の job。`production` は人の承認 |
| environment `production` | 環境 | インフラ | AWS への反映の前に、人の承認を求める |

## 案件のリポジトリを作る（`/new-project`）

<p class="scene" markdown="1">場面: 案件のリポジトリがまだ無い。</p>

<div class="steps" markdown="1">

1. 汎用版のリポジトリを最新にして `claude` を起動する。
2. `/new-project` を打つ。
3. 下の問いに答える。
4. dry-run が見せる、作る場所・配るファイルの件数・置き換える値を確かめ、よければ実行する。

</div>

```claude 汎用版のリポジトリ
/new-project
```

| 問い | 選択肢（先頭が既定） |
|---|---|
| リポジトリ名 | `{案件}-app` の形（owner は既定 `SAS-Sasao`） |
| 公開範囲 | 非公開 / 公開 |
| 案件の型 | standard（新規・フルスクラッチ）/ migration（既存システムの置き換え） |
| インフラのリポジトリ | 後で作る / 同時に作る（`{名前}-infra`） |
| 文書を Pages に出すか | 出さない（非公開なら推す）/ 出す（公開なら推す） |
| 案件の名前・発注元の呼び方・clone 先 | 自由入力（顧客は記号を推す） |

<div class="auto" markdown="1">

答えを復唱し、dry-run を見せてから、次のものを作る。聞くのはメタ情報だけで、要件の中身は案件のリポジトリの `/pj` で聞く。

- GitHub のリポジトリ（トピック `growthnow-project` 付き）と、ラベル（`team:*`・`gate:*`・`loop:*` など）
- 担当・Skill・hooks・検査・Actions 一式と、案件の情報を入れた `CLAUDE.md`・`project.yaml`
- `.harness/lock.yaml`（どの版の汎用版から作ったかと、配ったファイルの記録。手で直さない）

</div>

<div class="check" markdown="1">

- 公開なら、顧客名と実際の案件の情報は入れない
- 非公開でも Pages のサイトは公開になることがある

</div>

<details class="note" markdown="1">
<summary>補足: 汎用版の取得と、コマンドで直接作る形</summary>

```bash 汎用版のリポジトリ
git clone https://github.com/SAS-Sasao/growthnow-harness.git ~/growthnow-harness   # 初回だけ
cd ~/growthnow-harness
git pull
uv sync
claude
```

```bash 汎用版のリポジトリ
uv run python bin/new_project.py --payload app --repo SAS-Sasao/{name} --visibility private --pages off \
  --dest ~/ --var PROJECT_NAME={案件の名前} --var CUSTOMER={発注元の呼び方} \
  --var PROJECT_TYPE=standard --var INFRA_REPO= --dry-run
```

</details>

## 案件を回す（`/pj`）

<p class="scene" markdown="1">場面: 案件のリポジトリができた。ここからの作業は、すべて案件のリポジトリのチームで行う。</p>

<div class="steps" markdown="1">

1. 案件のリポジトリを最新にして `claude --model opus` で起動する（起動済みなら `/model opus`。統括は opus で回す）。
2. 開いたときの表示を読む。そのまま対応させるなら「進めて」と打つ（[案件リード](./guide-lead.md)）。
3. 回し方を決めて始めるなら `/pj` を打ち、下の問いに答える。

</div>

```claude 案件のリポジトリ
/pj
```

### 聞かれること

| 問い | 選択肢（先頭が既定） | 既定の出し方 |
|---|---|---|
| 入口 | 初回 / 改訂 / PoC / 続き / 壁打ち | フェーズゲートのタグと原本の YAML が無ければ初回。選択肢は一度に 4 つまでなので、当てはまらないものを 1 つ外して出る（外れたものも「その他」に書けば選べる） |
| どこまで進めるか | 要件定義まで / 設計まで / 実装まで / インフラまで | 前回の実行で止まったところの次 |
| 環境 | PoC は Vercel + Neon / AWS まで作る / 作らない | 「インフラまで」のときだけ聞かれる |
| 入力と上限 | 前回と同じ / パスを指定する | RFP・問合せの回答（Excel）・議事録のパス。実行時間の上限は**既定 180 分** |

<div class="auto" markdown="1">

答えは `docs/00-project/runs/` に実行の記録として残り、次に起動したときの既定になる。

</div>

引数で渡せば聞かれない。

```claude 案件のリポジトリ
/pj --mode 初回 --until req --input samples/rfp/xxx.md --limit 180
```

<details class="note" markdown="1">
<summary>補足: 端末で最新にするコマンド</summary>

```bash 案件のリポジトリ
cd ~/{name}
git pull
claude
```

</details>

## 見本

この頁の手順で作る案件の例が、試しの案件である。見本は試しの案件（架空の医療機器の卸の販売管理。公開リポジトリ）の成果物である。要件はブランチ `req/2026-12-19-medical-sales`、設計はブランチ `design/2026-12-21-first` にある。

| ID | 名前 | 見本（GitHub のファイル画面） |
|---|---|---|
| — | 成果物一覧（入口） | [index.html（HTML のソース表示）](https://github.com/SAS-Sasao/growthnow-trial-app/blob/req/2026-12-19-medical-sales/deliverables/index.html)・[成果物一覧の Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/req/2026-12-19-medical-sales/deliverables/DOC-X01_%E6%88%90%E6%9E%9C%E7%89%A9%E4%B8%80%E8%A6%A7.xlsx) |

`/new-project` が作る案件のリポジトリの中身（`CLAUDE.md`・`project.yaml`・`.harness/lock.yaml` など）の見本は、[試しの案件のリポジトリ](https://github.com/SAS-Sasao/growthnow-trial-app)で見られる。

## 確かめていないこと

- ヘッドレスで `--allowedTools` を渡したとき、信頼していないフォルダでもコミットと PR まで止まらずに通るか（2026-12-21 に止まったのは渡さずに回した回。渡した回は試していない）
- GitHub を実際に使う経路（`/new-project` でリポジトリを作る・`/sync-projects` で PR を出す）は、手元の偽のリポジトリでしか試していない
- Agent Teams でチームメイトとして動かしたとき、hooks の入力に `agent_type` が入るか
- 見本のリンクは GitHub のファイル画面である。HTML は描画されずソースで出る。試しの案件の Pages の公開 URL は確かめていない

<details class="history" markdown="1">
<summary>経緯（いつ、何があって決めたか）</summary>

- この頁は、旧 実行手順書から分割した（2026-12-21）
- 実例（2026-12-21、試しの案件の設計チームの初回）: 段 1〜7 とレビューは終わったが、`git add` が権限の確認で止まり、実行の記録の結果が「止めた（人を呼ぶ）」・PR が無しになった（設計の中身で止まったのではない。コミット・push・draft の PR は後から別に出した）

</details>
