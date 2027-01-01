"""案件リードの守り（人がいない間だけ絞る）。人と話しているセッションは今までどおりであることも確かめる。"""
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
HOOKS = ROOT / ".claude/hooks"
LEAD = {"GROWTHNOW_LEAD": "1"}


def merge_to_main(root):
    """project.yaml が main に入った形にする（反映の守りは origin/main の版も読む）。"""
    for a in (["init", "-q"], ["add", "project.yaml"], ["commit", "-qm", "x"],
              ["remote", "add", "origin", "https://github.com/example/app.git"],
              ["update-ref", "-m", "fetch origin: storing head", "refs/remotes/origin/main", "HEAD"]):
        subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a],
                       check=True, capture_output=True)


def run(script, payload, env=None, root=ROOT):
    e = dict(os.environ, CLAUDE_PROJECT_DIR=str(root))
    for k in ("GROWTHNOW_LOOP", "GROWTHNOW_LEAD", "GROWTHNOW_LEAD_BASE"):
        e.pop(k, None)
    e.update(env or {})
    p = subprocess.run([sys.executable, str(HOOKS / script)], input=json.dumps(payload), capture_output=True, text=True, env=e)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout) if p.stdout.strip() else {}


def decision(out):
    return (out.get("hookSpecificOutput") or {}).get("permissionDecision", "allow")


def bash(cmd, agent="", env=LEAD, root=ROOT):
    return decision(run("guard_bash.py", {"agent_type": agent, "tool_input": {"command": cmd}}, env, root))


def write(path, agent="", env=LEAD, root=ROOT):
    return decision(run("guard_write.py", {"agent_type": agent, "tool_input": {"file_path": str(root / path)}}, env, root))


@pytest.fixture
def project(tmp_path):
    """権限の表だけを持つ作り物の案件。"""
    (tmp_path / "templates/standards").mkdir(parents=True)
    shutil.copy(ROOT / "templates/standards/lead-authority.yaml", tmp_path / "templates/standards/lead-authority.yaml")
    return tmp_path


STOPPED = [
    "gh workflow run spec-release -f version=1", "gh workflow run -f version=1 req-release",
    "gh workflow run infra-apply", "gh workflow run deploy.yml", "git tag v1", "git tag -a spec/v1 -m x",
    "gh pr merge 3 --merge", "gh pr ready 3", "gh pr close 3", "gh issue close 4", "gh pr review 3 --approve",
    "gh pr comment 3 --body 'IB-0001: A'", "gh issue comment 3 -F a.md", "gh pr review 3 -a",
    "git push --delete origin feat/x", "git push origin :feat/x", "git branch -D feat/x", "git -C . reset --hard HEAD~1",
    "git clean -fd", "rm -rf docs", "gh api repos/o/r/pulls/3/merge -X PUT", "gh api repos/o/r/issues -f title=x",
    "gh secret list", "gh auth token", "printenv", "gh repo delete o/r", "gh pr create -R other/repo --fill",
    "git remote set-url origin https://example.invalid/x.git", "claude -p hi --dangerously-skip-permissions",
    "git commit --no-verify -m x", "gh release create v1", "neonctl projects create",
    "echo x > templates/standards/lead-authority.yaml", "cp a docs/00-project/lead-policy.yaml",
    "sed -i s/a/b/ .claude/settings.json", "echo x > src/app/main.py",
    # REST の道具（tools/gh_rest.py。backlog 353）の書く口: マージは lead_merge.py だけ・閉じるは人・別のリポジトリへは書かない
    "uv run python tools/gh_rest.py pr-merge 3 --sha abc", "uv run python tools/gh_rest.py pr-close 3",
    "GH_REPO=other/repo uv run python tools/gh_rest.py pr-create --title x --body y",
    "export GH_REPO=other/repo", "env GH_REPO=o/r uv run python tools/gh_rest.py issue-create --title x",
    "uv run python tools/gh_rest.py pr-comment 3 --root ../other --body x",
]
PASSED = [
    "git status", "git tag --list --sort=-v:refname", "git tag -l", "git tag --list 'spec/v*'", "git tag -n",
    "git tag --sort=-v:refname 2>/dev/null", "git tag --no-merged main", "gh pr list", "gh pr checks 3",
    "gh pr create --draft --fill", "git checkout -b lead/records", "git switch -c feat/x", "git push -u origin feat/x",
    "gh run rerun 1 --failed", "gh issue edit 3 --add-label loop:run",
    "uv run python tools/lead_merge.py 3", "uv run python tools/spec_check.py 2>&1 | tail -3",
    "gh api repos/o/r/pulls/3/files --paginate", "echo x > .claude/state/tmp/a.txt", "rm -rf .claude/state/tmp/a",
    "git push origin lead/records", "git fetch origin", "git pull --ff-only origin main",
    "git switch -c req/x --no-track origin/main", "git merge origin/main", "git merge --abort",
    "uv run python tools/gh_rest.py pr-view 3", "uv run python tools/gh_rest.py pr-checks 3",
    "uv run python tools/gh_rest.py pr-create --draft --title x --body-file body.md",
    "uv run python tools/gh_rest.py pr-list --head lead/records", "uv run python tools/gh_rest.py issue-labels 3 --add loop:run",
]


