# 実装チームと PoC

実装チームは、凍結した仕様をもとに、環境の用意と feature ごとの実装のループを回す。この頁は、手順と、要件定義の途中で画面の動きを見せる PoC の手順をまとめる。

| 項目 | 内容 |
|---|---|
| 対象 | 汎用版（版は[改版履歴](./changelog.md)） |
| 読む人 | PM・実装の担当 |
| 関連 | [設計チーム](./guide-design.md)・[インフラ](./guide-infra.md)・[ハーネスの設計](./harness-design.md) |

## このチームでできること

- 凍結した仕様（タグ `spec/vN`）の feature ごとに、テストを書く → 確定する → 実装する → レビューのループを回す（`build-loop`）
- 環境（Dockerfile・`compose.yaml`・`.devcontainer/`）と、アプリの依存の定義・lock を用意する（`env-engineer`。実装の担当は依存を書けず、足したいときは `env-engineer` に頼む）
- `project.yaml` の `run.deploy` が `local`（既定。未設定も同じ）の間は、AI が外へ公開・反映するコマンドを守りが止める（push・PR・CI・マージはふだんどおり。`poc`・`aws` に変えるのは人で、main にマージする。守りは作業中の値と main の値の両方を読む）
- デプロイのモード（`local` 既定・`poc`・`aws`）を選んで、受入のエビデンスを出す
- 要件定義の途中で画面の動きを見せたいとき、一部の機能だけ先に作る（PoC）

## PM が見る要点

| 見る点 | 内容 |
|---|---|
| いつ回すか | 仕様書の凍結（`spec/vN`）の後、feature ごと。PoC は要件定義の途中でも回せる |
| 次へ進む条件 | ループの PR がそろう（テストが通る・レビュー 3 観点が 0.85 以上・エビデンス）。人が PR を承認する |
| PM が判断する所 | デプロイのモード（`local`・`poc`・`aws`）・`loop:blocked` の対処・テストや検査の緩和（人だけ）・`production` の承認・PoC のコードを本体に使うか |

## 担当者の早見表

