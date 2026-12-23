"""案件へ配る CI（payload/.github/workflows）の形を守るテスト。必須の検査の名前・どの PR でも結果が返ること・時間の上限。"""
from __future__ import annotations

import importlib.util
import pathlib

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((ROOT / "payload/.github/workflows").glob("*.yml"))


def load(name: str) -> dict:
    wf = yaml.safe_load((ROOT / "payload/.github/workflows" / name).read_text(encoding="utf-8"))
    wf["on"] = wf.pop(True, wf.get("on"))   # YAML 1.1 では on が真偽値になる
    return wf


@pytest.mark.parametrize("name, job", [("ci.yml", "test"), ("spec-check.yml", "spec-check")])
def test_必須の検査は_どの_PR_でも必ず結果を返す(name, job):
    wf = load(name)
    on = wf["on"]["pull_request"] or {}
    assert not set(on) & {"paths", "paths-ignore", "branches", "branches-ignore"}
    assert job in wf["jobs"] and not set(wf["jobs"][job]) & {"if", "name", "needs", "strategy"}


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_全部の_job_に時間の上限がある(path):
    jobs = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]
    assert not [k for k, j in jobs.items() if not j.get("timeout-minutes")]


def test_CI_のテストは範囲を道具に聞き_飛んだ理由と時間を出し_案件のテストは全部回す():
    job = load("ci.yml")["jobs"]["test"]
    assert job["timeout-minutes"] == 30
    steps = {s.get("name") or s.get("uses") or s.get("run"): s for s in job["steps"]}
    assert steps["actions/checkout@v4"]["with"]["fetch-depth"] == 0
    step = steps["テスト"]
    assert step["env"] == {"CI_SCOPE": "auto"}                  # ${{ }} を使わない（汎用版の E2E が run をそのまま回せる）
    run = step["run"]
    assert "${{" not in run and "tools/ci_scope.py" in run
    assert run.count("-rs") == 2 and run.count("--durations=0") == 2
    assert "pytest -q -rs -n auto --dist loadfile --durations=0 --durations-min=1 tests/tools $args" in run
    assert "--ignore=tests/tools || [ $? -eq 5 ]" in run        # 案件のテストは並べずに全部（無ければ 5）
    assert any("spec_check.py --build" in s.get("run", "") for s in job["steps"])


def test_必須の検査の_job_は_PostgreSQL_17_を立てて接続先を_PG_の環境変数で渡し_e2e_を飛ばす():
    job = load("ci.yml")["jobs"]["test"]
    db = job["services"]["db"]
    assert db["image"] == "postgres:17" and db["ports"] == ["5432:5432"] and "pg_isready" in db["options"]
    env = job["env"]
    assert env["PGHOST"] == "127.0.0.1" and env["PGPORT"] == "5432" and env["CI_SKIP_E2E"] == "1"
    assert (env["PGUSER"], env["PGPASSWORD"], env["PGDATABASE"]) == tuple(
        db["env"][k] for k in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB"))
    assert "secrets." not in yaml.safe_dump(job)              # パスワードは CI の中だけの値
    names = [s.get("name") for s in job["steps"]]
    assert names.index("DB に表を作る") < names.index("テスト")
    run = job["steps"][names.index("DB に表を作る")]["run"]
    # PGHOST の無い所（汎用版の E2E が run を手元で回すとき）では何もしない
    assert "${PGHOST:-}" in run and "-f db/schema.sql" in run and "ON_ERROR_STOP=1" in run and "${{" not in run


def test_visual_check_の_workflow_は_PR_で絞り_60_分で_打ち切りを_PR_に書く():
    wf = load("visual-check.yml")
    job = wf["jobs"]["shot"]
    assert job["timeout-minutes"] == 60 and job["strategy"]["fail-fast"] is False
    steps = {s.get("name") or s.get("uses"): s for s in job["steps"]}
    assert steps["actions/checkout@v4"]["with"]["fetch-depth"] == 2
    run = steps["見かけの検査"]["run"]
    assert "--changed-from HEAD^1" in run and "--all" in run and ".exit" in run
    assert "--kind ${{ matrix.kinds }}" in run and "--shard ${{ matrix.shard }}" in run
    total = wf["jobs"]["visual-check"]
    assert total["needs"] == "shot" and total["if"] == "always()" and total["timeout-minutes"] <= 10
    steps = {s.get("name") or s.get("uses"): s for s in total["steps"]}
    post = steps["結果を PR に書く"]
    assert "always()" in post["if"] and "打ち切り" in post["run"] and ".exit" in post["run"] and "^致命" in post["run"]
    groups = [g["group"] for g in job["strategy"]["matrix"]["include"]]
    assert "for group in " + " ".join(groups) + "; do" in post["run"]          # 組が 1 つ欠けても打ち切りとして書く
    for group in groups:
        assert f"`visual-check-{group}\\`" in post["run"]                      # PNG の置き場所を全部書く
    last = total["steps"][-1]
    assert last["env"]["SHOT"] == "${{ needs.shot.result }}" and 'test "$SHOT" = success' in last["run"]


def test_visual_check_の組は全部の形式を_1_回ずつ見て_xlsx_は_3_つに分ける():
    spec = importlib.util.spec_from_file_location("visual_check", ROOT / "payload/tools/visual_check.py")
    V = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(V)
    groups = load("visual-check.yml")["jobs"]["shot"]["strategy"]["matrix"]["include"]
    assert [g["group"] for g in groups] == ["xlsx-1", "xlsx-2", "xlsx-3", "pptx", "html"]
    shards: dict[str, list[str]] = {}
    for g in groups:
        for kind in g["kinds"].split():
            shards.setdefault(kind, []).append(g["shard"])
    assert sorted(shards) == sorted(set(V.KINDS.values()))
    for kind, got in shards.items():
        assert got == [f"{i}/{len(got)}" for i in range(1, len(got) + 1)], kind   # 抜けも重なりも無い
    assert len(shards["xlsx"]) == 3


def test_HARNESS_に_CI_の範囲と_full_test_と_e2e_が飛ぶことを書く():
    """案件の側の AI が最初に読むのは HARNESS.md（rules/testing.md は tests の下を触るときにしか読まれない）。道具の条件と文を合わせる。"""
    spec = importlib.util.spec_from_file_location("ci_scope", ROOT / "payload/tools/ci_scope.py")
    ci_scope = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ci_scope)
    text = (ROOT / "payload/.claude/HARNESS.md").read_text(encoding="utf-8")
    section = text.split("### 案件の CI", 1)[1].split("\n## ", 1)[0]
    for word in (ci_scope.SYNC_PREFIX, *ci_scope.FULL_LABELS, "`test`", "`spec-check`", "`visual-check`", "@e2e", "tests/e2e/"):
        assert word in section, word


def test_案件の_CI_が全部を回す同期の枝の名前は_sync_projects_の切る枝と同じ():
    spec = importlib.util.spec_from_file_location("ci_scope", ROOT / "payload/tools/ci_scope.py")
    ci_scope = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ci_scope)
    assert f'branch = f"{ci_scope.SYNC_PREFIX}{{' in (ROOT / "bin/sync_projects.py").read_text(encoding="utf-8")
