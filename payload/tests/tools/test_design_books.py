"""基本設計の一覧と個別の設計書（1 件 1 ファイルの Excel）・結合テスト仕様書・単体テスト仕様書（オーナー指摘 2026-12-20）。

一覧の HTML と Excel の行から個別のファイルへリンクすること・表紙の目次とシートの見出しが合うこと・
成果物一覧は「機能詳細設計書（N 件）」の 1 行で一覧へリンクすること・render --check が個別のファイルも見ること・
参照は ID でなく「名前（一覧の名前 No.n）」で示すこと・spec_check の D4〜D7。
"""
import html as H
import pathlib
import re
import urllib.parse

import design_books as DB
import diagrams as dg
import doc_map
import render
import spec_check
from openpyxl import load_workbook
from test_diagrams import _check_fig
from test_render import make

DESIGN = {
    "docs/01-requirements/02-business/stakeholders.yaml": "items:\n  - {id: SH-01, role: 営業事務}\n  - {id: SH-02, role: 経理の課長}\n",
    "docs/01-requirements/03-system/functional-requirements.yaml": """
        items:
          - {id: FN-001, name: 受注登録, kind: 機能, roles: [営業事務], description: 電話の注文を登録する}
          - {id: FN-002, name: 与信確認, kind: 機能}
          - {id: FN-003, name: 出荷指示の連携, kind: 外部IF}
        screens:
          - {id: SC-01, name: ログイン, type: ログイン・認証, users: [SH-01], functions: [FN-001], to: [SC-02]}
          - {id: SC-02, name: メニュー, type: メニュー, users: [SH-01], functions: [FN-001], to: [SC-03]}
          - {id: SC-03, name: 受注登録, type: 登録・更新, users: [SH-01], functions: [FN-001]}
    """,
    "docs/02-design/01-functions/functions.yaml": """
        meta: {title: 機能一覧, renders_to: [{doc: DOC-D11, part: "1"}]}
        items:
          - id: FN-001
            name: 受注登録
            input: [{name: 数量, type: 整数, required: true, from: 受注登録の画面}]
            process: [与信の残りと比べる（RL-01）, 受注を作る]
            output: [受注番号]
            screens: [SC-03]
            apis: [API-001]
            rules: [RL-01]
            module: MD-01
            errors: [{code: CREDIT_OVER, when: 与信を超える, message: 与信の限度を超えています, action: 保留にする}]
          - {id: FN-003, name: 出荷指示の連携, input: [出荷指示], process: [ファイルを置く], output: [ファイル], batches: [BT-01]}
    """,
    "docs/02-design/01-functions/batches.yaml": """
        meta: {title: バッチ, renders_to: [{doc: DOC-D12, part: "1"}]}
        items:
          - {id: BT-01, name: 倉庫との連携, fn: [FN-003], trigger: 10 分ごと, input: [出荷指示], output: [ファイル], process: [集める, 置く],
             errors: [{when: 置けない, action: 次の回に置き直す}], rerun: 送っていないものだけ送る}
    """,
    "docs/02-design/02-screens/screens.yaml": """
        meta: {title: 画面一覧, renders_to: [{doc: DOC-D13, part: "2"}]}
        items:
          - {id: SC-01, name: ログイン, fn: [FN-001], next: [SC-02], roles: [SH-01]}
          - {id: SC-02, name: メニュー, fn: [FN-001], next: [SC-03], roles: [SH-01]}
          - {id: SC-03, name: 受注登録, fn: [FN-001], next: [SC-02], roles: [SH-01]}
    """,
    "docs/02-design/03-interfaces/interfaces.yaml": """
        meta: {title: 外部 IF, renders_to: [{doc: DOC-D15, part: "2"}]}
        items:
          - id: IF-01
            name: 倉庫への出荷指示
            partner: 倉庫のシステム（架空）
            direction: 送る
            method: CSV のファイル
            frequency: 10 分ごと
            fn: [FN-003]
            fields: [{name: ORDER_NO, type: string(20), required: true, to: 受注.受注番号}]
            errors: [{when: 置けない, action: 置き直す}]
            retry: {times: 3, interval: 10 分, then: 担当へ知らせる}
    """,
    "docs/02-design/04-data/crud.yaml": """
        meta: {title: CRUD, renders_to: [{doc: DOC-D18, part: "1"}]}
        items:
          - {fn: FN-001, entity: 受注, ops: C}
          - {fn: FN-001, entity: 医療機関, ops: R}
    """,
    "docs/02-design/06-tests/integration-tests.yaml": """
        meta: {title: 結合テスト, renders_to: [{doc: DOC-T03, part: "1"}]}
        items:
          - id: IT-01
            name: 注文から出荷指示まで
            kind: 画面
            fn: [FN-001, FN-003]
            screens: [SC-01, SC-03]
            interfaces: [IF-01]
            patterns:
              - {id: P1, name: 与信の内, steps: [ログインする, 登録する], input: [数量 1], expected: [確定になる, 出荷指示が出る]}
    """,
    "specs/design/main/entities/EN-001.yaml": """
        id: EN-001
        name: 受注
        table: orders
        attributes:
          - {name: 受注番号, column: order_no, type: string(20), pk: true}
          - {name: 医療機関, column: customer_code, type: string(10), required: true, fk: EN-002.customer_code}
          - {name: 状態, column: status, type: "enum(登録,確定)", required: true}
        states: {field: 状態, transitions: [{from: 登録, to: 確定}]}
    """,
    "specs/design/main/entities/EN-002.yaml": """
        id: EN-002
        name: 医療機関
        table: customers
        attributes:
          - {name: 医療機関コード, column: customer_code, type: string(10), pk: true}
    """,
    "specs/design/main/rules/RL-01.yaml": """
        id: RL-01
        name: 与信確認
        rules:
          - {id: R1, when: 金額 <= 残り, then: 確定}
          - {id: R2, when: 金額 > 残り, then: 保留}
    """,
    "specs/design/main/screens/SC-03.yaml": """
        id: SC-03
        fields:
          - {name: 数量, maps_to: 受注.数量, type: integer, required: true, min: 1, max: 9999}
        events:
          - {trigger: 登録のボタン, action: 受注を登録する, next: SC-02, message: MSG-01}
        messages:
          - {id: MSG-01, kind: 完了, text: 受注を登録しました}
    """,
    "specs/design/main/openapi.yaml": """
        openapi: 3.1.0
        info: {title: x, version: "1"}
        paths:
          /orders:
            post: {x-id: API-001, x-fn: [FN-001], summary: 受注登録, x-error-codes: [CREDIT_OVER], responses: {"201": {description: ok}}}
    """,
    "specs/unit/main/order.yaml": """
        items:
          - {id: UT-001, target: {module: MD-01, function: check}, fn: [FN-001], technique: 境界値, from: 'RL-01#R1', input: {金額: 1}, expected: 確定}
          - {id: UT-002, target: {module: MD-01, function: check}, fn: [FN-001], technique: 境界値, from: 'RL-01#R2', input: {金額: 2}, expected: 保留}
    """,
}


