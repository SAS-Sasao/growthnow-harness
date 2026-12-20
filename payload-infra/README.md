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
| secret | `VERCEL_API_TOKEN`・`NEON_API_KEY` | infra-plan・infra-apply（poc） |
| vars | `TF_BACKEND_POC`（PoC の state の置き場所の `-backend-config`。未決） | infra-plan・infra-apply（poc） |
| vars | `AWS_ROLE_ARN`（plan 用・読み取り）・`AWS_APPLY_ROLE_ARN`（反映用）・`TF_STATE_BUCKET`・`AWS_REGION` | infra-plan・infra-apply（aws） |
| environment | `poc`（承認なし）・`production`（必須の承認者を入れる） | infra-apply |

vars が無い環境の plan は validate までで止まり、反映の job は動かない。

手元の道具（AWS CLI v2・Terraform・Node.js・Vercel CLI・Neon CLI）は `python3 tools/tool_check.py check --env all` で確かめる。足りなければ `plan` で何をどこへ入れるかを見て、承認してから `install --tool … --yes`（sudo なし・利用者の場所・署名を確かめてから）。認証は人が設定する。

## 確かめていないこと

- IaC を何で書くか（cc-sier の N41 で未決。Terraform は仮置き）
- プロバイダの版（`vercel/vercel ~> 3.0`・`kislerdm/neon ~> 0.6`・`hashicorp/aws ~> 6.0`）と terraform 1.9.8。どれも動かしていない
- Neon の Terraform のプロバイダに公式のものがあるか
- PoC の state の置き場所（HCP Terraform・S3・pg の backend のどれにするか）
- workflow（infra-plan・infra-apply）は一度も動かしていない
- 反映の後にアプリのリポジトリの環境の記録（`docs/00-project/environments.yaml`）を直す PR を `gh` で出す手順は、一度も動かしていない
- Terraform のプロバイダの環境変数の名前（`VERCEL_API_TOKEN`）は公式の文書で確かめていない。Vercel CLI の名前は `VERCEL_TOKEN`（https://vercel.com/docs/cli/global-options）で別のもの
- `tools/tool_check.py install` は手元の仮の HOME（WSL の Ubuntu・x86_64）でだけ試した。AWS CLI の公開鍵の期限は 2027-07-01（切れたら公式の文書の新しい鍵に差し替える）
