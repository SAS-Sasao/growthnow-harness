---
name: 実装のループ
about: 凍結した仕様の業務機能か feature を実装する。ラベル loop:run で作る機能の一覧が出て、loop:ok で始まる
labels: team:build
---

## 実行のモード（/pj の Q&A の代わり。足りないとループは止まって loop:blocked になる）

- 入口: 初回 / 改訂 / 続き
- 上限（分）: 180
- デプロイ先: local（local = ローカルで実施まで / poc = Vercel + Neon の簡易デプロイまで / aws = AWS へのデプロイ。poc・aws はインフラのチームが環境を用意していないと止まる）
- きっかけ（改訂のとき）: 例 `spec/v1 → spec/v2`、`DC-012`

## 対象（業務機能か feature のどちらかを書く。値は「名前: 」の後ろに書く）

- 業務機能: 例 受注・在庫
- 足す機能: 無し
- 外す機能: 無し
- feature: `specs/features/main/xxx.feature`
- 仕様の版: `spec/vN`
- 単体テスト仕様: `specs/unit/main/xxx.yaml`

## 止めて人を呼ぶ条件

`.claude/skills/build-loop/SKILL.md` のとおり（5 周・仕様の誤り・テストを弱めたい・仕様に無い振る舞い・確定していない技術）
