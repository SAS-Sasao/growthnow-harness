"""impact が、版の間で変わった ID と下流（設計・Gherkin・単体テスト仕様）を推移的に出すこと。"""
import pathlib
import subprocess
import sys
import textwrap

import impact
import pytest
import yaml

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
    assert ("FN-001", "specs/features/main/order.feature") in got
    assert not any(f.startswith("docs/01-requirements/") for _, f in got)   # 確かめる段より前の文書は出さない
    # 設計の決定表 RL-01 を from で指す単体テスト仕様は、設計の行を経た間接の組。設計を直した後の段で確かめる（統括の判断 2026-12-25）
    assert ("FN-001", "specs/unit/main/rl-01.yaml") not in got
    later = {(p["origin"], p["file"]): p for p in res["deferred"]}
    assert later[("FN-001", "specs/unit/main/rl-01.yaml")]["due"] == "単体テスト仕様"
    pair = next(p for p in res["pairs"] if p["file"] == "specs/design/main/rules/rl-01.yaml")
    assert pair["status"] == "要確認" and pair["rows"] and all("id" in r and "via" in r for r in pair["rows"])   # 行は組の内訳
    assert pair["id"] == "FN-001>specs/design/main/rules/rl-01.yaml"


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
    edit(root, FR, "br: [BR-001]}", "br: [BR-001], status: 確定}")
    res = impact.run_stage(root, "設計", "req/v1", None)
    assert [(o["id"], o["kind"]) for o in res["origins"]] == [("FN-001", "注記だけ")]
    assert res["pairs"] == []
    (root / "docs/00-project").mkdir(parents=True, exist_ok=True)
    (root / "docs/00-project/renames.yaml").write_text("state_values:\n  - {old: 受注登録, new: 受注の登録}\n", encoding="utf-8")
    edit(root, FR, "status: 確定", "status: 未確定")
    edit(root, FR, "name: 受注登録,", "name: 受注の登録,")
    res = impact.run_stage(root, "設計", "req/v1", None)
    assert [(o["id"], o["kind"]) for o in res["origins"]] == [("FN-001", "言い換えだけ")]
    assert res["pairs"] == []
    edit(root, FR, "br: [BR-001]", "br: [BR-001, BR-002]")              # 中身が変われば要確認
    res = impact.run_stage(root, "設計", "req/v1", None)
    assert [(o["id"], o["kind"]) for o in res["origins"]] == [("FN-001", "中身")]
    assert "br" in res["origins"][0]["fields"]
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
    assert {i["id"] for i in items if i["status"] == "要確認"} == {p["id"] for p in res["pairs"]}
    assert {i["id"] for i in items if i["status"] == impact.DEFERRED} == {p["id"] for p in res["deferred"]}
    pid = "FN-001>specs/design/main/rules/rl-01.yaml"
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
    assert "要確認の組: 3 件" in out and "FN-001>specs/design/main/rules/rl-01.yaml" in out
    assert "後の段で確かめる組: 1 件" in out and "FN-001>specs/unit/main/rl-01.yaml" in out
    monkeypatch.setattr(sys, "argv", ["impact.py", "confirm", "FN-001>specs/design/main/rules/rl-01.yaml", "--root", str(root),
                                      "--by", "設計の担当", "--result", "直した", "--note", "UT の期待値を直した"])
    assert impact.main() == 0
    monkeypatch.setattr(sys, "argv", ["impact.py", "--root", str(root), "--from", "req/v1", "--stage", "設計"])
    assert impact.main() == 0
    assert "要確認の組: 2 件" in capsys.readouterr().out


def test_版は_git_を_1_回の呼び出しでまとめて読む(tmp_path, monkeypatch):
    root = make(tmp_path)
    calls = []
    real = impact.subprocess.run
    monkeypatch.setattr(impact.subprocess, "run", lambda cmd, *a, **k: (calls.append(cmd), real(cmd, *a, **k))[1])
    snap = impact.snapshot(root, "req/v1")
    assert BR in snap and "月末に締める" in snap[BR]
    assert sum(1 for c in calls if "show" in c) == 0           # 1 ファイルずつ git show で読まない
    assert len(calls) <= 3


# ---------------------------------------------------------------- 段で分ける（統括の判断 2026-12-25: 間接の組は捨てず、後の段で確かめる組として残す）
def test_段で分けると_出す組と後の段で確かめる組の和は_分けないときの組と同じで_重ならない(tmp_path):
    root = make(tmp_path)
    edit(root, FR, "name: 受注登録,", "name: 受注登録（電話）,")
    split = impact.run_stage(root, "設計", "req/v1", None)
    whole = impact.run_stage(root, "設計", "req/v1", None, split=False)
    shown, later = {p["id"] for p in split["pairs"]}, {p["id"] for p in split["deferred"]}
    assert later and not shown & later                                   # 漏れも重なりも無い
    assert shown | later == {p["id"] for p in whole["pairs"]}
    assert whole["deferred"] == []
    # 後の段で確かめる組は、その段を確かめるときに要確認の組として出る
    unit = impact.run_stage(root, "単体テスト仕様", "req/v1", None)
    due = {p["id"] for p in split["deferred"] if p["due"] == "単体テスト仕様"}
    assert due <= {p["id"] for p in unit["pairs"]}


