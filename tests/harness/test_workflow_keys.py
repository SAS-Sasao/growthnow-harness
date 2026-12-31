"""配る workflow の鍵の渡し方と版の固定（backlog 624）。値は環境変数で渡し、コマンドの引数と記録に出さない。"""
import os
import pathlib
import re
import subprocess

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
DIRS = ("payload/.github/workflows", "payload-infra/.github/workflows", ".github/workflows")
WORKFLOWS = sorted(p for d in DIRS for p in (ROOT / d).glob("*.yml"))
EXACT = re.compile(r"^(@[a-z0-9-]+/)?[a-z0-9._-]+@\d+\.\d+\.\d+$")


def steps(path: pathlib.Path):
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    for job_name, job in data["jobs"].items():
        for step in job.get("steps") or []:
            yield job_name, job, step


def code(script: str) -> str:
    """コメントを除き、行の継ぎ（行末の \\）をつないだ run の中身。"""
    text = "\n".join(x for x in script.splitlines() if not x.lstrip().startswith("#"))
    return text.replace("\\\n", " ")


def runs():
    for path in WORKFLOWS:
        for job_name, job, step in steps(path):
            if "run" in step:
                env = {**(job.get("env") or {}), **(step.get("env") or {})}
                yield f"{path.relative_to(ROOT).as_posix()}:{job_name}", env, code(step["run"])


def test_neonctl_の版は_インフラの道具の版と同じ():
    import sys
    sys.path.insert(0, str(ROOT / "payload-infra" / "tools"))
    import tool_check
    wf = yaml.safe_load((ROOT / "payload/.github/workflows/poc-deploy.yml").read_text(encoding="utf-8"))
    env = wf["jobs"]["deploy"].get("env") or {}
    assert env.get("NEON_CLI") == f"neonctl@{tool_check.TOOLS['neonctl']['pin']}"
    deploy = yaml.safe_load((ROOT / "payload/.github/workflows/deploy.yml").read_text(encoding="utf-8"))
    assert env.get("VERCEL_CLI") == deploy["jobs"]["poc"]["env"]["VERCEL_CLI"]


def test_見る_workflow_がある():
    names = {p.relative_to(ROOT).as_posix() for p in WORKFLOWS}
    assert {"payload/.github/workflows/poc-deploy.yml", "payload-infra/.github/workflows/infra-plan.yml"} <= names


def test_鍵の値を引数に書かない():
    """--token などの引数と、run の中への secret の式の埋め込みは、プロセスの一覧と記録に値が出る。"""
    bad = []
    for where, _, script in runs():
        for pattern in (r"--token\b", r"--api-key\b", r"\$\{\{[^}]*secrets\.", r"(--env|--build-env)[ =]+[A-Za-z_]\w*="):
            if re.search(pattern, script):
                bad.append((where, pattern))
    assert bad == []


def test_npx_で呼ぶ道具は版を固定する():
    bad = []
    for where, env, script in runs():
        for spec in re.findall(r"\bnpx\s+(?:--yes\s+|-y\s+)*(\"?\$?\{?[@\w./-]+\}?\"?)", script):
            name = spec.strip('"').strip("${}")
            value = str(env.get(name, spec.strip('"')))
            if not EXACT.match(value):
                bad.append((where, spec, value))
    assert bad == []


def test_Vercel_の_CLI_を呼ぶ_job_は_Node_22_以上():
    bad = []
    for path in WORKFLOWS:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for name, job in data["jobs"].items():
            text = " ".join(str(s.get("run", "")) for s in job.get("steps") or [])
            if not ("VERCEL_CLI" in text or "vercel@" in text):
                continue
            node = [str(s.get("with", {}).get("node-version", "")) for s in job["steps"]
                    if str(s.get("uses", "")).startswith("actions/setup-node")]
            if not node or int(node[0].split(".")[0] or 0) < 22:
                bad.append((path.name, name, node))
    assert bad == []


FAKE_NPX = """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$ARGS_LOG"
case "$*" in
  *"branches get"*) exit 1 ;;
  *"connection-string"*) echo "$FAKE_DB_URL" ;;
  *deploy*) printf '%s\\n' "${DATABASE_URL:-}" > "$DEPLOY_ENV_LOG"; echo "https://poc.example.invalid" ;;
esac
"""


@pytest.mark.skipif(os.name == "nt", reason="bash の段を動かす")
def test_poc_deploy_を偽の_npx_で通すと_鍵と接続の文字列が引数と記録に出ない(tmp_path):
    fake = tmp_path / "bin" / "npx"
    fake.parent.mkdir()
    fake.write_text(FAKE_NPX, encoding="utf-8")
    fake.chmod(0o755)
    secret = {"VERCEL_TOKEN": "tok-SENTINEL", "NEON_API_KEY": "neon-SENTINEL"}
    db_url = "postgres://poc:pw-SENTINEL@db.example.invalid/neondb"
    outputs: dict[str, str] = {}

    def value(expr):
        def one(m):
            kind, name = m.group(1).split(".")[0], m.group(1).split(".")[-1]
            return {"secrets": secret.get(name, ""), "vars": f"v-{name}", "inputs": "poc-1",
                    "steps": outputs.get(name, "")}[kind]
        return re.sub(r"\$\{\{\s*([\w.]+)\s*\}\}", one, str(expr))

    logs = []
    for _, job, step in steps(ROOT / "payload/.github/workflows/poc-deploy.yml"):
        if "run" not in step:
            continue
        work = tmp_path / "w"
        work.mkdir(exist_ok=True)
        env = {"PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}", "HOME": str(tmp_path), "FAKE_DB_URL": db_url,
               "ARGS_LOG": str(tmp_path / "args"), "DEPLOY_ENV_LOG": str(tmp_path / "deploy-env"),
               "GITHUB_OUTPUT": str(tmp_path / "out"), "GITHUB_STEP_SUMMARY": str(tmp_path / "summary")}
        env.update({k: value(v) for k, v in {**(job.get("env") or {}), **(step.get("env") or {})}.items()})
        p = subprocess.run(["bash", "-eo", "pipefail", "-c", value(step["run"])], cwd=work, env=env,
                           capture_output=True, text=True, timeout=60)
        assert p.returncode == 0, p.stderr
        logs.append(p.stdout + p.stderr)
        if (tmp_path / "out").exists():
            outputs.update(x.split("=", 1) for x in (tmp_path / "out").read_text(encoding="utf-8").splitlines())

    args = (tmp_path / "args").read_text(encoding="utf-8")
    shown = "\n".join(x for x in "".join(logs).splitlines() if not x.startswith("::add-mask::"))
    summary = (tmp_path / "summary").read_text(encoding="utf-8")
    for sentinel in ("tok-SENTINEL", "neon-SENTINEL", "pw-SENTINEL"):
        assert sentinel not in args and sentinel not in shown and sentinel not in summary, sentinel
    # 接続の文字列は、引数でなく環境変数で Vercel の CLI に届く
    assert (tmp_path / "deploy-env").read_text(encoding="utf-8").strip() == db_url
    assert re.search(r"deploy --prebuilt .*--env DATABASE_URL(\s|$)", args), args
    assert "https://poc.example.invalid" in summary
