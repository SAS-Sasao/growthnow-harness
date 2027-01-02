"""部品の入口（script/gn/）を中で走らせる道具は、人がいない間、入口を直に打つのと同じ承認の照らしを通る。

道具の一覧は .claude/hooks/_unattended.py の ENTRY_TOOLS の 1 か所。一覧に無い道具が入口を走らせたら、下の試験が赤になる。"""
import ast
import json
import pathlib
import subprocess
import sys

import pytest

import hook_batch as H
from test_stack_guards import BUNDLES, git, project, put

ROOT = pathlib.Path(__file__).resolve().parents[2]
TOOL = "tools/stacks/environment.py"
RUN = "uv run python " + TOOL
STARTS = {"run", "Popen", "call", "check_call", "check_output", "getoutput", "getstatusoutput", "system", "popen", "create_subprocess_exec", "create_subprocess_shell", "startfile"}


def listed() -> dict:
    code = "import json, sys; sys.path.insert(0, sys.argv[1]); import _unattended as U; print(json.dumps(U.ENTRY_TOOLS))"
    return json.loads(subprocess.run([sys.executable, "-c", code, str(ROOT / ".claude/hooks")], capture_output=True, text=True, check=True).stdout)


def carriers(tools: pathlib.Path) -> set[str]:
    """入口を走らせる道具（らしい物も）。次の 2 つがそろうファイル: 名前が書いた字で決まらない物を起こす（["git", …] や sys.executable は数えない）、
    定義を読む（tools/stacks/ の中か、stacks を読み込むか、入口の置き場を書く）。入口を走らせる道具を読み込んで使うファイルも数える。"""
    found, uses = set(), {}
    for p in sorted(tools.rglob("*.py")):
        rel, text = p.relative_to(tools.parent).as_posix(), p.read_text(encoding="utf-8")
        tree = ast.parse(text)
        names = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                names |= {a.name for a in n.names}
            elif isinstance(n, ast.ImportFrom):
                names |= {f"{n.module or ''}.{a.name}".strip(".") for a in n.names} | {n.module or ""}
        uses[rel] = {x.rpartition(".")[2] for x in names}
        reads = rel.startswith("tools/stacks/") or any(x.split(".")[0] == "stacks" for x in names) or "script/gn" in text

        def fixed(a) -> bool:
            if isinstance(a, (ast.List, ast.Tuple)) and a.elts:
                a = a.elts[0]
            while isinstance(a, ast.BinOp):                       # ["git", "-C", x] + more
                a = a.left
                if isinstance(a, (ast.List, ast.Tuple)) and a.elts:
                    a = a.elts[0]
            return isinstance(a, ast.Constant) or isinstance(a, ast.Attribute) and a.attr == "executable"

        for n in ast.walk(tree):
            if reads and isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and getattr(n.func.value, "id", "") in ("subprocess", "os", "asyncio", "pty") \
                    and (n.func.attr in STARTS or n.func.attr.startswith(("exec", "spawn", "posix_spawn"))):
                first = n.args[0] if n.args else next((k.value for k in n.keywords if k.arg == "args"), None)
                if first is None or not fixed(first):
                    found.add(rel)
    while more := {rel for rel, names in uses.items() if rel not in found and names & {pathlib.PurePosixPath(f).stem for f in found}}:
        found |= more
    return found


@pytest.mark.listing
def test_入口を走らせる道具は_全部が一覧にある():
    assert carriers(ROOT / "tools") <= set(listed()), "入口を走らせる道具を、.claude/hooks/_unattended.py の ENTRY_TOOLS に足す（入口を走らせない副命令だけを値に書く）"


@pytest.mark.parametrize("name,text,runs", [
    ("tools/stacks/new.py", "import subprocess\ndef go(root, c): subprocess.run([str(root / c['entry']['test'])])\n", True),
    ("tools/stacks/new.py", "import subprocess\ndef go(cmd): subprocess.Popen(args=cmd)\n", True),
    ("tools/stacks/new.py", "import os\ndef go(cmd): os.execv(cmd, [cmd])\n", True),
    ("tools/red.py", "import subprocess\nfrom stacks import guards\ndef go(g): subprocess.run(g.suites()[0][1])\n", True),
    ("tools/stacks/new.py", "import subprocess, sys\nsubprocess.run(['git', 'x'] + [])\nsubprocess.run([sys.executable, 'x'])\n", False),
    ("tools/other.py", "import subprocess\ndef go(cmd): subprocess.run(cmd)\n", False)])
def test_一覧に無い道具を見つける(tmp_path, name, text, runs):
    put(tmp_path, {name: text, "tools/uses.py": f"from stacks import {pathlib.PurePosixPath(name).stem}\n"})
    assert carriers(tmp_path / "tools") == ({name, "tools/uses.py"} if runs else set())


