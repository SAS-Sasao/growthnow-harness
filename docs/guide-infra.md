# インフラ（インフラのリポジトリ）

インフラのチーム（`/infra-team`）は、アプリを動かす環境を用意する。アプリのリポジトリの設計を写し、環境を作るコード（IaC）を書き、確かめてから反映する。

**この頁で分かること**: 環境の作り方、道具のそろえ方、人が承認する所。

- 試しの環境（PoC）は、PR をマージすると反映される
- AWS は、GitHub の environment `production` に承認する人を設定しておくと、承認するまで反映されない。設定が無いと、変数を登録した後は、マージしただけで本番の環境が変わり、費用も動く（設定は[environment の表](./guide-start.md#s-GitHub-の-secret-と変数)）
- 反映の後に、アプリのリポジトリへ環境の記録の PR が出る。マージすると、アプリをその環境へ出せる

| 項目 | 内容 |
|---|---|
| 対象 | 汎用版（版は[改版履歴](./changelog.md)） |
| 読む人 | インフラの担当・PM |
| 関連 | [設計チーム](./guide-design.md)・[実装チーム](./guide-build.md)・[ハーネスの設計 8](./harness-design.md) |

## このチームでできること

- アプリのリポジトリのインフラ設計を写して、環境の設計（`infra.yaml`）と IaC を書く
- plan を、セキュリティ・コスト・壊す変更・設計との一致の 4 つの観点でレビューする
- PoC（Vercel + Neon）は反映・疎通まで進め、AWS は承認待ちまで進める
- 反映と疎通の後に、アプリのリポジトリの環境の記録を直す PR を出す
- 足りない道具（AWS CLI・Terraform・Vercel CLI・Neon CLI）を、署名を確かめて承認の後に入れる

## PM が見る要点

| 見る点 | 内容 |
|---|---|
| いつ回すか | デプロイのモード `poc`・`aws` を使う前。アプリのリポジトリにインフラ設計があること |
| 次へ進む条件 | 反映と疎通が通り、環境の記録の PR がマージされる（状態が「反映済」） |
| PM が判断する所 | 環境（PoC・AWS）・壊す変更の扱い・`production` の承認・費用の目安・環境の記録の PR のマージ |

## 担当者の早見表

| やりたいこと | コマンド・操作 | この頁の節 |
|---|---|---|
| 道具を確かめる | `tool_check.py check --env all` | [インフラ（インフラのリポジトリ）](#s-インフラ-インフラのリポジトリ) |
| 足りない道具を入れる | `tool_check.py install --tool aws --yes`（承認の後） | [インフラ（インフラのリポジトリ）](#s-インフラ-インフラのリポジトリ) |
| PoC の環境を作る | `/infra-team --env poc` | [インフラ（インフラのリポジトリ）](#s-インフラ-インフラのリポジトリ) |
| AWS の環境を作る | `/infra-team --env aws` | [インフラ（インフラのリポジトリ）](#s-インフラ-インフラのリポジトリ) |
| secret・変数・承認する人を登録する | GitHub の設定 | [はじめにの「GitHub の secret と変数」](./guide-start.md#s-GitHub-の-secret-と変数) |
| 担当の受け持ちを引く | — | [段と担当](#s-段と担当) |

コマンドはインフラのリポジトリで打つ。

## チームの構成図

アプリの設計を写して IaC を書き、道具と別の AI が確かめてから反映する。人の承認で止まる所は、PoC では PR のマージ、AWS では `production` の承認である。AWS で止まるのは、承認する人を先に設定したときだけである（[environment の表](./guide-start.md#s-GitHub-の-secret-と変数)）。

<p class="fig"><a href="./img/team-infra.svg"><img src="./img/team-infra.svg" alt="インフラのチームが、設計を写して IaC を書き、レビューと承認を通して反映する流れの図" style="width:100%;height:auto"></a></p>

図をクリックすると原寸で開く。

## 入口のコマンド

| 打つ場所 | コマンド | 備考 |
|---|---|---|
| インフラのリポジトリ | `/infra-team` | 最初に道具を確かめ、環境（PoC・AWS）と上限を聞かれる |
| インフラのリポジトリ | `/infra-team --env aws` | AWS の環境を指定する |
| インフラのリポジトリ | `tool_check.py` | 道具の確かめと用意 |

## 段と担当

| 段 | 担当 | すること |
|---|---|---|
| 0 道具の確かめ | リード | `tools/tool_check.py`。足りない道具は、人が承認した物だけ入れる |
| 1 環境の設計 | `infra-architect` | アプリのリポジトリのインフラ設計を写し、`tools/infra_check.py` を通す |
| 2 IaC | `iac-engineer` | `envs/`・`modules/` を書き、`fmt`・`validate` を通す |
| 3 plan とレビュー | workflow `infra-plan`・`infra-reviewer` | plan を PR に出し、4 つの観点で採点する |
| 4 反映 | workflow `infra-apply` | PoC は main に入ると動く。AWS は、`production` に承認する人を設定してあれば、承認の後に動く。設定が無いと、変数がそろっていれば main に入るだけで動く |
| 5 疎通と記録 | `deploy-engineer`・リード | 動いているかを確かめ、アプリのリポジトリの環境の記録を直す PR を出す |

| 担当 | やること |
|---|---|
| `infra-architect` | アプリのリポジトリのインフラ設計（設計チームの原本。DOC-I02・I11・I12）を写して、環境の設計（`infra.yaml`。出典はインフラ設計の行の ID）を書く。値を新しく決めない。人が読む設計書は作らない。PoC は Vercel + Neon、本番は AWS |
| `iac-engineer` | IaC を書く（`envs/`・`modules/`）。Terraform で書く（仮置き。何で書くかは決めていない） |
| `infra-reviewer` | plan の差分を、セキュリティ・コスト・壊す変更・設計との一致の観点で見る（読むだけ） |
| `deploy-engineer` | workflow を書き、反映の結果を確かめる（疎通・ヘルスチェック）。疎通の後に、アプリのリポジトリの環境の記録に書く行を作る |

書いてよい場所・止める操作などの守り（hooks）は、どのチームも同じである（[hooks の一覧](./guide-ops.md#s-hooks-の一覧)）。手元での反映と削除も、hooks が止める。

## 作る成果物

- 人が読むインフラの設計書は、アプリのリポジトリの `deliverables/20-要件定義/`（`DOC-I01` インフラ方針書。要件定義チームが作る）と `deliverables/30-設計/31-基本設計/`（`DOC-I02` インフラ設計書・`DOC-I11` 環境一覧・`DOC-I12` パラメータシート。設計チームが作る）
- インフラのリポジトリに残すのは、IaC・plan のレビュー（PR）・実行と反映と疎通の記録（`docs/runs/`）だけ
- 環境の記録（アプリのリポジトリの `docs/00-project/environments.yaml`）。反映と疎通の後に、インフラのチームが PR で書く

## 手順

### インフラ（インフラのリポジトリ）

<p class="scene" markdown="1">場面: デプロイのモード `poc`・`aws` を使う前。アプリのリポジトリにインフラ設計がある。</p>

<div class="steps" markdown="1">

1. インフラのリポジトリで `claude` を起動し、`/infra-team` を打つ。
2. 足りない道具が出たら、何をどこへ入れるかを確かめて承認する。
3. 環境（PoC は Vercel + Neon / AWS）と上限を答える。
4. PR を読む。下の表の「人がやること」をする。

</div>

```claude インフラのリポジトリ
/infra-team
```

| 環境 | AI が進めるところ | 人がやること |
|---|---|---|
| PoC（Vercel + Neon） | アプリのリポジトリのインフラ設計を写す → IaC → plan → レビュー → 反映 → 疎通の確認 → アプリのリポジトリの環境の記録を直す PR | PR を読んでマージする（両方のリポジトリ） |
| AWS | アプリのリポジトリのインフラ設計を写す → IaC → plan → レビュー → 承認待ちで止める（承認・反映の後に疎通と環境の記録の PR） | 先に、`production` に承認する人を設定する。plan を読んで承認する。環境の記録の PR をマージする |

<div class="auto" markdown="1">

最初に道具を確かめる。承認したものだけ、sudo を使わずに利用者の場所（コマンドは `~/.local/bin`）へ入れる。人がいない実行（ヘッドレス）と Actions では入れずに止まる／版だけを見る。

</div>

<div class="check" markdown="1">

- 環境（PoC・AWS）・壊す変更の扱い・`production` の承認・費用の目安・環境の記録の PR のマージ
- 認証（`aws configure sso`・`vercel login`・`neon login`・トークン）は設定しないので、手元で要るときは人が用意する
- `terraform apply`・`terraform destroy`・`vercel --prod` は、手元では hooks が止める。反映は Actions だけが行う

</div>

<details class="note" markdown="1">
<summary>補足: 端末で打つコマンド（道具の確かめ）</summary>

```bash インフラのリポジトリ
cd ~/{name}-infra
claude
```

```bash インフラのリポジトリ
python3 tools/tool_check.py check --env all            # 足りなければ終了コード 1
python3 tools/tool_check.py plan --env aws             # 何をどこへ入れるか
python3 tools/tool_check.py install --tool aws --yes   # 人が承認した後だけ
```

</details>

## 道具の版と確かめ方

`tools/tool_check.py` が、足りない道具を次の版で入れる。何を・どこから・どう確かめて・どこへ入れるかを見せて承認を求める。

| 道具 | 固定の版・使う環境 | 入れ方と確かめ方 | Actions |
|---|---|---|---|
| AWS CLI v2 | 2.44.0。使う環境は aws | 版つきの zip（`awscli-exe-linux-{x86_64,aarch64}-2.44.0.zip`）の PGP の署名を、汎用版に入れた公開鍵（指紋 `FB5D B77F D5C1 18B8 0511 ADA8 A631 0ACC 4672 475C`。鍵の期限は 2027-07-01）で確かめ、`./aws/install -i ~/.local/aws-cli -b ~/.local/bin` | runner の image に入っている（入れずに版だけ見る） |
| Terraform | 1.9.8（workflow の版と同じ）。使う環境は 両方 | `SHA256SUMS` の PGP の署名（HashiCorp の鍵。指紋 `C874 011F 0AB4 0511 0D02 1055 3436 5D94 72D7 468F`）と checksum を確かめ、`~/.local/share/terraform/1.9.8/` | workflow の setup-terraform が入れる |
| Node.js | 22 以上。使う環境は poc | 入れない（人が nvm などで入れる）。Vercel CLI が 22 以上を求める | 見ない（インフラの workflow では使わない） |
| Vercel CLI（npm の `vercel`）・Neon CLI（npm の `neonctl`。`neon` の名前も入る） | 69.5.1・9.22.2。使う環境は poc | `~/.local/share/infra-tools/npm` に npm で版を固定して入れ、`npm audit signatures`（registry の署名）が通ってから `~/.local/bin` につなぐ | 見ない（インフラの workflow では使わない） |

<details class="note" markdown="1">
<summary>補足: 公式の手順の URL</summary>

- AWS CLI https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html ・ https://docs.aws.amazon.com/cli/latest/userguide/getting-started-version.html
- Terraform の確かめ方 https://developer.hashicorp.com/well-architected-framework/operational-excellence/verify-hashicorp-binary
- Vercel CLI https://vercel.com/docs/cli ・ https://vercel.com/docs/cli/global-options
- Neon CLI https://neon.com/docs/reference/cli-install
- npm の署名の確かめ https://docs.npmjs.com/cli/v11/commands/npm-audit
- runner の image https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2604-Readme.md

</details>

## 見本

見本は、試しの案件（架空の医療機器の卸の販売管理。公開リポジトリ）の成果物である。HTML は[試しの案件のサイト](https://sas-sasao.github.io/growthnow-trial-app/)、ほかは GitHub のファイル画面で開く。

| ID | 名前 | 見本 |
|---|---|---|
| `DOC-I01` | インフラ方針書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/20-%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9/DOC-I01_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E6%96%B9%E9%87%9D%E6%9B%B8/DOC-I01_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E6%96%B9%E9%87%9D%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/20-%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9/DOC-I01_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E6%96%B9%E9%87%9D%E6%9B%B8/DOC-I01_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E6%96%B9%E9%87%9D%E6%9B%B8.pptx) |
| `DOC-I02` | インフラ設計書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-I02_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E8%A8%AD%E8%A8%88%E6%9B%B8/DOC-I02_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E8%A8%AD%E8%A8%88%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-I02_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E8%A8%AD%E8%A8%88%E6%9B%B8/DOC-I02_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E8%A8%AD%E8%A8%88%E6%9B%B8.pptx) |
| `DOC-I11` | 環境一覧 | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-I11_%E7%92%B0%E5%A2%83%E4%B8%80%E8%A6%A7/DOC-I11_%E7%92%B0%E5%A2%83%E4%B8%80%E8%A6%A7.xlsx) |
| `DOC-I12` | パラメータシート | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-I12_%E3%83%91%E3%83%A9%E3%83%A1%E3%83%BC%E3%82%BF%E3%82%B7%E3%83%BC%E3%83%88/DOC-I12_%E3%83%91%E3%83%A9%E3%83%A1%E3%83%BC%E3%82%BF%E3%82%B7%E3%83%BC%E3%83%88.xlsx) |

インフラのリポジトリ（IaC・plan・反映の記録）の見本は無い。

## 確かめていないこと

- Actions の `build-loop`・`poc-deploy`・`infra-plan`・`infra-apply` は一度も動かしていない
- Terraform は手元に無く、`fmt`・`validate` を回していない。プロバイダの版と、Neon の公式プロバイダがあるかも確かめていない
- インフラ方針書・インフラ設計書・環境一覧・パラメータシートを、本物の PowerPoint・Excel で見ること（LibreOffice と Chromium では見た）
- インフラのリポジトリがインフラ設計を写す手順と、環境の記録を直す PR を出す手順は動かしていない
- 道具の用意（`tool_check.py install`）は、手元の仮の HOME（WSL の Ubuntu・x86_64）で 4 つとも入れて署名と版を確かめた。arm64・Mac・本物の HOME では試していない。Actions の `check --ci` は GitHub の上で動かしていない（setup-terraform の wrapper の出力で版を読めるかは未確認）

<details class="history" markdown="1">
<summary>経緯（いつ決めたか）</summary>

- この頁は、旧 実行手順書から分割した（2026-12-21）
- 道具の確かめと用意: 2026-12-20。公式の手順は、同じ日に原文を curl で確かめた
- 人が読むインフラの設計書は作らない（`infra-architect`）: 2026-12-20 オーナー決定

</details>
