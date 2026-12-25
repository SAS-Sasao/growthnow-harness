"""汎用版の CI（.github/workflows/ci.yml・nightly.yml と payload/tools/ci_shard.py・bin/ci_changes.py）で、回すはずのテストを落とさないことのテスト。"""
from __future__ import annotations

import pathlib
import sys
import tomllib

import pytest
import workflow_masks
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "payload/tools"))   # 組分けの道具は案件へ配るものと同じ

import ci_changes  # noqa: E402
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
    assert MATRIX == list(range(1, ci_shard.SHARDS + 1))
    assert f"tools/ci_shard.py ${{{{ matrix.shard }}}} {len(MATRIX)})" in runs(WORKFLOW["jobs"]["shard"])
    assert "-n logical --dist worksteal" in runs(WORKFLOW["jobs"]["shard"])   # 案件へ配る CI と同じ並べ方（ここで先に測れる）
    total = WORKFLOW["jobs"]["test"]
    assert total["needs"] == ["changes", "shard", "html"] and total["if"] == "always()"   # 組を飛ばしても必ず結果を返す
    judge = total["steps"][0]["run"]
    assert 'test "$CHANGES" = success' in judge and 'test "$SHARD" = success' in judge
    assert WORKFLOW["jobs"]["shard"]["if"] == "needs.changes.outputs.docs_only != 'true'"
    assert "bin/ci_changes.py" in runs(WORKFLOW["jobs"]["changes"])


def test_PR_の_CI_は_Chromium_が要るテストも回し_起動できないと落ちる():
    """組の job には Chromium が無く、見た目のテストは飛んで緑になる。回す job が無いと、表の列の潰れは試しの案件で初めて見つかる。"""
    job = WORKFLOW["jobs"]["html"]
    assert "pytest -q -rs -m needs_chromium" in runs(job) and "chromium.launch()" in runs(job)
    assert job["if"] == "needs.changes.outputs.docs_only != 'true'"
    assert 'test "$HTML" = success' in WORKFLOW["jobs"]["test"]["steps"][0]["run"]


def test_nightly_は組の全部と根のテストを回す():
    job = NIGHTLY["jobs"]["full"]
    assert job["strategy"]["matrix"]["shard"] == MATRIX
    assert f"tools/ci_shard.py ${{{{ matrix.shard }}}} {len(MATRIX)})" in runs(job)
    assert "pytest -q -rs tests" in runs(job)


@pytest.mark.parametrize("workflow", [WORKFLOW, NIGHTLY], ids=["ci", "nightly"])
def test_全部の_job_に時間の上限がある(workflow):
    assert all(job.get("timeout-minutes") for job in workflow["jobs"].values())


@pytest.mark.parametrize("path", sorted((ROOT / ".github/workflows").glob("*.yml")), ids=lambda p: p.name)
def test_失敗を握りつぶす書き方が無い(path):
    assert workflow_masks.masks(path.name, yaml.safe_load(path.read_text(encoding="utf-8"))) == []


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


@pytest.mark.parametrize("path", ["CLAUDE.md", ".claude/skills/new-project/SKILL.md",
                                  ".claude/skills/sync-projects/SKILL.md", "docs/zz-probe.md"])
def test_CLAUDE_md_や_Skill_や_docs_だけを変えても根のテストは回る(path):
    assert ci_changes.docs_only([path])   # payload の組は飛ぶ
    docs_runs = [s.get("run", "") for s in WORKFLOW["jobs"]["test"]["steps"]
                 if s.get("if") == "needs.changes.outputs.docs_only == 'true'"]
    assert any("uv run pytest -q -rs tests" in r for r in docs_runs)


def test_組を回すときは_1_組目が根のテストを回す():
    steps = WORKFLOW["jobs"]["shard"]["steps"]
    assert any("uv run pytest -q -rs tests" in s.get("run", "") and s.get("if") == "matrix.shard == 1" for s in steps)


@pytest.mark.parametrize("argv", [["0", "3"], ["4", "3"]])
def test_無い組を指せば失敗にする(argv, capsys):
    assert ci_shard.main(argv) == 1 and not capsys.readouterr().out
