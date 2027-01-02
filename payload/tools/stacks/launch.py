"""launch — 部品の入口（script/gn/<部品>/）を走らせる、ただ 1 つの所。道具・守り・試験は、どれもここを通す。標準の部品だけで書く（守りの hooks も使う）。

  from stacks import launch
  got = launch.run(root, c.data, "test", [結果のフォルダ], values=接続の値, seconds=600)     # 終わる入口。got.ok・got.code・got.out・got.why
  p = launch.start(root, c.data, "start", values=接続の値, stdout=記録, hold=True)          # 常駐する入口。止めるのは launch.stop(p)

- 入口は、定義の entry の名前（test など）か、リポジトリの直下からの場所（generated の command）で指す
- 渡す環境変数は KEPT（動くのに要る物）と、定義の env.pass に書いた名前と、values（道具が決めた値）だけ。手元の接続の設定や鍵は、数え上げなくても渡らない
- values は、起こす・打つたびに作って渡す（始めに写し取ると、DB を起こし直した後に古い番号を渡す）
- 走らせた組は、終わった後も組ごと止める。時間と出力の大きさに上限がある
"""
from __future__ import annotations

import codecs
import contextlib
import dataclasses
import os
import pathlib
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time

OUTPUT = 50 << 20                                                   # 受ける出力の上限（文字の並びの大きさ）。超えたら止める
GRACE = 5                                                           # 止める合図を送ってから、止め切るまでの秒
PROXY = ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY")
KEPT = frozenset(("PATH", "HOME", "USER", "SHELL", "LANG", "TZ", "TMPDIR", "CI", *PROXY, *map(str.lower, PROXY),
                  "SSL_CERT_FILE", "SSL_CERT_DIR", "CURL_CA_BUNDLE", "REQUESTS_CA_BUNDLE", "NODE_EXTRA_CA_CERTS"))
# 機械と汎用版が使う名前。定義の env.pass にも、DB のファイルの接続の値にも書けない
TAKEN = re.compile(r"(?:GITHUB|RUNNER|ACTIONS|GN|GROWTHNOW|HARNESS|COMPOSE|DOCKER|LD|LC|GIT|CI)_.*|IFS|ENV|BASH_ENV")
NAME = re.compile(r"[A-Z][A-Z0-9_]*")
TARGET = re.compile(r"HOST|ADDR|SERVER|PORT|URL|URI|DSN|DATABASE|DB_|SERVICE|SOCKET|ENDPOINT|^PG|^MYSQL")     # つなぐ先になり得る名前
SECRET = re.compile(r"TOKEN|SECRET|KEY|PASS|PWD")


class CannotStart(Exception):
    """入口を走らせられない。"""


@dataclasses.dataclass(frozen=True)
class Done:
    """終わる入口を走らせた結果。"""
    code: int | None           # 終了コード。走らせられない・時間切れ・出力が多すぎるときは None
    out: str                   # 出力。split でなければ、誤りの側の出力も順のまま入る
    err: str
    why: str                   # うまくいかなかった訳と、渡さなかった環境変数の名前。うまくいけば空
    started: bool = True

    @property
    def ok(self) -> bool:
        return self.code == 0


# ---------------------------------------------------------------- 環境変数
def taken(name: str) -> bool:
    return name in KEPT or bool(TAKEN.fullmatch(name))


def pass_error(name) -> str | None:
    """定義の env.pass に書けない名前の理由。書けるなら None。"""
    if not isinstance(name, str) or not NAME.fullmatch(name):
        return "大文字の英字から始まる英数字と _ で書く"
    if taken(name):
        return "機械と汎用版が使う名前（動くのに要る物は、書かなくても渡る）"
    if TARGET.search(name):
        return "つなぐ先になり得る名前。接続の値は、DB のファイルの x-env から道具が渡す"
    return "鍵になり得る名前。部品の試験に、本物の鍵を渡さない" if SECRET.search(name) else None


def _passes(name: str, part: dict) -> bool:
    return name in KEPT or bool(re.fullmatch(r"LC_[A-Z]+", name)) or name in ((part.get("env") or {}).get("pass") or ())


def child_env(part: dict, values: dict[str, str] | None = None) -> dict[str, str]:
    """入口に渡す環境変数。part は定義の部品の中身（c.data）。"""
    return {**{k: v for k, v in os.environ.items() if _passes(k, part)}, **(values or {})}


def _left_out(part: dict, values: dict[str, str] | None) -> str:
    names = sorted(k for k in os.environ if not _passes(k, part) and k not in (values or {}))
    return f"入口に渡さなかった環境変数（要る物は、定義の env.pass に名前を書く）: {'・'.join(names)}" if names else ""


# ---------------------------------------------------------------- 走らせる
def _named(part: dict, entry: str) -> tuple[str, str]:
    """(入口の場所, 知らせに出す名前)。"""
    return (part.get("entry") or {}).get(entry, entry), f"部品 {part.get('id')} の {entry}"


