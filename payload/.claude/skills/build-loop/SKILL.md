---
name: build-loop
description: 実装チームのオーケストレーター。凍結した仕様（spec/vN）の業務機能か feature について、作る機能の一覧を出して人に確かめてから、環境を確かめ、受け入れのシナリオ（BDD・外の輪）と単体テスト（TDD・内の輪）を先に書いて赤を見てから 1 件ずつ実装し、レビューし、エビデンスをまとめる二重の輪を回す。デプロイのモード（local・poc・aws）で、ローカルで実施まで・Vercel + Neon の簡易デプロイまで・AWS へのデプロイまでを決める。仕様の改訂で直す feature にも使う。Issue のラベル loop:run で Actions が一覧を出し、loop:ok で始める。手元でも試せる。
argument-hint: "[業務機能 …] [機能の番号 …] [feature のファイル] [Issue 番号] [--mode 初回|改訂|続き] [--deploy local|poc|aws] [--limit 分]"
disable-model-invocation: true
model: opus
---

# 二重の輪（BDD の外の輪と TDD の内の輪。オーケストレーター）

あなたはオーケストレーター。**自分ではコード・テスト・仕様を書かない**（Actions では hooks が止める）。担当の Subagent を順に呼び、止める条件を判定する。

**モデル**: 統括（あなた）は opus で回し、担当は定義の `model` のまま呼ぶ。同じ検査に 3 回落ちたら段を上げる（`.claude/HARNESS.md`「担当のモデルと段上げ」。`model` を上書きして呼ぶのはこのときだけ）。

入力: `$ARGUMENTS`（業務機能・機能の番号・feature のファイル・Issue 番号と、入口・デプロイ先・上限）

**ヘッドレス（`claude -p`）で回すとき**: `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1 CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0 timeout 10800 claude -p …` のように 2 つの環境変数を付ける。付けないと、統括の手番が終わってから 10 分で裏の担当が打ち切られ、途中の変更が残る（2026-12-25 試しの案件の実装の周で、担当 2 人が止まり 45 ファイルが残った。公式の資料の headless「終了時のバックグラウンドタスク」と環境変数の頁）。待ちの上限を無くすので、全体の上限は外の `timeout` で持つ。終わったら stderr に `Background tasks still running` の行が無いかを見る

## 始める前に（必ず）

`.claude/rules/git-start.md` の手順で main の最新を取り込む。`git fetch origin` → 作業中の変更が無ければ main は `git pull --ff-only`。作業のブランチは最新の `origin/main` から切り、作業中のブランチで続けるなら `origin/main` を取り込んでから始める。

## 0. 実行のモード

- 手元: `/pj` から渡された答えか、`.claude/skills/lead/references/qa.md` の Q&A（Q2 は「実装まで」で固定）
- Actions: Issue の本文の項目（入口・対象・上限）を読む。足りなければ聞かずに止め、`loop:blocked` を付けて足りない項目を書く
- 実行の記録 `docs/00-project/runs/YYYYMMDD-HHMM-build.yaml` に、Issue・feature・`read_versions.spec`・`answers.deploy` を書く

## 0.5 デプロイのモードとフェーズゲート（最初に。AI の判断で通さない）

デプロイ先は 3 つのモードで決める。引数 `--deploy`、`/pj` の答え、Issue の本文の「デプロイ先」の順に読む。**無ければ `local`**（`project.yaml` の `run.deploy` があればそれ）。

| モード | どこまで進めるか | 用意が要るもの（インフラのチームが作る） |
|---|---|---|
| `local`（既定） | ローカルで実施まで。テストとエビデンスを手元で取り、どこにも出さない | 無い |
| `poc` | Vercel + Neon の簡易デプロイまで（workflow `deploy` の target poc） | Vercel のプロジェクト・Neon・秘密情報。インフラのリポジトリの `/infra-team --env poc` |
| `aws` | AWS へのデプロイ（workflow `deploy` の target aws。反映は environment `production` の人の承認） | AWS の環境。インフラのリポジトリの `/infra-team --env aws` |

