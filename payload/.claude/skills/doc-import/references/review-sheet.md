# 客先のレビュー指摘表の取込（`_incoming/review/`）

客先のレビュー指摘表（DOC-P15）は、成果物ごとの Excel の台帳で、共有の場（SharePoint 等）で客先と回す。リポジトリにあるのは空の雛形（`deliverables/10-pm/_review/雛形/`）だけである。あなたは、共有の場から落とした台帳を**確かめ**、ハーネスの側へ**影響のある所だけ取り込み**、PR に積む係。指摘の中身の正否は判断しない。

形と記号の詳細は req-docs の `references/schemas.md` の「客先のレビュー指摘表」にある。

## 0. 置き場所

```
deliverables/_incoming/review/                共有の場から落とした台帳（成果物ごとの xlsx。名前は変わっていてよい）
deliverables/_incoming/done/{日時}/review/     取り込んだ台帳と取込の案
deliverables/10-pm/_review/雛形/               空の雛形（render.py が作る。取込では変えない）
deliverables/10-pm/_review/取り込んだ台帳/     取り込んだ、成果物ごとに最新の台帳（取込が入れ替える。人は直さない）
deliverables/10-pm/_review/DOC-P15_レビュー指摘の集計.xlsx   全シート集計（tools/review_summary.py。取り込むたびに作り直す）
out/intake/review/                            確認の一覧（check.md）・取込の案（plan.md・plan.json）・PR の本文の節（pr.md）
```

- 台帳の成果物は、ファイル名の成果物 ID（`DOC-R01` など）か、指摘のシートの「対象の成果物」の（DOC-…）で決まる。どちらも無い台帳は取り込めない（RV1）
- 共有の場から直接取る道は無い。人が落としたファイルを置く

## 1. 確認

1. ブランチ: main なら `import/{YYYY-MM-DD}-review` を切る
2. `uv run python tools/review_sheet.py check`（台帳を指定するなら `check <パス> …`。回答の遅れの日数を変えるなら `--days N`）
3. `out/intake/review/check.md` を、台帳ごとに人に示す。どの指摘も「台帳・Excel の行・欄」を持つので、そのまま共有の場の台帳の直しの依頼にできる
   - **エラー**（RV1・集計に要る列が無い RV2）の台帳は取り込まない。落とし直すか、ファイル名に成果物 ID を入れてもらう
   - **警告**は取り込める。共有の場の台帳を直すか（例: 全部閉じたのに完了日が無い RV4・対応内容の書き忘れ RV5）、ハーネスの側を直すか（例: 関係者に無い人 RV7 は `stakeholders.yaml` に足す）を人に聞く
   - 列のずれ（RV2）は、客先が列を足した・見出しを変えた。足した列は読まない。要る列なら雛形に足す相談をする
   - 前の形の台帳（RV2。2026-12-20 の 19 列の雛形）は読んで取り込める。次の版のレビューからは新しい雛形（ヘッダの欄つき）で回すよう客先に頼む

## 2. 取込の案

1. `uv run python tools/review_sheet.py import`
2. `out/intake/review/plan.md` を人に示す
   - **集計**: 台帳ごとの指摘の数・残り・ヘッダの日付と工数
   - **WBS の案**: その台帳の成果物に当たる WBS の行の「客先レビュー」「客先指摘の修正」だけ。「書く」は空いた欄だけで、人が書いた値は「残す」。その成果物の WBS の行が章・機能ごとに 2 本以上あるときは、どの行に当たるかを台帳から決められないので書かない（人が行を選んで `plan.yaml` を直す）
   - **対応が要る指摘**: 閉じていない指摘（前の形の台帳では修正依頼だけ）と、該当箇所から根拠を示せる原本の項目の候補。直すのは人か文書の壁打ち（`/doc-talk`）で、取込は原本の中身を変えない

## 3. 取り込む（人が承認したら）

`uv run python tools/review_sheet.py import --apply`

- 台帳を `取り込んだ台帳/` に置き（同じ成果物の前の台帳と入れ替え）、全シート集計（成果物ごと・人ごと・全指摘）を作り直す。集計だけを作り直すときは `uv run python tools/review_summary.py`、台帳より古いかは `--check`
- WBS の「書く」の欄だけを `plan.yaml` に書く。書いた後に読み直し、狙った行の他が変わっていないことを確かめる（確かめられなければ書かない）。書いたら `render.py` で文書を作り直す
- 置いた台帳と案を `_incoming/done/{日時}/review/` に移す。雛形は変えない

## 4. PR

- コミットに入れるもの: `docs/01-requirements/04-plan/plan.yaml`（WBS を書いたとき）・作り直した `deliverables/`・`deliverables/10-pm/_review/`（取り込んだ台帳と集計）・`deliverables/_incoming/done/{日時}/review/`
- PR の本文の頭に `out/intake/review/pr.md`（台帳の数・指摘の数・残り・対応が要る指摘の数・確認の指摘の記号ごとの数・WBS に書いた欄の数）を貼り、続けて確認の警告で共有の場に直しを頼むものを並べる
- 対応が要る指摘は、直す作業（原本の直し → 作り直し → 共有の場の台帳に対応内容を書く）として PR の本文に一覧で残す
