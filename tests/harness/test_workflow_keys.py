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
        for pattern in (r"--token\b", r"--api-key\b", r"\$\{\{[^}]*secrets\.", r"(--env|--build-env)[ =]+[A-Za-z_]\w*=",
                        r"(vercel|VERCEL_CLI)[^\n]*\s-[eb][ =]+[A-Za-z_]\w*="):
            if re.search(pattern, script):
                bad.append((where, pattern))
    assert bad == []


def test_鍵を持つ環境変数は_引数にも記録にも展開しない():
    """secret（と接続の文字列）を受けた環境変数を $名前 で使ってよいのは、空かの確かめと、伏せる指定と、段の出力だけ。"""
    allowed = re.compile(r"""\[ -[nz] |::add-mask::|>> "\$GITHUB_OUTPUT\"""")
    bad = []
    for where, env, script in runs():
        held = [k for k, v in env.items() if "secrets." in str(v) or "database_url" in str(v)]
        for line in script.splitlines():
            for name in held:
                if re.search(rf"\$\{{?{name}\b", line) and not allowed.search(line) and name != "GH_TOKEN":
                    bad.append((where, name, line.strip()[:80]))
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
  # 本物の branches create は、--no-secrets が無いと接続の文字列（パスワード入り）を出す（https://neon.com/docs/reference/cli-branches）
  *"branches create"*--no-secrets*) echo "branch created" ;;
  *"branches create"*) echo "Connection URI"; echo "$FAKE_DB_URL" ;;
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
    assert "branches create" in args                                   # 新しいブランチを作る回を通している
    assert f"::add-mask::{db_url}" in "".join(logs).splitlines()       # このあとの段の記録でも伏せる
    shown = "\n".join(x for x in "".join(logs).splitlines() if not x.startswith("::add-mask::"))
    summary = (tmp_path / "summary").read_text(encoding="utf-8")
    for sentinel in ("tok-SENTINEL", "neon-SENTINEL", "pw-SENTINEL"):
        assert sentinel not in args and sentinel not in shown and sentinel not in summary, sentinel
    # 接続の文字列は、引数でなく環境変数で Vercel の CLI に届く
    assert (tmp_path / "deploy-env").read_text(encoding="utf-8").strip() == db_url
    assert re.search(r"deploy --prebuilt .*--env DATABASE_URL(\s|$)", args), args
    assert "https://poc.example.invalid" in summary


# ---------------------------------------------------------------- 鍵を読む job は environment を使う（backlog 625）
# リポジトリの secret に置くと決めてある物だけ（Actions の実装のループが使う。手引き「GitHub の secret と変数」）
REPOSITORY_SECRETS = {"GITHUB_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"}
INFRA_PLAN = ROOT / "payload-infra/.github/workflows/infra-plan.yml"


def infra_plan():
    return yaml.safe_load(INFRA_PLAN.read_text(encoding="utf-8"))


def test_鍵を読む_job_は_environment_を使う():
    bad = []
    for path in WORKFLOWS:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for name, job in data["jobs"].items():
            read = set(re.findall(r"secrets\.([A-Za-z_]\w*)", str(job))) - REPOSITORY_SECRETS
            if read and not job.get("environment"):
                bad.append((path.name, name, sorted(read)))
    assert bad == []


def test_infra_plan_の_PoC_の鍵は_environment_poc_plan_に置き_AWS_の_job_は_environment_を使わない():
    """反映の environment `poc` は main だけなので PR では使えない。AWS の job に environment を付けると OIDC の sub が変わる。"""
    jobs = infra_plan()["jobs"]
    assert jobs["poc"]["environment"] == {"name": "poc-plan", "deployment": False}
    assert "environment" not in jobs["aws"] and "secrets." not in str(jobs["aws"])
    assert jobs["aws"]["permissions"]["id-token"] == "write" and "id-token" not in jobs["poc"]["permissions"]
    assert [jobs[n]["name"] for n in ("poc", "aws")] == ["plan (poc)", "plan (aws)"]   # 検査の名前は変えない


