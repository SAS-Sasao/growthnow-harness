"""人の指摘の台帳（docs/00-project/lead/feedback.yaml と tools/feedback_ledger.py。backlog 346）。

人の指摘を受けたら、原文・目的・仕分け・行き先・止める検査を 1 行に残し、どの案件にも要るもの（a・c）は
汎用版への要望（harness-feedback.yaml の HF）に上げる。流れ漏れ（欄の空き・行き先の無い a・2 回目の印の無い行）を落とす。"""
import pathlib
import shutil

import pytest
import yaml

import feedback_ledger as FL
import lead_authority as LA

ROOT = pathlib.Path(__file__).resolve().parents[2]


def put(root, path, data):
    p = root / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data if isinstance(data, str) else yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")


def row(**kw):
    base = {"id": "FB-0001", "date": "2026-12-24", "said": "報告は作業名でしてほしい", "purpose": "人が番号を引かずに読めるように",
            "sort": "a", "dest": "HF-001", "stop": "lead_authority.py verify（受け箱の主語）", "cause": "道具の文が番号を主語にしていた。道具の文を直した",
            "status": "済"}
    base.update(kw)
    return base


def case(tmp_path, rows, hf=("HF-001",)):
    put(tmp_path, FL.HF, {"items": [{"id": h, "said": "x", "target": "skills/lead", "want": "y", "status": "未対応"} for h in hf]})
    put(tmp_path, FL.LEDGER, {"items": rows})
    return tmp_path


def test_そろった台帳は通る(tmp_path):
    assert FL.check(case(tmp_path, [row()])) == []


@pytest.mark.parametrize("key", ["said", "purpose", "sort", "dest", "stop", "cause"])
def test_欄が空なら落とす(tmp_path, key):
    fails = FL.check(case(tmp_path, [row(**{key: ""})]))
    assert len(fails) == 1 and "FB-0001" in fails[0] and key in fails[0]


@pytest.mark.parametrize("dest,ok", [
    ("HF-001", True),
    ("HF-009", False),                       # 要望の台帳に無い
    ("tools/pj_manage.py を直した", False),  # 案件の中だけ直して汎用版へ上げていない
])
def test_どの案件にも要る指摘は汎用版への要望に上げる(tmp_path, dest, ok):
    for sort in ("a", "c"):
        fails = FL.check(case(tmp_path, [row(sort=sort, dest=dest)]))
        assert (fails == []) is ok, fails
        if not ok:
            assert "HF" in fails[0]


def test_案件だけと人の好みは要望に上げなくてよい(tmp_path):
    assert FL.check(case(tmp_path, [row(sort="d", dest="docs/01-requirements/04-plan/plan.yaml の 6 章"),
                                    row(id="FB-0002", sort="b", dest="人のメモへの案（返答は短く）")])) == []


@pytest.mark.parametrize("stop,ok", [("なし: 文の書き方で、読む検査が無い", True), ("なし", False), ("なし:", False),
                                     ("test_pj_documents.py", True)])
def test_止めるが無いなら理由を書く(tmp_path, stop, ok):
    assert (FL.check(case(tmp_path, [row(stop=stop)])) == []) is ok


def test_仕分けは_a_から_d(tmp_path):
    assert "sort" in "\n".join(FL.check(case(tmp_path, [row(sort="e")])))


def test_2_回目は前の行と上げた対策を書く(tmp_path):
    first = row()
    again = row(id="FB-0002", repeat_of="FB-0001")
    assert "stronger" in "\n".join(FL.check(case(tmp_path, [first, again])))
    again["stronger"] = "指示の文 → verify の検査に上げた"
    assert FL.check(case(tmp_path, [first, again])) == []
    again["repeat_of"] = "FB-0099"
    assert "FB-0099" in "\n".join(FL.check(case(tmp_path, [first, again])))


def test_自分で気づいた行は実測と測り方が要る(tmp_path):
    """人の指摘でなく統括が自分で気づいた問題（by: self）は、実測（measured）と効果の測り方（measure）を書く（L14）。"""
    mine = row(by="self", said="全件のテストを 3 回回して待ちが実行の 4 倍")
    fails = "\n".join(FL.check(case(tmp_path, [mine])))
    assert "measured" in fails and "measure" in fails and "FL7" in fails
    mine.update(measured="33 件で待ち 8,771 秒・実行 2,076 秒", measure="待ち ÷ 実行を区切りごとに比べる")
    assert FL.check(case(tmp_path, [mine])) == []
    assert "by" in "\n".join(FL.check(case(tmp_path, [row(by="someone")])))
    assert FL.check(case(tmp_path, [row()])) == [], "人の指摘の行は今までどおり"


def test_番号は重ならない(tmp_path):
    assert "FB-0001" in "\n".join(FL.check(case(tmp_path, [row(), row()])))


def test_台帳が無ければ何も言わない(tmp_path):
    assert FL.check(tmp_path) == []


def test_統括の手元の台帳は_backlog_の番号か_PR_か作業の枝を行き先にする(tmp_path):
    p = tmp_path / "ledger.yaml"
    put(tmp_path, "ledger.yaml", {"items": [row(dest="backlog 346"), row(id="FB-0002", dest="PR #88"),
                                            row(id="FB-0003", dest="手元で直した"),
                                            row(id="FB-0004", dest="枝 feat/2026-12-24-x（PR はまだ）")]})
    fails = FL.check_file(p, home=True)
    assert len(fails) == 1 and "FB-0003" in fails[0]


def test_案件リードの_verify_も台帳を見る(tmp_path, monkeypatch):
    """止めは Skill の hooks でなく、設定の Stop の hook が回す verify に置く（Skill の hooks は担当の中では効かない）。"""
    monkeypatch.delenv(LA.BASE_ENV, raising=False)
    (tmp_path / "templates/standards").mkdir(parents=True)
    shutil.copy(ROOT / LA.DEFAULT, tmp_path / LA.DEFAULT)
    case(tmp_path, [row(dest="tools/pj_manage.py を直した")])
    assert any("FB-0001" in f for f in LA.verify(tmp_path))


@pytest.mark.parametrize("ledger", [None, {"items": []}, {"items": [row()]}], ids=["台帳が無い", "雛形のまま", "行がある"])
def test_台帳の道具は_台帳が無くても_雛形のままでも_行があっても動く(tmp_path, capsys, ledger):
    """台帳は同期しないファイル。前からある案件には無く、使い始めた案件では行が入る。"""
    put(tmp_path, FL.HF, {"items": [{"id": "HF-001"}]})
    if ledger is not None:
        put(tmp_path, FL.LEDGER, ledger)
    assert FL.main(["check", "--root", str(tmp_path)]) == 0
    assert "feedback_ledger: 0 件" in capsys.readouterr().out


def test_feedback_intake_の_Skill_があり_案件リードの手引きが指す():
    """この案件の台帳の中身は見ない（雛形の中身は、汎用版の tests/harness/test_shipped_tests_project.py が見る）。"""
    skill = (ROOT / ".claude/skills/feedback-intake/SKILL.md").read_text(encoding="utf-8")
    assert skill.startswith("---\nname: feedback-intake\n")
    for word in ("原文", "目的", "仕分け", "行き先", "止める", "2 回目", FL.LEDGER, FL.HF):
        assert word in skill, word
    conduct = (ROOT / ".claude/skills/lead/references/conduct.md").read_text(encoding="utf-8")
    assert "feedback-intake" in conduct
