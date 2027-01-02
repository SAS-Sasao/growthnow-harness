# はじめに（全体の流れ・準備・案件の作り方）

汎用版から案件のリポジトリを作り、AI のチームを動かし始めるまでの手順である。何ができる仕組みかは、[1 枚で見る頁](./showcase.html)にまとめた。先に次の 3 つを押さえる。

- **始め方は 2 つ打つだけ**: 汎用版で `/new-project`、できた案件のリポジトリで `/pj`
- **人は決める所だけを受け持つ**: 次の工程へ進む前に人の承認を待つ所は、設計の承認・受入・本番への反映である。`/pj` で選んだ範囲の中では、PJ 管理 → 要件定義 → 設計は、道具の確かめを通りながら続けて進む。要件定義を読んでから設計に進みたいときは、範囲を「要件定義まで」にする
- **直しは全部の案件に届く**: 案件で受けた指摘を汎用版で直し、`/sync-projects` で配る

| 項目 | 内容 |
|---|---|
| 対象 | 汎用版（版は[改版履歴](./changelog.md)） |
| 読む人 | 案件を始める PM |
| 関連 | [手順書の入口](./runbook.md)・[案件リード](./guide-lead.md)・[汎用版ハーネスの設計](./harness-design.md) |

打つ場所は枠の見出しで分ける。

| 枠の見出し | 打つ所 | 行頭の記号（打たない） |
|---|---|---|
| **ターミナル** | Ubuntu（WSL 可）のシェル | `$` |
| **Claude Code** | ターミナルで `claude` を起動した後の入力欄 | `>` |

枠の右上の「コピー」で、打つ文字だけを写せる。

## ハーネスの全体図

### 全体の動き

輪が 2 つ回る。上は 1 つの案件を進める輪で、人が範囲を選んで頼むと、チームがその範囲まで続けて作り、検査を通して PR に出し、人が読んで決める。下は仕組みを育てる輪で、案件で受けた指摘を汎用版で直し、今ある案件と次の案件へ配る。

<p class="fig"><a href="./img/harness-overview.svg"><img src="./img/harness-overview.svg" alt="ハーネス全体の動きの図。案件を進める輪と、仕組みを育てる輪" style="width:100%;height:auto"></a></p>

