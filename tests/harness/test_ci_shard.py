"""汎用版の CI（.github/workflows/ci.yml・nightly.yml と payload/tools/ci_shard.py・bin/ci_changes.py）で、回すはずのテストを落とさないことのテスト。"""
from __future__ import annotations

import pathlib
import re
import sys
import tomllib

import pytest
import workflow_masks
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "payload/tools"))   # 組分けの道具は案件へ配るものと同じ

import ci_changes  # noqa: E402
import ci_quick  # noqa: E402
import ci_shard  # noqa: E402

WORKFLOW = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
MATRIX = WORKFLOW["jobs"]["shard"]["strategy"]["matrix"]["shard"]
NIGHTLY = yaml.safe_load((ROOT / ".github/workflows/nightly.yml").read_text(encoding="utf-8"))


def runs(job: dict) -> str:
    return "\n".join(s.get("run", "") for s in job["steps"])


def test_全部のテストのファイルがどれか_1_組だけに入る():
    every = ci_shard.files()
    groups = ci_shard.split(len(MATRIX), every)
    assert every and all(groups)
    assert sorted(f for g in groups for f in g) == every


def test_拾う名前は_pytest_の集め方と合っている():
    options = tomllib.loads((ROOT / "payload/pyproject.toml").read_text(encoding="utf-8"))["tool"]["pytest"]["ini_options"]
    assert options["testpaths"] == ["tests"] and "python_files" not in options   # 変えたら ci_shard の PATTERNS も直す


def test_CI_は組の数だけ並べて_1_つでも落ちれば_test_が落ちる():
    assert MATRIX == list(range(1, len(MATRIX) + 1))   # 組の数は、案件へ配る CI（ci_shard.SHARDS）と別に決める
    assert f"tools/ci_shard.py ${{{{ matrix.shard }}}} {len(MATRIX)})" in runs(WORKFLOW["jobs"]["shard"])
    assert "-n logical --dist worksteal" in runs(WORKFLOW["jobs"]["shard"])   # 案件へ配る CI と同じ並べ方（ここで先に測れる）
    total = WORKFLOW["jobs"]["test"]
    assert sorted(total["needs"]) == sorted(set(WORKFLOW["jobs"]) - {"test"}) and total["if"] == "always()"   # 組を飛ばしても必ず結果を返す
    judge = total["steps"][0]["run"]
    assert 'test "$CHANGES" = success' in judge
    for name in ("QUICK", "ROOT", "SHARD", "HTML", "DEFINED"):   # 飛ばしてよいのは、文書だけの変更のときだけ
        assert f'test "${name}" = success' in judge and f'test "${name}" = skipped' in judge, name
        assert total["steps"][0]["env"][name] == f"${{{{ needs.{name.lower()}.result }}}}"
    assert WORKFLOW["jobs"]["shard"]["if"] == "needs.changes.outputs.docs_only != 'true'"
    assert "bin/ci_changes.py" in runs(WORKFLOW["jobs"]["changes"])


def test_一番重い組でも_目安が_3_分に収まる():
    """一番遅い組が PR の待ちを決める。テストが増えて越えたら、重いテストを速くするか組を増やす。"""
    assert WORKFLOW["jobs"]["shard"]["runs-on"] == "ubuntu-24.04-arm"
    heaviest = max(sum(map(ci_shard.seconds, g)) for g in ci_shard.split(len(MATRIX), ci_shard.files()))
    wall = heaviest / 4 * 1.05 + 53   # CPU は 4 つ。1.05 と 53 秒（準備と、1 秒に満たないテストの分）は、10 組を 2 回測って合わせた値。ずれは多くて 31 秒
    assert wall <= 180, f"一番重い組が {wall:.0f} 秒"


