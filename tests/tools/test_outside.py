"""起こしたアプリを外から叩く部品（tools/stacks/outside.py）と、画面の試験の起動（tools/stacks/e2e-up.sh）の試験。

仕様は手引き「作り方の定義」の「シナリオを外から叩く」「画面の試験の起動と見本データ」。
同じシナリオと同じ手順のファイルを、違う言語で書いた同じ働きのアプリに当て、言語によらず同じ結果になることを見る。
"""
from __future__ import annotations

import contextlib
import functools
import importlib
import json
import os
import pathlib
import shutil
import signal
import socket
import subprocess
import sys
import types
import time
import urllib.request
import xml.etree.ElementTree as ET

import pytest
import source_yaml as yaml
from own_tools import own

ROOT = pathlib.Path(__file__).resolve().parents[2]       # 汎用版では payload、案件では案件の根
DEF = "docs/02-design/00-architecture/build-definition.yaml"



@functools.cache
def tools() -> pathlib.Path:
    """打つ道具の置き場。この木の道具を打つと、隣で回る試験まで無人の作業に見えるので、写しを使う（own_tools.py）。
    案件の conftest が読む図の道具のために、体裁と命名の決まりも写す。"""
    for f in ("style.yaml", "standards/naming.yaml"):
        (own() / "templates/standards").mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / "templates" / f, own() / "templates" / f)
    return own() / "tools"


@pytest.fixture(scope="module", autouse=True)
def _own_stacks():
    """この過程の中で読む stacks も、写しの物にする。終わりに元へ戻し、ほかのファイルの試験に混ぜない。"""
    def take() -> dict:
        return {k: sys.modules.pop(k) for k in list(sys.modules) if k.split(".")[0] == "stacks"}
    was, paths = take(), [*sys.path]
    sys.modules["stacks"] = package = types.ModuleType("stacks")
    package.__path__ = [str(tools() / "stacks")]
    yield
    take()
    sys.modules.update(was)
    sys.path[:] = paths


# ---------------------------------------------------------------- 同じ働きのアプリを、違う言語で
# GET /health → 200。POST /orders → 枠の中なら 201 と「確定」、超えたら 201 と「保留」
PY = '''import http.server, json, os, sys, time
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def reply(self, code, text, **headers):
        body = text.encode()
        self.send_response(code)
        for k, v in headers.items(): self.send_header(k, v)
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.path == "/health": return self.reply(200, "ok")
        if self.path == "/old": return self.reply(302, "", Location="/health")
        if self.path == "/env": return self.reply(200, json.dumps(dict(os.environ)))
        if self.path.startswith("/echo"): return self.reply(200, self.path)
        if self.path in ("/marked404", "/marked405"): return self.reply(int(self.path[-3:]), "GN_NOT_IMPLEMENTED")
        if self.path == "/sjis": self.send_response(200); self.end_headers(); return self.wfile.write("受注".encode("cp932"))
        if self.path == "/cut": self.send_response(200); self.send_header("Content-Length", "99"); self.end_headers(); return self.wfile.write(b"ab")
        if self.path in ("/huge", "/drip"):
            self.send_response(200); self.end_headers(); end = time.time() + 10
            while time.time() < end: self.wfile.write(b"x" * (1 << 20 if self.path == "/huge" else 1)); self.wfile.flush(); time.sleep(0 if self.path == "/huge" else 0.05)
        if self.path == "/die": self.reply(200, "bye"); self.wfile.flush(); os._exit(3)
        self.reply(404, "404 page not found")
    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path != "/orders": return self.reply(404, "404 page not found")
        BODY
http.server.ThreadingHTTPServer.allow_reuse_address = True
http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
'''
JS = '''const http = require("http");
http.createServer((q, r) => {
  let t = ""; q.on("data", c => t += c); q.on("end", () => {
    const reply = (code, text) => { r.writeHead(code); r.end(text); };
    if (q.url === "/health") return reply(200, "ok");
    if (q.url !== "/orders") return reply(404, "404 page not found");
    const d = JSON.parse(t);
    BODY
  });
}).listen(PORT, "127.0.0.1");
'''
JAVA = '''import com.sun.net.httpserver.*;
import java.net.*; import java.nio.charset.StandardCharsets; import java.util.regex.*;
public class App {
  static int num(String t, String k) { Matcher m = Pattern.compile("\\"" + k + "\\": *(\\\\d+)").matcher(t); m.find(); return Integer.parseInt(m.group(1)); }
  static void reply(HttpExchange x, int code, String text) throws java.io.IOException {
    byte[] b = text.getBytes(StandardCharsets.UTF_8); x.sendResponseHeaders(code, b.length); x.getResponseBody().write(b); x.close(); }
  public static void main(String[] a) throws Exception {
    HttpServer s = HttpServer.create(new InetSocketAddress("127.0.0.1", PORT), 0);
    s.createContext("/", x -> reply(x, 404, "404 page not found"));
    s.createContext("/health", x -> reply(x, 200, "ok"));
    s.createContext("/orders", x -> { String t = new String(x.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
      BODY
    });
    s.start();
  }
}
'''
LANGS = {       # 名前 → (動かす物, ファイル, 中身, 状態 → BODY)
    "python": (sys.executable, "app.py", PY, {
        "骨組み": 'self.reply(501, "GN_NOT_IMPLEMENTED")',
        "実装": 'self.reply(201, json.dumps({"state": "確定" if d["used"] + d["amount"] <= d["limit"] else "保留"}))',
        "壊れ": 'self.reply(201, json.dumps({"state": "確定" if d["used"] + d["amount"] < d["limit"] else "保留"}))'}),
    "node": ("node", "app.js", JS, {
        "骨組み": 'reply(501, "GN_NOT_IMPLEMENTED");',
        "実装": 'reply(201, JSON.stringify({state: d.used + d.amount <= d.limit ? "確定" : "保留"}));',
        "壊れ": 'reply(201, JSON.stringify({state: d.used + d.amount < d.limit ? "確定" : "保留"}));'}),
    "java": ("java", "App.java", JAVA, {
        "骨組み": 'reply(x, 501, "GN_NOT_IMPLEMENTED");',
        "実装": 'reply(x, 201, "{\\"state\\": \\"" + (num(t, "used") + num(t, "amount") <= num(t, "limit") ? "確定" : "保留") + "\\"}");',
        "壊れ": 'reply(x, 201, "{\\"state\\": \\"" + (num(t, "used") + num(t, "amount") < num(t, "limit") ? "確定" : "保留") + "\\"}");'}),
}
FEATURE = '''# language: ja
機能: 与信
  シナリオ: 枠の中なら確定する
    前提 与信の限度が 100 で、使用中が 80
    もし 金額 20 の受注を登録する
    ならば 受注の状態は "確定" になる
  シナリオ: 枠を超えたら保留にする
    前提 与信の限度が 100 で、使用中が 80
    もし 金額 21 の受注を登録する
    ならば 受注の状態は "保留" になる
'''
STEPS = '''import pytest
from pytest_bdd import given, parsers, scenarios, then, when
scenarios("credit/credit.feature")

@pytest.fixture
def box(): return {}

@given(parsers.parse("与信の限度が {limit:d} で、使用中が {used:d}"))
def _(box, limit, used): box.update(limit=limit, used=used)

@when(parsers.parse("金額 {amount:d} の受注を登録する"))
def _(box, outside, amount):
    box["reply"] = outside.http("POST", "/orders", json={"limit": box["limit"], "used": box["used"], "amount": amount})

@then(parsers.parse('受注の状態は "{state}" になる'))
def _(box, state):
    assert box["reply"].status == 201, box["reply"].text
    assert box["reply"].json()["state"] == state
'''
TEST = "tests/steps/credit/test_credit.py"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def used(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def gone(port: int, seconds: float = 15) -> bool:
    end = time.monotonic() + seconds
    while used(port) and time.monotonic() < end:
        time.sleep(0.1)
    return not used(port)


def sweep(root: pathlib.Path) -> None:
    """この試験の案件で動いているアプリだけを止める。"""
    for pid in subprocess.run(["pgrep", "-f", "apps/api/app.py"], capture_output=True, text=True).stdout.split():
        if os.path.realpath(f"/proc/{pid}/cwd") == str(root.resolve()):
            os.kill(int(pid), signal.SIGKILL)


def script(root: pathlib.Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    p.chmod(0o755)


def write(root: pathlib.Path, rel: str, text: str) -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text, encoding="utf-8")


def app(root: pathlib.Path, state: str, lang: str = "python") -> None:
    """アプリの中身を、骨組み・実装・壊れのどれかにする。"""
    _, name, text, bodies = LANGS[lang]
    port = yaml.safe_load((root / DEF).read_text(encoding="utf-8"))["components"][0]["alive"]["url"].split(":")[2].split("/")[0]
    write(root, f"apps/api/{name}", text.replace("PORT", port).replace("BODY", bodies[state]))


def define(root: pathlib.Path, components: list[dict]) -> None:
    write(root, DEF, yaml.safe_dump({"schema": 1, "components": components}, allow_unicode=True, sort_keys=False))
    p = subprocess.run([sys.executable, str(tools() / "stacks/stack.py"), "--root", str(root), "compile"], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr


def component(port: int | None, name: str = "api", db: bool = False, **entry) -> dict:
    """部品 1 つの定義。port が無ければ終わる部品。db は、DB を使う部品。"""
    absent = {k: "この試験では使わない" for k in ("setup", "build", "test", "lint", "env", "stack", "dependency_commands", "screens") if k not in entry and not (db and k == "env")}
    if db and "db_reset" not in entry:
        absent["db_reset"] = "この試験では戻さない"
    return {"id": name, "roots": [f"apps/{name}"], "files": {"source": [f"apps/{name}/**"]},
            "entry": {"start": f"script/gn/{name}/start", **{k: f"script/gn/{name}/{k}" for k in entry}},
            "red": {"marker": "GN_NOT_IMPLEMENTED"}, **({"env": {"services": "docker/services.yaml"}} if db else {}),
            "alive": {"url": f"http://127.0.0.1:{port}/health", "expect": 200} if port else {"exit": 0}, "absent": absent}


def project(root: pathlib.Path, state: str = "実装", lang: str = "python", db: bool = False, **entry) -> int:
    """入口 start だけで起きるアプリと、シナリオ 2 本の案件。返すのは番号（ポート）。"""
    port, (cmd, name, *_) = free_port(), LANGS[lang]
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    write(root, "pyproject.toml", '[tool.pytest.ini_options]\ntestpaths = ["tests"]\nbdd_features_base_dir = "specs/features"\n')
    write(root, "tests/conftest.py", (ROOT / "tests/conftest.py").read_text(encoding="utf-8"))
    write(root, "specs/features/credit/credit.feature", FEATURE)
    write(root, TEST, STEPS)
    for k, text in entry.items():
        script(root, f"script/gn/api/{k}", text)
    if "start" not in entry:
        script(root, "script/gn/api/start", f"#!/bin/sh\n'{cmd}' apps/api/{name}\n")       # exec しない。子が残らないことも見る
    define(root, [component(port, db=db, **{k: v for k, v in entry.items() if k != "start"})])
    app(root, state, lang)
    return port


# DB をそろえる道具（tools/stacks/environment）の代わり。この試験は Docker を使わない。db_reset の入口を打つ所だけが本物と同じ
FAKE_DB = '''import pathlib, subprocess, sys, types
class Failed(Exception): pass
class CannotRun(Exception): pass
class Environment:
    values = {"PGHOST": "127.0.0.1", "PGPORT": "55432"}
    def __init__(self, root): self.root = pathlib.Path(root)
    def reset(self):
        for f in sorted(self.root.glob("script/gn/*/db_reset")): subprocess.run([str(f)], cwd=self.root, check=True)
m = types.ModuleType("stacks.environment"); m.Environment, m.Failed, m.CannotRun = Environment, Failed, CannotRun
sys.modules["stacks.environment"] = m
'''


def env(**more) -> dict:
    keep = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_") and k != "CI_SKIP_E2E"}
    return {**keep, "PYTHONPATH": str(tools()), **more}


def pytest_in(root: pathlib.Path, *args, db: bool = False, **more) -> subprocess.CompletedProcess:
    write(root, "fakes/fake_db.py", FAKE_DB)
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *(["-p", "fake_db"] if db else []), *(args or [TEST])], cwd=root,
                          env=env(**{"PYTHONPATH": os.pathsep.join([str(tools()), str(root / "fakes")]), **more}),
                          capture_output=True, text=True, timeout=120)


