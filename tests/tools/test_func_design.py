"""機能仕様・バックエンドの処理・異常とデータの保護・画面の入出力（オーナー指摘 2026-12-21「設計チームを回す前」）。

- 業務ごとの基本設計書（DOC-D03）に、業務（受注機能・商品マスタ機能など）を言葉で説明する「機能仕様」と、
  機能ごとの「バックエンドの処理」（検査 → 業務ルール → 計算 → 更新 → 外部 IF → 返す・トランザクションの範囲・保護の方式）が出る
- 機能詳細設計書（DOC-D21）に、段ごとの条件・キー・失敗したときの「バックエンドの処理」が出る（基本設計との分担）
- 方式設計書（DOC-D01）の 6 章に、異常とデータの保護（楽観ロックか悲観ロックか・基準）が出る
- 画面詳細設計書（DOC-D23）に検索条件と一覧（列・並び順・件数）、動きに呼ぶ API・機能が出る
- spec_check の D16（保護）・D17（画面の入出力。検索条件が番号 1 つだけ・日付の範囲が無い）・D18（機能仕様とバックエンドの処理）・D5（IF の項目は必須）
"""
import doc_map
import re

import pytest

import func_design as FD
import render
import spec_check
from openpyxl import load_workbook
from test_design_books import _biz_files
from test_render import make

ARCH = """
    meta: {title: 方式, renders_to: [{doc: DOC-D01, part: "1"}]}
    containers: [{name: api, tech: FastAPI, responsibility: 受注の API}]
    crosscutting: [{topic: 認証, decision: ID とパスワード}]
    data_protection:
      - {id: DP-01, topic: トランザクションの境界, decision: 画面からの 1 回の登録・更新を 1 つのトランザクションにする。外部 IF はコミットの後}
      - {id: DP-02, topic: 排他, method: 楽観ロック, when: 人が画面で読んでから更新するまで間がある更新, decision: 版の列を更新の条件に入れ、0 件なら読み直させる, applies: [受注の変更, マスタの保守]}
      - {id: DP-03, topic: 排他, method: 悲観ロック, when: 残りを減らす・番号を取る短い処理, decision: 行を先に取る。取る順は主キーの昇順, applies: [与信の残り]}
      - {id: DP-04, topic: 途中で止まったとき, decision: トランザクションの中はロールバック。コミットの後の外部 IF は同じキーで再送}
      - {id: DP-05, topic: バッチの再開, decision: 100 件ごとにコミットし、送った印の無いものから再開する}
      - {id: DP-06, topic: 二重登録の防止, decision: 送信ごとの受付の番号を 1 回だけ使う}
"""

SPECS = """
    meta: {title: 機能仕様, renders_to: [{doc: DOC-D03, part: "1"}]}
    items:
      - business: 受注
        purpose: 医療機関からの注文を受注として登録し、与信の範囲で確定する
        users: 営業事務が電話・FAX の注文を受けたときに登録する
        flow: [注文を受ける, 医療機関と数量を入れる, 与信の残りと比べる, 確定か保留にする]
        data: 受注を作り、医療機関を読む
        rules: [与信の残りを超えたら保留（与信確認）]
        relations: [出荷: 確定した受注を出荷指示に載せる]
        exceptions: [与信を超える → 保留にして承認へ回す, 同時に同じ受注を直した → 後の人に読み直させる]
"""
for biz in ("マスタ管理", "医療機関マスタ", "共通"):
    SPECS += f"""      - {{business: {biz}, purpose: {biz}の目的, users: 担当, flow: [開く, 直す], data: 医療機関, rules: [無し], relations: [受注], exceptions: [無し]}}
"""

