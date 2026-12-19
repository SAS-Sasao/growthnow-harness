---
name: status
description: 案件の状態（関門・問合せ・未決・検査・ループ）を答える。「状況」「どこまで進んだ」「status」と言われたときに使う。
---

# 案件の状態

次を集めて答える。ファイルは作らない。

1. 関門のタグ: `git tag --list 'req/v*' 'spec/v*' --sort=-v:refname`
2. 検査: `uv run python tools/spec_check.py` の件数と、エラーの上位
3. 問合せ: `docs/01-requirements/inquiries.yaml` の状態ごとの件数と、回答期限を過ぎたもの（ID で挙げる）
4. 未決: `docs/01-requirements/scope.yaml` の Q
5. ループ: `gh issue list --label loop:run` と `--label loop:blocked`
6. 次に人が決めること
