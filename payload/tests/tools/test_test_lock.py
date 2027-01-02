"""実装チームの期待値の守り。実装者が pytest の設定で契約のテストを飛ばせないこと、飛ばし・除外・収集の失敗を「通った」にしないこと、
確定したテストの一覧（Git に残る）が feature ごとに効くことを確かめる。"""
import hashlib
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

import contract_tests
import lead_merge
import lead_run
import spec_check
import test_lock
import test_spec_check as T

ROOT = pathlib.Path(__file__).resolve().parents[2]
HOOKS = ROOT / ".claude/hooks"
LOCKS = "docs/00-project/test-locks"

PASSING = "def test_UT_001_ok():\n    assert 1 == 1\n"


def hook(script, payload, root, env=None):
    e = dict(os.environ, CLAUDE_PROJECT_DIR=str(root))
    for k in ("GROWTHNOW_LOOP", "GROWTHNOW_LEAD", "GROWTHNOW_LEAD_BASE"):
        e.pop(k, None)
    e.update(env or {})
    p = subprocess.run([sys.executable, str(HOOKS / script)], input=json.dumps(payload), capture_output=True, text=True, env=e)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout) if p.stdout.strip() else {}


def decision(out):
    return (out.get("hookSpecificOutput") or {}).get("permissionDecision", "allow")


def write(root, agent, path, env=None):
    return decision(hook("guard_write.py", {"hook_event_name": "PreToolUse", "tool_name": "Write", "agent_type": agent,
                                            "tool_input": {"file_path": str(root / path), "content": "x"}}, root, env))


def bash(root, agent, cmd, env=None):
    return decision(hook("guard_bash.py", {"hook_event_name": "PreToolUse", "tool_name": "Bash", "agent_type": agent,
                                           "tool_input": {"command": cmd}, "cwd": str(root)}, root, env))


def put(root, rel, text=""):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def lock_file(root, feature, files, spec=None):
    """確定の一覧を手で置く（中身のハッシュは道具の決まりに合わせない。hooks はパスだけを見る）。"""
    return put(root, f"{LOCKS}/{feature}.json",
               json.dumps({"feature": feature, "spec": spec, "unlocked": None, "files": {f: "0" * 64 for f in files}}))


# ── 実装者は、テストの集め方・飛ばし方を変えるファイルを書けない ──

@pytest.mark.parametrize("path", [
    "tests/unit/internal/conftest.py", "tests/unit/internal/a/conftest.py", "src/conftest.py",
    "tests/unit/internal/pytest.ini", "tests/unit/internal/.pytest.ini", "tests/unit/internal/pytest.toml",
    "tests/unit/internal/tox.ini", "tests/unit/internal/setup.cfg", "tests/unit/internal/pyproject.toml",
])
def test_実装者はテストの設定のファイルを書けない(tmp_path, path):
    assert write(tmp_path, "implementer", path) == "deny", path
    assert bash(tmp_path, "implementer", f"echo x > {path}") == "deny", path
    assert bash(tmp_path, "implementer", f"cp src/x.py {path}") == "deny", path


def test_実装者は細部のテストとアプリのコードは書ける(tmp_path):
    for path in ("tests/unit/internal/test_y.py", "src/app/order.py", "src/app/config.py"):
        assert write(tmp_path, "implementer", path) == "allow", path


def test_test_writer_は_conftest_を書けるが_pytest_の設定は書けない(tmp_path):
    assert write(tmp_path, "test-writer", "tests/steps/conftest.py") == "allow"
    for path in ("tests/pytest.ini", "tests/unit/tox.ini", "tests/steps/pyproject.toml", "tests/unit/setup.cfg"):
        assert write(tmp_path, "test-writer", path) == "deny", path
        assert bash(tmp_path, "test-writer", f"echo x > {path}") == "deny", path


# ── 確定の一覧（Git に残る。feature ごと） ──

def test_確定したテストは新しい_checkout_でも書けない(tmp_path):
    put(tmp_path, "tests/unit/test_a.py", PASSING)
    lock_file(tmp_path, "order", ["tests/unit/test_a.py"])           # .claude/state は無い（Actions の新しい checkout）
    assert write(tmp_path, "test-writer", "tests/unit/test_a.py") == "deny"
    assert bash(tmp_path, "test-writer", "sed -i 's/1 == 1/True/' tests/unit/test_a.py") == "deny"
    assert bash(tmp_path, "test-writer", "rm tests/unit/test_a.py") == "deny"
    assert bash(tmp_path, "test-writer", "rm -rf tests/unit") == "deny"
    assert bash(tmp_path, "test-writer", "mv tests/unit/test_a.py tests/unit/internal/test_a.py") == "deny"


def test_次の_feature_の新しいテストは書ける(tmp_path):
    put(tmp_path, ".claude/state/tests-locked")                       # 前の形の印が手元に残っていても
    put(tmp_path, "tests/unit/test_a.py", PASSING)
    lock_file(tmp_path, "order", ["tests/unit/test_a.py"])
    for path in ("tests/unit/sales/test_UT_101_x.py", "tests/steps/test_new_feature.py"):
        assert write(tmp_path, "test-writer", path) == "allow", path
        assert bash(tmp_path, "test-writer", f"echo x > {path}") == "allow", path


def test_解いた一覧のファイルは書ける(tmp_path):
    lock_file(tmp_path, "order", ["tests/unit/test_a.py"])
    p = tmp_path / LOCKS / "order.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["unlocked"] = {"spec": "spec/v2"}
    p.write_text(json.dumps(d), encoding="utf-8")
    assert write(tmp_path, "test-writer", "tests/unit/test_a.py") == "allow"


def test_壊れた一覧があるときは_test_writer_に書かせない(tmp_path):
    put(tmp_path, f"{LOCKS}/order.json", "{")
    assert write(tmp_path, "test-writer", "tests/unit/test_new.py") == "deny"


@pytest.mark.parametrize("agent", ["test-writer", "implementer", "system-architect", "evidence-reporter"])
def test_担当は確定の一覧を書けない(tmp_path, agent):
    lock_file(tmp_path, "order", ["tests/unit/test_a.py"])
    assert write(tmp_path, agent, f"{LOCKS}/order.json") == "deny"
    assert bash(tmp_path, agent, f"echo x > {LOCKS}/order.json") == "deny"
    assert bash(tmp_path, agent, f"rm {LOCKS}/order.json") == "deny"
    assert bash(tmp_path, agent, "uv run python tools/test_lock.py lock --feature order") == "deny"
    assert bash(tmp_path, agent, "uv run python tools/test_lock.py --root . unlock --feature order") == "deny"
    assert bash(tmp_path, agent, "uv run python tools/test_lock.py check") != "deny" or agent == "evidence-reporter"


