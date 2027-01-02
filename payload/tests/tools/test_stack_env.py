"""部品の道具と DB をそろえる道具（tools/stacks/environment.py）の単体の試験（内の輪）。仕様は specs/stack_env.yaml。Docker は偽の物を使う。"""
from __future__ import annotations

import importlib
import itertools
import json
import os
import pathlib
import re
import signal
import subprocess
import sys
import types
import time

import pytest
import source_yaml as yaml
from own_tools import own
from test_stack import DEF, change, put
from test_stack import SPEC as STACK_SPEC
from test_stack import run as stack

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SPEC = yaml.safe_load((HERE / "specs/stack_env.yaml").read_text(encoding="utf-8"))
ITEMS = {i["id"]: i for i in SPEC["items"]}
FILE = "docker/services.compose.yaml"
DB = {"components.0.env.services": FILE, "components.0.entry.db_reset": "script/gn/api/db_reset"}
# 打たれた順を、案件の隣の 1 つの記録に残す入口（直下で走らなければ残らない）。db_reset に渡った環境変数は全部残す
SETUP = '#!/bin/sh\necho "setup api" >> ../log\nprintf "java\\t%s\\n" 21.0.5 > "$1/versions.txt"\n'
RESET = '#!/bin/sh\nenv >> ../seen\necho "db_reset api $DB_HOST:$DB_PORT $COMPOSE_PROJECT_NAME" >> ../log\n'
# 偽の docker。組ごとに DB を 1 つ持ち、起こすたびに違う番号を出す。中の番号が起こした時と違えば、番号を答えない
FAKE = r"""#!/bin/sh
S=$LOG.d; mkdir -p "$S"
if [ "$1" = context ]; then
  if [ -n "$DOCKER_CONTEXT" ]; then echo tcp://10.0.0.9:2375; else echo "${DOCKER_HOST:-unix:///var/run/docker.sock}"; fi
  exit 0
fi
shift
while :; do case "$1" in -p) P=$2; shift 2;; --env-file|--project-directory|-f) shift 2;; *) break;; esac; done
verb=$1; shift
echo "docker $verb $* @$P" >> "$LOG"
env | grep -E '^(DOCKER_|COMPOSE_)' | sort >> "$LOG.env"
case $verb in
  up) cat > "$S/$P.yaml"; n=$(($(cat "$S/n" 2>/dev/null || echo 41000) + 1)); echo $n > "$S/n"; echo $n > "$S/$P.port"
      if [ "$SLOW" = up ]; then exec sleep 30; fi
      if [ -n "$UP_FAILS" ]; then exit 1; fi;;
  down) if [ -n "$DOWN_FAILS" ]; then exit 1; fi; rm -f "${S:?}/${P:?}.port";;
  logs) echo "disk full. password is ci-only";;
  ps) if [ -f "$S/$P.port" ]; then echo db; fi;;
  port) if [ -f "$S/$P.port" ] && grep -q "127.0.0.1::$2\"" "$S/$P.yaml"; then echo "127.0.0.1:$(cat "$S/$P.port")"; else echo no port >&2; exit 1; fi;;
esac
"""


def tool():
    return importlib.import_module("stacks.environment")


def having(key):
    return [pytest.param(i, id=i["id"]) for i in SPEC["items"] if key in i]


def dump(edits: dict) -> str:
    return yaml.safe_dump(change(SPEC["base"]["compose"], edits), allow_unicode=True)


def project(root: pathlib.Path, edits: dict | None = None, files: dict | None = None, compose: dict | None = None) -> pathlib.Path:
    """DB のある案件。edits は定義、compose は DB のファイルへの手直し。"""
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    edits = {k: v for k, v in {**DB, **(edits or {})}.items() if k not in DB or v is not None}
    put(root, {**STACK_SPEC["base"]["files"], "script/gn/api/setup": SETUP, "script/gn/api/db_reset": RESET, FILE: dump(compose or {}), **(files or {}),
               DEF: yaml.safe_dump(change(STACK_SPEC["base"]["definition"], edits), allow_unicode=True, sort_keys=False)})
    made = stack(root, "compile")
    assert made.returncode == 0, made.stdout + made.stderr
    return root


