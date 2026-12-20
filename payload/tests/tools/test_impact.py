"""impact が、版の間で変わった ID と下流（設計・Gherkin・単体テスト仕様）を推移的に出すこと。"""
import pathlib
import subprocess
import textwrap

import impact

FILES = {
    "docs/01-requirements/02-business/business-requirements.yaml": """
        items:
          - {id: BR-001, title: 受注を受ける, change: 月末に締める}
    """,
    "docs/01-requirements/03-system/functional-requirements.yaml": """
        items:
          - {id: FN-001, name: 受注登録, br: [BR-001]}
          - {id: FN-002, name: 在庫照会, br: [BR-000]}
    """,
    "docs/02-design/01-functions/functions.yaml": """
        items:
          - {id: FN-001, screens: [SC-001], rules: [RL-01]}
    """,
    "specs/design/main/rules/rl-01.yaml": """
        id: RL-01
        fn: [FN-001]
        rules:
          - {id: R1, when: a, then: b}
    """,
    "specs/unit/main/rl-01.yaml": """
        items:
          - {id: UT-001, from: 'RL-01#R1', expected: b}
    """,
    "specs/features/main/order.feature": "# language: ja\n@FN-001\n機能: 受注\n",
}


def git(root, *a):
    subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True)


def make(tmp: pathlib.Path) -> pathlib.Path:
    for rel, body in FILES.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body), encoding="utf-8")
    git(tmp, "init", "-q")
    git(tmp, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-m", "0")
    git(tmp, "add", "-A")
    git(tmp, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "1")
    git(tmp, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "tag", "-a", "req/v1", "-m", "v1")
    return tmp


def test_業務要件を変えると機能要件_設計_決定表_単体テスト仕様_Gherkin_まで出る(tmp_path):
    root = make(tmp_path)
    p = root / "docs/01-requirements/02-business/business-requirements.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("月末に締める", "医療機関ごとの締め日で締める"), encoding="utf-8")
    res = impact.run(root, None, None)
    assert res["from"] == "req/v1"
    assert [(c["id"], c["change"]) for c in res["changed"]] == [("BR-001", "変えた")]
    got = {(d["id"], d["stage"]) for d in res["downstream"]}
    assert ("FN-001", "要件") in got
    assert ("FN-001", "設計") in got                      # functions.yaml が引き継ぐ
    assert ("RL-01", "設計") in got
    assert ("UT-001", "単体テスト仕様") in got
    assert ("order.feature", "受け入れ") in got
    assert not any(d["id"] == "FN-002" for d in res["downstream"])
    md = impact.to_markdown(res)
    assert "BR-001" in md and "単体テスト仕様" in md


def test_足した_消した_と版が無いとき(tmp_path):
    root = make(tmp_path)
    p = root / "docs/01-requirements/03-system/functional-requirements.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("  - {id: FN-002, name: 在庫照会, br: [BR-000]}\n", "  - {id: FN-003, name: 返品, br: [BR-001]}\n"), encoding="utf-8")
    ch = {(c["id"], c["change"]) for c in impact.run(root, "req/v1", None)["changed"]}
    assert ch == {("FN-002", "消した"), ("FN-003", "足した")}
    empty = tmp_path / "empty"
    empty.mkdir()
    git(empty, "init", "-q")
    try:
        impact.run(empty, None, None)
        assert False
    except LookupError:
        pass


def test_ids_を指定すると_その_ID_だけ下流をたどる(tmp_path):
    root = make(tmp_path)
    p = root / "docs/01-requirements/03-system/functional-requirements.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("在庫照会", "在庫照会（拠点別）").replace("受注登録", "受注登録（電話）"), encoding="utf-8")
    res = impact.run(root, "req/v1", None, ["FN-002", "BR-001"])
    ch = {c["id"]: c["change"] for c in res["changed"]}
    assert ch["FN-002"] == "変えた" and "FN-001" not in ch          # 変わっていても指定外は出さない
    assert ch["BR-001"].startswith("指定")                          # 変わっていない ID も起点になる
    got = {d["id"] for d in res["downstream"]}
    assert "FN-001" in got and "RL-01" in got                       # BR-001 の下流


def test_実行の記録は文書の元にしない(tmp_path):
    import render
    (tmp_path / "docs/00-project/runs").mkdir(parents=True)
    (tmp_path / "docs/00-project/runs/20261219-1800-req.yaml").write_text("team: req\n", encoding="utf-8")
    res = render.render(tmp_path, tmp_path / "out", today="2026-12-19")
    assert res["orphans"] == []


def test_既定は前回の設計チームが読んだ要件の版_SHA_から比べる(tmp_path):
    root = make(tmp_path)
    git(root, "tag", "-d", "req/v1")                                   # 要件のタグは任意。無くても比べられる
    sha = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    runs = root / "docs/00-project/runs"
    runs.mkdir(parents=True)
    (runs / "20261221-0900-design.yaml").write_text(f'team: design\nread_versions: {{req: "{sha}", req_tag: null, spec: null}}\n', encoding="utf-8")
    (runs / "20261221-1000-design.yaml").write_text("team: design\nread_versions: {req: null, spec: null}\n", encoding="utf-8")   # 読む前に止めた記録は飛ばす
    p = root / "docs/01-requirements/02-business/business-requirements.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("月末に締める", "20 日に締める"), encoding="utf-8")
    res = impact.run(root, None, None)
    assert res["from"] == sha and "20261221-0900-design.yaml" in res["from_note"]
    assert [c["id"] for c in res["changed"]] == ["BR-001"]
    assert impact.run(root, sha[:7], None)["changed"][0]["id"] == "BR-001"   # 短い SHA でも
    assert "前回の設計チームが読んだ" in impact.to_markdown(res)
