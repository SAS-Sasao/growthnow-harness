---
paths:
  - "docs/02-design/**"
  - "specs/design/**"
---

# 設計書の決まり

- 形は `.claude/skills/design-docs/references/schemas.md`
- 機能 ID は要件から引き継ぐ。一覧の設計書は 1 行を ID で特定し、ほかの設計書は ID を外部キーで持つ
- エンティティ名・属性名は用語集の用語に合わせる
- DDL（`db/schema.sql`）は `uv run python tools/gen_ddl.py` が作る。手で書かない
- 承認した要件の版（`req/vN`）だけを読む。設計できない粒度なら問合せの候補を設計のリードへ
- 書いたら `uv run python tools/spec_check.py` を回す（D: 設計書のつながり）