def test_PR_の_CI_は_Chromium_が要るテストも回し_起動できないと落ちる():
    """組の job には Chromium が無く、見た目のテストは飛んで緑になる。回す job が無いと、表の列の潰れは試しの案件で初めて見つかる。"""
    job = WORKFLOW["jobs"]["html"]
    assert "pytest -q -rfEs -n logical --dist worksteal -m needs_chromium" in runs(job) and "chromium.launch()" in runs(job)
    assert job["if"] == "needs.changes.outputs.docs_only != 'true'"
    assert 'test "$HTML" = success' in WORKFLOW["jobs"]["test"]["steps"][0]["run"]


def test_nightly_は組の全部と根のテストを回す():
    job = NIGHTLY["jobs"]["full"]
    shards = job["strategy"]["matrix"]["shard"]   # PR の CI と別の数（組ごとに LibreOffice を入れる時間がかかるので、多く割らない）
    assert shards == list(range(1, len(shards) + 1)) and all(ci_shard.split(len(shards), ci_shard.files()))
    assert f"tools/ci_shard.py ${{{{ matrix.shard }}}} {len(shards)})" in runs(job)
    assert "pytest -q -rfEs -n logical --dist worksteal tests\n" in runs(job)


def test_nightly_は_PR_の_CI_が使う実行環境を残す():
    """同時に動く job は 1 つの持ち主で 20 まで。枝で nightly を起こすと 27 の job が先に枠を埋め、PR の CI が始まらなかった。"""
    widths = [job["strategy"].get("max-parallel", 99) if "strategy" in job else 1 for name, job in NIGHTLY["jobs"].items() if name != "report"]
    assert sum(widths) <= 10


def test_追加開発の総当たりは_20_に分けた全部を_1_台で_4_つずつ回す():
    """1 つの job で 1 つだけ回すと、CPU が 3 つ空いたまま 20 の job が実行環境を埋める。"""
    job = NIGHTLY["jobs"]["change-replay"]
    numbers = [n for line in job["strategy"]["matrix"]["parts"] for n in line.split()]
    assert sorted(map(int, numbers)) == list(range(1, 21)) and len(job["strategy"]["matrix"]["parts"]) == 5
    run = runs(job)
    assert "xargs -P 4 " in run and "CHANGE_REPLAY={}/20" in run and "tests/tools/test_change_replay.py" in run   # xargs は 1 つでも落ちれば 0 以外で終わる


@pytest.mark.parametrize("workflow", [WORKFLOW, NIGHTLY], ids=["ci", "nightly"])
def test_全部の_job_に時間の上限がある(workflow):
    assert all(job.get("timeout-minutes") for job in workflow["jobs"].values())


@pytest.mark.parametrize("path", sorted((ROOT / ".github/workflows").glob("*.yml")), ids=lambda p: p.name)
def test_失敗を握りつぶす書き方が無い(path):
    assert workflow_masks.masks(path.name, yaml.safe_load(path.read_text(encoding="utf-8"))) == []


@pytest.mark.parametrize("path", sorted([*(ROOT / ".github/workflows").glob("*.yml"), *(ROOT / "payload/.github/workflows").glob("*.yml")]), ids=lambda p: "/".join(p.parts[-4:]))
def test_試験を回す段は_落ちた試験の名前を最後に並べる(path):
    """-rs は飛ばした理由だけを出す。落ちた試験の一覧が無いと、長い記録の中を探すことになる（f: 落ちた・E: 準備の誤り・s: 飛ばした）。"""
    lines = [ln.split(" #")[0] for ln in path.read_text(encoding="utf-8").splitlines() if re.search(r"\bpytest -q", ln) and not ln.lstrip().startswith("#")]
    assert [ln for ln in lines if re.search(r" -r(?!fEs )", ln)] == []


@pytest.mark.parametrize("paths, expected", [
    (["docs/changelog.md", "docs/changelog.html", "CLAUDE.md"], True),
    (["docs/img/a.png"], True),
    ([], False),
    (["docs/changelog.md", "bin/ci_shard.py"], False),
    (["payload/CLAUDE.md"], False),
    (["payload-infra/README.md"], False),
    ([".github/workflows/ci.yml"], False),
    (["harness.yaml"], False),
])
def test_テストを飛ばすのは_md_と_docs_だけを変えたとき(paths, expected):
    assert ci_changes.docs_only(paths) is expected


