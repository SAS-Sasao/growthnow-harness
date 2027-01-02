"""部品を入口から起こし、外（HTTP とコマンド）から叩く。シナリオの手順が、部品の技術を知らずに動きを確かめるための部品。

手順からは fixture の outside で使う（使い方と起こす順は、汎用版の手引き「作り方の定義」の「シナリオを外から叩く」）。
画面の試験の前には、次の命令で起こす。
  up [--check]    DB → 組み立て → DB の初期化 → 起動 → 見本データ。起こしたまま終わる。--check は、起こし方があるかだけを見る
  down            up が起こした部品だけを止める
  url <部品>      部品の URL の頭を出す

落ち方は 2 つに分ける。StackError は環境か入口の誤り、Unimplemented は応答か出力に未実装の印がある。
"""
from __future__ import annotations

import argparse
import ast
import contextlib
import dataclasses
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
GRACE = 10           # 秒。止める合図から、止め切るまで
LIMIT = 600          # 秒。入口 1 回の上限（定義の timeout が無いとき）
LOGS = "out/nightly/app"                                 # up が起こした部品の記録。毎晩の実行が、落ちたときに out/nightly を残す
RECORD = "up.json"


class StackError(Exception):
    """環境か入口の誤り。実装の前の赤とは数えない。"""


class Unimplemented(AssertionError):
    """応答か出力に、定義の red.marker の印がある。"""


# ---------------------------------------------------------------- プロセス
def child_env() -> dict[str, str]:
    """部品に渡す環境変数。試験の道具の名前（結果の置き場所など）は、実装から見えないように除く。"""
    from stacks.stack import INNER_NAMES
    env = {k: v for k, v in os.environ.items() if k not in INNER_NAMES and not k.startswith("PYTEST_")}
    for k in [k for k in env if k == "PYTHONPATH"]:
        rest = [p for p in env.pop(k).split(os.pathsep) if p and pathlib.Path(p).resolve() != HERE.parents[1]]
        env |= {k: os.pathsep.join(rest)} if rest else {}
    return env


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


def _hold(command: list[str]) -> int:
    """入口を走らせ、標準入力が閉じたら組ごと止める。起こした側が SIGKILL で止められても、部品を残さないための見張り。"""
    p = subprocess.Popen(command, stdin=subprocess.DEVNULL, start_new_session=True)
    closed = threading.Event()

    def watch() -> None:
        while os.read(0, 1024):                            # sys.stdin で読むと、終わるときに読みかけの鍵で異常終了する
            pass
        closed.set()

    threading.Thread(target=watch, daemon=True).start()
    while p.poll() is None and not closed.wait(0.1):
        pass
    end(p.pid, p.poll)
    return p.wait()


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
        r = link.getresponse()
        return Reply(r.status, r.headers, r.read())
    finally:
        link.close()


# ---------------------------------------------------------------- 部品
class Part:
    """定義の部品 1 つ。入口を打つ所。"""

    def __init__(self, root: pathlib.Path, component: D.Component, logs: pathlib.Path):
        self.root, self.id, self.data, self.logs = root, component.id, component.data, logs
        self.entry = self.data.get("entry") or {}
        self.proc: subprocess.Popen | None = None

    @property
    def url(self) -> str | None:
        """URL の頭。終わる部品には無い。"""
        url = (self.data.get("alive") or {}).get("url")
        return "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(url)) if url else None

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
                if p.returncode is None:
                    end(p.pid, p.poll)

    def must(self, name: str) -> None:
        """入口があれば走らせ、落ちたら止まる。"""
        if not self.entry.get(name):
            return
        code, out, err = self.call(name)
        if code:
            services = (self.data.get("env") or {}).get("services")
            hint = f"。DB が起きているかを見る: docker compose -f {services} up -d --wait" if name == "db_reset" and services else ""
            raise _why(f"部品 {self.id} の {name} が終了コード {code} で落ちた{hint}", err if _tail(err) else out)

    def _popen(self, command: list[str], **kw) -> subprocess.Popen:
        try:
            return subprocess.Popen(command, cwd=self.root, env=child_env(), start_new_session=True, **kw)
        except OSError as e:
            raise StackError(f"部品 {self.id} の入口 {command[0]} を走らせられない（{e.strerror}。1 行目の #! と実行の印を見る）") from None

    def start(self, keep: bool = False) -> None:
        """常駐する部品を起こす。keep は、起こした側が終わっても動かし続ける形。"""
        at = urllib.parse.urlsplit(self.url)
        with socket.socket() as s:
            s.settimeout(1)
            if s.connect_ex((at.hostname, at.port)) == 0:
                raise StackError(f"部品 {self.id} の番号 {at.port} は、ほかのプロセスに使われている。前に起こした古いアプリを試さないように止めた"
                                 f"（up で起こした物なら {SELF} down。試験を並べて走らせることはできない）")
        command = [str(self.root / self.entry["start"])]
        with open(self.log, "wb") as log:
            self.proc = self._popen(command if keep else [sys.executable, str(HERE), "hold", *command], stdout=log, stderr=log,
                                    stdin=subprocess.DEVNULL if keep else subprocess.PIPE)

    def fallen(self) -> StackError | None:
        code = self.proc.poll() if self.proc else None
        return None if code is None else _why(f"部品 {self.id} が終了コード {code} で終わった", self.log)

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
                    return
                last = f"応答は {got}"
            time.sleep(0.1)
        raise _why(f"部品 {self.id} が {WAIT} 秒で起きない（{last}。{alive['url']} に {alive['expect']} を待った）", self.log)

    def stop(self) -> None:
        p, self.proc = self.proc, None
        if p and p.stdin:                                  # 見張り（hold）が、管が閉じたのを見て組ごと止める
            p.stdin.close()
            p.wait(GRACE * 3)
        elif p:
            end(p.pid, p.poll)


