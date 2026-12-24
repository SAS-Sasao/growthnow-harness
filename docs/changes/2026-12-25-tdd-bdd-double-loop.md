---
分類: 足した
版: minor
---
build の周に TDD と BDD の二重の輪を入れ、案件の CI で止めるようにした。ヘッドレスで回すときに裏の担当を 10 分で打ち切らせない環境変数も付けた（後でやること 359・362）。

- 二重の輪: 手順（`build-loop` の 2.5 節）・担当の定義・案件の CI の検査（`tools/loop_check.py` の DL1〜DL6。PR で落ちる）・赤の記録の行（`red_check.py --trailer`）・方法の台帳（MT-TS-14・MT-IM-06）（後でやること 359）
- **同期した案件への影響**: 案件は同期の後、build の枝のコミットを 2.5 節の形にする。今の build の枝に掛けると落ちるので、次の周から 2.5 節の形にするか、今の枝の分を `loop_allow` に書くかを決める
- ヘッドレス（`claude -p`）で回すとき、裏の担当を 10 分で打ち切らせない環境変数 `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0` を `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1` と一緒に付けるようにした（案件リードの起動の台本・Actions の build-loop・build-loop と design-team の手順・手順書。後でやること 362）
