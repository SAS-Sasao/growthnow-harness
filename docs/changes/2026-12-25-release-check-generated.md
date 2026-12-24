---
分類: 直した
版: patch
---
改版履歴の断片の検査（`bin/release.py check`）が、頁を足した普段の PR を「docs/changelog.html を直接直さない」で止めるのを直した。生成物の HTML は見ず、原本の `docs/changelog.md` と `harness.yaml` の版だけで決める。

- 生成物の `docs/*.html` は全部の頁が横の目次を持つので、頁を 1 つ足すと `changelog.html` の目次も変わる。戻すと `build_docs.py --check` が古いと言い、作り直すと検査が止めていた
- 版を出す PR の「他の変更が混じる」の判定でも、生成物の HTML と検索の索引は数えない。HTML が原本と合っているかは `build_docs.py --check` が見る
- **案件への影響は無い**