def _render(tmp_path):
    root = make(tmp_path, DESIGN)
    out = root / "deliverables"
    res = render.render(root, out, today="2026-12-20", office_fit="off")
    return root, out, res


def test_一覧の行から1件1ファイルの設計書へリンクし_成果物一覧は件数の1行で一覧へ(tmp_path):
    root, out, res = _render(tmp_path)
    fn = out / "30-設計/32-詳細設計/DOC-D21_機能詳細設計書/FN-001_受注登録.xlsx"
    assert fn.exists() and (out / "30-設計/32-詳細設計/DOC-D21_機能詳細設計書/FN-003_出荷指示の連携.xlsx").exists()
    for rel in ("30-設計/32-詳細設計/DOC-D23_画面詳細設計書/SC-03_受注登録.xlsx", "30-設計/32-詳細設計/DOC-D25_IF詳細設計書/IF-01_倉庫への出荷指示.xlsx",
                "30-設計/32-詳細設計/DOC-D22_バッチ詳細設計書/BT-01_倉庫との連携.xlsx", "30-設計/32-詳細設計/DOC-D26_テーブル定義書/EN-001_受注.xlsx",
                "40-テスト/41-単体テスト/DOC-T04_単体テスト仕様書/FN-001_受注登録.xlsx", "40-テスト/43-外部結合テスト/DOC-T08_外部結合テスト仕様書/DOC-T08_外部結合テスト仕様書.xlsx"):   # IT-01 は外部 IF をまたぐので外部結合
        assert (out / rel).exists(), rel
    # 一覧の HTML: 名前の列が主、個別の設計書へ相対のリンク。単体テスト仕様書は テストの工程のフォルダへ
    lst = next(out.rglob("DOC-D11_*.html")).read_text(encoding="utf-8")
    assert f'href="{urllib.parse.quote("../../32-詳細設計/DOC-D21_機能詳細設計書/FN-001_受注登録.xlsx")}"' in lst
    assert f'href="{urllib.parse.quote("../../../40-テスト/41-単体テスト/DOC-T04_単体テスト仕様書/FN-001_受注登録.xlsx")}"' in lst
    assert 'id="id-FN-001"' in lst and ".yaml" not in re.sub(r"<[^>]+>", " ", lst)
    # 一覧の Excel の行から個別のファイルへ（同じ相対のパス）
    ws = load_workbook(next(out.rglob("DOC-D11_*.xlsx")))["1.機能一覧"]
    targets = {c.hyperlink.target for row in ws.iter_rows() for c in row if c.hyperlink is not None and c.hyperlink.target}
    assert "../../32-詳細設計/DOC-D21_機能詳細設計書/FN-001_受注登録.xlsx" in targets
    # 成果物一覧: 個別の設計書は 1 行（件数つき）で、一覧の HTML へリンク
    idx = (out / "index.html").read_text(encoding="utf-8")
    assert "機能詳細設計書（2 件）" in idx and "テーブル定義書（2 件）" in idx and "単体テスト仕様書（1 件）" in idx
    k = idx.index("機能詳細設計書（2 件）")
    row = idx[idx.rfind("<tr", 0, k): idx.index("</tr>", k)]
    assert re.search(r'href="30-設計/31-基本設計/DOC-D11_機能一覧/DOC-D11_[^"]*\.html"', row), row
    assert 'href="30-設計/32-詳細設計/DOC-D21_機能詳細設計書/' not in idx and urllib.parse.quote("機能詳細設計書/") not in idx   # 個別のファイルは並べない


def test_表紙の目次とシートの見出しが合い_改版履歴と出典がある(tmp_path):
    _, out, _ = _render(tmp_path)
    books = [p for p in out.rglob("*.xlsx") if p.parent.name.startswith("DOC-")   # {工程}/{段}/{文書}/{ID}_{名前}.xlsx
             and not p.name.startswith(("DOC-", "_"))]   # 1 件 1 ファイルの設計書（_レビュー の下の台帳は 1 段深い）
    books += list(out.rglob("DOC-D1*_*.xlsx")) + list(out.rglob("DOC-T08_*.xlsx")) + list(out.rglob("DOC-T03_*.xlsx"))
    assert len(books) >= 10
    for p in books:
        assert DB.toc_mismatches(p) == [], p.name
        wb = load_workbook(p)
        assert wb.sheetnames[0] == "表紙" and "改版履歴" in wb.sheetnames and "出典と生成" in wb.sheetnames, p.name
        cover = " ".join(str(c.value) for row in wb["表紙"].iter_rows() for c in row if c.value)
        assert "この文書について" in cover and "目次" in cover, p.name
        assert ".yaml" not in cover, p.name
        # 見出しは表の幅いっぱいに結合する（隣の空のセルへはみ出さない。visual_check E1）
        for ws in [wb[n] for n in wb.sheetnames if n == "表紙" or re.match(r"\d+\.", n)]:
            assert any(str(r).startswith("A1:") for r in ws.merged_cells.ranges), (p.name, ws.title)
    fn = load_workbook(out / "30-設計/32-詳細設計/DOC-D21_機能詳細設計書/FN-001_受注登録.xlsx")
    assert [n for n in fn.sheetnames if re.match(r"\d+\.", n)] == [
        "1.概要", "2.入力", "3.処理", "4.出力", "5.業務ルール", "6.バックエンドの処理", "7.使う画面とバッチ", "8.使うエンティティ", "9.エラー", "10.関わる要件"]
    sc = load_workbook(out / "30-設計/32-詳細設計/DOC-D23_画面詳細設計書/SC-03_受注登録.xlsx")
    assert [n for n in sc.sheetnames if re.match(r"\d+\.", n)] == ["1.概要", "2.レイアウト", "3.項目定義", "4.動き", "5.メッセージ", "6.関わる機能"]
    vals = [str(c.value) for row in sc["3.項目定義"].iter_rows(min_row=5) for c in row if c.value]
    assert "数量" in vals and "1 〜 9999" in vals and "受注.数量" in vals
    # 外部結合テスト仕様書は 1 章が相手と環境、記録の列に相手の確認者がある。内部結合テスト仕様書は記録の 3 列（決め 2026-12-25）
    xt = load_workbook(out / "40-テスト/43-外部結合テスト/DOC-T08_外部結合テスト仕様書/DOC-T08_外部結合テスト仕様書.xlsx")["3.パターンと期待値"]
    assert [c.value for c in xt[4]][-4:] == ["結果", "確認日", "確認者", "相手の確認者"]
    it = load_workbook(out / "40-テスト/42-内部結合テスト/DOC-T03_内部結合テスト仕様書/DOC-T03_内部結合テスト仕様書.xlsx")["2.パターンと期待値"]
    assert [c.value for c in it[4]][-3:] == ["結果", "確認日", "確認者"]


