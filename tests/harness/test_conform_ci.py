"""案件の CI（payload/.github/workflows/ci.yml）が、自分の定義を持つ案件で、部品ごとに適合の試しを回すことの試験。"""
import json
import pathlib
import re
import subprocess

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
MINUTES = "${{ fromJSON(vars.CONFORM_MINUTES || '30') }}"                     # 延ばす口は 1 つ。決めなければ、今までと同じ 30 分
JOBS = yaml.safe_load((ROOT / "payload/.github/workflows/ci.yml").read_text(encoding="utf-8"))["jobs"]


def test_適合の試しを_部品ごとに_上限の時間を持つ_job_で回す():
    """部品の無い案件でも「-」の 1 組が、無いことを確かめて合格する。組が 0 個だと job が飛び、まとめの「飛ばしは不合格」と食い違う。"""
    job = JOBS["conform"]
    assert job["needs"] == "plan" and "if" not in job and job["timeout-minutes"] == MINUTES
    assert job["strategy"] == {"fail-fast": False, "matrix": {"part": "${{ fromJSON(needs.plan.outputs.parts) }}"}} and job["env"] == {"PART": "${{ matrix.part }}", "MINUTES": MINUTES.replace("fromJSON(", "").replace(")", "")}
    assert job["steps"][0]["with"]["fetch-depth"] == 0                     # 承認された入口かを、main の記録と照らすため
    (step,) = [s for s in job["steps"] if "conform.py" in s.get("run", "")]
    assert 'tools/stacks/conform.py run "$PART"' in step["run"] and "--only" not in step["run"] and '--base' in step["run"]
    assert "if" not in step and "pipefail" in step["run"] and "||" not in step["run"] and "${{" not in step["run"]
    assert "continue-on-error" not in job and not [s for s in job["steps"] if "continue-on-error" in s]


def test_まとめの_job_が_適合の試しの結果も待つ():
    assert "conform" in JOBS["test"]["needs"]


@pytest.mark.parametrize("minutes,seconds", [("30", 1500), ("90", 5100)])
def test_件の上限は_job_の上限より5分短い(tmp_path, minutes, seconds):
    """件の側が先に時間切れになれば、どこまで進んだかと延ばす所が出る。job が先に切れると、何も残らない。既定は、道具の既定と同じ 1500 秒。"""
    (step,) = [s for s in JOBS["conform"]["steps"] if "conform.py" in s.get("run", "")]
    (tmp_path / "uv").write_text('#!/bin/sh\necho "$@"\n', encoding="utf-8")
    (tmp_path / "uv").chmod(0o755)
    p = subprocess.run(["bash", "-c", step["run"]], capture_output=True, text=True, env={"PATH": f"{tmp_path}:/usr/bin:/bin", "PART": "api", "MINUTES": minutes})
    assert p.returncode == 0 and re.search(r"--limit (\d+)", p.stdout)[1] == str(seconds), p.stdout + p.stderr
    assert minutes != "30" or "\nLIMIT = 1500 " in (ROOT / "payload/tools/stacks/conform.py").read_text(encoding="utf-8")


def test_まとめの_job_は_延ばした上限で時間切れを見分ける():
    (limits,) = [s["env"]["LIMITS"] for s in JOBS["test"]["steps"] if "LIMITS" in s.get("env", {})]
    assert '"conform": ${{ vars.CONFORM_MINUTES || \'30\' }}' in limits
    assert json.loads(re.sub(r"\$\{\{.*?\}\}", "30", limits))["conform"] == 30
