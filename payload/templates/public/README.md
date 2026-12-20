# 公的な様式（templates/public/）

`tools/render.py` が原本の YAML を流し込む公的な様式。どの文書をどの様式で作るか（対応表）は `docs/documents.yaml` の `form` にある。出典と使用条件は `NOTICE.md`。

| ファイル | 文書の id | 何が入るか | 流し込みの方法 |
|---|---|---|---|
| `ds120-requirements-definition.docx` | DOC-R00-DS | 業務要件（1 章）・機能要件（2 章）・非機能要件（3 章。非機能要求グレードの大項目で節に分ける） | 見出し（第 3 階層まで）を残し、例文を消して原本を入れる。原本の無い節は「未記入」。行政機関向けの節（ISMAP のクラウドの選定・前任事業者からの引継ぎ）は「対象外の見込み・未確認」 |
| `ds120-project-plan.docx` | DOC-P01-DS | 目的・対象業務・課題・成果物・KPI・前提と制約・リスク・日程・見積もり・体制 | 同上。予算の節の「○○システム」などの見本の見出しは消す。表紙の改訂履歴の表は見本の行を消す |
| `ds120-wbs.xlsx` | DOC-P02-DS | 計画の WBS（`plan.yaml` の schedule・deliverables） | WBS の番号の深さでレベル 1〜4 の列に入れる。ステークホルダーの列は、担当・開始・終了・先に終える作業・フェーズゲート・問合せ・確認事項の列に置き換える |
| `ds120-issue-management.xlsx` | DOC-P12-DS | 課題とリスク（`risks.yaml`） | 「課題管理簿①」と「課題対応状況一覧表」の見出しの列に入れる |
| `ds120-risk-analysis.xlsx` | DOC-P13-DS | リスク（`risks.yaml` の kind: リスク） | 「リスク管理簿の例」のシート（名前を「リスク管理簿」にする） |
| `ipa-nfr-grade-2018-katsuyo-sheet.xlsx` | DOC-R11-IPA | 非機能要件（`grade: {id, level}` のある NF） | 項番の行の右に「本案件の選択レベル・根拠・原本の NF」の列を足す。grade の無い NF は別のシート |

- 発注元・社内の様式で作りたいときは、ここを直さず `docs/templates/` に置く（`docs/templates/README.md`）。同じ文書の id なら、そちらが勝つ
- 様式を差し替える（新しい版が出た）ときは、汎用版で差し替えて `NOTICE.md` の取得日を直し、`uv run pytest tests/tools/test_render_forms.py` と `uv run python tools/spec_check.py`（X1）で見出しのずれを確かめる
- `.xls` の様式は openpyxl で読めないため、`tools/convert_xls.py`（xlrd）で `.xlsx` に作り直して置く
