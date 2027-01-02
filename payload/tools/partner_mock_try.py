#!/usr/bin/env python3
"""partner_mock_try — 外部結合の相手の模擬（tools/partner_mock.py）を Docker で本当に起こし、原本のとおりに動くかを 1 回ずつ確かめて、必ず止める。

  uv run python tools/partner_mock_try.py        # 案件の外部 IF の原本から。終わりの値: 0 全部合った / 1 違った所がある / 2 始められない

案件のファイルには触らない: 一時フォルダに模擬を 2 組作り直し、別の名前・空いている口で同時に起こす（ふだん起こしている組は止めない）。
見る物:
  SFTP       送る IF の置き場に置けて、手元に同じ中身で届く。受ける IF の見本を全部取れて、取り込んだ後に消せる
  API        正常・形の誤り・外字・件数・切断・時間切れ。パスの {…} は区切り 1 つ分の何の値でも当たり、違う形と ? の後の足りない要求には当たらない
  再送       決めた回数だけ失敗した後に成功し、記録を戻すと、また最初から失敗する
  遅延と切断 Toxiproxy の口に足すと遅れる・切れる。外すと戻る
  2 組       置いた物・再送の進み・切断が、もう 1 組に移らない。片方を止めても、もう片方は動く。つながるのは 127.0.0.1 だけ
相手から呼ばれる API は、要求の見本を置くだけで起こす物が無いので、ここでは見ない。
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import pathlib
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import partner_mock as PM  # noqa: E402

READY = 90        # 起きるまで待つ秒
STOP = 120        # 1 組を止めるのを待つ秒
SLOW_MS = 1500    # 足す遅延
SHORT = 3.0       # 時間切れの見本を待つ秒（見本の 60 秒より短い）
HOLE = re.compile(r"\{[^}]+\}")


@dataclasses.dataclass
class Group:
    root: pathlib.Path
    env: dict[str, str]
    plans: list[dict]

    @property
    def name(self) -> str:
        return self.env["COMPOSE_PROJECT_NAME"]

    def port(self, var: str) -> int:
        return int(self.env[var])

    def compose(self, *args: str, timeout: int = 300) -> subprocess.CompletedProcess:
        return subprocess.run(["docker", "compose", "-f", str(self.root / PM.COMPOSE), *args], env=os.environ | self.env,
                              capture_output=True, text=True, timeout=timeout, start_new_session=True)      # Ctrl+C で、止める命令まで止めない


def free_ports(n: int) -> list[int]:
    held = [socket.socket() for _ in range(n)]
    try:
        for s in held:
            s.bind(("127.0.0.1", 0))
        return [s.getsockname()[1] for s in held]
    finally:
        for s in held:
            s.close()


def groups(root: pathlib.Path, work: pathlib.Path) -> list[Group]:
    """原本から同じ模擬を 2 組、work の下に作る。名前と口は重ねない。"""
    import spec_check as SC
    repo = SC.Repo(root, SC.Report())
    items = PM._rows_of(repo)
    vars_ = ["MOCK_PORT_API", "MOCK_PORT_SFTP", "MOCK_PORT_PROXY", *(PM.port_var(p["id"]) for p in PM.plan(items) if p["mock"] != "caller")]
    ports, out = free_ports(2 * len(vars_)), []
    for i, tag in enumerate(("a", "b")):
        d = work / tag
        plans = PM.write(d / PM.OUT, items, d / PM.COMPOSE, repo.project)
        env = {"COMPOSE_PROJECT_NAME": f"{PM.project_name(repo.project)}-try-{os.getpid()}-{tag}", "MOCK_UID": str(os.getuid()), "MOCK_GID": str(os.getgid())}
        out.append(Group(d, env | {v: str(ports[i * len(vars_) + k]) for k, v in enumerate(vars_)}, plans))
    return out


# ---------------------------------------------------------------- 要求の作り方
def _url(req: dict, value: str, query: bool) -> str:
    path = HOLE.sub(value, req.get("urlPath") or req["urlPathTemplate"])
    q = {k: v.get("equalTo", "v1") for k, v in (req.get("queryParameters") or {}).items()}
    return path + ("?" + urllib.parse.urlencode(q) if q and query else "")


def hit(req: dict, value: str = "v1") -> str:
    """対応（WireMock の request）に当たる要求のパス。"""
    return _url(req, value, True)


def misses(req: dict) -> list[str]:
    """当たらないはずの要求: ? の後が足りない・{…} に区切りが 2 つ入る・（どちらも無いパスは）後ろに余分がある。"""
    out = [_url(req, "v1", False)] if req.get("queryParameters") else []
    if "urlPathTemplate" in req:
        out.append(_url(req, "v1/w", True))
    return out or [_url(req, "", True).rstrip("/") + "/x-other"]


def matches(req: dict, url: str) -> bool:
    path, _, query = url.partition("?")
    rx = "".join("[^/]+" if HOLE.fullmatch(x) else re.escape(x) for x in re.split(r"(\{[^}]+\})", req.get("urlPath") or req["urlPathTemplate"]))
    got = dict(urllib.parse.parse_qsl(query))
    return bool(re.fullmatch(rx, path)) and all(k in got and got[k] == v.get("equalTo", got[k]) for k, v in (req.get("queryParameters") or {}).items())


def http(port: int, path: str, method: str = "GET", body: dict | None = None, case: str = "", timeout: float = 20) -> tuple[str, bytes]:
    """(応答の番号か、切断・時間切れ, 本文)。"""
    data = json.dumps(body).encode() if body is not None else (b"" if method in ("POST", "PUT", "PATCH") else None)
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method, headers={"X-Mock-Case": case} if case else {})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout) as r:
            return str(r.status), r.read()
    except urllib.error.HTTPError as e:
        return str(e.code), e.read()
    except OSError as e:
        why = getattr(e, "reason", e)
        return ("時間切れ" if isinstance(why, TimeoutError) else "切断"), str(why).encode()


def banner(port: int, timeout: float = 10) -> str:
    """SFTP の口の最初の 1 行。つながらなければ空。"""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as s:
            s.settimeout(timeout)
            return s.recv(64).decode("ascii", "replace").strip()
    except OSError:
        return ""


# ---------------------------------------------------------------- 確かめ
class Try:
    def __init__(self, work: pathlib.Path) -> None:
        self.work, self.bad, self.n = work, 0, 0
        self.ask = work / "askpass.sh"      # 合言葉は模擬の決まった値。画面から聞かれずに渡す
        self.ask.write_text(f"#!/bin/sh\necho {PM.SFTP_USER}\n", encoding="utf-8")
        self.ask.chmod(0o700)

    def see(self, what: str, ok: bool, got: object = "") -> None:
        self.n += 1
        self.bad += not ok
        print(f"{'合った  ' if ok else '違った  '}{what}" + ("" if ok else f" → {got}"), flush=True)

    def sftp(self, port: int, *lines: str) -> tuple[bool, str]:
        batch = self.work / "batch.txt"
        batch.write_text("\n".join(lines) + "\n", encoding="utf-8")
        opts = ["BatchMode=no", "StrictHostKeyChecking=no", "UserKnownHostsFile=/dev/null", "ConnectTimeout=10", "PubkeyAuthentication=no", "NumberOfPasswordPrompts=1"]
        try:
            p = subprocess.run(["sftp", "-F", "/dev/null", *(x for o in opts for x in ("-o", o)), "-b", str(batch), "-P", str(port), f"{PM.SFTP_USER}@127.0.0.1"],
                               env=os.environ | {"SSH_ASKPASS": str(self.ask), "SSH_ASKPASS_REQUIRE": "force", "DISPLAY": ":0"},
                               capture_output=True, text=True, timeout=40, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return False, "40 秒で終わらない"
        return p.returncode == 0, (p.stdout + p.stderr)[-400:]

    def ready(self, g: Group) -> bool:
        end = time.monotonic() + READY
        while time.monotonic() < end:
            if http(g.port("MOCK_PORT_API"), "/__admin/mappings", timeout=3)[0] == "200" and banner(g.port("MOCK_PORT_SFTP"), 3).startswith("SSH-") \
                    and http(g.port("MOCK_PORT_PROXY"), "/version", timeout=3)[0] == "200":
                return True
            time.sleep(1)
        return False

    def bound(self, g: Group) -> None:
        ids = g.compose("ps", "-q").stdout.split()
        p = subprocess.run(["docker", "inspect", "--format", "{{json .NetworkSettings.Ports}}", *ids], capture_output=True, text=True, timeout=60)
        hosts = {b["HostIp"] for ln in p.stdout.splitlines() for bs in (json.loads(ln) or {}).values() for b in bs or []}
        self.see(f"{g.name}: 3 つとも起き、つながるのは 127.0.0.1 だけ", len(ids) == 3 and hosts == {"127.0.0.1"}, (len(ids), hosts))

    def defaults(self, g: Group, project: str) -> None:
        """環境変数を渡さないときの、組の名前と口（案件がふだん起こすときの形）。起こさずに compose に読ませる。"""
        env = {k: v for k, v in os.environ.items() if not k.startswith(("MOCK_", "COMPOSE_"))}
        p = subprocess.run(["docker", "compose", "-f", str(g.root / PM.COMPOSE), "config", "--format", "json"], env=env, capture_output=True, text=True, timeout=60)
        doc = json.loads(p.stdout) if p.returncode == 0 else {}
        got = [(x.get("host_ip"), str(x.get("published"))) for s in doc.get("services", {}).values() for x in s.get("ports", [])]
        want = {"8080", "2222", "8474", *(str(x["port"]) for x in g.plans if x["mock"] != "caller")}
        self.see(f"環境変数が無ければ、組の名前は {project}、口は {'・'.join(sorted(want))}",
                 doc.get("name") == project and {h for h, _ in got} == {"127.0.0.1"} and {n for _, n in got} == want, (doc.get("name"), got, p.stderr[-300:]))

    def files(self, g: Group, p: dict) -> None:
        iid, d, port = p["id"], g.root / PM.OUT / p["id"], g.port(PM.port_var(p["id"]))
        back = self.work / "back"
        if "受" not in p["direction"]:
            src = self.work / "send.csv"
            src.write_bytes("見本,1\r\n".encode("cp932"))
            ok, log = self.sftp(port, f"put {src} {iid}/send.csv", f"get {iid}/send.csv {back}")
            self.see(f"{iid}: 送る IF の置き場に置けて、手元に同じ中身で届く", ok and (d / "send.csv").read_bytes() == back.read_bytes() == src.read_bytes(), log)
            return
        for f in sorted(d.iterdir()):
            want = f.read_bytes()
            ok, log = self.sftp(port, f"get {iid}/{f.name} {back}")
            self.see(f"{iid}: 受ける IF の見本 {f.name} を取れる", ok and back.read_bytes() == want, log)
        f = next(d.glob("normal.*"))
        ok, log = self.sftp(port, f"rm {iid}/{f.name}")
        self.see(f"{iid}: 取り込んだ見本を消せる", ok and not f.exists(), log)

    def maps(self, g: Group, iid: str) -> dict[str, dict]:
        d = g.root / PM.OUT / "wiremock/mappings"
        return {f.stem[len(iid) + 1:]: json.loads(f.read_text(encoding="utf-8")) for f in d.glob(f"{iid}-*.json")}

    def call(self, g: Group, p: dict, url: str, case: str = "", timeout: float = 20) -> tuple[str, bytes]:
        m = self.maps(g, p["id"])["normal"]["request"]["method"]
        return http(g.port(PM.port_var(p["id"])), url, "GET" if m == "ANY" else m, case=case, timeout=timeout)

    def api(self, g: Group, p: dict) -> None:
        iid, maps = p["id"], self.maps(g, p["id"])
        req = maps["normal"]["request"]
        apis = [self.maps(g, q["id"])["normal"]["request"] for q in g.plans if q["mock"] == "wiremock"]
        if sum(matches(r, hit(req)) for r in apis) > 1:
            print(f"見ない  {iid}: 同じ要求になる API がほかにある（README の「要求の見分け」）")
            return
        for v in ("v1", "A-9.x", "%E5%8F%97%E6%B3%A8"):
            st, body = self.call(g, p, hit(req, v))
            self.see(f"{iid}: {hit(req, v)} に正常の応答", st == "200" and json.loads(body) == maps["normal"]["response"]["jsonBody"], (st, body[:200]))
            if "urlPathTemplate" not in req:
                break
        for url in misses(req):
            if not any(matches(r, url) for r in apis):
                self.see(f"{iid}: {url} には当たらない", (st := self.call(g, p, url)[0]) == "404", st)
        self.see(f"{iid}: 形の誤りは 400", (st := self.call(g, p, hit(req), "format")[0]) == "400", st)
        for case in ("charset", "many"):
            if case in maps:
                st, body = self.call(g, p, hit(req), case)
                self.see(f"{iid}: {case} の応答が見本と同じ", st == "200" and json.loads(body) == maps[case]["response"]["jsonBody"], (st, body[:200]))
        self.see(f"{iid}: reset で切れる", (st := self.call(g, p, hit(req), "reset")[0]) == "切断", st)
        self.see(f"{iid}: timeout で {SHORT:.0f} 秒待っても返らない", (st := self.call(g, p, hit(req), "timeout", SHORT)[0]) == "時間切れ", st)

    def retry(self, g: Group, other: Group, p: dict) -> None:
        maps = self.maps(g, p["id"])
        n = sum(k.startswith("retry-") for k in maps) - 1
        if n < 1:
            return
        url, want = hit(maps["normal"]["request"]), ["503"] * n + ["200", "200"]
        got = [self.call(g, p, url, "retry")[0] for _ in want]
        self.see(f"{p['id']}: 再送は {n} 回失敗した後に成功し、そのまま成功が続く", got == want, got)
        self.see(f"{p['id']}: 再送の進みは、もう 1 組に移らない", (st := self.call(other, p, url, "retry")[0]) == "503", st)
        http(g.port("MOCK_PORT_API"), "/__admin/scenarios/reset", "POST")
        got = [self.call(g, p, url, "retry")[0] for _ in want]
        self.see(f"{p['id']}: 戻すと、また最初から失敗する", got == want, got)

    def toxic(self, g: Group, other: Group, p: dict) -> None:
        iid, var = p["id"], PM.port_var(p["id"])
        at = f"/proxies/{urllib.parse.quote(iid)}/toxics"

        def alive(x: Group) -> tuple[bool, float]:
            t = time.monotonic()
            ok = banner(x.port(var)).startswith("SSH-") if p["mock"] == "sftp" else http(x.port(var), "/__admin/mappings")[0] == "200"
            return ok, time.monotonic() - t

        def put(kind: str, attrs: dict) -> None:
            st, body = http(g.port("MOCK_PORT_PROXY"), at, "POST", {"name": "try", "type": kind, "stream": "downstream", "attributes": attrs})
            self.see(f"{iid}: Toxiproxy に {kind} を足せる", st == "200", (st, body[:200]))

        put("latency", {"latency": SLOW_MS})
        ok, sec = alive(g)
        self.see(f"{iid}: {SLOW_MS} ミリ秒の遅延が出る", ok and sec >= SLOW_MS / 1000 * 0.9, (ok, sec))
        http(g.port("MOCK_PORT_PROXY"), at + "/try", "DELETE")
        for kind, attrs in (("reset_peer", {"timeout": 0}), ("timeout", {"timeout": 500})):
            put(kind, attrs)
            self.see(f"{iid}: {kind} で切れ、もう 1 組は切れない", not alive(g)[0] and alive(other)[0], "切れないか、もう 1 組も切れた")
            http(g.port("MOCK_PORT_PROXY"), at + "/try", "DELETE")
        ok, sec = alive(g)
        self.see(f"{iid}: 外すと、遅れずに戻る", ok and sec < SLOW_MS / 1000, (ok, sec))

    def run(self, a: Group, b: Group, up: list[Group]) -> None:
        kept = self.listing(a)
        for g in (a, b):
            up.append(g)            # 途中まで起きた物も止めるので、起こす前に載せる
            r = g.compose("up", "-d", timeout=400)
            self.see(f"{g.name}: 起こせる", r.returncode == 0, r.stderr[-800:])
            if r.returncode or not self.ready(g):
                self.see(f"{g.name}: {READY} 秒のうちに応える", False, g.compose("logs", "--tail", "40").stdout[-3000:])
                return
        self.defaults(a, a.name.split("-try-")[0])
        for g in (a, b):
            self.bound(g)
        for p in a.plans:
            if p["mock"] == "caller":
                print(f"見ない  {p['id']}: 相手から呼ばれる API（起こす物が無い）")
                continue
            if p["mock"] == "sftp":
                self.files(a, p)
            else:
                self.api(a, p)
                self.retry(a, b, p)
            self.toxic(a, b, p)
        sent = {f"{p['id']}/send.csv" for p in a.plans if p["mock"] == "sftp" and "受" not in p["direction"]}
        self.see("置いた物は、もう 1 組に移らない", not any((b.root / PM.OUT / x).exists() for x in sent), sent)
        self.see("模擬は、見本の置き場に余計な物を作らない", not (new := self.listing(a) - kept - sent), sorted(new))
        a.compose("down", "--volumes", "--remove-orphans")
        self.see("片方を止めても、もう片方は動く", self.ready(b))

    @staticmethod
    def listing(g: Group) -> set[str]:
        out = g.root / PM.OUT
        return {f.relative_to(out).as_posix() for f in out.rglob("*")}


def stop(up: list[Group]) -> list[str]:
    """起こした組を全部止める。1 組の失敗・時間切れで抜けずに次へ進み、残った組の名前を、止める命令と一緒に出して返す。"""
    left, told = [], []
    for g in up:
        why = ""
        try:
            r = g.compose("down", "--volumes", "--remove-orphans", timeout=STOP)
            why = r.stderr[-400:] or f"終わりの値 {r.returncode}" if r.returncode else ""
        except (OSError, subprocess.SubprocessError) as e:
            why = f"{type(e).__name__}（{STOP} 秒まで待った）"
        try:
            p = subprocess.run(["docker", "ps", "-aq", "--filter", f"label=com.docker.compose.project={g.name}"], capture_output=True, text=True, timeout=30)
            why = why or (f"残った物 {' '.join(p.stdout.split())}" if p.stdout.strip() else "" if p.returncode == 0 else "残った物があるかを確かめられない")
        except (OSError, subprocess.SubprocessError):
            why = why or "残った物があるかを確かめられない"
        if why:
            left.append(g.name)
            told.append(f"違った  {g.name}: 止められなかった → {why}\n  手で止める: docker compose -p {g.name} down --volumes --remove-orphans")
        else:
            told.append(f"合った  {g.name}: 止めた")
    try:
        print("\n".join(told), flush=True)      # 全部を止めてから出す（端末を閉じた後は、出す所で誤りになる）
    except OSError:
        pass
    return left


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".")
    a = ap.parse_args(argv)
    lacks = [x for x in ("docker", "sftp") if not shutil.which(x)]
    if lacks:
        print(f"partner_mock_try: {'・'.join(lacks)} が無いので始められない")
        return 2
    signals = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    for s in signals:      # 途中で止められても・端末を閉じられても、下の finally で自分の組を止める
        signal.signal(s, lambda n, _: sys.exit(128 + n))
    up: list[Group] = []
    left: list[str] = []
    with tempfile.TemporaryDirectory(prefix="partner-mock-", ignore_cleanup_errors=True) as tmp:
        work = pathlib.Path(tmp)
        pair = groups(pathlib.Path(a.root), work)
        if not pair[0].plans:
            print("partner_mock_try: 外部 IF が 1 本も無いので始められない")
            return 2
        t = Try(work)
        try:
            t.run(*pair, up)
        finally:
            for s in signals:      # 止めている間は、もう 1 度の合図で抜けない
                signal.signal(s, lambda *_: None)
            left = stop(up)
    print(f"partner_mock_try: {t.n} 件のうち 違った {t.bad} 件" + (f"。止められなかった組: {'・'.join(left)}" if left else ""))
    return 1 if t.bad or left else 0


if __name__ == "__main__":
    sys.exit(main())
