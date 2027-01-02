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
import errno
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
import time
import urllib.parse

HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
from stacks import definition as D, launch  # noqa: E402

ROOT = HERE.parents[2]
SELF = f"{D.COMPILE.rpartition('/')[0]}/{HERE.name}"     # 知らせに書く命令の頭
WAIT = 120           # 秒。起こしてから alive の応答を待つ上限
GRACE = 20           # 秒。常駐する部品に止める合図を送ってから、止め切るまで。入れ物（コンテナ）を前に出たまま動かす入口は、片付けに 10 秒ほどかかる
LIMIT = 600          # 秒。入口 1 回の上限（定義の timeout が無いとき）
SETTLE = 0.5         # 秒。最後のシナリオの後、落ちかけた部品が落ち終わるのを待つ。シナリオの数によらず 1 度だけ
STOP = GRACE * 3     # 秒。up の見張りが、部品を全部止め終わるのを待つ上限。部品には一度に合図を送るので、数によらない
BODY = 50 << 20      # 応答の本文の上限
LOGS = "out/nightly/app"                                 # up が起こした部品の記録。毎晩の実行が、落ちたときに out/nightly を残す
RECORD = "up.json"
KEEPER = "up の見張り"                                   # 鍵に書く持ち主の名前
KEEP = "up.log"                                          # up の見張りが出した文
# 鍵の置き場所。作業場所が違っても同じ所を見るように、変えられる TMPDIR は使わない
LOCKS = pathlib.Path("/tmp" if os.path.isdir("/tmp") else tempfile.gettempdir()) / f"growthnow-stack-{os.getuid()}"
RELAYS = ("docker-proxy", "rootlesskit", "rootlessport", "slirp4netns", "pasta", "conmon", "gvproxy", "com.docker.backend")
# 入れ物の番号を中継するプロセスの名前の頭（pasta.avx2 の形もある）。機械は 15 文字で切る


class StackError(Exception):
    """環境か入口の誤り。実装の前の赤とは数えない。"""


class Unimplemented(AssertionError):
    """応答か出力に、定義の red.marker の印がある。"""


# ---------------------------------------------------------------- 番号（ポート）と鍵
def taken(port: int) -> bool:
    """番号を握っている相手がいるか。断られた時だけ、空いていると読む（固まったアプリは、接続に応えないまま握っている）。"""
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) != errno.ECONNREFUSED


def _look(port: int) -> str:
    return f"ss -ltnp 'sport = :{port}' で相手を見る"


class Locks:
    """案件の根と番号の鍵。取れなければ待たずに止まる。持つプロセスが落ちれば OS が外す。"""

    def __init__(self, root: pathlib.Path, ports: list[int], who: str = "試験"):
        self.root, self.held, self.who, self.holder = root, [], who, ""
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
                self.holder = os.read(fd, 1000).decode("utf-8", errors="replace").strip()
                os.close(fd)
                self.release()
                raise StackError(f"{what} は、ほかの実行が使っている（{self.holder}）。終わるのを待つ。up で起こした物なら、そこで {SELF} down を打つ") from None
            self.held.append(fd)
            os.ftruncate(fd, 0)
            os.write(fd, f"{self.who}・プロセス {os.getpid()}・{self.root}".encode())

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


