---
分類: 足した
版: minor
---
相手とつなげない時期も外部結合を回せるよう、外部 IF の原本（interfaces.yaml）から相手の模擬を作る `tools/partner_mock.py`（`plan`・`write`）を足した。ファイルの相手は SFTP の置き場と見本のファイル、API の相手は WireMock の対応、遅延と切断は Toxiproxy（版は固定。Docker で動く）。`EXTERNAL_IF_MODE=mock` で模擬の相手に回す。外部結合のパターンに回した相手と結果（`ran`）と本物では回さない理由（`mock_only`）を書き、`level_cover.py --counts` と外部結合テスト成績書が「模擬で済んだ」「本物でまだ」の数を出す。模擬で確かめられること・確かめられないことは schemas.md の「相手の模擬」（方法の台帳 MT-TS-16）

- 使う道具（WireMock 3.13.3・Toxiproxy 2.13.0・atmoz/sftp）は版と digest で固定し、ライセンスと最後の更新を手引きの表に持つ。atmoz/sftp は 2024-09 から 2026-12 まで更新が止まっていたので、代わりの候補（SFTPGo・linuxserver/openssh-server）と比べた理由を書いた
- **同期した案件への影響**: 外部結合テストの原本に `ran`・`mock_only` を書いていない案件は、数の表が 0 になるだけで、検査は増えない。`EXTERNAL_IF_MODE=mock` を付けなければ、`tests/external` は今までどおり理由つきで飛ぶ
