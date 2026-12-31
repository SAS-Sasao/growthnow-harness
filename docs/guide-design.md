# 設計チーム

設計チーム（`/design-team`）は、要件定義の原本から、設計書とテストの仕様を作る。人が読む設計書と、AI が実装に使う設計書の両方ができる。

**この頁で分かること**: 設計の始め方、承認のしかた、回答や議事録が来たときの直し方。

- 要件定義の PR をマージした後に、「進めて」と打つと始まる
- 設計ができたら、人が承認して仕様書を凍結する（実装が読む版を固定する）。凍結するまで、実装は始まらない
- 凍結は、全部まとめてでも、機能のまとまり（feature）ごとでもよい

| 項目 | 内容 |
|---|---|
| 対象 | 汎用版（版は[改版履歴](./changelog.md)） |
| 読む人 | 設計の担当・PM |
| 関連 | [要件定義チーム](./guide-req.md)・[実装チーム](./guide-build.md)・[成果物の形](./deliverable-specs.md)・[ハーネスの設計](./harness-design.md) |

## このチームでできること

- 要件の原本を読み、技術スタックを確定し、業務ごとの基本設計書と一覧・詳細設計書を作る
- 結合テストのシナリオ・単体テスト仕様・AI が読む設計書（Gherkin・エンティティ・API・画面・決定表）を作る
- インフラ設計を作る（インフラのリポジトリが写す唯一の原本）
- テストの点検（要件と設計の部品が、どのテストで確かめられるかの抜け）を機械で見る
- 承認（`spec-release`、タグ `spec/vN`）で仕様書を凍結する。feature ごとの部分の凍結もできる

## PM が見る要点

| 見る点 | 内容 |
|---|---|
| いつ回すか | 要件定義が一通りできた後（「進めて」）。回答・議事録が来たら改訂 |
| 次へ進む条件 | `spec_check --release spec` が通り、人が承認して仕様書を凍結する（タグ `spec/vN`） |
| PM が判断する所 | 0.85 未満で残った観点・設計の未決・凍結の範囲（全部か feature ごとか）・WBS の行の削除と移動 |

## 担当者の早見表

