# 実行手順書

| 項目 | 内容 |
|---|---|
| 作成日 | 2026-12-19 |
| 対象 | 汎用版 0.2.0 |
| 読む人 | 案件を始める PM・設計の担当・インフラの担当 |
| 関連 | [汎用版ハーネスの設計](./harness-design.md) |

この手順書は、汎用版から案件のリポジトリを作り、AI のチーム（要件定義・設計・実装・インフラ）を動かすまでの手順をまとめたものである。各コマンドで何を聞かれ、何が出来るかを順に書く。

打つ場所は枠の見出しで分ける。**ターミナル**は Ubuntu（WSL 可）のシェルで打つもの（行頭の `$` は打たない）。**Claude Code** は、ターミナルで `claude` を起動した後の入力欄で打つもの（行頭の `>` は打たない）。枠の右上の「コピー」で、打つ文字だけを写せる。

## 1. 全体の流れ

| # | どこで | 誰が | 何をする | コマンド |
|---|---|---|---|---|
| 1 | 汎用版 | PM | 案件のリポジトリを作る | `/new-project` |
| 2 | 案件（アプリ） | PM | 要件定義を回す | `/pj`（入口: 初回、範囲: 要件定義まで） |
| 3 | GitHub | PM | 要件を承認する（タグ `req/vN`） | Actions の `req-release` |
| 4 | 案件（アプリ） | 設計の担当 | 設計を回す | `/pj`（範囲: 設計まで） |
| 5 | GitHub | PM・業務の担当 | 設計を承認し、仕様書を凍結する（タグ `spec/vN`） | Actions の `spec-release` |
| 6 | 案件（アプリ） | Actions | 環境を用意し、実装のループを回す | Issue にラベル `loop:run` |
| 7 | 案件（インフラ） | インフラの担当 | 環境を作り、反映する | `/infra-team` |
| 8 | GitHub | PM | 受入（E2E のエビデンスを見て PR を承認する） | PR の承認 |
| 9 | 案件 | PM | 回答・議事録が来たら直す（2 回目以降） | `/pj`（入口: 改訂） |
| 10 | 汎用版 | 汎用版の担当 | 汎用版の改善を案件へ配る | `/sync-projects` |

人の関門（3・5・8）を越えないと、次のチームは動かない。タグを打てるのは workflow だけで、手で打つと hooks と設定が止める。

## 2. 準備

### 2.1 手元

| もの | 確かめ方 | 備考 |
|---|---|---|
| Ubuntu（WSL 可） | `uname -a` | 開発の既定は Ubuntu と Docker |
| git・GitHub CLI | `gh auth status` | リポジトリを作る・PR を出すのに使う |
| uv | `uv --version` | Python 3.12 と検査の道具を入れる |
| Claude Code | `claude --version` | |
| Docker | `docker compose version` | 実装の前に `env-engineer` が環境を作る |
| Plugin `frontend-design` | `claude plugin install frontend-design@claude-plugins-official --scope project` | 案件のリポジトリを clone するたびに 1 回。設定で有効にしてあっても、手元に入れないと使えない |

道具が揃っているかは、まとめて次で確かめられる。

```bash 手元（どこでも）
uname -a
gh auth status
uv --version
claude --version
docker compose version
```

案件のリポジトリを初めて開くときは、対話の `claude` を 1 回起動し、フォルダを信頼するかの確認で「信頼する」を選ぶ。信頼していないフォルダでは、ヘッドレス（`claude -p`）のとき `.claude/settings.json` の許可が無視される。

```bash 案件のリポジトリ（clone した直後に 1 回）
cd ~/{name}
uv sync
claude plugin install frontend-design@claude-plugins-official --scope project
claude                                  # 起動したら「信頼する」を選び、/exit で抜ける
```

### 2.2 Agent Teams（使うときだけ）

手元だけの設定 `.claude/settings.local.json`（Git に入れない）に書く。

```json .claude/settings.local.json
{ "env": { "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS": "1" } }
```

使わないときは、チームの Skill が同じ名前の Subagent を順に呼んで動く。

### 2.3 GitHub の secret と変数

