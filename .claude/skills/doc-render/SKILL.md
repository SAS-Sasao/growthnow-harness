---
name: doc-render
description: 原本の YAML を文書の目録（docs/documents.yaml）と様式（公的な様式・発注元の様式）に流し込み、人が読む形（HTML・Word・Excel・PowerPoint）を deliverables/ に作る。「人が読む形にして」「スライドにして」「パワポにして」「Word にして」「Excel にして」「HTML にして」「様式に入れて」「IPA の様式で」と言われたとき、各チームの最後の段で使う。
---

# 人が読む形を作る

```bash
uv run python tools/render.py --office-fit off   # deliverables/ に 文書ごとの HTML・Word・Excel・PowerPoint と、目次（index.html）
uv run python tools/render.py --check   # deliverables/ が原本の YAML と合っているか（spec-check の workflow でも見る）
```

`--office-fit` の既定は `off`（本物の Office を起動しない）。`--office-fit auto` を付けると、Windows の PowerPoint がある PC（WSL を含む）では PowerPoint が起動して表の高さを測る。`auto` で作るのは、人がそう指定したときだけ。

成果物は 4 本まで並べて作る。本数はメモリーの空き（WSL では Windows の空きも）とコアの数で決まり、終わりに「作った本数」と出る。空きが足りないとき・`--office-fit auto` のとき・Windows と macOS では 1 本になる。PC が重いときは `RENDER_JOBS=1` を付けると並べない。「1 本でやり直す」と出たら、書かれた文書の途中で処理が落ちている（多くはメモリー不足）。やり直しまで済んで終わりの値が 0 なら、できた物はそのまま使える。

| 何で決まるか | 中身 |
|---|---|
| `docs/documents.yaml` | 文書の一覧・形式（html・docx・xlsx）・章立て・原本の置き場所。公的な様式に流し込む文書（`form`）もここ |
| `docs/templates/templates.yaml` | 発注元・社内の様式（`docs/templates/` に置いたファイル）に流し込む文書。**同じ文書の id なら documents.yaml より勝つ**。新しい id を書けば文書が増える。書き方は `docs/templates/README.md` |
| `templates/public/` | 公的な様式（デジタル庁 DS-120・IPA 非機能要求グレード 2018）。出典と使用条件は `templates/public/NOTICE.md` |
| 各 YAML の `meta.renders_to` | その YAML がどの文書のどの章になるか（`form` の無い文書だけ。複数の文書にまたがってよい）。前の ID（`formerly`）でも通るが spec_check が M4 で警告する |
| `docs/lists.yaml` | 選択肢（状態・種類・段・高中低・レベル）。Excel では隠しシート「リスト」とプルダウンになる。文書の `lists: {列の見出し: 一覧の名前}` で付ける。spec_check の L1 が原本の値を照合する |
| 文書の `layout:` | 向き・用紙・折り返し・列幅・文字の大きさ。書き方は visual-check の Skill |
| 章の `figures:` / `no_figure:` | 章に載せる図（`tools/diagrams.py` の種類）と、図が要らない理由。HTML の文書の章にどちらも無いと spec_check が F1 で警告する |

## 置き場所

```
deliverables/             人が読む成果物（生成物・Git で管理・Pages の公開元）
  index.html              成果物一覧（入口。DOC-X01 の表と凡例）
  DOC-X01_成果物一覧.xlsx
  00-共通/ 10-PJ管理/ 20-要件定義/ 30-設計/ 40-テスト/ 50-実装/ 60-移行/   フェーズに沿う工程（下は 1 文書 1 フォルダ {ID}_{短い名前}/。インフラ I は目録の phase の工程、移行の計画と手順は 60-移行、補足資料は 00-共通/補足資料/）
    30-設計/31-基本設計/ 32-詳細設計/                                    設計は段のフォルダの下（目録の phase）
    40-テスト/40-テスト計画/ 41-単体テスト/ 42-内部結合テスト/ 43-外部結合テスト/ 44-総合テスト/ 45-受入テスト/ 46-移行テスト/   テストは段のフォルダの下（目録の test_level）
  assets/doc.css・doc.js  HTML の共通の見た目と表の絞り込み（各 HTML が相対で読む。--check の比較に入る）
docs/                     原本の YAML・目録・様式と選択肢の設定（人が直接読むものではない）
```

