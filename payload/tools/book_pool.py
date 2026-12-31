"""book_pool — 冊ごとの処理を、処理（プロセス）を枝分かれさせて並べて回す。tools/render.py が使う。

    import book_pool
    book_pool.run(work, items, book_pool.workers(len(items)), weight=重さ)   # [work(x) for x in items] と同じ答え

- 1 冊ごとに新しく枝分かれする。どの冊も、始まりに読み込んだ物をそのまま見て、ほかの冊が覚えた値を見ない（回す順で答えが変わらない）
- 本数は、コアの数・メモリーの空き・冊の数のいちばん小さいもの。空きが分からない・足りない・枝分かれできない環境（Windows・macOS）では 1 本
- 途中で落ちた冊（メモリーが足りずに OS が止めた など）があれば、並べるのをやめ、残りと合わせて 1 本でやり直す
- RENDER_JOBS=本数 で決められる（1 なら並べない）
"""
from __future__ import annotations

import multiprocessing
import os
import pathlib
import sys
import threading
from multiprocessing import connection

import source_yaml

ENV = "RENDER_JOBS"
BOOK_MB = 410 + source_yaml.KEEP_BYTES // 2 ** 20   # 1 本が使う量の見込み（実測の最大 273 MB の 1.5 倍＋読んだ原本を覚える上限）
RESERVE_MB = 1500   # 残しておく空き（親の処理と、同じ PC のほかの道具の分）


def alone() -> bool:
    """ほかのスレッドが動いていないか（動いている間に枝分かれすると、そのスレッドが持っていた錠が開かないまま残る）。"""
    return threading.active_count() == 1


def can_fork() -> bool:
    """枝分かれしてよいか。macOS は枝分かれの後に字体などの部品が落ちることがあるので使わない。"""
    return sys.platform.startswith("linux") and alone()


def _number(path: pathlib.Path) -> int | None:
    try:
        return int(path.read_text().strip())
    except (OSError, ValueError):   # 無い・上限なし（max）
        return None


def free_mb(meminfo=pathlib.Path("/proc/meminfo"), group=pathlib.Path("/sys/fs/cgroup")) -> int | None:
    """メモリーの空き（MB）。入れ物（コンテナ）の上限があれば、その残りと比べて小さい方。分からなければ None。"""
    try:
        free = next(int(x.split()[1]) // 1024 for x in meminfo.read_text().splitlines() if x.startswith("MemAvailable:"))
    except (OSError, StopIteration, ValueError, IndexError):
        return None
    limit, used = _number(group / "memory.max"), _number(group / "memory.current")
    return min(free, max(limit - used, 0) // 2 ** 20) if limit is not None and used is not None else free


def workers(books: int, cpus: int | None = None, free_mb: int | None = -1) -> int:
    """並べる本数。"""
    if not can_fork():
        return 1
    asked = os.environ.get(ENV, "").strip()
    if asked:
        return max(1, min(int(asked), books)) if asked.isdecimal() else 1
    cpus = cpus or len(os.sched_getaffinity(0))
    free = globals()["free_mb"]() if free_mb == -1 else free_mb
    return max(1, min(cpus, books, (free - RESERVE_MB) // BOOK_MB if free else 1))


def _child(work, item, pipe) -> None:
    try:
        pipe.send((True, work(item)))
    except BaseException as ex:   # noqa: BLE001  冊の中の失敗は、親がやり直してそのままの例外で出す
        pipe.send((False, f"{type(ex).__name__}: {ex}"))
    finally:
        pipe.close()


def run(work, items, jobs: int, weight=None) -> list:
    """work を items の 1 つずつに回し、渡した順の答えを返す。weight は重さ（大きい物から始める）。
    work の答えは、処理の間で渡せる物（文字・数・一覧・表）にする。"""
    items = list(items)
    if jobs < 2 or len(items) < 2:
        return [work(x) for x in items]
    ctx = multiprocessing.get_context("fork")
    waiting = sorted(range(len(items)), key=lambda i: -weight(items[i])) if weight else list(range(len(items)))
    done: dict[int, object] = {}
    going: dict = {}   # 答えの口 → (番号, 処理)
    broken = False
    try:
        while going or (waiting and not broken):
            while waiting and not broken and len(going) < jobs:
                i = waiting.pop(0)
                here, there = ctx.Pipe(duplex=False)
                sys.stdout.flush()
                sys.stderr.flush()
                p = ctx.Process(target=_child, args=(work, items[i], there))
                p.start()
                there.close()
                going[here] = (i, p)
            for pipe in connection.wait(list(going)):
                i, p = going.pop(pipe)
                try:
                    ok, value = pipe.recv()
                except EOFError:   # 答えを出さずに落ちた
                    ok, value = False, ""
                pipe.close()
                p.join()
                if ok:
                    done[i] = value
                else:
                    broken = True
                    print(f"  並べて作るのをやめ、残り {len(items) - len(done) - len(going)} 冊を 1 本でやり直す"
                          f"（途中で落ちた: {value or f'終わりの値 {p.exitcode}'}）", file=sys.stderr)
    finally:
        for _, p in going.values():   # 途中でやめたとき（Ctrl-C など）に、起こした処理を残さない
            p.terminate()
            p.join()
    return [done[i] if i in done else work(x) for i, x in enumerate(items)]
