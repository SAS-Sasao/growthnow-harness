"""相手の模擬を本当に起こして確かめる台本（tools/partner_mock_try.py）の、Docker の要らない所のテスト。
起こす確かめそのものは、汎用版の夜の試験（GitHub Actions）が回す。"""
import os
import pathlib
import subprocess
import sys

import pytest

import partner_mock as PM
import partner_mock_try as TRY
from test_level_cover import D, make
from test_partner_mock import API_SEND, FILE_RECV, ifs

ROOT = pathlib.Path(__file__).resolve().parents[2]


def fake(tmp_path, body):
    """docker の代わりに、受けた引数と組の名前を 1 行ずつ書き残す物。"""
    d = tmp_path / "bin"
    d.mkdir()
    log = tmp_path / "docker.log"
    f = d / "docker"
    f.write_text(f'#!/bin/sh\necho "$COMPOSE_PROJECT_NAME $*" >> "{log}"\n{body}\n', encoding="utf-8")
    f.chmod(0o755)
    return d, log


def run(root, bindir):
    return subprocess.run([sys.executable, str(ROOT / "tools/partner_mock_try.py"), "--root", str(root)], capture_output=True, text=True, timeout=60,
                          env=os.environ | {"PATH": f"{bindir}:{os.environ['PATH']}"})


def project(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    return make(root, **{f"{D}/03-interfaces/interfaces.yaml": ifs(FILE_RECV, API_SEND)})


def test_起こせなくても_自分の組だけを必ず止め_案件のファイルに触らない(tmp_path):
    root = project(tmp_path)
    before = sorted(str(f) for f in root.rglob("*"))
    d, log = fake(tmp_path, 'case "$*" in *" up "*) exit 1;; esac')
    p = run(root, d)
    assert p.returncode == 1, p.stdout + p.stderr
    rows = log.read_text(encoding="utf-8").splitlines()
    ups, downs = ([r.split()[0] for r in rows if f" {w} " in f"{r} "] for w in ("up", "down"))
    assert ups and set(ups) == set(downs)
    assert PM.project_name({}) not in ups      # 案件がふだん起こしている組の名前を使わない（止めてしまう）
    assert sorted(str(f) for f in root.rglob("*")) == before


def test_2_組の名前と口は重ならない(tmp_path):
    root = project(tmp_path)
    a, b = TRY.groups(root, tmp_path / "w")
    assert a.env["COMPOSE_PROJECT_NAME"] != b.env["COMPOSE_PROJECT_NAME"]
    ports = [v for g in (a, b) for k, v in g.env.items() if k.startswith("MOCK_PORT_")]
    assert len(ports) == len(set(ports)) == 2 * (3 + 3)      # 固定の口 3 つと、IF の口 3 つ（相手から呼ばれる IF-02 に口は無い）
    for g in (a, b):
        assert (g.root / PM.COMPOSE).exists() and (g.root / PM.OUT / "IF-03/normal.csv").exists()


def test_docker_が無ければ_何もせずに知らせる(tmp_path):
    p = subprocess.run([sys.executable, str(ROOT / "tools/partner_mock_try.py"), "--root", str(project(tmp_path))], capture_output=True, text=True, timeout=60,
                       env=os.environ | {"PATH": str(tmp_path / "none")})
    assert p.returncode == 2 and "docker" in p.stdout


@pytest.mark.parametrize("path, url, others", [
    ("/a", "/a", ["/a/x-other"]), ("/a/{id}/b", "/a/v1/b", ["/a/v1/w/b"]), ("/a/{id}?k=1&d={d}", "/a/v1?k=1&d=v1", ["/a/v1", "/a/v1/w?k=1&d=v1"])])
def test_対応から_当たる要求と当たらない要求を作る(path, url, others):
    itf = dict(API_SEND, path=path)
    req = {"method": "ANY", **PM._path(itf)[0]}
    assert TRY.hit(req) == url and TRY.misses(req) == others
    assert TRY.matches(req, url) and not any(TRY.matches(req, x) for x in others)


def test_手引きに_台本の打ち方が_1_か所だけある():
    found = [f for f in (ROOT / ".claude").rglob("*.md") if "tools/partner_mock_try.py" in f.read_text(encoding="utf-8")]
    assert [f.name for f in found] == ["schemas.md"]
