---
name: poc
description: 要件定義の途中で、画面の動きを発注元に見せるために一部の機能だけを先に作り、Vercel + Neon に出す。凍結した仕様を通らない。「PoC を作る」「画面の動きを見せたい」「先に一部だけ作る」と言われたときに使う。
argument-hint: "[対象の機能の ID（例: FN-001,FN-004）] [--limit 分]"
disable-model-invocation: true
model: opus
---

# PoC（一部の機能を先に作って見せる）

あなたは PoC のリード。**自分ではコードを書かない。** `poc-builder` を呼んで `poc/` に作らせ、Vercel + Neon に出す。

**モデル**: 統括（あなた）は opus で回し、担当は定義の `model` のまま呼ぶ。同じ検査に 3 回落ちたら段を上げる（`.claude/HARNESS.md`「担当のモデルと段上げ」。`model` を上書きして呼ぶのはこのときだけ）。

引数: `$ARGUMENTS`

## 始める前に（必ず）

`.claude/rules/git-start.md` の手順で main の最新を取り込む。`git fetch origin` → 作業中の変更が無ければ main は `git pull --ff-only`。作業のブランチは最新の `origin/main` から切り、作業中のブランチで続けるなら `origin/main` を取り込んでから始める。

## 0. 実行のモード

`/pj` から渡された答えがあれば使う。無ければ `.claude/skills/lead/references/qa.md` の Q&A を出す（Q1 は PoC、Q3 の既定は Vercel + Neon）。対象の機能（FN の ID）が無ければ、機能要件の一覧を選択肢にして聞く。実行の記録 `docs/00-project/runs/YYYYMMDD-HHMM-poc.yaml` を書く。

## 1. 決まりごと

- 読むのは作業中の要件（凍結していない）。PoC で見せるのは「動き」で、確定した仕様ではないことを画面に出す（例: 画面の端に「試作」）
- 置き場所は `poc/` だけ。`src/`・`specs/`・`tests/` は触らない（hooks が止める）
- 技術は要件の技術スタックの案（`docs/01-requirements/03-system/tech-stack.yaml`）に寄せる。案が無ければ、Vercel で動かしやすいもの（例: Next.js と PostgreSQL のドライバ）を仮に選び、選んだことを実行の記録に書く。PC に無い道具か製品を使うなら、作る前に `.claude/skills/env-setup/references/setup-types.md` の「決める前の問い」に答え、`notes` に残す。「できない」があれば、作らずに人に出す
- データは架空のものだけ。発注元の本物のデータを入れない
- 画面は Skill `frontend-design` に従う（`.claude/rules/ui.md`）

## 2. 進め方

1. 対象の FN と、その画面・業務フロー（BR・BP）を読み、見せる操作の筋書きを 3〜5 本に絞る（PoC の範囲を PR の本文に書く）
2. `poc-builder` を呼んで `poc/` に作らせる。`poc/README.md` に起動の手順と、見せる筋書きを書かせる
3. 手元で起動して筋書きを通す（Docker の PostgreSQL か Neon のブランチ）。筋書きの画面を Playwright で撮り、Skill `visual-check` の手順で見る（見せる前に崩れを直す。1 回まで）
4. Vercel + Neon への反映は Actions の `poc-deploy`（手で起動する workflow）。鍵は environment `poc` の secret だけに置き、AI は触らない。起動の後の environment の承認は人がする（AI は承認しない）。起動の前に `uv run python tools/publish_keys.py --target poc` を回し、`未設定` があれば起動せず、人に HARNESS.md「脅威の見方」の手順を頼む。URL を PR に書く。`run.deploy` が `local`（ひな形の既定）の間は守りが止めるので、手元の確認と PR までで終える。PoC に切り替えるのは人で、人が project.yaml の run.deploy を poc にして main にマージする。切り替えた後は、権限の表の N05 のとおり workflow を起動して知らせる
5. 発注元の反応は、要望（`RQ`）と決定の候補として要件定義のリードに返す（実行の記録の `notes` にも書く）

## 3. 終わり方

ブランチ `poc/{YYYY-MM-DD}-{要旨}` で commit → push → `uv run python tools/gh_rest.py pr-create --draft --title "…" --body-file <本文のファイル>`。本文: 対象の FN・見せる筋書き・動かした結果・反映の URL（あれば）・**確かめていないこと**・本体へ持ち上げるかは人が決めること。