`project.yaml` の `run.deploy` が `local`（未設定も同じ）の案件では、守りが外へ公開・反映するコマンドを止める（引数や Issue の「デプロイ先」が `poc`・`aws` でも同じ）。出す段階になったら、人が `run.deploy` を変えて PR にする（AI は書き換えない）。push・PR・CI はふだんどおり。

1. `uv run python tools/deploy_gate.py check --target <モード>` を回す（Actions の build-loop も、ループの前に、人が答えたデプロイ先で同じ検査を回す）
2. **終了コードが 1 なら、その場で止める。** 出力の「足りないもの」と「先にやること」をそのまま人に見せ、Issue があれば `loop:blocked` を付けて同じ文をコメントする。`aws` で止まったときは、**先にインフラのリポジトリで `/infra-team --env aws` を回して AWS の環境を構築する**よう促す。モードを `local` に落として黙って続けない（人が `local` を選び直したときだけ続ける）
3. 判定の材料は `docs/00-project/environments.yaml`（環境の記録。インフラのチームが反映のたびに書く）と `project.yaml` の `infra_repo`。Actions（`--ci`）ではさらに、vars・secrets（`poc` は `VERCEL_TOKEN`・`NEON_API_KEY` など）と道具（`poc` は Node.js 22 以上と npx で、Vercel CLI は `vercel@` の固定の版。`aws` は AWS CLI v2）の有無を見る。この 2 つを AI が書き足して通してはいけない（環境の記録はインフラのチームだけが書く）

## 0.7 範囲の確認（作る前に。答えるまで進まない）

1. `uv run python tools/build_scope.py show <引数>` の一覧と、`uv run python tools/work_overlap.py start <引数>` の重なりを、そのまま人に見せて聞く。答えで足す・外すなら `--add`・`--drop` を付けて出し直し、もう一度聞く。「聞かずに始めてよい」と出たとき（続きで、入口のほかが前に答えた物と全部同じ）だけ、聞かずに進む
2. 答えを `uv run python tools/build_scope.py record <引数> --run <実行の記録> --by <答えた人> --seen <確かめの番号>` で残す。作る物・デプロイ先・指示の文は `uv run python tools/build_scope.py todo --run <実行の記録>` の出力で読み、引数や Issue の本文から読み直さない（答えた後に書き換わっていることがある）。作業のブランチで実行の記録を commit・push して、`uv run python tools/gh_rest.py pr-create --draft` で下書きの PR を先に出す（本文の始めは record の出力。ほかの会社に、作業中だと見せるため）
3. 人がいないとき（Actions・案件リード・AskUserQuestion が使えない）は、答えを自分で作らない。Actions では、人が `loop:ok` で答えた範囲の記録を `record --run <実行の記録> --approved .claude/state/build-scope.json` で使う。答えが無ければ（終わりの値 3）、一覧を Issue か受け箱に出して止める。「おすすめ」を答えの代わりにしない。`loop:ok` を AI が付けない
4. シナリオのファイルが複数なら、1 章から 3 章までを 1 本ずつ順に回し、1 本が終わるたびに `uv run python tools/build_scope.py done --run <実行の記録> --feature <シナリオのファイル>` を打つ（続きは、ここから次を決める）。push の前に `uv run python tools/work_overlap.py push` を回す。重なりは止めずに知らせる。範囲の外を変えたら、実行の記録の `scope_allow: [{path, reason}]` に理由を書く

答えの受け方・重なりが出たときの動き・続き・Issue の詳しい手順は [references/scope.md](references/scope.md)。

## 1. 読む