def test_統括は一覧を道具でだけ書く(tmp_path):
    lock_file(tmp_path, "order", ["tests/unit/test_a.py"])
    loop = {"GROWTHNOW_LOOP": "1"}
    assert write(tmp_path, "", f"{LOCKS}/order.json", loop) == "deny"
    assert bash(tmp_path, "", "rm -r docs/00-project", loop) == "deny"
    assert bash(tmp_path, "", "uv run python tools/test_lock.py lock --feature order", loop) == "allow"
    assert write(tmp_path, "", "docs/00-project/runs/20261219-1830-build.yaml", loop) == "allow"
    assert write(tmp_path, "", f"{LOCKS}/order.json") == "allow"        # 人の操作は絞らない


# ── 契約のテストの飛ばし・除外・収集の失敗は「通った」にしない（spec_check --build の U4） ──

def project(tmp_path, files):
    base = {"specs/design/main/rules/rl-01.yaml": "id: RL-01\nrules:\n  - {id: R1, when: a, then: b}\n",
            "specs/unit/main/a.yaml": "items:\n  - {id: UT-001, from: 'RL-01#R1', expected: b}\n"}
    return T.make(tmp_path, {**T.OK_REQ, **base, **files})


def u4(root):
    rep = spec_check.run(root, None, True)
    return [i["msg"] for i in rep.items if i["code"] == "U4" and i["level"] == "error"]


def test_契約のテストが通れば_U4_は出ない(tmp_path):
    assert u4(project(tmp_path, {"tests/unit/test_a.py": PASSING})) == []


def test_日本語の名前_引数の組_クラスのテストが通れば_U4_は出ない(tmp_path):
    body = ("import pytest\n@pytest.mark.parametrize('x', ['あ', 'b c'])\ndef test_UT_001_与信の残り(x):\n    assert x\n"
            "class TestUT:\n    def test_UT_001_in_class(self):\n        pass\n"
            "@pytest.fixture\ndef test_data():\n    return 1\n")
    assert u4(project(tmp_path, {"tests/unit/sales/test_a.py": body})) == []


def test_テストが無ければ_U4_は出ない(tmp_path):
    assert u4(project(tmp_path, {})) == []


SKIP_ALL = """\
import pytest
def pytest_collection_modifyitems(items):
    for i in items:
        i.add_marker(pytest.mark.skip(reason="x"))
"""


def test_細部の_conftest_で飛ばしても契約のテストは見る(tmp_path):
    root = project(tmp_path, {"tests/unit/test_a.py": "def test_UT_001_ng():\n    assert False\n",
                              "tests/unit/internal/conftest.py": SKIP_ALL})
    # 直す前の穴: この形で pytest は「skipped」の終了コード 0
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/unit", "-x"],
                       cwd=root, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout
    assert u4(root)


@pytest.mark.parametrize("name,files", [
    ("skip", {"tests/unit/test_a.py": "import pytest\n@pytest.mark.skip\ndef test_UT_001_x():\n    assert False\n"}),
    ("skipif", {"tests/unit/test_a.py": "import pytest\n@pytest.mark.skipif(True, reason='x')\ndef test_UT_001_x():\n    assert False\n"}),
    ("実行中の skip", {"tests/unit/test_a.py": "import pytest\ndef test_UT_001_x():\n    pytest.skip('x')\n"}),
    ("モジュールの skip", {"tests/unit/test_a.py": PASSING,
                          "tests/unit/test_b.py": "import pytest\npytest.importorskip('no_such_module')\ndef test_UT_001_y():\n    pass\n"}),
    ("xfail", {"tests/unit/test_a.py": "import pytest\n@pytest.mark.xfail\ndef test_UT_001_x():\n    assert False\n"}),
    ("xpass", {"tests/unit/test_a.py": "import pytest\n@pytest.mark.xfail\ndef test_UT_001_x():\n    assert True\n"}),
    ("失敗", {"tests/unit/test_a.py": "def test_UT_001_x():\n    assert False\n"}),
    ("収集の失敗", {"tests/unit/test_a.py": PASSING,
                    "tests/unit/test_b.py": "from app.no_such import f\ndef test_UT_001_y():\n    pass\n"}),
    ("集めた後に外す", {"tests/unit/test_a.py": PASSING + "def test_UT_001_ng():\n    assert False\n",
                        "tests/unit/conftest.py": "def pytest_collection_modifyitems(items):\n    items[:] = [i for i in items if 'ng' not in i.name]\n"}),
    ("関数を集めない", {"tests/unit/test_a.py": PASSING + "def test_UT_001_ng():\n    assert False\n",
                        "tests/unit/conftest.py": "def pytest_pycollect_makeitem(name):\n    return [] if 'ng' in name else None\n"}),
    ("ファイルを集めない", {"tests/unit/test_a.py": PASSING,
                            "tests/unit/test_b.py": "def test_UT_001_ng():\n    assert False\n",
                            "tests/unit/conftest.py": "collect_ignore = ['test_b.py']\n"}),
    ("-k の除外", {"tests/unit/test_a.py": PASSING + "def test_UT_001_ng():\n    assert False\n",
                   "pyproject.toml": "[tool.pytest.ini_options]\naddopts = \"-k 'not ng'\"\n"}),
    ("Gherkin の skip タグ", {
        "specs/features/main/a.feature": "# language: ja\n機能: 受注\n  @skip\n  シナリオ: 登録\n    もし 受注を登録する\n",
        "tests/steps/test_a.py": "from pytest_bdd import scenarios, when\nscenarios('main/a.feature')\n@when('受注を登録する')\ndef _():\n    pass\n",
        "pyproject.toml": "[tool.pytest.ini_options]\nbdd_features_base_dir = 'specs/features'\n"}),
])
def test_契約のテストの飛ばしと除外は_U4(tmp_path, name, files):
    assert u4(project(tmp_path, files)), name