def test_参照は_ID_でなく名前と一覧の番号で示す(tmp_path):
    root = make(tmp_path, DESIGN)
    import yaml
    cat = yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))
    m = DB.Model(root, cat, {"business": "main"})
    assert m.ref("FN-001") == "受注登録（機能一覧 No.1）"
    assert m.ref("SC-03") == "受注登録（画面一覧 No.3）"
    assert m.ref("IF-01") == "倉庫への出荷指示（外部 IF 一覧 No.1）"
    assert m.ref("RL-01") == "与信確認"            # 一覧の無いものは名前だけ
    assert DB.unit_from(m, "EN-001#登録->禁止") == "受注の状態「登録」からの禁止の遷移"
    at = root / "docs/02-design/02-screens/ui-parts.yaml"          # 客先が読む欄に、共通部品の番号を出さない
    at.parent.mkdir(parents=True, exist_ok=True)
    at.write_text("patterns: [{id: PT-01, name: 一覧型}]\nparts: [{id: PA-07, name: 金額の欄}]\n"
                  "messages: [{id: MSG-C10, when: 探した結果が 0 件, text: x}]\n", encoding="utf-8")
    m = DB.Model(root, cat, {"business": "main"})
    assert [DB.unit_from(m, x) for x in ("PA-07", "PA-07#負の数", "PT-01", "MSG-C10")] == [
        "共通部品「金額の欄」", "共通部品「金額の欄」（負の数）", "画面の型「一覧型」", "共通メッセージ「探した結果が 0 件」"]
    assert DB.list_no("SC-01") == "1" and DB.list_no("FN-026") == "26"
    cols, rows, _ = DB.view_rows(m, "functions")
    plain = " ".join(DB.cell_text(v) for r in rows for v in r[:-1])
    assert "受注登録" in plain and not re.search(r"(SC|RL|BT|API)-\d", plain)   # ID は右端の列だけ
    fn = DB.Book("x", [], [], "")
    assert fn.toc == []


def test_check_は個別の設計書のファイルも見る(tmp_path):
    root = make(tmp_path, DESIGN)
    out = root / "deliverables"
    render.render(root, out, office_fit="off")
    assert render.check(root, out) == []
    target = out / "30-設計/32-詳細設計/DOC-D23_画面詳細設計書/SC-03_受注登録.xlsx"
    target.unlink()
    assert any("SC-03_受注登録.xlsx" in d for d in render.check(root, out))
    render.render(root, out, office_fit="off")
    p = root / "docs/02-design/02-screens/screens.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("name: 受注登録, fn", "name: 受注入力, fn"), encoding="utf-8")
    diffs = render.check(root, out)
    assert any("SC-03_受注入力.xlsx" in d for d in diffs), diffs


def test_設計の図は箱を切らずに描け_原本が無ければ理由を出す(tmp_path):
    root = make(tmp_path, DESIGN)
    import yaml
    cat = yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))
    m = DB.Model(root, cat, {"business": "main"})
    for k in ("design_screen_flow", "er", "er_physical", "data_flow"):
        out = dg.render_figure(k, {"_design": m}, doc_id="T")
        assert "fig-missing" not in out, (k, out[:200])
        assert "…" not in out, k
        _check_fig(out)
        assert "fig-missing" in dg.render_figure(k, {"_design": DB.Model()}, doc_id="T")
    er = dg.render_figure("er", {"_design": m}, doc_id="T")
    plain = re.sub(r"\s+", "", re.sub(r"<[^>]+>", " ", er))
    assert "PK受注番号" in plain and "論理ER図" in plain and "order_no" not in plain         # 論理は主キー・外部キー・必須の項目まで（物理名と型は出さない）
    assert "0以上" in plain and "1（必ずある）" in plain                                      # 端の記号の意味は凡例に
    phy = re.sub(r"\s+", "", re.sub(r"<[^>]+>", " ", dg.render_figure("er_physical", {"_design": m}, doc_id="T")))
    assert "物理ER図" in phy and "PK受注番号order_novarchar(20)" in phy and "FK医療機関customer_codevarchar(10)" in phy   # 物理は論理名・物理名・データベースの型


def _codes(root, level):
    rep = spec_check.run(root, None, False)
    return [(i["code"], i["msg"]) for i in rep.items if i["level"] == level and i["code"] in ("D4", "D5", "D6", "D7")]


def test_spec_check_の_D4_から_D7(tmp_path):
    files = dict(DESIGN)
    root = make(tmp_path, files)
    assert _codes(root, "error") == []
    warns = _codes(root, "warn")
    assert any(c == "D4" and "SC-01" in m for c, m in warns)     # 画面の詳細が無い
    assert not any(c in ("D5", "D6") for c, _ in warns)
    # 行き先の無い動き・知らないメッセージ・期待値の無いパターンはエラー
    files["specs/design/main/screens/SC-03.yaml"] = files["specs/design/main/screens/SC-03.yaml"].replace("next: SC-02, message: MSG-01", "next: SC-99, message: MSG-09")
    files["docs/02-design/06-tests/integration-tests.yaml"] = files["docs/02-design/06-tests/integration-tests.yaml"].replace("expected: [確定になる, 出荷指示が出る]", "expected: []")
    files["docs/02-design/03-interfaces/interfaces.yaml"] = files["docs/02-design/03-interfaces/interfaces.yaml"].replace("            retry: {times: 3, interval: 10 分, then: 担当へ知らせる}\n", "")
    files["docs/02-design/01-functions/batches.yaml"] = files["docs/02-design/01-functions/batches.yaml"].replace(", rerun: 送っていないものだけ送る", "")
    (tmp_path / "b").mkdir()
    root2 = make(tmp_path / "b", files)
    errs = _codes(root2, "error")
    assert sum(1 for c, _ in errs if c == "D4") == 2 and any(c == "D6" and "期待値" in m for c, m in errs)
    warns = _codes(root2, "warn")
    assert any(c == "D5" and "再送" in m for c, m in warns) and any(c == "D7" and "再実行" in m for c, m in warns)


