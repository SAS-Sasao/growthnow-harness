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
    """環境を作る段まで進んでから、入れられないと分かるのを防ぐ。"""
    for path in ("payload/.claude/agents/system-architect.md", "payload/.claude/agents/env-engineer.md", "payload/.claude/skills/env-setup/SKILL.md",
                 "payload/.claude/skills/env-setup/references/components.md", "payload/.claude/rules/tech-stack.md",
                 "payload/.claude/skills/design-team/SKILL.md", "docs/guide-stack.md"):
        assert "setup-types.md" in (ROOT / path).read_text(encoding="utf-8"), path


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
part = {"id": "web", "entry": {"start": "script/gn/web/start", "long": "script/gn/web/long"}}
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
print(json.dumps({"said": said, "stopped": stopped, "late": [d.code for d in late], "left": left()}))
'''
APP = '<?php $ok = @fsockopen(getenv("PGHOST"), (int) getenv("PGPORT"), $no, $why, 3); echo $ok ? "db ok" : "db ng $why";\n'
LONG = '#!/usr/bin/env bash\nset -euo pipefail\n. script/gn/web/env.sh\nif [ -e apps/web/second ]; then in_box long true; else touch apps/web/second; in_box long sleep 120; fi\n'


@pytest.mark.skipif(os.environ.get("GITHUB_ACTIONS") != "true" and not os.environ.get("STACK_ENV_REAL"), reason=WHY)
def test_Dockerの中だけの例で_DBにつながり_止めた後に残らない(tmp_path):
    db = {k.replace("/api/", "/web/"): v for k, v in examples()["PostgreSQL"].items()}
    web = {k: v for k, v in FILES.items() if "/web/" in k}
    root = project(tmp_path / "pj", {})
    put(root, {**db, **web, "script/gn/web/long": LONG, "apps/web/src/index.php": APP, "db/schema.sql": TABLES, "db/seed.sql": SEED})
    entry = {k: f"script/gn/web/{k}" for k in ("setup", "start", "db_reset")}
    absent = {k: "この試験では使わない" for k in ("build", "test", "lint", "dependency_commands", "screens", "layers", "results", "red")}
    part = {"id": "web", "stack": ["TS-01"], "roots": ["apps/web"], "files": {"source": ["apps/web/**"]}, "entry": entry, "absent": absent,
            "alive": {"url": "http://127.0.0.1:8080/", "expect": 200}, "env": {"tools": [{"name": "php", "version": "8.4"}], "services": "docker/services.compose.yaml"}}
    (root / "docs/02-design/00-architecture/build-definition.yaml").write_text(yaml.safe_dump({"schema": 1, "components": [part]}, allow_unicode=True), encoding="utf-8")
    ok(sh(root, "uv run python tools/stacks/stack.py compile"))
    later = tmp_path / "github_env"
    try:
        assert "php 8.4" in ok(sh(root, "uv run python tools/stacks/environment.py prepare", GITHUB_ENV=str(later)))
        got = yaml.safe_load(ok(sh(root, f"uv run python - '{later}' <<'E'\n{LIFE}\nE")).splitlines()[-1])
    finally:
        down = sh(root, "uv run python tools/stacks/environment.py down")
    ok(down)
    assert got == {"said": "db ok", "stopped": [], "late": [None, 0], "left": []}
