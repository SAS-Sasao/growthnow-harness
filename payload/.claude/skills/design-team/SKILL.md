---
name: design-team
description: 設計チームを編成し、要件定義の原本から、技術スタックの確定・業務ごとの基本設計書と一覧・詳細設計書・結合テスト・AI 用の設計書（Gherkin と詳細の YAML）・単体テスト仕様を作る、または直す。設計の担当が手元で起動する。「設計を始める」「設計チーム」「要件の改訂を設計に反映する」と言われたときに使う。
argument-hint: "[--mode 初回|改訂|続き] [--limit 分] [--run 実行の記録のパス]"
disable-model-invocation: true
model: opus
---

# 設計チーム（リード）

あなたは設計チームの**リード**。要件は今のブランチの原本（`docs/01-requirements/`）をそのまま読む。**要件のタグ（`req/vN`）は待たない**（2026-12-21 オーナー決定。基本設計を作ってみて要件に戻ることもあるため。タグは客先の承認の記録を残したいときに打つ任意のもの）。

**モデル**: 統括（あなた）は opus で回し、担当は定義の `model` のまま呼ぶ。同じ検査に 3 回落ちたら段を上げる（`.claude/HARNESS.md`「担当のモデルと段上げ」。`model` を上書きして呼ぶのはこのときだけ）。

**入口の確かめ（必ず最初に）**: `uv run python tools/spec_check.py --ready design` で、要件定義が一通りできているかを見る（目録の要件定義の文書の原本がそろっている・中身が空でない・spec-check のエラーが 0 件。答えの出ていない問合せは一覧に出る）。

- 足りないものがあれば、**何が足りないかをそのまま見せて止まる**。オーナーが「足りないまま進めて」と言ったときだけ進め、実行の記録の `ready` に足りないものと、進めると言った人と日時を残す
- 要件の原本にコミットしていない変更があると知らせが出る。コミットしてから読む（読んだ版をコミットで残すため）
- 出てきた `read_versions` の行（読んだコミットの SHA。HEAD に要件のタグがあれば併記）を実行の記録に書く

引数: `$ARGUMENTS`

**ヘッドレス（`claude -p`）で回すとき**: `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1 CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0 timeout 10800 claude -p …` のように 2 つの環境変数を付ける。付けないと、統括の手番が終わってから 10 分で裏の担当が打ち切られ、途中の変更が残る（2026-12-25 試しの案件の実装の周で、担当 2 人が止まり 45 ファイルが残った。公式の資料の headless「終了時のバックグラウンドタスク」と環境変数の頁）。待ちの上限を無くすので、全体の上限は外の `timeout` で持つ。終わったら stderr に `Background tasks still running` の行が無いかを見る

## 始める前に（必ず）

`.claude/rules/git-start.md` の手順で main の最新を取り込む。`git fetch origin` → 作業中の変更が無ければ main は `git pull --ff-only`。作業のブランチは最新の `origin/main` から切り、作業中のブランチで続けるなら `origin/main` を取り込んでから始める。

## 0. 実行のモード

`/pj` から渡された答えがあれば使う。無ければ `.claude/skills/lead/references/qa.md` の Q&A を出す（Q2 は「設計まで」で固定）。実行の記録 `docs/00-project/runs/YYYYMMDD-HHMM-design.yaml` に `read_versions.req`（入口の確かめが出す SHA）と `ready`（入口の確かめの結果）を書く。

## 1. 初回

