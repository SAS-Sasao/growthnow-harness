"""汎用版の側の「始める前に main の最新を取り込む」（インフラ・ルートの Skill、管理コマンドの知らせ、同期の PR の案内）。"""
from __future__ import annotations

import ast
import json
import os
import pathlib
import subprocess
import sys

import harness_lib as hl
import sync_projects

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_アプリとインフラで同じ中身を配る():
    for rel in (".claude/rules/git-start.md", ".claude/hooks/check_fresh.py"):
        assert (ROOT / "payload" / rel).read_bytes() == (ROOT / "payload-infra" / rel).read_bytes(), rel
    assert "check_fresh.py" in (ROOT / "payload-infra/.claude/settings.json").read_text(encoding="utf-8")


def test_インフラでもブランチを切る所で確認の問いが出ない():
    allow = json.loads((ROOT / "payload-infra/.claude/settings.json").read_text(encoding="utf-8"))["permissions"]["allow"]
    assert "Bash(git switch -c *)" in allow


def test_インフラの_hook_も任意のコマンドが走る_fetch_を止める():
    def decision(cmd: str) -> str:
        inp = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}}
        p = subprocess.run([sys.executable, str(ROOT / "payload-infra/.claude/hooks/guard_bash.py")], input=json.dumps(inp),
                           capture_output=True, text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=str(ROOT / "payload-infra")))
        assert p.returncode == 0, p.stderr
        return json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"] if p.stdout.strip() else "allow"

    for cmd in ("git fetch --upload-pack=x origin", "git pull -u x", "git -c a=b fetch", "git fetch --receive-pack=x",
                "git switch --discard-changes main", "git switch -c x -f", "git checkout -- a.tf", "git checkout .",
                "git restore a.tf", "git clean -fd", "git reset --hard origin/main", "bash -c 'git reset --hard'"):
        assert decision(cmd) == "deny", cmd
    for cmd in ("git fetch origin", "git pull --ff-only origin main", "git push -u origin chore/x",
                "git switch -c x --no-track origin/main", "git restore --staged f", "git commit -m 'git reset --hard はしない'"):
        assert decision(cmd) == "allow", cmd


def test_インフラの_hook_は_承認と鍵と変数の書き込みを止める():
    def decision(cmd: str) -> str:
        inp = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}}
        p = subprocess.run([sys.executable, str(ROOT / "payload-infra/.claude/hooks/guard_bash.py")], input=json.dumps(inp),
                           capture_output=True, text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=str(ROOT / "payload-infra")))
        assert p.returncode == 0, p.stderr
        return json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"] if p.stdout.strip() else "allow"

    for cmd in ("gh variable set DEPLOY_APPROVAL --body branch-only", "gh variable set DEPLOY_APPROVAL --env production -b branch-only",
                "gh -R o/r variable set X -b y", "gh --repo=o/r variable delete X", "gh secret set VERCEL_TOKEN -b x",
                "gh secret delete NEON_API_KEY", "bash -c 'gh variable set X -b y'", "FOO=1 gh variable set X -b y",
                "cd x && gh variable set X -b y", "echo branch-only | gh variable set DEPLOY_APPROVAL",
                "gh api -X PUT repos/o/r/environments/production", "gh api repos/o/r/actions/variables -f name=DEPLOY_APPROVAL",
                "gh api -XPATCH repos/o/r/actions/variables/DEPLOY_APPROVAL", "gh api orgs/o/actions/variables --input x.json",
                "gh api --method=POST repos/o/r/environments/production/variables",
                "gh api repos/o/r/actions/runs/1/pending_deployments -f state=approved",
                "gh api -X DELETE repos/o/r/branches/main/protection", "gh api repos/o/r/rulesets --input r.json",
                "curl -X POST https://api.github.com/repos/o/r/actions/variables -d '{}'"):
        assert decision(cmd) == "deny", cmd
    for cmd in ("gh variable list", "gh variable get DEPLOY_APPROVAL", "gh secret list", "gh api repos/o/r/environments/production",
                "gh api repos/o/r/actions/variables", "gh run list", "git commit -m 'gh variable set は人がする'",
                "grep -rn 'gh variable set' .claude", "python3 tools/gh_rest.py pr-view 1"):
        assert decision(cmd) == "allow", cmd


