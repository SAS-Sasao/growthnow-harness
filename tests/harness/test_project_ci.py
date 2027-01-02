"""案件へ配る CI（payload/.github/workflows）の形を守るテスト。必須の検査の名前・どの PR でも結果が返ること・時間の上限。"""
from __future__ import annotations

import copy
import importlib.util
import json
import os
import re
import subprocess
import pathlib

import pytest
import workflow_masks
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
    j = wf["jobs"][job]
    assert not set(j) & {"name", "strategy"}                    # 名前が変わると、枝の保護の必須の検査が永久に待つ
    if "needs" in j:                                            # 前の job が落ちても飛ばされず、必ず結果を返す
        assert j["if"] == "always()"
    else:
        assert "if" not in j


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_全部の_job_に時間の上限がある(path):
    jobs = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]
    assert not [k for k, j in jobs.items() if not j.get("timeout-minutes")]


def runs(job: dict) -> str:
    return "\n".join(s.get("run", "") for s in job["steps"])


def test_CI_は範囲と組の数を道具に聞き_道具の試験を組に分けて同時に回す():
    jobs = load("ci.yml")["jobs"]
    plan, tools = jobs["plan"], jobs["tools"]
    assert plan["steps"][0]["with"]["fetch-depth"] == 0         # 変わったファイルを base と比べる
    step = next(s for s in plan["steps"] if s.get("id") == "plan")
    assert step["env"] == {"CI_SCOPE": "auto"} and "tools/ci_shard.py --plan --under tests/tools" in step["run"]
    assert plan["outputs"] == {**{k: f"${{{{ steps.plan.outputs.{k} }}}}" for k in ("scope", "count", "shards")}, "parts": "${{ steps.parts.outputs.parts }}"}
    assert tools["needs"] == "plan" and "if" not in tools         # 道具の試験を飛ばしてよい PR は無い
    assert tools["strategy"] == {"fail-fast": False, "matrix": {"shard": "${{ fromJSON(needs.plan.outputs.shards) }}"}}
    assert tools["env"] == {"SHARD": "${{ matrix.shard }}", "SHARDS": "${{ needs.plan.outputs.count }}",
                            "SCOPE": "${{ needs.plan.outputs.scope }}", "CI_SKIP_E2E": "1"}
    run = runs(tools)
    # ${{ }} を run に使わない。環境変数が無い所（汎用版の E2E が run をそのまま回す）では、全部を 1 組で回す
    assert "${{" not in run
    assert 'tools/ci_shard.py "${SHARD:-1}" "${SHARDS:-1}" --under tests/tools --scope "${SCOPE:-full}"' in run
    assert "-rfEs" in run and "--durations=0" in run and "$files" in run
    # auto は物理コアの数（GitHub の 4 vCPU では 2）になり、loadfile は重いファイル 1 本が最後に残る
    assert "-n logical --dist worksteal" in run


def test_案件のテストは道具の試験を待たず_いつも全部を回す():
    app = load("ci.yml")["jobs"]["app"]
    assert not set(app) & {"needs", "if", "strategy"}           # 道具の試験が落ちても・遅くても回る（backlog 270）
    assert app["steps"][0]["with"]["fetch-depth"] == 0
    run = runs(app)
    assert "--ignore=tests/tools || [ $? -eq 5 ]" in run        # 並べずに全部（案件のテストが無ければ 5）
    assert "-rfEs" in run and "--durations=0" in run
    for tool in ("spec_check.py --build", "test_lock.py check --base", "loop_check.py --base"):
        assert tool in run, tool


def test_作り方の定義の部品ごとに_用意_点検_試験_生成物_赤の見直しを別の実行環境で回す():
    """部品の無い案件でも「-」の 1 組が回って合格する。組が 0 個だと job が飛び、まとめの「飛ばしは不合格」と食い違う。"""
    jobs = load("ci.yml")["jobs"]
    (plan,) = [s for s in jobs["plan"]["steps"] if s.get("id") == "parts"]
    assert "tools/stacks/parts.py list" in plan["run"] and "--base" in plan["run"] and "pipefail" in plan["run"] and "if" not in plan       # 定義が使えないときは、部品が無いと読まずに落ちる
    job = jobs["parts"]
    assert job["needs"] == "plan" and "if" not in job
    assert job["strategy"] == {"fail-fast": False, "matrix": {"part": "${{ fromJSON(needs.plan.outputs.parts) }}"}}
    assert job["env"] == {"PART": "${{ matrix.part }}"} and job["steps"][0]["with"]["fetch-depth"] == 0
    assert "${{" not in runs(job) and "services" not in job                # DB は部品の定義が起こす。同じ番号の DB を並べない
    want = [f'tools/stacks/parts.py {c} "$PART"' for c in ("prepare", "lint", "test", "generate", "replay")]
    at = [next(i for i, s in enumerate(job["steps"]) if w in s.get("run", "")) for w in want]
    assert at == sorted(at) and len(set(at)) == len(at)
    for i in at[1:4]:                                            # 点検が落ちても、試験の結果を見る。用意が落ちたら、どれも走らせない
        assert i == at[4] or job["steps"][i].get("if") in (None, "${{ !cancelled() && steps.prepare.outcome == 'success' }}")
    assert job["steps"][at[4]]["if"] == "${{ !cancelled() && steps.prepare.outcome == 'success' && github.event_name == 'pull_request' }}"


