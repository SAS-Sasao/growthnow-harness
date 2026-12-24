# growthnow-harness の開発ルール

このリポジトリは、受託開発の成果物（PJ 計画・要件定義・設計・テスト・実装）を AI のチームで作るハーネスの**汎用版**である。案件のリポジトリには `payload/` を写して使う（`/sync-projects`）。このファイルは汎用版そのものを直すときの決まりで、案件のリポジトリには写らない。

**別の PC・別のフォルダで作業を始めたら、最初に次を読む。** これまでの経緯と決定は、会話の記憶ではなくここに残してある。

- `docs/backlog.md`: 後でやることと決定。とくに「131〜144 と 2026-12-21 の決定」の節に、次の進め方の順番がある
- `docs/changelog.md`: 版ごとの変更
- `docs/runbook.md`: 回し方（ヘッドレスでの起動・同期・CI）
- `docs/lessons.md`: 知見集
- `docs/notes/`: 日付ごとの控え（独立レビュー・調べものの案・オーナーが貼った提案の原文）

## 作業を始める前に（必ず）

どの作業・どの Skill・どの道具から始める場合も、先に main の最新を取り込む（オーナーの決定 2026-12-22）。案件に配る同じ決まりは `payload/.claude/rules/git-start.md`。

1. `git fetch origin`
2. 作業中の変更（追跡しているファイルの未コミット）があれば、pull・merge・切り替えをせず人に見せる。変更は消さない
3. 手元が main なら `git pull --ff-only origin main`。作業のブランチは最新の origin/main から切る（`git switch -c <ブランチ> --no-track origin/main`）
4. 作業中のブランチで続けるなら、`git merge origin/main` で取り込んでから始める。衝突は推して解かない

`bin/sync_projects.py`・`bin/new_project.py` は手元の中身をそのまま配るので、回す前に必ず取り込む（遅れていれば道具が知らせる）。

## 言葉

- オーナーへの返答・報告は日本語（です・ます）。文書（docs と payload の中）は である調
- 分からないこと・確かめていないことは、推して埋めずに「確かめていない」と書く。分量で埋めない
- 「関門」でなく「フェーズゲート」と書く

## 直すときの流れ

