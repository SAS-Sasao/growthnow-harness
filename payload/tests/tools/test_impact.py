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


# ---------------------------------------------------------------- 確かめる段を選び、「起点 × 下流の文書」の組で出す（backlog 132。設計の文書 docs/onboarding-design.md の 6 章）
def edit(root, rel, old, new):
    p = root / rel
    p.write_text(p.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")


BR = "docs/01-requirements/02-business/business-requirements.yaml"
FNS = "docs/02-design/01-functions/functions.yaml"


def pair_files(res):
    return {(p["origin"], p["file"]) for p in res["pairs"]}


FR = "docs/01-requirements/03-system/functional-requirements.yaml"


def test_設計の段を確かめるとき_起点は要件と決定の中で変わった_ID_下流は後の段の文書の組(tmp_path):
    root = make(tmp_path)
    edit(root, FR, "name: 受注登録,", "name: 受注登録（電話・FAX）,")
    res = impact.run_stage(root, "設計", "req/v1", None)
    assert [o["id"] for o in res["origins"]] == ["FN-001"]
    got = pair_files(res)
    assert ("FN-001", FNS) in got                                        # 設計の機能一覧（FN-001 を引き継ぐ）
    assert ("FN-001", "specs/design/main/rules/rl-01.yaml") in got
    assert ("FN-001", "specs/unit/main/rl-01.yaml") in got               # 設計の決定表 RL-01 を from で指す（後の段へ続けてたどる）
    assert ("FN-001", "specs/features/main/order.feature") in got
    assert not any(f.startswith("docs/01-requirements/") for _, f in got)   # 確かめる段より前の文書は出さない
    pair = next(p for p in res["pairs"] if p["file"] == "specs/unit/main/rl-01.yaml")
    assert pair["status"] == "要確認" and pair["rows"] and all("id" in r and "via" in r for r in pair["rows"])   # 行は組の内訳
    assert pair["id"] == "FN-001>specs/unit/main/rl-01.yaml"


def test_同じ段の中の派生と_設計の中の横の参照はたどらない(tmp_path):
    """要件の中の派生（BR → FN）は要件チームが直す。直した FN が起点になる。設計の中の横の参照（機能 → モジュール → …）を
    たどると、試しの案件で 1 つの起点が 156 文書に広がった（2026-12-25 実測。組 4,046）。一歩ごとに後の段へだけ進む。"""
    root = make(tmp_path)
    edit(root, BR, "月末に締める", "20 日に締める")
    res = impact.run_stage(root, "設計", "req/v1", None)
    assert [o["id"] for o in res["origins"]] == ["BR-001"] and res["pairs"] == []
    p = root / "specs/design/main/rules/rl-03.yaml"                     # 設計の決定表 RL-01 を指す設計の行（同じ段の横の参照）
    p.write_text("id: RL-03\nrules: [RL-01]\n", encoding="utf-8")
    edit(root, BR, "20 日に締める", "月末に締める")
    edit(root, FR, "name: 受注登録,", "name: 受注登録（電話）,")
    got = {f for _, f in pair_files(impact.run_stage(root, "設計", "req/v1", None))}
    assert "specs/design/main/rules/rl-01.yaml" in got and "specs/design/main/rules/rl-03.yaml" not in got


def test_設計の側だけを直した_ID_は起点にしない(tmp_path):
    root = make(tmp_path)
    edit(root, FNS, "rules: [RL-01]", "rules: [RL-01], note2: 画面を足す")
    res = impact.run_stage(root, "設計", "req/v1", None)
    assert res["origins"] == [] and res["pairs"] == []
    assert [c["id"] for c in impact.run(root, "req/v1", None)["changed"]] == ["FN-001"]   # 今の出し方（行の単位）は変えない


def test_注記の欄だけ_言い換えだけの変更は要確認にしない(tmp_path):
    root = make(tmp_path)
    edit(root, BR, "change: 月末に締める}", "change: 月末に締める, status: 確定}")
    res = impact.run_stage(root, "設計", "req/v1", None)
    assert [(o["id"], o["kind"]) for o in res["origins"]] == [("BR-001", "注記だけ")]
    assert res["pairs"] == []
    (root / "docs/00-project").mkdir(parents=True, exist_ok=True)
    (root / "docs/00-project/renames.yaml").write_text("state_values:\n  - {old: 受注を受ける, new: 受注受付}\n", encoding="utf-8")
    edit(root, BR, "status: 確定", "status: 未確定")
    edit(root, BR, "title: 受注を受ける", "title: 受注受付")
    res = impact.run_stage(root, "設計", "req/v1", None)
    assert [(o["id"], o["kind"]) for o in res["origins"]] == [("BR-001", "言い換えだけ")]
    assert res["pairs"] == []
    edit(root, BR, "月末に締める", "20 日に締める")                       # 中身が変われば要確認
    res = impact.run_stage(root, "設計", "req/v1", None)
    assert [(o["id"], o["kind"]) for o in res["origins"]] == [("BR-001", "中身")]
    assert "change" in res["origins"][0]["fields"]
    assert res["pairs"]


def test_根拠の参照はたどらない(tmp_path):
    root = make(tmp_path)
    p = root / "specs/design/main/rules/rl-02.yaml"
    p.write_text("id: RL-02\nbasis: [FN-001]\nrules:\n  - {id: R1, when: c, then: d}\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "2")
    base = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    edit(root, FR, "name: 受注登録,", "name: 受注登録（電話）,")
    got = {f for _, f in pair_files(impact.run_stage(root, "設計", base, None))}
    assert "specs/design/main/rules/rl-01.yaml" in got          # fn で FN-001 を指す（構造の参照）
    assert "specs/design/main/rules/rl-02.yaml" not in got      # basis は根拠の参照（後の段が前の段を根拠に挙げるだけ）


def test_組を記録し_確認済にすると_起点の中身がまた変わるまで出さない(tmp_path):
    root = make(tmp_path)
    edit(root, FR, "name: 受注登録,", "name: 受注登録（電話）,")
    res = impact.run_stage(root, "設計", "req/v1", None, record=True)
    ledger = root / impact.REVIEWS
    import yaml
    items = yaml.safe_load(ledger.read_text(encoding="utf-8"))["items"]
    assert {i["id"] for i in items} == {p["id"] for p in res["pairs"]} and all(i["status"] == "要確認" for i in items)
    pid = "FN-001>specs/unit/main/rl-01.yaml"
    impact.confirm(root, pid, by="設計の担当", result="直さなくてよい", note="締め日は単体テストの値に出ない", today="2026-12-25")
    again = impact.run_stage(root, "設計", "req/v1", None)
    assert pid not in {p["id"] for p in again["pairs"]}
    assert pid in {p["id"] for p in again["confirmed"]}
    row = next(i for i in yaml.safe_load(ledger.read_text(encoding="utf-8"))["items"] if i["id"] == pid)
    assert (row["status"], row["result"], row["by"], row["on"]) == ("確認済", "直さなくてよい", "設計の担当", "2026-12-25")
    edit(root, FR, "受注登録（電話）", "受注登録（電話・FAX）")            # 起点の中身がまた変わった
    res3 = impact.run_stage(root, "設計", "req/v1", None, record=True)
    assert pid in {p["id"] for p in res3["pairs"]}
    row = next(i for i in yaml.safe_load(ledger.read_text(encoding="utf-8"))["items"] if i["id"] == pid)
    assert row["status"] == "要確認"
    try:
        impact.confirm(root, "FN-999>x.yaml", by="a", result="直した", note="", today="2026-12-25")
        assert False
    except LookupError:
        pass
    try:
        impact.confirm(root, pid, by="a", result="見た", note="", today="2026-12-25")
        assert False
    except ValueError:
        pass


def test_入口は段と記録と確認を受け_組を文書ごとに出す(tmp_path, monkeypatch, capsys):
    import sys
    root = make(tmp_path)
    edit(root, FR, "name: 受注登録,", "name: 受注登録（電話）,")
    monkeypatch.setattr(sys, "argv", ["impact.py", "--root", str(root), "--from", "req/v1", "--stage", "設計", "--record"])
    assert impact.main() == 0
    out = capsys.readouterr().out
    assert "要確認の組: 4 件" in out and "FN-001>specs/unit/main/rl-01.yaml" in out
    monkeypatch.setattr(sys, "argv", ["impact.py", "confirm", "FN-001>specs/unit/main/rl-01.yaml", "--root", str(root),
                                      "--by", "設計の担当", "--result", "直した", "--note", "UT の期待値を直した"])
    assert impact.main() == 0
    monkeypatch.setattr(sys, "argv", ["impact.py", "--root", str(root), "--from", "req/v1", "--stage", "設計"])
    assert impact.main() == 0
    assert "要確認の組: 3 件" in capsys.readouterr().out


def test_版は_git_を_1_回の呼び出しでまとめて読む(tmp_path, monkeypatch):
    root = make(tmp_path)
    calls = []
    real = impact.subprocess.run
    monkeypatch.setattr(impact.subprocess, "run", lambda cmd, *a, **k: (calls.append(cmd), real(cmd, *a, **k))[1])
    snap = impact.snapshot(root, "req/v1")
    assert BR in snap and "月末に締める" in snap[BR]
    assert sum(1 for c in calls if "show" in c) == 0           # 1 ファイルずつ git show で読まない
    assert len(calls) <= 3
