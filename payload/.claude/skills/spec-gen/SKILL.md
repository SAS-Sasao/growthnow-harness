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
  営業事務が医療機関の注文を登録する

  背景:
    前提 医療機関「病院 A」は高度管理医療機器の販売の許可を持っている

  @api
  シナリオ: 許可の有効期限が切れた医療機関には高度管理医療機器を受注しない
    前提 「病院 A」の許可の有効期限は昨日で切れている
    もし 営業事務が「病院 A」の高度管理医療機器の受注を登録する
    ならば 受注は登録されない
    かつ 理由は「販売の許可の期限切れ」になる
```

（例は形を示すだけ。この案件の仕様ではない）

- 要件（`FN`・`NF`）ごとに 1 本以上。検査 G3 が数える
- 値は「例」の表か詳細の YAML に置く
- 書いたら `uv run python tools/spec_check.py` の G1〜G4 を 0 件にする