BACKEND = """
            backend:
              steps:
                - {kind: 検査, what: 数量が 1〜9999 で、医療機関がマスタにあるか確かめる, detail: 医療機関コードで医療機関を読む。無ければ NO_MASTER}
                - {kind: 業務ルール, what: 与信の残りと比べる, rule: RL-01}
                - {kind: 計算, what: 金額を単価 × 数量で出す}
                - {kind: 更新, what: 受注を作る, entity: 受注, op: C, protection: DP-02, detail: 受注番号は採番の表から取る, on_error: ロールバックして DB_ERROR を返す}
                - {kind: 外部 IF, what: 確定した受注を出荷指示に載せる（コミットの後）, interface: IF-01}
                - {kind: 返す, what: 受注番号と状態を返す}
              transaction: 受注の作成を 1 つのトランザクションにする。外部 IF はコミットの後
              protection: [DP-01, DP-02, DP-06]
"""

SIMPLE_BACKEND = "backend: {steps: [{kind: 検査, what: 入力を確かめる}, {kind: 返す, what: 結果を返す}]}"


def _files(full: bool = True):
    files = _biz_files()
    fr = files["docs/01-requirements/03-system/functional-requirements.yaml"]
    fr = fr.replace("          - {id: SC-05, name: マスタ一覧, type: マスタの保守, bp: [BP-07]}\n",
                    "          - {id: SC-05, name: マスタ一覧, type: マスタの保守, bp: [BP-07]}\n"
                    "          - {id: SC-06, name: 受注検索, type: 検索と一覧, functions: [FN-001], bp: [BP-01]}\n")
    files["docs/01-requirements/03-system/functional-requirements.yaml"] = fr
    files["docs/02-design/02-screens/screens.yaml"] = files["docs/02-design/02-screens/screens.yaml"].rstrip() + \
        "\n          - {id: SC-06, name: 受注検索, fn: [FN-001], next: [SC-03]}\n"
    files["specs/design/main/entities/EN-001.yaml"] = files["specs/design/main/entities/EN-001.yaml"].replace(
        "          - {name: 状態, column: status,",
        "          - {name: 受注日, column: order_date, type: date, required: true}\n"
        "          - {name: 状態, column: status,")
    if not full:
        return files
    # 段 4 の「受注番号は採番の表から取る」に合わせ、番号の採り方と採番の表を置く（D18。汎用版 0.4.3）
    files["specs/design/main/entities/EN-001.yaml"] = files["specs/design/main/entities/EN-001.yaml"].replace(
        "{name: 受注番号, column: order_no, type: string(20), pk: true}",
        "{name: 受注番号, column: order_no, type: string(20), pk: true, numbering: {way: 採番の表, table: EN-003, format: 20 桁の連番（前ゼロ）}}")
    files["specs/design/main/entities/EN-003.yaml"] = """
        id: EN-003
        name: 採番
        table: number_counters
        attributes:
          - {name: 番号の種類, column: counter_kind, type: string(64), pk: true}
          - {name: 次の値, column: next_value, type: bigint, required: true}
    """
    files["docs/02-design/00-architecture/architecture.yaml"] = ARCH
    files["docs/02-design/01-functions/function-specs.yaml"] = SPECS
    fn = files["docs/02-design/01-functions/functions.yaml"]
    fn = fn.replace("            errors: [{code: CREDIT_OVER", BACKEND.lstrip("\n") + "            errors: [{code: CREDIT_OVER")
    fn = fn.replace("batches: [BT-01]}", f"batches: [BT-01], {SIMPLE_BACKEND}}}")
    fn = fn.replace("screens: [SC-04]}", f"screens: [SC-04], {SIMPLE_BACKEND}}}")
    files["docs/02-design/01-functions/functions.yaml"] = fn
    files["specs/design/main/screens/SC-03.yaml"] = files["specs/design/main/screens/SC-03.yaml"].replace(
        "message: MSG-01}", "message: MSG-01, api: API-001}")
    files["specs/design/main/screens/SC-06.yaml"] = """
        id: SC-06
        purpose: 営業事務が受注を条件で探し、照会へ進む
        search:
          - {name: 受注日, kind: 範囲, maps_to: 受注.受注日, default: 今月の 1 日〜今日}
          - {name: 受注番号, kind: 一致, maps_to: 受注.受注番号}
          - {name: 医療機関, kind: 部分一致, maps_to: 受注.医療機関}
          - {name: 状態, kind: 複数選択, maps_to: 受注.状態}
        list:
          columns: [受注番号, 受注日, 医療機関, 状態]
          sort: [{by: 受注日, order: 降順}, 受注番号の大きい順]
          page: {size: 50, max: 1000}
        fields:
          - {name: 受注番号, io: 表示, maps_to: 受注.受注番号, type: string(20)}
        events:
          - {trigger: 検索のボタン, action: 条件で受注を探す, api: API-001}
    """
    files["specs/design/main/screens/SC-05.yaml"] = """
        id: SC-05
        search:
          - {name: 登録日, kind: 範囲}
          - {name: 医療機関, kind: 部分一致}
        list: {columns: [医療機関], sort: [医療機関の名前の順], page: {size: 50, max: 500}}
        fields: [{name: 医療機関, type: string(10)}]
        events: [{trigger: 選ぶ, action: 開く, next: SC-04}]
    """
    return files


