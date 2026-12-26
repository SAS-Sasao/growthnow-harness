"""毎晩の CI で道具の試験の全件を回すか飛ばすか（tools/nightly_plan.py）。飛ばすのは、main が前に全件へ合格した晩から
変わっていないときだけ。少しでも分からなければ回す。GitHub の API の返しは作り物で、gh の呼び出しの代わりに渡す。"""
import datetime
import json

import pytest

import nightly_plan as P

SHA = "a" * 40
OLD = "b" * 40
NOW = datetime.datetime(2026, 1, 20, 18, 30, tzinfo=datetime.timezone.utc)
SHARDS = 6


def env(**kw) -> dict:
    return {"GITHUB_EVENT_NAME": "schedule", "GITHUB_REPOSITORY": "o/r", "GITHUB_SHA": SHA, "GITHUB_RUN_ID": "100",
            "GITHUB_RUN_NUMBER": "50", "GITHUB_RUN_ATTEMPT": "1", "GITHUB_REF_NAME": "main", **kw}


def night(number=49, days=1, sha=SHA, conclusion="success", status="completed") -> dict:
    at = NOW - datetime.timedelta(days=days)
    return {"id": number + 50, "run_number": number, "status": status, "conclusion": conclusion, "head_sha": sha,
            "created_at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), "html_url": f"https://example.invalid/runs/{number + 50}"}


def tool_jobs(*results) -> list[dict]:
    results = results or ("success",) * SHARDS
    other = [{"name": "nightly (原本の検査)", "conclusion": "success"}, {"name": "nightly (回すかの判定)", "conclusion": "success"}]
    return other + [{"name": f"nightly (道具 {i})", "conclusion": r} for i, r in enumerate(results, 1)]


SKIPPED = [{"name": "nightly (道具 ${{ matrix.shard }})", "conclusion": "skipped"}]


class Api:
    """gh api の代わり。呼ばれた path を控える。runs と jobs は、値・例外の代わりの (終了コード, 出力)・None（起動できない）。"""

    def __init__(self, runs, jobs=None):
        self.runs, self.jobs, self.paths = runs, jobs or {}, []

    def __call__(self, cmd, cwd, timeout=60):
        assert cmd[:2] == ["gh", "api"] and len(cmd) == 3, cmd   # 読むだけ（GET）
        path = cmd[2]
        self.paths.append(path)
        if "/jobs" in path:
            got = self.jobs.get(int(path.split("/runs/")[1].split("/")[0]), tool_jobs())
            return got if isinstance(got, tuple) or got is None else (0, json.dumps({"jobs": got}))
        if isinstance(self.runs, tuple) or self.runs is None:
            return self.runs
        return 0, json.dumps({"workflow_runs": self.runs})


def decide(api, **kw):
    return P.decide(env(**kw), "nightly.yml", SHARDS, run=api, now=NOW)


def test_前の晩に全件へ合格した版のままなら飛ばし_版と日と実行を出す():
    api = Api([night()])
    action, why = decide(api)
    assert action == "skip"
    assert "前に合格した版と同じなので飛ばした" in why and SHA[:7] in why and "2026-01-20" in why   # 1/19 18:30 UTC は JST で 1/20
    assert "https://example.invalid/runs/99" in why
    assert api.paths == ["repos/o/r/actions/workflows/nightly.yml/runs?branch=main&per_page=30",
                         "repos/o/r/actions/runs/99/jobs?per_page=100"]


def test_飛ばした晩が続いても_その前の全件の合格までたどる():
    api = Api([night(49, 1), night(48, 2), night(47, 3)], {99: SKIPPED, 98: SKIPPED})
    action, why = decide(api)
    assert action == "skip" and "https://example.invalid/runs/97" in why


def test_飛ばした_job_が一覧に出なくても_全件の合格の記録とは数えない():
    api = Api([night(49, 1), night(48, 2)], {99: tool_jobs()[:2], 98: tool_jobs()})
    action, why = decide(api)
    assert action == "skip" and "runs/98" in why


def test_手で起動した_main_の実行の合格も記録になる():
    assert decide(Api([{**night(), "event": "workflow_dispatch"}]))[0] == "skip"


def test_自分と後から始まった実行は見ない():
    api = Api([night(51, 0, OLD, "failure"), {**night(50, 0, conclusion=None, status="in_progress"), "id": 100}, night(49)])
    assert decide(api)[0] == "skip"


@pytest.mark.parametrize("kw, word", [
    ({"GITHUB_EVENT_NAME": "workflow_dispatch"}, "手で起動"),
    ({"GITHUB_EVENT_NAME": ""}, "手で起動"),
    ({"GITHUB_RUN_ATTEMPT": "2"}, "回し直し"),
])
def test_人が起動したときは_記録を読まずに必ず回す(kw, word):
    api = Api([night()])
    action, why = decide(api, **kw)
    assert action == "run" and word in why and api.paths == []


@pytest.mark.parametrize("runs, word", [
    ([], "記録が無い"),
    ([night(conclusion="failure"), night(48, 2)], "合格していない"),
    ([night(conclusion="cancelled"), night(48, 2)], "合格していない"),
    ([night(conclusion="timed_out"), night(48, 2)], "合格していない"),
    ([night(conclusion=None, status="in_progress"), night(48, 2)], "合格していない"),
    ([night(sha=OLD), night(48, 2)], "版が変わった"),
])
def test_前の晩が成功でない_記録が無い_版が違うときは回す(runs, word):
    action, why = decide(Api(runs))
    assert action == "run" and word in why, why


@pytest.mark.parametrize("older", [night(48, 2, OLD), night(48, 2, conclusion="failure")])
def test_飛ばした晩の前が_別の版か失敗なら回す(older):
    assert decide(Api([night(49), older], {99: SKIPPED}))[0] == "run"


def test_飛ばした晩しか残っていなければ回す():
    action, why = decide(Api([night(49), night(48, 2)], {99: SKIPPED, 98: SKIPPED}))
    assert action == "run" and "記録が無い" in why


@pytest.mark.parametrize("jobs", [
    tool_jobs(*["success"] * 5),                        # 組が足りない
    tool_jobs(*["success"] * 5, "skipped"),
    tool_jobs(*["success"] * 5, "cancelled"),
    tool_jobs(*["success"] * 5, "failure"),
    tool_jobs(*["success"] * 5, None),
])
def test_前の実行の組が全部そろって合格していなければ回す(jobs):
    action, why = decide(Api([night(49), night(48, 2)], {99: jobs}))
    assert action == "run" and "そろって合格していない" in why


@pytest.mark.parametrize("days, action", [(1, "skip"), (6, "skip"), (6.6, "run"), (7, "run"), (30, "run")])
def test_版が同じでも_全件の合格から_1_週間たてば回し直す(days, action):
    """実行環境（ubuntu-latest・uv）や日付で結果が変わる分は、版が同じでも週に 1 回は見る。"""
    got, why = decide(Api([night(49, days)]))
    assert got == action, why


@pytest.mark.parametrize("api", [
    Api((1, "HTTP 403: Resource not accessible by integration")),
    Api((0, "これは JSON でない")),
    Api(None),                                                      # gh が起動できない・時間切れ
    Api((0, "")),
    Api((0, json.dumps({"message": "Not Found"}))),
    Api((0, json.dumps({"workflow_runs": [{"id": 1}]}))),           # 項目が欠けている
    Api([night()], {99: (1, "HTTP 502")}),
    Api([night()], {99: (0, json.dumps({"total_count": 0}))}),
    Api([{**night(), "created_at": "きのう"}]),
], ids=["403", "not-json", "no-gh", "empty", "no-key", "missing-fields", "jobs-502", "jobs-no-key", "bad-date"])
def test_GitHub_の記録が読めなければ回す(api):
    action, why = decide(api)
    assert action == "run" and "読めない" in why, why


@pytest.mark.parametrize("name", ["GITHUB_REPOSITORY", "GITHUB_SHA", "GITHUB_RUN_NUMBER", "GITHUB_REF_NAME"])
def test_実行の情報が無ければ回す(name):
    given = env()
    del given[name]
    assert P.decide(given, "nightly.yml", SHARDS, run=Api([night()]), now=NOW)[0] == "run"


def run_main(monkeypatch, tmp_path, api, **kw) -> tuple[int, str, str]:
    out, summary = tmp_path / "output", tmp_path / "summary.md"
    for name, value in {**env(**kw), "GITHUB_OUTPUT": str(out), "GITHUB_STEP_SUMMARY": str(summary)}.items():
        monkeypatch.setenv(name, value)
    code = P.main(["--workflow", "nightly.yml", "--shards", str(SHARDS)], run=api, now=NOW)
    return code, out.read_text(encoding="utf-8"), summary.read_text(encoding="utf-8")


def test_飛ばすときは出力に_skip_と書き_要約に理由を出す(monkeypatch, tmp_path, capsys):
    code, out, summary = run_main(monkeypatch, tmp_path, Api([night()]))
    assert code == 0 and out == "tools=skip\n"
    assert "前に合格した版と同じなので飛ばした" in summary and SHA[:7] in summary
    assert "::warning" not in capsys.readouterr().out


def test_回すときは出力に_run_と書き_要約に理由を出す(monkeypatch, tmp_path):
    code, out, summary = run_main(monkeypatch, tmp_path, Api([night(sha=OLD)]))
    assert code == 0 and out == "tools=run\n" and "版が変わった" in summary


def test_記録が読めなかったことは_警告にも出す(monkeypatch, tmp_path, capsys):
    code, out, _ = run_main(monkeypatch, tmp_path, Api((1, "HTTP 403")))
    assert code == 0 and out == "tools=run\n"
    assert "::warning" in capsys.readouterr().out
