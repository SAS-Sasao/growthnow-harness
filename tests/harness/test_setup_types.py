"""道具の入れ方の型（案件に配る env-setup の references/setup-types.md）。例は、頁に書いてあるまま動かす。

Docker の中だけで動かす例（PHP）は、本物の Docker で、DB につなぐ所と止めた後に残らない事まで見る。イメージを取るので、GitHub の実行環境だけで回す
（手元で回すときは STACK_ENV_REAL=1）。ほかは偽物で、どこでも回せる。
"""
import os
import pathlib
import re
import subprocess
import sys

import pytest
import yaml
from test_stack_env_real import SEED, TABLES, WHY, examples, ok, project, sh

ROOT = pathlib.Path(__file__).resolve().parents[2]
PAGE = ROOT / "payload/.claude/skills/env-setup/references/setup-types.md"
TEXT = PAGE.read_text(encoding="utf-8")
FILES = dict(re.findall(r"^#### `([^`]+)`.*?\n+```\w*\n(.*?)^```", TEXT, flags=re.M | re.S))
TYPES = ["圧縮ファイル", "台本", "OS の部品", "Docker の中だけ", "同意・契約・ログイン", "Windows だけ", "大きい", "外に出られない"]


def put(root: pathlib.Path, files: dict[str, str]) -> pathlib.Path:
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        p.chmod(0o755)
    return root


def setup(root: pathlib.Path, part: str, **env) -> subprocess.CompletedProcess:
    (root / "out").mkdir(exist_ok=True)
    return subprocess.run([str(root / f"script/gn/{part}/setup"), str(root / "out")], cwd=root, capture_output=True, text=True, timeout=30,
                          env={"PATH": f"{root / 'bin'}:/usr/bin:/bin", "HOME": str(root / "home"), **env})


@pytest.mark.listing
def test_型の表に_8つの型と_担当だけでできるかが全部ある():
    rows = [[c.strip() for c in ln.strip("|").split("|")] for ln in TEXT.split("## 型の表")[1].split("\n## ")[0].splitlines() if re.match(r"\| \d ", ln)]
    assert [r[0][0] for r in rows] == list("12345678") and all(len(r) == 5 and all(r) for r in rows)
    assert [w for w, r in zip(TYPES, rows) if w not in r[0]] == []


@pytest.mark.listing
def test_決める前に型を見る事が_決める担当と手引きに書いてある():
    """環境を作る段まで進んでから、入れられないと分かるのを防ぐ。頁の名前と同じ行に、いつ見るかがある。"""
    for path, when in (("payload/.claude/agents/system-architect.md", "確定の前"), ("payload/.claude/rules/tech-stack.md", "確定の前"),
                       ("payload/.claude/skills/design-team/SKILL.md", "確定の前"), ("payload/.claude/skills/req-team/SKILL.md", "案に書く前"),
                       ("payload/.claude/skills/poc/SKILL.md", "作る前"), ("payload/.claude/agents/env-engineer.md", "道具の入れ方の型"),
                       ("payload/.claude/skills/env-setup/SKILL.md", "決める前の問い"), ("payload/.claude/skills/env-setup/references/components.md", "先に"),
                       ("docs/guide-stack.md", "型")):
        lines = [ln for ln in (ROOT / path).read_text(encoding="utf-8").splitlines() if "setup-types.md" in ln]
        assert [ln for ln in lines if when in ln], (path, when)


@pytest.mark.listing
def test_社内の用意は_客先に出ない所に残す():
    ask = TEXT.split("## 決める前の問い")[1].split("\n## ")[0]
    assert "answer_by: 内部" in ask and "build-definition.yaml" in ask


@pytest.mark.listing
def test_証明書と代理は_別の設定として書く():
    """代理だけを書く daemon.json に、証明書を書かせない（docs.docker.com の engine/daemon/proxy と engine/security/certificates）。"""
    rows = [ln for ln in TEXT.split("## 外に出られない網")[1].splitlines() if ln.startswith("|")]
    assert [ln for ln in rows if "daemon.json" in ln and "証明書" in ln.split("|")[1]] == []
    assert [ln for ln in rows if "/etc/docker/certs.d/" in ln and "証明書" in ln.split("|")[1]]


