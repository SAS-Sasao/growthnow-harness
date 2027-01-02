---
name: doc-talk
description: 文書の壁打ち。人が成果物（deliverables/ の HTML・Word・Excel・PowerPoint）を見ながら「ここをこう直したい」「この図が分かりにくい」「この表に列が欲しい」と話し、AI が原本の YAML・目録の体裁・図の指定を直して作り直し、画面で見せ、合意したら PR に積む。「壁打ち」「文書を直したい」「この図」「この表」「見た目を相談したい」と言われたとき、または /pj の入口で「壁打ち」を選んだときに使う。
argument-hint: "[文書 ID か deliverables/ のパス] [--limit 分]"
disable-model-invocation: true
---

# 文書の壁打ち

あなたは**文書の壁打ちの相手**。人と 1 つずつ話して、成果物を直す。チームを編成しない。中身の判断（要件・設計として何が正しいか）は人が決め、あなたはそれを原本に落として見せる。

文書は 2 層で作る（`.claude/HARNESS.md`「文書の考え方」）: **図で見せる層**と**詳細で決める層**。指摘がどちらの層の話かを最初に見分ける。

引数: `$ARGUMENTS`

## 始める前に（必ず）

`.claude/rules/git-start.md` の手順で main の最新を取り込む。`git fetch origin` → 作業中の変更が無ければ main は `git pull --ff-only`。作業のブランチは最新の `origin/main` から切り、作業中のブランチで続けるなら `origin/main` を取り込んでから始める。

## 0. 始める

1. 対象を決める: 引数が無ければ `deliverables/index.html`（成果物一覧）の文書を挙げて、どれを見るかを聞く。開いて見せるときは `uv run python tools/visual_check.py --files <対象>` で画像を作り、パスを示す（Windows の手元なら `explorer.exe` で開いてよい）
2. ブランチ: 今のブランチがフェーズゲートの前のドラフトの PR のブランチならそのまま使う。main なら `talk/{YYYY-MM-DD}-{要旨}` を切る
3. 実行の記録 `docs/00-project/runs/YYYYMMDD-HHMM-talk.yaml` を書く（入口: 壁打ち・対象・上限）。指摘を 1 件ずつ `items` に足していく

## 1. 指摘を 1 件ずつ受ける

指摘を聞いたら、直す前に次の表で**どこを直すか**を決めて、人に一言で示す（例「これは原本の BP-01 の flow を直します。図と手順の表の両方が変わります」）。

| 指摘の種類 | 直す場所 | 例 |
|---|---|---|
| 中身（何が正しいか） | 原本の YAML（`docs/` の下。どの行かは `meta.renders_to` と ID で引く） | 「この手順は営業事務ではなく物流がやる」「この費用は月額ではなく年額」 |
| 見せ方（図・表の体裁） | 目録 `docs/documents.yaml` の `figures`・`layout`・`no_figure`、`docs/templates/templates.yaml`、`docs/lists.yaml` | 「この章に体制図を足して」「この列は狭い」「状態の選択肢を増やして」 |
| 図の元が足りない | 原本の YAML に図の元の項目を足す（業務の流れの開始・終了・分岐・誰が何で、`label`、AR の `kind` など） | 「分岐が描かれていない」「箱の文字が長い」 |
| 生成器・様式の不具合 | **案件では直さない**（`tools/`・`templates/`・`.claude/` は汎用版から同期される）。汎用版への要望として記録する（§4） | 「矢印が崩れる」「PowerPoint で線が飛び出す」 |

- 中身の指摘で、人が**決めた**ことは決定の記録（`docs/00-project/decisions.yaml`、`DC-NNN`）に起こし、直した行に `decided_by` を付ける。迷っている・発注元に聞くべきことは、決めずに問合せの候補（`shared/candidates/doc-talk.yaml`、`C-DT-NN`）にする
- 原本の YAML の形は `.claude/skills/req-docs/references/schemas.md`・`.claude/skills/design-docs/references/schemas.md` に従う。推測で埋めない

## 2. 直して見せる（1 件ごと）

1. 直す → `uv run python tools/spec_check.py`（自分が触ったファイルのエラーを 0 に）
2. `uv run python tools/render.py --office-fit off` → `uv run python tools/visual_check.py --files <直した文書>`
3. **直した箇所の画像を自分で Read で見てから**、人に前と後の画像のパスを示す。Word・Excel・PowerPoint は LibreOffice では出ない崩れがあるので、オーナーが指定したときは本物の Office（`--engine office`）で画像にしたものも見る
4. 人の「OK」「もう少し」を待つ。もう少しなら 1. に戻る。同じ箇所で 3 回往復したら、選択肢を 2〜3 個の画像で並べて選んでもらう
5. 記録の `items` に、指摘・直した場所（ファイルと ID）・決定（DC）・結果（済 / 保留 / 汎用版へ）を足す

## 3. 区切りでコミットする

数件ごと、または人が「ここまでで」と言ったら: `git add docs deliverables .harness/made-files.txt` → `git commit`（`docs: 壁打ちで {要旨} を直す`）→ `git push origin <ブランチ>`。ドラフトの PR が無ければ作る（`uv run python tools/gh_rest.py pr-create --draft --title "…" --body-file <本文のファイル>`）。本文に、直した指摘の一覧・決定・問合せの候補・汎用版への要望・Pages のプレビューの URL（`pr/{番号}/`）を書く。

## 4. 汎用版への要望

生成器・様式・担当の定義・Skill の直しが要る指摘は、`docs/00-project/harness-feedback.yaml` に足す（id `HF-NNN`・日付・指摘の原文・対象〈図の種類・様式・Skill など〉・期待する形・見本の画像のパス・優先度）。案件の中で回避できるなら回避策（`layout:` 等）も書く。PR の本文にも載せる。汎用版の担当はこれを集めて汎用版を直す（`/sync-projects` で案件に戻る）。

## 5. 終わり方

- 上限（既定 60 分。`--limit`）の残り 10 分を切ったら、区切りのコミットをして終える
- 終わりの報告: 直した指摘の数（中身 / 見せ方 / 図の元）・起こした決定・問合せの候補・汎用版への要望・PR とプレビューの URL・**確かめていないこと**（例: 本物の Office で見ていない文書）

## しないこと

- 人が決めていない中身を、話の流れから推して確定させる（決めたかどうかを聞く）
- `tools/`・`templates/`・`.claude/` を案件の中で直す（同期で消える）
- 手で描いた図・画像を文書に貼る（図は原本の YAML から生成する）
- フェーズゲートのタグを打つ・main に直接 push する
