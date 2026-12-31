# マイグレーションチーム（最初の版）

> **0.7.0 で入ったのは、現行資産の解析（段 0・1）と現行仕様の復元（段 2）まで。** 段 3 以降（対応表・非互換・照合・現新比較・切り替えの材料）は未実装で、下の案のままである。

この頁は、既存システムの置き換え案件で、現行のシステムを引き継ぐ部分の材料を作るマイグレーションチーム（`/mig-team`）の頁である。

| 項目 | 内容 |
|---|---|
| 対象 | 汎用版（版は[改版履歴](./changelog.md)） |
| 読む人 | 既存システムの置き換え案件（案件の型 migration）を始める PM |
| 関連 | [要件定義チーム](./guide-req.md)・[設計チーム](./guide-design.md)・[後でやることと決定](./backlog.md) |

## このチームでできること

今ある（0.7.0。`/mig-team`）:

- 現行のソースの一式を数え、現行資産一覧（`DOC-R14`）を作る（`tools/legacy_scan.py`。AI を使わない）
- 現行の仕様を根拠つきで復元し、現行仕様書（`DOC-R05`）を作る

今ある（要件定義・設計チームが作る移行まわりの成果物）:

- 移行計画書（`DOC-P03`）・移行設計書（`DOC-D04`）・データ移行の対応表（`DOC-D10`）・移行ツール詳細設計書（`DOC-D27`）

決まっている案（未実装）:

- 移行設計と対応表から、まとまりごとの件数・金額の合計・キーの突き合わせの SQL を作る（127）
- 現行の機能 1 つにつき 1 行で、移す・変える・捨てる・足すを要件定義の段で決め、新しい要件・設計・テスト・データ移行の対応表まで ID でつなぐトレーサビリティマトリックスを作る（128）
- 実装まで完了した時点で、次期のプログラム一覧を作る（135。現行の分は現行資産一覧にある）

## PM が見る要点

| 見る点 | 内容 |
|---|---|
| いつ回すか | 案件の型が `migration` のとき。要件定義の前と、要件定義と設計の間に `/mig-team` を回し、要件定義チームと設計チームも回す |
| 次へ進む条件 | 段ごとの終わりの条件（下の「段と担当」）。ドラフトの PR を人が確かめる |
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
3. `/mig-team --mode 調査 --source {パス}` で、調査と方式の材料を出す。まとまりごとの方式は人が確定する。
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

移行計画書は[要件定義チーム](./guide-req.md)、移行設計書・データ移行の対応表は[設計チーム](./guide-design.md)の手順で作る。

## チームの構成図

下の図は 0.7.0 より前の案の形で、描き直していない。入口の Skill、段ごとの担当（model つき）、道具と検査、hooks、成果物、人がかかわる所を 1 枚にした。数は 担当 2・Skill 1・hooks 9・道具 5（うち案 2）・案の担当 1・担当が未決の段 3。拾った元は、案件のリポジトリの雛形（`payload/`・`payload-infra/`）の `.claude/skills/`・`.claude/agents/`・`.claude/hooks/`・`tools/`。実線は今ある担当・道具、破線は作る予定のもの（案）。

<p class="fig"><a href="./img/team-migration.svg"><img src="./img/team-migration.svg" alt="マイグレーションチームの構成（今ある部分と案）の図" style="width:100%;height:auto"></a></p>

色の意味は全部の図でそろえてある（青 = 入口・段、緑 = 担当・チーム、橙 = 道具・検査、紫 = hooks、赤 = 人、灰 = 成果物）。破線は案（未実装）。◆ は model が opus の担当。図をクリックすると原寸で開く。

## 入口のコマンド

| コマンド | 状態 |
|---|---|
| `/mig-team [--mode 調査\|解析\|復元\|…] [--source 現行資産のパス]` | 今ある（打ったときだけ動く）。段 3 以降のモードは「未実装」と知らせて飛ばす |
| `/new-project`（案件の型 `migration`） | 今ある。[はじめに](./guide-start.md) |

## 段と担当

| 段 | 担当 | 状態 |
|---|---|---|
| 0 調査と方式の材料 | `legacy-analyst` | 今ある |
| 1 現行資産の解析 | `legacy-analyst` | 今ある |
| 2 現行仕様の復元 | `legacy-analyst` | 今ある |
| 3 対応表の現行の列・踏襲の材料 | `migration-mapper`・`legacy-analyst` | 未実装 |
| 4 非互換と変換の材料 | `migration-mapper` | 未実装 |
| 5 照合の旧の側の材料 | `migration-mapper` | 未実装 |
| 6 現新比較 | `legacy-analyst` | 未実装 |
| 7 切り替えの材料 | `legacy-analyst`・`migration-mapper` | 未実装 |

