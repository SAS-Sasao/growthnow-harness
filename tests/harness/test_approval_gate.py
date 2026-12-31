"""本番へ反映する job は、承認する人の設定が無ければ止まる（backlog 632）。

API の応答の形は GitHub の公式の説明（REST の deployments/environments・deployments/branch-policies）の項目に合わせた見本で、
実際の実行では確かめていない。偽の gh が見本を返し、道具は手元の bash と同じ呼び方で動かす。"""
import json
import os
import pathlib
import subprocess
import sys

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
TOOL = ROOT / "payload/tools/approval_gate.py"
COPY = ROOT / "payload-infra/tools/approval_gate.py"
JOBS = [("payload/.github/workflows/deploy.yml", "aws"), ("payload-infra/.github/workflows/infra-apply.yml", "aws")]
REVIEWERS = {"id": 1, "node_id": "x", "type": "required_reviewers", "prevent_self_review": True,
             "reviewers": [{"type": "User", "reviewer": {"login": "approver"}}]}
CUSTOM = {"protected_branches": False, "custom_branch_policies": True}


def env_body(rules, policy=CUSTOM, name="production"):
    return {"id": 1, "name": name, "protection_rules": rules, "deployment_branch_policy": policy}


def branches(*rows):
    return {"total_count": len(rows), "branch_policies": [{"id": i, "name": n, "type": t} for i, (n, t) in enumerate(rows)]}


FAKE_GH = f"""#!{sys.executable}
import json, os, sys
open(os.environ["GH_ARGS"], "a").write(" ".join(sys.argv[1:]) + "\\n")
replies = json.loads(os.environ["GH_REPLIES"])
path = sys.argv[2]
key = "policies" if "deployment-branch-policies" in path else "environment"
code, body = replies.get(key, [1, "gh: Not Found (HTTP 404)"])
if code:
    sys.stderr.write(body + "\\n")
    sys.exit(code)
sys.stdout.write(body if isinstance(body, str) else json.dumps(body))
"""


def gate(tmp_path, environment=None, policies=None, approval=None):
    fake = tmp_path / "bin" / "gh"
    fake.parent.mkdir(exist_ok=True)
    fake.write_text(FAKE_GH, encoding="utf-8")
    fake.chmod(0o755)
    replies = {k: v for k, v in (("environment", environment), ("policies", policies)) if v is not None}
    env = {"PATH": f"{fake.parent}{os.pathsep}/usr/bin{os.pathsep}/bin", "GH_REPLIES": json.dumps(replies),
           "GH_ARGS": str(tmp_path / "args"), "GITHUB_REPOSITORY": "o/r", "GITHUB_STEP_SUMMARY": str(tmp_path / "summary")}
    if approval is not None:
        env["DEPLOY_APPROVAL"] = approval
    p = subprocess.run([sys.executable, str(TOOL), "--environment", "production"], env=env, cwd=tmp_path,
                       capture_output=True, text=True, timeout=60)
    summary = (tmp_path / "summary").read_text(encoding="utf-8") if (tmp_path / "summary").exists() else ""
    return p, summary


pytestmark = pytest.mark.skipif(os.name == "nt", reason="偽の gh は sh で動かす")


def test_承認する人があれば通す(tmp_path):
    p, summary = gate(tmp_path, [0, env_body([{"type": "wait_timer", "wait_timer": 1}, REVIEWERS])])
    assert p.returncode == 0, p.stdout + p.stderr
    assert "承認する人の設定あり" in p.stdout and "承認する人の設定あり" in summary
    assert (tmp_path / "args").read_text().split() == ["api", "repos/o/r/environments/production"]


@pytest.mark.parametrize("rules", [[], [{"type": "branch_policy"}], [{**REVIEWERS, "reviewers": []}]],
                         ids=["決まりが無い", "枝の絞りだけ", "承認する人が空"])
def test_承認する人が無ければ止め_直し方を出す(tmp_path, rules):
    p, summary = gate(tmp_path, [0, env_body(rules)])
    assert p.returncode == 1
    for text in (p.stdout, summary):
        assert "承認する人が設定されていない" in text and "Required reviewers" in text


@pytest.mark.parametrize("reply", [
    [1, "gh: Not Found (HTTP 404)"], [1, "gh: Resource not accessible by integration (HTTP 403)"],
], ids=["環境が無い", "権限が足りない"])
def test_読めなければ通さず_読めなかったことと直し方を出す(tmp_path, reply):
    p, summary = gate(tmp_path, reply, approval="branch-only")
    assert p.returncode == 1
    assert "読めない" in summary and "actions: read" in summary and reply[1].split("(")[1][:8] in summary