def test_infra_plan_の_2_つの_job_の検査の段は同じ():
    def shared(job, env):
        return [{**s, **({"working-directory": s["working-directory"].replace(env, "ENV")} if "working-directory" in s else {}),
                 **({"run": s["run"].replace(f"--env {env}", "--env ENV")} if "run" in s else {})}
                for s in job["steps"] if s.get("id") != "plan" and s.get("name") != "PR にコメント"
                and "configure-aws-credentials" not in str(s.get("uses"))]

    jobs = infra_plan()["jobs"]
    assert shared(jobs["poc"], "poc") == shared(jobs["aws"], "aws") and len(shared(jobs["poc"], "poc")) >= 5


def condition(expr: str, context: dict) -> bool:
    """`if:` の式のうち、==・!=・&&・||・文字列・github.x.y だけを読む。無い値は空（GitHub と同じ）。"""
    def look(m):
        node = context
        for key in m.group(0).split(".")[1:]:
            node = node.get(key, {}) if isinstance(node, dict) else {}
        return repr(node if isinstance(node, str) else "")

    text = re.sub(r"\bgithub(\.\w+)+", look, expr).replace("&&", " and ").replace("||", " or ")
    return bool(eval(text, {"__builtins__": {}}))   # noqa: S307 読むのは配る workflow の式だけ


def test_infra_plan_の鍵の_job_は_fork_からの_PR_では動かない():
    doc = infra_plan()
    when = doc["jobs"]["poc"]["if"]

    def pr(head):
        return {"event_name": "pull_request", "repository": "o/infra",
                "event": {"pull_request": {"head": {"repo": {"full_name": head} if head else {}}}}}

    assert condition(when, pr("o/infra"))
    assert not condition(when, pr("someone/infra"))
    assert not condition(when, pr(None))                       # fork が消された PR
    assert condition(when, {"event_name": "workflow_dispatch", "repository": "o/infra"})
    on = doc.get("on", doc.get(True))
    assert "pull_request_target" not in on


def plan_step(tmp_path, env: dict):
    step = next(s for s in infra_plan()["jobs"]["poc"]["steps"] if s.get("id") == "plan")
    fake = tmp_path / "bin" / "terraform"
    fake.parent.mkdir(exist_ok=True)
    fake.write_text('#!/bin/sh\necho "$*" >> "$TF_LOG_FILE"\ncase "$1" in show) echo "Plan: 1 to add";; esac\n', encoding="utf-8")
    fake.chmod(0o755)
    base = {"PATH": f"{fake.parent}{os.pathsep}/usr/bin{os.pathsep}/bin", "TF_LOG_FILE": str(tmp_path / "tf"),
            "GITHUB_OUTPUT": str(tmp_path / "out"), "GITHUB_STEP_SUMMARY": str(tmp_path / "summary")}
    p = subprocess.run(["bash", "-eo", "pipefail", "-c", step["run"]], cwd=tmp_path, capture_output=True, text=True,
                       env={**base, **{k: "" for k in step["env"]}, **env}, timeout=60)
    read = lambda n: (tmp_path / n).read_text(encoding="utf-8") if (tmp_path / n).exists() else ""   # noqa: E731
    return p, read("out"), read("summary"), read("tf")


@pytest.mark.skipif(os.name == "nt", reason="bash の段を動かす")
@pytest.mark.parametrize(("env", "why"), [
    ({"BACKEND_POC": "-backend-config=x"}, "environment poc-plan に VERCEL_PLAN_TOKEN・NEON_PLAN_API_KEY"),
    ({"BACKEND_POC": "-backend-config=x", "VERCEL_API_TOKEN": "v"}, "environment poc-plan"),
    ({"VERCEL_API_TOKEN": "v", "NEON_API_KEY": "n"}, "TF_BACKEND_POC"),
], ids=["鍵が無い", "鍵が片方だけ", "backend が無い"])
def test_infra_plan_は_用意が無ければ_赤にせず理由を出して_plan_を飛ばす(tmp_path, env, why):
    p, out, summary, terraform = plan_step(tmp_path, env)
    assert p.returncode == 0, p.stderr
    assert out.startswith("skipped=") and why in out and why in summary and terraform == ""


@pytest.mark.skipif(os.name == "nt", reason="bash の段を動かす")
def test_infra_plan_は_用意があれば_plan_を回す(tmp_path):
    p, out, summary, terraform = plan_step(tmp_path, {"BACKEND_POC": "-backend-config=x", "VERCEL_API_TOKEN": "v",
                                                      "NEON_API_KEY": "n"})
    assert p.returncode == 0, p.stderr
    assert "skipped=" not in out and "init" in terraform and "plan" in terraform


