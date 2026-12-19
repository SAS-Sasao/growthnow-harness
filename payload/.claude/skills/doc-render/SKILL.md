---
name: doc-render
description: 原本の YAML を文書の目録（docs/documents.yaml）の様式に流し込み、人が読む形（HTML・Word・Excel）を作る。「人が読む形にして」「Word にして」「Excel にして」「HTML にして」と言われたとき、各チームの最後の段で使う。
---

# 人が読む形を作る

```bash
uv run python tools/render.py     # out/ に 文書ごとの HTML・Word・問合せ一覧の Excel と、目次（逆向きの目次つき）
```

| 何で決まるか | 中身 |
|---|---|
| `docs/documents.yaml` | 文書の一覧・形式（html・docx・xlsx）・様式（章立て）・原本の置き場所 |
| 各 YAML の `meta.renders_to` | その YAML がどの文書のどの章になるか（複数の文書にまたがってよい） |

- 出るもの: 表紙（案件名・版・作った日・様式）・目次・章（元の YAML の表。項目名は日本語の見出し）。`architecture.yaml` は全体図（SVG）も描く（`diagram` が無ければ層ごとに並べるだけで、流れは描かない）
- `out/index.html` に、文書の一覧と逆向きの目次（文書 → 章 → 元の YAML）、どの文書にも入っていない YAML を出す
- `meta` の無い YAML は目録の想定（`expects`）で章に入れ、「meta なし」と出す。直すときは `meta` を足す
- 生成物を手で直さない。直すときは原本の YAML を直して作り直す
- 版は関門のタグ（`req/vN`・`spec/vN`）。タグの上で作れば「承認済み」、それ以外は「作業中」
- Word には全体図を入れていない（HTML を見る）。PowerPoint はまだ無い
- 様式は「仮」。発注元の指定 → 社内の標準 → 公的な様式（IPA など）の順に差し替える。差し替えるときは目録の `template` と章を直す
- `out/` は Git に入れない。配るときは Actions の成果物か、PM が手で渡す
