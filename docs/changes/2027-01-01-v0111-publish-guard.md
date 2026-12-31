---
分類: 変えた
版: minor
---
外に出す workflow の鍵の渡し方と置き場をそろえ、本番への反映は承認する人の設定が無ければ止まるようにした。インフラのリポジトリ・本番へ反映する案件・前に PoC の反映を回した案件は、人の作業が要る。

- PoC の反映（`poc-deploy`）は、Node.js と Vercel CLI・Neon CLI の版を固定し、トークンと接続の文字列を環境変数で渡す。Neon のブランチを作るときに、接続の文字列（パスワード入り）が実行の記録に伏せずに出ていたのを止めた
- インフラの `infra-plan` は、PoC の鍵を environment `poc-plan` の secret `VERCEL_PLAN_TOKEN`・`NEON_PLAN_API_KEY` から読む。job を `plan (poc)` と `plan (aws)` に分けた（検査の名前は変わらない）。fork からの PR では PoC の job は動かない
- インフラの `infra-apply`（poc）は、鍵が空なら理由を出して止まる
- アプリの `deploy`（aws）とインフラの `infra-apply`（aws）は、資格を引き受ける前に environment `production` の設定を読み、承認する人（Required reviewers）が無ければ反映せずに止まる。設定を読めないとき・形が違うときも止まる。自分で承認できる設定と管理者が飛ばせる設定は、実行の記録に注意を出す
- `tools/publish_keys.py` は、デプロイに要る secret と変数の足りない名前を出す（モードが `poc`・`aws` のときか `--target` を付けたとき。組織に置いた物は見ない）。本番の承認は、反映を止める側と同じ判定で見る
- AI の守りは、アプリとインフラの両方で、GitHub の変数と secret の書き込み・承認の設定の変更を止める。読むだけの `curl -f` は止めない
- 毎晩の画面の試験が落ちたら、落ちた画面の写しと、アプリの記録の全部を、実行の artifact `nightly-screen-failure` に 14 日残す（前は記録の末尾だけだった）
- 汎用版の開発で使う push の前の検査（`check-before-push.sh`）は、始めの取り込み（`git fetch`）も、中断と打ち切り（60 秒）の中で回す
- **人がすること（前に PoC の反映 `poc-deploy` を GitHub で回した案件）**: 新しいブランチを作った回の記録に、接続の文字列（パスワード入り）が出ている恐れがある。次の順でする
    1. 該当の実行の記録を消す
    2. Neon で、親のブランチと、そこから作ったブランチの全部で、その役割（role）のパスワードを替える（使い終わった PoC のブランチは消す）。パスワードの替えは、ブランチごとにしか効かない
    3. 使っている PoC は `poc-deploy` を回し直し、同じデータベースを使うほかの所の接続の文字列も替える
- **人がすること（インフラのリポジトリ）**: 次の順でする。手順の本文は `.claude/HARNESS.md`「environment `poc-plan` の用意」
    1. environment `poc` の使える枝を `main` だけにし、反映用の `VERCEL_API_TOKEN`・`NEON_API_KEY` をその secret に置く
    2. environment `poc-plan` を作り、反映用とは別の範囲の狭い鍵を `VERCEL_PLAN_TOKEN`・`NEON_PLAN_API_KEY` の名前で置く
    3. 両方を確かめてから、リポジトリの secret の `VERCEL_API_TOKEN`・`NEON_API_KEY` を消す
- **人がすること（本番へ反映する案件）**: 使うリポジトリ（アプリ・インフラ）の両方で、次の順でする
    1. environment `production` の使える枝（Deployment branches）を `main` だけにする（この版より前の枝やタグからの起動と、前の実行の再実行には、承認の確かめが入っていない）
    2. Required reviewers に承認する人を入れる
    3. 非公開のリポジトリの GitHub Pro・Team で入れられないときだけ、environment `production` の変数 `DEPLOY_APPROVAL` に `branch-only` を入れる（実行の記録に「承認する人なしで反映する」と出る）。公開のリポジトリでは使えない。承認する人を設定できる案件では使わない。非公開の GitHub Free では environment の設定ができないので、プランを上げるまで、本番へ反映できない
- **同期した案件への影響**: PR の CI は変わらない。毎晩の画面の試験が落ちた晩だけ、写しと記録が残る。公開のリポジトリでは、この artifact は GitHub に入った人なら誰でも取れるので、写しと記録に実在の情報を入れない
- **未確認**: 変えた workflow は、実際の GitHub Actions では動かしていない。承認の設定の読み取りは、公式の説明の項目に合わせた応答の見本で試した