def test_案件のテストの前に_定義の照らしと部品の用意をする():
    """シナリオは部品を外から叩くので、案件のテストの実行環境にも部品の道具が要る。"""
    steps = load("ci.yml")["jobs"]["app"]["steps"]
    at = lambda word: next(i for i, s in enumerate(steps) if word in s.get("run", ""))  # noqa: E731
    assert at("tools/stacks/parts.py prepare --all") < at("uv run pytest")
    # 部品の DB のつなぐ先を、後の段（db/schema.sql の流し込みと、同梱の部品の試験）に渡さない。シナリオの部品は、自分で道具に聞く
    assert steps[at("tools/stacks/parts.py prepare --all")]["run"].startswith("GITHUB_ENV= ")
    assert "tools/stacks/stack.py check" in runs({"steps": steps}) and "pull_request" not in steps[at("tools/stacks/stack.py check")].get("if", "")


BASE_IF_PR = "${{ github.event_name == 'pull_request' && '--base FETCH_HEAD' || '' }}"   # PR のときだけ、比べる元を渡す式（PR でなくても段は回す）


@pytest.mark.parametrize("name, job, first, count", [
    ("ci.yml", "app", "tools/stacks/stack.py check", 10), ("ci.yml", "web", "npm run typecheck", 2), ("ci.yml", "parts", "parts.py prepare", 5),
    ("spec-check.yml", "spec-check", "change_log.py guard", 7), ("nightly.yml", "checks", "tools/spec_check.py", 4)])
def test_前の検査が落ちても_後の検査を全部回し_job_は赤のまま(name, job, first, count):
    """1 つ直すたびに次の違反が見つかると、回し直しが段の数だけ要る。用意（道具を入れる段）が落ちたときだけ飛ばす。"""
    data = load(name)["jobs"][job]
    steps = data["steps"]
    checks = steps[next(i for i, s in enumerate(steps) if first in s.get("run", "")):]
    assert len(checks) == count                                                          # 段を足したら、ここと条件を見直す
    for s in checks[1:]:                                                                 # 条件は、許した文との一致で見る。足すと、いつも飛ぶ段や、片方の起動だけの段が作れる
        only = [" && github.event_name == 'pull_request'"] if re.search("FETCH_HEAD|--base", s["run"].replace(BASE_IF_PR, "")) and "parts.py test" not in s["run"] else [""]
        assert s.get("if") in [f"${{{{ !cancelled(){x}{y} }}}}" for x in ("", *(f" && steps.{i}.outcome == 'success'" for i in ("ready", "prepare"))) for y in only] \
            + ["always()"] * (name == "spec-check.yml" and "report.md" in s["run"] and re.findall(r"tools/\S+", s["run"]) in ([], ["tools/work_overlap.py"], ["tools/fit_comment.py"])), s.get("name")
    for s in checks:                                                                     # 長さを収める道具が動かなくても（用意が落ちた時も）、結果は PR に書く
        assert "tools/fit_comment.py" not in s["run"] or re.search(r'tools/fit_comment\.py .*\|\| head -c "\$max" full\.md', s["run"]), s.get("name")
    # GitHub は、落ちた段が 1 つでもあれば job を不合格にする。それを消す書き方が無いことを見る
    assert "continue-on-error" not in data and not [s for s in steps if "continue-on-error" in s]
    for s in checks:                                                                     # 失敗を飲む書き方。許すのは、試験が 0 件の終わりの値と、PR へ書く 2 通り目と、知らせるだけの「重なり」の断りだけ
        left = s["run"].replace(BASE_IF_PR, "").replace("|| [ $? -eq 5 ]", "").replace('tools/work_overlap.py pr "$N" --base "$BASE" || echo "ほかの作業との重なり: 確かめていません', "", 1)
        assert not re.search(r"\|\||&&\s*false|;\s*(true|:)\s*$|set \+e", left if "gh pr comment" not in left else ""), s.get("name")
    ready = {m for s in checks for m in re.findall(r"steps\.(\w+)\.outcome", str(s.get("if", "")))}
    assert ready <= {s.get("id") for s in steps}                                          # 名前を書き間違えると、いつも飛ぶ


@pytest.mark.parametrize("name", sorted(p.name for p in (ROOT / "payload/.github/workflows").glob("*.yml")))
def test_赤の見直しと_比べる元を見る_job_は_履歴を全部取り出す(name):
    """浅い履歴では、範囲も、前に承認された入口も見つからない。"""
    for job, data in load(name)["jobs"].items():
        if re.search(r"parts\.py replay|loop_check\.py|test_lock\.py check --base", runs(data)):
            out = next(s for s in data["steps"] if "actions/checkout" in s.get("uses", ""))
            assert (out.get("with") or {}).get("fetch-depth") == 0, (name, job)


def test_部品の試験の段は_PR_では比べる元を渡す():
    step = next(s for s in load("ci.yml")["jobs"]["parts"]["steps"] if "parts.py test" in s.get("run", ""))
    assert 'base=(--base FETCH_HEAD)' in step["run"] and step["run"].rstrip().endswith('parts.py test "$PART" "${base[@]}"')


