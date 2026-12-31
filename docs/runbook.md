# 実行手順書

<p class="lead">このハーネスは、RFP・議事録・問合せの回答から、要件定義書一式・設計書・実装・インフラを AI のチームで作る。人は案件のリポジトリで <code>/pj</code> を起動してチームを回し、PR を読んで承認する。要件定義から設計へは、道具の確かめを通れば続けて進む。次の工程へ進む前に人の承認を待つ所は、設計の承認・受入・本番への反映である。</p>

読む所は [PM 向け](#s-PM-向け)・[担当者向け](#s-担当者向け)・[止まった・エラーが出た](#s-止まった-エラーが出た) の 3 つである。`/` で始まるコマンドは Claude Code の入力欄で打つ。版は[改版履歴](./changelog.md)、設計の考え方は[汎用版ハーネスの設計](./harness-design.md)にある。

## 自動でやることと人が確かめること

| 工程とコマンド | <span class="th-ai">AI が自動でやること</span> | <span class="th-human">人が確かめること</span> | 次へ進む条件 |
|---|---|---|---|
| [要件定義](./guide-req.md)<br>`/pj --until req` | 原本の YAML と文書（HTML・PowerPoint・Excel・Word）を作る。検査と AI のレビューをして、ドラフトの PR を出す | 問合せの客先への送付。用語の確定。サブシステムの分け方（大規模）。Pages に顧客の情報を出してよいか | `spec_check.py --ready design` が通る |
| [設計](./guide-design.md)<br>「進めて」（案件リード） | 技術スタックを確定する。基本設計・詳細設計・テストの仕様・インフラ設計を作る。テストの抜けを点検する | 0.85 未満で残った観点。設計の未決。凍結の範囲（全部か feature ごと） | 仕様書の凍結（タグ `spec/vN`） |
| [実装](./guide-build.md)<br>Issue にラベル `loop:run` | 環境を用意する。テストを書く → 実装する → レビューする → エビデンスを出す、を回す | `loop:blocked` の理由。テストや検査の緩和（人だけが決める）。デプロイの起動 | 受入（PR の承認） |
| [インフラ](./guide-infra.md)<br>`/infra-team`（インフラのリポジトリ） | 環境の設計と IaC を書き、plan をレビューする。PoC は反映と疎通まで、AWS は承認待ちまで進める | 壊す変更の扱い。費用の目安。`production` の承認（承認する人を設定したときだけ止まる）。環境の記録の PR のマージ | 環境の記録が「反映済」 |
| [改訂](./guide-design.md#s-2-回目以降-改訂)<br>`/pj --mode 改訂` | 決定の記録を起こす。影響の範囲を出し、当たるチームだけを回す | どこまで直すか | 当たる工程と同じ |
| [PJ 管理](./guide-pj.md)<br>`/pm-team` | 始める前の取り決めを壁打ちでまとめ、PJ 計画書・PJ 運営ガイドライン・WBS と見積の初版を作る | 取り決めの値と合意の状態・開発方式・単金・作業日数・見積の前提 | `uv run python tools/kickoff.py check` が 0 件 |
| [マイグレーション](./guide-migration.md)<br>`/mig-team` | 現行資産の解析と現行仕様の復元（段 3 以降は未実装） | 現行資産の範囲・まとまりごとの方式・unknown の回答 | 段ごとの終わりの条件とドラフトの PR の確認 |

デプロイのモードが `local`（既定）なら、インフラは要らない。`poc`・`aws` は、実装のループより先にインフラを回す。

## PM 向け

### 新しい案件を立ち上げる

<p class="scene" markdown="1">場面: 案件のリポジトリがまだ無い。</p>

<div class="steps" markdown="1">

1. 手元の道具をそろえる（[準備](./guide-start.md#s-準備)）。
2. 汎用版のリポジトリで `claude` を起動し、`/new-project` を打つ。
3. 問いに答える（リポジトリ名・公開範囲・案件の型・インフラのリポジトリ・Pages）。
4. dry-run の結果を読み、よければ実行する。
5. 案件のリポジトリで `claude` を 1 回起動し、「信頼する」を選ぶ。
6. GitHub に [secret と変数](./guide-start.md#s-GitHub-の-secret-と変数)を登録する。

</div>

<div class="auto" markdown="1">

担当・Skill・hooks・検査・Actions を配り、GitHub のリポジトリとラベルを作る。

</div>

<div class="check" markdown="1">

- 公開範囲。公開なら、顧客名と実際の案件の情報は入れない
- 非公開でも、Pages のサイトは公開になることがある

</div>

次へ: 要件定義を回す。手順の詳細は[はじめに](./guide-start.md#s-案件のリポジトリを作る-new-project)。

### 要件定義を回して、PR を承認する

<p class="scene" markdown="1">場面: RFP などの入力がそろった。</p>

<div class="steps" markdown="1">

1. 案件のリポジトリで `/pj --until req` を打つ。
2. [聞かれること](./guide-start.md#s-聞かれること)に答える（入口は「初回」、入力のパス、上限）。
3. ドラフトの PR を読む。
4. 問合せ一覧（Excel）を客先に出し、用語の候補を確定する。
5. PR をマージする。
6. 客先の承認を記録するときだけ、`revisions.yaml` に変更の概要と、改版者・レビュー者・承認者を書き、承認の検査とゲートの記録（[設計の承認](#s-設計を承認して-仕様書を凍結する)と同じ手順で `req`）を済ませて、Actions の `req-release` を実行する（任意）。

</div>

<div class="auto" markdown="1">

原本の YAML を作り、検査し、文書を作って、ドラフトの PR まで進んで止まる。

</div>

<div class="check" markdown="1">

- PR に書かれた検査の結果・レビューの点・問合せと未決・確かめていないこと
- 用語の候補
- Pages に顧客の情報を出してよいか
- 大規模なら、サブシステムの分け方

</div>

次へ: 設計。不足があるまま設計に入るときは「足りないまま進めて」と伝える（オーナーが決める）。詳しくは[要件定義チーム](./guide-req.md#s-要件定義が一通りできたかの確かめ-と-任意の要件の承認)。

### 客先の回答・議事録を反映する

<p class="scene" markdown="1">場面: 問合せの回答（Excel）や議事録が届いた。</p>

<div class="steps" markdown="1">

1. 回答は `deliverables/_incoming/inquiries/`、議事録は `deliverables/_incoming/minutes/` に置く。
2. `/doc-import` を打つ。
3. 取り込みの案を確かめ、当てられない回答には問合せの番号を指定する。
4. AI が出した PR を読み、マージする。
5. 要件から下流まで直すときは、`/pj --mode 改訂 --input {ファイル}` を打つ。

</div>

<div class="auto" markdown="1">

回答・決定の記録・課題管理簿・入力の整理を書き、影響の候補を示す。要件の行は書き換えない。改訂では、影響する範囲のチームだけを回す。

</div>

<div class="check" markdown="1">

- 影響の候補を見て、どこまで直すかを決める
- PR に残った「案のまま残したもの」

</div>

次へ: 直した範囲の工程を、上の表の条件で進める。詳しくは[取り込み](./guide-req.md#s-手で直した文書-議事録-問合せの回答の取り込み-doc-import)と[改訂](./guide-design.md#s-2-回目以降-改訂)。

### 設計を承認して、仕様書を凍結する

<p class="scene" markdown="1">場面: 要件定義が一通りできた。</p>

<div class="steps" markdown="1">

1. 要件定義の PR をマージした後に、「進めて」と打つ。
2. WBS の仮の行に、日付と担当を割り振る。
3. 設計の PR を読む。まだマージしない。
4. 凍結の範囲を決める（全部か、feature ごと）。
5. 設計の PR のブランチで承認の検査（`spec_check.py --release spec`。部分の凍結は `--features` に凍結する feature を付ける）を回し、エラーを 0 件にする。直し方は次の表。
6. 通ったら `--record-gate spec/vN` でゲートの記録（`docs/00-project/gate-log.yaml`）を足し、同じ PR に push してからマージする。記録の後に設計を直したら、5 からやり直す。
7. PM と業務の担当の承認を受けて、Actions の `spec-release` を、版の番号を入れて実行する。部分の凍結は `features` に feature の名前を入れる。

</div>

```claude 案件のリポジトリ
進めて
```

| エラーの行の「優先度」 | すること |
|---|---|
| 高・— | 直す。残す理由では通らない |
| 中 | 直す。直さないなら、残す理由を `docs/00-project/check-waivers.yaml` に書く |

残す理由の例。番号と場所は、出力の「検査」と「場所」を写す。

```yaml
waivers:
  - code: D2                                  # 出力の「検査」
    where: docs/02-design/04-data/crud.yaml   # 出力の「場所」
    about: 税区分                              # 任意。中身にこの文字を含むものだけ
    reason: 移行と初期データで入れるので、画面からは作らない
    approved_by: 業務の担当                     # 承認した人の役割。AI は埋めない
    until: "2027-03-31"                       # この日まで有効。過ぎるとエラー
```

<div class="auto" markdown="1">

中の警告が 2 回のゲートに残るか、直した後に再び出ると、高に格上げされて残す理由では通らない。

基本設計・詳細設計・テストの仕様を作る。`spec-release` は検査が通ったときだけタグ `spec/vN` を打つ。タグは人も AI も手で打たない。

</div>

<div class="check" markdown="1">

- 0.85 未満で残った観点と、設計の未決
- 要件への依頼と、確かめていないこと
- WBS の行の削除と移動

</div>

<details class="note" markdown="1">
<summary>補足: ターミナルから打つ場合</summary>

```bash 案件のリポジトリ（設計の PR のブランチ）
uv run python tools/spec_check.py --release spec
uv run python tools/spec_check.py --release spec --record-gate spec/v1
git add docs/00-project/gate-log.yaml
git commit -m "docs: 設計の承認の記録（spec/v1）"
git push origin HEAD
```

PR の「Files changed」に `docs/00-project/gate-log.yaml` があることを見る。無いままマージすると、承認の記録が `main` に入らない。あれば「Ready for review」を押し、マージする。

PM と業務の担当が承認したら、Actions の `spec-release` を動かす。検査に通っただけでは、承認ではない。

```bash 案件のリポジトリ（マージの後）
gh workflow run spec-release -f version=1
gh workflow run spec-release -f version=1 -f features="sales/order sales/shipment"   # 部分の凍結
```

部分の凍結を先に確かめるときは、`uv run python tools/spec_check.py --release spec --features sales/order sales/shipment` と打つ（`specs/features` からの名前）。

</details>

次へ: 実装。詳しくは[設計チーム](./guide-design.md#s-設計)。

### 汎用版の直しを取り込む

<p class="scene" markdown="1">場面: 汎用版が直された。</p>

<div class="steps" markdown="1">

1. 汎用版のリポジトリを最新の `main` にして、`/sync-projects` を打つ。
2. 版と遅れの表から、当てる案件を選ぶ。
3. 書き込まない形（dry-run）の結果で、件数と衝突のファイルを確かめて進める。
4. 案件の PR を読み、衝突を決めてマージする。
5. 依存が増えていたら、案件に足す。

</div>

<div class="auto" markdown="1">

配ったままのファイルは上書きする。案件で書き換えたファイルは上書きせず、`.harness/conflicts/` に置いて PR に挙げる。PR までを作り、マージはしない。

</div>

<div class="check" markdown="1">

- 衝突したファイルは、どちらを残すか。取り込んだら `.harness/conflicts/` を消してからマージする
- 依存の追加

</div>

次へ: 案件の作業に戻る。依存の足し方は[依存が増えたとき](./guide-ops.md#s-依存が増えたとき-pyproject-toml-は同期しない)。

<details markdown="1">
<summary>早見表: PM が判断・承認する所の一覧</summary>

| いつ（読む節） | 何を見るか | 何を決めるか | コマンド・操作 |
|---|---|---|---|
| [リポジトリを作る前](./guide-start.md#s-案件のリポジトリを作る-new-project) | dry-run の結果 | 公開範囲・Pages の公開・インフラのリポジトリの同時作成 | `/new-project` の問いに答える |
| [要件定義の PR](./guide-req.md#s-要件定義が一通りできたかの確かめ-と-任意の要件の承認) | 検査の結果・レビューの点・問合せと未決・確かめていないこと | 問合せの送付・用語の確定・PR のマージ | `uv run python tools/spec_check.py --ready design` |
| [不足があるまま設計に入るとき](./guide-req.md#s-要件定義が一通りできたかの確かめ-と-任意の要件の承認) | 不足の一覧 | 進めるか（オーナーが決める） | 「足りないまま進めて」と伝える |
| [客先の承認を記録するとき（任意）](./guide-req.md#s-要件定義が一通りできたかの確かめ-と-任意の要件の承認) | 版の変更の概要 | 変更の概要と、改版者・レビュー者・承認者（`revisions.yaml`） | `gh workflow run req-release -f version=1` |
| [見積を出すとき](./guide-pj.md#s-見積の単金-作業日数-算出-estimate) | 内訳の表・前回との差 | 単金・作業日数・見積の前提 | `/estimate` |
| [WBS を作り直すとき](./guide-req.md#s-人が読む成果物-deliverables) | 仮の行・消える候補の行・人の行を動かす案 | 日付と担当の割り振り・行の削除と移動 | `uv run python tools/wbs_plan.py from-design`（差を見る） |
| [設計の PR](./guide-design.md#s-設計) | 0.85 未満の観点・要件への依頼・確かめていないこと | 仕様書の凍結（全部か feature ごとか） | `gh workflow run spec-release -f version=1` |
| [実装が止まったとき](./guide-build.md#s-実装) | `loop:blocked` の理由（Issue のコメント） | 設計へ戻すか。テストや検査の緩和は人だけが決める | Issue で指示する |
| [デプロイ（`poc`・`aws`）](./guide-build.md#s-実装) | 環境の記録・テストの結果 | 起動する。`aws` は `production` で承認する（承認する人を設定したときだけ止まる） | `gh workflow run deploy -f target=poc` |
| [受入](./guide-start.md#s-全体の流れ) | E2E のエビデンス | 実装を受け入れるか | PR を承認する |
| [インフラの反映](./guide-infra.md#s-インフラ-インフラのリポジトリ) | plan のレビュー・費用の目安 | PoC は PR のマージ、AWS は `production` の承認（承認する人を設定したときだけ止まる）。環境の記録の PR のマージ | GitHub で承認・マージする |
| [回答・議事録が来たとき](./guide-design.md#s-2-回目以降-改訂) | 影響の範囲 | どこまで直すか | `/pj --mode 改訂` |
| [汎用版の同期の PR](./guide-ops.md#s-汎用版を直したとき-sync-projects) | 衝突の一覧 | どちらを残すか・マージ | PR を読んでマージする |

</details>

### 開いて「進めて」と言う・案件リードに任せる

<p class="scene" markdown="1">場面: 次に何をするかを知りたい。夜間や外出中も進めたい。</p>

<div class="steps" markdown="1">

1. 案件のリポジトリで `claude` を起動し、表示の「あなたにお願いしたいこと」と「リードが進めること」を読む。
2. 「進めて」と打つ。
3. 席を離れるときは、別の作業の木で `uv run python tools/lead_run.py` を回す（[任せる](./guide-lead.md#s-任せる)）。
4. 戻ったら、記録の PR を読むか `/lead 戻り` を打ち、受け箱に答える。

</div>

<div class="auto" markdown="1">

状態を読んで次の作業を選び、チームを回す。人が決めるものは受け箱に溜め、ほかの作業を先に進める。

</div>

<div class="check" markdown="1">

- 受け箱の「聞きたいこと」と「決めたこと」
- 任せる前の上限（時間・費用）と `docs/00-project/lead-policy.yaml`

</div>

次へ: 受け箱の答えで止まっていた作業が進む。詳しくは[案件リード](./guide-lead.md)。

## 担当者向け

打つ場所の指定が無い行は、案件（アプリ）のリポジトリで打つ。

### レビューの指摘を受けて、成果物を直す

<p class="scene" markdown="1">場面: 社内や客先のレビューで「ここを直して」と言われた。</p>

<div class="steps" markdown="1">

1. 案件のリポジトリで `/doc-talk DOC-R01` を打つ（直す文書の ID）。
2. 指摘を 1 件ずつ話す。
3. 前と後の画像を見て、「OK」か「もう少し」を返す。
4. PR を読んでマージする。

</div>

<div class="auto" markdown="1">

原本の YAML・目録の体裁・図の指定を直し、作り直して画像を見せる。人が決めたことは決定の記録に、迷うことは問合せの候補にする。

</div>

<div class="check" markdown="1">

- 前と後の画像
- その指摘は決めたことか、問合せにすることか

</div>

次へ: 客先がレビュー指摘表（Excel）で返したときは、`deliverables/_incoming/review/` に置いて `/doc-import` を打つ（[レビュー指摘の取り込み](./guide-req.md#s-客先のレビュー指摘を取り込む)）。

### 客先が手で直した文書を取り込む

<p class="scene" markdown="1">場面: 客先が PowerPoint・Excel を直接直して返した。</p>

<div class="steps" markdown="1">

1. 直した文書を `deliverables/_incoming/` に置く（生成したときの名前のまま）。
2. `/doc-import` を打つ。
3. 取り込みの案（場所 → 項目 → 前と後）を確かめ、承認する。候補が複数の差は選ぶ。
4. 取り込めない差は `/doc-talk` で直す。
5. PR を読んでマージする。

</div>

<div class="auto" markdown="1">

原本の YAML へ書き戻し、全文書を作り直して検査し、ドラフトの PR を出す。置いた文書は `done/` に移す。

</div>

<div class="check" markdown="1">

- 案の前と後
- 取り込めない差（行・図形・枚の増減、生成器が数えた数、図の中の文字）

</div>

次へ: 詳しくは[取り込み](./guide-req.md#s-手で直した文書-議事録-問合せの回答の取り込み-doc-import)。

### 特定の機能を実装して、テストする

<p class="scene" markdown="1">場面: その feature の仕様が凍結されている（タグ `spec/vN`）。</p>

<div class="steps" markdown="1">

1. Issue をひな形「実装のループ」で作る。
2. ラベル `loop:run` を付ける（手元で回すなら `/build-loop {Issue 番号}`）。
3. PR のテストの結果・レビューの点・エビデンスを読む。
4. PR を承認する。
5. `poc`・`aws` のときは、Actions の `deploy` を起動する。

</div>

<div class="auto" markdown="1">

環境を用意し、テストを先に書いて確定してから実装する。3 観点のレビューが 0.85 以上になるまで回し、エビデンスを出す。

</div>

<div class="check" markdown="1">

- `loop:blocked` が付いたら、Issue のコメントの理由。仕様の誤りなら設計に戻す（仕様は実装の側で直さない）
- テストや検査の緩和は、人だけが決める
- `aws` は environment `production` で承認する。止まるのは、[承認する人を設定](./guide-start.md#s-GitHub-の-secret-と変数)したときだけである

</div>

<details class="note" markdown="1">
<summary>補足: ターミナルから打つ場合</summary>

```bash 案件のリポジトリ
uv run python tools/gh_rest.py issue-create --title "実装: {feature の名前}" --label team:build --body-file {.github/ISSUE_TEMPLATE/build-loop.md の --- の後を写して埋めたファイル}
uv run python tools/gh_rest.py issue-labels {Issue 番号} --add loop:run
gh workflow run deploy -f target=poc
```

</details>

次へ: 詳しくは[実装チーム](./guide-build.md#s-実装)。デプロイのモードは同じ節にある。

### 見た目の崩れを確かめて直す

<p class="scene" markdown="1">場面: 文書の表が見づらい、図が崩れている。</p>

<div class="steps" markdown="1">

1. `/doc-talk DOC-R01` を打ち、崩れている所を伝える。
2. AI が描き直した画像を見て確かめる。
3. 生成器・様式の不具合は、汎用版への要望として残す（案件では直さない）。
4. PR を読んでマージする。

</div>

<div class="auto" markdown="1">

各チームは PR の前に見た目を確かめる。PR の CI も、変わった文書の見た目を確かめる。

</div>

<div class="check" markdown="1">

- 直した前と後の画像
- 要望は `docs/00-project/harness-feedback.yaml` に入ったか

</div>

<details class="note" markdown="1">
<summary>補足: 手元で見た目を確かめるコマンド</summary>

```bash 案件のリポジトリ
uv run python tools/visual_check.py                      # deliverables/ を撮って崩れを見る
uv run python tools/visual_check.py --changed-from main  # main から変わった文書だけ
```

画像は `.claude/state/visual/` に出る。

</details>

次へ: 詳しくは[人が読む成果物](./guide-req.md#s-人が読む成果物-deliverables)。

<details markdown="1">
<summary>早見表: やりたいことからコマンドと節を引く</summary>

#### 成果物を直す

| やりたいこと | コマンド・操作 | 読む節 |
|---|---|---|
| 特定の成果物を話しながら直す | `/doc-talk DOC-R01` | [文書の壁打ち](./guide-req.md#s-文書の壁打ち-doc-talk) |
| 手で直した文書を原本に戻す | `deliverables/_incoming/` に置いて `/doc-import` | [取り込み](./guide-req.md#s-手で直した文書-議事録-問合せの回答の取り込み-doc-import) |
| 客先のレビュー指摘表を取り込む | `deliverables/_incoming/review/` に置いて `/doc-import` | [人が読む成果物](./guide-req.md#s-人が読む成果物-deliverables) |
| 原本を直した後、文書を作り直す | `uv run python tools/render.py --office-fit off` | [人が読む成果物](./guide-req.md#s-人が読む成果物-deliverables) |
| 文書の見た目の崩れを確かめる | `uv run python tools/visual_check.py` | [人が読む成果物](./guide-req.md#s-人が読む成果物-deliverables) |
| 見積を出し直す | `/estimate --mode 算出` | [見積の算出](./guide-pj.md#s-見積の単金-作業日数-算出-estimate) |
| PJ 運営ガイドラインを作る | `/pm-team` | [PJ 開始前の取り決め](./guide-pj.md#s-PJ-開始前の取り決め-pm-team) |
| 提案書を作る | **案（未実装）** | [PJ 管理の成果物](./guide-pj.md#s-作る成果物) |

#### 回答・議事録を反映する

| やりたいこと | コマンド・操作 | 読む節 |
|---|---|---|
| 議事録・問合せの回答を原本に記録する | `deliverables/_incoming/` の `minutes/`・`inquiries/` に置いて `/doc-import` | [取り込み](./guide-req.md#s-手で直した文書-議事録-問合せの回答の取り込み-doc-import) |
| 回答を受けて要件から下流まで直す | `/pj --mode 改訂 --input {ファイル}` | [2 回目以降（改訂）](./guide-design.md#s-2-回目以降-改訂) |
| 直すと何に響くかを調べる | `uv run python tools/impact.py --ids FN-012` | [2 回目以降（改訂）](./guide-design.md#s-2-回目以降-改訂) |

`/doc-import` は、回答を記録して影響の候補を示す。要件の行は書き換えない。

#### 実装・テストする

| やりたいこと | コマンド・操作 | 読む節 |
|---|---|---|
| 特定の機能を実装・テストする（凍結済みの feature） | Issue にラベル `loop:run`。手元なら `/build-loop {Issue 番号}` | [実装](./guide-build.md#s-実装) |
| 開発の環境を用意する | `/env-setup` | [入口のコマンド](./guide-build.md#s-入口のコマンド) |
| テストの抜けを確かめる | `uv run python tools/test_trace.py --gaps` | [設計](./guide-design.md#s-設計) |
| 一部の機能だけ先に作って見せる | `/pj` の入口で「PoC」 | [PoC](./guide-build.md#s-PoC) |
| 文書名・機能名・画面名を起点に直す（起点の入口 144） | **案（未実装）** | [後でやることと決定](./backlog.md#s-131-144-と-2026-12-21-の決定-オーナーとの話から) |
| 現行資産を解析する・仕様を復元する | `/mig-team` | [マイグレーションの手順](./guide-migration.md#s-手順) |
| 移行を照合する | **案（未実装）** | [マイグレーションの段と担当](./guide-migration.md#s-段と担当) |

#### 環境・汎用版・状況

| やりたいこと | コマンド・操作 | 読む節 |
|---|---|---|
| PoC や AWS の環境を作る | インフラのリポジトリで `/infra-team --env poc`（AWS は `aws`） | [インフラ](./guide-infra.md#s-インフラ-インフラのリポジトリ) |
| 汎用版の直しを取り込む | 汎用版で `/sync-projects`。案件で PR をマージする | [汎用版を直したとき](./guide-ops.md#s-汎用版を直したとき-sync-projects) |
| 今やることを知る・そのまま対応させる | `claude` を開く →「進めて」 | [開いて進める](./guide-lead.md#s-開いて進める) |
| 任せた作業の結果を見て答える | `/lead 戻り` | [戻ったら答える](./guide-lead.md#s-戻ったら答える) |
| 案件の状況を知る | `/status` | [入口のコマンド](./guide-ops.md#s-入口のコマンド) |
| どの Skill を使うかを引く | — | [Skill の一覧](./guide-ops.md#s-Skill-の一覧) |

</details>

## 止まった・エラーが出た

| 症状 | コマンド・操作 | 読む節 |
|---|---|---|
| 時間切れで止まった | `/pj` の入口で「続き」 | [困ったとき](./guide-ops.md#s-困ったとき) |
| 案件リードが止まった | 受け箱の「止まったこと」を読み、`/lead 戻り` | [案件リード](./guide-lead.md#s-戻ったら答える) |
| ヘッドレスの実行が上限で止まった | `claude -p --model opus --resume {セッション ID}` | [時間切れからの再開](./guide-ops.md#s-時間切れからの再開-ヘッドレス) |
| 検査（spec-check）のエラー・hooks の停止 | 表示された記号・理由を引く | [困ったとき](./guide-ops.md#s-困ったとき) |
| `loop:blocked` が付いた | Issue のコメントを読む | [困ったとき](./guide-ops.md#s-困ったとき) |
| 生成器・様式の不具合 | `docs/00-project/harness-feedback.yaml` に書く（案件では直さない） | [文書の壁打ち](./guide-req.md#s-文書の壁打ち-doc-talk) |

<details id="s-頁の一覧" markdown="1">
<summary>頁の一覧</summary>

| 頁 | 中身 |
|---|---|
| [はじめに](./guide-start.md) | 全体の流れ・準備・案件の作り方 |
| [PJ 管理チーム](./guide-pj.md) | PJ 開始前の取り決め・PJ 計画書と PJ 運営ガイドライン・WBS と見積 |
| [要件定義チーム](./guide-req.md) | 要件定義の手順・壁打ち・取り込み |
| [設計チーム](./guide-design.md) | 設計・凍結・改訂の手順 |
| [実装チーム](./guide-build.md) | 実装のループ・デプロイ・PoC |
| [インフラ](./guide-infra.md) | インフラのリポジトリの手順 |
| [マイグレーションチーム](./guide-migration.md) | 現行資産の解析・現行仕様の復元（最初の版） |
| [同期・Skill・困ったとき](./guide-ops.md) | 汎用版の同期・Skill の一覧・対処 |
| [書き方の決まり](./rules.md) | 人が読む面・名前・スライドの改行の決まり |
| [成果物の形](./deliverable-specs.md) | 成果物ごとの形式・列・図の決まり |

</details>

<details id="s-元の章の番号から新しい頁への対応表" markdown="1">
<summary>元の章の番号から新しい頁への対応表</summary>

外部のリンクや記憶で「手順書 §4.5」のように呼んでいた章が、どの頁のどの見出しに移ったかの表である。内容は削っていない（行き先の無い元の見出しは 0 件）。

| 元の章 | 新しい頁 | 新しい見出し |
|---|---|---|
| 1. 全体の流れ | [はじめに](./guide-start.md) | [全体の流れ](./guide-start.md#s-全体の流れ) |
| 2. 準備 | [はじめに](./guide-start.md) | [準備](./guide-start.md#s-準備) |
| 2.1 手元 | [はじめに](./guide-start.md) | [手元](./guide-start.md#s-手元) |
| 2.2 Agent Teams（使うときだけ） | [はじめに](./guide-start.md) | [Agent Teams（使うときだけ）](./guide-start.md#s-Agent-Teams-使うときだけ) |
| 2.3 GitHub の secret と変数 | [はじめに](./guide-start.md) | [GitHub の secret と変数](./guide-start.md#s-GitHub-の-secret-と変数) |
| 3. 案件のリポジトリを作る（`/new-project`） | [はじめに](./guide-start.md) | [案件のリポジトリを作る（`/new-project`）](./guide-start.md#s-案件のリポジトリを作る-new-project) |
| 4. 案件を回す（`/pj`） | [はじめに](./guide-start.md) | [案件を回す（`/pj`）](./guide-start.md#s-案件を回す-pj) |
| 4.1 聞かれること | [はじめに](./guide-start.md) | [聞かれること](./guide-start.md#s-聞かれること) |
| 4.2 要件定義（初回） | [要件定義チーム](./guide-req.md) | [要件定義（初回）](./guide-req.md#s-要件定義-初回) |
| 大規模: システム要件定義書をサブシステムごとに分ける（`/req-team --mode 分割`） | [要件定義チーム](./guide-req.md) | [大規模: システム要件定義書をサブシステムごとに分ける（`/req-team --mode 分割`）](./guide-req.md#s-大規模-システム要件定義書をサブシステムごとに分ける-req-team-mode-分割) |
| 4.3 人が読む成果物（`deliverables/`） | [要件定義チーム](./guide-req.md) | [人が読む成果物（`deliverables/`）](./guide-req.md#s-人が読む成果物-deliverables) |
| 4.4 要件定義が一通りできたかの確かめ（と、任意の要件の承認） | [要件定義チーム](./guide-req.md) | [要件定義が一通りできたかの確かめ（と、任意の要件の承認）](./guide-req.md#s-要件定義が一通りできたかの確かめ-と-任意の要件の承認) |
| 4.5 設計 | [設計チーム](./guide-design.md) | [設計](./guide-design.md#s-設計) |
| 4.6 実装 | [実装チーム](./guide-build.md) | [実装](./guide-build.md#s-実装) |
| 4.7 インフラ（インフラのリポジトリ） | [インフラ](./guide-infra.md) | [インフラ（インフラのリポジトリ）](./guide-infra.md#s-インフラ-インフラのリポジトリ) |
| 5. 2 回目以降（改訂） | [設計チーム](./guide-design.md) | [2 回目以降（改訂）](./guide-design.md#s-2-回目以降-改訂) |
| 6. PoC | [実装チーム](./guide-build.md) | [PoC](./guide-build.md#s-PoC) |
| 6.5 文書の壁打ち（`/doc-talk`） | [要件定義チーム](./guide-req.md) | [文書の壁打ち（`/doc-talk`）](./guide-req.md#s-文書の壁打ち-doc-talk) |
| 6.6 手で直した文書・議事録・問合せの回答の取り込み（`/doc-import`） | [要件定義チーム](./guide-req.md) | [手で直した文書・議事録・問合せの回答の取り込み（`/doc-import`）](./guide-req.md#s-手で直した文書-議事録-問合せの回答の取り込み-doc-import) |
| 6.7 見積の単金・作業日数・算出（`/estimate`） | [PJ 管理チーム](./guide-pj.md) | [見積の単金・作業日数・算出（`/estimate`）](./guide-pj.md#s-見積の単金-作業日数-算出-estimate) |
| 今後: 過去の案件の実績から作業日数を引く（構想。未実装・未確認） | [PJ 管理チーム](./guide-pj.md) | [今後: 過去の案件の実績から作業日数を引く（構想。未実装・未確認）](./guide-pj.md#s-今後-過去の案件の実績から作業日数を引く-構想-未実装-未確認) |
| 7. 汎用版を直したとき（`/sync-projects`） | [同期・Skill・困ったとき](./guide-ops.md) | [汎用版を直したとき（`/sync-projects`）](./guide-ops.md#s-汎用版を直したとき-sync-projects) |
| 7.1 依存が増えたとき（`pyproject.toml` は同期しない） | [同期・Skill・困ったとき](./guide-ops.md) | [依存が増えたとき（`pyproject.toml` は同期しない）](./guide-ops.md#s-依存が増えたとき-pyproject-toml-は同期しない) |
| 7.5 Skill の一覧 | [同期・Skill・困ったとき](./guide-ops.md) | [Skill の一覧](./guide-ops.md#s-Skill-の一覧) |
| 8. 困ったとき | [同期・Skill・困ったとき](./guide-ops.md) | [困ったとき](./guide-ops.md#s-困ったとき) |
| 時間切れからの再開（ヘッドレス） | [同期・Skill・困ったとき](./guide-ops.md) | [時間切れからの再開（ヘッドレス）](./guide-ops.md#s-時間切れからの再開-ヘッドレス) |
| 9. 確かめていないこと | 各頁 | 各頁の「確かめていないこと」（項目ごとに内容の合う頁へ。複数の頁にまたがる項目は両方に置いた） |

元の「4.2 要件定義（初回）」の段の表は、[要件定義チーム](./guide-req.md)の「段と担当」に移した（見出しの本文は「手順」の「要件定義（初回）」）。元の「4.5 設計」の出すものの表は、[設計チーム](./guide-design.md)の「作る成果物」に移した。

</details>
