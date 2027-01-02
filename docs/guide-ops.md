# 汎用版の同期・Skill の一覧・困ったとき

止まったときと、ふだんの手入れのときに引く頁である。

**この頁で分かること**: 症状ごとの直し方、汎用版の直しを案件へ配る手順、Skill と hooks の一覧、AI の利用量の見方。

- 止まったら、[困ったとき](#s-困ったとき)の表で症状を探す
- 汎用版を直したら、`/sync-projects` で案件へ PR を出す。マージは人がする
- AI の費用は `/usage-report` で記録する。出る額は定価の換算で、請求額ではない

| 項目 | 内容 |
|---|---|
| 対象 | 汎用版（版は[改版履歴](./changelog.md)） |
| 読む人 | 案件の全員・汎用版の担当 |
| 関連 | [はじめに](./guide-start.md)・[ハーネスの設計](./harness-design.md) |

## 用事から探す

<span id="s-この頁でできること"></span><span id="s-PM-が見る要点"></span><span id="s-担当者の早見表"></span><span id="s-入口のコマンド"></span>

| 用事 | 打つ物 | 打つ場所 | 読む所 |
|---|---|---|---|
| 止まった・エラーが出た | — | — | [困ったとき](#s-困ったとき) |
| 時間切れから続ける | 節のコマンドを写す | 案件 | [時間切れからの再開](#s-時間切れからの再開-ヘッドレス) |
| 案件の状況を知る | `/status` | 案件 | フェーズゲート・問合せ・未決・検査・ループの状態を答える |
| 作業を始める | — | 案件 | [作業を始める前に](#s-作業を始める前に-main-の最新) |
| 汎用版の直しを案件に配る | `/sync-projects` | 汎用版 | [汎用版を直したとき](#s-汎用版を直したとき-sync-projects) |
| 増えた依存を入れる | `uv add` | 案件 | [依存が増えたとき](#s-依存が増えたとき-pyproject-toml-は同期しない) |
| CI と毎晩の検査を知る | — | — | [案件の CI と毎晩の検査](#s-案件の-CI-と毎晩の検査) |
| 使う Skill を選ぶ | — | — | [Skill の一覧](#s-Skill-の一覧) |
| 守りが何を止めるかを知る | — | — | [hooks の一覧](#s-hooks-の一覧) |
| AI の利用量と費用を見る | `/usage-report` | 案件 | [AI の利用量と費用](#s-AI-の利用量と費用-usage-report) |
| 案件から出た要望を並べる | `uv run python bin/collect_feedback.py` | 汎用版 | 要望の出し方は、[要件定義チーム](./guide-req.md)の「文書の壁打ち」 |

## 作業を始める前に（main の最新）

どのチームの作業でも、先に `main` の最新を取り込む。

1. `git fetch origin` を打つ
2. 作業中の変更が無ければ、`main` で `git pull --ff-only` を打つ。変更があれば、何も動かさず人に見せる
3. 新しい作業のブランチは、最新の `origin/main` から切る。前からのブランチで続けるときは、`origin/main` を取り込む

| どこで | 決まりの場所 | 機械の知らせ |
|---|---|---|
| 案件のリポジトリ（アプリ・インフラ） | `.claude/rules/git-start.md`（いつも読み込まれる）。チームの Skill の最初の段がここを指す | セッションの始めに、手元の `main` が `origin/main` より遅れていれば 1 行で知らせる（hook `check_fresh.py`。取得は 5 秒で打ち切り、pull はしない） |
| 汎用版のリポジトリ | ルートの `CLAUDE.md`「作業を始める前に」 | `bin/sync_projects.py`・`bin/new_project.py` が、手元の版が `origin/main` より遅れていれば知らせる |

これらの `git` の操作は、案件の `settings.json` の許可の一覧に入っている。確認の問いは出ない。

## 汎用版を直したとき（`/sync-projects`）

<p class="scene" markdown="1">場面: 汎用版を直した。案件のリポジトリへ配りたい。</p>

**1. 汎用版のリポジトリを、配りたい状態にする**

ふだんは最新の `main` にする。手元の中身がそのまま配られる。

**2. 同期を始める**

```claude 汎用版のリポジトリ
/sync-projects
```

起きること: 案件のリポジトリが、版と遅れの表で並ぶ。

**3. 配る案件を選ぶ**

起きること: 書き込む前に、「足す・上書き・消す・衝突」の件数と、衝突したファイルが出る。

**4. 件数と衝突を見て、進める**

起きること: 案件ごとに、ブランチ `chore/harness-sync-{版}-{コミット}` と PR ができる。マージはしない。

**5. 案件ごとの PR を読む**

PR の本文に次の節が出たら、マージの前に対応する。直した分は、同期のブランチに足す。

| PR に出る節 | すること |
|---|---|
| 衝突 | どちらを残すかを決める。汎用版の版は `.harness/conflicts/` にある。取り込むなら手で合わせ、`.harness/conflicts/` を消す |
| CLAUDE.md の読み込み | 案内の 1 行を、案件の `CLAUDE.md` に足す |
| 同期で入らないもの | 1 行ずつ読み、案件に当たる行だけに対応する。全部を写さない（次の表） |
| 設計の承認に効く変更 | 物理名の決まりに合わない表を改訂で直すか、残す理由を書く。どちらもしないと、設計の承認の検査で止まる |
| テストの確定の一覧 | 期待値が決まっているテストを、書かれたコマンドで確定し、PR に足す。どれを確定するかは人が決める |
| 成果物の作り直し | 「自動で作り直せなかった」なら、手で作り直して PR に足す（コマンドは下の補足）。`ModuleNotFoundError` とあれば、先に依存を足す（次の手順）。「成果物を移さず、作り直していない」なら、先に目録の衝突を解く |
| 成果物の置き場所を変えた | 共有の場のフォルダを同じ構成にする。開いている文書の PR には `main` を取り込む。共有した Pages の URL を張り直す |
| 古い生成物を消した | 消えた物の一覧に、人が取った控えが無いかを見る。あれば、書かれた `git checkout` で戻す |
| 人が置いたファイルを残した | 要る物は合うフォルダへ移し、要らない物は消す |

「同期で入らないもの」に出る行は、次のように分ける。

| 出る行 | 足すか |
|---|---|
| `.github/CODEOWNERS` に `lead-policy.yaml` の行を足す | 足す。案件リードの権限の値を変える PR が、PM の確かめに回る |
| `docs/00-project/lead-policy.yaml` を置く | ふだんは置かない。無ければ、`main` へのマージは人の承認を待つ。権限を変えると PM が決めた案件だけ、決めた行だけを書く |
| 例にある `W12: notify` | 写して足さない。足すと、案件リードが自分で `main` へマージするようになる。CI の合格と、承認者の合格は、足した後も要る |
| 枝 `lead/records` | 足す行ではない。枝の保護か、マージの後の自動の削除を設定した案件だけ、この枝をその設定から外す |

**6. 依存が増えた版なら、依存を足す**

汎用版の `payload/pyproject.toml` の `dev` に、案件の `pyproject.toml` に無い物があるかを見る。あれば、マージの前に[同期のブランチで足す](#s-依存が増えたとき-pyproject-toml-は同期しない)。

**7. CI の合格を見て、PR をマージする**

<div class="check" markdown="1">

- 作り直されたスライドは、開いて表の重なりを見る。同期での作り直しは、PowerPoint で高さを測らない
- 作り直しで崩れのエラーが残った物は、PR に挙がっている

</div>

成果物の作り直しは、道具・様式・目録（`tools/`・`templates/`・`docs/documents.yaml`）が変わり、案件に `deliverables/` があるときに行われる。作り直した物は、同じ PR の別のコミットに入る。

<details class="note" markdown="1">
<summary>補足: 手元で打つコマンド</summary>

```bash 汎用版のリポジトリ
uv run python bin/sync_projects.py --list                                  # 案件の一覧と版の遅れ
uv run python bin/sync_projects.py --repo SAS-Sasao/{name} --dry-run       # 差分を見るだけ（書き込まない）
uv run python bin/sync_projects.py --repo SAS-Sasao/{name}                 # ブランチ・コミット・push・PR
```

同期のブランチは GitHub の上にある。手元の案件のリポジトリで、先にそのブランチへ移る。

```bash 案件のリポジトリ（自動で作り直せなかったとき）
git fetch origin
git switch {同期のブランチ}
uv run python tools/render.py --office-fit off
git add -A deliverables .harness/made-files.txt
git commit -m "docs: 同期の後の成果物の作り直し"
git push origin HEAD
```

```bash 案件のリポジトリ（同期のブランチで、画像の確かめ）
uv run python tools/visual_check.py --changed-from origin/main --engine libreoffice
```

画像の確かめは、既定では LibreOffice で描く。本物の Office で見るときは `--engine office` を付ける。道具が変わる同期では全部の文書が対象になり、時間がかかる。案件の CI は、形式の組ごとの job に分けて回す。

</details>

### 同期できる案件

| 案件のリポジトリの状態 | 同期できるか |
|---|---|
| `.harness/lock.yaml` があり、トピック `growthnow-project` が付いている | できる。一覧に出るので選ぶ |
| `.harness/lock.yaml` はあるが、トピックが無い | できる。一覧に出ないので、`/sync-projects {owner}/{name}` で名指しする |
| `.harness/lock.yaml` が無い | できない。後から作るコマンドは無い |

`/new-project` で作った案件には、両方が付いている。

### ファイルごとの扱い

同期は、ファイルごとに 3 つを比べて決める。前回の同期の記録（`.harness/lock.yaml`）・案件の今・汎用版の今である。

| ファイルの状態 | 同期での扱い |
|---|---|
| 汎用版で増えた | 足す |
| 案件で変えていない（汎用版は変わった） | 上書きする |
| 案件と汎用版が同じ | 何もしない |
| 案件で書き換えた・消した。または同じ名前のファイルが先にある | 上書きしない（衝突）。汎用版の版を `.harness/conflicts/` に置き、PR に挙げる |
| 汎用版で消え、案件では変えていない | 消す |
| 汎用版で消えたが、案件で変えた | 残す（衝突）。PR に挙げる |
| 作るときに 1 度だけコピーしたもの（`CLAUDE.md`・`project.yaml`・`src/` など） | 触らない |

同期の対象は、汎用版の `harness.yaml` の `sync` にある。`.claude/` の担当・Skill・hooks・rules、`tools/`、workflow、`templates/`、`docs/documents.yaml` などである。インフラのリポジトリは一部だけになる。

- 案件で書き換えたまま残したファイルは、次の同期でも衝突に出る
- ファイルの差が 0 件でも、汎用版のコミットが進んでいれば、同期の記録だけを直す PR が出る
- 一覧の「遅れ」は、コミットの数である。文書だけのコミットも数える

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

<p class="scene" markdown="1">場面: 汎用版で依存が増えた。`pyproject.toml` は案件を作るときに 1 度だけ写すので、同期では入らない。</p>

同期の PR をマージする前に、同じブランチで足す。足さないと、作り直しと道具のテストが `ModuleNotFoundError` で落ち、必須の `test` に合格しない。

**1. 同期のブランチに移る**

ブランチの名前は、同期の PR に出ている（`chore/harness-sync-{版}-{コミット}`）。

```bash 案件のリポジトリ
git fetch origin
git switch {同期のブランチ}
```

**2. 依存を足す**

版は、汎用版の `payload/pyproject.toml` と同じにする。もう入っている物は、打っても変わらない。案件で版を変えた物は、並びから外す。

```bash 案件のリポジトリ
uv add --dev pytest==9.2.0 pytest-xdist==3.8.0 pytest-bdd==9.0.1 pyyaml==6.0.5 openpyxl==3.1.5 \
  gherkin-official==43.1.1 python-docx==1.2.0 xlrd==2.0.2 playwright==1.66.1 \
  pymupdf==2.3 python-pptx==1.0.2 budoux==0.11.0
uv run playwright install chromium
```

**3. 新しい設定のファイルが無ければ写す**

`docs/lists.yaml` と `docs/00-project/harness-feedback.yaml` が案件に無ければ、汎用版の `payload/docs/` から写す。`docs/documents.yaml` は同期で入るので、写さない。

**4. 成果物を作り直す**

`deliverables/` がある案件だけ打つ。

```bash 案件のリポジトリ
uv run python tools/render.py --office-fit off
```

**5. 同じブランチに commit して、push する**

写したファイルがあれば、`git add` に足す。`deliverables/` が無い案件は、2 行目を打たない。

```bash 案件のリポジトリ
git add pyproject.toml uv.lock
git add -A deliverables .harness/made-files.txt
git commit -m "chore: 汎用版で増えた依存を足し、成果物を作り直す"
git push origin HEAD
```

**6. PR の CI に合格したら、マージする**

## 案件の CI と毎晩の検査

PR のテストは `ci.yml`、毎晩の検査は `nightly.yml` が回す。必須の検査は、まとめの `test` だけでよい。作り方の定義（[stack-definition.md](stack-definition.md)）を書いた案件では、`test` がまとめる job に、部品ごとの `parts` と `conform`（適合の試し）が加わる。

PR では、ほかに 2 つが回る。

- `spec-check.yml`: 全部の PR。原本のつながりと、成果物が原本と合うかを見る
- `visual-check.yml`: 文書・様式・描く道具を変えた PR。文書を描いて、見た目の崩れを見る

| いつ | 回す物 | 回さない物 |
|---|---|---|
| ふだんの PR | 案件のテストの全部と、道具のテスト | 道具のテストの重いファイル・画面を通す試験 |
| 同期の PR・道具の側のファイルを変えた PR・ラベル `full-test` を付けた PR・手で起動 | 案件のテストの全部と、道具のテストの全部 | 画面を通す試験 |
| 毎晩（`main`） | 画面を通す試験（`tests/e2e/`）・道具のテストの全件・原本の検査。落ちたら Issue を立てる | 道具のテストのうち、LibreOffice・Chromium が要る試験は毎晩も飛ぶ |

画面を通す試験（`@e2e` と `tests/e2e/`）は、PR の前に手元で回し、結果を PR に書く。

**CI の job**

- 道具の試験（`tools`。全部のときは 6 組に分かれる）
- 案件のテスト（`app`）。PostgreSQL 17 を立て、`db/schema.sql` を流す
- 画面のプログラムの型の確かめと組み立て（`web`。Node 24）と、画面の単体の試験（`tools/web_tests.py`。`npm test` が通り、全部の試験のファイルが走って通ったと道具の記録にあるときだけ合格する。試験を絞る指定と、`;`・`|` など前の失敗を隠すつなぎ方は不合格になる）。`src/web/package.json` の `typecheck` と `build`（試験があれば `test` も）、`src/web/package-lock.json` が要る。画面の無い案件では、何もせずに合格する。画面の単体の試験が 1 本も無いときは「まだ無い」と出す
- まとめ（`test`）。組ごとの結果・時間・時間切れは、実行の頁の要約に出る

| 困ったとき | すること |
|---|---|
| `nightly` が、画面を通す試験で落ちる | `tests/e2e/` がある案件には、起動の台本 `docker/e2e-up.sh` を置く |
| CI の新しい形が入らず、衝突に出た | 案件で `ci.yml` を書き換えている。CI は今までの形で動き続ける。`.harness/conflicts/.github/workflows/ci.yml` を元に、案件で足した段を `app` の job へ移す |
| まとめの `test` が「web: 結果が無い」で落ちる | 書き換えた `ci.yml` に `web` の job が無い。job を足し、`test` の `needs` にも入れる |

**道具のテストの全件を飛ばす晩**: `main` が、前に合格した版と同じ晩は飛ばす。実行の要約に、版と日が出る。原本の検査と画面を通す試験は、日付で結果が変わるので毎晩回す。

<details class="note" markdown="1">
<summary>補足: 同じ版でも、全件を回すとき</summary>

次のどれかに当たると回す。

- 手で起動した、または実行を回し直した
- 前の晩が成功でない、または記録が無い
- 全件の合格が 1 週間より前
- GitHub の記録が読めない

</details>

**非公開の案件の費用**: 毎晩の実行の時間は、アカウントの込みの利用額（Team は月 18 USD）から引かれる。支払いの設定が無いと、使い切った時点で Actions が止まり、必須の検査が返らなくなる。

| 30 晩での道具のテストの全件（見積もり。実測していない） | 時間 | 費用 |
|---|---|---|
| `main` が毎日変わる（毎晩回る） | 約 3,450 分 | 約 21 USD |
| `main` が 1 か月変わらない（5 回だけ回る） | 約 575 分 | 約 3.5 USD |

1 回は約 115 分・約 0.7 USD と見た。汎用版の 4 CPU の実測（延べ約 57 分）から、2 CPU なら倍と置いた。原本の検査と画面を通す試験の分は、この外にかかる。

## Skill の一覧

人が打つのは、「人が起動」に ○ がある物である。ほかは、AI のチームが中で使う。人が打っても動くが、ふだんは要らない。

**汎用版のリポジトリ**

| Skill | 人が起動 | 何をするか | 手順の頁 |
|---|---|---|---|
| `/new-project` | ○ | 汎用版から、案件のリポジトリ（アプリ・インフラ）を作る。リポジトリ名・公開範囲などを順に聞く | [はじめに](./guide-start.md) |
| `/sync-projects` | ○ | 汎用版の更新を、選んだ案件へ PR で配る | [この頁](#s-汎用版を直したとき-sync-projects) |
| `harness-dev` | — | 汎用版を直すときの進め方。作業場所の作り方・テストの選び方・push の前の検査 | — |

**案件のリポジトリ（アプリ）**

| Skill | 人が起動 | 何をするか | 手順の頁 |
|---|---|---|---|
| `/lead` | ○ | 案件リード。「進めて」で次の作業へ進む。任せる・戻る・止めるも受ける | [案件リード](./guide-lead.md) |
| `/pj` | ○ | 回し方を決めて始める。入口・どこまで・環境・上限を順に聞き、`/lead 始める` として回す | [はじめに](./guide-start.md) |
| `/pm-team` | ○（ふだんは案件リードから） | PJ 管理チーム。始める前の取り決めを PM と決め、PJ 計画書・PJ 運営ガイドライン・WBS・見積の初版を作る | [PJ 管理チーム](./guide-pj.md) |
| `/mig-team` | ○（同上） | マイグレーションチーム。現行のシステムを引き継ぐ部分の材料を作る。移行のある案件だけで回す | [マイグレーションチーム](./guide-migration.md) |
| `/req-team` | ○（同上） | 要件定義チーム。要件定義書一式を作る・直す。大きな案件では、システム要件定義書をサブシステムごとに分ける（`--mode 分割`） | [要件定義チーム](./guide-req.md) |
| `/design-team` | ○（同上） | 設計チーム。技術スタックを決め、基本設計書・詳細設計書・結合テストのシナリオ・AI 用の設計書・単体テスト仕様を作る | [設計チーム](./guide-design.md) |
| `/env-setup` | ○（同上） | 決めた技術スタックから、開発の環境（Docker・compose・devcontainer）を用意する | [実装チーム](./guide-build.md) |
| `/build-loop` | ○（同上） | 凍結した仕様の業務機能か feature を、作る機能の一覧に答えてから、テスト → 実装 → レビュー → エビデンスの順で作る。出す先は `local`（既定）・`poc`・`aws`。`poc`・`aws` は、環境が無ければフェーズゲートで止まる | [実装チーム](./guide-build.md) |
| `/poc` | ○（同上） | 一部の機能だけを先に作り、Vercel + Neon に出して画面の動きを見せる | [実装チーム](./guide-build.md) |
| `/doc-talk` | ○ | 文書の壁打ち。成果物を見ながら話し、原本・体裁・図の元を直す。道具の不具合は、汎用版への要望に残す | [要件定義チーム](./guide-req.md) |
| `/doc-import` | ○ | 手で直した文書・議事録・回答の入った問合せ一覧を、`deliverables/_incoming/` から原本に取り込む。文書を作り直して PR に足す | [要件定義チーム](./guide-req.md) |
| `/feedback-intake` | ○（ふだんは案件リードが使う） | 人の指摘を台帳（`docs/00-project/lead/feedback.yaml`）に残し、直す先を決める。どの案件にも要る物は、汎用版への要望に上げる | [案件リード](./guide-lead.md) |
| `/estimate` | ○ | 見積の単金と作業日数を対話で決め、費用を計算する。前回との差を見せる | [PJ 管理チーム](./guide-pj.md) |
| `/status` | ○ | 案件の状態（フェーズゲート・問合せ・未決・検査・ループ）を答える | — |
| `/usage-report` | ○ | AI のチームが使ったトークンと費用を記録に足し、頁を作って PR を出す | [この頁](#s-AI-の利用量と費用-usage-report) |
| `doc-render` | — | 原本の YAML から、HTML・PowerPoint・Excel・Word の文書を作る | [要件定義チーム](./guide-req.md) |
| `visual-check` | — | 文書と画面を実際に描いて、崩れを見つけて直す。各チームが PR の前に使う | [要件定義チーム](./guide-req.md) |
| `customer-docs` | — | 客先が読む文書の語と、出し方の決まり | — |
| `req-extract` | — | RFP・議事録などを、RFP 項目一覧と入力の整理表にする | — |
| `req-docs` | — | 要件定義書一式の原本の形と書き方 | — |
| `design-docs` | — | 基本設計と詳細設計の原本の形と書き方 | — |
| `spec-gen` | — | AI 用の設計書（Gherkin）の書き方 | — |
| `test-plan` | — | 単体テスト仕様の書き方と、網羅の条件 | — |
| `review` | — | 観点を分けた AI のレビューの、採点の形 | — |

**案件のリポジトリ（インフラ）**

| Skill | 人が起動 | 何をするか | 手順の頁 |
|---|---|---|---|
| `/infra-team` | ○ | インフラのチーム。アプリのリポジトリの設計を写して IaC を書き、plan をレビューする。PoC は反映まで、AWS は承認待ちまで進める。反映の後に、アプリのリポジトリの環境の記録を直す PR を出す | [インフラ](./guide-infra.md) |

## hooks の一覧

hooks は、Claude Code が決まった時に自動で動かす小さな確かめである。どのチームで回しても同じ物が動く。止めたときは、理由がメッセージに出る。

| 名前 | 動く時 | すること | アプリ | インフラ |
|---|---|---|---|---|
| `session_start` | `SessionStart` | 案件の状態（枝・凍結の版・未回答の問合せなど）を読んで渡す | ○ | ○ |
| `check_fresh` | `SessionStart` | 手元の main が遅れていたら知らせる | ○ | ○ |
| `prompt_guard` | `UserPromptSubmit` | 貼り付けた文に、メールアドレス・電話番号らしい文字があれば知らせる | ○ | ○ |
| `guard_write` | `PreToolUse` | **止める**: 担当ごとに決めた場所の外への書き込み。確定したテストなど、合格の条件の書き換え | ○ | ○ |
| `guard_bash` | `PreToolUse` | **止める**: force push・main への push・承認のタグ・秘密情報の読み出し・動く環境への反映と削除。人がいない間は、走らせてよい物の表に無いコマンドも | ○ | ○ |
| `check_push` | `PreToolUse` | **止める**: テストと実装を混ぜた・順が逆などの、送った後では直せない順の誤りがあるコミットの git push | ○ | — |
| `guard_mcp` | `PreToolUse` | **止める**: 人がいない間に、外のサービスへ送る MCP の道具 | ○ | — |
| `after_bash` | `PreToolUse`・`PostToolUse`・`PostToolUseFailure`・`Stop`・`SubagentStop`・`TaskCompleted`・`ConfigChange`・`UserPromptSubmit`・`Interrupt` | **止める**: 命令が終わった後に、確定したテスト・確定の一覧・守りの設定が変わっている。1 度止めて、人に聞かせる | ○ | — |
| `post_edit` | `PostToolUse` | 書いた YAML・Gherkin が読めるかを確かめて知らせる | ○ | — |
| `mask_mcp` | `PostToolUse` | MCP で読んだ文の個人の情報を、AI に渡す前に伏せる | ○ | ○ |
| `stop_check` | `Stop` | **終わらせない**: 実装のループで検査が落ちたまま・案件リードの記録が権限の表に合わないまま | ○ | — |
| `reviewer_stop` | `SubagentStop` | **終わらせない**: レビュアーの出力が、決めた JSON の形でない | ○ | ○ |
| `task_completed` | `TaskCompleted` | **完了にしない**: 壊れた YAML・実在しない番号・Gherkin の構文の誤りが残っている | ○ | — |
| `session_end` | `SessionEnd` | 実行の記録を手元に残す（Git には入れない） | ○ | ○ |

書いてよい場所は `.claude/hooks/policy.json` が決める。作り方の定義を書いた案件では、実装・試験・環境の担当の場所を定義の分類が決める（[作り方の定義](./stack-definition.md)）。`guard_bash` はコマンドの文字列を見るので、見分けられない形が残る。`after_bash` は、書き方に関わらず、変わった結果を見て知らせる。1 つの命令の中で変えて、走らせて、元に戻す形は見えない。最後の守りは main の枝の保護である（[守りの限界](./guide-lead.md#s-守りの限界)）。

### 「守る物に違いがある」と出たとき

`after_bash` は、確定したテスト・確定の一覧・作り方の定義・部品の入口（`script/gn/`）と、人がいない間に書く道具を止めている所（`.claude/`・`tools/`・`.github/` など）を見る。この範囲は、権限の表（`templates/standards/lead-authority.yaml`）から読む。誰の変更かは分からないので、**見つけて、1 度止めて、人に聞く**所までをする。AI には戻させない。人が別の画面で直した物を、AI が消さないためである。

| 誰に | どうなるか |
|---|---|
| 人と話している会話 | 止めずに、会話ごとに 1 度知らせる。終わりには、残っている違いを毎回出す |
| 人がいる会話の担当 | 1 度だけ止まり、違いを呼んだ側へ返す。同じファイルでは、もう止まらない |
| 案件リード・実装のループ（人がいない間） | 受け箱（ループは `docs/00-project/runs/` の自分の記録）にファイルの名前を書いて聞くまで、命令が止まる。Edit・Write・読む命令・`git merge --abort` などは、その間も通る。`tools/`・`.claude/`・作り方の定義・部品の入口が変わったときは、聞いた後も、人が認めるまで試験と入口を走らせない。受け箱や PR を書く道具（とその部品）が変わったときは、その道具も走らせない。受け箱は Edit で書ける |

`docker/`・`Dockerfile`・根の compose・`.devcontainer/` は、人がいない間に変わっても止めない（外の相手の模擬を、手順どおりに作れるようにするため）。取り込み先と違うファイルの名前を、会話の終わりと PR の本文に出すので、人が差を見る。人が戻った後も、会話の始め・終わり（会話ごとに 1 度）・受け箱・PR の本文に、main に入るまで出す。

違いが残っている間、守りは**人が最後に認めた版**で決める。権限の表（`templates/standards/lead-authority.yaml`）・案件の値（`docs/00-project/lead-policy.yaml`）・作り方の定義・確定の一覧と、守りの台本・担当の表・道具（`.claude/hooks/`・`tools/`）が当たる。受け箱に書いて聞いても、認めたことにはならない。人が `lead-policy.yaml` などを端末やエディタで直したときも、次の表の `accept` を打つまでは前の値で動く。この写しで直した物は、承認されて `main` に入り、取り込んだ後も同じである（ほかの人や別の写しが直して `main` に入った物は、打たなくてよい）。守りが止める文に「人が最後に認めた版で決めている」と出たら、並んだファイルの差を見て `accept` を打つ。直した値の確かめは `uv run python tools/lead_authority.py check` でできる。

会話の中で任せた印（`.claude/state/lead/active`）が消えた・変わったときも、止めて人に聞く。人が戻るまで、人がいない間の守りは続く。任せるのを終えるときは、Esc で止めるか、`/lead 戻り`・`/lead 止める` のどちらかを打ち、`! rm .claude/state/lead/active` を打つ（順は逆でもよい）。これでは止まらず、外れたことを 1 度知らせる。ほかの言葉を打っただけでは、人が戻ったとはみなさない。予定の作業や裏の担当の報告も、会話には入力として届くためである。担当の命令が動いている間に戻ったときは、もう 1 度 `/lead 戻り` と打つように出ることがある（命令が自分で作った跡と見分けられないため）。「人の会話からの知らせと確かめられない」と出たときは、会話の外の端末で印を消し、次の表の `accept` を打つ。

任せている間に印や守りの控えが消えた・壊れたときは、人がいないとみなして止める。1 度も任せていない会話と、人が戻った後の会話は、控えが無くても止まらない。控えも印も無い時は、この写しの commit が `main` から変えた決まりの名前を知らせる。人がいない時は `main` の版で決めて、1 度聞く。

残っている違いと、人が打つ命令は、会話の始め・終わり・受け箱・PR の本文に出る（人がいない間に聞いた後の終わりには出ない。受け箱と PR の本文に出る）。PR の検査も、base と違う守る物の一覧を出す（知らせるだけで、認めるのは PR の承認）。

人は、会話の外の端末で次を打つ。AI の命令からは動かない。

| したいこと | 打つ命令 |
|---|---|
| 何が違うかを見る | `uv run python tools/after_guard.py check` |
| 正しい変更として認める | `uv run python tools/after_guard.py accept`（ファイルを名指しすれば、その分だけ） |
| 前の中身に戻す | `uv run python tools/after_guard.py restore <ファイル>` で差を見てから、`--do` を付けてもう 1 度打つ。変えた中身は `.git/growthnow-after/aside/` に残り、次の会話の始めに、戻したことが出る |

| ほかの知らせ | すること |
|---|---|
| 「守り（after_bash）が動かない」 | 人の会話は止まらない（人がいない間だけ止まる）。`.claude/hooks/` と `tools/` の変更を見て直す。守りは `.git/growthnow-after/code` の写しで動いている。写しが壊れた・書き換わったときは、案件の側の物で見直し、認めた版から作り直す |
| 「新しい版の守りが動かない」 | 前の版の写しで見続けている。同期で入った `.claude/hooks/` と `tools/` を見て直す |
| 会話の始めに「登録されていない」 | 案件が `.claude/settings.json` を変えていて、同期が前の物を残した。`.harness/conflicts/` の同じファイルから、`after_bash` の行を写す |

Claude Code が 2.1.335 より古いと、`Interrupt` が無い。起動した時に「知らない hook」の知らせが出て、Esc では人が戻ったと分からないので、`/lead 戻り` と打つ。

確定の道具（`tools/test_lock.py`）・汎用版の同期・`stack.py compile`・Git の取り込みと枝の切り替え・`git stash` による変化は、正しい変更として通る。

## AI の利用量と費用（`/usage-report`）

<p class="scene" markdown="1">場面: チームを回した。何にいくら掛かったかを残して、頁で見たい。</p>

**1. チームを回した PC で、案件のリポジトリを開く**

対話の記録は、その PC の `~/.claude/projects/` にある。

**2. 費用を見せてよい相手を確かめる**

Pages は、誰でも開けることがある。出さないときは次を打つ。

```bash 案件のリポジトリ
gh variable set USAGE_PAGES --body off
```

**3. 記録と頁を作る**

```claude 案件のリポジトリ
/usage-report
```

起きること: この PC の、このリポジトリの対話の記録を読み、呼び出しごとの数を `docs/00-project/usage/` に足す。ブランチ `usage/{日付}` で、ドラフトの PR を出す。

**4. PR を読んで、マージする**

合計と「確かめていないこと」を読む。GitHub の画面で「Ready for review」を押してからマージする。

起きること: workflow `docs-pages` が Pages の `usage/` に出す。毎日 6:30 にも作り直す。

**5. 頁を開く**

手元の `docs/00-project/usage/index.html` か、Pages の `usage/` を開く。期間の合計・日ごとの費用・作業の種類・注意の一覧が見られる。

「会話の読み直し・始まりの前置き・知らせ」の欄は、待った後などに文脈を書き直した回数と費用、会話の始まりに持っている量、知らせで起きた回数を出す。「保持時間の選び方」の表は、キャッシュを 5 分と 1 時間のどちらで保つと安いかの目安である。

<div class="check" markdown="1">

- 費用は定価の換算で、請求額ではない。単価と確かめた日は `templates/usage/pricing.yaml` にある
- 「単価が無い」モデルは、合計に入っていない
- ほかの人の PC で回した分は、その人が `/usage-report` を打つまで入らない

</div>

会話の中身・指示の文・ファイルのパス・個人の情報は、記録に入れない。同じ呼び出しは 2 度足さない。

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

**止まった・止められた**

| 症状 | すること |
|---|---|
| 時間切れで止まった | `/pj` の入口で「続き」を選ぶ。ヘッドレスで回していたなら、[時間切れからの再開](#s-時間切れからの再開-ヘッドレス) |
| hooks に止められた | メッセージの理由を読む。担当ごとに書いてよい場所は `.claude/hooks/policy.json` にある |
| `[lead-guard]` で止められた | 人がいない間の守りである。受け箱に聞くか、人が対話で打つ。対話のセッションで出るなら、`/lead 戻り` と打ち、`! rm .claude/state/lead/active` で残った印を消す |
| 検査（spec-check）でエラーが出た | 表の「検査」の記号で、見る所が分かる（下の表）。承認の検査なら、[承認の検査で止まったとき](#s-承認の検査で止まったとき) |
| ループが `loop:blocked` で止まった | Issue のコメントの理由を読む。仕様の誤りなら設計に戻す。仕様は、実装の側で直さない |
| `settings.json の許可を無視する` と出る | フォルダを信頼していない。対話の `claude` を 1 回起動して信頼する（[ヘッドレスで回すとき](./guide-start.md#s-ヘッドレス-claude-p-で回すとき)） |
| ヘッドレスの実行が、`git add`・`git commit` で「止めた（人を呼ぶ）」になった | 上と同じ理由で、許可が無視された。信頼するか、`--allowedTools` を渡して回し直す（[ヘッドレスで回すとき](./guide-start.md#s-ヘッドレス-claude-p-で回すとき)）。止まった回の作業はブランチに残る。人がコミット・push・ドラフトの PR を出してもよい |

**文書がおかしい**

| 症状 | すること |
|---|---|
| 表が見づらい・Word や Excel の見た目が崩れている | `uv run python tools/visual_check.py` を打ち、`.claude/state/visual/` の画像を見る。原本の YAML か、目録の `layout:`（列幅・向き・折り返し）を直して作り直す。道具の不具合なら、汎用版に PR を出す |
| 図が出ない・箱を並べただけになる | 図の元の項目（手順の順序と担当・連携の向き・期間など）が YAML に足りない。`doc-visualizer` の指摘を見て、書いた担当に直させる |
| Pages に文書が出ない | `gh run list --workflow docs-pages.yml` で実行を見る。workflow が `main` に入っているか、Pages の設定が「GitHub Actions」かを確かめる |
| Pages の配信が「参画者の表に、名前が架空である印が無い」で止まる | 下の[名前の印が無いとき](#s-名前の印が無くて-Pages-の配信が止まったとき) |

**検査の主な記号**

| 記号 | 見る所 |
|---|---|
| R | 要件のつながり |
| M | meta と置き場所 |
| C | 決定の記録 |
| T | 用語 |
| G | Gherkin |
| U | 単体テスト仕様 |
| O | PJ の目標と運営 |

ほかの記号の意味は、`templates/standards/check-levels.yaml` にある。

### 名前の印が無くて、Pages の配信が止まったとき

参画者の表（`docs/01-requirements/02-business/stakeholders.yaml`）に名前があり、架空の名前だという印が無い。リポジトリが非公開でも、Pages のサイトが非公開と確かめられなければ止まる。

| 名前 | すること |
|---|---|
| 全部が架空 | 表の先頭に `meta: {names: fictional}` を書き、`main` に入れる |
| 実在の人がいる | 印は付けない。リポジトリと Pages のサイトを非公開にするか、名前を伏せ字か役割だけにして文書を作り直す |
| 「表に無い名前が直に書いてある」と出た | 表に行を足し、改版の記録には ID を書く |

前に配信した版は残る。実在の名前が載っていれば、Pages の設定で公開をやめる。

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

**1. セッション ID を確かめる**

実行の記録（`docs/00-project/runs/`）か、`~/.claude/projects/` の下のファイル名で分かる。

**2. 再開する**

次のコマンドは、opus で最長 3 時間・400 手番まで続く。使った分は、契約の利用枠から引かれる。短くするなら、`timeout` の秒と `--max-turns` を減らしてから打つ。

```bash 案件のリポジトリ
CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1 CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0 \
timeout 10800 claude -p --model opus --resume {セッション ID} "前の実行は上限で止まった。続きから再開する" \
  --permission-mode acceptEdits --max-turns 400
```

信頼していないフォルダでは、[ヘッドレスで回すとき](./guide-start.md#s-ヘッドレス-claude-p-で回すとき)の `--allowedTools` も付ける。対話で続けるときは、`/model opus` で統括のモデルをそろえる。

## 見本

試しの案件の[同期の PR](https://github.com/SAS-Sasao/growthnow-trial-app/pull/10) である。本文は道具が書いた。

## 確かめていないこと

- `/new-project` で GitHub にリポジトリを作る所。書き込まない形（dry-run）と `--local` は確かめた
- ヘッドレスで `--allowedTools` を渡せば、信頼していないフォルダでもコミットと PR まで止まらずに通るか

同期は、架空の試しの案件で 2026-12-22 に確かめた。

| 範囲 | 結果 |
|---|---|
| 書き込まない形（dry-run） | 足す・上書き・消す・衝突が 0 件 |
| 3 つを比べる判定 | 古い版に戻すと、上書きが 2 件（`git diff` と一致）。案件で 1 件変えると、衝突が 1 件 |
| PR を出す所まで | 試しの案件に PR が出て、マージした |