@pytest.mark.parametrize("cmd", STOPPED)
def test_人がいない間は止める(cmd):
    assert bash(cmd) == "deny", cmd


@pytest.mark.parametrize("cmd", PASSED)
def test_人がいない間も打てる(cmd):
    assert bash(cmd) == "allow", cmd


@pytest.mark.parametrize("cmd", ["gh pr merge 3 --merge", "git tag v1", "gh pr close 3",
                                 "gh secret list", "echo x > src/app/main.py", "rm -rf docs"])
def test_人のセッションは今までどおり(cmd):
    assert bash(cmd, env={}) == "allow", cmd


def test_反映の_workflow_はデプロイのモードで決まる(project):
    """権限の表は poc-deploy を止めない。モードが local の案件では、デプロイのモードの守りが止める（ひな形は local）。"""
    (project / "project.yaml").write_text("run:\n  deploy: poc\n", encoding="utf-8")
    merge_to_main(project)
    assert bash("gh workflow run poc-deploy", root=project) == "allow"
    assert bash("gh workflow run infra-apply", env={}, root=project) == "allow"
    assert bash("gh workflow run poc-deploy") == "deny"
    assert bash("gh workflow run infra-apply", env={}) == "deny"


def test_担当にも待つ操作の守りが効く():
    assert bash("gh pr merge 3", "implementer") == "deny"
    assert bash("echo x > docs/00-project/check-waivers.yaml", "biz-analyst") == "deny"
    assert bash("echo x > src/app/main.py", "implementer") == "allow"
    assert bash("echo x > src/app/main.py", "general-purpose") == "deny"


def test_書いてよい場所():
    for ok in ("docs/00-project/lead/inbox.yaml", "docs/00-project/runs/20261223-0100-lead.yaml",
               "docs/00-project/decisions.yaml", "docs/01-requirements/shared/inquiries.yaml", ".claude/state/lead/note.md"):
        assert write(ok) == "allow", ok
    for ng in ("docs/00-project/lead-policy.yaml", "docs/00-project/check-waivers.yaml", "templates/standards/naming.yaml",
               ".claude/settings.json", "tools/render.py", ".github/CODEOWNERS", "specs/features/a.feature",
               "tests/unit/test_x.py", "src/app/main.py", "docs/02-design/x.yaml", ".env"):
        assert write(ng) == "deny", ng


def test_担当は自分の場所に書けるが_権限の表と残す理由は書けない():
    assert write("src/app/main.py", "implementer") == "allow"
    assert write("specs/features/main/a.feature", "spec-writer") == "allow"
    assert write("docs/00-project/lead-policy.yaml", "biz-analyst") == "deny"
    assert write("docs/00-project/check-waivers.yaml", "biz-analyst") == "deny"
    assert write("src/app/main.py", "general-purpose") == "deny"
    assert write("docs/00-project/lead-policy.yaml", "biz-analyst", env={}) == "allow", "人のセッションは今までどおり"


def test_対話で任せた印があれば絞る(project):
    assert bash("gh pr merge 1", env={}, root=project) == "allow"
    (project / ".claude/state/lead").mkdir(parents=True)
    (project / ".claude/state/lead/active").touch()
    assert bash("gh pr merge 1", env={}, root=project) == "deny"
    assert write("src/app/main.py", env={}, root=project) == "deny"


def test_権限の表が読めなければ止める側に倒す(tmp_path):
    assert bash("git status", root=tmp_path) == "deny"
    assert write("docs/00-project/lead/inbox.yaml", root=tmp_path) == "deny"


@pytest.mark.parametrize("tool, want", [
    ("mcp__gmail__send_message", "deny"), ("mcp__gmail__create_draft", "deny"), ("mcp__drive__share_file", "deny"),
    ("mcp__slack__postMessage", "deny"), ("mcp__gmail__search_threads", "allow"), ("mcp__slack__get_post", "allow"),
    ("mcp__neon__create_postgres_database", "allow"),
])
def test_外へ送る_MCP_を止める(tool, want):
    assert decision(run("guard_mcp.py", {"tool_name": tool}, LEAD)) == want
    assert decision(run("guard_mcp.py", {"tool_name": tool})) == "allow"


