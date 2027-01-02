---
paths:
  - "docs/02-design/**"
  - "specs/design/**"
---

# 設計書の決まり

- 形は `.claude/skills/design-docs/references/schemas.md`
- 基本設計の原本は工程ごとのディレクトリ（`00-architecture`・`01-functions`・`02-screens`・`03-interfaces`・`04-data`・`05-modules`）に置き、先頭に `meta`（どの文書の元か）を置く
- 技術スタックは設計で**確定**する（`00-architecture/tech-stack.yaml`。要件の案の `TS` を引き継ぐ）。変えたこと・新しく決めたことは決定の記録へ。同梱の組み合わせと違う部品があれば、作り方の定義も同じ段で書く（`.claude/rules/build-definition.md`）
- 改訂のときは `uv run python tools/impact.py` で影響範囲を出し、そこだけ直す（既定は前回の設計チームが読んだ要件の版（実行の記録の `read_versions.req` の SHA）からの差）
- 機能 ID は要件から引き継ぐ。一覧の設計書は 1 行を ID で特定し、ほかの設計書は ID を外部キーで持つ
- エンティティ名・属性名は用語集の用語に合わせる
- DDL（`db/schema.sql`）は `uv run python tools/gen_ddl.py` が作る。手で書かない
- 要件は今のブランチの原本をそのまま読む（要件のタグ `req/vN` は待たない。タグは任意。2026-12-21 オーナー決定）。設計に入る前にリードが `uv run python tools/spec_check.py --ready design` で要件定義が一通りできているかを確かめ、読んだコミットを実行の記録に残す
- 設計の途中で要件に戻るのはふつうのこと。要件の直しが要ると分かったら、要件の原本を直すか（その行の持ち主の担当）、要件定義のリードに渡す。設計の側だけを推測で合わせない。設計できない粒度なら問合せの候補を設計のリードへ
- 書いたら `uv run python tools/spec_check.py` を回す（D: 設計書のつながり）。警告は優先度で重さが違う（`templates/standards/check-levels.yaml`。高は設計の承認で必ず直す）。残す理由（`docs/00-project/check-waivers.yaml`）の承認者は人で、担当は `approved_by` を埋めない
- 機能・画面・帳票・バッチ・外部 IF の名前は、業務で使う用語の複合名詞で付ける（受注登録・出荷指示連携・受注一覧）。「〜の〜」の言い換えや文にしない。説明の文は平易なまま（オーナー指摘 102。req-docs の `schemas.md`「名前の決まり」、spec_check の T4）
- 処理・確認を名詞で呼ぶときと状態の値は業務の漢語（販売許可確認・与信確認・請求確定。状態の「済み」は「済」）。テーブル名は明細を持つ表が「〜ヘッダ」、明細が「〜明細」（130・133。spec_check の T4.状態・T4.文・D11.ヘッダ）。テーブルの物理名は英小文字のスネークケース・単数形で、ヘッダは `_header`・明細は `_detail`（`templates/standards/data.yaml` の `naming.table`。D11.物理名）
- YAML の流れの書き方（`{…}`・`[…]`）の値にカンマ・コロンを含むときは引用符で包む（`{text: "1,000 件を超えました", type: "decimal(12,0)"}`）。長い値は流れの書き方にしない（spec_check の Y5）
