---
name: new-project
description: 汎用版から案件のリポジトリ（アプリ、必要ならインフラも）を作る。リポジトリ名・公開範囲などのメタ情報だけを Q&A で聞き、payload を配って lock を書き、トピックとラベルを付ける。「案件のリポジトリを作る」「新しい案件」「/new-project」と言われたときに使う。
argument-hint: "[リポジトリ名]"
disable-model-invocation: true
---

# 案件のリポジトリを作る

汎用版（このリポジトリ）から、案件ごとのリポジトリを作る。作った後の作業は**案件のリポジトリのチーム**で行う。汎用版を後で直したら `/sync-projects` で届ける。

## 始める前に（必ず）

汎用版の手元の中身がそのまま配られる。`git fetch origin` → 作業中の変更が無ければ main を `git pull --ff-only`（ルートの `CLAUDE.md`「作業を始める前に」）。作業中の変更があるか、main でないブランチから配ろうとしているときは、人に確かめる。

## 1. メタ情報だけを聞く

AskUserQuestion で聞く。1 回で 4 問まで。**要件の中身は聞かない**（それは案件のリポジトリの `/pj` が聞く）。引数にリポジトリ名があれば Q1 は飛ばす。

| 組 | 問い | 選択肢（先頭が推す案） |
|---|---|---|
| 1 | Q1 リポジトリ名 | 「{案件}-app」の形の案を 1〜2 個（owner は既定 `SAS-Sasao`）。自由入力も可 |
| 1 | Q2 公開範囲 | 非公開（推す）/ 公開。**公開を選んだら、顧客名・実案件の情報を入れないことを一言添える** |
| 1 | Q3 案件の型 | standard（新規・フルスクラッチ）/ migration（既存システムの置き換え） |
| 1 | Q4 インフラのリポジトリ | 後で作る（推す。PoC までは要らない）/ 同時に作る（`{名前}-infra`） |
| 2 | Q5 文書を Pages に出すか | 出す（公開のリポジトリなら推す）/ 出さない（非公開なら推す）。**非公開のリポジトリでも、Pages のサイトは公開になることがある**（GitHub のプランによる）。顧客の情報を出してよいかを一言確かめる。答えは `--pages on|off` |
| 2 | Q6 案件の名前 | 自由入力（日本語可） |
| 2 | Q7 発注元の呼び方 | 記号（例: 顧客A）を推す。公開なら実名は不可 |
| 2 | Q8 clone 先 | `~/`（推す）/ 自由入力 |

答えを表にして**復唱**してから次へ進む。

## 2. dry-run → 実行

```bash
uv run python bin/new_project.py --payload app --repo {owner}/{name} --visibility {public|private} --pages {on|off} \
  --dest {clone 先} --var PROJECT_NAME={案件の名前} --var CUSTOMER={発注元の呼び方} \
  --var PROJECT_TYPE={standard|migration} --var INFRA_REPO={owner/name-infra か空} --dry-run
```

dry-run の要約（作る場所・配る件数・置き換え）を見せ、よければ `--dry-run` を外して実行する。
インフラも作るなら、続けて `--payload infra --repo {owner}/{name}-infra` で同じことをする。

- **リポジトリを作るのは外部への操作**。Q&A の答えが承認の代わりになるが、公開を選んだときは実行前にもう一度だけ確かめる
- 失敗したら、スクリプトが出した「どの段で止まったか」をそのまま伝える。途中まで作ったリポジトリを消さない（消すかは人が決める）

## 3. 終わったら

次を伝える。

- 作ったリポジトリの URL と置き場所、汎用版の版（`.harness/lock.yaml`）
- 置き換えられなかった `{{KEY}}`（案件の側で書く）
- 次の手順: 案件のリポジトリで `uv sync` → `claude` を起動 → **`/pj` から始める**（入口・範囲・環境・入力・実行時間を Q&A で聞く）
- 実装のループを Actions で回すなら、secret `CLAUDE_CODE_OAUTH_TOKEN` を入れる（`claude setup-token`）
