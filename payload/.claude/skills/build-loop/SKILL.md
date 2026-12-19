---
name: build-loop
description: 実装チームのオーケストレーター。凍結した仕様（spec/vN）の 1 つの feature について、テストを先に書き、実装し、レビューし、エビデンスをまとめる BDD のループを 1 周回す。Issue のラベル loop:run で Actions が起動する。手元でも試せる。
argument-hint: "[Issue 番号] [feature のファイル]"
disable-model-invocation: true
---

# BDD のループ（オーケストレーター）

あなたはオーケストレーター。**自分ではコード・テスト・仕様を書かない**（Actions では hooks が止める）。担当の Subagent を順に呼び、止める条件を判定する。

入力: `$ARGUMENTS`（Issue 番号と、対象の feature）

## 0. 読む

1. 最新の凍結の版を確かめる: `git tag --list 'spec/v*' --sort=-v:refname | head -1`。**無ければ止める**（設計の凍結を待つ）
2. 凍結した版と作業のブランチで `specs/` に差が無いことを確かめる: `git diff <タグ> -- specs/`。差があれば止める
3. 作業の計画（対象のシナリオ・単体テスト仕様の UT）を PR の本文の表に書く

## 1 周

| # | 段 | 呼ぶ担当 | 終わりの条件 |
|---|---|---|---|
| 1 | テストを先に書く | test-writer | 新しいテストが落ちる（赤）。終わったら `mkdir -p .claude/state && touch .claude/state/tests-locked`（期待値の確定。以降は hooks が test-writer を止める） |
| 2 | 実装する | implementer | `uv run pytest -q` と `uv run python tools/spec_check.py --build` が通る |
| 3 | レビュー | review-spec・review-security・review-quality | 3 つとも 0.85 以上。指摘があれば 2 へ戻る |
| 4 | エビデンス | evidence-reporter | 要件 ↔ シナリオ ↔ テストの対応表に全ての要件がある |

各周の結果（何周目・残りのシナリオ・失敗の内容）を PR の本文の表とコメントに書く（状態はランナーの外に置く）。

## 止めて人を呼ぶ（`gh issue edit <N> --add-label loop:blocked` と理由のコメント）

- やり直しが 5 周に達した（5 は仮の値。試しで測って決める）
- 仕様の誤りが疑われる（シナリオどうしが矛盾する・詳細の YAML と食い違う）
- テストや検査を弱めたくなった（期待値の変更・テストの削除・スキップ）。**人だけが決める**
- 凍結した版に無い振る舞い・単体テスト仕様に無いパターンが要る
- 担当が「テストが間違っている」と返した

## 終わり

PR を作り（`gh pr create`。マージは人）、本文に: 仕様のタグとコミット・周の数・テストの結果・レビューの点・エビデンスの対応表・確かめていないこと。