def red(root: pathlib.Path) -> dict:
    p = subprocess.run([sys.executable, str(tools() / "red_check.py"), "--root", str(root), "--json", TEST], capture_output=True, text=True, env=env(), timeout=120)
    assert p.returncode in (0, 1), p.stderr
    return json.loads(p.stdout)


def contract(root: pathlib.Path) -> list:
    code = f"import contract_tests, json, pathlib; print(json.dumps(contract_tests.run(pathlib.Path({str(root)!r}))))"
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env(), timeout=120)
    return json.loads(p.stdout)


def outside():
    from stacks import outside as o
    return o


@pytest.fixture
def apps(tmp_path):
    """tmp_path の案件を起こして叩く口。試験の終わりに止める。"""
    made = []

    def make(**kw):
        port = project(tmp_path, **kw)
        made.append(outside().Apps(tmp_path))
        return made[-1], port

    yield make
    for a in made:
        a.stop()


# ---------------------------------------------------------------- 言語が違っても、同じシナリオ
@pytest.mark.parametrize("lang", LANGS)
def test_同じシナリオと手順で_骨組みは赤_実装すれば合格_壊せば不合格になる(tmp_path, lang):
    if not shutil.which(LANGS[lang][0]):
        pytest.skip(f"{LANGS[lang][0]} が無い（GitHub の ubuntu-latest には入っている）")
    port = project(tmp_path, "骨組み", lang)
    got = red(tmp_path)
    assert got["ok"] and got["counts"]["未実装"] == 2, got
    app(tmp_path, "実装", lang)
    assert contract(tmp_path) == []
    app(tmp_path, "壊れ", lang)
    assert [(n.split("::")[1], why) for n, why in contract(tmp_path)] == [("test_枠の中なら確定する", "失敗")]
    assert gone(port, 0)                  # 終わった後に、起こした物が残っていない


def test_手順の打ち間違いと未実装は_記録から見分けられる(tmp_path):
    """打ち間違いの URL は 404 になり、例外にならない。未実装の印の有無で分けられるようにする。"""
    project(tmp_path, "骨組み")

    def record() -> list[tuple[bool, str | None]]:
        pytest_in(tmp_path, TEST, "--junitxml=r.xml")
        return [(c.find("failure").get("message").startswith("stacks.outside.Unimplemented"),
                 next((p.get("value") for p in c.iter("property") if p.get("name") == "outside"), None)) for c in ET.parse(tmp_path / "r.xml").iter("testcase")]

    assert record() == [(True, "1")] * 2
    write(tmp_path, TEST, STEPS.replace('"/orders"', '"/ordres"'))
    assert record() == [(False, "1")] * 2


def test_起きないアプリは_赤でなくテストの誤りになり_部品の記録が出る(tmp_path):
    project(tmp_path, start="#!/bin/sh\necho 設定のファイルが無い >&2\nexit 4\n")
    got = red(tmp_path)
    assert got["counts"]["テストの誤り"] == 2 and not got["ok"]
    assert all("終了コード 4" in r["reason"] and "設定のファイルが無い" in r["reason"] for r in got["rows"]), got