| 名前 | 種類 | どこで | 何に使う |
|---|---|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` | secret | アプリ | 実装のループ（`build-loop`）。手元で `claude setup-token` を実行して作る |
| `VERCEL_TOKEN` | secret | アプリ・インフラ | PoC の反映（名前は仮） |
| `VERCEL_ORG_ID`・`VERCEL_PROJECT_ID` | 変数 | アプリ | PoC の反映（名前は仮） |
| `NEON_API_KEY` | secret | アプリ・インフラ | PoC の DB（名前は仮） |
| `NEON_PROJECT_ID` | 変数 | アプリ | PoC の DB（名前は仮） |
| AWS のロールの ARN | 変数 | インフラ | OIDC で AWS に入る。長期の鍵は置かない |
| environment `production` | 環境 | インフラ | AWS への反映の前に、人の承認を求める |

## 3. 案件のリポジトリを作る（`/new-project`）

汎用版のリポジトリで `claude` を起動し、`/new-project` を実行する。聞かれるのはメタ情報だけで、要件の中身は聞かれない（それは案件のリポジトリの `/pj` で聞かれる）。

```bash 汎用版のリポジトリ
git clone https://github.com/SAS-Sasao/growthnow-harness.git ~/growthnow-harness   # 初回だけ
cd ~/growthnow-harness
git pull
uv sync
claude
```

```claude 汎用版のリポジトリ
/new-project
```

| 問い | 選択肢（先頭が既定） |
|---|---|
| リポジトリ名 | `{案件}-app` の形（owner は既定 `SAS-Sasao`） |
| 公開範囲 | 非公開 / 公開。公開なら、顧客名と実際の案件の情報は入れない |
| 案件の型 | standard（新規・フルスクラッチ）/ migration（既存システムの置き換え） |
| インフラのリポジトリ | 後で作る / 同時に作る（`{名前}-infra`） |
| 案件の名前・発注元の呼び方・clone 先 | 自由入力（顧客は記号を推す） |

答えを復唱したあと、まず dry-run で、作る場所・配るファイルの件数・置き換える値を見せる。よければ実行する。

出来るもの:
- GitHub のリポジトリ（トピック `growthnow-project` 付き）と、ラベル（`team:*`・`gate:*`・`loop:*` など）
- 担当・Skill・hooks・検査・Actions 一式と、案件の情報を入れた `CLAUDE.md`・`project.yaml`
- `.harness/lock.yaml`（どの版の汎用版から作ったかと、配ったファイルの記録。手で直さない）

コマンドで直接作るときの形:

```bash 汎用版のリポジトリ
uv run python bin/new_project.py --payload app --repo SAS-Sasao/{name} --visibility private \
  --dest ~/ --var PROJECT_NAME={案件の名前} --var CUSTOMER={発注元の呼び方} \
  --var PROJECT_TYPE=standard --var INFRA_REPO= --dry-run