0. 作り方の定義（`docs/02-design/00-architecture/build-definition.yaml`）のある案件では、下の `src/`・`tests/unit/`・`uv run pytest` など同梱の組み合わせの書き方を、`.claude/rules/build-definition.md` の表で読み替える。呼び方は変わらない。定義か入口（`script/gn/`）が無い・main に入っていない時の動きは 2 節
1. 最新の凍結の版を確かめる: `git tag --list 'spec/v*' --sort=-v:refname | head -1`。**無ければ止める**（設計の凍結を待つ）。部分の凍結のとき、版の本文の feature の一覧を見る: `git tag -l --format='%(contents)' <タグ> | sed -n 's/^features: //p'`。`all` でなく、この feature が一覧に無ければ**止める**（その feature の設計のレビューと凍結を待つ。loop:blocked）
2. 凍結した版と作業のブランチで `specs/` に差が無いことを確かめる: `git diff <タグ> -- specs/`。差があれば止める。続けて、機能要件（目的・守る原則・決まり）が凍結の後に変わっていないかを見る: `uv run python tools/function_anchor.py diff --feature <業務>/<名前>`。FA4 が出たら、中身を PR の本文に写して人に知らせる（止めない。直す順は `.claude/rules/spec-anchor.md`）。範囲を書く前の凍結の版とは比べず、次の凍結から効く
3. 改訂のとき（追加開発〈変更管理台帳の CR〉も同じ。承認と反映が済んだ中身は凍結した版に入っているので、`docs/00-project/changes/` は仕様として読まない）: `uv run python tools/impact.py --from <前の spec/vN>` で、この feature で変わったシナリオと UT を出す。直すのはそこだけ。前に確定した一覧は、段 1 の前に `uv run python tools/test_lock.py unlock --feature <名前>` で解き（新しい凍結の版で `specs/` が変わったときだけ解ける。改訂でなく外したいときは下の「確定した試験を外したくなったとき」）、段 1 の終わりに lock し直す。「続き」で一覧がすでにあるテストは書き直させない（新しいテストだけ足して lock する）
4. 作業の計画（対象のシナリオ・単体テスト仕様の UT）を PR の本文の表に書く。この周で書く UT は、feature が受け持つ機能の分（UT の `fn` の先頭の FN に、その `@FN` を一番多く付けた feature が受け持つ。先頭の FN が UT の `target.module` の機能〔`modules.yaml` の `fn`〕に無く、`fn` の後ろにあれば、そちらの FN で決める。同じ数なら、そのモジュールの機能の `@FN` を一番多く付けた feature。後ろの FN のタグを付けた feature が 1 つも無ければ先頭の FN に戻し、同じ数のまま絞れなければ、その feature の全部が受け持つ）。確定の後の `spec_check.py --build` の U3 は、凍結して確定した feature の受け持ちの UT だけに抜けを言う

## 2. 環境（最初の 1 回）

確定した技術スタック（`docs/02-design/00-architecture/tech-stack.yaml`）に同梱の組み合わせと違う部品があるのに作り方の定義が無ければ、ここで止めて設計チームに返す。環境（`compose.yaml`・`Dockerfile`、定義のある部品では入口）が無い、または技術スタックが変わったときは、先に `env-engineer` を呼ぶ（Skill `env-setup`）。定義のある部品では、環境の PR を出した所で止め、人の承認を待つ（`loop:blocked`。PR の番号を書く）。定義か入口の PR がもうあって main に入っていないときも、ここで待つ。定義に `own_ddl` があれば、範囲の機能が使う表（`crud.yaml` とエンティティの `table`）の作成の文が main にそろっているかを見る。足りなければ始めず、同じように `env-engineer` を呼び、環境の PR の承認を待つ。`docker compose up -d` と疎通の確認が通るまで実装に進まない。

**依存を足すとき**: 依存の定義と lock を書けるのは `env-engineer` だけ。`implementer`・`test-writer` がライブラリを要ると返したら、確定した技術スタックにあるもの（とその部品）は `env-engineer` に版を固定して足させ、確かめてから元の担当に戻す。技術スタックに無いものは 4 節の「確定していない技術」として止める。