# ---------------------------------------------------------------- 人の用意を待つ
@pytest.fixture
def batch(tmp_path):
    return put(tmp_path, {k: v for k, v in FILES.items() if "/batch/" in k})


def test_人の用意が要る物は_全部を1度に_する事と聞く先つきで出す(batch):
    put(batch, {"bin/cc": "#!/bin/sh\nexit 0\n"})
    p = setup(batch, "batch")
    assert p.returncode == 1 and "2 件" in p.stderr, p.stderr
    assert [len(re.findall(w, p.stderr)) for w in ("無い物: ", "する事: ", "聞く先: ")] == [2, 2, 2]
    assert "environment.py prepare" in p.stderr.splitlines()[-1] and not (batch / "out/versions.txt").exists()


def test_人の用意がそろえば_入った物に聞いた版を書き_鍵の中身は出さない(batch):
    at = "home/.cache/project-tools/report-tool-12.1"
    put(batch, {"bin/cc": "#!/bin/sh\nexit 0\n", f"{at}/bin/report-tool": "#!/bin/sh\necho 12.1.3\n", f"{at}/license.dat": "himitsu\n"})
    p = setup(batch, "batch")
    assert p.returncode == 0, p.stderr
    assert (batch / "out/versions.txt").read_text(encoding="utf-8") == "report-tool\t12.1.3\n" and "himitsu" not in p.stdout + p.stderr


def test_製品が名前や組の番号まで答えても_版の番号だけを書く(batch):
    at = "home/.cache/project-tools/report-tool-12.1"
    put(batch, {"bin/cc": "#!/bin/sh\nexit 0\n", f"{at}/bin/report-tool": "#!/bin/sh\necho 'Report Tool 12.1.3 (build 88)'\n", f"{at}/license.dat": "x\n"})
    assert setup(batch, "batch").returncode == 0
    assert (batch / "out/versions.txt").read_text(encoding="utf-8") == "report-tool\t12.1.3\n"


# ---------------------------------------------------------------- Docker の中だけ
@pytest.mark.parametrize("docker,says", [("exit 1", ["Docker が無いか、動いていない"]),
                                         ('case $1 in info) ;; *) echo "manifest unknown" >&2; exit 1;; esac', ["manifest unknown", "Docker の側の設定", "指紋を消したり書き換えたりしない", "打ち直す"])])
def test_Dockerかイメージが無ければ_する事を出して止まる(docker, says, tmp_path):
    put(tmp_path, {**FILES, "bin/docker": f"#!/bin/sh\n{docker}\n"})
    p = setup(tmp_path, "web")
    assert p.returncode == 1 and [s for s in says if s not in p.stderr] == [] and not (tmp_path / "out/versions.txt").exists(), p.stderr


LIFE = '''
import json, pathlib, subprocess, sys, time, urllib.request
sys.path.insert(0, "tools")
from stacks import launch
values = dict(x.split("=", 1) for x in pathlib.Path(sys.argv[1]).read_text(encoding="utf-8").splitlines())
part = {"id": "web", "entry": {k: f"script/gn/web/{k}" for k in ("start", "test", "long")}}
here = pathlib.Path.cwd()
def left():
    return subprocess.run(["docker", "ps", "-a", "--filter", "name=gn-web-", "--filter", f"volume={here}", "--format", "{{.Names}}"], capture_output=True, text=True).stdout.split()
p, said = launch.start(here, part, "start", values=values, hold=True), ""
for _ in range(60):
    try:
        said = urllib.request.urlopen("http://127.0.0.1:8080/", timeout=2).read().decode(); break
    except OSError:
        time.sleep(0.5)
launch.stop(p)
time.sleep(1)
stopped = left()
late = [launch.run(here, part, "long", seconds=s) for s in (5, 60)]           # 1 回目は時間切れ。2 回目は、残った入れ物を片付けて終わる
tests = []
for n, ids in enumerate(([], ["UT-001", "UT-002"])):                          # 2 回目は、1 回目がホームに残した物を読み、番号で絞る
    out = here / f"out/r{n}"
    out.mkdir(parents=True)
    d = launch.run(here, part, "test", [str(out), *ids], values={**values, "HTTPS_PROXY": "http://proxy.example:3128"}, seconds=60)
    tests.append([d.code, *((out / "unit.xml").read_text(encoding="utf-8").split() if (out / "unit.xml").exists() else [d.out[-300:]])])
print(json.dumps({"said": said, "stopped": stopped, "late": [d.code for d in late], "left": left(), "tests": tests}))
'''
APP = '<?php $ok = @fsockopen(getenv("PGHOST"), (int) getenv("PGPORT"), $no, $why, 3); echo $ok ? "db ok" : "db ng $why";\n'
# 試験の道具の代わり。渡された所に結果を書き、ホームに残った回数・DB につながるか・代理・番号の絞りを答える
RUNNER = '''<?php
$a = getopt("", ["log-junit:", "filter:"]);
$at = getenv("HOME") . "/count"; $n = (int) @file_get_contents($at) + 1; file_put_contents($at, $n);
$db = @fsockopen(getenv("PGHOST"), (int) getenv("PGPORT"), $no, $why, 3) ? "db" : "no-db";
$hit = implode(",", array_filter(["test_UT_001_a", "test_UT002_b", "test_UT_003_c"], fn($x) => !isset($a["filter"]) || preg_match("/" . $a["filter"] . "/", $x)));
file_put_contents($a["log-junit"], "$n $db " . getenv("HTTPS_PROXY") . " $hit");
'''
LONG = '#!/usr/bin/env bash\nset -euo pipefail\n. script/gn/web/env.sh\nif [ -e apps/web/second ]; then in_box long true; else touch apps/web/second; in_box long sleep 120; fi\n'


