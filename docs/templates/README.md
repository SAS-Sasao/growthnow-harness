# 案件の様式（docs/templates/）

発注元や社内の決まった様式（Word・Excel）で文書を出したいときは、**このディレクトリに様式のファイルを置き、`templates.yaml` に対応表を書く**。`uv run python tools/render.py` が原本の YAML を流し込み、`deliverables/{工程のフォルダ}/{成果物 ID}_{短い名前}/{成果物 ID}_{file_name}.docx`（か `.xlsx`）を作る（工程のフォルダは成果物 ID の工程の文字で決まり、補足資料は `00-共通/補足資料/`。例 DOC-R00-DS → `00-共通/補足資料/DOC-R00-DS_要件定義書/`）。

**設計とテストの文書を足すときは、段を決める項目を書く。** 設計（`DOC-D…`）は `phase`（基本設計・詳細設計）、テスト（`DOC-T…`）は `test_level`（テスト計画・単体テスト・内部結合テスト・外部結合テスト・総合テスト・受入テスト・移行テスト）。無ければ段が決まらず、工程のフォルダの直下に置き、`render.py` が「段が決まらない」と警告する。インフラ（`DOC-I…`）は `phase` の工程に置く（無ければ `90-その他`）。移行の計画と手順のように専用のフォルダに置く文書は `folder: migration`（`60-移行`）

- 選び方: 文書の id ごとに、`templates.yaml` にあればそれを使う。無ければ `docs/documents.yaml`（公的な様式 `templates/public/` を含む）を使う
- 同じ id を書くと、`docs/documents.yaml` のその文書を**書いたキーだけ**上書きする（`parts` を書かなければ目録の章をそのまま使う）。新しい id を書けば文書が増える
- 見出し・シート・列が様式に見つからないときは、飛ばさずに警告する（`render.py` の出力・`deliverables/index.html`・`spec_check.py` の **X1**）
- 様式のファイルは受け取ったまま置く。手で直さない（直すと、どこが発注元の様式かが分からなくなる）
- 公開のリポジトリでは、発注元の名前やロゴの入った様式を置かない

## Word の様式

様式の**見出し**（スタイルが「見出し 1」「見出し 2」…）を探して、その下に原本を入れる。見出しの下にある例文・例の表・コメント・説明の枠は消す。対応表に無い見出しの下には「未記入（本案件の原本に対応する項目が無い）」と書く。

```yaml
documents:
  - id: DOC-CUST-SPEC                 # 新しい文書（顧客の様式だけの文書）
    name: 機能仕様書（発注元の様式）
    stage: 要件定義                    # 版（req/vN・spec/vN）の付け方に使う
    formats: [docx]
    form:
      file: docs/templates/customer-spec.docx
      kind: docx
      top: 1                          # 何番の見出しを第 1 階層として数えるか（見出し 2 が章の様式なら 2）
      depth: 3                        # 第何階層までの見出しを残すか。それより下の見出しは例文として消す
      heading_style: "^Heading (\\d+)$"   # 任意。見出しのスタイル名が独自のとき（例: "^章見出し(\\d)$"）
      replace:                        # 表紙・ヘッダ: 段落の先頭が match なら、段落の文字を text にする
        - {match: 〇〇株式会社, text: "{customer} 様"}    # {name} {customer} {date_ja} {version} が使える
        - {find: （案）, text: ""}                        # find: 段落の一部だけを置き換える（ヘッダ・フッタの中の文字など）
      drop: [付録]                     # 任意。消す見出し（その下の見出しごと）
      public_sector: []               # 任意。「対象外の見込み」と書く見出し
      clear_cover_tables: false       # 任意。表紙の表（改訂履歴など）の見本の行を消す
      source_note: 発注元の様式（2027-01 受領）に流し込んだ   # 末尾の「出典と生成」に書く
    parts:
      - part: "2.1"                   # 章の番号（逆向きの目次に出す。様式の番号と合わせると分かりやすい）
        name: 機能の一覧
        heading: 機能/機能の一覧        # 様式の見出しの文字列。同じ文字列が 2 つあるときは「親/子」か番号（2.1）
        expects: [docs/01-requirements/03-system/functional-requirements.yaml]   # 原本
        key: items                    # 任意。原本の中のどのキーか（省略で meta 以外の全部）
        where: {kind: 機能}            # 任意。行の絞り込み（値の一致。リストならどれか）
        cols: [id, name, description] # 任意。出す列
```