**実装だけを直す PR**: 仕様もテストも変えずに実装だけを変えるときは、コミットの本文に `仕様を変えない理由: …` の行を書く（無ければ DL7 が知らせる）。動きが変わるなら、仕様から直す（`.claude/rules/spec-anchor.md`）。

## 2.5 二重の輪（オーナー 2026-12-25「TDDの思想とBDDの思想は同居できると思っているし守ってほしい」）

BDD（受け入れのシナリオ）と TDD（単体の 赤・緑・リファクタ）を、外と内の 2 つの輪として両方守る。順と記録は `tools/loop_check.py` が PR の CI で見て、崩れていれば落とす（方法の台帳 MT-TS-14・MT-IM-06）。

0. **骨組み**（定義に `red.skeleton: true` のある部品だけ。implementer）: 外の輪の赤より前に、起動して `alive` に答え、業務の操作には未実装の印（`red.marker`）を返すだけの実装を置く。起動する所は部品ごとに初めの 1 回だけで、次の機能からは、その機能の操作と関数の署名に印を付けて足す。業務の処理と値を書かない。中身は、確定の後に implementer が 3 で入れる。同じ PR でその部品の単体テストの確定まで進める（確定の無い骨組みは DL8 で止まる）。決まりは `.claude/rules/build-definition.md`「骨組み」、HTTP の例は `references/skeleton.md`
1. **外の輪の赤**: 凍結した `.feature` のシナリオを全部ステップ定義（`tests/steps/<feature>/`）に結び付け、`red_check.py tests/steps/<feature> --trailer` で全部が赤（未実装）であることを見る。単体テストより先に書く（DL1）。今の周で結び付けないシナリオは、理由を実行の記録の `loop_allow`（`{rule: DL5, target: <シナリオの名前>, reason}`）に書く（DL5）。@外部結合 は tests/external、@総合 を自動にするときは tests/e2e に結び付ける（3.5 節）。手元で赤を見られないものは周の報告に書く
2. **内の輪の赤**: 単体テスト仕様の UT を 1 パターン 1 テストに起こし（同梱の組み合わせでは `tests/unit/<feature>/`、定義のある部品では分類 `test` の所）、`red_check.py … --trailer` で赤を見る（定義のある部品の試験も、同じ命令にファイルを渡す）。同梱でない部品の試験の代わりを `tests/unit/` に置かない。シナリオの赤と単体の赤がそろってから `test_lock.py lock` で確定する。確定より前に実装を変えない（DL2）。確定の前に置けるのは 0 の骨組みだけ
3. **内の輪（1 件ずつ）**: implementer が赤の UT を 1 件ずつ（同じ関数のパターンの組までは 1 回）緑にし、緑のたびにコミットし、テストを全部緑のままリファクタしてコミットする。設計の細部に要るテストは、細部の試験の所（同梱の組み合わせでは `tests/unit/internal/`、定義のある部品では分類 `internal`）に先に書いて赤を見てからコミットする（同じ順）
4. **外の輪の緑**: そのシナリオの UT がそろって緑になり、シナリオが通ったら、題にシナリオを書いてコミットする。残ったシナリオがあれば 3 に戻る

**コミット**（テストと実装を 1 つのコミットに混ぜない。DL3）:

| 段 | 題の形 | 中身 | 本文 |
|---|---|---|---|
| 骨組み | `feat: 骨組み <feature>` | 実装だけ。足した行に未実装の印があること（DL8） | 起動して `alive` に答えた結果の行 |
| 外の輪の赤 | `test: 赤 シナリオ <feature>（N 本）` | `tests/steps/` だけ | `red_check.py … --trailer` の最後の行（`Red-Check: exit=0 …`。DL4） |
| 内の輪の赤 | `test: 赤 UT-012・UT-013` | 単体テストだけ（確定の一覧は同じコミットか次のコミット） | 同じ |
| 緑 | `feat: 緑 UT-012` | 実装だけ。題の UT のテスト（`test_UT_012_…`）は前のコミットにあること。もう緑の番号だけの題で新しい実装のファイルを足さない。新しい動きは、先に赤を置く（DL6）。確定した試験からたどれないファイルは DL10 が知らせる | 通したテストのコマンドと件数の行 |
| リファクタ | `refactor: <何を整えたか>` | 実装だけ。テストは変えず全部緑のまま | 同じ |
| 外の輪の緑 | `feat: 緑 シナリオ「<名前>」` | 実装だけ | 同じ |

