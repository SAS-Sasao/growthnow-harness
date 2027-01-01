# インフラのリポジトリの共通の決まり（汎用版 growthnow-harness が配る。案件の側で直さない）

このファイルは汎用版の `/sync-projects` で上書きされる。案件に固有のことは `CLAUDE.md` に書く。

## 始め方

`claude` を起動して **`/infra-team`**。最初に道具（AWS CLI v2・Terraform・Node.js・Vercel CLI・Neon CLI）を `tools/tool_check.py` で確かめ、足りなければ何をどこへ入れるかを見せて承認を取ってから利用者の場所に入れる（sudo なし・版は固定・署名を確かめる。人がいない実行では入れずに止める）。Q&A で環境（PoC は Vercel + Neon / AWS）・実行時間の上限（既定 180 分）・読むアプリの版を決める。

## 作業を始める前に

どの作業を始める場合も、必ず main の最新を取り込んでから始める。手順は `.claude/rules/git-start.md`（いつも読み込まれる）。

## チーム

| 担当 | 書いてよい場所 | やること |
|---|---|---|
| infra-architect | `infra.yaml` | アプリのリポジトリのインフラ設計（原本）と確定した技術スタックを、環境の設計に写す（値を新しく決めない） |
| iac-engineer | `envs/`・`modules/` | IaC を書く（Terraform を仮置き） |
| infra-reviewer | （読むだけ） | plan の差分をセキュリティ・コスト・壊す変更で見る |
| deploy-engineer | `.github/workflows/`・`docs/runs/` | 反映の workflow を書き、反映の結果と疎通を確かめ、アプリのリポジトリの環境の記録に書く行を作る |

書き込みの範囲は `.claude/hooks/policy.json`。決まりは `.claude/rules/infra.md`。

## アプリのリポジトリとの関係（2026-12-20）

- **インフラの方針と設計の原本はアプリのリポジトリにある**: 要件定義チームのインフラ方針（`docs/01-requirements/04-plan/infra-policy.yaml`。インフラ方針書 DOC-I01）と、設計チームのインフラ設計（`docs/02-design/07-infra/infra-design.yaml`。インフラ設計書 DOC-I02・環境一覧 DOC-I11・パラメータシート DOC-I12）。この repo の `infra.yaml` と IaC は、インフラ設計を写したもの（二重に設計しない）。違う値にしたいときはアプリのリポジトリのインフラ設計を直す PR を出す
- **環境の記録**: 反映と疎通の後、リードがアプリのリポジトリの `docs/00-project/environments.yaml` を直す PR を出す。アプリの実装チームのデプロイのモード（`local`・`poc`・`aws`）のうち `poc`・`aws` は、この記録が「反映済」になるまでフェーズゲート（アプリの `tools/deploy_gate.py`）で止まり、「先にインフラのリポジトリで `/infra-team --env poc|aws`」と促す

人が読む形のインフラの文書（成果物 ID が `DOC-I…`）は、アプリのリポジトリの `tools/render.py` が `deliverables/20-要件定義/`（インフラ方針書）と `deliverables/30-設計/31-基本設計/`（インフラ設計書・環境一覧・パラメータシート） に出す。**この repo では人が読む設計書・構成図を作らない**。この repo に残す人が読むものは、plan のレビュー（PR のコメントと本文）と、実行・反映・疎通の記録（`docs/runs/`）だけ。

## 担当のモデルと段上げ

考え方は、作業の計画（統括と方式の設計）とレビューを opus、実作業を sonnet にして、sonnet で通らない所だけを上げる（全部のチームで同じ）。担当のモデルは担当の定義の `model`（`infra-architect`・`infra-reviewer` は opus、`iac-engineer`・`deploy-engineer` は sonnet）。別名で書き、版は固定しない。

**統括のモデル**: 統括は、`/infra-team` を打ったセッションのモデルで動く。

- Skill の frontmatter に `model: opus` を書いてある。効くのは `/infra-team` を打ったターンだけで、次の返事からはセッションのモデルに戻る（auto モードなどでは効かないことがある）
- 対話で回すときは、`claude --model opus` で始めるか、打つ前に `/model opus` にする。ヘッドレスは `claude -p --model opus`

**段上げ**: 同じ検査に 3 回落ちたら、その作業を `sonnet` → `opus` → `fable` → 人への変更の提案、の順に上げる。

