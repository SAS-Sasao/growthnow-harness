"""launch — 部品の入口（script/gn/<部品>/）を走らせる、ただ 1 つの所。道具・守り・試験は、どれもここを通す。標準の部品だけで書く（守りの hooks も使う）。

  from stacks import launch
  got = launch.run(root, c.data, "test", [結果のフォルダ], values=接続の値, seconds=600)     # 終わる入口。got.ok・got.code・got.out・got.why
  p = launch.start(root, c.data, "start", values=接続の値, stdout=記録, hold=True)          # 常駐する入口。止めるのは launch.stop(p)

- 入口は、定義の entry の名前（test など）か、リポジトリの直下からの場所（generated の command）で指す。起こせるのは script/gn/ の物だけ
- 汎用版の道具は、TOOLS に載せた名前（@environment など）で指す。文をその場で走らせる形と、ほかの命令は、受ける道が無い
- 渡す環境変数は KEPT（動くのに要る物）と、定義の env.pass に書いた名前と、values（道具が決めた値）だけ。手元の接続の設定や鍵は、数え上げなくても渡らない
- values は、起こす・打つたびに作って渡す（始めに写し取ると、DB を起こし直した後に古い番号を渡す）
- 人がいない間（この案件のどこかで無人の会話が動いている間も）は、起こす直前に、入口の置き場が main に入った物（人が承認した物）と同じかを照らし、違えば起こさない。どの道具・台本・試験から呼んでも、ここを通る
- 走らせた組は、終わった後も組ごと止める。時間と出力の大きさに上限がある
"""
from __future__ import annotations

import codecs
import contextlib
import dataclasses
import json
import os
import pathlib
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import threading
import time

OUTPUT = 50 << 20                                                   # 受ける出力の上限（文字の並びの大きさ）。超えたら止める
GRACE = 5                                                           # 止める合図を送ってから、止め切るまでの秒
SETTLE = 15                                                         # 途中でやめる道具（TOOLS）が、自分の起こした入口と DB を片付けるのを待つ秒
LEFT = "入口に渡さなかった環境変数"                                 # 知らせの行の頭。名前は長く並ぶので、読む側はこの行を分けて扱う
PROXY = ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY")
KEPT = frozenset(("PATH", "HOME", "USER", "SHELL", "LANG", "TZ", "TMPDIR", "CI", *PROXY, *map(str.lower, PROXY),
                  "SSL_CERT_FILE", "SSL_CERT_DIR", "CURL_CA_BUNDLE", "REQUESTS_CA_BUNDLE", "NODE_EXTRA_CA_CERTS"))
# 機械と汎用版が使う名前。定義の env.pass にも、DB のファイルの接続の値にも書けない
TAKEN = re.compile(r"(?:GITHUB|RUNNER|ACTIONS|GN|GROWTHNOW|HARNESS|COMPOSE|DOCKER|LD|LC|GIT|CI)_.*|IFS|ENV|BASH_ENV")
NAME = re.compile(r"[A-Z][A-Z0-9_]*")
TARGET = re.compile(r"HOST|ADDR|SERVER|PORT|URL|URI|DSN|DATABASE|DB_|SERVICE|SOCKET|ENDPOINT|^PG|^MYSQL")     # つなぐ先になり得る名前
SECRET = re.compile(r"TOKEN|SECRET|KEY|PASS|PWD")


HOME = pathlib.Path(__file__).resolve().parents[2]                  # この道具が入っている案件
PROC = pathlib.Path("/proc")
MARKS = ("GROWTHNOW_LOOP", "GROWTHNOW_LEAD")                        # 人がいない間の目印（値は 1）。守りの側の who・lead_session と同じ
ACTIVE = ".claude/state/lead/active"                                # 会話の途中で任せた印。その会話の環境には目印が無い


@dataclasses.dataclass(frozen=True)
class Tool:
    """名前で起こせる汎用版の道具と、受け付ける引数の形。命令は 1 つだけ。"""
    path: str                                                       # 案件の直下から。拡張子は書かない（この道具と同じ）
    commands: tuple[str, ...]
    valued: tuple[str, ...] = ()                                    # 後ろに値を取る指定
    flags: tuple[str, ...] = ()

    def accepts(self, args: list[str]) -> bool:
        left, commands = list(args), 0
        while left:
            a = left.pop(0)
            if a in self.valued and left:
                left.pop(0)
            elif a in self.commands:
                commands += 1
            elif a not in self.flags:
                return False
        return commands == 1


# 道具を足すときは、ここに 1 行足す。中で起こす入口は、その道具が launch で起こす時に照らす
TOOLS = {"environment": Tool("tools/stacks/environment", ("check", "prepare", "reset", "down"), ("--root", "--component", "--values"), ("--past",)),
         "outside": Tool("tools/stacks/outside", ("keep",), ("--root",))}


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
    return f"{LEFT}（要る物は、定義の env.pass に名前を書く）: {'・'.join(names)}" if names else ""