def _d(root, release=None, codes=("D5", "D16", "D17", "D18")):
    rep = spec_check.run(root, release, False)
    return [(i["level"], i["code"], i["msg"]) for i in rep.items if i["code"] in codes]


def test_そろった原本なら_D16_D17_D18_は出ない(tmp_path):
    root = make(tmp_path, _files())
    assert _d(root, codes=("D16", "D17", "D18")) == []
    assert [x for x in _d(root, "spec", codes=("D16", "D17", "D18")) if x[0] == "error"] == []


def test_業務ごとの基本設計書に機能仕様とバックエンドの処理と画面の入出力が出る(tmp_path):
    # 期待の根拠: references/schemas.md の節「機能仕様とバックエンドの処理」（言葉のシート 1-1 の後に図と表を 1 枚ずつ。表 1 は flow を行で書いたときだけ）
    root = make(tmp_path, _files())
    out = root / "deliverables"
    render.render(root, out, office_fit="off")
    wb = load_workbook(out / "30-設計/31-基本設計/DOC-D03_基本設計書/BP-01_受注.xlsx")
    names = [n for n in wb.sheetnames if re.match(r"\d+(-\d+)?\.", n)]   # 章を分けた枝番（1-1）も拾う
    # 機能仕様は言葉のシートの後に、図と表を 1 つ 1 枚で置く（表ごとに列の見出しを続きの頁に出すため）
    # この見本の処理の流れは文字だけなので、表 1（flow を行で書いたときだけ出る）のシートは無い
    assert names[:4] == ["1-1.機能仕様", "1-2.図 1 処理の流れ", "1-3.表 2 状態が移るデータ", "1-4.表 3 画面と機能とデータ"]
    assert "4.バックエンドの処理" in names
    spec = [str(c.value) for n in names if n.startswith("1-") for row in wb[n].iter_rows() for c in row if c.value]
    for label, _ in ((n, k) for k, n in FD.SPEC_ITEMS):
        assert label in spec
    for k, step in enumerate(("注文を受ける", "医療機関と数量を入れる", "与信の残りと比べる", "確定か保留にする"), 1):   # 処理の流れは 1 手順 1 行。ID は番号の列
        assert spec[spec.index(f"F{k}") + 1] == step
    # 言葉を主に、図と表で補う（オーナー「機能仕様は言葉と必要なら絵や票でも説明ね」）。図の箱・表の行は文と同じ ID
    ws = wb["1-2.図 1 処理の流れ"]
    # 図 1 処理の流れ。日本語の字体が無い環境（CI）では画像を作らない決め（0.4.1 の fix041）なので 0 枚
    assert len(ws._images) == (1 if doc_map._font_file("BIZ UDPGothic") else 0)
    assert any(v.startswith("図 1") for v in spec) and any(v.startswith("表 2") for v in spec) and any(v.startswith("表 3") for v in spec)
    assert "登録 → 確定" in spec                                              # 表 2 状態が移るデータ（エンティティの states）
    assert any(v.startswith("機能: 受注登録") and "受注（作る）" in v for v in spec)   # 表 3 画面と機能とデータ
    assert any(str(c.value).startswith("表は次のシート「1-3. 表 2 状態が移るデータ」") for row in ws.iter_rows() for c in row)
    for n in names[:4]:
        assert wb[n].print_title_rows or n == "1-2.図 1 処理の流れ", n
    be = [str(c.value) for row in wb["4.バックエンドの処理"].iter_rows() for c in row if c.value]
    assert [v for v in be if re.match(r"\d\. ", v) and "バックエンド" not in v] == ["1. 検査", "2. 業務ルール", "3. 計算", "4. 更新", "5. 外部 IF", "6. 返す"]
    assert any("受注（作る）" in v for v in be) and any("排他・楽観ロック" in v for v in be)
    assert not any("NO_MASTER" in v or "採番の表" in v for v in be)   # 段ごとの条件・キーは機能詳細設計書
    sc = [str(c.value) for row in wb[next(n for n in names if n.endswith("画面"))].iter_rows() for c in row if c.value]
    assert "受注日（範囲）・受注番号（一致）・医療機関（部分一致）・状態（複数選択）" in sc
    assert "受注日の降順、受注番号の大きい順。1 ページ 50 件、上限 1000 件" in sc
    assert "受注番号・受注日・医療機関・状態・受注番号" in sc   # 一覧の列 + 表示の項目
    # 機能詳細設計書: 段ごとの条件・キー・失敗したとき。表の下にトランザクションの範囲と保護
    fb = load_workbook(out / "30-設計/32-詳細設計/DOC-D21_機能詳細設計書/FN-001_受注登録.xlsx")["6.バックエンドの処理"]
    vals = [str(c.value) for row in fb.iter_rows() for c in row if c.value]
    assert any("NO_MASTER" in v for v in vals) and "ロールバックして DB_ERROR を返す" in vals
    assert any(v.startswith("トランザクションの範囲: 受注の作成を 1 つのトランザクションにする") and "楽観ロック" in v for v in vals)
    # 画面詳細設計書: 検索条件・一覧・動きの呼ぶ API
    sd = load_workbook(out / "30-設計/32-詳細設計/DOC-D23_画面詳細設計書/SC-06_受注検索.xlsx")
    assert [n for n in sd.sheetnames if re.match(r"\d+\.", n)] == ["1.概要", "2.レイアウト", "3.項目定義", "4.検索条件", "5.一覧", "6.動き",
                                                                   "7.メッセージ", "8.関わる機能"]
    cond = [str(c.value) for row in sd["4.検索条件"].iter_rows(min_row=5) for c in row if c.value]
    assert "受注日" in cond and "範囲" in cond and "今月の 1 日〜今日" in cond
    ev = [c.value for c in sd["6.動き"][4]]
    assert "呼ぶ API・機能" in ev and "受注登録" in [c.value for c in sd["6.動き"][5]]
    assert "表示" in [c.value for c in sd["3.項目定義"][5]]
    # 方式設計書の 6 章: 楽観ロックか悲観ロックかと、その基準
    d01 = next(out.rglob("DOC-D01_*.html")).read_text(encoding="utf-8")
    k = d01.index("異常とデータの保護")
    assert "楽観ロック" in d01[k:] and "悲観ロック" in d01[k:] and "残りを減らす・番号を取る短い処理" in d01[k:]
    assert render.check(root, out) == []