def test_毎晩の画面の試験は_利用者の_PC_と同じ言語_時刻_書体で回す():
    """日付の欄の並び・今日の日付・箱の高さが変わり、離れた所の試験が落ちる。案件の言語が違えば、リポジトリの変数で替える。"""
    job = load("nightly.yml")["jobs"]["screen"]
    assert job["env"] == {"LANGUAGE": "${{ vars.SCREEN_LANGUAGE || 'ja_JP:ja' }}", "TZ": "${{ vars.SCREEN_TZ || 'Asia/Tokyo' }}"}
    assert "bash tools/ci_apt.sh screen" in runs(job)
    sets = dict(re.findall(r"^  (\w+)\) pkgs=\((.*?)\)", (ROOT / "payload/tools/ci_apt.sh").read_text(encoding="utf-8"), re.M))
    assert {"fonts-noto-cjk", "fonts-morisawa-bizud-gothic"} <= set(sets["screen"].split())
    assert sets["fonts"] == "fonts-noto-cjk"                                              # 文書の見た目の検査の書体は変えない


def test_毎晩_作り方の定義の部品の試験も全部回す():
    (step,) = [s for s in load("nightly.yml")["jobs"]["checks"]["steps"] if "tools/stacks/parts.py" in s.get("run", "")]
    assert "parts.py prepare --all" in step["run"] and "parts.py test --all" in step["run"] and "!cancelled()" in step["if"]


def test_まとめの_job_は_全部の_job_の結果を道具に渡し_時間の上限も同じ値を渡す():
    wf = load("ci.yml")
    jobs, total = wf["jobs"], wf["jobs"]["test"]
    assert sorted(total["needs"]) == sorted(set(jobs) - {"test"})   # job を足して needs に入れ忘れると、落ちても緑になる
    assert total["if"] == "always()" and total["permissions"] == {"contents": "read", "actions": "read"}
    step = next(s for s in total["steps"] if "tools/ci_result.py" in s.get("run", ""))
    assert step["env"]["NEEDS"] == "${{ toJSON(needs) }}" and "if" not in step and "continue-on-error" not in step
    usual = lambda v: int(v) if str(v).isdigit() else json.loads(re.sub(r"\$\{\{ (?:fromJSON\()?vars\.CONFORM_MINUTES \|\| '(\d+)'\)? \}\}", r"\1", v))  # noqa: E731  案件の変数を決めていない時の値
    limits = {k: usual(j["timeout-minutes"]) for k, j in jobs.items()}
    assert usual(step["env"]["LIMITS"]) == {k: n for k, n in limits.items() if k != "test"}
    assert max(limits.values()) <= 30                               # 上限を延ばして直したことにしない
    assert [k for k, j in jobs.items() if not isinstance(j["timeout-minutes"], int)] == ["conform"]      # 案件が延ばせるのは、技術の速さで決まる適合の試しだけ


def test_まとめの道具が壊れても_前の_job_が成功でなければ_test_は落ちる():
    """合否を決める道具も PR で変えられる。道具を使わない段が、同じ結果を別に見る。"""
    steps = load("ci.yml")["jobs"]["test"]["steps"]
    (guard,) = [s for s in steps if "contains(needs.*.result" in str(s.get("if", ""))]
    assert guard["if"].startswith("always() && (") and "||" in guard["if"]     # まとめの段が落ちても・通っても回る
    for result in ("failure", "cancelled", "skipped"):
        assert f"contains(needs.*.result, '{result}')" in guard["if"], result
    assert guard["run"].splitlines()[-1] == "exit 1" and "tools/" not in guard["run"] and set(guard) == {"name", "if", "env", "run"}
    assert guard["env"] == {"RESULTS": "${{ join(needs.*.result, ' ') }}"}      # 式があるので、手元で run を回す写しの E2E は拾わない


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_失敗を握りつぶす書き方が無い(path):
    assert workflow_masks.masks(path.name, load(path.name)) == []


def test_失敗を握りつぶすと見つかる():
    """job・段の continue-on-error と、行の終わりの || true。CI の合否を決める所を 1 つずつ壊した見本。"""
    good = load("ci.yml")
    assert workflow_masks.masks("ci.yml", good) == []
    for job in ("tools", "app", "test"):
        bad = copy.deepcopy(good)
        bad["jobs"][job]["continue-on-error"] = True
        assert workflow_masks.masks("ci.yml", bad), job
        for i, step in enumerate(good["jobs"][job]["steps"]):
            bad = copy.deepcopy(good)
            bad["jobs"][job]["steps"][i]["continue-on-error"] = True
            assert workflow_masks.masks("ci.yml", bad), (job, i)
            for tail in (" || true", " ||true", " || :", " || exit 0"):
                if "run" in step:
                    bad = copy.deepcopy(good)
                    bad["jobs"][job]["steps"][i]["run"] = step["run"].rstrip() + tail
                    assert workflow_masks.masks("ci.yml", bad), (job, i, tail)