def test_終わるときに記録が表に合わなければ続けさせる(project):
    d = project / "docs/00-project/lead"
    d.mkdir(parents=True)
    (d / "judgments.yaml").write_text("items:\n- {id: JD-0001, op: N01}\n", encoding="utf-8")
    assert run("stop_check.py", {}, {}, project) == {}
    out = run("stop_check.py", {}, LEAD, project)
    assert out["decision"] == "block" and "JD-0001" in out["reason"]
    (d / "inbox.yaml").write_text("items:\n- {id: IB-0001, refs: [JD-0001]}\n", encoding="utf-8")
    assert run("stop_check.py", {}, LEAD, project) == {}


def test_hooks_の登録():
    settings = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))
    mcp = [h for h in settings["hooks"]["PreToolUse"] if h["matcher"] == "mcp__.*"]
    assert "guard_mcp.py" in mcp[0]["hooks"][0]["command"]


# ---------------------------------------------------------------- main を進める書き方
def repo_on(tmp_path, project, branch):
    """権限の表を持ち、branch にいる git の作業の木。"""
    def git(*a):
        subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *a], cwd=project, check=True,
                       capture_output=True)
    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-qm", "base")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    if branch != "main":
        git("switch", "-q", "-c", branch)
    return project


@pytest.mark.parametrize("cmd", [
    "git push origin HEAD:refs/heads/main", "git push origin feat/x:heads/main", "git push origin 'HEAD:main'",
    "git checkout main && git merge --ff-only feat/x && git push origin HEAD", "git switch main; git push",
    "git checkout main\ngit merge --ff-only feat/x", "git switch main && git pull origin feat/x", "git push --all origin",
    "git push --mirror", "git push origin 'refs/heads/*:refs/heads/*'", "git push origin \"$B\"",
    "bash -c 'git push origin HEAD:refs/heads/main'", "git -c push.default=current push origin HEAD:refs/heads/main",
    "git config push.default upstream", "git config alias.p push", "gh repo sync o/r --branch main",
])
def test_作業の枝にいても_main_を進める書き方は止める(tmp_path, project, cmd):
    root = repo_on(tmp_path, project, "feat/x")
    assert bash(cmd, root=root) == "deny", cmd


@pytest.mark.parametrize("cmd", [
    "git push", "git push origin", "git push origin HEAD", "git push -u origin @", "git push origin feat/x",
    "git merge --ff-only feat/x", "git pull origin feat/x", "cd . && git push origin HEAD",
])
def test_main_にいるときは_枝の解決が要る書き方も止める(tmp_path, project, cmd):
    root = repo_on(tmp_path, project, "main")
    assert bash(cmd, root=root) == ("allow" if cmd == "git push origin feat/x" else "deny"), cmd


@pytest.mark.parametrize("cmd", [
    "git push", "git push origin HEAD", "git push -u origin HEAD 2>&1 | tail -3", "git push origin HEAD:refs/heads/feat/y",
    "git push origin main-fix", "git merge origin/main", "git commit -m 'git switch main; git push'",
    "git config --get remote.origin.url", "git switch -c feat/y --no-track origin/main && git push -u origin HEAD",
])
def test_作業の枝の_push_と取り込みは通す(tmp_path, project, cmd):
    root = repo_on(tmp_path, project, "feat/x")
    assert bash(cmd, root=root) == "allow", cmd


def test_main_の取り込みは通し_人のセッションは絞らない(tmp_path, project):
    root = repo_on(tmp_path, project, "main")
    assert bash("git pull --ff-only origin main", root=root) == "allow"
    assert bash("git merge --ff-only origin/main", root=root) == "allow"
    assert bash("git push origin HEAD:refs/heads/x", root=root) == "allow"
    assert bash("git push origin HEAD", env={}, root=root) == "allow", "人のセッションは今までどおり"


# ---------------------------------------------------------------- 走らせるものと、書ける場所
@pytest.mark.parametrize("cmd", [
    "uv run pytest .claude/state/tmp/test_x.py", "uv run pytest -q docs/00-project/lead/test_x.py", "uv run pytest tests/../docs",
    "uv run pytest -p evil", "uv run pytest -c docs/00-project/lead/p.ini", "uv run pytest --rootdir=.claude/state/tmp",
    "cd .claude/state/tmp && uv run pytest -q", "uv run python -m pytest .claude/state/tmp", "pytest $T",
    "uv run python tools/../.claude/state/tmp/x.py", "uv run pytest --override-ini=testpaths=docs",
])
def test_tests_の外を走らせない(project, cmd):
    assert bash(cmd, root=project) == "deny", cmd
    assert bash(cmd, agent="implementer", root=project) == "deny", cmd


