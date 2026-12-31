# 汎用版の同期・Skill の一覧・困ったとき

この頁は、汎用版を直したときの同期の手順と、Skill の一覧と、困ったときの対処をまとめる。

| 項目 | 内容 |
|---|---|
| 対象 | 汎用版（版は[改版履歴](./changelog.md)） |
| 読む人 | 汎用版の担当・案件の全員 |
| 関連 | [はじめに](./guide-start.md)・[ハーネスの設計](./harness-design.md) |

## この頁でできること

- 汎用版を直したとき、案件のリポジトリへ PR で同期する（`/sync-projects`）
- AI のチームが使ったトークンと費用を記録し、頁で見る（`/usage-report`）
- どの Skill を人が起動するか・どの章に手順があるかを引く
- 困ったときの症状から対処を引く。時間切れで止まったヘッドレスの実行を再開する

## PM が見る要点

| 見る点 | 内容 |
|---|---|
| いつ回すか | 汎用版を直したときに同期する。止まったとき・エラーのときに引く |
| 次へ進む条件 | 同期の PR を人が確かめてマージする |
| PM が判断する所 | 同期する案件・衝突したファイルはどちらを残すか・依存の追加 |

## 担当者の早見表

| やりたいこと | コマンド・操作 | この頁の節 |
|---|---|---|
| 汎用版の直しを案件に配る | 汎用版で `/sync-projects` | [汎用版を直したとき（/sync-projects）](#s-汎用版を直したとき-sync-projects) |
| 配る前に差分だけを見る | `sync_projects.py --repo … --dry-run` | [汎用版を直したとき（/sync-projects）](#s-汎用版を直したとき-sync-projects) |
| 増えた依存を入れる | `uv add`（案件で 1 回） | [依存が増えたとき（pyproject.toml は同期しない）](#s-依存が増えたとき-pyproject-toml-は同期しない) |
| どの Skill を使うかを引く | — | [Skill の一覧](#s-Skill-の一覧) |
| 案件の状況を知る | `/status` | [入口のコマンド](#s-入口のコマンド) |
| 案件からの要望を集める | 汎用版で `collect_feedback.py` | [入口のコマンド](#s-入口のコマンド) |
| AI の利用量と費用を見る | 案件で `/usage-report` | [AI の利用量と費用（/usage-report）](#s-AI-の利用量と費用-usage-report) |
| 守りが何を止めるかを引く | — | [hooks の一覧](#s-hooks-の一覧) |
| 症状から対処を引く | — | [困ったとき](#s-困ったとき) |
| 時間切れから再開する | `claude -p --model opus --resume {セッション ID}` | [時間切れからの再開（ヘッドレス）](#s-時間切れからの再開-ヘッドレス) |

## 入口のコマンド

| 打つ場所 | コマンド | 備考 |
|---|---|---|
| 汎用版のリポジトリ | `/sync-projects` | 案件のリポジトリへ同期の PR を出す |
| 案件のリポジトリ | `/status` | 案件の状態（フェーズゲート・問合せ・未決・検査・ループ）を答える |
| 汎用版のリポジトリ | `bin/collect_feedback.py` | 案件から集めた汎用版への要望を並べる（[要件定義チームの頁](./guide-req.md)の「文書の壁打ち」） |

## 作業を始める前に（main の最新）

どの作業・どのチームから始める場合も、先に main の最新を取り込む（2026-12-22 の決定）。

| どこで | 決まりの場所 | 機械の知らせ |
|---|---|---|
| 案件のリポジトリ（アプリ・インフラ） | `.claude/rules/git-start.md`（いつも読み込まれる）。チームの Skill の最初の段がここを指す | セッションの始めに、手元の `main` が `origin/main` より遅れていれば 1 行で知らせる（hook `check_fresh.py`。取得は 5 秒で打ち切り、pull はしない） |
| 汎用版のリポジトリ | ルートの `CLAUDE.md`「作業を始める前に」 | `bin/sync_projects.py`・`bin/new_project.py` が、手元の版が `origin/main` より遅れていれば知らせる |

手順は、`git fetch origin` → 作業中の変更が無ければ `main` を `git pull --ff-only` → 作業のブランチは最新の `origin/main` から切る。作業中のブランチで続けるときは、`origin/main` を取り込んでから始める。作業中の変更があるときは、何も動かさず人に見せる。

この手順の `git fetch`・`git pull --ff-only`・`git merge origin/main` は、案件の `settings.json` の許可の一覧に入れてある（確認の問いを出さないため）。

## 汎用版を直したとき（`/sync-projects`）

<p class="scene" markdown="1">場面: 汎用版を直した。案件のリポジトリへ配りたい。</p>

<div class="steps" markdown="1">

1. 汎用版のリポジトリを、配りたい状態（ふだんは最新の `main`）にする。手元の中身がそのまま配られる。
2. 汎用版のリポジトリで `/sync-projects` を打つ。
3. 版と遅れの表から、当てる案件を選ぶ。
4. 書き込まない形（dry-run）の結果で、件数と衝突のファイルを確かめて進める。
5. 案件ごとに出る PR を読み、衝突を決めて、マージする。PR に「CLAUDE.md の読み込み」が出たら、案内の 1 行を案件の `CLAUDE.md` に足す。PR の「成果物の作り直し」が「自動で作り直せなかった」なら、書かれた手順で作り直して PR に足してからマージする。

</div>

```claude 汎用版のリポジトリ
/sync-projects
```

<div class="auto" markdown="1">

- トピック `growthnow-project` の付いたリポジトリを、版と遅れの表で並べる
- 当てる前に、リポジトリごとの「足す・上書き・消す・衝突」の件数と衝突のファイルを見せる
- 案件にブランチ `chore/harness-sync-{版}-{コミット}` を作り、コミット・push・PR まで行う。マージはしない
- 道具・様式・目録（`tools/`・`templates/`・`docs/documents.yaml`）が変わり、案件に `deliverables/` があれば、案件で `render.py --office-fit off` を回し、作り直した成果物を同じ PR の別のコミットにする（崩れのエラーが残っても、書けた分は入れて、エラーを PR に挙げる）

</div>

<div class="check" markdown="1">

- dry-run の件数と、衝突のファイル
- 成果物の作り直しは PowerPoint で高さを測らない。作り直されたスライドは、表の重なりを開いて見る
- 画像で確かめる `visual_check` の既定は LibreOffice である（本物の Office は `--engine office` を指定したときだけ）。道具が変わる同期では全部の文書が対象になり、時間がかかる。案件の CI は形式の組ごと（xlsx は 3 つ）の job に分けて回す（[後でやることの 169](./backlog.md)）
- 案件の CI の `test` は、同期の PR（枝が `chore/harness-sync-`）では汎用版の道具のテストを全部回す。ふだんの PR は重いファイルを外す（案件のテストはいつも全部）。全部を回したい PR にはラベル `full-test` を付ける
- 案件の CI の `test` は PostgreSQL 17 を立てて `db/schema.sql` を流す。画面を通す結合（`@e2e` と `tests/e2e/`）は PR の CI では飛ぶので、手元で回して結果を PR に書く。毎晩の `nightly` が main で `tests/e2e/`・道具の試験の全件・原本の検査を回し、落ちたら Issue を立てる。`tests/e2e/` がある案件は `docker/e2e-up.sh`（起動の台本）を置くまで `nightly` が落ちる
- 毎晩の道具の試験の全件は、main が前に全件へ合格した晩と同じ版なら飛ばす（実行の要約に「前に合格した版と同じなので飛ばした」と版と日が出る）。回すのは、手で起動した・実行を回し直した・前の晩が成功でない・記録が無い・版が変わった・全件の合格が 1 週間より前・GitHub の記録が読めない、のいずれか。原本の検査（期限切れの判定がある）と画面の試験（アプリと見本データが日付で変わりうる）は毎晩回す。道具の試験は LibreOffice と Chromium を入れずに回すので、LibreOffice・Chromium が要る試験は毎晩も飛ぶ
- 非公開の案件では、毎晩の実行の時間がアカウントの込みの利用額（Team は月 18 USD）から引かれる。道具の試験の全件は、汎用版の 4 CPU の実測（6 組で延べ約 57 分）から、2 CPU で倍と見る見積もりで 1 回約 115 分・0.7 USD（実測していない）。30 晩毎回なら約 3,450 分・約 21 USD、main が 1 か月変わらなければ 5 回で約 575 分・約 3.5 USD、main が毎日変われば減らない。原本の検査と画面の試験の分は、この外にかかる。支払いの設定が無いと、込みの分を使い切った時点で Actions が止まり、必須の検査が返らなくなる
- 案件の CI は、道具の試験（`tools`。全部のときは 6 組）・案件のテスト（`app`）・画面のプログラムの型の確かめと組み立て（`web`。Node 24 で回す。`src/web/package.json` に `typecheck` と `build` が要り、`npm ci` を使うので `src/web/package-lock.json` も要る）・まとめ（`test`）の job に分かれる。必須の検査は今までどおり `test` だけでよい。組ごとの結果と時間、時間切れかどうかは、実行の頁の要約に出る
- 案件で `.github/workflows/ci.yml` を書き換えていると、CI の新しい形は入らず衝突に出る（`tools/` の道具だけが入り、案件の `ci.yml` は今までどおり動く）。ただし、書き換えた `ci.yml` が `tools/ci_result.py` を呼んでいて `web` の job が無いと、まとめの `test` が「web: 結果が無い」で落ちる（下の形で `web` の job を足し、`test` の `needs` にも入れる）。`.harness/conflicts/.github/workflows/ci.yml` を元に、案件で足した段を `app` の job へ移して取り込む
- 衝突したファイルは、どちらを残すか。汎用版の版は `.harness/conflicts/` にあり、PR に含まれる
- 汎用版の版を取り込むなら手で合わせ、`.harness/conflicts/` を消してからマージする

</div>

<details class="note" markdown="1">
<summary>補足: 手元で打つコマンド</summary>

```bash 汎用版のリポジトリ
uv run python bin/sync_projects.py --list                                  # 案件の一覧と版の遅れ
uv run python bin/sync_projects.py --repo SAS-Sasao/{name} --dry-run       # 差分を見るだけ（書き込まない）
uv run python bin/sync_projects.py --repo SAS-Sasao/{name}                 # ブランチ・コミット・push・PR
```

```bash 案件のリポジトリ（自動で作り直せなかったとき。同期のブランチで）
uv run python tools/render.py --office-fit off
git add -A deliverables .harness/made-files.txt
git commit -m "docs: 同期の後の成果物の作り直し"
git push origin HEAD
```

```bash 案件のリポジトリ（同期のブランチで、画像の確かめ）
uv run python tools/visual_check.py --changed-from origin/main --engine libreoffice
```

</details>

### 同期できる案件

| 案件のリポジトリの状態 | 同期できるか |
|---|---|
| `.harness/lock.yaml` があり、トピック `growthnow-project` が付いている | 一覧（`--list`）に出る。選んで当てる |
| `.harness/lock.yaml` はあるが、トピックが無い | 一覧に出ない。`/sync-projects {owner}/{name}`（コマンドなら `--repo`）で名指しすれば当てられる |
| `.harness/lock.yaml` が無い | 同期できない。後から lock を作るコマンドは無い（未実装） |

`/new-project` で作った案件には、lock とトピックの両方が付く。

### ファイルごとの扱い

lock には、写した汎用版の版・コミットと、同期の対象のファイルごとの sha256 がある（試しの案件で 311 件）。同期は、**前回（lock）・案件の今・汎用版の今** の 3 つを比べて決める。

| ファイルの状態 | 同期での扱い |
|---|---|
| 汎用版で増えた | 足す |
| 案件で変えていない（汎用版は変わった） | 上書きする |
| 案件と汎用版が同じ | 何もしない |
| 案件で書き換えた・消した。または同じ名前のファイルが先にある | 上書きしない（衝突）。汎用版の版を `.harness/conflicts/` に置き、PR に挙げる |
| 汎用版で消え、案件では変えていない | 消す |
| 汎用版で消えたが、案件で変えた | 残す（衝突）。PR に挙げる |
| 作るときに 1 度だけコピーしたもの（`CLAUDE.md`・`project.yaml`・`src/` など） | 触らない |

同期の対象は、汎用版の `harness.yaml` の `sync` に書いてある（`.claude/` の担当・Skill・hooks・rules、`tools/`、workflow、`templates/`、`docs/documents.yaml` など。インフラのリポジトリは一部だけ）。

知っておくと迷わないこと。

- 案件で書き換えたまま残したファイルは、次の同期でも衝突に出る
- ファイルの差が 0 件でも、汎用版のコミットが進んでいれば、lock だけを直す PR が出る
- 一覧の「遅れ」はコミットの数である。文書だけのコミットも数える

### 改版者を埋める（2 版目以後の承認を記録した案件）

<p class="scene" markdown="1">場面: 改版履歴に改版者・レビュー者・改版した所の列が増えた版を同期した。前に記録した版にはこの 3 つが無く、次のフェーズゲートでエラーになる。</p>

<div class="steps" markdown="1">

1. 同期の PR を入れた後、案件のリポジトリで検査を回す。抜けている版ごとに、付く文書・何件目か・書く項目が 1 行ずつ出る。
2. `docs/00-project/revisions.yaml` のその版の記録に `changes` を足し、`by`（改版者）・`place`（改版した所）・`summary`（変更の概要）・`reviewed_by`（レビュー者）を書く。人は参画者の ID で書く。
3. 名前の分からない人は、参画者の表（`stakeholders.yaml`）に役割だけの行（`name` は書かない）を足して、その ID を書く。文書には「役割（名前は未確認）」と出る。
4. 検査をもう一度回し、改版の記録の行が消えたことを見てから、成果物を作り直す。

</div>

初版の改版者とレビュー者の抜けは、検査では止まらない。改版履歴と表紙に「未記入」と出るので、分かれば同じ形で書く。

<details class="note" markdown="1">
<summary>補足: 検査のコマンド</summary>

```bash 案件のリポジトリ
uv run python tools/spec_check.py | grep "改版の記録"
```

</details>

### 依存が増えたとき（`pyproject.toml` は同期しない）

<p class="scene" markdown="1">場面: 汎用版で依存が増えた。`pyproject.toml` は作るときに 1 度だけコピーするので、同期では入らない。</p>

<div class="steps" markdown="1">

1. 同期の PR を入れた後、案件のリポジトリで依存を足す。版は汎用版の `payload/pyproject.toml` と同じにする。
2. 新しく増えた設定（`docs/lists.yaml`・`docs/00-project/harness-feedback.yaml`）が案件に無ければ、汎用版の `payload/docs/` から写す。

</div>

`docs/documents.yaml` は同期の対象なので写さなくてよい。

<details class="note" markdown="1">
<summary>補足: 依存を足すコマンド</summary>

```bash 案件のリポジトリ
uv add --dev playwright==1.66.1 pymupdf==2.3 python-pptx==1.0.2
uv run playwright install chromium
```

</details>

## Skill の一覧

人が起動するのは「人が起動」の欄に ○ が付いたもの。それ以外は、チームのリードや担当が中で使う手順で、人が直接呼ぶことはふだん無い（呼んでも動く）。

**汎用版のリポジトリ**

| Skill | 人が起動 | 何をするか | 手順の頁 |
|---|---|---|---|
| `/new-project` | ○ | 汎用版から案件のリポジトリ（アプリ・インフラ）を作る。リポジトリ名・公開範囲・Pages などを Q&A で聞く | [はじめに](./guide-start.md) |
| `/sync-projects` | ○ | 汎用版の更新を、選んだ案件のリポジトリへ PR で同期する | この頁 |

**案件のリポジトリ（アプリ）**

| Skill | 人が起動 | 何をするか | 手順の頁 |
|---|---|---|---|
| `/lead` | ○ | 案件リード。「進めて」でそのまま対応し、任せる・戻り・止めるも受ける | [案件リード](./guide-lead.md) |
| `/pj` | ○ | 回し方を決めて始める入口（互換）。入口（初回・改訂・PoC・続き・壁打ち）・どこまで・環境・上限を Q&A で決め、`/lead 始める` として回す | [はじめに](./guide-start.md) |
| `/doc-talk` | ○ | 文書の壁打ち。成果物を見ながら人と話して、原本・体裁・図の元を直す。生成器の不具合は汎用版への要望に残す | [要件定義チーム](./guide-req.md) |
| `/feedback-intake` | ○（ふだんは案件リードが自分で使う） | 人の指摘の取り込み。原文・目的・仕分け・行き先・止める検査を指摘の台帳（`docs/00-project/lead/feedback.yaml`）に 1 行足し、どの案件にも要るものは汎用版への要望に上げる。流れ漏れは `tools/feedback_ledger.py check` が止める | [案件リード](./guide-lead.md) |
| `/doc-import` | ○ | 取込の入口。`deliverables/_incoming/` に置いた手で直した文書・議事録・回答の入った問合せ一覧の Excel を原本の YAML に取り込み、全文書を作り直して PR に積む（マージの後でも） | [要件定義チーム](./guide-req.md) |
| `/estimate` | ○ | 見積の単金・作業日数を対話で設定し、規模 × 単位あたりの日数 × 単金 で費用を算出する（前回との差を見せる） | [PJ 管理チーム](./guide-pj.md) |
| `/status` | ○ | 案件の状態（フェーズゲート・問合せ・未決・検査・ループ）を答える | — |
| `/usage-report` | ○ | AI のチームが使ったトークンと費用を記録に足し、頁を作って PR を出す | この頁 |
| `/req-team` | ○（ふだんは `/pj` から） | 要件定義チームを編成し、要件定義書一式を作る・直す。大規模ではシステム要件定義書をサブシステムごとに分ける（`--mode 分割`） | [要件定義チーム](./guide-req.md) |
| `/design-team` | ○（同上） | 設計チームを編成し、技術スタックの確定・業務ごとの基本設計書と一覧・詳細設計書・結合テストのシナリオ・AI 用の設計書・単体テスト仕様を作る | [設計チーム](./guide-design.md) |
| `/env-setup` | ○（同上） | 確定した技術スタックから開発の環境（Docker・compose・devcontainer）を用意する | [実装チーム](./guide-build.md) |
| `/build-loop` | ○（同上） | 凍結した仕様の 1 つの feature について、テスト → 実装 → レビュー → エビデンスのループを回す。デプロイのモード（`local` 既定・`poc`・`aws`）。`poc`・`aws` は環境が用意されていなければフェーズゲートで止まる | [実装チーム](./guide-build.md) |
| `/poc` | ○（同上） | 一部の機能だけ先に作り、Vercel + Neon に出して画面の動きを見せる | [実装チーム](./guide-build.md)（PoC） |
| `doc-render` | — | 原本の YAML を目録と様式に流し込み、`deliverables/` に HTML・PowerPoint・Excel（公的な様式は Word・Excel）を作る | [要件定義チーム](./guide-req.md) |
| `visual-check` | — | 人が読む形と画面を実際に描いて、見かけの崩れを確かめて直す（各チームが PR の前に使う） | [要件定義チーム](./guide-req.md) |
| `req-extract` | — | RFP・議事録などを読み、RFP 項目一覧と入力の整理表にする（req-elicitor） | — |
| `req-docs` | — | 要件定義書一式の YAML の形と書き方（要件定義チームの担当） | — |
| `design-docs` | — | 基本設計の原本（業務ごとの基本設計書・一覧・詳細設計書・結合テストの元）と詳細の YAML の形と書き方（設計チームの担当） | — |
| `spec-gen` | — | AI 用の設計書（Gherkin）の書き方（spec-writer） | — |
| `test-plan` | — | 単体テスト仕様の書き方と網羅の条件（test-designer） | — |
| `review` | — | 観点を分けた AI のレビューの採点の形（各レビュアー） | — |

**案件のリポジトリ（インフラ）**

| Skill | 人が起動 | 何をするか | 手順の頁 |
|---|---|---|---|
| `/infra-team` | ○ | インフラのチームを編成し、アプリのリポジトリのインフラ設計を写して IaC を書き、plan をレビューする。PoC は反映まで、AWS は承認待ちまで。反映と疎通の後にアプリのリポジトリの環境の記録を直す PR | [インフラ](./guide-infra.md) |

## hooks の一覧

hooks は、Claude Code が決まった時に自動で動かす小さな確かめである。どのチームで回しても同じ物が動く。止めたときは、理由がメッセージに出る。

| 名前 | 動く時 | すること | アプリ | インフラ |
|---|---|---|---|---|
| `session_start` | `SessionStart` | 案件の状態（枝・凍結の版・未回答の問合せなど）を読んで渡す | ○ | ○ |
| `check_fresh` | `SessionStart` | 手元の main が遅れていたら知らせる | ○ | ○ |
| `prompt_guard` | `UserPromptSubmit` | 貼り付けた文に、メールアドレス・電話番号らしい文字があれば知らせる | ○ | ○ |
| `guard_write` | `PreToolUse` | **止める**: 担当ごとに決めた場所の外への書き込み。確定したテストなど、合格の条件の書き換え | ○ | ○ |
| `guard_bash` | `PreToolUse` | **止める**: force push・main への push・承認のタグ・秘密情報の読み出し・動く環境への反映と削除 | ○ | ○ |
| `guard_mcp` | `PreToolUse` | **止める**: 人がいない間に、外のサービスへ送る MCP の道具 | ○ | — |
| `post_edit` | `PostToolUse` | 書いた YAML・Gherkin が読めるかを確かめて知らせる | ○ | — |
| `mask_mcp` | `PostToolUse` | MCP で読んだ文の個人の情報を、AI に渡す前に伏せる | ○ | ○ |
| `stop_check` | `Stop` | **終わらせない**: 実装のループで検査が落ちたまま・案件リードの記録が権限の表に合わないまま | ○ | — |
| `reviewer_stop` | `SubagentStop` | **終わらせない**: レビュアーの出力が、決めた JSON の形でない | ○ | ○ |
| `task_completed` | `TaskCompleted` | **完了にしない**: 壊れた YAML・実在しない番号・Gherkin の構文の誤りが残っている | ○ | — |
| `session_end` | `SessionEnd` | 実行の記録を手元に残す（Git には入れない） | ○ | ○ |

書いてよい場所は `.claude/hooks/policy.json` が決める。守りはコマンドの文字列を見るので、見分けられない形が残る。最後の守りは main の枝の保護である（[守りの限界](./guide-lead.md#s-守りの限界)）。

## AI の利用量と費用（`/usage-report`）

<p class="scene" markdown="1">場面: チームを回した。何にいくら掛かったかを残して、頁で見たい。</p>

<div class="steps" markdown="1">

1. チームを回した PC で、案件のリポジトリを開く（対話の記録はその PC の `~/.claude/projects/` にある）。
2. 費用を見せてよい相手を確かめる。Pages は誰でも開けることがある。出さないときは `gh variable set USAGE_PAGES --body off` を打つ。
3. `/usage-report` を打つ。
4. 出た PR の合計と「確かめていないこと」を読む。PR はドラフトなので、GitHub の PR の画面で「Ready for review」を押してからマージする（ドラフトを外す口は GitHub の REST に無く、クラウドのセッションからは外せない）。
5. 手元の `docs/00-project/usage/index.html` か、Pages の `usage/` を開く。

</div>

```claude 案件のリポジトリ
/usage-report
```

<div class="auto" markdown="1">

- この PC の、このリポジトリの対話の記録を読み、呼び出し 1 回を 1 行の数にして `docs/00-project/usage/` に足す。同じ呼び出しは 2 度足さない
- 会話の中身・指示の文・ファイルのパス・個人の情報は入れない
- 期間の合計・日ごとの費用・回からの掘り下げ・作業の種類・注意の一覧を 1 つの頁にする
- ブランチ `usage/{日付}` に記録と頁をコミットして、ドラフトの PR を出す。マージはしない
- main にマージすると、workflow `docs-pages` が Pages の `usage/` に出す（毎日 6:30 にも組み直す）

</div>

<div class="check" markdown="1">

- 費用は定価の換算で、請求額ではない。単価と確かめた日は `templates/usage/pricing.yaml` にある
- 「単価が無い」モデルは合計に入っていない
- ほかの人の PC で回した分は、その人が `/usage-report` を打つまで入らない

</div>

<details class="note" markdown="1">
<summary>補足: 手元で打つコマンドと、Actions で回した分</summary>

```bash 案件のリポジトリ
uv run python tools/usage_report.py collect                        # 対話の記録を取り込む
uv run python tools/usage_report.py collect --stream run.jsonl     # ヘッドレスの stream-json を取り込む（対話の記録は読まないので、上も回す）
uv run python tools/usage_report.py build                          # 頁を作る
```

Actions で回したチーム（`build-loop` など）の記録は、自動では足されない。手順は Skill `usage-report` の「Actions で回した分」にある。

</details>

## 困ったとき

| 症状 | 対処 |
|---|---|
| 文書の表が見づらい・Word や Excel の見た目が崩れている | `uv run python tools/visual_check.py` の PNG（`.claude/state/visual/`）を見る。原本の YAML か、目録の `layout:`（列幅・向き・折り返し）で直して作り直す。生成器そのものの不具合は汎用版に PR を出す |
| 図が出ない・図が箱を並べただけになる | 図の元の項目（業務の手順の順序と担当・連携の向き・期間など）が YAML に足りない。`doc-visualizer` の指摘を見て、書いた担当に直させる |
| Pages の配信が「参画者の表に、名前が架空である印が無い」で止まる | 参画者の表（`docs/01-requirements/02-business/stakeholders.yaml`）に名前があり、先頭に印が無い。リポジトリが非公開でも、Pages のサイトが非公開と確かめられなければ止まる。名前が全部架空なら `meta: {names: fictional}` を書いて main に入れる。実在の人がいるなら印を付けず、リポジトリと Pages のサイトを非公開にするか、名前を伏せ字か役割だけにして文書を作り直す。「表に無い名前が直に書いてある」と出たら、表に行を足し、改版の記録には ID を書く。前に配信した版は残るので、実在の名前が載っていれば Pages の設定で公開をやめる |
| Pages に文書が出ない | workflow `docs-pages` の実行を見る（`gh run list --workflow docs-pages.yml`）。workflow が main に入っているか、リポジトリの設定で Pages が「GitHub Actions」になっているかを確かめる |
| 時間切れで止まった | 実行の記録に段が残る。`/pj` の入口で「続き」を選ぶ。ヘッドレスで回していたなら、下の「時間切れからの再開」 |
| `settings.json の許可を無視する` と出る | フォルダを信頼していない。対話の `claude` を 1 回起動して信頼する（[はじめに](./guide-start.md)の「手元」） |
| ヘッドレスで回したら `git add`・`git commit` で止まり、実行の記録の結果が「止めた（人を呼ぶ）」になった | フォルダを信頼していないため許可が無視された（hooks は動く）。信頼するか、`--allowedTools` に git と `uv run python tools/*`（PR は `tools/gh_rest.py` で出す）を渡して回し直す（[はじめに](./guide-start.md)の「手元」）。止まった回の作業はブランチに残っているので、人がコミット・push・draft の PR を出せばよい |
| `[lead-guard]` で止められた | 人がいない間の守り。受け箱に聞くか、人が対話で打つ。対話のセッションで出るなら `.claude/state/lead/active` が残っている（`! rm .claude/state/lead/active` で消す） |
| hooks に止められた | 止めた理由がメッセージに出る。担当ごとに書いてよい場所は `.claude/hooks/policy.json` |
| 検査（spec-check）のエラー | 表の「検査」の記号を見る。R = 要件のつながり、M = meta と置き場所、C = 決定の記録、T = 用語、G = Gherkin、U = 単体テスト仕様、O = PJ の目標と運営。承認の検査で止まったら[下の節](#s-承認の検査で止まったとき) |
| ループが `loop:blocked` で止まった | Issue のコメントの理由を読み、仕様の誤りなら設計に戻す（仕様は実装の側で直さない） |

### 承認の検査で止まったとき

出力の「優先度」の列で、することが決まる。どの番号がどれかは `templates/standards/check-levels.yaml` にある。

| 優先度 | 作業中 | 承認の検査（`--release req`・`spec`） | すること |
|---|---|---|---|
| 高 | 警告 | エラー | 直す |
| 中 | 警告 | 残す理由が無ければエラー | 直すか、残す理由を書いて人が承認する（[書き方](./runbook.md#s-設計を承認して-仕様書を凍結する)） |
| 低 | 情報 | 止めない | 直さなくてよい |

「優先度」が — のエラーは、いつもエラーになるもので、直す。「格上げ」と出た警告は、高として直す。残す理由と記録の番号は次のとおり。

| 番号 | 意味 | すること |
|---|---|---|
| C3 | 残す理由の書き方の誤り（欠けた項目・日付の形・中でない番号） | `check-waivers.yaml` を直す |
| C4 | 残す理由の期限切れ | 指す警告を直すか、理由と期限を人が承認し直す |
| C5 | ゲートの記録の形の誤り | `gate-log.yaml` を手で直した箇所を戻す |
| C6 | 指定したゲートの記録がまだ無い（情報） | 承認の前に `--record-gate` で足す |

### 時間切れからの再開（ヘッドレス）

<p class="scene" markdown="1">場面: ヘッドレスの実行が、時間切れで止まった。</p>

<div class="steps" markdown="1">

1. セッション ID を確かめる。実行の記録（`docs/00-project/runs/`）か、`~/.claude/projects/` の下のファイル名で分かる。
2. `claude -p --model opus --resume {セッション ID}` で再開する（統括は opus。対話で続けるときは `/model opus`）。
3. 信頼していないフォルダでは、[はじめに](./guide-start.md#s-手元)の `--allowedTools` も付ける。

</div>

```bash 案件のリポジトリ
CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1 CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0 \
timeout 10800 claude -p --model opus --resume {セッション ID} "前の実行は上限で止まった。続きから再開する" \
  --permission-mode acceptEdits --max-turns 400
```

## 見本

同期の PR の見本は、試しの案件の[同期の PR](https://github.com/SAS-Sasao/growthnow-trial-app/pull/10) である（本文は道具が書いた形。マージ済み）。困ったときの見本の成果物は無い。

## 確かめていないこと

同期の確かめは次の 3 つに分かれる。案件は架空の試しのもので、2026-12-22 に回した。

| 範囲 | 結果 |
|---|---|
| 1. 書き込まない形（dry-run。`--path` で手元の clone を指定） | 確かめた。足す 0・上書き 0・消す 0・衝突 0・変わらない 311 |
| 2. 3 方向の判定（案件の使い捨ての写し） | 確かめた。0.4.3 の状態に戻すと上書き 2（`git diff` と一致）。案件で 1 件変えると衝突 1 |
| 3. PR を出す経路（`--repo` の clone・push・PR） | 確かめた。試しの案件に PR が出て、マージした |

ほかに確かめていないこと。

- `/new-project` で GitHub にリポジトリを作る所（dry-run と `--local` は確かめた）
- ヘッドレスで `--allowedTools` を渡したとき、信頼していないフォルダでもコミットと PR まで止まらずに通るか（2026-12-21 に止まったのは渡さずに回した回。渡した回は試していない）

<details class="history" markdown="1">
<summary>経緯（いつ決めたか）</summary>

- この頁は、旧 実行手順書から分割した（2026-12-21）

</details>
