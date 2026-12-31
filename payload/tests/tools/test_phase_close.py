"""tools/phase_close.py（フェーズ完了の確認と台帳）と、台帳の Excel。"""
import pathlib
import subprocess
import textwrap

import pytest
import yaml

import phase_close as PC

ROOT = pathlib.Path(__file__).resolve().parents[2]

PLAN = """
    meta: {title: PJ 計画}
    schedule:
      - {wbs: "2", task: 要件定義, start: "2027-03-01", end: "2027-05-28", after: []}
    master_schedule:
      phases:
        - {id: PH-1, name: 提案と契約, start: "2027-01", end: "2027-03", wbs: ["1"]}
        - {id: PH-2, name: 要件定義, start: "2027-03", end: "2027-05", wbs: ["2"], gate: req/v1}
    wbs:
      items:
        - {phase: "2", area: 共通, scope: 共通, task: 要件定義, deliverable: 業務要件定義書, start: "2027-03-01", end: "2027-03-31", status: 完了, actual_start: "2027-03-02", actual_end: "2027-04-02", steps: []}
        - {phase: "2", area: 共通, scope: 共通, task: 要件定義, deliverable: システム要件定義書, start: "2027-04-01", end: "2027-04-30", status: 作業中, actual_start: "2027-04-05", steps: []}
"""
RISKS = """
    items:
      - {id: IS-01, kind: 課題, text: a, status: 対応中, owner: PM, due: "2027-05-01"}
      - {id: IS-02, kind: 課題, text: b, status: 完了}
      - {id: RK-01, kind: リスク, text: c, status: 未着手}
"""
INQ = """
    items:
      - {id: INQ-001, question: a, stage: 要件, status: 送付済み}
      - {id: INQ-002, question: b, stage: 設計, status: 下書き}
      - {id: INQ-003, question: c, stage: 要件, status: 反映済み}
      - {id: INQ-004, question: d, stage: 設計, status: 下書き, needed_by: 要件定義}
"""


def make(tmp: pathlib.Path, gate_log: bool = False) -> pathlib.Path:
    files = {PC.PLAN: PLAN, PC.RISKS: RISKS, PC.INQUIRIES: INQ}
    if gate_log:
        files[PC.GATE_LOG] = "gates:\n  - {gate: req, version: req/v1, open: []}\n"
    for rel, body in files.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body).lstrip(), encoding="utf-8")
    return tmp


def ledger(root):
    return yaml.safe_load((root / PC.FILE).read_text(encoding="utf-8"))


def test_台帳は大日程のフェーズから作り_ある行は変えない(tmp_path, capsys):
    root = make(tmp_path)
    assert PC.init(root, False) == 0
    d = ledger(root)
    assert [p["id"] for p in d["phases"]] == ["PH-1", "PH-2"] and d["phases"][0]["status"] == "未着手"
    ph2 = [c for c in d["conditions"] if c["phase"] == "PH-2"]
    assert [c["check"] for c in ph2] == ["ゲートの記録", "PR", "問合せ", "課題", "WBS", "取り決め"]   # 取り決めは要件定義のフェーズだけ（kickoff.py）
    assert "ゲートの記録" not in [c["check"] for c in d["conditions"] if c["phase"] == "PH-1"]   # フェーズゲートが無い
    text = (root / PC.FILE).read_text(encoding="utf-8")
    (root / PC.FILE).write_text(text.replace("approver: ''", "approver: 要件の承認の会議", 1), encoding="utf-8")
    plan = (root / PC.PLAN).read_text(encoding="utf-8").replace("  phases:\n", "  phases:\n    - {id: PH-0, name: 準備}\n")
    (root / PC.PLAN).write_text(plan, encoding="utf-8")
    assert PC.init(root, False) == 0
    d = ledger(root)
    assert [p["id"] for p in d["phases"]] == ["PH-1", "PH-2", "PH-0"] and d["phases"][0]["approver"] == "要件の承認の会議"
    assert PC.init(root, False) == 0 and "足すフェーズは無い" in capsys.readouterr().out


def test_確認は条件と数を出し_applyでだけ台帳に書く(tmp_path, capsys):
    root = make(tmp_path)
    PC.init(root, False)
    before = (root / PC.FILE).read_text(encoding="utf-8")
    assert PC.check(root, "PH-2", None, False) == 0
    out = capsys.readouterr().out
    assert "未回答の問合せ 2 件・残る課題 1 件" in out and (root / PC.FILE).read_text(encoding="utf-8") == before
    assert PC.check(root, "PH-2", None, True) == 0
    d = ledger(root)
    row = d["phases"][1]
    res = {c["check"]: c["result"] for c in d["conditions"] if c["phase"] == "PH-2"}
    assert res == {"ゲートの記録": "満たさない", "PR": "未確認", "問合せ": "満たさない", "課題": "満たす", "WBS": "満たさない",
                   "取り決め": "対象外"}   # 取り決めの原本が無い案件（PJ 管理チームを回していない）は対象外
    assert row["status"] == "実施中" and row["open_inquiries"] == 2 and row["open_issues"] == 1
    assert row["actual_start"] == "2027-03-02" and row["actual_end"] == ""     # 終わっていない作業がある
    assert (root / PC.FILE).read_text(encoding="utf-8").startswith("# フェーズ完了台帳の原本")


