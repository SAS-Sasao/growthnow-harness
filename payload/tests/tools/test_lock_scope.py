"""確定の道具（test_lock.py lock）が、渡した機能の試験だけを確定の一覧に載せることの試験。

ほかの機能の試験を今の一覧に載せると、その機能の周で期待値を直すときに、別の機能の一覧を外すことになる。
機能は、フォルダの名前（tests/unit/<機能>/）、無ければ UT の番号の受け持ち（spec_check の unit_owners）で決める。どちらでも決まらない試験は、載せずに止めて聞く。"""
import json

import pytest

from test_test_lock import LOCKS, PASSING, git_in, put, read, tool

UT = "def test_UT_{n:03}_x():\n    assert 1 == 1\n"


def feature(root, name, *tags, business="sales"):
    marks = "".join(f"  {t}\n" for t in tags)
    put(root, f"specs/features/{business}/{name}.feature", f"# language: ja\n機能: {name}\n{marks}  シナリオ: {name}の筋\n    もし 動かす\n")


@pytest.fixture
def case(tmp_path):
    feature(tmp_path, "order", "@FN-001")
    feature(tmp_path, "screen_operation", "@FN-002")
    return tmp_path


def files(root, name):
    return sorted(read(root, name)["files"])


def test_ほかの機能のフォルダの試験は載せず_名前と確定の打ち方を出す(case):
    put(case, "tests/unit/screen_operation/test_b.py", PASSING)
    for f in ("tests/unit/order/test_a.py", "tests/unit/order/conftest.py", "tests/steps/order/test_s.py", "tests/e2e/order/test_e.py", "src/web/order/Page.test.tsx"):
        put(case, f, PASSING)
    p = tool(case, "lock", "--feature", "screen_operation")
    assert p.returncode == 0, p.stderr
    assert files(case, "screen_operation") == ["tests/unit/screen_operation/test_b.py"]
    assert "tests/unit/order/test_a.py" in p.stdout and "test_lock.py lock --feature order" in p.stdout
    assert tool(case, "lock", "--feature", "order").returncode == 0
    assert len(files(case, "order")) == 5
    assert tool(case, "check", "--require-all").returncode == 0


def test_共有のデータと補助のファイルは_今までどおり載せる(case):
    """確定した試験が読むファイルを、後から変えさせない守りは弱めない。"""
    put(case, "tests/unit/order/test_a.py", PASSING)
    for f in ("tests/conftest.py", "tests/data/expected.json", "tests/golden/a.txt", "tests/unit/conftest.py", "tests/helpers.py"):
        put(case, f, "")
    assert tool(case, "lock", "--feature", "order").returncode == 0
    assert len(files(case, "order")) == 6


@pytest.mark.parametrize("path", ["tests/unit/test_x.py", "tests/unit/api_common/test_x.py", "tests/steps/test_x.py",
                                  "src/web/parts/Box.test.tsx", "tests/unit/order/screen_operation/test_x.py"])
def test_どの機能の物か読めない試験があれば_何も書かずに止めて聞く(case, path):
    put(case, "tests/unit/order/test_a.py", PASSING)
    put(case, path, "def test_x():\n    assert 1 == 1\n")
    p = tool(case, "lock", "--feature", "order")
    assert p.returncode == 1 and path in p.stderr
    for told in (f"lock --feature order --with {path}", f"lock --feature <その機能> --with {path}", f"lock --feature shared-parts --with {path}"):       # 3 つの答えのどれにも、次に打つ命令がある
        assert told in p.stderr, told
    assert not (case / LOCKS / "order.json").exists()
    p = tool(case, "lock", "--feature", "order", "--with", path)
    assert p.returncode == 0, p.stderr
    assert path in files(case, "order")