# ---------------------------------------------------------------- 承認
def _environ(pid: str) -> dict[str, str]:
    """その処理を起こした時の環境。後から、子の命令では変えられない。読めない物（ほかの人の物）は空。"""
    try:
        raw = (PROC / pid / "environ").read_bytes()
    except OSError:
        return {}
    return dict(x.split("=", 1) for x in os.fsdecode(raw).split("\0") if "=" in x)


def _marked(env: dict[str, str]) -> bool:
    return any(env.get(m) == "1" for m in MARKS)


def _sessions():
    """無人の目印つきで起こされて、今も生きている処理。（番号, 名前, 作業場所）。"""
    if (PROC / "self/stat").exists():
        for d in PROC.iterdir():
            if d.name.isdigit() and _marked(env := _environ(d.name)):
                with contextlib.suppress(OSError):                  # 見ている間に終わった
                    yield d.name, (d / "comm").read_text(encoding="utf-8", errors="replace").strip(), env.get("CLAUDE_PROJECT_DIR") or os.readlink(d / "cwd")
        return
    with contextlib.suppress(OSError):                              # /proc の無い機械（Mac）。ps が環境を出す処理だけ
        said = subprocess.run(["ps", "-axEww", "-o", "pid=,command="], capture_output=True, text=True, errors="replace").stdout
        for pid, _, rest in (line.strip().partition(" ") for line in said.splitlines()):
            env = dict(re.findall(r"(?:^|\s)([A-Za-z_]\w*)=(.*?)(?=\s+[A-Za-z_]\w*=|\s*$)", rest))
            if _marked(env):
                yield pid, rest.split()[0].rpartition("/")[2], env.get("CLAUDE_PROJECT_DIR") or env.get("PWD", "")


def _case(at) -> tuple[pathlib.Path | None, pathlib.Path | None]:
    """その場所がある案件（Git の共通の場所。worktree はどれも同じ）と、作業の木の頭。Git は呼ばない（環境変数と PATH で答えが変わる）。"""
    at = pathlib.Path(os.path.realpath(at))
    for top in (at, *at.parents):
        link = top / ".git"
        if link.is_dir():
            return pathlib.Path(os.path.realpath(link)), top
        if link.is_file():
            own = pathlib.Path(os.path.realpath(top / link.read_text(encoding="utf-8").partition("gitdir:")[2].strip()))
            common = own / "commondir"
            return pathlib.Path(os.path.realpath(own / common.read_text(encoding="utf-8").strip())) if common.is_file() else own, top
    return None, None


def inside(root, at) -> bool:
    """at が、この案件（root か、この道具のある案件。worktree も）の中か。リンクはたどった先で見る。"""
    at = pathlib.Path(os.path.realpath(at))
    return any(at.is_relative_to(os.path.realpath(x)) or (_case(x)[0] and _case(at)[0] == _case(x)[0]) for x in (root, HOME))


def _head(pid: str) -> str:
    """その処理の命令の、初めの 3 語まで。鍵や接続の値になり得る語から先は出さない。"""
    try:
        words = (PROC / pid / "cmdline").read_bytes().decode("utf-8", "replace").rstrip("\0").split("\0")
    except OSError:                                                 # /proc の無い機械（Mac）
        words = subprocess.run(["ps", "-o", "command=", "-p", pid], capture_output=True, text=True, errors="replace").stdout.split()
    out = []
    for w in words:
        if len(out) == 3 or len(w) > 60 or "=" in w or "://" in w or not w.isprintable() or SECRET.search(w.upper()):
            return " ".join([*out, "…"])
        out.append(w)
    return " ".join(out)


def working(root) -> str | None:
    """この案件（root と、この道具のある案件）で、無人の作業が今動いていれば、その説明。呼んだ側の環境変数・親・端末は見ない。"""
    cases = {c: top for c, top in map(_case, (root, HOME)) if c}
    for pid, name, at in _sessions():
        if _case(at)[0] in cases:
            return (f"この案件で無人の作業が動いている（{name}、番号 {pid}）。処理の命令は `{_head(pid)}`。"
                    f"会話がもう終わっているなら、残った処理なので、中身を確かめて、人が端末で `kill {pid}` を打つ")
    for common, top in cases.items():
        trees = {top, common.parent}
        for f in common.glob("worktrees/*/gitdir"):
            with contextlib.suppress(OSError):
                trees.add(pathlib.Path(f.read_text(encoding="utf-8").strip()).parent)
        below = HOME.relative_to(_case(HOME)[1]) if _case(HOME)[0] == common else pathlib.Path()     # 案件が、リポジトリの中のフォルダにある時
        for mark in sorted(t / b / ACTIVE for t in trees for b in {pathlib.Path(), below}):
            if os.path.lexists(mark):
                return f"この案件で無人の作業が動いている印がある（{mark}）。その作業が終わっているなら、人が端末で `rm {shlex.quote(str(mark))}` を打って外す"
    return None