def test_後の段で確かめる組は記録に残り_その段で出して確かめるまで関門を止める(tmp_path):
    import yaml
    import onboarding
    root = make(tmp_path)
    edit(root, FR, "name: 受注登録,", "name: 受注登録（電話）,")
    res = impact.run_stage(root, "設計", "req/v1", None, record=True)
    for p in res["pairs"]:                                               # 設計の段の組を全部確かめた
        impact.confirm(root, p["id"], by="設計の担当", result="直した", today="2026-12-25")
    pid = "FN-001>specs/unit/main/rl-01.yaml"

    def gate():
        srcs, _ = onboarding.load_sources(root)
        return [(lv, c) for lv, c, _m in onboarding.check(srcs, gate=True)]
    assert ("エラー", "OB-C5") in gate()                                 # 後の段で確かめる組が残る間は止める
    row = next(i for i in yaml.safe_load((root / impact.REVIEWS).read_text(encoding="utf-8"))["items"] if i["id"] == pid)
    assert (row["status"], row["due"]) == (impact.DEFERRED, "単体テスト仕様")
    impact.run_stage(root, "設計", "req/v1", None, record=True)          # もう一度設計の段を回しても、確認済と後の段の組は変えない
    row = next(i for i in yaml.safe_load((root / impact.REVIEWS).read_text(encoding="utf-8"))["items"] if i["id"] == pid)
    assert row["status"] == impact.DEFERRED
    impact.run_stage(root, "単体テスト仕様", "req/v1", None, record=True)
    row = next(i for i in yaml.safe_load((root / impact.REVIEWS).read_text(encoding="utf-8"))["items"] if i["id"] == pid)
    assert row["status"] == "要確認"
    impact.confirm(root, pid, by="テストの担当", result="直さなくてよい", today="2026-12-25")
    assert ("エラー", "OB-C5") not in gate()


def test_段の名前は_1_か所の定数から引く():
    assert impact.STAGE_NAMES == ("決定", "要件", "設計", "受け入れ", "単体テスト仕様")
    assert impact.ORDER == {n: i for i, n in enumerate(impact.STAGE_NAMES)}
    assert {n for _, n in impact.STAGES} <= set(impact.STAGE_NAMES)
    src = (pathlib.Path(impact.__file__)).read_text(encoding="utf-8")
    body = src[src.index("STAGE_NAMES = "):]
    body = body[body.index("\n") + 1:]
    for n in impact.STAGE_NAMES:                                          # 定数の行の後に段の名前を文字で書かない（フェーズの原本に置き換えやすく）
        assert f'"{n}"' not in body, n


def test_原本が変わらない限り_段を替えて回し直しても確認済と要確認は戻らない(tmp_path):
    """独立レビュー rev83 の指摘 3。同じ ID を要件と設計の両方が持つと、段で指紋が変わり、確認済が後の段の組に戻っていた。"""
    import yaml
    root = make(tmp_path)
    edit(root, FR, "name: 受注登録,", "name: 受注登録（電話）,")

    def rows():
        return {i["id"]: i for i in yaml.safe_load((root / impact.REVIEWS).read_text(encoding="utf-8"))["items"]}
    a = impact.run_stage(root, "設計", "req/v1", None, record=True)         # 段 A で記録して確かめる
    for p in a["pairs"]:
        impact.confirm(root, p["id"], by="設計の担当", result="直した", today="2026-12-25")
    unit = "FN-001>specs/unit/main/rl-01.yaml"
    impact.run_stage(root, "単体テスト仕様", "req/v1", None, record=True)  # 段 B で記録（後の段の組が要確認になる）
    assert rows()[unit]["status"] == "要確認"
    impact.run_stage(root, "設計", "req/v1", None, record=True)            # 段 A に戻る: 要確認のまま（後の段の組に戻さない）
    assert rows()[unit]["status"] == "要確認"
    assert all(rows()[p["id"]]["status"] == "確認済" for p in a["pairs"])
    impact.confirm(root, unit, by="テストの担当", result="直さなくてよい", today="2026-12-25")
    for stage in ("設計", "単体テスト仕様", "設計"):                       # 確認済は、原本が変わらない限り、どの順に回しても残る
        impact.run_stage(root, stage, "req/v1", None, record=True)
        got = rows()
        assert got[unit]["status"] == "確認済" and got[unit]["by"] == "テストの担当", stage
        assert all(got[p["id"]]["status"] == "確認済" for p in a["pairs"]), stage
    edit(root, FR, "受注登録（電話）", "受注登録（電話・FAX）")               # 起点の中身が変われば、また出す
    impact.run_stage(root, "単体テスト仕様", "req/v1", None, record=True)
    assert rows()[unit]["status"] == "要確認"


