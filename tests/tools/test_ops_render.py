"""運用保守とテスト結果の文書が、文書一式の生成（render.py・render_slides.py）から出るか（内の輪）。"""
import pathlib
import sys

import pytest
import render as R
import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_ops_docs as OD  # noqa: E402

import ops_docs as OP  # noqa: E402
import stage_report as SR  # noqa: E402


def put(root, rel, d):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")


def doc(did, name, kind, rel):
    return {"id": did, "name": name, "stage": "設計", "phase": "基本設計", "file_name": name, "formats": ["xlsx"], "xlsx": kind,
            "purpose": f"{name}の目的", "parts": [{"part": "1", "name": name, "expects": [rel]}]}


@pytest.fixture
def case(tmp_path):
    pytest.importorskip("openpyxl")
    put(tmp_path, "project.yaml", {"project": {"name": "試し", "business": "main"}})
    docs = [doc("DOC-O02", "運用手順書", "ops_procedures", OP.PROCEDURES), doc("DOC-O11", "引継ぎ一覧", "handover", OP.HANDOVER),
            doc("DOC-T21", "テスト結果報告書", "stage_report", SR.FILE)]
    put(tmp_path, "docs/documents.yaml", {"documents": docs})
    put(tmp_path, OP.OPERATIONS, {"tasks": [OD.TASK]})
    put(tmp_path, OP.PROCEDURES, {"items": [OD.ITEM]})
    put(tmp_path, OP.HANDOVER, {"plan": OD.PLAN})
    put(tmp_path, SR.PLAN, {"levels": [{"name": "結合テスト", "exit": "済む。"}, {"name": "総合テスト", "exit": "済む。"}]})
    put(tmp_path, SR.FILE, {"stages": [{"level": "結合テスト"}, {"level": "総合テスト"}]})
    return tmp_path


def test_運用手順書と引継ぎ一覧とテスト結果報告書の_Excel_が_文書一式の生成で出る(case):
    out = case / "out"
    res = R.render(case, out, today="2028-04-01")
    made = dict(res["documents"])
    assert res["errors"] == [], res["warnings"]
    assert len(made["DOC-O02"]) == 1 and len(made["DOC-O11"]) == 1
    assert sorted(pathlib.PurePosixPath(f).stem.rsplit("_", 1)[-1] for f in made["DOC-T21"]) == ["結合テスト", "総合テスト"], "段ごとに 1 ファイル"
    assert all((out / f).exists() for fs in made.values() for f in fs)


def test_したいことごとの表の枚は_1件に1つの表を持ち_行う人を表の上に出す(tmp_path):
    rs = pytest.importorskip("render_slides")
    put(tmp_path, "docs/03-operations/user-manual.yaml", {"items": [
        {"id": "UM-01", "name": "受注を登録する", "who": ["営業の担当"], "steps": [{"do": "得意先を選ぶ", "expect": "名前が出る"}, {"do": "登録を押す", "expect": "番号が出る"}]},
        {"id": "UM-02", "name": "受注を取り消す", "who": ["営業の担当"], "steps": [{"do": "受注を選ぶ", "expect": "照会の画面になる"}]}]})
    m = tmp_path / "map.yaml"
    put(tmp_path, "map.yaml", {"document": {"id": "DOC-O03", "title": "操作マニュアル", "file_name": "操作マニュアル"}, "slides": [
        {"type": "item_tables", "source": "docs/03-operations/user-manual.yaml", "path": "items", "rows": "steps", "title": "{name}",
         "above": [{"key": "who", "label": "行う人"}],
         "columns": [{"key": "_no", "label": "番号", "width": 1}, {"key": "do", "label": "操作", "width": 5}, {"key": "expect", "label": "画面の動き", "width": 5}]}]})
    res = rs.render(tmp_path, tmp_path / "out", m, rs.build_template(tmp_path / "t.pptx"))
    from pptx import Presentation
    got = [s for s in Presentation(res["path"]).slides if any(sh.has_table for sh in s.shapes)
           and any(sh.has_text_frame and "受注を" in sh.text_frame.text for sh in s.shapes)]
    assert len(got) == 2
    first = got[0]
    cells = [[c.text_frame.text for c in r.cells] for sh in first.shapes if sh.has_table for r in sh.table.rows]
    assert cells[0] == ["番号", "操作", "画面の動き"] and [r[0] for r in cells[1:]] == ["1", "2"]
    assert any(sh.has_text_frame and "行う人: 営業の担当" in sh.text_frame.text for sh in first.shapes)
    assert rs.check_pptx(pathlib.Path(res["path"])) == []


def test_1件に1つの表の枚も_目次に英語の種類の名前を出さない():
    rs = pytest.importorskip("render_slides")
    assert rs.sec_name({"type": "item_tables"}) == "1 件ごとの表"


def test_引き渡す物の_ID_の列は_様式つきの成果物_ID_が折り返さない幅(case):
    openpyxl = pytest.importorskip("openpyxl")
    out = case / "out"
    made = dict(R.render(case, out, today="2028-04-01")["documents"])
    ws = next(w for w in openpyxl.load_workbook(out / made["DOC-O11"][0]) if "引き渡す物" in w.title)
    assert ws.column_dimensions["A"].width >= 13
