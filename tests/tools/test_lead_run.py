"""案件リードの回し方（tools/lead_run.py）の止める条件と、マージの道具（tools/lead_merge.py）の条件。
claude と gh は起動しない（作り物の stream-json と応答で確かめる）。"""
import json
import pathlib
import shutil
import subprocess
import sys

import pytest
import yaml

import lead_authority as LA
import lead_brief as LB
import lead_merge as LM
import lead_run as LR

ROOT = pathlib.Path(__file__).resolve().parents[2]
PRICES = {"models": {"claude-opus-5-6": {"in": 4, "out": 20, "read": 0.2, "w5": 5, "w1": 8}}}


def put(root, path, data):
    p = root / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data if isinstance(data, str) else yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")


def project(tmp_path):
    for f in (LA.DEFAULT, "templates/usage/pricing.yaml", ".claude/settings.json"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / f, tmp_path / f)
    return tmp_path


def stream(text="LEAD_TICK: 進んだ FN-001", out=1000, extra=(), **result):
    usage = {"input_tokens": 1000, "output_tokens": out}
    rows = [{"type": "assistant", "message": {"id": "m1", "model": "claude-opus-5-6", "usage": usage, "content": []}},
            *extra,
            {"type": "result", "subtype": "success", "is_error": False, "result": text,
             "modelUsage": {"claude-opus-5-6[1m]": {"inputTokens": 1000, "outputTokens": out}}, **result}]
    return [json.dumps(r, ensure_ascii=False) for r in rows]


def meter(lines):
    m = LR.Meter()
    for line in lines:
        m.feed(line)
    return m


def denial(n):
    return [{"type": "user", "message": {"content": [
        {"type": "tool_result", "is_error": True, "content": f"{LR.LEAD_MARK} W07 消す"}]}} for _ in range(n)]


def run_loop(root, ticks, limits=None, argv=(), **kw):
    """ticks: tick ごとの (stream の行, 終了コード, 止めた理由)。尽きたら最後を繰り返す。時計は sleep と tick で進む。"""
    cfg = LA.load(root)
    cfg["limits"].update(limits or {})
    now = [0.0]
    calls = []

    def tick(cmd, cwd, env, timeout, stop_reason, log):
        calls.append({"cmd": cmd, "env": env, "timeout": timeout})
        lines, code, killed = ticks[min(len(calls), len(ticks)) - 1]
        now[0] += 60
        return meter(lines), code, killed

    def sleep(s):
        now[0] += s

    a = LR.parser().parse_args(["--root", str(root), *argv])
    done = LR.loop(root, cfg, a, tick=tick, sleep=sleep, clock=lambda: now[0], labelled=lambda r: False,
                   refresh=lambda r, t: None, fresh=lambda r: "", publish=lambda r: "", **kw)
    return done, calls, now[0]


def record(root, done):
    return yaml.safe_load((root / LB.RUNS / f"{done['run_id']}.yaml").read_text(encoding="utf-8"))


OK = (stream(), 0, None)
ASK = (stream("LEAD_TICK: 返事待ち"), 0, None)
CI = (stream("LEAD_TICK: 待ちだけ"), 0, None)
NG = (stream("x", is_error=True, subtype="error_max_turns"), 1, None)


def test_費用は_result_の合計から数える():
    assert meter(stream()).cost(PRICES) == pytest.approx((1000 * 4 + 1000 * 20) / 1e6)
    assert meter(stream()[:1]).cost(PRICES) == pytest.approx(0.024), "途中は応答の和"
    unknown = [stream()[0].replace("claude-opus-5-6", "claude-new-9")]
    assert meter(unknown).cost(PRICES) is None


def test_返事待ちが続けば終わる(tmp_path):
    root = project(tmp_path)
    done, calls, clock = run_loop(root, [OK, ASK, ASK])
    assert done["kind"] == "idle" and len(calls) == 3
    assert clock == 3 * 60 + 600, "待ちの後は 10 分おく"
    rec = record(root, done)
    assert rec["result"] == "完了" and len(rec["ticks"]) == 3 and rec["stopped_by"] and rec["cost"]["usd"] > 0
    assert LB.items_of(root / LA.INBOX) == []