PEOPLE = ("claude", "Runner.Worker")                                # 端末の殻のほかに、人が起こしたと言える物: 会話・GitHub の job


def chain():
    """自分から親へたどったプロセス。（名前, 端末を持つ会話の頭か, 環境変数）。読めない環境変数は空。"""
    pid = os.getpid()
    if (PROC / "self/stat").exists():
        while pid > 0:
            try:
                name, _, rest = (PROC / str(pid) / "stat").read_text(encoding="utf-8", errors="replace").partition("(")[2].rpartition(")")
            except OSError:                                         # たどる間に消えた
                return
            _, parent, _, session, tty = rest.split()[:5]
            yield name, tty != "0" and session == str(pid), _environ(str(pid))
            pid = int(parent)
        return
    with contextlib.suppress(OSError):                              # /proc の無い機械（Mac）。環境変数は見えない
        said = subprocess.run(["ps", "-axo", "pid=,ppid=,tty=,stat=,comm="], capture_output=True, text=True, errors="replace").stdout
        rows = {int(r[0]): r for r in (line.split(None, 4) for line in said.splitlines()) if len(r) == 5}
        while r := rows.pop(pid, None):
            yield r[4].rpartition("/")[2], r[2].strip("?-") != "" and "s" in r[3], {}
            pid = int(r[1])


def unattended() -> bool:
    """人がいない間か。目印は env -u などで外せるので、親のプロセスの物も見る。
    目印が無くても、人が打ったと言えるのは、親をたどって端末の殻か、会話か、GitHub の job に行き着く時だけ。切り離された処理は、人がいないと見る。
    GitHub の job は変数（GITHUB_ACTIONS など）で見ない。手元でも、切り離した後でも付けられる。"""
    if _marked(os.environ) or os.path.lexists(HOME / ACTIVE):
        return True
    there = False
    for name, leads, env in chain():
        if _marked(env):
            return True
        there |= leads or name in PEOPLE
    return not there


def outside(root: pathlib.Path, path: str) -> bool:
    """script/gn/ の外の物か。"""
    top = os.path.abspath(root)
    return not os.path.normpath(os.path.join(top, path)).startswith(os.path.join(top, "script/gn", ""))


def unapproved(root: pathlib.Path, path: str, past: bool = False) -> str | None:
    """人がいない間に起こしてはいけない入口なら、その理由。
    見る中身は root の入口、比べる記録はいつも HOME の物（別の場所に作った写しの記録は信じない）。past は、main が前に指した版も通す。"""
    busy = working(root)
    if not busy and not unattended():
        return None
    try:
        sys.path.insert(0, str(HOME / ".claude/hooks"))
        from _definition import RECORD, entry_changed, entry_tree
        known = entry_tree(HOME, RECORD) is not None
        off = entry_changed(pathlib.Path(os.path.abspath(root)), record=HOME, past=past)
    except Exception as e:                                          # 照らせなければ、起こさない
        known, off = True, f"照らせない: {type(e).__name__} {e}"
    if not off:
        return None
    why = (f"script/gn/ が、main に入った物と違う（人の承認の前。{off}）。入口の変更は、定義の PR で先に入れる" if known else
           "main の記録が読めないので、承認された入口かを照らせない。`git fetch origin main` をしてから回す")
    now = (f"{busy}。会話が続いているなら、終わるのを待つか、別の複製（`git clone` で作る。worktree は同じ案件と見る）で試すか、承認して main に入れる" if busy else
           "人がいるなら、端末か会話から打つ（切り離した処理と定時の処理は、人がいないと見る）。GitHub の job なら、`container:` を使わない job で回す")
    return f"入口（{path}）を起こさない。{why}。{now}"


# ---------------------------------------------------------------- 走らせる
def _named(part: dict, entry: str) -> tuple[str, str]:
    """(入口の場所, 知らせに出す名前)。"""
    return (part.get("entry") or {}).get(entry, entry), f"部品 {part.get('id')} の {entry}"