# ---------------------------------------------------------------- 見直し（4904f372）の A: 変えた所 × 回す段 の表
# 組（起点 FN-001 × 下流のファイル）。段は下流のファイルの段
PAIRS = {
    "設計の機能一覧": ("FN-001>docs/02-design/01-functions/functions.yaml", "設計"),
    "設計の決定表": ("FN-001>specs/design/main/rules/rl-01.yaml", "設計"),
    "受け入れ": ("FN-001>specs/features/main/order.feature", "受け入れ"),
    "単体テスト仕様": ("FN-001>specs/unit/main/rl-01.yaml", "単体テスト仕様"),
}
DEC = "docs/00-project/decisions.yaml"
RL = "specs/design/main/rules/rl-01.yaml"
UT = "specs/unit/main/rl-01.yaml"
FEAT = "specs/features/main/order.feature"
# 回す段で、各組が前の段の ID から直に届くか（届かない組は「後の段で確かめる」。既存の決まり）
DIRECT = {"設計": {"設計の機能一覧", "設計の決定表", "受け入れ"}, "受け入れ": {"受け入れ", "単体テスト仕様"}, "単体テスト仕様": {"単体テスト仕様"}}
# 変えた所 → (ファイル, 前, 後, 確認済から戻る組, 理由)。戻るのは、起点 FN-001 の行のうち、組の下流のファイルの段より
# 前の段の行の中身（注記の欄を除く）が変わったときだけ。回す段より前の段の組も、記録の確認済の行は段を回すたびに今の原本と
# 比べ直すので要確認に戻す（見直し 7eb0726f の F。前は回す段の外の組を変えなかった）
CHANGES = [
    ("変更なし", None, None, None, set(), "何も変えずに段を替えて回し直す（指摘 3）。指紋は回す段に依らない"),
    ("決定", DEC, "decision: 締めは月末", "decision: 締めは月末と 20 日", set(),
     "決定 DC-001 は FN-001 の行ではない。下流は決定を affects・decision（根拠の欄）でしか指さず、根拠はたどらない（設計 6.1）"),
    ("要件", FR, "受注登録（電話）", "受注登録（電話・FAX）", {"設計の機能一覧", "設計の決定表", "受け入れ", "単体テスト仕様"},
     "FN-001 の要件の行は、どの組の下流のファイルより前の段"),
    ("要件の注記だけ", FR, "name: 受注登録（電話）,", "name: 受注登録（電話）, status: 確定,", set(),
     "status は注記の欄。指紋から除く"),
    ("設計（要件と同じ ID）", FNS, "rules: [RL-01]}", "rules: [RL-01], timeout: 30}", {"受け入れ", "単体テスト仕様"},
     "FN-001 の設計の行は、受け入れ・単体テスト仕様の組より前の段で、設計の組と同じ段（設計の組は設計チームが直す側）"),
    ("設計の注記だけ", FNS, "rules: [RL-01]}", "rules: [RL-01], note: 見直した}", set(), "note は注記の欄"),
    ("設計（設計だけの ID）", RL, "{id: R1, when: a, then: b}", "{id: R1, when: a, then: c}", set(),
     "RL-01 は FN-001 の行ではない（RL-01 を起点とする新しい組は別に出る）"),
    ("受け入れ", FEAT, "機能: 受注", "機能: 受注の登録", set(), "受け入れのファイルは下流。起点の行ではない"),
    ("単体テスト仕様", UT, "expected: b", "expected: c", set(), "単体テスト仕様は一番下流。起点の行ではない"),
]


def _all_confirmed(root):
    """要件の FN-001 を変え、設計 → 受け入れ → 単体テスト仕様の順に記録して、出た組を全部確認済にする。確認した段を返す。"""
    edit(root, FR, "name: 受注登録,", "name: 受注登録（電話）,")
    at = {}
    for stage in ("設計", "受け入れ", "単体テスト仕様"):
        res = impact.run_stage(root, stage, "req/v1", None, record=True)
        for p in res["pairs"]:
            impact.confirm(root, p["id"], by="担当", result="直した", today="2026-12-25")
            at.setdefault(p["id"], stage)
    return at


def _status(root):
    import yaml
    items = yaml.safe_load((root / impact.REVIEWS).read_text(encoding="utf-8"))["items"]
    return {i["id"]: i["status"] for i in items}


def _case_root(tmp_path, name):
    d = tmp_path / name
    d.mkdir()
    p = d / DEC
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("items:\n  - {id: DC-001, decision: 締めは月末, decided_on: 2026-12-01, decided_by: PM, affects: [FN-001]}\n",
                 encoding="utf-8")
    return make(d)


def test_変えた所と回す段の全部の組で_上流を変えたら戻り_下流や注記を変えても_段を替えても戻らない(tmp_path):
    bad, n = [], 0
    for change, rel, old, new, back, why in CHANGES:
        for stage in ("設計", "受け入れ", "単体テスト仕様"):
            root = _case_root(tmp_path, f"{len(bad)}-{n}")
            at = _all_confirmed(root)
            assert all(at.get(pid) for pid, _ in PAIRS.values()), at      # 4 組とも確認済にした（確認した段は組ごとに違う）
            if rel:
                edit(root, rel, old, new)
            impact.run_stage(root, stage, "req/v1", None, record=True)
            got = _status(root)
            for key, (pid, pstage) in PAIRS.items():
                n += 1
                in_scope = impact.ORDER[pstage] >= impact.ORDER[stage]
                want = "確認済"
                if key in back:   # 回す段より前の組は要確認（その段は済んでいて、後の段で確かめる先が無い）
                    want = impact.STALE if not in_scope or key in DIRECT[stage] else impact.DEFERRED
                if got.get(pid) != want:
                    bad.append((change, stage, key, f"確認した段 {at[pid]}", f"期待 {want}", f"実際 {got.get(pid)}", why))
    assert n == len(CHANGES) * 3 * len(PAIRS) == 108
    assert not bad, "\n".join(map(str, bad))


def test_何も変えずに段をどの順に回し直しても確認済は戻らない(tmp_path):
    import itertools
    for i, order in enumerate(itertools.permutations(("設計", "受け入れ", "単体テスト仕様"))):
        root = _case_root(tmp_path, f"p{i}")
        _all_confirmed(root)
        for stage in order + order:
            impact.run_stage(root, stage, "req/v1", None, record=True)
        got = _status(root)
        assert all(got[pid] == "確認済" for pid, _ in PAIRS.values()), (order, got)