@pytest.mark.parametrize("path", ["docs/index.html", "docs/img/guide-entry.svg", "docs/img/guide-entry-narrow.svg"])
def test_入口の頁と図だけの変更でも_画面の試験を回す(path):
    """文書だけの変更では html の job が飛び、図が 1 画面目から外れても緑のままになる。"""
    assert not ci_changes.docs_only([path])


@pytest.mark.parametrize("path", ["CLAUDE.md", ".claude/skills/new-project/SKILL.md",
                                  ".claude/skills/sync-projects/SKILL.md", "docs/zz-probe.md"])
def test_CLAUDE_md_や_Skill_や_docs_だけを変えても根のテストは回る(path):
    assert ci_changes.docs_only([path])   # payload の組は飛ぶ
    docs_runs = [s.get("run", "") for s in WORKFLOW["jobs"]["test"]["steps"]
                 if s.get("if") == "needs.changes.outputs.docs_only == 'true'"]
    assert any("pytest -q -rfEs -n logical --dist worksteal tests" in r for r in docs_runs)


def test_根のテストは組と別の_job_で回し_一番遅い組に載せない():
    jobs = WORKFLOW["jobs"]
    root = runs(jobs["root"])
    whole = "pytest -q -rfEs -n logical --dist worksteal tests\n"   # 1 本ずつ回すと 5 分かかり、CPU が 3 つ空く
    assert whole in root + "\n" and "bin/build_docs.py --check" in root
    assert whole in runs(jobs["test"]) + "\n"   # 文書だけの変更でも同じ物を回す
    assert "tools/spec_check.py" in root and "tools/methods.py --check" in root
    assert jobs["root"]["needs"] == "changes" and jobs["root"]["if"] == jobs["shard"]["if"]
    assert "pytest -q -rfEs tests\n" not in runs(jobs["shard"]) and "matrix.shard == 1" not in str(jobs["shard"]["steps"])


def test_決まりの見張りは_ほかの_job_を待たずに先に回す():
    """決まりの違反を、一番遅い組が終わる前に知らせる。後の全件からは外さない（足すだけ）。"""
    job = WORKFLOW["jobs"]["quick"]
    assert job["needs"] == "changes" and job["timeout-minutes"] <= 10
    assert "bin/ci_quick.py root" in runs(job) and "bin/ci_quick.py payload" in runs(job)
    assert all("quick" not in str(WORKFLOW["jobs"][n]["needs"]) for n in ("root", "shard", "html"))


@pytest.mark.parametrize("side, base", [("root", ROOT), ("payload", ROOT / "payload")])
def test_先に回す一覧のファイルは全部あり_後の全件でも回る(side, base):
    paths = ci_quick.paths(side)
    assert paths and len(paths) == len(set(paths))
    assert not [p for p in paths if not (base / p).is_file()], "名前を変えたか消した。bin/ci_quick.py を直す"
    if side == "payload":
        assert set(paths) <= set(ci_shard.files())
        heavy = [p for p in paths if ci_shard.seconds(p) > 90]
        assert not heavy, "重いファイルを入れると、先に知らせる意味が無くなる"


def test_組の実測を目安と比べて知らせる():
    steps = WORKFLOW["jobs"]["shard"]["steps"]
    run = next(s["run"] for s in steps if "tools/ci_shard.py ${{" in s.get("run", ""))
    assert run.startswith("set -euo pipefail") and "| tee" in run        # pipefail が無いと、落ちたテストが tee で隠れる
    assert "--measured" in runs(WORKFLOW["jobs"]["shard"])


@pytest.mark.parametrize("argv", [["0", "3"], ["4", "3"]])
def test_無い組を指せば失敗にする(argv, capsys):
    assert ci_shard.main(argv) == 1 and not capsys.readouterr().out
