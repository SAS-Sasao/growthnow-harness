---
paths:
  - "docs/**"
  - "tools/render.py"
---

# 人が読む形の決まり（cc-sier 08 §8.8）

- 原本は YAML。人が読む形（HTML・Word・Excel）は `uv run python tools/render.py` で `out/` に作る。生成物を手で直さない
- どの YAML がどの文書のどの章になるかは、YAML の `meta.renders_to` と文書の目録 `docs/documents.yaml` が決める。文書を足す・章を変えるときは目録を直す（目録は汎用版が持つので、汎用版に戻す）
- 目録の様式に「仮」とあるものは、出典の様式と照合していない
- HTML の図は cc-sier の ERP 文書の粒度に合わせる: 横幅 1,180 前後、1 枚で 1 つの問いに答える、箱の中は短い語句、上端に言い切りの題・下端に凡例と「案」「未確認」の注記、色はテーマに追従する変数
- Word・Excel・PowerPoint は様式に流し込む。発注元の指定 → 社内の標準 → 仮に公的な様式（デジタル庁 DS-120 の各種テンプレート・IPA 非機能要求グレードの活用シート）の順。様式の置き場所は `docs/templates/`