| 順 | 立てる担当 | 出すもの |
|---|---|---|
| 1 方式と技術の確定 | system-architect・infra-planner | `docs/02-design/00-architecture/`: C4 のコンテナ・横断的な概念・諸元・ADR と、**技術スタックの確定（tech-stack.yaml）**。要件の案（`03-system/tech-stack.yaml`）から変えたもの・決めたものは決定の記録（`DC-NNN`）に起こす → 方式設計書（DOC-D01）。**インフラ設計（`07-infra/infra-design.yaml`。infra-planner）**: 承認したインフラ方針を、環境一覧・ネットワークと通信の許可・構成・権限と秘密情報と暗号・監視・バックアップ・デプロイの流れ・コストの見積の値に落とす（インフラ設計書・環境一覧・パラメータシートの原本。インフラのリポジトリはこれを写して IaC にする。I2・I3 が 0 件） |
| 2 データと構造 | data-architect・module-designer・interface-designer | エンティティ定義（1 エンティティ 1 ファイル。要件のデータモデル（概念）DOC-R04 のエンティティを分けて属性を足し、`concept: CE-NNN` でつなぐ）・CRUD・モジュール構成・外部 IF（項目の対応・エラー・再送）・API → エンティティ一覧（D17。基本設計の論理データモデル。論理 ER 図。各エンティティに元の概念のエンティティ `concept`）とテーブル一覧（D19。詳細設計の物理データモデル。主題領域ごとの物理 ER 図）・テーブル定義書（D26。直接つながるテーブルの ER 図つき）・CRUD マトリックス（D18）・外部 IF 一覧（D15）と IF 詳細設計書（D25）・API 一覧（D16）・モジュール設計書（D02）。**移行の設計（`08-migration/`。data-architect がエンティティの後に）**: 承認した移行計画のデータを、移すまとまり・変換と洗い替えのルール・コードの読み替え・移行ツール（抽出・変換・投入・照合）・手順・検証・切り戻しと、項目の対応表に下ろす → 移行設計書（D04）・データ移行の対応表（D10） |
| 3 機能と画面 | function-designer・ux-designer（**先に ux-designer 1 人が型ごとに 1 本を書き、共通の候補を数えて型を決めてから、残りを並べる**。下の表と「共通にすべき物を見つける回」） | 機能（入力・処理・出力・エラー）・決定表・画面（レイアウト・項目・動き・メッセージ）・帳票・バッチ（失敗と再実行）・移行ツールの設計（`08-migration/migration-tools.yaml`。バッチと同じ形 → 移行ツール詳細設計書 D27。詳細設計）（画面は Skill `frontend-design` に従う。`.claude/rules/ui.md`）→ **業務ごとの基本設計書（D03。1 業務 1 ファイル。受注・在庫・○○マスタの単位で「何をするか」まで）**と一覧（機能 D11・画面 D13・帳票 D14・バッチ D12）、詳細設計の 1 件 1 ファイルの詳細設計書（機能 D21・画面 D23・帳票 D24・バッチ D22）。機能が業務に入らないと D8 が出る（機能要件の業務要件・画面の業務をつなぐか、行に `business` を書く） |
| 4 仕様とテスト | spec-writer・test-designer → spec-challenger | Gherkin・**テストの段ごとのシナリオ（内部結合 `06-tests/integration-tests.yaml`: アプリの中のつなぎで外の相手は模擬。移行ツールのつなぎは `kind: 移行` のシナリオ / 外部結合 `external-tests.yaml`: 外部 IF ごとの相手と環境と観点 / 総合 `system-tests.yaml`: 業務フローごとに通しで。導き方は schemas.md「テストの段」。`tools/level_cover.py --gaps`・`--check` の LV1〜LV4 を 0 件に）**・単体テスト仕様。**テストの点検（test-designer が書いた後に `tools/test_trace.py --gaps`・`--check` で抜けと書き方を直し、点検表 `templates/checklists/test-design.yaml` の人が見る項目を読む。TC1〜TC6。期待値が問合せの回答待ちのテストは `pending: INQ-NNN` を書き、`--pending` の一覧を PR の本文に貼る）**。challenger が攻める（点検表の人が見る項目と、機械で拾えない抜け）→ 内部結合テスト仕様書（T03）・外部結合テスト仕様書（T08）・総合テスト仕様書（T10）・単体テスト仕様書（T04。1 機能 1 ファイル）。受入テストの案（`06-tests/acceptance-tests.yaml` → 受入テスト仕様書 T09）も test-designer が書く |
| 5 図解（見せる層） | doc-visualizer | 目録の章ごとの図（構成図・データの図・画面遷移・処理の流れ）とキャプション、生成した文書 | 全章に図か「要らない理由」がある。図と定義の表が食い違わない（PNG を見て確かめる） |
| 6 要件 → アプリの設計の落とし込みの点検（段 4 の後） | spec-challenger（直すのは各段の作り手） | `uv run python tools/design_trace.py --gaps`: 要件（機能要件・想定の画面・非機能要件・業務ルール・データ）ごとに当たる設計の部品（機能・画面・API・バッチ・帳票・外部 IF・決定表・エンティティ・方式）の ID と、落ちていないもの・粗いところ（要件の入出力の項目・例外が設計に無い・要件の文を写しただけ）。表は 1 つ。データの行はデータ設計の標準（D12）、テストの側は `tools/test_trace.py` と設計の部品の ID でつながる | D19 が 0 件（非機能要件は理由つきで残してよい）。D20 は全部を読み、直すか理由を書く |
| 7 実装できるかの点検（段 6 の後） | spec-challenger（直すのは function-designer・ux-designer・interface-designer） | `uv run python tools/design_trace.py --impl`: 機能ごとに 入力と出力の型・入力の検査・決定表・使うテーブルと更新の順・トランザクションと排他・エラーと戻し・画面の項目と検索条件・API の要求と応答・API と機能の入力の一致（必須・行数・上限・選べる値。警告）・権限。点検表 `templates/checklists/implementability.yaml` の `check: 人` の項目（値の意味・丸め・締め、言い換えただけの写し、取消・出し直し・訂正の派生のデータを両方向で決めたか、外のシステムに任せた判定を結果を受ける IF で確かめるか、流し直しで相手へ返す結果が 1 回目と同じか）は読んで攻める。同じ機能を受け持つ機能・バッチ・結合テストの扱いは `uv run python tools/design_trace.py --conflicts` で並べて見る（D22: 同じエラーコードで違う状態・トランザクションの単位の違い・段の排他と DP の食い違い）。`templates/checklists/data-protection.yaml` の `check: 人` の項目（「待たせる」と書いた相手の段が同じ行を取るか）も読む | D21・D22 が 0 件。足りないものは設計の未決（問合せの候補か設計の課題）に起こしてある |

