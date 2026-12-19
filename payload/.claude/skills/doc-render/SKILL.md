---
name: doc-render
description: 原本の YAML を文書の目録（docs/documents.yaml）と様式（公的な様式・発注元の様式）に流し込み、人が読む形（HTML・Word・Excel）を docs/rendered/ に作る。「人が読む形にして」「Word にして」「Excel にして」「HTML にして」「様式に入れて」「IPA の様式で」と言われたとき、各チームの最後の段で使う。
---

# 人が読む形を作る

```bash
uv run python tools/render.py           # docs/rendered/ に 文書ごとの HTML・Word・Excel と、目次（index.html）
uv run python tools/render.py --check   # docs/rendered/ が原本の YAML と合っているか（spec-check の workflow でも見る）
```

| 何で決まるか | 中身 |
|---|---|
| `docs/documents.yaml` | 文書の一覧・形式（html・docx・xlsx）・章立て・原本の置き場所。公的な様式に流し込む文書（`form`）もここ |
| `docs/templates/templates.yaml` | 発注元・社内の様式（`docs/templates/` に置いたファイル）に流し込む文書。**同じ文書の id なら documents.yaml より勝つ**。新しい id を書けば文書が増える。書き方は `docs/templates/README.md` |
| `templates/public/` | 公的な様式（デジタル庁 DS-120・IPA 非機能要求グレード 2018）。出典と使用条件は `templates/public/NOTICE.md` |
| 各 YAML の `meta.renders_to` | その YAML がどの文書のどの章になるか（`form` の無い文書だけ。複数の文書にまたがってよい） |

## 出るもの

- `form` の無い文書: 表紙（案件名・版・原本の日付・様式）・目次・章（元の YAML の表）。`architecture.yaml` は全体図（SVG）も描く
- `form` のある文書（Word）: 様式の見出しを残し、例文・例の表・コメント・説明の枠を消して、章の原本を入れる。原本の無い節は「未記入（…）」と書く（行政機関向けの節は「対象外の見込み・未確認」）。表紙は差し替え、末尾に出典と加工した旨
- `form` のある文書（Excel）: 様式の見出しの行の下に 1 件 1 行で入れる。「出典と生成」のシートを足す
- `docs/rendered/index.html`: 文書の一覧・逆向きの目次（文書 → 章 → 元の YAML）・どの文書にも入っていない YAML・**様式との食い違い（警告）**

## 決まり

- **`docs/rendered/` は Git で管理する**。原本の YAML と同じコミットに入れる（`git add docs/rendered`）。`--check` が落ちたら作り直してコミットする
- 生成物を手で直さない。直すときは原本の YAML（か対応表）を直して作り直す
- 生成物は毎回同じ中身になる（日付は原本の YAML の最終コミット日。コミット前は「未コミット」）。原本を変えていないのに差分が出たら、それは不具合として報告する
- 版は関門のタグ（`req/vN`・`spec/vN`）。タグの上で作れば「承認済み」、それ以外は「作業中」。`--check` は版の違いを見ない
- 様式との食い違い（見出し・シート・列が見つからない）は飛ばさず警告に出る。spec_check でも X1 として出る。PR に書く
- 非機能要求グレードの活用シートには、NF の `grade: {id, level}` がある行だけが入る。無い NF は「グレードに対応していない NF」のシートに出る
- 様式のファイル（`templates/public/`・`docs/templates/`）を手で直さない。公的な様式は汎用版が配る。発注元の様式は受け取ったものをそのまま置く
- Word の目次は、Word で開いたときに作り直す欄にしてある。PowerPoint はまだ無い
