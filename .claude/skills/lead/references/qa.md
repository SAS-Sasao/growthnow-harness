# 実行のモードを決める Q&A（全チーム共通）

`/pj`・`/lead 始める` と、チームの Skill（`/req-team`・`/design-team`・`/build-loop`・`/poc`・`/env-setup`）を直接起動したときに使う。
**聞くのはメタ情報だけ**。中身（要件・設計）はここで聞かない。人の手間を増やさないため、1 回の AskUserQuestion で 4 問まで、既定を先頭に置く。

## 1. 先に既定を出す（聞く前に調べる）

| 調べること | コマンド | 既定への使い方 |
|---|---|---|
| 原本の YAML | `ls docs/01-requirements/*/ docs/02-design/*/` | 要件の原本が無ければ Q1 は初回。設計の原本か設計チームの実行の記録（`*-design.yaml`）があれば改訂（要件のタグは任意なので、タグの有無では決めない） |
| 設計の凍結のタグ | `git tag --list 'spec/v*' --sort=-v:refname` | 実装の改訂の起点（要件のタグ `req/v*` は任意。あれば記録に併記するだけ） |
| 前回の実行の記録 | `ls -t docs/00-project/runs/ \| head -1` を読む | `result: 中断` なら Q1 の先頭は「続き」。Q2〜Q4 は前回の答え |
| 新しい問合せの回答 | `docs/01-requirements/shared/inquiries.yaml` の `回答済` で `reflected_to` が空のもの | あれば Q1 の先頭は改訂、きっかけはその INQ |

## 2. 1 回目の AskUserQuestion

| # | header | 問い | 選択肢（先頭が既定。既定には「（推奨）」を付ける） |
|---|---|---|---|
| Q1 | 入口 | どの入口で始めるか | 初回（RFP・入力から全部を作る）/ 改訂（回答・議事録・上流の版の変更を伝える）/ PoC（一部の機能だけ先に作って見せる）/ 続き（前回の中断から）/ 壁打ち（成果物を見ながら人と話して直す。`/doc-talk`） |
| Q2 | 範囲 | どのチームまで進めるか | PJ 管理まで（PJ 開始前の取り決め・PJ 計画書と運営ガイドライン・WBS と見積の初版。`/pm-team`）/ 要件定義まで / 設計まで / 実装まで / インフラ（環境・デプロイ）まで |
| Q3 | 環境 | 環境をどこに作るか（Q2 がインフラまで、または Q1 が PoC のときだけ聞く） | PoC は Vercel + Neon / AWS まで作る（反映は人の承認）/ 環境は作らない |
| Q4 | 上限 | 実行時間の上限 | 180 分（既定）/ 90 分 / 360 分 |

**Q1 の選択肢は 5 つあり、一度に出せるのは 4 つまで**: 既定の調べで当てはまらないものを 1 つ外して出す（前回の中断が無ければ「続き」、設計の原本も設計チームの実行の記録も無ければ「改訂」、`deliverables/` が空なら「壁打ち」を外す）。外したものも「その他」に書けば選べると一言添える

Q3 を聞かないときは 3 問で出す。

## 3. 2 回目の AskUserQuestion（入力。要るときだけ）

| # | header | 問い | 選択肢 |
|---|---|---|---|
| Q5 | 入力 | 入力はどこにあるか | 前回と同じ（パスを並べて見せる）/ パスを指定する（Other で入力してもらう） |
| Q6 | デプロイ | 実装チームがどこまで出すか（Q2 が「実装まで」か「インフラまで」のときだけ聞く） | ローカルで実施まで（推奨。既定 `local`）/ Vercel + Neon の簡易デプロイまで（`poc`）/ AWS へのデプロイ（`aws`） |

- Q6 の既定は `project.yaml` の `run.deploy`（無ければ `local`）。`poc`・`aws` を選んだら、答えを復唱する前に `uv run python tools/deploy_gate.py check --target <答え>` を回す。**止まったら（終了コード 1）その答えでは進めない**: 出力の足りないものと「先にインフラのリポジトリで `/infra-team --env <poc|aws>` を回して環境を構築する」を見せ、`local` に選び直すか、ここで終えるかを聞く

- 改訂なら「どの問合せの回答か・どの議事録か」もここで聞く（前回の記録と inquiries.yaml から候補を選択肢にする）
- 初回で入力が無いときは止める（推測で RFP を作らない）

## 4. 引数で受け取るとき（人がいないとき・2 回目以降の省略）

`/pj --mode 初回|改訂|PoC|続き --until pm|req|design|build|infra --env poc|aws|none --deploy local|poc|aws --input <パス>[,<パス>] --limit <分>`

- 引数が揃っていれば聞かない
- Actions など人がいないとき（`GROWTHNOW_LOOP=1`、または AskUserQuestion が使えない）に足りない項目があれば、**推測で埋めずに止める**。Issue があれば `loop:blocked` を付け、足りない項目を書く

## 5. 答えを残す

`docs/00-project/runs/YYYYMMDD-HHMM-{チーム}.yaml` に書く（Git に残す。手元だけの `.claude/run-log/` とは別）。

```yaml
run_id: 20261219-1830-req
started: "2026-12-19T18:30:00+09:00"
team: req                         # pj | lead | pm | req | design | build | poc | env | infra
answers:
  mode: 初回                       # 初回 | 改訂 | PoC | 続き
  until: req                      # pm | req | design | build | infra
  env: none                       # poc | aws | none（インフラのチームの環境）
  deploy: local                   # local | poc | aws（実装チームのデプロイのモード。既定 local。tools/deploy_gate.py が止める）
  inputs: [samples/rfp/xxx.md]
  limit_minutes: 180
trigger: 初回                      # 初回 / INQ-012 の回答 / 要件の直し（前回の設計が読んだ版から）/ 前回 20261219-1500-req の続き
read_versions: {req: null, req_tag: null, spec: null}   # req: 設計チームが読んだ要件のコミットの SHA（引用符で囲む。spec_check --ready design が出す）。req_tag: HEAD に要件のタグがあれば
ready: null                       # 設計チームの入口の確かめ。{result: そろっている | 足りない, lacking: [足りないもの], proceed: null}
                                  # 足りないまま進めたとき proceed: {by: オーナー, said: 足りないまま進めて, at: "2026-12-21T09:00:00+09:00"}
stages: []                        # 段ごとに {stage, ended, spec_check, review}
changed_ids: []                   # 改訂のとき。tools/impact.py の結果
decisions: []                     # この実行で起こした DC
result: 実行中                     # 実行中 | 完了 | 中断（上限） | 止めた（人を呼ぶ）
pr: null
notes: []
```

## 6. 上限の守り方

- 起動したら `date` で開始の時刻を残す。**段の終わりごとに経過を確かめる**
- 残りが 20 分を切ったら、次の段に入らない。そこまでを検査 → 生成 → コミット → push → ドラフトの PR にし、記録を `result: 中断（上限）` にして終える。次は Q1 の「続き」で再開する
- 段の途中で切られないように、段は小さく分ける。待つときに `sleep` で時間を使わない（Subagent は完了を待って結果を受け取る）
