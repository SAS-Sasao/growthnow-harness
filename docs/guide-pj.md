# PJ 管理チーム

<p class="lead">案件を始める前に進め方を決め、計画書・WBS・見積の初版を作るチームである。フェーズの終わりには、次へ進んでよいかの条件を確かめる。</p>

- **最初に回す**: 要件定義より先に回す。`/pj` で始めると、自動でこのチームから始まる。
- **決めるのは人**: 取り決めの値・単金・見積の前提は、PM が決める。チームは、決めていない物を聞く。
- **値は 1 か所に書く**: 直すのは原本である。計画書や WBS は、原本から作り直す。

## 場面から探す

| 今の場面 | 打つ物 | 終わると |
|---|---|---|
| [案件を始める前に、進め方を決める](#s-PJ-開始前の取り決め-pm-team) | `/pm-team` | 取り決めと、計画書・WBS・見積の初版ができる |
| [作る文書と、客先に見せる文書を決める](#s-テーラリング-作る文書-顧客提示-Pages) | `uv run python tools/tailor.py show` | 要らない文書が作られなくなる |
| [見積を出す・出し直す](#s-見積の単金-作業日数-算出-estimate) | `/estimate` | 内訳と、前回との差が出る |
| [WBS を Excel で直して戻す](#s-WBS-の初版の案-Excel-の取り込み-人ごとの見積) | `/doc-import` | 直した日付・担当・行が原本に入る |
| [ファイルを手で直した](#s-手で直したファイルを-main-に入れる) | `git switch -c {枝の名前} --no-track origin/main` | 直した中身が `main` に入り、次のチームが読める |
| [フェーズを終える](#s-フェーズの完了を確かめて-承認を記録する) | `/pm-team --mode フェーズ完了 --phase PH-1` | 完了の記録と、基準の版が残る |

<span id="s-このチームでできること"></span><span id="s-担当者の早見表"></span><span id="s-入口のコマンド"></span>`/` で始まる物は Claude Code に、`uv run` と `git` で始まる物はターミナルに打つ。どちらも案件のリポジトリで打つ。

## チームの構成図

取り決めは人が決め、担当がそれぞれの原本に書き、道具が文書を作る。要件定義チームは、同じ原本を引き継いで直す。

<p class="fig"><a href="./img/team-pj.svg"><img src="./img/team-pj.svg" alt="PJ 管理チームが、取り決めから計画書・WBS・見積を作り、フェーズ完了を確かめる流れの図" style="width:100%;height:auto"></a></p>

図をクリックすると原寸で開く。

## 人が決めること

<span id="s-PM-が見る要点"></span>

| 決めること | いつ | 気をつけること |
|---|---|---|
| 取り決めの値と、合意したか | 始める前。変わったとき | 客先とまだ合意していなければ、期限と問合せの番号を残す |
| 開発方式（ウォーターフォール・アジャイル・混在） | 最初の問い | アジャイルか混在なら、契約の前に確かめる 9 項目に答える |
| 単金・作業日数・見積の前提（画面と機能の数） | 見積を出す前 | 道具が持つ値は架空の目安である。案件の値に直す |
| 作らない文書と、その理由 | 計画書を作る前 | 理由が無いと、検査で止まる |
| フェーズの完了 | フェーズの終わり | 会議体で決める。AI は承認しない |

## 段と担当

| 段 | 担当 | 読む物 | 作る物 |
|---|---|---|---|
| 1 話して決める | リードと PM | 問いの点検表 | 問いごとの答え。決まらない物は、期限と相手 |
| 2 原本に書く | `pm-planner`・`stakeholder-analyst`・`estimator` | 1 の答え | 取り決め・文書の置き場所・会議体と体制・見積の前提 |
| 3 計画書とガイドライン | `pm-planner`・`risk-manager` | 2 の原本 | PJ 計画書の運営の節・課題とリスク。PJ 運営ガイドラインは道具が作る |
| 4 WBS と見積 | `pm-planner`・`estimator` | 作る文書の目録・見積の前提 | WBS の粗い行・見積の算出 |
| フェーズ完了 | リード | 問合せ・課題・WBS・取り決めの状態 | 満たしていない条件の一覧・完了の台帳 |

`pm-planner`・`risk-manager`・`estimator`・`stakeholder-analyst` は、要件定義チームでも働く。書いてよい場所と止められる操作は、どのチームも同じである（[hooks の一覧](./guide-ops.md#s-hooks-の一覧)）。

## 手順

### PJ 開始前の取り決め（`/pm-team`）

<p class="scene" markdown="1">場面: 要件定義に入る前に、使うツール・会議・レビューの期限・体制・開発方式などを決める。</p>

**1. チームを呼ぶ**

```claude 案件のリポジトリ
/pm-team
```

起きること: 決めていない問いが、順に出る。

**2. 問いに答える**

決まらない問いは「確認中」にする。合意の期限と、相手の役割を伝える。

起きること: 客先に聞く物は、問合せの候補になる。答えは、担当がそれぞれの原本に書く。

**3. ドラフトの PR を読み、マージする**

PJ 計画書・PJ 運営ガイドライン・WBS と見積の初版が入っている。よければ「Ready for review」を押し、マージする。

**4. 客先と合意したら、結果を伝える**

```claude 案件のリポジトリ
/pm-team --mode 改訂
```

起きること: 合意した相手と日が、取り決めの原本に残る。ドラフトの PR が出る。

**5. 合意の記録の PR をマージする**

<div class="check" markdown="1">

- 決まらない問いに、期限と相手があるか
- 客先に見せる文書に、利益率と予備費の金額が出ていないか
- 参画者の名前は、参画者の表だけに書いてあるか

</div>

| 困ったとき | すること |
|---|---|
| 何が決まっていないか分からない | `uv run python tools/kickoff.py questions` で一覧を出す |
| 合意した後に、値が変わった | その取り決めを「確認中」に戻し、もう一度合意する。道具は、値が変わったことに気づかない |
| 検査の記号（PK1 など）が出た | [検査](#s-検査)の表で引く |

次へ: 要件定義。このチームだけを先に回したときは、`/req-team` を打つ。`/pj` で始めたときは、続けて回る（[実行手順書](./runbook.md#s-要件定義を回して-PR-を承認する)）。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 案件種別とデータ移行（`project.yaml`）

<p class="scene" markdown="1">場面: 作り直しか置き換えか、移すデータがあるかを決める。作る文書と検査が、この値で変わる。</p>

**1. `project.yaml` に値を書く**

| 項目 | 書く値 | 意味 |
|---|---|---|
| `project_type` | `standard` / `migration` | 新しく作るなら `standard`。置き換えか、両方が混ざるなら `migration` |
| `scopes` | 両方が混ざるときだけ | まとまりごとに、範囲（`area`）・種類（`type`）・移行の方式（`method`）・移すデータの有無（`data_migration`）・根拠の RFP の番号（`basis`）を書く |
| `data_migration` | `有`（既定）/ `無` | 移すデータがあるか |

直したら、[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる)。入れるまで、次に打つチームは始まらない。

**2. 移すデータが無いなら、理由を決定の記録に残す**

「データ移行は無し」と読める文を書く。`無` にできるのは人だけである。RFP から「移すデータが無い」と気づいて知らせる仕組みは、まだ無い。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### テーラリング（作る文書・顧客提示・Pages）

<p class="scene" markdown="1">場面: この案件で作る文書、客先に見せる文書、Pages に載せる文書を決める。</p>

**1. 作業の枝を作り、初期値を書き出す**

枝の作り方は[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる)の 1 にある。

```bash 案件のリポジトリ
uv run python tools/tailor.py init
uv run python tools/tailor.py show
```

起きること: 案件種別と移すデータの有無から、文書ごとの初期値が入る。

**2. 変えたい文書だけ、値と理由を入れる**

```bash 案件のリポジトリ
uv run python tools/tailor.py set DOC-P07 作成=ほかで代える 理由="結果は移行手順書の実施の記録に残す"
uv run python tools/tailor.py set DOC-R01 pages=出さない
```

起きること: 作らないと決めた文書は、次の作り直しで消える。成果物一覧には、行と理由が残る。

**3. 変えたファイルの PR を作り、マージする**

[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる)の 3 から後を打つ。文書の作り直しも、そこに入っている。

| 決める列 | 選べる値 | 効くこと |
|---|---|---|
| 作成の要否 | 作成する / 作成しない / ほかで代える | 作るかどうか。元になる原本が空でも、検査が言わなくなる。ただし、要件のタグ（`req/vN`）を打つ時の検査は、作成しないにした文書でも、要望・関係者・業務要件・機能要件・非機能要件・データモデル（概念）の 6 つの原本を求める |
| 顧客提示 | 顧客提示 / 内部管理 | 客先の確認を受けるかどうか |
| Pages | 出す / 出さない | 公開する頁に載せるか。載せない文書は、名前の先頭が `_` になる |

<div class="check" markdown="1">

- 作らない文書と、初期値から変えた文書に、理由があるか
- 単金・見積・個人の名前を持つ文書を、公開の頁に出そうとしていないか

</div>

| 困ったとき | すること |
|---|---|
| Q4.写し と出た | 案件種別を変えた後である。`uv run python tools/tailor.py init` を打ち直す。打ったら、[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる) |
| Q4.初期値 と出た | 人が決めた値が、今の初期値と違う。残してよいかを確かめる |
| W8 と出た | 作らない文書の行が、WBS に残っている。行を消す |
| 社内の呼び名が、客先向けの文書に出てほしくない | 原本（`docs/00-project/tailoring.yaml`）の `words` の `add` に足す。出してよい語は `allow` に書く |

<details class="note" markdown="1">
<summary>補足: 初期値</summary>

| 文書 | 初期値 |
|---|---|
| どの文書も | 作成する・顧客提示。目録で社内向けの文書は内部管理 |
| 移行手順書（P06） | いつも作成する |
| 提案書（P04） | Pages に出さない |
| 移すデータが無い案件の、移行設計書（D04）・データ移行の対応表（D10）・移行ツール詳細設計書（D27）・移行結果の報告書（P07） | 作成しない。データの照合と移行リハーサルも行わない |
| 移すデータが無い案件の、移行計画書（P03） | 切り替えと切り戻しの章だけを作る |

初期値の表は `templates/standards/tailoring-defaults.yaml` にある。原本の行の `auto: true` は、初期値の写しの印である。手で直すときは、この印を消す。印が残っていると、書いた値は使われない。

</details>

<details class="note" markdown="1">
<summary>補足: 社内向けの文書を Pages に載せられる条件</summary>

載せるには、`pages=出す` に理由と決めた日を付ける。日付は、今日までの本当の日付に限る。

```bash 案件のリポジトリ
uv run python tools/tailor.py set DOC-X05 pages=出す 理由="{理由}" 決めた日={YYYY-MM-DD}
```

| 文書 | 非公開のサイト | 公開のサイト |
|---|---|---|
| PJ 運営ガイドライン（P19） | 載る（決めなくてよい） | 載らない |
| 案件概要（X05） | 決めれば載る | 参画者が全員架空の案件で、金額の決まりに触れないときだけ載る |
| 見積内訳（P90） | 決めれば載る | 載らない |

「非公開」は、リポジトリと Pages のサイトの両方が非公開と確かめられたときである。確かめられないときは、公開と同じに扱う。

- 載せた文書には「社内向けの文書（客先には出さない）」と出る。客先に渡す成果物一覧の Excel には載らない
- 公開のとき、載せられない文書に `pages=出す` があると、Pages の組み立てが失敗する。行を消すか、非公開にする
- 公開する案件概要の金額: 見積の単金・原価・粗利・合計と同じ数と、それらの語と並ぶ数は止まる。円の付いた数は、客先向けの文書に出ている額だけが通る
- PR の側だけに理由があれば、その PR のプレビューだけが外れる

原本や台帳に書いたら、[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる)。

</details>

<details class="note" markdown="1">
<summary>補足: 人の名前が載った文書の公開の守り</summary>

どの文書にも、作成者や承認者の名前が載る。公開のサイトでは、架空と分からない名前が 1 つでもあると、サイト全体の組み立てが止まる。

| 直し方 | いつ選ぶか |
|---|---|
| 参画者の表に架空の印（`meta.names: fictional`）を付ける | 全員が架空の人のときだけ |
| リポジトリと Pages のサイトを非公開にする | 実在の人の名前を載せるとき |
| 名前を役割だけにする | 名前が要らないとき |

改版の記録に直に書いた、参画者の表に無い名前は、架空の印があっても止まる。

</details>

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 見積の単金・作業日数・算出（`/estimate`）

<p class="scene" markdown="1">場面: 規模（画面・機能・帳票・外部とのつなぎなどの数）× 1 つあたりの日数 × 単金 で、費用を出す。</p>

**1. 単金を入れる**

```claude 案件のリポジトリ
/estimate --mode 単金
```

役割ごとに、人月か人日の単価（税抜）を答える。

**2. 作業日数を入れる**

```claude 案件のリポジトリ
/estimate --mode 作業日数
```

「画面 1 つの設計に何日」のように答える。日数は、作成・内部レビュー・客先レビューなどに分けて持つ。

**3. 算出する**

```claude 案件のリポジトリ
/estimate --mode 算出
```

起きること: 規模を数え直し、内訳と、前回・WBS の積み上げとの差を出す。WBS の工数は書き換えない。

**4. 差の理由を確かめ、残すかを答える**

**5. ドラフトの PR を読み、マージする**

よければ「Ready for review」を押し、マージする。

<div class="check" markdown="1">

- 見積の前提の数（何画面・何機能分か）
- 差が大きいときは、数え漏れと、管理・稼働の後の支えの作業
- 客先向けの文に、人月と金額が並んでいないか。検査では拾えない

</div>

客先に出すのは金額と前提だけである。出し分けの決まりは[成果物の形](./deliverable-specs.md#s-見積)にある。

<details class="note" markdown="1">
<summary>補足: ターミナルから打つとき</summary>

```bash 案件のリポジトリ
uv run python tools/estimate.py rates                 # 単金の一覧（rates set SE 1300000 --basis DC-011 で設定）
uv run python tools/estimate.py days                  # 作業日数の一覧（days set 基本設計-画面 --step 作成=3 で設定）
uv run python tools/estimate.py sizes --update        # 見積の前提の規模を数え直す
uv run python tools/estimate.py calc                  # 算出と、人ごとの工数・金額（--write で結果を原本に残す）
uv run python tools/estimate.py diff                  # 前回の算出・WBS の積み上げとの差
```

原本に書いたら、[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる)。

</details>

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### WBS の初版の案・Excel の取り込み・人ごとの見積

<p class="scene" markdown="1">場面: 人が Excel で直した WBS を、原本に戻す。</p>

**1. Excel を直し、`deliverables/_incoming/wbs/` に置く**

置くのは 1 つだけである。

**2. 取り込む**

```claude 案件のリポジトリ
/doc-import
```

起きること: 取り込みの案が出る。

**3. 案を確かめ、承認する**

Excel と原本の両方で直した欄は、どちらを使うかを選ぶ。

起きること: 直しが原本に入り、Excel が作り直され、ドラフトの PR が出る。

**4. ドラフトの PR を読み、マージする**

よければ「Ready for review」を押し、マージする。

| 困ったとき | すること |
|---|---|
| Excel で消した行が、原本に残っている | 消すと決めたら `uv run python tools/wbs_sync.py --apply --apply-deletes` を打つ。実績のある行が混じっていると、何も書かずに止まる。打ったら、[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる) |
| 「確かめの値が無い」と出て止まった | 新しく作り直した Excel に、直しを入れ直す。前の版で作った Excel だと確かめたときだけ `--accept-unverified-base` を付ける |

<details class="note" markdown="1">
<summary>補足: 作る文書を増やした後に、行を足すとき</summary>

初版の行は `/pm-team` が作る。作る文書を後から変えたときに打つ。今ある行は、消えず、書き換わらない。

```bash 案件のリポジトリ
uv run python tools/wbs_plan.py from-catalog           # 案を見る
uv run python tools/wbs_plan.py from-catalog --write   # 原本に書く
uv run python tools/render.py                          # Excel を作り直す
```

書いたら、[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる)。入れる前に `/doc-import` を打つと、止まる。

</details>

<details class="note" markdown="1">
<summary>補足: 人ごとの工数と金額を見るとき</summary>

行に工数（`effort`。人日）と担当を書いてから打つ。工数は 0.5 人月、金額は千円の単位で切り上げて出る。担当の無い分は「未割当」になる。

```bash 案件のリポジトリ
uv run python tools/estimate.py calc
```

</details>

要件と設計の行を足す手順は[要件定義チーム](./guide-req.md#s-WBS-の行を作る-前後関係を直す)にある。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### フェーズの完了を確かめて、承認を記録する

<p class="scene" markdown="1">場面: フェーズの作業が終わり、次へ進んでよいかを決める。</p>

**1. 条件を確かめる**

```claude 案件のリポジトリ
/pm-team --mode フェーズ完了 --phase PH-1
```

起きること: 残っている問合せ・課題・WBS の作業などを数え、満たしていない条件を出す。

**2. 満たしていない条件を直し、1 をもう一度打つ**

要件定義のフェーズでは、取り決めの指摘が 0 件で、合意していない物が無いことも条件になる。

起きること: 条件を満たすと、結果が台帳に入り、承認待ちになる。

**3. 成果物の PR をマージし、`main` の最新を取り込む**

**4. 会議体で完了を決め、承認を伝える**

起きること: 承認した会議体と日が、台帳（`DOC-P16`）に残る。

**5. 台帳の変更の PR をマージする**

起きること: `main` に入ると、基準の版が決まる。その後の変更は、変更管理を通す。

| 困ったとき | すること |
|---|---|
| 「台帳に … が無い」と出た | `uv run python tools/phase_close.py init` を打つ。大日程のフェーズが、台帳に入る。打ったら、[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる) |

<details class="note" markdown="1">
<summary>補足: ターミナルから打つとき</summary>

```bash 案件のリポジトリ
uv run python tools/phase_close.py check PH-1                    # 条件を確かめる（書かない）
uv run python tools/phase_close.py check PH-1 --apply            # 結果を台帳に書く
uv run python tools/phase_close.py approve PH-1 --by {会議体}    # 人が承認した後に、記録する
```

条件を満たさないまま承認したときは、`approve` に `--reason` を付けて理由を残す。

原本や台帳に書いたら、[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる)。

</details>

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 手で直したファイルを `main` に入れる

<p class="scene" markdown="1">場面: `project.yaml` などの設定や原本を、人が直に直した。チームは最新の `main` を読む。直したままでは、次に打つチームが「作業中の変更がある」と言って止まる。</p>

**1. 直す前に、作業の枝を作る**

```bash 案件のリポジトリ
git fetch origin
git switch -c {枝の名前} --no-track origin/main
```

**2. ファイルを直す**

**3. 文書を作り直す**

`project.yaml` の 1 行だけでも打つ。打たないと、PR の検査で落ちる。`lead-policy.yaml` だけを直したときと、文書がまだ 1 つも無いときは要らない。

```bash 案件のリポジトリ
uv run python tools/render.py
```

**4. PR を作る**

```bash 案件のリポジトリ
git add {直したファイル} deliverables .harness/made-files.txt
git commit -m "docs: {直したこと}"
git push origin HEAD
uv run python tools/gh_rest.py pr-create --title "{直したこと}" --body "{直した理由}"
```

3 を打たなかったときは、`git add` に直したファイルだけを並べる。

**5. 検査の合格を見て、GitHub の画面で PR をマージする**

**6. 手元を最新にする**

```bash 案件のリポジトリ
git switch main
git pull --ff-only origin main
```

| 困ったとき | すること |
|---|---|
| 枝を作る前に、直してしまった | そのまま 1 を打つ。直した中身は、新しい枝に移る |
| 1 で `would be overwritten by checkout` と出て止まった | 同じファイルが `main` でも変わっている。直した中身を控え、`git restore {ファイル}` で戻す。1 を打ってから、控えた中身を書き直す |
| 検査で「原本と合わない」と出て落ちた | 3 を打ち、4 の `git add` から `git push` までを打つ |

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

## 検査

`uv run python tools/kickoff.py check` で、取り決めの抜けを見る。要件を承認する前は `--release req` を付ける。PK1・PK2・PK3・PK5 が、警告からエラーに変わる。

| 記号 | 止める物・知らせる物 | 直し方 |
|---|---|---|
| PK1 | 答えの無い問い。「未定」「TBD」も同じ。合意した相手か日が無い。対象外の理由が無い | 値を書くか、期限と相手を付けて「確認中」にする |
| PK2 | 合意の期限を過ぎた取り決め | 合意するか、期限を決め直す |
| PK3 | 取り決めが指す原本（計画・関係者・見積）が無い | 原本を作る |
| PK4 | 客先向けの文書に、利益率・予備費などの社内の金額が出ている | 原本の文から消す |
| PK5 | アジャイルか混在なのに、契約前の 9 項目が済んでいない | 項目に答える |
| PK6 | 架空の印の無い人の名前があり、リポジトリが公開か、非公開と確かめられない | 名前を消す・リポジトリを非公開にする・全員が架空なら印を付ける、のどれか |
| PK7 | 決める人・窓口の名前が無い。名前が伏せ字のまま。所属が無い | 参画者の表を直す |
| PK8 | メールアドレス・電話番号が書いてある | 消す。連絡の手段は「課題管理簿」のような名前で書く |

`spec_check.py` では、案件種別（Q1）・まとまり（Q2）・データ移行（Q3）・テーラリング（Q4）の書き方も見る。

<span id="s-WBS-の運用-決まっていること-一部は未実装"></span>

## WBS を誰が直すか

| 決まり | 内容 |
|---|---|
| 要件定義の完了まで | PJ 管理・要件定義・設計のチームが行を足す・直す。理由を記録する |
| 要件定義の完了の後 | 基準を取り、増減は変更管理を通す |
| AI と人の分担 | AI は行を足す・直す。人は、状態・日付・実績を作業に合わせて直す |
| Excel を git に上げる人 | 案件で 1 人に決め、PJ 運営ガイドラインに書く |
| 同じ欄を両方で直したとき | 勝手に上書きしない。どちらを使うかを人が選ぶ |

「両方の値を合わせて採る」形と、フェーズの状態で管理の責任を切り替える仕組みは、まだ無い。WBS の列と前後関係の検査は[成果物の形](./deliverable-specs.md#s-WBS-DOC-P02-の-Excel)にある。

## 作る成果物

| ID | 名前 | 元になる原本 |
|---|---|---|
| `DOC-P01` | PJ 計画書 | `plan.yaml`・`stakeholders.yaml`・`risks.yaml`・`estimate.yaml` |
| `DOC-P19` | PJ 運営ガイドライン（社内向け） | `kickoff.yaml` とほかの原本 |
| `DOC-P02` | WBS | `plan.yaml` |
| `DOC-P90` | 見積内訳（社内用） | `estimate.yaml` |
| `DOC-P16` | フェーズ完了台帳 | `phases.yaml` |
| `DOC-X05` | 案件概要（途中から参画する人向け。社内向け） | 案件の原本の全体。質問の窓口は `plan.yaml` の `onboarding.contact` |
| `DOC-P06` | 移行手順書の手順の表と時刻の線表 | `migration-runbook.yaml`。当日の実績は `runbook_sheet.py pull` で戻す |

問合せ一覧（`DOC-P11`）には、回答の要る時期と、回答する側の案を付ける（`inquiries.py triage`）。開発側で答える問合せは、社内用の `_DOC-P11_内部問合せ一覧.xlsx` に分かれる。客先向けの文書には、その番号を出さない。

まだ作れない物は 3 つある。

| 作れない物 | 今の扱い |
|---|---|
| 提案書 | RFP からパワポを起こす形だけ決めてある（[予定](./backlog.md#s-118-RFP-から提案書を起こす)） |
| 計画の見直し | 始めるきっかけが決まっていない |
| フェーズ完了の報告と、次のフェーズの計画の見直し | 人が行う |

## 見本

PJ 管理チームが作った見本は無い。下は、試しの案件（架空の医療機器の卸の販売管理）で、要件定義チームが作った物である。

| ID | 名前 | 見本 |
|---|---|---|
| `DOC-P01` | PJ 計画書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/10-PJ%E7%AE%A1%E7%90%86/DOC-P01_PJ%E8%A8%88%E7%94%BB%E6%9B%B8/DOC-P01_PJ%E8%A8%88%E7%94%BB%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/10-PJ%E7%AE%A1%E7%90%86/DOC-P01_PJ%E8%A8%88%E7%94%BB%E6%9B%B8/DOC-P01_PJ%E8%A8%88%E7%94%BB%E6%9B%B8.pptx)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/10-PJ%E7%AE%A1%E7%90%86/DOC-P01_PJ%E8%A8%88%E7%94%BB%E6%9B%B8/DOC-P01_PJ%E8%A8%88%E7%94%BB%E6%9B%B8.xlsx) |
| `DOC-P02` | WBS | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/10-PJ%E7%AE%A1%E7%90%86/DOC-P02_WBS/DOC-P02_WBS.xlsx) |
| `DOC-P11` | 問合せ一覧 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/10-PJ%E7%AE%A1%E7%90%86/DOC-P11_%E5%95%8F%E5%90%88%E3%81%9B%E4%B8%80%E8%A6%A7/DOC-P11_%E5%95%8F%E5%90%88%E3%81%9B%E4%B8%80%E8%A6%A7.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/10-PJ%E7%AE%A1%E7%90%86/DOC-P11_%E5%95%8F%E5%90%88%E3%81%9B%E4%B8%80%E8%A6%A7/DOC-P11_%E5%95%8F%E5%90%88%E3%81%9B%E4%B8%80%E8%A6%A7.xlsx) |
| `DOC-P12-DS` | 課題管理簿 | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/10-PJ%E7%AE%A1%E7%90%86/DOC-P12-DS_%E8%AA%B2%E9%A1%8C%E7%AE%A1%E7%90%86%E7%B0%BF/DOC-P12-DS_%E8%AA%B2%E9%A1%8C%E7%AE%A1%E7%90%86%E7%B0%BF.xlsx) |
| `DOC-P13-DS` | リスク管理簿 | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/10-PJ%E7%AE%A1%E7%90%86/DOC-P13-DS_%E3%83%AA%E3%82%B9%E3%82%AF%E7%AE%A1%E7%90%86%E7%B0%BF/DOC-P13-DS_%E3%83%AA%E3%82%B9%E3%82%AF%E7%AE%A1%E7%90%86%E7%B0%BF.xlsx) |
| `DOC-P14` | 決定の記録 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/10-PJ%E7%AE%A1%E7%90%86/DOC-P14_%E6%B1%BA%E5%AE%9A%E3%81%AE%E8%A8%98%E9%8C%B2/DOC-P14_%E6%B1%BA%E5%AE%9A%E3%81%AE%E8%A8%98%E9%8C%B2.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/10-PJ%E7%AE%A1%E7%90%86/DOC-P14_%E6%B1%BA%E5%AE%9A%E3%81%AE%E8%A8%98%E9%8C%B2/DOC-P14_%E6%B1%BA%E5%AE%9A%E3%81%AE%E8%A8%98%E9%8C%B2.xlsx) |
| `DOC-X05` | 案件概要 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/00-%E5%85%B1%E9%80%9A/DOC-X05_%E6%A1%88%E4%BB%B6%E6%A6%82%E8%A6%81/DOC-X05_%E6%A1%88%E4%BB%B6%E6%A6%82%E8%A6%81.html) |

## 決まっていないこと

- 提案書を作る時点と、自社の情報・過去の提案書の置き場所
- 開発方式によって、どの成果物を変えるか
- フェーズごとの契約の形と、客先に出す成果物の分け方

残りは[後でやることと決定](./backlog.md)にある。

### 今後: 過去の案件の実績から作業日数を引く（構想。未実装・未確認）

作業日数の目安を、過去の案件の実績に置き換える案である。まだ作っていない。

| 論点 | 今の案 |
|---|---|
| 実績の取り方 | WBS の予定と実績の日付から、作業ごとの日数を取る。案件の規模で割り、1 単位あたりにする |
| 持ち方 | 案件（名前・業種・期間）と、作業の実績（種類・規模・予定と実績の日数・役割・単金）の 2 つの表 |
| 使い方 | `/estimate` が、業種と規模の近い案件の中央値と幅を、目安の横に並べる |
| 決まっていないこと | 暦の日数を人日に直す方法・作業の名前のそろえ方・置く場所・つなぎ方 |

## 確かめていないこと

- `/pm-team` と `/estimate` を、人と話しながら通して回すこと。道具と検査は、試験用の案件で確かめた
- フェーズ完了の条件「WBS」は、計画の見直しを始めていない案件では、ほかのフェーズへ動かした作業と消した作業を見ていない（条件の根拠にも出る）。始めた案件では、承認した計画と比べて数える。足した作業が前のフェーズの残りかどうかは、見直しの記録に書いた元だけで決め、「新しい作業」と書いた物が本当に新しいかは見ていない（残りに見える名前だけを知らせる）
- 作業日数の目安と、実際の案件の実績との比べ
- WBS の細かい作業の行と、見積の突き合わせ（K3）
- 本物の Excel で直した WBS の取り込み（道具で直した Excel では確かめた）
- エスカレーションと文書管理の図を、本物の PowerPoint で見ること

<details class="history" markdown="1">
<summary>経緯</summary>

- 2026-12-21 に作った。2026-12-25 に `/pm-team` ができ、手順を足した
- 単金を社内だけに出すことは、2026-12-20 に決めた

</details>
