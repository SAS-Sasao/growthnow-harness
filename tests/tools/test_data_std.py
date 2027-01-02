"""データ設計の標準（templates/standards/data.yaml・tools/data_std.py・spec_check の D9〜D15・gen_ddl・テーブル一覧と定義書）。

オーナー指摘 2026-12-21（設計チームを回す前）:「エンティティやカラムが明らかに少ない。受注のステータスは何で管理するの？」
「共通のカラムはどのテーブルでも持つべき」「履歴が必要なテーブルは絶対ある」「『受注の明細』はない、名詞にするべき」
「第 3 正規化まで考えるとテーブル数明確に足りなくね？」「ER 図の作図本当に出来る？」
"""
import pathlib
import re
import shutil
import subprocess
import sys

import pytest
import yaml

import data_std as DS
import gen_ddl
import spec_check
import test_spec_check as T

STD = DS.load_standard()
# DB で違う値（予約語・長さ）は、案件がその DB の値に直す。試験はここに固定した値で見て、案件の値に左右されない
FIXED = {"max_bytes": 63, "reserved_words": ["all", "column", "group", "order", "select", "table", "user", "when", "where"]}


@pytest.fixture(autouse=True)
def fixed_names(tmp_path_factory, monkeypatch):
    std = DS.load_standard()
    std["naming"]["table"].update(FIXED)
    at = tmp_path_factory.mktemp("std") / "data.yaml"
    at.write_text(yaml.safe_dump(std, allow_unicode=True), encoding="utf-8")
    monkeypatch.setattr(DS, "STANDARD", at)
COMMON = [c["column"] for c in STD["common_columns"]]

ORDER = {"id": "EN-001", "name": "受注ヘッダ", "table": "order_header", "concept": "CE-012", "history": {"way": "履歴テーブル"},
         "attributes": [{"name": "受注番号", "column": "order_no", "type": "string(20)", "pk": True},
                        {"name": "医療機関", "column": "customer_code", "type": "string(10)", "required": True, "fk": "EN-003.customer_code"},
                        {"name": "受注日", "column": "order_date", "type": "date", "required": True},
                        {"name": "状態", "column": "status", "type": "enum(登録,確定,保留,取消)", "required": True},
                        {"name": "合計金額", "column": "total_amount", "type": "decimal(12,0)", "required": True}]}
LINE = {"id": "EN-002", "name": "受注明細", "table": "order_detail", "concept": "CE-013", "history": {"way": "履歴テーブル"},
        "attributes": [{"name": "受注番号", "column": "order_no", "type": "string(20)", "pk": True, "fk": "EN-001.order_no"},
                       {"name": "行番号", "column": "line_no", "type": "integer", "pk": True},
                       {"name": "商品", "column": "item_code", "type": "string(13)", "required": True, "fk": "EN-004.item_code"},
                       {"name": "数量", "column": "qty", "type": "integer", "required": True},
                       {"name": "単価", "column": "unit_price", "type": "decimal(10,0)", "required": True}]}
CUSTOMER = {"id": "EN-003", "name": "医療機関", "table": "medical_institution", "concept": "CE-003", "history": {"way": "履歴テーブル"},
            "attributes": [{"name": "医療機関コード", "column": "customer_code", "type": "string(10)", "pk": True},
                           {"name": "名前", "column": "name", "type": "string(60)", "required": True},
                           {"name": "与信限度", "column": "credit_limit", "type": "decimal(12,0)", "required": True}]}
ITEM = {"id": "EN-004", "name": "商品", "table": "product", "concept": "CE-008", "history": {"way": "履歴テーブル"},
        "attributes": [{"name": "商品コード", "column": "item_code", "type": "string(13)", "pk": True},
                       {"name": "名前", "column": "name", "type": "string(60)", "required": True},
                       {"name": "標準単価", "column": "list_price", "type": "decimal(10,0)", "required": True}]}
PRICE = {"id": "EN-005", "name": "契約単価", "table": "contract_price", "concept": "CE-009",
         "history": {"way": "版の行", "columns": ["valid_from", "valid_to"]},
         "attributes": [{"name": "医療機関", "column": "customer_code", "type": "string(10)", "pk": True, "fk": "EN-003.customer_code"},
                        {"name": "商品", "column": "item_code", "type": "string(13)", "pk": True, "fk": "EN-004.item_code"},
                        {"name": "適用開始日", "column": "valid_from", "type": "date", "pk": True},
                        {"name": "適用終了日", "column": "valid_to", "type": "date"},
                        {"name": "単価", "column": "unit_price", "type": "decimal(10,0)", "required": True}]}
