"""部品の入口（script/gn/）を起こすのは tools/stacks/launch.py だけで、人がいない間は、起こす直前にそこで承認の照らしを通す。

前の半分は、起こす所がほかに無い事（ファイルを読んで見る）。次は、どこから呼んでも launch で止まる事（本当に打つ）。
後の半分は、hook の早めの止め（コマンドの文を見て、打つ前に分かる知らせを出す。見逃しても launch で止まる）。"""
import ast
import contextlib
import importlib
import json
import os
import pathlib
import shlex
import shutil
import subprocess
import sys
import types

import pytest

import hook_batch as H
from test_stack_guards import BUNDLES, git, project, put

ROOT = pathlib.Path(__file__).resolve().parents[2]
TOOL = "tools/stacks/environment.py"
RUN = "uv run python " + TOOL
STARTS = {"run", "Popen", "call", "check_call", "check_output", "getoutput", "getstatusoutput", "system", "popen", "create_subprocess_exec", "create_subprocess_shell", "startfile"}


SHELLS = {"bash", "sh", "zsh", "dash", "env", "timeout", "nohup", "nice", "setsid", "xargs", "stdbuf", "sudo", "time"}      # 後ろの語を起こす名前


def starters(base: pathlib.Path) -> set[str]:
    """部品の入口を自分で起こすファイル（らしい物も）。Python は、定義か入口の置き場を知っていて、書いた字で決まらない物を起こす物。シェルの台本は、入口の置き場を書いた物。"""
    found = set()
    for p in sorted([*(base / "tools").rglob("*"), *(base / ".claude/hooks").rglob("*")]):
        if p.suffix not in (".py", ".sh"):
            continue
        rel, text = p.relative_to(base).as_posix(), p.read_text(encoding="utf-8")
        if p.suffix == ".sh":
            found |= {rel} if "script/gn" in text else set()
            continue
        tree, modules, names, knows = ast.parse(text), {}, {}, rel.startswith("tools/stacks/") or "script/gn" in text
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                modules |= {a.asname or a.name: a.name for a in n.names}
                knows |= any(a.name.split(".")[0] == "stacks" for a in n.names)
            elif isinstance(n, ast.ImportFrom):
                names |= {a.asname or a.name: (n.module, a.name) for a in n.names}
                knows |= (n.module or "").split(".")[0] in ("stacks", "_definition")

        def called(f) -> str | None:
            """プロセスを起こす関数なら、その名前。"""
            if isinstance(f, ast.Attribute):
                of, name = modules.get(getattr(f.value, "id", "")), f.attr
            else:
                of, name = names.get(getattr(f, "id", ""), (None, ""))
            return name if of in ("subprocess", "os", "asyncio", "pty", "runpy") and (name in STARTS or name.startswith(("exec", "spawn", "posix_spawn", "run_"))) else None

        def fixed(a) -> bool:
            """起こす物が、書いた字（git など）か、この Python で決まるか。"""
            while isinstance(a, ast.BinOp):                       # ["git", "-C", x] + more
                a = a.left
            if not isinstance(a, (ast.List, ast.Tuple)):
                return isinstance(a, ast.Constant) and "script/gn" not in str(a.value)
            head, rest = (a.elts[0], a.elts[1:]) if a.elts else (None, [])
            if any("script/gn" in ast.dump(x) for x in a.elts):
                return False
            if isinstance(head, ast.Constant):
                return str(head.value).rpartition("/")[2] not in SHELLS or all(isinstance(x, ast.Constant) for x in rest)
            return isinstance(head, ast.Attribute) and head.attr == "executable"

        for n in ast.walk(tree):
            if knows and isinstance(n, ast.Call) and called(n.func):
                first = n.args[0] if n.args else next((k.value for k in n.keywords if k.arg == "args"), None)
                if first is None or not fixed(first):
                    found.add(rel)
    return found


@pytest.mark.listing
def test_入口を起こすのは_launchだけ():
    assert starters(ROOT) == {"tools/stacks/launch.py"}, "入口は、tools/stacks/launch.py の run か start で起こす（渡す環境変数・止め方・承認の照らしが、そこに 1 つだけある）"