def test_決定を変えても下流の組は出ないので_affects_の先を手で起点に足すと出力に出す(tmp_path):
    root = _case_root(tmp_path, "dc")
    edit(root, DEC, "decision: 締めは月末", "decision: 締めは月末と 20 日")
    res = impact.run_stage(root, "設計", "req/v1", None)
    assert [o["id"] for o in res["origins"]] == ["DC-001"] and res["pairs"] == []   # 今の決まり: 根拠の参照はたどらない
    md = impact.stage_markdown(res)
    assert "決定 DC-001 の変更は下流の組に出ない。affects の先 1 件（FN-001）を手で起点に足す" in md
    assert "--ids FN-001" in md
    other = _case_root(tmp_path, "fr")
    edit(other, FR, "name: 受注登録,", "name: 受注登録（電話）,")
    assert "決定の変更は" not in impact.stage_markdown(impact.run_stage(other, "設計", "req/v1", None))   # 決定が変わらなければ出さない


# ---------------------------------------------------------------- 見直し（7eb0726f）の F: 取り下げ・削除・付け替え・設計だけ
# 要件の FN-001 の行が無くなると、起点のいちばん前の行は設計の機能一覧の行になる。設計の行から同じ段の決定表へはたどらず
# （同じ段は、その段のチームが直す）、受け入れへは設計の段から届く。たどれない組は、回す段までの組は要確認、後の段の組は
# 「後の段で確かめる」に戻す（記録の確認済の行を今の原本と比べ直す。起点に出たかに依らない）
GONE = {"設計": {"設計の機能一覧", "設計の決定表"}, "受け入れ": {"受け入れ"}, "単体テスト仕様": {"単体テスト仕様"}}
ALL4 = set(PAIRS)
REQ_ROW = "  - {id: FN-001, name: 受注登録（電話）, br: [BR-001]}\n"
# (変えた所, 確認済にする前の変更, 確認済の後の変更, 戻る組, 回す段ごとの直に届く組, 理由)
CHANGES_F = [
    ("要件の変更を取り下げて元に戻す", (FR, "name: 受注登録,", "name: 受注登録（電話）,"), (FR, "受注登録（電話）", "受注登録"), ALL4, DIRECT,
     "下流は取り下げた変更に合わせたまま。比べる元と今が同じになり起点が 0 件でも、記録の指紋と今の原本は違う"),
    ("要件の行を消す", (FR, "name: 受注登録,", "name: 受注登録（電話）,"), (FR, REQ_ROW, ""), ALL4, GONE,
     "どの組の指紋にも要件の行が入っていた。残るのは設計の行で、たどれる先は上の GONE"),
    ("要件の ID を付け替える", (FR, "name: 受注登録,", "name: 受注登録（電話）,"), (FR, "{id: FN-001, name: 受注登録（電話）", "{id: FN-009, name: 受注登録（電話）"),
     ALL4, GONE, "FN-001 にとっては要件の行を消したのと同じ（FN-009 は下流の無い新しい起点）"),
    ("要件は同じで設計の行だけが変わる", (FNS, "rules: [RL-01]}", "rules: [RL-01], timeout: 30}"), (FNS, "timeout: 30", "timeout: 60"),
     {"受け入れ", "単体テスト仕様"}, DIRECT,
     "要件は比べる元と同じなので、設計の組はもともと出ない（記録に無い）。受け入れ・単体テスト仕様の組の指紋には設計の行が入る"),
]


def _confirmed_after(root, first):
    edit(root, *first)
    at = {}
    for stage in ("設計", "受け入れ", "単体テスト仕様"):
        for p in impact.run_stage(root, stage, "req/v1", None, record=True)["pairs"]:
            impact.confirm(root, p["id"], by="担当", result="直した", today="2026-12-25")
            at.setdefault(p["id"], stage)
    return at


def test_取り下げ_削除_付け替え_設計だけの変更でも_確認済を今の原本と比べ直して戻す(tmp_path):
    bad, n = [], 0
    for change, first, then, back, direct, why in CHANGES_F:
        for stage in ("設計", "受け入れ", "単体テスト仕様"):
            root = _case_root(tmp_path, f"f{len(bad)}-{n}")
            at = _confirmed_after(root, first)
            before = (root / then[0]).read_text(encoding="utf-8")
            edit(root, *then)
            assert (root / then[0]).read_text(encoding="utf-8") != before, change   # 書き換えが当たった
            impact.run_stage(root, stage, "req/v1", None, record=True)
            got = _status(root)
            for key, (pid, pstage) in PAIRS.items():
                n += 1
                if pid not in at:
                    want = None   # 確認済にしていない組（記録に無い）。比べ直しで新しく足さない
                elif key not in back:
                    want = "確認済"
                elif impact.ORDER[pstage] < impact.ORDER[stage] or key in direct[stage]:
                    want = impact.STALE
                else:
                    want = impact.DEFERRED
                if got.get(pid) != want:
                    bad.append((change, stage, key, f"確認した段 {at.get(pid)}", f"期待 {want}", f"実際 {got.get(pid)}", why))
    assert n == len(CHANGES_F) * 3 * len(PAIRS) == 48
    assert not bad, "\n".join(map(str, bad))