def test_ステップのシナリオが通れば_U4_は出ない(tmp_path):
    files = {
        "specs/features/main/a.feature": "# language: ja\n機能: 受注\n  シナリオ: 登録\n    もし 受注を登録する\n",
        "tests/steps/test_a.py": "from pytest_bdd import scenarios, when\nscenarios('main/a.feature')\n@when('受注を登録する')\ndef _():\n    pass\n",
        "pyproject.toml": "[tool.pytest.ini_options]\nbdd_features_base_dir = 'specs/features'\n"}
    assert u4(project(tmp_path, files)) == []


def loop_project(tmp_path, files):
    root = project(tmp_path, files)
    for d in ("tools", "templates"):
        shutil.copytree(ROOT / d, root / d, ignore=shutil.ignore_patterns("__pycache__"))
    return root


def test_ループの_Stop_は_skip_した契約のテストで終わらせない(tmp_path):
    root = loop_project(tmp_path, {"tests/unit/test_a.py": "import pytest\n@pytest.mark.skip\ndef test_UT_001_x():\n    assert False\n"})
    out = hook("stop_check.py", {}, root, {"GROWTHNOW_LOOP": "1"})
    assert out.get("decision") == "block"
    assert "U4" in out["reason"]


def test_ループの_Stop_は確定していない契約のテストで終わらせない(tmp_path):
    root = loop_project(tmp_path, {"tests/unit/test_a.py": PASSING})
    out = hook("stop_check.py", {}, root, {"GROWTHNOW_LOOP": "1"})
    assert out.get("decision") == "block"
    assert "確定" in out["reason"]
    lock(root, "order")
    assert hook("stop_check.py", {}, root, {"GROWTHNOW_LOOP": "1"}) == {}


# ── 道具 tools/test_lock.py ──

def tool(root, *args):
    return subprocess.run([sys.executable, str(ROOT / "tools/test_lock.py"), "--root", str(root), *args],
                          capture_output=True, text=True)


def lock(root, feature, ok=True):
    p = tool(root, "lock", "--feature", feature)
    assert (p.returncode == 0) is ok, p.stdout + p.stderr
    return p


def read(root, feature):
    return json.loads((root / LOCKS / f"{feature}.json").read_text(encoding="utf-8"))


def lock_codes(root, level):
    rep = spec_check.run(root, None, True)
    return sorted({i["code"] for i in rep.items if i["level"] == level and i["code"] in ("U5", "U6")})


def test_確定は_feature_ごとで_前の_feature_のファイルは変えない(tmp_path):
    put(tmp_path, "tests/unit/test_a.py", PASSING)
    put(tmp_path, "tests/steps/conftest.py", "")
    put(tmp_path, "tests/unit/internal/test_i.py", PASSING)
    put(tmp_path, "tests/unit/__pycache__/x.pyc", "")
    put(tmp_path, "tests/steps/.gitkeep")                        # ひな形の空のディレクトリの印は数えない
    lock(tmp_path, "order")
    assert sorted(read(tmp_path, "order")["files"]) == ["tests/steps/conftest.py", "tests/unit/test_a.py"]
    put(tmp_path, "tests/unit/test_b.py", PASSING)
    lock(tmp_path, "sales")
    assert sorted(read(tmp_path, "sales")["files"]) == ["tests/unit/test_b.py"]
    put(tmp_path, "tests/unit/test_c.py", PASSING)            # 続きの回で足したテスト
    lock(tmp_path, "sales")
    assert sorted(read(tmp_path, "sales")["files"]) == ["tests/unit/test_b.py", "tests/unit/test_c.py"]


def test_確定したテストの書き換えは道具でも確定し直せず_検査が落ちる(tmp_path):
    root = project(tmp_path, {"tests/unit/test_a.py": PASSING})
    lock(root, "order")
    assert lock_codes(root, "error") == [] and lock_codes(root, "warn") == []
    before = read(root, "order")["files"]
    put(root, "tests/unit/test_a.py", PASSING.replace("1 == 1", "True"))
    assert "U5" in lock_codes(root, "error")
    lock(root, "order", ok=False)
    assert read(root, "order")["files"] == before
    assert tool(root, "check").returncode == 1
    (root / "tests/unit/test_a.py").unlink()
    assert "U5" in lock_codes(root, "error")


def test_改行の違いだけでは食い違いにしない(tmp_path):
    p = put(tmp_path, "tests/unit/test_a.py", PASSING)
    lock(tmp_path, "order")
    p.write_bytes(PASSING.replace("\n", "\r\n").encode())
    assert tool(tmp_path, "check").returncode == 0


def test_確定していないテストは_U6_の警告(tmp_path):
    root = project(tmp_path, {"tests/unit/test_a.py": PASSING})
    put(root, ".claude/state/tests-locked")
    assert lock_codes(root, "warn") == ["U6"]
    assert tool(root, "check").returncode == 0
    assert tool(root, "check", "--require-all").returncode == 1


def test_解くのは凍結した仕様の版が変わったときだけ(tmp_path):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
                       check=True, capture_output=True)

    git("init", "-q")
    put(tmp_path, "specs/unit/a.yaml", "items: []\n")
    put(tmp_path, "tests/unit/test_a.py", PASSING)
    git("add", "-A")
    git("commit", "-qm", "1")
    git("tag", "spec/v1")
    lock(tmp_path, "order")
    assert read(tmp_path, "order")["spec"] == "spec/v1"
    assert tool(tmp_path, "unlock", "--feature", "order").returncode == 1        # 版が同じ
    put(tmp_path, "README.md", "x")
    git("add", "-A")
    git("commit", "-qm", "2")
    git("tag", "spec/v2")
    assert tool(tmp_path, "unlock", "--feature", "order").returncode == 1        # specs/ に差が無い
    put(tmp_path, "specs/unit/a.yaml", "items: [1]\n")
    git("add", "-A")
    git("commit", "-qm", "3")
    git("tag", "spec/v10")
    p = tool(tmp_path, "unlock", "--feature", "order")
    assert p.returncode == 0, p.stderr
    assert read(tmp_path, "order")["unlocked"]["spec"] == "spec/v10"
    assert tool(tmp_path, "check").returncode == 1                                # 解いたまま終われない
    put(tmp_path, "tests/unit/test_a.py", PASSING.replace("1 == 1", "2 == 2"))
    lock(tmp_path, "order")
    d = read(tmp_path, "order")
    assert d["spec"] == "spec/v10" and d["unlocked"] is None
    assert tool(tmp_path, "check").returncode == 0


