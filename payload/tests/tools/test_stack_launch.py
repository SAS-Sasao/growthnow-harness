"""部品の入口を走らせる共通の部品（tools/stacks/launch.py）の単体の試験（内の輪）。仕様は specs/stack_launch.yaml。"""
from __future__ import annotations

import functools
import importlib.util
import pathlib
import signal
import subprocess
import sys
import time

import pytest
import source_yaml as yaml
from own_tools import own
from test_stack import SPEC as STACK_SPEC
from test_stack import change, put

HERE = pathlib.Path(__file__).resolve().parent
SPEC = yaml.safe_load((HERE / "specs/stack_launch.yaml").read_text(encoding="utf-8"))
ITEMS = {i["id"]: i for i in SPEC["items"]}
NAMES = ITEMS["SL-UT-01"]
PART = {"id": "api", "entry": {"test": "script/gn/api/test"}}


@functools.cache
def tool():
    """写しの launch。見張りは別の過程なので、写しの側で起こさないと、隣の試験を無人の作業と見る（own_tools.py）。"""
    spec = importlib.util.spec_from_file_location("own_launch", own() / "tools/stacks/launch.py")
    sys.modules["own_launch"] = module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def entry(root: pathlib.Path, text: str) -> pathlib.Path:
    put(root, {"script/gn/api/test": "#!/bin/sh\n" + text})
    return root


def seen(root: pathlib.Path) -> dict[str, str]:
    return dict(x.split("=", 1) for x in (root / "env").read_text(encoding="utf-8").splitlines() if "=" in x)


def gone(path: pathlib.Path, seconds: float = 3) -> bool:
    """番号を書いた子が、もう動いていないか。"""
    pid, limit = int(path.read_text()), time.monotonic() + seconds
    while time.monotonic() < limit:
        try:
            state = pathlib.Path(f"/proc/{pid}/stat").read_text()
        except (FileNotFoundError, ProcessLookupError):                # 読む前に消えた
            return True
        if state.rpartition(")")[2].split()[0] == "Z":
            return True
        time.sleep(0.05)
    return False


@pytest.fixture(autouse=True)
def here(monkeypatch):
    """人がいる間として回す。人がいない間の照らしは test_entry_tools.py が見る。"""
    for k in ("GROWTHNOW_LOOP", "GROWTHNOW_LEAD"):
        monkeypatch.delenv(k, raising=False)


@pytest.fixture
def mine(monkeypatch):
    """手元の環境変数。どれにも、名前と同じ印の値を入れる。"""
    for k in NAMES["kept"] + NAMES["dropped"]:
        if k not in ("PATH", "TMPDIR", "LD_PRELOAD", "BASH_ENV"):
            monkeypatch.setenv(k, f"v-{k}")
    monkeypatch.setenv("TMPDIR", "/tmp")
    monkeypatch.setenv("BASH_ENV", "/dev/null")


def test_SL_UT_01_渡す物だけが渡る(tmp_path, mine):
    got = tool().run(entry(tmp_path, "env > env\n"), PART, "test", seconds=10)
    assert got.code == 0 and got.ok, got
    have = seen(tmp_path)
    assert [k for k in NAMES["kept"] if k not in have] == [] and [k for k in NAMES["dropped"] if k in have] == []
    assert set(have) <= set(NAMES["kept"]) | {"PWD", "OLDPWD", "SHLVL", "_"}          # 殻が自分で足す物のほかは、何も増えない


def test_SL_UT_02_定義に書いた名前(tmp_path, mine):
    part = {**PART, "env": {"pass": ["JAVA_HOME", "NOT_HERE"]}}
    assert tool().run(entry(tmp_path, "env > env\n"), part, "test", seconds=10).ok
    have = seen(tmp_path)
    assert have["JAVA_HOME"] == "v-JAVA_HOME" and "NOT_HERE" not in have and "DATABASE_URL" not in have


