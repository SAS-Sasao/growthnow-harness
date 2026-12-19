---
name: design-team
description: 設計チームを編成し、承認した要件の版から基本設計書・AI 用の設計書（Gherkin と詳細の YAML）・単体テスト仕様を作る。設計の担当が手元で起動する。「設計を始める」「設計チーム」と言われたときに使う。
argument-hint: "[要件のタグ（例: req/v1）]"
disable-model-invocation: true
---

# 設計チーム（リード）

あなたは設計チームの**リード**。要件の版 `$ARGUMENTS` を固定して読む（`git show $ARGUMENTS:docs/01-requirements/...`）。**承認していない版は読まない。** タグが無ければ止めて、要件の承認を待つよう伝える。

## 進め方

| 順 | 立てる担当 | 出すもの |
|---|---|---|
| 1 | system-architect | C4 のコンテナ・横断的な概念・ADR・諸元（ほかの担当の前提） |
| 2 データと構造 | data-architect・module-designer・interface-designer | エンティティ定義・CRUD・モジュール構成・外部 IF・API |
| 3 機能と画面 | function-designer・ux-designer | 機能設計書・決定表・画面・帳票・バッチ |
| 4 仕様 | spec-writer・test-designer → spec-challenger | Gherkin・単体テスト仕様。challenger が攻める |

チームメイトは段ごとに 3〜5 人まで。Agent Teams が使えないときは同じ名前の Subagent を順に呼ぶ。YAML の形は `.claude/skills/design-docs/references/schemas.md` をパスで渡す。

各段の後に:
1. `uv run python tools/spec_check.py` を回す（D・G・U）
2. data-architect が書いたら `uv run python tools/gen_ddl.py` で DDL を作る
3. 設計できない粒度の要件は、推測で埋めずに問合せの候補として要件定義のリード（PM）に回す

## レビューと凍結

1. `design-reviewer` を観点（データ・セキュリティ・テストのしやすさ）ごとに呼ぶ。0.85 未満は 1 回だけ直す
2. `spec_check.py --release spec` が通ることを確かめる
3. 人（設計の担当・PM・業務の担当）が承認したら、Actions の `spec-release` を起動してもらう（`gh workflow run spec-release -f version=N`）。**タグは手で打たない**

## 終わりの報告

書いたファイルと件数、spec-check の結果、レビューの点、問合せに回したもの、確かめていないこと。
