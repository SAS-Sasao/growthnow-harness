# ハーネスの共通の決まり（汎用版 growthnow-harness が配る。案件の側で直さない）

このファイルは汎用版の `/sync-projects` で上書きされる。案件に固有のことは `CLAUDE.md` に書く。直したいときは汎用版に PR を出す。

## 始め方

`claude` を起動して **`/pj`**。Q&A で入口（初回・改訂・PoC・続き）・どのチームまで進めるか・環境・実行時間の上限（既定 180 分）・入力のパスを決め、チームの Skill を順に呼ぶ。

## チームと触ってよい場所

| チーム | 起動 | 書いてよい場所 |
|---|---|---|
| 要件定義 | `/req-team`（人の手元。PM） | `docs/01-requirements/`・`docs/00-project/` |
| 設計 | `/design-team`（人の手元。設計の担当） | `docs/02-design/`・`specs/`・`docs/00-project/` |
| 実装 | `/env-setup`（環境）→ `/build-loop`（Issue のラベル `loop:run` で Actions。手元でも試せる） | `src/`・`tests/`・`Dockerfile`・`compose.yaml`・`.devcontainer/` |
| PoC | `/poc` | `poc/` |
| インフラ | インフラのリポジトリの `/infra-team` | インフラのリポジトリ |

担当ごとの書き込みの範囲は `.claude/hooks/policy.json` が決め、hooks が止める。原本の YAML の置き場所と、どの文書の元か（`meta.renders_to`）は `docs/documents.yaml` と各 Skill の YAML の形に従う。

## 人の関門

1. **要件の承認** — タグ `req/vN`。打つのは workflow `req-release` だけ。設計チームは承認した版しか読まない
2. **設計の承認（仕様書の凍結）** — タグ `spec/vN`。打つのは workflow `spec-release` だけ。実装は凍結した版しか読まない
3. **受入** — 人が E2E のエビデンスを見て PR を承認する
4. **本番の反映** — インフラのリポジトリで、環境ごとの承認（GitHub の environment）を通す

関門を越えずに次のチームへ進まない。

## 記録

- **決定の記録**（`docs/00-project/decisions.yaml`、`DC-NNN`）: 決めたこと・日・決めた人の役割・根拠・影響を受ける ID。要件・設計の行は `decided_by` で指す
- **実行の記録**（`docs/00-project/runs/`）: 入口・Q&A の答え・きっかけ・読んだ版・直した ID・結果・PR。Git に残す
- 改訂では `uv run python tools/impact.py` で、変わった ID と影響する範囲を出してから直す

## やってはいけないこと

- 仕様書（`specs/`）とテストの期待値を実装で直す。検査やテストを弱める・消す・飛ばす
- `db/schema.sql`・`db/migrations/` を手で書く（`tools/gen_ddl.py` が作る）
- タグ `req/*`・`spec/*` を手で打つ。force push。main へ直接 push する
- クラウドへの反映・削除を手元で打つ（`terraform apply`・`vercel --prod` など。反映は Actions だけ）
- 発注元名・個人の名前・メールアドレスを要件や仕様に書く（記号か役割で書く）
- 決まっていないことを推測で埋める。**問合せ一覧（`INQ-NNN`）か未決（`Q-NN`）にする**
- 確定していない技術を持ち込む（`.claude/rules/tech-stack.md`）
- 待つために `sleep` で時間を使う。一時のファイル・スクリプトを `/tmp`・`out/`・リポジトリの管理下に置く（**一時のファイルは `.claude/state/tmp/` に置く。Git に入らない**）

## 検査

```bash
uv sync                                         # 初回
uv run python tools/spec_check.py               # ID のつながり・用語・タグ・網羅・置き場所と meta
uv run python tools/spec_check.py --release req # 要件のタグを打てるか
uv run pytest -q                                # テスト
uv run python tools/gen_ddl.py --check          # DDL が YAML と合っているか
uv run python tools/render.py                   # 人が読む形（docs/rendered/ に文書の HTML・Word・Excel。Git で管理する）
uv run python tools/render.py --check           # docs/rendered/ が原本の YAML と合っているか（spec-check の workflow でも見る）
uv run python tools/impact.py --from req/v1     # 改訂で変わった ID と影響する範囲
```

## 終わり方と完了の言い方

- 各チームは最後に、検査 → 人が読む形の生成 → コミット → push → **ドラフトの PR** まで出す。マージと関門のタグは人
- 主張ではなく証拠を書く（実行したコマンドと出力、ファイルの場所）。確かめていないことは「未確認」と書く

## 詳細

- 書き方の決まり: `.claude/rules/`（対象のパスを触ると読み込まれる）
- YAML の形: `.claude/skills/req-docs/references/schemas.md`・`.claude/skills/design-docs/references/schemas.md`
- Q&A と実行の記録の形: `.claude/skills/pj/references/qa.md`
- 担当（Subagent）: `.claude/agents/`
