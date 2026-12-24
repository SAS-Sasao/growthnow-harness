# GitHub の GraphQL を使う所の棚卸し（後でやること 353、2026-12-25）

## 1. なぜ

クラウドのセッション（Anthropic の環境）の GitHub の代理は、GraphQL の口への要求を 403 で拒む。GraphQL を使う `gh` のサブコマンド（`gh pr`・`gh issue`）も同じ 403 になる。トークンを自分で渡しても変わらない。REST の `gh api repos/{owner}/{repo}/...` と、REST を使う `gh run`・`gh workflow` は通る。Projects v2 のように GraphQL にしか無い口には届かない。セッションに付けていないリポジトリへの API も 403 になる。

出典: Claude Code の公式の手引き「Cloud environments」の GitHub proxy の節（英語版を curl で取得、81,880 バイト）。原文の要点は次のとおりである。

- "the proxy rejects requests to GitHub's GraphQL endpoint with a 403 ... `gh` subcommands that use GraphQL, such as `gh pr` and `gh issue`, get the same 403"
- "`gh` subcommands that use the REST API, such as `gh workflow list`, work too"
- "An API request for another repository gets a 403"

## 2. 数え方

全ファイルを次の形で grep した（生成した HTML と検索の索引は除く）。数えた日の main は e84c1a5 である。

`\bgh\s+(pr|issue|project|repo\s+(view|edit|list)|search|label\s+list)\b`・`graphql`・`["gh", "pr"` などのリストの形

結果は 109 行・43 ファイル。これに加え、`gh api` の `{owner}/{repo}` の置き換え文字を使う所が 6 か所ある（下の 3.2）。

## 3. 表

### 3.1 置き換える: 道具（Python が呼ぶ）

| ファイル | 行 | 用途 | 置き換え先 |
|---|---|---|---|
| payload/tools/lead_merge.py | 49 | 既定の枝（`gh repo view --json defaultBranchRef`） | `gh_rest.default_branch`（GET repos/{o}/{r} の default_branch） |
| payload/tools/lead_merge.py | 59 | PR の状態（`gh pr view --json`） | `gh_rest.pr_view`（GET pulls/N。同じ名前にそろえて返す） |
| payload/tools/lead_merge.py | 129 | CI の結果（`gh pr checks`） | `gh_rest.pr_checks`（GET commits/{sha}/check-runs と status） |
| payload/tools/lead_merge.py | 166 | マージ（`gh pr merge --match-head-commit`） | `gh_rest.pr_merge`（PUT pulls/N/merge に sha を付ける） |
| payload/tools/lead_merge.py | 189・191 | 閉じる・取り消しの手順（`gh pr close`・`gh pr reopen`） | `gh_rest.pr_close`・`pr_reopen`（PATCH pulls/N の state） |
| payload/tools/lead_brief.py | 387・389 | 開いた PR と Issue の一覧 | `gh_rest.pr_list`・`issue_list` |
| payload/tools/lead_brief.py | 577 | 記録の PR の本文を直す（`gh pr edit --body-file`） | `gh_rest.pr_edit` |
| payload/tools/lead_run.py | 224 | 記録の枝の PR のラベル（`gh pr list --head`） | `gh_rest.pr_list(head=…)` |
| payload/tools/phase_close.py | 126 | PR のマージとレビューの判定（`gh pr view --json state,reviewDecision`） | `gh_rest.pr_view` と `gh_rest.review_decision`（REST に reviewDecision は無い。人ごとの最後のレビューから出す） |
| bin/sync_projects.py | 297 | 同期の PR を出す（`gh pr create -R`） | `gh_rest.pr_create`（GH_REPO で相手のリポジトリを渡す） |
| bin/sync_projects.py | 320 | トピックで案件を探す（`gh repo list --topic`） | GET search/repositories?q=topic:…+user:…。ただしクラウドでは、セッションに付けたリポジトリしか届かない（3.6） |
| bin/sync_projects.py | 368 | 案件を写す（`gh repo clone`） | `git clone https://github.com/{o}/{r}`（付けたリポジトリだけ） |
| bin/new_project.py | 137・139・159 | 案件のリポジトリを作る・写す・トピックを付ける | POST user/repos・`git clone`・PUT repos/{o}/{r}/topics。クラウドでは作れる見込みが無い（未確認。3.6） |

