"""冊ごとの処理を並べて回す部品（tools/book_pool.py）。

どの本数で回しても答えと並びが同じこと・メモリーが足りなければ 1 本に落ちること・途中で落ちた分をやり直すことを確かめる。
"""
import os
import pathlib
import signal
import sys
import threading
import time

import book_pool as BP
import pytest

needs_fork = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="処理を枝分かれしない環境（Windows・macOS）では、いつも 1 本で回す")


@pytest.fixture(autouse=True)
def _only_thread(monkeypatch):
    """試験を並べて回す道具は、自分の連絡のためのスレッドを持つ。"""
    monkeypatch.setattr(BP, "alone", lambda: True)


@needs_fork
@pytest.mark.parametrize("cpus, free, books, want", [
    (4, 16000, 50, 4),                    # CI（4 コア・16GB）: コアの数
    (16, 6000, 50, (6000 - BP.RESERVE_MB) // BP.BOOK_MB),   # 手元: メモリーで決まる
    (16, BP.RESERVE_MB + BP.BOOK_MB * 2 - 1, 50, 1),   # 2 本分に 1MB 足りない
    (16, 500, 50, 1),                     # 足りない
    (16, None, 50, 1),                    # 空きが分からない
    (16, 64000, 3, 3), (1, 64000, 50, 1), (16, 64000, 0, 1),
])
def test_本数は_コアと_メモリーの空きと_冊の数の_いちばん小さいもの(monkeypatch, cpus, free, books, want):
    monkeypatch.delenv(BP.ENV)
    assert BP.workers(books, cpus=cpus, free_mb=free) == want


@needs_fork
def test_本数を環境変数で決められる_おかしな値は_1_本(monkeypatch):
    for v, want in (("1", 1), ("3", 3), ("0", 1), ("たくさん", 1)):
        monkeypatch.setenv(BP.ENV, v)
        assert BP.workers(50, cpus=16, free_mb=64000) == want
    monkeypatch.setenv(BP.ENV, "9")
    assert BP.workers(2, cpus=16, free_mb=64000) == 2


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