class Apps:
    """案件の、起動の入口を持つ部品の全部。"""

    def __init__(self, root: pathlib.Path, logs: pathlib.Path | None = None):
        self.root = root.resolve()
        self._temp = None if logs else tempfile.TemporaryDirectory(prefix="stack-")
        self.logs = logs or pathlib.Path(self._temp.name)
        self.definition = D.load(self.root)
        self.parts = {c.id: Part(self.root, c, self.logs) for c in self.definition.components if (c.data.get("entry") or {}).get("start")}
        self.residents = [p for p in self.parts.values() if p.url]
        self.built, self.broken = False, None
        if not self.parts:
            raise StackError(f"起動の入口（entry.start）を持つ部品が無い。{D.DEFINITION} に書く")

    # ---- 起こす・止める
    def build(self) -> None:
        if not self.built:
            for p in self.parts.values():
                p.must("build")
            self.built = True

    def reset(self) -> None:
        for c in self.definition.components:               # DB だけを受け持つ部品の初期化も打つ
            (self.parts.get(c.id) or Part(self.root, c, self.logs)).must("db_reset")

    def start(self, keep: bool = False, started=lambda: None) -> None:
        for p in self.residents:
            p.start(keep)
            started()
        limit = time.monotonic() + WAIT
        for p in self.residents:
            p.wait(limit)

    def stop(self) -> None:
        for p in self.residents:
            p.stop()

    @contextlib.contextmanager
    def scenario(self, files=()):
        """シナリオ 1 本。files は、その手順のファイル。"""
        for f in files:
            if inner := self.peek(pathlib.Path(f)):
                raise StackError(f"{pathlib.Path(f).relative_to(self.root).as_posix()} が、部品の中（{inner}）を import している。外から叩く手順は、部品の中を読まない")
        if self.broken:                                    # 起きないと分かった物を、シナリオの数だけ待たない
            raise StackError(str(self.broken))
        if fallen := self._fallen():
            self.stop()
            raise StackError(f"前のシナリオの後に落ちていた。{fallen}")
        try:
            self.build()
            self.reset()
            if not all(p.proc for p in self.residents):
                self.start()
        except StackError as e:
            self.broken = e
            self.stop()
            raise
        try:
            yield self
        finally:
            if fallen := self._fallen():
                self.stop()                                # 次のシナリオの前に起こし直す
        if fallen:
            raise fallen

    def _fallen(self) -> StackError | None:
        return next((why for p in self.residents if (why := p.fallen())), None)

    def peek(self, path: pathlib.Path) -> str | None:
        """手順のファイルが import している、起動の入口を持つ部品の実装のファイル。"""
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeDecodeError):
            return None
        names = [a.name for x in ast.walk(tree) if isinstance(x, ast.Import) for a in x.names]
        for x in ast.walk(tree):
            if isinstance(x, ast.ImportFrom) and x.module and not x.level:
                names += [x.module, *(f"{x.module}.{a.name}" for a in x.names)]
        for name in names:
            top, *rest = name.split(".")
            try:
                spec = importlib.util.find_spec(top)
            except (ImportError, ValueError):
                continue
            found = [pathlib.Path(spec.origin)] if spec and spec.origin and not rest else []
            for base in (spec.submodule_search_locations or ()) if spec else ():
                at = pathlib.Path(base, *rest)
                found += [at.with_name(at.name + path.suffix), at / f"__init__{path.suffix}"]
            for f in found:
                if f.is_file() and f.resolve().is_relative_to(self.root):
                    rel = f.resolve().relative_to(self.root).as_posix()
                    place = self.definition.place(rel)
                    if place.component in self.parts and place.kind in ("source", "generated"):
                        return rel
        return None

    # ---- 叩く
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
        part.seek(reply.text)
        return reply

    def run(self, component: str, *args, input: str | None = None) -> Result:
        part = self.parts.get(component)
        if not part or part.url:
            raise StackError(f"{component} は、終わる部品（alive が exit）でない。ある: {'・'.join(k for k, p in self.parts.items() if not p.url) or '無い'}")
        code, out, err = part.call("start", *args, input=input)
        out, err = (p.read_text(encoding="utf-8", errors="replace") for p in (out, err))
        part.seek(out + err)
        return Result(code, out, err, code == part.data["alive"]["exit"])


