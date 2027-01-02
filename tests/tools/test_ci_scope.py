"""案件の CI の範囲（tools/ci_scope.py）のテスト。全部を回す条件を守る。
workflow の形は、汎用版の tests/harness/test_project_ci.py が見る（案件が自分の workflow を足したり直したりしても落ちないように）。"""
import json
import os
import pathlib
import subprocess
import sys

import pytest

import ci_scope as S

REPO = pathlib.Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("changed, head, labels, event", [
    (["docs/02-design/x.yaml"], "chore/harness-sync-0.9.0-abc1234", [], "pull_request"),   # 同期の PR
    (["docs/02-design/x.yaml"], "work", ["full-test"], "pull_request"),
    (["docs/02-design/x.yaml"], "work", ["harness-sync"], "pull_request"),
    ([], "", [], "workflow_dispatch"),
    (None, "work", [], "pull_request"),                                                     # 変わったファイルが分からない
    ([], "work", [], "pull_request"),
    (["tools/render.py"], "work", [], "pull_request"),
    (["tests/tools/test_render.py"], "work", [], "pull_request"),
    (["tests/conftest.py"], "work", [], "pull_request"),
    (["templates/estimate/defaults.yaml"], "work", [], "pull_request"),
    ([".claude/hooks/x.py"], "work", [], "pull_request"),
    ([".github/workflows/ci.yml"], "work", [], "pull_request"),
    ([".harness/lock.yaml"], "work", [], "pull_request"),
    (["pyproject.toml"], "work", [], "pull_request"),
    (["uv.lock"], "work", [], "pull_request"),
    (["docs/documents.yaml"], "work", [], "pull_request"),
    (["docs/lists.yaml"], "work", [], "pull_request"),
    (["docs/a.yaml", "tools/spec_check.py"], "", [], "push"),
])
def test_同期の_PR_と道具の側を変えたときは全部を回す(changed, head, labels, event):
    assert S.full_reason(changed, head, labels, event)
    assert S.pytest_args(REPO, changed, head, labels, event) == []


@pytest.mark.parametrize("changed", [
    ["docs/01-requirements/02-business/business-requirements.yaml", "deliverables/index.html"],
    ["specs/unit/a.yaml", "src/app.py", "db/schema.sql", "tests/unit/test_a.py", "README.md", "project.yaml"],
])
def test_ふだんの_PR_は重いテストだけを外す(changed):
    assert S.full_reason(changed, "work", ["bug"], "pull_request") is None
    args = S.pytest_args(REPO, changed, "work", ["bug"], "pull_request")
    assert args and all(a.startswith("--ignore=tests/tools/test_") for a in args)
    ignored = {a.split("/")[-1] for a in args}
    assert ignored == set(S.HEAVY)
    assert "test_check_levels.py" not in ignored and "test_ci_scope.py" not in ignored


def test_作った成果物の記録だけでは全部を回さない():
    """記録は文書を作り直すたびに変わる。道具の側に数えると、文書だけの PR でも毎回全部が回る。"""
    changed = ["docs/01-requirements/shared/inquiries.yaml", ".harness/made-files.txt"]
    assert S.full_reason(changed, "req/x", [], "pull_request") is None
    assert S.full_reason([*changed, ".harness/lock.yaml"], "req/x", [], "pull_request")


def test_重いテストの一覧のファイルは全部ある():
    missing = [n for n in S.HEAVY if not (REPO / "tests/tools" / n).is_file()]
    assert not missing, f"名前を変えたか消した。tools/ci_scope.py の HEAVY を直す: {missing}"


def test_CI_SCOPE_が無ければ全部を回し_auto_のときだけ絞る(monkeypatch, capsys, tmp_path):
    """手元や、汎用版の E2E（案件の workflow の run をそのまま回す）では絞らない。"""
    monkeypatch.delenv("CI_SCOPE", raising=False)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    assert S.main() == 0 and capsys.readouterr().out.strip() == ""
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"pull_request": {"labels": [{"name": "full-test"}]}}), encoding="utf-8")
    monkeypatch.setenv("CI_SCOPE", "auto")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setenv("GITHUB_HEAD_REF", "work")
    monkeypatch.setattr(S, "changed_files", lambda root, event_name, payload: ["docs/a.yaml"])
    assert S.main() == 0 and capsys.readouterr().out.strip() == ""                       # ラベル
    event.write_text(json.dumps({"pull_request": {"labels": []}}), encoding="utf-8")
    assert S.main() == 0 and "--ignore=tests/tools/test_render.py" in capsys.readouterr().out


def test_変わったファイルは_PR_は_base_との差_push_は前との差(tmp_path):
    import shutil
    import subprocess
    if shutil.which("git") is None:
        pytest.skip("git が無い")

    def git(*a):
        return subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True, text=True).stdout.strip()

    def commit(name):
        (tmp_path / name).write_text("x", encoding="utf-8")
        git("add", name)
        git("commit", "-q", "-m", name)
        return git("rev-parse", "HEAD")

    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    first = commit("a")
    commit("日本語.txt")
    commit("b")
    assert S.changed_files(tmp_path, "pull_request", {}) == ["b"]                              # HEAD^1（base の先端）との差
    assert S.changed_files(tmp_path, "push", {"before": first}) == ["b", "日本語.txt"]
    assert S.changed_files(tmp_path, "push", {"before": "0" * 40}) is None                     # 新しい枝
    assert S.changed_files(tmp_path, "push", {}) is None


@pytest.mark.parametrize("skip", ["1", ""])
def test_CI_SKIP_E2E_があれば_e2e_のシナリオと_tests_e2e_を理由つきで飛ばす(tmp_path, skip):
    """案件の CI は画面を通す結合を回さない。手元（CI_SKIP_E2E が無い）では回る。"""
    files = {
        "tests/conftest.py": (REPO / "tests/conftest.py").read_text(encoding="utf-8"),
        "pytest.ini": "[pytest]\nmarkers =\n  e2e\n  api\nbdd_features_base_dir = .\n",
        "a.feature": "Feature: f\n\n  @e2e\n  Scenario: screen\n    Given x\n\n  @api\n  Scenario: api\n    Given x\n",
        "tests/steps/test_steps.py": "from pytest_bdd import given, scenarios\nscenarios('a.feature')\n\n@given('x')\ndef x():\n    pass\n",
        "tests/e2e/test_screen.py": "def test_screen():\n    pass\n",
        "tests/unit/test_logic.py": "def test_logic():\n    pass\n",
    }
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    env = {**os.environ, "CI_SKIP_E2E": skip}
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", "tests"], cwd=tmp_path, env=env,
                       capture_output=True, text=True, encoding="utf-8", check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    if skip:
        assert "2 passed, 2 skipped" in r.stdout and "画面を通す結合" in r.stdout
    else:
        assert "4 passed" in r.stdout
