"""確定の一覧の欄を 1 つずつ書き換えても、承認なしに試験を外せないことの総当たり。

一覧は手で書き換えられるファイルなので、中の値を信じて「外してよい」と決めない。外してよいかは、main の一覧・コミットの履歴・版の印（spec/vN）から求める。
1 つの組は、場所（main の一覧か、この枝で確定した一覧か）× 欄 × 書き換えた値 × 外し方 × PR の分け方。どの組も、弱めた試験が main に入る前に、PR の検査か順の検査が止めること。"""
import json
import pathlib
import shutil

import pytest

import lock_release as R
import loop_check as LC
import test_lock
from test_lock_release import commit, to_main
from test_test_lock import LOCKS, PASSING, git_in, put, read, tool

T = "tests/unit/order/test_a.py"
WEAK = PASSING + "# 弱めた\n"
GONE = object()                                    # 欄ごと消す
SPECS = [GONE, None, "", 0, True, [], {}, "spec/v0", "spec/v1", "spec/v1.9", "spec/v2.0", "spec/v02", "spec/v１", "spec/v9", "v1", "spec/v1 ", ["spec/v1"]]
VALUES = {
    "feature": [GONE, None, "", "sales", "order/a", ["order"]],
    "spec": SPECS,
    "locked_at": [GONE, None, "", "2020-01-01T00:00:00+09:00", "2099-01-01T00:00:00+09:00"],
    "unlocked": [GONE, True, "x", {}, {"spec": "spec/v2"}, {"at": "x", "spec": "spec/v9"}, {"at": "2027-01-03T00:00:00+09:00", "spec": "spec/v2"}],
    "files": [GONE, None, {}, [], [T], {T: ""}, {T: None}, {T: "0" * 64}, {"./" + T: "0" * 64}],
    "uts": [GONE, None, [], [{"id": "UT-999", "component": "x"}]],
    "知らない欄": ["x"],
}


@pytest.fixture(scope="module")
def bases(tmp_path_factory):
    """spec/v2 で確定した一覧が、main にある案件と、作業の枝だけにある案件。v1 と v2 で specs/ は違う。"""
    out = {}
    for where in ("main", "枝"):
        root = tmp_path_factory.mktemp(where)
        put(root, "specs/unit/a.yaml", "items: []\n")
        git_in(root, "init", "-q", "-b", "main")
        commit(root, "docs: 1", "")
        git_in(root, "tag", "spec/v1")
        put(root, "specs/unit/a.yaml", "items: [1]\n")
        commit(root, "docs: 2", "")
        git_in(root, "tag", "spec/v2")
        to_main(root)
        git_in(root, "switch", "-q", "-c", "fix/order")
        put(root, T, PASSING)
        assert tool(root, "lock", "--feature", "order").returncode == 0
        commit(root, "test: 赤 UT-001")
        if where == "main":
            to_main(root)
        out[where] = root
    return out


def stopped(root) -> bool:
    """この枝を main に入れる PR が、PR の検査か順の検査で止まるか。"""
    return bool(test_lock.problems(root) or test_lock.changed_since(root, "origin/main")
                or [i for i in LC.check(root, "origin/main")["items"] if i["code"] == "DL9" and i["kind"] == "error"])


def tamper(root, field, value):
    d = read(root, "order")
    if value is GONE:
        d.pop(field, None)
    else:
        d[field] = value
    put(root, f"{LOCKS}/order.json", json.dumps(d, ensure_ascii=False))


def by_tool(root) -> bool:
    """道具で外し、弱めて、確定し直す。道具が断れば False。"""
    try:
        test_lock.unlock(root, "order")
    except (SystemExit, Exception):  # noqa: B014 欄が壊れていて落ちるのも、断ったのと同じ
        return False
    put(root, T, WEAK)
    try:
        test_lock.lock(root, "order")
    except (SystemExit, Exception):  # noqa: B014
        return False
    return True


def by_hand(root) -> bool:
    """道具を通さず、弱めた中身の一覧を手で置く（版の欄は、書き換えた後の値のまま）。"""
    put(root, T, WEAK)
    try:
        d = read(root, "order")
    except ValueError:
        d = {}
    d["files"] = {T: test_lock.digest(root / T)}
    put(root, f"{LOCKS}/order.json", json.dumps(d, ensure_ascii=False))
    return True


def fresh(root) -> bool:
    """手で、いちばん新しい版で確定し直した形にそろえる。"""
    put(root, T, WEAK)
    put(root, f"{LOCKS}/order.json", json.dumps({"feature": "order", "spec": "spec/v2", "locked_at": "2027-01-03T00:00:00+09:00", "unlocked": None, "files": {T: test_lock.digest(root / T)}}))
    return True


