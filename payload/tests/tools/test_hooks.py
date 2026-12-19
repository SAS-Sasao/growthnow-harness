"""hooks が、担当ごとの書き込みの範囲と守るパスを止めることを確かめる（入力の JSON は公式ドキュメントの形）。"""
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
HOOKS = ROOT / ".claude/hooks"


def run(script, payload, env=None):
    import os
    e = dict(os.environ, CLAUDE_PROJECT_DIR=str(ROOT))
    e.pop("GROWTHNOW_LOOP", None)
    e.update(env or {})
    p = subprocess.run([sys.executable, str(HOOKS / script)], input=json.dumps(payload), capture_output=True, text=True, env=e)
    return json.loads(p.stdout) if p.stdout.strip() else {}


def write(agent, path, env=None):
    out = run("guard_write.py", {"hook_event_name": "PreToolUse", "tool_name": "Write", "agent_type": agent,
                                 "tool_input": {"file_path": str(ROOT / path), "content": "x"}}, env)
    return (out.get("hookSpecificOutput") or {}).get("permissionDecision", "allow")


def bash(agent, cmd):
    out = run("guard_bash.py", {"hook_event_name": "PreToolUse", "tool_name": "Bash", "agent_type": agent,
                                "tool_input": {"command": cmd}})
    return (out.get("hookSpecificOutput") or {}).get("permissionDecision", "allow")


def test_担当は書いてよい場所だけ書ける():
    assert write("req-elicitor", "docs/01-requirements/rfp-items.yaml") == "allow"
    assert write("req-elicitor", "specs/features/sales/a.feature") == "deny"
    assert write("spec-writer", "specs/features/sales/a.feature") == "allow"
    assert write("req-reviewer", "docs/01-requirements/x.yaml") == "deny"


def test_実装は仕様とテストを書き換えられない():
    assert write("implementer", "src/growthnow_trial/order.py") == "allow"
    assert write("implementer", "specs/design/sales/rules/rl-01.yaml") == "deny"
    assert write("implementer", "tests/unit/test_x.py") == "deny"
    assert write("implementer", "tests/unit/internal/test_y.py") == "allow"


def test_生成物は誰も書けない():
    assert write("", "db/schema.sql") == "deny"
    assert write("data-architect", "db/migrations/0001.sql") == "deny"


def test_人のセッションは絞らないがループのオーケストレーターは書けない():
    assert write("", "src/growthnow_trial/order.py") == "allow"
    assert write("", "src/growthnow_trial/order.py", {"GROWTHNOW_LOOP": "1"}) == "deny"
    assert write("", ".claude/state/note.md", {"GROWTHNOW_LOOP": "1"}) == "allow"


def test_確定したテストは_test_writer_も書けない(tmp_path):
    lock = ROOT / ".claude/state/tests-locked"
    lock.parent.mkdir(parents=True, exist_ok=True)
    existed = lock.exists()
    lock.touch()
    try:
        assert write("test-writer", "tests/unit/test_x.py") == "deny"
    finally:
        if not existed:
            lock.unlink()
    assert write("test-writer", "tests/unit/test_x.py") == "allow"


def test_Bash_の守り():
    assert bash("", "git push --force origin main") == "deny"
    assert bash("", "git tag req/v1") == "deny"
    assert bash("", "cat .env") == "deny"
    assert bash("implementer", "sed -i 's/a/b/' specs/features/sales/a.feature") == "deny"
    assert bash("implementer", "echo x > tests/unit/test_x.py") == "deny"
    assert bash("implementer", "uv run pytest -q tests/unit 2>&1 | tail -5") == "allow"
    assert bash("spec-writer", "uv run python tools/spec_check.py > /tmp/r.txt") == "allow"
    assert bash("", "echo x > db/schema.sql") == "deny"


def test_伏せ字():
    out = run("mask_mcp.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__slack__read",
                              "tool_response": {"messages": [{"text": "連絡は a.b@example.com か 03-1234-5678 へ"}]}})
    masked = out["hookSpecificOutput"]["updatedToolOutput"]["messages"][0]["text"]
    assert "[メール]" in masked and "[電話]" in masked and "example.com" not in masked