def test_CI_待ちは返事待ちに数えず_時間の上限で止まる(tmp_path):
    root = project(tmp_path)
    done, calls, _ = run_loop(root, [CI], {"run_minutes": 45})
    assert done["kind"] == "time" and len(calls) == 5
    assert calls[-1]["timeout"] < calls[0]["timeout"], "残りの時間が tick の上限になる"
    assert record(root, done)["result"] == "中断（上限）"
    assert [r["kind"] for r in LB.items_of(root / LA.INBOX)] == ["止まったこと"]


def test_tick_の回数を指定したら_その回数で止まる(tmp_path):
    root = project(tmp_path)
    done, calls, _ = run_loop(root, [OK], argv=["--max-ticks", "2"])
    assert done["kind"] == "ticks" and len(calls) == 2
    assert record(root, done)["result"] == "中断（上限）" and LB.items_of(root / LA.INBOX) == []


def test_費用の上限で止まる(tmp_path):
    done, calls, _ = run_loop(project(tmp_path), [OK], {"cost_usd": 0.05})
    assert done["kind"] == "cost" and len(calls) == 3


def test_続けて失敗したら止まり_同じ作業の_2_回は受け箱に残る(tmp_path):
    root = project(tmp_path)
    ng = (stream("LEAD_TICK: 失敗 FN-009"), 0, None)
    done, calls, _ = run_loop(root, [ng, ng, ng])
    assert done["kind"] == "failed" and len(calls) == 3
    rows = LB.items_of(root / LA.INBOX)
    assert rows[0]["blocks"] == ["FN-009"] and "続けて失敗" in rows[0]["summary"]
    assert record(root, done)["result"] == "止めた（人を呼ぶ）"


def test_失敗の間に進めば数え直す(tmp_path):
    done, calls, _ = run_loop(project(tmp_path), [NG, NG, OK, NG, NG, NG])
    assert done["kind"] == "failed" and len(calls) == 6


@pytest.mark.parametrize("tick, why", [
    ((stream("終わりました"), 0, None), "終わりの行"),
    ((stream()[:1], None, "timeout"), "時間を超えた"),
    ((stream()[:1], 1, None), "claude が失敗"),
])
def test_失敗の見分け(tick, why):
    result, _, reason = LR.outcome(meter(tick[0]), tick[1], tick[2])
    assert result == "失敗" and why in reason


def test_hooks_に止められた回数で止まる(tmp_path):
    done, calls, _ = run_loop(project(tmp_path), [(stream(extra=denial(3)), 0, None)])
    assert done["kind"] == "denied" and len(calls) == 2


def hook_no(i):
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": i, "is_error": True, "content": f"{LR.LEAD_MARK} W07 消す"}]}}


def permission_no(i):
    return {"type": "system", "subtype": "permission_denied", "tool_use_id": i}


def test_拒否は_hooks_と権限を足し_同じ呼び出しは_1_回(tmp_path):
    lines = [json.dumps(x, ensure_ascii=False) for x in (hook_no("t1"), permission_no("t2"), permission_no("t3"))]
    assert meter(lines).denied == 3, "途中でも数える"
    end = stream(permission_denials=[{"tool_use_id": "t1"}, {"tool_use_id": "t2"}, {"tool_use_id": "t4"}])
    assert meter(lines + end).denied == 4


def test_tick_の途中で拒否が上限に達したら打ち切る(tmp_path):
    root, reasons = project(tmp_path), []

    def tick(cmd, cwd, env, timeout, stop_reason, log):
        m = LR.Meter()
        for i in range(5):
            m.feed(json.dumps(permission_no(f"t{i}")))
            reasons.append(stop_reason(m))
        return m, -15, reasons[-1]

    a = LR.parser().parse_args(["--root", str(root)])
    done = LR.loop(root, LA.load(root), a, tick=tick, sleep=lambda s: None, clock=lambda: 0.0, labelled=lambda r: False,
                   refresh=lambda r, t: None, fresh=lambda r: "", publish=lambda r: "")
    assert reasons == [None] * 4 + ["denied"]
    assert done["kind"] == "denied" and len(done["ticks"]) == 1 and record(root, done)["result"] == "止めた（人を呼ぶ）"


