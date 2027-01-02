---
paths:
  - "src/**"
  - "poc/**"
---

# コードの決まり

- 言語・フレームワークは、設計で確定した技術スタック（`docs/02-design/00-architecture/tech-stack.yaml`）に従う。確定していない技術を持ち込まない（要るなら止めて理由を返す）
- 置き場所は、本体が `src/`（同梱の組み合わせ。作り方の定義のある部品では分類 `source` の所。`.claude/rules/build-definition.md`）、PoC が `poc/`（凍結した仕様を通らない）。PoC のコードを本体へ持ち上げるかは人が決める
- 層と依存の向きは設計のモジュール構成（`docs/02-design/05-modules/modules.yaml`）に従う。domain の層は何にも依存しない
- クラス・関数・テーブルの名前は用語集の「対応するもの」に合わせる
- 書き方はコーディング規約の要点（`docs/02-design/00-architecture/coding/rules.md`）に従う。外す・変える・足すのは案件の決め（`docs/02-design/00-architecture/coding-standard.yaml`）だけで行い、技術スタックか案件の決めを変えたら `uv run python tools/coding_std.py build` で作り直す。要点の「止見」「知見」は検査が一部しか見ないので、検査が見ない形の全部を自分で見る（本の「見る所」は、その中でとくに見る所）
- テストを通すために期待値を埋め込まない
- ログに個人情報・発注元の担当者の名前を出さない
- 動かす環境は `env-engineer` が用意した Docker の環境（`compose.yaml`）。手元の環境だけで動く書き方をしない
- 画面のコードは `.claude/rules/ui.md` に従う
- 画面の共通（同梱の組み合わせ。作り方の定義のある部品では、3 つの場所を定義の `screens` で読み替え、UI11 の代わりにレビューで見る）: 共有の部品は `src/web/shared/` に置く。社内向け（`src/web/internal/`）と社外向け（`src/web/portal/`）は共有だけを読み込み、互いに読み込まない。業務の画面で表・条件の帯・確認の窓・メッセージを作り直さず、部品の元の道具（`ui-parts.yaml` の `wraps`）を直接読み込まない（`spec_check` の UI11）
