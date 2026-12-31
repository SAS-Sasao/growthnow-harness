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
| secret（environment `poc-plan`） | `VERCEL_API_TOKEN`・`NEON_API_KEY` | infra-plan（poc） |
| secret（environment `poc`） | `VERCEL_API_TOKEN`・`NEON_API_KEY` | infra-apply（poc） |
| vars | `TF_BACKEND_POC`（PoC の state の置き場所の `-backend-config`。未決） | infra-plan・infra-apply（poc） |
| vars | `AWS_ROLE_ARN`（plan 用・読み取り）・`AWS_APPLY_ROLE_ARN`（反映用）・`TF_STATE_BUCKET`・`AWS_REGION` | infra-plan・infra-apply（aws） |
| environment | `poc`（承認なし）・`production`（必須の承認者を入れる） | infra-apply |
| environment | `poc-plan`（PR の plan が鍵を読む） | infra-plan |

鍵や vars が無い環境の plan は validate までで止まり（理由は PR のコメントと実行の要約に出る）、反映の job は動かない。鍵はリポジトリの secret に置かない（どの workflow からも読めるため）。

### AWS の反映の前の、承認の確かめ

`infra-apply` の aws の job は、資格を引き受ける前に `tools/approval_gate.py` が environment `production` の設定を読み、承認する人（Required reviewers）が無ければ反映せずに止まる。設定を読めないときも止まる。アプリのリポジトリの `deploy`（aws）も同じ。

- 変数 `DEPLOY_APPROVAL` に `branch-only` を入れるのは、Required reviewers が使えないプラン（非公開のリポジトリの GitHub Free・Pro・Team）のときだけで、承認する人を設定できる案件では使わない。入れると、`production` の使える枝の指定が `main` の 1 つだけのときに反映し、実行の記録に「承認する人なしで反映する」と毎回出る
- job の `GITHUB_TOKEN`（`actions: read`）で読む。実際の実行では確かめていない

### environment `poc-plan` の用意

反映の environment `poc` は使える枝を `main` にするので、PR で回る plan は別の environment `poc-plan` の鍵を使う。人が GitHub の Settings でする。

1. environment `poc-plan` を作る。使える枝は絞らない（PR の実行が使うため）
2. secret に `VERCEL_API_TOKEN`・`NEON_API_KEY` を置く。反映用（`poc`）とは別の、範囲の狭い鍵にする（下の表）
3. 使えるプランなら、**Required reviewers** を入れる（PR の plan のたびに承認を待つ）。入れないと、このリポジトリに枝を push できる人は、workflow を書き換えてこの鍵を読める。非公開のリポジトリの GitHub Free・Pro・Team では入れられない（[公式の説明](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)）
4. 前にリポジトリの secret に置いた `VERCEL_API_TOKEN`・`NEON_API_KEY` は消す

fork からの PR では、PoC の plan の job は動かない。

| 鍵 | 絞れる範囲 | 確かめていないこと |
|---|---|---|
| Vercel の access token | 1 つのプロジェクトだけ（project-scoped）。出典: https://vercel.com/docs/accounts/access-tokens | 読むだけの token があるか、絞った token で `terraform plan` が通るかは未確認 |
| Neon の API key | 1 つのプロジェクトだけ（Project-scoped。作れるのは組織の Admin。そのプロジェクトの中は変更・削除もできる）。出典: https://neon.com/docs/manage/api-keys | 絞った鍵で `terraform plan` が通るかは未確認。プロジェクトを作る前は、絞る先が無い |

手元の道具（AWS CLI v2・Terraform・Node.js・Vercel CLI・Neon CLI）は `python3 tools/tool_check.py check --env all` で確かめる。足りなければ `plan` で何をどこへ入れるかを見て、承認してから `install --tool … --yes`（sudo なし・利用者の場所・署名を確かめてから）。認証は人が設定する。

## 確かめていないこと

- IaC を何で書くか（cc-sier の N41 で未決。Terraform は仮置き）
- プロバイダの版（`vercel/vercel ~> 3.0`・`kislerdm/neon ~> 0.6`・`hashicorp/aws ~> 6.0`）と terraform 1.9.8。どれも動かしていない
- Neon の Terraform のプロバイダに公式のものがあるか
- PoC の state の置き場所（HCP Terraform・S3・pg の backend のどれにするか）
- workflow（infra-plan・infra-apply）は一度も動かしていない（environment `poc-plan` の扱いも、実際の実行では確かめていない）
- 反映の後にアプリのリポジトリの環境の記録（`docs/00-project/environments.yaml`）を直す PR を `gh` で出す手順は、一度も動かしていない
- Terraform のプロバイダの環境変数の名前（`VERCEL_API_TOKEN`）は公式の文書で確かめていない。Vercel CLI の名前は `VERCEL_TOKEN`（https://vercel.com/docs/cli/global-options）で別のもの
- `tools/tool_check.py install` は手元の仮の HOME（WSL の Ubuntu・x86_64）でだけ試した。AWS CLI の公開鍵の期限は 2027-07-01（切れたら公式の文書の新しい鍵に差し替える）