### 機能仕様・バックエンドの処理・異常とデータの保護・画面の入出力を誰がいつ書くか（2026-12-21 オーナー指摘「設計チームを回す前」）

| 段 | 担当 | 書くこと | 先に要るもの | 検査 |
|---|---|---|---|---|
| 1 | system-architect | 異常とデータの保護（`architecture.yaml` の `data_protection`。トランザクションの境界・排他（楽観ロックか悲観ロックか、どの処理でどちらかの基準）・途中で止まったとき・バッチの再開・二重登録の防止）→ 方式設計書の 6 章 | 非機能要件・点検表 `templates/checklists/data-protection.yaml` | D16 |
| 2 | data-architect・system-architect | 版の列（楽観ロック）を共通カラムとして全部のエンティティに持たせるかを合わせる | 段 1 の排他の決め事 | D16（楽観ロックで更新するテーブルに版の列） |
| 2 | module-designer | トランザクションの境界を置く層（application）と、版の比べ方・行を取る処理を持つ層（adapter） | 段 1 | — |
| 2 | interface-designer | 外部 IF の入出力の項目（`fields`。必須） | エンティティ | D5 |
| 3（最初） | function-designer | 業務ごとの機能仕様（`function-specs.yaml`。目的・使う人と場面・処理の流れ・扱うデータ・業務ルール・他の機能との関わり・例外を文で）→ 業務ごとの基本設計書の 1 枚目 | 承認した業務要件・業務フロー | D18 |
| 3 | function-designer | 機能ごとのバックエンドの処理（`backend`。検査 → 業務ルール → 計算 → 更新（テーブルと順）→ 外部 IF → 返す・トランザクションの範囲・`protection` で DP を引く）。基本設計の分（段・テーブルと順・範囲・保護）と詳細設計の分（`detail`・`on_error`・`idempotency`）を同じ行に書く | 段 1 の DP・段 2 の CRUD と外部 IF | D18 |
| 3（最初） | ux-designer（1 人） | 画面の型と共通部品（`02-screens/ui-parts.yaml`。雛形 `templates/standards/ui-parts.yaml` を写して直す）と、型ごとに 1 本（3〜5 本）の画面の詳細 → `tools/common_scan.py scan` → 候補の採否 → 型と共通の文言を確定 | 方式の横断の決め（段 1）・見た目の方針 | UI1・UI10〜UI12 |
| 3 | ux-designer | 画面の入出力（入力・出力の項目・検索条件・並び順・件数・移る先・呼ぶ API・機能）。検索条件は業務の原本から導き、番号だけにしない | 機能のバックエンドの処理・API | D17・UI1〜UI12 |

