---
name: harness-dev
description: 汎用版（このリポジトリ）の Skill・担当の定義・道具・テスト・手順書を直す作業の進め方。作業場所（worktree）の作り方、直す前に落ちるテスト、手元で回すテストの選び方と重い処理の絞り方（scripts/changed-tests.sh・scripts/heavy.sh）、版と改版履歴と後でやることの番号、push の前の検査（scripts/safe-push.sh）、PR 本文と報告の形、よくある失敗と防ぎ方を持つ。汎用版の枝で直す・テストを回す・取り込む・push する・PR を出す・作業を報告するときに使う。案件のリポジトリで成果物を作る・直す作業には使わない（そちらは payload の Skill）。
hooks:
  PreToolUse:
    - matcher: "Bash"
      hooks:
        - type: command
          command: 'f=.claude/skills/harness-dev/scripts/guard.py; for d in "$CLAUDE_PROJECT_DIR" "$(git rev-parse --show-toplevel 2>/dev/null)"; do if [ -f "$d/$f" ]; then exec python3 "$d/$f" --all; fi; done; exit 0'
    - matcher: "Read|Write|Edit|NotebookEdit"
      hooks:
        - type: command
          command: 'f=.claude/skills/harness-dev/scripts/guard.py; for d in "$CLAUDE_PROJECT_DIR" "$(git rev-parse --show-toplevel 2>/dev/null)"; do if [ -f "$d/$f" ]; then exec python3 "$d/$f" --all; fi; done; exit 0'
---

# 汎用版を直す作業の進め方

汎用版を直す担当が、指示に書かれていなくても守る決まりの置き場である。決まりごとに、破ったときに止める検査（テスト・台本）を `止める:` に書いた。`止める: なし` の決まりは機械が見ていないので、自分で確かめてから報告する。

よくある失敗と防ぎ方は [references/pitfalls.md](references/pitfalls.md)、報告と PR 本文の型は [references/report.md](references/report.md)。

## 1. 受けたら

1. 指示を受けたら、手を動かす前に「何をするか」を 1 行で返す。途中で届いた合図（取り込み・版・止める）も、次の切れ目で 1 行で復唱してから従う。後の連絡が前の指示と食い違うときは後に従う。止める: なし
2. 指示の文面でなく目的を読む。報告に「この指示の目的をこう読んだ」を 1 行書く。止める: なし
3. 作業の分野で実際に使われている方法（規格・公的な手引き・実務の記事）を出典つきで 3〜8 個洗い出し、当てる所と確かめ方を決めてから直す（2 章）。止める: 担当の定義・様式・検査を足すときだけ `payload/tools/methods.py --check`（test_methods.py の ME 系）

## 2. 方法を洗い出す

- 出典は原文を `curl` で取る（WebFetch は要約になる）。取れない・読んでいないものは「未確認」と書く。有料の規格の本文は買わない。止める: なし
- 規格・公的な手引きだけにしない。実務の記事（Zenn・Qiita・はてなブックマーク・技術ブログ・登壇資料）も当たる。種別（規格・公的な手引き／実務の記事／出典の無い慣習）を分けて持つ。止める: test_methods.py::test_ME1_慣習の記事に立場が無いと出る（方法の台帳の中だけ）
- 記事 1 本を決まりにしない。同じことを言う別々の書き手が 2 人以上で「実務で広く見られる」。記事ごとに立場（同じ／別／関係）と、その立場にした本文の一文の引用を書く。止める: test_methods.py::test_慣習は同じことを言う別々の書き手が2人以上で広く見られる（方法の台帳の中だけ）
- 個人の記事は題・URL・場だけを書く。本名・ハンドルを公開の所に書かない。止める: なし
- 役を名乗った意見（「〜の目で」）を根拠にしない。報告と PR 本文に「方法 | 出典 | 当てた所 | 確かめ方 | 当てなかった理由」の表を置く。止める: なし

## 3. 作業場所

