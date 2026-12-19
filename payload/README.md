# growthnow-trial-app

GrowthNow の AI チーム（要件定義・設計・実装）を、**架空の案件**で動かして具体を確かめるリポジトリ。

- 案件: **医療機器の卸の販売管理システム（BtoB・フルスクラッチ）**。顧客は架空メディカル（架空）
- 入力: [`samples/rfp/medical-sales-rfp.md`](samples/rfp/medical-sales-rfp.md)（架空の RFP。曖昧な言い方・食い違い・抜けをわざと混ぜてある）
- 設計の原本: cc-sier の[インプリメント設計「エージェントチームとハーネス」](https://sas-sasao.github.io/cc-sier-organization/erp/implementation/08-agent-teams.html)・[「BDD のループ」](https://sas-sasao.github.io/cc-sier-organization/erp/implementation/09-bdd-loop.html)

過去の案件のデータの利活用（K9）と AWS は使わない（まだ無いため）。

## 動かし方

```bash
git clone https://github.com/SAS-Sasao/growthnow-trial-app.git
cd growthnow-trial-app
uv sync                         # Python 3.12 と検査・テストの道具
uv run pytest -q                # 検査と hooks のテスト
```

Agent Teams で動かすときは、手元だけの設定 `.claude/settings.local.json`（Git に入れない）に書く:

```json
{ "env": { "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS": "1" } }
```

| 関門まで | 誰が | 起動 |
|---|---|---|
| 要件定義 | PM（手元） | `claude` を起動して `/req-team samples/rfp/medical-sales-rfp.md` |
| 要件の承認 | PM | Actions の `req-release`（タグ `req/vN` はこの workflow だけが打つ） |
| 設計 | 設計の担当（手元） | `/design-team req/v1` |
| 設計の承認（凍結） | PM・業務の担当 | Actions の `spec-release`（タグ `spec/vN`） |
| 実装 | Actions | Issue（ひな形「実装のループ」）にラベル `loop:run`。手元なら `/build-loop <Issue 番号>` |

Agent Teams を使わなくても、Skill は同じ名前の Subagent を順に呼んで動く。

## 中身

| 場所 | 中身 |
|---|---|
| `CLAUDE.md` | 案件・チーム・関門・やってはいけないこと |
| `.claude/agents/` | 担当 27（要件定義 11・設計 9（system-architect は要件定義と兼ねる）・実装 7） |
| `.claude/skills/` | `req-team`・`req-extract`・`req-docs`・`design-team`・`design-docs`・`spec-gen`・`test-plan`・`build-loop`・`review`・`status`・`doc-render` |
| `.claude/rules/` | 対象のパスつきの決まり（要件・設計・Gherkin・テスト・コード・人が読む形・秘密情報） |
| `.claude/hooks/` | H1〜H13 のうち 9 つ（下の表）。書き込みの範囲は `policy.json` |
| `.claude/settings.json` | 権限（force push・関門のタグ・`.env` を止める）と hooks |
| `tools/spec_check.py` | ID のつながり・RFP の行き先・業務要件 ⇔ システム要件・問合せの候補・用語・Gherkin・単体テスト仕様の網羅 |
| `tools/gen_ddl.py` | エンティティ定義の YAML から DDL（`db/schema.sql`） |
| `tools/render.py` | YAML から人が読む形（`out/` に HTML と問合せ一覧の Excel） |
| `.github/workflows/` | `spec-check`（PR）・`ci`・`req-release`・`spec-release`・`build-loop` |
| `.github/CODEOWNERS` | 関門の承認（試しでは全て同じ人） |

### hooks

| # | 契機 | やること |
|---|---|---|
| H1 | SessionStart | 案件の状態（関門のタグ・問合せ・未決）を渡す |
| H2 | UserPromptSubmit | メールアドレス・電話番号らしき入力を警告する |
| H3・H12 | PreToolUse（Edit・Write） | 担当ごとに書いてよい場所に絞る。仕様・確定したテスト・生成物を守る |
| H4 | PreToolUse（Bash） | force push・関門のタグ・`.env`・守るパスへの書き込みを止める |
| H5 | PostToolUse（Edit・Write） | 書いた YAML・Gherkin が読めるか |
| H13 | PostToolUse（MCP） | MCP の出力のメールアドレス・電話番号・対応表の名前を伏せる |
| H6 | Stop | ループ（`GROWTHNOW_LOOP=1`）でだけ、テストと検査が落ちたまま終わらせない |
| H7 | SubagentStop（レビュアー） | 採点が決めた JSON の形か |
| H8 | TaskCompleted | 壊れた YAML・実在しない ID・Gherkin の構文エラーが残るチームメイトのタスクを完了にしない |
| H11 | SessionEnd | 実行の記録（`.claude/run-log/`） |

作っていないもの: H9（TeammateIdle）・H10（PreCompact）、E2E の環境、Word・PowerPoint の様式への流し込み、スキーマの版（`db/migrations/`。道具は GrowthNow の N15 で未決）、インフラのリポジトリ。

## 実装チームを Actions で回すには

1. 手元で `claude setup-token` を実行し、出たトークンをリポジトリの secret `CLAUDE_CODE_OAUTH_TOKEN` に入れる
2. main の保護（ルールセット）で、PR 必須・検査の合格を必須にする（試しのリポジトリではまだ入れていない。1 人だと CODEOWNERS の承認を自分で出せないため）