def test_フォルダから読めない試験は_UTの番号の受け持ちで決める(case):
    put(case, "specs/unit/sales/a.yaml", "items:\n  - {id: UT-001, fn: [FN-001], expected: a}\n  - {id: UT-002, fn: [FN-002], expected: b}\n")
    put(case, "tests/unit/test_a.py", UT.format(n=1))
    put(case, "tests/unit/test_b.py", "# UT-001 の次に見る\n" + UT.format(n=2))
    put(case, "src/web/parts/Box.test.tsx", 'it("UT-002 の幅", () => {})\n')
    p = tool(case, "lock", "--feature", "order")
    assert p.returncode == 0, p.stderr
    assert files(case, "order") == ["tests/unit/test_a.py"] and "tests/unit/test_b.py" in p.stdout and "src/web/parts/Box.test.tsx" in p.stdout
    put(case, "tests/unit/test_c.py", UT.format(n=1) + UT.format(n=2))       # 1 つのファイルに 2 つの機能の番号
    assert tool(case, "lock", "--feature", "order").returncode == 1


def test_withは無いファイルとほかの一覧のファイルを受けない(case):
    put(case, "tests/unit/order/test_a.py", PASSING)
    put(case, "tests/unit/screen_operation/test_b.py", PASSING)
    assert tool(case, "lock", "--feature", "screen_operation").returncode == 0
    for bad in ("tests/unit/none.py", "tests/unit/screen_operation/test_b.py", "README.md"):
        p = tool(case, "lock", "--feature", "order", "--with", bad)
        assert p.returncode == 1 and bad in p.stderr, bad
    assert not (case / LOCKS / "order.json").exists()


def test_業務の名前で確定すると_その下の機能を全部載せる(case):
    feature(case, "stock", business="warehouse")
    for n in ("order", "screen_operation", "stock"):
        put(case, f"tests/unit/{n}/test_a.py", PASSING)
    assert tool(case, "lock", "--feature", "sales").returncode == 0
    assert files(case, "sales") == ["tests/unit/order/test_a.py", "tests/unit/screen_operation/test_a.py"]


@pytest.mark.parametrize("name, folder", [("order-entry", "order_entry"), ("与信 限度", "与信 限度"), ("与信 限度", "与信_限度"), ("受注", "受注")])
def test_名前の区切りの違いと日本語の名前でも_自分の機能と読む(case, name, folder):
    feature(case, name)
    put(case, f"tests/unit/{folder}/test_a.py", PASSING)
    put(case, "tests/unit/order/test_b.py", PASSING)
    p = tool(case, "lock", "--feature", name)
    assert p.returncode == 0, p.stderr
    [made] = (case / LOCKS).glob("*.json")
    assert sorted(json.loads(made.read_text(encoding="utf-8"))["files"]) == [f"tests/unit/{folder}/test_a.py"]


def test_機能の名前でない一覧も_フォルダの名前で確定できる(case):
    put(case, "tests/unit/shared_parts/test_a.py", PASSING)
    assert tool(case, "lock", "--feature", "shared-parts").returncode == 0
    put(case, "tests/unit/shared_parts/test_b.py", PASSING)                 # ほかの一覧の名前のフォルダ
    put(case, "tests/unit/order/test_c.py", PASSING)
    p = tool(case, "lock", "--feature", "order")
    assert p.returncode == 0 and files(case, "order") == ["tests/unit/order/test_c.py"] and "--feature shared-parts" in p.stdout


def test_前に載ったほかの機能の試験は_改訂で確定し直しても一覧から落ちない(case):
    """前の版の道具が載せ過ぎた一覧。確定し直すときに黙って落とすと、確定が外れる。"""
    git_in(case, "init", "-q", "-b", "main")
    put(case, "specs/unit/a.yaml", "items: []\n")
    git_in(case, "add", "-A")
    git_in(case, "commit", "-qm", "1")
    git_in(case, "tag", "spec/v1")
    put(case, "tests/unit/screen_operation/test_b.py", PASSING)
    put(case, "tests/unit/order/test_a.py", PASSING)
    assert tool(case, "lock", "--feature", "screen_operation", "--with", "tests/unit/order/test_a.py").returncode == 0
    put(case, "specs/unit/a.yaml", "items: [1]\n")
    git_in(case, "add", "-A")
    git_in(case, "commit", "-qm", "2")
    git_in(case, "tag", "spec/v2")
    assert tool(case, "unlock", "--feature", "screen_operation").returncode == 0
    assert tool(case, "lock", "--feature", "screen_operation").returncode == 0
    assert files(case, "screen_operation") == ["tests/unit/order/test_a.py", "tests/unit/screen_operation/test_b.py"]