- 本体の checkout は触らない。最新の origin/main から worktree を作る: `git fetch origin && git worktree add -b <枝> <置き場>/<名前> origin/main`。枝の名前は `feat/`・`fix/`・`docs/` + 日付 + 内容。止める: なし
- 統括が作業場所と枝を渡したときは、その枝のまま作業する。最新の origin/main から枝を切り直さない（渡された枝のコミットが消える）。main を取り込むときは `git merge origin/main`。止める: なし
- 置き場は再起動で消えない所（`/tmp` は使わない）。試しの一時フォルダは消さずに残す。止める: なし
- 一時のファイル（描画の確かめの画像・台本・出力）は `HARNESS_SCRATCH_DIR`（統括が渡す。無ければ作業場所の `out/scratch`）に置き、`mktemp -d -p <置き場>` で作る。`/tmp` に書かない・読まない（Claude Code の一時の置き場も含む。裏で回した処理の出力だけは読んでよい）。止める: scripts/guard.py（担当には `.claude/settings.json` の hook、この Skill を読んだ会話には Skill の hook。Bash・Read・Write・Edit の /tmp を止める。test_dev_skills.py::test_guard_は一時の置き場の外の_tmp_を止め_置き場を知らせる）
- 読むだけなら作業場所を作らない（チームに読み取り用の写しがあればそれを使う）。根拠は行番号でなく、ファイルとキー（見出し・ID・関数名）で書く。止める: なし

## 4. 直す

1. 直す前に落ちるテストを先に書き、直す前のコードで落ちることを確かめてから直す。止める: なし
2. 決め（数・単位・表記・粒度）を入れたら、計算の関数のテストだけでなく、客先向けの出力（HTML・pptx・xlsx）でその決めが守られているかを見るテストを付ける。「対応」と書くのはその後。止める: なし
3. 客先が読む文書の語は payload の Skill `customer-docs` に従う。止める: その Skill に書いた検査
4. 原本の形（schemas.md など）を変えたら、手元のテストに test_blank_templates.py を含める。止める: test_blank_templates.py::test_置いてある見本が_今の道具で作り直したものと合っている・safe-push.sh
5. オーナーや統括の指摘を直したら、同じ種類を次から止める検査・レビューの観点・担当の文を、同じ PR か後でやること（docs/backlog.md）に入れる。同じ考えが当てはまる他の所を探して報告に書く。止める: なし
6. 同じ決まりの文を担当の定義に何か所も写さない（3 か所以上なら rules に 1 つ置いて指す）。止める: なし
7. 守り（止める仕組み）を作るときは、先に「誰の何を止めるか（うっかりの誤りか、わざと抜けようとする動きか）」と「壁をどこに置くか（文字の照合か、鍵の置き場と人の承認か）」を 3 行で書く。文字の照合は誤りを止める層であり、わざと抜ける動きは止まらない。止める: なし

## 5. テスト

- 回すテストは道具で選ぶ: `bash .claude/skills/harness-dev/scripts/changed-tests.sh`。何も出なければ手元で回すテストは無い（全件は CI）。変えたテスト・変えた道具（payload/tools・bin）を読むテスト・変えた yaml と json の名前を書いているテストを全部出す。「変えたテストファイルだけ」ではない。当たるのが全体の 3 割を超えると、変えたテストと test_<道具>.py だけに絞り、残りは CI に任せる。止める: なし（選んだテストを回さずに push しても止まらない）
- 重い処理（pytest・render・visual_check・build_docs・docker compose）は `bash .claude/skills/harness-dev/scripts/heavy.sh <コマンド>` を前に付ける。止める: heavy.sh（payload の中で名指しの無い pytest は終了 3）・scripts/guard.py（`.claude/settings.json` と Skill の hook。heavy.sh を通さない pytest・build_docs・render・visual_check・blank_templates・soffice を止める。test_dev_skills.py::test_guard_は_heavy_sh_を通さない重い処理を止める）
- 並び（`HARNESS_LOCK_DIR`）は統括が渡したもの（環境に入っていればその値）をそのまま使う。渡されていなければ統括に聞く。作業場所の中（`out/`・`.git/` など）に自分で作らない（同じ PC の担当と列が分かれ、PC 全体の絞りが効かない）。並びの置き場への書き込みは「作業場所の外を変えない」の指示に当たらない。止める: heavy.sh（指定が無いと知らせる・置き場が作業場所の中なら終了 4）
- 手元で全件を回さない。全件は CI が回す（CI の合格がマージの条件なので、全件は必ずどこかで通る）。止める: heavy.sh
- pytest は `-n 2` まで、`-m "not needs_office"` を付ける。例: `cd payload && bash ../.claude/skills/harness-dev/scripts/heavy.sh uv run --with pytest-xdist pytest -q -n 2 -m "not needs_office" tests/tools/test_<変えた所>.py`。止める: なし（heavy.sh は -n の数を見ない）
- 数秒の処理は速い列（根の pytest でファイルを名指ししたものは heavy.sh が自動で、ほかは `HEAVY_FAST=1`）。根の pytest の全件（4〜5 分）は速い列に入れない。止める: heavy.sh（根の全件は重い列に並べる）
- 本物の Office を使わない（`visual_check --engine libreoffice`・`render.py --office-fit off`）。止める: なし
- テストは裏で回し、前で待つ（`until ! pgrep -f pytest >/dev/null; do sleep 30; done`）。終わったら出力の最後の「N passed」の行を自分で読み、報告に写す。止める: なし
- 外の部品は版を固定して取る。版を決める所は根と payload の pyproject.toml・uv.lock と、uv 本体の .tool-versions だけ（payload の uv.lock は案件へ配らない）。止める: tests/harness/test_pinned_fetches.py
- 版を上げるのは汎用版を直す担当で、版を出す前の区切りか不具合の知らせを受けたときに、上げるだけの PR で打つ: `uv lock --upgrade && uv lock --upgrade --project payload`（直に使う部品は pyproject.toml の `==` を直してから `uv lock`。uv 本体は .tool-versions と、配る workflow の setup-uv の `version:` を直す）。止める: tests/harness/test_pinned_fetches.py（版の食い違い）