def test_インフラの_hook_は_アプリの_hook_と同じ例を止めて通す():
    """承認と設定の守りの例は、アプリの試験の一覧（APPROVALS・READS）を正にする。片方だけ抜ける形を作らない。"""
    tree = ast.parse((ROOT / "payload/tests/tools/test_publish_keys.py").read_text(encoding="utf-8"))
    lists = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body
             if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in ("APPROVALS", "READS")}
    hook = str(ROOT / "payload-infra/.claude/hooks/guard_bash.py")

    def denied(cmd: str) -> bool:
        inp = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}}
        p = subprocess.run([sys.executable, hook], input=json.dumps(inp), capture_output=True, text=True,
                           env=dict(os.environ, CLAUDE_PROJECT_DIR=str(ROOT / "payload-infra")))
        assert p.returncode == 0, p.stderr
        return bool(p.stdout.strip()) and json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"

    assert [c for c in lists["APPROVALS"] if not denied(c)] == []
    assert [c for c in lists["READS"] if denied(c)] == []


def test_インフラとルートのSkillに始める前の段がある():
    for rel, word in (("payload-infra/.claude/skills/infra-team/SKILL.md", "git-start.md"),
                      ("payload-infra/.claude/HARNESS.md", "git-start.md"),
                      (".claude/skills/new-project/SKILL.md", "git fetch origin"),
                      (".claude/skills/sync-projects/SKILL.md", "git fetch origin"),
                      ("CLAUDE.md", "git pull --ff-only origin main")):
        assert word in (ROOT / rel).read_text(encoding="utf-8"), rel


def test_HARNESSを読み込んでいない案件には同期のPRで案内する(tmp_path):
    assert "@.claude/HARNESS.md" in sync_projects.import_note(tmp_path)
    md = tmp_path / "CLAUDE.md"
    md.write_text("# 案件\n決まりは `@.claude/HARNESS.md` にある\n", encoding="utf-8")
    assert sync_projects.import_note(tmp_path)
    md.write_text("# 案件\n\n@.claude/HARNESS.md\n", encoding="utf-8")
    assert sync_projects.import_note(tmp_path) == ""


def test_手元の汎用版が遅れていたら道具が知らせる(tmp_path, monkeypatch):
    for k, v in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                 "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}.items():
        monkeypatch.setenv(k, v)

    def git(cwd, *a):
        subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True)

    origin, mine, other = tmp_path / "origin.git", tmp_path / "mine", tmp_path / "other"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(tmp_path, "clone", "-q", str(origin), str(other))
    git(other, "commit", "-q", "--allow-empty", "-m", "1")
    git(other, "push", "-q", "origin", "HEAD:main")
    git(tmp_path, "clone", "-q", str(origin), str(mine))
    assert hl.stale_warning(mine) == ""
    git(other, "commit", "-q", "--allow-empty", "-m", "2")
    git(other, "push", "-q", "origin", "HEAD:main")
    assert "1 コミット遅れている" in hl.stale_warning(mine)
    assert hl.stale_warning(tmp_path) == ""


def test_人が起動するSkillを足したら始める前の段を書く():
    """足した Skill の書き漏れを汎用版の CI で止める（案件が自分で足す Skill は見ないので、配る側のテストには入れない）。"""
    for payload in ("payload", "payload-infra"):
        for f in sorted((ROOT / payload / ".claude/skills").glob("*/SKILL.md")):
            text = f.read_text(encoding="utf-8")
            if "disable-model-invocation: true" in text:
                assert "git-start.md" in text, f.relative_to(ROOT).as_posix()