def test_PR_の_plan_の鍵は_反映用と別の名前の_secret_から読む():
    """同じ名前だと、environment に無ければリポジトリの secret が渡り、前の広い鍵のまま plan が回って誰も気づかない。"""
    step = next(s for s in infra_plan()["jobs"]["poc"]["steps"] if s.get("id") == "plan")
    assert step["env"]["VERCEL_API_TOKEN"] == "${{ secrets.VERCEL_PLAN_TOKEN }}"
    assert step["env"]["NEON_API_KEY"] == "${{ secrets.NEON_PLAN_API_KEY }}"
    used = set(re.findall(r"secrets\.([A-Za-z_]\w*)", INFRA_PLAN.read_text(encoding="utf-8")))
    assert used == {"VERCEL_PLAN_TOKEN", "NEON_PLAN_API_KEY"}


FAKE_TERRAFORM = """#!/bin/sh
case "$1" in
  plan) echo "PLAN-BODY-SENTINEL token=$VERCEL_API_TOKEN" ;;
  show) echo "Plan: 1 to add"; echo "SHOW-BODY-SENTINEL" ;;
esac
"""
FAKE_GH_COMMENT = """#!/bin/sh
while [ $# -gt 0 ]; do [ "$1" = --body-file ] && cp "$2" "$POSTED"; shift; done
"""


def run_poc_comment(tmp_path, env: dict):
    """poc の job の plan の段とコメントの段を続けて動かし、(コメント, 要約, 標準の出力) を返す。"""
    for name, body in (("terraform", FAKE_TERRAFORM), ("gh", FAKE_GH_COMMENT)):
        fake = tmp_path / "bin" / name
        fake.parent.mkdir(exist_ok=True)
        fake.write_text(body, encoding="utf-8")
        fake.chmod(0o755)
    steps_ = infra_plan()["jobs"]["poc"]["steps"]
    plan = next(s for s in steps_ if s.get("id") == "plan")
    comment = next(s for s in steps_ if s.get("name") == "PR にコメント")
    base = {"PATH": f"{tmp_path / 'bin'}{os.pathsep}/usr/bin{os.pathsep}/bin", "GITHUB_OUTPUT": str(tmp_path / "out"),
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"), "POSTED": str(tmp_path / "posted")}
    shown = []
    for step in (plan, comment):
        outputs = dict(x.split("=", 1) for x in (tmp_path / "out").read_text(encoding="utf-8").splitlines()) \
            if (tmp_path / "out").exists() else {}
        script = re.sub(r"\$\{\{\s*steps\.plan\.outputs\.(\w+)\s*\}\}", lambda m: outputs.get(m.group(1), ""), step["run"])
        script = re.sub(r"\$\{\{[^}]*\}\}", "1", script)
        p = subprocess.run(["bash", "-eo", "pipefail", "-c", script], cwd=tmp_path, capture_output=True, text=True, timeout=60,
                           env={**base, **{k: env.get(k, "") for k in step.get("env", {})}})
        assert p.returncode == 0, p.stderr
        shown.append(p.stdout + p.stderr)
    read = lambda n: (tmp_path / n).read_text(encoding="utf-8") if (tmp_path / n).exists() else ""   # noqa: E731
    return read("posted"), read("summary"), "".join(shown)


@pytest.mark.skipif(os.name == "nt", reason="bash の段を動かす")
def test_infra_plan_のコメントと要約と出力に_鍵と_plan_の全文を出さない(tmp_path):
    keys = {"VERCEL_API_TOKEN": "tok-SENTINEL", "NEON_API_KEY": "neon-SENTINEL"}
    comment, summary, shown = run_poc_comment(tmp_path, {"BACKEND_POC": "-backend-config=x", **keys})
    assert "Plan: 1 to add" in comment
    for text in (comment, summary, shown):
        assert "SENTINEL" not in text.replace("SHOW-BODY-SENTINEL", "") and "PLAN-BODY" not in text
    assert "SHOW-BODY-SENTINEL" not in comment + summary


@pytest.mark.skipif(os.name == "nt", reason="bash の段を動かす")
def test_infra_plan_を飛ばした理由は_PR_のコメントにも出る(tmp_path):
    comment, _, _ = run_poc_comment(tmp_path, {"BACKEND_POC": "-backend-config=x"})
    assert "plan を飛ばした" in comment and "environment poc-plan" in comment and "VERCEL_PLAN_TOKEN" in comment


@pytest.mark.skipif(os.name == "nt", reason="bash の段を動かす")
@pytest.mark.parametrize(("env", "code"), [
    ({}, 1), ({"VERCEL_API_TOKEN": "v"}, 1), ({"NEON_API_KEY": "n"}, 1), ({"VERCEL_API_TOKEN": "v", "NEON_API_KEY": "n"}, 0),
], ids=["両方無い", "Neon が無い", "Vercel が無い", "そろう"])
def test_PoC_の反映は_鍵が空なら_apply_の前に理由を出して止める(tmp_path, env, code):
    job = yaml.safe_load((ROOT / "payload-infra/.github/workflows/infra-apply.yml").read_text(encoding="utf-8"))["jobs"]["poc"]
    steps_ = job["steps"]
    check = next(i for i, s in enumerate(steps_) if "鍵があるか" in str(s.get("name")))
    assert check < next(i for i, s in enumerate(steps_) if "terraform apply" in str(s.get("run", "")))
    assert steps_[check]["env"] == {"VERCEL_API_TOKEN": "${{ secrets.VERCEL_API_TOKEN }}",
                                    "NEON_API_KEY": "${{ secrets.NEON_API_KEY }}"}
    p = subprocess.run(["bash", "-eo", "pipefail", "-c", steps_[check]["run"]], cwd=tmp_path, capture_output=True, text=True,
                       env={"PATH": "/usr/bin:/bin", "GITHUB_STEP_SUMMARY": str(tmp_path / "s"), "VERCEL_API_TOKEN": "",
                            "NEON_API_KEY": "", **env}, timeout=60)
    assert p.returncode == code, p.stdout + p.stderr
    if code:
        assert "environment `poc`" in (tmp_path / "s").read_text(encoding="utf-8")


@pytest.mark.parametrize("path", ["payload/.github/workflows/deploy.yml", "payload-infra/.github/workflows/infra-apply.yml"])
def test_id_token_の権限は_AWS_の資格を引き受ける_job_だけに付ける(path):
    data = yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))
    assert data["permissions"] == {"contents": "read"}
    for name, job in data["jobs"].items():
        uses = any("configure-aws-credentials" in str(s.get("uses", "")) for s in job["steps"])
        assert ("id-token" in job.get("permissions", {})) == uses, name