def test_応答の番号が違い続ければ_上限で止まり_最後の応答を言う(apps, monkeypatch):
    a, port = apps()
    a.residents[0].data["alive"]["expect"] = 204
    monkeypatch.setattr(outside(), "WAIT", 2)
    with pytest.raises(outside().StackError, match="200.*204"), a.scenario():
        pass
    assert gone(port)
    t = time.monotonic()
    with pytest.raises(outside().StackError, match="200.*204"), a.scenario():
        pass
    assert time.monotonic() - t < 1       # 起きないと分かったら、シナリオのたびに待たない


# ---------------------------------------------------------------- 起こす・止める
@pytest.mark.parametrize("host, stops", [("127.0.0.1", True), ("0.0.0.0", True), ("::1", False)])
def test_番号が使われていれば_前のアプリを試さずに止まる(apps, host, stops):
    """::1 だけで開いたアプリは、127.0.0.1 あての要求に答えないので、試す相手を取り違えない。"""
    a, port = apps()
    with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET) as old:
        try:
            old.bind((host, port))
        except OSError as e:
            pytest.skip(f"{host} で開けない（{e}）")
        old.listen()
        if stops:
            with pytest.raises(outside().StackError, match=f"(?s){port}.*使われている.*ss -ltnp"), a.scenario():
                pass
        else:
            with a.scenario():
                assert a.http("GET", "/health").text == "ok"


def test_番号を握ったまま固まった物がいても_空いていると読まない(apps):
    """要求を受け取らないアプリは、溜まると接続にも応えなくなる。"""
    a, port = apps()
    with socket.socket() as old, contextlib.ExitStack() as waiting:
        old.bind(("127.0.0.1", port))
        old.listen(0)
        for _ in range(4):
            s = waiting.enter_context(socket.socket())
            s.setblocking(False)
            s.connect_ex(("127.0.0.1", port))
        with pytest.raises(outside().StackError, match="使われている"), a.scenario():
            pass


def test_組み立てと初期化と起動の順と_シナリオごとの初期化(tmp_path):
    log = "#!/bin/sh\necho NAME >> order.log\n"
    port = project(tmp_path, build=log.replace("NAME", "build"), db_reset=log.replace("NAME", "db_reset"), seed=log.replace("NAME", "seed"), db=True,
                   start=f"#!/bin/sh\necho start >> order.log\nexec '{sys.executable}' apps/api/app.py\n")
    p = pytest_in(tmp_path, db=True)
    assert "2 passed" in p.stdout, p.stdout
    assert (tmp_path / "order.log").read_text().split() == ["build", "db_reset", "start", "db_reset"]
    assert gone(port, 0)


def two(root: pathlib.Path, **starts) -> dict[str, int]:
    """部品 2 つの案件。starts は、起動の入口を替える部品。"""
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    ports = {name: free_port() for name in ("api", "web")}
    for name, port in ports.items():
        write(root, f"apps/{name}/app.py", PY.replace("PORT", str(port)).replace("BODY", "pass"))
        script(root, f"script/gn/{name}/start", starts.get(name) or f"#!/bin/sh\nexec '{sys.executable}' apps/{name}/app.py\n")
    define(root, [component(port, name) for name, port in ports.items()])
    return ports


def test_部品が_2_つなら_どちらに送るかを書かせる(tmp_path):
    ports = two(tmp_path)
    a = outside().Apps(tmp_path)
    with a.scenario():
        for name, port in ports.items():
            assert a.http("GET", "/health", component=name).status == 200 and a.url(name).endswith(f":{port}")
        with pytest.raises(outside().StackError, match="api・web"):
            a.http("GET", "/health")
    a.stop()
    assert all(gone(p, 0) for p in ports.values())


@pytest.mark.parametrize("name", ["api", "web"])
def test_部品の片方が起きなければ_もう片方も残さない(tmp_path, name):
    ports = two(tmp_path, **{name: "#!/bin/sh\nsleep 1\nexit 5\n"})
    with pytest.raises(outside().StackError, match=f"{name}.*終了コード 5"), outside().Apps(tmp_path).scenario():
        pass
    assert all(gone(p, 0) for p in ports.values())


def test_裏へ回って先に終わる入口は_起きたと数えず_残さない(apps):
    a, port = apps(start=f"#!/bin/sh\n'{sys.executable}' apps/api/app.py &\nsleep 1\nexit 0\n")
    with pytest.raises(outside().StackError, match="終了コード 0.*前に出たまま"), a.scenario():
        time.sleep(3)
    assert gone(port, 0)


def test_止めても番号が空かなければ_黙って終わらない(tmp_path):
    """別の組へ移った子には、止める合図が届かない。残ると、次の回が古いアプリに当たる。"""
    port = project(tmp_path, start=f"#!/bin/sh\nsetsid '{sys.executable}' apps/api/app.py &\necho $! > pid\nwait\n")
    a = outside().Apps(tmp_path)
    try:
        with a.scenario():
            pass
        with pytest.raises(outside().StackError, match=f"{port}.*止めた後"):
            a.stop()
    finally:
        sweep(tmp_path)
    assert gone(port)


def database(monkeypatch, root: pathlib.Path, **wrong) -> list[str]:
    """DB をそろえる道具（tools/stacks/environment）の代わり。呼ばれた物を記録する。"""
    calls = []

    class Failed(Exception):
        pass

    class Environment:
        values = {"PGHOST": "127.0.0.1", "PGPORT": "55432"}

        def __init__(self, at):
            assert at == root.resolve()

        def reset(self):
            calls.append("reset")
            if wrong:
                raise Failed(wrong["why"])

    fake = types.ModuleType("stacks.environment")
    fake.Environment, fake.Failed, fake.CannotRun = Environment, Failed, type("CannotRun", (Exception,), {})
    monkeypatch.setitem(sys.modules, "stacks.environment", fake)
    monkeypatch.setattr(importlib.import_module("stacks"), "environment", fake, raising=False)
    return calls


def with_db(root: pathlib.Path, **entry) -> int:
    return project(root, db=True, **{"db_reset": "#!/bin/sh\n: > wiped\n", **entry})


def test_DB_は_そろえる道具に戻させ_接続の値を部品に渡す(tmp_path, monkeypatch):
    """db_reset はデータを消す。その道具が起こした DB かを確かめずに、ここから直に打たない。"""
    with_db(tmp_path)
    calls = database(monkeypatch, tmp_path)
    monkeypatch.setenv("PGHOST", "db.example.invalid")
    a = outside().Apps(tmp_path)
    for n in (1, 2):
        with a.scenario():
            assert a.http("GET", "/env").json()["PGHOST"] == "127.0.0.1" and calls == ["reset"] * n
    a.stop()
    assert not (tmp_path / "wiped").exists()


@pytest.mark.parametrize("have", [True, False], ids=["道具が断る", "道具が無い"])
def test_DB_をそろえる道具が断るか無ければ_何も消さず起こさない(tmp_path, monkeypatch, have):
    port = with_db(tmp_path)
    if have:
        database(monkeypatch, tmp_path, why="先に prepare を打つ")
    else:
        monkeypatch.delattr(importlib.import_module("stacks"), "environment", raising=False)
        monkeypatch.setitem(sys.modules, "stacks.environment", None)
    with pytest.raises(outside().StackError, match="先に prepare を打つ" if have else "environment"), outside().Apps(tmp_path).scenario():
        pass
    assert not (tmp_path / "wiped").exists() and not used(port)


def test_DB_をそろえる道具に_ここで使う名前がある(tmp_path):
    """上の代わりの道具が、実物と違う形にならないように照らす。"""
    with_db(tmp_path)
    write(tmp_path, "docker/services.yaml", "services: {}\n")
    e = importlib.import_module("stacks.environment")
    made = e.Environment(tmp_path)
    assert callable(made.reset) and made.values == {} and issubclass(e.Failed, Exception) and issubclass(e.CannotRun, Exception)


def test_つなぐ値は_起こすたびに読む(tmp_path, monkeypatch):
    """DB の番号は起こすたびに変わる。始めに写し取ると、前の番号の DB につながる。"""
    with_db(tmp_path)
    calls = database(monkeypatch, tmp_path)
    fake = sys.modules["stacks.environment"].Environment
    monkeypatch.setattr(fake, "values", property(lambda self: {"PGPORT": str(50000 + len(calls))}))
    a = outside().Apps(tmp_path)
    for n in (1, 2):
        with a.scenario():
            assert a.http("GET", "/env").json()["PGPORT"] == str(50000 + n)
        a.stop()