def test_欠けていれば_D16_D17_D18_が知らせ_設計の承認ではエラー(tmp_path):
    files = _files(full=False)
    files["specs/design/main/screens/SC-06.yaml"] = """
        id: SC-06
        search: [{name: 受注番号, kind: 一致}]
        fields: [{name: 受注番号, type: string(20)}]
        events: [{trigger: 検索のボタン, action: 探す}]
    """
    root = make(tmp_path, files)
    got = _d(root)
    msgs = [m for _, c, m in got]
    assert all(lv == "warn" for lv, _, _ in got)
    assert any(c == "D16" and "異常とデータの保護" in m for _, c, m in got)
    assert any(c == "D18" and "FN-001" in m and "バックエンドの処理" in m for _, c, m in got)
    assert any(c == "D18" and "業務「受注」に機能仕様" in m for _, c, m in got)
    # オーナーの例: 受注番号だけ・日付の範囲が無い。候補は一覧のエンティティの日付・指す先・状態の属性から
    one = next(m for m in msgs if "検索条件が番号 1 つだけ" in m)
    assert "SC-06" in one and "受注日" in one and "医療機関" in one and "状態" in one
    assert one.count("受注番号") == 1   # 候補にもう条件にある受注番号を出さない
    assert any("SC-06" in m and "日付の範囲" in m for m in msgs)
    assert any("SC-06" in m and "一覧の列（出力の項目）・並び順・件数" in m for m in msgs)
    assert any("SC-05" in m and "検索条件（search）が無い" in m for m in msgs)   # マスタの保守の画面も検索の画面
    assert any("SC-06" in m and "呼ぶ API・機能" in m for m in msgs)
    assert not any("SC-03" in m and "検索" in m for m in msgs)                 # 登録の画面には検索を求めない
    errs = [(c, m) for lv, c, m in _d(root, "spec") if lv == "error"]
    assert {c for c, _ in errs} >= {"D16", "D17", "D18"}   # D17 は重さが中: 残す理由を書けば通る


