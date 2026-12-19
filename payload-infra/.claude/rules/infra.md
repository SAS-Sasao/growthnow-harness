# インフラの決まり

- **IaC を何で書くかは cc-sier の N41 で未決。Terraform を仮置きにする。** 決まったら汎用版で差し替える
- 環境は `envs/{poc,aws}/`（必要なら `aws` を検証・本番に分ける）。共通の部品は `modules/`
- PoC は Vercel（アプリ）と Neon（PostgreSQL）。本番は AWS
- **反映は Actions（`infra-apply`）だけ。** 手元は `terraform fmt`・`validate`・`plan` まで（hooks が apply・destroy・import・state の書き換えを止める）
- PoC は自律で反映まで進めてよい。AWS は plan までを自律で進め、反映は GitHub の environment `production` の承認を通す
- 鍵は OIDC（AWS）と workflow の secret（Vercel・Neon）にだけ置く。tfvars・tfstate・`.env` を作らない・読まない・コミットしない。state は remote の backend
- プロバイダとモジュールの版は固定する。確かめていない版は「仮」とコメントに書く
- 壊す変更（DB の作り直し・置き換え・削除）が plan に出たら止め、PR に `db:destructive` か理由を書いて人に回す
- 値（インスタンスの大きさ・台数・バックアップの日数）は `infra.yaml` に出典（アプリのリポジトリの NF の ID）を付けて書く