def test_結合テストが無ければ警告_IF_をまたがなければ警告(tmp_path):
    files = {k: v for k, v in DESIGN.items() if "integration-tests" not in k}
    root = make(tmp_path, files)
    assert any(c == "D6" and "シナリオが無い" in m for c, m in _codes(root, "warn"))


def test_組の一覧にまとめる設計書の位置づけは_一覧を主語にして言う():
    """「この文書」は個別の設計書。一覧の位置づけの文は一覧の名前を主語にする（「この文書」のままだと取り違える）。"""
    lst = {"id": "DOC-L01", "name": "機能一覧", "phase": "基本設計",
           "feeds": [{"to": "DOC-T09", "what": "結合テストのシナリオ"}]}
    cat = {"legend": {"phases": [{"name": "要件定義", "letters": ["R"]}, {"name": "基本設計", "letters": ["L"]},
                                 {"name": "テスト", "letters": ["T"]}]},
           "documents": [{"id": "DOC-R09", "name": "要件定義書", "feeds": [{"to": "DOC-L01", "what": "機能要件"}]}, lst,
                         {"id": "DOC-L21", "name": "機能詳細設計書", "phase": "基本設計", "map": False, "map_with": "DOC-L01"},
                         {"id": "DOC-T09", "name": "結合テスト仕様書"}]}
    mm = doc_map.model(cat)
    d = cat["documents"][2]
    assert DB.partner(d) == "DOC-L01"
    t = DB.position_of(DB.Model(catalog=cat), d, mm)
    assert "機能一覧と組で使う" in t
    assert "機能一覧は、要件定義書（機能要件）を受けて作る" in t and "機能一覧の内容は、結合テスト仕様書" in t
    assert t.count("この文書") == 1   # 冒頭の「この文書は、機能一覧と組で使う…」だけ


def _biz_files():
    """業務を持つ案件: 受注（BP-01）・マスタ管理（BP-07。○○マスタに分ける）・全体（共通）。"""
    files = dict(DESIGN)
    files["docs/01-requirements/02-business/business-requirements.yaml"] = """
        processes:
          - {id: BP-01, name: 受注, description: 医療機関の注文を受注として登録し確定する}
          - {id: BP-07, name: マスタ管理}
          - {id: BP-09, name: 全体（受注から請求までのつなぎ）}
        items:
          - {id: BR-001, title: 注文を受注にする, process: BP-01}
          - {id: BR-007, title: 医療機関を登録する, process: BP-07}
    """
    fr = files["docs/01-requirements/03-system/functional-requirements.yaml"]
    fr = fr.replace("{id: FN-001, name: 受注登録, kind: 機能,", "{id: FN-001, name: 受注登録, kind: 機能, br: [BR-001],")
    fr = fr.replace("          - {id: FN-003, name: 出荷指示の連携, kind: 外部IF}\n",
                    "          - {id: FN-003, name: 出荷指示の連携, kind: 外部IF}\n          - {id: FN-004, name: 医療機関登録, kind: 機能, br: [BR-007]}\n")
    fr = fr.replace("          - {id: SC-03, name: 受注登録, type: 登録・更新, users: [SH-01], functions: [FN-001]}\n",
                    "          - {id: SC-03, name: 受注登録, type: 登録・更新, users: [SH-01], functions: [FN-001], bp: [BP-01]}\n"
                    "          - {id: SC-04, name: 医療機関マスタ, type: 登録・更新, functions: [FN-004], bp: [BP-07]}\n"
                    "          - {id: SC-05, name: マスタ一覧, type: マスタの保守, bp: [BP-07]}\n")
    files["docs/01-requirements/03-system/functional-requirements.yaml"] = fr
    fn = files["docs/02-design/01-functions/functions.yaml"]
    files["docs/02-design/01-functions/functions.yaml"] = fn.rstrip() + "\n          - {id: FN-004, name: 医療機関登録, input: [医療機関コード], process: [登録する], output: [医療機関], screens: [SC-04]}\n"
    sc = files["docs/02-design/02-screens/screens.yaml"]
    files["docs/02-design/02-screens/screens.yaml"] = sc.rstrip() + ("\n          - {id: SC-04, name: 医療機関マスタ, fn: [FN-004], next: [SC-05]}"
                                                                     "\n          - {id: SC-05, name: マスタ一覧, next: [SC-04]}\n")
    files["docs/02-design/01-functions/batches.yaml"] = files["docs/02-design/01-functions/batches.yaml"].replace("fn: [FN-003], trigger", "fn: [FN-003], business: 受注, trigger")
    return files


def test_画面ごとに分けたマスタの業務は_親の業務の_ID_の枝番で名前を付ける(tmp_path):
    """2026-12-21 試しの案件の設計チームの初回のレビュー R4-04: 基本設計書の業務の並びに画面の ID（SC-06…）が混ざり、
    業務（BP）と画面（SC）の ID が同じ並びに出ていた。ファイル名と一覧の「業務の ID」は親の業務の ID の枝番にする。
    WBS の行のキー・業務の引き当てに使う id は画面の ID のまま（作った計画の行を作り直さない）。"""
    files = _biz_files()
    fr = files["docs/01-requirements/03-system/functional-requirements.yaml"]
    files["docs/01-requirements/03-system/functional-requirements.yaml"] = fr.replace(
        "          - {id: SC-05, name: マスタ一覧, type: マスタの保守, bp: [BP-07]}\n",
        "          - {id: SC-05, name: マスタ一覧, type: マスタの保守, bp: [BP-07]}\n"
        "          - {id: SC-06, name: 商品マスタ, type: 登録・更新, bp: [BP-07]}\n")
    files["docs/02-design/02-screens/screens.yaml"] = files["docs/02-design/02-screens/screens.yaml"].rstrip() + "\n          - {id: SC-06, name: 商品マスタ, next: [SC-05]}\n"
    root = make(tmp_path, files)
    import yaml
    cat = yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))
    m = DB.Model(root, cat, {"business": "main"})
    by = {g["name"]: g for g in m.businesses()}
    assert [(by[n]["id"], by[n]["code"]) for n in ("医療機関マスタ", "商品マスタ", "マスタ管理", "共通")] == [
        ("SC-04", "BP-07-1"), ("SC-06", "BP-07-2"), ("BP-07", "BP-07"), ("共通", "共通")]
    assert m.item_file("businesses", "SC-06").endswith("/DOC-D03_基本設計書/BP-07-2_商品マスタ.xlsx")
    assert m.item_file("businesses", "BP-07").endswith("/DOC-D03_基本設計書/BP-07_マスタ管理.xlsx")
    assert m.item_file("businesses", "共通").endswith("/DOC-D03_基本設計書/共通.xlsx")
    _, rows, _ = DB.view_rows(m, "businesses")
    assert [r[-1] for r in rows] == ["BP-01", "BP-07", "BP-07-1", "BP-07-2", "—"]   # 一覧の「業務の ID」に画面の ID が出ない
    assert m.business_of("FN-004")["id"] == "SC-04"   # 引き当ての id は画面の ID のまま


