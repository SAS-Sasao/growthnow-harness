---
paths:
  - "docs/01-requirements/**"
---

# 要件定義書の決まり

- 形は `.claude/skills/req-docs/references/schemas.md`。1 ファイル 1 文書、`items:` に 1 行 1 件、各行に `id`
- 一度付けた ID は変えない・使い回さない。消すときは `status: 削除`
- 全ての行に出典（`source`）を付ける。RFP の文は言い換えずに写す
- 業務要件（`BR`）とシステム要件（`FN`・`NF`）を分ける。システム要件は 1 行ずつ根拠の業務要件（`br`）を持つ
- 決まっていない値は `TBD` と書き、問合せ（`INQ`）か未決（`Q`）につなぐ。推測で埋めない
- 未決・問合せは疑問形で書き、止まるもの・決める人・期限を付ける
- 人は記号か役割で書く
- 書いたら `uv run python tools/spec_check.py` を回す