def _tail(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def _why(head: str, text: str, note: str = "") -> StackError:
    """1 行目だけを読む道具があるので、出力の最後の行を 1 行目に入れる。"""
    tail = text.strip().splitlines()[-20:]
    return StackError("\n".join(filter(None, [*([f"{head}: {tail[-1]}", "--- 出力の終わり", *tail] if tail else [f"{head}（出力は無い）"]), note])))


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
        self.given: dict[str, str] = {}                    # 起こした時に渡した接続の値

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

    def call(self, name: str, *args) -> launch.Done:
        """入口を最後まで走らせる。"""
        limit = self.data.get("timeout") or LIMIT
        done = launch.run(self.root, self.data, name, map(str, args), seconds=limit, values=self.values(), split=True)
        if done.code is None:
            raise StackError(done.why)
        return done

    def must(self, name: str) -> None:
        """入口があれば走らせ、落ちたら止まる。"""
        if self.entry.get(name) and not (done := self.call(name)).ok:
            raise _why(f"部品 {self.id} の {name} が終了コード {done.code} で落ちた", done.err if done.err.strip() else done.out, done.why.partition("\n")[2])

    def free(self) -> None:
        if taken(self.port):
            raise StackError(f"部品 {self.id} の番号 {self.port} は、ほかのプロセスに使われている。前に起こした古いアプリを試さないように止めた"
                             f"（up で起こした物なら {SELF} down。ほかは {_look(self.port)}）")

    def start(self) -> None:
        """常駐する部品を、見張りを通して起こす。起こした側が止め切られても、部品は残らない。"""
        self.free()
        self.given = self.values()
        with open(self.log, "wb") as log:
            try:
                self.proc = launch.start(self.root, self.data, "start", values=self.given, stdout=log, stderr=log, hold=True, grace=GRACE)
            except launch.CannotStart as e:
                raise StackError(str(e)) from None

    def _down(self, head: str) -> StackError:
        return _why(head, _tail(self.log), launch._left_out(self.data, self.given))

    def mine(self) -> None:
        """応えたのが、起こした物かを見る。"""
        found = listeners(self.port)
        others = [pid for pid in found or () if not _under(pid, self.proc.pid)]
        names = [pathlib.Path(f"/proc/{pid}/comm").read_text().strip() for pid in others if _stat(pid)]
        if found is None or others and all(n.startswith(tuple(r[:15] for r in RELAYS)) for n in names):
            print(f"部品 {self.id}: 番号 {self.port} を開いたプロセスを見分けられない（入れ物の中か、調べられない OS）。鍵だけで守る")
        elif others:
            what = " ".join(pathlib.Path(f"/proc/{others[0]}/cmdline").read_bytes().decode("utf-8", errors="replace").split("\0")).strip()
            raise StackError(f"番号 {self.port} に応えたのは、部品 {self.id} の起こした物でない（プロセス {others[0]}: {what}）。止めてから走らせ直す")

    def fallen(self) -> StackError | None:
        code = self.proc.poll() if self.proc else None
        hint = "。常駐する部品の start は、前に出たまま動かす" if code == 0 else ""
        return None if code is None else self._down(f"部品 {self.id} が終了コード {code} で終わった{hint}")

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
        raise self._down(f"部品 {self.id} が {WAIT} 秒で起きない（{last}。{alive['url']} に {alive['expect']} を待った）")

    def lost(self) -> StackError | None:
        """シナリオの終わりに、まだ応えるか。応えた直後に落ちた物は、見張りが気づくまで少し待つ。"""
        if self.proc and not self.fallen():
            try:
                _http(self.url, "GET", self.data["alive"]["url"].removeprefix(self.url), timeout=2)
            except ConnectionError:
                with contextlib.suppress(subprocess.TimeoutExpired):
                    self.proc.wait(3)
                return self.fallen() or self._down(f"部品 {self.id} が応えなくなった")
            except (OSError, http.client.HTTPException):
                pass                                       # 遅いだけの物は、落ちたと言わない
        return self.fallen()

    def stop(self) -> None:
        p, self.proc = self.proc, None
        if not p:
            return
        launch.stop(p)
        limit = time.monotonic() + 3
        while (held := taken(self.port)) and time.monotonic() < limit:
            time.sleep(0.1)
        if held:
            raise StackError(f"部品 {self.id} の番号 {self.port} が、止めた後も使われている。start が、別の組へ移る子を残している（止める合図が届かない）か、片付けに {GRACE} 秒より長くかかっている。"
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
        self.locks = Locks(self.root, [p.port for p in self.residents], *([KEEPER] if logs else []))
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

    def start(self) -> None:
        for p in self.residents:
            p.start()
        limit = time.monotonic() + WAIT
        for p in self.residents:
            p.wait(limit)

    def finish(self) -> None:
        """最後のシナリオの後に 1 度だけ呼ぶ。返事の後、落ち終わるまでに間がある部品は、シナリオの終わりの問いには応える。
        次のシナリオが無いと見る所が無いので、少し待ってもう一度見てから止める。"""
        fallen = None
        if any(p.proc for p in self.residents):
            time.sleep(SETTLE)
            fallen = next((why for p in self.residents if (why := p.lost())), None)
        try:
            self.stop()
        except StackError:
            if not fallen:                                 # 初めの理由を言う
                raise
        if fallen:
            raise StackError(f"最後のシナリオの後に落ちた。{fallen}")

    def stop(self) -> None:
        """全部を止める。止めきれない物があっても、ほかを止めてから言う。"""
        left = []
        for p in self.residents:                           # 先に全部へ合図を送る。部品の数だけ待たない
            if p.proc and p.proc.stdin:
                with contextlib.suppress(OSError):
                    p.proc.stdin.close()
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
            now = self.values()
            if not all(p.proc and p.given == now for p in self.residents):      # DB が起こし直されると、動いている部品は前の番号につながったまま
                for p in self.residents:
                    p.stop()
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
            elif isinstance(x, ast.Assign) and any(getattr(t, "id", "").endswith("_plugins") for t in x.targets):      # 読み込む部品を、名前の並びで書く形
                names += [v.value for v in ast.walk(x.value) if isinstance(v, ast.Constant) and isinstance(v.value, str)]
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
            raise _why(f"部品 {part.id} が {method} {path} に応えない（{type(e).__name__}: {e}）", _tail(part.log)) from None
        if reply.status not in (404, 405):                 # どの道筋にも印を返す骨組みだと、道筋の打ち間違いが未実装に見える
            self._seek(part, reply.text)
        return reply

    def run(self, component: str, *args) -> Result:
        part = self.parts.get(component)
        if not part or part.url:
            raise StackError(f"{component} は、終わる部品（alive が exit）でない。ある: {'・'.join(k for k, p in self.parts.items() if not p.url) or '無い'}")
        done = part.call("start", *args)
        self._seek(part, done.out + done.err)
        return Result(done.code, done.out, done.err, done.code == part.data["alive"]["exit"])


# ---------------------------------------------------------------- 画面の試験の前に起こす
def _boot() -> str:
    """機械の今の起動の印。調べられない OS では空。"""
    try:
        return pathlib.Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return ""


def _born(pid: int) -> str:
    """プロセスの始まった時刻（機械の起動の印:時刻）。同じ番号を後で取った、別のプロセスと見分ける。無ければ空。"""
    if pathlib.Path("/proc/self/stat").exists():           # 0.01 秒の刻み。ps は 1 秒の刻みなので、/proc の無い OS でだけ使う
        row = _stat(pid)
        return f"{_boot()}:{row[19]}" if row and row[0] != "Z" else ""
    at = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"}).stdout.strip()
    return at and f":{at}"


def _record(root: pathlib.Path) -> dict:
    """up の見張りの記録。"""
    try:
        return _json.loads((root / LOGS / RECORD).read_text(encoding="utf-8"))
    except (FileNotFoundError, NotADirectoryError):
        return {"running": []}


def _runs(row: dict) -> bool:
    return bool(row["born"]) and _born(row["pid"]) == row["born"]


def up(root: pathlib.Path) -> int:
    """見張り（keep）を別のプロセスで起こし、起き終わるのを待つ。部品・鍵・接続の値は、見張りが持ち続ける。"""
    if rows := [r for r in _record(root)["running"] if _runs(r)]:
        raise StackError(f"もう起きている（{'・'.join(r['id'] for r in rows)}）。止める: {SELF} down")
    logs = root / LOGS
    logs.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=logs, prefix="up-", suffix=".log", delete=False) as f:      # 同時に打たれた up と、同じファイルに書かない
        os.replace(f.name, logs / KEEP)
        # 見張りには手元の環境変数が全部渡り、部品には、見張りが選んで渡す。見張りが入口を起こすのは、ここで待っている間だけ（この後は、人がいない処理と見られる）
        p = launch.start(root, {"id": "up"}, "@outside", ["--root", root, "keep"], stdout=f, stderr=f)
        try:
            while p.poll() is None and not ((now := _record(root)).get("ready") and now["running"][0]["pid"] == p.pid):
                time.sleep(0.1)
        except BaseException:                              # 途中でやめた。見張りが、起こした物を止めてから終わる
            launch.end(p.pid, p.poll, STOP)
            raise
        said = os.pread(f.fileno(), BODY, 0).decode("utf-8", errors="replace")      # 読む位置は見張りと分け合っているので、動かさない
    print(said.strip(), file=sys.stderr if p.returncode else sys.stdout)
    return 1 if p.returncode else 0


def keep(root: pathlib.Path) -> None:
    """build → db_reset → start → seed の順に打ち、止める合図が来るか、部品が全部終わるか、自分の記録が消えるまで待つ。"""
    def stop(*_):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)      # 片付けの間に、もう 1 度は止まらない
        raise KeyboardInterrupt

    apps, record = Apps(root, root / LOGS), root / LOGS / RECORD
    for c in apps.definition.components:
        if c.id not in apps.parts:
            print(f"起こさない部品: {c.id}（{(c.data.get('absent') or {}).get('start')}）")

    def note(ready: bool) -> None:
        rows = [{"id": p.id, "port": p.port, "pid": os.getpid(), "born": _born(os.getpid())} for p in apps.residents]
        new = record.with_suffix(".new")
        new.write_text(_json.dumps({"ready": ready, "running": rows}), encoding="utf-8")
        new.replace(record)                                # 読む側に、書きかけを見せない

    noted = ready = False
    signal.signal(signal.SIGTERM, stop)
    try:
        apps.open()
        note(False)                                        # 起こす前に書く。up が途中で止め切られても、down で止められる
        noted = True
        apps.build()
        apps.reset()
        apps.start()
        for p in apps.parts.values():
            p.must("seed")
        if not any(p.entry.get("seed") for p in apps.parts.values()):
            print("見本データの入口（entry.seed）を持つ部品が無い。見本データは空のまま")
        if fallen := next((why for p in apps.residents if (why := p.lost())), None):
            raise fallen
        for p in apps.residents:
            print(f"起こした: {p.id} {p.url}（記録は {LOGS}/{p.log.name}）", flush=True)
        ready = bool(apps.residents)
        note(ready)
        while not all(p.fallen() for p in apps.residents):
            if [r["pid"] for r in _record(root)["running"][:1]] != [os.getpid()]:
                print(f"記録（{LOGS}/{RECORD}）が消えた。down では止められないので、部品を止めて終わる")
                break
            time.sleep(0.2)
    except FileNotFoundError as e:
        if record.parent.exists():
            raise
        raise StackError(f"{LOGS} が途中で消えた（{e.filename}）") from None
    finally:
        try:
            apps.stop()
        except StackError as e:                            # 初めの理由を隠さない。番号が空かない事は、down も見る
            print(f"outside: {e}", file=sys.stderr)
        else:
            if noted and not ready:                        # 断られて書いていない時の記録は、前の回かほかの up の物
                record.unlink(missing_ok=True)