**並べて回す前に、共通の決めは 1 人が先に書く**（2026-12-24 オーナー指摘「共通部品として使ったほうが良さそうなものはないかな」）。同じ役割の担当を 2 人以上並べる前（画面・機能・API の詳細を業務で分けるとき）は、方式の横断の決め（system-architect）と画面の型と共通部品（ux-designer 1 人。型ごとに 1 本を書いて数えた後）を書き終え、そのファイルのパスを担当の依頼に入れる。型を渡さずに画面の担当 2 人を並べた試しでは、同じ 0 件の知らせが 16 通りに分かれた。

### 共通にすべき物を見つける回

`uv run python tools/common_scan.py scan` が、点検表（`templates/standards/common-parts.yaml`）と原本の数えから `docs/02-design/common-candidates.yaml` を作り直す（採否の欄は消えない）。同じ形が 3 か所以上を候補にする（3 は仮の値。試しの案件で誤検知を数えてから決める）。今の版が原本から数えるのは画面と API で、バッチ・帳票・テスト・文書は点検表の項目だけが出る。

| 回 | いつ | 採否を書く担当 |
|---|---|---|
| 1 | 段 1 の後（原本が少ないので点検表が中心） | system-architect（方式の項目）・interface-designer（API の共通の形） |
| 2 | 段 3 で型ごとに 1 本（3〜5 本）を書いた時点（全部書く前） | ux-designer・interface-designer。ここで型と共通の文言を確定し、残りの画面はそれで書く |
| 3 | 段 3 の後 | 各段の持ち主 |
| 4 | 段 4 の後 | test-designer（テストの前提と見本のデータ） |

回 2 の採否が終わる前（UI10 が残る間）は、画面の担当を並べない。回 3 の後に候補の件数と、採った・採らなかった件数を PR の本文に書く。

**要件をアプリにするのは設計チームの責任**（2026-12-21 オーナー指摘「RFP とかだとシステムへ落ちていないことが多い。設計チームでよりアプリケーションとしての設計を行っているか、抜け漏れないか、詳細設計→実装することが可能なのかはよくよく考慮してほしい」）。RFP から来た要件は、業務の言葉のままで画面・API・テーブル・判断の組に落ちていないことが多い。設計チームは要件の文を設計の原本へ写して終わりにせず、入出力の項目と型・判断の条件と結果・更新の順と戻し・使う人まで決めて、作る人が迷わない粒度にする。決められないものは推して埋めず、段 6・7 で設計の未決（問合せの候補 `shared/candidates/` か設計の課題）に起こす。

段 3 の後のリードの確かめ: 業務ごとの基本設計書の 1 枚目（機能仕様）を開いて、表の項目名の並べ直しでなく文になっているかを読む。D16〜D21 と D5 の警告は PR の本文に件数を書く（設計の承認 `--release spec` では D16・D18 の欠けと D5 の項目の無い IF はエラー。D17 は警告のまま）。

チームメイトは段ごとに 3〜5 人まで。Agent Teams が使えないときは同じ名前の Subagent を呼ぶ。YAML の形は `.claude/skills/design-docs/references/schemas.md` をパスで渡す。

各段の後に:
1. `uv run python tools/spec_check.py` を回す（D1〜D8・G・U・移行の設計は Z5）
2. data-architect が書いたら `uv run python tools/gen_ddl.py` で DDL を作る。データ設計の標準（`templates/standards/data.yaml`。共通カラム・履歴の持ち方・名前・概念のエンティティと業務の状態からの網羅・第 3 正規形・ER）を守っているかを `uv run python tools/data_std.py`（spec_check の D9〜D15）で見て、エラーが残れば data-architect に返す。設計の文とデータの突き合わせ（文に出る表・番号の採り方・CRUD の先送りの D18、状態の遷移の行き止まりと決定表との語の D23、操作した人の列の D24）は spec_check で出る（function-designer の文が元のものは function-designer にも返す）。数が少ないときは design-reviewer のデータの観点で、機能要件の名詞から見た抜けも見る
3. 設計できない粒度の要件は、推測で埋めずに問合せの候補として要件定義のリード（PM）に回す
   - **設計の途中で要件に戻るのはふつうのこと**。要件の直しが要ると分かったら、直す担当（要件の行の持ち主）が要件の原本を直すか、要件定義のリードに渡す。推測で設計の側だけ合わせない。直したら次の段の前に `tools/impact.py --stage 設計 --record`（既定は前回の設計チームが読んだ版からの差）で設計に響く組を出し、その担当を呼ぶ（確かめ方は 2 章の 2）
