"""止める役の hook が、時間切れ・例外・読めない出力のときに黙って通さないことを確かめる。

hook が終了コード 0 と 2 以外で終わると、Claude Code は操作をそのまま通す（公式の説明）。落ちた hook は守りが無いのと同じになる。
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

import pytest
import spec_check
from test_spec_check import OK_REQ, R, make

ROOT = pathlib.Path(__file__).resolve().parents[2]
UNSEEN = re.compile(r"no such file|can't open", re.I)   # stderr にあると、終了コード 2 でも「台本が無い」と読まれて通る


@pytest.fixture
def case(tmp_path):
    """hooks の写しと、偽の道具を置く案件。"""
    shutil.copytree(ROOT / ".claude/hooks", tmp_path / ".claude/hooks", ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / "tools").mkdir()
    return tmp_path


def tool(case, name, body):
    (case / "tools" / name).write_text(body, encoding="utf-8")


def shorten(case, script):
    """中の打ち切りを 1 秒にする。"""
    path = case / ".claude/hooks" / script
    text, n = re.subn(r"(?m)^LIMIT = \d+", "LIMIT = 1", path.read_text(encoding="utf-8"))
    assert n == 1, f"{script} に LIMIT が無い"
    path.write_text(text, encoding="utf-8")


def hook(case, script, payload="{}", root=None, **env):
    e = {k: v for k, v in os.environ.items() if k not in ("GROWTHNOW_LOOP", "GROWTHNOW_LEAD", "GROWTHNOW_LEAD_BASE")}
    return subprocess.run([sys.executable, str(case / ".claude/hooks" / script)], input=payload, capture_output=True, text=True,
                          env=e | {"CLAUDE_PROJECT_DIR": str(root or case)} | env, timeout=60)


def assert_unsure(p):
    """タスクの完了を止め、手で打つ命令と、その後の道を伝える。"""
    assert p.returncode == 2, (p.returncode, p.stderr)
    assert "確かめられなかった" in p.stderr
    assert "uv run python tools/spec_check.py --basics" in p.stderr
    assert "もう一度タスクを完了" in p.stderr
    assert not UNSEEN.search(p.stderr), p.stderr


# ---------------------------------------------------------------- H8 タスクの完了
def test_完了の確かめが時間切れなら完了にしない(case):
    tool(case, "spec_check.py", "import time\ntime.sleep(5)\n")
    shorten(case, "task_completed.py")
    assert_unsure(hook(case, "task_completed.py"))


def test_完了の確かめが例外で落ちたら完了にしない(case):
    assert_unsure(hook(case, "task_completed.py", root=case / "missing"))


@pytest.mark.parametrize("body", ["print('x')", "print('{}')", "print('[]')", "print('{\"errors\": 1}')", "raise SystemExit(3)", None])
def test_完了の確かめの出力が読めなければ完了にしない(case, body):
    if body is not None:
        tool(case, "spec_check.py", body)
    assert_unsure(hook(case, "task_completed.py"))


def test_完了の確かめは_エラーが無ければ通し_あれば止める(case):
    tool(case, "spec_check.py", "import sys\nassert '--basics' in sys.argv and '--json' in sys.argv\nprint('{\"errors\": []}')")
    assert hook(case, "task_completed.py").returncode == 0
    tool(case, "spec_check.py", "print('{\"errors\": [{\"code\": \"Y1\", \"where\": \"a.yaml\", \"msg\": \"No such file\"}]}')")
    p = hook(case, "task_completed.py")
    assert p.returncode == 2 and "Y1 a.yaml" in p.stderr and not UNSEEN.search(p.stderr)


def test_中の打ち切りは設定の_timeout_より短い():
    settings = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))["hooks"]
    for event, script in (("TaskCompleted", "task_completed.py"), ("Stop", "stop_check.py")):
        limit = int(re.search(r"(?m)^LIMIT = (\d+)", (ROOT / ".claude/hooks" / script).read_text(encoding="utf-8"))[1])
        assert limit + 10 <= settings[event][0]["hooks"][0]["timeout"], script


# ---------------------------------------------------------------- spec_check --basics（H8 が見る区分だけ）
BROKEN = OK_REQ | {
    R("scope.yaml"): "items: [\n",
    R("requests.yaml"): "items:\n  - {id: RQ-001, source: [RFP-999]}\n  - {id: RQ-001, source: [RFP-001]}\n",
    "docs/02-design/09-common/candidates.yaml": "items: [\n",
    "specs/features/main/a.feature": "Feature: x\n",
}


def test_basics_は_全体の検査と同じ指摘を_4_つの区分だけ出す(tmp_path):
    files = dict(BROKEN)
    files[spec_check.common_scan.CANDIDATES] = files.pop("docs/02-design/09-common/candidates.yaml")
    root = make(tmp_path, files)

    def rows(items):
        return {(i["code"], i["where"], i["msg"]) for i in items}
    full = rows(i for i in spec_check.run(root, None, False).errors if i["code"] in ("Y1", "Y2", "Y3", "G1"))
    assert {c for c, _, _ in full} == {"Y1", "Y2", "Y3", "G1"}
    p = subprocess.run([sys.executable, str(ROOT / "tools/spec_check.py"), "--root", str(root), "--basics", "--json"],
                       capture_output=True, text=True)
    assert p.returncode == 1, p.stderr
    assert rows(json.loads(p.stdout)["errors"]) == full


# ---------------------------------------------------------------- H3・H4・H13 書き込み・Bash・MCP
GUARDS = {
    "guard_write.py": {"tool_name": "Write", "tool_input": {"file_path": "src/a.py", "content": "x"}},
    "guard_bash.py": {"tool_name": "Bash", "tool_input": {"command": "echo x > src/a.py"}},
    "guard_mcp.py": {"tool_name": "mcp__x__send_message"},
}


def denied(p):
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)["hookSpecificOutput"]
    return out["permissionDecision"] == "deny" and "確かめられなかった" in out["permissionDecisionReason"]


@pytest.mark.parametrize("script", GUARDS)
def test_守りの_hook_は_入力が読めなければ止める(case, script):
    assert denied(hook(case, script, "{"))


@pytest.mark.parametrize("script", ["guard_write.py", "guard_bash.py"])
def test_守りの_hook_は_決まりの表が読めなければ止める(case, script):
    (case / ".claude/hooks/policy.json").write_text("{", encoding="utf-8")
    assert denied(hook(case, script, json.dumps(GUARDS[script])))


def test_守りの_hook_は_部品が読み込めなくても止める(case):
    (case / ".claude/hooks/_lead_bash.py").write_text("import nothing_here\n", encoding="utf-8")
    assert denied(hook(case, "guard_bash.py", json.dumps(GUARDS["guard_bash.py"])))


# ---------------------------------------------------------------- H6 セッションの終わり
def blocked(p):
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)
    return out.get("decision") == "block" and "確かめられなかった" in out["reason"]


@pytest.mark.parametrize("body", ["import time\ntime.sleep(5)\n", "raise SystemExit(3)", None])
def test_案件リードの終わりは_記録を確かめられなければ続けさせる(case, body):
    if body is not None:
        tool(case, "lead_authority.py", body)
    if "sleep" in (body or ""):
        shorten(case, "stop_check.py")
    p = hook(case, "stop_check.py", GROWTHNOW_LEAD="1")
    assert blocked(p) and "lead_authority.py verify" in json.loads(p.stdout)["reason"]


def test_ループの終わりは_例外で落ちても続けさせる(case):
    assert blocked(hook(case, "stop_check.py", root=case / "missing", GROWTHNOW_LOOP="1"))


# ---------------------------------------------------------------- 起動口（run.sh）: 台本が動かないとき
STOPPERS = ["guard_write.py", "guard_bash.py", "guard_mcp.py", "task_completed.py", "stop_check.py", "after_bash.py"]


def launch(case, script, payload="{}", **env):
    e = {k: v for k, v in os.environ.items() if k not in ("GROWTHNOW_LOOP", "GROWTHNOW_LEAD", "GROWTHNOW_LEAD_BASE")}
    return subprocess.run([shutil.which("bash"), str(case / ".claude/hooks/run.sh"), script], input=payload, capture_output=True,
                          text=True, env=e | {"CLAUDE_PROJECT_DIR": str(case)} | env, timeout=60)


def assert_not_run(p):
    assert p.returncode == 2, (p.returncode, p.stdout, p.stderr)
    assert "確かめられなかった" in p.stderr and "人を呼ぶ" in p.stderr
    assert not UNSEEN.search(p.stderr), p.stderr


@pytest.mark.parametrize("script", STOPPERS)
@pytest.mark.parametrize("broken", ["<<<<<<< HEAD\n", "raise FileNotFoundError(2, 'No such file or directory')\n", None])
def test_止める役の_hook_は_部品が壊れて動かなければ止める(case, script, broken):
    path = case / ".claude/hooks/_common.py"
    path.unlink() if broken is None else path.write_text(broken, encoding="utf-8")
    assert_not_run(launch(case, script))


@pytest.mark.parametrize("script", STOPPERS)
def test_止める役の_hook_は_Python_が無くても台本が無くても止める(case, script, tmp_path):
    (case / "bin").mkdir()
    (case / "bin/dirname").symlink_to(shutil.which("dirname"))
    assert_not_run(launch(case, script, PATH=str(case / "bin")))
    (case / ".claude/hooks" / script).unlink()
    assert_not_run(launch(case, script))


def test_起動口は_動いた_hook_の答えをそのまま渡す(case):
    assert denied(launch(case, "guard_mcp.py", "{"))
    p = launch(case, "guard_bash.py", json.dumps({"tool_name": "Bash", "tool_input": {"command": "git push --force"}}))
    assert p.returncode == 0 and json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"
    p = launch(case, "guard_bash.py", json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}}))
    assert (p.returncode, p.stdout, p.stderr) == (0, "", "")
    tool(case, "spec_check.py", "print('{\"errors\": [{\"code\": \"Y1\", \"where\": \"a.yaml\", \"msg\": \"x\"}]}')")
    p = launch(case, "task_completed.py")
    assert p.returncode == 2 and "Y1 a.yaml" in p.stderr


def test_知らせる役の_hook_は動かなくても止めない(case):
    (case / ".claude/hooks/_common.py").write_text("<<<<<<< HEAD\n", encoding="utf-8")
    assert launch(case, "prompt_guard.py").returncode not in (0, 2)


def test_案件が変えた_common_が残っても_守りは動く(case):
    """同期は、案件が変えた _common.py を残して、ほかの hook だけを新しくする。この直しで足した部品を _common.py に求めない。"""
    path = case / ".claude/hooks/_common.py"
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"fail_closed|deny_unsure|strict", text)
    for script in ("guard_write.py", "guard_bash.py", "guard_mcp.py"):
        assert denied(launch(case, script, "{"))