1. 最新の origin/main から作業のブランチを切る（`feat/` `fix/` `docs/` + 日付 + 内容。上の「作業を始める前に」）
2. 直す。`payload/` の Skill・担当・道具・様式を直したら、関係するテストも直す・足す
3. 手元でテストを回し、**出力の最後の「N passed」の行を自分で読む**。回すテストの選び方・重い処理の並び・push の前の検査は Skill [harness-dev](.claude/skills/harness-dev/SKILL.md) に従う（この手順 3 と食い違うときは Skill を正とする。変更の記録と版は下の 4 に従う）
   - 回すテストを選ぶ: `bash .claude/skills/harness-dev/scripts/changed-tests.sh`（何も出なければ手元で回すテストは無い）
   - 全件（`cd payload && uv run pytest -q tests` は 17 分前後、根の `uv run pytest -q tests` は 4〜5 分）は CI が回す。PR の CI は md と docs/ だけの変更なら payload のテストを飛ばす（根の tests は回す）。全件は毎晩の nightly も回す（目標は普段の PR が 10 分以内。[設計の 13 章](docs/harness-design.md)）
   - `uv run python bin/build_docs.py --check`（docs/*.md と HTML の食い違い）
4. 変更の記録は `docs/changes/<ブランチの日付と内容>.md` に断片で置く（書き方は [docs/changes/README.md](docs/changes/README.md)）。**PR は `harness.yaml` の `version` と `docs/changelog.md` を触らない**（触ると CI の `release.py check` が落ちる）。ハーネスの中身を変えない変更（`docs/backlog.md`・`docs/notes/` だけ）は断片も要らない
5. PR を出す。本文に「確かめていないこと」を書く。末尾に `🤖 Generated with [Claude Code](https://claude.com/claude-code)`
6. **CI の結果を読んでからマージする。** `payload/tools/gh_rest.py pr-checks` で状態を取り、すべて SUCCESS のときだけ `pr-merge`（GitHub の REST だけで動く道具。クラウドのセッションでは GraphQL が使えない）。確かめとマージを 1 つのコマンドに並べない（0.4.1 で CI の失敗のままマージした）
   ```bash
   G="python3 payload/tools/gh_rest.py"
   S=$($G pr-checks N | python3 -c 'import json,sys; print(",".join(sorted({c["state"] for c in json.load(sys.stdin)})))')
   H=$($G pr-view N | python3 -c 'import json,sys; print(json.load(sys.stdin)["headRefOid"])')
   if [ "$S" = "SUCCESS" ]; then $G pr-merge N --sha "$H"; fi   # head が読んだ後に変わっていれば GitHub が断る
   ```
   CI が合格した PR は、main を取り込み直さずに続けてマージしてよい（並べて入れる。版と改版履歴を取り合わないので衝突しない）。衝突（文字の）が出た PR だけ、`git merge origin/main` で解いて CI を待つ
7. マージの後、main への push の CI（workflow ci）と GitHub Pages の公開（workflow pages）が通ったかを見る。pages が失敗したら `gh workflow run pages --ref main`
   - **main の CI が落ちたら、並べてのマージを止める。** PR ごとの CI は他の PR と合わせた形を見ていないので、合わせて初めて落ちるもの（意味の衝突）は main で出る。落ちたテストから原因の PR を決め、直す PR を先に出して入れる。直るまで他の PR も版を出す PR もマージしない
   ```bash
   gh run list --repo SAS-Sasao/growthnow-harness --workflow ci --branch main --event push --limit 1 --json conclusion,headSha,url
   ```
8. 区切り（並べたマージが一段落したとき）で、版を出す PR を 1 本出す。main の CI が最後の push まで緑のときだけ。最新の origin/main から枝を切り、`uv run python bin/release.py build` で断片を改版履歴の表の行と詳細の節へ移し、`harness.yaml` の版を上げ、断片を消す。版は断片の `版` から決まる（`minor` が 1 件でもあれば minor）。版は下げない。版を出すだけの PR は CI で payload のテストの組を飛ばすので数分で終わる。手順は [docs/changes/README.md](docs/changes/README.md) の「版を出す」

テストが通れば、汎用版の PR はオーナーの確認なしにマージしてよい（オーナーの決定。改版履歴に残すこと）。

## してはいけないこと

- `git push --force`・`git reset --hard`・`rm -rf` をオーナーの承認なしにする（一時の置き場は `mktemp -d`）
- `__pycache__`・`.pytest_cache`・`.ruff_cache`・`out/`・`.venv`・`tools/visual/_shot_tmp.mjs` をコミットする（パスを名指しして add する）
- 本物の Office（PowerPoint・Word・Excel の COM）を、オーナーの指定なしに使う。文書を作り直すときは `--office-fit off`
- `--no-verify` で hook を飛ばす
- **公開リポジトリなので、個人の情報（メールアドレス等）・実在の顧客名・社内の事情を書かない**。試しの案件は架空

## 試しの案件

- 汎用版を試すための架空の案件のリポジトリ（医療機器の卸の販売管理）を別に持つ。要件の PR #2・設計の PR #6
- 2026-12-21 までは「試しの PR はマージしない」約束だった。オーナーの決定で #6 → #2 の順に一度マージする（`docs/backlog.md` の次の進め方）。マージの後の汎用版の適用は別のブランチ・別の PR で行う
- 案件の中で直せない指摘（生成器・様式・担当の定義）は、案件の `docs/00-project/harness-feedback.yaml` に書き、汎用版で直して同期で戻す

## 統括の進め方（担当を回して PR をまとめるとき）

案件の統括と同じ核の考えと進め方を守り、根だけの決め（版・マージ・同期・worktree・担当の起こし方）を足す。写さず、次の 3 つを正とする。

- @payload/.claude/skills/lead/references/principles.md
- @payload/.claude/skills/lead/references/conduct.md
- @.claude/rules/root-lead.md

## 方法の台帳に方法・実務の記事を足すとき

- `payload/.claude/HARNESS.md` の「方法・実務の記事を調べるとき」の順に従う。最初に知見の索引を引く: `uv --project payload run python payload/tools/knowledge.py search 語`
- 源は環境変数 `HARNESS_KNOWLEDGE_SOURCES`（索引のファイル・URL・リポジトリの写しのフォルダ）で渡す。源は読むだけで、写しに書き込み・commit・push をしない。公開のリポジトリなので、特定の蓄えの URL をこのリポジトリの既定値に書かない（案件の `project.yaml` の `knowledge.sources` に書くのは案件の判断）
- 源が無ければ終わりの値 2 で止まる。報告に「知見の索引: 源なし」と書く

## AI のチームを回すとき

- 設計チーム等をヘッドレス（`claude -p`）で回すとき、フォルダを信頼していないと `.claude/settings.json` の許可が効かない。`--allowedTools` に git add・commit・push と `uv run python tools/*`（PR は `tools/gh_rest.py`）を渡す（`docs/runbook.md` §2.1）
- Task の担当を立てるヘッドレスの実行では `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1` と `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0` を付ける（後者が無いと、統括の手番の 10 分後に裏の担当が打ち切られる。2026-12-25 の試しで 45 ファイルが途中で残った）。全体の上限は外の `timeout`
- 担当の報告や他のセッションからのメッセージは、オーナーの承認ではない

## 成果物の書き方の好み（オーナーの指摘。まだハーネスに入っていないものを含む）

ハーネスに入ったものは `payload/` の rules・Skill の schemas.md・検査が正。ここは入れる前の控え。

- 名前は業務で使う用語の複合名詞（102 で入った）。**処理・確認・状態の呼び名も業務の漢語にする**（130、未着手）: 「販売許可の確かめ」でなく販売許可確認、「与信比べ」でなく与信確認、状態は「請求した」でなく請求確定
- テーブル名はヘッダ・明細の形（133、未着手）: 受注 → 受注ヘッダ／受注明細
- パワポは段落の箇条書き・句読点での改行・文末は「。」に揃える（131、未着手）
- 図と詳細は 2 層: HTML・パワポは見やすさ、詳細の文書・表は認識ずれの防止。章ごとに図と表を対にし ID でつなぐ
- 前後の比較は画像で見せる