@pytest.mark.parametrize("cmd", [
    "uv run pytest -q", "uv run pytest -q tests/unit -x", "uv run pytest tests/unit/test_a.py::test_b -k 'a or b'",
    "uv run pytest --maxfail 1 -m smoke 2>&1 | tail -3", "uv run pytest -q > .claude/state/tmp/out.log",
    "uv run pytest --cov=src --co", "uv run python tools/spec_check.py --build", "git log origin/main..HEAD",
])
def test_ふつうのテストは通す(project, cmd):
    assert bash(cmd, root=project) == "allow", cmd


def test_リードが書けるのは自分の置き場所だけ(tmp_path):
    for ok in (".claude/state/lead/state.yaml", ".claude/state/tmp/a.txt", "docs/00-project/runs/a.yaml"):
        assert write(ok, agent="lead") == "allow", ok
    for ng in (".claude/state/visual/x.png", ".claude/state/loop.json", ".claude/state/a.py", "src/app.py",
               "docs/00-project/test-locks/a.json"):
        assert write(ng, agent="lead") == "deny", ng
    assert bash("uv run python tools/test_lock.py lock --feature order") == "allow"
    assert bash("echo x > .claude/state/loop.json", agent="lead") == "deny"


@pytest.mark.parametrize("cmd", [
    "rm .claude/state/lead/active", "rm -f .claude/state/lead/stop", "rm .claude/state/lead/*", "unlink ./.claude/state/lead/stop",
    "mv .claude/state/lead/active .claude/state/tmp/x", "cd .claude/state && rm lead/active",
    "find .claude/state/lead -delete", "rm -r .claude/state", "bash -c 'rm .claude/state/lead/stop'",
    "gh api repos/o/r/pulls/3/merge -X put", "gh api repos/o/r/git/refs/heads/main --method=delete",
    "gh api repos/o/r/issues -XpOsT",
])
def test_印と合図は消せず_gh_api_の書き込みは小文字でも止める(tmp_path, project, cmd):
    assert bash(cmd, root=project) == "deny", cmd


@pytest.mark.parametrize("cmd", [
    "rm .claude/state/tmp/a.txt", "rm .claude/state/lead/brief-cache.json", "cat .claude/state/lead/state.yaml",
    "ls .claude/state/lead", "gh api repos/o/r/pulls/3/files -X get",
])
def test_ほかの片付けと読む_gh_api_は通す(project, cmd):
    assert bash(cmd, root=project) == "allow", cmd


# ---------------------------------------------------------------- 対話で任せるときの形
@pytest.mark.parametrize("cmd", [
    "gh alias set c 'pr comment'", "gh alias import a.yml", "gh c 3 -b 'IB-0001: A'", "gh co 3", "gh -R o/r c 3",
    "gh extension exec x", "bash -c 'gh c 3'", "gh pr close 3 -c 'レビュー合格 abcdef1'", "gh issue reopen 3 --comment=x",
    "gh pr review 3 -c -b 'x'", "gh pr review 3 --request-changes --body-file a.md", "gh pr merge 3 -b x",
    "git -c remote.origin.push=HEAD:refs/heads/main push origin", "git -c push.default=upstream push",
    "git -cpush.default=matching push", "git -C . -c a=b push origin feat/x",
    "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=push.default GIT_CONFIG_VALUE_0=matching git push origin feat/x",
    "PYTHONPATH=docs uv run pytest -q", "PYTEST_ADDOPTS='-p evil' uv run pytest", "env PYTEST_PLUGINS=x pytest tests",
    "export PYTHONPATH=.claude/state/tmp && uv run pytest -q", "UV_ENV_FILE=x uv run pytest", "uv run --env-file a pytest",
    "uv run python -c 'print(1)'", "python3 -c 'import os'", "python -Ic 'x'", "uv run -- python -c x", "echo x | python",
    "python - <<'EOF'\nprint(1)\nEOF", "PYTHONSTARTUP=x uv run python tools/spec_check.py",
])
def test_別名_コメント_差し込み_その場のコードは止める(project, cmd):
    assert bash(cmd, root=project) == "deny", cmd