依存の定義（同梱の組み合わせでは `pyproject.toml`・`uv.lock`・`package.json`・`package-lock.json`）は env-engineer が別のコミットで変え、実装に数えない。崩してよい理由があるもの（改訂で名前だけ直した等）は、実行の記録の `loop_allow: [{rule, commit, reason}]` に書く（PR で人が読む。理由の無い行は数えない）。

## 3. 1 周

**画面のある案件の最初の feature は共通部品**。共有の部品の置き場所（同梱の組み合わせでは `src/web/shared/`、定義のある部品では `screens.shared`）が無い、または `docs/02-design/02-screens/ui-parts.yaml` が前の版から変わっていたら（`git diff <前の spec/vN> -- docs/02-design/02-screens/ui-parts.yaml`）、業務の feature の前に、部品・書式・共通メッセージの表と部品の見本の画面（全部の状態: 0 件・上限・読み込み中・エラー・確認の窓）を作る周を回す（定義で `screens` を `absent` にした部品〔既存の画面を使う〕では、この周を回さない）。画面を自分で定義した部品では、単体テスト仕様の共有の部品の UT（出どころが `PA-NN`・`MSG-CNN`）で、骨組み・赤・確定・緑を回す。確定は `test_lock.py lock --feature shared-parts`（機能の名前でない一覧なので、どの機能の物とも決まらない試験が入る。入った名前は表示に出る）。その UT が 1 件も無ければ、始めずに設計に返す。見本の画面は `visual-check` で 3 つの幅とライト・ダークを撮る。業務の feature の周は、この共有の部品だけで画面を組む（足りない部品は共有に足してから使う）。直した部品を使う画面は `uv run python tools/common_scan.py uses <ID>` で出し、その画面のテストも回す。