def test_決定の案内は決定ごとに件数と先頭_3_件だけを出す(tmp_path):
    root = _case_root(tmp_path, "dc5")
    many = ", ".join(f"FN-{i:03d}" for i in range(101, 106))
    (root / DEC).write_text("items:\n  - {id: DC-001, decision: 締めは月末, decided_on: 2026-12-01, decided_by: PM, affects: [FN-001]}\n"
                            f"  - {{id: DC-002, decision: 単位は個, decided_on: 2026-12-01, decided_by: PM, affects: [{many}]}}\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "2")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "tag", "-a", "req/v2", "-m", "v2")
    edit(root, DEC, "締めは月末", "締めは 20 日")
    edit(root, DEC, "単位は個", "単位はケース")
    md = impact.stage_markdown(impact.run_stage(root, "設計", "req/v2", None))
    lines = [line for line in md.splitlines() if line.startswith("決定 ")]
    assert len(lines) == 2   # 決定ごとに 1 行
    assert "決定 DC-002 の変更は下流の組に出ない。affects の先 5 件（FN-101・FN-102・FN-103 ほか 2 件）を手で起点に足す" in md
    assert "FN-104" not in md and "FN-105" not in md   # 先頭 3 件だけ（全部は --json の decision_affects）
    assert "--ids FN-101,FN-102,FN-103" in md


# ---------------------------------------------------------------- 見直し（205a8842）の H・I: 操作の並びで固定する
STAGE3 = ("設計", "受け入れ", "単体テスト仕様")
RENAME_FILE = "docs/00-project/renames.yaml"


def _round(root, base):
    """3 段を順に --record で回し、各段で出た組を全部確認する。出た組（要確認・後の段）の ID を返す。"""
    seen = set()
    for stage in STAGE3:
        res = impact.run_stage(root, stage, base, None, record=True)
        seen |= {p["id"] for p in res["pairs"]} | {p["id"] for p in res["deferred"]}
        for p in res["pairs"]:
            impact.confirm(root, p["id"], by="担当", result="直した", today="2026-12-25")
    return seen


def _open(root):
    return sorted(i for i, s in _status(root).items() if s != "確認済")


def test_H_取り下げて段を順に回し出た組を全部確認すると_関門は開く(tmp_path):
    for name, then in (("取り下げ", (FR, "受注登録（電話）", "受注登録")), ("行を消す", (FR, REQ_ROW, ""))):
        root = _case_root(tmp_path, name)
        _confirmed_after(root, (FR, "name: 受注登録,", "name: 受注登録（電話）,"))
        edit(root, *then)
        seen = _round(root, "req/v1")
        assert {pid for pid, _ in PAIRS.values()} <= seen, (name, seen)   # 4 組ともどこかの段の出力に出る
        assert _open(root) == [], (name, _open(root))                     # 行き止まりにならない（OB5 が 0 件）


def test_I_比べる元を進めた後の言い換えだけでは_確認済の組は戻らない(tmp_path):
    root = _case_root(tmp_path, "rn")
    _confirmed_after(root, (FR, "name: 受注登録,", "name: 受注登録（電話）,"))
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "2")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "tag", "-a", "req/v2", "-m", "v2")
    (root / RENAME_FILE).write_text("state_values:\n  - {old: 受注登録, new: 受注の登録}\n", encoding="utf-8")
    edit(root, FR, "受注登録（電話）", "受注の登録（電話）")
    for stage in STAGE3:
        res = impact.run_stage(root, stage, "req/v2", None, record=True)
        assert [o["kind"] for o in res["origins"] if o["id"] == "FN-001"] == ["言い換えだけ"]
        assert res["pairs"] == [] and res["deferred"] == [], stage
    assert _open(root) == []


# 試験の側の決め事（道具の式は写さない）: 組が見る行は、組の下流の段より前の置き場所の YAML にある起点 FN-001 の行。
# 注記の欄（この試験で足すのは status・note）と、名前の対応表の言い換え（受注の登録 → 受注登録）は中身に数えない
UP = {"設計": ("docs/00-project/", "docs/01-requirements/"),
      "受け入れ": ("docs/00-project/", "docs/01-requirements/", "docs/02-design/", "specs/design/"),
      "単体テスト仕様": ("docs/00-project/", "docs/01-requirements/", "docs/02-design/", "specs/design/", "specs/features/")}
NOTE_FIELDS = {"status", "note"}


def _plain(v):
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items() if k not in NOTE_FIELDS}
    if isinstance(v, list):
        return [_plain(x) for x in v]
    return v.replace("受注の登録", "受注登録") if isinstance(v, str) else v


def _upstream(root, pstage, origin="FN-001"):
    """組の下流の段より前の段の YAML から、起点の行を原本の控えから直に拾う（ファイル → 注記と言い換えを除いた行）。"""
    import yaml
    out = {}
    for f in sorted(root.rglob("*.yaml")):
        rel = f.relative_to(root).as_posix()
        if not rel.startswith(UP[pstage]) or rel == impact.REVIEWS:
            continue
        doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        rows = doc.get("items") if isinstance(doc, dict) and isinstance(doc.get("items"), list) else [doc]
        for r in rows:
            if isinstance(r, dict) and r.get("id") == origin:
                out[rel] = _plain(r)
    return out


STAGE_OF_PAIR = {pid: st for pid, st in PAIRS.values()}