class Shell:
    """偽の docker を PATH の頭に置いて、道具を打つ。案件は tmp の直下に作る。"""

    def __init__(self, tmp: pathlib.Path):
        self.log, self.seen, self.ci = tmp / "log", tmp / "seen", tmp / "github_env"
        put(tmp, {"bin/docker": FAKE})
        (tmp / "bin/docker").chmod(0o755)
        self.env = {k: v for k, v in os.environ.items() if k != "GITHUB_ENV" and not k.startswith(("DOCKER_", "COMPOSE_"))}
        self.env.update(PATH=f"{tmp / 'bin'}:{os.environ['PATH']}", LOG=str(self.log))

    def __call__(self, root, *args, **env) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(own() / "tools/stacks/environment.py"), *args, "--root", str(root)], capture_output=True, text=True, encoding="utf-8", env={**self.env, **env})

    def lines(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []

    def words(self) -> list[str]:
        return [" ".join(x.split()[:2]) for x in self.lines()]

    def steps(self) -> list[str]:
        """起こす・止める・入口だけ（番号を聞く分を除く）。"""
        return [w for w in self.words() if w not in ("docker ps", "docker port")]

    def up(self) -> list[pathlib.Path]:
        """今動いている組。"""
        return sorted(pathlib.Path(f"{self.log}.d").glob("*.port"))

    def port(self) -> str:
        (at,) = self.up()
        return at.read_text(encoding="utf-8").strip()

    def clear(self) -> None:
        for p in (self.log, self.seen):
            p.write_text("", encoding="utf-8")


@pytest.fixture(autouse=True)
def alone(monkeypatch):
    """この過程の中で呼ぶ分も、隣の試験を無人の作業と見ない（own_tools.py）。"""
    monkeypatch.setattr(importlib.import_module("stacks.launch"), "working", lambda root: None)


@pytest.fixture
def sh(tmp_path):
    return Shell(tmp_path)


@pytest.fixture
def home(tmp_path):
    return tmp_path / "案件 a"


# ---------------------------------------------------------------- 表から作る試験
def told(says: list[str], found: list[str]) -> None:
    text = "\n".join(found)
    assert bool(found) == bool(says) and [s for s in says if s not in text] == [], found


@pytest.mark.parametrize("item", having("compose"))
def test_DBを起こすファイルの確かめ(item):
    told(item["says"], tool().check_services(change(SPEC["base"]["compose"], item["compose"]), FILE))


REFUSED = [(k, v) for k, rows in ITEMS["SE-UT-15"]["refused"].items() for v in rows]


@pytest.mark.parametrize("name,value", REFUSED)
def test_SE_UT_15_つなぐ先になりうる書き方(name, value):
    told([f"x-env.{name}"], tool().check_services(change(SPEC["base"]["compose"], {f"x-env.{name}": value}), FILE))


@pytest.mark.parametrize("name", ITEMS["SE-UT-20"]["filled"])
def test_SE_UT_20_穴に今の番号が入る(name):
    text, want = ITEMS["SE-UT-20"]["filled"][name]
    data = change(SPEC["base"]["compose"], {"x-env": {"DB_PORT": "${db.port}", name: text}})
    assert tool().check_services(data, FILE) == []
    assert tool().fill(data, {"db": "41001"})[name] == want


@pytest.mark.parametrize("item", having("versions"))
def test_入った版の照らし(item):
    told(item["says"], tool().check_versions(item["versions"]["tools"], item["versions"]["text"]))


# ---------------------------------------------------------------- 順とやりとり
ONCE = ["docker ps", "docker port", "db_reset api"]
# 手元の接続の設定。どれも別の DB を指す
DEV = {"DB_HOST": "db.example.com", "DB_PORT": "3306", "DATABASE_URL": "mysql://app@db.example.com/app", "PGHOSTADDR": "10.0.0.5", "PGSERVICE": "dev",
       "MYSQL_UNIX_PORT": "/dev.sock"}
AWAY = re.compile(r"example|10\.0\.0|330\d|dev\.sock|^PGSERVICE|^DOCKER_CONTEXT", re.M)


def test_SE_UT_57_書き間違いは始める前に止まる(home, sh):
    p = sh(project(home, compose={"x-env.DB_PORT": "3307"}), "prepare")
    assert p.returncode == 1 and "x-env.DB_PORT" in p.stderr and sh.words() == []


def test_SE_UT_40_そろえる順(home, sh):
    p = sh(project(home), "prepare", GITHUB_ENV=str(sh.ci))
    assert p.returncode == 0, p.stdout + p.stderr
    assert sh.words() == ["setup api", "docker up", *ONCE, *ONCE]
    up = sh.lines()[1]
    assert {"-d", "--wait", "--wait-timeout"} <= set(up.split())
    assert {x.split()[-1] for x in sh.lines() if x.startswith("db_reset")} == {up.split("@")[1]}      # 入口にも、起こした組の名前が渡る
    assert sh.ci.read_text(encoding="utf-8").splitlines() == ["DB_HOST=127.0.0.1", "DB_PASSWORD=ci-only", "DB_PORT=41001", "DB_USER=app"]
    assert "java 21.0.5" in p.stdout


def test_SE_UT_41_手元の接続の設定に引かれない(home, sh):
    assert sh(project(home), "prepare", **DEV, LANG="C.UTF-8").returncode == 0
    seen = sh.seen.read_text(encoding="utf-8")
    assert {x.split()[2] for x in sh.lines() if x.startswith("db_reset")} == {"127.0.0.1:41001"}
    assert not AWAY.search(seen) and "LANG=C.UTF-8" in seen and "PATH=" in seen


@pytest.mark.parametrize("command", ["check", "prepare", "reset", "down"])
def test_SE_UT_42_今の案件は何も起こさない(command, home, tmp_path, sh):
    subprocess.run(["git", "init", "-q", str(tmp_path / "plain")], check=True)
    p = sh(tmp_path / "plain", command, GITHUB_ENV=str(sh.ci))
    assert p.returncode == 0 and "作り方の定義が無い" in p.stdout, p
    put(home, {DEF: yaml.safe_dump({"schema": 1, "components": [{"id": "python-api", "bundle": "python-api", "stack": ["TS-01"]}]})})
    assert stack(home, "compile").returncode == 0
    p = sh(home, command, "--component", "python-api", GITHUB_ENV=str(sh.ci))
    assert p.returncode == 0 and "同梱の部品 python-api" in p.stdout, p
    assert sh.lines() == [] and not sh.ci.exists()


def test_SE_UT_43_版が合わない(home, sh):
    p = sh(project(home, files={"script/gn/api/setup": SETUP.replace("21.0.5", "17.0.1")}), "prepare")
    assert p.returncode == 1 and "17.0.1" in p.stderr and sh.words() == ["setup api"]


def test_SE_UT_44_2度目のdb_resetが落ちる(home, sh):
    p = sh(project(home, files={"script/gn/api/db_reset": RESET + "mkdir ../table\n"}), "prepare")
    assert p.returncode == 1 and "2 度目" in p.stderr and sh.steps()[-3:] == ["db_reset api", "db_reset api", "docker down"]


def test_SE_UT_45_起こしていないDBは戻さない(home, sh):
    root = project(home)
    p = sh(root, "reset")
    assert p.returncode == 2 and "prepare" in p.stderr and sh.words() == ["docker ps"]
    assert sh(root, "prepare").returncode == 0 and sh(root, "reset").returncode == 0
    assert sh.words()[-3:] == ONCE
    assert sh(root, "down").returncode == 0 and sh(root, "reset").returncode == 2


def test_SE_UT_46_自分の組だけを止める(home, tmp_path, sh):
    for root in (project(home), project(tmp_path / "b")):
        assert sh(root, "down").returncode == 0
    a, b = sh.lines()
    assert a.startswith("docker down") and "-v" in a.split() and a.split("@")[1] != b.split("@")[1]


SECOND = {"id": "job", "stack": ["TS-01"], "roots": ["apps/job"], "files": {"source": ["apps/job/**"]}, "env": {"services": FILE},
          "absent": {k: "x" for k in ("setup", "build", "test", "lint", "start", "db_reset", "dependency_commands", "screens")}}


def test_SE_UT_47_同じDBを使う部品(home, sh):
    p = sh(project(home, {"components.1": SECOND}), "prepare", "--component", "job")
    assert p.returncode == 0, p.stderr
    assert sh.words() == ["setup api", "docker up", *ONCE, *ONCE]


def test_SE_UT_48_始められない(home, tmp_path, sh):
    root = project(home)
    (tmp_path / "none").mkdir()
    for p, word in ((sh(root, "prepare", "--component", "nai"), "nai"), (sh(root, "reset", PATH=str(tmp_path / "none")), "Docker")):
        assert p.returncode == 2 and word in p.stderr and "Traceback" not in p.stderr, p
    with (root / DEF).open("a", encoding="utf-8") as f:
        f.write("# 後で直した\n")
    p = sh(root, "prepare")
    assert p.returncode == 2 and "compile" in p.stderr and "Traceback" not in p.stderr and sh.words() == []


def test_SE_UT_49_DBが起きない(home, sh):
    p = sh(project(home), "prepare", UP_FAILS="1")
    assert p.returncode == 1 and "disk full" in p.stdout + p.stderr, p
    assert sh.words() == ["setup api", "docker up", "docker logs", "docker down"] and sh.up() == []


def test_SE_UT_50_終わらない入口(home, sh, monkeypatch):
    slow = '#!/bin/sh\n(sleep 2; echo late >> ../log) &\nsleep 30\n'
    root = project(home, files={"script/gn/api/setup": slow})
    E = tool()
    monkeypatch.setitem(E.SECONDS, "setup", 0.5)
    for k in ("PATH", "LOG"):
        monkeypatch.setenv(k, sh.env[k])
    start = time.monotonic()
    with pytest.raises(E.Failed, match="0.5 秒"):
        E.Environment(root).prepare()
    assert time.monotonic() - start < 10
    time.sleep(2.2)
    assert sh.lines() == []


def test_SE_UT_51_版を照らしていない(home, sh):
    root = project(home, {"components.0.entry.setup": None, "components.0.absent.setup": "道具は箱に入っている"})
    p = sh(root, "prepare")
    assert p.returncode == 0 and "照らしていない" in p.stdout and "道具は箱に入っている" in p.stdout, p


OTHER = "docker/job.compose.yaml"
TWO = {"components.1": {**SECOND, "env": {"services": OTHER}}}


@pytest.mark.parametrize("values,says", [({"JOB_HOST": "${db.host}", "JOB_PORT": "${db.port}", "DB_USER": "app"}, []),
                                         ({"JOB_PORT": "${db.port}", "DB_USER": "other"}, ["DB_USER"]),
                                         ({"DB_PORT": "${db.port}"}, ["DB_PORT"])])
def test_SE_UT_52_2つのファイルのぶつかり(values, says, home, sh):
    p = sh(project(home, TWO, {OTHER: dump({"x-env": values})}), "check")
    assert p.returncode == bool(says) and [x for x in says if x not in p.stderr] == [] and sh.words() == [], p


def test_SE_UT_53_DBを起こさない部品のdb_reset(tmp_path):
    put(tmp_path, {**STACK_SPEC["base"]["files"], "script/gn/api/db_reset": RESET,
                   DEF: yaml.safe_dump(change(STACK_SPEC["base"]["definition"], {"components.0.entry.db_reset": "script/gn/api/db_reset"}))})
    p = stack(tmp_path, "compile")
    assert p.returncode == 1 and "components.api.entry.db_reset" in p.stdout and "ファイルだけの DB" in p.stdout, p


def test_SE_UT_54_試験の間に呼ぶ(home, sh, monkeypatch):
    root = project(home)
    assert sh(root, "prepare").returncode == 0
    for k in ("PATH", "LOG"):
        monkeypatch.setenv(k, sh.env[k])
    sh.clear()
    env = tool().Environment(root)
    env.reset()
    assert env.values == {"DB_HOST": "127.0.0.1", "DB_PORT": "41001", "DB_USER": "app", "DB_PASSWORD": "ci-only"}
    assert sh(root, "down").returncode == 0 and sh(root, "prepare").returncode == 0
    env.reset()
    assert env.values["DB_PORT"] == "41002" and sh.words()[-3:] == ONCE
    assert [x.split()[2] for x in sh.lines() if x.startswith("db_reset")] == ["127.0.0.1:41001", *["127.0.0.1:41002"] * 3]


def test_SE_UT_55_CIから呼ぶ部品():
    action = yaml.safe_load((ROOT / "tools/stacks/env/action.yml").read_text(encoding="utf-8"))
    assert action["runs"]["using"] == "composite" and action["inputs"]["component"]["required"] is False
    (step,) = action["runs"]["steps"]
    assert step["shell"] == "bash" and "${{" not in step["run"] and step["env"] == {"COMPONENT": "${{ inputs.component }}"}
    for name, want in (("", []), ("api", ["--component", "api"])):
        p = subprocess.run(["bash", "-c", "uv() { printf '%s\\n' \"$@\"; }\n" + step["run"]], capture_output=True, text=True, env={**os.environ, "COMPONENT": name})
        assert p.returncode == 0 and p.stdout.split() == ["run", "python", "tools/stacks/environment.py", "prepare", *want]


def test_SE_UT_56_同梱のファイルは今のCIと同じ():
    path = "tools/stacks/python-react/services.compose.yaml"
    data = yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))
    assert tool().check_services(data, path) == []
    app = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["jobs"]["app"]
    now = {k: v for k, v in app["env"].items() if k.startswith("PG") and k != "PGTZ"}      # 時刻の帯は、DB の側に付けてある
    assert data["x-env"] == {**now, "PGHOST": "${db.host}", "PGPORT": "${db.port}"}
    assert data["services"]["db"]["environment"] == app["services"]["db"]["env"]