4. 実行の記録に段の結果を足し、上限の残りを確かめる（`qa.md` §6）

## 2. 改訂（要件が直った・設計への指摘が来た）

0. 入口の確かめ（`spec_check.py --ready design`）を回す。足りなければ初回と同じく止まる
1. `uv run python tools/impact.py --stage 設計 --record`（既定で、前回の設計チームの実行の記録の `read_versions.req` の SHA から今の原本までを比べる。`--from <SHA かタグ>` で指定もできる）で、変わった決定・要件の ID（起点）と、それを指す設計の後の文書（画面・API・エンティティ・決定表・シナリオ・UT）の組を出し、`docs/00-project/impact-reviews.yaml` に要確認として足す。根拠の参照はたどらず、注記だけの変更は組にしない。設計の行を経てだけ届く組（例: 機能 → 部品 → 単体テスト仕様）は「後の段で確かめる組」として記録に残る
2. 出てきたファイルの担当だけを呼んで直させる。直した行には `decided_by: [DC-NNN]` を付けさせる。担当は組ごとに、直したか直さなくてよいかを `uv run python tools/impact.py confirm <組の ID> --by <呼び名> --result 直した|直さなくてよい --note "…"` で残す
3. spec-writer・test-designer は、Skill `spec-gen`・`test-plan` の「改訂のとき」に従う。期待値を変えたものは PR の本文に「前 → 後」の表を置く
4. 設計の行を直し終えたら `uv run python tools/impact.py --stage 単体テスト仕様 --record`（受け入れのシナリオも要るときは `--stage 受け入れ --record`）で後の段で確かめる組を要確認に出し、spec-writer・test-designer が 2 と同じく `confirm` で閉じる。段の終わりに要確認が 0 件であることを確かめる（`spec_check.py` の OB5。設計の承認 `--release spec` ではエラー）。残る組は PR の本文に組の ID と理由を書く
5. 前の凍結の版との差を確かめる: `uv run python tools/impact.py --from <前の spec/vN>`。実装のループに渡す feature の一覧を PR の本文に書く
6. 案件概要（DOC-X05。社内向け。置き場所は成果物一覧の対応表 `_trace.html`）を `uv run python tools/render.py` で作り直し、13 章「前回からの変化」に要確認の組が残っていないこと、冒頭の札の作った日が今日であることを見る

### 追加開発（合意した後の変更の要求）のとき

変更の番号 1 つから、理由・前と後・影響・承認・反映した版までたどれるようにする。承認の記録が main に入る前に、原本・`specs/`・試験・コードを変えない（`spec_check.py` の CH11）。