| やりたいこと | コマンド・操作 | この頁の節 |
|---|---|---|
| 特定の機能を実装・テストする | Issue にラベル `loop:run` | [実装](#s-実装) |
| 手元でループを回す | `/build-loop {Issue 番号}` | [実装](#s-実装) |
| 開発の環境を用意する | `/env-setup` | [入口のコマンド](#s-入口のコマンド) |
| デプロイの用意を確かめる | `deploy_gate.py check --target aws`（手元） | [実装](#s-実装) |
| デプロイする | Actions の `deploy` | [実装](#s-実装) |
| 一部の機能だけ先に作る | `/pj` の入口で「PoC」か `/poc` | [PoC](#s-PoC) |

## 手順

### 実装

<p class="scene" markdown="1">場面: 仕様書を凍結した（タグ `spec/vN`）。</p>

<div class="steps" markdown="1">

1. Issue をひな形「実装のループ」で作る。デプロイのモードを選ぶ。
2. ラベル `loop:run` を付ける（手元で回すときは `/pj`〈範囲: 実装まで〉か `/build-loop {Issue 番号}`）。
3. PR のテスト・レビュー・エビデンスを確かめ、承認する。
4. `poc`・`aws` のときは、Actions の `deploy` を起動する。

</div>

モードは、Issue のひな形の「デプロイ先」か `/build-loop --deploy` で選ぶ。指定が無ければ `project.yaml` の `run.deploy`（既定 `local`）。

| モード | どこまで | 用意が要るもの |
|---|---|---|
| `local`（既定） | ローカルで実施まで（テストとエビデンス） | 無し |
| `poc` | Vercel + Neon の簡易デプロイまで | インフラのリポジトリの `/infra-team --env poc` で PoC の環境を作り、環境の記録が「反映済」 |
| `aws` | AWS へのデプロイ | インフラのリポジトリの `/infra-team --env aws` で AWS の環境を作り、環境の記録が「反映済」。`project.yaml` の `infra_repo` |

<div class="auto" markdown="1">

環境の用意（`env-engineer`：Dockerfile・`compose.yaml`）と、feature ごとのループ（テストを書く → 確定する → 実装する → レビュー）を回す。確定の前に、テストが落ちた理由を `tools/red_check.py` で分け、テストの誤り・未確認（足りない名前が設計と合いきらないもの）・実装の前から通るテストが無いことを確かめる。ループは二重の輪で回す（受け入れのシナリオのステップ定義を先に書いて赤を見る → 単体テストの赤 → 確定 → 1 件ずつ緑とリファクタ → シナリオの緑。手順は Skill `build-loop` の 2.5 節）。順・赤の記録・テストと実装を混ぜないこと・シナリオの結び付けは、案件の CI が PR で `tools/loop_check.py` で見る。止まったときはラベル `loop:blocked` が付き、Issue に理由が書かれる。

</div>

<div class="check" markdown="1">

- `loop:blocked` の理由と対処
- テストや検査の緩和（人だけが決める）
- `production` の承認

</div>

<details class="note" markdown="1">
<summary>補足: <code>poc</code>・<code>aws</code> が止まる条件（デプロイのフェーズゲート）</summary>

`poc`・`aws` は、環境の記録（`docs/00-project/environments.yaml`。**インフラのチームが反映と疎通の後に PR で書く**）を見るフェーズゲート（`tools/deploy_gate.py`）が、Skill の頭（ループに入る前）と Actions（`build-loop` の最初の step・`deploy` の `gate` の job と各 job の頭）の両方で止める（`gate` の job は secret を読まず、secret は environment を使う job の頭で見る）。外に出す job は environment（`poc`・`production`）を使い、人の承認を待つ（設定の手順は `.claude/HARNESS.md`「脅威の見方」、確かめは `tools/publish_keys.py`）。止まると、足りないもの（環境の記録が無い・状態が「反映済」でない・URL や反映日が無い・Actions の変数が空 など）と「先にインフラのリポジトリで `/infra-team --env aws`」が出る。AI の判断で `local` に落として進めることはしない。

`aws` の job は `deploy/aws.sh`（`release-engineer` が書く。中身は案件の技術スタックで決まる）を呼ぶ。無ければ止まる。

Actions のフェーズゲート（`--ci`）は道具も見る: `poc` は Node.js 22 以上と npx（Vercel CLI は `vercel@69.5.1` に固定して npx で呼ぶ。トークンは環境変数 `VERCEL_TOKEN` で渡し、`--token` は使わない）、`aws` は AWS CLI v2（runner の image に入っている前提。無ければ止まる）。Vercel CLI の版はインフラのリポジトリの `tool_check.py` と同じにし、汎用版のテストが突き合わせる。

</details>

<details class="note" markdown="1">
<summary>補足: ターミナルから打つコマンド</summary>

```bash 案件のリポジトリ
uv run python tools/gh_rest.py issue-create --title "実装: {feature の名前}" --label team:build --body-file {.github/ISSUE_TEMPLATE/build-loop.md の --- の後を写して埋めたファイル}
uv run python tools/gh_rest.py issue-labels {Issue 番号} --add loop:run    # Actions のループが動き出す
uv run python tools/deploy_gate.py check --target aws      # 用意ができているか（止まれば終了コード 1）
gh workflow run deploy -f target=poc                        # ループの後に人が起動する。疎通の後に成果物 deploy-evidence-poc（URL・アプリの版・インフラの版・応答）
uv run python tools/deploy_gate.py smoke --target poc --md  # 手元で疎通とエビデンス
```

</details>

### PoC

<p class="scene" markdown="1">場面: 要件定義の途中で画面の動きを見せたい。</p>

<div class="steps" markdown="1">

1. `/pj` の入口で「PoC」を選ぶ（か `/poc`）。
2. 出た画面を顧客に見せ、反応を要望と決定として要件に戻す。
3. `poc/` のコードを本体へ持ち上げるかを決める。

</div>

<div class="auto" markdown="1">

`poc-builder` が、凍結していない仕様で一部の機能だけを `poc/` に作り、Vercel + Neon に出す（workflow `poc-deploy`）。画面は Skill `frontend-design` に従って作る（決まりきった見た目を避ける）。

</div>

<div class="check" markdown="1">

- `poc/` のコードを本体へ持ち上げるかは人が決める。そのまま本体には混ぜない

</div>

## チームの構成図

入口の Skill、段ごとの担当（model つき）、道具と検査、hooks、成果物、人がかかわる所を 1 枚にした。数は 担当 9・Skill 6・hooks 7・道具 5。拾った元は、案件のリポジトリの雛形（`payload/`・`payload-infra/`）の `.claude/skills/`・`.claude/agents/`・`.claude/hooks/`・`tools/`。

<p class="fig"><a href="./img/team-build.svg"><img src="./img/team-build.svg" alt="実装チームと PoC の構成の図" style="width:100%;height:auto"></a></p>

色の意味は全部の図でそろえてある（青 = 入口・段、緑 = 担当・チーム、橙 = 道具・検査、紫 = hooks、赤 = 人、灰 = 成果物）。破線は案（未実装）。◆ は model が opus の担当。図をクリックすると原寸で開く。

## 入口のコマンド

| コマンド | いつ | 備考 |
|---|---|---|
| Issue のラベル `loop:run` | 凍結の後 | Actions がループを回す |
| `/pj`（範囲: 実装まで）・`/build-loop {Issue 番号}` | 手元で回すとき | |
| `/env-setup` | 環境の用意 | ふだんは `/pj` から |
| `/pj`（入口: PoC）・`/poc` | PoC | 凍結していない仕様で一部の機能だけ |

## 段と担当

- 環境の用意: `env-engineer`（Dockerfile・`compose.yaml`）。確定した技術スタックだけを読む（[ハーネスの設計 7](./harness-design.md)）
- feature ごとのループ: テストを書く → 確定する → 実装する → レビュー。止まったときはラベル `loop:blocked` が付き、Issue に理由が書かれる
- テストの確定: 統括が `tools/test_lock.py lock` で feature ごとの一覧（`docs/00-project/test-locks/`）に残し、Git に入れる。確定の時点で `tests/` の下にあったデータ・補助のモジュールも載る。載ったファイルは担当が書き換えられない。仕様の改訂（新しい凍結の版で `specs/` が変わった）のときは統括が `unlock` してから直す。それ以外で期待値を直すのは人で、一覧を消してからテストを直す
- 契約のテスト（`tests/unit/` の internal 以外と `tests/steps/`）は、飛ばし・除外・収集の失敗があると `spec_check.py --build`（U4）が落ちる。一覧がある案件では、一覧に無い契約のテスト（U6）も落ちる。PR の CI は、main にあった一覧が消えるか、載っていたファイルの指紋が変わると落ちる（仕様の改訂で確定し直した分と、同期が直した分は通る）。人が期待値を直した PR も落ちるので、人が差分を確かめてマージする
- デプロイ: `release-engineer` が `deploy/aws.sh` を書く（モード `aws`）
- PoC: `poc-builder`

ループの中の担当の一覧は、この手順書に無い（Skill `/build-loop` の定義が正。確かめていない）。

## 作る成果物

- 実装のコードとテスト（置き場はこの手順書に書いていない。確かめていない）・受入のエビデンス（PR の本文の要件・シナリオ・テストの対応表。テストの成績書は `out/evidence/成績書/{テストの段}/` に出し、Git に入れない）・デプロイのエビデンス（workflow `deploy` の成果物 `deploy-evidence-…`）
- PoC のコード（`poc/`。凍結した仕様を通らない。そのまま本体には混ぜない）

## 見本

実装のループと PoC は、試しの案件で回していない。見本の成果物は無い（確かめていない）。環境の用意の元になる設計の見本は[設計チームの頁](./guide-design.md)、環境の設計の見本は[インフラの頁](./guide-infra.md)を見る。

## 確かめていないこと

- Actions の `build-loop`・`poc-deploy`・`infra-plan`・`infra-apply` は一度も動かしていない
- 実装チームのデプロイ（workflow `deploy`・`build-loop` のフェーズゲートの step）は GitHub の上で動かしていない。Vercel・AWS への実際のデプロイと、`deploy/aws.sh` の中身は未確認。フェーズゲートはインフラのリポジトリの状態を直接は見ない（環境の記録だけを見る）
- 試しの案件で実装のループを回した見本が無い

<details class="history" markdown="1">
<summary>経緯（いつ決めたか）</summary>

- この頁は、旧 実行手順書から分割した（2026-12-21）
- デプロイのモード（`local`・`poc`・`aws`）: 2026-12-20

</details>
