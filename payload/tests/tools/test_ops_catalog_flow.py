"""テスト結果と運用保守の文書が、目録から段とフェーズのフォルダに出て、WBS にも行を持つシナリオ（外の輪）。"""
import pathlib
import sys

import pytest
import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_ops_docs as OD  # noqa: E402
from test_wbs_catalog import _items, _root  # noqa: E402

import ops_docs as OP  # noqa: E402
import render as R  # noqa: E402
import stage_report as SR  # noqa: E402
import wbs_plan as W  # noqa: E402

NEW = ("DOC-O01", "DOC-O02", "DOC-O03", "DOC-O11", "DOC-T21")
LEVELS = ("単体テスト", "内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト")


def put(root, rel, d):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")


def real_catalog() -> dict:
    cat = yaml.safe_load((pathlib.Path(__file__).resolve().parents[2] / "docs/documents.yaml").read_text(encoding="utf-8"))
    return {"legend": cat["legend"], "documents": [d for d in cat["documents"] if d["id"] in NEW]}


@pytest.fixture
def case(tmp_path):
    pytest.importorskip("openpyxl")
    put(tmp_path, "project.yaml", {"project": {"name": "試し", "business": "main"}})
    put(tmp_path, "docs/documents.yaml", real_catalog())
    put(tmp_path, OP.OPERATIONS, {"tasks": [OD.TASK]})
    put(tmp_path, OP.PROCEDURES, {"items": [OD.ITEM]})
    put(tmp_path, OP.HANDOVER, {"plan": OD.PLAN})
    put(tmp_path, SR.PLAN, {"levels": [{"name": n, "exit": "済む。"} for n in LEVELS]})
    put(tmp_path, SR.FILE, {"stages": [{"level": "内部結合テスト"}, {"level": "総合テスト"}]})
    return tmp_path


def test_シナリオ_テスト結果報告書は段のフォルダに_運用保守の文書は運用保守のフォルダに出る(case):
    out = case / "out"
    res = R.render(case, out, today="2028-04-01", office_fit="off")
    assert res["errors"] == [], res["warnings"]
    made = dict(res["documents"])
    assert sorted(made["DOC-T21"]) == [
        "40-テスト/42-内部結合テスト/DOC-T21_テスト結果報告書/DOC-T21_テスト結果報告書_内部結合テスト.xlsx",
        "40-テスト/44-総合テスト/DOC-T21_テスト結果報告書/DOC-T21_テスト結果報告書_総合テスト.xlsx"]
    assert made["DOC-O02"] == ["70-運用保守/DOC-O02_運用手順書/DOC-O02_運用手順書.xlsx"]
    assert made["DOC-O11"] == ["70-運用保守/DOC-O11_引継ぎ一覧/DOC-O11_引継ぎ一覧.xlsx"]
    assert all((out / f).exists() for fs in made.values() for f in fs)


def test_シナリオ_目録から起こす_WBS_に_テスト結果報告書は段ごと_運用保守の文書は移行の行が入る(tmp_path):
    root = _root(tmp_path)
    assert W.main(["from-catalog", "--root", str(root), "--write"]) == 0
    rows = {x["key"]: x for x in _items(root) if x.get("key")}
    t21 = {k: v["deliverable"] for k, v in rows.items() if "DOC-T21" in k}
    assert t21 == {"impl:DOC-T21#単体テスト": "DOC-T21（単体テスト）", "it:DOC-T21#内部結合テスト": "DOC-T21（内部結合テスト）",
                   "xt:DOC-T21#外部結合テスト": "DOC-T21（外部結合テスト）", "st:DOC-T21#総合テスト": "DOC-T21（総合テスト）",
                   "at:DOC-T21#受入テスト": "DOC-T21（受入テスト）"}
    assert rows["bd:DOC-O01#初版"]["deliverable"] == "DOC-O01（初版）"
    assert rows["mig:DOC-O01#最終版"]["deliverable"] == "DOC-O01（最終版）"
    assert {"mig:DOC-O02", "mig:DOC-O03", "mig:DOC-O11"} <= set(rows)
