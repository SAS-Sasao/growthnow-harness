---
name: doc-render
description: YAML の原本から人が読む形（HTML・Excel）を作る。「人が読む形にして」「Excel にして」「HTML にして」と言われたときに使う。
---

# 人が読む形を作る（cc-sier 08 §8.8）

```bash
uv run python tools/render.py     # out/ に HTML（文書ごと + 目次）と、問合せ一覧の Excel
```

- HTML を手で直さない。直すときは原本の YAML を直して作り直す
- 図を足すときは cc-sier の ERP 文書の図の粒度に合わせる（`.claude/rules/presentation.md`）
- Word・PowerPoint の様式への流し込みはまだ無い。様式を決めてから足す（顧客の指定 → 社内の標準 → 仮にデジタル庁 DS-120 の各種テンプレート・IPA 非機能要求グレードの活用シート。GrowthNow の N53）
- `out/` は Git に入れない。配るときは Actions の成果物か、PM が手で渡す