- 受け持ち: マイグレチームは現行部分（現行資産・現行仕様）が主、要件定義チームは次期システムが主（オーナー決定）
- 担当は要件定義チームから移さない（`migration-planner` は両方のチームで使う）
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

- 切り替えの判断の担当（未決）
- 共同の成果物（例: コンペア方針）の、どちらのチームが主で何を出すか
- 試しの題材: 候補は aws-samples/aws-mainframe-modernization-carddemo（Apache-2.0）。補欠は mybatis/jpetstore-6。決めていない
- 照合の道具（`mig_verify.py`）の名前・形は、オーナーが貼った提案（[控え](./notes/2026-12-21/proposals-126-127.md)）の案であり、作っていない

詳しくは[後でやることと決定](./backlog.md)の「126・127・128 マイグレーション案件で使う」と「マイグレーションチームの受け持ち（決定）」を見る。

## 見本

マイグレーションチームそのものの見本は無い。下は、今の要件定義・設計チームが作った移行まわりの成果物である（試しの案件の移行は架空）。見本は試しの案件（架空の医療機器の卸の販売管理。公開リポジトリ）の成果物である。要件はブランチ `req/2026-12-19-medical-sales`、設計はブランチ `design/2026-12-21-first` にある。

| ID | 名前 | 見本（GitHub のファイル画面） |
|---|---|---|
| `DOC-P03` | 移行計画書 | [HTML](https://github.com/SAS-Sasao/growthnow-trial-app/blob/req/2026-12-19-medical-sales/deliverables/10-pm/DOC-P03_%E7%A7%BB%E8%A1%8C%E8%A8%88%E7%94%BB%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/req/2026-12-19-medical-sales/deliverables/10-pm/DOC-P03_%E7%A7%BB%E8%A1%8C%E8%A8%88%E7%94%BB%E6%9B%B8.pptx) |
| `DOC-D04` | 移行設計書 | [HTML](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/DOC-D04_%E7%A7%BB%E8%A1%8C%E8%A8%AD%E8%A8%88%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/DOC-D04_%E7%A7%BB%E8%A1%8C%E8%A8%AD%E8%A8%88%E6%9B%B8.pptx) |
| `DOC-D10` | データ移行の対応表 | [HTML](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/DOC-D10_%E3%83%87%E3%83%BC%E3%82%BF%E7%A7%BB%E8%A1%8C%E3%81%AE%E5%AF%BE%E5%BF%9C%E8%A1%A8.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/DOC-D10_%E3%83%87%E3%83%BC%E3%82%BF%E7%A7%BB%E8%A1%8C%E3%81%AE%E5%AF%BE%E5%BF%9C%E8%A1%A8.xlsx) |
| `DOC-D27` | 移行ツール詳細設計書（取り込み用の置き場への読み込み） | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/%E7%A7%BB%E8%A1%8C%E3%83%84%E3%83%BC%E3%83%AB%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88%E6%9B%B8/MIG-01_%E5%8F%96%E3%82%8A%E8%BE%BC%E3%81%BF%E7%94%A8%E3%81%AE%E7%BD%AE%E3%81%8D%E5%A0%B4%E3%81%B8%E3%81%AE%E8%AA%AD%E3%81%BF%E8%BE%BC%E3%81%BF.xlsx) |

## 確かめていないこと

- `/mig-team` を実際の案件や公開の題材で通して回した記録は、この頁には無い。段 3 以降の記述は案である
- 全体テスト計画・総合テストの観点・移行計画（`test-plan.yaml`・`migration-plan.yaml`）は、試しの案件の写しに架空の値を入れて描いただけ。試しの案件そのものの値はまだ無い（要件の承認では Z1・Z3 のエラーになる）。V 字・移行の全体像・切り替えのタイムラインの図は LibreOffice と Chromium で見た（本物の PowerPoint では見ていない）。テストの記載事項の一覧は共通フレーム 2013・ISO/IEC/IEEE 29119-3 と照合していない。品質の目標の数値の目安は持たない（案件で出典を書くか「仮」にする）
- 上の見本の移行は架空で、実在の現行システムでは試していない

<details class="history" markdown="1">
<summary>経緯（いつ決めたか）</summary>

- この頁は 2026-12-21 に作り、2026-12-23 に 0.7.0 に合わせた

</details>