1. **起票**: 範囲・日程・費用のどれかが変わる物と、原則を変える物は変更管理台帳（`docs/00-project/changes.yaml`）に起こす。ほかの小さな直しは、台帳に起こさず問合せと決定の記録で直す
2. **中身を書く**: `uv run python tools/change_log.py draft --cr CR-NNN --at <番号:欄[:何番目]>` で雛形を作り（前の文は原本から写る）、後の文・残す値・守る原則・受け入れの条件・決めてほしいことを書く。原則を変える・足す・やめるときは、`--at FN-NNN:principles:1` で前と後の文も書く。決めてほしいことは、承認の前に全部 `answer` を書く。形は `req-docs` の schemas.md「変更の中身」。新しい機能は `--at 新規:名前` とし、番号は承認の後に振る。`uv run python tools/change_log.py show CR-NNN` で影響する所を見て、台帳の日程・費用・品質の影響を人に書いてもらう
3. **承認**: 台帳と中身のファイルを PR で main に入れ、変更管理台帳の Excel を発注元に見せる。承認は、人が GitHub の画面で workflow「変更の承認」（`change-approve`）を受託側と発注元で 1 回ずつ起動して記録する（担当もリードも起動しない。hook と CI が止める）。**1 本目を main に入れてから、2 本目を起動する**（開いている間は workflow が断る）。却下も同じ workflow で記録する。承認の欄と判断は手で書かない。main に入った承認は動かないので、直す・やめるときは新しい番号で起こし、中身の `withdraws` に前の番号を書く
4. **決定の記録**: 承認が main に入ったら、`decisions.yaml` に DC を 1 件足し、`affects` に変える番号を書く
5. **原本に移す**: 後の文を、要件と設計の行へ**一字も変えずに**移し、`decided_by` に DC の番号を付ける。残すと決めた項目は、残す先のデータに足す。文を直したくなったら、新しい番号で起こして承認を受ける（承認した中身は変えられない。CH13）
6. **影響の確認**: 上の 1〜5 の手順（`impact.py --record` → `confirm`）で、後の文書・シナリオ・単体テスト仕様を直す。前の文の値が残る所（CH12.残り）も見て、終わったら `uv run python tools/change_log.py reviewed CR-NNN --by <担当>` で記録を残す（無いと凍結が止まる）
7. **凍結**: 次の節と「6. 凍結」のとおり。承認した変更が原本に入っていないと止まる（CH12）。次より後の版に入れる件は、台帳の `target_version` に版（`spec/vN`）を書く
8. **実装**: `/build-loop` の改訂で、変わったシナリオと単体テストだけを赤にしてから直す
9. **反映した版を書く**: 台帳の `fixed_version` に凍結の版（`spec/vN`）を書く。書くと、変わった原則に「いつから・由来」が出る。承認した変更が原本に入っていないと、フェーズを締められない（`phase_close.py`）

## 3. 続き

前回の実行の記録の `stages` を読み、終わった段は飛ばす。

## 4. レビュー

段 5 の後に `design-reviewer` を観点（データ・セキュリティ・テストのしやすさ・図と詳細・技術スタックと非機能要件の合致・画面の揃い。画面の無い案件は画面の揃いを呼ばない）ごとに呼ぶ。「画面の揃い」の観点には、`uv run python tools/common_scan.py scan` の表と UI の残りを渡す。「図と詳細」の観点には、生成した文書と `visual_check` の PNG のパスを渡す。「テストのしやすさ」の観点には、`uv run python tools/test_trace.py --gaps` の表と TC1〜TC6 の残りを渡す。

0.85 未満の観点は直し（回数と段は HARNESS「レビューの段上げ」）、**直した後に同じ観点の design-reviewer をもう一度呼んで採り直す**（採り直さずに PR を出さない。2026-12-21 試しの案件の設計チームの初回で、5 観点とも 0.85 未満のまま直す前の点で PR を出した）。

- 段を上げて採り直しても 0.85 未満が残る観点は、採り直した後の点と理由（直さなかった指摘・直せなかった理由）を PR の本文の**先頭**に書く
- 「テストのしやすさ」で TC1（総合テストが無い要件）が残るときは、要件定義のリードへの依頼（問合せの候補か要件の課題）を起こしたかを確かめ、無ければ起こす。総合テストは要件の test-plan の持ち物で、設計チームは書かない。依頼の ID を PR の本文に書く

## 5. 終わり方（必ず PR まで出す）