def start(root: pathlib.Path, part: dict, entry: str, args=(), *, values: dict[str, str] | None = None, stdout=None, stderr=None, hold: bool = False,
          past: bool = False, grace: float | None = None) -> subprocess.Popen:
    """入口か、TOOLS の道具を、自分の組で起こす。止めるのは呼んだ側で、stop を使う。hold は、起こした側が急に止められても部品を残さない見張りを付ける。
    past は、人がいない間でも、main が前に指した版の入口を通す（写しの中で、確定した時の赤を見直す時だけ）。
    grace は、stop が止める合図を送ってから止め切るまでの秒（無ければ GRACE）。片付けに時間のかかる、常駐する入口で延ばす。"""
    path, what = _named(part, entry)
    args = [*map(str, args)]
    if entry.startswith("@"):
        tool = TOOLS.get(entry[1:])
        if not tool or hold or not tool.accepts(args):
            raise CannotStart(f"{entry} {' '.join(args)}: launch の TOOLS に無い道具か、受け付けない引数")
        command, env = [sys.executable, str(HOME / (tool.path + pathlib.Path(__file__).suffix)), *args], {**os.environ, **(values or {})}      # 入口ではないので、手元の環境変数を全部渡す
        env = {k: v for k, v in env.items() if k not in MARKS} | {k: os.environ[k] for k in MARKS if k in os.environ}       # 目印は、values で外せない
    else:
        command, env = [str(pathlib.Path(root) / path), *args], child_env(part, values)
        if outside(root, path):
            raise CannotStart(f"{what}（{path}）は、script/gn/ の入口でないので起こさない")
        if why := unapproved(root, path, past=past):
            raise CannotStart(f"{what}: {why}")
    try:
        if hold:
            os.stat(command[0])
            if not os.access(command[0], os.X_OK):
                raise PermissionError(13, "実行の印が無い")
            with open(command[0], "rb") as f:
                if f.readline(200).endswith(b"\r\n"):
                    raise OSError(8, "1 行目の終わりが CRLF")
            command = [sys.executable, str(pathlib.Path(__file__).resolve()), "hold"]
        p = subprocess.Popen(command, cwd=root, env=env, start_new_session=True, stdin=subprocess.PIPE if hold else subprocess.DEVNULL, stdout=stdout, stderr=stderr)
        p.grace = grace
    except OSError as e:
        raise CannotStart(f"{what}（{path}）を走らせられない: {e.strerror or e}。実行の印（git update-index --chmod=+x）と、1 行目の #! に書いた道具と、"
                          "行の終わりが CRLF でない事を見る") from None
    if hold:                                                        # 起こす物は、引数でなく管で渡す。管は開けたままにし、閉じたら見張りが止める
        with contextlib.suppress(BrokenPipeError):
            p.stdin.write(json.dumps({"path": path, "args": args, "grace": GRACE if grace is None else grace, "past": past}).encode() + b"\n")
            p.stdin.flush()
    return p


def run(root: pathlib.Path, part: dict, entry: str, args=(), *, seconds: float, values: dict[str, str] | None = None, split: bool = False, show: bool = False,
        past: bool = False) -> Done:
    """終わる入口を 1 回走らせる。split は誤りの側の出力を分けて受け、show は走りながら出力を見せる。"""
    what, why = _named(part, entry)[1], ""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:     # 管で受けると、入口が残した子が握っている間、待ち続ける
        try:
            p = start(root, part, entry, args, values=values, stdout=out, stderr=err if split else subprocess.STDOUT, past=past)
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
            try:
                if entry.startswith("@") and p.poll() is None:                # 道具の起こした入口は別の組で動くので、先に合図を送り、道具に止めさせる
                    p.terminate()
                    with contextlib.suppress(subprocess.TimeoutExpired):
                        p.wait(SETTLE)
            finally:
                _kill(p)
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
            p.wait((p.grace or GRACE) + GRACE * 2)
    if p.poll() is None or _alive(p.pid):
        end(p.pid, p.poll, p.grace)
    p.wait()


def _hold() -> int:
    """start が管で渡した入口を走らせ、標準入力が閉じたら組ごと止める。起こした側は、管を持っているだけでよい。環境変数は、start が選んだ物だけが来ている。"""
    line = b""
    while not line.endswith(b"\n") and (c := os.read(0, 1)):        # 後ろは見張りが読むので、1 行だけを読む
        line += c
    try:
        told = json.loads(line)
        path, args, grace, past = told["path"], [*map(str, told["args"])], float(told["grace"]), told["past"] is True
    except (ValueError, TypeError, KeyError):
        sys.exit("launch hold は、launch.start が起こす。手で打つ物ではない")
    if outside(pathlib.Path.cwd(), path):                           # start が見た事を、直に打たれた時のために、もう一度見る
        sys.exit(f"{path} は、script/gn/ の入口でないので起こさない")
    if why := unapproved(pathlib.Path.cwd(), path, past=past):
        sys.exit(why)
    command = [os.path.abspath(path), *args]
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
    if sys.argv[1:] != ["hold"]:
        sys.exit("launch は道具から使う。手で打つ命令は無い")
    sys.exit(_hold())
