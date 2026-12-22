# 設計チーム

設計チームは、要件の原本を読んで、技術スタックの確定・基本設計・詳細設計・テストの仕様・AI が読む設計書を作る。この頁は、そのチームの手順と、問合せの回答が来たときの改訂の手順をまとめる。

| 項目 | 内容 |
|---|---|
| 作成日 | 2026-12-21（旧 実行手順書から分割） |
| 対象 | 汎用版（版は[改版履歴](./changelog.md)） |
| 読む人 | 設計の担当・PM |
| 関連 | [要件定義チーム](./guide-req.md)・[実装チーム](./guide-build.md)・[ハーネスの設計](./harness-design.md) |

## このチームでできること

- 要件の原本を読み、技術スタックを確定し、業務ごとの基本設計書と一覧・詳細設計書を作る
- 結合テストのシナリオ・単体テスト仕様・AI が読む設計書（Gherkin・エンティティ・API・画面・決定表）を作る
- インフラ設計を作る（インフラのリポジトリが写す唯一の原本）
- テストの点検（要件と設計の部品が、どのテストで確かめられるかの抜け）を機械で見る
- 承認（`spec-release`、タグ `spec/vN`）で仕様書を凍結する。feature ごとの部分の凍結もできる

## PM が見る要点

| 見る点 | 内容 |
|---|---|
| いつ回すか | 要件定義が一通りできた後（`/pj --until design`）。回答・議事録が来たら改訂 |
| 次へ進む条件 | `spec_check --release spec` が通り、人が承認して仕様書を凍結する（タグ `spec/vN`） |
| PM が判断する所 | 0.85 未満で残った観点・設計の未決・凍結の範囲（全部か feature ごとか）・WBS の行の削除と移動 |

## 担当者の早見表