@pytest.fixture(scope="module", params=["道具が無い木", "道具がある木"])
def case(request, tmp_path_factory):
    root = project(tmp_path_factory.mktemp("entry") / "case", "go")
    if request.param == "道具がある木":
        put(root, {TOOL: "x = 1\n"})
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "x")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    return root


RUNS = [f"{RUN} prepare", f"{RUN} reset", f"{RUN} --component api prepare", f"{RUN} prepare --component api", f"{RUN} --component=api reset", f"{RUN} --root . prepare", f"python {TOOL} reset", f"uv run {TOOL} reset",
        f"{TOOL} prepare", f"timeout 60 {RUN} prepare", f"bash -c '{RUN} reset'", f"{RUN} check && {RUN} reset", f"x=$({RUN} reset)", f"for c in check reset; do {RUN} $c; done", f"C=reset; {RUN} $C",
        "cd tools/stacks && uv run python environment.py reset", "cd tools && uv run python stacks/environment.py prepare", f"{RUN} --component check reset", f"{RUN} --quiet reset", f"{RUN} new-command", f"echo reset | xargs {TOOL}", RUN]
READS = [f"{RUN} check", f"{RUN} --component api check", f"{RUN} check --component prepare", f"{RUN} down", f"{RUN} --help", f"cat {TOOL}", f"grep -n prepare {TOOL}", f"git log -- {TOOL}", "uv run python tools/stacks/stack.py check"]


@pytest.mark.parametrize("mode", ["GROWTHNOW_LOOP", "GROWTHNOW_LEAD"])
def test_承認の前の入口は_道具を通しても走らせない(case, mode):
    entry = case / "script/gn/api/test"
    was = entry.read_bytes()
    ask = lambda cmd: H.bash(case, "implementer", cmd, mode)  # noqa: E731
    before = {c: ask(c) for c in RUNS + READS}
    for c in RUNS[:10]:
        assert before[c] is None, (c, before[c])                 # main に入った入口なら走らせてよい
    try:
        entry.write_bytes(was + b"# x\n")
        for c in RUNS:
            why = ask(c)
            assert why and not why.startswith("落ちた") and (before[c] or "script/gn/api/test" in why), (c, why)
        assert {c: ask(c) for c in READS} == {c: None for c in READS}
    finally:
        entry.write_bytes(was)


@pytest.mark.parametrize("command", ["write", "check", "check --base origin/main", "size", "book"])
def test_プログラム一覧の道具も_承認の前の読み手を走らせない(case, command):
    """どの副命令も、案件が書いた読み手（entry.programs）を走らせる。"""
    cmd, entry = f"uv run python tools/program_list.py {command}", case / "script/gn/api/test"
    was = entry.read_bytes()
    assert H.bash(case, "implementer", cmd, "GROWTHNOW_LOOP") is None
    try:
        entry.write_bytes(was + b"# x\n")
        assert "script/gn/api/test" in (H.bash(case, "implementer", cmd, "GROWTHNOW_LOOP") or "")
    finally:
        entry.write_bytes(was)


def test_人がいる時は止めない(case):
    put(case, {"script/gn/api/more": "x"})
    try:
        assert H.bash(case, "implementer", f"{RUN} prepare") is None
    finally:
        (case / "script/gn/api/more").unlink()


@pytest.mark.parametrize("where", ["src/x", "--root=src/x", "$X", "/opt/x", ".."])
def test_ほかの場所の定義で走らせない(case, where):
    """--root の先に置いた定義と入口は、main の記録と比べられない。"""
    given = where if where.startswith("--") else f"--root {where}"
    for cmd in (f"{RUN} {given} prepare", f"{RUN} prepare {given.replace('--root', '--roo')}"):
        assert H.bash(case, "implementer", cmd, "GROWTHNOW_LOOP"), cmd


@pytest.mark.parametrize("definition", [None, BUNDLES], ids=["定義なし", "同梱だけ"])
def test_自分の入口を持たない案件では止めない(tmp_path, definition):
    git(tmp_path, "init", "-q", "-b", "main")
    put(tmp_path, {"src/app/a.py": "x"})
    if definition:
        from test_stack_guards import define
        define(tmp_path, definition)
    assert H.bash(tmp_path, "implementer", f"{RUN} prepare", "GROWTHNOW_LOOP") is None


def test_使えない定義では走らせない(tmp_path):
    root = project(tmp_path, "go")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    put(root, {"docs/02-design/00-architecture/build-definition.json": "{"})
    assert "定義が使えない" in H.bash(root, "implementer", f"{RUN} prepare", "GROWTHNOW_LOOP")
