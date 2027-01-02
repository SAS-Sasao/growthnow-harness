"""部品を入口から起こし、外（HTTP とコマンド）から叩く。シナリオの手順が、部品の技術を知らずに動きを確かめるための部品。

手順からは fixture の outside で使う（使い方と起こす順は、汎用版の手引き「作り方の定義」の「シナリオを外から叩く」）。
画面の試験の前には、次の命令で起こす。
  up [--check]    組み立て → DB の初期化 → 起動 → 見本データ。起こしたまま終わる。--check は、起こし方があるかだけを見る
  down            up が起こした部品だけを止める
  url <部品>      部品の URL の頭を出す

落ち方は 2 つに分ける。StackError は環境か入口の誤り、Unimplemented は応答か出力に未実装の印がある。
"""
from __future__ import annotations

import argparse
import ast
import contextlib
import dataclasses
import fcntl
import functools
import hashlib
import http.client
import importlib.util
import json as _json
import os
import pathlib
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
from stacks import definition as D  # noqa: E402

ROOT = HERE.parents[2]
SELF = f"{D.COMPILE.rpartition('/')[0]}/{HERE.name}"     # 知らせに書く命令の頭
WAIT = 120           # 秒。起こしてから alive の応答を待つ上限
GRACE = 15           # 秒。止める合図から、止め切るまで。入れ物（コンテナ）を前に出たまま動かす入口は、片付けに 10 秒かかることがある
LIMIT = 600          # 秒。入口 1 回の上限（定義の timeout が無いとき）
BODY = 50 << 20      # 応答の本文の上限
HIDDEN = ("PYTEST_", "GITHUB_", "GH_", "ACTIONS_")       # 部品に渡さない環境変数の頭。試験と CI の道具の物（鍵を含む）
LOGS = "out/nightly/app"                                 # up が起こした部品の記録。毎晩の実行が、落ちたときに out/nightly を残す
RECORD = "up.json"
# 鍵の置き場所。作業場所が違っても同じ所を見るように、変えられる TMPDIR は使わない
LOCKS = pathlib.Path("/tmp" if os.path.isdir("/tmp") else tempfile.gettempdir()) / f"growthnow-stack-{os.getuid()}"
RELAYS = ("docker-proxy", "rootlesskit", "rootlessport", "slirp4netns", "pasta", "conmon", "gvproxy", "com.docker.backe")     # 入れ物の番号を中継するプロセス


class StackError(Exception):
    """環境か入口の誤り。実装の前の赤とは数えない。"""


class Unimplemented(AssertionError):
    """応答か出力に、定義の red.marker の印がある。"""


# ---------------------------------------------------------------- プロセス
def child_env(values: dict[str, str]) -> dict[str, str]:
    """部品に渡す環境変数。試験の道具の名前（結果の置き場所など）は、実装から見えないように除く。values は DB の接続の値で、手元の設定より勝つ。"""
    from stacks.stack import INNER_NAMES
    env = {k: v for k, v in os.environ.items() if k not in INNER_NAMES and not k.startswith(HIDDEN)}
    for k in [k for k in env if k == "PYTHONPATH"]:
        rest = [p for p in env.pop(k).split(os.pathsep) if p and pathlib.Path(p).resolve() != HERE.parents[1]]
        env |= {k: os.pathsep.join(rest)} if rest else {}
    return {**env, **values}


def _alive(group: int) -> bool:
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def end(group: int, reap=lambda: None) -> None:
    """プロセスの組に止める合図を送り、GRACE 秒で終わらなければ止め切る。reap は、終わった子を片付ける関数。"""
    for sig, seconds in ((signal.SIGTERM, GRACE), (signal.SIGKILL, GRACE)):
        with contextlib.suppress(ProcessLookupError):
            os.killpg(group, sig)
        limit = time.monotonic() + seconds
        while time.monotonic() < limit:
            reap()
            if not _alive(group):
                return
            time.sleep(0.05)