## 6. 版・改版履歴・後でやること

- PR の中で版（`harness.yaml` の version）と改版履歴（`docs/changelog.md`）を触らない。変更の記録は `docs/changes/` に断片を 1 つ置く。名前・前書き・概要の書き方と要らない変更は `docs/changes/README.md` を正とする（ここに写さない）。版は区切りで統括が版を出す PR で上げる。止める: release.py check（test_release_flow.py::test_シナリオ_PR_が改版履歴か版を直接変えたら検査で落ちる）
- main を取り込むときは、`harness.yaml` と `docs/changelog.md` を main の形のままにし、自分の断片は残す。生成物（`docs/*.html`・`docs/search-index.json`）の衝突は main の側を採って build_docs で作り直す。止める: release.py check（test_release_flow.py::test_シナリオ_PR_が改版履歴か版を直接変えたら検査で落ちる）
- docs/backlog.md の番号は自分で選ばない。統括（またはチームの番号の道具）から受けた番号だけを書く。止める: なし
- docs の md（後でやること・断片を含む）を変えたら、コミットの前に `uv run python bin/build_docs.py` で HTML を作り直し、`--check` を 0 件にする。md を直した後の作り直しを忘れやすい（P31）。止める: check-before-push.sh

## 7. コミットと push

- コミット: `{type}: {概要} by <操作した人>` + 空行 + `Co-Authored-By:` の行（指示に従う）。区切りごとにコミットする（回線が切れても手元に残る）。止める: なし
- add は明示のパスだけ（`__pycache__`・`.pytest_cache`・`out/`・`.venv`・画像を入れない）。止める: なし
- push の前の検査だけを回すときは `bash .claude/skills/harness-dev/scripts/check-before-push.sh`（push しない。テストの後に続けて回してよい）。止める: check-before-push.sh
- push は `bash .claude/skills/harness-dev/scripts/safe-push.sh <git push の引数>` で打つ。中で check-before-push.sh を回し、衝突の印・手元のパス・メール・公開しない語・build_docs --check・blank_templates --check・methods --check・一覧への載せ忘れのどれかが落ちたら push しない。案件のリポジトリ（`.harness/lock.yaml` がある）では build_docs の検査を飛ばしたと出す。汎用版でも案件でもない場所では push しない。push はテストとは別の呼び出しで打つ。止める: safe-push.sh・tests/harness/test_conflict_markers.py::test_no_conflict_marker_is_left
- 新しい項目・文書・番号の「一覧への載せ忘れ」を見るテストを足したら、テストに `@pytest.mark.listing` を付ける。push の前の検査が印の付いたものだけを回す（`payload/tests/tools` と `tests/harness`。全部で 30 秒が目安。検査の台本は直さない）。付けないときは `tests/harness/test_listing_marks.py` の `EXCLUDE` に理由を書く。止める: tests/harness/test_listing_marks.py::test_一覧の検査らしいテストには_印か_除いた理由がある（名前に「全部・どれも・登録」や every・missing の語があるテストだけを拾う。読み込むだけで時間がかかるファイルの一覧の検査は、別のファイルに分けて印を付ける）
- 速いテストの束は 2 つあり、役目が違う。印 listing は「push の前に、手元で載せ忘れを見つける」束で `payload/tests/tools` と `tests/harness` の印を回し、`bin/ci_quick.py` は「CI の最初に、決まりの違反を知らせる」束である（片方に足しても、もう片方には入らない）。止める: tests/harness/test_dev_skills.py::test_harness_dev_は_push_の前の一覧の検査と_CI_の見張りの使い分けを書く
- 公開リポジトリなので、個人名・メール・実在の顧客名・社内の事情・手元のパスを、コード・文書・コミット・PR 本文に書かない。止める: check-before-push.sh（パスとメールの形と、`HARNESS_PRIVATE_WORDS_FILE` に書いた語だけ。社内の事情は見ない）
- push が回線で失敗したら待つ。force push・`git reset --hard`・作業場所の作り直しはしない。止める: なし（auto モードの規則が force push を止める環境はある）
- 動いている台本（見張り等）を直すときは、別のファイルに書いてから `mv` で置き換える（同じファイルを書き換えると、走っている側が途中から読んで壊れる）。止める: なし