### 3.2 置き換える: `gh api` の `{owner}/{repo}`

`gh` は置き換え文字を git の remote から解く。クラウドの origin は代理の URL なので、解けない見込みがある（未確認）。`gh_rest` は GH_REPO か origin の URL の最後の 2 つで決めて、文字で渡す。

| ファイル | 行 | 用途 |
|---|---|---|
| payload/tools/lead_merge.py | 64・81・114・121 | 変更のファイル・実行の記録・レビュー・コメント |
| payload/tools/lead_brief.py | 203 | PR のコメント |
| payload/tools/lead_authority.py | 209 | 承認者のコメント |
| payload/tools/publish_keys.py | 90 | 公開の設定を読む |

### 3.3 置き換える: Skill・担当の定義・HARNESS の文の例

| ファイル | 行 | 今の例 | 置き換え先 |
|---|---|---|---|
| payload/.claude/skills/req-team・design-team・mig-team・poc・env-setup・build-loop・usage-report・estimate・doc-import・doc-talk の SKILL.md | 各 1〜2 | `gh pr create --draft` | `uv run python tools/gh_rest.py pr-create --draft --title … --body-file …` |
| payload/.claude/skills/lead/references/tick.md | 36 | 記録の PR を出す | 同上（`--head lead/records`） |
| payload-infra/.claude/skills/infra-team/SKILL.md | 66 | `gh pr create --draft` | 同上 |
| payload/.claude/skills/usage-report/SKILL.md | 51 | `gh pr ready` | REST に口が無い。人が画面で「Ready for review」を押す |
| payload/.claude/skills/build-loop/SKILL.md | 72 | `gh issue edit --add-label loop:blocked` | `gh_rest.py issue-labels N --add loop:blocked` と `issue-comment` |
| payload/.claude/skills/status/SKILL.md | 14 | `gh issue list --label` | `gh_rest.py issue-list --label` |
| payload/.claude/skills/lead/SKILL.md | 42 | `gh pr checks` | `gh_rest.py pr-checks` |
| payload/.claude/agents/review-spec・review-security・review-quality.md | 16 | `gh pr diff` | `gh_rest.py pr-diff N` か `git diff origin/main...` |

### 3.4 置き換える: 許可の表

| ファイル | 行 | 今 | 置き換え先 |
|---|---|---|---|
| payload/.claude/settings.json | 15〜26 | `gh issue view`・`gh pr view`・`gh pr diff`・`gh pr create`・`gh pr edit`・`gh issue edit`・`gh issue comment` | `uv run python tools/*` が既にある。`gh pr`・`gh issue` の行は外す（クラウドでは動かない） |
| payload-infra/.claude/settings.json | 21・22 | `gh pr create`・`gh pr view` | 同上 |
| payload/templates/standards/lead-authority.yaml | 250〜253 | `gh pr list`・`gh pr checks`・`gh issue list`・`gh issue create` | `uv run python tools/gh_rest.py` の読む口 |

### 3.5 置き換える: 手引きと根の決まり

| ファイル | 行 | 今 |
|---|---|---|
| CLAUDE.md（根） | 41・43・44・66 | マージの手順（`gh pr checks`・`gh pr merge`）と `--allowedTools` の例 |
| docs/guide-build.md・docs/runbook.md | 90・91・353・354 | `gh issue create --template`・`gh issue edit --add-label loop:run` |
| docs/guide-ops.md | 228・277 | `gh pr ready` と許可の表の説明 |
| docs/guide-start.md | 162・177 | `--allowedTools` の `gh pr create` |
| docs/guide-lead.md | 220 | 測りの記録の文（`gh pr merge` を止めた）。記録なので残す |

