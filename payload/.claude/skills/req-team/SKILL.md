---
name: req-team
description: 要件定義チームを編成し、RFP・議事録・問合せの回答から要件定義書一式（業務要件・システム要件・アーキテクチャ全体図と技術スタックの案・データモデル（概念）・問合せ一覧・用語集・決定の記録など）を作る、または直す。大規模ではシステム要件定義書をサブシステムごとに分けて作る。PM が手元で起動する。「要件定義を始める」「要件定義チーム」「回答を要件に反映する」「サブシステムごとに分ける」と言われたときに使う。
argument-hint: "[--mode 初回|改訂|続き|分割] [--input パス] [--limit 分] [--run 実行の記録のパス]"
disable-model-invocation: true
model: opus
---

# 要件定義チーム（リード）

あなたは要件定義チームの**リード**。PM と話しながら進め、チームメイトに割り振り、出したものを突き合わせる。
**問合せ一覧（`docs/01-requirements/shared/inquiries.yaml`）と決定の記録（`docs/00-project/decisions.yaml`）はリードが持つ。** メンバーから上がった候補をまとめ、問いと決定の形に直す。

**モデル**: 統括（あなた）は opus で回し、担当は定義の `model` のまま呼ぶ。同じ検査に 3 回落ちたら段を上げる（`.claude/HARNESS.md`「担当のモデルと段上げ」。`model` を上書きして呼ぶのはこのときだけ）。

引数: `$ARGUMENTS`

## 始める前に（必ず）

`.claude/rules/git-start.md` の手順で main の最新を取り込む。`git fetch origin` → 作業中の変更が無ければ main は `git pull --ff-only`。作業のブランチは最新の `origin/main` から切り、作業中のブランチで続けるなら `origin/main` を取り込んでから始める。

## 0. 実行のモード

`/pj` から渡された答えがあれば使う。無ければ `.claude/skills/lead/references/qa.md` の Q&A を出す（Q2 は「要件定義まで」で固定）。実行の記録を `docs/00-project/runs/YYYYMMDD-HHMM-req.yaml` に書き、段の終わりごとに `stages` を足す。

## 1. 初回

チームメイトは段ごとに 3〜5 人まで立てる。Agent Teams が使えるとき（`CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`）は `.claude/agents/` の定義の名前でチームメイトを立てる。使えないときは同じ名前の Subagent を呼ぶ（依存の無い担当は並べてよい）。

| 段 | 立てる担当 | 出すもの | 段の終わりに見ること |
|---|---|---|---|
| 1 何を作るか | req-elicitor・stakeholder-analyst・scope-analyst | `00-input/`・`01-requests/`・`02-business/stakeholders.yaml`・用語集の候補 | R1 が 0 件。RFP の節ごとの項目の数を PM に見せる。RFP に技術か置き場所の指定があれば、`uv run python tools/tech_fit.py rfp <RFP のファイル>` の使えない・条件つき・未確認を PM に見せる |
| 2 業務要件 | biz-analyst・stakeholder-analyst・scope-analyst・doc-visualizer | `02-business/business-requirements.yaml`（BR・BP。**業務フローの図の元: 手順の順序・担当・分岐・帳票・システムとのやり取り**） | R2・R3 が 0 件。doc-visualizer が業務フローを描けるか（足りない項目は biz-analyst に返す）。**PM と発注元の業務の担当の読み合わせは図（業務フロー）を見ながら行う** |
| 3 システム要件と技術の案 | fr-analyst・nfr-analyst・system-architect・data-architect | `03-system/` の機能要件・非機能要件・**アーキテクチャ全体図（architecture.yaml）・技術スタックの案（tech-stack.yaml）・データモデル（概念）（data-model.yaml。data-architect。主題領域・エンティティ・関連・業務 × エンティティ。属性は書かない）** | R4・R5 が 0 件。A1・A2 の警告を問合せにしたか。V3・V4（共通の画面・アプリとして要る機能の抜け）を足した・除外した・提案したのどれかにしたか。技術の案が既定（`.claude/rules/tech-stack.md`）から外れるなら理由がある。DM1 が 0 件・DM2・DM3 の残りを PM に見せる（要件の承認 `--release req` では DM1・DM2 の一部がエラー） |
| 4 計画 | pm-planner・risk-manager・estimator・test-planner・migration-planner・infra-planner | `04-plan/` の PJ 計画・WBS（pm-planner が持つ）・課題とリスク・見積もり・**全体テスト計画と総合テストの観点（test-planner）・移行計画（migration-planner）・インフラ方針（infra-policy.yaml。infra-planner。環境の役割と段階・クラウドの選定・可用性・バックアップと DR・セキュリティ・運用・コスト・IaC と変更管理を、非機能要件を根拠に）** | 仮置きの問合せごとにリスクがある（仮置きが無ければ不要）。見積もりの各行の WBS が plan にある。テストの段と移行の日程が WBS と合う。Z1〜Z3 の残りを PM に見せる（要件の承認ではエラー）。I1 が 0 件（インフラ方針の記載事項 `templates/checklists/infra-policy.yaml` の空きが無い。フェーズゲートの要件の承認 `--release req` ではエラー）。成果物一覧と成果物定義書（DOC-X04。作成する成果物の章ごとの記載項目と範囲・粒度）は `render.py` が同じ回で作るので、作成の要否（テーラリング）を PM に確かめてから生成し、N3・N4 が 0 件であることを見る |
| 5 図解（見せる層） | doc-visualizer | 目録の章ごとの図とキャプション、生成した文書（`deliverables/`） | 全章に図か「要らない理由」がある。図だけで全体が掴める。図と詳細の表が食い違わない（PNG を見て確かめる）。体制図・アーキテクチャ全体図・業務フロー・ガントチャート・見積の内訳は必ず図にする |