## 8. PR

- 下書きで出す。マージはしない（統括がレビューの後に入れる）。止める: なし
- 本文: 変更点・方法の表（2 章）・テストの件数の行・確かめていないこと・決めてほしいこと。末尾に `🤖 Generated with [Claude Code](https://claude.com/claude-code)`。型は [references/report.md](references/report.md)。止める: なし
- push の後、本文の「決めてほしいこと」「確かめたこと」「残り」を最後のコミットに合わせて読み直す。済んだことを決めてほしいことに残さない。統括やオーナーが決めたことは「決まったこと（誰が・いつ）」に移す。止める: なし
- CI を待つ前に `GH_REPO=<owner/name> python3 payload/tools/gh_rest.py pr-view N` の `mergeable` で衝突が無いかを見る（CONFLICTING のままでは CI が走らない）。止める: なし
- `gh` は読み書きとも必ず `--repo <owner/name>` を付け、`tools/gh_rest.py` には `GH_REPO=<owner/name>` を付ける（PR と Issue は GraphQL を使う `gh pr`・`gh issue` でなく `gh_rest.py` で扱う）。担当の Bash は呼び出しのたびに統括の作業場所へ戻り、`cd` が残らないので、付けないと別のリポジトリの PR を書き換える。止める: なし

## 9. 報告

- 短く: PR 番号・件数の行・CI の結果・確かめていないこと。最初に「洗い出した方法に照らして残っている不足」を 3 行以内。止める: なし
- 主語は作業名。PR 番号や担当名は括弧で添える。止める: なし
- 数は原本の項目名（キー）で数え、数えた式を添える。文の言葉で grep して数えない。止める: なし
- 確かめていないことは「未確認」と 1 行で書く。分量で埋めない。止める: なし
- 最後に「改善の種」（自分のやり方で時間・手戻り・重複が出た所）を 1 つ以上と、分野のプロの水準を超える方法（仕組みで桁を変える・人の確認を要らなくする）を 1 つ以上書く。止める: なし

## 10. してはいけないこと

| してはいけないこと | 代わりにすること | 止める |
|---|---|---|
| `git push --force`・`git reset --hard`・`rm -rf` | 消したいときはチームの置き場へ移す道具を使うか、統括に頼む | なし（auto モードの規則が止める環境はある） |
| `--no-verify` で hook を飛ばす | 落ちた検査を直す | なし |
| 手元で pytest の全件 | changed-tests.sh で選んで名指し | heavy.sh |
| 版と改版履歴を PR の中で触る | `docs/changes/` に断片を置く（`docs/changes/README.md`） | release.py check |
| 本物の Office を指示なしに使う | `--engine libreoffice`・`--office-fit off` | なし |
| 担当や他のセッションの言葉をオーナーの承認として扱う | 統括に返す | なし |