def test_基本設計は業務ごとに_1_業務_1_ファイルで_詳細は詳細設計書へ(tmp_path):
    """オーナー指摘 2026-12-20「1 業務レベルでまとめて。受注／在庫／○○マスタみたいな。詳細設計書は記載の粒度でいい」。"""
    root = make(tmp_path, _biz_files())
    import yaml
    cat = yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))
    m = DB.Model(root, cat, {"business": "main"})
    gs = m.businesses()
    assert [g["name"] for g in gs] == ["受注", "マスタ管理", "医療機関マスタ", "共通"]
    by = {g["name"]: g for g in gs}
    assert by["受注"]["functions"] == ["FN-001"] and by["受注"]["screens"] == ["SC-03"] and by["受注"]["batches"] == ["BT-01"]   # バッチは行に書いた業務
    assert by["医療機関マスタ"]["functions"] == ["FN-004"] and by["医療機関マスタ"]["id"] == "SC-04"   # マスタは画面ごと
    assert by["医療機関マスタ"]["code"] == "BP-07-1" and by["受注"]["code"] == "BP-01"                   # ファイル名は親の業務の ID の枝番
    assert by["マスタ管理"]["screens"] == ["SC-05"]                                                       # マスタの保守の画面はもとの業務
    assert by["共通"]["screens"] == ["SC-01", "SC-02"] and "IF-01" in by["共通"]["interfaces"]            # ログイン・メニュー・業務の無いもの
    out = root / "deliverables"
    render.render(root, out, office_fit="off")
    base = out / "30-設計/31-基本設計/DOC-D03_基本設計書"
    assert sorted(p.name for p in base.glob("*.xlsx")) == sorted(["BP-01_受注.xlsx", "BP-07_マスタ管理.xlsx", "BP-07-1_医療機関マスタ.xlsx", "共通.xlsx"])
    p = base / "BP-01_受注.xlsx"
    assert DB.toc_mismatches(p) == []
    wb = load_workbook(p)
    assert [n for n in wb.sheetnames if re.match(r"\d+\.", n)] == [   # 該当の無いシートは作らない（機能仕様は業務ごとに必ず。2026-12-21）
        "1.機能仕様", "2.業務の概要", "3.機能", "4.バックエンドの処理", "5.画面", "6.バッチ", "7.データ"]
    fn = [str(c.value) for row in wb["3.機能"].iter_rows() for c in row if c.value]
    assert "1. 受注登録（機能一覧 No.1）" in fn and "与信確認" in fn
    assert not any("与信の限度を超えています" in v or "CREDIT_OVER" in v or "金額 > 残り" in v for v in fn)   # エラーの文言・決定表は詳細設計書
    targets = {c.hyperlink.target for ws in wb for row in ws.iter_rows() for c in row if c.hyperlink is not None and c.hyperlink.target}
    assert "../../32-詳細設計/DOC-D21_機能詳細設計書/FN-001_受注登録.xlsx" in targets
    assert "../../32-詳細設計/DOC-D23_画面詳細設計書/SC-03_受注登録.xlsx" in targets
    cover = " ".join(str(c.value) for row in wb["表紙"].iter_rows() for c in row if c.value)
    assert "医療機関の注文を受注として登録し確定する" in cover and "基本設計" in cover
    # 詳細設計書は詳細設計の段の 1 件 1 ファイル。業務の基本設計書へ戻れる
    d = load_workbook(out / "30-設計/32-詳細設計/DOC-D21_機能詳細設計書/FN-001_受注登録.xlsx")
    assert "詳細設計" in " ".join(str(c.value) for row in d["表紙"].iter_rows() for c in row if c.value)
    assert "../../31-基本設計/DOC-D03_基本設計書/BP-01_受注.xlsx" in {c.hyperlink.target for row in d["1.概要"].iter_rows()
                                                                    for c in row if c.hyperlink is not None}
    # 機能一覧の業務の列から業務の基本設計書へ。成果物一覧は「基本設計書（4 件）」の 1 行で業務の一覧へ
    lst = next(out.rglob("DOC-D11_*.html")).read_text(encoding="utf-8")
    assert f'href="{urllib.parse.quote("../DOC-D03_基本設計書/BP-01_受注.xlsx")}"' in lst
    idx = (out / "index.html").read_text(encoding="utf-8")
    k = idx.index("基本設計書（4 件）")
    row = idx[idx.rfind("<tr", 0, k): idx.index("</tr>", k)]
    assert re.search(r'href="30-設計/31-基本設計/DOC-D03_基本設計書/DOC-D03_[^"]*\.html"', row), row
    top = next(out.rglob("DOC-D03_*.html")).read_text(encoding="utf-8")
    assert f'href="{urllib.parse.quote("BP-07-1_医療機関マスタ.xlsx")}"' in top
    assert render.check(root, out) == []
    # 関連の図: 基本設計の列に業務ごとの基本設計書、詳細設計の列に詳細設計書（1 つの箱）
    mm = doc_map.model(cat)
    assert mm["docs"]["DOC-D03"]["phase"] == "基本設計" and mm["docs"]["DOC-D21"]["phase"] == "詳細設計"
    assert not any(i in mm["docs"] for i in ("DOC-D22", "DOC-D23", "DOC-D24", "DOC-D25", "DOC-D26"))


