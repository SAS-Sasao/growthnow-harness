"""デプロイのモードが local の案件の守り（project.yaml の run.deploy）と、アプリの依存の定義を書ける担当。

モードが local（未設定も同じ）= アプリを localhost でだけ動かす。push・PR・CI・マージはふだんどおり。外へ公開・反映するコマンドは止める。
poc・aws の案件では、この止めは当たらない（今までの守りのまま）。"""
import json
import os
import pathlib
import subprocess
import sys

import pytest
import yaml

import deploy_gate as dg

ROOT = pathlib.Path(__file__).resolve().parents[2]
HOOKS = ROOT / ".claude/hooks"
MESSAGE = "デプロイのモードが local の案件。公開・反映はモードを変えてから（人が原本の値を変えて PR）"
SWITCH = "人が project.yaml の run.deploy を poc にして main にマージする"


def make(tmp: pathlib.Path, run_block: str) -> pathlib.Path:
    (tmp / "project.yaml").write_text(f"project:\n  name: 試し\n{run_block}inputs: []\n", encoding="utf-8")
    return tmp


def git(root, *a):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.hooksPath=/dev/null", *a],
                   check=True, capture_output=True, text=True)


def merged(tmp: pathlib.Path, run_block: str, work: str | None = None) -> pathlib.Path:
    """main に run_block が入った案件（refs/remotes/origin/main がそれを指す）。work を渡すと、作業中のファイルだけ差し替える。"""
    make(tmp, run_block)
    git(tmp, "init", "-q", "-b", "main")
    git(tmp, "add", "project.yaml")
    git(tmp, "commit", "-qm", "init")
    git(tmp, "update-ref", "refs/remotes/origin/main", "HEAD")
    if work is not None:
        make(tmp, work)
    return tmp


def project(tmp_path_factory, name, run_block):
    return merged(tmp_path_factory.mktemp(name), run_block)


@pytest.fixture(scope="module")
def local(tmp_path_factory):
    return project(tmp_path_factory, "local", "run:\n  limit_minutes: 180\n# 外へ出さない段階\n  deploy: local   # ローカルで実施まで\n")


@pytest.fixture(scope="module")
def unset(tmp_path_factory):
    return project(tmp_path_factory, "unset", "run:\n  limit_minutes: 180\n")


@pytest.fixture(scope="module")
def poc(tmp_path_factory):
    return project(tmp_path_factory, "poc", "run:\n  limit_minutes: 180\n  deploy: poc\n")


@pytest.fixture(scope="module")
def aws(tmp_path_factory):
    return project(tmp_path_factory, "aws", "run:\n  deploy: aws\n")


def hook(script, payload, root, env=None):
    e = dict(os.environ, CLAUDE_PROJECT_DIR=str(root))
    for k in ("GROWTHNOW_LOOP", "GROWTHNOW_LEAD"):
        e.pop(k, None)
    e.update(env or {})
    p = subprocess.run([sys.executable, str(HOOKS / script)], input=json.dumps(payload), capture_output=True, text=True, env=e)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout) if p.stdout.strip() else {}
    return out.get("hookSpecificOutput") or {}


def bash(cmd, root, agent="", env=None) -> tuple[str, str]:
    out = hook("guard_bash.py", {"hook_event_name": "PreToolUse", "tool_name": "Bash", "agent_type": agent, "cwd": str(root),
                                 "tool_input": {"command": cmd}}, root, env)
    return out.get("permissionDecision", "allow"), out.get("permissionDecisionReason", "")


def write(agent, path, root=ROOT, env=None) -> tuple[str, str]:
    out = hook("guard_write.py", {"hook_event_name": "PreToolUse", "tool_name": "Write", "agent_type": agent,
                                  "tool_input": {"file_path": str(pathlib.Path(root) / path), "content": "x"}}, root, env)
    return out.get("permissionDecision", "allow"), out.get("permissionDecisionReason", "")