@pytest.mark.parametrize("body", [
    "<html>", "[]", "{}", {"name": "production"}, {"name": "production", "protection_rules": None},
    env_body([REVIEWERS], name="staging"),
], ids=["JSON でない", "配列", "空", "決まりの項目が無い", "決まりが null", "別の environment"])
def test_応答の形が違えば通さない(tmp_path, body):
    p, summary = gate(tmp_path, [0, body], approval="branch-only")
    assert p.returncode == 1 and "応答の形が違う" in summary


def test_使えないプランの例外は_枝が_main_だけなら通し_承認なしと毎回出す(tmp_path):
    p, summary = gate(tmp_path, [0, env_body([])], [0, branches(("main", "branch"))], approval="branch-only")
    assert p.returncode == 0, p.stdout + p.stderr
    assert "承認する人なしで反映する" in p.stdout and "承認する人なしで反映する" in summary
    assert "repos/o/r/environments/production/deployment-branch-policies" in (tmp_path / "args").read_text()


@pytest.mark.parametrize(("policy", "policies"), [
    (None, None),
    ({"protected_branches": True, "custom_branch_policies": False}, None),
    (CUSTOM, [0, branches(("main", "branch"), ("release/*", "branch"))]),
    (CUSTOM, [0, branches(("*", "branch"))]),
    (CUSTOM, [0, branches(("main", "tag"))]),
    (CUSTOM, [0, branches()]),
    (CUSTOM, [1, "gh: Resource not accessible by integration (HTTP 403)"]),
    (CUSTOM, [0, {"total_count": 2, "branch_policies": [{"name": "main", "type": "branch"}]}]),
    (CUSTOM, [0, "[]"]),
], ids=["絞りなし", "保護した枝の全部", "ほかの枝もある", "全部の枝", "タグ", "空", "読めない", "続きの頁がある", "別の形"])
def test_例外でも_枝の絞りが_main_だけでなければ止める(tmp_path, policy, policies):
    p, summary = gate(tmp_path, [0, env_body([], policy)], policies, approval="branch-only")
    assert p.returncode == 1 and "main だけ" in summary


def test_承認する人があれば_例外の変数は要らないと知らせる(tmp_path):
    p, summary = gate(tmp_path, [0, env_body([REVIEWERS])], approval="branch-only")
    assert p.returncode == 0 and "DEPLOY_APPROVAL は要らない" in summary and "承認する人なしで反映する" not in summary


@pytest.mark.parametrize("value", ["", "yes", "Branch-Only ", "branch_only"])
def test_例外の値は_branch_only_だけ(tmp_path, value):
    p, _ = gate(tmp_path, [0, env_body([])], [0, branches(("main", "branch"))], approval=value)
    assert p.returncode == 1


def test_アプリとインフラの道具は同じ():
    assert TOOL.read_bytes() == COPY.read_bytes()


@pytest.mark.parametrize(("path", "name"), JOBS)
def test_本番の_job_は_資格を引き受ける前に承認の設定を確かめる(path, name):
    data = yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))
    job = data["jobs"][name]
    assert job["environment"] == "production"
    assert job["permissions"] == {"contents": "read", "id-token": "write", "actions": "read"}
    steps = job["steps"]
    found = [i for i, s in enumerate(steps) if "tools/approval_gate.py" in str(s.get("run", ""))]
    assert len(found) == 1, found
    step = steps[found[0]]
    assert step["run"].strip() == "python3 tools/approval_gate.py --environment production"
    assert step["env"] == {"GH_TOKEN": "${{ github.token }}", "DEPLOY_APPROVAL": "${{ vars.DEPLOY_APPROVAL }}"}
    assert "if" not in step and "continue-on-error" not in step
    # 資格を引き受ける段より前。その前にあってよいのは、コードと道具の取り出しと、デプロイの門番（job の最初の実行。test_deploy_gate）だけ
    creds = next(i for i, s in enumerate(steps) if "configure-aws-credentials" in str(s.get("uses", "")))
    assert found[0] < creds
    for before in steps[:found[0]]:
        assert str(before.get("uses", "")).split("@")[0] in ("actions/checkout", "astral-sh/setup-uv") \
            or "tools/deploy_gate.py check" in before.get("run", ""), before


def test_承認なしの決まりの_PoC_の_job_は変えない():
    for path, name in (("payload/.github/workflows/deploy.yml", "poc"), ("payload-infra/.github/workflows/infra-apply.yml", "poc")):
        job = yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))["jobs"][name]
        assert "approval_gate" not in str(job) and "permissions" not in job


def test_説明に_例外の変数の使いどころと_確かめていないことを書く():
    for path in ("payload/.claude/HARNESS.md", "payload-infra/README.md"):
        text = (ROOT / path).read_text(encoding="utf-8")
        line = next(x for x in text.splitlines() if "`DEPLOY_APPROVAL`" in x)
        assert "branch-only" in line and "承認する人を設定できる案件では使わない" in line, path
        assert "approval_gate" in text and "実際の実行では確かめていない" in text, path