LOOSE = ["tests/env/test_report.py", "tests/env/a5/test_reader.py", "tests/web/test_targets.py", "tests/docs/test_names.py", "tests/e2e/shared/test_parts.py",
         "tests/external/common/test_x.py"]


def test_契約の試験でない物は_どの機能の物か決まらなくても止めずに載せ_名前を知らせる(case):
    """起動の台本や共通の画面の試験は、どの機能の物でもない。既にある案件の次の確定を止めない。"""
    put(case, "tests/unit/order/test_a.py", PASSING)
    put(case, "tests/e2e/screen_operation/test_e.py", PASSING)              # ほかの機能と分かる物は、契約の試験でなくても載せない
    for f in LOOSE:
        put(case, f, PASSING)
    p = tool(case, "lock", "--feature", "order")
    assert p.returncode == 0, p.stderr
    assert files(case, "order") == sorted(["tests/unit/order/test_a.py", *LOOSE])
    assert all(f in p.stdout for f in LOOSE) and "lock --feature <その機能> --with" in p.stdout


def test_機能の名前でない一覧には_どの機能の物とも決まらない契約の試験を載せる(case):
    """機能をまたぐ試験の一覧（画面の共通部品・サーバーの共通の動き）。"""
    for f in ("tests/unit/api_common/test_x.py", "src/web/shared/Button.test.tsx", "tests/unit/order/test_a.py"):
        put(case, f, PASSING)
    p = tool(case, "lock", "--feature", "shared-parts")
    assert p.returncode == 0, p.stderr
    assert files(case, "shared-parts") == ["src/web/shared/Button.test.tsx", "tests/unit/api_common/test_x.py"]
    assert "tests/unit/api_common/test_x.py" in p.stdout and "--feature order" in p.stdout


@pytest.mark.parametrize("path", ["tests/e2e/test_flow.py", "tests/steps/test_flow.py"])
@pytest.mark.parametrize("body", ["@scenario('sales/screen_operation.feature', 'screen_operationの筋')\ndef test_x():\n    pass\n", "scenarios('sales/screen_operation.feature')\n"])
def test_シナリオに結び付いた試験は_その機能の物と読む(case, path, body):
    """段の試験は、機能のフォルダを作らず tests/e2e/ の直下に置いてよい（手引きの置き方）。"""
    put(case, "tests/unit/order/test_a.py", PASSING)
    put(case, path, "from pytest_bdd import scenario, scenarios\n" + body)
    p = tool(case, "lock", "--feature", "order")
    assert p.returncode == 0 and files(case, "order") == ["tests/unit/order/test_a.py"] and "lock --feature screen_operation" in p.stdout
    put(case, "tests/unit/screen_operation/test_b.py", PASSING)
    assert tool(case, "lock", "--feature", "screen_operation").returncode == 0
    assert path in files(case, "screen_operation")


def test_手引きの共通部品の一覧の名前は_道具が出す命令と同じ():
    import pathlib
    text = (pathlib.Path(__file__).resolve().parents[2] / ".claude/skills/build-loop/SKILL.md").read_text(encoding="utf-8")
    assert "lock --feature shared-parts`" in text and "lock --feature shared`" not in text


def test_空白の入る名前の機能は_次に打つ命令を引用符で包む(case):
    feature(case, "与信 限度")
    put(case, "tests/unit/order/test_a.py", PASSING)
    put(case, "tests/unit/与信 限度/test_b.py", PASSING)
    assert "lock --feature '与信 限度'" in tool(case, "lock", "--feature", "order").stdout
