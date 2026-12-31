# マイグレーションチーム

マイグレーションチーム（`/mig-team`）は、既存システムを置き換える案件で使う。現行のソースを読み、何があるか（現行資産一覧）と、何をしているか（現行仕様書）をまとめる。

**この頁で分かること**: 現行のソースの渡し方、調査から復元までの進め方、人が決めること。

- 現行のソースは、案件のリポジトリに入れない。手元のフォルダに置いたまま読む
- 根拠の無いことは書かない。問合せにして、現行を知る人に答えてもらう
- 今動くのは、調査・解析・復元の 3 つである。残りは打っても飛ばされる（[段と担当](#s-段と担当)）

| 項目 | 内容 |
|---|---|
| 対象 | 汎用版（版は[改版履歴](./changelog.md)） |
| 読む人 | 既存システムの置き換え案件（案件の型 migration）を始める PM |
| 関連 | [要件定義チーム](./guide-req.md)・[設計チーム](./guide-design.md)・[後でやることと決定](./backlog.md) |

## このチームでできること

- 現行のソースの一式を道具で数え、現行資産一覧（`DOC-R14`）を作る（`tools/legacy_scan.py`。数えるところに AI を使わない）
- 現行の仕様を 1 文ずつ根拠つきで復元し、現行仕様書（`DOC-R05`）を作る
- まとまりごとの方式（作り直し・リホストなど）の候補と根拠を出す。決めるのは人である

移行計画書は[要件定義チーム](./guide-req.md)、移行設計書・データ移行の対応表・移行ツール詳細設計書は[設計チーム](./guide-design.md)が作る。

## PM が見る要点

| 見る点 | 内容 |
|---|---|
| いつ回すか | `project.yaml` の `project_type` が `migration` のとき。要件定義の前に、調査・解析・復元の順に回す |
| 次へ進む条件 | 段ごとの終わりの条件（下の「段と担当」）を満たす。PM はドラフトの PR を読む |
| PM が判断する所 | 現行資産の受け取りの範囲・まとまりごとの方式・資産の凍結の時点・unknown の回答・切り替えの判断 |

## 担当者の早見表

| やりたいこと | コマンド・操作 | この頁の節 |
|---|---|---|
| 移行計画書を作る | `/req-team` | [このチームでできること](#s-このチームでできること) |
| 移行設計書・データ移行の対応表を作る | `/design-team` | [手順](#s-手順) |
| 現行資産を解析する・仕様を復元する | `/mig-team` | [手順](#s-手順) |
| 移行を照合する SQL を作る | **案（未実装）** | [作る成果物](#s-作る成果物) |
| トレーサビリティマトリックスを作る | 原本があれば `render.py` が Excel と HTML を出す。`/mig-team` が原本を埋める段は**案（未実装）** | [作る成果物](#s-作る成果物) |
| 未決の事項を確かめる | — | [決まっていないこと](#s-決まっていないこと) |

## 手順

<p class="scene" markdown="1">場面: 既存システムの置き換え案件で、現行の資産と仕様を押さえる。</p>

<div class="steps" markdown="1">

1. `/new-project` で、案件の型を `migration` にする。混在の案件は `project.yaml` の `scopes` にまとまりごとの型を書く。
2. 現行のソースの一式を、案件のリポジトリの**外**に置く。
3. `/mig-team --mode 調査 --source {パス}` で、調査と方式の材料を出す。まとまりごとの方式は人が決め、`scopes` の `method` と決定の記録に書く。
4. `--mode 解析`、`--mode 復元` の順に回し、ドラフトの PR を読む。

</div>

```claude 案件のリポジトリ
/mig-team --mode 解析 --source {現行資産のパス}
```

<div class="auto" markdown="1">

- 入口の確かめ（`tools/mig_entry.py`）。案件の型がスクラッチか未定、現行資産のパスが無いか案件のリポジトリの中なら、理由を出して止まる
- 資産の種類・行数・呼び先と呼び元を数える。人が書いた項目と ID は、作り直しても残る
- 現行の仕様は 1 行 1 文で、資産の ID とファイルの行の範囲を根拠に持つ。根拠の無いことは問合せに回す

</div>

<div class="check" markdown="1">

- ソースの本文・接続の文字列・パスワード・データの実際の値が原本に写っていないか（`spec_check` の LG2・LG5 と `legacy_scan.py --check`。機械で当たらない形は[後でやることの 170](./backlog.md)）
- 復元していない所の率と、復元しない資産の理由。率が低い業務は、根拠の行の引き方を読む

</div>

## チームの構成図

現行のソースはリポジトリの外に置いたまま読み、根拠つきの原本 2 つだけを案件に残す。検査を通った原本は、次のチームがそのまま使う。人は、まとまりごとの方式を決め、PR を読み、分からないことに答える。

<p class="fig"><a href="./img/team-migration.svg"><img src="./img/team-migration.svg" alt="マイグレーションチームが、現行のソースから現行資産一覧と現行仕様書を作る流れの図" style="width:100%;height:auto"></a></p>

図をクリックすると原寸で開く。

## 入口のコマンド

| コマンド | 備考 |
|---|---|
| `/mig-team [--mode 調査 / 解析 / 復元 / 材料 / 照合 / 移行 / 改訂 / 続き] [--source 現行資産のパス] [--limit 分]` | 打ったときだけ動く。`--mode` が無ければ、実行の記録を見て次の段を提案する |
| `/new-project`（案件の型 `migration`） | 案件のリポジトリを作る（[はじめに](./guide-start.md)） |

## 段と担当

| 段（モード） | 担当 | 段の終わりに見ること | 道具 |
|---|---|---|---|
| 0 調査と方式の材料（調査） | `legacy-analyst` | まとまりごとに方式の候補と根拠がある。人が方式を決めた | `tools/mig_entry.py`（入口の確かめ） |
| 1 現行資産の解析（解析） | `legacy-analyst` | 全部の行に業務の名前か unknown がある。ソースの写しが無い（LG1・LG2 が 0 件） | `tools/legacy_scan.py --write`・`--check` |
| 2 現行仕様の復元（復元） | `legacy-analyst` | 対象の資産の全部に、復元の行か復元しない理由がある（LG3・LG4 が 0 件）。復元していない所の率を PR に書く | `tools/legacy_scan.py --coverage --write` |
| 3 対応表・踏襲の材料、4 非互換と変換の材料（材料） | `migration-mapper`・`legacy-analyst` | — | 未実装 |
| 5 照合の旧の側の材料、6 現新比較（照合） | `migration-mapper`・`legacy-analyst` | — | 未実装 |
| 7 切り替えの材料（移行） | `legacy-analyst`・`migration-mapper` | — | 未実装 |

- 書いてよい場所・止める操作などの守り（hooks）は、どのチームも同じである（[hooks の一覧](./guide-ops.md#s-hooks-の一覧)）。
- 受け持ち: マイグレーションチームは現行（現行資産・現行仕様）、要件定義チームは次のシステムを受け持つ。移行計画書は要件定義チームの `migration-planner` が書く
- 方式（リホスト・作り直し・置き換え・版上げ）ごとに、回す段と絞り方が変わる（Skill `mig-team` の表）

## 作る成果物

| 成果物 | 状態 |
|---|---|
| 現行資産一覧（`DOC-R14`。`legacy-assets.yaml`、`LA-NNN`） | 今ある（Excel と HTML） |
| 現行仕様書（`DOC-R05`。`legacy-spec.yaml`） | 今ある（Excel と HTML） |
| ほかの引き継ぎの文書（`DOC-R06`・`R16`・`P17`・`D05`・`D06`・`T05`・`T11`） | 目録にはある。原本を作る道具は未実装 |
| 移行の照合の SQL | 未実装。まとまりごとの件数・金額の合計・キーの突き合わせ（127） |
| トレーサビリティマトリックス（`DOC-R15`。`traceability.yaml`） | 原本から Excel と HTML を作る道具は今ある（現行の機能 → 新しい要件まで）。`/mig-team` が原本を埋める段と、設計・テスト・データ移行までつなぐ所は未実装（128） |
| 次期のプログラム一覧 | 未実装。モジュールで集計できる形（135） |

## 決まっていないこと

- 試しの題材。候補は公開のリポジトリ（aws-samples/aws-mainframe-modernization-carddemo。Apache-2.0）で、まだ回していない
- 未実装の段を作る順。[後でやることと決定](./backlog.md)の 126・127・128・135 にある

## 見本

マイグレーションチームが作った見本は無い。下は、要件定義チームと設計チームが作った移行の成果物である。

見本は、試しの案件（架空の医療機器の卸の販売管理。公開リポジトリ）の成果物である。HTML は[試しの案件のサイト](https://sas-sasao.github.io/growthnow-trial-app/)、ほかは GitHub のファイル画面で開く。

| ID | 名前 | 見本 |
|---|---|---|
| `DOC-P03` | 移行計画書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/60-%E7%A7%BB%E8%A1%8C/DOC-P03_%E7%A7%BB%E8%A1%8C%E8%A8%88%E7%94%BB%E6%9B%B8/DOC-P03_%E7%A7%BB%E8%A1%8C%E8%A8%88%E7%94%BB%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/60-%E7%A7%BB%E8%A1%8C/DOC-P03_%E7%A7%BB%E8%A1%8C%E8%A8%88%E7%94%BB%E6%9B%B8/DOC-P03_%E7%A7%BB%E8%A1%8C%E8%A8%88%E7%94%BB%E6%9B%B8.pptx) |
| `DOC-D04` | 移行設計書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D04_%E7%A7%BB%E8%A1%8C%E8%A8%AD%E8%A8%88%E6%9B%B8/DOC-D04_%E7%A7%BB%E8%A1%8C%E8%A8%AD%E8%A8%88%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D04_%E7%A7%BB%E8%A1%8C%E8%A8%AD%E8%A8%88%E6%9B%B8/DOC-D04_%E7%A7%BB%E8%A1%8C%E8%A8%AD%E8%A8%88%E6%9B%B8.pptx) |
| `DOC-D10` | データ移行の対応表 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D10_%E3%83%87%E3%83%BC%E3%82%BF%E7%A7%BB%E8%A1%8C%E3%81%AE%E5%AF%BE%E5%BF%9C%E8%A1%A8/DOC-D10_%E3%83%87%E3%83%BC%E3%82%BF%E7%A7%BB%E8%A1%8C%E3%81%AE%E5%AF%BE%E5%BF%9C%E8%A1%A8.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D10_%E3%83%87%E3%83%BC%E3%82%BF%E7%A7%BB%E8%A1%8C%E3%81%AE%E5%AF%BE%E5%BF%9C%E8%A1%A8/DOC-D10_%E3%83%87%E3%83%BC%E3%82%BF%E7%A7%BB%E8%A1%8C%E3%81%AE%E5%AF%BE%E5%BF%9C%E8%A1%A8.xlsx) |
| `DOC-D27` | 移行ツール詳細設計書（取り込み用の置き場への読み込み） | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/32-%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88/DOC-D27_%E7%A7%BB%E8%A1%8C%E3%83%84%E3%83%BC%E3%83%AB%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88%E6%9B%B8/MIG-01_%E5%8F%96%E3%82%8A%E8%BE%BC%E3%81%BF%E7%94%A8%E3%81%AE%E7%BD%AE%E3%81%8D%E5%A0%B4%E3%81%B8%E3%81%AE%E8%AA%AD%E3%81%BF%E8%BE%BC%E3%81%BF.xlsx) |

## 確かめていないこと

- `/mig-team` を、実際の案件や公開の題材で通して回すこと。試しの案件は新しく作る案件で、`/mig-team` を回していない
- 上の見本の移行は架空で、実在の現行システムでは試していない

<details class="history" markdown="1">
<summary>経緯（いつ決めたか）</summary>

- この頁は 2026-12-21 に作り、2026-12-23 に最初の版の実装に合わせた
- 図と文を、今ある段だけに合わせて書き直した（2027-01-01）

</details>