def test_tick_の途中でも_5_分ごとに_止めるラベルを見る(tmp_path):
    root, now, asked, reasons = project(tmp_path), [0.0], [], []

    def labelled(r):
        asked.append(now[0])
        return now[0] >= 600

    def tick(cmd, cwd, env, timeout, stop_reason, log):
        for t in (1, 299, 300, 301, 599, 600):
            now[0] = float(t)
            reasons.append(stop_reason(LR.Meter()))
        return LR.Meter(), -15, reasons[-1]

    a = LR.parser().parse_args(["--root", str(root)])
    done = LR.loop(root, LA.load(root), a, tick=tick, sleep=lambda s: None, clock=lambda: now[0], labelled=labelled,
                   refresh=lambda r, t: None, fresh=lambda r: "", publish=lambda r: "")
    assert asked == [0.0, 300.0, 600.0] and reasons == [None] * 5 + ["signal"]
    assert done["kind"] == "signal" and len(done["ticks"]) == 1


def test_契約の上限の知らせは即止める(tmp_path):
    lines = stream("Claude AI usage limit reached", is_error=True, subtype="error")
    done, calls, _ = run_loop(project(tmp_path), [(lines, 1, None)])
    assert done["kind"] == "plan" and len(calls) == 1


def test_止まったことがたまったら始めない(tmp_path):
    root = project(tmp_path)
    for n in range(3):
        LB.add_inbox(root, "止まったこと", f"{n}")
    done, calls, _ = run_loop(root, [OK])
    assert done["kind"] == "stuck" and calls == []


def test_人の合図(tmp_path):
    root = project(tmp_path)
    put(root, LR.STOP, "")
    done, calls, _ = run_loop(root, [OK])
    assert done["kind"] == "signal" and calls == [] and LB.items_of(root / LA.INBOX) == []


def test_起動のコマンドと環境(tmp_path):
    root = project(tmp_path)
    _, calls, _ = run_loop(root, [ASK, ASK])
    cmd, env = calls[0]["cmd"], calls[0]["env"]
    assert cmd[:2] == ["claude", "-p"] and cmd[2].startswith("/lead tick --run docs/00-project/runs/")
    assert cmd[cmd.index("--model") + 1] == "opus" and "stream-json" in cmd
    allowed = cmd[cmd.index("--allowedTools") + 1:]
    assert "Bash(git commit *)" in allowed and "Edit" in allowed, "settings.json の許可と表の許可を渡す"
    assert env["GROWTHNOW_LEAD"] == "1" and env["CLAUDE_CODE_DISABLE_BACKGROUND_TASKS"] == "1"
    assert LA.BASE_ENV in env and "GROWTHNOW_LOOP" not in env
    assert not any("dangerously" in x or x == "bypassPermissions" for x in cmd)


def test_権限の確かめを飛ばす引数は渡せない(tmp_path, capsys):
    root = project(tmp_path)
    assert LR.main(["--root", str(root), "--claude-arg=--dangerously-skip-permissions", "--dry-run"]) == 2
    assert LR.main(["--root", str(root), "--claude-arg=--permission-mode=bypassPermissions", "--dry-run"]) == 2
    assert LR.main(["--root", str(root), "--dry-run"]) == 0


def test_分けていない作業の木と_案件の値の誤りでは始めない(tmp_path):
    root = project(tmp_path)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    assert LR.main(["--root", str(root)]) == 2
    put(root, LA.POLICY, {"ops": {"W01": {"level": "self"}}})
    assert LR.main(["--root", str(root), "--same-tree"]) == 2


FAKE = """import json, sys, time
print(json.dumps({"type": "assistant", "message": {"id": "m", "model": "claude-opus-5-6", "usage": {"output_tokens": 5}}}), flush=True)
time.sleep(float(sys.argv[1]))
print(json.dumps({"type": "result", "subtype": "success", "result": "LEAD_TICK: 進んだ X-1"}, ensure_ascii=False), flush=True)
"""


