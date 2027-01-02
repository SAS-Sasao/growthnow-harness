"""外部結合の相手の模擬を、夜の試験で本当に起こす job（nightly.yml の partner-mock）。"""
import pathlib
import sys

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
CASE = ROOT / "tests/harness/partner-mock-case"


def jobs():
    return yaml.safe_load((ROOT / ".github/workflows/nightly.yml").read_text(encoding="utf-8"))["jobs"]


def test_模擬を起こす_job_は_10_分以内で_案件と同じ台本を打ち_落ちたら知らせる():
    job = jobs()["partner-mock"]
    assert job["timeout-minutes"] <= 10
    runs = "\n".join(s.get("run", "") for s in job["steps"])
    assert "tools/partner_mock.py" in runs and "tools/partner_mock_try.py" in runs and "partner-mock-case" in runs
    report = jobs()["report"]
    assert "partner-mock" in report["needs"] and "needs.partner-mock.result" in report["if"]


@pytest.mark.listing
def test_材料の案件は_模擬の種類を全部通す(tmp_path):
    sys.path.insert(0, str(ROOT / "payload/tools"))
    try:
        import partner_mock as PM
    finally:
        sys.path.pop(0)
    items = yaml.safe_load((CASE / PM_SOURCE).read_text(encoding="utf-8"))["items"]
    plans = PM.plan(items)
    assert {(p["mock"], "受" in p["direction"]) for p in plans} >= {("sftp", True), ("sftp", False), ("wiremock", False), ("wiremock", True), ("caller", True)}
    api = next(p for p in plans if p["id"] == "IF-03")
    assert {"再送", "件数", "文字コード"} <= set(api["needs"]) and "{" in api["itf"]["path"] and "?" in api["itf"]["path"]


PM_SOURCE = "docs/02-design/03-interfaces/interfaces.yaml"