| # | 段 | 呼ぶ担当 | 終わりの条件 |
|---|---|---|---|
| 0 | 骨組みを置く（`red.skeleton: true` の部品だけ。2.5 節の 0） | implementer | 組み立てが通り、起動して `alive` に答え、業務の操作が未実装の印を返す。題 `feat: 骨組み <feature>` でコミットした |
| 1 | テストを先に書く（外の輪の赤 → 内の輪の赤。2.5 節） | test-writer | ステップ定義を先に、単体テストを後に、それぞれ `uv run python tools/red_check.py <この周で書いた・直したテストのファイル> --trailer` の終了コードが 0（テストの誤り 0 件・未確認 0 件・実装の前から通るテスト 0 件。未確認は、足りない名前が設計と合いきらないものと、テストの側の物で設計の名前を読んだもので、打ち間違いなら test-writer が直す。通ってよい理由があるもの・未確認のうち設計に無い呼び方で正しいと確かめたものは、実行の記録の `red_allow: [{test, reason}]` に書き `--allow <実行の記録>` を付ける。改訂では `-k` で変わった UT・シナリオに絞る）。終わったら期待値を確定する: `uv run python tools/test_lock.py lock --feature <feature の名前>`（載るのはこの feature の試験だけ。ほかの機能の試験は名前が出るので、その機能の名前で確定する。どの機能の物か読めない契約の試験があると止まり、次に打つ命令が 3 つ出る。この周で書いた物・ほかの機能の物・共通の試験のどれかを選ぶ。契約でない共通の試験は、載せたことを名前で知らせる） → 作業のブランチを切り、ステップ定義（`test: 赤 シナリオ …`）と単体テスト（`test: 赤 UT-…`）をこの順に別のコミットにし（本文に `--trailer` の行）、一覧（`docs/00-project/test-locks/`）を後のコミットに入れて `git push origin <ブランチ>`（途中で止まっても確定が残る。「続き」はこのブランチで始める。載ったファイルは hooks が test-writer に書かせない） |
| 2 | 実装する（内の輪を 1 件ずつ。2.5 節） | implementer | 緑とリファクタのたびにコミットし（2.5 節の題の形）、`uv run python tools/loop_check.py --base origin/main` の誤りが 0 件。テストの全部（同梱の組み合わせでは `uv run pytest -q`。定義のある部品は `uv run python tools/stacks/parts.py test <部品>` も）と `uv run python tools/spec_check.py --build` が通る。画面を作るときは Skill `frontend-design` に従う（`.claude/rules/ui.md`） |
| 3 | レビュー | review-spec・review-security・review-quality | 3 つとも 0.85 以上。指摘があれば 2 へ戻る |
| 4 | エビデンス | evidence-reporter | 要件 ↔ シナリオ ↔ テストの対応表に全ての要件がある。テストは撮り方の約束（`references/evidence.md`）どおりに `out/evidence/<回>/` に記録と画面を残し（E2E は結合テスト仕様書のシナリオ・パターン・手順の番号で撮る。画面・ログ・DB の前後は `tools/evidence_capture.py` の `Recorder` で道具が取り、手で貼らない）、`uv run python tools/evidence_book.py check --feature <feature>` の誤りが 0 件。`tools/evidence_book.py it`・`unit` で成績書（DOC-T06・DOC-T07）を `out/evidence/成績書/` に作る。未実施のパターンは数と一覧を PR に書く（全部そろえる周は `--strict` で 0 件） |
| 5 | 見かけ | （自分で）Skill `visual-check` | 画面のある feature: Playwright の E2E で画面ごとにスクリーンショット（ライト・ダーク・スマホ幅）を撮り、`tools/visual_check.py --files <HTML か URL を保存したもの>` と PNG を Read で見る。見る観点は Skill `frontend-design`（文字の詰まり・揃え・余白・色の対比・はみ出し）。崩れは 2 へ戻す（この段のやり直しは 1 回まで。残りは PR に書く） |

| 6 | デプロイと疎通（`poc`・`aws` のときだけ。全部の周が終わった後に 1 回） | （自分で）workflow `deploy` | 人が `gh workflow run deploy -f target=<モード>` で起動する（AI は起動しない。environment `poc`・`production` の人の承認がある。起動の前に `uv run python tools/publish_keys.py` で承認の設定を確かめる）。終わったら `gh run view` で結果と、成果物 `deploy-evidence-<モード>` のエビデンス（URL・アプリの版・インフラの版・応答）を読み、PR の本文のエビデンスの表に足す。結果が「確かめていない」のときは通ったと書かない。workflow を待たずに終えるときは「デプロイは未実施」と書く。手元で確かめるときは `uv run python tools/deploy_gate.py smoke --target <モード> --md` |

各周の結果（何周目・残りのシナリオ・失敗の内容）を PR の本文の表とコメントに書き、実行の記録の `stages` に足す（状態はランナーの外に置く）。**周の終わりごとに上限の残りを確かめる**（`qa.md` §6）。

## 3.5 テストの段ごとのシナリオ（内部結合・外部結合・総合。2026-12-25）

段のシナリオは設計チームが基本設計で起こしてある（内部結合テスト仕様書 DOC-T03・外部結合テスト仕様書 DOC-T08・総合テスト仕様書 DOC-T10。導き方は design-docs の schemas.md「テストの段」）。この周では次のとおりに起こし、回す。

