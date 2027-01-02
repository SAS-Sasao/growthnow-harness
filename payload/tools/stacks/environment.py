"""environment — 作り方の定義のとおりに、部品の試験に要る道具と DB をそろえ、試験の間に DB を初めの状態へ戻す。手元と CI で同じ物を使う。

  <命令> [--root 案件] [--component 部品]…    部品を書かなければ全部。打ち方の例は汎用版の手引き「作り方の定義」
    check      DB を起こす compose のファイル（env.services）の静的な確かめ。Docker は要らない
    prepare    check → 入口 setup と版の照らし（Docker が無くても全部の部品を見て、足りない物を最後にまとめて出す）→ DB を起こし、healthcheck の合格まで待つ → db_reset を 2 度 → 接続の値を CI の後の段へ渡す。
               途中で落ちるか止められたら、起こした DB を片付ける
    reset      db_reset を打つ。この道具が起こした DB が動いている時だけ
    down       この道具が起こした DB を、データごと消す

db_reset はデータを消すので、つなぐ先は人に書かせない。DB のファイルは中の番号だけを持ち、外の番号は Docker が空いている物から取る。
接続の値（一番外の x-env）は ${db.host}・${db.port}・${db.address} の穴で書き、道具が今動いている自分の組に聞いて埋める。
db_reset には、手元の接続の設定（環境変数）を渡さない。つなぐ先の Docker がこの機械の物でなければ、起こす・戻す・止めるのどれもしない。

試験の間に戻すとき（シナリオの 1 本ごと）は、次の形で呼ぶ。同じ DB を取り合うので、試験は 1 本ずつ回す。
  env = environment.Environment(root); env.reset(); env.values      # values は接続の値（部品と試験に環境変数で渡す）

定義の無い案件と同梱の部品は、今の CI と compose.yaml が用意するので、何もしない。
終了コード: 0 = そろった / 1 = 確かめの誤り・入口か DB の失敗 / 2 = 始められない（定義が使えない・Docker が無いか別の機械の物・DB をまだ起こしていない・
戻す入口が無い・入口を走らせられない）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import source_yaml as yaml  # noqa: E402
from stacks import definition as D  # noqa: E402
from stacks import launch  # noqa: E402

SAID = 1500                                                         # 字。まとめに写す、落ちた入口の出力の終わり
SECONDS = {"setup": 900, "up": 180, "db_reset": 120}                # 待つ秒の上限
# DB のファイルに書ける欄。ほかの組・機械・ファイルに手が届く欄と、起きない・2 つ起きる欄は、ここに入れない
TOP = ("services", "volumes", "x-env")
SERVICE = ("image", "build", "platform", "environment", "ports", "healthcheck", "volumes", "tmpfs", "command", "entrypoint", "user", "depends_on", "init",
           "shm_size", "ulimits", "mem_limit", "cap_add", "stop_grace_period")
# ---- 接続の値
NAME = re.compile(r"[A-Z][A-Z0-9_]*")
BOUND = re.compile(r"HOST|ADDR|SERVER|PORT|URL|URI|DSN|SERVICE|SOCKET|ENDPOINT")      # 名前がつなぐ先を表す。穴で書く
PLAIN = re.compile(r"(?!\d+$|localhost$)[A-Za-z0-9_-]+", re.I)                         # 穴の無い値
SECRET = re.compile(r"PASS|PWD|SECRET|TOKEN|KEY")
HOLE = re.compile(r"\$\{([^${}]*)\}")
MARKS = {"address": "\x01", "host": "\x02", "port": "\x03"}         # 穴を 1 文字に置き換えて、前後の形を見る
# 穴のある値の形の決まり。どれかに当たれば止める
SHAPES = {
    "つなぐ先の名前（:// @ host= server= の後）が穴でない":
        r"(?:://(?:[^/@\x01-\x03]*@)?+|@(?:\w+\()?+|(?:host|hostaddr|server|data source|addr|address)\s*=\s*+)(?![\x01\x02])",
    "番号（port= の後）が穴でない": r"port\s*=\s*+(?!\x03)",
    "穴の前に、つなぐ先の区切り（/ @ ( =）が無い": r"(?:^|[^/@(=\s])\s*[\x01\x02]",
    "host の穴の後に port の穴が無い": r"(?<![=\s])\x02(?![:,]\x03)|\x02(?![:,]\x03|$|[;&\s])",
    "穴の後ろに、別の先や名前の続きがある": r"[\x01\x03](?!$|[/?;)&\s])",
    "穴のほかに、住所か番号がある": r"localhost|[\w-]\.[\w-]|::|[:,]\s*\d|\$",
}
ORACLE = re.compile(r"jdbc:oracle:\w+:(?:[\w-]+/[\w-]+)?@(?://)?\x01(?:[:/][A-Za-z]\w*)?")            # 番号の後に : で名前が付く形があるので、形の全部で見る
LOCAL = ("unix://", "npipe://")                                     # この機械の Docker


class Failed(Exception):
    """そろえられない（終了コード 1）。said は落ちた入口の出力の終わり、note は渡さなかった環境変数の名前。"""

    def __init__(self, why: str, said: str = "", note: str = ""):
        super().__init__("\n".join(filter(None, [why, note])))
        self.why, self.said, self.note = why, said, note


class CannotRun(Exception):
    """始められない（終了コード 2）。"""


# ---------------------------------------------------------------- DB のファイル
def _pinned(image) -> bool:
    if not isinstance(image, str) or "$" in image:
        return False
    return image.rpartition("/")[2].partition(":")[2] not in ("", "latest")                       # 指紋（名前@sha256:…）も、: の後ろがあるので通る


def _inner(row) -> str | None:
    """ports の 1 行の、中の番号。外の番号や住所まで書いた行は None。"""
    if isinstance(row, dict):
        row = row.get("target") if set(row) <= {"target", "protocol"} and row.get("protocol", "tcp") == "tcp" else None
    m = re.fullmatch(r"(\d{1,5})(?:/tcp)?", str(row)) if isinstance(row, (int, str)) and not isinstance(row, bool) else None
    return m[1] if m else None


def _lent(value, at: str) -> list[str]:
    """手元の環境変数を読む所。$$ は入れ物の中で読む変数なので、数えない。"""
    if isinstance(value, dict):
        return [x for k, v in value.items() for x in _lent(v, f"{at}.{k}")]
    if isinstance(value, list):
        return [x for v in value for x in _lent(v, at)]
    return [at] if isinstance(value, str) and "$" in value.replace("$$", "") else []


def _unset(have) -> list[str]:
    """値の無い環境変数。compose は、手元の同じ名前の値を入れる。"""
    if isinstance(have, dict):
        return [str(k) for k, v in have.items() if v is None]
    return [str(x) for x in have if "=" not in str(x)] if isinstance(have, list) else []


def _borrowed(row) -> bool:
    """手元のフォルダを、書ける形で付けているか。"""
    if isinstance(row, dict):
        return row.get("type") not in ("volume", "tmpfs") and row.get("read_only") is not True
    source, colon, rest = str(row).partition(":")
    return bool(colon) and not re.fullmatch(r"[A-Za-z0-9][\w.-]*", source) and "ro" not in rest.partition(":")[2].split(",")


def _services(data) -> dict[str, dict]:
    have = data.get("services") if isinstance(data, dict) else None
    return {str(k): v if isinstance(v, dict) else {} for k, v in have.items()} if isinstance(have, dict) else {}


def _ports(service: dict) -> list[str]:
    rows = service.get("ports")
    return [p for p in map(_inner, rows) if p] if isinstance(rows, list) else []


def _values(data: dict) -> dict[str, str]:
    have = data.get("x-env")
    return {str(k): str(v) for k, v in have.items()} if isinstance(have, dict) else {}


def _holes(text: str) -> list[tuple[str, str]]:
    """値の中の穴（services の名前, host か port か address）。"""
    return [(h.rpartition(".")[0], h.rpartition(".")[2]) for h in HOLE.findall(text)]


def fill(data: dict, ports: dict[str, str]) -> dict[str, str]:
    """接続の値。ports は、services の名前 → 今の外の番号。"""
    at = {k: {"host": "127.0.0.1", "port": p, "address": f"127.0.0.1:{p}"} for k, p in ports.items()}
    return {k: HOLE.sub(lambda m: at[m[1].rpartition(".")[0]][m[1].rpartition(".")[2]], v) for k, v in _values(data).items()}


def served(text: str) -> str:
    """Docker に渡す中身。x-env を除き、外の番号を空きまかせ・この機械だけ（127.0.0.1）にする。ほかは書かれた字のまま渡す。"""
    data, top = yaml.safe_load(text), yaml.compose(text, Loader=yaml.SafeLoader)
    top.value = [(k, v) for k, v in top.value if k.value != "x-env"]
    for name, service in next(v for k, v in top.value if k.value == "services").value:
        ports = [yaml.ScalarNode("tag:yaml.org,2002:str", f"127.0.0.1::{p}", style='"') for p in _ports(_services(data)[name.value])]
        service.value = [(k, v) for k, v in service.value if k.value != "ports"]
        if ports:
            service.value.append((yaml.ScalarNode("tag:yaml.org,2002:str", "ports"), yaml.SequenceNode("tag:yaml.org,2002:seq", ports)))
    return yaml.serialize(top, Dumper=yaml.SafeDumper, allow_unicode=True)


def check_services(data, name: str) -> list[str]:
    """DB を起こす compose のファイルの誤り。読めた中身をそのまま見る（Docker は要らない）。"""
    out: list[str] = []

    def bad(where: str, why: str) -> None:
        out.append(f"{name} の {where}: {why}")

    def known(at: str, have, names: tuple[str, ...]) -> None:
        for k in have:
            if k not in names:
                bad(f"{at}{k}", f"ここには書けない（書けるのは {'・'.join(names)}）")

    if not _services(data):
        bad("services", "起こす物が 1 つも無い")
        return out
    known("", data, TOP)
    for key, s in data["services"].items():
        at = f"services.{key}"
        if not isinstance(s, dict):
            bad(at, "欄の組で書く")
            continue
        known(f"{at}.", s, SERVICE)
        if "build" not in s and not _pinned(s.get("image")):
            bad(f"{at}.image", "版を固定する（mysql:8.4 の形。latest・版なし・変数は、手元と CI で違う物が起きる）")
        health = s.get("healthcheck")
        if not isinstance(health, dict) or health.get("test") in (None, "", [], ["NONE"]) or health.get("disable"):
            bad(f"{at}.healthcheck", "起きたことの確かめ方を書く（無いと、起きる前に試験が始まる）")
        for where in dict.fromkeys([*_lent({k: v for k, v in s.items() if k not in ("image", "volumes")}, at), *(f"{at}.environment.{k}" for k in _unset(s.get("environment")))]):
            bad(where, "手元の環境変数を読む形（$ の付く名前・値の無い環境変数）は書けない。手元と CI で違う DB になる。入れ物の中で読む変数は $$ と書く")
        for field in ("ports", "volumes"):
            if not isinstance(s.get(field) or [], list):
                bad(f"{at}.{field}", "並びで書く")
        if isinstance(s.get("ports"), list) and (odd := [str(p) for p in s["ports"] if not _inner(p)]):
            bad(f"{at}.ports", f"DB の中の番号だけを書く（\"3306\" の形）。外の番号は道具が決める: {'・'.join(odd)}")
        if isinstance(s.get("volumes"), list) and (odd := [str(v) for v in s["volumes"] if _borrowed(v)]):
            bad(f"{at}.volumes", f"手元のフォルダを付けるのは、読むだけ（:ro）の時だけ。開発用のデータの上で db_reset が走る: {'・'.join(odd)}")
    volumes = data.get("volumes") or {}
    if not isinstance(volumes, dict):
        bad("volumes", "名前だけの組で書く")
    for key in [k for k, v in volumes.items() if v] if isinstance(volumes, dict) else []:
        bad(f"volumes.{key}", "名前だけを書く（external・name・driver_opts は、止めるときに、ほかと共有するデータまで消す）")
    _check_values(data, bad)
    return out


def _check_values(data: dict, bad) -> None:
    """接続の値。値そのものは出さない（合言葉が入る）。"""
    values = data.get("x-env")
    if not isinstance(values, dict) or not values:
        bad("x-env", "接続の値を「名前: 値」で書く")
        return
    for k, v in values.items():
        at = f"x-env.{k}"
        if not isinstance(k, str) or not NAME.fullmatch(k) or launch.taken(k):
            bad(at, "使えない名前（大文字の英字から始まる英数字と _ 。PATH や GITHUB_ などの、機械と汎用版が使う名前は書けない）")
        elif isinstance(v, bool) or not isinstance(v, (str, int)) or not str(v).strip() or not str(v).isprintable():
            bad(at, "空でない 1 行の文字で書く（true などは引用符で囲む）")
        elif why := _value_error(k, str(v), data):
            bad(at, why)
    if not any(_holes(str(v)) for v in values.values()):
        bad("x-env", "つなぐ先の穴（${db.host}・${db.port}・${db.address}。db は services の名前）が 1 つも無い")


def _value_error(name: str, text: str, data: dict) -> str | None:
    holes = _holes(text)
    if not holes:
        if BOUND.search(name):
            return "つなぐ先を表す名前なので、穴（${db.host}・${db.port}・${db.address}）で書く。番号は起こすたびに変わり、直に書くと別の DB につながる"
        return None if PLAIN.fullmatch(text) else "穴の無い値は、英数字と _ と - だけで書く（数字だけと localhost は書けない）。つなぐ先は穴で書く"
    for service, part in holes:
        if part not in MARKS or service not in _services(data):
            return f"知らない穴 {service}.{part}（書けるのは、services の名前に .host・.port・.address を付けた物）"
        if len(_ports(_services(data)[service])) != 1:
            return f"services.{service}.ports に、中の番号を 1 つだけ書く（穴の番号が決まらない）"
    marked = HOLE.sub(lambda m: MARKS[m[1].rpartition(".")[2]], text)
    if marked in MARKS.values() or ORACLE.fullmatch(marked.replace(MARKS["host"] + ":" + MARKS["port"], MARKS["address"])):
        return None
    if MARKS["address"] not in marked and not (MARKS["host"] in marked and MARKS["port"] in marked):
        return "host と port の穴を両方書くか、address の穴を書く（片方だけでは、既定の番号の別の DB につながる）"
    return next((f"{why}。つなぐ先は穴だけで書く" for why, shape in SHAPES.items() if re.search(shape, marked, re.I)), None)


def check_versions(tools: list[dict], text: str) -> list[str]:
    """入口 setup が書いた「名前・タブ・版」と env.tools の照らし。版は点で区切った単位で、書いた分だけを見る。"""
    out, have = [], {}
    for line in filter(str.strip, text.removeprefix("\ufeff").splitlines()):
        name, _, version = (x.strip() for x in line.partition("\t"))
        if not name or not version:
            out.append(f"versions.txt の行が「名前・タブ・版」でない: {line}")
        elif name in have:
            out.append(f"versions.txt に {name} が 2 度ある。使う方だけを書く")
        else:
            have[name] = version
    for t in tools:
        want, got = t["version"].split("."), have.get(t["name"])
        if got is None:
            out.append(f"道具 {t['name']} の入った版が、versions.txt に無い")
        elif got.removeprefix("v").split(".")[:len(want)] != want:
            out.append(f"道具 {t['name']} は {t['version']} と決めたのに、入った版は {got}")
    return out


# ---------------------------------------------------------------- 走らせる
def group(root: pathlib.Path, services: str) -> str:
    """compose の組の名前。作業場所とファイルごとに変え、ほかの組を止めたり戻したりしない。"""
    return "gn-env-" + hashlib.sha256(f"{root.resolve()}\0{services}".encode()).hexdigest()[:12]


class Environment:
    """選んだ部品の道具と DB。定義の無い案件と同梱の部品だけなら、何も持たない（どの命令も何もしない）。"""

    def __init__(self, root: pathlib.Path, names: list[str] | None = None, past: bool = False):
        self.root, self.notes, self.past = pathlib.Path(root).resolve(), [], past        # past は launch と同じ
        self.parts: list[dict] = []
        self.files: dict[str, dict] = {}                            # env.services のファイル → 中身
        self.values: dict[str, str] = {}                            # 部品と試験に環境変数で渡す、接続の値。reset と prepare が、今の番号で入れ直す
        self._texts: dict[str, str] = {}
        self._engine = ""                                           # つなぐ先の Docker
        if not self.root.is_dir():
            raise CannotRun(f"案件のフォルダが無い: {root}")
        d = D.load(self.root)
        if not d.own:
            self.notes.append("作り方の定義が無い案件。道具と DB は今の CI と compose.yaml が用意するので、何もしない")
            return
        have = {c.id: c.data for c in d.components}
        if lost := [n for n in names or [] if n not in have]:
            raise CannotRun(f"部品 {'・'.join(lost)} は作り方の定義に無い（ある: {'・'.join(have)}）")
        chosen = [have[n] for n in dict.fromkeys(names or have)]
        self.notes += [f"同梱の部品 {c['id']} の道具と DB は、今の CI と compose.yaml が用意する" for c in chosen if "bundle" in c]
        chosen = [c for c in chosen if "bundle" not in c]
        shared = {s for c in chosen if (s := self.services(c))}
        # 同じ DB を使う部品は、片方だけが db_reset を持つ。選んでいなくても、戻すのに要る
        chosen += [c for c in have.values() if c not in chosen and "bundle" not in c and self.services(c) in shared and self.entry(c, "db_reset")]
        self.parts = [c for c in have.values() if c in chosen]
        for s in filter(None, map(self.services, self.parts)):
            if s not in self.files:
                self._read(s)

    @staticmethod
    def services(c: dict) -> str | None:
        return (c.get("env") or {}).get("services")

    @staticmethod
    def entry(c: dict, name: str) -> str | None:
        return (c.get("entry") or {}).get(name)

    def _read(self, name: str) -> None:
        try:
            self._texts[name] = (self.root / name).read_text(encoding="utf-8")
            self.files[name] = yaml.safe_load(self._texts[name])
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
            raise CannotRun(f"{name} が読めない: {' '.join(str(e).split())[:300]}") from None

    # ---- 命令
    def check(self) -> list[str]:
        out = [line for name, data in self.files.items() for line in check_services(data, name)]
        if out:
            return out
        seen: dict[str, tuple[str, str]] = {}
        for name, data in self.files.items():
            for k, v in _values(data).items():
                value, first = seen.setdefault(k, (v, name))
                if first != name and (value != v or any(part != "host" for _, part in _holes(v))):
                    out.append(f"接続の値 {k} が、{first} と {name} で違う DB を指す。名前を分ける")
        return out

    def prepare(self) -> None:
        self._agreed()
        lacks: list[Exception] = []                                 # 人に頼む物を 1 度に出す。1 つ目で止まると、頼み直しが部品の数だけ起きる
        if self.files and not shutil.which("docker"):
            lacks.append(CannotRun(self._no_docker()))              # Docker が無くても、道具は見られる。別の機械の Docker なら、ここで止まる
        else:
            self._local()
        for c in self.parts:
            try:
                self._setup(c)
            except (Failed, CannotRun) as e:
                lacks.append(e)
        if lacks:                                                   # 1 つでも足りなければ、DB は起こさない
            raise (CannotRun if any(isinstance(e, CannotRun) for e in lacks) else Failed)(_summary(lacks))
        begun: list[str] = []
        try:
            for name in self.files:
                begun.append(name)
                self._up(name)
            self._twice()
        except BaseException:                                       # 止められた時も、次の回に前の行を残さない
            left = [n for n in begun if self._docker(n, "down", "-v", "--remove-orphans").returncode]
            print(f"起こした DB を片付けられない: {'・'.join(left)}" if left else "起こした DB は片付けた", file=sys.stderr, flush=True)
            raise
        if self.values and (later := os.environ.get("GITHUB_ENV")):  # GitHub の後の段に渡す
            with open(later, "a", encoding="utf-8") as f:
                f.writelines(f"{k}={v}\n" for k, v in sorted(self.values.items()))

    def reset(self) -> None:
        """全部の db_reset を 1 度ずつ。つなぐ先は、呼ばれるたびに自分の組に聞く。"""
        self.start()
        if lost := self.unreset():
            raise CannotRun("\n".join(lost))
        self._reset()

    def down(self) -> None:
        self._local()
        for name in self.files:
            if self._docker(name, "down", "-v", "--remove-orphans").returncode:
                raise Failed(f"{name} の DB を止められない")

    def start(self) -> None:
        """書き間違いと、つなぐ先の Docker を、何も起こさないうちに見る。"""
        self._agreed()
        self._local()

    def _agreed(self) -> None:
        """DB のファイルの書き間違いが無く、入口が承認された物か。"""
        if out := self.check():
            raise Failed("\n".join(out))
        for c in self.parts:                                        # 承認の前の入口なら、DB も起こさない（入口を起こす時にも、launch がまた見る）
            for path in filter(None, (self.entry(c, "setup"), self.entry(c, "db_reset"))):
                if why := launch.unapproved(self.root, path, past=self.past):
                    raise CannotRun(why)

    def unreset(self) -> list[str]:
        """戻す部品が 1 つも無い DB と、その理由。"""
        out = []
        for name in self.files:
            users = [c for c in self.parts if self.services(c) == name]
            if not any(self.entry(c, "db_reset") for c in users):
                out.append(f"{name} の DB は戻していない。db_reset が無い理由: " + "・".join(f"{c['id']}（{(c.get('absent') or {}).get('db_reset')}）" for c in users))
        return out

    # ---- 中身
    def _twice(self) -> None:
        for line in self.unreset():
            print(line, flush=True)
        for turn in ("", "2 度目の "):                                # 空の DB と、表のある DB の両方から戻せるか
            try:
                self._reset()
            except Failed as e:
                raise Failed(f"{turn}{e}" + ("。表のある DB からも戻せる形にする（作る前に消す）" if turn else "")) from None
        if done := [c["id"] for c in self.parts if self.entry(c, "db_reset")]:
            print(f"db_reset を 2 度打った（{'・'.join(done)}）。前のデータが消えたかは見ていない", flush=True)

    def _reset(self) -> None:
        at = {name: self._connect(name) for name in self.files}     # 1 つでも動いていなければ、どれも打たない
        self.values = {k: v for values in at.values() for k, v in values.items()}
        for c in self.parts:
            if self.entry(c, "db_reset"):
                self._run(c, "db_reset", values={"DOCKER_HOST": self._engine, **at[self.services(c)]})

    def _connect(self, name: str) -> dict[str, str]:
        """今動いている自分の組に番号を聞いて、接続の値を作る。"""
        data, ports = self.files[name], {}
        up = self._docker(name, "ps", "--services", "--status", "running", quiet=True)
        if up.returncode or not set(_services(data)) <= set(up.stdout.split()):
            raise CannotRun(f"{name} の DB が動いていないので、db_reset を打たない。先に prepare を打つ")
        for service in dict.fromkeys(s for v in _values(data).values() for s, _ in _holes(v)):
            inner = _ports(_services(data)[service])[0]
            said = self._docker(name, "port", service, inner, quiet=True)
            m = re.fullmatch(r"127\.0\.0\.1:([1-9]\d*)", said.stdout.strip())
            if not m:
                raise CannotRun(f"{name} の {service} が、番号 {inner} を出していない（起こした後にファイルが変わった）。prepare を打ち直す")
            ports[service] = m[1]
        return fill(data, ports)

    def _local(self) -> None:
        """Docker がこの機械の物か。違えば、起こす所と db_reset の打つ先が別の機械になる。"""
        if not self.files or self._engine:
            return
        if not shutil.which("docker"):
            raise CannotRun(self._no_docker())
        said = subprocess.run(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], capture_output=True, text=True)
        if said.returncode or not said.stdout.startswith(LOCAL):    # DOCKER_HOST・DOCKER_CONTEXT の指す先も、ここに出る
            raise CannotRun("つなぐ先の Docker が、この機械の物（unix://）でない。環境変数 DOCKER_HOST・DOCKER_CONTEXT と docker context を、この機械の物に戻す")
        self._engine = said.stdout.strip()                          # この後は、どの命令も入口も、この Docker だけを使う

    def _no_docker(self) -> str:
        return f"Docker が無いので、{'・'.join(self.files)} の DB を扱えない"

    def _setup(self, c: dict) -> None:
        tools = (c.get("env") or {}).get("tools") or []
        if not self.entry(c, "setup"):
            if tools:
                why = (c.get("absent") or {}).get("setup")
                print(f"部品 {c['id']}: 道具の版（{_names(tools)}）は照らしていない。setup が無い理由: {why}", flush=True)
            return
        with tempfile.TemporaryDirectory(prefix="gn-env-") as tmp:
            self._run(c, "setup", tmp, values={})
            text = pathlib.Path(tmp, "versions.txt")
            have = text.read_text(encoding="utf-8", errors="replace") if text.is_file() else ""
        if out := check_versions(tools, have):
            raise Failed(f"部品 {c['id']} の setup: " + "\n".join(out))
        print(f"部品 {c['id']}: 道具をそろえた（{'・'.join(' '.join(x.split()) for x in have.splitlines()) or '版の決めなし'}）", flush=True)

    def _up(self, name: str) -> None:
        if self._docker(name, "up", "-d", "--wait", "--wait-timeout", str(SECONDS["up"])).returncode:
            log = self._docker(name, "logs", "--no-color", "--tail", "100", quiet=True).stdout
            for word in (v for k, v in _values(self.files[name]).items() if SECRET.search(k)):
                log = log.replace(word, "***")
            print(log, flush=True)
            raise Failed(f"{name} の DB が起きない（上の記録を見る）")
        print(f"{name}: DB が起きた（組 {group(self.root, name)}）", flush=True)

    def _docker(self, name: str, *args: str, quiet: bool = False) -> subprocess.CompletedProcess:
        """自分の組に docker compose を打つ。手元の COMPOSE_ の設定と .env は読ませない。"""
        env = {k: v for k, v in os.environ.items() if not k.startswith(("COMPOSE_", "DOCKER_")) or k == "DOCKER_CONFIG"}
        return subprocess.run(["docker", "compose", "-p", group(self.root, name), "--env-file", os.devnull, "--project-directory", str((self.root / name).parent),
                               "-f", "-", *args], cwd=self.root, env={**env, "DOCKER_HOST": self._engine}, input=served(self._texts[name]), text=True,
                              encoding="utf-8", errors="replace", stdout=subprocess.PIPE if quiet else None, stderr=subprocess.STDOUT if quiet else None)

    def _run(self, c: dict, name: str, *args: str, values: dict[str, str]) -> None:
        """入口を打つ。db_reset が docker compose を名前だけで打てるように、自分の組と、services の名前だけのファイルも渡す。"""
        with tempfile.TemporaryDirectory(prefix="gn-env-") as tmp:
            if services := self.services(c):
                only = pathlib.Path(tmp, "compose.yaml")
                only.write_text(json.dumps({"services": {s: {"image": "already-up"} for s in _services(self.files[services])}}), encoding="utf-8")
                values = {**values, "COMPOSE_PROJECT_NAME": group(self.root, services), "COMPOSE_FILE": str(only)}
            got = launch.run(self.root, c, name, args, values=values, seconds=SECONDS[name], show=True, past=self.past)
        if not got.started:
            raise CannotRun(got.why)
        if not got.ok:
            why, _, note = got.why.partition("\n")
            raise Failed(why, got.out.strip()[-SAID:], note)


def _summary(lacks: list[Exception]) -> str:
    """足りない物のまとめ。部品ごとに、訳と、入口が最後に言った事を並べる。渡さなかった環境変数の名前は、1 度だけ書く。"""
    out = [f"足りない物がある（{len(lacks)} 件）。全部そろえてから打ち直す。DB は起こしていない"]
    for e in lacks:
        out.append(f"■ {e.why if isinstance(e, Failed) else e}")
        if said := getattr(e, "said", ""):
            out += ["  " + line for line in said.splitlines()]
    return "\n".join([*out, *dict.fromkeys(e.note for e in lacks if isinstance(e, Failed) and e.note)])


def _names(tools: list[dict]) -> str:
    return "・".join(f"{t['name']} {t['version']}" for t in tools)


def _leave(number: int, _frame) -> None:
    raise SystemExit(128 + number)                                  # 片付け（finally と except）を通って終わる


def _hand_over(env: Environment, path: pathlib.Path) -> None:
    """戻した後の接続の値を、新しいファイルに書く。書けない所なら、戻す前に止まる。落ちたら、作ったファイルを消す。"""
    if launch.inside(env.root, path):
        raise CannotRun(f"接続の値を {path} に書かない。案件の外（一時フォルダなど）の、まだ無い名前を渡す")
    try:
        f = os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8")       # O_EXCL: 今あるファイルとリンクには書かない
    except OSError as e:
        raise CannotRun(f"接続の値を {path} に書けない（{e.strerror}）。まだ無い名前を渡す") from None
    try:
        with f:
            env.reset()
            json.dump(env.values, f, ensure_ascii=False)
    except BaseException:                                           # 止める合図（SystemExit）でも残さない
        path.unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("check", "prepare", "reset", "down"))
    ap.add_argument("--root", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parents[2])
    ap.add_argument("--component", action="append", help="部品の名前。何度でも書ける")
    ap.add_argument("--past", action="store_true", help="人がいない間でも、main が前に指した版の入口を通す（確定した時の赤を、写しで見直す時だけ）")
    ap.add_argument("--values", type=pathlib.Path, metavar="ファイル", help="reset の後の接続の値を JSON で書く、新しいファイル（本人だけが読める）")
    a = ap.parse_args(argv)
    if a.values and a.command != "reset":
        ap.error("--values は reset だけで使う")
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, _leave)
    try:
        env = Environment(a.root, a.component, a.past)
        for note in env.notes:
            print(note)
        if a.values:
            _hand_over(env, a.values)
        elif a.command != "check":
            getattr(env, a.command)()
        elif out := env.check():
            raise Failed("\n".join(out))
        if env.parts:
            print(f"{a.command}: 部品 {'・'.join(c['id'] for c in env.parts)}。DB のファイル {len(env.files)} 件")
        return 0
    except Failed as e:
        print(f"environment: {e}", file=sys.stderr)
        return 1
    except (CannotRun, D.DefinitionError) as e:
        print(f"environment: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