class _Seq:
    """操作の並びを当てる小さな案件。要件の FN-001 と設計の機能一覧の FN-001 を、試験の側の model から書く。"""

    def __init__(self, root):
        self.root, self.base, self.tags, self.n = root, "req/v1", 1, 0
        self.model = {"present": True, "name": "受注登録", "note": False, "moved_id": False, "design": True, "timeout": 0}
        self.base_model = dict(self.model)
        self.out: dict[str, dict] = {}        # 直前の回しで要確認に出た組 → そのときの上流の行
        self.confirmed: dict[str, dict] = {}  # 確認済にした組 → 確認したときの上流の行
        (root / RENAME_FILE).write_text("state_values:\n  - {old: 受注登録, new: 受注の登録}\n", encoding="utf-8")

    def write(self):
        m, rows = self.model, []
        if m["present"]:
            note = ", status: 確定" if m["note"] else ""
            rows.append(f"  - {{id: {'FN-009' if m['moved_id'] else 'FN-001'}, name: {m['name']}{note}, br: [BR-001]}}\n")
        rows.append("  - {id: FN-002, name: 在庫照会, br: [BR-000]}\n")
        (self.root / FR).write_text("items:\n" + "".join(rows), encoding="utf-8")
        t = f", timeout: {m['timeout']}" if m["timeout"] else ""
        (self.root / FNS).write_text("items:\n" + (f"  - {{id: FN-001, screens: [SC-001], rules: [RL-01]{t}}}\n" if m["design"] else "  []\n"),
                                     encoding="utf-8")

    def snap(self, pid):
        return _upstream(self.root, STAGE_OF_PAIR.get(pid, "単体テスト仕様"))

    def run(self, stages):
        self.out = {}
        for stage in stages:
            for p in impact.run_stage(self.root, stage, self.base, None, record=True)["pairs"]:
                self.out[p["id"]] = self.snap(p["id"])

    def do(self, op, rng):
        m = self.model
        if op == "変える":
            self.n += 1
            m.update(present=True, moved_id=False, name=f"受注登録{self.n}")
        elif op == "元に戻す":
            self.model = m = dict(self.base_model)
        elif op == "行を消す":
            m["present"] = False
        elif op == "ID を付け替える":
            m["moved_id"] = m["present"]
        elif op == "言い換えだけ":
            m["name"] = m["name"].replace("受注登録", "受注の登録")
        elif op == "注記だけ":
            m["note"] = not m["note"]
        elif op == "設計の行を変える":
            self.n += 1
            m.update(design=True, timeout=self.n)
        elif op == "設計の行を消す":
            m["design"] = False
        elif op == "比べる元を進める":
            self.tags += 1
            git(self.root, "add", "-A")
            git(self.root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-m", op)
            git(self.root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "tag", "-a", f"req/v{self.tags}", "-m", op)
            self.base, self.base_model = f"req/v{self.tags}", dict(m)
        elif op == "段を 1 つ回す":
            self.run([rng.choice(STAGE3)])
        elif op == "3 段を順に回す":
            self.run(STAGE3)
        elif op == "出た組を全部確認する":
            for pid, k in self.out.items():
                impact.confirm(self.root, pid, by="担当", result="直した", today="2026-12-25")
                self.confirmed[pid] = k
            self.out = {}
        self.write()


SEQ_OPS = ("変える", "元に戻す", "行を消す", "ID を付け替える", "言い換えだけ", "注記だけ", "設計の行を変える", "設計の行を消す",
           "比べる元を進める", "段を 1 つ回す", "3 段を順に回す", "出た組を全部確認する")
# 必ず入れる並び: 版の承認（比べる元を進める）→ 注記か言い換え → 設計の行の変更・削除（見直し 753a96ef の穴）
SEQ_FIXED = [[a, b, c] for a in ("比べる元を進める",) for b in ("注記だけ", "言い換えだけ") for c in ("設計の行を変える", "設計の行を消す")]
SEQ_FIXED += [["比べる元を進める", "注記だけ", "言い換えだけ", "設計の行を変える"], ["設計の行を変える", "比べる元を進める", "言い換えだけ", "設計の行を消す"]]
SEQ_CHUNKS = 4


def _seqs():
    import random
    rng = random.Random(20261225)
    out = SEQ_FIXED + [[rng.choice(SEQ_OPS) for _ in range(rng.choice((4, 5)))] for _ in range(100)]
    assert set(SEQ_OPS) <= {op for s in out for op in s}
    return out


def _check_seq(root, seq, rng):
    """並びを当て、3 段を順に回して出た組を全部確認する。破れがあれば文を返す。"""
    s = _Seq(root)
    for op in ("変える", "3 段を順に回す", "出た組を全部確認する", *seq):
        s.do(op, rng)
    must = {pid for pid, k0 in s.confirmed.items() if k0 != s.snap(pid)}   # 確認した時から中身が変わった組
    seen = _round(root, s.base)
    bad = []
    if not must <= seen:
        bad.append(f"黙って通る: {' → '.join(seq)}。出なかった組 {sorted(must - seen)}")
    if _open(root):
        bad.append(f"行き止まり: {' → '.join(seq)}。残った組 {_open(root)}")
    return bad


@__import__("pytest").mark.parametrize("chunk", range(SEQ_CHUNKS))
def test_操作の並びのどれでも_行き止まりにならず_黙って通らない(tmp_path, chunk):
    """要件を変えて 4 組を確認済にした後、操作を並べる（必ず入れる並び 6 本と、種を決めた乱数で 4〜5 個の並び 100 本。
    全部の操作が出る。4 つに分けて並べて回す）。並びの後に 3 段を順に回して出た組を全部確認したとき、
    (1) 関門が 0 件になる (2) 確認した時から、組の下流の段より前の起点の行（注記と言い換えを除く。試験の側で原本から
    直に拾う）が変わった組は、どこかの段の出力に出る。"""
    import random
    seqs = _seqs()
    bad = []
    for k in range(chunk, len(seqs), SEQ_CHUNKS):
        bad += _check_seq(_case_root(tmp_path, f"s{k}"), seqs[k], random.Random(k))
    assert not bad, "\n".join(bad)


def test_版の承認の後に要件は注記か言い換えだけ_設計の行は中身を変えると_受け入れと単体の組が出る(tmp_path):
    for name, req in (("注記だけ", ("name: 受注登録（電話）,", "name: 受注登録（電話）, status: 確定,")),
                      ("言い換えだけ", ("受注登録（電話）", "受注の登録（電話）"))):
        root = _case_root(tmp_path, name)
        _confirmed_after(root, (FR, "name: 受注登録,", "name: 受注登録（電話）,"))
        git(root, "add", "-A")
        git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "2")
        git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "tag", "-a", "req/v2", "-m", "v2")
        (root / RENAME_FILE).write_text("state_values:\n  - {old: 受注登録, new: 受注の登録}\n", encoding="utf-8")
        edit(root, FR, *req)
        edit(root, FNS, "rules: [RL-01]}", "rules: [RL-01], timeout: 30}")
        seen = _round(root, "req/v2")
        assert {PAIRS["受け入れ"][0], PAIRS["単体テスト仕様"][0]} <= seen, (name, seen)
        assert PAIRS["設計の機能一覧"][0] not in seen   # 設計の組の見る行（要件の行）は注記か言い換えだけ
        assert _open(root) == []