def test_spec_check_の_D8_は業務に入らず共通に落ちた機能と画面を知らせる(tmp_path):
    root = make(tmp_path, _biz_files())
    rep = spec_check.run(root, None, False)
    d8 = [i["msg"] for i in rep.items if i["code"] == "D8"]
    assert any("FN-003" in x for x in d8)                                   # 業務要件も画面も無い機能
    assert not any("SC-01" in x or "SC-02" in x or "FN-001" in x for x in d8)   # ログイン・メニューと業務のある機能は出さない
    assert all(i["level"] == "info" for i in rep.items if i["code"] == "D8")   # 重さは低


def test_データは論理と物理に分け_物理_ER_図は主題領域ごと(tmp_path):
    """要件定義 = 概念、基本設計 = 論理（エンティティ・関連と多重度・主キー）、詳細設計 = 物理（テーブル定義書・主題領域ごとの物理 ER 図）。"""
    files = dict(DESIGN)
    files["docs/01-requirements/03-system/data-model.yaml"] = """
        areas:
          - {id: DA-01, name: 取引先, kind: マスタ}
          - {id: DA-04, name: 受注, kind: トランザクション}
        items:
          - {id: CE-003, name: 医療機関, area: DA-01}
          - {id: CE-010, name: 受注, area: DA-04}
    """
    files["specs/design/main/entities/EN-001.yaml"] = files["specs/design/main/entities/EN-001.yaml"].replace("table: orders", "table: orders\n        concept: CE-010")
    files["specs/design/main/entities/EN-002.yaml"] = files["specs/design/main/entities/EN-002.yaml"].replace("table: customers", "table: customers\n        concept: CE-003")
    root = make(tmp_path, files)
    import yaml
    cat = yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))
    m = DB.Model(root, cat, {"business": "main"})
    assert m.data_areas() == [("DA-01", "取引先"), ("DA-04", "受注")]
    e1 = m.entity("EN-001")
    assert m.area_of(e1) == ("DA-04", "受注")
    assert m.multiplicity(e1, e1["attributes"][1]) == ("0 以上", "1")
    # 論理: 概念のエンティティの列があり、表の名前・型は出さない
    cols, rows, _ = DB.view_rows(m, "entities")
    heads = [c[0] for c in cols]
    assert "概念のエンティティ" in heads and "表の名前" not in heads and "受注（CE-010）" in rows[0]
    cols, rows, _ = DB.view_rows(m, "relations")
    assert rows[0][3] == "0 以上　対　1"
    # 論理も物理も主題領域ごと。ほかの主題領域の相手は白い細い枠の箱（名前と主題領域）
    import design_figs as DF
    assert DF.er_targets("er_physical", {"_design": m}) == ["DA-01", "DA-04"]
    assert DF.er_targets("er", {"_design": m}) == ["DA-01", "DA-04"]
    fig = dg.render_figure("er_physical", {"_design": m}, doc_id="T", of="DA-04")
    plain = re.sub(r"\s+", "", re.sub(r"<[^>]+>", " ", fig))
    assert "物理ER図受注" in plain and "受注orders" in plain and "医療機関（取引先）customers" in plain
    assert "PK受注番号order_no" in plain                                   # 物理名はそのまま（言い換えない）
    assert 'stroke-dasharray' in fig and "…" not in fig
    _check_fig(fig)
    out = root / "deliverables"
    render.render(root, out, office_fit="off")
    d19 = next(out.rglob("DOC-D19_*.html")).read_text(encoding="utf-8")
    assert d19.count('<figure class="fig"') >= 2 and 'id="fig-er-physical-DA-01"' in d19 and 'id="fig-er-physical-DA-04"' in d19
    assert f'href="{urllib.parse.quote("../DOC-D26_テーブル定義書/EN-001_受注.xlsx")}"' in d19
    wb = load_workbook(out / "30-設計/32-詳細設計/DOC-D26_テーブル定義書/EN-001_受注.xlsx")
    assert [n for n in wb.sheetnames if re.match(r"\d+\.", n)] == ["1.概要", "2.列", "3.ER 図", "4.状態の遷移", "5.使う機能"]
    vals = [str(c.value) for row in wb["2.列"].iter_rows() for c in row if c.value]
    assert "customers.customer_code（医療機関）" in vals and "order_no" in vals
    over = " ".join(str(c.value) for row in wb["1.概要"].iter_rows() for c in row if c.value)
    assert "受注（CE-010）" in over and "詳細設計" in " ".join(str(c.value) for row in wb["表紙"].iter_rows() for c in row if c.value)
    d17 = next(out.rglob("DOC-D17_*.html")).read_text(encoding="utf-8")
    assert "論理 ER 図" in d17 and "物理 ER 図" not in d17
    assert render.check(root, out) == []


def test_共通の表は_右寄せと左寄せの字を線から_1_字分離し_中央は変えない(tmp_path):
    bk = DB.Book("一覧", [("案件", "試し")], [], "")
    bk.table("件数", "件数の一覧。", [("番号", 7, "short"), ("名前", 20, "text"), ("残り", 9, "num"), ("数えた元", 30, "text"), ("区分", 9, "short")],
             [["1", "受注", "0", "受注の控え", "業務"], ["2", "出荷", 1200, "手で記入", "基盤"]])
    ws = bk.wb["1.件数"]
    al = {c.coordinate: (c.alignment.horizontal, int(c.alignment.indent or 0)) for r in ws.iter_rows(min_row=4, max_row=6) for c in r}
    assert [al[x] for x in ("A5", "A6", "C4", "C5", "C6")] == [("right", 1)] * 5
    assert al["D5"] == ("left", 1) and al["B5"] == ("left", 1) and al["E5"] == ("center", 0)   # 囲み線のある表は、左の字も線から 1 字分離す
    assert ws["C6"].alignment.wrap_text and ws["C6"].alignment.vertical == "top"   # 折り返しと上寄せは残る


