---
分類: 変えた
版: minor
---
外に出す workflow の鍵の渡し方と置き場をそろえ、本番への反映は承認する人の設定が無ければ止まるようにした。インフラのリポジトリと本番へ反映する案件は、人の設定が要る。

- PoC の反映（`poc-deploy`）は、Node.js と Vercel CLI・Neon CLI の版を固定し、トークンと接続の文字列を環境変数で渡す。コマンドの引数には値を書かない
- インフラの `infra-plan` は、PoC の鍵を environment `poc-plan` の secret から読む。job を `plan (poc)` と `plan (aws)` に分けた（検査の名前は変わらない）。fork からの PR では PoC の job は動かない
- アプリの `deploy`（aws）とインフラの `infra-apply`（aws）は、資格を引き受ける前に environment `production` の設定を読み、承認する人（Required reviewers）が無ければ反映せずに止まる。設定を読めないときも止まる。job の権限に `actions: read` を足した
- `tools/publish_keys.py` は、モードが `poc`・`aws` のとき（または `--target` を付けたとき）、デプロイに要る secret と変数の足りない名前を出す。値は読まない。組織に置いた secret と変数は見ない
- **人がすること（インフラのリポジトリ）**: environment `poc-plan` を作り、`VERCEL_API_TOKEN`・`NEON_API_KEY` を反映用とは別の範囲の狭い鍵で置く。リポジトリの secret に同じ名前があれば消す。手順と鍵の絞り方はリポジトリの README「environment `poc-plan` の用意」。用意するまで、PoC の plan は理由を出して飛ぶ（検査は赤にならない）
- **人がすること（本番へ反映する案件）**: environment `production` の Required reviewers に承認する人を入れる。非公開のリポジトリの GitHub Free・Pro・Team で入れられないときだけ、使える枝を `main` の 1 つにして、変数 `DEPLOY_APPROVAL` に `branch-only` を入れる（実行の記録に「承認する人なしで反映する」と出る）。承認する人を設定できる案件では、この変数を使わない
- **同期した案件への影響**: デプロイのモードが `local` の案件は、CI の時間と結果が変わらない
- **未確認**: 変えた workflow は、実際の GitHub Actions では動かしていない。承認の設定の読み取りは、公式の説明の項目に合わせた応答の見本で試した