def test_鍵を移す順と用意の手順は_同期で届く_HARNESS_に書く():
    """README は template で、今ある案件には届かない。順を誤ると、PoC の反映が鍵なしになる。"""
    text = (ROOT / "payload-infra/.claude/HARNESS.md").read_text(encoding="utf-8")
    section = text.split("## environment `poc-plan` の用意", 1)[1].split("\n## ", 1)[0]
    order = [section.index(w) for w in ("1. environment `poc`", "2. environment `poc-plan`", "3. ", "リポジトリの secret")]
    assert order == sorted(order) and "消す" in section[order[2]:]
    for word in ("VERCEL_PLAN_TOKEN", "NEON_PLAN_API_KEY", "Required reviewers", "project-scoped", "Project-scoped", "未確認",
                 "https://vercel.com/docs/accounts/access-tokens", "https://neon.com/docs/manage/api-keys"):
        assert word in section, word
    readme = (ROOT / "payload-infra/README.md").read_text(encoding="utf-8")
    assert ".claude/HARNESS.md" in readme and "VERCEL_PLAN_TOKEN" in readme
    assert "HARNESS.md" in INFRA_PLAN.read_text(encoding="utf-8")


def test_鍵を移す手順に_非公開の_Free_では進めないことを書く():
    text = (ROOT / "payload-infra/.claude/HARNESS.md").read_text(encoding="utf-8")
    section = text.split("## environment `poc-plan` の用意")[1].split("\n## ")[0]
    assert "非公開の GitHub Free では" in section and "順 1 から進めない" in section
