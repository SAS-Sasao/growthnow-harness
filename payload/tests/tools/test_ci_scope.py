"""案件の CI の範囲（tools/ci_scope.py と .github/workflows）のテスト。必須の検査の名前と、全部を回す条件を守る。"""
import json
import pathlib

import pytest
import yaml

import ci_scope as S

REPO = pathlib.Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github/workflows"


def load(name: str) -> dict:
    wf = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    wf["on"] = wf.pop(True, wf.get("on"))   # YAML 1.1 では on が真偽値になる
    return wf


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


@pytest.mark.parametrize("name, job", [("ci.yml", "test"), ("spec-check.yml", "spec-check")])
def test_必須の検査は_どの_PR_でも必ず結果を返す(name, job):
    wf = load(name)
    on = wf["on"]["pull_request"] or {}
    assert not set(on) & {"paths", "paths-ignore", "branches", "branches-ignore"}
    assert job in wf["jobs"] and "if" not in wf["jobs"][job] and "name" not in wf["jobs"][job] and "needs" not in wf["jobs"][job]


def test_全部の_job_に時間の上限がある():
    missing = [f"{p.name}:{k}" for p in sorted(WORKFLOWS.glob("*.yml"))
               for k, j in yaml.safe_load(p.read_text(encoding="utf-8"))["jobs"].items() if not j.get("timeout-minutes")]
    assert not missing, missing


def test_CI_のテストは範囲を道具に聞き_飛んだ理由と時間を出し_案件のテストは全部回す():
    job = load("ci.yml")["jobs"]["test"]
    assert job["timeout-minutes"] == 30
    steps = {s.get("name") or s.get("uses") or s.get("run"): s for s in job["steps"]}
    assert steps["actions/checkout@v4"]["with"]["fetch-depth"] == 0
    step = steps["テスト"]
    assert step["env"] == {"CI_SCOPE": "auto"}                  # ${{ }} を使わない（汎用版の E2E が run をそのまま回せる）
    run = step["run"]
    assert "${{" not in run and "tools/ci_scope.py" in run
    assert run.count("-rs") == 2 and run.count("--durations=0") == 2
    assert "pytest -q -rs -n auto --dist loadfile --durations=0 --durations-min=1 tests/tools $args" in run
    assert "--ignore=tests/tools || [ $? -eq 5 ]" in run        # 案件のテストは並べずに全部（無ければ 5）
    assert any("spec_check.py --build" in s.get("run", "") for s in job["steps"])
