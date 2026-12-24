"""案件の CI のまとめ（tools/ci_result.py）。回すはずの job が 1 つでも成功していなければ、必須の検査 test を落とす。"""
import json

import pytest

import ci_result as R


def needs(plan="success", tools="success", app="success", count="4") -> dict:
    return {"plan": {"result": plan, "outputs": {"count": count, "scope": "full"}}, "tools": {"result": tools, "outputs": {}},
            "app": {"result": app, "outputs": {}}}


def test_全部成功なら合格():
    assert R.judge(needs()) == []


@pytest.mark.parametrize("job", ["plan", "tools", "app"])
@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped", "", "知らない値"])
def test_どれか_1_つでも成功でなければ落ちる(job, result):
    errors = R.judge(needs(**{job: result}))
    assert len(errors) == 1 and job in errors[0]


@pytest.mark.parametrize("job", ["plan", "tools", "app"])
def test_結果の無い_job_があれば落ちる(job):
    data = needs()
    del data[job]
    assert any(job in e for e in R.judge(data))


def test_道具の試験を飛ばしてよいのは_範囲の判定が_0_組と言ったときだけ():
    assert R.judge(needs(tools="skipped", count="0")) == []
    for count in ("4", "1", "", None):
        assert R.judge(needs(tools="skipped", count=count))
    assert R.judge(needs(plan="failure", tools="skipped", count="0"))      # 判定が落ちていれば、0 組も信じない
    assert R.judge(needs(tools="skipped", app="skipped", count="0"))       # 案件のテストはいつも要る
    assert R.judge(needs(tools="failure", count="0"))


def test_後から足した_job_も落ちれば落ちる():
    assert R.judge({**needs(), "lint": {"result": "failure", "outputs": {}}})


JOBS = {"jobs": [
    {"name": "plan", "conclusion": "success", "started_at": "2026-12-25T00:00:00Z", "completed_at": "2026-12-25T00:00:10Z", "steps": []},
    {"name": "tools (1)", "conclusion": "success", "started_at": "2026-12-25T00:00:20Z", "completed_at": "2026-12-25T00:07:50Z", "steps": []},
    {"name": "tools (2)", "conclusion": "cancelled", "started_at": "2026-12-25T00:00:20Z", "completed_at": "2026-12-25T00:30:25Z",
     "steps": [{"name": "用意", "conclusion": "success"}, {"name": "道具の試験", "conclusion": "cancelled"}]},
    {"name": "app", "conclusion": "cancelled", "started_at": "2026-12-25T00:00:20Z", "completed_at": "2026-12-25T00:02:20Z", "steps": []},
    {"name": "test", "conclusion": None, "started_at": "2026-12-25T00:31:00Z", "completed_at": None, "steps": []},
]}
LIMITS = {"plan": 5, "tools": 30, "app": 30}


def test_要約は組ごとの結果と時間を出し_時間切れとほかの打ち切りを分ける():
    rows = {line.split("|")[1].strip(): line for line in R.table(JOBS["jobs"], LIMITS) if line.startswith("| ")}
    assert "成功" in rows["tools (1)"] and "7 分 30 秒" in rows["tools (1)"]
    assert "時間切れ" in rows["tools (2)"] and "30 分" in rows["tools (2)"] and "道具の試験" in rows["tools (2)"]
    assert "打ち切り" in rows["app"] and "時間切れ" not in rows["app"]
    assert "test" not in rows                                              # まとめ自身は出さない


def run(monkeypatch, tmp_path, data, jobs) -> tuple[int, str]:
    summary, file = tmp_path / "summary.md", tmp_path / "jobs.json"
    if jobs is not None:
        file.write_text(jobs, encoding="utf-8")
    monkeypatch.setenv("NEEDS", json.dumps(data))
    monkeypatch.setenv("LIMITS", json.dumps(LIMITS))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    return R.main(["--jobs", str(file)]), summary.read_text(encoding="utf-8")


def test_終了コードと要約(monkeypatch, tmp_path, capsys):
    code, text = run(monkeypatch, tmp_path, needs(tools="cancelled", app="cancelled"), json.dumps(JOBS))
    assert code == 1 and "時間切れ" in text and "tools (2)" in text and "不合格" in text
    assert "::error" in capsys.readouterr().out
    (tmp_path / "summary.md").unlink()
    code, text = run(monkeypatch, tmp_path, needs(), json.dumps(JOBS))
    assert code == 0 and "不合格" not in text


@pytest.mark.parametrize("jobs", [None, "", "{}", "Not Found"])
def test_時間の記録が読めなくても_合否は変わらず_読めなかったと書く(monkeypatch, tmp_path, jobs):
    code, text = run(monkeypatch, tmp_path, needs(), jobs)
    assert code == 0 and "読めなかった" in text
    (tmp_path / "summary.md").unlink()
    assert run(monkeypatch, tmp_path, needs(tools="cancelled"), jobs)[0] == 1


@pytest.mark.parametrize("value", [None, "", "[]", "{}"])
def test_結果を受け取れなければ落ちる(monkeypatch, tmp_path, value):
    if value is None:
        monkeypatch.delenv("NEEDS", raising=False)
    else:
        monkeypatch.setenv("NEEDS", value)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    assert R.main(["--jobs", str(tmp_path / "none.json")]) == 1