def test_排他の方式と保護の参照と版の列を見る(tmp_path):
    files = _files()
    files["docs/02-design/00-architecture/architecture.yaml"] = ARCH.replace("method: 悲観ロック", "method: 楽観").replace(
        "      - {id: DP-05, topic: バッチの再開, decision: 100 件ごとにコミットし、送った印の無いものから再開する}\n", "")
    files["docs/02-design/01-functions/functions.yaml"] = files["docs/02-design/01-functions/functions.yaml"].replace(
        "protection: [DP-01, DP-02, DP-06]", "protection: [DP-01, DP-02, DP-09]").replace("interface: IF-01}", "interface: IF-09}")
    files["specs/design/main/entities/EN-001.yaml"] = files["specs/design/main/entities/EN-001.yaml"].rstrip() + \
        "\n        common_omit: [version]\n        common_omit_reason: 試しに外す\n"   # 版の列は共通カラム（データ設計の標準）。外したときだけ出す
    root = make(tmp_path, files)
    got = _d(root)
    assert ("error", "D16", "DP-03 の排他の方式「楽観」が楽観ロックでも悲観ロックでもない") in got
    assert any(lv == "warn" and c == "D16" and "バッチの再開" in m for lv, c, m in got)
    assert any(lv == "error" and c == "D18" and "DP-09" in m for lv, c, m in got)
    assert any(lv == "error" and c == "D18" and "IF-09" in m for lv, c, m in got)
    assert any(lv == "warn" and c == "D16" and "楽観ロックで 受注 を更新するが、受注 に版の列" in m for lv, c, m in got)
    assert FD.has_version({"attributes": []})   # 共通カラムに版がある（エンティティに書かなくても）


def test_CRUD_で更新する機能には更新の段とトランザクションと排他が要る(tmp_path):
    files = _files()
    fn = files["docs/02-design/01-functions/functions.yaml"]
    fn = fn.replace("                - {kind: 更新, what: 受注を作る, entity: 受注, op: C, protection: DP-02, detail: 受注番号は採番の表から取る, on_error: ロールバックして DB_ERROR を返す}\n", "")
    fn = fn.replace("              transaction: 受注の作成を 1 つのトランザクションにする。外部 IF はコミットの後\n", "")
    fn = fn.replace("protection: [DP-01, DP-02, DP-06]", "protection: [DP-01]")
    files["docs/02-design/01-functions/functions.yaml"] = fn
    root = make(tmp_path, files)
    got = [m for _, c, m in _d(root) if c == "D18"]
    assert any("FN-001 は CRUD で 受注 を作る" in m for m in got)
    assert any("FN-001" in m and "トランザクションの範囲" in m for m in got)
    assert any("FN-001" in m and "排他の決め事" in m for m in got)


