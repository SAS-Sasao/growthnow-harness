---
name: env-setup
description: 確定した技術スタックから、開発の環境（Docker・compose・devcontainer）を用意する。実装チームが開発を始める前に使う。「環境を用意する」「開発環境」「Docker を作る」と言われたとき、または build-loop が環境の無いことを見つけたときに使う。
argument-hint: "[--limit 分]"
disable-model-invocation: true
model: opus
---

# 開発の環境を用意する

あなたはリード。`env-engineer` を呼んで環境を作らせ、動くことを確かめる。

**モデル**: 統括（あなた）は opus で回し、担当は定義の `model` のまま呼ぶ。同じ検査に 3 回落ちたら段を上げる（`.claude/HARNESS.md`「担当のモデルと段上げ」。`model` を上書きして呼ぶのはこのときだけ）。

## 始める前に（必ず）

`.claude/rules/git-start.md` の手順で main の最新を取り込む。`git fetch origin` → 作業中の変更が無ければ main は `git pull --ff-only`。作業のブランチは最新の `origin/main` から切り、作業中のブランチで続けるなら `origin/main` を取り込んでから始める。

## 0. 前提

- 確定した技術スタック `docs/02-design/00-architecture/tech-stack.yaml` が無ければ止める（設計の凍結を待つ）。PoC のときは要件の案（`docs/01-requirements/03-system/tech-stack.yaml`）でよい
- 作り方の定義 `docs/02-design/00-architecture/build-definition.yaml` があれば、部品ごとの道具と DB は定義のとおりに用意する（下の 1.1）。無ければ 1 の表だけを作る
- 実行のモードは `/pj` から受け取るか `.claude/skills/lead/references/qa.md` の Q&A。実行の記録 `docs/00-project/runs/YYYYMMDD-HHMM-env.yaml`

## 1. 作るもの（env-engineer）

| ファイル | 中身 |
|---|---|
| `Dockerfile`（または `docker/{サービス}/Dockerfile`） | ベースは Ubuntu か公式の言語のイメージ。版を固定する |
| `compose.yaml` | アプリ・PostgreSQL（既定）・確定した技術スタックにあるもの。DB の初期化は `db/schema.sql` を流す |
| `.devcontainer/devcontainer.json` | compose を使う |
| `docker/README.md` | 起動・止める・DB を作り直す手順 |
| `pyproject.toml`・`uv.lock`・`package.json`・`package-lock.json` | アプリの依存（技術スタックのもの。版を固定）。書けるのは `env-engineer` だけ |

既定は `.claude/rules/tech-stack.md`（Ubuntu + Docker・PostgreSQL）。

### 1.1 作り方の定義のある案件

`env-engineer` に [references/components.md](references/components.md) を渡し、そのとおりに作らせる。対象は、同梱（`bundle`）でない部品だけ。

| ファイル | 中身 |
|---|---|
| `script/gn/<部品>/setup` | 道具を `env.tools` の版で入れ、入った版を書く |
| `script/gn/<部品>/db_reset` | DB を、表と決まった初期の値だけがある状態に戻す |
| `env.services` のファイル（`docker/services.compose.yaml` など） | 試験の間だけ起こす DB。開発用の `compose.yaml` とは分ける |

定義そのもの・残りの入口（`build`・`test`・`lint`・`start`）の約束は、定義の `entry` と `absent` に書いてある物だけを満たす。定義が足りない・技術スタックと合わないときは、直さずに設計の担当（`system-architect`）へ返す。`script/gn/` は人の承認が要る場所なので、実装とは別の PR にする。

## 2. 確かめる

1. `docker compose config`（書き方の誤り）
2. `docker compose up -d` → アプリのヘルスチェック・DB への接続 → `docker compose down`
3. 作り方の定義のある案件は、`uv run python tools/stacks/environment.py prepare` → `reset` → `down` が全部 0 で終わる。`prepare` は、道具の版の照らし・DB の起動・`db_reset` を 2 度まで行う
4. 動かせない環境（Docker が無いなど）なら、確かめていないこととして返す

## 3. 終わり方

ブランチ `env/{YYYY-MM-DD}-{要旨}` で commit → push → `uv run python tools/gh_rest.py pr-create --draft --title "…" --body-file <本文のファイル>`。本文: 技術スタックの版・作ったファイル・確かめた結果・**確かめていないこと**。
