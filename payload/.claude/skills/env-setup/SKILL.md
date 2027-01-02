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
- 作り方の定義 `docs/02-design/00-architecture/build-definition.yaml` があれば、部品ごとの道具と DB は定義のとおりに用意する（下の 1.1）。無ければ 1 の表だけを作る。**確定した技術スタックに同梱の組み合わせと違う部品があるのに定義が無ければ止める**（`system-architect` に返す。見分け方は `.claude/rules/build-definition.md`）
- DB が PostgreSQL でないのに、`templates/standards/data.yaml` の `reserved_words`・`max_bytes` が PostgreSQL の値のままなら止める。その DB の値に人が直し、`uv run python tools/data_std.py` でテーブルの名前を見直してから始める
- 定義があるのに main に入っていなければ、人の承認を待つ（同じ決まりの「人の承認」）
- 実行のモードは `/pj` から受け取るか `.claude/skills/lead/references/qa.md` の Q&A。実行の記録 `docs/00-project/runs/YYYYMMDD-HHMM-env.yaml`

## 1. 作るもの（env-engineer）

| ファイル | 中身 |
|---|---|
| `Dockerfile`（または `docker/{サービス}/Dockerfile`） | ベースは Ubuntu か公式の言語のイメージ。版を固定する |
| `compose.yaml` | アプリ・DB（既定は PostgreSQL）・確定した技術スタックにあるもの。DB の初期化は、同梱の組み合わせでは `db/schema.sql` を流す。この DDL は PostgreSQL の書き方なので、ほかの DB には流さない |
| `.devcontainer/devcontainer.json` | compose を使う |
| `docker/README.md` | 起動・止める・DB を作り直す手順 |
| `pyproject.toml`・`uv.lock`・`package.json`・`package-lock.json` | 同梱の組み合わせのアプリの依存（技術スタックのもの。版を固定）。書けるのは `env-engineer` だけ。作り方の定義のある部品では、分類 `depends` のファイル |

既定は `.claude/rules/tech-stack.md`（Ubuntu + Docker・PostgreSQL）。

### 1.1 作り方の定義のある案件

`env-engineer` に [references/components.md](references/components.md) と、道具の入れ方の型 [references/setup-types.md](references/setup-types.md) を渡し、そのとおりに作らせる。PC に無い道具の型は、定義の `env.tools` の上の注記（無ければ実行の記録の `notes`）で先に見る。どちらにも無ければ、`system-architect` に返して「決める前の問い」を埋めさせる。対象は、同梱（`bundle`）でない部品だけ。

| ファイル | 中身 |
|---|---|
| `script/gn/<部品>/setup` | 道具を `env.tools` の版で入れ、入った版を書く |
| `script/gn/<部品>/db_reset` | DB を、表と決まった初期の値だけがある状態に戻す |
| `script/gn/<部品>/` の残りの入口（`build`・`test`・`lint`・`start` のうち、定義の `entry` にある物） | 定義の `absent` に理由のある物は作らない。アプリがまだ無い段では、無い物を黙って合格にせず、0 以外で終わる形にする |
| `env.services` のファイル（`docker/services.compose.yaml` など） | 試験の間だけ起こす DB。開発用の `compose.yaml` とは分ける |
| 表の作成の文（定義の `own_ddl` が指す所。PostgreSQL のほかの DB） | 設計のエンティティのとおりの表・列・型・制約と、表の名前・長さ。`db_reset` がこれを流す。機械は設計と照らさないので、突き合わせた表を PR に書く。後の機能で表が増えたときも、その機能の実装の前に、この Skill で足す |

定義そのもの・残りの入口（`build`・`test`・`lint`・`start`）の約束は、定義の `entry` と `absent` に書いてある物だけを満たす。定義が足りない・技術スタックと合わないときは、直さずに `system-architect` へ返す。`script/gn/` は人の承認が要る場所なので、実装とは別の PR にする。起動に答えるだけの骨組みも実装なので、ここには入れない（`/build-loop` の初めに `implementer` が置く）。書き終えたら `uv run python tools/stacks/stack.py check` の誤りが 0 件であることを見る。PR の本文には、承認の表（`.claude/rules/build-definition.md`「人の承認」）のうち、この PR で見てほしい行を写す。表の作成の文か DB のファイルが `/db/`・`/docker/` の外にあれば、`.github/CODEOWNERS` に足す行を書いて人に頼む。適合の試しは、道具が入るまで飛ばし、「していない」と書く。

## 2. 確かめる

1. `docker compose config`（書き方の誤り）
2. `docker compose up -d` → アプリのヘルスチェック・DB への接続 → `docker compose down`
3. 作り方の定義のある案件は、`uv run python tools/stacks/environment.py prepare` → `reset` → `down` が全部 0 で終わる。`prepare` は、道具の版の照らし・DB の起動・`db_reset` を 2 度まで行う
4. `prepare` が「人の用意が要る」で止まったら、出た物をそのまま人に渡し、そろうまで待つ。代わりの物を入れない・同意を代わりにしない・`setup` の確かめを外さない
5. 動かせない環境（Docker が無いなど）なら、確かめていないこととして返す

## 3. 終わり方

ブランチ `env/{YYYY-MM-DD}-{要旨}` で commit → push → `uv run python tools/gh_rest.py pr-create --draft --title "…" --body-file <本文のファイル>`。本文: 技術スタックの版・作ったファイル・確かめた結果・**確かめていないこと**。