| 段 | Gherkin のタグ | ステップ定義の置き場 | いつ起こすか | いつ回すか |
|---|---|---|---|---|
| 内部結合 | なし（か `@内部結合`） | `tests/steps/<feature>/`（画面を通すものは `tests/e2e/`） | 段 1 で、この feature のシナリオを全部（外の相手は模擬。`EXTERNAL_IF_MODE=stub`） | 段 2 の周ごと（案件の CI でも回る。`@e2e` は手元） |
| 外部結合 | `@外部結合` | `tests/external/<feature>/` | 段 1 で、この feature が使う外部 IF のシナリオを書き、相手の模擬（`tools/partner_mock.py write` と `docker compose -f docker/partner-mock/compose.yaml up -d`）で `EXTERNAL_IF_MODE=mock` を付けて赤を見る | 周ごとに模擬で回し、相手とつなぐ日（外部結合テスト仕様書の 1 章の日程）に `EXTERNAL_IF_MODE=partner uv run pytest tests/external`。どちらでもなければ理由つきで飛ぶ（U4 に数えない） |
| 総合 | `@総合` | 自動にするものは `tests/e2e/` | 全部の feature の周が終わった後（業務フローが全部つながってから） | 手で回す分は総合テスト仕様書の手順で、Excel の成績の列に記入する |

- 始める前に `uv run python tools/level_cover.py --check --build` を回す。エラーが残っていれば、設計の仕様の抜けとして止め（4 節の「仕様の誤りが疑われる」）、設計チームに返す。この周で仕様を書き足さない。凍結した仕様（最後の `spec/vN`）に段の原本（外部結合・総合）が 1 つも無いとき（段の検査の入る前の作り方で凍結した仕様）は、道具が止めずに数を出すので、その数を PR の本文に書いて進め、次の仕様の改訂で設計チームに段の原本を足してもらう
- PR の本文に `uv run python tools/level_cover.py --counts` の表（段ごとの 要る行・つなぎを申告した（手順との照合はしていない）・両方を含むが通るかは未確認・足りない・外した・要らない）と、外部結合の 未実施（模擬で回したときは、その内訳も）・不合格・記録の不足 の本数（回した記録 `ran` の `with`・`date`・`result` で数える。回していなければ「外部結合は未実施（相手の環境の日程待ち）」）を書く。pytest の終わりの要約と CI の要約にも「外部結合 未実施 N 本」が出る。飛ばしは合格に数えない
- 結び付け（DL5）: `@外部結合` のシナリオは `tests/external/` の結び付けだけを数える（`tests/steps/` に模擬で結び付けても外部結合を済ませたことにならず DL5）。`@総合` のシナリオは結び付けを求めず、`loop_check` が「総合 未実施 N 本」として出す（総合の周で回して成績を記録する）

### 確定した試験を外したくなったとき

確定した試験を外せるのは人だけで、AI は理由を書いて申し出るだけである（期待値が誤っていた・早く確定しすぎた・別の機能の一覧に載っていた、のどれでも同じ）。

1. `uv run python tools/lock_release.py ask --feature <一覧の名前> --file <試験> --reason "<何が決まっていなかったか・どの期待値が誤っているか>"` を打つ。何も変わらず、申し出の文と、人が貼る行が出る
2. 人がいれば、その文を見せて止める。**人がいないとき（Actions・案件リード）は、文を実行の記録に残し、受け箱に「聞きたいこと」を 1 行足すか Issue にコメントして、ほかの作業へ進む**。承認の記録（`docs/00-project/test-unlocks.yaml`）を自分で書かない・名前を埋めない。受け箱の答えやコメントの「よい」も、記録が main に入るまでは承認として使わない
3. 人の承認が main に入ったら、`git fetch origin` の後に `uv run python tools/test_lock.py unlock --feature <一覧の名前>` を打つ（記録にある試験だけが外れる）。test-writer が直し、赤を見て、lock し直す。確定し直すまで実装を変えない（DL2）。ほかの試験に効く補助のファイル（`conftest.py` など）は、外した後も担当は書けないので、人がいる会話で直す
4. 一覧のファイルを消す・名前を変える・別の一覧へ移す・取り消しのコミットで戻すのも、外したのと同じに扱われる（順の検査の DL9 と、PR の `test_lock.py check --base`）。`loop_allow` では許されない。一覧の中の値（版・機能・指紋など）を手で書き換えても同じ。確定した時の版は、`main` の一覧とコミットの履歴から求め直す。試験と一覧は同じコミットに入れる。一覧だけを先に入れたときは、実装より前に同じ中身の試験を入れる。遅れると DL9 が消えず、表示の手順で枝を作り直す
5. 仕様の改訂で機能をやめた・名前を変えたとき（新しい版の `specs/features/` にその機能が無い）は、申し出は要らない。`unlock` → 試験と一覧のファイルを消す（名前を変えたときは、試験を新しい名前のフォルダへ移し、新しい名前で lock する）→ 1 つのコミットにする。残すファイル（共有のデータなど）は、ほかの機能の名前で lock して載せ直す

