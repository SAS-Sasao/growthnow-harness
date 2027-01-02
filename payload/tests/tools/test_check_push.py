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
    shutil.copytree(ROOT / "tools", root / "tools", dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))   # 案件は道具を全部持つ
    git(root, "update-ref", "refs/remotes/origin/main", "main")
    return root


def push(root: pathlib.Path, command: str = "git push origin build/2026-12-25-access", cwd: pathlib.Path | None = None) -> subprocess.CompletedProcess:
    said = {"tool_name": "Bash", "tool_input": {"command": command}, **({"cwd": str(cwd)} if cwd else {})}
    return subprocess.run([sys.executable, str(HOOK)], input=json.dumps(said),
                          capture_output=True, text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=str(root)), timeout=120)


def beside(root: pathlib.Path, tmp: pathlib.Path) -> pathlib.Path:
    """main から切った、誤りの無い枝を持つ別の作業場所。"""
    other = tmp / "beside"
    git(root, "worktree", "add", "-q", "-b", "clean", str(other), "main")
    shutil.copytree(root / "tools", other / "tools", dirs_exist_ok=True)
    return other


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


def test_cd_と入力の場所を追って_送る作業場所の枝を見る(repo, tmp_path):  # noqa: F811
    project(repo)
    mixed(repo)
    other = beside(repo, tmp_path)
    for command, cwd in ((f"cd {other} && git push origin HEAD", None), ("git push origin HEAD", other), (f"git -C {other} push", None)):
        p = push(repo, command, cwd)
        assert p.returncode == 0, (command, cwd, p.stderr)
    for command, cwd in ((f"cd {repo} && git push origin HEAD", other), ("git push origin HEAD", repo)):
        assert push(other, command, cwd).returncode == 2, (command, cwd)


def test_誤りのある枝に居ても_別の枝_タグ_消すだけの_push_は止めない(repo, tmp_path):  # noqa: F811
    project(repo)
    mixed(repo)
    git(repo, "branch", "tidy", "main")
    git(repo, "tag", "v1", "main")
    for command in ("git push origin tidy", "git push origin v1", "git push origin :old", "git push --tags origin", "git push origin main:copy"):
        p = push(repo, command)
        assert p.returncode == 0, (command, p.stderr)
    assert push(repo, "git push origin tidy build/2026-12-25-access").returncode == 2


def test_前置きや_bash_c_の中の_push_も読む(repo):  # noqa: F811
    project(repo)
    mixed(repo)
    forms = ["if true; then git push; fi", "for i in 1; do git push; done", "env X=1 git push", "command git push", "time git push",
             "timeout 60 git push", "sudo git push", "nohup git push", "/usr/bin/git push", "bash -c 'git push'", "! git push",
             "{ git push; }", "echo `git push`"]
    passed = [c for c in forms if push(repo, c).returncode != 2]
    assert passed == []


def test_場所や枝が見分けられないときは_止めずに知らせる(repo):  # noqa: F811
    project(repo)
    mixed(repo)
    for command in ('cd "$WORK" && git push', 'git push origin "$BRANCH"', "git push --all origin"):
        p = push(repo, command)
        assert p.returncode == 0 and "見分けられない" in p.stderr, (command, p.returncode, p.stderr)


def test_文書だけのコミットと_push_を並べた形は_前に送った実装があっても止めない(repo):  # noqa: F811
    project(repo)
    outer_red(repo)
    inner_red(repo)
    lock(repo)
    green(repo)
    git(repo, "update-ref", "refs/remotes/origin/build/2026-12-25-access", "HEAD")
    (repo / "docs").mkdir(exist_ok=True)
    (repo / "docs/a.md").write_text("a\n", encoding="utf-8")
    p = push(repo, "git add docs && git commit -m docs && git push origin HEAD")
    assert p.returncode == 0, p.stderr


@pytest.mark.listing
def test_設定に_hook_を載せている():
    cfg = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))
    commands = [h["command"] for g in cfg["hooks"]["PreToolUse"] if g["matcher"] == "Bash" for h in g["hooks"]]
    assert any("check_push.py" in c for c in commands)


def test_今の枝を聞く書き方は_HEAD_と読み_ほかの読めない形は知らせて通す(repo, tmp_path):  # noqa: F811
    """送る枝を $(git branch --show-current) で書くのは、よくある形。知らせて通すと、送る前に止める意味が無い。"""
    project(repo)
    mixed(repo)
    forms = ["git push origin $(git branch --show-current)", 'git push origin "$(git branch --show-current)"',
             'git push -u origin "$(git rev-parse --abbrev-ref HEAD)"', "git push origin $(git symbolic-ref --short HEAD)",
             "git push origin HEAD:$(git branch --show-current)", "git push origin $( git branch --show-current ):refs/heads/x",
             'git push origin "`git branch --show-current`"']
    assert [c for c in forms if push(repo, c).returncode != 2] == []
    other = beside(repo, tmp_path)
    # 聞く場所と送る場所が違う（git -C）・別の中身を聞く形は、枝が分からないので通す
    for command in (f"git -C {other} push origin $(git branch --show-current)", "git push origin $(git describe --tags)",
                    'git push origin "$(git branch --show-current | tr a b)"'):
        p = push(repo, command)
        assert p.returncode == 0 and "見分けられない" in p.stderr, (command, p.returncode, p.stderr)


def test_日本語の名前だけを変えた枝でも_順の誤りを止める(repo):  # noqa: F811
    project(repo)
    shutil.copytree(ROOT / "templates", repo / "templates")      # 実装だけを変えた枝では、機能要件の範囲も読む
    commit(repo, "feat: 直した", {"src/受注.py": "X = 1\n"})
    p = push(repo)
    assert p.returncode == 2 and "DL2" in p.stderr, p.stderr
