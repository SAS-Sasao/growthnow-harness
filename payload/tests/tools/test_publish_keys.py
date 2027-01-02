"""外に出す操作の壁（HARNESS.md「脅威の見方」）: 鍵の置き場の確かめ・GitHub の人の承認の設定の確かめ・workflow の environment・
AI が承認や設定を動かせないこと。"""
import json
import os
import pathlib
import subprocess
import sys

import pytest
import yaml

import deploy_gate as dg
import publish_keys as pk
from own_tools import plain

ROOT = pathlib.Path(__file__).resolve().parents[2]
SECRET = "s3cr3t-value"


def project(tmp: pathlib.Path, mode: str) -> pathlib.Path:
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "project.yaml").write_text(f"run:\n  deploy: {mode}\n", encoding="utf-8")
    return tmp


def put(path: pathlib.Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


KEY_FILES = {
    ".local/share/com.vercel.cli/auth.json": '{"token": "%s"}',
    ".config/ngrok/ngrok.yml": "version: 3\nagent:\n  authtoken: %s\n",
    ".ngrok2/ngrok.yml": "authtoken: %s\n",
    ".docker/config.json": '{"auths": {"ghcr.io": {"auth": "%s"}}}',
    ".npmrc": "//registry.npmjs.org/:_authToken=%s\n",
    ".pypirc": "[pypi]\npassword = %s\n",
}


@pytest.mark.parametrize("path", list(KEY_FILES))
def test_手元の鍵のファイルを見つけ_値は出さない(tmp_path, path):
    home = tmp_path / "home"
    put(home / path, KEY_FILES[path] % SECRET)
    found = pk.local_keys(project(tmp_path / "p", "local"), {"HOME": str(home)})
    assert len(found) == 1 and pathlib.Path(path).name in found[0] and SECRET not in found[0], found


def test_鍵が無い形は数えない(tmp_path):
    home = tmp_path / "home"
    put(home / ".local/share/com.vercel.cli/auth.json", '{"// Note": "x"}')
    put(home / ".config/ngrok/ngrok.yml", "version: 3\nagent:\n  authtoken: \n")
    put(home / ".docker/config.json", '{"auths": {}, "credsStore": "desktop"}')
    put(home / ".npmrc", "//registry.npmjs.org/:_authToken=${NPM_TOKEN}\n")
    root = project(tmp_path / "p", "local")
    put(root / ".env.example", "VERCEL_TOKEN=xxx\n")
    put(root / ".env", "DATABASE_URL=postgres://localhost\nVERCEL_TOKEN=\n")
    assert pk.local_keys(root, {"HOME": str(home), "VERCEL_TOKEN": ""}) == []


def test_環境変数と案件の_env_の鍵も見つける(tmp_path):
    root = project(tmp_path / "p", "local")
    put(root / ".env", f"export NEON_API_KEY={SECRET}\n")
    put(root / "poc/.env.local", f"VERCEL_TOKEN='{SECRET}'\n")
    found = pk.local_keys(root, {"HOME": str(tmp_path), "NGROK_AUTHTOKEN": SECRET})
    assert found == ["環境変数 NGROK_AUTHTOKEN", ".env の NEON_API_KEY", "poc/.env.local の VERCEL_TOKEN"]


# ---------------------------------------------------------------- GitHub の人の承認の設定
APPROVER = {"type": "User", "reviewer": {"login": "approver", "id": 2}}   # API の応答は、承認する人の id を持つ
PROTECTED = {"protection_rules": [{"type": "required_reviewers", "prevent_self_review": True, "reviewers": [APPROVER]}],
             "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True}, "can_admins_bypass": False}
BARE = {"protection_rules": [], "deployment_branch_policy": None, "can_admins_bypass": True}


ALL_SECRETS = ("VERCEL_TOKEN", "NEON_API_KEY")
ALL_VARS = ("VERCEL_ORG_ID", "VERCEL_PROJECT_ID", "NEON_PROJECT_ID", "AWS_DEPLOY_ROLE_ARN")


def fake_gh(env=PROTECTED, secrets=(), fail=(), env_secrets=ALL_SECRETS, repo_vars=ALL_VARS, env_vars=(), calls=None):
    """名前の一覧（`--paginate ... --jq .x[].name`）は 1 行に 1 つ返す。既定は、要る名前が全部ある。"""
    def run(cmd, **kw):
        if cmd[:3] == ["git", "remote", "get-url"]:
            return subprocess.CompletedProcess(cmd, 0, "https://github.com/o/r.git\n", "")
        assert cmd[:2] == ["gh", "api"], cmd
        (path,) = [a for a in cmd[2:] if a.startswith("repos/o/r/")]
        if calls is not None:
            calls.append(cmd)
        if any(f in path for f in fail):
            return subprocess.CompletedProcess(cmd, 1, "", "gh: Not Found (HTTP 404)\n")
        if "--jq" in cmd:
            listed = (env_secrets if "/secrets" in path else env_vars) if "environments/" in path else repo_vars
            return subprocess.CompletedProcess(cmd, 0, "".join(f"{n}\n" for n in listed), "")
        body = {"secrets": [{"name": n} for n in secrets]} if "actions/secrets" in path else env
        return subprocess.CompletedProcess(cmd, 0, json.dumps(body), "")
    return run


def states(found):
    return [s for s, _ in found]


def test_承認が設定されていれば設定あり(tmp_path):
    found = pk.github_settings(project(tmp_path, "poc"), run=fake_gh())
    assert states(found) == ["設定あり"] and "environment poc" in found[0][1]


def test_承認と枝の絞りが無ければ未設定(tmp_path):
    found = pk.github_settings(project(tmp_path, "aws"), run=fake_gh(env=BARE))
    assert states(found) == ["未設定", "未設定", "注意"] and all("production" in t for _, t in found)


def test_承認する人が空なら未設定(tmp_path):
    env = dict(PROTECTED, protection_rules=[{"type": "required_reviewers", "reviewers": []}])
    assert "未設定" in states(pk.github_settings(project(tmp_path, "poc"), run=fake_gh(env=env)))


def test_自分で承認できる形は注意を出す(tmp_path):
    env = dict(PROTECTED, protection_rules=[{"type": "required_reviewers", "prevent_self_review": False, "reviewers": [APPROVER]}])
    assert states(pk.github_settings(project(tmp_path, "poc"), run=fake_gh(env=env))) == ["設定あり", "注意"]


def test_リポジトリの_secret_に公開の鍵があれば未設定(tmp_path):
    found = pk.github_settings(project(tmp_path, "poc"), run=fake_gh(secrets=("VERCEL_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")))
    assert states(found) == ["設定あり", "未設定"] and "VERCEL_TOKEN" in found[1][1]


def test_読めなければ未確認(tmp_path):
    found = pk.github_settings(project(tmp_path, "local"), run=fake_gh(fail=("environments/", "actions/secrets")))
    assert states(found) == ["未確認", "未確認", "未確認"]                  # local は poc と production の両方
    assert "poc" in found[0][1] and "production" in found[1][1]


def test_gh_が無くても未確認(tmp_path):
    def run(cmd, **kw):
        raise FileNotFoundError("gh")
    assert set(states(pk.github_settings(project(tmp_path, "poc"), run=run))) == {"未確認"}


def test_session_の知らせは問題があるときだけ(tmp_path):
    home = {"HOME": str(tmp_path / "home")}
    assert pk.session_lines(project(tmp_path / "a", "local"), home, run=fake_gh(env=BARE)) == []   # local は GitHub を読まない
    assert pk.session_lines(project(tmp_path / "b", "poc"), home, run=fake_gh()) == []
    lines = pk.session_lines(project(tmp_path / "c", "poc"), dict(home, VERCEL_TOKEN=SECRET), run=fake_gh(env=BARE))
    assert len(lines) == 2 and all(x.startswith("- 注意:") for x in lines) and "未設定 2 件" in lines[1]
    assert SECRET not in "".join(lines)


def test_終了コード(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for k in (*pk.ENV_KEYS, "XDG_DATA_HOME", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(k, raising=False)
    root = project(tmp_path / "p", "poc")
    for fake, code in ((fake_gh(), 0), (fake_gh(env=BARE), 1), (fake_gh(fail=("environments/",)), 2)):
        monkeypatch.setattr(pk, "github_settings", lambda r, t=None, fake=fake: pk_real(r, t, run=fake))
        monkeypatch.setattr(pk, "github_names", lambda r, t=None, fake=fake: names_real(r, t, run=fake), raising=False)
        assert pk.main(["--root", str(root)]) == code, capsys.readouterr().out
    assert pk.main(["--root", str(root), "--local"]) == 0


pk_real = pk.github_settings
names_real = getattr(pk, "github_names", None)


# ---------------------------------------------------------------- 承認する人なしで反映する設定（本番の門番と同じ判定）
MAIN_ONLY = {"name": "production", "protection_rules": [], "can_admins_bypass": False,
             "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True}}


def exception_gh(approval="branch-only", visibility="private", branch="main", where="environments/production/variables"):
    plain = fake_gh(env=MAIN_ONLY)

    def run(cmd, **kw):
        path = next((a for a in cmd if a.startswith("repos/o/r")), "")
        body = None
        if path == "repos/o/r":
            body = {"visibility": visibility}
        elif path.endswith("/deployment-branch-policies"):
            body = {"total_count": 1, "branch_policies": [{"name": branch, "type": "branch"}]}
        elif path.endswith("/DEPLOY_APPROVAL"):
            if where not in path or approval is None:
                return subprocess.CompletedProcess(cmd, 1, "", "gh: Not Found (HTTP 404)\n")
            body = {"name": "DEPLOY_APPROVAL", "value": approval}
        return plain(cmd, **kw) if body is None else subprocess.CompletedProcess(cmd, 0, json.dumps(body), "")
    return run


@pytest.mark.parametrize("where", ["environments/production/variables", "actions/variables"], ids=["environment", "リポジトリ"])
def test_例外の設定で通る案件は_未設定でなく_注意を出す(tmp_path, where):
    found = pk.github_settings(project(tmp_path, "aws"), run=exception_gh(where=where))
    assert states(found) == ["注意"] and "承認する人なしで反映する設定" in found[0][1], found


@pytest.mark.parametrize("changed", [{"approval": None}, {"approval": "yes"}, {"visibility": "public"}, {"branch": "*"}],
                         ids=["変数が無い", "別の値", "公開", "全部の枝"])
def test_門番が止める設定は_未設定のまま(tmp_path, changed):
    found = pk.github_settings(project(tmp_path, "aws"), run=exception_gh(**changed))
    assert "未設定" in states(found), found


def test_承認する人の形が読めなければ_設定ありにしない(tmp_path):
    env = dict(PROTECTED, protection_rules=[{"type": "required_reviewers", "reviewers": [{}]}])
    found = pk.github_settings(project(tmp_path, "poc"), run=fake_gh(env=env))
    assert "設定あり" not in states(found) and "未確認" in states(found), found


# ---------------------------------------------------------------- secret と変数の名前が登録されているか
def test_要る名前がそろっていれば設定あり(tmp_path):
    found = pk.github_names(project(tmp_path, "poc"), run=fake_gh())
    assert states(found) == ["設定あり"] and "environment poc" in found[0][1]


def test_何も登録していなければ_足りない名前を出す(tmp_path):
    found = pk.github_names(project(tmp_path, "poc"), run=fake_gh(env_secrets=(), repo_vars=()))
    assert states(found) == ["未設定", "未設定"]
    assert "VERCEL_TOKEN・NEON_API_KEY" in found[0][1] and "environment poc" in found[0][1]
    assert "VERCEL_ORG_ID・VERCEL_PROJECT_ID・NEON_PROJECT_ID" in found[1][1] and "リポジトリの変数" in found[1][1]


def test_AWS_は_secret_を求めず_変数だけを見る(tmp_path):
    calls = []
    found = pk.github_names(project(tmp_path, "aws"), run=fake_gh(repo_vars=(), calls=calls))
    assert states(found) == ["未設定"] and "AWS_DEPLOY_ROLE_ARN" in found[0][1] and "production" in found[0][1]
    assert not any("/secrets" in " ".join(c) for c in calls)


def test_environment_にだけある変数は_注意(tmp_path):
    found = pk.github_names(project(tmp_path, "poc"), run=fake_gh(repo_vars=("VERCEL_ORG_ID",), env_vars=ALL_VARS))
    assert states(found) == ["設定あり", "注意"] and "VERCEL_PROJECT_ID・NEON_PROJECT_ID" in found[1][1]


def test_環境の記録で替えた名前を見る(tmp_path):
    root = project(tmp_path, "poc")
    put(root / "docs/00-project/environments.yaml",
        "environments:\n  - name: poc\n    github: {environment: preview, vars: [MY_VAR], secrets: [MY_SECRET]}\n")
    found = pk.github_names(root, run=fake_gh(env_secrets=(), repo_vars=()))
    assert [t for _, t in found if "MY_SECRET" in t and "environment preview" in t] and [t for _, t in found if "MY_VAR" in t]


def test_名前の一覧を読めなければ未確認(tmp_path):
    found = pk.github_names(project(tmp_path, "poc"), run=fake_gh(fail=("environments/poc/secrets", "actions/variables")))
    assert states(found) == ["未確認", "未確認"]


def test_名前だけを受け取り_値は受け取らない(tmp_path):
    calls = []
    pk.github_names(project(tmp_path, "poc"), run=fake_gh(env_vars=ALL_VARS, repo_vars=(), calls=calls))
    assert len(calls) == 3
    for cmd in calls:
        assert "--paginate" in cmd and cmd[cmd.index("--jq") + 1] in (".secrets[].name", ".variables[].name"), cmd


def test_モードが_local_で出し先の指定が無ければ_名前は見ない(tmp_path):
    calls = []
    assert pk.github_names(project(tmp_path, "local"), run=fake_gh(env_secrets=(), repo_vars=(), calls=calls)) == []
    assert calls == []
    assert pk.github_names(project(tmp_path, "local"), "poc", run=fake_gh(env_secrets=(), repo_vars=()))


def test_足りない名前があれば終了コード_1(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for k in (*pk.ENV_KEYS, "XDG_DATA_HOME", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(k, raising=False)
    fake = fake_gh(env_secrets=(), repo_vars=())
    monkeypatch.setattr(pk, "github_settings", lambda r, t=None: pk_real(r, t, run=fake))
    monkeypatch.setattr(pk, "github_names", lambda r, t=None: names_real(r, t, run=fake))
    assert pk.main(["--root", str(project(tmp_path / "p", "poc"))]) == 1
    assert "VERCEL_TOKEN" in capsys.readouterr().out


def test_SessionStart_が手元の鍵を知らせる(tmp_path):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(plain()), HOME=str(tmp_path), VERCEL_TOKEN=SECRET)
    for k in ("GROWTHNOW_LOOP", "GITHUB_ACTIONS"):
        env.pop(k, None)
    p = subprocess.run([sys.executable, str(ROOT / ".claude/hooks/session_start.py"), "--facts"], input="{}",
                       capture_output=True, text=True, env=env, timeout=60)
    assert p.returncode == 0, p.stderr
    facts = json.loads(p.stdout)
    assert any("鍵" in f and "VERCEL_TOKEN" in f for f in facts) and SECRET not in p.stdout, facts


# ---------------------------------------------------------------- workflow: 鍵を読む job は environment を使う
def jobs():
    for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
        for name, job in yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"].items():
            yield path.name, name, job


def test_公開の鍵を読む_job_は_environment_を使う():
    keyed = [(f, n, j) for f, n, j in jobs()
             if any(k in json.dumps(j) for k in ("secrets.VERCEL_TOKEN", "secrets.NEON_API_KEY", "configure-aws-credentials"))]
    assert {(f, n) for f, n, _ in keyed} >= {("poc-deploy.yml", "deploy"), ("deploy.yml", "poc"), ("deploy.yml", "aws")}
    assert [(f, n) for f, n, j in keyed if not j.get("environment")] == []


def test_門番の_job_は_secret_を見ずに確かめる(tmp_path):
    (tmp_path / "project.yaml").write_text("run:\n  deploy: poc\n", encoding="utf-8")
    env = {"VERCEL_ORG_ID": "o", "VERCEL_PROJECT_ID": "p", "NEON_PROJECT_ID": "n"}
    probe = {"node": "24.0.0", "npx": "ok"}.get
    with_secrets = dg.check(tmp_path, "poc", ci=True, environ=env, probe=probe)["missing"]
    without = dg.check(tmp_path, "poc", ci=True, environ=env, probe=probe, secrets=False)["missing"]
    assert any("VERCEL_TOKEN" in m for m in with_secrets) and not any("secret " in m for m in without)


# ---------------------------------------------------------------- AI は承認と設定を動かせない（どのモードでも）
def guard(cmd, root):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(root))
    for k in ("GROWTHNOW_LOOP", "GROWTHNOW_LEAD"):
        env.pop(k, None)
    p = subprocess.run([sys.executable, str(ROOT / ".claude/hooks/guard_bash.py")], capture_output=True, text=True, env=env,
                       input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(root),
                                         "tool_input": {"command": cmd}}))
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}
    return out.get("permissionDecision", "allow"), out.get("permissionDecisionReason", "")


APPROVALS = [
    "gh api -X POST repos/o/r/actions/runs/1/pending_deployments -f state=approved",
    "gh api repos/o/r/actions/runs/1/pending_deployments --input body.json",
    "gh api --method=PUT repos/o/r/environments/poc", "gh api -XDELETE repos/o/r/environments/production",
    "gh api repos/o/r/environments/poc -F wait_timer=0", "gh api -X PUT repos/o/r/actions/secrets/VERCEL_TOKEN",
    "gh secret set VERCEL_TOKEN -b x", "gh secret delete NEON_API_KEY",
    "gh api graphql -f query='mutation { approveDeployments(input: {}) { clientMutationId } }'",
    "curl -X POST https://api.github.com/repos/o/r/actions/runs/1/pending_deployments -d '{}'",
    "bash -c 'gh api -X PUT repos/o/r/environments/poc'",
    "gh api -X DELETE repos/o/r/branches/main/protection", "gh api -X PUT repos/o/r/branches/main/protection --input p.json",
    "gh api --method PATCH repos/o/r/branches/release/x/protection/required_pull_request_reviews -F x=1",
    "gh api -X DELETE repos/o/r/rulesets/1", "gh api repos/o/r/rulesets --input r.json", "gh api orgs/o/rulesets -f name=x",
    "gh api repos/o/r/actions/runs/1/review_custom_gates -f state=approved", "gh api graphql -F query=@q.graphql",
    "gh api graphql --input q.json", "gh api graphql -f query='mutation { deleteBranchProtectionRule(input: {}) { clientMutationId } }'",
    "gh api graphql -f query='mutation { updateRepositoryRuleset(input: {}) { clientMutationId } }'",
    "gh variable set DEPLOY_APPROVAL --body branch-only", "gh variable set DEPLOY_APPROVAL --env production --body branch-only",
    "gh -R o/r variable set X -b y", "gh variable delete DEPLOY_APPROVAL",
    "gh api repos/o/r/actions/variables -f name=DEPLOY_APPROVAL -f value=branch-only",
    "gh api -X PATCH repos/o/r/actions/variables/DEPLOY_APPROVAL -f value=branch-only",
    "gh api -X POST repos/o/r/environments/production/variables -f name=DEPLOY_APPROVAL",
    "gh api orgs/o/actions/variables -f name=DEPLOY_APPROVAL",
    # 前置きの語があっても同じ
    "env gh variable set X -b y", "env FOO=1 gh variable set X -b y", "command gh secret set A -b x",
    "timeout 5 gh variable set X -b y", "timeout -s KILL 5 gh variable delete X", "nohup gh secret delete A",
    "echo y | xargs gh variable set X -b", "if true; then gh variable set X -b y; fi",
    "if gh variable set X -b y; then echo; fi", "for x in 1; do gh variable delete X; done", "{ gh secret set A -b x; }",
    'echo "$(gh variable set X -b y)"',
    "gh api -X POST graphql -f query='mutation { createEnvironment(input: {}) { clientMutationId } }'",
    # curl の書き込みの指定（まとめ書きも）
    "curl -F name=x https://api.github.com/repos/o/r/actions/variables",
    "curl --form name=x https://api.github.com/repos/o/r/actions/variables",
    "curl -d '{}' https://api.github.com/repos/o/r/actions/variables",
    "curl --data='{}' https://api.github.com/repos/o/r/actions/variables",
    "curl --data-urlencode name=x https://api.github.com/repos/o/r/actions/variables",
    "curl --json '{}' https://api.github.com/repos/o/r/actions/variables",
    "curl -T x.json https://api.github.com/repos/o/r/environments/production",
    "curl -X PUT https://api.github.com/repos/o/r/environments/production",
    "curl -fsSX DELETE https://api.github.com/repos/o/r/environments/production",
    "curl -sXPATCH https://api.github.com/repos/o/r/actions/variables/A",
    "curl -fsSd '{}' https://api.github.com/repos/o/r/actions/variables",
    "curl --request=PUT https://api.github.com/repos/o/r/environments/production",
]
READS = [
    "gh api repos/o/r/environments/poc", "gh api repos/o/r/actions/runs/1/pending_deployments", "gh secret list",
    "gh api -X GET repos/o/r/actions/secrets -f per_page=100", "curl https://api.github.com/repos/o/r/environments",
    "uv run python tools/publish_keys.py", "grep -rn pending_deployments tools", "gh api repos/o/r/branches/main/protection",
    "gh api repos/o/r/rulesets", "gh ruleset list", "gh api graphql -f query='{ viewer { login } }'",
    "gh variable list", "gh variable get DEPLOY_APPROVAL", "gh api repos/o/r/actions/variables",
    # curl の小文字の -f は、失敗を値で返す指定（書き込みではない）
    "curl -f https://api.github.com/repos/o/r/actions/variables", "curl -fsS https://api.github.com/repos/o/r/environments",
    "curl --fail -sSL -H 'Accept: application/vnd.github+json' https://api.github.com/repos/o/r/rulesets",
    "curl -fsSo out.json https://api.github.com/repos/o/r/environments/production",
    "curl -fsSX GET https://api.github.com/repos/o/r/environments",
    "env gh variable list", "timeout 5 gh api repos/o/r/environments/production",
    "if gh variable get A; then echo; fi",
]


@pytest.mark.parametrize("mode", ["local", "poc"])
@pytest.mark.parametrize("cmd", APPROVALS)
def test_承認と設定の書き込みは止める(tmp_path, mode, cmd):
    decision, reason = guard(cmd, project(tmp_path, mode))
    assert decision == "deny", (cmd, reason)


@pytest.mark.parametrize("cmd", READS)
def test_読むだけは通る(tmp_path, cmd):
    decision, reason = guard(cmd, project(tmp_path, "poc"))
    assert decision == "allow", (cmd, reason)


def test_文に脅威の見方と始め方の手順がある():
    text = (ROOT / ".claude/HARNESS.md").read_text(encoding="utf-8")
    for word in ("## 脅威の見方", "Required reviewers", "Deployment branches", "environment の secret", "tools/publish_keys.py",
                 "わざと抜けようとする", "文字の照合なので抜けうる", "残る穴と、それを塞ぐ人の決め", "AI 専用の GitHub App"):
        assert word in text, word