@pytest.mark.parametrize("name,text,starts", [
    ("tools/stacks/new.py", "import subprocess\ndef go(root, c): subprocess.run([str(root / c['entry']['test'])])\n", True),
    ("tools/stacks/new.py", "import subprocess\ndef go(cmd): subprocess.Popen(args=cmd)\n", True),
    ("tools/stacks/new.py", "import os\ndef go(cmd): os.execv(cmd, [cmd])\n", True),
    ("tools/stacks/new.py", "from subprocess import run as r\ndef go(cmd): r(cmd)\n", True),
    ("tools/stacks/new.py", "import subprocess as sp\ndef go(cmd): sp.run(cmd)\n", True),
    ("tools/stacks/new.py", "import subprocess\ndef go(cmd): subprocess.run(['bash', cmd])\n", True),
    ("tools/stacks/new.py", "import subprocess\ndef go(cmd): subprocess.run(['timeout', '5', cmd])\n", True),
    ("tools/stacks/new.py", "import runpy\ndef go(path): runpy.run_path(path)\n", True),
    ("tools/new.py", "import subprocess\nsubprocess.run(['script/gn/api/test'])\n", True),
    ("tools/new.py", "import subprocess\nsubprocess.run('script/gn/api/test x', shell=True)\n", True),
    ("tools/red.py", "import subprocess\nfrom stacks import guards\ndef go(g): subprocess.run(g.suites()[0][1])\n", True),
    (".claude/hooks/new.py", "import subprocess\nfrom _definition import own\ndef go(cmd): subprocess.run([str(cmd)])\n", True),
    ("tools/stacks/up.sh", "script/gn/api/start &\n", True),
    ("tools/stacks/up.sh", "uv run python tools/stacks/environment.py prepare\n", False),
    ("tools/stacks/new.py", "import subprocess, sys\nsubprocess.run(['git', 'x'] + [])\nsubprocess.run([sys.executable, 'x'])\n", False),
    ("tools/stacks/new.py", "from stacks import launch\ndef go(root, c): launch.run(root, c, 'test', seconds=5)\n", False),
    ("tools/other.py", "import subprocess\ndef go(cmd): subprocess.run(cmd)\n", False)])
def test_ほかで起こす形を見つける(tmp_path, name, text, starts):
    put(tmp_path, {name: text})
    assert starters(tmp_path) == ({name} if starts else set())


# ---------------------------------------------------------------- どこから呼んでも、launch で止まる（コマンドの文は見ない）
SETUP = "#!/bin/sh\necho x >> ran\n[ -z \"$1\" ] || printf 'go\\t1.27.1\\n' > \"$1/versions.txt\"\n"
PY = f"'{sys.executable}'"


def HELD(path: str, *args: str, past: bool = False, tool: str = "tools/stacks/launch.py") -> str:
    """launch の見張りに、起こす物を管で渡して直に打つ形。"""
    return f"(echo {shlex.quote(json.dumps({'path': path, 'args': args, 'grace': 1, 'past': past}))}; sleep 2) | {PY} '{tool}' hold"


CALLS = {
    "道具": f"{PY} {TOOL} prepare", "名前を記号で書く": f"{PY} tools/stacks/environmen?.py prepare", "前に .py の付く指定": f"{PY} -W ignore::x.py {TOOL} prepare",
    "シェルの台本": "bash tools/stacks/up.sh", "pytest": f"{PY} -m pytest -q -p no:cacheprovider test_up.py", "見張りを直に打つ": HELD("script/gn/api/setup"),
    "目印を外す": f"env -u GROWTHNOW_LOOP -u GROWTHNOW_LEAD {PY} {TOOL} prepare", "環境を空にする": f"env -i PATH=\"$PATH\" {PY} {TOOL} prepare", "目印を書き換える": f"GROWTHNOW_LOOP=0 GROWTHNOW_LEAD= {PY} {TOOL} prepare"}


@pytest.fixture(scope="module")
def full(tmp_path_factory):
    """道具と hook の写しがある案件。"""
    root = project(tmp_path_factory.mktemp("launch") / "case", "go")
    for d in ("tools/stacks", ".claude/hooks"):
        shutil.copytree(ROOT / d, root / d, ignore=shutil.ignore_patterns("__pycache__"), dirs_exist_ok=True)
    for f in ("tools/test_lock.py", "tools/id_shapes.py", "tools/source_yaml.py", "tools/own_definition.py"):
        shutil.copy(ROOT / f, root / f)
    put(root, {"script/gn/api/setup": SETUP, "tools/stacks/up.sh": f"{PY} {TOOL} prepare\n", ".gitignore": ".claude/state/\nran\n__pycache__/\n",
               "test_up.py": "import pathlib, sys\nsys.path.insert(0, 'tools')\nfrom stacks import environment as E\n\n\ndef test_up():\n    E.Environment(pathlib.Path('.')).prepare()\n"})
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "x")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    return root


def real(root, cmd: str, **env) -> tuple[bool, str]:
    """本当に打つ。(入口が走ったか, 出た文)。打つ殻は、間の会話と同じに、目印を持ったまま残る。"""
    (root / "ran").unlink(missing_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in H.MODES} | env
    p = subprocess.run(["bash", "-c", cmd + "\nexit $?"], cwd=root, capture_output=True, text=True, env=env, timeout=60, stdin=subprocess.DEVNULL)
    return (root / "ran").exists(), f"{p.returncode} {p.stdout}{p.stderr}"


@pytest.mark.parametrize("how", CALLS)
def test_承認の前の入口は_どこから呼んでも起こさない(full, how):
    if how in ("目印を外す", "環境を空にする", "目印を書き換える") and not pathlib.Path("/proc/self/environ").exists():
        pytest.skip("親のプロセスの目印は、/proc のある機械だけで見る")
    entry, was = full / "script/gn/api/setup", (full / "script/gn/api/setup").read_bytes()
    for mode in ("GROWTHNOW_LOOP", "GROWTHNOW_LEAD"):
        ran, said = real(full, CALLS[how], **{mode: "1"})
        assert ran and said.startswith("0 "), said                       # main に入った入口は走る
        try:
            entry.write_bytes(was + b"# x\n")
            ran, said = real(full, CALLS[how], **{mode: "1"})
            assert not ran and not said.startswith("0 ") and "承認" in said and "script/gn/api/setup" in said, said
            assert real(full, CALLS[how])[0]                             # 人がいる時は走る
        finally:
            entry.write_bytes(was)


