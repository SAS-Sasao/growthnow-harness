# インフラのリポジトリの共通の決まり（汎用版 growthnow-harness が配る。案件の側で直さない）

このファイルは汎用版の `/sync-projects` で上書きされる。案件に固有のことは `CLAUDE.md` に書く。

## 始め方

`claude` を起動して **`/infra-team`**。最初に道具（AWS CLI v2・Terraform・Node.js・Vercel CLI・Neon CLI）を `tools/tool_check.py` で確かめ、足りなければ何をどこへ入れるかを見せて承認を取ってから利用者の場所に入れる（sudo なし・版は固定・署名を確かめる。人がいない実行では入れずに止める）。Q&A で環境（PoC は Vercel + Neon / AWS）・実行時間の上限（既定 180 分）・読むアプリの版を決める。

## チーム

| 担当 | 書いてよい場所 | やること |
|---|---|---|
| infra-architect | `infra.yaml` | アプリのリポジトリのインフラ設計（原本）と確定した技術スタックを、環境の設計に写す（値を新しく決めない） |
| iac-engineer | `envs/`・`modules/` | IaC を書く（Terraform を仮置き） |
| infra-reviewer | （読むだけ） | plan の差分をセキュリティ・コスト・壊す変更で見る |
| deploy-engineer | `.github/workflows/`・`docs/runs/` | 反映の workflow を書き、反映の結果と疎通を確かめ、アプリのリポジトリの環境の記録に書く行を作る |

書き込みの範囲は `.claude/hooks/policy.json`。決まりは `.claude/rules/infra.md`。

## アプリのリポジトリとの関係（2026-12-20）

- **インフラの方針と設計の原本はアプリのリポジトリにある**: 要件定義チームのインフラ方針（`docs/01-requirements/04-plan/infra-policy.yaml`。インフラ方針書 DOC-I01）と、設計チームのインフラ設計（`docs/02-design/07-infra/infra-design.yaml`。インフラ設計書 DOC-I02・環境一覧 DOC-I11・パラメータシート DOC-I12）。この repo の `infra.yaml` と IaC は、インフラ設計を写したもの（二重に設計しない）。違う値にしたいときはアプリのリポジトリのインフラ設計を直す PR を出す
- **環境の記録**: 反映と疎通の後、リードがアプリのリポジトリの `docs/00-project/environments.yaml` を直す PR を出す。アプリの実装チームのデプロイのモード（`local`・`poc`・`aws`）のうち `poc`・`aws` は、この記録が「反映済み」になるまでフェーズゲート（アプリの `tools/deploy_gate.py`）で止まり、「先にインフラのリポジトリで `/infra-team --env poc|aws`」と促す

人が読む形のインフラの文書（成果物 ID が `DOC-I…`）は、アプリのリポジトリの `tools/render.py` が `deliverables/60-infra/` に出す。**この repo では人が読む設計書・構成図を作らない**。この repo に残す人が読むものは、plan のレビュー（PR のコメントと本文）と、実行・反映・疎通の記録（`docs/runs/`）だけ。

## フェーズゲート

- **本番の反映**: GitHub の environment `production` の承認（人）。PoC の環境 `poc` は承認なし
- アプリの版: アプリのリポジトリの `spec/vN`（確定した技術スタック）を読む

## やってはいけないこと

- 手元で `terraform apply`・`destroy`・`import`・state の書き換え、`vercel --prod`、Neon の作成・削除、AWS への書き込み（hooks が止める）
- 鍵・tfvars・tfstate・`.env` を作る・読む・コミットする
- force push・main へ直接 push する
- 推測で値を埋める。アプリのリポジトリの問合せ・未決に回す

## 検査

```bash
python3 tools/infra_check.py         # infra.yaml の形・環境のディレクトリ・秘密情報らしき文字列
python3 tools/tool_check.py check --env all   # 道具と固定の版（足りなければ plan → 人の承認 → install --tool … --yes）
terraform -chdir=envs/poc fmt -check && terraform -chdir=envs/poc init -backend=false && terraform -chdir=envs/poc validate
```

## 終わり方

検査 → plan（Actions の `infra-plan` が PR で回す）→ コミット → push → ドラフトの PR。主張ではなく証拠（コマンドと出力）を書く。確かめていないことは「未確認」と書く。