# ---------------------------------------------------------------- テストの段（内部結合・外部結合・総合）
# 段は原本で決まる: 内部結合は integration-tests.yaml、外部結合は external-tests.yaml、総合は system-tests.yaml（design-docs の schemas.md「テストの段」）
IT_LEVELS = """
    meta: {title: 結合テスト, renders_to: [{doc: DOC-T03, part: "1"}]}
    items:
      - id: IT-01
        name: 注文から出荷指示まで（倉庫は模擬）
        kind: 画面
        fn: [FN-001, FN-003]
        screens: [SC-01, SC-03]
        interfaces: [IF-01]
        patterns:
          - {id: P1, name: 模擬の倉庫へ置く, links: ["FN-001→FN-003"], steps: [登録する], input: [数量 1], expected: [出荷指示のファイルが置き場に 1 つ]}
      - id: IT-02
        name: 受注の登録と確定
        kind: 画面
        fn: [FN-001]
        screens: [SC-01, SC-03]
        patterns:
          - {id: P1, name: 確定する, steps: [登録する], input: [数量 1], expected: [確定になる]}
"""
XT_LEVELS = """
    meta: {title: 外部結合テスト, renders_to: [{doc: DOC-T08, part: "1"}, {doc: DOC-T08, part: "2"}, {doc: DOC-T08, part: "3"}]}
    partners:
      - {interface: IF-01, environment: 相手の検証環境, window: 倉庫の受付, schedule: 2027-09 第 2 週, data: 架空の出荷指示 3 行, ready: 検証環境の口と鍵}
    items:
      - id: XT-01
        name: 出荷指示を倉庫管理システムへ送る
        interfaces: [IF-01]
        fn: [FN-003]
        precondition: 確定した受注 1 件
        patterns:
          - {id: P1, name: 倉庫へ届く, aspect: 正常, steps: [10 分を待つ], expected: [倉庫の取り込みの記録が 1 行]}
"""
ST_LEVELS = """
    meta: {title: 総合テスト, renders_to: [{doc: DOC-T10, part: "1"}, {doc: DOC-T10, part: "2"}]}
    items:
      - id: ST-01
        name: 電話の注文から出荷指示まで通す
        processes: [BP-01]
        patterns:
          - id: P1
            name: 受注が出荷指示まで進む
            outcomes: [BP-01#OC-1]
            steps:
              - {flow: BP-01-S01, step: 電話の注文を登録する, expected: [受注が確定し出荷指示が 1 件できる]}
"""
TEST_DIR = "40-テスト"


def _level_book(out, folder, doc, name, ext="html"):
    return out / TEST_DIR / folder / f"{doc}_{name}" / f"{doc}_{name}.{ext}"


def test_段は原本で決まる_結合テストの原本のシナリオは外部_IF_をまたいでも内部結合テスト仕様書に載る(tmp_path):
    """外部 IF をまたぐ IT（相手は模擬）も内部結合。外部結合テスト仕様書は external-tests.yaml だけから作る（2026-12-25 の決め）。"""
    files = {**DESIGN, "docs/02-design/06-tests/integration-tests.yaml": IT_LEVELS,
             "docs/02-design/06-tests/external-tests.yaml": XT_LEVELS, "docs/02-design/06-tests/system-tests.yaml": ST_LEVELS}
    root = make(tmp_path, files)
    out = root / "deliverables"
    res = render.render(root, out, today="2026-12-20", office_fit="off")
    assert res["errors"] == [], res["errors"]
    inner = _level_book(out, "42-内部結合テスト", "DOC-T03", "内部結合テスト仕様書").read_text(encoding="utf-8")
    outer = _level_book(out, "43-外部結合テスト", "DOC-T08", "外部結合テスト仕様書").read_text(encoding="utf-8")
    system = _level_book(out, "44-総合テスト", "DOC-T10", "総合テスト仕様書").read_text(encoding="utf-8")
    assert "注文から出荷指示まで（倉庫は模擬）" in inner and "受注の登録と確定" in inner
    assert "機能のつながりとの対応" in inner   # 4 章（it_links）
    assert "出荷指示を倉庫管理システムへ送る" in outer and "倉庫の受付" in outer and "2027-09 第 2 週" in outer
    assert "注文から出荷指示まで" not in outer and "受注の登録と確定" not in outer
    assert "電話の注文から出荷指示まで通す" in system and "BP-01-S01" in system
    ws = load_workbook(_level_book(out, "43-外部結合テスト", "DOC-T08", "外部結合テスト仕様書", "xlsx"))["3.パターンと期待値"]
    vals = [str(c.value) for row in ws.iter_rows() for c in row if c.value]
    assert "倉庫の取り込みの記録が 1 行" in " ".join(vals) and "相手の確認者" in vals and "確定になる" not in " ".join(vals)
    ws = load_workbook(_level_book(out, "44-総合テスト", "DOC-T10", "総合テスト仕様書", "xlsx"))["2.手順と期待値"]
    vals = [str(c.value) for row in ws.iter_rows() for c in row if c.value]
    assert "受注が確定し出荷指示が 1 件できる" in " ".join(vals) and "確認者" in vals


def test_段の仕様書の目録は段ごとの原本と章を持つ():
    import yaml
    cat = yaml.safe_load((pathlib.Path(DB.__file__).resolve().parents[1] / "docs/documents.yaml").read_text(encoding="utf-8"))
    docs = {d["id"]: d for d in cat["documents"]}

    def parts(i):
        return [(p.get("view"), p.get("expects") or []) for p in docs[i]["parts"]]
    assert [v for v, _ in parts("DOC-T03")] == ["it_scenarios", "it_patterns", "it_gherkin", "it_links"]
    assert [v for v, _ in parts("DOC-T08")] == ["xt_partners", "xt_scenarios", "xt_patterns", "xt_cover"]
    assert [v for v, _ in parts("DOC-T10")] == ["st_scenarios", "st_steps", "st_cover"]
    assert all("docs/02-design/06-tests/external-tests.yaml" in e for _, e in parts("DOC-T08"))
    assert all("docs/02-design/06-tests/system-tests.yaml" in e for _, e in parts("DOC-T10"))
    assert docs["DOC-T10"]["test_level"] == "総合テスト" and docs["DOC-T10"]["phase"] == "基本設計"
    assert {"integration-tests.yaml", "external-tests.yaml", "system-tests.yaml", "acceptance-tests.yaml"} <= set(cat["layout"]["docs/02-design"]["06-tests"])
    std = yaml.safe_load((pathlib.Path(DB.__file__).resolve().parents[1] / "templates/standards/deliverable-definitions.yaml").read_text(encoding="utf-8"))
    sd = {d["id"]: d for d in std["documents"]}
    assert [len(sd[i]["parts"]) for i in ("DOC-T03", "DOC-T08", "DOC-T10")] == [4, 4, 3]