DM = """
areas:
  - {id: DA-01, name: 取引先, kind: マスタ}
  - {id: DA-03, name: 品目, kind: マスタ}
  - {id: DA-04, name: 受注, kind: トランザクション}
items:
  - {id: CE-003, name: 医療機関, area: DA-01, uses: [{process: BP-01, ops: R}]}
  - {id: CE-008, name: 商品, area: DA-03, uses: [{process: BP-01, ops: R}]}
  - {id: CE-009, name: 契約の単価, area: DA-03, uses: [{process: BP-01, ops: R}]}
  - {id: CE-012, name: 受注, area: DA-04, uses: [{process: BP-01, ops: CRU}]}
  - {id: CE-013, name: 受注の明細, area: DA-04, uses: [{process: BP-01, ops: CRU}]}
"""
BR = """
processes:
  - id: BP-01
    name: 受注
    states:
      of: 受注
      order: [登録, 保留, 確定, 取消]
      transitions: [{from: （始まり）, to: 登録}, {from: 登録, to: 確定}]
items:
  - {id: BR-001, target_roles: [SH-01], process: BP-01, requests: [RQ-001], system_scope: [{step: 登録, by: システム}]}
"""
GOOD = [ORDER, LINE, CUSTOMER, ITEM, PRICE]


def _root(tmp_path, ents=None, dm=DM, br=BR, crud=None):
    files = dict(T.OK_REQ)
    files[T.R("data-model.yaml")] = dm
    files[T.R("business-requirements.yaml")] = br
    for e in (GOOD if ents is None else ents):
        files[f"specs/design/main/entities/{e['id']}.yaml"] = yaml.safe_dump(e, allow_unicode=True, sort_keys=False)
    if crud is not None:
        files["docs/02-design/04-data/crud.yaml"] = yaml.safe_dump(crud, allow_unicode=True, sort_keys=False)
    return T.make(tmp_path, files)


def _d(root, release=None):
    rep = spec_check.run(root, release, False)
    return [i for i in rep.items if re.fullmatch(r"D(9|1[0-5])", i["code"])]


def _swap(e, **kw):
    return {**e, **kw}


def test_標準の形_共通カラム_履歴の持ち方_規模の目安に根拠():
    assert COMMON == ["created_at", "created_by", "created_program", "updated_at", "updated_by", "updated_program", "version"]
    names = [c["name"] for c in STD["common_columns"]]
    assert names[:6] == ["作成日時", "作成者", "作成プログラム", "更新日時", "更新者", "更新プログラム"] and names[6] == "版"
    assert "楽観ロック" in STD["common_columns"][6]["purpose"]
    assert STD["history"]["ways"] == ["履歴テーブル", "版の行", "持たない"]
    for k, v in STD["size"]["min_attributes"].items():
        assert v["basis"].startswith("仮。"), k      # 根拠の無い数字は「仮」
    assert "…" not in yaml.safe_dump(STD, allow_unicode=True)


def test_そろった設計は_D9_から_D15_が出ない(tmp_path):
    root = _root(tmp_path)
    assert _d(root) == [] and _d(root, "spec") == []


def test_DDL_は全テーブルに共通カラムを足し_履歴テーブルを作る():
    sql = gen_ddl.generate(GOOD)
    for t in ("order_header", "order_detail", "medical_institution", "product", "contract_price"):
        body = re.search(rf"CREATE TABLE {t} \((.*?)\n\);", sql, re.S).group(1)
        for c in COMMON:
            assert re.search(rf"^  {c} ", body, re.M), (t, c)
    assert "created_at timestamptz NOT NULL DEFAULT now()" in sql and "version integer NOT NULL DEFAULT 1" in sql
    h = re.search(r"CREATE TABLE order_header_history \((.*?)\n\);", sql, re.S).group(1)
    assert "history_no bigint GENERATED ALWAYS AS IDENTITY" in h and "PRIMARY KEY (history_no)" in h
    assert "CHECK (operation IN ('登録', '更新', '削除'))" in h and "FOREIGN KEY" not in h and "order_no varchar(20) NOT NULL" in h
    assert "CREATE INDEX order_header_history_key ON order_header_history (order_no);" in sql
    assert "contract_price_history" not in sql                 # 版の行は履歴テーブルを作らない
    assert "COMMENT ON TABLE order_header_history IS '受注ヘッダ履歴';" in sql


def test_D9_共通カラムを属性に書くと二重_外すなら理由(tmp_path):
    e = _swap(ORDER, attributes=ORDER["attributes"] + [{"name": "登録日時", "column": "created_at", "type": "timestamp", "required": True}])
    f = _swap(ITEM, common_omit=["version", "nothing"])
    got = _d(_root(tmp_path, [e, LINE, CUSTOMER, f, PRICE]))
    d9 = [(i["level"], i["msg"]) for i in got if i["code"] == "D9"]
    assert any(lv == "warn" and "created_at" in m and "属性から消す" in m for lv, m in d9)
    assert any(lv == "error" and "nothing" in m for lv, m in d9) and any(lv == "error" and "理由" in m for lv, m in d9)
    assert sum(1 for c in DS.physical_attributes(e, STD) if c["column"] == "created_at") == 1   # DDL で二重にしない