| やりたいこと | コマンド・操作 | この頁の節 |
|---|---|---|
| 設計を回す | 「進めて」（案件リード） | [設計](#s-設計) |
| テストの抜けを確かめる | `test_trace.py --gaps`（手元） | [テストの抜けを確かめる](#s-テストの抜けを確かめる) |
| 機能の守る原則を決める | `project.yaml` に業務の名前を書く | [機能ごとの守る原則を決める](#s-機能ごとの守る原則を決める) |
| 仕様書を凍結する | Actions の `spec-release` | [仕様書の承認と凍結](#s-仕様書の承認と凍結) |
| 一部の feature だけ凍結する | `spec-release` の入力 `features` | [仕様書の承認と凍結](#s-仕様書の承認と凍結) |
| 回答・議事録を受けて直す | `/pj --mode 改訂 --input {ファイル}` | [2 回目以降（改訂）](#s-2-回目以降-改訂) |
| 影響の範囲を調べる | `impact.py --ids FN-012`（手元） | [2 回目以降（改訂）](#s-2-回目以降-改訂) |
| 追加開発の変更を承認する | Actions の「変更の承認」（`change-approve`） | [追加開発](#s-追加開発-合意した後の変更の要求) |
| 特定の成果物の見た目を直す | `/doc-talk DOC-D01` | [要件定義チームの「文書の壁打ち」](./guide-req.md#s-文書の壁打ち-doc-talk) |

## 手順

### 設計

<p class="scene" markdown="1">場面: 要件定義が一通りできた。</p>

<div class="steps" markdown="1">

1. 要件定義の PR をマージした後に、「進めて」と打つ。
2. WBS の仮の行の日付と担当を頼まれたら、割り振る。
3. 途中で要件の直しが要ると分かったら、要件の原本を直す（か要件定義のリードに渡す）。
4. ドラフトの PR を読む。まだマージしない。[仕様書の承認と凍結](#s-仕様書の承認と凍結)へ進む。

</div>

```claude 案件のリポジトリ
進めて
```

<div class="auto" markdown="1">

案件リードが、WBS に設計から後の仮の行を作り、設計チームを呼ぶ。設計チームは要件の原本をそのまま読み、入口で要件定義が一通りできているかを確かめる（[要件定義チーム](./guide-req.md#s-要件定義が一通りできたかの確かめ-と-任意の要件の承認)）。読んだコミットは実行の記録（`docs/00-project/runs/*-design.yaml` の `read_versions.req`）に残る。設計に響く行は `impact.py` が前回読んだコミットからの差で出す。インフラ設計とテストの点検もこの中で行う（決まりは[成果物の形](./deliverable-specs.md#s-インフラ設計の原本)）。

</div>

<div class="check" markdown="1">

- 0.85 未満で残った観点
- 設計の未決
- WBS の行の削除と移動

</div>

### テストの抜けを確かめる

<p class="scene" markdown="1">場面: 要件と設計の部品が、どのテストで確かめられるかを見たい。</p>

<div class="steps" markdown="1">

1. 対象ごとの表を出し、足りない行を確かめる。
2. 点検表のうち機械で見ない項目は、書いた後に自分で読む。

</div>

<div class="check" markdown="1">

- 点検表 `templates/checklists/test-design.yaml` のうち機械で見ない項目（組み合わせの抜け・画面の表示の期待・後片付け・期待値の承認）

</div>

<div class="auto" markdown="1">

機械で見ない項目は、test-designer が書いた後に自分で読み、spec-challenger とレビューの「テストのしやすさ」の観点（致命）が攻める。見る内容と検査の記号（TC1〜TC6）は[成果物の形](./deliverable-specs.md#s-テストの点検)にある。

</div>

<details class="note" markdown="1">
<summary>補足: 表を出すコマンド</summary>

| コマンド | 出すもの |
|---|---|
| `uv run python tools/test_trace.py` | 確かめる対象ごとの表（総合・結合・単体のテストと足りないもの） |
| `--gaps` | 足りない行だけ |
| `--check` | TC1〜TC6 だけ |
| `--pending` | 回答待ちのテストの一覧 |

</details>

### 機能ごとの守る原則を決める

<p class="scene" markdown="1">場面: 詳細設計と実装で迷ったときに戻る所を、機能ごとに決めておきたい。</p>

<div class="steps" markdown="1">

1. `project.yaml` の `anchor_businesses` に、業務の名前を書く（例: `[受注]`）。1 つの業務から始める。
2. `/pj --until design --mode 改訂` を打つ。担当が、機能ごとに守る原則の案（5 つまで）と根拠を書く。
3. 業務ごとの基本設計書の「機能要件」のシートで案を読み、残す原則を選ぶ。機能要件の原本の `status` を `採用` にする。選ばなかった案は行を消し、`principles_retired` に番号と理由（例: 選ばなかった）を書く（番号の欠けは凍結の前に止まる）。
4. 原則の文を直した・消したときは、もう一度 `/pj --until design --mode 改訂` を打つ。担当が、直した原則に関わる設計・テストを確かめ直す。
5. 仕様書を凍結する。

</div>

<div class="auto" markdown="1">

誰が・いつ・何のためには、業務フローと業務要件から引かれる。回答の無い決めに基づく原則は「開発側の仮置き（発注元の回答待ち）」と出て、回答が入ると表示が変わる。足りない物（FA1）・番号と根拠の誤り（FA2）・確かめ方の無い原則（FA3）は、凍結の前に止まる。人が選んだ原則が 1 つも無い機能は、凍結の検査で 1 行ずつ知らせる（止めない）。業務の名前を書かない案件では、文書も検査も変わらない。

</div>

<div class="check" markdown="1">

- 原則が、どう作るかでなく、何を守るかの文になっているか
- 「守る原則（案）」が残っていないか（人が選ぶと「守る原則」になる）
- 原則を後から変えるときは、番号を変えずに文を直す。やめるときは欠番にする

</div>

<details class="note" markdown="1">
<summary>補足: 凍結の後に変わったものを見るコマンド</summary>

| コマンド | 出すもの |
|---|---|
| `uv run python tools/function_anchor.py show FN-001` | 凍結した版の機能要件（守る原則と確かめ方つき） |
| `uv run python tools/function_anchor.py diff` | 凍結の後に、目的・原則・決まりが変わった機能と、案と採用が入れ替わった原則・範囲から外した業務（FA4。知らせるだけ） |

</details>

### 仕様書の承認と凍結

<p class="scene" markdown="1">場面: 設計の PR を読み終え、マージできる状態になった。</p>

<div class="steps" markdown="1">

1. 凍結の範囲（全部か feature ごとか）を決める。
2. 設計の PR のブランチで `spec_check.py --release spec` を回し、エラーを 0 件にする。高は直す。中は直すか、[残す理由](./runbook.md#s-設計を承認して-仕様書を凍結する)を書いて人が承認する。
3. 通ったら `--record-gate spec/vN` でゲートの記録を足し、同じ PR に push してからマージする。記録の後に設計を直したら、2 からやり直す。
4. PM と業務の担当の承認を受けて、Actions の `spec-release` を、版の番号を入れて実行する（タグ `spec/vN`）。
5. 一部だけ先に凍結するときは、入力 `features` に、レビューを済ませた feature を空白区切りで書く（空なら全部）。検査は、凍結する feature（前の版の分を含む）に関わる指摘だけで止める。ほかの feature の指摘と PJ の管理（WBS・見積もりなど）の指摘は警告に下げる。手元では `spec_check.py --release spec --features sales/order` で先に確かめられる。

</div>

<div class="auto" markdown="1">

承認すると仕様書が凍結される。版は積み上げで、タグの本文の `features:` 行に凍結済みの feature が残る。実装のループは自分の feature が凍結済みの版しか読まず、無ければ止まる。

</div>

<div class="check" markdown="1">

- 凍結の範囲。設計と実装を重ねる日程では、feature ごとに先に凍結してよい（部分の凍結）

</div>

<details class="note" markdown="1">
<summary>補足: ターミナルから打つコマンド</summary>

```bash 案件のリポジトリ（設計の PR のブランチ）
uv run python tools/spec_check.py --release spec
uv run python tools/spec_check.py --release spec --record-gate spec/v1
git add docs/00-project/gate-log.yaml
git commit -m "docs: 設計の承認の記録（spec/v1）"
git push origin HEAD
```

PR の「Files changed」に `docs/00-project/gate-log.yaml` があることを見る。無いままマージすると、承認の記録が `main` に入らない。あれば「Ready for review」を押し、マージする。

PM と業務の担当が承認したら、Actions の `spec-release` を動かす。検査に通っただけでは、承認ではない。

```bash 案件のリポジトリ（マージの後）
gh workflow run spec-release -f version=1                                  # 全部を凍結
gh workflow run spec-release -f version=1 -f features="sales/order sales/shipment"   # 受注と出荷だけ先に凍結
gh workflow run spec-release -f version=2                                  # 残りを含めて全部を凍結
```

</details>

### 2 回目以降（改訂）

<p class="scene" markdown="1">場面: 問合せの回答・議事録・上流の版の更新が来た。</p>

<div class="steps" markdown="1">

1. `/pj` の入口で「改訂」を選ぶ。
2. 回答のファイル（Excel）か議事録のパスを渡す。
3. 出た影響の範囲と PR を確かめ、マージする。

</div>

```claude 案件のリポジトリ
/pj --mode 改訂 --input {問合せの回答のファイル}.xlsx
```

<div class="auto" markdown="1">

1. 回答から決定の記録（`docs/00-project/decisions.yaml`、`DC-NNN`）を起こす
2. `tools/impact.py` で、変わった ID と影響する範囲を出す
3. 影響する範囲のチームだけを、要件 → 設計 → テスト → 実装 → インフラの順に回す

</div>

「FN-012 の扱いはいつ誰が何を根拠に決めたか」は、FN-012 の `decided_by` → DC → DC の `basis`（問合せの回答）の順にたどれる。

<details class="note" markdown="1">
<summary>補足: 影響の範囲を手元で出すコマンド</summary>

```bash 案件のリポジトリ
uv run python tools/impact.py                         # 前回の設計チームが読んだ要件の版から何が変わり、どこに響くか
uv run python tools/impact.py --from req/v1           # タグかコミットを指定して比べる
uv run python tools/impact.py --ids FN-012 --json     # 指定した ID から下流をたどる
uv run python tools/impact.py --stage 設計 --record   # 確かめる段の要確認の組を出し、影響の記録（docs/00-project/impact-reviews.yaml）に足す
uv run python tools/impact.py confirm "FN-012>specs/unit/main/rl-01.yaml" --by <呼び名> --result 直した   # 組を確認済にする
```

確認済の組が要確認に戻るのは、組の下流の文書の段より前の段にある起点の行の中身（注記の欄を除く）が、確認済にした時から変わったときだけである。設計の組（機能一覧・決定表など）は決定・要件の行、受け入れの組と単体テスト仕様の組は設計の行までを見る（受け入れのシナリオは ID の行を持たないので、シナリオの変更では戻らない）。比べ直すのは `--stage … --record` で段を回したときで、どの段を回しても、記録の確認済の組を全部、今の原本と比べる。変更を取り下げて元に戻した・起点の行を消した・ID を付け替えたときも戻る（下流は前の変更に合わせたままのため）。名前の対応表（`docs/00-project/renames.yaml`）で説明できる言い換えだけ・注記の欄だけの変化では戻らない。要確認と「後の段で確かめる」の組は、確認するまで段を回すたびに出力に出る（起点に出ない組も出る）。要件と同じ ID を設計の機能一覧が持つとき、設計の行だけを直すと、設計の組は戻らず、受け入れの組は要確認に戻る。単体テスト仕様の組は、設計の段を回すと「後の段で確かめる」に、受け入れか単体テスト仕様の段を回すと要確認に戻る。回す段より前の段の組（受け入れの段を回したときの設計の組など）は要確認に戻る。何も変えずに段を替えて回し直しても戻らない。

決定（`decisions.yaml` の DC）の行を変えても、下流の組は出ない（下流は決定を根拠の欄でしか指さず、根拠の参照はたどらない）。`--stage` の出力に affects の先の ID が出るので、その ID を `--ids` で起点に足して下流を確かめる。

</details>

### 追加開発（合意した後の変更の要求）

変更の番号（`CR-NNN`）1 つから、理由・前と後・影響・承認・反映した版までたどれる。人がするのは承認だけで、ほかは担当が進める。

1. 変更管理台帳に起こす。機能の決まりや原則が変わる件は、担当が中身のファイルを作る。

   ```bash
   uv run python tools/change_log.py draft --cr CR-001 --at FN-010:rules:2   # 前の文を原本から写した雛形
   uv run python tools/change_log.py draft --cr CR-002 --at FN-010:principles:1   # 守る原則を変える件は、原則の前と後も書く
   uv run python tools/change_log.py show CR-001                             # 理由・前と後・影響・承認・反映した版
   ```

2. 変更管理台帳の Excel（「CR-001 の中身」のシート）を発注元に見せ、日程と費用を合意する。
3. **人が** GitHub の Actions の「変更の承認」（`change-approve`）を、受託側と発注元で 1 回ずつ実行する。**1 本目を main に入れてから、2 本目を実行する**（1 本目の PR が開いている間は、理由を出して断る）。断るときも同じ画面で「却下」を選ぶ。
4. 担当が決定の記録・原本・影響の確認・凍結・実装の順に進め、台帳に反映した版を書く。影響の確認が終わったら記録を残す。記録が無いと凍結が止まる。

   ```bash
   uv run python tools/change_log.py reviewed CR-001 --by 設計の担当
   ```

承認が main に入る前に中身を原本へ移すと検査が止め（CH11）、承認した変更が原本に入っていなければ凍結もフェーズの締めも止まる（CH12）。

**main に入った承認と却下は動かない**。承認の欄・費用・日程・契約の扱い・中身を後から変えると、検査が止める（CH13）。

| したいこと | 方法 |
|---|---|
| 承認した中身や費用を直す | 新しい番号で起こし、中身の `withdraws` に前の番号を書いて承認を受ける |
| 承認した変更をやめる | 同じ。もう原本に入っていれば、前と後を逆にした変更も書く |
| 次より後の版に入れる | 台帳の `target_version` に版（`spec/v3`）を書く。その前の凍結は止まらない |
| 前から手で書いてきた台帳を使う | そのままでよい。中身のファイルが無く、main にある件は、書いてある判断を読む |

承認の欄が変わる PR は、「変更の承認」が出した物でなければ CI が止める。承認の PR を発注元と受託側の責任者に必ず見せるには、GitHub の枝の保護で main に「コードオーナーのレビューを必須にする」を入れる。入れないと `CODEOWNERS` の行は効かない。

## チームの構成図

段ごとに設計を書き、要件からの抜けと、実装できる細かさかを別の担当が確かめる。最後に人が承認し、実装が読む版を固定する。

<p class="fig"><a href="./img/team-design.svg"><img src="./img/team-design.svg" alt="設計チームが、要件の原本から段ごとに設計を書き、点検とレビューを通して、人の承認で凍結する流れの図" style="width:100%;height:auto"></a></p>

図をクリックすると原寸で開く。

## 入口のコマンド

| コマンド | いつ | 備考 |
|---|---|---|
| 「進めて」 | 要件定義の後 | 案件リードが、入口の確かめ・WBS の仮の行・設計チームの順に回す |
| `/pj`（範囲: 設計まで） | 案件の最初 | PJ 管理・要件定義から設計まで続けて回す |
| `/design-team [--mode 初回 / 改訂 / 続き] [--limit 分]` | 設計チームだけを直に呼ぶ | WBS の仮の行は作らない |
| `/pj --mode 改訂` | 改訂 | 回答・議事録が来たとき（下の「2 回目以降（改訂）」） |
| `gh workflow run spec-release` | 承認 | 仕様書を凍結する |
| `uv run python tools/change_log.py draft --cr CR-001 --at FN-010:rules` | 追加開発 | 変更の中身のファイルの雛形を作る |
| Actions の「変更の承認」（`change-approve`） | 追加開発 | 変更 1 件の承認を記録する（人が起動する） |

## 段と担当

| 段 | 担当 | 出すもの |
|---|---|---|
| 1 方式と技術 | `system-architect`・`infra-planner` | 方式・確定した技術スタック・インフラ設計 |
| 2 データと構造 | `data-architect`・`module-designer`・`interface-designer` | エンティティ・CRUD・モジュール・外部 IF・API |
| 3 機能と画面 | `function-designer`・`ux-designer` | 機能・決定表・画面。先に `ux-designer` 1 人が画面の型ごとに 1 本を書き、共通の部品を決めてから、残りを並べて書く |
| 4 仕様とテスト | `spec-writer`・`test-designer` → `spec-challenger` | シナリオ（Gherkin）・単体から総合までのテストの仕様。`spec-challenger` が抜けを探す |
| 5 図解 | `doc-visualizer` | 章ごとの図・生成した文書 |
| 6 要件からの抜けの点検 | `spec-challenger` | 要件ごとに当たる設計があるか（`tools/design_trace.py --gaps`） |
| 7 実装できるかの点検 | `spec-challenger` | 機能ごとに、実装に要る決めがあるか（`tools/design_trace.py --impl`） |
| レビュー | `design-reviewer`（観点ごとに採点。0.85 以上で合格） | データ・セキュリティ・テストのしやすさ・図と詳細・技術スタックと非機能・画面の揃い |

点検で見つかった抜けは、その段の担当が直す。書いてよい場所・止める操作などの守り（hooks）は、どのチームも同じである（[hooks の一覧](./guide-ops.md#s-hooks-の一覧)）。

## 作る成果物

| 出すもの | 場所 |
|---|---|
| 方式・確定した技術スタック | `docs/02-design/00-architecture/` |
| 機能・バッチ・画面・帳票・外部 IF・CRUD・モジュール | `docs/02-design/01-functions/`〜`05-modules/` |
| AI が読む設計書（エンティティ・API・画面・決定表） | `specs/design/main/` |
| シナリオ（Gherkin）と単体テスト仕様 | `specs/features/`・`specs/unit/` |
| インフラ設計（`infra-planner`。環境一覧・ネットワークと通信の許可・構成・権限と秘密情報と暗号・監視・バックアップ・デプロイの流れ・コストの見積） | `docs/02-design/07-infra/infra-design.yaml` → インフラ設計書 DOC-I02・環境一覧 DOC-I11・パラメータシート DOC-I12（`deliverables/30-設計/31-基本設計/`） |

文書（`deliverables/`）では、次を作る。

| ID | 名前 |
|---|---|
| `DOC-D01` | 方式設計書 |
| `DOC-D02` | モジュール設計書（詳細設計） |
| `DOC-D03` | 基本設計書（業務ごとに 1 ファイル。HTML は業務の一覧） |
| `DOC-D11`〜`DOC-D18` | 機能一覧・バッチ一覧・画面一覧・帳票一覧・外部 IF 一覧・API 一覧・エンティティ一覧・CRUD マトリックス |
| `DOC-D19` | テーブル一覧 |
| `DOC-D21`〜`DOC-D26` | 機能・バッチ・画面・帳票・IF の詳細設計書・テーブル定義書（1 件 1 ファイル） |
| `DOC-T03`・`DOC-T08`・`DOC-T10` | 内部結合テスト仕様書・外部結合テスト仕様書・総合テスト仕様書（段は原本で決まる: `integration-tests.yaml`・`external-tests.yaml`・`system-tests.yaml`） |
| `DOC-T09` | 受入テスト仕様書（原本 `06-tests/acceptance-tests.yaml` があるときだけ） |
| 単体テスト仕様書 | 1 機能 1 ファイル（`DOC-T04`） |
| `DOC-I02`・`DOC-I11`・`DOC-I12` | インフラ設計書・環境一覧・パラメータシート |
| `DOC-D04`・`DOC-D10`・`DOC-D27` | 移行設計書・データ移行の対応表・移行ツール詳細設計書（[マイグレーションチーム](./guide-migration.md)と関係する） |

## 見本

見本は、試しの案件（架空の医療機器の卸の販売管理。公開リポジトリ）の成果物である。HTML は[試しの案件のサイト](https://sas-sasao.github.io/growthnow-trial-app/)、ほかは GitHub のファイル画面で開く。

| ID | 名前 | 見本 |
|---|---|---|
| `DOC-D01` | 方式設計書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D01_%E6%96%B9%E5%BC%8F%E8%A8%AD%E8%A8%88%E6%9B%B8/DOC-D01_%E6%96%B9%E5%BC%8F%E8%A8%AD%E8%A8%88%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D01_%E6%96%B9%E5%BC%8F%E8%A8%AD%E8%A8%88%E6%9B%B8/DOC-D01_%E6%96%B9%E5%BC%8F%E8%A8%AD%E8%A8%88%E6%9B%B8.pptx) |
| `DOC-D03` | 基本設計書（業務の一覧） | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D03_%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88%E6%9B%B8/DOC-D03_%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88%E6%9B%B8_%E6%A5%AD%E5%8B%99%E3%81%AE%E4%B8%80%E8%A6%A7.html) |
| `DOC-D03` | 基本設計書（受注） | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D03_%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88%E6%9B%B8/BP-01_%E5%8F%97%E6%B3%A8.xlsx) |
| `DOC-D11` | 機能一覧 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D11_%E6%A9%9F%E8%83%BD%E4%B8%80%E8%A6%A7/DOC-D11_%E6%A9%9F%E8%83%BD%E4%B8%80%E8%A6%A7.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D11_%E6%A9%9F%E8%83%BD%E4%B8%80%E8%A6%A7/DOC-D11_%E6%A9%9F%E8%83%BD%E4%B8%80%E8%A6%A7.xlsx) |
| `DOC-D13` | 画面一覧 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D13_%E7%94%BB%E9%9D%A2%E4%B8%80%E8%A6%A7/DOC-D13_%E7%94%BB%E9%9D%A2%E4%B8%80%E8%A6%A7.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D13_%E7%94%BB%E9%9D%A2%E4%B8%80%E8%A6%A7/DOC-D13_%E7%94%BB%E9%9D%A2%E4%B8%80%E8%A6%A7.xlsx) |
| `DOC-D17` | エンティティ一覧 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D17_%E3%82%A8%E3%83%B3%E3%83%86%E3%82%A3%E3%83%86%E3%82%A3%E4%B8%80%E8%A6%A7/DOC-D17_%E3%82%A8%E3%83%B3%E3%83%86%E3%82%A3%E3%83%86%E3%82%A3%E4%B8%80%E8%A6%A7.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D17_%E3%82%A8%E3%83%B3%E3%83%86%E3%82%A3%E3%83%86%E3%82%A3%E4%B8%80%E8%A6%A7/DOC-D17_%E3%82%A8%E3%83%B3%E3%83%86%E3%82%A3%E3%83%86%E3%82%A3%E4%B8%80%E8%A6%A7.xlsx) |
| `DOC-D18` | CRUD マトリックス | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D18_CRUD%E3%83%9E%E3%83%88%E3%83%AA%E3%83%83%E3%82%AF%E3%82%B9/DOC-D18_CRUD%E3%83%9E%E3%83%88%E3%83%AA%E3%83%83%E3%82%AF%E3%82%B9.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D18_CRUD%E3%83%9E%E3%83%88%E3%83%AA%E3%83%83%E3%82%AF%E3%82%B9/DOC-D18_CRUD%E3%83%9E%E3%83%88%E3%83%AA%E3%83%83%E3%82%AF%E3%82%B9.xlsx) |
| `DOC-D19` | テーブル一覧 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/32-%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88/DOC-D19_%E3%83%86%E3%83%BC%E3%83%96%E3%83%AB%E4%B8%80%E8%A6%A7/DOC-D19_%E3%83%86%E3%83%BC%E3%83%96%E3%83%AB%E4%B8%80%E8%A6%A7.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/32-%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88/DOC-D19_%E3%83%86%E3%83%BC%E3%83%96%E3%83%AB%E4%B8%80%E8%A6%A7/DOC-D19_%E3%83%86%E3%83%BC%E3%83%96%E3%83%AB%E4%B8%80%E8%A6%A7.xlsx) |
| `DOC-D21` | 機能詳細設計書（受注登録） | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/32-%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88/DOC-D21_%E6%A9%9F%E8%83%BD%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88%E6%9B%B8/FN-001_%E5%8F%97%E6%B3%A8%E7%99%BB%E9%8C%B2%EF%BC%88%E5%96%B6%E6%A5%AD%E4%BA%8B%E5%8B%99%EF%BC%89.xlsx) |
| `DOC-D23` | 画面詳細設計書（受注登録） | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/32-%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88/DOC-D23_%E7%94%BB%E9%9D%A2%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88%E6%9B%B8/SC-01_%E5%8F%97%E6%B3%A8%E7%99%BB%E9%8C%B2%EF%BC%88%E5%96%B6%E6%A5%AD%E4%BA%8B%E5%8B%99%EF%BC%89.xlsx) |
| `DOC-T03` | 内部結合テスト仕様書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/40-%E3%83%86%E3%82%B9%E3%83%88/42-%E5%86%85%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88/DOC-T03_%E5%86%85%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8/DOC-T03_%E5%86%85%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/40-%E3%83%86%E3%82%B9%E3%83%88/42-%E5%86%85%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88/DOC-T03_%E5%86%85%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8/DOC-T03_%E5%86%85%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8.xlsx) |
| `DOC-T08` | 外部結合テスト仕様書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/40-%E3%83%86%E3%82%B9%E3%83%88/43-%E5%A4%96%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88/DOC-T08_%E5%A4%96%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8/DOC-T08_%E5%A4%96%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/40-%E3%83%86%E3%82%B9%E3%83%88/43-%E5%A4%96%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88/DOC-T08_%E5%A4%96%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8/DOC-T08_%E5%A4%96%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8.xlsx) |
| `DOC-T04` | 単体テスト仕様書（受注登録） | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/40-%E3%83%86%E3%82%B9%E3%83%88/41-%E5%8D%98%E4%BD%93%E3%83%86%E3%82%B9%E3%83%88/DOC-T04_%E5%8D%98%E4%BD%93%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8/FN-001_%E5%8F%97%E6%B3%A8%E7%99%BB%E9%8C%B2%EF%BC%88%E5%96%B6%E6%A5%AD%E4%BA%8B%E5%8B%99%EF%BC%89.xlsx) |
| `DOC-I02` | インフラ設計書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-I02_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E8%A8%AD%E8%A8%88%E6%9B%B8/DOC-I02_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E8%A8%AD%E8%A8%88%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-I02_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E8%A8%AD%E8%A8%88%E6%9B%B8/DOC-I02_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E8%A8%AD%E8%A8%88%E6%9B%B8.pptx) |

`DOC-D21`・`DOC-D23`・`DOC-T04` は、1 件 1 ファイルのうちの 1 つである。

## 確かめていないこと

- 部分の凍結で、凍結する feature に関わる指摘を取りこぼさないか（`@FN` のタグからたどる）。`spec-release` で一部の feature を凍結すること自体は、試しの案件で 3 回動いた
- 「進めて」から設計の凍結までを、1 つの案件で通して回すこと
- 「変更の承認」（`change-approve`）を GitHub の上で起動すること（手元で、記録の中身と断る条件だけを試した）

<details class="history" markdown="1">
<summary>経緯（いつ、誰の指摘で決めたか）</summary>

- この頁は、旧 実行手順書から分割した（2026-12-21）
- テストの点検: 2026-12-21 オーナー指摘「テストも同様だよ！」
- クラウドの構成図の原本が無いと I4 のエラーにする（2026-12-21）

</details>
