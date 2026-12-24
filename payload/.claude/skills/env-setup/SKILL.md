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

## 2. 確かめる

1. `docker compose config`（書き方の誤り）
2. `docker compose up -d` → アプリのヘルスチェック・DB への接続 → `docker compose down`
3. 動かせない環境（Docker が無いなど）なら、確かめていないこととして返す

## 3. 終わり方

ブランチ `env/{YYYY-MM-DD}-{要旨}` で commit → push → `uv run python tools/gh_rest.py pr-create --draft --title "…" --body-file <本文のファイル>`。本文: 技術スタックの版・作ったファイル・確かめた結果・**確かめていないこと**。
