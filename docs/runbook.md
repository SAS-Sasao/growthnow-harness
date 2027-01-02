# 実行手順書

<p class="lead">場面ごとに、打つ物・起きること・人が確かめること・困ったときをまとめた手順である。初めて使う人は、先に<a href="./guide-start.md">はじめに</a>を読む。</p>

- **場面から探す**: 下の表で今の場面を選び、手順へ進む。
- **次の工程へ進む前に、人の承認を待つ所は 3 つ**: 設計の承認・受入・本番への反映。本番は、GitHub の environment `production` に承認する人を設定すると、承認まで待つ。設定が無いと、AWS への反映は止まる（[設定する所](./guide-start.md#s-GitHub-の-secret-と変数)）。
- **止まったら**: [止まった・エラーが出た](#s-止まった-エラーが出た)の表で、することを引く。

## 場面から探す

<span id="s-成果物を直す"></span><span id="s-回答-議事録を反映する"></span><span id="s-実装-テストする"></span><span id="s-環境-汎用版-状況"></span>

| 今の場面 | 打つ物 | 終わると |
|---|---|---|
| [案件のリポジトリがまだ無い](#s-新しい案件を立ち上げる) | `/new-project` | 案件のリポジトリができ、チームを動かせる |
| [RFP などの入力がそろった](#s-要件定義を回して-PR-を承認する) | `/pj` | 要件定義書一式ができる |
| [問合せの回答・議事録が届いた](#s-客先の回答-議事録を反映する) | `/doc-import` | 回答が記録され、直す所の候補が出る |
| [要件定義が一通りでき、PR をマージした](#s-設計を承認して-仕様書を凍結する) | 「進めて」 | 仕様書が凍結され、実装を始められる |
| [仕様書を凍結した](#s-特定の機能を実装して-テストする) | Issue にラベル `loop:run` | テスト済みの実装と、その証拠（エビデンス）がそろう |
| [文書に「ここを直して」と言われた](#s-レビューの指摘を受けて-成果物を直す) | `/doc-talk` | 直した文書の PR が出る |
| [客先が直した文書を返してきた](#s-客先が手で直した文書を取り込む) | `/doc-import` | 直しが原本に戻る |
| [表が見づらい・図が崩れている](#s-見た目の崩れを確かめて直す) | `/doc-talk` | 描き直した文書の PR が出る |
| [汎用版が直された](#s-汎用版の直しを取り込む) | `/sync-projects` | 案件に直しの PR が届く |
| [次に何をするか知りたい・席を離れる](#s-開いて-進めて-と言う-案件リードに任せる) | 「進めて」 | 案件リードが次の作業を選んで進める |

見積・WBS・PoC・インフラなどは、[ほかの頁にある手順](#s-ほかの頁にある手順)で引く。

打つ場所は、枠の見出しで分ける。「Claude Code」は `claude` を起動した後の入力欄、「ターミナル」はシェルである。どのリポジトリで打つかも見出しに書く。

## 自動でやることと人が確かめること

| 工程と打つ物 | <span class="th-ai">AI が自動でやること</span> | <span class="th-human">人が確かめること</span> | 次へ進む条件 |
|---|---|---|---|
| [PJ 管理](./guide-pj.md)<br>`/pm-team` | 始める前の取り決めを、話しながらまとめる。PJ 計画書・PJ 運営ガイドライン・WBS と見積の初版を作る | 取り決めの値と、合意したか。開発方式。単金・作業日数・見積の前提 | `kickoff.py check` のエラーが 0 件 |
| [マイグレーション](./guide-migration.md)<br>`/mig-team` | 移行のある案件だけ。現行の資産を解析し、現行の仕様を書き起こす | 対象にする資産の範囲。まとまりごとの移行の方式。AI が「不明」とした所の答え | 段ごとの終わりの条件と、ドラフトの PR の確認 |
| [要件定義](./guide-req.md)<br>`/pj --until req` | 原本の YAML と、人が読む文書を作る。検査とレビューをして、ドラフトの PR を出す | 問合せの客先への送付。用語の確定。大規模ならサブシステムの分け方。Pages に顧客の情報を出してよいか | `spec_check.py --ready design` が通る |
| [設計](./guide-design.md)<br>「進めて」 | 技術スタックを確定する。基本設計・詳細設計・テストの仕様・インフラ設計を作る。テストの抜けを点検する | レビューの点が 0.85 に届かなかった観点。設計の未決。凍結の範囲 | 仕様書の凍結（タグ `spec/vN`） |
| [実装](./guide-build.md)<br>Issue にラベル `loop:run` | 環境を用意する。テストを書く → 実装する → レビューする → エビデンスを出す、を回す | `loop:blocked` の理由。テストや検査を緩めるか（人だけが決める）。デプロイの起動 | 受入（PR の承認） |
| [インフラ](./guide-infra.md)<br>インフラのリポジトリで `/infra-team` | 環境の設計と IaC を書き、plan をレビューする。PoC は反映と疎通まで、AWS は承認待ちまで進める | 今ある環境を壊す変更の扱い。費用の目安。`production` の承認（承認する人の設定が無いと、反映は止まる）。環境の記録の PR のマージ | 環境の記録が「反映済」 |
| [改訂](./guide-design.md#s-2-回目以降-改訂)<br>`/pj --mode 改訂` | 決めたことを記録する。影響の範囲を出し、当たるチームだけを回す | どこまで直すか | 当たる工程と同じ |

工程の途中でも、次の物は人が決めるまで進まない。

- PR のマージ。案件の設定で、承認者の合格と検査の合格がそろえば、案件リードがマージする形にもできる。ドラフトの PR と、仕様・道具・決定の記録に触る PR は、いつも人を待つ
- 取り込みの案・用語の確定・検査の警告を残す理由
- 客先へ出す物と、費用が出る物
- 要件定義に足りない物があるまま、設計に進むこと

実装したアプリを手元で動かすだけなら、インフラは要らない（デプロイ先 `local`。既定）。動く環境へ出すとき（`poc`・`aws`）は、実装より先にインフラを回す。

## PM 向け

### 新しい案件を立ち上げる

<p class="scene" markdown="1">場面: 案件のリポジトリがまだ無い。</p>

**1. 手元の道具をそろえる**

道具と確かめ方は[準備](./guide-start.md#s-準備)にある。

**2. 汎用版のリポジトリを最新にして、`claude` を開く**

手元の中身がそのまま配られる。

```bash 汎用版のリポジトリ
git pull
uv sync
claude
```

**3. 案件のリポジトリを作り始める**

```claude 汎用版のリポジトリ
/new-project
```

リポジトリ名・公開範囲・案件の型・インフラのリポジトリ・Pages を聞かれる。答えると、まず書き込まない形（dry-run）の結果が出る。

**4. dry-run の結果を読み、よければ実行する**

起きること: GitHub のリポジトリとラベルができ、担当・Skill・hooks・検査・Actions が配られる。

**5. 案件のリポジトリに道具を入れて、`claude` を開く**

clone するたびに 1 回打つ。

```bash 案件のリポジトリ
uv sync
uv run playwright install chromium
claude plugin install frontend-design@claude-plugins-official --scope project
claude --model opus
```

信頼するかの確認で「信頼する」を選ぶ。

<div class="check" markdown="1">

- 公開範囲。公開なら、顧客名と実際の案件の情報は入れない
- 非公開でも、Pages のサイトは公開になることがある

</div>

| 困ったとき | すること |
|---|---|
| 設定の許可が効かず、何度も確認が出る | フォルダを信頼していない。対話の `claude` を開き直して信頼する |
| GitHub の secret と変数を、いつ登録するか分からない | 使う物だけを、使う前に登録する。要件定義と設計だけなら要らない（[一覧](./guide-start.md#s-GitHub-の-secret-と変数)） |

次へ: [要件定義を回す](#s-要件定義を回して-PR-を承認する)。問いの選択肢は[はじめに](./guide-start.md#s-案件のリポジトリを作る-new-project)にある。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 要件定義を回して、PR を承認する

<p class="scene" markdown="1">場面: RFP などの入力がそろった。</p>

**1. 要件定義までを頼む**

```claude 案件のリポジトリ
/pj --mode 初回 --until req --input {RFP のパス} --limit 180
```

`--limit` は上限の時間（分）である。`/pj` だけを打てば、[同じことを順に聞かれる](./guide-start.md#s-聞かれること)。

起きること: PJ 管理チーム、要件定義チームの順に回る。原本の YAML と文書を作り、検査をして、ドラフトの PR を出して止まる。

**2. ドラフトの PR を読む**

検査の結果・レビューの点・問合せと未決・確かめていないことが書いてある。直したい所は `/doc-talk` で話して直す。

**3. 問合せ一覧（Excel）を客先に出し、用語の候補を確定する**

**4. PR をマージする**

GitHub の画面で「Ready for review」を押し、マージする。

<div class="check" markdown="1">

- PR に書かれた未決と、確かめていないこと
- 用語の候補
- Pages に顧客の情報を出してよいか
- 大規模なら、サブシステムの分け方

</div>

| 困ったとき | すること |
|---|---|
| 入力が無いと言われて止まった | RFP などのファイルを用意し、`--input` にパスを書く |
| 移行のある案件で、マイグレーションチームが後に回された | 現行のソースの一式の場所を、`..` を含まない絶対パスで伝える |
| 時間切れで止まった | `/pj` を打ち、入口で「続き」を選ぶ |
| 足りない物があるまま設計に入りたい | 不足の一覧を見て、オーナーが決める。進めるなら「足りないまま進めて」と伝える |

<details class="note" markdown="1">
<summary>補足: 客先の承認を記録するとき（任意）</summary>

要件の承認のタグ `req/vN` は、客先の承認を残したいときだけ打つ。設計はこのタグを待たない。

1. `revisions.yaml` に、変更の概要と、改版者・レビュー者・承認者を書く。
2. [設計の承認](#s-設計を承認して-仕様書を凍結する)と同じ手順で、`spec` を `req` に替えて、検査とゲートの記録を済ませる。
3. Actions の `req-release` を実行する。

```bash 案件のリポジトリ
gh workflow run req-release -f version=1
```

</details>

次へ: 設計。できたかの確かめ方は[要件定義チーム](./guide-req.md#s-要件定義が一通りできたかの確かめ-と-任意の要件の承認)にある。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 客先の回答・議事録を反映する

<p class="scene" markdown="1">場面: 問合せの回答・議事録が届いた。</p>

**1. 届いたファイルを置く**

| 届いた物 | 置く所 |
|---|---|
| 問合せの回答（Excel） | `deliverables/_incoming/inquiries/` |
| 議事録 | `deliverables/_incoming/minutes/` |

**2. 取り込む**

```claude 案件のリポジトリ
/doc-import
```

起きること: 取り込みの案が出る。どの問合せへの回答か決められない物があれば、聞かれる。

**3. 案を確かめ、承認する**

決められない回答には、問合せの番号を伝える。

起きること: 回答・決定・課題・入力の整理が記録され、影響の候補が示される。要件の行は書き換えない。

**4. PR を読み、マージする**

「Ready for review」を押し、マージする。

**5. 要件から後の工程まで直すときは、改訂を回す**

```claude 案件のリポジトリ
/pj --mode 改訂 --input {ファイル}
```

起きること: 影響する範囲のチームだけが回る。

<div class="check" markdown="1">

- 影響の候補を見て、どこまで直すか
- PR に残った「案のまま残したもの」

</div>

| 困ったとき | すること |
|---|---|
| 案の後に問合せ一覧が変わった・ファイルを差し替えたので止まった | `/doc-import` をもう一度打ち、案を作り直す |
| 議事録の発言が「分けなかった発言」に出た | 議事録に「確認事項」「要望」「決定事項」「宿題」の見出しを付けるか、問合せの番号を書いて置き直す |

次へ: 直した工程を、[工程の表](#s-自動でやることと人が確かめること)の条件で進める。詳しくは[取り込み](./guide-req.md#s-手で直した文書-議事録-問合せの回答の取り込み-doc-import)と[改訂](./guide-design.md#s-2-回目以降-改訂)。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 設計を承認して、仕様書を凍結する

<p class="scene" markdown="1">場面: 要件定義が一通りでき、PR をマージした。凍結すると、実装が読む仕様の版が決まる。</p>

**1. 設計を頼む**

```claude 案件のリポジトリ
進めて
```

起きること: 案件リードが、要件定義がそろったかを確かめ、WBS に設計から後の仮の行を作る。

**2. 頼まれたら、WBS の仮の行に日付と担当を割り振る**

起きること: 続けて設計チームが、基本設計・詳細設計・テストの仕様を作り、ドラフトの PR を出す。

**3. 設計の PR を読む**

まだマージしない。

**4. 凍結の範囲を決める**

全部を凍結するか、機能（feature）ごとに先に凍結するかを選ぶ。機能ごとなら、5・6・8 は下の「補足: 機能ごとに先に凍結するとき」の形で打つ。

**5. 設計の PR のブランチで、承認の検査を回す**

```bash 案件のリポジトリ（設計の PR のブランチ）
uv run python tools/spec_check.py --release spec
```

エラーが 0 件になるまで直す。

**6. 検査が通ったら、記録を同じ PR に足す**

```bash 案件のリポジトリ（設計の PR のブランチ）
uv run python tools/spec_check.py --release spec --record-gate spec/v1
git add docs/00-project/gate-log.yaml
git commit -m "docs: 設計の承認の記録（spec/v1）"
git push origin HEAD
```

起きること: PR に、記録のファイル `docs/00-project/gate-log.yaml` の変更が加わる。

記録の後に設計を直したら、5 からやり直す。

**7. PR をマージする**

PR の「Files changed」に `docs/00-project/gate-log.yaml` があることを見る。無いままマージすると、承認の記録が `main` に入らない。

あれば「Ready for review」を押し、マージする。

**8. 仕様書を凍結する**

設計の担当、PM と業務の担当が承認したら動かす。検査に通っただけでは、承認ではない。

```bash 案件のリポジトリ（マージの後）
gh workflow run spec-release -f version=1
```

起きること: 検査が通ったときだけ、タグ `spec/v1` が付く。タグは、人も AI も手で打たない。

<div class="check" markdown="1">

- マージの前に、承認の記録（`gate-log.yaml`）が PR に入ったこと
- レビューの点が 0.85 に届かなかった観点と、設計の未決
- 要件への依頼と、確かめていないこと
- WBS の行の削除と移動

</div>

| 困ったとき | すること |
|---|---|
| 要件定義に足りない物があると言われて止まった | 足りない物を作る。残したまま進めるかは、オーナーが決める |
| 検査の表の「優先度」の欄が「高」か「—」 | 直す。残す理由を書いても通らない |
| 検査の表の「優先度」の欄が「中」 | 直す。直さないなら、残す理由を書いて人が承認する（書き方は下の補足） |
| PR に承認の記録が無い | `git push origin HEAD` の出力を見て、送れていなければ打ち直す |
| 前は中だった警告が、高になった | 2 回のゲートに残ったか、直した後にまた出た。直す |

<details class="note" markdown="1">
<summary>補足: 残す理由の書き方</summary>

`docs/00-project/check-waivers.yaml` に書く。番号と場所は、検査の出力の「検査」と「場所」を写す。

```yaml
waivers:
  - code: D2                                  # 出力の「検査」
    where: docs/02-design/04-data/crud.yaml   # 出力の「場所」
    about: 税区分                              # 任意。中身にこの文字を含むものだけ
    reason: 移行と初期データで入れるので、画面からは作らない
    approved_by: 業務の担当                     # 承認した人の役割。AI は埋めない
    until: "2027-03-31"                       # この日まで有効。過ぎるとエラー
```

</details>

<details class="note" markdown="1">
<summary>補足: 機能ごとに先に凍結するとき</summary>

`specs/features` の下の場所（`{業務}/{名前}`）で書く。前の版で凍結した機能も、検査では並べる。

```bash 案件のリポジトリ（設計の PR のブランチ。5 と 6 の代わり）
uv run python tools/spec_check.py --release spec --features sales/order sales/shipment
uv run python tools/spec_check.py --release spec --features sales/order sales/shipment --record-gate spec/v1
```

記録のコミットから PR のマージまでは、6・7 と同じである。

```bash 案件のリポジトリ（マージの後。8 の代わり）
gh workflow run spec-release -f version=1 -f features="sales/order sales/shipment"
```

</details>

次へ: [実装](#s-特定の機能を実装して-テストする)。詳しくは[設計チーム](./guide-design.md#s-設計)。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 汎用版の直しを取り込む

<p class="scene" markdown="1">場面: 汎用版が直された。</p>

**1. 汎用版のリポジトリを最新の `main` にして、同期を始める**

```claude 汎用版のリポジトリ
/sync-projects
```

**2. 版と遅れの表から、当てる案件を選ぶ**

**3. 書き込まない形（dry-run）の結果を読む**

足す・上書き・消す・衝突の件数と、衝突したファイルを確かめて進める。

起きること: 配ったままのファイルは上書きされる。案件で書き換えたファイルは残り、汎用版の側が `.harness/conflicts/` に置かれる。案件に PR が出る。マージはされない。

**4. 案件の PR を読み、書かれたことを済ませる**

- 衝突は、どちらを残すかを決める。汎用版の側を取り込むなら、手で合わせ、`.harness/conflicts/` を消す
- 「自動で作り直せなかった」「人が足す」と出た物は、書かれた手順で PR に足す

**5. PR をマージする**

**6. 依存が増えていたら、案件に足す**

足し方は[依存が増えたとき](./guide-ops.md#s-依存が増えたとき-pyproject-toml-は同期しない)にある。

<div class="check" markdown="1">

- 衝突したファイルは、どちらを残すか
- 依存を足すか

</div>

次へ: 案件の作業に戻る。ファイルごとの扱いは[汎用版を直したとき](./guide-ops.md#s-汎用版を直したとき-sync-projects)にある。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 開いて「進めて」と言う・案件リードに任せる

<p class="scene" markdown="1">場面: 次に何をするか知りたい・席を離れる。夜間や外出中も進められる。</p>

**1. 案件のリポジトリで `claude` を開き、表示を読む**

「あなたにお願いしたいこと」と「リードが進めること」が出る。

**2. そのまま進めるなら、一言打つ**

```claude 案件のリポジトリ
進めて
```

起きること: 案件リードが次の作業を選び、チームを回す。

**3. 席を離れるときは、任せる**

人の作業と別のフォルダ（git worktree）を作り、そこで回す。用意の仕方と上限は[任せる](./guide-lead.md#s-任せる)にある。

```bash 案件のリポジトリ（別に作ったフォルダ）
uv run python tools/lead_run.py
```

起きること: 人が決める物は受け箱に溜まり、ほかの作業が先に進む。

**4. 戻ったら、受け箱に答える**

```claude 案件のリポジトリ
/lead 戻り
```

<div class="check" markdown="1">

- 受け箱の「聞きたいこと」と「決めたこと」
- 任せる前に、時間と費用の上限と、任せる範囲（`docs/00-project/lead-policy.yaml`）

</div>

次へ: 答えた物から、止まっていた作業が進む。詳しくは[案件リード](./guide-lead.md)。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

## 担当者向け

### レビューの指摘を受けて、成果物を直す

<p class="scene" markdown="1">場面: 文書に「ここを直して」と言われた。社内と客先のどちらのレビューでもよい。</p>

**1. 直す文書の ID を付けて、話し始める**

```claude 案件のリポジトリ
/doc-talk DOC-R01
```

**2. 指摘を 1 件ずつ話す**

起きること: AI が原本の YAML や図の指定を直し、文書を作り直して、前と後の画像を見せる。

**3. 画像を見て、「OK」か「もう少し」を返す**

**4. PR を読み、マージする**

「Ready for review」を押し、マージする。

<div class="check" markdown="1">

- 前と後の画像
- その指摘は決めたことか、客先に問い合わせることか。決めたことは決定の記録に、迷うことは問合せの候補に残る

</div>

次へ: 客先がレビュー指摘表（Excel）で返したときは、`deliverables/_incoming/review/` に置いて `/doc-import` を打つ（[手順](./guide-req.md#s-客先のレビュー指摘を取り込む)）。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 客先が手で直した文書を取り込む

<p class="scene" markdown="1">場面: 客先が直した文書を返してきた。PowerPoint・Excel・Word・HTML を取り込める。</p>

**1. 直した文書を `deliverables/_incoming/` に置く**

ファイルの名前は、作ったときのまま変えない。日付や実績を直した WBS は `deliverables/_incoming/wbs/` に置く。

**2. 取り込む**

```claude 案件のリポジトリ
/doc-import
```

起きること: 取り込みの案が、場所・項目・前と後の値で出る。

**3. 案を確かめ、承認する**

当てはまる項目が複数ある差は、どれかを選ぶ。

起きること: 原本の YAML へ書き戻し、全部の文書を作り直して検査し、ドラフトの PR を出す。置いた文書は `done/` に移る。

**4. PR を読み、マージする**

「Ready for review」を押し、マージする。

<div class="check" markdown="1">

- 案の前と後
- 取り込めない差が残っていないか

</div>

| 困ったとき | すること |
|---|---|
| 取り込めない差がある（行・図形・枚の増減、道具が数えた数、図の中の文字） | `/doc-talk` で直す |
| 「古い値に戻すおそれ」と出て止まった | 文書を作った後に、原本が変わっている。今の文書に直しを移して、置き直す |

次へ: 詳しくは[取り込み](./guide-req.md#s-手で直した文書-議事録-問合せの回答の取り込み-doc-import)。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 特定の機能を実装して、テストする

<p class="scene" markdown="1">場面: 仕様書を凍結した。その機能が、タグ `spec/vN` に入っている。</p>

**1. Actions で回す準備をする（最初の 1 回）**

| 要る物 | 用意の仕方 |
|---|---|
| secret `CLAUDE_CODE_OAUTH_TOKEN` | 手元で `claude setup-token` を打って作り、案件のリポジトリに登録する |
| [Claude の GitHub App](https://github.com/apps/claude) | リポジトリの管理者が入れる |

登録する所は[GitHub の secret と変数](./guide-start.md#s-GitHub-の-secret-と変数)にある。手元で回すなら、どちらも要らない。

**2. 動く環境へ出すなら、出す準備を先に済ませる（`poc`・`aws` のとき）**

手元で実施するだけなら（`local`）、要らない。環境が無いままラベルを付けると、実装が始まる前に `loop:blocked` で止まる。

順 1 の前に、インフラのリポジトリの environment `production` にも、承認する人を設定する。設定が無いと、AWS への反映は理由を出して止まる。

| 順 | すること | 済んだ印 |
|---|---|---|
| 1 | [インフラのチーム](./guide-infra.md#s-インフラ-インフラのリポジトリ)が環境を作る。環境の記録の PR をマージする | 環境の記録が「反映済」 |
| 2 | GitHub の environment（`poc` か `production`）に、承認する人を設定する | 下のコマンドで「未設定」「警告」が出ない |
| 3 | 反映に使う secret と変数を登録する。PoC なら `VERCEL_TOKEN`・`NEON_API_KEY` など | 下のコマンドで、[要る名前](./guide-start.md#s-GitHub-の-secret-と変数)の不足が出ない |
| 4 | 2 と 3 が済んだら、`project.yaml` の `run.deploy` を人が `poc` か `aws` に変える（[`main` に入れる手順](./guide-pj.md#s-手で直したファイルを-main-に入れる)） | その PR が `main` にマージされている |

承認する人の設定が無いと、AWS への反映は止まる。PoC は、承認を待たずに反映される。順 2 と順 3 を、次のコマンドで確かめる。

```bash 案件のリポジトリ
uv run python tools/publish_keys.py --target poc
```

AWS へ出すときは `--target aws` にする。このコマンドは、secret と変数の足りない名前も出す。値は読まない。組織に置いた物は見ない。

**3. Issue をひな形「実装のループ」で作る**

| 欄 | 書く物 |
|---|---|
| 入口 | 「初回」「改訂」「続き」から 1 つを残す |
| 上限（分） | 既定は 180 |
| デプロイ先 | 手元で実施するだけなら `local`、動く環境へ出すなら `poc` か `aws` |
| きっかけ | 改訂のときだけ書く。例 `spec/v1 → spec/v2` |
| 業務機能 | 作る業務の名前。例 `受注・在庫`。これか feature のどちらかを書く |
| 足す機能 | 一覧を見て足すときに、番号を書く。例 `FN-038` |
| 外す機能 | 一覧を見て外すときに、番号を書く |
| feature | 実装する機能のファイル。例 `specs/features/sales/order.feature` |
| 仕様の版 | 凍結した版。例 `spec/v1` |
| 単体テスト仕様 | 例 `specs/unit/sales/order.yaml` |

**4. Issue にラベル `loop:run` を付ける**

起きること: 作る予定の機能の一覧が、Issue のコメントに出て止まる。ラベル `loop:blocked` は、答えを待つ印である。

一覧を読み、これでよければラベル `loop:ok` を付ける。足す・外すときは、Issue の欄に番号を書き、`loop:run` を外して付け直す。

起きること: Actions が環境を用意し、テストを先に書いて確定してから実装する。3 つの観点のレビューがどれも 0.85 以上になるまで回し、エビデンスとドラフトの PR を出す。

手元で回すなら、ラベルの代わりに次を打つ。一覧は画面に出て、その場で答える（[ビルドループの使い方](./guide-build.md#s-ビルドループの使い方)）。

```claude 案件のリポジトリ
/build-loop {Issue 番号}
```

**5. PR を読み、承認してマージする（受入）**

テストの結果・レビューの点・エビデンスを見る。よければ「Ready for review」を押し、マージする。

デプロイ先が `local` なら、ここで終わる。

**6. デプロイを起動する**

```bash 案件のリポジトリ
gh workflow run deploy -f target=poc
```

`main` の中身が出る。`aws` へ出すときは `target=aws` にする。

**7. GitHub の Actions の画面で、反映を承認する**

起きること: 承認の後に反映が動く。出した先の URL と疎通の結果が、実行の要約に出る。

<div class="check" markdown="1">

- テストや検査を緩めるかは、人だけが決める
- 動く環境へ出してよいか

</div>

| 困ったとき | すること |
|---|---|
| ラベル `loop:blocked` が付いた | Issue のコメントの理由を読む。仕様の誤りなら設計に戻す。仕様は実装の側で直さない |
| Issue の欄が足りないと言われて止まった | 欄を埋めて、ラベル `loop:run` を付け直す |
| `poc`・`aws` で、環境が無いと止まった | 2 の準備を済ませ、ラベル `loop:run` を付け直す |
| 外へ公開するコマンドが止められた | `project.yaml` の `run.deploy` が `local` のままである。2 の準備をする |

<details class="note" markdown="1">
<summary>補足: Issue もターミナルから作るとき</summary>

```bash 案件のリポジトリ
uv run python tools/gh_rest.py issue-create --title "実装: {feature の名前}" --label team:build --body-file {.github/ISSUE_TEMPLATE/build-loop.md の --- の後を写して埋めたファイル}
uv run python tools/gh_rest.py issue-labels {Issue 番号} --add loop:run
```

</details>

次へ: 詳しくは[実装チーム](./guide-build.md#s-実装)。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 確定したテストを外す承認を書く

<p class="scene" markdown="1">場面: AI が「確定したテストを外したい」と申し出た。仕様の改訂でなく外すとき（期待値が誤っていた・早く確定しすぎた・別の機能の一覧に載っていた）に使う。</p>

確定したテストを外せるのは人だけで、AI は理由を書いて申し出るだけである。

1. 申し出を読む。リードの受け箱・Issue のコメント・会話のどれかに、外すテストと理由と、記録に貼る行が出ている。手元で出すときは次を打つ。

    ```bash 案件のリポジトリ
    uv run python tools/lock_release.py ask --feature order --file tests/unit/order/test_order_limit.py --reason "締めの時刻が決まる前に確定した"
    ```

2. 理由を確かめる。仕様のほうが誤っているなら、外さずに仕様を改訂する。
3. GitHub の画面で `main` の `docs/00-project/test-unlocks.yaml` を開き、申し出の行を貼って、自分の名前と日付を書く（ファイルが無ければ、同じ名前で作る）。

    ```yaml
    unlocks:
      - feature: order
        files:
          tests/unit/order/test_order_limit.py: （申し出に出た 64 字の指紋）
        reason: 締めの時刻が決まる前に確定した
        approved_by: ""                     # ここに、あなたの名前か GitHub のアカウント名を書く
        approved_on: "2027-01-03"
    ```

4. PR にして `main` に入れる。PR の CI に「承認の行がある」と知らせが出るので、本人が書いた行かを、マージする人が確かめる。
5. 「承認を入れた」と AI に伝える。AI が記録にあるテストだけを外し、直して、確定し直す。

**確かめる:** 直した PR の CI が合格する。承認より多く外した・違うテストを外したときは、CI が `食い違う` と出して止まる。

| 止まるもの | 出る所 |
|---|---|
| 記録が無い・`main` に入っていない | `test_lock.py unlock`・PR の CI |
| 承認した人が空・見本のまま・未定・道具や AI の名前・役割の名前（PM・担当 など） | 同じ |
| 理由か日付が無い | 同じ |
| 一覧のファイルを消した・名前を変えた・別の一覧へ移した・中の値（版など）を書き換えた | PR の CI |

<details class="note" markdown="1">
<summary>補足: 機械で見分けられないこと</summary>

CI は、記録の行をだれが書いたかを見分けられない。人がいる会話の AI は、その人の権限で GitHub に書けるからである。人がいない間（Actions・案件リード）は、記録に書く命令を hooks が止めるが、文字の照合なので、見えない書き方が残る。次の 2 つを人が守る。

- `main` への直接の push を止め、マージの前に承認を求める設定（ブランチの保護と CODEOWNERS の承認）を入れる。この設定が無いと、AI の書いた行が人の目を通らずに入り得る
- 承認の行が増える PR は、自分が書いた物だけをマージする

送る前の手元の履歴を書き直して（コミットのまとめ直しも）、確定のコミットを無かったことにした形も、CI からは見えない。

仕様の新しい版を凍結すると、その改訂に関わらない試験も外せるようになる。PR の CI が「仕様の改訂で指紋が変わった試験」の名前と数を知らせるので、改訂に関わる試験かを差分で確かめる。

</details>

<details class="note" markdown="1">
<summary>補足: 仕様の改訂で機能をやめた・名前を変えたとき</summary>

承認は要らない。機能が無くなったことは、人が凍結した版に入っているからである。AI が試験と一覧のファイルを消し（名前を変えたときは、新しい名前で確定し直し）、PR の CI が合格する。残っている試験やデータの確定が外れるときは、CI が止める。

</details>

### 見た目の崩れを確かめて直す

<p class="scene" markdown="1">場面: 表が見づらい・図が崩れている。</p>

**1. 崩れている所を伝える**

```claude 案件のリポジトリ
/doc-talk DOC-R01
```

**2. 描き直した画像を見て確かめる**

**3. PR を読み、マージする**

「Ready for review」を押し、マージする。

起きること: PR の CI も、変わった文書の見た目を確かめる。

<div class="check" markdown="1">

- 直した前と後の画像

</div>

| 困ったとき | すること |
|---|---|
| 文書を作る道具か様式の不具合だった | 案件では直さない。汎用版への要望として `docs/00-project/harness-feedback.yaml` に入ったかを見る |
| ほかの文書も崩れていないか見たい | 下のコマンドで確かめる。画像は `.claude/state/visual/` に出る |

```bash 案件のリポジトリ
uv run python tools/visual_check.py                      # deliverables/ を撮って崩れを見る
uv run python tools/visual_check.py --changed-from main  # main から変わった文書だけ
```

次へ: 詳しくは[人が読む成果物](./guide-req.md#s-人が読む成果物-deliverables)。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

## 止まった・エラーが出た

場面ごとの「困ったとき」に無い物を、ここで引く。時間切れ・`loop:blocked`・文書の崩れは、[困ったとき](./guide-ops.md#s-困ったとき)にも症状ごとにある。

| 症状 | すること | 詳しい手順 |
|---|---|---|
| 案件リードが止まった | 受け箱の「止まったこと」を読み、`/lead 戻り` を打つ | [戻ったら答える](./guide-lead.md#s-戻ったら答える) |
| 画面なしの実行（ヘッドレス）が上限で止まった | `claude -p --model opus --resume {セッション ID}` | [時間切れからの再開](./guide-ops.md#s-時間切れからの再開-ヘッドレス) |
| 検査（spec-check）のエラーが出た・hooks に止められた | 表示された記号と理由を引く | [困ったとき](./guide-ops.md#s-困ったとき) |

## ほかの頁にある手順

| やりたいこと | 打つ物 | 人が決めること | 手順 |
|---|---|---|---|
| 始める前の取り決めと、PJ 運営ガイドラインを作る | `/pm-team` | 取り決めの値と、合意したか | [PJ 管理](./guide-pj.md#s-PJ-開始前の取り決め-pm-team) |
| 見積を出す・出し直す | `/estimate --mode 算出` | 単金・作業日数・見積の前提。内訳と前回との差を見る | [見積](./guide-pj.md#s-見積の単金-作業日数-算出-estimate) |
| WBS を作り直す | `uv run python tools/wbs_plan.py from-design`（差を見る） | 日付と担当。行の削除と移動 | [WBS の行](./guide-req.md#s-WBS-の行を作る-前後関係を直す) |
| 現行の資産を解析し、仕様を書き起こす | `/mig-team` | 資産の範囲・移行の方式 | [マイグレーション](./guide-migration.md#s-手順) |
| 原本を直した後、文書を作り直す | `uv run python tools/render.py --office-fit off` | — | [人が読む成果物](./guide-req.md#s-人が読む成果物-deliverables) |
| 直すと何に響くかを調べる | `uv run python tools/impact.py --ids FN-012` | どこまで直すか | [改訂](./guide-design.md#s-2-回目以降-改訂) |
| テストの抜けを確かめる | `uv run python tools/test_trace.py --gaps` | — | [テストの抜け](./guide-design.md#s-設計) |
| 開発の環境を用意する | `/env-setup` | — | [実装の入口](./guide-build.md#s-入口のコマンド) |
| 一部の機能だけ先に作って見せる | `/pj` を打ち、入口で「PoC」を選ぶ | 見せる機能 | [PoC](./guide-build.md#s-PoC) |
| PoC や AWS の環境を作る | インフラのリポジトリで `/infra-team --env poc`（AWS は `aws`） | plan のレビューと費用の目安。PoC は PR のマージ、AWS は `production` の承認（承認する人の設定が無いと、反映は止まる） | [インフラ](./guide-infra.md#s-インフラ-インフラのリポジトリ) |
| 案件の状況を知る | `/status` | — | [入口のコマンド](./guide-ops.md#s-入口のコマンド) |
| どの Skill を使うかを引く | — | — | [Skill の一覧](./guide-ops.md#s-Skill-の一覧) |

まだ作っていない物は、各チームの頁に書いてある。

- PJ 管理: [提案書・計画の見直しなど](./guide-pj.md#s-作る成果物)
- マイグレーション: [材料から後の段](./guide-migration.md#s-段と担当)
- 入口: [文書名・機能名・画面名から直し始める入口](./backlog.md#s-131-144-と-2026-12-21-の決定-オーナーとの話から)

<span id="s-頁の一覧"></span>頁の一覧は[手引きの入口](./index.html)にある。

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