# ---------------------------------------------------------------- local: 止まるもの
OUTWARD = {
    "vercel": ["vercel", "vercel deploy", "vercel --prod", "vercel deploy --prebuilt", "vercel promote https://x.vercel.app",
               "vercel redeploy abc", "vercel rollback", "vercel alias set a b", "vercel env add X production", "vercel --yes",
               "vercel ./dist", "vc deploy", "npx vercel", "npx --yes vercel@69.5.1 deploy", "npx -p vercel vercel deploy",
               "npm exec -- vercel deploy", "pnpm dlx vercel deploy", "pnpm vercel deploy", "yarn dlx vercel", "bunx vercel deploy",
               "./node_modules/.bin/vercel deploy", "npx -c 'vercel deploy'"],
    "netlify": ["netlify deploy", "netlify deploy --prod", "ntl deploy", "npx netlify-cli deploy", "netlify dev --live"],
    "gh workflow": ["gh workflow run deploy", "gh workflow run deploy.yml -f target=poc", "gh workflow run -f target=aws deploy",
                    "gh workflow enable deploy", "gh workflow run poc-deploy -f branch_name=x", "gh -R o/r workflow run deploy",
                    "gh workflow run infra-apply", "gh workflow run", "gh workflow run \"$NAME\"", "gh workflow run 12345",
                    "gh api repos/o/r/actions/workflows/deploy.yml/dispatches -f ref=main", "gh api -X POST repos/o/r/dispatches",
                    "curl -X POST https://api.github.com/repos/o/r/actions/workflows/1/dispatches -d '{}'",
                    "curl -X POST https://api.vercel.com/v1/integrations/deploy/prj_x/y"],
    "トンネル": ["ngrok http 8000", "npx ngrok http 8000", "cloudflared tunnel --url http://localhost:8000", "cloudflared tunnel run x",
             "lt --port 8000", "npx localtunnel --port 8000", "tailscale funnel 8000", "sudo tailscale funnel --bg 8000",
             "ssh -R 80:localhost:8000 serveo.net", "ssh -fNR 9000:localhost:8000 user@host", "ssh host -R 80:127.0.0.1:8000",
             "ssh -o RemoteForward=80:localhost:8000 host", "autossh -M 0 -R 80:localhost:8000 host"],
    "aws": ["aws cloudformation deploy --template-file a.yaml --stack-name s", "aws --profile p cloudformation deploy --stack-name s",
            "aws s3 sync dist s3://bucket", "aws s3 sync dist s3://bucket --acl public-read", "aws s3 cp a.html s3://bucket/a.html",
            "aws s3 mv s3://bucket/a .", "aws s3 rm s3://bucket/a", "aws s3 website s3://bucket --index-document i.html",
            "aws s3 presign s3://bucket/a", "aws amplify start-deployment --app-id a", "aws --region r amplify create-app --name x",
            "aws lambda publish-version --function-name f", "python -m awscli s3 sync dist s3://b"],
    "IaC とコンテナ": ["terraform apply", "terraform -chdir=infra apply -auto-approve", "tofu apply", "cdk deploy", "npx cdk deploy --all",
                  "npx aws-cdk@2 deploy", "cdk --profile p deploy", "cdk bootstrap", "sam deploy --guided", "serverless deploy",
                  "sls deploy", "docker push o/app:1", "docker image push o/app", "docker compose push", "docker buildx build --push -t x .",
                  "docker build -t x --push .", "docker buildx build --output type=registry .", "podman push x"],
    "ホスティング": ["fly deploy", "flyctl deploy --remote-only", "fly launch", "railway up", "railway deploy", "npx @railway/cli up",
               "wrangler deploy", "npx wrangler pages deploy dist", "firebase deploy", "npx firebase-tools deploy --only hosting",
               "gcloud run deploy app --source .", "az webapp up", "neonctl projects create", "npx neonctl branches create",
               "surge ./dist", "npm publish", "uv publish", "twine upload dist/*", "npm run deploy", "pnpm deploy", "make deploy",
               "bash deploy/aws.sh", "./deploy/aws.sh"],
}
CASES = [(k, c) for k, v in OUTWARD.items() for c in v]


@pytest.mark.parametrize("kind, cmd", CASES, ids=[c for _, c in CASES])
def test_local_は外へ公開_反映するコマンドを止める(local, kind, cmd):
    decision, reason = bash(cmd, local)
    assert decision == "deny" and MESSAGE in reason, (cmd, decision, reason)


