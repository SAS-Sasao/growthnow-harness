"""push の前に順の検査を回す hook（.claude/hooks/check_push.py。backlog 656）。

順の検査（loop_check）が PR の CI でだけ動くと、送った後に見つかる。テストと実装の順・コミットの分け方・題の形は、送った後では直せない。
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest
from test_loop_check import commit, git, green, inner_red, lock, outer_red, repo  # noqa: F401

ROOT = pathlib.Path(__file__).resolve().parents[2]
HOOK = ROOT / ".claude/hooks/check_push.py"


def project(root: pathlib.Path) -> pathlib.Path:
    """試しの履歴に、案件の道具を置く（追跡しない）。origin/main は枝を切った所。"""
    (root / "tools").mkdir(exist_ok=True)
    for name in ("loop_check.py", "test_lock.py", "id_shapes.py", "source_yaml.py"):
        shutil.copy2(ROOT / "tools" / name, root / "tools" / name)
    git(root, "update-ref", "refs/remotes/origin/main", "main")
    return root


def push(root: pathlib.Path, command: str = "git push origin build/2026-12-25-access") -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(HOOK)], input=json.dumps({"tool_name": "Bash", "tool_input": {"command": command}}),
                          capture_output=True, text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=str(root)), timeout=120)


def mixed(root):
    """テストと実装を 1 つのコミットに混ぜた形（DL3。送った後では直せない）。"""
    outer_red(root)
    inner_red(root)
    lock(root)
    commit(root, "feat: 緑 UT-702", {"src/app/access.py": "def login(who):\n    return False\n",
                                     "tests/unit/access/test_access_more.py": "def test_UT_703_more():\n    pass\n"})


def test_順の誤りがある_push_は止めて_何が起きたかを出す(repo):  # noqa: F811
    project(repo)
    mixed(repo)
    for command in ("git push origin build/2026-12-25-access", "git -C . push -u origin HEAD"):
        p = push(repo, command)
        assert p.returncode == 2 and "DL3" in p.stderr, (command, p.stdout, p.stderr)


def test_順のとおりなら止めない_push_でない命令も止めない(repo):  # noqa: F811
    project(repo)
    outer_red(repo)
    inner_red(repo)
    lock(repo)
    green(repo)
    assert push(repo).returncode == 0
    commit(repo, "feat: 直した", {"src/app/access.py": "def login(who):\n    return True\n"})   # 題の形の誤り
    assert push(repo).returncode == 2
    for command in ("git status", "git log --grep push", "echo git push", "git push --delete origin old"):
        assert push(repo, command).returncode == 0, command


def test_もう送ったコミットの誤りでは止めない(repo):  # noqa: F811
    """送った物は直せないので、後の push まで止め続けない（PR の CI が知らせる）。"""
    project(repo)
    mixed(repo)
    git(repo, "update-ref", "refs/remotes/origin/build/2026-12-25-access", "HEAD")
    assert push(repo).returncode == 0


def test_コミットと_push_を_1_回の命令に並べると止める(repo):  # noqa: F811
    """命令の前に見るので、並べると、今から作るコミットを見ないまま送る。"""
    project(repo)
    outer_red(repo)
    (repo / "src/app/access.py").write_text("x = 1\n", encoding="utf-8")
    p = push(repo, "git add src && git commit -m 'feat: 緑 UT-702' && git push origin HEAD")
    assert p.returncode == 2 and "別の呼び出し" in p.stderr


def test_順の検査の無い場所と_実装もテストも変えていない枝では止めない(repo):  # noqa: F811
    assert push(repo).returncode == 0   # 道具が無い
    project(repo)
    commit(repo, "docs: 説明", {"docs/a.md": "a\n"})
    assert push(repo, "git add docs && git commit -m docs && git push origin HEAD").returncode == 0


@pytest.mark.parametrize("name", [".claude/settings.json"])
def test_設定に_hook_を載せている(name):
    cfg = json.loads((ROOT / name).read_text(encoding="utf-8"))
    commands = [h["command"] for g in cfg["hooks"]["PreToolUse"] if g["matcher"] == "Bash" for h in g["hooks"]]
    assert any("check_push.py" in c for c in commands)
