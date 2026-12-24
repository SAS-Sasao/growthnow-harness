"""運用保守とテスト結果の検査が spec_check につながっているか（内の輪）。"""
import pathlib
import re

import blank_templates
import id_shapes
import spec_check
import stage_report as SR
import yaml

import check_levels
import doc_due
import ops_docs as OP

ROOT = pathlib.Path(__file__).resolve().parents[2]


def put(root, rel, d):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")


def found(root, release=None):
    return {(i["level"], i["rule"]) for i in spec_check.run(root, release, False).items if i["code"][:2] in ("OM", "TR", "DU")}


def test_原本の無い案件には何も言わない(tmp_path):
    assert found(tmp_path) == set()


def test_運用保守の原本とテスト結果の指摘が_spec_check_に出る(tmp_path):
    put(tmp_path, OP.OPERATIONS, {"tasks": [{"id": "OW-01", "name": "確認", "area": "運用", "procedure": "要"}]})
    put(tmp_path, OP.PROCEDURES, {"items": [{"id": "OP-01", "task": "OW-09", "before": ["a"], "done": ["b"], "steps": [{"do": "c", "expect": "d", "on_fail": "e"}]}]})
    put(tmp_path, SR.PLAN, {"levels": [{"name": "総合テスト", "exit": "済む。"}]})
    put(tmp_path, SR.FILE, {"defect_source": "外部の台帳", "stages": [{"level": "総合テスト", "verdict": "合格"}]})
    got = found(tmp_path)
    assert {("error", "OM1"), ("warn", "OM2"), ("error", "TR1"), ("error", "TR2"), ("error", "TR3"), ("error", "TR4")} <= got


def test_書く時期の決まりは_目録に_due_のある文書だけに効く(tmp_path):
    docs = [{"id": "DOC-O01", "name": "運用・保守設計書", "due": ["総合テスト"]}, {"id": "DOC-R01", "name": "業務要件定義書"}]
    put(tmp_path, "docs/documents.yaml", {"documents": docs})
    put(tmp_path, doc_due.PHASES, {"phases": [{"id": "PH-1", "name": "総合テスト", "status": "承認待ち"}]})
    items = [i for i in spec_check.run(tmp_path, None, False).items if i["code"] == "DU1"]
    assert [(i["level"], i["where"]) for i in items] == [("error", "DOC-O01")]


def test_警告の番号は優先度の表にある():
    table = check_levels.load_table(ROOT)["levels"]
    for m in (OP, SR, doc_due):
        text = pathlib.Path(m.__file__).read_text(encoding="utf-8")
        for code in re.findall(r'"warn", "([A-Z]{2}\d)"', text) + (["DU1"] if m is doc_due else []):
            assert code in table, code


def test_運用保守の_ID_は_ID_の形の一覧にある():
    assert {"OW", "OP", "OA", "HO", "UM"} <= set(id_shapes.UNCHECKED_KINDS)


def test_原本の形が_schemas_にあり_そのままで検査を通る():
    shapes = {name: s["data"] for (_, name), s in blank_templates.shapes(ROOT).items()}
    assert {"operations", "ops-procedures", "user-manual", "handover", "test-results"} <= set(shapes)
    assert [x for x in OP.check_operations(shapes["operations"], shapes["ops-procedures"]) if x[0] == "error"] == []
    assert OP.check_handover(shapes["handover"], {"documents": [{"id": "DOC-D01", "name": "方式設計書"}]}, {"items": [{"id": "IS-01", "kind": "課題"}]}) == []
    plan = {"levels": [{"name": s["level"], "exit": ["a"] * len(s["exit"])} for s in shapes["test-results"]["stages"]]}
    assert [x for x in SR.check_doc(shapes["test-results"], plan, {}) if x[0] == "error"] == []


def test_原本の例に_YAML_で真偽値に化けるキーが無い():
    """on・no・yes・off をキーにすると True・False に読まれ、書いた値が黙って落ちる。"""
    def keys(v):
        if isinstance(v, dict):
            for k, x in v.items():
                yield k
                yield from keys(x)
        elif isinstance(v, list):
            for x in v:
                yield from keys(x)
    shapes = {name: s["data"] for (_, name), s in blank_templates.shapes(ROOT).items()}
    for name in ("operations", "ops-procedures", "user-manual", "handover", "test-results"):
        assert [k for k in keys(shapes.get(name, {})) if not isinstance(k, str)] == [], name