def _hold(keep: bool, command: list[str]) -> int:
    """入口を走らせ、止める合図か、標準入力が閉じたら組ごと止める。入口が先に終わっても、残った子を止める。
    標準入力は、起こした側が SIGKILL で止められても部品を残さないための物で、keep（起こしたまま終わる up）では見ない。鍵は、この見張りが終わるまで持つ。"""
    closed = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: closed.set())
    p = subprocess.Popen(command, stdin=subprocess.DEVNULL, start_new_session=True)

    def watch() -> None:
        while os.read(0, 1024):                            # sys.stdin で読むと、終わるときに読みかけの鍵で異常終了する
            pass
        closed.set()

    if not keep:
        threading.Thread(target=watch, daemon=True).start()
    while p.poll() is None and not closed.wait(0.1):
        pass
    end(p.pid, p.poll)
    return p.wait()


# ---------------------------------------------------------------- 番号（ポート）と鍵
def taken(port: int) -> bool:
    """番号に、答える相手がいるか。"""
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _look(port: int) -> str:
    return f"ss -ltnp 'sport = :{port}' で相手を見る"


class Locks:
    """案件の根と番号の鍵。取れなければ待たずに止まる。持つプロセスが落ちれば OS が外す。"""

    def __init__(self, root: pathlib.Path, ports: list[int]):
        self.root, self.held = root, []
        self.names = {f"root-{hashlib.sha256(str(root).encode()).hexdigest()[:16]}": "この案件", **{f"port-{p}": f"番号 {p}" for p in sorted(ports)}}

    def take(self) -> None:
        LOCKS.mkdir(mode=0o700, exist_ok=True)
        if LOCKS.is_symlink() or LOCKS.stat().st_uid != os.getuid():
            raise StackError(f"鍵の置き場所 {LOCKS} が、ほかの利用者の物になっている")
        for name, what in self.names.items():
            fd = os.open(LOCKS / name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                who = os.read(fd, 1000).decode("utf-8", errors="replace").strip()
                os.close(fd)
                self.release()
                raise StackError(f"{what} は、ほかの実行が使っている（{who}）。終わるのを待つ。up で起こした物なら、そこで {SELF} down を打つ") from None
            self.held.append(fd)
            os.ftruncate(fd, 0)
            os.write(fd, f"プロセス {os.getpid()}・{self.root}".encode())

    def release(self) -> None:
        while self.held:
            os.close(self.held.pop())


def _stat(pid: int) -> list[str]:
    """プロセスの状態（0 = 状態・1 = 親・3 = まとまり（session）の頭・19 = 始まった時刻）。無ければ空。"""
    try:
        return pathlib.Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()
    except OSError:
        return []


def listeners(port: int) -> list[int] | None:
    """127.0.0.1 の番号への要求を受けるプロセス。調べられなければ None（/proc が無い・ほかの利用者の物）。"""
    local = f"{int.from_bytes(socket.inet_aton('127.0.0.1'), sys.byteorder):08X}"
    mapped = f"{0:016X}{int.from_bytes(bytes(2) + bytes([255, 255]), sys.byteorder):08X}{local}"
    sockets: dict[str, set[str]] = {}
    for name in ("tcp", "tcp6"):
        with contextlib.suppress(OSError):
            for line in pathlib.Path("/proc/net", name).read_text().splitlines()[1:]:
                row = line.split()
                at, _, number = row[1].partition(":")
                if row[3] == "0A" and int(number, 16) == port:
                    sockets.setdefault(at, set()).add(f"socket:[{row[9]}]")
    # 宛て先の細かい方が要求を受ける
    want = next((w for group in ((local, mapped), ("0" * 8,), ("0" * 32,)) if (w := set().union(*(sockets.get(at, ()) for at in group)))), set())
    found, seen = [], set()
    for d in pathlib.Path("/proc").glob("[0-9]*"):
        with contextlib.suppress(OSError):
            if mine := want & {os.readlink(f.path) for f in os.scandir(d / "fd")}:
                found.append(int(d.name))
                seen |= mine
    return found if want and seen == want else None


def _under(pid: int, top: int) -> bool:
    """pid が top の子孫か、top の子孫が頭のまとまりの中か。"""
    for start in (pid, int((_stat(pid) or [0] * 4)[3])):
        while start > 1:
            if start == top:
                return True
            start = int((_stat(start) or [0, 0])[1])
    return False


def _tail(path: pathlib.Path, lines: int = 20) -> str:
    text = path.read_text(encoding="utf-8", errors="replace").strip() if path.is_file() else ""
    return "\n".join(text.splitlines()[-lines:])


def _why(head: str, log: pathlib.Path) -> StackError:
    """1 行目だけを読む道具があるので、出力の最後の行を 1 行目に入れる。"""
    tail = _tail(log)
    return StackError(f"{head}: {tail.splitlines()[-1]}\n--- 出力の終わり\n{tail}" if tail else f"{head}（出力は無い）")


@dataclasses.dataclass(frozen=True)
class Result:
    """終わる部品を走らせた結果。ok は、終了コードが定義の alive.exit と同じか。"""
    code: int
    out: str
    err: str
    ok: bool


@dataclasses.dataclass(frozen=True)
class Reply:
    """常駐する部品の応答。"""
    status: int
    headers: http.client.HTTPMessage
    body: bytes

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self):
        try:
            return _json.loads(self.body)
        except ValueError:
            raise AssertionError(f"応答が JSON でない（{self.status}）: {self.text[:200]}") from None