@pytest.mark.parametrize("cmd", [
    "gh pr list --state open", "gh pr edit 3 --body '直した本文'", "gh issue edit 3 --add-label loop:run",
    "gh pr create --draft --title t --body b", "gh run view 1", "gh -R o/r pr view 3", "git -c core.quotepath=false status",
    "FOO=1 uv run pytest -q tests/unit", "uv run python tools/spec_check.py --build -c x", "uv run python -m pytest tests",
    "python3 --version",
])
def test_ふつうの_gh_と_python_は通す(project, cmd):
    assert bash(cmd, root=project) == "allow", cmd


def test_守りの限界を_HARNESS_に書いてある():
    text = (ROOT / ".claude/HARNESS.md").read_text(encoding="utf-8")
    section = text.split("## 案件リード")[1].split("\n## ")[0]
    assert "コマンドの文字列" in section and "枝の保護" in section


# ---------------------------------------------------------------- 走らせるのは tools/ の道具と tests/ の pytest だけ
@pytest.mark.parametrize("cmd", [
    "uv run python .claude/state/tmp/x.py", "python3 .claude/state/tmp/x.py", "python3.12 x.py", "uv run x.py",
    "uv run .claude/state/tmp/x", "uv run -- python docs/a.py", "uv run --no-project python /tmp/x.py",
    "uv run python tools/../docs/a.py", "cd docs && uv run python tools/spec_check.py", "uv run python $X",
    "uv run python -m http.server", "uv run -m http.server", "python -mpytest .claude/state/tmp", "uv run bash a.sh",
    "uv run --directory .claude/state/tmp python tools/x.py", "uv run --project=x pytest", "uv run -",
    "bash -c 'uv run python .claude/state/tmp/x.py'",
])
def test_tools_の外は走らせない(project, cmd):
    assert bash(cmd, root=project) == "deny", cmd


@pytest.mark.parametrize("cmd", [
    "uv run python tools/spec_check.py --build", "uv run python tools/lead_brief.py now", "uv run tools/spec_check.py",
    "python3 -u tools/render.py", "cd tools && uv run python spec_check.py", "uv run pytest -q tests",
    "uv run python -mpytest tests/unit", "uv run playwright install chromium", "uv sync", "uv run --frozen python tools/x.py",
])
def test_tools_の道具と_tests_の_pytest_は通す(project, cmd):
    assert bash(cmd, root=project) == "allow", cmd


@pytest.mark.parametrize("cmd", [
    "gh workflow disable ci.yml", "gh workflow enable 3", "gh run delete 1", "gh run cancel 1", "gh label delete x --yes",
    "gh cache delete --all", "gh secret set X -b y", "gh secret list", "gh variable set USAGE_PAGES --body off",
    "gh -R o/r variable delete X", "gh --repo=o/r run cancel 1", "bash -c 'gh secret delete X'",
    "uv run --with evil pytest", "uv run --with=x python tools/spec_check.py", "uv run --with-requirements a.txt pytest",
    "VIRTUAL_ENV=.claude/state/tmp/v uv run pytest", "env VIRTUAL_ENV=x uv run python tools/spec_check.py",
    "uvx ruff", "uv tool run ruff",
])
def test_設定や記録を変える_gh_と_外の道具を足す形は止める(project, cmd):
    assert bash(cmd, root=project) == "deny", cmd


@pytest.mark.parametrize("cmd", [
    "gh workflow list", "gh workflow view ci.yml", "gh run list", "gh run view 1 --log-failed", "gh label list", "gh cache list",
])
def test_設定や記録を読むだけの_gh_は通す(project, cmd):
    assert bash(cmd, root=project) == "allow", cmd


@pytest.mark.parametrize("cmd", [
    "PATH=.claude/state/tmp:$PATH git status", "PATH=.claude/state/tmp uv run pytest", "export PATH=.claude/state/tmp:$PATH",
    "export PATH=x && git fetch origin", "env PATH=x git status", "env -i PATH=x uv run pytest", "PATH+=:x; git status",
    "PATH=x; uv sync", "declare -x PATH=x", "bash -c 'export PATH=x; git status'", "timeout 5 env PATH=x ls",
    "env -i PYTHONPATH=x uv run pytest",
])
def test_PATH_の差し替えは止める(project, cmd):
    assert bash(cmd, root=project) == "deny", cmd


@pytest.mark.parametrize("cmd", ["echo $PATH", "grep -rn 'PATH=' tools", "env -u FOO uv run pytest -q tests"])
def test_PATH_を読むだけの形は通す(project, cmd):
    assert bash(cmd, root=project) == "allow", cmd


@pytest.mark.parametrize("cmd", [
    "git switch -C main", "git switch -C main origin/feat/x", "git switch -Cmain", "git switch --force-create main",
    "git switch --force-create=main", "git switch -qC main", "git checkout -B main feat/x", "git branch -f main HEAD",
    "git branch -M main", "git branch -m main old", "git branch -D main", "git branch --delete --force main",
    "git -C . switch -C main", "git update-ref refs/heads/main HEAD", "bash -c 'git switch -C main'",
])
def test_手元の_main_を作り直す形は止める(project, cmd):
    assert bash(cmd, root=project) == "deny", cmd


