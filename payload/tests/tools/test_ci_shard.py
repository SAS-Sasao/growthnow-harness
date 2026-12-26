"""CI のテストの組分け（tools/ci_shard.py）。どの組にも入らないファイル（＝誰も回さないテスト）を作らない。"""
import json
import pathlib

import pytest

import ci_scope
import ci_shard as S

REPO = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture
def project(tmp_path, monkeypatch):
    """道具のテストが 3 本と、案件のテストが 1 本の案件。"""
    for rel in ("tests/tools/test_render.py", "tests/tools/test_a.py", "tests/tools/sub/b_test.py", "tests/unit/test_app.py",
                "tests/tools/helper.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("", encoding="utf-8")
    monkeypatch.setattr(S, "ROOT", tmp_path)
    return tmp_path


def printed(capsys, *argv) -> list[str]:
    assert S.main([str(a) for a in argv]) == 0
    return capsys.readouterr().out.split()


@pytest.mark.parametrize("count", [1, 2, S.SHARDS, 7])
def test_道具のテストのファイルは全部_ちょうど_1_つの組に入る(count, capsys):
    every = sorted(p.relative_to(REPO).as_posix() for p in (REPO / "tests/tools").rglob("test_*.py"))
    got = [f for i in range(1, count + 1) for f in printed(capsys, i, count, "--under", "tests/tools")]
    assert every and sorted(got) == every


def test_目安の秒の無い新しいファイルも_1_回だけ入る():
    new = [f"tests/tools/test_new_{i}.py" for i in range(9)]
    assert not {p.rsplit("/", 1)[-1] for p in new} & set(S.SECONDS)
    groups = S.split(4, [*S.files(REPO, "tests/tools"), *new])
    flat = [f for g in groups for f in g]
    assert all(flat.count(n) == 1 for n in new) and len(flat) == len(set(flat))


def test_目安の一番重い組は_平均の_1_2_倍か_一番重いファイルまで():
    paths = S.files(REPO, "tests/tools")
    totals = [sum(map(S.seconds, g)) for g in S.split(S.SHARDS, paths)]
    assert max(totals) <= max(1.2 * sum(totals) / len(totals), max(map(S.seconds, paths)))


def test_目安の表のファイルは全部ある():
    names = {p.rsplit("/", 1)[-1] for p in S.files(REPO)}
    assert not set(S.SECONDS) - names, "名前を変えたか消した。tools/ci_shard.py の SECONDS を直す"


def test_light_は重いファイルだけを外し_full_は外さない(capsys):
    full = printed(capsys, 1, 1, "--under", "tests/tools")
    light = printed(capsys, 1, 1, "--under", "tests/tools", "--scope", "light")
    assert set(full) - set(light) == {f"tests/tools/{n}" for n in ci_scope.HEAVY} and set(light) < set(full)


@pytest.mark.parametrize("argv", [["0", "3"], ["4", "3"], ["1", "0"]])
def test_無い組を指せば失敗にし_何も出さない(argv, capsys):
    """空のまま pytest に渡すと、範囲の指定が無いので全件を回してしまう。"""
    assert S.main(argv) == 1 and not capsys.readouterr().out


def plan(monkeypatch, capsys, scope_env, changed, head="work") -> dict:
    monkeypatch.setenv("CI_SCOPE", scope_env)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_HEAD_REF", head)
    monkeypatch.delenv("GITHUB_EVENT_PATH", raising=False)
    monkeypatch.setattr(ci_scope, "changed_files", lambda root, event, payload: changed)
    assert S.main(["--plan", "--under", "tests/tools"]) == 0
    out = dict(line.split("=", 1) for line in capsys.readouterr().out.splitlines())
    assert set(out) == {"scope", "count", "shards"}
    assert json.loads(out["shards"]) == list(range(1, int(out["count"]) + 1))   # matrix にそのまま渡す
    return out


def test_全部を回すときは決まった数の組に分け_ふだんの_PR_は絞って_量に合う組に分ける(monkeypatch, capsys):
    sync = plan(monkeypatch, capsys, "auto", ["docs/a.yaml"], ci_scope.SYNC_PREFIX + "0.9.0-abc1234")
    assert (sync["scope"], int(sync["count"])) == ("full", S.SHARDS)
    assert plan(monkeypatch, capsys, "auto", ["tools/render.py"])["scope"] == "full"
    assert plan(monkeypatch, capsys, "auto", None)["scope"] == "full"            # 変わったファイルが分からない
    assert plan(monkeypatch, capsys, "", ["docs/a.yaml"])["scope"] == "full"     # auto でなければ絞らない
    light = plan(monkeypatch, capsys, "auto", ["docs/a.yaml"])
    paths = S.in_scope(S.files(REPO, "tests/tools"), "light")
    count = int(light["count"])
    assert light["scope"] == "light" and 1 < count < S.SHARDS
    # 1 組に固定していたとき、重い日に 30 分の制限で切られた。どの組も目安の量に収める
    assert max(sum(map(S.seconds, g)) for g in S.split(count, paths)) <= S.GROUP_SECONDS


def test_ふだんの_PR_の組の数は_量が少なければ_1_組で_多くても全部を回すときの数まで(monkeypatch):
    monkeypatch.setattr(S, "SECONDS", {})
    one = ["tests/tools/test_a.py"]
    assert S.light_count(one) == 1 and S.light_count([]) == 0
    many = [f"tests/tools/test_{i}.py" for i in range(S.GROUP_SECONDS * 20)]
    assert S.light_count(many) == S.SHARDS


def test_組の数はファイルの数を超えない(project, monkeypatch, capsys):
    assert S.files(project, "tests/tools") == ["tests/tools/sub/b_test.py", "tests/tools/test_a.py", "tests/tools/test_render.py"]
    assert plan(monkeypatch, capsys, "auto", None)["count"] == "3"


@pytest.mark.parametrize("changed", [None, ["docs/a.yaml"]], ids=["全部", "ふだんの PR"])
def test_道具の試験のファイルが_1_つも無ければ_範囲の判定が落ちる(project, monkeypatch, capsys, changed):
    """0 組で成功を返すと、道具の試験が 1 本も回らないまま必須の検査が緑になる。"""
    for p in (project / "tests/tools").rglob("*.py"):
        p.unlink()
    monkeypatch.setenv("CI_SCOPE", "auto")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_HEAD_REF", "work")
    monkeypatch.setattr(ci_scope, "changed_files", lambda root, event, payload: changed)
    assert S.main(["--plan", "--under", "tests/tools"]) == 1
    got = capsys.readouterr()
    assert not got.out and "tests/tools にテストのファイルが無い" in got.err


LOG = """12.00s call     tests/tools/test_new_big.py::test_a
80.50s call     tests/tools/test_new_big.py::test_b[x]
1.50s setup    tests/tools/test_new_big.py::test_b[x]
700.00s call     tests/tools/test_render.py::test_c
2.00s call     tests/tools/test_new_small.py::test_d
100 passed in 60.00s
"""


def test_実測が目安と大きくずれたファイルだけを知らせる(tmp_path, monkeypatch, capsys):
    """目安が古いと 1 つの組だけが遅くなり、全体の待ちが延びる。落としはしない。"""
    monkeypatch.setattr(S, "SECONDS", {"test_render.py": 746, "test_gone_fast.py": 300})
    log = tmp_path / "pytest.txt"
    log.write_text(LOG + "20.00s call     tests/tools/test_gone_fast.py::test_e\n", encoding="utf-8")
    assert S.main(["--measured", str(log)]) == 0
    out = capsys.readouterr().out
    assert "test_new_big.py: 目安 3 秒・実測 94 秒" in out and "test_gone_fast.py: 目安 300 秒・実測 20 秒" in out
    assert "test_render.py" not in out and "test_new_small.py" not in out
    assert out.count("::warning") == 2


def test_実測の行が_1_つも読めなければ失敗にする(tmp_path, capsys):
    """pytest の出力の形が変わると、ずれが無いように見え続ける。"""
    log = tmp_path / "pytest.txt"
    log.write_text("100 passed in 60.00s\n", encoding="utf-8")
    assert S.main(["--measured", str(log)]) == 1 and "読めない" in capsys.readouterr().err
