# インフラのリポジトリの共通の決まり（汎用版 growthnow-harness が配る。案件の側で直さない）

このファイルは汎用版の `/sync-projects` で上書きされる。案件に固有のことは `CLAUDE.md` に書く。

## 始め方

`claude` を起動して **`/infra-team`**。Q&A で環境（PoC は Vercel + Neon / AWS）・実行時間の上限（既定 180 分）・読むアプリの版を決める。

## チーム

| 担当 | 書いてよい場所 | やること |
|---|---|---|
| infra-architect | `infra.yaml`・`docs/` | 確定した技術スタックと非機能要件から環境を設計する |
| iac-engineer | `envs/`・`modules/` | IaC を書く（Terraform を仮置き） |
| infra-reviewer | （読むだけ） | plan の差分をセキュリティ・コスト・壊す変更で見る |
| deploy-engineer | `.github/workflows/`・`docs/runs/` | 反映の workflow を書き、反映の結果と疎通を確かめる |

書き込みの範囲は `.claude/hooks/policy.json`。決まりは `.claude/rules/infra.md`。

この repo の `docs/` は設計の説明の原本。人が読む形のインフラの文書（成果物 ID が `DOC-I…`）は、アプリのリポジトリの `tools/render.py` が `deliverables/60-infra/` に出す（この repo には生成物を置かない）。

## 関門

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
terraform -chdir=envs/poc fmt -check && terraform -chdir=envs/poc init -backend=false && terraform -chdir=envs/poc validate
```

## 終わり方

検査 → plan（Actions の `infra-plan` が PR で回す）→ コミット → push → ドラフトの PR。主張ではなく証拠（コマンドと出力）を書く。確かめていないことは「未確認」と書く。
