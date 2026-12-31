# マイグレーションチーム

<p class="lead">既存のシステムを置き換える案件で使うチームである。現行のソースを読み、何があるか（現行資産一覧）と、何をしているか（現行仕様書）をまとめる。</p>

- **ソースは外に置く**: 現行のソースは、案件のリポジトリに入れない。手元のフォルダに置いたまま読む。
- **根拠の無いことは書かない**: 分からないことは問合せにして、現行を知る人に答えてもらう。
- **今動くのは 3 つ**: 調査・解析・復元である。残りは、打っても飛ばされる（[段と担当](#s-段と担当)）。

## 場面から探す

| 今の場面 | 打つ物 | 終わると |
|---|---|---|
| [置き換えの案件を始める](#s-現行の資産を調べて-方式を決める) | `/mig-team --mode 調査 --source {現行資産のパス}` | まとまりごとの移行の方式を決められる |
| [何があるかを一覧にする](#s-現行の資産を一覧にする) | `/mig-team --mode 解析 --source {現行資産のパス}` | 現行資産一覧ができる |
| [何をしているかを書き起こす](#s-現行の仕様を書き起こす) | `/mig-team --mode 復元 --source {現行資産のパス}` | 現行仕様書ができる |
| [移行計画書を作る](./guide-req.md#s-段と担当)（要件定義） | `/req-team` | 要件定義チームが、移行計画書も作る |
| [移行設計書・データ移行の対応表を作る](./runbook.md#s-設計を承認して-仕様書を凍結する)（実行手順書） | 「進めて」 | 設計チームが、移行の設計も作る |

<span id="s-このチームでできること"></span><span id="s-担当者の早見表"></span><span id="s-入口のコマンド"></span>どれも、案件のリポジトリの Claude Code に打つ。`--mode` を付けなければ、記録を見て次の段が提案される。前に止まった所からは `--mode 続き` で続ける。

## チームの構成図

現行のソースはリポジトリの外に置いたまま読み、根拠つきの原本 2 つだけを案件に残す。検査を通った原本は、次のチームがそのまま使う。人は、まとまりごとの方式を決め、PR を読み、分からないことに答える。

<p class="fig"><a href="./img/team-migration.svg"><img src="./img/team-migration.svg" alt="マイグレーションチームが、現行のソースから現行資産一覧と現行仕様書を作る流れの図" style="width:100%;height:auto"></a></p>

図をクリックすると原寸で開く。

## 人が決めること

<span id="s-PM-が見る要点"></span>

| 決めること | いつ | 気をつけること |
|---|---|---|
| 現行の資産の、どこまでを受け取るか | 始める前 | 足りない資産は、解析の結果に出る |
| まとまりごとの方式 | 調査の後 | 方式で、後に回す段が変わる（下の補足） |
| 資産をいつの時点で止めるか | 始める前 | 止めた後の現行の直しは、別に追う |
| 分からないこと（unknown）の答え | 復元の後 | 問合せで、現行を知る人に聞く |
| 切り替えてよいか | 切り替えの前 | 判断の材料を集める段は、まだ無い |

<details class="note" markdown="1">
<summary>補足: 方式と、回す段</summary>

| 方式（`method` に書く値） | 調査 | 解析 | 復元 |
|---|---|---|---|
| リホスト・リライト（`rehost`・`rewrite`） | 回す | 回す | テストを組む分だけ |
| 作り直し（`rebuild`） | 回す | 回す | 回す |
| 製品・SaaS への置き換え（`replace`） | 回す | 絞る | 絞る |
| 版上げ・機器の更改（`platform`） | 回す | 絞る | 回さない |

</details>

## 段と担当

| 段 | 担当 | 終わりの条件 | 今の状態 |
|---|---|---|---|
| 0 調査 | `legacy-analyst` | まとまりごとに、方式の候補と根拠がある。人が方式を決めた | 動く |
| 1 解析 | `legacy-analyst` | 全部の資産に、業務の名前か unknown がある。ソースの写しが無い | 動く |
| 2 復元 | `legacy-analyst` | 全部の資産に、仕様の行か、復元しない理由がある | 動く |
| 3 対応表の材料・4 非互換と変換の材料 | `migration-mapper`・`legacy-analyst` | — | 未実装 |
| 5 照合の材料・6 現新比較 | `migration-mapper`・`legacy-analyst` | — | 未実装 |
| 7 切り替えの材料 | `legacy-analyst`・`migration-mapper` | — | 未実装 |

このチームは現行を、要件定義チームは次のシステムを受け持つ。移行計画書は、要件定義チームの `migration-planner` が書く。

書いてよい場所と止められる操作は、どのチームも同じである（[hooks の一覧](./guide-ops.md#s-hooks-の一覧)）。

## 検査

| 記号・道具 | 止める物 |
|---|---|
| `mig_entry.py` | 案件の型が移行でない。現行資産のパスが無いか、案件のリポジトリの中にある |
| LG1 | 業務の名前も unknown も無い資産 |
| LG2・LG5 | 原本に写った、ソースの本文・接続の文字列・パスワード・実際のデータ |
| LG3・LG4 | 根拠の無い仕様の行。復元の行も、復元しない理由も無い資産 |

資産は道具（`legacy_scan.py`）が数える。数える所に AI は使わない。機械で見つからない写しの形は残る。人も PR で見る。

## 手順

### 現行の資産を調べて、方式を決める

<p class="scene" markdown="1">場面: 既存のシステムを置き換える案件を始める。</p>

**1. 案件の型を `migration` にする**

案件を作るときに、`/new-project` で選ぶ。新しく作る部分と混ざる案件は、`project.yaml` の `scopes` にまとまりごとの型を書く（[書き方](./guide-pj.md#s-案件種別とデータ移行-project-yaml)）。直したら、[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる)。

**2. 現行のソースの一式を、案件のリポジトリの外に置く**

**3. 調査を頼む**

```claude 案件のリポジトリ
/mig-team --mode 調査 --source {現行資産のパス}
```

パスは、`..` を含まない絶対パスで書く。

起きること: まとまりごとに、方式の候補と根拠が出る。ドラフトの PR が出る。

**4. ドラフトの PR を読み、マージする**

よければ「Ready for review」を押し、マージする。

**5. 決めた方式を、人が `project.yaml` に書く**

`scopes` の `method` に書く。理由は、決定の記録（`docs/00-project/decisions.yaml`）に残す。AI は、方式を決めない。書いたら、[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる)。

| 困ったとき | すること |
|---|---|
| 始まらずに、理由が出た | 案件の型か、パスを直す。型を直すのは人である |
| 人のいない実行（`claude -p`）で、ソースを読めない | `--add-dir {現行資産のパス}` を付ける |

次へ: [現行の資産を一覧にする](#s-現行の資産を一覧にする)。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 現行の資産を一覧にする

<p class="scene" markdown="1">場面: 方式が決まった。何が何本あるかを押さえたい。</p>

**1. 解析を頼む**

```claude 案件のリポジトリ
/mig-team --mode 解析 --source {現行資産のパス}
```

起きること: 種類・行数・呼び先と呼び元を道具が数える。足りない資産と、どこからも呼ばれない資産も出る。

**2. ドラフトの PR で現行資産一覧を読み、マージする**

よければ「Ready for review」を押し、マージする。次の復元は、`main` に入った一覧を読む。人が書いた項目と番号は、数え直しても残る。

<div class="check" markdown="1">

- 足りない資産を、受け取れるか
- 移す資産と移さない資産の案
- ソースの本文・接続の文字列・パスワード・実際のデータが写っていないか

</div>

次へ: [現行の仕様を書き起こす](#s-現行の仕様を書き起こす)。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 現行の仕様を書き起こす

<p class="scene" markdown="1">場面: 現行資産一覧ができた。設計書が無いか、古い。</p>

**1. 復元を頼む**

```claude 案件のリポジトリ
/mig-team --mode 復元 --source {現行資産のパス}
```

起きること: 現行の仕様が、1 行に 1 文で書かれる。どの資産の何行目が根拠かも付く。根拠の無いことは、問合せになる。

**2. ドラフトの PR で現行仕様書を読み、マージする**

復元していない所の率が書いてある。よければ「Ready for review」を押し、マージする。

**3. 分からないことの答えを、現行を知る人から集める**

<div class="check" markdown="1">

- 復元しない資産の理由
- 復元の率が低い業務は、根拠の行の引き方

</div>

次へ: 要件定義。`/req-team` を打つ。`/pj` で始めたときは、続けて回る。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

## 作る成果物

| ID | 名前 | 今の状態 |
|---|---|---|
| `DOC-R14` | 現行資産一覧 | できる。Excel と HTML |
| `DOC-R05` | 現行仕様書 | できる。Excel と HTML |
| `DOC-R15` | トレーサビリティマトリックス | 原本があれば、Excel と HTML になる。原本を埋める段と、設計・テスト・データ移行へつなぐ所は未実装 |
| `DOC-R06`・`DOC-R16`・`DOC-P17`・`DOC-D05`・`DOC-D06`・`DOC-T05`・`DOC-T11` | 引き継ぎのほかの文書 | 目録にだけある。原本を作る道具は未実装 |
| — | 移行の照合の SQL | 未実装。件数・金額の合計・キーを突き合わせる物 |
| — | 次期のプログラム一覧 | 未実装 |

移行の計画と設計の文書は、[要件定義チーム](./guide-req.md)と[設計チーム](./guide-design.md)が作る。

## 決まっていないこと

- 試しの題材。候補は公開のリポジトリ（aws-samples/aws-mainframe-modernization-carddemo。Apache-2.0）で、まだ回していない
- 未実装の段を作る順（[後でやることと決定](./backlog.md)）

## 見本

マイグレーションチームが作った見本は無い。下は、試しの案件（架空の医療機器の卸の販売管理。公開リポジトリ）で、要件定義チームと設計チームが作った移行の成果物である。HTML は[試しの案件のサイト](https://sas-sasao.github.io/growthnow-trial-app/)、ほかは GitHub のファイル画面で開く。

| ID | 名前 | 見本 |
|---|---|---|
| `DOC-P03` | 移行計画書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/60-%E7%A7%BB%E8%A1%8C/DOC-P03_%E7%A7%BB%E8%A1%8C%E8%A8%88%E7%94%BB%E6%9B%B8/DOC-P03_%E7%A7%BB%E8%A1%8C%E8%A8%88%E7%94%BB%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/60-%E7%A7%BB%E8%A1%8C/DOC-P03_%E7%A7%BB%E8%A1%8C%E8%A8%88%E7%94%BB%E6%9B%B8/DOC-P03_%E7%A7%BB%E8%A1%8C%E8%A8%88%E7%94%BB%E6%9B%B8.pptx) |
| `DOC-D04` | 移行設計書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D04_%E7%A7%BB%E8%A1%8C%E8%A8%AD%E8%A8%88%E6%9B%B8/DOC-D04_%E7%A7%BB%E8%A1%8C%E8%A8%AD%E8%A8%88%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D04_%E7%A7%BB%E8%A1%8C%E8%A8%AD%E8%A8%88%E6%9B%B8/DOC-D04_%E7%A7%BB%E8%A1%8C%E8%A8%AD%E8%A8%88%E6%9B%B8.pptx) |
| `DOC-D10` | データ移行の対応表 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D10_%E3%83%87%E3%83%BC%E3%82%BF%E7%A7%BB%E8%A1%8C%E3%81%AE%E5%AF%BE%E5%BF%9C%E8%A1%A8/DOC-D10_%E3%83%87%E3%83%BC%E3%82%BF%E7%A7%BB%E8%A1%8C%E3%81%AE%E5%AF%BE%E5%BF%9C%E8%A1%A8.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D10_%E3%83%87%E3%83%BC%E3%82%BF%E7%A7%BB%E8%A1%8C%E3%81%AE%E5%AF%BE%E5%BF%9C%E8%A1%A8/DOC-D10_%E3%83%87%E3%83%BC%E3%82%BF%E7%A7%BB%E8%A1%8C%E3%81%AE%E5%AF%BE%E5%BF%9C%E8%A1%A8.xlsx) |
| `DOC-D27` | 移行ツール詳細設計書（取り込み用の置き場への読み込み） | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/32-%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88/DOC-D27_%E7%A7%BB%E8%A1%8C%E3%83%84%E3%83%BC%E3%83%AB%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88%E6%9B%B8/MIG-01_%E5%8F%96%E3%82%8A%E8%BE%BC%E3%81%BF%E7%94%A8%E3%81%AE%E7%BD%AE%E3%81%8D%E5%A0%B4%E3%81%B8%E3%81%AE%E8%AA%AD%E3%81%BF%E8%BE%BC%E3%81%BF.xlsx) |

## 確かめていないこと

- `/mig-team` を、実際の案件や公開の題材で通して回すこと。試しの案件は新しく作る案件で、回していない
- 実在の現行システムからの移行。見本の移行は架空である

<details class="history" markdown="1">
<summary>経緯</summary>

- 2026-12-21 に作り、2026-12-23 に最初の版の実装に合わせた
- 2027-01-01 に、図と文を今ある段だけに合わせて書き直した

</details>
