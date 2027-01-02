"""実装チームのデプロイのモードのフェーズゲート（tools/deploy_gate.py）と、それを使う workflow・Skill。オーナー指示 2026-12-20。"""
import http.server
import json
import re
import subprocess
import threading
from pathlib import Path

import pytest
import yaml

import deploy_gate as dg

ROOT = Path(__file__).resolve().parents[2]


def project(tmp: Path, infra_repo: str = "acme/medical-sales-infra") -> None:
    (tmp / "project.yaml").write_text(yaml.safe_dump({"project": {"name": "試し", "infra_repo": infra_repo}}, allow_unicode=True),
                                      encoding="utf-8")


def record(tmp: Path, rows: list[dict]) -> None:
    p = tmp / dg.ENV_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump({"meta": {"title": "環境の記録"}, "environments": rows}, allow_unicode=True), encoding="utf-8")


AWS_READY = {"name": "aws", "status": "反映済", "url": "https://app.example.test", "health": "/health",
             "applied_on": "2026-12-20", "iac_version": "infra/v1", "infra_run": "docs/runs/20261220-1030-infra.yaml"}
POC_READY = {"name": "poc", "status": "反映済", "url": "https://poc.example.test", "applied_on": "2026-12-20",
             "iac_version": "abc1234", "infra_run": "docs/runs/20261220-0900-infra.yaml"}


def test_local_is_default_and_always_passes(tmp_path):
    assert dg.DEFAULT_MODE == "local"
    assert dg.mode_from_issue("## 対象\n- feature: x") == "local"
    res = dg.check(tmp_path, "local", ci=True, environ={})
    assert res["ok"] and not res["missing"]
    assert dg.main(["--root", str(tmp_path), "check", "--target", "local"]) == 0


def test_aws_without_infra_stops_and_prompts_infra_team(tmp_path, capsys):
    """インフラのチームが AWS の環境を用意していなければ強制的に止め、先に /infra-team --env aws を促す。"""
    project(tmp_path)
    assert dg.main(["--root", str(tmp_path), "check", "--target", "aws"]) == 1
    out = capsys.readouterr().out
    assert out.startswith("止めた")
    assert "/infra-team --env aws" in out and "acme/medical-sales-infra" in out
    assert "環境の記録" in out and "が無い" in out   # 何が足りないかを具体的に出す


def test_aws_lists_each_missing_item(tmp_path):
    project(tmp_path)
    record(tmp_path, [{"name": "aws", "status": "構築中", "url": "http://x"}])
    res = dg.check(tmp_path, "aws")
    text = "\n".join(res["missing"])
    assert not res["ok"]
    assert "「構築中」" in text and "反映日" in text and "IaC の版" in text and "反映の記録" in text and "https://" in text


def test_aws_needs_infra_repo(tmp_path):
    project(tmp_path, infra_repo="")
    record(tmp_path, [AWS_READY])
    res = dg.check(tmp_path, "aws")
    assert not res["ok"] and any("インフラのリポジトリが無い" in m for m in res["missing"])
    project(tmp_path, infra_repo="{{INFRA_REPO}}")   # 置き換えていないひな形も無いとみなす
    assert not dg.check(tmp_path, "aws")["ok"]


def test_前の反映済みの記録も通す(tmp_path):
    project(tmp_path)
    record(tmp_path, [{**AWS_READY, "status": "反映済み"}])
    assert dg.check(tmp_path, "aws")["ok"]


def test_aws_ready_passes_and_ci_checks_vars(tmp_path):
    project(tmp_path)
    record(tmp_path, [AWS_READY])
    assert dg.check(tmp_path, "aws")["ok"]
    res = dg.check(tmp_path, "aws", ci=True, environ={})
    assert not res["ok"] and any("AWS_DEPLOY_ROLE_ARN" in m for m in res["missing"])
    assert dg.check(tmp_path, "aws", ci=True, environ={"AWS_DEPLOY_ROLE_ARN": "arn:aws:iam::123456789012:role/deploy"}, probe=TOOLS_OK)["ok"]