# ---------------------------------------------------------------- 別の DB に届かない・残さない
BEFORE = ("そのまま", "中の番号を書き換えた", "起こし直した", "止めた", "起こしていない")
DOCKERS = ({}, {"DOCKER_HOST": "unix:///run/user/1/docker.sock"}, {"DOCKER_HOST": "tcp://10.0.0.9:2375"}, {"DOCKER_CONTEXT": "far"},
           {"DOCKER_HOST": "unix:///run/user/1/docker.sock", "DOCKER_CONTEXT": "far"})
CHOSEN = ([], ["--component", "api"], ["--component", "job"])


def is_far(docker: dict) -> bool:
    return "tcp" in docker.get("DOCKER_HOST", "") or "DOCKER_CONTEXT" in docker


def ways():
    """（接続の値の書き方・通る書き方か・番号の変化・つなぐ先の Docker・部品の選び方）の組。"""
    good = [{}] + [{f"x-env.{k}": v[0]} for k, v in ITEMS["SE-UT-20"]["filled"].items()]
    for n, style in enumerate(good):
        for before, docker, chosen in itertools.product(BEFORE, DOCKERS, CHOSEN):
            if n < 2 or not docker and chosen == CHOSEN[n % 3]:              # 2 つの書き方で全部の組を、残りの書き方で番号の変化を見る
                yield style, True, before, docker, chosen
    for (k, v), docker in itertools.product(REFUSED, DOCKERS):               # 書き方で止まる物は、番号と部品によらない
        yield {f"x-env.{k}": v}, False, "そのまま", docker, []