def test_握りつぶしを許す一覧は_今ある行だけを_理由つきで挙げる():
    texts = {p.name: p.read_text(encoding="utf-8") for p in [*WORKFLOWS, *(ROOT / ".github/workflows").glob("*.yml")]}
    for (name, part), why in workflow_masks.ALLOWED.items():
        assert part in texts.get(name, "") and why, f"{name} にもう無い。ALLOWED から消す: {part}"


def test_案件のテストの_job_は_PostgreSQL_17_を立てて接続先を_PG_の環境変数で渡し_e2e_を飛ばす():
    job = load("ci.yml")["jobs"]["app"]
    db = job["services"]["db"]
    assert db["image"] == "postgres:17" and db["ports"] == ["5432:5432"] and "pg_isready" in db["options"]
    env = job["env"]
    assert env["PGHOST"] == "127.0.0.1" and env["PGPORT"] == "5432" and env["CI_SKIP_E2E"] == "1"
    assert (env["PGUSER"], env["PGPASSWORD"], env["PGDATABASE"]) == tuple(
        db["env"][k] for k in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB"))
    assert "secrets." not in yaml.safe_dump(job)              # パスワードは CI の中だけの値
    names = [s.get("name") for s in job["steps"]]
    assert names.index("DB に表を作る") < names.index("案件のテスト")
    run = job["steps"][names.index("DB に表を作る")]["run"]
    # PGHOST の無い所（汎用版の E2E が run を手元で回すとき）では何もしない
    assert "${PGHOST:-}" in run and "-f db/schema.sql" in run and "ON_ERROR_STOP=1" in run and "${{" not in run


def visual_check():
    spec = importlib.util.spec_from_file_location("visual_check", ROOT / "payload/tools/visual_check.py")
    V = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(V)
    return V


def steps_of(job: dict) -> dict:
    return {s.get("name") or s.get("uses"): s for s in job["steps"]}


def test_visual_check_の_workflow_は_PR_で絞り_60_分で_打ち切りを_PR_に書く():
    wf = load("visual-check.yml")
    job = wf["jobs"]["shot"]
    assert job["timeout-minutes"] == 60 and job["strategy"]["fail-fast"] is False
    steps = steps_of(job)
    assert steps["actions/checkout@v4"]["with"]["fetch-depth"] == 2
    run = steps["見かけの検査"]["run"]
    assert "--changed-from HEAD^1" in run and "--all" in run and ".exit" in run
    assert "--kind ${{ matrix.kinds }}" in run and "--shard ${{ matrix.shard }}" in run and "--jobs" in run
    assert "--require-shots" in run                      # 撮れていないのに合格にしない
    total = wf["jobs"]["visual-check"]
    assert total["needs"] == ["plan", "shot"] and total["if"].startswith("always()") and total["timeout-minutes"] <= 10
    steps = steps_of(total)
    post = steps["結果を PR に書く"]
    assert "always()" in post["if"] and "打ち切り" in post["run"] and ".exit" in post["run"] and "^致命" in post["run"]
    for group, *_ in visual_check().GROUPS:
        assert group in post["run"]                     # 当たる文書が無くて回さなかった組も書く
    last = total["steps"][-1]
    assert last["env"]["PLAN"] == "${{ needs.plan.result }}" and last["env"]["SHOT"] == "${{ needs.shot.result }}"


def test_visual_check_は_当たる文書がある組だけを立て_道具を入れる段に時間の上限がある():
    wf = load("visual-check.yml")
    plan, shot = wf["jobs"]["plan"], wf["jobs"]["shot"]
    assert plan["timeout-minutes"] <= 25 and shot["needs"] == "plan"
    assert shot["strategy"]["matrix"] == "${{ fromJSON(needs.plan.outputs.matrix) }}"
    assert "needs.plan.outputs.count != '0'" in shot["if"]
    steps = steps_of(plan)
    assert "--plan" in steps["撮る組を決める"]["run"] and "--changed-from HEAD^1" in steps["撮る組を決める"]["run"]
    assert steps["actions/cache/restore@v4"]["with"]["path"] == steps["actions/cache/save@v4"]["with"]["path"] == "~/apt-visual"
    installs = [s for j in (plan, shot) for s in j["steps"] if "ci_apt.sh" in s.get("run", "")]
    assert len(installs) >= 2 and all(s.get("timeout-minutes") for s in installs)
    assert not [s for j in wf["jobs"].values() for s in j["steps"] if "apt-get" in s.get("run", "")]   # 入れ方は台本の 1 か所
    steps = steps_of(shot)
    assert steps["Chromium（Playwright）"]["if"] == "matrix.group == 'html'"   # 撮るのに要るのは HTML の組だけ
    assert "matrix.office && 'office' || 'fonts'" in steps["LibreOffice と日本語のフォント"]["env"]["SET"]
    on = wf["on"]
    assert on["schedule"] and on["push"]["branches"] == ["main"]     # main で道具の置き場を作り、PR が使う
    assert "tools/ci_apt.sh" in on["pull_request"]["paths"] and "tools/ci_apt.sh" in visual_check().FULL_WHEN
    assert "push" in shot["if"] and "schedule" not in shot["if"]     # 週 1 回は全部を撮る（描く環境の版の変化を拾う）
    assert "push" in wf["jobs"]["visual-check"]["if"] and "schedule" in wf["jobs"]["visual-check"]["if"]
    for step in ("actions/cache/restore@v4", "道具の置き場を作る（組が並んで同じものを取らないように、先に 1 回だけ取る）"):
        assert "github.event_name != 'pull_request'" in steps_of(plan)[step]["if"], step   # PR の範囲には置き場を保存しない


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


def test_週_1_回の全部撮りが落ちたら_Issue_を立てる():
    """schedule の回は書く先の PR が無い。赤くなるだけだと誰も気づかない。"""
    job = load("visual-check.yml")["jobs"]["weekly-report"]
    assert job["needs"] == ["plan", "shot"] and job["permissions"] == {"issues": "write"} and job["timeout-minutes"] <= 10
    for word in ("always()", "github.event_name == 'schedule'", "needs.plan.result != 'success'", "needs.shot.result"):
        assert word in job["if"], word
    run = job["steps"][-1]["run"]
    assert "set -euo pipefail" in run and "gh issue create" in run and "gh issue comment" in run and "--state open" in run
    assert "|| true" not in run and "2>/dev/null" not in run


def test_PR_で_画面のプログラムの型の確かめと組み立てをする():
    """画面を通す試験は PR では飛ぶ。型の誤りと組み立ての失敗だけは、PR で数分のうちに止める。"""
    job = load("ci.yml")["jobs"]["web"]
    assert not set(job) & {"needs", "if", "strategy"}           # ほかの job が落ちても、画面の無い案件でも、必ず結果を返す
    assert any("actions/setup-node" in s.get("uses", "") for s in job["steps"])
    run = runs(job)
    assert "src/web/package.json" in run and "npm ci" in run and "npm run typecheck" in run and "npm run build" in run


WEB_TEST = "src/web/shared/money.test.ts"
# npm の代わり。通るか落ちるかを決め、COLLECT=1 なら試験の中の throw の文で落ちる（試験が本当に走る形）
NPM = """#!/bin/sh
echo "npm $*"
[ "$COLLECT" = 1 ] && grep -rhoE 'throw new Error.*' --include='*.test.ts' . && exit 1
exit $NPM_CODE
"""


@pytest.mark.parametrize("files, npm_code, collect, code, word", [
    ({}, 0, 1, 0, "まだ無い"),                                                                      # 画面の無い案件
    ({"src/web/package.json": "{}"}, 0, 1, 0, "まだ無い"),                                           # 試験がまだ 1 本も無い
    ({"src/web/package.json": '{"scripts": {"test": "x"}}', WEB_TEST: ""}, 0, 1, 0, "npm test"),
    ({"src/web/package.json": '{"scripts": {"test": "x"}}', WEB_TEST: ""}, 1, 1, 1, "npm test"),      # 試験が落ちたら止まる
    ({"src/web/package.json": '{"scripts": {"test": "x"}}', WEB_TEST: ""}, 0, 0, 1, "走っていない"),  # 走らないのに通ったら止まる
    ({"src/web/package.json": "{}", WEB_TEST: ""}, 0, 1, 1, "scripts"),                              # 試験があるのに走らせ方が無い
    ({WEB_TEST: ""}, 0, 1, 1, "package.json"),
])
def test_PR_で_画面の単体の試験を回し_無ければ_まだ無いと出す(tmp_path, files, npm_code, collect, code, word):
    step = next(s for s in load("ci.yml")["jobs"]["web"]["steps"] if s.get("name") == "画面の単体の試験")
    assert step.get("if") == "${{ !cancelled() }}" and "continue-on-error" not in step and "${{" not in step["run"]   # 前の段が落ちても飛ばさない。ほかの条件は付けさせない
    tools = {f"tools/{n}": (ROOT / "payload/tools" / n).read_text(encoding="utf-8") for n in ("test_lock.py", "web_tests.py")}
    for rel, text in {**tools, **files}.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    npm = tmp_path / "bin/npm"
    npm.parent.mkdir()
    npm.write_text(NPM)
    npm.chmod(0o755)
    summary = tmp_path / "summary.md"
    got = subprocess.run(["bash", "-c", step["run"]], cwd=tmp_path, capture_output=True, text=True,
                         env={"PATH": f"{npm.parent}:{os.environ['PATH']}", "GITHUB_STEP_SUMMARY": str(summary),
                              "NPM_CODE": str(npm_code), "COLLECT": str(collect)})
    assert got.returncode == code, got.stdout + got.stderr
    assert word in got.stdout + got.stderr
    assert ("まだ無い" in word) == (summary.exists() and "まだ無い" in summary.read_text(encoding="utf-8"))


def test_案件のテストの前に_決めた版の_Node_を入れる():
    """画面の計算（.ts）の単体の試験は、Node が型を外して読む。実行環境に初めから入っている版に頼らない。"""
    steps = load("ci.yml")["jobs"]["app"]["steps"]
    at = next((i for i, s in enumerate(steps) if "actions/setup-node" in s.get("uses", "")), None)
    assert at is not None and at < next(i for i, s in enumerate(steps) if s.get("name") == "案件のテスト")
    assert re.fullmatch(r"actions/setup-node@[0-9a-f]{40}", steps[at]["uses"])
    assert re.fullmatch(r"24\.\d+\.\d+", steps[at]["with"]["node-version"])      # 版は 3 つ目の数まで固定。大きい版は web と同じ
    assert not set(steps[at]) & {"if"} and "cache" not in steps[at]["with"]        # Node を使わない案件でも落ちない


NIGHTLY = ("tools", "checks", "screen")


def test_毎晩_道具の全件と原本の検査と画面を通す試験を回す():
    wf = load("nightly.yml")
    assert "schedule" in wf["on"] and "workflow_dispatch" in wf["on"] and "pull_request" not in wf["on"]
    jobs = wf["jobs"]
    assert set(jobs) == {"plan", *NIGHTLY, "report"}
    assert not [n for n in ("plan", "checks", "screen") if "needs" in jobs[n] or "if" in jobs[n]]   # 1 つが落ちても、ほかの結果を見る
    shards = jobs["tools"]["strategy"]["matrix"]["shard"]
    assert shards == list(range(1, len(shards) + 1))
    assert f'tools/ci_shard.py "${{SHARD:-1}}" {len(shards)} --under tests/tools' in runs(jobs["tools"])
    assert "--scope" not in runs(jobs["tools"])                 # 重いテストも外さない
    for tool in ("tools/spec_check.py", "tools/gen_ddl.py --check", "tools/render.py --check"):
        assert tool in runs(jobs["checks"]), tool


def test_毎晩の画面の試験は_飛ばす印を付けず_起動の台本が無ければ落ちる():
    """飛んだまま緑になると、画面の試験が 1 本も回っていないことに誰も気づかない。"""
    job = load("nightly.yml")["jobs"]["screen"]
    run = runs(job)
    assert "CI_SKIP_E2E" not in json.dumps(job, ensure_ascii=False)
    assert "docker/e2e-up.sh" in run and "tests/e2e" in run and "exit 1" in run and "playwright install" in run
    assert "-rfEs" in run


@pytest.mark.parametrize("files, up, prepared", [
    ({"docker/e2e-up.sh": "echo 案件の台本 >> log"}, "案件の台本", False),
    ({"docker/e2e-up.sh": "echo 案件の台本 >> log", "tools/stacks/e2e-up.sh": "echo 定義 $* >> log"}, "案件の台本", False),      # 台本を持つ案件は今までどおり
    ({"tools/stacks/e2e-up.sh": "echo 定義 $* >> log"}, "定義", True),
    ({"tools/stacks/e2e-up.sh": "echo 定義 $* >> log; exit 1"}, None, False),                                                # 定義にも起こし方が無い
    ({}, None, False)], ids=["台本", "台本と定義", "定義", "定義に無い", "どちらも無い"])
def test_毎晩の画面の試験の前に_台本か作り方の定義でアプリを起こす(tmp_path, files, up, prepared):
    for name, text in {**files, "tests/e2e/a/test_a.py": "", "bin/uv": '#!/bin/sh\necho "uv $* [$GITHUB_ENV]" >> log\n'}.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    (tmp_path / "bin/uv").chmod(0o755)
    names = [s.get("name") for s in load("nightly.yml")["jobs"]["screen"]["steps"]]
    todo = ["画面を通す試験があるか", "部品の用意", "アプリを立ち上げる"]
    assert [n for n in names if n in todo] == todo
    env = {"PATH": f"{tmp_path}/bin:/usr/bin:/bin", "GITHUB_STEP_SUMMARY": str(tmp_path / "s.md"), "GITHUB_OUTPUT": str(tmp_path / "o"), "GITHUB_ENV": str(tmp_path / "env")}
    codes = []
    for name in todo:
        codes.append(subprocess.run(["bash", "-e", "-c", screen_step(name)], cwd=tmp_path, capture_output=True, text=True, env=env, check=False).returncode)
        if codes[-1]:
            break
    log = (tmp_path / "log").read_text().splitlines() if (tmp_path / "log").exists() else []
    if up is None:
        assert codes == [1] and not (tmp_path / "o").exists()
        return
    assert codes == [0, 0, 0] and log[-1].strip() == up
    assert ("uv run python tools/stacks/parts.py prepare --all []" in log) == prepared      # つなぐ先を後の段に渡さない


def test_毎晩_道具の全件は_判定が_skip_と言ったときだけ飛ばす():
    """判定の job が落ちた・何も返さないときは回す。原本の検査と画面の試験は日付で結果が変わるので飛ばさない。"""
    wf = load("nightly.yml")
    assert wf["permissions"] == {"contents": "read"}
    plan, tools = wf["jobs"]["plan"], wf["jobs"]["tools"]
    assert plan["permissions"] == {"contents": "read", "actions": "read"}   # 前の実行と job の結果を読む
    assert plan["outputs"] == {"tools": "${{ steps.plan.outputs.tools }}"}
    (step,) = [s for s in plan["steps"] if s.get("id") == "plan"]
    shards = len(tools["strategy"]["matrix"]["shard"])
    assert step["run"] == f"python3 tools/nightly_plan.py --workflow nightly.yml --shards {shards}"
    assert step["env"] == {"GH_TOKEN": "${{ github.token }}"} and "if" not in step
    assert tools["needs"] == "plan" and tools["if"] == "${{ !cancelled() && needs.plan.outputs.tools != 'skip' }}"
    assert tools["name"].startswith("nightly (道具 ")          # 判定は、この名前で前の実行の組を探す


def test_判定の道具が探す_job_の名前は_workflow_の名前と同じ():
    name = load("nightly.yml")["jobs"]["tools"]["name"]
    source = (ROOT / "payload/tools/nightly_plan.py").read_text(encoding="utf-8")
    assert f'TOOL_JOB = "{name.split("$")[0]}"' in source


def test_毎晩の実行が落ちたら_Issue_を立てる():
    job = load("nightly.yml")["jobs"]["report"]
    assert sorted(job["needs"]) == sorted(["plan", *NIGHTLY]) and job["permissions"] == {"issues": "write"}
    assert "!cancelled()" in job["if"] and "failure" in job["if"] and "cancelled" in job["if"]
    run = job["steps"][-1]["run"]
    assert "gh issue create" in run and "gh issue comment" in run and "|| true" not in run


def test_HARNESS_に_毎晩の実行と起動の台本を書く():
    text = (ROOT / "payload/.claude/HARNESS.md").read_text(encoding="utf-8")
    section = text.split("### 案件の CI", 1)[1].split("\n## ", 1)[0]
    for word in ("`nightly`", "docker/e2e-up.sh", "`web`", "Issue", "前に合格した版と同じ", "tools/nightly_plan.py"):
        assert word in section, word
    assert "docker/e2e-up.sh" in (ROOT / "payload/.claude/agents/env-engineer.md").read_text(encoding="utf-8")


def test_毎晩の画面の試験は_フォルダごとに別の実行で全部を回す(tmp_path):
    """フォルダごとにブラウザを開いたままにする試験は、1 回の実行にまとめると 2 つ目のフォルダから先が全部落ちる。"""
    step = next(s for s in load("nightly.yml")["jobs"]["screen"]["steps"] if s.get("name") == "画面を通す試験")
    for name in ("access", "master"):
        (tmp_path / "tests/e2e" / name).mkdir(parents=True)
        (tmp_path / "tests/e2e" / name / "test_a.py").write_text("")
    log = tmp_path / "log"
    uv = tmp_path / "bin/uv"
    uv.parent.mkdir()
    uv.write_text(f'#!/bin/sh\necho "$*" >> {log}\ncase "$*" in *access*) exit 1;; esac\n')
    uv.chmod(0o755)
    got = subprocess.run(["bash", "-c", step["run"]], cwd=tmp_path, capture_output=True, text=True,
                         env={"PATH": f"{uv.parent}:/usr/bin:/bin", "GITHUB_STEP_SUMMARY": str(tmp_path / "s.md")})
    lines = log.read_text().splitlines()
    assert len(lines) == 2 and "tests/e2e/access" in lines[0] and "tests/e2e/master" in lines[1]   # 1 つ目が落ちても次を回す
    assert got.returncode == 1


def test_手順書に_道具の全件を飛ばす条件と非公開の案件の費用を書く():
    text = (ROOT / "docs/guide-ops.md").read_text(encoding="utf-8")
    for word in ("前に合格した版と同じ", "手で起動", "非公開の案件", "見積もり", "3,450 分"):
        assert word in text, word


def screen_step(name: str) -> str:
    return next(s["run"] for s in load("nightly.yml")["jobs"]["screen"]["steps"] if s.get("name") == name)


@pytest.mark.parametrize("files", [["access/flow_test.py"], ["access/test_a.py", "access/flow_test.py", "master/b_test.py"]],
                         ids=["後ろの_test_だけ", "両方の名前"])
def test_毎晩の画面の試験は_pytest_が集める両方の名前を数えて回す(tmp_path, files):
    """`*_test.py` だけの案件で 0 ファイルと数えると、1 本も回らないまま緑になる。"""
    for name in files:
        (tmp_path / "tests/e2e" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "tests/e2e" / name).write_text("")
    (tmp_path / "tests/e2e/access/helper.py").write_text("")             # 試験でないファイルは数えない
    (tmp_path / "docker").mkdir()
    (tmp_path / "docker/e2e-up.sh").write_text("")
    log, uv = tmp_path / "log", tmp_path / "bin/uv"
    uv.parent.mkdir()
    uv.write_text(f'#!/bin/sh\necho "$*" >> {log}\n')
    uv.chmod(0o755)
    env = {"PATH": f"{uv.parent}:/usr/bin:/bin", "GITHUB_STEP_SUMMARY": str(tmp_path / "s.md"), "GITHUB_OUTPUT": str(tmp_path / "o")}
    for step in ("画面を通す試験があるか", "画面を通す試験"):
        got = subprocess.run(["bash", "-c", screen_step(step)], cwd=tmp_path, capture_output=True, text=True, env=env, check=False)
        assert got.returncode == 0, got.stderr
    assert (tmp_path / "o").read_text().strip() == f"count={len(files)}"
    run = log.read_text().split()
    assert sorted(w for w in run if w.endswith(".py")) == sorted(f"tests/e2e/{name}" for name in files)


def test_画面の結合を飛ばす理由は_回している場所を正しく言う():
    """毎晩回すようになったので、「手元だけで回す」は事実と違う。2 か所の文は同じ（違うと CI の記録を見張りが数えられない）。"""
    texts = {p: (ROOT / "payload" / p).read_text(encoding="utf-8") for p in ("tests/conftest.py", "tools/contract_plugin.py")}
    why = {p: t.split('E2E_SKIP_WHY = "')[1].split('"')[0] for p, t in texts.items()}
    assert len(set(why.values())) == 1
    (text,) = set(why.values())
    assert "手元だけで回す" not in text and "nightly" in text and "変更のたびには回さない" in text


def test_毎晩の道具の試験で_道具が無くて飛ぶ分があると書く():
    """nightly は LibreOffice と Chromium を入れない。「全件」と読んだ人が、その分も回ったと思わないようにする。"""
    head = (ROOT / "payload/.github/workflows/nightly.yml").read_text(encoding="utf-8").split("\non:", 1)[0]
    harness = (ROOT / "payload/.claude/HARNESS.md").read_text(encoding="utf-8").split("### 案件の CI", 1)[1].split("\n## ", 1)[0]
    guide = (ROOT / "docs/guide-ops.md").read_text(encoding="utf-8")
    for text in (head, harness, guide):
        assert "LibreOffice・Chromium が要る試験は毎晩も飛ぶ" in text


def test_手順書に_web_の_job_が要るものを書く():
    text = (ROOT / "docs/guide-ops.md").read_text(encoding="utf-8")
    line = next(x for x in text.splitlines() if "画面のプログラムの型の確かめと組み立て（`web`" in x)
    for word in ("typecheck", "build", "npm test", "package-lock.json", "Node 24"):
        assert word in line, word
    step = next(s for s in load("ci.yml")["jobs"]["web"]["steps"] if "actions/setup-node" in s.get("uses", ""))
    assert step["with"]["node-version"] == 24                  # 手順書の版と workflow の版


def test_毎晩の画面の試験は_落ちた画面の写しを撮る部品を読み込む(tmp_path):
    for name in ("tests/e2e/test_a.py", "tools/e2e_capture.py"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("")
    log, uv = tmp_path / "log", tmp_path / "bin/uv"
    uv.parent.mkdir()
    uv.write_text(f'#!/bin/sh\necho "$PYTEST_ADDOPTS|$PYTHONPATH|$E2E_CAPTURE_DIR" >> {log}\n')
    uv.chmod(0o755)
    got = subprocess.run(["bash", "-c", screen_step("画面を通す試験")], cwd=tmp_path, capture_output=True, text=True,
                         env={"PATH": f"{uv.parent}:/usr/bin:/bin", "GITHUB_STEP_SUMMARY": str(tmp_path / "s.md")})
    assert got.returncode == 0, got.stderr
    addopts, path, out = log.read_text().strip().split("|")
    assert addopts == "-p e2e_capture" and path.split(":")[0] == f"{tmp_path}/tools" and out == f"{tmp_path}/out/nightly/screens"


def test_毎晩の画面の試験が落ちたら_アプリの記録の全部を残す(tmp_path):
    docker = tmp_path / "bin/docker"
    docker.parent.mkdir()
    docker.write_text('#!/bin/sh\ncase "$*" in *logs*) case "$*" in *--tail*) echo 切った;; *) seq 1 1000;; esac;; *) echo "api  Exit 1";; esac\n')
    docker.chmod(0o755)
    got = subprocess.run(["bash", "-e", "-c", screen_step("落ちたときのアプリの記録")], cwd=tmp_path, capture_output=True,
                         text=True, env={"PATH": f"{docker.parent}:/usr/bin:/bin"})
    assert got.returncode == 0, got.stderr
    assert (tmp_path / "out/nightly/app.log").read_text().split() == [str(i) for i in range(1, 1001)]
    assert "api  Exit 1" in (tmp_path / "out/nightly/app-ps.txt").read_text()
    assert "1000" in got.stdout.split()                                  # 実行の記録にも末尾を出す


def test_毎晩の画面の試験が落ちたら_写しと記録を_artifact_に残す():
    steps = load("nightly.yml")["jobs"]["screen"]["steps"]
    logs = next(s for s in steps if s.get("name") == "落ちたときのアプリの記録")
    (upload,) = [s for s in steps if str(s.get("uses", "")).startswith("actions/upload-artifact@")]
    for step in (logs, upload):
        assert "failure()" in step["if"] and "cancelled()" in step["if"] and "count != '0'" in step["if"]
    assert steps.index(upload) == steps.index(logs) + 1 == len(steps) - 1
    assert upload["with"]["path"].split() == ["out/nightly", "out/evidence", "out/shots"]
    assert upload["with"]["retention-days"] == 14 and upload["with"]["if-no-files-found"] == "warn"


def test_環境の記録のひな形に_異常のときの返し方を書く():
    """疎通は、200 のまま本文で異常を返す health を見分けられない。案件に配った後は中身が変わるので、ここで見る。"""
    text = (ROOT / "payload/docs/00-project/environments.yaml").read_text(encoding="utf-8")
    assert re.search(r"異常.{0,20}200 以外.{0,40}health_text", text)
