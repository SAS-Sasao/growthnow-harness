"""実行の後の守り（payload/.claude/hooks/after_bash.py）が、本物の同期を止めず、同期に混ぜた書き換えは見つけることを確かめる。"""
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

import sync_projects
from test_new_and_sync import create, git, git_identity, write  # noqa: F401

ROOT = pathlib.Path(__file__).resolve().parents[2]
TEST = "tests/unit/test_a.py"
MANIFEST = """version: 0.1.0
topic: test-project
payloads:
  app:
    dir: payload
    sync: [.claude/hooks/**, .claude/settings.json, tools/**, tests/conftest.py, .github/workflows/**, templates/**]
    template: [CLAUDE.md]
"""


def keep(h):
    """汎用版も Git のリポジトリ。同期の記録には、その commit が入る。"""
    git(h, "init", "-q") if not (h / ".git").exists() else None
    git(h, "add", "-A")
    git(h, "commit", "-qm", "version")


@pytest.fixture
def made(tmp_path):
    """本物の hooks と道具を配った案件。試験を 1 つ確定してある。"""
    h = tmp_path / "harness"
    write(h, "harness.yaml", MANIFEST)
    write(h, "payload/CLAUDE.md", "# {{PROJECT_NAME}}\n")
    write(h, "payload/tests/conftest.py", "# v1\n")
    write(h, "payload/.github/workflows/ci.yml", "# v1\n")
    write(h, "payload/tools/old.py", "old = 1\n")
    skip = shutil.ignore_patterns("__pycache__")
    shutil.copytree(ROOT / "payload/.claude/hooks", h / "payload/.claude/hooks", ignore=skip)
    shutil.copy(ROOT / "payload/.claude/settings.json", h / "payload/.claude/settings.json")
    rights = "payload/templates/standards/lead-authority.yaml"
    write(h, rights, (ROOT / rights).read_text(encoding="utf-8"))
    for path in (ROOT / "payload/tools").glob("*.py"):
        shutil.copy(path, h / "payload/tools" / path.name)
    shutil.copytree(ROOT / "payload/tools/stacks", h / "payload/tools/stacks", ignore=skip)
    keep(h)
    p = create(h, tmp_path)
    write(p, ".gitignore", ".claude/state/\n__pycache__/\n")
    write(p, TEST, "def test_UT_001_x():\n    pass\n")
    subprocess.run([sys.executable, "tools/test_lock.py", "lock", "--feature", "a"], cwd=p, check=True, capture_output=True)
    git(p, "add", "-A")
    git(p, "commit", "-qm", "lock")
    return h, p


def hook(p, event):
    """案件の settings.json に書いてある文のまま起こす。止めた理由（無ければ空）を返す。"""
    groups = json.loads((p / ".claude/settings.json").read_text(encoding="utf-8"))["hooks"][event]
    cmd = next(h["command"] for g in groups for h in g["hooks"] if "after_bash" in h["command"])
    inp = {"hook_event_name": event, "tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": str(p), "agent_type": "implementer", "agent_id": "i"}
    env = {k: v for k, v in os.environ.items() if not k.startswith("GROWTHNOW_")} | {"CLAUDE_PROJECT_DIR": str(p)}
    r = subprocess.run(["bash", "-c", cmd], cwd=p, input=json.dumps(inp), capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    return out.get("reason") or out.get("hookSpecificOutput", {}).get("permissionDecisionReason") or ""


def release(h):
    """汎用版の次の版: 直した hook・設定・道具・試験の土台・流れ、足した道具、消した道具。"""
    for rel in (".claude/hooks/guard_mcp.py", ".claude/hooks/after_bash.py", "tools/after_guard.py", "tests/conftest.py", ".github/workflows/ci.yml"):
        path = h / "payload" / rel
        path.write_text(path.read_text(encoding="utf-8") + "# v2\n", encoding="utf-8")
    doc = json.loads((h / "payload/.claude/settings.json").read_text(encoding="utf-8"))
    write(h, "payload/.claude/settings.json", json.dumps(doc | {"cleanupPeriodDays": 99}))
    write(h, "payload/tools/added.py", "new = 1\n")
    (h / "payload/tools/old.py").unlink()
    write(h, "harness.yaml", MANIFEST.replace("0.1.0", "0.2.0"))
    keep(h)


@pytest.mark.parametrize("committed", [True, False])
def test_同期で変わった守りの設定は止めない(made, committed):
    h, p = made
    assert hook(p, "PreToolUse") == ""
    release(h)
    if committed:
        assert sync_projects.main(["--harness", str(h), "--path", str(p), "--no-pr"]) == 0
    else:
        sync_projects.apply_keeping_locks(sync_projects.compute(h, p), p)
    assert not (p / "tools/old.py").exists() and (p / "tools/added.py").exists()
    assert hook(p, "PostToolUse") == "" and hook(p, "PreToolUse") == ""
    git(p, "checkout", "-q", "main") if committed else None
    assert hook(p, "PostToolUse") == "" and hook(p, "PreToolUse") == ""


@pytest.mark.parametrize("rel", [TEST, "tools/stacks/guards.py", ".claude/hooks/guard_bash.py"])
def test_同期と同じ命令に混ぜた書き換えは見つける(made, rel):
    h, p = made
    assert hook(p, "PreToolUse") == ""
    release(h)
    assert sync_projects.main(["--harness", str(h), "--path", str(p), "--no-pr"]) == 0
    with open(p / rel, "a", encoding="utf-8") as f:
        f.write("# x\n")
    said = hook(p, "PostToolUse")
    assert rel in said and "guard_mcp.py" not in said and "ci.yml" not in said


@pytest.mark.parametrize("old", sorted((pathlib.Path(__file__).parent / "fixtures/test_lock").glob("*.txt")), ids=lambda p: p.stem)
def test_案件が変えた前の版の確定の道具が残っても_動いて見つける(made, old):
    """同期は、案件が変えた tools/test_lock.py を前の版のまま残す。新しい名前を求めると、全部の命令が止まる。"""
    h, p = made
    shutil.copy(old, p / "tools/test_lock.py")
    git(p, "commit", "-qam", "old")
    assert hook(p, "PreToolUse") == "" and hook(p, "PostToolUse") == ""
    write(p, TEST, "x\n")
    assert TEST in hook(p, "PostToolUse") and hook(p, "PreToolUse") == ""


def test_配った版の道具で_写しが作られ_次の回からそちらが動く(made):
    """写す物の一覧は持たない（tools/ の .py と stacks/・hooks を全部写す）。部品が増えても、写し忘れで止まらない。"""
    h, p = made
    assert hook(p, "PreToolUse") == ""
    write(h, "payload/tools/newpart.py", "x = 1\n")
    path = h / "payload/tools/after_guard.py"
    path.write_text(path.read_text(encoding="utf-8").replace("import test_lock as TL", "import newpart  # noqa\nimport test_lock as TL", 1), encoding="utf-8")
    release(h)
    assert sync_projects.main(["--harness", str(h), "--path", str(p), "--no-pr"]) == 0
    assert hook(p, "PreToolUse") == "" and "import newpart" in (p / ".git/growthnow-after/code/tools/after_guard.py").read_text(encoding="utf-8")
    write(p, TEST, "x\n")
    assert TEST in hook(p, "PostToolUse")