def test_D10_履歴の持ち方が無い_持たない理由が無い_版の行の列が無い(tmp_path):
    no = {k: v for k, v in ORDER.items() if k != "history"}
    item = _swap(ITEM, history={"way": "持たない"})
    price = _swap(PRICE, history={"way": "版の行", "columns": ["valid_to", "valid_from"]})
    root = _root(tmp_path, [no, LINE, CUSTOMER, item, price])
    d10 = [(i["level"], i["where"], i["msg"]) for i in _d(root) if i["code"] == "D10"]
    assert any(lv == "warn" and "EN-001" in m and "トランザクション" in m and "追えない" in m for lv, _, m in d10)
    assert any(lv == "error" and "EN-004" in m and "理由" in m for lv, _, m in d10)
    assert any(lv == "error" and "EN-005" in m and "主キー" in m for lv, _, m in d10)
    assert any(i["level"] == "error" and i["code"] == "D10" and "EN-001" in i["msg"] for i in _d(root, "spec"))   # 設計の承認では止める


def test_D11_の_で繋いだテーブル名は止め_明細はヘッダの名前に明細(tmp_path):
    line = _swap(LINE, name="受注の明細")
    root = _root(tmp_path, [ORDER, line, CUSTOMER, ITEM, PRICE])
    d11 = [i for i in _d(root) if i["code"] == "D11"]
    assert any(i["level"] == "error" and "受注の明細" in i["msg"] and "案: 受注明細" in i["msg"] for i in d11)
    (tmp_path / "b").mkdir()
    root = _root(tmp_path / "b", [ORDER, _swap(LINE, name="受注行"), CUSTOMER, ITEM, PRICE])
    d11 = [i for i in _d(root) if i["code"] == "D11"]
    assert [i["level"] for i in d11] == ["info"] and "案: 受注明細" in d11[0]["msg"]   # ヘッダが「受注ヘッダ」でも明細は「受注明細」
    assert DS._detail_parent(PRICE, {e["id"]: e for e in GOOD}) is None             # 2 つのマスタを結ぶ表は明細でない


def test_D11_明細を持つ表は名前にヘッダ_明細の無い表には付けない(tmp_path):
    got = _d(_root(tmp_path, [_swap(ORDER, name="受注"), LINE, CUSTOMER, _swap(ITEM, name="商品ヘッダ"), PRICE]))
    head = {i["msg"].split("（")[0]: i for i in got if i.get("rule") == "D11.ヘッダ"}
    assert set(head) == {"EN-001", "EN-004"}
    assert head["EN-001"]["level"] == "warn" and head["EN-001"]["priority"] == "中"
    assert "名前は「受注ヘッダ」にする" in head["EN-001"]["msg"]
    assert "名前は「商品」にする" in head["EN-004"]["msg"]
    assert any(i["level"] == "error" for i in _d(_root(tmp_path, [_swap(ORDER, name="受注"), LINE, CUSTOMER, ITEM, PRICE]), "spec")
               if i.get("rule") == "D11.ヘッダ")


def test_D11_主キーが親を指さなくても_同じ名前の親と明細はヘッダと明細(tmp_path):
    line = _swap(LINE, attributes=[{"name": "明細番号", "column": "line_id", "type": "integer", "pk": True},
                                   {"name": "受注番号", "column": "order_no", "type": "string(20)", "required": True, "fk": "EN-001.order_no"}])
    got = _d(_root(tmp_path, [_swap(ORDER, name="受注"), line, CUSTOMER, ITEM, PRICE]))
    assert [i["msg"].split("（")[0] for i in got if i.get("rule") == "D11.ヘッダ"] == ["EN-001"]


def test_ヘッダを付けても概念と業務の状態と用語の突き合わせは変わらない():
    assert DS.base_name("受注ヘッダ") == "受注" and DS.base_name("受注") == "受注" and DS.base_name("ヘッダ") == "ヘッダ"
    ents = {e["id"]: e for e in GOOD}
    assert DS._is_known("受注", DS._known_names(ents))
    assert DS._entity_by_ref(ents, "受注")["id"] == "EN-001"


def _tbl(tmp_path, ents, release=None):
    """D11.物理名（テーブルの物理名の決まり）の指摘を {エンティティ ID: 指摘} で返す。"""
    return {i["msg"].split("（")[0]: i for i in _d(_root(tmp_path, ents), release) if i.get("rule") == "D11.物理名"}


