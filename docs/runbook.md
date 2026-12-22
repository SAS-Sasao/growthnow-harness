# 実行手順書

この頁は、AI のチームを動かす手順書の入口である。

案件を立ち上げて管理する人は [PM 向け](#s-PM-向け)、特定の成果物の修正や実装・テストをする人は [担当者向け](#s-担当者向け) を読む。

`/` で始まるコマンドは Claude Code の入力欄で打つ。ほかはターミナルで打つ。版は[改版履歴](./changelog.md)、設計の考え方は[汎用版ハーネスの設計](./harness-design.md)にある。

## PM 向け

### 案件の立ち上げ

| 順 | すること | コマンド・操作 | 読む節 |
|---|---|---|---|
| 1 | 手元の道具をそろえる | `gh auth status` など | [準備](./guide-start.md#s-準備) |
| 2 | 案件のリポジトリを作る | 汎用版で `/new-project` | [案件のリポジトリを作る](./guide-start.md#s-案件のリポジトリを作る-new-project) |
| 3 | フォルダを信頼する | 案件で `claude` を 1 回起動する | [手元](./guide-start.md#s-手元) |
| 4 | secret と変数を登録する | GitHub の設定 | [GitHub の secret と変数](./guide-start.md#s-GitHub-の-secret-と変数) |
| 5 | 案件を回し始める | 案件で `/pj` | [案件を回す](./guide-start.md#s-案件を回す-pj) |

### チームを回す順

| 順 | チーム | コマンド | 次へ進む条件 |
|---|---|---|---|
| — | [PJ 管理](./guide-pj.md) | **案（未実装）**。今あるのは `/estimate` | 案（未実装） |
| 1 | [要件定義](./guide-req.md) | `/pj --until req` | `spec_check.py --ready design` が通る |
| 2 | [設計](./guide-design.md) | `/pj --until design` | 仕様書の凍結（タグ `spec/vN`） |
| 3 | [実装](./guide-build.md) | Issue にラベル `loop:run` | 受入（PR の承認） |
| 4 | [インフラ](./guide-infra.md) | インフラのリポジトリで `/infra-team` | 環境の記録が「反映済み」 |
| — | [マイグレーション](./guide-migration.md) | **案（未実装）** | 案（未実装） |

デプロイのモードが `local`（既定）なら、インフラは要らない。`poc`・`aws` は、実装のループより先にインフラを回す。

### PM が判断・承認する所

| いつ（読む節） | 何を見るか | 何を決めるか | コマンド・操作 |
|---|---|---|---|
| [リポジトリを作る前](./guide-start.md#s-案件のリポジトリを作る-new-project) | dry-run の結果 | 公開範囲・Pages の公開・インフラのリポジトリの同時作成 | `/new-project` の問いに答える |
| [要件定義の PR](./guide-req.md#s-要件定義が一通りできたかの確かめ-と-任意の要件の承認) | 検査の結果・レビューの点・問合せと未決・確かめていないこと | 問合せの送付・用語の確定・PR のマージ | `uv run python tools/spec_check.py --ready design` |
| [不足があるまま設計に入るとき](./guide-req.md#s-要件定義が一通りできたかの確かめ-と-任意の要件の承認) | 不足の一覧 | 進めるか（オーナーが決める） | 「足りないまま進めて」と伝える |
| [客先の承認を記録するとき（任意）](./guide-req.md#s-要件定義が一通りできたかの確かめ-と-任意の要件の承認) | 版の変更の概要 | 変更の概要と承認者（`revisions.yaml`） | `gh workflow run req-release -f version=1` |
| [見積を出すとき](./guide-pj.md#s-見積の単金-作業日数-算出-estimate) | 内訳の表・前回との差 | 単金・作業日数・見積の前提 | `/estimate` |
| [WBS を作り直すとき](./guide-req.md#s-人が読む成果物-deliverables) | 仮の行・消える候補の行・人の行を動かす案 | 日付と担当の割り振り・行の削除と移動 | `uv run python tools/wbs_plan.py from-design`（差を見る） |
| [設計の PR](./guide-design.md#s-設計) | 0.85 未満の観点・要件への依頼・確かめていないこと | 仕様書の凍結（全部か feature ごとか） | `gh workflow run spec-release -f version=1` |
| [実装が止まったとき](./guide-build.md#s-実装) | `loop:blocked` の理由（Issue のコメント） | 設計へ戻すか。テストや検査の緩和は人だけが決める | Issue で指示する |
| [デプロイ（`poc`・`aws`）](./guide-build.md#s-実装) | 環境の記録・テストの結果 | 起動する。`aws` は `production` で承認する | `gh workflow run deploy -f target=poc` |
| [インフラの反映](./guide-infra.md#s-インフラ-インフラのリポジトリ) | plan のレビュー・費用の目安 | PoC は PR のマージ、AWS は `production` の承認。環境の記録の PR のマージ | GitHub で承認・マージする |
| [受入](./guide-start.md#s-全体の流れ) | E2E のエビデンス | 実装を受け入れるか | PR を承認する |
| [回答・議事録が来たとき](./guide-design.md#s-2-回目以降-改訂) | 影響の範囲 | どこまで直すか | `/pj --mode 改訂` |
| [汎用版の同期の PR](./guide-ops.md#s-汎用版を直したとき-sync-projects) | 衝突の一覧 | どちらを残すか・マージ | PR を読んでマージする |

## 担当者向け

打つ場所の指定が無い行は、案件（アプリ）のリポジトリで打つ。

### 成果物を直す

| やりたいこと | コマンド・操作 | 読む節 |
|---|---|---|
| 特定の成果物を話しながら直す | `/doc-talk DOC-R01` | [文書の壁打ち](./guide-req.md#s-文書の壁打ち-doc-talk) |
| 手で直した文書を原本に戻す | `deliverables/_incoming/` に置いて `/doc-import` | [取り込み](./guide-req.md#s-手で直した文書-議事録-問合せの回答の取り込み-doc-import) |
| 客先のレビュー指摘表を取り込む | `deliverables/_incoming/review/` に置いて `/doc-import` | [人が読む成果物](./guide-req.md#s-人が読む成果物-deliverables) |
| 原本を直した後、文書を作り直す | `uv run python tools/render.py` | [人が読む成果物](./guide-req.md#s-人が読む成果物-deliverables) |
| 文書の見た目の崩れを確かめる | `uv run python tools/visual_check.py` | [人が読む成果物](./guide-req.md#s-人が読む成果物-deliverables) |
| 見積を出し直す | `/estimate --mode 算出` | [見積の算出](./guide-pj.md#s-見積の単金-作業日数-算出-estimate) |
| 提案書・PJ 運営ガイドラインを作る | **案（未実装）** | [PJ 管理の成果物](./guide-pj.md#s-作る成果物) |

### 回答・議事録を反映する

| やりたいこと | コマンド・操作 | 読む節 |
|---|---|---|
| 議事録・問合せの回答を原本に記録する | `deliverables/_incoming/` の `minutes/`・`inquiries/` に置いて `/doc-import` | [取り込み](./guide-req.md#s-手で直した文書-議事録-問合せの回答の取り込み-doc-import) |
| 回答を受けて要件から下流まで直す | `/pj --mode 改訂 --input {ファイル}` | [2 回目以降（改訂）](./guide-design.md#s-2-回目以降-改訂) |
| 直すと何に響くかを調べる | `uv run python tools/impact.py --ids FN-012` | [2 回目以降（改訂）](./guide-design.md#s-2-回目以降-改訂) |

`/doc-import` は、回答を記録して影響の候補を示す。要件の行は書き換えない。

### 実装・テストする

| やりたいこと | コマンド・操作 | 読む節 |
|---|---|---|
| 特定の機能を実装・テストする（凍結済みの feature） | Issue にラベル `loop:run`。手元なら `/build-loop {Issue 番号}` | [実装](./guide-build.md#s-実装) |
| 開発の環境を用意する | `/env-setup` | [入口のコマンド](./guide-build.md#s-入口のコマンド) |
| テストの抜けを確かめる | `uv run python tools/test_trace.py --gaps` | [設計](./guide-design.md#s-設計) |
| 一部の機能だけ先に作って見せる | `/pj` の入口で「PoC」 | [PoC](./guide-build.md#s-PoC) |
| 文書名・機能名・画面名を起点に直す（起点の入口 144） | **案（未実装）** | [後でやることと決定](./backlog.md#s-131-144-と-2026-12-21-の決定-オーナーとの話から) |
| 現行資産を解析する・移行を照合する | **案（未実装）** | [マイグレーションの段と担当](./guide-migration.md#s-段と担当) |

### 環境・汎用版・状況

| やりたいこと | コマンド・操作 | 読む節 |
|---|---|---|
| PoC や AWS の環境を作る | インフラのリポジトリで `/infra-team --env poc`（AWS は `aws`） | [インフラ](./guide-infra.md#s-インフラ-インフラのリポジトリ) |
| 汎用版の直しを取り込む | 汎用版で `/sync-projects`。案件で PR をマージする | [汎用版を直したとき](./guide-ops.md#s-汎用版を直したとき-sync-projects) |
| 案件の状況を知る | `/status` | [入口のコマンド](./guide-ops.md#s-入口のコマンド) |
| どの Skill を使うかを引く | — | [Skill の一覧](./guide-ops.md#s-Skill-の一覧) |

### 止まった・エラーが出た

| 症状 | コマンド・操作 | 読む節 |
|---|---|---|
| 時間切れで止まった | `/pj` の入口で「続き」 | [困ったとき](./guide-ops.md#s-困ったとき) |
| ヘッドレスの実行が上限で止まった | `claude -p --resume {セッション ID}` | [時間切れからの再開](./guide-ops.md#s-時間切れからの再開-ヘッドレス) |
| 検査（spec-check）のエラー・hooks の停止 | 表示された記号・理由を引く | [困ったとき](./guide-ops.md#s-困ったとき) |
| `loop:blocked` が付いた | Issue のコメントを読む | [困ったとき](./guide-ops.md#s-困ったとき) |
| 生成器・様式の不具合 | `docs/00-project/harness-feedback.yaml` に書く（案件では直さない） | [文書の壁打ち](./guide-req.md#s-文書の壁打ち-doc-talk) |

<details id="s-元の章の番号から新しい頁への対応表" markdown="1">
<summary>元の章の番号から新しい頁への対応表</summary>

外部のリンクや記憶で「手順書 §4.5」のように呼んでいた章が、どの頁のどの見出しに移ったかの表である。内容は削っていない（行き先の無い元の見出しは 0 件）。

| 元の章 | 新しい頁 | 新しい見出し |
|---|---|---|
| 1. 全体の流れ | [はじめに](./guide-start.md) | [全体の流れ](./guide-start.md#s-全体の流れ) |
| 2. 準備 | [はじめに](./guide-start.md) | [準備](./guide-start.md#s-準備) |
| 2.1 手元 | [はじめに](./guide-start.md) | [手元](./guide-start.md#s-手元) |
| 2.2 Agent Teams（使うときだけ） | [はじめに](./guide-start.md) | [Agent Teams（使うときだけ）](./guide-start.md#s-Agent-Teams-使うときだけ) |
| 2.3 GitHub の secret と変数 | [はじめに](./guide-start.md) | [GitHub の secret と変数](./guide-start.md#s-GitHub-の-secret-と変数) |
| 3. 案件のリポジトリを作る（`/new-project`） | [はじめに](./guide-start.md) | [案件のリポジトリを作る（`/new-project`）](./guide-start.md#s-案件のリポジトリを作る-new-project) |
| 4. 案件を回す（`/pj`） | [はじめに](./guide-start.md) | [案件を回す（`/pj`）](./guide-start.md#s-案件を回す-pj) |
| 4.1 聞かれること | [はじめに](./guide-start.md) | [聞かれること](./guide-start.md#s-聞かれること) |
| 4.2 要件定義（初回） | [要件定義チーム](./guide-req.md) | [要件定義（初回）](./guide-req.md#s-要件定義-初回) |
| 大規模: システム要件定義書をサブシステムごとに分ける（`/req-team --mode 分割`） | [要件定義チーム](./guide-req.md) | [大規模: システム要件定義書をサブシステムごとに分ける（`/req-team --mode 分割`）](./guide-req.md#s-大規模-システム要件定義書をサブシステムごとに分ける-req-team-mode-分割) |
| 4.3 人が読む成果物（`deliverables/`） | [要件定義チーム](./guide-req.md) | [人が読む成果物（`deliverables/`）](./guide-req.md#s-人が読む成果物-deliverables) |
| 4.4 要件定義が一通りできたかの確かめ（と、任意の要件の承認） | [要件定義チーム](./guide-req.md) | [要件定義が一通りできたかの確かめ（と、任意の要件の承認）](./guide-req.md#s-要件定義が一通りできたかの確かめ-と-任意の要件の承認) |
| 4.5 設計 | [設計チーム](./guide-design.md) | [設計](./guide-design.md#s-設計) |
| 4.6 実装 | [実装チーム](./guide-build.md) | [実装](./guide-build.md#s-実装) |
| 4.7 インフラ（インフラのリポジトリ） | [インフラ](./guide-infra.md) | [インフラ（インフラのリポジトリ）](./guide-infra.md#s-インフラ-インフラのリポジトリ) |
| 5. 2 回目以降（改訂） | [設計チーム](./guide-design.md) | [2 回目以降（改訂）](./guide-design.md#s-2-回目以降-改訂) |
| 6. PoC | [実装チーム](./guide-build.md) | [PoC](./guide-build.md#s-PoC) |
| 6.5 文書の壁打ち（`/doc-talk`） | [要件定義チーム](./guide-req.md) | [文書の壁打ち（`/doc-talk`）](./guide-req.md#s-文書の壁打ち-doc-talk) |
| 6.6 手で直した文書・議事録・問合せの回答の取り込み（`/doc-import`） | [要件定義チーム](./guide-req.md) | [手で直した文書・議事録・問合せの回答の取り込み（`/doc-import`）](./guide-req.md#s-手で直した文書-議事録-問合せの回答の取り込み-doc-import) |
| 6.7 見積の単金・作業日数・算出（`/estimate`） | [PJ 管理チーム](./guide-pj.md) | [見積の単金・作業日数・算出（`/estimate`）](./guide-pj.md#s-見積の単金-作業日数-算出-estimate) |
| 今後: 過去の案件の実績から作業日数を引く（構想。未実装・未確認） | [PJ 管理チーム](./guide-pj.md) | [今後: 過去の案件の実績から作業日数を引く（構想。未実装・未確認）](./guide-pj.md#s-今後-過去の案件の実績から作業日数を引く-構想-未実装-未確認) |
| 7. 汎用版を直したとき（`/sync-projects`） | [同期・Skill・困ったとき](./guide-ops.md) | [汎用版を直したとき（`/sync-projects`）](./guide-ops.md#s-汎用版を直したとき-sync-projects) |
| 7.1 依存が増えたとき（`pyproject.toml` は同期しない） | [同期・Skill・困ったとき](./guide-ops.md) | [依存が増えたとき（`pyproject.toml` は同期しない）](./guide-ops.md#s-依存が増えたとき-pyproject-toml-は同期しない) |
| 7.5 Skill の一覧 | [同期・Skill・困ったとき](./guide-ops.md) | [Skill の一覧](./guide-ops.md#s-Skill-の一覧) |
| 8. 困ったとき | [同期・Skill・困ったとき](./guide-ops.md) | [困ったとき](./guide-ops.md#s-困ったとき) |
| 時間切れからの再開（ヘッドレス） | [同期・Skill・困ったとき](./guide-ops.md) | [時間切れからの再開（ヘッドレス）](./guide-ops.md#s-時間切れからの再開-ヘッドレス) |
| 9. 確かめていないこと | 各頁 | 各頁の「確かめていないこと」（項目ごとに内容の合う頁へ。複数の頁にまたがる項目は両方に置いた） |

元の「4.2 要件定義（初回）」の段の表は、[要件定義チーム](./guide-req.md)の「段と担当」に移した（見出しの本文は「手順」の「要件定義（初回）」）。元の「4.5 設計」の出すものの表は、[設計チーム](./guide-design.md)の「作る成果物」に移した。

</details>
