---
name: design-docs
description: 基本設計書と詳細の YAML（エンティティ・API・画面・業務ルール）の形と書き方。設計チームのメンバーが使う。
---

# 設計書の書き方

形は [references/schemas.md](references/schemas.md)。基本設計の原本は `docs/02-design/` の下の工程ごとのディレクトリ（`00-architecture`・`01-functions`・`02-screens`・`03-interfaces`・`04-data`・`05-modules`）に置き、先頭に `meta`（どの文書のどの章の元か）を置く。書いたら `uv run python tools/spec_check.py` を回す。

| 検査 | 落ちるとき |
|---|---|
| D1 | 機能が機能要件に無い。機能に画面・API・バッチのどれもつながっていない |
| D2 | CRUD のエンティティが無い。作る（C）機能の無いエンティティ（警告） |
| D3 | 画面・IF の項目の行き先がエンティティの属性に無い（警告） |
| T3 | 用語集の「対応するエンティティ」が設計に無い（警告） |
| M1・M2・M3 | `meta` が無い・目録に無い文書や章を指す・置き場所が違う（警告。設計の凍結（`--release spec`）では M1・M2 がエラー） |
| C1・C2 | 決定の記録の不足（`docs/00-project/decisions.yaml`） |

改訂のときは `uv run python tools/impact.py --from spec/vN` で、変わった ID と直すべき下流（詳細の YAML・Gherkin・単体テスト仕様）を出してから直す。

クラス設計はモジュールの境界・依存の向き・主要なドメインのクラスまで。細かいクラス図はコードから作る。