def test_命名規則表は標準のファイルにあり_決まりと例と予約語を持つ():
    rule = STD["naming"]["table"]
    assert rule["header_suffix"] == "_header" and rule["detail_suffix"] == "_detail"
    assert rule["reserved_words"] and all(w == w.lower() for w in rule["reserved_words"]) and rule["max_bytes"] > 0      # 中身は DB で違う
    rows = rule["rules"]
    assert all(r["item"] and r["rule"] and r["example"] for r in rows)
    assert {"論理名", "文字種", "単数", "区切り", "ヘッダと明細", "略語", "予約語", "論理名との対応"} <= {r["item"] for r in rows}


def test_D11_物理名が決まりに合えば出ない_table_の無いエンティティは見ない(tmp_path):
    assert _tbl(tmp_path, GOOD) == {}
    (tmp_path / "b").mkdir()
    assert _tbl(tmp_path / "b", [{k: v for k, v in e.items() if k != "table"} for e in GOOD]) == {}


@pytest.mark.parametrize("name,table,why,want", [
    ("商品", "Product", "英小文字", "product"),
    ("商品", "sales-product", "英小文字", "sales_product"),
    ("商品", "productMaster", "英小文字", "product_master"),
    ("商品", "products", "単数形", "product"),
    ("商品", "product_categories", "単数形", "product_category"),
    ("商品", "m_product", "種類の接頭辞", "product"),
    ("商品", "prod", "略さない", "product"),
    ("商品", "order", "予約語", ""),
    ("商品", "product_header", "_header を付けない", "product"),
])
def test_D11_物理名の文字種_単数_接頭辞_略語_予約語_接尾(tmp_path, name, table, why, want):
    got = _tbl(tmp_path, [ORDER, LINE, CUSTOMER, _swap(ITEM, name=name, table=table), PRICE])
    assert set(got) == {"EN-004"}, got
    msg = got["EN-004"]["msg"]
    assert f"「{table}」" in msg and why in msg
    if want:
        assert f"（案: {want}）" in msg
    else:
        assert "案:" not in msg


@pytest.mark.parametrize("table", ["status", "shipping_address", "business_process", "sales", "outbound_queue", "sales_order"])
def test_D11_物理名の単数形は_s_で終わる単数の語を複数形にしない(tmp_path, table):
    assert _tbl(tmp_path, [ORDER, LINE, CUSTOMER, _swap(ITEM, table=table), PRICE]) == {}


def test_D11_ヘッダと明細の物理名は_header_と_detail(tmp_path):
    got = _tbl(tmp_path, [_swap(ORDER, table="orders"), _swap(LINE, table="order_lines"), CUSTOMER, ITEM, PRICE])
    assert set(got) == {"EN-001", "EN-002"}
    assert "（案: order_header）" in got["EN-001"]["msg"] and "（案: order_detail）" in got["EN-002"]["msg"]
    # 論理名を直す前（ヘッダの無い「受注」）でも、明細を持つ表の物理名は _header
    (tmp_path / "b").mkdir()
    got = _tbl(tmp_path / "b", [_swap(ORDER, name="受注", table="order"), LINE, CUSTOMER, ITEM, PRICE])
    assert "（案: order_header）" in got["EN-001"]["msg"]


def test_D11_主キーの形だけでは_物理名に_detail_を求めない(tmp_path):
    """版の行のマスタ（親のキー + 適用開始）や受付の記録は、主キーが明細と同じ形でも、論理名が明細でなければ _detail は要らない。"""
    price = {"id": "EN-006", "name": "標準単価", "table": "standard_price", "concept": "CE-008",
             "history": {"way": "版の行", "columns": ["valid_from", "valid_to"]},
             "attributes": [{"name": "商品", "column": "item_code", "type": "string(13)", "pk": True, "fk": "EN-004.item_code"},
                            {"name": "適用開始日", "column": "valid_from", "type": "date", "pk": True},
                            {"name": "適用終了日", "column": "valid_to", "type": "date"},
                            {"name": "単価", "column": "unit_price", "type": "decimal(10,0)", "required": True}]}
    assert _tbl(tmp_path, GOOD + [price]) == {}


def test_D11_明細の物理名はヘッダと対にする(tmp_path):
    got = _tbl(tmp_path, [ORDER, _swap(LINE, table="sales_detail"), CUSTOMER, ITEM, PRICE])
    assert set(got) == {"EN-002"}
    assert "order_header" in got["EN-002"]["msg"] and "（案: order_detail）" in got["EN-002"]["msg"]