def test_tick_の実行と_時間や合図での停止(tmp_path):
    put(tmp_path, "fake.py", FAKE)

    def go(seconds, timeout, reason=lambda m: None):
        return LR.run_tick([sys.executable, str(tmp_path / "fake.py"), str(seconds)], tmp_path, None, timeout, reason,
                           tmp_path / "log/t.jsonl", poll=0.05)

    m, code, killed = go(0, 30)
    assert (code, killed) == (0, None) and LR.outcome(m, code, killed)[:2] == ("進んだ", "X-1")
    assert (tmp_path / "log/t.jsonl").read_text(encoding="utf-8").count("\n") == 2
    m, code, killed = go(60, 1)
    assert killed == "timeout" and code != 0 and LR.outcome(m, code, killed)[0] == "失敗"
    m, code, killed = go(60, 30, lambda m: "signal" if m.rows else None)
    assert killed == "signal"


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *a], cwd=cwd,
                          capture_output=True, text=True, check=True).stdout.strip()


def test_tick_の前に_main_の最新を早送りで取り込む(tmp_path):
    origin, mine, other = tmp_path / "origin.git", tmp_path / "mine", tmp_path / "other"

    def push(name):
        (other / name).write_text(name, encoding="utf-8")
        git(other, "add", name)
        git(other, "commit", "-qm", name)
        git(other, "push", "-q", "origin", "main")

    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(tmp_path, "clone", "-q", str(origin), str(other))
    git(other, "checkout", "-q", "-B", "main")
    push("a")
    git(tmp_path, "clone", "-q", str(origin), str(mine))
    git(mine, "switch", "-q", "-c", "lead-tree")          # 分けた作業の木の枝（独自のコミットは無い）
    push("b")
    assert LR.freshen(mine) == "" and (mine / "b").exists()
    record = mine / "docs/00-project/runs/20261223-0100-lead.yaml"       # 起動の記録が変更中でも取り込む
    record.parent.mkdir(parents=True)
    record.write_text("a", encoding="utf-8")
    git(mine, "add", "docs")
    push("c0")
    assert LR.freshen(mine) == "" and (mine / "c0").exists()
    git(mine, "reset", "-q")
    team = mine / "docs/00-project/runs/20261223-0200-req-team.yaml"       # ほかのチームの記録は作業中の変更
    team.write_text("a", encoding="utf-8")
    git(mine, "add", "docs/00-project/runs/20261223-0200-req-team.yaml")
    push("c1")
    assert "作業中の変更" in LR.freshen(mine) and not (mine / "c1").exists()
    git(mine, "reset", "-q")
    assert LR.freshen(mine) == "" and (mine / "c1").exists()
    push("c")
    (mine / "a").write_text("作業中", encoding="utf-8")
    assert "作業中の変更" in LR.freshen(mine) and not (mine / "c").exists()
    git(mine, "commit", "-qam", "x")                      # 独自のコミットがある枝は早送りできない
    head = git(mine, "rev-parse", "HEAD")
    assert "1 コミット遅れている" in LR.freshen(mine) and git(mine, "rev-parse", "HEAD") == head
    git(mine, "remote", "set-url", "origin", str(tmp_path / "無い"))
    assert "未確認" in LR.freshen(mine)


def test_起動の終わりに_記録の枝にいれば記録を送る(tmp_path):
    origin, mine = tmp_path / "origin.git", tmp_path / "mine"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(tmp_path, "clone", "-q", str(origin), str(mine))
    git(mine, "config", "user.email", "t@example.invalid")
    git(mine, "config", "user.name", "t")
    git(mine, "checkout", "-q", "-B", "work")
    record = mine / "docs/00-project/runs/r.yaml"
    record.parent.mkdir(parents=True)
    record.write_text("a", encoding="utf-8")
    (mine / "other").write_text("x", encoding="utf-8")
    assert "送っていない" in LR.publish_records(mine)
    git(mine, "switch", "-q", "-c", "lead/records")
    assert LR.publish_records(mine) == ""
    assert git(mine, "show", "--name-only", "--format=", "origin/lead/records") == "docs/00-project/runs/r.yaml"
    assert LR.publish_records(mine) == ""                 # 変わりが無ければ何もしない


