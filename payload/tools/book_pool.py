"""book_pool — 冊ごとの処理を、処理（プロセス）を枝分かれさせて並べて回す。tools/render.py が使う。

    import book_pool
    book_pool.run(work, items, book_pool.workers(len(items)), weight=重さ)   # [work(x) for x in items] と同じ答え

- 1 冊ごとに新しく枝分かれする。どの冊も、始まりに読み込んだ物をそのまま見て、ほかの冊が覚えた値を見ない（回す順で答えが変わらない）
- 本数は、上限（LIMIT）・コアの数・メモリーの空き・冊の数のいちばん小さいもの。WSL では Windows の空きも見る。
  空きが分からない・足りない・枝分かれできない環境（Windows・macOS）では 1 本
- 途中で落ちた冊・枝分かれの失敗（メモリーが足りないときなど）があれば、並べるのをやめ、残りと合わせて 1 本でやり直す
- 親が止まると（Ctrl-C・SIGTERM・SIGKILL）、冊の処理も終わる。親のいない処理が成果物を書き続けない
- RENDER_JOBS=本数 で決められる（1 なら並べない。上限より多くもできる）
"""
from __future__ import annotations

import ctypes
import multiprocessing
import os
import pathlib
import pickle
import signal
import subprocess
import sys
import threading
from multiprocessing import connection

import source_yaml

ENV = "RENDER_JOBS"
LAST_SECONDS = 10   # 答えを受け取った後、その処理が終わるのを待つ秒。過ぎたら止める（答えはもう受け取ってある）
LIMIT = 4           # 人が本数を決めないときの上限。ほかの作業と同時に使う PC で、コアの数だけ起こさない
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


def wsl() -> bool:
    try:
        return "microsoft" in pathlib.Path("/proc/sys/kernel/osrelease").read_text().lower()
    except OSError:
        return False


def windows_free_mb() -> int | None:
    """WSL から見た Windows のメモリーの空き（MB）。分からなければ None。"""
    ask = ["powershell.exe", "-NoProfile", "-Command", "(Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory"]
    try:
        r = subprocess.run(ask, capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL)
        return int(r.stdout.strip()) // 1024 if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def workers(books: int, cpus: int | None = None, free_mb: int | None = -1) -> int:
    """並べる本数。"""
    if not can_fork():
        return 1
    asked = os.environ.get(ENV, "").strip()
    if asked:
        if not asked.isdecimal() or int(asked) < 1:
            print(f"  {ENV}={asked} は本数として読めないので、1 本で作る（1 以上の数を書く）", file=sys.stderr)
            return 1
        return max(1, min(int(asked), books))
    most = min(LIMIT, cpus or len(os.sched_getaffinity(0)), books)
    if most < 2:
        return 1
    free = globals()["free_mb"]() if free_mb == -1 else free_mb
    if free_mb == -1 and free and wsl():   # WSL の中の空きが多くても、Windows の空きが尽きると PC ごと止まる
        free = min(free, windows_free_mb() or 0)
    return max(1, min(most, (free - RESERVE_MB) // BOOK_MB if free else 1))


def _follow(parent: int) -> None:
    """親が止まったら、この処理も OS が止めるようにする（SIGTERM・SIGKILL では、親の片付けの文が動かない）。"""
    set_death_signal = 1   # PR_SET_PDEATHSIG
    if ctypes.CDLL(None, use_errno=True).prctl(set_death_signal, signal.SIGKILL, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "親が止まったときに終わる設定ができない")
    if os.getppid() != parent:   # 設定する前に親が止まっていた
        os._exit(1)


def _child(work, item, pipe, parent: int, not_mine: list) -> None:
    for x in not_mine:   # 受け口を持ったままだと、親が止まっても書き込みが失敗せず、待ち続ける
        x.close()
    try:
        _follow(parent)
        pipe.send((True, work(item)))
    except BaseException as ex:   # noqa: BLE001  冊の中の失敗は、親がやり直してそのままの例外で出す
        pipe.send((False, f"{type(ex).__name__}: {ex}"))
    finally:
        pipe.close()


def _end(p) -> None:
    """答えを受け取った（か、口が閉じた）処理の終わりを見届ける。冊の中で動かした物が残って終わらなければ止める。"""
    p.join(LAST_SECONDS)
    if p.is_alive():
        p.kill()
        p.join()


def _ended(code: int | None) -> str:
    """答えを出さずに落ちた処理の終わり方。"""
    if code is not None and code < 0:
        sig = signal.Signals(-code).name
        return f"{sig} で止められた" + ("。メモリーが足りないときに OS が止めることがある" if sig == "SIGKILL" else "")
    return f"終わりの値 {code}"


def run(work, items, jobs: int, weight=None, name=str, fell: list | None = None) -> list:
    """work を items の 1 つずつに回し、渡した順の答えを返す。weight は重さ（大きい物から始める）。name は知らせに出す名前。
    fell を渡すと、途中から 1 本でやり直したときに、そのわけを足す。
    work の答えは、処理の間で渡せる物（文字・数・一覧・表）にする。"""
    items = list(items)
    if jobs < 2 or len(items) < 2:
        return [work(x) for x in items]
    ctx, me = multiprocessing.get_context("fork"), os.getpid()
    waiting = sorted(range(len(items)), key=lambda i: -weight(items[i])) if weight else list(range(len(items)))
    done: dict[int, object] = {}
    going: dict = {}   # 答えの口 → (番号, 処理)
    why = ""           # 並べるのをやめたわけ（最初の 1 つ）
    try:
        while going or (waiting and not why):
            while waiting and not why and len(going) < jobs:
                i = waiting[0]
                sys.stdout.flush()
                sys.stderr.flush()
                ends = ()
                try:
                    here, there = ends = ctx.Pipe(duplex=False)
                    p = ctx.Process(target=_child, args=(work, items[i], there, me, [here, *going]), daemon=True)   # 親が例外で終わるときも残さない
                    p.start()
                except OSError as ex:   # メモリーか、開けるファイルの数が足りない
                    for x in ends:
                        x.close()
                    why = f"{name(items[i])} の処理を起こせない: {ex}"
                    break
                going[here] = (i, p)
                there.close()
                waiting.pop(0)
            if not going:   # 1 つも起こせなかった。待つ相手がいないまま待つと、いつまでも終わらない
                break
            for pipe in connection.wait(list(going)):
                i, p = going[pipe]
                try:
                    ok, value = pipe.recv()
                except (EOFError, OSError, pickle.UnpicklingError):   # 答えを出さずに落ちた・渡す途中で落ちた
                    ok, value = False, ""
                _end(p)
                del going[pipe]   # 終わりまで済んでから外す（途中で止められても、下の片付けから漏れない）
                pipe.close()
                if ok:
                    done[i] = value
                else:
                    why = why or f"{name(items[i])} が途中で落ちた: {value or _ended(p.exitcode)}"
    finally:
        for _, p in going.values():   # 途中でやめたとき（Ctrl-C など）に、起こした処理を残さない
            p.kill()
        for pipe, (_, p) in going.items():
            p.join()
            pipe.close()
    if why:
        if fell is not None:
            fell.append(why)
        print(f"  並べて作るのをやめ、残り {len(items) - len(done)} 冊を 1 本でやり直す（{why}）", file=sys.stderr)
    return [done[i] if i in done else work(x) for i, x in enumerate(items)]