def _unrecorded(root: pathlib.Path) -> None:
    """記録の無い down。見張りは記録が消えたのに気づいて終わるので、それを待つ。"""
    mark, limit = Locks(root, []), time.monotonic() + STOP
    while True:
        try:
            mark.take()
            break
        except StackError:
            if not mark.holder:
                raise
            if KEEPER not in mark.holder or time.monotonic() > limit:
                raise StackError(f"up の記録が無い。この案件は、ほかの実行が使っている（{mark.holder}）。試験なら、終わるのを待つ") from None
            time.sleep(0.1)
    mark.release()
    print("up の記録が無い。止める物は無い")


def down(root: pathlib.Path) -> None:
    rows, held = _record(root)["running"], []
    if not rows:
        return _unrecorded(root)
    if rows[0]["born"].partition(":")[0] != _boot():
        print("up の後に機械が入れ直されている。起こした物は残っていない")
        (root / LOGS / RECORD).unlink(missing_ok=True)
        return
    ended = not any(map(_runs, rows))
    for r in rows:
        if not _runs(r):
            print(f"もう終わっていた: {r['id']}")
            continue
        for sig in (signal.SIGTERM, signal.SIGKILL):       # 見張りが全部の部品を止める。見張りが止め切られても、部品は管が閉じたのを見て終わる
            with contextlib.suppress(ProcessLookupError):
                os.kill(r["pid"], sig)
            limit = time.monotonic() + STOP
            while _runs(r) and time.monotonic() < limit:
                time.sleep(0.05)
            if not _runs(r):
                break
        print("止めた: " + "・".join(x["id"] for x in rows))
        break
    limit = time.monotonic() + GRACE + 3                   # 見張りが先に止め切られていれば、部品はまだ終わりかけている
    for r in rows:
        mark = Locks(root, [r["port"]])
        try:
            mark.take()                                    # 取れなければ、ほかの作業場所が後から使っている番号
        except StackError:
            continue
        while (still := taken(r["port"])) and time.monotonic() < limit:
            time.sleep(0.1)
        if still:
            held.append(f"見張りは先に終わっていた。部品 {r['id']} の番号 {r['port']} を使っている物が、起こした物かは分からない。{_look(r['port'])}（この案件の部品でなければ、止めない）"
                        if ended else f"部品 {r['id']} の番号 {r['port']} が、まだ使われている。止める合図の届かない子が残っている。{_look(r['port'])}")
        mark.release()
    if held:
        raise StackError("\n".join(held))
    (root / LOGS / RECORD).unlink(missing_ok=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=pathlib.Path, default=ROOT)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("up").add_argument("--check", action="store_true")
    sub.add_parser("down")
    sub.add_parser("keep")                                 # up が別のプロセスで打つ
    sub.add_parser("url").add_argument("component")
    a = ap.parse_args()
    root = a.root.resolve()
    try:
        if a.command == "down":
            down(root)
        elif a.command == "url":
            print(Apps(root).url(a.component))
        elif a.command == "keep":
            keep(root)
        elif a.check:
            Apps(root)
        else:
            return up(root)
    except (StackError, D.DefinitionError, launch.CannotStart) as e:
        print(f"outside: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("outside: 途中で止められた", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