def test_外部_IF_の入出力の項目は必須(tmp_path):
    files = _files()
    files["docs/02-design/03-interfaces/interfaces.yaml"] = files["docs/02-design/03-interfaces/interfaces.yaml"].replace(
        "            fields: [{name: ORDER_NO, type: string(20), required: true, to: 受注.受注番号}]\n", "")
    root = make(tmp_path, files)
    assert any(lv == "warn" and c == "D5" and "入出力の項目の対応" in m for lv, c, m in _d(root, codes=("D5",)))
    assert any(lv == "error" and c == "D5" and "入出力の項目の対応" in m for lv, c, m in _d(root, "spec", codes=("D5",)))
    (tmp_path / "b").mkdir()
    files["docs/02-design/03-interfaces/interfaces.yaml"] = files["docs/02-design/03-interfaces/interfaces.yaml"].replace(
        "            errors:", "            fields: [{name: ORDER_NO, to: 受注.受注番号}]\n            errors:")
    root = make(tmp_path / "b", files)
    assert any(c == "D5" and "ORDER_NO" in m and "型" in m for _, c, m in _d(root, codes=("D5",)))


def test_点検表の項目が方式設計書の決め事の項目になる():
    topics = [t["topic"] for t in FD.protection_topics()]
    assert topics == ["トランザクションの境界", "排他", "途中で止まったとき", "バッチの再開", "二重登録の防止"]
    ex = next(t for t in FD.protection_topics() if t["topic"] == "排他")
    assert [x["method"] for x in ex["methods"]] == list(FD.LOCKS)
    r = FD.search_rule()
    assert "検索と一覧" in r["types"] and "日付の範囲" in r["kinds"]


def test_処理の流れを行で書けば_手順ごとの担当と画面とデータの表が出る(tmp_path):
    files = _files()
    files["docs/02-design/01-functions/function-specs.yaml"] = files["docs/02-design/01-functions/function-specs.yaml"].replace(
        "flow: [注文を受ける, 医療機関と数量を入れる, 与信の残りと比べる, 確定か保留にする]",
        "flow: [{id: F1, step: 注文を受ける, who: 営業事務}, {step: 受注を登録する, screen: SC-03, fn: FN-001, data: [受注]}, 確定か保留にする]")
    root = make(tmp_path, files)
    out = root / "deliverables"
    render.render(root, out, office_fit="off")
    wb = load_workbook(out / "30-設計/31-基本設計/DOC-D03_基本設計書/BP-01_受注.xlsx")
    vals = [str(c.value) for ws in wb.worksheets if ws.title.startswith("1-") for row in ws.iter_rows() for c in row if c.value]
    for k, step in enumerate(("注文を受ける", "受注を登録する", "確定か保留にする"), 1):   # 1 手順 1 行。ID は番号の列
        assert vals[vals.index(f"F{k}") + 1] == step
    assert any(v.startswith("表 1") for v in vals)
    f2 = next(v for v in vals if v.startswith("受注を登録する\n"))
    assert "画面・機能: 受注登録（画面一覧 No.3）・受注登録（機能一覧 No.1）" in f2 and "扱うデータ: 受注" in f2
    assert _d(root, codes=("D16", "D17", "D18")) == []


def test_処理の流れの図の大きさは字体に依らず_字体が無くても見出しと行の並びが同じ(tmp_path, monkeypatch, capsys):
    """0.4.1 の CI の失敗: 字体が無いと図 1 の見出しも行の並びも変わり、render --check が手元と合わなかった。"""
    steps = [{"id": f"F{i}", "step": "注文を受けて与信の残りと比べ、確定か保留にする" * (i % 3 + 1), "who": "営業事務", "data": ["受注"]}
             for i in range(1, 5)]
    size = FD.flow_size(steps, "")
    png = FD.flow_png(steps, "")
    if png is not None:   # 字体のある環境: 描いた画像の大きさが flow_size と同じ
        from PIL import Image
        import io
        assert Image.open(io.BytesIO(png)).size == size

    def cells(font: bool) -> list:
        if not font:
            monkeypatch.setattr(doc_map, "_font_file", lambda *a, **k: None)
        d = tmp_path / ("f" if font else "n")
        d.mkdir()
        root = make(d, _files())
        out = root / "deliverables"
        render.render(root, out, office_fit="off")
        wb = load_workbook(out / "30-設計/31-基本設計/DOC-D03_基本設計書/BP-01_受注.xlsx")
        return [(ws.title, c.coordinate, c.value) for ws in wb.worksheets if ws.title.startswith("1-")
                for row in ws.iter_rows() for c in row if c.value is not None]

    with_font = cells(True)
    without = cells(False)
    assert with_font == without                                   # セルの中身と位置が字体の有無で変わらない
    assert any(str(v).startswith("図 1") for _, _, v in without)
    assert "処理の流れの図を作れなかった" in capsys.readouterr().err


