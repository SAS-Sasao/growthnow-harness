"""作り方の定義のある小さな案件を作り、その中で配る道具の試験を回す組（bin/ci_defined.py と ci.yml・nightly.yml の defined の job）。

配る道具の試験は案件の CI でも回る。汎用版の中だけで回すと、案件に定義があるときだけ落ちる試験（直下の定義を読む守りなど）に、案件で初めて気づく。
"""
from __future__ import annotations

import pathlib
import re
import subprocess
import sys

import pytest
import yaml
from test_stack_run_real import python  # noqa: F401

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bin"))
import ci_defined  # noqa: E402

GUARDS = {f"tests/tools/test_{n}.py" for n in ("hooks", "lead_hooks", "guard_holes", "local_only", "publish_keys")}
DEFINITION = "docs/02-design/00-architecture/build-definition.yaml"


def jobs(name: str) -> dict:
    return yaml.safe_load((ROOT / f".github/workflows/{name}.yml").read_text(encoding="utf-8"))["jobs"]


def runs(job: dict) -> str:
    return "\n".join(s.get("run", "") for s in job["steps"])


@pytest.fixture(scope="module")
def case(tmp_path_factory, python) -> pathlib.Path:  # noqa: F811
    return ci_defined.make(tmp_path_factory.mktemp("defined"), python)


def tool(case: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], cwd=case, capture_output=True, text=True)


@pytest.mark.listing
def test_守りを打つ試験は_全部選ばれる():
    """名前の一覧を手で持たない。守りを打つ試験を足したら、次から一緒に回る。"""
    picked = set(ci_defined.files())
    assert GUARDS <= picked
    direct = {p.relative_to(ROOT / "payload").as_posix() for p in (ROOT / "payload/tests/tools").glob("test_*.py") if "CLAUDE_PROJECT_DIR" in p.read_text(encoding="utf-8")}
    late = {f"tests/tools/{n}.py" for n in ci_defined.NIGHTLY}
    assert direct - late <= picked and not picked & late and all(ci_defined.NIGHTLY.values())


def test_変わった試験のファイルも選び_選んだ物を記録に出す(tmp_path, capsys):
    """足した試験を、定義のある案件の中で回さないまま main に入れない。重い物は毎晩のまま。"""
    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], check=True, capture_output=True)

    at, late = tmp_path / "payload/tests/tools", next(iter(ci_defined.NIGHTLY))
    at.mkdir(parents=True)
    for n in ("test_old", "test_gone", "test_same", "test_hooks"):
        (at / f"{n}.py").write_text("A = 1\n", encoding="utf-8")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "a")
    for n in ("test_old", "test_new", "helper", late):
        (at / f"{n}.py").write_text("A = 2\n", encoding="utf-8")
    (at / "test_gone.py").unlink()
    git("add", "-A")
    git("commit", "-qm", "b")
    assert ci_defined.changed("HEAD^1", tmp_path) == ["tests/tools/test_new.py", "tests/tools/test_old.py"]
    assert ci_defined.changed("HEAD", tmp_path) == []
    with pytest.raises(subprocess.CalledProcessError):                  # 比べる元が読めなければ、今の組だけで通したことにしない
        ci_defined.changed("nai", tmp_path)
    assert ci_defined.main(["files", "--base", "HEAD"]) == 0
    out = capsys.readouterr()
    assert out.out.split() == ci_defined.files() and "変わった試験 0 本" in out.err


@pytest.mark.parametrize("name", ci_defined.NIGHTLY)
def test_毎晩に回す試験は_この木を案件として渡していない(name):
    """PR から外してよいのは、どの試験も自分で案件を作るファイルだけ。この木を渡す物が入ったら、外さずに PR で回す。"""
    text = (ROOT / "payload/tests/tools" / f"{name}.py").read_text(encoding="utf-8")
    assert not re.search(r"CLAUDE_PROJECT_DIR[\"']?\s*[=:\]]+\s*(?:str\()?ROOT\b|root\s*=\s*ROOT\b|\basks?\(ROOT\b", text)


def test_作った案件は_配った物がそろい_定義の検査に通る(case):
    given = subprocess.run(["git", "ls-files", "payload/tests/tools"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    assert given and not [p for p in given if not (case / p.removeprefix("payload/")).is_file()]
    assert (case / DEFINITION).is_file() and (case / DEFINITION).with_suffix(".json").is_file()
    assert not any(c.get("bundle") for c in yaml.safe_load((case / DEFINITION).read_text(encoding="utf-8"))["components"])   # 置き場所が src/ でない
    p = tool(case, "tools/stacks/stack.py", "check")
    assert p.returncode == 0 and "誤り" not in re.sub("誤り 0 件", "", p.stdout), p.stdout + p.stderr
    assert subprocess.run(["git", "status", "--porcelain"], cwd=case, capture_output=True, text=True, check=True).stdout == ""


@pytest.mark.parametrize("name", ["ci", "nightly"])
def test_定義のある案件の中で回す_job_がある(name):
    job = jobs(name)["defined"]
    run = runs(job)
    assert "bin/ci_defined.py make" in run and "tools/stacks/stack.py check" in run and "tools/spec_check.py --build" in run
    assert re.search(r"cd \"\$RUNNER_TEMP/defined/", run) and "pytest -q -rfEs" in run
    assert "--deselect" not in run and "--ignore" not in run
    if name == "ci":                                                    # PR は守りを打つ試験、毎晩は全部
        assert "bin/ci_defined.py\" files --base HEAD^1" in run and job["steps"][0]["with"]["fetch-depth"] == 2   # HEAD は PR を base に入れた形
        assert job["if"] == "needs.changes.outputs.docs_only != 'true'"
    else:
        assert run.rstrip().endswith("tests/tools") and "defined" in jobs(name)["report"]["needs"] and "needs.defined.result != 'success'" in jobs(name)["report"]["if"]
