---
分類: 直した
版: patch
---
汎用版の CI と試験が取る外の部品の版を固定し、部品の新しい版が公開される途中に当たっても落ちないようにした。

- 版を決める所は、根と payload の pyproject.toml・uv.lock と、uv 本体の版を書く .tool-versions にした。payload の uv.lock は案件へ配らない
- 試験を並べて回す部品（pytest-xdist）を、根と payload の pyproject.toml の開発用の部品に足した
- 版を固定しない取り方（`--with 名前`・`uvx 名前`・版の無い `pip install` や `npx`）が workflow・台本・汎用版の試験に入ると、試験が落ちる
- **同期した案件への影響**: 足さなくても CI は今のまま動く。案件の pyproject.toml と uv.lock は案件が持ち、版は案件が自分で上げる。手引き（運用）の依存の案内に pytest-xdist の行が増えた
- 固定していない物: 案件をこれから作って初めて `uv sync` するときの版、GitHub Actions の版の札（@v4 など）、apt の部品、Node の大きい版、npx で呼ぶ道具の先の部品
- 前に回った試験が残した改版履歴の行が、次の試験の本の目次に出て、試験の組み合わせで落ちることがあった。試験ごとに空から始める形にした
