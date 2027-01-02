"""部品の道具と DB をそろえる道具（tools/stacks/environment.py）の単体の試験（内の輪）。仕様は specs/stack_env.yaml。Docker は偽の物を使う。"""
from __future__ import annotations

import importlib
import os
import pathlib
import subprocess
import sys
import time

import pytest
import source_yaml as yaml
from test_stack import DEF, change, put
from test_stack import SPEC as STACK_SPEC
from test_stack import run as stack

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TOOL = ROOT / "tools/stacks/environment.py"
SPEC = yaml.safe_load((HERE / "specs/stack_env.yaml").read_text(encoding="utf-8"))
FILE = "docker/services.compose.yaml"
DB = {"components.0.env.services": FILE, "components.0.entry.db_reset": "script/gn/api/db_reset"}
# 打たれた順を 1 つの記録に残す入口。setup は版も書く
SETUP = '#!/bin/sh\necho "setup api" >> "$LOG"\nprintf "java\\t%s\\n" "${JAVA:-21.0.5}" > "$1/versions.txt"\n'
RESET = '#!/bin/sh\necho "db_reset api $DB_HOST:$DB_PORT $COMPOSE_PROJECT_NAME" >> "$LOG"\n'
FAKE = f"""#!{sys.executable}
import os, pathlib, sys
a, up = sys.argv[1:], pathlib.Path(os.environ["LOG"] + ".up")
name = a[a.index("-p") + 1]
verb = next(x for x in a if x in ("up", "down", "ps", "logs"))
with open(os.environ["LOG"], "a") as f:
    f.write("docker " + " ".join([verb, *a[a.index(verb) + 1:]]) + " @" + name + "\\n")
if verb == "up":
    if os.environ.get("UP_FAILS"):
        sys.exit("db is unhealthy")
    up.write_text(name)
if verb == "down":
    up.unlink(missing_ok=True)
if verb == "logs":
    print("disk full")
if verb == "ps" and up.exists() and up.read_text() == name:
    print("db")
"""


def tool():
    return importlib.import_module("stacks.environment")


def having(key):
    return [pytest.param(i, id=i["id"]) for i in SPEC["items"] if key in i]


def project(root: pathlib.Path, edits: dict | None = None, files: dict | None = None, compose: dict | None = None) -> pathlib.Path:
    """DB のある案件。edits は定義、compose は DB のファイルへの手直し。"""
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    edits = {k: v for k, v in {**DB, **(edits or {})}.items() if k not in DB or v is not None}
    put(root, {**STACK_SPEC["base"]["files"], "script/gn/api/setup": SETUP, "script/gn/api/db_reset": RESET,
               FILE: yaml.safe_dump(change(SPEC["base"]["compose"], compose or {})), **(files or {}),
               DEF: yaml.safe_dump(change(STACK_SPEC["base"]["definition"], edits), allow_unicode=True, sort_keys=False)})
    made = stack(root, "compile")
    assert made.returncode == 0, made.stdout + made.stderr
    return root


