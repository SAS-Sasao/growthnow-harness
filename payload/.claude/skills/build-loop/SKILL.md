---
name: build-loop
description: 実装チームのオーケストレーター。凍結した仕様（spec/vN）の 1 つの feature について、環境を確かめ、テストを先に書き、実装し、レビューし、エビデンスをまとめる BDD のループを回す。デプロイのモード（local・poc・aws）で、ローカルで実施まで・Vercel + Neon の簡易デプロイまで・AWS へのデプロイまでを決める。仕様の改訂で直す feature にも使う。Issue のラベル loop:run で Actions が起動する。手元でも試せる。
argument-hint: "[Issue 番号] [feature のファイル] [--mode 初回|改訂|続き] [--deploy local|poc|aws] [--limit 分]"
disable-model-invocation: true
model: opus
---

# BDD のループ（オーケストレーター）

あなたはオーケストレーター。**自分ではコード・テスト・仕様を書かない**（Actions では hooks が止める）。担当の Subagent を順に呼び、止める条件を判定する。

**モデル**: 統括（あなた）は opus で回し、担当は定義の `model` のまま呼ぶ。同じ検査に 3 回落ちたら段を上げる（`.claude/HARNESS.md`「担当のモデルと段上げ」。`model` を上書きして呼ぶのはこのときだけ）。

入力: `$ARGUMENTS`（Issue 番号と、対象の feature）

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

1. `uv run python tools/deploy_gate.py check --target <モード>` を回す（Actions の build-loop も、ループの前に Issue の本文で同じ検査を回す）
2. **終了コードが 1 なら、その場で止める。** 出力の「足りないもの」と「先にやること」をそのまま人に見せ、Issue があれば `loop:blocked` を付けて同じ文をコメントする。`aws` で止まったときは、**先にインフラのリポジトリで `/infra-team --env aws` を回して AWS の環境を構築する**よう促す。モードを `local` に落として黙って続けない（人が `local` を選び直したときだけ続ける）
3. 判定の材料は `docs/00-project/environments.yaml`（環境の記録。インフラのチームが反映のたびに書く）と `project.yaml` の `infra_repo`。Actions（`--ci`）ではさらに、vars・secrets（`poc` は `VERCEL_TOKEN`・`NEON_API_KEY` など）と道具（`poc` は Node.js 22 以上と npx で、Vercel CLI は `vercel@` の固定の版。`aws` は AWS CLI v2）の有無を見る。この 2 つを AI が書き足して通してはいけない（環境の記録はインフラのチームだけが書く）

## 1. 読む

1. 最新の凍結の版を確かめる: `git tag --list 'spec/v*' --sort=-v:refname | head -1`。**無ければ止める**（設計の凍結を待つ）。部分の凍結のとき、版の本文の feature の一覧を見る: `git tag -l --format='%(contents)' <タグ> | sed -n 's/^features: //p'`。`all` でなく、この feature が一覧に無ければ**止める**（その feature の設計のレビューと凍結を待つ。loop:blocked）
2. 凍結した版と作業のブランチで `specs/` に差が無いことを確かめる: `git diff <タグ> -- specs/`。差があれば止める
3. 改訂のとき: `uv run python tools/impact.py --from <前の spec/vN>` で、この feature で変わったシナリオと UT を出す。直すのはそこだけ。前に確定した一覧は、段 1 の前に `uv run python tools/test_lock.py unlock --feature <名前>` で解き（新しい凍結の版で `specs/` が変わったときだけ解ける）、段 1 の終わりに lock し直す。「続き」で一覧がすでにあるテストは書き直させない（新しいテストだけ足して lock する）
4. 作業の計画（対象のシナリオ・単体テスト仕様の UT）を PR の本文の表に書く。この周で書く UT は、feature が受け持つ機能の分（UT の `fn` の先頭の FN に、その `@FN` を一番多く付けた feature が受け持つ）。確定の後の `spec_check.py --build` の U3 は、凍結して確定した feature の受け持ちの UT だけに抜けを言う

## 2. 環境（最初の 1 回）