チームごとの手順は、下の[全体の流れ](#s-全体の流れ)の表から開く。

### 使う場面

今したいことから入口を選ぶ。案件のリポジトリでは、どの入口から入っても、検査を通り、PR で人が承認する。

<p class="fig"><a href="./img/harness-scenes.svg"><img src="./img/harness-scenes.svg" alt="使う場面の図。したいことから入口を選び、検査と人の承認を通る" style="width:100%;height:auto"></a></p>

## 入口のコマンド

| したいこと | 打つ場所 | 打つもの | 手順 |
|---|---|---|---|
| 案件をこれから作る | 汎用版のリポジトリ | `/new-project` | [案件のリポジトリを作る](#s-案件のリポジトリを作る-new-project) |
| チームを動かす | 案件のリポジトリ | `/pj` | [案件を回す](#s-案件を回す-pj) |
| 次の作業を任せる | 案件のリポジトリ | 「進めて」 | [案件リード](./guide-lead.md) |
| 文書を話して直す | 案件のリポジトリ | `/doc-talk` | [文書の壁打ち](./guide-req.md#s-文書の壁打ち-doc-talk) |
| 届いた物（直した文書・議事録・問合せの回答・WBS・客先のレビュー指摘表）を入れる | 案件のリポジトリ | `/doc-import` | [取り込み](./guide-req.md#s-手で直した文書-議事録-問合せの回答の取り込み-doc-import) |
| 汎用版の直しを案件へ配る | 汎用版のリポジトリ | `/sync-projects` | [汎用版を直したとき](./guide-ops.md#s-汎用版を直したとき-sync-projects) |

見積・状況・利用量などのほかの入口は、[Skill の一覧](./guide-ops.md#s-Skill-の一覧)で引く。

## 全体の流れ

案件を進める順である。チームの行は `/pj` が範囲に合わせて順に呼ぶので、ふだんはチームのコマンドを打たない。1 つのチームだけを回すときに打つ。インフラだけは、いつもインフラのリポジトリで打つ。

| # | どこで・誰が | 何をする | コマンド |
|---|---|---|---|
| 1 | 汎用版・PM | 案件のリポジトリを作る | `/new-project` |
| 2 | 案件・PM | **[PJ 管理チーム](./guide-pj.md)**: 始める前の取り決めを決め、PJ 計画書・PJ 運営ガイドライン・WBS と見積の初版を作る | `/pm-team` |
| 3 | 案件・PM | **[マイグレーションチーム](./guide-migration.md)**（移行のある案件だけ）: 現行資産を解析し、現行仕様を復元する | `/mig-team` |
| 4 | 案件・PM | **[要件定義チーム](./guide-req.md)**: 要件定義書一式を作る | `/req-team` |
| 5 | 案件・PM | **[人が確かめる](./guide-req.md#s-要件定義が一通りできたかの確かめ-と-任意の要件の承認)**: 要件定義が一通りできたか。足りなければ設計チームは止まる。客先の承認の記録を残したいときだけ、タグ `req/vN` を打つ（Actions の `req-release`） | `uv run python tools/spec_check.py --ready design` |
| 6 | 案件・設計の担当 | **[設計チーム](./guide-design.md)**: 基本設計・詳細設計・テストの仕様を作る | `/design-team` |
| 7 | GitHub・設計の担当・PM・業務の担当 | **[人が承認する](./guide-design.md#s-仕様書の承認と凍結)**: 設計を承認し、仕様書を凍結する（実装が読む版を固定する。タグ `spec/vN`）。越えるまで実装は始まらない | Actions の `spec-release` |
| 8 | 案件・Actions | **[実装チーム](./guide-build.md)**: 開発の環境を用意し、テスト → 実装 → レビュー → エビデンスの輪を回す | Issue にラベル `loop:run`（手元なら `/build-loop`） |
| 9 | GitHub・PM | **[人が承認する](./guide-build.md)**: 受入（できた物を確かめて受け取る）。画面を通す試験のエビデンスを見て決める | PR の承認 |
| 10 | インフラ・インフラの担当 | **[インフラのチーム](./guide-infra.md)**: 環境の設計と IaC を書き、plan をレビューする | `/infra-team` |
| 11 | GitHub・PM | **[人が承認する](./guide-infra.md#s-インフラ-インフラのリポジトリ)**: 本番の反映。plan のレビューと費用の目安を見て、環境ごとに決める | GitHub の environment `production` の承認 |
| 12 | 案件・PM | 回答・議事録が来たら、影響のある所だけを直す（2 回目以降）。[手順](./guide-design.md#s-2-回目以降-改訂) | `/doc-import` の後に `/pj`（入口: 改訂） |
| 13 | 汎用版・汎用版の担当 | [汎用版の直しを案件へ配る](./guide-ops.md) | `/sync-projects` |

実装したアプリを動く環境（`poc`・`aws`）へ反映するときは、8 の実装より先に、10 のインフラのチームで環境を用意する。

工程ごとに AI がやること・人が確かめること・次へ進む条件は、[手順書の入口の表](./runbook.md#s-自動でやることと人が確かめること)にある。タグを打てるのは workflow だけで、手で打つと hooks と設定が止める。

## 準備

### 手元

<div class="steps" markdown="1">

1. 下の表の道具をそろえる。
2. 案件のリポジトリができたら、clone するたびに[初めて回すとき](#s-初めて回すとき-設計の承認まで)の 1 を打つ。

</div>

| もの | 確かめ方・入れ方 | 備考 |
|---|---|---|
| Ubuntu（WSL 可） | `uname -a` | 開発の既定は Ubuntu と Docker |
| git・GitHub CLI | `gh auth status`・`git config user.name`・`git config user.email` | リポジトリを作る・PR を出すのに使う。名前とメールが無いと、`/new-project` が最初のコミットで止まる |
| uv | `uv --version` | Python（3.12 以上）と検査の道具を入れる |
| Claude Code | `claude --version` | |
| Docker | `docker compose version` | 実装の前に `env-engineer` が環境を作る |
| LibreOffice・日本語のフォント | `soffice --headless --version`・`fc-list :lang=ja` | 文書の見かけを画像で確かめるのに使う。[入れ方](./guide-req.md#s-人が読む成果物-deliverables) |
| Chromium | `uv run playwright install chromium` | 同上。案件のリポジトリで 1 回入れる |
| Plugin `frontend-design` | `claude plugin install frontend-design@claude-plugins-official --scope project` | 案件のリポジトリを clone するたびに 1 回。設定で有効にしてあっても、手元に入れないと使えない |

<details class="note" markdown="1">
<summary>補足: まとめて確かめるコマンド</summary>

```bash 手元（どこでも）
uname -a
gh auth status
git config user.name
git config user.email
uv --version
claude --version
docker compose version
soffice --headless --version
fc-list :lang=ja | head -3
```

</details>

### ヘッドレス（`claude -p`）で回すとき

<p class="scene" markdown="1">場面: 画面で答えずに、チームを回したい。</p>

<div class="steps" markdown="1">

1. 先に一度、対話で開いてフォルダを信頼しておく。
2. 統括（担当を呼んで進める、メインのセッション）は opus で回すので、`claude -p` に `--model opus` を付ける。担当のモデルは担当の定義のとおりで、指定しない。
3. 環境変数 `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1` と `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0` を付ける。付けないと、統括の手番が終わってから 10 分で裏の担当が打ち切られ、途中の結果が捨てられる。全体の上限は `timeout` で持つ。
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

使うものだけを、使う前に登録する。要件定義と設計だけなら要らない。名前は仮で、アプリのデプロイの名前は環境の記録（`docs/00-project/environments.yaml`）の `github` で変えられる。

**アプリのリポジトリ**

| 名前 | 種類 | 置く所 | 何に使う |
|---|---|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` | secret | リポジトリ | Actions で回す実装のループ（`build-loop`）。手元で `claude setup-token` を実行して作る |
| `VERCEL_TOKEN`・`NEON_API_KEY` | secret | environment `poc` | PoC の反映。リポジトリの secret と手元には置かない |
| `VERCEL_ORG_ID`・`VERCEL_PROJECT_ID`・`NEON_PROJECT_ID` | 変数 | リポジトリ | PoC の反映 |
| `AWS_DEPLOY_ROLE_ARN`・`AWS_REGION` | 変数 | リポジトリ | AWS への反映。OIDC で引き受けるロールと地域。長期の鍵は置かない |

Actions で実装のループを回すなら、[Claude の GitHub App](https://github.com/apps/claude) もリポジトリに入れる（[公式の手順](https://github.com/anthropics/claude-code-action/blob/v1/docs/setup.md)）。入れられるのはリポジトリの管理者である。

**インフラのリポジトリ**

| 名前 | 種類 | 置く所 | 何に使う |
|---|---|---|---|
| `VERCEL_API_TOKEN`・`NEON_API_KEY` | secret | environment `poc` | PoC の環境への反映（アプリの `VERCEL_TOKEN` とは名前が違う） |
| `VERCEL_PLAN_TOKEN`・`NEON_PLAN_API_KEY` | secret | environment `poc-plan` | PR で回る PoC の plan。反映用とは別の、範囲の狭い鍵にする |
| `TF_BACKEND_POC` | 変数 | リポジトリ | PoC の環境の状態の置き場所。どこに置くかは決まっていない |
| `AWS_ROLE_ARN`・`AWS_APPLY_ROLE_ARN` | 変数 | リポジトリ | AWS の plan（読み取り）と反映のロール |
| `TF_STATE_BUCKET`・`AWS_REGION` | 変数 | リポジトリ | AWS の環境の状態の置き場所と地域 |

**environment（人の承認の壁）**

| リポジトリ | environment | 決めること |
|---|---|---|
| アプリ | `poc`・`production` | 承認する人と、反映してよい枝（`main` だけ） |
| インフラ | `poc`・`poc-plan`・`production` | `poc` は反映してよい枝（`main` だけ）。`poc-plan` は PR の plan の鍵を置く。`production` は承認する人と、反映してよい枝（`main` だけ）。承認する人の設定が無いと、AWS への反映は止まる |

<div class="check" markdown="1">

- アプリの設定は、案件のリポジトリで `uv run python tools/publish_keys.py --target poc`（AWS は `--target aws`）を打って確かめる。「未設定」「警告」が残る間は、外への反映に切り替えない
- 上のコマンドは、デプロイに要る secret と変数の足りない名前も出す。値は読まない。組織に置いた物は見ない
- インフラのリポジトリには、このコマンドが無い。GitHub の設定の画面で、表の名前と比べる
- 承認する人を置けるかは、GitHub のプランと公開範囲で違う。設定の手順は、案件の `.claude/HARNESS.md` の「脅威の見方」にある
- 非公開のリポジトリの GitHub Pro・Team で承認する人を置けないときは、使える枝を `main` だけにする。そのうえで、environment `production` の変数 `DEPLOY_APPROVAL` に `branch-only` を入れる
- この変数は、公開のリポジトリでは使えない。承認する人を設定できる案件では使わない
- 非公開の GitHub Free では、プランを上げるまで本番へ反映できない

</div>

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

| 問い | 選択肢 |
|---|---|
| リポジトリ名 | `{案件}-app` の形（owner は既定 `SAS-Sasao`） |
| 公開範囲 | 非公開（推す）/ 公開 |
| 案件の型 | standard（新規・フルスクラッチ）/ migration（既存システムの置き換え。新規と混ざる案件もこちら） |
| インフラのリポジトリ | 後で作る（推す）/ 同時に作る（`{名前}-infra`） |
| 文書を Pages に出すか | 出す（公開なら推す）/ 出さない（非公開なら推す） |
| 案件の名前・発注元の呼び方・clone 先 | 自由入力（顧客は記号を推す） |

<div class="auto" markdown="1">

答えを復唱し、dry-run を見せてから、次のものを作る。聞くのはメタ情報だけで、要件の中身は案件のリポジトリの `/pj` で聞く。

- GitHub のリポジトリ（トピック `growthnow-project` 付き）と、ラベル（`team:*`・`gate:*`・`loop:*` など）
- 担当・Skill・hooks・検査・Actions 一式と、案件の情報を入れた `CLAUDE.md`・`project.yaml`
- `.harness/lock.yaml`（どの版の汎用版から作ったかと、配ったファイルの記録。手で直さない）

</div>

<div class="check" markdown="1">

- 公開範囲・Pages に出すか・案件の型・インフラのリポジトリを同時に作るかは、人が決める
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

### 初めて回すとき（設計の承認まで）

上から順に打つ。先に、RFP などの入力のファイルを用意しておく（初回は、入力が無いと止まる）。

**1. 案件のリポジトリを開く**（clone した直後に 1 回）

```bash 案件のリポジトリ
cd ~/{name}
uv sync
uv run playwright install chromium
claude plugin install frontend-design@claude-plugins-official --scope project
claude --model opus
```

`claude` が開いたら、フォルダを信頼するかの確認で「信頼する」を選ぶ。選ばないと、設定の許可が効かない。

**2. 要件定義まで回す**（PJ 管理チームから始まる）

```claude 案件のリポジトリ
/pj --mode 初回 --until req --input {RFP のパス} --limit 180
```

`--limit` は上限の時間（分）である。付けないと、始めに聞かれる。移行のある案件では、現行のソースの一式の場所（`..` を含まない絶対パス）も要る。場所が分からないと、マイグレーションチームは後に回る。

チームごとに出るドラフトの PR を読む。直したい所は `/doc-talk` で話して直し、よければマージする。見る所は[要件定義の確かめ](./guide-req.md#s-要件定義が一通りできたかの確かめ-と-任意の要件の承認)にある。

**3. 設計を回す**

```claude 案件のリポジトリ
進めて
```

案件リードが、要件定義がそろったかを確かめ、WBS に設計から後の仮の行を作り、設計チームを呼ぶ。足りない物があれば、設計は始まらず、先に要件定義を直す。仮の行の日付と担当を頼まれたら、割り振る。終わったら、[設計](./guide-design.md#s-設計)のドラフトの PR を読む。まだマージしない。

**4. 設計を承認する**（仕様書を凍結する）

設計の PR のブランチで承認の検査を回し、エラーを 0 件にする。通ったら、記録を同じ PR に足してからマージする。

```bash 案件のリポジトリ（設計の PR のブランチ）
uv run python tools/spec_check.py --release spec
uv run python tools/spec_check.py --release spec --record-gate spec/v1
git add docs/00-project/gate-log.yaml
git commit -m "docs: 設計の承認の記録（spec/v1）"
git push origin HEAD
```

PR の「Files changed」に `docs/00-project/gate-log.yaml` があることを見る。無いままマージすると、承認の記録が `main` に入らない。あれば「Ready for review」を押し、マージする。

記録を足した後に設計を直したら、検査からやり直す。

設計の担当、PM と業務の担当が承認したら、Actions の `spec-release` を動かす。検査に通っただけでは、承認ではない。タグ `spec/v1` が付けば、設計の承認は終わりである。

```bash 案件のリポジトリ
gh workflow run spec-release -f version=1
gh run list --workflow spec-release --limit 1
```

エラーの直し方と、一部だけ先に凍結する形は[実行手順書](./runbook.md#s-設計を承認して-仕様書を凍結する)、この先は[実装](./guide-build.md)にある。

### 2 回目から

<div class="steps" markdown="1">

1. `git pull` で最新にし、`claude --model opus` で起動する（起動済みなら `/model opus`）。
2. 開いたときの表示を読む。そのまま対応させるなら「進めて」と打つ（[案件リード](./guide-lead.md)）。
3. 回し方を決めて始めるなら `/pj` を打ち、下の問いに答える。

</div>

### 聞かれること

| 問い | 選択肢（先頭が既定） | いつ聞かれるか・既定の出し方 |
|---|---|---|
| 入口 | 初回 / 改訂 / PoC / 続き / 壁打ち | 要件の原本が無ければ初回。設計の原本か設計チームの実行の記録があれば改訂。前回が途中で止まっていれば続き、反映していない回答があれば改訂が先頭に出る |
| どこまで進めるか | PJ 管理まで / 要件定義まで / 設計まで / 実装まで / インフラまで | 入口が壁打ちのときは聞かれない |
| 環境 | PoC は Vercel + Neon / AWS まで作る / 作らない | 「インフラまで」か、入口が PoC のとき |
| 上限 | 180 分 / 90 分 / 360 分 | いつも聞かれる。壁打ちの既定は 60 分。残りが 20 分を切ると、次の段に入らずに PR まで出して終わる |
| 入力 | 前回と同じ / パスを指定する | 要るときだけ。RFP・問合せの回答（Excel）・議事録のパス |
| 実装のデプロイ | 手元で動かすまで（`local`）/ Vercel + Neon（`poc`）/ AWS（`aws`） | 「実装まで」か「インフラまで」のとき。`poc`・`aws` は、環境が先に無ければ選べない |

入口は一度に 4 つまでしか出ないので、当てはまらないものが 1 つ外れる。外れたものも「その他」に書けば選べる。

| 入口 | 何が起きるか |
|---|---|
| 初回 | RFP などの入力から、範囲の所まで順に作る |
| 改訂 | 回答・議事録・要件の直しから、影響のある所だけを直す |
| PoC | 一部の機能だけを先に作り、画面の動きを見せる |
| 続き | 止まった所の次の段から再開する |
| 壁打ち | 成果物を見ながら話して直す（`/doc-talk` と同じ） |

<div class="auto" markdown="1">

答えは `docs/00-project/runs/` に実行の記録として残り、次に起動したときの既定になる。

</div>

引数がそろっていれば聞かれない。

```claude 案件のリポジトリ
/pj --mode 初回 --until req --input samples/rfp/xxx.md --limit 180
```

## 見本

汎用版を当てている試しの案件（架空の医療機器の卸の販売管理。公開リポジトリ）で、出る物と置き場所を見られる。

| 見る物 | 場所 |
|---|---|
| 成果物一覧（人が読む文書の入口） | [試しの案件のサイト](https://sas-sasao.github.io/growthnow-trial-app/) |
| 案件のリポジトリの中身（`CLAUDE.md`・`project.yaml`・`.harness/lock.yaml` など） | [試しの案件のリポジトリ](https://github.com/SAS-Sasao/growthnow-trial-app) |

## 確かめていないこと

- ヘッドレスで `--allowedTools` を渡したとき、信頼していないフォルダでもコミットと PR まで止まらずに通るか（2026-12-21 に止まったのは渡さずに回した回。渡した回は試していない）
- `/new-project` で GitHub にリポジトリを作る所。dry-run と、GitHub を使わずに手元へ作る形（`--local`）は動かして確かめた
- 動く環境の plan と反映（`infra-plan`・`infra-apply`・`deploy`・`poc-deploy`）と、Actions で回す実装のループ（Claude の GitHub App が要ることを含む）。secret と変数の名前は workflow の定義から写した
- Agent Teams でチームメイトとして動かしたとき、hooks の入力に `agent_type` が入るか

<details class="history" markdown="1">
<summary>経緯（いつ、何があって決めたか）</summary>

- この頁は、旧 実行手順書から分割した（2026-12-21）
- 実例（2026-12-21、試しの案件の設計チームの初回）: 段 1〜7 とレビューは終わったが、`git add` が権限の確認で止まり、実行の記録の結果が「止めた（人を呼ぶ）」・PR が無しになった（設計の中身で止まったのではない。コミット・push・draft の PR は後から別に出した）

</details>