def test_SE_UT_58_別のDBに1度も届かない(home, sh, monkeypatch, capfd):
    """手元の設定は、いつも別の DB を指している。db_reset が打たれたら、渡った先は今動いている自分の組の番号だけである。"""
    E = tool()
    root = project(home, {"components.1": SECOND})
    for k, v in {**DEV, "PATH": sh.env["PATH"], "LOG": sh.env["LOG"]}.items():
        monkeypatch.setenv(k, v)

    def main(*args) -> int:
        return E.main([*args, "--root", str(root)])

    ran = 0
    for where in ways():
        style, good, before, docker, chosen = where
        put(root, {FILE: dump({})})
        assert main("down") == 0
        if before != "起こしていない":
            assert main("prepare") == 0
        if before == "起こし直した":
            assert main("down") == main("prepare") == 0
        if before == "止めた":
            assert main("down") == 0
        put(root, {FILE: dump({**style, **({"services.db.ports": ["3307"]} if before == "中の番号を書き換えた" else {})})})
        sh.clear()
        with monkeypatch.context() as m:
            for k, v in docker.items():
                m.setenv(k, v)
            code = main("reset", *chosen)
        ok = good and not is_far(docker) and before in ("そのまま", "起こし直した")
        assert (code == 0) == ok, where
        assert [x.split()[2] for x in sh.lines() if x.startswith("db_reset")] == ([f"127.0.0.1:{sh.port()}"] if ok else []), where
        if ok:
            assert not AWAY.search(sh.seen.read_text(encoding="utf-8")), where
            ran += 1
    assert ran >= 30
    capfd.readouterr()


