---
name: spec-gen
description: AI 用の設計書（Gherkin のシナリオ）の書き方。spec-writer が使う。
---

# Gherkin の書き方

決まりは `.claude/rules/spec-writing.md`。置き場所は `specs/features/{業務}/*.feature`（業務は `project.yaml` の `business`）。

```gherkin
# language: ja
@FN-001
機能: 受注の登録
  営業事務が取引先の注文を登録する

  背景:
    前提 取引先「A 社」の与信の枠は 100 万円で、使っている額は 90 万円である

  @api
  シナリオ: 与信の枠を超える受注は登録しない
    もし 営業事務が「A 社」の 20 万円の受注を登録する
    ならば 受注は登録されない
    かつ 理由は「与信の枠を超える」になる
```

（例は形を示すだけ。この案件の仕様ではない）

- 要件（`FN`・`NF`）ごとに 1 本以上。検査 G3 が数える
- 値は「例」の表か詳細の YAML に置く
- 書いたら `uv run python tools/spec_check.py` の G1〜G4 を 0 件にする

## 改訂のとき（2 回目以降）

1. `uv run python tools/impact.py --from <前の spec/vN>` で、変わった要件・決定表・状態・エラーのコードと、それを指すシナリオを出す
2. 直すのは出てきたシナリオだけ。消すシナリオは消す理由（決定の記録 `DC-NNN`）をタグかコメントに残す
3. 期待値（ならば）を変えるシナリオは、PR の本文に「変える前 → 後」の表を置く。承認は凍結のときに人が行う