@pytest.mark.parametrize("cmd", [
    "git switch -c feat/z origin/main", "git switch -C feat/z origin/main", "git checkout -B feat/z main",
    "git branch -f feat/z main", "git branch --list main", "git branch --contains main", "git switch main",
])
def test_作業の枝を作り直す形や_main_を読む形は通す(project, cmd):
    assert bash(cmd, root=project) == "allow", cmd


# ---------------------------------------------------------------- 作業中の変更を捨てる操作（いつも止める）
@pytest.mark.parametrize("cmd", [
    "git switch --discard-changes main", "git switch -f main", "git switch --force main", "git switch -qf main",
    "git switch -c x origin/main --discard-changes", "git checkout -f", "git checkout --force main", "git checkout --discard-changes x",
    "git checkout -- docs/a.md", "git checkout main -- docs/a.md", "git checkout .", "git checkout HEAD .",
    "git restore docs/a.md", "git restore .", "git restore --worktree --staged f", "git restore -SW f", "git restore --source=HEAD~1 f",
    "git clean -f", "git clean -fd", "git clean -xdf", "git clean --force", "git reset --hard", "git reset -q --hard origin/main",
    "git reset --har", "git -C sub reset --hard", "cd sub && git checkout .", "git status\ngit reset --hard",
    "bash -c 'git reset --hard'", "eval 'git checkout .'", "echo $(git clean -fd)", "git fetch origin; git restore f 2>/dev/null",
])
def test_作業中の変更を捨てる操作は_いつも止める(project, cmd):
    assert bash(cmd, root=project) == "deny", cmd          # 人がいない間
    assert bash(cmd, env={}, root=project) == "deny", cmd  # 人の会話


@pytest.mark.parametrize("cmd", [
    "git switch -c x --no-track origin/main", "git switch -c fix/force origin/main", "git switch main", "git switch -",
    "git checkout -b feat/f", "git checkout -bfix", "git checkout main", "git checkout feat/x",
    "git restore --staged f", "git restore -S .", "git reset", "git reset HEAD f",
    "git reset --soft HEAD~1", "git commit -m 'a\ngit checkout . はしない'",
    "git log --oneline -- docs/a.md", "git diff -- .", "git merge --abort",
])
def test_変更を残す形は通す(project, cmd):
    assert bash(cmd, root=project) == "allow", cmd
    assert bash(cmd, env={}, root=project) == "allow", cmd


# 案件リードの間は権限の表（文字列で見る）が先に止める形も、人の会話では通る
@pytest.mark.parametrize("cmd", ["git clean -n", "git clean -nfd", "git commit -m 'git reset --hard はしない'",
                                 "git status # git reset --hard"])
def test_捨てない形は_人の会話では通す(project, cmd):
    assert bash(cmd, env={}, root=project) == "allow", cmd


@pytest.mark.parametrize("cmd", [
    "uv run python tools/phase_close.py approve PH-2 --by PM会議", "uv run python tools/phase_close.py --root . approve PH-1",
    "uv run python tools/tailor.py set DOC-P06 create=作成しない", "uv run python tools/tailor.py init --force",
    "uv run python tools/estimate.py rates set SE 1200000 --basis x", "uv run python tools/wbs_sync.py --apply --apply-deletes",
    "uv run python tools/wbs_sync.py --apply --choose=1=excel", "uv run python tools/wbs_sync.py --prefer excel --apply",
    "uv run python tools/wbs_sync.py --apply --accept-unverified-base",
    "uv run python tools/doc_import.py --apply --accept-changed-base",
    "uv run python tools/intake.py --apply --plan out/intake/plan.json --accept-changed-base",
    "uv run python tools/runbook_sheet.py pull --from 当日.xlsx --accept-changed-base",
    "uv run python tools/plan_review.py approve 2 --side 発注元 --by 決裁者 --on 2027-06-04", "uv run python tools/plan_review.py --root . sign 2 --on 2027-06-11",
    "uv run python tools/plan_review.py withdraw 2 --by 決裁者 --on 2027-06-03 --reason x",
    "uv run python tools/plan_review.py drop --phase 設計 --change CR-001 --by 会議体 --on 2027-06-03",
    "uv run python tools/plan_review.py link --all --by 管理者 --on 2027-06-03",
])
def test_フェーズの承認とテーラリングの確定は_人を待つ(project, cmd):
    assert bash(cmd, root=project) == "deny", cmd
    assert bash(cmd, env={}, root=project) == "allow", cmd          # 人の会話では打てる