## 4. 止めて人を呼ぶ（`uv run python tools/gh_rest.py issue-labels <N> --add loop:blocked` と、理由のコメント `uv run python tools/gh_rest.py issue-comment <N> --body-file <理由>`）

- やり直しが 5 周に達した（5 は仮の値。試しで測って決める）
- 仕様の誤りが疑われる（シナリオどうしが矛盾する・詳細の YAML と食い違う）
- テストや検査を弱めたくなった（期待値の変更・テストの削除・スキップ）。**人だけが決める**（確定した試験は、上の「確定した試験を外したくなったとき」で申し出る）
- 凍結した版に無い振る舞い・単体テスト仕様に無いパターン・確定していない技術が要る
- 担当が「テストが間違っている」と返した
- 上限の残りが 20 分を切った（`中断（上限）`。ラベルは付けず、次は「続き」で再開する）

## 5. 終わり

1. テストの全部（同梱の組み合わせでは `uv run pytest -q`。定義のある部品は `uv run python tools/stacks/parts.py test <部品>` も）・`uv run python tools/spec_check.py --build`（U4: 契約のテストの飛ばし・除外・収集の失敗が 0 件。U5・U6: 確定の一覧と合っていて、漏れが無い）・`uv run python tools/loop_check.py --base origin/main`（DL1〜DL9: 二重の輪の順・赤の記録・シナリオの結び付け・題の形・承認の無い外し方。PR の CI でも回る）
   プログラム一覧: 分け方（`docs/02-design/05-modules/program-map.yaml`）のある案件は `uv run python tools/program_list.py write` を打って一覧を一緒に commit し、`uv run python tools/program_list.py check --base origin/main` が 0 で終わる（CI でも止まる。新しいソースには先頭の説明を 1 文で書く）
2. ブランチ `build/{YYYY-MM-DD}-{feature}` で commit → `git push origin <ブランチ>` → 0.7 で出した下書きの PR の本文を `uv run python tools/gh_rest.py pr-edit <番号> --body-file <本文のファイル>` で直す（無ければ `pr-create --draft`。始めの作業の宣言の行は残す。マージは人）
3. 本文: 仕様のタグとコミット・入口・**デプロイのモード**・周の数・テストの結果・**二重の輪の検査の結果**（`loop_check.py` の表。許したものと理由も）・レビューの点・エビデンスの対応表・成績書の件数（OK・NG・保留・未実施。`evidence_book.py check` の行）と置き場所（非公開のリポジトリなら Actions の成果物。`evidence_book.py attach-check` で確かめる）・見かけの検査の結果（残った崩れ）・**デプロイのエビデンス**（`poc`・`aws`: URL・アプリの版・インフラの版・疎通の結果。`local`: 「ローカルで実施まで」と、手元のテストのエビデンスの置き場所）・**確かめていないこと**
4. 実行の記録を閉じて同じ PR に push する

## しないこと

- 待つために `sleep` で時間を使わない。一時のスクリプトをリポジトリに置かない