def _http(base: str, method: str, path: str, body: bytes | None = None, headers: dict | None = None, timeout: float = 30) -> Reply:
    """転送を追わず、プロキシも通らない（標準の urlopen は両方をする）。"""
    at = urllib.parse.urlsplit(base)
    link = http.client.HTTPConnection(at.hostname, at.port, timeout=timeout)
    try:
        link.request(method, urllib.parse.quote(path, safe="%/:=&?~+!$,;'@()*"), body, headers or {})
        r, body, limit = link.getresponse(), bytearray(), time.monotonic() + timeout
        while piece := r.read1(1 << 16):                   # timeout は 1 回の読みの上限なので、少しずつ送り続ける応答は全体の時間で切る
            body += piece
            if len(body) > BODY:
                raise http.client.HTTPException(f"本文が {BODY >> 20} MB を超えた")
            if time.monotonic() > limit:
                raise TimeoutError(f"本文が {timeout} 秒で終わらない")
        if r.length:                                       # read1 は、途中で切れた本文を黙って返す
            raise http.client.IncompleteRead(bytes(body), r.length)
        return Reply(r.status, r.headers, bytes(body))
    finally:
        link.close()


# ---------------------------------------------------------------- 部品
class Part:
    """定義の部品 1 つ。入口を打つ所。"""

    def __init__(self, root: pathlib.Path, component: D.Component, logs: pathlib.Path, values):
        self.root, self.id, self.data, self.logs, self.values = root, component.id, component.data, logs, values
        self.entry = self.data.get("entry") or {}
        self.proc: subprocess.Popen | None = None

    @property
    def url(self) -> str | None:
        """URL の頭。終わる部品には無い。"""
        url = (self.data.get("alive") or {}).get("url")
        return "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(url)) if url else None

    @property
    def port(self) -> int:
        return urllib.parse.urlsplit(self.url).port

    @property
    def log(self) -> pathlib.Path:
        return self.logs / f"{self.id}.log"

    def seek(self, text: str) -> None:
        marks = (self.data.get("red") or {}).get("marker") or []
        if found := next((m for m in ([marks] if isinstance(marks, str) else marks) if m in text), None):
            raise Unimplemented(f"部品 {self.id} はまだ無い（{found}）")

    def call(self, name: str, *args, input: str | None = None) -> tuple[int, pathlib.Path, pathlib.Path]:
        """入口を最後まで走らせる。出力はファイルに受ける（裏に残った子が管を握っても、待ち続けない）。"""
        out, err = (self.logs / f"{self.id}.{name}.{k}" for k in ("out", "err"))
        limit = self.data.get("timeout") or LIMIT
        with open(out, "wb") as o, open(err, "wb") as e, tempfile.TemporaryFile() as i:
            i.write((input or "").encode("utf-8"))
            i.seek(0)
            p = self._popen([str(self.root / self.entry[name]), *map(str, args)], stdin=i, stdout=o, stderr=e)
            try:
                return p.wait(limit), out, err
            except subprocess.TimeoutExpired:
                raise StackError(f"部品 {self.id} の {name} が {limit} 秒で終わらない") from None
            finally:
                end(p.pid, p.poll)                         # 正常に終わった後も、裏に残った子を止める

    def must(self, name: str) -> None:
        """入口があれば走らせ、落ちたら止まる。"""
        if not self.entry.get(name):
            return
        code, out, err = self.call(name)
        if code:
            raise _why(f"部品 {self.id} の {name} が終了コード {code} で落ちた", err if _tail(err) else out)

    def _popen(self, command: list[str], **kw) -> subprocess.Popen:
        try:
            return subprocess.Popen(command, cwd=self.root, env=child_env(self.values()), start_new_session=True, **kw)
        except OSError as e:
            raise StackError(f"部品 {self.id} の入口 {command[0]} を走らせられない（{e.strerror}。1 行目の #! と実行の印を見る）") from None

    def free(self) -> None:
        if taken(self.port):
            raise StackError(f"部品 {self.id} の番号 {self.port} は、ほかのプロセスに使われている。前に起こした古いアプリを試さないように止めた"
                             f"（up で起こした物なら {SELF} down。ほかは {_look(self.port)}）")

    def start(self, keep: bool = False, locks=()) -> None:
        """常駐する部品を、見張り（hold）を通して起こす。keep は、起こした側が終わっても動かし続ける形。"""
        self.free()
        command = [sys.executable, str(HERE), "hold", "keep" if keep else "pipe", str(self.root / self.entry["start"])]
        with open(self.log, "wb") as log:
            self.proc = self._popen(command, stdout=log, stderr=log, stdin=subprocess.DEVNULL if keep else subprocess.PIPE, pass_fds=tuple(locks))

    def mine(self) -> None:
        """応えたのが、起こした物かを見る。"""
        found = listeners(self.port)
        others = [pid for pid in found or () if not _under(pid, self.proc.pid)]
        names = [pathlib.Path(f"/proc/{pid}/comm").read_text().strip() for pid in others if _stat(pid)]
        if found is None or others and all(n in RELAYS for n in names):
            print(f"部品 {self.id}: 番号 {self.port} を開いたプロセスを見分けられない（入れ物の中か、調べられない OS）。鍵だけで守る")
        elif others:
            what = " ".join(pathlib.Path(f"/proc/{others[0]}/cmdline").read_bytes().decode("utf-8", errors="replace").split("\0")).strip()
            raise StackError(f"番号 {self.port} に応えたのは、部品 {self.id} の起こした物でない（プロセス {others[0]}: {what}）。止めてから走らせ直す")

    def fallen(self) -> StackError | None:
        code = self.proc.poll() if self.proc else None
        hint = "。常駐する部品の start は、前に出たまま動かす" if code == 0 else ""
        return None if code is None else _why(f"部品 {self.id} が終了コード {code} で終わった{hint}", self.log)

    def wait(self, limit: float) -> None:
        """alive の応答が来るまで待つ。limit は time.monotonic() の時刻。"""
        alive, last = self.data["alive"], "応答が無い"
        while time.monotonic() < limit:
            if why := self.fallen():
                raise why
            try:
                got = _http(self.url, "GET", alive["url"].removeprefix(self.url), timeout=2).status
            except (OSError, http.client.HTTPException):
                last = "応答が無い"
            else:
                if got == alive["expect"]:
                    return self.mine()
                last = f"応答は {got}"
            time.sleep(0.1)
        raise _why(f"部品 {self.id} が {WAIT} 秒で起きない（{last}。{alive['url']} に {alive['expect']} を待った）", self.log)

    def lost(self) -> StackError | None:
        """シナリオの終わりに、まだ応えるか。応えた直後に落ちた物は、見張りが気づくまで少し待つ。"""
        if self.proc and not self.fallen():
            try:
                _http(self.url, "GET", self.data["alive"]["url"].removeprefix(self.url), timeout=2)
            except ConnectionError:
                with contextlib.suppress(subprocess.TimeoutExpired):
                    self.proc.wait(3)
                return self.fallen() or _why(f"部品 {self.id} が応えなくなった", self.log)
            except (OSError, http.client.HTTPException):
                pass                                       # 遅いだけの物は、落ちたと言わない
        return self.fallen()

    def stop(self) -> None:
        p, self.proc = self.proc, None
        if not p:
            return
        if p.stdin:                                        # 見張りが、管が閉じたのを見て組ごと止める
            p.stdin.close()
        else:
            p.terminate()
        p.wait(GRACE * 3)
        limit = time.monotonic() + 3
        while (held := taken(self.port)) and time.monotonic() < limit:
            time.sleep(0.1)
        if held:
            raise StackError(f"部品 {self.id} の番号 {self.port} が、止めた後も使われている。start が、別の組へ移る子を残している（止める合図が届かない）。"
                             f"{_look(self.port)}。止めてから、start を前に出たまま動く形にする")