def test_SL_UT_03_道具の値が勝つ(tmp_path, mine):
    part = {**PART, "env": {"pass": ["JAVA_HOME"]}}
    assert tool().run(entry(tmp_path, "env > env\n"), part, "test", values={"PGHOST": "127.0.0.1", "JAVA_HOME": "/x", "TZ": "UTC"}, seconds=10).ok
    have = seen(tmp_path)
    assert (have["PGHOST"], have["JAVA_HOME"], have["TZ"]) == ("127.0.0.1", "/x", "UTC")


def test_SL_UT_04_渡せない名前():
    stack, base = importlib.import_module("stacks.stack"), STACK_SPEC["base"]["definition"]

    def wrong(names) -> list[str]:
        data = change(base, {"components.0.env.pass": names})
        return [f.where for f in stack.read_text(yaml.safe_dump(data, allow_unicode=True), "x")[1]]

    assert wrong(ITEMS["SL-UT-04"]["passes"]) == []
    assert [n for n in ITEMS["SL-UT-04"]["refused"] if wrong([n]) != ["components.api.env.pass"]] == []
    assert wrong("JAVA_HOME") == ["components.api.env.pass"]


def test_SL_UT_05_渡さなかった名前(tmp_path, mine):
    bad = tool().run(entry(tmp_path, "echo out; exit 3\n"), {**PART, "env": {"pass": ["JAVA_HOME"]}}, "test", values={"PGHOST": "x"}, seconds=10)
    assert bad.code == 3 and not bad.ok and bad.out.strip() == "out"
    (line,) = [x for x in bad.why.splitlines() if "DATABASE_URL" in x]
    assert "env.pass" in line and "部品 api" in bad.why and "3 で終わった" in bad.why
    assert "v-" not in bad.why and not {"PATH", "JAVA_HOME", "PGHOST"} & set(line.replace("・", " ").split())
    assert tool().run(entry(tmp_path, "exit 0\n"), PART, "test", seconds=10).why == ""


CHILD = "sh -c 'echo $$ > child; exec sleep 30' &\nwhile [ ! -s child ]; do sleep 0.02; done\n"


def test_SL_UT_06_終わらない入口(tmp_path):
    start = time.monotonic()
    got = tool().run(entry(tmp_path, "echo begun\n" + CHILD + "sleep 30\n"), PART, "test", seconds=1)
    assert got.code is None and got.started and not got.ok and "1 秒" in got.why and "begun" in got.out
    assert time.monotonic() - start < 8 and gone(tmp_path / "child")


def test_SL_UT_07_残した子(tmp_path):
    start = time.monotonic()
    assert tool().run(entry(tmp_path, CHILD), PART, "test", seconds=20).ok
    assert time.monotonic() - start < 8 and gone(tmp_path / "child")


def test_SL_UT_08_出力の上限(tmp_path, monkeypatch):
    L = tool()
    monkeypatch.setattr(L, "OUTPUT", 100_000)
    got = L.run(entry(tmp_path, "echo 初め; while :; do echo 0123456789012345678901234567890123456789; done\n"), PART, "test", seconds=30)
    assert got.code is None and "出力" in got.why and len(got.out) <= 100_000
    assert "初め" not in got.out                                         # 残すのは、終わりの方
    got = L.run(entry(tmp_path, "i=0; while [ $i -lt 2000 ]; do echo line-$i; i=$((i+1)); done\n"), PART, "test", seconds=30)
    assert got.ok and got.out.splitlines() == [f"line-{i}" for i in range(2000)]


def test_SL_UT_09_走りながら見せる(tmp_path):
    code = ("import sys, pathlib; sys.path.insert(0, sys.argv[1]); from stacks import launch\n"
            "launch.run(pathlib.Path(sys.argv[2]), {'id': 'api', 'entry': {'test': 'script/gn/api/test'}}, 'test', seconds=20, show=True)")
    root = entry(tmp_path, "echo 初め\nwhile [ ! -f go ]; do sleep 0.02; done\nprintf 終わり\n")
    p = subprocess.Popen([sys.executable, "-c", code, str(own() / "tools"), str(root)], stdout=subprocess.PIPE, text=True, encoding="utf-8")
    assert p.stdout.readline() == "初め\n"
    (root / "go").touch()
    assert p.stdout.read() == "終わり" and p.wait(10) == 0