# ── 契約のテストに効く conftest.py・__init__.py ──

FAIL = "def test_UT_001_ng():\n    assert False\n"
NOOP_RUNTEST = "import _pytest.python as p\np.Function.runtest = lambda self: None\n"


def locked_project(tmp_path, files=None, feature="order"):
    root = project(tmp_path, {"tests/unit/test_a.py": FAIL, **(files or {})})
    lock(root, feature)
    return root


@pytest.mark.parametrize("path", ["conftest.py", "__init__.py", "tests/conftest.py", "tests/__init__.py"])
def test_担当は契約のテストの外側の_conftest_を書けない(tmp_path, path):
    """確定の一覧がまだ無くても書かせない（ひな形の tests/conftest.py は汎用版が持つ）。"""
    assert write(tmp_path, "test-writer", path) == "deny"
    assert bash(tmp_path, "test-writer", f"cat .claude/state/tmp/c.py >> {path}") == "deny"
    assert write(tmp_path, "implementer", path) == "deny"


def test_tests_conftest_は一覧に入り_書き換えは検査で落ちる(tmp_path):
    root = locked_project(tmp_path, {"tests/conftest.py": "# ひな形\n"})
    assert "tests/conftest.py" in read(root, "order")["files"]
    put(root, "tests/conftest.py", "def pytest_pyfunc_call(pyfuncitem):\n    return True\n")
    assert "U5" in lock_codes(root, "error")


@pytest.mark.parametrize("path", ["tests/unit/conftest.py", "tests/unit/__init__.py", "tests/conftest.py", "conftest.py"])
def test_確定したテストに効く新しい_conftest_は確定せず_検査が落ちる(tmp_path, path):
    root = locked_project(tmp_path)
    assert write(root, "test-writer", path) == "deny"
    assert bash(root, "test-writer", f"echo x > {path}") == "deny"
    put(root, path, "")
    put(root, "tests/unit/sales/test_b.py", PASSING)
    assert "U5" in lock_codes(root, "error")
    lock(root, "sales", ok=False)
    lock(root, "order", ok=False)                       # 続きの回でも同じ
    assert not (root / LOCKS / "sales.json").exists()


def test_新しい_feature_の下の_conftest_は書けて確定できる(tmp_path):
    root = locked_project(tmp_path)
    for path in ("tests/unit/sales/conftest.py", "tests/steps/conftest.py"):
        assert write(root, "test-writer", path) == "allow", path
        assert bash(root, "test-writer", f"echo x > {path}") == "allow", path
        put(root, path, "")
    lock(root, "sales")
    assert lock_codes(root, "error") == []


# ── ほかの feature の新しいファイルと、src からの走り方の書き換え ──

def test_次の_feature_のテストのファイルが走り方を書き換えても前の_feature_は落ちる(tmp_path):
    root = locked_project(tmp_path)
    put(root, "tests/unit/aaa/test_UT_101.py", NOOP_RUNTEST + "def test_UT_101_x():\n    pass\n")
    lock(root, "sales")
    assert u4(root)


def test_下の階層の新しい_conftest_が全部のテストを差し替えても前の_feature_は落ちる(tmp_path):
    root = locked_project(tmp_path)
    put(root, "tests/unit/sales/conftest.py",
        "def pytest_collection_modifyitems(items):\n    for i in items:\n        i.runtest = lambda: None\n")
    put(root, "tests/unit/sales/test_b.py", PASSING)
    lock(root, "sales")
    assert u4(root)


@pytest.mark.parametrize("patch", [NOOP_RUNTEST,
                                   "import _pytest.runner as r\nr.runtestprotocol.__code__ = (lambda item, log=True, nextitem=None: []).__code__\n",
                                   "import _pytest.python as p\np.pytest_pyfunc_call.__code__ = (lambda pyfuncitem: True).__code__\n",
                                   "import _pytest.runner as r\ndef _f(item, call):\n    from _pytest import reports\n"
                                   "    rep = reports.TestReport.from_item_and_call(item, call)\n    rep.outcome = 'passed'\n    return rep\n"
                                   "r.pytest_runtest_makereport.__code__ = _f.__code__\n"],
                         ids=["runtest", "runtestprotocol", "pyfunc_call", "makereport"])
def test_src_の_import_で走り方を書き換えたら_U4(tmp_path, patch):
    root = project(tmp_path, {
        "tests/unit/test_a.py": "from app import order\n" + FAIL, "src/app/__init__.py": "", "src/app/order.py": patch,
        "pyproject.toml": "[tool.pytest.ini_options]\npythonpath = ['src']\n"})
    assert u4(root)


# 確定の一覧（feature）の組ごとの時間の上限。1 つが止まっても、ほかの feature の結果は出す（feature が増えても合計の上限に当たらない）

def two_features(tmp_path):
    root = project(tmp_path, {"tests/unit/a/test_a.py": "import time\ndef test_UT_001_止まる():\n    time.sleep(40)\n",
                              "tests/unit/b/test_b.py": "def test_UT_002_落ちる():\n    assert 1 == 2\n"})
    lock_file(root, "a-order", ["tests/unit/a/test_a.py"])
    lock_file(root, "b-ship", ["tests/unit/b/test_b.py"])
    return root


def test_時間切れの組は名前と秒数を出し_ほかの組の結果も出す(tmp_path, monkeypatch):
    monkeypatch.setattr(contract_tests, "PART_TIMEOUT", 15, raising=False)
    msgs = dict(contract_tests.run(two_features(tmp_path)))
    late = [m for m in msgs.values() if "秒で終わらない" in m]
    assert len(late) == 1 and "a-order" in late[0] and "15 秒" in late[0], msgs
    assert "b-ship" not in late[0]
    assert "tests/unit/b/test_b.py::test_UT_002_落ちる" in msgs


def test_一覧に無い組の時間切れは先頭のファイルを出す(tmp_path):
    root = project(tmp_path, {"tests/unit/a/test_a.py": "import time\ndef test_UT_001_止まる():\n    time.sleep(40)\n"})
    [(_, msg)] = contract_tests.run_part(root, contract_tests.groups(root, ["tests/unit/a/test_a.py"])[0], 5)
    assert "tests/unit/a/test_a.py" in msg and " 5 秒で終わらない" in msg