# ---------------------------------------------------------------- 画面の試験の前に起こす
def _born(pid: int) -> str:
    """プロセスの始まった時刻。同じ番号を後で取った、別のプロセスと見分ける。無ければ空。"""
    stat = pathlib.Path(f"/proc/{pid}/stat")
    if stat.parent.parent.joinpath("self").exists():       # 0.01 秒の刻み。ps は 1 秒の刻みなので、/proc の無い OS でだけ使う
        try:
            return stat.read_text().rpartition(")")[2].split()[19]
        except OSError:
            return ""
    return subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"}).stdout.strip()


def _running(root: pathlib.Path) -> list[dict]:
    """up が起こした物のうち、まだ動いている物。"""
    path = root / LOGS / RECORD
    rows = _json.loads(path.read_text(encoding="utf-8"))["running"] if path.is_file() else []
    return [r for r in rows if r["born"] and _born(r["pid"]) == r["born"]]


def up(root: pathlib.Path) -> None:
    if rows := _running(root):
        raise StackError(f"もう起きている（{'・'.join(r['id'] for r in rows)}）。止める: {SELF} down")
    logs = root / LOGS
    logs.mkdir(parents=True, exist_ok=True)
    apps = Apps(root, logs)
    parts = apps.definition.components
    for c in parts:
        if c.id not in apps.parts:
            print(f"起こさない部品: {c.id}（{(c.data.get('absent') or {}).get('start')}）")
    for file in dict.fromkeys(s for c in parts if c.id in apps.parts and (s := (c.data.get("env") or {}).get("services"))):
        if code := subprocess.run(["docker", "compose", "-f", file, "up", "-d", "--wait"], cwd=root).returncode:
            raise StackError(f"{file} の DB などが起きない（終了コード {code}）")

    def note() -> None:                                    # 起こすたびに書く。途中で止め切られても、down で止められる
        rows = [{"id": p.id, "pid": p.proc.pid, "born": _born(p.proc.pid)} for p in apps.residents if p.proc]
        (logs / RECORD).write_text(_json.dumps({"running": rows}), encoding="utf-8")

    try:
        apps.build()
        apps.reset()
        apps.start(keep=True, started=note)
        for p in apps.parts.values():
            p.must("seed")
        if not any(p.entry.get("seed") for p in apps.parts.values()):
            print("見本データの入口（entry.seed）を持つ部品が無い。見本データは空のまま")
    except BaseException:
        apps.stop()
        (logs / RECORD).unlink(missing_ok=True)
        raise
    for p in apps.residents:
        print(f"起こした: {p.id} {p.url}（記録は {LOGS}/{p.log.name}）")


def down(root: pathlib.Path) -> None:
    for r in _running(root):
        end(r["pid"])
        print(f"止めた: {r['id']}")
    (root / LOGS / RECORD).unlink(missing_ok=True)


def main() -> int:
    if sys.argv[1:2] == ["hold"]:
        return _hold(sys.argv[2:]) & 0xFF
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