def test_D11_物理名の重なりは常にエラー_論理名と_1_対_1(tmp_path):
    got = _tbl(tmp_path, [ORDER, LINE, CUSTOMER, _swap(ITEM, table="medical_institution"), PRICE])
    assert got["EN-004"]["level"] == "error" and "EN-003" in got["EN-004"]["msg"]
    (tmp_path / "b").mkdir()
    got = _tbl(tmp_path / "b", [ORDER, LINE, CUSTOMER, _swap(ITEM, table="order_header_history"), PRICE])
    assert got["EN-004"]["level"] == "error" and "履歴" in got["EN-004"]["msg"]


def test_D11_物理名は中の警告で_設計の承認ではエラー(tmp_path):
    ents = [ORDER, LINE, CUSTOMER, _swap(ITEM, table="products"), PRICE]
    got = _tbl(tmp_path, ents)["EN-004"]
    assert (got["level"], got["priority"]) == ("warn", "中")
    assert _tbl(tmp_path, ents, "spec")["EN-004"]["level"] == "error"


def _item(tmp_path, table, name="商品"):
    return _tbl(tmp_path, [ORDER, LINE, CUSTOMER, _swap(ITEM, name=name, table=table), PRICE]).get("EN-004")


@pytest.mark.parametrize("order,line,want_order,want_line", [
    ("order_hdr", "order_dtl", "order_header", "order_detail"),
    ("order_header_tbl", "order_det", "order_header", "order_detail"),
    ("order_header", "order_items", None, "order_detail"),
    ("order_header", "order_item", None, "order_detail"),
    ("order_header", "order_rows", None, "order_detail"),
    ("order_header", "order_row", None, "order_detail"),
])
def test_D11_略語を展開してから接尾を見る_明細の言い換えは_detail_にする(tmp_path, order, line, want_order, want_line):
    got = _tbl(tmp_path, [_swap(ORDER, table=order), _swap(LINE, table=line), CUSTOMER, ITEM, PRICE])
    assert f"（案: {want_line}）" in got["EN-002"]["msg"], got["EN-002"]["msg"]
    if want_order:
        assert f"（案: {want_order}）" in got["EN-001"]["msg"] and "末尾を" not in got["EN-001"]["msg"]
    else:
        assert "EN-001" not in got


def test_D11_明細の無い表の_header_は予約語と言わない(tmp_path):
    msg = _item(tmp_path, "order_header")["msg"]
    assert "論理名がヘッダでも明細でもない表に _header を付けない" in msg and "予約語" not in msg and "案:" not in msg
    (tmp_path / "b").mkdir()
    msg = _item(tmp_path / "b", "order_header", name="商品ヘッダ")["msg"]
    assert "明細が無いので _header を付けない（論理名の直しは D11.ヘッダ）" in msg and "予約語" not in msg and "案:" not in msg


@pytest.mark.parametrize("table", ["lens", "diagnosis", "alias", "virus", "census", "focus", "thesis", "chassis", "species",
                                   "headquarters", "statistics", "analytics", "goods", "warehouse", "database", "order_history_note"])
def test_D11_単数の語を複数形にしない(tmp_path, table):
    assert _item(tmp_path, table) is None


@pytest.mark.parametrize("table,want", [
    ("shelves", "shelf"), ("analyses", "analysis"), ("diagnoses", "diagnosis"), ("people", "person"), ("children", "child"),
    ("criteria", "criterion"), ("indices", "index"), ("caches", "cache"), ("statuses", "status"), ("aliases", "alias"),
    ("lenses", "lens"), ("warehouses", "warehouse"), ("clinics", "clinic"), ("addresses", "address"), ("menus", "menu"),
    ("sales_skus", "sales_sku"),
])
def test_D11_不規則な複数形の案(tmp_path, table, want):
    assert f"（案: {want}）" in _item(tmp_path, table)["msg"]


@pytest.mark.parametrize("table", ["mst", "hdr", "header", "2024_product", "商品"])
def test_D11_直した名前を作れないときは案を付けない(tmp_path, table):
    got = _tbl(tmp_path, [_swap(ORDER, table=table), LINE, CUSTOMER, ITEM, PRICE])["EN-001"]
    assert "案:" not in got["msg"], got["msg"]


@pytest.mark.parametrize("name,table,want", [
    ("税区分", "tax_categories", "tax_type"), ("販売許可種別", "license_types", "license_kind"),
    ("医療機器分類", "device_classes", "device_category"), ("受付記録", "idempotency_records", "idempotency_log"),
    ("ジョブ記録", "job_run", "job_log"), ("税区分", "tax", "tax_type"),
])
def test_D11_区分_種別_分類_記録の語はそろえる(tmp_path, name, table, want):
    assert f"（案: {want}）" in _item(tmp_path, table, name=name)["msg"]