def test_SL_UT_10_走らせられない(tmp_path):
    L = tool()
    for text, mode in (("#!/bin/sh\r\nexit 0\r\n", 0o755), ("#!/bin/sh\n", 0o644), (None, 0)):
        put(tmp_path, {"script/gn/api/test": text or "x"})
        (tmp_path / "script/gn/api/test").chmod(mode) if text else (tmp_path / "script/gn/api/test").unlink()
        got = L.run(tmp_path, PART, "test", seconds=5)
        assert got.code is None and not got.started and "部品 api" in got.why and "--chmod=+x" in got.why and "CRLF" in got.why
        for hold in (False, True):                                     # 見張りを付けても、起こす前に同じ文で分かる
            with pytest.raises(L.CannotStart, match="部品 api"):
                L.start(tmp_path, PART, "test", hold=hold)


def test_SL_UT_11_出力の受け方(tmp_path):
    root = entry(tmp_path, "echo a; echo b >&2; echo \"c $1\"\n")
    assert tool().run(root, PART, "test", ["x y"], seconds=5).out == "a\nb\nc x y\n"
    got = tool().run(root, PART, "script/gn/api/test", seconds=5, split=True)                 # 入口の名前でも、場所でも指せる
    assert (got.out, got.err) == ("a\nc \n", "b\n")


def test_SL_UT_12_入力を待たない(tmp_path):
    assert tool().run(entry(tmp_path, "cat; echo end\n"), PART, "test", seconds=5).out == "end\n"


HOLDER = """import sys, pathlib, time
sys.path.insert(0, sys.argv[1]); from stacks import launch
p = launch.start(pathlib.Path(sys.argv[2]), {'id': 'api', 'entry': {'test': 'script/gn/api/test'}}, 'test', hold=True)
print(p.pid, flush=True); time.sleep(60)"""


def test_SL_UT_13_起こした側が止められる(tmp_path):
    root = entry(tmp_path, "echo $$ > me\n" + CHILD + "touch ready\nsleep 60\n")
    p = subprocess.Popen([sys.executable, "-c", HOLDER, str(own() / "tools"), str(root)], stdout=subprocess.PIPE, text=True)
    limit = time.monotonic() + 10
    while not (root / "ready").exists() and time.monotonic() < limit:
        time.sleep(0.05)
    p.send_signal(signal.SIGKILL)
    p.wait()
    assert gone(root / "me", 8) and gone(root / "child", 8)


@pytest.mark.parametrize("hold", [True, False])
@pytest.mark.parametrize("deaf", [False, True])
def test_SL_UT_14_止め方(deaf, hold, tmp_path, monkeypatch):
    L = tool()
    monkeypatch.setattr(L, "GRACE", 1)
    trap = "trap '' TERM\n" if deaf else "trap 'echo bye > bye; exit 0' TERM\n"
    root = entry(tmp_path, trap + "echo $$ > me\ntouch ready\nwhile :; do sleep 0.05; done\n")
    p = L.start(root, PART, "test", hold=hold)
    limit = time.monotonic() + 10
    while not (root / "ready").exists() and time.monotonic() < limit:
        time.sleep(0.05)
    L.stop(p)
    assert p.poll() is not None and gone(root / "me") and (root / "bye").exists() != deaf


def test_仕様の行に試験がある():
    text = pathlib.Path(__file__).read_text(encoding="utf-8")
    assert len(ITEMS) == len(SPEC["items"]) and [i for i in ITEMS if f"test_{i.replace('-', '_')}_" not in text] == []
