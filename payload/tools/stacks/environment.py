"""environment — 作り方の定義のとおりに、部品の試験に要る道具と DB をそろえ、試験の間に DB を初めの状態へ戻す。手元と CI で同じ物を使う。

  <命令> [--root 案件] [--component 部品]…    部品を書かなければ全部。打ち方の例は汎用版の手引き「作り方の定義」
    check      DB を起こす compose のファイル（env.services）の静的な確かめ。Docker は要らない
    prepare    check → 入口 setup と版の照らし → DB を起こし、healthcheck の合格まで待つ → db_reset を 2 度 → 接続の値を CI の後の段へ渡す
    reset      db_reset を打つ。この道具が起こした DB が動いている時だけ
    down       この道具が起こした DB を、データごと消す

試験の間に戻すとき（シナリオの 1 本ごと）は、初めに 1 度だけ作って何度も呼ぶ。試験を並べて回すと同じ DB を取り合うので、1 本ずつ回す。
  env = environment.Environment(root); env.reset(); env.values      # values は接続の値（部品と試験に環境変数で渡す）

接続の値は compose のファイルの一番外の x-env に書く。手元の設定より勝つので、開発用や本番の DB につながらない。
定義の無い案件と同梱の部品は、今の CI と compose.yaml が用意するので、何もしない。
終了コード: 0 = そろった / 1 = 確かめの誤り・入口か DB の失敗 / 2 = 始められない（定義が使えない・Docker が無い・DB をまだ起こしていない）。
"""
from __future__ import annotations

import argparse
import hashlib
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

SECONDS = {"setup": 900, "up": 180, "db_reset": 120}                # 待つ秒の上限
LOCAL = ("127.0.0.1", "localhost", "[::1]", "::1")
NAME = re.compile(r"[A-Z][A-Z0-9_]*")
TAKEN = re.compile(r"(?:GITHUB|RUNNER|ACTIONS|GN|GROWTHNOW|HARNESS|COMPOSE|DOCKER|LD|GIT|CI)_.*|PATH|HOME|SHELL|USER|CI|IFS|ENV|BASH_ENV|TMPDIR")    # 道具と箱が使う名前
ADDRESS = re.compile(r"(?:127\.0\.0\.1|localhost|\[::1\])[:,](\d+)")                  # 値の中の、この機械の番号
REMOTE = re.compile(r"(?:://(?:[^/\s]*@)?|@tcp\()(\[[^\]]*\]|[^/:?;,)\s]*)")          # 値の中の、つなぐ先の名前


class Failed(Exception):
    """そろえられない（終了コード 1）。"""


class CannotRun(Exception):
    """始められない（終了コード 2）。"""


# ---------------------------------------------------------------- 静的な確かめ
def _pinned(image) -> bool:
    if not isinstance(image, str) or "$" in image:
        return False
    tag = image.rpartition("/")[2].partition(":")[2]
    return tag not in ("", "latest")                                # 指紋（名前@sha256:…）も、: の後ろがあるので通る


def _published(rows) -> tuple[set[str], list[str]]:
    """(外から見える番号, 番号の決まらない書き方)。"""
    ports, odd = set(), []
    for row in rows or []:
        text = str(row.get("published", "")) if isinstance(row, dict) else str(row).partition("/")[0].rpartition(":")[0].rpartition(":")[2]
        if text.isdigit():
            ports.add(text)
        else:
            odd.append(str(row))
    return ports, odd


def _services(data: dict) -> dict:
    have = data.get("services")
    return {k: v if isinstance(v, dict) else {} for k, v in have.items()} if isinstance(have, dict) else {}


def ports_of(data: dict) -> set[str]:
    return set().union(*(_published(s.get("ports"))[0] for s in _services(data).values()))


def values_of(data: dict) -> dict[str, str]:
    have = data.get("x-env")
    return {str(k): str(v) for k, v in have.items()} if isinstance(have, dict) else {}


def check_services(data, name: str) -> list[str]:
    """DB を起こす compose のファイルの誤り。読めた中身をそのまま見る（Docker は要らない）。"""
    out: list[str] = []

    def bad(where: str, why: str) -> None:
        out.append(f"{name} の {where}: {why}")

    if not isinstance(data, dict) or not _services(data):
        bad("services", "起こす物が 1 つも無い")
        return out
    if "include" in data:
        bad("include", "ほかのファイルを取り込まず、1 つのファイルに書く（取り込んだ先を確かめられない）")
    for key, s in _services(data).items():
        at = f"services.{key}"
        if "extends" in s:
            bad(f"{at}.extends", "ほかの定義を引かず、1 つのファイルに書く（引いた先を確かめられない）")
        if "build" not in s and not _pinned(s.get("image")):
            bad(f"{at}.image", "版を固定する（mysql:8.4 の形。latest・版なし・変数は、手元と CI で違う物が起きる）")
        health = s.get("healthcheck")
        if not isinstance(health, dict) or health.get("test") in (None, "", [], ["NONE"]) or health.get("disable"):
            bad(f"{at}.healthcheck", "起きたことの確かめ方を書く（無いと、起きる前に試験が始まる）")
        if "container_name" in s:
            bad(f"{at}.container_name", "名前を決めない（同じ機械のほかの作業場所とぶつかる）")
        if odd := _published(s.get("ports"))[1]:
            bad(f"{at}.ports", f"外の番号を 1 つずつ決めて書く（\"127.0.0.1:3306:3306\" の形）: {'・'.join(odd)}")
    for key, v in (data.get("volumes") or {}).items():
        if isinstance(v, dict) and (v.get("external") or v.get("name")):
            bad(f"volumes.{key}", "external と name を書かない（止めるときに、ほかと共有するデータまで消す）")
    _check_values(data, bad)
    return out


