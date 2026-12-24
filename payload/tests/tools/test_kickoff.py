"""tools/kickoff.py の単体の試験（内の輪）。仕様は tests/tools/specs/kickoff.yaml。"""
import pathlib
import re

import pytest
import yaml

import kickoff

ROOT = pathlib.Path(__file__).resolve().parents[2]
SPEC = pathlib.Path(__file__).with_name("specs") / "kickoff.yaml"
TODAY = "2027-01-10"


@pytest.fixture
def cl():
    return kickoff.load_checklist(ROOT)


def _project(tmp_path):
    for d in ("docs/00-project", "docs/01-requirements/02-business", "docs/01-requirements/04-plan"):
        (tmp_path / d).mkdir(parents=True, exist_ok=True)
    return tmp_path


def _codes(res):
    return [c for _, c, _ in res]


def test_KO_UT_01_空の見本は合意の単位を全部持ち状態は未確認(cl):
    doc = kickoff.blank(cl)
    assert set(doc["agreements"]) == set(cl["groups"])
    assert {a["status"] for a in doc["agreements"].values()} == {"未確認"}
    for a in doc["agreements"].values():
        assert {"agreed_on", "agreed_with", "due", "inquiry", "reason"} <= set(a)


def test_KO_UT_02_initは既にある原本を上書きしない(tmp_path, cl):
    root = _project(tmp_path)
    p = kickoff.init(root)
    p.write_text("meta: {title: 手で書いた}\n", encoding="utf-8")
    kickoff.init(root)
    assert "手で書いた" in p.read_text(encoding="utf-8")


def test_KO_UT_03_問いの一覧は未決の必須の問いを順に出しwhenの合わない問いを出さない(tmp_path, cl):
    root = _project(tmp_path)
    doc = kickoff.blank(cl)
    ids = [q["id"] for q in kickoff.questions(doc, cl, root)]
    order = [i["id"] for i in cl["items"] if i["id"] in ids]
    assert ids == order
    assert "KO.1.3" not in ids and "KO.1.2" not in ids
    doc["method"]["choice"] = "アジャイル"
    ids = [q["id"] for q in kickoff.questions(doc, cl, root)]
    assert "KO.1.3" in ids and "KO.1.2" not in ids
    doc["tools"]["pm"]["name"] = "課題管理の共有の場"
    ids = [q["id"] for q in kickoff.questions(doc, cl, root)]
    assert "KO.2" not in ids


def test_KO_UT_04_値の無い必須の問いはPK1でreleaseでエラー(tmp_path, cl):
    root = _project(tmp_path)
    doc = kickoff.blank(cl)
    res = kickoff.check(doc, cl, root, today=TODAY)
    pk1 = [(lv, m) for lv, c, m in res if c == "PK1"]
    assert pk1 and {lv for lv, _ in pk1} == {"warn"}
    assert any("KO.2" in m for _, m in pk1)
    res = kickoff.check(doc, cl, root, today=TODAY, release="req")
    assert {lv for lv, c, _ in res if c == "PK1"} == {"error"}


def test_KO_UT_05_対象外は値が無くてもよいが理由が要る(tmp_path, cl):
    root = _project(tmp_path)
    doc = kickoff.blank(cl)
    doc["agreements"]["pm_tool"]["status"] = "対象外"
    res = kickoff.check(doc, cl, root, today=TODAY)
    msgs = [m for _, c, m in res if c == "PK1"]
    assert any("PJ 管理ツール" in m and "理由" in m for m in msgs)
    assert not any(re.search(r"KO\.2\b", m) for m in msgs)
    doc["agreements"]["pm_tool"]["reason"] = "発注元の決まりでメールだけを使う"
    msgs = [m for _, c, m in kickoff.check(doc, cl, root, today=TODAY) if c == "PK1"]
    assert not any("PJ 管理ツール" in m for m in msgs)


def test_KO_UT_06_ほかの原本の値を読み原本が無ければPK3(tmp_path, cl):
    root = _project(tmp_path)
    doc = kickoff.blank(cl)
    res = kickoff.check(doc, cl, root, today=TODAY)
    pk3 = [m for _, c, m in res if c == "PK3"]
    assert any("plan.yaml" in m for m in pk3)
    (root / "docs/01-requirements/04-plan/plan.yaml").write_text(
        yaml.safe_dump({"management": {"documents": {"place": [{"name": "文書の共有の場", "where": "共有の場"}]}}},
                       allow_unicode=True), encoding="utf-8")
    assert kickoff.value(root, doc, "plan.yaml:management.documents.place")[0]["name"] == "文書の共有の場"
    res = kickoff.check(doc, cl, root, today=TODAY)
    assert not any("plan.yaml" in m for _, c, m in res if c == "PK3")
    assert not any("KO.4" in m for _, c, m in res if c == "PK1")


def test_仕様のidが全部試験にある():
    spec = yaml.safe_load(SPEC.read_text(encoding="utf-8"))
    names = " ".join(n for n in globals() if n.startswith("test_"))
    for it in spec["items"]:
        assert it["id"].replace("-", "_") in names, f"{it['id']} の試験が無い"