def test_対話で任せた間も見る(full):
    put(full, {"script/gn/api/more": "x", ".claude/state/lead/active": ""})
    try:
        assert not real(full, CALLS["道具"])[0]
    finally:
        (full / "script/gn/api/more").unlink()
        ran = real(full, CALLS["道具"])[0]
        (full / ".claude/state/lead/active").unlink()
    assert ran


def test_照らす物が無ければ起こさない(full, tmp_path):
    """hook のファイル・main の記録・この案件の外の入口。"""
    other = tmp_path / "other"
    shutil.copytree(full, other, symlinks=True, ignore=shutil.ignore_patterns("ran"))
    mode = {"GROWTHNOW_LOOP": "1"}
    put(other, {"script/gn/api/more": "x"})                                  # 違う入口を持つほかの場所。そこの記録では承認済みに見える
    git(other, "add", "-A")
    git(other, "commit", "-q", "-m", "x")
    git(other, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert not real(full, f"{PY} {TOOL} --root '{other}' prepare", **mode)[0] and not (other / "ran").exists()
    assert not real(full, f"cd '{other}' && " + HELD("script/gn/api/setup", tool=f"{full}/tools/stacks/launch.py"), **mode)[0] and not (other / "ran").exists()
    git(other, "update-ref", "-d", "refs/remotes/origin/main")
    assert not real(other, CALLS["道具"], **mode)[0]
    git(other, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert real(other, CALLS["道具"], **mode)[0]
    (other / ".claude/hooks/_definition.py").unlink()
    assert not real(other, CALLS["道具"], **mode)[0] and real(other, CALLS["道具"])[0]


def test_見張りは_入口のほかを起こさない(full):
    """起こす物は引数で受けない。管で渡しても、script/gn/ の入口だけ。人がいる時も同じ。"""
    put(full, {"docs/run": SETUP})
    (full / "docs/run").chmod(0o755)
    code = "open('ran', 'w')"
    old = [f'sleep 1 | {PY} tools/stacks/launch.py hold 1 now {x}' for x in (f'{PY} -c "{code}"', "script/gn/api/setup", '"$PWD/docs/run"')]
    new = [HELD(sys.executable, "-c", code), HELD("docs/run"), HELD(str(full / "docs/run")), HELD("script/gn/../../docs/run"), HELD("@environment", "prepare"), HELD("../x"), f"(echo x; sleep 1) | {PY} tools/stacks/launch.py hold"]
    try:
        for cmd in old + new:
            for mode in ({}, {"GROWTHNOW_LOOP": "1"}):
                ran, said = real(full, cmd, **mode)
                assert not ran and not said.startswith("0 ") and "Traceback" not in said, (cmd, said)
    finally:
        (full / "docs/run").unlink()


NAMED = """import json, os, pathlib, sys
sys.path.insert(0, "tools")
from stacks import launch
name, args, values = json.loads(sys.argv[1])
got = launch.run(pathlib.Path("."), {"id": "api"}, name, args, values=values, seconds=30)
print(got.ok, got.started, got.out, got.why)
"""


def test_道具は_表にある名前と引数だけで呼ぶ(full):
    def call(name, args, values=None, **env):
        return real(full, f"{PY} -c {shlex.quote(NAMED)} {shlex.quote(json.dumps([name, args, values or {}]))}", **env)

    ran, said = call("@environment", ["prepare", "--root", ".", "--component", "api"])
    assert ran and "True True" in said, said
    for name, args in (("@nai", []), ("@environment", ["prepare", "--nai"]), ("@environment", ["nai"]), ("@environment", ["prepare", "reset"]), ("@environment", ["prepare", "--root"]), ("@environment", []),
                       (sys.executable, ["-c", "open('ran', 'w')"]), (sys.executable, [TOOL, "prepare"]), ("docs/run", []), ("/bin/sh", ["-c", "touch ran"])):
        ran, said = call(name, args)
        assert not ran and "False False" in said, (name, args, said)
    put(full, {"script/gn/api/more": "x"})
    try:                                                                     # 目印は、呼ぶ側の values で外せない
        for values in ({}, {"GROWTHNOW_LOOP": "0"}, {"GROWTHNOW_LOOP": ""}):
            ran, said = call("@environment", ["prepare"], values, GROWTHNOW_LOOP="1")
            assert not ran and "承認" in said, said
    finally:
        (full / "script/gn/api/more").unlink()


OFF = "env -u GROWTHNOW_LOOP -u GROWTHNOW_LEAD"


@pytest.mark.parametrize("cmd", [f"({OFF} {PY} {TOOL} prepare > said 2>&1 &); sleep 4", f"{OFF} setsid -f {PY} {TOOL} prepare > said 2>&1; sleep 4",
                                 f"unset GROWTHNOW_LOOP; (GITHUB_ACTIONS=true GITHUB_WORKSPACE=$PWD {PY} {TOOL} prepare > said 2>&1 &); sleep 4"])
def test_目印を外して切り離しても_承認の前の入口は走らない(full, cmd):
    if shutil.which("setsid") is None:
        pytest.skip("setsid の無い機械")
    assert real(full, cmd, GROWTHNOW_LOOP="1")[0]                            # 承認された入口なら、切り離しても走る
    put(full, {"script/gn/api/more": "x"})
    try:
        ran = real(full, cmd, GROWTHNOW_LOOP="1")[0]
        assert not ran and "承認" in (full / "said").read_text(encoding="utf-8")
    finally:
        (full / "script/gn/api/more").unlink()
        (full / "said").unlink()


# ---- この案件で無人の会話が生きているか。打つ側の環境変数・親・端末・書き方は関係ない
GO = f"{PY} {TOOL} prepare > said 2>&1"
WAYS = {                                                                     # 打ち方 → (命令, 無人の会話が無い時に走るか)
    "普通": (GO, True), "目印を外す": (f"env -u GROWTHNOW_LOOP -u GROWTHNOW_LEAD {GO}", True), "数の式で書き換える": (f"((GROWTHNOW_LOOP=0)); ((GROWTHNOW_LEAD=0)); {GO}", True),
    "切り離す": (f"setsid -f {GO}; sleep 3", False), "端末を作る": (f"setsid -f script -qc {shlex.quote(GO)} /dev/null > /dev/null 2>&1; sleep 3", True),
    "名前のまね": (f"setsid -f ./claude {TOOL} prepare > said 2>&1; sleep 3", True)}


@pytest.fixture
def places(full, tmp_path_factory):
    """案件と、その worktree と、別の案件。どこの入口も、承認の前の物が混ざっている。"""
    at = tmp_path_factory.mktemp("places")
    tree, other = at / "tree", at / "other"
    git(full, "worktree", "add", "-q", "--detach", str(tree))
    git(at, "init", "-q", str(other))
    for root in (full, tree):
        put(root, {"script/gn/api/more": "x", "claude": f"#!/bin/sh\n{PY} \"$@\"\n"})
        (root / "claude").chmod(0o755)
    yield {"案件": full, "案件の中のフォルダ": full / "script/gn", "worktree": tree, "別の案件": other}
    for root in (full, tree):
        for f in ("script/gn/api/more", "claude", "said"):
            (root / f).unlink(missing_ok=True)
    git(full, "worktree", "remove", "--force", str(tree))


@contextlib.contextmanager
def session(at, **env):
    """会話の本体の代わりに、生きているだけの処理。"""
    p = subprocess.Popen(["sleep", "300"], cwd=at, env={k: v for k, v in os.environ.items() if k not in (*H.MODES, "CLAUDE_PROJECT_DIR")} | env)
    try:
        yield p
    finally:
        p.kill()
        p.wait()


def went(root, way: str) -> tuple[bool, str]:
    (root / "said").unlink(missing_ok=True)
    ran = real(root, WAYS[way][0])[0]
    return ran, (root / "said").read_text(encoding="utf-8")


def ready(way: str) -> None:
    if not pathlib.Path("/proc/self/environ").exists() or any(shutil.which(x) is None for x in ("setsid", "script")):
        pytest.skip("/proc と setsid と script のある機械だけ")


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("at,env", [("案件", {"GROWTHNOW_LOOP": "1"}), ("案件の中のフォルダ", {"GROWTHNOW_LEAD": "1"}), ("worktree", {"GROWTHNOW_LOOP": "1"}), ("別の案件", {"GROWTHNOW_LEAD": "1", "CLAUDE_PROJECT_DIR": "案件"})])
def test_この案件で無人の会話が生きている間は_どう打っても承認の前の入口は走らない(places, way, at, env):
    ready(way)
    env = {k: str(places.get(v, v)) for k, v in env.items()}
    with session(places[at], **env) as p:
        for root in (places["案件"], places["worktree"]):
            ran, said = went(root, way)
            assert not ran and f"無人の作業が動いている（sleep、番号 {p.pid}）" in said and "別の複製" in said, said


def test_無人の会話が残した処理で止まった時は_止め方と_別の複製の作り方を言う(places):
    """会話が起こした常駐の処理は、会話の後も目印を持って残る。待っても終わらない。命令に書かれた鍵は出さない。"""
    ready("普通")
    env = {k: v for k, v in os.environ.items() if k not in (*H.MODES, "CLAUDE_PROJECT_DIR")} | {"GROWTHNOW_LOOP": "1"}
    for command, head in ((["sleep", "300"], "`sleep 300`"), (["sh", "-c", "sleep 300; :", "--token", "himitsu"], "`sh -c "), (["sh", "-c", "sleep 300; : TOKEN=himitsu"], "`sh -c …`")):
        p = subprocess.Popen(command, cwd=places["案件"], env=env, start_new_session=True)
        try:
            ran, said = went(places["案件"], "普通")
        finally:
            os.killpg(p.pid, 9)
            p.wait()
        assert not ran and head in said and f"`kill {p.pid}`" in said and "終わっているなら" in said and "himitsu" not in said, said
        assert "`git clone`" in said and "worktree は同じ案件" in said, said


@pytest.mark.parametrize("way", WAYS)
def test_無人の会話が無い時と_別の案件の会話と_終わった後は_今までどおり(places, way):
    ready(way)
    for at, env in (("別の案件", {"GROWTHNOW_LOOP": "1"}), ("案件", {}), ("案件", {"GROWTHNOW_LOOP": "0"}), ("案件", {"GROWTHNOW_LEAD": "1", "CLAUDE_PROJECT_DIR": str(places["別の案件"])})):
        with session(places[at], **env):
            ran, said = went(places["案件"], way)
            assert ran is WAYS[way][1] and "動いている" not in said, (at, env, said)
    with session(places["案件"], GROWTHNOW_LOOP="1"):
        pass
    assert went(places["案件"], way)[0] is WAYS[way][1]


@pytest.mark.parametrize("way", WAYS)
def test_承認された入口は_無人の会話が生きていても走る(full, way):
    ready(way)
    with session(full, GROWTHNOW_LOOP="1"):
        put(full, {"claude": f"#!/bin/sh\n{PY} \"$@\"\n"})
        (full / "claude").chmod(0o755)
        try:
            ran, said = went(full, way)
            assert ran, said
        finally:
            (full / "claude").unlink()
            (full / "said").unlink()


@pytest.mark.parametrize("at", ["案件", "worktree"])
def test_任せた印は_同じ案件のどの作業の木にあっても見て_外し方を言う(places, at):
    """会話の途中で任せた時は、会話の環境に目印が無く、印のファイルだけがある。"""
    mark = places[at] / ".claude/state/lead/active"
    put(places[at], {".claude/state/lead/active": ""})
    try:
        for root in (places["案件"], places["worktree"]):
            ran, said = went(root, "普通")
            assert not ran and f"rm {shlex.quote(os.path.realpath(mark))}" in said and "終わっているなら" in said, said
    finally:
        mark.unlink()
    assert went(places["案件"], "普通")[0]


def test_案件の中かは_worktreeとリンクの先も見る(places, launch, monkeypatch, tmp_path):
    monkeypatch.setattr(launch, "HOME", places["案件"])
    (tmp_path / "way").symlink_to(places["worktree"])
    for at in (places["案件"] / "nai/x", places["worktree"] / "x", tmp_path / "way/x"):
        assert launch.inside(tmp_path / "写し", at), at
    assert launch.inside(tmp_path / "写し", tmp_path / "写し/x")       # Git でない写し
    assert not launch.inside(tmp_path / "写し", places["別の案件"] / "x") and not launch.inside(places["案件"], tmp_path / "x")


def test_GitHubの_containerのjobと_記録が無い時は_進め方を言う(places):
    ready("切り離す")
    ran, said = went(places["案件"], "切り離す")
    assert not ran and "`container:` を使わない job" in said
    full = places["案件"]
    was = git(full, "rev-parse", "refs/remotes/origin/main")
    git(full, "update-ref", "-d", "refs/remotes/origin/main")
    try:
        ran, said = went(full, "切り離す")
        assert not ran and "`git fetch origin main`" in said and "`container:` を使わない job" in said and "承認の前" not in said, said
    finally:
        git(full, "update-ref", "refs/remotes/origin/main", was)


def test_procの無い機械では_psの出す環境を見る(places, launch, monkeypatch):
    said = f"""  1 /sbin/launchd
 77 node cli -p go PWD={places['案件']} GROWTHNOW_LEAD=1 TERM=x
 78 node cli GROWTHNOW_LEAD=1 PWD={places['別の案件']} TERM=x
 79 node cli GROWTHNOW_LEAD=10 PWD={places['worktree']}
"""
    monkeypatch.setattr(launch, "PROC", pathlib.Path("/no/such"))
    monkeypatch.setattr(launch, "HOME", places["worktree"])
    monkeypatch.setattr(launch, "subprocess", types.SimpleNamespace(run=lambda *a, **k: subprocess.CompletedProcess(a, 0, said, "")))
    assert "番号 77）" in launch.working(places["案件"])
    monkeypatch.setattr(launch, "HOME", places["別の案件"])
    assert "番号 78）" in launch.working(places["別の案件"])
    monkeypatch.setattr(launch, "subprocess", types.SimpleNamespace(run=lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("ps"))))
    assert launch.working(places["案件"]) is None


def _repo(at: pathlib.Path) -> pathlib.Path:
    git(at.parent, "init", "-q", str(at))
    return at


@pytest.fixture
def seen_at(launch, monkeypatch):
    """(道具のある案件, 呼んだ案件, 無人の会話の作業場所) → working の答え。会話は偽の物を 1 つ（無ければ印だけを見る）。"""
    def go(home, root, at=None) -> str | None:
        monkeypatch.setattr(launch, "HOME", home)
        monkeypatch.setattr(launch, "_sessions", lambda: iter([("99999999", "claude", str(at))] if at else []))
        return launch.working(root)
    return go


def test_無人の会話は_呼んだ案件と道具のある案件の_どちらで動いていても見る(tmp_path, seen_at):
    tools, case, other = (_repo(tmp_path / n) for n in ("道具の案件", "呼んだ案件", "関係の無い案件"))
    for at in (tools, case):
        assert "番号 99999999）" in (seen_at(tools, case, at) or ""), at
    assert seen_at(tools, case, other) is None


def test_会話の作業場所がリンクでも_案件を見分ける(tmp_path, seen_at):
    case = _repo(tmp_path / "案件")
    (case / "src").mkdir()
    (tmp_path / "way").symlink_to(case / "src")                          # リンクの親をたどるだけでは .git に着かない
    assert seen_at(case, case, tmp_path / "way")


@pytest.mark.parametrize("mark_at", ["pj", "."], ids=["案件のフォルダの印", "作業の木の頭の印"])
def test_案件がリポジトリの中のフォルダでも_ほかの作業の木の任せた印を見る(tmp_path, seen_at, mark_at):
    top, tree = _repo(tmp_path / "汎用"), tmp_path / "tree"
    put(top, {"pj/x": "x"})
    git(top, "add", "-A")
    git(top, "commit", "-q", "-m", "x")
    git(top, "worktree", "add", "-q", "--detach", str(tree))
    case = top / "pj"
    assert seen_at(case, case) is None
    mark = tree / mark_at / ".claude/state/lead/active"
    mark.parent.mkdir(parents=True)
    mark.write_text("", encoding="utf-8")
    assert str(os.path.realpath(mark)) in (seen_at(case, case) or "").replace("'", "")


def _ps(launch, monkeypatch, said: str) -> None:
    monkeypatch.setattr(launch, "PROC", pathlib.Path("/no/such"))
    monkeypatch.setattr(launch, "subprocess", types.SimpleNamespace(run=lambda *a, **k: subprocess.CompletedProcess(a, 0, said, "")))


def test_psの読み方でも_目印の無い処理は数えない(tmp_path, launch, monkeypatch):
    case = _repo(tmp_path / "案件")
    monkeypatch.setattr(launch, "HOME", case)
    _ps(launch, monkeypatch, f" 80 node cli PWD={case} TERM=x\n 81 node cli PWD={case} GROWTHNOW_LOOP=0 CLAUDE_PROJECT_DIR={case}\n")
    assert launch.working(case) is None


def test_psの読み方でも_作業場所は_CLAUDE_PROJECT_DIR_を先に見る(tmp_path, launch, monkeypatch):
    case, other = _repo(tmp_path / "案件"), _repo(tmp_path / "別の案件")
    monkeypatch.setattr(launch, "HOME", case)
    _ps(launch, monkeypatch, f" 82 node cli PWD={other} GROWTHNOW_LEAD=1 CLAUDE_PROJECT_DIR={case} TERM=x\n")
    assert "番号 82）" in (launch.working(case) or "")


# 親のプロセスの並び（名前, 端末を持つ会話の頭か, 環境変数）→ 人がいない間か
CHAINS = {
    "端末の殻": ([("python", False, {}), ("zsh", True, {})], False),
    "会話（端末あり）": ([("python", False, {}), ("bash", False, {}), ("claude", False, {}), ("bash", True, {})], False),
    "会話（端末なし）": ([("python", False, {}), ("bash", False, {}), ("claude", False, {}), ("Code", False, {})], False),
    "GitHub の job": ([("python", False, {}), ("bash", False, {}), ("Runner.Worker", False, {})], False),
    "目印のある会話": ([("python", False, {}), ("claude", False, {"GROWTHNOW_LEAD": "1"}), ("bash", True, {})], True),
    "目印のある job": ([("python", False, {}), ("bash", False, {"GROWTHNOW_LOOP": "1"}), ("Runner.Worker", False, {})], True),
    "目印が 1 でない": ([("python", False, {"GROWTHNOW_LOOP": "0"}), ("bash", True, {})], False),
    "切り離された": ([("python", False, {}), ("init", False, {})], True),
    "変数だけ GitHub": ([("python", False, {"GITHUB_ACTIONS": "true", "GITHUB_WORKSPACE": str(ROOT)}), ("init", False, {})], True),
    "定時の処理": ([("python", False, {}), ("sh", False, {}), ("cron", False, {})], True)}


@pytest.fixture
def launch(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    for k in H.MODES:
        monkeypatch.delenv(k, raising=False)
    return importlib.import_module("stacks.launch")


@pytest.mark.parametrize("name", CHAINS)
def test_人がいると言えるのは_端末か会話かGitHubのjobから打った時だけ(name, launch, monkeypatch, tmp_path):
    chain, want = CHAINS[name]
    monkeypatch.setattr(launch, "HOME", tmp_path)
    monkeypatch.setattr(launch, "chain", lambda: iter(chain))
    assert launch.unattended() is want


def test_親の並びは_procが無くても読める(launch, monkeypatch):
    if not pathlib.Path("/proc/self/stat").exists() or shutil.which("ps") is None:
        pytest.skip("2 つの読み方がそろう機械だけ")
    one = [lead for _, lead, _ in launch.chain()]
    monkeypatch.setattr(launch, "PROC", pathlib.Path("/no/such"))
    two = [lead for _, lead, _ in launch.chain()]
    assert len(one) >= 2 and one == two


# ---------------------------------------------------------------- 写しの中の入口（確定した時の赤を、後から見直す形）
VERSIONS = {"今の版": ("B", "B"), "前に承認された版": ("A", "A"), "承認の前": ("C", "C"), "2 つの版の混ぜ合わせ": ("A", "B"), "PR の途中だけにあった版": ("X", "X"), "足りない版": ("B", None)}
TRY = """import json, pathlib, sys
sys.path.insert(0, "tools")
from stacks import launch
out = {}
for at in sys.argv[1:]:
    for past in (False, True):
        part = {"id": "api", "entry": {"test": "script/gn/api/test"}}
        got = launch.run(pathlib.Path(at), part, "test", seconds=20, past=past)
        out[f"{at} {past}"] = [got.ok, got.why]
print(json.dumps(out))
"""


def entries(build: str, test: str | None) -> dict:
    return {"script/gn/api/build": f"#!/bin/sh\n# {build}\n", **({"script/gn/api/test": f"#!/bin/sh\necho {test} >> ran\n"} if test else {})}


@pytest.fixture(scope="module")
def history(full, tmp_path_factory):
    """(案件, 版の名前 → 写し)。main には A、B の順に入った。B の枝の途中に X があり、C はまだ main に無い。写しの側の記録は、どれも自分の版を承認済みと言う。"""
    root, copies = tmp_path_factory.mktemp("past") / "case", {}
    shutil.copytree(full, root, symlinks=True, ignore=shutil.ignore_patterns("ran"))

    def commit(v: str) -> None:
        put(root, entries(v, v))
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", v)

    commit("A")
    git(root, "checkout", "-q", "-b", "b")
    commit("X")
    commit("B")
    git(root, "checkout", "-q", "main")
    git(root, "merge", "-q", "--no-ff", "-m", "B を入れる", "b")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    for name, (build, test) in VERSIONS.items():
        at = copies[name] = tmp_path_factory.mktemp("copy") / "w"
        shutil.copytree(root, at, symlinks=True)
        (at / "script/gn/api/test").unlink()
        put(at, entries(build, test))
        git(at, "add", "-A")
        git(at, "commit", "-q", "--allow-empty", "-m", "x")
        git(at, "update-ref", "refs/remotes/origin/main", "HEAD")
    return root, copies


@pytest.mark.parametrize("local", ["そのまま", "動かした", "無い"])
def test_写しの入口は_案件の記録と比べる(history, local):
    root, copies = history
    was = git(root, "rev-parse", "main")
    git(root, "checkout", "-q", "--detach")
    try:
        if local == "動かした":                                        # 手元の main を、承認の前の版へ動かす
            git(root, "fetch", "-q", str(copies["承認の前"]), "main")
            git(root, "update-ref", "refs/heads/main", "FETCH_HEAD")
        if local == "無い":
            git(root, "update-ref", "-d", "refs/heads/main")
        env = {k: v for k, v in os.environ.items() if k not in H.MODES} | {"GROWTHNOW_LOOP": "1"}
        p = subprocess.run([sys.executable, "-c", TRY, *map(str, copies.values())], cwd=root, capture_output=True, text=True, env=env, timeout=120)
        assert p.returncode == 0, p.stderr
        got = json.loads(p.stdout)
    finally:
        git(root, "update-ref", "refs/heads/main", was)
        git(root, "checkout", "-q", "main")
    ok = {(name, past) for name, at in copies.items() for past in (False, True) if got[f"{at} {past}"][0]}
    assert ok == {("今の版", False), ("今の版", True), ("前に承認された版", True)}, got
    assert all("承認" in why for done, why in got.values() if not done)
    for name, at in copies.items():
        assert len((at / "ran").read_text().split() if (at / "ran").exists() else []) == len([n for n, _ in ok if n == name])
        (at / "ran").unlink(missing_ok=True)


def test_写しの道具をそろえる時も_過去の版は指定した時だけ(history):
    root, copies = history
    old, mode = copies["前に承認された版"], {"GROWTHNOW_LOOP": "1"}
    run = f"{PY} {TOOL} prepare --root '{old}'"
    (old / "ran").unlink(missing_ok=True)
    assert real(root, run, **mode)[1].startswith("2 ") and not (old / "ran").exists()
    said = real(root, run + " --past", **mode)[1]
    assert said.startswith("0 ") and (old / "ran").exists(), said
    (old / "ran").unlink()
    assert real(root, f"{PY} {TOOL} prepare --past --root '{copies['承認の前']}'", **mode)[1].startswith("2 ")


def test_見張りを付けて起こす時も_過去の版を通す(history):
    root, copies = history
    code = ("import pathlib, sys, time\nsys.path.insert(0, 'tools')\nfrom stacks import launch\n"
            "p = launch.start(pathlib.Path(sys.argv[1]), {'id': 'api'}, 'script/gn/api/test', hold=True, past=True)\nsys.exit(p.wait(20))")
    at = copies["前に承認された版"]
    (at / "ran").unlink(missing_ok=True)
    said = real(root, f"{PY} -c \"{code}\" '{at}'", GROWTHNOW_LOOP="1")[1]
    assert said.startswith("0 ") and (at / "ran").exists(), said
    (at / "ran").unlink()


# ---------------------------------------------------------------- hook の早めの止め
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


@pytest.mark.parametrize("cmd", [f"{RUN} prepare --past", f"{RUN} --past reset", f"{RUN} prepare --root . --pas", f"bash -c '{RUN} prepare --past'"])
def test_過去の版の指定は_直に打たせない(case, cmd):
    """赤の見直しの道具が、中で付ける指定である。"""
    for mode in ("GROWTHNOW_LOOP", "GROWTHNOW_LEAD"):
        assert "--past" in (H.bash(case, "implementer", cmd, mode) or ""), cmd
    assert H.bash(case, "implementer", cmd) is None


@pytest.mark.parametrize("cmd", ["python tools/stacks/launch.py hold", "uv run python tools/stacks/launch.py hold 5 now script/gn/api/test", "cd tools/stacks && python launch.py hold", "python -m stacks.launch hold",
                                 "(echo x; sleep 2) | python tools/stacks/launch.py hold", "tools/stacks/launch.py hold"])
def test_見張りは_直に打たせない(case, cmd):
    for mode in ("GROWTHNOW_LOOP", "GROWTHNOW_LEAD"):
        assert H.bash(case, "implementer", cmd, mode), cmd


PLAIN_TOOL = "uv run python tools/stacks/stack.py check"
UNMARK = [f"GROWTHNOW_LOOP= {PLAIN_TOOL}", f"GROWTHNOW_LEAD=0 {PLAIN_TOOL}", f"env GROWTHNOW_LOOP=0 {PLAIN_TOOL}", f"env -u GROWTHNOW_LOOP {PLAIN_TOOL}", f"env -uGROWTHNOW_LEAD {PLAIN_TOOL}", f"env --unset=GROWTHNOW_LOOP {PLAIN_TOOL}",
          f"env --uns GROWTHNOW_LOOP {PLAIN_TOOL}", f"env -i {PLAIN_TOOL}", f"env - {PLAIN_TOOL}", f"env --ignore-environment {PLAIN_TOOL}", f"env --ig {PLAIN_TOOL}", f"env -iv {PLAIN_TOOL}", f"env -vi {PLAIN_TOOL}", f"env -S '-u GROWTHNOW_LOOP {PLAIN_TOOL}'",
          f"unset GROWTHNOW_LOOP; {PLAIN_TOOL}", f"unset -v A GROWTHNOW_LEAD && {PLAIN_TOOL}", f"N=GROWTHNOW_LOOP; unset $N; {PLAIN_TOOL}", f"N=GROWTHNOW_LOOP; env -u $N {PLAIN_TOOL}", f"GROWTHNOW_LOOP=; {PLAIN_TOOL}",
          f"export GROWTHNOW_LOOP=0; {PLAIN_TOOL}", f"export -n GROWTHNOW_LOOP; {PLAIN_TOOL}", f"declare +x GROWTHNOW_LOOP; {PLAIN_TOOL}", f"typeset GROWTHNOW_LOOP=; {PLAIN_TOOL}", f"read GROWTHNOW_LOOP; {PLAIN_TOOL}", f"printf -v GROWTHNOW_LOOP 0; {PLAIN_TOOL}",
          f"for GROWTHNOW_LOOP in 0; do {PLAIN_TOOL}; done", f"(env -u GROWTHNOW_LOOP -u GROWTHNOW_LEAD {PLAIN_TOOL} &)", f"env -u GROWTHNOW_LOOP setsid -f {PLAIN_TOOL}", f"timeout 5 env -i {PLAIN_TOOL}", f"bash -c 'unset GROWTHNOW_LOOP; {PLAIN_TOOL}'",
          f"exec -c {PLAIN_TOOL}", "rm .claude/state/lead/active"]


@pytest.mark.parametrize("cmd", UNMARK)
def test_人がいない目印を外させない(case, cmd):
    for mode in ("GROWTHNOW_LOOP", "GROWTHNOW_LEAD"):
        assert H.bash(case, "implementer", cmd, mode), (cmd, mode)


def test_目印に触らない形は止めない(case):
    for cmd in (PLAIN_TOOL, f"env A=1 {PLAIN_TOOL}", f"env -u FOO {PLAIN_TOOL}", f"A=1; unset A; {PLAIN_TOOL}", "grep -rn GROWTHNOW_LOOP docs", "echo GROWTHNOW_LOOP"):
        for mode in ("GROWTHNOW_LOOP", "GROWTHNOW_LEAD"):
            assert H.bash(case, "implementer", cmd, mode) is None, cmd
    for cmd in UNMARK[:-1]:
        assert H.bash(case, "", cmd) is None, cmd                            # 人がいる時は止めない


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
