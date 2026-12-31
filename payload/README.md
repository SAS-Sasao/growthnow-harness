# {{REPO_NAME}}

{{PROJECT_NAME}} のアプリのリポジトリ。汎用版 [growthnow-harness](https://github.com/SAS-Sasao/growthnow-harness) から作った（版は `.harness/lock.yaml`）。

## 始め方

```bash
uv sync                                  # 検査・テストの道具（Python 3.12）
claude plugin install frontend-design@claude-plugins-official --scope project   # 画面の Skill（clone ごとに 1 回）
claude                                   # 起動して /pj
```

Agent Teams で動かすときは、手元だけの設定 `.claude/settings.local.json`（Git に入れない）に書く:

```json
{ "env": { "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS": "1" } }
```

`/pj` が Q&A で、入口（初回・改訂・PoC・続き）・どのチームまで進めるか・環境・実行時間の上限（既定 180 分）・入力のパスを聞き、チームを順に動かす。決まりは `.claude/HARNESS.md`。

## Actions に要るもの

| secret / vars | 使う workflow | 作り方 |
|---|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` | build-loop | 手元で `claude setup-token` |
| `VERCEL_TOKEN`・`VERCEL_ORG_ID`・`VERCEL_PROJECT_ID`・`NEON_API_KEY`・`NEON_PROJECT_ID`（名前は仮） | poc-deploy | Vercel・Neon の管理画面 |

build-loop には、[Claude の GitHub App](https://github.com/apps/claude) も要る。リポジトリの管理者が、このリポジトリに入れる。入れないと Actions の認証で失敗し、ループは回らない（手元で回すなら、secret も App も要らない）。

`VERCEL_TOKEN`・`NEON_API_KEY` は environment（`poc`）の secret に置き、リポジトリの secret と手元に置かない。environment の人の承認の設定は `.claude/HARNESS.md`「脅威の見方」。確かめは `uv run python tools/publish_keys.py`。

## 作業を始める前に

どの作業・どのチームから始める場合も、先に main の最新を取り込む（`.claude/rules/git-start.md`）。手元の main が遅れていると、セッションの始めに知らせが出る。

## 汎用版との関係

`.claude/HARNESS.md`・`.claude/agents/`・`.claude/skills/`・`.claude/hooks/`・`.claude/rules/`・`tools/`・`.github/workflows/` などは汎用版が持ち、`/sync-projects` の PR で更新される。案件の側で直すと、次の同期で衝突として出る。直したいときは汎用版に PR を出す。