def test_機能仕様の引用符なしの相手と内容は_そのまま読めて知らせない(tmp_path):
    files = _files()
    assert "relations: [出荷: 確定した受注を出荷指示に載せる]" in files["docs/02-design/01-functions/function-specs.yaml"]
    assert _d(make(tmp_path, files), codes=("D18", "D18.仕様")) == []


def test_機能仕様のシートに出せない形は_D18_で知らせる(tmp_path):
    files = _files()
    p = "docs/02-design/01-functions/function-specs.yaml"
    files[p] = files[p].replace("relations: [出荷: 確定した受注を出荷指示に載せる]",
                                "relations: [出荷: [[確定した受注, 出荷指示]], {what: 請求の元にする, to: 請求}]") \
                       .replace("rules: [与信の残りを超えたら保留（与信確認）]", "rules: [[与信の残りを超えたら保留]]")
    got = _d(make(tmp_path, files), codes=("D18",))
    errs = [m for lv, _, m in got if lv == "error"]
    assert any("受注" in m and "他の機能との関わり" in m for m in errs), got
    assert any("受注" in m and "業務ルール" in m for m in errs), got
    assert any(lv == "warn" and "他の機能との関わり" in m and "to" in m for lv, _, m in got), got


@pytest.mark.parametrize("item", [{"text": None, "相手": "出荷"}, {"text": "", "相手": "出荷"}, {"name": [], "what": None, "相手": "出荷"}],
                         ids=["text が空の値", "text が空の文字", "name が空の並び"])
def test_文のキーが空なら_ほかのキーの中身を出す(item):
    """`- text:` だけ書いて中身を別のキーに書いた行が、シートにも検査にも出ずに消えていた（backlog 600）。"""
    import func_design as FD
    rows = dict(FD.spec_rows({"relations": [item]}))
    assert rows["他の機能との関わり"] == [("pair", "相手", "出荷")], rows
    assert FD.unshown([item], "relations") == ([], [])


@pytest.mark.parametrize("v", [[{"出荷": ["A", "B"]}], {"出荷": ["A", "B"]}, [{"data": ["A", "B"]}], {"text": "受注", "相手": "出荷"}],
                         ids=["組の値が並び", "組を直に書く", "流れのキーと同じ名前の組", "直の辞書に text と組"])
def test_シートに全部出る書き方は_出せないと言わない(v):
    import func_design as FD
    [rows] = [r for name, r in FD.spec_rows({"relations": v}) if name == "他の機能との関わり"]
    said = str(rows)
    assert all(w in said for w in ("出荷",) if "出荷" in str(v)) and all(w in said for w in ("A", "B") if "'A'" in str(v)), rows
    assert FD.unshown(v, "relations") == ([], []), FD.unshown(v, "relations")


@pytest.mark.parametrize("v", [[{"出荷": [["A"], "B"]}], [{"出荷": [{"a": 1}]}], [{"data": {"a": 1}}], {"出荷": {"内容": "載せる"}}],
                         ids=["並びの中の並び", "並びの中の辞書", "値が辞書", "直の辞書の値が辞書"])
def test_組の値が入れ子なら_出せないと言う(v):
    import func_design as FD
    assert FD.unshown(v, "relations")[0], v