# ---------------------------------------------------------------- 記録の file が決まった置き場所の外（後でやること 433）
@pytest.mark.parametrize("status", ["要確認", "後の段で確かめる", "確認済"])
@pytest.mark.parametrize("record", [[], ["--record"]])
def test_記録の_file_が決まった置き場所の外なら_落ちずに行を言って_0_でない値で終わる(tmp_path, monkeypatch, capsys, status, record):
    root = make(tmp_path)
    good = {"id": "FN-002>docs/02-design/01-functions/functions.yaml", "origin": "FN-002",
            "file": "docs/02-design/01-functions/functions.yaml", "status": "要確認"}
    bad = {"id": "FN-001>メモ/手書き.yaml", "origin": "FN-001", "file": "メモ/手書き.yaml", "status": status, "fingerprint": "0" * 12}
    ledger = root / impact.REVIEWS
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text(yaml.safe_dump({"items": [good, bad]}, allow_unicode=True), encoding="utf-8")
    before = ledger.read_bytes()
    monkeypatch.setattr(sys, "argv", ["impact.py", "--root", str(root), "--from", "req/v1", "--stage", "設計", *record])
    assert impact.main() == 2
    err = capsys.readouterr().err
    assert bad["id"] in err and f"file: {bad['file']}" in err and impact.REVIEWS in err
    assert good["id"] not in err
    assert ledger.read_bytes() == before, "止まるときは記録を書き換えない"


# ---------------------------------------------------------------- 原本の書き方に欄が増えたとき（機能要件の守る原則など）
FR_ROW = "docs/01-requirements/03-system/functional-requirements.yaml"
NEW_FIELDS = ("br: [BR-001], when: [電話を受けたとき], main_br: BR-001, principles: [{number: 1, text: 二重に登録しない, basis: [{name: 決め}]}], "
              "principles_retired: [{number: 2, reason: やめた}]}")


def _write(root, rel, a, b):
    p = root / rel
    t = p.read_text(encoding="utf-8")
    assert a in t
    p.write_text(t.replace(a, b), encoding="utf-8")


def _commit(root, tag):
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", tag)
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "tag", "-a", tag, "-m", tag)


def test_決まった名前の欄を足しただけなら_要確認にせず件数だけ出す(tmp_path):
    root = make(tmp_path)
    _write(root, FR_ROW, "br: [BR-001]}", NEW_FIELDS)
    _write(root, "docs/02-design/01-functions/functions.yaml", "rules: [RL-01]}", "rules: [RL-01], principle_checks: [{principle: 1, units: [UT-001]}]}")
    for stage in ("設計", "受け入れ"):
        res = impact.run_stage(root, stage, None, None)
        assert [(o["id"], o["kind"]) for o in res["origins"]] == [("FN-001", "欄を足しただけ")]
        assert res["pairs"] == [] and res["deferred"] == []
        assert "欄を足しただけ 1 件" in impact.stage_markdown(res)
    rows = impact.run(root, None, None)
    assert [(c["id"], c["change"]) for c in rows["changed"]] == [("FN-001", "欄を足しただけ")] and rows["downstream"] == []


def test_欄を足すのと一緒に中身を変えたら_今までどおり要確認にする(tmp_path):
    root = make(tmp_path)
    _write(root, FR_ROW, "name: 受注登録, br: [BR-001]}", "name: 受注の登録と変更, " + NEW_FIELDS)
    res = impact.run_stage(root, "設計", None, None)
    assert [o["kind"] for o in res["origins"]] == ["中身"] and res["pairs"]
    assert impact.run(root, None, None)["downstream"]


