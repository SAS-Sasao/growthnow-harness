"""同期の途中の形: 案件が変えた tools/test_lock.py は前の版のまま残り、hooks とほかの道具だけが新しくなる（同期は、案件が変えたファイルを上書きしない）。
そのとき、作り方の定義の無い案件で、全部の担当の読む・書く命令が、そろった版と同じ答えになるかを見る。

前の版の物は fixtures/test_lock/ にある。0.11.1.txt は 0.7.34〜0.11.1 のどの版とも同じ中身（0.10.0・0.11.0 も）、0.11.2-dev.txt はその後、作り方の定義を読む前の物。"""
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
PAYLOAD = ROOT / "payload"
OLD = sorted((pathlib.Path(__file__).parent / "fixtures/test_lock").glob("*.txt"))
ASK = """
import json, pathlib, sys
sys.path.insert(0, sys.argv[3])
import hook_batch as H
hooks, root = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
agents = ["", "loop-main", *json.loads((hooks / "policy.json").read_text(encoding="utf-8"))["agents"]]
paths = ["src/app/a.py", "src/web/a.test.ts", "tests/unit/o/test_a.py", "tests/unit/internal/test_i.py", "tests/conftest.py", "pyproject.toml", "docs/02-design/a.yaml", "specs/unit/a.yaml", "script/gn/api/test"]
ways = ["echo x > {p}", "rm {p}", "mv {p} .claude/state/tmp/a", "cat {p}", "cd src && echo x > a.py"]
out = {}
for mode in ("", "GROWTHNOW_LOOP", "GROWTHNOW_LEAD"):
    for a in agents:
        for c in ("ls", "git status", "uv run pytest -q tests/unit", "script/gn/api/test a", "mv docs .claude/state/tmp/a", *dict.fromkeys(w.format(p=p) for p in paths for w in ways)):
            out[f"{mode}|{a}|{c}"] = H.bash(root, a, c, mode, hooks)
        for p in paths:
            out[f"{mode}|{a}|Write {p}"] = H.write(root, a, p, mode, hooks)
print(json.dumps(out, ensure_ascii=False))
"""


def project(at: pathlib.Path, old: pathlib.Path | None) -> pathlib.Path:
    for d in (".claude/hooks", "tools", "templates/standards"):
        shutil.copytree(PAYLOAD / d, at / d, ignore=shutil.ignore_patterns("__pycache__"))
    if old:
        shutil.copy(old, at / "tools/test_lock.py")
    for p in ("src/app/a.py", "src/web/a.test.ts", "tests/unit/o/test_a.py", "tests/unit/internal/test_i.py", "docs/02-design/a.yaml", "script/gn/api/test"):
        (at / p).parent.mkdir(parents=True, exist_ok=True)
        (at / p).write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", "-b", "main", str(at)], check=True)
    return at


def answers(at: pathlib.Path) -> dict:
    p = subprocess.run([sys.executable, "-c", ASK, str(at / ".claude/hooks"), str(at), str(PAYLOAD / "tests/tools")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[-2000:]
    return json.loads(p.stdout)


@pytest.fixture(scope="module")
def new(tmp_path_factory):
    return answers(project(tmp_path_factory.mktemp("new") / "case", None))


@pytest.mark.parametrize("old", OLD, ids=lambda p: p.stem)
def test_前の版のtest_lockが残っても_hooksの答えは変わらない(old, new, tmp_path):
    got = answers(project(tmp_path / "case", old))
    assert len(got) > 2000 and {k: (new[k], v) for k, v in got.items() if new[k] != v} == {}
    assert [v for v in got.values() if v and ("落ちた" in v or "Error" in v)] == []


@pytest.mark.parametrize("old", OLD, ids=lambda p: p.stem)
def test_前の版のtest_lockが残っても_順と終わりの確かめは動く(old, tmp_path):
    at = project(tmp_path / "case", old)
    who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(["git", "-C", str(at), *who, "commit", "-q", "--allow-empty", "-m", "docs: x"], check=True)
    p = subprocess.run([sys.executable, "tools/loop_check.py", "--base", "main"], cwd=at, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    (at / "tools/spec_check.py").write_text("", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "GROWTHNOW_LEAD"} | {"GROWTHNOW_LOOP": "1", "CLAUDE_PROJECT_DIR": str(at)}
    p = subprocess.run([sys.executable, ".claude/hooks/stop_check.py"], cwd=at, input="{}", capture_output=True, text=True, env=env)
    assert "AttributeError" not in p.stdout and "作り方の定義" not in p.stdout, p.stdout


def test_画面の試験の見分けは_前の版のtest_lockでも同じ(tmp_path):
    """hooks が前の版のために持つ見分けが、今の test_lock.py の決めとずれない。"""
    names = [f"src/web/{d}{n}" for d in ("", "a/", "dist/", "a/dist/", "coverage/", "node_modules/x/", "a/node_modules/", "__tests__/", "a/__tests__/b/") for n in ("a.ts", "a.test.ts", "a.spec.tsx", "a.test.mjs", "a.snap", "a.css")]
    names += ["src/app/a.test.ts", "src/web", "tests/unit/a.test.ts"]
    for n in names:
        if n != "src/web":
            (tmp_path / n).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / n).write_text("x", encoding="utf-8")
    ask = """
import json, pathlib, sys
sys.path[:0] = [sys.argv[1], sys.argv[2]]
import _web_tests as W, test_lock as T
at, names = pathlib.Path(sys.argv[3]), json.loads(sys.argv[4])
real = [[T.is_web_test(n) for n in names], T.web_tests(at)]
W.test_locks = lambda: object()
print(json.dumps([real, [[W.is_web_test(n) for n in names], W.web_tests(at)]]))
"""
    p = subprocess.run([sys.executable, "-c", ask, str(PAYLOAD / ".claude/hooks"), str(PAYLOAD / "tools"), str(tmp_path), json.dumps(names)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[-800:]
    real, spare = json.loads(p.stdout)
    assert real == spare and len(real[1]) > 20


@pytest.mark.parametrize("old", OLD, ids=lambda p: p.stem)
def test_作り方の定義のある案件で_test_lockが前の版なら書かせない(old, tmp_path):
    """前の版は定義の試験を確定しない。黙って動くと、守られない試験が残る。"""
    import yaml
    at = project(tmp_path / "case", None)
    d = at / "docs/02-design/00-architecture/build-definition.yaml"
    d.parent.mkdir(parents=True, exist_ok=True)
    d.write_text(yaml.safe_dump({"schema": 1, "components": [{"id": n, "bundle": n, "stack": ["TS-01"]} for n in ("python-api", "react-web")]}), encoding="utf-8")
    p = subprocess.run([sys.executable, str(at / "tools/stacks/stack.py"), "--root", str(at), "compile"], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    ask = ("import pathlib, sys; sys.path.insert(0, sys.argv[2]); import hook_batch as H; at = pathlib.Path(sys.argv[1]); h = at / '.claude/hooks';"
           "print(H.write(at, 'implementer', 'src/app/a.py', '', h), H.bash(at, 'implementer', 'echo x > src/app/a.py', '', h), sep='\\n')")
    run = lambda: subprocess.run([sys.executable, "-c", ask, str(at), str(PAYLOAD / "tests/tools")], capture_output=True, text=True).stdout.splitlines()  # noqa: E731
    assert run() == ["None", "None"]
    shutil.copy(old, at / "tools/test_lock.py")
    assert ["前の版" in x for x in run()] == [True, True]