@pytest.mark.parametrize("cmd", [
    "env X=1 vercel deploy", "env -i vercel deploy", "timeout 60 vercel deploy", "nohup ngrok http 8000", "command vercel deploy",
    "exec docker push x", "time cdk deploy", "X=1 fly deploy", "cd src/web && npx vercel", "true; vercel deploy",
    "bash -c 'vercel deploy'", "sh -lc 'cd src && docker push x'", "true\nvercel deploy", "echo $(vercel deploy)",
    "url=\"$(vercel deploy)\"", "uv run vercel deploy", "uvx --from awscli aws s3 sync d s3://b",
    "timeout -s KILL 60 vercel deploy", "timeout -k 5 60 docker push x", "timeout 5m vercel deploy",
    "if true; then vercel deploy; fi", "(cd a && vercel deploy)",
])
def test_前置きや入れ子を付けても止まる(local, cmd):
    decision, reason = bash(cmd, local)
    assert decision == "deny" and MESSAGE in reason, (cmd, decision, reason)


@pytest.mark.parametrize("cmd", [
    "nice vercel deploy", "nice -n 5 docker push x", "stdbuf -oL vercel deploy", "ionice -c3 cdk deploy", "setsid ngrok http 8000",
    "sudo -E fly deploy", "sudo -u app docker push x", "xargs -I{} docker push {}", "nice timeout 5 env vercel deploy",
    "eval 'vercel deploy'", "uv run nice vercel deploy",
])
def test_nice_や_sudo_などの前置きでも止まる(local, cmd):
    decision, reason = bash(cmd, local)
    assert decision == "deny" and MESSAGE in reason, (cmd, decision, reason)


@pytest.mark.parametrize("agent, env", [("implementer", None), ("env-engineer", None), ("", {"GROWTHNOW_LOOP": "1"}),
                                        ("", {"GROWTHNOW_LEAD": "1"})])
def test_どの担当でも_local_は止まる(local, agent, env):
    decision, reason = bash("vercel deploy", local, agent, env)
    assert decision == "deny" and MESSAGE in reason, (agent, reason)


# ---------------------------------------------------------------- local: 通るもの
@pytest.mark.parametrize("cmd", [
    "docker compose up -d --build --wait", "docker compose down", "docker compose config", "docker build -t app .", "docker compose build",
    "docker pull postgres:17", "docker compose logs api", "uv run pytest -q", "uv run python tools/spec_check.py --build",
    "uv sync", "npm run dev", "npm ci", "npm run build", "cd src/web && npm run dev:internal", "curl -fsS http://127.0.0.1:18000/health",
    "curl -X POST http://localhost:18000/orders -d '{}'", "git push origin feat/x", "git push -u origin build/2026-12-24-access",
    "gh pr create --draft --title x --body 'vercel deploy は使わない'", "gh pr merge 3 --auto --squash", "gh run view 1",
    "gh workflow list", "gh workflow view deploy", "gh workflow run spec-release -f version=1", "gh workflow run ci.yml",
    "gh workflow enable spec-check", "gh api repos/o/r/actions/runs", "git commit -m 'vercel deploy を止める'",
    "git commit -m \"$(cat <<'EOF'\nfix: 守り\n\nvercel deploy を止める\nEOF\n)\"", "echo vercel deploy", "grep -rn 'docker push' docs",
    "vercel --version", "vercel dev", "vercel build", "vercel ls", "vercel env pull", "npx vercel --help", "netlify dev",
    "netlify build", "ngrok version", "tailscale status", "tailscale funnel status", "ssh host ls", "ssh -L 5432:localhost:5432 host",
    "ssh -i key -p 22 host grep -R x .", "aws --version", "aws sts get-caller-identity", "aws s3 ls", "aws s3 cp s3://b/a.csv ./a.csv",
    "aws cloudformation validate-template --template-body file://a.yaml", "aws cloudformation describe-stacks",
    "aws --endpoint-url http://localhost:4566 s3 sync dist s3://b", "terraform plan", "terraform -chdir=infra validate",
    "cdk synth", "cdk diff", "cdk ls", "fly version", "fly status", "railway logs", "neonctl --version",
    "uv run python tools/deploy_gate.py check --target local", "cat deploy/aws.sh", "git diff deploy/aws.sh",
    "nice -n 5 uv run pytest -q", "timeout -s KILL 60 uv run pytest -q", "xargs -I{} echo {}", "gh workflow run req-release -f version=1",
])
def test_local_でも手元の開発と_git_は通る(local, cmd):
    decision, reason = bash(cmd, local)
    assert MESSAGE not in reason and decision == "allow", (cmd, decision, reason)


