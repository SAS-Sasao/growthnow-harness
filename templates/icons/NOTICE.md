# 技術のアイコンの出典と使用条件

`tools/diagrams.py` がアーキテクチャ全体図などで使う、技術のアイコンの出典である。図は外部の CDN を読まないため、使う SVG をここに置いている。取得日は 2026-12-19。

## AWS（`aws/`・`aws-group/`）

| 項目 | 内容 |
|---|---|
| 出典 | AWS Architecture Icons（<https://aws.amazon.com/architecture/icons/>）の Icon package `Icon-package_07312026`（2026 年 7 月 31 日の版） |
| 取得元 | `https://d1.awsstatic.com/onedam/marketing-channels/website/public/shared/architecture-icon-release/Icon-package_07312026.5846e92413caa21490223536cc97f1269e44fa92.zip` |
| 使ったファイル | `Architecture-Service-Icons_07312026/*/48/Arch_*_48.svg`（43 個）と `Architecture-Group-Icons_07312026` の 6 個。中身は変えていない |
| 使用条件 | 上のページの原文: "We allow customers and partners to use these toolkits and assets to create architecture diagrams." "You can also put icons in materials like whitepapers, presentations, data sheets, and posters." 構成図と、その図を載せた資料での利用に限って使う |
| 確かめていないこと | アイコンの改変（色・形を変える等）の可否の細則と、AWS の商標のガイドライン（<https://aws.amazon.com/trademark-guidelines/>）の原文。ここでは**改変せず、そのままの大きさの比で使う** |

## AWS 以外（`simple/`）

| 項目 | 内容 |
|---|---|
| 出典 | Simple Icons 16.41.0（npm の `simple-icons`。<https://simpleicons.org/>） |
| 取得元 | `https://registry.npmjs.org/simple-icons/-/simple-icons-16.41.0.tgz` |
| 使ったファイル | `icons/{slug}.svg`（25 個）。中身は変えていない。色は図を描くときに `icons.yaml` の `color`（Simple Icons のデータの `hex`）で塗る |
| 使用条件 | パッケージは CC0 1.0。ただし同梱の DISCLAIMER.md は「パッケージが CC0 でも、全部のアイコンが CC0 とは限らない。各アイコンの license の項を見ること」「ブランドの指針（guidelines）があれば読み、それに従うこと」「ブランドから法的な問題を問われても Simple Icons は責任を負わない。利用者が必要な許可を得ること」と書く |
| 確かめていないこと | 各ブランドの指針（`icons.yaml` の `guidelines` の URL）の原文。社外に出す資料で使う前に、使うロゴの指針を確かめる |

## 商標の注意

アイコンは各社の商標・ロゴである。図の中では**その技術を使うことを示すためだけ**に使い、提携・推奨を示すような使い方をしない。色・形を変えない（Simple Icons の単色のアイコンをブランドの色で塗るのは、Simple Icons の使い方のとおり）。

## 足すとき

1. AWS は同じ配布物（新しい版があれば新しい版）から `48` の SVG を写す。AWS 以外は Simple Icons の同じ版から写す
2. `icons.yaml` に名前・別名・ファイル・出典を足す
3. この NOTICE の表の個数と、確かめていないことを直す
