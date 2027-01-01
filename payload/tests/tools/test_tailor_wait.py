"""新しい版で目録に増えた成果物は、案件が作ると決めるまで、知らせるだけにする（tools/tailor.py の wait）。

版を上げただけで何も変えていない案件の検査が、増えた成果物のために落ちないこと。作ると決めた案件では、今までどおり作り、ほかの文書にも載せる。
"""
import pathlib

import blank_templates
import check_levels
import doc_map
import pj_manage
import plan_review as PV
import pytest
import render_forms
import spec_check
import tailor
import yaml
from test_deliverable_spec import make

ROOT = pathlib.Path(__file__).resolve().parents[2]
NEW = "DOC-P21"


def catalog(root):
    return render_forms.load_catalog(root)[0]


def doc(root, did=NEW):
    return next(d for d in catalog(root)["documents"] if d["id"] == did)


@pytest.fixture
def root(tmp_path):
    """増えた成果物のほかは、作るかを全部決めてある案件。"""
    make(tmp_path)
    rows = [{"doc": d["id"], "create": d["tailoring"]["create"], "reason": d["tailoring"]["reason"] or "決めた", "decided_on": "2027-01-01"}
            for d in catalog(tmp_path)["documents"] if d.get("tailoring") and d["id"] != NEW]
    p = tmp_path / tailor.FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump({"items": rows}, allow_unicode=True), encoding="utf-8")
    return tmp_path


def found(root, release=None):
    """作成の要否の検査の結果 [(重さ, 番号)]。"""
    rep = spec_check.Report()
    spec_check.check_definition_decisions(spec_check.Repo(root, rep), rep)
    return [(i["level"], i.get("rule") or i["code"]) for i in check_levels.grade([dict(i) for i in rep.items if i["code"].startswith("N6")], release, root)]


def places(docs):
    return pj_manage.layout_rows(docs)


def test_決めるまでは_ほかの文書に載らず_目録に無いときと同じ中身になる(root):
    docs = catalog(root)["documents"]
    without = [d for d in docs if d["id"] != NEW]
    assert tailor.excluded(doc(root)) and doc(root)["tailoring"]["wait"] is True
    assert places(docs) == places(without)
    whole = catalog(root)
    assert doc_map.model(whole) == doc_map.model({**whole, "documents": without})      # 文書の位置づけの図


def test_作ると決めた案件では_ほかの文書にも載り_理由を求めない(root):
    was = places(catalog(root)["documents"])
    tailor.set_values(root, NEW, {"作成": "作成する"})
    assert not tailor.excluded(doc(root)) and doc(root)["tailoring"]["wait"] is False
    assert places(catalog(root)["documents"]) != was                    # 置き場所の表が変わるので、その枚の文は書き直しになる
    assert found(root) == [] and [m for *_, m in tailor.check(root, catalog(root)) if NEW in m] == []


def test_作らないと決めた案件には_理由を求め_まだ決めていないとは書かない(root):
    tailor.set_values(root, NEW, {"作成": "作成しない"})
    assert [c for _, c, m in tailor.check(root, catalog(root)) if NEW in m] == ["Q4.理由"] and doc(root)["tailoring"]["reason"] == ""
    tailor.set_values(root, NEW, {"作成": "作成しない", "理由": "定例会で計画を見直す"})
    assert [m for *_, m in tailor.check(root, catalog(root)) if NEW in m] == [] and doc(root)["tailoring"]["reason"] == "定例会で計画を見直す"
    assert found(root) == [] and tailor.excluded(doc(root))


def test_決めるまでの知らせは情報で_設計の凍結も止めない(root):
    for release in (None, "req", "spec"):
        assert found(root, release) == [("info", "N6.新しい")], release


def test_init_で足した初期値の行は_決めたことにしない(root):
    assert tailor.init(root) and doc(root)["tailoring"]["decided"] is False
    assert found(root, "spec") == [("info", "N6.新しい")] and tailor.excluded(doc(root))


@pytest.mark.parametrize("row", [{"pages": "出す"}, {"show": "内部管理"}, {"reason": "後で決める"}, {"create": ""}, {"create": "未定"}], ids=str)
def test_作成の要否を書いていない行では_決めたことにせず_知らせも消さない(root, row, capsys):
    """公開するかだけを決めた行などで、作るかの知らせが消えると、使い始めても差の 1 枚が出ないことに誰も気付かない。"""
    p = root / tailor.FILE
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    data["items"].append({"doc": NEW, **row})
    p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    got = doc(root)["tailoring"]
    assert got["wait"] is True and got["decided"] is False and got["reason"] and tailor.excluded(doc(root))
    assert found(root, "spec") == [("info", "N6.新しい")]
    assert PV.init(root) == 0 and found(root) == [("warn", "N6")] and found(root, "req") == [("error", "N6")]


def test_使い始めたのに作ると決めていなければ_今までどおり止める(root, capsys):
    """記録の原本を置いた案件は、もう何も変えていない案件ではない。決めないと Excel が出ないので、強く知らせる。"""
    assert PV.init(root) == 0 and f"tailor.py set {NEW} 作成=作成する" in capsys.readouterr().out
    assert found(root) == [("warn", "N6")] and found(root, "req") == [("error", "N6")]
    tailor.set_values(root, NEW, {"作成": "作成する"})
    assert found(root, "req") == []


def test_待つ成果物でも_空の雛形は作る(tmp_path):
    (tmp_path / "x").mkdir()
    blank_templates.project_dir(ROOT, catalog(ROOT), tmp_path / "x", {})
    got = doc(tmp_path / "x")
    assert not tailor.excluded(got) and got["tailoring"]["decided"] is False        # ほかの成果物と同じく、作る案として載せる