def test_問合せは回答の要る時期を先に見て_フェーズとの対応で数える(tmp_path):
    root = make(tmp_path)
    (root / PC.INQUIRIES).write_text(textwrap.dedent("""
        items:
          - {id: INQ-001, question: a, stage: 要件, status: 下書き, needed_by: 提案}
          - {id: INQ-002, question: b, stage: 要件, status: 下書き}
          - {id: INQ-003, question: c, stage: 要件, status: 下書き, needed_by: 設計}
          - {id: INQ-004, question: d, stage: 設計, status: 下書き}
        """), encoding="utf-8")
    plan = yaml.safe_load((root / PC.PLAN).read_text(encoding="utf-8"))
    plan["master_schedule"]["phases"] += [{"id": "PH-3", "name": "設計", "gate": "spec/v1"}, {"id": "PH-4", "name": "実装"}]
    got = {p["id"]: PC.open_inquiries(root, plan, p) for p in PC.master_phases(plan)}
    assert got["PH-1"] == ["INQ-001"]                                        # ゲートの無い提案のフェーズは、提案までに要るものだけ
    assert got["PH-2"] == ["INQ-001", "INQ-002"]                             # 段が要件でも、設計までと決めたものは数えない
    assert got["PH-3"] == got["PH-4"] == ["INQ-001", "INQ-002", "INQ-003", "INQ-004"]


def test_承認は条件を満たすか理由があるときだけ記録し_基準を取る(tmp_path, capsys):
    root = make(tmp_path, gate_log=True)
    PC.init(root, False)
    PC.check(root, "PH-2", None, True)
    assert PC.approve(root, "PH-2", "要件の承認の会議", "2027-05-28", "") == 1
    assert ledger(root)["phases"][1]["status"] == "実施中"
    assert PC.approve(root, "PH-2", "要件の承認の会議", "2027-05-28", "残る作業は設計で行う") == 0
    row = ledger(root)["phases"][1]
    assert (row["status"], row["approved_by"], row["approved_on"], row["baseline_on"]) == ("承認済", "要件の承認の会議", "2027-05-28", "2027-05-28")
    assert row["approve_reason"] == "残る作業は設計で行う" and row["plan_end"] == "2027-05"
    assert PC.check(root, "PH-2", None, True) == 1                            # 承認済は書き換えない
    assert PC.approve(root, "PH-2", "x", "2027-06-01", "y") == 1
    assert ledger(root)["phases"][1]["approved_on"] == "2027-05-28"


def test_すべて満たせば承認待ち(tmp_path, monkeypatch):
    root = make(tmp_path, gate_log=True)
    (root / PC.INQUIRIES).write_text("items: []\n", encoding="utf-8")
    plan = (root / PC.PLAN).read_text(encoding="utf-8").replace("status: 作業中", "status: 完了, actual_end: \"2027-05-10\"")
    (root / PC.PLAN).write_text(plan, encoding="utf-8")
    monkeypatch.setattr(PC, "pr_result", lambda r, n: (PC.MET, f"PR #{n} はマージされている"))
    PC.init(root, False)
    assert PC.check(root, "PH-2", 7, True) == 0
    row = ledger(root)["phases"][1]
    assert row["status"] == "承認待ち" and row["pr"] == 7 and row["actual_end"] == "2027-05-10"
    assert PC.approve(root, "PH-2", "会議", "2027-05-28", "") == 0


def test_承認の時点で確かめ直し_基準の_commit_は_main_にあるものを書く(tmp_path, monkeypatch):
    root = make(tmp_path, gate_log=True)
    (root / PC.INQUIRIES).write_text("items: []\n", encoding="utf-8")
    plan = (root / PC.PLAN).read_text(encoding="utf-8").replace("status: 作業中", "status: 完了, actual_end: \"2027-05-10\"")
    (root / PC.PLAN).write_text(plan, encoding="utf-8")
    monkeypatch.setattr(PC, "pr_result", lambda r, n: (PC.MET, f"PR #{n} はマージされている"))
    PC.init(root, False)
    PC.check(root, "PH-2", 7, True)
    assert ledger(root)["phases"][1]["status"] == "承認待ち"
    git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *a],
                                    cwd=root, check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-qm", "main")
    on_main = git("rev-parse", "--short", "HEAD")
    git("switch", "-qc", "work")
    git("commit", "-qm", "branch", "--allow-empty")
    # check の後に問合せが増えた: 台帳の結果は古いので、承認の時点の原本で止める
    (root / PC.INQUIRIES).write_text("items:\n  - {id: INQ-009, question: a, stage: 要件, status: 下書き}\n", encoding="utf-8")
    assert PC.approve(root, "PH-2", "会議", "2027-05-28", "") == 1
    assert ledger(root)["phases"][1]["status"] == "承認待ち"
    assert PC.approve(root, "PH-2", "会議", "2027-05-28", "設計で答える") == 0
    d = ledger(root)
    row = d["phases"][1]
    assert row["baseline_commit"] == on_main and row["open_inquiries"] == 1
    assert next(c for c in d["conditions"] if c["phase"] == "PH-2" and c["check"] == "問合せ")["result"] == "満たさない"


def test_台帳の_Excel_は表紙_フェーズ_条件_改版履歴(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    root = make(tmp_path)
    PC.init(root, False)
    d = next(x for x in yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))["documents"] if x["id"] == "DOC-P16")
    out = tmp_path / "p16.xlsx"
    assert PC.build({"phases": ledger(root)}, d, out, "2027-05-28", "v1案", "試し") == []
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames[0] == "表紙" and wb.sheetnames[1:3] == ["1.フェーズ", "2.完了の条件"]
    ws = wb["1.フェーズ"]
    assert [ws.cell(row=4, column=c).value for c in (2, 3, 11)] == ["フェーズ", "状態", "未回答の問合せ"]
    assert ws.cell(row=6, column=2).value == "要件定義" and wb["2.完了の条件"].cell(row=5, column=2).value == "提案と契約"