- フォルダは成果物 ID の工程の文字で決まる（目録に dir は書かない）。1 つの文書の HTML・Word・Excel・PowerPoint は同じフォルダ
- 前の置き場所 `docs/rendered/` に生成物が残っていると、render が消して「移した」と出す。`git add -A docs/rendered deliverables .harness/made-files.txt` で記録する

## 出るもの

- `form` の無い文書（HTML）: 表紙（成果物 ID・版・原本の日付・様式）・左の目次（スマホでは上）・章番号・**章の図（見せる層）→ 元の YAML の表（詳細の層）**の順。各 YAML に「原本: …」（GitHub のファイルへのリンク。remote が無ければ文字）
  - 図は `figures` の順に `tools/diagrams.py` が描く。`swimlane` で `of` を省くと業務ごと、`table: flow` で図の直後に手順の表（図の箱の番号 = 表の No）
  - 表: ID の列は折り返さず左に固定、見出しの行は固定、空欄は「—」、数は右寄せと桁区切り。列が 8 より多い表は主な列だけを表にし、残りを行の下に「項目: 値」で並べる。12 件を超える表には絞り込みと件数。スマホでは 1 件ずつのカード
  - 行の ID にアンカー `id="id-{ID}"`。表・文・図の中の ID（FN-012・INQ-001・BR-… 等）は、定義の行へのリンク（同じ文書の中、無ければ目録の順で最初に定義する文書へ相対パス。どこにも無ければリンクにしない）
  - Word（docx）には図を入れない（「この章の図は HTML 版にある」と書く）。自前の様式の文書は Word をやめてスライドにした（2026-12-19 オーナー決定。Word は案件が `formats` に docx を書いたときだけ）
- `formats` に `pptx` のある文書（自前の様式の R01・R02・P01・D01）: `templates/slides/{r01,r02,p01,d01}.yaml`（文書ごとの対応表。`document.id` で目録と結ぶ）に従い `tools/render_slides.py` が作る。題は結論の一文、図と要点の表、全件は付録の表。**名前（作業の言葉）が主・ID は灰色の従**、人は呼び名（`tools/people.py`）で ID を出さない、文の中の ID は日本語に言い換え、YAML の名前を出典として出さない（検査で致命）。目的・背景・前提・制約は箇条書きの文、R02 に画面（想定）、R01 の状態の遷移は分かれ目と条件つき。記載事項の一覧（IPA 要件定義ガイド・DS-120）の網羅を数え、残りがあればエラー（非機能要求グレードは DOC-R11-IPA が受け持つ）。原本が無い節は「原本がまだ無い」の枚。作った元の原本と生成器の指紋を pptx のプロパティに残し、変わっていなければ作り直さない。詳しくは `templates/slides/README.md`
- `form` のある文書（Word）: 様式の見出しを残し、例文・例の表・コメント・説明の枠を消して、章の原本を入れる。原本の無い節は「未記入（…）」と書く（行政機関向けの節は「対象外の見込み・未確認」）。表紙は差し替え、末尾に出典と加工した旨
- `form` のある文書（Excel）: 様式の見出しの行の下に 1 件 1 行で入れる。「出典と生成」のシートを足す
- **成果物一覧（DOC-X01）**: `deliverables/DOC-X01_成果物一覧.xlsx`（成果物一覧・凡例・出典のシート）と、`index.html` の先頭の表。目録の全文書を 1 行ずつ（ID・名前・工程・形式・様式・元の YAML・状態・承認した版・最終の生成日・外部の番号・ファイル）。状態は自動（承認のタグの中身と同じ → 承認済・元の YAML が無い → 未着手・それ以外 → 作成中。`status:` で上書き。廃止した文書は `status: 廃止` で残す）
- **成果物定義書（DOC-X04）**: `deliverables/00-共通/DOC-X04_成果物定義書/DOC-X04_成果物定義書.pptx`。成果物一覧で「作成する」顧客提示の成果物だけを、全体の一覧表（ID・名前・区分・作成の時期・形式・目的の要点・承認する人）と、成果物ごとの定義の表（見出しの行に読み手、章・記載項目・範囲と粒度）で示す。一覧の目的の要点は定義の `short_purpose`（1 行に収まる長さ。無ければ目的の全文）。成果物一覧と同じ `render.py` の回で作る。定義は `templates/standards/deliverable-definitions.yaml`（汎用版の既定）と `docs/00-project/deliverable-definitions.yaml`（案件の差分）から組み立てる（`tools/deliverable_spec.py`）。成果物一覧との食い違いは spec_check の N3（作り直して直す）、定義の抜けや誤りは N4
- ファイルの名前: `{工程のフォルダ}/{成果物 ID}_{短い名前}/{成果物 ID}_{file_name}.{拡張子}`（版はファイル名に入れず、表紙と成果物一覧に出す）。版は、元の YAML が最新の承認のタグ（要件 `req/vN`・設計 `spec/vN`）から変わっていなければ `vN`、変わっていれば次の案 `v{N+1}案`
- 成果物 ID の付け方（凡例は documents.yaml の `legend`）: `DOC-{工程}{2 桁}`、自前でない様式は `-DS`・`-IPA`・`-C1`… を足す。工程 X 横断・P PJ 管理・R 要件・D 設計・T テスト・B 実装・I インフラ。00 は工程の 1 冊・01〜09 本体・10〜19 一覧と台帳・90〜99 補助。同じ中身で様式だけ違うものは番号を共有。ID は使い回さない。spec_check の N1・N2 が形と重複を見る
- `deliverables/index.html`: 成果物一覧と凡例・文書の一覧・逆向きの目次（文書 → 章 → 元の YAML）・どの文書にも入っていない YAML・**様式との食い違い（警告）**