@pytest.mark.parametrize("docker", [d for d in DOCKERS if is_far(d)], ids=lambda d: "+".join(d))
@pytest.mark.parametrize("command", ["prepare", "reset", "down"])
def test_SE_UT_59_この機械でないDocker(command, docker, home, sh):
    root = project(home)
    assert sh(root, "prepare").returncode == 0
    sh.clear()
    p = sh(root, command, **docker)
    assert p.returncode == 2 and "この機械" in p.stderr and sh.words() == [], p


def test_SE_UT_60_戻す部品が無い(home, sh):
    root = project(home, {"components.0.entry.db_reset": None, "components.0.absent.db_reset": "後で作る"})
    p = sh(root, "prepare")
    assert p.returncode == 0 and "戻していない" in p.stdout and "後で作る" in p.stdout, p
    p = sh(root, "reset")
    assert p.returncode == 2 and "戻していない" in p.stderr and "後で作る" in p.stderr, p


SLOW = 'if [ -f ../stop ]; then sleep 3; echo late >> ../log; fi\n'
STOPS = {"setup": (SETUP + SLOW, RESET, {}, "setup api", 1), "起こす": (SETUP, RESET, {"SLOW": "up"}, "docker up", 1), "1 度目": (SETUP, RESET + SLOW, {}, "db_reset api", 1),
         "2 度目": (SETUP, RESET + f"if [ -f ../one ]; then {SLOW.strip()}; fi\ntouch ../one\n", {}, "db_reset api", 2)}


