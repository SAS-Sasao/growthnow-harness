---
name: sync-projects
description: 汎用版の更新を、選んだ案件のリポジトリへ同期する。案件の一覧と版の遅れを見せ、当てる先を選ばせ、dry-run の結果を見せてから、リポジトリごとに PR を出す（マージはしない）。「同期」「汎用版の更新を配る」「/sync-projects」と言われたときに使う。
argument-hint: "[owner/name ...]"
disable-model-invocation: true
---

# 汎用版の更新を案件へ届ける

汎用版が持つファイル（`harness.yaml` の `sync`）だけを当てる。案件が持つファイル（`template`）は触らない。
判定は `.harness/lock.yaml` を基準にした 3 方向（基準・案件の今・汎用版）。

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

## 4. 報告

- PR の URL をリポジトリごとに並べる
- **衝突**があれば、ファイルと理由（案件で変えた・案件で消した・同じ名前のファイルがある）を挙げる。汎用版の版は案件の `.harness/conflicts/` に置いてある。取り込むかは人が決める
- 止まったリポジトリは、スクリプトが出した「どの段で止まったか」を伝える。ほかのリポジトリの同期は続けてよい