## 決まり

- **`deliverables/` は Git で管理する**。原本の YAML と同じコミットに入れる（`git add deliverables .harness/made-files.txt`）。`--check` が落ちたら作り直してコミットする。`--check` はスライドが無い・古い（原本か生成器が変わった）・必須の記載事項の一覧に残りがある・受け持ちの文書（DOC-R11-IPA）が無いときもエラー。Office の無い CI では `--office-fit off` と同じ
- 生成物を手で直さない。直すときは原本の YAML（か対応表）を直して作り直す
- 生成物は毎回同じ中身になる（日付は原本の YAML の最終コミット日。コミット前は「未コミット」）。原本を変えていないのに差分が出たら、それは不具合として報告する
- 版はフェーズゲートのタグ（`req/vN`・`spec/vN`）。タグの上で作れば「承認済」、それ以外は「作業中」。`--check` は版の違いを見ない
- 様式との食い違い（見出し・シート・列が見つからない）は飛ばさず警告に出る。spec_check でも X1 として出る。PR に書く
- 非機能要求グレードの活用シートには、NF の `grade: {id, level}` がある行だけが入る。無い NF は「グレードに対応していない NF」のシートに出る
- 様式のファイル（`templates/public/`・`docs/templates/`）を手で直さない。公的な様式は汎用版が配る。発注元の様式は受け取ったものをそのまま置く
- Word の目次は、Word で開いたときに作り直す欄にしてある。スライドの目次は章扉から作る
- **スライドの上部の文は、枚ごとに要点を原本に書く**（`docs/00-project/slide-points/{文書 ID}.yaml`。書き方は `.claude/skills/customer-docs/references/slide-points.md`）。書く所は `uv run python tools/slide_points.py make --doc DOC-R01` で作り、`check` で確かめる。文の無い枚は空で出て、作ったときに「上部の文の無い枚 N」と出る。原本の行が変わった文は出さず、`--check` でエラーにする
- **作ったら visual-check の Skill で見かけを確かめる**（Excel・Word・PowerPoint・HTML を実際に描いて PNG で見る。崩れは原本か `layout:` で直す）