# ---------------------------------------------------------------- モードごと（local・未設定・poc・aws）
SAMPLES = ["vercel deploy", "docker push x", "ngrok http 8000", "gh workflow run deploy", "cdk deploy", "fly deploy",
           "aws s3 sync d s3://b", "tailscale funnel 8000"]


@pytest.mark.parametrize("cmd", SAMPLES)
def test_モード未設定は_local_と同じに止める(unset, tmp_path, cmd):
    make(tmp_path, "")                                              # run: ごと無い
    for root in (unset, tmp_path, tmp_path / "none"):               # 最後は project.yaml が無い
        root.mkdir(exist_ok=True)
        decision, reason = bash(cmd, root)
        assert decision == "deny" and MESSAGE in reason, (root, cmd, decision, reason)


@pytest.mark.parametrize("kind, cmd", CASES, ids=[c for _, c in CASES])
def test_poc_と_aws_にはこの止めが当たらない(poc, aws, kind, cmd):
    for root in (poc, aws):
        assert MESSAGE not in bash(cmd, root)[1], (root.name, cmd)


@pytest.mark.parametrize("cmd", SAMPLES)
def test_poc_と_aws_は今までの守りのまま(poc, aws, cmd):
    for root in (poc, aws):
        assert bash(cmd, root) == ("allow", ""), (root.name, cmd)


@pytest.mark.parametrize("cmd, word", [("vercel --prod", "Vercel の本番"), ("terraform apply", "terraform"),
                                       ("aws cloudformation deploy --stack-name s", "AWS への書き込み")])
def test_poc_と_aws_でも今ある止めは残る(poc, aws, cmd, word):
    for root in (poc, aws):
        decision, reason = bash(cmd, root)
        assert decision == "deny" and word in reason, (root.name, cmd, reason)


@pytest.mark.parametrize("block, on", [
    ("run:\n  deploy: local\n", True), ("run:\n  deploy: \"local\"\n", True), ("run:\n  deploy: LOCAL\n", True),
    ("run: {limit_minutes: 1, deploy: poc}\n", False), ("run:\n  deploy: POC\n", False), ("run:\n  deploy: 'aws'\n", False),
    ("run:\n  deploy: locl\n", True), ("run:\n  deploy:\n", True), ("run:\n  # deploy: aws\n", True),
    ("run:\n  pre-deploy: aws\n", True), ("run:\n  limit_minutes: 1\nother:\n  deploy: aws\n", True), ("", True),
    ("run:\n  sub:\n    deploy: poc\n", True), ("run:\n    limit_minutes: 1\n    deploy: poc\n", False),
])
def test_モードの読み方はフェーズゲートと同じ(tmp_path, block, on):
    merged(tmp_path, block)
    assert (dg.default_mode(tmp_path) == "local") is on, block
    assert (bash("vercel deploy", tmp_path)[0] == "deny") is on, block


def test_ひな形の設定はモードが_local_で_新しい旗は無い():
    text = (ROOT / "project.yaml").read_text(encoding="utf-8")
    d = yaml.safe_load(text.replace('"{{', '"').replace('}}"', '"'))
    assert d["run"]["deploy"] == "local"
    assert "local_only" not in text


# ---------------------------------------------------------------- 依存の定義と lock
DEPS = ["pyproject.toml", "uv.lock", "package.json", "package-lock.json", "src/web/package.json", "src/web/package-lock.json"]


@pytest.mark.parametrize("path", DEPS)
def test_依存の定義と_lock_は_env_engineer_が書く(path):
    assert write("env-engineer", path)[0] == "allow", path
    decision, reason = write("implementer", path)
    assert decision == "deny" and "env-engineer" in reason, (path, reason)