def _check_values(data: dict, bad) -> None:
    values, ports, used = data.get("x-env"), ports_of(data), 0
    if not isinstance(values, dict) or not values:
        bad("x-env", "接続の値を「名前: 値」で書く（無いと、db_reset が手元の設定の DB につなぐ）")
        return
    for k, v in values.items():
        at = f"x-env.{k}"
        if not isinstance(k, str) or not NAME.fullmatch(k) or TAKEN.fullmatch(k):
            bad(at, "使えない名前（大文字の英字から始まる英数字と _ 。PATH や GITHUB_ などの、機械と汎用版が使う名前は書けない）")
            continue
        if isinstance(v, bool) or not isinstance(v, (str, int)) or not str(v).strip() or not str(v).isprintable():
            bad(at, "空でない 1 行の文字で書く（数や true は引用符で囲む）")
            continue
        text = str(v)
        hosts = [text] if re.search(r"HOST(?:NAME)?$", k) else REMOTE.findall(text)
        if far := [h for h in hosts if h not in LOCAL]:
            bad(at, f"つなぐ先は、この機械（127.0.0.1）だけ。db_reset がデータを消すので、外の DB を書かない: {'・'.join(far)}")
        mine = ([text] if k.endswith("PORT") and text.isdigit() else []) + ADDRESS.findall(text)
        used += len(mine)
        if lost := [p for p in mine if p not in ports]:
            bad(at, f"番号 {'・'.join(lost)} を、このファイルの ports が出していない。同じ機械の別の DB（開発用など）につながる")
    if not used:
        bad("x-env", "つなぐ番号（ポート）をどこにも書いていない。既定の番号は、同じ機械の別の DB につながりうる")


def check_versions(tools: list[dict], text: str) -> list[str]:
    """入口 setup が書いた「名前・タブ・版」と env.tools の照らし。版は点で区切った単位で、書いた分だけを見る。"""
    out, have = [], {}
    for line in filter(str.strip, text.splitlines()):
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
def _group(root: pathlib.Path, services: str) -> str:
    """compose の組の名前。作業場所とファイルごとに変え、ほかの組を止めたり戻したりしない。"""
    return "gn-env-" + hashlib.sha256(f"{root.resolve()}\0{services}".encode()).hexdigest()[:12]