def test_poc_stops_without_vercel_neon(tmp_path):
    project(tmp_path)
    record(tmp_path, [AWS_READY])   # AWS があっても PoC は別
    res = dg.check(tmp_path, "poc")
    assert not res["ok"] and "/infra-team --env poc" in dg.message(res)
    record(tmp_path, [POC_READY])
    assert dg.check(tmp_path, "poc")["ok"]
    res = dg.check(tmp_path, "poc", ci=True, environ={"VERCEL_TOKEN": "t", "VERCEL_ORG_ID": "o", "VERCEL_PROJECT_ID": "p",
                                                       "NEON_PROJECT_ID": "n"})
    assert not res["ok"] and any("NEON_API_KEY" in m for m in res["missing"])


def test_record_github_overrides_defaults(tmp_path):
    project(tmp_path)
    record(tmp_path, [{**AWS_READY, "github": {"environment": "production", "vars": ["MY_ROLE"], "secrets": []}}])
    assert dg.check(tmp_path, "aws", ci=True, environ={"MY_ROLE": "x"}, probe=TOOLS_OK)["ok"]


def test_issue_body_mode(tmp_path):
    project(tmp_path)
    body = tmp_path / "body.md"
    body.write_text("## 実行のモード\n- 入口: 初回\n- デプロイ先: `aws`\n", encoding="utf-8")
    assert dg.mode_from_issue(body.read_text(encoding="utf-8")) == "aws"
    assert dg.main(["--root", str(tmp_path), "check", "--issue-body", str(body)]) == 1


def test_broken_record_stops(tmp_path):
    project(tmp_path)
    p = tmp_path / dg.ENV_FILE
    p.parent.mkdir(parents=True)
    p.write_text("environments: [\n", encoding="utf-8")
    res = dg.check(tmp_path, "aws")
    assert not res["ok"] and any("読めない" in m for m in res["missing"])


NOW = {"spec": "spec/v3", "commit": "abc1234"}      # 出したはずの版
PAGES = {
    "/health": (200, "試し 稼働中 abc1234"), "/old": (404, "試し abc1234"), "/login": (200, "試し Login"), "/made": (201, "ok rev-2"),
    "/name": (200, "試し"), "/error": (200, "<title>エラー | 試し</title>混み合っています"), "/maint": (200, "試し はメンテナンス中です"),
    "/shell": (200, "<title>試し</title><div id=root></div>"), "/other": (200, "別のアプリ"), "/empty": (200, ""),
    "/previous": (200, json.dumps({"app": "試し", "commit": "0000000"})), "/mixed": (200, json.dumps({"spec": "spec/v3", "commit": "0000000"})),
    "/v31": (200, '{"spec": "spec/v31"}'), "/v3.1": (200, '{"spec": "spec/v3.1"}'), "/v3": (200, '{"spec": "spec/v3"}'), "/end": (200, "版は spec/v3."),
    "/full": (200, '{"commit": "ABC1234567890abcdef1234567890abcdef12345"}'), "/inside": (200, "9abc1234"), "/num": (200, "<p>100 件</p>"),
    "/json": (200, json.dumps({"note": "稼働中"})), "/down": (500, "試し abc1234"), "/rev20": (200, "rev-20"),
    # 反映が失敗して前の版が動いたまま。凍結の版は、前の版の本文にも同じ値で出る
    "/old-version": (200, '{"version": "1111111", "spec": "spec/v3"}'), "/old-build": (200, '{"build": "1111111", "spec": "spec/v3"}'),
    "/old-git": (200, '{"git_sha": "1111111", "spec": "spec/v3"}'), "/old-hash": (200, '{"commitHash": "1111111", "spec": "spec/v3"}'),
    "/old-prev": (200, '{"commit": "1111111", "previous": "abc1234"}'), "/old-two": (200, '{"app": {"commit": "abc1234"}, "api": {"commit": "1111111"}}'),
    "/old-text": (200, '{"commit": "1111111", "status": "database: ok"}'), "/now-git": (200, '{"gitSha": "abc1234567", "spec": "spec/v3"}'),
    "/now-prev": (200, '{"commit": "abc1234", "previousCommit": "1111111", "previous_sha": "1111111"}'), "/now-html": (200, "<p>commit: <b>abc1234</b></p>"),
    "/alembic": (200, '{"commit": "abc1234", "db": {"revision": "1975ea83b712"}}'), "/alembic-only": (200, '{"revision": "1975ea83b712"}'),
    "/other-commit": (200, '{"gitCommit": "1111111", "note": "abc1234"}'), "/build-sha": (200, '{"buildSha": "1111111", "status": "database: ok"}'),
    "/dated": (200, '{"revision": "20261231", "status": "database: ok"}'),
    "/short": (200, '{"commit": "abc12345", "text": "database: ok"}'),
}