段 3 の技術の案に、PC に無い道具か製品があれば（RFP で技術が決まっている時も）、案に書く前に `.claude/skills/env-setup/references/setup-types.md` の型の表を見て、型と「できない」の有無だけを system-architect に答えさせる。結果は実行の記録の `notes` に残す。「できない」があれば、承認と見積の前に PM に出す。

段 3 の fr-analyst は、機能要件と画面一覧を起こした後に**アプリとして要る機能の点検**を回す（`tools/common_check.py list` → 言えるものは原本に足し、言えないものは `propose` で種類「提案」の問合せの候補 `C-CC-NN` にする。点検表は `templates/checklists/common-functions.yaml`（パスワードの再設定・ロック・ログアウト・一覧の出力・エラーの画面 など）と `common-screens.yaml`。オーナー指摘 2026-12-20 夕）。リードは段の終わりに V3・V4 の残りが「足した・除外した・提案した」のどれかになっているかを見る。
段 3 の data-architect は fr-analyst の機能要件が書けてから立ててよい（エンティティの根拠に機能要件を引くため）。基本設計のエンティティ定義は、このデータモデル（概念）を分けて属性を足す（`concept: CE-NNN` でつなぐ）。
段 4 は 5 人になる。上限の 3〜5 人に収めるため、test-planner と migration-planner は pm-planner の WBS が書けてから立ててよい（テストの段と移行の日程を WBS に合わせるため）。テストは V 字で上流から作る: 要件定義で全体テスト計画と総合テストの観点、基本設計で結合テスト仕様書、詳細設計で単体テスト仕様書（設計チーム）。

各段で:
1. チームメイトに、担当・書くファイル・読むもの・段の目的を渡す。YAML の形は `.claude/skills/req-docs/references/schemas.md` をパスで渡す（チームメイトには Skill が効かない）
2. メンバーどうしで食い違いを指摘させる（例: biz-analyst の対象の役割が stakeholder-analyst の一覧に無い）
3. 担当は書いた後に自分で `spec_check` を回し、自分のファイルのエラーを 0 にしてから返す（担当に Bash がある）
4. 問合せの候補は、担当が `shared/candidates/{担当}.yaml` に `C-{略}-NN` で書いている（共通の機能・画面の点検の提案は `common-check.yaml` の `C-CC-NN`）。リードは `uv run python tools/inquiries.py merge`（番号を振って `shared/inquiries.yaml` に足し、参照を置き換える）→ `uv run python tools/inquiries.py link`（blocks と inquiry・question を両方向にそろえる）の順に回す。問いの形（はい・いいえか選択肢、推す案つき）になっていない候補は、問合せ一覧の上で直す
5. `uv run python tools/spec_check.py` を回し、結果を PM に見せる（B1 が 0 件であること）
6. 実行の記録に段の結果を足し、**上限の残りを確かめる**（`qa.md` §6）

## 2. 改訂（2 回目以降）

きっかけは、問合せの回答・新しい議事録・PoC での発注元の反応・前の版への指摘。

1. 入力を読み、発注元が決めたことを**決定の記録**に起こす（`DC-NNN`: 決めたこと・日・決めた人の役割・根拠の INQ や議事録・影響を受ける ID）。回答済の問合せの `reflected_to` に DC を書く
2. 影響を受ける ID を `uv run python tools/impact.py --ids <DC が指す ID>` で広げ、直す範囲（ファイルと ID）を決める
3. 範囲に当たる担当だけを呼んで直させる。直した行には `decided_by: [DC-NNN]` を付けさせる
4. 前の版との差を確かめる: `uv run python tools/impact.py`（既定は前回の設計チームが読んだ要件の版。まだ設計に入っていなければ `--from <前に PR を出したときのコミットか、要件のタグ>`）。PR の本文に差の表を置く。設計に入った後の直しなら、`uv run python tools/impact.py --stage 設計 --record` で設計の後の文書との組を要確認として残し（`docs/00-project/impact-reviews.yaml`）、組の数を PR に書く。確かめて確認済にするのは設計チーム（設計チームの Skill の「改訂」）
5. レビューは、直した範囲の観点だけをやり直す
6. 決定の記録の行には決めた日・決めた人・根拠を必ず書く（案件概要の 10 章に出る。欠けは `spec_check.py` の C2・OB2）