def test_2_回目からの変更は_今までどおり中身の変更にする(tmp_path):
    root = make(tmp_path)
    _write(root, FR_ROW, "br: [BR-001]}", NEW_FIELDS)
    _commit(root, "req/v2")
    _write(root, FR_ROW, "二重に登録しない", "二重に登録したら知らせる")
    res = impact.run_stage(root, "設計", "req/v2", None)
    assert [o["kind"] for o in res["origins"]] == ["中身"] and res["pairs"]


def test_ほかの欄を足したときは_今までどおり中身の変更にする(tmp_path):
    root = make(tmp_path)
    _write(root, FR_ROW, "br: [BR-001]}", "br: [BR-001], rules: [二重に登録しない]}")
    assert [o["kind"] for o in impact.run_stage(root, "設計", None, None)["origins"]] == ["中身"]


def test_欄を足しただけなら_確認済の組も戻らない(tmp_path):
    root = make(tmp_path)
    _write(root, FR_ROW, "name: 受注登録", "name: 受注の登録")
    got = impact.run_stage(root, "設計", None, None, record=True)
    for pair in got["pairs"] + got["deferred"]:
        impact.confirm(root, pair["id"], "確かめた人", "直さなくてよい")
    _commit(root, "req/v2")
    _write(root, FR_ROW, "br: [BR-001]}", NEW_FIELDS)
    res = impact.run_stage(root, "設計", "req/v2", None, record=True)
    assert res["pairs"] == [] and [o["kind"] for o in res["origins"]] == ["欄を足しただけ"]


# ---------------------------------------------------------------- 記録の items の書き方（backlog 629）
def _ledger_rows(root):
    return yaml.safe_load((root / impact.REVIEWS).read_text(encoding="utf-8"))["items"]


def _write_rows(root, items):
    (root / impact.REVIEWS).write_text(yaml.safe_dump({"items": items}, allow_unicode=True, sort_keys=False), encoding="utf-8")


@pytest.mark.parametrize("other", [{"fingerprint": "0" * 12}, {"fingerprint": "0" * 12, "status": "確認済", "by": "別の人", "result": "直した"}],
                         ids=["別の枝は要確認", "別の枝は確認済"])
@pytest.mark.parametrize("after", [True, False], ids=["後ろに足す", "前に足す"])
def test_2_つの枝の記録で同じ組が_2_行並んでも_確かめれば止まらない(tmp_path, other, after):
    """2 つの枝の記録を両方残すと、同じ組が 2 行並ぶ。confirm と run_stage が別の行を見ると、確かめても要確認のまま止まり続ける。"""
    root = make(tmp_path)
    edit(root, FR, "name: 受注登録,", "name: 受注登録（電話）,")
    impact.run_stage(root, "設計", "req/v1", None, record=True)
    mine = _ledger_rows(root)
    theirs = [dict(x, **other) for x in mine]
    _write_rows(root, mine + theirs if after else theirs + mine)
    res = impact.run_stage(root, "設計", "req/v1", None, record=True)   # 記録してから確かめる（手順どおり）
    assert {p["id"] for p in res["pairs"] + res["deferred"]} == {x["id"] for x in mine} and res["confirmed"] == []
    for p in res["pairs"] + res["deferred"]:
        impact.confirm(root, p["id"], by="担当", result="直した", today="2027-01-01")
    res = impact.run_stage(root, "設計", "req/v1", None, record=True)
    assert res["pairs"] + res["deferred"] == [] and {p["id"] for p in res["confirmed"]} == {x["id"] for x in mine}
    ids = [x["id"] for x in _ledger_rows(root)]
    assert len(ids) == len(set(ids)), "同じ組の行は 1 つにまとめる"


def test_片方の枝だけ確認済の組は_要確認のままにする(tmp_path):
    root = make(tmp_path)
    edit(root, FR, "name: 受注登録,", "name: 受注登録（電話）,")
    got = impact.run_stage(root, "設計", "req/v1", None, record=True)
    mine = _ledger_rows(root)
    done = [dict(x, status="確認済", by="別の人", result="直した") for x in mine]
    for items in (mine + done, done + mine):
        _write_rows(root, items)
        res = impact.run_stage(root, "設計", "req/v1", None)
        assert {p["id"] for p in res["pairs"]} == {p["id"] for p in got["pairs"]} and res["confirmed"] == []


@pytest.mark.parametrize("items", [5, "abc", {"id": "FN-001>x"}, ["abc"], [{"origin": "FN-001", "file": FNS, "status": "要確認"}]],
                         ids=["数", "文字", "辞書", "行が文字", "行に id が無い"])
def test_記録の_items_が崩れていたら_所を言って止め_記録を書かない(tmp_path, monkeypatch, capsys, items):
    root = make(tmp_path)
    ledger = root / impact.REVIEWS
    ledger.parent.mkdir(parents=True, exist_ok=True)
    _write_rows(root, items)
    before = ledger.read_bytes()
    for record in (False, True):
        with pytest.raises(ValueError, match=r"impact-reviews\.yaml の items"):
            impact.run_stage(root, "設計", "req/v1", None, record=record)
    with pytest.raises(ValueError, match=r"impact-reviews\.yaml の items"):
        impact.confirm(root, "FN-001>x", by="担当", result="直した")
    monkeypatch.setattr(sys, "argv", ["impact.py", "--root", str(root), "--from", "req/v1", "--stage", "設計", "--record"])
    assert impact.main() == 2 and "items" in capsys.readouterr().err
    assert ledger.read_bytes() == before
