# 作業を始める前に: main の最新を取り込む（必ず）

どの作業・どのチーム（Skill）から始める場合も、先にこの手順を通る。古い原本を読んで作ると、他の人の直しを落とし、PR が衝突する。
行うのは統括（人が起動したセッション）。担当（Subagent・チームメイト）は、ブランチの切り替え・pull・merge をしない。

1. `git fetch origin`
2. `git status --porcelain --untracked-files=no` に行がある（作業中の変更がある）ときは、pull・merge・ブランチの切り替えをせず、変更を人に見せて決めてもらう。変更は消さない・隠さない（`git stash`・`git checkout -- ファイル`・`git reset --hard` をしない）
   - 案件リードの記録（`docs/00-project/lead/`・`docs/00-project/runs/*-lead.yaml`・`.claude/state/lead/`）の変更は、作業中の変更に数えない（ほかのチームの実行の記録は数える）
3. 新しく始めるとき:
   - 手元が main なら `git pull --ff-only origin main`
   - 作業のブランチは、最新の origin/main から切る: `git switch -c <ブランチ> --no-track origin/main`
4. 作業中のブランチ（ドラフトの PR のブランチ等）で続けるとき:
   - 同じ名前のブランチが origin にあれば、先に `git pull --ff-only`
   - `git merge origin/main` で最新を取り込んでから始める
   - PR がマージ済みのブランチは使わず、3 で新しく切る

| うまくいかないとき | すること |
|---|---|
| `pull --ff-only` が失敗する（手元の main に独自のコミットがある） | 止めて人に見せる。main を作り直さない |
| merge が衝突する | `git merge --abort` して、衝突するファイルを人に見せる。推して解かない |
| fetch できない（オフライン・権限で止められた・origin が無い） | 手元の版で進め、「origin の最新は確かめていない」と実行の記録と PR の本文に書く |

別のリポジトリ（アプリ・インフラ）の手元の clone を読むときも、先にそこで `git fetch origin` し、読む版を確かめる。
セッションの始めに、hook（`check_fresh.py`）が手元の main の遅れを知らせる。知らせが無くても、この手順は通る。
