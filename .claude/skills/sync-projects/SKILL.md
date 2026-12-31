---
name: sync-projects
description: 汎用版の更新を、選んだ案件のリポジトリへ同期する。案件の一覧と版の遅れを見せ、当てる先を選ばせ、dry-run の結果を見せてから、リポジトリごとに PR を出す（マージはしない）。「同期」「汎用版の更新を配る」「/sync-projects」と言われたときに使う。
argument-hint: "[owner/name ...]"
disable-model-invocation: true
---

# 汎用版の更新を案件へ届ける

汎用版が持つファイル（`harness.yaml` の `sync`）だけを当てる。案件が持つファイル（`template`）は触らない。
判定は `.harness/lock.yaml` を基準にした 3 方向（基準・案件の今・汎用版）。

## 始める前に（必ず）

汎用版の手元の中身がそのまま配られる。`git fetch origin` → 作業中の変更が無ければ main を `git pull --ff-only`（ルートの `CLAUDE.md`「作業を始める前に」）。作業中の変更があるか、main でないブランチから配ろうとしているときは、人に確かめる。

## 1. 一覧を見せる

```bash
uv run python bin/sync_projects.py --list
```

表（リポジトリ・公開範囲・payload・版・同期した日・遅れ）をそのまま見せる。lock が無いリポジトリは汎用版から作っていないので対象にしない。

## 2. 当てる先を選ばせる

AskUserQuestion（multiSelect）で選ばせる。選択肢は遅れのあるリポジトリを上に並べる（4 件を超えるときは、遅れの多い順に 4 件と「その他を入力」）。引数で `owner/name` が渡されていれば聞かない。

## 3. dry-run → 実行

```bash
uv run python bin/sync_projects.py --repo {owner/a} --repo {owner/b} --dry-run
```

リポジトリごとの「足す・上書き・消す・衝突」の件数と衝突のファイルを見せ、よければ `--dry-run` を外して実行する。
実行するとリポジトリごとにブランチ `chore/harness-sync-{版}-{コミット}` を切り、コミット・push・PR まで行う。**マージはしない**（案件の人が見てマージする）。

道具・様式・目録が変わり、案件に `deliverables/` があるときは、スクリプトが案件で `uv run python tools/render.py --office-fit off`（PowerPoint は起動しない）を回し、作り直した成果物を同じ PR の別のコミットにする。`render.py` が残したエラー（スライドの崩れの見込み等）は出力と PR に挙がるので、人に伝える。出力が「自動で作り直せなかった」なら、出ている手順を案件のリポジトリで打って PR に足す（足すまで案件の `spec-check` が落ちることがある）。

## 4. 報告

- PR の URL をリポジトリごとに並べる
- 「成果物の作り直し」の行（コミットした件数・差が無い・自動でできなかった）をそのまま伝える
- 「同期で入らないもの（人が足す）」が出たら、行をそのまま伝える（`CODEOWNERS` の 1 行・`lead-policy.yaml`・`CLAUDE.md` の `@.claude/HARNESS.md`・枝 `lead/records`）
- **衝突**があれば、ファイルと理由（案件で変えた・案件で消した・同じ名前のファイルがある）を挙げる。汎用版の版は案件の `.harness/conflicts/` に置いてある。取り込むかは人が決める。`.github/workflows/ci.yml` の衝突は、取り込まないと CI の組分け（時間切れの防止）が入らないと添える
- 止まったリポジトリは、スクリプトが出した「どの段で止まったか」を伝える。ほかのリポジトリの同期は続けてよい