class Shell:
    """偽の docker を PATH の頭に置いて、道具を打つ。"""

    def __init__(self, tmp: pathlib.Path):
        self.log, self.ci = tmp / "log", tmp / "github_env"
        put(tmp, {"bin/docker": FAKE})
        (tmp / "bin/docker").chmod(0o755)
        self.env = {**os.environ, "PATH": f"{tmp / 'bin'}:{os.environ['PATH']}", "LOG": str(self.log)}
        self.env.pop("GITHUB_ENV", None)

    def __call__(self, root, *args, **env) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(TOOL), *args, "--root", str(root)], capture_output=True, text=True, encoding="utf-8", env={**self.env, **env})

    def lines(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []

    def words(self) -> list[str]:
        return [" ".join(x.split()[:2]) for x in self.lines()]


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


@pytest.mark.parametrize("item", having("versions"))
def test_入った版の照らし(item):
    told(item["says"], tool().check_versions(item["versions"]["tools"], item["versions"]["text"]))


# ---------------------------------------------------------------- 順とやりとり
def test_SE_UT_57_書き間違いは始める前に止まる(home, sh):
    p = sh(project(home, compose={"x-env.DB_PORT": "3307"}), "prepare")
    assert p.returncode == 1 and "3307" in p.stderr and sh.words() == []


def test_SE_UT_40_そろえる順(home, sh):
    root = project(home)
    p = sh(root, "prepare", GITHUB_ENV=str(sh.ci))
    assert p.returncode == 0, p.stdout + p.stderr
    assert sh.words() == ["setup api", "docker up", "docker ps", "db_reset api", "db_reset api"]
    up = sh.lines()[1]
    assert {"-d", "--wait", "--wait-timeout"} <= set(up.split())
    assert {x.split()[-1] for x in sh.lines() if x.startswith("db_reset")} == {up.split("@")[1]}      # 入口にも、起こした組の名前が渡る
    assert sh.ci.read_text(encoding="utf-8").splitlines() == ["DB_HOST=127.0.0.1", "DB_PASSWORD=ci-only", "DB_PORT=3306"]
    assert "java 21.0.5" in p.stdout


def test_SE_UT_41_手元の接続の設定に引かれない(home, sh):
    assert sh(project(home), "prepare", DB_HOST="db.example.com", DB_PORT="1").returncode == 0
    assert {x.split()[2] for x in sh.lines() if x.startswith("db_reset")} == {"127.0.0.1:3306"}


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
    p = sh(project(home), "prepare", JAVA="17.0.1")
    assert p.returncode == 1 and "17.0.1" in p.stderr and sh.words() == ["setup api"]


def test_SE_UT_44_2度目のdb_resetが落ちる(home, sh):
    once = RESET + 'mkdir "$LOG.table"\n'
    p = sh(project(home, files={"script/gn/api/db_reset": once}), "prepare")
    assert p.returncode == 1 and "2 度目" in p.stderr and sh.words()[-2:] == ["db_reset api"] * 2


def test_SE_UT_45_起こしていないDBは戻さない(home, sh):
    root = project(home)
    p = sh(root, "reset")
    assert p.returncode == 2 and "prepare" in p.stderr and sh.words() == ["docker ps"]
    assert sh(root, "prepare").returncode == 0 and sh(root, "reset").returncode == 0
    assert sh.words()[-2:] == ["docker ps", "db_reset api"]
    assert sh(root, "down").returncode == 0 and sh(root, "reset").returncode == 2


def test_SE_UT_46_自分の組だけを止める(home, tmp_path, sh):
    for root in (project(home), project(tmp_path / "b")):
        assert sh(root, "down").returncode == 0
    a, b = sh.lines()
    assert a.startswith("docker down") and "-v" in a.split() and a.split("@")[1] != b.split("@")[1]


SECOND = {"id": "job", "stack": ["TS-01"], "roots": ["apps/job"], "files": {"source": ["apps/job/**"]}, "env": {"services": FILE},
          "absent": {k: "x" for k in ("setup", "build", "test", "lint", "start", "db_reset", "dependency_commands", "screens")}}


def test_SE_UT_47_同じDBを使う部品(home, sh):
    root = project(home, {"components.1": SECOND})
    p = sh(root, "prepare", "--component", "job")
    assert p.returncode == 0, p.stderr
    assert sh.words() == ["setup api", "docker up", "docker ps", "db_reset api", "db_reset api"]


def test_SE_UT_48_始められない(home, tmp_path, sh):
    root = project(home)
    (tmp_path / "none").mkdir()
    for p, word in ((sh(root, "prepare", "--component", "nai"), "nai"),
                    (sh(root, "reset", PATH=str(tmp_path / "none")), "Docker")):
        assert p.returncode == 2 and word in p.stderr and "Traceback" not in p.stderr, p
    with (root / DEF).open("a", encoding="utf-8") as f:
        f.write("# 後で直した\n")
    p = sh(root, "prepare")
    assert p.returncode == 2 and "compile" in p.stderr and "Traceback" not in p.stderr and sh.words() == []


def test_SE_UT_49_DBが起きない(home, sh):
    p = sh(project(home), "prepare", UP_FAILS="1")
    assert p.returncode == 1 and "disk full" in p.stdout + p.stderr, p
    assert sh.words() == ["setup api", "docker up", "docker logs", "docker down"]


def test_SE_UT_50_終わらない入口(home, sh, monkeypatch):
    slow = '#!/bin/sh\n(sleep 2; echo late >> "$LOG") &\nsleep 30\n'
    root = project(home, files={"script/gn/api/setup": slow})
    E = tool()
    monkeypatch.setitem(E.SECONDS, "setup", 0.5)
    monkeypatch.setenv("LOG", str(sh.log))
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


def test_SE_UT_52_2つのファイルのぶつかり(home, sh):
    other = "docker/job.compose.yaml"
    edits = {"components.1": {**SECOND, "env": {"services": other}}}
    text = yaml.safe_dump(change(SPEC["base"]["compose"], {"x-env.DB_PASSWORD": "other"}))
    p = sh(project(home, edits, {other: text}), "check")
    assert p.returncode == 1 and "DB_PASSWORD" in p.stderr and "3306" in p.stderr and sh.words() == []


def test_SE_UT_53_composeを使わないDB(home, tmp_path, sh):
    root = project(home, {"components.0.env.services": None})
    (tmp_path / "small").mkdir()
    (tmp_path / "small/sh").symlink_to("/bin/sh")
    p = sh(root, "reset", PATH=str(tmp_path / "small"))
    assert p.returncode == 0 and sh.words() == ["db_reset api"], p


def test_SE_UT_54_試験の間に呼ぶ(home, sh, monkeypatch):
    root = project(home)
    assert sh(root, "prepare").returncode == 0
    for k in ("PATH", "LOG"):
        monkeypatch.setenv(k, sh.env[k])
    sh.log.write_text("", encoding="utf-8")
    env = tool().Environment(root)
    for _ in range(3):
        env.reset()
    assert sh.words() == ["docker ps", *["db_reset api"] * 3]
    assert env.values == {"DB_HOST": "127.0.0.1", "DB_PORT": "3306", "DB_PASSWORD": "ci-only"}


def test_SE_UT_55_CIから呼ぶ部品():
    action = yaml.safe_load((ROOT / "tools/stacks/env/action.yml").read_text(encoding="utf-8"))
    assert action["runs"]["using"] == "composite" and action["inputs"]["component"]["required"] is False
    (step,) = action["runs"]["steps"]
    assert step["shell"] == "bash" and "${{" not in step["run"] and step["env"] == {"COMPONENT": "${{ inputs.component }}"}
    line = step["run"].strip().splitlines()[-1]
    assert line.startswith("uv run python tools/stacks/environment.py prepare")
    for name, want in (("", []), ("api", ["--component", "api"])):
        p = subprocess.run(["bash", "-c", "uv() { printf '%s\\n' \"$@\"; }\n" + step["run"]], capture_output=True, text=True, env={**os.environ, "COMPONENT": name})
        assert p.returncode == 0 and p.stdout.split() == ["run", "python", "tools/stacks/environment.py", "prepare", *want]


def test_SE_UT_56_同梱のファイルは今のCIと同じ():
    path = "tools/stacks/python-react/services.compose.yaml"
    data = yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))
    assert tool().check_services(data, path) == []
    app = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["jobs"]["app"]
    assert data["x-env"] == {k: v for k, v in app["env"].items() if k.startswith("PG")}
    assert data["services"]["db"]["environment"] == app["services"]["db"]["env"]


def test_仕様の行に試験がある():
    text = pathlib.Path(__file__).read_text(encoding="utf-8")
    table = {p.id for k in ("compose", "versions") for p in having(k)}
    ids = [i["id"] for i in SPEC["items"]]
    assert len(set(ids)) == len(ids)
    assert [i for i in ids if i not in table and f"test_{i.replace('-', '_')}_" not in text] == []
