"""作業を始める前に main の最新を取り込む決まり（git-start.md）と、遅れを知らせる hook（check_fresh.py）。"""
import json
import os
import pathlib
import subprocess
import sys
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
HOOK = ROOT / ".claude/hooks/check_fresh.py"
STARTS = ["pj", "req-team", "design-team", "build-loop", "env-setup", "poc", "estimate", "doc-talk",
          "doc-import", "usage-report", "review"]
ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def git(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True,
                          env=dict(os.environ, **ENV)).stdout.strip()


def commit(repo, name):
    (repo / name).write_text(name, encoding="utf-8")
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", name)


def hook(project, **env):
    p = subprocess.run([sys.executable, str(HOOK)], input=json.dumps({"hook_event_name": "SessionStart"}),
                       capture_output=True, text=True, timeout=60,
                       env=dict(os.environ, CLAUDE_PROJECT_DIR=str(project), **env))
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"] if p.stdout.strip() else ""


@pytest.fixture
def repos(tmp_path):
    """origin（bare）と、そこから取った手元・別の人の 2 つ。"""
    origin, mine, other = tmp_path / "origin.git", tmp_path / "mine", tmp_path / "other"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(tmp_path, "clone", "-q", str(origin), str(other))
    git(other, "checkout", "-q", "-B", "main")
    commit(other, "a")
    git(other, "push", "-q", "origin", "main")
    git(tmp_path, "clone", "-q", str(origin), str(mine))
    return mine, other


def test_最新なら何も言わない(repos):
    assert hook(repos[0]) == ""


def test_手元のmainが遅れていたら1行で知らせpullはしない(repos):
    mine, other = repos
    commit(other, "b")
    commit(other, "c")
    git(other, "push", "-q", "origin", "main")
    git(mine, "switch", "-q", "-c", "req/x")          # 作業のブランチにいても main を見る
    head = git(mine, "rev-parse", "main")
    out = hook(mine)
    assert "2 コミット遅れている" in out and "git-start.md" in out and "\n" not in out
    assert git(mine, "rev-parse", "main") == head


def test_originが無ければ何も言わない(tmp_path):
    repo = tmp_path / "solo"
    git(tmp_path, "init", "-q", "-b", "main", str(repo))
    commit(repo, "a")
    assert hook(repo) == ""


def test_取得できなくても止めない(repos, tmp_path):
    git(repos[0], "remote", "set-url", "origin", str(tmp_path / "無い"))
    assert "未確認" in hook(repos[0])


@pytest.mark.skipif(os.name == "nt", reason="sleep を使う")
def test_取得は5秒で打ち切る(repos):
    git(repos[0], "remote", "set-url", "origin", "ssh://example.invalid/x.git")
    start = time.time()
    assert "未確認" in hook(repos[0], GIT_SSH_COMMAND="sleep 40 #", GIT_SSH_VARIANT="ssh")
    assert time.time() - start < 20


def test_セッションの始めに呼ばれる():
    s = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))
    commands = [h["command"] for g in s["hooks"]["SessionStart"] for h in g["hooks"]]
    assert any("check_fresh.py" in c for c in commands)


def test_取り込みの3つは許可にあり履歴を壊す操作は無い():
    allow = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))["permissions"]["allow"]
    assert {"Bash(git fetch:*)", "Bash(git pull --ff-only:*)", "Bash(git merge origin/main:*)"} <= set(allow)
    assert not [a for a in allow if "--force" in a or "reset" in a]


def test_作業を始めるSkillは最初に最新を取り込む():
    for name in STARTS:
        text = (ROOT / f".claude/skills/{name}/SKILL.md").read_text(encoding="utf-8")
        first = text.find("\n## ")
        head = text if name == "review" else text[first:text.find("\n## ", first + 1)]
        assert "git-start.md" in head, name
    rule = (ROOT / ".claude/rules/git-start.md").read_text(encoding="utf-8")
    assert not rule.startswith("---")               # paths を付けない（いつも読み込まれる）
    for word in ("git fetch origin", "git pull --ff-only", "git merge origin/main", "--no-track origin/main"):
        assert word in rule
    assert "git-start.md" in (ROOT / ".claude/HARNESS.md").read_text(encoding="utf-8")


def test_案件リードの記録は作業中の変更に数えない():
    """リードの記録は tick のたびに変わる。数えると 2 回目の tick から取り込みで止まる。"""
    rule = (ROOT / ".claude/rules/git-start.md").read_text(encoding="utf-8")
    lead = (ROOT / ".claude/skills/lead/SKILL.md").read_text(encoding="utf-8")
    for text in (rule, lead):
        assert "docs/00-project/runs/*-lead.yaml" in text and ".claude/state/lead/" in text and "作業中の変更に数えない" in text
        assert "`docs/00-project/runs/`" not in text.split("作業中の変更に数えない")[0].splitlines()[-1], "runs/ を丸ごと除かない"
    assert "git-start.md" in lead
