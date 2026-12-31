"""冊ごとの処理を並べて回す部品（tools/book_pool.py）。

どの本数で回しても答えと並びが同じこと・メモリーが足りなければ 1 本に落ちること・途中で落ちた分をやり直すことを確かめる。
"""
import errno
import multiprocessing
import os
import pathlib
import signal
import struct
import subprocess
import sys
import threading
import time
from multiprocessing import connection

import book_pool as BP
import pytest

needs_fork = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="処理を枝分かれしない環境（Windows・macOS）では、いつも 1 本で回す")


@pytest.fixture(autouse=True)
def _only_thread(monkeypatch):
    """試験を並べて回す道具は、自分の連絡のためのスレッドを持つ。"""
    monkeypatch.setattr(BP, "alone", lambda: True)


@needs_fork
@pytest.mark.parametrize("cpus, free, books, want", [
    (4, 16000, 50, 4), (2, 16000, 50, 2),   # コアの数
    (16, 64000, 50, 4),                   # 上限（ほかの作業と同時に使う PC で、コアの数だけ起こさない）
    (16, 3200, 50, 3), (16, 2700, 50, 2),   # メモリーで決まる
    (16, 2575, 50, 1), (16, 2000, 50, 1), (16, 500, 50, 1),   # 2 本分（538 × 2）と残す 1,500 に足りない
    (16, None, 50, 1),                    # 空きが分からない
    (16, 64000, 3, 3), (1, 64000, 50, 1), (16, 64000, 0, 1),
])
def test_本数は_コアと_メモリーの空きと_冊の数の_いちばん小さいもの(monkeypatch, cpus, free, books, want):
    monkeypatch.delenv(BP.ENV)
    assert BP.workers(books, cpus=cpus, free_mb=free) == want


@needs_fork
def test_本数を環境変数で決められる_おかしな値は知らせて_1_本(monkeypatch, capsys):
    for v, want, told in (("1", 1, False), ("3", 3, False), ("9", 9, False), ("0", 1, True), ("たくさん", 1, True), ("-2", 1, True)):   # 上限より多くするのは人が決める
        monkeypatch.setenv(BP.ENV, v)
        assert BP.workers(50, cpus=16, free_mb=64000) == want
        assert (BP.ENV in (err := capsys.readouterr().err) and v in err) == told, v
    monkeypatch.setenv(BP.ENV, "9")
    assert BP.workers(2, cpus=16, free_mb=64000) == 2


@needs_fork
def test_WSL_では_Windows_の空きと比べて小さい方で決める(monkeypatch):
    """WSL の中の空きが多くても、Windows の空きが尽きると PC ごと止まる。"""
    monkeypatch.delenv(BP.ENV)
    monkeypatch.setattr(BP, "free_mb", lambda: 16000)
    asked = []
    for windows, want in ((16000, 4), (2700, 2), (1000, 1), (None, 1)):
        monkeypatch.setattr(BP, "windows_free_mb", lambda w=windows: asked.append(1) or w)
        monkeypatch.setattr(BP, "wsl", lambda: True)
        assert BP.workers(50, cpus=16) == want
        monkeypatch.setattr(BP, "wsl", lambda: False)
        assert BP.workers(50, cpus=16) == 4
    assert len(asked) == 4
    monkeypatch.setattr(BP, "wsl", lambda: True)   # 聞くのに 1 秒ほどかかるので、並べないと決まっているときは聞かない
    assert BP.workers(1, cpus=16) == 1 and BP.workers(50, cpus=1) == 1 and len(asked) == 4


def test_Windows_の空きは_答えが数でない_動かせない_遅いときは分からないとする(monkeypatch):
    def answer(out="", code=0, error=None):
        def run(cmd, **k):
            assert cmd[0] == "powershell.exe" and k["timeout"] <= 15
            if error:
                raise error
            return subprocess.CompletedProcess(cmd, code, stdout=out, stderr="")
        monkeypatch.setattr(BP.subprocess, "run", run)
        return BP.windows_free_mb()
    assert answer("8388608\r\n") == 8192
    assert answer("") is None and answer("8388608", code=1) is None
    assert answer(error=FileNotFoundError()) is None and answer(error=subprocess.TimeoutExpired("x", 15)) is None


def test_枝分かれできない環境では_1_本(monkeypatch):
    monkeypatch.setattr(BP, "can_fork", lambda: False)
    monkeypatch.setenv(BP.ENV, "4")
    assert BP.workers(50, cpus=16, free_mb=64000) == 1


@needs_fork
def test_ほかのスレッドが動いている間は_1_本(monkeypatch):
    monkeypatch.undo()
    monkeypatch.setenv(BP.ENV, "4")
    stop = threading.Event()
    t = threading.Thread(target=stop.wait)
    t.start()
    try:
        assert BP.workers(50) == 1
    finally:
        stop.set()
        t.join()


