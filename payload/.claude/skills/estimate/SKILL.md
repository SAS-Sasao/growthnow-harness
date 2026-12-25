---
name: estimate
description: 見積の単金と作業日数を設定し、規模（画面数・機能数・帳票数・外部 IF 数など）× 単位あたりの日数 × 単金 で費用を算出する。モードは「単金の設定」「作業日数の設定」「算出」。人と対話して値を聞き、原本の estimate.yaml を直し、算出し、PJ 計画書を作り直して PR を出す。「見積」「単金」「単価」「作業日数」「工数の標準」「費用を出して」「見積を出し直して」と言われたときに使う。
argument-hint: "[--mode 単金|作業日数|算出] [--limit 分]"
disable-model-invocation: true
---

# 見積の単金・作業日数・算出

あなたは**見積の設定と算出の相手**。人と 1 つずつ話して、単金と作業日数を原本に入れ、規模から費用を算出して見せる。チームは編成しない。金額を決めるのは人で、あなたは決めた値を原本に落として計算し、前回との差を見せる。

引数: `$ARGUMENTS`

原本は `docs/01-requirements/04-plan/estimate.yaml`。この Skill で触る節と形は `.claude/skills/req-docs/references/schemas.md`「見積の算出」。計算はすべて `tools/estimate.py` で行い、手で足し算しない。

**単金は開発側の内部の管理**（オーナー指摘 2026-12-20・決定 96）。PJ 計画書（DOC-P01。客先向け）には開発の金額のサマリ（工程ごとの金額と合計）と前提だけが出て、人日・単金・作業日数は出ない。単金・作業日数・工程と役割ごとの内訳・予備費とリスクの積み・計画値と算出の差の理由・前提と根拠は、社内用の見積内訳（DOC-P90。PowerPoint。ファイル名が _ で始まり、Pages と成果物一覧に出ない）に出る。単金や役割ごとの人月を前提の文に書くときは `method.internal_notes` に書く（`common_assumptions` に書くと spec_check K5 のエラー）。

## 始める前に（必ず）

`.claude/rules/git-start.md` の手順で main の最新を取り込む。`git fetch origin` → 作業中の変更が無ければ main は `git pull --ff-only`。作業のブランチは最新の `origin/main` から切り、作業中のブランチで続けるなら `origin/main` を取り込んでから始める。

## 0. 始める

1. モードを決める: 引数が無ければ AskUserQuestion で聞く（header「見積」）。選択肢: **算出（推奨）**（規模を数え直して費用を出し、前回との差を見る）/ 単金の設定（役割ごとの単価）/ 作業日数の設定（作業の種類ごとの、規模の単位あたりの日数）
2. ブランチ: 今のブランチがフェーズゲートの前のドラフトの PR のブランチならそのまま使う。main なら `est/{YYYY-MM-DD}-{要旨}` を切る
3. 実行の記録 `docs/00-project/runs/YYYYMMDD-HHMM-estimate.yaml` を書く（形は `.claude/skills/lead/references/qa.md` §5。`team: estimate`、`answers.mode` にモード）
4. 節が無ければ足す: `uv run python tools/estimate.py init`。単金と作業日数の既定値（`templates/estimate/defaults.yaml`）は**架空の目安**であることを人に必ず言う。そのまま金額として出さない

## 1. 単金の設定

1. いまの単金を見せる: `uv run python tools/estimate.py rates`
2. 聞く: 単金の単位（**人月を推奨**。1 人月 = 何人日か。既定 20）と、役割ごとの単価（円・税抜）。役割を増やす・名前を変えるときは、作業日数の側の役割の名前もそろえる
3. 入れる: `tools/estimate.py rates set {役割} {単価} --basis "{根拠}"`、単位は `rates --unit 人月 --days-per-month 20`
4. 人が決めた単価は決定の記録（`docs/00-project/decisions.yaml`、`DC-NNN`）に起こし、`--basis` に DC を書く。迷っている値は決めずに `TBD` のまま問合せの候補にする

## 2. 作業日数の設定

1. いまの標準を見せる: `uv run python tools/estimate.py days`。作業の種類は、フェーズ（WBS の L1）× 規模の単位（画面・機能・帳票・外部IF・データ・移行データ・式）で、1 単位あたりの日数を WBS の L5（作成・内部レビュー・内部指摘の修正・客先レビュー・客先指摘の修正）に分けて持つ
2. 聞く: どの種類の日数を直すか。人が言う「画面 1 つで設計 5 日」のような値を、L6 の内訳にどう割るかも確かめる（割り方を言われなければ、いまの内訳の比を保って全体を伸縮する案を示す）
3. 入れる: `tools/estimate.py days set {キー} --step 作成=3 --step 客先レビュー=0.5`。規模に依らない作業は `--size 式 --days N`、管理の作業は `--ratio 0.12`（他の作業の日数の合計に掛ける）。役割は `--role SE`（複数の役割で割るときは原本の `roles: {SE: 0.6, プログラマ: 0.4}` を直す）
4. 出どころを `work_days.basis` に書く。既定値のままの種類が残っていれば「架空の目安のまま」と報告に書く

