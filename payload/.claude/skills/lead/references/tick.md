# tick（人がいない間の 1 回分）

**1 tick = 1 作業**（チームの 1 段か、PR 1 本の片付け）。途中で切られても段が壊れない大きさにする。AskUserQuestion は使わない（人はいない）。

Bash は 1 回に 1 コマンドで打つ。`&&`・`;` でつなぐと、許可の一覧に当たらず全体が止まることがある（止められた回数にも数える）。

## 順

1. SKILL.md の「始める前に」で main の最新を取り込む
2. 記録の枝を用意する（下）。受け箱の答えを取り込む: 記録の PR があれば `uv run python tools/lead_brief.py collect --pr <番号>`。`回答済` の行は反映し、決定は `decisions.yaml` に書き写して `反映済` にする
3. 状態を読む。開いたときの表示が会話にあるので読み直さない（無ければ `uv run python tools/lead_brief.py now`）。ほかに読むのは選んだ作業に要るファイルだけ
4. 次の 1 作業を選ぶ（下の並び）
5. `uv run python tools/lead_authority.py show` で段を確かめ、チームの SKILL.md の手順で回す。作業のブランチは最新の `origin/main` から切る（続きはそのブランチに `origin/main` を取り込む）
6. 結果を自分で確かめる（検査の出力・`N passed` の行・レビューの JSON）。コミット → push → ドラフトの PR
7. 記録の枝に戻り、記録を書いて push する
8. `uv run python tools/lead_authority.py verify` が通ることを確かめ、最後の行を出して終わる

## 選ぶ順（開いたときの表示の「リードが進めること」と同じ）

1. 受け箱の答えの反映
2. 落ちた CI・止まったループの手当て
3. 前回の中断の続き
4. 条件を満たした PR のマージ（`tools/lead_merge.py`）
5. 期限切れの問合せの知らせ
6. `references/order.md` の次の段

人の答え・承認を待つものは飛ばす。受け箱の「聞きたいこと」に無ければ足し（同じことは 2 度足さない）、次の作業を選ぶ。

## 記録の枝

記録（`docs/00-project/lead/`・`docs/00-project/runs/`）は枝 `lead/records` にだけコミットする。作業の PR には混ぜない。

- 無ければ `git switch -c lead/records --no-track origin/main`、あれば `git switch lead/records` → `git merge origin/main`（origin に同じ名前があれば先に `git pull --ff-only origin lead/records`）
- 移ったら、変更中の記録（前の tick の後に道具が書き足した分）を先にコミットする。残したまま作業のブランチへは切り替えられない
- 書いたら `git add docs/00-project/lead docs/00-project/runs` → コミット → `git push origin lead/records`
- PR が無ければ `uv run python tools/gh_rest.py pr-list --head lead/records` で確かめ、無ければ `uv run python tools/gh_rest.py pr-create --draft --head lead/records --base main --title "案件リードの記録（YYYY-MM-DD〜）" --body "作り直す"`。本文は `uv run python tools/lead_brief.py inbox --pr <番号>` で作り直す
- tick の終わりは `lead/records` にいる状態にする
- `lead_run.py` が渡す `--run` の記録に、`stages` の行（`{stage, ended, spec_check, review}`）を足す。レビューに通った PR を後でマージできるように、`review: pass` はレビューの JSON を読んで通ったときだけ書き、その記録を作業の PR にも入れる
- main へのマージには、この記録のほかに承認者の合格（PR の Approve か、コメント「レビュー合格 <head の 7 桁>」）が要る。合格待ちは受け箱の「聞きたいこと」に PR の番号を書く。PR にコメントは書かない

## 失敗と段上げ

- 同じ作業が 2 回続けて失敗していたら、受け箱の「止まったこと」にして次の作業へ移る
- レビューの不合格は HARNESS「レビューの段上げ」の梯子のとおり。最後の「方針の見直し」は、(a) 直し方が悪い → 方針を変えて 1 回作り直す（N09）(b) 仕様・要件が足りない → 問合せの候補と受け箱の「聞きたいこと」 (c) 観点の当てはめが誤り → 受け箱の「聞きたいこと」（観点は人の返事なしに変えない）

## 最後の行（必ず）

返事の最後の行を、次のどれか 1 つにする（`lead_run.py` が読む。無ければ失敗に数える）。

```
LEAD_TICK: 進んだ 作業のID
LEAD_TICK: 待ちだけ 作業のID
LEAD_TICK: 返事待ち
LEAD_TICK: 失敗 作業のID
```

| 値 | いつ |
|---|---|
| 進んだ | 作業が 1 つ進んだ（コミット・PR・反映のどれかがある） |
| 待ちだけ | CI や実装のループの終わりを待つほかに、することが無い |
| 返事待ち | 人の返事・承認が無いと進むものが無い |
| 失敗 | 作業を始めたが終えられなかった |

作業の ID は、同じ作業なら毎回同じ字にする（例 `design-team/3`・`PR-41`）。
