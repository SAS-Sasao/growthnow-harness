---
name: build-loop
description: 実装チームのオーケストレーター。凍結した仕様（spec/vN）の 1 つの feature について、環境を確かめ、テストを先に書き、実装し、レビューし、エビデンスをまとめる BDD のループを回す。仕様の改訂で直す feature にも使う。Issue のラベル loop:run で Actions が起動する。手元でも試せる。
argument-hint: "[Issue 番号] [feature のファイル] [--mode 初回|改訂|続き] [--limit 分]"
disable-model-invocation: true
---

# BDD のループ（オーケストレーター）

あなたはオーケストレーター。**自分ではコード・テスト・仕様を書かない**（Actions では hooks が止める）。担当の Subagent を順に呼び、止める条件を判定する。

入力: `$ARGUMENTS`（Issue 番号と、対象の feature）

## 0. 実行のモード

- 手元: `/pj` から渡された答えか、`.claude/skills/pj/references/qa.md` の Q&A（Q2 は「実装まで」で固定）
- Actions: Issue の本文の項目（入口・対象・上限）を読む。足りなければ聞かずに止め、`loop:blocked` を付けて足りない項目を書く
- 実行の記録 `docs/00-project/runs/YYYYMMDD-HHMM-build.yaml` に、Issue・feature・`read_versions.spec` を書く

## 1. 読む

1. 最新の凍結の版を確かめる: `git tag --list 'spec/v*' --sort=-v:refname | head -1`。**無ければ止める**（設計の凍結を待つ）。部分の凍結のとき、版の本文の feature の一覧を見る: `git tag -l --format='%(contents)' <タグ> | sed -n 's/^features: //p'`。`all` でなく、この feature が一覧に無ければ**止める**（その feature の設計のレビューと凍結を待つ。loop:blocked）
2. 凍結した版と作業のブランチで `specs/` に差が無いことを確かめる: `git diff <タグ> -- specs/`。差があれば止める
3. 改訂のとき: `uv run python tools/impact.py --from <前の spec/vN>` で、この feature で変わったシナリオと UT を出す。直すのはそこだけ
4. 作業の計画（対象のシナリオ・単体テスト仕様の UT）を PR の本文の表に書く

## 2. 環境（最初の 1 回）

確定した技術スタック（`docs/02-design/00-architecture/tech-stack.yaml`）の環境（`compose.yaml`・`Dockerfile`）が無い、または技術スタックが変わったときは、先に `env-engineer` を呼ぶ（Skill `env-setup`）。`docker compose up -d` と疎通の確認が通るまで実装に進まない。

## 3. 1 周

| # | 段 | 呼ぶ担当 | 終わりの条件 |
|---|---|---|---|
| 1 | テストを先に書く | test-writer | 新しいテストが落ちる（赤）。終わったら `mkdir -p .claude/state && touch .claude/state/tests-locked`（期待値の確定。以降は hooks が test-writer を止める） |
| 2 | 実装する | implementer | `uv run pytest -q` と `uv run python tools/spec_check.py --build` が通る。画面を作るときは Skill `frontend-design` に従う（`.claude/rules/ui.md`） |
| 3 | レビュー | review-spec・review-security・review-quality | 3 つとも 0.85 以上。指摘があれば 2 へ戻る |
| 4 | エビデンス | evidence-reporter | 要件 ↔ シナリオ ↔ テストの対応表に全ての要件がある |
| 5 | 見かけ | （自分で）Skill `visual-check` | 画面のある feature: Playwright の E2E で画面ごとにスクリーンショット（ライト・ダーク・スマホ幅）を撮り、`tools/visual_check.py --files <HTML か URL を保存したもの>` と PNG を Read で見る。見る観点は Skill `frontend-design`（文字の詰まり・揃え・余白・色の対比・はみ出し）。崩れは 2 へ戻す（この段のやり直しは 1 回まで。残りは PR に書く） |

各周の結果（何周目・残りのシナリオ・失敗の内容）を PR の本文の表とコメントに書き、実行の記録の `stages` に足す（状態はランナーの外に置く）。**周の終わりごとに上限の残りを確かめる**（`qa.md` §6）。

## 4. 止めて人を呼ぶ（`gh issue edit <N> --add-label loop:blocked` と理由のコメント）

- やり直しが 5 周に達した（5 は仮の値。試しで測って決める）
- 仕様の誤りが疑われる（シナリオどうしが矛盾する・詳細の YAML と食い違う）
- テストや検査を弱めたくなった（期待値の変更・テストの削除・スキップ）。**人だけが決める**
- 凍結した版に無い振る舞い・単体テスト仕様に無いパターン・確定していない技術が要る
- 担当が「テストが間違っている」と返した
- 上限の残りが 20 分を切った（`中断（上限）`。ラベルは付けず、次は「続き」で再開する）

## 5. 終わり

1. `uv run pytest -q`・`uv run python tools/spec_check.py --build`
2. ブランチ `build/{YYYY-MM-DD}-{feature}` で commit → `git push origin <ブランチ>` → `gh pr create --draft`（マージは人）
3. 本文: 仕様のタグとコミット・入口・周の数・テストの結果・レビューの点・エビデンスの対応表・見かけの検査の結果（残った崩れ）・**確かめていないこと**
4. 実行の記録を閉じて同じ PR に push する

## しないこと

- 待つために `sleep` で時間を使わない。一時のスクリプトをリポジトリに置かない