| やりたいこと | コマンド・操作 | この頁の節 |
|---|---|---|
| 設計を回す | `/pj --until design` | [設計](#s-設計) |
| テストの抜けを確かめる | `uv run python tools/test_trace.py --gaps` | [設計](#s-設計) |
| 仕様書を凍結する | `gh workflow run spec-release -f version=1` | [設計](#s-設計) |
| 一部の feature だけ凍結する | 上に `-f features="order shipment"` を足す | [設計](#s-設計) |
| 回答・議事録を受けて直す | `/pj --mode 改訂 --input {ファイル}` | [2 回目以降（改訂）](#s-2-回目以降-改訂) |
| 影響の範囲を調べる | `uv run python tools/impact.py --ids FN-012` | [2 回目以降（改訂）](#s-2-回目以降-改訂) |
| 特定の成果物の見た目を直す | `/doc-talk DOC-D01` | [要件定義チームの「文書の壁打ち」](./guide-req.md#s-文書の壁打ち-doc-talk) |

## チームの構成図

入口の Skill、段ごとの担当（model つき）、道具と検査、hooks、成果物、人がかかわる所を 1 枚にした。数は 担当 12・Skill 9・hooks 9・道具 16。拾った元は、案件のリポジトリの雛形（`payload/`・`payload-infra/`）の `.claude/skills/`・`.claude/agents/`・`.claude/hooks/`・`tools/`。

<p class="fig"><a href="./img/team-design.svg"><img src="./img/team-design.svg" alt="設計チームの構成の図" style="width:100%;height:auto"></a></p>

色の意味は全部の図でそろえてある（青 = 入口・段、緑 = 担当・チーム、橙 = 道具・検査、紫 = hooks、赤 = 人、灰 = 成果物）。破線は案（未実装）。◆ は model が opus の担当。図をクリックすると原寸で開く。

## 入口のコマンド

| コマンド | いつ | 備考 |
|---|---|---|
| `/pj --until design` | 初回 | 設計まで回す |
| `/design-team` | 直接起動 | 設計チームを編成する。ふだんは `/pj` から |
| `/pj --mode 改訂` | 改訂 | 回答・議事録が来たとき（下の「2 回目以降（改訂）」） |
| `gh workflow run spec-release` | 承認 | 仕様書を凍結する |

## 段と担当

この手順書は、設計チームの段と担当の表を持っていなかった。段・担当の定義は Skill `/design-team`（`payload/.claude/skills/design-team/SKILL.md`）にある。ここに写していない（確かめていない）。技術スタックの確定は `system-architect`（[ハーネスの設計 7](./harness-design.md)）、インフラ設計は `infra-planner`（下の表）が受け持つ。

## 作る成果物

| 出すもの | 場所 |
|---|---|
| 方式・確定した技術スタック | `docs/02-design/00-architecture/` |
| 機能・バッチ・画面・帳票・外部 IF・CRUD・モジュール | `docs/02-design/01-functions/`〜`05-modules/` |
| AI が読む設計書（エンティティ・API・画面・決定表） | `specs/design/main/` |
| シナリオ（Gherkin）と単体テスト仕様 | `specs/features/`・`specs/unit/` |
| インフラ設計（`infra-planner`。環境一覧・ネットワークと通信の許可・構成・権限と秘密情報と暗号・監視・バックアップ・デプロイの流れ・コストの見積） | `docs/02-design/07-infra/infra-design.yaml` → インフラ設計書 DOC-I02・環境一覧 DOC-I11・パラメータシート DOC-I12（`deliverables/60-infra/`） |

文書（`deliverables/`）では、次を作る。

| ID | 名前 |
|---|---|
| `DOC-D01` | 方式設計書 |
| `DOC-D02` | モジュール設計書（詳細設計） |
| `DOC-D03` | 基本設計書（業務ごとに 1 ファイル。HTML は業務の一覧） |
| `DOC-D11`〜`DOC-D18` | 機能一覧・バッチ一覧・画面一覧・帳票一覧・外部 IF 一覧・API 一覧・エンティティ一覧・CRUD マトリックス |
| `DOC-D19` | テーブル一覧 |
| `DOC-D21`〜`DOC-D26` | 機能・バッチ・画面・帳票・IF の詳細設計書・テーブル定義書（1 件 1 ファイル） |
| `DOC-T03` | 結合テスト仕様書 |
| 単体テスト仕様書 | 1 機能 1 ファイル（`DOC-T04`） |
| `DOC-I02`・`DOC-I11`・`DOC-I12` | インフラ設計書・環境一覧・パラメータシート |
| `DOC-D04`・`DOC-D10`・`DOC-D27` | 移行設計書・データ移行の対応表・移行ツール詳細設計書（[マイグレーションチーム](./guide-migration.md)と関係する） |

## 手順

### 設計

`/pj` を起動し、範囲を「設計まで」にする。設計チームは要件の原本をそのまま読み、入口で要件定義が一通りできているかを確かめる（[要件定義チーム](./guide-req.md)の「要件定義が一通りできたかの確かめ」）。読んだコミットは実行の記録（`docs/00-project/runs/*-design.yaml` の `read_versions.req`）に残る。設計の途中で要件の直しが要ると分かったら、要件の原本を直す（か要件定義のリードに渡す）。設計に響く行は `impact.py` が前回読んだコミットからの差で出す。

```claude 案件のリポジトリ
/pj --until design
```


インフラ設計は**インフラの値を決める唯一の原本**。インフラのリポジトリの `infra-architect` はこれを写して `infra.yaml` と IaC にする（二重に設計しない）。設計の承認（`spec_check --release spec`）では、インフラ設計が無い・節が空（I2）、インフラ方針と環境が食い違う（I3）とエラーになる。要件の承認（`--release req`）では、クラウドの構成図の原本（方針の構成の要素と通信の流れ）が無いと I4 のエラーになる（2026-12-21）。

**テストの点検**（2026-12-21 オーナー指摘「テストも同様だよ！」）。要件と設計の部品が、どのテストで確かめられるかを部品の ID でつなぎ、抜けと書き方を見る。設計の側の点検（要件 → 設計の部品の落とし込み・実装できるか）とは別の表で、部品の ID（機能・画面・API・バッチ・外部 IF・エンティティ・決定表）でつなぐ。

| 見ること | 確かめる対象 | 見る所 | 検査 |
|---|---|---|---|
| 確かめるテストの段がある | 機能・画面・API・バッチ（結合テスト）、機能（単体テスト。仕様を書き始めた後）、業務ルールのある業務要件（総合テストの観点）、業務の状態の移り（どれか） | 結合テストのシナリオの `fn`・`screens`・`apis`・`batches`、単体テストの `fn`・`from`、観点の `req` | TC1 |
| 異常系と境界値がある | 入力の誤り・境界値・排他の衝突・途中で止まったときの戻し・二重登録・権限のうち部品に要るもの（設計の CRUD・項目の範囲・決定表の大小・バッチと外部 IF の失敗の扱い・方式の横断から導く）と、機能のエラーのコード | パターンとケースの観点の種類（`aspect`）・`error` | TC2 |
| そのまま実行できる | 前提のデータ・入力の値・期待する結果（画面の表示・データの状態・外への送り）・合否の基準・単体テストの呼ぶ所 | パターン・ケース・観点 | TC3 |

`uv run python tools/test_trace.py` が確かめる対象ごとの表（総合・結合・単体のテストと足りないもの）を出す。`--gaps` で足りない行だけ、`--check` で TC1〜TC6 だけを、`--pending` で回答待ちのテストの一覧を出す。TC1〜TC3 は警告で、設計の承認（`spec_check --release spec`）ではエラーになる。TC4〜TC6（回答待ちの印・同じ規則の期待値の食い違い・設計に無い動きの期待）は警告のまま。点検表 `templates/checklists/test-design.yaml` のうち機械で見ない項目（組み合わせの抜け・画面の表示の期待・後片付け・期待値の承認）は、test-designer が書いた後に自分で読み、spec-challenger とレビューの「テストのしやすさ」の観点（致命）が攻める。

承認は `spec-release`（タグ `spec/vN`）。これで仕様書が凍結される。

**設計と実装を重ねる日程では、feature ごとに先に凍結してよい（部分の凍結）**。`spec-release` の入力 `features` に、レビューを済ませた feature を空白区切りで書く（空なら全部）。版は積み上げで、タグの本文の `features:` 行に凍結済みの feature が残る。実装のループは自分の feature が凍結済みの版しか読まず、無ければ止まる。

```bash 案件のリポジトリ
gh workflow run spec-release -f version=1 -f features="order shipment"   # 受注と出荷だけ先に凍結
gh workflow run spec-release -f version=2                                  # 残りを含めて全部を凍結
```

```bash 案件のリポジトリ
gh workflow run spec-release -f version=1
```

### 2 回目以降（改訂）

問合せの回答・議事録・上流の版の更新が来たら、`/pj` の入口で「改訂」を選び、回答のファイル（Excel）か議事録のパスを渡す。

1. 回答から決定の記録（`docs/00-project/decisions.yaml`、`DC-NNN`）を起こす
2. `tools/impact.py` で、変わった ID と影響する範囲を出す
3. 影響する範囲のチームだけを、要件 → 設計 → テスト → 実装 → インフラの順に回す

```claude 案件のリポジトリ
/pj --mode 改訂 --input {問合せの回答のファイル}.xlsx
```

影響の範囲は、手元でも出せる。

```bash 案件のリポジトリ
uv run python tools/impact.py                         # 前回の設計チームが読んだ要件の版から何が変わり、どこに響くか
uv run python tools/impact.py --from req/v1           # タグかコミットを指定して比べる
uv run python tools/impact.py --ids FN-012 --json     # 指定した ID から下流をたどる
```

「FN-012 の扱いはいつ誰が何を根拠に決めたか」は、FN-012 の `decided_by` → DC → DC の `basis`（問合せの回答）の順にたどれる。

## 見本

見本は試しの案件（架空の医療機器の卸の販売管理。公開リポジトリ）の成果物である。要件はブランチ `req/2026-12-19-medical-sales`、設計はブランチ `design/2026-12-21-first` にある。

| ID | 名前 | 見本（GitHub のファイル画面） |
|---|---|---|
| `DOC-D01` | 方式設計書 | [HTML](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/DOC-D01_%E6%96%B9%E5%BC%8F%E8%A8%AD%E8%A8%88%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/DOC-D01_%E6%96%B9%E5%BC%8F%E8%A8%AD%E8%A8%88%E6%9B%B8.pptx) |
| `DOC-D03` | 基本設計書（業務の一覧） | [HTML](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/DOC-D03_%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88%E6%9B%B8_%E6%A5%AD%E5%8B%99%E3%81%AE%E4%B8%80%E8%A6%A7.html) |
| `DOC-D03` | 基本設計書（受注） | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88%E6%9B%B8/BP-01_%E5%8F%97%E6%B3%A8.xlsx) |
| `DOC-D11` | 機能一覧 | [HTML](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/DOC-D11_%E6%A9%9F%E8%83%BD%E4%B8%80%E8%A6%A7.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/DOC-D11_%E6%A9%9F%E8%83%BD%E4%B8%80%E8%A6%A7.xlsx) |
| `DOC-D13` | 画面一覧 | [HTML](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/DOC-D13_%E7%94%BB%E9%9D%A2%E4%B8%80%E8%A6%A7.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/DOC-D13_%E7%94%BB%E9%9D%A2%E4%B8%80%E8%A6%A7.xlsx) |
| `DOC-D17` | エンティティ一覧 | [HTML](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/DOC-D17_%E3%82%A8%E3%83%B3%E3%83%86%E3%82%A3%E3%83%86%E3%82%A3%E4%B8%80%E8%A6%A7.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/DOC-D17_%E3%82%A8%E3%83%B3%E3%83%86%E3%82%A3%E3%83%86%E3%82%A3%E4%B8%80%E8%A6%A7.xlsx) |
| `DOC-D18` | CRUD マトリックス | [HTML](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/DOC-D18_CRUD%E3%83%9E%E3%83%88%E3%83%AA%E3%83%83%E3%82%AF%E3%82%B9.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/DOC-D18_CRUD%E3%83%9E%E3%83%88%E3%83%AA%E3%83%83%E3%82%AF%E3%82%B9.xlsx) |
| `DOC-D19` | テーブル一覧 | [HTML](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/DOC-D19_%E3%83%86%E3%83%BC%E3%83%96%E3%83%AB%E4%B8%80%E8%A6%A7.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/DOC-D19_%E3%83%86%E3%83%BC%E3%83%96%E3%83%AB%E4%B8%80%E8%A6%A7.xlsx) |
| `DOC-D21` | 機能詳細設計書（受注登録） | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/%E6%A9%9F%E8%83%BD%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88%E6%9B%B8/FN-001_%E5%8F%97%E6%B3%A8%E7%99%BB%E9%8C%B2%EF%BC%88%E5%96%B6%E6%A5%AD%E4%BA%8B%E5%8B%99%EF%BC%89.xlsx) |
| `DOC-D23` | 画面詳細設計書（受注登録） | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/30-design/%E7%94%BB%E9%9D%A2%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88%E6%9B%B8/SC-01_%E5%8F%97%E6%B3%A8%E7%99%BB%E9%8C%B2%EF%BC%88%E5%96%B6%E6%A5%AD%E4%BA%8B%E5%8B%99%EF%BC%89.xlsx) |
| `DOC-T03` | 結合テスト仕様書 | [HTML](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/40-test/DOC-T03_%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/40-test/DOC-T03_%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8.xlsx) |
| `DOC-T04` | 単体テスト仕様書（受注登録） | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/40-test/%E5%8D%98%E4%BD%93%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8/FN-001_%E5%8F%97%E6%B3%A8%E7%99%BB%E9%8C%B2%EF%BC%88%E5%96%B6%E6%A5%AD%E4%BA%8B%E5%8B%99%EF%BC%89.xlsx) |
| `DOC-I02` | インフラ設計書 | [HTML](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/60-infra/DOC-I02_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E8%A8%AD%E8%A8%88%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/design/2026-12-21-first/deliverables/60-infra/DOC-I02_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E8%A8%AD%E8%A8%88%E6%9B%B8.pptx) |

上の表の ID のうち、`DOC-D21`・`DOC-D23`・`DOC-T04` は詳細設計書・単体テスト仕様書の 1 件の見本である。

## 確かめていないこと

- `spec-release` の部分の凍結を GitHub の上で動かすこと（手元の仮のリポジトリでタグの積み上げだけ試した）。部分の凍結のときに `--release spec` が凍結しない feature の分で落ちないか
- 設計チームの段と担当の表をこの頁に写していない（Skill の定義が正）
- 見本のリンクは GitHub のファイル画面である。HTML は描画されずソースで出る
