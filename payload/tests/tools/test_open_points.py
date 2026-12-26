"""範囲の論点（scope.yaml の items）のうち、もう決まった物を「未決」として客先に見せない。本当の未決は残す。"""
import pathlib
import re
import shutil

import pytest
import yaml

import diagrams as dg
import render

ROOT = pathlib.Path(__file__).resolve().parents[2]
SETTLED = [{"id": "Q-01", "question": "メールの注文を入れるか", "status": "決定済み"},
           {"id": "Q-02", "question": "帳票は何種か", "answer": "5 種"},
           {"id": "Q-03", "question": "端末を配るか", "decided_on": "2027-05-21"},
           {"id": "Q-04", "question": "消した論点か", "status": "削除"}]
OPEN = [{"id": "Q-05", "question": "休日の扱いをどうするか", "proposal": "翌営業日に送る", "owner": "業務の担当", "due": "TBD"},
        {"id": "Q-06", "question": "控えを何年残すか", "status": "検討中", "answer": "", "decided_on": None}]


def _case(root: pathlib.Path, points: list) -> pathlib.Path:
    for rel, data in {"project.yaml": {"project": {"name": "テストの案件"}},
                      "docs/01-requirements/01-requests/scope.yaml": {
                          "meta": {"title": "範囲", "renders_to": [{"doc": "DOC-R02", "part": "1"}]},
                          "in_scope": [{"item": "受注の登録"}], "out_of_scope": [{"item": "仕入", "reason": "別の案件"}],
                          "items": points}}.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    shutil.copy(ROOT / "docs/documents.yaml", root / "docs/documents.yaml")
    shutil.copy(pathlib.Path(__file__).with_name("fixtures") / "lists.yaml", root / "docs/lists.yaml")   # 配る既定の写し（案件の一覧は読まない）
    return root


def _figure(root: pathlib.Path, out: pathlib.Path) -> str:
    render.render(root, out, slides="off")
    page = next(out.rglob("DOC-R02_*.html")).read_text(encoding="utf-8")
    return re.search(r'<figure[^>]*id="fig-scope".*?</figure>', page, re.S).group(0)


def _slides(root: pathlib.Path, out: pathlib.Path, name: str) -> str:
    pytest.importorskip("pptx")
    from pptx import Presentation

    import render_slides as rs
    res = rs.build(root, out / f"{name}.pptx", rs.SLIDES_DIR / f"{name}.yaml", office_fit="off")
    got = []
    for s in Presentation(str(res["path"])).slides:
        for sh in s.shapes:
            got += [sh.text_frame.text] if sh.has_text_frame else []
            got += [c.text for r in sh.table.rows for c in r.cells] if sh.has_table else []
    return re.sub(r"\s", "", "\n".join(got))


def _shown(text: str, points: list) -> list[str]:
    flat = re.sub(r"\s", "", re.sub(r"<[^>]+>", "", text))
    return [q["id"] for q in points if q["question"] in flat]


def test_システム要件定義書の範囲の図は_本当の未決だけを数えて出す(tmp_path):
    fig = _figure(_case(tmp_path / "c", SETTLED + OPEN), tmp_path / "o")
    assert "未決 2）" in fig and "未決 2 件" in fig
    assert _shown(fig, SETTLED) == [] and _shown(fig, OPEN) == ["Q-05", "Q-06"]


def test_全部決まったら範囲の図に未決の帯を出さない(tmp_path):
    fig = _figure(_case(tmp_path / "c", SETTLED), tmp_path / "o")
    assert "境目が決まっていないもの" not in fig and "受注の登録" in fig


def test_システム要件定義書のスライドは_決まった論点を未決として出さない(tmp_path):
    text = _slides(_case(tmp_path / "c", SETTLED + OPEN), tmp_path / "o", "r02")
    assert _shown(text, SETTLED) == [] and "対象1項目・対象外1項目" in text


def test_PJ計画書のスライドの未決の問いは_本当の未決だけを数えて出す(tmp_path):
    text = _slides(_case(tmp_path / "c", SETTLED + OPEN), tmp_path / "o", "p01")
    assert "未決の問い2件" in text
    assert _shown(text, SETTLED) == [] and _shown(text, OPEN) == ["Q-05", "Q-06"]


def test_全部決まったらPJ計画書のスライドに_空の表でなく無いと書く(tmp_path):
    text = _slides(_case(tmp_path / "c", SETTLED), tmp_path / "o", "p01")
    assert "未決の問い0件" in text and "決まっていない問いは無い" in text and _shown(text, SETTLED) == []


def test_図の部品も_案件概要と同じ決まりで数える():
    fig = dg.render_figure("scope", {"scope": {"in_scope": [{"item": "受注"}], "items": SETTLED + OPEN}}, doc_id="T")
    assert "未決 2）" in fig and _shown(fig, SETTLED) == []


@pytest.mark.parametrize("point,want", [
    ({"status": "決定済み"}, True), ({"status": "決定済"}, True), ({"status": "決定"}, True), ({"status": "削除"}, True),
    ({"answer": {"text": "5 種"}}, True), ({"decided_on": "2027-05-21"}, True),
    ({"status": "決定待ち"}, False), ({"status": "決定前"}, False), ({"status": "未決"}, False), ({}, False),
    ({"answer": "TBD"}, False), ({"answer": "TBD（営業に確かめる）"}, False), ({"decided_on": "TBD"}, False),
    ({"answer": {"source": "", "text": "", "answered_on": "", "by": ""}}, False),
])
def test_決まったと読めない物は未決のまま残す(point, want):
    """迷うときは未決の側に倒す（本当の未決を客先に見せないほうが害が大きい）。"""
    import req_model
    assert req_model.settled({"id": "Q-01", "question": "q", **point}) is want
