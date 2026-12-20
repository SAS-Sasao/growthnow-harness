---
paths:
  - "docs/01-requirements/**"
  - "docs/00-project/**"
---

# 要件定義書の決まり

- 形は `.claude/skills/req-docs/references/schemas.md`。1 ファイル 1 文書、`items:` に 1 行 1 件、各行に `id`
- 置き場所は工程ごとのディレクトリ（`00-input`・`01-requests`・`02-business`・`03-system`・`04-plan`・`shared`。原本は `docs/documents.yaml` の `layout`）
- 先頭に `meta` を置き、`renders_to` にどの文書のどの章の元かを書く（複数可）
- 人が決めて変えた行は `decided_by: [DC-NNN]` で決定の記録（`docs/00-project/decisions.yaml`）を指す。問合せが回答済みになったら決定を起こす
- 技術スタックは**案**まで（`03-system/tech-stack.yaml`）。既定は Ubuntu + Docker・PostgreSQL。外すときは理由を書く
- データモデル（概念）は `03-system/data-model.yaml`（data-architect）。属性は書かない（主な識別子だけ）。エンティティには根拠の要件（`br`・`fn`）と業務 × エンティティ（`uses`）を持たせる
- 一度付けた ID は変えない・使い回さない。消すときは `status: 削除`
- 全ての行に出典（`source`）を付ける。RFP の文は言い換えずに写す。**写すときは「」で囲む**（「」の中は曖昧な言葉・用語の検査の対象外。地の文に混ぜない）
- ID を指す項目（`inquiry`・`question`・`blocks` など）は 1 つでもリストで書く
- 問合せの候補は `shared/candidates/{担当}.yaml` に `C-{略}-NN` で書く。`shared/inquiries.yaml` に書くのはリードだけ（`tools/inquiries.py merge`）
- 業務要件（`BR`）とシステム要件（`FN`・`NF`）を分ける。システム要件は 1 行ずつ根拠の業務要件（`br`）を持つ
- 決まっていない値は `TBD` と書き、問合せ（`INQ`）か未決（`Q`）につなぐ。推測で埋めない
- 未決・問合せは疑問形で書き、止まるもの・決める人・期限を付ける
- 人は記号か役割で書く
- 書いたら `uv run python tools/spec_check.py` を回し、自分が書いたファイルのエラーを 0 にする
- 一時のファイルは `.claude/state/tmp/` に置く（`/tmp`・`out/` に置かない）
- 発注元（この案件を頼んだ会社）は「発注元」、開発する側は「開発側」と書く。「顧客」「当社」は業務の中の言葉（取引先など）とぶつかるので、この意味では使わない
- 業務・業務の区分・機能・画面・帳票の名前と用語集の用語は、業務で使う用語の複合名詞で付ける（受注受付・受注確認・出荷指示・在庫引当・請求締め）。「受注の受け付け」のような「〜の〜」の言い換えや文（「注文を受ける」）にしない。補いは括弧書き（「受注登録（営業事務）」）。名前に使う用語は用語集に足す。説明の文は平易なまま（オーナー指摘 102。決まりは req-docs の `schemas.md`「名前の決まり」、検査は spec_check の T4）