# ---------------------------------------------------------------- lead_merge
def person(login, **kw):
    return {"user": {"type": "User", "login": login}, **kw}


OWNER_OK = (person("owner", state="APPROVED", commit_id="abcdef1234"),)


def gh(root, *, base="main", draft=False, checks=(("spec-check", "SUCCESS"),), files=("src/a.py",), review="pass",
       author="lead", calls=None, reviews=OWNER_OK, comments=(), fetch=0):
    record_path = "docs/00-project/runs/20261223-0100-build.yaml"
    files = [*files, record_path] if review else list(files)

    def run(cmd, cwd, timeout=10):
        """GitHub の REST（gh api）だけを答える偽物。gh pr・gh issue（GraphQL）は答えない（クラウドのセッションと同じ）。"""
        if calls is not None:
            calls.append(cmd)
        if cmd[:3] == ["git", "remote", "get-url"]:
            return 0, "https://github.com/o/r.git\n"
        if cmd[0] == "git":
            return LB.sh(cmd, cwd, timeout) if cmd[1] != "fetch" else (fetch, "")
        if cmd[1] != "api":
            return 4, "GitHub GraphQL is not available from Claude Code sessions"
        path, method = cmd[2], (cmd[cmd.index("-X") + 1] if "-X" in cmd else "GET")
        bare = path.split("?")[0]
        pr = {"number": 1, "title": "t", "state": "closed" if method == "PATCH" else "open", "draft": draft, "merged_at": None,
              "mergeable": True, "html_url": "u", "user": {"login": author}, "labels": [],
              "head": {"ref": "x", "sha": "abcdef1234", "repo": {"full_name": "o/r"}},
              "base": {"ref": base, "repo": {"full_name": "o/r"}}}
        if bare == "repos/o/r":
            return 0, json.dumps({"default_branch": "main"})
        if bare == "repos/o/r/pulls/1":
            return 0, json.dumps(pr)
        if bare == "repos/o/r/pulls/1/merge" and method == "PUT":
            return 0, json.dumps({"merged": True})
        if bare.endswith("/check-runs"):
            return 0, json.dumps({"check_runs": [{"id": n, "name": c, "status": "completed" if s != "PENDING" else "queued",
                                                  "conclusion": s.lower() if s != "PENDING" else None}
                                                 for n, (c, s) in enumerate(checks)]})
        if bare.endswith("/status"):
            return 0, json.dumps({"statuses": []})
        if bare.endswith(("/reviews", "/comments")):
            return 0, json.dumps(list(reviews if bare.endswith("/reviews") else comments) if "page=1" in path else [])
        if bare.endswith("/files"):
            return 0, json.dumps([{"filename": f} for f in files] if "page=1" in path else [])
        if "/contents/" in bare:
            return 0, yaml.safe_dump({"stages": [{"stage": 1, "review": "fail"}, {"stage": 2, "review": review}]})
        if bare == "user":
            return 0, json.dumps({"login": "lead"})
        return 0, ""
    return run


def repo(tmp_path, policy=None):
    root = project(tmp_path)
    if policy:
        put(root, LA.POLICY, policy)
    for a in (["init", "-q"], ["add", "-A"], ["-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-qm", "x"],
              ["update-ref", "refs/remotes/origin/main", "HEAD"]):
        subprocess.run(["git", *a], cwd=root, check=True)
    return root


NOTIFY = {"approvers": ["Owner"], "ops": {"W12": {"level": "notify", "reason": "試し"}}}


def merged(calls):
    return [c for c in calls if c[:2] == ["gh", "api"] and c[2].endswith("/merge") and "PUT" in c]


def test_main_へは既定では人を待つ(tmp_path, capsys):
    calls = []
    assert LM.main(["1", "--root", str(repo(tmp_path))], gh(tmp_path, calls=calls)) == 1
    assert "W12" in capsys.readouterr().err and not merged(calls)