@pytest.fixture(autouse=True)
def deployed(monkeypatch):
    """試しの案件は Git の置き場でないので、出したはずの版を渡す。"""
    monkeypatch.setattr(dg, "app_version", lambda root: dict(NOW))


MOVED = {"/moved": "/login", "/moved-same": "/health", "/moved-down": "/down", "/loop": "/loop"}


class _H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path in MOVED:
            self.send_response(302)
            self.send_header("Location", MOVED[self.path])
            self.end_headers()
            return
        status, body = PAGES.get(self.path, (503, "試し"))
        self.send_response(status)
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *a):
        pass


@pytest.fixture
def server():
    s = http.server.HTTPServer(("127.0.0.1", 0), _H)
    t = threading.Thread(target=s.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()


def test_smoke_records_evidence(tmp_path, server):
    project(tmp_path)
    record(tmp_path, [{**AWS_READY, "url": server}])
    ev = dg.smoke(tmp_path, "aws")
    assert ev["result"] == "通った" and ev["status"] == 200 and ev["url"].endswith("/health")
    assert ev["iac_version"] == "infra/v1" and ev["applied_on"] == "2026-12-20"
    md = dg.evidence_md(ev)
    assert "| URL |" in md and "インフラの版" in md and "アプリの版" in md
    out = tmp_path / "ev.json"
    assert dg.main(["--root", str(tmp_path), "smoke", "--target", "aws", "--out", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["result"] == "通った"
    bad = dg.smoke(tmp_path, "aws", url=server + "/down")   # health のパスを足しても 503 → 落ちた
    assert bad["result"] == "落ちた" and bad["status"] == 503


def test_smoke_unreachable_is_failure(tmp_path):
    ev = dg.smoke(tmp_path, "poc", url="http://127.0.0.1:9")
    assert ev["result"] == "落ちた" and "届かない" in ev["note"]
    assert dg.smoke(tmp_path, "local")["result"] == "対象外"


@pytest.mark.parametrize("path, extra, want, word", [
    ("/health", {}, "通った", ""),                                                   # 本文に今の版がある
    ("/now-git", {}, "通った", ""),
    ("/now-prev", {}, "通った", ""),
    ("/now-html", {}, "通った", ""),
    ("/full", {}, "通った", ""),                                                     # コミットを省かずに書いた本文
    ("/json", {"health_text": "稼働中"}, "確かめていない", "コミット"),              # 語は合ったが、本番では出したコミットを必ず見る
    ("/made", {"health_status": 201, "health_text": "rev-2"}, "確かめていない", "コミット"),
    ("/made", {"health_text": "rev-2"}, "落ちた", "201"),
    ("/login", {"health_text": "稼働中"}, "落ちた", "稼働中"),                       # 番号は合うが、別の頁が返っている
    ("/rev20", {"health_text": "rev-2"}, "落ちた", "rev-2"),
    # 案件の名前は、エラーの頁・入口の頁・画面の殻にも出る。手がかりにしない
    ("/name", {}, "確かめていない", "health_text"),
    ("/error", {}, "確かめていない", "health_text"),
    ("/maint", {}, "確かめていない", "health_text"),
    ("/shell", {}, "確かめていない", "health_text"),
    ("/other", {}, "確かめていない", "health_text"),
    ("/empty", {}, "確かめていない", "health_text"),
    ("/empty", {"health_text": " "}, "確かめていない", "health_text"),
    # 前の版・似た版
    ("/previous", {}, "落ちた", "0000000"),
    ("/mixed", {}, "落ちた", "0000000"),
    ("/v31", {}, "確かめていない", "health_text"),
    ("/v3.1", {}, "確かめていない", "health_text"),
    ("/inside", {}, "確かめていない", "health_text"),
    ("/v3", {}, "確かめていない", "凍結の版"),                                       # 前の版の本文にも同じ値で出るので、手がかりにしない
    ("/end", {}, "確かめていない", "凍結の版"),
    ("/old-version", {}, "確かめていない", "凍結の版"),
    ("/old-build", {}, "確かめていない", "凍結の版"),
    ("/old-git", {}, "落ちた", "1111111"),
    ("/old-hash", {}, "落ちた", "1111111"),
    ("/old-prev", {}, "落ちた", "1111111"),
    ("/old-two", {}, "落ちた", "1111111"),
    ("/old-text", {"health_text": "database: ok"}, "落ちた", "1111111"),            # 語が合っていても、別のコミットなら前の版
    ("/dated", {"health_text": "database: ok"}, "確かめていない", "コミット"),       # 日付の版は、コミットと読まない
    ("/alembic", {}, "通った", ""),                                                  # DB の改版の番号（revision）は、正しいコミットがあれば見ない
    ("/alembic-only", {}, "落ちた", "revision が 1975ea83b712"),                     # ほかに無ければ、revision もコミットの名前と読む
    ("/other-commit", {}, "落ちた", "gitCommit が 1111111"),                         # 当たった名前を注記に出す
    # 転送されたら、行き先の本文が合っていても落とす
    ("/moved", {}, "落ちた", "/login"),
    ("/moved", {"health_text": "試し"}, "落ちた", "/login"),
    ("/moved-same", {}, "落ちた", "/health"),
    ("/moved-down", {}, "落ちた", "/down"),
    ("/loop", {}, "落ちた", "302"),
    # 受ける番号は 200〜299 だけ。ほかを書いたら設定の誤り
    ("/old", {}, "落ちた", "404"),
    ("/old", {"health_status": 404}, "確かめていない", "設定の誤り"),
    ("/down", {"health_status": 500}, "確かめていない", "設定の誤り"),
    ("/moved", {"health_status": 302}, "確かめていない", "設定の誤り"),
    ("/health", {"health_status": "二百"}, "確かめていない", "設定の誤り"),
    # 短い手がかりは、どの本文にも当たる
    ("/num", {"health_text": 0}, "確かめていない", "3 文字"),
    ("/health", {"health_text": "中"}, "確かめていない", "3 文字"),
])
def test_疎通は期待する番号と本文の手がかりを見る(tmp_path, server, path, extra, want, word):
    project(tmp_path)
    record(tmp_path, [{**AWS_READY, "url": server, "health": path, **extra}])
    ev = dg.smoke(tmp_path, "aws")
    assert ev["result"] == want and word in ev["note"], ev
    assert dg.main(["--root", str(tmp_path), "smoke", "--target", "aws"]) == (0 if want == "通った" else 1)


def test_本文の手がかりは版でもよい(tmp_path, server, monkeypatch):
    project(tmp_path)
    monkeypatch.setitem(PAGES, "/version", (200, '{"commit": "abc1234"}'))
    monkeypatch.setattr(dg, "app_version", lambda root: {"spec": "", "commit": "abc1234"})
    assert dg.smoke(tmp_path, "poc", url=server + "/version")["result"] == "通った"


def test_省く長さの違うコミットは_同じ版と読む(tmp_path, server, monkeypatch):
    """git は衝突を避けて省く長さを変えるので、手元の 9 文字と本文の 8 文字が並ぶことがある。"""
    project(tmp_path)
    monkeypatch.setattr(dg, "app_version", lambda root: {"spec": "", "commit": "abc123456"})
    assert dg.smoke(tmp_path, "poc", url=server + "/short")["result"] == "通った"


@pytest.mark.parametrize("path, extra, want, code", [
    ("/health", {}, "通った", 0),
    ("/json", {"health_text": "稼働中"}, "通った（版は未確認）", 3),                  # JSON が日本語を番号で書いていても読む
    ("/made", {"health_status": 201, "health_text": "rev-2"}, "通った（版は未確認）", 3),
    ("/dated", {"health_text": "database: ok"}, "通った（版は未確認）", 3),
    ("/build-sha", {"health_text": "database: ok"}, "通った（版は未確認）", 3),       # 知らない名前の古いコミットは見分けられないので、通ったと言い切らない
    ("/health", {"health_text": "稼働中"}, "通った", 0),                              # 語も、出したはずのコミットもある
    ("/login", {"health_text": "稼働中"}, "落ちた", 1),
    ("/old-text", {"health_text": "database: ok"}, "落ちた", 1),
    ("/name", {}, "確かめていない", 1),
])
def test_手がかりの語だけで通ったときは_版は未確認と分け_終了コードも分ける(tmp_path, server, path, extra, want, code):
    project(tmp_path)
    record(tmp_path, [{**AWS_READY, "name": "poc", "url": server, "health": path, **extra}])
    ev = dg.smoke(tmp_path, "poc")
    assert ev["result"] == want and (code != 3 or "前の版が動いたままか" in ev["note"]) and (code or not ev["note"]), ev
    assert dg.main(["--root", str(tmp_path), "smoke", "--target", "poc"]) == code


def test_デプロイの流れは_版は未確認を警告にして_緑のまま黙らない():
    runs = {job: next(s["run"] for s in _wf("deploy.yml")["jobs"][job]["steps"] if "smoke" in s.get("run", "")) for job in ("poc", "aws")}
    fake = "uv() { echo out; return $CODE; }; GITHUB_STEP_SUMMARY=/dev/null; "
    for job, code, want in (("poc", 0, 0), ("poc", 3, 0), ("poc", 1, 1), ("aws", 0, 0), ("aws", 3, 3), ("aws", 1, 1)):
        text = re.sub(r"\$\{\{.*?\}\}", "x", runs[job])
        p = subprocess.run(["bash", "-c", fake.replace("$CODE", str(code)) + text], capture_output=True, text=True)
        assert p.returncode == want and ("::warning" in p.stdout) == (job == "poc" and code == 3), (job, code, p)


def test_記録の説明に_異常のときの返し方を書く():
    """200 のまま本文で異常を返す health は、道具では見分けられない。"""
    text = (ROOT / ".claude/skills/design-docs/references/schemas.md").read_text(encoding="utf-8")
    assert re.search(r"異常.{0,20}200 以外.{0,40}health_text", text)


def test_出す前に_期待する番号の誤りを止める(tmp_path):
    project(tmp_path)
    record(tmp_path, [{**AWS_READY, "health_status": 404}])
    res = dg.check(tmp_path, "aws")
    assert not res["ok"] and any("health_status" in m and "200〜299" in m for m in res["missing"])
    record(tmp_path, [{**AWS_READY, "health_status": 204}])
    assert dg.check(tmp_path, "aws")["ok"]


def test_URL_が無い出し先は_確かめていないと出し_合格にしない(tmp_path, capsys):
    project(tmp_path)
    record(tmp_path, [{**AWS_READY, "url": None}])
    assert dg.main(["--root", str(tmp_path), "smoke", "--target", "aws", "--md"]) == 1
    out = capsys.readouterr().out
    assert "| 結果 | 確かめていない |" in out and "通った" not in out


# ---------------------------------------------------------------- workflow と Skill（Actions の job でも止まる）
def _wf(name: str) -> dict:
    return yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))


def test_deploy_workflow_runs_gate_before_deploy():
    wf = _wf("deploy.yml")
    on = wf.get("on") or wf.get(True)
    opts = on["workflow_dispatch"]["inputs"]["target"]["options"]
    assert set(opts) == {"poc", "aws"}
    jobs = wf["jobs"]
    gate = jobs["gate"]
    assert "environment" not in gate   # 承認を待つ前に止める
    assert any("deploy_gate.py check" in (s.get("run") or "") and "--ci" in (s.get("run") or "") for s in gate["steps"])
    for name in ("poc", "aws"):
        job = jobs[name]
        assert "gate" in (job["needs"] if isinstance(job["needs"], list) else [job["needs"]])
        runs = [s.get("run") or "" for s in job["steps"]]
        first = next(i for i, r in enumerate(runs) if r)
        assert "deploy_gate.py check" in runs[first], f"{name} の job の最初の実行は門番"   # environment の値でもう一度
        assert any("deploy_gate.py smoke" in r for r in runs), f"{name} の job に疎通とエビデンスが無い"
    assert jobs["aws"]["environment"] == "production"


def test_build_loop_workflow_gates_issue_mode():
    steps = _wf("build-loop.yml")["jobs"]["loop"]["steps"]
    runs = [s.get("run") or "" for s in steps]
    gi = next(i for i, r in enumerate(runs) if "deploy_gate.py check" in r)
    ci = next(i for i, s in enumerate(steps) if "claude-code-action" in str(s.get("uses", "")))
    assert gi < ci and "--issue-body" in runs[gi] and "loop:blocked" in runs[gi]


def test_skill_and_template_name_the_modes():
    skill = (ROOT / ".claude/skills/build-loop/SKILL.md").read_text(encoding="utf-8")
    assert "--deploy local|poc|aws" in skill and "deploy_gate.py check" in skill
    assert skill.index("deploy_gate.py check") < skill.index("## 1. 読む")   # 手順の頭で止める
    tpl = (ROOT / ".github/ISSUE_TEMPLATE/build-loop.md").read_text(encoding="utf-8")
    assert dg.mode_from_issue(tpl) == "local"   # ひな形の既定


def test_project_default_mode(tmp_path):
    assert dg.default_mode(tmp_path) == "local"
    (tmp_path / "project.yaml").write_text("project: {infra_repo: a/b}\nrun: {deploy: aws}\n", encoding="utf-8")
    assert dg.default_mode(tmp_path) == "aws"
    assert dg.main(["--root", str(tmp_path), "check"]) == 1   # 既定が aws でも、環境が無ければ止める


# 配る雛形の中身の確かめ。案件は自分の原本や設定を書き換えるので、汎用版でだけ行う
GENERIC = pytest.mark.skipif(not (ROOT.parent / "bin/sync_projects.py").exists(), reason="汎用版のリポジトリでだけ確認する")


@GENERIC
def test_ひな形の_project_yaml_の既定は_local():
    shipped = yaml.safe_load((ROOT / "project.yaml").read_text(encoding="utf-8"))
    assert shipped["run"]["deploy"] == "local"


TOOLS_OK = {"node": "24.24.0", "npx": "ok", "aws": "2.44.0"}.get
POC_ENV = {"VERCEL_TOKEN": "t", "VERCEL_ORG_ID": "o", "VERCEL_PROJECT_ID": "p", "NEON_PROJECT_ID": "n", "NEON_API_KEY": "k"}


def test_ci_poc_checks_node_and_npx(tmp_path):
    project(tmp_path)
    record(tmp_path, [POC_READY])
    assert dg.check(tmp_path, "poc", ci=True, environ=POC_ENV, probe=TOOLS_OK)["ok"]
    res = dg.check(tmp_path, "poc", ci=True, environ=POC_ENV, probe={"node": "20.19.0", "npx": "ok"}.get)
    assert not res["ok"] and any("Node.js" in m and "22.0.0" in m for m in res["missing"])
    res = dg.check(tmp_path, "poc", ci=True, environ=POC_ENV, probe={"node": "24.0.0"}.get)
    assert any("npx" in m for m in res["missing"])
    # 手元の判定では道具を見ない（デプロイは Actions だけ）
    assert dg.check(tmp_path, "poc", probe=lambda n: None)["ok"]


def test_ci_aws_checks_cli_v2(tmp_path):
    project(tmp_path)
    record(tmp_path, [AWS_READY])
    env = {"AWS_DEPLOY_ROLE_ARN": "arn:aws:iam::123456789012:role/deploy"}
    res = dg.check(tmp_path, "aws", ci=True, environ=env, probe={"aws": "1.33.0"}.get)
    assert not res["ok"] and any("AWS CLI v2" in m for m in res["missing"])
    assert not dg.check(tmp_path, "aws", ci=True, environ=env, probe=lambda n: None)["ok"]


def test_deploy_workflow_pins_vercel_and_node():
    import yaml
    wf = (dg.ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    assert "vercel@latest" not in wf and dg.VERCEL_CLI in wf
    data = yaml.safe_load(wf)
    steps = data["jobs"]["poc"]["steps"]
    node = [s for s in steps if str(s.get("uses", "")).startswith("actions/setup-node")]
    assert node and dg._vt(str(node[0]["with"]["node-version"])) >= dg._vt(dg.NODE_MIN)
    names = [s.get("name", "") or s.get("uses", "") for s in steps]
    assert names.index(node[0]["uses"]) < next(i for i, n in enumerate(names) if "フェーズゲート" in n)

