# マイグレーションチーム（未実装。現時点の案）

> **現時点の案（未実装）。決まったことと決まっていないことを分けて書く。** マイグレーションチームは作っていない。案件の型 `migration` を選べるが、チームの Skill・担当・道具は未実装である。

| 項目 | 内容 |
|---|---|
| 作成日 | 2026-12-21 |
| 対象 | 汎用版（版は[改版履歴](./changelog.md)） |
| 読む人 | 既存システムの置き換え案件（案件の型 migration）を始める PM |
| 関連 | [要件定義チーム](./guide-req.md)・[設計チーム](./guide-design.md)・[後でやることと決定](./backlog.md) |

この頁は、既存システムの置き換え案件で、現行資産の解析・移行の照合・トレーサビリティマトリックスを受け持つマイグレーションチームの手順である。チームは未実装で、頁の大半は backlog に書かれた案を写したものである。

## このチームでできること

今ある（要件定義・設計チームが作る移行まわりの成果物）:

- 移行計画書（`DOC-P03`）・移行設計書（`DOC-D04`）・データ移行の対応表（`DOC-D10`）・移行ツール詳細設計書（`DOC-D27`）

決まっている案（未実装）:

- 現行のソース・DDL・画面・バッチを数え、現行資産一覧（`legacy-assets.yaml`、`LA-NNN`）を作る（126）
- 移行設計と対応表から、まとまりごとの件数・金額の合計・キーの突き合わせの SQL を作る（127）
- 現行の機能 1 つにつき 1 行で、移す・変える・捨てる・足すを要件定義の段で決め、新しい要件・設計・テスト・データ移行の対応表まで ID でつなぐトレーサビリティマトリックスを作る（128）
- 実装まで完了した時点でプログラム一覧を作る。マイグレーション案件では資産の読み込み時に作成しておく（135）

## チームの構成図

入口の Skill、段ごとの担当（model つき）、道具と検査、hooks、成果物、人がかかわる所を 1 枚にした。数は 担当 2・Skill 1・hooks 9・道具 5（うち案 2）・案の担当 1・担当が未決の段 3。拾った元は、案件のリポジトリの雛形（`payload/`・`payload-infra/`）の `.claude/skills/`・`.claude/agents/`・`.claude/hooks/`・`tools/`。実線は今ある担当・道具、破線は作る予定のもの（案）。

<p class="fig"><a href="./img/team-migration.svg"><img src="./img/team-migration.svg" alt="マイグレーションチームの構成（今ある部分と案）の図" style="width:100%;height:auto"></a></p>

色の意味は全部の図でそろえてある（青 = 入口・段、緑 = 担当・チーム、橙 = 道具・検査、紫 = hooks、赤 = 人、灰 = 成果物）。破線は案（未実装）。◆ は model が opus の担当。図をクリックすると原寸で開く。

## 入口のコマンド

| コマンド | 状態 |
|---|---|
| マイグレーションチームの入口 | **未実装・未決** |
| `/new-project`（案件の型 `migration`） | 今ある。[はじめに](./guide-start.md) |

## 段と担当

**現時点の案（未実装）。**

- 担当の案: `legacy-analyst`（126）。道具の案: `legacy_scan.py`（現行資産を数える。AI を使わない）・`mig_verify.py`（移行の照合の SQL を作る。AI を使わない）（127）
- 流れの案: 現行資産の解析 → 現行仕様の復元 → 要件との差分 → 移行設計 → 照合 → 現新比較 → 切り替えの判断。3 つ（126〜128）を単体で作らず、この流れを先に整理し、計画をオーナーに確かめてから作る
- 受け持ち: マイグレチームは現行部分（現行資産・現行仕様）が主、要件定義チームは次期システムが主。マイグレ案件だけは 2 チームで共同のものも出る（例: コンペア方針）。共同の成果物は、どちらが主で何を出すかを定義の 1 枚に書く（オーナー決定）
- 担当は要件定義チームから移さない（`migration-planner` は両方のチームで使う）

## 作る成果物

**現時点の案（未実装）。**

| 成果物 | 案 |
|---|---|
| 現行資産一覧（`legacy-assets.yaml`、`LA-NNN`） | 移行の対応表の旧の側を ID でつなぐ（126） |
| 移行の照合の SQL | まとまりごとの件数・金額の合計・キーの突き合わせ（127） |
| トレーサビリティマトリックス | 現行の機能 1 行ごとに、移す・変える・捨てる・足す。新しい要件・設計・テスト・データ移行の対応表まで ID でつなぐ（128） |
| プログラム一覧 | モジュールで集計できる形。プログラムファイル一覧と処理概要の記載、キロラインを測る（135） |

## 手順

手順は無い（未実装）。今あるのは、案件の型を `migration` にして要件定義・設計チームを回すことだけである。移行計画書・移行設計書・データ移行の対応表は、それぞれ[要件定義チーム](./guide-req.md)・[設計チーム](./guide-design.md)の手順で作る。

### 決まっていないこと

- 現行仕様の復元・現新比較・切り替えの判断の担当（未決）
- 共同の成果物（例: コンペア方針）の、どちらのチームが主で何を出すか
- 入口・段・担当・作る成果物・ほかのチームとの受け渡し・終わりの条件（定義の 1 枚を出して確認を取る）
- 試しの題材: 候補は aws-samples/aws-mainframe-modernization-carddemo（Apache-2.0）。補欠は mybatis/jpetstore-6。決めていない
- 上の道具（`legacy_scan.py`・`mig_verify.py`）の名前・形は、オーナーが貼った提案（[控え](./notes/2026-12-21/proposals-126-127.md)）の案であり、作っていない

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

- この頁の「現時点の案」は backlog の記述を写したもので、チーム・担当・道具はどれも作っていない。動かして確かめたものは無い
- 全体テスト計画・総合テストの観点・移行計画（`test-plan.yaml`・`migration-plan.yaml`）は、試しの案件の写しに架空の値を入れて描いただけ。試しの案件そのものの値はまだ無い（要件の承認では Z1・Z3 のエラーになる）。V 字・移行の全体像・切り替えのタイムラインの図は LibreOffice と Chromium で見た（本物の PowerPoint では見ていない）。テストの記載事項の一覧は共通フレーム 2013・ISO/IEC/IEEE 29119-3 と照合していない。品質の目標の数値の目安は持たない（案件で出典を書くか「仮」にする）
- 上の見本の移行は架空で、実在の現行システムでは試していない
