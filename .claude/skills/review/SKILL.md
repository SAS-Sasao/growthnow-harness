---
name: review
description: 観点を分けた AI のレビュー（要件・設計・コード）。レビュアーの担当が使う採点の形。「レビューして」と言われたときにも使う。
---

# 観点を分けたレビュー

人から直接頼まれてレビューするときは、始める前に `.claude/rules/git-start.md` の手順で main の最新を取り込む（担当として呼ばれたときは、ブランチを動かさない）。

観点ごとに別のレビュアーを新しい文脈で呼ぶ（書いた担当には採点させない）。観点と JSON の形は [references/viewpoints.md](references/viewpoints.md)。

判定: 致命の観点のどれかが 0.5 未満なら fail。それ以外は観点の点の平均が 0.85 以上で pass。不合格のときの直しの回数と段は `.claude/HARNESS.md`「レビューの段上げ」。