```

## 4. 案件を回す（`/pj`）

案件のリポジトリで `claude` を起動し、`/pj` を実行する。ここからの作業は、すべて案件のリポジトリのチームで行う。

```bash 案件のリポジトリ
cd ~/{name}
git pull
claude
```

```claude 案件のリポジトリ
/pj
```

### 4.1 聞かれること

| 問い | 選択肢（先頭が既定） | 既定の出し方 |
|---|---|---|
| 入口 | 初回 / 改訂 / PoC / 続き | 関門のタグと原本の YAML が無ければ初回 |
| どこまで進めるか | 要件定義まで / 設計まで / 実装まで / インフラまで | 前回の実行で止まったところの次 |
| 環境 | PoC は Vercel + Neon / AWS まで作る / 作らない | 「インフラまで」のときだけ聞かれる |
| 入力と上限 | 前回と同じ / パスを指定する | RFP・問合せの回答（Excel）・議事録のパス。実行時間の上限は**既定 180 分** |

答えは `docs/00-project/runs/` に実行の記録として残り、次に起動したときの既定になる。引数で渡せば聞かれない。

```claude 案件のリポジトリ
/pj --mode 初回 --until req --input samples/rfp/xxx.md --limit 180
```

### 4.2 要件定義（初回）

| 段 | 担当 | 出すもの（`docs/01-requirements/`） |
|---|---|---|
| 1 何を作るか | `req-elicitor`・`stakeholder-analyst`・`scope-analyst` | `00-input/`（RFP 項目・入力の整理）・`01-requests/`（要望・スコープと未決）・`shared/`（用語の候補・問合せ） |
| 2 業務要件 | `biz-analyst` | `02-business/`（業務要件・業務フロー・ステークホルダー） |
| 3 システム要件 | `fr-analyst`・`nfr-analyst`・`system-architect` | `03-system/`（機能要件・非機能要件・アーキテクチャ全体図・技術スタックの案） |
| 4 計画 | `pm-planner`・`risk-manager`・`estimator` | `04-plan/`（PJ 計画・課題とリスク・見積もり） |
| レビュー | `req-reviewer`（観点ごとに採点） | 点と指摘。不合格なら 1 回だけ直して採点し直す |

最後に検査（`spec_check`）→ 人が読む形の生成（`render.py`）→ ドラフトの PR まで進んで止まる。PR には、検査の結果・レビューの点・問合せと未決・確かめていないことが書かれる。

### 4.3 人が読む形

```bash 案件のリポジトリ
uv run python tools/render.py            # docs/rendered/ に書く
uv run python tools/render.py --check    # HTML が原本の YAML と合っているかだけ見る
```

`docs/rendered/` に、`docs/documents.yaml` の様式どおりの文書が出る（HTML と Word。問合せ一覧は Excel）。生成した文書も Git で管理し、チームは原本の YAML と一緒にコミットする。`docs/rendered/index.html` には、文書から元の YAML を引く逆向きの目次と、どの文書にも入っていない YAML の一覧が出る。

Word・Excel は、公的な様式（デジタル庁 DS-120 の要件定義書標準テンプレート・PJ 計画書・WBS・課題管理、IPA 非機能要求グレードの活用シート）にも流し込む。様式は汎用版の `templates/public/`（出典と使用条件は同じ場所の `NOTICE.md`）。

顧客の指定の様式があるときは、案件のリポジトリの `docs/templates/` に様式のファイルと対応表 `templates.yaml` を置く。置いた文書は公的な様式の代わりにそれを使い、様式にしか無い文書も足せる。書き方は `docs/templates/README.md`。

どの YAML がどの文書の何章になるかは、各 YAML の先頭の `meta.renders_to` に書いてある。1 つの YAML が複数の文書の元になってよい。

### 4.4 要件の承認

1. PM がドラフトの PR を読む。問合せ一覧（`docs/rendered/` の Excel）を顧客に出し、用語の候補を確定する
2. 問合せがすべて回答済みか仮置きになり、検査が通ったら PR をマージする
3. Actions の `req-release` を、版の番号を入れて実行する。検査が通ればタグ `req/v1` が打たれる

```bash 案件のリポジトリ
uv run python tools/spec_check.py --release req   # タグを打てるかを手元で見る
gh workflow run req-release -f version=1          # 承認（タグは workflow だけが打つ）
gh run list --workflow req-release --limit 1      # 結果を見る
```

### 4.5 設計

`/pj` を起動し、範囲を「設計まで」にする。設計チームは承認した版（`req/vN`）しか読まない。

```claude 案件のリポジトリ
/pj --until design
```

| 出すもの | 場所 |
|---|---|
| 方式・確定した技術スタック | `docs/02-design/00-architecture/` |
| 機能・バッチ・画面・帳票・外部 IF・CRUD・モジュール | `docs/02-design/01-functions/`〜`05-modules/` |
| AI が読む設計書（エンティティ・API・画面・決定表） | `specs/design/main/` |
| シナリオ（Gherkin）と単体テスト仕様 | `specs/features/`・`specs/unit/` |

承認は `spec-release`（タグ `spec/vN`）。これで仕様書が凍結される。

```bash 案件のリポジトリ
gh workflow run spec-release -f version=1
```

### 4.6 実装

Issue をひな形「実装のループ」で作り、ラベル `loop:run` を付ける。Actions が環境の用意（`env-engineer`：Dockerfile・`compose.yaml`）と、feature ごとのループ（テストを書く → 確定する → 実装する → レビュー）を回す。止まったときはラベル `loop:blocked` が付き、Issue に理由が書かれる。

手元で回すときは `/pj`（範囲: 実装まで）か `/build-loop {Issue 番号}`。

```bash 案件のリポジトリ
gh issue create --template build-loop.md --title "実装: {feature の名前}"
gh issue edit {Issue 番号} --add-label loop:run    # Actions のループが動き出す
```

### 4.7 インフラ（インフラのリポジトリ）

インフラのリポジトリで `/infra-team` を実行する。環境（PoC は Vercel + Neon / AWS）と上限を聞かれる。

```bash インフラのリポジトリ
cd ~/{name}-infra
claude
```

```claude インフラのリポジトリ
/infra-team
```

| 環境 | AI が進めるところ | 人がやること |
|---|---|---|
| PoC（Vercel + Neon） | 設計 → IaC → plan → レビュー → 反映 → 疎通の確認 | PR を読んでマージする |
| AWS | 設計 → IaC → plan → レビュー → 承認待ちで止める | environment `production` で承認する |

`terraform apply`・`terraform destroy`・`vercel --prod` は、手元では hooks が止める。反映は Actions だけが行う。IaC を何で書くかは GrowthNow の N41 で未決のため、Terraform を仮置きにしている。

## 5. 2 回目以降（改訂）

問合せの回答・議事録・上流の版の更新が来たら、`/pj` の入口で「改訂」を選び、回答のファイル（Excel）か議事録のパスを渡す。

1. 回答から決定の記録（`docs/00-project/decisions.yaml`、`DC-NNN`）を起こす
2. `tools/impact.py` で、変わった ID と影響する範囲を出す
3. 影響する範囲のチームだけを、要件 → 設計 → テスト → 実装 → インフラの順に回す

```claude 案件のリポジトリ
/pj --mode 改訂 --input {問合せの回答のファイル}.xlsx
```

影響の範囲は、手元でも出せる。

```bash 案件のリポジトリ
uv run python tools/impact.py --from req/v1           # 承認した版から何が変わり、どこに響くか
uv run python tools/impact.py --ids FN-012 --json     # 指定した ID から下流をたどる
```

「FN-012 の扱いはいつ誰が何を根拠に決めたか」は、FN-012 の `decided_by` → DC → DC の `basis`（問合せの回答）の順にたどれる。

## 6. PoC

要件定義の途中で画面の動きを見せたいときは、`/pj` の入口で「PoC」を選ぶ。`poc-builder` が、凍結していない仕様で一部の機能だけを `poc/` に作り、Vercel + Neon に出す（workflow `poc-deploy`）。

- 画面は Skill `frontend-design` に従って作る（決まりきった見た目を避ける）
- 顧客の反応は、要望と決定として要件に戻す
- `poc/` のコードを本体へ持ち上げるかは人が決める。そのまま本体には混ぜない

## 7. 汎用版を直したとき（`/sync-projects`）

汎用版のリポジトリで `/sync-projects` を実行する。トピック `growthnow-project` の付いたリポジトリが、版と遅れの表で並ぶ。当てるものを選ぶと、まず dry-run の結果が出て、よければ選んだリポジトリごとに同期の PR が出る。マージは人が行う。

| 案件の側のファイル | 同期での扱い |
|---|---|
| 配ったときのまま | 汎用版の新しい版で上書きする |
| 案件で書き換えている | 上書きせず、汎用版の版を `.harness/conflicts/` に置き、PR に衝突として挙げる。どちらにするかは人が決める |
| 汎用版で消えた（案件で変えていない） | 消す |
| 作るときに 1 度だけコピーしたもの（`CLAUDE.md`・`project.yaml`・`docs/`・`src/` など） | 触らない |

```claude 汎用版のリポジトリ
/sync-projects
```

```bash 汎用版のリポジトリ
uv run python bin/sync_projects.py --list
uv run python bin/sync_projects.py --repo SAS-Sasao/{name} --dry-run
```

## 8. 困ったとき

| 症状 | 対処 |
|---|---|
| 時間切れで止まった | 実行の記録に段が残る。`/pj` の入口で「続き」を選ぶ。ヘッドレスで回していたなら、下の「時間切れからの再開」 |
| `settings.json の許可を無視する` と出る | フォルダを信頼していない。対話の `claude` を 1 回起動して信頼する（§2.1） |
| hooks に止められた | 止めた理由がメッセージに出る。担当ごとに書いてよい場所は `.claude/hooks/policy.json` |
| 検査（spec-check）のエラー | 表の「検査」の記号を見る。R = 要件のつながり、M = meta と置き場所、C = 決定の記録、T = 用語、G = Gherkin、U = 単体テスト仕様 |
| ループが `loop:blocked` で止まった | Issue のコメントの理由を読み、仕様の誤りなら設計に戻す（仕様は実装の側で直さない） |

### 時間切れからの再開（ヘッドレス）

セッション ID は、実行の記録（`docs/00-project/runs/`）か、`~/.claude/projects/` の下のファイル名で分かる。

```bash 案件のリポジトリ
timeout 10800 claude -p --resume {セッション ID} "前の実行は上限で止まった。続きから再開する" \
  --permission-mode acceptEdits --max-turns 400
```

## 9. 確かめていないこと

- GitHub を実際に使う経路（`/new-project` でリポジトリを作る・`/sync-projects` で PR を出す）は、手元の偽のリポジトリでしか試していない
- Agent Teams でチームメイトとして動かしたとき、hooks の入力に `agent_type` が入るか
- Actions の `build-loop`・`poc-deploy`・`infra-plan`・`infra-apply` は一度も動かしていない
- Terraform は手元に無く、`fmt`・`validate` を回していない。プロバイダの版と、Neon の公式プロバイダがあるかも確かめていない
- Word の文書を実際の Word で開いたときの見た目
- 文書の様式（`docs/documents.yaml`）と IPA などの原典との照合