確定した技術スタック（`docs/02-design/00-architecture/tech-stack.yaml`）の環境（`compose.yaml`・`Dockerfile`）が無い、または技術スタックが変わったときは、先に `env-engineer` を呼ぶ（Skill `env-setup`）。`docker compose up -d` と疎通の確認が通るまで実装に進まない。

**依存を足すとき**: 依存の定義と lock を書けるのは `env-engineer` だけ。`implementer`・`test-writer` がライブラリを要ると返したら、確定した技術スタックにあるもの（とその部品）は `env-engineer` に版を固定して足させ、確かめてから元の担当に戻す。技術スタックに無いものは 4 節の「確定していない技術」として止める。

## 3. 1 周

**画面のある案件の最初の feature は共通部品**。`src/web/shared/` が無い、または `docs/02-design/02-screens/ui-parts.yaml` が前の版から変わっていたら（`git diff <前の spec/vN> -- docs/02-design/02-screens/ui-parts.yaml`）、業務の feature の前に、部品・書式・共通メッセージの表と部品の見本の画面（全部の状態: 0 件・上限・読み込み中・エラー・確認の窓）を作る周を回す。見本の画面は `visual-check` で 3 つの幅とライト・ダークを撮る。業務の feature の周は、この共有の部品だけで画面を組む（足りない部品は共有に足してから使う）。直した部品を使う画面は `uv run python tools/common_scan.py uses <ID>` で出し、その画面のテストも回す。

| # | 段 | 呼ぶ担当 | 終わりの条件 |
|---|---|---|---|
| 1 | テストを先に書く | test-writer | `uv run python tools/red_check.py <この周で書いた・直したテストのファイル>` の終了コードが 0（テストの誤り 0 件・未確認 0 件・実装の前から通るテスト 0 件。未確認は、足りない名前が設計と合いきらないものと、テストの側の物で設計の名前を読んだもので、打ち間違いなら test-writer が直す。通ってよい理由があるもの・未確認のうち設計に無い呼び方で正しいと確かめたものは、実行の記録の `red_allow: [{test, reason}]` に書き `--allow <実行の記録>` を付ける。改訂では `-k` で変わった UT・シナリオに絞る）。終わったら期待値を確定する: `uv run python tools/test_lock.py lock --feature <feature の名前>` → 作業のブランチを切り、テストと一覧（`docs/00-project/test-locks/`）を一緒に commit して `git push origin <ブランチ>`（途中で止まっても確定が残る。「続き」はこのブランチで始める。載ったファイルは hooks が test-writer に書かせない） |
| 2 | 実装する | implementer | `uv run pytest -q` と `uv run python tools/spec_check.py --build` が通る。画面を作るときは Skill `frontend-design` に従う（`.claude/rules/ui.md`） |
| 3 | レビュー | review-spec・review-security・review-quality | 3 つとも 0.85 以上。指摘があれば 2 へ戻る |
| 4 | エビデンス | evidence-reporter | 要件 ↔ シナリオ ↔ テストの対応表に全ての要件がある |
| 5 | 見かけ | （自分で）Skill `visual-check` | 画面のある feature: Playwright の E2E で画面ごとにスクリーンショット（ライト・ダーク・スマホ幅）を撮り、`tools/visual_check.py --files <HTML か URL を保存したもの>` と PNG を Read で見る。見る観点は Skill `frontend-design`（文字の詰まり・揃え・余白・色の対比・はみ出し）。崩れは 2 へ戻す（この段のやり直しは 1 回まで。残りは PR に書く） |

| 6 | デプロイと疎通（`poc`・`aws` のときだけ。全部の周が終わった後に 1 回） | （自分で）workflow `deploy` | 人が `gh workflow run deploy -f target=<モード>` で起動する（AI は起動しない。environment `poc`・`production` の人の承認がある。起動の前に `uv run python tools/publish_keys.py` で承認の設定を確かめる）。終わったら `gh run view` で結果と、成果物 `deploy-evidence-<モード>` のエビデンス（URL・アプリの版・インフラの版・応答）を読み、PR の本文のエビデンスの表に足す。workflow を待たずに終えるときは「デプロイは未実施」と書く。手元で確かめるときは `uv run python tools/deploy_gate.py smoke --target <モード> --md` |

