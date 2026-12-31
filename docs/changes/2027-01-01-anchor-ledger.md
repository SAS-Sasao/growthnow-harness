---
分類: 直した
版: patch
---
機能の守る原則の影響の確かめで、2 つの枝の記録を両方残して取り込んだときに、変わった原則を見落とさないようにする。

- `impact-reviews.yaml` の `added` に、同じ欄の違う指紋が並んでいれば、その機能の下流の文書を要確認にする。前は後ろの行だけと比べ、片方の文では要確認が 0 件だった
- `added` が行の並びでない形に崩れていても、`impact.py --stage … --record` と `confirm` が落ちない。読めない行は書き戻さない
- `impact-reviews.yaml` の形の説明に `added` を足した
- **同期した案件への影響**: `project.yaml` に `anchor_businesses` を書いていない案件では何も変わらない
- 配るテストのうち 5 件が、案件の持つファイル（`project.yaml`・`pyproject.toml`・`docs/` の原本と手引きと一覧）の中身で落ちるのを直した。`anchor_businesses` を書いた案件で `test_anchor_rules.py` が必ず落ちていた。雛形の中身の確かめは汎用版のリポジトリでだけ行い、案件では理由を出して飛ばす