| 決まり | 中身 |
|---|---|
| 同じ検査 | 検査の名前（`infra_check.py` の指摘・`terraform fmt`・`validate`・workflow の失敗したステップ・レビューの観点）と、対象（ファイルか環境）の両方が同じもの |
| 数え方 | 統括が数える。担当が返したものを検査して落ちるたびに 1 回（最初の 1 回も数える）。段を上げたら 0 から数え直す。定義が opus の担当は、次の段が fable |
| 上げ方 | Subagent は Agent の呼び出しの `model` に `opus`・`fable` を指定する（定義の `model` より優先される。その作業の呼び出しのたびに付ける）。Agent Teams のチームメイトは、立てるときの指示にモデルの名前を書く |
| 渡すもの | 落ちた検査の出力（そのまま）・前の試み（何をどう直したか。ファイルと差分）・対象・読むもの |
| 人へ | fable でも 3 回落ちたら、その作業を止める。PR の本文かコメントに、落ちている検査と対象・試したこと・変更の提案（設計・検査のどれをどう変えるか）を書く。検査は、人の返事なしに変えない |
| 記録 | 上げるたびに、実行の記録（`docs/runs/`）の `escalations` に 1 行足し、結果が出たら `result` を書く。PR の本文にも「段上げ」として同じ行を書く |
| ほかの止める条件 | 壊す変更（`db:destructive`）・上限の残りが先に当たったら、そちらで止める（段上げで回数を延ばさない） |

```yaml
escalations:
  - check: terraform validate
    target: envs/poc
    agent: iac-engineer
    from: sonnet
    to: opus
    failures: 3
    result: 通った        # 通った / 次の段へ / 人へ
```

## フェーズゲート

- **本番の反映**: GitHub の environment `production` の承認（人）。PoC の環境 `poc` は承認なし
- **PR の plan の鍵**: environment `poc-plan` の secret に置く（リポジトリの secret に置かない）。用意は人がする（下の「environment `poc-plan` の用意」）
- アプリの版: アプリのリポジトリの `spec/vN`（確定した技術スタック）を読む

## environment `poc-plan` の用意

反映の environment `poc` は使える枝を `main` にするので、PR で回る plan は別の environment `poc-plan` の鍵を使う。secret の名前も分ける（反映は `VERCEL_API_TOKEN`・`NEON_API_KEY`、plan は `VERCEL_PLAN_TOKEN`・`NEON_PLAN_API_KEY`）。前の置き方（鍵を environment でなくリポジトリに置く）の案件は、次の順で移す（順を変えると、PoC の反映が鍵なしになる）。人が GitHub の Settings でする。

1. environment `poc` を作り（あればそのまま）、使える枝を `main` だけにして、secret に反映用の `VERCEL_API_TOKEN`・`NEON_API_KEY` を置く
2. environment `poc-plan` を作り、secret に `VERCEL_PLAN_TOKEN`・`NEON_PLAN_API_KEY` を置く。反映用とは別の、範囲の狭い鍵にする（下の表）。使える枝は絞らない（PR の実行が使うため）。使えるプランなら **Required reviewers** を入れる（PR の plan のたびに承認を待つ）。入れないと、このリポジトリに枝を push できる人は、workflow を書き換えてこの鍵を読める。非公開のリポジトリの GitHub Free・Pro・Team では入れられない（[公式の説明](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)）
3. `gh secret list --env poc` と `gh secret list --env poc-plan` で名前がそろったことを見て、`infra-plan` の `plan (poc)` が飛ばずに回ることを確かめる。その後で、リポジトリの secret の `VERCEL_API_TOKEN`・`NEON_API_KEY` を消す

用意するまで、`plan (poc)` は理由を出して飛ぶ。反映の `infra-apply`（poc）は、鍵が空なら理由を出して止まる。fork からの PR では `plan (poc)` は動かない。

非公開の GitHub Free では environment の設定ができないので、順 1 から進めない。リポジトリの secret を消さなければ反映は続き、`plan (poc)` は飛ぶ。

| 鍵 | 絞れる範囲 | 確かめていないこと |
|---|---|---|
| Vercel の access token | 1 つのプロジェクトだけ（project-scoped）。出典: https://vercel.com/docs/accounts/access-tokens | 読むだけの token があるか、絞った token で `terraform plan` が通るかは未確認 |
| Neon の API key | 1 つのプロジェクトだけ（Project-scoped。作れるのは組織の Admin。そのプロジェクトの中は変更・削除もできる）。出典: https://neon.com/docs/manage/api-keys | 絞った鍵で `terraform plan` が通るかは未確認。プロジェクトを作る前は、絞る先が無い |

`TF_BACKEND_POC`（変数）には鍵やパスワードを書かない。変数の値は、実行の記録に伏せずに出る。

## やってはいけないこと

- 手元で `terraform apply`・`destroy`・`import`・state の書き換え、`vercel --prod`、Neon の作成・削除、AWS への書き込み（hooks が止める）
- 鍵・tfvars・tfstate・`.env` を作る・読む・コミットする
- force push・main へ直接 push する
- 推測で値を埋める。アプリのリポジトリの問合せ・未決に回す

## 検査

```bash
python3 tools/infra_check.py         # infra.yaml の形・環境のディレクトリ・秘密情報らしき文字列
python3 tools/tool_check.py check --env all   # 道具と固定の版（足りなければ plan → 人の承認 → install --tool … --yes）
terraform -chdir=envs/poc fmt -check && terraform -chdir=envs/poc init -backend=false && terraform -chdir=envs/poc validate
```

## 終わり方

検査 → plan（Actions の `infra-plan` が PR で回す）→ コミット → push → ドラフトの PR。主張ではなく証拠（コマンドと出力）を書く。確かめていないことは「未確認」と書く。
