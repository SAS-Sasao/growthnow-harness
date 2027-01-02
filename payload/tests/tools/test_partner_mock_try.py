"""相手の模擬を本当に起こして確かめる台本（tools/partner_mock_try.py）の、Docker の要らない所のテスト。
起こす確かめそのものは、汎用版の夜の試験（GitHub Actions）が回す。"""
import os
import pathlib
import signal
import subprocess
import sys
import time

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
    root.mkdir(parents=True)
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


LEFT = 'docker compose -p {} down'


@pytest.mark.parametrize("how", ["exit 1", "exec sleep 30"])
@pytest.mark.parametrize("which", ["a", "b"])
def test_片方の止める命令が失敗か時間切れでも_もう片方を必ず止め_残った組と止める命令を出す(tmp_path, monkeypatch, capsys, how, which):
    d, log = fake(tmp_path, f'case "$COMPOSE_PROJECT_NAME $*" in *-{which}" "*" down "*) {how};; *"ps -aq"*-{which}) echo abc123;; esac')
    monkeypatch.setenv("PATH", f"{d}:{os.environ['PATH']}")
    monkeypatch.setattr(TRY, "STOP", 1)
    pair = TRY.groups(project(tmp_path), tmp_path / "w")
    left = TRY.stop(pair)
    out = capsys.readouterr().out
    bad, ok = (pair if which == "a" else pair[::-1])
    assert left == [bad.name] and LEFT.format(bad.name) in out and LEFT.format(ok.name) not in out
    rows = [r for r in log.read_text(encoding="utf-8").splitlines() if " down " in r]
    assert {r.split()[0] for r in rows} == {bad.name, ok.name}


def test_止める命令が通っても_残った物があれば不合格(tmp_path, monkeypatch, capsys):
    d, _ = fake(tmp_path, 'case "$*" in *"ps -aq"*-b*) echo abc123;; esac')
    monkeypatch.setenv("PATH", f"{d}:{os.environ['PATH']}")
    pair = TRY.groups(project(tmp_path), tmp_path / "w")
    assert TRY.stop(pair) == [pair[1].name]


def test_確かめが全部合っても_止め残りがあれば不合格で終わる(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(TRY.shutil, "which", lambda x: x)
    monkeypatch.setattr(TRY.signal, "signal", lambda *_: None)
    monkeypatch.setattr(TRY.Try, "run", lambda *_: None)
    for left, rc in (([], 0), (["x-b"], 1)):
        monkeypatch.setattr(TRY, "stop", lambda up: left)
        assert TRY.main(["--root", str(project(tmp_path / str(rc)))]) == rc
    assert "x-b" in capsys.readouterr().out.splitlines()[-1]


def test_画面に出せなくなっても_2_組とも止める(tmp_path, monkeypatch):
    """端末を閉じると、知らせを出す所が誤りになる。"""
    class Closed:
        def write(self, *_):
            raise BrokenPipeError

        flush = write

    d, log = fake(tmp_path, "")
    monkeypatch.setenv("PATH", f"{d}:{os.environ['PATH']}")
    pair = TRY.groups(project(tmp_path), tmp_path / "w")
    monkeypatch.setattr(sys, "stdout", Closed())
    assert TRY.stop(pair) == []
    monkeypatch.undo()
    assert {r.split()[0] for r in log.read_text(encoding="utf-8").splitlines() if " down " in r} == {g.name for g in pair}


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGHUP, signal.SIGINT])
def test_途中で止められても_端末を閉じられても_起こした組を止める(tmp_path, sig):
    d, log = fake(tmp_path, 'case "$*" in *" up "*) exec sleep 30;; esac')
    p = subprocess.Popen([sys.executable, str(ROOT / "tools/partner_mock_try.py"), "--root", str(project(tmp_path))], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         env=os.environ | {"PATH": f"{d}:{os.environ['PATH']}"})
    for _ in range(200):
        if log.exists() and " up " in log.read_text(encoding="utf-8"):
            break
        time.sleep(0.05)
    p.send_signal(sig)
    p.communicate(timeout=20)
    assert p.returncode not in (0, None)
    rows = log.read_text(encoding="utf-8").splitlines()
    assert {r.split()[0] for r in rows if " up " in r} == {r.split()[0] for r in rows if " down " in r}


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