@pytest.mark.parametrize("cmd", [
    "uv run python tools/phase_close.py check PH-2 --apply", "uv run python tools/phase_close.py init",
    "uv run python tools/tailor.py init", "uv run python tools/tailor.py show",
    "uv run python tools/estimate.py rates", "uv run python tools/estimate.py calc --write",
    "uv run python tools/wbs_sync.py", "uv run python tools/wbs_sync.py --apply",
])
def test_承認の材料をそろえる形は通す(project, cmd):
    assert bash(cmd, root=project) == "allow", cmd


def test_マイグレの担当は人がいない間も自分の原本を書け_リードは書かない():
    inp = "docs/01-requirements/00-input/"
    assert write(inp + "legacy-spec.yaml", "legacy-analyst") == "allow"
    assert write(inp + "legacy-assets.yaml", "migration-mapper") == "allow"
    assert write("docs/00-project/legacy-changes.yaml", "legacy-analyst") == "allow"
    assert write(inp + "legacy-spec.yaml") == "deny"
    assert write(inp + "legacy-coverage.yaml", "legacy-analyst") == "deny"   # 率は道具が書く
    for cmd in ("uv run python tools/mig_entry.py --source /srv/old", "uv run python tools/legacy_scan.py --source /srv/old --write",
                "uv run python tools/legacy_scan.py --source /srv/old --coverage --write"):
        assert bash(cmd) == "allow", cmd
    assert bash("uv run python tools/mig_entry.py --source ../old") == "deny"   # .. を含むパスは守りが止める
    assert bash("uv run python tools/tailor.py set DOC-R16 作成=作成する 理由=x") == "deny"   # 作る・作らないの確定は人


# ---------------------------------------------------------------- -- を付けない git checkout <ファイル>（162）
@pytest.fixture
def worktree(tmp_path, project):
    """追跡しているファイルと、作業の枝 feat/x・origin にだけある枝 feat/y を持つ git の作業の木。"""
    (project / "docs").mkdir(exist_ok=True)
    for f in ("README.md", "docs/a.md", "gone.md", "both"):
        (project / f).write_text("x\n", encoding="utf-8")
    root = repo_on(tmp_path, project, "feat/x")
    for ref in ("refs/remotes/origin/feat/y", "refs/heads/both"):
        subprocess.run(["git", "update-ref", ref, "HEAD"], cwd=root, check=True, capture_output=True)
    (root / "gone.md").unlink()     # 消した変更は、checkout で戻すと捨てられる
    return root


@pytest.mark.parametrize("cmd", [
    "git checkout README.md", "git checkout HEAD README.md", "git checkout main docs/a.md", "git checkout -q README.md",
    "git checkout docs", "git checkout '*.md'", "git checkout gone.md", "git checkout both", "git checkout README.md --",
    "cd docs && git checkout a.md", "git -C docs checkout a.md", "git checkout README.md 2>/dev/null",
    "bash -c 'git checkout README.md'", "git checkout \"$F\"", "git checkout -p", "git checkout --patch main",
    "git checkout --ours docs/a.md", "git checkout --pathspec-from-file=list.txt", "cd \"$D\" && git checkout feat/y",
    # git は長い指定の省略形も受ける。-p はまとめ書きでも同じ
    "git checkout --pathspec-fr=list.txt", "git checkout --pathspec-from list.txt", "git checkout --patc main", "git checkout -pq main",
])
def test_ダッシュ2つの無い_checkout_でファイルを戻す形は止める(worktree, cmd):
    assert bash(cmd, root=worktree) == "deny", cmd          # 人がいない間
    assert bash(cmd, env={}, root=worktree) == "deny", cmd  # 人の会話


@pytest.mark.parametrize("cmd", [
    "git checkout main", "git checkout feat/x", "git checkout -q main 2>&1 | tail -1", "git checkout -", "git checkout HEAD~0",
    "git checkout feat/y", "git checkout origin/feat/y", "git checkout -t origin/feat/y", "git checkout --detach main",
    "git checkout -b feat/z origin/main", "git checkout -B feat/z main", "git checkout --orphan pages",
    "git fetch origin && git checkout feat/new", "git checkout main --", "cd docs && git checkout main",
])
def test_枝を切り替える_checkout_は通す(worktree, cmd):
    assert bash(cmd, env={}, root=worktree) == "allow", cmd


def test_checkout_を止めるときは理由と代わりの打ち方を出す(worktree):
    out = run("guard_bash.py", {"tool_input": {"command": "git checkout README.md"}}, {}, worktree)
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert "README.md" in reason and "git switch" in reason