- `heading` を省くと `name` で探す
- 1 つの原本を複数の章に入れてよい（`where` で分ける）
- 原本の行は表で出す。列が 7 つ以上あるときは、1 件ずつ「項目 | 値」の表にする

## Excel の様式

シートの**見出しの行**から列を探し、その下に 1 件 1 行で入れる。

```yaml
documents:
  - id: DOC-P12-DS                     # 既にある文書（課題管理簿）を発注元の様式に差し替える
    name: 課題一覧（発注元の様式）
    form:
      file: docs/templates/customer-issues.xlsx
      kind: xlsx
      sheets:
        - sheet: 課題一覧              # シートの名前
          part: "1"                    # どの章の原本を入れるか（documents.yaml の DOC-P12-DS の章 1 = risks.yaml）
          header_row: 3                # 見出しの行
          start_row: 4                 # 任意。最初のデータの行（省略で見出しの次の行）。見出しが 2 段なら 2 段目の次
          key: items                   # 任意（既定 items）
          where: {kind: 課題}           # 任意
          columns:                     # 列 → 原本の項目。列は見出しの文字列（同じ文字列を先に、無ければ前方一致）か列の記号（E）
            番号: id
            内容: text
            担当者: owner
            対応: response
            期限: due
            重要度: grade.level        # 「.」で入れ子の項目
          map: {kind: {課題: 問題, リスク: リスク}}   # 任意。値の置き換え
          rename: 課題一覧（本案件）      # 任意。シートの名前を変える
          cells: {A1: "{name} 課題一覧"}  # 任意。決まったセルに書く
          clear: true                  # 既定 true。データの行の見本の値を消す（書式は 1 行目のデータの行を写す）
          lists: {重要度: level3}       # 任意。列 → docs/lists.yaml の一覧の名前。プルダウンになる（様式にもとからある入力規則は残す）
      source_note: 発注元の様式（2027-01 受領）に流し込んだ
```

- 1 つのブックの複数のシートに入れるときは `sheets` を並べる
- 書式は最初のデータの行のものを、足した行に写す
- 末尾に「出典と生成」のシートを足す

## 文書ごとの共通のキー（documents.yaml と同じ。どちらに書いてもよい）

```yaml
  - id: DOC-P12-C1                     # 発注元の様式は -C1・-C2…（成果物 ID の付け方は documents.yaml の legend）
    name: 課題一覧（発注元の様式）
    file_name: 課題一覧_発注元様式       # ファイルの名前の日本語の部分（{ID}_{file_name}_{版}.xlsx）
    refs: [B-1]                        # 任意。発注元の文書番号など。成果物一覧の「外部の番号」に出る
    status: レビュー中                  # 任意。成果物一覧の状態を上書きする（docs/lists.yaml の deliverable_status）
    layout:                            # 任意。見かけ（既定で足りなければ）。全部のキーは Skill visual-check
      orientation: landscape
      paper: A3
      col_widths: {内容: 50}
      sheets: {課題一覧: {font_size: 9}}
```

## 確かめ方

```bash
uv run python tools/render.py          # 警告（様式との食い違い）を見る。deliverables/index.html の末尾にも出る
uv run python tools/spec_check.py      # X1 が 0 件か
```

見かけは `uv run python tools/visual_check.py` で確かめる（LibreOffice で PDF にし、PNG に描く。Skill `visual-check`）。崩れたら様式は直さず、`layout:` か原本を直す。最後に Word・Excel で開いて見るのは人。