1. `uv run python tools/spec_check.py`・`uv run python tools/gen_ddl.py --check`・`uv run python tools/render.py --office-fit off`（人が読む形は `deliverables/`。Git で管理する）
   - 設計の承認（`spec_check --release spec`）では、インフラ設計が無い・節が空・行の欄が欠けている（I2）、方針と環境が食い違う（I3）とエラー（ふだんは警告）
   - 続けて Skill `visual-check`。崩れは原本・`layout:` で直して作り直す（1 回まで）。残りは PR に書く
   - **WBS の設計以降の行を設計の原本に合わせる**（リードが行う）: 先に `uv run python tools/wbs_plan.py phases` で大日程の第 1 階層がフェーズの原本の単位（基本設計・詳細設計・実装・内部結合テスト・外部結合テスト・総合テスト・受入テスト・移行）かを見る。「設計」「テスト」のように束ねていれば `phases --write` で分ける（WBS の行・大日程・全体テスト計画の段・見積・フェーズ完了台帳を一緒に直す。承認したフェーズを分けることになるときは書かずに止まるので PM に知らせる）。続けて `uv run python tools/wbs_plan.py from-design` で差を見せ、`--write` で `plan.yaml` の `wbs` に書く。`--write` の後に作業の前後関係（文書のつながり・ゲート・使うデータを作る機能の実装が先か・単体 → 結合 → 総合）も自動で直し、作った行をフェーズの中で前後関係の順に割り付ける（`uv run python tools/wbs_plan.py deps` で見るだけもできる）。人が書いた日付の行を動かす案と、「計画がフェーズに入りきらない」のエラーが出たら PM に知らせて判断を仰ぐ（人の行は PM が認めたら `deps --write --move-human`）
     基本設計は L4 = 業務・L5 = 業務ごとの基本設計書（と共通の方式・一覧・結合テスト）、詳細設計と実装は L4 = 画面（画面の無い処理はバッチ・外部 IF など）・L5 = 1 件ごとの詳細設計書・単体テスト仕様書・機能名。要件の段で作った仮の行は置き換わり、人が書いた行は直さない。
     「原本に無くなった行」と「同じフェーズの人の行」は消さずに PR に書き、PM に消すかを決めてもらう。書いたら `render.py --office-fit off` をもう一度
2. ブランチ `design/{YYYY-MM-DD}-{要旨}` で `git add docs/02-design specs db docs/00-project docs/01-requirements/04-plan/plan.yaml deliverables .harness/made-files.txt`（設計の途中で要件の原本を直したときは、その要件のファイルも足す。PR の本文に直した要件の ID を書く）→ commit → `git push origin <ブランチ>`
3. `uv run python tools/gh_rest.py pr-create --draft --title "…" --body-file <本文のファイル>`。本文の先頭: レビューで 0.85 未満が残った観点（採り直した後の点と理由）と、要件の側へ回した依頼（TC1 の残りなど）。無ければ「0.85 未満の観点なし」と書く。続けて: 読んだ要件の版（SHA。タグがあれば併記）・入口の確かめの結果（足りないまま進めたなら、足りないものと進めると言った人）・入口・書いた/直したファイルと件数・spec-check の結果・レビューの点（直す前と採り直した後）・確定した技術スタック・起こした決定・問合せに回したもの・**確かめていないこと**
4. 実行の記録を閉じて同じ PR に push する

## 6. 凍結

1. `spec_check.py --release spec` が通ることを確かめる。警告の重さは優先度（`templates/standards/check-levels.yaml`）で決まり、高は直す。中は直すか、直さないなら `docs/00-project/check-waivers.yaml` に残す理由（番号・場所・理由・承認した人・期限）を書く（承認するのは人。AI が `approved_by` を埋めない）
2. 通ったら `spec_check.py --release spec --record-gate spec/vN` でゲートの記録（`docs/00-project/gate-log.yaml`）を足し、PR に入れて main にマージする（残った中の警告は、2 回のゲートに残るか、直した後に再び出ると高に格上げする）
3. 人（設計の担当・PM・業務の担当）が承認したら、Actions の `spec-release` を起動してもらう（`gh workflow run spec-release -f version=N`）。**タグは手で打たない**

**一部の feature だけ先に凍結する**（`spec-release` の入力 `features`）ときは、手順 1・2 の `spec_check.py` に `--features`（凍結する feature。前の版で凍結した分も含める）を付ける。その feature に関わる指摘だけで止まり、ほかは「部分の凍結の対象外」の警告になる（範囲は feature の `@FN` のタグ）。どの機能にも結びつかない問合せは止まるので、`blocks` に止める機能を書いてそろえる。`blocks` の共通の画面・表は、それを使う機能にも掛かる。機能へたどれない先が混ざる問合せも止まる

## しないこと

- 待つために `sleep` で時間を使わない
- 一時のファイル・スクリプトは `.claude/state/tmp/` に置く（Git に入らない）。`/tmp`・`out/` に置かない
- 設計で見つけた問合せの候補は、担当が `docs/01-requirements/shared/candidates/{担当}.yaml` に `C-{略}-NN` で書く（stage は「設計」）。段の終わりにリードが `uv run python tools/inquiries.py merge` → `link` を回す
- 確定していない技術を設計に持ち込まない（要るなら決定の記録の候補にして人に回す）