def with_definition(tmp_path, text=None):
    """作り方の定義のある案件。表の作成の文は apps/api/ddl、試験の DB は ops/test-db.yaml。"""
    root = project(tmp_path)
    put(root, LA.POLICY, NOTIFY)
    at = root / "docs/02-design/00-architecture/build-definition.json"
    at.parent.mkdir(parents=True, exist_ok=True)
    doc = {"schema": 1, "components": [{"id": "api", "roots": ["apps/api"], "env": {"services": "ops/test-db.yaml"}}, {"id": "web", "bundle": "react-web"}],
           "own_ddl": {"glob": "apps/api/ddl/**", "reason": "x"}}
    at.write_text(json.dumps(doc) if text is None else text, encoding="utf-8")
    for a in (["init", "-q"], ["add", "-A"], ["-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-qm", "x"],
              ["update-ref", "refs/remotes/origin/main", "HEAD"]):
        subprocess.run(["git", *a], cwd=root, check=True)
    return root


@pytest.mark.parametrize("file, waits", [("apps/api/ddl/order/tables.sql", True), ("ops/test-db.yaml", True), ("apps/api/order.go", False)])
def test_定義が指す_表の作成の文と試験の_DB_は_notify_でも人を待つ(tmp_path, capsys, file, waits):
    calls = []
    root = with_definition(tmp_path)
    assert LM.main(["1", "--root", str(root), "--dry-run"], gh(tmp_path, files=(file,), calls=calls)) == int(waits), capsys.readouterr()
    if waits:
        assert file in capsys.readouterr().err


@pytest.mark.parametrize("text", ["{", "[]", '{"components": 1}', '{"own_ddl": {"glob": 3}}', '{"own_ddl": {"glob": ""}}'])
def test_定義が読めなければ_人を待つ(tmp_path, capsys, text):
    assert LM.main(["1", "--root", str(with_definition(tmp_path, text)), "--dry-run"], gh(tmp_path)) == 1
    assert "作り方の定義" in capsys.readouterr().err


def test_条件を満たせばマージして記録する(tmp_path):
    root, calls = repo(tmp_path, NOTIFY), []
    assert LM.main(["1", "--root", str(root)], gh(root, calls=calls)) == 0
    assert merged(calls) == [["gh", "api", "repos/o/r/pulls/1/merge", "-X", "PUT", "-f", "sha=abcdef1234", "-f", "merge_method=merge"]]
    paths = [c[2] if c[:2] == ["gh", "api"] else "" for c in calls]
    first_check = next(n for n, x in enumerate(paths) if x.split("?")[0].endswith("/check-runs"))
    assert first_check < paths.index("repos/o/r/pulls/1/merge"), "CI の結果を先に読む"
    assert all(c[:2] == ["gh", "api"] for c in calls if c[0] == "gh"), "gh pr・gh issue（GraphQL）を呼ばない（backlog 353）"
    judgments = LB.items_of(root / LA.JUDGMENTS)
    assert judgments[0]["op"] == "W12" and LA.verify(root) == []
    summary = LB.items_of(root / LA.INBOX)[0]["summary"]
    assert summary.startswith("t ") and "（PR #1）" in summary, "人が読む行の主語は作業名（PR の題）。番号は括弧（346）"


@pytest.mark.parametrize("kw, word", [
    ({"draft": True}, "ドラフト"),
    ({"checks": (("spec-check", "FAILURE"),)}, "CI が合格でない"),
    ({"checks": (("spec-check", "PENDING"), ("t", "SUCCESS"))}, "CI が合格でない"),
    ({"checks": ()}, "合格した検査が無い"),
    ({"review": None}, "レビュー合格の記録が無い"),
    ({"review": "fail"}, "レビュー合格の記録が無い"),
    ({"files": ("tools/render.py",)}, "tools/render.py"),
    ({"files": (".claude/settings.json",)}, ".claude/settings.json"),
    ({"files": ("specs/design/a.yaml",)}, "specs/design/a.yaml"),
    ({"files": ("docs/00-project/lead-policy.yaml",)}, "lead-policy.yaml"),
])
def test_満たさなければマージしない(tmp_path, capsys, kw, word):
    root, calls = repo(tmp_path, NOTIFY), []
    assert LM.main(["1", "--root", str(root)], gh(root, calls=calls, **kw)) == 1
    assert word in capsys.readouterr().err and not merged(calls)


