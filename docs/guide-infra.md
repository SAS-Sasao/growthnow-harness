# インフラ（インフラのリポジトリ）

<p class="lead">アプリを動かす環境を用意するチームである。アプリの設計を写し、環境を作るコード（IaC）を書き、確かめてから反映する。</p>

- **試しの環境（PoC）**: PR をマージすると反映される。
- **AWS は承認で止める**: GitHub の environment `production` に承認する人を設定しておく。承認するまで、AWS には反映されない。設定が無いと、反映は理由を出して止まる（設定は[environment の表](./guide-start.md#s-GitHub-の-secret-と変数)）。
- **終わりは環境の記録**: 反映の後に、アプリのリポジトリへ環境の記録の PR が出る。マージすると、アプリをその環境へ出せる。

## 場面から探す

| 今の場面 | 打つ物 | 終わると |
|---|---|---|
| [アプリを動かす環境が要る](#s-インフラ-インフラのリポジトリ_1) | `/infra-team` | 環境ができ、環境の記録の PR が出る |
| [足りない道具を入れる](#s-足りない道具を入れる) | `python3 tools/tool_check.py check --env all` | 要る道具が、決まった版でそろう |
| [アプリの設計が変わった](#s-アプリの設計が変わったとき) | `/infra-team --app-version spec/v2` | 変わった所だけが、環境に反映される |

<span id="s-このチームでできること"></span><span id="s-担当者の早見表"></span><span id="s-入口のコマンド"></span>コマンドは、いつもインフラのリポジトリで打つ。

## チームの構成図

アプリの設計を写して IaC を書き、道具と別の AI が確かめてから反映する。PoC は、PR をマージするまで反映されない。AWS は、`production` に承認する人を設定しておく。承認まで反映されず、設定が無いと反映は止まる。

<p class="fig"><a href="./img/team-infra.svg"><img src="./img/team-infra.svg" alt="インフラのチームが、設計を写して IaC を書き、レビューと承認を通して反映する流れの図" style="width:100%;height:auto"></a></p>

図をクリックすると原寸で開く。

## 人が決めること

<span id="s-PM-が見る要点"></span>

| 決めること | いつ | 気をつけること |
|---|---|---|
| どの環境を作るか | 始めるとき | PoC（Vercel と Neon）・AWS・両方から選ぶ |
| 道具を入れてよいか | 足りないと出たとき | 何をどこへ入れるかを見て決める |
| 今ある環境を壊す変更を、進めるか | plan のレビュー | 壊す変更があると、そこで止まる |
| 費用 | plan のレビュー | 目安が PR に出る |
| 本番に反映するか | AWS のとき | 先に、`production` に承認する人を設定する（[environment の表](./guide-start.md#s-GitHub-の-secret-と変数)） |
| 環境の記録をマージするか | 疎通の後 | アプリのリポジトリの PR である |

## 段と担当

| 段 | 担当 | すること | 終わりの条件 |
|---|---|---|---|
| 0 道具の確かめ | リード | 足りない道具を調べる。人が承認した物だけを入れる | 道具と版がそろう |
| 1 環境の設計 | `infra-architect` | アプリのインフラ設計を `infra.yaml` に写す。値を新しく決めない | `infra_check.py` が通る |
| 2 IaC | `iac-engineer` | `envs/`・`modules/` を書く | `fmt`・`validate` が通る |
| 3 plan とレビュー | Actions の `infra-plan`・`infra-reviewer` | plan を PR に出し、採点する | 4 つの観点がどれも 0.85 以上 |
| 4 反映 | Actions の `infra-apply` | PoC は、`main` に入ると動く。AWS は、`production` に承認する人を設定してあれば、承認の後に動く。設定が無いと止まる | 反映が終わる |
| 5 疎通と記録 | `deploy-engineer`・リード | 動いているかを確かめ、環境の記録を直す PR を出す | 疎通が通る |

4 つの観点は、セキュリティ・コスト・壊す変更・設計との一致である。IaC は Terraform で書く。何で書くかは、まだ仮の決めである。

手元では、反映と削除のコマンドを hooks が止める。反映は Actions だけが行う。書いてよい場所と止められる操作は、どのチームも同じである（[hooks の一覧](./guide-ops.md#s-hooks-の一覧)）。

## 手順

### インフラ（インフラのリポジトリ）

<p class="scene" markdown="1">場面: アプリを `poc` か `aws` へ出したい。アプリのリポジトリに、インフラ設計がある。</p>

**1. AWS なら、`production` に承認する人を設定する**

設定する所は[environment の表](./guide-start.md#s-GitHub-の-secret-と変数)にある。変数の登録より先に済ませる。設定が無いと、AWS への反映は理由を出して止まる。

**2. 使う環境の secret と変数を登録する**

PoC でも要る。名前と置く所は[GitHub の secret と変数](./guide-start.md#s-GitHub-の-secret-と変数)の「インフラのリポジトリ」にある。

| 環境 | これが無いと、反映が動かない |
|---|---|
| PoC | 変数 `TF_BACKEND_POC` |
| AWS | 変数 `AWS_APPLY_ROLE_ARN`・`TF_STATE_BUCKET` |

無いまま PR をマージすると、反映は飛ばされる。エラーは出ない。

PoC は、鍵も要る。反映の鍵は environment `poc` に、PR の plan の鍵は environment `poc-plan` に置く。反映の鍵が無いと、反映は理由を出して止まる。plan の鍵が無いと、plan は理由を出して飛ぶ。

`poc-plan` は人が作る。手順はインフラのリポジトリの `.claude/HARNESS.md` の「environment `poc-plan` の用意」にある。前に鍵をリポジトリに置いた案件は、その順で移す。

**3. インフラのリポジトリで `claude` を開き、チームを呼ぶ**

```claude インフラのリポジトリ
/infra-team
```

起きること: 環境・アプリの版・上限の時間を聞かれる。初めから決まっていれば `--env poc` か `--env aws` を付ける。

**4. 足りない道具が出たら、入れてよいかを答える**

入れる所は、自分のホームの下だけである。`sudo` は使わない。

**5. PR の plan とレビューを読む**

**6. 反映する**

| 環境 | 人がすること |
|---|---|
| PoC | PR をマージする。`main` に入ると反映される |
| AWS | PR をマージし、GitHub の Actions の画面で承認する |

**7. 反映が終わったことを、チームに伝える**

```claude インフラのリポジトリ
反映が終わった
```

起きること: 動いているかを確かめ、アプリのリポジトリに環境の記録の PR を出す。

**8. アプリのリポジトリに出た、環境の記録の PR をマージする**

起きること: 記録が「反映済」になり、アプリをその環境へ出せる。

<div class="check" markdown="1">

- 壊す変更と、費用の目安
- AWS なら、`production` に承認する人が設定してあるか

</div>

| 困ったとき | すること |
|---|---|
| アプリのリポジトリに、インフラ設計が無いと出た | 設計チームを先に回す。PoC だけを急ぐなら、要件定義のインフラ方針から作れる |
| インフラのリポジトリが無い | 汎用版のリポジトリで `/new-project` を打ち、作る（[はじめに](./guide-start.md#s-案件のリポジトリを作る-new-project)） |
| マージしたのに、反映が動かない | 2 の表の変数が登録してあるかを見る |
| 反映が理由を出して止まった | 理由を読む。承認する人は environment `production` に、反映の鍵は environment `poc` の secret に置く。そのあと起動し直す |
| PR に「plan を飛ばした」と出た | 書いてある理由を見る。PoC は、`TF_BACKEND_POC` と environment `poc-plan` の鍵を確かめる |
| 環境の記録の PR が出ない | 7 で伝えたかを見る。伝えていれば、疎通が通っていない。`docs/runs/` の記録を読む |
| 手元で認証が要ると出た | `aws configure sso`・`vercel login`・`neon login` は、人が打つ。チームは認証を設定しない |
| 設計に無い値が要ると出た | インフラのリポジトリでは決めない。アプリのリポジトリのインフラ設計を直す |

次へ: アプリを出す。打つ物は[実行手順書](./runbook.md#s-特定の機能を実装して-テストする)にある。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 足りない道具を入れる

<p class="scene" markdown="1">場面: `/infra-team` の前に、道具がそろっているかを確かめたい。</p>

**1. 足りない道具を調べる**

```bash インフラのリポジトリ
python3 tools/tool_check.py check --env all
```

**2. 何をどこへ入れるかを見る**

```bash インフラのリポジトリ
python3 tools/tool_check.py plan --env aws
```

PoC なら `--env poc` にする。

**3. よければ、1 の表の「やること」に出たコマンドを打つ**

AWS CLI の例である。道具ごとに 1 回打つ。

```bash インフラのリポジトリ
python3 tools/tool_check.py install --tool aws --yes
```

起きること: 署名を確かめてから入れる。合わなければ、入れずに止まる。

| 困ったとき | すること |
|---|---|
| Node.js が足りない | 22 以上を、人が nvm などで入れる。この道具は入れない |
| 人がいない実行（`claude -p`）で止まった | 入れずに止まる決まりである。手元で 1〜3 を打つ |

版と確かめ方は[道具の版と確かめ方](#s-道具の版と確かめ方)にある。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### アプリの設計が変わったとき

<p class="scene" markdown="1">場面: アプリの仕様書を、新しい版で凍結した。インフラ設計も変わった。</p>

**1. 新しい版を指定して呼ぶ**

```claude インフラのリポジトリ
/infra-team --app-version spec/v2
```

**2. plan の差分を読み、マージする**

この後は、[環境を作るとき](#s-インフラ-インフラのリポジトリ_1)の 6 から 8 と同じである。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

## 道具の版と確かめ方

`tools/tool_check.py` が、次の版で入れる。

| 道具と版 | 使う環境 | 入れる所 | 確かめ方 |
|---|---|---|---|
| AWS CLI v2（2.44.0） | AWS | `~/.local/aws-cli` | PGP の署名 |
| Terraform（1.9.8） | 両方 | `~/.local/share/terraform/` | PGP の署名と checksum |
| Vercel CLI（69.5.1）・Neon CLI（9.22.2） | PoC | `~/.local/share/infra-tools/npm` | npm の署名（`npm audit signatures`） |
| Node.js（22 以上） | PoC | 人が入れる | 版だけを見る |

コマンドは `~/.local/bin` につながる。Actions では入れずに、版だけを見る。AWS CLI は runner に入っている物を、Terraform は setup-terraform が入れた物を使う。Vercel・Neon の道具は、インフラの Actions では使わない。

<details class="note" markdown="1">
<summary>補足: 署名の鍵の指紋</summary>

| 道具 | 鍵 | 指紋 |
|---|---|---|
| AWS CLI v2 | 汎用版に入れた公開鍵。期限は 2027-07-01 | `FB5D B77F D5C1 18B8 0511 ADA8 A631 0ACC 4672 475C` |
| Terraform | HashiCorp の鍵 | `C874 011F 0AB4 0511 0D02 1055 3436 5D94 72D7 468F` |

AWS CLI は、版つきの zip（`awscli-exe-linux-{x86_64,aarch64}-2.44.0.zip`）を使う。

</details>

<details class="note" markdown="1">
<summary>補足: 公式の手順の URL</summary>

- AWS CLI https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html ・ https://docs.aws.amazon.com/cli/latest/userguide/getting-started-version.html
- Terraform の確かめ方 https://developer.hashicorp.com/well-architected-framework/operational-excellence/verify-hashicorp-binary
- Vercel CLI https://vercel.com/docs/cli ・ https://vercel.com/docs/cli/global-options
- Neon CLI https://neon.com/docs/reference/cli-install
- npm の署名の確かめ https://docs.npmjs.com/cli/v11/commands/npm-audit
- runner の image https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2604-Readme.md

</details>

## 作る成果物

| 作る物 | 置く所 |
|---|---|
| 環境の設計・IaC | インフラのリポジトリの `infra.yaml`・`envs/`・`modules/` |
| plan とレビュー | インフラのリポジトリの PR |
| 実行・反映・疎通の記録 | インフラのリポジトリの `docs/runs/` |
| 環境の記録 | アプリのリポジトリの `docs/00-project/environments.yaml` |

人が読むインフラの設計書は、このチームでは作らない。アプリのリポジトリで、次のチームが作る。

| ID | 名前 | 作るチーム |
|---|---|---|
| `DOC-I01` | インフラ方針書 | [要件定義](./guide-req.md) |
| `DOC-I02`・`DOC-I11`・`DOC-I12` | インフラ設計書・環境一覧・パラメータシート | [設計](./guide-design.md) |

## 見本

試しの案件（架空の医療機器の卸の販売管理。公開リポジトリ）の成果物である。HTML は[試しの案件のサイト](https://sas-sasao.github.io/growthnow-trial-app/)、ほかは GitHub のファイル画面で開く。

| ID | 名前 | 見本 |
|---|---|---|
| `DOC-I01` | インフラ方針書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/20-%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9/DOC-I01_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E6%96%B9%E9%87%9D%E6%9B%B8/DOC-I01_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E6%96%B9%E9%87%9D%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/20-%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9/DOC-I01_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E6%96%B9%E9%87%9D%E6%9B%B8/DOC-I01_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E6%96%B9%E9%87%9D%E6%9B%B8.pptx) |
| `DOC-I02` | インフラ設計書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-I02_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E8%A8%AD%E8%A8%88%E6%9B%B8/DOC-I02_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E8%A8%AD%E8%A8%88%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-I02_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E8%A8%AD%E8%A8%88%E6%9B%B8/DOC-I02_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E8%A8%AD%E8%A8%88%E6%9B%B8.pptx) |
| `DOC-I11` | 環境一覧 | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-I11_%E7%92%B0%E5%A2%83%E4%B8%80%E8%A6%A7/DOC-I11_%E7%92%B0%E5%A2%83%E4%B8%80%E8%A6%A7.xlsx) |
| `DOC-I12` | パラメータシート | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-I12_%E3%83%91%E3%83%A9%E3%83%A1%E3%83%BC%E3%82%BF%E3%82%B7%E3%83%BC%E3%83%88/DOC-I12_%E3%83%91%E3%83%A9%E3%83%A1%E3%83%BC%E3%82%BF%E3%82%B7%E3%83%BC%E3%83%88.xlsx) |

インフラのリポジトリ（IaC・plan・反映の記録）の見本は無い。

## 確かめていないこと

- Actions の `infra-plan`・`infra-apply` と、アプリの側の `build-loop`・`poc-deploy`。一度も動かしていない
- Terraform の `fmt`・`validate`。プロバイダの版と、Neon の公式プロバイダがあるかも確かめていない
- インフラ設計を写す手順と、環境の記録の PR を出す手順
- 道具を入れる手順の、arm64・Mac・ふだん使うホームでの動き。x86_64 の Ubuntu（WSL）の仮のホームでは、4 つとも入った
- Actions の中での版の確かめ（`check --ci`）。setup-terraform が入れた Terraform の版を読めるかも含む
- インフラの文書を、本物の PowerPoint・Excel で見ること

<details class="history" markdown="1">
<summary>経緯</summary>

- 2026-12-21 に、実行手順書から分けた
- 道具の確かめは 2026-12-20 に足した。公式の手順は、同じ日に原文で確かめた
- 人が読む設計書をインフラのリポジトリで作らないことは、2026-12-20 に決めた

</details>
