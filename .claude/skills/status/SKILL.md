---
name: status
description: 案件の状態（フェーズゲート・問合せ・未決・検査・ループ）を答える。「状況」「どこまで進んだ」「status」と言われたときに使う。
---

# 案件の状態

次を集めて答える。ファイルは作らない。

1. フェーズゲートのタグ: `git tag --list 'req/v*' 'spec/v*' --sort=-v:refname`（要件のタグ `req/v*` は任意。客先の承認の記録を残したときだけある）と、設計に入れるか: `uv run python tools/spec_check.py --ready design` の結論と足りないもの（設計チームが最後に読んだ要件の版は、設計の実行の記録の `read_versions.req`）
2. 検査: `uv run python tools/spec_check.py` の件数と、エラーの上位
3. 問合せ: `docs/01-requirements/shared/inquiries.yaml` の状態ごとの件数と、回答期限を過ぎたもの（ID で挙げる）
4. 未決: `docs/01-requirements/01-requests/scope.yaml` の Q
5. ループ: `uv run python tools/gh_rest.py issue-list --label loop:run` と `--label loop:blocked`
6. 実行の記録: `docs/00-project/runs/` の新しい順に 3 件（チーム・入口・結果・PR）
7. 決定の記録: `docs/00-project/decisions.yaml` の直近の決定と、回答済なのに決定が無い問合せ
8. 次に人が決めること
