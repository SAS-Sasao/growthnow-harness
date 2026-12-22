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
    "git push --delete origin feat/x", "git push origin :feat/x", "git branch -D feat/x", "git -C . reset --hard HEAD~1",
    "git clean -fd", "rm -rf docs", "gh api repos/o/r/pulls/3/merge -X PUT", "gh api repos/o/r/issues -f title=x",
    "gh secret list", "gh auth token", "printenv", "gh repo delete o/r", "gh pr create -R other/repo --fill",
    "git remote set-url origin https://example.invalid/x.git", "claude -p hi --dangerously-skip-permissions",
    "git commit --no-verify -m x", "gh release create v1", "neonctl projects create",
    "echo x > templates/standards/lead-authority.yaml", "cp a docs/00-project/lead-policy.yaml",
    "sed -i s/a/b/ .claude/settings.json", "echo x > src/app/main.py",
]
PASSED = [
    "git status", "git tag --list --sort=-v:refname", "git tag -l", "git tag --list 'spec/v*'", "git tag -n",
    "git tag --sort=-v:refname 2>/dev/null", "git tag --no-merged main", "gh pr list", "gh pr checks 3",
    "gh pr create --draft --fill", "git checkout -b lead/records", "git switch -c feat/x", "git push -u origin feat/x",
    "gh workflow run poc-deploy", "gh run rerun 1 --failed", "gh run cancel 1", "gh issue edit 3 --add-label loop:run",
    "uv run python tools/lead_merge.py 3", "uv run python tools/spec_check.py 2>&1 | tail -3",
    "gh api repos/o/r/pulls/3/files --paginate", "echo x > .claude/state/tmp/a.txt", "rm -rf .claude/state/tmp/a",
    "git push origin lead/records", "git fetch origin", "git pull --ff-only origin main",
    "git switch -c req/x --no-track origin/main", "git merge origin/main", "git merge --abort",
]


@pytest.mark.parametrize("cmd", STOPPED)
def test_人がいない間は止める(cmd):
    assert bash(cmd) == "deny", cmd


@pytest.mark.parametrize("cmd", PASSED)
def test_人がいない間も打てる(cmd):
    assert bash(cmd) == "allow", cmd


@pytest.mark.parametrize("cmd", ["gh pr merge 3 --merge", "git tag v1", "gh workflow run infra-apply", "gh pr close 3",
                                 "gh secret list", "echo x > src/app/main.py", "rm -rf docs"])
def test_人のセッションは今までどおり(cmd):
    assert bash(cmd, env={}) == "allow", cmd


def test_担当にも待つ操作の守りが効く():
    assert bash("gh pr merge 3", "implementer") == "deny"
    assert bash("echo x > docs/00-project/check-waivers.yaml", "biz-analyst") == "deny"
    assert bash("echo x > src/app/main.py", "implementer") == "allow"
    assert bash("echo x > src/app/main.py", "general-purpose") == "deny"


def test_書いてよい場所():
    for ok in ("docs/00-project/lead/inbox.yaml", "docs/00-project/runs/20261223-0100-lead.yaml",
               "docs/00-project/decisions.yaml", "docs/01-requirements/shared/inquiries.yaml", ".claude/state/note.md"):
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