@pytest.mark.parametrize("sent", [signal.SIGTERM, signal.SIGINT], ids=["TERM", "INT"])
@pytest.mark.parametrize("at", STOPS)
def test_SE_UT_61_途中で止められる(at, sent, home, tmp_path, sh):
    setup, reset, env, word, count = STOPS[at]
    root = project(home, files={"script/gn/api/setup": setup, "script/gn/api/db_reset": reset})
    (tmp_path / "stop").touch()
    p = subprocess.Popen([sys.executable, str(own() / "tools/stacks/environment.py"), "prepare", "--root", str(root)], env={**sh.env, **env}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    limit = time.monotonic() + 15
    while sh.words().count(word) < count and time.monotonic() < limit:
        time.sleep(0.02)
    time.sleep(0.1)
    p.send_signal(sent)
    _, err = p.communicate(timeout=15)
    assert p.returncode == 128 + sent and "Traceback" not in err, err
    assert sh.up() == []
    if at != "起こす":
        time.sleep(3)
    assert "late" not in sh.words()


def test_SE_UT_61_落ちたら片付ける(home, sh):
    root = project(home, files={"script/gn/api/db_reset": RESET + "exit 3\n"})
    p = sh(root, "prepare", GITHUB_ENV=str(sh.ci))
    assert p.returncode == 1 and "db_reset が 3 で" in p.stderr and sh.up() == [] and not sh.ci.exists(), p


@pytest.mark.parametrize("command", ["check", "prepare", "reset", "down"])
def test_SE_UT_62_定義の置き方の誤り(command, home, tmp_path, sh):
    root = project(home)
    source, made = root / DEF, (root / DEF).with_suffix(".json")
    text, copy = source.read_text(encoding="utf-8"), made.read_text(encoding="utf-8")

    def code(at=root) -> int:
        p = sh(at, command)
        assert "Traceback" not in p.stderr and p.stderr.strip(), p
        return p.returncode

    assert code(tmp_path / "nai") == code(source) == 2      # 無いフォルダ・ファイル
    made.unlink()
    assert code() == 2                                      # compile していない
    source.rename(source.with_suffix(".yml"))
    assert code() == 2                                      # 名前の書き間違い
    source.with_suffix(".yml").unlink()
    made.write_text(copy, encoding="utf-8")
    assert code() == 2                                      # 写しだけが残っている
    source.write_text("components: [", encoding="utf-8")
    assert code() == 2                                      # YAML が壊れている
    source.write_text(text, encoding="utf-8")
    (root / FILE).write_text("services: [", encoding="utf-8")
    assert code() == 2                                      # DB のファイルが壊れている
    assert sh.words() == []


def test_SE_UT_63_走らせられない入口(tmp_path, sh):
    for n, (text, mode) in enumerate((("#!/bin/sh\r\nexit 0\r\n", 0o755), ("#!/bin/sh\nexit 0\n", 0o644))):
        root = project(tmp_path / str(n), files={"script/gn/api/setup": text})
        (root / "script/gn/api/setup").chmod(mode)
        p = sh(root, "prepare")
        assert p.returncode == 2 and "部品 api" in p.stderr and "--chmod=+x" in p.stderr and "CRLF" in p.stderr, p


def test_SE_UT_64_手元のcomposeの設定(home, sh):
    dev = {"docker/.env": "COMPOSE_PROJECT_NAME=dev\n", ".env": "COMPOSE_PROJECT_NAME=dev\n", "compose.yaml": "services: {db: {image: dev}}\n"}
    root = project(home, files=dev)
    extra = {"COMPOSE_FILE": "/dev.yaml", "COMPOSE_PROJECT_NAME": "dev", "COMPOSE_PROFILES": "x", "COMPOSE_ENV_FILES": "/dev.env"}
    for command in ("prepare", "reset", "down"):
        assert sh(root, command, **extra).returncode == 0
    calls = [x for x in sh.lines() if x.startswith("docker ")]
    assert pathlib.Path(f"{sh.log}.env").read_text(encoding="utf-8").split() == ["DOCKER_HOST=unix:///var/run/docker.sock"] * len(calls)
    assert {x.split("@")[1] for x in calls} == {tool().group(root, FILE)}


def test_SE_UT_65_Dockerに渡す物():
    text = """x-env: {DB_PORT: "${db.port}"}
services:
  db: &a
    image: postgres:17
    environment: {A: yes, B: "no", C: 0777, D: 2024-01-01, E: "${X:-1}"}
    ports: ["5432"]
    healthcheck: {test: [CMD-SHELL, "a $$B"], retries: 3}
  b:
    <<: *a
    ports: [6379, {target: 80}, 81/tcp]
"""
    made = tool().served(text)
    data = yaml.load(made, Loader=yaml.BaseLoader)
    assert made.count("ports:") == 2                                        # 同じ欄が 2 つあると、compose は読まない
    assert "x-env" not in data and data["services"]["db"]["ports"] == ["127.0.0.1::5432"]
    assert data["services"]["b"]["ports"] == ["127.0.0.1::6379", "127.0.0.1::80", "127.0.0.1::81"]
    assert data["services"]["db"]["environment"] == {"A": "yes", "B": "no", "C": "0777", "D": "2024-01-01", "E": "${X:-1}"}
    assert re.search(r"A: yes\b", made) and re.search(r"""B: ["']no["']""", made) and re.search(r"D: 2024-01-01\b", made)      # 型も元のまま
    assert data["services"]["db"]["healthcheck"] == {"test": ["CMD-SHELL", "a $$B"], "retries": "3"}


def test_SE_UT_66_組の名前(tmp_path):
    a, b = tmp_path / "x/案件 A", tmp_path / "y/案件 A"
    for p in (a, b):
        p.mkdir(parents=True)
    (tmp_path / "link").symlink_to(a)
    group = tool().group
    assert group(a, FILE) == group(tmp_path / "link", FILE) != group(b, FILE) and group(a, FILE) != group(a, OTHER)
    assert re.fullmatch(r"[a-z0-9][a-z0-9_-]*", group(a, FILE))


def test_SE_UT_67_見ていない事を言う(home, sh):
    p = sh(project(home, files={"script/gn/api/db_reset": "#!/bin/sh\nexit 0\n"}), "prepare")
    assert p.returncode == 0 and "消えたかは見ていない" in p.stdout, p


def test_SE_UT_68_入口に渡る物(home, sh):
    look = '#!/bin/sh\n[ "$PWD" = "$(cd "$(dirname "$0")/../../.." && pwd)" ] || exit 7\ncat "$COMPOSE_FILE" > ../file || exit 8\n'
    root = project(home, files={"script/gn/api/db_reset": look + RESET})
    p = sh(root, "prepare", DOCKER_HOST="unix:///run/user/1/docker.sock")      # 入口の docker も、DB を起こした Docker に当たる
    assert p.returncode == 0, p
    assert sh.seen.read_text(encoding="utf-8").count("DOCKER_HOST=unix:///run/user/1/docker.sock\n") == 2
    assert list(yaml.safe_load((root.parent / "file").read_text(encoding="utf-8"))["services"]) == ["db"]
    put(root, {"script/gn/api/db_reset": "#!/bin/sh\nexit 9\n"})
    assert sh(root, "reset").returncode == 1


def test_SE_UT_69_DBが2つのファイル(home, sh):
    job = change(TWO["components.1"], {"entry": {"db_reset": "script/gn/job/db_reset"}, "absent.db_reset": None})
    root = project(home, {"components.1": job}, {OTHER: dump({"x-env": {"JOB_PORT": "${db.port}"}}), "script/gn/job/db_reset": RESET.replace("db_reset api", "db_reset job")})
    assert sh(root, "prepare").returncode == 0 and len(sh.up()) == 2
    assert "JOB_PORT=41002" in sh.seen.read_text(encoding="utf-8")
    next(p for p in sh.up() if p.stem == tool().group(root, OTHER)).unlink()
    sh.clear()
    assert sh(root, "reset").returncode == 2 and "db_reset api" not in sh.words()
    p = sh(root, "down", DOWN_FAILS="1")
    assert p.returncode == 1 and "止められない" in p.stderr


def test_SE_UT_70_合言葉は出ない(home, sh):
    root = project(home)
    for args, env in ((["prepare"], {}), (["reset"], {}), (["down"], {}), (["prepare"], {"UP_FAILS": "1"}), (["check"], {})):
        p = sh(root, *args, **env)
        assert "ci-only" not in p.stdout + p.stderr, p
    put(root, {FILE: dump({"x-env.DB_PASSWORD": "ci only/secret"})})
    p = sh(root, "check")
    assert p.returncode == 1 and "x-env.DB_PASSWORD" in p.stderr and "secret" not in p.stderr


def test_SE_UT_73_接続の値をファイルで受け取る(home, tmp_path, sh):
    root, out = project(home), tmp_path / "values.json"
    assert sh(root, "prepare").returncode == 0
    p = sh(root, "reset", "--values", str(out))
    assert p.returncode == 0 and json.loads(out.read_text(encoding="utf-8")) == {"DB_HOST": "127.0.0.1", "DB_PORT": "41001", "DB_USER": "app", "DB_PASSWORD": "ci-only"}, p
    assert out.stat().st_mode & 0o777 == 0o600
    link, aim = tmp_path / "link", tmp_path / "aim"
    link.symlink_to(aim)
    for at in (out, link, tmp_path / "nai/x"):
        sh.clear()
        p = sh(root, "reset", "--values", str(at))
        assert p.returncode == 2 and str(at) in p.stderr and "db_reset api" not in sh.words(), p
    assert not aim.exists()
    for command in ("prepare", "down", "check"):
        assert sh(root, command, "--values", str(tmp_path / command)).returncode == 2 and not (tmp_path / command).exists()


def test_SE_UT_74_接続の値のファイルは_案件の中に作らず_落ちたら残さない(home, tmp_path, sh):
    root = project(home)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    assert sh(root, "prepare").returncode == 0
    put(root, {"docs/x": "x", ".claude/x": "x"})
    (tmp_path / "way").symlink_to(root / "docs")
    for at in (root / ".claude/settings.local.json", root / "script/gn/v", root / "docs/v", root / "v", tmp_path / "way/v", own() / "v-nai", own() / ".claude/v-nai"):
        sh.clear()
        p = sh(root, "reset", "--values", str(at))
        assert p.returncode == 2 and "案件の外" in p.stderr and not at.exists() and "db_reset api" not in sh.words(), p
    out = tmp_path / "values.json"
    (root / "script/gn/api/db_reset").write_text("#!/bin/sh\nexit 3\n", encoding="utf-8")
    p = sh(root, "reset", "--values", str(out))
    assert p.returncode != 0 and not out.exists(), p


@pytest.mark.parametrize("stop", [SystemExit(143), KeyboardInterrupt(), OSError("x")], ids=["終了の合図", "Ctrl-C", "誤り"])
def test_戻す途中で止められても_接続の値のファイルを残さない(tmp_path, stop):
    def reset():
        raise stop

    out = tmp_path / "values.json"
    with pytest.raises(type(stop)):
        tool()._hand_over(types.SimpleNamespace(root=tmp_path / "案件", reset=reset, values={}), out)
    assert not out.exists()


def test_SE_UT_75_全部の部品の足りない物を1度に出す(home, sh):
    """人に頼む物が部品ごとに 1 つずつ出ると、頼み直しが部品の数だけ起きる。"""
    lacks = '#!/bin/sh\necho "setup %s" >> ../log\necho "無い物: %s" >&2\nexit 1\n'
    job = change(SECOND, {"entry": {"setup": "script/gn/job/setup"}, "absent.setup": None})
    p = sh(project(home, {"components.1": job}, {"script/gn/api/setup": lacks % ("api", "使用許諾"), "script/gn/job/setup": lacks % ("job", "組み立ての道具")}), "prepare")
    assert p.returncode == 1 and sh.words() == ["setup api", "setup job"], p.stdout + p.stderr
    assert all(x in p.stdout + p.stderr for x in ("使用許諾", "組み立ての道具", "部品 api の setup", "部品 job の setup"))


LACKS = '#!/bin/sh\necho "setup %s" >> ../log\necho "- 無い物: %s"\nexit 1\n'


def three(home, **files) -> pathlib.Path:
    """部品 api・job・web。api と web は、人の用意が要る。"""
    parts = {f"components.{n}": change({**SECOND, "id": x, "roots": [f"apps/{x}"], "files": {"source": [f"apps/{x}/**"]}}, {"entry": {"setup": f"script/gn/{x}/setup"}, "absent.setup": None})
             for n, x in ((1, "job"), (2, "web"))}
    return project(home, parts, {"script/gn/api/setup": LACKS % ("api", "使用許諾"), "script/gn/job/setup": '#!/bin/sh\necho "setup job" >> ../log\n',
                                 "script/gn/web/setup": LACKS % ("web", "組み立ての道具"), **files})


def test_SE_UT_76_Dockerが無くても足りない物を全部出す(home, tmp_path, sh):
    root = three(home)
    (tmp_path / "none").mkdir()
    p = sh(root, "prepare", PATH=str(tmp_path / "none"))
    assert p.returncode == 2 and sh.words() == ["setup api", "setup job", "setup web"], p.stdout + p.stderr
    assert [w for w in ("Docker が無い", "使用許諾", "組み立ての道具") if w not in p.stderr] == [], p.stderr


def test_SE_UT_77_走らせられない入口が混ざる(home, sh):
    root = three(home)
    (root / "script/gn/job/setup").chmod(0o644)
    p = sh(root, "prepare")
    assert p.returncode == 2 and sh.words() == ["setup api", "setup web"], p.stdout + p.stderr
    assert [w for w in ("部品 api の setup が 1 で", "部品 job の setup", "--chmod=+x", "部品 web の setup が 1 で") if w not in p.stderr] == [], p.stderr


def test_SE_UT_78_まとめに頼む物の中身がある(home, sh):
    p = sh(three(home), "prepare", MY_OWN="1")
    assert p.returncode == 1 and sh.words() == ["setup api", "setup job", "setup web"]
    at = [p.stderr.index(w) for w in ("部品 api の setup", "無い物: 使用許諾", "部品 web の setup", "無い物: 組み立ての道具", "MY_OWN")]
    assert at == sorted(at) and p.stderr.count("MY_OWN") == 1, p.stderr


def test_仕様の行に試験がある():
    text = pathlib.Path(__file__).read_text(encoding="utf-8")
    table = {p.id for k in ("compose", "versions") for p in having(k)}
    assert len(ITEMS) == len(SPEC["items"])
    assert [i for i in ITEMS if i not in table and f"test_{i.replace('-', '_')}_" not in text] == []
