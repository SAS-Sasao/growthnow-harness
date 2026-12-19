import pathlib

import gen_ddl


def test_外部キーの先を先に作り_enum_は_CHECK_になる():
    ents = [
        {"id": "EN-002", "name": "受注", "table": "orders", "attributes": [
            {"name": "受注番号", "column": "order_no", "type": "string(20)", "pk": True},
            {"name": "医療機関", "column": "facility_code", "type": "string(10)", "required": True, "fk": "EN-001.facility_code"},
            {"name": "状態", "column": "status", "type": "enum(登録,確定)", "required": True}]},
        {"id": "EN-001", "name": "医療機関", "table": "facilities", "tenant": True, "attributes": [
            {"name": "医療機関コード", "column": "facility_code", "type": "string(10)", "pk": True}]},
    ]
    sql = gen_ddl.generate(ents)
    assert sql.index("CREATE TABLE facilities") < sql.index("CREATE TABLE orders")
    assert "CHECK (status IN ('登録', '確定'))" in sql
    assert "ENABLE ROW LEVEL SECURITY" in sql
    assert "PRIMARY KEY (tenant_id, facility_code)" in sql
