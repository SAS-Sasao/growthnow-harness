---
name: visual-check
description: 人が読む形（deliverables/ の HTML・Word・Excel・PowerPoint）と、画面（E2E のスクリーンショット）の見かけが崩れていないかを、実際に描いて確かめ、崩れていれば直して作り直す。「見かけを確かめて」「崩れていないか」「Excel が切れている」「レイアウトを直して」「スクショで確認」と言われたとき、および doc-render の後・PR の前に、どのチームでも使う。
---

# 見かけを確かめて直す

```bash
uv run python tools/visual_check.py                       # deliverables/ と docs/**/*.html を全部
uv run python tools/visual_check.py --files deliverables/00-共通/補足資料/DOC-P02-DS_WBS/*.xlsx   # 一部だけ
uv run python tools/visual_check.py --kind pptx docx      # 形式で絞る（html・docx・xlsx・pptx。CI は形式の組ごとに分けて回し、xlsx は --shard 1/3 の形で 3 つに分ける）
uv run python tools/visual_check.py --no-pdf              # PDF にする描き手が無いとき（ファイルの中身の検査だけ）
uv run python tools/visual_check.py --engine office       # 本物の Office（Windows の Word・Excel・PowerPoint）で描く（オーナーの指定があるときだけ）
```

**既定は LibreOffice で描く。本物の Office はオーナーが指定したときだけ使う。** `--engine` を付けなければ LibreOffice で PDF にする。`--engine office` は本物の Office、`--engine auto` は WSL から Windows の Office（COM）が使えれば Office、無ければ LibreOffice で PDF にする。
LibreOffice では出ない崩れ（PowerPoint で表の行が伸びて下の帯に重なる、英数の語が「-」で折れる等）が Office では出る。どちらで描いたかは `report.json` の `files[].engine`（`office` / `libreoffice`）に残る。
使えるかは `uv run python tools/office_export.py --check` で確かめる。

- 出力: `.claude/state/visual/{日時}/` に PNG と `report.json`。標準出力に「致命 / 警告 {コード} {ファイル} {場所}: {中身}」
- 終了コード: 致命が 1 件でもあれば 1。日本語のフォントが 0 件なら 2（撮っても豆腐になるので止まる）
- 要るもの: Playwright の Chromium（`uv run playwright install chromium`）、LibreOffice（`soffice`。入れ方は env-engineer・`docs/` の手順書）か手元の Windows の Office、日本語のフォント（`fonts-noto-cjk` 等）

## 見るもの

| コード | 対象 | 中身 |
|---|---|---|
| H1〜H5 | HTML（デスクトップ 1280・タブレット 834・スマホ 390・ダーク） | 横スクロール・大きさ 0 の図・文字と背景が同じ色・画面からはみ出す表・文字と背景の対比（3:1 未満は致命、4.5:1 未満は警告） |
| T1〜T6 | HTML の表 | T1 列が細すぎる（1 行 4 文字未満で折り返す。致命）・T2 1 つのセルの中身が画面の高さを超える・T3 件数の多い表で見出しの行が固定されていない・T4 リンク先のファイルかアンカー（`id="id-{ID}"`）が無い（致命）・T5 定義のある ID がリンクになっていない（自分の行の中に添えた自分の ID は除く）・T6 表・カード・項目の見出しに YAML の項目名（英小文字の語）が出る（致命） |
| W1〜W4 | Word | 表が本文の幅より広い・画像が広すぎる・空の見出し・罫線の無い表 |
| E1〜E6 | Excel | 隣にはみ出す文字・行の高さが足りず切れる・横に広いのに「幅に合わせて印刷」が無い・結合の誤り・折り返さない改行・見出しの行の固定が無い |
| P1・P2 | PowerPoint | 枠からはみ出す文字・スライドの外に出た図形 |
| P3 | PowerPoint（engine が office のときだけ） | 本物の PowerPoint で開いた後の大きさで、表・図が下の帯（「詳細と注記」）に重なる |
| S1 | 全部 | 様式の見本の印（○○・△△・XX・（サンプル））が残っている |
| D0〜D3 | PDF にしたもの | 変換できない（D0 は致命。見ていないので合格にしない）・ページの外の文字・ほぼ空のページ・ページ数が見込みより多い（印刷が崩れている） |

## 手順（直すのは 1 回まで）

1. `tools/visual_check.py` を回す
2. **致命の PNG と、各文書の 1 ページ目の PNG を Read で見る**（数字だけで判断しない。検査が拾えない崩れもある）
   - HTML は **表の PNG（`__desktop-light__rows`・`__desktop-light__cols`・`__mobile-light__rows`）を必ず Read で見る**。見るところ:
     1 行に数文字しか入らない列が無いか・ID が途中で折れていないか・行の境目が分かるか・空欄が「—」か・
     スマホで 1 件ずつのカードとして読めるか・図（見せる層）と直後の表（詳細の層）の並びが読めるか。読みにくければ PR に書く
3. 直す。**直す場所は原本と設定だけ**:
   - 中身の問題（長すぎる・空）→ 原本の YAML
   - 幅・向き・折り返し・文字の大きさ → `docs/documents.yaml` か `docs/templates/templates.yaml` の `layout:`（下表）
   - 選択肢 → `docs/lists.yaml`
   - 案件の側で直せない（生成の不具合）→ `tools/` は直さない。`docs/00-project/runs/` と PR の本文に「汎用版への要望」として書く
4. `uv run python tools/render.py --office-fit off` で作り直し、もう一度 1 を回す
5. 残った致命・警告は PR の本文に一覧で書く（直さなかった理由を添える）。PNG は、非公開のリポジトリなら CI の artifact でも見られる（公開のリポジトリでは上げない。誰でも取れるため）

## `layout:`（documents.yaml・templates.yaml の文書ごと）

| キー | 既定 | 意味 |
|---|---|---|
| `orientation` | 中身の幅で自動 | `portrait` / `landscape` |
| `paper` | A4（広すぎれば A3） | `A4` / `A3` |
| `fit_width` | true | Excel を幅 1 ページに合わせて印刷 |
| `wrap` | true | 折り返して、行の高さを中身から決める |
| `font_size` | 様式のまま（Word の表は 9pt） | 数字 |
| `max_table_cols` | 6 | Word の表の列の上限（超えた列は落とす） |
| `col_widths` | 中身から | `{見出し: 幅}`（Excel は文字数、Word は比率） |
| `max_col_width` | 60 | Excel の列幅の上限 |
| `sheets` | — | `{シート名: {上のキー}}` シートごとの上書き |

## 決まり

- 生成物（`deliverables/`）を手で直さない。直したものは次に作ったとき消える
- 様式の見本のシート（使い方・書式例）の警告は、様式のまま配るものなので直さない。PR に書かなくてよい
- 画面（build-loop）は Playwright の E2E でスクリーンショットを撮り、同じ手順で見る。見る観点は frontend-design の Skill（文字の詰まり・揃え・余白・色の対比）