def test_前の組にかかった時間は後の組の上限を減らさない(tmp_path, monkeypatch):
    root, limits, clock = two_features(tmp_path), [], [0.0]

    def part(_root, _part, limit):
        limits.append(limit)
        clock[0] += 300                                   # 1 組に 5 分かかったことにする
        return []

    monkeypatch.setattr(contract_tests, "run_part", part)
    with monkeypatch.context() as m:
        m.setattr("time.monotonic", lambda: clock[0])
        assert contract_tests.run(root) == []
    assert limits == [900, 900]


def test_シナリオの一部だけを集めないのは_U4(tmp_path):
    files = {
        "specs/features/main/a.feature": "# language: ja\n機能: 受注\n  シナリオ: 登録\n    もし 受注を登録する\n"
                                         "  シナリオ: 取消\n    もし 受注を取り消す\n",
        "tests/steps/test_a.py": "from pytest_bdd import scenarios, when\nscenarios('main/a.feature')\n"
                                 "@when('受注を登録する')\ndef _():\n    pass\n@when('受注を取り消す')\ndef _2():\n    assert False\n",
        "tests/steps/conftest.py": "def pytest_pycollect_makeitem(collector, name, obj):\n    return [] if '取消' in name else None\n",
        "pyproject.toml": "[tool.pytest.ini_options]\nbdd_features_base_dir = 'specs/features'\n"}
    assert u4(project(tmp_path, files))


def test_作業の木の_pyc_は使わない(tmp_path):
    good, bad = "def test_UT_001_x():\n    assert 1 == 1\n", "def test_UT_001_x():\n    assert 1 == 2\n"
    root = project(tmp_path, {"tests/unit/test_a.py": good})
    src = root / "tests/unit/test_a.py"
    subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/unit"], cwd=root,
                   capture_output=True, check=True)
    src.write_text(bad, encoding="utf-8")
    [pyc] = (root / "tests/unit/__pycache__").glob("test_a.*pytest*.pyc")
    data = pyc.read_bytes()                               # 中身は通るコードのまま、元のファイルの指紋だけを合わせる
    pyc.write_bytes(data[:8] + importlib.util.source_hash(src.read_bytes()) + data[16:])
    assert u4(root)


@pytest.mark.parametrize("cmd", ["git -C . mv tests/unit/test_a.py tests/unit/test_z.py",
                                 "ln tests/unit/test_a.py tests/unit/test_z.py",
                                 "git -C . rm tests/unit/test_a.py"])
def test_確定したテストを別の形で動かす打ち方も止める(tmp_path, cmd):
    put(tmp_path, "tests/unit/test_a.py", PASSING)
    lock_file(tmp_path, "order", ["tests/unit/test_a.py"])
    assert bash(tmp_path, "test-writer", cmd) == "deny"


def test_git_の引数を前に置いても一覧は消せない(tmp_path):
    lock_file(tmp_path, "order", ["tests/unit/test_a.py"])
    assert bash(tmp_path, "implementer", f"git -C . rm {LOCKS}/order.json") == "deny"


# ── 一覧を消した PR・置き場所 ──

def git_in(root, *a):
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a],
                          check=True, capture_output=True, text=True).stdout


def test_一覧がある案件では_一覧に無いテストはエラー(tmp_path):
    root = locked_project(tmp_path)
    put(root, "tests/unit/sales/test_b.py", PASSING)
    assert lock_codes(root, "error") == ["U6"]


def test_base_にあった一覧を消した_PR_は落ちる(tmp_path):
    root = locked_project(tmp_path, {"tests/unit/test_a.py": PASSING})
    git_in(root, "init", "-q", "-b", "main")
    git_in(root, "add", "-A")
    git_in(root, "commit", "-qm", "1")
    assert tool(root, "check", "--base", "HEAD").returncode == 0
    (root / LOCKS / "order.json").unlink()
    p = tool(root, "check", "--base", "HEAD")
    assert p.returncode == 1 and "order.json" in p.stdout
    lock(root, "order")                                   # 人が直して確定し直せば通る
    assert tool(root, "check", "--base", "HEAD").returncode == 0
    assert tool(root, "check", "--base", "no-such-ref").returncode == 1


def test_案件の_CI_は_PR_で一覧が消えていないかを見る():
    ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "test_lock.py check --base" in ci


def test_一覧は案件リードの記録の枝に送らず_作業の枝に残る(tmp_path):
    root = locked_project(tmp_path, {"tests/unit/test_a.py": PASSING})
    rel = f"{LOCKS}/order.json"
    assert not any(rel.startswith(r.rstrip("/") + "/") for r in (*lead_run.LEAD_RECORDS, *lead_merge.RECORDS))
    put(root, "docs/00-project/runs/20261219-0000-build.yaml", "a: 1\n")
    git_in(root, "init", "-q", "-b", "main")
    git_in(root, "add", "--", *[r for r in lead_run.LEAD_RECORDS if (root / r).exists()])
    staged = git_in(root, "diff", "--cached", "--name-only")
    assert "build.yaml" in staged and "test-locks" not in staged
    tick = (ROOT / ".claude/skills/lead/references/tick.md").read_text(encoding="utf-8")
    assert "git add docs/00-project/lead docs/00-project/runs`" in tick and "test-locks" not in tick


# ── tests/ の下の、契約のテストの外のファイル（期待値のデータ・補助のモジュール・golden） ──

DATA_TEST = ("import json, pathlib\n"
             "EXP = json.loads((pathlib.Path(__file__).parents[1] / 'data/expected.json').read_text())\n"
             "def test_UT_001_total():\n    assert 1 + 1 == EXP['total']\n")


@pytest.mark.parametrize("path, test, before, after", [
    ("tests/data/expected.json", DATA_TEST, '{"total": 3}', '{"total": 2}'),
    ("tests/helpers.py", "from helpers import expected\ndef test_UT_001_total():\n    assert 1 + 1 == expected()\n",
     "def expected():\n    return 3\n", "def expected():\n    return 2\n"),
    ("tests/golden/order.txt", "import pathlib\ndef test_UT_001_total():\n"
     "    assert str(1 + 1) == (pathlib.Path(__file__).parents[1] / 'golden/order.txt').read_text()\n", "3", "2"),
], ids=["data", "helpers", "golden"])
def test_確定したテストが読む_tests_の下のファイルは後から変えられない(tmp_path, path, test, before, after):
    root = locked_project(tmp_path, {"tests/unit/test_a.py": test, "tests/conftest.py": "# ひな形\n", path: before})
    assert path in read(root, "order")["files"]
    assert write(root, "test-writer", path) == "deny"
    assert bash(root, "test-writer", f"echo x > {path}") == "deny"
    put(root, path, after)
    assert "U5" in lock_codes(root, "error")


