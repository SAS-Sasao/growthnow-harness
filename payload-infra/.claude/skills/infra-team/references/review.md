# インフラのレビューの観点と採点の形

観点を 1 つ受け取り、その観点だけで 0.00〜1.00 で採点する。0.85 以上で pass。★は致命（0.5 未満なら composite を 0 にして fail）。

| 観点 | 見ること |
|---|---|
| セキュリティ ★ | 公開の範囲（0.0.0.0/0）・暗号化・IAM の権限の広さ・鍵の置き場所（OIDC と secret だけか）・state の置き場所 |
| コスト | 大きさと台数に出典があるか・常時動く高いものが PoC に無いか・費用の目安 |
| 壊す変更 ★ | plan の destroy・replace（とくに DB・ストレージ）。あれば `destructive: true` |
| 設計との一致 | `infra.yaml` と IaC の値が合うか・アプリの確定した技術スタックと合うか |

```json
{
  "viewpoint": "セキュリティ",
  "verdict": "pass",
  "composite": 0.90,
  "scores": {"セキュリティ": 0.90},
  "destructive": false,
  "findings": [{"severity": "major", "where": "envs/aws/main.tf:12", "what": "…", "fix": "…"}],
  "fix_suggestions": []
}
```
