# {{REPO_NAME}}

{{PROJECT_NAME}} のインフラ（IaC）のリポジトリ。アプリのリポジトリは {{REPO}}。汎用版 [growthnow-harness](https://github.com/SAS-Sasao/growthnow-harness) から作った（版は `.harness/lock.yaml`）。

## 始め方

```bash
claude      # 起動して /infra-team
```

手元でやるのは fmt・validate・plan まで。反映は Actions（`infra-apply`）だけが行う。決まりは `.claude/HARNESS.md` と `.claude/rules/infra.md`。

## Actions に要るもの（名前は仮）

| 種類 | 名前 | 使う workflow |
|---|---|---|
| secret（environment `poc-plan`） | `VERCEL_PLAN_TOKEN`・`NEON_PLAN_API_KEY` | infra-plan（poc） |
| secret（environment `poc`） | `VERCEL_API_TOKEN`・`NEON_API_KEY` | infra-apply（poc） |
| vars | `TF_BACKEND_POC`（PoC の state の置き場所の `-backend-config`。未決） | infra-plan・infra-apply（poc） |
| vars | `AWS_ROLE_ARN`（plan 用・読み取り）・`AWS_APPLY_ROLE_ARN`（反映用）・`TF_STATE_BUCKET`・`AWS_REGION` | infra-plan・infra-apply（aws） |
| environment | `poc`（承認なし）・`production`（必須の承認者を入れる） | infra-apply |
| environment | `poc-plan`（PR の plan が鍵を読む） | infra-plan |

鍵や vars が無い環境の plan は validate までで止まり（理由は PR のコメントと実行の要約に出る）、反映の job は動かない。鍵はリポジトリの secret に置かない（どの workflow からも読めるため）。

### AWS の反映の前の、承認の確かめ

`infra-apply` の aws の job は、資格を引き受ける前に `tools/approval_gate.py` が environment `production` の設定を読み、承認する人（Required reviewers）が無ければ反映せずに止まる。設定を読めないときも止まる。アプリのリポジトリの `deploy`（aws）も同じ。

- `DEPLOY_APPROVAL` に `branch-only` を入れるのは、Required reviewers が使えない非公開のリポジトリの GitHub Pro・Team のときだけで、承認する人を設定できる案件では使わない。environment `production` の変数に置く。入れると、`production` の使える枝の指定が `main` の 1 つだけのときに反映し、実行の記録に「承認する人なしで反映する」と毎回出る。公開のリポジトリでは通らない。非公開の GitHub Free では environment の設定ができないので、プランを上げるまで、本番へ反映できない
- job の `GITHUB_TOKEN`（`actions: read`）で読む。実際の実行では確かめていない

### environment `poc-plan` の用意

PR で回る plan の鍵（`VERCEL_PLAN_TOKEN`・`NEON_PLAN_API_KEY`）の置き方と、前の置き方からの移し方は `.claude/HARNESS.md`「environment `poc-plan` の用意」に書く（人がする）。

## 確かめていないこと

- IaC を何で書くか（cc-sier の N41 で未決。Terraform は仮置き）
- プロバイダの版（`vercel/vercel ~> 3.0`・`kislerdm/neon ~> 0.6`・`hashicorp/aws ~> 6.0`）と terraform 1.9.8。どれも動かしていない
- Neon の Terraform のプロバイダに公式のものがあるか
- PoC の state の置き場所（HCP Terraform・S3・pg の backend のどれにするか）
- workflow（infra-plan・infra-apply）は一度も動かしていない（environment `poc-plan` の扱いも、実際の実行では確かめていない）
- 反映の後にアプリのリポジトリの環境の記録（`docs/00-project/environments.yaml`）を直す PR を `gh` で出す手順は、一度も動かしていない
- Terraform のプロバイダの環境変数の名前（`VERCEL_API_TOKEN`）は公式の文書で確かめていない。Vercel CLI の名前は `VERCEL_TOKEN`（https://vercel.com/docs/cli/global-options）で別のもの
- `tools/tool_check.py install` は手元の仮の HOME（WSL の Ubuntu・x86_64）でだけ試した。AWS CLI の公開鍵の期限は 2027-07-01（切れたら公式の文書の新しい鍵に差し替える）
