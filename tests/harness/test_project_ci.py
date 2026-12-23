"""案件へ配る CI（payload/.github/workflows）の形を守るテスト。必須の検査の名前・どの PR でも結果が返ること・時間の上限。"""
from __future__ import annotations

import importlib.util
import pathlib

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((ROOT / "payload/.github/workflows").glob("*.yml"))


def load(name: str) -> dict:
    wf = yaml.safe_load((ROOT / "payload/.github/workflows" / name).read_text(encoding="utf-8"))
    wf["on"] = wf.pop(True, wf.get("on"))   # YAML 1.1 では on が真偽値になる
    return wf


@pytest.mark.parametrize("name, job", [("ci.yml", "test"), ("spec-check.yml", "spec-check")])
def test_必須の検査は_どの_PR_でも必ず結果を返す(name, job):
    wf = load(name)
    on = wf["on"]["pull_request"] or {}
    assert not set(on) & {"paths", "paths-ignore", "branches", "branches-ignore"}
    assert job in wf["jobs"] and not set(wf["jobs"][job]) & {"if", "name", "needs", "strategy"}


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_全部の_job_に時間の上限がある(path):
    jobs = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]
    assert not [k for k, j in jobs.items() if not j.get("timeout-minutes")]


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


def test_案件の_CI_が全部を回す同期の枝の名前は_sync_projects_の切る枝と同じ():
    spec = importlib.util.spec_from_file_location("ci_scope", ROOT / "payload/tools/ci_scope.py")
    ci_scope = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ci_scope)
    assert f'branch = f"{ci_scope.SYNC_PREFIX}{{' in (ROOT / "bin/sync_projects.py").read_text(encoding="utf-8")