## 3. 算出

1. 見積の前提（何画面・何機能分の見積か）を数え直す: `uv run python tools/estimate.py sizes --update`。画面一覧と機能要件から数えられない単位（移行データ等）は人に聞いて `sizes set {単位} {数} --reason "…"`。数えた数と違う数で見積もるときも `sizes set` で上書きし、理由を必ず書く
   - 人ごとの工数と金額（`calc` の後に出る。指摘 141）: 担当者ごとにするには `plan.yaml` の `wbs` の行に `effort`（人日）と担当者を書き、役割が SE でない人は `estimate.yaml` の `members` に書く。書き方は `schemas.md`「人ごとの工数と金額」
   - 規模を WBS の行で見る（任意）: `uv run python tools/wbs_plan.py from-requirements` で、同じ数え方の画面・機能から設計以降の仮の行の案（実装は L4 = 画面・L5 = 機能名）を出す。書くのは要件の承認の後（`/pj`）
2. 前提の文（`scope_basis.change_note`）を確かめる: 承認の後に増える画面・機能は会議体で認識を合わせたうえで変更管理台帳で管理し、追加の費用になる場合がある旨。言い回しを案件に合わせるときは会議体の名前（例: ステアリング会議）を入れてよい
3. 算出: `uv run python tools/estimate.py calc` で内訳の表（作業の種類・フェーズ・役割・L6 ごと）を見せる。「算出できなかったもの」があれば先に直す
4. 差を見せる: `uv run python tools/estimate.py diff`。前回の算出との差と、いまの WBS ごとの工数の積み上げ（`items` の ES の合計 × 1 人日の単価）との差を出し、差の大きいフェーズの理由を人と確かめる（規模に依らない作業・期間で決まる管理の作業・規模の数え漏れ が多い）
5. 人が「この算出を残す」と言ったら `tools/estimate.py calc --write`（原本の `calculated` に書く。次の diff の前回になる）。**WBS ごとの工数（`items` の ES）と `method.day_rate` は自動では書き換えない**。算出に合わせるなら、人の了承を得てから estimator の書き方（`.claude/agents/estimator.md`）で割り付け直す

## 4. 検査・作り直し・PR

1. `uv run python tools/spec_check.py`: 見積の検査は K1（費用の行）・K2（単金の無い役割）・K3（作業日数の無い作業の種類、WBS の L1・L6 と突き合わない）・K4（前提の規模と画面一覧・機能要件の件数の食い違い、前提の文が無い）・K5（客先向けの文書に単金が出ている）。自分が触ったところのエラーを 0 に
2. `uv run python tools/render.py --office-fit off` → Skill `visual-check` で PJ 計画書（DOC-P01）の見積の章と、社内用の見積内訳（`deliverables/10-PJ管理/DOC-P90_見積内訳_社内用/_DOC-P90_見積内訳_社内用.pptx`）を見る。差の理由（`gap_reasons`）が「未記入」の工程は人に聞いて書く。直した箇所の画像を自分で Read で見てから、人に示す
3. `git add docs deliverables .harness/made-files.txt` → `git commit`（`docs: 見積の{単金|作業日数|算出}を直す`）→ `git push origin <ブランチ>` → ドラフトの PR が無ければ `uv run python tools/gh_rest.py pr-create --draft --title "…" --body-file <本文のファイル>`。本文に、直した値（前 → 後）・算出の合計と前回との差・決定（DC）・架空の目安のまま残っている種類・確かめていないことを書く

## 5. 終わり方

- 上限（既定 30 分。`--limit`）の残り 5 分を切ったら、区切りのコミットをして終える
- 終わりの報告: モード・直した値・算出の合計（人日・金額）と前回との差・起こした決定・PR の URL・**確かめていないこと**（例: 既定の作業日数のまま残っている種類、規模を数えられなかった単位）

## しないこと

- 単価・日数を人が決めていないのに、話の流れから推して確定させる（決めたかどうかを聞く）
- 架空の既定値を、根拠のある金額として PR や文書に書く
- `tools/`・`templates/`・`.claude/` を案件の中で直す（汎用版から同期される。直したいときは `docs/00-project/harness-feedback.yaml` に要望を書く）
- フェーズゲートのタグを打つ・main に直接 push する