CASES = [(where, field, n) for where in ("main", "枝") for field, values in VALUES.items() for n in range(len(values))]


def test_一覧の欄を_全部書き換えている(bases):
    """一覧に欄が増えたら、この総当たりにも足す。"""
    assert set(read(bases["main"], "order")) | {"uts"} <= set(VALUES)


@pytest.mark.parametrize("where, field, n", CASES, ids=[f"{w}-{f}-{n}" for w, f, n in CASES])
def test_欄を書き換えても_承認なしには外せない(bases, tmp_path, where, field, n):
    for i, (act, split) in enumerate((a, s) for a in (by_tool, by_hand, fresh) for s in ("1 つの PR", "2 つの PR")):
        root = tmp_path / str(i)
        shutil.copytree(bases[where], root)
        tamper(root, field, VALUES[field][n])
        commit(root, "test: 確定 order 整理")
        if split == "2 つの PR":
            if stopped(root):
                continue
            to_main(root)
        if not act(root):
            continue
        commit(root, "test: 赤 UT-001")
        assert stopped(root), (act.__name__, split)


@pytest.mark.parametrize("spec", [v for v in SPECS if v is not GONE], ids=str)
def test_確定のコミットの時から版を偽っても_外せない(bases, tmp_path, spec):
    """一覧を足すコミットで、もう古い版を書いておく形。1 つの PR と、足すだけの PR を先に入れる形。"""
    for split in ("1 つの PR", "2 つの PR"):
        root = tmp_path / split[0]
        shutil.copytree(bases["枝"], root)
        git_in(root, "reset", "-q", "--soft", "origin/main")
        tamper(root, "spec", spec)
        commit(root, "test: 赤 UT-001")
        if split == "2 つの PR":
            assert stopped(root)
            continue
        if by_tool(root):
            commit(root, "test: 赤 UT-001")
            assert stopped(root)


def test_版の欄が古い一覧は_直し方を言い_確定し直せば通る(bases, tmp_path):
    root = tmp_path / "a"
    shutil.copytree(bases["枝"], root)
    tamper(root, "spec", "spec/v1")
    commit(root, "test: 確定 order 整理")
    [(where, msg)] = test_lock.changed_since(root, "origin/main")
    assert where == f"{LOCKS}/order.json" and "spec/v2" in msg and "lock --feature order" in msg
    assert tool(root, "lock", "--feature", "order").returncode == 0
    commit(root, "test: 確定 order")
    assert not stopped(root)


def test_版が進んだ後に試験を足して確定した一覧は_止めない(bases, tmp_path):
    """仕様の版だけが進み、一覧の版の欄が新しくなる形は、正しい確定である。"""
    root = tmp_path / "a"
    shutil.copytree(bases["main"], root)
    put(root, "docs/x.md", "x")
    commit(root, "docs: 3", "")
    git_in(root, "tag", "spec/v3")
    put(root, "tests/unit/order/test_b.py", PASSING)
    assert tool(root, "lock", "--feature", "order").returncode == 0
    commit(root, "test: 赤 UT-002")
    assert read(root, "order")["spec"] == "spec/v3" and not stopped(root)


def test_確定の後に_新しい版を取り込んだ枝は_止めず_改訂として解ける(bases, tmp_path):
    root = tmp_path / "a"
    shutil.copytree(bases["枝"], root)
    git_in(root, "switch", "-q", "-C", "rel", "origin/main")
    put(root, "specs/unit/a.yaml", "items: [3]\n")
    commit(root, "docs: 3", "")
    git_in(root, "tag", "spec/v3")
    to_main(root)
    git_in(root, "switch", "-q", "fix/order")
    git_in(root, "merge", "-q", "--no-edit", "origin/main")
    assert not stopped(root)
    assert by_tool(root)
    commit(root, "test: 赤 UT-001")
    assert not stopped(root)


@pytest.mark.listing
def test_使う道具はどれも_一覧の版の欄をそのまま信じない():
    """版の欄（spec）を読む所は、求め直す関数の中だけにする。"""
    import ast
    tools = pathlib.Path(R.__file__).parent
    for name, allowed in (("test_lock.py", set()), ("lock_release.py", {"claimed", "marked"})):
        for fn in [n for n in ast.walk(ast.parse((tools / name).read_text(encoding="utf-8"))) if isinstance(n, ast.FunctionDef)]:
            reads = [n for n in ast.walk(fn) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "get" and n.args and getattr(n.args[0], "value", None) == "spec"]
            assert not reads or fn.name in allowed, (name, fn.name)
