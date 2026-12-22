# マイグレーションの原本の形

道具のある文書だけを書く。ここに形の無い文書は、まだ道具が無い（`stages.md`）。
値は日本語の業務の漢語にする。**ソースの本文は写さない**。分からないことは `unknown` と書き、問合せの候補に回す。

## 現行資産一覧（DOC-R14）`docs/01-requirements/00-input/legacy-assets.yaml`

`tools/legacy_scan.py --source {パス} --write` が items を作る。作り直しても、人と担当が書いた項目（business・decision・reason・note）と ID は残る。行は消さない（消すときは `status: 削除`）。

```yaml
meta: {title: 現行資産一覧}
items:
  - id: LA-001
    name: ORD001            # 道具（プログラム ID かファイルの名前）
    type: プログラム          # 道具（プログラム・JCL・画面・コピー句・DDL・データ・文書・その他）
    file: cbl/ORD001.cbl     # 道具（一式の中の相対パス。足りない資産は空）
    lines: 33                # 道具
    calls: [ORD002]          # 道具
    called_by: [ORDJ01]      # 道具
    unused: false            # 道具（どこからも呼ばれない）
    missing: false           # 道具（呼ばれているのに一式に無い）
    auto_note: ""            # 道具
    business: 受注登録        # 人と担当（分からなければ unknown）
    decision: 移す            # 人（移す・移さない・未定）
    reason: ""               # 移さない理由
    note: ""
survey:                      # 現行システムの調査（担当が書く）
  - {item: 有識者, content: 受注の処理は客先の担当 1 人が分かる, basis: [聞き取り 2026-12-22], asked: 客先担当A}
data:                        # 現行データの調査
  - {name: ORDERF, kind: ファイル, layout: 受注番号 8・商品 8・数量 5・単価 7（固定長 28）, count: 約 1 万件, encoding: unknown,
     retention: unknown, basis: [LA-004]}
```

根拠（basis）は、資産の ID・聞き取りの日・文書の名前で指す。人は記号か役割で書く。