class Environment:
    """選んだ部品の道具と DB。定義の無い案件と同梱の部品だけなら、何も持たない（どの命令も何もしない）。"""

    def __init__(self, root: pathlib.Path, names: list[str] | None = None):
        self.root, self.notes = pathlib.Path(root).resolve(), []
        self.parts: list[dict] = []
        self.files: dict[str, dict] = {}                            # env.services のファイル → 中身
        self._seen = False                                          # 起こした DB が動いていると確かめたか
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
                self.files[s] = self.read(s)

    @staticmethod
    def services(c: dict) -> str | None:
        return (c.get("env") or {}).get("services")

    @staticmethod
    def entry(c: dict, name: str) -> str | None:
        return (c.get("entry") or {}).get(name)

    def read(self, name: str) -> dict:
        try:
            return yaml.safe_load((self.root / name).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
            raise CannotRun(f"{name} が読めない: {' '.join(str(e).split())[:300]}") from None

    @property
    def values(self) -> dict[str, str]:
        """部品と試験に環境変数で渡す、接続の値。"""
        return {k: v for data in self.files.values() for k, v in values_of(data).items()}

    # ---- 命令
    def check(self) -> list[str]:
        out = [line for name, data in self.files.items() for line in check_services(data, name)]
        if out:
            return out
        values, ports = {}, {}
        for name, data in self.files.items():
            for k, v in values_of(data).items():
                if values.setdefault(k, (v, name))[0] != v:
                    out.append(f"接続の値 {k} が、{values[k][1]} と {name} で違う。名前を分ける")
            out += [f"外の番号 {p} が、{ports[p]} と {name} の両方にある。一緒に起こせない" for p in sorted(ports_of(data)) if ports.setdefault(p, name) != name]
        return out

    def prepare(self) -> None:
        self._sound()
        for c in self.parts:
            self._setup(c)
        for name in self.files:
            self._up(name)
        for turn in ("", "2 度目の "):                                # 空の DB と、表のある DB の両方から戻せるか
            try:
                self.reset()
            except Failed as e:
                raise Failed(f"{turn}{e}" + ("。表のある DB からも戻せる形にする（作る前に消す）" if turn else "")) from None
        if self.values and (later := os.environ.get("GITHUB_ENV")):  # GitHub の後の段に渡す
            with open(later, "a", encoding="utf-8") as f:
                f.writelines(f"{k}={v}\n" for k, v in sorted(self.values.items()))

    def reset(self) -> None:
        """全部の db_reset を 1 度ずつ。データを消すので、自分が起こした DB にだけ打つ。"""
        if not self._seen:
            self._sound()
            for name, data in self.files.items():
                up = self._docker(name, "ps", "--services", "--status", "running", quiet=True)
                if up.returncode or not set(_services(data)) <= set(up.stdout.split()):
                    raise CannotRun(f"{name} の DB が動いていないので、db_reset を打たない（別の DB のデータを消さない）。先に prepare を打つ")
            self._seen = True
        for c in self.parts:
            if self.entry(c, "db_reset"):
                self._run(c, "db_reset")

    def down(self) -> None:
        self._seen = False
        for name in self.files:
            if self._docker(name, "down", "-v", "--remove-orphans").returncode:
                raise Failed(f"{name} の DB を止められない")

    # ---- 中身
    def _sound(self) -> None:
        if out := self.check():
            raise Failed("\n".join(out))

    def _setup(self, c: dict) -> None:
        tools = (c.get("env") or {}).get("tools") or []
        if not self.entry(c, "setup"):
            if tools:
                why = (c.get("absent") or {}).get("setup")
                print(f"部品 {c['id']}: 道具の版（{_names(tools)}）は照らしていない。setup が無い理由: {why}", flush=True)
            return
        with tempfile.TemporaryDirectory(prefix="gn-env-") as tmp:
            self._run(c, "setup", tmp)
            text = pathlib.Path(tmp, "versions.txt")
            have = text.read_text(encoding="utf-8", errors="replace") if text.is_file() else ""
        if out := check_versions(tools, have):
            raise Failed(f"部品 {c['id']} の setup: " + "\n".join(out))
        print(f"部品 {c['id']}: 道具をそろえた（{'・'.join(' '.join(x.split()) for x in have.splitlines()) or '版の決めなし'}）", flush=True)

    def _up(self, name: str) -> None:
        self._seen = False
        if self._docker(name, "up", "-d", "--wait", "--wait-timeout", str(SECONDS["up"])).returncode:
            self._docker(name, "logs", "--no-color", "--tail", "100")
            self._docker(name, "down", "-v", "--remove-orphans")
            raise Failed(f"{name} の DB が起きない（上の記録を見る。番号がふさがっているときは、使っている物を止めるか、ports と x-env の番号を一緒に変える）")
        print(f"{name}: DB が起きた（組 {_group(self.root, name)}）", flush=True)

    def _docker(self, name: str, *args: str, quiet: bool = False) -> subprocess.CompletedProcess:
        if not shutil.which("docker"):
            raise CannotRun(f"Docker が無いので、{name} の DB を扱えない")
        return subprocess.run(["docker", "compose", "-p", _group(self.root, name), "-f", str(self.root / name), *args], cwd=self.root,
                              stdout=subprocess.PIPE if quiet else None, text=True)

    def _run(self, c: dict, name: str, *args: str) -> None:
        """入口を打つ。docker compose を名前だけで打てるように、組とファイルも渡す。"""
        path, what, services = self.entry(c, name), f"部品 {c['id']} の {name}", self.services(c)
        more = {"COMPOSE_PROJECT_NAME": _group(self.root, services), "COMPOSE_FILE": str(self.root / services)} if services else {}
        try:
            p = subprocess.Popen([str(self.root / path), *args], cwd=self.root, env={**os.environ, **self.values, **more},
                                 stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            raise Failed(f"{what}（{path}）を走らせられない: {e.strerror}。実行の印と、1 行目の #! を見る") from None
        try:
            code = p.wait(SECONDS[name])
        except subprocess.TimeoutExpired:
            raise Failed(f"{what} が {SECONDS[name]} 秒で終わらない") from None
        finally:
            _stop(p)
        if code:
            raise Failed(f"{what} が {code} で終わった")


def _names(tools: list[dict]) -> str:
    return "・".join(f"{t['name']} {t['version']}" for t in tools)


def _stop(p: subprocess.Popen) -> None:
    """入口が残した子も止める。"""
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    p.wait()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("check", "prepare", "reset", "down"))
    ap.add_argument("--root", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parents[2])
    ap.add_argument("--component", action="append", help="部品の名前。何度でも書ける")
    a = ap.parse_args(argv)
    try:
        env = Environment(a.root, a.component)
        for note in env.notes:
            print(note)
        if a.command == "check":
            env._sound()
        else:
            getattr(env, a.command)()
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