def test_D11_明細の下の表は親の物理名に語を足す形でよい(tmp_path):
    lot = {"id": "EN-006", "name": "受注明細ロット", "table": "order_detail_lot", "concept": "CE-013",
           "attributes": [{"name": "受注番号", "column": "order_no", "type": "string(20)", "pk": True, "fk": "EN-002.order_no"},
                          {"name": "行番号", "column": "line_no", "type": "integer", "pk": True, "fk": "EN-002.line_no"},
                          {"name": "ロット番号", "column": "lot_no", "type": "string(20)", "pk": True}]}
    assert _tbl(tmp_path, GOOD + [lot]) == {}


def test_D11_長すぎる名前と大文字小文字だけ違う重なりはエラー(tmp_path):
    long = "a" * 47                                            # 本体は 63 バイト以内だが _history_operation_ck を足すと越える
    got = _item(tmp_path, long)
    assert got["level"] == "error" and "63 バイト" in got["msg"] and f"{long}_history_operation_ck" in got["msg"]
    (tmp_path / "b").mkdir()
    assert _item(tmp_path / "b", "a" * 40) is None
    (tmp_path / "c").mkdir()
    rows = [i for i in _d(_root(tmp_path / "c", [ORDER, LINE, CUSTOMER, _swap(ITEM, table="Medical_Institution"), PRICE]))
            if i.get("rule") == "D11.物理名"]
    assert any(i["level"] == "error" and "EN-003" in i["msg"] for i in rows)


def test_D11_物理名の残す理由は_code_D11_と_about_で書く(tmp_path):
    ents = [ORDER, LINE, CUSTOMER, _swap(ITEM, table="products"), PRICE]
    root = _root(tmp_path, ents)
    row = {"code": "D11", "where": "specs/design/main/entities/EN-004.yaml", "about": "物理名", "reason": "相手の仕組みに合わせる",
           "approved_by": "設計の担当", "until": "2099-12-31"}
    path = root / "docs/00-project/check-waivers.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"waivers": [row]}, allow_unicode=True), encoding="utf-8")
    rep = spec_check.run(root, "spec", False)
    assert [i["level"] for i in rep.items if i.get("rule") == "D11.物理名"] == ["warn"]
    path.write_text(yaml.safe_dump({"waivers": [{**row, "code": "D11.物理名"}]}, allow_unicode=True), encoding="utf-8")
    rep = spec_check.run(root, "spec", False)
    assert any(i["code"] == "C3" for i in rep.items)
    assert [i["level"] for i in rep.items if i.get("rule") == "D11.物理名"] == ["error"]


def test_D12_概念のエンティティと業務の状態から抜けを出す(tmp_path):
    order = _swap(ORDER, attributes=[a if a["name"] != "状態" else {**a, "type": "enum(登録,確定)"} for a in ORDER["attributes"]])
    root = _root(tmp_path, [order, CUSTOMER, ITEM, _swap(PRICE, concept=None)])
    d12 = [i["msg"] for i in _d(root) if i["code"] == "D12"]
    assert any("CE-013" in m and "論理のエンティティが無い" in m for m in d12)
    assert any("EN-005" in m and "concept" in m and "CE-009" in m for m in d12)     # 名前の同じ概念のエンティティを案に
    assert any("保留・取消" in m and "BP-01" in m for m in d12)                    # 状態の列の値が業務の状態を覆わない
    d15 = [i["msg"] for i in _d(root) if i["code"] == "D15"]
    assert any("BP-01" in m and "受注の明細（CE-013）" in m for m in d15)
    (tmp_path / "b").mkdir()
    root = _root(tmp_path / "b", [order, CUSTOMER, ITEM, PRICE],
                 crud={"items": [], "concepts_excluded": [{"id": "CE-013", "reason": "明細は受注の中の並びで持つ（試し）"}]})
    assert not any("CE-013" in i["msg"] for i in _d(root) if i["code"] in ("D12", "D15"))
    (tmp_path / "c").mkdir()
    br = BR.replace("of: 受注", "of: 請求")
    assert any("「請求」に当たるエンティティが無い" in i["msg"] for i in _d(_root(tmp_path / "c", br=br)) if i["code"] == "D12")


def test_D13_繰り返しの列とマスタの属性の写し(tmp_path):
    order = _swap(ORDER, attributes=ORDER["attributes"] + [
        {"name": "商品1", "column": "item_code1", "type": "string(13)"}, {"name": "商品2", "column": "item_code2", "type": "string(13)"},
        {"name": "医療機関名", "column": "customer_name", "type": "string(60)"}])
    line = _swap(LINE, attributes=LINE["attributes"] + [{"name": "商品名", "column": "item_name", "type": "string(60)", "snapshot": "受注の時点の名前を帳票に残す"}])
    d13 = [i["msg"] for i in _d(_root(tmp_path, [order, line, CUSTOMER, ITEM, PRICE])) if i["code"] == "D13"]
    assert any("item_code1・item_code2" in m and "第 1 正規形" in m for m in d13)
    assert any("医療機関名" in m and "EN-003" in m and "第 3 正規形" in m for m in d13)
    assert not any("商品名" in m for m in d13)                                  # snapshot に理由があれば写してよい