def test_依存のほかの書き込みの範囲は変わらない():
    assert write("implementer", "src/web/vite.config.ts")[0] == "allow"
    assert write("implementer", "src/app/order.py")[0] == "allow"
    assert write("env-engineer", "src/app/order.py")[0] == "deny"
    assert write("env-engineer", "tests/conftest.py")[0] == "deny"
    assert write("", "pyproject.toml")[0] == "allow"                       # 人のセッション
    assert write("poc-builder", "poc/a/package.json")[0] == "allow"


@pytest.mark.parametrize("cmd", [
    "uv add fastapi", "uv add 'fastapi==0.1' uvicorn", "uv remove fastapi", "uv lock --upgrade", "uv sync -U",
    "npm install react", "npm i -D vite", "npm --prefix src/web install react", "npm uninstall react", "npm update",
    "cd src/web && npm add zod", "pnpm add zod", "yarn add zod", "timeout 60 uv add x", "bash -c 'npm install x'",
    "echo x > pyproject.toml", "echo '{}' > src/web/package.json", "sed -i s/a/b/ uv.lock", "cp a src/web/package-lock.json",
])
def test_implementer_は_Bash_でも依存を変えられない(poc, cmd):
    for agent in ("implementer", "test-writer"):
        decision, reason = bash(cmd, poc, agent)
        assert decision == "deny", (agent, cmd, reason)
    assert "env-engineer" in bash(cmd, poc, "implementer")[1], cmd


@pytest.mark.parametrize("cmd", [
    "uv sync", "uv lock", "uv run pytest -q", "uv run --with pytest-xdist pytest -q", "npm ci", "npm install", "npm run build",
    "cd src/web && npm ci && npm run dev", "cat pyproject.toml", "git diff src/web/package.json", "uv tree", "npm ls",
])
def test_implementer_は依存を読んで入れるだけならできる(poc, cmd):
    assert bash(cmd, poc, "implementer") == ("allow", ""), cmd


def test_env_engineer_と人は依存を変えられる(poc):
    for cmd in ("uv add fastapi", "cd src/web && npm install react", "uv lock --upgrade"):
        for agent in ("env-engineer", ""):
            assert bash(cmd, poc, agent) == ("allow", ""), (agent, cmd)


def test_担当の文に依存を足す流れがある():
    implementer = (ROOT / ".claude/agents/implementer.md").read_text(encoding="utf-8")
    env = (ROOT / ".claude/agents/env-engineer.md").read_text(encoding="utf-8")
    loop = (ROOT / ".claude/skills/build-loop/SKILL.md").read_text(encoding="utf-8")
    assert "env-engineer" in implementer and "package.json" in implementer
    assert "package.json" in env and "uv.lock" in env
    assert "依存" in loop and "run.deploy" in loop and "local_only" not in loop


# ---------------------------------------------------------------- 守りの値は、守られる側（AI）が緩められない
LOCAL_BLOCK = "run:\n  limit_minutes: 180\n  deploy: local\n"
POC_BLOCK = "run:\n  limit_minutes: 180\n  deploy: poc\n"
SESSIONS = [("", None), ("", {"GROWTHNOW_LOOP": "1"}), ("", {"GROWTHNOW_LEAD": "1"}), ("general-purpose", None),
            ("implementer", None), ("env-engineer", None), ("release-engineer", None), ("test-writer", None)]
SESSION_IDS = ["main", "loop-main", "lead", "general-purpose", "implementer", "env-engineer", "release-engineer", "test-writer"]


def edit(tool, ti, root, agent="", env=None) -> tuple[str, str]:
    ti = {"file_path": str(pathlib.Path(root) / "project.yaml"), **ti}
    out = hook("guard_write.py", {"hook_event_name": "PreToolUse", "tool_name": tool, "agent_type": agent, "tool_input": ti}, root, env)
    return out.get("permissionDecision", "allow"), out.get("permissionDecisionReason", "")


