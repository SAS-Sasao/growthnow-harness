# growthnow-trial-app（AI チームの試し）

GrowthNow の 3 つの AI チーム（要件定義・設計・実装）を、架空の案件「医療機器の卸の販売管理システム（BtoB・フルスクラッチ）」で動かすリポジトリ。
設計の原本は cc-sier の[インプリメント設計「エージェントチームとハーネス」](https://sas-sasao.github.io/cc-sier-organization/erp/implementation/08-agent-teams.html)と「BDD のループ」。

## この案件

- 顧客は**架空メディカル**（架空の医療機器・消耗品の卸。販売先は病院・診療所・調剤薬局）。入力は `samples/rfp/` の架空の RFP
- RFP にある法令・業界の決まり（薬機法・ロットの追跡など）は**架空の顧客の言い分**で、確かめた事実ではない。要件にするときは出典を RFP に置き、正しいかは問合せか確認事項にする
- 案件の型は `project.yaml` の `project_type`（いまは `standard`）
- 用語は `docs/01-requirements/glossary.yaml` の**確定した用語だけ**で書く。無い言葉は自分で定義せず候補にする

## 3 つのチームと触ってよい場所

| チーム | 起動 | 書いてよい場所 |
|---|---|---|
| 要件定義 | `/req-team`（人の手元。PM） | `docs/01-requirements/` |
| 設計 | `/design-team`（人の手元。設計の担当） | `docs/02-design/`・`specs/` |
| 実装 | `/build-loop`（Issue のラベル `loop:run` で Actions。手元でも試せる） | `src/`・`tests/` |

担当ごとの書き込みの範囲は `.claude/hooks/policy.json` が決め、hooks が止める。

## 人の関門

1. **要件の承認** — タグ `req/vN`。打つのは workflow `req-release` だけ。設計チームは承認した版しか読まない
2. **設計の承認（仕様書の凍結）** — タグ `spec/vN`。打つのは workflow `spec-release` だけ。実装は凍結した版しか読まない
3. **受入** — 人が E2E のエビデンスを見て PR を承認する

関門を越えずに次のチームへ進まない。

## やってはいけないこと

- 仕様書（`specs/`）とテストの期待値を実装で直す。検査やテストを弱める・消す・飛ばす
- `db/schema.sql`・`db/migrations/` を手で書く（`tools/gen_ddl.py` が作る）
- タグ `req/*`・`spec/*` を手で打つ。force push
- 顧客名・個人の名前・メールアドレスを要件や仕様に書く（記号か役割で書く）
- 決まっていないことを推測で埋める。**問合せ一覧（`INQ-NNN`）か未決（`Q-NN`）にする**

## 検査

```bash
uv sync                                         # 初回
uv run python tools/spec_check.py               # ID のつながり・用語・タグ・網羅
uv run python tools/spec_check.py --release req # 要件のタグを打てるか
uv run pytest -q                                # テスト
uv run python tools/gen_ddl.py --check          # DDL が YAML と合っているか
uv run python tools/render.py                   # 人が読む形（out/ に HTML・Excel）
```

## 完了の言い方

主張ではなく証拠を書く（実行したコマンドと出力、ファイルの場所）。確かめていないことは「未確認」と書く。

## 詳細

- 書き方の決まり: `.claude/rules/`（対象のパスを触ると読み込まれる）
- YAML の形: `.claude/skills/req-docs/references/schemas.md`・`.claude/skills/design-docs/references/schemas.md`
- 担当（Subagent）: `.claude/agents/`
