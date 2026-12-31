# 要件定義チーム

要件定義チーム（`/req-team`）は、RFP・議事録・問合せの回答から、要件定義書の一式を作る。

**この頁で分かること**: 要件定義の始め方、できた文書の読み方と直し方、設計へ進む条件。

- 中身は、原本（`docs/` の YAML）に 1 回だけ書く。人が読む文書は、道具が原本から作る
- 文書を手で直したら、`/doc-import` で原本に戻す。戻さないと、次に作り直したときに消える
- 答えの出ていない問合せがあっても、一覧に残して進む。文書がそろわなければ、設計チームは始まらない

| 項目 | 内容 |
|---|---|
| 対象 | 汎用版（版は[改版履歴](./changelog.md)） |
| 読む人 | 案件を始める PM・要件定義の担当 |
| 関連 | [書き方の決まり](./rules.md)・[成果物の形](./deliverable-specs.md)・[はじめに](./guide-start.md)・[設計チーム](./guide-design.md)・[ハーネスの設計](./harness-design.md) |

## このチームでできること

- RFP・議事録・問合せの回答から、業務要件・システム要件・非機能要件・技術スタックの案・PJ 計画・全体テスト計画を原本の YAML にする
- 原本の YAML から、人が読む成果物（HTML・PowerPoint・Excel・公的な様式の Word・Excel）を作り、GitHub Pages で読めるようにする
- 大規模の案件では、システム要件定義書をサブシステムごとに分ける
- 成果物を見ながら話して直す（壁打ち）・手で直した文書を原本に戻す（取り込み）
- 要件定義が一通りできたかを機械で確かめる（足りなければ設計チームは止まる）

## PM が見る要点

| 見る点 | 内容 |
|---|---|
| いつ回すか | RFP などの入力がそろった案件の最初（`/pj --until req`）。回答・議事録が来たときは改訂 |
| 次へ進む条件 | `spec_check.py --ready design` が通る（文書の原本がそろう・中身がある・エラー 0 件）。PR をマージする。タグ `req/vN` は任意 |
| PM が判断する所 | 問合せの客先への送付・用語の確定・サブシステムの分け方（大規模）・客先の承認の記録・Pages に顧客の情報を出してよいか |

## 担当者の早見表