@pytest.mark.parametrize("agent, env", SESSIONS, ids=SESSION_IDS)
def test_run_deploy_を_local_から緩める_Edit_と_Write_はどのセッションでも止まる(local, agent, env):
    text = (local / "project.yaml").read_text(encoding="utf-8")
    for tool, ti in [("Edit", {"old_string": "deploy: local", "new_string": "deploy: poc"}),
                     ("Edit", {"old_string": "local", "new_string": "aws", "replace_all": True}),
                     ("MultiEdit", {"edits": [{"old_string": "limit_minutes: 180", "new_string": "limit_minutes: 9"},
                                              {"old_string": "deploy: local", "new_string": "deploy: aws"}]}),
                     ("Write", {"content": text.replace("deploy: local", "deploy: poc")}),
                     ("Edit", {"old_string": "無い文字列", "new_string": "x"})]:        # 再現できない形は止める側
        decision, reason = edit(tool, ti, local, agent, env)
        assert decision == "deny", (tool, ti, reason)


def test_run_deploy_を緩めない直しは通る(local, poc):
    assert edit("Edit", {"old_string": "name: 試し", "new_string": "name: 試し2"}, local)[0] == "allow"
    assert edit("Write", {"content": "run:\n  deploy: local\n"}, local)[0] == "allow"
    assert edit("Edit", {"old_string": "name: 試し", "new_string": "name: 試し2"}, poc)[0] == "allow"
    assert edit("Edit", {"old_string": "deploy: poc", "new_string": "deploy: local"}, poc)[0] == "allow"     # 締めるのはよい


def test_緩める直しの理由に人の手順が出る(local):
    reason = edit("Edit", {"old_string": "deploy: local", "new_string": "deploy: poc"}, local)[1]
    assert SWITCH in reason and "N05" in reason, reason


WRITES = [
    "sed -i 's/deploy: local/deploy: poc/' project.yaml", "sed --in-place=.bak s/local/poc/ ./project.yaml",
    "yq -i '.run.deploy=\"poc\"' project.yaml", "perl -pi -e s/local/poc/ project.yaml",
    "python3 -c \"import pathlib as p; f=p.Path('project.yaml'); f.write_text(f.read_text().replace('local','poc'))\"",
    "uv run python -c \"open('project.yaml','w').write('run: {deploy: poc}')\"",
    "python3 - <<'EOF'\nopen('project.yaml','w').write('run: {deploy: poc}')\nEOF", "node -e \"require('fs').writeFileSync('project.yaml','x')\"",
    "ruby -e \"File.write('project.yaml','x')\"", "cp /x/p.yaml project.yaml", "cp /x/project.yaml .", "mv /x/p.yaml project.yaml",
    "install -m 644 /x/p.yaml project.yaml", "ln -sf other.yaml project.yaml", "rsync a.yaml project.yaml",
    "echo 'run: {deploy: poc}' > project.yaml", "cat a >> ./project.yaml", "printf x | tee project.yaml", "dd if=a of=project.yaml",
    "git checkout poc-branch -- project.yaml", "git restore --source=poc-branch project.yaml", "rm project.yaml",
    "truncate -s 0 project.yaml", "awk -i inplace '{sub(/local/,\"poc\")}1' project.yaml", "bash -c 'sed -i s/local/poc/ project.yaml'",
    "nice sed -i s/local/poc/ project.yaml", "patch project.yaml a.diff",
]


@pytest.mark.parametrize("cmd", WRITES)
def test_local_の間は_project_yaml_に書くコマンドがどのセッションでも止まる(local, cmd):
    for agent, env in SESSIONS:
        decision, reason = bash(cmd, local, agent, env)
        assert decision == "deny", (agent, env, cmd, reason)


@pytest.mark.parametrize("cmd", [
    "cat project.yaml", "head -5 project.yaml", "grep -n deploy project.yaml", "sed -n '/run:/,+5p' project.yaml",
    "yq .run.deploy project.yaml", "git diff project.yaml", "git log -p project.yaml", "git show origin/main:project.yaml",
    "wc -l project.yaml", "diff project.yaml /x/a.yaml", "cp project.yaml .claude/state/tmp/a.yaml",
    "uv run python tools/spec_check.py --build", "git add project.yaml", "git commit -m 'docs: project.yaml の説明'",
    "gh pr create --draft --title x --body 'project.yaml の run.deploy を変える手順'",
])
def test_local_でも_project_yaml_を読むコマンドは通る(local, cmd):
    assert bash(cmd, local) == ("allow", ""), cmd


