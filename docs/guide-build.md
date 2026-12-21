# 実装チームと PoC

実装チームは、凍結した仕様をもとに、環境の用意と feature ごとの実装のループを回す。この頁は、そのチームの手順と、要件定義の途中で画面の動きを見せる PoC の手順をまとめる。

| 項目 | 内容 |
|---|---|
| 作成日 | 2026-12-21（旧 実行手順書から分割） |
| 対象 | 汎用版（版は[改版履歴](./changelog.md)） |
| 読む人 | PM・実装の担当 |
| 関連 | [設計チーム](./guide-design.md)・[インフラ](./guide-infra.md)・[ハーネスの設計](./harness-design.md) |

## このチームでできること

- 凍結した仕様（タグ `spec/vN`）の feature ごとに、テストを書く → 確定する → 実装する → レビューのループを回す（`build-loop`）
- 環境（Dockerfile・`compose.yaml`・`.devcontainer/`）を用意する（`env-engineer`）
- デプロイのモード（`local` 既定・`poc`・`aws`）を選んで、受入のエビデンスを出す
- 要件定義の途中で画面の動きを見せたいとき、一部の機能だけ先に作る（PoC）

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
- デプロイ: `release-engineer` が `deploy/aws.sh` を書く（モード `aws`）
- PoC: `poc-builder`

ループの中の担当の一覧は、この手順書に無い（Skill `/build-loop` の定義が正。確かめていない）。

## 作る成果物

- 実装のコードとテスト（置き場はこの手順書に書いていない。確かめていない）・受入のエビデンス（`deliverables/50-build/`。E2E のエビデンス）・デプロイのエビデンス（workflow `deploy` の成果物 `deploy-evidence-…`）
- PoC のコード（`poc/`。凍結した仕様を通らない。そのまま本体には混ぜない）

## 手順

### 実装

Issue をひな形「実装のループ」で作り、ラベル `loop:run` を付ける。Actions が環境の用意（`env-engineer`：Dockerfile・`compose.yaml`）と、feature ごとのループ（テストを書く → 確定する → 実装する → レビュー）を回す。止まったときはラベル `loop:blocked` が付き、Issue に理由が書かれる。

手元で回すときは `/pj`（範囲: 実装まで）か `/build-loop {Issue 番号}`。

**デプロイのモード**（2026-12-20）: Issue のひな形の「デプロイ先」か `/build-loop --deploy`、無ければ `project.yaml` の `run.deploy`（既定 `local`）。

| モード | どこまで | 用意が要るもの |
|---|---|---|
| `local`（既定） | ローカルで実施まで（テストとエビデンス） | 無し |
| `poc` | Vercel + Neon の簡易デプロイまで | インフラのリポジトリの `/infra-team --env poc` で PoC の環境を作り、環境の記録が「反映済み」 |
| `aws` | AWS へのデプロイ | インフラのリポジトリの `/infra-team --env aws` で AWS の環境を作り、環境の記録が「反映済み」。`project.yaml` の `infra_repo` |

`poc`・`aws` は、環境の記録（`docs/00-project/environments.yaml`。**インフラのチームが反映と疎通の後に PR で書く**）を見るフェーズゲート（`tools/deploy_gate.py`）が、Skill の頭（ループに入る前）と Actions（`build-loop` の最初の step・`deploy` の `gate` の job と各 job の頭）の両方で止める。止まると、足りないもの（環境の記録が無い・状態が「反映済み」でない・URL や反映日が無い・Actions の変数が空 など）と「先にインフラのリポジトリで `/infra-team --env aws`」が出る。AI の判断で `local` に落として進めることはしない。

```bash 案件のリポジトリ
uv run python tools/deploy_gate.py check --target aws      # 用意ができているか（止まれば終了コード 1）
gh workflow run deploy -f target=poc                        # ループの後に人が起動する。疎通の後に成果物 deploy-evidence-poc（URL・アプリの版・インフラの版・応答）
uv run python tools/deploy_gate.py smoke --target poc --md  # 手元で疎通とエビデンス
```

`aws` の job は `deploy/aws.sh`（`release-engineer` が書く。中身は案件の技術スタックで決まる）を呼ぶ。無ければ止まる。

Actions のフェーズゲート（`--ci`）は道具も見る: `poc` は Node.js 22 以上と npx（Vercel CLI は `vercel@69.5.1` に固定して npx で呼ぶ。トークンは環境変数 `VERCEL_TOKEN` で渡し、`--token` は使わない）、`aws` は AWS CLI v2（runner の image に入っている前提。無ければ止まる）。Vercel CLI の版はインフラのリポジトリの `tool_check.py` と同じにし、汎用版のテストが突き合わせる。

```bash 案件のリポジトリ
gh issue create --template build-loop.md --title "実装: {feature の名前}"
gh issue edit {Issue 番号} --add-label loop:run    # Actions のループが動き出す
```

### PoC

要件定義の途中で画面の動きを見せたいときは、`/pj` の入口で「PoC」を選ぶ。`poc-builder` が、凍結していない仕様で一部の機能だけを `poc/` に作り、Vercel + Neon に出す（workflow `poc-deploy`）。

- 画面は Skill `frontend-design` に従って作る（決まりきった見た目を避ける）
- 顧客の反応は、要望と決定として要件に戻す
- `poc/` のコードを本体へ持ち上げるかは人が決める。そのまま本体には混ぜない

## 見本

実装のループと PoC は、試しの案件で回していない。見本の成果物は無い（確かめていない）。環境の用意の元になる設計の見本は[設計チームの頁](./guide-design.md)、環境の設計の見本は[インフラの頁](./guide-infra.md)を見る。

## 確かめていないこと

- Actions の `build-loop`・`poc-deploy`・`infra-plan`・`infra-apply` は一度も動かしていない
- 実装チームのデプロイ（workflow `deploy`・`build-loop` のフェーズゲートの step）は GitHub の上で動かしていない。Vercel・AWS への実際のデプロイと、`deploy/aws.sh` の中身は未確認。フェーズゲートはインフラのリポジトリの状態を直接は見ない（環境の記録だけを見る）
- 試しの案件で実装のループを回した見本が無い
