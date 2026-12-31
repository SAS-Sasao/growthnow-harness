# 要件定義チーム

<p class="lead">RFP・議事録・問合せの回答から、要件定義書の一式を作るチームである。設計チームは、ここで作った原本をそのまま読む。</p>

- **中身は 1 か所に書く**: 中身は原本（`docs/` の YAML）に書く。人が読む文書は、道具が原本から作る。
- **手で直したら戻す**: 直した文書は `/doc-import` で原本に戻す。戻さないと、次に作り直したときに消える。
- **答え待ちがあっても進む**: 答えの出ていない問合せは、一覧に残して進む。文書がそろわなければ、設計は始まらない。

## 場面から探す

| 今の場面 | 打つ物 | 終わると |
|---|---|---|
| [RFP などの入力がそろった](./runbook.md#s-要件定義を回して-PR-を承認する)（実行手順書） | `/pj` | 要件定義書の一式ができる |
| [問合せの回答・議事録が届いた](./runbook.md#s-客先の回答-議事録を反映する)（実行手順書） | `/doc-import` | 回答が記録され、直す所の候補が出る |
| [設計に入れるかを確かめる](#s-要件定義が一通りできたかの確かめ-と-任意の要件の承認) | `uv run python tools/spec_check.py --ready design` | 足りない物が分かる |
| [文書を読む・手元で作り直す](#s-人が読む成果物-deliverables) | 案件のサイトを開く | 最新の文書と、PR の文書を読める |
| [文書を話しながら直す](#s-文書の壁打ち-doc-talk) | `/doc-talk DOC-R01` | 直した文書の PR が出る |
| [客先がレビュー指摘表を返してきた](#s-客先のレビュー指摘を取り込む) | `/doc-import` | 対応の要る指摘の一覧ができる |
| [人が文書を直に直した](#s-手で直した文書-議事録-問合せの回答の取り込み-doc-import) | `/doc-import` | 直しが原本に戻る |
| [案件が大きく、1 冊では読みにくい](#s-大規模-システム要件定義書をサブシステムごとに分ける-req-team-mode-分割) | `/req-team --mode 分割` | サブシステムごとの版ができる |
| [WBS に、設計から後の行が要る](#s-WBS-の行を作る-前後関係を直す) | 「進めて」 | 仮の行ができ、設計が始まる |

<span id="s-このチームでできること"></span><span id="s-担当者の早見表"></span><span id="s-入口のコマンド"></span>`/` で始まる物と「進めて」は Claude Code に、`uv run` で始まる物はターミナルに打つ。どちらも案件のリポジトリで打つ。

## チームの構成図

担当は 4 つの段で原本を書き、段 5 で図を足す。道具の検査と別の AI のレビューを通ると、PR が出る。人は PR を読み、問合せを客先に出す。

<p class="fig"><a href="./img/team-req.svg"><img src="./img/team-req.svg" alt="要件定義チームが、RFP などの入力から段ごとに原本を書き、検査とレビューを通して PR を出す流れの図" style="width:100%;height:auto"></a></p>

図をクリックすると原寸で開く。

## 人が決めること

<span id="s-PM-が見る要点"></span>

| 決めること | いつ | 気をつけること |
|---|---|---|
| 問合せを客先に出すか | 要件定義の PR を読んだ後 | 一覧は Excel で出る（`DOC-P11`） |
| 用語 | 同じ | 候補を確定する |
| 文書を Pages に出してよいか | 案件を作るとき | 非公開のリポジトリでも、サイトは公開になることがある |
| サブシステムの分け方 | 大規模の案件だけ | 業務のまとまりで切る |
| 足りないまま設計に入るか | 設計の前 | オーナーが決める |
| 客先の承認を記録するか | 任意 | 設計は、この記録を待たない |

## 段と担当

<span id="s-要件定義-初回"></span>

| 段 | 担当 | 作る物 | 置く所（`docs/01-requirements/`） |
|---|---|---|---|
| 1 何を作るか | `req-elicitor`・`stakeholder-analyst`・`scope-analyst` | RFP の項目・要望・範囲・用語の候補・問合せ | `00-input/`・`01-requests/`・`shared/` |
| 2 業務要件 | `biz-analyst`・`stakeholder-analyst`・`scope-analyst`・`doc-visualizer` | 業務要件・業務フロー・関係者 | `02-business/` |
| 3 システム要件 | `fr-analyst`・`nfr-analyst`・`system-architect` → `data-architect` | 機能要件・非機能要件・全体図・使う技術の案。機能要件の後に、データモデル（概念） | `03-system/` |
| 4 計画 | `pm-planner`・`risk-manager`・`estimator`・`test-planner`・`migration-planner`・`infra-planner` | PJ 計画・リスク・見積・テスト計画・移行計画・インフラ方針 | `04-plan/` |
| 5 図解 | `doc-visualizer` | 章ごとの図と、人が読む文書 | `deliverables/` |
| レビュー | `req-reviewer` | 観点ごとの点と指摘 | PR の本文 |

書いてよい場所と止められる操作は、どのチームも同じである（[hooks の一覧](./guide-ops.md#s-hooks-の一覧)）。

<details class="note" markdown="1">
<summary>補足: 段 3 で出る「提案」</summary>

アプリとして要る機能（ログインや操作の記録など）が要件に無いと、問合せ一覧に「提案」として出る。出し方の決まりは[成果物の形](./deliverable-specs.md#s-アプリとして要る機能の抜けの-提案)にある。

```bash 案件のリポジトリ
uv run python tools/common_check.py list      # 抜けと、当てはまった理由
uv run python tools/common_check.py propose   # 抜けを、問合せの候補に書く
uv run python tools/inquiries.py merge        # 候補に、問合せの番号を振る
```

原本や台帳に書いたら、[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる)。

</details>

## 検査

| 何を確かめるか | 道具・担当 | 通る条件 |
|---|---|---|
| 設計に入れるか | `spec_check.py --ready design` | 要件定義の文書の原本がそろい、中身があり、エラーが 0 件 |
| 文書が原本と合うか | `render.py --check` | 無い文書・古い文書・抜けた記載事項が 0 件 |
| 文書の見た目 | `visual_check.py` | はみ出し・重なりが無い |
| 要件の中身 | `req-reviewer` | 観点ごとに 0.85 以上。届かなければ 1 回だけ直して、採点し直す |
| サブシステムの割り当て | `spec_check.py`（記号 H） | 割り当て漏れ（H1）・知らない名前（H2）・定義の形の誤り（H3）が 0 件 |

## 手順

### 要件定義が一通りできたかの確かめ（と、任意の要件の承認）

<p class="scene" markdown="1">場面: 要件定義の PR を読み、設計に進みたい。まだマージしていない。</p>

**1. 要件定義の PR のブランチで、設計に入れるかを確かめる**

```bash 案件のリポジトリ（要件定義の PR のブランチ）
uv run python tools/spec_check.py --ready design
```

起きること: 足りない物が出る。無ければ、設計に入れる。答えの出ていない問合せは、止める理由にならない。

**2. PR をマージする**

承認のタグは要らない。

| 困ったとき | すること |
|---|---|
| 作ったはずの文書が、足りないと出る | `main` で打っている。マージの前は、PR のブランチで打つ |
| 足りない物があるまま進めたい | オーナーが「足りないまま進めて」と言う。足りない物と、進めると言った人が記録に残る |
| 客先の承認を残したい | [実行手順書](./runbook.md#s-要件定義を回して-PR-を承認する)の補足のとおりに、タグ `req/vN` を打つ |

<details class="note" markdown="1">
<summary>補足: 承認した後に、要件を直すとき</summary>

`docs/00-project/revisions.yaml` に、次の版の行を足す。中身は、全部の文書の改版履歴になる。

| 欄 | 書く物 |
|---|---|
| `summary` | その版で変えたこと |
| `kind` | `内容` か `誤字・体裁`。開発側の PM が決める |
| `reason` | 変えた理由 |
| `approved_by` | 承認した人 |

| 種別 | 承認する人 |
|---|---|
| 内容 | 発注元の承認を取り直す |
| 誤字・体裁 | 開発側の PM が承認し、直した所を発注元に知らせる。発注元が内容の直しだと言えば、内容にする |

</details>

次へ: [設計](./runbook.md#s-設計を承認して-仕様書を凍結する)。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 人が読む成果物（`deliverables/`）

<p class="scene" markdown="1">場面: できた文書を読む。手元で作り直して、見た目を確かめる。</p>

**1. 案件のサイトを開く**

| 読む物 | 開く所 |
|---|---|
| `main` の文書 | `https://{owner}.github.io/{リポジトリ}/` |
| 開いている PR の文書 | 上の URL の後ろに `pr/{番号}/` を付ける。「まだ承認していない」の帯が付く |

PR の画面では、HTML は文書として表示されない。

**2. 直したい所があれば、話して直す**

[文書の壁打ち](#s-文書の壁打ち-doc-talk)へ進む。

<details class="note" markdown="1">
<summary>補足: 手元で作り直す・見た目を確かめる</summary>

```bash 案件のリポジトリ
uv run python tools/render.py            # 全部の文書を作り直す
uv run python tools/render.py --check    # 無い・古い文書があればエラー
uv run python tools/visual_check.py      # 画像にして崩れを見る（画像は .claude/state/visual/）
uv run python tools/visual_check.py --changed-from main   # main から変わった文書だけ
```

どの YAML がどの文書の何章になるかは、各 YAML の先頭の `meta.renders_to` に書いてある。形と様式は `docs/documents.yaml` が決める。

</details>

<details class="note" markdown="1">
<summary>補足: PR の CI が見る範囲</summary>

| PR で変わった物 | `visual-check` が見る範囲 |
|---|---|
| 文書だけ | 変わった文書だけ |
| 見る側の道具・`templates/`・workflow | 全部の文書 |

全部を見たいときは、Actions から `visual-check` を手で動かす。形式ごとの組に分けて同時に回す。上限は組ごとに 60 分である。終わらなかった組は、PR に「打ち切り」と出る。

</details>

<details class="note" markdown="1">
<summary>補足: 画像にする道具（LibreOffice と Office）</summary>

ふだんは LibreOffice で画像にする。

| 使う物 | いつ | 用意 |
|---|---|---|
| LibreOffice（既定） | いつも。CI もこれだけ | `sudo apt-get install -y libreoffice-writer libreoffice-calc libreoffice-impress` |
| Windows の Office | オーナーが指定したときだけ。線のずれや行の高さなど、LibreOffice では出ない崩れが分かる | `uv run python tools/office_export.py --check` で使えるかを見る。`visual_check.py` に `--engine office` を付ける |

`sudo` が使えなければ、公式の配布物をホームの下に置く。

```bash 手元（sudo なし）
curl -LO https://download.documentfoundation.org/libreoffice/stable/{版}/deb/x86_64/LibreOffice_{版}_Linux_x86-64_deb.tar.gz
tar xzf LibreOffice_{版}_Linux_x86-64_deb.tar.gz
mkdir -p ~/.local/opt/libreoffice ~/.local/bin
for f in LibreOffice_*_deb/DEBS/*.deb; do dpkg -x "$f" ~/.local/opt/libreoffice; done
ln -sf ~/.local/opt/libreoffice/opt/libreoffice*/program/soffice ~/.local/bin/soffice
soffice --headless --version
```

</details>

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 文書の壁打ち（`/doc-talk`）

<p class="scene" markdown="1">場面: 文書を見ながら「ここをこう直したい」と話して直す。</p>

打つ順は[実行手順書](./runbook.md#s-レビューの指摘を受けて-成果物を直す)にある。ここでは、AI がどこを直すかを書く。

| 指摘の種類 | AI が直す所 |
|---|---|
| 中身（何が正しいか） | 原本の YAML。決めたことは決定の記録に、迷うことは問合せの候補に残す |
| 見せ方（図・表の体裁） | `docs/documents.yaml`・`docs/templates/templates.yaml`・`docs/lists.yaml` |
| 図の元が足りない（分岐が無い・箱の字が長い） | 原本の YAML の流れと、短い名前 |
| 文書を作る道具の不具合 | 案件では直さない。直しても同期で消える。`docs/00-project/harness-feedback.yaml` に、汎用版への要望として残す |

- 同じ所で 3 回往復したら、案が 2〜3 個の画像で並ぶ。そこから選ぶ
- 上限は 60 分である
- 区切りごとに、ドラフトの PR に積まれる

<details class="note" markdown="1">
<summary>補足: 汎用版の担当が、要望を集めるとき</summary>

```bash 汎用版のリポジトリ
uv run python bin/collect_feedback.py           # 対応していない要望を、案件ごとに並べる
uv run python bin/collect_feedback.py --all --json
```

直した物は `/sync-projects` で案件に戻す。

</details>

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 客先のレビュー指摘を取り込む

<p class="scene" markdown="1">場面: 客先が、レビュー指摘表（`DOC-P15`。Excel）に指摘を書いた。</p>

**1. 指摘表の雛形を、客先と共有する**

雛形は、文書ごとのフォルダの `_レビュー/雛形/` にある。

**2. 名前と工数を書いてもらう**

「指摘」のシートの上の欄に、レビューした人と対応した人が名前を書く。その左に、かけた時間を書く。発注元は、対象の版・レビュー日・結論も書く。指摘が 0 件でも書く。

**3. 戻ってきた指摘表を `deliverables/_incoming/review/` に置く**

**4. 取り込む**

```claude 案件のリポジトリ
/doc-import
```

起きること: 確かめる所の一覧、対応の要る指摘の一覧、集計、WBS の行の案が出る。

**5. 案を確かめ、承認する**

起きること: 最新の指摘表が文書のフォルダの `_レビュー/` に入り、ドラフトの PR が出る。

**6. ドラフトの PR を読み、マージする**

よければ「Ready for review」を押し、マージする。

**7. 指摘に対応し、状態を「完了」か「対応しない」にする**

「対応しない」は、客先が合意した物だけである。

**8. 全部閉じたら、客先が完了日を入れる**

残りが 0 件で、重要度「高」の再レビュー・要望と確認の依頼の起票・ほかの所の同じ直しが済んでいることが条件である。

<div class="check" markdown="1">

- 確かめる所の一覧に「前の形」の知らせが無いか
- WBS の行の案。章ごとの行に分かれているときは、案だけが出る

</div>

| 困ったとき | すること |
|---|---|
| 取り込まれず、工数の名前が無いと出た | 工数を書いた欄に、名前を書いてもらう |
| 2 回目のレビューがある | 同じ 1 枚に続けて書く |

<details class="note" markdown="1">
<summary>補足: ターミナルから打つとき</summary>

```bash 案件のリポジトリ
uv run python tools/review_sheet.py check           # 確かめる所の一覧
uv run python tools/review_sheet.py import          # 集計・WBS の案・対応の要る指摘
uv run python tools/review_sheet.py import --apply  # 適用する
```

原本や台帳に書いたら、[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる)。

</details>

欄の意味は[成果物の形](./deliverable-specs.md#s-レビュー指摘表-DOC-P15-の-Excel-の台帳)にある。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 手で直した文書・議事録・問合せの回答の取り込み（`/doc-import`）

<span id="s-手で直した文書を取り込む"></span><span id="s-議事録と問合せの回答を取り込む"></span>
<p class="scene" markdown="1">場面: 人が直した文書・議事録・客先の回答を、原本に戻す。</p>

打つ順は実行手順書にある（[直した文書](./runbook.md#s-客先が手で直した文書を取り込む)・[回答と議事録](./runbook.md#s-客先の回答-議事録を反映する)）。ここでは、置く所と、取り込める物を書く。

| 置く物 | 置く所（`deliverables/_incoming/` の下） |
|---|---|
| 手で直した文書（PowerPoint・Excel・HTML・Word） | 直下。名前は変えない |
| 議事録（.md・.txt・.docx・.pdf） | `minutes/` |
| 回答の入った問合せ一覧の Excel | `inquiries/` |
| レビュー指摘表 | `review/`（[手順](#s-客先のレビュー指摘を取り込む)） |
| WBS の Excel。1 つだけ | `wbs/`（[手順](./guide-pj.md#s-WBS-の初版の案-Excel-の取り込み-人ごとの見積)） |

取り込んだ物と案は、`done/{日時}/` に移る。要件定義の PR をマージした後でも、置けば取り込める。

| 直した所 | 扱い |
|---|---|
| 当たる項目が 1 つに決まった | 原本に書き戻す。同じ項目を使うほかの文書も直る |
| 当たる項目が複数ある・2 か所で違う値に直した | 人が選ぶ |
| 行・図形・枚の増減、道具が数えた数、図の中の文字 | 取り込めない。`/doc-talk` で直す |

議事録と回答では、要件の行は書き換えない。影響の候補だけを出し、どう直すかは人が決める。客先が足した行は、問合せの候補になる。

<details class="note" markdown="1">
<summary>補足: 議事録の書き方</summary>

- 「日時: 」の行を入れる
- 「確認事項」「要望」「決定事項」「宿題」の見出しで分ける
- 見出しの無い発言は、問合せの番号か、問いの名前（「…」）があるときだけ、回答として読む

問合せ一覧の Excel には、回答・回答日・回答者の列がある。回答は、問合せの番号で当てる。

</details>

<details class="note" markdown="1">
<summary>補足: ターミナルから打つとき</summary>

```bash 案件のリポジトリ（手で直した文書）
uv run python tools/doc_import.py --init    # 置く所と説明を作る
uv run python tools/doc_import.py           # 案を out/doc-import/ に出す（原本は変えない）
uv run python tools/doc_import.py --apply   # 書き戻し、作り直し、done/ に移す
uv run python tools/doc_import.py --apply --plan out/doc-import/plan.json   # 選んだ案で書き戻す
```

```bash 案件のリポジトリ（議事録と回答）
uv run python tools/intake.py --init        # 置く所と説明を作る
uv run python tools/intake.py               # 案を out/intake/ に出す（原本は変えない）
uv run python tools/intake.py --apply --plan out/intake/plan.json   # 確かめた案で書く
```

案の `plan.json` では、`status` を `ok` か `skip` にする。当てられない回答は、`inq` に問合せの番号を入れる。

原本や台帳に書いたら、[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる)。

</details>

<details class="note" markdown="1">
<summary>補足: 書き戻しの仕組み</summary>

- 戻す項目は、文字の一致・同じ行・図形の名前・列の見出し・その文書の元の YAML を重ねて決める
- 値の文字だけを置き換える。コメント・並び・ID は変えない
- 直した人の名前は、原本でなく `done/` の案と PR の本文に残る
- `_incoming/` の中は、Pages に出ない
- 書いた後に、理由の無い変化が 0 件であることを確かめる

</details>

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 大規模: システム要件定義書をサブシステムごとに分ける（`/req-team --mode 分割`）

<p class="scene" markdown="1">場面: 機能要件が 60 件を超える、画面が 30 枚を超える、開発側のチームが 2 つ以上ある。分けなければ、1 冊のまま作る。</p>

**1. 分割を頼む**

```claude 案件のリポジトリ
/req-team --mode 分割
```

起きること: 業務ごとの機能と画面の数、使う人、割り当ての案が出る。

**2. 分け方を決める**

| 決めること | 目安 |
|---|---|
| 何本に分けるか | 2〜6 本。1 つの業務を 2 つに割らない |
| 名前 | 文書の題になる（「システム要件定義書（受注と出荷）」） |
| 持ち主 | 開発側のチームの呼び名 |
| 共通の部分の持ち主 | アーキテクト。ログイン・メニュー・非機能要件・使う技術・用語は、全体の版に載る |

**3. 割り当ての案を確かめ、承認する**

起きること: 全体の版（`DOC-R02`）と、サブシステムごとの版（`DOC-R02-SS01` から）ができる。ドラフトの PR が出る。

**4. ドラフトの PR を読み、マージする**

よければ「Ready for review」を押し、マージする。

<div class="check" markdown="1">

- 分ける本数と、サブシステムの名前・範囲・持ち主
- 機能と画面の割り当て

</div>

| 困ったとき | すること |
|---|---|
| H1（割り当て漏れ）・H3（定義の形）と出た | 直す。直さないなら、残す理由を書く |
| H2（知らないサブシステム）と出た | 直す。残す理由では、承認の検査を通らない |

<details class="note" markdown="1">
<summary>補足: ターミナルから打つとき</summary>

```bash 案件のリポジトリ
uv run python tools/subsystems.py survey    # 業務ごとの機能・画面の数と、使う人
uv run python tools/subsystems.py suggest   # 割り当ての案
uv run python tools/subsystems.py apply     # 案を原本に書く
```

分け方は `architecture.yaml` の `subsystems` に入る。要件の担当は、サブシステムごとに並べて動ける。共通の行は `system-architect` と `nfr-analyst` だけが直す。

原本や台帳に書いたら、[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる)。

</details>

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### WBS の行を作る・前後関係を直す

<p class="scene" markdown="1">場面: 要件定義の PR をマージした。設計から後の行が、WBS にまだ無い。</p>

**1. 「進めて」と打つ**

```claude 案件のリポジトリ
進めて
```

起きること: 案件リードが、想定の画面と機能から、設計から後の仮の行を作る。今ある行は消えない。

**2. 仮の行に、日付と担当を割り振る**

起きること: 設計の終わりに、設計チームが仮の行を、設計に合わせた行に置き換える。

**3. 設計の PR と一緒に、承認してマージする**

行の変更は、設計の PR に入る。順は[実行手順書](./runbook.md#s-設計を承認して-仕様書を凍結する)にある。

<div class="check" markdown="1">

- 人が日付を書いた行を動かす案。自動では書き換えない
- 「計画がフェーズに入りきらない」と出たら、期間・作業の量・前後関係のどれを変えるか

</div>

<details class="note" markdown="1">
<summary>補足: ターミナルから打つとき</summary>

`--write` を付けなければ、差を見るだけである。

```bash 案件のリポジトリ
uv run python tools/wbs_plan.py from-requirements   # 要件から、仮の行を作る
uv run python tools/wbs_plan.py from-design         # 設計から、行を置き換える
uv run python tools/wbs_plan.py deps                # 前後関係の破れと、直す案
```

`deps` で人の日付の行も書くときは、`--write --move-human` を付ける。書いたら `uv run python tools/render.py` で Excel を作り直し、[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる)。

</details>

列の意味は[成果物の形](./deliverable-specs.md#s-WBS-DOC-P02-の-Excel)に、Excel での直し方は[PJ 管理](./guide-pj.md#s-WBS-の初版の案-Excel-の取り込み-人ごとの見積)にある。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

<span id="s-2-回目以降-改訂"></span>

## 作る成果物

| ID | 名前 |
|---|---|
| `DOC-X02`・`DOC-X03` | 用語集・RFP 対応表 |
| `DOC-R01` | 業務要件定義書 |
| `DOC-R02` | システム要件定義書 |
| `DOC-R04` | データモデル（概念） |
| `DOC-R11-IPA` | 非機能要求グレード 活用シート |
| `DOC-R12`・`DOC-R13` | ステークホルダー一覧・会議体一覧 |
| `DOC-P01`・`DOC-P02`・`DOC-P11`〜`DOC-P14` | PJ 計画書・WBS・問合せ一覧・課題管理簿・リスク管理簿・決定の記録 |
| `DOC-P03` | 移行計画書 |
| `DOC-T01`・`DOC-T02` | 全体テスト計画書・総合テストの観点表 |
| `DOC-I01` | インフラ方針書 |

置く所と形は[成果物の形](./deliverable-specs.md)、書き方は[書き方の決まり](./rules.md)にある。要件が決まった後の直し方は[2 回目以降（改訂）](./guide-design.md#s-2-回目以降-改訂)にある。

## 見本

試しの案件（架空の医療機器の卸の販売管理。公開リポジトリ）の成果物である。HTML は[試しの案件のサイト](https://sas-sasao.github.io/growthnow-trial-app/)、ほかは GitHub のファイル画面で開く。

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

- Mac の Office で画像にすること。Mac では LibreOffice を使う
- 本物の Word と Excel で画像にすること。試しの 1 つずつでだけ確かめた
- `visual-check` が時間切れになったときの「打ち切り」の表示
- 技術のアイコン（AWS Architecture Icons・Simple Icons）の使用条件を、案件へ配る形に当てはめてよいか
- 文書の様式と、IPA などの原典との照合
- 状態遷移図・想定の画面一覧・業務フローの全体図を、試しの案件と見本のほかで描くこと
- V 字・移行の全体像・切り替えの線表の図を、本物の PowerPoint で見ること
- テストの記載事項と、共通フレーム 2013・ISO/IEC/IEEE 29119-3 との照合

<details class="history" markdown="1">
<summary>経緯</summary>

- 2026-12-21 に、実行手順書から分けた
- 要件のタグを設計の前提にしないと決めた（2026-12-21）。基本設計を作ってから、要件に戻ることがあるためである
- 議事録と回答を `/doc-import` で取り込めるようにした（2026-12-20）
- CI の上限を 60 分にした（2026-12-21）。文書 279 個を撮ると 29 分かかり、前の上限 30 分で止まったためである

</details>