def test_動いている間に_DB_が起こし直されたら_部品も起こし直す(tmp_path, monkeypatch):
    """そのままだと、戻したのは新しい DB、部品がつながるのは前の DB になる。"""
    with_db(tmp_path)
    calls = database(monkeypatch, tmp_path)
    fake = sys.modules["stacks.environment"].Environment
    monkeypatch.setattr(fake, "values", property(lambda self: {"PGPORT": "50001" if len(calls) < 3 else "50002"}))
    a, seen = outside().Apps(tmp_path), []
    for _ in range(3):
        with a.scenario():
            seen.append((a.http("GET", "/env").json()["PGPORT"], a.parts["api"].proc.pid))
    a.stop()
    assert [x for x, _ in seen] == ["50001", "50001", "50002"] and seen[0][1] == seen[1][1] != seen[2][1]


def test_DB_がまだ無いときのつなぐ値の誤りは_環境の誤りとして言い_起こし方の確かめは通す(tmp_path, monkeypatch):
    with_db(tmp_path)
    database(monkeypatch, tmp_path)
    fake = sys.modules["stacks.environment"]

    def values(self):
        raise fake.CannotRun("先に prepare を打つ")
    monkeypatch.setattr(fake.Environment, "values", property(values))
    with pytest.raises(outside().StackError, match="先に prepare を打つ"), outside().Apps(tmp_path).scenario():
        pass
    for args in (["up", "--check"], ["url", "api"]):
        monkeypatch.setattr(sys, "argv", ["outside", "--root", str(tmp_path), *args])
        assert outside().main() == 0
    p = subprocess.run(up_command(tmp_path, "up"), capture_output=True, text=True, env=env(), timeout=120)      # 本物の道具。DB のファイルが無い
    assert p.returncode == 1 and "DB をそろえられない" in p.stderr and "Traceback" not in p.stderr, p.stderr


@pytest.mark.parametrize("name", ["db_reset", "seed"])
def test_道具が起こした_DB_の無い案件では_DB_を消す入口も見本データも打たない(tmp_path, name):
    """手元の設定が指す、開発用や外の DB に届くのを止める。定義の確かめでも止まるので、写し（JSON）を直に書き換えた形で見る。"""
    port = with_db(tmp_path, seed="#!/bin/sh\n: > wiped\n")
    made = tmp_path / DEF.replace(".yaml", ".json")
    data = json.loads(made.read_text(encoding="utf-8"))
    del data["components"][0]["env"]
    data["components"][0]["entry"].pop({"db_reset": "seed", "seed": "db_reset"}[name])
    made.write_text(json.dumps(data), encoding="utf-8")
    p = cli(tmp_path, "up", DATABASE_URL="postgres://app@dev.example.invalid/app")
    assert p.returncode == 1 and name in p.stderr and "env.services" in p.stderr, p.stdout + p.stderr
    assert not (tmp_path / "wiped").exists() and not used(port)


def test_組み立てが落ちたら_入口の名前と出力を言って止まる(apps):
    a, port = apps(build="#!/bin/sh\necho 部品が無い\nexit 2\n")
    with pytest.raises(outside().StackError, match="(?s)api.*build.*終了コード 2.*部品が無い"), a.scenario():
        pass
    assert not used(port)


