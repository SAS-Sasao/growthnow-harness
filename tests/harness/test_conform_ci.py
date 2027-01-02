"""案件の CI（payload/.github/workflows/ci.yml）が、自分の定義を持つ案件で、部品ごとに適合の試しを回すことの試験。"""
import pathlib

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
JOBS = yaml.safe_load((ROOT / "payload/.github/workflows/ci.yml").read_text(encoding="utf-8"))["jobs"]


def test_適合の試しを_部品ごとに_上限の時間を持つ_job_で回す():
    """部品の無い案件でも「-」の 1 組が、無いことを確かめて合格する。組が 0 個だと job が飛び、まとめの「飛ばしは不合格」と食い違う。"""
    job = JOBS["conform"]
    assert job["needs"] == "plan" and "if" not in job and job["timeout-minutes"] <= 30
    assert job["strategy"] == {"fail-fast": False, "matrix": {"part": "${{ fromJSON(needs.plan.outputs.parts) }}"}} and job["env"] == {"PART": "${{ matrix.part }}"}
    assert job["steps"][0]["with"]["fetch-depth"] == 0                     # 承認された入口かを、main の記録と照らすため
    (step,) = [s for s in job["steps"] if "conform.py" in s.get("run", "")]
    assert 'tools/stacks/conform.py run "$PART"' in step["run"] and "--only" not in step["run"] and '--base' in step["run"]
    assert "if" not in step and "pipefail" in step["run"] and "||" not in step["run"] and "${{" not in step["run"]
    assert "continue-on-error" not in job and not [s for s in job["steps"] if "continue-on-error" in s]


def test_まとめの_job_が_適合の試しの結果も待つ():
    assert "conform" in JOBS["test"]["needs"]