def test_空きは_入れ物の上限があれば小さい方(tmp_path):
    (tmp_path / "meminfo").write_text("MemTotal: 16000000 kB\nMemAvailable:    8192000 kB\n")
    assert BP.free_mb(tmp_path / "meminfo", tmp_path / "無い") == 8000
    (tmp_path / "memory.max").write_text(str(3000 * 2 ** 20))
    (tmp_path / "memory.current").write_text(str(1000 * 2 ** 20))
    assert BP.free_mb(tmp_path / "meminfo", tmp_path) == 2000
    (tmp_path / "memory.max").write_text("max\n")
    assert BP.free_mb(tmp_path / "meminfo", tmp_path) == 8000
    assert BP.free_mb(tmp_path / "無い", tmp_path) is None


@needs_fork
@pytest.mark.parametrize("jobs", [1, 2, 4])
def test_答えは_渡した順に並ぶ(jobs):
    def work(n):
        time.sleep(0.02 * (5 - n))
        return n * 10
    assert BP.run(work, range(5), jobs) == [0, 10, 20, 30, 40]


def until(ok, seconds: float = 30) -> None:
    """ok になるまで待つ（決まった秒を待つ形にすると、PC が混んだときに順が入れ替わる）。"""
    end = time.monotonic() + seconds
    while not ok():
        assert time.monotonic() < end, "待っても起きなかった"
        time.sleep(0.01)


@needs_fork
def test_重い順に始める(tmp_path):
    """2 本で回すと、重い 2 つがそろって始まるまで、軽い物は始まらない。"""
    def work(n):
        began = sorted(int(x.name) for x in tmp_path.iterdir())
        (tmp_path / str(n)).touch()
        if n != 1:
            until(lambda: (tmp_path / "5").exists() and (tmp_path / "3").exists())
        return began
    first, _, _ = BP.run(work, [1, 5, 3], 2, weight=lambda n: n)
    assert first == [3, 5]


@needs_fork
def test_冊どうしで_覚えた値が混ざらない():
    seen = []

    def work(n):
        seen.append(n)
        return list(seen)
    assert BP.run(work, [1, 2, 3], 2) == [[1], [2], [3]] and seen == []