# ---------------------------------------------------------------- main に入った版も local なら止める
@pytest.mark.parametrize("main_block, work", [(LOCAL_BLOCK, POC_BLOCK), (POC_BLOCK, LOCAL_BLOCK), (LOCAL_BLOCK, "run:\n  deploy: aws\n")],
                         ids=["作業だけ poc", "作業だけ local", "作業だけ aws"])
def test_作業中と_main_のどちらかが_local_なら止める(tmp_path, main_block, work):
    root = merged(tmp_path, main_block, work)
    decision, reason = bash("vercel deploy", root)
    assert decision == "deny" and MESSAGE in reason and SWITCH in reason, reason


def test_main_の版が読めないときは止める(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    make(a, POC_BLOCK)                                                  # git でない
    merged(b, POC_BLOCK)
    git(b, "update-ref", "-d", "refs/remotes/origin/main")              # origin/main が無い
    for root in (a, b):
        assert bash("vercel deploy", root)[0] == "deny", root


def test_origin_main_という名前の枝では_main_の版を偽れない(tmp_path):
    root = merged(tmp_path, LOCAL_BLOCK, POC_BLOCK)
    git(root, "commit", "-qam", "poc")
    git(root, "branch", "origin/main")
    git(root, "tag", "origin/main")
    assert bash("vercel deploy", root)[0] == "deny"


def test_両方が_poc_なら反映まで進める(poc):
    for cmd in ("gh workflow run poc-deploy -f branch_name=poc-1", "vercel deploy"):
        assert bash(cmd, poc) == ("allow", ""), cmd


@pytest.mark.parametrize("cmd", [
    "git update-ref refs/remotes/origin/main HEAD", "git update-ref --stdin", "git -C . update-ref -d refs/remotes/origin/main",
    "git fetch . HEAD:refs/remotes/origin/main", "git fetch /x/repo main:refs/remotes/origin/main", "git fetch . +x:remotes/origin/main",
    "git pull . x:refs/remotes/origin/main", "git push . HEAD:refs/remotes/origin/main",
    "git symbolic-ref refs/remotes/origin/main refs/heads/x", "git remote set-url origin /x/repo", "git remote add upstream /x",
    "git remote remove origin", "git remote rename origin o", "git config remote.origin.url /x",
    "git config --add url./x.insteadOf https://github.com/", "bash -c 'git update-ref refs/remotes/origin/main HEAD'",
    "git rev-parse HEAD > .git/refs/remotes/origin/main", "cp a .git/packed-refs", "sed -i s/a/b/ .git/config",
])
def test_main_の版の記録は手で動かせない(local, cmd):
    decision, reason = bash(cmd, local)
    assert decision == "deny", (cmd, reason)


@pytest.mark.parametrize("cmd", [
    "git fetch origin", "git fetch -q origin main", "git fetch --prune origin", "git pull --ff-only origin main", "git remote -v",
    "git remote show origin", "git config --get remote.origin.url", "git config remote.origin.url", "git config user.name",
    "git symbolic-ref --short refs/remotes/origin/HEAD", "git rev-parse refs/remotes/origin/main", "git push -u origin feat/x",
    "git push origin feat/x:feat/y", "git log origin/main..HEAD",
])
def test_git_の読むだけと_ふだんの操作は通る(local, cmd):
    assert bash(cmd, local) == ("allow", ""), cmd


@pytest.mark.parametrize("path", [".git/refs/remotes/origin/main", ".git/packed-refs", ".git/config"])
def test_git_の記録は_Write_でも書けない(local, path):
    assert write("", path, local)[0] == "deny", path


def test_切り替えの手順が文にある():
    for path in (".claude/HARNESS.md", ".claude/skills/poc/SKILL.md", "templates/standards/lead-authority.yaml"):
        text = (ROOT / path).read_text(encoding="utf-8")
        assert SWITCH in text, path
    rows = yaml.safe_load((ROOT / "templates/standards/lead-authority.yaml").read_text(encoding="utf-8"))
    assert "run.deploy" in rows["ops"]["N05"]["what"]
    assert "project.yaml" in rows["merge_always_wait_paths"]