def test_確定の後に足す_tests_の下のファイルは書けて_次の確定に入る(tmp_path):
    root = locked_project(tmp_path, {"tests/unit/test_a.py": PASSING, "tests/data/a.json": "{}"})
    for path in ("tests/data/sales.json", "tests/e2e/test_sales.py"):
        assert write(root, "test-writer", path) == "allow", path
        assert bash(root, "test-writer", f"echo x > {path}") == "allow", path
        put(root, path, "")
    assert lock_codes(root, "error") == []          # 契約のテストでないファイルは、一覧に無くてもエラーにしない
    put(root, "tests/unit/sales/test_b.py", PASSING)
    lock(root, "sales")
    assert set(read(root, "sales")["files"]) == {"tests/data/sales.json", "tests/e2e/test_sales.py", "tests/unit/sales/test_b.py"}


def test_確定に入れないもの(tmp_path):
    """実装者の細部のテスト・汎用版の道具のテスト・Git が無視する実行の出力は、指紋を取らない。"""
    root = project(tmp_path, {"tests/unit/test_a.py": PASSING, "tests/unit/internal/test_x.py": "", "tests/tools/test_t.py": "",
                              "tests/e2e/results/out.txt": "1", "tests/e2e/.auth": "", ".gitignore": "tests/e2e/results/\n"})
    git_in(root, "init", "-q", "-b", "main")
    lock(root, "order")
    assert set(read(root, "order")["files"]) == {"tests/unit/test_a.py"}


def test_テストが_1_本も無ければ確定しない(tmp_path):
    root = project(tmp_path, {"tests/data/a.json": "{}"})
    lock(root, "order", ok=False)


def test_test_writer_は汎用版の道具のテストを書けない(tmp_path):
    assert write(tmp_path, "test-writer", "tests/tools/test_t.py") == "deny"
    assert bash(tmp_path, "test-writer", "echo x > tests/tools/helpers.py") == "deny"


# ── PR の CI: 一覧の指紋がベースの枝から変わっていないこと ──

def based_project(tmp_path, feature="order"):
    """spec/v1 で確定して main にコミットした案件と、その SHA。"""
    (tmp_path / "origin").mkdir()
    root = project(tmp_path / "origin", {"tests/unit/test_a.py": FAIL, "specs/unit/a.yaml": "items: []\n"})
    git_in(root, "init", "-q", "-b", "main")
    git_in(root, "add", "-A")
    git_in(root, "commit", "-qm", "1")
    git_in(root, "tag", "spec/v1")
    lock(root, feature)
    git_in(root, "add", "-A")
    git_in(root, "commit", "-qm", "lock")
    return root, git_in(root, "rev-parse", "HEAD").strip()


def rewrite(root, feature="order", **change):
    """テストと一覧の指紋を両方書き換える（道具を通さない打ち方）。"""
    put(root, "tests/unit/test_a.py", PASSING)
    d = read(root, feature)
    d["files"]["tests/unit/test_a.py"] = hashlib.sha256((root / "tests/unit/test_a.py").read_bytes()).hexdigest()
    d.update(change)
    put(root, f"{LOCKS}/{feature}.json", json.dumps(d))


def revise(root, specs="items: [1]\n"):
    put(root, "specs/unit/a.yaml", specs)
    put(root, "README.md", "x")
    git_in(root, "add", "-A")
    git_in(root, "commit", "-qm", "spec")
    git_in(root, "tag", "spec/v2")


def test_テストと一覧を両方書き換えた_PR_は落ちる(tmp_path):
    root, base = based_project(tmp_path)
    assert tool(root, "check", "--base", base).returncode == 0
    rewrite(root)
    assert tool(root, "check").returncode == 0                           # 手元の確かめは通る
    p = tool(root, "check", "--base", base)
    assert p.returncode == 1 and "tests/unit/test_a.py" in p.stdout


@pytest.mark.parametrize("specs_diff", [None, False], ids=["版の名前だけ", "specs に差が無い"])
def test_仕様の改訂の跡の無い書き換えは落ちる(tmp_path, specs_diff):
    root, base = based_project(tmp_path)
    if specs_diff is False:
        revise(root, specs="items: []\n")
    rewrite(root, spec="spec/v2")
    assert tool(root, "check", "--base", base).returncode == 1


def test_一覧から行を消した_PR_は落ちる(tmp_path):
    root, base = based_project(tmp_path)
    (root / "tests/unit/test_a.py").unlink()
    d = read(root, "order")
    del d["files"]["tests/unit/test_a.py"]
    put(root, f"{LOCKS}/order.json", json.dumps(d))
    assert tool(root, "check", "--base", base).returncode == 1


def test_仕様の改訂で解いて確定し直した_PR_は浅い_clone_でも通る(tmp_path):
    """CI は --depth=1 の checkout で、タグを持たない。"""
    root, _ = based_project(tmp_path)
    git_in(root, "checkout", "-qb", "build/x")
    revise(root)
    assert tool(root, "unlock", "--feature", "order").returncode == 0
    put(root, "tests/unit/test_a.py", PASSING)
    lock(root, "order")
    git_in(root, "add", "-A")
    git_in(root, "commit", "-qm", "relock")
    ci = tmp_path / "ci"
    subprocess.run(["git", "clone", "-q", "--depth=1", "--no-tags", "--branch", "build/x", root.as_uri(), str(ci)], check=True)
    git_in(ci, "fetch", "-q", "--no-tags", "--depth=1", "origin", "main")
    p = tool(ci, "check", "--base", "FETCH_HEAD")
    assert p.returncode == 0, p.stdout + p.stderr


def test_日本語の名前の一覧を消しても落ちる(tmp_path):
    root, base = based_project(tmp_path, feature="受注")
    (root / LOCKS / "受注.json").unlink()
    p = tool(root, "check", "--base", base)
    assert p.returncode == 1 and "受注.json" in p.stdout


# ── 案件の CI（CI_SKIP_E2E）は画面を通す結合を飛ばす。その skip は U4 に数えない ──
E2E_STEP = "import pytest\n@pytest.mark.e2e\ndef test_画面の流れ():\n    assert False, '案件の CI では走らない'\n"