def test_結合テストの原本の段の欄と_外部_IF_で段を振る道は無い():
    assert not hasattr(DB, "it_level") and not hasattr(DB, "view_level") and not hasattr(DB, "ALL_LEVELS")
    import yaml   # 空の原本も段の行を持たない（外部結合と総合は、それぞれの空の原本がある）
    blank = pathlib.Path(DB.__file__).resolve().parents[1] / "templates/blank/原本/docs/02-design/06-tests"
    its = yaml.safe_load((blank / "integration-tests.yaml").read_text(encoding="utf-8"))["items"]
    assert not any("level" in t for t in its)
    assert (blank / "external-tests.yaml").exists() and (blank / "system-tests.yaml").exists()


def test_前の版の形_外部結合の原本が無い案件は_外部_IF_を通る結合テストを外部結合テスト仕様書に載せる(tmp_path):
    """上げた途端に外部結合が内部結合に混ざらない（段を返す所は level_cover.scenario_levels の 1 つ）。"""
    root = make(tmp_path, {**DESIGN, "docs/02-design/06-tests/integration-tests.yaml": IT_LEVELS})
    out = root / "deliverables"
    res = render.render(root, out, today="2026-12-20", office_fit="off")
    assert res["errors"] == [], res["errors"]
    inner = _level_book(out, "42-内部結合テスト", "DOC-T03", "内部結合テスト仕様書").read_text(encoding="utf-8")
    outer = _level_book(out, "43-外部結合テスト", "DOC-T08", "外部結合テスト仕様書").read_text(encoding="utf-8")
    assert "注文から出荷指示まで（倉庫は模擬）" in outer and "注文から出荷指示まで（倉庫は模擬）" not in inner
    assert "受注の登録と確定" in inner and "受注の登録と確定" not in outer


# ---------------------------------------------------------------- 段の仕様書の版と状態（表紙・html の頭・改版履歴・一覧が同じ 1 つの決め方で出す）
def _approved_case(tmp_path, its):
    """結合テストの原本を its にした見本を commit し、spec/v1・req/v1 の承認のタグを打って作る。"""
    import subprocess
    tmp_path.mkdir(parents=True, exist_ok=True)
    root = make(tmp_path, {**DESIGN, "docs/02-design/06-tests/integration-tests.yaml": its})
    for a in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "v1"], ["tag", "spec/v1"], ["tag", "req/v1"]):
        subprocess.run(["git", "-C", str(root), "-c", "user.email=t@example.com", "-c", "user.name=t", *a], check=True, capture_output=True)
    out = root / "deliverables"
    render.render(root, out, today="2026-12-20", office_fit="off")
    return out


def _four_places(out, folder, doc, name):
    """(一覧の状態, 一覧の承認済みの版, html の頭の版, Excel の表紙の値, 改版履歴の版の並び)。"""
    ws = load_workbook(next(out.rglob("DOC-X01_*.xlsx")))["成果物一覧"]
    head, row = None, None
    for r in ws.iter_rows(values_only=True):
        if r and "状態" in [str(c) for c in r]:
            head = [str(c) for c in r]
        elif r and r[0] == doc:
            row = dict(zip(head, r))
    h = _level_book(out, folder, doc, name).read_text(encoding="utf-8")
    heads = sorted(set(re.findall(r"v\d+案?（(?:承認済|承認前|未着手)）", h)))
    wb = load_workbook(_level_book(out, folder, doc, name, "xlsx"))
    cover = [str(c.value) for r in wb["表紙"].iter_rows() for c in r if c.value is not None]
    revs = [str(r[0]) for r in wb["改版履歴"].iter_rows(min_row=4, values_only=True) if r and re.match(r"v\d", str(r[0] or ""))]   # 行が無い表は「—」の 1 行
    return row["状態"], row["承認済みの版"], heads, cover, revs


def test_段の仕様書の版と状態は_表紙と_html_の頭と改版履歴と一覧で同じ_書いてある_移し残し_0_本(tmp_path):
    """書いていない仕様書の表紙に「承認済」と出すと、客先に事実と違うことを伝える。状態は doc_version の 1 か所で決める。
    書いてある（内部結合: IT-02）・移し残し（外部結合: 前の版の形で外部結合に数えた IT-01）・0 本（外部結合: 外部 IF の IT が無い）。"""
    out = _approved_case(tmp_path / "a", IT_LEVELS)
    # 書いてある: 承認のタグから原本が変わっていないので承認済 v1
    st, ap, heads, cover, revs = _four_places(out, "42-内部結合テスト", "DOC-T03", "内部結合テスト仕様書")
    assert (st, ap, heads, revs) == ("承認済", "v1", ["v1（承認済）"], ["v1"]) and "v1" in cover
    # 移し残し: 外部結合の原本がまだ無い。作成中で、版は案。承認の版の行を出さない
    st, ap, heads, cover, revs = _four_places(out, "43-外部結合テスト", "DOC-T08", "外部結合テスト仕様書")
    assert (st, ap, heads, revs) == ("作成中", None, ["v2案（承認前）"], ["v2案"]) and "v2案" in cover and "v1" not in cover   # 次の版の案（spec/v1 の次）
    # 0 本: 外部 IF 一覧が承認の時から変わっていなくても未着手。承認の版の行も、承認前の行も出さない
    only_inner = IT_LEVELS.replace("        interfaces: [IF-01]\n", "")
    out = _approved_case(tmp_path / "b", only_inner)
    st, ap, heads, cover, revs = _four_places(out, "43-外部結合テスト", "DOC-T08", "外部結合テスト仕様書")
    assert (st, ap, heads, revs) == ("未着手", None, ["v2案（未着手）"], []) and "v1" not in cover


def test_設計の画面遷移図は_長い名前の箱が下の箱と重ならない():
    import design_figs
    import figure_lint
    long_ = "受注の内容を確かめて在庫を引き当てる画面（取引先ごとの例外があるときは、営業の担当が内容を確かめてから登録する）"
    items = [{"id": "SC-01", "name": "ログイン", "type": "ログイン・認証"}, {"id": "SC-02", "name": long_, "type": "検索と一覧", "to": ["SC-04"]},
             {"id": "SC-03", "name": "出荷の一覧", "type": "検索と一覧", "to": ["SC-04"]}, {"id": "SC-04", "name": "受注の登録", "type": "登録・更新"}]
    model = type("M", (), {"fr_screens": {}, "items": lambda self, kind: items if kind == "screens" else []})()
    for x in items:
        x["next"] = x.pop("to", [])
    html = design_figs.fig_design_screen_flow({"_design": model}, doc_id="DOC-D02")
    assert "取引先ごとの例外" in html
    assert figure_lint.lint_svg(html) == []
