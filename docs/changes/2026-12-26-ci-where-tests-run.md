---
分類: 足した
版: patch
---
案件の CI に、画面のプログラムの型の確かめと組み立て（PR）と、画面を通す試験・道具の試験の全件・原本の検査（毎晩）を足し、待ち時間の長い所を直した。

- 案件の PR: `ci` に `web` の job を足した。`src/web/package.json` があれば `npm ci`・`npm run typecheck`・`npm run build` を回す。必須の検査 `test` に含む
- 案件の毎晩: workflow `nightly` を足した。main で道具の試験の全件・`spec_check`・DDL・`render --check`・`tests/e2e/` を回し、落ちたら Issue を立てる
- `spec_check` の客先の語の検査が、体制の原本を文書ごとに読み直していたのを、変わったときだけ読むようにした。試しの案件の `spec_check --build` は、同じ結果のまま 451 秒から 167 秒になった（手元の写しで 1 回ずつ）
- 汎用版の CI: 根のテストを 1 組目から出して `root` の job に、決まりの見張りを `quick` の job に分けた。組分けの目安の秒（`tools/ci_shard.py`）を実測に直し、大きくずれたら知らせる。回すテストは減らしていない
- **同期した案件への影響**: `src/web/package.json` がある案件は `typecheck` と `build` の台本が要る。`tests/e2e/` がある案件は、アプリを立ち上げる `docker/e2e-up.sh` を置くまで `nightly` が落ちる