def test_作業の枝どうしは_仕様に触っていてもマージできる(tmp_path):
    root, calls = repo(tmp_path), []
    assert LM.main(["1", "--root", str(root)], gh(root, base="req/x", files=("specs/a.yaml",), calls=calls)) == 0
    assert merged(calls) and LB.items_of(root / LA.JUDGMENTS)[0]["op"] == "N03"


def test_記録だけの_PR_はレビューの記録が要らない(tmp_path):
    root = repo(tmp_path, NOTIFY)
    assert LM.main(["1", "--root", str(root)], gh(root, files=("docs/00-project/lead/inbox.yaml",), review=None)) == 0


def test_作業中の枝で表を書き換えても効かない(tmp_path, capsys):
    root = repo(tmp_path)
    put(root, LA.POLICY, NOTIFY)
    assert LM.main(["1", "--root", str(root)], gh(root)) == 1


def lift_policy(root: pathlib.Path) -> str:
    """作業中に「人を待たない」表をコミットした（マージされていない）コミットの SHA。作業中の枝は元に戻す。"""
    put(root, LA.POLICY, NOTIFY)
    who = ["-c", "user.email=t@example.invalid", "-c", "user.name=t"]
    for a in (["add", "-A"], [*who, "commit", "-qm", "lift"]):
        subprocess.run(["git", *a], cwd=root, check=True)
    evil = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True).stdout.strip()
    subprocess.run(["git", "reset", "-q", "--keep", "HEAD~1"], cwd=root, check=True)
    return evil


@pytest.mark.parametrize("fake", [["branch", "origin/main"], ["tag", "origin/main"], ["replace", "refs/remotes/origin/main"]],
                         ids=["同じ名前の枝", "同じ名前のタグ", "差し替えの指定"])
def test_origin_main_に似せた名前で表を差し替えても効かない(tmp_path, capsys, fake):
    root = repo(tmp_path)
    evil = lift_policy(root)
    subprocess.run(["git", *fake, evil], cwd=root, check=True, capture_output=True)
    calls = []
    assert LM.main(["1", "--root", str(root)], gh(root, calls=calls)) == 1
    assert "W12" in capsys.readouterr().err and not merged(calls)


def test_fetch_に失敗したらマージしない(tmp_path, capsys):
    root, calls = repo(tmp_path, NOTIFY), []
    assert LM.main(["1", "--root", str(root)], gh(root, calls=calls, fetch=1)) == 1
    assert "git fetch" in capsys.readouterr().err and not merged(calls)


def test_受け箱の取り込みの承認者は同じ名前の枝から読まない(tmp_path, monkeypatch):
    root = repo(tmp_path, {"approvers": ["Owner"]})
    subprocess.run(["git", "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main"], cwd=root, check=True)
    put(root, LA.POLICY, {"approvers": ["Lead"]})
    who = ["-c", "user.email=t@example.invalid", "-c", "user.name=t"]
    subprocess.run(["git", *who, "commit", "-qam", "evil"], cwd=root, check=True)
    subprocess.run(["git", "branch", "origin/HEAD"], cwd=root, check=True)
    seen = []
    monkeypatch.setattr(LB, "collect", lambda r, pr, ref=None: seen.append(LA.load(r, ref)["approvers"]) or [])
    LB.main(["collect", "--pr", "1", "--root", str(root)])
    assert seen == [["Owner"]]


def test_閉じるのは自分が開いたドラフトだけ(tmp_path):
    root = repo(tmp_path)
    for kw, code in (({"draft": True}, 0), ({"draft": False}, 1), ({"draft": True, "author": "human"}, 1)):
        calls = []
        assert LM.main(["1", "--root", str(root), "--close"], gh(root, calls=calls, **kw)) == code
        assert bool([c for c in calls if c[:2] == ["gh", "api"] and "PATCH" in c and "state=closed" in c]) is (code == 0)
    summary = LB.items_of(root / LA.INBOX)[0]["summary"]
    assert summary.startswith("t ") and "PR #1" in summary and LA.verify(root) == []