# ---------------------------------------------------------------- 同じ番号・同じ案件の取り合い
def test_同じ番号の案件を_2_か所で続けて始めても_相手のアプリを試さない(tmp_path):
    """起動の遅いアプリでは、番号が空いて見える間に 2 つ目が始まる。壊れた実装が、相手の正しいアプリで合格してはいけない。"""
    good, bad = tmp_path / "good", tmp_path / "bad"
    slow = f"#!/bin/sh\nsleep 3\nexec '{sys.executable}' apps/api/app.py\n"
    port = project(good, start=slow)
    project(bad, start=slow)
    define(bad, [component(port)])
    app(bad, "壊れ")
    write(good, TEST, STEPS + "\nimport time\ndef test_z(outside): time.sleep(3)\n")
    first = subprocess.Popen([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", TEST], cwd=good, env=env(), stdout=subprocess.PIPE, text=True)
    time.sleep(1.5)
    second = pytest_in(bad)
    assert "passed" not in second.stdout and f"番号 {port}" in second.stdout, second.stdout
    assert "3 passed" in first.communicate(timeout=60)[0]


def test_鍵を使わないほかの物が_後から番号を開いても_その応答を自分の物と読まない(tmp_path):
    if not os.path.exists("/proc/net/tcp"):
        pytest.skip("番号を開いているプロセスを調べる /proc が無い OS")
    port = project(tmp_path, start="#!/bin/sh\nsleep 60\n")
    write(tmp_path, "other.py", PY.replace("PORT", str(port)).replace("BODY", "pass"))
    other = subprocess.Popen(["sh", "-c", f"sleep 2; exec '{sys.executable}' other.py"], cwd=tmp_path, start_new_session=True)
    a = outside().Apps(tmp_path)
    try:
        with pytest.raises(outside().StackError, match=f"(?s){port}.*部品 api の起こした物でない.*other.py"), a.scenario():
            pass
    finally:
        os.killpg(other.pid, signal.SIGKILL)
        other.wait()


@pytest.mark.parametrize("name, passes", [("docker-proxy", True), ("com.docker.backend", True), ("pasta.avx2", True), ("my-proxy", False)])
def test_入れ物の番号を中継する物なら_ほかのプロセスでも通す(tmp_path, capsys, name, passes):
    """中継のプロセスは、起こした部品の子にならない。名前は機械が 15 文字で切る。"""
    if not os.path.exists("/proc/net/tcp"):
        pytest.skip("番号を開いているプロセスを調べる /proc が無い OS")
    port = project(tmp_path, start="#!/bin/sh\nsleep 60\n")
    write(tmp_path, "other.py", PY.replace("PORT", str(port)).replace("BODY", "pass"))
    (tmp_path / name).symlink_to(os.path.realpath(sys.executable))
    other = subprocess.Popen(["sh", "-c", f"sleep 2; exec ./{name} other.py"], cwd=tmp_path, start_new_session=True)
    a = outside().Apps(tmp_path)
    try:
        with contextlib.nullcontext() if passes else pytest.raises(outside().StackError, match="起こした物でない"), a.scenario():
            pass
        assert ("鍵だけで守る" in capsys.readouterr().out) == passes
    finally:
        os.killpg(other.pid, signal.SIGKILL)
        other.wait()
        a.stop()


def test_番号を開いた相手を見分けられなければ_そう出して通す(apps, monkeypatch, capsys):
    """入れ物（コンテナ）で動かす入口では、番号を開くのはほかの持ち主の中継のプロセスになる。"""
    monkeypatch.setattr(outside(), "listeners", lambda port: None)
    a, port = apps()
    with a.scenario():
        assert a.http("GET", "/health").status == 200
    assert f"{port}" in capsys.readouterr().out


def test_up_の間に試験を打つと_組み立ても_DB_の初期化もせずに止まる(tmp_path):
    log = "#!/bin/sh\necho NAME >> order.log\n"
    port = with_db(tmp_path, build=log.replace("NAME", "build"), db_reset=log.replace("NAME", "db_reset"))
    try:
        assert cli(tmp_path, "up").returncode == 0
        before = (tmp_path / "order.log").read_text()
        p = pytest_in(tmp_path, db=True)
        assert "passed" not in p.stdout and "down" in p.stdout, p.stdout
        assert (tmp_path / "order.log").read_text() == before and used(port)
    finally:
        cli(tmp_path, "down")
    assert "2 passed" in pytest_in(tmp_path, db=True).stdout             # 止めれば、また使える


def test_番号がふさがっていれば_組み立てる前に止まる(apps, tmp_path):
    a, port = apps(build="#!/bin/sh\n: > built\n")
    with socket.socket() as old:
        old.bind(("127.0.0.1", port))
        old.listen()
        with pytest.raises(outside().StackError, match="使われている"), a.scenario():
            pass
    assert not (tmp_path / "built").exists()


def test_終わる部品だけの案件も_同時には走らせない(tmp_path):
    batch(tmp_path, "exit 0\n")
    one, two = outside().Apps(tmp_path), outside().Apps(tmp_path)
    with one.scenario():
        with pytest.raises(outside().StackError, match="ほかの実行"), two.scenario():
            pass
    one.stop()
    with outside().Apps(tmp_path).scenario():
        pass


def test_試験が途中で止め切られても_起こした物が残らない(tmp_path):
    """赤の確かめと契約の試験は、時間切れの pytest を SIGKILL で止める。残ると、次の回が番号の重なりで全部落ちる。"""
    port = project(tmp_path)
    write(tmp_path, TEST, STEPS.replace('    assert box["reply"].status', '    import time; time.sleep(60)\n    assert box["reply"].status'))
    p = subprocess.Popen([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", TEST], cwd=tmp_path, env=env(), stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    end = time.monotonic() + 30
    while not used(port) and time.monotonic() < end:
        time.sleep(0.1)
    assert used(port)
    p.send_signal(signal.SIGKILL)
    p.wait()
    assert gone(port)


SLOW_END = f"""#!/bin/sh
setsid '{sys.executable}' apps/NAME/app.py & app=$!
trap 'sleep 7; kill $app; exit 0' TERM
wait
"""


def test_片付けに時間のかかる入口を_途中で止め切らず_部品の数だけ長く待たない(tmp_path):
    """入れ物（コンテナ）を前に出たまま動かす入口は、片付けに 10 秒ほどかかることがある。途中で止め切ると、中のアプリが残る。"""
    ports = two(tmp_path, **{n: SLOW_END.replace("NAME", n) for n in ("api", "web")})
    a = outside().Apps(tmp_path)
    with a.scenario():
        pass
    began = time.monotonic()
    a.stop()
    assert time.monotonic() - began < 12 and all(gone(p, 0) for p in ports.values())


def test_up_でも_片付けに時間のかかる入口を待つ(tmp_path):
    port = project(tmp_path, start=SLOW_END.replace("NAME", "api"))
    with watched(tmp_path) as pid:
        os.kill(pid, signal.SIGKILL)                     # 見張りが先に止め切られ、部品が片付けの途中の形
        p = cli(tmp_path, "down")
        assert p.returncode == 0 and gone(port, 0), p.stdout + p.stderr


def test_止める合図を無視する部品も_止め切る(apps, monkeypatch):
    monkeypatch.setattr(outside(), "GRACE", 2)
    a, port = apps(start=f"#!/bin/sh\ntrap '' TERM\n'{sys.executable}' apps/api/app.py\n")
    with a.scenario():
        assert a.http("GET", "/health").status == 200
    a.stop()
    assert gone(port, 0)


def test_途中で落ちた部品は_そのシナリオを落とし_次の前に起こし直す(apps):
    a, port = apps()
    with pytest.raises(outside().StackError, match="終了コード 3"), a.scenario():
        assert a.http("GET", "/die").text == "bye"
        assert gone(port)
        time.sleep(2)                    # 見張りが落ちたことに気づくまで
    with a.scenario():
        assert a.http("GET", "/health").status == 200


def test_シナリオの合間に落ちた部品も_黙って起こし直さない(apps):
    a, port = apps()
    with a.scenario():
        pass
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/die") as r:       # シナリオの後で落ちる
        assert r.read() == b"bye"
    a.residents[0].proc.wait(15)
    with pytest.raises(outside().StackError, match="前のシナリオの後"), a.scenario():
        pass


def test_最後のシナリオの要求の後に落ちた部品も_見逃さない(tmp_path):
    project(tmp_path)
    write(tmp_path, TEST, "def test_a(outside):\n    assert outside.http('GET', '/die').text == 'bye'\n")
    assert contract(tmp_path) != []
    p = pytest_in(tmp_path)
    assert "1 error" in p.stdout and "終了コード 3" in p.stdout, p.stdout


@pytest.mark.parametrize("late", [0.02, 0.2])
def test_最後のシナリオの後_少し遅れて落ちた部品も_見逃さない(tmp_path, late):
    """返事の後、落ち終わるまでに間がある部品。その間は生きているかの問いに応えるので、シナリオの終わりの 1 回だけでは見逃す。"""
    project(tmp_path)
    app_file = tmp_path / "apps/api/app.py"
    text = app_file.read_text(encoding="utf-8")
    assert text.count("os._exit(3)") == 1
    app_file.write_text(text.replace("os._exit(3)", f"__import__('threading').Timer({late}, os._exit, [3]).start(); return"), encoding="utf-8")
    write(tmp_path, TEST, "def test_a(outside):\n    assert outside.http('GET', '/die').text == 'bye'\n")
    p = pytest_in(tmp_path)
    assert "1 error" in p.stdout and "終了コード 3" in p.stdout, p.stdout
    assert contract(tmp_path) != []


def test_終わりまで動いていた部品は_落ちたと言わずに止める(tmp_path):
    port = project(tmp_path)
    write(tmp_path, TEST, "def test_a(outside):\n    assert outside.http('GET', '/health').text == 'ok'\n")
    p = pytest_in(tmp_path)
    assert p.returncode == 0 and "1 passed" in p.stdout, p.stdout
    assert gone(port)


def test_部品に渡す環境変数は_動くのに要る物と定義に書いた物だけ(tmp_path, monkeypatch):
    """実装から結果の置き場所や、試験の中かどうかが見えると、試験のときだけ違う動きができる。手元の接続の値と鍵も渡さない。"""
    hidden = ("RED_CHECK_REPORT", "CONTRACT_REPORT", "CI_SKIP_E2E", "GITHUB_TOKEN", "GITHUB_ENV", "GH_TOKEN", "ACTIONS_RUNTIME_TOKEN", "DATABASE_URL", "PYTHONPATH", "OTHER_MODE")
    for k in (*hidden, "APP_MODE"):
        monkeypatch.setenv(k, "x")
    port = project(tmp_path)
    part = component(port) | {"env": {"pass": ["APP_MODE"]}}
    del part["absent"]["env"]
    define(tmp_path, [part])
    a = outside().Apps(tmp_path)
    with a.scenario():
        seen = a.http("GET", "/env").json()
    a.stop()
    assert not [k for k in seen if k.startswith("PYTEST_") or k in hidden]
    assert seen["APP_MODE"] == "x" and seen["PATH"] == os.environ["PATH"]


@pytest.mark.parametrize("name", ["build", "start"])
def test_入口が落ちたら_渡さなかった環境変数の名前を言い_値は出さない(tmp_path, monkeypatch, name):
    monkeypatch.setenv("TOOL_MODE", "himitsu")
    project(tmp_path, **{name: "#!/bin/sh\n[ -n \"$TOOL_MODE\" ] || exit 3\n"})
    with pytest.raises(outside().StackError, match="(?s)終了コード 3.*env.pass.*TOOL_MODE") as e, outside().Apps(tmp_path).scenario():
        pass
    assert "himitsu" not in str(e.value)


# ---------------------------------------------------------------- 叩く
def test_http_は_転送を追わず_プロキシを通らず_日本語の道筋と_4xx_を返り値で受ける(apps, monkeypatch):
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    a, port = apps()
    with a.scenario():
        r = a.http("GET", "/old")
        assert (r.status, r.headers["Location"]) == (302, "/health")
        assert a.http("GET", "/echo?q=受注 1").text == "/echo?q=%E5%8F%97%E6%B3%A8%201"
        r = a.http("GET", "/none")
        assert r.status == 404
        with pytest.raises(AssertionError, match="404 page not found"):
            r.json()
        with pytest.raises(outside().StackError, match="/"):
            a.http("GET", "orders")
        assert a.url() == a.url("api") == f"http://127.0.0.1:{port}"


def test_未実装の印は_応答の番号によらず_未実装として上がる(apps):
    a, _ = apps(state="骨組み")
    with a.scenario(), pytest.raises(outside().Unimplemented, match="GN_NOT_IMPLEMENTED") as e:
        a.http("POST", "/orders", json={})
    assert isinstance(e.value, AssertionError) and not isinstance(e.value, outside().StackError)


@pytest.mark.parametrize("code", [404, 405])
def test_見つからない頁の印は_未実装と読まない(apps, code):
    """骨組みが全部の道筋に印を返すと、手順の道筋の打ち間違いが未実装に見える。404 と 405 の印は数えない。"""
    a, _ = apps()
    with a.scenario():
        assert a.http("GET", f"/marked{code}").status == code


def test_未実装の知らせを手順が飲み込んだら_通さない(tmp_path):
    project(tmp_path, "骨組み")
    write(tmp_path, TEST, "import pytest\ndef test_a(outside):\n    with pytest.raises(AssertionError):\n        outside.http('POST', '/orders', json={})\n")
    got = red(tmp_path)
    assert not got["ok"] and got["counts"]["テストの誤り"] == 1 and "飲み込" in got["rows"][0]["reason"], got


def test_文字の形の違う応答も読め_終わらない応答と大きすぎる応答と切れた応答は_部品と道筋を言って止まる(apps, monkeypatch):
    monkeypatch.setattr(outside(), "BODY", 5 << 20)
    a, _ = apps()
    with a.scenario():
        r = a.http("GET", "/sjis")
        assert r.body.decode("cp932") == "受注" and r.text
        for path, why in (("/huge", "5 MB"), ("/drip", "1 秒"), ("/cut", "IncompleteRead")):
            t = time.monotonic()
            with pytest.raises(outside().StackError, match=f"api.*{path}.*{why}"):
                a.http("GET", path, timeout=1 if path == "/drip" else 30)
            assert time.monotonic() - t < 15


def batch(root: pathlib.Path, text: str) -> None:
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    script(root, "script/gn/daily/start", "#!/bin/sh\n" + text)
    write(root, "apps/daily/a.txt", "")
    define(root, [component(None, "daily")])


def test_終わる部品は_引数を渡して走らせ_終了コードと出力を返す(tmp_path):
    batch(tmp_path, 'echo "$1:$2"\necho 警告 >&2\nexit "$2"\n')
    a = outside().Apps(tmp_path)
    with a.scenario():
        r = a.run("daily", "締め 1", 0)
        assert (r.code, r.out, r.err, r.ok) == (0, "締め 1:0\n", "警告\n", True)
        r = a.run("daily", "締め", 5)
        assert (r.code, r.ok) == (5, False)
        with pytest.raises(outside().StackError, match="daily"):
            a.http("GET", "/")           # 常駐する部品が無い
        with pytest.raises(outside().StackError, match="dayly.*daily"):
            a.run("dayly")
    a.stop()


def test_終わる部品も_印を見て_終わらなければ上限で止める(tmp_path):
    batch(tmp_path, 'case "$1" in a) echo GN_NOT_IMPLEMENTED >&2; exit 1;; *) sleep 60;; esac\n')
    a = outside().Apps(tmp_path)
    a.parts["daily"].data["timeout"] = 1
    with a.scenario():
        with pytest.raises(outside().Unimplemented):
            a.run("daily", "a")
        t = time.monotonic()
        with pytest.raises(outside().StackError, match="1 秒"):
            a.run("daily", "b")
        assert time.monotonic() - t < 20
    a.stop()


def test_終わる部品が裏に残した子は_終わった時に止める(tmp_path):
    batch(tmp_path, "(sleep 2; echo late > late.txt) &\nexit 0\n")
    a = outside().Apps(tmp_path)
    with a.scenario():
        assert a.run("daily").ok
    a.stop()
    time.sleep(3)
    assert not (tmp_path / "late.txt").exists()


@pytest.mark.parametrize("line, stops", [("from api.core import credit", True), ("import api.core", True), ("from api import core", True),
                                         ("import json, calendar", False), ("from steps_helper import x", False),
                                         ("import importlib; importlib.import_module('api.core')", True), ("from steps_helper import reach; reach()", True)])
def test_外から叩く手順が_部品の中を読んだら止まる(tmp_path, line, stops):
    project(tmp_path)
    write(tmp_path, "apps/api/core.py", "credit = 1\n")
    write(tmp_path, "tests/steps/credit/steps_helper.py", "x = 1\ndef reach():\n    import api.core\n")
    write(tmp_path, "pyproject.toml", '[tool.pytest.ini_options]\nbdd_features_base_dir = "specs/features"\npythonpath = ["apps"]\n')
    write(tmp_path, TEST, STEPS.replace("def _(box, outside, amount):\n", f"def _(box, outside, amount):\n    {line}\n"))
    p = pytest_in(tmp_path)
    assert ("2 passed" not in p.stdout.replace("2 passed, 1 error", "") and "apps/api/core.py" in p.stdout) if stops else "2 passed" in p.stdout, p.stdout


INNER_PATHS = {          # 置き方 → (足すファイル, 手順の先頭に足す文)
    "手伝いの先頭": ({"tests/steps/credit/steps_helper.py": "import api.core\nx = api.core.credit\n"}, "from steps_helper import x\n"),
    "手伝いの手伝い": ({"tests/steps/credit/steps_helper.py": "from deeper import x\n", "tests/steps/credit/deeper.py": "from api.core import credit as x\n"},
                "from steps_helper import x\n"),
    "conftest": ({"tests/steps/credit/conftest.py": "import api.core\n"}, ""),
    "部品の並び": ({"tests/steps/credit/steps_common.py": "import api.core\n"}, 'pytest_plugins = ["steps_common"]\n'),
    "文字で渡す": ({}, "import importlib\nimportlib.import_module('api.core')\n"),
}


@pytest.mark.parametrize("way", INNER_PATHS)
def test_集める時に読まれる部品の中も見つける(tmp_path, way):
    project(tmp_path)
    write(tmp_path, "apps/api/core.py", "credit = 1\n")
    write(tmp_path, "pyproject.toml", '[tool.pytest.ini_options]\nbdd_features_base_dir = "specs/features"\npythonpath = ["apps"]\n')
    files, head = INNER_PATHS[way]
    for rel, text in files.items():
        write(tmp_path, rel, text)
    write(tmp_path, TEST, head + STEPS)
    p = pytest_in(tmp_path)
    assert "passed" not in p.stdout and "apps/api/core.py" in p.stdout, p.stdout


def test_外から叩かない試験が部品の中を読んでいても_外から叩く手順は止めない(tmp_path):
    """自分の定義を持つ Python の部品では、単体の試験が中を読む。同じ回に走っても、手順のせいにしない。"""
    project(tmp_path)
    write(tmp_path, "apps/api/core.py", "credit = 1\n")
    write(tmp_path, "pyproject.toml", '[tool.pytest.ini_options]\nbdd_features_base_dir = "specs/features"\npythonpath = ["apps"]\n')
    write(tmp_path, "tests/unit/test_core.py", "from api.core import credit\ndef test_core(): assert credit == 1\n")
    assert "3 passed" in pytest_in(tmp_path, "tests/unit", TEST).stdout


def test_Git_が見ない場所の部品は_部品の中と読まない(tmp_path):
    port = project(tmp_path)
    write(tmp_path, ".gitignore", ".venv/\n")
    write(tmp_path, ".venv/lib/lazy_dep.py", "v = 1\n")
    write(tmp_path, "pyproject.toml", '[tool.pytest.ini_options]\nbdd_features_base_dir = "specs/features"\npythonpath = [".venv/lib"]\n')
    define(tmp_path, [component(port) | {"roots": ["."], "files": {"source": ["**/*.py"]}}])
    write(tmp_path, TEST, STEPS.replace("def _(box, outside, amount):\n", "def _(box, outside, amount):\n    import lazy_dep\n"))
    p = pytest_in(tmp_path)
    assert "2 passed" in p.stdout, p.stdout


# ---------------------------------------------------------------- 今の案件
def test_頼まない試験では_外から叩く部品を読み込まない(tmp_path):
    write(tmp_path, "tests/conftest.py", (ROOT / "tests/conftest.py").read_text(encoding="utf-8"))
    write(tmp_path, "tests/unit/test_a.py", "import sys\ndef test_a(): assert 'stacks.outside' not in sys.modules\n")
    p = pytest_in(tmp_path, "tests/unit")
    assert "1 passed" in p.stdout, p.stdout


def test_定義の無い案件で頼むと_何を書くかを言って止まる(tmp_path):
    write(tmp_path, "tests/conftest.py", (ROOT / "tests/conftest.py").read_text(encoding="utf-8"))
    write(tmp_path, "tests/steps/test_a.py", "def test_a(outside): pass\n")
    p = pytest_in(tmp_path, "tests/steps")
    assert "1 error" in p.stdout and "entry.start" in p.stdout and DEF in p.stdout, p.stdout


# ---------------------------------------------------------------- 画面の試験の起動と見本データ
def up_command(root: pathlib.Path, *args) -> list[str]:
    return [sys.executable, str(tools() / "stacks/outside.py"), "--root", str(root), *args]


def up_env(root: pathlib.Path, **more) -> dict:
    """DB の道具だけを代わりにする。命令が起こす見張りのプロセスにも効くように、起きる時に読まれるファイルで差し替える。"""
    write(root, "fakes/up/sitecustomize.py", FAKE_DB)
    return env(**{"PYTHONPATH": str(root / "fakes/up"), **more})


def cli(root: pathlib.Path, *args, **more) -> subprocess.CompletedProcess:
    return subprocess.run(up_command(root, *args), capture_output=True, text=True, env=up_env(root, **more), timeout=120)


def test_up_は_起きた後に見本データを入れ_起こしたまま終わり_down_が止める(tmp_path):
    seed = f"#!/bin/sh\n'{sys.executable}' -c \"import urllib.request as u; print(u.urlopen('http://127.0.0.1:%s/health').status)\" > seeded\n"
    port = with_db(tmp_path, seed="#!/bin/sh\n")
    script(tmp_path, "script/gn/api/seed", seed % port)
    try:
        p = cli(tmp_path, "up")
        assert p.returncode == 0, p.stdout + p.stderr
        assert (tmp_path / "seeded").read_text().strip() == "200" and used(port)
        assert (tmp_path / "out/nightly/app/api.log").is_file()
        again = cli(tmp_path, "up")
        assert again.returncode == 1 and "down" in again.stderr and used(port)
        assert cli(tmp_path, "url", "api").stdout.strip() == f"http://127.0.0.1:{port}"
    finally:
        down = cli(tmp_path, "down")
    assert down.returncode == 0 and gone(port, 0)
    assert cli(tmp_path, "down").returncode == 0          # 起きていないときに打っても、何も止めない


@pytest.mark.parametrize("marked", [False, True], ids=["人がいる", "人がいない"])
def test_承認していない入口は_人がいる時だけ_up_で起きて動き続ける(tmp_path, marked):
    """up が終わると、見張りは切り離された処理になり、承認していない入口を新しく起こせない。起きた部品はそのまま動き、down で止まる。
    案件は、自分の道具と main の記録を持つ、本物と同じ形にする。"""
    port = with_db(tmp_path, build="#!/bin/sh\n", seed="#!/bin/sh\n: > seeded\n")
    for d in ("tools", ".claude/hooks"):
        shutil.copytree(ROOT / d, tmp_path / d, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    git = ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    for args in (["add", "-A"], ["commit", "-q", "-m", "x"], ["update-ref", "refs/remotes/origin/main", "HEAD"]):
        subprocess.run([*git, *args], check=True)
    script(tmp_path, "script/gn/api/build", "#!/bin/sh\n: > built\n")      # main に入っていない入口

    def go(name: str) -> subprocess.CompletedProcess:
        command = [sys.executable, str(tmp_path / "tools/stacks/outside.py"), name]
        return subprocess.run(command, capture_output=True, text=True, env=up_env(tmp_path, GROWTHNOW_LOOP="1" if marked else "0"), timeout=120)
    p = go("up")
    if marked:
        assert p.returncode == 1 and "人の承認の前" in p.stderr and "無人の作業" in p.stderr, p.stdout + p.stderr
        assert not (tmp_path / "built").exists() and not used(port)
        return
    try:
        assert p.returncode == 0 and (tmp_path / "built").exists() and (tmp_path / "seeded").exists(), p.stdout + p.stderr
        time.sleep(2)
        assert used(port)
    finally:
        q = go("down")
    assert q.returncode == 0 and gone(port, 0), q.stdout + q.stderr


def test_起こし直しても_見本データの件数は増えない(tmp_path):
    with_db(tmp_path, db_reset="#!/bin/sh\n: > rows\n", seed="#!/bin/sh\necho 得意先 >> rows\n")
    for _ in range(2):
        try:
            assert cli(tmp_path, "up").returncode == 0
            assert (tmp_path / "rows").read_text().split() == ["得意先"]
        finally:
            cli(tmp_path, "down")


@pytest.mark.parametrize("seconds", ["0.3", "2"])
def test_裏へ回って先に終わる入口を_up_でも残さない(tmp_path, seconds):
    port = project(tmp_path, start=f"#!/bin/sh\n'{sys.executable}' apps/api/app.py &\nsleep {seconds}\nexit 0\n")
    cli(tmp_path, "up")                                  # 終わりの値は、入口が終わるのが見ている間かどうかで変わる（次の試験で見る）
    assert gone(port)                                    # 残った子は、見張りが止める
    assert cli(tmp_path, "down").returncode == 0


def test_up_が見ている間に入口が終われば_起こしたと言わない(tmp_path):
    port = with_db(tmp_path, seed="#!/bin/sh\nsleep 3\n", start=f"#!/bin/sh\n'{sys.executable}' apps/api/app.py &\nsleep 1.5\nexit 0\n")
    p = cli(tmp_path, "up")
    assert p.returncode == 1 and "終了コード 0" in p.stderr and "前に出たまま" in p.stderr and "起こした" not in p.stdout, p.stdout + p.stderr
    assert gone(port)


def test_down_は_番号が空かなければ_止めたと言わず記録を残す(tmp_path):
    port = project(tmp_path, start=f"#!/bin/sh\nsetsid '{sys.executable}' apps/api/app.py &\nwait\n")
    record = tmp_path / "out/nightly/app/up.json"
    try:
        assert cli(tmp_path, "up").returncode == 0
        for _ in range(2):
            p = cli(tmp_path, "down")
            assert p.returncode == 1 and str(port) in p.stderr and "ss -ltnp" in p.stderr and record.is_file(), p.stdout + p.stderr
        assert cli(tmp_path, "up").returncode == 1 and record.is_file()      # 断られた up は、残っている物の記録を消さない
    finally:
        sweep(tmp_path)
    assert gone(port) and cli(tmp_path, "down").returncode == 0 and not record.exists()


def test_down_は_番号の使い回された別のプロセスを止めない(tmp_path):
    port = project(tmp_path)
    assert cli(tmp_path, "up").returncode == 0
    (record,) = (tmp_path / "out/nightly/app").glob("*.json")
    kept, other = json.loads(record.read_text()), subprocess.Popen(["sleep", "60"], start_new_session=True)
    try:
        assert cli(tmp_path, "down").returncode == 0 and gone(port)
        for row in kept["running"]:
            row["pid"] = other.pid                       # 記録の後に、同じ番号を別のプロセスが取った形
        record.write_text(json.dumps(kept))
        assert cli(tmp_path, "down").returncode == 0
        assert other.poll() is None
    finally:
        other.kill()
        other.wait()


def test_up_が途中で止め切られても_down_が起こした物を止める(tmp_path):
    port = with_db(tmp_path, seed="#!/bin/sh\n: > seeding\nsleep 5\n")
    p = subprocess.Popen(up_command(tmp_path, "up"), env=up_env(tmp_path), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.monotonic() + 30
    while not (tmp_path / "seeding").exists() and time.monotonic() < end:
        time.sleep(0.1)
    p.send_signal(signal.SIGKILL)
    p.wait()
    assert used(port)
    assert cli(tmp_path, "down").returncode == 0 and gone(port)


def test_up_を途中でやめれば_起こした物を止める(tmp_path):
    port = with_db(tmp_path, seed="#!/bin/sh\n: > seeding\nsleep 30\n")
    p = subprocess.Popen(up_command(tmp_path, "up"), env=up_env(tmp_path), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.monotonic() + 30
    while not (tmp_path / "seeding").exists() and time.monotonic() < end:
        time.sleep(0.1)
    p.send_signal(signal.SIGINT)
    assert p.wait(30) != 0 and gone(port, 0)
    assert "Traceback" not in (tmp_path / "out/nightly/app/up.log").read_text()


def test_up_の見張りが止め切られても_部品は残らず_down_で片付く(tmp_path):
    port = project(tmp_path)
    record = tmp_path / "out/nightly/app/up.json"
    assert cli(tmp_path, "up").returncode == 0
    os.kill(json.loads(record.read_text())["running"][0]["pid"], signal.SIGKILL)
    p = cli(tmp_path, "down")
    assert p.returncode == 0 and not record.exists() and gone(port, 0), p.stdout + p.stderr


@contextlib.contextmanager
def watched(root: pathlib.Path):
    """up を打ち、試験が落ちても見張りを残さない。見張りが終われば、部品も止まる。"""
    assert cli(root, "up").returncode == 0
    pid = json.loads((root / "out/nightly/app/up.json").read_text())["running"][0]["pid"]
    try:
        yield pid
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGTERM)


@pytest.mark.parametrize("how", ["記録を消す", "案件を動かす"])
def test_up_の記録が消えたら_見張りが部品を止めて終わる(tmp_path, how):
    """掃除（git clean など）や作業場所の引っ越しで記録が消えると、down では止められない。"""
    root = tmp_path / "case"
    port = project(root)
    with watched(root):
        if how == "案件を動かす":
            root.rename(tmp_path / "moved")
        else:
            shutil.rmtree(root / "out")
        assert gone(port)
    if how == "記録を消す":
        p = cli(root, "down")
        assert p.returncode == 0 and "記録が無い" in p.stdout, p.stdout + p.stderr
        assert cli(root, "up").returncode == 0 and cli(root, "down").returncode == 0


def test_記録の無い_down_は_見張りが終わるのを待ち_試験が使っている間は_0_で終わらない(tmp_path):
    port = project(tmp_path)
    with watched(tmp_path):
        shutil.rmtree(tmp_path / "out")
        p = cli(tmp_path, "down")
        assert p.returncode == 0 and "記録が無い" in p.stdout and gone(port, 0), p.stdout + p.stderr
    a = outside().Apps(tmp_path)
    with a.scenario():
        p = cli(tmp_path, "down")
        assert p.returncode == 1 and "記録が無い" in p.stderr and str(os.getpid()) in p.stderr and used(port), p.stdout + p.stderr
    a.stop()


def test_down_は_見張りが先に終わっていれば_番号を使う相手を自分の物と言わない(tmp_path):
    port = project(tmp_path)
    record = tmp_path / "out/nightly/app/up.json"
    assert cli(tmp_path, "up").returncode == 0
    os.kill(json.loads(record.read_text())["running"][0]["pid"], signal.SIGKILL)
    assert gone(port)
    with socket.socket() as other:
        other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        other.bind(("127.0.0.1", port))
        other.listen()
        p = cli(tmp_path, "down")
        assert p.returncode == 1 and "起こした物かは分からない" in p.stderr and "残っている" not in p.stderr and str(port) in p.stderr, p.stdout + p.stderr
        kept = json.loads(record.read_text())
        for row in kept["running"]:
            row["born"] = "前の回:1"                                         # 機械を入れ直した後なら、起こした物は残っていない
        record.write_text(json.dumps(kept))
        p = cli(tmp_path, "down")
        assert p.returncode == 0 and not record.exists(), p.stdout + p.stderr


def test_同時に打った_up_は_負けた方も理由を言う(tmp_path):
    project(tmp_path, build="#!/bin/sh\nsleep 1\n")
    try:
        two = [subprocess.Popen(up_command(tmp_path, "up"), env=up_env(tmp_path), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
        ends = sorted((p.communicate(timeout=60), p.returncode) for p in two)
        assert sorted(c for _, c in ends) == [0, 1] and all("起こした" in out if c == 0 else "ほかの実行" in err for (out, err), c in ends), ends
    finally:
        cli(tmp_path, "down")


def test_見本データの入口が無ければ知らせ_落ちれば_起こした物を止めて落ちる(tmp_path):
    port = project(tmp_path)
    p = cli(tmp_path, "up")
    assert p.returncode == 0 and "entry.seed" in p.stdout, p.stdout + p.stderr
    cli(tmp_path, "down")
    part = component(port, db=True, seed="")
    script(tmp_path, "script/gn/api/seed", "#!/bin/sh\necho 得意先が無い\nexit 1\n")
    define(tmp_path, [part])
    p = cli(tmp_path, "up")
    assert p.returncode == 1 and "seed" in p.stderr and "得意先が無い" in p.stderr and gone(port)


def test_up_は_起こさない部品の名前と理由を出す(tmp_path):
    port = project(tmp_path)
    define(tmp_path, [component(port), {"id": "web", "bundle": "react-web"}])
    try:
        p = cli(tmp_path, "up")
        assert p.returncode == 0 and "web" in p.stdout and "compose.yaml が起こす" in p.stdout, p.stdout + p.stderr
    finally:
        cli(tmp_path, "down")


def e2e_up(root: pathlib.Path, *args) -> subprocess.CompletedProcess:
    """案件に写した形で打つ。uv は、渡された道具をこの試験の Python で走らせる物に替える。"""
    shutil.copytree(ROOT / "tools", root / "tools", dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    script(root, "bin/uv", f"#!/bin/sh\nshift 2\nexec '{sys.executable}' \"$@\"\n")
    return subprocess.run(["bash", str(root / "tools/stacks/e2e-up.sh"), *args], capture_output=True, text=True, cwd="/", timeout=120,
                          env=env(PATH=f"{root / 'bin'}{os.pathsep}{os.environ['PATH']}"))


@pytest.mark.parametrize("both", [False, True], ids=["台本だけ", "定義もある"])
def test_画面の試験の起動は_案件の台本があれば今までどおりそれを打つ(tmp_path, both):
    port = project(tmp_path) if both else free_port()
    write(tmp_path, "docker/e2e-up.sh", "pwd > ran\nexit 7\n")
    assert e2e_up(tmp_path, "--check").returncode == 0 and not (tmp_path / "ran").exists()
    assert e2e_up(tmp_path).returncode == 7 and (tmp_path / "ran").read_text().strip() == str(tmp_path) and not used(port)       # 2 重に起こさない


def test_画面の試験の起動は_定義から起こし_どちらも無ければ何を置くかを言って落ちる(tmp_path):
    for args in ((), ("--check",)):
        p = e2e_up(tmp_path, *args)
        assert p.returncode == 1 and "docker/e2e-up.sh" in p.stderr and "entry.start" in p.stderr, p.stdout + p.stderr
    port = project(tmp_path)
    try:
        assert e2e_up(tmp_path, "--check").returncode == 0 and not used(port)
        p = e2e_up(tmp_path)
        assert p.returncode == 0 and used(port), p.stdout + p.stderr
    finally:
        cli(tmp_path, "down")
    assert gone(port)