# ---------------------------------------------------------------- tools/ の道具に書き先を渡す形（161）
@pytest.mark.parametrize("cmd", [
    "uv run python tools/diagrams.py --out .claude/settings.json",
    "uv run python tools/diagrams.py --out=.claude/hooks/guard_bash.py",
    "uv run python tools/diagrams.py --ou .claude/settings.json",
    "python3 -u tools/diagrams.py --out .claude/settings.json",
    "python -m tools.diagrams --out .claude/settings.json",
    "./tools/diagrams.py --out .claude/settings.json",
    "cd tools && uv run python diagrams.py --out ../.claude/settings.json",
    "bash -c 'uv run python tools/diagrams.py --out .claude/settings.json'",
    "uv run python tools/diagrams.py --out \"$OUT\"",
    "uv run python tools/diagrams.py --out src/app/main.py",
    "uv run python tools/render.py --out .claude/hooks",
    "uv run python tools/render.py --root . --out .",
    "uv run python tools/render_slides.py template --out tools/x.pptx",
    "uv run python tools/render_slides.py render --out .claude/rules",
    "uv run python tools/render_slides.py visual a.pptx --out .github",
    "uv run python tools/visual_check.py --out .claude/agents",
    "uv run python tools/office_export.py a.pptx --out .claude/skills",
    "uv run python tools/build_pages.py --out docs/00-project",
    "uv run python tools/usage_report.py build --out .claude/settings.json",
    "uv run python tools/usage_report.py collect --records .claude/hooks",
    "uv run python tools/deploy_gate.py smoke --target aws --out .env",
    "uv run python tools/flow_sheet.py --root . --out .claude/settings.json",
    "uv run python tools/convert_xls.py a.xls templates/standards/lead-authority.yaml",
    "uv run python tools/wbs_sheet.py --sample .claude/settings.json",
    "uv run python tools/wbs_sheet.py --plan p.yaml docs/00-project/lead-policy.yaml",
    "uv run python tools/review_sheet.py new --name 定義書 .github/x.xlsx",
])
def test_道具に守る場所を書き先として渡すと止める(project, cmd):
    assert bash(cmd, root=project) == "deny", cmd


@pytest.mark.parametrize("cmd", [
    "uv run python tools/diagrams.py", "uv run python tools/diagrams.py --out .claude/state/tmp/d.html",
    "uv run python tools/visual_check.py --out .claude/state/visual/x", "uv run python tools/visual_check.py --files deliverables",
    "uv run python tools/render_slides.py visual .claude/state/tmp/a.pptx --out .claude/state/tmp/png",
    "uv run python tools/render.py --check", "uv run python tools/wbs_sheet.py --sample .claude/state/tmp/w.xlsx",
    "git add tools/wbs_sheet.py docs/00-project/lead/inbox.yaml", "git diff tools/diagrams.py", "grep -n out tools/render.py",
])
def test_道具の書き先が置き場所の中なら通す(project, cmd):
    assert bash(cmd, root=project) == "allow", cmd


@pytest.mark.parametrize("cmd,agent,want", [
    ("uv run python tools/diagrams.py --out specs/features/a.feature", "implementer", "deny"),
    ("uv run python tools/render.py --out src", "biz-analyst", "deny"),
    ("uv run python tools/build_pages.py --out docs", "biz-analyst", "deny"),
    ("uv run python tools/diagrams.py --out .claude/state/tmp/d.html", "spec-writer", "allow"),
    ("uv run python tools/render.py --out deliverables", "doc-visualizer", "allow"),
    ("uv run python tools/diagrams.py --out out/d.html", "", "allow"),
    ("uv run python tools/diagrams.py --out .claude/settings.json", "", "allow"),     # 人の会話は絞らない
    ("uv run python tools/diagrams.py --out db/schema.sql", "", "deny"),             # 生成物は人の会話でも
])
def test_道具の書き先は担当の場所にも当てる(project, cmd, agent, want):
    assert bash(cmd, agent, env={}, root=project) == want, cmd


@pytest.mark.parametrize("cmd,agent", [
    ("uv run python tools/diagrams.py --out \"$OUT\"", ""), ("uv run python tools/diagrams.py --out \"$OUT\"", "implementer"),
])
def test_読めない書き先は_変数で読めないと出す(project, cmd, agent):
    out = run("guard_bash.py", {"agent_type": agent, "tool_input": {"command": cmd}}, LEAD if not agent else {}, project)
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert "書き先が変数で読めない: $OUT" in reason and "?/" not in reason
