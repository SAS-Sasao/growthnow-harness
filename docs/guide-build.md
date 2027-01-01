# 実装チームと PoC

<p class="lead">凍結した仕様書から、機能のまとまり（feature）ごとにアプリを作るチームである。テストを先に書き、実装し、レビューして、証拠を付けた PR を出す。</p>

- **凍結してから始まる**: 凍結した仕様書に入っていない feature は、始まらない。先に一部だけ見せる PoC は別である。
- **テストは緩めない**: テストを確定してから実装する。緩めてよいかは、人だけが決める。
- **ふだんは手元まで**: 何も選ばなければ、手元で動かして終わる。動く環境へ出すには、先に[インフラのチーム](./guide-infra.md)が環境を作る。

## 場面から探す

| 今の場面 | 打つ物 | 終わると |
|---|---|---|
| [仕様書を凍結した](./runbook.md#s-特定の機能を実装して-テストする)（実行手順書） | Issue にラベル `loop:run` | テスト済みの実装と証拠が、PR に出る |
| [開発の環境だけを先に作る](#s-開発の環境を先に作る) | `/env-setup` | テストを回せる環境ができる |
| [実装が止まった](#s-実装が止まった) | `/build-loop {Issue 番号} --mode 続き` | 止まった所から続きが進む |
| [動く環境へ出すと決めた](#s-動く環境へ出すと決めた) | `uv run python tools/deploy_gate.py check --target poc` | 実装を始める前に、環境が足りているかが分かる |
| [要件定義の途中で、画面を見せたい](#s-PoC) | `/poc` | 一部の機能だけが動く試作ができる |

<span id="s-このチームでできること"></span><span id="s-担当者の早見表"></span><span id="s-入口のコマンド"></span>`/` で始まる物は Claude Code に、`uv run` で始まる物はターミナルに打つ。どちらも案件のリポジトリで打つ。

## チームの構成図

テストを先に書いて確定し、実装し、3 つの観点のレビューを通すまで回す。仕様の誤りやテストの緩和が要るときは、止まって人に聞く。最後に人が受け入れる。

<p class="fig"><a href="./img/team-build.svg"><img src="./img/team-build.svg" alt="実装チームが、テスト・実装・レビュー・エビデンスの順に回し、人が受け入れる流れの図" style="width:100%;height:auto"></a></p>

図をクリックすると原寸で開く。

## 人が決めること

<span id="s-PM-が見る要点"></span>

| 決めること | いつ | 気をつけること |
|---|---|---|
| どこまで出すか（`local`・`poc`・`aws`） | Issue を作るとき | 既定は `local`。Issue の「デプロイ先」か、`/build-loop --deploy poc` で選ぶ。`poc` と `aws` は、環境の用意が要る |
| 止まったときの直し方 | ラベル `loop:blocked` が付いたとき | 仕様の誤りは設計に戻す。実装の側で直さない |
| テストや検査を緩めるか | 担当が求めたとき | 人だけが決める |
| 受け入れるか | 実装の PR | 証拠を見て、承認する |
| 本番へ出すか | デプロイのとき | 先に、承認する人を設定する。設定が無いと、AWS への反映は止まり、PoC は待たずに反映される（[environment の表](./guide-start.md#s-GitHub-の-secret-と変数)） |
| PoC のコードを本体に使うか | PoC を見せた後 | そのまま混ぜない |

## 段と担当

<span id="s-実装"></span>

| 段 | 担当 | すること |
|---|---|---|
| 環境の用意 | `env-engineer` | 確定した技術から、Dockerfile・`compose.yaml`・依存の定義と lock を書く |
| 1 テスト | `test-writer` | シナリオのステップ定義と単体テストを書き、落ちることを確かめる。リードが確定する |
| 2 実装 | `implementer` | テストを 1 件ずつ通し、形を整える |
| 3 レビュー | `review-spec`・`review-security`・`review-quality` | 仕様・セキュリティ・保守性の 3 つの観点で採点する |
| 4 エビデンス | `evidence-reporter` | 要件・シナリオ・テストの対応と結果を、PR にまとめる |
| 5 見た目 | リード | 画面の崩れを確かめる |
| 6 デプロイ | Actions の `deploy` | `poc`・`aws` のときだけ。人が起動する |
| PoC | `poc-builder` | 一部の機能だけを `poc/` に作る |

依存を足せるのは `env-engineer` だけである。`aws` へ出す台本（`deploy/aws.sh`）は、`release-engineer` が書く。

書いてよい場所と止められる操作は、どのチームも同じである（[hooks の一覧](./guide-ops.md#s-hooks-の一覧)）。

## 検査

| 何を確かめるか | 道具・担当 | 通る条件 |
|---|---|---|
| 確定の前に、テストが正しく落ちるか | `red_check.py` | テストの誤り・未確認・前から通るテストが 0 件 |
| テストを飛ばしていないか | `spec_check.py --build`（U4・U6） | 飛ばし・除外・一覧に無いテストが 0 件 |
| 順番を守ったか | `loop_check.py`（PR の CI） | 赤の記録があり、テストと実装が別の commit にある |
| 確定したテストを変えていないか | PR の CI | 一覧に載ったファイルが、前と同じ |
| できばえ | レビューの担当 3 人 | それぞれ 0.85 以上 |
| 外へ出してよいか | `deploy_gate.py` | 環境の記録が「反映済」で、値がそろっている |

<details class="note" markdown="1">
<summary>補足: テストの確定と、直し方</summary>

リードが、feature ごとの一覧を `docs/00-project/test-locks/` に残す。`tests/` の下のデータと補助のファイルも載る。載ったファイルは、担当が書き換えられない。

| 直したい理由 | 直し方 |
|---|---|
| 仕様が改訂され、新しい版で凍結した | リードが一覧を外し、テストを直して、確定し直す |
| 期待値が誤っていた | 人が一覧を消して、テストを直す。PR の CI は落ちるので、人が差分を確かめてマージする |

見る対象は、`tests/unit/`（`internal` を除く）と `tests/steps/` である。

</details>

## 手順

実装を始めてから受け入れるまでの手順は、[実行手順書](./runbook.md#s-特定の機能を実装して-テストする)にある。

### 開発の環境を先に作る

<p class="scene" markdown="1">場面: 仕様書を凍結した。実装の前に、手元で動かせる環境がほしい。ふだんは、実装の始めに自動で用意される。</p>

**1. 環境を作らせる**

```claude 案件のリポジトリ
/env-setup
```

起きること: 確定した技術から、Docker・依存の定義・テストの用意ができる。技術が確定していなければ、止まる。ドラフトの PR が出る。

**2. ドラフトの PR を読み、マージする**

よければ「Ready for review」を押し、マージする。

| 困ったとき | すること |
|---|---|
| 確定した技術が無いと言われて止まった | 設計を[実行手順書](./runbook.md#s-設計を承認して-仕様書を凍結する)の順で凍結してから打つ |

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 実装が止まった

<p class="scene" markdown="1">場面: Issue にラベル `loop:blocked` が付いた。上限の時間で終わった。</p>

**1. Issue のコメントで、理由を読む**

| 止まる理由 | すること |
|---|---|
| 仕様が誤っている・凍結した仕様に無い動きか技術が要る | 設計を直し、次の版で凍結する（[改訂](./guide-design.md#s-2-回目以降-改訂)） |
| テストか検査を緩めないと進まない | 緩めてよいかを、人が決める |
| 担当が「テストが間違っている」と言った | 仕様と見比べる。テストが誤っていれば、人が直す |
| 5 周しても通らない | レビューの指摘を読み、直す所を決める |
| 動く環境が無い | [準備](#s-動く環境へ出すと決めた)を済ませる |
| Issue の欄が足りない | 欄を埋める |
| feature が、凍結した版に入っていない | その feature を凍結する（[実行手順書](./runbook.md#s-設計を承認して-仕様書を凍結する)） |
| 上限の時間で終わった（ラベルは付かない） | そのまま続きを頼む |

**2. 直したら、ラベル `loop:blocked` を外す**

残っていると、案件リードの表示が「止まっている」のままになる。

**3. 続きを頼む**

```claude 案件のリポジトリ
/build-loop {Issue 番号} --mode 続き
```

新しい版で凍結し直したときは、`続き` を `改訂` に替える。Actions で回すなら、Issue の入口の欄を同じ値に直し、ラベル `loop:run` を付け直す。

**4. PR を読み、承認してマージする**

見る所は[実行手順書](./runbook.md#s-特定の機能を実装して-テストする)にある。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 動く環境へ出すと決めた

<p class="scene" markdown="1">場面: アプリを `poc` か `aws` へ出したい。Issue を作る前に済ませる。</p>

| 出す先 | どこまで | 要る用意 |
|---|---|---|
| `local`（既定） | 手元でテストと証拠まで | 無し |
| `poc` | Vercel と Neon | インフラのリポジトリで `/infra-team --env poc` を回し、環境の記録が「反映済」 |
| `aws` | AWS | 同じく `/infra-team --env aws`。`project.yaml` に `infra_repo` も書く |

**1. 環境の記録に、足りない物が無いかを見る**

```bash 案件のリポジトリ
uv run python tools/deploy_gate.py check --target poc
```

このコマンドが見るのは、環境の記録だけである。承認する人と鍵の設定は、次の手で確かめる。

**2. 残りの準備を、実行手順書の順に済ませる**

順は[実行手順書](./runbook.md#s-特定の機能を実装して-テストする)の「動く環境へ出すなら」の表にある。順を変えない。承認する人の設定が無いまま外へ出す設定に変えると、PoC は承認を待たずに反映される。AWS への反映は止まる。

**3. Issue を作って、実装を始める**

`local` で受け入れた後に出すと決めたときは、Issue は要らない。1 と 2 の後に、[実行手順書](./runbook.md#s-特定の機能を実装して-テストする)の「デプロイを起動する」へ進む。

| 困ったとき | すること |
|---|---|
| 環境の記録が無い・「反映済」でない | [インフラのチーム](./guide-infra.md#s-インフラ-インフラのリポジトリ)で環境を作り、記録の PR をマージする |
| 外へ出すコマンドが止められた | 出す先が `local` のままである。push・PR・CI は、`local` でも動く |
| Actions の変数が空だと出た | [GitHub の secret と変数](./guide-start.md#s-GitHub-の-secret-と変数)を登録する |
| `deploy/aws.sh` が無いと出た | `release-engineer` に書かせる。中身は、案件の技術で決まる |
| 反映が「承認する人が設定されていない」で止まった | environment `production` に承認する人を設定し、起動し直す |

<details class="note" markdown="1">
<summary>補足: 確かめが動く所と、見る道具</summary>

- 同じ確かめが、実装を始める前と、Actions の始めの両方で動く
- AI が自分の判断で `local` に替えて進めることはしない
- `poc` では、Node.js 22 以上と npx を見る。Vercel CLI は決まった版（69.5.1）を使う。トークンは環境変数 `VERCEL_TOKEN` で渡す
- `aws` では、AWS CLI v2 を見る

出した後の疎通は、手元でも確かめられる。応答の番号（既定 200）と、本文の手がかりの両方を見る。手がかりは、出したコミット（凍結の版は、前の版の本文にも同じ値で出るので数えない）。本文のコミットが違えば「落ちた」になる。本文にコミットが出ないとき、異常でも 200 を返す作りのときは、正しく動いているときだけ出る語を、環境の記録の `health_text` に書く。別の URL へ転送されたら不合格になる。「確かめていない」は合格ではない。

```bash 案件のリポジトリ
uv run python tools/deploy_gate.py smoke --target poc --md
```

</details>

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### PoC

<p class="scene" markdown="1">場面: 要件定義の途中で、画面の動きを発注元に見せたい。仕様書の凍結は要らない。</p>

**1. 作る機能を選んで頼む**

```claude 案件のリポジトリ
/poc FN-001,FN-004
```

番号を付けなければ、機能の一覧から選べる。

起きること: 見せる操作を 3〜5 本に絞り、`poc/` に作る。画面には「試作」と出る。データは架空の物だけを使う。

**2. 手元で動かして見る**

起動の仕方と、見せる操作は `poc/README.md` にある。

**3. ドラフトの PR を読み、マージする**

よければ「Ready for review」を押し、マージする。`poc/` は、本体のコードとは別のフォルダのまま残る。手元で見せるだけなら、6 へ進む。

**4. Vercel と Neon へ出すなら、準備をする**

- Vercel と Neon に、PoC のプロジェクトを作る。その番号を、変数 `VERCEL_PROJECT_ID`・`NEON_PROJECT_ID` に登録する
- 残りは[実行手順書](./runbook.md#s-特定の機能を実装して-テストする)の「動く環境へ出すなら」の表の、承認する人の設定から後と同じである。インフラのチームの環境の記録は要らない

**5. `main` から反映を起動し、GitHub の Actions の画面で承認する**

```bash 案件のリポジトリ
gh workflow run poc-deploy -f branch_name=poc-20270115
```

`branch_name` は Neon の枝の名前である。`poc-` で始め、英小文字・数字・`-` だけで書く。違うと止まる。

**6. 発注元に見せ、反応を要件に戻す**

反応は、要望と決定の候補として記録される。

<div class="check" markdown="1">

- `poc/` のコードを、本体に使うか。凍結した仕様を通っていないので、そのまま混ぜない
- 本物のデータが入っていないか

</div>

| 困ったとき | すること |
|---|---|
| 「ブランチ名は poc- で始める」と出た | `branch_name` を `poc-` で始め、英小文字・数字・`-` だけにする |
| 承認を待たずに反映された | environment `poc` に承認する人の設定が無い。[設定する](./guide-start.md#s-GitHub-の-secret-と変数) |

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

## 作る成果物

| 作る物 | 置く所 |
|---|---|
| 実装のコード | `src/` |
| 単体テスト | `tests/unit/{feature}/` |
| 内部結合のシナリオのステップ定義 | `tests/steps/{feature}/` |
| 外部結合のテスト | `tests/external/{feature}/` |
| 画面を通すテスト | `tests/e2e/` |
| 確定したテストの一覧 | `docs/00-project/test-locks/` |
| 受入の証拠（エビデンス） | PR の本文。テストの成績書は `out/evidence/成績書/`（Git に入れない） |
| デプロイの証拠 | Actions の成果物 `deploy-evidence-…`（URL・アプリの版・インフラの版・応答） |
| PoC | `poc/` |

## 見本

試しの案件（架空の医療機器の卸の販売管理。公開リポジトリ）で、手元で回した実装の PR と記録である。

| 作った物 | PR | 実行の記録 |
|---|---|---|
| 画面の共通部品 | [#25](https://github.com/SAS-Sasao/growthnow-trial-app/pull/25) | [記録](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/docs/00-project/runs/20261224-2320-build.yaml) |
| ログイン・利用者と権限 | [#27](https://github.com/SAS-Sasao/growthnow-trial-app/pull/27) | [記録](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/docs/00-project/runs/20261225-0053-build.yaml) |
| マスタの保守 | [#28](https://github.com/SAS-Sasao/growthnow-trial-app/pull/28) | [記録](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/docs/00-project/runs/20261225-0446-build.yaml) |

PoC とデプロイの見本は無い。

## 確かめていないこと

- Actions で回す実装（`build-loop`）と、PoC の反映（`poc-deploy`）。どちらも一度も動かしていない
- Actions の `deploy` と、Vercel・AWS への実際の反映
- `deploy/aws.sh` の中身
- インフラの今の状態。デプロイの確かめは環境の記録だけを見て、環境そのものは見ない

<details class="history" markdown="1">
<summary>経緯</summary>

- 2026-12-21 に、実行手順書から分けた
- デプロイ先の 3 つ（`local`・`poc`・`aws`）は 2026-12-20 に決めた

</details>
