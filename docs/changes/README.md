# 改版履歴の断片

汎用版の PR は、改版履歴（`docs/changelog.md`）と `harness.yaml` の `version` を触らない。変更の記録は、このフォルダに 1 件 1 ファイルの断片で置く。版と改版履歴の同じ行を取り合わないので、PR を取り込み直さずに並べてマージできる。区切りで統括が版を出す PR を 1 本出し、`bin/release.py build` が断片を改版履歴の表の行と詳細の節へ移し、版を上げ、断片を消す。

考え方は towncrier の news fragments、changesets の `.changeset/`、GitLab の `changelogs/unreleased/` と同じである。

## 書き方

ファイル名は `<ブランチの日付と内容>.md`（小文字の英数とハイフン。例: ブランチ `fix/2026-12-25-deliverable-def-density` なら `2026-12-25-deliverable-def-density.md`）。ブランチごとに名前が変わるので、PR どうしで同じ名前を取り合わない。

```markdown
---
分類: 直した        # 消した・変えた・足した・直した・文書 のどれか
版: patch          # patch か minor。書かなければ patch
---
成果物定義書の一覧の表を 1 行 1 件に収め、13 枚を 4 枚にした。

（2 行目から下は任意。書いたものは版の詳細の節に、1 行目の最初の文を見出しにして入る）
- 目的は要点を出し、読み手は成果物ごとの見出しの行へ移した
- **同期した案件への影響**: 作り直すと定義書の頁が減る
```

| 項目 | 決まり |
|---|---|
| 1 行目（概要） | 改版履歴の表の 1 セルに入る。何を変えたかを、案件の担当が読んで分かる 1〜2 文で書く。改行しない |
| 2 行目から下（詳細） | 任意。同期した案件への影響・移し方・確かめていないことは、ここに書く |
| 分類 | 表と詳細はこの順に並ぶ（壊すおそれのある変更を先に読ませる）: 消した・変えた・足した・直した・文書 |
| 版 | 案件が同期の後に作り直し・移行を要する変更（置き場所・原本の形・必須の項目が変わる等）は `minor`。ほかは `patch`。1 件でも `minor` があれば版は minor を上げる。0.x の間は major を使わない |
| pr | 書かなくてよい。版を出すときに、断片を main に入れた merge commit の題（Merge pull request #N）から引く。引けないときだけ `pr: 97` と書く |

## 断片が要らない変更

`docs/backlog.md`（後でやること）・`docs/notes/` の下（日付ごとの控え）・この README だけの変更。ハーネスの中身を変えない変更は版を上げない決まり（`CLAUDE.md`）と同じ範囲である。ほかの変更（`payload/`・`bin/`・`tests/`・`.github/`・手順書の `docs/*.md`）は断片が 1 つ要る。

## CI が止めるもの

`python3 bin/release.py check` が PR の CI（`changes` の job）と main への push で回る。

| 止めるもの | 理由 |
|---|---|
| 普段の PR が `docs/changelog.md`・`docs/changelog.html` を変えた | 改版履歴の同じ行を取り合い、並べてマージできなくなる |
| 普段の PR が `harness.yaml` の `version` を変えた | 版を上げるのは版を出す PR だけ |
| 断片の無い PR（上の要らない変更を除く） | 変更の記録が抜ける |
| 決まりに合わない断片（分類・版・概要・名前） | 版を出すときに止まる |
| 普段の PR が断片を消した | 消すのは版を出す PR だけ |
| 版を出す PR に、版・改版履歴・断片の削除のほかの変更がある | 版を出す PR は中身を変えない（CI でテストの組を飛ばすため） |
| 版を出す PR が版を下げた・表の一番上が新しい版でない・消した断片の概要が改版履歴に無い | 版は下げない。断片を消すだけで記録を落とさない |

## 版を出す（統括）

1. main の CI（main への push の実行）が最後の push まで緑であることを確かめる
2. 最新の origin/main から枝を切る（例: `chore/2026-12-25-release-0.8.4`）
3. `uv run python bin/release.py build` を回す（版は断片の `版` から決まる。決めて出すときは `--version 0.9.0`。下げる版は止まる）
4. `git add harness.yaml docs/changelog.md docs/changelog.html docs/search-index.json docs/changes` して commit し、PR を 1 本出す
5. CI が合格したらマージする。版を出すだけの PR は payload のテストの組を飛ばすので、数分で終わる
