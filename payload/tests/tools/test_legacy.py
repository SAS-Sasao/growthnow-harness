"""現行の引き継ぎの原本の検査（tools/legacy.py の LG1・LG2）。"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import spec_check  # noqa: E402


def codes(tmp: pathlib.Path, files: dict[str, str]) -> list[tuple[str, str]]:
    (tmp / "project.yaml").write_text("project: {project_type: migration, business: main}\n", encoding="utf-8")
    for rel, body in files.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    rep = spec_check.run(tmp, None, False)
    return [(i["code"], i["msg"]) for i in rep.items if i["code"].startswith("LG")]


ASSETS = "docs/01-requirements/00-input/legacy-assets.yaml"


def test_業務の名前も_unknown_も無い行は_LG1(tmp_path):
    got = codes(tmp_path, {ASSETS: "items:\n  - {id: LA-001, name: ORD001, business: 受注登録}\n  - {id: LA-002, name: ORD002, business: unknown}\n"
                                   "  - {id: LA-003, name: OLDRPT, business: ''}\n  - {id: LA-004, name: GONE, status: 削除}\n"})
    assert [c for c, _ in got] == ["LG1"] and "LA-003" in got[0][1]


def test_ソースの本文の形は_LG2_業務の文は通る(tmp_path):
    got = codes(tmp_path, {ASSETS: """items:
  - {id: LA-001, name: ORD001, business: 受注登録, note: "金額が 10 万円以上なら 1000 円を引く", calls: [ORD002], file: cbl/ORD001.cbl}
  - {id: LA-002, name: ORD002, business: 在庫引当, note: "SUBTRACT LK-QTY FROM STK-ON-HAND"}
survey:
  - {item: 処理, content: "//STEP010  EXEC PGM=ORD001"}
"""})
    assert [c for c, _ in got] == ["LG2", "LG2"]
    assert "LA-002" in got[0][1] and "survey" in got[1][1]


def test_原本が無ければ何も出ない(tmp_path):
    assert codes(tmp_path, {}) == []