def test_D14_主キー_外部キーの先_孤立(tmp_path):
    item = _swap(ITEM, attributes=[{**a, "pk": False} for a in ITEM["attributes"]])
    line = _swap(LINE, attributes=LINE["attributes"] + [{"name": "倉庫", "column": "wh", "type": "string(4)", "fk": "EN-009.wh"},
                                                        {"name": "得意先", "column": "cust", "type": "string(10)", "fk": "EN-003.nothing"}])
    lone = {"id": "EN-006", "name": "お知らせ", "table": "notice", "concept": "CE-003", "history": {"way": "持たない", "reason": "直さない"},
            "attributes": [{"name": "お知らせ番号", "column": "notice_no", "type": "integer", "pk": True}]}
    d14 = [(i["level"], i["msg"]) for i in _d(_root(tmp_path, [ORDER, line, CUSTOMER, item, PRICE, lone])) if i["code"] == "D14"]
    assert ("error", "EN-004（商品）に主キー（pk）が無い（ER 図とテーブルの定義が書けない）") in d14
    assert any(lv == "error" and "EN-009" in m for lv, m in d14) and any(lv == "error" and "EN-003.nothing" in m for lv, m in d14)
    assert any(lv == "warn" and "EN-006" in m and "孤立" in m for lv, m in d14)
    (tmp_path / "b").mkdir()
    ok = [i for i in _d(_root(tmp_path / "b", GOOD + [_swap(lone, standalone="画面のお知らせだけで、ほかのデータを指さない")])) if i["code"] == "D14"]
    assert ok == []


def test_D15_属性の少ないトランザクションは仮の目安で情報(tmp_path):
    ship = {"id": "EN-007", "name": "出荷実績", "table": "shipment", "kind": "トランザクション", "history": {"way": "履歴テーブル"},
            "attributes": [{"name": "受注番号", "column": "order_no", "type": "string(20)", "pk": True, "fk": "EN-001.order_no"},
                           {"name": "出荷日", "column": "ship_date", "type": "date", "required": True}]}
    d15 = [i for i in _d(_root(tmp_path, GOOD + [ship])) if i["code"] == "D15"]
    assert len(d15) == 1 and d15[0]["level"] == "info" and "2 個" in d15[0]["msg"] and "仮。" in d15[0]["msg"]


def test_ER_図は論理も物理も描け_物理の表と定義書に共通の列と履歴テーブルが出る(tmp_path):
    import design_books as DB
    import design_figs as DF
    import diagrams as dg
    from test_diagrams import _check_fig
    root = _root(tmp_path)
    cat = yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))
    m = DB.Model(root, cat, {"business": "main"})
    assert len(m.entities) == 5
    for kind in ("er", "er_physical"):
        for of in DF.er_targets(kind, {"_design": m}):
            fig = dg.render_figure(kind, {"_design": m}, doc_id="T", of=of)
            _check_fig(fig)
            assert "…" not in fig and "描けない" not in fig
    phys = re.sub(r"\s+", "", re.sub(r"<[^>]+>", " ", dg.render_figure("er_physical", {"_design": m}, doc_id="T", of="DA-04")))
    assert "どのテーブルにも付く共通の列・履歴テーブルは、テーブル定義書にある" in phys and "作成日時" not in phys
    cols, rows, note = DB.view_rows(m, "tables")
    by = {r[1]: r for r in rows}
    assert by["order_header"][4] == str(5 + len(COMMON)) and by["order_header_history"][2] == "受注ヘッダ履歴" and by["order_header_history"][5] == "history_no"
    assert "contract_price_history" not in by and "共通の列 7 個" in note


def test_data_rows_は要件からデータへの落とし込みの行を返し_D12_と同じ判定(tmp_path):
    rep = spec_check.Report()
    rows = DS.data_rows(spec_check.Repo(_root(tmp_path), rep))
    ents = {r["source"]: r for r in rows if r["kind"] == "エンティティ"}
    assert set(ents) == {"CE-003", "CE-008", "CE-009", "CE-012", "CE-013"} and all(r["ok"] for r in rows)
    assert ents["CE-013"]["to"] == ["EN-002"]
    st = next(r for r in rows if r["kind"] == "状態の列")
    assert st["source"] == "BP-01" and st["to"] == ["EN-001.status"] and st["need"].startswith("受注の状態（登録・保留・確定・取消）")
    (tmp_path / "b").mkdir()
    order = _swap(ORDER, attributes=[a if a["name"] != "状態" else {**a, "type": "enum(登録,確定)"} for a in ORDER["attributes"]])
    repo = spec_check.Repo(_root(tmp_path / "b", [order, CUSTOMER, ITEM, PRICE]), spec_check.Report())
    bad = {(r["kind"], r["source"]): r for r in DS.data_rows(repo) if not r["ok"]}
    assert set(bad) == {("エンティティ", "CE-013"), ("状態の列", "BP-01")}
    assert bad[("状態の列", "BP-01")]["note"] == "値に無い状態: 保留・取消"
    rep = spec_check.Report()
    DS.check(repo, rep)
    assert {i["msg"] for i in rep.items if i["code"] == "D12"} >= {r["msg"] for r in bad.values()}