@needs_fork
def test_途中で落ちた冊と残りは_1_本でやり直し_そう知らせる(capfd, tmp_path):
    """メモリーが足りずに OS が処理を止めたとき（SIGKILL）も、答えがそろう。"""
    me, redone, died = os.getpid(), [], tmp_path / "died"

    def gone() -> bool:   # 0 の処理が終わったか（片付けを待っているだけの物も数える）
        try:
            return pathlib.Path(f"/proc/{died.read_text()}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z"
        except OSError:
            return died.exists()

    def work(n):
        if os.getpid() == me:
            redone.append(n)
        elif n == 0:
            (tmp_path / "new").write_text(str(os.getpid()))
            (tmp_path / "new").rename(died)
            os.kill(os.getpid(), signal.SIGKILL)
        else:
            until(gone)   # 0 が落ちたことが、必ず先に伝わる
        return n
    assert BP.run(work, range(6), 2) == list(range(6))
    assert redone == [0, 2, 3, 4, 5]
    assert "1 本でやり直す" in capfd.readouterr().err


@needs_fork
def test_冊の中の失敗は_1_本のときと同じ例外で止まる():
    class Odd(Exception):
        """枝分かれした処理から渡せない例外。"""
        def __init__(self, a, b):
            super().__init__(f"{a}{b}")

    def work(n):
        if n == 2:
            raise Odd("だめ", n)
        return n
    for jobs in (1, 2):
        with pytest.raises(Odd, match="だめ2"):
            BP.run(work, range(4), jobs)


@needs_fork
def test_大きな答えでも止まらない():
    assert [len(x) for x in BP.run(lambda n: "あ" * 3_000_000, range(3), 2)] == [3_000_000] * 3


@needs_fork
def test_答えを渡す途中で落ちた冊も_1_本でやり直す(monkeypatch, capfd):
    me, send = os.getpid(), connection.Connection.send

    def half(self, obj):
        if os.getpid() != me and obj[1] == 10:
            os.write(self.fileno(), struct.pack("!i", 1000) + b"x" * 10)   # 長さ 1000 と言って 10 だけ書く
            os.kill(os.getpid(), signal.SIGKILL)
        send(self, obj)
    monkeypatch.setattr(connection.Connection, "send", half)
    assert BP.run(lambda n: n * 10, range(4), 2) == [0, 10, 20, 30]
    assert "1 本でやり直す" in capfd.readouterr().err


@needs_fork
def test_枝分かれできなくなったら_残りを_1_本でやり直す(monkeypatch, capfd):
    start, count = multiprocessing.context.ForkProcess.start, []

    def full(self):
        count.append(1)
        if len(count) == 2:
            raise OSError(errno.ENOMEM, "Cannot allocate memory")
        start(self)
    monkeypatch.setattr(multiprocessing.context.ForkProcess, "start", full)
    before = len(os.listdir("/proc/self/fd"))
    assert BP.run(lambda n: n * 10, range(4), 2) == [0, 10, 20, 30]
    assert len(count) == 2 and "1 本でやり直す" in capfd.readouterr().err
    assert len(os.listdir("/proc/self/fd")) == before, "答えの口を閉じていない"


@needs_fork
@pytest.mark.parametrize("how", ["例外", "強制終了"])
def test_落ちた冊の名前を出す(how, capfd):
    me = os.getpid()

    def work(n):
        if os.getpid() != me and n == 2:
            if how == "強制終了":
                os.kill(os.getpid(), signal.SIGKILL)
            raise MemoryError("足りない")
        return n
    assert BP.run(work, range(3), 2, name=lambda n: f"DOC-X{n:02d}") == [0, 1, 2]
    err = capfd.readouterr().err
    assert "DOC-X02" in err and "DOC-X01" not in err and ("MemoryError" in err if how == "例外" else "SIGKILL" in err), err


# 親を別の処理で起こして、途中で止める。冊の処理は、番号を beat に残しながら動き続ける
PARENT = """
import os, pathlib, sys, time
sys.path.insert(0, {tools!r})
import book_pool as BP
from multiprocessing import connection
here, when = pathlib.Path({here!r}), {when!r}
me = os.getpid()
def work(n):
    (here / f"pid{{n}}").write_text(str(os.getpid()))
    if when.startswith("渡す途中"):
        while not (here / "go").exists():
            time.sleep(0.01)
        return "x" * 5_000_000
    while True:
        (here / f"beat{{n}}").write_text(str(time.monotonic_ns()))
        time.sleep(0.01)
if when == "受け取る途中":
    work = lambda n: ((here / f"pid{{n}}").write_text(str(os.getpid())), "x" * 5_000_000)[1]
    def stopped(self):
        raise KeyboardInterrupt
    connection.Connection.recv = stopped
if when == "渡す途中（親の死の合図が届かないとき）":
    BP._follow = lambda parent: None
BP.run(work, range(4), 2)
"""


def alive(pid: int) -> bool:
    try:
        return pathlib.Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


@needs_fork
@pytest.mark.parametrize("when, sig", [(w, x) for w in ("作る途中", "渡す途中") for x in (signal.SIGINT, signal.SIGTERM, signal.SIGKILL)]
                         + [("渡す途中（親の死の合図が届かないとき）", signal.SIGKILL), ("受け取る途中", None)])
def test_親が止まると_冊の処理も終わり_書き続けない(tmp_path, when, sig):
    """片付けの文（finally）は Ctrl-C でしか通らない。親だけが止まっても、子が自分で終わる。"""
    code = PARENT.format(tools=str(pathlib.Path(BP.__file__).parent), here=str(tmp_path), when=when)
    p = subprocess.Popen([sys.executable, "-c", code], start_new_session=True, stderr=subprocess.DEVNULL, env={**os.environ, BP.ENV: "2"},
                         preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
    pids: list[int] = []
    try:
        until(lambda: p.poll() is not None or all((tmp_path / f"pid{n}").exists() and (tmp_path / f"pid{n}").read_text() for n in (0, 1)))
        pids = [int((tmp_path / f"pid{n}").read_text()) for n in (0, 1)]
        if when.startswith("渡す途中"):   # 親を止めておき、子が答えを書き込みで待つ所まで進める
            os.kill(p.pid, signal.SIGSTOP)
            (tmp_path / "go").touch()
            until(lambda: all("pipe" in pathlib.Path(f"/proc/{x}/wchan").read_text() for x in pids) or not wchan_readable(pids))
        if sig:
            os.kill(p.pid, sig)
            os.kill(p.pid, signal.SIGCONT)
        p.wait(timeout=20)
        until(lambda: not any(map(alive, pids)), 10)
        beats = [f.read_text() for f in sorted(tmp_path.glob("beat*"))]
        time.sleep(0.1)
        assert [f.read_text() for f in sorted(tmp_path.glob("beat*"))] == beats
    finally:
        for x in [p.pid, *pids]:   # 赤のときに、起こした処理を残さない
            if alive(x):
                os.kill(x, signal.SIGKILL)
        p.wait()


def wchan_readable(pids: list[int]) -> bool:
    """待っている所を読めるか（読めない環境では、少し待って先へ進む）。"""
    if all(pathlib.Path(f"/proc/{x}/wchan").read_text() not in ("", "0") for x in pids):
        return True
    time.sleep(0.5)
    return False


@needs_fork
def test_子の処理を残さない():
    pids = BP.run(lambda n: os.getpid(), range(4), 2)
    assert len(set(pids)) == 4 and os.getpid() not in pids
    for pid in pids:   # 片付けまで済んでいる（ほかの試験が起こした処理は数えない）
        with pytest.raises(ChildProcessError):
            os.waitpid(pid, os.WNOHANG)


def test_試験の中では_1_本で回す():
    """試験はもう並べて回している。その中でさらに枝分かれすると、メモリーが足りなくなる。"""
    assert os.environ.get(BP.ENV) == "1"
    assert pathlib.Path(BP.__file__).name == "book_pool.py"
