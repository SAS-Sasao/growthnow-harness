#!/usr/bin/env python3
"""一度だけ使う道具: 方法の台帳に MT-DS-12（システム化業務フロー。SF1〜SF3）と出典 4 件を足す（backlog 336）。

使い方（origin/main を取り込んで methods.py が枝にある状態で）:
  python3 scripts/add_method_sysflow.py payload/templates/standards/methods.yaml
  uv run --project payload python payload/tools/methods.py sync
  uv run --project payload python payload/tools/methods.py --check
足す ID（SRC-J37・SRC-J38・SRC-A-ds-48・SRC-A-ds-49・個人-80・個人-81・MT-DS-12）が先に使われていたら止まる。
そのときは下の番号を空きに直す。済んだらこのファイルは消す。
"""
import pathlib, sys
p = pathlib.Path(sys.argv[1])
s = p.read_text(encoding='utf-8')
for used in ('id: SRC-J37\n', 'id: SRC-J38\n', 'id: SRC-A-ds-48\n', 'id: SRC-A-ds-49\n', '個人-80\n', '個人-81\n', 'id: MT-DS-12\n'):
    assert used not in s, f'もう使われている: {used.strip()}'

sources = """- id: SRC-J37
  title: 機能要件の合意形成ガイド ver.1.0 システム振舞い編
  publisher: IPA SEC
  edition: '2010'
  url: https://www.ipa.go.jp/archive/files/000004525.pdf
  fetched: 2026-12-24
  copy: 原本
  kind: public-guide
- id: SRC-J38
  title: 機能要件の合意形成ガイド ver.1.0 データモデル編
  publisher: IPA SEC
  edition: '2010'
  url: https://www.ipa.go.jp/archive/files/000004509.pdf
  fetched: 2026-12-24
  copy: 原本
  kind: public-guide
- id: SRC-A-ds-48
  title: システム開発の手戻りを防ぐ「成果物のつながり」完全ガイド｜画面設計・DB・テスト仕様書の整合性管理
  publisher: 個人
  writer: 個人-80
  edition: '2026-02-03'
  url: https://note.com/manabu_ikarashi/n/nf6e1bbf8d12c
  fetched: 2026-12-24
  copy: 著者の頁
  kind: practitioner
  author_kind: 個人
  site: note
- id: SRC-A-ds-49
  title: 要件定義書の成果物を1枚ずつ解説する記事がなかったので、架空のプロジェクトで自分でつくって解説します【システム化要件編・成果物DLあり】
  publisher: 個人
  writer: 個人-81
  edition: '2026-04-30'
  url: https://zenn.dev/h4gi/articles/b4ec38d81e3ef4
  fetched: 2026-12-24
  copy: 著者の頁
  kind: practitioner
  author_kind: 個人
  site: Zenn
"""

method = """- id: MT-DS-12
  domain: DS
  name: システム化業務フローの階層と、操作からテーブルまでの追跡
  kind: 方法
  source:
    ref: SRC-J37
    also:
    - SRC-J38
    read: 分冊2 のコツ 02D201〜02D205・02D207・02D210 の頁（分冊4 は CRUD 図の扱いの所）
    body: 一部
  requires:
  - id: a
    text: 全体の図は業務全体の大きな流れを図 1 枚で表し（詳しい手順は下の階層に分ける）、対象の業務が抜けない（02D202・02D207）
    verified_by:
    - kind: check
      ref: SF1
      sample: tests/tools/test_system_flow.py::test_全体の図の欠けを検査の番号で知らせる
  - id: b
    text: システムに触れる手順から操作・起動と書くテーブルを辿れ、作る・直す・消すの組がどれかの手順に出る（02D210・分冊4 の CRUD 図）
    verified_by:
    - kind: check
      ref: SF2
      sample: tests/tools/test_system_flow.py::test_操作の欠けと食い違いを知らせる
  - id: c
    text: フローの操作・画面・機能・書くテーブルが、画面の詳細・機能の処理の段・CRUD と食い違わない（02D210）
    verified_by:
    - kind: check
      ref: SF3
      sample: tests/tools/test_system_flow.py::test_操作の欠けと食い違いを知らせる
  practice:
    text: 全体の図は大きな流れだけを描き、業務ごとの図で部門の区画・システム化の境界・線の種類（作業とデータ）を分ける。画面とテーブルを別々に作ると後で保存先が決まらない
    source:
    - SRC-J37
    values: []
    articles:
    - ref: SRC-A-ds-48
      says: 画面と DB を別々の担当が並行で作ると、画面の項目にあたる列が無いと後で分かる
      quote: 画面には「会員種別」という項目があるのに、テーブルにはカラムがない
      kind: practice
    - ref: SRC-A-ds-49
      says: DB への書き込みを機能の出力として明示し、CRUD 図へつなぐ
      quote: DB書き込みを出力として明示しておかないと、SR.4のCRUD図を作るときに参照先がなくなります
      kind: practice
  applied_to:
  - kind: agent
    ref: function-designer
  - kind: schema
    ref: system-flows.yaml#items.actions
  - kind: tool
    ref: system_flow.py#operation_problems
  gap: 全体の図は `system_flow.overview_problems`、手順ごとの操作は原本 `system-flows.yaml` と `system_flow.operation_problems`
  plan: 済
  backlog:
  - 336
  reviewed_on: 2026-12-24
"""

# sources は methods: の直前、方法は MT-DS-11 の次の見出し（MT-IM-01）の直前に入れる
assert s.count('\nmethods:\n') == 1 and s.count('\n- id: MT-IM-01\n') == 1
s = s.replace('\nmethods:\n', '\n' + sources + 'methods:\n', 1)
s = s.replace('\n- id: MT-IM-01\n', '\n' + method + '- id: MT-IM-01\n', 1)
p.write_text(s, encoding='utf-8')
