"""PJ 管理チーム（/pm-team）と PJ 開始前の取り決め（docs/00-project/kickoff.yaml）のシナリオ（外の輪）。

各シナリオは 前提 → 操作 → 結果 の順に書く。振る舞いの細部は単体の仕様（tests/tools/specs/kickoff.yaml）と
tests/tools/test_kickoff.py（内の輪）が持つ。backlog 116・121・124・125。
"""
import pathlib
import subprocess
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "kickoff.py"
CHECKLIST = ROOT / "templates" / "checklists" / "pj-kickoff.yaml"


def run(root: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), "--root", str(root), *args],
                          capture_output=True, text=True, encoding="utf-8", timeout=120)


def project(tmp_path: pathlib.Path) -> pathlib.Path:
    """取り決めの原本がまだ無い案件（00-project だけある）。"""
    (tmp_path / "docs" / "00-project").mkdir(parents=True)
    (tmp_path / "docs" / "01-requirements" / "02-business").mkdir(parents=True)
    (tmp_path / "docs" / "01-requirements" / "04-plan").mkdir(parents=True)
    return tmp_path


def required_questions(choice: str = "") -> list[dict]:
    items = yaml.safe_load(CHECKLIST.read_text(encoding="utf-8"))["items"]
    return [i for i in items if i.get("required") and (not i.get("when") or choice in i["when"])]


def test_シナリオ1_空の見本から始めると決めていない取り決めが問いの一覧で出る(tmp_path):
    # 前提: 取り決めの原本が無い案件
    root = project(tmp_path)
    # 操作: 空の見本を置き、問いの一覧を出し、検査する
    r = run(root, "init")
    assert r.returncode == 0, r.stderr
    kickoff = root / "docs" / "00-project" / "kickoff.yaml"
    assert kickoff.exists(), "init で取り決めの原本ができる"
    q = run(root, "questions")
    c = run(root, "check")
    # 結果: 必須の問い（開発方式を決める前なのでアジャイルの問いは出ない）が全部、未決として出る
    assert q.returncode == 0, q.stderr
    for item in required_questions():
        assert item["id"] in q.stdout, f"{item['id']} の問いが一覧に無い"
    assert "KO.1.3" not in q.stdout, "開発方式を決める前にアジャイルの契約前の確認は問わない"
    # 結果: 検査は未記入を PK1 で知らせ、止める（終了コード 1）
    assert c.returncode == 1
    assert "PK1" in c.stdout
    # 結果: 空の見本は 9 つの合意の単位を全部持つ（合意の状態を書く所がある）
    doc = yaml.safe_load(kickoff.read_text(encoding="utf-8"))
    groups = yaml.safe_load(CHECKLIST.read_text(encoding="utf-8"))["groups"]
    assert set(doc["agreements"]) == set(groups)
    assert all(a["status"] == "未確認" for a in doc["agreements"].values())