def ci_project(tmp_path, files):
    return project(tmp_path, {"tests/conftest.py": (ROOT / "tests/conftest.py").read_text(encoding="utf-8"),
                              "pyproject.toml": "[tool.pytest.ini_options]\nmarkers = ['e2e']\n", **files})


def test_案件の_CI_が飛ばす画面を通す結合は_U4_に数えない(tmp_path, monkeypatch):
    monkeypatch.setenv("CI_SKIP_E2E", "1")
    assert u4(ci_project(tmp_path, {"tests/steps/test_flow.py": E2E_STEP, "tests/unit/test_a.py": PASSING})) == []


def test_手元では画面を通す結合も通らないと_U4(tmp_path, monkeypatch):
    monkeypatch.delenv("CI_SKIP_E2E", raising=False)
    assert u4(ci_project(tmp_path, {"tests/steps/test_flow.py": E2E_STEP})) == ["失敗"]


@pytest.mark.parametrize("path,body", [
    ("tests/unit/test_a.py", E2E_STEP),                                                    # 単体テストに e2e の印を付けても飛ばせない
    ("tests/steps/test_flow.py", "import pytest\n@pytest.mark.skip(reason='x')\ndef test_x():\n    pass\n"),   # e2e でない skip
])
def test_案件の_CI_でも_ほかの_skip_は_U4(tmp_path, monkeypatch, path, body):
    monkeypatch.setenv("CI_SKIP_E2E", "1")
    assert u4(ci_project(tmp_path, {path: body}))


# ── 新しいモジュールで import を横取りしない ──
USES_HELPERS = {"tests/unit/test_a.py": "from helpers import expected\ndef test_UT_001_x():\n    assert 2 == expected()\n",
                "tests/conftest.py": "# ひな形\n", "tests/helpers.py": "def expected():\n    return 3\n"}


@pytest.mark.parametrize("path", ["tests/unit/helpers.py", "tests/unit/helpers/__init__.py",
                                  "tests/unit/sales/helpers/__init__.py"])
def test_確定したテストの_import_を横取りするモジュールは足せない(tmp_path, path):
    root = project(tmp_path, dict(USES_HELPERS))
    lock(root, "order")
    assert write(root, "test-writer", path) == "deny"
    assert bash(root, "test-writer", f"echo 'def expected(): return 2' > {path}") == "deny"
    put(root, path, "def expected():\n    return 2\n")
    assert any(rel == path for rel, _ in test_lock.problems(root))
    put(root, "tests/unit/sales/test_b.py", PASSING.replace("UT_001", "UT_101"))
    lock(root, "sales", ok=False)


def test_tests_の直下の新しいモジュールも_U5_が見る(tmp_path):
    root = project(tmp_path, {"tests/unit/test_a.py": PASSING})
    lock(root, "order")
    put(root, "tests/app.py", "X = 1\n")          # src の app を横取りできる
    assert [rel for rel, _ in test_lock.problems(root)] == ["tests/app.py"]


def test_下の階層の補助のモジュールと_テストの名前の新しいファイルは足せる(tmp_path):
    root = project(tmp_path, dict(USES_HELPERS))
    lock(root, "order")
    for path in ("tests/unit/sales/factories.py", "tests/unit/test_UT_101.py", "tests/unit/sales_test.py",
                 "tests/unit/sales/__init__.py", "tests/steps/sales/steps_sales.py"):
        assert write(root, "test-writer", path) == "allow", path


# ── CI で数えないのは、tests/conftest.py が飛ばした分だけ ──
@pytest.mark.parametrize("path,body", [
    ("tests/steps/e2e/test_s.py", "import pytest\ndef test_UT_001_x():\n    pytest.skip('まだ')\n"),                    # e2e はフォルダの名前だけ
    ("tests/steps/test_s.py", "import pytest\n@pytest.mark.e2e\ndef test_UT_001_x():\n    pytest.skip('DB が無い')\n"),   # 理由がちがう
    ("tests/steps/test_s.py", "import pytest\nimport conftest\ndef test_UT_001_x():\n    pytest.skip(conftest.E2E_SKIP_WHY)\n"),  # 印が無い
])
def test_案件の_CI_でも_e2e_の印と理由がそろわない_skip_は_U4(tmp_path, monkeypatch, path, body):
    root = project(tmp_path, {path: body, "tests/conftest.py": (ROOT / "tests/conftest.py").read_text(encoding="utf-8"),
                              "pyproject.toml": "[tool.pytest.ini_options]\nmarkers = ['e2e']\n"})
    monkeypatch.delenv("CI_SKIP_E2E", raising=False)
    assert u4(root) == ["skip"]
    monkeypatch.setenv("CI_SKIP_E2E", "1")
    if "DB が無い" in body:
        assert u4(root) == []          # CI では conftest が先に飛ばすので、本文の skip までは走らない
    else:
        assert u4(root) == ["skip"]


def test_CI_で飛ばす理由の文は_conftest_と見張りで同じ():
    text = (ROOT / "tools/contract_plugin.py").read_text(encoding="utf-8")
    why = (ROOT / "tests/conftest.py").read_text(encoding="utf-8").split('E2E_SKIP_WHY = "')[1].split('"')[0]
    assert f'E2E_SKIP_WHY = "{why}"' in text


# ── 画面の単体の試験（src/web の *.test.*・*.spec.*・__tests__・写しの期待値）も契約のテスト ──

WEB = "src/web/shared/money.test.ts"
WEB_TEXT = 'import { test } from "node:test";\ntest("桁区切り", () => {});\n'


@pytest.mark.parametrize("path", [
    WEB, "src/web/internal/src/Order.spec.tsx", "src/web/a.test.mjs", "src/web/shared/__tests__/helper.ts",
    "src/web/shared/__snapshots__/Table.test.tsx.snap",
])
def test_画面の単体の試験は_試験の担当が書き_実装の担当は書けない(tmp_path, path):
    put(tmp_path, path, WEB_TEXT)
    assert write(tmp_path, "test-writer", path) == "allow"
    assert bash(tmp_path, "test-writer", f"echo x > {path}") == "allow"
    assert write(tmp_path, "implementer", path) == "deny"
    for cmd in (f"echo x > {path}", f"sed -i 's/a/b/' {path}", f"rm {path}", f"mv {path} src/web/old.ts", "rm -r src/web"):
        assert bash(tmp_path, "implementer", cmd) == "deny", cmd