各周の結果（何周目・残りのシナリオ・失敗の内容）を PR の本文の表とコメントに書き、実行の記録の `stages` に足す（状態はランナーの外に置く）。**周の終わりごとに上限の残りを確かめる**（`qa.md` §6）。

## 3.5 テストの段ごとのシナリオ（内部結合・外部結合・総合。2026-12-25）

段のシナリオは設計チームが基本設計で起こしてある（内部結合テスト仕様書 DOC-T03・外部結合テスト仕様書 DOC-T06・総合テスト仕様書 DOC-T07。導き方は design-docs の schemas.md「テストの段」）。この周では次のとおりに起こし、回す。

| 段 | Gherkin のタグ | ステップ定義の置き場 | いつ起こすか | いつ回すか |
|---|---|---|---|---|
| 内部結合 | なし（か `@内部結合`） | `tests/steps/<feature>/`（画面を通すものは `tests/e2e/`） | 段 1 で、この feature のシナリオを全部（外の相手は模擬。`EXTERNAL_IF_MODE=stub`） | 段 2 の周ごと（案件の CI でも回る。`@e2e` は手元） |
| 外部結合 | `@外部結合` | `tests/external/<feature>/` | 段 1 で、この feature が使う外部 IF のシナリオを書いて赤を見る（相手の検証環境が無ければ書くだけ） | 相手とつなぐ日（外部結合テスト仕様書の 1 章の日程）に `EXTERNAL_IF_MODE=partner uv run pytest tests/external`。ふだんは理由つきで飛ぶ（U4 に数えない） |
| 総合 | `@総合` | 自動にするものは `tests/e2e/` | 全部の feature の周が終わった後（業務フローが全部つながってから） | 手で回す分は総合テスト仕様書の手順で、Excel の成績の列に記入する |

- 始める前に `uv run python tools/level_cover.py --check` を回す。LV1〜LV4 が残っていれば、設計の仕様の抜けとして止め（4 節の「仕様の誤りが疑われる」）、設計チームに返す。この周で仕様を書き足さない
- PR の本文に `uv run python tools/level_cover.py --counts` の表（段ごとの 要る行・足りない・外した）と、外部結合を回したか（回した日・相手の環境・結果。回していなければ「外部結合は未実施（相手の環境の日程待ち）」）を書く

## 4. 止めて人を呼ぶ（`gh issue edit <N> --add-label loop:blocked` と理由のコメント）

- やり直しが 5 周に達した（5 は仮の値。試しで測って決める）
- 仕様の誤りが疑われる（シナリオどうしが矛盾する・詳細の YAML と食い違う）
- テストや検査を弱めたくなった（期待値の変更・テストの削除・スキップ）。**人だけが決める**
- 凍結した版に無い振る舞い・単体テスト仕様に無いパターン・確定していない技術が要る
- 担当が「テストが間違っている」と返した
- 上限の残りが 20 分を切った（`中断（上限）`。ラベルは付けず、次は「続き」で再開する）

## 5. 終わり

1. `uv run pytest -q`・`uv run python tools/spec_check.py --build`（U4: 契約のテストの飛ばし・除外・収集の失敗が 0 件。U5・U6: 確定の一覧と合っていて、漏れが無い）
2. ブランチ `build/{YYYY-MM-DD}-{feature}` で commit → `git push origin <ブランチ>` → `gh pr create --draft`（マージは人）
3. 本文: 仕様のタグとコミット・入口・**デプロイのモード**・周の数・テストの結果・レビューの点・エビデンスの対応表・見かけの検査の結果（残った崩れ）・**デプロイのエビデンス**（`poc`・`aws`: URL・アプリの版・インフラの版・疎通の結果。`local`: 「ローカルで実施まで」と、手元のテストのエビデンスの置き場所）・**確かめていないこと**
4. 実行の記録を閉じて同じ PR に push する

## しないこと

- 待つために `sleep` で時間を使わない。一時のスクリプトをリポジトリに置かない