def start(root: pathlib.Path, part: dict, entry: str, args=(), *, values: dict[str, str] | None = None, stdout=None, stderr=None, hold: bool = False) -> subprocess.Popen:
    """入口を、自分の組で起こす。止めるのは呼んだ側で、stop を使う。hold は、起こした側が急に止められても部品を残さない見張りを付ける。"""
    path, what = _named(part, entry)
    command = [str(pathlib.Path(root) / path), *args]
    try:
        if hold:
            os.stat(command[0])
            if not os.access(command[0], os.X_OK):
                raise PermissionError(13, "実行の印が無い")
            with open(command[0], "rb") as f:
                if f.readline(200).endswith(b"\r\n"):
                    raise OSError(8, "1 行目の終わりが CRLF")
            command = [sys.executable, str(pathlib.Path(__file__).resolve()), "hold", str(GRACE), *command]
        return subprocess.Popen(command, cwd=root, env=child_env(part, values), start_new_session=True, stdin=subprocess.PIPE if hold else subprocess.DEVNULL,
                                stdout=stdout, stderr=stderr)
    except OSError as e:
        raise CannotStart(f"{what}（{path}）を走らせられない: {e.strerror or e}。実行の印（git update-index --chmod=+x）と、1 行目の #! に書いた道具と、"
                          "行の終わりが CRLF でない事を見る") from None


def run(root: pathlib.Path, part: dict, entry: str, args=(), *, seconds: float, values: dict[str, str] | None = None, split: bool = False, show: bool = False) -> Done:
    """終わる入口を 1 回走らせる。split は誤りの側の出力を分けて受け、show は走りながら出力を見せる。"""
    what, why = _named(part, entry)[1], ""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:     # 管で受けると、入口が残した子が握っている間、待ち続ける
        try:
            p = start(root, part, entry, args, values=values, stdout=out, stderr=err if split else subprocess.STDOUT)
        except CannotStart as e:
            return Done(None, "", "", str(e), started=False)
        tell = _Teller(out.fileno()) if show else lambda: None
        try:
            limit, code = time.monotonic() + seconds, None
            while code is None and not why:
                with contextlib.suppress(subprocess.TimeoutExpired):
                    code = p.wait(0.05)
                tell()
                if code is None and time.monotonic() > limit:
                    why = f"{what} が {seconds:g} 秒で終わらない"
                elif max(_size(out), _size(err)) > OUTPUT:
                    why, code = f"{what} の出力が多すぎる（上限 {OUTPUT} バイト）", None
        finally:
            _kill(p)
        tell()
        texts = [_read(f) for f in (out, err)]
    if code:
        why = f"{what} が {code} で終わった"
    return Done(code, *texts, "\n".join(filter(None, [why, _left_out(part, values)])) if why else "")


def _size(f) -> int:
    return os.fstat(f.fileno()).st_size


def _read(f) -> str:
    """終わりの上限の分。読む位置は入口と分け合っているので、動かさない読み方をする。"""
    size = _size(f)
    return os.pread(f.fileno(), OUTPUT, max(0, size - OUTPUT)).decode("utf-8", "replace")


class _Teller:
    """書かれた分だけを、今の標準出力に写す。"""

    def __init__(self, fd: int):
        self.fd, self.at, self.decoder = fd, 0, codecs.getincrementaldecoder("utf-8")("replace")

    def __call__(self) -> None:
        while data := os.pread(self.fd, 1 << 16, self.at):
            self.at += len(data)
            sys.stdout.write(self.decoder.decode(data))
            sys.stdout.flush()
            if self.at > OUTPUT:
                return


# ---------------------------------------------------------------- 止める
def _kill(p: subprocess.Popen) -> None:
    """組に残った子まで、すぐに止め切る。"""
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(p.pid, signal.SIGKILL)
    p.wait()


def _alive(group: int) -> bool:
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def end(group: int, reap=lambda: None, grace: float | None = None) -> None:
    """組に止める合図を送り、grace 秒で終わらなければ止め切る。reap は、終わった子を片付ける関数（Popen の poll）。"""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        with contextlib.suppress(ProcessLookupError):
            os.killpg(group, sig)
        limit = time.monotonic() + (GRACE if grace is None else grace)
        while time.monotonic() < limit:
            reap()
            if not _alive(group):
                return
            time.sleep(0.05)


def stop(p: subprocess.Popen) -> None:
    """start で起こした入口を、組ごと止める。"""
    if p.stdin:                                                     # 見張り（hold）が、管が閉じたのを見て止める
        with contextlib.suppress(OSError):
            p.stdin.close()
        with contextlib.suppress(subprocess.TimeoutExpired):
            p.wait(GRACE * 3)
    if p.poll() is None or _alive(p.pid):
        end(p.pid, p.poll)
    p.wait()


def _hold(grace: float, command: list[str]) -> int:
    """入口を走らせ、標準入力が閉じたら組ごと止める。起こした側は、管を持っているだけでよい。環境変数は、start が選んだ物だけが来ている。"""
    p = subprocess.Popen(command, stdin=subprocess.DEVNULL, start_new_session=True)
    closed = threading.Event()

    def watch() -> None:
        while os.read(0, 1024):                                     # sys.stdin で読むと、終わるときに読みかけの鍵で異常終了する
            pass
        closed.set()

    threading.Thread(target=watch, daemon=True).start()
    while p.poll() is None and not closed.wait(0.1):
        pass
    end(p.pid, p.poll, grace)
    return p.wait()


if __name__ == "__main__":
    if sys.argv[1:2] != ["hold"]:
        sys.exit("launch は道具から使う。手で打つ命令は無い")
    sys.exit(_hold(float(sys.argv[2]), sys.argv[3:]))
