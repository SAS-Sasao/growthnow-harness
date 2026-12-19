---
name: 実装のループ（1 feature）
about: 凍結した仕様の 1 つの feature を実装する。ラベル loop:run を付けると Actions が回す
labels: team:build
---

## 対象

- feature: `specs/features/sales/xxx.feature`
- 仕様の版: `spec/vN`
- 単体テスト仕様: `specs/unit/sales/xxx.yaml`

## 止めて人を呼ぶ条件

`.claude/skills/build-loop/SKILL.md` のとおり（5 周・仕様の誤り・テストを弱めたい・仕様に無い振る舞い）