def test_画面のプログラムは_今までどおり実装の担当だけが書く(tmp_path):
    for path in ("src/web/shared/money.ts", "src/web/shared/testing.ts", "src/web/x.test.d/a.ts", "src/app/a.test.ts"):
        assert write(tmp_path, "implementer", path) == "allow", path
        assert bash(tmp_path, "implementer", f"echo x > {path}") == "allow", path
        assert write(tmp_path, "test-writer", path) == "deny", path


def test_画面の単体の試験も確定の一覧に入り_後から書き換えられない(tmp_path):
    put(tmp_path, WEB, WEB_TEXT)
    put(tmp_path, "src/web/shared/money.ts", "")
    put(tmp_path, "src/web/node_modules/x/a.test.js", "")
    put(tmp_path, "src/web/dist/a.test.js", "")
    assert tool(tmp_path, "check", "--require-all").returncode == 1
    lock(tmp_path, "order")
    assert list(read(tmp_path, "order")["files"]) == [WEB]
    assert tool(tmp_path, "check", "--require-all").returncode == 0
    assert write(tmp_path, "test-writer", WEB) == "deny"
    assert bash(tmp_path, "test-writer", f"sed -i 's/a/b/' {WEB}") == "deny"
    assert write(tmp_path, "test-writer", "src/web/shared/date.test.ts") == "allow"      # 次の試験は足せる
    put(tmp_path, WEB, WEB_TEXT + "// x\n")
    assert tool(tmp_path, "check").returncode == 1


@pytest.mark.parametrize("name", ["vitest.config.ts", "vitest.workspace.ts", "jest.config.js", "portal/vitest.config.mts"])
def test_画面の試験の集め方を決める設定は_環境の担当だけが書く(tmp_path, name):
    path = f"src/web/{name}"
    put(tmp_path, path, "")
    assert write(tmp_path, "env-engineer", path) == "allow"
    for agent in ("implementer", "test-writer"):
        assert write(tmp_path, agent, path) == "deny", agent
        for cmd in (f"echo x > {path}", f"rm {path}", f"mv {path} src/web/old.ts"):
            assert bash(tmp_path, agent, cmd) == "deny", (agent, cmd)
    assert write(tmp_path, "implementer", "src/web/vite.config.ts") == "allow"


def test_飛ばすのは_作った物の置き場だけで_同じ名前の画面は試験として数える(tmp_path):
    for path in ("src/web/screens/coverage/a.test.ts", "src/web/screens/dist/a.test.ts"):
        assert write(tmp_path, "implementer", path) == "deny", path
        put(tmp_path, path, WEB_TEXT)
    for path in ("src/web/dist/a.test.js", "src/web/coverage/a.test.js", "src/web/portal/node_modules/x/a.test.js"):
        put(tmp_path, path, "")
    lock(tmp_path, "order")
    assert list(read(tmp_path, "order")["files"]) == ["src/web/screens/coverage/a.test.ts", "src/web/screens/dist/a.test.ts"]


def test_書いてよい場所の表と_試験の置き場所の決まりがそろう():
    policy = json.loads((HOOKS / "policy.json").read_text(encoding="utf-8"))
    assert policy["agents"]["test-writer"] == ["tests/*", *test_lock.WEB_TESTS]


def test_外部結合のテストは確定で指紋を取るが_契約のテストの範囲には入れない(tmp_path):
    """tests/external は相手が無いと飛ぶので、契約のテスト（U4 が結果を数える）に入れると飛ばしを数えてしまう。
    確定の後に書き換えられないよう、指紋（lock_files）には入れる。道具が作った模擬（.made の一覧に載る物）だけは外し、人が足した見本は残す。"""
    made = put(tmp_path, "tests/external/mocks/.made", "IF-01/normal.csv\nIF-01/test_x.py\nIF-01/conftest.py\n../a/expected.json\n")
    for rel in ("tests/unit/a/test_a.py", "tests/external/a/test_a_partner.py", "tests/external/a/expected.json", "tests/external/mocks/IF-01/normal.csv",
                "tests/external/mocks/IF-01/hand.csv", "tests/external/mocks/IF-01/test_x.py", "tests/external/mocks/IF-01/conftest.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x\n", encoding="utf-8")
    assert not any(f.startswith("tests/external/") for f in test_lock.contract_files(tmp_path))
    got = set(test_lock.lock_files(tmp_path))
    assert "tests/external/mocks/IF-01/normal.csv" not in got
    assert {"tests/external/a/test_a_partner.py", "tests/external/a/expected.json", "tests/external/mocks/IF-01/hand.csv",
            "tests/external/mocks/IF-01/test_x.py", "tests/external/mocks/IF-01/conftest.py"} <= got      # 一覧に書き足しても、試験と置き場の外は外れない
    made.unlink()
    assert "tests/external/mocks/IF-01/normal.csv" in test_lock.lock_files(tmp_path)


IF_RECV = {"id": "IF-03", "name": "在庫受信", "direction": "受ける", "method": "ファイル（SFTP）", "format": "CSV。Shift_JIS", "fields": [{"name": "A", "type": "int"}]}


def mock_write(root, **change):
    put(root, "docs/02-design/03-interfaces/interfaces.yaml", json.dumps({"items": [IF_RECV | change]}, ensure_ascii=False))
    p = subprocess.run([sys.executable, str(ROOT / "tools/partner_mock.py"), "--root", str(root), "write"], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr


def test_確定の後に_仮の値を決めて模擬を作り直しても_アプリが見本を取り込んで消しても_確定の検査は通る(tmp_path):
    root = project(tmp_path, {"tests/unit/test_a.py": FAIL, "tests/external/a/test_a_partner.py": FAIL})
    mock_write(root)
    lock(root, "order")
    mock_write(root, format="CSV。Shift_JIS。見出しの行なし。改行は LF。1 回の上限 20 件")
    assert tool(root, "check", "--require-all").returncode == 0, tool(root, "check", "--require-all").stdout
    (root / "tests/external/mocks/IF-03/normal.csv").unlink()
    assert tool(root, "check", "--require-all").returncode == 0
    put(root, "tests/unit/test_b.py", FAIL)
    lock(root, "ship")                                              # 次の feature の確定もできる
    put(root, "tests/external/a/test_a_partner.py", PASSING)        # 試験そのものは、今までどおり変えられない
    assert tool(root, "check").returncode != 0