class Apps:
    """案件の、起動の入口を持つ部品の全部。"""

    def __init__(self, root: pathlib.Path, logs: pathlib.Path | None = None):
        self.root = root.resolve()
        self._temp = None if logs else tempfile.TemporaryDirectory(prefix="stack-")
        self.logs = logs or pathlib.Path(self._temp.name)
        self.definition = D.load(self.root)
        self.all = {c.id: Part(self.root, c, self.logs, self.values) for c in self.definition.components}
        self.parts = {k: p for k, p in self.all.items() if p.entry.get("start")}
        self.residents = [p for p in self.parts.values() if p.url]
        self.locks = Locks(self.root, [p.port for p in self.residents])
        self.built, self.broken, self.unimplemented, self._peeked = False, None, None, {}
        if not self.parts:
            raise StackError(f"起動の入口（entry.start）を持つ部品が無い。{D.DEFINITION} に書く")

    # ---- DB。データを消す db_reset は、自分が起こした DB かを確かめる道具に任せ、ここからは打たない
    def _own_db(self) -> bool:
        return self.definition.own and any((p.data.get("env") or {}).get("services") and "bundle" not in p.data for p in self.all.values())

    @functools.cached_property
    def database(self):
        """DB を戻す道具。初めて要るときに作る（起こし方の確かめと url は、DB が無くても答える）。"""
        try:
            from stacks import environment
        except ImportError:
            raise StackError("DB を使う部品（env.services）があるが、DB をそろえて戻す道具 tools/stacks/environment が無い。汎用版を同期する") from None
        return self._ask(lambda: environment.Environment(self.root))

    @staticmethod
    def _ask(what):
        from stacks import environment
        try:
            return what()
        except (environment.Failed, environment.CannotRun) as e:
            raise StackError(f"DB をそろえられない: {e}") from None

    def values(self) -> dict[str, str]:
        """DB につなぐ値。番号は起こすたびに変わるので、打つたびに読む。"""
        return self._ask(lambda: dict(self.database.values)) if self._own_db() else {}

    # ---- 起こす・止める
    def open(self) -> None:
        """何かを変える前の確かめ。鍵を取り、番号の空きを見る。"""
        if self.locks.held:
            return
        if not self._own_db() and (bad := [f"{p.id} の {k}" for p in self.all.values() for k in ("db_reset", "seed") if p.entry.get(k)]):
            raise StackError(f"部品 {'・'.join(bad)} を打たない。道具が起こした DB（env.services）が無いので、手元の設定が指す別の DB に届くおそれがある")
        self.locks.take()
        for p in self.residents:
            p.free()

    def build(self) -> None:
        if not self.built:
            for p in self.parts.values():
                p.must("build")
            self.built = True

    def reset(self) -> None:
        if self._own_db():
            self._ask(self.database.reset)

    def start(self, keep: bool = False, started=lambda: None) -> None:
        for p in self.residents:
            p.start(keep, self.locks.held)
            started()
        limit = time.monotonic() + WAIT
        for p in self.residents:
            p.wait(limit)

    def stop(self) -> None:
        """全部を止める。止めきれない物があっても、ほかを止めてから言う。"""
        left = []
        for p in self.residents:
            try:
                p.stop()
            except StackError as e:
                left.append(str(e))
        self.locks.release()
        if left:
            raise StackError("\n".join(left))

    @contextlib.contextmanager
    def scenario(self, files=(), failed=lambda: True):
        """シナリオ 1 本。files は、その手順のファイル。failed は、手順が落ちたか（fixture が渡す。渡さなければ、知らせを飲み込んだかは見ない）。"""
        def refuse(who: str, inner: str) -> StackError:
            return StackError(f"{who} が、部品の中（{inner}）を import している。外から叩く手順は、部品の中を読まない")

        for f in files:
            if inner := self.peek(pathlib.Path(f)):
                raise refuse(pathlib.Path(f).relative_to(self.root).as_posix(), inner)
        if self.broken:                                    # 起きないと分かった物を、シナリオの数だけ待たない
            raise StackError(str(self.broken))
        if fallen := self._fallen():
            with contextlib.suppress(StackError):
                self.stop()
            raise StackError(f"前のシナリオの後に落ちていた。{fallen}")
        try:
            self.open()
            self.build()
            self.reset()
            if not all(p.proc for p in self.residents):
                self.start()
        except StackError as e:
            self.broken = e
            with contextlib.suppress(StackError):          # 初めの理由を言う
                self.stop()
            raise
        loaded, self.unimplemented = set(sys.modules), None
        try:
            yield self
        finally:
            if fallen := next((why for p in self.residents if (why := p.lost())), None):
                with contextlib.suppress(StackError):
                    self.stop()                            # 次のシナリオの前に起こし直す
        if fallen:
            raise fallen
        if self.unimplemented and not failed():
            raise StackError(f"手順が、未実装の知らせ（{self.unimplemented}）を except か raises で飲み込んだ。実装の前から通って見えるので、受けない形に直す")
        for name in set(sys.modules) - loaded:             # 文には見えない読み方（手伝いのファイルの先・名前を文字で渡す形）
            if inner := self._inner(pathlib.Path(getattr(sys.modules[name], "__file__", None) or "/")):
                raise refuse("手順", inner)

    def _fallen(self) -> StackError | None:
        return next((why for p in self.residents if (why := p.fallen())), None)

    def peek(self, path: pathlib.Path, step: bool = True) -> str | None:
        """手順のファイルと、そこから import する tests/ の下のファイルが import している、起動の入口を持つ部品の実装のファイル。"""
        if path not in self._peeked:
            self._peeked[path] = None                      # 互いに import するファイルで回り続けない
            found = list(self._imports(path, step))
            self._peeked[path] = next(filter(None, map(self._inner, found)), None) or \
                next((why for f in found if f.resolve().is_relative_to(self.root / "tests") and (why := self.peek(f.resolve(), False))), None)
        return self._peeked[path]

    def _imports(self, path: pathlib.Path, inner: bool):
        """path が import するファイル。標準の部品など、ファイルの無い物は出さない。inner は、関数の中も見るか（手伝いのファイルの関数は、呼ばれた時に見つける）。"""
        try:
            left, tree = [ast.parse(path.read_text(encoding="utf-8"))], []
        except (OSError, SyntaxError, UnicodeDecodeError):
            return
        while left:
            tree.append(at := left.pop())
            if inner or not isinstance(at, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                left += ast.iter_child_nodes(at)
        names, bases = [a.name for x in tree if isinstance(x, ast.Import) for a in x.names], []
        for x in tree:
            if isinstance(x, ast.ImportFrom):
                inside = [*([x.module] if x.module else []), *(f"{x.module}.{a.name}" if x.module else a.name for a in x.names)]
                if x.level:
                    bases += [path.parents[x.level - 1].joinpath(*n.split(".")) for n in inside if len(path.parents) >= x.level]
                else:
                    names += inside
            elif isinstance(x, ast.Call) and getattr(x.func, "attr", getattr(x.func, "id", "")) in ("import_module", "__import__") and x.args \
                    and isinstance(x.args[0], ast.Constant) and isinstance(x.args[0].value, str):
                names.append(x.args[0].value)
        for name in names:
            top, *rest = name.split(".")
            try:
                spec = importlib.util.find_spec(top)
            except (ImportError, ValueError):
                continue
            if spec and spec.origin and not rest:
                bases.append(pathlib.Path(spec.origin).with_suffix(""))
            bases += [pathlib.Path(base, *rest) for base in (spec and spec.submodule_search_locations or ())]
        for at in bases:
            yield from (f for f in (at.with_name(at.name + path.suffix), at / f"__init__{path.suffix}") if f.is_file())

    def _inner(self, path: pathlib.Path) -> str | None:
        """起動の入口を持つ部品の実装なら、案件の根からのパス。"""
        if not path.is_file() or not path.resolve().is_relative_to(self.root):
            return None
        rel = path.resolve().relative_to(self.root).as_posix()
        place = self.definition.place(rel)
        if place.component not in self.parts or place.kind not in ("source", "generated"):
            return None
        unseen = subprocess.run(["git", "check-ignore", "-q", rel], cwd=self.root, capture_output=True).returncode == 0     # 入れた部品の置き場所（.venv など）
        return None if unseen else rel

    # ---- 叩く
    def _seek(self, part: Part, text: str) -> None:
        try:
            part.seek(text)
        except Unimplemented as e:
            self.unimplemented = e
            raise

    def _resident(self, component: str | None) -> Part:
        names = [p.id for p in self.residents]
        if component is None and len(names) == 1:
            return self.residents[0]
        if component not in names:
            raise StackError(f"常駐する部品を component= で選ぶ（書いたのは {component or '無し'}。ある: {'・'.join(names) or '無い'}。部品: {'・'.join(self.parts)}）")
        return self.parts[component]

    def url(self, component: str | None = None) -> str:
        return self._resident(component).url

    def http(self, method: str, path: str, *, json=None, data: bytes | str | None = None, headers: dict | None = None, component: str | None = None,
             timeout: float = 30) -> Reply:
        part, headers = self._resident(component), dict(headers or {})
        if not path.startswith("/"):
            raise StackError(f"道筋は / から書く: {path}")
        if json is not None:
            data = _json.dumps(json, ensure_ascii=False)
            headers.setdefault("Content-Type", "application/json")
        try:
            reply = _http(part.url, method, path, data.encode("utf-8") if isinstance(data, str) else data, headers, timeout)
        except (OSError, http.client.HTTPException) as e:
            raise _why(f"部品 {part.id} が {method} {path} に応えない（{type(e).__name__}: {e}）", part.log) from None
        if reply.status not in (404, 405):                 # どの道筋にも印を返す骨組みだと、道筋の打ち間違いが未実装に見える
            self._seek(part, reply.text)
        return reply

    def run(self, component: str, *args, input: str | None = None) -> Result:
        part = self.parts.get(component)
        if not part or part.url:
            raise StackError(f"{component} は、終わる部品（alive が exit）でない。ある: {'・'.join(k for k, p in self.parts.items() if not p.url) or '無い'}")
        code, out, err = part.call("start", *args, input=input)
        out, err = (p.read_text(encoding="utf-8", errors="replace") for p in (out, err))
        self._seek(part, out + err)
        return Result(code, out, err, code == part.data["alive"]["exit"])


# ---------------------------------------------------------------- 画面の試験の前に起こす
def _born(pid: int) -> str:
    """プロセスの始まった時刻。同じ番号を後で取った、別のプロセスと見分ける。無ければ空。"""
    if pathlib.Path("/proc/self/stat").exists():           # 0.01 秒の刻み。ps は 1 秒の刻みなので、/proc の無い OS でだけ使う
        row = _stat(pid)
        return row[19] if row and row[0] != "Z" else ""
    return subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"}).stdout.strip()


def _recorded(root: pathlib.Path) -> list[dict]:
    """up が起こした物の記録。"""
    path = root / LOGS / RECORD
    return _json.loads(path.read_text(encoding="utf-8"))["running"] if path.is_file() else []


def _runs(row: dict) -> bool:
    return bool(row["born"]) and _born(row["pid"]) == row["born"]


def up(root: pathlib.Path) -> None:
    if rows := [r for r in _recorded(root) if _runs(r)]:
        raise StackError(f"もう起きている（{'・'.join(r['id'] for r in rows)}）。止める: {SELF} down")
    logs = root / LOGS
    logs.mkdir(parents=True, exist_ok=True)
    apps = Apps(root, logs)
    for c in apps.definition.components:
        if c.id not in apps.parts:
            print(f"起こさない部品: {c.id}（{(c.data.get('absent') or {}).get('start')}）")

    def note() -> None:                                    # 起こすたびに書く。途中で止め切られても、down で止められる
        rows = [{"id": p.id, "pid": p.proc.pid, "born": _born(p.proc.pid), "port": p.port} for p in apps.residents if p.proc]
        (logs / RECORD).write_text(_json.dumps({"running": rows}), encoding="utf-8")

    try:
        apps.open()
        apps.build()
        apps.reset()
        apps.start(keep=True, started=note)
        for p in apps.parts.values():
            p.must("seed")
        if not any(p.entry.get("seed") for p in apps.parts.values()):
            print("見本データの入口（entry.seed）を持つ部品が無い。見本データは空のまま")
        if fallen := next((why for p in apps.residents if (why := p.lost())), None):
            raise fallen
    except BaseException:
        with contextlib.suppress(StackError):              # 初めの理由を言う
            apps.stop()
        (logs / RECORD).unlink(missing_ok=True)
        raise
    for p in apps.residents:
        print(f"起こした: {p.id} {p.url}（記録は {LOGS}/{p.log.name}）")


def down(root: pathlib.Path) -> None:
    rows, held = _recorded(root), []
    for r in rows:
        if not _runs(r):
            print(f"もう終わっていた: {r['id']}")
            continue
        os.kill(r["pid"], signal.SIGTERM)                  # 見張りが、部品を組ごと止める
        limit = time.monotonic() + GRACE * 3
        while _runs(r) and time.monotonic() < limit:
            time.sleep(0.05)
        print(f"止めた: {r['id']}")
    for r in rows:
        mark = Locks(root, [r["port"]])
        try:
            mark.take()                                    # 取れなければ、ほかの作業場所が後から使っている番号
        except StackError:
            continue
        if taken(r["port"]):
            held.append(f"部品 {r['id']} の番号 {r['port']} が、まだ使われている。止める合図の届かない子が残っている。{_look(r['port'])}")
        mark.release()
    if held:
        raise StackError("\n".join(held))
    (root / LOGS / RECORD).unlink(missing_ok=True)


def main() -> int:
    if sys.argv[1:2] == ["hold"]:
        return _hold(sys.argv[2] == "keep", sys.argv[3:]) & 0xFF
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=pathlib.Path, default=ROOT)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("up").add_argument("--check", action="store_true")
    sub.add_parser("down")
    sub.add_parser("url").add_argument("component")
    a = ap.parse_args()
    root = a.root.resolve()
    try:
        if a.command == "down":
            down(root)
        elif a.command == "url":
            print(Apps(root).url(a.component))
        elif a.check:
            Apps(root)
        else:
            up(root)
    except (StackError, D.DefinitionError) as e:
        print(f"outside: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
