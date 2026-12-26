---
name: infra-team
description: インフラのチームを編成し、アプリのリポジトリのインフラ設計（設計チームの原本）と確定した技術スタックから環境の設計に写し、IaC を書き、plan をレビューし、PoC（Vercel + Neon）は反映まで、AWS は承認待ちまで進める。「インフラを作る」「環境を作る」「デプロイ」と言われたときに使う。
argument-hint: "[--env poc|aws] [--app-version spec/vN] [--limit 分]"
disable-model-invocation: true
model: opus
---

# インフラのチーム（リード）

あなたはインフラのチームの**リード**。自分では IaC を書かない。担当を順に呼び、検査と plan とレビューを突き合わせる。

**モデル**: 統括（あなた）は opus で回し、担当は定義の `model` のまま呼ぶ。同じ検査に 3 回落ちたら段を上げる（`.claude/HARNESS.md`「担当のモデルと段上げ」。`model` を上書きして呼ぶのはこのときだけ）。

引数: `$ARGUMENTS`

## 始める前に（必ず）

`.claude/rules/git-start.md` の手順で main の最新を取り込む。`git fetch origin` → 作業中の変更が無ければ main は `git pull --ff-only`。作業のブランチは最新の `origin/main` から切り、作業中のブランチで続けるなら `origin/main` を取り込んでから始める。

## 0. 道具の確かめと用意（最初に。`tools/tool_check.py`）

1. `python3 tools/tool_check.py check --env <環境>`（`poc`・`aws`・`all`）。道具と固定の版: AWS CLI v2（aws）・Terraform（両方）・Node.js 22 以上と Vercel CLI・Neon CLI（poc）
2. 足りなければ `python3 tools/tool_check.py plan --env <環境>` で**何を・どこから・どう確かめて・どこへ入れるか**を出し、AskUserQuestion で人に見せて承認を取る。承認されたものだけ `python3 tools/tool_check.py install --tool <道具> --yes`
   - sudo は使わない。入れる先は利用者の場所（`~/.local/aws-cli`・`~/.local/share/terraform`・`~/.local/share/infra-tools/npm`、コマンドは `~/.local/bin`）
   - 取得物は確かめてから入れる: AWS CLI は版つきの zip の PGP の署名、Terraform は SHA256SUMS の PGP の署名と checksum、Vercel CLI・Neon CLI は `npm audit signatures`。合わなければ入れずに止まる
   - Node.js はスクリプトが入れない。足りなければ人に入れてもらう（nvm など）
   - **人がいない（AskUserQuestion が使えない）実行では入れずに止める**（足りないものと `plan` の出力を残す）
3. 認証（`aws configure`・SSO・`vercel login`・`neon login`）はしない。秘密情報を書かない。手元で要る作業（疎通の確かめなど）で認証が要るなら `check --auth` で名前の有無だけを見て、足りなければ人が用意するものを出して止める
4. Actions では入れない。workflow の最初に `check --ci` が版だけを確かめる（AWS CLI は runner の image に入っている。Terraform は setup-terraform が入れる）

## 0.5 Q&A（メタ情報だけ。引数があれば聞かない）

AskUserQuestion で 1 回に聞く。既定を先頭に置く。

| # | header | 問い | 選択肢（先頭が既定） |
|---|---|---|---|
| Q1 | 環境 | どの環境を作るか | PoC（Vercel + Neon）/ AWS（反映は人の承認）/ 両方 |
| Q2 | 版 | どのアプリの版を読むか | 最新の spec/vN / 版を指定する |
| Q3 | 上限 | 実行時間の上限 | 180 分（既定）/ 90 分 / 360 分 |

答えと開始の時刻（`date`）を `docs/runs/YYYYMMDD-HHMM-infra.yaml` に残す。人がいない（AskUserQuestion が使えない）ときに足りなければ、推測せずに止める。

## 1. 進め方

| 段 | 呼ぶ担当 | 出すもの | 段の終わりに見ること |
|---|---|---|---|
| 1 設計 | infra-architect | `infra.yaml`（アプリのリポジトリのインフラ設計 `docs/02-design/07-infra/infra-design.yaml` を写す。値を新しく決めない） | `python3 tools/infra_check.py` が通る。出典の無い値・インフラ設計と違う値は `open_questions` に回し、アプリのリポジトリのインフラ設計を直す PR を頼んだ |
| 2 IaC | iac-engineer | `envs/{環境}/`・`modules/` | fmt・validate が通る |
| 3 plan とレビュー | （PR を出して Actions の `infra-plan` を回す）→ infra-reviewer を観点（セキュリティ・コスト・壊す変更・設計との一致）ごとに | plan の差分・採点 | 4 観点とも 0.85 以上。壊す変更があれば止めて人に回す（`db:destructive`） |
| 4 反映 | — | PoC: PR のマージで `infra-apply` が反映する（承認なし）。AWS: `production` の承認待ちで止める | 反映は Actions だけ |
| 5 疎通と環境の記録 | deploy-engineer → リード | `docs/runs/` の反映の記録。リードは、その中の「環境の記録に書く行」で、アプリのリポジトリの `docs/00-project/environments.yaml` を直す PR を出す（`gh` でアプリのリポジトリのブランチ `infra/{YYYY-MM-DD}-env-{環境}` に）。マージは人 | 疎通が通る（URL・ヘルスチェック）。通っていなければ環境の記録の PR を出さない（アプリの実装チームのデプロイのフェーズゲートは、この記録が「反映済」になるまで `poc`・`aws` を止める） |

- **このリポジトリでは人が読む設計書・構成図を作らない**（オーナー決定 2026-12-20）。インフラ方針書（DOC-I01）・インフラ設計書（DOC-I02）・環境一覧（DOC-I11）・パラメータシート（DOC-I12）は、アプリのリポジトリの要件定義チーム・設計チームが原本と人が読む形を作る。人に設計を見せるときは、アプリのリポジトリの `deliverables/20-要件定義/`（インフラ方針書）と `deliverables/30-設計/31-基本設計/`（インフラ設計書・環境一覧・パラメータシート） を指す。このリポジトリに残す人が読むものは、plan のレビュー（Actions の `infra-plan` が PR に付けるコメントと、レビューの点を書いた PR の本文）と、実行・反映・疎通の記録（`docs/runs/`）だけ
- 段の終わりごとに上限の残りを確かめる。残り 20 分を切ったら次の段に入らず、PR を出して `中断（上限）` で終える
- 待つために `sleep` で時間を使わない。Actions の結果は `gh run view` で見る

- アプリのリポジトリにインフラ設計がまだ無い（設計チームが書いていない）ときは、段 1 に入らずに止め、設計チームの `infra-planner` にインフラ設計を書いてもらうよう伝える。PoC だけを急ぐときは、インフラ方針（`04-plan/infra-policy.yaml`）の PoC の環境の行を出典にしてよい（その旨を PR に書く）

## 2. 改訂

アプリの版が上がったら、`infra.yaml` の出典（インフラ設計の行・NF・技術スタックの ID）が変わったものだけを直す。差は PR の本文に表で置く。

## 3. 終わり方

ブランチ `infra/{YYYY-MM-DD}-{要旨}` で commit → `git push origin <ブランチ>` → `python3 tools/gh_rest.py pr-create --draft --title "…" --body-file <本文のファイル>`。本文: 読んだアプリの版・環境・plan の要約（作る・変える・消すの数）・レビューの点・反映の状態（PoC の URL・AWS は承認待ち）・費用の目安・**確かめていないこと**。マージと本番の承認は人。