# ---------------------------------------------------------------- D25 時期で変わる値の適用期間（オーナー承認 2026-12-22）
TAX = {"id": "EN-009", "name": "税区分", "table": "tax_type", "kind": "コード", "history": {"way": "持たない", "reason": "行は直さない"},
       "standalone": "試し", "attributes": [{"name": "税区分コード", "column": "tax_code", "type": "string(4)", "pk": True},
                                          {"name": "税率", "column": "tax_rate", "type": "decimal(4,1)", "required": True}]}


def _d25(tmp_path, e, release=None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    rep = spec_check.run(_root(tmp_path, GOOD + [e]), release, False)
    return [i for i in rep.items if i["code"] == "D25" and i["where"].endswith("EN-009.yaml")]   # 雛形の商品の標準単価は別に出る


def test_D25_税率を持つマスタに適用期間が無いと設計の承認で止める(tmp_path):
    got = _d25(tmp_path / "a", TAX)
    assert len(got) == 1 and got[0]["level"] == "warn" and "税率" in got[0]["msg"] and "適用期間" in got[0]["msg"]
    assert _d25(tmp_path / "b", TAX, "spec")[0]["level"] == "error"


def test_D25_版の行_開始日と終了日_改定しない理由があれば言わない(tmp_path):
    ver = _swap(TAX, history={"way": "版の行", "columns": ["valid_from", "valid_to"]},
                attributes=TAX["attributes"] + [{"name": "適用開始日", "column": "valid_from", "type": "date", "pk": True},
                                                {"name": "適用終了日", "column": "valid_to", "type": "date"}])
    assert _d25(tmp_path / "a", ver) == []
    dated = _swap(TAX, attributes=TAX["attributes"] + [{"name": "適用開始日", "column": "valid_from", "type": "date"},
                                                       {"name": "適用終了日", "column": "valid_to", "type": "date"}])
    assert _d25(tmp_path / "b", dated) == []
    one = _swap(TAX, attributes=TAX["attributes"] + [{"name": "適用開始日", "column": "valid_from", "type": "date"}])
    assert len(_d25(tmp_path / "c", one)) == 1                                  # 終了日が無い
    fixed = _swap(TAX, attributes=[TAX["attributes"][0], {**TAX["attributes"][1], "fixed_reason": "試しで改定しない"}])
    assert _d25(tmp_path / "d", fixed) == []


def test_D25_伝票の写しと取引の単価は見ない(tmp_path):
    tran = _swap(TAX, kind="トランザクション")
    assert _d25(tmp_path / "a", tran) == []
    snap = _swap(TAX, attributes=[TAX["attributes"][0], {**TAX["attributes"][1], "snapshot": "取引の時点の率"}])
    assert _d25(tmp_path / "b", snap) == []


def test_DB_の値に直した案件でも_ここの試験は通る(tmp_path):
    """PostgreSQL のほかの DB の案件は、標準の予約語と長さを直す。試験が配った値を決め打ちしていると、その案件の CI が落ちて進めなくなる。"""
    home, root = pathlib.Path(DS.HERE), tmp_path / "case"
    for name in ("tools", "templates", "docs", ".claude", "tests/tools"):
        shutil.copytree(home / name, root / name, ignore=shutil.ignore_patterns("node_modules", "__pycache__", "state", "worktrees"), symlinks=True)
    shutil.copy(home / "pyproject.toml", root)                # 道具の置き場所の設定（pythonpath）
    at = root / "templates/standards/data.yaml"
    text, n = re.subn(r"reserved_words: \[[^\]]*\]", "reserved_words: [access, comment, number, rowid]", at.read_text(encoding="utf-8"))
    text, m = re.subn(r"max_bytes: \d+", "max_bytes: 128", text)
    assert (n, m) == (1, 1)
    at.write_text(text, encoding="utf-8")
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/tools/test_data_std.py", "-k",
                        "(長すぎる or 予約語 or 命名規則表) and not DB_の値"], cwd=root, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout[-3000:] + p.stderr[-500:]