@pytest.mark.skipif(os.environ.get("GITHUB_ACTIONS") != "true" and not os.environ.get("STACK_ENV_REAL"), reason=WHY)
def test_Dockerの中だけの例で_DBにつながり_止めた後に残らない(tmp_path):
    db = {k.replace("/api/", "/web/"): v for k, v in examples()["PostgreSQL"].items()}
    web = {k: v for k, v in FILES.items() if "/web/" in k}
    root = project(tmp_path / "pj", {})
    put(root, {**db, **web, "script/gn/web/long": LONG, "apps/web/vendor/bin/phpunit": RUNNER, "apps/web/src/index.php": APP, "db/schema.sql": TABLES, "db/seed.sql": SEED})
    entry = {k: f"script/gn/web/{k}" for k in ("setup", "test", "start", "db_reset")}
    absent = {k: "この試験では使わない" for k in ("build", "lint", "dependency_commands", "screens", "layers", "red")}
    part = {"id": "web", "stack": ["TS-01"], "roots": ["apps/web"], "files": {"source": ["apps/web/src/**"], "test": ["apps/web/contract/**"], "other": [{"glob": "apps/web/vendor/**", "reason": "試験の道具の代わり"}]},
            "results": {"unit": "junit-xml"}, "entry": entry, "absent": absent,
            "alive": {"url": "http://127.0.0.1:8080/", "expect": 200}, "env": {"tools": [{"name": "php", "version": "8.4"}], "services": "docker/services.compose.yaml"}}
    (root / "docs/02-design/00-architecture/build-definition.yaml").write_text(yaml.safe_dump({"schema": 1, "components": [part]}, allow_unicode=True), encoding="utf-8")
    ok(sh(root, "uv run python tools/stacks/stack.py compile"))
    later = tmp_path / "github_env"
    (tmp_path / "home").mkdir()                                               # 入れ物のホームの控えを、手元のホームに作らない
    own = {"UV_CACHE_DIR": ok(sh(root, "uv cache dir")).strip(), "UV_PYTHON_INSTALL_DIR": ok(sh(root, "uv python dir")).strip(), "HOME": str(tmp_path / "home")}
    try:
        assert "php 8.4" in ok(sh(root, "uv run python tools/stacks/environment.py prepare", GITHUB_ENV=str(later), **own))
        got = yaml.safe_load(ok(sh(root, f"uv run python - '{later}' <<'E'\n{LIFE}\nE", **own)).splitlines()[-1])
    finally:
        down = sh(root, "uv run python tools/stacks/environment.py down")
    ok(down)
    assert got == {"said": "db ok", "stopped": [], "late": [None, 0], "left": [],
                   "tests": [[0, "1", "db", "http://proxy.example:3128", "test_UT_001_a,test_UT002_b,test_UT_003_c"], [0, "2", "db", "http://proxy.example:3128", "test_UT_001_a,test_UT002_b"]]}
