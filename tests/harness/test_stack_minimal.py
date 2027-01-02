"""手引きに載せた最小の案件（docs/stack-definition.md「最小の案件」・env-setup の TypeScript と Node の例・build-loop の骨組みの例）を、書いてあるまま動かす。

手で小さく試す人が、そのまま写して始める物なので、どこか 1 つでも古くなれば、ここで落とす。
Node と依存を取り寄せる試験は、GitHub の実行環境で回す（手元で回すときは STACK_ENV_REAL=1）。
"""
from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys

import pytest
from test_stack_env_real import NODE, examples
from test_stack_run_real import Case, python, show  # noqa: F401

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bin"))
import ci_defined  # noqa: E402

UNIT, STEPS, CODE = "apps/api/test/fee.test.ts", "tests/steps/fee/test_fee.py", "apps/api/src/fee.ts"
MARK = "GN_NOT_IMPLEMENTED"
REAL = '''/** 預けた時間から料金を出す。 */
export function fee(hours: number): number {
  return Math.min(300 + Math.max(0, hours - 3) * 100, 1000);
}
'''


def test_最小の案件に要る物が_手引きにそろっている():
    texts = ci_defined.texts()
    assert {UNIT, STEPS, CODE, "apps/api/src/main.ts", "docs/02-design/05-modules/program-map.yaml", "docs/02-design/00-architecture/tech-stack.yaml",
            "docs/01-requirements/03-system/functional-requirements.yaml", "specs/unit/fee.yaml", "specs/features/fee.feature"} <= set(texts)
    assert set(examples()[NODE]) <= set(texts)
    assert MARK in texts[CODE] and MARK not in texts["apps/api/src/main.ts"]
    assert set(re.findall(r"UT-\d+", texts["specs/unit/fee.yaml"])) == set(re.findall(r"UT-\d+", texts[UNIT]))


def test_骨組みの例は_実装の担当と決まりから引ける():
    for at in ("rules/build-definition.md", "agents/implementer.md", "skills/build-loop/SKILL.md"):
        assert "skeleton.md" in (ROOT / "payload/.claude" / at).read_text(encoding="utf-8"), at


def test_手で作る順に_規約の_build_とプログラム一覧と消す物が書いてある():
    """作らなくても CI は「見ていない」で通る。順に無いと、作り忘れに気づけない。"""
    guide = (ROOT / "docs/guide-stack.md").read_text(encoding="utf-8")
    part = guide.split("## 2. 定義を書く", 1)[1].split("\n## 3.", 1)[0]
    at = [part.find(x) for x in ("stack.py compile", "tools/coding_std.py build", "program-map.yaml", "program_list.py write")]
    assert -1 not in at and at == sorted(at)
    assert "`src/app/__init__.py`" in part and "`S4`" in part and "stack-definition.md#s-最小の案件" in guide


class Docs(Case):
    """手引きの物だけで作った案件。"""

    def __init__(self, at: pathlib.Path, python: str):  # noqa: F811
        super().__init__(at, "node", python)                       # CI の段を走らせる環境だけを使う
        self.root = ci_defined.make(at / "docs", python)
        self.git("remote", "add", "origin", str(at / "origin2"))
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(at / "origin2")], check=True)

    def part(self, job: str, name: str) -> subprocess.CompletedProcess:
        self.env["PART"] = "api"
        return self.step(job, name)


def test_手引きの案件は_道具の検査に通る(tmp_path, python):  # noqa: F811
    root = ci_defined.make(tmp_path, python)
    for args, want in ((["tools/stacks/stack.py", "check"], ""), (["tools/spec_check.py", "--build"], ""), (["tools/program_list.py", "check"], "ずれは無い"),
                       (["tools/coding_std.py", "check"], "")):
        p = subprocess.run([python, *args], cwd=root, capture_output=True, text=True)
        assert p.returncode == 0 and want in p.stdout, (args, p.stdout + p.stderr)
        assert "まだ作っていない" not in p.stdout and "見ていない（ソース" not in p.stdout, (args, p.stdout)
    frozen = subprocess.run([python, "tools/spec_check.py", "--release", "spec"], cwd=root, capture_output=True, text=True)
    assert "画面が無い" not in frozen.stdout + frozen.stderr


@pytest.mark.skipif(os.environ.get("GITHUB_ACTIONS") != "true" and not os.environ.get("STACK_ENV_REAL"), reason="Node と依存を取り寄せる。GitHub の実行環境で回す（手元では STACK_ENV_REAL=1）")
def test_手引きのとおりに_骨組みから緑まで通る(tmp_path, python):  # noqa: F811
    case, texts = Docs(tmp_path, python), ci_defined.texts()
    bones = {k: (case.root / k).read_text(encoding="utf-8") for k in (CODE, "apps/api/src/main.ts")}
    for k in bones:
        (case.root / k).unlink()
    case.ok(case.tool("program_list.py", "write"))
    case.ok(case.sh(["bash", "-c", ". script/gn/api/env.sh && cd apps/api && npm install --package-lock-only --no-audit --no-fund"]))
    case.commit("docs: 設計")
    case.git("push", "-q", "origin", "main")
    case.git("switch", "-q", "-c", "build/fee")
    case.ok(case.part("parts", "道具と依存・組み立て"))

    case.put(bones)
    case.commit("feat: 骨組み fee")
    for at, title in ((STEPS, "test: 赤 シナリオ fee"), (UNIT, "test: 赤 UT-001・UT-002・UT-003")):
        case.put({at: texts[at]})
        got = case.ok(case.tool("red_check.py", str(pathlib.PurePosixPath(at).parent) if at == STEPS else at, "--trailer"))
        case.commit(title, got.strip().splitlines()[-1])
    case.ok(case.tool("test_lock.py", "lock", "--feature", "fee"))
    case.commit("test: 確定 fee")
    case.put({CODE: REAL})
    case.ok(case.tool("program_list.py", "write"))
    case.commit("feat: 緑 UT-001・UT-002・UT-003")
    todo = [("app", "作り方の定義と実物の照らし"), ("app", "案件のテスト"), ("app", "確定したテストの一覧"), ("app", "二重の輪"), ("parts", "点検"),
            ("parts", "試験と、確定した試験との照らし"), ("parts", "赤の見直し")]
    bad = {k: p for k in todo if (p := case.part(*k)).returncode}
    assert bad == {}, show(bad)
