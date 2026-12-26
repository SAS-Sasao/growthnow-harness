---
name: pj
description: 案件の作業の入口。Q&A で入口（初回・改訂・PoC・続き・壁打ち）・どのチームまで進めるか・環境・実行時間の上限・入力のパスを決め、選ばれた範囲のチームの Skill を順に呼ぶ。「始める」「続きをやる」「回答が来たので反映する」「PoC を作る」「文書を壁打ちで直したい」と言われたときに使う。
argument-hint: "[--mode 初回|改訂|PoC|続き|壁打ち] [--until pm|req|design|build|infra] [--env poc|aws|none] [--deploy local|poc|aws] [--input パス] [--limit 分]"
disable-model-invocation: true
model: opus
---

# 案件の入口（案件リードの「始める」）

`/pj` は案件リードの互換の入口である。`.claude/skills/lead/SKILL.md` を読み、モード「始める」を Q&A つきで行う。

引数: `$ARGUMENTS`（`--mode`・`--until`（pm は PJ 管理まで）・`--env`・`--deploy`・`--input`・`--limit`。揃っていれば聞かない）

- Q&A と実行の記録の形: `.claude/skills/lead/references/qa.md`
- 呼ぶ順と越えてはいけないフェーズゲート: `.claude/skills/lead/references/order.md`
- 実行の記録は `docs/00-project/runs/YYYYMMDD-HHMM-pj.yaml`（`team: pj`）
- 終わりの報告: 実行の記録のパス、呼んだチームと結果、PR の URL、人のフェーズゲートで待っていること、**確かめていないこと**

## 始める前に（必ず）

`.claude/rules/git-start.md` の手順で main の最新を取り込む。`git fetch origin` → 作業中の変更が無ければ main は `git pull --ff-only`。作業のブランチは最新の `origin/main` から切り、作業中のブランチで続けるなら `origin/main` を取り込んでから始める。