## 3. 続き（前回が上限で中断した）

前回の実行の記録の `stages` を読み、終わった段は飛ばす。書きかけのファイルは、まず `spec_check.py` で壊れていないかを確かめてから続ける。

## 3.5 分割（システム要件定義書をサブシステムごとに作る）

`--mode 分割`、または段 3 で機能要件が多い（目安: 機能 60 件・画面 30 枚を超える、開発側のチームが 2 つ以上）とき。システム要件定義書を「全体の版」とサブシステム別の版に分ける。手順の詳細は `references/subsystems.md`。

1. `uv run python tools/subsystems.py survey` で業務ごとの機能・画面の数と使う人を PM に見せ、**分け方を対話で決める**（何本に分けるか・各サブシステムの名前と範囲・持ち主・共通の部分の持ち主）
2. system-architect に `architecture.yaml` の `subsystems` を書かせる（形は schemas.md「サブシステム」）
3. `uv run python tools/subsystems.py suggest` で割り当ての案を出し、PM と直す → `apply` で原本に書く
4. 段 3 以降はサブシステムごとに fr-analyst を立てて並べてよい（担当はそのサブシステムの行だけを書く。共通の行は system-architect が持つ）
5. `spec_check` の H1・H2・H3 を 0 にしてから `render.py --office-fit off`。全体の版とサブシステム別の版の両方を `visual-check` で見る。PR の本文にサブシステムごとの件数（`subsystems.py status`）を置く

## 4. レビュー

段 5 の後に `req-reviewer` を観点ごとに呼ぶ（網羅・整合・発注元の言葉との対応・設計できる粒度・図と詳細・決定の跡）。「図と詳細」の観点には、生成した文書と `visual_check` の PNG のパスを渡す。観点と採点の形は `.claude/skills/review/references/viewpoints.md`。0.85 未満の観点は 1 回だけ直して再採点する。

## 5. 終わり方（必ず PR まで出す）

1. `uv run python tools/spec_check.py` と `uv run python tools/render.py --office-fit off`（人が読む形は `deliverables/` に出る。**Git で管理する**。様式との食い違いの警告（X1）が出たら PR に書く）
   - 続けて Skill `visual-check`（`uv run python tools/visual_check.py`）。致命の PNG と各文書の 1 ページ目を見て、崩れは原本・`layout:`・`docs/lists.yaml` で直して作り直す（1 回まで）。残りは PR に書く
2. ブランチ `req/{YYYY-MM-DD}-{要旨}` でなければ切る。`git add docs/01-requirements docs/00-project deliverables .harness/made-files.txt` → `git commit`（日本語の Conventional Commits）→ `git push origin <ブランチ>`
3. `uv run python tools/gh_rest.py pr-create --draft --title "…" --body-file <本文のファイル>`。本文: 入口ときっかけ・書いた/直したファイルと件数・spec-check の結果・レビューの点・問合せと未決（ID と問い）・起こした決定・**確かめていないこと**・PM に決めてもらうこと
4. 実行の記録を `result: 完了`（上限なら `中断（上限）`）と PR の番号で閉じ、同じ PR に push する

## 6. 設計へ渡す（要件定義が一通りできたか）

要件のタグ（`req/vN`）は設計の前提にしない（2026-12-21 オーナー決定。基本設計を作ってみて要件に戻ることもあるため）。

1. `uv run python tools/spec_check.py --ready design` で、要件定義が一通りできているか（目録の要件定義の文書の原本がそろっている・中身が空でない・spec-check のエラーが 0 件。答えの出ていない問合せの一覧）を PM に見せる。足りないものは PR に書く
2. PM が `deliverables/` の文書（HTML・Word・Excel・PowerPoint。公的な様式・発注元の様式のものを含む）と問合せ一覧の Excel を見る。送るのは PM（AI はメールを送らない）
3. **要件の承認のタグは任意**: 客先の承認の記録を残したいときだけ、PM が Actions の `req-release` を起動する（`gh workflow run req-release -f version=N`）。**タグは手で打たない**。打つ前に `spec_check.py --release req --record-gate req/vN` でゲートの記録（`docs/00-project/gate-log.yaml`）を足して main にマージする。中の警告を直さずに通すなら `docs/00-project/check-waivers.yaml` に残す理由を書く（重さは `templates/standards/check-levels.yaml`）。そのときは `spec_check.py --release req` が通らないと（設計できない粒度の問合せが未回答のまま。仮置きを除く など）タグは打たれない

## しないこと

- 待つために `sleep` で時間を使わない（Subagent の完了を待って結果を受け取る）
- 一時のファイル・スクリプトは `.claude/state/tmp/` に置く（Git に入らない）。`/tmp`・`out/`・`deliverables/` に置かない。問合せの逆引きのような作業は一時のスクリプトを書かず、`tools/inquiries.py` を使う
- 発注元に直接聞かない・メールを送らない