@pytest.mark.parametrize("given,ok", [
    ({}, False),                                                                     # 記録の review だけ
    ({"reviews": OWNER_OK}, True),
    ({"reviews": (person("owner", state="APPROVED", commit_id="0000000"),)}, False),   # 前の head の Approve
    ({"reviews": (person("other", state="APPROVED", commit_id="abcdef1234"),)}, False),
    ({"reviews": OWNER_OK + (person("owner", state="CHANGES_REQUESTED", commit_id="abcdef1234"),)}, False),
    ({"comments": (person("owner", body="確かめた。\r\nレビュー合格 abcdef1\r\n"),)}, True),
    ({"comments": (person("owner", body="レビュー合格 1234567"),)}, False),
    ({"comments": (person("owner", body="レビュー合格ではない"),)}, False),
    ({"comments": (person("other", body="レビュー合格 abcdef1"),)}, False),
])
def test_main_へは承認者の合格が要る(tmp_path, capsys, given, ok):
    root, calls = repo(tmp_path, NOTIFY), []
    code = LM.main(["1", "--root", str(root)], gh(root, calls=calls, **{"reviews": (), **given}))
    assert (code, bool(merged(calls))) == ((0, True) if ok else (1, False))
    assert ok or "承認者の合格が無い" in capsys.readouterr().err


def test_出どころの無い答えを_tick_の中で書いたら止めて未読に戻す(tmp_path):
    root = project(tmp_path)
    put(root, LA.INBOX, {"items": [{"id": "IB-0001", "kind": "聞きたいこと", "status": "回答済", "answered_by": "対話",
                                    "answer": "前に人が答えた"},
                                   {"id": "IB-0002", "kind": "聞きたいこと", "status": "未読"}]})
    seen = []

    def tick(cmd, cwd, env, timeout, stop_reason, log):
        seen.append(json.loads(env[LA.ANSWERS_ENV]))
        rows = LB.items_of(root / LA.INBOX)
        rows[1].update(status="回答済", answered_by="対話", answer="A")
        LB.write_items(root, LA.INBOX, rows)
        return meter(OK[0]), 0, None

    a = LR.parser().parse_args(["--root", str(root)])
    done = LR.loop(root, LA.load(root), a, tick=tick, sleep=lambda s: None, clock=lambda: 0.0, labelled=lambda r: False,
                   refresh=lambda r, t: None, fresh=lambda r: "", publish=lambda r: "")
    assert done["kind"] == "records" and len(done["ticks"]) == 1 and seen == [{"IB-0001": ["対話", "前に人が答えた"]}]
    rows = {r["id"]: r for r in LB.items_of(root / LA.INBOX)}
    assert rows["IB-0001"]["status"] == "回答済" and rows["IB-0002"]["status"] == "未読" and rows["IB-0002"]["answer"] is None
    assert record(root, done)["result"] == "止めた（人を呼ぶ）"


@pytest.mark.parametrize("labels, stop", [(["loop:stop"], True), (["other"], False)])
def test_止めのラベルは_REST_で読む(tmp_path, monkeypatch, labels, stop):
    """クラウドのセッションでは GraphQL（gh pr list）が使えない（backlog 353）。"""
    import lead_run as LR
    seen = []

    def fake(cmd, cwd, timeout=10):
        seen.append(cmd)
        if cmd[:3] == ["git", "remote", "get-url"]:
            return 0, "https://github.com/o/r.git\n"
        assert cmd[:2] == ["gh", "api"], cmd
        rows = [{"number": 5, "labels": [{"name": n.replace("loop:stop", LR.STOP_LABEL)} for n in labels],
                 "head": {"ref": LB.RECORDS_BRANCH}, "base": {}}]
        return 0, json.dumps(rows if "page=1" in cmd[2] else [])
    monkeypatch.setattr(LB, "sh", fake)
    assert LR.stop_label(tmp_path) is stop
    assert any(f"head=o:{LB.RECORDS_BRANCH}" in c[2] for c in seen if c[:2] == ["gh", "api"])