### 3.6 置き換えない

| ファイル | 理由 |
|---|---|
| payload/.github/workflows/*.yml・payload-infra/.github/workflows/infra-plan.yml・.github/workflows/nightly.yml | GitHub Actions の中で GITHUB_TOKEN で動き、クラウドの代理を通らない。tests/harness/test_project_ci.py の `gh issue create` の確かめも workflow の中身なので残す |
| payload/.claude/hooks/_project_guards.py の graphql・lead-authority.yaml の `gh\s+pr\s+(merge|ready)` などの守りと、test_lead_hooks・test_local_only・test_publish_keys の止める形の例 | 止めるための形で、呼ぶ所ではない。ただし `gh_rest.py pr-merge`・`pr-close`・GH_REPO で別のリポジトリを指す形は新しい抜け道になるので、守りに足す（4 章） |
| docs/changelog.md | 過去の版の記録 |
| bin/new_project.py のリポジトリの作成 | クラウドのセッションは付けたリポジトリにしか届かない。新しい案件は人の手元か Actions で作る（置き換えは手元で動く形に留める） |
| GitHub Projects v2 を使う所 | 汎用版には無い（grep で 0 件） |

## 4. 置き換えのときに一緒にすること

- 案件リードの守り: `tools/gh_rest.py` の書く口（pr-merge・pr-close・pr-reopen・pr-create の相手のリポジトリを GH_REPO で変える形）を、`gh pr merge`・`gh pr close`・W14 と同じ段で止める。`lead_merge.py` は道具の中から呼ぶので hooks を通らない
- GraphQL を使う呼び方が残っていれば落ちる試験（3.6 の除く所を理由つきで持つ）
- 0.8.0 のマージで場所が変わるファイルがあるので、置き換えは 0.8.0 の後の main を取り込んでから行う

## 4.1 置き換えの結果（0.8.0 の後の main に当てた）

- 道具: lead_merge・lead_brief・lead_run・lead_authority・phase_close・publish_keys・bin/sync_projects・bin/new_project（トピック）を `gh_rest` か `gh api` に置き換えた。`repos/{owner}/{repo}` は 0 件
- 試験の偽物（test_lead_run・test_lead_brief・test_lead_authority・test_publish_keys）は `gh api` だけに答え、`gh pr`・`gh issue` を呼ぶと落ちる形にした
- 守り: 権限の表の W07 に pr-close、W12 に pr-merge、W14 に `GH_REPO=` を足した（直す前に test_lead_hooks の 5 件が落ちることを確かめた）
- 許可の表: settings.json の `gh pr`・`gh issue` の許可を外した（`uv run python tools/*` で通る）。マージと閉じるは ask。基盤の写し（payload-infra）は `payload/tools` を持たないので `tools/gh_rest.py` を写し、同じ中身かを試験で見る
- `gh pr ready` は REST に口が無いので、手順は「人が GitHub の画面で Ready for review を押す」にした
- 見張り: `tests/harness/test_no_graphql.py`（道具・Skill・担当の定義・設定・権限の表・手引き・根の決まりを見る。見ないファイルと行は理由つき）

## 5. 確かめていないこと

- クラウドのセッションで `gh_rest.py` を回したこと。手元で読むだけの口（pr-view・pr-checks・pr-files・pr-list・pr-review-decision・default-branch）を汎用版の PR に当て、`gh pr checks` と同じ 7 件・同じ状態が返ることだけを確かめた
- クラウドの origin の URL の形。代理の http の形（`http://…@127.0.0.1:…/git/{o}/{r}`）を想定して試験に入れた
- `gh label`・`gh repo clone` が REST だけで動くか
- settings.json の `ask` がヘッドレス（`claude -p`）でどう振る舞うか（案件リードの回では守りの hooks が先に止める）
- bin/sync_projects.py の一覧を `user/repos`・`orgs/{owner}/repos` に変えた形を、本物の GitHub で回したこと（試験の偽物だけ）