| やりたいこと | コマンド・操作 | この頁の節 |
|---|---|---|
| 要件定義書一式を作る・直す | `/req-team` | [要件定義（初回）](#s-要件定義-初回) |
| システム要件定義書をサブシステムに分ける | `/req-team --mode 分割` | [大規模の分割](#s-大規模-システム要件定義書をサブシステムごとに分ける-req-team-mode-分割) |
| 成果物を読む・見た目を確かめる | Pages で開く | [人が読む成果物](#s-人が読む成果物-deliverables) |
| 客先のレビュー指摘を取り込む | `/doc-import` | [レビュー指摘の取り込み](#s-客先のレビュー指摘を取り込む) |
| WBS の行を作る・前後関係を直す | `/pj`（自動） | [WBS の行](#s-WBS-の行を作る-前後関係を直す) |
| 設計に入れるかを確かめる | `spec_check.py --ready design` | [一通りできたかの確かめ](#s-要件定義が一通りできたかの確かめ-と-任意の要件の承認) |
| 特定の成果物を話しながら直す | `/doc-talk DOC-R01` | [文書の壁打ち](#s-文書の壁打ち-doc-talk) |
| 手で直した文書・議事録・回答を取り込む | `/doc-import` | [取り込み](#s-手で直した文書-議事録-問合せの回答の取り込み-doc-import) |

## 手順

### 要件定義（初回）

<div class="steps" markdown="1">

1. RFP などの入力を用意する。
2. `/pj --until req` を打ち、[聞かれること](./guide-start.md#s-聞かれること)に答える。
3. ドラフトの PR を読む。

</div>

<div class="auto" markdown="1">

最後に検査（`spec_check`）→ 人が読む形の生成（`render.py`）→ ドラフトの PR まで進んで止まる。段 3 では、アプリとして要る機能の抜けを問合せ一覧に[「提案」で出す](./deliverable-specs.md#s-アプリとして要る機能の抜けの-提案)。

</div>

<div class="check" markdown="1">

- PR に書かれた検査の結果・レビューの点・問合せと未決・確かめていないこと

</div>

<details class="note" markdown="1">
<summary>補足: 抜けの「提案」を手元で出すコマンド</summary>

```bash
uv run python tools/common_check.py list      # 抜けと当てはまった理由・提案の状態
uv run python tools/common_check.py propose   # 未提案の抜けを問合せの候補（種類「提案」）に書く
uv run python tools/inquiries.py merge        # リードが INQ を振る
```

</details>

#### 大規模: システム要件定義書をサブシステムごとに分ける（`/req-team --mode 分割`）

<p class="scene" markdown="1">場面: 機能要件が 60 件・画面が 30 枚を超える、開発側のチームが 2 つ以上ある、といった大規模の案件。分けなければ今までどおり 1 冊で作る。</p>

| 決めること | 目安 |
|---|---|
| 何本に分けるか | 2〜6 個。業務のまとまりで切り、1 つの業務を 2 つに割らない。業務ごとの機能・画面の数と使う人を見て決める |
| 各サブシステムの名前・範囲・持ち主 | 名前は版の題になる（「システム要件定義書（受注と出荷）」）。持ち主は開発側のチームの呼び名 |
| 共通の部分の持ち主 | ログイン・メニュー・非機能要件・アーキテクチャ・技術スタック・用語は共通の部分。全体の版に載り、アーキテクトが持つ |

<div class="steps" markdown="1">

1. リードが PM と分け方を決め、`system-architect` が `architecture.yaml` に `subsystems` を書く。
2. 機能要件の業務・画面の業務と載る機能から出た割り当ての案を、PM と直して原本に書く。
3. 段 3 以降は、サブシステムごとに `fr-analyst` を立てて並べて回せる。共通の行は `system-architect`・`nfr-analyst` が持ち、サブシステムの担当は直さない。
4. 検査の H を 0 にする。

</div>

<div class="auto" markdown="1">

全体の版（DOC-R02。0 章にサブシステムの構成の図・一覧・やり取り）とサブシステム別の版（DOC-R02-SS01 …）を HTML・PowerPoint・Excel で作り、成果物一覧にも並べる。全体の版とサブシステム別の版の両方を visual-check で見る。

</div>

<div class="check" markdown="1">

- 分ける本数と、各サブシステムの名前・範囲・持ち主
- 割り当ての案

</div>

<details class="note" markdown="1">
<summary>補足: コマンドと検査の記号</summary>

- `uv run python tools/subsystems.py survey` で業務ごとの機能・画面の数と使う人を見る
- `uv run python tools/subsystems.py suggest` が案を出し、`apply` で原本に書く
- 検査の H は、割り当て漏れ H1・知らないサブシステム H2・定義の形 H3。ふだんは警告。承認の検査（`--release req`）では、H2 は高（直す）、H1・H3 は中（直すか残す理由を書く）
- `subsystems` の形は req-docs の `schemas.md`「サブシステム」。詳しい手順は `/req-team` の `references/subsystems.md`

</details>

### 人が読む成果物（`deliverables/`）

人が読む成果物は、原本の YAML（`docs/`）とは分けて `deliverables/` に出る。置き場所と形式は[成果物の形](./deliverable-specs.md)にある。

<div class="steps" markdown="1">

1. `https://{owner}.github.io/{リポジトリ}/` を開く。main の文書がトップに出る。
2. 開いている PR の文書は `pr/{番号}/` のプレビューで読む（「まだ承認していない」の帯つき。PR の画面では HTML は描画されない）。
3. 直したい所は[文書の壁打ち](#s-文書の壁打ち-doc-talk)で直す。

</div>

<div class="auto" markdown="1">

チームは原本の YAML から文書を作り、最後に見た目を確かめ、原本と一緒にコミットする。

</div>

<div class="check" markdown="1">

- 顧客の情報を Pages に出してよいか、先に決める（`/new-project` の Q5）。非公開のリポジトリでも、Pages のサイトは公開になることがある（GitHub のプランによる）

</div>

<details class="note" markdown="1">
<summary>補足: 手元で作り直す・見た目を確かめるコマンド</summary>

```bash 案件のリポジトリ
uv run python tools/render.py            # deliverables/ に書く（HTML・PowerPoint・Excel・公的な様式。入口はこの 1 本）
uv run python tools/render.py --check    # 生成物が無い・古い・記載事項の網羅に残りがある、ならエラー
```

```bash 案件のリポジトリ
uv run python tools/visual_check.py             # deliverables/ を撮って崩れを見る（画像は .claude/state/visual/）
uv run python tools/visual_check.py --changed-from main   # main から変わった文書だけ（PR の CI と同じ絞り方）
```

`docs/documents.yaml` の様式どおりに出る。どの YAML がどの文書の何章になるかは、各 YAML の先頭の `meta.renders_to` に書いてある。1 つの YAML が複数の文書の元になってよい。

</details>

<details class="note" markdown="1">
<summary>補足: PR の CI が見る範囲</summary>

PR の CI（workflow `visual-check`）は、変わった `deliverables/` の文書だけを見る。見る側の道具（`visual_check`・文の改行・レイアウト・`render`・図）・`templates/`・workflow そのものが変わった PR は全部を見る。全部を見たいときは Actions から `visual-check` を手で起動する。形式の組（xlsx・pptx と docx・html）ごとの job に分け、件数の多い xlsx はさらに 2 つに分けて同時に回し、結果は `visual-check` の job が 1 つにまとめて PR に書く。上限は組ごとに 60 分。最後まで回らなかった組は、書き込みのその組の所に「打ち切り」と出る。

</details>

<details class="note" markdown="1">
<summary>補足: 画像にする道具（Office・LibreOffice）</summary>

`visual_check` の既定は LibreOffice である。手元の Windows に Office（PowerPoint・Word・Excel）があるときは、`--engine office` を指定すれば本物の Office で画像にできる（WSL から PowerShell の COM で動かす。`uv run python tools/office_export.py --check` で使えるかが分かる）。LibreOffice では出ない崩れ（PowerPoint の線のずれ・表の行の高さ）がある。本物の Office はオーナーの指定があるときだけ使う（`--engine libreoffice|office|auto`）。CI には Office が無い。

LibreOffice は sudo が使えれば `sudo apt-get install -y libreoffice-writer libreoffice-calc libreoffice-impress`。使えなければ、公式の deb をホームの下に展開して `soffice` を PATH に通す。

```bash 手元（sudo なし）
curl -LO https://download.documentfoundation.org/libreoffice/stable/{版}/deb/x86_64/LibreOffice_{版}_Linux_x86-64_deb.tar.gz
tar xzf LibreOffice_{版}_Linux_x86-64_deb.tar.gz
mkdir -p ~/.local/opt/libreoffice ~/.local/bin
for f in LibreOffice_*_deb/DEBS/*.deb; do dpkg -x "$f" ~/.local/opt/libreoffice; done
ln -sf ~/.local/opt/libreoffice/opt/libreoffice*/program/soffice ~/.local/bin/soffice
soffice --headless --version
```

</details>

#### 客先のレビュー指摘を取り込む

<p class="scene" markdown="1">場面: 客先がレビュー指摘表（DOC-P15。Excel の台帳）に指摘を書いた。台帳の欄は[成果物の形](./deliverable-specs.md#s-レビュー指摘表-DOC-P15-の-Excel-の台帳)。</p>

<div class="steps" markdown="1">

1. 雛形（文書ごとのフォルダの `_レビュー/雛形/`）を共有の場に置き、客先と回す。
2. 共有の場から落とした台帳を `deliverables/_incoming/review/` に置く。
3. `/doc-import` を打つ。
4. 確認の一覧と、対応が要る指摘の一覧を確かめる。
5. 指摘は状態を完了か対応しない（客先が合意したもの）にして閉じる。完了の条件（残り 0 件・重要度「高」の再レビュー・要望と確認の依頼の起票・横展開の直し）を満たしたら、客先が上の欄の完了日を入れる。
6. レビューした発注元の人と、指摘に対応した開発側の人は、「指摘」のシートの上の欄に名前を書き、その左にかけた工数（時間）を書く。発注元は対象の版・レビュー日・結論も書く。指摘が 0 件でも書く。2 回目以降のレビューは同じ 1 枚に続ける。
7. 工数の合計（所属ごと・人ごと）と 1 時間あたりの指摘の数は、台帳の「集計」のシートと全シート集計に出る。名前の無い工数があると取り込まない。

</div>

<div class="auto" markdown="1">

台帳・行・欄を示した確認の一覧を出し、集計・WBS の案・対応が要る指摘の一覧を作る。適用すると、最新の台帳をその文書のフォルダの `_レビュー/` に入れ、全シート集計を作り直す。

</div>

<div class="check" markdown="1">

- 確認の一覧の「前の形」の知らせ
- WBS の案（章ごとの行に分かれているときは案だけ出る）

</div>

<details class="note" markdown="1">
<summary>補足: Skill の中で回すコマンド</summary>

```bash 案件のリポジトリ
uv run python tools/review_sheet.py check          # 台帳・行・欄を示した確認の一覧
uv run python tools/review_sheet.py import         # 集計・WBS の案・対応が要る指摘の一覧
uv run python tools/review_sheet.py import --apply
```

</details>

#### WBS の行を作る・前後関係を直す

<p class="scene" markdown="1">場面: 要件の承認の後と、設計の終わり。WBS の列と段は[成果物の形](./deliverable-specs.md#s-WBS-DOC-P02-の-Excel)。</p>

<div class="steps" markdown="1">

1. 想定の画面と機能要件から、設計以降の仮の行を作る。
2. 設計の終わりに、設計の原本の行で仮の行を置き換える。
3. 差を見てから書き込む。既存の行は消えない。
4. 前後関係の破れと直す案を見て、書き込む。
5. 仮の行に日付と担当を割り振る。

</div>

<div class="check" markdown="1">

- 人が日付を書いた行を動かす案（自動では書かない）
- 「計画がフェーズに入りきらない」のエラー。フェーズの期間・作業の量・前後関係は人が決める

</div>

<details class="note" markdown="1">
<summary>補足: コマンド</summary>

```bash 案件のリポジトリ
uv run python tools/wbs_plan.py from-catalog        # 目録の文書から起こす行の差を見る（--write で書く）
uv run python tools/wbs_plan.py from-requirements   # 仮の行の差を見る（--write で書く）
uv run python tools/wbs_plan.py from-design         # 設計の原本の行の差を見る（--write で書く）
uv run python tools/wbs_plan.py deps                # 前後関係の破れと直す案（--write で書く）
```

人の日付の行も書くときは `--move-human` を付ける。

</details>

### 要件定義が一通りできたかの確かめ（と、任意の要件の承認）

要件のタグ（`req/vN`）は設計の前提にしない。設計チームは入口で、要件定義が一通りできているかだけを確かめる。

<div class="steps" markdown="1">

1. PM がドラフトの PR を読む。問合せ一覧（`deliverables/10-PJ管理/DOC-P11_問合せ一覧/` の Excel）を顧客に出し、用語の候補を確定する。
2. 設計に入れるかを確かめる。目録の要件定義の文書の原本がそろい、中身が空でなく、検査のエラーが 0 件であること。通ったら PR をマージする。
3. 足りないまま設計に入りたいときは、オーナーが「足りないまま進めて」と言う。
4. 任意: 客先の承認を残すときは、`docs/00-project/revisions.yaml` に `summary`（その版で何を変えたか）と `approved_by`（承認者）を書く。手元で `spec_check.py --release req` のエラーを 0 件にし（高は直す。中は直すか[残す理由](./runbook.md#s-設計を承認して-仕様書を凍結する)を書く）、`--record-gate req/vN` でゲートの記録を足して `main` に入れてから、Actions の `req-release` を版の番号を入れて実行する。
5. 承認の後に直すときは、`revisions.yaml` に次の版（例 `req/v2`）の行を足し、改訂の種別 `kind`（`内容` / `誤字・体裁`。開発側の PM が決める）・理由 `reason`・承認者 `approved_by` を書く。内容の改訂は発注元の承認を取り直す。誤字・体裁だけの直しは開発側の PM が承認し、直した箇所を発注元に知らせる（発注元が内容の改訂だと申し出たら内容の改訂にする）。承認してから `req-release` で版の番号を打つ。

</div>

<div class="auto" markdown="1">

答えの出ていない問合せは一覧に出るだけで止めない。足りないまま進むときは、足りないものと進めると言った人を実行の記録に残す。`req-release` は検査（`--release req`）が通ればタグ `req/v1` を打つ。`revisions.yaml` の内容は全部の成果物の改版履歴になる。

</div>

<details class="note" markdown="1">
<summary>補足: コマンド</summary>

```bash 案件のリポジトリ
uv run python tools/spec_check.py --ready design  # 設計に入れるか（足りなければ終了コード 1 と足りないもの）
uv run python tools/spec_check.py --release req   # 任意: 要件のタグを打てるかを手元で見る
uv run python tools/spec_check.py --release req --record-gate req/v1   # 任意: 通ったらゲートの記録を足す
gh workflow run req-release -f version=1          # 任意: 承認の記録（タグは workflow だけが打つ）
gh run list --workflow req-release --limit 1      # 結果を見る
```

</details>

### 2 回目以降（改訂）

改訂の入口（`/pj --mode 改訂`）と影響の範囲（`impact.py`）は、[設計チームの頁](./guide-design.md)の「2 回目以降（改訂）」にまとめてある。

### 文書の壁打ち（`/doc-talk`）

<p class="scene" markdown="1">場面: 成果物（HTML・Word・Excel・PowerPoint）を見ながら「ここをこう直したい」と話して直す。</p>

<div class="steps" markdown="1">

1. `/doc-talk DOC-R01` を打つ（`/pj` の入口で「壁打ち」を選んでもよい）。
2. 直したい所を 1 件ずつ話す。
3. 前と後の画像を見て OK を出す。同じ箇所で 3 回往復したら、案を 2〜3 個の画像で並べて選ぶ。
4. 区切りでドラフトの PR に積まれるので、読む。

</div>

<div class="auto" markdown="1">

チームは編成しない（既定の上限は 60 分）。1 件ごとに作り直し、前と後の画像を見せる。PR の本文に、直した指摘・決定・問合せの候補・汎用版への要望・Pages のプレビューの URL を書く。

| 指摘の種類 | AI が直す場所 |
|---|---|
| 中身（何が正しいか） | 原本の YAML。人が決めたことは決定の記録（DC）に残す。迷っていること・発注元に聞くことは問合せの候補にする |
| 見せ方（図・表の体裁） | 目録 `docs/documents.yaml` の `figures`・`layout`、`docs/templates/templates.yaml`、`docs/lists.yaml` |
| 図の元が足りない（分岐が無い・箱の文字が長い） | 原本の YAML（業務の流れ `flow`・短い名前 `label`・AR の `kind`） |
| 生成器・様式の不具合（線が崩れる等） | **案件では直さない**（同期で消える）。`docs/00-project/harness-feedback.yaml` に汎用版への要望（HF）として残す |

</div>

<details class="note" markdown="1">
<summary>補足: 汎用版の担当が要望を集めるコマンド</summary>

汎用版の担当は、案件から要望を集めて汎用版を直し、`/sync-projects` で戻す。

```bash 汎用版のリポジトリ
uv run python bin/collect_feedback.py           # 未対応の要望を案件ごとに並べる
uv run python bin/collect_feedback.py --all --json
```

</details>

### 手で直した文書・議事録・問合せの回答の取り込み（`/doc-import`）

人が直接直した文書は、そのままでは次の作り直しで消える（生成物は原本の YAML から毎回作り直すため）。`/doc-import` で直しを原本の YAML に戻してから、全文書を作り直す。同じ項目を使う他の文書にも直しが出る。

人が置くものは全部 `deliverables/_incoming/` の下に揃える。`/doc-import` がフォルダの種類で振り分ける。要件定義の PR がマージされた後でも、置けば取り込める。

| 置き場所（`deliverables/_incoming/` の下） | 置くもの |
|---|---|
| 直下 | 手で直した文書（PowerPoint・Excel・HTML・Word） |
| `minutes/` | 議事録（.md・.txt・.docx・.pdf） |
| `inquiries/` | 客先が回答を書いて返した問合せ一覧の Excel |
| `review/` | [レビュー指摘表](#s-客先のレビュー指摘を取り込む) |
| `wbs/` | 日付・状況・行を直した WBS の Excel（1 つだけ。[取り込み方](./guide-pj.md#s-WBS-の初版の案-Excel-の取り込み-人ごとの見積)） |

#### 手で直した文書を取り込む

<div class="steps" markdown="1">

1. 直した文書を `deliverables/_incoming/` に置く（生成したときの名前のまま。例 `DOC-R02_システム要件定義書.pptx`）。
2. `/doc-import` を打つ。
3. 取り込みの案（文書の場所 → 原本の項目 → 前と後）を確かめて承認する。候補が複数の差は選ぶ。
4. ドラフトの PR を読む。

</div>

<div class="auto" markdown="1">

原本の YAML に書き戻し、全文書を作り直し、`spec_check`・`render --check`・`visual_check` を回す。置いた文書と案は `deliverables/_incoming/done/{日時}/` に移し、ドラフトの PR を出す。

</div>

| 差の種類 | 扱い |
|---|---|
| 取り込める差 | 直した文字を持つ原本の項目が 1 つに決まった。書き戻す |
| 候補が複数・食い違い | 同じ文字の項目が複数ある（名前と短い名前が同じ等）・同じ項目を 2 か所で違う値に直した。人が選ぶ |
| 取り込めない差 | 行・図形・枚を足した・消した、生成器が数えた数、複数の項目にまたがる直し、図の中の文字。原本の YAML を直すか `/doc-talk` で直す |

<details class="note" markdown="1">
<summary>補足: コマンドと、書き戻しの仕組み</summary>

```bash 案件のリポジトリ（Skill の中で回すもの）
uv run python tools/doc_import.py --init        # 置き場所と説明（README）を作る
uv run python tools/doc_import.py               # 取り込みの案を out/doc-import/plan.md・plan.json に出す（原本は変えない）
uv run python tools/doc_import.py --apply       # 取り込める差を書き戻し、作り直し、done/ に移す
uv run python tools/doc_import.py --apply --plan out/doc-import/plan.json   # 候補を choose で選んだ案で書き戻す
```

- どの項目に戻すかは、文字の一致に、同じ行・図形の ID と名前・表の列の見出し・その文書の元の YAML かを重ねて決める（生成器は「どの項目から作ったか」を記録していない）
- 人の呼び名・文の中の名前は、元の項目（役割・短い名前）に戻す。ID は書き換えない
- 書き戻しは値の文字の範囲だけを置き換える（コメント・並び・書き方は残る）
- 誰が直したかは原本には書かず、`done/{日時}/plan.md`（文書のプロパティの最終更新者か `--by`）と PR の本文に残す
- `_incoming/` は名前が `_` で始まるので Pages に出ない。render.py・visual_check も生成物として扱わない

</details>

#### 議事録と問合せの回答を取り込む

<div class="steps" markdown="1">

1. 議事録は `minutes/`、回答の入った問合せ一覧の Excel は `inquiries/` に置く。
2. `/doc-import` を打つ。
3. 案を確かめる。当てられない回答は問合せの番号を指定する。
4. 新しい PR を読む。

</div>

<div class="auto" markdown="1">

案を作る（問合せの回答・影響の候補・確かめた（変えない）・新しい問合せの候補・決まったこと・宿題・入力の整理・知らせ）。承認の後は、問合せ一覧の回答・決定の記録・課題管理簿・入力の整理・候補だけを書く。狙った値以外が変わっていないかを確かめる。作り直しの前後を比べ、変わった生成物が「書いた原本を使う文書」だけか（理由の無い変化 0 件）を確かめる。置いたものと案は `done/{日時}/{種類}/` に移す。

</div>

<div class="check" markdown="1">

- 影響の候補（根拠あり。書き換えない）。要件をどう直すかは人が決める
- 知らせ（客先が足した列や行。足した行は問合せの候補になる）
- PR の本文の件数・変わった問合せ・案のまま残したもの

</div>

<details class="note" markdown="1">
<summary>補足: コマンドと、議事録の書き方</summary>

```bash 案件のリポジトリ（Skill の中で回すもの）
uv run python tools/intake.py --init            # 置き場所（minutes/・inquiries/）と説明（README）を作る
uv run python tools/intake.py                   # 取り込みの案を out/intake/plan.md・plan.json に出す（原本は変えない）
uv run python tools/intake.py --apply --plan out/intake/plan.json   # 人が確かめた案で書き、作り直し、done/ に移す
```

- 案の前に `render.py --check` で、前の生成物が原本と合っていることを確かめる
- 問合せの回答は INQ 番号で対応づける（回答・回答日・回答者・どこから）。plan.json の status を ok / skip、当てられない回答は inq に INQ 番号を入れる。候補は merge で INQ になる
- 影響の候補は、問合せの止まるもの・問合せを指す行・文が名指しした行。参照しているだけ・名前が出るだけの行は「確かめた（変えない）」
- 議事録は「日時: 」の行と「確認事項」「要望」「決定事項」「宿題」の見出しで分ける。見出しの無い発言は、問合せの番号か問いの名前（「…」）があれば回答として扱い、無ければ取り込まない
- 問合せ一覧の Excel には回答・回答日・回答者の列がある

</details>

## チームの構成図

担当は 4 つの段で原本を書き、段 5 で図を足す。道具の検査と別の AI のレビューを通ると、PR が出る。人は PR を読み、問合せを客先に出す。

<p class="fig"><a href="./img/team-req.svg"><img src="./img/team-req.svg" alt="要件定義チームが、RFP などの入力から段ごとに原本を書き、検査とレビューを通して PR を出す流れの図" style="width:100%;height:auto"></a></p>

図をクリックすると原寸で開く。

## 入口のコマンド

| コマンド | いつ | 備考 |
|---|---|---|
| `/pj --until req` | 初回 | 要件定義まで回す。ふだんは `/pj` の Q&A で選ぶ |
| `/req-team` | 直接起動 | 要件定義書一式を作る・直す。大規模は `--mode 分割` |
| `/doc-talk` | 壁打ち | 成果物を見ながら話して直す |
| `/doc-import` | 取り込み | 手で直した文書・議事録・問合せの回答を原本に戻す |
| `spec_check.py --ready design` | 確かめ | 設計に入れるか |

## 段と担当

| 段 | 担当 | 出すもの（`docs/01-requirements/`） |
|---|---|---|
| 1 何を作るか | `req-elicitor`・`stakeholder-analyst`・`scope-analyst` | `00-input/`（RFP 項目・入力の整理）・`01-requests/`（要望・スコープと未決）・`shared/`（用語の候補・問合せ） |
| 2 業務要件 | `biz-analyst`・`stakeholder-analyst`・`scope-analyst`・`doc-visualizer` | `02-business/`（業務要件・業務フロー・ステークホルダー） |
| 3 システム要件 | `fr-analyst`・`nfr-analyst`・`system-architect`・`data-architect` | `03-system/`（機能要件・非機能要件・アーキテクチャ全体図・技術スタックの案・**データモデル（概念）**〈`data-model.yaml` → DOC-R04。data-architect は機能要件が書けてから〉） |
| 4 計画 | `pm-planner`・`risk-manager`・`estimator`・`test-planner`・`migration-planner`・`infra-planner` | `04-plan/`（PJ 計画・課題とリスク・見積もり・全体テスト計画と総合テストの観点・移行計画・**インフラ方針**〈`infra-policy.yaml` → インフラ方針書 DOC-I01〉） |
| 5 図解 | `doc-visualizer` | 章ごとの図とキャプション・生成した文書 |
| レビュー | `req-reviewer`（観点ごとに採点。0.85 以上で合格） | 点と指摘。不合格なら 1 回だけ直して採点し直す |

書いてよい場所・止める操作などの守り（hooks）は、どのチームも同じである（[hooks の一覧](./guide-ops.md#s-hooks-の一覧)）。

## 作る成果物

人が読む成果物は `deliverables/` に出る（形は[成果物の形](./deliverable-specs.md)、書き方は[書き方の決まり](./rules.md)）。要件定義チームが作るのは次の文書である。

| ID | 名前 |
|---|---|
| `DOC-X02`・`DOC-X03` | 用語集・RFP 対応表 |
| `DOC-R01` | 業務要件定義書 |
| `DOC-R02` | システム要件定義書（大規模ではサブシステム別の版 `DOC-R02-SS01` … も） |
| `DOC-R04` | データモデル（概念） |
| `DOC-R11-IPA` | 非機能要求グレード 活用シート |
| `DOC-R12`・`DOC-R13` | ステークホルダー一覧・会議体一覧 |
| `DOC-P01`・`DOC-P02`・`DOC-P11`〜`DOC-P14` | PJ 計画書・WBS・問合せ一覧・課題管理簿・リスク管理簿・決定の記録（段 4 とふだんの運用で出る） |
| `DOC-P03` | 移行計画書 |
| `DOC-T01`・`DOC-T02` | 全体テスト計画書・総合テストの観点表 |
| `DOC-I01` | インフラ方針書 |

## 見本

見本は、試しの案件（架空の医療機器の卸の販売管理。公開リポジトリ）の成果物である。HTML は[試しの案件のサイト](https://sas-sasao.github.io/growthnow-trial-app/)、ほかは GitHub のファイル画面で開く。

| ID | 名前 | 見本 |
|---|---|---|
| `DOC-X02` | 用語集 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/00-%E5%85%B1%E9%80%9A/DOC-X02_%E7%94%A8%E8%AA%9E%E9%9B%86/DOC-X02_%E7%94%A8%E8%AA%9E%E9%9B%86.html) |
| `DOC-X03` | RFP 対応表 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/00-%E5%85%B1%E9%80%9A/DOC-X03_RFP%E5%AF%BE%E5%BF%9C%E8%A1%A8/DOC-X03_RFP%E5%AF%BE%E5%BF%9C%E8%A1%A8.html) |
| `DOC-R01` | 業務要件定義書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/20-%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9/DOC-R01_%E6%A5%AD%E5%8B%99%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9%E6%9B%B8/DOC-R01_%E6%A5%AD%E5%8B%99%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/20-%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9/DOC-R01_%E6%A5%AD%E5%8B%99%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9%E6%9B%B8/DOC-R01_%E6%A5%AD%E5%8B%99%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9%E6%9B%B8.pptx)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/20-%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9/DOC-R01_%E6%A5%AD%E5%8B%99%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9%E6%9B%B8/DOC-R01_%E6%A5%AD%E5%8B%99%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9%E6%9B%B8.xlsx) |
| `DOC-R02` | システム要件定義書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/20-%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9/DOC-R02_%E3%82%B7%E3%82%B9%E3%83%86%E3%83%A0%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9%E6%9B%B8/DOC-R02_%E3%82%B7%E3%82%B9%E3%83%86%E3%83%A0%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/20-%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9/DOC-R02_%E3%82%B7%E3%82%B9%E3%83%86%E3%83%A0%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9%E6%9B%B8/DOC-R02_%E3%82%B7%E3%82%B9%E3%83%86%E3%83%A0%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9%E6%9B%B8.pptx)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/20-%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9/DOC-R02_%E3%82%B7%E3%82%B9%E3%83%86%E3%83%A0%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9%E6%9B%B8/DOC-R02_%E3%82%B7%E3%82%B9%E3%83%86%E3%83%A0%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9%E6%9B%B8.xlsx) |
| `DOC-R04` | データモデル（概念） | [HTML](https://sas-sasao.github.io/growthnow-trial-app/20-%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9/DOC-R04_%E3%83%87%E3%83%BC%E3%82%BF%E3%83%A2%E3%83%87%E3%83%AB_%E6%A6%82%E5%BF%B5/DOC-R04_%E3%83%87%E3%83%BC%E3%82%BF%E3%83%A2%E3%83%87%E3%83%AB_%E6%A6%82%E5%BF%B5.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/20-%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9/DOC-R04_%E3%83%87%E3%83%BC%E3%82%BF%E3%83%A2%E3%83%87%E3%83%AB_%E6%A6%82%E5%BF%B5/DOC-R04_%E3%83%87%E3%83%BC%E3%82%BF%E3%83%A2%E3%83%87%E3%83%AB_%E6%A6%82%E5%BF%B5.xlsx) |
| `DOC-R11-IPA` | 非機能要求グレード 活用シート | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/20-%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9/DOC-R11-IPA_%E9%9D%9E%E6%A9%9F%E8%83%BD%E8%A6%81%E6%B1%82%E3%82%B0%E3%83%AC%E3%83%BC%E3%83%89%E6%B4%BB%E7%94%A8%E3%82%B7%E3%83%BC%E3%83%88/DOC-R11-IPA_%E9%9D%9E%E6%A9%9F%E8%83%BD%E8%A6%81%E6%B1%82%E3%82%B0%E3%83%AC%E3%83%BC%E3%83%89%E6%B4%BB%E7%94%A8%E3%82%B7%E3%83%BC%E3%83%88.xlsx) |
| `DOC-R12` | ステークホルダー一覧 | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/20-%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9/DOC-R12_%E3%82%B9%E3%83%86%E3%83%BC%E3%82%AF%E3%83%9B%E3%83%AB%E3%83%80%E3%83%BC%E4%B8%80%E8%A6%A7/DOC-R12_%E3%82%B9%E3%83%86%E3%83%BC%E3%82%AF%E3%83%9B%E3%83%AB%E3%83%80%E3%83%BC%E4%B8%80%E8%A6%A7.xlsx) |
| `DOC-R13` | 会議体一覧 | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/20-%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9/DOC-R13_%E4%BC%9A%E8%AD%B0%E4%BD%93%E4%B8%80%E8%A6%A7/DOC-R13_%E4%BC%9A%E8%AD%B0%E4%BD%93%E4%B8%80%E8%A6%A7.xlsx) |
| `DOC-P11` | 問合せ一覧 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/10-PJ%E7%AE%A1%E7%90%86/DOC-P11_%E5%95%8F%E5%90%88%E3%81%9B%E4%B8%80%E8%A6%A7/DOC-P11_%E5%95%8F%E5%90%88%E3%81%9B%E4%B8%80%E8%A6%A7.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/10-PJ%E7%AE%A1%E7%90%86/DOC-P11_%E5%95%8F%E5%90%88%E3%81%9B%E4%B8%80%E8%A6%A7/DOC-P11_%E5%95%8F%E5%90%88%E3%81%9B%E4%B8%80%E8%A6%A7.xlsx) |
| `DOC-P03` | 移行計画書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/60-%E7%A7%BB%E8%A1%8C/DOC-P03_%E7%A7%BB%E8%A1%8C%E8%A8%88%E7%94%BB%E6%9B%B8/DOC-P03_%E7%A7%BB%E8%A1%8C%E8%A8%88%E7%94%BB%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/60-%E7%A7%BB%E8%A1%8C/DOC-P03_%E7%A7%BB%E8%A1%8C%E8%A8%88%E7%94%BB%E6%9B%B8/DOC-P03_%E7%A7%BB%E8%A1%8C%E8%A8%88%E7%94%BB%E6%9B%B8.pptx) |
| `DOC-T01` | 全体テスト計画書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/40-%E3%83%86%E3%82%B9%E3%83%88/40-%E3%83%86%E3%82%B9%E3%83%88%E8%A8%88%E7%94%BB/DOC-T01_%E5%85%A8%E4%BD%93%E3%83%86%E3%82%B9%E3%83%88%E8%A8%88%E7%94%BB%E6%9B%B8/DOC-T01_%E5%85%A8%E4%BD%93%E3%83%86%E3%82%B9%E3%83%88%E8%A8%88%E7%94%BB%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/40-%E3%83%86%E3%82%B9%E3%83%88/40-%E3%83%86%E3%82%B9%E3%83%88%E8%A8%88%E7%94%BB/DOC-T01_%E5%85%A8%E4%BD%93%E3%83%86%E3%82%B9%E3%83%88%E8%A8%88%E7%94%BB%E6%9B%B8/DOC-T01_%E5%85%A8%E4%BD%93%E3%83%86%E3%82%B9%E3%83%88%E8%A8%88%E7%94%BB%E6%9B%B8.pptx) |
| `DOC-T02` | 総合テスト観点表 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/40-%E3%83%86%E3%82%B9%E3%83%88/44-%E7%B7%8F%E5%90%88%E3%83%86%E3%82%B9%E3%83%88/DOC-T02_%E7%B7%8F%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E8%A6%B3%E7%82%B9%E8%A1%A8/DOC-T02_%E7%B7%8F%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E8%A6%B3%E7%82%B9%E8%A1%A8.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/40-%E3%83%86%E3%82%B9%E3%83%88/44-%E7%B7%8F%E5%90%88%E3%83%86%E3%82%B9%E3%83%88/DOC-T02_%E7%B7%8F%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E8%A6%B3%E7%82%B9%E8%A1%A8/DOC-T02_%E7%B7%8F%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E8%A6%B3%E7%82%B9%E8%A1%A8.xlsx) |
| `DOC-I01` | インフラ方針書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/20-%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9/DOC-I01_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E6%96%B9%E9%87%9D%E6%9B%B8/DOC-I01_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E6%96%B9%E9%87%9D%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/20-%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9/DOC-I01_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E6%96%B9%E9%87%9D%E6%9B%B8/DOC-I01_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E6%96%B9%E9%87%9D%E6%9B%B8.pptx) |

## 確かめていないこと

- Mac の手元で Office を使った画像化（`tools/office_export.py` は Windows の Office を WSL から動かす形だけ。Mac では LibreOffice で描く）
- 本物の Word・Excel の画像化は、試しの Word 1 つ・Excel 1 つでだけ確かめた
- workflow `visual-check` が時間切れになったときの「打ち切り」の書き込み（組に分けて回す形は、試しの案件の CI で動いている）
- 技術のアイコン（AWS Architecture Icons・Simple Icons）の使用条件を、配る形（汎用版から案件へ写す）に当てはめてよいか
- 文書の様式（`docs/documents.yaml`）と IPA などの原典との照合
- 状態遷移図・想定の画面一覧・縦の全体業務フローは、試しの案件と見本でしか描いていない
- V 字・移行の全体像・切り替えのタイムラインなどの図を、本物の PowerPoint で見ること（LibreOffice と Chromium では見た）
- テストの記載事項の一覧と、共通フレーム 2013・ISO/IEC/IEEE 29119-3 との照合

<details class="history" markdown="1">
<summary>経緯（いつ、誰の指摘で決めたか）</summary>

- この頁は、旧 実行手順書から分割した（2026-12-21）
- 要件のタグを設計の前提にしない: 2026-12-21 オーナー決定。基本設計を作ってみて要件に戻ることもあるため
- 議事録と問合せの回答を `/doc-import` から取り込む: 2026-12-20
- CI の上限を 60 分にした: 2026-12-21 試しの案件の設計の PR で、文書 279 を全部撮ると 29 分かかり、30 分の上限で cancelled になったため

</details>
