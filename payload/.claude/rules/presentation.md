---
paths:
  - "docs/**"
  - "tools/render.py"
---

# 人が読む形の決まり（cc-sier 08 §8.8）

- 原本は YAML。人が読む形（HTML・Excel）は `uv run python tools/render.py` で `out/` に作る。HTML を手で直さない
- HTML の図は cc-sier の ERP 文書の粒度に合わせる: 横幅 1,180 前後、1 枚で 1 つの問いに答える、箱の中は短い語句、上端に言い切りの題・下端に凡例と「案」「未確認」の注記、色はテーマに追従する変数
- Word・Excel・PowerPoint は様式に流し込む。顧客の指定 → 社内の標準 → 仮に公的な様式（デジタル庁 DS-120 の各種テンプレート・IPA 非機能要求グレードの活用シート）の順。様式の置き場所は `docs/templates/`
